import re
from typing import Optional

from pydantic import BaseModel, Field, field_validator

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,24}$")


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=24)
    password: str = Field(..., min_length=8)
    invite_code: Optional[str] = None

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        if not _USERNAME_RE.fullmatch(value):
            raise ValueError(
                "username must be 3–24 characters and contain only letters, numbers, or underscores"
            )
        return value


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    user_id: str
    invite_codes: Optional[list[str]] = None


class MeResponse(BaseModel):
    user_id: str
    username: str
    is_panic_mode: bool
    is_banned: bool
    invite_codes: list[str]
    profile: Optional[dict] = None
