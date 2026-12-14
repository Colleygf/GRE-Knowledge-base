"""Fresh disposable PG, initialized with original SQL and migrations 002/003."""
import asyncio
import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from app.models.document import SourceDocument
from app.models.error_analysis import ErrorAnalysis
from app.models.knowledge import ErrorKnowledge, KnowledgePoint
from app.models.user import UserProfile
from test_practice import login, practice
from test_knowledge_points import confirm, knowledge_case


@pytest.fixture
async def test_engine(test_engine):
    url = os.environ.get('GRE_KNOWLEDGE_TEST_DATABASE_URL')
    if not url:
        yield test_engine
        return
    engine = create_async_engine(url, connect_args={'server_settings':{'search_path':'gre,public'}})
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.mark.skipif(not os.environ.get('GRE_KNOWLEDGE_TEST_DATABASE_URL'), reason='requires isolated PostgreSQL database')
async def test_pg_knowledge_idempotency_atomic_revision_and_revocation(knowledge_case):
    client, headers, factory, doc, payload, point, _ = knowledge_case
    new = {**payload,'request_key':str(uuid4()),'name':'并发创建样例'}
    a, b = await asyncio.gather(client.post('/api/v1/knowledge-points',headers=headers,json=new),
                                client.post('/api/v1/knowledge-points',headers=headers,json=new))
    assert a.status_code == b.status_code == 201 and a.json()['data'] == b.json()['data']
    created = a.json()['data']
    a, b = await asyncio.gather(confirm(knowledge_case), confirm(knowledge_case))
    assert sorted([a.status_code,b.status_code]) == [201,409], [a.text,b.text]
    current = (a if a.status_code == 201 else b).json()['data']
    await login(client, 'knw_pg_other')
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(KnowledgePoint)) == 2
        assert await db.scalar(select(func.count()).select_from(ErrorAnalysis)) == 1
        assert await db.scalar(select(func.count()).select_from(ErrorKnowledge)) == 1
        other = await db.scalar(select(UserProfile).where(UserProfile.username == 'knw_pg_other'))
        with pytest.raises(IntegrityError):
            async with db.begin_nested():
                db.add(ErrorKnowledge(user_id=other.id,analysis_id=UUID(current['id']),
                    knowledge_point_id=UUID(created['id']),reason='Invalid cross-user reference'))
                await db.flush()
    # Read-visible at request start is not enough: re-check after waiting for the source lock.
    async with factory() as db:
        source = await db.scalar(select(SourceDocument).where(SourceDocument.id == UUID(doc['id'])).with_for_update())
        source.status = 'withdrawn'
        await db.flush()
        pending = asyncio.create_task(confirm(knowledge_case,current['id']))
        await asyncio.sleep(0.2)
        assert not pending.done()
        await db.commit()
    response = await asyncio.wait_for(pending,5)
    assert response.status_code == 422, response.text
    async with factory() as db:
        source = await db.get(SourceDocument, UUID(doc['id']))
        source.status = 'draft'
        await db.commit()
        point_row = await db.scalar(select(KnowledgePoint).where(KnowledgePoint.id == UUID(point['id'])).with_for_update())
        point_row.active = False
        await db.flush()
        pending = asyncio.create_task(confirm(knowledge_case,current['id']))
        await asyncio.sleep(0.2)
        assert not pending.done()
        await db.commit()
    response = await asyncio.wait_for(pending,5)
    assert response.status_code == 422, response.text
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(ErrorAnalysis)) == 1
        analysis = await db.scalar(select(ErrorAnalysis))
        assert analysis.is_current and str(analysis.id) == current['id']
        assert await db.scalar(select(func.count()).select_from(ErrorKnowledge)) == 1
