from __future__ import annotations
"""
Base Combat Attributes Engine for Hikayat.

Derives dynamic combat attributes from a character's SPECIAL stats:
- Physical Attack (ATK):    10 + (STR * 10) + (AGI * 2)
- Magic Attack (MATK):      10 + (INT * 10) + (PER * 2)
- Physical Accuracy (ACC):  60% + (PER * 4%) + (AGI * 2%)
- Magic Accuracy (MACC):    60% + (INT * 4%) + (PER * 2%)
- Evasion (EVA):            5% + (AGI * 4%) + (LUK * 2%)

Unified FNV DT + DR Defense System (Option A):
- Innate Physical DT (from END): floor(END / 3) + floor(Level / 5)
- Innate Magic DT (from INT):    floor(INT / 3) + floor(Level / 5)
- Innate Magic DR (from INT):    INT * 1.5%  [hard-capped at 85%]
  Applied as: damage_after_dr = raw * (1.0 - min(0.85, innate_magic_dr + gear_dr))
  Final net = max(raw * 0.20, damage_after_dr - effective_DT)

unified DR → DT → Floor pipeline in mechanics/combat.py.
"""
from typing import Any, Dict, List, Mapping, Optional, Sequence
import json
import re
from content import character_data as cd
from mechanics.attributes import (
    evaluate_attribute_passives,
    resolve_aptitude_build_title,
)
from mechanics.items.mods import resolve_item_mod_bonuses
from mechanics.system.elements import (
    CANONICAL_ELEMENTS,
    GROUPED_WARD_CLUSTERS,
    is_elemental_or_metaphysical,
    resolve_canonical_element,
)
from .buildcraft_hooks import BUILDCRAFT_CAPS, aggregate_buildcraft_stats
from .formulas import _resolve_base_weapon_ap, compute_crit_chance
from .status_effects import extract_status_effect_modifiers

LEGACY_FOLDED_DT_KEYS: frozenset[str] = frozenset({
    "dt_bonus",
    "magic_dt",
    "ballistic_weave",
    "ceramic_insert",
    "anti_puncture",
    "ablative_coating",
})

_CANONICAL_RES_KEYS: tuple[str, ...] = tuple(f"{el}_res" for el in CANONICAL_ELEMENTS) + (
    "aether_res",
    "physical_res",
    "energy_res",
    "omni_res",
)
_LEGACY_RES_ALIAS_KEYS: tuple[str, ...] = (
    "shock_res",
    "poison_res",
    "acid_res",
    "heat_res",
    "magical_res",
    "phys_res",
)
_DEFENSIVE_FOLDED_SLOTS: frozenset[str] = frozenset({"armor", "shield", "head", "face", "gloves", "shoes"})

_SPECIAL_STAT_KEYS: tuple[tuple[str, str, str], ...] = (
    ("STR", "str_", "str"),
    ("PER", "per_", "per"),
    ("END", "end_", "end"),
    ("CHA", "cha", "cha"),
    ("INT", "int_", "int"),
    ("AGI", "agi", "agi"),
    ("LUK", "luk", "luck"),
)
_STATUS_SPECIAL_RE = re.compile(r"\[([+-]?\d+)\s*(STR|PER|END|CHA|INT|AGI|LUK)\]", re.IGNORECASE)


