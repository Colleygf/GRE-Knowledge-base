from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from app.core.errors import AppError
from app.core.time import ensure_aware
from app.models.error_analysis import ErrorAnalysis
from app.models.practice import AttemptRecord, QuestionVersion
from app.models.knowledge import ErrorKnowledge, KnowledgePoint
from app.models.management import QuestionKnowledge
from app.models.review import ReviewAllocation, ReviewPlan, ReviewReminder, ReviewResult, ReviewTask
from app.models.user import UserProfile
from app.repositories.user_lock import lock_active_user
from app.models.vocabulary import VocabularyEntry
from app.repositories.practice_repo import PracticeRepository
from app.repositories.knowledge_repo import KnowledgeRepository
from app.services.grading_service import GradingService
from app.services.practice_service import PracticeService
from app.services.review_schedule import ReviewCandidate, business_date, due_candidates, first_due, next_review
from app.services.vocabulary_review_service import VocabularyReviewService
from app.services.knowledge_review_service import KnowledgeReviewService
from app.services.runtime_policy_service import RuntimePolicyService


class ReviewService:
    def __init__(self, db, now):
        self.db = db
        self.now = now
        self.date = business_date(now)
        self.questions = PracticeRepository(db)

    async def lock_user(self, user_id):
        return await lock_active_user(self.db, user_id)

    async def today_plan(self, user_id):
        return await self.db.scalar(select(ReviewPlan).where(
            ReviewPlan.user_id == user_id, ReviewPlan.plan_date == self.date))

    async def allocated(self, plan):
        if plan is None:
            return []
        rows = await self.db.execute(select(ReviewTask, ReviewResult).join(
            ReviewAllocation, ReviewAllocation.task_id == ReviewTask.id
        ).outerjoin(ReviewResult, ReviewResult.task_id == ReviewTask.id).where(
            ReviewAllocation.plan_id == plan.id, ReviewAllocation.user_id == plan.user_id
        ).order_by(ReviewTask.due_date, ReviewTask.id))
        return list(rows)

    @staticmethod
    def serialize_result(result):
        return {'task_id': result.task_id, 'attempt_id': result.attempt_id, 'success': result.success,
                'self_rating': result.self_rating,
                'completed_date': result.completed_date, 'next_due': result.next_due}

    async def today(self, user):
        plan = await self.today_plan(user.id)
        rows = await self.allocated(plan)
        versions = {}
        vocabulary = {}
        knowledge = {}
        if rows:
            version_rows = await self.db.execute(self.questions.visible_versions().where(
                QuestionVersion.id.in_([task.question_version_id for task, _ in rows])))
            versions = {version.id: {
                'title': question.title, 'type': version.type, 'stem': version.stem,
                'options': version.options,
            } for version, question in version_rows}
            repo = VocabularyReviewService(self.db, self.now).repo
            entries = (await self.db.execute(repo.visible(user.id).where(
                VocabularyEntry.id.in_([task.entry_id for task, _ in rows if task.entry_id])
            ))).all()
            for row in entries:
                entry, version, source, _ = row
                vocabulary[entry.id] = dict(lemma=entry.lemma, part_of_speech=entry.part_of_speech,
                    version=version.version, source_title=source.title,
                    available=VocabularyReviewService.eligible(row))
            service = KnowledgeReviewService(self.db, self.now)
            linked = {point_id for point_id, _ in (await self.db.execute(service.associations(user.id))).all()}
            point_rows = (await self.db.execute(service.repo.visible(user.id).where(
                KnowledgePoint.id.in_([task.knowledge_point_id for task, _ in rows if task.knowledge_point_id])
            ))).all()
            knowledge = {point.id: {'name': point.name, 'version': version.version,
                'source_title': source.title, 'available': point.active and point.id in linked}
                for point, _, version, source in point_rows}
        return {
            'date': self.date, 'daily_limit': plan.daily_limit if plan else user.daily_limit,
            'paused': user.paused, 'assigned_count': len(rows),
            'completed_count': sum(result is not None and result.completed_date == self.date for _, result in rows),
            'tasks': [{
                'id': task.id, 'question_version_id': task.question_version_id,
                'kind': 'knowledge' if task.knowledge_point_id else 'vocabulary' if task.entry_id else 'question', 'entry_id': task.entry_id,
                'knowledge_point_id': task.knowledge_point_id, 'knowledge': knowledge.get(task.knowledge_point_id),
                'vocabulary': vocabulary.get(task.entry_id),
                'analysis_id': task.analysis_id, 'due_date': task.due_date, 'reason': task.reason,
                'status': task.status, 'result': self.serialize_result(result) if result else None,
                'question': versions.get(task.question_version_id) if task.status == 'pending' else None,
            } for task, result in rows],
        }

    async def generate(self, user_id):
        user = await self.lock_user(user_id)
        plan = await self.today_plan(user_id)
        if plan is None and not user.paused:
            plan = ReviewPlan(user_id=user_id, plan_date=self.date, daily_limit=user.daily_limit)
            self.db.add(plan)
            await self.db.flush()
            await self.fill_plan(plan)
        await self.db.commit()
        return await self.today(user)

    async def claim_reminder(self, user_id):
        user = await self.lock_user(user_id)
        reminder = None
        if not user.paused and await self.db.get(ReviewReminder, (user_id, self.date)) is None:
            plan = await self.today_plan(user_id)
            if plan is None:
                queue, *_ = await self.plan_candidates(user_id, user.daily_limit)
                count = len(queue)
            else:
                snapshot = await self.today(user)
                count = sum(task['status'] == 'pending' and (
                    task['question'] is not None or (task['vocabulary'] or {}).get('available')
                    or (task['knowledge'] or {}).get('available') or False)
                    for task in snapshot['tasks'])
            if count:
                self.db.add(ReviewReminder(user_id=user_id, business_date=self.date, created_at=self.now))
                reminder = {'date': self.date, 'due_count': count}
        await self.db.commit()
        return reminder

    async def plan_candidates(self, user_id, daily_limit):
        available = self.questions.visible_versions().with_only_columns(
            QuestionVersion.id, maintain_column_froms=True)
        original_version = aliased(QuestionVersion)
        rows = await self.db.execute(select(
            ReviewTask, func.coalesce(original_version.question_id, QuestionVersion.question_id), ReviewResult
        ).join(
            QuestionVersion, QuestionVersion.id == ReviewTask.question_version_id
        ).outerjoin(ErrorAnalysis, (ErrorAnalysis.id == ReviewTask.analysis_id) &
                    (ErrorAnalysis.user_id == ReviewTask.user_id)
        ).outerjoin(AttemptRecord, (AttemptRecord.id == ErrorAnalysis.attempt_id) &
                    (AttemptRecord.user_id == ReviewTask.user_id)
        ).outerjoin(original_version, original_version.id == AttemptRecord.question_version_id
        ).outerjoin(ReviewResult, ReviewResult.task_id == ReviewTask.id).where(
            ReviewTask.user_id == user_id
        ).order_by(ReviewResult.completed_date.desc(), ReviewResult.created_at.desc(), ReviewTask.id))
        pending, latest = {}, {}
        for task, question_id, result in rows:
            if task.status == 'pending':
                pending.setdefault(question_id, task)
            if result is not None:
                latest.setdefault(question_id, (task, result))
        visible = set(await self.db.scalars(available))
        failures = dict((await self.db.execute(select(
            QuestionVersion.question_id, func.count()
        ).join(AttemptRecord, AttemptRecord.question_version_id == QuestionVersion.id).where(
            AttemptRecord.user_id == user_id, AttemptRecord.is_correct.is_(False)
        ).group_by(QuestionVersion.question_id))).all())
        candidates = [ReviewCandidate(question_id, task.due_date, True, failures.get(question_id, 0))
                      for question_id, task in pending.items() if task.question_version_id in visible]

        analyses = await self.db.execute(select(ErrorAnalysis, QuestionVersion).join(
            AttemptRecord, AttemptRecord.id == ErrorAnalysis.attempt_id
        ).join(QuestionVersion, QuestionVersion.id == AttemptRecord.question_version_id).where(
            ErrorAnalysis.user_id == user_id, ErrorAnalysis.is_current,
            ErrorAnalysis.status == 'confirmed', QuestionVersion.id.in_(available)
        ).order_by(ErrorAnalysis.confirmed_at.desc(), ErrorAnalysis.id))
        sources = {}
        for analysis, version in analyses:
            question_id = version.question_id
            if question_id in pending or question_id in sources:
                continue
            sources[question_id] = (analysis, version)
            previous = latest.get(question_id)
            due = previous[1].next_due if previous else first_due(analysis.confirmed_at)
            candidates.append(ReviewCandidate(question_id, due, False, failures.get(question_id, 0)))

        # One quota and one snapshot for both kinds. Existing daily plans are never refilled.
        vocabulary_service = VocabularyReviewService(self.db, self.now)
        vocabulary_due = await vocabulary_service.candidates(user_id)
        knowledge_service = KnowledgeReviewService(self.db, self.now)
        knowledge_due = await knowledge_service.candidates(user_id)
        queue = [('question', candidate, candidate.question_id)
                 for candidate in due_candidates(candidates, self.date, daily_limit, False)]
        queue.extend(('vocabulary', candidate, candidate.entry_id) for candidate in vocabulary_due)
        queue.extend(('knowledge', candidate, candidate.point_id) for candidate in knowledge_due)
        queue.sort(key=lambda item: (not item[1].pending, item[1].due_date, item[0],
                                    -getattr(item[1], 'error_count', 0), item[2]))
        return queue[:daily_limit], pending, latest, sources, vocabulary_service, knowledge_service

    async def fill_plan(self, plan):
        user_id = plan.user_id
        queue, pending, latest, sources, vocabulary_service, knowledge_service = await self.plan_candidates(
            user_id, plan.daily_limit)
        scheduled_questions = {
            task.question_version_id for task in pending.values()
        } | {version.id for _, version in sources.values()}
        for kind, candidate, _ in queue:
            if kind in ('vocabulary', 'knowledge'):
                service = vocabulary_service if kind == 'vocabulary' else knowledge_service
                task = await service.create_task(plan, candidate)
                self.db.add(ReviewAllocation(user_id=user_id, plan_id=plan.id, task_id=task.id))
                continue
            task = pending.get(candidate.question_id)
            if task is None:
                analysis, version = sources[candidate.question_id]
                previous = latest.get(candidate.question_id)
                streak = previous[0].success_streak + 1 if previous and previous[1].success else 0
                alternative = await self.alternative_version(user_id, analysis.id, version.question_id,
                                                             scheduled_questions)
                if alternative is not None:
                    scheduled_questions.add(alternative)
                task = ReviewTask(
                    user_id=user_id, plan_id=plan.id, question_version_id=alternative or version.id,
                    analysis_id=analysis.id, due_date=candidate.due_date, success_streak=streak,
                    reason='练习同一知识点的另一道已审核题目' if alternative else '根据已确认的错因安排复习',
                    created_at=self.now,
                    intervals_snapshot=await RuntimePolicyService(self.db).get('review_intervals'),
                    dedup_key=f'{self.date}:question:{candidate.question_id}')
                self.db.add(task)
                await self.db.flush()
            self.db.add(ReviewAllocation(user_id=user_id, plan_id=plan.id, task_id=task.id))

    async def alternative_version(self, user_id, analysis_id, original_question_id, excluded_versions):
        knowledge = KnowledgeRepository(self.db)
        points = knowledge.current(knowledge.visible(user_id)).with_only_columns(
            KnowledgePoint.id, maintain_column_froms=True).join(
            ErrorKnowledge, ErrorKnowledge.knowledge_point_id == KnowledgePoint.id
        ).where(ErrorKnowledge.analysis_id == analysis_id, ErrorKnowledge.user_id == user_id,
                KnowledgePoint.active)
        excluded_questions = select(QuestionVersion.question_id).where(
            QuestionVersion.id.in_(excluded_versions))
        matches = self.questions.available().with_only_columns(
            QuestionVersion.id, maintain_column_froms=True).join(
            QuestionKnowledge, QuestionKnowledge.question_version_id == QuestionVersion.id
        ).where(QuestionKnowledge.knowledge_point_id.in_(points),
                QuestionVersion.question_id != original_question_id,
                QuestionVersion.question_id.not_in(excluded_questions))
        return await self.db.scalar(matches.order_by(QuestionVersion.question_id, QuestionVersion.id).limit(1))

    async def owned_task(self, user_id, task_id):
        task = await self.db.scalar(select(ReviewTask).where(
            ReviewTask.id == task_id, ReviewTask.user_id == user_id,
            ReviewTask.question_version_id.is_not(None)).with_for_update())
        if task is None:
            raise AppError('REVIEW_TASK_NOT_FOUND', '复习任务不存在或无权访问', 404)
        return task

    async def executable_version(self, task):
        plan = await self.today_plan(task.user_id)
        allocation = await self.db.get(ReviewAllocation, (plan.id, task.id)) if plan else None
        if allocation is None or task.status != 'pending':
            raise AppError('VALIDATION_ERROR', '此任务当前不在今日待完成清单中', 422)
        version = await self.db.scalar(self.questions.visible_versions().where(
            QuestionVersion.id == task.question_version_id))
        if version is None:
            raise AppError('REVIEW_CONTENT_UNAVAILABLE', '复习题已下架或不可访问', 409)
        return version

    async def attempt(self, user_id, task_id, command):
        await self.lock_user(user_id)
        task = await self.owned_task(user_id, task_id)
        version = await self.executable_version(task)
        if version.id != command.question_version_id:
            raise AppError('VALIDATION_ERROR', '作答题目版本与复习任务不一致', 422)
        practice = PracticeService(self.db)
        task_created_at = ensure_aware(task.created_at)
        existing = await self.questions.by_key(user_id, command.submission_key)
        if existing:
            if ensure_aware(existing.created_at) < task_created_at:
                raise AppError('VALIDATION_ERROR', '此作答早于复习任务', 422)
            return await practice.replay(user_id, existing, command)
        correct, selected = GradingService.grade(
            version.type, version.options, version.answer_key, command.selected_answers)
        attempt = AttemptRecord(
            user_id=user_id, question_version_id=version.id, selected_answers=selected,
            reasoning=command.reasoning, confidence=command.confidence, is_correct=correct,
            elapsed_ms=command.elapsed_ms, submission_key=command.submission_key, created_at=self.now)
        self.db.add(attempt)
        try:
            await self.db.commit()
        except IntegrityError:
            await self.db.rollback()
            existing = await self.questions.by_key(user_id, command.submission_key)
            if existing is None:
                raise
            if ensure_aware(existing.created_at) < task_created_at:
                raise AppError('VALIDATION_ERROR', '此作答早于复习任务', 422)
            return await practice.replay(user_id, existing, command)
        return await practice.result(user_id, attempt.id)

    async def complete(self, user_id, task_id, attempt_id):
        await self.lock_user(user_id)
        task = await self.owned_task(user_id, task_id)
        original = await self.db.scalar(select(ReviewResult).where(ReviewResult.task_id == task.id))
        if original:
            return self.serialize_result(original)
        await self.executable_version(task)
        attempt = await self.db.scalar(select(AttemptRecord).where(
            AttemptRecord.id == attempt_id, AttemptRecord.user_id == user_id,
            AttemptRecord.question_version_id == task.question_version_id,
            AttemptRecord.created_at >= task.created_at))
        used = await self.db.scalar(select(ReviewResult.id).where(ReviewResult.attempt_id == attempt_id))
        if attempt is None or used is not None:
            raise AppError('VALIDATION_ERROR', '请选择该复习任务的新作答', 422)
        _, next_due = next_review(self.date, task.success_streak, attempt.is_correct, task.intervals_snapshot)
        result = ReviewResult(user_id=user_id, task_id=task.id, attempt_id=attempt.id,
                              success=attempt.is_correct, completed_date=self.date, next_due=next_due)
        self.db.add(result)
        task.status = 'completed'
        await self.db.commit()
        return self.serialize_result(result)
