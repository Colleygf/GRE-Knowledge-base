from collections import defaultdict

from sqlalchemy import func, select

from app.core.errors import AppError
from app.core.time import ensure_aware
from app.repositories.similar_error_repo import SimilarErrorRepository
from app.services.knowledge_service import KnowledgeService


class SimilarErrorService:
    def __init__(self, db):
        self.db = db
        self.repo = SimilarErrorRepository(db)

    async def find(self, user_id, analysis_id, page, size):
        source = await self.repo.owned(user_id, analysis_id)
        if source is None:
            raise AppError('ANALYSIS_NOT_FOUND', '错因分析不存在或无权访问', 404)
        if source.status != 'confirmed':
            raise AppError('ANALYSIS_NOT_CONFIRMED', '请先人工确认错因，再查看关联线索', 422)
        if not source.is_current:
            raise AppError('ANALYSIS_VERSION_CONFLICT', '错因已修订，请查看当前确认版本', 409)
        source_labels = await self.repo.labels(user_id, [source.id])
        tag_ids = {row[1] for row in source_labels}
        primary = next((row[1] for row in source_labels if row[4]), None)
        result = {'analysis_id': source.id, 'page': page, 'size': size, 'total': 0, 'items': [],
            'notice': '仅基于本人已确认标签提供学习线索，标签相同不代表同一根因；不会自动确认或修改错因。'}
        if not tag_ids:
            return result
        stmt = self.repo.candidates(user_id, source, tag_ids, primary)
        result['total'] = await self.db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
        rows = (await self.db.execute(stmt.offset((page - 1) * size).limit(size))).all()
        candidate_ids = [row[0].id for row in rows]
        labels = defaultdict(list)
        for aid, tid, code, name, is_primary in await self.repo.labels(user_id, candidate_ids):
            if tid in tag_ids:
                labels[aid].append({'code': code, 'name': name, 'is_primary': is_primary})
        # Existing permission-aware serializer hides deleted/withdrawn knowledge and its association reason.
        links = await KnowledgeService(self.db).links(user_id, [source.id, *candidate_ids])
        source_points = {link['knowledge_point_id'] for link in links[source.id] if link['content_available']}
        for candidate, shared_count, same_primary in rows:
            shared_points = [{'id': link['knowledge_point_id'], 'name': link['point']['name']}
                for link in links[candidate.id]
                if link['content_available'] and link['knowledge_point_id'] in source_points]
            # Exact normalized manual explanations are auxiliary only; no semantic equivalence is asserted.
            source_text = ''.join((source.comment or '').split())
            candidate_text = ''.join((candidate.comment or '').split())
            same_explanation = len(source_text) >= 8 and source_text == candidate_text
            reasons = ['主要确认标签一致' if same_primary else '存在共同确认标签']
            if shared_points:
                reasons.append('关联了共同可访问知识点')
            if same_explanation:
                reasons.append('人工说明文字相同（仅辅助线索）')
            result['items'].append({'analysis_id': candidate.id, 'attempt_id': candidate.attempt_id,
                'version': candidate.version, 'confirmed_at': ensure_aware(candidate.confirmed_at) if candidate.confirmed_at else None,
                'same_primary': bool(same_primary), 'shared_tags': sorted(labels[candidate.id], key=lambda item: item['code']),
                'shared_knowledge_points': shared_points, 'same_manual_explanation': same_explanation,
                'reasons': reasons})
        return result
