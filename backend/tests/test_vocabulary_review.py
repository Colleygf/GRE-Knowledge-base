from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.core.time import utcnow
from app.demo_vocabulary import vocabulary_id
from app.main import app
from app.models.document import DocumentVersion, SourceDocument
from app.models.error_analysis import ErrorAnalysis, ErrorTag
from app.models.practice import AttemptRecord
from app.models.review import ReviewResult, ReviewTask
from app.models.vocabulary import UserVocabulary, VocabularyEntry
from app.services.practice_seed import seed_practice
from test_practice import command, login
from test_vocabulary import path, state, vocabulary


@pytest.fixture
async def vocabulary_review_case(vocabulary):
    client, headers, factory = vocabulary
    clock = [datetime(2026, 12, 14, 1, tzinfo=UTC)]
    app.dependency_overrides[utcnow] = lambda: clock[0]
    await state(client, headers, bookmarked=True)
    async with factory() as db:
        saved = await db.scalar(select(UserVocabulary))
        saved.created_at = saved.updated_at = clock[0] - timedelta(days=2)
        await db.commit()
    return client, headers, factory, clock


async def generate(client, headers):
    response = await client.post('/api/v1/review/plans/generate', headers=headers)
    assert response.status_code == 200, response.text
    return response.json()['data']


def task_path(task):
    return f"/api/v1/review/tasks/{task['id']}/vocabulary"


async def complete(client, headers, task, rating='remember'):
    return await client.post(task_path(task)+'/complete', headers=headers, json={'self_rating':rating})


async def test_recall_carryover_pause_idempotency_and_streak(vocabulary_review_case):
    client, headers, factory, clock = vocabulary_review_case
    other = await login(client, 'voc_review_other')
    first = await generate(client, headers)
    assert first == await generate(client, headers)
    assert first['assigned_count'] == 1
    task = first['tasks'][0]
    assert task['kind'] == 'vocabulary' and task['question'] is None
    assert not {'definition', 'explanation', 'example', 'senses', 'relations'} & task['vocabulary'].keys()
    assert (await client.get(task_path(task), headers=other)).status_code == 404
    assert (await complete(client, other, task)).status_code == 404
    assert (await client.post(f"/api/v1/review/tasks/{task['id']}/complete", headers=headers,
                              json={'attempt_id':str(uuid4())})).status_code == 404
    clock[0] += timedelta(days=1)
    assert (await client.get(task_path(task), headers=headers)).status_code == 422
    assert (await generate(client, headers))['tasks'][0]['id'] == task['id']
    await client.post('/api/v1/profile/pause', headers=headers, json={'paused':True})
    revealed = await client.get(task_path(task), headers=headers)
    assert revealed.status_code == 200 and revealed.json()['data']['definition'] == '重量轻的'
    result = await complete(client, headers, task)
    assert result.status_code == 200, result.text
    data = result.json()['data']
    assert data['success'] and data['self_rating'] == 'remember' and data['attempt_id'] is None
    assert data['next_due'] == '2026-12-18'
    assert (await complete(client, headers, task)).json()['data'] == data
    assert (await complete(client, headers, task, 'forgot')).status_code == 409
    assert (await client.get('/api/v1/review/today', headers=headers)).json()['data']['completed_count'] == 1
    async with factory() as db:
        saved = await db.scalar(select(UserVocabulary))
        assert saved.mastery == 'learning' and saved.bookmarked
        assert await db.scalar(select(func.count()).select_from(ReviewResult)) == 1
    clock[0] = datetime(2026, 12, 18, 1, tzinfo=UTC)
    assert (await generate(client, headers))['assigned_count'] == 0  # paused: no new plan
    await client.post('/api/v1/profile/pause', headers=headers, json={'paused':False})
    next_task = (await generate(client, headers))['tasks'][0]
    assert next_task['id'] != task['id']
    next_result = await complete(client, headers, next_task)
    assert next_result.json()['data']['next_due'] == '2026-12-25'
    report = (await client.get('/api/v1/stats/overview', headers=headers)).json()['data']
    assert report['first_attempt_count'] == 0 and report['first_accuracy'] is None
    assert report['review_assigned_count'] == 3 and report['review_completed_count'] == 2


@pytest.mark.parametrize('rating', ['vague', 'forgot'])
async def test_uncertain_and_forgot_reset_interval(vocabulary_review_case, rating):
    client, headers, _, clock = vocabulary_review_case
    task = (await generate(client, headers))['tasks'][0]
    result = (await complete(client, headers, task, rating)).json()['data']
    assert not result['success'] and result['next_due'] == '2026-12-15'
    clock[0] += timedelta(days=1)
    task = (await generate(client, headers))['tasks'][0]
    result = (await complete(client, headers, task)).json()['data']
    assert result['next_due'] == '2026-12-18'  # reset streak -> first success +3 days


async def test_shanghai_boundary_new_bookmark_and_noop_does_not_delay(vocabulary_review_case):
    client, headers, factory, clock = vocabulary_review_case
    clock[0] = datetime(2026, 12, 14, 15, 59, tzinfo=UTC)
    async with factory() as db:
        saved = await db.scalar(select(UserVocabulary))
        saved.updated_at = clock[0]
        await db.commit()
    await state(client, headers, bookmarked=True)
    async with factory() as db:
        saved = await db.scalar(select(UserVocabulary))
        assert saved.updated_at.replace(tzinfo=UTC) == clock[0]
    assert (await generate(client, headers))['assigned_count'] == 0
    clock[0] += timedelta(minutes=1)
    plan = await generate(client, headers)
    assert plan['date'] == '2026-12-15' and plan['assigned_count'] == 1


