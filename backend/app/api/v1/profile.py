from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.auth import PauseRequest, ProfileUpdate, ProfileVO
from app.services.profile_service import ProfileService

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("")
async def get_profile(
    request: Request,
    user: UserProfile = Depends(get_current_user),
) -> dict:
    return envelope(request, ProfileVO.model_validate(user))


@router.patch("")
async def update_profile(
    cmd: ProfileUpdate,
    request: Request,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    updated = await ProfileService(db).update(user, cmd)
    return envelope(request, ProfileVO.model_validate(updated))


@router.post("/pause")
async def pause_profile(
    cmd: PauseRequest,
    request: Request,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    updated = await ProfileService(db).pause(user, cmd.paused)
    return envelope(request, ProfileVO.model_validate(updated))
