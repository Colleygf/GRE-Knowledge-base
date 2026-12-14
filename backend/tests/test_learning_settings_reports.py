import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.time import utcnow
from app.main import app
from app.models.learner_preferences import LearnerPreferences
from app.models.error_analysis import ErrorAnalysis, ErrorTag
from app.models.practice import AttemptRecord
from app.models.review import ReviewPlan
from test_practice import command, login, practice
from test_knowledge_review import knowledge_review_case
from test_knowledge_points import knowledge_case


async def test_settings_clear_target_isolation_and_snapshot(practice):
    client, headers, factory = practice
    other = await login(client, 'settings_other')
    response = await client.patch('/api/v1/learning-settings', headers=headers, json={
        'display_name': ' 新昵称 ', 'target_date': '2027-06-01', 'daily_limit': 7,
        'target_score': 325, 'weak_points': ' 转折关系 ', 'paused': True})
    assert response.status_code == 200, response.text
    data = response.json()['data']
    assert data['display_name'] == '新昵称' and data['weak_points'] == '转折关系'
    assert data['target_score'] == 325 and data['daily_limit'] == 7 and data['paused']
    assert (await client.get('/api/v1/learning-settings', headers=other)).json()['data']['target_score'] is None
    response = await client.patch('/api/v1/learning-settings', headers=headers, json={
        'target_date': None, 'target_score': None})
    assert response.json()['data']['target_date'] is None
    assert response.json()['data']['target_score'] is None
    assert response.json()['data']['weak_points'] == '转折关系'
    await client.patch('/api/v1/profile', headers=headers, json={'target_date': '2027-05-01'})
    response = await client.patch('/api/v1/profile', headers=headers, json={'target_date': None})
    assert response.json()['data']['target_date'] is None
    uid = uuid.UUID(data['id'])
    async with factory() as db:
        db.add(ReviewPlan(user_id=uid, plan_date=date(2026, 12, 14), daily_limit=7))
        await db.commit()
    await client.patch('/api/v1/learning-settings', headers=headers, json={'daily_limit': 40})
    async with factory() as db:
        assert (await db.scalar(select(ReviewPlan))).daily_limit == 7
        assert (await db.get(LearnerPreferences, uid)).weak_points == '转折关系'
    assert (await client.get('/api/v1/learning-settings')).status_code == 401


@pytest.mark.parametrize('payload', [
    {'daily_limit': True}, {'daily_limit': 2.5}, {'daily_limit': '5'}, {'daily_limit': 101},
    {'daily_limit': None}, {'paused': 'false'}, {'display_name': '   '}, {'display_name': None},
    {'target_score': True}, {'target_score': 259}, {'target_score': 341}, {'target_score': 320.5},
    {'target_date': 123}, {'target_date': '2026-12-14T00:00:00'}, {'target_date': '2026-02-30'},
    {'user_id': str(uuid.uuid4())}, {'role': 'admin'}, {'weak_points': 'x' * 1001},
])
async def test_invalid_settings_do_not_save(practice, payload):
    client, headers, _ = practice
    before = (await client.get('/api/v1/learning-settings', headers=headers)).json()['data']
    response = await client.patch('/api/v1/learning-settings', headers=headers, json=payload)
    assert response.status_code == 422, response.text
    after = (await client.get('/api/v1/learning-settings', headers=headers)).json()['data']
    assert after == before


async def test_report_first_all_accuracy_shanghai_dates_and_isolation(practice):
    client, headers, factory = practice
    other = await login(client, 'report_other')
    ids = []
    for selection in [[1], [0]]:
        response = await client.post('/api/v1/attempts', headers=headers, json=command(selected=selection))
        assert response.status_code == 200
        ids.append(uuid.UUID(response.json()['data']['id']))
    async with factory() as db:
        first = await db.get(AttemptRecord, ids[0]); first.created_at = datetime(2026, 12, 13, 15, 59, tzinfo=UTC)
        second = await db.get(AttemptRecord, ids[1]); second.created_at = datetime(2026, 12, 13, 16, 1, tzinfo=UTC)
        await db.commit()
    result = await client.get('/api/v1/reports?start_date=2026-12-13&end_date=2026-12-14', headers=headers)
    assert result.status_code == 200, result.text
    data = result.json()['data']
    assert data['first_attempt_count'] == 1 and data['first_accuracy'] == 0
    assert data['attempt_count'] == 2 and data['accuracy'] == .5 and data['repeat_attempt_count'] == 1
    assert [day['attempt_count'] for day in data['daily']] == [1, 1]
    assert [day['first_attempt_count'] for day in data['daily']] == [1, 0]
    only_repeat = (await client.get('/api/v1/reports?start_date=2026-12-14&end_date=2026-12-14', headers=headers)).json()['data']
    assert only_repeat['first_accuracy'] is None and only_repeat['accuracy'] == 1
    empty = (await client.get('/api/v1/reports', headers=other)).json()['data']
    assert empty['first_accuracy'] is None and empty['accuracy'] is None and not empty['review_details']
    assert empty['review_completion_rate'] is None
    assert (await client.get('/api/v1/reports')).status_code == 401


