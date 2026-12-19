from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.qa_provider import QAProvider, get_qa_provider
from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.qa import QARequest
from app.services.qa_service import QAService

router = APIRouter(tags=['knowledge QA'])


@router.post('/qa')
async def ask(command: QARequest, request: Request, user: UserProfile = Depends(get_current_user),
              db: AsyncSession = Depends(get_db), provider: QAProvider = Depends(get_qa_provider)):
    return envelope(request, await QAService(db, provider).ask(user.id, command, request.state.request_id))


@router.get('/qa')
async def history(request: Request, page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=50),
                  user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await QAService(db).history(user.id, page, size))


@router.get('/qa/{qa_id}')
async def detail(qa_id: UUID, request: Request, user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    return envelope(request, await QAService(db).detail(user.id, qa_id))
