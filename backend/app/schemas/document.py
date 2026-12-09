from pydantic import BaseModel, Field, field_validator


class DocumentUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    source_ref: str = Field(min_length=1, max_length=2000)
    content: str | None = Field(default=None, min_length=1, max_length=200000)

    @field_validator('title', 'source_ref', 'content')
    @classmethod
    def not_blank(cls, value):
        if value is not None and not value.strip():
            raise ValueError('内容不能只包含空白')
        return value.strip() if value is not None else None
