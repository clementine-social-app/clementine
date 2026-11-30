from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, HTTPException, status

from db.supabase_client import SupabaseClient
from db.storage_client import get_storage
from models.profile_models import AliasSuggestResponse, ProfileUpdateRequest, DeleteAccountRequest
from services import admin_service, auth_service, cache_service, discovery_service
from services.alias_service import suggest_aliases

router = APIRouter(tags=["profile"])


@router.get("/api/utils/suggest-aliases", response_model=AliasSuggestResponse)
async def suggest_aliases_route(name: str = Query(default="", max_length=80)):
    return AliasSuggestResponse(name=name, suggestions=suggest_aliases(name))


@router.put("/api/profile")
async def update_profile(
    body: ProfileUpdateRequest,
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    profile = await auth_service.upsert_profile(db, user["id"], body.model_dump())
    await cache_service.bump_user_version(kv, user["id"])
    return {"profile": profile}


@router.delete("/api/profile/me")
@router.post("/api/profile/delete")
async def delete_own_account(
    body: DeleteAccountRequest,
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    if not await auth_service.verify_user_password(db, user["id"], body.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password. Account deletion canceled.",
        )
    storage = get_storage(db)
    res = await admin_service.delete_user(db, storage, user["id"], kv)
    return {"deleted": True, "detail": "Account deleted successfully", "user_id": res.get("user_id")}


@router.get("/api/users/{target_user_id}/profile")
async def get_target_profile(
    target_user_id: str,
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    current_user_id = user["id"]
    v_target = await cache_service.get_user_version(kv, target_user_id)
    v_viewer = await cache_service.get_user_version(kv, current_user_id)
    cache_key = f"profile:{target_user_id}:by:{current_user_id}:v{v_target}:v{v_viewer}"
    return await cache_service.cached_fetch(
        kv,
        cache_key=cache_key,
        ttl=120,
        fetch_func_or_coro=lambda: discovery_service.get_full_profile(
            db,
            current_user_id=current_user_id,
            target_user_id=target_user_id,
            current_username=user.get("username", ""),
            is_panic_mode=bool(user.get("is_panic_mode")),
        ),
    )


@router.post("/api/matches/{match_id}/seen")
async def mark_match_seen(
    match_id: str,
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    res = await discovery_service.mark_match_seen(
        db,
        current_user_id=user["id"],
        match_id=match_id,
    )
    await cache_service.bump_user_version(kv, user["id"])
    return res
