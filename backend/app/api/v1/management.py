from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_user
from app.api.envelope import envelope, get_request_id
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.management import RolePatch, SourceCreate, SourceVersionCreate, VocabularyDraft, QuestionDraft, ContentAction, PolicyPatch, TagCreate, TagPatch, KnowledgeDraft
from app.services.management_service import ManagementService

from functools import wraps
from app.core.errors import AppError
from app.services.audit_service import record_audit

def audited(function):
    @wraps(function)
    async def wrapper(*args,**kwargs):
        user=kwargs.get('user');db=kwargs.get('db');request=kwargs.get('request')
        actor=user.id if user else None
        try:return await function(*args,**kwargs)
        except AppError as error:
            if db is not None:
                await db.rollback()
                try:
                    record_audit(db,actor,'management.denied',{'operation':function.__name__},
                        {'code':error.code,'http_status':error.status_code},get_request_id(request),result='failure')
                    await db.commit()
                except Exception:
                    await db.rollback()
            raise
    return wrapper
router=APIRouter(prefix='/admin',tags=['management'])
Kind=Literal['source','vocabulary','question']
Action=Literal['submit','approve','reject','publish','withdraw']

@router.get('/me')
@audited
async def me(request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).me(user.id))
@router.get('/users')
@audited
async def users(request:Request,page:int=Query(1,ge=1),size:int=Query(20,ge=1,le=100),user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).users(user.id,page,size))
@router.patch('/users/{target}')
@audited
async def role(target:UUID,cmd:RolePatch,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).set_role(user.id,target,cmd,get_request_id(request)))
@router.post('/sources',status_code=201)
@audited
async def source(cmd:SourceCreate,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).new_source(user.id,cmd,get_request_id(request)))
@router.post('/sources/{document_id}/versions',status_code=201)
@audited
async def source_version(document_id:UUID,cmd:SourceVersionCreate,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).new_source_version(user.id,document_id,cmd,get_request_id(request)))
@router.post('/vocabulary',status_code=201)
@audited
async def vocabulary(cmd:VocabularyDraft,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).new_vocabulary(user.id,cmd,get_request_id(request)))
@router.post('/questions',status_code=201)
@audited
async def question(cmd:QuestionDraft,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).new_question(user.id,cmd,get_request_id(request)))
@router.get('/content/{kind}')
@audited
async def catalog(kind:Kind,request:Request,state:Literal['draft','submitted','approved','rejected','published','withdrawn']|None=None,page:int=Query(1,ge=1),size:int=Query(20,ge=1,le=100),user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).catalog(user.id,kind,state,page,size))
@router.get('/content/{kind}/{target}')
@audited
async def detail(kind:Kind,target:UUID,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).detail(user.id,kind,target))
@router.patch('/content/vocabulary/{target}')
@audited
async def edit_vocabulary(target:UUID,cmd:VocabularyDraft,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).edit(user.id,'vocabulary',target,cmd,get_request_id(request)))
@router.patch('/content/question/{target}')
@audited
async def edit_question(target:UUID,cmd:QuestionDraft,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).edit(user.id,'question',target,cmd,get_request_id(request)))
@router.post('/content/{kind}/{target}/{action}')
@audited
async def action(kind:Kind,target:UUID,action:Action,cmd:ContentAction,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).action(user.id,kind,target,action,cmd,get_request_id(request)))
@router.get('/knowledge')
@audited
async def knowledge(request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).knowledge(user.id))
@router.post('/knowledge',status_code=201)
@audited
async def create_knowledge(cmd:KnowledgeDraft,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).new_knowledge(user.id,cmd,get_request_id(request)))
@router.get('/policies')
@audited
async def policies(request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).policies(user.id))
@router.patch('/policies/{key}')
@audited
async def policy(key:str,cmd:PolicyPatch,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).set_policy(user.id,key,cmd,get_request_id(request)))
@router.get('/tags')
@audited
async def tags(request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).tags(user.id))
@router.post('/tags',status_code=201)
@audited
async def create_tag(cmd:TagCreate,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).new_tag(user.id,cmd,get_request_id(request)))
@router.patch('/tags/{target}')
@audited
async def tag(target:UUID,cmd:TagPatch,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).set_tag(user.id,target,cmd,get_request_id(request)))
@router.get('/audit')
@audited
async def audit(request:Request,page:int=Query(1,ge=1),size:int=Query(20,ge=1,le=100),actor_id:UUID|None=None,object_id:str|None=Query(None,max_length=100),event_type:str|None=Query(None,max_length=80),user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).audits(user.id,page,size,actor_id,object_id,event_type))

@router.post('/model/test')
@audited
async def model_test(request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).test_model(user.id,get_request_id(request)))
@router.patch('/knowledge/{target}')
@audited
async def update_knowledge(target:UUID,cmd:TagPatch,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).set_knowledge(user.id,target,cmd,get_request_id(request)))


@router.patch('/content/source/{target}')
@audited
async def edit_source(target:UUID,cmd:SourceCreate,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await ManagementService(db).edit(user.id,'source',target,cmd,get_request_id(request)))
