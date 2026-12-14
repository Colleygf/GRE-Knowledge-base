from collections import defaultdict
from uuid import UUID

from sqlalchemy import select, update

from app.core.errors import AppError
from app.core.time import ensure_aware, utcnow
from app.models.error_analysis import AnalysisLabel, ErrorAnalysis, ErrorTag
from app.models.practice import AttemptRecord
from app.models.review import ReviewTask
from app.models.knowledge import ErrorKnowledge, KnowledgePoint
from app.repositories.knowledge_repo import KnowledgeRepository
from app.services.knowledge_service import KnowledgeService
from app.repositories.user_lock import lock_active_user


class ErrorAnalysisService:
    def __init__(self, db):
        self.db = db

    async def tags(self):
        tags = await self.db.scalars(select(ErrorTag).where(ErrorTag.active).order_by(ErrorTag.code))
        return [{'code': tag.code, 'name': tag.name} for tag in tags]

    async def owned_attempt(self, user_id, attempt_id, *, lock=False):
        query = select(AttemptRecord).where(
            AttemptRecord.id == attempt_id, AttemptRecord.user_id == user_id)
        attempt = await self.db.scalar(query.with_for_update() if lock else query)
        if attempt is None:
            raise AppError('ATTEMPT_NOT_FOUND', '作答记录不存在或无权访问', 404)
        return attempt

    async def versions(self, user_id, attempt_id):
        return (await self.db.scalars(select(ErrorAnalysis).where(
            ErrorAnalysis.user_id == user_id, ErrorAnalysis.attempt_id == attempt_id
        ).order_by(ErrorAnalysis.version.desc()))).all()

    @staticmethod
    def serialize(version, labels):
        return {
            'id': version.id, 'attempt_id': version.attempt_id, 'version': version.version,
            'status': version.status, 'is_current': version.is_current,
            'primary_tag_code': next((code for code, primary in labels if primary), None),
            'secondary_tag_codes': sorted(code for code, primary in labels if not primary),
            'comment': version.comment,
            'disposition_reason': version.disposition_reason,
            'candidate_labels': version.candidate_labels,
            'evidence_refs': [item for item in version.evidence_refs if 'knowledge_context' not in item],
            'model_version': version.model_version, 'prompt_version': version.prompt_version,
            'confirmed_at': ensure_aware(version.confirmed_at) if version.confirmed_at else None,
            'source': 'manual' if version.model_version == 'manual' else 'ai',
            'knowledge_links': [],
        }

    async def history(self, user_id, attempt_id):
        await self.owned_attempt(user_id, attempt_id)
        versions = await self.versions(user_id, attempt_id)
        labels = defaultdict(list)
        if versions:
            rows = await self.db.execute(select(
                AnalysisLabel.analysis_id, ErrorTag.code, AnalysisLabel.is_primary
            ).join(ErrorTag, ErrorTag.id == AnalysisLabel.tag_id).where(
                AnalysisLabel.user_id == user_id,
                AnalysisLabel.analysis_id.in_([version.id for version in versions])))
            for analysis_id, code, primary in rows:
                labels[analysis_id].append((code, primary))
        links = await KnowledgeService(self.db).links(user_id, [version.id for version in versions])
        contexts = {version.id: self.knowledge_context(version) for version in versions}
        point_ids = set().union(*contexts.values())
        visible = {str(row[0].id) for row in await self.visible_knowledge(user_id, point_ids)}
        history = []
        for version in versions:
            item = {**self.serialize(version, labels[version.id]), 'knowledge_links': links[version.id]}
            if not contexts[version.id] <= visible:
                item.update(candidate_labels=[], evidence_refs=[], comment=None, content_available=False)
            history.append(item)
        return {'current': next((item for item in history if item['is_current']), None),
                'history': history}

    @staticmethod
    def knowledge_context(version):
        return {point_id for item in version.evidence_refs for point_id in item.get('knowledge_context', [])}

    async def visible_knowledge(self, user_id, point_ids):
        if not point_ids:
            return []
        repo = KnowledgeRepository(self.db)
        return (await self.db.execute(repo.current(repo.visible(user_id)).where(
            KnowledgePoint.id.in_([UUID(str(key)) for key in point_ids]), KnowledgePoint.active
        ).order_by(KnowledgePoint.id).execution_options(populate_existing=True))).all()

    async def confirm(self, user_id, attempt_id, command):
        await lock_active_user(self.db, user_id)
        attempt = await self.owned_attempt(user_id, attempt_id, lock=True)
        if attempt.is_correct and attempt.confidence != 'low':
            raise AppError('VALIDATION_ERROR', '仅错题和低信心正确作答可确认错因', 422)
        versions = await self.versions(user_id, attempt_id)
        current = next((version for version in versions if version.is_current), None)
        if command.expected_current_id != (current.id if current else None):
            raise AppError('ANALYSIS_VERSION_CONFLICT', '错因已更新，请刷新后重试', 409)

        tags = {tag.code: tag for tag in await self.db.scalars(select(ErrorTag).where(
            ErrorTag.code.in_(command.codes), ErrorTag.active).with_for_update(read=True))}
        if len(tags) != len(command.codes):
            raise AppError('VALIDATION_ERROR', '请选择可用的错因标签', 422)

        await KnowledgeService(self.db).validate_links(user_id, command.knowledge_links)

        if current is not None:
            current.is_current = False
            await self.db.flush()
        version = ErrorAnalysis(
            user_id=user_id, attempt_id=attempt_id, version=versions[0].version + 1 if versions else 1,
            status='confirmed', is_current=True, model_version='manual', prompt_version='manual',
            confirmed_at=utcnow(), comment=command.comment)
        self.db.add(version)
        await self.db.flush()
        labels = [(code, code == command.primary_tag_code) for code in command.codes]
        self.db.add_all([AnalysisLabel(
            user_id=user_id, analysis_id=version.id, tag_id=tags[code].id, is_primary=primary
        ) for code, primary in labels])
        self.db.add_all([ErrorKnowledge(user_id=user_id, analysis_id=version.id,
            knowledge_point_id=link.knowledge_point_id, reason=link.reason) for link in command.knowledge_links])
        await self.db.commit()
        # Re-read source permissions after commit; don't echo a source withdrawn in the meantime.
        links = await KnowledgeService(self.db).links(user_id, [version.id])
        return {**self.serialize(version, labels), 'knowledge_links':links[version.id]}

    async def change_disposition(self, user_id, attempt_id, analysis_id, *, reject, reason=None):
        await lock_active_user(self.db, user_id)
        await self.owned_attempt(user_id, attempt_id, lock=True)
        version = await self.db.scalar(select(ErrorAnalysis).where(
            ErrorAnalysis.id == analysis_id, ErrorAnalysis.attempt_id == attempt_id,
            ErrorAnalysis.user_id == user_id))
        if version is None:
            raise AppError('ANALYSIS_NOT_FOUND', '错因记录不存在或无权访问', 404)
        if reject and version.status == 'pending' and version.model_version != 'manual':
            version.status = 'rejected'
        elif not reject and version.status == 'confirmed' and version.is_current:
            version.is_current = False
            await self.db.execute(update(ReviewTask).where(
                ReviewTask.user_id == user_id, ReviewTask.analysis_id == analysis_id,
                ReviewTask.status == 'pending').values(status='paused'))
        else:
            raise AppError('ANALYSIS_VERSION_CONFLICT', '错因状态已更新，请刷新后重试', 409)
        version.disposition_reason = reason
        await self.db.commit()
