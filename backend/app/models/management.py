"""Management mappings; existing audit table plus migration 004 delivery tables."""
from datetime import date, datetime
from uuid import UUID, uuid4
from sqlalchemy import Date, DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint, CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.time import utcnow
from app.db.base import Base
from app.models.practice import json_type

class AuditEvent(Base):
    __tablename__ = 'audit_event'
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey('user_profile.id'), index=True)
    event_type: Mapped[str] = mapped_column(String(80))
    object_ref: Mapped[dict] = mapped_column(json_type)
    result: Mapped[str] = mapped_column(String(16), default='success')
    before_after_summary: Mapped[dict] = mapped_column(json_type)
    request_id: Mapped[str] = mapped_column(String(100))
    retention_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class ContentWorkflow(Base):
    __tablename__ = 'content_workflow'
    __table_args__ = (UniqueConstraint('kind', 'target_id'),
        CheckConstraint("kind IN ('source','vocabulary','question')"),
        CheckConstraint("state IN ('draft','submitted','approved','rejected','published','withdrawn')"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(String(16))
    target_id: Mapped[UUID] = mapped_column(index=True)
    author_id: Mapped[UUID | None] = mapped_column(ForeignKey('user_profile.id'))
    state: Mapped[str] = mapped_column(String(16), default='draft')
    revision: Mapped[int] = mapped_column(Integer, default=1)
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey('user_profile.id'))
    review_note: Mapped[str | None] = mapped_column(String(500))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class RuntimePolicy(Base):
    __tablename__ = 'config_version'
    __table_args__ = (UniqueConstraint('config_key', 'version'), CheckConstraint('version > 0'))
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    key: Mapped[str] = mapped_column('config_key', String(80))
    version: Mapped[int] = mapped_column(Integer)
    value: Mapped[dict | list | int | bool] = mapped_column('settings', json_type)
    secret_ref: Mapped[str | None] = mapped_column(String)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey('user_profile.id'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class RuntimeQuotaReservation(Base):
    __tablename__ = 'runtime_quota_reservation'
    __table_args__ = (UniqueConstraint('user_id','feature','request_key'), CheckConstraint("feature IN ('ai','qa')"))
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(index=True)
    feature: Mapped[str] = mapped_column(String(8))
    request_key: Mapped[str] = mapped_column(String(100))
    usage_date: Mapped[date] = mapped_column(Date)
    call_metadata: Mapped[dict | None] = mapped_column(
        JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), 'postgresql'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class QuestionKnowledge(Base):
    __tablename__ = 'question_knowledge'
    __table_args__ = (UniqueConstraint('question_version_id','knowledge_point_id'),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    question_version_id: Mapped[UUID] = mapped_column(ForeignKey('question_version.id'), index=True)
    knowledge_point_id: Mapped[UUID] = mapped_column(ForeignKey('knowledge_point.id'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


