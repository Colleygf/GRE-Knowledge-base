import asyncio,os
from uuid import UUID
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine
from app.models.document import SourceDocument,KnowledgeChunk
from test_vector_index import vector_case
@pytest.fixture
async def test_engine(test_engine):
    url=os.environ.get('GRE_VECTOR_TEST_DATABASE_URL')
    if not url:
        yield test_engine;return
    engine=create_async_engine(url,connect_args={'server_settings':{'search_path':'gre,public'}})
    try:yield engine
    finally:await engine.dispose()
@pytest.mark.skipif(not os.environ.get('GRE_VECTOR_TEST_DATABASE_URL'),reason='requires isolated PostgreSQL lexical-index database')
async def test_pg_concurrent_rebuild_jsonb_and_withdraw_fencing(vector_case):
    c,h,_,doc,f=vector_case;path='/api/v1/documents/'+doc['id']+'/index/rebuild'
    a,b=await asyncio.gather(c.post(path,headers=h),c.post(path,headers=h))
    assert a.status_code==b.status_code==200,(a.text,b.text)
    async with f() as db:
        chunks=list((await db.scalars(select(KnowledgeChunk))).all())
        assert len(chunks)==2 and all(row.index_status=='ready' and row.embedding_version=='hash-ngram-v1-1024' and row.vector_key for row in chunks)
    async with f() as db:
        source=await db.scalar(select(SourceDocument).where(SourceDocument.id==UUID(doc['id'])).with_for_update())
        source.status='withdrawn';await db.flush()
        pending=asyncio.create_task(c.get('/api/v1/knowledge/retrieval?q=garden&mode=hybrid',headers=h))
        await asyncio.sleep(0.15);assert not pending.done()
        await db.commit()
    result=await asyncio.wait_for(pending,5)
    assert result.status_code==200 and result.json()['data']['items']==[],result.text
    assert (await c.post(path,headers=h)).status_code==404
