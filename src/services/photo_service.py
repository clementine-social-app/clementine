"""Two-tier photo upload + personal visibility + Match-Wall consent gating."""

from __future__ import annotations

import asyncio
import base64
import binascii
import uuid
from typing import Any, Optional

from fastapi import HTTPException, status

from config import (
    MATCH_WALL_PHOTO_BUCKET,
    MAX_MATCH_WALL_PHOTOS,
    MAX_PHOTO_BYTES,
    MAX_PUBLIC_PHOTOS,
    PUBLIC_PHOTO_BUCKET,
    SIGNED_URL_TTL_SECONDS,
)
from services import cache_service
from db.storage_client import get_storage
from db.supabase_client import SupabaseClient
from utils.timing import time_op

ALLOWED_CONTENT_TYPES = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/png": ".png",
}
VISIBILITIES = {"hidden", "blurred", "public", "matches_only", "matches"}
_VISIBILITY_COLUMN_AVAILABLE: Optional[bool] = None


def _bucket_for_tier(tier: str) -> str:
    if tier == "public":
        return PUBLIC_PHOTO_BUCKET
    if tier == "match_wall":
        return MATCH_WALL_PHOTO_BUCKET
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="tier must be public or match_wall")


def _get_blurred_path(storage_path: str) -> str:
    parts = storage_path.split("/")
    if len(parts) == 2:
        return f"{parts[0]}/blur_{parts[1]}"
    return f"blur_{storage_path}"


def _extension_for_content_type(content_type: str) -> str:
    normalized = (content_type or "").split(";")[0].strip().lower()
    if normalized not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported content type. Use image/jpeg, image/webp, or image/png.",
        )
    return ALLOWED_CONTENT_TYPES[normalized]


