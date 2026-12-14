from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base


class KnowledgePoint(Base):
    __tablename__ = 'knowledge_point'
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    chunk_id: Mapped[UUID] = mapped_column(ForeignKey('knowledge_chunk.id'), index=True)
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ErrorKnowledge(Base):
    __tablename__ = 'error_knowledge'
    __table_args__ = (
        UniqueConstraint('analysis_id', 'knowledge_point_id'),
        ForeignKeyConstraint(['analysis_id', 'user_id'], ['error_analysis.id', 'error_analysis.user_id']),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user_profile.id'), index=True)
    analysis_id: Mapped[UUID] = mapped_column(index=True)
    knowledge_point_id: Mapped[UUID] = mapped_column(ForeignKey('knowledge_point.id'), index=True)
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
