from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config import Settings, get_app_settings
from db.storage_client import StorageClient, get_storage
from db.supabase_client import SupabaseClient
from models.admin_models import (
    AdminDeleteUserResponse,
    AdminLoginRequest,
    AdminLoginResponse,
    AdminResetRequest,
    AdminResetResponse,
)
from services import admin_service, auth_service, cache_service

router = APIRouter(prefix="/api/admin", tags=["admin"])
_bearer = HTTPBearer(auto_error=False)


async def verify_admin_auth(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    settings: Settings = Depends(auth_service.get_settings),
) -> dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    return admin_service.verify_admin_token(credentials.credentials, settings.jwt_secret)


async def _storage(db: SupabaseClient = Depends(auth_service.get_db)) -> StorageClient:
    # Must be async: sync Depends() uses a threadpool, which Pyodide cannot start.
    return get_storage(db)


@router.post("/login", response_model=AdminLoginResponse)
async def admin_login(
    body: AdminLoginRequest,
    settings: Settings = Depends(auth_service.get_settings),
):
    token = admin_service.login(
        get_app_settings().admin, body.username, body.password, settings.jwt_secret
    )
    return {"token": token}


@router.get("/users", dependencies=[Depends(verify_admin_auth)])
async def admin_list_users(db: SupabaseClient = Depends(auth_service.get_db)):
    return await admin_service.list_users(db)


@router.get("/users/{user_id}/details", dependencies=[Depends(verify_admin_auth)])
async def admin_get_user_details(
    user_id: str,
    db: SupabaseClient = Depends(auth_service.get_db),
    storage: StorageClient = Depends(_storage),
):
    return await admin_service.get_user_details(db, storage, user_id)


@router.delete(
    "/users/{user_id}",
    response_model=AdminDeleteUserResponse,
    dependencies=[Depends(verify_admin_auth)],
)
async def admin_delete_user(
    user_id: str,
    db: SupabaseClient = Depends(auth_service.get_db),
    storage: StorageClient = Depends(_storage),
    kv: Optional[Any] = Depends(cache_service.get_kv),
):
    return await admin_service.delete_user(db, storage, user_id, kv)


@router.post(
    "/reset",
    response_model=AdminResetResponse,
    dependencies=[Depends(verify_admin_auth)],
)
async def admin_reset(
    body: AdminResetRequest,
    db: SupabaseClient = Depends(auth_service.get_db),
    storage: StorageClient = Depends(_storage),
):
    if body.confirm != admin_service.RESET_CONFIRMATION:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Confirmation text mismatch")
    return await admin_service.reset_all(db, storage)
