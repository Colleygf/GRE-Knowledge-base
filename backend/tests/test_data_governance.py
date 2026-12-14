import json
from datetime import timedelta
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.models.data_governance import DataJob
from app.models.user import UserProfile
from app.core.time import utcnow
from app.services.data_governance_service import DeletionJournal, DataGovernanceService

PASSWORD = 'Strong-demo-password-42'

async def account(client, name):
    response = await client.post('/api/v1/auth/register', json={'username': name, 'password': PASSWORD, 'display_name': name})
    assert response.status_code == 201, response.text
    response = await client.post('/api/v1/auth/login', json={'username': name, 'password': PASSWORD})
    data = response.json()['data']
    return {'Authorization': 'Bearer ' + data['token']}, data['user']['id']

def configure(monkeypatch, tmp_path):
    monkeypatch.setenv('GOVERNANCE_DIR', str(tmp_path / 'governance'))
    monkeypatch.setenv('DELETION_LEDGER_KEY', 'unit-test-independent-persistent-key-42')
    from app.core.config import get_settings
    from pydantic import SecretStr
    monkeypatch.setattr(get_settings(), 'governance_dir', str(tmp_path / 'governance'))
    monkeypatch.setattr(get_settings(), 'deletion_ledger_key', SecretStr('unit-test-independent-persistent-key-42'))

async def test_export_owned_expiry_and_password(client, test_engine, monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path)
    headers, user_id = await account(client, 'export-owner')
    other, _ = await account(client, 'export-other')
    wrong = await client.post('/api/v1/data/exports', json={'password': 'wrong'}, headers=headers)
    assert wrong.status_code == 403
    exported = await client.post('/api/v1/data/exports', json={'password': PASSWORD}, headers=headers)
    assert exported.status_code == 201, exported.text
    job = exported.json()['data']
    path = '/api/v1/data/jobs/' + job['id'] + '/download'
    assert (await client.get(path)).status_code == 401
    assert (await client.get(path, headers=other)).status_code == 404
    response = await client.get(path, headers=headers)
    assert response.status_code == 200
    raw = response.text
    assert 'password_hash' not in raw and 'token_hash' not in raw and 'storage_key' not in raw
    assert 'export-other' not in raw
    assert response.json()['tables']['user_profile'][0]['username'] == 'export-owner'
    async with async_sessionmaker(test_engine)() as db:
        from uuid import UUID
        await db.execute(update(DataJob).where(DataJob.id == UUID(job['id'])).values(expires_at=utcnow() - timedelta(seconds=1)))
        await db.commit()
    assert (await client.get(path, headers=headers)).status_code == 410

async def test_delete_replay_old_snapshot_and_private_content(client, test_engine, monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path)
    headers, uid = await account(client, 'erase-owner')
    other, _ = await account(client, 'erase-other')
    document = await client.post('/api/v1/documents', headers=headers, data={'title': 'secret-title', 'source_ref': 'private-source'}, files={'file': ('private.txt', b'private-body', 'text/plain')})
    assert document.status_code == 201, document.text
    response = await client.post('/api/v1/data/delete', headers=headers, json={'password': PASSWORD, 'confirmation': 'DELETE MY DATA'})
    assert response.status_code == 202, response.text
    assert response.json()['data']['status'] == 'completed'
    assert (await client.get('/api/v1/auth/me', headers=headers)).status_code == 401
    assert (await client.get('/api/v1/auth/me', headers=other)).status_code == 200
    raw = (tmp_path / 'governance/deletions.jsonl').read_text()
    assert uid not in raw and 'private-body' not in raw and 'erase-owner' not in raw
    from uuid import UUID
    from app.models.document import KnowledgeChunk, SourceDocument
    async with async_sessionmaker(test_engine, expire_on_commit=False)() as db:
        user = await db.get(UserProfile, UUID(uid))
        assert user.status == 'deleted' and user.password_hash == '!'
        assert (await db.scalar(select(KnowledgeChunk.content))) == ''
        # Model restoring a pre-deletion profile/body. The independent journal
        # must erase it again even if no deletion_ledger row was restored.
        user.status = 'active'; user.display_name = 'revived-sensitive-name'
        await db.execute(update(KnowledgeChunk).values(content='revived-sensitive-body'))
        await db.commit()
        assert await DataGovernanceService(db).replay() == 1
        await db.refresh(user)
        assert user.status == 'deleted' and user.display_name == '已删除用户'
        assert (await db.scalar(select(KnowledgeChunk.content))) == ''

