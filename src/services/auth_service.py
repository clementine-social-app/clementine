"""Anonymous username/password auth, invite gating, and JWT sessions."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config import OPEN_REGISTRATION_LIMIT, Settings, get_config
from db.supabase_client import SupabaseClient
from utils.timing import time_op

PBKDF2_ITERATIONS = 120_000
JWT_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
INVITE_CODES_PER_USER = 3

_bearer = HTTPBearer(auto_error=False)

# Short-lived per-isolate cache — local Supabase RTT is ~1s+, so skip repeat lookups.
_USER_CACHE_TTL_SECONDS = 45.0
_user_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def invalidate_user_cache(user_id: Optional[str] = None) -> None:
    """Drop one (or all) entries from the per-isolate user lookup cache."""
    if user_id is None:
        _user_cache.clear()
    else:
        _user_cache.pop(user_id, None)


async def get_settings(request: Request) -> Settings:
    # Must be async: sync Depends() uses a threadpool, which Pyodide cannot start.
    return get_config(getattr(request.state, "env", None))


async def get_db(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> SupabaseClient:
    return SupabaseClient(settings.supabase_url, settings.supabase_service_key)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algo, iterations_s, salt, digest = password_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iterations_s)
    except (ValueError, AttributeError):
        return False

    candidate = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return hmac.compare_digest(candidate, digest)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def create_access_token(
    *,
    user_id: str,
    username: str,
    jwt_secret: str,
    ttl_seconds: int = JWT_TTL_SECONDS,
    extra_claims: Optional[dict[str, Any]] = None,
) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    now = int(time.time())
    payload = {
        **(extra_claims or {}),
        "sub": user_id,
        "username": username,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    header_segment = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_segment = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_segment}.{payload_segment}".encode("ascii")
    signature = hmac.new(jwt_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_segment}.{payload_segment}.{_b64url_encode(signature)}"


def decode_access_token(token: str, jwt_secret: str) -> dict[str, Any]:
    try:
        header_segment, payload_segment, signature_segment = token.split(".")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token") from exc

    signing_input = f"{header_segment}.{payload_segment}".encode("ascii")
    expected = hmac.new(jwt_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    actual = _b64url_decode(signature_segment)
    if not hmac.compare_digest(expected, actual):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token signature")

    try:
        payload = json.loads(_b64url_decode(payload_segment))
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload") from exc

    exp = payload.get("exp")
    if not isinstance(exp, int) or exp < int(time.time()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired")
    if not payload.get("sub"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token subject")
    return payload


def generate_invite_code() -> str:
    # Short, unambiguous uppercase codes for easy sharing.
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


async def count_users(db: SupabaseClient) -> int:
    return await db.count("users")


async def get_unused_invite(db: SupabaseClient, code: str) -> Optional[dict[str, Any]]:
    rows = await db.select(
        "invite_codes",
        {
            "code": f"eq.{code}",
            "used_by": "is.null",
            "select": "code,created_by,used_by,used_at",
            "limit": "1",
        },
    )
    return rows[0] if rows else None


async def create_invite_codes_for_user(db: SupabaseClient, user_id: str, count: int = INVITE_CODES_PER_USER) -> list[str]:
    codes: list[str] = []
    rows: list[dict[str, str]] = []
    for _ in range(count):
        code = generate_invite_code()
        codes.append(code)
        rows.append({"code": code, "created_by": user_id})
    await db.insert("invite_codes", rows)
    return codes


async def register_user(
    db: SupabaseClient,
    *,
    username: str,
    password: str,
    invite_code: Optional[str],
    jwt_secret: str,
) -> dict[str, Any]:
    with time_op("auth.register_user"):
        existing = await db.select(
            "users",
            {"username": f"eq.{username}", "select": "id", "limit": "1"},
        )
        if existing:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already taken")

        total_users = await count_users(db)
        invited_by: Optional[str] = None
        invite_row: Optional[dict[str, Any]] = None

        if total_users >= OPEN_REGISTRATION_LIMIT:
            if not invite_code:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Invite code required: community is invite-only after 50 users",
                )
            invite_row = await get_unused_invite(db, invite_code.strip())
            if not invite_row:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or already used invite code")
            invited_by = invite_row["created_by"]
        elif invite_code:
            # Optional invite during open registration still links accountability when valid.
            invite_row = await get_unused_invite(db, invite_code.strip())
            if invite_row:
                invited_by = invite_row["created_by"]
            # Invalid optional codes are ignored during open registration.

        password_hash = hash_password(password)
        user_payload: dict[str, Any] = {
            "username": username,
            "password_hash": password_hash,
            "is_panic_mode": False,
            "is_banned": False,
        }
        if invited_by:
            user_payload["invited_by"] = invited_by

        created = await db.insert("users", user_payload)
        user = created[0]
        user_id = user["id"]

        # Default profile row using only base columns so registration works even
        # before the iter-1 profile migration is applied. Onboarding overwrites later.
        await db.insert(
            "profiles",
            {
                "user_id": user_id,
                "is_alias": True,
                "city": "Other",
                "lifestyle_tags": {},
            },
        )

        if invite_row:
            await db.update(
                "invite_codes",
                {"code": f"eq.{invite_row['code']}"},
                {
                    "used_by": user_id,
                    "used_at": datetime.now(timezone.utc).isoformat(),
                },
            )

        invite_codes = await create_invite_codes_for_user(db, user_id)
        access_token = create_access_token(user_id=user_id, username=username, jwt_secret=jwt_secret)

        return {
            "access_token": access_token,
            "user_id": user_id,
            "invite_codes": invite_codes,
        }


async def login_user(
    db: SupabaseClient,
    *,
    username: str,
    password: str,
    jwt_secret: str,
) -> dict[str, Any]:
    with time_op("auth.login_user"):
        rows = await db.select(
            "users",
            {
                "username": f"eq.{username}",
                "select": "id,username,password_hash,is_banned",
                "limit": "1",
            },
        )
        if not rows:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")

        user = rows[0]
        if user.get("is_banned"):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is banned")
        if not verify_password(password, user.get("password_hash", "")):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")

        access_token = create_access_token(
            user_id=user["id"],
            username=user["username"],
            jwt_secret=jwt_secret,
        )
        return {"access_token": access_token, "user_id": user["id"]}


async def verify_user_password(
    db: SupabaseClient,
    user_id: str,
    password: str,
) -> bool:
    rows = await db.select(
        "users",
        {
            "id": f"eq.{user_id}",
            "select": "password_hash",
            "limit": "1",
        },
    )
    if not rows:
        return False
    return verify_password(password, rows[0].get("password_hash", ""))


async def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    settings: Settings = Depends(get_settings),
    db: SupabaseClient = Depends(get_db),
) -> dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")

    payload = decode_access_token(credentials.credentials, settings.jwt_secret)
    if payload.get("role") == "admin":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    user_id = payload["sub"]

    now = time.time()
    cached = _user_cache.get(user_id)
    if cached and (now - cached[0]) < _USER_CACHE_TTL_SECONDS:
        user = cached[1]
    else:
        rows = await db.select(
            "users",
            {
                "id": f"eq.{user_id}",
                "select": "id,username,is_panic_mode,is_banned,created_at",
                "limit": "1",
            },
        )
        if not rows:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
        user = rows[0]
        _user_cache[user_id] = (now, user)

    if user.get("is_banned"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is banned")

    request.state.user = user
    return user


async def get_me_payload(db: SupabaseClient, user: dict[str, Any]) -> dict[str, Any]:
    with time_op("auth.get_me_payload"):
        user_id = user["id"]
        user_rows, invites, profiles = await asyncio.gather(
            db.select(
                "users",
                {
                    "id": f"eq.{user_id}",
                    "select": "id,username,is_panic_mode,is_banned",
                    "limit": "1",
                },
            ),
            db.select(
                "invite_codes",
                {
                    "created_by": f"eq.{user_id}",
                    "used_by": "is.null",
                    "select": "code",
                    "order": "code.asc",
                },
            ),
            db.select(
                "profiles",
                {
                    "user_id": f"eq.{user_id}",
                    "select": "*",
                    "limit": "1",
                },
            ),
        )
        is_panic = user_rows[0].get("is_panic_mode") if user_rows else user.get("is_panic_mode")
        is_banned = user_rows[0].get("is_banned") if user_rows else user.get("is_banned")
        username = user_rows[0].get("username") if user_rows else user.get("username")
        return {
            "user_id": user_id,
            "username": username,
            "is_panic_mode": bool(is_panic),
            "is_banned": bool(is_banned),
            "invite_codes": [row["code"] for row in invites if isinstance(row, dict) and row.get("code")],
            "profile": profiles[0] if profiles else None,
        }


async def upsert_profile(
    db: SupabaseClient,
    user_id: str,
    data: dict[str, Any],
) -> dict[str, Any]:
    with time_op("profile.upsert_profile"):
        payload = {
            "user_id": user_id,
            "display_name": data.get("display_name"),
            "is_alias": data.get("is_alias", True),
            "city": data["city"],
            "age": data["age"],
            "gender": data["gender"],
            "looking_for": data["looking_for"],
            "religious_background": data.get("religious_background"),
            "same_background_only": data.get("same_background_only", False),
            "looking_age_min": data.get("looking_age_min", 18),
            "looking_age_max": data.get("looking_age_max", 50),
            "personal_photo_visibility": data.get("personal_photo_visibility", "blurred"),
            "intent_tags": data.get("intent_tags") or [],
            "smoker": data.get("smoker"),
            "drinker": data.get("drinker"),
            "pets": data.get("pets") or [],
            "favorite_songs": data.get("favorite_songs") or [],
            "interests": data.get("interests") or [],
            "bio": data.get("bio"),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        existing = await db.select(
            "profiles",
            {"user_id": f"eq.{user_id}", "select": "user_id", "limit": "1"},
        )
    async def _write(row: dict[str, Any]) -> dict[str, Any]:
        if existing:
            updated = await db.update("profiles", {"user_id": f"eq.{user_id}"}, row)
            return updated[0]
        created = await db.insert("profiles", row)
        return created[0]

    try:
        return await _write(payload)
    except HTTPException as exc:
        detail = str(exc.detail)
        if "looking_age_" in detail and (
            "42703" in detail or "does not exist" in detail or "PGRST204" in detail
        ):
            # Older DBs before age-range migration: save the rest of the profile.
            slim = {k: v for k, v in payload.items() if not k.startswith("looking_age_")}
            try:
                return await _write(slim)
            except HTTPException:
                pass
        if "42703" in detail or "does not exist" in detail or "PGRST204" in detail:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Profile columns are missing in Supabase. "
                    "Run supabase/migrations/20261116_iter1_profile_fields.sql and "
                    "supabase/migrations/20261116_looking_age_range.sql, then retry."
                ),
            ) from exc
        raise
