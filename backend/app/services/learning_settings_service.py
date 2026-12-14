from sqlalchemy import select

from app.core.time import utcnow
from app.models.learner_preferences import LearnerPreferences
from app.models.user import UserProfile
from app.repositories.user_lock import lock_active_user
from app.repositories.user_repo import UserRepository
from app.schemas.auth import ProfileVO


class LearningSettingsService:
    def __init__(self, session):
        self.session = session

    async def get(self, user):
        preferences = await self.session.get(LearnerPreferences, user.id)
        return self.serialize(user, preferences)

    @staticmethod
    def serialize(user, preferences):
        return {
            **ProfileVO.model_validate(user).model_dump(),
            'target_score': preferences.target_score if preferences else None,
            'weak_points': preferences.weak_points if preferences else '',
            'updated_at': preferences.updated_at if preferences else None,
        }

    async def update(self, user, cmd):
        # One user lock also serializes first preferences creation; existing daily snapshots stay unchanged.
        user = await lock_active_user(self.session, user.id)
        profile = cmd.model_dump(include={'display_name', 'target_date', 'daily_limit', 'paused'}, exclude_unset=True)
        if 'target_date' in profile:
            profile['clear_target_date'] = profile['target_date'] is None
        await UserRepository(self.session).update_profile(user, **profile)
        preferences = await self.session.get(LearnerPreferences, user.id)
        if preferences is None:
            preferences = LearnerPreferences(user_id=user.id)
            self.session.add(preferences)
        for field in ('target_score', 'weak_points'):
            if field in cmd.model_fields_set:
                setattr(preferences, field, getattr(cmd, field))
        preferences.updated_at = utcnow()
        await self.session.flush()
        result = self.serialize(user, preferences)
        await self.session.commit()
        return result
