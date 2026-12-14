from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.core.time import utcnow
from app.db.session import get_db
from app.models.user import UserProfile
from app.services.vocabulary_review_service import VocabularyReviewService

router = APIRouter(tags=['review'])


class VocabularyReviewCompletion(BaseModel):
    model_config = ConfigDict(extra='forbid')
    self_rating: Literal['remember', 'vague', 'forgot']


@router.get('/review/tasks/{task_id}/vocabulary')
async def reveal(task_id: UUID, request: Request, user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db), now: datetime = Depends(utcnow)):
    return envelope(request, await VocabularyReviewService(db, now).reveal(user.id, task_id))


@router.post('/review/tasks/{task_id}/vocabulary/complete')
async def complete(task_id: UUID, command: VocabularyReviewCompletion, request: Request,
                   user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db),
                   now: datetime = Depends(utcnow)):
    return envelope(request, await VocabularyReviewService(db, now).complete(user.id, task_id, command.self_rating))
