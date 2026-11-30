"""
Functional verification for Iteration 7 (Photo Upload & 3-Mode Personal Photo Visibility).

Requires:
  - Worker dev server running (e.g. npx wrangler dev)
  - SUPABASE_URL + SUPABASE_SERVICE_KEY available (from env or .dev.vars)
"""

from __future__ import annotations

import asyncio
import atexit
import base64
import os
import sys
import uuid
from pathlib import Path

import httpx

BASE_URL = os.environ.get("CLEMENTINE_BASE_URL", "http://127.0.0.1:8787")

_cleanup_suffix: str | None = None
_CREDS: dict[str, str] = {}

_TINY_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a"
    "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIy"
    "MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAABAAEDASIA"
    "AhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAn/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFQEB"
    "AQAAAAAAAAAAAAAAAAAAAAX/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIQAxAAAAGfAP/E"
    "ABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAQUCf//EABQRAQAAAAAAAAAAAAAAAAAAAAD/2gAI"
    "AQMBAT8Bf//EABQRAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQIBAT8Bf//Z"
)


def fail(msg: str) -> None:
    print(f"FAIL: {msg}")
    sys.exit(1)


def _cleanup_test_users() -> None:
    """Delete every user this run created so reruns stay clean."""
    if not _cleanup_suffix:
        return
    url, key = _CREDS.get("url", ""), _CREDS.get("key", "")
    if not url or not key:
        return
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Prefer": "return=minimal",
        "User-Agent": "clementine-verify/1.0",
    }
    try:
        res = httpx.delete(
            f"{url}/rest/v1/users",
            headers=headers,
            params={"username": f"like.*_{_cleanup_suffix}"},
            timeout=30.0,
        )
        print(f"cleanup: removed test users ({res.status_code})")
    except Exception as exc:
        print(f"cleanup skipped: {exc}")


atexit.register(_cleanup_test_users)


def load_dev_vars() -> dict[str, str]:
    env: dict[str, str] = {}
    path = Path(__file__).resolve().parents[1] / ".dev.vars"
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


async def register(client: httpx.AsyncClient, username: str, password: str) -> dict:
    res = await client.post("/api/auth/register", json={"username": username, "password": password})
    if res.status_code != 200:
        fail(f"register {username}: {res.status_code} {res.text}")
    return res.json()


async def complete_profile(
    client: httpx.AsyncClient,
    token: str,
    *,
    display_name: str,
    gender: str,
    looking_for: str,
    personal_photo_visibility: str = "blurred",
) -> None:
    res = await client.put(
        "/api/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "display_name": display_name,
            "is_alias": True,
            "city": "Amman",
            "age": 25,
            "gender": gender,
            "looking_for": looking_for,
            "religious_background": "muslim_heritage",
            "same_background_only": False,
            "looking_age_min": 18,
            "looking_age_max": 50,
            "personal_photo_visibility": personal_photo_visibility,
            "intent_tags": ["serious"],
            "interests": ["☕ Specialty coffee", "📚 Reading", "🎬 Cinema", "🌙 Night drives"],
            "bio": "Testing iter7 photo visibility modes.",
        },
    )
    if res.status_code != 200:
        fail(f"profile: {res.status_code} {res.text}")


async def upload_photo(client: httpx.AsyncClient, token: str, tier: str, position: int = 0) -> dict:
    res = await client.post(
        "/api/photos/upload",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "tier": tier,
            "position": position,
            "content_type": "image/jpeg",
            "data_base64": base64.b64encode(_TINY_JPEG).decode("ascii"),
            **({"blurred_data_base64": base64.b64encode(_TINY_JPEG).decode("ascii")} if tier == "match_wall" else {}),
        },
    )
    if res.status_code != 200:
        fail(f"upload {tier} HTTP {res.status_code}: {res.text}")
    return res.json()