def _safe_int_attr(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _as_ratio(val: Any) -> float:
    """Coerce a decimal ratio (0.15) or integer percent (15) into a ratio float."""
    try:
        f = float(val or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return (f / 100.0) if abs(f) > 1.0 else f


def _is_armor_concealable(meta: Mapping[str, Any]) -> bool:
    """Return True when combat armor is concealable and should not suppress worn clothing."""
    if str(meta.get("coverage") or "").strip().lower() == "concealable":
        return True
    soc = meta.get("social_profile")
    if isinstance(soc, Mapping) and str(soc.get("visibility") or "").strip().lower() == "concealable":
        return True
    traits = meta.get("traits")
    if isinstance(traits, Mapping) and bool(traits.get("concealable")):
        return True
    return False


def _is_defensive_folded_slot(item: Mapping[str, Any], meta: Mapping[str, Any]) -> bool:
    """Return True for slots where legacy apply_defensive_affix_effects folded DT keys."""
    slot_low = _resolve_slot_name(item, meta).strip().lower()
    type_low = str(meta.get("item_type") or item.get("item_type") or "").strip().lower()
    if slot_low in _DEFENSIVE_FOLDED_SLOTS or type_low in _DEFENSIVE_FOLDED_SLOTS:
        return True
    if type_low in ("headwear", "facewear"):
        return True
    return False


def _resolve_slot_name(item: Mapping[str, Any], meta: Mapping[str, Any]) -> str:
    """Resolve an item's effective slot name, preferring canonical slots over legacy aliases."""
    from mechanics.items.equipment.slots import normalize_slot_alias

    raw_col_slot = str(item.get("slot") or "").strip()
    meta_slot = str(meta.get("slot") or "").strip()
    chosen_slot = (
        meta_slot
        if (meta_slot and raw_col_slot.lower() in ("", "outerwear", "lingerie"))
        else (raw_col_slot or meta_slot)
    )
    if chosen_slot in ("Inner Top", "Outer Top", "Bottom", "Top", "Armor", "Bra", "Underwear"):
        return chosen_slot
    return normalize_slot_alias(chosen_slot, item=dict(item)) or chosen_slot


def _resolve_top_layer_slot(item: Mapping[str, Any], meta: Mapping[str, Any]) -> str:
    """Return 'Inner Top' or 'Outer Top' when item occupies a top apparel slot, else ''."""
    from mechanics.items.equipment.slots import normalize_slot_alias

    raw_col_slot = str(item.get("slot") or "").strip()
    meta_slot = str(meta.get("slot") or "").strip()
    chosen_slot = (
        meta_slot
        if (meta_slot and raw_col_slot.lower() in ("", "outerwear", "lingerie"))
        else (raw_col_slot or meta_slot)
    )
    if chosen_slot in ("Inner Top", "Outer Top"):
        return chosen_slot
    resolved = normalize_slot_alias(chosen_slot, item=dict(item))
    return resolved if resolved in ("Inner Top", "Outer Top") else ""


def _fold_top_layer_special_deltas(
    inner_mods: Mapping[str, int],
    outer_mods: Mapping[str, int],
) -> Dict[str, int]:
    """Fold non-anomalous Inner Top + Outer Top SPECIAL deltas with a [-1, +1] civilian cap."""
    folded: Dict[str, int] = {}
    for stat_upper, _, _ in _SPECIAL_STAT_KEYS:
        inner_v = _safe_int_attr(inner_mods.get(stat_upper, 0))
        outer_v = _safe_int_attr(outer_mods.get(stat_upper, 0))
        if inner_v == 0 and outer_v == 0:
            continue
        net = max(-1, min(1, max(0, inner_v, outer_v) + min(0, inner_v, outer_v)))
        if net != 0:
            folded[stat_upper] = net
    return folded


def build_equipment_by_slot(
    equipped_items: Optional[Sequence[Mapping[str, Any]]],
    parse_fn: Any = None,
) -> Dict[str, Dict[str, Any]]:
    """Map equipped item dicts into canonical slot keys with defensive legacy alias handling."""
    from mechanics.items.equipment.slots import normalize_slot_alias

    if parse_fn is None:
        from mechanics.items.equipment import parse_equipment_metadata
        parse_fn = parse_equipment_metadata

    equipment_by_slot: Dict[str, Dict[str, Any]] = {}
    for raw_item in (equipped_items or ()):
        if not isinstance(raw_item, dict):
            continue
        slot_check = str(raw_item.get("slot") or "").strip()
        type_check = str(raw_item.get("item_type") or "").strip().lower()
        meta = parse_fn(raw_item)
        if slot_check == "Shield" and (
            type_check == "weapon"
            or "multiplier" in meta
            or meta.get("slot") in ("Weapon", "Main Weapon", "Off-Hand Weapon")
        ):
            target_slot = "Off-Hand Weapon"
        elif slot_check == "Shield" or type_check == "shield":
            target_slot = "Shield"
        elif slot_check in ("Main Weapon", "Weapon"):
            target_slot = "Main Weapon"
        elif slot_check == "Off-Hand Weapon":
            target_slot = "Off-Hand Weapon"
        else:
            target_slot = normalize_slot_alias(slot_check, item=raw_item)
            if target_slot == "Main Weapon" and "Main Weapon" in equipment_by_slot and "Off-Hand Weapon" not in equipment_by_slot:
                if type_check == "weapon":
                    target_slot = "Off-Hand Weapon"
        if target_slot and target_slot not in equipment_by_slot:
            equipment_by_slot[target_slot] = raw_item
    return equipment_by_slot


def _resolve_weapon_multipliers(w_meta: Mapping[str, Any], item: Dict[str, Any]) -> tuple[float, float, float]:
    """Return (weapon_mult, magic_weapon_mult, crit_bonus) for a single weapon."""
    weapon_mult = 1.0
    magic_weapon_mult = 1.0
    schema_ver = _safe_int_attr(w_meta.get("schema_version", 1), 1)
    if "multiplier" in w_meta:
        weapon_mult = float(w_meta["multiplier"])
        if schema_ver < 2:
            tier = w_meta.get("tier", 3)
            if tier == 2:
                weapon_mult *= 1.20
            elif tier == 1:
                weapon_mult *= 1.45
        if _is_magic_channel_weapon(dict(w_meta), item):
            magic_weapon_mult = float(w_meta["multiplier"])
            if schema_ver < 2:
                tier = w_meta.get("tier", 3)
                if tier == 2:
                    magic_weapon_mult *= 1.15
                elif tier == 1:
                    magic_weapon_mult *= 1.30
    crit_bonus = float(w_meta.get("crit_bonus", 0.0))
    return weapon_mult, magic_weapon_mult, crit_bonus


def _resolve_weapon_damage_model(w_meta: Mapping[str, Any], item: Optional[Mapping[str, Any]] = None) -> str:
    """Resolve weapon damage model with schema_version < 2 legacy compatibility."""
    traits = w_meta.get("traits") if isinstance(w_meta.get("traits"), Mapping) else {}
    explicit_model = str(w_meta.get("damage_model") or traits.get("damage_model") or "").strip().lower()
    if explicit_model in ("melee_mult", "projectile_flat", "draw_hybrid", "catalyst", "narrative"):
        return explicit_model
    proj_type = str(w_meta.get("projectile_type") or traits.get("projectile_type") or "").strip().lower()
    if w_meta.get("projectile_damage") is not None:
        return "draw_hybrid" if proj_type in ("arrow", "thrown") else "projectile_flat"
    if _is_magic_channel_weapon(dict(w_meta), dict(item or {})):
        return "catalyst"
    schema_ver = _safe_int_attr(w_meta.get("schema_version", 1), 1)
    if schema_ver >= 2 and proj_type:
        return "draw_hybrid" if proj_type in ("arrow", "thrown") else "projectile_flat"
    return "melee_mult"


def _compute_hand_attack_profile(
    *,
    weapon_meta: Optional[Mapping[str, Any]],
    weapon_item: Optional[Mapping[str, Any]],
    effective_str: int,
    effective_per: int,
    effective_int: int,
    effective_agi: int,
    level: int,
    flat_atk: int,
    mult_atk: float,
    flat_matk: int,
    mult_matk: float,
    weapon_mult: float,
    magic_weapon_mult: float,
    mod_proj_damage_delta: int = 0,
) -> Dict[str, Any]:
    """Compute attack power and damage model independently for a single equipped hand."""
    level_bonus = max(0, (level - 1) * 2)
    if weapon_meta is None:
        unarmed_base = 10 + (effective_str * 10) + (effective_agi * 2) + level_bonus
        return {
            "model": "unarmed",
            "power": int(round((unarmed_base + flat_atk) * weapon_mult * (1.0 + mult_atk))),
        }

    model = _resolve_weapon_damage_model(weapon_meta, weapon_item)
    traits = weapon_meta.get("traits") if isinstance(weapon_meta.get("traits"), Mapping) else {}
    proj_type = str(weapon_meta.get("projectile_type") or traits.get("projectile_type") or "").strip().lower()
    proj_dmg_raw = weapon_meta.get("projectile_damage")

    if model == "projectile_flat":
        if proj_dmg_raw is not None:
            proj_power = max(0, _safe_int_attr(proj_dmg_raw, 0))
        else:
            from mechanics.items.equipment.metadata import canonicalize_quality_tier
            from mechanics.items.equipment.tables import QUALITY_STAT_MULTIPLIERS
            from mechanics.items.synthesizer import PROJECTILE_BASE_PROFILES

            proj_prof = PROJECTILE_BASE_PROFILES.get(proj_type or "pistol_round", PROJECTILE_BASE_PROFILES["pistol_round"])
            q_mult = QUALITY_STAT_MULTIPLIERS.get(canonicalize_quality_tier(weapon_meta.get("quality_tier", "standard")), 1.0)
            proj_power = max(1, int(round(int(proj_prof["flat_base"]) * q_mult)))
        proj_power = max(0, proj_power + int(mod_proj_damage_delta))
        ranged_power = proj_power + (effective_per * 3) + (level * 2)
        return {
            "model": "projectile_flat",
            "power": int(round((ranged_power + flat_atk) * (1.0 + mult_atk))),
        }

    if model == "draw_hybrid":
        arch_low = str(weapon_meta.get("archetype") or "").strip().lower()
        pt_low = proj_type or ("thrown" if arch_low == "throwing" else "arrow")
        if proj_dmg_raw is not None:
            proj_power = max(0, _safe_int_attr(proj_dmg_raw, 0))
        else:
            from mechanics.items.equipment.metadata import canonicalize_quality_tier
            from mechanics.items.equipment.tables import QUALITY_STAT_MULTIPLIERS

            q_mult = QUALITY_STAT_MULTIPLIERS.get(canonicalize_quality_tier(weapon_meta.get("quality_tier", "standard")), 1.0)
            base_proj = 16 if pt_low == "thrown" else 20
            proj_power = max(1, int(round(base_proj * q_mult)))
        proj_power = max(0, proj_power + int(mod_proj_damage_delta))
        if pt_low == "thrown" or arch_low == "throwing":
            draw_power = proj_power + (effective_agi * 6) + (effective_str * 2) + (level * 2)
        else:
            draw_power = proj_power + (effective_str * 5) + (effective_agi * 3) + (level * 2)
        return {
            "model": "draw_hybrid",
            "power": int(round((draw_power + flat_atk) * (1.0 + mult_atk))),
        }

    if model == "catalyst":
        arcane_power = 10 + (effective_int * 10) + (effective_per * 2) + level_bonus
        return {
            "model": "catalyst",
            "power": int(round((arcane_power + flat_matk) * magic_weapon_mult * (1.0 + mult_matk))),
        }

    is_finesse = bool(traits.get("finesse") or weapon_meta.get("finesse"))
    if is_finesse:
        primary = max(effective_str, effective_agi)
        secondary = min(effective_str, effective_agi)
    else:
        primary = effective_str
        secondary = effective_agi
    strike_power = 10 + (primary * 10) + (secondary * 2) + level_bonus
    return {
        "model": model,
        "power": int(round((strike_power + flat_atk) * weapon_mult * (1.0 + mult_atk))),
    }


def _normalize_item_stat_mods(
    meta: Mapping[str, Any],
    mods: Mapping[str, Any],
    *,
    is_weapon: bool,
) -> Dict[str, Any]:
    """Normalize legacy item stat_modifiers key aliases into canonical combat keys."""
    out: Dict[str, Any] = dict(mods) if isinstance(mods, Mapping) else {}
    if "spell_crit" in out:
        raw_sc = out.pop("spell_crit")
        if raw_sc is not None:
            out["spell_crit_bonus"] = float(out.get("spell_crit_bonus", 0.0) or 0.0) + float(raw_sc)
    if "mana_regen" in out:
        raw_mr = out.pop("mana_regen")
        if raw_mr is not None:
            out["mp_regen"] = _safe_int_attr(out.get("mp_regen", 0)) + _safe_int_attr(raw_mr)
    if not is_weapon and "crit_bonus" in out:
        raw_cb = out.pop("crit_bonus")
        if raw_cb is not None:
            out["crit"] = float(out.get("crit", 0.0) or 0.0) + float(raw_cb)
    if "def_" in out:
        raw_def_ = out.pop("def_")
        if raw_def_ is not None:
            out["def"] = _safe_int_attr(out.get("def", 0)) + _safe_int_attr(raw_def_)
    return out


def _resolve_item_gear_defaults(item: Mapping[str, Any], meta: Mapping[str, Any], mods: Mapping[str, Any]) -> tuple[int, int, float, int, int, float]:
    """Return (init_mod, mp_regen_fallback, stagger_resist, defend_dt_bonus, defend_block_bonus, block_reduction)."""
    from mechanics.items.armors import ARMOR_ARCHETYPES
    from mechanics.items.shields import SHIELD_ARCHETYPES
    from mechanics.items.weapons import NON_COMBAT_WEAPON_ARCHETYPES, WEAPON_ARCHETYPES

    arch = str(meta.get("archetype") or "").strip().lower()
    slot_low = str(meta.get("slot") or item.get("slot") or "").strip().lower()
    type_low = str(meta.get("item_type") or item.get("item_type") or "").strip().lower()
    tier = _safe_int_attr(meta.get("tier", 3), 3)

    arch_data: Mapping[str, Any] = {}
    if type_low == "weapon" or "weapon" in slot_low:
        arch_data = WEAPON_ARCHETYPES.get(arch) or NON_COMBAT_WEAPON_ARCHETYPES.get(arch) or {}
    elif type_low == "shield" or slot_low == "shield":
        arch_data = SHIELD_ARCHETYPES.get(arch) or {}
    elif type_low == "armor" or slot_low == "armor":
        arch_data = ARMOR_ARCHETYPES.get(arch) or {}

    mod_init_key = next((k for k in ("init", "initiative", "init_mod") if k in mods and mods.get(k) is not None), None)
    if mod_init_key is not None:
        item_init = _safe_int_attr(mods.get(mod_init_key))
    elif "init_mod" in meta and meta.get("init_mod") is not None:
        item_init = _safe_int_attr(meta.get("init_mod"))
    else:
        item_init = _safe_int_attr(arch_data.get("init_mod", 0))

    mp_regen_fallback = 0
    if "mp_regen" not in mods:
        if "mp_regen" in meta and meta.get("mp_regen") is not None:
            mp_regen_fallback = _safe_int_attr(meta.get("mp_regen"))
        elif isinstance(arch_data.get("mp_regen_by_tier"), Mapping):
            mp_regen_fallback = _safe_int_attr(arch_data["mp_regen_by_tier"].get(tier, 1))

    if "stagger_resist" in meta and meta.get("stagger_resist") is not None:
        stagger_resist = float(meta.get("stagger_resist") or 0.0)
    else:
        stagger_resist = float(arch_data.get("stagger_resist", 0.0) or 0.0)

    is_shield = type_low == "shield" or slot_low == "shield"
    if is_shield:
        def_dt_b = _safe_int_attr(meta.get("defend_dt_bonus", arch_data.get("defend_dt_bonus", 0)))
        def_blk_b = _safe_int_attr(meta.get("defend_block_bonus", arch_data.get("defend_block_bonus", 0)))
        blk_red = float(meta.get("block_reduction", arch_data.get("block_reduction", 0.40)) or 0.40)
    else:
        def_dt_b = 0
        def_blk_b = 0
        blk_red = 0.0

    return item_init, mp_regen_fallback, stagger_resist, def_dt_b, def_blk_b, blk_red


def _detect_combat_armor_and_clothing(item: Mapping[str, Any], meta: Mapping[str, Any]) -> tuple[bool, bool]:
    """Return (is_combat_armor_piece, is_civilian_clothing_item) consistently."""
    from mechanics.items.clothing import CLOTHING_BOTTOMS, CLOTHING_INNER_TOPS, CLOTHING_OUTER_TOPS

    civilian_archs = (
        set(CLOTHING_INNER_TOPS.keys())
        | set(CLOTHING_OUTER_TOPS.keys())
        | set(CLOTHING_BOTTOMS.keys())
        | {"clothes"}
    )
    slot_name = _resolve_slot_name(item, meta)
    raw_col_type = str(item.get("item_type") or "").strip().lower()
    meta_type = str(meta.get("item_type") or "").strip().lower()
    item_type_str = (
        meta_type
        if (meta_type and raw_col_type in ("", "lingerie", "outerwear"))
        else (raw_col_type or meta_type)
    )
    arch_str = str(meta.get("archetype") or "").lower()
    base_dt_val = _safe_int_attr(meta.get("base_dt", item.get("base_dt", 0)), 0)
    armor_type_str = str(meta.get("armor_type") or item.get("armor_type") or "").strip().lower()
    is_legacy_unarmored_clothes = (
        base_dt_val == 0
        and armor_type_str == "unarmored"
        and (arch_str in ("", "clothes") or item_type_str in ("clothing", "clothes"))
    )
    is_armor = bool(
        not is_legacy_unarmored_clothes
        and (
            slot_name == "Armor"
            or item_type_str == "armor"
            or (
                arch_str
                and arch_str not in civilian_archs
                and (base_dt_val > 2 or "armor" in item_type_str)
            )
        )
    )
    is_clothing = bool(
        (
            item_type_str in ("clothing", "lingerie", "inner top", "outer top", "bottom", "top")
            or slot_name in ("Inner Top", "Outer Top", "Bottom", "Top")
            or arch_str in civilian_archs
        )
        and slot_name not in ("Armor", "Bra", "Underwear")
        and item_type_str not in ("armor", "bra", "underwear")
    )
    return is_armor, is_clothing


def _collect_item_special_mods(meta: Mapping[str, Any]) -> Dict[str, int]:
    """Merge stat_modifiers and non-overlapping social_modifiers for one gear item."""
    mods_raw = meta.get("stat_modifiers") if isinstance(meta.get("stat_modifiers"), Mapping) else {}
    soc_raw = meta.get("social_modifiers") if isinstance(meta.get("social_modifiers"), Mapping) else {}
    merged: Dict[str, Any] = dict(mods_raw)
    is_store_or_seasonal = bool(
        meta.get("seasonal_tag") or meta.get("festival_limited") or meta.get("store_category")
    )
    for sk, sv in soc_raw.items():
        if sk in merged and (merged[sk] == sv or is_store_or_seasonal):
            continue
        merged[sk] = _safe_int_attr(merged.get(sk, 0)) + _safe_int_attr(sv)

    mod_sd = resolve_item_mod_bonuses(meta)["stat_deltas"]
    for _, col_key, alt_key in _SPECIAL_STAT_KEYS:
        m_val = _safe_int_attr(mod_sd.get(alt_key, mod_sd.get(col_key, 0)))
        if m_val != 0:
            merged[alt_key] = _safe_int_attr(merged.get(alt_key, merged.get(col_key, 0))) + m_val

    out: Dict[str, int] = {}
    for stat_upper, col_key, alt_key in _SPECIAL_STAT_KEYS:
        if stat_upper == "LUK":
            val = _safe_int_attr(merged.get("luk", 0)) + _safe_int_attr(merged.get("luck", 0))
        else:
            val = _safe_int_attr(merged.get(alt_key, merged.get(col_key, 0)))
        if stat_upper == "PER" and val < 0:
            val = max(-1, val)
        if val != 0:
            out[stat_upper] = val
    return out


def compute_effective_special_modifiers(
    character: Mapping[str, Any] | None,
    equipped_items: Optional[Sequence[Mapping[str, Any]]] = None,
    *,
    weather_check_modifiers: Optional[Mapping[str, Any]] = None,
    festival_cha_bonus: int = 0,
    ranged_per_delta: int = 0,
    spirit_court_bonuses: Optional[Mapping[str, Any]] = None,
    domain_bonuses: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Compute base/effective S.P.E.C.I.A.L. stats and source deltas without mutating saved character stats."""
    char_map = dict(character or {})
    nested = char_map.get("stats") if isinstance(char_map.get("stats"), Mapping) else {}

    def _base_stat(col_key: str, up_key: str) -> int:
        for src in (char_map, nested):
            for k in (col_key, up_key):
                val = src.get(k)
                if val is not None:
                    try:
                        return int(val)
                    except (ValueError, TypeError):
                        pass
        return int(cd.BASE_STAT_VALUE)

    base_stats: Dict[str, int] = {
        up_key: _base_stat(col_key, up_key) for up_key, col_key, _ in _SPECIAL_STAT_KEYS
    }
    raw_applied_sc = (
        char_map.get("_spirit_court_stat_bonuses")
        if char_map.get("_spirit_court_bonuses_applied") and isinstance(char_map.get("_spirit_court_stat_bonuses"), Mapping)
        else None
    )
    if raw_applied_sc is not None:
        for up_key, _, _ in _SPECIAL_STAT_KEYS:
            base_stats[up_key] -= _safe_int_attr(raw_applied_sc.get(up_key, 0))
    working_before_sc: Dict[str, int] = dict(base_stats)
    pact_deltas: Dict[str, int] = {up_key: 0 for up_key, _, _ in _SPECIAL_STAT_KEYS}
    raw_pact_base = char_map.get("_base_stats")
    if isinstance(raw_pact_base, Mapping):
        for up_key, col_key, _ in _SPECIAL_STAT_KEYS:
            pb_raw = raw_pact_base.get(up_key, raw_pact_base.get(col_key))
            if pb_raw is not None:
                pb_val = _safe_int_attr(pb_raw, base_stats[up_key])
                pact_deltas[up_key] = working_before_sc[up_key] - pb_val
                base_stats[up_key] = pb_val

    from mechanics.items.equipment import parse_equipment_metadata

    has_overt_combat_armor = False
    clothing_suppressed = False
    parsed_items: List[tuple[Mapping[str, Any], Dict[str, Any], bool]] = []
    for item in (equipped_items or ()):
        if not isinstance(item, Mapping):
            continue
        meta = parse_equipment_metadata(dict(item))
        is_armor, is_clothing = _detect_combat_armor_and_clothing(item, meta)
        if is_armor and not _is_armor_concealable(meta):
            has_overt_combat_armor = True
        parsed_items.append((item, meta, is_clothing))

    gear_deltas: Dict[str, int] = {up_key: 0 for up_key, _, _ in _SPECIAL_STAT_KEYS}
    inner_top_special_mods: Dict[str, int] = {}
    outer_top_special_mods: Dict[str, int] = {}
    for item, meta, is_clothing in parsed_items:
        is_anom_item = bool(meta.get("is_anomalous"))
        if has_overt_combat_armor and is_clothing and not is_anom_item:
            clothing_suppressed = True
            continue
        item_mods = _collect_item_special_mods(meta)
        top_slot = "" if is_anom_item else _resolve_top_layer_slot(item, meta)
        if top_slot == "Inner Top":
            for stat_k, delta_v in item_mods.items():
                inner_top_special_mods[stat_k] = inner_top_special_mods.get(stat_k, 0) + int(delta_v)
        elif top_slot == "Outer Top":
            for stat_k, delta_v in item_mods.items():
                outer_top_special_mods[stat_k] = outer_top_special_mods.get(stat_k, 0) + int(delta_v)
        else:
            for stat_k, delta_v in item_mods.items():
                gear_deltas[stat_k] = gear_deltas.get(stat_k, 0) + int(delta_v)

    for stat_k, folded_v in _fold_top_layer_special_deltas(inner_top_special_mods, outer_top_special_mods).items():
        gear_deltas[stat_k] = gear_deltas.get(stat_k, 0) + int(folded_v)

    status_deltas: Dict[str, int] = {up_key: 0 for up_key, _, _ in _SPECIAL_STAT_KEYS}
    raw_effects = char_map.get("status_effects")
    if isinstance(raw_effects, str):
        s_eff = raw_effects.strip()
        if s_eff.startswith("["):
            try:
                raw_effects = json.loads(s_eff)
            except (ValueError, TypeError):
                raw_effects = [p.strip() for p in s_eff.split(",") if p.strip()]
        elif s_eff:
            raw_effects = [p.strip() for p in s_eff.split(",") if p.strip()]
        else:
            raw_effects = []
    if not isinstance(raw_effects, (list, tuple, set)):
        raw_effects = []
    for eff in raw_effects:
        parsed_sp = extract_status_effect_modifiers(eff).get("special_deltas") or {}
        for stat_k, delta_v in parsed_sp.items():
            key_u = str(stat_k or "").upper()
            if key_u in status_deltas:
                status_deltas[key_u] += _safe_int_attr(delta_v, 0)

    breakdown: Dict[str, List[Dict[str, Any]]] = {up_key: [] for up_key, _, _ in _SPECIAL_STAT_KEYS}
    total_deltas: Dict[str, int] = {up_key: 0 for up_key, _, _ in _SPECIAL_STAT_KEYS}

    sc_map = (
        spirit_court_bonuses
        if isinstance(spirit_court_bonuses, Mapping)
        else (raw_applied_sc if raw_applied_sc is not None else {})
    )
    dom_map = domain_bonuses if isinstance(domain_bonuses, Mapping) else {}
    wx_map = weather_check_modifiers if isinstance(weather_check_modifiers, Mapping) else {}

    for up_key, _, _ in _SPECIAL_STAT_KEYS:
        parts: List[tuple[str, int]] = [
            ("entity_pact", int(pact_deltas.get(up_key, 0))),
            ("equipment", int(gear_deltas.get(up_key, 0))),
            ("status_effect", int(status_deltas.get(up_key, 0))),
            ("spirit_court", _safe_int_attr(sc_map.get(up_key, 0))),
            ("domain", _safe_int_attr(dom_map.get(up_key, 0))),
            ("weather_exposure", _safe_int_attr(wx_map.get(up_key, 0))),
        ]
        if up_key == "CHA" and int(festival_cha_bonus or 0) != 0:
            parts.append(("festival_attire", int(festival_cha_bonus)))
        if up_key == "PER" and int(ranged_per_delta or 0) != 0:
            parts.append(("weather_exposure", int(ranged_per_delta)))
        for src_name, d_val in parts:
            if d_val != 0:
                breakdown[up_key].append({"source": src_name, "delta": int(d_val)})
                total_deltas[up_key] += int(d_val)

    effective_stats = {
        up_key: max(1, int(base_stats[up_key]) + int(total_deltas[up_key]))
        for up_key, _, _ in _SPECIAL_STAT_KEYS
    }
    return {
        "base": base_stats,
        "effective": effective_stats,
        "deltas": total_deltas,
        "gear_deltas": gear_deltas,
        "status_deltas": status_deltas,
        "breakdown": breakdown,
        "clothing_suppressed": clothing_suppressed,
    }


def _resolve_signature_passive_payload(
    sig: Mapping[str, Any],
    *,
    slot_name: str,
    item_type: str,
) -> Dict[str, Any]:
    """Normalize either a flat signature_passive dict or a nested E3_SIGNATURE_PASSIVES entry."""
    if any(isinstance(sig.get(k), Mapping) for k in ("weapon", "wearable", "warding")):
        slot_low = slot_name.strip().lower()
        type_low = item_type.strip().lower()
        if type_low == "weapon" or "weapon" in slot_low:
            sub_key = "weapon"
        elif slot_low in ("inner top", "outer top", "bottom", "top") or type_low == "clothing":
            sub_key = "warding"
        else:
            sub_key = "wearable"
        sub_payload = sig.get(sub_key)
        if not isinstance(sub_payload, Mapping):
            sub_payload = sig.get("wearable") or sig.get("warding") or sig.get("weapon") or {}
        merged: Dict[str, Any] = {
            k: v for k, v in sig.items() if k not in ("weapon", "wearable", "warding")
        }
        merged.update(dict(sub_payload))
        return merged
    return dict(sig)


def aggregate_equipped_signature_passives(
    equipped_items: Sequence[dict[str, Any]],
) -> Dict[str, Any]:
    """
    Aggregates E3 mythic `signature_passive` payloads across equipped items.
    Supports both flat resolved payloads and nested E3_SIGNATURE_PASSIVES entries,
    capping combined turn_regen_pct at 0.08 and on_hit_debuffs chance at 0.45.
    """
    from mechanics.items.envelope import extract_item_envelope
    from mechanics.items.equipment.metadata import canonicalize_enchantment_tier, parse_equipment_metadata

    if equipped_items is None:
        items: Sequence[Any] = ()
    elif isinstance(equipped_items, Mapping):
        items = list(equipped_items.values())
    else:
        items = equipped_items

    collected_passives: List[Dict[str, Any]] = []
    collected_ids: List[str] = []
    debuffs_by_status: Dict[str, Dict[str, Any]] = {}
    dr_bonus: Dict[str, int] = {}
    spell_mp_discount_extra: int = 0
    spell_crit_bonus: float = 0.0
    armor_penetration: float = 0.0
    init_mod: int = 0
    eva_bonus: int = 0
    raw_regen_scalar: float = 0.0
    regen_hp_pct: float = 0.0
    regen_mp_pct: float = 0.0
    retaliation_wards: List[Dict[str, Any]] = []
    status_res: Dict[str, int] = {}
    stability_shred_bonus: float = 0.0
    stability_shred_bonuses: List[Dict[str, Any]] = []

    for item in items:
        if not isinstance(item, Mapping):
            continue
        raw_env = extract_item_envelope(
            item,
            prefixes=("[ITEM_JSON]", "[GEAR_JSON]", "[SPELLBOOK_JSON]"),
            normalize=False,
        )
        raw_e = raw_env.get("enchantment_tier") if raw_env else item.get("enchantment_tier")
        if raw_e is not None and canonicalize_enchantment_tier(raw_e) != "mythic":
            continue

        meta = parse_equipment_metadata(dict(item))
        slot_name = str(meta.get("slot") or item.get("slot") or "").strip()
        item_type = str(meta.get("item_type") or item.get("item_type") or "").strip()
        if slot_name.lower() in ("bra", "underwear", "lingerie") or item_type.lower() in ("bra", "underwear", "lingerie"):
            continue

        raw_sig = meta.get("signature_passive")
        if not isinstance(raw_sig, Mapping) or not raw_sig:
            continue

        payload = _resolve_signature_passive_payload(raw_sig, slot_name=slot_name, item_type=item_type)
        collected_passives.append(payload)
        sig_id = str(payload.get("id") or "").strip()
        if sig_id:
            collected_ids.append(sig_id)

        for deb in (payload.get("on_hit_debuffs") or ()):
            if not isinstance(deb, Mapping):
                continue
            status_name = str(deb.get("status") or deb.get("ailment") or "").strip()
            if not status_name:
                continue
            raw_ch = deb.get("chance") if deb.get("chance") is not None else deb.get("proc_chance")
            ch_val = float(raw_ch if raw_ch is not None else 0.20)
            dur_val = max(1, _safe_int_attr(deb.get("duration", 2), 2))
            s_key = status_name.lower()
            if s_key not in debuffs_by_status:
                capped_ch = min(0.45, round(ch_val, 3))
                debuffs_by_status[s_key] = {
                    "status": status_name,
                    "ailment": status_name,
                    "chance": capped_ch,
                    "proc_chance": capped_ch,
                    "duration": dur_val,
                }
            else:
                prev = debuffs_by_status[s_key]
                new_ch = min(0.45, round(float(prev["chance"]) + ch_val, 3))
                prev["chance"] = new_ch
                prev["proc_chance"] = new_ch
                prev["duration"] = max(int(prev["duration"]), dur_val)

        if isinstance(payload.get("dr_bonus"), Mapping):
            for ch, val in payload["dr_bonus"].items():
                ch_key = str(ch or "").strip().lower()
                if ch_key:
                    dr_bonus[ch_key] = dr_bonus.get(ch_key, 0) + _safe_int_attr(val)

        if isinstance(payload.get("status_res"), Mapping):
            for sr_k, sr_v in payload["status_res"].items():
                sr_key = str(sr_k or "").strip().lower()
                if sr_key:
                    status_res[sr_key] = min(80, max(0, status_res.get(sr_key, 0) + _safe_int_attr(sr_v)))

        spell_mp_discount_extra += _safe_int_attr(payload.get("spell_mp_discount_extra", 0))
        spell_crit_bonus += float(payload.get("spell_crit_bonus", 0.0) or 0.0)
        armor_penetration += float(payload.get("armor_penetration", 0.0) or 0.0)
        init_mod += _safe_int_attr(payload.get("init_mod", 0))
        eva_bonus += _safe_int_attr(payload.get("eva", 0))

        tr_val = payload.get("turn_regen_pct")
        if isinstance(tr_val, Mapping):
            hp_v = max(0.0, float(tr_val.get("hp", 0.0) or 0.0))
            mp_v = max(0.0, float(tr_val.get("mp", 0.0) or 0.0))
            regen_hp_pct += hp_v
            regen_mp_pct += mp_v
            raw_regen_scalar += max(hp_v, mp_v)
        elif isinstance(tr_val, (int, float)):
            f_v = max(0.0, float(tr_val))
            regen_hp_pct += f_v
            regen_mp_pct += f_v
            raw_regen_scalar += f_v

        rw_val = payload.get("retaliation_ward")
        if isinstance(rw_val, Mapping) and rw_val:
            retaliation_wards.append(dict(rw_val))

        shred_b = max(0.0, float(payload.get("stability_shred_bonus", 0.0) or 0.0))
        if shred_b > 0.0:
            stability_shred_bonus += shred_b
            stability_shred_bonuses.append({
                "bonus": round(shred_b, 4),
                "element": str(payload.get("element") or payload.get("theme") or "").strip().lower(),
                "matching_weakness_only": bool(payload.get("matching_weakness_only", False)),
            })

    return {
        "passives": collected_passives,
        "ids": collected_ids,
        "on_hit_debuffs": list(debuffs_by_status.values()),
        "dr_bonus": dr_bonus,
        "spell_mp_discount_extra": spell_mp_discount_extra,
        "spell_crit_bonus": round(spell_crit_bonus, 2),
        "armor_penetration": round(min(0.75, max(0.0, armor_penetration)), 4),
        "init_mod": init_mod,
        "eva": eva_bonus,
        "turn_regen_pct": min(0.08, round(raw_regen_scalar, 4)),
        "turn_regen_by_resource": {
            "hp": min(0.08, round(regen_hp_pct, 4)),
            "mp": min(0.08, round(regen_mp_pct, 4)),
        },
        "retaliation_wards": retaliation_wards,
        "status_res": status_res,
        "stability_shred_bonus": round(min(0.60, stability_shred_bonus), 4),
        "stability_shred_bonuses": stability_shred_bonuses,
    }


_ARCANE_FOCUS_NAME_RE = re.compile(
    r"\b(?:wand|staff|stave|rod|catalyst|grimoire|tome|athame|orb|focus|scepter|talisman)\b",
    re.IGNORECASE,
)


def _is_magic_channel_weapon(w_meta: Dict[str, Any], item: Dict[str, Any]) -> bool:
    """Return True when a weapon is an arcane catalyst/wand/staff rather than physical/ballistic gear."""
    atk_types = [str(t or "").strip().lower() for t in (w_meta.get("attack_types") or [])]
    if "magic_channel" in atk_types:
        return True
    def_dmg = w_meta.get("default_damage")
    if isinstance(def_dmg, dict) and float(def_dmg.get("magical", 0) or 0) > 0:
        return True
    arch = str(w_meta.get("archetype") or "").strip().lower()
    if arch in ("wand", "staff", "catalyst", "athame", "focus", "orb", "tome", "grimoire"):
        return True
    item_name = str(item.get("name") or "").strip()
    return bool(item_name and _ARCANE_FOCUS_NAME_RE.search(item_name))


def _infer_actor_role(character: Mapping[str, Any], explicit_role: Optional[str] = None) -> str:
    if explicit_role is not None and str(explicit_role).strip():
        return str(explicit_role).strip().lower()
    raw_role = str(character.get("actor_role") or "").strip().lower()
    if raw_role in ("player", "companion", "enemy"):
        return raw_role
    e_type = str(character.get("entity_type") or "").strip().lower()
    if character.get("is_enemy") or character.get("is_monster") or e_type in ("enemy", "monster"):
        return "enemy"
    if (
        character.get("_is_party_npc")
        or character.get("is_summon")
        or character.get("is_autonomous_construct")
        or e_type in ("companion", "party_npc", "construct", "summon")
    ):
        return "companion"
    if character.get("tier_rank") is not None and not character.get("user_id"):
        return "enemy"
    if str(character.get("anomalous_npc_tag") or "").strip().lower() in ("civilian", "special_agent") and not character.get("user_id"):
        return "enemy" if character.get("hostile") else "companion"
    return "player"


def _empty_party_command_aura() -> Dict[str, Any]:
    return {
        "source_cha": 0,
        "atk_mult_bonus": 0.0,
        "matk_mult_bonus": 0.0,
        "acc_bonus": 0,
        "macc_bonus": 0,
        "synergy_damage_bonus_pct": 0.0,
        "synergy_cap_bonus": 0,
        "solo_parley_bonus_pct": 0.0,
        "solo_demoralize_res_pct": 0.0,
        "solo_opening_enemy_acc_penalty": 0.0,
        "solo_round1_enemy_atk_mult": 1.0,
        "parley_dc_reduction": 0,
        "parley_max_tier": 0,
        "store_discount_pct": 0,
    }


def _extract_simple_stat_map(char: Mapping[str, Any]) -> Dict[str, int]:
    nested = char.get("stats") if isinstance(char.get("stats"), Mapping) else {}
    pairs = (
        ("STR", "str_"),
        ("PER", "per_"),
        ("END", "end_"),
        ("CHA", "cha"),
        ("INT", "int_"),
        ("AGI", "agi"),
        ("LUK", "luk"),
    )
    out: Dict[str, int] = {}
    for up, low in pairs:
        val: Any = None
        for src in (char, nested):
            for k in (up, low, up.lower()):
                if src.get(k) is not None:
                    val = src.get(k)
                    break
            if val is not None:
                break
        try:
            out[up] = max(1, int(val if val is not None else cd.BASE_STAT_VALUE))
        except (TypeError, ValueError):
            out[up] = cd.BASE_STAT_VALUE
    return out


def calculate_combat_attributes(
    character: Dict[str, Any],
    equipped_items: Optional[List[Dict[str, Any]]] = None,
    scenario: Optional[str] = None,
    allow_non_combat: bool = False,
    session_id: Optional[int] = None,
    *,
    actor_role: Optional[str] = None,
    is_solo: bool = False,
) -> Dict[str, Any]:
    """
    Computes base combat attributes dynamically from a character's Core Attributes
    and any equipped gear modifiers.
    If the character's scenario is non-combat, returns 0 combat values with is_non_combat=True
    unless allow_non_combat=True (active combat/brawl resolution), while still reporting
    non-combat breakpoints and aptitude metadata.
    """
    from content.scenario_data import is_non_combat_scenario
    scen = scenario or character.get("scenario")
    resolved_role = _infer_actor_role(character if isinstance(character, Mapping) else {}, actor_role)
    if not allow_non_combat and scen and is_non_combat_scenario(scen):
        spec_mods_nc = compute_effective_special_modifiers(character, equipped_items)
        base_map_nc = _extract_simple_stat_map(character if isinstance(character, Mapping) else {})
        eff_map_nc = dict(spec_mods_nc.get("effective") or base_map_nc)
        nc_passives = evaluate_attribute_passives(
            eff_map_nc,
            base_map_nc,
            actor_role=resolved_role,
            is_non_combat=True,
            is_solo=is_solo,
        )
        nc_apt = resolve_aptitude_build_title(eff_map_nc, apex_stat=nc_passives["apex_stat"])
        return {
            "atk": 0, "matk": 0,
            "acc": 0, "macc": 0, "eva": 0, "block_chance": 0,
            "phys_dt": 0, "magic_dt": 0, "base_dt": 0, "base_magic_dt": 0,
            "phys_dr": 0.0, "magic_dr": 0.0, "gear_dr": {},
            "def": 0, "defense": 0, "mdef": 0, "magic_defense": 0,
            "crit_chance": 0, "spell_crit_chance": 0, "spell_crit_bonus": 0.0,
            "crit_success": 0.0, "crit_fail": 0.0,
            "crit_damage": 0.0, "execute_bonus": 0.0, "counter_thorns": 0.0,
            "riposte_chance": 0.0, "hp_on_kill": 0, "mp_on_kill": 0,
            "mp_on_hit": 0, "bleed_chance": 0.0, "guard_bonus": 0,
            "status_duration": 0, "first_strike_crit": 0,
            "low_light_mitigation": False,
            "initiative": 0, "gear_init_mod": 0, "round1_init_flat": 0,
            "effective_max_hp": 0, "effective_max_mp": 0,
            "base_atk": 0, "base_matk": 0,
            "base_acc": 0, "base_macc": 0, "base_eva": 0,
            "innate_phys_dt": 0, "innate_magic_dt": 0, "innate_magic_dr": 0.0,
            "main_hand_power": 0, "off_hand_power": 0,
            "main_hand_model": None, "off_hand_model": None,
            "ranged_atk": None, "versatile_braced": False,
            "hp_regen": 0, "mp_regen": 0,
            "stun_res": 0, "knockdown_res": 0, "hazard_res": 0,
            "status_res": {"stun_res": 0, "knockdown_res": 0, "hazard_res": 0},
            "heat_res": 0, "acid_res": 0,
            "poise_shred": 0.0, "poise_shred_stagger_chance": 0.0,
            "lifesteal": 0.0, "ambush_bonus": 0.0, "elemental_amp": {},
            "armor_penetration": 0.0, "style_ap_bonus": 0.0, "innate_ap": 0.0,
            "has_magic_channel": False, "catalyst_elements": set(),
            "spell_mp_discount_by_tier": {1: 0, 2: 0, 3: 0},
            "spell_mp_discount_extra": 0, "spell_mp_pct_reduction": 0.0,
            "spell_status_potency": 0.0, "status_potency_pct": 0.0,
            "party_command_aura": _empty_party_command_aura(),
            "has_unbreakable_grit": False,
            "breakpoints": nc_passives["active_breakpoints"],
            "apex_stat": nc_passives["apex_stat"],
            "aptitude_title": nc_apt,
            "attr_passives": nc_passives,
            "signature_passives": {}, "anomalous_passives": {},
            "cursed_drawbacks": [], "purified_relics": [],
            "blind_immune": False, "gas_immune": False, "stealth_bonus": 0,
            "carry_bonus": int(nc_passives["non_combat_mods"].get("carry_slots_bonus", 0) or 0),
            "elem_convert": {},
            "is_non_combat": True,
            "special_modifiers": spec_mods_nc,
        }

    spirit_bonuses: Dict[str, int] = {}
    eff_char: Dict[str, Any] = dict(character or {})
    sc_already_applied = bool(eff_char.get("_spirit_court_bonuses_applied"))
    if not eff_char.get("is_monster") and not eff_char.get("is_enemy") and not eff_char.get("is_summon"):
        try:
            from mechanics.magic.spells.spirit_court_perks import get_spirit_court_stat_bonuses

            eff_sid = session_id if session_id is not None else eff_char.get("session_id")
            if sc_already_applied:
                spirit_bonuses = dict(eff_char.get("_spirit_court_stat_bonuses") or {})
            elif eff_sid:
                spirit_bonuses = dict(get_spirit_court_stat_bonuses(int(eff_sid)) or {})
        except Exception:
            spirit_bonuses = {}

    # Normalize stat extraction supporting both top-level and nested stats dict, with safe type coercion
    def _extract_stat(k_low: str, k_up: str, default: int = cd.BASE_STAT_VALUE) -> int:
        nested = eff_char.get("stats") if isinstance(eff_char.get("stats"), dict) else {}
        for src in (eff_char, nested):
            for k in (k_low, k_up):
                val = src.get(k)
                if val is not None:
                    try:
                        return int(val)
                    except (ValueError, TypeError):
                        pass
        return default

    str_ = _extract_stat("str_", "STR")
    per_ = _extract_stat("per_", "PER")
    end_ = _extract_stat("end_", "END")
    cha = _extract_stat("cha", "CHA")
    int_ = _extract_stat("int_", "INT")
    agi = _extract_stat("agi", "AGI")
    luk = _extract_stat("luk", "LUK")
    if sc_already_applied and spirit_bonuses:
        str_ = max(1, str_ - _safe_int_attr(spirit_bonuses.get("STR", 0)))
        per_ = max(1, per_ - _safe_int_attr(spirit_bonuses.get("PER", 0)))
        end_ = max(1, end_ - _safe_int_attr(spirit_bonuses.get("END", 0)))
        cha = max(1, cha - _safe_int_attr(spirit_bonuses.get("CHA", 0)))
        int_ = max(1, int_ - _safe_int_attr(spirit_bonuses.get("INT", 0)))
        agi = max(1, agi - _safe_int_attr(spirit_bonuses.get("AGI", 0)))
        luk = max(1, luk - _safe_int_attr(spirit_bonuses.get("LUK", 0)))

    # True unmodified base stats (honoring Entity Pact `_base_stats` and excluding Spirit Court buffs)
    _pact_base_map = eff_char.get("_base_stats") if isinstance(eff_char.get("_base_stats"), Mapping) else {}
    def _true_base_stat(k_up: str, k_low: str, fallback: int) -> int:
        raw_pb = _pact_base_map.get(k_up, _pact_base_map.get(k_low))
        if raw_pb is not None:
            return max(1, _safe_int_attr(raw_pb, fallback))
        return max(1, int(fallback))

    raw_base_str = _true_base_stat("STR", "str_", str_)
    raw_base_per = _true_base_stat("PER", "per_", per_)
    raw_base_end = _true_base_stat("END", "end_", end_)
    raw_base_cha = _true_base_stat("CHA", "cha", cha)
    raw_base_int = _true_base_stat("INT", "int_", int_)
    raw_base_agi = _true_base_stat("AGI", "agi", agi)
    raw_base_luk = _true_base_stat("LUK", "luk", luk)

    def _extract_level(default: int = 1) -> int:
        nested = eff_char.get("stats") if isinstance(eff_char.get("stats"), dict) else {}
        for src in (eff_char, nested):
            for k in ("level", "tier", "agent_tier", "tier_rank"):
                val = src.get(k)
                if val is not None:
                    try:
                        return max(1, int(val))
                    except (ValueError, TypeError):
                        pass
        return default

    level = _extract_level()

    # 1. Base SPECIAL scaling
    base_atk = 10 + (str_ * 10) + (agi * 2)
    base_matk = 10 + (int_ * 10) + (per_ * 2)
    base_acc = 60 + (per_ * 4) + (agi * 2)
    base_macc = 60 + (int_ * 4) + (per_ * 2)
    base_eva = 5 + (agi * 4) + (luk * 2)

    # Innate DT / DR from Core Attributes (Unified Defense)
    innate_phys_dt = int(end_ // 2) + int(level // 4)
    innate_magic_dt = int(int_ // 2) + int(level // 4)
    innate_magic_dr = min(0.25, round(int_ * 0.02, 4))  # INT * 2%, hard-cap 25%

    # 2. Equipment modifiers (flat additions and percentage multipliers)
    flat_atk, mult_atk = 0, 0.0
    flat_matk, mult_matk = 0, 0.0
    flat_acc, flat_macc, flat_eva = 0, 0, 0
    flat_str, flat_per, flat_end, flat_cha, flat_int, flat_agi, flat_luk = 0, 0, 0, 0, 0, 0, 0
    flat_crit = 0.0
    gear_spell_crit = 0.0
    gear_def_pct = 0.0
    gear_mdef_pct = 0.0
    stun_res, knockdown_res, hazard_res = 0, 0, 0
    blind_immune, gas_immune = False, False
    stealth_bonus = 0
    block_chance = 0

    # Elemental and damage resistance affixes (DR%) plus grouped wards
    elem_res = {k: 0 for k in (_CANONICAL_RES_KEYS + _LEGACY_RES_ALIAS_KEYS)}
    grouped_wards: Dict[str, int] = {wk: 0 for wk in GROUPED_WARD_CLUSTERS}
    raw_poise_shred = 0.0
    raw_lifesteal = 0.0
    raw_ambush_bonus = 0.0
    raw_non_weapon_ap = 0.0
    raw_elem_amp: Dict[str, float] = {}
    mod_on_hit_debuffs: List[Dict[str, Any]] = []
    weapon_mod_on_hit_debuffs: List[Dict[str, Any]] = []
    mod_carry_bonus = 0
    cursed_drawbacks: List[Dict[str, Any]] = []
    purified_relics: List[Dict[str, Any]] = []
    # Vitals, initiative & regeneration
    bonus_max_hp, bonus_max_mp = 0, 0
    hp_regen, mp_regen = 0, 0
    gear_init_mod = 0
    stagger_resist = 0.0
    shield_defend_dt_bonus = 0
    shield_defend_block_bonus = 0
    shield_block_reduction = 0.40

    # Check if overt (non-concealable) combat Armor is equipped
    has_overt_combat_armor = False
    clothing_suppressed = False
    if equipped_items:
        from mechanics.items.equipment import parse_equipment_metadata
        for item in equipped_items:
            if not isinstance(item, dict):
                continue
            m = parse_equipment_metadata(item)
            is_armor, _ = _detect_combat_armor_and_clothing(item, m)
            if is_armor and not _is_armor_concealable(m):
                has_overt_combat_armor = True
                break

    has_anomalous_gear = False
    anom_passives: Dict[str, Any] = {}
    sig_eligible_items: List[Dict[str, Any]] = []
    suppressed_sig_items: List[Dict[str, Any]] = []
    suppressed_clothing_ids: List[int] = []
    inner_top_special_mods_attr: Dict[str, int] = {}
    outer_top_special_mods_attr: Dict[str, int] = {}
    if equipped_items:
        from mechanics.items.equipment import parse_equipment_metadata
        gear_tags = set()
        for item in equipped_items:
            if not isinstance(item, dict):
                continue
            meta = parse_equipment_metadata(item)
            is_anom_item = bool(meta.get("is_anomalous"))
            if is_anom_item:
                has_anomalous_gear = True
            _, is_clothing_item = _detect_combat_armor_and_clothing(item, meta)

            is_suppressed_clothing = bool(has_overt_combat_armor and is_clothing_item and not is_anom_item)
            if is_suppressed_clothing:
                clothing_suppressed = True
                suppressed_sig_items.append(item)
                suppressed_clothing_ids.append(id(item))
                raw_sup_mods = meta.get("stat_modifiers") if isinstance(meta.get("stat_modifiers"), dict) else {}
                sup_mods = _normalize_item_stat_mods(meta, raw_sup_mods, is_weapon=False)
                # Preserve magical wards, resistances, and MP regen while suppressing mundane EVA/social/physical stats
                if not is_anom_item:
                    for r_k in elem_res:
                        elem_res[r_k] += _safe_int_attr(sup_mods.get(r_k, 0))
                    for wk in grouped_wards:
                        grouped_wards[wk] += _safe_int_attr(sup_mods.get(wk, 0))
                mp_regen += _safe_int_attr(sup_mods.get("mp_regen", 0))
                if "mp_regen" not in sup_mods and meta.get("mp_regen") is not None:
                    mp_regen += _safe_int_attr(meta.get("mp_regen"))
                mods = {}
                social_mods = {}
            else:
                sig_eligible_items.append(item)
                mods = meta.get("stat_modifiers") or {}
                social_mods = meta.get("social_modifiers") or {}

            # Record cursed drawbacks and purified relics across all non-suppressed/anomalous items
            if meta.get("is_cursed_relic") or meta.get("cursed_drawback") or meta.get("anomalous_curse"):
                raw_cdb = meta.get("cursed_drawback") or meta.get("anomalous_curse")
                item_label = str(item.get("name") or meta.get("name") or "")
                slot_label = str(meta.get("slot") or item.get("slot") or "")
                if isinstance(raw_cdb, Mapping):
                    cursed_drawbacks.append({
                        "item_name": item_label,
                        "slot": slot_label,
                        **{str(k): v for k, v in raw_cdb.items()},
                    })
                else:
                    cursed_drawbacks.append({
                        "item_name": item_label,
                        "slot": slot_label,
                        "description": str(raw_cdb or "cursed"),
                    })
            if meta.get("is_purified_relic"):
                purified_relics.append({
                    "item_name": str(item.get("name") or meta.get("name") or ""),
                    "slot": str(meta.get("slot") or item.get("slot") or ""),
                    "element": str(meta.get("element") or meta.get("enchantment_theme") or ""),
                })

            # Fold in clothing social_modifiers if present (eva, luck, cha), skipping legacy duplicates
            if not is_suppressed_clothing and (isinstance(mods, dict) or isinstance(social_mods, dict)):
                m_dict = dict(mods) if isinstance(mods, dict) else {}
                if isinstance(social_mods, dict):
                    is_store_or_seasonal = bool(
                        meta.get("seasonal_tag") or meta.get("festival_limited") or meta.get("store_category")
                    )
                    for sk, sv in social_mods.items():
                        if sk in m_dict and (m_dict[sk] == sv or is_store_or_seasonal):
                            continue
                        m_dict[sk] = _safe_int_attr(m_dict.get(sk, 0)) + _safe_int_attr(sv)
                slot_low_chk = str(meta.get("slot") or item.get("slot") or "").strip().lower()
                type_low_chk = str(meta.get("item_type") or item.get("item_type") or "").strip().lower()
                is_weapon_item = (type_low_chk == "weapon" or "weapon" in slot_low_chk) and type_low_chk != "shield"
                mods = _normalize_item_stat_mods(meta, m_dict, is_weapon=is_weapon_item)
                mod_b = resolve_item_mod_bonuses(meta)
                mod_sd = mod_b["stat_deltas"]

                flat_atk += mods.get("atk", 0) + _safe_int_attr(mod_sd.get("atk", 0))
                mult_atk += mods.get("atk_pct", 0.0)
                gear_def_pct += float(mods.get("def_pct", 0.0) or 0.0)
                flat_matk += mods.get("matk", 0) + _safe_int_attr(mod_sd.get("matk", 0))
                mult_matk += mods.get("matk_pct", 0.0)
                gear_mdef_pct += float(mods.get("mdef_pct", 0.0) or 0.0)
                flat_acc += mods.get("acc", 0) + _safe_int_attr(mod_sd.get("acc", 0))
                flat_macc += mods.get("macc", 0) + _safe_int_attr(mod_sd.get("macc", 0))
                gear_spell_crit += float(mods.get("spell_crit_bonus", 0.0) or 0.0) + float(mod_sd.get("spell_crit_bonus", 0.0) or 0.0)
                stun_res += _safe_int_attr(mods.get("stun_res", 0)) + _safe_int_attr(mod_sd.get("stun_res", 0))
                knockdown_res += _safe_int_attr(mods.get("knockdown_res", 0)) + _safe_int_attr(mod_sd.get("knockdown_res", 0))
                hazard_res += _safe_int_attr(mods.get("hazard_res", 0)) + _safe_int_attr(mod_sd.get("hazard_res", 0))
                raw_poise_shred += _as_ratio(mods.get("poise_shred", 0.0)) + _as_ratio(mod_sd.get("poise_shred", 0.0))
                raw_lifesteal += _as_ratio(mods.get("lifesteal", 0.0)) + _as_ratio(mod_sd.get("lifesteal", 0.0))
                raw_ambush_bonus += _as_ratio(mods.get("ambush_bonus", 0.0)) + _as_ratio(mod_sd.get("ambush_bonus", 0.0))
                if not is_weapon_item and mods.get("armor_penetration") is not None:
                    raw_non_weapon_ap += _as_ratio(mods.get("armor_penetration", 0.0))
                if not is_weapon_item and mod_sd.get("armor_penetration"):
                    raw_non_weapon_ap += _as_ratio(mod_sd.get("armor_penetration", 0.0))
                if isinstance(mods.get("elemental_amp"), Mapping):
                    for amp_k, amp_v in mods["elemental_amp"].items():
                        amp_key = str(amp_k or "").strip().lower()
                        if not amp_key:
                            continue
                        raw_elem_amp[amp_key] = raw_elem_amp.get(amp_key, 0.0) + max(0.0, _as_ratio(amp_v))
                mod_conc_delta = _safe_int_attr(mod_b["stealth"]["concealment_delta"])
                item_stealth_contrib = (
                    _safe_int_attr(mods.get("stealth", 0))
                    + _safe_int_attr(mods.get("stealth_bonus", 0))
                    + _safe_int_attr(mod_sd.get("stealth", 0))
                )
                if isinstance(meta.get("stealth_profile"), Mapping):
                    if "stealth" not in mods:
                        item_stealth_contrib += max(
                            0,
                            _safe_int_attr(meta["stealth_profile"].get("concealment", 0))
                            + mod_conc_delta,
                        )
                    elif mod_conc_delta != 0:
                        item_stealth_contrib = max(0, item_stealth_contrib + mod_conc_delta)
                elif mod_conc_delta != 0:
                    item_stealth_contrib = max(0, item_stealth_contrib + mod_conc_delta)
                stealth_bonus += item_stealth_contrib
                if mods.get("blind_immune") or meta.get("blind_immune"):
                    blind_immune = True
                if mods.get("gas_immune") or meta.get("gas_immune"):
                    gas_immune = True

                # Evasion resolution: inspect mods, fallback to base_eva, then stats
                eva_val = mods.get("eva")
                if eva_val is None:
                    eva_val = meta.get("base_eva")
                if eva_val is None:
                    eva_val = meta.get("stats", {}).get("eva", 0)
                flat_eva += (eva_val or 0) + _safe_int_attr(mod_sd.get("eva", 0))

                flat_crit += mods.get("crit", 0.0) + float(mod_sd.get("crit", 0.0))

                top_slot = "" if is_anom_item else _resolve_top_layer_slot(item, meta)
                if top_slot in ("Inner Top", "Outer Top"):
                    target_bucket = inner_top_special_mods_attr if top_slot == "Inner Top" else outer_top_special_mods_attr
                    for stat_k, delta_v in _collect_item_special_mods(meta).items():
                        target_bucket[stat_k] = target_bucket.get(stat_k, 0) + int(delta_v)
                else:
                    flat_str += _safe_int_attr(mods.get("str", mods.get("str_", 0))) + _safe_int_attr(mod_sd.get("str", 0))
                    flat_end += _safe_int_attr(mods.get("end", mods.get("end_", 0))) + _safe_int_attr(mod_sd.get("end", 0))
                    flat_int += _safe_int_attr(mods.get("int", mods.get("int_", 0))) + _safe_int_attr(mod_sd.get("int", 0))
                    flat_agi += _safe_int_attr(mods.get("agi", 0)) + _safe_int_attr(mod_sd.get("agi", 0))
                    flat_luk += (
                        _safe_int_attr(mods.get("luk", 0))
                        + _safe_int_attr(mods.get("luck", 0))
                        + _safe_int_attr(mod_sd.get("luk", 0))
                    )

                    # Perception modifier from gear (helmets, visors, eyewear)
                    item_per = _safe_int_attr(mods.get("per", mods.get("per_", 0)))
                    if item_per < 0:
                        # Enforce strict maximum penalty of -1 PER for full-face helmets / sensory occlusion
                        flat_per += max(-1, item_per)
                    else:
                        flat_per += item_per
                    flat_per += _safe_int_attr(mod_sd.get("per", 0))

                    # Charisma modifier from gear (formal clothing, jewelry)
                    flat_cha += _safe_int_attr(mods.get("cha", 0)) + _safe_int_attr(mod_sd.get("cha", 0))

                if not is_anom_item:
                    for r_k in elem_res:
                        elem_res[r_k] += _safe_int_attr(mods.get(r_k, 0)) + _safe_int_attr(mod_sd.get(r_k, 0))
                # Grouped wards are not aggregated by aggregate_equipped_anomalous_passives(), so always sum them here.
                for wk in grouped_wards:
                    grouped_wards[wk] += _safe_int_attr(mods.get(wk, 0)) + _safe_int_attr(mod_sd.get(wk, 0))

                bonus_max_hp += mods.get("max_hp", 0) + _safe_int_attr(mod_sd.get("max_hp", 0))
                bonus_max_mp += mods.get("max_mp", 0) + _safe_int_attr(mod_sd.get("max_mp", 0))
                hp_regen += mods.get("hp_regen", 0) + _safe_int_attr(mod_sd.get("hp_regen", 0))
                mp_regen += mods.get("mp_regen", 0) + _safe_int_attr(mod_sd.get("mp_regen", 0))
                item_init, mp_regen_fb, item_stag_res, s_dt_b, s_blk_b, s_blk_red = _resolve_item_gear_defaults(item, meta, mods)
                gear_init_mod += item_init + _safe_int_attr(mod_sd.get("init_mod", 0))
                mp_regen += mp_regen_fb
                stagger_resist = max(stagger_resist, item_stag_res)
                shield_defend_dt_bonus += s_dt_b
                shield_defend_block_bonus += s_blk_b
                if s_blk_red > 0.0:
                    shield_block_reduction = s_blk_red
                block_chance += _safe_int_attr(mod_sd.get("block_chance", 0))
                mod_carry_bonus += _safe_int_attr(mod_b["carry_bonus"])
                for m_trait in mod_b["functional_traits"]:
                    gear_tags.add(str(m_trait).lower())
                if not is_weapon_item:
                    mod_on_hit_debuffs.extend(dict(d) for d in mod_b["on_hit_debuffs"])

            if not is_suppressed_clothing and "block_chance" in meta:
                block_chance += meta.get("block_chance", 0)

            # Collect gear tags & special traits
            tags_obj = meta.get("tags") or {}
            if isinstance(tags_obj, dict):
                for val in tags_obj.values():
                    if isinstance(val, list):
                        for v in val: gear_tags.add(str(v).lower())
                    elif isinstance(val, str):
                        gear_tags.add(val.lower())
            elif isinstance(tags_obj, list):
                for v in tags_obj: gear_tags.add(str(v).lower())
            for trait in meta.get("special_traits", []):
                gear_tags.add(str(trait).lower())
            if meta.get("archetype"):
                gear_tags.add(str(meta["archetype"]).lower())

        if has_anomalous_gear:
            try:
                from mechanics.items.anomalous_gear import aggregate_equipped_anomalous_passives
                anom_passives = aggregate_equipped_anomalous_passives(equipped_items)
                flat_acc += int(anom_passives.get("bonus_acc", 0) or 0)
                flat_eva += int(anom_passives.get("bonus_eva", 0) or 0)
                for a_el, a_pct in (anom_passives.get("elemental_res_pct") or {}).items():
                    rk = f"{a_el}_res"
                    if rk in elem_res:
                        elem_res[rk] += int(a_pct)
            except Exception:
                anom_passives = {}

        sig_passives = aggregate_equipped_signature_passives(sig_eligible_items)
        sup_sig_passives = aggregate_equipped_signature_passives(suppressed_sig_items) if suppressed_sig_items else {}
        if sup_sig_passives:
            for s_ch, s_val in (sup_sig_passives.get("dr_bonus") or {}).items():
                sig_passives.setdefault("dr_bonus", {})
                sig_passives["dr_bonus"][s_ch] = sig_passives["dr_bonus"].get(s_ch, 0) + int(s_val)
            sup_regen = float(sup_sig_passives.get("turn_regen_pct", 0.0) or 0.0)
            if sup_regen > 0.0:
                sig_passives["turn_regen_pct"] = min(0.08, round(float(sig_passives.get("turn_regen_pct", 0.0) or 0.0) + sup_regen, 4))
            sup_tr_by_res = sup_sig_passives.get("turn_regen_by_resource") or {}
            if sup_tr_by_res:
                cur_tr_by_res = dict(sig_passives.get("turn_regen_by_resource") or {})
                cur_tr_by_res["hp"] = min(0.08, round(float(cur_tr_by_res.get("hp", 0.0) or 0.0) + float(sup_tr_by_res.get("hp", 0.0) or 0.0), 4))
                cur_tr_by_res["mp"] = min(0.08, round(float(cur_tr_by_res.get("mp", 0.0) or 0.0) + float(sup_tr_by_res.get("mp", 0.0) or 0.0), 4))
                sig_passives["turn_regen_by_resource"] = cur_tr_by_res
            sup_sr_map = sup_sig_passives.get("status_res") or {}
            if sup_sr_map:
                cur_sr_map = dict(sig_passives.get("status_res") or {})
                for sr_k, sr_v in sup_sr_map.items():
                    cur_sr_map[sr_k] = min(80, max(0, _safe_int_attr(cur_sr_map.get(sr_k, 0)) + _safe_int_attr(sr_v)))
                sig_passives["status_res"] = cur_sr_map
            for rw in (sup_sig_passives.get("retaliation_wards") or ()):
                sig_passives.setdefault("retaliation_wards", []).append(rw)
        if sig_passives.get("dr_bonus"):
            for s_ch, s_val in sig_passives["dr_bonus"].items():
                s_low = str(s_ch or "").strip().lower()
                s_canon = resolve_canonical_element(s_low)
                rk = "aether_res" if s_low == "aether" else f"{s_canon}_res"
                if rk in elem_res:
                    elem_res[rk] += int(s_val)
        gear_init_mod += int(sig_passives.get("init_mod", 0) or 0)
        flat_eva += int(sig_passives.get("eva", 0) or 0)
    else:
        gear_tags = set()
        sig_passives = aggregate_equipped_signature_passives(())

    folded_top_deltas = _fold_top_layer_special_deltas(inner_top_special_mods_attr, outer_top_special_mods_attr)
    flat_str += folded_top_deltas.get("STR", 0)
    flat_per += folded_top_deltas.get("PER", 0)
    flat_end += folded_top_deltas.get("END", 0)
    flat_cha += folded_top_deltas.get("CHA", 0)
    flat_int += folded_top_deltas.get("INT", 0)
    flat_agi += folded_top_deltas.get("AGI", 0)
    flat_luk += folded_top_deltas.get("LUK", 0)

    # Active Status Effects & Consumable Buffs/Debuffs Resolution
    buff_dt = 0
    dt_degrade_pct = 0.0
    buff_dr = 0.0
    status_init_mod = 0
    status_crit_flat = 0.0
    status_block_add = 0
    status_max_hp_bonus = 0
    status_max_hp_bonus_pct = 0.0
    status_max_mp_bonus = 0
    status_max_mp_bonus_pct = 0.0
    status_hp_regen = 0
    status_mp_regen = 0
    status_elem_dr: Dict[str, float] = {}
    status_status_res: Dict[str, int] = {}
    status_effects = character.get("status_effects") or []
    if isinstance(status_effects, str):
        s_raw = status_effects.strip()
        if s_raw.startswith("["):
            try:
                status_effects = json.loads(s_raw)
            except (ValueError, TypeError):
                status_effects = [p.strip() for p in s_raw.split(",") if p.strip()]
        elif s_raw:
            status_effects = [p.strip() for p in s_raw.split(",") if p.strip()]
        else:
            status_effects = []
    if not isinstance(status_effects, (list, tuple, set)):
        status_effects = []
    applied_fatigue_acc_penalty = False
    applied_refreshed_eva = False
    for eff in status_effects:
        parsed_eff = extract_status_effect_modifiers(eff)
        eff_clean_name = parsed_eff["name"]
        if not eff_clean_name:
            continue
        if eff_clean_name in ("study fatigue", "mental burnout"):
            if not applied_fatigue_acc_penalty:
                flat_acc += int(parsed_eff["acc_flat"] or -10)
                applied_fatigue_acc_penalty = True
        elif eff_clean_name == "refreshed mind":
            if not applied_refreshed_eva:
                flat_eva += int(parsed_eff["eva_flat"] or 10)
                applied_refreshed_eva = True
        else:
            # Only fold explicit [±N ACC] bracket overrides here; unbracketed registry acc_flat
            # is owned by get_status_stat_modifiers()["accuracy_bonus"] (and blinded by accuracy_mult=0.6)
            # so player_turn.py / enemy_turn.py / ally_turn.py do not double-count accuracy modifiers.
            if parsed_eff.get("has_acc_bracket"):
                flat_acc += int(parsed_eff["acc_flat"])
                flat_macc += int(parsed_eff["acc_flat"])
            flat_eva += int(parsed_eff["eva_flat"])

        flat_macc += _safe_int_attr(parsed_eff.get("macc_flat", 0))
        buff_dt += int(parsed_eff["dt_flat"])
        dt_degrade_pct += float(parsed_eff["dt_degrade_pct"])
        buff_dr += float(parsed_eff["dr_add"])
        mult_atk += float(parsed_eff["atk_mult"])
        mult_matk += float(parsed_eff["matk_mult"])
        status_init_mod += int(parsed_eff["init_flat"])
        status_crit_flat += float(parsed_eff["crit_flat"])
        status_block_add += int(parsed_eff["block_add"])
        status_max_hp_bonus += _safe_int_attr(parsed_eff.get("max_hp_bonus", 0))
        status_max_hp_bonus_pct += float(parsed_eff.get("max_hp_bonus_pct", 0.0) or 0.0)
        status_max_mp_bonus += _safe_int_attr(parsed_eff.get("max_mp_bonus", 0))
        status_max_mp_bonus_pct += float(parsed_eff.get("max_mp_bonus_pct", 0.0) or 0.0)
        status_hp_regen += _safe_int_attr(parsed_eff.get("hp_regen", 0))
        status_mp_regen += _safe_int_attr(parsed_eff.get("mp_regen", 0))

        eff_edr = parsed_eff.get("elem_dr")
        if isinstance(eff_edr, Mapping):
            for e_ch, e_ratio in eff_edr.items():
                ch_key = str(e_ch or "").strip().lower()
                if ch_key:
                    status_elem_dr[ch_key] = round(status_elem_dr.get(ch_key, 0.0) + float(e_ratio or 0.0), 4)

        eff_sr = parsed_eff.get("status_res")
        if isinstance(eff_sr, Mapping):
            for sr_k, sr_v in eff_sr.items():
                sk_low = str(sr_k or "").strip().lower()
                sv_i = _safe_int_attr(sr_v, 0)
                if sk_low and sv_i > 0:
                    status_status_res[sk_low] = status_status_res.get(sk_low, 0) + sv_i

        sp_deltas = parsed_eff["special_deltas"]
        flat_cha += int(sp_deltas.get("CHA", 0))
        flat_per += int(sp_deltas.get("PER", 0))
        flat_str += int(sp_deltas.get("STR", 0))
        flat_end += int(sp_deltas.get("END", 0))
        flat_int += int(sp_deltas.get("INT", 0))
        flat_agi += int(sp_deltas.get("AGI", 0))
        flat_luk += int(sp_deltas.get("LUK", 0))

    # Apply Spec §2.2 consumable regen caps before summing with gear regen
    hp_regen += max(0, min(50, status_hp_regen))
    mp_regen += max(0, min(25, status_mp_regen))


    # Check canonical combat hand slots and stance via Layer-2 slot engine
    from mechanics.items.equipment import parse_equipment_metadata
    from mechanics.items.equipment.slots import compute_slot_states

    equipment_by_slot = build_equipment_by_slot(equipped_items, parse_equipment_metadata)
    _, combat_stance = compute_slot_states(equipment_by_slot)
    main_item = equipment_by_slot.get("Main Weapon")
    offhand_item = equipment_by_slot.get("Off-Hand Weapon")
    main_weapon_meta = parse_equipment_metadata(main_item) if main_item else None
    offhand_weapon_meta = parse_equipment_metadata(offhand_item) if offhand_item else None
    main_mod_b = resolve_item_mod_bonuses(main_weapon_meta)
    off_mod_b = resolve_item_mod_bonuses(offhand_weapon_meta)
    mod_elem_convert: Dict[str, float] = {}

    # Weapon Multiplier Resolution
    weapon_mult = 1.0
    magic_weapon_mult = 1.0
    crit_bonus_from_weapon = 0.0
    versatile_bonus_applied = False
    versatile_braced_applied = False
    equipped_weapon_handedness = None
    dual_wield_active = False
    finesse_single_wield_applied = False
    style_ap_bonus = 0.0
    offhand_followup_chance = 0.0
    has_magic_channel = False
    active_catalyst_metas: List[Mapping[str, Any]] = []
    spell_crit_bonus = gear_spell_crit

    if main_item and main_weapon_meta is not None:
        weapon_mult, magic_weapon_mult, crit_bonus_from_weapon = _resolve_weapon_multipliers(main_weapon_meta, main_item)
        weapon_mult += float(main_mod_b["stat_deltas"].get("mult_delta", 0.0))
        for ec_k, ec_v in main_mod_b["elem_convert"].items():
            mod_elem_convert[ec_k] = min(0.50, round(mod_elem_convert.get(ec_k, 0.0) + float(ec_v), 4))
        equipped_weapon_handedness = main_weapon_meta.get("handedness", "1H")
        if _is_magic_channel_weapon(dict(main_weapon_meta), main_item):
            has_magic_channel = True
            active_catalyst_metas.append(main_weapon_meta)
            spell_crit_bonus += float(main_weapon_meta.get("spell_crit_bonus", crit_bonus_from_weapon) or 0.0)
    elif combat_stance == "offhand_only" and offhand_item and offhand_weapon_meta is not None:
        weapon_mult, magic_weapon_mult, crit_bonus_from_weapon = _resolve_weapon_multipliers(offhand_weapon_meta, offhand_item)
        weapon_mult += float(off_mod_b["stat_deltas"].get("mult_delta", 0.0))
        for ec_k, ec_v in off_mod_b["elem_convert"].items():
            mod_elem_convert[ec_k] = min(0.50, round(mod_elem_convert.get(ec_k, 0.0) + float(ec_v), 4))
        equipped_weapon_handedness = offhand_weapon_meta.get("handedness", "1H")
        if _is_magic_channel_weapon(dict(offhand_weapon_meta), offhand_item):
            has_magic_channel = True
            active_catalyst_metas.append(offhand_weapon_meta)
            spell_crit_bonus += float(offhand_weapon_meta.get("spell_crit_bonus", crit_bonus_from_weapon) or 0.0)

    # Slot-Driven Loadout Stance Resolution (replaces legacy 1.15x Dual-Wield/2H multipliers)
    if combat_stance == "dual_wield":
        dual_wield_active = True
        gear_init_mod += 4
        offhand_followup_chance = 0.15
        flat_acc -= 5
        if offhand_weapon_meta is not None:
            crit_bonus_from_weapon += float(offhand_weapon_meta.get("crit_bonus", 0.0))
            if offhand_item and _is_magic_channel_weapon(dict(offhand_weapon_meta), offhand_item):
                has_magic_channel = True
                active_catalyst_metas.append(offhand_weapon_meta)
                spell_crit_bonus += float(offhand_weapon_meta.get("spell_crit_bonus", offhand_weapon_meta.get("crit_bonus", 0.0)) or 0.0)
    elif combat_stance in ("versatile_2h", "two_handed"):
        main_schema_ver = _safe_int_attr(main_weapon_meta.get("schema_version", 1), 1) if main_weapon_meta else 1
        if combat_stance == "versatile_2h" or main_schema_ver < 2:
            weapon_mult *= 1.20
            gear_init_mod -= 4
            style_ap_bonus = 0.10
            if combat_stance == "versatile_2h":
                crit_bonus_from_weapon += 4.0
                versatile_bonus_applied = True
    elif combat_stance == "versatile_braced":
        flat_acc += 10
        crit_bonus_from_weapon += 6.0
        versatile_braced_applied = True
    elif combat_stance == "finesse_1h":
        flat_eva += 2
        finesse_single_wield_applied = True

    spell_crit_bonus += float(sig_passives.get("spell_crit_bonus", 0.0) or 0.0)
    style_ap_bonus = min(0.75, max(0.0, style_ap_bonus + float(sig_passives.get("armor_penetration", 0.0) or 0.0) + raw_non_weapon_ap))
    main_is_2h = bool(
        main_weapon_meta is not None
        and str(main_weapon_meta.get("handedness") or "").strip().lower() in ("2h", "two-handed", "two_handed", "two handed")
    )
    weapon_ap_total = 0.0
    if combat_stance == "offhand_only":
        if offhand_weapon_meta is not None:
            weapon_ap_total += max(0.0, _resolve_base_weapon_ap(offhand_weapon_meta))
            weapon_ap_total += max(0.0, _as_ratio(off_mod_b["stat_deltas"].get("armor_penetration", 0.0)))
            weapon_mod_on_hit_debuffs.extend(dict(d) for d in off_mod_b["on_hit_debuffs"])
    else:
        if main_weapon_meta is not None:
            weapon_ap_total += max(0.0, _resolve_base_weapon_ap(main_weapon_meta))
            weapon_ap_total += max(0.0, _as_ratio(main_mod_b["stat_deltas"].get("armor_penetration", 0.0)))
            weapon_mod_on_hit_debuffs.extend(dict(d) for d in main_mod_b["on_hit_debuffs"])
        if combat_stance == "dual_wield" and not main_is_2h and offhand_weapon_meta is not None:
            weapon_ap_total += max(0.0, _resolve_base_weapon_ap(offhand_weapon_meta))
            weapon_ap_total += max(0.0, _as_ratio(off_mod_b["stat_deltas"].get("armor_penetration", 0.0)))
            weapon_mod_on_hit_debuffs.extend(dict(d) for d in off_mod_b["on_hit_debuffs"])
    total_armor_penetration = min(0.75, max(0.0, style_ap_bonus + weapon_ap_total))

    sig_mp_extra = int(sig_passives.get("spell_mp_discount_extra", 0) or 0)
    explicit_cat_discounts = [
        _safe_int_attr(cm.get("mp_discount"))
        for cm in active_catalyst_metas
        if cm.get("mp_discount") is not None
    ]
    if has_magic_channel and explicit_cat_discounts:
        base_cat_disc = max(0, max(explicit_cat_discounts))
        tier_discounts = {
            1: base_cat_disc + 1,
            2: base_cat_disc,
            3: max(0, base_cat_disc - 1),
        }
        spell_mp_discount_by_tier = {t: v + sig_mp_extra for t, v in tier_discounts.items()}
    elif has_magic_channel:
        spell_mp_discount_by_tier = {t: v + sig_mp_extra for t, v in {1: 2, 2: 1, 3: 0}.items()}
    else:
        spell_mp_discount_by_tier = {t: sig_mp_extra for t in (1, 2, 3)}

    catalyst_elements: set[str] = set()
    for cm in active_catalyst_metas:
        for raw_k in (
            cm.get("element"),
            cm.get("elem_convert_type"),
            cm.get("anomalous_element"),
            cm.get("enchantment_theme"),
        ):
            if raw_k and str(raw_k).strip().lower() not in ("", "none", "defense", "agility", "physical", "magical"):
                canon = resolve_canonical_element(str(raw_k))
                if canon in CANONICAL_ELEMENTS:
                    catalyst_elements.add(canon)
        dmg_types_c = cm.get("damage_types")
        if isinstance(dmg_types_c, Mapping):
            for dt_k, dt_v in dmg_types_c.items():
                if float(dt_v or 0.0) <= 0.0:
                    continue
                dt_low = str(dt_k or "").strip().lower()
                if dt_low in ("", "none", "physical", "magical", "ballistic", "explosive", "energy"):
                    continue
                canon = resolve_canonical_element(dt_low)
                if canon in CANONICAL_ELEMENTS:
                    catalyst_elements.add(canon)
        stat_mods_c = cm.get("stat_modifiers")
        if isinstance(stat_mods_c, Mapping):
            for sm_k, sm_v in stat_mods_c.items():
                if str(sm_k).endswith("_convert") and float(sm_v or 0.0) > 0.0:
                    canon = resolve_canonical_element(str(sm_k).split("_", 1)[0])
                    if canon in CANONICAL_ELEMENTS:
                        catalyst_elements.add(canon)
        mod_b_c = resolve_item_mod_bonuses(cm)
        for ec_k, ec_v in (mod_b_c.get("elem_convert") or {}).items():
            if float(ec_v or 0.0) > 0.0:
                canon = resolve_canonical_element(str(ec_k))
                if canon in CANONICAL_ELEMENTS:
                    catalyst_elements.add(canon)

    # Fold temporary Spirit Court bonuses into effective deltas (never base stats or Apex checks)
    if spirit_bonuses:
        flat_str += _safe_int_attr(spirit_bonuses.get("STR", 0))
        flat_per += _safe_int_attr(spirit_bonuses.get("PER", 0))
        flat_end += _safe_int_attr(spirit_bonuses.get("END", 0))
        flat_cha += _safe_int_attr(spirit_bonuses.get("CHA", 0))
        flat_int += _safe_int_attr(spirit_bonuses.get("INT", 0))
        flat_agi += _safe_int_attr(spirit_bonuses.get("AGI", 0))
        flat_luk += _safe_int_attr(spirit_bonuses.get("LUK", 0))

    # Effective Core Attributes after gear, temporary status effects, and Spirit Court bonuses
    effective_str = max(1, str_ + flat_str)
    effective_per = max(1, per_ + flat_per)
    effective_end = max(1, end_ + flat_end)
    effective_cha = max(1, cha + flat_cha)
    effective_int = max(1, int_ + flat_int)
    effective_agi = max(1, agi + flat_agi)
    effective_luk = max(1, luk + flat_luk)

    base_attr_map: Dict[str, int] = {
        "STR": raw_base_str,
        "PER": raw_base_per,
        "END": raw_base_end,
        "CHA": raw_base_cha,
        "INT": raw_base_int,
        "AGI": raw_base_agi,
        "LUK": raw_base_luk,
    }
    eff_attr_map: Dict[str, int] = {
        "STR": effective_str,
        "PER": effective_per,
        "END": effective_end,
        "CHA": effective_cha,
        "INT": effective_int,
        "AGI": effective_agi,
        "LUK": effective_luk,
    }
    attr_passives = evaluate_attribute_passives(
        eff_attr_map,
        base_attr_map,
        actor_role=resolved_role,
        is_non_combat=False,
        is_solo=bool(is_solo),
    )
    bp_cm = attr_passives["combat_mods"]
    aptitude_title = resolve_aptitude_build_title(eff_attr_map, apex_stat=attr_passives["apex_stat"])

    # Dual Core Attribute hooks + scoped 4/7/10/11 breakpoints
    innate_phys_dt = int(effective_end // 2) + int(level // 4)
    innate_magic_dt = int(effective_int // 2) + int(level // 4)
    innate_magic_dr = min(0.25, round(effective_int * 0.02, 4))

    raw_poise_shred += (effective_str * 0.015) + float(bp_cm.get("stagger_shred_pct", 0.0) or 0.0)
    stagger_resist += (effective_str * 0.015) + float(bp_cm.get("stagger_res_pct", 0.0) or 0.0)
    knockdown_res += (effective_str * 2) + int(round(float(bp_cm.get("knockdown_res_pct", 0.0) or 0.0) * 100))
    hazard_res += (effective_end * 2) + int(round(float(bp_cm.get("hazard_res_pct", 0.0) or 0.0) * 100))
    stun_res += (effective_end * 2) + int(round(float(bp_cm.get("stun_res_pct", 0.0) or 0.0) * 100))
    mod_carry_bonus += int(bp_cm.get("carry_slots_bonus", 0) or 0)
    stealth_bonus += int(bp_cm.get("stealth_bonus", 0) or 0)
    hp_regen += int(bp_cm.get("hp_regen_bonus", 0) or 0)
    if int(bp_cm.get("hp_regen_floor", 0) or 0) > 0:
        hp_regen = max(hp_regen, int(bp_cm["hp_regen_floor"]))
    mp_regen += int(bp_cm.get("mp_regen_bonus", 0) or 0)

    if combat_stance in ("dual_wield", "finesse_1h"):
        offhand_followup_chance = min(
            0.75,
            offhand_followup_chance + (effective_agi * 0.015) + float(bp_cm.get("offhand_followup_chance", 0.0) or 0.0),
        )
    else:
        offhand_followup_chance = 0.0

    innate_ap = round((effective_per * 0.015) + float(bp_cm.get("ap_bonus", 0.0) or 0.0), 4)
    style_ap_bonus = min(0.75, max(0.0, style_ap_bonus + innate_ap))
    total_armor_penetration = min(0.75, max(0.0, style_ap_bonus + weapon_ap_total))

    spell_status_potency = round((effective_int * 0.02) + float(bp_cm.get("spell_potency_pct", 0.0) or 0.0), 4)
    status_potency_pct = round((effective_int * 0.02) + float(bp_cm.get("status_potency_pct", 0.0) or 0.0), 4)
    bp_spell_mp_flat = int(bp_cm.get("spell_mp_flat_reduction", 0) or 0)
    if bp_spell_mp_flat > 0:
        sig_mp_extra += bp_spell_mp_flat
        spell_mp_discount_by_tier = {
            t: int(v) + bp_spell_mp_flat
            for t, v in spell_mp_discount_by_tier.items()
        }
    spell_mp_pct_reduction = min(0.50, max(0.0, float(bp_cm.get("spell_mp_pct_reduction", 0.0) or 0.0)))
    spell_crit_bonus += float(bp_cm.get("spell_crit_chance", 0.0) or 0.0) * 100.0
    bp_crit_flat_pct = float(bp_cm.get("crit_chance", 0.0) or 0.0) * 100.0

    if resolved_role in ("player", "companion"):
        aura_atk_pct = round(max(0, effective_cha - 3) * 0.02 + float(bp_cm.get("companion_atk_mult_bonus", 0.0) or 0.0), 4)
        aura_acc_flat = max(0, effective_cha - 3) + int(bp_cm.get("companion_acc_bonus", 0) or 0)
        party_command_aura: Dict[str, Any] = {
            "source_cha": effective_cha,
            "atk_mult_bonus": aura_atk_pct,
            "matk_mult_bonus": aura_atk_pct,
            "acc_bonus": aura_acc_flat,
            "macc_bonus": aura_acc_flat,
            "synergy_damage_bonus_pct": round(float(bp_cm.get("synergy_damage_bonus_pct", 0.0) or 0.0), 4),
            "synergy_cap_bonus": int(bp_cm.get("synergy_cap_bonus", 0) or 0),
            "solo_parley_bonus_pct": round(float(bp_cm.get("solo_parley_bonus_pct", 0.0) or 0.0), 4),
            "solo_demoralize_res_pct": round(float(bp_cm.get("solo_demoralize_res_pct", 0.0) or 0.0), 4),
            "solo_opening_enemy_acc_penalty": round(max(0, effective_cha - 3) * 0.02, 4),
            "solo_round1_enemy_atk_mult": float(bp_cm.get("solo_round1_enemy_atk_mult", 1.0) or 1.0),
            "parley_dc_reduction": int(bp_cm.get("parley_dc_reduction", 0) or 0),
            "parley_max_tier": int(bp_cm.get("parley_max_tier", 0) or 0),
            "store_discount_pct": int(bp_cm.get("store_discount_pct", 0) or 0),
        }
    else:
        party_command_aura = _empty_party_command_aura()

    # Recalculate base accuracy, evasion, and attack power using effective SPECIAL
    base_acc_eff = 60 + (effective_per * 4) + (effective_agi * 2)
    base_macc_eff = 60 + (effective_int * 4) + (effective_per * 2)
    base_eva_eff = 5 + (effective_agi * 4) + (effective_luk * 2)

    level_bonus = max(0, (level - 1) * 2)
    base_strike_power = 10 + (effective_str * 10) + (effective_agi * 2) + level_bonus
    base_arcane_power = 10 + (effective_int * 10) + (effective_per * 2) + level_bonus

    offhand_weapon_mult = 1.0
    offhand_magic_weapon_mult = 1.0
    if offhand_item and offhand_weapon_meta is not None:
        offhand_weapon_mult, offhand_magic_weapon_mult, _ = _resolve_weapon_multipliers(offhand_weapon_meta, offhand_item)
        offhand_weapon_mult += float(off_mod_b["stat_deltas"].get("mult_delta", 0.0))

    if main_item and main_weapon_meta is not None:
        main_profile = _compute_hand_attack_profile(
            weapon_meta=main_weapon_meta,
            weapon_item=main_item,
            effective_str=effective_str,
            effective_per=effective_per,
            effective_int=effective_int,
            effective_agi=effective_agi,
            level=level,
            flat_atk=flat_atk,
            mult_atk=mult_atk,
            flat_matk=flat_matk,
            mult_matk=mult_matk,
            weapon_mult=weapon_mult,
            magic_weapon_mult=magic_weapon_mult,
            mod_proj_damage_delta=_safe_int_attr(main_mod_b["stat_deltas"].get("projectile_damage_delta", 0)),
        )
    elif combat_stance == "offhand_only":
        main_profile = {"model": None, "power": 0}
    else:
        main_profile = _compute_hand_attack_profile(
            weapon_meta=None,
            weapon_item=None,
            effective_str=effective_str,
            effective_per=effective_per,
            effective_int=effective_int,
            effective_agi=effective_agi,
            level=level,
            flat_atk=flat_atk,
            mult_atk=mult_atk,
            flat_matk=flat_matk,
            mult_matk=mult_matk,
            weapon_mult=weapon_mult,
            magic_weapon_mult=magic_weapon_mult,
        )

    if offhand_item and offhand_weapon_meta is not None:
        off_profile = _compute_hand_attack_profile(
            weapon_meta=offhand_weapon_meta,
            weapon_item=offhand_item,
            effective_str=effective_str,
            effective_per=effective_per,
            effective_int=effective_int,
            effective_agi=effective_agi,
            level=level,
            flat_atk=flat_atk,
            mult_atk=mult_atk,
            flat_matk=flat_matk,
            mult_matk=mult_matk,
            weapon_mult=offhand_weapon_mult,
            magic_weapon_mult=offhand_magic_weapon_mult,
            mod_proj_damage_delta=_safe_int_attr(off_mod_b["stat_deltas"].get("projectile_damage_delta", 0)),
        )
    else:
        off_profile = {"model": None, "power": 0}

    active_profile = off_profile if combat_stance == "offhand_only" else main_profile
    if active_profile["model"] in ("melee_mult", "projectile_flat", "draw_hybrid", "unarmed"):
        final_atk = int(active_profile["power"])
    else:
        final_atk = int(round((base_strike_power + flat_atk) * weapon_mult * (1.0 + mult_atk)))
    final_matk = int(round((base_arcane_power + flat_matk) * magic_weapon_mult * (1.0 + mult_matk)))

    ranged_atk: Optional[int] = None
    if main_profile["model"] in ("projectile_flat", "draw_hybrid"):
        ranged_atk = int(main_profile["power"])
    elif off_profile["model"] in ("projectile_flat", "draw_hybrid"):
        ranged_atk = int(off_profile["power"])

    final_acc = int(round(base_acc_eff + flat_acc + int(bp_cm.get("acc", 0) or 0)))
    final_macc = int(round(base_macc_eff + flat_macc))
    final_eva = int(round(base_eva_eff + flat_eva + int(bp_cm.get("eva", 0) or 0)))

    base_crit_success, crit_fail = cd.crit_chances(effective_luk)
    final_crit_success = round(base_crit_success + flat_crit + crit_bonus_from_weapon + bp_crit_flat_pct, 1)
    final_crit_chance = compute_crit_chance(
        effective_luk,
        weapon_crit_bonus=flat_crit + crit_bonus_from_weapon + bp_crit_flat_pct,
        status_crit_bonus=status_crit_flat,
    )
    final_spell_crit_chance = compute_crit_chance(
        effective_luk,
        weapon_crit_bonus=spell_crit_bonus + flat_crit + bp_crit_flat_pct,
        status_crit_bonus=status_crit_flat,
    )
    round1_init_flat = int(bp_cm.get("round1_init_flat", 0) or 0)
    final_initiative = (
        (effective_agi * 8)
        + (effective_per * 2)
        + gear_init_mod
        + status_init_mod
        + int(bp_cm.get("init_flat", 0) or 0)
    )

    raw_max_hp = eff_char.get("max_hp")
    base_max_hp = int(raw_max_hp) if raw_max_hp is not None else cd.derive_hp(raw_base_end, level)
    raw_max_mp = eff_char.get("max_mp")
    base_max_mp = int(raw_max_mp) if raw_max_mp is not None else cd.derive_mp(raw_base_end, raw_base_int, level)
    raw_status_hp_cap = status_max_hp_bonus + int(round(base_max_hp * status_max_hp_bonus_pct))
    raw_status_mp_cap = status_max_mp_bonus + int(round(base_max_mp * status_max_mp_bonus_pct))
    capped_status_hp_bonus = min(int(round(base_max_hp * 0.25)), max(0, raw_status_hp_cap))
    capped_status_mp_bonus = min(int(round(base_max_mp * 0.25)), max(0, raw_status_mp_cap))
    bonus_max_hp += capped_status_hp_bonus
    bonus_max_mp += capped_status_mp_bonus
    effective_max_hp = max(1, base_max_hp + int(bonus_max_hp or 0))
    effective_max_mp = max(0, base_max_mp + int(bonus_max_mp or 0))

    special_modifiers = compute_effective_special_modifiers(
        character,
        equipped_items,
        spirit_court_bonuses=spirit_bonuses,
    )

    # DT Aggregation from Armor, Shield, Accessories, and Affixes (additive_v2 + legacy 6-key de-dup)
    total_base_dt = 0
    total_base_magic_dt = 0
    total_type_dt: Dict[str, int] = {}
    gear_dr: Dict[str, float] = {}
    for item in (equipped_items or []):
        if not isinstance(item, dict):
            continue
        from mechanics.items.equipment import parse_equipment_metadata
        a_meta = parse_equipment_metadata(item)
        is_anom_item = bool(a_meta.get("is_anomalous"))
        is_armor_item, is_clothing_item = _detect_combat_armor_and_clothing(item, a_meta)
        is_suppressed_dt_clothing = bool(has_overt_combat_armor and is_clothing_item and not is_anom_item)
        a_slot_low = str(a_meta.get("slot") or item.get("slot") or "").strip().lower()
        a_type_low = str(a_meta.get("item_type") or item.get("item_type") or "").strip().lower()
        is_shield_item = a_slot_low == "shield" or a_type_low == "shield"
        a_is_weapon = (a_type_low == "weapon" or "weapon" in a_slot_low) and not is_shield_item
        is_v2_item = str(a_meta.get("dt_model") or "").strip().lower() == "additive_v2"
        raw_type_dt_map = a_meta.get("type_dt") if isinstance(a_meta.get("type_dt"), Mapping) else {}
        skip_legacy_folded = (not is_v2_item) and _is_defensive_folded_slot(item, a_meta)
        skip_legacy_magic_dt = skip_legacy_folded or (
            (not is_v2_item) and ("magical" in raw_type_dt_map)
        )
        mods = _normalize_item_stat_mods(a_meta, a_meta.get("stat_modifiers") or {}, is_weapon=a_is_weapon)
        a_mod_b = resolve_item_mod_bonuses(a_meta)
        a_mod_sd = a_mod_b["stat_deltas"]

        raw_item_base_dt = _safe_int_attr(a_meta.get("base_dt", a_meta.get("dt_contribution", 0)))
        item_base_magic_dt = _safe_int_attr(a_meta.get("base_magic_dt", 0))
        total_base_magic_dt += item_base_magic_dt

        if not is_suppressed_dt_clothing:
            item_base_dt = raw_item_base_dt
            if item_base_dt == 0 and not is_v2_item:
                item_base_dt = _safe_int_attr(mods.get("base_dt", 0))
            if not skip_legacy_folded and "dt_bonus" in mods:
                item_base_dt += _safe_int_attr(mods.get("dt_bonus", 0))
            item_base_dt += _safe_int_attr(mods.get("def", 0)) + _safe_int_attr(a_mod_sd.get("dt_bonus", 0))
            total_base_dt += item_base_dt

            # Type DT from metadata: archetype-signed on Armor/Shield (v2), non-negative on secondary wearables
            allow_signed_delta = is_v2_item and (is_armor_item or is_shield_item)
            for dtype, dtval in raw_type_dt_map.items():
                d_low = str(dtype or "").strip().lower()
                if not d_low:
                    continue
                is_elem_k = is_elemental_or_metaphysical(d_low)
                out_k = resolve_canonical_element(d_low) if is_elem_k else d_low
                raw_v = _safe_int_attr(dtval)
                if is_v2_item:
                    delta_v = raw_v if allow_signed_delta else max(0, raw_v)
                elif is_elem_k:
                    delta_v = max(0, raw_v)
                else:
                    delta_v = max(0, raw_v - raw_item_base_dt)
                total_type_dt[out_k] = total_type_dt.get(out_k, 0) + delta_v

            for m_dtype, m_dtval in a_mod_b["type_dt"].items():
                total_type_dt[m_dtype] = total_type_dt.get(m_dtype, 0) + max(0, _safe_int_attr(m_dtval))
            total_base_magic_dt += _safe_int_attr(a_mod_sd.get("magic_dt", 0))

            # Ballistic/tech DT affixes (skipped on legacy items where matrices.py already folded them)
            if not skip_legacy_folded:
                if "ballistic_weave" in mods:
                    bw = max(0, _safe_int_attr(mods.get("ballistic_weave", 0)))
                    total_type_dt["pistol_round"] = total_type_dt.get("pistol_round", 0) + bw
                    total_type_dt["scatter_shot"] = total_type_dt.get("scatter_shot", 0) + bw
                if "ceramic_insert" in mods:
                    ci = max(0, _safe_int_attr(mods.get("ceramic_insert", 0)))
                    total_type_dt["rifle_round"] = total_type_dt.get("rifle_round", 0) + ci
                    total_type_dt["high_caliber_round"] = total_type_dt.get("high_caliber_round", 0) + ci
                if "anti_puncture" in mods:
                    ap = max(0, _safe_int_attr(mods.get("anti_puncture", 0)))
                    total_type_dt["arrow"] = total_type_dt.get("arrow", 0) + ap
                    total_type_dt["bolt"] = total_type_dt.get("bolt", 0) + ap
                if "ablative_coating" in mods:
                    ac = max(0, _safe_int_attr(mods.get("ablative_coating", 0)))
                    total_type_dt["energy_cell"] = total_type_dt.get("energy_cell", 0) + ac
                    total_type_dt["energy"] = total_type_dt.get("energy", 0) + ac
        else:
            # Suppressed clothing under overt armor still preserves elemental type_dt bonuses (>= 0)
            for dtype, dtval in raw_type_dt_map.items():
                d_low = str(dtype or "").strip().lower()
                if d_low and is_elemental_or_metaphysical(d_low):
                    out_k = resolve_canonical_element(d_low)
                    total_type_dt[out_k] = total_type_dt.get(out_k, 0) + max(0, _safe_int_attr(dtval))

        # Magic DT baseline (preserved even on enchanted clothing beneath overt armor)
        if not skip_legacy_magic_dt and "magic_dt" in mods:
            total_base_magic_dt += _safe_int_attr(mods.get("magic_dt", 0))
        total_base_magic_dt += _safe_int_attr(mods.get("mdef", 0))

    eff_def_pct = min(0.50, max(-0.50, float(gear_def_pct)))
    if eff_def_pct != 0.0 and total_base_dt > 0:
        total_base_dt = max(0, int(round(total_base_dt * (1.0 + eff_def_pct))))

    eff_mdef_pct = min(0.50, max(-0.50, float(gear_mdef_pct)))
    if eff_mdef_pct != 0.0 and total_base_magic_dt > 0:
        total_base_magic_dt = max(0, int(round(total_base_magic_dt * (1.0 + eff_mdef_pct))))

    # Expand grouped wards and alias legacy *_res keys onto canonical DR buckets
    from content.scenario_data import is_anomalous_incursions_scenario
    is_anom_context = bool(has_anomalous_gear or (scen and is_anomalous_incursions_scenario(scen)))
    max_dr_cap = 0.75 if is_anom_context else 0.85
    max_elem_res_int = 75 if is_anom_context else 85

    canonical_res_pct: Dict[str, int] = {el: _safe_int_attr(elem_res.get(f"{el}_res", 0)) for el in CANONICAL_ELEMENTS}
    canonical_res_pct["electric"] += _safe_int_attr(elem_res.get("shock_res", 0))
    canonical_res_pct["bio"] += _safe_int_attr(elem_res.get("poison_res", 0)) + _safe_int_attr(elem_res.get("acid_res", 0))
    canonical_res_pct["fire"] += _safe_int_attr(elem_res.get("heat_res", 0))
    canonical_res_pct["arcane"] += _safe_int_attr(elem_res.get("magical_res", 0))
    for ward_key, cluster_elems in GROUPED_WARD_CLUSTERS.items():
        w_val = _safe_int_attr(grouped_wards.get(ward_key, 0))
        if w_val != 0:
            for c_el in cluster_elems:
                canonical_res_pct[c_el] = canonical_res_pct.get(c_el, 0) + w_val

    aether_raw_pct = _safe_int_attr(elem_res.get("aether_res", 0))
    if is_anom_context:
        combined_aether_arcane = canonical_res_pct["arcane"] + aether_raw_pct
        canonical_res_pct["arcane"] = combined_aether_arcane
        aether_effective_pct = combined_aether_arcane
    else:
        aether_effective_pct = aether_raw_pct

    phys_raw_pct = _safe_int_attr(elem_res.get("physical_res", 0)) + _safe_int_attr(elem_res.get("phys_res", 0))
    energy_raw_pct = _safe_int_attr(elem_res.get("energy_res", 0))
    omni_pct = _safe_int_attr(elem_res.get("omni_res", 0))

    # Sync normalized integer *_res outputs (clamped to [-50, max_elem_res_int])
    for el in CANONICAL_ELEMENTS:
        elem_res[f"{el}_res"] = max(-50, min(max_elem_res_int, canonical_res_pct[el]))
    elem_res["aether_res"] = max(-50, min(max_elem_res_int, aether_effective_pct))
    elem_res["physical_res"] = max(-50, min(max_elem_res_int, phys_raw_pct))
    elem_res["energy_res"] = max(-50, min(max_elem_res_int, energy_raw_pct))
    elem_res["shock_res"] = elem_res["electric_res"]
    elem_res["poison_res"] = elem_res["bio_res"]
    elem_res["acid_res"] = elem_res["bio_res"]
    elem_res["heat_res"] = elem_res["fire_res"]
    elem_res["magical_res"] = elem_res["arcane_res"]

    def _set_gear_dr(channel: str, pct_val: int, *, include_omni: bool = True) -> None:
        dr_ratio = (pct_val + (omni_pct if include_omni else 0)) / 100.0
        if dr_ratio != 0.0:
            gear_dr[channel] = max(-0.50, min(max_dr_cap, round(dr_ratio, 4)))

    for el in CANONICAL_ELEMENTS:
        _set_gear_dr(el, canonical_res_pct[el], include_omni=True)
    _set_gear_dr("aether", aether_effective_pct, include_omni=True)
    _set_gear_dr("energy", energy_raw_pct, include_omni=True)
    _set_gear_dr("physical", phys_raw_pct, include_omni=False)
    # Legacy alias mirrors in gear_dr for backward-compatible readers
    for alias_ch, src_pct in (
        ("shock", canonical_res_pct["electric"]),
        ("poison", canonical_res_pct["bio"]),
        ("acid", canonical_res_pct["bio"]),
        ("heat", canonical_res_pct["fire"]),
        ("magical", canonical_res_pct["arcane"]),
    ):
        _set_gear_dr(alias_ch, src_pct, include_omni=True)

    # Incorporate consumable buff/debuff DT and DR
    total_base_dt += buff_dt
    if dt_degrade_pct > 0:
        scale = max(0.0, 1.0 - min(0.90, dt_degrade_pct))
        total_base_dt = int(round(total_base_dt * scale))
        total_base_magic_dt = int(round(total_base_magic_dt * scale))
        total_type_dt = {k: int(round(v * scale)) for k, v in total_type_dt.items()}
    total_base_dt = max(0, total_base_dt)
    total_base_magic_dt = max(0, total_base_magic_dt)

    if buff_dr != 0.0:
        for ch in CANONICAL_ELEMENTS + ("physical", "energy", "aether", "magical", "shock", "poison", "acid", "heat"):
            gear_dr[ch] = max(-0.50, min(max_dr_cap, round(gear_dr.get(ch, 0.0) + buff_dr, 4)))

    if status_elem_dr:
        for ch_k, ratio_add in status_elem_dr.items():
            merged_dr = max(-0.50, min(max_dr_cap, round(gear_dr.get(ch_k, 0.0) + ratio_add, 4)))
            gear_dr[ch_k] = merged_dr
            rk = f"{ch_k}_res"
            if rk in elem_res:
                elem_res[rk] = max(-50, min(max_elem_res_int, int(round(merged_dr * 100))))
            if ch_k == "electric":
                gear_dr["shock"] = merged_dr
                elem_res["shock_res"] = elem_res["electric_res"]
            elif ch_k == "bio":
                gear_dr["poison"] = merged_dr
                gear_dr["acid"] = merged_dr
                elem_res["poison_res"] = elem_res["bio_res"]
                elem_res["acid_res"] = elem_res["bio_res"]
            elif ch_k == "fire":
                gear_dr["heat"] = merged_dr
                elem_res["heat_res"] = elem_res["fire_res"]
            elif ch_k == "arcane":
                gear_dr["magical"] = merged_dr
                elem_res["magical_res"] = elem_res["arcane_res"]

    # Merge and cap cross-slot elemental_amp (<= 0.60 each)
    merged_elem_amp: Dict[str, float] = {}
    for amp_src in (anom_passives.get("elemental_amp") or {}, raw_elem_amp):
        for amp_k, amp_v in amp_src.items():
            a_low = str(amp_k or "").strip().lower()
            if not a_low:
                continue
            merged_elem_amp[a_low] = min(0.60, max(0.0, round(merged_elem_amp.get(a_low, 0.0) + float(amp_v or 0.0), 4)))

    poise_shred = min(0.60, max(0.0, round(raw_poise_shred, 4)))
    poise_shred_stagger_chance = min(0.25, poise_shred)
    lifesteal = min(0.12, max(0.0, round(raw_lifesteal, 4)))
    ambush_bonus = min(0.50, max(0.0, round(raw_ambush_bonus, 4)))
    extra_status_res: Dict[str, int] = {}
    for sr_map in (sig_passives.get("status_res") or {}, status_status_res):
        for sr_k, sr_v in sr_map.items():
            k_low = str(sr_k or "").strip().lower()
            val_i = _safe_int_attr(sr_v)
            if val_i <= 0:
                continue
            if k_low in ("stun", "stun_res"):
                stun_res += val_i
            elif k_low in ("knockdown", "knockdown_res"):
                knockdown_res += val_i
            elif k_low in ("hazard", "hazard_res"):
                hazard_res += val_i
            else:
                extra_status_res[k_low] = min(80, max(0, extra_status_res.get(k_low, 0) + val_i))

    capped_stun_res = max(0, min(80, stun_res))
    capped_knockdown_res = max(0, min(80, knockdown_res))
    capped_hazard_res = max(0, min(80, hazard_res))
    solo_demoralize_res_int = int(round(float(bp_cm.get("solo_demoralize_res_pct", 0.0) or 0.0) * 100))
    if solo_demoralize_res_int > 0:
        extra_status_res["demoralized_res"] = min(80, extra_status_res.get("demoralized_res", 0) + solo_demoralize_res_int)
        extra_status_res["hesitating_res"] = min(80, extra_status_res.get("hesitating_res", 0) + solo_demoralize_res_int)
    merged_status_res: Dict[str, int] = {
        "stun_res": capped_stun_res,
        "knockdown_res": capped_knockdown_res,
        "hazard_res": capped_hazard_res,
    }
    for sr_k, sr_v in extra_status_res.items():
        merged_status_res[sr_k] = min(80, max(0, sr_v))

    buildcraft_stats = aggregate_buildcraft_stats(
        equipped_items or (),
        sig_passives=None,
        stance=combat_stance,
        clothing_suppressed_ids=suppressed_clothing_ids,
    )
    if buildcraft_stats.get("low_light_mitigation"):
        gear_tags.add("low_light_mitigation")

    # Fold PER innate weakpoint crit damage + PER 10/11 breakpoints inside BUILDCRAFT_CAPS["crit_damage"]
    raw_crit_dmg_bonus = (
        float(buildcraft_stats.get("crit_damage", 0.0) or 0.0)
        + (effective_per * 0.02)
        + float(bp_cm.get("crit_damage", 0.0) or 0.0)
    )
    buildcraft_stats["crit_damage"] = round(
        max(0.0, min(float(BUILDCRAFT_CAPS["crit_damage"]), raw_crit_dmg_bonus)),
        4,
    )

    # Breakpoint flat DT adds directly to base_dt so innate_phys_dt remains strictly floor(END/2)+floor(L/4)
    total_base_dt += int(bp_cm.get("dt_flat", 0) or 0)

    # Innate DT / DR separated cleanly per baseline (innate_magic_dr strictly capped <= 0.25)
    final_innate_phys_dt = innate_phys_dt
    final_innate_magic_dt = innate_magic_dt
    final_innate_magic_dr = innate_magic_dr
    bp_magic_dr_pct = round(float(bp_cm.get("magic_dr_pct", 0.0) or 0.0), 4)

    phys_dt = int(total_base_dt + final_innate_phys_dt)
    magic_dt = int(total_base_magic_dt + final_innate_magic_dt)
    phys_dr = round(max(-0.50, min(max_dr_cap, float(gear_dr.get("physical", 0.0)))), 4)
    magic_dr = round(
        max(
            -0.50,
            min(
                max_dr_cap,
                float(gear_dr.get("arcane", 0.0)) + final_innate_magic_dr + bp_magic_dr_pct,
            ),
        ),
        4,
    )

    result = {
        "atk": final_atk,
        "matk": final_matk,
        "acc": final_acc,
        "macc": final_macc,
        "eva": final_eva,
        "block_chance": int(round(block_chance + status_block_add)),
        "block_reduction": shield_block_reduction,
        "shield_defend_dt_bonus": shield_defend_dt_bonus,
        "shield_defend_block_bonus": shield_defend_block_bonus,
        "stagger_resist": round(min(0.75, stagger_resist), 4),
        "style_ap_bonus": round(style_ap_bonus, 4),
        "armor_penetration": round(total_armor_penetration, 4),
        "offhand_followup_chance": round(offhand_followup_chance, 4),
        "has_magic_channel": has_magic_channel,
        "catalyst_elements": catalyst_elements,
        "spell_crit_bonus": round(spell_crit_bonus, 2),
        "spell_mp_discount_by_tier": spell_mp_discount_by_tier,
        "spell_mp_discount_extra": sig_mp_extra,
        "spell_mp_pct_reduction": spell_mp_pct_reduction,
        "spell_status_potency": spell_status_potency,
        "status_potency_pct": status_potency_pct,
        "reaction_burst_bonus_pct": round(float(bp_cm.get("reaction_burst_bonus_pct", 0.0) or 0.0), 4),
        "innate_ap": innate_ap,
        "party_command_aura": party_command_aura,
        "has_unbreakable_grit": bool(bp_cm.get("grit_once_per_combat")),
        "attr_damage_taken_mult": float(bp_cm.get("damage_taken_mult", 1.0) or 1.0),
        "heavy_damage_mult_bonus": round(float(bp_cm.get("heavy_damage_mult_bonus", 0.0) or 0.0), 4),
        "heavy_unarmed_ap_bonus": round(float(bp_cm.get("heavy_unarmed_ap_bonus", 0.0) or 0.0), 4),
        "stagger_on_crit": bool(bp_cm.get("stagger_on_crit")),
        "blinded_glancing_immune": bool(bp_cm.get("blinded_glancing_immune")),
        "auto_scan_weaknesses": int(bp_cm.get("auto_scan_weaknesses", 0) or 0),
        "auto_scan_all_weaknesses": bool(bp_cm.get("auto_scan_all_weaknesses")),
        "serendipity_once_per_combat": bool(bp_cm.get("serendipity_once_per_combat")),
        "fate_touched_once_per_combat": bool(bp_cm.get("fate_touched_once_per_combat")),
        "first_dodge_counter_crit_pct": round(float(bp_cm.get("first_dodge_counter_crit_pct", 0.0) or 0.0), 4),
        "uncommon_loot_weight_bonus": round(float(bp_cm.get("uncommon_loot_weight_bonus", 0.0) or 0.0), 4),
        "rare_loot_weight_bonus": round(float(bp_cm.get("rare_loot_weight_bonus", 0.0) or 0.0), 4),
        "mythic_loot_weight_bonus": round(float(bp_cm.get("mythic_loot_weight_bonus", 0.0) or 0.0), 4),
        "breakpoints": attr_passives["active_breakpoints"],
        "apex_stat": attr_passives["apex_stat"],
        "aptitude_title": aptitude_title,
        "attr_passives": attr_passives,
        "crit_chance": final_crit_chance,
        "spell_crit_chance": final_spell_crit_chance,
        "crit_success": final_crit_success,
        "crit_fail": crit_fail,
        "initiative": final_initiative,
        "gear_init_mod": gear_init_mod,
        "init_bp_flat": int(bp_cm.get("init_flat", 0) or 0),
        "round1_init_flat": round1_init_flat,
        "flat_atk": flat_atk,
        "mult_atk": mult_atk,
        "magic_dr_bonus": bp_magic_dr_pct,
        "max_dr_cap": max_dr_cap,
        "phys_dt": phys_dt,
        "magic_dt": magic_dt,
        "phys_dr": phys_dr,
        "magic_dr": magic_dr,
        "def": phys_dt,
        "defense": phys_dt,
        "mdef": magic_dt,
        "magic_defense": magic_dt,
        "effective_max_hp": effective_max_hp,
        "effective_max_mp": effective_max_mp,
        "base_atk": base_atk,
        "base_matk": base_matk,
        "base_acc": base_acc,
        "base_macc": base_macc,
        "base_eva": base_eva,
        "bonus_max_hp": bonus_max_hp,
        "bonus_max_mp": bonus_max_mp,
        "hp_regen": hp_regen,
        "mp_regen": mp_regen,
        "weapon_mult": weapon_mult,
        "main_hand_power": int(main_profile["power"]),
        "off_hand_power": int(off_profile["power"]),
        "main_hand_model": main_profile["model"],
        "off_hand_model": off_profile["model"],
        "ranged_atk": ranged_atk,
        "combat_stance": combat_stance,
        "versatile_stance": "2H" if versatile_bonus_applied else ("1H" if equipped_weapon_handedness == "Versatile" else None),
        "versatile_braced": versatile_braced_applied,
        "dual_wield": dual_wield_active,
        "offhand_weapon": offhand_weapon_meta,
        "finesse_single_wield": finesse_single_wield_applied,
        "base_dt": total_base_dt,
        "base_magic_dt": total_base_magic_dt,
        "type_dt": total_type_dt,
        "poise_shred": poise_shred,
        "poise_shred_stagger_chance": poise_shred_stagger_chance,
        "lifesteal": lifesteal,
        "ambush_bonus": ambush_bonus,
        "stun_res": capped_stun_res,
        "knockdown_res": capped_knockdown_res,
        "hazard_res": capped_hazard_res,
        "status_res": merged_status_res,
        "blind_immune": bool(blind_immune or ("blind_immune" in gear_tags)),
        "gas_immune": bool(gas_immune or ("gas_immune" in gear_tags)),
        "stealth_bonus": int(stealth_bonus),
        "carry_bonus": int(mod_carry_bonus),
        "elem_convert": mod_elem_convert,
        "gear_tags": list(gear_tags),
        "tags": list(gear_tags),
        # Innate FNV defense values
        "innate_phys_dt": final_innate_phys_dt,
        "innate_magic_dt": final_innate_magic_dt,
        "innate_magic_dr": final_innate_magic_dr,
        "gear_dr": gear_dr,
        "clothing_suppressed": clothing_suppressed,
        "str": effective_str,
        "per": effective_per,
        "end": effective_end,
        "cha": effective_cha,
        "int": effective_int,
        "agi": effective_agi,
        "luk": effective_luk,
        "special_modifiers": special_modifiers,
        "anomalous_passives": anom_passives,
        "signature_passives": sig_passives,
        "cursed_drawbacks": cursed_drawbacks,
        "purified_relics": purified_relics,
        "elemental_amp": merged_elem_amp,
        "on_hit_debuffs": list(anom_passives.get("on_hit_debuffs") or []) + [
            dict(d) for d in (sig_passives.get("on_hit_debuffs") or ()) if isinstance(d, dict)
        ] + mod_on_hit_debuffs,
        "weapon_mod_on_hit_debuffs": weapon_mod_on_hit_debuffs,
        "turn_regen_pct": min(
            0.08,
            round(
                float(anom_passives.get("turn_regen_pct", 0.0) or 0.0)
                + float(sig_passives.get("turn_regen_pct", 0.0) or 0.0),
                4,
            ),
        ),
        "cursed_hp_drain_per_turn": int(anom_passives.get("cursed_hp_drain_per_turn", 0) or 0),
        "spirit_court_stat_bonuses": dict(spirit_bonuses),
    }
    result.update(buildcraft_stats)
    result.update(elem_res)
    return result


def resolve_party_command_aura(
    living_allies: Sequence[Any],
    *,
    scenario: str = "fantasy",
    session: Optional[Mapping[str, Any]] = None,
    exclude_actor_id: Optional[int] = None,
    exclude_user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Return the single strongest CHA Party Command Aura across living allies (`max()`, never summed)."""
    best = _empty_party_command_aura()
    alive_non_summon = [
        a for a in (living_allies or ())
        if isinstance(a, Mapping)
        and int(a.get("hp", a.get("max_hp", 1)) or 0) > 0
        and not a.get("is_summon")
        and not a.get("is_autonomous_construct")
    ]
    is_solo = len(alive_non_summon) <= 1
    pre_eq = session.get("_preloaded_equipment_by_uid") if isinstance(session, Mapping) else None
    sess_id_raw = session.get("id") if isinstance(session, Mapping) else None

    for ally in alive_non_summon:
        if exclude_actor_id is not None and id(ally) == exclude_actor_id:
            continue
        if exclude_user_id is not None and ally.get("user_id") is not None:
            try:
                if int(ally["user_id"]) == int(exclude_user_id):
                    continue
            except (TypeError, ValueError):
                pass
        role = _infer_actor_role(ally)
        if role not in ("player", "companion"):
            continue
        eq_items: Optional[List[Dict[str, Any]]] = None
        uid = ally.get("user_id")
        if uid and isinstance(pre_eq, Mapping):
            try:
                eq_raw = pre_eq.get(int(uid))
                if isinstance(eq_raw, Mapping):
                    eq_items = [dict(v) for v in eq_raw.values() if isinstance(v, Mapping)]
            except (TypeError, ValueError):
                eq_items = None
        if eq_items is None:
            raw_eq = ally.get("equipped_items") if ally.get("equipped_items") is not None else ally.get("equipped")
            if isinstance(raw_eq, Mapping):
                eq_items = [dict(v) for v in raw_eq.values() if isinstance(v, Mapping)]
            elif isinstance(raw_eq, (list, tuple)):
                eq_items = [dict(v) for v in raw_eq if isinstance(v, Mapping)]
        attrs = calculate_combat_attributes(
            dict(ally),
            eq_items,
            scenario=scenario,
            allow_non_combat=True,
            session_id=int(sess_id_raw) if sess_id_raw else None,
            actor_role=role,
            is_solo=is_solo,
        )
        aura = attrs.get("party_command_aura")
        if not isinstance(aura, Mapping):
            continue
        for key in (
            "source_cha",
            "acc_bonus",
            "macc_bonus",
            "synergy_cap_bonus",
            "parley_dc_reduction",
            "parley_max_tier",
            "store_discount_pct",
        ):
            best[key] = max(int(best.get(key, 0) or 0), int(aura.get(key, 0) or 0))
        for key in (
            "atk_mult_bonus",
            "matk_mult_bonus",
            "synergy_damage_bonus_pct",
            "solo_parley_bonus_pct",
            "solo_demoralize_res_pct",
            "solo_opening_enemy_acc_penalty",
        ):
            best[key] = max(float(best.get(key, 0.0) or 0.0), float(aura.get(key, 0.0) or 0.0))
        best["solo_round1_enemy_atk_mult"] = min(
            float(best.get("solo_round1_enemy_atk_mult", 1.0) or 1.0),
            float(aura.get("solo_round1_enemy_atk_mult", 1.0) or 1.0),
        )
    return best


def compute_actor_effective_caps(
    char: Mapping[str, Any],
    equipped_items: Sequence[Any] | None = None,
    *,
    scenario: str = "",
    session_id: int | None = None,
) -> tuple[int, int]:
    """Return `(effective_max_hp, effective_max_mp)` including gear and status max-cap buffs."""
    if not isinstance(char, Mapping) or not char:
        return (100, 0)
    try:
        fb_hp = max(1, int(char.get("max_hp") or 100))
    except (TypeError, ValueError):
        fb_hp = 100
    try:
        fb_mp = max(0, int(char.get("max_mp") or 0))
    except (TypeError, ValueError):
        fb_mp = 0
    try:
        eq_list = [dict(it) for it in (equipped_items or ()) if isinstance(it, Mapping)]
        attrs = calculate_combat_attributes(
            dict(char),
            eq_list,
            scenario=scenario or str(char.get("scenario") or ""),
            allow_non_combat=True,
            session_id=session_id,
        )
        eff_hp = attrs.get("effective_max_hp")
        eff_mp = attrs.get("effective_max_mp")
        return (
            max(1, int(eff_hp if eff_hp is not None else fb_hp)),
            max(0, int(eff_mp if eff_mp is not None else fb_mp)),
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return (fb_hp, fb_mp)


def format_combat_attributes_text(attrs: Dict[str, Any]) -> str:
    """Formats combat attributes for display in character sheets."""
    line1 = (
        f"⚔️ **ATK:** {attrs['atk']}  |  "
        f"🛡️ **DT:** {attrs.get('base_dt', 0) + attrs.get('innate_phys_dt', 0)}  |  "
        f"🔮 **MATK:** {attrs['matk']}  |  "
        f"✨ **M-DT:** {attrs.get('base_magic_dt', 0) + attrs.get('innate_magic_dt', 0)}"
    )
    line2 = (
        f"🎯 **ACC:** {attrs['acc']}%  |  "
        f"💫 **MACC:** {attrs['macc']}%  |  "
        f"💨 **EVA:** {attrs['eva']}%"
    )
    if attrs.get("block_chance", 0) > 0:
        line2 += f"  |  🛡️ **BLOCK:** {attrs['block_chance']}%"
    elif attrs.get("dual_wield"):
        line2 += "  |  ⚔️ **DUAL-WIELD**"
    elif attrs.get("versatile_stance") == "2H":
        line2 += "  |  🔄 **2H GRIP**"
    elif attrs.get("finesse_single_wield"):
        line2 += "  |  🤺 **FINESSE**"
    lines = [line1, line2]

    # Display active elemental resistances if equipped
    res_parts = []
    if attrs.get("fire_res", 0) > 0:
        res_parts.append(f"🔥 {attrs['fire_res']}%")
    if attrs.get("shock_res", 0) > 0:
        res_parts.append(f"⚡ {attrs['shock_res']}%")
    if attrs.get("ice_res", 0) > 0:
        res_parts.append(f"❄️ {attrs['ice_res']}%")
    if attrs.get("poison_res", 0) > 0:
        res_parts.append(f"🧪 {attrs['poison_res']}%")
    if attrs.get("holy_res", 0) > 0:
        res_parts.append(f"✨ {attrs['holy_res']}%")
    if attrs.get("dark_res", 0) > 0:
        res_parts.append(f"🌑 {attrs['dark_res']}%")
    if attrs.get("earth_res", 0) > 0:
        res_parts.append(f"🪨 {attrs['earth_res']}%")
    if attrs.get("water_res", 0) > 0:
        res_parts.append(f"🌊 {attrs['water_res']}%")
    if attrs.get("wind_res", 0) > 0:
        res_parts.append(f"🌪️ {attrs['wind_res']}%")
    if attrs.get("omni_res", 0) > 0:
        res_parts.append(f"🌈 {attrs['omni_res']}%")

    if res_parts:
        lines.append("🛡️ **Resistances:** " + " • ".join(res_parts))

    return "\n".join(lines)
