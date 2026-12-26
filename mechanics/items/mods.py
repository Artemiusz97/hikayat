"""Early-form 1-3 slot Mods & Attachments engine (Layer 2 — Schema v2 pure overlay).

Stores installed mods strictly under ``meta["components"]["mods"]`` without mutating
``meta["stat_modifiers"]`` or ``meta["name"]``. Pure-overlay bonuses are resolved via
``resolve_item_mod_bonuses(meta)`` so install/remove cycles remain mathematically lossless.
"""
from __future__ import annotations

import copy
import random
from typing import Any, Mapping

from content.scenario_data import (
    is_anomalous_incursions_scenario,
    resolve_scenario_key,
    resolve_tag_keys,
)
from mechanics.items.equipment.affixes import resolve_weapon_role
from mechanics.items.equipment.metadata import (
    canonicalize_enchantment_tier,
    canonicalize_quality_tier,
)
from mechanics.system.elements import CANONICAL_ELEMENTS, resolve_canonical_element

_ALL_MOD_GENRES: frozenset[str] = frozenset({
    "cyberpunk",
    "sci_fi",
    "nuclear_post_apocalypse",
    "anomalous_incursions",
})
_SCIFI_CYBER_GENRES: frozenset[str] = frozenset({"sci_fi", "cyberpunk"})

_MOD_SLOTS_ALL_COMBAT: frozenset[str] = frozenset({
    "armor", "shield", "head", "face", "gloves", "shoes",
})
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
    "thermal_ward", "storm_ward", "hazard_ward", "astral_ward", "omni_res",
    "hazard_res", "stun_res", "knockdown_res", "str", "end",
    "blind_immune", "gas_immune", "max_hp", "hp_regen",
})

_INT_STAT_KEYS: tuple[str, ...] = (
    "acc", "macc", "eva", "crit", "init_mod",
    "str", "per", "end", "cha", "int", "agi", "luk",
    "max_hp", "max_mp", "hp_regen", "mp_regen",
    "block_chance", "dt_bonus", "magic_dt",
    "energy_res", "thermal_ward", "storm_ward", "hazard_ward", "astral_ward",
    "physical_res", "omni_res",
    "stun_res", "knockdown_res", "hazard_res",
    "stealth", "projectile_damage_delta",
)
_FLOAT_STAT_KEYS: tuple[str, ...] = (
    "armor_penetration", "poise_shred", "mult_delta", "lifesteal", "ambush_bonus",
)
_FALLBACK_COST_BY_TIER: dict[int, int] = {1: 110, 2: 200, 3: 420}
_SLOT_CAPACITY_BY_QUALITY: dict[str, int] = {
    "crude": 1,
    "standard": 1,
    "fine": 2,
    "masterwork": 3,
}
_PREINSTALL_ROLL_RULES: dict[str, tuple[float, int, int, str]] = {
    "crude": (0.0, 0, 0, "street"),
    "standard": (0.20, 1, 1, "street"),
    "fine": (0.45, 1, 1, "street"),
    "masterwork": (0.75, 1, 2, "master"),
}


def _mod(
    mod_id: str,
    name: str,
    mount_group: str,
    tier: int,
    genres: frozenset[str],
    slots: frozenset[str],
    weapon_roles: frozenset[str],
    base_cost: int,
    deltas: dict[str, Any],
    *,
    is_conversion_mod: bool = False,
) -> dict[str, Any]:
    return {
        "mod_id": mod_id,
        "name_key": f"mods.{mod_id}",
        "name": name,
        "mount_group": mount_group,
        "tier": tier,
        "genres": genres,
        "slots": slots,
        "weapon_roles": weapon_roles,
        "is_conversion_mod": is_conversion_mod,
        "base_cost": base_cost,
        "deltas": deltas,
    }


