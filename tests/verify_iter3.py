"""
Iteration 3 verification: discovery filters, mutual match, daily swipe limit.
Requires: npm run dev + completed profiles for orientation/age fields.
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
_CREDS: dict[str, str] = {}  # captured at startup; module globals can be gone by atexit time


def fail(msg: str) -> None:
    print(f"FAIL: {msg}")
    sys.exit(1)


def _cleanup_test_users() -> None:
    """Delete every user this run created (cascades profiles/swipes/matches) so reruns stay under the invite gate."""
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
    except Exception as exc:  # best-effort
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
            "display_name": f"Alias{gender[:1].upper()}",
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
            "interests": [
                "☕ Specialty coffee",
                "📚 Reading",
                "🎬 Cinema",
                "🌙 Night drives",
            ],
            "bio": "iter3",
        },
    )
    if res.status_code != 200:
        fail(f"profile: {res.status_code} {res.text}")


async def main() -> None:
    print(f"Verifying Iteration 3 against {BASE_URL} ...")
    cfg = await httpx.AsyncClient(base_url=BASE_URL, timeout=30.0).get("/api/config/public")
    if cfg.status_code != 200:
        fail(f"config/public: {cfg.status_code} {cfg.text}")
    daily_limit = int(cfg.json().get("daily_swipe_limit") or 20)
    print(f"OK: public config daily_swipe_limit={daily_limit}")

    global _cleanup_suffix
    suffix = uuid.uuid4().hex[:8]
    _cleanup_suffix = suffix
    _dev = load_dev_vars()
    _CREDS["url"] = (os.environ.get("SUPABASE_URL") or _dev.get("SUPABASE_URL", "")).rstrip("/")
    _CREDS["key"] = os.environ.get("SUPABASE_SERVICE_KEY") or _dev.get("SUPABASE_SERVICE_KEY", "")
    # A: male seeking female; B: female seeking male; C: male seeking male (should not see B)
    users = {
        "a": (f"iter3a_{suffix}", "male", "female"),
        "b": (f"iter3b_{suffix}", "female", "male"),
        "c": (f"iter3c_{suffix}", "male", "male"),
    }

    async with httpx.AsyncClient(base_url=BASE_URL, timeout=60.0) as client:
        tokens = {}
        ids = {}
        for key, (uname, gender, looking) in users.items():
            reg = await register(client, uname, f"Passw0rd_{suffix}")
            tokens[key] = reg["access_token"]
            ids[key] = reg["user_id"]
            await complete_profile(client, tokens[key], gender=gender, looking_for=looking)
        print("OK: registered A/B/C with profiles")

        disc_a = await client.get(
            "/api/discover",
            headers={"Authorization": f"Bearer {tokens['a']}"},
            params={"limit": 30},
        )
        if disc_a.status_code != 200:
            fail(f"discover A: {disc_a.status_code} {disc_a.text}")
        cand_ids = {c["user_id"] for c in disc_a.json().get("candidates") or []}
        if ids["b"] not in cand_ids:
            fail(f"A should see B in discovery: {cand_ids}")
        if ids["c"] in cand_ids:
            fail("A (seeking female) should not see C (male seeking male) unless orientation matches")
        print("OK: discovery orientation filter")

        # Swipe pass on B then ensure excluded
        pass_res = await client.post(
            "/api/swipe",
            headers={"Authorization": f"Bearer {tokens['a']}"},
            json={"target_id": ids["b"], "direction": "pass"},
        )
        if pass_res.status_code != 200:
            fail(f"pass swipe: {pass_res.status_code} {pass_res.text}")
        disc_a2 = await client.get(
            "/api/discover",
            headers={"Authorization": f"Bearer {tokens['a']}"},
            params={"limit": 30},
        )
        cand_ids2 = {c["user_id"] for c in disc_a2.json().get("candidates") or []}
        if ids["b"] in cand_ids2:
            fail("Already-swiped user B should be excluded from discovery")
        print("OK: swiped users excluded")

        # Mutual like between B and C? Use fresh pair D/E for match test to avoid prior pass.
        uname_d = f"iter3d_{suffix}"
        uname_e = f"iter3e_{suffix}"
        reg_d = await register(client, uname_d, f"Passw0rd_{suffix}")
        reg_e = await register(client, uname_e, f"Passw0rd_{suffix}")
        await complete_profile(client, reg_d["access_token"], gender="male", looking_for="female")
        await complete_profile(client, reg_e["access_token"], gender="female", looking_for="male")

        like_de = await client.post(
            "/api/swipe",
            headers={"Authorization": f"Bearer {reg_d['access_token']}"},
            json={"target_id": reg_e["user_id"], "direction": "like"},
        )
        if like_de.status_code != 200 or like_de.json().get("matched"):
            fail(f"first like should not match yet: {like_de.text}")
        like_ed = await client.post(
            "/api/swipe",
            headers={"Authorization": f"Bearer {reg_e['access_token']}"},
            json={"target_id": reg_d["user_id"], "direction": "like"},
        )
        if like_ed.status_code != 200:
            fail(f"reciprocal like: {like_ed.status_code} {like_ed.text}")
        if not like_ed.json().get("matched") or not like_ed.json().get("match_id"):
            fail(f"expected match: {like_ed.text}")
        print(f"OK: mutual like created match {like_ed.json()['match_id']}")

        # Seed daily_limit swipes for C via PostgREST (avoids invite gate + slow register loop).
        dev = load_dev_vars()
        supabase_url = (os.environ.get("SUPABASE_URL") or dev.get("SUPABASE_URL", "")).rstrip("/")
        service_key = os.environ.get("SUPABASE_SERVICE_KEY") or dev.get("SUPABASE_SERVICE_KEY", "")
        if not supabase_url or not service_key:
            fail("Need SUPABASE_URL/SERVICE_KEY to seed swipe rows for 429 test")

        # Register the overflow target BEFORE seeding: seeded dummies bypass the invite gate but count toward it.
        extra = await register(client, f"iter3x_{suffix}"[:24], f"Passw0rd_{suffix}")
        await complete_profile(
            client,
            extra["access_token"],
            gender="male",
            looking_for="male",
        )

        admin_headers = {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
            "User-Agent": "clementine-verify/1.0",
        }
        async with httpx.AsyncClient(timeout=60.0) as admin:
            dummy_users = [
                {
                    "username": f"i3d{i}_{suffix}"[:24],
                    "password_hash": "pbkdf2_sha256$1$seed$deadbeef",
                    "is_panic_mode": False,
                    "is_banned": False,
                }
                for i in range(daily_limit)
            ]
            created = await admin.post(f"{supabase_url}/rest/v1/users", headers=admin_headers, json=dummy_users)
            if created.status_code not in (200, 201):
                fail(f"seed users: {created.status_code} {created.text}")
            target_ids = [row["id"] for row in created.json()]
            swipe_rows = [
                {"actor_id": ids["c"], "target_id": tid, "direction": "pass"} for tid in target_ids
            ]
            seeded = await admin.post(f"{supabase_url}/rest/v1/swipes", headers=admin_headers, json=swipe_rows)
            if seeded.status_code not in (200, 201):
                fail(f"seed swipes: {seeded.status_code} {seeded.text}")

            unlimited_swipe = await client.post(
                "/api/swipe",
                headers={"Authorization": f"Bearer {tokens['c']}"},
                json={"target_id": extra["user_id"], "direction": "like"},
            )
            if unlimited_swipe.status_code != 200:
                fail(f"expected 200 for unlimited swipe, got {unlimited_swipe.status_code}: {unlimited_swipe.text}")
            print("OK: daily swipe limits removed; swiping continues without 429 cap")

    print("SUCCESS: Iteration 3 verification passed.")


if __name__ == "__main__":
    asyncio.run(main())
