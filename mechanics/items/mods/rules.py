"""Scenario gating, coexistence rules, weapon-family resolution, and mod validation (Layer 2)."""
from __future__ import annotations

import copy
from typing import Any, Mapping

from content.scenario_data import (
    is_anomalous_incursions_scenario,
    is_magic_enabled_scenario,
    resolve_scenario_key,
    resolve_tag_keys,
)
from mechanics.items.equipment.metadata import (
    canonicalize_enchantment_tier,
    canonicalize_quality_tier,
)
from mechanics.items.mods.catalog import MOD_CATALOG

_EXCLUDED_SLOTS: frozenset[str] = frozenset({
    "outer_top", "inner_top", "top", "bottom", "clothing", "outerwear",
    "accessory", "bra", "underwear", "lingerie",
})
_EXCLUDED_ITEM_TYPES: frozenset[str] = frozenset({
    "clothing", "accessory", "bra", "underwear", "lingerie",
    "bag", "consumable", "potion", "food", "spellbook",
})
_BAG_ARCHETYPES: frozenset[str] = frozenset({
    "school_satchel", "canvas_backpack", "tote_bag", "binder_folder",
})
_COMBAT_WEARABLE_MOD_KEYS: frozenset[str] = frozenset({
    "dt_bonus", "magic_dt", "def", "mdef", "base_dt",
    "armor_penetration", "block_chance", "physical_res", "energy_res",
    "thermal_ward", "storm_ward", "terra_ward", "hazard_ward", "astral_ward", "omni_res",
    "hazard_res", "stun_res", "knockdown_res", "str", "end",
    "blind_immune", "gas_immune", "max_hp", "hp_regen",
    "counter_thorns", "riposte_chance", "guard_bonus",
})
_MODDABLE_NON_CATALYST_WEAPON_FAMILIES: frozenset[str] = frozenset({
    "firearm", "energy_weapon", "bow", "crossbow", "thrown", "melee",
})
_ENERGY_ARCH_TOKENS: frozenset[str] = frozenset({
    "railgun", "flamethrower", "plasma", "laser", "ion",
})
_FIREARM_ARCHETYPES: frozenset[str] = frozenset({
    "pistol", "revolver", "submachinegun", "smg", "musket",
    "rifle", "shotgun", "machinegun", "sniper", "carbine",
})
_EXPLOSIVE_ARCHETYPES: frozenset[str] = frozenset({
    "explosive", "grenade", "bomb", "dynamite", "launcher",
})
_THROWN_ARCHETYPES: frozenset[str] = frozenset({
    "throwing", "throwing_knife", "throwing_knives", "shuriken", "javelin", "dart",
})
_MELEE_FAMILIES: frozenset[str] = frozenset({
    "blade", "blunt", "axe", "polearm", "fist", "whip",
    "melee", "dagger", "sword", "spear", "hammer", "mace",
})
_SLOT_CAPACITY_BY_QUALITY: dict[str, int] = {
    "crude": 1,
    "standard": 1,
    "fine": 2,
    "masterwork": 3,
}


def _resolve_mod_genre_tags(scenario: dict[str, Any] | str | None) -> frozenset[str]:
    """Map a scenario key or dict to active mod-genre buckets."""
    if not scenario:
        return frozenset()
    buckets: set[str] = set()
    if is_anomalous_incursions_scenario(scenario):
        buckets.add("anomalous_incursions")

    if isinstance(scenario, Mapping):
        raw_str = str(scenario.get("key") or scenario.get("id") or scenario.get("scenario") or "").strip().lower()
        raw_tags = scenario.get("tags") or scenario.get("combinator_genres")
        tags = set(resolve_tag_keys(raw_tags)) if raw_tags else set()
        if not tags and raw_str:
            src = (
                raw_str[len("custom_combinator_"):]
                if raw_str.startswith("custom_combinator_")
                else resolve_scenario_key(raw_str)
            )
            tags = set(resolve_tag_keys(src))
    else:
        raw_str = str(scenario).strip().lower()
        if not raw_str:
            return frozenset(buckets)
        if raw_str.startswith("custom_combinator_"):
            tags = set(resolve_tag_keys(raw_str[len("custom_combinator_"):]))
        else:
            tags = set(resolve_tag_keys(resolve_scenario_key(raw_str)))

    if "cyberpunk" in tags or "cyberpunk" in raw_str:
        buckets.add("cyberpunk")
    if "space" in tags or "sci_fi" in tags or any(tok in raw_str for tok in ("sci_fi", "scifi", "space")):
        buckets.add("sci_fi")
    if "post_apocalypse" in tags or any(tok in raw_str for tok in ("post_apocalypse", "post_apoc", "postapoc", "nuclear")):
        buckets.add("nuclear_post_apocalypse")
    if "steampunk" in tags or "steampunk" in raw_str:
        buckets.add("steampunk")
    return frozenset(buckets)


