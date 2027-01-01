from __future__ import annotations
"""
Modular Genealogy & Social Relations Engine for Hikayat.

Implements:
- Reverse-genealogy & genetic phenotype inheritance (working backward from child).
- Interracial genetics:
  * Human + Beastfolk: 1/3 Human, 1/3 Half-Beast, 1/3 Beastfolk with strict species locking.
  * Other Interracial crosses: 50/50 split between parent races.
- Strict surname and phenotypic color/features inheritance across immediate family.
- Decoupled relationship status (current partner, secret affairs, exes) independent of virginity.
- Friends & Rivals social graph.
- Strict 3-tier progressive information disclosure.
"""
import hashlib
import json
import logging
import re
from typing import Dict, Any, List, Optional, Tuple

logger = logging.getLogger(__name__)
_NEE_SUFFIX_RE = re.compile(r"\s*\((?:née|nee)\s+[^)]*\)", re.IGNORECASE)

from content import namegen
from mechanics.characters.persona.core import is_female_gender, is_male_gender
from mechanics.characters.races import (
    normalize_race,
)
from mechanics.characters.rosters.roster_tags import (
    AGE_GROUP_CHILD,
    AGE_GROUP_ELDER,
    AGE_GROUP_MIDDLE_AGED,
    AGE_GROUP_TEEN,
    AGE_GROUP_YOUNG_ADULT,
    PLAYER_ADULT_AGE_GROUPS,
    age_group_from_numeric_age,
    derive_age_group,
    is_school_scenario,
    is_student_age_group,
    normalize_age_group,
)

_ADULT_SIBLING_LADDER = PLAYER_ADULT_AGE_GROUPS


def _resolve_subject_age_group(contact: dict | None = None, scenario: str = "fantasy") -> str:
    """Resolves a household subject's 6-tier age_group from contact fields or role context."""
    c = contact if isinstance(contact, dict) else {}
    basic = c.get("basic_info") if isinstance(c.get("basic_info"), dict) else {}
    app = c.get("appearance") if isinstance(c.get("appearance"), dict) else {}
    explicit = normalize_age_group(c.get("age_group") or app.get("age_group") or basic.get("age_group"))
    if explicit:
        return explicit
    numeric_age = age_group_from_numeric_age(
        basic.get("age") or app.get("age") or "",
        race=str(c.get("race") or ""),
    )
    if numeric_age:
        return numeric_age
    derived = derive_age_group(
        role=str(basic.get("role") or c.get("role") or ""),
        grade=str(basic.get("grade") or ""),
        scen_key=str(scenario or "fantasy"),
    )
    if derived:
        return derived
    return AGE_GROUP_TEEN if is_school_scenario(scenario) else AGE_GROUP_YOUNG_ADULT


def _scale_parent_age_group(child_age_group: str = "", scenario: str = "fantasy") -> str:
    """Scales parent age_group based on subject age: child/teen/young_adult -> middle_aged; adult+ -> elder."""
    norm = normalize_age_group(child_age_group)
    if not norm:
        norm = AGE_GROUP_TEEN if is_school_scenario(scenario) else AGE_GROUP_YOUNG_ADULT
    if norm in (AGE_GROUP_CHILD, AGE_GROUP_TEEN, AGE_GROUP_YOUNG_ADULT):
        return AGE_GROUP_MIDDLE_AGED
    return AGE_GROUP_ELDER


def _scale_sibling_age_group(
    child_age_group: str = "",
    scenario: str = "fantasy",
    sib_grade: str = "",
    is_older: bool = False,
    prefer_shift: bool = False,
) -> str:
    """Scales sibling age_group for school grades or <=1 adjacent adult bracket."""
    if is_school_scenario(scenario):
        g_low = str(sib_grade or "").strip().lower()
        if g_low in ("middle schooler", "freshman", "sophomore", "junior", "senior"):
            return AGE_GROUP_TEEN
        if "college" in g_low or "university" in g_low or "alumnus" in g_low:
            return AGE_GROUP_YOUNG_ADULT
    subj = normalize_age_group(child_age_group) or (
        AGE_GROUP_TEEN if is_school_scenario(scenario) else AGE_GROUP_YOUNG_ADULT
    )
    if subj in _ADULT_SIBLING_LADDER:
        idx = _ADULT_SIBLING_LADDER.index(subj)
        if not prefer_shift:
            return subj
        step = 1 if is_older else -1
        return _ADULT_SIBLING_LADDER[max(0, min(len(_ADULT_SIBLING_LADDER) - 1, idx + step))]
    if subj == AGE_GROUP_CHILD:
        return AGE_GROUP_TEEN if (is_older and prefer_shift) else AGE_GROUP_CHILD
    if subj == AGE_GROUP_TEEN:
        if is_older and prefer_shift:
            return AGE_GROUP_YOUNG_ADULT
        if (not is_older) and prefer_shift and not is_school_scenario(scenario):
            return AGE_GROUP_CHILD
        return AGE_GROUP_TEEN
    return AGE_GROUP_YOUNG_ADULT


def _strip_nee_suffix(name: str) -> str:
    """Strips '(née ...)' / '(nee ...)' maiden-name annotations for canonical full-name comparisons."""
    return _NEE_SUFFIX_RE.sub("", str(name or "")).strip()


def resolve_all_player_names(session_id: int) -> set[str]:
    """Returns lowercase full names of all player characters associated with a session."""
    names: set[str] = set()
    if not session_id:
        return names
    try:
        import db
        with db.get_conn() as conn:
            rows = conn.execute(
                """SELECT c.name FROM characters c
                   JOIN sessions s ON (
                       s.character_id = c.id
                       OR c.active_session_id = s.id
                       OR (s.character_id IS NULL AND c.user_id = s.host_user_id AND c.is_active = 1)
                   )
                   WHERE s.id = ?""",
                (session_id,),
            ).fetchall()
            for r in rows:
                if r["name"]:
                    names.add(str(r["name"]).strip().lower())
    except Exception:
        pass
    return names


def resolve_player_character_name(contact: dict, session_id: int = 0) -> str:
    """Attempts to find the player character's name associated with this contact (SQLite authoritative first)."""
    char_id = contact.get("character_id", 0)
    sess_id = session_id or contact.get("session_id", 0)
    try:
        import db
        if char_id:
            char = db.get_character_by_id(char_id)
            if char and char.get("name"):
                return char["name"]
        if sess_id:
            with db.get_conn() as conn:
                row_sess = conn.execute(
                    """SELECT c.name FROM characters c
                       JOIN sessions s ON (
                           s.character_id = c.id
                           OR c.active_session_id = s.id
                           OR (s.character_id IS NULL AND c.user_id = s.host_user_id AND c.is_active = 1)
                       )
                       WHERE s.id = ?
                       ORDER BY CASE WHEN s.character_id = c.id THEN 0 WHEN c.active_session_id = s.id THEN 1 ELSE 2 END
                       LIMIT 1""",
                    (sess_id,),
                ).fetchone()
                if row_sess and row_sess["name"]:
                    return row_sess["name"]
    except Exception:
        pass

    # Offline fallback only when no DB session character exists
    mems = contact.get("intimate_memories") or []
    if isinstance(mems, str):
        try:
            mems = json.loads(mems)
        except Exception:
            mems = [mems]

    for m in mems:
        m_str = str(m)
        match = re.search(r"(?:with|on|for|from|to|accepted)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)'s?\s+(?:request|bedroom|intimacy|kiss|night|first taste)", m_str)
        if match:
            cand = match.group(1).strip()
            if cand.lower() not in ("her", "his", "their", "the", "a", "an"):
                return cand

    return "Player"


def extract_species_from_race(race: str) -> str:
    """Extracts the base animal species (e.g. 'fox', 'cat', 'wolf', 'rabbit')
    from beastfolk or half-beast race strings. Returns '' if not beastfolk/hybrid."""
    if not race:
        return ""
    r = str(race).strip().lower().replace("-", " ").replace("_", " ")
    if ":" in r:
        return r.split(":")[-1].strip().replace(" ", "_")
    from game_engine.text.matching import find_keyword_match
    species_list = [
        "fennec_fox", "fennec fox", "fennec", "cheetah", "tiger", "lion", "mouse", "rat",
        "rabbit", "bunny", "cat", "wolf", "fox", "bear", "bird", "reptile"
    ]
    res = find_keyword_match(r, species_list)
    if res.matched:
        matched = res.matched_term.lower().replace(" ", "_")
        if matched in ("fennec_fox", "fennec"):
            return "fennec"
        if matched in ("rabbit", "bunny"):
            return "rabbit"
        if matched in ("mouse", "rat"):
            return "mouse"
        return matched
    from mechanics.characters.races import resolve_animal_family_species
    fam_sp = resolve_animal_family_species(r)
    if fam_sp:
        return fam_sp
    return ""


def extract_surname_and_firstname(name: str) -> Tuple[str, str]:
    """Splits full name into (first_name, surname) respecting East Asian surname-first,
    Malay patronymics, and gender-inflected surnames.
    e.g. 'Sofia Anderson' -> ('Sofia', 'Anderson')
    'Zhang Wei' -> ('Wei', 'Zhang')
    'Danial bin Ismail' -> ('Danial', 'Ismail')
    'Zuzanna Kowalska' -> ('Zuzanna', 'Kowalski')
    'Aldric' -> ('Aldric', '')
    """
    if not name or not isinstance(name, str) or not name.strip():
        return ("Unknown", "")
    first, last = namegen.extract_first_and_last_name(name)
    if last:
        last = namegen.normalize_base_surname(last)
    return (first or "Unknown", last)


def _get_cultures_dict_for_scenario(scenario: str, data: dict) -> tuple[Optional[dict], Optional[dict]]:
    cultures_dict = data.get("cultures") if isinstance(data.get("cultures"), dict) else None
    weights_dict = data.get("culture_weights") if isinstance(data.get("culture_weights"), dict) else None
    if not cultures_dict:
        scen_low = str(scenario or "").lower()
        if any(k in scen_low for k in ("school", "academy", "modern", "slice_of_life", "default", "anomalous", "urban_fantasy", "urban_anomalies")):
            default_person = namegen._DATA.get("default", {}).get("person", {})
            if isinstance(default_person, dict) and isinstance(default_person.get("cultures"), dict):
                cultures_dict = default_person["cultures"]
                weights_dict = default_person.get("culture_weights")
    return cultures_dict, weights_dict


def get_deterministic_firstname(scenario: str, gender: str, hash_val: int, culture: str = "") -> str:
    """Deterministically rolls a gendered first name using hash_val, scenario data, and optional family culture."""
    data = namegen._get_scenario_data(scenario, "person")
    if not isinstance(data, dict):
        data = {}
    g = str(gender or "").lower().strip()
    is_female = is_female_gender(g)
    is_male = is_male_gender(g)

    cultures_dict, weights_dict = _get_cultures_dict_for_scenario(scenario, data)

    # If a specific family culture is known and intra-cultural roll succeeds (75%), pull from that culture's pool
    c_key = str(culture or "").lower().strip()
    if cultures_dict and c_key and c_key in cultures_dict and ((abs(hash_val) * 19 + 7) % 100) < 75:
        c_pool_dict = cultures_dict[c_key]
        c_male = c_pool_dict.get("male") or []
        c_female = c_pool_dict.get("female") or []
        c_pool = c_female if is_female else (c_male if is_male else (c_male + c_female))
        if c_pool:
            idx = (abs(hash_val) * 31 + 17) % len(c_pool)
            return c_pool[idx]

    if cultures_dict:
        import random as _rnd
        rng = _rnd.Random(abs(hash_val) * 29 + 13)
        c_keys = [k for k in cultures_dict.keys() if k != c_key] if c_key else list(cultures_dict.keys())
        if c_keys:
            if weights_dict:
                w_list = [float(weights_dict.get(k, 1.0)) for k in c_keys]
                if sum(w_list) <= 0:
                    w_list = [1.0] * len(c_keys)
                chosen_c = rng.choices(c_keys, weights=w_list, k=1)[0]
            else:
                chosen_c = rng.choice(c_keys)
            c_pool_dict = cultures_dict.get(chosen_c) or {}
            c_male = c_pool_dict.get("male") or []
            c_female = c_pool_dict.get("female") or []
            c_pool = c_female if is_female else (c_male if is_male else (c_male + c_female))
            if c_pool:
                return rng.choice(c_pool)

    male_pool = data.get("male") or [
        "Marcus", "Julian", "Leon", "Adrian", "Lucas", "Darius", "Ethan", "Cyrus",
        "Alexander", "Cedric", "Damian", "Soren", "Felix", "Tristan", "Victor", "Gabriel"
    ]
    female_pool = data.get("female") or [
        "Elena", "Seraphina", "Cassandra", "Valerie", "Vivian", "Chloe", "Camilla", "Iris",
        "Morgan", "Hana", "Maya", "Lyra", "Giselle", "Natalia", "Astrid", "Evelyn"
    ]

    pool = female_pool if is_female else (male_pool if is_male else (male_pool + female_pool))
    idx = (abs(hash_val) * 31 + 17) % len(pool)
    return pool[idx]


def get_deterministic_surname(scenario: str, hash_val: int, culture: str = "") -> str:
    """Deterministically rolls a scenario-appropriate surname, respecting cultural pools when available."""
    data = namegen._get_scenario_data(scenario, "person")
    if not isinstance(data, dict):
        data = {}
    cultures_dict, weights_dict = _get_cultures_dict_for_scenario(scenario, data)
    c_key = str(culture or "").lower().strip()
    if cultures_dict:
        if c_key and c_key in cultures_dict and ((abs(hash_val) * 23 + 11) % 100) < 75:
            c_last = cultures_dict[c_key].get("last") or []
            if c_last:
                return c_last[(abs(hash_val) * 43 + 19) % len(c_last)]
        import random as _rnd
        rng = _rnd.Random(abs(hash_val) * 43 + 19)
        c_keys = list(cultures_dict.keys())
        if c_keys:
            if weights_dict:
                w_list = [float(weights_dict.get(k, 1.0)) for k in c_keys]
                if sum(w_list) <= 0:
                    w_list = [1.0] * len(c_keys)
                chosen_c = rng.choices(c_keys, weights=w_list, k=1)[0]
            else:
                chosen_c = rng.choice(c_keys)
            c_last = (cultures_dict.get(chosen_c) or {}).get("last") or []
            if c_last:
                return rng.choice(c_last)

    last_pool = data.get("last") or [
        "Anderson", "Vance", "Reed", "Drake", "Cross", "Sterling", "Thorne", "Cole",
        "Black", "Wright", "Finch", "Blackwood", "Mercer", "Ashwood", "Volkov", "Ward", "Hayes"
    ]
    idx = (abs(hash_val) * 43 + 19) % len(last_pool)
    return last_pool[idx]


def generate_deterministic_full_name(scenario: str, gender: str, hash_val: int) -> str:
    """Deterministically generates a culturally coordinated full name (First + Surname, with cultural ordering and inflections)."""
    full_name = namegen.generate_person_name(scenario=scenario, gender=gender, seed=abs(hash_val) * 37 + 11).strip()
    first, last = namegen.extract_first_and_last_name(full_name)
    if not last:
        fallback_last = get_deterministic_surname(scenario, abs(hash_val) * 43 + 17)
        full_name = namegen.format_cultural_full_name(
            first or full_name,
            fallback_last,
            gender=gender,
            deterministic_seed=f"det_full_{hash_val}",
        ).strip()
    return full_name


