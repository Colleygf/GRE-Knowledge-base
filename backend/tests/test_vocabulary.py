from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.time import utcnow
from app.demo_vocabulary import vocabulary_id
from app.models.document import DocumentVersion, SourceDocument
from app.models.vocabulary import UserVocabulary, VocabularyEntry, VocabularyRelation
from app.services.vocabulary_seed import seed_vocabulary
from test_practice import login


@pytest.fixture
async def vocabulary(client, test_engine):
    factory = async_sessionmaker(test_engine, expire_on_commit=False)
    async with factory() as db:
        assert await seed_vocabulary(db) == 9
        assert await seed_vocabulary(db) == 0
    return client, await login(client, 'vocab_student'), factory


def path(key='light.weight'):
    return '/api/v1/vocabulary/' + str(vocabulary_id(key))


async def state(client, headers, key='light.weight', **payload):
    return await client.patch(path(key)+'/state', headers=headers, json=payload)


async def test_catalog_senses_relations_and_literal_search(vocabulary):
    client, headers, _ = vocabulary
    assert (await client.get('/api/v1/vocabulary')).status_code == 401
    rows = (await client.get('/api/v1/vocabulary', headers=headers)).json()['data']
    assert len(rows) == 9 and all(not item['bookmarked'] and item['mastery'] == 'learning' for item in rows)
    light = (await client.get(path(), headers=headers)).json()['data']
    assert len(light['senses']) == 2 and light['relations'][0]['type'] == 'antonym'
    heavy = (await client.get(path('heavy.weight'), headers=headers)).json()['data']
    assert heavy['relations'][0]['entry']['id'] == str(vocabulary_id('light.weight'))
    for key, kind in [('brief.concise', 'synonym'), ('stationery.materials', 'confusable')]:
        assert (await client.get(path(key), headers=headers)).json()['data']['relations'][0]['type'] == kind
    for query, count in [('LIGHT', 2), ('批准', 1), ('%', 0), ('_', 0), ('missingword', 0)]:
        response = await client.get('/api/v1/vocabulary', params={'q':query}, headers=headers)
        assert len(response.json()['data']) == count
    page1 = (await client.get('/api/v1/vocabulary?size=2&page=1', headers=headers)).json()['data']
    page2 = (await client.get('/api/v1/vocabulary?size=2&page=2', headers=headers)).json()['data']
    assert len(page1) == len(page2) == 2 and {x['id'] for x in page1}.isdisjoint(x['id'] for x in page2)


async def test_personal_state_isolation_idempotency_and_partial_patch(vocabulary):
    client, headers, factory = vocabulary
    other = await login(client, 'vocab_other')
    for _ in range(2):
        result = await state(client, headers, bookmarked=True, mastery='mastered')
        assert result.status_code == 200 and result.json()['data']['bookmarked']
    assert not (await client.get(path(), headers=other)).json()['data']['bookmarked']
    assert (await client.get('/api/v1/vocabulary?bookmarked=true', headers=other)).json()['data'] == []
    assert len((await client.get('/api/v1/vocabulary?mastery=mastered', headers=headers)).json()['data']) == 1
    assert len((await client.get('/api/v1/vocabulary?mastery=learning', headers=headers)).json()['data']) == 8
    result = (await state(client, headers, bookmarked=False)).json()['data']
    assert not result['bookmarked'] and result['mastery'] == 'mastered'
    await state(client, headers, mastery='learning')
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(UserVocabulary)) == 1


@pytest.mark.parametrize('payload', [{}, {'bookmarked':None}, {'mastery':None}, {'mastery':'bad'},
    {'bookmarked':'true'}, {'bookmarked':1}, {'user_id':str(uuid4()), 'bookmarked':True}])
async def test_invalid_state_not_written(vocabulary, payload):
    client, headers, factory = vocabulary
    assert (await client.patch(path()+'/state', headers=headers, json=payload)).status_code == 422
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(UserVocabulary)) == 0


