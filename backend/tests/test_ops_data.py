"""Offline guards for retention and restore target validation."""
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest

def scripts(monkeypatch):
    folder = Path(__file__).resolve().parents[1] / 'scripts'
    monkeypatch.syspath_prepend(str(folder))
    import backup_data, restore_data
    return backup_data, restore_data

def test_backup_retention_only_managed_seven_days(monkeypatch, tmp_path):
    backup, _ = scripts(monkeypatch)
    old = tmp_path / 'gre-backup-old'; old.mkdir()
    current = tmp_path / 'gre-backup-current'; current.mkdir()
    unrelated = tmp_path / 'user-folder'; unrelated.mkdir()
    now = datetime.now(timezone.utc)
    for folder, created in [(old, now - timedelta(days=8)), (current, now)]:
        (folder / 'manifest.json').write_text(json.dumps({'format': 'gre-backup-v1', 'created_at': created.isoformat(), 'expires_at': (created + timedelta(days=7)).isoformat()}))
    backup.prune(tmp_path.resolve())
    assert not old.exists() and current.exists() and unrelated.exists()

async def test_restore_refuses_production_target(monkeypatch, tmp_path):
    _, restore = scripts(monkeypatch)
    with pytest.raises(ValueError, match='new database'):
        await restore.restore(tmp_path, 'gre', tmp_path / 'restore-files')

def test_restore_rejects_invalid_manifest(monkeypatch, tmp_path):
    _, restore = scripts(monkeypatch)
    (tmp_path / 'manifest.json').write_text(json.dumps({'format': 'gre-backup-v1', 'files': {'../../outside': 'a'}}))
    with pytest.raises(ValueError, match='manifest'):
        restore.validate_backup(tmp_path)
