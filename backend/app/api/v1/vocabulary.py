from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.vocabulary import VocabularyStatePatch
from app.services.vocabulary_service import VocabularyService

router = APIRouter(prefix='/vocabulary', tags=['vocabulary'])


@router.get('')
async def catalog(request: Request, q: str = Query('', max_length=100), bookmarked: bool = False,
                  mastery: Literal['learning', 'mastered'] | None = None,
                  page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                  user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await VocabularyService(db).catalog(user.id, q.strip(), bookmarked, mastery, page, size))


@router.get('/{entry_id}')
async def detail(entry_id: UUID, request: Request, user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    return envelope(request, await VocabularyService(db).detail(user.id, entry_id))


@router.patch('/{entry_id}/state')
async def patch(entry_id: UUID, cmd: VocabularyStatePatch, request: Request,
                user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await VocabularyService(db).patch(user.id, entry_id, cmd))
