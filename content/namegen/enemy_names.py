"""Procedural enemy name generator and generic-name detector across all 10 genre families.

Belongs here: Layer-1 enemy naming grammars, proper-name synthesis, localized role/epithet/affix formatting, and `is_generic_enemy_name_v2`. Does not belong here: SQLite persistence (`db/`), combat stat math (`mechanics/`), or delivery adapters (`api/`).
"""
from __future__ import annotations

import functools
import random
import re
from typing import Any, Mapping, Sequence

from content.data_paths import load_enemies_catalog, register_catalog_cache_clear_hook
from localization import translate_affix

_SUPPORTED_LANGUAGES: tuple[str, ...] = ("en", "pl", "ms", "de", "zh")

_GENRE_DEFAULT_CULTURE: dict[str, str] = {
    "fantasy": "goblinoid",
    "dark_fantasy": "gothic_undead",
    "isekai_fantasy": "arcane_fae",
    "sci_fi": "mech_serial",
    "cyberpunk": "cyber_callsign",
    "steampunk": "victorian_steam",
    "postapoc": "wasteland_slang",
    "highschool": "urban_modern",
    "slice_of_life": "urban_modern",
    "anomalous_incursions": "eldritch_anomaly",
}

# Standalone Layer-1 keyword set (mirrors legacy combat keywords without importing mechanics/).
_GENERIC_ENEMY_KEYWORDS: frozenset[str] = frozenset({
    "raider", "skirmisher", "bandit", "soldier", "guard", "grunt", "minion", "cultist",
    "thug", "warrior", "archer", "mage", "drone", "scout", "sentry", "hound", "wolf",
    "goblin", "orc", "skeleton", "zombie", "mutant", "specter", "golem", "construct",
    "beast", "swarm", "spider", "mercenary", "trooper", "enforcer", "peasant", "brigand",
    "pirate", "scavenger", "assassin", "operative", "parasite", "shade", "knight", "crawler",
    "fiend", "ghoul", "slime", "elemental", "abomination", "creature", "monster", "cyberhound",
    "debater", "bully", "monitor", "monger", "mutated", "feral", "automaton", "inquisitor",
    "penitent", "shaman", "bouncer", "collector", "punk", "hustler", "brawler",
    "brute", "marksman", "vanguard", "stalker", "caster", "support", "swarmer", "controller",
    "smasher", "sniper", "chemist", "corsair", "mech", "turret", "samurai", "netrunner",
    "fanatic", "zealot", "smuggler", "exorcist", "contractor", "arsonist",
})

_SUFFIX_DISAMBIGUATOR_RE: re.Pattern[str] = re.compile(r"\s+(?:#?\d+|[A-Z])$")
_CJK_RE: re.Pattern[str] = re.compile(r"[\u3400-\u9fff]")
_TIER1_2_CLAN_CHANCE: float = 0.65


def _normalize_language(language: str) -> str:
    lang = (language or "en").lower().strip()
    return lang if lang in _SUPPORTED_LANGUAGES else "en"


def _resolve_culture_key(
    species: Mapping[str, Any],
    scenario: str,
    meta: Mapping[str, Any],
    cultures: Mapping[str, Any],
) -> str:
    explicit = str(species.get("name_culture") or "").strip()
    if explicit and explicit in cultures:
        return explicit
    aliases = meta.get("scenario_aliases") if isinstance(meta.get("scenario_aliases"), Mapping) else {}
    scen_key = str(scenario or species.get("genre_family") or "fantasy").lower().strip()
    family = str(aliases.get(scen_key, scen_key)).lower().strip()
    fallback = _GENRE_DEFAULT_CULTURE.get(family, "goblinoid")
    if fallback in cultures:
        return fallback
    return next(iter(cultures), "goblinoid")


def _localize_species_name(species: Mapping[str, Any], lang: str) -> str:
    locales = species.get("locales") if isinstance(species.get("locales"), Mapping) else {}
    entry = locales.get(lang) or locales.get("en")
    if isinstance(entry, Mapping):
        val = str(entry.get("name") or "").strip()
        if val:
            return val
    elif isinstance(entry, str) and entry.strip():
        return entry.strip()
    return str(
        species.get("display_name")
        or species.get("name")
        or species.get("species_id")
        or species.get("id")
        or "Foe"
    ).strip()