@pytest.mark.parametrize('query', ['start_date=2026-12-14&end_date=2026-12-13',
    'start_date=2025-01-01&end_date=2026-12-14', 'end_date=9999-12-31', 'end_date=0001-01-01',
    'start_date=0001-01-01&end_date=0001-01-02', 'page=0', 'size=101', 'start_date=bad'])
async def test_report_invalid_range(practice, query):
    client, headers, _ = practice
    assert (await client.get('/api/v1/reports?' + query, headers=headers)).status_code == 422


async def test_report_review_details_and_current_error_distribution(practice):
    client, headers, factory = practice
    now = datetime(2026, 12, 14, 3, tzinfo=UTC)
    app.dependency_overrides[utcnow] = lambda: now
    async with factory() as db:
        db.add(ErrorTag(code='REPORT', name='报告测试错因'))
        await db.commit()
    wrong = (await client.post('/api/v1/attempts', headers=headers, json=command(selected=[1]))).json()['data']
    confirmed = await client.post(f"/api/v1/attempts/{wrong['id']}/analyses/manual", headers=headers,
        json={'primary_tag_code': 'REPORT', 'expected_current_id': None})
    assert confirmed.status_code == 201, confirmed.text
    async with factory() as db:
        analysis = await db.get(ErrorAnalysis, uuid.UUID(confirmed.json()['data']['id']))
        analysis.confirmed_at = now - timedelta(days=2)
        attempt = await db.get(AttemptRecord, uuid.UUID(wrong['id']))
        attempt.created_at = now
        await db.commit()
    generated = await client.post('/api/v1/review/plans/generate', headers=headers)
    assert generated.status_code == 200, generated.text
    task = generated.json()['data']['tasks'][0]
    answer = await client.post(f"/api/v1/review/tasks/{task['id']}/attempts", headers=headers, json=command(selected=[0]))
    assert answer.status_code == 200, answer.text
    completed = await client.post(f"/api/v1/review/tasks/{task['id']}/complete", headers=headers,
        json={'attempt_id': answer.json()['data']['id']})
    assert completed.status_code == 200, completed.text
    response = await client.get('/api/v1/reports?start_date=2026-12-14&end_date=2026-12-14', headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()['data']
    assert data['review_assigned_count'] == data['review_completed_count'] == 1
    assert data['completed_in_range_count'] == data['daily'][0]['review_completed_count'] == 1
    assert data['detail_total'] == 1 and data['review_details'][0]['success']
    assert data['review_details'][0]['kind'] == 'question'
    assert data['error_tags'][0]['primary_count'] == 1
    assert 'stem' not in data['review_details'][0] and 'answer' not in data['review_details'][0]


async def test_report_includes_knowledge_review_without_revealing_source(knowledge_review_case):
    case, _, _ = knowledge_review_case
    client, headers, _, _, _, point, _ = case
    generated = await client.post('/api/v1/review/plans/generate', headers=headers)
    assert generated.status_code == 200, generated.text
    task = next(item for item in generated.json()['data']['tasks'] if item['kind'] == 'knowledge')
    completed = await client.post(f"/api/v1/review/tasks/{task['id']}/knowledge/complete", headers=headers,
        json={'self_rating': 'remember'})
    assert completed.status_code == 200, completed.text
    response = await client.get('/api/v1/reports?start_date=2026-12-14&end_date=2026-12-14', headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()['data']
    assert data['review_details'][0]['kind'] == 'knowledge'
    assert data['review_details'][0]['self_rating'] == 'remember'
    assert data['completed_in_range_count'] == 1 and data['review_assigned_count'] == 2
    assert point['description'] not in str(data) and point['quote'] not in str(data)
