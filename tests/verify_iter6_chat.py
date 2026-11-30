"""
Iteration 6 chat verification: sender identity, ordering, auth gates, latency, `after` sync.
Requires: npm run dev + completed profiles.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
import uuid

import httpx

BASE_URL = os.environ.get("CLEMENTINE_BASE_URL", "http://127.0.0.1:8787")


def fail(msg: str) -> None:
    print(f"FAIL: {msg}")
    sys.exit(1)


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def register(client: httpx.AsyncClient, username: str, gender: str, looking_for: str) -> tuple[str, str]:
    res = await client.post("/api/auth/register", json={"username": username, "password": "Passw0rd_chat1"})
    if res.status_code != 200:
        fail(f"register {username}: {res.status_code} {res.text}")
    token, user_id = res.json()["access_token"], res.json()["user_id"]
    prof = await client.put(
        "/api/profile",
        headers=auth(token),
        json={
            "display_name": username,
            "is_alias": True,
            "city": "Amman",
            "age": 28,
            "gender": gender,
            "looking_for": looking_for,
            "religious_background": "muslim_heritage",
            "same_background_only": False,
            "looking_age_min": 18,
            "looking_age_max": 50,
            "intent_tags": ["friends_first"],
            "interests": ["☕ Specialty coffee", "📚 Reading", "🎬 Cinema", "🌙 Night drives"],
            "bio": "chat",
        },
    )
    if prof.status_code != 200:
        fail(f"profile {username}: {prof.status_code} {prof.text}")
    return token, user_id


async def timed(client: httpx.AsyncClient, label: str, method: str, path: str, **kw) -> httpx.Response:
    start = time.perf_counter()
    res = await getattr(client, method)(path, **kw)
    print(f"  {label}: {res.status_code} in {(time.perf_counter() - start) * 1000:.0f}ms")
    return res


async def main() -> None:
    suffix = uuid.uuid4().hex[:6]
    print(f"Verifying chat against {BASE_URL} ...")
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=90.0) as client:
        tok_a, id_a = await register(client, f"chat_a_{suffix}", "male", "female")
        tok_b, id_b = await register(client, f"chat_b_{suffix}", "female", "male")
        tok_c, id_c = await register(client, f"chat_c_{suffix}", "male", "female")

        await client.post("/api/swipe", headers=auth(tok_a), json={"target_id": id_b, "direction": "like"})
        matched = await client.post("/api/swipe", headers=auth(tok_b), json={"target_id": id_a, "direction": "like"})
        match_id = matched.json().get("match_id")
        if not match_id:
            fail(f"expected match: {matched.text}")
        print("OK: A/B matched")

        url = f"/api/matches/{match_id}/messages"
        sent = []
        for who, tok, text in (
            ("A", tok_a, "hi from A"),
            ("B", tok_b, "hi from B"),
            ("A", tok_a, "second from A"),
            ("B", tok_b, "second from B"),
        ):
            res = await timed(client, f"send {who}", "post", url, headers=auth(tok), json={"content": text})
            if res.status_code != 200:
                fail(f"send {who}: {res.status_code} {res.text}")
            expected_sender = id_a if who == "A" else id_b
            if res.json()["sender_id"] != expected_sender:
                fail(f"sender mismatch on send {who}: {res.json()}")
            sent.append(res.json())
        print("OK: send responses carry the correct sender_id")

        for label, tok in (("A", tok_a), ("B", tok_b)):
            res = await timed(client, f"list as {label}", "get", url, headers=auth(tok))
            rows = res.json()["messages"]
            got = [(m["content"], m["sender_id"]) for m in rows]
            want = [
                ("hi from A", id_a),
                ("hi from B", id_b),
                ("second from A", id_a),
                ("second from B", id_b),
            ]
            if got != want:
                fail(f"history/order mismatch as {label}: {got}")
        print("OK: both participants see identical, correctly attributed, ordered history")

        res = await client.get(url, headers=auth(tok_a), params={"after": sent[1]["created_at"]})
        tail = [m["content"] for m in res.json()["messages"]]
        if tail[-2:] != ["second from A", "second from B"] or "hi from A" in tail:
            fail(f"after= sync returned unexpected rows: {tail}")
        print("OK: after= returns only newer messages")

        outsider = await client.get(url, headers=auth(tok_c))
        if outsider.status_code != 403:
            fail(f"non-member read should be 403, got {outsider.status_code}")
        outsider = await client.post(url, headers=auth(tok_c), json={"content": "sneaky"})
        if outsider.status_code != 403:
            fail(f"non-member send should be 403, got {outsider.status_code}")
        print("OK: non-members blocked (403)")

        empty = await client.post(url, headers=auth(tok_a), json={"content": "   "})
        if empty.status_code != 422:
            fail(f"blank message should be 422, got {empty.status_code}")
        print("OK: blank message rejected")

    print("SUCCESS: chat verification passed.")


if __name__ == "__main__":
    asyncio.run(main())
