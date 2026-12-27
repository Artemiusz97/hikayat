from __future__ import annotations
"""
mechanics/social/factions/hierarchy/catalog.py — Universal Social Standing & Deference Catalogs
======================================================================================
Static dataclasses, 21 faction-template mappings, whole-word role taxonomies with
false-positive guards, 5-language honorifics (en/pl/ms/zh/de), formal T-V spoken
pronoun rules, formal deck templates, and etiquette intent lexicons.
"""
from dataclasses import dataclass, field
import re
from typing import Any, Dict, FrozenSet, List, Pattern, Tuple

SUPPORTED_HIERARCHY_LANGUAGES: Tuple[str, ...] = ("en", "pl", "ms", "zh", "de")

HIERARCHY_DOMAINS: Tuple[str, ...] = (
    "royal_court",
    "faction_formal",
    "faction_underworld",
    "sacred_esoteric",
    "academic_civic",
    "age_seniority",
    "campus_senior",
    "peer",
)

PROTOCOL_MODES: Tuple[str, ...] = (
    "hostile_none",
    "incognito_suppressed",
    "family_exempt",
    "rival_parley",
    "diplomatic_equal",
    "relaxed_private",
    "royal_court",
    "faction_subordinate",
    "courteous_outsider",
    "academic_civic",
    "age_seniority",
    "campus_senior",
    "reverse_superior",
    "peer_casual",
)


@dataclass(frozen=True)
class SocialStanding:
    """Resolved social rank, domain, cultural register, and situational flags."""

    name: str
    authority_tier: int
    domain: str
    title: str = ""
    culture_flavor: str = "western"
    gender: str = "neutral"
    faction_id: str = ""
    faction_name: str = ""
    faction_rank: int = 0
    age_group: str = "young_adult"
    preferred_address: str = ""
    is_sovereign: bool = False
    is_royal_heir: bool = False
    is_feral_sovereign: bool = False
    is_incognito: bool = False
    is_humble_or_eccentric: bool = False
    is_student_leader: bool = False
    is_noble_player: bool = False


@dataclass(frozen=True)
class DeferenceProtocol:
    """Pairwise situational protocol governing speech, banter, and etiquette checks."""

    mode: str
    speaker_name: str
    target_name: str
    speaker_standing: SocialStanding
    target_standing: SocialStanding
    address_forms: List[str] = field(default_factory=list)
    forbidden_forms: List[str] = field(default_factory=list)
    formal_pronoun_rule: str = ""
    suppress_casual_banter: bool = False
    etiquette_strictness: int = 0
    rebel_friction: bool = False
    in_territory_bonus: bool = False
    is_reverse: bool = False
    style_note: str = ""
    language: str = "en"
    formality_level: int = 0


# Canonical 33-trait TRAIT_REGISTRY formality sets
FORMAL_SPEAKER_TRAITS: FrozenSet[str] = frozenset({
    "diplomatic", "diligent", "honorable", "reserved", "anxious",
    "hesitant", "perfectionist", "guarded", "scholarly",
})
INFORMAL_SPEAKER_TRAITS: FrozenSet[str] = frozenset({
    "delinquent", "blunt", "mischievous", "playful", "flirtatious",
    "easygoing", "eccentric", "cynical",
})
STRICT_TARGET_TRAITS: FrozenSet[str] = frozenset({
    "proud", "commanding", "perfectionist", "honorable", "stoic", "guarded",
})
RELAXED_TARGET_TRAITS: FrozenSet[str] = frozenset({
    "easygoing", "warm", "playful", "gentle", "eccentric", "outgoing", "appreciative",
})


# ---------------------------------------------------------------------------
# All 21 FACTION_HIERARCHIES template mappings -> (domain, culture, rank->tier)
# ---------------------------------------------------------------------------
FACTION_TEMPLATE_HIERARCHY_MAP: Dict[str, Tuple[str, str, Dict[int, int]]] = {
    "council": ("academic_civic", "academic", {1: 1, 2: 2, 3: 2, 4: 3}),
    "discipline": ("academic_civic", "academic", {1: 1, 2: 2, 3: 2, 4: 3}),
    "club": ("academic_civic", "academic", {1: 1, 2: 1, 3: 2, 4: 3}),
    "delinquents": ("faction_underworld", "underworld", {1: 1, 2: 2, 3: 2, 4: 3}),
    "guild": ("faction_formal", "western", {1: 1, 2: 2, 3: 3, 4: 4}),
    "order": ("faction_formal", "western", {1: 1, 2: 2, 3: 3, 4: 4}),
    "bureau": ("faction_formal", "corporate_modern", {1: 1, 2: 2, 3: 3, 4: 4}),
    "corpo": ("faction_formal", "corporate_modern", {1: 1, 2: 2, 3: 3, 4: 4}),
    "small_agency": ("faction_formal", "corporate_modern", {1: 1, 2: 2, 3: 3, 4: 4}),
    "syndicate": ("faction_underworld", "underworld", {1: 1, 2: 2, 3: 3, 4: 4}),
    "settlement": ("faction_formal", "western", {1: 1, 2: 2, 3: 3, 4: 4}),
    "alchemy": ("faction_formal", "western", {1: 1, 2: 2, 3: 3, 4: 4}),
    "academy": ("academic_civic", "academic", {1: 1, 2: 2, 3: 3, 4: 4}),
    "union": ("faction_formal", "corporate_modern", {1: 1, 2: 2, 3: 3, 4: 4}),
    "fleet": ("faction_formal", "western", {1: 1, 2: 2, 3: 3, 4: 4}),
    "merchant": ("faction_formal", "western", {1: 1, 2: 2, 3: 3, 4: 4}),
    "inquisition": ("sacred_esoteric", "sacred", {1: 1, 2: 2, 3: 3, 4: 4}),
    "cult": ("sacred_esoteric", "sacred", {1: 1, 2: 2, 3: 3, 4: 4}),
    "scavenger": ("faction_underworld", "underworld", {1: 1, 2: 2, 3: 3, 4: 4}),
    "spirit_court": ("royal_court", "kitsune_shinto", {1: 1, 2: 2, 3: 3, 4: 4}),
    "default": ("faction_formal", "western", {1: 1, 2: 2, 3: 3, 4: 4}),
}

# ---------------------------------------------------------------------------
# Whole-word Role & Title Taxonomy + False-Positive / Demotion Guards
# ---------------------------------------------------------------------------
FALSE_POSITIVE_ROLE_RE: Pattern[str] = re.compile(
    r"\b(?:"
    r"kingfisher|boss\s+monster|raid\s+boss|world\s+boss|mini-?boss|final\s+boss|"
    r"prom\s+queen|drama\s+queen|drag\s+queen|queen\s+bee|burger\s+king|chess\s+king|"
    r"lord\s+of\s+(?:the\s+)?flies|duke\s+it\s+out|master\s+key|mastermind|"
    r"chief\s+complaint|captain\s+obvious|major\s+(?:issue|problem|subject)|"
    r"general\s+(?:store|goods|public|knowledge)|sirloin|landlord|landlady"
    r")\b",
    re.IGNORECASE,
)

