"""Mappings of the three vocabulary tables in 01_schema.sql; no schema migration."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base


class VocabularyEntry(Base):
    __tablename__ = 'vocabulary_entry'
    __table_args__ = (
        UniqueConstraint('document_version_id', 'sense_key'),
        CheckConstraint("review_status IN ('draft','approved','withdrawn')"),
        CheckConstraint("review_status <> 'approved' OR reviewer_id IS NOT NULL AND reviewed_at IS NOT NULL"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('document_version.id'), index=True)
    lemma: Mapped[str] = mapped_column(String(100))
    part_of_speech: Mapped[str] = mapped_column(String(30))
    sense_key: Mapped[str] = mapped_column(String(100))
    definition: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str | None] = mapped_column(Text)
    example: Mapped[str | None] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(String(16), default='draft')
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('user_profile.id'), index=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class VocabularyRelation(Base):
    __tablename__ = 'vocabulary_relation'
    __table_args__ = (
        UniqueConstraint('from_entry_id', 'to_entry_id', 'relation_type'),
        CheckConstraint('from_entry_id <> to_entry_id'),
        CheckConstraint("relation_type IN ('synonym','antonym','confusable')"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    from_entry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('vocabulary_entry.id'), index=True)
    to_entry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('vocabulary_entry.id'), index=True)
    relation_type: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UserVocabulary(Base):
    __tablename__ = 'user_vocabulary'
    __table_args__ = (UniqueConstraint('user_id', 'entry_id'),
                      CheckConstraint("mastery IN ('learning','mastered')"))
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('user_profile.id'), index=True)
    entry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('vocabulary_entry.id'), index=True)
    bookmarked: Mapped[bool] = mapped_column(Boolean, default=True)
    mastery: Mapped[str] = mapped_column(String(16), default='learning')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
