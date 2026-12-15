"""Name-pool registries, entity/role guards, cultural inference, and surname normalization.

Belongs here: compiled name pools from `namegen_data.json`, collective/role filters, and token extraction. Does not belong here: procedural generation algorithms or DB/mechanics dependencies.
"""
from __future__ import annotations

import functools
import json
import re
from typing import Any

from content.data_paths import NAMEGEN_DATA_PATH as _DATA_PATH


with open(_DATA_PATH, encoding="utf-8") as f:
    _DATA = json.load(f)

# Precompile comprehensive sets of male and female names from all scenarios
_ALL_MALE_NAMES = set()
_ALL_FEMALE_NAMES = set()
_ALL_LAST_NAMES = set()
_ALL_EAST_ASIAN_SURNAMES = set()
_ALL_EAST_ASIAN_GIVEN_NAMES = set()
_NON_EA_GIVEN_NAMES = set()
_SURNAME_TO_CULTURE: dict[str, str] = {}
_FIRST_NAME_TO_CULTURE: dict[str, str] = {}

_EAST_ASIAN_CULTURE_KEYS = ("chinese", "japanese", "korean", "vietnamese")

for s_val in _DATA.values():
    if isinstance(s_val, dict) and "person" in s_val:
        p_dict = s_val["person"]
        if isinstance(p_dict, dict):
            if "cultures" in p_dict and isinstance(p_dict["cultures"], dict):
                for cult_key, cult_data in p_dict["cultures"].items():
                    if isinstance(cult_data, dict):
                        is_ea = cult_key in _EAST_ASIAN_CULTURE_KEYS
                        for n in cult_data.get("male", []):
                            n_low = str(n).lower().strip()
                            _ALL_MALE_NAMES.add(n_low)
                            _FIRST_NAME_TO_CULTURE.setdefault(n_low, cult_key)
                            if is_ea:
                                _ALL_EAST_ASIAN_GIVEN_NAMES.add(n_low)
                            else:
                                _NON_EA_GIVEN_NAMES.add(n_low)
                        for n in cult_data.get("female", []):
                            n_low = str(n).lower().strip()
                            _ALL_FEMALE_NAMES.add(n_low)
                            _FIRST_NAME_TO_CULTURE.setdefault(n_low, cult_key)
                            if is_ea:
                                _ALL_EAST_ASIAN_GIVEN_NAMES.add(n_low)
                            else:
                                _NON_EA_GIVEN_NAMES.add(n_low)
                        for n in cult_data.get("last", []):
                            n_low = str(n).lower().strip()
                            _ALL_LAST_NAMES.add(n_low)
                            _SURNAME_TO_CULTURE.setdefault(n_low, cult_key)
                            if is_ea:
                                _ALL_EAST_ASIAN_SURNAMES.add(n_low)
            for n in p_dict.get("male", []):
                _ALL_MALE_NAMES.add(str(n).lower().strip())
            for n in p_dict.get("female", []):
                _ALL_FEMALE_NAMES.add(str(n).lower().strip())
            for n in p_dict.get("last", []):
                _ALL_LAST_NAMES.add(str(n).lower().strip())

if "high_school_drama" in _DATA and "person" in _DATA["high_school_drama"]:
    hs_p = _DATA["high_school_drama"]["person"]
    for n in hs_p.get("last", []):
        n_low = str(n).lower().strip()
        if n_low == "smith":
            break
        _ALL_EAST_ASIAN_SURNAMES.add(n_low)
        _SURNAME_TO_CULTURE.setdefault(n_low, "japanese")
    for n in hs_p.get("male", []):
        n_low = str(n).lower().strip()
        if n_low in ("alex", "liam", "james"):
            break
        _ALL_EAST_ASIAN_GIVEN_NAMES.add(n_low)
        _FIRST_NAME_TO_CULTURE.setdefault(n_low, "japanese")
    for n in hs_p.get("female", []):
        n_low = str(n).lower().strip()
        if n_low in ("maya", "chloe", "emma", "mary"):
            break
        _ALL_EAST_ASIAN_GIVEN_NAMES.add(n_low)
        _FIRST_NAME_TO_CULTURE.setdefault(n_low, "japanese")

