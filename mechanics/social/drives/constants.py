"""Constants, thresholds, axis weights, and natural-language cues for the Layer-2 NPC Drive Engine."""
from __future__ import annotations

from collections.abc import Mapping
import json
import re
from typing import Any

# ---------------------------------------------------------------------------
# 7-Stage Progression State Machine (S0-S6)
# ---------------------------------------------------------------------------

STAGE_CODES: tuple[str, ...] = ("S0", "S1", "S2", "S3", "S4", "S5", "S6")

STAGE_KEY_MAP: dict[str, str] = {
    "S0": "social",
    "S1": "soft_romance",
    "S2": "charged",
    "S3": "early_intimacy",
    "S4": "foreplay",
    "S5": "intercourse",
    "S6": "aftercare",
}

STAGE_KEY_TO_CODE: dict[str, str] = {v: k for k, v in STAGE_KEY_MAP.items()}

STAGE_ORDER: dict[str, int] = {code: idx for idx, code in enumerate(STAGE_CODES)}

STAGE_SOFT_CAPS: dict[str, int] = {
    "S0": 0,
    "S1": 15,
    "S2": 30,
    "S3": 45,
    "S4": 55,
    "S5": 100,
    "S6": 0,
}

# ---------------------------------------------------------------------------
# Drive Taxonomies & Cooldown Constants
# ---------------------------------------------------------------------------

DRIVE_STATES: tuple[str, ...] = ("neutral", "wants_romance", "lustful", "afterglow")
VISIBLE_DRIVE_STATES: tuple[str, ...] = ("wants_romance", "lustful", "afterglow")

S0_SOCIAL_DRIVES: tuple[str, ...] = (
    "curiosity",
    "companionship",
    "confiding",
    "restless_activity",
    "romantic_spark",
)

PHONE_PRIME_KINDS: tuple[str, ...] = ("none", "flirt", "spicy", "meetup")
PHONE_PRIME_PRIORITY: dict[str, int] = {
    "none": 0,
    "flirt": 1,
    "spicy": 2,
    "meetup": 2,
}

CONFESSION_DECLINE_COOLDOWN_DAYS: int = 4
CONFESSION_BID_MIN_AFFINITY: int = 80

DRIVE_HEAT_MAX: int = 100
DRIVE_WANTS_ROMANCE_HEAT_THRESHOLD: int = 35
DRIVE_LUSTFUL_HEAT_THRESHOLD_DEFAULT: int = 65
DRIVE_LUSTFUL_HEAT_THRESHOLD_EAGER: int = 50

EAGER_LUSTFUL_OPENNESS_TIERS: frozenset[str] = frozenset({"bold", "shameless"})
EAGER_LUSTFUL_DYNAMIC_IDS: frozenset[str] = frozenset({"voracious", "commanding"})

S0_DRIVE_CADENCE_MIN_TURNS: int = 2
S0_DRIVE_CADENCE_MAX_TURNS: int = 3

# Openness-tiered affinity thresholds for romantic & intimate drives (Spec §4.3)
DRIVE_AFFINITY_THRESHOLDS: dict[str, dict[str, int | None]] = {
    "prude": {
        "wants_romance_platonic": 95,
        "wants_romance_romantic": 0,
        "lustful_platonic": None,  # Never lustful on platonic track
        "lustful_romantic": 100,   # Also requires warming_up / trusting_private comfort or prior shared intimacy
    },
    "moderate": {
        "wants_romance_platonic": 75,
        "wants_romance_romantic": 0,
        "lustful_platonic": None,  # Never lustful on platonic track unless shared_intimate_count >= 1
        "lustful_romantic": 60,
    },
    "bold": {
        "wants_romance_platonic": 60,
        "wants_romance_romantic": 0,
        "lustful_platonic": 85,
        "lustful_romantic": 50,
    },
    "shameless": {
        "wants_romance_platonic": 35,
        "wants_romance_romantic": 0,
        "lustful_platonic": 45,
        "lustful_romantic": 25,
    },
}

