import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base


class SourceDocument(Base):
    __tablename__ = 'source_document'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('user_profile.id'), index=True)
    title: Mapped[str] = mapped_column(String(200))
    source_ref: Mapped[str] = mapped_column(Text)
    license_note: Mapped[str | None] = mapped_column(Text)
    metadata_history: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), 'postgresql'), default=list, server_default=text("'[]'"))
    visibility: Mapped[str] = mapped_column(String(16), default='private')
    status: Mapped[str] = mapped_column(String(16), default='draft')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DocumentVersion(Base):
    __tablename__ = 'document_version'
    __table_args__ = (UniqueConstraint('document_id', 'version'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('source_document.id'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    file_hash: Mapped[str] = mapped_column(Text)
    storage_key: Mapped[str] = mapped_column(Text)
    format: Mapped[str] = mapped_column(String(12))
    parse_status: Mapped[str] = mapped_column(String(16), default='pending')
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class KnowledgeChunk(Base):
    __tablename__ = 'knowledge_chunk'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('document_version.id'), index=True)
    content: Mapped[str] = mapped_column(Text)
    locator: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), 'postgresql'))
    index_status: Mapped[str] = mapped_column(String(16), default='pending')
    embedding_version: Mapped[str | None] = mapped_column(Text)
    vector_key: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
