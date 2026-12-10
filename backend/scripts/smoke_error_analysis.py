"""Exercise concurrent manual revisions in an initialized PostgreSQL test database."""
import asyncio
import sys
from pathlib import Path
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.db.session import SessionLocal, engine
from app.demo_questions import demo_id
from app.main import app
from app.models.auth import AuthSession
from app.models.error_analysis import AnalysisLabel, ErrorAnalysis
from app.models.practice import AttemptRecord
from app.models.user import UserProfile


async def main():
    if engine.dialect.name != 'postgresql':
        raise RuntimeError('This validation requires PostgreSQL')
    user_id = None
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            credentials = {'username': f'analysis_{uuid4().hex[:12]}', 'password': 'analysis-test-password'}
            response = await client.post('/api/v1/auth/register', json={
                **credentials, 'display_name': '错因冒烟测试'})
            assert response.status_code == 201, response.text
            user_id = UUID(response.json()['data']['id'])
            response = await client.post('/api/v1/auth/login', json=credentials)
            assert response.status_code == 200, response.text
            headers = {'Authorization': 'Bearer ' + response.json()['data']['token']}
            response = await client.post('/api/v1/attempts', headers=headers, json={
                'question_version_id': str(demo_id('TC01:1')),
                'selected_answers': [1], 'submission_key': str(uuid4())})
            assert response.status_code == 200, response.text
            path = f"/api/v1/attempts/{response.json()['data']['id']}/analyses"

            async def race(expected_current_id):
                responses = await asyncio.gather(*[
                    client.post(path + '/manual', headers=headers, json={
                        'primary_tag_code': code, 'expected_current_id': expected_current_id})
                    for code in ('E04', 'E11')
                ])
                assert sorted(response.status_code for response in responses) == [201, 409], [
                    response.text for response in responses]
                return next(response.json()['data'] for response in responses if response.status_code == 201)

            first = await race(None)
            second = await race(first['id'])
            response = await client.get(path, headers=headers)
            assert response.status_code == 200, response.text
            data = response.json()['data']
            assert data['current'] == second and second['version'] == 2
            assert data['history'] == [second, {**first, 'is_current': False}]
            print('PASS PostgreSQL: concurrent confirmation and revision, one current version, history retained')
    finally:
        if user_id is not None:
            async with SessionLocal() as db:
                for model in (AnalysisLabel, ErrorAnalysis, AttemptRecord, AuthSession):
                    await db.execute(delete(model).where(model.user_id == user_id))
                await db.execute(delete(UserProfile).where(UserProfile.id == user_id))
                await db.commit()
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
