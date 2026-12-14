import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import UserProfile
from app.repositories.user_lock import lock_active_user


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_username(self, username: str) -> UserProfile | None:
        result = await self.session.execute(
            select(UserProfile).where(UserProfile.username == username)
        )
        return result.scalar_one_or_none()

    async def get_by_id(self, user_id: uuid.UUID) -> UserProfile | None:
        return await self.session.get(UserProfile, user_id)

    async def create(
        self,
        *,
        username: str,
        password_hash: str,
        display_name: str,
        role: str = "learner",
    ) -> UserProfile:
        user = UserProfile(
            username=username,
            password_hash=password_hash,
            display_name=display_name,
            role=role,
            status="active",
            daily_limit=20,
            paused=False,
        )
        self.session.add(user)
        await self.session.flush()
        return user

    async def update_profile(
        self,
        user: UserProfile,
        *,
        display_name: str | None = None,
        target_date: date | None = None,
        clear_target_date: bool = False,
        daily_limit: int | None = None,
        paused: bool | None = None,
    ) -> UserProfile:
        user = await lock_active_user(self.session, user.id)
        if display_name is not None:
            user.display_name = display_name
        if clear_target_date or target_date is not None:
            user.target_date = target_date
        if daily_limit is not None:
            user.daily_limit = daily_limit
        if paused is not None:
            user.paused = paused
        await self.session.flush()
        return user
