"""Human moderation, immutable published versions, metadata-only administration."""
import hashlib
from pathlib import Path
from uuid import UUID, uuid4
from sqlalchemy import select, func, delete
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.time import utcnow
from app.models.user import UserProfile
from app.models.auth import AuthSession
from app.models.document import SourceDocument, DocumentVersion, KnowledgeChunk
from app.models.vocabulary import VocabularyEntry, VocabularyRelation
from app.models.practice import Question, QuestionVersion
from app.models.knowledge import KnowledgePoint
from app.models.error_analysis import ErrorTag
from app.models.management import ContentWorkflow, AuditEvent, RuntimePolicy, QuestionKnowledge
from app.repositories.management_repo import ManagementRepository
from app.services.audit_service import record_audit
from app.services.grading_service import GradingService
from app.services.runtime_policy_service import DEFAULTS, RuntimePolicyService, management_lock

KINDS={'source':DocumentVersion,'vocabulary':VocabularyEntry,'question':QuestionVersion}

class ManagementService:
    def __init__(self,db): self.db=db; self.repo=ManagementRepository(db)
    async def authorize(self,actor_id,admin=False):
        user=await self.db.scalar(select(UserProfile).where(UserProfile.id==actor_id).execution_options(populate_existing=True))
        roles=('admin',) if admin else ('admin','reviewer')
        if not user or user.status!='active' or user.role not in roles:
            raise AppError('MANAGEMENT_FORBIDDEN','没有管理权限',403)
        return user
    def audit(self,actor,event,kind,target,request_id,**summary):
        record_audit(self.db,actor,event,{'kind':kind,'id':str(target)},summary,request_id)
    async def me(self,actor):
        user=await self.authorize(actor)
        return {'id':user.id,'display_name':user.display_name,'role':user.role}
    async def users(self,actor,page,size):
        await self.authorize(actor,True)
        rows=(await self.db.scalars(select(UserProfile).order_by(UserProfile.created_at,UserProfile.id).offset((page-1)*size).limit(size))).all()
        return [dict(id=r.id,username=r.username,display_name=r.display_name,role=r.role,status=r.status) for r in rows]
    async def set_role(self,actor,target,cmd,rid):
        await management_lock(self.db); await self.authorize(actor,True)
        row=await self.db.scalar(select(UserProfile).where(UserProfile.id==target).with_for_update())
        if not row or row.status=='deleted': raise AppError('USER_NOT_FOUND','账户不存在',404)
        if actor==target and (cmd.role!='admin' or cmd.status!='active'):
            raise AppError('SELF_DEMOTION','不能停用或降级当前管理员',409)
        if row.role=='admin' and row.status=='active' and (cmd.role!='admin' or cmd.status!='active'):
            count=await self.db.scalar(select(func.count()).select_from(UserProfile).where(UserProfile.role=='admin',UserProfile.status=='active'))
            if count<=1: raise AppError('LAST_ADMIN','必须保留至少一个活动管理员',409)
        before={'role':row.role,'status':row.status}; row.role=cmd.role;row.status=cmd.status;row.updated_at=utcnow()
        # Revoke sessions on privilege changes as well as disabling the account.
        if before!={'role':row.role,'status':row.status}:
            for session in (await self.db.scalars(select(AuthSession).where(AuthSession.user_id==target,AuthSession.revoked_at.is_(None)))).all(): session.revoked_at=utcnow()
        self.audit(actor,'role.change','user',target,rid,before=before,after={'role':row.role,'status':row.status})
        await self.db.commit()
        return {'id':row.id,'role':row.role,'status':row.status}
    async def new_source(self,actor,cmd,rid):
        await management_lock(self.db);await self.authorize(actor)
        doc=SourceDocument(owner_id=None,title=cmd.title,source_ref=cmd.source_ref,license_note=cmd.license_note,visibility='public',status='draft')
        self.db.add(doc);await self.db.flush()
        version=await self._source_version(actor,doc,cmd.text)
        self.audit(actor,'content.create','source',version.id,rid)
        await self.db.commit();return await self.detail(actor,'source',version.id)
    async def _source_version(self,actor,doc,text):
        number=(await self.db.scalar(select(func.max(DocumentVersion.version)).where(DocumentVersion.document_id==doc.id)) or 0)+1
        vid=uuid4(); key=f'public/{doc.id}/{vid}.txt'
        version=DocumentVersion(id=vid,document_id=doc.id,version=number,file_hash=hashlib.sha256(text.encode()).hexdigest(),storage_key=key,format='txt',parse_status='pending')
        self.db.add(version);await self.db.flush()
        for n,line in enumerate(text.splitlines(),1):
            if line.strip():
                for start in range(0,len(line),1000): self.db.add(KnowledgeChunk(document_version_id=vid,content=line[start:start+1000],locator={'paragraph':n,'start':start,'end':min(start+1000,len(line))},index_status='pending'))
        path=(Path(get_settings().storage_dir).resolve()/key)
        path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text,encoding='utf-8')
        self.db.add(ContentWorkflow(kind='source',target_id=vid,author_id=actor,state='draft'))
        return version
    async def new_source_version(self,actor,doc_id,cmd,rid):
        await management_lock(self.db);await self.authorize(actor)
        doc=await self.db.scalar(select(SourceDocument).where(SourceDocument.id==doc_id,SourceDocument.visibility=='public',SourceDocument.owner_id.is_(None),SourceDocument.status!='deleted').with_for_update())
        if not doc:raise AppError('SOURCE_NOT_FOUND','公共来源不存在',404)
        version=await self._source_version(actor,doc,cmd.text)
        self.audit(actor,'content.new_version','source',version.id,rid)
        await self.db.commit();return await self.detail(actor,'source',version.id)
    async def _source(self,version_id,published=True):
        row=await self.repo.public_version(version_id)
        if not row: raise AppError('SOURCE_UNAVAILABLE','只能使用公共来源，不可访问私人正文',422)
        version,doc=row
        if not doc.license_note or not doc.license_note.strip() or not doc.source_ref.strip():raise AppError('LICENSE_REQUIRED','须登记来源及明确使用许可',422)
        if published and (doc.status!='published' or version.parse_status!='ready'):
            raise AppError('SOURCE_UNAVAILABLE','来源版本尚未发布或已撤回',422)
        return version,doc
    async def new_vocabulary(self,actor,cmd,rid):
        await management_lock(self.db);await self.authorize(actor);await self._source(cmd.document_version_id)
        if await self.db.scalar(select(VocabularyEntry.id).where(VocabularyEntry.document_version_id==cmd.document_version_id,VocabularyEntry.sense_key==cmd.sense_key)):
            raise AppError('DUPLICATE_SENSE','同来源版本义项键已存在，请新建来源版本',409)
        entry=VocabularyEntry(**cmd.model_dump(exclude={'relations'}),review_status='draft')
        self.db.add(entry);await self.db.flush();await self._relations(entry,cmd.relations)
        self.db.add(ContentWorkflow(kind='vocabulary',target_id=entry.id,author_id=actor,state='draft'))
        self.audit(actor,'content.create','vocabulary',entry.id,rid);await self.db.commit()
        return await self.detail(actor,'vocabulary',entry.id)
    async def _relations(self,entry,relations):
        seen=set()
        for item in relations:
            if item.entry_id==entry.id or (item.entry_id,item.type) in seen:raise AppError('INVALID_RELATION','关系不能指向自身或重复',422)
            target=await self.db.get(VocabularyEntry,item.entry_id)
            if not target or target.review_status=='withdrawn':raise AppError('INVALID_RELATION','关联义项不可用',422)
            await self._source(target.document_version_id)
            seen.add((item.entry_id,item.type))
        await self.db.execute(delete(VocabularyRelation).where(VocabularyRelation.from_entry_id==entry.id))
        for item in relations:self.db.add(VocabularyRelation(from_entry_id=entry.id,to_entry_id=item.entry_id,relation_type=item.type))
    async def _knowledge(self,ids):
        if len(ids)!=len(set(ids)):raise AppError('INVALID_KNOWLEDGE','知识点不得重复',422)
        for pid in ids:
            point=await self.db.get(KnowledgePoint,pid)
            chunk=await self.db.get(KnowledgeChunk,point.chunk_id) if point and point.active else None
            if not chunk or chunk.index_status=='deleted':raise AppError('INVALID_KNOWLEDGE','知识点已停用或不存在',422)
            await self._source(chunk.document_version_id)
    async def new_question(self,actor,cmd,rid):
        await management_lock(self.db);await self.authorize(actor);await self._source(cmd.document_version_id)
        GradingService.validate_question(cmd.type,cmd.options,cmd.answer_key);await self._knowledge(cmd.knowledge_point_ids)
        if cmd.question_id:
            question=await self.db.get(Question,cmd.question_id)
            if not question:raise AppError('QUESTION_NOT_FOUND','题目不存在',404)
            # A version may only be attached to a publicly sourced stable question.
            versions=(await self.db.scalars(select(QuestionVersion).where(QuestionVersion.question_id==question.id))).all()
            for old in versions:await self._source(old.document_version_id,False)
            number=(await self.db.scalar(select(func.max(QuestionVersion.version)).where(QuestionVersion.question_id==question.id)))+1
        else:
            question=Question(title=cmd.title,active=True);self.db.add(question);await self.db.flush();number=1
        version=QuestionVersion(question_id=question.id,version=number,**cmd.model_dump(exclude={'title','question_id','knowledge_point_ids'}),review_status='draft')
        self.db.add(version);await self.db.flush()
        for pid in cmd.knowledge_point_ids:self.db.add(QuestionKnowledge(question_version_id=version.id,knowledge_point_id=pid))
        self.db.add(ContentWorkflow(kind='question',target_id=version.id,author_id=actor,state='draft'))
        self.audit(actor,'content.create','question',version.id,rid);await self.db.commit()
        return await self.detail(actor,'question',version.id)
    async def edit(self,actor,kind,target,cmd,rid):
        await management_lock(self.db);await self.authorize(actor)
        wf=await self.repo.workflow(kind,target)
        if not wf:raise AppError('CONTENT_NOT_FOUND','仅管理端登记内容可编辑',404)
        if wf.state not in ('draft','rejected'):raise AppError('CONTENT_IMMUTABLE','提交审核后不可修改，发布内容请新建版本',409)
        obj=await self.db.get(KINDS[kind],target)
        if kind!='source' and obj.review_status!='draft':raise AppError('CONTENT_IMMUTABLE','已发布版本永久保留，请新建版本',409)
        if kind=='vocabulary':
            await self._source(cmd.document_version_id)
            duplicate=await self.db.scalar(select(VocabularyEntry.id).where(VocabularyEntry.document_version_id==cmd.document_version_id,VocabularyEntry.sense_key==cmd.sense_key,VocabularyEntry.id!=target))
            if duplicate:raise AppError('DUPLICATE_SENSE','义项键重复',409)
            await self._relations(obj,cmd.relations)
            for k,v in cmd.model_dump(exclude={'relations'}).items():setattr(obj,k,v)
        elif kind=='question':
            await self._source(cmd.document_version_id);GradingService.validate_question(cmd.type,cmd.options,cmd.answer_key);await self._knowledge(cmd.knowledge_point_ids)
            if cmd.question_id and cmd.question_id!=obj.question_id:raise AppError('QUESTION_VERSION_FIXED','不得更改稳定题目标识',422)
            for k,v in cmd.model_dump(exclude={'title','question_id','knowledge_point_ids'}).items():setattr(obj,k,v)
            await self.db.execute(delete(QuestionKnowledge).where(QuestionKnowledge.question_version_id==obj.id))
            for pid in cmd.knowledge_point_ids:self.db.add(QuestionKnowledge(question_version_id=obj.id,knowledge_point_id=pid))
        else:
            if obj.parse_status!='pending':raise AppError('CONTENT_IMMUTABLE','已发布来源版本永久保留，请新建版本',409)
            _,source=await self._source(obj.id,False)
            shared_version=await self.db.scalar(select(DocumentVersion.id).where(DocumentVersion.document_id==source.id,DocumentVersion.id!=obj.id).limit(1))
            if (source.status=='published' or shared_version is not None) and (source.title!=cmd.title or source.source_ref!=cmd.source_ref or source.license_note!=cmd.license_note):
                raise AppError('SOURCE_METADATA_FIXED','已有发布版本的来源说明不可改写，请另建来源登记',409)
            source.title=cmd.title;source.source_ref=cmd.source_ref;source.license_note=cmd.license_note
            await self.db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_version_id==obj.id))
            for n,line in enumerate(cmd.text.splitlines(),1):
                if line.strip():
                    for start in range(0,len(line),1000):self.db.add(KnowledgeChunk(document_version_id=obj.id,content=line[start:start+1000],locator={'paragraph':n,'start':start,'end':min(start+1000,len(line))},index_status='pending'))
            obj.file_hash=hashlib.sha256(cmd.text.encode()).hexdigest()
            (Path(get_settings().storage_dir).resolve()/obj.storage_key).write_text(cmd.text,encoding='utf-8')
        wf.author_id=actor;wf.state='draft';wf.reviewer_id=None;wf.reviewed_at=None;wf.review_note=None;wf.revision+=1;wf.updated_at=utcnow()
        self.audit(actor,'content.edit',kind,target,rid,revision=wf.revision);await self.db.commit();return await self.detail(actor,kind,target)
    async def action(self,actor,kind,target,action,cmd,rid):
        await management_lock(self.db);await self.authorize(actor,action in ('publish','withdraw'))
        wf=await self.repo.workflow(kind,target)
        if not wf:raise AppError('CONTENT_NOT_FOUND','内容没有真实管理审核记录',404)
        if cmd.expected_revision!=wf.revision:raise AppError('STALE_CONTENT','内容状态已变化，请刷新',409)
        transitions={'submit':(('draft','rejected','withdrawn'),'submitted'),'approve':(('submitted',),'approved'),
            'reject':(('submitted',),'rejected'),'publish':(('approved',),'published'),'withdraw':(('published',),'withdrawn')}
        allowed,next_state=transitions[action]
        if wf.state not in allowed:raise AppError('INVALID_TRANSITION','当前状态不能执行该操作',409)
        obj=await self.db.get(KINDS[kind],target)
        if not obj:raise AppError('CONTENT_NOT_FOUND','内容不存在',404)
        if action in ('approve','reject'):
            if actor==wf.author_id:raise AppError('SELF_REVIEW','作者或最后编辑者不能审核自己的内容',403)
            if action=='reject' and not cmd.note:raise AppError('REVIEW_NOTE_REQUIRED','退回须说明原因',422)
            wf.reviewer_id=actor;wf.reviewed_at=utcnow();wf.review_note=cmd.note
        if action in ('submit','approve','publish'):
            version,source=await self._source(obj.id if kind=='source' else obj.document_version_id,kind!='source')
            if kind=='question':
                GradingService.validate_question(obj.type,obj.options,obj.answer_key)
                await self._knowledge(list((await self.db.scalars(select(QuestionKnowledge.knowledge_point_id).where(QuestionKnowledge.question_version_id==obj.id))).all()))
            if kind=='vocabulary':
                links=(await self.db.scalars(select(VocabularyRelation).where(VocabularyRelation.from_entry_id==obj.id))).all()
                for link in links:
                    related=await self.db.get(VocabularyEntry,link.to_entry_id)
                    if not related or related.review_status=='withdrawn':raise AppError('INVALID_RELATION','关联义项不可用',422)
                    await self._source(related.document_version_id)
        if action=='publish':
            if kind=='source':obj.parse_status='ready';source.status='published'
            else:obj.review_status='approved';obj.reviewer_id=wf.reviewer_id;obj.reviewed_at=wf.reviewed_at
        if action=='withdraw':
            if kind=='source':
                _,source=await self._source(obj.id,False);source.status='withdrawn'
            else:obj.review_status='withdrawn'
        wf.state=next_state;wf.revision+=1;wf.updated_at=utcnow()
        self.audit(actor,'content.'+action,kind,target,rid,state=next_state,revision=wf.revision)
        await self.db.commit();return await self.detail(actor,kind,target)
    async def detail(self,actor,kind,target):
        await self.authorize(actor)
        if kind not in KINDS:raise AppError('CONTENT_KIND','内容类型无效',422)
        obj=await self.db.get(KINDS[kind],target)
        if not obj:raise AppError('CONTENT_NOT_FOUND','内容不存在',404)
        version,source=await self._source(obj.id if kind=='source' else obj.document_version_id,False)
        wf=await self.repo.workflow(kind,target)
        data={'id':obj.id,'kind':kind,'document_id':source.id,'document_version_id':version.id,'source_title':source.title,
            'source_ref':source.source_ref,'license_note':source.license_note,'source_status':source.status,
            'state':wf.state if wf else 'legacy','revision':wf.revision if wf else None,
            'author_id':wf.author_id if wf else None,'reviewer_id':wf.reviewer_id if wf else None,
            'review_note':wf.review_note if wf else None,'reviewed_at':wf.reviewed_at if wf else None}
        if kind=='source':
            chunks=(await self.db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.document_version_id==obj.id).order_by(KnowledgeChunk.created_at,KnowledgeChunk.id))).all()
            data.update(title=source.title,version=obj.version,parse_status=obj.parse_status,chunks=[{'id':c.id,'content':c.content,'locator':c.locator} for c in chunks])
        elif kind=='vocabulary':
            for key in ('lemma','part_of_speech','sense_key','definition','explanation','example','review_status'):data[key]=getattr(obj,key)
            data['relations']=[{'entry_id':r.to_entry_id,'type':r.relation_type} for r in (await self.db.scalars(select(VocabularyRelation).where(VocabularyRelation.from_entry_id==obj.id))).all()]
        else:
            for key in ('question_id','version','type','difficulty','stem','options','answer_key','explanation','review_status'):data[key]=getattr(obj,key)
            data['title']=(await self.db.get(Question,obj.question_id)).title
            data['knowledge_point_ids']=list((await self.db.scalars(select(QuestionKnowledge.knowledge_point_id).where(QuestionKnowledge.question_version_id==obj.id))).all())
        return data
    async def catalog(self,actor,kind,state,page,size):
        await self.authorize(actor)
        if kind not in KINDS:raise AppError('CONTENT_KIND','内容类型无效',422)
        model=KINDS[kind]
        stmt=select(model.id).join(DocumentVersion,model.document_version_id==DocumentVersion.id) if kind!='source' else select(model.id)
        stmt=stmt.join(SourceDocument,DocumentVersion.document_id==SourceDocument.id).where(SourceDocument.visibility=='public',SourceDocument.owner_id.is_(None),SourceDocument.status!='deleted')
        if state:stmt=stmt.join(ContentWorkflow,(ContentWorkflow.target_id==model.id)&(ContentWorkflow.kind==kind)).where(ContentWorkflow.state==state)
        ids=(await self.db.scalars(stmt.order_by(model.created_at.desc(),model.id).offset((page-1)*size).limit(size))).all()
        return [await self.detail(actor,kind,id) for id in ids]
    async def knowledge(self,actor):
        await self.authorize(actor)
        rows=(await self.db.execute(select(KnowledgePoint,SourceDocument).join(KnowledgeChunk,KnowledgePoint.chunk_id==KnowledgeChunk.id).join(DocumentVersion,KnowledgeChunk.document_version_id==DocumentVersion.id).join(SourceDocument,DocumentVersion.document_id==SourceDocument.id).where(SourceDocument.visibility=='public',SourceDocument.owner_id.is_(None),SourceDocument.status=='published',DocumentVersion.parse_status=='ready',KnowledgeChunk.index_status!='deleted').limit(200))).all()
        return [{'id':p.id,'name':p.name,'description':p.description,'active':p.active,'chunk_id':p.chunk_id,'source_title':d.title} for p,d in rows]
    async def new_knowledge(self,actor,cmd,rid):
        await management_lock(self.db);await self.authorize(actor)
        chunk=await self.db.get(KnowledgeChunk,cmd.chunk_id)
        if not chunk or chunk.index_status=='deleted':raise AppError('CHUNK_UNAVAILABLE','公共片段不存在',422)
        await self._source(chunk.document_version_id)
        obj=KnowledgePoint(**cmd.model_dump(),active=True);self.db.add(obj);await self.db.flush()
        self.audit(actor,'knowledge.create','knowledge',obj.id,rid);await self.db.commit();return {'id':obj.id}
    async def policies(self,actor):
        await self.authorize(actor,True)
        data=[]
        for key,default in DEFAULTS.items():
            row=await self.db.scalar(select(RuntimePolicy).where(RuntimePolicy.key==key).order_by(RuntimePolicy.version.desc()).limit(1))
            data.append({'key':key,'value':row.value if row else await RuntimePolicyService(self.db).get(key),'version':row.version if row else 0})
        cfg=get_settings()
        return {'policies':data,'model':{'provider':'DeepSeek','model':await RuntimePolicyService(self.db).get('deepseek_model'),'key_configured':bool(cfg.deepseek_api_key.get_secret_value()),'timeout_seconds':await RuntimePolicyService(self.db).get('deepseek_timeout_seconds'),'max_tokens':await RuntimePolicyService(self.db).get('deepseek_max_tokens')},'quota_counts_failed_calls':True}
    async def set_policy(self,actor,key,cmd,rid):
        await management_lock(self.db);await self.authorize(actor,True)
        if key not in DEFAULTS:raise AppError('POLICY_UNKNOWN','未知配置项',422)
        value=cmd.value
        valid=False
        if key=='review_intervals':valid=isinstance(value,list) and 1<=len(value)<=10 and all(type(n) is int and 1<=n<=365 for n in value) and sorted(set(value))==value and value[0]==1
        elif key.endswith('_enabled'):valid=type(value) is bool
        elif key.endswith('_daily_limit'):valid=type(value) is int and 1<=value<=10000
        elif key=='deepseek_timeout_seconds':valid=type(value) in (int,float) and 1<=value<=30
        elif key=='deepseek_max_tokens':valid=type(value) is int and 256<=value<=2000
        elif key=='deepseek_model':
            import re
            valid=isinstance(value,str) and bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,119}',value))
        if not valid:raise AppError('INVALID_POLICY','配置值无效：间隔须严格递增，额度须为1至10000整数',422)
        prior=await self.db.scalar(select(RuntimePolicy).where(RuntimePolicy.key==key).order_by(RuntimePolicy.version.desc()).limit(1))
        version=prior.version if prior else 0
        if version!=cmd.expected_version:raise AppError('STALE_POLICY','配置已更新，请刷新',409)
        obj=RuntimePolicy(key=key,value=value,version=version+1,actor_id=actor);self.db.add(obj)
        self.audit(actor,'policy.change','policy',key,rid,version=version+1,value=value)
        await self.db.commit();return {'key':key,'value':value,'version':version+1}
    async def tags(self,actor):
        await self.authorize(actor)
        return [{'id':t.id,'code':t.code,'name':t.name,'active':t.active} for t in (await self.db.scalars(select(ErrorTag).order_by(ErrorTag.code))).all()]
    async def new_tag(self,actor,cmd,rid):
        await management_lock(self.db);await self.authorize(actor,True)
        from sqlalchemy import or_
        if await self.db.scalar(select(ErrorTag.id).where(or_(ErrorTag.code==cmd.code,ErrorTag.name==cmd.name))):raise AppError('TAG_EXISTS','标签编码或名称已存在',409)
        tag=ErrorTag(**cmd.model_dump(),active=True);self.db.add(tag);await self.db.flush();self.audit(actor,'tag.create','tag',tag.id,rid)
        await self.db.commit();return {'id':tag.id}
    async def set_tag(self,actor,target,cmd,rid):
        await management_lock(self.db);await self.authorize(actor,True)
        tag=await self.db.get(ErrorTag,target)
        if not tag:raise AppError('TAG_NOT_FOUND','标签不存在',404)
        tag.active=cmd.active;self.audit(actor,'tag.state','tag',target,rid,active=cmd.active)
        await self.db.commit();return {'id':tag.id,'active':tag.active}
    async def audits(self,actor,page,size,actor_id=None,object_id=None,event_type=None):
        await self.authorize(actor,True)
        stmt=select(AuditEvent)
        if actor_id:stmt=stmt.where(AuditEvent.actor_id==actor_id)
        if event_type:stmt=stmt.where(AuditEvent.event_type==event_type)
        if object_id:stmt=stmt.where(AuditEvent.object_ref['id'].as_string()==object_id)
        rows=(await self.db.scalars(stmt.order_by(AuditEvent.created_at.desc(),AuditEvent.id).offset((page-1)*size).limit(size))).all()
        return [dict(id=r.id,actor_id=r.actor_id,event_type=r.event_type,object_ref=r.object_ref,result=r.result,summary=r.before_after_summary,request_id=r.request_id,created_at=r.created_at,retention_until=r.retention_until) for r in rows]


    async def test_model(self,actor,rid):
        import time
        from app.ai.deepseek import DeepSeekProvider
        await self.authorize(actor,True)
        service=RuntimePolicyService(self.db)
        # No real learner material is sent by this explicit administrator probe.
        await service.reserve(actor,'ai','probe:'+str(uuid4()))
        provider=await service.apply_provider(DeepSeekProvider(get_settings()))
        started=time.monotonic()
        try:
            reply=await provider.complete('Reply only with the JSON object {"ok":true}.',{'purpose':'administrator connectivity test'})
            result={'status':'available','model':reply.model,'token_usage':reply.token_usage}
        except AppError as exc:
            result={'status':'degraded','code':exc.code,'message':exc.message}
        result['latency_ms']=int((time.monotonic()-started)*1000)
        self.audit(actor,'model.test','model','deepseek',rid,status=result['status'],latency_ms=result['latency_ms'])
        await self.db.commit()
        return result
    async def set_knowledge(self,actor,target,cmd,rid):
        await management_lock(self.db);await self.authorize(actor,True)
        point=await self.db.get(KnowledgePoint,target)
        chunk=await self.db.get(KnowledgeChunk,point.chunk_id) if point else None
        if not chunk:raise AppError('KNOWLEDGE_NOT_FOUND','公共知识点不存在',404)
        await self._source(chunk.document_version_id,False)
        point.active=cmd.active;self.audit(actor,'knowledge.state','knowledge',target,rid,active=cmd.active)
        await self.db.commit();return {'id':point.id,'active':point.active}





