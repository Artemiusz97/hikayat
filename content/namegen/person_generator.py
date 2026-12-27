"""Cultural person-name generation, gender classification, and scenario role selection.

Belongs here: cultural name formatting, homonym filtering, and procedural person/role generators. Does not belong here: place/biome naming or faction lineup assembly.
"""
from __future__ import annotations

import random
import re
from typing import Any

from .person_names import (
    _ALL_FEMALE_NAMES,
    _ALL_MALE_NAMES,
    _DATA,
    _INDONESIAN_NON_PATRONYMIC_SURNAMES,
    infer_first_name_culture,
    infer_surname_culture,
    normalize_base_surname,
)


TAG_TO_NAMEGEN_KEY = {
    "modern": "default",
    "general_modern": "default",
    "anomalous_incursions": "default",
    "urban_fantasy": "default",
    "urban_anomalies": "default",
    "space": "sci_fi",
    "sci_fi": "sci_fi",
    "dark_fantasy": "dark_fantasy",
    "isekai": "isekai_fantasy",
    "isekai_fantasy": "isekai_fantasy",
    "high_school": "high_school_drama",
    "high_school_drama": "high_school_drama",
    "slice_of_life": "default",
    "post_apocalypse": "nuclear_post_apocalypse",
    "nuclear_post_apocalypse": "nuclear_post_apocalypse",
    "cyberpunk": "cyberpunk",
    "steampunk": "steampunk",
    "fantasy": "fantasy",
}


def get_scenario_cultures(scenario: str = "default") -> list[str]:
    """Returns the list of culture names available for a scenario, or empty list if none."""
    d = _get_scenario_data(scenario, "person")
    if isinstance(d, dict) and "cultures" in d and isinstance(d["cultures"], dict):
        return list(d["cultures"].keys())
    return []


def _get_scenario_data(scenario: str, category: str):
    scen = str(scenario or "fantasy").lower().strip()
    direct_key = TAG_TO_NAMEGEN_KEY.get(scen, scen)
    if direct_key in _DATA and category in _DATA[direct_key]:
        return _DATA[direct_key][category]

    try:
        from content.scenario_data import get_scenario
        scen_info = get_scenario(scen)
        base = scen_info.get("base_scenario")
        if base:
            base_key = TAG_TO_NAMEGEN_KEY.get(base, base)
            if base_key in _DATA and category in _DATA[base_key]:
                return _DATA[base_key][category]
        tags = scen_info.get("tags") or []
        matching = []
        for tag in tags:
            tag_key = TAG_TO_NAMEGEN_KEY.get(tag, tag)
            if tag_key in _DATA and category in _DATA[tag_key]:
                matching.append(tag_key)
        if matching:
            chosen = random.choice(matching)
            return _DATA[chosen][category]
    except Exception:
        pass

    if "fantasy" in _DATA and category in _DATA["fantasy"]:
        return _DATA["fantasy"][category]
    if "default" in _DATA and category in _DATA["default"]:
        return _DATA["default"][category]
    for s_key, s_val in _DATA.items():
        if isinstance(s_val, dict) and category in s_val:
            return s_val[category]
    return {} if category != "roles" else []


CULTURE_ALIASES = {
    "russian/ukrainian": ["russian", "ukrainian"],
    "ukrainian/russian": ["russian", "ukrainian"],
    "east_slavic": ["russian", "ukrainian"],
    "scandinavian": ["swedish", "norwegian", "danish"],
    "scandinavia": ["swedish", "norwegian", "danish"],
    "nordic": ["swedish", "norwegian", "danish"],
    "malay/indo": ["malay"],
    "malay_indo": ["malay"],
    "indonesian": ["malay"],
    "indo": ["malay"],
    "portuguese/brazil": ["portuguese"],
    "brazilian": ["portuguese"],
    "brazil": ["portuguese"],
    "dutch & flemish": ["dutch"],
    "dutch/flemish": ["dutch"],
    "flemish": ["dutch"],
    "persian/iranian": ["persian"],
    "iranian": ["persian"],
    "scot": ["scottish"],
}


