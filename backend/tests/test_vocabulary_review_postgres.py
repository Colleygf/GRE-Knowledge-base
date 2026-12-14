"""Requires an empty disposable PG initialized with 01_schema.sql, 002 and 003."""
import asyncio
import os
from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from app.demo_questions import demo_id
from app.demo_vocabulary import vocabulary_id
from app.models.document import SourceDocument
from app.models.review import ReviewResult, ReviewTask
from app.models.vocabulary import UserVocabulary
from app.services.practice_seed import seed_practice
from test_vocabulary import state, vocabulary
from test_vocabulary_review import complete, generate, vocabulary_review_case


@pytest.fixture
async def test_engine(test_engine):
    url = os.environ.get('GRE_VOCABULARY_REVIEW_TEST_DATABASE_URL')
    if not url:
        yield test_engine
        return
    engine = create_async_engine(url, connect_args={'server_settings':{'search_path':'gre,public'}})
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.mark.skipif(not os.environ.get('GRE_VOCABULARY_REVIEW_TEST_DATABASE_URL'), reason='requires isolated PostgreSQL database')
async def test_vocabulary_review_pg_concurrency_constraints_and_withdrawal(vocabulary_review_case):
    client, headers, factory, clock = vocabulary_review_case
    for key in ['heavy.weight', 'brief.concise']:
        await state(client, headers, key, bookmarked=True)
    async with factory() as db:
        await seed_practice(db)
        for saved in (await db.scalars(select(UserVocabulary))).all():
            saved.updated_at = clock[0] - timedelta(days=2)
        await db.commit()
    await client.patch('/api/v1/profile', headers=headers, json={'daily_limit':3})
    a, b = await asyncio.gather(generate(client, headers), generate(client, headers))
    assert a == b and a['assigned_count'] == 3
    tasks = a['tasks']
    first, duplicate = await asyncio.gather(complete(client, headers, tasks[0]), complete(client, headers, tasks[0]))
    assert first.status_code == duplicate.status_code == 200, [first.text, duplicate.text]
    assert first.json()['data'] == duplicate.json()['data']
    assert (await complete(client, headers, tasks[0], 'forgot')).status_code == 409
    assert (await complete(client, headers, tasks[1], 'vague')).status_code == 200
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(ReviewTask)) == 3
        assert await db.scalar(select(func.count()).select_from(ReviewResult)) == 2
        results = (await db.scalars(select(ReviewResult))).all()
        assert all(result.attempt_id is None and result.self_rating is not None for result in results)
        original = await db.scalar(select(ReviewTask))
        with pytest.raises(IntegrityError):
            async with db.begin_nested():
                # Existing SQL enforces exactly one target, not just the application.
                db.add(ReviewTask(user_id=original.user_id, plan_id=original.plan_id,
                    entry_id=original.entry_id, question_version_id=demo_id('TC01:1'),
                    due_date=clock[0].date(), reason='invalid dual target', dedup_key='invalid-dual-target'))
                await db.flush()
    async with factory() as db:
        source = await db.scalar(select(SourceDocument).where(
            SourceDocument.id == vocabulary_id('source')).with_for_update())
        source.status = 'withdrawn'
        await db.flush()
        pending = asyncio.create_task(complete(client, headers, tasks[2]))
        await asyncio.sleep(0.2)
        assert not pending.done()
        await db.commit()
    response = await asyncio.wait_for(pending, 5)
    assert response.status_code == 409, response.text
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(ReviewResult)) == 2
