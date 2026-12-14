"""Opt-in real PG dump/restore and signed-deletion replay on isolated databases."""
import os
import uuid
from pathlib import Path
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.main import app
from app.db.session import get_db
from app.core.config import get_settings

URL = os.environ.get('GRE_GOVERNANCE_TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not URL, reason='Dedicated PostgreSQL governance test database required')

async def test_pg_backup_restore_never_revives_deleted_account(tmp_path, monkeypatch):
    assert URL and ('_test_' in URL or '_verify_' in URL)
    monkeypatch.setenv('GOVERNANCE_DIR', str(tmp_path / 'independent-journal'))
    monkeypatch.setenv('DELETION_LEDGER_KEY', 'test-only-durable-deletion-journal-key-0042')
    monkeypatch.setenv('DATABASE_URL', URL)
    admin = os.environ.get('GRE_GOVERNANCE_ADMIN_DATABASE_URL')
    if not admin:
        pytest.skip('Set GRE_GOVERNANCE_ADMIN_DATABASE_URL to a CREATEDB role for fresh-database recovery drill')
    monkeypatch.setenv('OPS_ADMIN_DATABASE_URL', admin)
    settings = get_settings()
    from pydantic import SecretStr
    monkeypatch.setattr(settings, 'governance_dir', str(tmp_path / 'independent-journal'))
    monkeypatch.setattr(settings, 'deletion_ledger_key', SecretStr('test-only-durable-deletion-journal-key-0042'))
    monkeypatch.setattr(settings, 'ops_admin_database_url', SecretStr(admin))
    monkeypatch.setattr(settings, 'database_url', URL)
    monkeypatch.setattr(settings, 'storage_dir', str(tmp_path / 'live-attachments'))
    engine = create_async_engine(URL, connect_args={'server_settings': {'search_path': 'gre,public'}})
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async def override():
        async with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    suffix = uuid.uuid4().hex[:12]
    password = 'Disposable-pg-demo-password-42'
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            name = 'erase_' + suffix
            response = await client.post('/api/v1/auth/register', json={'username': name, 'display_name': name, 'password': password})
            assert response.status_code == 201, response.text
            login = await client.post('/api/v1/auth/login', json={'username': name, 'password': password})
            user = login.json()['data']['user']
            headers = {'Authorization': 'Bearer ' + login.json()['data']['token']}
            response = await client.post('/api/v1/documents', headers=headers, data={'title': 'sensitive-title', 'source_ref': 'sensitive-source'}, files={'file': ('demo.txt', b'sensitive-body', 'text/plain')})
            assert response.status_code == 201, response.text
            document_id = response.json()['data']['id']
            from app.models.document_labels import DocumentLabels
            async with factory() as db:
                db.add(DocumentLabels(document_id=uuid.UUID(document_id), labels={'document':['private-pg-label']}))
                await db.commit()
            response = await client.post('/api/v1/data/exports', headers=headers, json={'password': password})
            assert response.status_code == 201, response.text
            download = await client.get('/api/v1/data/jobs/' + response.json()['data']['id'] + '/download', headers=headers)
            assert download.status_code == 200 and 'sensitive-body' in download.text
            assert 'password_hash' not in download.text
            assert 'private-pg-label' in download.text
            scripts = Path(__file__).resolve().parents[1] / 'scripts'
            monkeypatch.syspath_prepend(str(scripts))
            from backup_data import backup
            import asyncio
            snapshot = await asyncio.to_thread(backup, tmp_path / 'backups')
            # Simulate a filesystem file not present in the database snapshot.
            orphan = Path(settings.storage_dir) / user['id'] / 'orphan.txt'
            orphan.parent.mkdir(parents=True, exist_ok=True)
            orphan.write_text('orphan-sensitive-body')
            response = await client.post('/api/v1/data/delete', headers=headers, json={'password': password, 'confirmation': 'DELETE MY DATA'})
            assert response.status_code == 202, response.text
            assert response.json()['data']['status'] == 'completed'
            assert not orphan.exists()
            assert (await client.get('/api/v1/auth/me', headers=headers)).status_code == 401
            from restore_data import restore
            restored_files = tmp_path / 'restored-attachments'
            target = 'gre_restore_gov_' + suffix
            await restore(snapshot, target, restored_files)
            from urllib.parse import urlsplit, urlunsplit
            restored_url = urlunsplit(urlsplit(URL)._replace(path='/' + target))
            restored = create_async_engine(restored_url, connect_args={'server_settings': {'search_path': 'gre,public'}})
            try:
                async with restored.connect() as conn:
                    row = (await conn.execute(text('SELECT status,password_hash,display_name FROM gre.user_profile WHERE id=:id'), {'id': uuid.UUID(user['id'])})).one()
                    assert tuple(row) == ('deleted', '!', '已删除用户')
                    assert await conn.scalar(text("SELECT count(*) FROM gre.knowledge_chunk c JOIN gre.document_version v ON v.id=c.document_version_id JOIN gre.source_document d ON d.id=v.document_id WHERE d.owner_id=:id AND c.content <> ''"), {'id':uuid.UUID(user['id'])}) == 0
                    assert await conn.scalar(text('SELECT count(*) FROM gre.document_labels WHERE document_id=:id'), {'id':uuid.UUID(document_id)}) == 0
                    assert await conn.scalar(text('SELECT count(*) FROM gre.auth_session WHERE user_id=:id'), {'id': uuid.UUID(user['id'])}) == 0
                assert not (restored_files / user['id']).exists()
            finally:
                await restored.dispose()
    finally:
        app.dependency_overrides.pop(get_db, None)
        await engine.dispose()
