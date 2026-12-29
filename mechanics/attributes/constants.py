from __future__ import annotations

"""Pure Layer-2 constants for Core Attributes, vitals, checks, and builds.

Belongs here: immutable Core Attribute groupings, level/apex limits, role vital
scalars, opposed social matchup tables, suggested class spreads, and build
titles.
Does not belong here: SQLite access (`db/`), turn orchestration (`services/`),
API delivery (`api/`), or `content.character_data` imports.
"""

CORE_ATTRIBUTES: tuple[str, ...] = ("STR", "PER", "END", "CHA", "INT", "AGI", "LUK")

ATTRIBUTE_GROUPS: dict[str, tuple[str, ...]] = {
    "body": ("STR", "AGI", "END"),
    "mind": ("INT", "PER", "CHA"),
    "fate": ("LUK",),
}

STAT_COLUMN_MAP: dict[str, str] = {
    "STR": "str_",
    "PER": "per_",
    "END": "end_",
    "CHA": "cha",
    "INT": "int_",
    "AGI": "agi",
    "LUK": "luk",
}

BASE_STAT_VALUE: int = 1
POINT_BUY_POOL: int = 5
MAX_STAT_VALUE: int = 10
APEX_STAT_VALUE: int = 11
APEX_POINT_COST: int = 2
APEX_MIN_LEVEL: int = 15
MAX_LEVEL: int = 50

XP_REWARDS: dict[str, int] = {
    "crit_success": 35,
    "success": 25,
    "fail": 15,
    "crit_fail": 20,
}

ROLE_VITAL_SCALARS: dict[str, tuple[float, float]] = {
    "player": (1.00, 1.00),
    "companion": (0.85, 0.85),
    "civilian": (0.50, 0.00),
    "minion": (0.55, 0.45),
    "standard": (0.95, 0.75),
    "special_agent": (1.10, 1.00),
    "elite": (1.45, 1.15),
    "miniboss": (1.85, 1.35),
    "boss": (2.40, 1.60),
}

OPPOSED_SOCIAL_MATCHUPS: dict[str, tuple[str, ...]] = {
    "bluff": ("PER", "INT"),
    "lie": ("PER", "INT"),
    "dodge": ("PER", "INT"),
    "deceive": ("PER", "INT"),
    "persuade": ("INT",),
    "debate": ("INT",),
    "intellectual": ("INT",),
    "deep": ("INT",),
    "charm": ("END", "CHA"),
    "flirt": ("END", "CHA"),
    "flirty": ("END", "CHA"),
    "lewd": ("END", "CHA"),
    "intimidate": ("END", "STR"),
    "bold": ("END", "STR"),
    "challenge": ("END", "STR"),
    "call_bluff": ("CHA",),
    "read_intent": ("CHA",),
    "insight": ("CHA",),
    "interrogation": ("END", "INT"),
    "clear_the_air": ("CHA", "END"),
    "friendly": ("CHA", "PER"),
    "funny": ("CHA", "PER"),
    "humor": ("CHA", "PER"),
    "situational": ("CHA", "PER"),
    "utility": ("CHA", "PER"),
    "quest": ("CHA", "PER"),
    # Direct wildcard stat fallbacks
    "STR": ("END", "STR"),
    "PER": ("CHA",),
    "END": ("END", "CHA"),
    "CHA": ("END", "CHA"),
    "INT": ("INT",),
    "AGI": ("PER", "AGI"),
    "LUK": ("LUK", "PER"),
}

OPPOSED_CATEGORY_OFFSETS: dict[str, int] = {
    "friendly": 0,
    "funny": 0,
    "humor": 0,
    "situational": 0,
    "utility": 0,
    "quest": 0,
    "deep": 1,
    "bold": 1,
    "call_bluff": 1,
    "intimidate": 1,
    "persuade": 1,
    "bluff": 1,
    "flirty": 2,
    "flirt": 2,
    "lewd": 3,
    "interrogation": 3,
    "clear_the_air": 3,
}


def _spread(
    *,
    STR: int = 1,
    PER: int = 1,
    END: int = 1,
    CHA: int = 1,
    INT: int = 1,
    AGI: int = 1,
    LUK: int = 1,
) -> dict[str, int]:
    return {
        "STR": STR,
        "PER": PER,
        "END": END,
        "CHA": CHA,
        "INT": INT,
        "AGI": AGI,
        "LUK": LUK,
    }


