from pydantic import Field, StrictInt, field_validator

from app.schemas.auth import ProfileUpdate


class LearningSettingsUpdate(ProfileUpdate):
    target_score: StrictInt | None = Field(default=None, ge=260, le=340)
    weak_points: str = Field(default='', max_length=1000)

    @field_validator('weak_points')
    @classmethod
    def trim_points(cls, value):
        return value.strip()
