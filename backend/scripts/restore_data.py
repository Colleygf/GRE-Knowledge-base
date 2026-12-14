"""Restore ONLY into a fresh *_restore_* database and empty attachment directory.

Requires OPS_ADMIN_DATABASE_URL (CREATEDB) and DATABASE_URL for restored app role.
Current external GOVERNANCE_DIR/DELETION_LEDGER_KEY are mandatory. The restored DB
must never be exposed until this command exits successfully after deletion replay.
"""
import asyncio
import json
import os
import re
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ops_common import digest, pg_run, private_directory

def validate_backup(folder):
    raw = Path(folder).absolute()
    if raw.is_symlink():
        raise ValueError('Backup directory cannot be a symbolic link')
    folder = private_directory(raw)
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('format') != 'gre-backup-v1' or set(manifest.get('files', {})) != {'database.sql', 'attachments.tar.gz'}:
        raise ValueError('Invalid backup manifest')
    if datetime.fromisoformat(manifest['expires_at']) <= datetime.now(timezone.utc):
        raise ValueError('Backup expired (maximum retention is 7 days)')
    for name, checksum in manifest['files'].items():
        path = folder / name
        if path.is_symlink() or digest(path) != checksum:
            raise ValueError('Backup checksum verification failed')
    return folder

async def restore(folder, database, attachments):
    if not re.fullmatch(r'[a-z][a-z0-9_]*_restore_[a-z0-9_]+', database):
        raise ValueError('Target must be a new database named *_restore_*')
    folder = validate_backup(folder)
    attachments = private_directory(attachments)
    if any(attachments.iterdir()):
        raise ValueError('Attachment target must be empty')
    from app.services.data_governance_service import DeletionJournal
    journal = DeletionJournal()
    journal.records()  # Mandatory full verification before creating a database.
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('journal_id') != journal.identity:
        raise ValueError('Current deletion journal identity does not match backup; refusing restore')
    if attachments == journal.root or attachments.is_relative_to(journal.root) or journal.root.is_relative_to(attachments):
        raise ValueError('Attachment target cannot overlap the current deletion journal')
    from app.core.config import get_settings
    admin = get_settings().ops_admin_database_url.get_secret_value()
    app_url = get_settings().database_url
    if not admin or not app_url:
        raise ValueError('Set OPS_ADMIN_DATABASE_URL and DATABASE_URL in the environment')
    role = urlsplit(app_url).username
    if not role or not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_]*', role):
        raise ValueError('Invalid restored application role')
    # createdb fails if target already exists; never DROP or overwrite a database.
    pg_run('createdb', admin, ['--owner', role, database])
    parts = urlsplit(admin)
    target_admin = urlunsplit(parts._replace(path='/' + database))
    with (folder / 'database.sql').open('rb') as source:
        pg_run('psql', target_admin, ['--set', 'ON_ERROR_STOP=1'], stdin=source)
    # All database objects need ownership by the runtime role, not postgres.
    grant_sql = f'ALTER SCHEMA gre OWNER TO "{role}"; GRANT ALL ON ALL TABLES IN SCHEMA gre TO "{role}"; GRANT ALL ON ALL SEQUENCES IN SCHEMA gre TO "{role}";'
    import io
    import tempfile
    with tempfile.TemporaryFile() as sql:
        sql.write(grant_sql.encode()); sql.seek(0)
        pg_run('psql', target_admin, ['--set', 'ON_ERROR_STOP=1'], stdin=sql)
    with tarfile.open(folder / 'attachments.tar.gz') as archive:
        for member in archive.getmembers():
            path = (attachments / member.name).resolve()
            if not path.is_relative_to(attachments) or not member.isfile():
                raise ValueError('Unsafe attachment archive member')
        archive.extractall(attachments, filter='data')
    os.environ['DATABASE_URL'] = urlunsplit(urlsplit(app_url)._replace(path='/' + database))
    os.environ['STORAGE_DIR'] = str(attachments)
    from app.core.config import get_settings
    get_settings.cache_clear()
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from app.services.data_governance_service import DataGovernanceService
    engine = create_async_engine(get_settings().database_url, connect_args={'server_settings': {'search_path': 'gre,public'}})
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as db:
            count = await DataGovernanceService(db).replay()
        print(f'Restore and deletion replay completed: accounts={count}; expose only this verified target')
    finally:
        await engine.dispose()

if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit('Usage: python scripts/restore_data.py BACKUP_FOLDER NEW_restore_DATABASE EMPTY_ATTACHMENT_DIRECTORY')
    asyncio.run(restore(*sys.argv[1:]))