CLASS_SUGGESTED_SPREADS: dict[str, dict[str, int]] = {
    # Generic archetypes
    "balanced": _spread(STR=2, PER=2, END=2, CHA=2, INT=2, AGI=1, LUK=1),
    "vanguard": _spread(STR=3, END=3, AGI=2, PER=1, INT=1, CHA=1, LUK=1),
    "scholar": _spread(INT=3, PER=3, CHA=2, END=1, STR=1, AGI=1, LUK=1),
    "trickster": _spread(AGI=3, LUK=3, PER=2, STR=1, END=1, CHA=1, INT=1),
    "diplomat": _spread(CHA=3, INT=2, PER=2, END=2, STR=1, AGI=1, LUK=1),
    # Fantasy & Dark Fantasy & Isekai
    "Paladin": _spread(STR=3, END=3, CHA=2, INT=1, PER=1, AGI=1, LUK=1),
    "Archmage": _spread(INT=4, PER=2, END=2, CHA=1, STR=1, AGI=1, LUK=1),
    "Ranger": _spread(PER=3, AGI=3, END=2, STR=1, CHA=1, INT=1, LUK=1),
    "Bard": _spread(CHA=4, AGI=2, LUK=2, PER=1, END=1, STR=1, INT=1),
    "Rogue": _spread(AGI=3, PER=2, LUK=3, STR=1, END=1, CHA=1, INT=1),
    "Druid": _spread(INT=3, END=3, PER=2, CHA=1, STR=1, AGI=1, LUK=1),
    "Blood Hunter": _spread(STR=3, AGI=2, END=2, PER=2, INT=1, CHA=1, LUK=1),
    "Inquisitor": _spread(PER=3, INT=2, STR=2, CHA=2, END=1, AGI=1, LUK=1),
    "Grave Digger": _spread(STR=3, END=3, PER=2, LUK=1, CHA=1, INT=1, AGI=1),
    "Cursed Knight": _spread(STR=3, END=3, INT=2, PER=1, CHA=1, AGI=1, LUK=1),
    "Plague Doctor": _spread(INT=3, PER=3, END=2, CHA=1, STR=1, AGI=1, LUK=1),
    "Hex Weaver": _spread(INT=3, CHA=2, PER=2, LUK=2, STR=1, END=1, AGI=1),
    "Reincarnated Hero": _spread(STR=3, END=2, CHA=2, AGI=2, PER=1, INT=1, LUK=1),
    "Cheat Spellcaster": _spread(INT=4, LUK=3, PER=1, END=1, STR=1, CHA=1, AGI=1),
    "Summoned Student": _spread(LUK=3, CHA=2, INT=2, AGI=2, STR=1, PER=1, END=1),
    "Beast Tamer": _spread(CHA=3, END=2, PER=2, AGI=2, STR=1, INT=1, LUK=1),
    "Production Crafter": _spread(INT=3, END=2, PER=2, STR=2, CHA=1, AGI=1, LUK=1),
    "Shadow Assassin": _spread(AGI=4, PER=2, LUK=2, STR=1, END=1, CHA=1, INT=1),
    # Sci-Fi, Cyberpunk, Steampunk, Post-Apoc
    "Marine": _spread(STR=3, END=3, PER=2, AGI=1, CHA=1, INT=1, LUK=1),
    "Hacker": _spread(INT=4, PER=3, AGI=1, STR=1, END=1, CHA=1, LUK=1),
    "Engineer": _spread(INT=3, PER=2, END=2, STR=2, CHA=1, AGI=1, LUK=1),
    "Smuggler": _spread(CHA=3, LUK=3, AGI=2, PER=1, STR=1, END=1, INT=1),
    "Bounty Hunter": _spread(PER=3, AGI=2, STR=2, END=2, CHA=1, INT=1, LUK=1),
    "Psionic Operative": _spread(INT=3, PER=3, CHA=2, END=1, STR=1, AGI=1, LUK=1),
    "Street Samurai": _spread(STR=3, AGI=3, END=2, PER=1, CHA=1, INT=1, LUK=1),
    "Netrunner": _spread(INT=4, PER=2, AGI=2, STR=1, END=1, CHA=1, LUK=1),
    "Techie": _spread(INT=3, PER=3, END=2, STR=1, CHA=1, AGI=1, LUK=1),
    "Fixer": _spread(CHA=4, PER=2, INT=2, STR=1, END=1, AGI=1, LUK=1),
    "Ripperdoc": _spread(INT=3, PER=3, CHA=2, STR=1, END=1, AGI=1, LUK=1),
    "Nomad Outrider": _spread(AGI=3, END=2, PER=2, STR=2, CHA=1, INT=1, LUK=1),
    "Clockwork Artificer": _spread(INT=4, PER=2, END=2, STR=1, CHA=1, AGI=1, LUK=1),
    "Airship Privateer": _spread(AGI=3, CHA=2, PER=2, LUK=2, STR=1, END=1, INT=1),
    "Steam Engineer": _spread(INT=3, STR=2, END=2, PER=2, CHA=1, AGI=1, LUK=1),
    "Aether Specialist": _spread(INT=3, PER=3, LUK=2, STR=1, END=1, CHA=1, AGI=1),
    "Occult Investigator": _spread(PER=3, INT=3, CHA=2, STR=1, END=1, AGI=1, LUK=1),
    "Alchemical Gunslinger": _spread(PER=3, AGI=2, INT=2, LUK=2, STR=1, END=1, CHA=1),
    "Wasteland Scavenger": _spread(PER=3, END=2, LUK=3, STR=1, CHA=1, INT=1, AGI=1),
    "Road Warrior": _spread(STR=3, END=3, AGI=2, PER=1, CHA=1, INT=1, LUK=1),
    "Mutant Survivalist": _spread(END=4, STR=3, PER=1, CHA=1, INT=1, AGI=1, LUK=1),
    "Tech-Vault Medic": _spread(INT=3, PER=3, END=2, STR=1, CHA=1, AGI=1, LUK=1),
    "Junk Gunslinger": _spread(PER=3, AGI=3, LUK=2, STR=1, END=1, CHA=1, INT=1),
    "Cultist of the Atom": _spread(END=3, CHA=3, INT=2, STR=1, PER=1, AGI=1, LUK=1),
    # High School Drama & Slice of Life
    "Delinquent": _spread(STR=3, END=3, CHA=2, AGI=1, PER=1, INT=1, LUK=1),
    "Varsity Athlete": _spread(STR=3, AGI=3, END=2, PER=1, CHA=1, INT=1, LUK=1),
    "Honor Student": _spread(INT=4, PER=2, CHA=2, STR=1, END=1, AGI=1, LUK=1),
    "Aspiring Actor": _spread(CHA=4, AGI=2, PER=2, STR=1, END=1, INT=1, LUK=1),
    "School Journalist": _spread(PER=3, CHA=3, INT=2, STR=1, END=1, AGI=1, LUK=1),
    "Occult Enthusiast": _spread(INT=3, PER=3, LUK=2, STR=1, END=1, CHA=1, AGI=1),
    "Tech Prodigy": _spread(INT=4, PER=3, AGI=1, STR=1, END=1, CHA=1, LUK=1),
    "Artistic Soul": _spread(PER=3, CHA=3, LUK=2, STR=1, END=1, INT=1, AGI=1),
    "Campus Trendsetter": _spread(CHA=4, LUK=2, PER=2, STR=1, END=1, INT=1, AGI=1),
    "Band Musician": _spread(CHA=3, AGI=3, LUK=2, STR=1, END=1, PER=1, INT=1),
    "Home Ec Specialist": _spread(END=3, CHA=2, PER=2, INT=2, STR=1, AGI=1, LUK=1),
    "Quiet Bookworm": _spread(INT=4, PER=2, END=2, STR=1, CHA=1, AGI=1, LUK=1),
    "Class Organizer": _spread(CHA=3, INT=3, END=2, STR=1, PER=1, AGI=1, LUK=1),
    "Rooftop Daydreamer": _spread(LUK=3, PER=3, CHA=2, STR=1, END=1, INT=1, AGI=1),
    "Lifestyle Vlogger": _spread(CHA=4, PER=2, LUK=2, STR=1, END=1, INT=1, AGI=1),
    "Bike Courier": _spread(AGI=4, END=3, PER=1, STR=1, CHA=1, INT=1, LUK=1),
    "Freelance Hustler": _spread(CHA=3, LUK=3, INT=2, STR=1, END=1, PER=1, AGI=1),
    "Ex-Pro Boxer": _spread(STR=3, END=3, AGI=2, PER=1, CHA=1, INT=1, LUK=1),
    "Indie Musician": _spread(CHA=3, AGI=2, LUK=3, STR=1, END=1, PER=1, INT=1),
    "Private Eye": _spread(PER=4, INT=3, CHA=1, STR=1, END=1, AGI=1, LUK=1),
}

