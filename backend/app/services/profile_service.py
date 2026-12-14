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
            clear_target_date="target_date" in cmd.model_fields_set and cmd.target_date is None,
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
