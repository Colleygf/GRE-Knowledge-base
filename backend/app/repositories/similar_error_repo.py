from sqlalchemy import case, func, select

from app.models.error_analysis import AnalysisLabel, ErrorAnalysis, ErrorTag
from app.models.practice import AttemptRecord


class SimilarErrorRepository:
    def __init__(self, db):
        self.db = db

    async def owned(self, user_id, analysis_id):
        return await self.db.scalar(select(ErrorAnalysis).join(
            AttemptRecord, AttemptRecord.id == ErrorAnalysis.attempt_id).where(
            ErrorAnalysis.id == analysis_id, ErrorAnalysis.user_id == user_id,
            AttemptRecord.user_id == user_id))

    async def labels(self, user_id, ids):
        return (await self.db.execute(select(AnalysisLabel.analysis_id, ErrorTag.id, ErrorTag.code,
            ErrorTag.name, AnalysisLabel.is_primary).join(ErrorTag, ErrorTag.id == AnalysisLabel.tag_id).where(
            AnalysisLabel.user_id == user_id, AnalysisLabel.analysis_id.in_(ids)))).all()

    def candidates(self, user_id, source, tag_ids, primary_id):
        # Shared manually confirmed labels are mandatory. Text never creates a candidate on its own.
        same_primary = func.max(case(((AnalysisLabel.tag_id == primary_id) & AnalysisLabel.is_primary, 1), else_=0))
        matched = select(AnalysisLabel.analysis_id.label('analysis_id'),
            func.count().label('shared_count'), same_primary.label('same_primary')).where(
            AnalysisLabel.user_id == user_id, AnalysisLabel.tag_id.in_(tag_ids)).group_by(
            AnalysisLabel.analysis_id).subquery()
        return select(ErrorAnalysis, matched.c.shared_count, matched.c.same_primary).join(
            matched, matched.c.analysis_id == ErrorAnalysis.id).join(
            AttemptRecord, AttemptRecord.id == ErrorAnalysis.attempt_id).where(
            ErrorAnalysis.user_id == user_id, AttemptRecord.user_id == user_id,
            ErrorAnalysis.status == 'confirmed', ErrorAnalysis.is_current,
            ErrorAnalysis.attempt_id != source.attempt_id).order_by(
            matched.c.same_primary.desc(), matched.c.shared_count.desc(),
            ErrorAnalysis.confirmed_at.desc(), ErrorAnalysis.id)
