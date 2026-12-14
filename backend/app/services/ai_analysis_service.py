import json
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import select

from app.ai.deepseek import PROMPT_VERSION, AnalysisProvider
from app.core.errors import AppError
from app.models.error_analysis import ErrorAnalysis, ErrorTag
from app.schemas.ai_analysis import CandidateOutput
from app.services.error_analysis_service import ErrorAnalysisService
from app.services.practice_service import PracticeService
from app.services.runtime_policy_service import RuntimePolicyService
from app.repositories.user_lock import lock_active_user


class AIAnalysisService:
    def __init__(self, db, provider: AnalysisProvider):
        self.db = db
        self.provider = provider
        self.analyses = ErrorAnalysisService(db)

    async def suggest(self, user_id, attempt_id, command):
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
        cached = next((item for item in versions if item.status == 'pending'
                       and item.prompt_version == PROMPT_VERSION and item.candidate_labels
                       and set(item.candidate_labels) <= allowed), None)
        if cached:
            await self.db.commit()
            return self.analyses.serialize(cached, [])
        result = await PracticeService(self.db).result(user_id, attempt_id)
        sources = {name: result[name] or '' for name in ('stem', 'reasoning', 'explanation')}
        context = {
            'type': result['type'], 'options': result['options'],
            'selected_answers': result['selected_answers'], 'correct_answers': result['correct_answers'],
            'is_correct': result['is_correct'], 'confidence': result['confidence'],
            'sources': sources,
            'allowed_tags': [{'code': tag.code, 'name': tag.name} for tag in tags],
        }
        if len(json.dumps(context, ensure_ascii=False)) > 32_000:
            raise AppError('VALIDATION_ERROR', '本题资料过长，请使用手动错因确认', 422)
        await RuntimePolicyService(self.db).reserve(user_id, 'ai', str(uuid4()))
        await RuntimePolicyService(self.db).apply_provider(self.provider)
        reply = await self.provider.analyze(context)
        try:
            candidate = CandidateOutput.model_validate_json(reply.content)
            if not set(candidate.codes) <= allowed:
                raise ValueError('unknown tag')
            evidence = []
            for quote in candidate.evidence:
                start = sources[quote.source].find(quote.quote)
                if start < 0:
                    raise ValueError('unsupported evidence')
                evidence.append({'source': quote.source, 'quote': quote.quote,
                                 'start': start, 'end': start + len(quote.quote)})
        except (ValidationError, ValueError):
            raise AppError('AI_INVALID_RESPONSE', 'AI建议的标签或原文依据未通过校验，请重试或手动确认', 502) from None
        # Ensure a concurrently disabled label cannot enter a new candidate.
        still_active = set(await self.db.scalars(select(ErrorTag.code).where(
            ErrorTag.code.in_(candidate.codes), ErrorTag.active).with_for_update(read=True)))
        if still_active != set(candidate.codes):
            raise AppError('ANALYSIS_VERSION_CONFLICT', '错因标签已更新，请刷新后重试', 409)
        version = ErrorAnalysis(
            user_id=user_id, attempt_id=attempt_id, version=versions[0].version + 1 if versions else 1,
            candidate_labels=candidate.codes, evidence_refs=evidence, status='pending', is_current=False,
            model_version=reply.model, prompt_version=PROMPT_VERSION, comment=candidate.explanation)
        self.db.add(version)
        await self.db.commit()
        return self.analyses.serialize(version, [])
