from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator


class FeedbackExcerpt(BaseModel):
    model_config = ConfigDict(extra='forbid')
    chunk_id: UUID
    start: StrictInt = Field(ge=0)
    end: StrictInt = Field(gt=0)

    @model_validator(mode='after')
    def valid_range(self):
        if not 1 <= self.end - self.start <= 1000:
            raise ValueError('请选择 1 至 1000 个字符')
        return self


class FeedbackSubmit(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    content: str = Field(min_length=1, max_length=4000)
    excerpt: FeedbackExcerpt | None = None
    consent: StrictBool = False

    @model_validator(mode='after')
    def explicit_consent(self):
        if self.consent != (self.excerpt is not None):
            raise ValueError('共享片段需要明确同意并指定范围')
        return self
