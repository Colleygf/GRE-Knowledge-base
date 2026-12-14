"""Run only against a fresh isolated database initialized with all current migrations."""
import asyncio
import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.models.document import SourceDocument
from test_documents import upload
from test_qa import qa_case
from test_qa_public import make_public


@pytest.fixture
async def test_engine(test_engine):
    url = os.environ.get('GRE_QA_PUBLIC_TEST_DATABASE_URL')
    if not url:
        yield test_engine
        return
    engine = create_async_engine(url, connect_args={'server_settings': {'search_path': 'gre,public'}})
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.mark.skipif(not os.environ.get('GRE_QA_PUBLIC_TEST_DATABASE_URL'), reason='requires isolated PostgreSQL database')
async def test_pg_public_qa_revoke_during_model_and_download_lock(qa_case):
    client, headers, factory, doc, provider, payload = qa_case
    await make_public(factory, doc)
    entered, release = asyncio.Event(), asyncio.Event()
    async def pause():
        entered.set()
        await release.wait()
    provider.callback = pause
    pending = asyncio.create_task(client.post('/api/v1/qa', headers=headers, json=payload))
    try:
        await asyncio.wait_for(entered.wait(), 5)
        async with factory() as db:
            source = await db.get(SourceDocument, UUID(doc['id']))
            source.status = 'withdrawn'
            await db.commit()
    finally:
        release.set()
    response = await asyncio.wait_for(pending, 5)
    assert response.status_code == 200, response.text
    result = response.json()['data']
    assert result['status'] == 'insufficient' and not result['content_available'] and not result['citations']
    provider.callback = None
    later = (await upload(client, headers, 'Although a public source can be downloaded with a valid citation.')).json()['data']
    await make_public(factory, later)
    answered = await client.post('/api/v1/qa', headers=headers, json={**payload,
        'document_ids': [later['id']], 'request_key': str(uuid4())})
    assert answered.status_code == 200, answered.text
    answer = answered.json()['data']
    assert answer['status'] == 'completed'
    async with factory() as blocker:
        source = await blocker.scalar(select(SourceDocument).where(
            SourceDocument.id == UUID(later['id'])).with_for_update())
        download = asyncio.create_task(client.get(f"/api/v1/qa/{answer['id']}/citations/1/download", headers=headers))
        try:
            await asyncio.sleep(.15)
            assert not download.done(), 'download must wait for the source writer lock'
            source.status = 'withdrawn'
            await blocker.commit()
        finally:
            await blocker.rollback()
    response = await asyncio.wait_for(download, 5)
    assert response.status_code == 404 and 'public source' not in response.text
