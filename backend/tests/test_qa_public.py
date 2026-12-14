from uuid import UUID, uuid4

import pytest
from sqlalchemy import update

from app.models.document import DocumentVersion, KnowledgeChunk, SourceDocument
from test_documents import account, upload
from test_qa import qa_case


async def make_public(factory, doc, status='published'):
    async with factory() as db:
        await db.execute(update(SourceDocument).where(SourceDocument.id == UUID(doc['id'])).values(
            owner_id=None, visibility='public', status=status, license_note='项目组原创测试资料公开教学许可'))
        await db.commit()


async def test_public_owner_null_catalog_answer_private_permission_and_citation_download(qa_case):
    client, headers, factory, doc, provider, payload = qa_case
    await make_public(factory, doc)
    other = await account(client, 'qa_public_other')
    catalog = await client.get('/api/v1/qa/sources', headers=other)
    assert catalog.status_code == 200, catalog.text
    assert catalog.json()['data'][0]['id'] == doc['id']
    assert catalog.json()['data'][0]['visibility'] == 'public'
    response = await client.post('/api/v1/qa', headers=other, json=payload)
    assert response.status_code == 200, response.text
    result = response.json()['data']
    assert result['status'] == 'completed' and result['content_available']
    assert result['citations'][0]['document_id'] == doc['id'] and len(provider.calls) == 1
    path = f"/api/v1/qa/{result['id']}/citations/1/download"
    downloaded = await client.get(path, headers=other)
    assert downloaded.status_code == 200, downloaded.text
    assert result['citations'][0]['quote'] in downloaded.text
    assert downloaded.headers['cache-control'] == 'no-store'
    assert (await client.get(path, headers=headers)).status_code == 404
    assert (await client.get(path)).status_code == 401
    assert (await client.get(path.replace('/1/', '/99/'), headers=other)).status_code == 404
    assert (await client.get(f"/api/v1/documents/{doc['id']}/download", headers=other)).status_code == 404
    assert (await client.get('/api/v1/qa/sources')).status_code == 401


@pytest.mark.parametrize('status', ['draft', 'withdrawn', 'deleted'])
async def test_unpublished_public_sources_never_enter_scope_or_model(qa_case, status):
    client, headers, factory, doc, provider, payload = qa_case
    await make_public(factory, doc, status)
    assert (await client.get('/api/v1/qa/sources', headers=headers)).json()['data'] == []
    assert (await client.post('/api/v1/qa', headers=headers, json=payload)).status_code == 404
    assert provider.calls == []


async def test_mixed_public_private_latest_ready_and_frozen_download(qa_case):
    client, headers, factory, doc, provider, payload = qa_case
    await make_public(factory, doc)
    private = (await upload(client, headers, 'Although private sources can be combined with public sources.')).json()['data']
    mixed = await client.post('/api/v1/qa', headers=headers, json={**payload, 'document_ids': [doc['id'], private['id']]})
    assert mixed.status_code == 200, mixed.text
    result = mixed.json()['data']
    assert result['status'] == 'completed' and len(result['scopes']) == 2
    # Create a newer ready public version: old citations retain their original version/file.
    async with factory() as db:
        original = await db.get(DocumentVersion, UUID(doc['versions'][0]['id']))
        version = DocumentVersion(document_id=original.document_id, version=2, file_hash='new-hash',
            storage_key=original.storage_key, format='txt', parse_status='ready')
        db.add(version); await db.flush()
        db.add(KnowledgeChunk(document_version_id=version.id, content='Although a newer public paragraph is available.',
            locator={'paragraph': 1}, index_status='ready'))
        await db.commit(); new_version_id = version.id
    catalog = (await client.get('/api/v1/qa/sources', headers=headers)).json()['data']
    assert next(item for item in catalog if item['id'] == doc['id'])['version'] == 2
    historical = (await client.get('/api/v1/qa/'+result['id'], headers=headers)).json()['data']
    assert historical['content_available'] and historical['scopes'] == result['scopes']
    fresh = (await client.post('/api/v1/qa', headers=headers, json={**payload, 'request_key': str(uuid4())})).json()['data']
    assert fresh['scopes'][0]['document_version_id'] == str(new_version_id)
    assert fresh['citations'][0]['version'] == 2


async def test_public_withdrawal_redacts_all_reads_and_download(qa_case):
    client, headers, factory, doc, provider, payload = qa_case
    await make_public(factory, doc)
    result = (await client.post('/api/v1/qa', headers=headers, json=payload)).json()['data']
    async with factory() as db:
        await db.execute(update(SourceDocument).where(SourceDocument.id == UUID(doc['id'])).values(status='withdrawn'))
        await db.commit()
    for response in [await client.get('/api/v1/qa/'+result['id'], headers=headers),
                     await client.get('/api/v1/qa', headers=headers),
                     await client.post('/api/v1/qa', headers=headers, json=payload)]:
        data = response.json()['data']
        if isinstance(data, list): data = data[0]
        assert not data['content_available'] and data['answer'] is None and data['citations'] == data['scopes'] == []
    assert len(provider.calls) == 1
    assert (await client.get(f"/api/v1/qa/{result['id']}/citations/1/download", headers=headers)).status_code == 404


async def test_public_withdrawal_during_generation_discards_model_output(qa_case):
    client, headers, factory, doc, provider, payload = qa_case
    await make_public(factory, doc)
    async def withdraw():
        async with factory() as db:
            await db.execute(update(SourceDocument).where(SourceDocument.id == UUID(doc['id'])).values(status='withdrawn'))
            await db.commit()
    provider.callback = withdraw
    response = await client.post('/api/v1/qa', headers=headers, json=payload)
    assert response.status_code == 200, response.text
    result = response.json()['data']
    assert result['status'] == 'insufficient' and not result['content_available']
    assert result['answer'] is None and result['citations'] == []
