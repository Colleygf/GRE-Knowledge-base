"""Disposable PG only: original schema + migrations 002 onwards required."""
import asyncio,os
import pytest
from sqlalchemy import select,func
from sqlalchemy.ext.asyncio import create_async_engine
from app.models.user import UserProfile
from app.models.management import RuntimeQuotaReservation,RuntimePolicy
from app.services.runtime_policy_service import RuntimePolicyService
from app.core.errors import AppError
from test_management import managers,source,move,publish,vocab,question

@pytest.fixture
async def test_engine(test_engine):
    url=os.environ.get('GRE_MANAGEMENT_TEST_DATABASE_URL')
    if not url:
        yield test_engine;return
    engine=create_async_engine(url,connect_args={'server_settings':{'search_path':'gre,public'}})
    try:yield engine
    finally:await engine.dispose()

@pytest.mark.skipif(not os.environ.get('GRE_MANAGEMENT_TEST_DATABASE_URL'),reason='requires isolated PostgreSQL management database')
async def test_pg_human_workflow_frozen_history_and_durable_concurrent_quota(managers):
    c,h,f,ids=managers
    src=await source(managers);submitted=(await move(managers,src,'submit')).json()['data']
    assert (await move(managers,submitted,'approve')).status_code==403
    a,b=await asyncio.gather(move(managers,submitted,'approve',1),move(managers,submitted,'approve',1))
    assert sorted([a.status_code,b.status_code])==[200,409],(a.text,b.text)
    src=(await move(managers,(a if a.status_code==200 else b).json()['data'],'publish')).json()['data']
    r=await c.post('/api/v1/admin/questions',headers=h[0],json=question(src['id']));assert r.status_code==201,r.text
    q=await publish(managers,r.json()['data'])
    assert q['reviewer_id']==str(ids[1]) and q['reviewed_at']
    for key,value in [('ai_daily_limit',1),('ai_global_daily_limit',1)]:
        r=await c.patch('/api/v1/admin/policies/'+key,headers=h[0],json={'expected_version':0,'value':value});assert r.status_code==200,r.text
    async def attempt(uid,key):
        async with f() as db:
            # Match the outer AI/QA locks; the independent budget transaction must not deadlock.
            await db.scalar(select(UserProfile).where(UserProfile.id==uid).with_for_update())
            try:
                row=await asyncio.wait_for(RuntimePolicyService(db).reserve(uid,'ai',key),5)
                await db.rollback() # Simulate provider failure after reservation.
                return row.id
            except AppError as error:return error.code
    a,b=await asyncio.gather(attempt(ids[2],'first'),attempt(ids[1],'second'))
    assert sum(x=='MODEL_GLOBAL_QUOTA_EXCEEDED' for x in (a,b))==1,(a,b)
    async with f() as db:
        assert await db.scalar(select(func.count()).select_from(RuntimeQuotaReservation))==1
        prior=await db.scalar(select(RuntimeQuotaReservation))
        again=await RuntimePolicyService(db).reserve(prior.user_id,'ai',prior.request_key)
        assert again.id==prior.id
        assert (await db.scalar(select(RuntimePolicy).where(RuntimePolicy.key=='ai_global_daily_limit'))).value==1
