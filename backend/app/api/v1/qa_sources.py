from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.services.qa_service import QAService

router = APIRouter(tags=['knowledge QA sources'])


@router.get('/qa/sources')
async def qa_sources(request: Request, page: int = Query(1, ge=1), size: int = Query(100, ge=1, le=100),
                     user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await QAService(db).source_catalog(user.id, page, size))


@router.get('/qa/{qa_id}/citations/{ordinal}/download')
async def qa_citation_download(qa_id: UUID, ordinal: int, user: UserProfile = Depends(get_current_user),
                               db: AsyncSession = Depends(get_db)):
    data, format = await QAService(db).citation_download(user.id, qa_id, ordinal)
    media = {'txt': 'text/plain; charset=utf-8', 'pdf': 'application/pdf',
             'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
    return Response(data, media_type=media[format], headers={
        'Content-Disposition': f'attachment; filename="qa-{qa_id}-{ordinal}.{format}"',
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})
