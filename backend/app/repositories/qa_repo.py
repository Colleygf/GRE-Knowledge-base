import re

from sqlalchemy import func, or_, select

from app.models.document import DocumentVersion, KnowledgeChunk, SourceDocument
from app.models.qa import QACitation, QARecord, QAScope

ENGLISH_STOP = set('what how why when where which is are a an the to of in on for and or with please explain does do can'.split())
CHINESE_STOP = ('请问', '请', '怎么', '如何', '什么', '有什么', '为什么', '根据', '资料', '知识库', '解释', '区别', '是否', '的', '和', '与', '是', '吗')


def query_terms(question):
    terms = [term.lower() for term in re.findall(r'[A-Za-z][A-Za-z0-9_-]{1,39}', question)
             if term.lower() not in ENGLISH_STOP]
    chinese = question
    for stop in CHINESE_STOP:
        chinese = chinese.replace(stop, ' ')
    for run in re.findall(r'[\u4e00-\u9fff]{2,}', chinese):
        if len(run) <= 4:
            terms.append(run)
        terms.extend(run[index:index+2] for index in range(len(run)-1))
    return list(dict.fromkeys(terms))[:12]


class QARepository:
    def __init__(self, db):
        self.db = db

    async def selected_versions(self, user_id, document_ids):
        latest = select(DocumentVersion.document_id, func.max(DocumentVersion.version).label('n')).where(
            DocumentVersion.parse_status == 'ready').group_by(DocumentVersion.document_id).subquery()
        owned = (await self.db.scalars(select(SourceDocument).where(
            SourceDocument.id.in_(document_ids), SourceDocument.owner_id == user_id,
            SourceDocument.status.in_(['draft', 'published'])))).all()
        rows = (await self.db.execute(select(DocumentVersion, SourceDocument).join(
            SourceDocument, SourceDocument.id == DocumentVersion.document_id).join(
            latest, (latest.c.document_id == DocumentVersion.document_id) & (latest.c.n == DocumentVersion.version)
        ).where(SourceDocument.id.in_(document_ids), SourceDocument.owner_id == user_id,
                SourceDocument.status.in_(['draft', 'published']), DocumentVersion.parse_status == 'ready'))).all()
        return owned, rows

    async def retrieve(self, version_ids, question):
        terms = query_terms(question)
        if not terms:
            return []
        rows = (await self.db.scalars(select(KnowledgeChunk).where(
            KnowledgeChunk.document_version_id.in_(version_ids), KnowledgeChunk.index_status != 'deleted',
            or_(*[KnowledgeChunk.content.icontains(term, autoescape=True) for term in terms])
        ).order_by(KnowledgeChunk.id).limit(100))).all()
        def rank(chunk):
            content = chunk.content.lower()
            return (-sum(term.lower() in content for term in terms),
                    -sum(content.count(term.lower()) for term in terms), str(chunk.id))
        return sorted(rows, key=rank)[:6]

    async def scopes(self, qa_id, user_id):
        return (await self.db.execute(select(DocumentVersion, SourceDocument).join(
            SourceDocument, SourceDocument.id == DocumentVersion.document_id).join(
            QAScope, QAScope.document_version_id == DocumentVersion.id).where(
            QAScope.qa_id == qa_id, QAScope.user_id == user_id).execution_options(populate_existing=True))).all()

    async def lock_sources(self, user_id, document_ids):
        return (await self.db.scalars(select(SourceDocument).where(
            SourceDocument.id.in_(document_ids), SourceDocument.owner_id == user_id,
            SourceDocument.status.in_(['draft', 'published'])
        ).order_by(SourceDocument.id).with_for_update(read=True).execution_options(populate_existing=True))).all()

    async def citations(self, qa_id, user_id):
        return (await self.db.execute(select(QACitation, KnowledgeChunk, DocumentVersion, SourceDocument).join(
            KnowledgeChunk, KnowledgeChunk.id == QACitation.chunk_id).join(
            DocumentVersion, DocumentVersion.id == KnowledgeChunk.document_version_id).join(
            SourceDocument, SourceDocument.id == DocumentVersion.document_id).where(
            QACitation.qa_id == qa_id, QACitation.user_id == user_id
        ).order_by(QACitation.ordinal).execution_options(populate_existing=True))).all()

    async def by_key(self, user_id, request_id):
        return await self.db.scalar(select(QARecord).where(
            QARecord.user_id == user_id, QARecord.request_id == request_id))
