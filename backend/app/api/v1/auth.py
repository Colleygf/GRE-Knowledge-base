from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_bearer_token, get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.auth import LoginRequest, RegisterRequest, TokenVO, UserVO
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    cmd: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    user = await AuthService(db).register(cmd)
    return envelope(request, UserVO.model_validate(user), code="CREATED")


@router.post("/login")
async def login(
    cmd: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    user, raw_token, expires_at = await AuthService(db).login(cmd)
    data = TokenVO(
        token=raw_token,
        expires_at=expires_at,
        user=UserVO.model_validate(user),
    )
    return envelope(request, data)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    token: str | None = Depends(get_bearer_token),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await AuthService(db).logout(token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me")
async def me(
    request: Request,
    user: UserProfile = Depends(get_current_user),
) -> dict:
    return envelope(request, UserVO.model_validate(user))
