from __future__ import annotations
"""
mechanics/characters/rosters/roster_tags.py — Six-Tier Demographics, Roster Taxonomy & Dialogue Registers
=============================================================================================
Provides pure, deterministic functions to classify NPC demographics across 6 canonical life
stages (child, teen, young_adult, adult, middle_aged, elder), collapse to 2-tier safety
gates (teen vs adult), resolve academic standings, contact eligibility, visual badges, and
localized dialogue register directives for the narrative LLM.
"""
import re
from typing import Any, Dict, List, Mapping, Optional
from models.llm_schemas import CharacterBadges, AgeGroup, DemographicTier
from models.trackers import _coerce_optional_age_group

AGE_GROUP_CHILD: AgeGroup = "child"
AGE_GROUP_TEEN: AgeGroup = "teen"
AGE_GROUP_YOUNG_ADULT: AgeGroup = "young_adult"
AGE_GROUP_ADULT: AgeGroup = "adult"
AGE_GROUP_MIDDLE_AGED: AgeGroup = "middle_aged"
AGE_GROUP_ELDER: AgeGroup = "elder"

CANONICAL_AGE_GROUPS: tuple[AgeGroup, ...] = (
    AGE_GROUP_CHILD,
    AGE_GROUP_TEEN,
    AGE_GROUP_YOUNG_ADULT,
    AGE_GROUP_ADULT,
    AGE_GROUP_MIDDLE_AGED,
    AGE_GROUP_ELDER,
)
PLAYER_ADULT_AGE_GROUPS: tuple[AgeGroup, ...] = (
    AGE_GROUP_YOUNG_ADULT,
    AGE_GROUP_ADULT,
    AGE_GROUP_MIDDLE_AGED,
    AGE_GROUP_ELDER,
)
# Age groups a player may pick at character creation.
PLAYER_SELECTABLE_AGE_GROUPS: tuple[AgeGroup, ...] = (AGE_GROUP_TEEN, *PLAYER_ADULT_AGE_GROUPS)
YOUTH_AGE_GROUPS: frozenset[str] = frozenset({AGE_GROUP_CHILD, AGE_GROUP_TEEN})
ADULT_AGE_GROUPS: frozenset[str] = frozenset({
    AGE_GROUP_YOUNG_ADULT,
    AGE_GROUP_ADULT,
    AGE_GROUP_MIDDLE_AGED,
    AGE_GROUP_ELDER,
})
LONG_LIVED_RACE_TOKENS: frozenset[str] = frozenset({
    "elf",
    "dark_elf",
    "drow",
    "angel",
    "orang_bunian",
    "bunian",
    "kitsune",
    "dragon",
    "vampire",
    "demon",
    "fae",
    "fairy",
    "spirit",
    "immortal",
    "ghoul",
    "al_ghul",
})
AGE_GROUP_LABELS: Dict[str, str] = {
    AGE_GROUP_CHILD: "Child",
    AGE_GROUP_TEEN: "Teen",
    AGE_GROUP_YOUNG_ADULT: "Young Adult",
    AGE_GROUP_ADULT: "Adult",
    AGE_GROUP_MIDDLE_AGED: "Middle-Aged",
    AGE_GROUP_ELDER: "Elder",
}

_STUDENT_GRADES = {
    "freshman": "Freshman",
    "sophomore": "Sophomore",
    "junior": "Junior",
    "senior": "Senior",
}

_FACULTY_KEYWORDS = (
    "teacher", "faculty", "professor", "principal", "vice principal", "vice-principal",
    "dean", "counselor", "guidance counselor", "nurse", "school nurse", "librarian",
    "coach", "athletic director", "headmaster", "headmistress", "instructor", "tutor", "sensei"
)

_STAFF_KEYWORDS = (
    "security", "security guard", "guard", "patrol", "gatekeeper", "campus guard",
    "school guard", "custodian", "janitor", "groundskeeper", "caretaker", "lunch lady",
    "cafeteria staff", "cafeteria worker", "cook", "chef", "dorm warden", "dorm mother"
)

_ADULT_FAMILY_KEYWORDS = (
    "parent", "mother", "father", "mom", "dad", "stepmother", "stepfather",
    "guardian", "uncle", "aunt", "grandmother", "grandfather"
)

_ADULT_SERVICE_KEYWORDS = (
    "clerk", "cashier", "store clerk", "shopkeeper", "storekeeper", "barista",
    "waiter", "waitress", "bartender", "barkeep", "vendor", "peddler",
    "driver", "bus driver", "transit worker", "police", "police officer",
    "cop", "detective", "sheriff", "landlord", "landlady", "manager",
    "florist", "pharmacist", "doctor", "baker", "butcher", "mechanic",
    "merchant", "tailor", "librarian", "owner", "roaster", "proprietor",
    "electrician", "contractor", "tradesperson", "artisan", "barber",
    "stylist", "innkeeper", "carpenter", "plumber", "accountant", "lawyer",
    "lifeguard", "rescuer", "courier",
    "trader", "stall keeper", "shrine keeper", "blacksmith", "armorer",
    "apothecary", "priest", "priestess", "acolyte", "healer", "physician",
    "medic", "archivist", "guildmaster", "receptionist", "quartermaster",
    "supervisor", "duty officer", "outfitter", "steward", "server",
    "clothier", "dispatch operator", "dispatcher", "operative",
    "concierge", "curator", "bouncer",
    "field specialist", "hazmat", "containment", "field associate",
    "managing partner", "director", "investigator", "analyst",
    "researcher", "scientist", "engineer", "paramedic", "surgeon",
    "therapist", "attorney", "judge", "mayor", "executive", "warden",
    "firefighter", "exorcist", "broker", "cleaner", "fixer",
    "hierophant", "conduit", "police officer", "security officer",
    "containment officer", "field officer", "operations officer", "patrol officer",
)

