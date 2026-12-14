from uuid import UUID
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.data_governance import Reauthentication, DeleteAccount
from app.services.data_governance_service import DataGovernanceService

router = APIRouter(tags=['data governance'])

@router.post('/data/exports', status_code=201)
async def export(cmd: Reauthentication, request: Request, user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await DataGovernanceService(db).export(user.id, cmd.password.get_secret_value(), request.state.request_id))

@router.get('/data/jobs')
async def jobs(request: Request, user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await DataGovernanceService(db).jobs(user.id))

@router.get('/data/jobs/{job_id}')
async def job(job_id: UUID, request: Request, user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await DataGovernanceService(db).job(user.id, job_id))

@router.get('/data/jobs/{job_id}/download')
async def download(job_id: UUID, user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    raw = await DataGovernanceService(db).download(user.id, job_id)
    return Response(raw, media_type='application/json', headers={'Content-Disposition': 'attachment; filename="gre-personal-data.json"', 'Cache-Control': 'no-store'})

@router.post('/data/delete', status_code=202)
async def delete(cmd: DeleteAccount, request: Request, user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await DataGovernanceService(db).delete_account(user.id, cmd.password.get_secret_value(), request.state.request_id))