_SURNAME_TO_CULTURE.setdefault("sterling", "english")
_SURNAME_TO_CULTURE.setdefault("yamada", "japanese")
_SURNAME_TO_CULTURE.setdefault("vance", "english")
_SURNAME_TO_CULTURE.setdefault("halloway", "english")
_SURNAME_TO_CULTURE.setdefault("kowalski", "polish")

_ALL_ROLE_NAMES = set()
for s_val in _DATA.values():
    if isinstance(s_val, dict) and "roles" in s_val:
        for r in s_val.get("roles", []):
            if isinstance(r, str):
                _ALL_ROLE_NAMES.add(r.lower().strip())

_GENERIC_ROLE_PATTERNS = [
    r"^(student council|class|club|team|guild|order|gang|committee|department|faculty)\s+(president|vice president|treasurer|secretary|leader|captain|head|officer|member|lead|rep|representative|enforcer|brawler|scout|advisor|coordinator|director)(?:s|es)?$",
    r"^(headmaster|principal|vice principal|teacher|professor|instructor|tutor|librarian|counselor|advisor|dean|sensei|dorm warden|curator)(?:s|es)?$",
    r"^(guildmaster|shopkeeper|innkeeper|bartender|tavernkeeper|blacksmith|armorer|merchant|alchemist|apothecary|quartermaster|vendor|peddler|trader)(?:s|es)?$",
    r"^(guard|town guard|city guard|guard captain|captain of the guard|sentinel|watchman|watchmen|paladin commander|soldier|knight|grunt|patrol|enforcer)(?:s|es)?$",
    r"^(president|vice president|chairman|chairwoman|director|ceo|executive|manager|boss|chief|commander|warlord|gang boss|secretary|treasurer|rep|representative)(?:s|es)?$",
    r"^(class rep|class representative|hall monitor|discipline officer|prefect|student council member)(?:s|es)?$",
    r"^(drunken|noisy|rowdy|weary|curious|hooded|elderly|young|local|fellow|nearby|ambient|suspicious|shady|nervous|quiet|another)?\s*(patron|bystander|customer|citizen|civilian|traveler|onlooker|wanderer|adventurer|villager|townsperson|townspeople|townsfolk|student|classmate|bouncer|barkeep|waiter|waitress|maid|servant|minstrel|bard|drifter|dockworker|sailor|laborer|commoner|peasant)(?:s|es)?$",
    r"^(townsfolk|townspeople|watchmen|patrols|guards|soldiers|merchants|students|classmates|patrons|bystanders|customers|citizens|civilians|travelers|onlookers|wanderers|adventurers|villagers|clerks|locals|regulars|pedestrians|passersby)$",
    # Role word followed by descriptive participial or prepositional phrase:
    # e.g. "classmate seated nearby", "student sitting at desk", "patron standing by the counter"
    r"^(?:drunken|noisy|rowdy|weary|curious|hooded|elderly|young|local|fellow|nearby|ambient|suspicious|shady|nervous|quiet|another)?\s*(patron|bystander|customer|citizen|civilian|traveler|onlooker|wanderer|adventurer|villager|townsperson|townspeople|townsfolk|student|classmate|bouncer|barkeep|waiter|waitress|maid|servant|minstrel|bard|drifter|dockworker|sailor|laborer|commoner|peasant|guard|soldier|merchant|clerk|pedestrian|passerby)\s+(?:seated|sitting|standing|waiting|walking|passing|nearby|behind|at|in|across|by|on|listening|chatting|whispering|watching|looking|working)\b.*$",
    # Generic role with class/room/section identifier, e.g. "Classmate 2-B", "Student from Class 1-A"
    r"^(?:classmate|student|patron|guard|merchant)\s+(?:(?:from|in|of|seated in|at)\s+)?(?:(?:class|room|section|desk|table)\s+[\d\w\-_]+|\d+[\w\-_]*)$",
]
_GENERIC_ROLE_RE = [re.compile(p, re.IGNORECASE) for p in _GENERIC_ROLE_PATTERNS]

