from pathlib import Path
from uuid import UUID
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.core.config import get_settings
from app.models.document import SourceDocument,KnowledgeChunk,DocumentVersion
from app.models.user import UserProfile
from app.services.lexical_vectors import vectorize,cosine
from app.services.vector_index_service import VectorIndexService
from test_documents import account,upload

@pytest.fixture
async def vector_case(client,test_engine):
    owner=await account(client,'vector_owner');other=await account(client,'vector_other')
    r=await upload(client,owner,'The garden is calming and peaceful.\n转折关系需要语境证据。');assert r.status_code==201,r.text
    return client,owner,other,r.json()['data'],async_sessionmaker(test_engine,expire_on_commit=False)

def test_feature_vectors_stable_bounded_and_lexical():
    a=vectorize('calming garden');b=vectorize('calm garden')
    assert a==vectorize('CALMING garden') and 0.2<cosine(a,b)<=1
    assert all(0<=int(i)<1024 for i in a)
    assert vectorize('转折关系') and vectorize('the and to')=={}

async def test_vector_retrieval_build_permissions_no_plaintext_cache_and_repair(vector_case):
    c,h,other,doc,f=vector_case
    assert (await c.get('/api/v1/knowledge/retrieval?q=calm')).status_code==401
    r=await c.get('/api/v1/knowledge/retrieval',headers=h,params={'q':'calm','mode':'vector'});assert r.status_code==200,r.text
    data=r.json()['data'];assert data['semantic_embedding'] is False and data['items'][0]['chunk_id']==doc['chunks'][0]['id']
    paths=list(Path(get_settings().storage_dir).rglob('index-hash-ngram-v1.json'));assert len(paths)==1
    path=VectorIndexService(None).path(str(paths[0].relative_to(Path(get_settings().storage_dir))))
    text=path.read_text();assert 'calming' not in text and '转折' not in text and 'Bearer' not in text
    assert (await c.get('/api/v1/knowledge/retrieval?q=calm&mode=vector',headers=other)).json()['data']['items']==[]
    assert (await c.post('/api/v1/documents/'+doc['id']+'/index/rebuild',headers=other)).status_code==404
    path.write_text('{broken',encoding='utf-8')
    r=await c.post('/api/v1/documents/'+doc['id']+'/index/rebuild',headers=h);assert r.status_code==200,r.text
    assert r.json()['data']['index_status']=='ready'
    assert (await c.get('/api/v1/knowledge/retrieval?q=转折&mode=hybrid',headers=h)).json()['data']['items']

async def test_latest_version_and_revocation_and_purge(vector_case):
    c,h,other,doc,f=vector_case
    assert (await c.post('/api/v1/documents/'+doc['id']+'/index/rebuild',headers=h)).status_code==200
    r=await c.patch('/api/v1/documents/'+doc['id'],headers=h,json={'title':'新版','source_ref':'原创','content':'Rocket engines launch spacecraft.'});assert r.status_code==200,r.text
    data=(await c.get('/api/v1/knowledge/retrieval?q=calm&mode=keyword',headers=h)).json()['data'];assert data['items']==[]
    data=(await c.get('/api/v1/knowledge/retrieval?q=rocket&mode=vector',headers=h)).json()['data'];assert data['items'][0]['version']==2
    async with f() as db:
        source=await db.get(SourceDocument,UUID(doc['id']));source.status='withdrawn';await db.commit()
    assert (await c.get('/api/v1/knowledge/retrieval?q=rocket&mode=hybrid',headers=h)).json()['data']['items']==[]
    assert (await c.post('/api/v1/documents/'+doc['id']+'/index/rebuild',headers=h)).status_code==404
    async with f() as db:
        versions=list((await db.scalars(select(DocumentVersion).where(DocumentVersion.document_id==UUID(doc['id'])))).all())
        VectorIndexService(db).purge_files(UUID(doc['id']),versions)
    assert not list(Path(get_settings().storage_dir).rglob('index-hash-ngram-v1.json'))

async def test_index_failure_keeps_keyword_available(vector_case,monkeypatch):
    c,h,_,doc,f=vector_case
    original=Path.write_text
    def blocked(self,*args,**kwargs):
        if 'index-hash-ngram' in self.name:raise PermissionError('simulated read-only index volume')
        return original(self,*args,**kwargs)
    monkeypatch.setattr(Path,'write_text',blocked)
    r=await c.post('/api/v1/documents/'+doc['id']+'/index/rebuild',headers=h);assert r.status_code==503,r.text
    data=(await c.get('/api/v1/knowledge/retrieval?q=garden&mode=hybrid',headers=h)).json()['data']
    assert data['items'] and data['failed_document_ids']==[doc['id']]
    assert (await c.get('/api/v1/knowledge/retrieval?q=garden&mode=keyword',headers=h)).json()['data']['items']
    async with f() as db:assert (await db.get(KnowledgeChunk,UUID(doc['chunks'][0]['id']))).index_status=='failed'

async def test_public_nonnull_owner_requires_published_and_admin_rebuild(vector_case):
    c,h,other,doc,f=vector_case
    async with f() as db:
        source=await db.get(SourceDocument,UUID(doc['id']));source.visibility='public';source.status='draft';source.license_note='原创公开许可';await db.commit()
    assert (await c.get('/api/v1/knowledge/retrieval?q=garden',headers=h)).json()['data']['items']==[]
    assert (await c.post('/api/v1/documents/'+doc['id']+'/index/rebuild',headers=h)).status_code==404
    async with f() as db:
        source=await db.get(SourceDocument,UUID(doc['id']));source.status='published';await db.commit()
    data=(await c.get('/api/v1/knowledge/retrieval?q=garden',headers=other)).json()['data'];assert data['items']
    assert (await c.post('/api/v1/documents/'+doc['id']+'/index/rebuild',headers=h)).status_code==403
    async with f() as db:
        user=await db.scalar(select(UserProfile).where(UserProfile.username=='vector_other'));user.role='admin';await db.commit()
    assert (await c.post('/api/v1/documents/'+doc['id']+'/index/rebuild',headers=other)).status_code==200