@pytest.mark.parametrize('change', ['unbookmark', 'mastered', 'withdrawn', 'private', 'unready'])
async def test_revocation_and_progress_changes_block_old_task(vocabulary_review_case, change):
    client, headers, factory, clock = vocabulary_review_case
    task = (await generate(client, headers))['tasks'][0]
    if change in ('unbookmark', 'mastered'):
        await state(client, headers, **({'bookmarked':False} if change == 'unbookmark' else {'mastery':'mastered'}))
    else:
        async with factory() as db:
            if change == 'unready':
                source = await db.get(DocumentVersion, vocabulary_id('source:1'))
                source.parse_status = 'failed'
            else:
                source = await db.get(SourceDocument, vocabulary_id('source'))
                if change == 'private':
                    source.visibility = 'private'
                else:
                    source.status = 'withdrawn'
            await db.commit()
    assert (await client.get(task_path(task), headers=headers)).status_code == 409
    assert (await complete(client, headers, task)).status_code == 409
    today = (await client.get('/api/v1/review/today', headers=headers)).json()['data']
    entry = today['tasks'][0]['vocabulary']
    assert entry is None if change in ('withdrawn','private','unready') else not entry['available']
    clock[0] += timedelta(days=1)
    assert (await generate(client, headers))['assigned_count'] == 0
    if change == 'unbookmark':
        await state(client, headers, bookmarked=True)
        assert (await generate(client, headers))['assigned_count'] == 0  # today's snapshot stays fixed
        clock[0] += timedelta(days=1)
        assert (await generate(client, headers))['tasks'][0]['id'] == task['id']


async def test_mixed_quota_frozen_plan_and_fixed_version(vocabulary_review_case):
    client, headers, factory, clock = vocabulary_review_case
    await state(client, headers, 'heavy.weight', bookmarked=True)
    async with factory() as db:
        await seed_practice(db)
        for saved in (await db.scalars(select(UserVocabulary))).all():
            saved.updated_at = clock[0] - timedelta(days=2)
        db.add(ErrorTag(code='VOC_TEST', name='原创测试错因'))
        await db.commit()
    attempt = (await client.post('/api/v1/attempts', headers=headers, json=command(selected=[1]))).json()['data']
    confirmed = await client.post(f"/api/v1/attempts/{attempt['id']}/analyses/manual", headers=headers,
        json={'primary_tag_code':'VOC_TEST', 'expected_current_id':None})
    assert confirmed.status_code == 201, confirmed.text
    async with factory() as db:
        analysis = await db.scalar(select(ErrorAnalysis))
        analysis.confirmed_at = clock[0] - timedelta(days=2)
        saved_attempt = await db.get(AttemptRecord, UUID(attempt['id']))
        saved_attempt.created_at = clock[0] - timedelta(days=2)
        await db.commit()
    await client.patch('/api/v1/profile', headers=headers, json={'daily_limit':2})
    plan = await generate(client, headers)
    assert plan['assigned_count'] == 2 and {task['kind'] for task in plan['tasks']} == {'question','vocabulary'}
    await client.patch('/api/v1/profile', headers=headers, json={'daily_limit':100})
    assert await generate(client, headers) == plan
    task = next(task for task in plan['tasks'] if task['kind'] == 'vocabulary')
    question = next(task for task in plan['tasks'] if task['kind'] == 'question')
    assert (await complete(client, headers, question)).status_code == 404
    async with factory() as db:
        old = await db.get(VocabularyEntry, UUID(task['entry_id']))
        original = old.definition
        v2 = DocumentVersion(document_id=vocabulary_id('source'), version=2, format='txt', parse_status='ready', file_hash='v2', storage_key='unused')
        db.add(v2)
        await db.flush()
        db.add(VocabularyEntry(document_version_id=v2.id, lemma=old.lemma, part_of_speech=old.part_of_speech,
            sense_key=old.sense_key, definition='新版不同释义', review_status='approved', reviewer_id=old.reviewer_id, reviewed_at=utcnow()))
        await db.commit()
    reveal = (await client.get(task_path(task), headers=headers)).json()['data']
    assert reveal['definition'] == original and reveal['version'] == 1
    assert (await complete(client, headers, task)).status_code == 200
    stats = (await client.get('/api/v1/stats/overview', headers=headers)).json()['data']
    assert stats['first_attempt_count'] == 1 and stats['first_accuracy'] == 0
    assert stats['review_assigned_count'] == 2 and stats['review_completed_count'] == 1


@pytest.mark.parametrize('payload', [{}, {'self_rating':'bad'}, {'self_rating':True},
    {'self_rating':'remember', 'success':True}, {'self_rating':'remember', 'user_id':str(uuid4())}])
async def test_invalid_self_assessment_not_written(vocabulary_review_case, payload):
    client, headers, factory, _ = vocabulary_review_case
    task = (await generate(client, headers))['tasks'][0]
    result = await client.post(task_path(task)+'/complete', headers=headers, json=payload)
    assert result.status_code == 422
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(ReviewResult)) == 0
