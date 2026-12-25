"""Venue templates, procedural hub/campus seeding, transit mobility paths, and World Forge.

Belongs here: procedural district forging, venue staffing templates, and local campus mobility helpers. Does not belong here: generic pathfinding/access gates (`mechanics/world/locations/`) or NPC schedules (`mechanics/world/presence/`).
"""
from __future__ import annotations

from .slot_modifiers import evaluate_venue_slot_modifiers
from .slot_resolver import (
    find_slot_secret,
    resolve_node_slot_blueprint,
    resolve_zone_demographic_policy,
)
from .zone_pool_seeder import (
    ensure_zone_citizen_pool_seeded,
    select_zone_pool_patrons_for_node,
)

__all__ = [
    "assign_or_resolve_student_part_time_overlay",
    "ensure_zone_citizen_pool_seeded",
    "evaluate_venue_slot_modifiers",
    "find_slot_secret",
    "resolve_node_slot_blueprint",
    "resolve_zone_demographic_policy",
    "select_zone_pool_patrons_for_node",
]


def __getattr__(name: str):
    if name == "assign_or_resolve_student_part_time_overlay":
        from .venue_seeder import assign_or_resolve_student_part_time_overlay

        return assign_or_resolve_student_part_time_overlay
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
