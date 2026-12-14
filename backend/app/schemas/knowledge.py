from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

PointName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
PointDescription = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]
LinkReason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class KnowledgePointCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_key: UUID
    chunk_id: UUID
    name: PointName
    description: PointDescription


class KnowledgeLink(BaseModel):
    model_config = ConfigDict(extra='forbid')
    knowledge_point_id: UUID
    reason: LinkReason
