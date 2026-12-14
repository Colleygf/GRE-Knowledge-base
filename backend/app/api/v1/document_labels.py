from uuid import UUID
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_user
from app.api.envelope import envelope
from app.db.session import get_db
from app.models.user import UserProfile
from app.services.document_labels_service import DocumentLabelsService

router = APIRouter(tags=['documents'])


class LabelsUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    chunk_id: UUID | None = None
    tags: list[str] = Field(max_length=10)

    @field_validator('tags')
    @classmethod
    def normalize(cls, tags):
        normalized = list(dict.fromkeys(tag.strip() for tag in tags))
        if any(not tag or len(tag)>30 for tag in normalized):
            raise ValueError('标签应为1至30字符，最多10个')
        return normalized


@router.get('/documents/{document_id}/labels')
async def read_labels(document_id: UUID, request: Request,
                      user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await DocumentLabelsService(db).read(user.id, document_id))


@router.patch('/documents/{document_id}/labels')
async def update_labels(document_id: UUID, command: LabelsUpdate, request: Request,
                        user: UserProfile = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return envelope(request, await DocumentLabelsService(db).update(user.id, document_id, command, request.state.request_id))
