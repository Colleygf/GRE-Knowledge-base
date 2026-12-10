from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt


class AttemptSubmit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    question_version_id: UUID
    selected_answers: list[StrictInt] = Field(min_length=1, max_length=3)
    reasoning: str | None = Field(default=None, max_length=4000)
    confidence: Literal['high', 'medium', 'low'] = 'medium'
    elapsed_ms: int = Field(default=0, ge=0, le=86400000)
    submission_key: str = Field(min_length=1, max_length=100, pattern=r'^[A-Za-z0-9_.:-]+$')
