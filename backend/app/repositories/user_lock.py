"""Serialize a learner transaction with account revocation before child writes."""
from sqlalchemy import select
from app.core.errors import AppError
from app.models.user import UserProfile

async def lock_active_user(db, user_id):
    user = await db.scalar(select(UserProfile).where(
        UserProfile.id == user_id, UserProfile.status == 'active'
    ).with_for_update().execution_options(populate_existing=True))
    if user is None:
        raise AppError('ACCOUNT_INACTIVE', '账号已被停用或删除，请重新登录', 403)
    return user