# False-positive student exceptions (words that contain adult tokens but are student roles)
_STUDENT_ROLE_EXCEPTIONS = (
    "student council", "class rep", "class representative", "student teacher",
    "peer tutor", "club president", "club vice president", "club leader",
    "club officer", "team captain", "club captain", "varsity captain",
    "swim captain", "track captain", "basketball captain", "soccer captain",
    "volleyball captain", "tennis captain", "baseball captain", "kendo captain",
    "cheer captain", "debate captain", "squad captain", "sports captain",
    "athletic captain", "prefect", "delinquent", "cheerleader", "valedictorian",
    "transfer student", "exchange student", "cyclist", "student"
)

_NON_TEEN_STUDENT_PHRASES = (
    "former student", "college student", "university student", "grad student", "graduate student",
)

_CHILD_ROLE_RE = re.compile(
    r"\b(?:"
    r"child|children|toddler|infant|kid|kiddo|preteen|pre-teen|"
    r"elementary\s+(?:student|pupil|schooler)|primary\s+school(?:er|\s+student)|"
    r"middle\s+school(?:er|\s+student)|kindergartner|schoolchild|"
    r"little\s+(?:boy|girl|brother|sister)|young\s+(?:boy|girl|child)|"
    r"orphan\s+(?:boy|girl|child)|street\s+urchin|urchin"
    r")\b",
    re.IGNORECASE,
)

_ELDER_ROLE_KEYWORDS = (
    "retiree", "retired", "pensioner", "grandmother", "grandfather", "grandparent",
    "grandma", "grandpa", "matriarch", "patriarch", "elderly", "old man", "old woman",
    "old skipper", "crone", "hag", "ancient", "venerable", "sage", "archmage",
    "arch-mage", "archdruid", "archbishop", "grandmaster", "grand master", "grand abbot",
    "high elder", "village elder", "tribal elder", "oracle", "prophet", "hermit", "emeritus",
)
_ELDER_WORD_RE = re.compile(r"\belder\b(?!\s+(?:sister|brother|sibling)\b)", re.IGNORECASE)

_MIDDLE_AGED_ROLE_KEYWORDS = (
    "parent", "mother", "father", "mom", "dad", "stepmother", "stepfather",
    "step-mom", "step-dad", "legal guardian", "uncle", "aunt",
    "principal", "vice principal", "vice-principal", "headmaster", "headmistress",
    "dean", "superintendent", "athletic director", "dorm warden", "dorm mother",
    "sovereign", "king", "queen", "emperor", "empress", "sultan", "sultana",
    "monarch", "archduke", "duke", "duchess", "mayor", "governor", "chancellor",
    "minister", "senator", "magistrate", "judge", "high inquisitor", "grand inquisitor",
    "commander", "guildmaster", "guild master", "chief", "chief executive",
    "director", "managing partner", "ceo", "executive", "chairman", "chairwoman",
    "admiral", "colonel", "marshal", "guard captain", "captain of the guard",
    "overseer", "boss", "crime boss", "don", "shogun", "abbot",
    "high priest", "high priestess", "hierophant", "veteran",
)
_GENERAL_MILITARY_RE = re.compile(
    r"\bgeneral\b(?!\s+(?:contractor|store|storekeeper|merchant|trader|goods|practitioner|laborer|worker|citizen|staff|manager|hand|assistant|clerk|hospital|clinic|public|assembly)\b)",
    re.IGNORECASE,
)
_WARDEN_ROLE_RE = re.compile(r"(?<!-)\bwarden\b", re.IGNORECASE)

_YOUNG_ADULT_OVERRIDE_RE = re.compile(
    r"\b(?:"
    r"rookie|probationary|novice|apprentice|intern|trainee|recruit|initiate|acolyte|"
    r"junior\s+operative|junior\s+contract|"
    r"college\s+student|university\s+student|grad\s+student|graduate\s+student"
    r")\b",
    re.IGNORECASE,
)

_ADULT_ROLE_KEYWORDS = (
    # Teachers / Faculty / Campus Support
    "teacher", "faculty", "professor", "instructor", "tutor", "sensei", "educator",
    "counselor", "guidance counselor", "librarian", "coach", "school nurse", "nurse",
    "custodian", "janitor", "groundskeeper", "caretaker", "lunch lady",
    "cafeteria staff", "cafeteria worker", "security", "security guard", "campus guard",
    "school guard", "security officer", "guard", "patrol", "gatekeeper", "cook",
    # Established Professionals & Trades
    "doctor", "physician", "surgeon", "pharmacist", "therapist", "paramedic",
    "medic", "healer", "lawyer", "attorney", "accountant", "engineer", "scientist",
    "researcher", "architect", "analyst", "editor", "archivist", "curator",
    "electrician", "contractor", "plumber", "carpenter", "mechanic", "blacksmith",
    "armorer", "gunsmith", "apothecary", "tailor", "seamstress", "chef", "baker",
    "butcher", "tradesperson", "artisan", "salaryman", "exorcist", "priest",
    "priestess", "broker", "fixer", "cleaner",
    # Proprietors & Merchants
    "proprietor", "owner", "shopkeeper", "storekeeper", "innkeeper", "barkeep",
    "bartender", "merchant", "trader", "stall keeper", "stallholder", "shrine keeper", "landlord",
    "landlady", "manager", "florist", "outfitter", "quartermaster", "roaster",
    "caterer", "barber", "stylist", "steward", "concierge",
    # Folklore, Detectives, Mid-Rank Officers & Drivers
    "guardian", "sentinel", "herbalist", "alchemist", "preceptor",
    "detective", "inspector", "investigator", "sheriff", "constable", "police",
    "police officer", "cop", "patrol officer", "duty officer", "field officer",
    "operations officer", "containment officer", "supervisor", "operations supervisor",
    "team supervisor", "captain", "lieutenant", "sergeant", "handler",
    "senior handler", "senior operative", "senior specialist", "field specialist",
    "firefighter", "lifeguard", "rescuer", "bus driver", "driver", "pilot",
    "conductor", "hazmat", "conduit",
)

