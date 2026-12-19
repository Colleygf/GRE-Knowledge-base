from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.deepseek import AnalysisProvider, get_analysis_provider
from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.ai_analysis import CandidateRequest
from app.services.ai_analysis_service import AIAnalysisService

router = APIRouter(tags=['AI error analysis'])


@router.post('/attempts/{attempt_id}/analyses/ai')
async def suggest(attempt_id: UUID, command: CandidateRequest, request: Request,
                  user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db),
                  provider: AnalysisProvider = Depends(get_analysis_provider)):
    data = await AIAnalysisService(db, provider).suggest(user.id, attempt_id, command, request.state.request_id)
    return envelope(request, data)
