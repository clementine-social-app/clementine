from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends

from config import Settings
from db.supabase_client import SupabaseClient
from models.auth_models import LoginRequest, RegisterRequest
from services import auth_service, cache_service

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register")
async def register(
    body: RegisterRequest,
    settings: Settings = Depends(auth_service.get_settings),
    db: SupabaseClient = Depends(auth_service.get_db),
):
    return await auth_service.register_user(
        db,
        username=body.username,
        password=body.password,
        invite_code=body.invite_code,
        jwt_secret=settings.jwt_secret,
    )


@router.post("/login")
async def login(
    body: LoginRequest,
    settings: Settings = Depends(auth_service.get_settings),
    db: SupabaseClient = Depends(auth_service.get_db),
):
    return await auth_service.login_user(
        db,
        username=body.username,
        password=body.password,
        jwt_secret=settings.jwt_secret,
    )


@router.get("/me")
async def me(
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    user_id = user["id"]
    version = await cache_service.get_user_version(kv, user_id)
    cache_key = f"me:{user_id}:v{version}"
    return await cache_service.cached_fetch(
        kv,
        cache_key=cache_key,
        ttl=120,
        fetch_func_or_coro=lambda: auth_service.get_me_payload(db, user),
    )
