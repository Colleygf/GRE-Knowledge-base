from sqlalchemy import select
from app.core.errors import AppError
from app.models.document import DocumentVersion, KnowledgeChunk
from app.models.document_labels import DocumentLabels
from app.services.document_service import DocumentService
from app.services.audit_service import record_audit
from app.repositories.user_lock import lock_active_user


class DocumentLabelsService:
    def __init__(self, db):
        self.db = db

    async def read(self, user_id, document_id):
        await DocumentService(self.db).owned(document_id, user_id)
        row = await self.db.get(DocumentLabels, document_id)
        return row.labels if row else {}

    async def update(self, user_id, document_id, command, request_id):
        await lock_active_user(self.db, user_id)
        await DocumentService(self.db).owned(document_id, user_id, lock=True)
        if command.chunk_id:
            chunk = await self.db.scalar(select(KnowledgeChunk).join(DocumentVersion).where(
                KnowledgeChunk.id == command.chunk_id, DocumentVersion.document_id == document_id,
                DocumentVersion.parse_status == 'ready', KnowledgeChunk.index_status != 'deleted'))
            if chunk is None:
                raise AppError('CHUNK_NOT_FOUND', '片段不存在或不属于此资料', 404)
        row = await self.db.get(DocumentLabels, document_id)
        if row is None:
            row = DocumentLabels(document_id=document_id, labels={})
            self.db.add(row)
        labels = dict(row.labels)
        key = str(command.chunk_id) if command.chunk_id else 'document'
        if command.tags:
            labels[key] = command.tags
        else:
            labels.pop(key, None)
        row.labels = labels
        record_audit(self.db, user_id, 'document.labels.updated', {'id':str(document_id)},
                     {'count':len(command.tags), 'scope':'chunk' if command.chunk_id else 'document'}, request_id)
        await self.db.commit()
        return labels
