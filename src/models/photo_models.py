from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

PhotoTier = Literal["public", "match_wall"]
PhotoVisibility = Literal["hidden", "blurred", "public", "matches_only", "matches"]


class PhotoConsentRequest(BaseModel):
    grant: bool


class PhotoUploadJsonRequest(BaseModel):
    """JSON upload after client-side Canvas compression / EXIF strip."""

    tier: PhotoTier
    position: int = Field(default=0, ge=0, le=3)
    content_type: str = Field(default="image/jpeg")
    data_base64: str = Field(..., min_length=8)
    blurred_data_base64: Optional[str] = None
    # Personal (match_wall) default: hidden from public until mutual consent.
    visibility: PhotoVisibility = "blurred"
    # Optional stock id when adopting a provided personality avatar.
    stock_id: Optional[str] = None

    @field_validator("visibility", mode="before")
    @classmethod
    def normalize_visibility(cls, v: Any) -> str:
        if isinstance(v, str):
            val = v.lower().strip()
            if val in ("matches", "matches_only"):
                return "matches_only"
            return val
        return "blurred"


class PhotoOut(BaseModel):
    id: str
    tier: PhotoTier
    position: int
    visibility: PhotoVisibility = "hidden"
    url: Optional[str] = None
    locked: bool = False
    is_blurred: bool = False
    presentation: Optional[str] = None
