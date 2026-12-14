from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.schemas.practice import AttemptSubmit
from app.services.practice_service import PracticeService

router = APIRouter(tags=['practice'])


@router.get('/questions')
async def questions(request: Request, type: Literal['TC', 'SE'] | None = None,
                    bookmarked: bool = False, page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                    knowledge_point_id: UUID | None = None,
                    difficulty: int | None = Query(None, ge=1, le=5),
                    user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await PracticeService(db).list_questions(user.id, type, bookmarked, page, size, knowledge_point_id, difficulty))


@router.post('/attempts')
async def submit(cmd: AttemptSubmit, request: Request, user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    return envelope(request, await PracticeService(db).submit(user.id, cmd))


@router.get('/attempts')
async def history(request: Request, question_id: UUID | None = None, incorrect_only: bool = False,
                  page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                  user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await PracticeService(db).history(user.id, question_id, incorrect_only, page, size))


@router.get('/attempts/{attempt_id}')
async def result(attempt_id: UUID, request: Request, user: UserProfile = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    return envelope(request, await PracticeService(db).result(user.id, attempt_id))


@router.post('/questions/{question_id}/bookmark', status_code=204)
async def bookmark(question_id: UUID, user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await PracticeService(db).bookmark(user.id, question_id, True)
    return Response(status_code=204)


@router.delete('/questions/{question_id}/bookmark', status_code=204)
async def remove_bookmark(question_id: UUID, user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await PracticeService(db).bookmark(user.id, question_id, False)
    return Response(status_code=204)


@router.put('/questions/{question_id}/bookmark/reviewed')
async def mark_bookmark_reviewed(question_id: UUID, request: Request,
                                 user: UserProfile = Depends(get_current_user),
                                 db: AsyncSession = Depends(get_db)):
    return envelope(request, await PracticeService(db).mark_bookmark_reviewed(user.id, question_id))
