from uuid import uuid4

from sqlalchemy import func, select

from app.models.management import RuntimePolicy, RuntimeQuotaReservation
from app.models.user import UserProfile
from test_ai_analysis import ai_case
from test_error_analysis import analysis_case
from test_practice import practice
from test_qa import qa_case


async def policy(factory, key, value):
    async with factory() as db:
        owner = await db.scalar(select(UserProfile))
        db.add(RuntimePolicy(key=key, version=1, value=value, actor_id=owner.id))
        await db.commit()


async def test_ai_disabled_preserves_manual_confirmation(ai_case):
    client, headers, factory, path, provider = ai_case
    await policy(factory, 'ai_enabled', False)
    response = await client.post(path+'/ai', headers=headers, json={'expected_current_id':None})
    assert response.status_code == 503 and not provider.calls
    response = await client.post(path+'/manual', headers=headers, json={
        'primary_tag_code':'E04', 'secondary_tag_codes':[], 'expected_current_id':None})
    assert response.status_code == 201, response.text


async def test_ai_budget_is_applied_before_provider_and_cached_reply_is_free(ai_case):
    client, headers, factory, path, provider = ai_case
    await policy(factory, 'ai_daily_limit', 1)
    first = await client.post(path+'/ai', headers=headers, json={'expected_current_id':None})
    assert first.status_code == 200, first.text
    repeated = await client.post(path+'/ai', headers=headers, json={'expected_current_id':None})
    assert repeated.status_code == 200 and repeated.json()['data'] == first.json()['data']
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(RuntimeQuotaReservation)) == 1
    assert len(provider.calls) == 1


async def test_qa_disabled_and_quota_block_provider_but_not_history(qa_case):
    client, headers, factory, _, provider, payload = qa_case
    await policy(factory, 'qa_daily_limit', 1)
    first = await client.post('/api/v1/qa', headers=headers, json=payload)
    assert first.status_code == 200, first.text
    assert (await client.post('/api/v1/qa',headers=headers,json=payload)).json()['data'] == first.json()['data']
    payload['request_key'] = str(uuid4())
    assert (await client.post('/api/v1/qa',headers=headers,json=payload)).status_code == 429
    await policy(factory, 'qa_enabled', False)
    assert (await client.post('/api/v1/qa',headers=headers,json=payload)).status_code == 503
    assert (await client.get('/api/v1/qa',headers=headers)).status_code == 200
    assert len(provider.calls) == 1
