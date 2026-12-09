"""真实PostgreSQL资料模块冒烟；仅清理本脚本创建的演示账户及记录。"""
import asyncio
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.db.session import SessionLocal, engine
from app.main import app
from app.models.auth import AuthSession
from app.models.document import DocumentVersion, KnowledgeChunk, SourceDocument
from app.models.user import UserProfile


async def main():
    username = 'doc_smoke_' + uuid.uuid4().hex[:12]
    user_id = None
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as c:
            response = await c.post('/api/v1/auth/register', json={
                'username': username, 'password': 'demo-smoke-password', 'display_name': '资料冒烟'})
            assert response.status_code == 201, response.text
            user_id = uuid.UUID(response.json()['data']['id'])
            response = await c.post('/api/v1/auth/login', json={
                'username': username, 'password': 'demo-smoke-password'})
            headers = {'Authorization': 'Bearer ' + response.json()['data']['token']}
            response = await c.post('/api/v1/documents', headers=headers,
                data={'title': '转折笔记', 'source_ref': '测试自编'},
                files={'file': ('note.txt', 'although 表示让步。\n主句说明判断。'.encode())})
            assert response.status_code == 201, response.text
            doc_id = response.json()['data']['id']
            response = await c.get('/api/v1/knowledge/search?q=although', headers=headers)
            assert len(response.json()['data']) == 1, response.text
            response = await c.patch('/api/v1/documents/' + doc_id, headers=headers,
                json={'title': '第二版', 'source_ref': '测试自编', 'content': 'because 表示因果。'})
            assert response.status_code == 200 and response.json()['data']['version'] == 2, response.text
            assert (await c.get('/api/v1/knowledge/search?q=although', headers=headers)).json()['data'] == []
            response = await c.delete('/api/v1/documents/' + doc_id, headers=headers)
            assert response.status_code == 204, response.text
            assert (await c.get('/api/v1/documents/' + doc_id, headers=headers)).status_code == 404
            print('PASS PostgreSQL: register/login/upload/chunks/search/version switch/delete/revoked access')
    finally:
        if user_id:
            async with SessionLocal() as db:
                doc_ids = select(SourceDocument.id).where(SourceDocument.owner_id == user_id)
                version_ids = select(DocumentVersion.id).where(DocumentVersion.document_id.in_(doc_ids))
                await db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_version_id.in_(version_ids)))
                await db.execute(delete(DocumentVersion).where(DocumentVersion.document_id.in_(doc_ids)))
                await db.execute(delete(SourceDocument).where(SourceDocument.owner_id == user_id))
                await db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))
                await db.execute(delete(UserProfile).where(UserProfile.id == user_id))
                await db.commit()
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
