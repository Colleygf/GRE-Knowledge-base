from datetime import date, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.core.time import utcnow
from app.db.session import get_db
from app.models.user import UserProfile
from app.services.learning_report_service import learning_report

router = APIRouter(prefix='/reports', tags=['reports'])


@router.get('')
async def report_get(request: Request, start_date: date | None = None, end_date: date | None = None,
                     page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                     user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db),
                     now: datetime = Depends(utcnow)):
    return envelope(request, await learning_report(db, user.id, now, start_date, end_date, page, size))
