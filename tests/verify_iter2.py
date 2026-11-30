"""
Functional verification for Iteration 2 (Match-Wall photos + consent).

Requires:
  - npm run dev
  - supabase/storage_setup.sql applied
  - SUPABASE_URL + SUPABASE_SERVICE_KEY available (from env or .dev.vars)
"""

from __future__ import annotations

import asyncio
import base64
import os
import sys
import uuid
from pathlib import Path

import httpx

BASE_URL = os.environ.get("CLEMENTINE_BASE_URL", "http://127.0.0.1:8787")

# 1x1 JPEG
_TINY_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a"
    "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIy"
    "MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAABAAEDASIA"
    "AhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAn/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFQEB"
    "AQAAAAAAAAAAAAAAAAAAAAX/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIQAxAAAAGfAP/E"
    "ABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAQUCf//EABQRAQAAAAAAAAAAAAAAAAAAAAD/2gAI"
    "AQMBAT8Bf//EABQRAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQIBAT8Bf//Z"
)


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    sys.exit(1)


def load_dev_vars() -> dict[str, str]:
    env: dict[str, str] = {}
    path = Path(__file__).resolve().parents[1] / ".dev.vars"
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


async def register(client: httpx.AsyncClient, username: str, password: str) -> dict:
    res = await client.post(
        "/api/auth/register",
        json={"username": username, "password": password},
    )
    if res.status_code != 200:
        fail(f"register {username} HTTP {res.status_code}: {res.text}")
    return res.json()


async def upload_photo(client: httpx.AsyncClient, token: str, tier: str, position: int = 0) -> dict:
    res = await client.post(
        "/api/photos/upload",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "tier": tier,
            "position": position,
            "content_type": "image/jpeg",
            "data_base64": base64.b64encode(_TINY_JPEG).decode("ascii"),
            # The app uploads a separate blurred preview for every personal photo.
            # A 1x1 fixture is already visually indistinguishable after blurring.
            **({"blurred_data_base64": base64.b64encode(_TINY_JPEG).decode("ascii")} if tier == "match_wall" else {}),
        },
    )
    if res.status_code != 200:
        fail(f"upload {tier} HTTP {res.status_code}: {res.text}")
    return res.json()


async def get_photos(client: httpx.AsyncClient, token: str, target_user_id: str) -> dict:
    res = await client.get(
        f"/api/users/{target_user_id}/photos",
        headers={"Authorization": f"Bearer {token}"},
    )
    if res.status_code != 200:
        fail(f"get photos HTTP {res.status_code}: {res.text}")
    return res.json()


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
                "user_a": user_a,
                "user_b": user_b,
                "user_a_photo_consent": False,
                "user_b_photo_consent": False,
            },
        )
        if res.status_code not in (200, 201):
            fail(f"create match HTTP {res.status_code}: {res.text}")
        rows = res.json()
        return rows[0]["id"]


async def main() -> None:
    print(f"Verifying Iteration 2 against {BASE_URL} ...")
    dev = load_dev_vars()
    supabase_url = os.environ.get("SUPABASE_URL") or dev.get("SUPABASE_URL", "")
    service_key = os.environ.get("SUPABASE_SERVICE_KEY") or dev.get("SUPABASE_SERVICE_KEY", "")
    if not supabase_url or not service_key:
        fail("SUPABASE_URL / SUPABASE_SERVICE_KEY required to insert the match row")

    suffix = uuid.uuid4().hex[:8]
    user_a = f"iter2a_{suffix}"
    user_b = f"iter2b_{suffix}"
    password = f"Passw0rd_{suffix}"

    async with httpx.AsyncClient(base_url=BASE_URL, timeout=60.0) as client:
        reg_a = await register(client, user_a, password)
        reg_b = await register(client, user_b, password)
        token_a = reg_a["access_token"]
        token_b = reg_b["access_token"]
        id_a = reg_a["user_id"]
        id_b = reg_b["user_id"]
        print(f"OK: registered {user_a} and {user_b}")

        pub = await upload_photo(client, token_a, "public", 0)
        wall = await upload_photo(client, token_a, "match_wall", 0)
        if not pub.get("url"):
            fail(f"public upload missing url: {pub}")
        print(f"OK: uploaded public={pub['id']} match_wall={wall['id']}")

        # 2) B sees public, match_wall locked
        view = await get_photos(client, token_b, id_a)
        if not view.get("public"):
            fail(f"B should see A's public photos: {view}")
        if view.get("match_wall_unlocked") is not False:
            fail(f"match_wall should be locked before consent: {view}")
        if view.get("match_wall"):
            fail(f"match_wall URLs must be withheld before consent: {view}")
        if int(view.get("match_wall_count") or 0) < 1:
            fail(f"match_wall_count should be >= 1: {view}")
        print("OK: B sees public only; match_wall locked")

        # 3) Create match + A grants only
        match_id = await create_match(supabase_url, service_key, id_a, id_b)
        print(f"OK: match created {match_id}")

        consent_a = await client.post(
            f"/api/matches/{match_id}/photo-consent",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"grant": True},
        )
        if consent_a.status_code != 200:
            fail(f"consent A HTTP {consent_a.status_code}: {consent_a.text}")
        if consent_a.json().get("mutual_consent") is True:
            fail("mutual_consent should still be false after A-only grant")

        view2 = await get_photos(client, token_b, id_a)
        if view2.get("match_wall_unlocked") is not True:
            fail(f"expected match_wall_unlocked True when photo owner (A) granted consent: {view2}")
        urls = [p.get("url") for p in (view2.get("match_wall") or []) if p.get("url")]
        if not urls:
            fail(f"expected signed match_wall urls after A granted consent: {view2}")
        signed = urls[0]
        async with httpx.AsyncClient(timeout=30.0) as raw:
            signed_res = await raw.get(signed)
        if signed_res.status_code != 200:
            fail(f"signed URL not reachable ({signed_res.status_code}): {signed}")
        print("OK: one-sided consent unlocks owner's Match-Wall photos for viewer")
        if not view2.get("watermark"):
            fail("expected watermark handle for viewer")
        print(f"OK: watermark handle present ({view2.get('watermark')})")

    print("SUCCESS: Iteration 2 verification passed.")


if __name__ == "__main__":
    asyncio.run(main())
