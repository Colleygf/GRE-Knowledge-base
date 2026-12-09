import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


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
    display_name: str | None = Field(default=None, min_length=1, max_length=20)
    target_date: date | None = None
    daily_limit: int | None = Field(default=None, ge=1, le=100)
    paused: bool | None = None


class PauseRequest(BaseModel):
    paused: bool
