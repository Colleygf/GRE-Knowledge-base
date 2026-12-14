import uuid

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.demo_questions import QUESTIONS, demo_id
from app.models.document import SourceDocument
from app.models.practice import AttemptRecord, Question, QuestionVersion
from app.services.practice_seed import seed_practice


async def login(client, name):
    payload = {'username': name, 'password': 'practice-test-password', 'display_name': name}
    assert (await client.post('/api/v1/auth/register', json=payload)).status_code == 201
    response = await client.post('/api/v1/auth/login', json=payload)
    return {'Authorization': 'Bearer ' + response.json()['data']['token']}


@pytest.fixture
async def practice(client, test_engine):
    factory = async_sessionmaker(test_engine, expire_on_commit=False)
    async with factory() as db:
        assert await seed_practice(db) == 10
        assert await seed_practice(db) == 0
    return client, await login(client, 'student'), factory


def command(code='TC01', selected=None, **changes):
    item = next(item for item in QUESTIONS if item['code'] == code)
    return {'question_version_id': str(demo_id(code + ':1')),
        'selected_answers': item['answer'] if selected is None else selected,
        'submission_key': str(uuid.uuid4()), 'reasoning': '根据句子中的具体证据判断。',
        'confidence': 'medium', 'elapsed_ms': 1200, **changes}


@pytest.mark.asyncio
async def test_catalog_filters_and_no_answer_leak(practice):
    client, headers, _ = practice
    result = await client.get('/api/v1/questions', headers=headers)
    assert result.status_code == 200 and len(result.json()['data']) == 10
    for item in result.json()['data']:
        assert not {'answer_key', 'answer', 'correct_answers', 'explanation'} & item.keys()
    assert len((await client.get('/api/v1/questions?type=TC', headers=headers)).json()['data']) == 6
    assert len((await client.get('/api/v1/questions?type=SE', headers=headers)).json()['data']) == 4
    assert (await client.get('/api/v1/questions?type=BAD', headers=headers)).status_code == 422
    assert (await client.get('/api/v1/questions')).status_code == 401
    assert len((await client.get('/api/v1/questions?size=3&page=2', headers=headers)).json()['data']) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize('code,selection,correct', [
    ('TC01', [0], True), ('TC01', [1], False), ('TC04', [0, 1], True),
    ('TC04', [0, 0], False), ('TC06', [1, 0, 2], True), ('TC06', [1, 0, 1], False),
    ('SE01', [4, 0], True), ('SE01', [0, 1], False),
])
async def test_deterministic_grading(practice, code, selection, correct):
    client, headers, _ = practice
    response = await client.post('/api/v1/attempts', headers=headers, json=command(code, selection))
    assert response.status_code == 200, response.text
    result = response.json()['data']
    assert result['is_correct'] is correct
    assert result['reasoning'] == '根据句子中的具体证据判断。'
    assert result['confidence'] == 'medium' and result['explanation']
    assert result['correct_answers'] and 'answer_key' not in result
    assert (await client.get('/api/v1/attempts/' + result['id'], headers=headers)).json()['data'] == result


@pytest.mark.asyncio
@pytest.mark.parametrize('code,selection', [
    ('TC04', [0]), ('TC01', [-1]), ('TC01', [99]), ('TC01', [True]),
    ('TC01', ['0']), ('SE01', [0]), ('SE01', [0, 0]), ('SE01', [0, 99]), ('SE01', [0, 1, 2]),
])
async def test_invalid_selection_not_persisted(practice, code, selection):
    client, headers, factory = practice
    response = await client.post('/api/v1/attempts', headers=headers, json=command(code, selection))
    assert response.status_code == 422, response.text
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(AttemptRecord)) == 0


@pytest.mark.asyncio
async def test_idempotency_conflict_and_client_grade_rejected(practice):
    client, headers, _ = practice
    payload = command('SE01', [4, 0])
    first = await client.post('/api/v1/attempts', headers=headers, json=payload)
    payload['selected_answers'] = [0, 4]
    repeated = await client.post('/api/v1/attempts', headers=headers, json=payload)
    assert first.json()['data']['id'] == repeated.json()['data']['id']
    assert len((await client.get('/api/v1/attempts', headers=headers)).json()['data']) == 1
    payload['selected_answers'] = [0, 1]
    assert (await client.post('/api/v1/attempts', headers=headers, json=payload)).status_code == 409
    assert (await client.post('/api/v1/attempts', headers=headers, json=command(is_correct=True))).status_code == 422


