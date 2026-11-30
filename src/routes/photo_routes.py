from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Request
from fastapi import HTTPException, status

from db.supabase_client import SupabaseClient
from models.photo_models import (
    PhotoConsentRequest,
    PhotoUploadJsonRequest,
)
from services import auth_service, cache_service, photo_service

router = APIRouter(tags=["photos"])


@router.post("/api/photos/upload")
async def upload_photo(
    request: Request,
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    """
    Accepts either:
      - multipart/form-data: file, tier, position
      - application/json: { tier, position, content_type, data_base64 }
    """
    content_type = (request.headers.get("content-type") or "").lower()

    if "multipart/form-data" in content_type:
        try:
            form = await request.form()
        except RuntimeError as exc:
            if "thread" in str(exc).lower():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Multipart form upload is unavailable in Workers runtime. Upload via JSON.",
                ) from exc
            raise
        upload = form.get("file")
        blurred_upload = form.get("blurred_file")
        tier = form.get("tier")
        position_raw = form.get("position", "0")
        visibility = str(form.get("visibility") or "blurred")
        if upload is None or tier is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="multipart upload requires file and tier fields",
            )
        try:
            position = int(position_raw)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid position") from exc
        raw = await upload.read()
        blurred_raw = await blurred_upload.read() if blurred_upload and hasattr(blurred_upload, "read") else None
        res = await photo_service.upload_photo(
            db,
            user_id=user["id"],
            file_bytes=raw,
            content_type=getattr(upload, "content_type", None) or "image/jpeg",
            tier=str(tier),
            position=position,
            visibility=visibility,
            blurred_bytes=blurred_raw,
        )
        await cache_service.bump_user_version(kv, user["id"])
        return res

    body = PhotoUploadJsonRequest.model_validate(await request.json())
    raw = photo_service.decode_base64_payload(body.data_base64)
    blurred_raw = photo_service.decode_base64_payload(body.blurred_data_base64) if body.blurred_data_base64 else None
    res = await photo_service.upload_photo(
        db,
        user_id=user["id"],
        file_bytes=raw,
        content_type=body.content_type,
        tier=body.tier,
        position=body.position,
        visibility=body.visibility,
        blurred_bytes=blurred_raw,
    )
    await cache_service.bump_user_version(kv, user["id"])
    return res


@router.delete("/api/photos/{photo_id}")
async def delete_photo(
    photo_id: str,
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    res = await photo_service.delete_photo(db, user_id=user["id"], photo_id=photo_id)
    await cache_service.bump_user_version(kv, user["id"])
    return res


@router.get("/api/photos/me")
async def my_photos(
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    user_id = user["id"]
    version = await cache_service.get_user_version(kv, user_id)
    cache_key = f"photos_me:{user_id}:v{version}"
    return await cache_service.cached_fetch(
        kv,
        cache_key=cache_key,
        ttl=120,
        fetch_func_or_coro=lambda: photo_service.list_own_photos(db, user_id),
    )


@router.get("/api/users/{target_user_id}/photos")
async def user_photos(
    target_user_id: str,
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    viewer_id = user["id"]
    v_target = await cache_service.get_user_version(kv, target_user_id)
    v_viewer = await cache_service.get_user_version(kv, viewer_id)
    cache_key = f"photos:{target_user_id}:by:{viewer_id}:v{v_target}:v{v_viewer}"
    return await cache_service.cached_fetch(
        kv,
        cache_key=cache_key,
        ttl=120,
        fetch_func_or_coro=lambda: photo_service.get_authorized_photos_for_viewer(
            db,
            target_user_id=target_user_id,
            viewer_user_id=viewer_id,
        ),
    )


@router.post("/api/matches/{match_id}/photo-consent")
async def photo_consent(
    match_id: str,
    body: PhotoConsentRequest,
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    return await photo_service.toggle_match_photo_consent(
        db,
        match_id=match_id,
        user_id=user["id"],
        consent=body.grant,
        kv=kv,
    )
