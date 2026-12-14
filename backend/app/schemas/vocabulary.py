from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictBool, model_validator


class VocabularyStatePatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    bookmarked: StrictBool | None = None
    mastery: Literal['learning', 'mastered'] | None = None

    @model_validator(mode='after')
    def nonempty(self):
        if not self.model_fields_set or any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError('至少填写一个非空的收藏或掌握状态')
        return self
