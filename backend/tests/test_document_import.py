import asyncio
from datetime import timedelta
import io
from uuid import UUID

from docx import Document
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import get_settings
from app.core.time import utcnow
from app.models.document import DocumentVersion, KnowledgeChunk
from app.models.document_parse import DocumentParseJob
from app.parsers.document_parser import ParseFailure, extract
from app.services.document_parse_service import DocumentParseService, extract_in_process
from test_documents import account, upload


def pdf_bytes(text='Although signals contrast.', encrypted=False, blank=False, pages=1):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    if not blank:
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
            NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({
            NameObject('/F1'): writer._add_object(font)})})
        stream = DecodedStreamObject()
        safe = text.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')
        stream.set_data(f'BT /F1 12 Tf 40 740 Td ({safe}) Tj ET'.encode('ascii'))
        page[NameObject('/Contents')] = writer._add_object(stream)
    for _ in range(pages - 1):
        writer.add_page(page)
    if encrypted:
        writer.encrypt('test-only')
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def docx_bytes(text='Although 表示转折。', with_table=True):
    document = Document()
    document.add_paragraph(text)
    if with_table:
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = 'however'
        table.cell(0, 1).text = '表示转折'
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


async def binary_upload(client, headers, raw, filename='note.pdf', document_id=None, confirm_duplicate=False):
    path = '/api/v1/documents' if document_id is None else f'/api/v1/documents/{document_id}/versions'
    return await client.post(path, headers=headers, data={'title': '格式导入', 'source_ref': '项目原创测试', 'confirm_duplicate':str(confirm_duplicate).lower()},
                             files={'file': (filename, raw, 'application/octet-stream')})


def test_real_pdf_and_docx_extract_with_locators():
    chunks = extract(pdf_bytes(), 'pdf')
    assert chunks[0]['locator']['page'] == 1 and 'Although' in chunks[0]['content']
    chunks = extract(docx_bytes(), 'docx')
    assert chunks[0]['locator']['paragraph'] == 1
    assert chunks[1]['locator']['table'] == 1 and chunks[2]['locator']['cell'] == 2
    assert chunks[0]['locator']['end'] == len(chunks[0]['content'])


def test_pdf_page_limit():
    chunks = extract(pdf_bytes(pages=100), 'pdf')
    assert len(chunks) == 100 and chunks[-1]['locator']['page'] == 100
    with pytest.raises(ParseFailure, match='100页'):
        extract(pdf_bytes(pages=101), 'pdf')


@pytest.mark.parametrize('raw,kind', [(pdf_bytes(encrypted=True),'pdf'),
    (pdf_bytes(blank=True),'pdf'), (b'%PDF-broken','pdf'), (docx_bytes(' ',False),'docx')])
def test_unreadable_or_empty_files_fail_without_fabricated_text(raw, kind):
    with pytest.raises(ParseFailure):
        extract(raw, kind)


async def test_pdf_queue_parse_search_download_and_owner_isolation(client, test_engine):
    headers = await account(client, 'pdf_owner')
    other = await account(client, 'pdf_other')
    raw = pdf_bytes()
    response = await binary_upload(client, headers, raw)
    assert response.status_code == 202, response.text
    data = response.json()['data']
    assert data['version'] is None and data['latest_parse_status'] == 'pending' and not data['chunks']
    path = f"/api/v1/documents/{data['id']}"
    version_id = data['latest_version_id']
    assert (await client.get(path+'/download', headers=headers)).content == raw
    assert (await client.get(path+'/download', headers=other)).status_code == 404
    assert (await client.post(path+f'/versions/{version_id}/retry', headers=other)).status_code == 404
    assert (await binary_upload(client, other, raw, document_id=data['id'])).status_code == 404
    assert (await client.get('/api/v1/knowledge/search?q=Although', headers=headers)).json()['data'] == []
    sessions = async_sessionmaker(test_engine, expire_on_commit=False)
    worker = DocumentParseService(sessions)
    assert await worker.process_once()
    assert not await worker.process_once()
    data = (await client.get(path, headers=headers)).json()['data']
    assert data['version'] == 1 and data['parse_status'] == 'ready'
    assert data['chunks'][0]['locator']['page'] == 1
    assert (await client.get('/api/v1/knowledge/search?q=Although', headers=headers)).json()['data']
    assert (await client.get('/api/v1/knowledge/search?q=Although', headers=other)).json()['data'] == []
    assert (await client.post(path+f'/versions/{version_id}/retry', headers=headers)).status_code == 422
    assert (await client.delete(path, headers=headers)).status_code == 204
    assert not await worker.process_once()
    assert (await client.get(path+'/download', headers=headers)).status_code == 404


