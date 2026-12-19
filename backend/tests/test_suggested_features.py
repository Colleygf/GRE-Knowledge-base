import asyncio
import os
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.time import utcnow
from app.main import app
from app.models.error_analysis import ErrorTag
from app.models.review import ReviewPlan, ReviewReminder
from app.models.user import UserProfile
from app.services.practice_seed import seed_practice
from test_documents import upload
from test_practice import command, login, practice  # noqa: F401
from test_vocabulary import path, vocabulary  # noqa: F401


@pytest.fixture
async def test_engine(test_engine):
    url = os.environ.get('GRE_SUGGESTED_TEST_DATABASE_URL')
    if not url:
        yield test_engine
        return
    assert 'gre_test_' in url
    engine = create_async_engine(url, connect_args={'server_settings':{'search_path':'gre,public'}})
    try:
        yield engine
    finally:
        await engine.dispose()


async def test_confusable_pair_links_only_own_matching_wrong_attempts(vocabulary):
    client, owner, factory = vocabulary
    other = await login(client, 'vocab_other')
    async with factory() as db:
        await seed_practice(db)
    async def submit(reason, selected):
        res = await client.post('/api/v1/attempts', headers=owner, json=command(selected=selected, reasoning=reason))
        assert res.status_code == 200
        return res.json()['data']['id']
    wrong = await submit('我混淆了stationary和stationery。', [1])
    await submit('I mentioned stationarylike only.', [1])
    await submit('I knew stationery.', [0])
    for lemma in ('stationary.fixed','stationery.materials'):
        actual = (await client.get(path(lemma), headers=owner)).json()['data']
        assert [x['id'] for x in actual['related_attempts']] == [wrong]
        assert actual['related_attempts'][0]['matched_terms'] == ['stationary','stationery']
        assert (await client.get(path(lemma), headers=other)).json()['data']['related_attempts'] == []
    assert (await client.get('/api/v1/attempts/'+wrong, headers=other)).status_code == 404


async def test_due_reminder_once_per_day_without_allocating_and_on_resume(practice):
    client, owner, factory = practice
    async with factory() as db:
        if not await db.scalar(select(ErrorTag.id).where(ErrorTag.code=='E04')):
            db.add(ErrorTag(code='E04', name='contrast'))
            await db.commit()
    wrong = (await client.post('/api/v1/attempts', headers=owner, json=command(selected=[1]))).json()['data']
    confirmation = await client.post(f"/api/v1/attempts/{wrong['id']}/analyses/manual", headers=owner,
                                     json={'primary_tag_code':'E04','expected_current_id':None})
    assert confirmation.status_code == 201
    now = utcnow()
    app.dependency_overrides[utcnow] = lambda: now
    route = '/api/v1/review/reminders/claim'
    async def claim():
        response = await client.post(route, headers=owner)
        assert response.status_code == 200
        return response.json()['data']
    assert await claim() is None
    now += timedelta(days=2)
    await client.post('/api/v1/profile/pause', headers=owner, json={'paused':True})
    assert await claim() is None
    await client.post('/api/v1/profile/pause', headers=owner, json={'paused':False})
    results = await asyncio.gather(claim(), claim()) if os.environ.get('GRE_SUGGESTED_TEST_DATABASE_URL') else [
        await claim(), await claim()]
    reminder, = [result for result in results if result]
    assert reminder['due_count'] == 1
    async with factory() as db:
        assert await db.scalar(select(ReviewPlan.id)) is None
    await client.post('/api/v1/review/plans/generate', headers=owner)
    await client.post('/api/v1/profile/pause', headers=owner, json={'paused':True})
    await client.post('/api/v1/profile/pause', headers=owner, json={'paused':False})
    assert await claim() is None
    now += timedelta(days=1)
    assert (await claim())['date'] != reminder['date']
    async with factory() as db:
        assert len((await db.scalars(select(ReviewReminder))).all()) == 2


async def test_feedback_explicit_consent_ownership_and_admin_scope(client, test_engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker
    owner = await login(client, 'feedback_owner')
    other = await login(client, 'feedback_other')
    admin = await login(client, 'feedback_admin')
    async with async_sessionmaker(test_engine)() as db:
        user = await db.scalar(select(UserProfile).where(UserProfile.username == 'feedback_admin'))
        user.role = 'admin'
        await db.commit()
    doc = (await upload(client, owner, '先🧪share this only. Keep this private.\nAlso private.')).json()['data']
    chunk = doc['chunks'][0]
    selection = {'chunk_id':chunk['id'],'start':2,'end':17}
    path = '/api/v1/feedback'
    base = {'content':'My feedback'}
    plain = await client.post(path, headers=owner, json=base)
    assert plain.status_code == 201 and plain.json()['data']['shared_excerpt'] is None
    assert (await client.post(path, headers=owner, json={**base,'excerpt':selection})).status_code == 422
    assert (await client.post(path, headers=owner, json={**base,'consent':True})).status_code == 422
    assert (await client.post(path, headers=other, json={**base,'excerpt':selection,'consent':True})).status_code == 404
    assert (await client.post(path, headers=owner,
            json={**base,'excerpt':{**selection,'end':500},'consent':True})).status_code == 422
    shared = await client.post(path, headers=owner, json={**base,'excerpt':selection,'consent':True})
    assert shared.status_code == 201, shared.text
    assert shared.json()['data']['shared_excerpt'] == 'share this only'
    assert shared.json()['data']['consented_at']
    assert (await client.get(path, headers=other)).json()['data'] == []
    assert (await client.get('/api/v1/admin/feedback', headers=other)).status_code == 403
    inbox = await client.get('/api/v1/admin/feedback', headers=admin)
    assert inbox.status_code == 200 and len(inbox.json()['data']) == 2
    assert 'Keep this private' not in inbox.text and chunk['id'] not in inbox.text
    assert (await client.get('/api/v1/documents/'+doc['id'], headers=admin)).status_code == 404
