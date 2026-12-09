from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.document import DocumentUpdate
from app.services.document_service import DocumentService

router = APIRouter(tags=['documents'])


@router.post('/documents', status_code=201)
async def upload(request: Request, title: str = Form(...), source_ref: str = Form(...),
                 file: UploadFile = File(...), user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    if not (file.filename or '').lower().endswith('.txt'):
        raise AppError('UNSUPPORTED_FORMAT', '本阶段支持UTF-8 TXT；PDF和DOCX尚未接入', 415)
    raw = await file.read(get_settings().upload_max_bytes + 1)
    return envelope(request, await DocumentService(db).create(user.id, title, source_ref, raw))


@router.get('/documents')
async def listing(request: Request, page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                  user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await DocumentService(db).listing(user.id, page, size))


@router.get('/documents/{document_id}')
async def detail(document_id: UUID, request: Request, user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    return envelope(request, await DocumentService(db).detail(document_id, user.id))


@router.patch('/documents/{document_id}')
async def update(document_id: UUID, cmd: DocumentUpdate, request: Request,
                 user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await DocumentService(db).update(document_id, user.id, cmd))


@router.delete('/documents/{document_id}', status_code=204)
async def delete(document_id: UUID, user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    await DocumentService(db).delete(document_id, user.id)
    return Response(status_code=204)


@router.get('/documents/{document_id}/download')
async def download(document_id: UUID, user: UserProfile = Depends(get_current_user),
                   db: AsyncSession = Depends(get_db)):
    service = DocumentService(db)
    await service.owned(document_id, user.id)
    versions = await service.repo.versions(document_id)
    current = next((v for v in versions if v.parse_status == 'ready'), None)
    path = service.storage_path(current.storage_key) if current else None
    if path is None or not path.is_file():
        raise AppError('FILE_NOT_FOUND', '原文件不可用', 404)
    return FileResponse(path, filename='document.txt', media_type='text/plain; charset=utf-8')


@router.get('/knowledge/search')
async def search(request: Request, q: str = Query(..., min_length=1, max_length=200),
                 limit: int = Query(20, ge=1, le=100), user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    if not q.strip():
        raise AppError('EMPTY_QUERY', '请输入检索关键词', 422)
    return envelope(request, await DocumentService(db).search(user.id, q.strip(), limit))
