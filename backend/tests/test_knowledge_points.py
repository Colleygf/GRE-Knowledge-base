from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.models.document import DocumentVersion, SourceDocument
from app.models.error_analysis import ErrorAnalysis, ErrorTag
from app.models.knowledge import ErrorKnowledge, KnowledgePoint
from test_documents import upload
from test_practice import command, login, practice


@pytest.fixture
async def knowledge_case(practice):
    client, headers, factory = practice
    async with factory() as db:
        db.add(ErrorTag(code='KNW_TEST', name='原创知识关联测试标签'))
        await db.commit()
    document = (await upload(client, headers)).json()['data']
    payload = dict(request_key=str(uuid4()), chunk_id=document['chunks'][0]['id'],
                   name='让步推断', description='识别让步标记，再核对主句结论。')
    response = await client.post('/api/v1/knowledge-points', headers=headers, json=payload)
    assert response.status_code == 201, response.text
    point = response.json()['data']
    attempt = (await client.post('/api/v1/attempts', headers=headers, json=command(selected=[1]))).json()['data']
    path = f"/api/v1/attempts/{attempt['id']}/analyses"
    return client, headers, factory, document, payload, point, path


async def confirm(case, expected=None, links=None):
    client, headers, _, _, _, point, path = case
    return await client.post(path+'/manual', headers=headers, json=dict(primary_tag_code='KNW_TEST',
        expected_current_id=expected, knowledge_links=links if links is not None else [
            {'knowledge_point_id':point['id'], 'reason':'本次忽略让步标记，需要回顾主句与从句关系。'}]))


async def test_knowledge_create_idempotency_permissions_search_and_retire(knowledge_case):
    client, headers, factory, doc, payload, point, _ = knowledge_case
    other = await login(client, 'knowledge_other')
    assert point['selectable'] and point['can_retire'] and point['version'] == 1
    assert point['quote'] == 'although 表示让步。' and point['locator']['paragraph'] == 1
    replay = await client.post('/api/v1/knowledge-points', headers=headers, json=payload)
    assert replay.json()['data'] == point
    assert (await client.post('/api/v1/knowledge-points', headers=headers, json={**payload, 'name':'不同名称'})).status_code == 409
    assert (await client.get('/api/v1/knowledge-points')).status_code == 401
    assert (await client.get('/api/v1/knowledge-points', headers=other)).json()['data'] == []
    assert (await client.get('/api/v1/knowledge-points/'+point['id'], headers=other)).status_code == 404
    assert (await client.post('/api/v1/knowledge-points/'+point['id']+'/retire', headers=other)).status_code == 404
    assert (await client.post('/api/v1/knowledge-points', headers=other, json=payload)).status_code == 404
    foreign_attempt = (await client.post('/api/v1/attempts', headers=other, json=command(selected=[1]))).json()['data']
    foreign_link = await client.post(f"/api/v1/attempts/{foreign_attempt['id']}/analyses/manual", headers=other,
        json={'primary_tag_code':'KNW_TEST', 'expected_current_id':None,
              'knowledge_links':[{'knowledge_point_id':point['id'], 'reason':'不能借本人作答关联他人的私有知识点。'}]})
    assert foreign_link.status_code == 422
    for q, count in [('让步',1), ('核对主句',1), ('%',0), ('_',0), ('没有',0)]:
        assert len((await client.get('/api/v1/knowledge-points', params={'q':q}, headers=headers)).json()['data']) == count
    assert len((await client.get('/api/v1/knowledge-points', params={'document_id':doc['id'],'size':1}, headers=headers)).json()['data']) == 1
    assert (await client.get('/api/v1/knowledge-points?page=2&size=1',headers=headers)).json()['data'] == []
    for _ in range(2):
        assert (await client.post('/api/v1/knowledge-points/'+point['id']+'/retire', headers=headers)).status_code == 204
    assert (await client.get('/api/v1/knowledge-points',headers=headers)).json()['data'] == []
    retired = (await client.post('/api/v1/knowledge-points',headers=headers,json=payload)).json()['data']
    assert not retired['active'] and not retired['selectable']
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(KnowledgePoint)) == 1


async def test_revision_links_are_atomic_and_preserve_fixed_history(knowledge_case):
    client, headers, factory, doc, payload, point, path = knowledge_case
    attempt_before = (await client.get(path.removesuffix('/analyses'),headers=headers)).json()['data']
    response = await confirm(knowledge_case)
    assert response.status_code == 201, response.text
    first = response.json()['data']
    assert first['model_version'] == first['prompt_version'] == 'manual'
    assert first['knowledge_links'][0]['point']['id'] == point['id']
    assert (await confirm(knowledge_case)).status_code == 409
    await client.patch('/api/v1/documents/'+doc['id'],headers=headers,
        json={'title':'新版资料','source_ref':'原创修订','content':'because 表示原因。'})
    historical = (await client.get('/api/v1/knowledge-points/'+point['id'],headers=headers)).json()['data']
    assert historical['version'] == 1 and historical['quote'] == point['quote'] and not historical['selectable']
    assert (await client.get('/api/v1/knowledge-points',headers=headers)).json()['data'] == []
    assert (await client.post('/api/v1/knowledge-points',headers=headers,json={**payload,'request_key':str(uuid4())})).status_code == 404
    assert (await confirm(knowledge_case, first['id'])).status_code == 422
    current = (await client.get(path,headers=headers)).json()['data']['current']
    assert current['id'] == first['id'] and current['is_current']
    second = await confirm(knowledge_case, first['id'], links=[])
    assert second.status_code == 201 and second.json()['data']['knowledge_links'] == []
    history = (await client.get(path,headers=headers)).json()['data']['history']
    assert len(history) == 2 and history[1]['knowledge_links'][0]['point']['quote'] == point['quote']
    assert history[1]['knowledge_links'][0]['point']['version'] == 1
    assert (await client.get(path.removesuffix('/analyses'),headers=headers)).json()['data'] == attempt_before
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(ErrorKnowledge)) == 1
        assert await db.scalar(select(func.count()).select_from(ErrorAnalysis)) == 2