def format_cultural_full_name(
    first_name: str,
    surname: str,
    first_culture: str = "",
    surname_culture: str = "",
    gender: str = "",
    deterministic_seed: str | None = None,
    use_patronymic: bool | None = None,
    rng: Any = None,
) -> str:
    """Formats a cultural name according to ethnic naming rules, gender inflections,
    patronymics, and native East Asian surname-first ordering."""
    if not surname:
        return first_name
    if not first_name:
        return surname

    s_clean = normalize_base_surname(surname.strip())
    f_clean = first_name.strip()

    is_female, is_male = _classify_namegen_gender(gender)
    if not is_female and not is_male:
        f_low = f_clean.lower()
        if f_low in _ALL_FEMALE_NAMES and f_low not in _ALL_MALE_NAMES:
            is_female = True

    s_cult = str(surname_culture or "").lower().strip() or infer_surname_culture(s_clean)
    f_cult = str(first_culture or "").lower().strip() or infer_first_name_culture(f_clean)

    # 1. Gendered surname inflections (grammatical gender follows the surname's culture)
    if is_female:
        if s_cult == "polish":
            if s_clean.endswith("ski"):
                s_clean = s_clean[:-3] + "ska"
            elif s_clean.endswith("cki"):
                s_clean = s_clean[:-3] + "cka"
            elif s_clean.endswith("dzki"):
                s_clean = s_clean[:-4] + "dzka"
        elif s_cult in ("russian", "slavic"):
            if s_clean.endswith(("ov", "ev", "in")):
                s_clean = s_clean + "a"
            elif s_clean.endswith("sky"):
                s_clean = s_clean[:-3] + "skaya"
        elif s_cult == "ukrainian":
            if s_clean.endswith("skyi"):
                s_clean = s_clean[:-4] + "ska"
        elif s_cult == "greek":
            if s_clean.endswith(("idis", "iadis")):
                s_clean = s_clean[:-2] + "ou"
            elif s_clean.endswith("akis"):
                s_clean = s_clean[:-1]
            elif s_clean.endswith("os"):
                s_clean = s_clean[:-2] + "ou"
        elif s_cult == "icelandic":
            if s_clean.endswith("sson"):
                s_clean = s_clean[:-4] + "sdottir"
            elif s_clean.endswith("son"):
                s_clean = s_clean[:-3] + "dottir"

    # 2. Malay & Indonesian patronymics (bin / binti)
    if s_cult == "malay":
        if use_patronymic is not None:
            include_patronymic = bool(use_patronymic)
        elif s_clean.lower() in _INDONESIAN_NON_PATRONYMIC_SURNAMES:
            include_patronymic = False
        elif deterministic_seed is not None:
            import hashlib
            h_val = int(hashlib.md5(str(deterministic_seed).encode("utf-8")).hexdigest(), 16)
            include_patronymic = (h_val % 2) == 0
        elif rng is not None:
            include_patronymic = (rng.random() < 0.5)
        else:
            include_patronymic = random.random() < 0.5
        if include_patronymic:
            particle = "binti" if is_female else "bin"
            return f"{f_clean} {particle} {s_clean}"
        return f"{f_clean} {s_clean}"

    # 3. East Asian & Vietnamese order
    east_asian_cultures = {"chinese", "japanese", "korean", "vietnamese"}
    if s_cult in east_asian_cultures:
        # Pure East Asian (both given name and surname are East Asian): Surname first
        if f_cult in east_asian_cultures:
            return f"{s_clean} {f_clean}"
        # Hybrid (e.g. English first + Chinese last): Western given name first
        return f"{f_clean} {s_clean}"

    # 4. Standard Western order (Given name first)
    return f"{f_clean} {s_clean}"


_HOMONYM_MODIFIER_TOKENS: frozenset[str] = frozenset({
    "long", "short", "tall", "high", "low", "deep", "wide", "broad", "narrow",
    "great", "grand", "big", "little", "small", "new", "old", "young",
    "north", "south", "east", "west", "upper", "lower", "inner", "outer",
    "front", "back", "central", "main", "mid", "middle", "far", "near",
    "dark", "bright", "light", "clear", "dim", "pale", "black", "white",
    "red", "green", "blue", "gray", "grey", "golden", "gold", "silver", "iron",
    "stone", "rock", "wood", "wooden", "glass", "brass", "copper", "bronze",
    "cold", "warm", "hot", "cool", "dry", "wet", "still", "silent", "quiet",
    "hidden", "lost", "open", "closed", "free", "safe", "cross", "royal",
})

