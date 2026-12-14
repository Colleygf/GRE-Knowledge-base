import hashlib
import uuid
from pathlib import Path

from sqlalchemy import delete, func, select
from app.models.document_labels import DocumentLabels

from app.core.config import get_settings
from app.core.errors import AppError
from app.repositories.user_lock import lock_active_user
from app.core.time import utcnow
from app.models.document import SourceDocument, DocumentVersion, KnowledgeChunk
from app.models.document_parse import DocumentParseJob
from app.repositories.document_repo import DocumentRepository


class DocumentService:
    def __init__(self, db):
        self.db = db
        self.repo = DocumentRepository(db)
        self.root = Path(get_settings().storage_dir).resolve()

    async def owned(self, document_id, user_id, *, lock=False):
        doc = await self.repo.owned(document_id, user_id, lock=lock)
        if doc is None:
            raise AppError('DOCUMENT_NOT_FOUND', '资料不存在或无权访问', 404)
        return doc

    def storage_path(self, key):
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise AppError('STORAGE_ERROR', '文件存储路径无效', 500)
        return path

    @staticmethod
    def decode(raw):
        if not raw or len(raw) > get_settings().upload_max_bytes:
            raise AppError('INVALID_FILE_SIZE', '文件不能为空且不能超过20MB', 413 if raw else 422)
        if raw.startswith((b'%PDF', b'PK\x03\x04', b'\x89PNG')) or b'\x00' in raw:
            raise AppError('INVALID_TEXT', 'TXT文件包含二进制内容', 422)
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise AppError('INVALID_ENCODING', '请使用UTF-8编码的TXT文件', 422)
        if not text.strip() or len(text) > 200000:
            raise AppError('INVALID_CONTENT', '资料须包含正文且不超过200000字符', 422)
        return text

    async def add_version(self, doc, text, raw, number):
        vid = uuid.uuid4()
        key = f'{doc.owner_id}/{doc.id}/{vid}.txt'
        path = self.storage_path(key)
        version = DocumentVersion(id=vid, document_id=doc.id, version=number,
            file_hash=hashlib.sha256(raw).hexdigest(), storage_key=key, format='txt',
            parse_status='running')
        self.db.add(version)
        await self.db.flush()
        paragraph = 0
        for line in text.splitlines():
            if not line.strip():
                continue
            paragraph += 1
            for offset in range(0, len(line), 1000):
                self.db.add(KnowledgeChunk(document_version_id=vid,
                    content=line[offset:offset + 1000], locator={
                        'paragraph': paragraph, 'start': offset, 'end': min(offset + 1000, len(line)),
                    }, index_status='pending'))
        version.parse_status = 'ready'
        await self.db.flush()
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.write_bytes(raw)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return path

    async def create(self, user_id, title, source, raw):
        await lock_active_user(self.db, user_id)
        text = self.decode(raw)
        if not title.strip() or len(title.strip()) > 200 or not source.strip() or len(source) > 2000:
            raise AppError('INVALID_METADATA', '标题和来源必填，标题最多200字符，来源最多2000字符', 422)
        doc = SourceDocument(id=uuid.uuid4(), owner_id=user_id, title=title.strip(),
            source_ref=source.strip(), visibility='private', status='draft')
        self.db.add(doc)
        path = None
        try:
            await self.db.flush()
            path = await self.add_version(doc, text, raw, 1)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            if path:
                path.unlink(missing_ok=True)
            raise
        return await self.detail(doc.id, user_id)

    async def listing(self, user_id, page, size):
        docs = (await self.db.scalars(select(SourceDocument).where(
            SourceDocument.owner_id == user_id, SourceDocument.status != 'deleted',
        ).order_by(SourceDocument.created_at.desc()).offset((page - 1) * size).limit(size))).all()
        return [{'id': d.id, 'title': d.title, 'source_ref': d.source_ref,
            'visibility': d.visibility, 'status': d.status, 'updated_at': d.updated_at} for d in docs]

    async def detail(self, document_id, user_id):
        doc = await self.owned(document_id, user_id)
        versions = await self.repo.versions(doc.id)
        # Only the latest successfully parsed version is effective for reading and search.
        current = next((v for v in versions if v.parse_status == 'ready'), None)
        chunks = await self.repo.chunks(current.id) if current else []
        jobs = {job.version_id: job for job in await self.db.scalars(select(DocumentParseJob).where(
            DocumentParseJob.version_id.in_([version.id for version in versions])))}
        return {'id': doc.id, 'title': doc.title, 'source_ref': doc.source_ref,
            'metadata_history': doc.metadata_history or [self.metadata_snapshot(doc, 1, doc.created_at)],
            'visibility': doc.visibility, 'status': doc.status,
            'version': current.version if current else None,
            'format': current.format if current else (versions[0].format if versions else None),
            'parse_status': current.parse_status if current else (versions[0].parse_status if versions else 'pending'),
            'latest_version_id': versions[0].id if versions else None,
            'latest_parse_status': versions[0].parse_status if versions else None,
            'search_mode': 'keyword+lexical-vector',
            'vector_index_status': ('ready' if chunks and all(c.vector_key and c.index_status == 'ready' for c in chunks)
                                    else 'failed' if any(c.index_status == 'failed' for c in chunks) else 'pending'),
            'versions': [{'id': v.id, 'version': v.version, 'format': v.format,
                          'parse_status': v.parse_status, 'error_message': v.error_message,
                          'attempts': jobs[v.id].attempts if v.id in jobs else 0,
                          'file_hash': v.file_hash} for v in versions],
            'chunks': [{'id': c.id, 'content': c.content, 'locator': c.locator} for c in sorted(
                chunks, key=lambda c: (c.locator.get('order', 0), c.locator.get('paragraph', 0), c.locator['start']))]}

    async def update(self, document_id, user_id, cmd):
        await lock_active_user(self.db, user_id)
        doc = await self.owned(document_id, user_id, lock=True)
        path = None
        try:
            changed_at = utcnow()
            changed_metadata = (doc.title, doc.source_ref) != (cmd.title, cmd.source_ref)
            if changed_metadata:
                previous = doc.metadata_history or [self.metadata_snapshot(doc, 1, doc.updated_at)]
            doc.title, doc.source_ref = cmd.title, cmd.source_ref
            doc.updated_at = changed_at
            if changed_metadata:
                doc.metadata_history = [*previous, self.metadata_snapshot(doc, len(previous) + 1, changed_at)]
            if cmd.content is not None:
                raw = cmd.content.encode('utf-8')
                text = self.decode(raw)
                versions = await self.repo.versions(doc.id)
                path = await self.add_version(doc, text, raw, max(v.version for v in versions) + 1)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            if path:
                path.unlink(missing_ok=True)
            raise
        return await self.detail(document_id, user_id)

    @staticmethod
    def metadata_snapshot(doc, revision, changed_at):
        return {'revision': revision, 'title': doc.title, 'source_ref': doc.source_ref,
                'changed_at': changed_at.isoformat()}

    async def delete(self, document_id, user_id):
        # Revocation must remain possible while this user's model request is pending.
        # This path only erases data, takes the source lock, and never creates user rows.
        # Include already-deleted records so an owner can retry interrupted file cleanup.
        doc = await self.db.scalar(select(SourceDocument).where(
            SourceDocument.id == document_id, SourceDocument.owner_id == user_id,
        ).with_for_update())
        if doc is None:
            raise AppError('DOCUMENT_NOT_FOUND', '资料不存在或无权访问', 404)
        doc.status = 'deleted'
        doc.metadata_history = []
        await self.db.execute(delete(DocumentLabels).where(DocumentLabels.document_id == doc.id))
        versions = await self.repo.versions(doc.id)
        # Revoke every read path before cleaning original files; keep row IDs for references.
        for v in versions:
            v.parse_status = 'deleted'
            for c in await self.repo.chunks(v.id):
                c.content = ''
                c.index_status = 'deleted'
        await self.db.commit()
        try:
            for v in versions:
                self.storage_path(v.storage_key).unlink(missing_ok=True)
            from app.services.vector_index_service import VectorIndexService
            VectorIndexService(self.db).purge_files(doc.id, versions)
        except OSError:
            raise AppError('CLEANUP_PENDING', '资料访问已撤销，文件清理失败，请重试删除', 503)

    async def search(self, user_id, query, limit):
        stmt = select(KnowledgeChunk, DocumentVersion, SourceDocument).join(
            DocumentVersion, KnowledgeChunk.document_version_id == DocumentVersion.id,
        ).join(SourceDocument, DocumentVersion.document_id == SourceDocument.id).where(
            SourceDocument.owner_id == user_id, SourceDocument.status != 'deleted',
            DocumentVersion.parse_status == 'ready', KnowledgeChunk.index_status != 'deleted',
        )
        # A correlated maximum excludes historical versions without exposing other users' data.
        latest = select(DocumentVersion.document_id, func.max(
            DocumentVersion.version).label('n')).where(DocumentVersion.parse_status == 'ready').group_by(
                DocumentVersion.document_id).subquery()
        stmt = stmt.join(latest, (latest.c.document_id == DocumentVersion.document_id) & (
            latest.c.n == DocumentVersion.version)).where(
                KnowledgeChunk.content.icontains(query, autoescape=True)).limit(limit)
        rows = (await self.db.execute(stmt)).all()
        return [{'chunk_id': c.id, 'document_id': d.id, 'title': d.title,
                 'version': v.version, 'locator': c.locator, 'content': c.content}
                for c, v, d in rows]
