"""Static data catalog loaders and procedural name generators for Hikayat.

Belongs here: read-only JSON loaders (`data/catalogs/`) and deterministic catalog helpers. Does not belong here: SQLite persistence (`db/`), mutable turn state (`game_engine/`), or delivery routes (`api/`, `cogs/`).
"""
from __future__ import annotations

from . import data_paths
from .data_paths import ALL_CATALOG_PATHS, catalog_path

__all__ = [
    "ALL_CATALOG_PATHS",
    "catalog_path",
    "data_paths",
]