_NUMERIC_AGE_RE = re.compile(
    r"^(\d+)(?:\.\d+)?(?:\s*(?:yo|y\.?o\.?|years?(?:\s+old)?))?$",
    re.IGNORECASE,
)

_INFORMAL_REGISTER_TRAITS: frozenset[str] = frozenset({
    "casual",
    "laid-back",
    "laid_back",
    "laidback",
    "laid back",
    "playful",
    "warm",
    "friendly",
    "rebellious",
    "rebel",
    "blunt",
    "teasing",
    "easygoing",
    "easy-going",
    "easy_going",
    "easy going",
    "delinquent",
    "relaxed",
    "chill",
    "informal",
    "jovial",
    "irreverent",
    "mischievous",
    "cheeky",
    "bantering",
    "outgoing",
    "affable",
    "frank",
    "unpretentious",
})


def normalize_age_group(val: Any) -> str:
    """Normalizes any raw age_group string into a canonical 6-tier AgeGroup or ''."""
    return _coerce_optional_age_group(val) or ""


def _is_hs_student_heal_target(
    meta: Optional[Mapping[str, Any]],
    origin: str = "",
) -> bool:
    """True when an existing record is a High School campus_seed/student_peer eligible for young_adult -> teen healing."""
    m = meta if isinstance(meta, Mapping) else {}
    orig = str(origin or m.get("origin") or "").strip().lower()
    srt_low = str(m.get("social_role_type") or "").strip().lower()
    grade_low = str(m.get("grade") or "").strip().lower()
    role_low = str(m.get("role") or m.get("occupation") or "").strip().lower()

    if (
        srt_low in ("faculty_staff", "adult_service", "family_relative", "parent", "special_agent")
        or grade_low in ("faculty", "staff", "citizen", "adult", "operative")
        or _is_agent_tier_grade(grade_low)
        or bool(m.get("is_adult_family"))
    ):
        return False

    if (
        srt_low in ("student_peer", "peer", "contemporary", "classmate")
        or any(k in grade_low for k in _STUDENT_GRADES)
        or grade_low in ("youth peer", "student")
        or bool(m.get("is_student") or m.get("is_student_agent") or m.get("is_student_operative"))
    ):
        return True

    if orig == "campus_seed":
        if _has_keyword_word_boundary(role_low, _FACULTY_KEYWORDS + _STAFF_KEYWORDS):
            return False
        return True

    return False


def resolve_immutable_age_group(
    existing_info: Optional[Mapping[str, Any]],
    incoming_info: Optional[Mapping[str, Any]],
    *,
    existing_origin: str = "",
) -> str:
    """Preserves valid existing age_group against overwrites (sole exception: HS student young_adult -> teen heal)."""
    existing_age = (
        normalize_age_group(existing_info.get("age_group"))
        if isinstance(existing_info, Mapping)
        else ""
    )
    incoming_age = (
        normalize_age_group(incoming_info.get("age_group"))
        if isinstance(incoming_info, Mapping)
        else ""
    )
    if existing_age:
        if (
            existing_age == AGE_GROUP_YOUNG_ADULT
            and incoming_age == AGE_GROUP_TEEN
            and _is_hs_student_heal_target(existing_info, origin=existing_origin)
        ):
            return AGE_GROUP_TEEN
        return existing_age
    return incoming_age


def is_child_age_group(val: Any) -> bool:
    """True when `val` normalizes specifically to the 'child' age group."""
    return normalize_age_group(val) == AGE_GROUP_CHILD


def is_youth_age_group(val: Any) -> bool:
    """True for minor / youth demographic stages ('child' or 'teen')."""
    return normalize_age_group(val) in YOUTH_AGE_GROUPS


def is_adult_age_group(val: Any) -> bool:
    """True for adult demographic stages ('young_adult', 'adult', 'middle_aged', 'elder')."""
    return normalize_age_group(val) in ADULT_AGE_GROUPS


def to_demographic_tier(val: Any, default: DemographicTier = "adult") -> DemographicTier:
    """Collapses a 6-tier age_group into the 2-tier safety boundary ('teen' vs 'adult')."""
    norm = normalize_age_group(val)
    if norm in YOUTH_AGE_GROUPS:
        return AGE_GROUP_TEEN
    if norm in ADULT_AGE_GROUPS:
        return AGE_GROUP_ADULT
    return AGE_GROUP_TEEN if str(default or "").strip().lower() == AGE_GROUP_TEEN else AGE_GROUP_ADULT


def is_long_lived_race(race_str: Any) -> bool:
    """True if `race_str` matches a long-lived/ageless species token without substring false positives."""
    r = str(race_str or "").strip().lower()
    if not r:
        return False
    tokens = [tok for tok in re.split(r"[\s\-:/,()]+", r) if tok]
    if any(tok in LONG_LIVED_RACE_TOKENS for tok in tokens):
        return True
    r_norm = re.sub(r"[\s\-:/,()]+", "_", r).strip("_")
    return any(f"_{tok}_" in f"_{r_norm}_" for tok in LONG_LIVED_RACE_TOKENS)


def age_group_from_numeric_age(val: Any, race: str = "", *, raw_race: str = "") -> str:
    """Maps a numeric age to a 6-tier age_group; returns '' for >=60 long-lived races."""
    if val is None or isinstance(val, bool):
        return ""
    if isinstance(val, (int, float)):
        age_val = int(val)
    else:
        num_str = str(val).strip()
        if not num_str:
            return ""
        m = _NUMERIC_AGE_RE.match(num_str)
        if not m:
            return ""
        age_val = int(m.group(1))
    if age_val <= 0:
        return ""
    if age_val <= 12:
        return AGE_GROUP_CHILD
    if age_val <= 19:
        return AGE_GROUP_TEEN
    if age_val <= 29:
        return AGE_GROUP_YOUNG_ADULT
    if age_val <= 39:
        return AGE_GROUP_ADULT
    if age_val <= 59:
        return AGE_GROUP_MIDDLE_AGED
    if is_long_lived_race(race) or (bool(raw_race) and is_long_lived_race(raw_race)):
        return ""
    return AGE_GROUP_ELDER


