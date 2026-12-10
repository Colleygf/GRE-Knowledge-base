from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

TagCode = Annotated[str, StringConstraints(min_length=1, max_length=40)]


class ManualAnalysis(BaseModel):
    model_config = ConfigDict(extra='forbid')

    primary_tag_code: TagCode
    secondary_tag_codes: list[TagCode] = Field(default_factory=list, max_length=2)
    comment: str | None = None
    expected_current_id: UUID | None

    @model_validator(mode='after')
    def distinct_tags(self):
        if len(set(self.codes)) != len(self.codes):
            raise ValueError('主因和次因不能重复')
        return self

    @property
    def codes(self):
        return [self.primary_tag_code, *self.secondary_tag_codes]
