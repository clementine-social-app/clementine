from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query

from db.supabase_client import SupabaseClient
from models.chat_models import MessageCreateRequest
from services import auth_service, chat_service

router = APIRouter(tags=["chat"])


@router.get("/api/matches/{match_id}/messages")
async def get_messages(
    match_id: str,
    limit: int = Query(default=50, ge=1, le=50),
    after: Optional[str] = Query(default=None, max_length=64),
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
):
    return await chat_service.list_messages(
        db, current_user_id=user["id"], match_id=match_id, limit=limit, after=after
    )


@router.post("/api/matches/{match_id}/messages")
async def post_message(
    match_id: str,
    body: MessageCreateRequest,
    user: dict = Depends(auth_service.get_current_user),
    db: SupabaseClient = Depends(auth_service.get_db),
):
    return await chat_service.create_message(
        db, current_user_id=user["id"], match_id=match_id, content=body.content
    )
