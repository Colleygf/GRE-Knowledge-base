from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.services.similar_error_service import SimilarErrorService

router = APIRouter(tags=['similar-errors'])


@router.get('/error-analyses/{analysis_id}/similar')
async def similar_errors(analysis_id: UUID, request: Request,
                         page: int = Query(1, ge=1), size: int = Query(10, ge=1, le=20),
                         user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await SimilarErrorService(db).find(user.id, analysis_id, page, size))
