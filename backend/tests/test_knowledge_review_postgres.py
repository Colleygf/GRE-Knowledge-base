import asyncio
import os
from datetime import timedelta
from uuid import UUID
import pytest
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import create_async_engine
from app.models.document import SourceDocument
from app.models.review import ReviewResult
from test_practice import practice
from test_knowledge_points import knowledge_case
from test_knowledge_review import knowledge_review_case, knowledge_task, path, complete
from test_vocabulary_review import generate

URL = os.environ.get('GRE_KNOWLEDGE_REVIEW_TEST_DATABASE_URL')

@pytest.fixture
async def test_engine(test_engine):
    if not URL:
        yield test_engine
        return
    assert '_test_' in URL or '_verify_' in URL
    engine = create_async_engine(URL, connect_args={'server_settings': {'search_path':'gre,public'}})
    try:
        yield engine
    finally:
        await engine.dispose()

@pytest.mark.skipif(not URL, reason='Dedicated PostgreSQL knowledge-review database required')
async def test_pg_knowledge_repeated_completion_and_withdraw_race(knowledge_review_case):
    case, clock, _ = knowledge_review_case
    client, headers, factory, document, *_ = case
    task = knowledge_task(await generate(client, headers))
    one, two = await asyncio.gather(complete(client, headers, task), complete(client, headers, task))
    assert one.status_code == two.status_code == 200, [one.text, two.text]
    assert one.json()['data'] == two.json()['data']
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(ReviewResult).where(ReviewResult.task_id == UUID(task['id']))) == 1
    clock[0] += timedelta(days=4)
    next_task = knowledge_task(await generate(client, headers))
    async with factory() as db:
        source = await db.scalar(select(SourceDocument).where(SourceDocument.id == UUID(document['id'])).with_for_update())
        source.status = 'withdrawn'
        await db.flush()
        pending = asyncio.create_task(client.get(path(next_task), headers=headers))
        await asyncio.sleep(0.15)
        assert not pending.done()
        await db.commit()
    response = await asyncio.wait_for(pending, 5)
    assert response.status_code == 409, response.text
    assert (await complete(client, headers, next_task)).status_code == 409