def _localize_role_name(
    role: Mapping[str, Any],
    role_titles: Mapping[str, Any],
    lang: str,
) -> str:
    if not role:
        return ""
    role_id = str(role.get("role_id") or role.get("id") or "").lower().strip()
    if role_id and role_id in role_titles:
        title_entry = role_titles[role_id]
        if isinstance(title_entry, Mapping):
            localized = str(title_entry.get(lang) or title_entry.get("en") or "").strip()
            if localized:
                return localized
    locales = role.get("locales") if isinstance(role.get("locales"), Mapping) else {}
    entry = locales.get(lang) or locales.get("en")
    if isinstance(entry, Mapping):
        val = str(entry.get("name") or "").strip()
        if val:
            return val
    elif isinstance(entry, str) and entry.strip():
        return entry.strip()
    fallback = str(role.get("display_name") or role.get("name") or "").strip()
    if fallback:
        return fallback
    return role_id.replace("_", " ").title() if role_id else ""


def _localize_tier_prefix(tier: int, tier_prefixes: Mapping[str, Any], lang: str) -> str:
    entry = tier_prefixes.get(str(tier))
    if not isinstance(entry, Mapping):
        return ""
    return str(entry.get(lang) or entry.get("en") or "").strip()


def _localize_epithet(epithet_key: str, epithet_locales: Mapping[str, Any], lang: str) -> str:
    if not epithet_key:
        return ""
    entry = epithet_locales.get(epithet_key)
    if isinstance(entry, Mapping):
        localized = str(entry.get(lang) or entry.get("en") or "").strip()
        if localized:
            return localized
    return epithet_key.strip()


def _format_affixes(affixes: Sequence[str], lang: str) -> str:
    translated: list[str] = []
    for raw in affixes:
        token = str(raw or "").strip()
        if not token:
            continue
        loc = str(translate_affix(token, lang) or "").strip()
        if loc:
            translated.append(loc)
    return " ".join(translated)


def _join_clean(*parts: str) -> str:
    return " ".join(" ".join(p.split()) for p in parts if p and p.strip()).strip()


def _combine_species_and_role(species_name: str, role_name: str) -> str:
    if not role_name:
        return species_name
    if not species_name:
        return role_name
    if role_name.lower() in species_name.lower():
        return species_name
    # Skip appending role when species_name is already multi-word (or long CJK) to keep names concise.
    if _CJK_RE.search(species_name):
        if len(species_name.strip()) > 4:
            return species_name
    elif len(species_name.split()) >= 2:
        return species_name
    return _join_clean(species_name, role_name)


def _build_proper_name(
    culture_key: str,
    culture: Mapping[str, Any],
    local_rng: random.Random | Any,
) -> str:
    prefixes = list(culture.get("prefixes") or ["Vex"])
    roots = list(culture.get("roots") or [""])
    suffixes = list(culture.get("suffixes") or ["or"])
    prefix = str(local_rng.choice(prefixes))
    root = str(local_rng.choice(roots))
    suffix = str(local_rng.choice(suffixes))
    if culture_key == "urban_modern" and not root.strip():
        root = " "
    if culture_key == "mech_serial" and root.startswith("-") and len(suffix) > 1:
        raw = f"{prefix}{root}-{suffix}"
    else:
        raw = f"{prefix}{root}{suffix}"
    return " ".join(raw.strip().split())


def _is_sapient_species(species: Mapping[str, Any]) -> bool:
    cognition = species.get("cognition") if isinstance(species.get("cognition"), Mapping) else {}
    sapience = str(cognition.get("sapience") or "sapient").strip().lower()
    return sapience == "sapient"


