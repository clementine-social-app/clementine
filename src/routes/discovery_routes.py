from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, Request

from config import public_config_payload
from db.supabase_client import SupabaseClient
from models.discovery_models import SwipeRequest
from services import auth_service, cache_service, discovery_service

router = APIRouter(tags=["discovery"])


@router.get("/api/config/public")
async def public_config(
    request: Request,
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    env = getattr(request.state, "env", None)
    return await cache_service.cached_fetch(
        kv,
        cache_key="config:public",
        ttl=300,
        fetch_func_or_coro=lambda: public_config_payload(env),
    )


@router.get("/api/discover")
async def discover(
    limit: Optional[int] = Query(default=None, ge=1, le=30),
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    user_id = user["id"]
    version = await cache_service.get_user_version(kv, user_id)
    cache_key = f"discover:{user_id}:limit:{limit}:v{version}"
    return await cache_service.cached_fetch(
        kv,
        cache_key=cache_key,
        ttl=30,
        fetch_func_or_coro=lambda: discovery_service.discover(
            db,
            current_user_id=user_id,
            limit=limit,
            is_banned=bool(user.get("is_banned")),
            is_panic_mode=bool(user.get("is_panic_mode")),
        ),
    )


@router.post("/api/swipe")
async def swipe(
    body: SwipeRequest,
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    return await discovery_service.swipe(
        db,
        actor_id=user["id"],
        target_id=body.target_id,
        direction=body.direction,
        is_panic_mode=bool(user.get("is_panic_mode")),
        kv=kv,
    )


@router.get("/api/matches")
async def matches(
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    user_id = user["id"]
    version = await cache_service.get_user_version(kv, user_id)
    cache_key = f"matches:{user_id}:v{version}"
    return await cache_service.cached_fetch(
        kv,
        cache_key=cache_key,
        ttl=60,
        fetch_func_or_coro=lambda: discovery_service.list_matches(
            db,
            current_user_id=user_id,
            is_panic_mode=bool(user.get("is_panic_mode")),
        ),
    )
