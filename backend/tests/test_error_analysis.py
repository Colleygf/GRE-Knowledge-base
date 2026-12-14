import pytest
from uuid import UUID

from sqlalchemy import update

from app.models.error_analysis import ErrorAnalysis, ErrorTag
from app.models.practice import AttemptRecord
from test_practice import command, login, practice


@pytest.fixture
async def analysis_case(practice):
    client, headers, factory = practice
    async with factory() as db:
        db.add_all([
            ErrorTag(code='E04', name='转折关系漏读'),
            ErrorTag(code='E11', name='语境证据不足'),
            ErrorTag(code='E13', name='其他', active=False),
        ])
        await db.commit()
    result = await client.post('/api/v1/attempts', headers=headers, json=command(selected=[1]))
    assert result.status_code == 200
    path = f"/api/v1/attempts/{result.json()['data']['id']}/analyses"
    return client, headers, factory, path


async def test_manual_revision_retains_history_and_isolates_owner(analysis_case):
    client, headers, factory, path = analysis_case
    assert (await client.get(path, headers=headers)).json()['data'] == {'current': None, 'history': []}
    tags = (await client.get('/api/v1/error-tags', headers=headers)).json()['data']
    assert [tag['code'] for tag in tags] == ['E04', 'E11']
    original = await client.get(path.removesuffix('/analyses'), headers=headers)
    payload = {'primary_tag_code': 'E04', 'secondary_tag_codes': ['E11'],
               'comment': '忽略转折', 'expected_current_id': None}
    first = await client.post(path + '/manual', headers=headers, json=payload)
    assert first.status_code == 201, first.text
    first_data = first.json()['data']
    assert first_data['source'] == 'manual' and first_data['version'] == 1

    async with factory() as db:
        await db.execute(update(ErrorTag).where(ErrorTag.code == 'E04').values(active=False))
        await db.commit()
    revision = {'primary_tag_code': 'E11', 'expected_current_id': first_data['id']}
    second = await client.post(path + '/manual', headers=headers, json=revision)
    assert second.status_code == 201, second.text
    history = (await client.get(path, headers=headers)).json()['data']
    assert history['current'] == second.json()['data']
    assert [item['version'] for item in history['history']] == [2, 1]
    assert history['history'][1] == {**first_data, 'is_current': False}
    assert (await client.post(path + '/manual', headers=headers, json=revision)).status_code == 409
    assert (await client.get(path.removesuffix('/analyses'), headers=headers)).json()['data'] == original.json()['data']

    other = await login(client, 'other_student')
    assert (await client.get(path, headers=other)).status_code == 404
    assert (await client.post(path + '/manual', headers=other, json=payload)).status_code == 404


@pytest.mark.parametrize('fields', [
    {'primary_tag_code': 'E13'}, {'primary_tag_code': 'UNKNOWN'},
    {'secondary_tag_codes': ['E04']}, {'secondary_tag_codes': ['E11', 'E11']},
    {'secondary_tag_codes': ['E11', 'E13', 'E01']}, {'primary_tag_code': ''},
])
async def test_invalid_tags_leave_no_history(analysis_case, fields):
    client, headers, _, path = analysis_case
    payload = {'primary_tag_code': 'E04', 'expected_current_id': None, **fields}
    response = await client.post(path + '/manual', headers=headers, json=payload)
    assert response.status_code == 422, response.text
    assert (await client.get(path, headers=headers)).json()['data']['history'] == []


async def test_candidate_history_is_not_promoted_by_manual_confirmation(analysis_case):
    client, headers, factory, path = analysis_case
    attempt_id = UUID(path.split('/')[-2])
    async with factory() as db:
        attempt = await db.get(AttemptRecord, attempt_id)
        db.add_all([
            ErrorAnalysis(user_id=attempt.user_id, attempt_id=attempt.id, version=1,
                          status='pending', is_current=False, model_version='test', prompt_version='test'),
            ErrorAnalysis(user_id=attempt.user_id, attempt_id=attempt.id, version=2,
                          status='rejected', is_current=False, model_version='test', prompt_version='test'),
        ])
        await db.commit()
    before = (await client.get(path, headers=headers)).json()['data']
    assert before['current'] is None
    result = await client.post(path + '/manual', headers=headers, json={
        'primary_tag_code': 'E04', 'expected_current_id': None})
    assert result.status_code == 201 and result.json()['data']['version'] == 3
    after = (await client.get(path, headers=headers)).json()['data']
    assert after['history'][1:] == before['history']

    other = await login(client, 'other_reviewer')
    candidate = before['history'][-1]
    reject_path = f"{path}/{candidate['id']}/reject"
    assert (await client.post(reject_path, headers=other)).status_code == 404
    assert (await client.post(reject_path, headers=headers, json={'reason': '证据不足'})).status_code == 204
    assert (await client.post(reject_path, headers=headers)).status_code == 409
    current = after['current']
    revoke_path = f"{path}/{current['id']}/revoke"
    assert (await client.post(revoke_path, headers=headers)).status_code == 204
    assert (await client.post(revoke_path, headers=headers)).status_code == 409
    history = (await client.get(path, headers=headers)).json()['data']
    assert history['current'] is None
    assert history['history'][0] == {**current, 'is_current': False}
    assert history['history'][-1] == {**candidate, 'status': 'rejected', 'disposition_reason': '证据不足'}
    new = await client.post(path + '/manual', headers=headers, json={
        'primary_tag_code': 'E04', 'expected_current_id': None})
    assert new.status_code == 201 and new.json()['data']['version'] == 4