# Tokenized role / entity patterns like Classmate_2B, Student_1A, NPC_1, Person_2, Role_1, etc.
_TOKENIZED_ROLE_RE = re.compile(
    r"^(?:[a-z]+_\d+[a-z0-9_]*|(?:classmate|student|patron|npc|character|person|role|guard|bystander|merchant|villager)[\s_]+(?:[0-9]+[a-z0-9_\-]*|[a-z0-9_\-]+_[0-9]+[a-z0-9_\-]*))$",
    re.IGNORECASE
)

_COLLECTIVE_ENTITY_PATTERNS = [
    r"^(?:the\s+|a\s+|an\s+)?(?:cluster|group|crowd|throng|gathering|pack|horde|mob|circle|bunch|party|roomful|flock|herd|swarm)\s+(?:of\s+)?(?:[a-z0-9_\-]+\s*)*$",
    r"^(?:the\s+)?(?:students|classmates|patrons|customers|bystanders|citizens|civilians|townsfolk|townspeople|guards|soldiers|watchmen|crowd|audience|onlookers|passersby|pedestrians|locals|regulars|clerks|villagers|adventurers|wanderers|travelers|staff|faculty|merchants|shoppers|barkeeps|waiters|waitresses|guests|members|patrols|bandits|thugs|cultists|people|everyone|all of them|both of them)$",
    r"^(?:those|these|anyone|everyone|people)\s+nearby$",
    r"^(?:those|these)\s+(?:people|folks|others|around\s+here)$",
]
_COLLECTIVE_ENTITY_RE = [re.compile(p, re.IGNORECASE) for p in _COLLECTIVE_ENTITY_PATTERNS]

_NEE_SUFFIX_RE = re.compile(r"\s*\((?:née|nee)\s+[^)]*\)", re.IGNORECASE)
_LEADING_ARTICLE_RE = re.compile(r"^(the|a|an)\s+")
_BRACKETED_TAG_RE = re.compile(r"[\(\[\{].*?[\)\]\}]")
_INDEF_ROLE_RE = re.compile(
    r"^(?:a|an)\s+(?:fellow|another|nearby|curious|nervous|quiet)?\s*(?:classmate|student|patron|bystander|customer|guard|merchant|citizen|civilian)\b",
    re.IGNORECASE,
)
_LEADING_INDEF_ARTICLE_RE = re.compile(r"^(?:a|an)\s+", re.IGNORECASE)
_PAREN_NAME_ROLE_RE = re.compile(r"^([^\(\[\{]+)[\(\[\{]([^\)\]\}]+)[\)\]\}]$")


def is_collective_entity_name(name: str) -> bool:
    """Checks if a string represents an ambient collective group, crowd, or plural entity rather than an individual person."""
    if not name:
        return False
    clean = str(name).strip().lower()
    clean = _LEADING_ARTICLE_RE.sub("", clean).strip()
    clean = _BRACKETED_TAG_RE.sub("", clean).strip()
    if not clean:
        return False
    for rx in _COLLECTIVE_ENTITY_RE:
        if rx.match(clean):
            return True
    return False


def is_generic_role_name(name: str) -> bool:
    """Checks if a string is a generic job title / role or descriptive role phrase rather than a personal character name."""
    if not name:
        return False
    raw_str = str(name).strip()
    if not raw_str:
        return False
    clean = raw_str.lower()
    # Check tokenized role patterns before stripping
    if _TOKENIZED_ROLE_RE.match(raw_str) or _TOKENIZED_ROLE_RE.match(clean):
        return True
    # Strip leading articles and bracketed tags like [NPC] or (Neutral)
    clean = _LEADING_ARTICLE_RE.sub("", clean).strip()
    clean = _BRACKETED_TAG_RE.sub("", clean).strip()
    if not clean:
        return False
    if is_collective_entity_name(clean):
        return True
    if clean in _ALL_ROLE_NAMES:
        return True
    if _TOKENIZED_ROLE_RE.match(clean):
        return True
    for rx in _GENERIC_ROLE_RE:
        if rx.match(clean):
            return True
    # Catch any descriptive phrase starting with indefinite article "a/an" followed by known role words
    if _INDEF_ROLE_RE.match(raw_str):
        return True
    return False


