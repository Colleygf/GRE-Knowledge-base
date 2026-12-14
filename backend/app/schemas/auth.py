import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=20)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class UserVO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    display_name: str
    role: str
    status: str
    daily_limit: int
    target_date: date | None = None
    paused: bool
    created_at: datetime


class TokenVO(BaseModel):
    token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserVO


class ProfileVO(UserVO):
    pass


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(default=None, min_length=1, max_length=20)
    target_date: date | None = None
    daily_limit: StrictInt | None = Field(default=None, ge=1, le=100)
    paused: StrictBool | None = None

    @field_validator('display_name')
    @classmethod
    def clean_name(cls, value):
        if value is not None and not value.strip():
            raise ValueError('昵称不能为空')
        return value.strip() if value is not None else value

    @field_validator('target_date', mode='before')
    @classmethod
    def date_only(cls, value):
        if value is not None and (not isinstance(value, (str, date)) or isinstance(value, datetime)):
            raise ValueError('日期需为YYYY-MM-DD')
        if isinstance(value, str) and (len(value) != 10 or value[4:5] != '-' or value[7:8] != '-'):
            raise ValueError('日期需为YYYY-MM-DD')
        return value

    @field_validator('display_name', 'daily_limit', 'paused')
    @classmethod
    def not_null(cls, value):
        if value is None:
            raise ValueError('此字段不能清空')
        return value


class PauseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paused: StrictBool
