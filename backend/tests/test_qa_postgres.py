"""Requires a fresh disposable PostgreSQL database initialized with 01, 002 and 003."""
import asyncio
import os
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from test_qa import qa_case
from test_documents import upload


@pytest.fixture
async def test_engine(test_engine):
    url = os.environ.get('GRE_QA_TEST_DATABASE_URL')
    if not url:
        yield test_engine
        return
    engine = create_async_engine(url, connect_args={'server_settings':{'search_path':'gre,public'}})
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.mark.skipif(not os.environ.get('GRE_QA_TEST_DATABASE_URL'), reason='requires isolated PostgreSQL database')
async def test_pg_qa_idempotency_and_revocation_during_generation(qa_case):
    client, headers, _, doc, provider, payload = qa_case
    async def ask(command):
        return await client.post('/api/v1/qa', headers=headers, json=command)
    a, b = await asyncio.gather(ask(payload), ask(payload))
    assert a.status_code == b.status_code == 200, [a.text,b.text]
    assert a.json()['data'] == b.json()['data'] and len(provider.calls) == 1
    assert a.json()['data']['citations'][0]['locator']['quote_start'] == 0

    later = (await upload(client, headers, 'However introduces another contrasting idea.')).json()['data']
    entered, release = asyncio.Event(), asyncio.Event()
    async def pause():
        entered.set()
        await release.wait()
    provider.callback = pause
    command = {'question':'What does However introduce?', 'document_ids':[later['id']], 'request_key':str(uuid4())}
    pending = asyncio.create_task(ask(command))
    try:
        await asyncio.wait_for(entered.wait(),5)
        deleted = await asyncio.wait_for(client.delete(f"/api/v1/documents/{later['id']}",headers=headers),5)
        assert deleted.status_code == 204
    finally:
        release.set()
    response = await asyncio.wait_for(pending,5)
    assert response.status_code == 200, response.text
    result = response.json()['data']
    assert not result['content_available'] and result['answer'] is None and result['citations'] == []
    assert result['status'] == 'insufficient'
    reread = (await client.get('/api/v1/qa/'+result['id'],headers=headers)).json()['data']
    assert reread['answer'] is None
    original = (await client.get('/api/v1/qa/'+a.json()['data']['id'],headers=headers)).json()['data']
    assert original['content_available'] and original['status'] == 'completed'