def _is_agent_tier_grade(grade_low: str) -> bool:
    """True for adult Special Agent rank grades ("Tier 2 (Junior Operative)", "Operative")."""
    g = str(grade_low or "").strip().lower()
    return g.startswith("tier ") or g == "operative"


def is_school_scenario(scen_key: str = "") -> bool:
    """Checks whether the scenario key belongs to high school or academy settings."""
    try:
        from content import scenario_data
        return scenario_data.has_school_campus_mechanics(scen_key)
    except Exception:
        scen_low = str(scen_key or "").strip().lower()
        return any(k in scen_low for k in ("school", "academy", "high_school"))


def _is_anomalous_high_scenario(scen_key: str = "") -> bool:
    low = str(scen_key or "").strip().lower()
    if not low:
        return False
    try:
        from content import scenario_data
        return bool(scenario_data.is_anomalous_high_school_scenario(low))
    except Exception:
        return "anomalous_high_school" in low


def _extract_agent_tier_int(agent_tier: Any, grade_low: str) -> int:
    if isinstance(agent_tier, (int, float)) and not isinstance(agent_tier, bool):
        t = int(agent_tier)
        if t > 0:
            return t
    elif isinstance(agent_tier, str) and agent_tier.strip():
        m = re.search(r"(\d+)", agent_tier)
        if m:
            return int(m.group(1))
    if _is_agent_tier_grade(grade_low):
        m_grade = re.search(r"tier\s*(\d+)", grade_low)
        if m_grade:
            return int(m_grade.group(1))
    return 0


def _has_keyword_word_boundary(text: str, keywords: tuple[str, ...]) -> bool:
    if not text:
        return False
    for kw in keywords:
        if re.search(rf"\b{re.escape(kw)}\b", text):
            return True
    return False


def _derive_adult_age_group(
    r_clean: str,
    g_clean: str,
    srt_clean: str,
    is_family: bool,
    eff_tier: int,
    is_sovereign: bool,
    is_royal_heir: bool,
) -> AgeGroup:
    if _ELDER_WORD_RE.search(r_clean) or _has_keyword_word_boundary(r_clean, _ELDER_ROLE_KEYWORDS):
        return AGE_GROUP_ELDER

    if is_royal_heir and not is_sovereign:
        return AGE_GROUP_YOUNG_ADULT

    if (
        is_sovereign
        or eff_tier >= 4
        or is_family
        or srt_clean in ("family_relative", "parent")
    ):
        return AGE_GROUP_MIDDLE_AGED

    if eff_tier in (1, 2) or (r_clean and _YOUNG_ADULT_OVERRIDE_RE.search(r_clean)):
        return AGE_GROUP_YOUNG_ADULT

    if (
        _GENERAL_MILITARY_RE.search(r_clean)
        or _WARDEN_ROLE_RE.search(r_clean)
        or _has_keyword_word_boundary(r_clean, _MIDDLE_AGED_ROLE_KEYWORDS)
    ):
        return AGE_GROUP_MIDDLE_AGED

    if (
        eff_tier == 3
        or srt_clean == "faculty_staff"
        or g_clean in ("faculty", "staff")
        or _has_keyword_word_boundary(r_clean, _ADULT_ROLE_KEYWORDS)
    ):
        return AGE_GROUP_ADULT

    return AGE_GROUP_YOUNG_ADULT


def derive_age_group(
    grade: str = "",
    role: str = "",
    social_role_type: str = "",
    scen_key: str = "high_school",
    is_family: bool = False,
    agent_tier: int = 0,
    is_sovereign: bool = False,
    is_royal_heir: bool = False,
) -> AgeGroup:
    """
    Deterministically derives a canonical 6-tier AgeGroup from role, grade, social_role_type,
    scenario, and rank/royalty cues.
    - School scenarios default campus students/peers to 'teen' and non-school adults to
      role-aware adult tiers ('young_adult' baseline; 'adult' for faculty/professionals/Tier 3;
      'middle_aged' for parents/principals/commanders/sovereigns/Tier 4-5; 'elder' for retirees/elders/sages).
    - Explicit child cues resolve to 'child'.
    """
    srt_clean = str(social_role_type or "").lower().strip()
    g_clean = str(grade or "").lower().strip()
    r_clean = str(role or "").lower().strip()
    eff_tier = _extract_agent_tier_int(agent_tier, g_clean)
    has_explicit_hs_grade = (
        not _is_agent_tier_grade(g_clean)
        and any(k in g_clean or f"grade {9 + idx}" in g_clean for idx, k in enumerate(_STUDENT_GRADES))
    )

    # 1. Explicit child cues (unless entity holds an explicit high-school grade)
    if not has_explicit_hs_grade and not is_family and (
        g_clean in ("child", "kid", "elementary", "kindergarten")
        or (r_clean and _CHILD_ROLE_RE.search(r_clean))
    ):
        return AGE_GROUP_CHILD

    # 2. Explicit social_role_type
    if srt_clean in ("student_peer", "peer", "contemporary", "classmate"):
        return AGE_GROUP_TEEN
    if srt_clean in ("faculty_staff", "adult_service", "family_relative", "parent", "special_agent", "folklore_villager"):
        # Adult agent ranks like "Tier 2 (Junior Operative)" contain "junior"/"senior" but are NOT student grades.
        if srt_clean == "special_agent" and not _is_agent_tier_grade(g_clean) and (
            has_explicit_hs_grade or g_clean in ("youth peer", "student")
        ):
            return AGE_GROUP_TEEN
        return _derive_adult_age_group(r_clean, g_clean, srt_clean, is_family, eff_tier, is_sovereign, is_royal_heir)

    # 3. Explicit adult grades / agent tier / sovereign / royal_heir / family
    if (
        g_clean in ("faculty", "staff", "citizen", "adult", "operative")
        or _is_agent_tier_grade(g_clean)
        or eff_tier > 0
        or is_sovereign
        or is_royal_heir
        or is_family
    ):
        return _derive_adult_age_group(r_clean, g_clean, srt_clean, is_family, eff_tier, is_sovereign, is_royal_heir)

    # 4. Explicit student grades
    if has_explicit_hs_grade or g_clean in ("youth peer", "student", "teen", "teenager"):
        return AGE_GROUP_TEEN

    # 5. Student role exceptions (guarding non-teen phrases like "College Student" or "Former Student")
    if r_clean and not any(phrase in r_clean for phrase in _NON_TEEN_STUDENT_PHRASES):
        if any(k in r_clean for k in _STUDENT_ROLE_EXCEPTIONS):
            return AGE_GROUP_TEEN

    # 6. Check adult role categories with word boundaries
    all_adult = (
        _FACULTY_KEYWORDS
        + _STAFF_KEYWORDS
        + _ADULT_FAMILY_KEYWORDS
        + _ADULT_SERVICE_KEYWORDS
        + _ELDER_ROLE_KEYWORDS
        + _MIDDLE_AGED_ROLE_KEYWORDS
        + _ADULT_ROLE_KEYWORDS
    )
    if (
        _ELDER_WORD_RE.search(r_clean)
        or _GENERAL_MILITARY_RE.search(r_clean)
        or _WARDEN_ROLE_RE.search(r_clean)
        or _has_keyword_word_boundary(r_clean, all_adult)
        or (r_clean and _YOUNG_ADULT_OVERRIDE_RE.search(r_clean))
    ):
        return _derive_adult_age_group(r_clean, g_clean, srt_clean, is_family, eff_tier, is_sovereign, is_royal_heir)

    # 7. Scenario fallback
    if is_school_scenario(scen_key):
        return AGE_GROUP_TEEN
    return _derive_adult_age_group(r_clean, g_clean, srt_clean, is_family, eff_tier, is_sovereign, is_royal_heir)


