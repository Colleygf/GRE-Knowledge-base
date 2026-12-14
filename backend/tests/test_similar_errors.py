from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.models.error_analysis import ErrorAnalysis, ErrorTag
from app.models.practice import AttemptRecord
from test_knowledge_points import knowledge_case, confirm
from test_practice import command, login, practice


async def manual(client, headers, primary, secondary=None, comment='忽略了转折关系，需要结合上下文核对。', links=None):
    attempt = (await client.post('/api/v1/attempts', headers=headers, json=command(selected=[1]))).json()['data']
    response = await client.post(f"/api/v1/attempts/{attempt['id']}/analyses/manual", headers=headers,
        json={'primary_tag_code': primary, 'secondary_tag_codes': secondary or [], 'comment': comment,
              'knowledge_links': links or [], 'expected_current_id': None})
    assert response.status_code == 201, response.text
    return response.json()['data']


async def test_similar_explainable_label_gate_ranking_pagination_and_isolation(practice):
    client, headers, factory = practice
    async with factory() as db:
        db.add_all([ErrorTag(code=code, name=name) for code, name in
            [('SA', '共同主因测试'), ('SB', '次因测试'), ('SC', '词面相同不同因')]])
        await db.commit()
    source = await manual(client, headers, 'SA')
    # Same problem stem and identical manual wording are insufficient without a shared confirmed tag.
    lexical_only = await manual(client, headers, 'SC')
    secondary_match = await manual(client, headers, 'SB', ['SA'])
    primary_match = await manual(client, headers, 'SA', comment='未留意标记，需要重新阅读。')
    other = await login(client, 'similar_other')
    foreign = await manual(client, other, 'SA')
    path = f"/api/v1/error-analyses/{source['id']}/similar"
    response = await client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()['data']
    assert data['total'] == 2
    assert [item['analysis_id'] for item in data['items']] == [primary_match['id'], secondary_match['id']]
    assert data['items'][0]['same_primary'] and not data['items'][1]['same_primary']
    assert data['items'][1]['same_manual_explanation']
    assert data['items'][0]['shared_tags'][0]['code'] == 'SA'
    assert lexical_only['id'] not in str(data) and foreign['id'] not in str(data)
    assert 'stem' not in str(data) and 'answer_key' not in str(data)
    page2 = (await client.get(path+'?page=2&size=1', headers=headers)).json()['data']
    assert len(page2['items']) == 1 and page2['items'][0]['analysis_id'] == secondary_match['id']
    assert (await client.get(path+'?page=3&size=1', headers=headers)).json()['data']['items'] == []
    assert (await client.get(path, headers=other)).status_code == 404
    assert (await client.get(path)).status_code == 401
    assert (await client.get(f'/api/v1/error-analyses/{uuid4()}/similar', headers=headers)).status_code == 404
    for query in ['size=21', 'page=0', 'size=0']:
        assert (await client.get(path+'?'+query, headers=headers)).status_code == 422
    async with factory() as db:
        before = await db.get(AttemptRecord, UUID(secondary_match['attempt_id']))
        after = await db.get(AttemptRecord, UUID(primary_match['attempt_id']))
        before.created_at = datetime(2026, 12, 12, 15, 59, 59, tzinfo=UTC)
        after.created_at = datetime(2026, 12, 12, 16, tzinfo=UTC)
        await db.commit()
    filtered = await client.get(path + '?start_date=2026-12-13&end_date=2026-12-13', headers=headers)
    assert [item['analysis_id'] for item in filtered.json()['data']['items']] == [primary_match['id']]
    assert (await client.get(path + '?start_date=2026-12-14&end_date=2026-12-13', headers=headers)).status_code == 422


async def test_similar_stale_source_pending_and_revised_candidate(practice):
    client, headers, factory = practice
    async with factory() as db:
        db.add_all([ErrorTag(code='ST1', name='修订测试一'), ErrorTag(code='ST2', name='修订测试二')])
        await db.commit()
    source = await manual(client, headers, 'ST1')
    candidate = await manual(client, headers, 'ST1')
    candidate_path = f"/api/v1/attempts/{candidate['attempt_id']}/analyses/manual"
    revised = await client.post(candidate_path, headers=headers,
        json={'primary_tag_code': 'ST2', 'expected_current_id': candidate['id']})
    assert revised.status_code == 201
    source_path = f"/api/v1/error-analyses/{source['id']}/similar"
    assert (await client.get(source_path, headers=headers)).json()['data']['total'] == 0
    await client.post(f"/api/v1/attempts/{source['attempt_id']}/analyses/manual", headers=headers,
        json={'primary_tag_code': 'ST2', 'expected_current_id': source['id']})
    assert (await client.get(source_path, headers=headers)).status_code == 409
    async with factory() as db:
        existing = await db.get(ErrorAnalysis, UUID(candidate['id']))
        pending = ErrorAnalysis(user_id=existing.user_id, attempt_id=existing.attempt_id, version=3,
            status='pending', is_current=False, model_version='test', prompt_version='test')
        db.add(pending); await db.commit(); pending_id = pending.id
    assert (await client.get(f'/api/v1/error-analyses/{pending_id}/similar', headers=headers)).status_code == 422


async def test_similar_knowledge_deleted_hides_name_and_association_reason(knowledge_case):
    client, headers, _, doc, _, point, _ = knowledge_case
    source = (await confirm(knowledge_case)).json()['data']
    candidate = await manual(client, headers, 'KNW_TEST', links=[{
        'knowledge_point_id': point['id'], 'reason': '私密关联说明不得作为检索结果泄露。'}])
    path = f"/api/v1/error-analyses/{source['id']}/similar"
    response = (await client.get(path, headers=headers)).json()['data']
    assert response['items'][0]['shared_knowledge_points'] == [{'id': point['id'], 'name': point['name']}]
    assert '私密关联说明' not in str(response)
    deleted = await client.delete('/api/v1/documents/'+doc['id'], headers=headers)
    assert deleted.status_code == 204, deleted.text
    after = (await client.get(path, headers=headers)).json()['data']
    assert after['items'][0]['analysis_id'] == candidate['id']
    assert after['items'][0]['shared_knowledge_points'] == []
    assert point['name'] not in str(after) and '私密关联说明' not in str(after)
