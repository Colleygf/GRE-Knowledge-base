import asyncio
from dataclasses import dataclass
from datetime import timedelta
import json
import os
from pathlib import Path
import sys
from uuid import UUID, uuid4

from sqlalchemy import and_, or_, select

from app.core.config import get_settings
from app.core.time import ensure_aware, utcnow
from app.models.document import DocumentVersion, KnowledgeChunk, SourceDocument
from app.models.document_parse import DocumentParseJob
from app.parsers.document_parser import ParseFailure


@dataclass(frozen=True)
class ClaimedParse:
    version_id: UUID
    document_id: UUID
    token: UUID
    storage_key: str
    format: str


async def extract_in_process(claim):
    settings = get_settings()
    root = Path(settings.storage_dir).resolve()
    path = (root / claim.storage_key).resolve()
    if not path.is_relative_to(root):
        raise ParseFailure('原文件路径无效')
    backend = str(Path(__file__).resolve().parents[2])
    env = os.environ.copy()
    # The child uses the same installed packages as the Worker (including local test runtimes).
    env['PYTHONPATH'] = os.pathsep.join([backend, *[str(p) for p in sys.path if p]])
    process = await asyncio.create_subprocess_exec(
        sys.executable, '-m', 'app.parsers.document_parser', claim.format, str(path),
        cwd=backend, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), settings.document_parse_timeout_seconds)
    except (TimeoutError, asyncio.CancelledError) as error:
        if process.returncode is None:
            process.kill()
        await process.wait()
        if isinstance(error, asyncio.CancelledError):
            raise
        raise ParseFailure('解析超时，将自动重试；文件较复杂时请拆分', retryable=True) from None
    try:
        if process.returncode or len(stdout) > 5_000_000:
            raise ValueError('invalid child output')
        result = json.loads(stdout)
        if not result['ok']:
            raise ParseFailure(result['error'], retryable=result.get('retryable', False))
        chunks = result['chunks']
        if (not isinstance(chunks, list) or not chunks or len(chunks) > 200_000
                or sum(len(item['content']) for item in chunks) > 200_000
                or any(not isinstance(item['content'], str) or not 1 <= len(item['content']) <= 1000
                       or not isinstance(item['locator'], dict) for item in chunks)):
            raise ValueError('invalid chunks')
        return chunks
    except (ValueError, KeyError, TypeError):
        raise ParseFailure('解析进程未正常返回，将自动重试', retryable=True) from None


class DocumentParseService:
    MAX_ATTEMPTS = 3

    def __init__(self, session_factory, parser=extract_in_process, clock=utcnow):
        self.sessions, self.parser, self.clock = session_factory, parser, clock

    async def claim_next(self):
        now = self.clock()
        async with self.sessions() as db:
            statement = select(DocumentParseJob, DocumentVersion).join(
                DocumentVersion, DocumentVersion.id == DocumentParseJob.version_id).join(
                SourceDocument, SourceDocument.id == DocumentVersion.document_id).where(
                SourceDocument.status != 'deleted',
                DocumentVersion.format.in_(['pdf', 'docx']), DocumentParseJob.available_at <= now,
                or_(DocumentVersion.parse_status == 'pending', and_(
                    DocumentVersion.parse_status == 'running', DocumentParseJob.lease_until <= now))
            ).order_by(DocumentParseJob.available_at, DocumentParseJob.version_id).limit(1).with_for_update(
                skip_locked=True, of=[DocumentParseJob, DocumentVersion])
            row = (await db.execute(statement)).first()
            if row is None:
                return None
            job, version = row
            if job.attempts >= self.MAX_ATTEMPTS:
                version.parse_status = 'failed'
                version.error_message = '解析任务多次中断，请检查文件后手动重试'
                job.lease_until = job.lease_token = None
                await db.commit()
                return None
            job.attempts += 1
            job.lease_token = uuid4()
            job.lease_until = now + timedelta(seconds=get_settings().document_parse_timeout_seconds+30)
            version.parse_status, version.error_message = 'running', None
            claim = ClaimedParse(version.id, version.document_id, job.lease_token,
                                 version.storage_key, version.format)
            await db.commit()
            return claim

    async def finish(self, claim, chunks=None, error=None):
        async with self.sessions() as db:
            # Same document-first lock order as deletion and user revisions.
            doc = await db.scalar(select(SourceDocument).where(
                SourceDocument.id == claim.document_id).with_for_update())
            job = await db.scalar(select(DocumentParseJob).where(
                DocumentParseJob.version_id == claim.version_id).with_for_update())
            version = await db.get(DocumentVersion, claim.version_id)
            if (doc is None or job is None or version is None or doc.status == 'deleted'
                    or version.parse_status != 'running' or job.lease_token != claim.token
                    or ensure_aware(job.lease_until) <= self.clock()):
                return False
            job.lease_until = job.lease_token = None
            if error:
                version.error_message = str(error)
                retry = error.retryable and job.attempts < self.MAX_ATTEMPTS
                version.parse_status = 'pending' if retry else 'failed'
                job.available_at = self.clock() + timedelta(seconds=2*job.attempts)
            else:
                self._validate_chunks(chunks)
                self._add_chunks(db, version.id, chunks)
                version.parse_status, version.error_message = 'ready', None
                doc.updated_at = self.clock()
            await db.commit()
            return True

    @staticmethod
    def _validate_chunks(chunks):
        if not chunks or sum(len(item['content']) for item in chunks) > 200_000:
            raise ParseFailure('提取正文为空或超过长度上限')

    @staticmethod
    def _add_chunks(db, version_id, chunks):
        db.add_all([KnowledgeChunk(document_version_id=version_id, content=item['content'],
                    locator=item['locator'], index_status='pending') for item in chunks])

    async def process_once(self):
        claim = await self.claim_next()
        if claim is None:
            return False
        try:
            chunks = await self.parser(claim)
            await self.finish(claim, chunks=chunks)
        except ParseFailure as error:
            await self.finish(claim, error=error)
        except OSError:
            await self.finish(claim, error=ParseFailure('暂时无法启动解析组件，请稍后重试', retryable=True))
        return True
