from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from difflib import SequenceMatcher

from app.core.errors import AppError
from app.core.time import ensure_aware
from app.repositories.similar_error_repo import SimilarErrorRepository
from app.services.knowledge_service import KnowledgeService
from app.services.review_schedule import SHANGHAI
from app.models.practice import AttemptRecord


class SimilarErrorService:
    def __init__(self, db):
        self.db = db
        self.repo = SimilarErrorRepository(db)

    async def find(self, user_id, analysis_id, page, size, start_date=None, end_date=None):
        if ((start_date and end_date and start_date > end_date) or
                start_date == date.min or end_date == date.max):
            raise AppError('VALIDATION_ERROR', '请选择有效的作答日期范围', 422)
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
        if start_date:
            stmt = stmt.where(AttemptRecord.created_at >= datetime.combine(
                start_date, time.min, SHANGHAI).astimezone(UTC))
        if end_date:
            stmt = stmt.where(AttemptRecord.created_at < datetime.combine(
                end_date + timedelta(days=1), time.min, SHANGHAI).astimezone(UTC))
        rows = (await self.db.execute(stmt)).all()
        result['total'] = len(rows)
        source_text = ''.join((source.comment or '')[:2000].split())
        links = await KnowledgeService(self.db).links(user_id, [source.id, *(row[0].id for row in rows)])
        source_points = {link['knowledge_point_id'] for link in links[source.id] if link['content_available']}
        ranked = []
        for candidate, shared_count, same_primary in rows:
            shared_points = [{'id': link['knowledge_point_id'], 'name': link['point']['name']}
                             for link in links[candidate.id] if link['content_available']
                             and link['knowledge_point_id'] in source_points]
            candidate_text = ''.join((candidate.comment or '')[:2000].split())
            score = (SequenceMatcher(None, source_text, candidate_text).ratio()
                     if min(len(source_text), len(candidate_text)) >= 8 else 0)
            ranked.append((candidate, shared_count, same_primary, shared_points, score))
        ranked.sort(key=lambda row: (row[2], row[1], len(row[3]), row[4]), reverse=True)
        rows = ranked[(page - 1) * size:page * size]
        candidate_ids = [row[0].id for row in rows]
        labels = defaultdict(list)
        for aid, tid, code, name, is_primary in await self.repo.labels(user_id, candidate_ids):
            if tid in tag_ids:
                labels[aid].append({'code': code, 'name': name, 'is_primary': is_primary})
        for candidate, _, same_primary, shared_points, score in rows:
            same_explanation = score == 1
            reasons = ['主要确认标签一致' if same_primary else '存在共同确认标签']
            if shared_points:
                reasons.append('关联了共同可访问知识点')
            if same_explanation:
                reasons.append('人工说明文字相同（仅辅助线索）')
            elif score >= 0.65:
                reasons.append('人工说明文字相似（仅辅助线索）')
            result['items'].append({'analysis_id': candidate.id, 'attempt_id': candidate.attempt_id,
                'version': candidate.version, 'confirmed_at': ensure_aware(candidate.confirmed_at) if candidate.confirmed_at else None,
                'same_primary': bool(same_primary), 'shared_tags': sorted(labels[candidate.id], key=lambda item: item['code']),
                'shared_knowledge_points': shared_points, 'same_manual_explanation': same_explanation,
                'reasons': reasons})
        return result
