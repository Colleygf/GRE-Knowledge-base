from uuid import uuid4
import pytest
from sqlalchemy import select,func
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.models.user import UserProfile
from app.models.management import AuditEvent,RuntimeQuotaReservation
from app.services.audit_service import record_audit
from app.services.runtime_policy_service import RuntimePolicyService
from app.core.errors import AppError
from test_practice import login
@pytest.fixture
async def managers(client,test_engine):
    names=['adm_author','adm_reviewer','adm_student'];headers=[await login(client,n) for n in names]
    factory=async_sessionmaker(test_engine,expire_on_commit=False)
    async with factory() as db:
        users=[]
        for name,role in zip(names,['admin','reviewer','learner']):
            u=await db.scalar(select(UserProfile).where(UserProfile.username==name));u.role=role;users.append(u.id)
        await db.commit()
    return client,headers,factory,users
async def source(m):
    c,h,_,_=m
    r=await c.post('/api/v1/admin/sources',headers=h[0],json={'title':'原创许可样例','source_ref':'项目组原创','license_note':'授予本项目公开教学使用许可','text':'The quiet garden is calm.\nCalm describes a peaceful state.'})
    assert r.status_code==201,r.text
    return r.json()['data']
async def move(m,row,action,who=0,note=''):
    c,h,_,_=m
    return await c.post(f"/api/v1/admin/content/{row['kind']}/{row['id']}/{action}",headers=h[who],json={'expected_revision':row['revision'],'note':note})
async def publish(m,row):
    for action,who in [('submit',0),('approve',1),('publish',0)]:
        r=await move(m,row,action,who);assert r.status_code==200,r.text;row=r.json()['data']
    return row

def vocab(version):return dict(document_version_id=version,lemma='calm',part_of_speech='adjective',sense_key='calm.adj',definition='peaceful and quiet',explanation='平静、安宁',example='The garden is calm.',relations=[])
def question(version):return dict(document_version_id=version,title='原创TC',type='TC',stem='The garden was ___, with no sound.',options=[['calm','noisy','crowded']],answer_key=[0],explanation='No sound supports calm.',knowledge_point_ids=[])
async def test_authorization_license_and_public_only(managers):
    c,h,_,_=managers
    assert (await c.get('/api/v1/admin/me')).status_code==401
    assert (await c.get('/api/v1/admin/me',headers=h[2])).status_code==403
    assert (await c.get('/api/v1/admin/users',headers=h[1])).status_code==403
    assert (await c.post('/api/v1/admin/sources',headers=h[0],json={'title':'x','source_ref':'original','license_note':' ','text':'text'})).status_code==422
    assert (await c.post('/api/v1/admin/vocabulary',headers=h[0],json=vocab(str(uuid4())))).status_code==422
    assert (await c.get('/api/v1/admin/content/source',headers=h[0])).json()['data']==[]
async def test_human_workflow_and_immutable_versions(managers):
    c,h,f,_=managers;src=await source(managers)
    submitted=(await move(managers,src,'submit')).json()['data']
    assert (await move(managers,submitted,'approve')).status_code==403
    assert (await move(managers,submitted,'publish')).status_code==409
    returned=(await move(managers,submitted,'reject',1,'补充说明')).json()['data'];src=await publish(managers,returned)
    payload=vocab(src['id']);r=await c.post('/api/v1/admin/vocabulary',headers=h[0],json=payload);assert r.status_code==201,r.text
    entry=r.json()['data'];assert (await c.get('/api/v1/vocabulary',headers=h[2])).json()['data']==[]
    entry=(await move(managers,entry,'submit')).json()['data']
    assert (await c.patch('/api/v1/admin/content/vocabulary/'+entry['id'],headers=h[0],json=payload)).status_code==409
    approved=(await move(managers,entry,'approve',1)).json()['data'];assert (await c.get('/api/v1/vocabulary',headers=h[2])).json()['data']==[]
    entry=(await move(managers,approved,'publish')).json()['data'];assert len((await c.get('/api/v1/vocabulary',headers=h[2])).json()['data'])==1
    assert (await move(managers,approved,'publish')).status_code==409
    assert (await move(managers,entry,'withdraw')).status_code==200
    assert (await c.get('/api/v1/vocabulary',headers=h[2])).json()['data']==[]
    async with f() as db:assert await db.scalar(select(func.count()).select_from(AuditEvent))>=10