def scenario_supports_mod_coexistence(scenario: dict[str, Any] | str | None) -> bool:
    """Return True if mods and enchantments coexist in ``scenario`` (Steampunk, Anomalous, or magic+tech hybrid)."""
    scen_genres = _resolve_mod_genre_tags(scenario)
    if not scen_genres:
        return False
    if "steampunk" in scen_genres or "anomalous_incursions" in scen_genres:
        return True
    return bool(is_magic_enabled_scenario(scenario))


def _scenario_allows_catalyst_mods(
    scenario: dict[str, Any] | str | None,
    scen_genres: frozenset[str],
) -> bool:
    """Allow catalyst mods only in Steampunk or magic+tech hybrid combinators (incl. fantasy+post-apoc)."""
    if "steampunk" in scen_genres:
        return True
    return bool(is_magic_enabled_scenario(scenario) and (scen_genres - {"anomalous_incursions"}))


def _normalize_mod_slot(meta: Mapping[str, Any]) -> str:
    raw_slot = str(meta.get("slot") or "").strip().lower().replace("-", "_").replace(" ", "_")
    raw_type = str(meta.get("item_type") or "").strip().lower().replace("-", "_").replace(" ", "_")
    if raw_slot in ("main_weapon", "off_hand_weapon", "weapon") or raw_type == "weapon":
        return "weapon"
    if raw_slot in ("armor", "body", "chest") or raw_type == "armor":
        return "armor"
    if raw_slot == "shield" or raw_type == "shield":
        return "shield"
    if raw_slot in ("head", "headwear", "helmet") or raw_type == "headwear":
        return "head"
    if raw_slot in ("face", "facewear", "eyewear", "mask", "goggles") or raw_type == "facewear":
        return "face"
    if raw_slot in ("gloves", "glove", "hands", "gauntlets") or raw_type == "gloves":
        return "gloves"
    if raw_slot in ("shoes", "boots", "feet", "footwear") or raw_type == "shoes":
        return "shoes"
    if raw_slot.startswith("accessory"):
        return "accessory"
    return raw_slot or raw_type


def _is_combat_statted_wearable(meta: Mapping[str, Any]) -> bool:
    try:
        if int(meta.get("base_dt", 0) or 0) > 0 or int(meta.get("base_magic_dt", 0) or 0) > 0:
            return True
    except (TypeError, ValueError):
        pass
    type_dt = meta.get("type_dt")
    if isinstance(type_dt, Mapping) and any(int(v or 0) != 0 for v in type_dt.values()):
        return True
    armor_type = str(meta.get("armor_type") or "").strip().lower()
    if armor_type and armor_type not in ("unarmored", "clothing"):
        return True
    thermal_prof = meta.get("thermal_profile")
    if isinstance(thermal_prof, Mapping) and bool(thermal_prof.get("hazard_seal")):
        return True
    stat_mods = meta.get("stat_modifiers")
    if isinstance(stat_mods, Mapping):
        for k, v in stat_mods.items():
            if str(k).strip().lower() in _COMBAT_WEARABLE_MOD_KEYS and v:
                return True
    return False


def _is_folklore_relic(meta: Mapping[str, Any] | None) -> bool:
    if not isinstance(meta, Mapping):
        return False
    if str(meta.get("codex_id") or "").strip():
        return True
    relic_prof = meta.get("relic_gear_profile")
    return isinstance(relic_prof, Mapping) and bool(relic_prof)