def test_journal_tamper_fails_closed(tmp_path):
    journal = DeletionJournal(tmp_path, 'a-persistent-independent-32byte-key-value')
    from uuid import uuid4
    journal.append(uuid4())
    assert len(journal.records()) == 1
    record = json.loads(journal.path.read_text())
    record['subject_hash'] = 'a' * 64
    journal.path.write_text(json.dumps(record) + '\n')
    import pytest
    with pytest.raises(RuntimeError, match='verification failed'):
        journal.records()

async def test_shared_source_delete_blocked_without_revoking(client, test_engine, monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path)
    headers, uid = await account(client, 'shared-owner')
    from uuid import UUID
    from app.models.document import SourceDocument
    async with async_sessionmaker(test_engine)() as db:
        db.add(SourceDocument(owner_id=UUID(uid), title='published-original', source_ref='original', visibility='public', status='published'))
        await db.commit()
    response = await client.post('/api/v1/data/delete', headers=headers, json={'password': PASSWORD, 'confirmation': 'DELETE MY DATA'})
    assert response.status_code == 409
    assert (await client.get('/api/v1/auth/me', headers=headers)).status_code == 200
    assert DeletionJournal().records() == []

async def test_disk_failure_keeps_access_revoked_then_replay(client, test_engine, monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path)
    headers, uid = await account(client, 'purge-retry')
    original = DataGovernanceService.purge
    async def unavailable(*args):
        raise OSError('test disk unavailable')
    monkeypatch.setattr(DataGovernanceService, 'purge', unavailable)
    response = await client.post('/api/v1/data/delete', headers=headers, json={'password': PASSWORD, 'confirmation': 'DELETE MY DATA'})
    assert response.status_code == 202, response.text
    assert response.json()['data']['access_revoked'] is True
    assert (await client.get('/api/v1/auth/me', headers=headers)).status_code == 401
    monkeypatch.setattr(DataGovernanceService, 'purge', original)
    async with async_sessionmaker(test_engine, expire_on_commit=False)() as db:
        assert await DataGovernanceService(db).replay() == 1

async def test_journal_missing_configuration_fails_before_export(client, monkeypatch, tmp_path):
    monkeypatch.setenv('GOVERNANCE_DIR', str(tmp_path / 'governance'))
    monkeypatch.delenv('DELETION_LEDGER_KEY', raising=False)
    from app.core.config import get_settings
    from pydantic import SecretStr
    monkeypatch.setattr(get_settings(), 'deletion_ledger_key', SecretStr(''))
    headers, _ = await account(client, 'no-key-owner')
    response = await client.post('/api/v1/data/exports', headers=headers, json={'password': PASSWORD})
    assert response.status_code == 503

async def test_document_labels_are_exported_and_erased(client, test_engine, monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path)
    headers, _ = await account(client, 'labels-owner')
    uploaded = await client.post('/api/v1/documents', headers=headers, data={'title':'label-demo','source_ref':'original'}, files={'file':('demo.txt',b'private-note','text/plain')})
    assert uploaded.status_code == 201, uploaded.text
    from app.models.document_labels import DocumentLabels
    from uuid import UUID
    doc_id = UUID(uploaded.json()['data']['id'])
    async with async_sessionmaker(test_engine)() as db:
        db.add(DocumentLabels(document_id=doc_id, labels={'document':['private-study-tag']}))
        await db.commit()
    job = (await client.post('/api/v1/data/exports', headers=headers, json={'password':PASSWORD})).json()['data']
    response = await client.get('/api/v1/data/jobs/' + job['id'] + '/download', headers=headers)
    assert response.json()['tables']['document_labels'][0]['labels'] == {'document':['private-study-tag']}
    assert (await client.post('/api/v1/data/delete', headers=headers, json={'password':PASSWORD,'confirmation':'DELETE MY DATA'})).status_code == 202
    async with async_sessionmaker(test_engine)() as db:
        assert await db.get(DocumentLabels, doc_id) is None
