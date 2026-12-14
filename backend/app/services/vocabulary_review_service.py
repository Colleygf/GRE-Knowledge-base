from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import select

from app.core.errors import AppError
from app.models.review import ReviewAllocation, ReviewPlan, ReviewResult, ReviewTask
from app.models.user import UserProfile
from app.repositories.user_lock import lock_active_user
from app.models.vocabulary import UserVocabulary
from app.repositories.vocabulary_repo import VocabularyRepository
from app.services.review_schedule import business_date, first_due, next_review
from app.services.runtime_policy_service import RuntimePolicyService


@dataclass
class VocabularyDue:
    entry_id: UUID
    due_date: date
    pending: bool
    task: ReviewTask | None
    result: ReviewResult | None


class VocabularyReviewService:
    def __init__(self, db, now):
        self.db = db
        self.now = now
        self.date = business_date(now)
        self.repo = VocabularyRepository(db)

    @staticmethod
    def eligible(row):
        return row is not None and row[3] is not None and row[3].bookmarked and row[3].mastery == 'learning'

    async def candidates(self, user_id):
        visible = (await self.db.execute(self.repo.visible(user_id).where(
            UserVocabulary.bookmarked.is_(True), UserVocabulary.mastery == 'learning'))).all()
        rows = (await self.db.execute(select(ReviewTask, ReviewResult).outerjoin(
            ReviewResult, ReviewResult.task_id == ReviewTask.id).where(
            ReviewTask.user_id == user_id, ReviewTask.entry_id.is_not(None)
        ).order_by(ReviewResult.completed_date.desc(), ReviewResult.created_at.desc(), ReviewTask.id))).all()
        pending, previous = {}, {}
        for task, result in rows:
            if task.status == 'pending':
                pending.setdefault(task.entry_id, task)
            if result is not None:
                previous.setdefault(task.entry_id, (task, result))
        candidates = []
        for entry, _, _, state in visible:
            if entry.id in pending:
                task = pending[entry.id]
                candidates.append(VocabularyDue(entry.id, task.due_date, True, task, None))
            else:
                task, result = previous.get(entry.id, (None, None))
                due = result.next_due if result else first_due(state.updated_at)
                candidates.append(VocabularyDue(entry.id, due, False, task, result))
        return [candidate for candidate in candidates if candidate.due_date <= self.date]

    async def create_task(self, plan, candidate):
        if candidate.pending:
            return candidate.task
        streak = candidate.task.success_streak + 1 if candidate.result and candidate.result.success else 0
        task = ReviewTask(user_id=plan.user_id, plan_id=plan.id, entry_id=candidate.entry_id,
            due_date=candidate.due_date, success_streak=streak, reason='根据收藏的学习中义项安排回忆自评',
            dedup_key=f'{self.date}:vocabulary:{candidate.entry_id}', created_at=self.now)
        task.intervals_snapshot = await RuntimePolicyService(self.db).get('review_intervals')
        self.db.add(task)
        await self.db.flush()
        return task

    async def owned_task(self, user_id, task_id):
        task = await self.db.scalar(select(ReviewTask).where(ReviewTask.id == task_id,
            ReviewTask.user_id == user_id, ReviewTask.entry_id.is_not(None)).with_for_update())
        if task is None:
            raise AppError('REVIEW_TASK_NOT_FOUND', '词汇复习任务不存在或无权访问', 404)
        return task

    async def executable_entry(self, task):
        plan = await self.db.scalar(select(ReviewPlan).where(
            ReviewPlan.user_id == task.user_id, ReviewPlan.plan_date == self.date))
        allocation = await self.db.get(ReviewAllocation, (plan.id, task.id)) if plan else None
        if allocation is None or task.status != 'pending':
            raise AppError('VALIDATION_ERROR', '此词汇任务当前不在今日待完成清单中', 422)
        row = await self.repo.entry(task.user_id, task.entry_id, lock=True)
        if not self.eligible(row):
            raise AppError('REVIEW_CONTENT_UNAVAILABLE', '义项已不可访问、已取消收藏或已标记掌握，请刷新计划', 409)
        return row

    async def reveal(self, user_id, task_id):
        await lock_active_user(self.db, user_id)
        task = await self.owned_task(user_id, task_id)
        row = await self.executable_entry(task)
        entry, version, source, _ = row
        # No siblings/relations: recall and self-assessment concern this fixed sense only.
        return dict(entry_id=entry.id, lemma=entry.lemma, part_of_speech=entry.part_of_speech,
                    definition=entry.definition, explanation=entry.explanation, example=entry.example,
                    source_title=source.title, version=version.version)

    @staticmethod
    def serialize_result(result):
        return dict(task_id=result.task_id, attempt_id=result.attempt_id, self_rating=result.self_rating,
                    success=result.success, completed_date=result.completed_date, next_due=result.next_due)

    async def complete(self, user_id, task_id, rating):
        await lock_active_user(self.db, user_id)
        task = await self.owned_task(user_id, task_id)
        existing = await self.db.scalar(select(ReviewResult).where(ReviewResult.task_id == task.id))
        if existing:
            if existing.self_rating != rating:
                raise AppError('REVIEW_COMPLETION_CONFLICT', '此任务已按另一自评完成，请刷新查看原结果', 409)
            return self.serialize_result(existing)
        await self.executable_entry(task)
        success = rating == 'remember'
        _, next_due = next_review(self.date, task.success_streak, success, task.intervals_snapshot)
        result = ReviewResult(user_id=user_id, task_id=task.id, self_rating=rating, success=success,
            completed_date=self.date, next_due=next_due, created_at=self.now)
        self.db.add(result)
        task.status = 'completed'
        await self.db.commit()
        return self.serialize_result(result)