def decode_base64_payload(data_base64: str) -> bytes:
    raw = data_base64.strip()
    if "," in raw and raw.lower().startswith("data:"):
        raw = raw.split(",", 1)[1]
    try:
        return base64.b64decode(raw, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid base64 image payload") from exc


async def _count_tier_photos(db: SupabaseClient, user_id: str, tier: str) -> int:
    return await db.count(
        "photos",
        {"user_id": f"eq.{user_id}", "tier": f"eq.{tier}", "select": "id"},
    )


async def _is_blocked(db: SupabaseClient, a: str, b: str) -> bool:
    forward, reverse = await asyncio.gather(
        db.select(
            "blocks",
            {"blocker_id": f"eq.{a}", "blocked_id": f"eq.{b}", "select": "blocker_id", "limit": "1"},
        ),
        db.select(
            "blocks",
            {"blocker_id": f"eq.{b}", "blocked_id": f"eq.{a}", "select": "blocker_id", "limit": "1"},
        ),
    )
    return bool(forward or reverse)


async def _get_user_flags(db: SupabaseClient, user_id: str) -> dict[str, Any]:
    rows = await db.select(
        "users",
        {"id": f"eq.{user_id}", "select": "id,username,is_panic_mode,is_banned", "limit": "1"},
    )
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return rows[0]


async def _find_match(db: SupabaseClient, user_a: str, user_b: str) -> Optional[dict[str, Any]]:
    forward, reverse = await asyncio.gather(
        db.select(
            "matches",
            {
                "user_a": f"eq.{user_a}",
                "user_b": f"eq.{user_b}",
                "select": "id,user_a,user_b,user_a_photo_consent,user_b_photo_consent",
                "limit": "1",
            },
        ),
        db.select(
            "matches",
            {
                "user_a": f"eq.{user_b}",
                "user_b": f"eq.{user_a}",
                "select": "id,user_a,user_b,user_a_photo_consent,user_b_photo_consent",
                "limit": "1",
            },
        ),
    )
    if forward:
        return forward[0]
    return reverse[0] if reverse else None


def _normalize_visibility(tier: str, visibility: Optional[str]) -> str:
    if tier == "public":
        return "public"
    value = (visibility or "blurred").lower().strip()
    if value in ("matches", "matches_only"):
        return "matches_only"
    if value not in VISIBILITIES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid visibility")
    return value


async def _insert_photo_row(db: SupabaseClient, payload: dict[str, Any]) -> dict[str, Any]:
    global _VISIBILITY_COLUMN_AVAILABLE
    if _VISIBILITY_COLUMN_AVAILABLE is False:
        payload = {k: v for k, v in payload.items() if k != "visibility"}
        rows = await db.insert("photos", payload)
        return rows[0]

    try:
        rows = await db.insert("photos", payload)
        _VISIBILITY_COLUMN_AVAILABLE = True
        return rows[0]
    except HTTPException as exc:
        detail = str(exc.detail)
        if "visibility" in detail and ("42703" in detail or "PGRST204" in detail or "does not exist" in detail):
            _VISIBILITY_COLUMN_AVAILABLE = False
            payload = {k: v for k, v in payload.items() if k != "visibility"}
            rows = await db.insert("photos", payload)
            return rows[0]
        raise


async def upload_photo(
    db: SupabaseClient,
    *,
    user_id: str,
    file_bytes: bytes,
    content_type: str,
    tier: str,
    position: int = 0,
    visibility: str = "hidden",
    blurred_bytes: Optional[bytes] = None,
) -> dict[str, Any]:
    with time_op("photo.upload_photo"):
        if tier not in ("public", "match_wall"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid photo tier")
    if position < 0 or position > 3:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="position must be 0–3")
    if not file_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty file")
    if len(file_bytes) > MAX_PHOTO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Photo exceeds {MAX_PHOTO_BYTES} bytes after compression",
        )

    visibility = _normalize_visibility(tier, visibility)
    ext = _extension_for_content_type(content_type)
    # Validate the public derivative before writing the private original.  This
    # prevents an incomplete upload from leaving an orphaned personal object.
    if tier == "match_wall":
        if not blurred_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Personal photo uploads require a blurred preview.",
            )
        if len(blurred_bytes) > MAX_PHOTO_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Blurred preview exceeds {MAX_PHOTO_BYTES} bytes",
            )
    limit = MAX_PUBLIC_PHOTOS if tier == "public" else MAX_MATCH_WALL_PHOTOS
    existing = await _count_tier_photos(db, user_id, tier)
    if existing >= limit:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Max {limit} {tier} photos allowed",
        )

    bucket = _bucket_for_tier(tier)
    storage = get_storage(db)
    await storage.ensure_bucket(bucket, public=(tier == "public"))

    storage_path = f"{user_id}/{uuid.uuid4().hex}{ext}"
    await storage.upload_object(
        bucket,
        storage_path,
        file_bytes,
        content_type.split(";")[0].strip().lower(),
    )

    if tier == "match_wall":
        # A personal image must never be copied into the public bucket unchanged.
        # The client creates this intentionally low-resolution, blurred derivative
        # before upload; discovery and locked profile views only ever use it.
        await storage.ensure_bucket(PUBLIC_PHOTO_BUCKET, public=True)
        blurred_path = _get_blurred_path(storage_path)
        await storage.upload_object(
            PUBLIC_PHOTO_BUCKET,
            blurred_path,
            blurred_bytes,
            "image/jpeg",
        )

    photo = await _insert_photo_row(
        db,
        {
            "user_id": user_id,
            "storage_path": storage_path,
            "tier": tier,
            "visibility": visibility,
            "position": position,
        },
    )
    if tier == "public":
        url = storage.public_url(bucket, storage_path)
    else:
        # Owner always gets a signed URL back for personal photos.
        url = await storage.create_signed_url(bucket, storage_path, SIGNED_URL_TTL_SECONDS)

    return {
        "id": photo["id"],
        "user_id": str(user_id),
        "tier": tier,
        "position": photo.get("position", position),
        "visibility": photo.get("visibility", visibility),
        "storage_path": storage_path,
        "url": url,
    }


