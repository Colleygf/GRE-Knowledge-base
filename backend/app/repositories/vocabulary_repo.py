from sqlalchemy import func, select

from app.models.document import DocumentVersion, SourceDocument
from app.models.vocabulary import UserVocabulary, VocabularyEntry


class VocabularyRepository:
    def __init__(self, db):
        self.db = db

    def visible(self, user_id):
        # Fixed, approved senses are readable only while their public source remains available.
        return select(VocabularyEntry, DocumentVersion, SourceDocument, UserVocabulary).join(
            DocumentVersion, DocumentVersion.id == VocabularyEntry.document_version_id).join(
            SourceDocument, SourceDocument.id == DocumentVersion.document_id).outerjoin(
            UserVocabulary, (UserVocabulary.entry_id == VocabularyEntry.id) & (UserVocabulary.user_id == user_id)
        ).where(VocabularyEntry.review_status == 'approved', DocumentVersion.parse_status == 'ready',
                SourceDocument.visibility == 'public', SourceDocument.status == 'published')

    def latest(self):
        return select(DocumentVersion.document_id, func.max(DocumentVersion.version).label('version')).where(
            DocumentVersion.parse_status == 'ready').group_by(DocumentVersion.document_id).subquery()

    async def entry(self, user_id, entry_id, lock=False):
        stmt = self.visible(user_id).where(VocabularyEntry.id == entry_id)
        if lock:
            stmt = stmt.with_for_update(read=True, of=[VocabularyEntry, DocumentVersion, SourceDocument])
        return (await self.db.execute(stmt)).first()