async def test_questions_knowledge_and_new_source_version(managers):
    c,h,_,_=managers;src=await publish(managers,await source(managers))
    r=await c.post('/api/v1/admin/knowledge',headers=h[0],json={'chunk_id':src['chunks'][0]['id'],'name':'语境','description':'Use no sound to infer calm.'});assert r.status_code==201,r.text
    payload=question(src['id']);payload['knowledge_point_ids']=[r.json()['data']['id']]
    assert (await c.post('/api/v1/admin/questions',headers=h[0],json={**payload,'answer_key':[5]})).status_code==409
    r=await c.post('/api/v1/admin/questions',headers=h[0],json=payload);assert r.status_code==201,r.text
    q=await publish(managers,r.json()['data']);assert q['knowledge_point_ids']==payload['knowledge_point_ids']
    listed=await c.get('/api/v1/questions',headers=h[2]);assert listed.status_code==200,listed.text
    assert 'answer_key' not in str(listed.json()['data'])
    payload.update(question_id=q['question_id'],stem='New version ___.')
    revised=await c.post('/api/v1/admin/questions',headers=h[0],json=payload);assert revised.status_code==201,revised.text
    assert revised.json()['data']['version']==2 and revised.json()['data']['id']!=q['id']
    old=(await c.get('/api/v1/admin/content/question/'+q['id'],headers=h[0])).json()['data'];assert old['stem']!=payload['stem']
    new=await c.post(f"/api/v1/admin/sources/{src['document_id']}/versions",headers=h[0],json={'text':'Unpublished body.'});assert new.status_code==201 and new.json()['data']['parse_status']=='pending'
async def test_roles_parameters_and_redaction(managers):
    c,h,f,ids=managers
    assert (await c.patch('/api/v1/admin/users/'+str(ids[0]),headers=h[0],json={'role':'learner','status':'active'})).status_code==409
    assert (await c.patch('/api/v1/admin/users/'+str(ids[2]),headers=h[0],json={'role':'reviewer','status':'active'})).status_code==200
    assert (await c.get('/api/v1/auth/me',headers=h[2])).status_code==401
    assert (await c.get('/api/v1/admin/policies',headers=h[1])).status_code==403
    model=(await c.get('/api/v1/admin/policies',headers=h[0])).json()['data']['model'];assert set(model)=={'provider','model','key_configured','timeout_seconds','max_tokens'}
    for value in [[1,3,3],[2,3],['1',3],[1,0],[1,500],[True,3]]:
        assert (await c.patch('/api/v1/admin/policies/review_intervals',headers=h[0],json={'expected_version':0,'value':value})).status_code==422
    assert (await c.patch('/api/v1/admin/policies/review_intervals',headers=h[0],json={'expected_version':0,'value':[1,4,9]})).status_code==200
    assert (await c.patch('/api/v1/admin/policies/review_intervals',headers=h[0],json={'expected_version':0,'value':[1,2]})).status_code==409
    async with f() as db:assert await RuntimePolicyService(db).get('review_intervals')==[1,4,9]
async def test_quota_limits_and_metadata_audit(managers):
    c,h,f,ids=managers
    for key in ['ai_daily_limit','ai_global_daily_limit']:
        assert (await c.patch('/api/v1/admin/policies/'+key,headers=h[0],json={'expected_version':0,'value':1})).status_code==200
    async with f() as db:
        service=RuntimePolicyService(db);first=await service.reserve(ids[2],'ai','same');again=await service.reserve(ids[2],'ai','same');assert first.id==again.id
        with pytest.raises(AppError) as error:await service.reserve(ids[1],'ai','other')
        assert error.value.status_code==429
        await db.commit()
        with pytest.raises(ValueError):record_audit(db,ids[0],'test',{}, {'password':'secret'},'test')
    assert (await c.patch('/api/v1/admin/policies/ai_enabled',headers=h[0],json={'expected_version':0,'value':False})).status_code==200
    async with f() as db:
        with pytest.raises(AppError) as error:await RuntimePolicyService(db).reserve(ids[2],'ai','new')
        assert error.value.code=='MODEL_DISABLED'
async def test_tag_disable_keeps_history(managers):
    c,h,_,_=managers
    r=await c.post('/api/v1/admin/tags',headers=h[0],json={'code':'CUSTOM','name':'新错因'});assert r.status_code==201
    tid=r.json()['data']['id'];assert (await c.patch('/api/v1/admin/tags/'+tid,headers=h[0],json={'active':False})).status_code==200
    tags=(await c.get('/api/v1/admin/tags',headers=h[0])).json()['data'];assert tags[0]['id']==tid and tags[0]['active'] is False
    assert (await c.get('/api/v1/admin/audit',headers=h[1])).status_code==403
    assert len((await c.get('/api/v1/admin/audit',headers=h[0])).json()['data'])>=2


async def test_withdraw_resubmit_reject_never_allows_history_edit(managers):
    c,h,_,_=managers;src=await publish(managers,await source(managers));payload=vocab(src['id'])
    entry=await publish(managers,(await c.post('/api/v1/admin/vocabulary',headers=h[0],json=payload)).json()['data'])
    entry=(await move(managers,entry,'withdraw')).json()['data']
    entry=(await move(managers,entry,'submit')).json()['data']
    entry=(await move(managers,entry,'reject',1,'保持旧版，不应修改')).json()['data']
    assert (await c.patch('/api/v1/admin/content/vocabulary/'+entry['id'],headers=h[0],json={**payload,'definition':'changed'})).status_code==409
    entry=await publish(managers,entry)
    assert entry['definition']==payload['definition']