# Demotion patterns -> resolved directly at Tier 2 so fallen/guard roles don't over-trigger T4/T5
DEMOTED_TIER2_PATTERNS: Tuple[Tuple[Pattern[str], str, str], ...] = (
    (
        re.compile(
            r"\b(?:cursed|fallen|disgraced|rogue|hedge|wandering|errant)\s+knights?\b",
            re.IGNORECASE,
        ),
        "faction_formal",
        "Knight",
    ),
    (
        re.compile(
            r"\b(?:exiled|disgraced|fallen|deposed|former|runaway)\s+(?:crown\s+)?(?:prince|princess|king|queen|duke|duchess|lord|lady)\b",
            re.IGNORECASE,
        ),
        "royal_court",
        "Exiled Noble",
    ),
    (
        re.compile(
            r"\b(?:royal|palace|king'?s|queen'?s|imperial|sultan'?s|court|throne)\s+guards?\b",
            re.IGNORECASE,
        ),
        "faction_formal",
        "Royal Guard",
    ),
)

# Ordered from highest tier -> lowest tier; longer compounds before shorter words
ROLE_TAXONOMY_RULES: Tuple[Tuple[int, str, Pattern[str]], ...] = (
    # Tier 5: Sovereigns
    (
        5,
        "royal_court",
        re.compile(
            r"\b(?:myobu\s+sovereign|kitsune\s+sovereign|nine-?tailed\s+sovereign|"
            r"spirit\s+sovereign|yang\s+di-?pertuan|high\s+king|high\s+queen|"
            r"arch-?sovereign|emperor|empress|sovereign|monarch|maharaja|sultana|"
            r"sultan|shogun|tsarina|tsar|pharaoh|raja|king|queen)\b",
            re.IGNORECASE,
        ),
    ),
    # Tier 4: Royals, High Nobles, Supreme Faction Heads, High Sacred Leaders
    (
        4,
        "royal_court",
        re.compile(
            r"\b(?:crown\s+prince|crown\s+princess|royal\s+heir|grand\s+duke|grand\s+duchess|"
            r"archduke|archduchess|prince|princess|duke|duchess|marquess|marchioness|"
            r"tengku|putera|puteri|regent|viceroy)\b",
            re.IGNORECASE,
        ),
    ),
    (
        4,
        "faction_formal",
        re.compile(
            r"\b(?:supreme\s+commander|lord\s+commander|guild\s*master|grand\s*master|"
            r"arch-?mage|chief\s+executive|bureau\s+director|managing\s+director|"
            r"director|marshal|admiral|chancellor|chairwoman|chairman|chairperson|"
            r"ceo|minister|governor)\b",
            re.IGNORECASE,
        ),
    ),
    (
        4,
        "academic_civic",
        re.compile(r"\b(?:headmaster|headmistress|principal|dean|grand\s+rector)\b", re.IGNORECASE),
    ),
    (
        4,
        "faction_underworld",
        re.compile(
            r"\b(?:crime\s+lord|syndicate\s+boss|triad\s+boss|cartel\s+boss|"
            r"gang\s+lord|kingpin|godfather|godmother|oyabun|underboss|mob\s+boss)\b",
            re.IGNORECASE,
        ),
    ),
    (
        4,
        "sacred_esoteric",
        re.compile(
            r"\b(?:high\s+priestess|high\s+priest|grand\s+oracle|arch-?shaman|"
            r"grand\s+hierophant|high\s+inquisitor|grand\s+inquisitor|archbishop|"
            r"pontiff|patriarch|matriarch|abbess|abbot|spirit\s+lord|spirit\s+lady)\b",
            re.IGNORECASE,
        ),
    ),
    # Tier 3: Student Leaders, Commanders, Professors, Mid-Nobles, Priests, Syndicate Capos
    (
        3,
        "academic_civic",
        re.compile(
            r"\b(?:student\s+council\s+president|council\s+president|"
            r"vice\s+principal|professor|sensei|teacher|lecturer|instructor|"
            r"counselor|coach)\b",
            re.IGNORECASE,
        ),
    ),
    (
        3,
        "faction_underworld",
        re.compile(
            r"\b(?:gang\s+boss|delinquent\s+(?:boss|leader)|banchou|bancho|"
            r"enforcer\s+chief|capo|boss)\b",
            re.IGNORECASE,
        ),
    ),
    (
        3,
        "royal_court",
        re.compile(
            r"\b(?:viscountess|viscount|countess|baroness|baron|count|earl|lord|lady)\b",
            re.IGNORECASE,
        ),
    ),
    (
        3,
        "faction_formal",
        re.compile(
            r"\b(?:commander|captain|colonel|general|warden|magistrate|"
            r"superintendent|inspector|division\s+chief|section\s+chief|chief)\b",
            re.IGNORECASE,
        ),
    ),
    (
        3,
        "sacred_esoteric",
        re.compile(r"\b(?:priestess|priest|bishop|hierophant|oracle|shaman|elder)\b", re.IGNORECASE),
    ),
    # Tier 2: Junior Officers, Prefects, Detectives, Handlers, Senior Club Officers
    (
        2,
        "academic_civic",
        re.compile(r"\b(?:prefect|hall\s+monitor|club\s+president|senpai|student\s+council\s+vice\s+president)\b", re.IGNORECASE),
    ),
    (
        2,
        "faction_formal",
        re.compile(
            r"\b(?:lieutenant|sergeant|knight|paladin|officer|detective|"
            r"handler|senior\s+agent|senior\s+operative|foreman|quartermaster|"
            r"chamberlain|steward|scribe)\b",
            re.IGNORECASE,
        ),
    ),
)

