from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
import pytest
from sqlalchemy import select, update, func
from app.main import app
from app.core.time import utcnow
from app.models.error_analysis import ErrorAnalysis
from app.models.knowledge import KnowledgePoint
from app.models.review import ReviewTask, ReviewResult
from app.models.user import UserProfile
from app.models.management import RuntimePolicy
from test_practice import practice, login
from test_knowledge_points import knowledge_case, confirm
from test_vocabulary_review import generate

@pytest.fixture
async def knowledge_review_case(knowledge_case):
    case = knowledge_case
    client, headers, factory, *_ = case
    confirmed = await confirm(case)
    assert confirmed.status_code == 201, confirmed.text
    clock = [datetime(2026, 12, 14, 1, tzinfo=UTC)]
    app.dependency_overrides[utcnow] = lambda: clock[0]
    async with factory() as db:
        await db.execute(update(ErrorAnalysis).values(confirmed_at=clock[0] - timedelta(days=2)))
        await db.commit()
    return case, clock, confirmed.json()['data']

def knowledge_task(plan):
    return next(task for task in plan['tasks'] if task['kind'] == 'knowledge')

def path(task):
    return '/api/v1/review/tasks/' + task['id'] + '/knowledge'

async def complete(client, headers, task, rating='remember'):
    return await client.post(path(task) + '/complete', headers=headers, json={'self_rating': rating})

async def test_knowledge_mixed_daily_quota_hidden_reveal_and_idempotency(knowledge_review_case):
    case, clock, _ = knowledge_review_case
    client, headers, factory, _, _, point, _ = case
    other = await login(client, 'knw-review-other')
    plan = await generate(client, headers)
    assert plan == await generate(client, headers)
    assert plan['assigned_count'] == 2
    assert {t['kind'] for t in plan['tasks']} == {'knowledge', 'question'}
    task = knowledge_task(plan)
    assert task['knowledge_point_id'] == point['id'] and task['question'] is None
    assert not {'description', 'quote', 'locator'} & task['knowledge'].keys()
    assert (await client.get(path(task), headers=other)).status_code == 404
    assert (await complete(client, other, task)).status_code == 404
    reveal = await client.get(path(task), headers=headers)
    assert reveal.status_code == 200, reveal.text
    assert reveal.json()['data']['description'] == point['description']
    first = await complete(client, headers, task)
    assert first.status_code == 200, first.text
    assert first.json()['data']['next_due'] == '2026-12-17'
    assert (await complete(client, headers, task)).json()['data'] == first.json()['data']
    assert (await complete(client, headers, task, 'forgot')).status_code == 409
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(ReviewResult)) == 1

@pytest.mark.parametrize('change', ['retire', 'delete', 'unlink'])
async def test_knowledge_revocation_rejects_pending_reveal_and_completion(knowledge_review_case, change):
    case, _, confirmed = knowledge_review_case
    client, headers, _, document, _, point, _ = case
    task = knowledge_task(await generate(client, headers))
    if change == 'retire':
        assert (await client.post('/api/v1/knowledge-points/' + point['id'] + '/retire', headers=headers)).status_code == 204
    elif change == 'delete':
        assert (await client.delete('/api/v1/documents/' + document['id'], headers=headers)).status_code == 204
    else:
        assert (await confirm(case, confirmed['id'], links=[])).status_code == 201
    assert (await client.get(path(task), headers=headers)).status_code == 409
    assert (await complete(client, headers, task)).status_code == 409

async def test_old_version_fixed_and_parameter_snapshot_preserved(knowledge_review_case):
    case, _, _ = knowledge_review_case
    client, headers, factory, doc, _, point, _ = case
    task = knowledge_task(await generate(client, headers))
    async with factory() as db:
        stored = await db.get(ReviewTask, UUID(task['id']))
        assert stored.intervals_snapshot == [1, 3, 7, 14, 30]
        user_id = (await db.scalar(select(UserProfile).where(UserProfile.username == 'student'))).id
        db.add(RuntimePolicy(key='review_intervals', version=1, value=[2, 5, 9, 16, 32], actor_id=user_id))
        await db.commit()
    response = await client.patch('/api/v1/documents/' + doc['id'], headers=headers,
        json={'title':'新版', 'source_ref':'原创新版', 'content':'新版不含旧知识解释。'})
    assert response.status_code == 200
    revealed = await client.get(path(task), headers=headers)
    assert revealed.status_code == 200, revealed.text
    assert revealed.json()['data']['version'] == 1
    assert revealed.json()['data']['description'] == point['description']
    result = await complete(client, headers, task)
    assert result.status_code == 200, result.text
    assert result.json()['data']['next_due'] == '2026-12-17'

async def test_knowledge_shares_small_daily_limit_and_carries_over(knowledge_review_case):
    case, clock, _ = knowledge_review_case
    client, headers, factory, *_ = case
    async with factory() as db:
        await db.execute(update(UserProfile).where(UserProfile.username == 'student').values(daily_limit=1))
        await db.commit()
    first = await generate(client, headers)
    assert first['assigned_count'] == 1
    task = first['tasks'][0]
    assert task['kind'] == 'knowledge'  # stable kind tie-break at same due date
    clock[0] += timedelta(days=1)
    assert (await client.get(path(task), headers=headers)).status_code == 422
    next_day = await generate(client, headers)
    assert next_day['assigned_count'] == 1 and next_day['tasks'][0]['id'] == task['id']
    result = await complete(client, headers, task, 'vague')
    assert result.status_code == 200 and result.json()['data']['next_due'] == '2026-12-16'

async def test_all_three_learning_queues_share_one_plan(knowledge_review_case):
    case, clock, _ = knowledge_review_case
    client, headers, factory, *_ = case
    from app.services.vocabulary_seed import seed_vocabulary
    from app.models.vocabulary import UserVocabulary
    from test_vocabulary import state
    async with factory() as db:
        await seed_vocabulary(db)
    assert (await state(client, headers, bookmarked=True)).status_code == 200
    async with factory() as db:
        await db.execute(update(UserVocabulary).values(created_at=clock[0]-timedelta(days=2), updated_at=clock[0]-timedelta(days=2)))
        await db.execute(update(UserProfile).where(UserProfile.username == 'student').values(daily_limit=3))
        await db.commit()
    plan = await generate(client, headers)
    assert plan['assigned_count'] == 3
    assert {task['kind'] for task in plan['tasks']} == {'question', 'vocabulary', 'knowledge'}