# Pre-scene deterministic arrival bonuses & axis weights
PHONE_PRIME_ARRIVAL_BONUS: dict[str, dict[str, float]] = {
    "none": {"wants_romance": 0.0, "lustful": 0.0},
    "flirt": {"wants_romance": 0.30, "lustful": 0.0},
    "spicy": {"wants_romance": 0.10, "lustful": 0.40},
    "meetup": {"wants_romance": 0.15, "lustful": 0.40},
}

OPENNESS_ARRIVAL_BASE: dict[str, dict[str, float]] = {
    "prude": {"wants_romance": 0.16, "lustful": 0.06},
    "moderate": {"wants_romance": 0.24, "lustful": 0.14},
    "bold": {"wants_romance": 0.30, "lustful": 0.26},
    "shameless": {"wants_romance": 0.26, "lustful": 0.40},
}

DYNAMIC_DRIVE_WEIGHTS: dict[str, dict[str, float]] = {
    "commanding": {"wants_romance": 0.05, "lustful": 0.16, "direct_escalate": 0.78},
    "provocateur": {"wants_romance": 0.08, "lustful": 0.10, "direct_escalate": 0.62},
    "surrendering": {"wants_romance": 0.12, "lustful": 0.04, "direct_escalate": 0.20},
    "voracious": {"wants_romance": 0.04, "lustful": 0.22, "direct_escalate": 0.85},
    "unhurried": {"wants_romance": 0.16, "lustful": 0.00, "direct_escalate": 0.15},
    "devoted": {"wants_romance": 0.10, "lustful": 0.08, "direct_escalate": 0.45},
    "reciprocal": {"wants_romance": 0.09, "lustful": 0.09, "direct_escalate": 0.48},
}

# Demeanor-flavored temporary composure dip (-8 to -15) when declining an NPC confession bid
CONFESSION_DECLINE_COMPOSURE_DIP: dict[str, int] = {
    "ardent": -15,
    "bashful": -14,
    "tender": -12,
    "sultry": -10,
    "candid": -10,
    "witty": -8,
    "composed": -8,
}

# ---------------------------------------------------------------------------
# Safety, Kinship, Composure, Role & Companion Venue Gate Tokens
# ---------------------------------------------------------------------------

ROMANTIC_TRACK_ALIASES: frozenset[str] = frozenset(
    {"romantic", "romance", "dating", "lover", "lovers", "partner", "spouse", "engaged"}
)

KIN_TABOO_TIE_TYPES: frozenset[str] = frozenset(
    {
        "sibling",
        "brother",
        "sister",
        "parent",
        "father",
        "mother",
        "child",
        "son",
        "daughter",
        "cousin",
        "guardian",
        "kin",
        "family",
        "aunt",
        "uncle",
        "niece",
        "nephew",
        "grandparent",
        "grandmother",
        "grandfather",
        "stepbrother",
        "stepsister",
        "stepparent",
        "stepmother",
        "stepfather",
        "half_sibling",
    }
)

# SQL `contacts.household_role` defaults to 'child', so never match bare 'child' from `household_role`
HOUSEHOLD_KIN_ROLES: frozenset[str] = frozenset(
    {
        "father",
        "mother",
        "parent",
        "brother",
        "sister",
        "sibling",
        "twin",
        "guardian",
        "cousin",
        "aunt",
        "uncle",
        "grandmother",
        "grandfather",
        "grandparent",
        "stepbrother",
        "stepsister",
        "stepmother",
        "stepfather",
    }
)

KIN_TABOO_ROLE_TOKENS: tuple[str, ...] = (
    "sister",
    "brother",
    "sibling",
    "twin",
    "mother",
    "father",
    "mom",
    "dad",
    "parent",
    "daughter",
    "son",
    "cousin",
    "aunt",
    "uncle",
    "niece",
    "nephew",
    "grandmother",
    "grandfather",
    "grandparent",
    "guardian",
    "stepbrother",
    "stepsister",
    "stepmother",
    "stepfather",
    "kin",
)

