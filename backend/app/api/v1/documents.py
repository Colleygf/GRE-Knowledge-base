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
from app.services.document_import_service import DocumentImportService, file_kind

router = APIRouter(tags=['documents'])


@router.post('/documents', status_code=201)
async def upload(request: Request, response: Response, title: str = Form(...), source_ref: str = Form(...),
                 confirm_duplicate: bool = Form(False),
                 file: UploadFile = File(...), user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    kind = file_kind(file.filename)
    raw = await file.read(get_settings().upload_max_bytes + 1)
    data = await DocumentImportService(db).create(user.id, title, source_ref, raw, kind, confirm_duplicate)
    response.status_code = 201 if kind == 'txt' else 202
    return envelope(request, data)


@router.post('/documents/{document_id}/versions')
async def upload_version(document_id: UUID, request: Request, response: Response,
                         file: UploadFile = File(...), user: UserProfile = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)):
    kind = file_kind(file.filename)
    raw = await file.read(get_settings().upload_max_bytes + 1)
    data = await DocumentImportService(db).add_version(document_id, user.id, raw, kind)
    response.status_code = 201 if kind == 'txt' else 202
    return envelope(request, data)


@router.post('/documents/{document_id}/versions/{version_id}/retry')
async def retry(document_id: UUID, version_id: UUID, request: Request,
                user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await DocumentImportService(db).retry(document_id, version_id, user.id))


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
                   db: AsyncSession = Depends(get_db), version_id: UUID | None = None):
    service = DocumentService(db)
    await service.owned(document_id, user.id)
    versions = await service.repo.versions(document_id)
    current = (next((v for v in versions if v.id == version_id), None) if version_id else
               next((v for v in versions if v.parse_status == 'ready'), versions[0] if versions else None))
    path = service.storage_path(current.storage_key) if current else None
    if path is None or not path.is_file():
        raise AppError('FILE_NOT_FOUND', '原文件不可用', 404)
    types = {'txt': 'text/plain; charset=utf-8', 'pdf': 'application/pdf',
             'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
    return FileResponse(path, filename=f'document.{current.format}', media_type=types[current.format])


@router.get('/knowledge/search')
async def search(request: Request, q: str = Query(..., min_length=1, max_length=200),
                 limit: int = Query(20, ge=1, le=100), user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    if not q.strip():
        raise AppError('EMPTY_QUERY', '请输入检索关键词', 422)
    return envelope(request, await DocumentService(db).search(user.id, q.strip(), limit))
