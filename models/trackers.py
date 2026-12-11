from __future__ import annotations
import re
from typing import List, Optional, Dict, Literal, Any, Union
from pydantic import BaseModel, Field, ConfigDict, model_validator, field_validator

_AGE_SEP_RE = re.compile(r"[\s\-]+")
_CANONICAL_AGE_GROUPS = frozenset({"child", "teen", "young_adult", "adult", "middle_aged", "elder"})
_AGE_GROUP_ALIASES = {
    "kid": "child",
    "juvenile": "child",
    "preteen": "child",
    "pre_teen": "child",
    "toddler": "child",
    "teenager": "teen",
    "adolescent": "teen",
    "youth": "teen",
    "student": "teen",
    "youth_peer": "teen",
    "youngadult": "young_adult",
    "ya": "young_adult",
    "middleaged": "middle_aged",
    "middle_age": "middle_aged",
    "mid_aged": "middle_aged",
    "mid_adult": "middle_aged",
    "senior": "elder",
    "elderly": "elder",
    "old": "elder",
    "aged": "elder",
}


def _coerce_optional_age_group(v: Any) -> Optional[str]:
    """Normalize explicit age_group strings into one of the 6 canonical tiers or None."""
    if v is None or isinstance(v, (bool, int, float, list, dict, tuple, set)):
        return None
    s = str(v).replace("\x00", "").strip()
    while len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        s = s[1:-1].strip()
    s = _AGE_SEP_RE.sub("_", s.lower()).strip("_")
    if not s or s in ("none", "null", "undefined", "unknown", "n_a", "n/a", "na"):
        return None
    if s in _CANONICAL_AGE_GROUPS:
        return s
    return _AGE_GROUP_ALIASES.get(s)


class DictAccessibleModel(BaseModel):
    """Base Pydantic model that provides dict-like subscripting and .get() for legacy consumer compatibility."""
    def __getitem__(self, item: str) -> Any:
        try:
            return getattr(self, item)
        except AttributeError:
            raise KeyError(item)

    def get(self, item: str, default: Any = None) -> Any:
        return getattr(self, item, default)

    def __contains__(self, item: Any) -> bool:
        if not isinstance(item, str):
            return False
        if item in self.__class__.model_fields:
            return True
        extra = getattr(self, "__pydantic_extra__", None)
        return extra is not None and item in extra


class Appearance(DictAccessibleModel):
    model_config = ConfigDict(extra="allow")

    eye_color: Optional[str] = None
    hair_color: Optional[str] = None
    hair_length: Optional[str] = None
    hair_style: Optional[str] = None
    stature: Optional[str] = None
    physique: Optional[str] = None
    skin_color: Optional[str] = None
    skin_type: Optional[str] = None
    coat_color: Optional[str] = None
    distinctive_features: Optional[str] = None
    outfit_style: Optional[str] = None
    breast_size: Optional[str] = None
    penis_size: Optional[str] = None
    intimate_demeanor: Optional[str] = None
    intimate_dynamic: Optional[str] = None
    sensitive_spots: Optional[str] = None
    turn_ons: Optional[str] = None
    fetishes: Optional[str] = None
    intercourse_experience: Optional[str] = None
    oral_experience: Optional[str] = None

def _coerce_status_effects_list(v: Any) -> List[Union[str, Dict[str, Any]]]:
    """Coerces None, scalar, or mixed str/dict status payloads into clean items."""
    if not v:
        return []
    if isinstance(v, (str, dict)):
        items = [v]
    elif isinstance(v, (list, tuple, set)):
        items = list(v)
    else:
        return []
    cleaned: List[Union[str, Dict[str, Any]]] = []
    for item in items:
        if item is None:
            continue
        if isinstance(item, str):
            s = item.strip()
            if s:
                cleaned.append(s)
        elif isinstance(item, dict):
            if str(item.get("name", "")).strip():
                cleaned.append(item)
    return cleaned