def get_parent_role(scenario: str, gender: str, hash_val: int) -> str:
    """Generates adult/parent occupations matching scenario flavor."""
    from content.scenario_data import has_tag
    if has_tag(scenario, "high_school"):
        roles = [
            "Athletic Director / Coach", "University Professor", "Architect",
            "Hospital Physician", "Research Scientist", "Small Business Owner",
            "Corporate Executive", "Veterinarian", "Published Author",
            "Civil Engineer", "Boutique Owner", "Senior Accountant"
        ]
    elif has_tag(scenario, "sci_fi") or has_tag(scenario, "space") or has_tag(scenario, "cyberpunk"):
        roles = [
            "Starship Systems Engineer", "Bio-Tech Researcher", "Orbital Station Officer",
            "Cybernetics Specialist", "Freight Fleet Captain", "Planetary Cartographer",
            "Quantum Grid Architect", "Corporate Senior Analyst"
        ]
    elif has_tag(scenario, "post_apocalypse"):
        roles = [
            "Settlement Elder", "Scrap Workshop Master", "Caravan Guard Captain",
            "Hydro-Farm Specialist", "Wasteland Herbalist", "Bunker Mechanic"
        ]
    else:  # Fantasy / Default
        roles = [
            "High Guild Merchant", "Master Blacksmith", "Herbalist Apothecary",
            "Town Guard Veteran", "Court Scholar", "Caravan Master",
            "Archmage Academy Archivist", "Estate Landholder"
        ]
    return roles[(abs(hash_val) * 23 + 11) % len(roles)]


