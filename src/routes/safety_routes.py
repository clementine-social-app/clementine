from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends

from db.supabase_client import SupabaseClient
from models.safety_models import BlockResponse, PanicToggleRequest, PanicToggleResponse
from services import auth_service, cache_service, safety_service

router = APIRouter(prefix="/api/safety", tags=["safety"])


@router.post("/panic", response_model=PanicToggleResponse)
async def toggle_panic(
    body: PanicToggleRequest,
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    return await safety_service.toggle_panic_mode(
        db,
        user_id=user["id"],
        enabled=body.enabled,
        kv=kv,
    )


@router.post("/block/{target_user_id}", response_model=BlockResponse)
async def block_user(
    target_user_id: str,
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    return await safety_service.block_user(
        db,
        blocker_id=user["id"],
        blocked_id=target_user_id,
        kv=kv,
    )
