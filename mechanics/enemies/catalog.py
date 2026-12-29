"""Cached Layer-2 catalog accessors over `content/json/enemies/`.

Pure Layer-2 module: zero direct imports from `db/`, `services/`, `api/`, or `fastapi`.
"""
from __future__ import annotations

import copy
import functools
from typing import Any, Mapping

from content.data_paths import load_enemies_catalog, register_catalog_cache_clear_hook
from localization import canonicalize_affix

DEFAULT_GENRE_FAMILY: str = "fantasy"
DEFAULT_ROLE_ID: str = "skirmisher"
DEFAULT_LINEAGE_ID: str = "humanoid"

_LEGACY_ARCHETYPE_FALLBACKS: dict[str, str] = {
    "toxic abomination": "brute",
    "archer": "marksman",
    "sniper": "marksman",
    "gunner": "marksman",
    "assassin": "stalker",
    "rogue": "stalker",
    "tank": "vanguard",
    "shieldbearer": "vanguard",
    "swarm": "swarmer",
    "healer": "support",
    "medic": "support",
}


def _normalize_key(raw: str | None) -> str:
    return " ".join(
        str(raw or "").strip().lower().replace("-", " ").replace("_", " ").split()
    )


def _normalize_snake(raw: str | None) -> str:
    return _normalize_key(raw).replace(" ", "_")


@functools.lru_cache(maxsize=1)
def _build_affix_lookup() -> dict[str, str]:
    affixes = load_enemies_catalog().get("affixes") or {}
    lookup: dict[str, str] = {}
    for affix_id in affixes:
        aid = str(affix_id)
        lookup[aid] = aid
        lookup[aid.lower()] = aid
        lookup[_normalize_key(aid)] = aid
    return lookup


@functools.lru_cache(maxsize=1)
def _build_legacy_archetype_map() -> dict[str, str]:
    roles = load_enemies_catalog().get("roles") or {}
    mapping: dict[str, str] = dict(_LEGACY_ARCHETYPE_FALLBACKS)
    # Register canonical role IDs and deterministic legacy bridges.
    # Insert "caster" before "support" so shared legacy label "Caster" resolves to "caster".
    ordered_role_ids: list[str] = []
    if "caster" in roles:
        ordered_role_ids.append("caster")
    for rid in roles:
        if rid != "caster" and rid != "support":
            ordered_role_ids.append(rid)
    if "support" in roles:
        ordered_role_ids.append("support")

    for rid in ordered_role_ids:
        role_data = roles.get(rid) or {}
        norm_rid = _normalize_key(rid)
        if norm_rid:
            mapping[norm_rid] = str(rid)
        for legacy_name in role_data.get("legacy_archetypes") or ():
            norm_leg = _normalize_key(str(legacy_name))
            if norm_leg and norm_leg not in mapping:
                mapping[norm_leg] = str(rid)
    return mapping


def _clear_derived_caches() -> None:
    _build_affix_lookup.cache_clear()
    _build_legacy_archetype_map.cache_clear()


register_catalog_cache_clear_hook(_clear_derived_caches)


def resolve_enemy_genre_family(scenario: str) -> str:
    """Resolve any scenario key, variant, or alias onto one of the 10 canonical genre families."""
    cat = load_enemies_catalog()
    meta: Mapping[str, Any] = cat.get("meta") or {}
    families = {str(g).strip().lower() for g in (meta.get("genre_families") or ())}
    aliases_raw = meta.get("scenario_aliases") or {}
    aliases = {str(k).strip().lower(): str(v).strip().lower() for k, v in aliases_raw.items()}

    raw = str(scenario or DEFAULT_GENRE_FAMILY).strip().lower()
    snake = _normalize_snake(raw)

    for candidate in (raw, snake):
        if candidate in aliases:
            target = aliases[candidate]
            if not families or target in families:
                return target
        if candidate in families:
            return candidate

    # Substring fallback matching enemy_profiles._resolve_enemy_scenario_key ordering.
    if any(tok in raw for tok in ("anomalous_incursions", "anomalous_high_school", "urban_anomalies", "urban_fantasy", "anomalous")):
        return "anomalous_incursions"
    if "slice_of_life" in raw or "slice" in raw:
        return "slice_of_life"
    if "dark_fantasy" in raw or "grimdark" in raw:
        return "dark_fantasy"
    if "isekai" in raw:
        return "isekai_fantasy"
    if "steampunk" in raw or "clockwork" in raw:
        return "steampunk"
    if "cyberpunk" in raw or "cyber" in raw:
        return "cyberpunk"
    if any(tok in raw for tok in ("sci_fi", "scifi", "space")):
        return "sci_fi"
    if any(tok in raw for tok in ("postapoc", "post_apoc", "apocalypse", "wasteland", "nuclear")):
        return "postapoc"
    if any(tok in raw for tok in ("high_school", "highschool", "school", "academy")):
        return "highschool"
    return DEFAULT_GENRE_FAMILY