NOBLE_PLAYER_CLASS_PATTERNS: Pattern[str] = re.compile(
    r"\b(?:noble|aristocrat|royal|crown\s+prince|crown\s+princess|prince|princess|"
    r"heir|sovereign|monarch|duke|duchess|baron|baroness|count|countess|"
    r"lord|lady|sultan|raja|tengku|highborn|scion|paladin-?lord)\b",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Trait / Demeanor Keywords
# ---------------------------------------------------------------------------
REBELLIOUS_TRAIT_KEYWORDS: FrozenSet[str] = frozenset({
    "rebel",
    "rebellious",
    "insolent",
    "defiant",
    "cynical",
    "brash",
    "irreverent",
    "cocky",
    "anti-authoritarian",
    "punk",
    "outlaw",
    "rogue",
    "snarky",
    "impudent",
    "hot-headed",
    "delinquent",
})

HUMBLE_OR_ECCENTRIC_KEYWORDS: Tuple[str, ...] = (
    "humble",
    "informal",
    "hates formality",
    "hate formality",
    "drop the titles",
    "no titles",
    "eccentric",
    "easygoing",
    "laid-back",
    "laid back",
    "casual demeanor",
    "modest",
    "unpretentious",
    "egalitarian",
    "down-to-earth",
    "down to earth",
    "dislikes ceremony",
    "prefers first-name",
)

IMMEDIATE_FAMILY_ROLES: FrozenSet[str] = frozenset({
    "spouse",
    "husband",
    "wife",
    "partner",
    "parent",
    "mother",
    "father",
    "mom",
    "dad",
    "stepmother",
    "stepfather",
    "guardian",
    "child",
    "son",
    "daughter",
    "sibling",
    "brother",
    "sister",
    "twin",
})

INNER_ENCLAVE_KEYWORDS: Tuple[str, ...] = (
    "istana",
    "palace",
    "throne room",
    "throne",
    "inner court",
    "sanctum",
    "shrine",
    "inari",
    "myobu",
    "enclave",
    "ghoul ward",
    "lair",
    "den",
    "royal pavilion",
    "council chamber",
    "bunian",
)

# ---------------------------------------------------------------------------
# 5-Language Spoken Formal T-V Pronoun Directives & Address Catalog
# ---------------------------------------------------------------------------
FORMAL_SPOKEN_PRONOUN_RULES: Dict[str, Dict[str, str]] = {
    "en": {
        "royal_court": "Use dignified formal Court English in spoken dialogue; no modern slang or contractions around the crown.",
        "faction_formal": "Use crisp, respectful professional phrasing in spoken dialogue.",
        "faction_underworld": "Use respectful street/syndicate register in spoken dialogue without foolish bravado.",
        "sacred_esoteric": "Use reverent, ceremonial English in spoken dialogue.",
        "academic_civic": "Use polite, respectful student-to-faculty register in spoken dialogue.",
        "age_seniority": "Use polite, age-respectful honorifics and measured phrasing in spoken dialogue.",
        "campus_senior": "Use warm, lightly respectful upperclassman address in spoken dialogue.",
    },
    "ms": {
        "royal_court": (
            "In spoken Malay quotes ONLY, use royal court register ('Istana'): "
            "address the sovereign/royal as 'Tuanku' or 'Yang Mulia', and refer to yourself as 'patik' "
            "(NEVER 'aku', 'kau', 'awak', 'lu', or 'gua')."
        ),
        "faction_formal": (
            "In spoken Malay quotes ONLY, use formal 'Tuan'/'Puan' (or 'Yang Berhormat') and 'saya' "
            "(NEVER 'aku', 'kau', 'lu', or 'gua')."
        ),
        "faction_underworld": (
            "In spoken Malay quotes ONLY, address the boss respectfully as 'Bos'/'Ketua' and use 'saya' "
            "(NEVER disrespect with 'kau' or 'lu')."
        ),
        "sacred_esoteric": (
            "In spoken Malay quotes ONLY, use reverent 'Yang Mulia'/'Tuan' and 'hamba' or 'saya' "
            "(NEVER casual 'aku'/'kau')."
        ),
        "academic_civic": (
            "In spoken Malay quotes ONLY, use 'Cikgu'/'Pengetua'/'Tuan'/'Puan' and 'saya' "
            "(NEVER 'kau'/'aku' toward teachers or principals)."
        ),
        "age_seniority": (
            "In spoken Malay quotes ONLY, use respectful age honorifics ('Abang'/'Kakak'/'Encik'/'Puan'/'Pakcik'/'Makcik') "
            "and 'saya' (NEVER casual 'kau'/'aku'/'lu')."
        ),
        "campus_senior": (
            "In spoken Malay quotes ONLY, address the upperclassman warmly as 'Abang'/'Kakak' (polite peer tone)."
        ),
    },
    "pl": {
        "royal_court": (
            "In spoken Polish quotes ONLY, use high court address ('Wasza Królewska Mość', 'Wasza Wysokość') "
            "or 'Pan'/'Pani' with 3rd-person singular verbs (NEVER informal 'ty', 'ci', 'ciebie', or 'twój')."
        ),
        "faction_formal": (
            "In spoken Polish quotes ONLY, use formal 'Pan'/'Pani' (or 'Osobo' + title for non-binary) "
            "with 3rd-person singular verbs (NEVER informal 'ty', 'ci', or 'ciebie')."
        ),
        "faction_underworld": (
            "In spoken Polish quotes ONLY, address the superior respectfully ('Szefie'/'Szefowo'/'Szefostwo'); "
            "NEVER casual buddy slang like 'ziomek' or condescending 'ty'."
        ),
        "sacred_esoteric": (
            "In spoken Polish quotes ONLY, use reverent 'Wasza Ekscelencjo'/'Panie'/'Pani' "
            "(NEVER informal 'ty'/'ci')."
        ),
        "academic_civic": (
            "In spoken Polish quotes ONLY, use formal 'Panie Profesorze'/'Pani Profesor'/'Pan'/'Pani' "
            "with 3rd-person singular verbs (NEVER informal 'ty'/'ci')."
        ),
        "age_seniority": (
            "In spoken Polish quotes ONLY, use polite 'Pan'/'Pani' with 3rd-person singular verbs "
            "(NEVER informal 'ty'/'ci'/'ciebie')."
        ),
        "campus_senior": (
            "In spoken Polish quotes ONLY, use a polite, slightly deferential peer tone toward the upperclassman."
        ),
    },
    "zh": {
        "royal_court": (
            "In spoken Chinese quotes ONLY, ALWAYS use '陛下', '殿下', or polite '您' "
            "(NEVER casual '你', '哥们', or '老兄')."
        ),
        "faction_formal": (
            "In spoken Chinese quotes ONLY, ALWAYS use formal '您' and rank titles like '局长'/'大人'/'阁下' "
            "(NEVER casual '你' or '哥们')."
        ),
        "faction_underworld": (
            "In spoken Chinese quotes ONLY, address superiors respectfully as '老大'/'老板'/'您' "
            "(NEVER disrespectful '小子' or '喂')."
        ),
        "sacred_esoteric": (
            "In spoken Chinese quotes ONLY, use reverent '您'/'大人'/'尊者' (NEVER casual '你')."
        ),
        "academic_civic": (
            "In spoken Chinese quotes ONLY, use '您'/'老师'/'校长' (NEVER disrespectful '你'/'喂')."
        ),
        "age_seniority": (
            "In spoken Chinese quotes ONLY, use polite '您' with age-appropriate address ('前辈'/'先生'/'女士'/'叔叔'/'阿姨')."
        ),
        "campus_senior": (
            "In spoken Chinese quotes ONLY, address the upperclassman warmly as '学长'/'学姐'/'前辈'."
        ),
    },
    "de": {
        "royal_court": (
            "In spoken German quotes ONLY, ALWAYS use 'Eure Majestät' / 'Eure Hoheit' / 'Ihr' / 'Sie' "
            "(NEVER informal 'du', 'dich', 'dir', or 'dein')."
        ),
        "faction_formal": (
            "In spoken German quotes ONLY, ALWAYS use formal 'Sie' / 'Ihnen' / 'Ihr' "
            "(NEVER informal 'du', 'dich', 'dir', or 'dein')."
        ),
        "faction_underworld": (
            "In spoken German quotes ONLY, address the boss as 'Chef'/'Chefin' and use 'Sie' "
            "(NEVER casual 'Alter', 'Digga', or 'Kumpel')."
        ),
        "sacred_esoteric": (
            "In spoken German quotes ONLY, use formal 'Eure Eminenz' / 'Sie' / 'Ihr' "
            "(NEVER informal 'du', 'dich', 'dir')."
        ),
        "academic_civic": (
            "In spoken German quotes ONLY, use formal 'Sie' / 'Ihnen' with Herr/Frau/Title "
            "(NEVER informal 'du', 'dich', 'dir')."
        ),
        "age_seniority": (
            "In spoken German quotes ONLY, use polite 'Sie' / 'Ihnen' with Herr/Frau + surname "
            "(NEVER informal 'du', 'dich', 'dir')."
        ),
        "campus_senior": (
            "In spoken German quotes ONLY, use a polite, lightly respectful peer tone toward the upperclassman."
        ),
    },
}

# Table structure: HONORIFIC_TABLE[lang][domain][tier_bucket][gender] -> List[str]
# Culture overrides take precedence for kitsune_shinto & bunian_malay.
HONORIFIC_TABLE: Dict[str, Dict[str, Dict[int, Dict[str, List[str]]]]] = {
    "en": {
        "royal_court": {
            5: {
                "male": ["Your Majesty", "My Liege", "Sire"],
                "female": ["Your Majesty", "My Liege"],
                "non_binary": ["Your Majesty", "Your Sovereign", "My Liege"],
                "neutral": ["Your Majesty", "Your Sovereign", "My Liege"],
            },
            4: {
                "male": ["Your Highness", "My Lord"],
                "female": ["Your Highness", "My Lady"],
                "non_binary": ["Your Highness", "Your Grace"],
                "neutral": ["Your Highness", "Your Grace"],
            },
            3: {
                "male": ["My Lord", "Lord {surname}"],
                "female": ["My Lady", "Lady {surname}"],
                "non_binary": ["Your Grace", "{title} {surname}"],
                "neutral": ["Your Grace", "{title} {surname}"],
            },
        },
        "faction_formal": {
            4: {
                "male": ["Director", "Sir", "{title}"],
                "female": ["Director", "Ma'am", "{title}"],
                "non_binary": ["Director", "Chief", "{title}"],
                "neutral": ["Director", "Chief", "{title}"],
            },
            3: {
                "male": ["{title}", "Sir"],
                "female": ["{title}", "Ma'am"],
                "non_binary": ["{title}", "Commander", "Officer"],
                "neutral": ["{title}", "Commander", "Officer"],
            },
            2: {
                "male": ["{title}", "Sir"],
                "female": ["{title}", "Ma'am"],
                "non_binary": ["{title}", "Officer"],
                "neutral": ["{title}", "Officer"],
            },
        },
        "faction_underworld": {
            4: {
                "male": ["Boss", "Chief", "{title}"],
                "female": ["Boss", "Chief", "{title}"],
                "non_binary": ["Boss", "Chief", "{title}"],
                "neutral": ["Boss", "Chief", "{title}"],
            },
            3: {
                "male": ["Boss", "Chief"],
                "female": ["Boss", "Chief"],
                "non_binary": ["Boss", "Chief"],
                "neutral": ["Boss", "Chief"],
            },
        },
        "sacred_esoteric": {
            5: {
                "male": ["Your Eminence", "My Lord", "Revered {title}"],
                "female": ["Your Eminence", "My Lady", "Revered {title}"],
                "non_binary": ["Your Eminence", "Revered Sovereign", "Revered {title}"],
                "neutral": ["Your Eminence", "Revered Sovereign", "Revered {title}"],
            },
            4: {
                "male": ["Your Eminence", "Revered {title}", "Master"],
                "female": ["Your Eminence", "Revered {title}", "Mistress"],
                "non_binary": ["Your Eminence", "Revered {title}", "Venerable {name}"],
                "neutral": ["Your Eminence", "Revered {title}", "Venerable {name}"],
            },
            3: {
                "male": ["Revered {title}", "Master {surname}"],
                "female": ["Revered {title}", "Lady {surname}"],
                "non_binary": ["Revered {title}", "Elder {name}"],
                "neutral": ["Revered {title}", "Elder {name}"],
            },
        },
        "academic_civic": {
            4: {
                "male": ["Principal {surname}", "Sir", "Director {surname}"],
                "female": ["Principal {surname}", "Ma'am", "Director {surname}"],
                "non_binary": ["Principal {surname}", "Mx. {surname}", "{title}"],
                "neutral": ["Principal {surname}", "Mx. {surname}", "{title}"],
            },
            3: {
                "male": ["Mr. {surname}", "Professor {surname}", "Sir"],
                "female": ["Ms. {surname}", "Professor {surname}", "Ma'am"],
                "non_binary": ["Mx. {surname}", "Professor {surname}", "{title}"],
                "neutral": ["Professor {surname}", "Mx. {surname}", "{title}"],
            },
        },
        "age_seniority": {
            3: {
                "male": ["Sir", "Elder {surname}", "Mr. {surname}"],
                "female": ["Ma'am", "Elder {surname}", "Ms. {surname}"],
                "non_binary": ["Elder {surname}", "Mx. {surname}"],
                "neutral": ["Elder {surname}", "Mx. {surname}"],
            },
            2: {
                "male": ["Mr. {surname}", "Sir"],
                "female": ["Ms. {surname}", "Ma'am"],
                "non_binary": ["Mx. {surname}"],
                "neutral": ["Mx. {surname}"],
            },
            1: {
                "male": ["Mr. {surname}", "{name}"],
                "female": ["Ms. {surname}", "{name}"],
                "non_binary": ["Mx. {surname}", "{name}"],
                "neutral": ["{name}"],
            },
        },
        "campus_senior": {
            1: {
                "male": ["Senior", "{name}-senpai"],
                "female": ["Senior", "{name}-senpai"],
                "non_binary": ["Senior", "{name}-senpai"],
                "neutral": ["Senior", "{name}-senpai"],
            },
        },
    },
    "ms": {
        "royal_court": {
            5: {
                "male": ["Tuanku", "Yang Mulia", "patik (self)"],
                "female": ["Tuanku", "Yang Mulia", "patik (self)"],
                "non_binary": ["Tuanku", "Yang Mulia", "patik (self)"],
                "neutral": ["Tuanku", "Yang Mulia", "patik (self)"],
            },
            4: {
                "male": ["Yang Mulia", "Tengku", "patik (self)"],
                "female": ["Yang Mulia", "Tengku", "patik (self)"],
                "non_binary": ["Yang Mulia", "Tengku", "patik (self)"],
                "neutral": ["Yang Mulia", "Tengku", "patik (self)"],
            },
            3: {
                "male": ["Tuan", "Dato'", "Yang Mulia"],
                "female": ["Puan", "Datin", "Yang Mulia"],
                "non_binary": ["Yang Mulia", "Yang Berhormat"],
                "neutral": ["Yang Mulia", "Yang Berhormat"],
            },
        },
        "faction_formal": {
            4: {
                "male": ["Tuan", "Tuan Pengarah", "Tuan {title}"],
                "female": ["Puan", "Puan Pengarah", "Puan {title}"],
                "non_binary": ["Yang Berhormat", "Yang Dihormati {title}", "{title}"],
                "neutral": ["Yang Berhormat", "{title}"],
            },
            3: {
                "male": ["Tuan", "Tuan {surname}"],
                "female": ["Puan", "Puan {surname}"],
                "non_binary": ["Yang Dihormati", "{title}"],
                "neutral": ["Yang Dihormati", "{title}"],
            },
        },
        "faction_underworld": {
            4: {
                "male": ["Bos", "Ketua", "Tuan"],
                "female": ["Bos", "Ketua", "Puan"],
                "non_binary": ["Bos", "Ketua"],
                "neutral": ["Bos", "Ketua"],
            },
            3: {
                "male": ["Bos", "Ketua"],
                "female": ["Bos", "Ketua"],
                "non_binary": ["Bos", "Ketua"],
                "neutral": ["Bos", "Ketua"],
            },
        },
        "sacred_esoteric": {
            5: {
                "male": ["Tuanku", "Yang Mulia", "Tok Guru"],
                "female": ["Tuanku", "Yang Mulia", "Bonda"],
                "non_binary": ["Tuanku", "Yang Mulia", "Yang Dihormati"],
                "neutral": ["Tuanku", "Yang Mulia"],
            },
            4: {
                "male": ["Yang Mulia", "Tuan", "Pendeta"],
                "female": ["Yang Mulia", "Puan", "Pendeta"],
                "non_binary": ["Yang Mulia", "Yang Dihormati"],
                "neutral": ["Yang Mulia", "Yang Dihormati"],
            },
        },
        "academic_civic": {
            4: {
                "male": ["Pengetua", "Tuan Pengetua", "Cikgu"],
                "female": ["Pengetua", "Puan Pengetua", "Cikgu"],
                "non_binary": ["Pengetua", "Yang Dihormati Pengetua"],
                "neutral": ["Pengetua", "Yang Dihormati Pengetua"],
            },
            3: {
                "male": ["Cikgu", "Tuan", "Encik {surname}"],
                "female": ["Cikgu", "Puan", "Puan {surname}"],
                "non_binary": ["Cikgu", "Yang Dihormati {title}"],
                "neutral": ["Cikgu", "{title}"],
            },
        },
        "age_seniority": {
            3: {
                "male": ["Pakcik", "Tuan", "Encik {surname}"],
                "female": ["Makcik", "Puan", "Puan {surname}"],
                "non_binary": ["Tuan", "Puan", "Encik {surname}"],
                "neutral": ["Pakcik", "Makcik", "Tuan"],
            },
            2: {
                "male": ["Encik {surname}", "Tuan"],
                "female": ["Puan {surname}", "Puan"],
                "non_binary": ["Encik {surname}", "Puan {surname}"],
                "neutral": ["Encik {surname}", "Puan {surname}"],
            },
            1: {
                "male": ["Abang", "Encik {surname}"],
                "female": ["Kakak", "Puan {surname}"],
                "non_binary": ["Kakak", "Abang", "{name}"],
                "neutral": ["{name}"],
            },
        },
        "campus_senior": {
            1: {
                "male": ["Abang {name}", "Abang"],
                "female": ["Kakak {name}", "Kakak"],
                "non_binary": ["Senior {name}", "{name}"],
                "neutral": ["Senior {name}", "{name}"],
            },
        },
    },
    "pl": {
        "royal_court": {
            5: {
                "male": ["Wasza Królewska Mość", "Wasza Wysokość", "Panie"],
                "female": ["Wasza Królewska Mość", "Wasza Wysokość", "Pani"],
                "non_binary": ["Wasza Królewska Mość", "Wasza Wysokość"],
                "neutral": ["Wasza Królewska Mość", "Wasza Wysokość"],
            },
            4: {
                "male": ["Wasza Wysokość", "Panie Książę"],
                "female": ["Wasza Wysokość", "Pani Księżno"],
                "non_binary": ["Wasza Wysokość", "Wasza Ekscelencjo"],
                "neutral": ["Wasza Wysokość", "Wasza Ekscelencjo"],
            },
            3: {
                "male": ["Panie", "Panie {title}"],
                "female": ["Pani", "Pani {title}"],
                "non_binary": ["Wasza Dostojność", "Szanowna Osobo {title}"],
                "neutral": ["Wasza Dostojność", "{title}"],
            },
        },
        "faction_formal": {
            4: {
                "male": ["Panie Dyrektorze", "Panie {title}", "Panie"],
                "female": ["Pani Dyrektor", "Pani {title}", "Pani"],
                "non_binary": ["Osobo Kierująca", "Szanowna Osobo {title}", "{title}"],
                "neutral": ["Osobo Kierująca", "{title}"],
            },
            3: {
                "male": ["Panie {title}", "Panie"],
                "female": ["Pani {title}", "Pani"],
                "non_binary": ["Osobo {title}", "Szanowna Osobo", "{title}"],
                "neutral": ["Osobo {title}", "{title}"],
            },
        },
        "faction_underworld": {
            4: {
                "male": ["Szefie", "Panie"],
                "female": ["Szefowo", "Pani"],
                "non_binary": ["Szefostwo", "Głowo"],
                "neutral": ["Szefostwo", "Głowo"],
            },
            3: {
                "male": ["Szefie"],
                "female": ["Szefowo"],
                "non_binary": ["Szefostwo"],
                "neutral": ["Szefostwo"],
            },
        },
        "sacred_esoteric": {
            5: {
                "male": ["Wasza Eminencjo", "Wasza Wysokość"],
                "female": ["Wasza Eminencjo", "Wasza Wysokość"],
                "non_binary": ["Wasza Eminencjo", "Wasza Wysokość"],
                "neutral": ["Wasza Eminencjo", "Wasza Wysokość"],
            },
            4: {
                "male": ["Wasza Eminencjo", "Czcigodny {title}"],
                "female": ["Wasza Eminencjo", "Czcigodna {title}"],
                "non_binary": ["Wasza Eminencjo", "Osobo Czcigodna"],
                "neutral": ["Wasza Eminencjo", "Osobo Czcigodna"],
            },
        },
        "academic_civic": {
            4: {
                "male": ["Panie Dyrektorze", "Panie Profesorze"],
                "female": ["Pani Dyrektor", "Pani Profesor"],
                "non_binary": ["Osobo Dyrektorska", "Osobo Profesorska"],
                "neutral": ["Osobo Dyrektorska", "{title}"],
            },
            3: {
                "male": ["Panie Profesorze", "Panie {surname}"],
                "female": ["Pani Profesor", "Pani {surname}"],
                "non_binary": ["Osobo Profesorska", "Szanowna Osobo {surname}"],
                "neutral": ["Osobo Profesorska", "{title}"],
            },
        },
        "age_seniority": {
            3: {
                "male": ["Panie {surname}", "Szanowny Panie"],
                "female": ["Pani {surname}", "Szanowna Pani"],
                "non_binary": ["Szanowna Osobo {surname}"],
                "neutral": ["Panie {surname}", "Pani {surname}"],
            },
            2: {
                "male": ["Panie {surname}", "Pan"],
                "female": ["Pani {surname}", "Pani"],
                "non_binary": ["Szanowna Osobo {surname}"],
                "neutral": ["Panie {surname}", "Pani {surname}"],
            },
            1: {
                "male": ["Panie {name}", "Panie {surname}"],
                "female": ["Pani {name}", "Pani {surname}"],
                "non_binary": ["{name}"],
                "neutral": ["{name}"],
            },
        },
        "campus_senior": {
            1: {
                "male": ["{name}", "starszy kolego"],
                "female": ["{name}", "starsza koleżanko"],
                "non_binary": ["{name}"],
                "neutral": ["{name}"],
            },
        },
    },
    "zh": {
        "royal_court": {
            5: {
                "male": ["陛下", "吾王"],
                "female": ["陛下", "女王陛下"],
                "non_binary": ["陛下", "尊主"],
                "neutral": ["陛下", "尊主"],
            },
            4: {
                "male": ["殿下", "阁下"],
                "female": ["殿下", "阁下"],
                "non_binary": ["殿下", "阁下"],
                "neutral": ["殿下", "阁下"],
            },
            3: {
                "male": ["大人", "阁下"],
                "female": ["大人", "阁下"],
                "non_binary": ["大人", "阁下"],
                "neutral": ["大人", "阁下"],
            },
        },
        "faction_formal": {
            4: {
                "male": ["局长", "大人", "阁下"],
                "female": ["局长", "大人", "阁下"],
                "non_binary": ["局长", "大人", "阁下"],
                "neutral": ["局长", "大人", "阁下"],
            },
            3: {
                "male": ["大人", "长官", "{title}"],
                "female": ["大人", "长官", "{title}"],
                "non_binary": ["大人", "长官", "{title}"],
                "neutral": ["大人", "长官", "{title}"],
            },
        },
        "faction_underworld": {
            4: {
                "male": ["老大", "老板", "大哥"],
                "female": ["老大", "老板", "大姐"],
                "non_binary": ["老大", "老板", "首领"],
                "neutral": ["老大", "老板", "首领"],
            },
            3: {
                "male": ["老大", "大哥"],
                "female": ["老大", "大姐"],
                "non_binary": ["老大", "首领"],
                "neutral": ["老大", "首领"],
            },
        },
        "sacred_esoteric": {
            5: {
                "male": ["陛下", "尊主", "大人"],
                "female": ["陛下", "尊主", "大人"],
                "non_binary": ["陛下", "尊主", "大人"],
                "neutral": ["陛下", "尊主", "大人"],
            },
            4: {
                "male": ["大人", "尊者", "祭司大人"],
                "female": ["大人", "尊者", "祭司大人"],
                "non_binary": ["大人", "尊者", "神官大人"],
                "neutral": ["大人", "尊者"],
            },
        },
        "academic_civic": {
            4: {
                "male": ["校长", "院长", "老师"],
                "female": ["校长", "院长", "老师"],
                "non_binary": ["校长", "院长", "老师"],
                "neutral": ["校长", "院长", "老师"],
            },
            3: {
                "male": ["老师", "教授", "会长"],
                "female": ["老师", "教授", "会长"],
                "non_binary": ["老师", "教授", "会长"],
                "neutral": ["老师", "教授", "会长"],
            },
        },
        "age_seniority": {
            3: {
                "male": ["老先生", "叔叔", "您"],
                "female": ["老夫人", "阿姨", "您"],
                "non_binary": ["前辈", "您"],
                "neutral": ["老先生", "前辈", "您"],
            },
            2: {
                "male": ["先生", "您"],
                "female": ["女士", "您"],
                "non_binary": ["先生/女士", "您"],
                "neutral": ["您"],
            },
            1: {
                "male": ["前辈", "兄"],
                "female": ["前辈", "姐"],
                "non_binary": ["前辈"],
                "neutral": ["前辈"],
            },
        },
        "campus_senior": {
            1: {
                "male": ["学长", "前辈"],
                "female": ["学姐", "前辈"],
                "non_binary": ["前辈"],
                "neutral": ["前辈"],
            },
        },
    },
    "de": {
        "royal_court": {
            5: {
                "male": ["Eure Majestät", "Mein König"],
                "female": ["Eure Majestät", "Meine Königin"],
                "non_binary": ["Eure Majestät", "Eure Hoheit"],
                "neutral": ["Eure Majestät", "Eure Hoheit"],
            },
            4: {
                "male": ["Eure Hoheit", "Mein Lord"],
                "female": ["Eure Hoheit", "Meine Lady"],
                "non_binary": ["Eure Hoheit", "Eure Gnaden"],
                "neutral": ["Eure Hoheit", "Eure Gnaden"],
            },
            3: {
                "male": ["Mein Lord", "Herr {title}"],
                "female": ["Meine Lady", "Frau {title}"],
                "non_binary": ["Eure Gnaden", "{title} {surname}"],
                "neutral": ["Eure Gnaden", "{title}"],
            },
        },
        "faction_formal": {
            4: {
                "male": ["Herr {title}", "Herr Direktor", "Direktor"],
                "female": ["Frau {title}", "Frau Direktorin", "Direktorin"],
                "non_binary": ["{title} {surname}", "Geehrte Leitung", "{title}"],
                "neutral": ["{title} {surname}", "Geehrte Leitung", "{title}"],
            },
            3: {
                "male": ["Herr {title}", "Herr {surname}"],
                "female": ["Frau {title}", "Frau {surname}"],
                "non_binary": ["{title} {surname}", "Geehrte Leitung", "{title}"],
                "neutral": ["{title} {surname}", "{title}"],
            },
        },
        "faction_underworld": {
            4: {
                "male": ["Chef", "Boss"],
                "female": ["Chefin", "Boss"],
                "non_binary": ["Boss", "Leitung"],
                "neutral": ["Boss", "Leitung"],
            },
            3: {
                "male": ["Chef", "Boss"],
                "female": ["Chefin", "Boss"],
                "non_binary": ["Boss", "Leitung"],
                "neutral": ["Boss", "Leitung"],
            },
        },
        "sacred_esoteric": {
            5: {
                "male": ["Eure Eminenz", "Eure Majestät"],
                "female": ["Eure Eminenz", "Eure Majestät"],
                "non_binary": ["Eure Eminenz", "Eure Majestät"],
                "neutral": ["Eure Eminenz", "Eure Majestät"],
            },
            4: {
                "male": ["Eure Eminenz", "Hochwürdiger {title}"],
                "female": ["Eure Eminenz", "Hochwürdige {title}"],
                "non_binary": ["Eure Eminenz", "Verehrte Leitung"],
                "neutral": ["Eure Eminenz", "Verehrte Leitung"],
            },
        },
        "academic_civic": {
            4: {
                "male": ["Herr Direktor", "Herr {surname}"],
                "female": ["Frau Direktorin", "Frau {surname}"],
                "non_binary": ["Direktion {surname}", "{title} {surname}"],
                "neutral": ["Direktion {surname}", "{title}"],
            },
            3: {
                "male": ["Herr Professor", "Herr {surname}"],
                "female": ["Frau Professorin", "Frau {surname}"],
                "non_binary": ["{title} {surname}", "Lehrkraft {surname}"],
                "neutral": ["{title} {surname}", "{title}"],
            },
        },
        "age_seniority": {
            3: {
                "male": ["Herr {surname}", "Sie"],
                "female": ["Frau {surname}", "Sie"],
                "non_binary": ["{surname}", "Sie"],
                "neutral": ["Herr/Frau {surname}", "Sie"],
            },
            2: {
                "male": ["Herr {surname}", "Sie"],
                "female": ["Frau {surname}", "Sie"],
                "non_binary": ["{surname}", "Sie"],
                "neutral": ["Herr/Frau {surname}", "Sie"],
            },
            1: {
                "male": ["Herr {surname}"],
                "female": ["Frau {surname}"],
                "non_binary": ["{name}"],
                "neutral": ["{name}"],
            },
        },
        "campus_senior": {
            1: {
                "male": ["{name}"],
                "female": ["{name}"],
                "non_binary": ["{name}"],
                "neutral": ["{name}"],
            },
        },
    },
}

# ---------------------------------------------------------------------------
# Formal Social Deck Templates (Suppresses casual teasing / lucky_riff / gossip)
# ---------------------------------------------------------------------------
FORMAL_DECK_TEMPLATES: Dict[str, List[Dict[str, Any]]] = {
    "royal_court": [
        {
            "topic_id": "court_petition",
            "category": "get_to_know",
            "stat": "CHA",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Address {address} with formal court deference and respectfully present your petition or purpose."
            ),
        },
        {
            "topic_id": "court_counsel",
            "category": "friendly_situational",
            "stat": "INT",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Offer measured counsel or ask {address} about affairs of the realm with dignified composure."
            ),
        },
        {
            "topic_id": "court_etiquette_read",
            "category": "friendly_situational",
            "stat": "PER",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Observe the mood of the court and respond attentively to {address}'s unstated concern."
            ),
        },
        {
            "topic_id": "court_bold_dissent",
            "category": "friction_rivalry",
            "stat": "STR",
            "is_bold_pushback": True,
            "prompt_cue_template": (
                "Stand firm and voice a respectful yet bold objection or counter-proposal to {address}."
            ),
        },
    ],
    "faction_subordinate": [
        {
            "topic_id": "chain_report",
            "category": "get_to_know",
            "stat": "INT",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Report concisely to {address} on current field status and operational readiness."
            ),
        },
        {
            "topic_id": "chain_orders",
            "category": "get_to_know",
            "stat": "CHA",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Request clarification on priorities, clearance, or resources from {address}."
            ),
        },
        {
            "topic_id": "chain_situational_read",
            "category": "friendly_situational",
            "stat": "PER",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Share sharp tactical or institutional observations relevant to {address}'s command."
            ),
        },
        {
            "topic_id": "chain_principled_pushback",
            "category": "friction_rivalry",
            "stat": "END",
            "is_bold_pushback": True,
            "prompt_cue_template": (
                "Respectfully challenge an assumption or request broader leeway from {address}."
            ),
        },
    ],
    "courteous_outsider": [
        {
            "topic_id": "envoy_credentials",
            "category": "get_to_know",
            "stat": "CHA",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "State your purpose politely and address {address} with measured courtesy."
            ),
        },
        {
            "topic_id": "envoy_territory_respect",
            "category": "friendly_situational",
            "stat": "PER",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Acknowledge {address}'s domain and read the room before asking about local matters."
            ),
        },
        {
            "topic_id": "envoy_common_ground",
            "category": "get_to_know",
            "stat": "INT",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Propose practical common ground or mutually beneficial terms to {address}."
            ),
        },
        {
            "topic_id": "envoy_firm_boundary",
            "category": "friction_rivalry",
            "stat": "STR",
            "is_bold_pushback": True,
            "prompt_cue_template": (
                "Maintain quiet resolve and hold your own side's position when speaking with {address}."
            ),
        },
    ],
    "rival_parley": [
        {
            "topic_id": "parley_truce_terms",
            "category": "get_to_know",
            "stat": "CHA",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Address {address} as a cold, guarded equal — state terms without yielding any subservience."
            ),
        },
        {
            "topic_id": "parley_read_intent",
            "category": "friendly_situational",
            "stat": "PER",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Probe {address}'s faction motives and watch for concealed leverage during the parley."
            ),
        },
        {
            "topic_id": "parley_counter_leverage",
            "category": "get_to_know",
            "stat": "INT",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Cite verifiable facts and establish reciprocal boundaries with {address}."
            ),
        },
        {
            "topic_id": "parley_steely_pushback",
            "category": "friction_rivalry",
            "stat": "STR",
            "is_bold_pushback": True,
            "prompt_cue_template": (
                "Push back sharply if {address} oversteps — stay formal, never grovel or call them Boss/Liege."
            ),
        },
    ],
    "diplomatic_equal": [
        {
            "topic_id": "equal_accord",
            "category": "get_to_know",
            "stat": "CHA",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Greet {address} peer-to-peer with mutual dignity and discuss shared strategic concerns."
            ),
        },
        {
            "topic_id": "equal_intel_exchange",
            "category": "friendly_situational",
            "stat": "INT",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Exchange measured intelligence or high-level perspective with {address} as an equal."
            ),
        },
        {
            "topic_id": "equal_read_alliance",
            "category": "friendly_situational",
            "stat": "PER",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Gauge {address}'s true willingness to cooperate without compromising your station."
            ),
        },
        {
            "topic_id": "equal_candid_disagreement",
            "category": "friction_rivalry",
            "stat": "END",
            "is_bold_pushback": True,
            "prompt_cue_template": (
                "Voice a candid strategic disagreement with {address} on equal footing."
            ),
        },
    ],
    "academic_civic": [
        {
            "topic_id": "academic_inquiry",
            "category": "get_to_know",
            "stat": "INT",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Speak politely with {address} about coursework, campus duties, or permission."
            ),
        },
        {
            "topic_id": "academic_explanation",
            "category": "get_to_know",
            "stat": "CHA",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Explain the situation respectfully to {address} without using teenage slang."
            ),
        },
        {
            "topic_id": "academic_attentive",
            "category": "friendly_situational",
            "stat": "PER",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Listen carefully to {address}'s guidance and ask a thoughtful follow-up."
            ),
        },
        {
            "topic_id": "academic_respectful_appeal",
            "category": "friction_rivalry",
            "stat": "END",
            "is_bold_pushback": True,
            "prompt_cue_template": (
                "Make a respectful appeal or stand by your reasoning before {address}."
            ),
        },
    ],
    "reverse_superior": [
        {
            "topic_id": "commander_directive",
            "category": "get_to_know",
            "stat": "CHA",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Issue calm instructions or ask for a status briefing (the NPC addresses you deferentially in spoken quotes)."
            ),
        },
        {
            "topic_id": "commander_assess",
            "category": "friendly_situational",
            "stat": "PER",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Assess your subordinate's readiness or inspect what they have uncovered."
            ),
        },
        {
            "topic_id": "commander_strategy",
            "category": "get_to_know",
            "stat": "INT",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Question tactical details or assign next steps from a position of authority."
            ),
        },
        {
            "topic_id": "commander_reassurance",
            "category": "friendly_situational",
            "stat": "CHA",
            "is_bold_pushback": False,
            "prompt_cue_template": (
                "Offer measured commendation or steady morale for their service."
            ),
        },
    ],
}