def resolve_record_age_group(
    record: Optional[Mapping[str, Any]],
    *,
    scen_key: str = "",
    raw_race: str = "",
    default_derive: bool = True,
) -> str:
    """Resolves canonical 6-tier age_group using explicit -> numeric age -> optional role derivation."""
    if not isinstance(record, Mapping):
        return ""
    binfo = record.get("basic_info") if isinstance(record.get("basic_info"), Mapping) else {}
    app = record.get("appearance") if isinstance(record.get("appearance"), Mapping) else {}
    binfo_app = binfo.get("appearance") if isinstance(binfo.get("appearance"), Mapping) else {}

    for cand in (
        record.get("age_group"),
        app.get("age_group"),
        binfo.get("age_group"),
        binfo_app.get("age_group"),
    ):
        norm = normalize_age_group(cand)
        if norm:
            return norm

    race_val = str(record.get("race") or binfo.get("race") or "")
    for a_cand in (record.get("age"), binfo.get("age")):
        if a_cand not in (None, "", "None", "Unknown"):
            inferred = age_group_from_numeric_age(a_cand, race=race_val, raw_race=raw_race)
            if inferred:
                return inferred

    if not default_derive:
        return ""

    role_val = str(record.get("role") or record.get("occupation") or binfo.get("role") or binfo.get("occupation") or "")
    grade_val = str(record.get("grade") or binfo.get("grade") or "")
    srt_val = str(record.get("social_role_type") or binfo.get("social_role_type") or "")
    eff_scen = str(scen_key or record.get("scenario") or record.get("_scenario") or binfo.get("scenario") or "")
    is_fam = bool(record.get("is_adult_family") or binfo.get("is_adult_family"))
    eff_tier = _extract_agent_tier_int(record.get("agent_tier") or binfo.get("agent_tier"), grade_val.lower())
    is_sov = bool(record.get("is_sovereign") or binfo.get("is_sovereign"))
    is_heir = bool(record.get("is_royal_heir") or binfo.get("is_royal_heir"))
    if not (role_val or grade_val or srt_val or is_fam or eff_tier or is_sov or is_heir or eff_scen):
        return ""
    return derive_age_group(
        grade=grade_val,
        role=role_val,
        social_role_type=srt_val,
        scen_key=eff_scen,
        is_family=is_fam,
        agent_tier=eff_tier,
        is_sovereign=is_sov,
        is_royal_heir=is_heir,
    )


def is_child_record(
    record: Optional[Mapping[str, Any]],
    *,
    scen_key: str = "",
    raw_race: str = "",
) -> bool:
    """True when an NPC/contact/profile dict resolves to the 'child' life stage."""
    return is_child_age_group(resolve_record_age_group(record, scen_key=scen_key, raw_race=raw_race))


def normalize_standing(role: str = "", grade: str = "", scen_key: str = "high_school") -> str:
    """
    Deterministically resolves the mutually exclusive academic / institutional standing.
    Returns: 'Freshman' | 'Sophomore' | 'Junior' | 'Senior' | 'Faculty' | 'Staff' | 'Citizen' | 'Youth Peer' | ''
    """
    g_low = str(grade or "").strip().lower()
    # Agent ranks must win before student-grade substring matching:
    # "Tier 2 (Junior Operative)" is an adult rank, not the "Junior" school grade.
    if _is_agent_tier_grade(g_low):
        return str(grade).strip() or "Operative"
    for k, v in _STUDENT_GRADES.items():
        if k in g_low or f"grade {9 + list(_STUDENT_GRADES.keys()).index(k)}" in g_low:
            return v
    if "youth peer" in g_low:
        return "Youth Peer"

    if not is_school_scenario(scen_key):
        return ""

    r_low = str(role or "").strip().lower()

    # Guard against town roles like "staff writer"
    if any(re.search(rf"\b{re.escape(w)}\b", r_low) for w in _STAFF_KEYWORDS) and "writer" not in r_low and "reporter" not in r_low:
        return "Staff"
    if any(re.search(rf"\b{re.escape(w)}\b", r_low) for w in _FACULTY_KEYWORDS):
        return "Faculty"
    if any(k in r_low for k in ("student", "classmate", "peer", "delinquent", "cyclist", "otaku", "slacker", "cheerleader")):
        return "Sophomore" if "high_school" in scen_key else "Student"

    if "faculty" in g_low:
        return "Faculty"
    if "staff" in g_low:
        return "Staff"
    if "citizen" in g_low:
        return "Citizen"

    return "Citizen"