@pytest.mark.parametrize('change', ['delete','withdraw','unready','ownership'])
async def test_source_revocation_redacts_history_and_rejects_new_links(knowledge_case, change):
    client, headers, factory, doc, payload, point, path = knowledge_case
    first = (await confirm(knowledge_case)).json()['data']
    if change == 'delete':
        assert (await client.delete('/api/v1/documents/'+doc['id'],headers=headers)).status_code == 204
    else:
        async with factory() as db:
            if change == 'unready':
                version = await db.get(DocumentVersion, UUID(point['document_version_id']))
                version.parse_status = 'failed'
            else:
                source = await db.get(SourceDocument, UUID(doc['id']))
                if change == 'ownership':
                    source.owner_id = None
                else:
                    source.status = 'withdrawn'
            await db.commit()
    assert (await client.get('/api/v1/knowledge-points/'+point['id'],headers=headers)).status_code == 404
    assert (await client.get('/api/v1/knowledge-points',headers=headers)).json()['data'] == []
    assert (await client.post('/api/v1/knowledge-points',headers=headers,json=payload)).status_code == 404
    assert (await confirm(knowledge_case,first['id'])).status_code == 422
    history = (await client.get(path,headers=headers)).json()['data']
    link = history['current']['knowledge_links'][0]
    assert not link['content_available'] and link['point'] is None and link['reason'] is None
    assert history['current']['id'] == first['id'] and len(history['history']) == 1


async def test_public_scope_requires_published_and_retired_history_remains(knowledge_case):
    client, headers, factory, doc, payload, point, path = knowledge_case
    other = await login(client, 'knw_public_other')
    first = (await confirm(knowledge_case)).json()['data']
    async with factory() as db:
        source = await db.get(SourceDocument, UUID(doc['id']))
        source.visibility = 'public'
        await db.commit()
    assert (await client.get('/api/v1/knowledge-points/'+point['id'],headers=other)).status_code == 404
    async with factory() as db:
        source = await db.get(SourceDocument, UUID(doc['id']))
        source.status = 'published'
        await db.commit()
    public = (await client.get('/api/v1/knowledge-points/'+point['id'],headers=other)).json()['data']
    assert public['quote'] == point['quote'] and not public['can_retire']
    assert (await client.post('/api/v1/knowledge-points',headers=headers,json={**payload,'request_key':str(uuid4())})).status_code == 404
    other_attempt = (await client.post('/api/v1/attempts',headers=other,json=command(selected=[1]))).json()['data']
    attached = await client.post(f"/api/v1/attempts/{other_attempt['id']}/analyses/manual",headers=other,
        json={'primary_tag_code':'KNW_TEST','expected_current_id':None,'knowledge_links':[{'knowledge_point_id':point['id'],'reason':'公开已发布知识点用于本人复盘。'}]})
    assert attached.status_code == 201, attached.text
    await client.post('/api/v1/knowledge-points/'+point['id']+'/retire',headers=headers)
    assert (await confirm(knowledge_case,first['id'])).status_code == 422
    history = (await client.get(path,headers=headers)).json()['data']['current']
    assert history['knowledge_links'][0]['content_available'] and not history['knowledge_links'][0]['point']['active']
    assert (await confirm(knowledge_case,first['id'],links=[])).status_code == 201


@pytest.mark.parametrize('invalid', ['duplicate','unknown','blank','extra','many'])
async def test_invalid_links_create_no_analysis_or_partial_link(knowledge_case, invalid):
    client, headers, factory, _, _, point, _ = knowledge_case
    links = [{'knowledge_point_id':point['id'],'reason':'原创关联依据'}]
    if invalid == 'duplicate': links *= 2
    elif invalid == 'unknown': links[0]['knowledge_point_id'] = str(uuid4())
    elif invalid == 'blank': links[0]['reason'] = ' '
    elif invalid == 'extra': links[0]['user_id'] = str(uuid4())
    else: links = [{'knowledge_point_id':str(uuid4()),'reason':'理由'} for _ in range(6)]
    assert (await confirm(knowledge_case,links=links)).status_code == 422
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(ErrorAnalysis)) == 0
        assert await db.scalar(select(func.count()).select_from(ErrorKnowledge)) == 0


@pytest.mark.parametrize('changes', [{'name':' '},{'description':' '},{'name':'a'*151},
    {'description':'a'*3001},{'user_id':str(uuid4())},{'active':False}])
async def test_invalid_point_input_not_written(knowledge_case, changes):
    client, headers, factory, _, payload, _, _ = knowledge_case
    response = await client.post('/api/v1/knowledge-points',headers=headers,json={**payload,'request_key':str(uuid4()),**changes})
    assert response.status_code == 422
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(KnowledgePoint)) == 1
