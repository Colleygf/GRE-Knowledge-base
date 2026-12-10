"""Exercise practice APIs against PostgreSQL; clean only users created by this script."""
import asyncio
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.db.session import SessionLocal, engine
from app.demo_questions import demo_id
from app.main import app
from app.models.auth import AuthSession
from app.models.practice import AttemptRecord, QuestionBookmark
from app.models.user import UserProfile


async def main():
    users = []
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as c:
            async def account():
                name = 'practice_smoke_' + uuid.uuid4().hex[:10]
                response = await c.post('/api/v1/auth/register', json={
                    'username': name, 'password': 'practice-smoke-password', 'display_name': '练习检查'})
                assert response.status_code == 201, response.text
                users.append(uuid.UUID(response.json()['data']['id']))
                response = await c.post('/api/v1/auth/login', json={
                    'username': name, 'password': 'practice-smoke-password'})
                return {'Authorization': 'Bearer ' + response.json()['data']['token']}

            first, second = await account(), await account()
            rows = (await c.get('/api/v1/questions', headers=first)).json()['data']
            assert len(rows) >= 10 and all('answer_key' not in row and 'explanation' not in row for row in rows)
            payload = {'question_version_id': str(demo_id('TC01:1')), 'selected_answers': [0],
                'submission_key': 'retry-' + uuid.uuid4().hex, 'reasoning': 'Although提示反差。', 'confidence': 'high'}
            responses = await asyncio.gather(*[
                c.post('/api/v1/attempts', headers=first, json=payload) for _ in range(2)])
            assert all(r.status_code == 200 for r in responses), [r.text for r in responses]
            attempt_id = responses[0].json()['data']['id']
            assert responses[1].json()['data']['id'] == attempt_id
            assert responses[0].json()['data']['is_correct'] is True
            assert (await c.get('/api/v1/attempts/' + attempt_id, headers=second)).status_code == 404
            assert (await c.get('/api/v1/attempts', headers=second)).json()['data'] == []
            partial = {**payload, 'question_version_id': str(demo_id('TC06:1')),
                'selected_answers': [1, 0, 0], 'submission_key': uuid.uuid4().hex}
            response = await c.post('/api/v1/attempts', headers=first, json=partial)
            assert response.status_code == 200 and response.json()['data']['is_correct'] is False
            se = {**payload, 'question_version_id': str(demo_id('SE01:1')),
                'selected_answers': [0], 'submission_key': uuid.uuid4().hex}
            assert (await c.post('/api/v1/attempts', headers=first, json=se)).status_code == 422
            se['selected_answers'] = [4, 0]
            response = await c.post('/api/v1/attempts', headers=first, json=se)
            assert response.status_code == 200 and response.json()['data']['is_correct'] is True
            url = '/api/v1/questions/' + str(demo_id('TC01')) + '/bookmark'
            assert (await c.post(url, headers=first)).status_code == 204
            assert len((await c.get('/api/v1/questions?bookmarked=true', headers=first)).json()['data']) == 1
            assert (await c.get('/api/v1/questions?bookmarked=true', headers=second)).json()['data'] == []
            print('PASS PostgreSQL: private history, concurrent retry, TC partial grading, SE validation and unordered grading, bookmarks, no pre-answer leakage.')
    finally:
        if users:
            async with SessionLocal() as db:
                await db.execute(delete(QuestionBookmark).where(QuestionBookmark.user_id.in_(users)))
                await db.execute(delete(AttemptRecord).where(AttemptRecord.user_id.in_(users)))
                await db.execute(delete(AuthSession).where(AuthSession.user_id.in_(users)))
                await db.execute(delete(UserProfile).where(UserProfile.id.in_(users)))
                await db.commit()
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