def is_valid_entity_name(name: str) -> bool:
    """Checks if a string is a valid personal character/NPC or faction name,
    strictly rejecting LLM meta-commentary, reasoning leakages, leaked JSON fragments,
    and corrupted prompt markers."""
    if not name or not isinstance(name, str):
        return False
    clean = name.strip()
    # Length boundaries (names shouldn't be single chars or long run-on sentences)
    if len(clean) < 2 or len(clean) > 50:
        return False
    # Reject strings containing JSON / code / formatting syntax
    if any(c in clean for c in "{}[]\\*`<>|"):
        return False
    if clean.count('"') > 0 or clean.count("'") > 2:
        return False
    if "\n" in clean or "\r" in clean:
        return False
    # Reject tokenized names like Classmate_2B, Student_1A, NPC_1, Person_2
    if _TOKENIZED_ROLE_RE.match(clean):
        return False
    # Reject names starting with lowercase indefinite articles (e.g. "a classmate seated nearby", "an onlooker")
    if _LEADING_INDEF_ARTICLE_RE.match(clean):
        return False
    # Reject known LLM meta-talk keywords and reasoning markers
    low = clean.lower()
    meta_keywords = (
        "wait -", "correcting", "providing full", "json", "requested output",
        "scene:", "scene_text", "outcome_narrative", "next_narrative",
        "turn summary", "action breakdown", "error:", "attributeerror",
        "undefined", "null", "none", "token", "person_", "role_", "placeholder",
        "actually providing", "consistency with", "classmate_", "student_", "npc_"
    )
    if any(kw in low for kw in meta_keywords):
        return False
    return True


def split_name_and_role(raw_text: str, scenario: str = "fantasy", gender: str = "") -> tuple[str, str]:
    """Splits a combined name string like 'Skye Anderson (Student Council President)'
    or 'Student Council President' into (proper_name, role_title)."""
    from .person_generator import generate_person_name

    if not raw_text:
        return generate_person_name(scenario, gender=gender), ""
    text = str(raw_text).strip()
    
    # Pattern: Name (Role) or Name [Role]
    paren_match = _PAREN_NAME_ROLE_RE.match(text)
    if paren_match:
        part1 = paren_match.group(1).strip()
        part2 = paren_match.group(2).strip()
        if is_generic_role_name(part2):
            return part1, part2
        if is_generic_role_name(part1):
            return part2, part1
        return part1, part2
        
    # Pattern: Role - Name or Name - Role
    if " — " in text or " - " in text:
        delimiter = " — " if " — " in text else " - "
        parts = text.split(delimiter, 1)
        part1 = parts[0].strip()
        part2 = parts[1].strip()
        if is_generic_role_name(part1):
            return part2, part1
        if is_generic_role_name(part2):
            return part1, part2

    if is_generic_role_name(text) or not is_valid_entity_name(text):
        return generate_person_name(scenario, gender=gender), text

    return text, ""


def sanitize_person_name(name: str, scenario: str = "fantasy", gender: str = "") -> str:
    """If name is a generic role title, generate an authentic personal name. Otherwise return name."""
    clean_name, _ = split_name_and_role(name, scenario=scenario, gender=gender)
    return clean_name


def is_known_male_name(name: str) -> bool:
    """Checks if a given name or any token matches any known male name in namegen data."""
    if not name:
        return False
    clean = str(name).strip().lower()
    tokens = clean.split()
    return clean in _ALL_MALE_NAMES or any(t in _ALL_MALE_NAMES for t in tokens)