def generate_enemy_name(
    species: dict[str, Any],
    role: dict[str, Any],
    tier_rank: int,
    *,
    affixes: Sequence[str] = (),
    scenario: str = "fantasy",
    biome: str = "",
    language: str = "en",
    is_proper_named: bool | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Generate a tier- and locale-aware procedural enemy name.

    Returns `{"display_name", "base_name", "title", "is_proper_named", "clan_or_tag"}`.
    """
    _ = biome  # Reserved for future biome-specific epithet/clan weighting.
    local_rng: Any = rng if rng is not None else random
    lang = _normalize_language(language)
    tier = max(1, min(5, int(tier_rank or 1)))

    catalog = load_enemies_catalog()
    meta = catalog.get("meta") if isinstance(catalog.get("meta"), Mapping) else {}
    grammars = catalog.get("name_grammars") if isinstance(catalog.get("name_grammars"), Mapping) else {}
    cultures = grammars.get("cultures") if isinstance(grammars.get("cultures"), Mapping) else {}
    role_titles = grammars.get("role_titles") if isinstance(grammars.get("role_titles"), Mapping) else {}
    tier_prefixes = grammars.get("tier_prefixes") if isinstance(grammars.get("tier_prefixes"), Mapping) else {}
    epithet_locales = grammars.get("epithet_locales") if isinstance(grammars.get("epithet_locales"), Mapping) else {}

    culture_key = _resolve_culture_key(species, scenario, meta, cultures)
    culture = cultures.get(culture_key) if isinstance(cultures.get(culture_key), Mapping) else {}

    species_name = _localize_species_name(species, lang)
    role_name = _localize_role_name(role, role_titles, lang)
    base_species_role = _combine_species_and_role(species_name, role_name)
    affix_str = _format_affixes(affixes, lang)
    is_sapient = _is_sapient_species(species)

    clans = [str(c).strip() for c in (culture.get("clans_or_tags") or []) if str(c).strip()]

    if is_proper_named is not None:
        use_proper = bool(is_proper_named)
    elif tier <= 2:
        use_proper = False
    elif tier == 3:
        use_proper = is_sapient and (local_rng.random() < 0.5)
    else:
        use_proper = True

    clan_or_tag = ""
    if use_proper:
        if clans:
            clan_or_tag = str(local_rng.choice(clans))
        if not is_sapient:
            designations = [str(d).strip() for d in (culture.get("designations") or []) if str(d).strip()]
            callsigns = [str(c).strip() for c in (culture.get("callsigns") or []) if str(c).strip()]
            designation = str(local_rng.choice(designations)) if designations else "ALPHA"
            callsign = str(local_rng.choice(callsigns)) if callsigns else "Dread"
            title = f"{designation} '{callsign}'"
            display_name = _join_clean(designation, f"'{callsign}'", species_name)
            return {
                "display_name": display_name,
                "base_name": species_name,
                "title": title,
                "is_proper_named": True,
                "clan_or_tag": clan_or_tag,
            }

        proper_name = _build_proper_name(culture_key, culture, local_rng)
        if tier >= 4:
            epithets = [str(e).strip() for e in (culture.get("epithets") or []) if str(e).strip()]
            epithet_key = str(local_rng.choice(epithets)) if epithets else ""
            epithet = _localize_epithet(epithet_key, epithet_locales, lang)
            head = _join_clean(proper_name, epithet)
            display_name = f"{head}, {species_name}" if species_name else head
            return {
                "display_name": display_name,
                "base_name": proper_name,
                "title": epithet,
                "is_proper_named": True,
                "clan_or_tag": clan_or_tag,
            }

        title = base_species_role
        display_name = f"{proper_name}, {title}" if title else proper_name
        return {
            "display_name": display_name,
            "base_name": proper_name,
            "title": title,
            "is_proper_named": True,
            "clan_or_tag": clan_or_tag,
        }

    # Generic descriptive templates: cap to at most 1 leading modifier for concise readability.
    if tier >= 3:
        tier_prefix = _localize_tier_prefix(tier, tier_prefixes, lang)
        if clans:
            clan_or_tag = str(local_rng.choice(clans))
        leading_mod = affix_str or tier_prefix
        display_name = _join_clean(leading_mod, base_species_role)
        return {
            "display_name": display_name,
            "base_name": base_species_role,
            "title": tier_prefix,
            "is_proper_named": False,
            "clan_or_tag": clan_or_tag,
        }

    if clans and local_rng.random() < _TIER1_2_CLAN_CHANCE:
        clan_or_tag = str(local_rng.choice(clans))
    if affix_str:
        leading_mod = affix_str
    elif clan_or_tag and len(species_name.split()) == 1 and not _CJK_RE.search(species_name):
        leading_mod = clan_or_tag
    else:
        leading_mod = ""
    display_name = _join_clean(leading_mod, base_species_role)
    return {
        "display_name": display_name,
        "base_name": base_species_role,
        "title": "",
        "is_proper_named": False,
        "clan_or_tag": clan_or_tag,
    }


def _collect_localized_names(entry: Mapping[str, Any], out: set[str]) -> None:
    locales = entry.get("locales")
    if not isinstance(locales, Mapping):
        return
    for loc_val in locales.values():
        if isinstance(loc_val, Mapping):
            name = str(loc_val.get("name") or "").strip().lower()
            if name:
                out.add(name)
        elif isinstance(loc_val, str) and loc_val.strip():
            out.add(loc_val.strip().lower())


@functools.lru_cache(maxsize=1)
def _generic_name_patterns() -> tuple[re.Pattern[str] | None, tuple[str, ...], frozenset[str]]:
    raw_terms: set[str] = {kw.lower() for kw in _GENERIC_ENEMY_KEYWORDS}
    catalog = load_enemies_catalog()

    species_by_id = catalog.get("species_by_id") if isinstance(catalog.get("species_by_id"), Mapping) else {}
    for sp in species_by_id.values():
        if not isinstance(sp, Mapping):
            continue
        disp = str(sp.get("display_name") or "").strip().lower()
        if disp:
            raw_terms.add(disp)
        for legacy_name in sp.get("legacy_template_names") or ():
            clean_legacy = str(legacy_name or "").strip().lower()
            if clean_legacy:
                raw_terms.add(clean_legacy)
        _collect_localized_names(sp, raw_terms)

    roles = catalog.get("roles") if isinstance(catalog.get("roles"), Mapping) else {}
    for role_id, role_data in roles.items():
        clean_rid = str(role_id or "").strip().lower().replace("_", " ")
        if clean_rid:
            raw_terms.add(clean_rid)
        if not isinstance(role_data, Mapping):
            continue
        disp = str(role_data.get("display_name") or "").strip().lower()
        if disp:
            raw_terms.add(disp)
        for legacy_arch in role_data.get("legacy_archetypes") or ():
            clean_arch = str(legacy_arch or "").strip().lower()
            if clean_arch:
                raw_terms.add(clean_arch)
        _collect_localized_names(role_data, raw_terms)

    grammars = catalog.get("name_grammars") if isinstance(catalog.get("name_grammars"), Mapping) else {}
    role_titles = grammars.get("role_titles") if isinstance(grammars.get("role_titles"), Mapping) else {}
    for title_map in role_titles.values():
        if not isinstance(title_map, Mapping):
            continue
        for loc_title in title_map.values():
            clean_title = str(loc_title or "").strip().lower()
            if clean_title:
                raw_terms.add(clean_title)

    word_terms: list[str] = []
    cjk_terms: list[str] = []
    exact_terms: set[str] = set()
    for term in raw_terms:
        if not term:
            continue
        exact_terms.add(term)
        if _CJK_RE.search(term):
            if len(term) >= 2:
                cjk_terms.append(term)
        else:
            word_terms.append(term)

    word_terms.sort(key=len, reverse=True)
    cjk_terms.sort(key=len, reverse=True)
    word_re: re.Pattern[str] | None = None
    if word_terms:
        joined = "|".join(re.escape(t) for t in word_terms)
        word_re = re.compile(rf"(?<!\w)(?:{joined})(?!\w)", re.IGNORECASE)
    return word_re, tuple(cjk_terms), frozenset(exact_terms)


register_catalog_cache_clear_hook(_generic_name_patterns.cache_clear)


def is_generic_enemy_name_v2(name_or_enemy: str | Mapping[str, Any]) -> bool:
    """Return True if an enemy record or name represents a generic troop/monster rather than a proper-named individual.

    Checks an explicit `is_proper_named` flag first when given a mapping; otherwise falls back to
    word-boundary matching against species display names, role labels, localized names, and generic keywords.
    """
    raw_name: Any = ""
    if isinstance(name_or_enemy, Mapping):
        if "is_proper_named" in name_or_enemy and name_or_enemy["is_proper_named"] is not None:
            return not bool(name_or_enemy["is_proper_named"])
        raw_name = (
            name_or_enemy.get("display_name")
            or name_or_enemy.get("name")
            or name_or_enemy.get("base_name")
            or ""
        )
    else:
        raw_name = name_or_enemy

    if not raw_name or not isinstance(raw_name, str):
        return True

    stripped = raw_name.strip()
    if not stripped:
        return True

    clean = _SUFFIX_DISAMBIGUATOR_RE.sub("", stripped).lower()
    word_re, cjk_terms, exact_terms = _generic_name_patterns()
    if clean in exact_terms:
        return True
    if word_re is not None and word_re.search(clean):
        return True
    if any(term in clean for term in cjk_terms):
        return True
    return False


__all__ = [
    "generate_enemy_name",
    "is_generic_enemy_name_v2",
]