class TrackerEntity(DictAccessibleModel):
    model_config = ConfigDict(extra="allow")

    name: str = Field(..., description="Exact character or entity name")
    role: Optional[str] = Field(default=None, description="Character role, title, or occupation")
    occupation: Optional[str] = Field(default=None)
    description: Optional[str] = Field(default=None, description="Brief identity or narrative summary")
    disposition: Optional[str] = Field(default=None, description="friendly, neutral, or hostile")
    faction: Optional[str] = Field(default=None, description="Faction or organization affiliation")
    club: Optional[str] = Field(default=None, description="School club or student organization")
    club_role: Optional[str] = Field(default=None, description="Position within club or faction, e.g. President, Captain")
    grade: Optional[str] = Field(default=None, description="Academic year or standing, e.g. Senior, Junior")
    clique: Optional[str] = Field(default=None, description="Social clique or group")
    race: Optional[str] = Field(default=None)
    species: Optional[str] = Field(default=None, description="Canonical animal species if beastfolk/hybrid, e.g. cat, fox, wolf, rabbit, tiger, lion, cheetah, fennec, mouse, bear, bird, reptile, snake, dragon, or human")
    social_role_type: Optional[str] = Field(default=None, description="student_peer, faculty_staff, adult_service, or general")
    gender: Optional[str] = Field(default=None)
    age: Optional[Union[int, str]] = Field(default=None)
    age_group: Optional[str] = Field(default=None)
    mannerisms: Optional[str] = Field(default=None)
    motivation: Optional[str] = Field(default=None)
    traits: List[str] = Field(default_factory=list)
    preferences: List[str] = Field(default_factory=list)
    appearance: Optional[Union[Appearance, Dict[str, Any], str]] = Field(default=None)
    level: Optional[int] = Field(default=None, description="Only if friendly companion or scaling enemy")
    hp: Optional[int] = Field(default=None)
    max_hp: Optional[int] = Field(default=None)
    mp: Optional[int] = Field(default=None)
    status_effects: List[Union[str, Dict[str, Any]]] = Field(default_factory=list, description="Short condition or mood tags (e.g. Bleeding, Stunned, Flustered, Angry, Scared, Aroused, Calm)")
    mood: Optional[str] = Field(default=None, description="Current emotional mood or state (e.g. Angry, Confused, Scared, Flustered, Aroused, Calm, Neutral)")
    descriptor: Optional[str] = Field(default=None, description="Short physical descriptor matching how the prose first describes this person (e.g. 'man in a disheveled investigator's coat')")

    @field_validator("age_group", mode="before")
    @classmethod
    def coerce_age_group(cls, v: Any) -> Optional[str]:
        return _coerce_optional_age_group(v)

    @field_validator("status_effects", mode="before")
    @classmethod
    def validate_status_effects(cls, v: Any) -> List[Union[str, Dict[str, Any]]]:
        return _coerce_status_effects_list(v)

    @field_validator("descriptor", mode="before")
    @classmethod
    def coerce_descriptor(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        s = str(v).strip()
        return s or None

    @field_validator("social_role_type", mode="before")
    @classmethod
    def coerce_social_role_type(cls, v: Any) -> Optional[str]:
        if not v:
            return None
        s = str(v).lower().strip()
        if s in ("student_peer", "peer", "classmate", "student", "contemporary"):
            return "student_peer"
        if s in ("faculty_staff", "faculty", "staff", "teacher", "principal"):
            return "faculty_staff"
        if s in ("adult_service", "service", "clerk", "cashier"):
            return "adult_service"
        if s in ("family_relative", "relative", "parent", "family"):
            return "family_relative"
        if s in ("general", "neutral"):
            return "general"
        return None

    @field_validator("level", mode="before")
    @classmethod
    def coerce_level(cls, v: Any) -> Optional[int]:
        """Ensure level is never None or <=0 when present; default hostile entities to 1."""
        if v is None:
            return 1
        try:
            v = int(v)
        except (TypeError, ValueError):
            return 1
        return max(1, v)

    @model_validator(mode="before")
    @classmethod
    def coerce_from_str(cls, data: Any) -> Any:
        if isinstance(data, str):
            return {"name": data.strip()}
        return data

class CharacterOutcome(DictAccessibleModel):
    name: str = Field(..., description="Exact character name")
    hp_change: int = Field(default=0)
    temp_hp_change: int = Field(default=0)
    mp_change: int = Field(default=0)
    gold_change: int = Field(default=0)
    items_gained: List[str] = Field(default_factory=list)
    items_lost: List[str] = Field(default_factory=list)
    status_effects: List[Union[str, Dict[str, Any]]] = Field(default_factory=list, description="Short condition tags")

    @field_validator("status_effects", mode="before")
    @classmethod
    def validate_status_effects(cls, v: Any) -> List[Union[str, Dict[str, Any]]]:
        return _coerce_status_effects_list(v)

    @field_validator("hp_change", "temp_hp_change", "mp_change", "gold_change", mode="before")
    @classmethod
    def coerce_int_zero(cls, v: Any) -> int:
        if v is None:
            return 0
        try:
            return int(v)
        except (TypeError, ValueError):
            return 0

class EntityAudit(DictAccessibleModel):
    present_named_characters: List[str] = Field(default_factory=list, description="EVERY named individual physically present in the immediate room right now")
    speaking_characters: List[str] = Field(default_factory=list, description="NPCs who speak aloud in this scene")
    departed_characters: List[str] = Field(default_factory=list, description="NPCs who departed, exited, said goodbye, or left during this turn")

class NewEntity(DictAccessibleModel):
    model_config = ConfigDict(extra="allow")

    type: str = Field(default="person", description="person, place, or faction")
    name: str = Field(..., description="Token if new")
    role: Optional[str] = None
    occupation: Optional[str] = None
    faction: Optional[str] = None
    club: Optional[str] = None
    club_role: Optional[str] = None
    grade: Optional[str] = None
    clique: Optional[str] = None
    location: Optional[str] = None
    race: Optional[str] = None
    species: Optional[str] = Field(default=None, description="Canonical animal species if beastfolk/hybrid, e.g. cat, fox, wolf, rabbit, tiger, lion, cheetah, fennec, mouse, bear, bird, reptile, snake, dragon, or human")
    social_role_type: Optional[str] = Field(default=None, description="student_peer, faculty_staff, adult_service, or general")
    gender: Optional[str] = None
    age: Optional[Union[int, str]] = None
    age_group: Optional[str] = Field(default=None, description="Optional apparent life stage: child|teen|young_adult|adult|middle_aged|elder")
    appearance: Optional[Union[Appearance, Dict[str, Any], str]] = None
    description: Optional[str] = None
    disposition: Optional[str] = None
    traits: List[str] = Field(default_factory=list, description="2-3 traits")
    preferences: List[str] = Field(default_factory=list)
    motivation: Optional[str] = None
    mannerisms: Optional[str] = None
    descriptor: Optional[str] = Field(default=None, description="Short physical descriptor matching how the prose first describes this person (e.g. 'man in a disheveled investigator's coat')")

    @field_validator("age_group", mode="before")
    @classmethod
    def coerce_new_entity_age_group(cls, v: Any) -> Optional[str]:
        return _coerce_optional_age_group(v)

    @field_validator("descriptor", mode="before")
    @classmethod
    def coerce_descriptor(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        s = str(v).strip()
        return s or None

    @field_validator("social_role_type", mode="before")
    @classmethod
    def coerce_social_role_type(cls, v: Any) -> Optional[str]:
        if not v:
            return None
        s = str(v).lower().strip()
        if s in ("student_peer", "peer", "classmate", "student", "contemporary"):
            return "student_peer"
        if s in ("faculty_staff", "faculty", "staff", "teacher", "principal"):
            return "faculty_staff"
        if s in ("adult_service", "service", "clerk", "cashier"):
            return "adult_service"
        if s in ("family_relative", "relative", "parent", "family"):
            return "family_relative"
        if s in ("general", "neutral"):
            return "general"
        return None

class MerchantEncounter(DictAccessibleModel):
    model_config = ConfigDict(extra="allow")

    present: bool = False
    name: Optional[str] = None
    description: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def coerce_merchant_dict(cls, data: Any) -> Any:
        if not data:
            return {"present": False}
        if isinstance(data, dict):
            # Check for dummy/filler keys e.g. {'_this_field_is_intentionally_left_blank...': 'OK'}
            has_valid_info = bool(data.get("name") or data.get("description") or data.get("goods"))
            if "present" not in data:
                return {"present": has_valid_info, "name": data.get("name"), "description": data.get("description")}
            p_val = data["present"]
            if isinstance(p_val, str):
                data["present"] = p_val.lower() in ("true", "1", "yes")
        return data

class RelationshipUpdate(DictAccessibleModel):
    model_config = ConfigDict(extra="allow")

    npc_name: str
    delta_score: int = Field(default=0, description="-10 to +10")
    track: Optional[Literal["platonic", "romantic"]] = None
    interaction_tone: Optional[Literal["warm", "neutral", "hostile", "flirtatious", "prying"]] = None
    trait_alignment: Optional[Literal["resonated", "clashed", "none"]] = None
    role: Optional[str] = None
    description: Optional[str] = None
    faction: Optional[str] = None
    club: Optional[str] = None
    club_role: Optional[str] = None
    grade: Optional[str] = None
    milestone_event: Optional[Literal["first_kiss", "kiss", "date", "confession", "oral_give", "oral_receive", "intercourse", "none"]] = None
    memory_summary: Optional[str] = None
    revealed_attributes: List[str] = Field(default_factory=list)
    intimate_revealed: Optional[bool] = None
    sensitive_spots_revealed: Optional[bool] = None
    turn_ons_revealed: Optional[bool] = None
    fetishes_revealed: Optional[bool] = None
    demeanor_revealed: Optional[bool] = None
    dynamic_revealed: Optional[bool] = None
    intercourse_revealed: Optional[bool] = None
    oral_revealed: Optional[bool] = None
    intercourse_experience: Optional[str] = None
    oral_experience: Optional[str] = None
    new_sensitive_spots: Optional[str] = None
    new_turn_ons: Optional[str] = None
    new_fetishes: Optional[str] = None
    new_demeanor: Optional[str] = None
    new_dynamic: Optional[str] = None
    new_traits: List[str] = Field(default_factory=list)
    new_preferences: List[str] = Field(default_factory=list)
    disclosed_likes: List[str] = Field(default_factory=list)
    disclosed_dislikes: List[str] = Field(default_factory=list)
    disclosed_intimate_facts: List[str] = Field(default_factory=list)

    @field_validator("delta_score", mode="before")
    @classmethod
    def coerce_delta_score(cls, v: Any) -> int:
        if v is None:
            return 0
        try:
            return int(v)
        except (TypeError, ValueError):
            return 0

    @field_validator("interaction_tone", mode="before")
    @classmethod
    def coerce_interaction_tone(cls, v: Any) -> Optional[str]:
        if not v:
            return None
        s = str(v).lower().strip()
        return s if s in ("warm", "neutral", "hostile", "flirtatious", "prying") else None

    @field_validator("trait_alignment", mode="before")
    @classmethod
    def coerce_trait_alignment(cls, v: Any) -> Optional[str]:
        if not v:
            return None
        s = str(v).lower().strip()
        return s if s in ("resonated", "clashed", "none") else None

    @field_validator("disclosed_likes", "disclosed_dislikes", "disclosed_intimate_facts", mode="before")
    @classmethod
    def coerce_disclosed_fact_lists(cls, v: Any) -> List[str]:
        if not v:
            return []
        if isinstance(v, str):
            return [x.strip() for x in v.split(",") if x.strip()]
        if isinstance(v, (list, tuple)):
            return [str(x).strip() for x in v if str(x or "").strip()]
        if isinstance(v, dict):
            out: List[str] = []
            for val in v.values():
                if isinstance(val, str):
                    out.extend(x.strip() for x in val.split(",") if x.strip())
                elif isinstance(val, (list, tuple)):
                    out.extend(str(x).strip() for x in val if str(x or "").strip())
            return out
        return []

class FactionUpdate(DictAccessibleModel):
    faction_name: str
    delta_score: int = Field(default=0)
    notes: Optional[str] = None

    @field_validator("delta_score", mode="before")
    @classmethod
    def coerce_delta_score(cls, v: Any) -> int:
        if v is None:
            return 0
        try:
            return int(v)
        except (TypeError, ValueError):
            return 0

