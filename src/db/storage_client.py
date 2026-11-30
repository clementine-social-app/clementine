"""Supabase Storage REST helpers (pure httpx — no image libs)."""

from __future__ import annotations

from typing import Optional
from urllib.parse import quote

import httpx
from fastapi import HTTPException, status

from db.http_client import get_http_client
from db.supabase_client import SupabaseClient


class StorageClient:
    def __init__(self, supabase_url: str, service_key: str):
        self.supabase_url = supabase_url.rstrip("/")
        self.service_key = service_key
        self.base_url = f"{self.supabase_url}/storage/v1"

    def _headers(self, content_type: Optional[str] = None) -> dict[str, str]:
        headers = {
            "apikey": self.service_key,
            "Authorization": f"Bearer {self.service_key}",
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    @staticmethod
    def _raise(response: httpx.Response) -> None:
        if response.is_success:
            return
        detail = response.text
        try:
            payload = response.json()
            detail = payload.get("message") or payload.get("error") or detail
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Storage {response.request.method} failed ({response.status_code}): {detail}",
        )

    async def upload_object(
        self,
        bucket: str,
        path: str,
        data: bytes,
        content_type: str,
        *,
        upsert: bool = True,
    ) -> None:
        encoded_path = quote(path, safe="/")
        url = f"{self.base_url}/object/{bucket}/{encoded_path}"
        headers = self._headers(content_type)
        if upsert:
            headers["x-upsert"] = "true"
        response = await get_http_client().post(url, headers=headers, content=data)
        self._raise(response)

    async def delete_object(self, bucket: str, path: str) -> None:
        encoded_path = quote(path, safe="/")
        url = f"{self.base_url}/object/{bucket}/{encoded_path}"
        response = await get_http_client().delete(url, headers=self._headers())
        # 404 is fine (already gone)
        if response.status_code == 404:
            return
        self._raise(response)

    async def list_objects(self, bucket: str, prefix: str = "") -> list[str]:
        """Recursively list every object path under `prefix` (folders have id=null)."""
        client = get_http_client()
        paths: list[str] = []
        pending = [prefix.strip("/")]
        page_size = 100
        while pending:
            folder = pending.pop()
            offset = 0
            while True:
                response = await client.post(
                    f"{self.base_url}/object/list/{bucket}",
                    headers=self._headers("application/json"),
                    json={"prefix": folder, "limit": page_size, "offset": offset},
                )
                self._raise(response)
                items = response.json()
                for item in items:
                    full = f"{folder}/{item['name']}" if folder else item["name"]
                    if item.get("id") is None:
                        pending.append(full)
                    else:
                        paths.append(full)
                if len(items) < page_size:
                    break
                offset += page_size
        return paths

    async def delete_objects(self, bucket: str, paths: list[str]) -> None:
        """Bulk-delete objects (missing paths are ignored by Storage)."""
        client = get_http_client()
        for i in range(0, len(paths), 100):
            response = await client.request(
                "DELETE",
                f"{self.base_url}/object/{bucket}",
                headers=self._headers("application/json"),
                json={"prefixes": paths[i : i + 100]},
            )
            self._raise(response)

    async def create_signed_url(self, bucket: str, path: str, expires_in: int) -> str:
        encoded_path = quote(path, safe="/")
        url = f"{self.base_url}/object/sign/{bucket}/{encoded_path}"
        response = await get_http_client().post(
            url,
            headers=self._headers("application/json"),
            json={"expiresIn": expires_in},
        )
        self._raise(response)
        payload = response.json()
        signed = payload.get("signedURL") or payload.get("signedUrl") or payload.get("url")
        if not signed:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Storage sign response missing signedURL",
            )
        if signed.startswith("http://") or signed.startswith("https://"):
            return signed
        if not signed.startswith("/"):
            signed = f"/{signed}"
        # Responses are typically `/object/sign/...` relative to /storage/v1
        if signed.startswith("/storage/v1/"):
            return f"{self.supabase_url}{signed}"
        if signed.startswith("/object/"):
            return f"{self.base_url}{signed}"
        return f"{self.base_url}{signed}"

    def public_url(self, bucket: str, path: str) -> str:
        encoded_path = quote(path, safe="/")
        return f"{self.base_url}/object/public/{bucket}/{encoded_path}"

    async def ensure_bucket(self, bucket: str, *, public: bool) -> None:
        """Create bucket if missing (idempotent)."""
        client = get_http_client()
        listed = await client.get(f"{self.base_url}/bucket", headers=self._headers())
        if listed.is_success:
            names = {item.get("id") or item.get("name") for item in listed.json()}
            if bucket in names:
                return
        response = await client.post(
            f"{self.base_url}/bucket",
            headers=self._headers("application/json"),
            json={
                "id": bucket,
                "name": bucket,
                "public": public,
                "file_size_limit": 2097152,
                "allowed_mime_types": [
                    "image/jpeg",
                    "image/jpg",
                    "image/webp",
                    "image/png",
                ],
            },
        )
        # 200/201 created; 409 already exists
        if response.status_code in (200, 201, 409):
            return
        self._raise(response)


def get_storage(db: SupabaseClient) -> StorageClient:
    return StorageClient(db.base_url.replace("/rest/v1", ""), db.service_key)
