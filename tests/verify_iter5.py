"""
Functional verification for Iteration 5 (iter-5-unified-profile-nav).

Requires:
  - Worker dev server running (e.g. npx wrangler dev)
  - SUPABASE_URL + SUPABASE_SERVICE_KEY available (from env or .dev.vars)
"""

from __future__ import annotations

import asyncio
import atexit
import os
import sys
import uuid
from pathlib import Path

import httpx

BASE_URL = os.environ.get("CLEMENTINE_BASE_URL", "http://127.0.0.1:8787")

_cleanup_suffix: str | None = None
_CREDS: dict[str, str] = {}


def fail(msg: str) -> None:
    print(f"FAIL: {msg}")
    sys.exit(1)


def _cleanup_test_users() -> None:
    """Delete every user this run created (cascades profiles/swipes/matches/blocks) so reruns stay clean."""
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
    city: str = "Amman",
    age: int = 26,
) -> None:
    res = await client.put(
        "/api/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "display_name": display_name,
            "is_alias": True,
            "city": city,
            "age": age,
            "gender": gender,
            "looking_for": looking_for,
            "religious_background": "muslim_heritage",
            "same_background_only": False,
            "looking_age_min": 18,
            "looking_age_max": 50,
            "intent_tags": ["serious"],
            "interests": ["☕ Specialty coffee", "📚 Reading", "🎬 Cinema", "🌙 Night drives"],
            "bio": "Testing unified full-profile endpoint.",
        },
    )
    if res.status_code != 200:
        fail(f"profile: {res.status_code} {res.text}")


