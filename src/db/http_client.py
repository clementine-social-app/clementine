"""Shared httpx client for Workers — avoid open/close TLS per Supabase call."""

from __future__ import annotations

from typing import Any, Optional

import httpx

_client: Optional[httpx.AsyncClient] = None
_client_builds = 0
_requests_served = 0


def get_http_client() -> httpx.AsyncClient:
    global _client, _client_builds, _requests_served
    _requests_served += 1
    if _client is None or _client.is_closed:
        _client_builds += 1
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            http2=False,
        )
    return _client


def client_stats() -> dict[str, Any]:
    return {
        "client_builds": _client_builds,
        "requests_served": _requests_served,
        "client_alive": _client is not None and not _client.is_closed,
    }
