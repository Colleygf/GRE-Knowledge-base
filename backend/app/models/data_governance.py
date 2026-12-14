"""Original data_job/deletion_ledger mappings; no private payload in the ledger."""
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import DateTime, ForeignKey, String, Text, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.core.time import utcnow
from app.models.practice import json_type

class DataJob(Base):
    __tablename__ = 'data_job'
    __table_args__ = (CheckConstraint("kind IN ('export','delete')"), CheckConstraint("status IN ('pending','running','completed','failed')"))
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user_profile.id'), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(16), default='pending')
    download_token_hash: Mapped[str | None] = mapped_column(Text)
    storage_key: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class DeletionLedger(Base):
    __tablename__ = 'deletion_ledger'
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    subject_hash: Mapped[str] = mapped_column(Text)
    scope_ref: Mapped[dict] = mapped_column(json_type)
    access_revoked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    purge_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
