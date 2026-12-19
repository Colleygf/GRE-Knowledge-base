from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator


class QARequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    question: str = Field(min_length=1, max_length=1000)
    document_ids: list[UUID] = Field(min_length=1, max_length=10)
    request_key: UUID

    @field_validator('question')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('问题不能为空')
        return value.strip()

    @field_validator('document_ids')
    @classmethod
    def unique_documents(cls, value):
        if len(set(value)) != len(value):
            raise ValueError('资料范围不能重复')
        return value


class EnglishQuery(BaseModel):
    model_config = ConfigDict(extra='forbid')
    query: str = Field(min_length=1, max_length=240)


class SourceQuote(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_id: str = Field(pattern=r'^S[1-6]$')
    quote: str = Field(min_length=1, max_length=500)


class GroundedClaim(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1, max_length=500)
    citations: list[SourceQuote] = Field(min_length=1, max_length=3)


class QAOutput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    supported: StrictBool
    claims: list[GroundedClaim] = Field(max_length=6)

    @model_validator(mode='after')
    def claims_match_status(self):
        if self.supported != bool(self.claims):
            raise ValueError('回答与依据状态不一致')
        if any(not claim.text.strip() or any(not quote.quote.strip() for quote in claim.citations)
               for claim in self.claims):
            raise ValueError('回答和引用不能为空')
        return self
