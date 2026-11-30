"""High-stakes safety controls: Panic Mode freeze and One-Tap Nuke Block."""

from __future__ import annotations

import asyncio
from typing import Any, Optional

from fastapi import HTTPException, status

from db.supabase_client import SupabaseClient
from services import auth_service, cache_service


async def toggle_panic_mode(
    db: SupabaseClient,
    *,
    user_id: str,
    enabled: bool,
    kv: Optional[Any] = None,
) -> dict[str, Any]:
    updated = await db.update(
        "users",
        {"id": f"eq.{user_id}"},
        {"is_panic_mode": enabled},
    )
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    auth_service._user_cache.pop(user_id, None)
    if kv:
        await cache_service.bump_user_version(kv, user_id)
    return {"is_panic_mode": enabled}


async def block_user(
    db: SupabaseClient,
    *,
    blocker_id: str,
    blocked_id: str,
    kv: Optional[Any] = None,
) -> dict[str, Any]:
    if blocker_id == blocked_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot block yourself")

    target = await db.select("users", {"id": f"eq.{blocked_id}", "select": "id", "limit": "1"})
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user not found")

    # Insert block record (ignore duplicate if already blocked)
    existing = await db.select(
        "blocks",
        {
            "blocker_id": f"eq.{blocker_id}",
            "blocked_id": f"eq.{blocked_id}",
            "select": "blocker_id",
            "limit": "1",
        },
    )
    if not existing:
        await db.insert("blocks", {"blocker_id": blocker_id, "blocked_id": blocked_id})

    # Find active match rows between blocker and blocked in either direction
    as_a, as_b = await asyncio.gather(
        db.select("matches", {"user_a": f"eq.{blocker_id}", "user_b": f"eq.{blocked_id}", "select": "id"}),
        db.select("matches", {"user_a": f"eq.{blocked_id}", "user_b": f"eq.{blocker_id}", "select": "id"}),
    )
    matches = as_a + as_b

    for match in matches:
        match_id = match["id"]
        try:
            await db.delete("messages", {"match_id": f"eq.{match_id}"})
        except Exception:
            pass
        await db.delete("matches", {"id": f"eq.{match_id}"})

    auth_service._user_cache.pop(blocker_id, None)
    auth_service._user_cache.pop(blocked_id, None)

    if kv:
        await cache_service.bump_user_version(kv, [blocker_id, blocked_id])

    return {"blocked": True, "target_user_id": blocked_id}