def _get_installed_mods(meta: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(meta, Mapping):
        return []
    comps = meta.get("components")
    if not isinstance(comps, Mapping):
        return []
    raw_mods = comps.get("mods")
    if not isinstance(raw_mods, list):
        return []
    return [dict(m) for m in raw_mods if isinstance(m, Mapping)]


def _is_record_conversion_mod(rec: Mapping[str, Any]) -> bool:
    if rec.get("is_conversion_mod"):
        return True
    mod_id = str(rec.get("mod_id") or "")
    cat_entry = MOD_CATALOG.get(mod_id)
    if cat_entry and cat_entry.get("is_conversion_mod"):
        return True
    deltas = rec.get("deltas")
    if isinstance(deltas, Mapping) and any(str(k).endswith("_convert") for k in deltas):
        return True
    return False


def _has_active_weapon_conversion(meta: Mapping[str, Any]) -> bool:
    """Return True when ``meta`` carries active conversion metadata (incl. Anomalous ``physical``)."""
    raw_pct = meta.get("elem_convert_pct")
    raw_type = str(meta.get("elem_convert_type") or "").strip()
    if raw_type and not isinstance(raw_pct, bool):
        try:
            if float(raw_pct or 0.0) > 0.0:
                return True
        except (TypeError, ValueError):
            pass
    stat_mods = meta.get("stat_modifiers")
    if isinstance(stat_mods, Mapping):
        for k, v in stat_mods.items():
            if str(k).strip().lower().endswith("_convert") and not isinstance(v, bool):
                try:
                    if float(v or 0.0) > 0.0:
                        return True
                except (TypeError, ValueError):
                    continue
    return False


def _has_conversion_conflict(meta: Mapping[str, Any], installed: list[dict[str, Any]]) -> bool:
    return (
        any(_is_record_conversion_mod(rec) for rec in installed)
        or _has_active_weapon_conversion(meta)
        or _is_folklore_relic(meta)
    )


def resolve_weapon_family(meta: Mapping[str, Any] | None) -> str:
    """Resolve a weapon metadata dict into one canonical weapon family (Spec §4.2)."""
    if not isinstance(meta, Mapping):
        return "narrative"
    traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else {}
    family = str(traits.get("family") or "").strip().lower()
    arch = str(meta.get("archetype") or "").strip().lower()
    arch_tokens = set(arch.replace("-", "_").split("_")) if arch else set()
    damage_model = str(meta.get("damage_model") or traits.get("damage_model") or "").strip().lower()
    damage_type = str(meta.get("damage_type") or traits.get("damage_type") or "").strip().lower()
    raw_modes = meta.get("attack_types") or traits.get("attack_modes") or ()
    modes = {str(m).strip().lower() for m in raw_modes if m}

    if meta.get("is_narrative") or damage_model == "narrative" or family in ("prop", "narrative"):
        return "narrative"
    if family == "explosive" or arch in _EXPLOSIVE_ARCHETYPES or "explosive" in modes:
        return "explosive"
    if family == "catalyst" or damage_model == "catalyst" or "magic_channel" in modes or arch in ("wand", "staff"):
        return "catalyst"
    if family == "energy_weapon" or bool(arch_tokens & _ENERGY_ARCH_TOKENS):
        return "energy_weapon"
    if family == "crossbow" or arch == "crossbow":
        return "crossbow"
    if family == "bow" or arch == "bow":
        return "bow"
    if family == "thrown" or arch in _THROWN_ARCHETYPES:
        return "thrown"
    if family == "firearm" or arch in _FIREARM_ARCHETYPES:
        return "firearm"
    if damage_model == "draw_hybrid":
        return "bow"
    if family in _MELEE_FAMILIES:
        return "melee"
    if damage_model == "projectile_flat" or "ranged" in modes:
        return "energy_weapon" if damage_type == "energy" else "firearm"
    return "melee"


def get_mod_slot_capacity(quality_tier: str | None) -> int:
    """Return mod slot capacity derived from canonical Quality tier (Q1/Q2=1, Q3=2, Q4=3)."""
    return _SLOT_CAPACITY_BY_QUALITY.get(canonicalize_quality_tier(quality_tier or "standard"), 1)


def is_moddable_item(
    meta: Mapping[str, Any] | None,
    scenario: dict[str, Any] | str | None,
) -> bool:
    """Return True if ``meta`` is eligible for 1-3 slot tactical mods in ``scenario``."""
    if not isinstance(meta, Mapping):
        return False
    scen_genres = _resolve_mod_genre_tags(scenario)
    if not scen_genres:
        return False
    if meta.get("is_narrative") or meta.get("is_cosmetic"):
        return False

    is_enchanted_or_anomalous = bool(meta.get("is_anomalous")) or (
        canonicalize_enchantment_tier(meta.get("enchantment_tier", "none")) != "none"
    )
    if is_enchanted_or_anomalous and not scenario_supports_mod_coexistence(scenario):
        return False

    raw_slot = str(meta.get("slot") or "").strip().lower().replace("-", "_").replace(" ", "_")
    raw_type = str(meta.get("item_type") or "").strip().lower().replace("-", "_").replace(" ", "_")
    if raw_slot in _EXCLUDED_SLOTS or raw_slot.startswith("accessory") or raw_type in _EXCLUDED_ITEM_TYPES:
        return False

    traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else {}
    family = str(traits.get("family") or "").strip().lower()
    damage_model = str(meta.get("damage_model") or traits.get("damage_model") or "").strip().lower()
    if damage_model == "narrative" or family in ("prop", "bag"):
        return False

    arch = str(meta.get("archetype") or "").strip().lower()
    if arch in _BAG_ARCHETYPES:
        return False

    norm_slot = _normalize_mod_slot(meta)
    if norm_slot == "weapon":
        w_family = resolve_weapon_family(meta)
        if w_family == "catalyst":
            return _scenario_allows_catalyst_mods(scenario, scen_genres)
        return w_family in _MODDABLE_NON_CATALYST_WEAPON_FAMILIES
    if norm_slot in ("armor", "shield"):
        return True
    if norm_slot in ("head", "face", "gloves", "shoes"):
        return _is_combat_statted_wearable(meta)
    return False


def validate_mod_install(
    meta: Mapping[str, Any] | None,
    mod_id: str | None,
    scenario: dict[str, Any] | str | None,
    *,
    venue_tier: str = "street",
) -> tuple[bool, str]:
    """Validate whether ``mod_id`` may be installed on ``meta`` in ``scenario``."""
    if not isinstance(meta, Mapping) or not is_moddable_item(meta, scenario):
        return (False, "item_not_moddable")
    mod_def = MOD_CATALOG.get(str(mod_id or ""))
    if mod_def is None:
        return (False, "unknown_mod")

    scen_genres = _resolve_mod_genre_tags(scenario)
    if not (mod_def["genres"] & scen_genres):
        return (False, "genre_incompatible")

    max_tier = 3 if str(venue_tier or "street").strip().lower() == "master" else 2
    if int(mod_def["tier"]) > max_tier:
        return (False, "venue_tier_too_low")

    norm_slot = _normalize_mod_slot(meta)
    if norm_slot not in mod_def["slots"]:
        return (False, "slot_incompatible")

    if norm_slot == "weapon":
        w_family = resolve_weapon_family(meta)
        if w_family not in mod_def["weapon_families"]:
            return (False, "weapon_family_incompatible")

    installed = _get_installed_mods(meta)
    if any(str(rec.get("mod_id") or "") == mod_def["mod_id"] for rec in installed):
        return (False, "mod_already_installed")
    if any(str(rec.get("mount_group") or "") == mod_def["mount_group"] for rec in installed):
        return (False, "mount_group_occupied")
    if mod_def["is_conversion_mod"] and _has_conversion_conflict(meta, installed):
        return (False, "conversion_mod_conflict")

    capacity = get_mod_slot_capacity(str(meta.get("quality_tier") or "standard"))
    if len(installed) >= capacity:
        return (False, "no_empty_mod_slots")
    return (True, "")


def get_compatible_mods(
    meta: Mapping[str, Any] | None,
    scenario: dict[str, Any] | str | None,
    *,
    venue_tier: str = "street",
) -> list[dict[str, Any]]:
    """Return JSON-safe compatible mod catalog entries for ``meta`` with live conflict flags."""
    if not isinstance(meta, Mapping) or not is_moddable_item(meta, scenario):
        return []
    scen_genres = _resolve_mod_genre_tags(scenario)
    max_tier = 3 if str(venue_tier or "street").strip().lower() == "master" else 2
    norm_slot = _normalize_mod_slot(meta)
    w_family = resolve_weapon_family(meta) if norm_slot == "weapon" else None
    installed = _get_installed_mods(meta)
    installed_ids = {str(rec.get("mod_id") or "") for rec in installed}
    occupied_groups = {str(rec.get("mount_group") or "") for rec in installed}
    has_conversion = _has_conversion_conflict(meta, installed)

    results: list[dict[str, Any]] = []
    for mod_def in MOD_CATALOG.values():
        if not (mod_def["genres"] & scen_genres):
            continue
        if int(mod_def["tier"]) > max_tier:
            continue
        if norm_slot not in mod_def["slots"]:
            continue
        if norm_slot == "weapon" and w_family not in mod_def["weapon_families"]:
            continue
        ok, reason = validate_mod_install(meta, mod_def["mod_id"], scenario, venue_tier=venue_tier)
        results.append({
            "mod_id": mod_def["mod_id"],
            "name_key": mod_def["name_key"],
            "name": mod_def["name"],
            "mount_group": mod_def["mount_group"],
            "tier": int(mod_def["tier"]),
            "genres": sorted(mod_def["genres"]),
            "slots": sorted(mod_def["slots"]),
            "weapon_families": sorted(mod_def["weapon_families"]),
            "weapon_roles": sorted(mod_def["weapon_roles"]),
            "is_conversion_mod": bool(mod_def["is_conversion_mod"]),
            "base_cost": int(mod_def["base_cost"]),
            "deltas": copy.deepcopy(mod_def["deltas"]),
            "already_installed": mod_def["mod_id"] in installed_ids,
            "already_occupied_group": mod_def["mount_group"] in occupied_groups,
            "conversion_conflict": bool(mod_def["is_conversion_mod"] and has_conversion),
            "installable": ok,
            "block_reason": reason,
        })
    return results


__all__ = [
    "_get_installed_mods",
    "_has_active_weapon_conversion",
    "_is_record_conversion_mod",
    "_resolve_mod_genre_tags",
    "get_compatible_mods",
    "get_mod_slot_capacity",
    "is_moddable_item",
    "resolve_weapon_family",
    "scenario_supports_mod_coexistence",
    "validate_mod_install",
]
