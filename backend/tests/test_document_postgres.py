"""Requires a fresh disposable PostgreSQL database with migrations 002 and 003."""
import asyncio
import os
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.document import DocumentVersion, KnowledgeChunk
from app.parsers.document_parser import extract
from app.services.document_parse_service import DocumentParseService
from test_document_import import binary_upload, pdf_bytes
from test_documents import account


@pytest.fixture
async def test_engine(test_engine):
    url = os.environ.get('GRE_DOCUMENT_TEST_DATABASE_URL')
    if not url:
        yield test_engine
        return
    engine = create_async_engine(url, connect_args={'server_settings': {'search_path': 'gre,public'}})
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.mark.skipif(not os.environ.get('GRE_DOCUMENT_TEST_DATABASE_URL'), reason='requires isolated PostgreSQL database')
async def test_pg_skip_locked_versions_and_delete_race(client, test_engine):
    headers = await account(client, 'document_pg')
    raw = pdf_bytes()
    first = (await binary_upload(client, headers, raw)).json()['data']
    # This worker test deliberately imports a second copy, with explicit confirmation.
    second = (await binary_upload(client, headers, raw, confirm_duplicate=True)).json()['data']
    sessions = async_sessionmaker(test_engine, expire_on_commit=False)
    worker = DocumentParseService(sessions)
    left, right = await asyncio.gather(worker.claim_next(), worker.claim_next())
    assert left and right and left.version_id != right.version_id
    assert await worker.claim_next() is None
    assert await worker.finish(left, chunks=extract(raw, 'pdf'))
    assert await worker.finish(right, chunks=extract(raw, 'pdf'))

    async def revise():
        return await binary_upload(client, headers, raw, document_id=first['id'])
    a, b = await asyncio.gather(revise(), revise())
    assert a.status_code == b.status_code == 202, [a.text, b.text]
    path = f"/api/v1/documents/{first['id']}"
    detail = (await client.get(path, headers=headers)).json()['data']
    assert [version['version'] for version in detail['versions']] == [3, 2, 1]
    claim = await worker.claim_next()
    assert claim.document_id == UUID(first['id'])
    deletion, publication = await asyncio.gather(
        client.delete(path, headers=headers), worker.finish(claim, chunks=extract(raw, 'pdf')))
    assert deletion.status_code == 204
    assert (await client.get(path, headers=headers)).status_code == 404
    async with sessions() as db:
        versions = (await db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == UUID(first['id'])))).all()
        assert all(version.parse_status == 'deleted' for version in versions)
        chunks = (await db.scalars(select(KnowledgeChunk).where(
            KnowledgeChunk.document_version_id.in_([version.id for version in versions])))).all()
        assert all(not chunk.content and chunk.index_status == 'deleted' for chunk in chunks)
    assert await worker.claim_next() is None
    assert (await client.get(f"/api/v1/documents/{second['id']}", headers=headers)).json()['data']['version'] == 1