# ---------------------------------------------------------------------------
# Intent-Fair Etiquette Lexicons (5 Languages)
# ---------------------------------------------------------------------------
RESPECTFUL_TITLE_RE: Pattern[str] = re.compile(
    r"(?:"
    r"\b(?:your\s+majesty|your\s+highness|your\s+grace|your\s+eminence|your\s+sovereign|"
    r"my\s+liege|my\s+lord|my\s+lady|sire|milord|milady|director|commander|guildmaster|"
    r"principal|professor|headmaster|headmistress|high\s+priest(?:ess)?|revered|sensei|"
    r"tuanku|yang\s+mulia|patik|tengku|tuan|puan|yang\s+berhormat|cikgu|pengetua|"
    r"wasza\s+królewska\s+mość|wasza\s+wysokość|wasza\s+ekscelencjo|panie\s+\w+|pani\s+\w+|"
    r"eure\s+majestät|eure\s+hoheit|eure\s+gnaden|eure\s+eminenz|herr\s+\w+|frau\s+\w+|"
    r"ma'am|sir)\b"
    r"|(?:-sama\b)"
    r"|(?:陛下|殿下|大人|阁下|局长|校长|老师|教授|尊主|尊者)"
    r")",
    re.IGNORECASE,
)

RESPECTFUL_GESTURE_RE: Pattern[str] = re.compile(
    r"(?:"
    r"\b(?:bow(?:s|ed|ing)?\s+(?:deeply|low|respectfully|reverently|politely|formally)?|"
    r"kneel(?:s|ed|ing)?|curts(?:y|ies|ied|ying)|salut(?:e|es|ed|ing)|"
    r"pay\s+(?:your\s+)?respects|offer\s+(?:a\s+)?(?:bow|salute|greeting)|respectfully|"
    r"politely|deferentially|humbly|formally|present\s+credentials|"
    r"membongkok|tunduk\s+hormat|menjunjung\s+duli|menghadap|angkat\s+sembah|tabik\s+hormat|"
    r"kłania(?:m|ć)\s+się|ukłon|skłania(?:m|ć)|zasalutow|"
    r"verbeug(?:e|t|en)|verneig(?:e|t|en)|knicks|salutier(?:e|t|en)|höflich|respektvoll)\b"
    r"|(?:行礼|鞠躬|跪拜|行大礼|敬礼|欠身)"
    r")",
    re.IGNORECASE,
)

