from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.security import (
    generate_session_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.core.throttle import LoginThrottle, get_login_throttle
from app.core.time import ensure_aware, utcnow
from app.models.user import UserProfile
from app.repositories.session_repo import SessionRepository
from app.repositories.user_repo import UserRepository
from app.schemas.auth import LoginRequest, RegisterRequest


class AuthService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings | None = None,
        throttle: LoginThrottle | None = None,
    ) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.throttle = throttle or get_login_throttle()
        self.users = UserRepository(session)
        self.sessions = SessionRepository(session)

    async def register(self, cmd: RegisterRequest) -> UserProfile:
        if len(cmd.password) < self.settings.password_min_length:
            raise AppError(
                "VALIDATION_ERROR",
                f"密码至少 {self.settings.password_min_length} 位",
                400,
            )
        existing = await self.users.get_by_username(cmd.username)
        if existing is not None:
            raise AppError("AUTH_USERNAME_EXISTS", "用户名已存在", 409)
        try:
            user = await self.users.create(
                username=cmd.username,
                password_hash=hash_password(cmd.password),
                display_name=cmd.display_name,
                role="learner",
            )
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise AppError("AUTH_USERNAME_EXISTS", "用户名已存在", 409) from exc
        await self.session.refresh(user)
        return user

    async def login(self, cmd: LoginRequest) -> tuple[UserProfile, str, datetime]:
        self.throttle.ensure_allowed(cmd.username)
        user = await self.users.get_by_username(cmd.username)
        if user is None or not verify_password(user.password_hash, cmd.password):
            self.throttle.record_failure(cmd.username)
            raise AppError("AUTH_INVALID_CREDENTIALS", "用户名或密码错误", 401)
        if user.status != "active":
            self.throttle.record_failure(cmd.username)
            raise AppError("AUTH_ACCOUNT_DISABLED", "账号已被禁用", 403)

        self.throttle.clear(cmd.username)
        raw_token = generate_session_token()
        expires_at = utcnow() + timedelta(days=self.settings.session_ttl_days)
        await self.sessions.create(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=expires_at,
        )
        await self.session.commit()
        return user, raw_token, expires_at

    async def resolve(self, raw_token: str | None) -> UserProfile:
        if not raw_token:
            raise AppError("UNAUTHENTICATED", "未登录", 401)
        record = await self.sessions.get_by_token_hash(hash_token(raw_token))
        if record is None or record.revoked_at is not None:
            raise AppError("UNAUTHENTICATED", "登录状态已失效，请重新登录", 401)
        if ensure_aware(record.expires_at) <= utcnow():
            raise AppError("UNAUTHENTICATED", "登录已过期，请重新登录", 401)
        user = await self.users.get_by_id(record.user_id)
        if user is None or user.status != "active":
            raise AppError("UNAUTHENTICATED", "账号不可用", 401)
        return user

    async def logout(self, raw_token: str | None) -> None:
        if not raw_token:
            return
        record = await self.sessions.get_by_token_hash(hash_token(raw_token))
        if record is None:
            return
        await self.sessions.revoke(record)
        await self.session.commit()
