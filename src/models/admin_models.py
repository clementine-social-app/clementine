from pydantic import BaseModel, Field


class AdminLoginRequest(BaseModel):
    username: str = Field(max_length=128)
    password: str = Field(max_length=256)


class AdminLoginResponse(BaseModel):
    token: str


class AdminResetRequest(BaseModel):
    confirm: str


class AdminDeleteUserResponse(BaseModel):
    deleted: bool
    user_id: str


class AdminResetResponse(BaseModel):
    reset: bool