def reverse_generate_parents(
    child_race: str,
    child_appearance: dict,
    child_surname: str = "",
    scenario: str = "fantasy",
    hash_val: int = 0,
    exclude_first_names: Optional[set[str]] = None,
    child_age_group: str = "",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Works backward from the child character to generate Father and Mother:
    - 15% chance of interracial parents (85% same race).
    - If child is beastfolk/half-beast:
      * Same-race: both parents beastfolk.
      * Interracial: one parent is Human, one parent is Beastfolk (or Half-Beast).
      * Species (e.g. 'fox') is 100% locked across all beastfolk/half-beast parents.
    - Surnames: Father takes child_surname. Mother takes child_surname with optional maiden name.
    - Phenotype: Parents' eye, hair, fur/coat colors match and complement child's appearance.
    """
    c_race = normalize_race(child_race, scenario)
    species = extract_species_from_race(c_race)
    is_beast = c_race.startswith("beastfolk")
    is_half_beast = c_race.startswith("half_beast") or c_race.startswith("hybrid")

    # 15% chance of interracial parent pairing
    is_interracial = ((abs(hash_val) * 13 + 7) % 100) < 15

    father_race = c_race
    mother_race = c_race

    if is_beast or is_half_beast:
        base_species = species or "fox"
        if is_half_beast:
            # Half-beasts naturally have one human and one beastfolk parent (or two half-beasts)
            if (abs(hash_val) % 100) < 75:
                # 75% Human + Beastfolk pairing
                if (abs(hash_val) % 2) == 0:
                    father_race = "human"
                    mother_race = f"beastfolk:{base_species}"
                else:
                    father_race = f"beastfolk:{base_species}"
                    mother_race = "human"
            else:
                father_race = f"half_beast:{base_species}"
                mother_race = f"half_beast:{base_species}"
        elif is_interracial:
            # Beastfolk child with interracial parents (Human + Beastfolk)
            if (abs(hash_val) % 2) == 0:
                father_race = "human"
                mother_race = f"beastfolk:{base_species}"
            else:
                father_race = f"beastfolk:{base_species}"
                mother_race = "human"
        else:
            father_race = f"beastfolk:{base_species}"
            mother_race = f"beastfolk:{base_species}"
    elif is_interracial:
        # Fantasy / Sci-Fi interracial (e.g. Elf + Human)
        scenario_other_races = ["human"] if c_race != "human" else ["elf", "dwarf", "beastfolk:cat", "beastfolk:fox"]
        other_r = scenario_other_races[(abs(hash_val) * 7) % len(scenario_other_races)]
        if (abs(hash_val) % 2) == 0:
            father_race = c_race
            mother_race = normalize_race(other_r, scenario)
        else:
            father_race = normalize_race(other_r, scenario)
            mother_race = c_race

    # Surnames
    family_surname = namegen.normalize_base_surname(child_surname) if child_surname else get_deterministic_surname(scenario, hash_val)
    s_culture = namegen.infer_surname_culture(family_surname)
    maiden_surname = get_deterministic_surname(scenario, hash_val * 7 + 13, culture=s_culture)
    for m_step in range(1, 12):
        if maiden_surname.lower() != family_surname.lower():
            break
        maiden_surname = get_deterministic_surname(scenario, hash_val * 11 + 29 + m_step * 43, culture=s_culture)

    excluded = {str(x).strip().lower() for x in (exclude_first_names or set()) if x}
    is_malay_patronymic_family = (
        s_culture == "malay"
        and family_surname.lower() not in namegen._INDONESIAN_NON_PATRONYMIC_SURNAMES
        and family_surname.lower() not in excluded
    )

    if is_malay_patronymic_family:
        father_first = family_surname
        grandfather_first = get_deterministic_firstname(scenario, "male", hash_val * 3 + 5, culture="malay")
        for step in range(1, 16):
            if grandfather_first.strip().lower() not in excluded and grandfather_first.strip().lower() != father_first.lower():
                break
            grandfather_first = get_deterministic_firstname(scenario, "male", hash_val * 3 + 5 + step * 37, culture="malay")
        father_name = f"{father_first} bin {grandfather_first}".strip()
    else:
        father_first = get_deterministic_firstname(scenario, "male", hash_val * 3 + 5, culture=s_culture)
        for step in range(1, 16):
            if father_first.strip().lower() not in excluded:
                break
            father_first = get_deterministic_firstname(scenario, "male", hash_val * 3 + 5 + step * 37, culture=s_culture)
        father_name = namegen.format_cultural_full_name(
            father_first, family_surname, gender="male", surname_culture=s_culture,
            use_patronymic=False if s_culture == "malay" else None,
            deterministic_seed=f"father_{family_surname}_{hash_val}"
        ).strip()

    mother_first = get_deterministic_firstname(scenario, "female", hash_val * 5 + 11, culture=s_culture)
    for step in range(1, 16):
        if mother_first.strip().lower() not in excluded and mother_first.strip().lower() != father_first.strip().lower():
            break
        mother_first = get_deterministic_firstname(scenario, "female", hash_val * 5 + 11 + step * 41, culture=s_culture)

    mother_married_name = namegen.format_cultural_full_name(
        mother_first, family_surname, gender="female", surname_culture=s_culture,
        use_patronymic=False if s_culture == "malay" else None,
        deterministic_seed=f"mother_{family_surname}_{hash_val}"
    ).strip()
    if maiden_surname:
        _, extracted_maiden = namegen.extract_first_and_last_name(
            namegen.format_cultural_full_name(
                "Sarah", maiden_surname, first_culture="english", gender="female", use_patronymic=False
            )
        )
        maiden_inflected = extracted_maiden or maiden_surname
    else:
        maiden_inflected = maiden_surname
    mother_name = f"{mother_married_name} (née {maiden_inflected})".strip()

    father_role = get_parent_role(scenario, "male", hash_val * 2 + 1)
    mother_role = get_parent_role(scenario, "female", hash_val * 2 + 3)

    # Status: In High School / Academy / Modern scenarios, parents are Alive unless explicitly orphaned in backstory
    from content.scenario_data import has_tag
    if has_tag(scenario, "high_school") or has_tag(scenario, "high_school_drama") or has_tag(scenario, "modern") or has_tag(scenario, "academy"):
        father_alive = True
        mother_alive = True
    else:
        father_alive = ((abs(hash_val) * 17) % 100) >= 5
        mother_alive = ((abs(hash_val) * 19) % 100) >= 5

    father_status = "Alive" if father_alive else "Deceased"
    mother_status = "Alive" if mother_alive else "Deceased"

    # Color palettes & traits consistency
    child_eyes = child_appearance.get("eye_color") or child_appearance.get("eyes") or "Amber"
    child_hair = child_appearance.get("hair_color") or child_appearance.get("hair") or "Golden-Blonde"
    child_fur = (
        child_appearance.get("coat_color")
        or child_appearance.get("fur_color")
        or child_appearance.get("fur")
        or child_appearance.get("coat")
        or "Golden-Blonde Fur"
    )

    parent_age_group = _scale_parent_age_group(child_age_group, scenario=scenario)

    father = {
        "relation": "Father",
        "name": father_name,
        "first_name": father_first,
        "surname": family_surname,
        "race": father_race,
        "gender": "male",
        "status": father_status,
        "occupation": father_role,
        "age_group": parent_age_group,
        "features": f"{child_eyes} eyes, {child_hair} hair" + (f", {child_fur}" if father_race.startswith("beastfolk") else "")
    }

    mother = {
        "relation": "Mother",
        "name": mother_name,
        "first_name": mother_first,
        "surname": family_surname,
        "maiden_name": maiden_surname,
        "race": mother_race,
        "gender": "female",
        "status": mother_status,
        "occupation": mother_role,
        "age_group": parent_age_group,
        "features": f"{child_eyes} eyes, {child_hair} hair" + (f", {child_fur}" if mother_race.startswith("beastfolk") else "")
    }

    return (father, mother)


generate_parents = reverse_generate_parents


def roll_sibling_race(
    parent1_race: str,
    parent2_race: str,
    base_species: str,
    hash_val: int
) -> str:
    """
    Rolls a sibling's race according to the established parental cross:
    - If one parent is Human and one is Beastfolk (or cross involving half-beast):
      * 1/3 chance: Human
      * 1/3 chance: Half-Beast (<species>)
      * 1/3 chance: Beastfolk (<species>)
      * 100% Species Consistent (Fox never produces Cat).
    - If other interracial pairing (e.g. Elf + Human):
      * 50% chance Parent 1's race, 50% chance Parent 2's race.
    - If both parents share race: Sibling inherits that race.
    """
    p1 = parent1_race.lower().strip()
    p2 = parent2_race.lower().strip()

    is_p1_human = (p1 == "human")
    is_p2_human = (p2 == "human")
    is_p1_beast = p1.startswith("beastfolk") or p1.startswith("half_beast") or p1.startswith("hybrid")
    is_p2_beast = p2.startswith("beastfolk") or p2.startswith("half_beast") or p2.startswith("hybrid")

    # Special Beastfolk + Human cross
    if (is_p1_human and is_p2_beast) or (is_p2_human and is_p1_beast) or (p1.startswith("half_beast") and p2.startswith("half_beast")):
        sp = base_species or extract_species_from_race(p1) or extract_species_from_race(p2) or "fox"
        roll = abs(hash_val) % 3
        if roll == 0:
            return "human"
        elif roll == 1:
            return f"half_beast:{sp}"
        else:
            return f"beastfolk:{sp}"

    # General interracial cross (50/50 split)
    if p1 != p2:
        return p1 if (abs(hash_val) % 2 == 0) else p2

    return p1


def is_race_compatible_with_parents(child_race: str, father_race: str, mother_race: str) -> bool:
    """
    Validates biological inheritance rules:
    - If child has an animal species (beastfolk or half-beast), species MUST come from either father or mother.
    - If both parents are the exact same beastfolk species (e.g. fox + fox), child CANNOT be a different species (e.g. rabbit).
    - If parents are pure human, child cannot be beastfolk.
    - If neither parent is beastfolk, child cannot be beastfolk.
    """
    if not child_race or not father_race or not mother_race:
        return True

    c_norm = normalize_race(child_race)
    f_norm = normalize_race(father_race)
    m_norm = normalize_race(mother_race)

    c_species = extract_species_from_race(c_norm)
    f_species = extract_species_from_race(f_norm)
    m_species = extract_species_from_race(m_norm)

    # 1. If child has an animal species:
    if c_species:
        allowed_species = set(filter(None, [f_species, m_species]))
        if allowed_species and c_species not in allowed_species:
            return False
        if not allowed_species:
            # Parents have no beastfolk species at all
            return False

    # 2. If parents are both the exact same beastfolk species:
    if f_species and m_species and f_species == m_species:
        if c_species != f_species:
            return False

    # 3. If both parents are human:
    if f_norm == "human" and m_norm == "human":
        if c_norm != "human":
            return False

    # 4. If neither parent is beastfolk and child is beastfolk:
    if not f_species and not m_species and c_species:
        return False

    return True


def generate_siblings(
    father: Dict[str, Any],
    mother: Dict[str, Any],
    child_appearance: dict,
    scenario: str = "fantasy",
    hash_val: int = 0,
    contact_grade: str = "Junior",
    existing_sibling_count: int = 0,
    child_age_group: str = "",
) -> List[Dict[str, Any]]:
    """
    Generates siblings using a diminishing probability ladder:
    - 75% for 1st sibling
    - 50% for 2nd sibling
    - 25% for 3rd sibling
    - 5% for 4th sibling (capped at 4 total siblings).
    - 50/50 roll for Older vs. Younger sibling.
    - Context-aware school grade scaling for High School / Academy scenarios.
    """
    diminishing_rates = [75, 50, 25, 5]
    siblings_to_generate = 0

    # Roll sequentially from existing_sibling_count up to 4 siblings max
    for idx in range(existing_sibling_count, 4):
        rate = diminishing_rates[idx]
        roll = (abs(hash_val * 43 + (idx + 1) * 79) % 100)
        if roll < rate:
            siblings_to_generate += 1
        else:
            break

    if siblings_to_generate == 0:
        return []

    family_surname = namegen.normalize_base_surname(
        father.get("surname") or mother.get("surname") or get_deterministic_surname(scenario, hash_val)
    )
    s_culture = namegen.infer_surname_culture(family_surname)
    base_species = extract_species_from_race(father.get("race", "")) or extract_species_from_race(mother.get("race", "")) or "fox"

    child_eyes = child_appearance.get("eye_color") or child_appearance.get("eyes") or "Amber"
    child_hair = child_appearance.get("hair_color") or child_appearance.get("hair") or "Golden-Blonde"
    child_fur = (
        child_appearance.get("coat_color")
        or child_appearance.get("fur_color")
        or child_appearance.get("fur")
        or child_appearance.get("coat")
        or "Golden-Blonde Fur"
    )

    from content.scenario_data import has_tag
    is_school = (
        has_tag(scenario, "high_school") or
        has_tag(scenario, "high_school_drama") or
        has_tag(scenario, "academy") or
        "school" in str(scenario).lower() or
        "high_school" in str(scenario).lower()
    )

    grade_map = {"Freshman": 1, "Sophomore": 2, "Junior": 3, "Senior": 4}
    base_grade_val = grade_map.get(contact_grade, 3)
    subj_age_group = normalize_age_group(child_age_group) or (
        AGE_GROUP_TEEN if is_school else AGE_GROUP_YOUNG_ADULT
    )
    use_school_grades = bool(
        is_school
        and not (
            subj_age_group in _ADULT_SIBLING_LADDER
            and str(contact_grade or "") not in grade_map
        )
    )

    HIGH_SCHOOL_STUDENT_ROLES = [
        ("Student Council Aide", "Student Council"),
        ("Art Club Member", "Fine Arts Guild"),
        ("Track Sprinter", "Athletic Directorate"),
        ("Robotics Apprentice", "Science & Robotics Club"),
        ("Drama Club Performer", "Fine Arts Guild"),
        ("Library Assistant", "Academic Directorate"),
        ("Campus Photojournalist", "Journalism & Media"),
        ("Esports Team Member", "Esports & Gaming Club"),
        ("Swim Team Member", "Athletic Directorate"),
        ("Student", "General Academy")
    ]

    malay_use_patronymic = (
        None
        if s_culture != "malay"
        else (False if family_surname.lower() in namegen._INDONESIAN_NON_PATRONYMIC_SURNAMES else ((abs(hash_val) % 2) == 0))
    )
    siblings = []
    for i in range(siblings_to_generate):
        sib_idx = existing_sibling_count + i + 1
        sib_hash = hash_val * 37 + sib_idx * 73
        is_female = ((abs(sib_hash) % 2) == 0)
        gender = "female" if is_female else "male"

        # 50/50 roll for Older vs. Younger sibling
        is_older = ((abs(sib_hash * 13 + 7) % 100) < 50)
        relation_title = f"{'Older' if is_older else 'Younger'} {'Sister' if is_female else 'Brother'}"

        sib_first = get_deterministic_firstname(scenario, gender, sib_hash, culture=s_culture)
        if sib_first.lower() == father.get("first_name", "").lower() or sib_first.lower() == mother.get("first_name", "").lower():
            sib_first = get_deterministic_firstname(scenario, gender, sib_hash * 3 + 17, culture=s_culture)
        sib_name = namegen.format_cultural_full_name(
            sib_first, family_surname, gender=gender, surname_culture=s_culture,
            use_patronymic=malay_use_patronymic,
            deterministic_seed=f"sib_{sib_first}_{family_surname}_{sib_hash}"
        ).strip()
        sib_race = roll_sibling_race(father.get("race", "human"), mother.get("race", "human"), base_species, sib_hash)

        # Status: 100% Alive in School/Modern, 95% Alive in other scenarios
        if is_school:
            sib_status = "Alive"
        else:
            sib_status = "Alive" if ((abs(sib_hash) % 100) >= 5) else "Deceased"

        # School grade & contactability resolution
        sib_grade = ""
        is_contactable = False
        if use_school_grades:
            age_roll = abs(sib_hash * 19 + 11) % 100
            if base_grade_val == 3:  # Junior
                if is_older:
                    sib_grade = "Senior" if age_roll < 70 else "College Alumnus"
                else:
                    sib_grade = "Sophomore" if age_roll < 50 else "Freshman"
            elif base_grade_val == 2:  # Sophomore
                if is_older:
                    sib_grade = "Junior" if age_roll < 50 else "Senior"
                else:
                    sib_grade = "Freshman" if age_roll < 75 else "Middle Schooler"
            elif base_grade_val == 1:  # Freshman
                if is_older:
                    if age_roll < 34:
                        sib_grade = "Sophomore"
                    elif age_roll < 67:
                        sib_grade = "Junior"
                    else:
                        sib_grade = "Senior"
                else:
                    sib_grade = "Middle Schooler"
            elif base_grade_val == 4:  # Senior
                if is_older:
                    sib_grade = "College Alumnus"
                else:
                    if age_roll < 34:
                        sib_grade = "Junior"
                    elif age_roll < 67:
                        sib_grade = "Sophomore"
                    else:
                        sib_grade = "Freshman"
            else:
                sib_grade = "Senior" if is_older else "Freshman"

            if sib_grade in ("Freshman", "Sophomore", "Junior", "Senior"):
                is_contactable = True
                role_idx = (sib_hash * 7) % len(HIGH_SCHOOL_STUDENT_ROLES)
                sib_role, sib_club = HIGH_SCHOOL_STUDENT_ROLES[role_idx]
            elif sib_grade == "Middle Schooler":
                sib_role = "Middle School Student"
                sib_club = ""
            else:
                sib_role = "University Student" if is_female else "College Student"
                sib_club = ""
        else:
            sib_role = namegen.generate_role(scenario, hash_val=sib_hash)
            sib_club = ""

        features_str = f"{child_eyes} eyes, {child_hair} hair"
        if sib_race.startswith("beastfolk") or sib_race.startswith("half_beast"):
            features_str += f", {child_fur}"

        sib_age_group = _scale_sibling_age_group(
            subj_age_group,
            scenario=scenario,
            sib_grade=sib_grade,
            is_older=is_older,
            prefer_shift=((abs(sib_hash * 23) % 2) == 1),
        )

        sib_dict = {
            "relation": relation_title,
            "name": sib_name,
            "first_name": sib_first,
            "surname": family_surname,
            "race": sib_race,
            "gender": gender,
            "status": sib_status,
            "occupation": sib_role,
            "age_group": sib_age_group,
            "features": features_str
        }
        if sib_grade:
            sib_dict["grade"] = sib_grade
        if is_contactable:
            sib_dict["is_contactable"] = True
            if sib_club:
                sib_dict["club"] = sib_club

        siblings.append(sib_dict)

    return siblings


def generate_relationship_status(
    contact: dict,
    scenario: str = "fantasy",
    hash_val: int = 0,
    *,
    session_id: int = 0,
) -> Dict[str, Any]:
    """
    Rolls relationship standing independently from virginity:
    - 15% chance of Current Partner.
    - 3% chance of Secret Affair / Secret Lover.
    - 15% chance of Ex-Partner(s).
    - Synchronizes with named lovers from intimate_memories / past_intimate_history if present.
    """
    name = contact.get("name", "Unknown NPC")
    contact_gender = contact.get("gender") or "female"
    is_char_male = is_male_gender(contact_gender)
    partner_gender = "female" if is_char_male else "male"
    app_data = contact.get("appearance", {}) if isinstance(contact.get("appearance"), dict) else {}
    b_info_rel = contact.get("basic_info", {}) if isinstance(contact.get("basic_info"), dict) else {}
    from mechanics.characters.rosters.roster_tags import resolve_record_age_group
    from mechanics.social.relationships.partner_demographics import roll_partner_demographic_and_role
    subject_age_group = resolve_record_age_group(contact, scen_key=scenario) or "young_adult"
    if subject_age_group == AGE_GROUP_CHILD:
        return {"status": "Single", "current_partner": None, "secret_partner": None, "ex_partners": []}
    subj_traits = list(contact.get("unlocked_traits") or contact.get("traits") or b_info_rel.get("traits") or [])
    subj_dyn = str(app_data.get("intimate_dynamic") or "")

    # 1. Collect romantic ex-partners (never FWB / Casual Hookup / Secret Affair) from intimate_memories or generated history
    from mechanics.intimacy.generation import (
        compute_past_history_seed,
        extract_partner_context,
        generate_past_intimate_history,
        strip_partner_context_from_role,
    )

    memories = list(contact.get("intimate_memories", []))
    past_ex_partners: list[dict[str, str]] = []
    seen_ex_names: set[str] = set()
    for _ev in (contact.get("past_intimate_events") or []):
        if not isinstance(_ev, dict):
            continue
        _ev_nm = str(_ev.get("partner_name") or "").strip()
        _ev_rl = str(_ev.get("partner_role") or "").strip()
        _ev_ns = str(_ev.get("narrative_summary") or "").strip()
        if _ev_nm and _ev_nm.lower() not in seen_ex_names and extract_partner_context(_ev_rl, _ev_ns, bool(_ev.get("is_secret_affair"))) == "ex_partner":
            seen_ex_names.add(_ev_nm.lower())
            past_ex_partners.append({"name": _ev_nm, "role": strip_partner_context_from_role(_ev_rl)})
    for m in memories:
        m_str = str(m or "")
        if "with '" in m_str or "from '" in m_str:
            m_match = re.search(r"['\"]([^'\"]+)['\"]\s*\(([^)]+)\)", m_str)
            if m_match:
                p_nm = m_match.group(1).strip()
                p_rl = m_match.group(2).strip()
                if extract_partner_context(p_rl, m_str) == "ex_partner" and p_nm.lower() not in seen_ex_names:
                    seen_ex_names.add(p_nm.lower())
                    past_ex_partners.append({"name": p_nm, "role": strip_partner_context_from_role(p_rl)})

    # If not in memories, check predetermined past intimate history
    p_intercourse = app_data.get("predetermined_intercourse") or app_data.get("intercourse_experience")
    p_oral = app_data.get("oral_experience") or "inexperienced"
    p_manual = app_data.get("manual_experience") or "inexperienced"
    p_anal = app_data.get("anal_experience") or "inexperienced"
    if not past_ex_partners and ((p_intercourse and p_intercourse != "virgin") or p_oral != "inexperienced" or p_manual != "inexperienced" or p_anal != "inexperienced") and not app_data.get("had_first_time_with_player"):
        c_race_val = str(contact.get("race") or app_data.get("race") or "human")
        sess_seed = contact.get("session_id") or session_id or 0
        seed_str = compute_past_history_seed(name, race=c_race_val, session_seed=str(sess_seed)).encode("utf-8")
        h_val = int(hashlib.md5(seed_str).hexdigest(), 16)
        open_val = str(app_data.get("erotic_openness") or app_data.get("openness") or contact.get("openness") or "moderate")
        past_data = generate_past_intimate_history(
            intercourse=p_intercourse,
            oral=p_oral,
            manual=p_manual,
            anal=p_anal,
            openness=open_val,
            act_likes=app_data.get("act_likes") or "",
            hash_val=h_val,
            race=c_race_val,
            gender=contact_gender,
            scenario=scenario,
            age_group=subject_age_group,
            traits=subj_traits,
            intimate_dynamic=subj_dyn,
        )
        if past_data:
            for pd in (past_data.get("partners") or []):
                if not isinstance(pd, dict):
                    continue
                p_nm = str(pd.get("partner_name") or "").strip()
                p_rl = str(pd.get("partner_role") or "Former Classmate").strip()
                p_ctx = str(pd.get("partner_context") or extract_partner_context(p_rl))
                if p_nm and p_ctx == "ex_partner" and p_nm.lower() not in seen_ex_names:
                    seen_ex_names.add(p_nm.lower())
                    ex_entry = {"name": p_nm, "role": strip_partner_context_from_role(p_rl)}
                    if pd.get("partner_age_group"):
                        ex_entry["age_group"] = str(pd["partner_age_group"])
                    past_ex_partners.append(ex_entry)

    # Check if contact is an active romantic interest of the player or established as single
    is_romantic_track = str(contact.get("track") or "").strip().lower() == "romantic"
    mems = contact.get("intimate_memories") or []
    if isinstance(mems, str):
        try:
            mems = json.loads(mems)
        except Exception:
            mems = [mems]
    has_relationship_mem = any(any(rc in str(m).lower() for rc in ("relationship", "dating", "lover", "girlfriend", "boyfriend", "accepted")) for m in mems)
    is_player_partner = is_romantic_track

    is_player_interest = (
        is_player_partner
        or contact.get("relationship_score", 0) >= 30
        or app_data.get("intimate_revealed")
        or app_data.get("had_first_time_with_player")
    )
    desc_str = (str(contact.get("description", "")) + " " + str((contact.get("basic_info") or {}).get("description", ""))).lower()
    is_explicitly_single = "single" in desc_str or "unmarried" in desc_str or "unattached" in desc_str

    # Openness-scaled romantic and intimate history rates
    open_str = str(
        app_data.get("erotic_openness")
        or app_data.get("openness")
        or contact.get("openness")
        or (contact.get("basic_info") or {}).get("openness")
        or "moderate"
    ).lower()
    if "prude" in open_str or "modest" in open_str or "chaste" in open_str:
        curr_partner_rate = 8
        ex_partner_rate = 10
        affair_rate = 1
    elif "shameless" in open_str or "lewd" in open_str:
        curr_partner_rate = 35
        ex_partner_rate = 40
        affair_rate = 6
    elif "bold" in open_str or "uninhibited" in open_str:
        curr_partner_rate = 25
        ex_partner_rate = 30
        affair_rate = 4
    else:  # moderate
        curr_partner_rate = 15
        ex_partner_rate = 20
        affair_rate = 2

    if is_player_partner:
        player_name = resolve_player_character_name(contact, session_id=contact.get("session_id", 0))
        score = contact.get("relationship_score", 0)
        role_label = "Lover / Soulmate" if score >= 80 else ("Romantic Partner / Dating" if score >= 40 else "Romantic Partner")
        current_partner = {
            "name": player_name,
            "role": role_label,
            "relationship_type": "Dating / Romantic Partner"
        }
        status = "In a Relationship"
    else:
        # 2. Current Partner roll (openness-scaled chance, suppressed if player interest or explicitly single)
        has_current_partner = (((abs(hash_val) * 29 + 11) % 100) < curr_partner_rate) and not is_player_interest and not is_explicitly_single
        current_partner = None
        status = "Single"
        if has_current_partner:
            rolled_curr = roll_partner_demographic_and_role(
                subject_age_group,
                openness=open_str,
                traits=subj_traits,
                intimate_dynamic=subj_dyn,
                partner_context="current_partner",
                scenario=scenario,
                hash_val=hash_val * 47 + 19,
            )
            if rolled_curr is not None:
                c_partner_name = generate_deterministic_full_name(scenario, partner_gender, hash_val * 41 + 13)
                current_partner = {
                    "name": c_partner_name,
                    "role": rolled_curr["role"],
                    "age_group": rolled_curr["age_group"],
                    "relationship_type": rolled_curr["relationship_label"],
                    "tie_type": rolled_curr["marital_tie_type"],
                }
                status = "Married" if rolled_curr["marital_tie_type"] == "married" else "In a Relationship"

    # 3. Secret Affair roll (openness-scaled chance)
    has_secret_affair = ((abs(hash_val) * 31 + 23) % 100) < affair_rate
    secret_partner = None
    if has_secret_affair:
        rolled_sec = roll_partner_demographic_and_role(
            subject_age_group,
            openness=open_str,
            traits=subj_traits,
            intimate_dynamic=subj_dyn,
            partner_context="secret_affair",
            scenario=scenario,
            hash_val=hash_val * 61 + 13,
        )
        if rolled_sec is not None:
            s_partner_name = generate_deterministic_full_name(scenario, partner_gender, hash_val * 53 + 7)
            secret_partner = {
                "name": s_partner_name,
                "role": rolled_sec["role"],
                "age_group": rolled_sec["age_group"],
                "relationship_type": "Secret Affair / Lover",
            }

    # 4. Ex-Partners roll (openness-scaled chance for non-sexual exes, or all romantic exes from past history)
    has_ex = ((abs(hash_val) * 37 + 19) % 100) < ex_partner_rate or bool(past_ex_partners)
    ex_partners = []
    if past_ex_partners:
        for pep in past_ex_partners:
            ex_obj = {
                "name": pep["name"],
                "role": pep["role"],
                "notes": "Past Romantic / Intimate Partner",
            }
            if pep.get("age_group"):
                ex_obj["age_group"] = pep["age_group"]
            ex_partners.append(ex_obj)
    elif has_ex and not ((p_intercourse and p_intercourse != "virgin") or p_oral != "inexperienced" or p_manual != "inexperienced" or p_anal != "inexperienced"):
        rolled_ex = roll_partner_demographic_and_role(
            subject_age_group,
            openness=open_str,
            traits=subj_traits,
            intimate_dynamic=subj_dyn,
            partner_context="ex_partner",
            scenario=scenario,
            hash_val=hash_val * 73 + 41,
        )
        if rolled_ex is not None:
            ex_name = generate_deterministic_full_name(scenario, partner_gender, hash_val * 67 + 31)
            ex_partners.append({
                "name": ex_name,
                "role": rolled_ex["role"],
                "age_group": rolled_ex["age_group"],
                "notes": "Past Romantic Partner",
            })

    return {
        "status": status,
        "current_partner": current_partner,
        "secret_partner": secret_partner,
        "ex_partners": ex_partners
    }


def generate_friends_and_rivals(
    contact: dict,
    scenario: str = "fantasy",
    hash_val: int = 0
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Generates 1-2 close friends and 1 rival for the character."""
    name = contact.get("name", "Unknown NPC")
    contact_gender = contact.get("gender") or "female"

    # Friends (1 to 2)
    friend_count = 1 if ((abs(hash_val) % 100) < 65) else 2
    friends = []
    for i in range(friend_count):
        f_hash = hash_val * 83 + (i + 1) * 97
        f_gender = "female" if ((abs(f_hash) % 2) == 0) else "male"
        f_name = generate_deterministic_full_name(scenario, f_gender, f_hash)
        f_role = namegen.generate_role(scenario, hash_val=f_hash)
        friends.append({
            "name": f_name,
            "role": f_role,
            "closeness": "Close Friend / Confidant" if i == 0 else "Good Friend"
        })

    # Rival (1)
    r_hash = hash_val * 101 + 53
    r_gender = contact_gender
    r_name = generate_deterministic_full_name(scenario, r_gender, r_hash)
    r_role = namegen.generate_role(scenario, hash_val=r_hash)
    rivals = [{
        "name": r_name,
        "role": r_role,
        "type": "Fierce Rival / Competitor"
    }]

    return (friends, rivals)


# ==============================================================================
# CANONICAL SHARED HOUSEHOLD LINEAGE ENGINE (ARCHITECTURE 1)
# ==============================================================================

def _resolve_child_race(contact: dict, session_id: int, scenario: str) -> str:
    child_race = contact.get("race") or (contact.get("basic_info") or {}).get("race") or ""
    if not child_race:
        try:
            import db
            c_name_raw = contact.get("name", "")
            if session_id and c_name_raw:
                with db.get_conn() as conn:
                    lb_row = conn.execute(
                        "SELECT race FROM lorebook WHERE session_id=? AND lower(name)=? AND entity_type='person' LIMIT 1",
                        (session_id, c_name_raw.lower())
                    ).fetchone()
                if lb_row and lb_row["race"] and str(lb_row["race"]).strip().lower() not in ("", "unknown"):
                    child_race = lb_row["race"].strip()
        except Exception:
            pass
    if not child_race:
        from mechanics.characters.races import extract_race_from_text
        desc_text = (contact.get("basic_info") or {}).get("description", "") or ""
        if desc_text:
            child_race = extract_race_from_text(desc_text, scen_key=scenario, name=contact.get("name", "")) or ""
    if not child_race:
        child_race = "human"
    return child_race


def _determine_shared_residence_location(surname: str, scenario: str) -> str:
    from content.scenario_data import has_tag
    is_school = (
        has_tag(scenario, "high_school") or
        has_tag(scenario, "high_school_drama") or
        has_tag(scenario, "academy") or
        "school" in str(scenario).lower() or
        "high_school" in str(scenario).lower() or
        "modern" in str(scenario).lower()
    )
    if is_school:
        return f"Suburban Residential District -> {surname} Residence"
    elif "scifi" in str(scenario).lower() or "cyberpunk" in str(scenario).lower():
        return f"Sector 4 Habitation Complex -> {surname} Pod"
    else:
        return f"Upper Ward -> {surname} Estate"


def _apply_non_traditional_family_status(father: dict, mother: dict, contact: dict):
    desc = ((contact.get("basic_info") or {}).get("description") or "").lower()
    traits = " ".join((contact.get("unlocked_traits") or []) + (contact.get("basic_info", {}).get("traits") or [])).lower()
    text = f"{desc} {traits}"

    if any(w in text for w in ("orphan", "lost both parents", "abandoned by parents")):
        father["status"] = "Deceased"
        mother["status"] = "Deceased"
    else:
        if any(w in text for w in ("late father", "deceased father", "father passed", "lost her father", "lost his father", "single mother", "raised by her mother", "raised by his mother")):
            father["status"] = "Deceased"
        elif any(w in text for w in ("estranged father", "absent father", "abandoned by father", "disowned by father")):
            father["status"] = "Estranged"

        if any(w in text for w in ("late mother", "deceased mother", "mother passed", "lost her mother", "lost his mother", "single father", "raised by her father", "raised by his father")):
            mother["status"] = "Deceased"
        elif any(w in text for w in ("estranged mother", "absent mother", "abandoned by mother", "disowned by mother")):
            mother["status"] = "Estranged"


def _link_contact_to_household(session_id: int, contact: dict, household_id: int, household_role: str = "child"):
    contact["household_id"] = household_id
    contact["household_role"] = household_role
    c_id = contact.get("id")
    c_nid = contact.get("npc_id") or contact.get("name")
    if session_id and (c_id or c_nid):
        try:
            import db
            db.assign_contact_household(session_id, c_id or c_nid, household_id, household_role=household_role)
        except Exception:
            pass


def _generate_narrative_siblings(
    father: dict,
    mother: dict,
    child_appearance: dict,
    clean_surname: str,
    known_contact: dict,
    session_contacts: list,
    scenario: str,
    household_hash: int,
    is_anderson: bool,
    is_vance: bool
) -> list[dict]:
    if is_anderson:
        return []

    narrative_siblings = []

    # Vance household canon: Mia Vance (Older Sister / Off-Campus College Student)
    if is_vance:
        narrative_siblings.append({
            "name": "Mia Vance",
            "first_name": "Mia",
            "surname": "Vance",
            "relation": "Older Sister",
            "role": "Student",
            "grade": "Junior",
            "age_group": derive_age_group(role="Student", grade="Junior", scen_key=scenario),
            "race": father.get("race", "half_beast:fennec"),
            "gender": "female",
            "status": "Alive",
            "is_contactable": True,
            "features": f"{child_appearance.get('eyes', 'Amber')} eyes, {child_appearance.get('hair', 'Golden-Blonde')} hair"
        })
        return narrative_siblings

    # Procedural generation:
    subj_age_group = _resolve_subject_age_group(known_contact, scenario=scenario)
    existing_contacts_names = {c.get("name", "").lower() for c in session_contacts}
    existing_contacts_names.add(known_contact.get("name", "").lower())

    sib_linked = (known_contact.get("basic_info") or {}).get("sibling_name")
    if sib_linked and sib_linked.lower() not in existing_contacts_names:
        s_first, s_last = extract_surname_and_firstname(sib_linked)
        has_own_last = bool(namegen.extract_first_and_last_name(sib_linked)[1])
        if not s_last:
            s_last = clean_surname
        from content.namegen import is_known_female_name, is_known_male_name
        s_gen = "female" if is_known_female_name(s_first) else ("male" if is_known_male_name(s_first) else "female")
        sib_full = sib_linked.strip() if has_own_last else namegen.format_cultural_full_name(
            s_first, s_last, gender=s_gen, deterministic_seed=f"narr_sib_{s_first}_{s_last}"
        ).strip()
        narrative_siblings.append({
            "name": sib_full,
            "first_name": s_first,
            "surname": s_last,
            "relation": "Sister" if s_gen == "female" else "Brother",
            "role": "Student" if is_school_scenario(scenario) else "Relative",
            "grade": "Sophomore" if is_school_scenario(scenario) else "",
            "age_group": AGE_GROUP_TEEN if is_school_scenario(scenario) else subj_age_group,
            "race": father.get("race", "human"),
            "gender": s_gen,
            "status": "Alive",
            "is_contactable": True,
            "features": f"{child_appearance.get('eyes', 'Amber')} eyes"
        })

    if len(narrative_siblings) < 1:
        _c_basic = known_contact.get("basic_info") or {}
        c_grade = _c_basic.get("grade") or ("Junior" if is_school_scenario(scenario) else "")
        proc_sibs = generate_siblings(
            father, mother, child_appearance,
            scenario=scenario, hash_val=household_hash,
            contact_grade=c_grade,
            existing_sibling_count=len(narrative_siblings),
            child_age_group=subj_age_group,
        )
        for ps in proc_sibs:
            p_first = ps.get("first_name", "")
            f_first = father.get("first_name", "")
            m_first = mother.get("first_name", "")
            p_full = ps.get("name", f"{p_first} {clean_surname}")
            if p_full.lower() not in existing_contacts_names and p_first.lower() != f_first.lower() and p_first.lower() != m_first.lower():
                is_older = "older" in ps.get("relation", "").lower()
                p_grade = ps.get("grade") or (("Senior" if is_older else "Freshman") if is_school_scenario(scenario) else "")
                narrative_siblings.append({
                    "name": p_full,
                    "first_name": p_first,
                    "surname": clean_surname,
                    "relation": ps.get("relation", "Sister" if ps.get("gender") == "female" else "Brother"),
                    "grade": p_grade,
                    "age_group": ps.get("age_group") or derive_age_group(role=ps.get("occupation", "Student"), grade=p_grade, scen_key=scenario),
                    "gender": ps.get("gender", "female"),
                    "role": ps.get("occupation", "Student"),
                    "club": ps.get("club", ""),
                    "race": ps.get("race", father.get("race", "human")),
                    "status": ps.get("status", "Alive"),
                    "is_contactable": ps.get("is_contactable", False),
                    "features": ps.get("features", f"{child_appearance.get('eyes', 'Amber')} eyes")
                })
                break
    return narrative_siblings


def _match_parent_role(member_name: str, member_role_hint: Optional[str], father_name: str, mother_name: str) -> Optional[str]:
    """Determines if a member is 'father' or 'mother' strictly via explicit household_role or full stripped name."""
    hint = str(member_role_hint or "").strip().lower()
    if hint in ("father", "mother"):
        return hint
    m_clean = _strip_nee_suffix(member_name).lower()
    if not m_clean:
        return None
    if father_name and m_clean == _strip_nee_suffix(father_name).lower():
        return "father"
    if mother_name and (m_clean == _strip_nee_suffix(mother_name).lower() or member_name.strip().lower() == mother_name.strip().lower()):
        return "mother"
    return None


def _hydrate_household_entity(
    hh: dict,
    contact: dict,
    scenario: str,
    conn: Any = None,
    preloaded_members: list[dict] | None = None,
) -> dict:
    import db
    household = dict(hh)
    if isinstance(household.get("father"), str):
        try:
            household["father"] = json.loads(household["father"])
        except Exception:
            household["father"] = {}
    if isinstance(household.get("mother"), str):
        try:
            household["mother"] = json.loads(household["mother"])
        except Exception:
            household["mother"] = {}
    if isinstance(household.get("narrative_siblings"), str):
        try:
            household["narrative_siblings"] = json.loads(household["narrative_siblings"])
        except Exception:
            household["narrative_siblings"] = []

    clean_surname = household.get("surname", "")
    is_anderson = clean_surname.lower() == "anderson"

    grade_order = {"Faculty": 5, "Senior": 4, "Junior": 3, "Sophomore": 2, "Freshman": 1}
    children_dict = {}

    f_info = household.get("father") or {}
    m_info = household.get("mother") or {}
    _subj_age_grp = _resolve_subject_age_group(contact, scenario=scenario)
    _fallback_p_age = _scale_parent_age_group(_subj_age_grp, scenario=scenario)
    if isinstance(f_info, dict) and f_info and not normalize_age_group(f_info.get("age_group")):
        f_info["age_group"] = _fallback_p_age
    if isinstance(m_info, dict) and m_info and not normalize_age_group(m_info.get("age_group")):
        m_info["age_group"] = _fallback_p_age
    f_name = f_info.get("name", "")
    m_name_val = m_info.get("name", "")

    # Query active contact members from SQLite (or reuse pre-grouped members inside UoW)
    if household.get("id"):
        members = preloaded_members if preloaded_members is not None else db.get_household_members(household["id"])
        for m in members:
            m_name = m.get("name", "")
            m_first_c, _ = extract_surname_and_firstname(m_name)
            m_role_hint = m.get("household_role") or (m.get("basic_info") or {}).get("household_role")
            p_match = _match_parent_role(m_name, m_role_hint, f_name, m_name_val)

            if p_match == "father":
                household["father"]["id"] = m.get("id")
                household["father"]["npc_id"] = m.get("npc_id")
                household["father"]["is_contactable"] = True
                _m_age = normalize_age_group(m.get("age_group") or (m.get("appearance") or {}).get("age_group") or (m.get("basic_info") or {}).get("age_group"))
                if _m_age:
                    household["father"]["age_group"] = _m_age
                continue
            elif p_match == "mother":
                household["mother"]["id"] = m.get("id")
                household["mother"]["npc_id"] = m.get("npc_id")
                household["mother"]["is_contactable"] = True
                _m_age = normalize_age_group(m.get("age_group") or (m.get("appearance") or {}).get("age_group") or (m.get("basic_info") or {}).get("age_group"))
                if _m_age:
                    household["mother"]["age_group"] = _m_age
                continue

            m_b = m.get("basic_info") or {}
            m_gr = m_b.get("grade", "Junior" if is_school_scenario(scenario) else "")
            m_gen = m.get("gender") or "female"
            m_rl = m_b.get("role", "Student")
            m_race = m.get("race") or household.get("father", {}).get("race")
            m_app = m.get("appearance") or {}
            m_age = _resolve_subject_age_group(m, scenario=scenario)
            children_dict[m_first_c.lower()] = {
                "id": m.get("id"),
                "npc_id": m.get("npc_id"),
                "name": m_name,
                "first_name": m_first_c,
                "surname": clean_surname,
                "grade": m_gr,
                "grade_val": grade_order.get(m_gr, 2),
                "gender": m_gen,
                "role": m_rl,
                "age_group": m_age,
                "club": m_b.get("club", ""),
                "race": m_race,
                "status": "Alive",
                "is_contactable": True,
                "features": m_app.get("features", f"{m_app.get('eyes', 'Amber')} eyes, {m_app.get('hair', 'Golden-Blonde')} hair")
            }

    # Add narrative siblings
    for ns in household.get("narrative_siblings", []):
        ns_first = ns.get("first_name") or extract_surname_and_firstname(ns.get("name", ""))[0]
        if ns_first.lower() not in children_dict:
            ns_gr = ns.get("grade", "Junior" if is_school_scenario(scenario) else "")
            ns_role = ns.get("role") or ns.get("occupation", "Student")
            ns_age = normalize_age_group(ns.get("age_group")) or derive_age_group(role=ns_role, grade=ns_gr, scen_key=scenario)
            children_dict[ns_first.lower()] = {
                "name": ns.get("name"),
                "first_name": ns_first,
                "surname": clean_surname,
                "grade": ns_gr,
                "grade_val": grade_order.get(ns_gr, 2),
                "gender": ns.get("gender", "female"),
                "role": ns_role,
                "age_group": ns_age,
                "club": ns.get("club", ""),
                "race": ns.get("race") or household.get("father", {}).get("race"),
                "status": ns.get("status", "Alive"),
                "is_contactable": ns.get("is_contactable", False),
                "features": ns.get("features", "")
            }

    # Also ensure calling contact itself is included (unless it is father or mother)
    c_name = contact.get("name", "")
    c_first, _ = extract_surname_and_firstname(c_name)
    c_role_hint = contact.get("household_role") or (contact.get("basic_info") or {}).get("household_role")
    calling_p_match = _match_parent_role(c_name, c_role_hint, f_name, m_name_val)
    is_calling_parent = bool(calling_p_match)
    if calling_p_match == "father":
        household["father"]["id"] = contact.get("id")
        household["father"]["npc_id"] = contact.get("npc_id")
        household["father"]["is_contactable"] = True
    elif calling_p_match == "mother":
        household["mother"]["id"] = contact.get("id")
        household["mother"]["npc_id"] = contact.get("npc_id")
        household["mother"]["is_contactable"] = True

    if not is_calling_parent and c_first and c_first.lower() not in children_dict:
        c_b = contact.get("basic_info") or {}
        c_gr = c_b.get("grade", "Junior" if is_school_scenario(scenario) else "")
        children_dict[c_first.lower()] = {
            "id": contact.get("id"),
            "npc_id": contact.get("npc_id"),
            "name": c_name,
            "first_name": c_first,
            "surname": clean_surname,
            "grade": c_gr,
            "grade_val": grade_order.get(c_gr, 2),
            "gender": contact.get("gender") or "female",
            "role": c_b.get("role", "Student"),
            "age_group": _subj_age_grp,
            "club": c_b.get("club", ""),
            "race": contact.get("race") or household.get("father", {}).get("race"),
            "status": "Alive",
            "is_contactable": True,
            "features": (contact.get("appearance") or {}).get("features", "")
        }

    if is_anderson:
        household["father"]["race"] = "beastfolk:fox"
        household["mother"]["race"] = "beastfolk:fox"
        anderson_roster = {
            "amanda": ("Amanda Anderson", "Senior", 4, "Drama Club Lead"),
            "sofia": ("Sofia Anderson", "Junior", 3, "Robotics & Tech Apprentice"),
            "maya": ("Maya Anderson", "Freshman", 1, "Student Council Junior Aide")
        }
        # Strictly purge any non-canonical children from the Anderson household
        children_dict = {k: v for k, v in children_dict.items() if k in anderson_roster}
        for a_key, (a_name, a_grade, a_gval, a_role) in anderson_roster.items():
            if a_key not in children_dict:
                children_dict[a_key] = {
                    "name": a_name,
                    "first_name": a_name.split()[0],
                    "surname": clean_surname,
                    "grade": a_grade,
                    "grade_val": a_gval,
                    "gender": "female",
                    "role": a_role,
                    "age_group": AGE_GROUP_TEEN,
                    "race": "beastfolk:fox",
                    "status": "Alive",
                    "is_contactable": True,
                    "features": "Amber eyes, Golden-Blonde hair"
                }
            else:
                children_dict[a_key]["gender"] = "female"
                children_dict[a_key]["race"] = "beastfolk:fox"
                children_dict[a_key].setdefault("age_group", AGE_GROUP_TEEN)

    household["children"] = list(children_dict.values())
    try:
        from mechanics.world.locations.residences import is_adult_special_agent_contact, resolve_agent_residence_blueprint
        if is_adult_special_agent_contact(contact):
            _bp = resolve_agent_residence_blueprint(int(household.get("session_id") or 0), contact, scen_key=scenario)
            household = dict(household)
            household["residence_location"] = _bp["residence_display"]
    except Exception:
        pass
    return household


def _is_ephemeral_desire_contact(contact: Any) -> bool:
    if not isinstance(contact, dict):
        return False
    if str(contact.get("npc_id") or "").strip().lower().startswith("desire_"):
        return True
    if contact.get("is_desire_room_partner") or contact.get("is_desire_room_bystander"):
        return True
    b_info = contact.get("basic_info")
    if isinstance(b_info, dict) and (
        b_info.get("is_desire_room_partner") or b_info.get("is_desire_room_bystander")
    ):
        return True
    return False


def get_or_create_household(
    session_id: int,
    surname: str,
    contact: dict,
    scenario: str = "fantasy"
) -> Dict[str, Any]:
    """
    Retrieves or creates the normalized household entity in SQLite for a character.
    Guarantees 100% symmetric family trees and single source of truth across all siblings.
    """
    c_raw_name = str(contact.get("name") or "").strip()
    if contact.get("is_player") or (session_id and c_raw_name.lower() in resolve_all_player_names(session_id)):
        return {
            "id": 0,
            "session_id": session_id,
            "household_key": "player_protected",
            "surname": surname or "",
            "father": {},
            "mother": {},
            "children": [],
            "narrative_siblings": [],
            "residence_location": "",
        }
    if _is_ephemeral_desire_contact(contact):
        return {
            "id": 0,
            "session_id": session_id,
            "household_key": "desire_ephemeral",
            "surname": surname or "",
            "father": {},
            "mother": {},
            "children": [],
            "narrative_siblings": [],
            "residence_location": "",
        }

    clean_surname = namegen.normalize_base_surname((surname or "").strip())
    if not clean_surname:
        first, last = extract_surname_and_firstname(c_raw_name)
        if last:
            clean_surname = last
        else:
            name_seed = int(hashlib.md5(f"{session_id}_{first}".encode("utf-8")).hexdigest(), 16)
            clean_surname = get_deterministic_surname(scenario, name_seed)

    c_first, _ = extract_surname_and_firstname(c_raw_name)

    # 1. If session_id is 0 / offline, generate in-memory household
    if not session_id:
        household_seed = f"0_household_{clean_surname.lower()}_v3".encode("utf-8")
        household_hash = int(hashlib.md5(household_seed).hexdigest(), 16)
        child_race = _resolve_child_race(contact, session_id, scenario)
        child_appearance = contact.get("appearance") or {}
        father, mother = reverse_generate_parents(
            child_race=child_race,
            child_appearance=child_appearance,
            child_surname=clean_surname,
            scenario=scenario,
            hash_val=household_hash,
            exclude_first_names={c_first.lower()} if c_first else None,
            child_age_group=_resolve_subject_age_group(contact, scenario=scenario),
        )
        hh = {
            "id": 0,
            "session_id": 0,
            "household_key": f"{clean_surname.lower()}_offline",
            "surname": clean_surname,
            "father": father,
            "mother": mother,
            "narrative_siblings": [],
            "residence_location": _determine_shared_residence_location(clean_surname, scenario)
        }
        return _hydrate_household_entity(hh, contact, scenario)

    import db

    # 2. Check if contact already has household_id assigned
    c_hid = contact.get("household_id")
    if c_hid:
        hh = db.get_household_by_id(c_hid)
        if hh:
            return _hydrate_household_entity(hh, contact, scenario)

    # 2b. Check if this contact matches an existing household's Father, Mother, or Narrative Sibling
    c_stripped_low = _strip_nee_suffix(c_raw_name).lower()
    if c_stripped_low:
        try:
            with db.get_conn() as conn:
                hh_rows = conn.execute(
                    "SELECT * FROM households WHERE session_id = ?",
                    (session_id,),
                ).fetchall()
            for hhr in hh_rows:
                hhd = dict(hhr)
                try:
                    f_obj = json.loads(hhd.get("father_json") or "{}")
                    m_obj = json.loads(hhd.get("mother_json") or "{}")
                    ns_list = json.loads(hhd.get("narrative_siblings_json") or "[]")
                except Exception:
                    f_obj, m_obj, ns_list = {}, {}, []
                f_n = _strip_nee_suffix(f_obj.get("name", "")).lower()
                m_n = _strip_nee_suffix(m_obj.get("name", "")).lower()
                if f_n and c_stripped_low == f_n:
                    _link_contact_to_household(session_id, contact, hhd["id"], household_role="father")
                    hh = db.get_household_by_id(hhd["id"])
                    return _hydrate_household_entity(hh, contact, scenario)
                if m_n and (c_stripped_low == m_n or c_raw_name.lower() == str(m_obj.get("name", "")).strip().lower()):
                    _link_contact_to_household(session_id, contact, hhd["id"], household_role="mother")
                    hh = db.get_household_by_id(hhd["id"])
                    return _hydrate_household_entity(hh, contact, scenario)
                for ns in ns_list:
                    if isinstance(ns, dict) and _strip_nee_suffix(ns.get("name", "")).lower() == c_stripped_low:
                        _link_contact_to_household(session_id, contact, hhd["id"], household_role="child")
                        hh = db.get_household_by_id(hhd["id"])
                        return _hydrate_household_entity(hh, contact, scenario)
        except Exception:
            pass

    sib_linked = (contact.get("basic_info") or {}).get("sibling_name")
    is_anderson = clean_surname.lower() == "anderson" and any(k in (c_first.lower(), (sib_linked or "").lower()) for k in ("sofia", "maya", "amanda"))
    is_vance = clean_surname.lower() == "vance" and any(k in (c_first.lower(), (sib_linked or "").lower()) for k in ("su-bin", "subin", "ayane", "andrew", "mia"))

    canonical_key = None
    if is_anderson:
        canonical_key = f"anderson_household_{session_id}"
    elif is_vance:
        canonical_key = f"vance_household_{session_id}"

    if canonical_key:
        hh = db.get_household_by_key(session_id, canonical_key)
        if hh:
            _link_contact_to_household(session_id, contact, hh["id"], household_role=contact.get("household_role") or "child")
            return _hydrate_household_entity(hh, contact, scenario)

    # 3. Check existing contacts in the session for matching household
    session_contacts = db.get_contacts(session_id, resolve_relations=False, ensure_scene=False) or []
    target_names = {c_raw_name.lower(), c_first.lower()}
    if sib_linked:
        target_names.add(sib_linked.lower())
        s_first, _ = extract_surname_and_firstname(sib_linked)
        if s_first:
            target_names.add(s_first.lower())

    for other_c in session_contacts:
        if other_c.get("id") == contact.get("id") and contact.get("id"):
            continue
        o_name = other_c.get("name", "")
        o_first, o_last = extract_surname_and_firstname(o_name)
        if o_last.lower() == clean_surname.lower() and other_c.get("household_id"):
            o_b = other_c.get("basic_info") or {}
            other_sib = o_b.get("sibling_name", "")
            other_fam = [
                str(f.get("name") or "").lower()
                for f in (other_c.get("relations") or {}).get("family", [])
                if isinstance(f, dict) and any(k in str(f.get("relation", "")).lower() for k in ("sister", "brother", "sibling", "twin"))
            ]
            is_linked = False
            if other_sib and any(tn in other_sib.lower() for tn in target_names):
                is_linked = True
            elif any(o_first.lower() == tn or o_name.lower() == tn for tn in target_names):
                is_linked = True
            elif any(any(tn == fn for tn in target_names) for fn in other_fam):
                is_linked = True
            elif is_anderson and o_first.lower() in ("sofia", "maya", "amanda") and c_first.lower() in ("sofia", "maya", "amanda"):
                is_linked = True
            elif is_vance and o_first.lower() in ("su-bin", "subin", "ayane", "andrew", "mia") and c_first.lower() in ("su-bin", "subin", "ayane", "andrew", "mia"):
                is_linked = True

            if is_linked:
                hh = db.get_household_by_id(other_c["household_id"])
                if hh:
                    _link_contact_to_household(session_id, contact, hh["id"], household_role=contact.get("household_role") or "child")
                    return _hydrate_household_entity(hh, contact, scenario)

    # 4. Create new household record in SQLite
    if not canonical_key:
        c_unique = contact.get("npc_id") or contact.get("id") or abs(hash(c_raw_name))
        canonical_key = f"{clean_surname.lower()}_{session_id}_{c_unique}"

    hh = db.get_household_by_key(session_id, canonical_key)
    if hh:
        _link_contact_to_household(session_id, contact, hh["id"], household_role=contact.get("household_role") or "child")
        return _hydrate_household_entity(hh, contact, scenario)

    child_race = _resolve_child_race(contact, session_id, scenario)
    child_appearance = contact.get("appearance") or {}
    household_seed = f"{session_id}_household_{clean_surname.lower()}_v3".encode("utf-8")
    household_hash = int(hashlib.md5(household_seed).hexdigest(), 16)

    father, mother = reverse_generate_parents(
        child_race=child_race,
        child_appearance=child_appearance,
        child_surname=clean_surname,
        scenario=scenario,
        hash_val=household_hash,
        exclude_first_names={c_first.lower()} if c_first else None,
        child_age_group=_resolve_subject_age_group(contact, scenario=scenario),
    )

    _apply_non_traditional_family_status(father, mother, contact)
    residence_location = _determine_shared_residence_location(clean_surname, scenario)
    narrative_siblings = _generate_narrative_siblings(
        father=father,
        mother=mother,
        child_appearance=child_appearance,
        clean_surname=clean_surname,
        known_contact=contact,
        session_contacts=session_contacts,
        scenario=scenario,
        household_hash=household_hash,
        is_anderson=is_anderson,
        is_vance=is_vance
    )

    hh_id = db.create_household(
        session_id=session_id,
        household_key=canonical_key,
        surname=clean_surname,
        father=father,
        mother=mother,
        narrative_siblings=narrative_siblings,
        residence_location=residence_location
    )

    preserved_role = (
        str(contact.get("household_role") or "").strip()
        or str((contact.get("basic_info") or {}).get("household_role") or "").strip()
        or "child"
    )
    _link_contact_to_household(session_id, contact, hh_id, household_role=preserved_role)

    # Link any unlinked sibling contacts in the session to this newly created household
    for other_c in session_contacts:
        if other_c.get("id") == contact.get("id") and contact.get("id"):
            continue
        o_name = other_c.get("name", "")
        o_first, o_last = extract_surname_and_firstname(o_name)
        if o_last.lower() == clean_surname.lower() and not other_c.get("household_id"):
            o_b = other_c.get("basic_info") or {}
            other_sib = o_b.get("sibling_name", "")
            is_sibling_match = False
            if other_sib and any(tn in other_sib.lower() for tn in target_names):
                is_sibling_match = True
            elif any(o_first.lower() in tn or o_name.lower() in tn for tn in target_names):
                is_sibling_match = True
            elif is_anderson and o_first.lower() in ("sofia", "maya", "amanda") and c_first.lower() in ("sofia", "maya", "amanda"):
                is_sibling_match = True
            elif is_vance and o_first.lower() in ("su-bin", "subin", "ayane", "andrew", "mia") and c_first.lower() in ("su-bin", "subin", "ayane", "andrew", "mia"):
                is_sibling_match = True

            if is_sibling_match:
                _link_contact_to_household(session_id, other_c, hh_id)

    hh = db.get_household_by_id(hh_id)
    return _hydrate_household_entity(hh, contact, scenario)


def get_canonical_family_unit(
    session_id: int,
    surname: str,
    known_contact: dict,
    scenario: str = "fantasy"
) -> Dict[str, Any]:
    """Compatibility alias for get_or_create_household."""
    return get_or_create_household(session_id, surname, contact=known_contact, scenario=scenario)


def build_family_tree_for_member(
    household: Dict[str, Any],
    member_name: str,
    scenario: str = "fantasy",
    member_role: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Constructs the family tree from the perspective of a specific member in the household.
    - If viewed from a child's perspective: Father and Mother are listed with relation='Father'/'Mother',
      and siblings are listed with accurate relative labels ('Older Sister', 'Brother', etc.).
    - If viewed from a parent's perspective: The spouse is listed with relation='Husband'/'Wife',
      and children are listed with relation='Son'/'Daughter'.
    Active contact members include their contact id, npc_id, and is_contactable=True for UI navigation.
    """
    father = dict(household.get("father") or {})
    mother = dict(household.get("mother") or {})
    children = household.get("children", [])
    if not father and not mother and not children:
        return []

    grade_order = {"Faculty": 5, "Senior": 4, "Junior": 3, "Sophomore": 2, "Freshman": 1}

    f_name = father.get("name", "")
    m_name_val = mother.get("name", "")
    m_target_first, _ = extract_surname_and_firstname(member_name)
    matched_p = _match_parent_role(member_name, member_role, f_name, m_name_val)
    is_father = (matched_p == "father")
    is_mother = (matched_p == "mother")

    if is_father or is_mother:
        # Build children list from parent's perspective
        descendants = []
        for c in children:
            g_val = str(c.get("gender", "")).strip().lower()
            f_name_c = str(c.get("first_name", "")).strip()
            from content.namegen import is_known_male_name, is_known_female_name
            is_female = is_female_gender(g_val)
            if not is_female and g_val:
                is_male = is_male_gender(g_val)
                is_female = not is_male
            elif not g_val:
                is_female = not is_known_male_name(f_name_c) if is_known_male_name(f_name_c) else is_known_female_name(f_name_c)

            rel = "Daughter" if is_female else "Son"
            child_entry = {
                "relation": rel,
                "name": c.get("name"),
                "first_name": c.get("first_name"),
                "surname": household.get("surname"),
                "race": c.get("race") or "",
                "gender": "female" if is_female else "male",
                "status": c.get("status", "Alive"),
                "occupation": c.get("role", "Student"),
                "features": c.get("features", "")
            }
            if c.get("id"):
                child_entry["id"] = c["id"]
            if c.get("npc_id"):
                child_entry["npc_id"] = c["npc_id"]
            if c.get("grade"):
                child_entry["grade"] = c["grade"]
            if c.get("age_group"):
                child_entry["age_group"] = c["age_group"]
            if c.get("is_contactable"):
                child_entry["is_contactable"] = True
            if c.get("club"):
                child_entry["club"] = c["club"]
            descendants.append(child_entry)

        # Sort descendants: oldest to youngest
        descendants.sort(key=lambda d: -grade_order.get(d.get("grade", "Junior"), 2))
        spouse = dict(mother if is_father else father)
        spouse["relation"] = "Wife" if is_father else "Husband"
        return [spouse] + descendants

    # Perspective of a child: Father, Mother, and Siblings
    target_child = next((c for c in children if c["first_name"].lower() == m_target_first.lower()), None)
    my_grade_val = target_child.get("grade_val", 2) if target_child else 2

    siblings = []
    for c in children:
        if c["first_name"].lower() == m_target_first.lower():
            continue  # Do not list oneself as a sibling

        g_val = str(c.get("gender", "")).strip().lower()
        f_name_c = str(c.get("first_name", "")).strip()

        from content.namegen import is_known_male_name, is_known_female_name
        is_female = is_female_gender(g_val)
        if not is_female and g_val:
            is_male = is_male_gender(g_val)
            is_female = not is_male
        elif not g_val:
            if is_known_male_name(f_name_c):
                is_female = False
            elif is_known_female_name(f_name_c):
                is_female = True
            else:
                is_female = True

        other_grade_val = c.get("grade_val", 2)

        if other_grade_val > my_grade_val:
            rel = "Older Sister" if is_female else "Older Brother"
        elif other_grade_val < my_grade_val:
            rel = "Sister" if is_female else "Brother"
        else:
            rel = "Sister" if is_female else "Brother"

        c_role = c.get("role", "Student")
        sib_entry = {
            "relation": rel,
            "name": c.get("name"),
            "first_name": c.get("first_name"),
            "surname": household.get("surname"),
            "race": c.get("race") or "",
            "gender": "female" if is_female else "male",
            "status": c.get("status", "Alive"),
            "occupation": c_role,
            "features": c.get("features", "")
        }
        if c.get("id"):
            sib_entry["id"] = c["id"]
        if c.get("npc_id"):
            sib_entry["npc_id"] = c["npc_id"]
        if c.get("grade"):
            sib_entry["grade"] = c["grade"]
        if c.get("age_group"):
            sib_entry["age_group"] = c["age_group"]
        if c.get("is_contactable"):
            sib_entry["is_contactable"] = True
        if c.get("club"):
            sib_entry["club"] = c["club"]
        siblings.append(sib_entry)

    # Sort siblings: Older first, then younger
    siblings.sort(key=lambda s: 0 if "older" in s["relation"].lower() else 1)

    return [father, mother] + siblings


def build_family_tree_from_household(
    household: Dict[str, Any],
    contact_name: str,
    scenario: str = "fantasy",
    member_role: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Constructs the perspective family tree from a normalized household entity."""
    return build_family_tree_for_member(household, contact_name, scenario=scenario, member_role=member_role)


def hydrate_parent_to_contact(session_id: int, household_id: int, parent_role: str = "father") -> dict:
    """
    Promotes a lightweight parent JSON from the household entity into an active contact
    in the contacts table when met or interacted with in the narrative.
    Marks explicit household_role and adult non-student status so High School never turns parents into club students.
    """
    if not session_id or not household_id:
        return {}
    import db
    hh = db.get_household_by_id(household_id)
    if not hh:
        return {}
    role_key = "mother" if any(w in parent_role.lower() for w in ("mother", "mom", "matriarch")) else "father"
    parent = hh.get(role_key) or {}
    if not parent or not parent.get("name"):
        return {}
    p_name = parent["name"]
    p_gender = parent.get("gender", "female" if role_key == "mother" else "male")
    p_race = parent.get("race", "human")
    p_role = parent.get("occupation", "Parent")
    p_age = normalize_age_group(parent.get("age_group")) or AGE_GROUP_MIDDLE_AGED
    p_desc = f"{p_role} of the {hh.get('surname', '')} family."

    basic_info = {
        "role": p_role,
        "grade": "Adult",
        "age_group": p_age,
        "household_role": role_key,
        "is_adult_family": True,
        "description": p_desc,
        "status_effects": [],
        "traits": [p_role, f"{hh.get('surname', '')} Household"],
    }
    appearance = {
        "age_group": p_age,
        "features": parent.get("features", ""),
    }
    npc_id = _strip_nee_suffix(p_name).lower().replace(" ", "_").replace("'", "")
    contact = db.upsert_contact(
        session_id=session_id,
        npc_id=npc_id,
        name=p_name,
        basic_info=basic_info,
        race=p_race,
        gender=p_gender,
        appearance=appearance,
        household_role=role_key,
    )
    if contact and contact.get("id"):
        db.assign_contact_household(session_id, contact["id"], household_id, household_role=role_key)
        contact["household_id"] = household_id
        contact["household_role"] = role_key
    return contact


def maybe_promote_scene_parent(session_id: int, npc_name: str) -> Optional[dict]:
    """
    If an NPC encountered in-scene matches an unhydrated Father or Mother in any session household,
    promotes them into a Contact linked to that household with explicit adult parent role.
    """
    if not session_id or not npc_name:
        return None
    clean_target = _strip_nee_suffix(npc_name).lower()
    if not clean_target:
        return None
    try:
        import db
        hit_hh, cached_hh = db.uow_cache_get(("session_households_by_id", int(session_id)))
        if hit_hh and isinstance(cached_hh, dict):
            hh_list = list(cached_hh.values())
            for hhr in hh_list:
                hid = hhr.get("id")
                for r_key in ("father", "mother"):
                    p_obj = hhr.get(r_key)
                    if not isinstance(p_obj, dict):
                        try:
                            p_obj = json.loads(hhr.get(f"{r_key}_json") or "{}")
                        except Exception:
                            p_obj = {}
                    p_name = p_obj.get("name", "")
                    if p_name and (_strip_nee_suffix(p_name).lower() == clean_target or p_name.strip().lower() == npc_name.strip().lower()):
                        return hydrate_parent_to_contact(session_id, hid, parent_role=r_key)
            return None
        hit_pr, cached_pr = db.uow_cache_get(("households_parent_rows", int(session_id)))
        if hit_pr and isinstance(cached_pr, list):
            parent_rows = cached_pr
        else:
            with db.get_conn() as conn:
                hh_rows = conn.execute(
                    "SELECT id, father_json, mother_json FROM households WHERE session_id = ?",
                    (session_id,),
                ).fetchall()
            parent_rows = [(r["id"], r["father_json"], r["mother_json"]) for r in hh_rows]
            db.uow_cache_set(("households_parent_rows", int(session_id)), parent_rows)
        for hid, father_raw, mother_raw in parent_rows:
            for r_key, raw_json in (("father", father_raw), ("mother", mother_raw)):
                try:
                    p_obj = json.loads(raw_json or "{}")
                except Exception:
                    p_obj = {}
                p_name = p_obj.get("name", "")
                if p_name and (_strip_nee_suffix(p_name).lower() == clean_target or p_name.strip().lower() == npc_name.strip().lower()):
                    return hydrate_parent_to_contact(session_id, hid, parent_role=r_key)
    except Exception:
        pass
    return None


# ==============================================================================
# DYNAMIC SOCIAL GRAPH MUTATION HELPERS (FRIENDS, RIVALS, ROMANCE)
# ==============================================================================

def add_friend_relation(contact_dict: dict, friend_name: str, role: str = "Student", closeness: str = "Good Friend", session_id: int = 0) -> dict:
    """Dynamically adds or upgrades a friend in the contact's relations record."""
    eff_sid = int(session_id or contact_dict.get("session_id") or 0)
    if eff_sid:
        try:
            import mechanics.social.relationships.relationship_graph as rg
            a_key = rg.canonical_person_key(contact_dict.get("name", ""))
            b_key = rg.canonical_person_key(friend_name)
            closeness_val = int(closeness) if isinstance(closeness, (int, float)) else (80 if any(k in str(closeness).lower() for k in ("close", "best", "sworn")) else 65)
            meta = {"closeness_label": closeness} if isinstance(closeness, str) and closeness.strip() else None
            rg.get_or_create_person(eff_sid, contact_dict.get("name", ""), person_key=a_key, origin="contact", contact_npc_id=contact_dict.get("npc_id"))
            rg.get_or_create_person(eff_sid, friend_name, person_key=b_key, role=role)
            rg.form_tie(eff_sid, a_key, b_key, rg.TIETYPE_FRIEND, closeness=closeness_val, metadata=meta)
            mat = rg.materialize_relations(eff_sid, contact_dict)
            if mat:
                contact_dict["relations"] = mat
                return mat
        except Exception:
            pass

    relations = contact_dict.get("relations") or {}
    friends = relations.setdefault("friends", [])
    for f in friends:
        if f.get("name", "").lower() == friend_name.lower():
            f["closeness"] = closeness
            f["role"] = role or f.get("role", "Friend")
            return relations
    friends.append({
        "name": friend_name,
        "role": role or "Friend",
        "closeness": closeness
    })
    return relations


def add_rival_relation(contact_dict: dict, rival_name: str, role: str = "Student", rival_type: str = "Class Rival", session_id: int = 0) -> dict:
    """Dynamically adds or upgrades a rival/enemy in the contact's relations record."""
    eff_sid = int(session_id or contact_dict.get("session_id") or 0)
    if eff_sid:
        try:
            import mechanics.social.relationships.relationship_graph as rg
            a_key = rg.canonical_person_key(contact_dict.get("name", ""))
            b_key = rg.canonical_person_key(rival_name)
            meta = {"rival_type": rival_type} if isinstance(rival_type, str) and rival_type.strip() else None
            rg.get_or_create_person(eff_sid, contact_dict.get("name", ""), person_key=a_key, origin="contact", contact_npc_id=contact_dict.get("npc_id"))
            rg.get_or_create_person(eff_sid, rival_name, person_key=b_key, role=role)
            rg.form_tie(eff_sid, a_key, b_key, rg.TIETYPE_RIVAL, closeness=50, metadata=meta)
            mat = rg.materialize_relations(eff_sid, contact_dict)
            if mat:
                contact_dict["relations"] = mat
                return mat
        except Exception:
            pass

    relations = contact_dict.get("relations") or {}
    rivals = relations.setdefault("rivals", [])
    for r in rivals:
        if r.get("name", "").lower() == rival_name.lower():
            r["type"] = rival_type
            r["role"] = role or r.get("role", "Rival")
            return relations
    rivals.append({
        "name": rival_name,
        "role": role or "Rival",
        "type": rival_type
    })
    return relations


def remove_relation(contact_dict: dict, target_name: str, session_id: int = 0) -> dict:
    """Removes a character from both friends and rivals."""
    eff_sid = int(session_id or contact_dict.get("session_id") or 0)
    if eff_sid:
        try:
            import mechanics.social.relationships.relationship_graph as rg
            a_key = rg.canonical_person_key(contact_dict.get("name", ""))
            b_key = rg.canonical_person_key(target_name)
            rg.end_tie(eff_sid, a_key, b_key, reason="removed")
            mat = rg.materialize_relations(eff_sid, contact_dict)
            if mat:
                contact_dict["relations"] = mat
                return mat
        except Exception:
            pass

    relations = contact_dict.get("relations") or {}
    t_clean = target_name.strip().lower()
    relations["friends"] = [f for f in relations.get("friends", []) if f.get("name", "").lower() != t_clean]
    relations["rivals"] = [r for r in relations.get("rivals", []) if r.get("name", "").lower() != t_clean]
    return relations


def set_romantic_partner(contact_dict: dict, partner_name: str, role: str = "Lover / Soulmate", status: str = "In a Relationship", session_id: int = 0) -> dict:
    """Dynamically sets an active romantic partner."""
    eff_sid = int(session_id or contact_dict.get("session_id") or 0)
    if eff_sid:
        try:
            import mechanics.social.relationships.relationship_graph as rg
            a_key = rg.canonical_person_key(contact_dict.get("name", ""))
            b_key = "player" if rg.is_player_person_key(partner_name) else rg.canonical_person_key(partner_name)
            tie_type = rg.TIETYPE_DATING
            if "married" in status.lower():
                tie_type = rg.TIETYPE_MARRIED
            elif "engaged" in status.lower():
                tie_type = rg.TIETYPE_ENGAGED
            rg.get_or_create_person(eff_sid, contact_dict.get("name", ""), person_key=a_key, origin="contact", contact_npc_id=contact_dict.get("npc_id"))
            rg.get_or_create_person(eff_sid, partner_name, person_key=b_key, role=role)
            rg.form_tie(eff_sid, a_key, b_key, tie_type, closeness=75, supersede=True)
            mat = rg.materialize_relations(eff_sid, contact_dict)
            if mat:
                contact_dict["relations"] = mat
                return mat
        except Exception:
            pass

    relations = contact_dict.get("relations") or {}
    relations["romance"] = {
        "status": status,
        "current_partner": {
            "name": partner_name,
            "role": role,
            "relationship_type": "Dating / Romantic Partner"
        },
        "secret_partner": relations.get("romance", {}).get("secret_partner"),
        "ex_partners": relations.get("romance", {}).get("ex_partners", [])
    }
    return relations


def break_up_romantic_partner(contact_dict: dict, session_id: int = 0) -> dict:
    """Breaks up with current partner, moving them to ex-partners."""
    eff_sid = int(session_id or contact_dict.get("session_id") or 0)
    if eff_sid:
        try:
            import mechanics.social.relationships.relationship_graph as rg
            a_key = rg.canonical_person_key(contact_dict.get("name", ""))
            curr = rg.get_current_partner(eff_sid, a_key)
            if curr:
                rg.end_tie(eff_sid, a_key, curr["person_key"], curr["tie_type"], reason="breakup")
            mat = rg.materialize_relations(eff_sid, contact_dict)
            if mat:
                contact_dict["relations"] = mat
                return mat
        except Exception:
            pass

    relations = contact_dict.get("relations") or {}
    rom = relations.get("romance", {})
    curr = rom.get("current_partner")
    exes = rom.get("ex_partners", [])
    if curr and curr.get("name"):
        exes.append({
            "name": curr["name"],
            "role": curr.get("role", "Ex-Partner"),
            "notes": "Recent Breakup"
        })
    rom["status"] = "Single"
    rom["current_partner"] = None
    rom["ex_partners"] = exes
    relations["romance"] = rom
    return relations


def ensure_contact_relations(
    contact: dict,
    session_id: int = 0,
    scenario: str = "fantasy",
    *,
    read_only: bool = False,
) -> Dict[str, Any]:
    """
    Ensures that a contact has complete, deterministic, and synchronized relations data.
    - Synchronizes nuclear family (Parents, maiden names, careers, siblings) across household.
    - Dynamically reflects romantic standing based on contact track.
    - Dynamically keeps social circle (friends & rivals) updated.
    """
    name = contact.get("name", "Unknown NPC")
    first_name, surname = extract_surname_and_firstname(name)

    # Protect Player Character(s) from procedural family invention (Decision 8)
    sess_check = session_id or contact.get("session_id", 0)
    player_names = resolve_all_player_names(sess_check)
    player_name = resolve_player_character_name(contact, session_id=sess_check)
    if player_name and player_name.lower() != "player":
        player_names.add(player_name.strip().lower())
    if contact.get("is_player") or (name and name.strip().lower() in player_names):
        existing = contact.get("relations")
        if not isinstance(existing, dict):
            existing = {}
        return existing

    if _is_ephemeral_desire_contact(contact):
        existing = contact.get("relations")
        if not isinstance(existing, dict):
            existing = {}
        existing.setdefault("family", [])
        existing.setdefault("friends", [])
        existing.setdefault("rivals", [])
        existing.setdefault("romance", {"status": "Single", "current_partner": None, "secret_partner": None, "ex_partners": []})
        existing.setdefault("residence_location", "")
        return existing

    from mechanics.characters.rosters.roster_tags import npc_is_folklore_villager
    if npc_is_folklore_villager(contact):
        existing = contact.get("relations")
        if not isinstance(existing, dict):
            existing = {}
        b_info = contact.get("basic_info") if isinstance(contact.get("basic_info"), dict) else {}
        v_key = str(b_info.get("folklore_village") or ("kitsune" if "kitsune" in str(contact.get("race") or "").lower() else "bunian"))
        enclave_disp = "Sato-no-Inari — Hidden Kitsune Village" if v_key == "kitsune" else "Kampung Kayangan — Hidden Bunian Village"
        court_house = "House of Shirakawa (Celestial Inari Court)" if v_key == "kitsune" else "Istana Seri Kayangan (Royal Bunian Court)"
        if not existing.get("family"):
            existing["family"] = [{"relation": "Ancestral Spirit Court", "name": court_house, "occupation": enclave_disp, "is_contactable": False}]
        existing.setdefault("residence_location", enclave_disp)
        existing.setdefault("residence_node_id", str(b_info.get("home_node") or ("sub_kitsune_inner_plaza" if v_key == "kitsune" else "sub_bunian_inner_plaza")))
        existing["cohabiting_family"] = False
        existing.setdefault("friends", [])
        existing.setdefault("rivals", [])
        existing.setdefault("romance", {"status": "Single", "current_partner": None, "secret_partner": None, "ex_partners": []})
        if session_id:
            try:
                import mechanics.social.relationships.relationship_graph as rg
                mat = rg.materialize_relations(session_id, contact)
                if mat:
                    existing["romance"] = mat.get("romance", existing["romance"])
                    if mat.get("friends"):
                        existing["friends"] = mat["friends"]
                    if mat.get("rivals"):
                        existing["rivals"] = mat["rivals"]
            except Exception:
                pass
        return existing

    # 1. Resolve canonical family household unit (never mutate DB on read_only)
    household = None
    if read_only and contact.get("household_id"):
        try:
            import db as _db_hh_ro
            _hh_ro = _db_hh_ro.get_household_by_id(contact["household_id"])
            if _hh_ro:
                household = _hydrate_household_entity(_hh_ro, contact, scenario)
        except Exception:
            household = None
    if household is None:
        household = get_or_create_household(0 if read_only else session_id, surname, contact=contact, scenario=scenario)
    c_role_hint = contact.get("household_role") or (contact.get("basic_info") or {}).get("household_role")
    family_tree = build_family_tree_for_member(household, name, scenario=scenario, member_role=c_role_hint)

    seed_str = f"{session_id}_{name}_relations_v2".encode("utf-8")
    hash_val = int(hashlib.md5(seed_str).hexdigest(), 16)

    existing = contact.get("relations")
    if not isinstance(existing, dict):
        existing = {}

    # Update/synchronize family tree and shared residence
    existing["family"] = family_tree
    existing["family"] = family_tree
    _solo_agent_res = None
    try:
        from mechanics.world.locations.residences import is_adult_special_agent_contact, resolve_agent_residence_blueprint
        from mechanics.world.locations.realty_catalog import is_anomalous_realty_scenario
        _ag_src = contact if is_adult_special_agent_contact(contact) else None
        if _ag_src is None and session_id and is_anomalous_realty_scenario(scenario):
            from mechanics.characters.rosters.agent_roster import find_special_agent_by_name
            _found_ag = find_special_agent_by_name(int(session_id), name, scen_key=scenario)
            if _found_ag and not _found_ag.get("is_student_agent") and not is_student_age_group(_found_ag.get("age_group")):
                _ag_src = _found_ag
        if _ag_src is not None:
            _solo_agent_res = resolve_agent_residence_blueprint(int(session_id or 0), _ag_src, scen_key=scenario)
    except Exception:
        _solo_agent_res = None
    if _solo_agent_res:
        existing["residence_location"] = _solo_agent_res["residence_display"]
        existing["residence_node_id"] = _solo_agent_res["bedroom_node_id"]
        existing["cohabiting_family"] = False
    elif household.get("residence_location"):
        existing["residence_location"] = household["residence_location"]
    if household.get("id"):
        existing["household_id"] = household["id"]

    # Register contactable student siblings in school_roster for high school scenarios
    from content.scenario_data import has_tag
    is_school = (
        has_tag(scenario, "high_school") or
        has_tag(scenario, "high_school_drama") or
        has_tag(scenario, "academy") or
        "school" in str(scenario).lower() or
        "high_school" in str(scenario).lower()
    )
    if is_school and session_id and not read_only:
        try:
            import db
            from mechanics.characters.rosters.school_roster import generate_sibling_student_peer
            roster = db.get_school_roster(session_id) or []
            existing_names = {str(r.get("name", "")).lower() for r in roster}
            new_recs = []
            for fam in family_tree:
                r_type = str(fam.get("relation", "")).lower()
                is_sib = any(k in r_type for k in ("sister", "brother", "sibling", "twin"))
                fam_name = str(fam.get("name", "")).strip()
                fam_grade = str(fam.get("grade", ""))
                if is_sib and fam_name and fam_name.lower() not in existing_names:
                    if fam_grade in ("Freshman", "Sophomore", "Junior", "Senior") or fam.get("is_contactable"):
                        rec = generate_sibling_student_peer(
                            session_id=session_id,
                            sibling_name=fam_name,
                            known_contact=contact,
                            scen_key=scenario,
                            grade_override=fam_grade,
                            role_override=fam.get("occupation", ""),
                            club_override=fam.get("club", ""),
                            gender=fam.get("gender", ""),
                            relation_type=r_type,
                            age_group_override=str(fam.get("age_group") or ""),
                        )
                        new_recs.append(rec)
                        existing_names.add(fam_name.lower())
            if new_recs:
                db.save_school_roster(session_id, new_recs)
        except Exception:
            pass

    # Normalized Relationship Graph Integration (Read-Safe Projection + One-Time Initial Seed)
    if session_id:
        try:
            import mechanics.social.relationships.relationship_graph as rg
            c_key = rg.canonical_person_key(name)
            p_npc = contact.get("npc_id")

            if not read_only:
                # Link or create contact person node
                rg.get_or_create_person(
                    session_id, name, person_key=c_key,
                    gender=contact.get("gender") or "", origin="contact", contact_npc_id=p_npc
                )

                # One-time procedural background seeding ONLY when contact has zero non-player ties in graph
                ties = rg.get_ties(session_id, c_key, active_only=False)
                has_non_player_ties = any(not rg.is_player_person_key(t.get("other_person_key", "")) for t in ties)
                if not has_non_player_ties:
                    rg.seed_contact_social_graph(contact, session_id=session_id, scenario=scenario, hash_val=hash_val)
                    # Preserve non-player background partner only on initial seed if none exists
                    if isinstance(existing.get("romance"), dict):
                        bg_p = existing["romance"].get("current_partner")
                        if bg_p and isinstance(bg_p, dict) and bg_p.get("name"):
                            bg_name = bg_p["name"].strip()
                            if not rg.is_player_person_key(bg_name) and bg_name.lower() != str(player_name or "").strip().lower():
                                bg_key = rg.canonical_person_key(bg_name)
                                rg.get_or_create_person(session_id, bg_name, person_key=bg_key, role=bg_p.get("role", "Partner"))
                                curr_partner = rg.get_current_partner(session_id, c_key)
                                if not curr_partner and not rg.get_current_partner(session_id, bg_key) and not rg.get_secret_affairs(session_id, c_key):
                                    rg.form_tie(session_id, c_key, bg_key, rg.TIETYPE_DATING, closeness=70, origin="procedural", supersede=False)

            mat = rg.materialize_relations(session_id, contact)
            _mat_rom = (mat.get("romance") or {}) if isinstance(mat, dict) else {}
            _has_mat_ties = bool(
                not read_only
                or _mat_rom.get("ex_partners")
                or _mat_rom.get("current_partner")
                or (mat and (mat.get("friends") or mat.get("rivals")))
            )
            if mat and _has_mat_ties:
                existing["romance"] = mat.get("romance", {})
                existing["friends"] = mat.get("friends", [])
                existing["rivals"] = mat.get("rivals", [])
                if _solo_agent_res:
                    existing["residence_location"] = _solo_agent_res["residence_display"]
                    existing["residence_node_id"] = _solo_agent_res["bedroom_node_id"]
                    existing["cohabiting_family"] = False
                elif mat.get("residence_location"):
                    existing["residence_location"] = mat["residence_location"]
                if mat.get("household_id"):
                    existing["household_id"] = mat["household_id"]
                if not read_only and contact.get("id"):
                    import db as _db_rel
                    with _db_rel.get_conn() as _conn_rel:
                        _conn_rel.execute(
                            "UPDATE contacts SET relations_json = ? WHERE id = ?",
                            (json.dumps(existing), contact["id"]),
                        )
                return existing
        except Exception as e:
            logger.warning(f"Failed to synchronize relationship graph for {name}: {e}")

    # Fallback path for offline / unpersisted calls (e.g. unit tests without session_id)
    # 2. Romance track synchronization
    is_romantic_track = str(contact.get("track") or "").strip().lower() == "romantic"
    mems = contact.get("intimate_memories") or []
    if isinstance(mems, str):
        try:
            mems = json.loads(mems)
        except Exception:
            mems = [mems]

    has_relationship_mem = any(any(rc in str(m).lower() for rc in ("relationship", "dating", "lover", "girlfriend", "boyfriend", "accepted")) for m in mems)

    if not existing.get("romance"):
        existing["romance"] = generate_relationship_status(
            contact,
            scenario=scenario,
            hash_val=hash_val,
            session_id=session_id,
        )

    if is_romantic_track:
        score = contact.get("relationship_score", 0)
        role_label = "Lover / Soulmate" if score >= 80 else ("Romantic Partner / Dating" if score >= 40 else "Romantic Partner")

        # Preserve any existing non-player partner in ex_partners so canon history is retained
        curr_p = existing["romance"].get("current_partner")
        if curr_p and isinstance(curr_p, dict) and curr_p.get("name") and curr_p.get("name") != player_name:
            if "ex_partners" not in existing["romance"] or not isinstance(existing["romance"]["ex_partners"], list):
                existing["romance"]["ex_partners"] = []
            if not any(e.get("name") == curr_p.get("name") for e in existing["romance"]["ex_partners"] if isinstance(e, dict)):
                existing["romance"]["ex_partners"].append(curr_p)

        existing["romance"]["status"] = "In a Relationship"
        existing["romance"]["current_partner"] = {
            "name": player_name,
            "role": role_label,
            "relationship_type": "Dating / Romantic Partner"
        }
    else:
        # Platonic track: if current partner was player, reset partner to None
        c_part = existing["romance"].get("current_partner")
        if c_part and (c_part.get("name") == "Player" or c_part.get("name") == resolve_player_character_name(contact, session_id=session_id)):
            existing["romance"]["current_partner"] = None
            existing["romance"]["status"] = "Single"

    # 3. Friends & Rivals
    if not existing.get("friends") or not existing.get("rivals"):
        f_list, r_list = generate_friends_and_rivals(contact, scenario=scenario, hash_val=hash_val)
        if not existing.get("friends"):
            existing["friends"] = f_list
        if not existing.get("rivals"):
            existing["rivals"] = r_list

    # 4. Register contactable student siblings in school_roster for high school scenarios
    from content.scenario_data import has_tag
    is_school = (
        has_tag(scenario, "high_school") or
        has_tag(scenario, "high_school_drama") or
        has_tag(scenario, "academy") or
        "school" in str(scenario).lower() or
        "high_school" in str(scenario).lower()
    )
    if is_school and session_id and not read_only:
        try:
            import db
            from mechanics.characters.rosters.school_roster import generate_sibling_student_peer
            roster = db.get_school_roster(session_id) or []
            existing_names = {str(r.get("name", "")).lower() for r in roster}
            new_recs = []
            for fam in family_tree:
                r_type = str(fam.get("relation", "")).lower()
                is_sib = any(k in r_type for k in ("sister", "brother", "sibling", "twin"))
                fam_name = str(fam.get("name", "")).strip()
                fam_grade = str(fam.get("grade", ""))
                if is_sib and fam_name and fam_name.lower() not in existing_names:
                    if fam_grade in ("Freshman", "Sophomore", "Junior", "Senior") or fam.get("is_contactable"):
                        rec = generate_sibling_student_peer(
                            session_id=session_id,
                            sibling_name=fam_name,
                            known_contact=contact,
                            scen_key=scenario,
                            grade_override=fam_grade,
                            role_override=fam.get("occupation", ""),
                            club_override=fam.get("club", ""),
                            gender=fam.get("gender", ""),
                            relation_type=r_type,
                            age_group_override=str(fam.get("age_group") or ""),
                        )
                        new_recs.append(rec)
                        existing_names.add(fam_name.lower())
            if new_recs:
                db.save_school_roster(session_id, new_recs)
        except Exception:
            pass

    # 5. Persist relations to DB and synchronize across all sibling contacts in the same household
    if session_id and not read_only:
        try:
            import db
            c_id = contact.get("id")
            if c_id:
                with db.get_conn() as conn:
                    conn.execute("UPDATE contacts SET relations_json = ? WHERE id = ?", (json.dumps(existing), c_id))

            for sibling in household.get("children", []):
                s_name = sibling.get("name", "")
                if s_name.lower() == name.lower():
                    continue
                s_first = sibling.get("first_name", "")
                sib_contact = db.get_contact(session_id, s_first.lower()) or db.get_contact(session_id, s_name.lower().replace(" ", "_"))
                if sib_contact and sib_contact.get("id") and sib_contact.get("id") != c_id:
                    sib_tree = build_family_tree_from_household(household, s_name, scenario=scenario)
                    s_rel = sib_contact.get("relations")
                    if not isinstance(s_rel, dict):
                        s_rel = {}
                    s_rel["family"] = sib_tree
                    _sib_solo_res = None
                    try:
                        from mechanics.world.locations.residences import is_adult_special_agent_contact, resolve_agent_residence_blueprint
                        from mechanics.world.locations.realty_catalog import is_anomalous_realty_scenario
                        _sib_src = sib_contact if is_adult_special_agent_contact(sib_contact) else None
                        if _sib_src is None and session_id and is_anomalous_realty_scenario(scenario):
                            from mechanics.characters.rosters.agent_roster import find_special_agent_by_name
                            _found_sib = find_special_agent_by_name(int(session_id), s_name, scen_key=scenario)
                            if _found_sib and not _found_sib.get("is_student_agent") and not is_student_age_group(_found_sib.get("age_group")):
                                _sib_src = _found_sib
                        if _sib_src is not None:
                            _sib_solo_res = resolve_agent_residence_blueprint(int(session_id or 0), _sib_src, scen_key=scenario)
                    except Exception:
                        _sib_solo_res = None
                    if _sib_solo_res:
                        s_rel["residence_location"] = _sib_solo_res["residence_display"]
                        s_rel["residence_node_id"] = _sib_solo_res["bedroom_node_id"]
                    elif household.get("residence_location"):
                        s_rel["residence_location"] = household["residence_location"]
                    if household.get("id"):
                        s_rel["household_id"] = household["id"]
                    with db.get_conn() as conn:
                        conn.execute("UPDATE contacts SET relations_json = ? WHERE id = ?", (json.dumps(s_rel), sib_contact["id"]))
        except Exception:
            pass

    return existing


def format_relations_for_disclosure(
    relations: dict,
    info_level: int = 1,
    debug_reveal: bool = False
) -> Dict[str, Any]:
    """
    Applies strict 3-tier progressive information disclosure to relations:
    - Level 1: Surface hints (Public marital/dating status, general friends/rivals hints).
      Family is completely locked.
    - Level 2: Friends and open rivals detailed. Family & secret affairs remain locked.
    - Level 3: Full unredacted family tree, parents, siblings, exes, and secret affairs.
    """
    if debug_reveal:
        info_level = 3

    output = {}

    # 1. Family Tree (Level 3 Required)
    if info_level >= 3:
        raw_members = relations.get("family", [])
        norm_members = []
        for m in raw_members:
            if isinstance(m, dict):
                m_copy = dict(m)
                if not m_copy.get("name"):
                    first = m_copy.get("first_name", "").strip()
                    last = m_copy.get("surname", "").strip()
                    m_copy["name"] = namegen.format_cultural_full_name(
                        first, last, gender=m_copy.get("gender", ""), use_patronymic=False
                    ).strip() or "Unknown"
                norm_members.append(m_copy)
            else:
                norm_members.append(m)
        output["family"] = {
            "revealed": True,
            "members": norm_members
        }
    else:
        output["family"] = {
            "revealed": False,
            "locked_message": "🔒 Family Tree & Lineage is guarded. (Requires Information Disclosure Level 3/3 or Confidant standing)"
        }

    # 2. Romantic Standing
    romance = relations.get("romance", {})
    current_partner = romance.get("current_partner")
    secret_partner = romance.get("secret_partner")
    ex_partners = romance.get("ex_partners", [])

    if info_level >= 3:
        output["romance"] = {
            "revealed": True,
            "status": romance.get("status", "Single"),
            "current_partner": current_partner,
            "secret_partner": secret_partner,
            "ex_partners": ex_partners
        }
    elif info_level >= 2:
        output["romance"] = {
            "revealed": True,
            "status": romance.get("status", "Single"),
            "current_partner": current_partner,
            "secret_partner": {"locked": True, "message": "🔒 Secret Affairs & Lovers (Requires Level 3)"} if secret_partner else None,
            "ex_partners": [{"locked": True, "message": f"🔒 {len(ex_partners)} Past Relationship(s) Recorded (Requires Level 3)"}] if ex_partners else []
        }
    else:
        # Level 1
        output["romance"] = {
            "revealed": False,
            "status": romance.get("status", "Single") if not secret_partner else "Unknown",
            "current_partner": {"name": "Known Partner", "role": "Public Knowledge"} if current_partner else None,
            "secret_partner": None,
            "ex_partners": []
        }

    # 3. Friends & Social Circle (Level 2 Required)
    friends = relations.get("friends", [])
    if info_level >= 2:
        output["friends"] = {
            "revealed": True,
            "members": friends
        }
    else:
        output["friends"] = {
            "revealed": False,
            "members": [{"name": f.get("name", "Classmate"), "role": f.get("role", "Acquaintance"), "closeness": "Known Associate"} for f in friends] if friends else []
        }

    # 4. Rivals & Grudges (Level 2 Required)
    rivals = relations.get("rivals", [])
    if info_level >= 2:
        output["rivals"] = {
            "revealed": True,
            "members": rivals
        }
    else:
        output["rivals"] = {
            "revealed": False,
            "members": [{"name": r.get("name", "Competitor"), "role": "Known Rival", "type": "Rumored Tension"} for r in rivals] if rivals else []
        }

    return output


def _retrieve_contextual_memories(
    query_text: str,
    memories: list,
    max_recent: int = 3,
    max_recalled: int = 2
) -> list[str]:
    """Dynamically substitutes older memories into the prompt budget when referenced by the player.
    Guarantees total returned memories <= (max_recent + max_recalled), preserving 0% net token increase.
    """
    if not memories:
        return []
    if len(memories) <= max_recent:
        return [str(m) for m in memories]

    recent_slice = memories[-max_recent:]
    recent_set = set(str(m) for m in recent_slice)
    older_mems = [m for m in memories if str(m) not in recent_set]

    if not older_mems or not query_text:
        return [str(m) for m in memories[-5:]]

    q_lower = query_text.lower()

    # Check if query contains recall / query indicators or distinctive event cues
    recall_cues = (
        "remember", "recall", "back when", "that time", "our first", "first time",
        "when we", "did you forget", "we once", "that night", "that day", "used to",
        "do you still", "don't you remember", "you remember"
    )
    is_recall_query = any(rc in q_lower for rc in recall_cues)

    # Extract significant search tokens (length >= 3, excluding common stop words)
    stopwords = {
        "the", "and", "that", "this", "with", "for", "have", "had", "was",
        "were", "what", "when", "where", "which", "who", "whom", "will", "would",
        "you", "your", "our", "are", "about", "from", "then", "them", "they",
        "she", "her", "his", "him", "just", "like", "some", "more", "also", "into"
    }
    raw_tokens = re.findall(r'[a-zA-Z]{3,}', q_lower)
    search_tokens = [t for t in raw_tokens if t not in stopwords]

    if not search_tokens and not is_recall_query:
        return [str(m) for m in memories[-5:]]

    min_score = 1 if is_recall_query else 2
    scored_candidates = []
    for m in older_mems:
        m_str = str(m)
        m_lower = m_str.lower()
        score = 0
        for token in search_tokens:
            if token in m_lower:
                score += 1
                if len(token) >= 5:
                    score += 1

        # Boost multi-word phrase matches from query
        for phrase in ("first kiss", "first time", "last night", "in the library", "in the bedroom", "stargazing", "courtyard"):
            if phrase in q_lower and phrase in m_lower:
                score += 3

        if score >= min_score:
            scored_candidates.append((score, m_str))

    if not scored_candidates:
        return [str(m) for m in memories[-5:]]

    # Sort by highest match score, breaking ties by order (more recent first)
    scored_candidates.sort(key=lambda x: x[0], reverse=True)
    recalled_mems = [f"[RECALLED PAST MOMENT]: {cand[1]}" for cand in scored_candidates[:max_recalled]]

    # Combine recalled + recent (max 2 recalled + 3 recent = max 5 items total)
    return recalled_mems + [str(m) for m in recent_slice]


def build_topic_aware_npc_context(
    contact: dict,
    actions: list = None,
    session_history: list = None,
    scenario: str = "fantasy"
) -> str:
    """
    Constructs an ultra-dense, token-efficient canon grounding block for an active dialogue partner.
    Dynamically gates personal background dossiers based on the player's action and conversation topic:
    - Family & Lineage (Parents, Siblings, exact composition)
    - Romantic History & Past Exes
    - Social Circle (Friends & Rivals)
    - Established Shared Milestones with the Player (Intimate Memories, Confessions, First Kiss, etc.)
    - Intimate Preferences (Sensitive spots, turn-ons, demeanor) during romantic/intimate scenes.
    """
    if not contact or not isinstance(contact, dict):
        return ""

    name = contact.get("name", "NPC")
    relations = contact.get("relations") or {}
    appr = contact.get("appearance") or {}

    # Extract action text and recent history for topic detection
    act_pieces = []
    if actions:
        if isinstance(actions, str):
            act_pieces.append(actions)
        elif isinstance(actions, (list, tuple)):
            for a in actions:
                if isinstance(a, dict):
                    act_pieces.append(str(a.get("label", "")) + " " + str(a.get("text", "")))
                else:
                    act_pieces.append(str(a))
        else:
            act_pieces.append(str(actions))
    if session_history and isinstance(session_history, list):
        for h in session_history[-2:]:
            if isinstance(h, dict):
                act_pieces.append(str(h.get("action_label", "")) + " " + str(h.get("action", "")))
            else:
                act_pieces.append(str(h))

    act_lower = " ".join(act_pieces).lower()

    sections = []

    # 1. Family & Lineage Topic
    family_kws = (
        "family", "parents", "parent", "father", "mother", "dad", "mom",
        "brother", "brothers", "sister", "sisters", "sibling", "siblings",
        "childhood", "upbringing", "home life", "grow up", "grew up",
        "lineage", "relative", "relatives", "household", "family brand"
    )
    if any(kw in act_lower for kw in family_kws):
        family = relations.get("family", [])
        if family:
            f_list = [m for m in family if "father" in m.get("relation", "").lower()]
            m_list = [m for m in family if "mother" in m.get("relation", "").lower()]
            sibs = [m for m in family if any(w in m.get("relation", "").lower() for w in ("sister", "brother", "sibling"))]

            f_str = f"{f_list[0].get('name')} ({f_list[0].get('occupation', 'Parent')})" if f_list else "Unknown"
            m_str = f"{m_list[0].get('name')} ({m_list[0].get('occupation', 'Parent')})" if m_list else "Unknown"

            sib_strs = []
            num_brothers = 0
            num_sisters = 0
            for s in sibs:
                rel = s.get("relation", "Sibling")
                s_name = s.get("name", s.get("first_name", "Sibling"))
                s_occ = s.get("occupation", "Student")
                if "brother" in rel.lower():
                    num_brothers += 1
                elif "sister" in rel.lower():
                    num_sisters += 1
                sib_strs.append(f"{s_name} [{rel} - {s_occ}]")

            sibs_formatted = ", ".join(sib_strs) if sib_strs else "None (Only child)"
            sections.append(
                f"  [CANON FAMILY & LINEAGE GROUNDING - {name}]:\n"
                f"  * Parents: Father: {f_str} | Mother: {m_str}\n"
                f"  * Siblings: {sibs_formatted} -> (COMPOSITION: EXACTLY {num_sisters} sister(s), {num_brothers} brother(s))\n"
                f"  * DIRECTIVE: Strictly adhere to this family structure. DO NOT invent non-existent siblings (e.g. {num_brothers} brothers) or alter parents."
            )

    # 2. Romantic History & Past Exes Topic
    romance_kws = (
        "ex", "exes", "dated", "dating", "past relationship", "past relationships",
        "past partner", "prior partner", "ex-boyfriend", "ex-girlfriend",
        "first kiss", "virginity", "who have you dated",
        "single", "taken", "boyfriend", "girlfriend", "partner", "current partner",
        "in a relationship", "relationship", "love life", "dating anyone",
        "seeing anyone", "crush", "significant other", "married", "spouse",
        "experience", "experienced", "suitor", "suitors", "handling guys", "handling girls",
        "turn on", "turn off", "turn-on", "turn-off", "desires", "kinks"
    )
    if any(kw in act_lower for kw in romance_kws):
        romance = relations.get("romance", {})
        if romance:
            status = romance.get("status", "Single")
            curr_p = romance.get("current_partner")
            curr_str = ""
            if curr_p and isinstance(curr_p, dict) and curr_p.get("name"):
                p_role = curr_p.get("role", "Partner")
                p_type = curr_p.get("relationship_type", "Dating")
                curr_str = f" | Current Partner: {curr_p.get('name')} ({p_role} - {p_type})"

            exes = romance.get("ex_partners", [])
            ex_strs = [f"{e.get('name')} ({e.get('role', 'Ex-Partner')})" for e in exes if isinstance(e, dict) and e.get("name")]
            ex_formatted = ", ".join(ex_strs) if ex_strs else "None (No prior relationships recorded)"
            ic_state = str(appr.get("intercourse_experience") or appr.get("predetermined_intercourse") or "virgin").strip().lower()
            sections.append(
                f"  [CANON ROMANCE & DATING HISTORY - {name}]:\n"
                f"  * Current Status: {status}{curr_str} | Past Ex-Partner(s): {ex_formatted} | Intercourse Experience: {ic_state}\n"
                f"  * DIRECTIVE: When asked about dating status, partners, relationship history, suitors, or sexual experience, strictly reference these canon records. If Intercourse Experience is 'virgin' and Past Ex-Partner(s) is 'None', {name} has NEVER had sexual partners, suitors, or bedroom experiences and MUST NEVER claim to have had them!"
            )

    # 3. Friends & Rivals Topic
    social_kws = (
        "friend", "friends", "best friend", "close friend", "inner circle",
        "rival", "rivals", "adversary", "competitor", "social circle", "class rep"
    )
    if any(kw in act_lower for kw in social_kws):
        friends = relations.get("friends", [])
        rivals = relations.get("rivals", [])
        fr_strs = [f"{f.get('name')} ({f.get('role', 'Friend')})" for f in friends if isinstance(f, dict) and f.get("name")]
        rv_strs = [f"{r.get('name')} ({r.get('role', 'Rival')})" for r in rivals if isinstance(r, dict) and r.get("name")]
        fr_formatted = ", ".join(fr_strs) if fr_strs else "None"
        rv_formatted = ", ".join(rv_strs) if rv_strs else "None"
        sections.append(
            f"  [CANON SOCIAL CIRCLE & RIVALS - {name}]:\n"
            f"  * Friends: {fr_formatted} | Rivals: {rv_formatted}\n"
            f"  * DIRECTIVE: Reference these specific friends and rivals when discussing peer relationships."
        )

    # 4. Established Shared Milestones & Recent Interactions with the Player
    from mechanics.intimacy import is_romantic_milestone_str
    mems = contact.get("intimate_memories") or (contact.get("appearance") or {}).get("intimate_memories") or []
    romantic_mems = [m for m in mems if not str(m).startswith("Past History:") and is_romantic_milestone_str(str(m))]

    recent_interactions = contact.get("recent_memories") or contact.get("rel_history") or (contact.get("appearance") or {}).get("recent_memories") or []
    if not recent_interactions:
        recent_interactions = [m for m in mems if not str(m).startswith("Past History:") and not is_romantic_milestone_str(str(m))]

    milestone_kws = (
        "remember when", "remember that", "last night", "our night", "our kiss",
        "our date", "first time we", "we kissed", "we slept", "intimate",
        "confession", "promise", "past memory", "memories with you", "between us"
    )
    is_intimate_action = any(
        ikw in act_lower for ikw in (
            "kiss", "hold", "touch", "caress", "bed", "bedroom", "sheets",
            "naked", "undress", "strip", "breast", "thigh", "whisper",
            "embrace", "cuddle", "lie down", "lay down", "intercourse", "oral", "anal"
        )
    )

    # 4A. General Shared Interactions (Capped strictly at latest 5 or 3 recent + up to 2 recalled)
    if recent_interactions:
        selected_recent = _retrieve_contextual_memories(act_lower, recent_interactions, max_recent=3, max_recalled=2)
        sections.append(
            f"  [RECENT SHARED INTERACTIONS & MEMORIES - {name}]:\n"
            f"  * Recent History: {'; '.join(selected_recent)}\n"
            f"  * DIRECTIVE: Maintain continuous, coherent recall of these shared interactions with the player."
        )

    # 4B. Romantic & Intimate Milestones (Injected when romantic context is active or during intimate scenes, max 5)
    if romantic_mems and (any(kw in act_lower for kw in milestone_kws) or is_intimate_action or contact.get("track") == "romantic"):
        selected_romantic = _retrieve_contextual_memories(act_lower, romantic_mems, max_recent=3, max_recalled=2)
        sections.append(
            f"  [ESTABLISHED SHARED MEMORIES WITH PLAYER - {name}]:\n"
            f"  * Romantic Milestones: {'; '.join(selected_romantic)}\n"
            f"  * DIRECTIVE: Maintain continuous, coherent recall of these established shared moments with the player."
        )

    # 5. Intimate Preferences & Sensitive Spots (Injected during intimate/romantic dialogue)
    sensitive_spots = appr.get("sensitive_spots")
    turn_ons = appr.get("turn_ons")
    is_intimacy_active = any(
        ikw in act_lower for ikw in (
            "kiss", "touch", "caress", "bed", "bedroom", "sheets", "naked",
            "undress", "strip", "breast", "thigh", "intimate", "oral", "intercourse", "anal"
        )
    )
    turns_revealed = (
        appr.get("turn_ons_revealed") or appr.get("sensitive_spots_revealed")
        or appr.get("intimate_revealed") or appr.get("all_revealed")
    )
    if is_intimacy_active and turns_revealed and (sensitive_spots or turn_ons):
        from mechanics.characters.persona import clean_attribute_list_string
        spots_str = clean_attribute_list_string(sensitive_spots) or "None"
        ons_str = clean_attribute_list_string(turn_ons) or "None"
        sections.append(
            f"  [INTIMATE PREFERENCES & SENSITIVE SPOTS - {name}]:\n"
            f"  * Sensitive Spots: {spots_str} | Turn-Ons: {ons_str}"
        )

    return "\n".join(sections)


def get_or_generate_family_tree(
    session_id: int,
    contact: Dict[str, Any],
    scenario: str = "fantasy",
) -> List[Dict[str, Any]]:
    """Returns materialized family members for `contact`, generating household relations if missing."""
    rel = (contact.get("relations") or {}) if isinstance(contact, dict) else {}
    if not rel.get("family"):
        try:
            rel = ensure_contact_relations(contact, session_id=session_id, scenario=scenario) or {}
        except Exception:
            rel = {}
    fam = rel.get("family")
    return list(fam) if isinstance(fam, list) else []