_RAW_APTITUDE_PAIRS: dict[tuple[str, str], str] = {
    ("STR", "END"): "Vanguard",
    ("STR", "AGI"): "Duelist",
    ("STR", "PER"): "Sentinel",
    ("STR", "CHA"): "Warlord",
    ("STR", "INT"): "Battlemage",
    ("STR", "LUK"): "Brawler",
    ("AGI", "END"): "Skirmisher",
    ("AGI", "PER"): "Scout",
    ("AGI", "CHA"): "Swashbuckler",
    ("AGI", "INT"): "Spellblade",
    ("AGI", "LUK"): "Trickster",
    ("END", "PER"): "Warden",
    ("END", "CHA"): "Anchor",
    ("END", "INT"): "Bastion Scholar",
    ("END", "LUK"): "Survivor",
    ("INT", "PER"): "Strategist",
    ("CHA", "INT"): "Diplomat",
    ("INT", "LUK"): "Prodigy",
    ("PER", "CHA"): "Envoy",
    ("PER", "LUK"): "Opportunist",
    ("CHA", "LUK"): "Charmer",
}

APTITUDE_BUILD_TITLES: dict[tuple[str, str], str] = {
    ("GENERALIST", "GENERALIST"): "Generalist",
}
for (_a, _b), _title in _RAW_APTITUDE_PAIRS.items():
    APTITUDE_BUILD_TITLES[(_a, _b)] = _title
    APTITUDE_BUILD_TITLES[(_b, _a)] = _title

APEX_TITLES: dict[str, str] = {
    "STR": "Titan",
    "AGI": "Phantom",
    "END": "Unbreakable",
    "INT": "Archmind",
    "PER": "Deadeye",
    "CHA": "Sovereign",
    "LUK": "Fate-Touched",
}
