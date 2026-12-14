import hashlib
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.time import utcnow
from app.models.document import DocumentVersion, SourceDocument
from app.models.document_parse import DocumentParseJob
from app.models.user import UserProfile
from app.repositories.user_lock import lock_active_user
from app.parsers.document_parser import ParseFailure, validate_binary
from app.services.document_service import DocumentService


def file_kind(filename):
    kind = Path(filename or '').suffix.lower().removeprefix('.')
    if kind not in ('txt', 'pdf', 'docx'):
        raise AppError('UNSUPPORTED_FORMAT', '支持UTF-8 TXT、PDF和DOCX文件', 415)
    return kind


class DocumentImportService:
    def __init__(self, db):
        self.db = db
        self.documents = DocumentService(db)

    def validate(self, raw, kind):
        if not raw or len(raw) > get_settings().upload_max_bytes:
            raise AppError('INVALID_FILE_SIZE', '文件不能为空且不能超过20MB', 413 if raw else 422)
        if kind == 'txt':
            return self.documents.decode(raw)
        try:
            validate_binary(raw, kind)
        except ParseFailure as error:
            raise AppError('INVALID_FILE_FORMAT', str(error), 415) from None

    async def queue_version(self, doc, raw, kind, number):
        version_id = uuid4()
        key = f'{doc.owner_id}/{doc.id}/{version_id}.{kind}'
        path = self.documents.storage_path(key)
        self.db.add(DocumentVersion(id=version_id, document_id=doc.id, version=number,
                    file_hash=hashlib.sha256(raw).hexdigest(), storage_key=key,
                    format=kind, parse_status='pending'))
        await self.db.flush()
        self.db.add(DocumentParseJob(version_id=version_id))
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.write_bytes(raw)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return path

    async def create(self, user_id, title, source, raw, kind, confirm_duplicate=False):
        self.validate(raw, kind)
        await lock_active_user(self.db, user_id)
        duplicate = await self.db.scalar(select(SourceDocument.id).join(DocumentVersion).where(
            SourceDocument.owner_id == user_id, SourceDocument.status != 'deleted',
            DocumentVersion.file_hash == hashlib.sha256(raw).hexdigest()).limit(1))
        if duplicate and not confirm_duplicate:
            raise AppError('DUPLICATE_DOCUMENT', '你已经导入过相同文件，是否仍要另存一份？', 409)
        if kind == 'txt':
            return await self.documents.create(user_id, title, source, raw)
        self.validate(raw, kind)
        if not title.strip() or len(title.strip()) > 200 or not source.strip() or len(source) > 2000:
            raise AppError('INVALID_METADATA', '标题和来源必填，标题最多200字符，来源最多2000字符', 422)
        doc = SourceDocument(id=uuid4(), owner_id=user_id, title=title.strip(),
                             source_ref=source.strip(), visibility='private', status='draft')
        self.db.add(doc)
        path = None
        try:
            await self.db.flush()
            path = await self.queue_version(doc, raw, kind, 1)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            if path:
                path.unlink(missing_ok=True)
            raise
        return await self.documents.detail(doc.id, user_id)

    async def add_version(self, document_id, user_id, raw, kind):
        await lock_active_user(self.db, user_id)
        text = self.validate(raw, kind)
        doc = await self.documents.owned(document_id, user_id, lock=True)
        versions = await self.documents.repo.versions(document_id)
        number = max(version.version for version in versions) + 1
        path = None
        try:
            if kind == 'txt':
                path = await self.documents.add_version(doc, text, raw, number)
            else:
                path = await self.queue_version(doc, raw, kind, number)
            doc.updated_at = utcnow()
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            if path:
                path.unlink(missing_ok=True)
            raise
        return await self.documents.detail(document_id, user_id)

    async def retry(self, document_id, version_id, user_id):
        await lock_active_user(self.db, user_id)
        await self.documents.owned(document_id, user_id, lock=True)
        version = await self.db.scalar(select(DocumentVersion).where(
            DocumentVersion.id == version_id, DocumentVersion.document_id == document_id))
        job = await self.db.scalar(select(DocumentParseJob).where(
            DocumentParseJob.version_id == version_id).with_for_update())
        if version is None or job is None:
            raise AppError('VERSION_NOT_FOUND', '解析任务不存在或无权访问', 404)
        if version.parse_status == 'failed':
            job.attempts, job.available_at = 0, utcnow()
            job.lease_until = job.lease_token = None
            version.parse_status, version.error_message = 'pending', None
        elif version.parse_status not in ('pending', 'running'):
            raise AppError('VALIDATION_ERROR', '已成功解析的版本不可重跑，请上传新版本', 422)
        await self.db.commit()
        return await self.documents.detail(document_id, user_id)