MOD_CATALOG: dict[str, dict[str, Any]] = {
    # --- Ranged / Firearms: muzzle ---
    "sound_suppressor": _mod(
        "sound_suppressor",
        "Sound Suppressor",
        "muzzle",
        2,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"ranged"}),
        180,
        {"noise_delta": -12, "concealment_delta": -3, "suppressed": True},
    ),
    "recoil_compensator": _mod(
        "recoil_compensator",
        "Recoil Compensator",
        "muzzle",
        1,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"ranged"}),
        110,
        {"acc": 6, "noise_delta": 2},
    ),
    "rifled_accelerator": _mod(
        "rifled_accelerator",
        "Choke / Rifled Accelerator",
        "muzzle",
        2,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"ranged"}),
        200,
        {"armor_penetration": 0.08, "projectile_damage_delta": 4},
    ),
    # --- Ranged / Firearms: optic ---
    "reflex_sight": _mod(
        "reflex_sight",
        "Reflex Sight",
        "optic",
        1,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"ranged"}),
        120,
        {"acc": 7, "init_mod": 2},
    ),
    "precision_scope": _mod(
        "precision_scope",
        "Smart / Precision Scope",
        "optic",
        2,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"ranged"}),
        210,
        {"acc": 10, "crit": 5, "init_mod": -2},
    ),
    "thermal_targeter": _mod(
        "thermal_targeter",
        "Thermal Targeter",
        "optic",
        3,
        _SCIFI_CYBER_GENRES,
        frozenset({"weapon"}),
        frozenset({"ranged"}),
        360,
        {"acc": 8, "crit": 6, "functional_traits": ["low_light_mitigation"]},
    ),
    # --- Ranged / Firearms: underbarrel ---
    "angled_foregrip": _mod(
        "angled_foregrip",
        "Angled Foregrip",
        "underbarrel",
        1,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"ranged"}),
        100,
        {"acc": 5, "init_mod": 3},
    ),
    "stabilizer_bipod": _mod(
        "stabilizer_bipod",
        "Stabilizer Bipod / Brace",
        "underbarrel",
        2,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"ranged"}),
        170,
        {"acc": 10, "eva": -3},
    ),
    "underbarrel_shock_mount": _mod(
        "underbarrel_shock_mount",
        "Underbarrel Shock Mount",
        "underbarrel",
        2,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"ranged"}),
        190,
        {"poise_shred": 0.10},
    ),
    # --- Ranged / Firearms: internals ---
    "match_grade_receiver": _mod(
        "match_grade_receiver",
        "AP / Match-Grade Receiver",
        "internals",
        2,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"ranged"}),
        220,
        {"armor_penetration": 0.12, "projectile_damage_delta": 5},
    ),
    "hair_trigger_cycling": _mod(
        "hair_trigger_cycling",
        "Hair-Trigger Cycling",
        "internals",
        2,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"ranged"}),
        210,
        {"crit": 6, "init_mod": 4, "noise_delta": 2},
    ),
    "arc_capacitor_core": _mod(
        "arc_capacitor_core",
        "Arc / Plasma Capacitor Core",
        "internals",
        3,
        _SCIFI_CYBER_GENRES,
        frozenset({"weapon"}),
        frozenset({"ranged"}),
        420,
        {"electric_convert": 0.30, "projectile_damage_delta": 6},
        is_conversion_mod=True,
    ),
    # --- Melee / Blades / Blunt: edge_core ---
    "serrated_edge": _mod(
        "serrated_edge",
        "Serrated / Micro-Honed Edge",
        "edge_core",
        1,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"melee"}),
        115,
        {"crit": 6, "mult_delta": 0.08},
    ),
    "weighted_tungsten_core": _mod(
        "weighted_tungsten_core",
        "Weighted Tungsten Core",
        "edge_core",
        2,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"melee"}),
        210,
        {"armor_penetration": 0.10, "poise_shred": 0.12, "init_mod": -3},
    ),
    "monomolecular_arc_edge": _mod(
        "monomolecular_arc_edge",
        "Monomolecular / Arc Edge",
        "edge_core",
        3,
        _SCIFI_CYBER_GENRES,
        frozenset({"weapon"}),
        frozenset({"melee"}),
        440,
        {"armor_penetration": 0.15, "mult_delta": 0.12, "energy_convert": 0.30},
        is_conversion_mod=True,
    ),
    # --- Melee / Blades / Blunt: grip ---
    "ergonomic_tac_wrap": _mod(
        "ergonomic_tac_wrap",
        "Ergonomic Tac-Wrap",
        "grip",
        1,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"melee"}),
        95,
        {"acc": 6, "init_mod": 3},
    ),
    "counterweighted_pommel": _mod(
        "counterweighted_pommel",
        "Counterweighted Pommel",
        "grip",
        2,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"melee"}),
        165,
        {"eva": 5, "crit": 4},
    ),
    # --- Melee / Blades / Blunt: coating ---
    "matte_stealth_finish": _mod(
        "matte_stealth_finish",
        "Matte Stealth Finish",
        "coating",
        1,
        _ALL_MOD_GENRES,
        frozenset({"weapon"}),
        frozenset({"melee"}),
        105,
        {"noise_delta": -4, "concealment_delta": 6},
    ),
    "bio_edge_treat": _mod(
        "bio_edge_treat",
        "Corrosive / Bio-Edge Treat",
        "coating",
        2,
        frozenset({"nuclear_post_apocalypse", "cyberpunk"}),
        frozenset({"weapon"}),
        frozenset({"melee"}),
        240,
        {
            "bio_convert": 0.20,
            "on_hit_debuffs": [{"status": "Poisoned", "chance": 0.10, "duration": 2}],
        },
        is_conversion_mod=True,
    ),
    # --- Armor / Shield / Combat Wearables: plating ---
    "ballistic_weave_layer": _mod(
        "ballistic_weave_layer",
        "Ballistic Weave Layer",
        "plating",
        1,
        _ALL_MOD_GENRES,
        frozenset({"armor", "shield", "head", "gloves", "shoes"}),
        frozenset(),
        130,
        {"type_dt": {"pistol_round": 10, "scatter_shot": 10}},
    ),
    "level_iv_ceramic_insert": _mod(
        "level_iv_ceramic_insert",
        "Level-IV Ceramic Insert",
        "plating",
        2,
        _ALL_MOD_GENRES,
        frozenset({"armor", "shield", "head"}),
        frozenset(),
        240,
        {"type_dt": {"rifle_round": 14, "high_caliber_round": 14}, "eva": -3, "noise_delta": 3},
    ),
    "anti_puncture_mesh": _mod(
        "anti_puncture_mesh",
        "Anti-Puncture Mesh",
        "plating",
        1,
        _ALL_MOD_GENRES,
        frozenset({"armor", "shield", "head", "gloves", "shoes"}),
        frozenset(),
        120,
        {"type_dt": {"arrow": 10, "bolt": 10, "thrust": 10}},
    ),
    "ablative_energy_plating": _mod(
        "ablative_energy_plating",
        "Ablative Energy Plating",
        "plating",
        2,
        _SCIFI_CYBER_GENRES,
        frozenset({"armor", "shield", "head", "gloves", "shoes"}),
        frozenset(),
        260,
        {"type_dt": {"energy": 14, "energy_cell": 14}, "energy_res": 15},
    ),
    # --- Armor / Shield / Combat Wearables: lining ---
    "thermal_insulation_lining": _mod(
        "thermal_insulation_lining",
        "Thermal Insulation Lining",
        "lining",
        1,
        _ALL_MOD_GENRES,
        frozenset({"armor", "head", "face", "gloves", "shoes"}),
        frozenset(),
        110,
        {"insulation_delta": 2, "thermal_ward": 15},
    ),
    "nbc_bio_hazard_seal": _mod(
        "nbc_bio_hazard_seal",
        "NBC / Bio-Hazard Seal",
        "lining",
        2,
        _ALL_MOD_GENRES,
        frozenset({"armor", "head", "face", "gloves", "shoes"}),
        frozenset(),
        200,
        {"hazard_seal": True, "hazard_ward": 18, "hazard_res": 15},
    ),
    "acoustic_dampening_mesh": _mod(
        "acoustic_dampening_mesh",
        "Acoustic Dampening Mesh",
        "lining",
        1,
        _ALL_MOD_GENRES,
        frozenset({"armor", "head", "gloves", "shoes"}),
        frozenset(),
        115,
        {"noise_delta": -6, "stealth": 5},
    ),
    "faraday_surge_lining": _mod(
        "faraday_surge_lining",
        "Faraday Surge Lining",
        "lining",
        2,
        frozenset({"cyberpunk", "sci_fi", "anomalous_incursions"}),
        _MOD_SLOTS_ALL_COMBAT,
        frozenset(),
        220,
        {"storm_ward": 18, "astral_ward": 12},
    ),
    # --- Armor / Shield / Combat Wearables: system ---
    "servo_assist_frame": _mod(
        "servo_assist_frame",
        "Servo-Assist Frame",
        "system",
        3,
        _ALL_MOD_GENRES,
        frozenset({"armor"}),
        frozenset(),
        450,
        {"str": 1, "carry_bonus": 4, "noise_delta": 4},
    ),
    "biometric_auto_injector": _mod(
        "biometric_auto_injector",
        "Biometric Auto-Injector",
        "system",
        3,
        _ALL_MOD_GENRES,
        frozenset({"armor"}),
        frozenset(),
        430,
        {"hp_regen": 3, "max_hp": 20},
    ),
    "active_camo_shroud": _mod(
        "active_camo_shroud",
        "Active Camo Shroud",
        "system",
        3,
        _SCIFI_CYBER_GENRES,
        frozenset({"armor"}),
        frozenset(),
        480,
        {"stealth": 12, "noise_delta": -6, "eva": 6},
    ),
    "tactical_hud_visor": _mod(
        "tactical_hud_visor",
        "Tactical HUD Visor",
        "system",
        2,
        _ALL_MOD_GENRES,
        frozenset({"head", "face"}),
        frozenset(),
        230,
        {"acc": 6, "per": 1},
    ),
    "reinforced_breacher_boss": _mod(
        "reinforced_breacher_boss",
        "Reinforced Breacher Boss",
        "system",
        2,
        _ALL_MOD_GENRES,
        frozenset({"shield"}),
        frozenset(),
        210,
        {"block_chance": 8, "poise_shred": 0.10},
    ),
}


