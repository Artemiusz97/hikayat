"""Central path constants and helpers for Hikayat's static JSON catalogs."""
from __future__ import annotations

from pathlib import Path
from typing import Dict

REPO_ROOT: Path = Path(__file__).resolve().parent.parent
DATA_DIR: Path = REPO_ROOT / "data"
CATALOGS_DIR: Path = DATA_DIR / "catalogs"

CAMPAIGNS_DIR: Path = CATALOGS_DIR / "campaigns"
CHARACTERS_DIR: Path = CATALOGS_DIR / "characters"
LOCATIONS_DIR: Path = CATALOGS_DIR / "locations"
NARRATIVE_DIR: Path = CATALOGS_DIR / "narrative"
LORE_DIR: Path = CATALOGS_DIR / "lore"

# Campaigns
GENRES_PATH: Path = CAMPAIGNS_DIR / "genres.json"
SCENARIOS_PATH: Path = CAMPAIGNS_DIR / "scenarios.json"

# Characters
CLASS_TEMPLATES_PATH: Path = CHARACTERS_DIR / "class_templates.json"
ANOMALOUS_STARTER_CLASSES_PATH: Path = CHARACTERS_DIR / "anomalous_starter_classes.json"
CLASS_WEAPON_LOCALES_PATH: Path = CHARACTERS_DIR / "class_weapon_locales.json"
STARTING_WEAPONS_PATH: Path = CHARACTERS_DIR / "starting_weapons.json"
NAMEGEN_DATA_PATH: Path = CHARACTERS_DIR / "namegen_data.json"

# Locations
LOCATIONS_SEED_PATH: Path = LOCATIONS_DIR / "locations_seed.json"
FOLKLORE_VILLAGES_PATH: Path = LOCATIONS_DIR / "folklore_villages.json"
ANOMALOUS_SITES_PATH: Path = LOCATIONS_DIR / "anomalous_sites.json"
DYNAMIC_REALM_TEMPLATES_PATH: Path = LOCATIONS_DIR / "dynamic_realm_templates.json"

# Narrative
QUEST_ENGINES_PATH: Path = NARRATIVE_DIR / "quest_engines.json"
CAMPAIGN_STORYLETS_PATH: Path = NARRATIVE_DIR / "campaign_storylets.json"
WORLD_EVENTS_PATH: Path = NARRATIVE_DIR / "world_events.json"

# Lore
FOLKLORE_CODEX_PATH: Path = LORE_DIR / "folklore_codex.json"
ENTITY_PATRONS_PATH: Path = LORE_DIR / "entity_patrons.json"
ANOMALY_PROCEDURAL_POOLS_PATH: Path = LORE_DIR / "anomaly_procedural_pools.json"

ALL_CATALOG_PATHS: Dict[str, Path] = {
    "genres": GENRES_PATH,
    "scenarios": SCENARIOS_PATH,
    "class_templates": CLASS_TEMPLATES_PATH,
    "anomalous_starter_classes": ANOMALOUS_STARTER_CLASSES_PATH,
    "class_weapon_locales": CLASS_WEAPON_LOCALES_PATH,
    "starting_weapons": STARTING_WEAPONS_PATH,
    "namegen_data": NAMEGEN_DATA_PATH,
    "locations_seed": LOCATIONS_SEED_PATH,
    "folklore_villages": FOLKLORE_VILLAGES_PATH,
    "anomalous_sites": ANOMALOUS_SITES_PATH,
    "dynamic_realm_templates": DYNAMIC_REALM_TEMPLATES_PATH,
    "quest_engines": QUEST_ENGINES_PATH,
    "campaign_storylets": CAMPAIGN_STORYLETS_PATH,
    "world_events": WORLD_EVENTS_PATH,
    "folklore_codex": FOLKLORE_CODEX_PATH,
    "entity_patrons": ENTITY_PATRONS_PATH,
    "anomaly_procedural_pools": ANOMALY_PROCEDURAL_POOLS_PATH,
}


def catalog_path(key: str) -> Path:
    """Return the Path for a canonical static JSON catalog key."""
    if key not in ALL_CATALOG_PATHS:
        raise KeyError(f"Unknown catalog key: {key!r}")
    return ALL_CATALOG_PATHS[key]


__all__ = [
    "ALL_CATALOG_PATHS",
    "ANOMALOUS_SITES_PATH",
    "ANOMALOUS_STARTER_CLASSES_PATH",
    "ANOMALY_PROCEDURAL_POOLS_PATH",
    "CAMPAIGNS_DIR",
    "CAMPAIGN_STORYLETS_PATH",
    "CATALOGS_DIR",
    "CHARACTERS_DIR",
    "CLASS_TEMPLATES_PATH",
    "CLASS_WEAPON_LOCALES_PATH",
    "DATA_DIR",
    "DYNAMIC_REALM_TEMPLATES_PATH",
    "ENTITY_PATRONS_PATH",
    "FOLKLORE_CODEX_PATH",
    "FOLKLORE_VILLAGES_PATH",
    "GENRES_PATH",
    "LOCATIONS_DIR",
    "LOCATIONS_SEED_PATH",
    "LORE_DIR",
    "NAMEGEN_DATA_PATH",
    "NARRATIVE_DIR",
    "QUEST_ENGINES_PATH",
    "REPO_ROOT",
    "SCENARIOS_PATH",
    "STARTING_WEAPONS_PATH",
    "WORLD_EVENTS_PATH",
    "catalog_path",
]
