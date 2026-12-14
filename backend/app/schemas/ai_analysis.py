from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.error_analysis import TagCode


class CandidateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_current_id: UUID | None


class EvidenceQuote(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source: Literal['stem', 'reasoning', 'explanation', 'knowledge_1', 'knowledge_2', 'knowledge_3']
    quote: str = Field(min_length=1, max_length=500)


class CandidateOutput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    primary_tag_code: TagCode
    secondary_tag_codes: list[TagCode] = Field(default_factory=list, max_length=2)
    explanation: str = Field(min_length=1, max_length=2000)
    evidence: list[EvidenceQuote] = Field(min_length=1, max_length=6)

    @model_validator(mode='after')
    def distinct_tags(self):
        if len(set(self.codes)) != len(self.codes):
            raise ValueError('候选标签重复')
        if not self.explanation.strip() or any(not item.quote.strip() for item in self.evidence):
            raise ValueError('候选说明和证据不能为空')
        return self

    @property
    def codes(self):
        return [self.primary_tag_code, *self.secondary_tag_codes]
