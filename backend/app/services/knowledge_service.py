from collections import defaultdict
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import or_, select

from app.core.errors import AppError
from app.core.time import ensure_aware
from app.models.document import KnowledgeChunk, SourceDocument
from app.models.knowledge import ErrorKnowledge, KnowledgePoint
from app.models.user import UserProfile
from app.repositories.user_lock import lock_active_user
from app.repositories.knowledge_repo import KnowledgeRepository


class KnowledgeService:
    def __init__(self, db):
        self.db = db
        self.repo = KnowledgeRepository(db)

    @staticmethod
    def serialize(row, selectable=True, user_id=None):
        point, chunk, version, source = row
        return dict(id=point.id, name=point.name, description=point.description, active=point.active,
                    selectable=selectable and point.active, chunk_id=chunk.id, quote=chunk.content,
                    can_retire=user_id is not None and source.owner_id == user_id,
                    locator=chunk.locator, document_id=source.id, document_version_id=version.id,
                    version=version.version, source_title=source.title, source_ref=source.source_ref,
                    created_at=ensure_aware(point.created_at))

    async def detail(self, user_id, point_id):
        row = (await self.db.execute(self.repo.with_current_number(self.repo.visible(user_id)).where(KnowledgePoint.id == point_id))).first()
        if row is None:
            raise AppError('KNOWLEDGE_POINT_NOT_FOUND', '知识点不存在或来源不可访问', 404)
        return self.serialize(row[:4], row[2].version == row[4], user_id)

    async def catalog(self, user_id, q, document_id, page, size):
        stmt = self.repo.current(self.repo.visible(user_id)).where(KnowledgePoint.active)
        if q:
            stmt = stmt.where(or_(KnowledgePoint.name.icontains(q, autoescape=True),
                                  KnowledgePoint.description.icontains(q, autoescape=True)))
        if document_id:
            stmt = stmt.where(SourceDocument.id == document_id)
        rows = (await self.db.execute(stmt.order_by(KnowledgePoint.created_at.desc(), KnowledgePoint.id)
                                     .offset((page-1)*size).limit(size))).all()
        return [self.serialize(row, user_id=user_id) for row in rows]

    async def create(self, user_id, cmd):
        await lock_active_user(self.db, user_id)
        point_id = uuid5(NAMESPACE_URL, f'gre-knowledge:{user_id}:{cmd.request_key}')
        existing = await self.db.get(KnowledgePoint, point_id)
        if existing:
            if (existing.chunk_id, existing.name, existing.description) != (cmd.chunk_id, cmd.name, cmd.description):
                raise AppError('KNOWLEDGE_REQUEST_CONFLICT', '同一提交编号不能创建不同的知识点', 409)
            return await self.detail(user_id, point_id)
        stmt = self.repo.current(self.repo.chunks(user_id)).where(KnowledgeChunk.id == cmd.chunk_id,
            SourceDocument.owner_id == user_id, SourceDocument.visibility == 'private')
        preliminary = (await self.db.execute(stmt)).first()
        if preliminary is None:
            raise AppError('KNOWLEDGE_SOURCE_UNAVAILABLE', '只能从本人当前可读的私有资料片段创建知识点', 404)
        await self.repo.lock_sources([preliminary[2].id])
        row = (await self.db.execute(stmt)).first()
        if row is None:
            raise AppError('KNOWLEDGE_SOURCE_UNAVAILABLE', '资料已更新或不可访问，请刷新后重试', 409)
        point = KnowledgePoint(id=point_id, chunk_id=cmd.chunk_id, name=cmd.name, description=cmd.description)
        self.db.add(point)
        await self.db.commit()
        return await self.detail(user_id, point.id)

    async def retire(self, user_id, point_id):
        await lock_active_user(self.db, user_id)
        stmt = self.repo.visible(user_id).where(KnowledgePoint.id == point_id, SourceDocument.owner_id == user_id)
        row = (await self.db.execute(stmt)).first()
        if row is None:
            raise AppError('KNOWLEDGE_POINT_NOT_FOUND', '知识点不存在或无权修改', 404)
        await self.repo.lock_sources([row[3].id])
        row = (await self.db.execute(stmt.with_for_update(of=KnowledgePoint).execution_options(populate_existing=True))).first()
        if row is None:
            raise AppError('KNOWLEDGE_POINT_NOT_FOUND', '知识点来源已不可访问', 404)
        row[0].active = False
        await self.db.commit()

    async def validate_links(self, user_id, links):
        if not links:
            return
        ids = [link.knowledge_point_id for link in links]
        stmt = self.repo.current(self.repo.visible(user_id)).where(KnowledgePoint.id.in_(ids), KnowledgePoint.active)
        rows = (await self.db.execute(stmt)).all()
        if len(rows) != len(ids):
            raise AppError('KNOWLEDGE_LINK_UNAVAILABLE', '关联知识点已停用、更新或无权访问，请重新选择', 422)
        await self.repo.lock_sources({row[3].id for row in rows})
        rows = (await self.db.execute(stmt.with_for_update(read=True, of=KnowledgePoint)
                                     .execution_options(populate_existing=True))).all()
        if len(rows) != len(ids):
            raise AppError('KNOWLEDGE_LINK_UNAVAILABLE', '关联知识点已停用、更新或无权访问，请重新选择', 422)

    async def links(self, user_id, analysis_ids):
        result = defaultdict(list)
        if not analysis_ids:
            return result
        links = (await self.db.scalars(select(ErrorKnowledge).where(ErrorKnowledge.user_id == user_id,
            ErrorKnowledge.analysis_id.in_(analysis_ids)).order_by(ErrorKnowledge.created_at, ErrorKnowledge.id))).all()
        ids = [link.knowledge_point_id for link in links]
        rows = (await self.db.execute(self.repo.with_current_number(self.repo.visible(user_id)).where(
            KnowledgePoint.id.in_(ids)))).all() if ids else []
        points = {row[0].id:self.serialize(row[:4], row[2].version == row[4], user_id) for row in rows}
        for link in links:
            point = points.get(link.knowledge_point_id)
            result[link.analysis_id].append(dict(knowledge_point_id=link.knowledge_point_id,
                reason=link.reason if point else None, content_available=point is not None, point=point))
        return result
