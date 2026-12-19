"""Run only against a newly initialized disposable PostgreSQL database."""
import asyncio
import os

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import create_async_engine

from app.ai.deepseek import get_analysis_provider
from app.core.errors import AppError
from app.main import app
from app.models.error_analysis import ErrorAnalysis
from app.models.management import RuntimeQuotaReservation
from test_ai_analysis import RecordingProvider
from test_practice import command, practice


@pytest.fixture
async def test_engine(test_engine):
    url = os.environ.get('GRE_AI_TEST_DATABASE_URL')
    if not url:
        yield test_engine
        return
    engine = create_async_engine(url, connect_args={'server_settings': {'search_path': 'gre,public'}})
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.mark.skipif(not os.environ.get('GRE_AI_TEST_DATABASE_URL'), reason='requires isolated PostgreSQL database')
async def test_pg_ai_retry_and_manual_revision_are_serialized(practice):
    client, headers, factory = practice
    provider = RecordingProvider()
    app.dependency_overrides[get_analysis_provider] = lambda: provider
    result = (await client.post('/api/v1/attempts', headers=headers, json=command(selected=[1]))).json()['data']
    path = f"/api/v1/attempts/{result['id']}/analyses"

    async def suggest():
        return await client.post(path+'/ai', headers=headers, json={'expected_current_id': None})

    first, duplicate = await asyncio.gather(suggest(), suggest())
    assert first.status_code == duplicate.status_code == 200, [first.text, duplicate.text]
    assert first.json()['data'] == duplicate.json()['data'] and len(provider.calls) == 1
    assert first.json()['data']['evidence_refs'][0]['source'] == 'stem'
    confirmed = await client.post(path+'/manual', headers=headers, json={
        'primary_tag_code': 'E11', 'expected_current_id': None})
    assert confirmed.status_code == 201, confirmed.text
    current = confirmed.json()['data']

    async def revise(code):
        return await client.post(path+'/manual', headers=headers, json={
            'primary_tag_code': code, 'expected_current_id': current['id']})

    left, right = await asyncio.gather(revise('E04'), revise('E11'))
    assert sorted([left.status_code, right.status_code]) == [201, 409]
    history = (await client.get(path, headers=headers)).json()['data']
    assert [item['version'] for item in history['history']] == [3, 2, 1]
    assert history['history'][-1]['status'] == 'pending'
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(ErrorAnalysis).where(ErrorAnalysis.is_current)) == 1
        reservation, = (await db.scalars(select(RuntimeQuotaReservation))).all()
        assert reservation.call_metadata['status'] == 'succeeded'
        assert reservation.call_metadata['stage'] == 'suggest'

    provider.error = AppError('AI_TIMEOUT', 'controlled timeout', 504)
    failed_attempt = (await client.post('/api/v1/attempts', headers=headers,
                                        json=command(selected=[1]))).json()['data']
    failed = await client.post(f"/api/v1/attempts/{failed_attempt['id']}/analyses/ai",
                              headers=headers, json={'expected_current_id': None})
    assert failed.status_code == 504
    async with factory() as db:
        rows = (await db.scalars(select(RuntimeQuotaReservation))).all()
        failure, = [row.call_metadata for row in rows if row.call_metadata['status'] == 'failed']
        assert failure['request_id'] == failed.headers['X-Request-ID'] and failure['error_code'] == 'AI_TIMEOUT'