def is_known_female_name(name: str) -> bool:
    """Checks if a given name or any token matches any known female name in namegen data."""
    if not name:
        return False
    clean = str(name).strip().lower()
    tokens = clean.split()
    return clean in _ALL_FEMALE_NAMES or any(t in _ALL_FEMALE_NAMES for t in tokens)


NAME_PARTICLES_AND_HONORIFICS = {
    "bin", "binti", "ibn", "bint", "van", "von", "der", "den", "het", "ten", "ter",
    "del", "della", "degli", "das", "dos", "de", "la", "le", "el", "al", "the",
    "mr", "ms", "mrs", "miss", "mx", "dr", "prof", "professor", "madame", "madam", "sir",
    "dame", "lord", "lady", "captain", "officer", "constable", "detective", "inspector",
    "agent", "director", "commander", "ranger", "chef", "coach", "nurse", "principal",
    "headmaster", "headmistress", "dean", "sensei", "senpai", "elder", "druid", "scholar",
    "guardian", "warden", "father", "sister", "brother",
}

_HONORIFIC_PREFIXES = {
    "mr", "ms", "mrs", "miss", "mx", "dr", "prof", "professor", "madame", "madam",
    "sir", "dame", "lord", "lady", "captain", "officer", "constable", "detective",
    "inspector", "agent", "director", "commander", "ranger", "chef", "coach", "nurse",
    "principal", "headmaster", "headmistress", "dean", "sensei", "senpai", "elder",
    "guardian", "warden", "father", "sister", "brother",
}

_INDONESIAN_NON_PATRONYMIC_SURNAMES: frozenset[str] = frozenset({
    "saputra", "wijaya", "hidayat", "pratama", "kusuma", "santoso", "setiawan", "nasution",
})


def normalize_base_surname(surname: str) -> str:
    """Normalizes gender-inflected or patronymic-prefixed surnames back to their base canonical form
    (e.g. 'Kowalska' -> 'Kowalski', 'Semenova' -> 'Semenov', 'Magnusdottir' -> 'Magnusson', 'bin Ismail' -> 'Ismail')."""
    if not surname:
        return ""
    s = str(surname).strip()
    if not s:
        return ""
    parts = s.split()
    if len(parts) >= 2 and parts[0].lower() in ("bin", "binti"):
        s = " ".join(parts[1:]).strip()
    s_low = s.lower()
    if s_low in _ALL_LAST_NAMES:
        return s
    if s_low.endswith("ska") and len(s) > 4:
        if (s[:-3] + "skyi").lower() in _ALL_LAST_NAMES:
            return s[:-3] + "skyi"
        return s[:-3] + "ski"
    if s_low.endswith("cka") and len(s) > 4:
        return s[:-3] + "cki"
    if s_low.endswith("dzka") and len(s) > 5:
        return s[:-4] + "dzki"
    if s_low.endswith("skaya") and len(s) > 6:
        return s[:-5] + "sky"
    if s_low.endswith(("ova", "eva", "ina")) and len(s) > 4:
        if s[:-1].lower() in _ALL_LAST_NAMES or s_low.endswith(("ova", "eva")):
            return s[:-1]
    if s_low.endswith(("idou", "iadou")) and len(s) > 5:
        return s[:-2] + "is"
    if s_low.endswith("aki") and len(s) > 4 and (
        (s + "s").lower() in _ALL_LAST_NAMES
        or s_low.endswith(("daki", "laki", "naki", "maki", "raki", "taki", "kaki", "haki"))
    ):
        return s + "s"
    if s_low.endswith("ou") and len(s) > 4:
        if (s[:-2] + "os").lower() in _ALL_LAST_NAMES or s_low.endswith("poulou"):
            return s[:-2] + "os"
    if s_low.endswith("sdottir") and len(s) > 8:
        return s[:-7] + "sson"
    if s_low.endswith("dottir") and len(s) > 7:
        return s[:-6] + "son"
    return s


