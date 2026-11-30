import re
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from config import INTERESTS_MAX, INTERESTS_MIN

# Letters (Latin + Arabic), optional spaces/dashes between parts — no digits/underscores.
_REAL_NAME_RE = re.compile(
    r"^[A-Za-z\u0600-\u06FF]+(?:[ -][A-Za-z\u0600-\u06FF]+)*$"
)


def validate_real_display_name(name: str) -> str:
    cleaned = (name or "").strip()
    if not cleaned:
        raise ValueError("Real name is required")
    if "_" in cleaned:
        raise ValueError("Real names can't include underscores")
    if any(ch.isdigit() for ch in cleaned):
        raise ValueError("Real names can't include numbers")
    if not _REAL_NAME_RE.fullmatch(cleaned):
        raise ValueError("Real names may only use letters, spaces, and dashes")
    letter_count = sum(1 for ch in cleaned if ch.isalpha())
    if letter_count < 3:
        raise ValueError("Real names need at least 3 letters")
    return cleaned

JordanCity = Literal[
    "Amman",
    "Irbid",
    "Zarqa",
    "Jerash",
    "Aqaba",
    "Madaba",
    "Salt",
    "Karak",
    "Other",
]

Gender = Literal["male", "female"]
LookingFor = Literal["male", "female", "both"]
ReligiousBackground = Literal[
    "muslim_heritage",
    "christian_heritage",
    "other_heritage",
    "prefer_not_to_say",
    "muslim",
    "christian",
]

IntentTag = Literal[
    "friends_first", "serious", "genuine_marriage", "lavender_marriage", "casual"
]

SmokerLevel = Literal["never", "vape_only", "socially", "regularly", "heavily"]
DrinkerLevel = Literal["never", "rarely", "social", "weekends", "often"]

PetType = Literal["cat", "dog", "bird", "fish", "other", "none"]

JORDAN_CITIES: tuple[str, ...] = (
    "Amman",
    "Irbid",
    "Zarqa",
    "Jerash",
    "Aqaba",
    "Madaba",
    "Salt",
    "Karak",
    "Other",
)


PersonalPhotoVisibility = Literal["public", "matches_only", "blurred"]

class ProfileUpdateRequest(BaseModel):
    display_name: Optional[str] = Field(default=None, max_length=80)
    is_alias: bool = True
    city: JordanCity
    age: int = Field(..., ge=18, le=50)
    gender: Gender
    looking_for: LookingFor
    religious_background: ReligiousBackground
    same_background_only: bool = False
    looking_age_min: int = Field(default=18, ge=18, le=60)
    looking_age_max: int = Field(default=60, ge=18, le=60)
    personal_photo_visibility: Optional[PersonalPhotoVisibility] = "blurred"
    intent_tags: list[IntentTag] = Field(default_factory=list)
    smoker: Optional[SmokerLevel] = None
    drinker: Optional[DrinkerLevel] = None
    pets: list[PetType] = Field(default_factory=list)
    favorite_songs: list[str] = Field(default_factory=list, max_length=3)
    interests: list[str] = Field(default_factory=list)
    bio: Optional[str] = Field(default=None, max_length=500)

    @field_validator("favorite_songs")
    @classmethod
    def validate_songs(cls, value: list[str]) -> list[str]:
        cleaned = [s.strip() for s in value if s and s.strip()]
        if len(cleaned) > 3:
            raise ValueError("favorite_songs allows at most 3 songs")
        return cleaned

    @field_validator("interests")
    @classmethod
    def validate_interests(cls, value: list[str]) -> list[str]:
        cleaned = [s.strip() for s in value if s and s.strip()]
        # Dedupe while preserving order
        seen: set[str] = set()
        ordered: list[str] = []
        for item in cleaned:
            key = item.casefold()
            if key in seen:
                continue
            seen.add(key)
            ordered.append(item)
        if len(ordered) < INTERESTS_MIN or len(ordered) > INTERESTS_MAX:
            if INTERESTS_MIN > 0:
                raise ValueError(f"Pick between {INTERESTS_MIN} and {INTERESTS_MAX} interests")
            else:
                raise ValueError(f"Pick up to {INTERESTS_MAX} interests")
        return ordered

    @field_validator("intent_tags")
    @classmethod
    def validate_intents(cls, value: list[IntentTag]) -> list[IntentTag]:
        # Preserve order, drop duplicates.
        seen: set[str] = set()
        ordered: list[IntentTag] = []
        for item in value:
            if item not in seen:
                seen.add(item)
                ordered.append(item)
        return ordered

    @field_validator("pets")
    @classmethod
    def validate_pets(cls, value: list[PetType]) -> list[PetType]:
        if "none" in value and len(value) > 1:
            return ["none"]
        seen: set[str] = set()
        ordered: list[PetType] = []
        for item in value:
            if item not in seen:
                seen.add(item)
                ordered.append(item)
        return ordered

    @model_validator(mode="after")
    def validate_display_name_rules(self) -> "ProfileUpdateRequest":
        if self.display_name is not None:
            self.display_name = self.display_name.strip() or None
        if self.is_alias is False:
            if not self.display_name:
                raise ValueError("Real name is required when [Real Name] is selected")
            self.display_name = validate_real_display_name(self.display_name)
        if self.looking_age_min > self.looking_age_max:
            raise ValueError("looking_age_min cannot be greater than looking_age_max")
        if self.religious_background == "prefer_not_to_say":
            self.same_background_only = False
        return self


class AliasSuggestResponse(BaseModel):
    name: str
    suggestions: list[str]


class DeleteAccountRequest(BaseModel):
    password: str = Field(..., min_length=1)