_HOMONYM_PLACE_OBJECT_TOKENS: frozenset[str] = frozenset({
    "hall", "halls", "room", "rooms", "chamber", "chambers", "wing", "wings",
    "gate", "gates", "door", "doors", "wall", "walls", "tower", "towers",
    "bridge", "bridges", "court", "courts", "yard", "yards", "square",
    "street", "lane", "road", "way", "path", "alley", "walk", "cross", "crossing",
    "park", "garden", "gardens", "grove", "wood", "woods", "forest",
    "hill", "hills", "ridge", "peak", "cliff", "stone", "rock",
    "brook", "creek", "river", "lake", "pond", "well", "spring", "springs",
    "field", "fields", "meadow", "moor", "marsh", "dale", "glen", "vale",
    "bay", "cove", "port", "harbor", "haven", "point", "arch", "vault",
    "keep", "spire", "ward", "house", "mill", "forge", "bell", "post",
    "bank", "shore", "strand", "corridor", "lobby", "atrium", "plaza",
})


def is_spatial_or_object_homonym_name(name: str) -> bool:
    """Returns True when a two-token person name accidentally forms an English spatial/architectural phrase (e.g. 'Long Hall', 'West Wing', 'North Gate')."""
    if not name or not isinstance(name, str):
        return False
    tokens = [t.strip(".,'\"-").lower() for t in name.strip().split() if t.strip(".,'\"-")]
    if len(tokens) != 2:
        return False
    first_tok, second_tok = tokens[0], tokens[1]
    if first_tok == second_tok:
        return True
    if first_tok in _HOMONYM_MODIFIER_TOKENS and second_tok in _HOMONYM_PLACE_OBJECT_TOKENS:
        return True
    if first_tok in _HOMONYM_PLACE_OBJECT_TOKENS and second_tok in _HOMONYM_PLACE_OBJECT_TOKENS:
        return True
    return False


def _classify_namegen_gender(gender: str) -> tuple[bool, bool]:
    """Returns (is_female, is_male) accurately distinguishing words without substring collisions."""
    g = str(gender or "").lower().strip()
    if not g:
        return False, False
    if g in ("female", "woman", "girl", "feminine", "lady", "heroine", "tomboy", "f"):
        return True, False
    if g in ("male", "man", "boy", "masculine", "guy", "hero", "m"):
        return False, True
    is_female = bool(re.search(r"\b(female|woman|girl|feminine|lady|heroine|tomboy|she|her|hers)\b", g, re.IGNORECASE))
    if is_female:
        return True, False
    is_male = bool(re.search(r"\b(male|man|boy|masculine|guy|hero|he|him|his)\b", g, re.IGNORECASE))
    return False, is_male


