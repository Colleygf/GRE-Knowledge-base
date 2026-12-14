from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base


class LearnerPreferences(Base):
    __tablename__ = 'learner_preferences'
    __table_args__ = (CheckConstraint('target_score IS NULL OR target_score BETWEEN 260 AND 340'),)

    user_id: Mapped[UUID] = mapped_column(ForeignKey('user_profile.id'), primary_key=True)
    target_score: Mapped[int | None] = mapped_column()
    weak_points: Mapped[str] = mapped_column(String(1000), default='')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
