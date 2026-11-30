"""Discovery feed + swipe/matching engine."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

from fastapi import HTTPException, status

from config import SIGNED_URL_TTL_SECONDS, get_app_settings
from db.storage_client import get_storage
from db.supabase_client import SupabaseClient
from services import cache_service
from utils.timing import time_op


def _canonical_pair(a: str, b: str) -> tuple[str, str]:
    return (a, b) if str(a) <= str(b) else (b, a)


def _get_blurred_path(storage_path: str) -> str:
    parts = storage_path.split("/")
    if len(parts) == 2:
        return f"{parts[0]}/blur_{parts[1]}"
    return f"blur_{storage_path}"


def _orientation_match(me: dict[str, Any], them: dict[str, Any]) -> bool:
    my_gender = (me.get("gender") or "").lower()
    my_looking = (me.get("looking_for") or "").lower()
    their_gender = (them.get("gender") or "").lower()
    their_looking = (them.get("looking_for") or "").lower()
    if not my_gender or not their_gender or not my_looking or not their_looking:
        return False

    if my_looking == "male" and their_gender != "male":
        return False
    if my_looking == "female" and their_gender != "female":
        return False

    if their_looking == "male" and my_gender != "male":
        return False
    if their_looking == "female" and my_gender != "female":
        return False
    return True


def _age_match(me: dict[str, Any], them: dict[str, Any]) -> bool:
    their_age = them.get("age")
    if their_age is None:
        return False
    try:
        age = int(their_age)
    except (TypeError, ValueError):
        return False
    lo = int(me.get("looking_age_min") or 18)
    hi = int(me.get("looking_age_max") or 60)
    if not (lo <= age <= hi):
        return False
    my_age = me.get("age")
    if my_age is not None and them.get("looking_age_min") is not None:
        try:
            my_age_i = int(my_age)
            t_lo = int(them.get("looking_age_min") or 18)
            t_hi = int(them.get("looking_age_max") or 60)
            if not (t_lo <= my_age_i <= t_hi):
                return False
        except (TypeError, ValueError):
            pass
    return True


def _religious_background_match(me: dict[str, Any], them: dict[str, Any]) -> bool:
    my_bg = me.get("religious_background")
    their_bg = them.get("religious_background")
    my_same = bool(me.get("same_background_only"))
    their_same = bool(them.get("same_background_only"))

    if not (my_same or their_same):
        return True
    return bool(my_bg) and my_bg == their_bg and my_bg != "prefer_not_to_say"


def _as_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return []


def _overlap(a: list, b: list) -> list:
    set_b = {str(x) for x in b}
    out = []
    seen = set()
    for item in a:
        key = str(item)
        if key in set_b and key not in seen:
            seen.add(key)
            out.append(item)
    return out


async def _profile_for(db: SupabaseClient, user_id: str) -> dict[str, Any]:
    rows = await db.select("profiles", {"user_id": f"eq.{user_id}", "select": "*", "limit": "1"})
    if not rows:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Complete your profile first")
    return rows[0]


async def _swiped_ids(db: SupabaseClient, actor_id: str) -> set[str]:
    rows = await db.select(
        "swipes",
        {"actor_id": f"eq.{actor_id}", "select": "target_id"},
    )
    return {str(r["target_id"]) for r in rows}


async def _blocked_ids(db: SupabaseClient, user_id: str) -> set[str]:
    as_blocker, as_blocked = await asyncio.gather(
        db.select("blocks", {"blocker_id": f"eq.{user_id}", "select": "blocked_id"}),
        db.select("blocks", {"blocked_id": f"eq.{user_id}", "select": "blocker_id"}),
    )
    blocked: set[str] = set()
    blocked.update(str(r["blocked_id"]) for r in as_blocker)
    blocked.update(str(r["blocker_id"]) for r in as_blocked)
    return blocked


async def _user_flags_map(db: SupabaseClient, user_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not user_ids:
        return {}
    out: dict[str, dict[str, Any]] = {}
    chunk_size = 80
    # Parallelize chunks if many.
    chunks = [user_ids[i : i + chunk_size] for i in range(0, len(user_ids), chunk_size)]

    async def _fetch(chunk: list[str]) -> list[dict[str, Any]]:
        joined = ",".join(chunk)
        return await db.select(
            "users",
            {
                "id": f"in.({joined})",
                "select": "id,username,is_panic_mode,is_banned",
            },
        )

    results = await asyncio.gather(*[_fetch(c) for c in chunks])
    for rows in results:
        for row in rows:
            out[str(row["id"])] = row
    return out


async def _photos_by_user(
    db: SupabaseClient,
    user_ids: list[str],
    *,
    select: str = "id,user_id,tier,position,storage_path",
) -> dict[str, list[dict[str, Any]]]:
    if not user_ids:
        return {}
    out: dict[str, list[dict[str, Any]]] = {uid: [] for uid in user_ids}
    chunk_size = 80
    chunks = [user_ids[i : i + chunk_size] for i in range(0, len(user_ids), chunk_size)]

    async def _fetch(chunk: list[str]) -> list[dict[str, Any]]:
        joined = ",".join(chunk)
        return await db.select(
            "photos",
            {
                "user_id": f"in.({joined})",
                "select": select,
                "order": "position.asc,created_at.asc",
            },
        )

    results = await asyncio.gather(*[_fetch(c) for c in chunks])
    for rows in results:
        for row in rows:
            uid = str(row.get("user_id"))
            if uid in out:
                out[uid].append(row)
    return out


async def remaining_swipes_today(db: SupabaseClient, actor_id: str) -> tuple[int, Optional[str]]:
    app = get_app_settings()
    limit = app.daily_swipe_limit
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    used = await db.count(
        "swipes",
        {
            "actor_id": f"eq.{actor_id}",
            "created_at": f"gte.{since}",
            "select": "actor_id",
        },
    )
    remaining = max(0, limit - used)
    reset_at = None
    if used >= limit:
        rows = await db.select(
            "swipes",
            {
                "actor_id": f"eq.{actor_id}",
                "created_at": f"gte.{since}",
                "select": "created_at",
                "order": "created_at.asc",
                "limit": "1",
            },
        )
        if rows:
            first = rows[0].get("created_at")
            if first:
                try:
                    first_dt = datetime.fromisoformat(str(first).replace("Z", "+00:00"))
                    reset_at = (first_dt + timedelta(hours=24)).isoformat()
                except ValueError:
                    reset_at = None
    return remaining, reset_at


async def discover(
    db: SupabaseClient,
    *,
    current_user_id: str,
    limit: Optional[int] = None,
    is_banned: bool = False,
    is_panic_mode: bool = False,
) -> dict[str, Any]:
    with time_op("discovery.discover"):
        app = get_app_settings()
        limit = int(limit or app.discovery_default_limit)
        limit = max(1, min(limit, app.discovery_max_limit))

        if is_banned or is_panic_mode:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account unavailable for discovery")

        me, swiped, blocked, pool, incoming_likes_rows = await asyncio.gather(
            _profile_for(db, current_user_id),
            _swiped_ids(db, current_user_id),
            _blocked_ids(db, current_user_id),
            db.select(
                "profiles",
                {
                    "select": "*",
                    "order": "updated_at.desc",
                    "limit": "200",
                },
            ),
            db.select(
                "swipes",
                {
                    "target_id": f"eq.{current_user_id}",
                    "direction": "eq.like",
                    "select": "actor_id",
                },
            ),
        )
        liker_ids = {str(r["actor_id"]) for r in incoming_likes_rows}

        exclude = swiped | blocked | {str(current_user_id)}
        candidate_ids = [str(p["user_id"]) for p in pool if str(p.get("user_id")) not in exclude]
        flags = await _user_flags_map(db, candidate_ids)

        scored: list[tuple[int, dict[str, Any], dict[str, Any], list]] = []
        my_intents = _as_list(me.get("intent_tags"))
        my_interests = _as_list(me.get("interests"))
        my_city = me.get("city")

        for profile in pool:
            uid = str(profile.get("user_id"))
            if uid in exclude:
                continue
            user = flags.get(uid)
            if not user or user.get("is_banned") or user.get("is_panic_mode"):
                continue
            if not _orientation_match(me, profile):
                continue
            if not _age_match(me, profile):
                continue
            if not _religious_background_match(me, profile):
                continue

            shared_intents = _overlap(my_intents, _as_list(profile.get("intent_tags")))
            shared_interests = _overlap(my_interests, _as_list(profile.get("interests")))
            score = 0
            if my_city and profile.get("city") == my_city:
                score += 5
            score += len(shared_intents) * 2
            score += len(shared_interests)
            scored.append((score, profile, user, shared_interests))

        scored.sort(key=lambda t: (-t[0], str(t[1].get("updated_at") or "")))
        top = scored[:limit]
        top_ids = [str(p["user_id"]) for _, p, _, _ in top]
        photos_map = await _photos_by_user(db, top_ids)

        storage = get_storage(db)
        results = []
        for score, profile, user, shared_interests in top:
            uid = str(profile["user_id"])
            mode = (profile.get("personal_photo_visibility") or "blurred").lower()
            user_photos = photos_map.get(uid, [])

            personality_items = []
            personal_photos = []

            for photo in user_photos:
                tier = photo.get("tier")
                if tier == "public":
                    personality_items.append(
                        {
                            "id": photo["id"],
                            "url": storage.public_url(app.public_photo_bucket, photo["storage_path"]),
                            "position": photo.get("position", 0),
                            "tier": "public",
                            "locked": False,
                            "is_blurred": False,
                        }
                    )
                elif tier == "match_wall":
                    personal_photos.append(photo)

            match_wall_count = len(personal_photos)
            public_urls = []

            if mode == "public" and personal_photos:
                signed_urls = await asyncio.gather(
                    *[
                        storage.create_signed_url(app.match_wall_photo_bucket, p["storage_path"], SIGNED_URL_TTL_SECONDS)
                        for p in personal_photos
                    ]
                )
                personal_items = [
                    {
                        "id": p["id"],
                        "url": url,
                        "position": p.get("position", 0),
                        "tier": "match_wall",
                        "locked": False,
                        "is_blurred": False,
                    }
                    for p, url in zip(personal_photos, signed_urls)
                ]
                public_urls = personal_items + personality_items
            elif mode == "matches_only":
                public_urls = personality_items
            else:  # mode == "blurred"
                blurred_personal_items = [
                    {
                        "id": p["id"],
                        "url": storage.public_url(app.public_photo_bucket, _get_blurred_path(p["storage_path"])),
                        "position": p.get("position", 0),
                        "tier": "match_wall",
                        "locked": True,
                        "is_blurred": True,
                    }
                    for p in personal_photos
                ]
                public_urls = personality_items + blurred_personal_items

            results.append(
                {
                    "user_id": uid,
                    "username": user.get("username"),
                    "display_name": profile.get("display_name"),
                    "is_alias": bool(profile.get("is_alias", True)),
                    "age": profile.get("age"),
                    "city": profile.get("city"),
                    "gender": profile.get("gender"),
                    "looking_for": profile.get("looking_for"),
                    "personal_photo_visibility": mode,
                    "intent_tags": _as_list(profile.get("intent_tags")),
                    "smoker": profile.get("smoker"),
                    "drinker": profile.get("drinker"),
                    "pets": _as_list(profile.get("pets")),
                    "favorite_songs": _as_list(profile.get("favorite_songs"))[:3],
                    "interests": _as_list(profile.get("interests")),
                    "shared_interests": shared_interests,
                    "bio": profile.get("bio"),
                    "public_photos": public_urls,
                    "match_wall_count": match_wall_count,
                    "likes_you": uid in liker_ids,
                    "score": score,
                }
            )

        return {
            "candidates": results,
        }


async def swipe(
    db: SupabaseClient,
    *,
    actor_id: str,
    target_id: str,
    direction: str,
    is_panic_mode: bool = False,
    kv: Optional[Any] = None,
) -> dict[str, Any]:
    with time_op("discovery.swipe"):
        if is_panic_mode:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account in panic mode")
        if actor_id == target_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot swipe yourself")
        if direction not in ("like", "pass"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="direction must be like or pass")

        try:
            UUID(str(target_id))
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid target_id") from exc

        blocked = await _blocked_ids(db, actor_id)
        if str(target_id) in blocked:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

        # One parallel wave: target status, dup check, reciprocal like, existing match.
        user_a, user_b = _canonical_pair(actor_id, target_id)
        target_users, existing, reciprocal, already = await asyncio.gather(
            db.select(
                "users",
                {"id": f"eq.{target_id}", "select": "id,is_panic_mode,is_banned", "limit": "1"},
            ),
            db.select(
                "swipes",
                {
                    "actor_id": f"eq.{actor_id}",
                    "target_id": f"eq.{target_id}",
                    "select": "actor_id,direction",
                    "limit": "1",
                },
            ),
            db.select(
                "swipes",
                {
                    "actor_id": f"eq.{target_id}",
                    "target_id": f"eq.{actor_id}",
                    "direction": "eq.like",
                    "select": "actor_id",
                    "limit": "1",
                },
            ),
            db.select(
                "matches",
                {
                    "user_a": f"eq.{user_a}",
                    "user_b": f"eq.{user_b}",
                    "select": "id",
                    "limit": "1",
                },
            ),
        )

        if not target_users or target_users[0].get("is_banned"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        if target_users[0].get("is_panic_mode"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User unavailable")

        inserted_new = False
        if not existing:
            await db.insert(
                "swipes",
                {
                    "actor_id": actor_id,
                    "target_id": target_id,
                    "direction": direction,
                },
            )
            inserted_new = True

        matched = False
        match_id = None
        if direction == "like" and reciprocal:
            if already:
                match_id = already[0]["id"]
            else:
                created = await db.insert(
                    "matches",
                    {
                        "user_a": user_a,
                        "user_b": user_b,
                        "user_a_photo_consent": False,
                        "user_b_photo_consent": False,
                    },
                )
                match_id = created[0]["id"]
            matched = True

        if kv:
            if inserted_new:
                await cache_service.bump_user_version(kv, actor_id)
            if matched:
                await cache_service.bump_user_version(kv, [actor_id, target_id])

        return {
            "matched": matched,
            "match_id": match_id,
            "direction": direction,
            "target_id": target_id,
        }


async def list_matches(
    db: SupabaseClient,
    *,
    current_user_id: str,
    is_panic_mode: bool = False,
) -> dict[str, Any]:
    with time_op("discovery.list_matches"):
        if is_panic_mode:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account in panic mode")

        app = get_app_settings()
        storage = get_storage(db)

        blocked, as_a, as_b = await asyncio.gather(
            _blocked_ids(db, current_user_id),
            db.select("matches", {"user_a": f"eq.{current_user_id}", "select": "*"}),
            db.select("matches", {"user_b": f"eq.{current_user_id}", "select": "*"}),
        )
        rows = as_a + as_b
        if not rows:
            return {"matches": []}

        partner_ids: list[str] = []
        for match in rows:
            partner_id = (
                str(match["user_b"]) if str(match["user_a"]) == current_user_id else str(match["user_a"])
            )
            if partner_id not in blocked:
                partner_ids.append(partner_id)

        unique_partners = list(dict.fromkeys(partner_ids))
        if not unique_partners:
            return {"matches": []}

        flags, profiles_rows, photos_map = await asyncio.gather(
            _user_flags_map(db, unique_partners),
            db.select(
                "profiles",
                {
                    "user_id": f"in.({','.join(unique_partners)})",
                    "select": "user_id,display_name,is_alias,age,city",
                },
            ),
            _photos_by_user(
                db,
                unique_partners,
                select="id,user_id,tier,position,storage_path",
            ),
        )
        profiles_map = {str(p["user_id"]): p for p in profiles_rows}

        out = []
        for match in rows:
            partner_id = (
                str(match["user_b"]) if str(match["user_a"]) == current_user_id else str(match["user_a"])
            )
            if partner_id in blocked:
                continue
            partner_user = flags.get(partner_id)
            if not partner_user or partner_user.get("is_banned") or partner_user.get("is_panic_mode"):
                continue
            profile = profiles_map.get(partner_id) or {}
            public_photo = None
            for photo in photos_map.get(partner_id, []):
                if photo.get("tier") == "public":
                    public_photo = storage.public_url(app.public_photo_bucket, photo["storage_path"])
                    break

            if str(match["user_a"]) == current_user_id:
                my_consent = bool(match.get("user_a_photo_consent"))
                partner_consent = bool(match.get("user_b_photo_consent"))
                is_unseen = not bool(match.get("user_a_seen"))
            else:
                my_consent = bool(match.get("user_b_photo_consent"))
                partner_consent = bool(match.get("user_a_photo_consent"))
                is_unseen = not bool(match.get("user_b_seen"))

            out.append(
                {
                    "match_id": match["id"],
                    "partner": {
                        "user_id": partner_id,
                        "username": partner_user.get("username"),
                        "display_name": profile.get("display_name"),
                        "is_alias": bool(profile.get("is_alias", True)),
                        "age": profile.get("age"),
                        "city": profile.get("city"),
                        "public_photo_url": public_photo,
                    },
                    "my_photo_consent": my_consent,
                    "partner_photo_consent": partner_consent,
                    "match_wall_unlocked": partner_consent,
                    "is_unseen": is_unseen,
                    "created_at": match.get("created_at"),
                }
            )

        out.sort(key=lambda m: str(m.get("created_at") or ""), reverse=True)
        return {"matches": out}


async def mark_match_seen(db: SupabaseClient, *, current_user_id: str, match_id: str) -> dict[str, bool]:
    rows = await db.select(
        "matches",
        {"id": f"eq.{match_id}", "select": "id,user_a,user_b", "limit": "1"},
    )
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

    match = rows[0]
    if str(match["user_a"]) == current_user_id:
        seen_column = "user_a_seen"
    elif str(match["user_b"]) == current_user_id:
        seen_column = "user_b_seen"
    else:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

    await db.update("matches", {"id": f"eq.{match_id}"}, {seen_column: True})
    return {"seen": True}


async def get_full_profile(
    db: SupabaseClient,
    *,
    current_user_id: str,
    target_user_id: str,
    current_username: str = "",
    is_panic_mode: bool = False,
) -> dict[str, Any]:
    with time_op("profile.get_full_profile"):
        if is_panic_mode:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User unavailable due to panic mode",
            )

        try:
            UUID(str(target_user_id))
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid target_user_id") from exc

        is_self = current_user_id == target_user_id
        user_a, user_b = _canonical_pair(current_user_id, target_user_id) if not is_self else (current_user_id, target_user_id)

        # Single parallel wave for all independent lookups
        target_task = db.select("users", {"id": f"eq.{target_user_id}", "select": "id,username,is_panic_mode,is_banned", "limit": "1"})
        blocked_task = _blocked_ids(db, current_user_id) if not is_self else asyncio.sleep(0, result=set())
        target_prof_task = db.select("profiles", {"user_id": f"eq.{target_user_id}", "select": "*", "limit": "1"})
        my_prof_task = db.select("profiles", {"user_id": f"eq.{current_user_id}", "select": "*", "limit": "1"})
        photos_task = _photos_by_user(db, [target_user_id])
        match_task = db.select("matches", {"user_a": f"eq.{user_a}", "user_b": f"eq.{user_b}", "select": "id,user_a,user_b,user_a_photo_consent,user_b_photo_consent", "limit": "1"}) if not is_self else asyncio.sleep(0, result=[])
        likes_task = db.select("swipes", {"actor_id": f"eq.{target_user_id}", "target_id": f"eq.{current_user_id}", "direction": "eq.like", "select": "actor_id", "limit": "1"}) if not is_self else asyncio.sleep(0, result=[])

        target_rows, blocked, target_profile_rows, my_profile_rows, photos_map, match_rows, likes_you_rows = await asyncio.gather(
            target_task,
            blocked_task,
            target_prof_task,
            my_prof_task,
            photos_task,
            match_task,
            likes_task,
        )

        if not target_rows or target_rows[0].get("is_banned"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

        target_user = target_rows[0]
        if not is_self and target_user.get("is_panic_mode"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User unavailable due to panic mode",
            )

        if not is_self and str(target_user_id) in blocked:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is blocked")

        if not target_profile_rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found")

        target_profile = target_profile_rows[0]
        my_profile = my_profile_rows[0] if my_profile_rows else {}

        my_interests = _as_list(my_profile.get("interests"))
        target_interests = _as_list(target_profile.get("interests"))
        shared_interests = _overlap(my_interests, target_interests)

        user_photos = photos_map.get(target_user_id, [])

        app = get_app_settings()
        storage = get_storage(db)

        mode = (target_profile.get("personal_photo_visibility") or "blurred").lower()

        personality_items = []
        personal_photos = []

        for photo in user_photos:
            tier = photo.get("tier")
            if tier == "public":
                personality_items.append(
                    {
                        "id": photo["id"],
                        "url": storage.public_url(app.public_photo_bucket, photo["storage_path"]),
                        "position": photo.get("position", 0),
                        "tier": "public",
                        "locked": False,
                        "is_blurred": False,
                    }
                )
            elif tier == "match_wall":
                personal_photos.append(photo)

        match_wall_count = len(personal_photos)

        match_id = None
        my_consent = False
        partner_consent = False
        has_match = False
        likes_you = bool(likes_you_rows)

        if not is_self and match_rows:
            has_match = True
            match = match_rows[0]
            match_id = match["id"]
            if str(match["user_a"]) == current_user_id:
                my_consent = bool(match.get("user_a_photo_consent"))
                partner_consent = bool(match.get("user_b_photo_consent"))
            else:
                my_consent = bool(match.get("user_b_photo_consent"))
                partner_consent = bool(match.get("user_a_photo_consent"))
            await mark_match_seen(db, current_user_id=current_user_id, match_id=str(match_id))
            if str(match["user_a"]) == current_user_id:
                my_consent = bool(match.get("user_a_photo_consent"))
                partner_consent = bool(match.get("user_b_photo_consent"))
            else:
                my_consent = bool(match.get("user_b_photo_consent"))
                partner_consent = bool(match.get("user_a_photo_consent"))
            await mark_match_seen(db, current_user_id=current_user_id, match_id=str(match_id))

    # Resolve unlock status and photo carousel ordering
    match_wall_unlocked = False
    if is_self or mode == "public" or (mode == "matches_only" and has_match) or (mode == "blurred" and partner_consent):
        match_wall_unlocked = True

    unlocked_personal_items = []
    if match_wall_unlocked and personal_photos:
        signed_urls = await asyncio.gather(
            *[
                storage.create_signed_url(app.match_wall_photo_bucket, p["storage_path"], SIGNED_URL_TTL_SECONDS)
                for p in personal_photos
            ]
        )
        for p, url in zip(personal_photos, signed_urls):
            unlocked_personal_items.append(
                {
                    "id": p["id"],
                    "url": url,
                    "position": p.get("position", 0),
                    "tier": "match_wall",
                    "watermark": current_username,
                    "locked": False,
                    "is_blurred": False,
                }
            )

    all_photos = []
    if is_self or mode == "public" or (mode == "matches_only" and has_match):
        all_photos = unlocked_personal_items + personality_items
    elif mode == "matches_only" and not has_match:
        all_photos = personality_items
    else:  # mode == "blurred"
        if partner_consent:
            all_photos = personality_items + unlocked_personal_items
        else:
            blurred_personal_items = [
                {
                    "id": p["id"],
                    "url": storage.public_url(app.public_photo_bucket, _get_blurred_path(p["storage_path"])),
                    "position": p.get("position", 0),
                    "tier": "match_wall",
                    "locked": True,
                    "is_blurred": True,
                }
                for p in personal_photos
            ]
            all_photos = personality_items + blurred_personal_items

    return {
        "user_id": target_user_id,
        "username": target_user.get("username"),
        "display_name": target_profile.get("display_name"),
        "is_alias": bool(target_profile.get("is_alias", True)),
        "age": target_profile.get("age"),
        "city": target_profile.get("city"),
        "gender": target_profile.get("gender"),
        "orientation": target_profile.get("looking_for"),
        "looking_for": target_profile.get("looking_for"),
        "personal_photo_visibility": mode,
        "intent_tags": _as_list(target_profile.get("intent_tags")),
        "intents": _as_list(target_profile.get("intent_tags")),
        "smoker": target_profile.get("smoker"),
        "smoking": target_profile.get("smoker"),
        "drinker": target_profile.get("drinker"),
        "drinking": target_profile.get("drinker"),
        "pets": _as_list(target_profile.get("pets")),
        "favorite_songs": _as_list(target_profile.get("favorite_songs"))[:3],
        "interests": target_interests,
        "shared_interests": shared_interests,
        "bio": target_profile.get("bio"),
        "public_photos": all_photos,
        "public": personality_items,
        "personality": personality_items,
        "personal": unlocked_personal_items,
        "match_wall_count": match_wall_count,
        "match_id": match_id,
        "my_photo_consent": my_consent,
        "partner_photo_consent": partner_consent,
        "match_wall_unlocked": match_wall_unlocked,
        "match_wall": unlocked_personal_items if match_wall_unlocked else [],
        "has_match": has_match,
        "likes_you": likes_you,
        "watermark": current_username,
        "viewer_username": current_username,
    }
