from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base


class FeedbackTicket(Base):
    __tablename__ = 'feedback_ticket'
    __table_args__ = (
        CheckConstraint('shared_excerpt IS NULL OR consented_at IS NOT NULL'),
        CheckConstraint("status IN ('open','closed')"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user_profile.id'), index=True)
    content: Mapped[str] = mapped_column(Text)
    shared_excerpt: Mapped[str | None] = mapped_column(Text)
    consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default='open')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
