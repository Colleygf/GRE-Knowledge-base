from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base
from app.models.practice import json_type


class ReviewPlan(Base):
    __tablename__ = 'review_plan'
    __table_args__ = (UniqueConstraint('user_id', 'plan_date'), UniqueConstraint('id', 'user_id'))

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user_profile.id'))
    plan_date: Mapped[date] = mapped_column()
    daily_limit: Mapped[int] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReviewTask(Base):
    __tablename__ = 'review_task'
    __table_args__ = (
        UniqueConstraint('user_id', 'dedup_key'), UniqueConstraint('id', 'user_id'),
        ForeignKeyConstraint(['plan_id', 'user_id'], ['review_plan.id', 'review_plan.user_id']),
        ForeignKeyConstraint(['analysis_id', 'user_id'], ['error_analysis.id', 'error_analysis.user_id']),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column()
    plan_id: Mapped[UUID] = mapped_column()
    entry_id: Mapped[UUID | None] = mapped_column(ForeignKey('vocabulary_entry.id'))
    knowledge_point_id: Mapped[UUID | None] = mapped_column(ForeignKey('knowledge_point.id'))
    intervals_snapshot: Mapped[list] = mapped_column(json_type, default=lambda:[1,3,7,14,30], server_default='[1,3,7,14,30]')
    question_version_id: Mapped[UUID | None] = mapped_column(ForeignKey('question_version.id'))
    analysis_id: Mapped[UUID | None] = mapped_column()
    reason: Mapped[str] = mapped_column(Text)
    due_date: Mapped[date] = mapped_column()
    status: Mapped[str] = mapped_column(String(16), default='pending')
    success_streak: Mapped[int] = mapped_column(default=0)
    dedup_key: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReviewAllocation(Base):
    __tablename__ = 'review_allocation'
    __table_args__ = (
        ForeignKeyConstraint(['plan_id', 'user_id'], ['review_plan.id', 'review_plan.user_id']),
        ForeignKeyConstraint(['task_id', 'user_id'], ['review_task.id', 'review_task.user_id']),
    )

    user_id: Mapped[UUID] = mapped_column()
    plan_id: Mapped[UUID] = mapped_column(primary_key=True)
    task_id: Mapped[UUID] = mapped_column(primary_key=True)


class ReviewReminder(Base):
    __tablename__ = 'review_reminder'

    user_id: Mapped[UUID] = mapped_column(ForeignKey('user_profile.id'), primary_key=True)
    business_date: Mapped[date] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReviewResult(Base):
    __tablename__ = 'review_result'
    __table_args__ = (
        ForeignKeyConstraint(['task_id', 'user_id'], ['review_task.id', 'review_task.user_id']),
        ForeignKeyConstraint(['attempt_id', 'user_id'], ['attempt_record.id', 'attempt_record.user_id']),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column()
    task_id: Mapped[UUID] = mapped_column(unique=True)
    attempt_id: Mapped[UUID | None] = mapped_column()
    self_rating: Mapped[str | None] = mapped_column(String(16))
    success: Mapped[bool] = mapped_column()
    completed_date: Mapped[date] = mapped_column()
    next_due: Mapped[date] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


Index('review_result_unique_attempt', ReviewResult.attempt_id, unique=True,
      postgresql_where=ReviewResult.attempt_id.is_not(None),
      sqlite_where=ReviewResult.attempt_id.is_not(None))