@pytest.mark.asyncio
async def test_history_isolation_and_bookmarks(practice):
    client, headers, _ = practice
    other = await login(client, 'other')
    payload = command(selected=[1])
    result = (await client.post('/api/v1/attempts', headers=headers, json=payload)).json()['data']
    assert (await client.get('/api/v1/attempts/' + result['id'], headers=other)).status_code == 404
    assert (await client.get('/api/v1/attempts', headers=other)).json()['data'] == []
    assert (await client.post('/api/v1/attempts', headers=other, json=payload)).status_code == 200
    await client.post('/api/v1/attempts', headers=headers, json=command())
    assert len((await client.get('/api/v1/attempts?incorrect_only=true', headers=headers)).json()['data']) == 1
    url = '/api/v1/questions/' + str(demo_id('TC01')) + '/bookmark'
    assert (await client.post(url, headers=headers)).status_code == 204
    assert (await client.post(url, headers=headers)).status_code == 204
    assert len((await client.get('/api/v1/questions?bookmarked=true', headers=headers)).json()['data']) == 1
    assert (await client.get('/api/v1/questions?bookmarked=true', headers=other)).json()['data'] == []
    assert (await client.delete(url, headers=headers)).status_code == 204
    assert (await client.delete(url, headers=headers)).status_code == 204
    assert (await client.get('/api/v1/questions?bookmarked=true', headers=headers)).json()['data'] == []


@pytest.mark.asyncio
async def test_new_version_does_not_change_history(practice):
    client, headers, factory = practice
    payload = command()
    result = (await client.post('/api/v1/attempts', headers=headers, json=payload)).json()['data']
    async with factory() as db:
        original = await db.get(QuestionVersion, demo_id('TC01:1'))
        db.add(QuestionVersion(id=demo_id('TC01:2'), question_id=original.question_id, version=2,
            document_version_id=original.document_version_id, type='TC', stem='New version ______.',
            options=[['new', 'old']], answer_key=[1], explanation='新版解析',
            review_status='approved', reviewer_id=original.reviewer_id, reviewed_at=original.reviewed_at))
        await db.commit()
    listing = (await client.get('/api/v1/questions', headers=headers)).json()['data']
    current = next(q for q in listing if q['id'] == str(demo_id('TC01')))
    assert current['version'] == 2 and current['stem'] == 'New version ______.'
    assert (await client.get('/api/v1/attempts/' + result['id'], headers=headers)).json()['data'] == result
    assert (await client.post('/api/v1/attempts', headers=headers, json=payload)).json()['data'] == result
    assert (await client.post('/api/v1/attempts', headers=headers, json=command())).status_code == 404


async def test_bookmark_review_mark_is_private_and_idempotent(practice):
    client, headers, _ = practice
    other = await login(client, 'other_bookmarker')
    path = '/api/v1/questions/' + str(demo_id('TC01')) + '/bookmark'
    assert (await client.put(path + '/reviewed', headers=headers)).status_code == 404
    assert (await client.post(path, headers=headers)).status_code == 204
    marked = await client.put(path + '/reviewed', headers=headers)
    assert marked.status_code == 200, marked.text
    assert marked.json()['data']['reviewed_at']
    assert (await client.put(path + '/reviewed', headers=headers)).json()['data'] == marked.json()['data']
    assert (await client.put(path + '/reviewed', headers=other)).status_code == 404
    saved = (await client.get('/api/v1/questions?bookmarked=true', headers=headers)).json()['data'][0]
    assert saved['reviewed_at'] == marked.json()['data']['reviewed_at']
    assert saved['source_ref'] and 'answer_key' not in saved
    assert (await client.delete(path, headers=headers)).status_code == 204
    assert (await client.post(path, headers=headers)).status_code == 204
    saved = (await client.get('/api/v1/questions?bookmarked=true', headers=headers)).json()['data'][0]
    assert saved['reviewed_at'] is None


@pytest.mark.asyncio
async def test_unpublished_private_and_inactive_questions_blocked(practice):
    client, headers, factory = practice
    async with factory() as db:
        await db.execute(update(Question).where(Question.id == demo_id('TC01')).values(active=False))
        await db.execute(update(QuestionVersion).where(QuestionVersion.id == demo_id('TC02:1')).values(review_status='draft'))
        await db.commit()
    assert len((await client.get('/api/v1/questions', headers=headers)).json()['data']) == 8
    for code in ['TC01', 'TC02']:
        assert (await client.post('/api/v1/attempts', headers=headers, json=command(code))).status_code == 404
    async with factory() as db:
        await db.execute(update(SourceDocument).where(SourceDocument.id == demo_id('source')).values(visibility='private'))
        await db.commit()
    assert (await client.get('/api/v1/questions', headers=headers)).json()['data'] == []


@pytest.mark.asyncio
async def test_bad_server_question_rejected(practice):
    client, headers, factory = practice
    async with factory() as db:
        await db.execute(update(QuestionVersion).where(QuestionVersion.id == demo_id('TC01:1')).values(answer_key=[90]))
        await db.commit()
    response = await client.post('/api/v1/attempts', headers=headers, json=command())
    assert response.status_code == 409
    assert response.json()['code'] == 'QUESTION_INVALID'
