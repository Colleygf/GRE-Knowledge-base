import pytest
from app.core.config import get_settings
from app.services.document_service import DocumentService


async def account(client, name='writer'):
    payload = {'username': name, 'password': 'test-password-123', 'display_name': name}
    assert (await client.post('/api/v1/auth/register', json=payload)).status_code == 201
    result = await client.post('/api/v1/auth/login', json=payload)
    return {'Authorization': 'Bearer ' + result.json()['data']['token']}


async def upload(client, headers, text='although 表示让步。\n主句提供转折证据。', filename='note.txt'):
    return await client.post('/api/v1/documents', headers=headers,
        data={'title': '转折笔记', 'source_ref': '项目组自编'},
        files={'file': (filename, text.encode('utf-8'), 'text/plain')})


@pytest.mark.asyncio
async def test_document_lifecycle_and_versions(client):
    headers = await account(client)
    response = await upload(client, headers)
    assert response.status_code == 201, response.text
    d = response.json()['data']
    document_id = d['id']
    assert d['version'] == 1 and len(d['chunks']) == 2
    assert d['chunks'][1]['locator']['paragraph'] == 2
    assert d['vector_index_status'] == 'not_implemented'
    listing = await client.get('/api/v1/documents', headers=headers)
    assert listing.json()['data'][0]['id'] == document_id
    found = await client.get('/api/v1/knowledge/search', params={'q': 'although'}, headers=headers)
    assert len(found.json()['data']) == 1
    assert found.json()['data'][0]['document_id'] == document_id
    downloaded = await client.get(f'/api/v1/documents/{document_id}/download', headers=headers)
    assert downloaded.status_code == 200 and 'although' in downloaded.text
    changed = await client.patch(f'/api/v1/documents/{document_id}', headers=headers,
        json={'title': '修订笔记', 'source_ref': '自编第二版', 'content': 'because 表示因果。'})
    assert changed.status_code == 200, changed.text
    assert changed.json()['data']['version'] == 2
    assert len(changed.json()['data']['versions']) == 2
    stale = await client.get('/api/v1/knowledge/search', params={'q': 'although'}, headers=headers)
    assert stale.json()['data'] == []
    fresh = await client.get('/api/v1/knowledge/search', params={'q': 'because'}, headers=headers)
    assert fresh.json()['data'][0]['version'] == 2
    assert (await client.delete(f'/api/v1/documents/{document_id}', headers=headers)).status_code == 204
    assert (await client.get(f'/api/v1/documents/{document_id}', headers=headers)).status_code == 404
    assert (await client.get(f'/api/v1/documents/{document_id}/download', headers=headers)).status_code == 404
    assert (await client.get('/api/v1/documents', headers=headers)).json()['data'] == []
    assert (await client.get('/api/v1/knowledge/search', params={'q': 'because'}, headers=headers)).json()['data'] == []
    from pathlib import Path
    assert not list(Path(get_settings().storage_dir).rglob('*.txt'))
    assert (await client.delete(f'/api/v1/documents/{document_id}', headers=headers)).status_code == 204


@pytest.mark.asyncio
async def test_document_cross_user_isolation(client):
    owner = await account(client)
    other = await account(client, 'outsider')
    document_id = (await upload(client, owner)).json()['data']['id']
    for suffix in ['', '/download']:
        assert (await client.get(f'/api/v1/documents/{document_id}{suffix}', headers=other)).status_code == 404
    assert (await client.delete(f'/api/v1/documents/{document_id}', headers=other)).status_code == 404
    assert (await client.patch(f'/api/v1/documents/{document_id}', headers=other,
        json={'title': '偷改', 'source_ref': '其他'})).status_code == 404
    assert (await client.get('/api/v1/documents', headers=other)).json()['data'] == []
    assert (await client.get('/api/v1/knowledge/search', params={'q': 'although'}, headers=other)).json()['data'] == []
    assert (await client.get(f'/api/v1/documents/{document_id}')).status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize('text,filename,code', [('', 'x.txt', 422), ('   ', 'x.txt', 422),
    ('%PDF forged', 'x.txt', 422), ('x\x00y', 'x.txt', 422), ('text', 'x.pdf', 415),
    ('a' * 200001, 'x.txt', 422)])
