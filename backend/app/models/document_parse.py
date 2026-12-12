from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base


class DocumentParseJob(Base):
    __tablename__ = 'document_parse_job'
    __table_args__ = (
        CheckConstraint('attempts >= 0'),
        CheckConstraint('(lease_until IS NULL) = (lease_token IS NULL)'),
        Index('document_parse_job_available', 'available_at'),
    )
    version_id: Mapped[UUID] = mapped_column(ForeignKey('document_version.id'), primary_key=True)
    attempts: Mapped[int] = mapped_column(default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[UUID | None] = mapped_column()