def _resolve_mod_genre_tags(scenario: dict[str, Any] | str | None) -> frozenset[str]:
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
            src = raw_str[len("custom_combinator_"):] if raw_str.startswith("custom_combinator_") else resolve_scenario_key(raw_str)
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
    return frozenset(buckets)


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


def get_mod_slot_capacity(quality_tier: str) -> int:
    """Return mod slot capacity derived from canonical Quality tier (Q1/Q2=1, Q3=2, Q4=3)."""
    return _SLOT_CAPACITY_BY_QUALITY.get(canonicalize_quality_tier(quality_tier), 1)


def is_moddable_item(
    meta: Mapping[str, Any],
    scenario: dict[str, Any] | str | None,
) -> bool:
    """Return True if ``meta`` is eligible for 1-3 slot tactical mods in ``scenario``."""
    if not isinstance(meta, Mapping):
        return False
    if not _resolve_mod_genre_tags(scenario):
        return False
    if meta.get("is_narrative") or meta.get("is_cosmetic") or meta.get("is_anomalous"):
        return False
    if canonicalize_enchantment_tier(meta.get("enchantment_tier", "none")) != "none":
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
        return resolve_weapon_role(meta) in ("melee", "ranged")
    if norm_slot in ("armor", "shield"):
        return True
    if norm_slot in ("head", "face", "gloves", "shoes"):
        return _is_combat_statted_wearable(meta)
    return False