NON_FLIRT_ROLE_TOKENS: tuple[str, ...] = (
    "teacher",
    "professor",
    "faculty",
    "principal",
    "vice-principal",
    "dean",
    "headmaster",
    "counselor",
    "custodian",
    "janitor",
    "merchant",
    "shopkeeper",
    "vendor",
    "clerk",
    "cashier",
    "parent",
    "mother",
    "father",
)

SUPPRESSING_COMPOSURE_STATES: frozenset[str] = frozenset({"cold_shoulder", "walked_away"})

COMPANION_SAFE_HAVEN_KEYWORDS: tuple[str, ...] = (
    "camp",
    "campsite",
    "bivouac",
    "encampment",
    "inn",
    "tavern",
    "pub",
    "alehouse",
    "lodge",
    "safe haven",
    "safehouse",
    "sanctuary",
    "haven",
    "home",
    "house",
    "residence",
    "apartment",
    "penthouse",
    "villa",
    "cottage",
    "manor",
    "dorm",
    "dormitory",
    "quarters",
    "bedroom",
    "bedchamber",
    "private room",
    "personal room",
    "guest room",
    "inn room",
    "hotel room",
    "love hotel",
    "suite",
    "private bath",
    "bathhouse",
    "onsen",
    "guild hall",
    "cabin",
    "shelter",
)

COMPANION_HAZARD_KEYWORDS: tuple[str, ...] = (
    "dungeon",
    "catacomb",
    "crypt",
    "labyrinth",
    "cavern",
    "cave",
    "lair",
    "den",
    "nest",
    "ruin",
    "ruins",
    "abandoned",
    "derelict",
    "breach",
    "rift",
    "anomaly",
    "containment",
    "quarantine",
    "battlefield",
    "warfield",
    "abyss",
    "chasm",
    "underdark",
    "underworld",
    "ossuary",
    "tomb",
    "black site",
    "swamp",
    "mire",
    "bog",
    "cursed",
    "shadowland",
    "sewer",
    "mine shaft",
)

COMPANION_HAZARD_CAMP_KEYWORDS: tuple[str, ...] = (
    "bandit camp",
    "goblin camp",
    "orc camp",
    "enemy camp",
    "hostile camp",
    "raider camp",
    "cult camp",
)

COMPANION_ROAD_KEYWORDS: tuple[str, ...] = (
    "road",
    "highway",
    "trail",
    "caravan route",
    "mountain pass",
    "wilds",
    "wilderness",
    "frontier",
    "marching",
    "on the march",
)

def compile_keyword_boundary_regex(tokens: tuple[str, ...]) -> re.Pattern[str]:
    """Compile a case-insensitive boundary regex matching tokens across spaces, hyphens, and underscores."""
    parts: list[str] = []
    for tok in tokens:
        words = [re.escape(part) for part in re.split(r"[\s_-]+", tok.strip()) if part]
        if words:
            parts.append(r"[\s_-]+".join(words))
    joined = "|".join(parts)
    return re.compile(rf"(?:^|[^a-z0-9])(?:{joined})(?:$|[^a-z0-9])", re.IGNORECASE)


