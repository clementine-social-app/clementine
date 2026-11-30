"""Admin-only operations: login, user directory, user deletion, full wipe."""

from __future__ import annotations

import asyncio
import hmac
import uuid
from typing import Any, Optional

from fastapi import HTTPException, status

from config import AdminSettings, get_app_settings
from db.storage_client import StorageClient
from db.supabase_client import SupabaseClient
from services import auth_service, cache_service
from utils.timing import time_op

ADMIN_TOKEN_TTL_SECONDS = 12 * 60 * 60
RESET_CONFIRMATION = "RESET CLEMENTINE"
_PAGE = 1000

# (table, always-true filter) in FK-safe order; PostgREST requires a filter on DELETE.
_WIPE_ORDER = (
    ("messages", "id"),
    ("matches", "id"),
    ("swipes", "actor_id"),
    ("blocks", "blocker_id"),
    ("photos", "id"),
    ("profiles", "user_id"),
    ("invite_codes", "code"),
    ("users", "id"),
)


def _safe_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def login(admin: AdminSettings, username: str, password: str, jwt_secret: str) -> str:
    # Evaluate both comparisons so timing doesn't reveal which field was wrong.
    user_ok = _safe_equals(username, admin.username)
    pass_ok = _safe_equals(password, admin.password)
    if not (user_ok and pass_ok and admin.password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    return auth_service.create_access_token(
        user_id="admin",
        username=admin.username,
        jwt_secret=jwt_secret,
        ttl_seconds=ADMIN_TOKEN_TTL_SECONDS,
        extra_claims={"role": "admin"},
    )


def verify_admin_token(token: str, jwt_secret: str) -> dict[str, Any]:
    payload = auth_service.decode_access_token(token, jwt_secret)
    if payload.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return payload


def _parse_user_id(user_id: str) -> str:
    try:
        return str(uuid.UUID(user_id))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found") from exc


async def list_users(db: SupabaseClient) -> list[dict[str, Any]]:
    users: list[dict[str, Any]] = []
    offset = 0
    while True:
        rows = await db.select(
            "users",
            {
                "select": "id,username,is_panic_mode,created_at,profiles(display_name,age,city,gender)",
                "order": "created_at.desc,id.desc",
                "limit": str(_PAGE),
                "offset": str(offset),
            },
        )
        users.extend(rows)
        if len(rows) < _PAGE:
            break
        offset += _PAGE

    result = []
    for row in users:
        profile = row.get("profiles") or {}
        if isinstance(profile, list):
            profile = profile[0] if profile else {}
        result.append(
            {
                "user_id": row["id"],
                "username": row["username"],
                "display_name": profile.get("display_name"),
                "age": profile.get("age"),
                "city": profile.get("city"),
                "gender": profile.get("gender"),
                "is_panic_mode": bool(row.get("is_panic_mode")),
                "created_at": row["created_at"],
            }
        )
    return result


async def get_user_details(
    db: SupabaseClient,
    storage: StorageClient,
    user_id: str,
) -> dict[str, Any]:
    with time_op("admin.get_user_details"):
        uid = _parse_user_id(user_id)
        app = get_app_settings()

        user_rows, profile_rows, photos_rows, matches_as_a, matches_as_b, swipes_out, swipes_in, blocks_out, blocks_in, invites_rows = await asyncio.gather(
            db.select("users", {"id": f"eq.{uid}", "select": "id,username,invited_by,is_panic_mode,is_banned,created_at", "limit": "1"}),
            db.select("profiles", {"user_id": f"eq.{uid}", "select": "*", "limit": "1"}),
            db.select("photos", {"user_id": f"eq.{uid}", "select": "*", "order": "position.asc,created_at.asc"}),
            db.select("matches", {"user_a": f"eq.{uid}", "select": "*"}),
            db.select("matches", {"user_b": f"eq.{uid}", "select": "*"}),
            db.select("swipes", {"actor_id": f"eq.{uid}", "select": "target_id,direction,created_at"}),
            db.select("swipes", {"target_id": f"eq.{uid}", "select": "actor_id,direction,created_at"}),
            db.select("blocks", {"blocker_id": f"eq.{uid}", "select": "blocked_id,created_at"}),
            db.select("blocks", {"blocked_id": f"eq.{uid}", "select": "blocker_id,created_at"}),
            db.select("invite_codes", {"created_by": f"eq.{uid}", "select": "code,used_by,used_at"}),
        )

        if not user_rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

        user = user_rows[0]
        profile = profile_rows[0] if profile_rows else {}

        # Photos with preview URLs
        photo_items = []
        sign_jobs = []
        for photo in photos_rows:
            tier = photo.get("tier")
            storage_path = photo.get("storage_path")
            item = {
                "id": photo.get("id"),
                "tier": tier,
                "position": photo.get("position", 0),
                "visibility": photo.get("visibility") or ("public" if tier == "public" else "hidden"),
                "storage_path": storage_path,
                "created_at": photo.get("created_at"),
                "url": None,
            }
            if tier == "public":
                item["url"] = storage.public_url(app.public_photo_bucket, storage_path)
            elif tier == "match_wall":
                sign_jobs.append((item, storage_path))
            photo_items.append(item)

        if sign_jobs:
            signed_urls = await asyncio.gather(
                *[storage.create_signed_url(app.match_wall_photo_bucket, path, 3600) for _, path in sign_jobs]
            )
            for (item, _), url in zip(sign_jobs, signed_urls):
                item["url"] = url

        # Matches with partner usernames
        all_matches = matches_as_a + matches_as_b
        partner_ids = list({str(m["user_b"] if str(m["user_a"]) == uid else m["user_a"]) for m in all_matches})
        partner_users = {}
        if partner_ids:
            p_rows = await db.select("users", {"id": f"in.({','.join(partner_ids)})", "select": "id,username"})
            partner_users = {str(u["id"]): u.get("username") for u in p_rows}

        matches_list = []
        for m in all_matches:
            is_a = str(m["user_a"]) == uid
            partner_id = str(m["user_b"] if is_a else m["user_a"])
            matches_list.append({
                "id": m.get("id"),
                "partner_id": partner_id,
                "partner_username": partner_users.get(partner_id) or "Unknown",
                "my_consent": bool(m.get("user_a_photo_consent") if is_a else m.get("user_b_photo_consent")),
                "partner_consent": bool(m.get("user_b_photo_consent") if is_a else m.get("user_a_photo_consent")),
                "created_at": m.get("created_at"),
            })

        # Swipes summary
        likes_sent = sum(1 for s in swipes_out if s.get("direction") == "like")
        passes_sent = sum(1 for s in swipes_out if s.get("direction") == "pass")
        likes_received = sum(1 for s in swipes_in if s.get("direction") == "like")

        return {
            "user": user,
            "profile": profile,
            "photos": photo_items,
            "matches": matches_list,
            "swipes_summary": {
                "total_sent": len(swipes_out),
                "likes_sent": likes_sent,
                "passes_sent": passes_sent,
                "likes_received": likes_received,
            },
            "blocks_summary": {
                "blocked_users_count": len(blocks_out),
                "blocked_by_count": len(blocks_in),
            },
            "invite_codes": invites_rows,
        }


async def _purge_bucket(storage: StorageClient, bucket: str, prefix: str = "") -> None:
    paths = await storage.list_objects(bucket, prefix)
    if paths:
        await storage.delete_objects(bucket, paths)


async def _purge_buckets(storage: StorageClient, prefix: str = "") -> None:
    app = get_app_settings()
    await asyncio.gather(
        _purge_bucket(storage, app.public_photo_bucket, prefix),
        _purge_bucket(storage, app.match_wall_photo_bucket, prefix),
    )


async def delete_user(
    db: SupabaseClient,
    storage: StorageClient,
    user_id: str,
    kv: Optional[Any] = None,
) -> dict[str, Any]:
    uid = _parse_user_id(user_id)
    if not await db.select("users", {"id": f"eq.{uid}", "select": "id", "limit": "1"}):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    await _purge_buckets(storage, uid)

    matches = await db.select(
        "matches",
        {"select": "id,user_a,user_b", "or": f"(user_a.eq.{uid},user_b.eq.{uid})"},
    )
    match_ids = [m["id"] for m in matches]
    partners = {p for m in matches for p in (m["user_a"], m["user_b"]) if p != uid}

    if match_ids:
        await db.delete_where("messages", {"match_id": f"in.({','.join(match_ids)})"})
    await db.delete_where("messages", {"sender_id": f"eq.{uid}"})
    await db.delete_where("matches", {"or": f"(user_a.eq.{uid},user_b.eq.{uid})"})
    await db.delete_where("swipes", {"or": f"(actor_id.eq.{uid},target_id.eq.{uid})"}, key="actor_id")
    await db.delete_where("blocks", {"or": f"(blocker_id.eq.{uid},blocked_id.eq.{uid})"}, key="blocker_id")
    await db.delete_where("photos", {"user_id": f"eq.{uid}"})
    await db.delete_where("profiles", {"user_id": f"eq.{uid}"}, key="user_id")
    await db.delete_where("invite_codes", {"created_by": f"eq.{uid}"}, key="code")
    await db.delete_where("users", {"id": f"eq.{uid}"})

    auth_service.invalidate_user_cache(uid)
    await cache_service.bump_user_version(kv, [uid, *partners])
    return {"deleted": True, "user_id": uid}


async def reset_all(db: SupabaseClient, storage: StorageClient) -> dict[str, bool]:
    await _purge_buckets(storage)
    for table, column in _WIPE_ORDER:
        await db.delete_where(table, {column: "not.is.null"}, key=column)
    auth_service.invalidate_user_cache()
    return {"reset": True}
