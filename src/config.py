"""Environment secrets + tunable app settings (single source of truth)."""

from __future__ import annotations

import configparser
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel

# Bundled fallback for Cloudflare Workers (no reliable filesystem reads).
_EMBEDDED_APP_PROPERTIES = """
[limits]
invite_required_threshold = 50
daily_swipe_limit = 20
max_public_photos = 4
max_match_wall_photos = 4
min_interests = 0
max_interests = 20

[photos]
public_bucket = public-photos
match_wall_bucket = match-wall-photos
max_photo_bytes = 2097152
signed_url_ttl_seconds = 900

[discovery]
default_limit = 15
max_limit = 30

[admin]
username =
password =
"""


class AdminSettings(BaseModel):
    username: str = ""
    password: str = ""


class AppSettings(BaseModel):
    invite_required_threshold: int = 50
    daily_swipe_limit: int = 20
    max_public_photos: int = 4
    max_match_wall_photos: int = 4
    min_interests: int = 0
    max_interests: int = 20
    public_photo_bucket: str = "public-photos"
    match_wall_photo_bucket: str = "match-wall-photos"
    max_photo_bytes: int = 2 * 1024 * 1024
    signed_url_ttl_seconds: int = 15 * 60
    discovery_default_limit: int = 15
    discovery_max_limit: int = 30
    admin: AdminSettings = AdminSettings()


class Settings(BaseModel):
    supabase_url: str
    supabase_service_key: str
    jwt_secret: str


def _load_properties_text() -> str:
    candidates = [
        Path(__file__).resolve().parent.parent / "config" / "app.properties",
        Path.cwd() / "config" / "app.properties",
    ]
    for path in candidates:
        try:
            if path.is_file():
                return path.read_text(encoding="utf-8")
        except Exception:
            continue
    return _EMBEDDED_APP_PROPERTIES


@lru_cache(maxsize=1)
def get_app_settings() -> AppSettings:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(_load_properties_text())
    limits = parser["limits"] if parser.has_section("limits") else {}
    photos = parser["photos"] if parser.has_section("photos") else {}
    discovery = parser["discovery"] if parser.has_section("discovery") else {}
    admin = parser["admin"] if parser.has_section("admin") else {}
    return AppSettings(
        invite_required_threshold=int(limits.get("invite_required_threshold", 50)),
        daily_swipe_limit=int(limits.get("daily_swipe_limit", 20)),
        max_public_photos=int(limits.get("max_public_photos", 4)),
        max_match_wall_photos=int(limits.get("max_match_wall_photos", 4)),
        min_interests=int(limits.get("min_interests", 0)),
        max_interests=int(limits.get("max_interests", 20)),
        public_photo_bucket=str(photos.get("public_bucket", "public-photos")),
        match_wall_photo_bucket=str(photos.get("match_wall_bucket", "match-wall-photos")),
        max_photo_bytes=int(photos.get("max_photo_bytes", 2097152)),
        signed_url_ttl_seconds=int(photos.get("signed_url_ttl_seconds", 900)),
        discovery_default_limit=int(discovery.get("default_limit", 15)),
        discovery_max_limit=int(discovery.get("max_limit", 30)),
        admin=AdminSettings(
            username=os.environ.get("ADMIN_USERNAME") or str(admin.get("username", "")),
            password=os.environ.get("ADMIN_PASSWORD") or str(admin.get("password", "")),
        ),
    )


# Back-compat module aliases (refreshed from app.properties).
OPEN_REGISTRATION_LIMIT = 50
INTERESTS_MIN = 0
INTERESTS_MAX = 20
PUBLIC_PHOTO_BUCKET = "public-photos"
MATCH_WALL_PHOTO_BUCKET = "match-wall-photos"
MAX_PUBLIC_PHOTOS = 4
MAX_MATCH_WALL_PHOTOS = 4
MAX_PHOTO_BYTES = 2 * 1024 * 1024
SIGNED_URL_TTL_SECONDS = 15 * 60


