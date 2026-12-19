import json

from pydantic import ValidationError
from sqlalchemy import select, union

from app.ai.deepseek import PROMPT_VERSION, AnalysisProvider
from app.core.errors import AppError
from app.models.error_analysis import ErrorAnalysis, ErrorTag
from app.models.knowledge import ErrorKnowledge
from app.models.management import QuestionKnowledge
from app.schemas.ai_analysis import CandidateOutput
from app.services.error_analysis_service import ErrorAnalysisService
from app.services.practice_service import PracticeService
from app.services.runtime_policy_service import RuntimePolicyService
from app.services.model_call_service import ModelCallService
from app.repositories.user_lock import lock_active_user
from app.repositories.knowledge_repo import KnowledgeRepository


class AIAnalysisService:
    def __init__(self, db, provider: AnalysisProvider):
        self.db = db
        self.provider = provider
        self.analyses = ErrorAnalysisService(db)

    async def suggest(self, user_id, attempt_id, command, request_id):
        await lock_active_user(self.db, user_id)
        # PostgreSQL serializes requests for this attempt, including paid model calls.
        # The provider enforces a total deadline, so the row lock is bounded.
        attempt = await self.analyses.owned_attempt(user_id, attempt_id, lock=True)
        if attempt.is_correct and attempt.confidence != 'low':
            raise AppError('VALIDATION_ERROR', '仅错题和低信心正确作答可请求错因建议', 422)
        versions = await self.analyses.versions(user_id, attempt_id)
        current = next((item for item in versions if item.is_current), None)
        if command.expected_current_id != (current.id if current else None):
            raise AppError('ANALYSIS_VERSION_CONFLICT', '错因已更新，请刷新后重试', 409)
        tags = (await self.db.scalars(select(ErrorTag).where(ErrorTag.active).order_by(ErrorTag.code))).all()
        allowed = {tag.code for tag in tags}
        if not allowed:
            raise AppError('VALIDATION_ERROR', '暂无可用错因标签，请稍后重试', 422)
        associated = select(QuestionKnowledge.knowledge_point_id).where(
            QuestionKnowledge.question_version_id == attempt.question_version_id)
        if current:
            associated = union(associated, select(ErrorKnowledge.knowledge_point_id).where(
                ErrorKnowledge.user_id == user_id, ErrorKnowledge.analysis_id == current.id))
        point_ids = set(await self.db.scalars(associated))
        knowledge = (await self.analyses.visible_knowledge(user_id, point_ids))[:3]
        selected_points = {str(point.id) for point, _, _, _ in knowledge}
        cached = next((item for item in versions if item.status == 'pending'
                       and item.prompt_version == PROMPT_VERSION and item.candidate_labels
                       and self.analyses.knowledge_context(item) == selected_points
                       and set(item.candidate_labels) <= allowed), None)
        if cached:
            await self.db.commit()
            return self.analyses.serialize(cached, [])
        result = await PracticeService(self.db).result(user_id, attempt_id)
        sources = {name: result[name] or '' for name in ('stem', 'reasoning', 'explanation')}
        source_points = {f'knowledge_{n}': (point, chunk, version)
                         for n, (point, chunk, version, _) in enumerate(knowledge, 1)}
        sources.update({key: chunk.content[:1200] for key, (_, chunk, _) in source_points.items()})
        context = {
            'type': result['type'], 'options': result['options'],
            'selected_answers': result['selected_answers'], 'correct_answers': result['correct_answers'],
            'is_correct': result['is_correct'], 'confidence': result['confidence'],
            'sources': sources,
            'allowed_tags': [{'code': tag.code, 'name': tag.name} for tag in tags],
        }
        if len(json.dumps(context, ensure_ascii=False)) > 32_000:
            raise AppError('VALIDATION_ERROR', '本题资料过长，请使用手动错因确认', 422)
        await RuntimePolicyService(self.db).apply_provider(self.provider)
        calls = ModelCallService(self.db, request_id, 'ai')
        reservation = await calls.reserve(user_id, 'suggest', self.provider)
        try:
            reply = await calls.invoke(reservation, lambda: self.provider.analyze(context))
        except AppError:
            # Only the SQLite path needs the enclosing transaction for call metadata.
            if self.db.bind.dialect.name != 'postgresql':
                await self.db.commit()
            raise
        try:
            candidate = CandidateOutput.model_validate_json(reply.content)
            if not set(candidate.codes) <= allowed:
                raise ValueError('unknown tag')
            evidence = []
            for quote in candidate.evidence:
                start = sources.get(quote.source, '').find(quote.quote)
                if start < 0:
                    raise ValueError('unsupported evidence')
                item = {'source': quote.source, 'quote': quote.quote,
                        'start': start, 'end': start + len(quote.quote)}
                if quote.source in source_points:
                    point, chunk, version = source_points[quote.source]
                    item.update(knowledge_point_id=str(point.id), document_version_id=str(version.id),
                                locator=chunk.locator)
                evidence.append(item)
        except (ValidationError, ValueError):
            if self.db.bind.dialect.name != 'postgresql':
                await self.db.commit()
            raise AppError('AI_INVALID_RESPONSE', 'AI建议的标签或原文依据未通过校验，请重试或手动确认', 502) from None
        # Ensure a concurrently disabled label cannot enter a new candidate.
        still_active = set(await self.db.scalars(select(ErrorTag.code).where(
            ErrorTag.code.in_(candidate.codes), ErrorTag.active).with_for_update(read=True)))
        if still_active != set(candidate.codes):
            raise AppError('ANALYSIS_VERSION_CONFLICT', '错因标签已更新，请刷新后重试', 409)
        if selected_points:
            await KnowledgeRepository(self.db).lock_sources({source.id for _, _, _, source in knowledge})
            visible = await self.analyses.visible_knowledge(user_id, selected_points)
            if {str(row[0].id) for row in visible} != selected_points:
                raise AppError('ANALYSIS_VERSION_CONFLICT', '关联资料已更新，请刷新后重试', 409)
            evidence.append({'knowledge_context': sorted(selected_points)})
        version = ErrorAnalysis(
            user_id=user_id, attempt_id=attempt_id, version=versions[0].version + 1 if versions else 1,
            candidate_labels=candidate.codes, evidence_refs=evidence, status='pending', is_current=False,
            model_version=reply.model, prompt_version=PROMPT_VERSION, comment=candidate.explanation)
        self.db.add(version)
        await self.db.commit()
        return self.analyses.serialize(version, [])