async def test_multiple_senses_relations_and_source_revocation(managers):
    c,h,_,_=managers;src=await publish(managers,await source(managers));p=vocab(src['id'])
    a=await publish(managers,(await c.post('/api/v1/admin/vocabulary',headers=h[0],json=p)).json()['data'])
    p.update(sense_key='calm.verb',part_of_speech='verb',definition='make peaceful',relations=[{'entry_id':a['id'],'type':'confusable'}])
    b=await publish(managers,(await c.post('/api/v1/admin/vocabulary',headers=h[0],json=p)).json()['data'])
    details=(await c.get('/api/v1/vocabulary/'+a['id'],headers=h[2])).json()['data']
    assert len(details['senses'])==2 and details['relations'][0]['entry']['id']==b['id']
    assert (await move(managers,src,'withdraw')).status_code==200
    assert (await c.get('/api/v1/vocabulary/'+a['id'],headers=h[2])).status_code==404
    assert (await c.post('/api/v1/admin/vocabulary',headers=h[0],json={**p,'sense_key':'new'})).status_code==422

async def test_model_config_validation_probe_and_audit_filters(managers,monkeypatch):
    from pydantic import SecretStr
    from app.core.config import get_settings
    c,h,_,ids=managers
    monkeypatch.setattr(get_settings(),'deepseek_api_key',SecretStr(''))
    for key,value in [('deepseek_timeout_seconds',31),('deepseek_model','https://not-a-model'),('deepseek_max_tokens',1),('ai_daily_limit',True)]:
        assert (await c.patch('/api/v1/admin/policies/'+key,headers=h[0],json={'expected_version':0,'value':value})).status_code==422
    r=await c.patch('/api/v1/admin/policies/deepseek_timeout_seconds',headers=h[0],json={'expected_version':0,'value':30});assert r.status_code==200
    r=await c.post('/api/v1/admin/model/test',headers=h[0],json={});assert r.status_code==200,r.text
    result=r.json()['data'];assert result['status']=='degraded' and result['code']=='AI_NOT_CONFIGURED'
    rows=(await c.get('/api/v1/admin/audit',headers=h[0],params={'actor_id':str(ids[0]),'event_type':'model.test'})).json()['data']
    assert len(rows)==1 and rows[0]['summary']['status']=='degraded'

async def test_bootstrap_first_admin_never_promotes_existing(client,test_engine,monkeypatch):
    from app.cli import bootstrap_admin
    from sqlalchemy.ext.asyncio import async_sessionmaker
    factory=async_sessionmaker(test_engine,expire_on_commit=False)
    monkeypatch.setattr(bootstrap_admin,'SessionLocal',factory)
    await login(client,'existing_student')
    with pytest.raises(ValueError,match='用户名已存在'):await bootstrap_admin.bootstrap('existing_student','existing','safe-test-long-password')
    uid=await bootstrap_admin.bootstrap('first_admin','管理员','safe-test-long-password')
    with pytest.raises(ValueError,match='已有管理员'):await bootstrap_admin.bootstrap('second_admin','管理员二','safe-test-long-password')
    async with factory() as db:
        assert (await db.get(UserProfile,uid)).role=='admin'
        assert (await db.scalar(select(UserProfile).where(UserProfile.username=='existing_student'))).role=='learner'

async def test_returned_source_draft_can_be_corrected_but_published_source_cannot(managers):
    c,h,_,_=managers;src=await source(managers)
    submitted=(await move(managers,src,'submit')).json()['data'];returned=(await move(managers,submitted,'reject',1,'补充许可')).json()['data']
    payload={'title':'补充来源','source_ref':'项目组原创修订','license_note':'原作者书面授权项目公开教学使用','text':'Corrected source text.'}
    r=await c.patch('/api/v1/admin/content/source/'+src['id'],headers=h[0],json=payload);assert r.status_code==200,r.text
    assert r.json()['data']['state']=='draft' and r.json()['data']['chunks'][0]['content']==payload['text']
    published=await publish(managers,r.json()['data'])
    assert (await c.patch('/api/v1/admin/content/source/'+src['id'],headers=h[0],json=payload)).status_code==409

async def test_source_metadata_cannot_rewrite_another_version_under_review(managers):
    c,h,_,_=managers;src=await source(managers)
    submitted=(await move(managers,src,'submit')).json()['data']
    r=await c.post('/api/v1/admin/sources/'+src['document_id']+'/versions',headers=h[0],json={'text':'Second pending draft.'});assert r.status_code==201,r.text
    second=r.json()['data'];payload={'title':'tampered','source_ref':src['source_ref'],'license_note':src['license_note'],'text':'Second corrected draft.'}
    assert (await c.patch('/api/v1/admin/content/source/'+second['id'],headers=h[0],json=payload)).status_code==409
    payload['title']=src['title']
    assert (await c.patch('/api/v1/admin/content/source/'+second['id'],headers=h[0],json=payload)).status_code==200
    original=(await c.get('/api/v1/admin/content/source/'+src['id'],headers=h[0])).json()['data'];assert original['title']==src['title'] and original['state']=='submitted'
