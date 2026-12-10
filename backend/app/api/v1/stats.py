from datetime import date, datetime

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.core.time import utcnow
from app.db.session import get_db
from app.models.user import UserProfile
from app.services.stats_service import overview

router = APIRouter(tags=['statistics'])


@router.get('/stats/overview')
async def stats_overview(request: Request, start_date: date | None = None, end_date: date | None = None,
                         user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db),
                         now: datetime = Depends(utcnow)):
    return envelope(request, await overview(db, user.id, now, start_date, end_date))
