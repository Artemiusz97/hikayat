from __future__ import annotations
"""
Base Combat Attributes Engine for Hikayat.

Derives dynamic combat attributes from a character's SPECIAL stats:
- Physical Attack (ATK):    10 + (STR * 10) + (AGI * 2)
- Magic Attack (MATK):      10 + (INT * 10) + (PER * 2)
- Physical Accuracy (ACC):  60% + (PER * 4%) + (AGI * 2%)
- Magic Accuracy (MACC):    60% + (PER * 4%) + (AGI * 2%)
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
from .formulas import compute_crit_chance
from .status_effects import extract_status_effect_modifiers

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
    if char_map.get("_spirit_court_bonuses_applied") and isinstance(char_map.get("_spirit_court_stat_bonuses"), Mapping):
        applied_sc = char_map["_spirit_court_stat_bonuses"]
        for up_key, _, _ in _SPECIAL_STAT_KEYS:
            base_stats[up_key] -= _safe_int_attr(applied_sc.get(up_key, 0))

    from mechanics.items.equipment import parse_equipment_metadata

    has_combat_armor = False
    clothing_suppressed = False
    parsed_items: List[tuple[Mapping[str, Any], Dict[str, Any], bool]] = []
    for item in (equipped_items or ()):
        if not isinstance(item, Mapping):
            continue
        meta = parse_equipment_metadata(dict(item))
        is_armor, is_clothing = _detect_combat_armor_and_clothing(item, meta)
        if is_armor:
            has_combat_armor = True
        parsed_items.append((item, meta, is_clothing))

    gear_deltas: Dict[str, int] = {up_key: 0 for up_key, _, _ in _SPECIAL_STAT_KEYS}
    inner_top_special_mods: Dict[str, int] = {}
    outer_top_special_mods: Dict[str, int] = {}
    for item, meta, is_clothing in parsed_items:
        is_anom_item = bool(meta.get("is_anomalous"))
        if has_combat_armor and is_clothing and not is_anom_item:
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
        if isinstance(eff, Mapping):
            eff_str = str((eff.get("metadata") or {}).get("raw_tag") or eff.get("name") or "").strip()
        else:
            eff_str = str(eff).strip()
        if not eff_str:
            continue
        for match in _STATUS_SPECIAL_RE.finditer(eff_str):
            stat_k = str(match.group(2) or "").upper()
            if stat_k in status_deltas:
                status_deltas[stat_k] += _safe_int_attr(match.group(1), 0)

    breakdown: Dict[str, List[Dict[str, Any]]] = {up_key: [] for up_key, _, _ in _SPECIAL_STAT_KEYS}
    total_deltas: Dict[str, int] = {up_key: 0 for up_key, _, _ in _SPECIAL_STAT_KEYS}

    sc_map = spirit_court_bonuses if isinstance(spirit_court_bonuses, Mapping) else {}
    dom_map = domain_bonuses if isinstance(domain_bonuses, Mapping) else {}
    wx_map = weather_check_modifiers if isinstance(weather_check_modifiers, Mapping) else {}

    for up_key, _, _ in _SPECIAL_STAT_KEYS:
        parts: List[tuple[str, int]] = [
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


def calculate_combat_attributes(
    character: Dict[str, Any],
    equipped_items: Optional[List[Dict[str, Any]]] = None,
    scenario: Optional[str] = None,
    allow_non_combat: bool = False,
    session_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Computes base combat attributes dynamically from a character's SPECIAL stats
    and any equipped gear modifiers.
    If the character's scenario is non-combat, returns 0 values with is_non_combat=True
    unless allow_non_combat=True (active combat/brawl resolution).
    """
    from content.scenario_data import is_non_combat_scenario
    scen = scenario or character.get("scenario")
    if not allow_non_combat and scen and is_non_combat_scenario(scen):
        return {
            "atk": 0, "matk": 0,
            "acc": 0, "macc": 0, "eva": 0, "block_chance": 0,
            "phys_dt": 0, "magic_dt": 0, "phys_dr": 0.0, "magic_dr": 0.0,
            "def": 0, "defense": 0, "mdef": 0, "magic_defense": 0,
            "crit_chance": 0, "crit_success": 0.0, "crit_fail": 0.0,
            "initiative": 0, "gear_init_mod": 0,
            "effective_max_hp": 0, "effective_max_mp": 0,
            "base_atk": 0, "base_matk": 0,
            "base_acc": 0, "base_macc": 0, "base_eva": 0,
            "innate_phys_dt": 0, "innate_magic_dt": 0, "innate_magic_dr": 0.0,
            "main_hand_power": 0, "off_hand_power": 0,
            "main_hand_model": None, "off_hand_model": None,
            "ranged_atk": None, "versatile_braced": False,
            "stun_res": 0, "knockdown_res": 0, "hazard_res": 0,
            "heat_res": 0, "acid_res": 0,
            "blind_immune": False, "gas_immune": False, "stealth_bonus": 0,
            "is_non_combat": True,
            "special_modifiers": compute_effective_special_modifiers(character, equipped_items),
        }

    spirit_bonuses: Dict[str, int] = {}
    eff_char: Dict[str, Any] = dict(character or {})
    if not eff_char.get("is_monster") and not eff_char.get("is_enemy") and not eff_char.get("is_summon"):
        try:
            from mechanics.magic.spells.spirit_court_perks import (
                apply_spirit_court_stat_bonuses,
                get_spirit_court_stat_bonuses,
            )
            eff_sid = session_id if session_id is not None else eff_char.get("session_id")
            if eff_char.get("_spirit_court_bonuses_applied"):
                spirit_bonuses = dict(eff_char.get("_spirit_court_stat_bonuses") or {})
            elif eff_sid:
                spirit_bonuses = get_spirit_court_stat_bonuses(int(eff_sid))
                if spirit_bonuses:
                    eff_char = apply_spirit_court_stat_bonuses(eff_char, bonuses=spirit_bonuses)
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
    base_macc = 60 + (per_ * 4) + (agi * 2)
    base_eva = 5 + (agi * 4) + (luk * 2)

    # Innate DT / DR from SPECIAL (Unified FNV Defense)
    innate_phys_dt = int(end_ // 3) + int(level // 5)
    innate_magic_dt = int(int_ // 3) + int(level // 5)
    innate_magic_dr = min(0.85, int_ * 0.015)  # INT * 1.5%, hard-cap 85%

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

    # Elemental attack bonuses
    elem_atks = {
        "fire_atk": 0, "shock_atk": 0, "ice_atk": 0,
        "poison_atk": 0, "holy_atk": 0, "dark_atk": 0,
        "earth_atk": 0, "water_atk": 0, "wind_atk": 0
    }
    # Elemental and damage resistance affixes (DR%)
    elem_res = {
        "fire_res": 0, "shock_res": 0, "ice_res": 0,
        "poison_res": 0, "holy_res": 0, "dark_res": 0, "omni_res": 0,
        "physical_res": 0, "energy_res": 0,
        "earth_res": 0, "water_res": 0, "wind_res": 0,
        "electric_res": 0, "bio_res": 0, "aether_res": 0,
        "heat_res": 0, "acid_res": 0,
    }
    # Vitals, initiative & regeneration
    bonus_max_hp, bonus_max_mp = 0, 0
    hp_regen, mp_regen = 0, 0
    gear_init_mod = 0
    stagger_resist = 0.0
    shield_defend_dt_bonus = 0
    shield_defend_block_bonus = 0
    shield_block_reduction = 0.40

    # Check if dedicated combat Armor is equipped
    has_combat_armor = False
    clothing_suppressed = False
    if equipped_items:
        from mechanics.items.equipment import parse_equipment_metadata
        for item in equipped_items:
            if not isinstance(item, dict):
                continue
            m = parse_equipment_metadata(item)
            is_armor, _ = _detect_combat_armor_and_clothing(item, m)
            if is_armor:
                has_combat_armor = True
                break

    has_anomalous_gear = False
    anom_passives: Dict[str, Any] = {}
    sig_eligible_items: List[Dict[str, Any]] = []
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

            is_suppressed_clothing = bool(has_combat_armor and is_clothing_item and not is_anom_item)
            if not is_suppressed_clothing:
                sig_eligible_items.append(item)
            if is_suppressed_clothing:
                clothing_suppressed = True
                # Skip stats and social modifiers from layered civilian clothing while encased in combat armor
                mods = {}
                social_mods = {}
            else:
                mods = meta.get("stat_modifiers") or {}
                social_mods = meta.get("social_modifiers") or {}

            # Fold in clothing social_modifiers if present (eva, luck, cha), skipping legacy duplicates
            if isinstance(mods, dict) or isinstance(social_mods, dict):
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
                mods = {} if is_suppressed_clothing else _normalize_item_stat_mods(meta, m_dict, is_weapon=is_weapon_item)

                flat_atk += mods.get("atk", 0)
                mult_atk += mods.get("atk_pct", 0.0)
                gear_def_pct += float(mods.get("def_pct", 0.0) or 0.0)
                flat_matk += mods.get("matk", 0)
                mult_matk += mods.get("matk_pct", 0.0)
                gear_mdef_pct += float(mods.get("mdef_pct", 0.0) or 0.0)
                flat_acc += mods.get("acc", 0)
                flat_macc += mods.get("macc", 0)
                gear_spell_crit += float(mods.get("spell_crit_bonus", 0.0) or 0.0)
                stun_res += _safe_int_attr(mods.get("stun_res", 0))
                knockdown_res += _safe_int_attr(mods.get("knockdown_res", 0))
                hazard_res += _safe_int_attr(mods.get("hazard_res", 0))
                stealth_bonus += _safe_int_attr(mods.get("stealth", 0)) + _safe_int_attr(mods.get("stealth_bonus", 0))
                if not is_suppressed_clothing and "stealth" not in mods and isinstance(meta.get("stealth_profile"), Mapping):
                    stealth_bonus += max(0, _safe_int_attr(meta["stealth_profile"].get("concealment", 0)))
                if mods.get("blind_immune") or (not is_suppressed_clothing and meta.get("blind_immune")):
                    blind_immune = True
                if mods.get("gas_immune") or (not is_suppressed_clothing and meta.get("gas_immune")):
                    gas_immune = True

                # Evasion resolution: inspect mods, fallback to base_eva, then stats
                eva_val = mods.get("eva")
                if eva_val is None:
                    eva_val = meta.get("base_eva")
                if eva_val is None:
                    eva_val = meta.get("stats", {}).get("eva", 0)
                flat_eva += (eva_val or 0)

                flat_crit += mods.get("crit", 0.0)

                top_slot = "" if (is_anom_item or (has_combat_armor and is_clothing_item)) else _resolve_top_layer_slot(item, meta)
                if top_slot in ("Inner Top", "Outer Top"):
                    target_bucket = inner_top_special_mods_attr if top_slot == "Inner Top" else outer_top_special_mods_attr
                    for stat_k, delta_v in _collect_item_special_mods(meta).items():
                        target_bucket[stat_k] = target_bucket.get(stat_k, 0) + int(delta_v)
                else:
                    flat_str += _safe_int_attr(mods.get("str", mods.get("str_", 0)))
                    flat_end += _safe_int_attr(mods.get("end", mods.get("end_", 0)))
                    flat_int += _safe_int_attr(mods.get("int", mods.get("int_", 0)))
                    flat_agi += _safe_int_attr(mods.get("agi", 0))
                    flat_luk += _safe_int_attr(mods.get("luk", 0)) + _safe_int_attr(mods.get("luck", 0))

                    # Perception modifier from gear (helmets, visors, eyewear)
                    item_per = _safe_int_attr(mods.get("per", mods.get("per_", 0)))
                    if item_per < 0:
                        # Enforce strict maximum penalty of -1 PER for full-face helmets / sensory occlusion
                        flat_per += max(-1, item_per)
                    else:
                        flat_per += item_per

                    # Charisma modifier from gear (formal clothing, jewelry)
                    flat_cha += _safe_int_attr(mods.get("cha", 0))

                for e_k in elem_atks:
                    elem_atks[e_k] += mods.get(e_k, 0)
                if not is_anom_item:
                    for r_k in elem_res:
                        elem_res[r_k] += mods.get(r_k, 0)
                    if "phys_res" in mods:
                        elem_res["physical_res"] += mods.get("phys_res", 0)

                bonus_max_hp += mods.get("max_hp", 0)
                bonus_max_mp += mods.get("max_mp", 0)
                hp_regen += mods.get("hp_regen", 0)
                mp_regen += mods.get("mp_regen", 0)
                if not is_suppressed_clothing:
                    item_init, mp_regen_fb, item_stag_res, s_dt_b, s_blk_b, s_blk_red = _resolve_item_gear_defaults(item, meta, mods)
                    gear_init_mod += item_init
                    mp_regen += mp_regen_fb
                    stagger_resist = max(stagger_resist, item_stag_res)
                    shield_defend_dt_bonus += s_dt_b
                    shield_defend_block_bonus += s_blk_b
                    if s_blk_red > 0.0:
                        shield_block_reduction = s_blk_red

            if "block_chance" in meta:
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
                        elem_res[rk] = max(-50, min(75, elem_res[rk] + int(a_pct)))
                    if a_el == "electric":
                        elem_res["shock_res"] = max(-50, min(75, elem_res["shock_res"] + int(a_pct)))
                    elif a_el == "bio":
                        elem_res["poison_res"] = max(-50, min(75, elem_res["poison_res"] + int(a_pct)))
            except Exception:
                anom_passives = {}

        sig_passives = aggregate_equipped_signature_passives(sig_eligible_items)
        if sig_passives.get("dr_bonus"):
            for s_ch, s_val in sig_passives["dr_bonus"].items():
                rk = f"{str(s_ch).strip().lower()}_res"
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

        buff_dt += int(parsed_eff["dt_flat"])
        dt_degrade_pct += float(parsed_eff["dt_degrade_pct"])
        buff_dr += float(parsed_eff["dr_add"])
        mult_atk += float(parsed_eff["atk_mult"])
        mult_matk += float(parsed_eff["matk_mult"])
        status_init_mod += int(parsed_eff["init_flat"])
        status_crit_flat += float(parsed_eff["crit_flat"])
        status_block_add += int(parsed_eff["block_add"])

        sp_deltas = parsed_eff["special_deltas"]
        flat_cha += int(sp_deltas.get("CHA", 0))
        flat_per += int(sp_deltas.get("PER", 0))
        flat_str += int(sp_deltas.get("STR", 0))
        flat_end += int(sp_deltas.get("END", 0))
        flat_int += int(sp_deltas.get("INT", 0))
        flat_agi += int(sp_deltas.get("AGI", 0))
        flat_luk += int(sp_deltas.get("LUK", 0))


    # Check canonical combat hand slots and stance via Layer-2 slot engine
    from mechanics.items.equipment import parse_equipment_metadata
    from mechanics.items.equipment.slots import compute_slot_states

    equipment_by_slot = build_equipment_by_slot(equipped_items, parse_equipment_metadata)
    _, combat_stance = compute_slot_states(equipment_by_slot)
    main_item = equipment_by_slot.get("Main Weapon")
    offhand_item = equipment_by_slot.get("Off-Hand Weapon")
    main_weapon_meta = parse_equipment_metadata(main_item) if main_item else None
    offhand_weapon_meta = parse_equipment_metadata(offhand_item) if offhand_item else None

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
    spell_crit_bonus = gear_spell_crit

    if main_item and main_weapon_meta is not None:
        weapon_mult, magic_weapon_mult, crit_bonus_from_weapon = _resolve_weapon_multipliers(main_weapon_meta, main_item)
        equipped_weapon_handedness = main_weapon_meta.get("handedness", "1H")
        if _is_magic_channel_weapon(dict(main_weapon_meta), main_item):
            has_magic_channel = True
            spell_crit_bonus += float(main_weapon_meta.get("spell_crit_bonus", crit_bonus_from_weapon) or 0.0)
    elif combat_stance == "offhand_only" and offhand_item and offhand_weapon_meta is not None:
        weapon_mult, magic_weapon_mult, crit_bonus_from_weapon = _resolve_weapon_multipliers(offhand_weapon_meta, offhand_item)
        equipped_weapon_handedness = offhand_weapon_meta.get("handedness", "1H")
        if _is_magic_channel_weapon(dict(offhand_weapon_meta), offhand_item):
            has_magic_channel = True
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
    style_ap_bonus = min(0.75, style_ap_bonus + float(sig_passives.get("armor_penetration", 0.0) or 0.0))
    sig_mp_extra = int(sig_passives.get("spell_mp_discount_extra", 0) or 0)
    spell_mp_discount_by_tier = (
        {t: v + sig_mp_extra for t, v in {1: 2, 2: 1, 3: 0}.items()}
        if has_magic_channel
        else {1: 0, 2: 0, 3: 0}
    )

    # Effective SPECIAL after gear and temporary status effects
    effective_str = max(1, str_ + flat_str)
    effective_per = max(1, per_ + flat_per)
    effective_end = max(1, end_ + flat_end)
    effective_cha = max(1, cha + flat_cha)
    effective_int = max(1, int_ + flat_int)
    effective_agi = max(1, agi + flat_agi)
    effective_luk = max(1, luk + flat_luk)

    innate_phys_dt = int(effective_end // 3) + int(level // 5)
    innate_magic_dt = int(effective_int // 3) + int(level // 5)
    innate_magic_dr = min(0.85, effective_int * 0.015)

    # Recalculate base accuracy, evasion, and attack power using effective SPECIAL
    base_acc_eff = 60 + (effective_per * 4) + (effective_agi * 2)
    base_macc_eff = 60 + (effective_per * 4) + (effective_agi * 2)
    base_eva_eff = 5 + (effective_agi * 4) + (effective_luk * 2)

    level_bonus = max(0, (level - 1) * 2)
    base_strike_power = 10 + (effective_str * 10) + (effective_agi * 2) + level_bonus
    base_arcane_power = 10 + (effective_int * 10) + (effective_per * 2) + level_bonus

    offhand_weapon_mult = 1.0
    offhand_magic_weapon_mult = 1.0
    if offhand_item and offhand_weapon_meta is not None:
        offhand_weapon_mult, offhand_magic_weapon_mult, _ = _resolve_weapon_multipliers(offhand_weapon_meta, offhand_item)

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

    final_acc = int(round(base_acc_eff + flat_acc))
    final_macc = int(round(base_macc_eff + flat_macc))
    final_eva = int(round(base_eva_eff + flat_eva))

    base_crit_success, crit_fail = cd.crit_chances(effective_luk)
    final_crit_success = round(base_crit_success + flat_crit + crit_bonus_from_weapon, 1)
    final_crit_chance = compute_crit_chance(
        effective_luk,
        weapon_crit_bonus=flat_crit + crit_bonus_from_weapon,
        status_crit_bonus=status_crit_flat,
    )
    final_initiative = (effective_agi * 8) + (effective_per * 2) + gear_init_mod + status_init_mod

    raw_max_hp = eff_char.get("max_hp")
    base_max_hp = int(raw_max_hp) if raw_max_hp is not None else cd.derive_hp(end_)
    raw_max_mp = eff_char.get("max_mp")
    base_max_mp = int(raw_max_mp) if raw_max_mp is not None else cd.derive_mp(end_, int_)
    effective_max_hp = max(1, base_max_hp + int(bonus_max_hp or 0))
    effective_max_mp = max(0, base_max_mp + int(bonus_max_mp or 0))

    special_modifiers = compute_effective_special_modifiers(
        character,
        equipped_items,
        spirit_court_bonuses=spirit_bonuses,
    )

    # DT Aggregation from Armor, Shield, Accessories, and Affixes (gear-provided)
    total_base_dt = 0
    total_type_dt: Dict[str, int] = {}
    gear_dr: Dict[str, float] = {}
    for item in (equipped_items or []):
        if not isinstance(item, dict):
            continue
        from mechanics.items.equipment import parse_equipment_metadata
        a_meta = parse_equipment_metadata(item)
        is_anom_item = bool(a_meta.get("is_anomalous"))
        _, is_clothing_item = _detect_combat_armor_and_clothing(item, a_meta)
        if has_combat_armor and is_clothing_item and not is_anom_item:
            continue
        a_slot_low = str(a_meta.get("slot") or item.get("slot") or "").strip().lower()
        a_type_low = str(a_meta.get("item_type") or item.get("item_type") or "").strip().lower()
        a_is_weapon = (a_type_low == "weapon" or "weapon" in a_slot_low) and a_type_low != "shield"
        mods = _normalize_item_stat_mods(a_meta, a_meta.get("stat_modifiers") or {}, is_weapon=a_is_weapon)

        # Base DT from item metadata or stat modifiers
        item_base_dt = _safe_int_attr(a_meta.get("base_dt", a_meta.get("dt_contribution", 0)))
        if item_base_dt == 0:
            item_base_dt = _safe_int_attr(mods.get("base_dt", 0))
        item_base_dt += _safe_int_attr(mods.get("dt_bonus", 0))
        item_base_dt += _safe_int_attr(mods.get("def", 0))

        total_base_dt += item_base_dt

        # Type DT from metadata
        for dtype, dtval in (a_meta.get("type_dt") or {}).items():
            total_type_dt[dtype] = total_type_dt.get(dtype, 0) + _safe_int_attr(dtval)

        # Magic DT from affixes / mdef
        magic_dt_mod = _safe_int_attr(mods.get("magic_dt", 0)) + _safe_int_attr(mods.get("mdef", 0))
        if magic_dt_mod != 0:
            total_type_dt["magical"] = total_type_dt.get("magical", 0) + magic_dt_mod

        # Ballistic affixes
        if "ballistic_weave" in mods:
            total_type_dt["pistol_round"] = total_type_dt.get("pistol_round", 0) + mods["ballistic_weave"]
            total_type_dt["scatter_shot"] = total_type_dt.get("scatter_shot", 0) + mods["ballistic_weave"]
        if "ceramic_insert" in mods:
            total_type_dt["rifle_round"] = total_type_dt.get("rifle_round", 0) + mods["ceramic_insert"]
            total_type_dt["high_caliber_round"] = total_type_dt.get("high_caliber_round", 0) + mods["ceramic_insert"]
        if "anti_puncture" in mods:
            total_type_dt["arrow"] = total_type_dt.get("arrow", 0) + mods["anti_puncture"]
            total_type_dt["bolt"] = total_type_dt.get("bolt", 0) + mods["anti_puncture"]
        if "ablative_coating" in mods:
            total_type_dt["energy_cell"] = total_type_dt.get("energy_cell", 0) + mods["ablative_coating"]
            total_type_dt["energy"] = total_type_dt.get("energy", 0) + mods["ablative_coating"]

    eff_def_pct = min(0.50, max(-0.50, float(gear_def_pct)))
    if eff_def_pct != 0.0 and total_base_dt > 0:
        total_base_dt = max(0, int(round(total_base_dt * (1.0 + eff_def_pct))))

    eff_mdef_pct = min(0.50, max(-0.50, float(gear_mdef_pct)))
    if eff_mdef_pct != 0.0:
        if "magical" in total_type_dt:
            total_type_dt["magical"] = max(0, int(round(total_type_dt["magical"] * (1.0 + eff_mdef_pct))))
        elif total_base_dt > 0:
            total_type_dt["magical"] = max(0, int(round(total_base_dt * (1.0 + eff_mdef_pct))))

    # Collect gear-based DR% from *_res affixes and omni_res
    _elem_channels = (
        "fire", "shock", "ice", "poison", "holy", "dark", "magical", "energy",
        "physical", "earth", "water", "wind", "electric", "bio", "aether",
        "heat", "acid",
    )
    omni = elem_res.get("omni_res", 0) / 100.0
    max_dr_cap = 0.75 if has_anomalous_gear else 0.85
    max_elem_res_int = 75 if has_anomalous_gear else 85
    elem_res["heat_res"] = max(-50, min(max_elem_res_int, _safe_int_attr(elem_res.get("heat_res", 0))))
    elem_res["acid_res"] = max(-50, min(max_elem_res_int, _safe_int_attr(elem_res.get("acid_res", 0))))
    for ch in _elem_channels:
        res_key = f"{ch}_res"
        raw_res = elem_res.get(res_key, 0)
        if raw_res == 0:
            if ch == "heat":
                raw_res = elem_res.get("fire_res", 0)
            elif ch == "fire":
                raw_res = elem_res.get("heat_res", 0)
            elif ch == "acid":
                raw_res = elem_res.get("poison_res", 0)
            elif ch == "poison":
                raw_res = elem_res.get("acid_res", 0)
        ch_res = raw_res / 100.0
        ch_omni = omni if ch != "physical" else 0.0
        ch_dr = ch_res + ch_omni
        if ch_dr != 0:
            gear_dr[ch] = max(-0.50, min(max_dr_cap, ch_dr))

    # Incorporate consumable buff/debuff DT and DR
    total_base_dt += buff_dt
    if dt_degrade_pct > 0:
        scale = max(0.0, 1.0 - min(0.90, dt_degrade_pct))
        total_base_dt = int(round(total_base_dt * scale))
        total_type_dt = {k: int(round(v * scale)) for k, v in total_type_dt.items()}
    total_base_dt = max(0, total_base_dt)

    if buff_dr != 0.0:
        for ch in ("physical", "magical", "fire", "shock", "ice", "poison", "energy", "earth", "water", "wind"):
            gear_dr[ch] = max(-0.25, min(0.85, gear_dr.get(ch, 0.0) + buff_dr))

    # Add innate DT to the aggregated pool (keyed as "physical_innate" / "magical_innate")
    # These are added into the result dict separately so combat.py can apply them per channel
    final_innate_phys_dt = innate_phys_dt
    final_innate_magic_dt = innate_magic_dt
    # Innate magic DR combines with gear-based magic DR (hard-capped per channel in combat.py)
    final_innate_magic_dr = innate_magic_dr

    phys_dt = int(total_base_dt + final_innate_phys_dt)
    gear_magic_dt = int(total_type_dt.get("magical", total_base_dt))
    magic_dt = int(gear_magic_dt + final_innate_magic_dt)
    phys_dr = round(max(-0.50, min(0.85, float(gear_dr.get("physical", 0.0)))), 4)
    magic_dr = round(max(-0.50, min(0.85, float(gear_dr.get("magical", 0.0)) + final_innate_magic_dr)), 4)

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
        "offhand_followup_chance": round(offhand_followup_chance, 4),
        "has_magic_channel": has_magic_channel,
        "spell_crit_bonus": round(spell_crit_bonus, 2),
        "spell_mp_discount_by_tier": spell_mp_discount_by_tier,
        "spell_mp_discount_extra": sig_mp_extra,
        "crit_chance": final_crit_chance,
        "crit_success": final_crit_success,
        "crit_fail": crit_fail,
        "initiative": final_initiative,
        "gear_init_mod": gear_init_mod,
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
        "type_dt": total_type_dt,
        "stun_res": max(0, min(75, stun_res)),
        "knockdown_res": max(0, min(75, knockdown_res)),
        "hazard_res": max(0, min(75, hazard_res)),
        "blind_immune": bool(blind_immune or ("blind_immune" in gear_tags)),
        "gas_immune": bool(gas_immune or ("gas_immune" in gear_tags)),
        "stealth_bonus": int(stealth_bonus),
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
        "elemental_amp": dict(anom_passives.get("elemental_amp") or {}),
        "on_hit_debuffs": list(anom_passives.get("on_hit_debuffs") or []) + [
            dict(d) for d in (sig_passives.get("on_hit_debuffs") or ()) if isinstance(d, dict)
        ],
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
    result.update(elem_atks)
    result.update(elem_res)
    return result


def format_combat_attributes_text(attrs: Dict[str, Any]) -> str:
    """Formats combat attributes for display in character sheets."""
    line1 = (
        f"⚔️ **ATK:** {attrs['atk']}  |  "
        f"🛡️ **DT:** {attrs.get('base_dt', 0) + attrs.get('innate_phys_dt', 0)}  |  "
        f"🔮 **MATK:** {attrs['matk']}  |  "
        f"✨ **M-DT:** {attrs.get('innate_magic_dt', 0)}"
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
