from sqlalchemy import func, select

from app.models.document import SourceDocument, DocumentVersion
from app.models.practice import AttemptRecord, Question, QuestionVersion


class PracticeRepository:
    def __init__(self, db):
        self.db = db

    def visible_versions(self):
        return select(QuestionVersion, Question).join(Question, Question.id == QuestionVersion.question_id).join(
            DocumentVersion, DocumentVersion.id == QuestionVersion.document_version_id).join(
            SourceDocument, SourceDocument.id == DocumentVersion.document_id
        ).where(Question.active.is_(True), QuestionVersion.review_status == 'approved',
                DocumentVersion.parse_status == 'ready', SourceDocument.visibility == 'public',
                SourceDocument.status == 'published')

    def available(self):
        latest = select(QuestionVersion.question_id, func.max(QuestionVersion.version).label('n')).where(
            QuestionVersion.review_status == 'approved').group_by(QuestionVersion.question_id).subquery()
        return self.visible_versions().join(
            latest, (latest.c.question_id == QuestionVersion.question_id) & (latest.c.n == QuestionVersion.version))

    async def published_version(self, version_id):
        return (await self.db.execute(self.available().where(QuestionVersion.id == version_id))).first()

    async def by_key(self, user_id, key):
        return await self.db.scalar(select(AttemptRecord).where(
            AttemptRecord.user_id == user_id, AttemptRecord.submission_key == key))
