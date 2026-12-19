from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.core.time import utcnow
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.practice import AttemptSubmit
from app.services.review_service import ReviewService

router = APIRouter(tags=['review'])


class ReviewCompletion(BaseModel):
    model_config = ConfigDict(extra='forbid')
    attempt_id: UUID


@router.get('/review/today')
async def today(request: Request, user: UserProfile = Depends(get_current_user),
                db: AsyncSession = Depends(get_db), now: datetime = Depends(utcnow)):
    return envelope(request, await ReviewService(db, now).today(user))


@router.post('/review/reminders/claim')
async def claim_reminder(request: Request, user: UserProfile = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db), now: datetime = Depends(utcnow)):
    return envelope(request, await ReviewService(db, now).claim_reminder(user.id))


@router.post('/review/plans/generate')
async def generate(request: Request, user: UserProfile = Depends(get_current_user),
                   db: AsyncSession = Depends(get_db), now: datetime = Depends(utcnow)):
    return envelope(request, await ReviewService(db, now).generate(user.id))


@router.post('/review/tasks/{task_id}/attempts')
async def attempt(task_id: UUID, command: AttemptSubmit, request: Request,
                  user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db),
                  now: datetime = Depends(utcnow)):
    return envelope(request, await ReviewService(db, now).attempt(user.id, task_id, command))


@router.post('/review/tasks/{task_id}/complete')
async def complete(task_id: UUID, command: ReviewCompletion, request: Request,
                   user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db),
                   now: datetime = Depends(utcnow)):
    return envelope(request, await ReviewService(db, now).complete(user.id, task_id, command.attempt_id))