def generate_person_name(
    scenario: str = "fantasy",
    gender: str = "",
    cross_culture_chance: float | None = None,
    culture_weights: dict[str, float] | None = None,
    culture: str | None = None,
    seed: int | str | None = None,
    player_gender: str = "",
    female_ratio: float | None = None,
    rng: Any = None,
    **kwargs: Any,
) -> str:
    if "scen_key" in kwargs and (scenario == "fantasy" or not scenario):
        scenario = str(kwargs.pop("scen_key") or "fantasy")
    if rng is None:
        rng = random.Random(seed) if seed is not None else random

    d = _get_scenario_data(scenario, "person")
    cultures = d.get("cultures") if isinstance(d, dict) else None
    if not cultures:
        def_p = _get_scenario_data("default", "person")
        if isinstance(def_p, dict) and "cultures" in def_p:
            scen_low = str(scenario or "").lower()
            if any(k in scen_low for k in ("school", "academy", "modern", "slice_of_life", "default", "anomalous", "urban_fantasy", "urban_anomalies")):
                cultures = def_p.get("cultures")
                if not isinstance(d, dict):
                    d = {}
                if "cross_culture_chance" not in d:
                    d["cross_culture_chance"] = def_p.get("cross_culture_chance", 0.25)
                if "culture_weights" not in d:
                    d["culture_weights"] = def_p.get("culture_weights")

    # Culture-segregated name generation (e.g. modern / slice-of-life)
    if cultures and isinstance(cultures, dict):
        culture_keys = list(cultures.keys())
        if culture_keys:
            # 1. Select the base culture (determines surname/heritage)
            if culture:
                c_clean = str(culture).lower().strip()
                if c_clean in cultures:
                    base_culture = c_clean
                elif c_clean in CULTURE_ALIASES:
                    candidates = [c for c in CULTURE_ALIASES[c_clean] if c in cultures]
                    base_culture = rng.choice(candidates) if candidates else rng.choice(culture_keys)
                else:
                    base_culture = rng.choice(culture_keys)
            else:
                active_weights = culture_weights if culture_weights is not None else d.get("culture_weights")
                if active_weights and isinstance(active_weights, dict):
                    default_w = 1.0 if culture_weights is None else 0.0
                    weights = [float(active_weights.get(k, default_w)) for k in culture_keys]
                    if sum(weights) <= 0:
                        weights = [1.0] * len(culture_keys)
                    base_culture = rng.choices(culture_keys, weights=weights, k=1)[0]
                else:
                    base_culture = rng.choice(culture_keys)

            base_pool = cultures.get(base_culture) or {}

            # 2. Determine first name culture (intra-cultural vs cross-cultural)
            eff_cross_chance = (
                cross_culture_chance
                if cross_culture_chance is not None
                else float(d.get("cross_culture_chance", 0.25))
            )

            other_cultures = [c for c in culture_keys if c != base_culture]
            if other_cultures and rng.random() < eff_cross_chance:
                # Cross-cultural given name roll
                active_weights = culture_weights if culture_weights is not None else d.get("culture_weights")
                if active_weights and isinstance(active_weights, dict):
                    default_w = 1.0 if culture_weights is None else 0.0
                    other_weights = [float(active_weights.get(k, default_w)) for k in other_cultures]
                    if sum(other_weights) <= 0:
                        other_weights = [1.0] * len(other_cultures)
                    first_culture = rng.choices(other_cultures, weights=other_weights, k=1)[0]
                else:
                    first_culture = rng.choice(other_cultures)
            else:
                first_culture = base_culture

            first_pool = cultures.get(first_culture) or base_pool

            # 3. Select gender-appropriate first name
            is_female, is_male = _classify_namegen_gender(gender)

            male_pool = first_pool.get("male") or []
            female_pool = first_pool.get("female") or []

            if is_female:
                pool = female_pool or ["Sarah"]
                resolved_gender = "female"
            elif is_male:
                pool = male_pool or ["Alex"]
                resolved_gender = "male"
            else:
                if male_pool and female_pool:
                    target_ratio = female_ratio
                    if target_ratio is None and player_gender:
                        try:
                            from content import scenario_data
                            target_ratio = scenario_data.get_npc_female_target_ratio(scenario, player_gender)
                        except Exception:
                            target_ratio = 0.5
                    if target_ratio is not None and abs(target_ratio - 0.5) > 1e-4:
                        pool = female_pool if (rng.random() < target_ratio) else male_pool
                    else:
                        pool = rng.choice([male_pool, female_pool])
                    resolved_gender = "female" if pool is female_pool else "male"
                elif female_pool:
                    pool = female_pool
                    resolved_gender = "female"
                else:
                    pool = male_pool or ["Alex"]
                    resolved_gender = "male"

            first = rng.choice(pool)

            # 4. Determine surname from base_pool
            scen_low = str(scenario or "").lower()
            if any(k in scen_low for k in ("school", "academy", "modern", "cyberpunk", "noir", "anomalous", "urban_fantasy", "urban_anomalies")):
                surname_chance = 1.0
            else:
                surname_chance = float(d.get("surname_chance", 1.0))

            last_list = base_pool.get("last") or []
            if last_list and rng.random() < surname_chance:
                raw_surname = rng.choice(last_list)
                candidate = format_cultural_full_name(
                    first_name=first,
                    surname=raw_surname,
                    first_culture=first_culture,
                    surname_culture=base_culture,
                    gender=resolved_gender,
                    rng=rng,
                    deterministic_seed=str(seed) if seed is not None else None,
                )
                for _ in range(8):
                    if not is_spatial_or_object_homonym_name(candidate):
                        break
                    first = rng.choice(pool)
                    raw_surname = rng.choice(last_list)
                    candidate = format_cultural_full_name(
                        first_name=first,
                        surname=raw_surname,
                        first_culture=first_culture,
                        surname_culture=base_culture,
                        gender=resolved_gender,
                        rng=rng,
                        deterministic_seed=str(seed) if seed is not None else None,
                    )
                return candidate
            return first

    # Standard flat pool fallback (fantasy, dark_fantasy, sci-fi, etc.)
    male_pool = d.get("male") or []
    female_pool = d.get("female") or []

    is_female, is_male = _classify_namegen_gender(gender)

    if is_female:
        pool = female_pool or ["Celestia"]
    elif is_male:
        pool = male_pool or ["Aldric"]
    else:
        if male_pool and female_pool:
            target_ratio = female_ratio
            if target_ratio is None and player_gender:
                try:
                    from content import scenario_data
                    target_ratio = scenario_data.get_npc_female_target_ratio(scenario, player_gender)
                except Exception:
                    target_ratio = 0.5
            if target_ratio is not None and abs(target_ratio - 0.5) > 1e-4:
                pool = female_pool if (rng.random() < target_ratio) else male_pool
            else:
                pool = rng.choice([male_pool, female_pool])
        else:
            pool = male_pool or female_pool or ["Aldric"]

    first = rng.choice(pool)
    scen_low = str(scenario or "").lower()
    if any(k in scen_low for k in ("school", "academy", "modern", "cyberpunk", "noir", "anomalous", "urban_fantasy", "urban_anomalies")):
        surname_chance = 1.0
    else:
        surname_chance = d.get("surname_chance", 0.5)
    last_list = d.get("last") or []
    if last_list and rng.random() < surname_chance:
        candidate = f"{first} {rng.choice(last_list)}"
        for _ in range(8):
            if not is_spatial_or_object_homonym_name(candidate):
                break
            first = rng.choice(pool)
            candidate = f"{first} {rng.choice(last_list)}"
        return candidate
    return first