def normalize_social_role_type(
    role: str = "",
    grade: str = "",
    social_role_type: str = "",
    scen_key: str = "high_school",
    is_family: bool = False,
) -> str:
    """Normalizes the relational engine social_role_type."""
    if social_role_type and str(social_role_type).strip():
        return str(social_role_type).strip().lower()
    if is_family:
        return "family_relative"

    age_grp = derive_age_group(grade=grade, role=role, scen_key=scen_key)
    if age_grp == AGE_GROUP_CHILD:
        return "general"
    if age_grp == AGE_GROUP_TEEN:
        return "student_peer"

    standing = normalize_standing(role=role, grade=grade, scen_key=scen_key)
    if standing in ("Faculty", "Staff"):
        return "faculty_staff"
    return "adult_service"


def is_anomalous_high_school_contact_eligible(
    player_age_group: str,
    npc_age_group: str,
    npc_is_special_agent: bool,
    is_household_family: bool = False,
    npc_is_folklore_villager: bool = False,
) -> bool:
    """
    2x2 Contact Eligibility Matrix for `anomalous_high_school` and its variants:
    - Adult Special Agent PC (`to_demographic_tier(player_age_group) == "adult"`):
      Can have unrestricted contact with Adult characters (Special Agent or Civilian)
      and Teen/Student Special Agents ONLY. Cannot add Civilian Teen/Students.
    - Teen/Student Special Agent PC (`to_demographic_tier(player_age_group) == "teen"`):
      Can have unrestricted contact with Teen/Student characters (Special Agent or Civilian),
      Adult Special Agents, and Household Family members ONLY. Cannot add non-family Adult Civilians.
    - Folklore Enclave Villagers (Orang Bunian & Kitsune): Exempt as ageless folklore allies/romanceables.
    """
    if npc_is_folklore_villager:
        return True
    p_tier = to_demographic_tier(player_age_group, default=AGE_GROUP_TEEN)
    if is_household_family and p_tier == AGE_GROUP_TEEN:
        return True
    if is_child_age_group(npc_age_group):
        return False
    n_tier = to_demographic_tier(npc_age_group, default=AGE_GROUP_ADULT)
    if p_tier == AGE_GROUP_ADULT:
        return (n_tier == AGE_GROUP_ADULT) or bool(npc_is_special_agent)
    # Default: teen/student special agent player character
    return (n_tier == AGE_GROUP_TEEN) or bool(npc_is_special_agent)


def is_contact_eligible_demographic(
    age_group: str = "",
    social_role_type: str = "",
    scen_key: str = "high_school",
    is_family: bool = False,
    player_age_group: str = "",
    npc_is_special_agent: bool = False,
    npc_is_folklore_villager: bool = False,
) -> bool:
    """
    True if the NPC demographic is eligible for personal contacts directory and affinity meters.
    In High School scenarios:
    - Teens (students/peers) ARE eligible.
    - Adults (faculty/staff/townspeople) ARE NOT eligible (story-only in lorebook).
    - Exception: Household parents / adult family members ARE eligible for family curfew/allowance SMS.
    In Anomalous High School scenarios:
    - Uses the 2x2 `is_anomalous_high_school_contact_eligible` matrix based on `player_age_group`
      ("adult" vs "teen") and `npc_is_special_agent` (plus `npc_is_folklore_villager`).
    In non-school scenarios: Adults and all canonical characters are eligible.
    """
    if npc_is_folklore_villager or str(social_role_type).strip().lower() == "folklore_villager":
        return True
    if not is_school_scenario(scen_key):
        return True

    fam_flag = bool(is_family or str(social_role_type).lower() in ("family_relative", "parent"))
    clean_srt = str(social_role_type or "").strip().lower()
    norm_age = normalize_age_group(age_group)
    if not norm_age:
        if clean_srt in ("faculty_staff", "adult_service", "special_agent"):
            norm_age = AGE_GROUP_ADULT
        else:
            norm_age = AGE_GROUP_TEEN

    if _is_anomalous_high_scenario(scen_key):
        return is_anomalous_high_school_contact_eligible(
            player_age_group=player_age_group or AGE_GROUP_TEEN,
            npc_age_group=norm_age,
            npc_is_special_agent=bool(npc_is_special_agent or clean_srt == "special_agent"),
            is_household_family=fam_flag,
        )

    if fam_flag:
        return True
    if is_child_age_group(norm_age):
        return False

    tier = to_demographic_tier(norm_age, default=AGE_GROUP_TEEN)
    if tier == AGE_GROUP_ADULT:
        return False
    if tier == AGE_GROUP_TEEN:
        return True

    if clean_srt in ("faculty_staff", "adult_service"):
        return False
    return True


def npc_is_folklore_villager(entity: Any) -> bool:
    """Returns True if `entity` (contact/NPC dict) is an Orang Bunian or Kitsune folklore villager."""
    if not isinstance(entity, dict):
        return False
    if entity.get("is_folklore_villager"):
        return True
    basic = entity.get("basic_info") if isinstance(entity.get("basic_info"), dict) else {}
    if basic.get("is_folklore_villager") or basic.get("folklore_village"):
        return True
    srt = str(entity.get("social_role_type") or basic.get("social_role_type") or "").strip().lower()
    if srt == "folklore_villager":
        return True
    race_low = str(entity.get("race") or basic.get("race") or "").strip().lower()
    return race_low in ("orang_bunian", "kitsune:humanoid", "kitsune:myobu_fox", "kitsune")


