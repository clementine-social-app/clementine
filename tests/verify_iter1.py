"""
Functional verification for Iteration 1 (auth + onboarding).

Requires a running local worker:
  npm run dev
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
import uuid

import httpx

BASE_URL = os.environ.get("CLEMENTINE_BASE_URL", "http://127.0.0.1:8787")


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    sys.exit(1)


async def main() -> None:
    print(f"Verifying Iteration 1 against {BASE_URL} ...")
    suffix = uuid.uuid4().hex[:8]
    username = f"iter1_{suffix}"
    password = f"Passw0rd_{suffix}"

    async with httpx.AsyncClient(base_url=BASE_URL, timeout=30.0) as client:
        # 1) Alias suggestions
        alias_res = await client.get("/api/utils/suggest-aliases", params={"name": "Raneem"})
        if alias_res.status_code != 200:
            fail(f"suggest-aliases HTTP {alias_res.status_code}: {alias_res.text}")
        alias_data = alias_res.json()
        suggestions = alias_data.get("suggestions") or []
        if len(suggestions) < 3:
            fail(f"Expected >= 3 alias suggestions, got {suggestions}")
        if any(s.lower() == "raneem" for s in suggestions):
            fail(f"Suggestions should not echo the exact real name: {suggestions}")
        if not any(any(ch.isdigit() for ch in s) or "_" in s or "-" in s for s in suggestions):
            fail(f"Expected Reddit-style aliases with digits/separators, got {suggestions}")
        print(f"OK: alias suggestions -> {suggestions}")

        # 2) Registration without invite (open seed wave)
        reg_res = await client.post(
            "/api/auth/register",
            json={"username": username, "password": password},
        )
        if reg_res.status_code != 200:
            fail(f"register HTTP {reg_res.status_code}: {reg_res.text}")
        reg = reg_res.json()
        if not reg.get("access_token"):
            fail(f"register missing access_token: {reg}")
        if not reg.get("user_id"):
            fail(f"register missing user_id: {reg}")
        invite_codes = reg.get("invite_codes") or []
        if len(invite_codes) != 3:
            fail(f"Expected 3 invite codes, got {invite_codes}")
        print(f"OK: registered {username} with 3 invite codes")

        # 3) Login returns JWT
        login_res = await client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
        )
        if login_res.status_code != 200:
            fail(f"login HTTP {login_res.status_code}: {login_res.text}")
        login = login_res.json()
        token = login.get("access_token")
        if not token or token.count(".") != 2:
            fail(f"login did not return a JWT-shaped token: {login}")
        if login.get("user_id") != reg["user_id"]:
            fail("login user_id does not match registration user_id")
        print("OK: login returned JWT")

        headers = {"Authorization": f"Bearer {token}"}

        # 4) Profile update + /me persistence
        profile_payload = {
            "display_name": "QuietCedar4821",
            "is_alias": True,
            "city": "Amman",
            "age": 27,
            "gender": "female",
            "looking_for": "both",
            "religious_background": "muslim_heritage",
            "same_background_only": False,
            "looking_age_min": 22,
            "looking_age_max": 35,
            "intent_tags": ["friends_first", "serious"],
            "smoker": "vape_only",
            "drinker": "social",
            "pets": ["cat"],
            "favorite_songs": ["Song A", "Song B"],
            "interests": [
                "☕ Specialty coffee",
                "📚 Reading",
                "🎬 Cinema",
                "🌙 Night drives",
            ],
            "bio": "Quiet evenings, strong coffee.",
        }
        put_res = await client.put("/api/profile", json=profile_payload, headers=headers)
        if put_res.status_code != 200:
            fail(f"PUT /api/profile HTTP {put_res.status_code}: {put_res.text}")

        me_res = await client.get("/api/auth/me", headers=headers)
        if me_res.status_code != 200:
            fail(f"GET /api/auth/me HTTP {me_res.status_code}: {me_res.text}")
        me = me_res.json()
        profile = me.get("profile") or {}
        if profile.get("display_name") != "QuietCedar4821":
            fail(f"display_name not persisted: {profile}")
        if profile.get("is_alias") is not True:
            fail(f"is_alias not persisted as True: {profile}")
        if profile.get("city") != "Amman":
            fail(f"city not persisted: {profile}")
        if profile.get("age") != 27 or profile.get("gender") != "female":
            fail(f"basics not persisted: {profile}")
        if profile.get("looking_for") != "both":
            fail(f"looking_for not persisted: {profile}")
        if "friends_first" not in (profile.get("intent_tags") or []):
            fail(f"intent_tags not persisted: {profile}")
        if me.get("username") != username:
            fail(f"/me username mismatch: {me}")
        unused = me.get("invite_codes") or []
        if len(unused) != 3:
            fail(f"/me should still list 3 unused invite codes, got {unused}")
        print("OK: profile upsert + /me persistence")

    print("SUCCESS: Iteration 1 verification passed.")


if __name__ == "__main__":
    # Tiny delay helper if launched immediately after wrangler boot.
    if "--wait" in sys.argv:
        time.sleep(2)
    asyncio.run(main())
