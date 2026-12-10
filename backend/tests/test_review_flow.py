import asyncio
import os
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.time import utcnow
from app.demo_questions import demo_id
from app.main import app
from app.models.error_analysis import ErrorAnalysis, ErrorTag
from app.models.practice import QuestionVersion
from test_practice import command, login, practice


@pytest.fixture
async def test_engine(test_engine):
    url = os.environ.get('GRE_REVIEW_TEST_DATABASE_URL')
    if not url:
        yield test_engine
        return
    engine = create_async_engine(url, connect_args={'server_settings': {'search_path': 'gre,public'}})
    try:
        yield engine
    finally:
        await engine.dispose()


async def test_review_carryover_pause_completion_and_report(practice):
    client, headers, factory = practice
    concurrent = bool(os.environ.get('GRE_REVIEW_TEST_DATABASE_URL'))
    other = await login(client, 'review_other')
    past = utcnow() - timedelta(days=2)
    async with factory() as db:
        if await db.scalar(select(ErrorTag.id).where(ErrorTag.code == 'E04')) is None:
            db.add(ErrorTag(code='E04', name='转折关系漏读'))
        await db.commit()

    wrong = await client.post('/api/v1/attempts', headers=headers, json=command(selected=[1]))
    assert wrong.status_code == 200
    attempt = wrong.json()['data']
    confirmed = await client.post(f"/api/v1/attempts/{attempt['id']}/analyses/manual",
                                  headers=headers, json={'primary_tag_code': 'E04', 'expected_current_id': None})
    assert confirmed.status_code == 201
    async with factory() as db:
        await db.execute(update(ErrorAnalysis).values(confirmed_at=past))
        await db.commit()

    now = datetime.now(UTC) + timedelta(days=1)
    app.dependency_overrides[utcnow] = lambda: now
    profile = await client.patch('/api/v1/profile', headers=headers, json={'daily_limit': 1})
    assert profile.status_code == 200, profile.text
    async def generate():
        return await client.post('/api/v1/review/plans/generate', headers=headers)

    if concurrent:
        first, duplicate = await asyncio.gather(generate(), generate())
    else:
        first, duplicate = await generate(), await generate()
    assert first.status_code == 200, first.text
    initial = first.json()['data']
    assert initial['daily_limit'] == initial['assigned_count'] == 1
    assert duplicate.json()['data'] == initial
    task = initial['tasks'][0]
    path = f"/api/v1/review/tasks/{task['id']}"
    assert 'answer_key' not in task['question']
    assert (await client.post(path + '/complete', headers=other, json={'attempt_id': attempt['id']})).status_code == 404
    assert (await client.post(path + '/complete', headers=headers, json={'attempt_id': attempt['id']})).status_code == 422
    async with factory() as db:
        original = await db.get(QuestionVersion, demo_id('TC01:1'))
        db.add(QuestionVersion(
            id=demo_id('TC01:2'), question_id=original.question_id, version=2,
            document_version_id=original.document_version_id, type='TC', stem='New version ______.',
            options=[['new', 'old']], answer_key=[1], explanation='新版解析',
            review_status='approved', reviewer_id=original.reviewer_id, reviewed_at=original.reviewed_at))
        original.review_status = 'withdrawn'
        await db.commit()
    unavailable = await client.post(path + '/attempts', headers=headers, json=command(selected=[0]))
    assert unavailable.status_code == 409 and unavailable.json()['code'] == 'REVIEW_CONTENT_UNAVAILABLE'
    async with factory() as db:
        original = await db.get(QuestionVersion, demo_id('TC01:1'))
        original.review_status = 'approved'
        await db.commit()

    now += timedelta(days=1)
    assert (await client.get('/api/v1/review/today', headers=headers)).json()['data']['assigned_count'] == 0
    carry = await client.post('/api/v1/review/plans/generate', headers=headers)
    assert carry.status_code == 200, carry.text
    assert carry.json()['data']['tasks'][0]['id'] == task['id']
    wrong_version = await client.post(path + '/attempts', headers=headers, json=command(
        question_version_id=str(demo_id('TC01:2'))))
    assert wrong_version.status_code == 422
    profile = await client.patch('/api/v1/profile', headers=headers, json={'daily_limit': 20})
    assert profile.status_code == 200, profile.text
    profile = await client.post('/api/v1/profile/pause', headers=headers, json={'paused': True})
    assert profile.status_code == 200, profile.text
    today = (await client.get('/api/v1/review/today', headers=headers)).json()['data']
    assert today['paused'] and today['daily_limit'] == 1

    answered = await client.post(path + '/attempts', headers=headers, json=command(selected=[0]))
    assert answered.status_code == 200, answered.text
    payload = {'attempt_id': answered.json()['data']['id']}
    async def complete():
        return await client.post(path + '/complete', headers=headers, json=payload)

    if concurrent:
        completed, duplicate = await asyncio.gather(complete(), complete())
    else:
        completed, duplicate = await complete(), await complete()
    assert completed.status_code == 200, completed.text
    result = completed.json()['data']
    assert result['success']
    assert result['next_due'] == (datetime.fromisoformat(result['completed_date']).date() + timedelta(days=3)).isoformat()
    assert duplicate.json()['data'] == result
    assert (await client.get('/api/v1/review/today', headers=headers)).json()['data']['completed_count'] == 1

    report = await client.get('/api/v1/stats/overview', headers=headers)
    assert report.status_code == 200, report.text
    report_data = report.json()['data']
    assert report_data['first_attempt_count'] == 1
    assert report_data['first_accuracy'] == 0 and report_data['repeat_attempt_count'] == 1
    assert report_data['error_tags'][0]['primary_count'] == 1
    assert report_data['review_assigned_count'] == 2 and report_data['review_completed_count'] == 1
    assert report_data['review_completion_rate'] == 0.5
    assert (await client.get('/api/v1/stats/overview', headers=other)).json()['data']['first_accuracy'] is None
