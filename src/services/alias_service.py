"""Reddit-style alias generator — AdjectiveNoun + digits, seeded but not revealing."""

from __future__ import annotations

import hashlib
import re

# Soft, locally flavored banks (Latin script). Avoid rare/traceable real given names.
_ADJECTIVES: tuple[str, ...] = (
    "Quiet", "Soft", "Late", "Dusty", "Bright", "Calm", "Hidden", "Citrus",
    "Olive", "Amber", "Silver", "Cedar", "Sunny", "Misty", "Bold", "Keen",
    "Wild", "Gentle", "Rapid", "Silent", "Cosmic", "Lucky", "Rusty", "Velvet",
    "Northern", "Desert", "Urban", "Neon", "Pale", "Warm",
)

_NOUNS: tuple[str, ...] = (
    "Cedar", "Zaatar", "Olive", "Nimbus", "Falcon", "Citrus", "Nettle",
    "Comet", "Pebble", "Saffron", "Orchard", "Lantern", "Mosaic", "Harbor",
    "Canyon", "Mirage", "Sparrow", "Thyme", "Circuit", "Galaxy", "River",
    "Summit", "Breeze", "Ember", "Cipher", "Lotus", "Quill", "Orbit",
)


def _normalize(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9\s\-']", "", name).strip()


def _seed_int(text: str, salt: str = "") -> int:
    digest = hashlib.sha256(f"{text}:{salt}".encode("utf-8")).hexdigest()
    return int(digest[:12], 16)


def _pick(pool: tuple[str, ...], seed: int, offset: int = 0) -> str:
    return pool[(seed + offset) % len(pool)]


def _digits(seed: int, length: int = 4) -> str:
    mod = 10**length
    return f"{seed % mod:0{length}d}"


def suggest_aliases(real_name: str = "") -> list[str]:
    """
    Generate 5 Reddit-like pseudonyms (AdjectiveNoun + optional digits).

    Uses the input only as entropy so suggestions feel fresh per name without
    echoing the real name itself.
    """
    cleaned = _normalize(real_name)
    if not cleaned:
        import random
        import time
        base = _seed_int(f"{time.time_ns()}:{random.random()}")
    else:
        base = _seed_int(cleaned.lower())

    suggestions: list[str] = []
    seen: set[str] = set()

    patterns = (
        # QuietCedar4821
        lambda s, i: f"{_pick(_ADJECTIVES, s, i)}{_pick(_NOUNS, s, i + 3)}{_digits(s + i)}",
        # soft_zaatar_91
        lambda s, i: f"{_pick(_ADJECTIVES, s, i + 5).lower()}_{_pick(_NOUNS, s, i + 7).lower()}_{_digits(s + i * 11, 2)}",
        # MistyOrchard
        lambda s, i: f"{_pick(_ADJECTIVES, s, i + 9)}{_pick(_NOUNS, s, i + 11)}",
        # Neon-Thyme-4402
        lambda s, i: f"{_pick(_ADJECTIVES, s, i + 13)}-{_pick(_NOUNS, s, i + 15)}-{_digits(s + i * 17)}",
        # citrus_comet7
        lambda s, i: f"{_pick(_NOUNS, s, i + 19).lower()}_{_pick(_ADJECTIVES, s, i + 21).lower()}{_digits(s + i * 23, 1)}",
    )

    for idx, pattern in enumerate(patterns):
        candidate = pattern(base, idx * 31)
        # Never return something that contains the raw name.
        if cleaned.lower() and cleaned.lower() in candidate.lower():
            candidate = pattern(base ^ 0xABCDEF, idx * 47)
        key = candidate.lower()
        if key in seen:
            continue
        seen.add(key)
        suggestions.append(candidate)

    # Fill if somehow short.
    fill = 0
    while len(suggestions) < 5:
        candidate = f"{_pick(_ADJECTIVES, base, fill)}{_pick(_NOUNS, base, fill + 2)}{_digits(base + fill * 99)}"
        fill += 1
        if candidate.lower() not in seen:
            seen.add(candidate.lower())
            suggestions.append(candidate)

    return suggestions[:5]
