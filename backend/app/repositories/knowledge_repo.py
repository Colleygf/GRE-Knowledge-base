from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import aliased

from app.models.document import DocumentVersion, KnowledgeChunk, SourceDocument
from app.models.knowledge import KnowledgePoint


class KnowledgeRepository:
    def __init__(self, db):
        self.db = db

    @staticmethod
    def access(user_id):
        return or_(and_(SourceDocument.owner_id == user_id, SourceDocument.visibility == 'private',
                        SourceDocument.status.in_(['draft', 'published'])),
                   and_(SourceDocument.visibility == 'public', SourceDocument.status == 'published'))

    def chunks(self, user_id):
        return select(KnowledgeChunk, DocumentVersion, SourceDocument).join(
            DocumentVersion, DocumentVersion.id == KnowledgeChunk.document_version_id).join(
            SourceDocument, SourceDocument.id == DocumentVersion.document_id).where(
            self.access(user_id), DocumentVersion.parse_status == 'ready',
            KnowledgeChunk.index_status != 'deleted', KnowledgeChunk.content != '')

    def visible(self, user_id):
        return select(KnowledgePoint, KnowledgeChunk, DocumentVersion, SourceDocument).join(
            KnowledgeChunk, KnowledgeChunk.id == KnowledgePoint.chunk_id).join(
            DocumentVersion, DocumentVersion.id == KnowledgeChunk.document_version_id).join(
            SourceDocument, SourceDocument.id == DocumentVersion.document_id).where(
            self.access(user_id), DocumentVersion.parse_status == 'ready',
            KnowledgeChunk.index_status != 'deleted', KnowledgeChunk.content != '')

    @staticmethod
    def current(stmt):
        latest = select(DocumentVersion.document_id, func.max(DocumentVersion.version).label('n')).where(
            DocumentVersion.parse_status == 'ready').group_by(DocumentVersion.document_id).subquery()
        return stmt.join(latest, (latest.c.document_id == DocumentVersion.document_id) &
                          (latest.c.n == DocumentVersion.version))

    async def lock_sources(self, source_ids):
        # Source first, then re-query in a new READ COMMITTED statement after any wait.
        await self.db.execute(select(SourceDocument).where(SourceDocument.id.in_(source_ids)).order_by(
            SourceDocument.id).with_for_update(read=True))

    @staticmethod
    def with_current_number(stmt):
        newest = aliased(DocumentVersion)
        number = select(func.max(newest.version)).where(newest.document_id == DocumentVersion.document_id,
            newest.parse_status == 'ready').correlate(DocumentVersion).scalar_subquery()
        return stmt.add_columns(number)