async def main() -> None:
    print(f"Verifying Iteration 7 (Photo Visibility & Upload) against {BASE_URL} ...")

    global _cleanup_suffix
    suffix = uuid.uuid4().hex[:8]
    _cleanup_suffix = suffix
    dev = load_dev_vars()
    supabase_url = (os.environ.get("SUPABASE_URL") or dev.get("SUPABASE_URL", "")).rstrip("/")
    service_key = os.environ.get("SUPABASE_SERVICE_KEY") or dev.get("SUPABASE_SERVICE_KEY", "")
    _CREDS["url"] = supabase_url
    _CREDS["key"] = service_key

    uname_a = f"iter7a_{suffix}"
    uname_b = f"iter7b_{suffix}"
    password = f"Passw0rd_{suffix}"

    async with httpx.AsyncClient(base_url=BASE_URL, timeout=60.0) as client:
        reg_a = await register(client, uname_a, password)
        reg_b = await register(client, uname_b, password)
        token_a = reg_a["access_token"]
        token_b = reg_b["access_token"]
        id_a = reg_a["user_id"]
        id_b = reg_b["user_id"]

        await complete_profile(client, token_a, display_name="UserA", gender="male", looking_for="female")
        await complete_profile(client, token_b, display_name="UserB", gender="female", looking_for="male")
        print("OK: Registered and completed profiles")

        # Upload 1 public/personality photo and 1 personal photo for User A
        pub_a = await upload_photo(client, token_a, "public", 0)
        wall_a = await upload_photo(client, token_a, "match_wall", 0)
        print(f"OK: Uploaded photos for User A (pub={pub_a['id']}, wall={wall_a['id']})")

        # =========================================================================
        # 1. Test Mode: 'public'
        # =========================================================================
        await complete_profile(client, token_a, display_name="UserA", gender="male", looking_for="female", personal_photo_visibility="public")
        prof_public = await client.get(f"/api/users/{id_a}/profile", headers={"Authorization": f"Bearer {token_b}"})
        if prof_public.status_code != 200:
            fail(f"GET profile 'public' failed: {prof_public.status_code}")
        p_pub = prof_public.json()
        if p_pub.get("personal_photo_visibility") != "public":
            fail(f"Expected mode 'public', got {p_pub.get('personal_photo_visibility')}")
        if p_pub.get("match_wall_unlocked") is not True:
            fail("Expected match_wall_unlocked True in public mode")
        photos_pub = p_pub.get("public_photos") or []
        if not photos_pub or photos_pub[0].get("tier") != "match_wall":
            fail(f"Expected personal photo FIRST in 'public' mode, got: {photos_pub}")
        print("OK: Mode 'public' passed - Personal photos ordered BEFORE personality photos")

        # =========================================================================
        # 2. Test Mode: 'matches_only'
        # =========================================================================
        await complete_profile(client, token_a, display_name="UserA", gender="male", looking_for="female", personal_photo_visibility="matches_only")
        # Non-matched viewer B
        prof_mo_no_match = await client.get(f"/api/users/{id_a}/profile", headers={"Authorization": f"Bearer {token_b}"})
        p_mo1 = prof_mo_no_match.json()
        if p_mo1.get("match_wall_unlocked") is not False:
            fail("Expected match_wall_unlocked False in matches_only when un-matched")
        photos_mo1 = p_mo1.get("public_photos") or []
        if any(photo.get("tier") == "match_wall" for photo in photos_mo1):
            fail(f"Expected personal photos omitted when un-matched in 'matches_only', got: {photos_mo1}")

        # Swipe to create match
        await client.post("/api/swipe", headers={"Authorization": f"Bearer {token_a}"}, json={"target_id": id_b, "direction": "like"})
        await client.post("/api/swipe", headers={"Authorization": f"Bearer {token_b}"}, json={"target_id": id_a, "direction": "like"})

        # Matched viewer B
        prof_mo_matched = await client.get(f"/api/users/{id_a}/profile", headers={"Authorization": f"Bearer {token_b}"})
        p_mo2 = prof_mo_matched.json()
        if p_mo2.get("match_wall_unlocked") is not True:
            fail("Expected match_wall_unlocked True in matches_only when matched")
        photos_mo2 = p_mo2.get("public_photos") or []
        if not photos_mo2 or photos_mo2[0].get("tier") != "match_wall":
            fail(f"Expected personal photo FIRST in 'matches_only' when matched, got: {photos_mo2}")
        print("OK: Mode 'matches_only' passed - Omitted for non-match, ordered FIRST when matched")

        # =========================================================================
        # 3. Test Mode: 'blurred' (default)
        # =========================================================================
        await complete_profile(client, token_a, display_name="UserA", gender="male", looking_for="female", personal_photo_visibility="blurred")

        # Matched but consent NOT granted by A
        prof_blurred_locked = await client.get(f"/api/users/{id_a}/profile", headers={"Authorization": f"Bearer {token_b}"})
        p_b1 = prof_blurred_locked.json()
        if p_b1.get("match_wall_unlocked") is not False:
            fail("Expected match_wall_unlocked False in 'blurred' mode when consent not granted")
        photos_b1 = p_b1.get("public_photos") or []
        if not photos_b1 or photos_b1[0].get("tier") != "public":
            fail(f"Expected personality photo FIRST in 'blurred' mode, got: {photos_b1}")
        if len(photos_b1) < 2 or photos_b1[1].get("locked") is not True:
            fail(f"Expected blurred personal placeholder SECOND in 'blurred' mode, got: {photos_b1}")

        # A grants photo consent to B
        swipe_match_id = p_b1.get("match_id")
        await client.post(f"/api/matches/{swipe_match_id}/photo-consent", headers={"Authorization": f"Bearer {token_a}"}, json={"grant": True})

        # Matched and consent GRANTED by A
        prof_blurred_unlocked = await client.get(f"/api/users/{id_a}/profile", headers={"Authorization": f"Bearer {token_b}"})
        p_b2 = prof_blurred_unlocked.json()
        if p_b2.get("match_wall_unlocked") is not True:
            fail("Expected match_wall_unlocked True in 'blurred' mode when consent granted")
        photos_b2 = p_b2.get("public_photos") or []
        if photos_b2[0].get("tier") != "public" or photos_b2[1].get("tier") != "match_wall" or photos_b2[1].get("locked") is not False:
            fail(f"Expected personality photo FIRST followed by unblurred personal photo SECOND in 'blurred' mode, got: {photos_b2}")
        print("OK: Mode 'blurred' passed - Personality photos FIRST, followed by personal item (blurred when locked, unblurred when consented)")

    print("SUCCESS: Iteration 7 verification passed!")


if __name__ == "__main__":
    asyncio.run(main())