def get_species(species_id: str) -> dict[str, Any] | None:
    """Return a deep copy of a species catalog entry by `species_id`, or `None` if absent."""
    key = str(species_id or "").strip()
    if not key:
        return None
    species_by_id = load_enemies_catalog().get("species_by_id") or {}
    entry = species_by_id.get(key)
    if entry is None:
        entry = species_by_id.get(key.lower())
    return copy.deepcopy(entry) if isinstance(entry, Mapping) else None


def get_role(role_id: str) -> dict[str, Any]:
    """Return a deep copy of a combat role entry, falling back cleanly to `skirmisher`."""
    roles = load_enemies_catalog().get("roles") or {}
    key = str(role_id or "").strip().lower()
    if key in roles:
        return copy.deepcopy(roles[key])
    mapped = map_legacy_archetype_to_role(role_id)
    if mapped in roles:
        return copy.deepcopy(roles[mapped])
    fallback_key = DEFAULT_ROLE_ID if DEFAULT_ROLE_ID in roles else next(iter(roles))
    return copy.deepcopy(roles[fallback_key])


def get_affix(affix_id: str) -> dict[str, Any] | None:
    """Return a deep copy of an affix entry with case, hyphen, underscore, and locale fallback."""
    raw = str(affix_id or "").strip()
    if not raw:
        return None
    affixes = load_enemies_catalog().get("affixes") or {}
    if raw in affixes:
        return copy.deepcopy(affixes[raw])
    lookup = _build_affix_lookup()
    for candidate in (raw.lower(), _normalize_key(raw)):
        canon_key = lookup.get(candidate)
        if canon_key and canon_key in affixes:
            return copy.deepcopy(affixes[canon_key])
    localized_canon = canonicalize_affix(raw)
    if localized_canon in affixes:
        return copy.deepcopy(affixes[localized_canon])
    norm_loc = _normalize_key(localized_canon)
    canon_key = lookup.get(norm_loc)
    if canon_key and canon_key in affixes:
        return copy.deepcopy(affixes[canon_key])
    return None


def get_lineage(lineage_id: str) -> dict[str, Any]:
    """Return a deep copy of a base lineage template, falling back cleanly to `humanoid`."""
    lineages = load_enemies_catalog().get("lineages") or {}
    key = _normalize_snake(lineage_id)
    if key in lineages:
        return copy.deepcopy(lineages[key])
    fallback_key = DEFAULT_LINEAGE_ID if DEFAULT_LINEAGE_ID in lineages else next(iter(lineages))
    return copy.deepcopy(lineages[fallback_key])


def list_species_for_genre(scenario: str) -> list[dict[str, Any]]:
    """Return deep copies of all species belonging to the scenario's resolved genre family."""
    family = resolve_enemy_genre_family(scenario)
    species_by_genre = load_enemies_catalog().get("species_by_genre") or {}
    return [copy.deepcopy(entry) for entry in (species_by_genre.get(family) or ())]


def get_pack_templates(scenario: str) -> list[dict[str, Any]]:
    """Return deep copies of encounter pack templates belonging to the scenario's genre family."""
    family = resolve_enemy_genre_family(scenario)
    packs = load_enemies_catalog().get("packs") or {}
    return [
        copy.deepcopy(pack)
        for pack in packs.values()
        if isinstance(pack, Mapping) and str(pack.get("genre_family") or "").strip().lower() == family
    ]


def map_legacy_archetype_to_role(archetype: str) -> str:
    """Map a legacy archetype string deterministically onto one of the 10 canonical role IDs."""
    norm = _normalize_key(archetype)
    if not norm:
        return DEFAULT_ROLE_ID
    return _build_legacy_archetype_map().get(norm, DEFAULT_ROLE_ID)


__all__ = [
    "DEFAULT_GENRE_FAMILY",
    "DEFAULT_LINEAGE_ID",
    "DEFAULT_ROLE_ID",
    "get_affix",
    "get_lineage",
    "get_pack_templates",
    "get_role",
    "get_species",
    "list_species_for_genre",
    "map_legacy_archetype_to_role",
    "resolve_enemy_genre_family",
]
