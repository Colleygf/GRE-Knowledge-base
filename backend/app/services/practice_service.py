from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError
from app.core.time import ensure_aware
from app.models.practice import AttemptRecord, Question, QuestionVersion, QuestionBookmark
from app.repositories.practice_repo import PracticeRepository
from app.services.grading_service import GradingService


class PracticeService:
    def __init__(self, db):
        self.db = db
        self.repo = PracticeRepository(db)

    async def list_questions(self, user_id, kind, bookmarked, page, size):
        stmt = self.repo.available()
        if kind:
            stmt = stmt.where(QuestionVersion.type == kind)
        saved = select(QuestionBookmark.question_id).where(QuestionBookmark.user_id == user_id)
        if bookmarked:
            stmt = stmt.where(Question.id.in_(saved))
        rows = (await self.db.execute(stmt.order_by(Question.created_at, Question.id).offset(
            (page - 1) * size).limit(size))).all()
        bookmarks = set((await self.db.scalars(saved)).all())
        data = []
        for version, question in rows:
            GradingService.validate_question(version.type, version.options, version.answer_key)
            data.append({'id': question.id, 'question_version_id': version.id, 'title': question.title,
                'version': version.version, 'type': version.type, 'stem': version.stem,
                'options': version.options, 'bookmarked': question.id in bookmarks})
        return data

    async def result(self, user_id, attempt_id):
        row = (await self.db.execute(select(AttemptRecord, QuestionVersion, Question).join(
            QuestionVersion, AttemptRecord.question_version_id == QuestionVersion.id).join(
            Question, QuestionVersion.question_id == Question.id).where(
            AttemptRecord.id == attempt_id, AttemptRecord.user_id == user_id))).first()
        if row is None:
            raise AppError('ATTEMPT_NOT_FOUND', '作答记录不存在或无权访问', 404)
        attempt, version, question = row
        correct = [[version.options[n][index]] for n, index in enumerate(version.answer_key)] if version.type == 'TC' else [
            [version.options[0][index] for index in sorted(version.answer_key)]]
        return {'id': attempt.id, 'question_id': question.id, 'question_version_id': version.id,
            'title': question.title, 'version': version.version, 'type': version.type,
            'stem': version.stem, 'options': version.options,
            'selected_answers': attempt.selected_answers, 'correct_answers': correct,
            'is_correct': attempt.is_correct, 'reasoning': attempt.reasoning,
            'confidence': attempt.confidence, 'elapsed_ms': attempt.elapsed_ms,
            'created_at': ensure_aware(attempt.created_at), 'explanation': version.explanation}

    async def replay(self, user_id, original, cmd):
        version = await self.db.get(QuestionVersion, original.question_version_id)
        selected = sorted(cmd.selected_answers) if version.type == 'SE' else cmd.selected_answers
        if (original.question_version_id != cmd.question_version_id
                or original.selected_answers != selected or original.reasoning != cmd.reasoning
                or original.confidence != cmd.confidence):
            raise AppError('SUBMISSION_CONFLICT', '同一提交编号不能用于不同的作答，请重新开始练习', 409)
        return await self.result(user_id, original.id)

    async def submit(self, user_id, cmd):
        original = await self.repo.by_key(user_id, cmd.submission_key)
        if original:
            return await self.replay(user_id, original, cmd)
        row = await self.repo.published_version(cmd.question_version_id)
        if row is None:
            raise AppError('QUESTION_UNAVAILABLE', '题目已更新或不可用，请刷新题目列表', 404)
        version, _ = row
        correct, selected = GradingService.grade(version.type, version.options, version.answer_key, cmd.selected_answers)
        attempt = AttemptRecord(user_id=user_id, question_version_id=version.id,
            selected_answers=selected, reasoning=cmd.reasoning, confidence=cmd.confidence,
            is_correct=correct, elapsed_ms=cmd.elapsed_ms, submission_key=cmd.submission_key)
        self.db.add(attempt)
        try:
            await self.db.commit()
        except IntegrityError:
            # The unique constraint also protects concurrent retries in PostgreSQL.
            await self.db.rollback()
            original = await self.repo.by_key(user_id, cmd.submission_key)
            if original:
                return await self.replay(user_id, original, cmd)
            raise
        return await self.result(user_id, attempt.id)

    async def history(self, user_id, question_id, incorrect_only, page, size):
        stmt = select(AttemptRecord, QuestionVersion, Question).join(
            QuestionVersion, AttemptRecord.question_version_id == QuestionVersion.id).join(
            Question, QuestionVersion.question_id == Question.id).where(AttemptRecord.user_id == user_id)
        if question_id:
            stmt = stmt.where(Question.id == question_id)
        if incorrect_only:
            stmt = stmt.where(AttemptRecord.is_correct.is_(False))
        rows = (await self.db.execute(stmt.order_by(AttemptRecord.created_at.desc(), AttemptRecord.id).offset(
            (page - 1) * size).limit(size))).all()
        return [{'id': a.id, 'question_id': q.id, 'title': q.title, 'version': v.version, 'type': v.type,
            'is_correct': a.is_correct, 'confidence': a.confidence, 'reasoning': a.reasoning,
            'created_at': ensure_aware(a.created_at)} for a, v, q in rows]

    async def bookmark(self, user_id, question_id, saved):
        if saved:
            row = (await self.db.execute(self.repo.available().where(Question.id == question_id))).first()
            if row is None:
                raise AppError('QUESTION_UNAVAILABLE', '题目不可用', 404)
            existing = await self.db.scalar(select(QuestionBookmark).where(
                QuestionBookmark.user_id == user_id, QuestionBookmark.question_id == question_id))
            if existing is None:
                self.db.add(QuestionBookmark(user_id=user_id, question_id=question_id))
                try:
                    await self.db.commit()
                except IntegrityError:
                    await self.db.rollback()
                    existing = await self.db.scalar(select(QuestionBookmark).where(
                        QuestionBookmark.user_id == user_id, QuestionBookmark.question_id == question_id))
                    if existing is None:
                        raise
        else:
            await self.db.execute(delete(QuestionBookmark).where(
                QuestionBookmark.user_id == user_id, QuestionBookmark.question_id == question_id))
            await self.db.commit()
