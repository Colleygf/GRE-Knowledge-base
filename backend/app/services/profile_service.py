from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import UserProfile
from app.repositories.user_repo import UserRepository
from app.schemas.auth import ProfileUpdate


class ProfileService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.users = UserRepository(session)

    async def get(self, user: UserProfile) -> UserProfile:
        return user

    async def update(self, user: UserProfile, cmd: ProfileUpdate) -> UserProfile:
        await self.users.update_profile(
            user,
            display_name=cmd.display_name,
            target_date=cmd.target_date,
            daily_limit=cmd.daily_limit,
            paused=cmd.paused,
        )
        await self.session.commit()
        await self.session.refresh(user)
        return user

    async def pause(self, user: UserProfile, paused: bool) -> UserProfile:
        await self.users.update_profile(user, paused=paused)
        await self.session.commit()
        await self.session.refresh(user)
        return user