@pytest.mark.parametrize('field,value', [('status','withdrawn'), ('status','deleted'), ('visibility','private')])
async def test_source_revocation_hides_saved_and_blocks_write(vocabulary, field, value):
    client, headers, factory = vocabulary
    await state(client, headers, bookmarked=True, mastery='mastered')
    async with factory() as db:
        source = await db.get(SourceDocument, vocabulary_id('source'))
        setattr(source, field, value)
        await db.commit()
    for suffix in ['', '?bookmarked=true', '?mastery=mastered']:
        assert (await client.get('/api/v1/vocabulary'+suffix, headers=headers)).json()['data'] == []
    assert (await client.get(path(), headers=headers)).status_code == 404
    assert (await state(client, headers, bookmarked=False)).status_code == 404
    async with factory() as db:
        saved = await db.scalar(select(UserVocabulary))
        assert saved.bookmarked and saved.mastery == 'mastered'


async def test_hidden_entries_and_relations_not_leaked(vocabulary):
    client, headers, factory = vocabulary
    async with factory() as db:
        heavy = await db.get(VocabularyEntry, vocabulary_id('heavy.weight'))
        heavy.review_status = 'withdrawn'
        private = SourceDocument(title='Secret', source_ref='Secret', visibility='private', status='published')
        db.add(private)
        await db.flush()
        version = DocumentVersion(document_id=private.id, version=1, format='txt', parse_status='ready', file_hash='x', storage_key='unused')
        db.add(version)
        await db.flush()
        hidden = VocabularyEntry(document_version_id=version.id, lemma='SECRET', part_of_speech='noun',
            sense_key='secret', definition='do not leak', review_status='approved', reviewer_id=heavy.reviewer_id, reviewed_at=utcnow())
        db.add(hidden)
        await db.flush()
        hidden_id = hidden.id
        db.add(VocabularyRelation(from_entry_id=vocabulary_id('light.weight'), to_entry_id=hidden.id, relation_type='confusable'))
        await db.commit()
    assert (await client.get('/api/v1/vocabulary/'+str(hidden_id), headers=headers)).status_code == 404
    result = (await client.get(path(), headers=headers)).json()['data']
    assert result['relations'] == []
    assert (await client.get(path('heavy.weight'), headers=headers)).status_code == 404
    assert (await client.get('/api/v1/vocabulary/'+str(uuid4()), headers=headers)).status_code == 404
    assert (await client.get('/api/v1/vocabulary?mastery=invalid', headers=headers)).status_code == 422


async def test_new_version_does_not_inherit_progress_and_seed_never_overwrites(vocabulary):
    client, headers, factory = vocabulary
    await state(client, headers, bookmarked=True, mastery='mastered')
    async with factory() as db:
        old = await db.get(VocabularyEntry, vocabulary_id('light.weight'))
        version = DocumentVersion(document_id=vocabulary_id('source'), version=2, format='txt', parse_status='ready',
                                  file_hash='v2', storage_key='unused')
        db.add(version)
        await db.flush()
        revised = VocabularyEntry(document_version_id=version.id, lemma='light', part_of_speech='adjective',
            sense_key=old.sense_key, definition='新版释义', review_status='approved', reviewer_id=old.reviewer_id, reviewed_at=utcnow())
        db.add(revised)
        await db.flush()
        revised_id = revised.id
        old.definition = '保留已有修订'
        await db.commit()
        assert await seed_vocabulary(db) == 0
    catalog = (await client.get('/api/v1/vocabulary', headers=headers)).json()['data']
    assert len(catalog) == 1 and catalog[0]['id'] == str(revised_id)
    assert not catalog[0]['bookmarked'] and catalog[0]['mastery'] == 'learning'
    learning = (await client.get('/api/v1/vocabulary?mastery=learning', headers=headers)).json()['data']
    assert len(learning) == 1 and learning[0]['id'] == str(revised_id)
    saved = (await client.get('/api/v1/vocabulary?bookmarked=true', headers=headers)).json()['data']
    assert len(saved) == 1 and saved[0]['definition'] == '保留已有修订'
    old = (await client.get(path(), headers=headers)).json()['data']
    assert old['historical'] and old['mastery'] == 'mastered'
    assert (await state(client, headers, bookmarked=False)).status_code == 200
