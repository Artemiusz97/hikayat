"""Venue templates, procedural hub/campus seeding, transit mobility paths, and World Forge.

Belongs here: procedural district forging, venue staffing templates, and local campus mobility helpers. Does not belong here: generic pathfinding/access gates (`mechanics/world/locations/`) or NPC schedules (`mechanics/world/presence/`).
"""
from __future__ import annotations

from .slot_resolver import (
    find_slot_secret,
    resolve_node_slot_blueprint,
    resolve_zone_demographic_policy,
)

__all__ = [
    "find_slot_secret",
    "resolve_node_slot_blueprint",
    "resolve_zone_demographic_policy",
]