def infer_surname_culture(surname: str) -> str:
    """Infers the cultural pool for a surname (after normalizing inflections)."""
    if not surname:
        return ""
    s_raw = str(surname).lower().strip()
    if s_raw in _SURNAME_TO_CULTURE:
        return _SURNAME_TO_CULTURE[s_raw]
    base = normalize_base_surname(surname).lower().strip()
    if base in _SURNAME_TO_CULTURE:
        return _SURNAME_TO_CULTURE[base]
    if base in ("halloway", "sterling", "vance"):
        return "english"
    if base in _ALL_EAST_ASIAN_SURNAMES:
        return "japanese"
    s_low = str(surname).lower().strip()
    if s_low.endswith(("sdottir", "dottir", "sson")):
        return "icelandic"
    if s_low.endswith(("ski", "ska", "cki", "cka", "dzki", "dzka")):
        return "polish"
    if s_low.endswith(("skyi", "enko", "chuk")):
        return "ukrainian"
    if s_low.endswith(("ov", "ova", "ev", "eva", "skaya")):
        return "russian"
    if s_low.endswith(("opoulos", "opoulou", "akis", "idis", "idou", "iadis", "iadou")):
        return "greek"
    return ""


def infer_first_name_culture(first_name: str) -> str:
    """Infers the cultural pool for a given name."""
    if not first_name:
        return ""
    f_low = str(first_name).lower().strip()
    if f_low in _FIRST_NAME_TO_CULTURE:
        return _FIRST_NAME_TO_CULTURE[f_low]
    if f_low in _ALL_EAST_ASIAN_GIVEN_NAMES:
        return "japanese"
    return ""


@functools.lru_cache(maxsize=4096)
def _extract_first_and_last_name_cached(raw_name: str) -> tuple[str, str]:
    cleaned_full = _NEE_SUFFIX_RE.sub("", raw_name).strip()
    parts = cleaned_full.split()
    if not parts:
        return "", ""
    while len(parts) >= 2 and parts[0].lower().rstrip(".") in _HONORIFIC_PREFIXES:
        parts = parts[1:]
    if len(parts) == 1:
        p0_low = parts[0].lower()
        if (
            (p0_low in _ALL_LAST_NAMES or p0_low in _ALL_EAST_ASIAN_SURNAMES)
            and p0_low not in _ALL_MALE_NAMES
            and p0_low not in _ALL_FEMALE_NAMES
        ):
            return "", parts[0]
        return parts[0], ""

    # Handle patronymic bin / binti: "Danial bin Ismail" -> first="Danial", last="Ismail"
    if len(parts) >= 3 and parts[1].lower() in ("bin", "binti"):
        return parts[0], " ".join(parts[2:])

    # Handle East Asian surname first: "Zhang Wei", "Tanaka Ren", "Kim Min-jun", "Zhang Chen"
    if len(parts) == 2 and parts[0].lower() in _ALL_EAST_ASIAN_SURNAMES:
        p0_low = parts[0].lower()
        p1_low = parts[1].lower()
        p1_base = normalize_base_surname(parts[1]).lower()
        is_p1_non_ea_surname = (
            (p1_low in _ALL_LAST_NAMES or p1_base in _ALL_LAST_NAMES)
            and p1_low not in _ALL_EAST_ASIAN_SURNAMES
            and p1_base not in _ALL_EAST_ASIAN_SURNAMES
        )
        if not is_p1_non_ea_surname:
            if p1_low in _ALL_EAST_ASIAN_GIVEN_NAMES and (
                p1_low not in _ALL_LAST_NAMES or p0_low not in _NON_EA_GIVEN_NAMES
            ):
                return parts[1], parts[0]

    # Standard Western / Compound surname: first="Elena", last="Vance Anderson" or "Smith"
    return parts[0], " ".join(parts[1:])


def extract_first_and_last_name(full_name: str) -> tuple[str, str]:
    """Extracts (first_name, surname) respecting East Asian surname-first, patronymic, and compound surname conventions."""
    if not full_name:
        return "", ""
    return _extract_first_and_last_name_cached(
        full_name if isinstance(full_name, str) else str(full_name)
    )


