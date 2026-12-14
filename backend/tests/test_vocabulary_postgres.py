"""Opt-in disposable PG, initialized with original SQL and migrations 002/003."""
import asyncio
import os

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.exc import IntegrityError

from app.demo_vocabulary import vocabulary_id
from app.models.document import SourceDocument
from app.models.vocabulary import UserVocabulary
from test_vocabulary import path, vocabulary


@pytest.fixture
async def test_engine(test_engine):
    url = os.environ.get('GRE_VOCABULARY_TEST_DATABASE_URL')
    if not url:
        yield test_engine
        return
    engine = create_async_engine(url, connect_args={'server_settings':{'search_path':'gre,public'}})
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.mark.skipif(not os.environ.get('GRE_VOCABULARY_TEST_DATABASE_URL'), reason='requires isolated PostgreSQL database')
async def test_concurrent_first_patch_preserves_both_fields(vocabulary):
    client, headers, factory = vocabulary
    a, b = await asyncio.gather(
        client.patch(path()+'/state', headers=headers, json={'bookmarked':True}),
        client.patch(path()+'/state', headers=headers, json={'mastery':'mastered'}))
    assert a.status_code == b.status_code == 200, [a.text, b.text]
    detail = (await client.get(path(), headers=headers)).json()['data']
    assert detail['bookmarked'] and detail['mastery'] == 'mastered'
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(UserVocabulary)) == 1
        saved = await db.scalar(select(UserVocabulary))
        user_id, entry_id = saved.user_id, saved.entry_id
    async with factory() as db:
        db.add(UserVocabulary(user_id=user_id, entry_id=entry_id, mastery='learning'))
        with pytest.raises(IntegrityError):
            await db.commit()
        await db.rollback()
        saved = await db.scalar(select(UserVocabulary))
        saved.mastery = 'invalid'
        with pytest.raises(IntegrityError):
            await db.commit()
        await db.rollback()
    # A source withdrawal in flight must block and then reject a stale PATCH.
    async with factory() as db:
        source = await db.scalar(select(SourceDocument).where(SourceDocument.id == vocabulary_id('source')).with_for_update())
        source.status = 'withdrawn'
        await db.flush()
        pending = asyncio.create_task(client.patch(path()+'/state', headers=headers, json={'bookmarked':False}))
        await asyncio.sleep(0.2)
        assert not pending.done()
        await db.commit()
    response = await asyncio.wait_for(pending, 5)
    assert response.status_code == 404, response.text