def generate_person_name_with_surname(
    surname: str,
    scenario: str = "default",
    gender: str = "",
    cross_culture_chance: float | None = None,
    culture_weights: dict[str, float] | None = None,
    seed: int | str | None = None,
    player_gender: str = "",
    female_ratio: float | None = None,
    use_patronymic: bool | None = None,
) -> str:
    """Generates a first name matching a predetermined family surname with cultural coordination.
    - Surnames determine baseline family culture (e.g. Yamada -> Japanese, Kowalski -> Polish).
    - 75% intra-cultural given name / 25% cross-cultural given name (customizable via cross_culture_chance).
    - Respects East Asian surname-first ordering, gender inflections (e.g. Kowalska), and patronymics.
    """
    if not surname:
        return generate_person_name(scenario=scenario, gender=gender, seed=seed)

    rng = random.Random(seed) if seed is not None else random

    d = _get_scenario_data(scenario, "person")
    cultures = d.get("cultures") if isinstance(d, dict) else None
    if not cultures:
        def_p = _get_scenario_data("default", "person")
        if isinstance(def_p, dict) and "cultures" in def_p:
            cultures = def_p.get("cultures")
            if not isinstance(d, dict):
                d = {}
            if "culture_weights" not in d:
                d["culture_weights"] = def_p.get("culture_weights")

    if not cultures or not isinstance(cultures, dict):
        raw_first = generate_person_name(scenario=scenario, gender=gender, seed=seed).split()[0]
        return f"{raw_first} {surname}"

    culture_keys = list(cultures.keys())
    base_culture = infer_surname_culture(surname) or "english"
    if base_culture not in cultures:
        base_culture = "english" if "english" in cultures else culture_keys[0]

    base_pool = cultures.get(base_culture) or {}

    eff_cross_chance = (
        cross_culture_chance
        if cross_culture_chance is not None
        else float(d.get("cross_culture_chance", 0.25) if isinstance(d, dict) else 0.25)
    )

    other_cultures = [c for c in culture_keys if c != base_culture]
    if other_cultures and rng.random() < eff_cross_chance:
        active_weights = culture_weights if culture_weights is not None else (d.get("culture_weights") if isinstance(d, dict) else None)
        if active_weights and isinstance(active_weights, dict):
            default_w = 1.0 if culture_weights is None else 0.0
            other_weights = [float(active_weights.get(k, default_w)) for k in other_cultures]
            if sum(other_weights) <= 0:
                other_weights = [1.0] * len(other_cultures)
            first_culture = rng.choices(other_cultures, weights=other_weights, k=1)[0]
        else:
            first_culture = rng.choice(other_cultures)
    else:
        first_culture = base_culture

    first_pool = cultures.get(first_culture) or base_pool

    is_female, is_male = _classify_namegen_gender(gender)

    male_pool = first_pool.get("male") or []
    female_pool = first_pool.get("female") or []

    if is_female:
        pool = female_pool or ["Sarah"]
        resolved_gender = "female"
    elif is_male:
        pool = male_pool or ["Alex"]
        resolved_gender = "male"
    else:
        if male_pool and female_pool:
            target_ratio = female_ratio
            if target_ratio is None and player_gender:
                try:
                    from content import scenario_data
                    target_ratio = scenario_data.get_npc_female_target_ratio(scenario, player_gender)
                except Exception:
                    target_ratio = 0.5
            if target_ratio is not None and abs(target_ratio - 0.5) > 1e-4:
                pool = female_pool if (rng.random() < target_ratio) else male_pool
            else:
                pool = rng.choice([male_pool, female_pool])
            resolved_gender = "female" if pool is female_pool else "male"
        elif female_pool:
            pool = female_pool
            resolved_gender = "female"
        else:
            pool = male_pool or ["Alex"]
            resolved_gender = "male"

    first = rng.choice(pool)
    candidate = format_cultural_full_name(
        first_name=first,
        surname=surname,
        first_culture=first_culture,
        surname_culture=base_culture,
        gender=resolved_gender,
        rng=rng,
        deterministic_seed=str(seed) if seed is not None else None,
        use_patronymic=use_patronymic,
    )
    if is_spatial_or_object_homonym_name(candidate):
        safe_pool = [
            p for p in pool
            if not is_spatial_or_object_homonym_name(
                format_cultural_full_name(
                    first_name=p,
                    surname=surname,
                    first_culture=first_culture,
                    surname_culture=base_culture,
                    gender=resolved_gender,
                    rng=rng,
                    deterministic_seed=str(seed) if seed is not None else None,
                    use_patronymic=use_patronymic,
                )
            )
        ]
        if safe_pool:
            first = rng.choice(safe_pool)
            candidate = format_cultural_full_name(
                first_name=first,
                surname=surname,
                first_culture=first_culture,
                surname_culture=base_culture,
                gender=resolved_gender,
                rng=rng,
                deterministic_seed=str(seed) if seed is not None else None,
                use_patronymic=use_patronymic,
            )
    return candidate