KIN_TABOO_ROLE_RE: re.Pattern[str] = compile_keyword_boundary_regex(KIN_TABOO_ROLE_TOKENS)
NON_FLIRT_ROLE_RE: re.Pattern[str] = compile_keyword_boundary_regex(NON_FLIRT_ROLE_TOKENS)
COMPANION_SAFE_HAVEN_RE: re.Pattern[str] = compile_keyword_boundary_regex(COMPANION_SAFE_HAVEN_KEYWORDS)
COMPANION_HAZARD_RE: re.Pattern[str] = compile_keyword_boundary_regex(COMPANION_HAZARD_KEYWORDS)
COMPANION_HAZARD_CAMP_RE: re.Pattern[str] = compile_keyword_boundary_regex(COMPANION_HAZARD_CAMP_KEYWORDS)
COMPANION_ROAD_RE: re.Pattern[str] = compile_keyword_boundary_regex(COMPANION_ROAD_KEYWORDS)
COMPANION_URGENT_RE: re.Pattern[str] = compile_keyword_boundary_regex(("urgent",))

# ---------------------------------------------------------------------------
# Natural-Language Triggers: `ask_partner_desire` & `player_yielded`
# ---------------------------------------------------------------------------

ASK_PARTNER_DESIRE_PATTERNS: tuple[str, ...] = (
    r"\bwhat\s+do\s+you\s+(?:want|crave|desire|like)(?:\s+me\s+to\s+do(?:\s+to\s+you)?)?\b",
    r"\bwhat\s+would\s+you\s+(?:like|love|want)(?:\s+me\s+to\s+do)?\b",
    r"\bwhat\s+(?:are\s+you|r\s+u)\s+in\s+the\s+mood\s+for\b",
    r"\bwhat\s+(?:she|he|they)\s+(?:'s|is|are|'re)\s+in\s+the\s+mood\s+for\b",
    r"\bhow\s+do\s+you\s+want\s+(?:me|this|it)\b",
    r"\btell\s+me\s+what\s+you\s+(?:like|want|crave|need|desire)\b",
    r"\bwhat\s+turns\s+you\s+on\b",
    r"\bwhat\s+feels\s+(?:best|good)\s+(?:to|for)\s+you\b",
    r"\bwhere\s+do\s+you\s+want\s+(?:my\s+)?(?:hands?|lips?|mouth|touch)\b",
    r"\bask\s+(?:[a-z]+\s+)?what\s+(?:she|he|they|[a-z]+)\s+(?:want(?:s)?|crave(?:s)?|desire(?:s)?|like(?:s)?)(?:\s+(?:me\s+to\s+do(?:\s+to\s+(?:her|him|them))?|next))?\b",
)

ASK_PARTNER_DESIRE_RE: re.Pattern[str] = re.compile(
    "|".join(f"(?:{pat})" for pat in ASK_PARTNER_DESIRE_PATTERNS),
    re.IGNORECASE,
)

PLAYER_YIELDED_PATTERNS: tuple[str, ...] = (
    r"\blet\s+[a-z]+\s+take\s+(?:the\s+lead|control|charge|over)\b",
    r"\b(?:take\s+the\s+lead|take\s+control|take\s+charge|lead\s+the\s+way)\b",
    r"\b(?:your\s+turn|your\s+move)\b",
    r"\b(?:wait|waiting)\s+to\s+see\s+what\s+(?:she|he|they|[a-z]+)\s+(?:does|do|wants?)\b",
    r"\bsurprise\s+me\b",
    r"\bshow\s+me\s+what\s+you\s+(?:want|crave|got|can\s+do)\b",
    r"^\s*show\s+me\s*[!.]?\s*$",
    r"\bdo\s+(?:whatever|what)\s+you\s+want(?:\s+with\s+me)?\b",
    r"\b(?:i(?:'m|\s+am)\s+all\s+yours|i\s+yield|have\s+your\s+way|follow\s+your\s+lead)\b",
)

PLAYER_YIELDED_RE: re.Pattern[str] = re.compile(
    "|".join(f"(?:{pat})" for pat in PLAYER_YIELDED_PATTERNS),
    re.IGNORECASE,
)