def infer_name_culture(full_name: str) -> str:
    """Infers the primary cultural pool from a full character name (handling East Asian order,
    honorifics, compound surnames, patronymics, and feminine surname inflections)."""
    if not full_name:
        return ""
    first, last = extract_first_and_last_name(full_name)
    if last:
        s_cult = infer_surname_culture(last)
        if s_cult:
            return s_cult
    if first:
        f_cult = infer_first_name_culture(first)
        if f_cult:
            return f_cult
    return ""


def get_given_name(full_name: str) -> str:
    """Returns the character's personal given name, stripping honorifics, patronymics, and (née ...),
    and respecting East Asian surname-first ordering."""
    if not full_name or not isinstance(full_name, str):
        return ""
    first, _ = extract_first_and_last_name(full_name)
    if first:
        return first
    cleaned = _NEE_SUFFIX_RE.sub("", full_name).strip()
    parts = cleaned.split()
    while len(parts) >= 2 and parts[0].lower().rstrip(".") in _HONORIFIC_PREFIXES:
        parts = parts[1:]
    return parts[0] if parts else ""


def format_formal_title(prefix: str, full_name: str) -> str:
    """Formats a culturally respectful formal title (e.g. 'Ms. Watanabe', 'Chef Watanabe',
    'Ms. Kowalska', 'Ms. Siti' for Malay patronymics, 'Ms. Birgitta' for Icelandic patronymics)."""
    p_clean = str(prefix or "").strip()
    n_clean = str(full_name or "").strip()
    if not p_clean:
        return n_clean
    if not n_clean:
        return p_clean
    first, last = extract_first_and_last_name(n_clean)
    padded_low = f" {n_clean.lower()} "
    is_malay_patronymic = (" bin " in padded_low) or (" binti " in padded_low)
    is_icelandic_patronymic = bool(last and infer_surname_culture(last) == "icelandic")
    if is_malay_patronymic or is_icelandic_patronymic:
        return f"{p_clean} {first or last}".strip()
    if last:
        return f"{p_clean} {last}".strip()
    return f"{p_clean} {first or n_clean}".strip()


def get_display_short_name(full_name: str, max_len: int = 15) -> str:
    """Returns a UI-safe compact display name that NEVER truncates to a bare honorific like 'Ms.' or 'Chef'."""
    n_clean = _NEE_SUFFIX_RE.sub("", str(full_name or "")).strip()
    if not n_clean:
        return "NPC"
    if len(n_clean) <= max_len:
        return n_clean
    parts = n_clean.split()
    if len(parts) >= 2 and parts[0].lower().rstrip(".") in _HONORIFIC_PREFIXES:
        formal = format_formal_title(parts[0], n_clean)
        if len(formal) <= max_len:
            return formal
    given = get_given_name(n_clean)
    if given and len(given) <= max_len:
        return given
    return (given or n_clean)[:max_len].strip()


_COMMON_ENGLISH_SHORT_STOPWORDS: frozenset[str] = frozenset({
    "in", "on", "at", "to", "an", "as", "by", "do", "go", "he", "hi", "if",
    "is", "it", "me", "my", "no", "of", "oh", "ok", "or", "so", "up", "us", "we",
    "and", "are", "but", "can", "did", "for", "get", "got", "had", "has", "her",
    "him", "his", "how", "its", "let", "man", "may", "new", "not", "now", "off",
    "old", "one", "our", "out", "own", "put", "ran", "run", "saw", "say", "see",
    "she", "sit", "son", "the", "too", "two", "use", "was", "way", "who", "why",
    "win", "won", "yes", "yet", "you",
})


