"""Opt-in real PG dump/restore and signed-deletion replay on isolated databases."""
import json
import os
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from time import perf_counter
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.main import app
from app.db.session import get_db
from app.core.config import get_settings
from app.models.management import RuntimeQuotaReservation

URL = os.environ.get('GRE_GOVERNANCE_TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not URL, reason='Dedicated PostgreSQL governance test database required')

async def test_pg_backup_restore_never_revives_deleted_account(tmp_path, monkeypatch, record_property):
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
            index = await client.post(f'/api/v1/documents/{document_id}/index/rebuild', headers=headers)
            assert index.status_code == 200 and index.json()['data']['index_status'] == 'ready'
            owner_files = Path(settings.storage_dir) / user['id']
            assert list(owner_files.rglob('*.txt')) and list(owner_files.rglob('index-*.json'))
            survivor_name = 'survivor_' + suffix
            assert (await client.post('/api/v1/auth/register', json={
                'username': survivor_name, 'display_name': 'Survivor', 'password': password})).status_code == 201
            survivor_login = await client.post('/api/v1/auth/login', json={'username': survivor_name, 'password': password})
            survivor = survivor_login.json()['data']
            survivor_headers = {'Authorization': 'Bearer ' + survivor['token']}
            alive = await client.post('/api/v1/documents', headers=survivor_headers,
                data={'title': 'survivor', 'source_ref': 'test-only'},
                files={'file': ('survivor.txt', b'control-survives-restore', 'text/plain')})
            assert alive.status_code == 201
            from app.models.document_labels import DocumentLabels
            async with factory() as db:
                db.add(DocumentLabels(document_id=uuid.UUID(document_id), labels={'document':['private-pg-label']}))
                db.add(RuntimeQuotaReservation(user_id=uuid.UUID(user['id']), feature='qa',
                    request_key='model-call-test', usage_date=date.today(),
                    call_metadata={'request_id': 'test-trace', 'status': 'succeeded'}))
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
            backup_point = datetime.now(timezone.utc)
            backup_started = perf_counter()
            snapshot = await asyncio.to_thread(backup, tmp_path / 'backups')
            record_property('backup_seconds', round(perf_counter()-backup_started, 6))
            manifest = json.loads((snapshot/'manifest.json').read_text(encoding='utf-8'))
            record_property('backup_manifest_utc', manifest['created_at'])
            # Simulate a filesystem file not present in the database snapshot.
            orphan = Path(settings.storage_dir) / user['id'] / 'orphan.txt'
            orphan.parent.mkdir(parents=True, exist_ok=True)
            orphan.write_text('orphan-sensitive-body')
            deleted_at = datetime.now(timezone.utc)
            delete_started = perf_counter()
            response = await client.post('/api/v1/data/delete', headers=headers, json={'password': password, 'confirmation': 'DELETE MY DATA'})
            delete_elapsed = perf_counter()-delete_started
            assert response.status_code == 202, response.text
            assert response.json()['data']['status'] == 'completed'
            assert not owner_files.exists()
            assert (await client.get('/api/v1/auth/me', headers=headers)).status_code == 401
            revocation_verified = perf_counter()-delete_started
            async with engine.connect() as conn:
                remaining = await conn.scalar(text("""SELECT count(*) FROM gre.knowledge_chunk c
                    JOIN gre.document_version v ON v.id=c.document_version_id
                    WHERE v.document_id=:id AND (c.content <> '' OR c.vector_key IS NOT NULL OR
                    c.index_status <> 'deleted')"""), {'id': uuid.UUID(document_id)})
                assert remaining == 0
            cleanup_verified = perf_counter()-delete_started
            assert cleanup_verified < 24*3600
            record_property('cleanup_response_seconds', round(delete_elapsed,6))
            record_property('old_token_401_verified_seconds', round(revocation_verified,6))
            record_property('cleanup_verified_seconds', round(cleanup_verified,6))
            from restore_data import restore
            restored_files = tmp_path / 'restored-attachments'
            target = 'gre_restore_gov_' + suffix
            simulated_loss = datetime.now(timezone.utc)
            backup_age = (simulated_loss-backup_point).total_seconds()
            restore_started = perf_counter()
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
                    assert await conn.scalar(text('SELECT count(*) FROM gre.runtime_quota_reservation WHERE user_id=:id'),
                                             {'id': uuid.UUID(user['id'])}) == 0
                    assert await conn.scalar(text('SELECT status FROM gre.user_profile WHERE username=:name'),
                                             {'name': survivor_name}) == 'active'
                assert not (restored_files / user['id']).exists()
                survivor_files = list((restored_files/survivor['user']['id']).rglob('*.txt'))
                assert len(survivor_files) == 1 and survivor_files[0].read_bytes() == b'control-survives-restore'
                restore_verified = perf_counter()-restore_started
                assert backup_age <= 24*3600 and restore_verified <= 2*3600
                record_property('deletion_request_utc', deleted_at.isoformat())
                record_property('simulated_restore_start_utc', simulated_loss.isoformat())
                record_property('simulated_rpo_upper_bound_seconds', round(backup_age,6))
                record_property('local_rto_to_verification_seconds', round(restore_verified,6))
            finally:
                await restored.dispose()
    finally:
        app.dependency_overrides.pop(get_db, None)
        await engine.dispose()