def validate_mod_install(
    meta: Mapping[str, Any],
    mod_id: str,
    scenario: dict[str, Any] | str | None,
    *,
    venue_tier: str = "street",
) -> tuple[bool, str]:
    """Validate whether ``mod_id`` may be installed on ``meta`` in ``scenario``."""
    if not is_moddable_item(meta, scenario):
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
        w_role = resolve_weapon_role(meta)
        if w_role not in mod_def["weapon_roles"]:
            return (False, "weapon_role_incompatible")

    installed = _get_installed_mods(meta)
    if any(str(rec.get("mod_id") or "") == mod_def["mod_id"] for rec in installed):
        return (False, "mod_already_installed")
    if any(str(rec.get("mount_group") or "") == mod_def["mount_group"] for rec in installed):
        return (False, "mount_group_occupied")
    if mod_def["is_conversion_mod"] and any(_is_record_conversion_mod(rec) for rec in installed):
        return (False, "conversion_mod_conflict")

    capacity = get_mod_slot_capacity(str(meta.get("quality_tier") or "standard"))
    if len(installed) >= capacity:
        return (False, "no_empty_mod_slots")
    return (True, "")


def get_compatible_mods(
    meta: Mapping[str, Any],
    scenario: dict[str, Any] | str | None,
    *,
    venue_tier: str = "street",
) -> list[dict[str, Any]]:
    """Return JSON-safe compatible mod catalog entries for ``meta`` with live conflict flags."""
    if not is_moddable_item(meta, scenario):
        return []
    scen_genres = _resolve_mod_genre_tags(scenario)
    max_tier = 3 if str(venue_tier or "street").strip().lower() == "master" else 2
    norm_slot = _normalize_mod_slot(meta)
    w_role = resolve_weapon_role(meta) if norm_slot == "weapon" else None
    installed = _get_installed_mods(meta)
    installed_ids = {str(rec.get("mod_id") or "") for rec in installed}
    occupied_groups = {str(rec.get("mount_group") or "") for rec in installed}
    has_conversion = any(_is_record_conversion_mod(rec) for rec in installed)

    results: list[dict[str, Any]] = []
    for mod_def in MOD_CATALOG.values():
        if not (mod_def["genres"] & scen_genres):
            continue
        if int(mod_def["tier"]) > max_tier:
            continue
        if norm_slot not in mod_def["slots"]:
            continue
        if norm_slot == "weapon" and w_role not in mod_def["weapon_roles"]:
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


