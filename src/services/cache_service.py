"""Version-stamped server caching via Cloudflare Workers KV (CACHE_KV)."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Optional, Sequence, Union

from fastapi import Request


async def get_kv(request: Request) -> Optional[Any]:
    """FastAPI Dependency: Extract CACHE_KV binding from Worker request environment."""
    env = getattr(request.state, "env", None)
    if env:
        if hasattr(env, "CACHE_KV"):
            return getattr(env, "CACHE_KV")
        if isinstance(env, dict) and "CACHE_KV" in env:
            return env["CACHE_KV"]
    return None


async def _kv_get(kv: Any, key: str) -> Optional[str]:
    if not kv:
        return None
    try:
        val = await kv.get(key)
        return str(val) if val is not None else None
    except Exception:
        return None


async def _kv_put(kv: Any, key: str, value: str, ttl: int) -> None:
    if not kv:
        return
    try:
        try:
            await kv.put(key, value, expirationTtl=ttl)
        except TypeError:
            from pyodide.ffi import to_js

            options = to_js({"expirationTtl": ttl})
            await kv.put(key, value, options)
    except Exception:
        pass


async def _kv_delete(kv: Any, key: str) -> None:
    if not kv:
        return
    try:
        await kv.delete(key)
    except Exception:
        pass


async def get_user_version(kv: Any, user_id: str) -> int:
    """Fetch current version integer for user_id (defaults to 1 if unset or unbound)."""
    if not kv or not user_id:
        return 1
    key = f"user_version:{user_id}"
    val = await _kv_get(kv, key)
    if val:
        try:
            return int(val)
        except (ValueError, TypeError):
            pass
    return 1


async def bump_user_version(
    kv: Any,
    user_id_or_ids: Union[str, Sequence[str]],
) -> int:
    """
    Increment and write back user_version:{user_id} for a single user ID
    or a list/sequence of user IDs (e.g., both participants in a block/match).
    """
    if not kv:
        return 1

    if isinstance(user_id_or_ids, (list, tuple, set)):
        uids = [str(u) for u in user_id_or_ids if u]
    else:
        uids = [str(user_id_or_ids)] if user_id_or_ids else []

    last_version = 1
    for uid in uids:
        cur = await get_user_version(kv, uid)
        next_v = cur + 1
        key = f"user_version:{uid}"
        # Keep version key for 30 days
        await _kv_put(kv, key, str(next_v), ttl=2592000)
        last_version = next_v
    return last_version


async def cached_fetch(
    kv: Any,
    cache_key: str,
    ttl: int,
    fetch_func_or_coro: Any,
) -> Any:
    """
    Read wrapper: checks KV for cache_key; on hit, returns parsed JSON payload.
    On miss/unbound, awaits fetch_func_or_coro and writes result to KV with ttl.
    """
    if kv and cache_key:
        cached_str = await _kv_get(kv, cache_key)
        if cached_str is not None:
            try:
                return json.loads(cached_str)
            except (json.JSONDecodeError, ValueError):
                pass

    if callable(fetch_func_or_coro):
        res = fetch_func_or_coro()
        if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
            data = await res
        else:
            data = res
    elif asyncio.iscoroutine(fetch_func_or_coro) or hasattr(fetch_func_or_coro, "__await__"):
        data = await fetch_func_or_coro
    else:
        data = fetch_func_or_coro

    if kv and cache_key and data is not None:
        try:
            payload_str = json.dumps(data)
            await _kv_put(kv, cache_key, payload_str, ttl)
        except Exception:
            pass

    return data
