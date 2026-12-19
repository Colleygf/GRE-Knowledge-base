from sqlalchemy import select

from app.core.errors import AppError
from app.core.time import ensure_aware, utcnow
from app.models.document import DocumentVersion, KnowledgeChunk, SourceDocument
from app.models.feedback import FeedbackTicket
from app.repositories.user_lock import lock_active_user


class FeedbackService:
    def __init__(self, db):
        self.db = db

    @staticmethod
    def serialize(ticket):
        return {'id':ticket.id, 'content':ticket.content, 'shared_excerpt':ticket.shared_excerpt,
                'consented_at':ensure_aware(ticket.consented_at) if ticket.consented_at else None,
                'status':ticket.status, 'created_at':ensure_aware(ticket.created_at)}

    async def create(self, user_id, command):
        await lock_active_user(self.db, user_id)
        ticket = FeedbackTicket(user_id=user_id, content=command.content)
        if command.excerpt:
            selection = command.excerpt
            text = await self.db.scalar(select(KnowledgeChunk.content)
                .join(DocumentVersion, DocumentVersion.id == KnowledgeChunk.document_version_id)
                .join(SourceDocument, SourceDocument.id == DocumentVersion.document_id)
                .where(KnowledgeChunk.id == selection.chunk_id, KnowledgeChunk.index_status != 'deleted',
                       DocumentVersion.parse_status == 'ready', SourceDocument.owner_id == user_id,
                       SourceDocument.visibility == 'private', SourceDocument.status.in_(('draft','published')))
                .with_for_update(of=SourceDocument, read=True))
            if text is None:
                raise AppError('FEEDBACK_SOURCE_UNAVAILABLE', '片段不存在或无权共享', 404)
            excerpt = text[selection.start:selection.end]
            if selection.end > len(text) or not excerpt.strip():
                raise AppError('VALIDATION_ERROR', '共享片段范围无效', 422)
            ticket.shared_excerpt = excerpt
            ticket.consented_at = utcnow()
        self.db.add(ticket)
        await self.db.commit()
        return self.serialize(ticket)

    async def list(self, user, page, size, management=False):
        query = select(FeedbackTicket)
        if management:
            if user.role != 'admin':
                raise AppError('FORBIDDEN', '需要管理员权限', 403)
        else:
            query = query.where(FeedbackTicket.user_id == user.id)
        tickets = await self.db.scalars(query.order_by(FeedbackTicket.created_at.desc(),FeedbackTicket.id)
                                       .offset((page-1)*size).limit(size))
        return [self.serialize(ticket) for ticket in tickets]
