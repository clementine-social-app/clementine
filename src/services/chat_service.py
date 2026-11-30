"""Match-scoped chat with the same safety gates as the rest of the app.

Fast path: one Postgres RPC call (authorize + read/write) per request.
Fallback: multi-query path, used when supabase/migrations/20261118_chat_rpc.sql
has not been applied yet.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from fastapi import HTTPException, status

from db.supabase_client import RpcUnavailable, SupabaseClient
from utils.timing import time_op

_RPC_RETRY_SECONDS = 60.0
_rpc_disabled_until = 0.0


def _rpc_enabled() -> bool:
    return time.monotonic() >= _rpc_disabled_until


def _disable_rpc_temporarily() -> None:
    global _rpc_disabled_until
    _rpc_disabled_until = time.monotonic() + _RPC_RETRY_SECONDS


def _validate_uuid(value: str, label: str) -> None:
    try:
        UUID(str(value))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid {label}") from exc


def _parse_after(after: Optional[str]) -> Optional[str]:
    if not after:
        return None
    try:
        parsed = datetime.fromisoformat(after.replace("Z", "+00:00").replace(" ", "+"))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid after timestamp") from exc
    return parsed.isoformat()


async def _authorize_match(db: SupabaseClient, *, current_user_id: str, match_id: str) -> dict[str, Any]:
    rows = await db.select(
        "matches",
        {"id": f"eq.{match_id}", "select": "id,user_a,user_b", "limit": "1"},
    )
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

    match = rows[0]
    user_a, user_b = str(match["user_a"]), str(match["user_b"])
    if current_user_id not in {user_a, user_b}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this match")
    partner_id = user_b if current_user_id == user_a else user_a

    users, blocked = await asyncio.gather(
        db.select("users", {"id": f"in.({user_a},{user_b})", "select": "id,is_panic_mode,is_banned"}),
        db.select(
            "blocks",
            {
                "or": (
                    f"(and(blocker_id.eq.{current_user_id},blocked_id.eq.{partner_id}),"
                    f"and(blocker_id.eq.{partner_id},blocked_id.eq.{current_user_id}))"
                ),
                "select": "blocker_id",
                "limit": "1",
            },
        ),
    )
    if len(users) != 2 or any(u.get("is_panic_mode") or u.get("is_banned") for u in users) or blocked:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Chat is unavailable")
    return match


def _message_payload(message: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": message["id"],
        "match_id": message["match_id"],
        "sender_id": message["sender_id"],
        "content": message["content"],
        "created_at": message["created_at"],
    }


async def list_messages(
    db: SupabaseClient,
    *,
    current_user_id: str,
    match_id: str,
    limit: int = 50,
    after: Optional[str] = None,
) -> dict[str, list[dict[str, Any]]]:
    with time_op("chat.list_messages"):
        _validate_uuid(match_id, "match_id")
        after_iso = _parse_after(after)

        if _rpc_enabled():
            try:
                rows = await db.rpc(
                    "chat_list_messages",
                    {"p_match_id": match_id, "p_user_id": current_user_id, "p_limit": limit, "p_after": after_iso},
                )
                return {"messages": [_message_payload(row) for row in rows]}
            except RpcUnavailable:
                _disable_rpc_temporarily()

        params = {
            "match_id": f"eq.{match_id}",
            "select": "id,match_id,sender_id,content,created_at",
            "order": "created_at.desc",
            "limit": str(limit),
        }
        if after_iso:
            params["created_at"] = f"gte.{after_iso}"
        match = await _authorize_match(db, current_user_id=current_user_id, match_id=match_id)
        seen_col = "user_a_seen" if str(match["user_a"]) == current_user_id else "user_b_seen"
        _, rows = await asyncio.gather(
            db.update("matches", {"id": f"eq.{match_id}"}, {seen_col: True}),
            db.select("messages", params),
        )
        rows.reverse()
        return {"messages": [_message_payload(row) for row in rows]}


async def create_message(
    db: SupabaseClient, *, current_user_id: str, match_id: str, content: str
) -> dict[str, Any]:
    with time_op("chat.create_message"):
        _validate_uuid(match_id, "match_id")

        if _rpc_enabled():
            try:
                row = await db.rpc(
                    "chat_send_message",
                    {"p_match_id": match_id, "p_user_id": current_user_id, "p_content": content},
                )
                return _message_payload(row)
            except RpcUnavailable:
                _disable_rpc_temporarily()

        match = await _authorize_match(db, current_user_id=current_user_id, match_id=match_id)
        recipient_seen_col = "user_b_seen" if str(match["user_a"]) == current_user_id else "user_a_seen"
        created, _ = await asyncio.gather(
            db.insert(
                "messages",
                {"match_id": match_id, "sender_id": current_user_id, "content": content},
            ),
            db.update(
                "matches",
                {"id": f"eq.{match_id}"},
                {recipient_seen_col: False},
            ),
        )
        return _message_payload(created[0])
