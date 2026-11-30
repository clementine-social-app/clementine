from typing import Literal

from pydantic import BaseModel, Field

SwipeDirection = Literal["like", "pass"]


class SwipeRequest(BaseModel):
    target_id: str = Field(..., min_length=32)
    direction: SwipeDirection