@functools.lru_cache(maxsize=4096)
def _raw_tokens_for(nm: str, min_len: int = 3) -> frozenset[str]:
    cleaned = _NEE_SUFFIX_RE.sub("", str(nm or "")).strip()
    if not cleaned:
        return frozenset()
    out: set[str] = {cleaned.lower()}
    parts = cleaned.split()
    lead_prefix = ""
    if len(parts) >= 2 and parts[0].lower().rstrip(".") in _HONORIFIC_PREFIXES:
        lead_prefix = parts[0]
        without_hon = " ".join(parts[1:]).strip()
        if without_hon:
            out.add(without_hon.lower())
    first, last = _extract_first_and_last_name_cached(cleaned)
    if first:
        f_low = first.strip(".,'\"()[]{}").lower()
        eff_min = 2 if f_low in _ALL_EAST_ASIAN_GIVEN_NAMES else min_len
        if len(f_low) >= eff_min and f_low not in NAME_PARTICLES_AND_HONORIFICS and f_low not in _COMMON_ENGLISH_SHORT_STOPWORDS:
            out.add(f_low)
    if last:
        l_low = last.strip(".,'\"()[]{}").lower()
        if len(l_low) >= min_len and l_low not in NAME_PARTICLES_AND_HONORIFICS and l_low not in _COMMON_ENGLISH_SHORT_STOPWORDS:
            out.add(l_low)
        for lp in l_low.split():
            lp_c = lp.strip(".,'\"()[]{}")
            if len(lp_c) >= max(min_len, 3) and lp_c not in NAME_PARTICLES_AND_HONORIFICS and lp_c not in _COMMON_ENGLISH_SHORT_STOPWORDS:
                out.add(lp_c)
    if lead_prefix:
        ft = format_formal_title(lead_prefix, cleaned).lower()
        if ft:
            out.add(ft)
            out.add(ft.replace(".", ""))
    return frozenset(out)


def get_unique_person_tokens(full_name: str, peer_names: Any = None, min_len: int = 3) -> set[str]:
    """Returns lowercase name/phrase identifiers for `full_name` that safely distinguish them:
    - Never emits standalone honorifics ('ms.', 'dr.', 'coach', 'chef') or particles ('bin', 'van', 'de').
    - Includes given name (including 2-3 letter East Asian given names like 'ren', 'mei', 'wei', 'yui' unless common English stopword),
      surname, base full name (without honorific/née), and titled formal address ('ms. watanabe').
    - Automatically drops any shared token (e.g. shared family surname 'tanaka') that also belongs to another person in `peer_names`.
    """
    if not full_name or not isinstance(full_name, str):
        return set()

    my_clean = _NEE_SUFFIX_RE.sub("", full_name).strip().lower()
    my_tokens = _raw_tokens_for(full_name, min_len)
    if not peer_names:
        return set(my_tokens)

    peer_shared: set[str] = set()
    for p in peer_names:
        p_str = str(p.get("name") or "") if isinstance(p, dict) else str(p or "")
        if not p_str:
            continue
        p_clean = _NEE_SUFFIX_RE.sub("", p_str).strip().lower()
        if not p_clean or p_clean == my_clean:
            continue
        peer_shared |= _raw_tokens_for(p_str, min_len)

    # Always preserve the exact full name; drop ambiguous partial tokens shared with peers
    disambiguated = {t for t in my_tokens if t == my_clean or t not in peer_shared}
    disambiguated.add(full_name.strip().lower())
    return disambiguated


def get_substantive_name_tokens(full_name: str) -> list[str]:
    """Returns ordered substantive name tokens with the true given name first, excluding particles and honorifics."""
    if not full_name or not isinstance(full_name, str):
        return []
    first, last = extract_first_and_last_name(full_name)
    candidates = []
    if first:
        candidates.append(first)
    if last:
        for lp in last.split():
            candidates.append(lp)
    for raw_p in full_name.strip().split():
        candidates.append(raw_p)

    result = []
    seen = set()
    for tok in candidates:
        clean_t = tok.strip(".,'\"()[]{}")
        low_t = clean_t.lower()
        if len(clean_t) >= 2 and low_t not in NAME_PARTICLES_AND_HONORIFICS and low_t not in seen:
            seen.add(low_t)
            result.append(clean_t)
    return result


def get_all_gendered_names() -> tuple[set, set]:
    """Returns all precompiled male and female names from namegen data."""
    return set(_ALL_MALE_NAMES), set(_ALL_FEMALE_NAMES)
