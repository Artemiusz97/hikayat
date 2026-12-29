"""Modular 1-3 slot Mods & Attachments package facade (Schema v2 pure overlay).

Stores installed mods strictly under ``meta["components"]["mods"]`` without mutating
``meta["stat_modifiers"]`` or ``meta["name"]``. Re-exports the complete public facade
plus ``_resolve_mod_genre_tags`` consumed by ``mechanics.items.workshop_helpers``.
"""
from __future__ import annotations

from mechanics.items.mods.catalog import MOD_CATALOG, MOUNT_GROUPS
from mechanics.items.mods.overlay import (
    install_mod_on_meta,
    remove_mod_from_meta,
    resolve_item_mod_bonuses,
    roll_preinstalled_mods,
    strip_all_mods_for_awakening,
    strip_conflicting_conversion_mods,
)
from mechanics.items.mods.rules import (
    _resolve_mod_genre_tags,
    get_compatible_mods,
    get_mod_slot_capacity,
    is_moddable_item,
    resolve_weapon_family,
    scenario_supports_mod_coexistence,
    validate_mod_install,
)

__all__ = [
    "MOD_CATALOG",
    "MOUNT_GROUPS",
    "_resolve_mod_genre_tags",
    "get_compatible_mods",
    "get_mod_slot_capacity",
    "install_mod_on_meta",
    "is_moddable_item",
    "remove_mod_from_meta",
    "resolve_item_mod_bonuses",
    "resolve_weapon_family",
    "roll_preinstalled_mods",
    "scenario_supports_mod_coexistence",
    "strip_all_mods_for_awakening",
    "strip_conflicting_conversion_mods",
    "validate_mod_install",
]