def install_mod_on_meta(
    meta: Mapping[str, Any],
    mod_id: str,
    *,
    installed_cost: int,
) -> dict[str, Any]:
    """Install ``mod_id`` onto a deep copy of ``meta`` strictly inside ``components['mods']``."""
    mod_def = MOD_CATALOG.get(str(mod_id or ""))
    if mod_def is None:
        raise ValueError(f"Unknown mod_id: {mod_id!r}")
    updated = copy.deepcopy(dict(meta))
    comps = updated.get("components")
    if not isinstance(comps, dict):
        comps = {}
        updated["components"] = comps
    mods_list = comps.get("mods")
    if not isinstance(mods_list, list):
        mods_list = []
        comps["mods"] = mods_list

    cost = max(0, int(installed_cost))
    mods_list.append({
        "mod_id": mod_def["mod_id"],
        "mount_group": mod_def["mount_group"],
        "name_key": mod_def["name_key"],
        "tier": int(mod_def["tier"]),
        "installed_cost": cost,
        "deltas": copy.deepcopy(mod_def["deltas"]),
    })
    if cost > 0:
        updated["purchase_price_paid"] = max(0, int(updated.get("purchase_price_paid") or 0)) + cost
    return updated


def remove_mod_from_meta(
    meta: Mapping[str, Any],
    mod_id: str,
) -> tuple[dict[str, Any], int]:
    """Remove ``mod_id`` from ``components['mods']``, refund 50%, and decrement paid price by 100%."""
    updated = copy.deepcopy(dict(meta))
    comps = updated.get("components")
    if not isinstance(comps, dict) or not isinstance(comps.get("mods"), list):
        return (updated, 0)

    mods_list: list[Any] = comps["mods"]
    target_idx: int | None = None
    for idx, rec in enumerate(mods_list):
        if isinstance(rec, Mapping) and str(rec.get("mod_id") or "") == str(mod_id or ""):
            target_idx = idx
            break
    if target_idx is None:
        return (updated, 0)

    removed = mods_list.pop(target_idx)
    if not mods_list:
        comps.pop("mods", None)

    installed_cost = max(0, int(removed.get("installed_cost", 0) or 0))
    refund_amount = int(round(installed_cost * 0.50))
    if updated.get("purchase_price_paid") is not None:
        updated["purchase_price_paid"] = max(0, int(updated["purchase_price_paid"]) - installed_cost)
    return (updated, refund_amount)


