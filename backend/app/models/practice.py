import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base

json_type = JSON().with_variant(JSONB(), 'postgresql')


class Question(Base):
    __tablename__ = 'question'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class QuestionVersion(Base):
    __tablename__ = 'question_version'
    __table_args__ = (
        UniqueConstraint('question_id', 'version'),
        CheckConstraint("type IN ('TC','SE')"),
        CheckConstraint('version > 0'),
        CheckConstraint('difficulty IS NULL OR difficulty BETWEEN 1 AND 5', name='question_version_difficulty_range'),
        CheckConstraint("review_status IN ('draft','approved','withdrawn')"),
        CheckConstraint("review_status <> 'approved' OR reviewer_id IS NOT NULL AND reviewed_at IS NOT NULL"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('question.id'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    document_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('document_version.id'), index=True)
    type: Mapped[str] = mapped_column(String(2))
    difficulty: Mapped[int | None] = mapped_column(Integer)
    stem: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(json_type)
    answer_key: Mapped[list] = mapped_column(json_type)
    explanation: Mapped[str] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(String(16), default='draft')
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('user_profile.id'), index=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AttemptRecord(Base):
    __tablename__ = 'attempt_record'
    __table_args__ = (
        UniqueConstraint('user_id', 'submission_key'), UniqueConstraint('id', 'user_id'),
        CheckConstraint('elapsed_ms >= 0'),
        CheckConstraint("confidence IN ('high','medium','low')"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('user_profile.id'), index=True)
    question_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('question_version.id'), index=True)
    selected_answers: Mapped[list] = mapped_column(json_type)
    reasoning: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[str] = mapped_column(String(8), default='medium')
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)
    elapsed_ms: Mapped[int] = mapped_column(Integer, default=0)
    submission_key: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class QuestionBookmark(Base):
    __tablename__ = 'question_bookmark'
    __table_args__ = (UniqueConstraint('user_id', 'question_id'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('user_profile.id'), index=True)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('question.id'), index=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