DISRESPECT_ACT_RE: Pattern[str] = re.compile(
    r"(?:"
    r"\b(?:refuse(?:s|d)?\s+to\s+(?:bow|kneel|salute|curtsy)|spit(?:s|ting)?\s+(?:at|on|before)|"
    r"mock(?:s|ed|ing)?\s+(?:them|him|her|the\s+\w+|their\s+title)|sneer(?:s|ed|ing)?\s+(?:at|in)|"
    r"laugh(?:s|ed|ing)?\s+in\s+(?:his|her|their)\s+face|Flip(?:s|ped|ping)?\s+(?:them|him|her)\s+off|"
    r"give\s+(?:them|him|her)\s+the\s+finger|insolently|rudely|disrespectfully|"
    r"interrupt(?:s|ed|ing)?\s+(?:rudely|insolently|bluntly)|tell\s+(?:them|him|her)\s+to\s+shut\s+up|"
    r"curse(?:s|d)?\s+at|call(?:s|ed)?\s+(?:them|him|her)\s+(?:dude|bro|old\s+man|idiot|fool)|"
    r"enggan\s+(?:tunduk|sembah)|ejek|mengejek|ludah|meludah|kurang\s+ajar|biadap|"
    r"odmawia(?:m|ć)\s+ukłonu|wyśmiewa|spluw|bezczelnie|"
    r"weigere\s+mich\s+zu\s+verbeugen|spuck|verhöhne|beleidig|respektlos)\b"
    r"|(?:拒不行礼|拒绝行礼|嘲笑|辱骂|吐口水|顶撞)"
    r")",
    re.IGNORECASE,
)