def strip_all_mods_for_awakening(
    meta: Mapping[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]], int]:
    """Strip all installed mods on E0->E1 awakening and return ``(updated_meta, stripped_mods, refund_credit)``."""
    updated = copy.deepcopy(dict(meta))
    comps = updated.get("components")
    if not isinstance(comps, dict) or not isinstance(comps.get("mods"), list):
        return (updated, [], 0)

    stripped = [copy.deepcopy(dict(m)) for m in comps.pop("mods") if isinstance(m, Mapping)]
    total_cost = 0
    refund_credit = 0
    for rec in stripped:
        cost = max(0, int(rec.get("installed_cost", 0) or 0))
        total_cost += cost
        refund_credit += int(round(cost * 0.50))

    if updated.get("purchase_price_paid") is not None and total_cost > 0:
        updated["purchase_price_paid"] = max(0, int(updated["purchase_price_paid"]) - total_cost)
    return (updated, stripped, refund_credit)


def resolve_item_mod_bonuses(meta: Mapping[str, Any] | None) -> dict[str, Any]:
    """Pure-overlay aggregator for ``meta['components']['mods']`` (zero mutation of ``meta``)."""
    stat_deltas: dict[str, Any] = {}
    type_dt: dict[str, int] = {}
    functional_traits: list[str] = []
    elem_convert: dict[str, float] = {}
    on_hit_debuffs: list[dict[str, Any]] = []
    noise_delta = 0
    concealment_delta = 0
    stealth_bonus = 0
    suppressed = False
    insulation_delta = 0
    breathability_delta = 0
    hazard_seal = False
    impression_bonus = 0
    carry_bonus = 0
    total_base_cost = 0
    total_installed_cost = 0

    installed = _get_installed_mods(meta)
    for rec in installed:
        mod_id = str(rec.get("mod_id") or "")
        cat_entry = MOD_CATALOG.get(mod_id)
        raw_deltas = rec.get("deltas") if isinstance(rec.get("deltas"), Mapping) else (
            cat_entry["deltas"] if cat_entry else {}
        )
        tier = int(rec.get("tier") or (cat_entry["tier"] if cat_entry else 1) or 1)
        total_base_cost += int(cat_entry["base_cost"]) if cat_entry else _FALLBACK_COST_BY_TIER.get(tier, 100)
        total_installed_cost += max(0, int(rec.get("installed_cost", 0) or 0))

        noise_delta += int(raw_deltas.get("noise_delta", 0) or 0)
        concealment_delta += int(raw_deltas.get("concealment_delta", 0) or 0)
        stealth_bonus += int(raw_deltas.get("stealth", 0) or 0)
        if raw_deltas.get("suppressed"):
            suppressed = True
            if "suppressed" not in functional_traits:
                functional_traits.append("suppressed")

        insulation_delta += int(raw_deltas.get("insulation_delta", 0) or 0)
        breathability_delta += int(raw_deltas.get("breathability_delta", 0) or 0)
        if raw_deltas.get("hazard_seal"):
            hazard_seal = True

        impression_bonus += int(raw_deltas.get("impression_bonus", 0) or 0)
        impression_bonus += int(raw_deltas.get("social_impression_bonus", 0) or 0)
        carry_bonus += int(raw_deltas.get("carry_bonus", 0) or 0)

        for int_k in _INT_STAT_KEYS:
            if raw_deltas.get(int_k) is not None:
                stat_deltas[int_k] = int(stat_deltas.get(int_k, 0)) + int(raw_deltas[int_k])
        for flt_k in _FLOAT_STAT_KEYS:
            if raw_deltas.get(flt_k) is not None:
                stat_deltas[flt_k] = round(float(stat_deltas.get(flt_k, 0.0)) + float(raw_deltas[flt_k]), 4)

        raw_type_dt = raw_deltas.get("type_dt")
        if isinstance(raw_type_dt, Mapping):
            for dt_k, dt_v in raw_type_dt.items():
                d_low = str(dt_k or "").strip().lower()
                if not d_low:
                    continue
                canon_k = resolve_canonical_element(d_low) if d_low in CANONICAL_ELEMENTS else d_low
                bonus = max(0, int(dt_v or 0))
                if bonus > 0:
                    type_dt[canon_k] = type_dt.get(canon_k, 0) + bonus

        for k, v in raw_deltas.items():
            if str(k).endswith("_convert") and v:
                raw_el = str(k)[:-len("_convert")]
                canon_el = "energy" if raw_el == "energy" else resolve_canonical_element(raw_el)
                elem_convert[canon_el] = min(0.50, round(elem_convert.get(canon_el, 0.0) + float(v), 4))

        raw_traits = raw_deltas.get("functional_traits")
        if isinstance(raw_traits, (list, tuple, set)):
            for trait in raw_traits:
                t_str = str(trait or "").strip()
                if t_str and t_str not in functional_traits:
                    functional_traits.append(t_str)

        raw_debuffs = raw_deltas.get("on_hit_debuffs")
        if isinstance(raw_debuffs, (list, tuple)):
            for deb in raw_debuffs:
                if isinstance(deb, Mapping):
                    on_hit_debuffs.append(copy.deepcopy(dict(deb)))

    return {
        "installed_count": len(installed),
        "mods": [copy.deepcopy(rec) for rec in installed],
        "stat_deltas": stat_deltas,
        "type_dt": type_dt,
        "functional_traits": functional_traits,
        "stealth": {
            "noise_delta": noise_delta,
            "concealment_delta": concealment_delta,
            "stealth_bonus": stealth_bonus,
            "suppressed": suppressed,
        },
        "thermal": {
            "insulation_delta": insulation_delta,
            "breathability_delta": breathability_delta,
            "hazard_seal": hazard_seal,
        },
        "social": {
            "impression_bonus": impression_bonus,
        },
        "carry_bonus": carry_bonus,
        "elem_convert": elem_convert,
        "on_hit_debuffs": on_hit_debuffs,
        "total_base_cost": total_base_cost,
        "total_installed_cost": total_installed_cost,
    }


