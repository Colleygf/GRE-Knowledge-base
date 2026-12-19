import re
import time
import asyncio
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import select

from app.ai.qa_provider import QA_PROMPT_VERSION
from app.core.errors import AppError
from app.core.time import ensure_aware
from app.models.qa import QACitation, QARecord, QAScope
from app.models.user import UserProfile
from app.repositories.user_lock import lock_active_user
from app.repositories.qa_repo import QARepository
from app.schemas.qa import EnglishQuery, QAOutput
from app.services.runtime_policy_service import RuntimePolicyService
from app.services.model_call_service import ModelCallService

INSUFFICIENT = '所选资料中暂无足够依据回答这个问题，请补充资料或使用资料中的具体术语提问。'


class QAService:
    def __init__(self, db, provider=None):
        self.db, self.provider = db, provider
        self.repo = QARepository(db)

    async def serialize(self, record):
        scopes = await self.repo.scopes(record.id, record.user_id)
        available = bool(scopes) and all(self.repo.allowed(doc, record.user_id) and version.parse_status == 'ready'
            for version, doc in scopes)
        rows = await self.repo.citations(record.id, record.user_id)
        if record.status == 'completed' and not rows:
            available = False
        scoped_versions = {version.id for version, _ in scopes}
        metadata = {
            scope.document_version_id: (scope.source_title, scope.source_ref)
            for scope in await self.db.scalars(select(QAScope).where(
                QAScope.qa_id == record.id, QAScope.user_id == record.user_id))
        }
        citations = []
        for citation, chunk, version, doc in rows:
            locator = citation.locator
            start, end, quote = locator.get('quote_start'), locator.get('quote_end'), locator.get('quote')
            valid = (self.repo.allowed(doc, record.user_id)
                     and version.id in scoped_versions
                     and version.parse_status == 'ready' and chunk.index_status != 'deleted'
                     and type(start) is int and type(end) is int and 0 <= start < end <= len(chunk.content)
                     and chunk.content[start:end] == quote)
            available = available and valid
            title, source_ref = metadata.get(version.id, (None, None))
            citations.append({'ordinal': citation.ordinal, 'chunk_id': chunk.id, 'document_id': doc.id,
                'document_version_id': version.id, 'title': title or doc.title,
                'source_ref': source_ref if source_ref is not None else doc.source_ref, 'version': version.version,
                'format': version.format, 'locator': locator, 'quote': quote})
        return {'id': record.id, 'question': record.question, 'status': record.status,
            'answer': record.answer if available else None,
            'content_available': available, 'unavailable_reason': None if available else 'SOURCE_UNAVAILABLE',
            'citations': citations if available else [],
            'scopes': [{'document_id': doc.id, 'document_version_id': version.id,
                        'title': metadata.get(version.id, (None, None))[0] or doc.title,
                        'version': version.version} for version, doc in scopes] if available else [],
            'model_version': record.model_version, 'prompt_version': record.prompt_version,
            'latency_ms': record.latency_ms, 'token_usage': record.token_usage,
            'retrieval_mode': 'keyword', 'created_at': ensure_aware(record.created_at)}

    async def detail(self, user_id, qa_id):
        record = await self.db.scalar(select(QARecord).where(QARecord.id == qa_id, QARecord.user_id == user_id))
        if record is None:
            raise AppError('QA_NOT_FOUND', '问答记录不存在或无权访问', 404)
        return await self.serialize(record)

    async def source_catalog(self, user_id, page, size):
        return [{'id': doc.id, 'title': doc.title, 'visibility': doc.visibility,
                 'version': version.version, 'document_version_id': version.id, 'format': version.format}
                for version, doc in await self.repo.source_catalog(user_id, page, size)]

    async def citation_download(self, user_id, qa_id, ordinal):
        from app.services.document_service import DocumentService
        record = await self.db.scalar(select(QARecord).where(QARecord.id == qa_id, QARecord.user_id == user_id))
        if record is None:
            raise AppError('QA_NOT_FOUND', '问答记录不存在或无权访问', 404)
        scopes = await self.repo.scopes(record.id, user_id)
        await self.repo.lock_sources(user_id, [doc.id for _, doc in scopes])
        visible = await self.serialize(record)
        if not visible['content_available']:
            raise AppError('QA_SOURCE_UNAVAILABLE', '引用来源已删除、撤回或无权访问', 404)
        cited = next((item for item in visible['citations'] if item['ordinal'] == ordinal), None)
        if cited is None:
            raise AppError('QA_CITATION_NOT_FOUND', '问答引用不存在', 404)
        rows = await self.repo.citations(record.id, user_id)
        version = next(row[2] for row in rows if row[0].ordinal == ordinal)
        path = DocumentService(self.db).storage_path(version.storage_key)
        if not path.is_file() or version.format not in ('txt', 'pdf', 'docx'):
            raise AppError('QA_SOURCE_UNAVAILABLE', '引用原文件不可用', 404)
        try:
            # Read under source locks; FileResponse would open the file after the transaction ends.
            data = await asyncio.to_thread(path.read_bytes)
        except OSError:
            raise AppError('QA_SOURCE_UNAVAILABLE', '引用原文件不可用', 404) from None
        return data, version.format

    async def history(self, user_id, page, size):
        records = (await self.db.scalars(select(QARecord).where(QARecord.user_id == user_id).order_by(
            QARecord.created_at.desc(), QARecord.id).offset((page-1)*size).limit(size))).all()
        return [await self.serialize(record) for record in records]

    @staticmethod
    def grounded_answer(output, sources):
        if not output.supported:
            return INSUFFICIENT, []
        citations, seen, answer = [], {}, []
        for claim in output.claims:
            if re.search(r'\[\d+\]', claim.text):
                raise ValueError('model supplied citation numbering')
            ordinals = []
            for reference in claim.citations:
                chunk = sources.get(reference.source_id)
                if chunk is None:
                    raise ValueError('unknown source')
                start = chunk.content.find(reference.quote)
                if start < 0:
                    raise ValueError('unsupported quote')
                key = (chunk.id, reference.quote)
                if key not in seen:
                    seen[key] = len(citations)+1
                    citations.append({'chunk_id': chunk.id, 'ordinal': seen[key], 'locator': {
                        **chunk.locator, 'quote': reference.quote, 'quote_start': start,
                        'quote_end': start+len(reference.quote)}})
                ordinals.append(seen[key])
            answer.append(claim.text+' '+''.join(f'[{number}]' for number in dict.fromkeys(ordinals)))
        return '\n\n'.join(answer), citations

    async def expanded_chunks(self, calls, user_id, version_ids, command, timeout):
        reservation = await calls.reserve(user_id, 'expand_query', self.provider)

        async def expand():
            try:
                async with asyncio.timeout(timeout):
                    return await self.provider.expand_query(command.question)
            except TimeoutError:
                raise AppError('AI_TIMEOUT', '问答检索词扩展超时', 504) from None

        reply = await calls.invoke(reservation, expand)
        query = EnglishQuery.model_validate_json(reply.content).query
        terms = re.findall(r'[A-Za-z][A-Za-z0-9_-]{1,39}', query)
        if not terms:
            raise ValueError('no English search terms')
        # The provider can only suggest search terms. Re-resolve the original authorized scope.
        owned, versions = await self.repo.selected_versions(user_id, command.document_ids)
        if len(owned) != len(command.document_ids) or {version.id for version, _ in versions} != set(version_ids):
            return []
        return await self.repo.retrieve(version_ids, ' '.join(terms))

    async def ask(self, user_id, command, http_request_id):
        started = time.monotonic()
        # User-scoped DB serialization prevents concurrent retries from duplicating paid calls.
        await lock_active_user(self.db, user_id)
        request_id = f'qa:{user_id}:{command.request_key}'
        existing = await self.repo.by_key(user_id, request_id)
        if existing:
            scopes = await self.repo.scopes(existing.id, user_id)
            if existing.question != command.question or {doc.id for _, doc in scopes} != set(command.document_ids):
                raise AppError('SUBMISSION_CONFLICT', '同一请求编号不能用于不同的问题或资料范围', 409)
            return await self.serialize(existing)
        owned, versions = await self.repo.selected_versions(user_id, command.document_ids)
        if len(owned) != len(command.document_ids):
            raise AppError('DOCUMENT_NOT_FOUND', '资料不存在或无权访问', 404)
        if len(versions) != len(command.document_ids):
            raise AppError('DOCUMENT_NOT_READY', '所选资料尚未解析完成，请等待解析成功后提问', 422)
        record = QARecord(user_id=user_id, question=command.question, request_id=request_id,
                          prompt_version=QA_PROMPT_VERSION, status='pending')
        self.db.add(record)
        await self.db.flush()
        self.db.add_all([QAScope(user_id=user_id, qa_id=record.id, document_version_id=version.id,
                                source_title=doc.title, source_ref=doc.source_ref)
                         for version, doc in versions])
        version_ids = [version.id for version, _ in versions]
        chunks = await self.repo.retrieve(version_ids, command.question)
        calls = ModelCallService(self.db, http_request_id, 'qa')
        expansion_error = None
        deadline = None
        if (not chunks and getattr(self.provider, 'can_expand_query', False)
                and re.search(r'[\u4e00-\u9fff]', command.question)
                and await self.repo.has_english_text(version_ids)):
            await RuntimePolicyService(self.db).apply_provider(self.provider)
            settings = self.provider.client.settings
            deadline = time.monotonic() + settings.deepseek_timeout_seconds
            try:
                chunks = await self.expanded_chunks(calls, user_id, version_ids, command,
                                                    min(5, settings.deepseek_timeout_seconds / 2))
            except (ValidationError, ValueError):
                expansion_error = '问答检索词未通过校验，请稍后重试。'
            except AppError as error:
                if error.status_code == 429 or error.code == 'MODEL_DISABLED':
                    raise
                expansion_error = '问答检索暂不可用，请稍后重试。'
        sources = {f'S{index}': chunk for index, chunk in enumerate(chunks, 1)}
        citations = []
        if not chunks:
            record.status = 'failed' if expansion_error else 'insufficient'
            record.answer = expansion_error or INSUFFICIENT
        else:
            if deadline is None:
                await RuntimePolicyService(self.db).apply_provider(self.provider)
            context = {'question': command.question, 'sources': [
                {'id': name, 'text': chunk.content} for name, chunk in sources.items()]}

            async def answer():
                if deadline is None:
                    return await self.provider.answer(context)
                try:
                    async with asyncio.timeout(max(0, deadline - time.monotonic())):
                        return await self.provider.answer(context)
                except TimeoutError:
                    raise AppError('AI_TIMEOUT', 'AI回答超时，请稍后重新提问', 504) from None

            if deadline is None:
                reservation = await calls.reserve(user_id, 'answer', self.provider)
            try:
                if deadline is not None:
                    reservation = await calls.reserve(user_id, 'answer', self.provider)
                reply = await calls.invoke(reservation, answer)
                output = QAOutput.model_validate_json(reply.content)
                answer, citations = self.grounded_answer(output, sources)
                record.status = 'completed' if output.supported else 'insufficient'
                record.answer, record.model_version = answer, reply.model
                record.token_usage = reply.token_usage
            except (ValidationError, ValueError):
                record.status, record.answer = 'failed', 'AI回答的引用未通过校验，请稍后重新提问。'
                citations = []
            except AppError as error:
                record.status, record.answer = 'failed', error.message
                citations = []
        # Recheck after model I/O and hold shared source locks until the answer commits.
        still_owned = await self.repo.lock_sources(user_id, command.document_ids)
        scopes = await self.repo.scopes(record.id, user_id)
        if len(still_owned) != len(command.document_ids) or any(
            version.parse_status != 'ready' or not self.repo.allowed(doc, user_id) for version, doc in scopes):
            record.status, record.answer = 'insufficient', INSUFFICIENT
            citations = []
        self.db.add_all([QACitation(user_id=user_id, qa_id=record.id, **citation) for citation in citations])
        record.latency_ms = int((time.monotonic()-started)*1000)
        await self.db.commit()
        return await self.serialize(record)
