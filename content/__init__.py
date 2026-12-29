"""Static data catalog loaders and procedural name generators for Hikayat.

Belongs here: read-only JSON loaders (`content/json/`) and deterministic catalog helpers. Does not belong here: SQLite persistence (`db/`), mutable turn state (`game_engine/`), or delivery routes (`api/`).
"""
from __future__ import annotations

from . import data_paths
from .data_paths import (
    ALL_CATALOG_PATHS,
    CALENDAR_WEATHER_PATH,
    DIRECTORY_CATALOG_KEYS,
    ENEMIES_CATALOG_DIR,
    FESTIVALS_PATH,
    QUEST_VENUE_CAPABILITIES_PATH,
    SEASONAL_MECHANICS_PATH,
    SLOT_SECRETS_PATH,
    STARTING_HOOKS_DIR,
    VENUE_PROFILES_PATH,
    catalog_path,
    clear_catalog_caches,
    load_anomalous_sites_catalog,
    load_calendar_weather_catalog,
    load_class_templates_catalog,
    load_enemies_catalog,
    load_festivals_catalog,
    load_folklore_codex_catalog,
    load_locations_seed_catalog,
    load_prologue_profiles_catalog,
    load_quest_venue_capabilities_catalog,
    load_seasonal_mechanics_catalog,
    load_slot_secrets_catalog,
    load_starting_hooks_catalog,
    load_venue_profiles_catalog,
)

__all__ = [
    "ALL_CATALOG_PATHS",
    "CALENDAR_WEATHER_PATH",
    "DIRECTORY_CATALOG_KEYS",
    "ENEMIES_CATALOG_DIR",
    "FESTIVALS_PATH",
    "QUEST_VENUE_CAPABILITIES_PATH",
    "SEASONAL_MECHANICS_PATH",
    "SLOT_SECRETS_PATH",
    "STARTING_HOOKS_DIR",
    "VENUE_PROFILES_PATH",
    "catalog_path",
    "clear_catalog_caches",
    "data_paths",
    "load_anomalous_sites_catalog",
    "load_calendar_weather_catalog",
    "load_class_templates_catalog",
    "load_enemies_catalog",
    "load_festivals_catalog",
    "load_folklore_codex_catalog",
    "load_locations_seed_catalog",
    "load_prologue_profiles_catalog",
    "load_quest_venue_capabilities_catalog",
    "load_seasonal_mechanics_catalog",
    "load_slot_secrets_catalog",
    "load_starting_hooks_catalog",
    "load_venue_profiles_catalog",
]