def roll_preinstalled_mods(
    meta: Mapping[str, Any],
    scenario: dict[str, Any] | str | None,
    *,
    quality_tier: str,
    is_loot: bool = True,
    rng: Any = None,
) -> dict[str, Any]:
    """Deterministically roll pre-installed compatible mods by Quality tier (Q1:0%, Q2:20%, Q3:45%, Q4:75%)."""
    updated = copy.deepcopy(dict(meta))
    if not is_moddable_item(updated, scenario):
        return updated

    q_tier = canonicalize_quality_tier(quality_tier)
    chance, min_cnt, max_cnt, venue_tier = _PREINSTALL_ROLL_RULES.get(q_tier, (0.0, 0, 0, "street"))
    if chance <= 0.0 or max_cnt <= 0:
        return updated

    _rng = rng if rng is not None else random
    if _rng.random() >= chance:
        return updated

    capacity = get_mod_slot_capacity(q_tier)
    target_count = min(capacity, min_cnt if min_cnt == max_cnt else int(_rng.randint(min_cnt, max_cnt)))
    for _ in range(target_count):
        candidates = [
            entry for entry in get_compatible_mods(updated, scenario, venue_tier=venue_tier)
            if entry["installable"]
        ]
        if not candidates:
            break
        picked = _rng.choice(candidates)
        cost = 0 if is_loot else int(picked["base_cost"])
        updated = install_mod_on_meta(updated, picked["mod_id"], installed_cost=cost)
    return updated


__all__ = [
    "MOD_CATALOG",
    "get_compatible_mods",
    "get_mod_slot_capacity",
    "install_mod_on_meta",
    "is_moddable_item",
    "remove_mod_from_meta",
    "resolve_item_mod_bonuses",
    "roll_preinstalled_mods",
    "strip_all_mods_for_awakening",
    "validate_mod_install",
]
