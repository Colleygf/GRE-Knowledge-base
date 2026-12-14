"""Daily private DB + immutable attachments backup; prune only managed sets after 7 days.

Deletion journal/key deliberately stay OUTSIDE these snapshots and must be retained
independently. Run cleanup_data.py before restoring/exposing any backup.
"""
import json
import os
import sys
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.core.config import get_settings
from app.services.data_governance_service import DeletionJournal
from ops_common import pg_run, digest, private_directory

def backup(destination):
    journal = DeletionJournal()
    journal.records()  # Fail closed on a corrupted deletion journal.
    target = private_directory(destination)
    if target == journal.root or target.is_relative_to(journal.root) or journal.root.is_relative_to(target):
        raise ValueError('Deletion journal must be independent of the backup directory')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    folder = target / ('gre-backup-' + stamp)
    folder.mkdir(mode=0o700)
    with (folder / 'database.sql').open('wb') as handle:
        pg_run('pg_dump', get_settings().database_url, ['--no-owner', '--no-acl'], stdout=handle)
    root = Path(get_settings().storage_dir).resolve()
    with tarfile.open(folder / 'attachments.tar.gz', 'w:gz') as archive:
        if root.exists():
            for file in root.rglob('*'):
                if file.is_symlink():
                    raise ValueError('Attachment symlinks are prohibited')
                if file.is_file():
                    archive.add(file, arcname=file.relative_to(root).as_posix(), recursive=False)
    manifest = {'format': 'gre-backup-v1', 'journal_id': journal.identity, 'created_at': datetime.now(timezone.utc).isoformat(),
                'expires_at': (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
                'files': {name: digest(folder / name) for name in ('database.sql', 'attachments.tar.gz')}}
    (folder / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    prune(target)
    return folder

def prune(target):
    import shutil
    now = datetime.now(timezone.utc)
    for folder in target.glob('gre-backup-*'):
        if folder.is_symlink() or not folder.is_dir() or folder.resolve().parent != target:
            continue
        manifest = folder / 'manifest.json'
        if not manifest.is_file():
            # Interrupted sets contain private data too; expire by creation mtime.
            expiry = datetime.fromtimestamp(folder.stat().st_mtime, timezone.utc) + timedelta(days=7)
        else:
            info = json.loads(manifest.read_text(encoding='utf-8'))
            if info.get('format') != 'gre-backup-v1':
                continue
            expiry = min(datetime.fromisoformat(info['expires_at']), datetime.fromisoformat(info['created_at']) + timedelta(days=7))
        if expiry <= now:
            shutil.rmtree(folder)

if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python scripts/backup_data.py PRIVATE_BACKUP_DIRECTORY')
    print('Backup completed:', backup(sys.argv[1]).name)
