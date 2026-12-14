from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.learning_settings import LearningSettingsUpdate
from app.services.learning_settings_service import LearningSettingsService

router = APIRouter(prefix='/learning-settings', tags=['learning-settings'])


@router.get('')
async def settings_get(request: Request, user: UserProfile = Depends(get_current_user),
                       db: AsyncSession = Depends(get_db)):
    return envelope(request, await LearningSettingsService(db).get(user))


@router.patch('')
async def settings_update(cmd: LearningSettingsUpdate, request: Request,
                          user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await LearningSettingsService(db).update(user, cmd))
