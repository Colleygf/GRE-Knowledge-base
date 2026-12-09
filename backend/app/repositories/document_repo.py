from sqlalchemy import select

from app.models.document import SourceDocument, DocumentVersion, KnowledgeChunk


class DocumentRepository:
    def __init__(self, db):
        self.db = db

    async def owned(self, document_id, user_id, *, lock=False):
        stmt = select(SourceDocument).where(
            SourceDocument.id == document_id, SourceDocument.owner_id == user_id,
            SourceDocument.status != 'deleted',
        )
        if lock:
            stmt = stmt.with_for_update()
        return await self.db.scalar(stmt)

    async def versions(self, document_id):
        return list((await self.db.scalars(select(DocumentVersion).where(
            DocumentVersion.document_id == document_id,
        ).order_by(DocumentVersion.version.desc()))).all())

    async def chunks(self, version_id):
        return list((await self.db.scalars(select(KnowledgeChunk).where(
            KnowledgeChunk.document_version_id == version_id,
            KnowledgeChunk.index_status != 'deleted',
        ).order_by(KnowledgeChunk.created_at, KnowledgeChunk.id))).all())