async def test_new_version_switches_only_when_ready_and_preserves_historical_chunks(client, test_engine):
    headers = await account(client, 'version_owner')
    old = (await upload(client, headers, 'Old source token')).json()['data']
    old_chunk_id = old['chunks'][0]['id']
    response = await binary_upload(client, headers, docx_bytes('New source token'), 'new.docx', old['id'])
    assert response.status_code == 202
    assert response.json()['data']['version'] == 1
    assert (await client.get('/api/v1/knowledge/search?q=Old', headers=headers)).json()['data']
    sessions = async_sessionmaker(test_engine, expire_on_commit=False)
    assert await DocumentParseService(sessions).process_once()
    data = (await client.get(f"/api/v1/documents/{old['id']}", headers=headers)).json()['data']
    assert data['version'] == 2 and data['format'] == 'docx'
    assert (await client.get('/api/v1/knowledge/search?q=Old', headers=headers)).json()['data'] == []
    assert (await client.get('/api/v1/knowledge/search?q=New', headers=headers)).json()['data']
    async with sessions() as db:
        assert (await db.get(KnowledgeChunk, UUID(old_chunk_id))).content == 'Old source token'
    old_download = await client.get(f"/api/v1/documents/{old['id']}/download", headers=headers,
                                    params={'version_id': old['versions'][0]['id']})
    assert old_download.content == b'Old source token'


async def test_fail_retry_is_idempotent_and_keeps_successful_version(client, test_engine):
    headers = await account(client, 'retry_owner')
    old = (await upload(client, headers, 'Old version stays visible')).json()['data']
    data = (await binary_upload(client, headers, b'%PDF-broken', document_id=old['id'])).json()['data']
    sessions = async_sessionmaker(test_engine, expire_on_commit=False)
    worker = DocumentParseService(sessions)
    await worker.process_once()
    path = f"/api/v1/documents/{old['id']}"
    failed = (await client.get(path, headers=headers)).json()['data']
    assert failed['version'] == 1 and failed['latest_parse_status'] == 'failed'
    assert failed['versions'][0]['error_message']
    retry = path+f"/versions/{data['latest_version_id']}/retry"
    assert (await client.post(retry, headers=headers)).status_code == 200
    assert (await client.post(retry, headers=headers)).status_code == 200
    async with sessions() as db:
        job = await db.get(DocumentParseJob, UUID(data['latest_version_id']))
        assert job.attempts == 0


async def test_expired_claim_fences_old_worker_and_deletion_blocks_publication(client, test_engine):
    headers = await account(client, 'lease_owner')
    data = (await binary_upload(client, headers, pdf_bytes())).json()['data']
    sessions = async_sessionmaker(test_engine, expire_on_commit=False)
    now = utcnow()
    worker = DocumentParseService(sessions, clock=lambda: now)
    first = await worker.claim_next()
    now += timedelta(seconds=get_settings().document_parse_timeout_seconds+31)
    second = await worker.claim_next()
    assert first.version_id == second.version_id and first.token != second.token
    assert not await worker.finish(first, chunks=extract(pdf_bytes(), 'pdf'))
    await client.delete(f"/api/v1/documents/{data['id']}", headers=headers)
    assert not await worker.finish(second, chunks=extract(pdf_bytes(), 'pdf'))
    async with sessions() as db:
        version = await db.get(DocumentVersion, first.version_id)
        assert version.parse_status == 'deleted'
        assert not (await db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.document_version_id == first.version_id))).all()


async def test_transient_failure_retries_at_most_three_times(client, test_engine):
    headers = await account(client, 'transient_owner')
    data = (await binary_upload(client, headers, pdf_bytes())).json()['data']
    sessions = async_sessionmaker(test_engine, expire_on_commit=False)
    now = utcnow()
    async def fail(claim):
        raise ParseFailure('暂时不可用', retryable=True)
    worker = DocumentParseService(sessions, parser=fail, clock=lambda: now)
    for _ in range(3):
        assert await worker.process_once()
        now += timedelta(seconds=10)
    assert not await worker.process_once()
    data = (await client.get(f"/api/v1/documents/{data['id']}", headers=headers)).json()['data']
    assert data['latest_parse_status'] == 'failed' and data['versions'][0]['attempts'] == 3