def generate_npc_name(scenario: str = "fantasy", role: str = "", gender: str = "", **kwargs) -> str:
    """Generates an NPC person name (alias to generate_person_name, tolerating role, scen_key and kwargs)."""
    scen = str(kwargs.pop("scen_key", None) or scenario or "fantasy")
    return generate_person_name(scenario=scen, gender=gender, **kwargs)


def generate_role(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates a scenario-specific role/occupation/title from namegen_data.json."""
    roles = _get_scenario_data(scenario, "roles")
    if not isinstance(roles, list) or not roles:
        roles = _get_scenario_data("default", "roles")
    if not isinstance(roles, list) or not roles:
        roles = [
            "Former Classmate", "Academy Senior", "Town Guard", "Travelling Merchant",
            "Childhood Friend", "Fellow Adventurer", "Apprentice Specialist"
        ]

    if hash_val is not None:
        return roles[(hash_val * 17 + 13) % len(roles)]
    return random.choice(roles)


_ROLE_KEYWORDS_BY_AGE_GROUP: dict[str, tuple[str, ...]] = {
    "teen": (
        "student", "classmate", "peer", "senior", "junior", "freshman", "sophomore",
        "apprentice", "intern", "rookie", "novice", "trainee", "club", "childhood friend",
        "initiate", "acolyte", "scout", "courier", "helper", "assistant",
    ),
    "young_adult": (
        "apprentice", "trainee", "intern", "junior", "rookie", "barista", "clerk",
        "runner", "scout", "freelancer", "adventurer", "operative", "artist", "musician",
        "student", "grad", "specialist", "courier", "waiter", "waitress", "assistant",
    ),
    "adult": (
        "teacher", "professor", "instructor", "coach", "nurse", "doctor", "detective",
        "officer", "guard", "merchant", "shopkeeper", "manager", "engineer", "scientist",
        "researcher", "operative", "agent", "handler", "smith", "blacksmith", "alchemist",
        "healer", "physician", "chef", "bartender", "captain", "analyst", "curator",
    ),
    "middle_aged": (
        "principal", "director", "chief", "commander", "veteran", "owner", "proprietor",
        "professor", "doctor", "magistrate", "judge", "guildmaster", "merchant",
        "landlord", "landlady", "supervisor", "captain", "senior", "minister",
        "inspector", "warden", "overseer", "bartender", "innkeeper", "teacher",
    ),
    "elder": (
        "elder", "retired", "retiree", "veteran", "archmage", "sage", "grandmaster",
        "patriarch", "matriarch", "oracle", "prophet", "hermit", "emeritus",
        "keeper", "archivist", "curator", "mentor", "old", "venerable",
    ),
}

_FALLBACK_ROLES_BY_AGE_GROUP: dict[str, tuple[str, ...]] = {
    "teen": ("Fellow Student", "Club Member", "Former Classmate", "Academy Senior", "Apprentice"),
    "young_adult": ("Junior Associate", "Freelancer", "Local Regular", "Travelling Adventurer", "Former Classmate"),
    "adult": ("Local Professional", "Town Resident", "Shopkeeper", "Field Specialist", "Educator"),
    "middle_aged": ("Senior Specialist", "Shop Proprietor", "Veteran Advisor", "Department Head", "Town Elder"),
    "elder": ("Retired Veteran", "Village Elder", "Archivist", "Retired Educator", "Senior Patron"),
}


def generate_role_for_age_group(scenario: str = "fantasy", age_group: str = "young_adult", hash_val: int = None) -> str:
    """Selects a scenario role aligned with `age_group` (falling back cleanly to age-appropriate defaults)."""
    ag = str(age_group or "young_adult").strip().lower()
    if ag not in _ROLE_KEYWORDS_BY_AGE_GROUP:
        ag = "young_adult"
    raw_roles = _get_scenario_data(scenario, "roles")
    if not isinstance(raw_roles, list) or not raw_roles:
        raw_roles = _get_scenario_data("default", "roles")
    keywords = _ROLE_KEYWORDS_BY_AGE_GROUP[ag]
    matched: list[str] = []
    if isinstance(raw_roles, list):
        for r in raw_roles:
            r_str = str(r or "").strip()
            r_low = r_str.lower()
            if not r_str:
                continue
            if ag in ("adult", "middle_aged", "elder") and any(
                stu_tok in r_low for stu_tok in ("freshman", "sophomore", "classmate", "high school student")
            ):
                continue
            if ag == "teen" and any(
                old_tok in r_low for old_tok in ("retired", "retiree", "elder", "principal", "director", "professor", "veteran", "grandmaster")
            ):
                continue
            if any(kw in r_low for kw in keywords):
                matched.append(r_str)
    pool = matched if matched else list(_FALLBACK_ROLES_BY_AGE_GROUP[ag])
    if hash_val is not None:
        return pool[abs(int(hash_val) * 17 + 13) % len(pool)]
    return random.choice(pool)


def generate_neutral_npc(scenario: str = "fantasy", gender: str = "") -> dict:
    """Generates a nameless/neutral NPC package with name and role."""
    name = generate_person_name(scenario=scenario, gender=gender)
    role = generate_role(scenario=scenario)
    return {
        "name": name,
        "role": role,
        "gender": gender or "neutral"
    }
