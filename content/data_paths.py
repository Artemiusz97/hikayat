"""Central path constants and cached loaders for Hikayat's static JSON content."""
from __future__ import annotations

import copy
import functools
import json
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List

REPO_ROOT: Path = Path(__file__).resolve().parent.parent
DATA_DIR: Path = REPO_ROOT / "data"
CONTENT_DIR: Path = REPO_ROOT / "content"
JSON_DIR: Path = CONTENT_DIR / "json"

CAMPAIGNS_DIR: Path = JSON_DIR / "campaigns"
CHARACTERS_DIR: Path = JSON_DIR / "characters"
LOCATIONS_DIR: Path = JSON_DIR / "locations"
NARRATIVE_DIR: Path = JSON_DIR / "narrative"
LORE_DIR: Path = JSON_DIR / "lore"
WORLD_DIR: Path = JSON_DIR / "world"

# Campaigns
GENRES_PATH: Path = CAMPAIGNS_DIR / "genres.json"
SCENARIOS_PATH: Path = CAMPAIGNS_DIR / "scenarios.json"
STARTING_HOOKS_DIR: Path = CAMPAIGNS_DIR / "starting_hooks"

# Characters
CLASS_TEMPLATES_DIR: Path = CHARACTERS_DIR / "classes"
ANOMALOUS_STARTER_CLASSES_PATH: Path = CHARACTERS_DIR / "anomalous_starter_classes.json"
CLASS_WEAPON_LOCALES_PATH: Path = CHARACTERS_DIR / "class_weapon_locales.json"
STARTING_WEAPONS_PATH: Path = CHARACTERS_DIR / "starting_weapons.json"
NAMEGEN_DATA_PATH: Path = CHARACTERS_DIR / "namegen_data.json"

# Locations
LOCATIONS_SEED_DIR: Path = LOCATIONS_DIR / "seeds"
FOLKLORE_VILLAGES_PATH: Path = LOCATIONS_DIR / "folklore_villages.json"
ANOMALOUS_SITES_DIR: Path = LOCATIONS_DIR / "anomalous_sites"
DYNAMIC_REALM_TEMPLATES_PATH: Path = LOCATIONS_DIR / "dynamic_realm_templates.json"

# Narrative
QUEST_ENGINES_PATH: Path = NARRATIVE_DIR / "quest_engines.json"
CAMPAIGN_STORYLETS_PATH: Path = NARRATIVE_DIR / "campaign_storylets.json"
WORLD_EVENTS_PATH: Path = NARRATIVE_DIR / "world_events.json"
HIGH_SCHOOL_SEMESTER_ARCS_PATH: Path = NARRATIVE_DIR / "high_school_semester_arcs.json"

# World
CALENDAR_WEATHER_PATH: Path = WORLD_DIR / "calendar_weather.json"
FESTIVALS_PATH: Path = WORLD_DIR / "festivals.json"
SEASONAL_MECHANICS_PATH: Path = WORLD_DIR / "seasonal_mechanics.json"

# Lore
FOLKLORE_CODEX_DIR: Path = LORE_DIR / "folklore_codex"
ENTITY_PATRONS_PATH: Path = LORE_DIR / "entity_patrons.json"
ANOMALY_PROCEDURAL_POOLS_PATH: Path = LORE_DIR / "anomaly_procedural_pools.json"

DIRECTORY_CATALOG_KEYS: FrozenSet[str] = frozenset({
    "class_templates",
    "locations_seed",
    "anomalous_sites",
    "folklore_codex",
    "starting_hooks",
})

ALL_CATALOG_PATHS: Dict[str, Path] = {
    "genres": GENRES_PATH,
    "scenarios": SCENARIOS_PATH,
    "starting_hooks": STARTING_HOOKS_DIR,
    "class_templates": CLASS_TEMPLATES_DIR,
    "anomalous_starter_classes": ANOMALOUS_STARTER_CLASSES_PATH,
    "class_weapon_locales": CLASS_WEAPON_LOCALES_PATH,
    "starting_weapons": STARTING_WEAPONS_PATH,
    "namegen_data": NAMEGEN_DATA_PATH,
    "locations_seed": LOCATIONS_SEED_DIR,
    "folklore_villages": FOLKLORE_VILLAGES_PATH,
    "anomalous_sites": ANOMALOUS_SITES_DIR,
    "dynamic_realm_templates": DYNAMIC_REALM_TEMPLATES_PATH,
    "quest_engines": QUEST_ENGINES_PATH,
    "campaign_storylets": CAMPAIGN_STORYLETS_PATH,
    "world_events": WORLD_EVENTS_PATH,
    "high_school_semester_arcs": HIGH_SCHOOL_SEMESTER_ARCS_PATH,
    "calendar_weather": CALENDAR_WEATHER_PATH,
    "festivals": FESTIVALS_PATH,
    "seasonal_mechanics": SEASONAL_MECHANICS_PATH,
    "folklore_codex": FOLKLORE_CODEX_DIR,
    "entity_patrons": ENTITY_PATRONS_PATH,
    "anomaly_procedural_pools": ANOMALY_PROCEDURAL_POOLS_PATH,
}


