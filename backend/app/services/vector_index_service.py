"""Permission-first, fixed-version lexical indexes stored without source text."""
import hashlib,json,math,os
from pathlib import Path
from uuid import uuid4
from sqlalchemy import select,func,or_,and_
from app.core.config import get_settings
from app.core.errors import AppError
from app.models.document import SourceDocument,DocumentVersion,KnowledgeChunk
from app.models.user import UserProfile
from app.services.lexical_vectors import VERSION,DIMENSIONS,vectorize,cosine

class VectorIndexService:
    def __init__(self,db):self.db=db;self.root=Path(get_settings().storage_dir).resolve()
    @staticmethod
    def allowed(user_id):
        return or_(and_(SourceDocument.owner_id==user_id,SourceDocument.visibility=='private',SourceDocument.status.in_(['draft','published'])),
            and_(SourceDocument.visibility=='public',SourceDocument.status=='published'))
    def key(self,version):return (Path(version.storage_key).parent/str(version.id)/'index-hash-ngram-v1.json').as_posix()
    def path(self,key):
        path=(self.root/key).resolve()
        if not path.is_relative_to(self.root) or path==self.root:raise AppError('STORAGE_ERROR','索引路径无效',500)
        # Extended Windows paths keep UUID/version directories usable in long workspaces.
        return Path('\\\\?\\'+str(path)) if os.name=='nt' else path
    async def _version(self,user,document_id,write=False):
        # The document share lock fences withdrawal/deletion and new version publication.
        doc=await self.db.scalar(select(SourceDocument).where(SourceDocument.id==document_id,self.allowed(user.id)).with_for_update(read=True).execution_options(populate_existing=True))
        if not doc:raise AppError('DOCUMENT_NOT_FOUND','资料不存在或无权访问',404)
        if write and doc.visibility=='public' and user.role!='admin':raise AppError('INDEX_FORBIDDEN','公共索引仅管理员可重建',403)
        version=await self.db.scalar(select(DocumentVersion).where(DocumentVersion.document_id==doc.id,
            DocumentVersion.parse_status=='ready').order_by(DocumentVersion.version.desc()).limit(1).with_for_update())
        if not version:raise AppError('DOCUMENT_NOT_READY','资料尚无可用版本',422)
        return doc,version
    async def _chunks(self,version):
        return list((await self.db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.document_version_id==version.id,
            KnowledgeChunk.index_status!='deleted').order_by(KnowledgeChunk.created_at,KnowledgeChunk.id))).all())
    @staticmethod
    def digest(content):return hashlib.sha256(content.encode('utf-8')).hexdigest()
    def _read(self,version,chunks):
        key=self.key(version)
        if not all(c.index_status=='ready' and c.embedding_version==VERSION and c.vector_key==key for c in chunks):return None
        path=self.path(key)
        try:
            if path.stat().st_size>50*1024*1024:return None
            value=json.loads(path.read_text(encoding='utf-8'))
            if value.get('embedding_version')!=VERSION or value.get('version_id')!=str(version.id):return None
            rows=value['chunks']
            if not isinstance(rows,list) or len(rows)!=len(chunks):return None
            expected={str(c.id):self.digest(c.content) for c in chunks};result={}
            for row in rows:
                cid=row['id'];vector=row['vector']
                if cid in result or expected.get(cid)!=row['digest'] or not isinstance(vector,dict) or len(vector)>DIMENSIONS:return None
                if any(not k.isdigit() or not 0<=int(k)<DIMENSIONS or type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for k,v in vector.items()):return None
                result[cid]=vector
            return result
        except (OSError,ValueError,KeyError,TypeError):return None
    async def _build(self,version,chunks):
        key=self.key(version);path=self.path(key);temporary=path.with_name(path.name+'.'+uuid4().hex+'.tmp')
        try:
            rows=[{'id':str(c.id),'digest':self.digest(c.content),'vector':vectorize(c.content)} for c in chunks]
            payload=json.dumps({'embedding_version':VERSION,'version_id':str(version.id),'chunks':rows},separators=(',',':'))
            if len(payload)>50*1024*1024:raise OSError('Index too large')
            path.parent.mkdir(parents=True,exist_ok=True);temporary.write_text(payload,encoding='utf-8');os.replace(temporary,path)
            for chunk in chunks:chunk.index_status='ready';chunk.embedding_version=VERSION;chunk.vector_key=key
            await self.db.flush()
            return {r['id']:r['vector'] for r in rows}
        except OSError as error:
            import logging
            logging.getLogger(__name__).warning('Index storage write failed: %s errno=%s',type(error).__name__,error.errno)
            try:temporary.unlink(missing_ok=True)
            except OSError:pass
            for chunk in chunks:chunk.index_status='failed';chunk.embedding_version=None;chunk.vector_key=None
            await self.db.flush()
            raise AppError('INDEX_BUILD_FAILED','词面向量索引构建失败，关键词检索仍可使用；请重试重建',503) from None
    async def rebuild(self,user,document_id):
        doc,version=await self._version(user,document_id,True)
        chunks=await self._chunks(version)
        try:await self._build(version,chunks)
        except AppError:
            await self.db.commit();raise
        await self.db.commit()
        return {'document_id':doc.id,'document_version_id':version.id,'chunk_count':len(chunks),'index_status':'ready','embedding_version':VERSION,'index_kind':'lexical-hash-ngram','semantic_embedding':False}
    async def search(self,user,query,mode='hybrid',limit=10,document_ids=None):
        # SQL is the authority. The filesystem index cannot add a source/chunk to scope.
        stmt=select(SourceDocument.id).where(self.allowed(user.id))
        if document_ids:stmt=stmt.where(SourceDocument.id.in_(document_ids))
        ids=list((await self.db.scalars(stmt.order_by(SourceDocument.created_at.desc(),SourceDocument.id).limit(21))).all())
        truncated=len(ids)>20;ids=ids[:20]
        results=[];failed=[];query_vector=vectorize(query)
        terms=query.casefold().split()
        for document_id in ids:
            try:doc,version=await self._version(user,document_id)
            except AppError as error:
                if error.status_code in (404,422):continue
                raise
            chunks=await self._chunks(version);vectors=None
            if mode!='keyword':
                vectors=self._read(version,chunks)
                if vectors is None:
                    try:vectors=await self._build(version,chunks)
                    except AppError as error:
                        if error.code!='INDEX_BUILD_FAILED':raise
                        failed.append(str(doc.id))
            for chunk in chunks:
                text=chunk.content.casefold();coverage=sum(term in text for term in terms)/len(terms) if terms else 0
                similarity=cosine(query_vector,vectors.get(str(chunk.id),{})) if vectors is not None else 0
                if mode=='keyword':score=coverage
                elif mode=='vector':score=similarity if similarity>=0.12 else 0
                else:score=0.55*coverage+0.45*(similarity if similarity>=0.12 else 0)
                if score>0:results.append({'chunk_id':chunk.id,'document_id':doc.id,'document_version_id':version.id,'version':version.version,
                    'source_title':doc.title,'source_ref':doc.source_ref,'content':chunk.content,'locator':chunk.locator,'score':round(score,6),
                    'keyword_score':round(coverage,6),'vector_score':round(similarity,6),'index_status':chunk.index_status,'visibility':doc.visibility})
        await self.db.commit()
        results.sort(key=lambda row:(-row['score'],str(row['chunk_id'])))
        return {'items':results[:limit],'mode':mode,'embedding_version':VERSION,'index_kind':'lexical-hash-ngram','semantic_embedding':False,
            'notice':'固定维度词面 n-gram 向量与余弦相似度，不是语义大模型嵌入。','failed_document_ids':failed,'scope_truncated':truncated}
    def purge_files(self,document_id,versions):
        # Called only after source access is revoked. Only canonical per-version index paths are removed.
        for version in versions:
            if version.document_id!=document_id:raise ValueError('Version belongs to another document')
            self.path(self.key(version)).unlink(missing_ok=True)
