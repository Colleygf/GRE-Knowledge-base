from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.error_analysis import ManualAnalysis
from app.services.error_analysis_service import ErrorAnalysisService

router = APIRouter(tags=['error analysis'])


class CandidateRejection(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    reason: str | None = Field(default=None, max_length=2000)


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


@router.post('/attempts/{attempt_id}/analyses/{analysis_id}/revoke', status_code=204)
async def revoke(attempt_id: UUID, analysis_id: UUID, user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    await ErrorAnalysisService(db).change_disposition(user.id, attempt_id, analysis_id, reject=False)


@router.post('/attempts/{attempt_id}/analyses/{analysis_id}/reject', status_code=204)
async def reject(attempt_id: UUID, analysis_id: UUID, command: CandidateRejection | None = None,
                 user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    await ErrorAnalysisService(db).change_disposition(
        user.id, attempt_id, analysis_id, reject=True, reason=(command.reason or None) if command else None)