def is_merchant_character(entity: Dict[str, Any]) -> bool:
    """Centralized check for merchant characters to eliminate frontend regex sniffing."""
    if not isinstance(entity, dict):
        return False
    if entity.get("is_merchant"):
        return True
    basic = entity.get("basic_info") if isinstance(entity.get("basic_info"), dict) else {}
    if basic.get("is_merchant"):
        return True
    r = str(entity.get("role") or basic.get("role") or basic.get("occupation") or "").lower()
    return bool(re.search(r"\b(merchant|shopkeeper|vendor|apothecary|peddler|trader|storekeeper|clerk)\b", r))


def is_student_character(
    entity: Dict[str, Any] | str,
    role: str = "",
    grade: str = "",
    scen_key: str = "high_school",
) -> bool:
    """Returns True if the character is an enrolled high school student peer."""
    if isinstance(entity, str):
        g = grade or entity
        r = role
    elif isinstance(entity, dict):
        basic = entity.get("basic_info") if isinstance(entity.get("basic_info"), dict) else {}
        r = str(entity.get("role") or basic.get("role") or basic.get("occupation") or role).strip()
        g = str(entity.get("grade") or basic.get("grade") or grade).strip()
    else:
        return False
    standing = normalize_standing(role=r, grade=g, scen_key=scen_key)
    return standing in _STUDENT_GRADES.values()


def resolve_character_badges(
    entity: Dict[str, Any],
    scen_key: str = "high_school",
    party_names: Optional[set[str]] = None,
    is_contact: bool = False,
    is_blocked: bool = False,
) -> CharacterBadges:
    """Full deterministic projection from entity attributes to typed CharacterBadges."""
    basic = entity.get("basic_info") if isinstance(entity.get("basic_info"), dict) else {}
    raw_role = str(entity.get("role") or basic.get("role") or basic.get("occupation") or "").strip()
    raw_grade = str(entity.get("grade") or basic.get("grade") or "").strip()
    raw_club = str(entity.get("club") or basic.get("club") or "").strip()
    raw_clique = str(entity.get("clique") or basic.get("clique") or "").strip()
    raw_srt = str(entity.get("social_role_type") or basic.get("social_role_type") or "").strip()
    raw_origin = str(entity.get("origin") or basic.get("origin") or "").strip().lower()
    raw_agent_tier = entity.get("agent_tier") if entity.get("agent_tier") is not None else (basic.get("agent_tier") or 0)
    raw_is_sovereign = bool(entity.get("is_sovereign") or basic.get("is_sovereign"))
    raw_is_royal_heir = bool(entity.get("is_royal_heir") or basic.get("is_royal_heir"))
    name = str(entity.get("name") or "").strip()
    is_fam = bool(
        entity.get("is_adult_family")
        or basic.get("is_adult_family")
        or entity.get("household_role") in ("father", "mother", "guardian")
    )

    standing = normalize_standing(raw_role, raw_grade, scen_key=scen_key)
    is_stu = standing in _STUDENT_GRADES.values()
    is_fac = standing == "Faculty"
    is_stf = standing == "Staff"
    is_ctz = standing == "Citizen"

    explicit_age = normalize_age_group(entity.get("age_group") or basic.get("age_group"))
    if explicit_age:
        is_legacy_hs_student = bool(
            explicit_age == AGE_GROUP_YOUNG_ADULT
            and is_school_scenario(scen_key)
            and (
                is_stu
                or standing == "Youth Peer"
                or bool(
                    entity.get("is_student")
                    or basic.get("is_student")
                    or entity.get("is_student_agent")
                    or basic.get("is_student_agent")
                    or entity.get("is_student_operative")
                    or basic.get("is_student_operative")
                )
                or raw_srt.lower() in ("student_peer", "peer", "contemporary", "classmate")
                or (
                    raw_origin == "campus_seed"
                    and standing not in ("Faculty", "Staff", "Citizen")
                    and raw_srt.lower() not in ("faculty_staff", "adult_service", "family_relative", "parent")
                )
            )
        )
        age_grp: AgeGroup = AGE_GROUP_TEEN if is_legacy_hs_student else explicit_age  # type: ignore[assignment]
    else:
        age_grp = derive_age_group(
            grade=raw_grade,
            role=raw_role,
            social_role_type=raw_srt,
            scen_key=scen_key,
            is_family=is_fam,
            agent_tier=raw_agent_tier,
            is_sovereign=raw_is_sovereign,
            is_royal_heir=raw_is_royal_heir,
        )

    is_merch = is_merchant_character(entity)
    is_spec = bool(basic.get("is_special_agent") or entity.get("is_special_agent") or basic.get("anomalous_npc_tag") == "special_agent")
    in_pty = bool(party_names and name.lower() in party_names)

    # Only enrolled school students belong to school clubs; regular adults, citizens, and staff never have clubs.
    club = raw_club if (is_stu and raw_club.lower() not in ("", "none", "unaffiliated", "general")) else ""
    clique = raw_clique if raw_clique.lower() not in ("", "none", "unaffiliated") else ""

    # Visual badge pills in strict precedence order
    badge_list: List[str] = []
    if standing:
        badge_list.append(standing)
    if club:
        badge_list.append(f"Club: {club}")
    if is_merch:
        badge_list.append("Merchant")
    if is_spec:
        badge_list.append("Special Agent")
    if in_pty:
        badge_list.append("In Party")
    if is_blocked:
        badge_list.append("Blocked")

    return CharacterBadges(
        standing=standing,
        primary_role=raw_role or standing,
        club=club,
        clique=clique,
        badges=badge_list,
        age_group=age_grp,
        is_student=is_stu,
        is_faculty=is_fac,
        is_staff=is_stf,
        is_citizen=is_ctz,
        is_merchant=is_merch,
        is_special_agent=is_spec,
        is_contact=is_contact,
        is_in_party=in_pty,
        is_blocked=is_blocked,
    )


def _add_trait_token_variants(tokens: set[str], raw: str) -> None:
    tokens.add(raw)
    tokens.add(raw.replace("-", "_").replace(" ", "_"))
    tokens.add(raw.replace("_", "-").replace(" ", "-"))
    tokens.add(raw.replace("-", " ").replace("_", " "))