BENIGN_ASK_OR_YIELD_RE: re.Pattern[str] = re.compile(
    r"\b(?:"
    r"to\s+(?:buy|sell|trade|eat|drink|wear|cook|craft)"
    r"|for\s+(?:the\s+(?:[a-z]+\s+)?(?:sword|weapon|armor|item|quest|caravan|meal|bill|price|loot)|breakfast|lunch|dinner)"
    r"|(?:down|through|across|along|toward|towards|into|out\s+of|onto)\s+the\s+(?:[a-z]+\s+)?(?:corridor|hall|road|trail|stairs|alley|dungeon|cave|crypt|cavern|mine|ruins|forest|tunnel|passage|street|path|market|square)"
    r"|of\s+the\s+(?:[a-z]+\s+)?(?:wagon|ship|airship|carriage|helm|boat|cart|squad|patrol|expedition)"
    r"|in\s+(?:combat|battle|the\s+card\s+game|the\s+match|the\s+fight)"
    r"|the\s+(?:map|wares|quest\s+board|loot|menu)"
    r")\b",
    re.IGNORECASE,
)

ASK_PARTNER_DESIRE_SUB_INTENTS: frozenset[str] = frozenset(
    {"ask_partner_desire", "ask_desire", "partner_desire"}
)

PLAYER_YIELDED_SUB_INTENTS: frozenset[str] = frozenset(
    {"player_yielded", "yield_lead", "let_partner_lead", "partner_lead"}
)

DISCREET_EXCEPTION_OPENNESS: frozenset[str] = frozenset({"shameless"})
PUBLIC_S2_OPENNESS: frozenset[str] = frozenset({"bold", "shameless"})
S5_SHAMELESS_BYPASS_OPENNESS: str = "shameless"

URGENT_QUEST_RE: re.Pattern[str] = re.compile(r"\burgent\b|\bemergency\b|\bimminent\b", re.IGNORECASE)
MOOD_SUPPRESSING_S0: frozenset[str] = frozenset({"upset", "drained"})

DEMEANOR_Z3_VOICES: dict[str, str] = {
    "witty": "lighthearted banter, quick smiles, and playful warmth",
    "tender": "soft whispers, lingering affection, and gentle emotional closeness",
    "composed": "calm, poised restraint and deliberate, low-voiced delivery",
    "ardent": "breathless fervor, warm gasps, and unguarded vocal passion",
    "candid": "plainspoken, honest directness that names what they feel clearly",
    "bashful": "endearing shyness, warm blushes, and earnest pauses",
    "sultry": "slow, husky allure with heavy-lidded, magnetic poise",
}

DYNAMIC_Z3_STANCES: dict[str, str] = {
    "commanding": "taking confident physical initiative and setting the pace",
    "provocateur": "stirring charged tension with daring, playful challenges",
    "surrendering": "inviting you to take charge through soft, yielding cues",
    "voracious": "pressing close with hungry urgency and eager closeness",
    "unhurried": "savoring slow, unforced warmth and lingering contact",
    "devoted": "centering your pleasure with attentive, tender devotion",
    "reciprocal": "matching your rhythm with fluid, mutual give-and-take",
}


def parse_json_mapping(raw: Any) -> dict[str, Any]:
    """Coerce a Mapping or JSON object string into a shallow dict, returning {} on invalid input."""
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, Mapping):
                return dict(parsed)
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}
    return {}


def safe_int(val: Any, default: int = 0) -> int:
    """Safely convert numeric values to int while guarding against bools and non-numeric strings."""
    try:
        if val is None or isinstance(val, bool):
            return default
        return int(val)
    except (TypeError, ValueError):
        return default


def is_combat_or_live_enemies(session: Mapping[str, Any]) -> bool:
    """Return True when session is in active combat or has live nearby enemies (HP > 0)."""
    if bool(session.get("in_combat")):
        return True
    for enemy in (session.get("nearby_enemies") or []):
        if not isinstance(enemy, Mapping):
            if str(enemy or "").strip():
                return True
            continue
        if safe_int(enemy.get("hp", 1), default=1) > 0:
            return True
    return False