def catalog_path(key: str) -> Path:
    """Return the file or directory Path for a canonical static JSON catalog key."""
    if key not in ALL_CATALOG_PATHS:
        raise KeyError(f"Unknown catalog key: {key!r}")
    return ALL_CATALOG_PATHS[key]


def _read_json_file(path: Path) -> Any:
    """Read and parse a UTF-8 JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


def _load_scenario_catalog_dir(directory: Path) -> Dict[str, Any]:
    """Assemble a scenario-keyed catalog dict from per-scenario JSON files and `_aliases.json`."""
    if not directory.is_dir():
        raise FileNotFoundError(f"Catalog directory not found: {directory}")

    meta_path = directory / "_meta.json"
    preferred_order: List[str] = []
    if meta_path.is_file():
        meta_raw = _read_json_file(meta_path)
        if isinstance(meta_raw, dict):
            preferred_order = [str(k) for k in (meta_raw.get("order") or [])]

    aliases_path = directory / "_aliases.json"
    aliases: Dict[str, str] = {}
    if aliases_path.is_file():
        aliases_raw = _read_json_file(aliases_path)
        if not isinstance(aliases_raw, dict):
            raise ValueError(f"Expected dict in {aliases_path}")
        aliases = {str(k): str(v) for k, v in aliases_raw.items()}

    canonical: Dict[str, Any] = {}
    for file_path in sorted(directory.glob("*.json")):
        if file_path.name.startswith("_"):
            continue
        canonical[file_path.stem] = _read_json_file(file_path)

    for alias_key, target_key in aliases.items():
        if target_key not in canonical:
            raise KeyError(
                f"Alias {alias_key!r} references missing target {target_key!r} in {directory}"
            )

    result: Dict[str, Any] = {}
    for key in preferred_order:
        if key in canonical:
            result[key] = canonical[key]
        elif key in aliases:
            # Deep-copy alias entries so scenario-specific in-memory tweaks never cross-contaminate.
            result[key] = copy.deepcopy(canonical[aliases[key]])

    for key in sorted(canonical):
        if key not in result:
            result[key] = canonical[key]

    for alias_key, target_key in aliases.items():
        if alias_key not in result:
            result[alias_key] = copy.deepcopy(canonical[target_key])

    return result


@functools.lru_cache(maxsize=1)
def load_locations_seed_catalog() -> Dict[str, Any]:
    """Load and cache the assembled locations seed catalog from `content/json/locations/seeds/`."""
    return _load_scenario_catalog_dir(LOCATIONS_SEED_DIR)


@functools.lru_cache(maxsize=1)
def load_class_templates_catalog() -> Dict[str, Any]:
    """Load and cache the assembled class templates catalog from `content/json/characters/classes/`."""
    return _load_scenario_catalog_dir(CLASS_TEMPLATES_DIR)


@functools.lru_cache(maxsize=1)
def load_folklore_codex_catalog() -> Dict[str, Any]:
    """Load and cache the assembled folklore codex catalog from `content/json/lore/folklore_codex/`."""
    if not FOLKLORE_CODEX_DIR.is_dir():
        raise FileNotFoundError(f"Folklore codex directory not found: {FOLKLORE_CODEX_DIR}")

    meta = _read_json_file(FOLKLORE_CODEX_DIR / "_meta.json")
    taboo_locales = _read_json_file(FOLKLORE_CODEX_DIR / "taboo_locales.json")
    traditions = list(meta.get("traditions") or [])
    entries: List[Dict[str, Any]] = []
    for trad in traditions:
        trad_key = str(trad.get("key") or "").strip()
        if not trad_key:
            continue
        chunk_path = FOLKLORE_CODEX_DIR / f"{trad_key}.json"
        chunk = _read_json_file(chunk_path)
        if not isinstance(chunk, list):
            raise ValueError(f"Expected list of entries in {chunk_path}")
        entries.extend(chunk)

    return {
        "version": meta.get("version"),
        "traditions": traditions,
        "entries": entries,
        "taboo_locales": taboo_locales,
    }


@functools.lru_cache(maxsize=1)
def load_anomalous_sites_catalog() -> Dict[str, Any]:
    """Load and cache the assembled anomalous sites catalog from `content/json/locations/anomalous_sites/`."""
    if not ANOMALOUS_SITES_DIR.is_dir():
        raise FileNotFoundError(f"Anomalous sites directory not found: {ANOMALOUS_SITES_DIR}")

    meta = _read_json_file(ANOMALOUS_SITES_DIR / "_meta.json")
    if not isinstance(meta, dict):
        raise ValueError(f"Expected dict in {ANOMALOUS_SITES_DIR / '_meta.json'}")

    site_order = [str(sid) for sid in (meta.get("_site_order") or [])]
    result: Dict[str, Any] = {}
    for key, val in meta.items():
        if not str(key).startswith("_"):
            result[key] = val

    merged_sites: Dict[str, Any] = {}
    for file_path in sorted(ANOMALOUS_SITES_DIR.glob("*.json")):
        if file_path.name.startswith("_"):
            continue
        group = _read_json_file(file_path)
        if not isinstance(group, dict):
            raise ValueError(f"Expected dict of sites in {file_path}")
        for sid, spec in group.items():
            if sid in merged_sites:
                raise ValueError(f"Duplicate anomalous site ID {sid!r} in {file_path}")
            merged_sites[sid] = spec

    ordered_sites: Dict[str, Any] = {}
    for sid in site_order:
        if sid in merged_sites:
            ordered_sites[sid] = merged_sites[sid]
    for sid, spec in merged_sites.items():
        if sid not in ordered_sites:
            ordered_sites[sid] = spec

    result["sites"] = ordered_sites
    return result


@functools.lru_cache(maxsize=1)
def load_calendar_weather_catalog() -> Dict[str, Any]:
    """Load and cache the static calendar, seasons, and weather catalog."""
    return _read_json_file(CALENDAR_WEATHER_PATH)


@functools.lru_cache(maxsize=1)
def load_festivals_catalog() -> Dict[str, Any]:
    """Load and cache the static multi-layer festivals and seasonal events catalog."""
    return _read_json_file(FESTIVALS_PATH)


@functools.lru_cache(maxsize=1)
def load_seasonal_mechanics_catalog() -> Dict[str, Any]:
    """Load and cache the static seasonal combat, stealth, comfort, spawn, and shop catalog."""
    return _read_json_file(SEASONAL_MECHANICS_PATH)


@functools.lru_cache(maxsize=1)
def load_high_school_semester_arcs_catalog() -> Dict[str, Any]:
    """Load and cache the static 8-plot high school semester arcs catalog."""
    return _read_json_file(HIGH_SCHOOL_SEMESTER_ARCS_PATH)


@functools.lru_cache(maxsize=1)
def load_starting_hooks_catalog() -> Dict[str, List[Dict[str, Any]]]:
    """Load and cache the assembled starting hooks catalog from `content/json/campaigns/starting_hooks/`."""
    if not STARTING_HOOKS_DIR.is_dir():
        raise FileNotFoundError(f"Starting hooks directory not found: {STARTING_HOOKS_DIR}")

    meta_path = STARTING_HOOKS_DIR / "_meta.json"
    preferred_order: List[str] = []
    if meta_path.is_file():
        meta_raw = _read_json_file(meta_path)
        if isinstance(meta_raw, dict):
            preferred_order = [str(k) for k in (meta_raw.get("order") or [])]

    aliases_path = STARTING_HOOKS_DIR / "_aliases.json"
    aliases: Dict[str, str] = {}
    if aliases_path.is_file():
        aliases_raw = _read_json_file(aliases_path)
        if not isinstance(aliases_raw, dict):
            raise ValueError(f"Expected dict in {aliases_path}")
        aliases = {str(k): str(v) for k, v in aliases_raw.items()}

    raw_by_stem: Dict[str, Any] = {}
    for file_path in sorted(STARTING_HOOKS_DIR.glob("*.json")):
        if file_path.name.startswith("_"):
            continue
        raw_by_stem[file_path.stem] = _read_json_file(file_path)

    canonical: Dict[str, List[Dict[str, Any]]] = {}

    def _resolve_stem(stem: str, visiting: set[str]) -> List[Dict[str, Any]]:
        if stem in canonical:
            return canonical[stem]
        if stem in visiting:
            raise ValueError(f"Cyclic starting_hooks include detected at {stem!r}")
        if stem not in raw_by_stem:
            raise KeyError(f"Missing starting_hooks source {stem!r} in {STARTING_HOOKS_DIR}")

        visiting.add(stem)
        raw = raw_by_stem[stem]
        resolved: List[Dict[str, Any]] = []
        seen_ids: set[str] = set()

        def _append_hook(entry: Any) -> None:
            if not isinstance(entry, dict):
                raise ValueError(f"Expected hook dict in {stem!r}")
            hid = str(entry.get("id") or "").strip()
            if hid and hid in seen_ids:
                return
            if hid:
                seen_ids.add(hid)
            resolved.append(copy.deepcopy(entry))

        if isinstance(raw, list):
            for item in raw:
                _append_hook(item)
        elif isinstance(raw, dict):
            for inc_stem in raw.get("include") or []:
                for inc_item in _resolve_stem(str(inc_stem), visiting):
                    _append_hook(inc_item)
            for item in raw.get("hooks") or []:
                _append_hook(item)
        else:
            raise ValueError(f"Expected list or dict in {STARTING_HOOKS_DIR / f'{stem}.json'}")

        visiting.remove(stem)
        canonical[stem] = resolved
        return resolved

    for stem in sorted(raw_by_stem):
        _resolve_stem(stem, set())

    for alias_key, target_key in aliases.items():
        if target_key not in canonical:
            raise KeyError(
                f"Alias {alias_key!r} references missing target {target_key!r} in {STARTING_HOOKS_DIR}"
            )

    result: Dict[str, List[Dict[str, Any]]] = {}
    for key in preferred_order:
        if key in canonical:
            result[key] = canonical[key]
        elif key in aliases:
            result[key] = copy.deepcopy(canonical[aliases[key]])

    for key in sorted(canonical):
        if key not in result:
            result[key] = canonical[key]

    for alias_key, target_key in aliases.items():
        if alias_key not in result:
            result[alias_key] = copy.deepcopy(canonical[target_key])

    return result


_CATALOG_CLEAR_HOOKS: List[Callable[[], None]] = []


def register_catalog_cache_clear_hook(hook: Callable[[], None]) -> None:
    """Register a zero-arg cache reset callback invoked by `clear_catalog_caches()`."""
    if callable(hook) and hook not in _CATALOG_CLEAR_HOOKS:
        _CATALOG_CLEAR_HOOKS.append(hook)


def clear_catalog_caches() -> None:
    """Clear all `@functools.lru_cache` directory-merging loaders and registered secondary caches."""
    load_locations_seed_catalog.cache_clear()
    load_class_templates_catalog.cache_clear()
    load_folklore_codex_catalog.cache_clear()
    load_anomalous_sites_catalog.cache_clear()
    load_calendar_weather_catalog.cache_clear()
    load_festivals_catalog.cache_clear()
    load_seasonal_mechanics_catalog.cache_clear()
    load_high_school_semester_arcs_catalog.cache_clear()
    load_starting_hooks_catalog.cache_clear()
    for hook in list(_CATALOG_CLEAR_HOOKS):
        try:
            hook()
        except Exception:
            pass


__all__ = [
    "ALL_CATALOG_PATHS",
    "ANOMALOUS_SITES_DIR",
    "ANOMALOUS_STARTER_CLASSES_PATH",
    "ANOMALY_PROCEDURAL_POOLS_PATH",
    "CALENDAR_WEATHER_PATH",
    "CAMPAIGNS_DIR",
    "CAMPAIGN_STORYLETS_PATH",
    "CHARACTERS_DIR",
    "CLASS_TEMPLATES_DIR",
    "CLASS_WEAPON_LOCALES_PATH",
    "CONTENT_DIR",
    "DATA_DIR",
    "DIRECTORY_CATALOG_KEYS",
    "DYNAMIC_REALM_TEMPLATES_PATH",
    "ENTITY_PATRONS_PATH",
    "FESTIVALS_PATH",
    "FOLKLORE_CODEX_DIR",
    "FOLKLORE_VILLAGES_PATH",
    "GENRES_PATH",
    "HIGH_SCHOOL_SEMESTER_ARCS_PATH",
    "JSON_DIR",
    "LOCATIONS_DIR",
    "LOCATIONS_SEED_DIR",
    "LORE_DIR",
    "NAMEGEN_DATA_PATH",
    "NARRATIVE_DIR",
    "QUEST_ENGINES_PATH",
    "REPO_ROOT",
    "SCENARIOS_PATH",
    "SEASONAL_MECHANICS_PATH",
    "STARTING_HOOKS_DIR",
    "STARTING_WEAPONS_PATH",
    "WORLD_DIR",
    "WORLD_EVENTS_PATH",
    "catalog_path",
    "clear_catalog_caches",
    "load_anomalous_sites_catalog",
    "load_calendar_weather_catalog",
    "load_class_templates_catalog",
    "load_festivals_catalog",
    "load_folklore_codex_catalog",
    "load_high_school_semester_arcs_catalog",
    "load_locations_seed_catalog",
    "load_seasonal_mechanics_catalog",
    "load_starting_hooks_catalog",
    "register_catalog_cache_clear_hook",
]
