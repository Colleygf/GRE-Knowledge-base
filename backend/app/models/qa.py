from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base
from app.models.practice import json_type


class QARecord(Base):
    __tablename__ = 'qa_record'
    __table_args__ = (
        UniqueConstraint('id', 'user_id'),
        CheckConstraint("status IN ('pending','completed','insufficient','failed')"),
        CheckConstraint('latency_ms >= 0'),
        CheckConstraint("status <> 'completed' OR (answer IS NOT NULL AND model_version IS NOT NULL AND prompt_version IS NOT NULL)"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user_profile.id'), index=True)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default='pending')
    model_version: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column()
    token_usage: Mapped[dict | None] = mapped_column(json_type)
    request_id: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class QAScope(Base):
    __tablename__ = 'qa_scope'
    __table_args__ = (
        UniqueConstraint('qa_id', 'document_version_id'),
        ForeignKeyConstraint(['qa_id', 'user_id'], ['qa_record.id', 'qa_record.user_id']),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user_profile.id'))
    qa_id: Mapped[UUID] = mapped_column()
    document_version_id: Mapped[UUID] = mapped_column(ForeignKey('document_version.id'))
    source_title: Mapped[str | None] = mapped_column(Text)
    source_ref: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class QACitation(Base):
    __tablename__ = 'qa_citation'
    __table_args__ = (
        UniqueConstraint('qa_id', 'ordinal'), CheckConstraint('ordinal > 0'),
        ForeignKeyConstraint(['qa_id', 'user_id'], ['qa_record.id', 'qa_record.user_id']),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user_profile.id'))
    qa_id: Mapped[UUID] = mapped_column()
    chunk_id: Mapped[UUID] = mapped_column(ForeignKey('knowledge_chunk.id'))
    locator: Mapped[dict] = mapped_column(json_type)
    ordinal: Mapped[int] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
