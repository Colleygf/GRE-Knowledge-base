from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base
from app.models.practice import json_type


class ErrorTag(Base):
    __tablename__ = 'error_tag'

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ErrorAnalysis(Base):
    __tablename__ = 'error_analysis'
    __table_args__ = (
        ForeignKeyConstraint(['attempt_id', 'user_id'], ['attempt_record.id', 'attempt_record.user_id']),
        UniqueConstraint('attempt_id', 'version'),
        UniqueConstraint('id', 'user_id'),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column()
    attempt_id: Mapped[UUID] = mapped_column()
    version: Mapped[int] = mapped_column()
    candidate_labels: Mapped[list] = mapped_column(json_type, default=list, server_default='[]')
    evidence_refs: Mapped[list] = mapped_column(json_type, default=list, server_default='[]')
    status: Mapped[str] = mapped_column(String(16))
    is_current: Mapped[bool] = mapped_column()
    model_version: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    comment: Mapped[str | None] = mapped_column(Text)
    disposition_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AnalysisLabel(Base):
    __tablename__ = 'analysis_label'
    __table_args__ = (
        ForeignKeyConstraint(['analysis_id', 'user_id'], ['error_analysis.id', 'error_analysis.user_id']),
        ForeignKeyConstraint(['tag_id'], ['error_tag.id']),
        UniqueConstraint('analysis_id', 'tag_id'),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column()
    analysis_id: Mapped[UUID] = mapped_column()
    tag_id: Mapped[UUID] = mapped_column()
    is_primary: Mapped[bool] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


Index('one_current_analysis', ErrorAnalysis.attempt_id, unique=True,
      postgresql_where=ErrorAnalysis.is_current, sqlite_where=ErrorAnalysis.is_current)
Index('one_primary_label', AnalysisLabel.analysis_id, unique=True,
      postgresql_where=AnalysisLabel.is_primary, sqlite_where=AnalysisLabel.is_primary)
