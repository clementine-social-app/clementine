"""
Functional verification for Iteration 4 (Safety Controls: Panic Mode & Nuke Block).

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
    gender: str,
    looking_for: str,
    city: str = "Amman",
    age: int = 28,
) -> None:
    res = await client.put(
        "/api/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "display_name": f"User_{gender[:1].upper()}",
            "is_alias": True,
            "city": city,
            "age": age,
            "gender": gender,
            "looking_for": looking_for,
            "religious_background": "muslim_heritage",
            "same_background_only": False,
            "looking_age_min": 18,
            "looking_age_max": 50,
            "intent_tags": ["friends_first"],
            "interests": ["☕ Specialty coffee", "📚 Reading", "🎬 Cinema", "🌙 Night drives"],
            "bio": "iter4 safety test",
        },
    )
    if res.status_code != 200:
        fail(f"profile: {res.status_code} {res.text}")


async def create_match(supabase_url: str, service_key: str, user_a: str, user_b: str) -> str:
    url = f"{supabase_url.rstrip('/')}/rest/v1/matches"
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        res = await client.post(
            url,
            headers=headers,
            json={
                "user_a": user_a if user_a <= user_b else user_b,
                "user_b": user_b if user_a <= user_b else user_a,
                "user_a_photo_consent": True,
                "user_b_photo_consent": True,
            },
        )
        if res.status_code not in (200, 201):
            fail(f"create match HTTP {res.status_code}: {res.text}")
        rows = res.json()
        return rows[0]["id"]


async def main() -> None:
    print(f"Verifying Iteration 4 (Safety Suite) against {BASE_URL} ...")

    global _cleanup_suffix
    suffix = uuid.uuid4().hex[:8]
    _cleanup_suffix = suffix
    dev = load_dev_vars()
    supabase_url = (os.environ.get("SUPABASE_URL") or dev.get("SUPABASE_URL", "")).rstrip("/")
    service_key = os.environ.get("SUPABASE_SERVICE_KEY") or dev.get("SUPABASE_SERVICE_KEY", "")
    _CREDS["url"] = supabase_url
    _CREDS["key"] = service_key

    uname_a = f"iter4a_{suffix}"
    uname_b = f"iter4b_{suffix}"
    password = f"Passw0rd_{suffix}"

    async with httpx.AsyncClient(base_url=BASE_URL, timeout=60.0) as client:
        reg_a = await register(client, uname_a, password)
        reg_b = await register(client, uname_b, password)
        token_a = reg_a["access_token"]
        token_b = reg_b["access_token"]
        id_a = reg_a["user_id"]
        id_b = reg_b["user_id"]

        # User A: male seeking female; User B: female seeking male
        await complete_profile(client, token_a, gender="male", looking_for="female")
        await complete_profile(client, token_b, gender="female", looking_for="male")
        print("OK: Registered User A and User B with matching profiles")

        # Create active match between A and B
        if supabase_url and service_key:
            match_id = await create_match(supabase_url, service_key, id_a, id_b)
            print(f"OK: Active match created ({match_id})")
        else:
            fail("SUPABASE_URL / SUPABASE_SERVICE_KEY required for verification")

        # Verify B can see A in matches and photo endpoint before panic mode
        matches_b_init = await client.get("/api/matches", headers={"Authorization": f"Bearer {token_b}"})
        if matches_b_init.status_code != 200 or not matches_b_init.json().get("matches"):
            fail(f"User B should see active match: {matches_b_init.text}")
        print("OK: User B sees active match initially")

        # =========================================================================
        # 1. User A enables Panic Mode
        # =========================================================================
        panic_on = await client.post(
            "/api/safety/panic",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"enabled": True},
        )
        if panic_on.status_code != 200 or panic_on.json().get("is_panic_mode") is not True:
            fail(f"Enable Panic Mode failed: {panic_on.status_code} {panic_on.text}")

        # Verify /api/auth/me for User A shows is_panic_mode: True
        me_a = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_a}"})
        if me_a.status_code != 200 or me_a.json().get("is_panic_mode") is not True:
            fail(f"GET /api/auth/me should reflect is_panic_mode=True: {me_a.text}")
        print("OK: User A enabled Panic Mode; /api/auth/me reflects is_panic_mode=True")

        # User B's discovery feed does NOT expose User A
        disc_b = await client.get("/api/discover", headers={"Authorization": f"Bearer {token_b}"})
        if disc_b.status_code == 200:
            cand_ids = [c["user_id"] for c in disc_b.json().get("candidates") or []]
            if id_a in cand_ids:
                fail("User B's discover feed exposed User A while A is in Panic Mode")
        print("OK: User B discovery feed excludes User A while in Panic Mode")

        # User B's matches list does NOT expose User A
        matches_b = await client.get("/api/matches", headers={"Authorization": f"Bearer {token_b}"})
        if matches_b.status_code == 200:
            partner_ids = [m["partner"]["user_id"] for m in matches_b.json().get("matches") or []]
            if id_a in partner_ids:
                fail("User B's matches list exposed User A while A is in Panic Mode")
        print("OK: User B matches list excludes User A while in Panic Mode")

        # User B's photo lookup for User A is rejected (403/404)
        photos_b = await client.get(f"/api/users/{id_a}/photos", headers={"Authorization": f"Bearer {token_b}"})
        if photos_b.status_code not in (403, 404):
            fail(f"Expected 403 or 404 viewing User A's photos while in Panic Mode, got {photos_b.status_code}: {photos_b.text}")
        print("OK: GET /api/users/{user_a}/photos rejected while in Panic Mode")

        # =========================================================================
        # 2. User A disables Panic Mode
        # =========================================================================
        panic_off = await client.post(
            "/api/safety/panic",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"enabled": False},
        )
        if panic_off.status_code != 200 or panic_off.json().get("is_panic_mode") is not False:
            fail(f"Disable Panic Mode failed: {panic_off.status_code} {panic_off.text}")

        me_a_off = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_a}"})
        if me_a_off.status_code != 200 or me_a_off.json().get("is_panic_mode") is not False:
            fail(f"GET /api/auth/me should reflect is_panic_mode=False: {me_a_off.text}")

        # Match access & photo access restore cleanly for User B
        matches_b_restored = await client.get("/api/matches", headers={"Authorization": f"Bearer {token_b}"})
        if matches_b_restored.status_code != 200 or not matches_b_restored.json().get("matches"):
            fail(f"Matches list should restore after Panic Mode disabled: {matches_b_restored.text}")

        photos_b_restored = await client.get(f"/api/users/{id_a}/photos", headers={"Authorization": f"Bearer {token_b}"})
        if photos_b_restored.status_code != 200:
            fail(f"Photo access should restore after Panic Mode disabled: {photos_b_restored.status_code} {photos_b_restored.text}")
        print("OK: Panic Mode disabled; match and photo access restored cleanly")

        # =========================================================================
        # 3. User A triggers One-Tap Nuke Block on User B
        # =========================================================================
        block_res = await client.post(
            f"/api/safety/block/{id_b}",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        if block_res.status_code != 200 or block_res.json().get("blocked") is not True:
            fail(f"Block endpoint failed: {block_res.status_code} {block_res.text}")
        print("OK: User A blocked User B")

        # Active match row is deleted -> neither user sees match
        matches_a_post = await client.get("/api/matches", headers={"Authorization": f"Bearer {token_a}"})
        matches_b_post = await client.get("/api/matches", headers={"Authorization": f"Bearer {token_b}"})
        if matches_a_post.status_code == 200 and matches_a_post.json().get("matches"):
            fail(f"User A still sees match after blocking: {matches_a_post.text}")
        if matches_b_post.status_code == 200 and matches_b_post.json().get("matches"):
            fail(f"User B still sees match after being blocked: {matches_b_post.text}")
        print("OK: Active match row deleted; neither user sees match")

        # Match-Wall photo access returns 403 / 404 in both directions
        photos_a_blocked = await client.get(f"/api/users/{id_b}/photos", headers={"Authorization": f"Bearer {token_a}"})
        photos_b_blocked = await client.get(f"/api/users/{id_a}/photos", headers={"Authorization": f"Bearer {token_b}"})
        if photos_a_blocked.status_code not in (403, 404):
            fail(f"Expected 403/404 for A viewing B's photos after block, got {photos_a_blocked.status_code}")
        if photos_b_blocked.status_code not in (403, 404):
            fail(f"Expected 403/404 for B viewing A's photos after block, got {photos_b_blocked.status_code}")
        print("OK: Photo access returns 403/404 in both directions after block")

        # Neither user appears in the other's discovery feed
        disc_a_post = await client.get("/api/discover", headers={"Authorization": f"Bearer {token_a}"})
        disc_b_post = await client.get("/api/discover", headers={"Authorization": f"Bearer {token_b}"})
        if disc_a_post.status_code == 200:
            cands = [c["user_id"] for c in disc_a_post.json().get("candidates") or []]
            if id_b in cands:
                fail("User A's discover feed exposed blocked User B")
        if disc_b_post.status_code == 200:
            cands = [c["user_id"] for c in disc_b_post.json().get("candidates") or []]
            if id_a in cands:
                fail("User B's discover feed exposed blocker User A")
        print("OK: Discovery feed excludes blocked/blocker in both directions")

    print("SUCCESS: Iteration 4 verification passed!")


if __name__ == "__main__":
    asyncio.run(main())
