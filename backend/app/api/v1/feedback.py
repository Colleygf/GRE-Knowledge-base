from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.feedback import FeedbackSubmit
from app.services.feedback_service import FeedbackService

router = APIRouter(tags=['feedback'])


@router.post('/feedback', status_code=201)
async def submit(command: FeedbackSubmit, request: Request, user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    return envelope(request, await FeedbackService(db).create(user.id, command))


@router.get('/feedback')
async def history(request: Request, page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                  user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await FeedbackService(db).list(user, page, size))


@router.get('/admin/feedback')
async def inbox(request: Request, page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await FeedbackService(db).list(user, page, size, management=True))