async def delete_photo(db: SupabaseClient, *, user_id: str, photo_id: str) -> dict[str, str]:
    rows = await db.select(
        "photos",
        {
            "id": f"eq.{photo_id}",
            "user_id": f"eq.{user_id}",
            "select": "id,storage_path,tier",
            "limit": "1",
        },
    )
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")
    photo = rows[0]
    storage = get_storage(db)
    await storage.delete_object(_bucket_for_tier(photo["tier"]), photo["storage_path"])
    if photo["tier"] == "match_wall":
        await storage.delete_object(PUBLIC_PHOTO_BUCKET, _get_blurred_path(photo["storage_path"]))
    await db.delete("photos", {"id": f"eq.{photo_id}"})
    return {"status": "deleted", "photo_id": photo_id}


async def get_authorized_photos_for_viewer(
    db: SupabaseClient,
    *,
    target_user_id: str,
    viewer_user_id: str,
) -> dict[str, Any]:
    with time_op("photo.get_authorized_photos_for_viewer"):
        is_self = target_user_id == viewer_user_id
        photos_task = db.select(
            "photos",
            {
                "user_id": f"eq.{target_user_id}",
                "select": "*",
                "order": "position.asc,created_at.asc",
            },
        )

        if is_self:
            target, photos = await asyncio.gather(
                _get_user_flags(db, target_user_id),
                photos_task,
            )
            viewer = target
        else:
            target, viewer, photos = await asyncio.gather(
                _get_user_flags(db, target_user_id),
                _get_user_flags(db, viewer_user_id),
                photos_task,
            )

        if target.get("is_banned"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

        empty = {
            "target_user_id": str(target_user_id),
            "owner_user_id": str(target_user_id),
            "viewer_user_id": str(viewer_user_id),
            "viewer_username": viewer.get("username"),
            "watermark": viewer.get("username"),
            "public": [],
            "personality": [],
            "match_wall_unlocked": False,
            "match_wall_count": 0,
            "match_wall": [],
            "personal": [],
            "hidden": True,
        }
        if not is_self and (target.get("is_panic_mode") or viewer.get("is_panic_mode")):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User unavailable due to panic mode")
        if not is_self and await _is_blocked(db, viewer_user_id, target_user_id):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is blocked")

        # Fail closed: never leak another user's rows even if the query is wrong.
        photos = [p for p in photos if str(p.get("user_id")) == str(target_user_id)]
        storage = get_storage(db)
        # Fetch target profile for personal_photo_visibility mode
        target_prof_rows = await db.select("profiles", {"user_id": f"eq.{target_user_id}", "select": "personal_photo_visibility", "limit": "1"})
        target_mode = (target_prof_rows[0].get("personal_photo_visibility") if target_prof_rows else "blurred") or "blurred"
        target_mode = target_mode.lower()

        target_granted = False
        has_match = False
        if not is_self:
            match = await _find_match(db, viewer_user_id, target_user_id)
            if match and not viewer.get("is_panic_mode"):
                has_match = True
                if str(match["user_a"]) == target_user_id:
                    target_granted = bool(match.get("user_a_photo_consent"))
                else:
                    target_granted = bool(match.get("user_b_photo_consent"))

        unlocked = is_self or target_mode == "public" or (target_mode == "matches_only" and has_match) or (target_mode == "blurred" and target_granted)

        personality: list[dict[str, Any]] = []
        personal: list[dict[str, Any]] = []
        locked_personal = 0
        sign_jobs: list[tuple[dict[str, Any], str]] = []

        for photo in photos:
            tier = photo.get("tier")
            visibility = photo.get("visibility") or ("public" if tier == "public" else "hidden")
            owner = str(photo.get("user_id") or target_user_id)

            if tier == "public":
                item = {
                    "id": photo["id"],
                    "user_id": owner,
                    "tier": "public",
                    "position": photo["position"],
                    "visibility": "public",
                    "url": storage.public_url(PUBLIC_PHOTO_BUCKET, photo["storage_path"]),
                    "locked": False,
                    "is_blurred": False,
                    "presentation": "public",
                }
                personality.append(item)
                continue

            if tier != "match_wall":
                continue

            # Personal photos
            if unlocked:
                item = {
                    "id": photo["id"],
                    "user_id": owner,
                    "tier": "match_wall",
                    "position": photo["position"],
                    "visibility": visibility,
                    "url": None,
                    "locked": False,
                    "is_blurred": False,
                    "presentation": "clear",
                }
                personal.append(item)
                sign_jobs.append((item, photo["storage_path"]))
            else:
                locked_personal += 1
                blurred_url = storage.public_url(PUBLIC_PHOTO_BUCKET, _get_blurred_path(photo["storage_path"]))
                personal.append(
                    {
                        "id": photo["id"],
                        "user_id": owner,
                        "tier": "match_wall",
                        "position": photo["position"],
                        "visibility": visibility,
                        "url": blurred_url,
                        "locked": True,
                        "is_blurred": True,
                        "presentation": "blurred",
                    }
                )

        if sign_jobs:
            urls = await asyncio.gather(
                *[
                    storage.create_signed_url(MATCH_WALL_PHOTO_BUCKET, path, SIGNED_URL_TTL_SECONDS)
                    for _, path in sign_jobs
                ]
            )
            for (item, _), url in zip(sign_jobs, urls):
                item["url"] = url

        clear_personal = [p for p in personal if not p["locked"]]

        return {
            "target_user_id": str(target_user_id),
            "owner_user_id": str(target_user_id),
            "viewer_user_id": str(viewer_user_id),
            "viewer_username": viewer.get("username"),
            "watermark": viewer.get("username"),
            "personal_photo_visibility": target_mode,
            # Backward-compatible keys used by verify_iter2 / older UI:
            "public": personality,
            "match_wall_unlocked": unlocked,
            "match_wall_count": len([p for p in photos if p.get("tier") == "match_wall"]),
            "match_wall": clear_personal if unlocked else [],
            "has_match": has_match,
            # New clearer keys:
            "personality": personality,
            "personal": personal,
            "personal_locked_count": locked_personal,
            "hidden": False,
        }


async def toggle_match_photo_consent(
    db: SupabaseClient,
    *,
    match_id: str,
    user_id: str,
    consent: bool,
    kv: Optional[Any] = None,
) -> dict[str, Any]:
    rows = await db.select(
        "matches",
        {
            "id": f"eq.{match_id}",
            "select": "id,user_a,user_b,user_a_photo_consent,user_b_photo_consent",
            "limit": "1",
        },
    )
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
    match = rows[0]
    if user_id == match["user_a"]:
        field = "user_a_photo_consent"
    elif user_id == match["user_b"]:
        field = "user_b_photo_consent"
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a participant in this match")

    updated = await db.update("matches", {"id": f"eq.{match_id}"}, {field: consent})
    row = updated[0]
    mutual = bool(row.get("user_a_photo_consent") and row.get("user_b_photo_consent"))

    if kv:
        await cache_service.bump_user_version(kv, [match["user_a"], match["user_b"]])

    return {
        "match_id": match_id,
        "user_a_photo_consent": bool(row.get("user_a_photo_consent")),
        "user_b_photo_consent": bool(row.get("user_b_photo_consent")),
        "mutual_consent": mutual,
    }


async def list_own_photos(db: SupabaseClient, user_id: str) -> dict[str, Any]:
    with time_op("photo.list_own_photos"):
        return await get_authorized_photos_for_viewer(
            db,
            target_user_id=user_id,
            viewer_user_id=user_id,
        )
