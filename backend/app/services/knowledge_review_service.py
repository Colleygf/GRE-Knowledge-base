from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import select

from app.core.errors import AppError
from app.models.error_analysis import ErrorAnalysis
from app.models.knowledge import ErrorKnowledge, KnowledgePoint
from app.models.review import ReviewTask, ReviewResult, ReviewPlan, ReviewAllocation
from app.models.user import UserProfile
from app.repositories.user_lock import lock_active_user
from app.repositories.knowledge_repo import KnowledgeRepository
from app.services.knowledge_service import KnowledgeService
from app.services.review_schedule import first_due
from app.services.runtime_policy_service import RuntimePolicyService
from app.services.vocabulary_review_service import VocabularyReviewService


@dataclass
class KnowledgeDue:
    point_id: UUID
    due_date: date
    pending: bool
    task: ReviewTask | None
    result: ReviewResult | None
    analysis_id: UUID


class KnowledgeReviewService(VocabularyReviewService):
    """Same self-assessment completion, with a confirmed knowledge association as eligibility."""
    def __init__(self, db, now):
        super().__init__(db, now)
        self.repo = KnowledgeRepository(db)

    def associations(self, user_id):
        return select(ErrorKnowledge.knowledge_point_id, ErrorAnalysis).join(
            ErrorAnalysis, ErrorAnalysis.id == ErrorKnowledge.analysis_id).where(
            ErrorKnowledge.user_id == user_id, ErrorAnalysis.user_id == user_id,
            ErrorAnalysis.status == 'confirmed', ErrorAnalysis.is_current).order_by(
            ErrorAnalysis.confirmed_at.desc(), ErrorAnalysis.id)

    async def candidates(self, user_id):
        sources = {}
        for point_id, analysis in (await self.db.execute(self.associations(user_id))).all():
            sources.setdefault(point_id, analysis)
        visible = (await self.db.execute(self.repo.visible(user_id).where(
            KnowledgePoint.id.in_(sources), KnowledgePoint.active))).all() if sources else []
        previous, pending = {}, {}
        rows = (await self.db.execute(select(ReviewTask, ReviewResult).outerjoin(
            ReviewResult, ReviewResult.task_id == ReviewTask.id).where(ReviewTask.user_id == user_id,
            ReviewTask.knowledge_point_id.is_not(None)).order_by(ReviewResult.completed_date.desc(),
            ReviewResult.created_at.desc(), ReviewTask.id))).all()
        for task, result in rows:
            if task.status == 'pending': pending.setdefault(task.knowledge_point_id, task)
            if result: previous.setdefault(task.knowledge_point_id, (task,result))
        result = []
        for point, _, _, _ in visible:
            analysis = sources[point.id]
            if point.id in pending:
                task = pending[point.id]
                candidate = KnowledgeDue(point.id,task.due_date,True,task,None,analysis.id)
            else:
                task, prior = previous.get(point.id,(None,None))
                due = prior.next_due if prior else first_due(analysis.confirmed_at)
                candidate = KnowledgeDue(point.id,due,False,task,prior,analysis.id)
            if candidate.due_date <= self.date: result.append(candidate)
        return result

    async def create_task(self, plan, candidate):
        if candidate.pending: return candidate.task
        task = ReviewTask(user_id=plan.user_id,plan_id=plan.id,knowledge_point_id=candidate.point_id,
            analysis_id=candidate.analysis_id,due_date=candidate.due_date,created_at=self.now,
            reason='回顾已确认错因关联的知识点',success_streak=candidate.task.success_streak+1 if candidate.result and candidate.result.success else 0,
            dedup_key=f'{self.date}:knowledge:{candidate.point_id}',
            intervals_snapshot=await RuntimePolicyService(self.db).get('review_intervals'))
        self.db.add(task)
        await self.db.flush()
        return task

    async def owned_task(self,user_id,task_id):
        task = await self.db.scalar(select(ReviewTask).where(ReviewTask.id==task_id,
            ReviewTask.user_id==user_id,ReviewTask.knowledge_point_id.is_not(None)).with_for_update())
        if task is None: raise AppError('REVIEW_TASK_NOT_FOUND','知识点任务不存在或无权访问',404)
        return task

    async def executable_entry(self, task):
        plan=await self.db.scalar(select(ReviewPlan).where(ReviewPlan.user_id==task.user_id,ReviewPlan.plan_date==self.date))
        allocation=await self.db.get(ReviewAllocation,(plan.id,task.id)) if plan else None
        if allocation is None or task.status!='pending': raise AppError('VALIDATION_ERROR','此知识点任务不在今日待办中',422)
        stmt=self.repo.visible(task.user_id).where(KnowledgePoint.id==task.knowledge_point_id,KnowledgePoint.active)
        row=(await self.db.execute(stmt)).first()
        if row is None: raise AppError('REVIEW_CONTENT_UNAVAILABLE','知识点已停用或来源不可访问',409)
        await self.repo.lock_sources([row[3].id])
        row=(await self.db.execute(stmt.with_for_update(read=True,of=KnowledgePoint).execution_options(populate_existing=True))).first()
        linked=(await self.db.execute(self.associations(task.user_id).where(
            ErrorKnowledge.knowledge_point_id==task.knowledge_point_id).with_for_update(read=True,of=ErrorAnalysis))).first()
        if row is None or linked is None: raise AppError('REVIEW_CONTENT_UNAVAILABLE','知识点来源或当前错因关联已失效',409)
        return row

    async def reveal(self,user_id,task_id):
        await lock_active_user(self.db, user_id)
        task=await self.owned_task(user_id,task_id)
        return KnowledgeService.serialize(await self.executable_entry(task),user_id=user_id)