def _extract_trait_tokens(traits: Optional[List[Any]]) -> set[str]:
    if not traits:
        return set()
    items = [t.strip() for t in traits.split(",")] if isinstance(traits, str) else list(traits)
    tokens: set[str] = set()
    for item in items:
        if not item:
            continue
        raw_t = item.get("name") if isinstance(item, dict) else item
        t_low = str(raw_t or "").strip().lower()
        if not t_low:
            continue
        _add_trait_token_variants(tokens, t_low)
        words = re.findall(r"[a-z]+(?:[-_][a-z]+)*", t_low)
        for idx, word in enumerate(words):
            _add_trait_token_variants(tokens, word)
            if idx + 1 < len(words):
                _add_trait_token_variants(tokens, f"{word} {words[idx + 1]}")
    return tokens


def _has_informal_register_trait(traits: Optional[List[Any]]) -> bool:
    tokens = _extract_trait_tokens(traits)
    return bool(tokens and (tokens & _INFORMAL_REGISTER_TRAITS))


def get_dialogue_register(
    speaker_age_group: str,
    listener_age_group: str,
    scen_key: str = "",
    is_special_agent_pair: bool = False,
    affinity: int = 0,
    track: str = "platonic",
    speaker_traits: Optional[List[Any]] = None,
    listener_traits: Optional[List[Any]] = None,
) -> str:
    """Determines conversational register: 'formal', 'casual', 'instructive', or 'neutral'."""
    s_norm = normalize_age_group(speaker_age_group)
    l_norm = normalize_age_group(listener_age_group)
    s_tier = to_demographic_tier(s_norm, default=AGE_GROUP_ADULT) if s_norm else ""
    l_tier = to_demographic_tier(l_norm, default=AGE_GROUP_ADULT) if l_norm else ""

    if _is_anomalous_high_scenario(scen_key) and is_special_agent_pair:
        is_mixed_teen_adult = (
            (s_norm == AGE_GROUP_TEEN and l_tier == AGE_GROUP_ADULT)
            or (s_tier == AGE_GROUP_ADULT and l_norm == AGE_GROUP_TEEN)
        )
        if is_mixed_teen_adult:
            try:
                aff_val = int(affinity or 0)
            except (TypeError, ValueError):
                aff_val = 0
            if (
                aff_val >= 100
                or str(track or "").strip().lower() == "romantic"
                or _has_informal_register_trait(speaker_traits)
                or _has_informal_register_trait(listener_traits)
            ):
                return "casual"

    if s_tier == AGE_GROUP_TEEN and l_tier == AGE_GROUP_ADULT:
        return "formal"
    if s_tier == AGE_GROUP_TEEN and l_tier == AGE_GROUP_TEEN:
        return "casual"
    if s_tier == AGE_GROUP_ADULT and l_tier == AGE_GROUP_TEEN:
        return "instructive"
    return "neutral"


_LOCALIZED_HONORIFICS = {
    "en": "formal titles (Mr., Ms., Mrs., Sir, Coach, Dr., Sensei)",
    "ms": "panggilan hormat (Cikgu, Encik, Puan, Tuan)",
    "pl": "zwrotów grzecznościowych (Pan, Pani, Panie Profesorze)",
    "zh": "尊称（老师、先生、女士、教练）",
    "de": "Höflichkeitsformen und Titel (Herr, Frau, Herr/Frau Professor)",
}


def format_dialogue_register_directive(
    speaker_name: str,
    listener_name: str,
    register: str,
    listener_role: str = "",
    language: str = "en",
    speaker_traits: Optional[List[Any]] = None,
    listener_traits: Optional[List[Any]] = None,
    scen_key: str = "",
    is_special_agent_pair: bool = False,
    affinity: int = 0,
    track: str = "platonic",
) -> str:
    """Generates a localized LLM prompt directive enforcing conversational tone and honorifics."""
    lang_key = str(language or "en").lower().split("-")[0]
    hon_hint = _LOCALIZED_HONORIFICS.get(lang_key, _LOCALIZED_HONORIFICS["en"])

    if register == "formal":
        title_hint = f" ({listener_role})" if listener_role else ""
        delinquent_clause = ""
        if speaker_traits:
            t_names = _extract_trait_tokens(speaker_traits)
            if t_names & {"rebel", "delinquent", "insolent", "defiant", "hot-headed", "hot_headed"}:
                delinquent_clause = (
                    f" (Note: {speaker_name} has rebellious traits and may speak with insolence or grudging curtness, "
                    f"which {listener_name} will sternly reprimand as an authority figure.)"
                )

        return (
            f"DIALOGUE REGISTER DIRECTIVE (Formal / Respectful):\n"
            f"- {speaker_name} is a student speaking with an adult authority figure: {listener_name}{title_hint}.\n"
            f"- MUST use respectful honorifics ({hon_hint}) and polite, deferential syntax.{delinquent_clause}\n"
            f"- STRICTLY FORBIDDEN: Do NOT use casual teenage slang, irreverent banter, or intimate teasing toward {listener_name}."
        )

    if register == "casual":
        if is_special_agent_pair:
            return (
                f"DIALOGUE REGISTER DIRECTIVE (Casual / Field Partners):\n"
                f"- {speaker_name} and {listener_name} are close Special Agent field partners on relaxed, familiar terms.\n"
                f"- Use natural first-name address, relaxed contractions, warm camaraderie, and easy banter without stiff classroom honorifics."
            )
        return (
            f"DIALOGUE REGISTER DIRECTIVE (Casual / Peer):\n"
            f"- {speaker_name} and {listener_name} are peer students.\n"
            f"- Use contemporary youth dialogue, informal contractions, authentic peer banter, and first names."
        )

    if register == "instructive":
        return (
            f"DIALOGUE REGISTER DIRECTIVE (Authoritative Mentor):\n"
            f"- {speaker_name} is an adult addressing student {listener_name} with professional guidance, mentorship, or pastoral authority."
        )

    return ""
