from typing import Optional

from pydantic import BaseModel


class PanicToggleRequest(BaseModel):
    enabled: bool


class PanicToggleResponse(BaseModel):
    is_panic_mode: bool


class BlockResponse(BaseModel):
    blocked: bool
    target_user_id: str


class ReportRequest(BaseModel):
    reason_category: str
    details: Optional[str] = None


class ReportResponse(BaseModel):
    reported: bool
    blocked: bool
    target_user_id: str

