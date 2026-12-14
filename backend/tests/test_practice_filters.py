from uuid import UUID, uuid4

from app.demo_questions import demo_id
from app.models.document import KnowledgeChunk, SourceDocument
from app.models.knowledge import KnowledgePoint
from app.models.management import QuestionKnowledge
from app.models.practice import QuestionVersion
from test_knowledge_points import knowledge_case
from test_practice import login, practice


async def test_practice_difficulty_quantity_and_public_knowledge_filter(practice):
    client, headers, factory = practice
    async with factory() as db:
        first = await db.get(QuestionVersion, demo_id('TC01:1'))
        second = await db.get(QuestionVersion, demo_id('TC02:1'))
        first.difficulty = 2
        second.difficulty = 4
        chunk = KnowledgeChunk(document_version_id=first.document_version_id,
            content='原创语法知识点。', locator={'paragraph': 1}, index_status='ready')
        db.add(chunk); await db.flush()
        point = KnowledgePoint(chunk_id=chunk.id, name='原创练习知识点', description='用于验证题目元数据筛选。')
        db.add(point); await db.flush()
        db.add(QuestionKnowledge(question_version_id=first.id, knowledge_point_id=point.id))
        await db.commit(); point_id = point.id
    response = await client.get(f'/api/v1/questions?difficulty=2&knowledge_point_id={point_id}&type=TC&size=5', headers=headers)
    assert response.status_code == 200, response.text
    rows = response.json()['data']
    assert len(rows) == 1 and rows[0]['difficulty'] == 2
    assert rows[0]['question_version_id'] == str(demo_id('TC01:1'))
    assert not {'answer_key', 'explanation', 'correct_answers'} & rows[0].keys()
    assert (await client.get(f'/api/v1/questions?difficulty=4&knowledge_point_id={point_id}', headers=headers)).json()['data'] == []
    assert len((await client.get('/api/v1/questions?size=5', headers=headers)).json()['data']) == 5
    unclassified = (await client.get('/api/v1/questions?difficulty=3', headers=headers)).json()['data']
    assert unclassified == []
    for query in ['difficulty=0', 'difficulty=6', 'difficulty=2.5', 'knowledge_point_id=not-uuid', 'size=101']:
        assert (await client.get('/api/v1/questions?'+query, headers=headers)).status_code == 422
    assert (await client.get(f'/api/v1/questions?knowledge_point_id={uuid4()}', headers=headers)).status_code == 404
    # Version 2 does not inherit Version 1's classification or knowledge relation.
    async with factory() as db:
        first = await db.get(QuestionVersion, demo_id('TC01:1'))
        db.add(QuestionVersion(question_id=first.question_id, version=2,
            document_version_id=first.document_version_id, type=first.type, stem=first.stem,
            options=first.options, answer_key=first.answer_key, explanation=first.explanation,
            review_status='approved', reviewer_id=first.reviewer_id, reviewed_at=first.reviewed_at))
        await db.commit()
    assert (await client.get(f'/api/v1/questions?knowledge_point_id={point_id}', headers=headers)).json()['data'] == []
    async with factory() as db:
        source = await db.get(SourceDocument, demo_id('source')); source.status = 'withdrawn'
        await db.commit()
    assert (await client.get(f'/api/v1/questions?knowledge_point_id={point_id}', headers=headers)).status_code == 404


async def test_practice_filter_rejects_foreign_private_or_retired_knowledge(knowledge_case):
    client, headers, _, document, _, point, _ = knowledge_case
    other = await login(client, 'filter_other')
    path = '/api/v1/questions?knowledge_point_id='+point['id']
    assert (await client.get(path, headers=headers)).json()['data'] == []
    assert (await client.get(path, headers=other)).status_code == 404
    assert (await client.get(path)).status_code == 401
    await client.post('/api/v1/knowledge-points/'+point['id']+'/retire', headers=headers)
    assert (await client.get(path, headers=headers)).status_code == 404