async def main() -> None:
    print(f"Verifying Iteration 5 (iter-5-unified-profile-nav) against {BASE_URL} ...")

    global _cleanup_suffix
    suffix = uuid.uuid4().hex[:8]
    _cleanup_suffix = suffix
    dev = load_dev_vars()
    supabase_url = (os.environ.get("SUPABASE_URL") or dev.get("SUPABASE_URL", "")).rstrip("/")
    service_key = os.environ.get("SUPABASE_SERVICE_KEY") or dev.get("SUPABASE_SERVICE_KEY", "")
    _CREDS["url"] = supabase_url
    _CREDS["key"] = service_key

    uname_a = f"iter5a_{suffix}"
    uname_b = f"iter5b_{suffix}"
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
        print("OK: Registered and completed profiles for User A and User B")

        # =========================================================================
        # 1. GET /api/users/{target_id}/profile before matching
        # =========================================================================
        prof_res_1 = await client.get(
            f"/api/users/{id_b}/profile",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        if prof_res_1.status_code != 200:
            fail(f"GET /api/users/{id_b}/profile before match failed: {prof_res_1.status_code} {prof_res_1.text}")

        p1 = prof_res_1.json()
        if p1.get("display_name") != "UserB":
            fail(f"Expected display_name 'UserB', got {p1.get('display_name')}")
        if p1.get("match_wall_unlocked") is not False:
            fail(f"Expected match_wall_unlocked to be False before matching, got {p1.get('match_wall_unlocked')}")
        if p1.get("match_id") is not None:
            fail(f"Expected match_id to be None before matching, got {p1.get('match_id')}")
        print("OK: Step 1 passed - Full public profile returned with match_wall_unlocked: False before match")

        # =========================================================================
        # 2. Match and grant one-sided photo consent
        # =========================================================================
        swipe_a = await client.post(
            "/api/swipe",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"target_id": id_b, "direction": "like"},
        )
        if swipe_a.status_code != 200:
            fail(f"User A swipe like failed: {swipe_a.status_code} {swipe_a.text}")

        swipe_b = await client.post(
            "/api/swipe",
            headers={"Authorization": f"Bearer {token_b}"},
            json={"target_id": id_a, "direction": "like"},
        )
        if swipe_b.status_code != 200 or not swipe_b.json().get("matched"):
            fail(f"User B swipe like should create match: {swipe_b.status_code} {swipe_b.text}")

        match_id = swipe_b.json().get("match_id")
        if not match_id:
            fail("Expected match_id in swipe response")

        # User B grants photo consent (one-sided)
        consent_b = await client.post(
            f"/api/matches/{match_id}/photo-consent",
            headers={"Authorization": f"Bearer {token_b}"},
            json={"grant": True},
        )
        if consent_b.status_code != 200:
            fail(f"User B photo consent failed: {consent_b.status_code} {consent_b.text}")

        # Fetch profile of B from A's perspective
        prof_res_2 = await client.get(
            f"/api/users/{id_b}/profile",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        if prof_res_2.status_code != 200:
            fail(f"GET /api/users/{id_b}/profile after one-sided consent failed: {prof_res_2.status_code}")

        p2 = prof_res_2.json()
        if p2.get("partner_photo_consent") is not True:
            fail(f"Expected partner_photo_consent: True, got {p2.get('partner_photo_consent')}")
        if p2.get("my_photo_consent") is not False:
            fail(f"Expected my_photo_consent: False, got {p2.get('my_photo_consent')}")
        if p2.get("match_wall_unlocked") is not True:
            fail(f"Expected match_wall_unlocked: True when target granted consent, got {p2.get('match_wall_unlocked')}")

        # Fetch profile of A from B's perspective (A has not granted consent yet)
        prof_res_2_b = await client.get(
            f"/api/users/{id_a}/profile",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        p2_b = prof_res_2_b.json()
        if p2_b.get("partner_photo_consent") is not False:
            fail(f"Expected B seeing partner_photo_consent: False, got {p2_b.get('partner_photo_consent')}")
        if p2_b.get("match_wall_unlocked") is not False:
            fail(f"Expected B seeing match_wall_unlocked: False before A grants consent, got {p2_b.get('match_wall_unlocked')}")
        print("OK: Step 2 passed - Independent one-sided consent unlocks target's photos for viewer without affecting reverse access")

        # =========================================================================
        # 3. User A also grants photo consent & Safety exclusions (Panic Mode & Block)
        # =========================================================================
        consent_a = await client.post(
            f"/api/matches/{match_id}/photo-consent",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"grant": True},
        )
        if consent_a.status_code != 200:
            fail(f"User A photo consent failed: {consent_a.status_code} {consent_a.text}")

        prof_res_3 = await client.get(
            f"/api/users/{id_a}/profile",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        if prof_res_3.status_code != 200:
            fail(f"GET /api/users/{id_a}/profile after A consent failed: {prof_res_3.status_code}")

        p3 = prof_res_3.json()
        if p3.get("match_wall_unlocked") is not True:
            fail(f"Expected match_wall_unlocked: True for B viewing A after A grants consent, got {p3.get('match_wall_unlocked')}")
        if p3.get("match_id") != match_id:
            fail(f"Expected match_id '{match_id}', got '{p3.get('match_id')}'")
        print("OK: Step 3 passed - User A granting consent unlocks A's photos for B independently")

        # Panic Mode Exclusion Test
        await client.post(
            "/api/safety/panic",
            headers={"Authorization": f"Bearer {token_b}"},
            json={"enabled": True},
        )
        prof_res_panic = await client.get(
            f"/api/users/{id_b}/profile",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        if prof_res_panic.status_code not in (403, 404):
            fail(f"Expected 403 or 404 when target is in Panic Mode, got {prof_res_panic.status_code}")
        print("OK: Panic Mode exclusion returns 403/404 as expected")

        await client.post(
            "/api/safety/panic",
            headers={"Authorization": f"Bearer {token_b}"},
            json={"enabled": False},
        )

        # Block Exclusion Test
        block_res = await client.post(
            f"/api/safety/block/{id_b}",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        if block_res.status_code != 200:
            fail(f"Block failed: {block_res.status_code}")

        prof_res_blocked_1 = await client.get(
            f"/api/users/{id_b}/profile",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        prof_res_blocked_2 = await client.get(
            f"/api/users/{id_a}/profile",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        if prof_res_blocked_1.status_code not in (403, 404):
            fail(f"Expected 403/404 for A viewing B after block, got {prof_res_blocked_1.status_code}")
        if prof_res_blocked_2.status_code not in (403, 404):
            fail(f"Expected 403/404 for B viewing A after block, got {prof_res_blocked_2.status_code}")
        print("OK: Block exclusion returns 403/404 in both directions as expected")

    print("SUCCESS: Iteration 5 verification passed!")


if __name__ == "__main__":
    asyncio.run(main())
