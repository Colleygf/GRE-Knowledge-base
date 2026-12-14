"""Private JSON export and durable, replayable account erasure.

The external signed deletion journal must be on storage independent of DB backups.
Erasure intent is fsynced before DB revocation. A crash can leave an intent pending;
the scheduled cleanup replays it, so restoring an older DB cannot revive an account.
"""
import hashlib
import hmac
import json
import os
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select, update, delete, insert, text
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import verify_password
from app.core.time import utcnow, ensure_aware
from app.models.user import UserProfile
from app.models.data_governance import DataJob, DeletionLedger
from app.repositories.data_governance_repo import DataGovernanceRepository

class DeletionJournal:
    def __init__(self, root=None, key=None):
        settings = get_settings()
        self.root = Path(root or settings.governance_dir).resolve()
        self.key = (key or settings.deletion_ledger_key.get_secret_value()).encode()
        if len(self.key) < 32:
            raise AppError('GOVERNANCE_NOT_CONFIGURED', '数据管理需要配置独立删除清单及至少32字符的持久密钥', 503)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root / 'deletions.jsonl'
        identity = self.root / 'journal-identity.json'
        if not identity.exists():
            if self.path.exists():
                raise RuntimeError('Deletion journal identity missing; refusing an unbound journal')
            item = {'journal_id': str(uuid4())}
            item['signature'] = self.sign(item)
            try:
                fd = os.open(identity, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                with os.fdopen(fd, 'w') as handle:
                    json.dump(item, handle)
                    handle.flush(); os.fsync(handle.fileno())
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
        item = json.loads(identity.read_text())
        signature = item.pop('signature')
        if not hmac.compare_digest(signature, self.sign(item)):
            raise RuntimeError('Deletion journal identity/key verification failed')
        self.identity = item['journal_id']
        if not self.path.is_file():
            raise RuntimeError('Deletion journal records missing; refusing operation')

    def subject(self, user_id):
        return hmac.new(self.key, ('user:' + str(user_id)).encode(), hashlib.sha256).hexdigest()

    def sign(self, record):
        return hmac.new(self.key, json.dumps(record, sort_keys=True, separators=(',', ':')).encode(), hashlib.sha256).hexdigest()

    def append(self, user_id):
        record = {'id': str(uuid4()), 'subject_hash': self.subject(user_id), 'revoked_at': utcnow().isoformat(), 'scope': 'account'}
        record['signature'] = self.sign(record)
        # A single O_APPEND write prevents multi-worker records interleaving.
        fd = os.open(self.path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
        try:
            os.write(fd, (json.dumps(record, sort_keys=True) + '\n').encode())
            os.fsync(fd)
        finally:
            os.close(fd)
        return record

    def records(self):
        if not self.path.exists():
            return []
        records = []
        for line in self.path.read_text(encoding='utf-8').splitlines():
            try:
                item = json.loads(line)
                signature = item.pop('signature')
                if not hmac.compare_digest(signature, self.sign(item)) or item.get('scope') != 'account':
                    raise ValueError('signature')
                UUID(item['id'])
                if len(item['subject_hash']) != 64:
                    raise ValueError('subject')
                records.append(item)
            except (ValueError, KeyError, TypeError) as exc:
                raise RuntimeError('Deletion journal verification failed; restore/cleanup refused') from exc
        return records


class DataGovernanceService:
    def __init__(self, db):
        self.db = db
        self.repo = DataGovernanceRepository(db)

    async def reauthenticate(self, user_id, password):
        user = await self.db.scalar(select(UserProfile).where(UserProfile.id == user_id).with_for_update())
        if user is None or user.status != 'active' or not verify_password(user.password_hash, password):
            raise AppError('REAUTHENTICATION_FAILED', '再次身份验证失败', 403)
        return user

    @staticmethod
    def serialize_job(job):
        return {'id': str(job.id), 'kind': job.kind, 'status': job.status, 'expires_at': job.expires_at,
                'completed_at': job.completed_at, 'created_at': job.created_at,
                'download_available': job.kind == 'export' and job.status == 'completed' and job.expires_at is not None and ensure_aware(job.expires_at) > utcnow()}

    async def audit(self, tables, actor_id, event, request_id):
        table = tables.get('audit_event')
        if table is not None:
            await self.db.execute(insert(table).values(id=uuid4(), actor_id=actor_id, event_type=event,
                object_ref={'scope': 'personal_account'}, result='success', before_after_summary={},
                request_id=request_id[:100], retention_until=utcnow() + timedelta(days=90), created_at=utcnow()))

    async def redact_revoked_model_content(self, user_id, tables):
        from app.models.qa import QARecord
        from app.services.error_analysis_service import ErrorAnalysisService
        from app.services.qa_service import QAService

        records = await self.db.scalars(select(QARecord).where(QARecord.user_id == user_id))
        qa = QAService(self.db)
        revoked = {record.id for record in records if not (await qa.serialize(record))['content_available']}
        for record in tables.get('qa_record', []):
            if record['id'] in revoked:
                record['answer'] = None
        for name in ('qa_scope', 'qa_citation'):
            if name in tables:
                tables[name] = [row for row in tables[name] if row['qa_id'] not in revoked]

        analyses = tables.get('error_analysis', [])
        contexts = {row['id']: {point_id for item in row['evidence_refs']
                    for point_id in item.get('knowledge_context', [])} for row in analyses}
        points = set().union(*contexts.values())
        accessible = {str(row[0].id) for row in await ErrorAnalysisService(self.db).visible_knowledge(user_id, points)}
        for row in analyses:
            if not contexts[row['id']] <= accessible:
                row.update(candidate_labels=[], evidence_refs=[], comment=None)
            else:
                row['evidence_refs'] = [item for item in row['evidence_refs'] if 'knowledge_context' not in item]

    async def export(self, user_id, password, request_id):
        journal = DeletionJournal()
        await self.reauthenticate(user_id, password)
        tables = await self.repo.tables()
        data = {'format': 'gre-personal-data-v1', 'exported_at': utcnow().isoformat(), 'tables': {}}
        excluded = {'auth_session', 'audit_event', 'data_job', 'login_attempt'}
        forbidden = {'password_hash', 'token_hash', 'download_token_hash', 'storage_key', 'vector_key', 'request_id', 'request_key', 'submission_key'}
        for name, table in tables.items():
            if name in excluded:
                continue
            criterion = table.c.user_id == user_id if 'user_id' in table.c else None
            if name == 'user_profile':
                criterion = table.c.id == user_id
            if name == 'source_document':
                criterion = table.c.owner_id == user_id
            if name == 'document_version':
                criterion = table.c.document_id.in_(select(tables['source_document'].c.id).where(tables['source_document'].c.owner_id == user_id))
            if name == 'document_labels':
                criterion = table.c.document_id.in_(select(tables['source_document'].c.id).where(tables['source_document'].c.owner_id == user_id))
            if name in {'knowledge_chunk', 'knowledge_point'}:
                versions = select(tables['document_version'].c.id).where(tables['document_version'].c.document_id.in_(select(tables['source_document'].c.id).where(tables['source_document'].c.owner_id == user_id)))
                criterion = table.c.document_version_id.in_(versions) if name == 'knowledge_chunk' else table.c.chunk_id.in_(select(tables['knowledge_chunk'].c.id).where(tables['knowledge_chunk'].c.document_version_id.in_(versions)))
            if criterion is None:
                continue
            columns = [c for c in table.c if c.name not in forbidden]
            rows = (await self.db.execute(select(*columns).where(criterion))).mappings().all()
            data['tables'][name] = [dict(row) for row in rows]
        await self.redact_revoked_model_content(user_id, data['tables'])
        job = DataJob(id=uuid4(), user_id=user_id, kind='export', status='completed',
                      expires_at=utcnow() + timedelta(minutes=15), completed_at=utcnow())
        exports = journal.root / 'exports'
        exports.mkdir(mode=0o700, exist_ok=True)
        path = exports / f'{job.id}.json'
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as handle:
                json.dump(data, handle, ensure_ascii=False, default=str)
                handle.flush()
                os.fsync(handle.fileno())
            job.storage_key = path.name
            self.db.add(job)
            await self.audit(tables, user_id, 'personal_data.export', request_id)
            await self.db.commit()
        except Exception:
            path.unlink(missing_ok=True)
            await self.db.rollback()
            raise
        return self.serialize_job(job)

    async def owned_job(self, user_id, job_id):
        job = await self.db.scalar(select(DataJob).where(DataJob.user_id == user_id, DataJob.id == job_id))
        if not job:
            raise AppError('NOT_FOUND', '任务不存在', 404)
        return job

    async def jobs(self, user_id):
        return [self.serialize_job(j) for j in (await self.db.scalars(select(DataJob).where(DataJob.user_id == user_id).order_by(DataJob.created_at.desc()).limit(30))).all()]

    async def job(self, user_id, job_id):
        return self.serialize_job(await self.owned_job(user_id, job_id))

    async def download(self, user_id, job_id):
        job = await self.owned_job(user_id, job_id)
        if not self.serialize_job(job)['download_available']:
            raise AppError('EXPORT_EXPIRED', '导出已过期，请重新生成', 410)
        path = DeletionJournal().root / 'exports' / f'{job.id}.json'
        if not path.is_file():
            raise AppError('EXPORT_EXPIRED', '导出文件已清理，请重新生成', 410)
        return path.read_bytes()

    async def ensure_erasable(self, tables, user_id):
        docs = tables['source_document']
        owned = select(docs.c.id).where(docs.c.owner_id == user_id)
        # Published teaching content must be transferred explicitly. It may have
        # immutable references from another learner's attempts or review history.
        shared = await self.db.scalar(select(docs.c.id).where(docs.c.owner_id == user_id, docs.c.visibility != 'private').limit(1))
        versions = select(tables['document_version'].c.id).where(tables['document_version'].c.document_id.in_(owned))
        for name in ('question_version', 'vocabulary_entry'):
            t = tables.get(name)
            if t is not None and await self.db.scalar(select(t.c.id).where(t.c.document_version_id.in_(versions)).limit(1)):
                shared = True
        if shared:
            raise AppError('SHARED_CONTENT_TRANSFER_REQUIRED', '账号拥有教学题目、词条或共享资料，请先由管理员转移内容归属，再删除账号；历史成绩不会被改写', 409)

    async def delete_account(self, user_id, password, request_id):
        journal = DeletionJournal()
        user = await self.reauthenticate(user_id, password)
        tables = await self.repo.tables()
        await self.ensure_erasable(tables, user_id)
        record = journal.append(user_id)
        from datetime import datetime
        revoked = datetime.fromisoformat(record['revoked_at'])
        ledger = DeletionLedger(id=UUID(record['id']), subject_hash=record['subject_hash'], scope_ref={'scope': 'account'},
                                access_revoked_at=revoked, purge_deadline=revoked + timedelta(hours=24))
        job = DataJob(id=uuid4(), user_id=user_id, kind='delete', status='pending')
        self.db.add_all([ledger, job])
        user.status = 'deleted'
        sessions = tables['auth_session']
        await self.db.execute(update(sessions).where(sessions.c.user_id == user_id).values(revoked_at=revoked))
        await self.audit(tables, None, 'personal_data.delete', request_id)
        await self.db.commit()  # Access revoked even if subsequent disk cleanup fails.
        try:
            await self.purge(user_id, journal)
            ledger.purged_at = utcnow()
            job.status = 'completed'
            job.completed_at = utcnow()
            await self.db.commit()
        except (OSError, AppError):
            await self.db.rollback()  # Scheduled cleanup retries the signed intent.
        return {'id': str(job.id), 'kind': 'delete', 'status': job.status, 'access_revoked': True, 'purge_deadline': ledger.purge_deadline}

    async def purge(self, user_id, journal):
        # Keep the same user -> budget-lock order as model services. A stale
        # in-flight request must not hold the user lock while we hold its budget.
        await self.db.scalar(select(UserProfile).where(UserProfile.id == user_id).with_for_update())
        tables = await self.repo.tables()
        await self.ensure_erasable(tables, user_id)
        docs, versions, chunks = [tables[n] for n in ('source_document', 'document_version', 'knowledge_chunk')]
        # Serialize with parser completion before clearing chunks and source state.
        await self.db.execute(select(docs.c.id).where(docs.c.owner_id == user_id).order_by(docs.c.id).with_for_update())
        docids = select(docs.c.id).where(docs.c.owner_id == user_id)
        vids = select(versions.c.id).where(versions.c.document_id.in_(docids))
        cids = select(chunks.c.id).where(chunks.c.document_version_id.in_(vids))
        root = Path(get_settings().storage_dir).resolve()
        keys = (await self.db.scalars(select(versions.c.storage_key).where(versions.c.document_id.in_(docids)))).all()
        for key in keys:
            if not key:
                continue
            path = (root / key).resolve()
            if not path.is_relative_to(root) or path == root:
                raise AppError('INVALID_STORAGE_KEY', '清理路径校验失败', 500)
            path.unlink(missing_ok=True)
        # Backups can contain orphan files created after the DB snapshot. Purge
        # the fixed owner directory as well, so replay also removes those bytes.
        owner_dir = root / str(user_id)
        if owner_dir.is_symlink() or not owner_dir.resolve().is_relative_to(root):
            raise AppError('INVALID_STORAGE_KEY', '清理目录校验失败', 500)
        if owner_dir.is_dir():
            import shutil
            shutil.rmtree(owner_dir)
        for job in (await self.db.scalars(select(DataJob).where(DataJob.user_id == user_id, DataJob.kind == 'export'))).all():
            (journal.root / 'exports' / f'{job.id}.json').unlink(missing_ok=True)
        # Delete child rows in reverse FK order, but retain minimal user/job IDs.
        # Wait for pre-revocation independent model-budget reservations before
        # deleting their no-FK rows; later reservations observe deleted status.
        if self.db.bind.dialect.name == 'postgresql':
            await self.db.execute(text('SELECT pg_advisory_xact_lock(741205)'))
        metadata = next(iter(tables.values())).metadata
        for table in reversed(metadata.sorted_tables):
            if table.name in {'user_profile', 'data_job', 'audit_event'}:
                continue
            if 'user_id' in table.c:
                await self.db.execute(delete(table).where(table.c.user_id == user_id))
        kp = tables.get('knowledge_point')
        labels = tables.get('document_labels')
        if labels is not None:
            await self.db.execute(delete(labels).where(labels.c.document_id.in_(docids)))
        if kp is not None:
            await self.db.execute(update(kp).where(kp.c.chunk_id.in_(cids)).values(name='[deleted]', description='', active=False))
        await self.db.execute(update(chunks).where(chunks.c.document_version_id.in_(vids)).values(content='', locator={}, index_status='deleted', vector_key=None, embedding_version=None))
        await self.db.execute(update(versions).where(versions.c.document_id.in_(docids)).values(storage_key='', file_hash='', parse_status='deleted', error_message=None))
        parse_jobs = tables.get('document_parse_job')
        if parse_jobs is not None:
            await self.db.execute(delete(parse_jobs).where(parse_jobs.c.version_id.in_(vids)))
        tombstone = dict(title='[deleted]', source_ref='', license_note=None, status='deleted', visibility='private')
        if 'metadata_history' in docs.c:
            tombstone['metadata_history'] = []
        await self.db.execute(update(docs).where(docs.c.owner_id == user_id).values(**tombstone))
        audits = tables.get('audit_event')
        if audits is not None:
            await self.db.execute(update(audits).where(audits.c.actor_id == user_id).values(actor_id=None, object_ref={}, before_after_summary={}))
        for name, columns in {'content_workflow': ('author_id', 'reviewer_id'), 'runtime_policy': ('actor_id',), 'config_version': ('actor_id',)}.items():
            table = tables.get(name)
            if table is not None:
                for column in columns:
                    if column in table.c:
                        values = {column: None}
                        if 'review_note' in table.c:
                            values['review_note'] = None
                        await self.db.execute(update(table).where(table.c[column] == user_id).values(values))
        await self.db.execute(update(UserProfile).where(UserProfile.id == user_id).values(username='deleted_' + user_id.hex, display_name='已删除用户', password_hash='!', target_date=None, status='deleted'))
        await self.db.execute(update(DataJob).where(DataJob.user_id == user_id).values(storage_key=None, download_token_hash=None, expires_at=None))

    async def replay(self):
        journal = DeletionJournal()
        # Validate the entire manifest before changing any restored account.
        records = journal.records()
        users = (await self.db.scalars(select(UserProfile))).all()
        subjects = {journal.subject(u.id): u for u in users}
        count = 0
        for record in records:
            user = subjects.get(record['subject_hash'])
            if user is None:
                continue
            await self.purge(user.id, journal)
            ledger = await self.db.get(DeletionLedger, UUID(record['id']))
            if ledger is not None:
                ledger.purged_at = utcnow()
            await self.db.execute(update(DataJob).where(DataJob.user_id == user.id, DataJob.kind == 'delete').values(status='completed', completed_at=utcnow()))
            await self.db.commit()
            count += 1
        return count

    async def cleanup_expired(self):
        journal = DeletionJournal()
        expired = (await self.db.scalars(select(DataJob).where(DataJob.kind == 'export', DataJob.expires_at <= utcnow()))).all()
        for job in expired:
            (journal.root / 'exports' / f'{job.id}.json').unlink(missing_ok=True)
            job.storage_key = None
        # Clean files whose creation transaction was interrupted before its job
        # row committed. Download validity remains governed by DB expiry.
        import time
        folder = journal.root / 'exports'
        if folder.is_dir():
            for path in folder.glob('*.json'):
                try:
                    UUID(path.stem)
                except ValueError:
                    continue
                if path.is_file() and not path.is_symlink() and path.stat().st_mtime <= time.time() - 15 * 60:
                    path.unlink()
        await self.db.commit()
        return len(expired)
