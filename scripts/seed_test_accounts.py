"""Seed 35 Jordanian test accounts and stock photos into Supabase.

Run from the repository root:
    uv run python scripts/seed_test_accounts.py
    uv run python scripts/seed_test_accounts.py --like-username your_test_username

The script reads SUPABASE_URL and SUPABASE_SERVICE_KEY from the environment or
the local .dev.vars file. It uses the application's password hash function so
the generated accounts work with the normal login endpoint.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from services.auth_service import hash_password  # noqa: E402


ACCOUNT_COUNT = 35
PUBLIC_BUCKET = "public-photos"
MATCH_WALL_BUCKET = "match-wall-photos"
CITIES = ["Amman", "Irbid", "Zarqa", "Jerash", "Aqaba", "Madaba", "Salt"]
NAMES = [
    "Rana", "Yazan", "Lina", "Omar", "Dana", "Kareem", "Nour", "Sami", "Maya",
    "Tareq", "Hala", "Laith", "Reem", "Zaid", "Farah", "Adam", "Sawsan", "Nabil",
    "Leen", "Faris", "Jana", "Rami", "Mira", "Alaa", "Tala", "Iyad", "Nadine",
    "Basil", "Yara", "Khaled", "Razan", "Elias", "Salma", "Jad", "Lara",
]
ALIASES = [
    "DesertReader", "AmmanAfterDark", "OliveBranch", "WadiWanderer", "CoffeeInJabal",
    "QuietComet", "SaffronSky", "BookishNomad", "CedarAndClay", "SunsetMajlis",
    "MintTeaMuse", "RomanRoads", "SandstoneSong", "JasmineWindow", "BlueDoorJordan",
    "LateNightKunafa", "PetraPostcard", "CitrusHour", "BalconyBreeze", "KindredSteps",
    "MoonlitMansaf", "CanvasAndCoffee", "AqabaTide", "SmallGoodThings", "NorthernLight",
    "StreetSideStories", "GoldenHourJO", "PaperAndPine", "GentleOrbit", "FigTreeFriend",
    "VinylAndVistas", "WildThyme", "OpenNotebook", "SoftSpoken", "HilltopHello",
]
BIOS = [
    "Usually found with a coffee, a paperback, and a very optimistic weekend plan.",
    "Looking for kindness, steady conversation, and someone who enjoys Jordan one small adventure at a time.",
    "Architect by weekday, long-walk enthusiast by choice. I appreciate warmth and clear intentions.",
    "I make a serious case for roadside tea, good playlists, and checking in on people.",
    "Quiet at first, playful once comfortable. Here for something thoughtful and real.",
    "I collect neighborhood recommendations and believe every city has a perfect sunset spot.",
    "Family-minded, curious, and happiest around friends, food, and a well-planned trip.",
]
SONGS = [
    "Fairuz — Nassam Alayna El Hawa", "Autostrad — Shou Bek", "Mashrou' Leila — Fasateen",
    "El Morabba3 — Ya Zein", "47Soul — Intro to Shamstep", "Bu Kolthoum — Matar",
    "Omar Khairat — El Leila El Kebira", "Saint Levant — Very Few Friends",
]
INTERESTS = [
    "☕ Specialty coffee", "📚 Reading", "🎬 Cinema", "🥾 Hiking", "🎨 Art galleries",
    "🍳 Cooking", "🎶 Live music", "✈️ Weekend trips", "🌿 Plants", "🐈 Cats",
    "🐕 Dogs", "🏛️ History", "📷 Photography", "🏊 Swimming", "🎲 Board games",
    "🧘 Wellness", "🚲 Cycling", "🍰 Baking", "🪴 Home projects", "🧩 Puzzles",
]
INTENTS = ["serious", "genuine_marriage", "friends_first", "lavender_marriage", "casual"]


def load_local_env() -> dict[str, str]:
    values: dict[str, str] = {}
    path = ROOT / ".dev.vars"
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


class SupabaseSeeder:
    def __init__(self, url: str, service_key: str) -> None:
        self.url = url.rstrip("/")
        self.rest_url = f"{self.url}/rest/v1"
        self.storage_url = f"{self.url}/storage/v1"
        self.headers = {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
        }
        self.client = httpx.Client(follow_redirects=True, timeout=45.0)

    def close(self) -> None:
        self.client.close()

    def _check(self, response: httpx.Response) -> Any:
        if response.is_success:
            return response.json() if response.content else None
        raise RuntimeError(f"{response.request.method} {response.request.url}: {response.status_code} {response.text}")

    def select_one(self, table: str, **filters: str) -> dict[str, Any] | None:
        params = {"select": "*", "limit": "1", **filters}
        rows = self._check(self.client.get(f"{self.rest_url}/{table}", headers=self.headers, params=params))
        return rows[0] if rows else None

    def insert(self, table: str, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {**self.headers, "Prefer": "return=representation"}
        rows = self._check(self.client.post(f"{self.rest_url}/{table}", headers=headers, json=payload))
        return rows[0]

    def upsert(self, table: str, payload: dict[str, Any], conflict: str) -> None:
        headers = {**self.headers, "Prefer": "resolution=merge-duplicates,return=minimal"}
        self._check(
            self.client.post(
                f"{self.rest_url}/{table}",
                headers=headers,
                params={"on_conflict": conflict},
                json=payload,
            )
        )

    def ensure_bucket(self, name: str, public: bool) -> None:
        buckets = self._check(self.client.get(f"{self.storage_url}/bucket", headers=self.headers))
        if any((bucket.get("id") or bucket.get("name")) == name for bucket in buckets):
            return
        self._check(
            self.client.post(
                f"{self.storage_url}/bucket",
                headers=self.headers,
                json={"id": name, "name": name, "public": public, "file_size_limit": 2_097_152},
            )
        )

    def upload_photo(self, bucket: str, path: str, contents: bytes) -> None:
        headers = {**self.headers, "Content-Type": "image/jpeg", "x-upsert": "true"}
        self._check(self.client.post(f"{self.storage_url}/object/{bucket}/{path}", headers=headers, content=contents))

    def fetch_photo(self, seed: str) -> bytes:
        response = self.client.get(f"https://picsum.photos/seed/{seed}/600/800")
        if not response.is_success:
            raise RuntimeError(f"Could not fetch stock image {seed}: {response.status_code}")
        return response.content


def profile_for(index: int) -> dict[str, Any]:
    rng = random.Random(f"clementine-profile-{index}")
    gender = "female" if index % 2 == 0 else "male"
    return {
        "username": f"seed_jordan_{index:02d}",
        "password": f"ClementineTest!{index:02d}",
        "display_name": NAMES[index - 1] if index % 3 else ALIASES[index - 1],
        "is_alias": index % 3 == 0,
        "city": CITIES[(index - 1) % len(CITIES)],
        "age": 21 + ((index * 3) % 18),
        "gender": gender,
        "looking_for": ["male", "female", "both"][(index - 1) % 3],
        "religious_background": rng.choice(["muslim", "christian"]),
        "same_background_only": rng.choice([True, False]),
        "looking_age_min": max(21, 21 + ((index * 3) % 18) - rng.randint(2, 5)),
        "looking_age_max": min(50, 21 + ((index * 3) % 18) + rng.randint(5, 10)),
        "intent_tags": rng.sample(INTENTS, rng.randint(1, 3)),
        "smoker": rng.choice(["never", "socially", "no"]),
        "drinker": rng.choice(["never", "socially", "occasionally"]),
        "pets": rng.sample(["cats", "dogs", "birds", "none"], rng.randint(1, 2)),
        "favorite_songs": rng.sample(SONGS, 3),
        "interests": rng.sample(INTERESTS, rng.randint(4, 8)),
        "bio": BIOS[(index - 1) % len(BIOS)],
    }


def seed_account(seeder: SupabaseSeeder, index: int) -> dict[str, Any]:
    profile = profile_for(index)
    existing = seeder.select_one("users", username=f"eq.{profile['username']}")
    if existing:
        user_id = str(existing["id"])
    else:
        user = seeder.insert(
            "users",
            {
                "username": profile["username"],
                "password_hash": hash_password(profile["password"]),
                "is_panic_mode": False,
                "is_banned": False,
            },
        )
        user_id = str(user["id"])

    profile_payload = {key: value for key, value in profile.items() if key not in {"username", "password"}}
    seeder.upsert("profiles", {"user_id": user_id, **profile_payload}, "user_id")
    return {"user_id": user_id, **profile}


def seed_photos(seeder: SupabaseSeeder, account: dict[str, Any]) -> int:
    rng = random.Random(f"clementine-photos-{account['username']}")
    count = 0
    for tier, bucket in (("public", PUBLIC_BUCKET), ("match_wall", MATCH_WALL_BUCKET)):
        for position in range(rng.randint(2, 6)):
            seed = f"{account['username']}-{tier}-{position}"
            path = f"seed/{account['username']}/{tier}-{position}.jpg"
            seeder.upload_photo(bucket, path, seeder.fetch_photo(seed))
            existing = seeder.select_one(
                "photos",
                user_id=f"eq.{account['user_id']}",
                storage_path=f"eq.{path}",
            )
            if not existing:
                seeder.insert(
                    "photos",
                    {
                        "user_id": account["user_id"],
                        "storage_path": path,
                        "tier": tier,
                        "visibility": "hidden",
                        "position": position,
                    },
                )
            count += 1
    return count


def write_credentials(accounts: list[dict[str, Any]]) -> Path:
    output = ROOT / "test_accounts.txt"
    headers = ("username", "password", "display_name", "gender", "orientation", "city", "age")
    rows = [headers]
    for account in accounts:
        rows.append(
            (
                account["username"], account["password"], account["display_name"], account["gender"],
                account["looking_for"], account["city"], str(account["age"]),
            )
        )
    widths = [max(len(row[column]) for row in rows) for column in range(len(headers))]
    lines = [" | ".join(value.ljust(widths[i]) for i, value in enumerate(rows[0]))]
    lines.append("-+-".join("-" * width for width in widths))
    lines.extend(" | ".join(value.ljust(widths[i]) for i, value in enumerate(row)) for row in rows[1:])
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed 35 Clementine test accounts into Supabase.")
    parser.add_argument("--like-username", help="Username to receive likes from roughly 40%% of seeded accounts.")
    args = parser.parse_args()

    local_env = load_local_env()
    supabase_url = os.environ.get("SUPABASE_URL") or local_env.get("SUPABASE_URL")
    service_key = os.environ.get("SUPABASE_SERVICE_KEY") or local_env.get("SUPABASE_SERVICE_KEY")
    if not supabase_url or not service_key:
        raise SystemExit("Set SUPABASE_URL and SUPABASE_SERVICE_KEY in the environment or .dev.vars.")

    seeder = SupabaseSeeder(supabase_url, service_key)
    try:
        seeder.ensure_bucket(PUBLIC_BUCKET, public=True)
        seeder.ensure_bucket(MATCH_WALL_BUCKET, public=False)
        accounts = [seed_account(seeder, index) for index in range(1, ACCOUNT_COUNT + 1)]
        photo_count = sum(seed_photos(seeder, account) for account in accounts)

        if args.like_username:
            target = seeder.select_one("users", username=f"eq.{args.like_username}")
            if not target:
                raise SystemExit(f"No user named {args.like_username!r} exists; create or choose the target first.")
            target_id = str(target["id"])
            likers = [account for account in accounts if account["user_id"] != target_id]
            for account in random.Random("clementine-incoming-likes").sample(likers, min(14, len(likers))):
                seeder.upsert(
                    "swipes",
                    {"actor_id": account["user_id"], "target_id": target_id, "direction": "like"},
                    "actor_id,target_id",
                )

        credentials = write_credentials(accounts)
        print(f"Seeded {len(accounts)} accounts and {photo_count} photos.")
        if args.like_username:
            print(f"Added incoming likes for {args.like_username}.")
        print(f"Credentials written to {credentials}")
    finally:
        seeder.close()


if __name__ == "__main__":
    main()
