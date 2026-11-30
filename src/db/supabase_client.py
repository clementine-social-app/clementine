from typing import Any, Dict, List, Optional

import httpx
from fastapi import HTTPException, status

from db.http_client import get_http_client


class SupabaseClient:
    """
    Async PostgREST client for interacting with Supabase PostgreSQL
    over HTTPS using service_role credentials.
    """

    def __init__(self, supabase_url: str, service_key: str):
        self.base_url = f"{supabase_url.rstrip('/')}/rest/v1"
        self.service_key = service_key

    def _get_headers(self, extra_headers: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        headers = {
            "apikey": self.service_key,
            "Authorization": f"Bearer {self.service_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "clementine-worker/1.0",
        }
        if extra_headers:
            headers.update(extra_headers)
        return headers

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if response.is_success:
            return
        detail = response.text
        try:
            payload = response.json()
            detail = payload.get("message") or payload.get("hint") or payload.get("details") or detail
            if isinstance(payload, dict) and payload.get("code"):
                detail = f"{payload.get('code')}: {detail}"
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Supabase {response.request.method} {response.request.url.path} failed ({response.status_code}): {detail}",
        )

    async def health_check(self) -> bool:
        url = f"{self.base_url}/users"
        params = {"select": "id", "limit": "1"}
        headers = self._get_headers()
        try:
            response = await get_http_client().get(url, headers=headers, params=params, timeout=5.0)
            return response.status_code == 200
        except Exception:
            return False

    async def select(self, table: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        url = f"{self.base_url}/{table}"
        response = await get_http_client().get(url, headers=self._get_headers(), params=params)
        self._raise_for_status(response)
        return response.json()

    async def count(self, table: str, params: Optional[Dict[str, Any]] = None) -> int:
        url = f"{self.base_url}/{table}"
        query = dict(params or {})
        query.setdefault("select", "id")
        query["limit"] = "1"
        headers = self._get_headers(
            {
                "Prefer": "count=exact",
                "Range": "0-0",
            }
        )
        response = await get_http_client().get(url, headers=headers, params=query)
        self._raise_for_status(response)
        content_range = response.headers.get("content-range") or response.headers.get("Content-Range")
        if not content_range or "/" not in content_range:
            return len(response.json())
        total = content_range.rsplit("/", 1)[-1]
        if total == "*":
            return len(response.json())
        return int(total)

    async def insert(self, table: str, data: Dict[str, Any] | List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        url = f"{self.base_url}/{table}"
        headers = self._get_headers({"Prefer": "return=representation"})
        response = await get_http_client().post(url, headers=headers, json=data)
        self._raise_for_status(response)
        return response.json()

    async def update(self, table: str, params: Dict[str, Any], data: Dict[str, Any]) -> List[Dict[str, Any]]:
        url = f"{self.base_url}/{table}"
        headers = self._get_headers({"Prefer": "return=representation"})
        response = await get_http_client().patch(url, headers=headers, params=params, json=data)
        self._raise_for_status(response)
        return response.json()

    async def delete(self, table: str, params: Dict[str, Any]) -> List[Dict[str, Any]]:
        url = f"{self.base_url}/{table}"
        headers = self._get_headers({"Prefer": "return=representation"})
        response = await get_http_client().delete(url, headers=headers, params=params)
        self._raise_for_status(response)
        return response.json()

    async def delete_where(self, table: str, params: Dict[str, Any], key: str = "id") -> int:
        """Delete matching rows, returning only `key` to keep the payload small.

        Avoids `return=minimal`: its 204 has a null body, which Pyodide's httpx
        fetch transport cannot read.
        """
        url = f"{self.base_url}/{table}"
        headers = self._get_headers({"Prefer": "return=representation"})
        response = await get_http_client().delete(url, headers=headers, params={**params, "select": key})
        self._raise_for_status(response)
        return len(response.json())

    async def rpc(self, function: str, params: Dict[str, Any]) -> Any:
        """
        Call a Postgres function via PostgREST.

        Raises RpcUnavailable if the function isn't deployed yet, and passes
        through 403/404 raised by the function itself (PT403 / PT404).
        """
        url = f"{self.base_url}/rpc/{function}"
        response = await get_http_client().post(url, headers=self._get_headers(), json=params)
        if response.is_success:
            return response.json()

        code, message = "", response.text
        try:
            payload = response.json()
            code = str(payload.get("code") or "")
            message = payload.get("message") or message
        except Exception:
            pass

        if code in ("PGRST202", "42883") or (response.status_code == 404 and code != "PT404"):
            raise RpcUnavailable(function)
        if code in ("PT403", "PT404"):
            raise HTTPException(status_code=int(code[2:]), detail=message)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Supabase RPC {function} failed ({response.status_code}): {message}",
        )


class RpcUnavailable(Exception):
    """The requested Postgres function has not been created in this project."""
