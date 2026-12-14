import logging
import httpx
from app.main import create_app


async def test_request_id_is_bounded_and_internal_exception_body_is_not_logged(caplog):
    app = create_app()
    @app.get('/_test_failure')
    async def failure():
        raise ValueError('PRIVATE_TEST_DOCUMENT_BODY')
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url='http://test') as client:
        health = await client.get('/api/v1/health', headers={'X-Request-ID':'valid-request.123'})
        assert health.headers['X-Request-ID'] == 'valid-request.123'
        with caplog.at_level(logging.ERROR, logger='gre_kb'):
            response = await client.get('/_test_failure', headers={'X-Request-ID':'x'*1000})
        assert response.status_code == 500
        assert len(response.json()['request_id']) == 32
        assert 'PRIVATE_TEST_DOCUMENT_BODY' not in response.text
        assert 'PRIVATE_TEST_DOCUMENT_BODY' not in caplog.text
        assert response.json()['request_id'] in caplog.text
