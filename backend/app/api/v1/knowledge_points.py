from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.knowledge import KnowledgePointCreate
from app.services.knowledge_service import KnowledgeService

router = APIRouter(prefix='/knowledge-points', tags=['knowledge points'])


@router.get('')
async def catalog(request: Request, q: str = Query('', max_length=150), document_id: UUID | None = None,
                  page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                  user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await KnowledgeService(db).catalog(user.id, q.strip(), document_id, page, size))


@router.post('', status_code=201)
async def create(cmd: KnowledgePointCreate, request: Request, user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    return envelope(request, await KnowledgeService(db).create(user.id, cmd), code='CREATED')


@router.get('/{point_id}')
async def detail(point_id: UUID, request: Request, user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    return envelope(request, await KnowledgeService(db).detail(user.id, point_id))


@router.post('/{point_id}/retire', status_code=204)
async def retire(point_id: UUID, user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await KnowledgeService(db).retire(user.id, point_id)
    return Response(status_code=204)
