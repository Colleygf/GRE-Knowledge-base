from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.error_analysis import ManualAnalysis
from app.services.error_analysis_service import ErrorAnalysisService

router = APIRouter(tags=['error analysis'])


@router.get('/error-tags')
async def tags(request: Request, user: UserProfile = Depends(get_current_user),
               db: AsyncSession = Depends(get_db)):
    return envelope(request, await ErrorAnalysisService(db).tags())


@router.get('/attempts/{attempt_id}/analyses')
async def history(attempt_id: UUID, request: Request, user: UserProfile = Depends(get_current_user),
                  db: AsyncSession = Depends(get_db)):
    return envelope(request, await ErrorAnalysisService(db).history(user.id, attempt_id))


@router.post('/attempts/{attempt_id}/analyses/manual', status_code=201)
async def confirm(attempt_id: UUID, command: ManualAnalysis, request: Request,
                  user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    data = await ErrorAnalysisService(db).confirm(user.id, attempt_id, command)
    return envelope(request, data, code='CREATED')