async def test_invalid_uploads(client, text, filename, code):
    headers = await account(client)
    result = await upload(client, headers, text, filename)
    assert result.status_code == code, result.text
    assert (await client.get('/api/v1/documents', headers=headers)).json()['data'] == []


@pytest.mark.asyncio
async def test_upload_limit_and_literal_search(client, monkeypatch):
    headers = await account(client)
    monkeypatch.setattr(get_settings(), 'upload_max_bytes', 10)
    assert (await upload(client, headers, 'a' * 11)).status_code == 413
    assert (await upload(client, headers, 'abc 100%')).status_code == 201
    assert len((await client.get('/api/v1/knowledge/search', params={'q': '%'}, headers=headers)).json()['data']) == 1
    assert (await client.get('/api/v1/knowledge/search', params={'q': '_'}, headers=headers)).json()['data'] == []
    assert (await client.get('/api/v1/knowledge/search', params={'q': '   '}, headers=headers)).status_code == 422


@pytest.mark.asyncio
async def test_whitespace_metadata_and_invalid_utf8(client):
    headers = await account(client)
    for title, raw in [(' ', b'text'), ('valid', b'\xff\xfe')]:
        result = await client.post('/api/v1/documents', headers=headers,
            data={'title': title, 'source_ref': 'self'}, files={'file': ('x.txt', raw)})
        assert result.status_code == 422


@pytest.mark.asyncio
async def test_chunk_boundaries_preserve_content(client):
    headers = await account(client)
    original = 'a' * 1001 + '\n第二段'
    data = (await upload(client, headers, original)).json()['data']
    assert len(data['chunks']) == 3
    assert ''.join(c['content'] for c in data['chunks'][:2]) == 'a' * 1001
    assert data['chunks'][1]['locator']['start'] == 1000
    document_id = data['id']
    result = await client.patch(f'/api/v1/documents/{document_id}', headers=headers,
        json={'title': '只改标题', 'source_ref': '自编'})
    assert result.json()['data']['version'] == 1


@pytest.mark.asyncio
async def test_rejected_revision_keeps_old_version(client):
    headers = await account(client)
    document_id = (await upload(client, headers)).json()['data']['id']
    bad = await client.patch(f'/api/v1/documents/{document_id}', headers=headers,
        json={'title': '不应生效', 'source_ref': '修订', 'content': '  '})
    assert bad.status_code == 422
    d = (await client.get(f'/api/v1/documents/{document_id}', headers=headers)).json()['data']
    assert d['title'] == '转折笔记' and d['version'] == 1 and len(d['versions']) == 1


@pytest.mark.asyncio
async def test_storage_path_traversal_is_rejected(client):
    from app.core.errors import AppError
    with pytest.raises(AppError):
        DocumentService(None).storage_path('../outside.txt')


@pytest.mark.asyncio
async def test_demo_is_served(client):
    response = await client.get('/demo')
    assert response.status_code == 303 and response.headers['location'] == '/home'


@pytest.mark.asyncio
async def test_separate_login_and_home_shells(client):
    response = await client.get('/')
    assert response.status_code == 303 and response.headers['location'] == '/home'
    login = await client.get('/login')
    home = await client.get('/home')
    assert login.status_code == home.status_code == 200
    assert 'id="auth-form"' in login.text and 'id="upload"' not in login.text
    assert 'id="auth-form"' not in home.text and 'id="app" hidden' in home.text
    assert login.headers['cache-control'] == home.headers['cache-control'] == 'no-store'
    # HTML shells contain no personal data. Data endpoints still require server authentication.
    assert (await client.get('/api/v1/documents')).status_code == 401
    assert (await client.get('/assets/auth.js')).status_code == 200
