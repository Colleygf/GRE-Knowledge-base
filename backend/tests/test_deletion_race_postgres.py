"""A request authenticated before revocation must re-check after the user lock."""
import asyncio
import os
from uuid import uuid4
import pytest
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.main import app
from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import UserProfile
from app.models.document import SourceDocument
from app.models.qa import QARecord
from app.models.vocabulary import UserVocabulary

URL = os.environ.get('GRE_DELETION_RACE_TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not URL, reason='Dedicated PostgreSQL stale-auth deletion race database required')

async def test_pg_stale_authenticated_requests_cannot_revive_deleted_account(tmp_path, monkeypatch):
    assert URL and '_test_' in URL
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), 'storage_dir', str(tmp_path / 'documents'))
    engine = create_async_engine(URL, connect_args={'server_settings': {'search_path':'gre,public'}})
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async def db_override():
        async with factory() as db:
            yield db
    app.dependency_overrides[get_db] = db_override
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            for action in ('qa','vocabulary','document','profile'):
                uid = uuid4()
                async with factory() as db:
                    db.add(UserProfile(id=uid,username='race_'+uuid4().hex[:12],password_hash='test-only-hash',display_name='旧昵称'))
                    await db.commit()
                authenticated, proceed = asyncio.Event(), asyncio.Event()
                async def old_auth(db=Depends(get_db)):
                    stale = await db.get(UserProfile,uid)
                    assert stale.status == 'active'
                    authenticated.set()
                    await proceed.wait()
                    return stale
                app.dependency_overrides[get_current_user] = old_auth
                if action == 'qa':
                    request = client.post('/api/v1/qa',json={'question':'how to read contrast','document_ids':[str(uuid4())],'request_key':str(uuid4())})
                elif action == 'vocabulary':
                    request = client.patch('/api/v1/vocabulary/'+str(uuid4())+'/state',json={'bookmarked':True})
                elif action == 'document':
                    request = client.post('/api/v1/documents',data={'title':'不可复活资料','source_ref':'原创'},files={'file':('note.txt',b'cannot revive body','text/plain')})
                else:
                    request = client.patch('/api/v1/profile',json={'display_name':'不可复活昵称'})
                pending = asyncio.create_task(request)
                await asyncio.wait_for(authenticated.wait(),5)
                async with factory() as deletion:
                    user = await deletion.scalar(select(UserProfile).where(UserProfile.id==uid).with_for_update())
                    user.status='deleted'; user.display_name='已删除用户'; user.password_hash='!'
                    await deletion.flush()
                    proceed.set()
                    await asyncio.sleep(0.15)
                    assert not pending.done(), action
                    await deletion.commit()
                response = await asyncio.wait_for(pending,5)
                assert response.status_code == 403, (action,response.text)
                assert response.json()['code'] == 'ACCOUNT_INACTIVE'
                async with factory() as db:
                    user = await db.get(UserProfile,uid)
                    assert (user.status,user.display_name,user.password_hash)==('deleted','已删除用户','!')
                    for model,field in [(QARecord,QARecord.user_id),(SourceDocument,SourceDocument.owner_id),(UserVocabulary,UserVocabulary.user_id)]:
                        assert await db.scalar(select(func.count()).select_from(model).where(field==uid)) == 0
    finally:
        app.dependency_overrides.pop(get_current_user,None)
        app.dependency_overrides.pop(get_db,None)
        await engine.dispose()
