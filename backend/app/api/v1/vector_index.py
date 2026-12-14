from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,Query,Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.core.errors import AppError
from app.db.session import get_db
from app.models.user import UserProfile
from app.services.vector_index_service import VectorIndexService
router=APIRouter(tags=['lexical-vector-index'])
@router.get('/knowledge/retrieval')
async def retrieval(request:Request,q:str=Query(min_length=1,max_length=200),mode:Literal['keyword','vector','hybrid']='hybrid',limit:int=Query(10,ge=1,le=100),document_ids:list[UUID]|None=Query(None),user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    if not q.strip() or document_ids is not None and (not 1<=len(document_ids)<=10 or len(document_ids)!=len(set(document_ids))):raise AppError('INVALID_SEARCH','检索内容及资料范围无效',422)
    return envelope(request,await VectorIndexService(db).search(user,q.strip(),mode,limit,document_ids))
@router.post('/documents/{document_id}/index/rebuild')
async def rebuild(document_id:UUID,request:Request,user:UserProfile=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    return envelope(request,await VectorIndexService(db).rebuild(user,document_id))