def _refresh_module_aliases() -> None:
    global OPEN_REGISTRATION_LIMIT, INTERESTS_MIN, INTERESTS_MAX
    global PUBLIC_PHOTO_BUCKET, MATCH_WALL_PHOTO_BUCKET
    global MAX_PUBLIC_PHOTOS, MAX_MATCH_WALL_PHOTOS, MAX_PHOTO_BYTES, SIGNED_URL_TTL_SECONDS
    app = get_app_settings()
    OPEN_REGISTRATION_LIMIT = app.invite_required_threshold
    INTERESTS_MIN = app.min_interests
    INTERESTS_MAX = app.max_interests
    PUBLIC_PHOTO_BUCKET = app.public_photo_bucket
    MATCH_WALL_PHOTO_BUCKET = app.match_wall_photo_bucket
    MAX_PUBLIC_PHOTOS = app.max_public_photos
    MAX_MATCH_WALL_PHOTOS = app.max_match_wall_photos
    MAX_PHOTO_BYTES = app.max_photo_bytes
    SIGNED_URL_TTL_SECONDS = app.signed_url_ttl_seconds


_refresh_module_aliases()


def _env_value(env: Optional[Any], key: str) -> str:
    if env is not None:
        if hasattr(env, key):
            return str(getattr(env, key) or "")
        if isinstance(env, dict):
            return str(env.get(key) or "")
    return os.environ.get(key, "")


def public_config_payload(env: Optional[Any] = None) -> dict[str, Any]:
    app = get_app_settings()
    return {
        "invite_required_threshold": app.invite_required_threshold,
        "daily_swipe_limit": app.daily_swipe_limit,
        "max_public_photos": app.max_public_photos,
        "max_match_wall_photos": app.max_match_wall_photos,
        "min_interests": app.min_interests,
        "max_interests": app.max_interests,
        "discovery_default_limit": app.discovery_default_limit,
        "supabase_url": _env_value(env, "SUPABASE_URL").rstrip("/"),
        "supabase_anon_key": _env_value(env, "SUPABASE_ANON_KEY"),
    }


def get_config(env: Optional[Any] = None) -> Settings:
    """
    Extract secret bindings from Cloudflare Worker `env` or process env.
    """
    supabase_url: Optional[str] = None
    supabase_service_key: Optional[str] = None
    jwt_secret: Optional[str] = None

    if env is not None:
        if hasattr(env, "SUPABASE_URL"):
            supabase_url = getattr(env, "SUPABASE_URL", None)
        elif isinstance(env, dict):
            supabase_url = env.get("SUPABASE_URL")

        if hasattr(env, "SUPABASE_SERVICE_KEY"):
            supabase_service_key = getattr(env, "SUPABASE_SERVICE_KEY", None)
        elif isinstance(env, dict):
            supabase_service_key = env.get("SUPABASE_SERVICE_KEY")

        if hasattr(env, "JWT_SECRET"):
            jwt_secret = getattr(env, "JWT_SECRET", None)
        elif isinstance(env, dict):
            jwt_secret = env.get("JWT_SECRET")

    if not supabase_url:
        supabase_url = os.environ.get("SUPABASE_URL", "")
    if not supabase_service_key:
        supabase_service_key = os.environ.get("SUPABASE_SERVICE_KEY", "")
    if not jwt_secret:
        jwt_secret = os.environ.get("JWT_SECRET", "")

    if not supabase_url:
        raise ValueError("SUPABASE_URL binding or environment variable is missing.")
    if not supabase_service_key:
        raise ValueError("SUPABASE_SERVICE_KEY binding or environment variable is missing.")
    if not jwt_secret:
        raise ValueError("JWT_SECRET binding or environment variable is missing.")

    return Settings(
        supabase_url=supabase_url.rstrip("/"),
        supabase_service_key=supabase_service_key,
        jwt_secret=jwt_secret,
    )