DISRESPECT_SLANG_QUOTED_RE: Pattern[str] = re.compile(
    r"(?:"
    r"\b(?:hey\s+(?:dude|bro|man|pal|buddy|chief|boss)|yo\s+(?:bro|dude|man|pal|king|queen|boss)|"
    r"what'?s\s+up|sup\b|shut\s+up|screw\s+you|piss\s+off|get\s+lost|"
    r"listen\s+here|whatever,\s*(?:pal|buddy|dude|man|old\s+man)|old\s+man|boomer|bruh|bestie|"
    r"hei\s+(?:bro|lu|kau|kawan|pakcik|makcik)|apa\s+cer|diamlah|bodoh|"
    r"hej\s+(?:ziomek|stary|mordo|koleś)|zamknij\s+się|spadaj|słuchaj\s+no|"
    r"ey\s+(?:alter|digga|bro|kumpel)|halt'?s\s+maul|halbe\s+bibel|laber\s+nicht)\b"
    r"|(?:喂[，,\s]|闭嘴|老东西|哥们|老兄|少废话)"
    r")",
    re.IGNORECASE,
)

QUOTED_SPAN_RE: Pattern[str] = re.compile(
    r'"([^"\n]{1,400})"|“([^”\n]{1,400})”|„([^“\n]{1,400})“|「([^」\n]{1,400})」|«([^»\n]{1,400})»|(?<![\w\'])\'([^\'\n]{2,200})\'(?![\w\'])'
)
