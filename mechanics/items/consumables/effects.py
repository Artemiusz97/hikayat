"""Pure Layer-2 consumable status-effect builder, slotted applicator, throwable math, and projections.

Zero imports from ``db/``, ``services/``, ``api/``, or ``fastapi``.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Mapping, Sequence

from mechanics.system.elements import (
    CANONICAL_ELEMENTS,
    is_elemental_or_metaphysical,
    matches_damage_type,
    resolve_canonical_element,
)

from .metadata import (
    normalize_consumable_metadata,
    parse_consumable_metadata,
    resolve_tactical_consumable_profile,
)

_SPECIAL_KEY_MAP: dict[str, str] = {
    "str": "STR",
    "str_": "STR",
    "per": "PER",
    "per_": "PER",
    "end": "END",
    "end_": "END",
    "cha": "CHA",
    "int": "INT",
    "int_": "INT",
    "agi": "AGI",
    "luk": "LUK",
    "luck": "LUK",
}

_BUFF_ALIAS_MAP: dict[str, str] = {
    "atk_pct": "atk_mult",
    "atk_mult": "atk_mult",
    "matk_pct": "matk_mult",
    "matk_mult": "matk_mult",
    "dt": "dt_flat",
    "dt_flat": "dt_flat",
    "dr": "dr_add",
    "dr_add": "dr_add",
    "eva": "eva_flat",
    "eva_flat": "eva_flat",
    "acc": "acc_flat",
    "acc_flat": "acc_flat",
    "macc": "macc_flat",
    "macc_flat": "macc_flat",
    "init_mod": "init_flat",
    "init_flat": "init_flat",
    "crit": "crit_flat",
    "crit_flat": "crit_flat",
    "block_add": "block_add",
    "max_hp_bonus": "max_hp_bonus",
    "max_hp_bonus_pct": "max_hp_bonus_pct",
    "max_mp_bonus": "max_mp_bonus",
    "max_mp_bonus_pct": "max_mp_bonus_pct",
    "hp_regen": "hp_regen",
    "mp_regen": "mp_regen",
    "stealth_noise_delta": "stealth_noise_delta",
    "stealth_conceal_bonus": "stealth_conceal_bonus",
    "social_dc_mod": "social_dc_mod",
    "flirty_dc_mod": "flirty_dc_mod",
    "interrogation_dc_mod": "interrogation_dc_mod",
    "vibe_bonus": "vibe_bonus",
    "tactile_excitement_mult": "tactile_excitement_mult",
    "cha_cap": "cha_cap",
}

_ARCHETYPE_STATUS_NAMES: dict[str, str] = {
    "fury_elixir": "Fury Elixir",
    "arcane_surge_elixir": "Arcane Surge",
    "ironhide_elixir": "Iron Skin",
    "reflex_stim": "Reflex Stim",
    "precision_tonic": "Precision Tonic",
    "aegis_barrier_phial": "Aegis Barrier",
    "regeneration_salve": "Regeneration",
    "elemental_ward_tonic": "Elemental Ward",
    "lucidity_stabilizer": "Lucidity",
    "shadow_veil_draught": "Scent-Masked",
    "caffeine_brew": "Focused",
    "ceremonial_elixir": "Focused",
    "herbal_tea": "Refreshed",
    "chilled_refresh": "Refreshed",
    "warm_comfort": "Refreshed",
    "aphrodisiac_elixir": "Aroused",
    "pheromone_perfume": "Pheromone Aura",
    "warming_massage_oil": "Relaxed & Warm",
}

_THROWABLE_BASE_DAMAGE: dict[int, int] = {3: 30, 2: 60, 1: 105}
_THROWABLE_STAT_MULT: dict[int, float] = {3: 1.0, 2: 1.25, 1: 1.50}
# Tuned slightly below equivalent-tier Conduit spells so throwables complement casters
_THROWABLE_RAW_CAP: dict[int, int] = {3: 85, 2: 135, 1: 215}

_COATING_OR_IMBUE_RE = re.compile(
    r"^[a-z]+\s+(?:coating|imbue)(?:\s+\[\d+%\])?(?:\s+\[\d+\s*turns?\])?$",
    re.IGNORECASE,
)

_CONSUMABLE_SLOT_NAMES: frozenset[str] = frozenset({
    "meal", "drink", "elixir", "coating", "narrative",
})

_NEGATIVE_BUFF_NAMES: frozenset[str] = frozenset({
    "drunk", "drowsy", "poisoned", "weakened", "bleeding", "burned",
    "chilled", "shocked", "stunned", "confused", "shaken", "corroded",
})

_LEGACY_CONSUMABLE_STATUS_NAMES: frozenset[str] = frozenset({
    "well-fed", "refreshed", "focused", "tipsy", "drunk",
    "relaxed & warm", "scent-masked", "pheromone aura", "drowsy", "loosened",
})


def _safe_int(value: Any, default: int = 0) -> int:
    if value is None or isinstance(value, bool):
        return int(value) if isinstance(value, bool) else default
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return default
        try:
            return int(stripped)
        except ValueError:
            try:
                return int(float(stripped))
            except (TypeError, ValueError):
                return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    if value is None or isinstance(value, bool):
        return float(value) if isinstance(value, bool) else default
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return default
        try:
            return float(stripped)
        except ValueError:
            return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _lookup_tier_entry(table: Any, tier: int) -> Any:
    if not isinstance(table, Mapping):
        return None
    if tier in table:
        return table[tier]
    if str(tier) in table:
        return table[str(tier)]
    return None


def _clean_status_name(raw_name: Any) -> str:
    txt = re.sub(r"\s*\[.*?\]", "", str(raw_name or "")).strip()
    return txt


def compute_abs_minute_day0(current_day: int, current_minute: int) -> int:
    """Return canonical 0-based absolute world minute: ((day - 1) * 1440) + (minute % 1440)."""
    safe_day = max(1, _safe_int(current_day, 1))
    safe_min = _safe_int(current_minute, 0) % 1440
    return ((safe_day - 1) * 1440) + safe_min


def _fold_raw_buffs_into_modifiers(
    raw_buffs: Mapping[str, Any],
    *,
    meta: Mapping[str, Any],
    is_drunk_escalation: bool,
    tier: int,
) -> dict[str, Any]:
    modifiers: dict[str, Any] = {}
    special_deltas: dict[str, int] = {}
    status_res: dict[str, int] = {}
    elem_dr: dict[str, float] = {}

    source_buffs: Mapping[str, Any] = raw_buffs
    if bool(meta.get("is_alcohol")) and isinstance(meta.get("alcohol_stages"), Mapping):
        stage_key = "drunk" if is_drunk_escalation else "tipsy"
        stage_table = meta["alcohol_stages"].get(stage_key)
        picked = _lookup_tier_entry(stage_table, tier)
        if isinstance(picked, Mapping):
            source_buffs = picked

    for key, val in source_buffs.items():
        k_low = str(key or "").strip().lower()
        if not k_low:
            continue
        if k_low in _SPECIAL_KEY_MAP:
            sp_val = _safe_int(val, 0)
            if sp_val != 0:
                sp_key = _SPECIAL_KEY_MAP[k_low]
                special_deltas[sp_key] = special_deltas.get(sp_key, 0) + sp_val
        elif k_low.endswith("_res") and k_low not in ("elem_dr",):
            res_key = k_low[:-4] if k_low not in ("stun_res", "knockdown_res", "hazard_res") else k_low
            res_val = _safe_int(val, 0)
            if res_val > 0:
                status_res[res_key] = max(0, min(80, status_res.get(res_key, 0) + res_val))
        elif k_low in _BUFF_ALIAS_MAP:
            canon_k = _BUFF_ALIAS_MAP[k_low]
            if canon_k in (
                "atk_mult", "matk_mult", "dr_add", "crit_flat",
                "max_hp_bonus_pct", "max_mp_bonus_pct", "tactile_excitement_mult",
            ):
                f_val = _safe_float(val, 0.0)
                if f_val != 0.0:
                    modifiers[canon_k] = round(float(modifiers.get(canon_k, 0.0)) + f_val, 4)
            else:
                i_val = _safe_int(val, 0)
                if i_val != 0:
                    modifiers[canon_k] = int(modifiers.get(canon_k, 0)) + i_val

    if special_deltas:
        modifiers["special_deltas"] = special_deltas

    ward_cluster = str(meta.get("ward_cluster") or "").strip().lower()
    ward_pct = _safe_float(meta.get("ward_pct"), 0.0)
    if ward_cluster and ward_pct != 0.0:
        elem_dr[ward_cluster] = round(elem_dr.get(ward_cluster, 0.0) + ward_pct, 4)
    if elem_dr:
        modifiers["elem_dr"] = elem_dr

    raw_sr = meta.get("status_res")
    if isinstance(raw_sr, Mapping) and not (bool(meta.get("is_alcohol")) and is_drunk_escalation):
        for sr_k, sr_v in raw_sr.items():
            sr_key = str(sr_k or "").strip().lower()
            sr_val = _safe_int(sr_v, 0)
            if sr_key and sr_val > 0:
                status_res[sr_key] = max(status_res.get(sr_key, 0), min(80, sr_val))
    if status_res:
        modifiers["status_res"] = status_res

    thermal_effect = str(meta.get("thermal_effect") or "").strip().lower() or None
    if thermal_effect in ("warming", "cooling", "drying"):
        modifiers["thermal_effect"] = thermal_effect
    if bool(meta.get("morale_boost")):
        modifiers["morale_boost"] = True
    if bool(meta.get("study_fatigue_shield")):
        modifiers["study_fatigue_shield"] = True

    return modifiers


def _resolve_coating_spec(
    meta: Mapping[str, Any],
    item: Mapping[str, Any] | None = None,
    *,
    default_rounds: int = 3,
) -> tuple[str, int, float, float]:
    """Resolve canonical `(element, rounds, convert_pct, proc_chance)` for a coating consumable."""
    coat_raw = meta.get("weapon_coating") if isinstance(meta.get("weapon_coating"), Mapping) else {}
    tac_coat: Mapping[str, Any] = {}
    if item is not None and (not coat_raw or not coat_raw.get("element")):
        tac_profile = resolve_tactical_consumable_profile(dict(item))
        cand_tac = tac_profile.get("weapon_coating") if isinstance(tac_profile, Mapping) else None
        if isinstance(cand_tac, Mapping):
            tac_coat = cand_tac

    raw_elem = (
        coat_raw.get("element")
        or meta.get("element")
        or meta.get("coating_element")
        or meta.get("coat_element")
        or tac_coat.get("element")
        or "fire"
    )
    coat_elem = resolve_canonical_element(str(raw_elem))
    raw_rounds = (
        coat_raw.get("rounds")
        if coat_raw.get("rounds") not in (None, "")
        else (
            meta.get("coating_rounds")
            if meta.get("coating_rounds") not in (None, "")
            else tac_coat.get("rounds")
        )
    )
    coat_rounds = max(1, _safe_int(raw_rounds, max(1, default_rounds)))
    raw_pct = (
        coat_raw.get("convert_pct")
        if coat_raw.get("convert_pct") not in (None, "")
        else tac_coat.get("convert_pct")
    )
    coat_pct = max(0.1, min(1.0, _safe_float(raw_pct, 1.0) if raw_pct not in (None, "") else 1.0))
    coat_proc = max(0.0, min(1.0, _safe_float(coat_raw.get("proc_chance"), 0.0)))
    return (coat_elem, coat_rounds, coat_pct, coat_proc)


def _resolve_status_identity(
    meta: Mapping[str, Any],
    *,
    is_drunk_escalation: bool,
    item: Mapping[str, Any] | None = None,
) -> tuple[str, str]:
    """Return `(status_name, category)` for a slotted consumable status instance."""
    arch_id = str(meta.get("archetype_id") or "").strip().lower()
    buff_slot = str(meta.get("buff_slot") or "").strip().lower()
    role = str(meta.get("consumable_role") or "").strip().lower()

    if buff_slot == "meal" or role == "food":
        return ("Well-Fed", "meal")
    if buff_slot == "drink" or role == "drink":
        if bool(meta.get("is_alcohol")) or arch_id == "alcohol_spirit":
            return (("Drunk" if is_drunk_escalation else "Tipsy"), "drink")
        return (_ARCHETYPE_STATUS_NAMES.get(arch_id, "Refreshed"), "drink")
    if buff_slot == "coating" or role == "coating":
        coat_elem, _, _, _ = _resolve_coating_spec(meta, item)
        return (f"{coat_elem.title()} Coating", "buff")
    if buff_slot == "narrative" or role == "narrative":
        if arch_id == "aphrodisiac_elixir":
            return ("Aroused", "intimate")
        if arch_id == "warming_massage_oil":
            return ("Relaxed & Warm", "intimate")
        if arch_id == "pheromone_perfume":
            return ("Pheromone Aura", "social")
        narr_eff = str(meta.get("narrative_effect") or "").strip().lower()
        if "aphrodisiac" in narr_eff:
            return ("Aroused", "intimate")
        if "massage" in narr_eff:
            return ("Relaxed & Warm", "intimate")
        return ("Pheromone Aura", "social")

    return (_ARCHETYPE_STATUS_NAMES.get(arch_id, "Elixir Buff"), "buff")


def build_consumable_status_instance(
    item: Mapping[str, Any],
    *,
    now_abs_minute: int,
    source: str = "consumable",
    is_drunk_escalation: bool = False,
) -> dict[str, Any] | None:
    """Build a canonical StatusEffectInstance dict for a slotted consumable item, or None if instant-only."""
    if not isinstance(item, Mapping):
        return None
    raw_meta = parse_consumable_metadata(item)
    meta = normalize_consumable_metadata(raw_meta, item)
    buff_slot = str(meta.get("buff_slot") or "").strip().lower()
    if buff_slot not in _CONSUMABLE_SLOT_NAMES:
        return None

    tier = max(1, min(3, _safe_int(meta.get("tier"), 3)))
    safe_now = _safe_int(now_abs_minute, 0)
    status_name, category = _resolve_status_identity(
        meta, is_drunk_escalation=is_drunk_escalation, item=item
    )

    raw_buffs = meta.get("buffs") if isinstance(meta.get("buffs"), Mapping) else {}
    modifiers = _fold_raw_buffs_into_modifiers(
        raw_buffs,
        meta=meta,
        is_drunk_escalation=is_drunk_escalation,
        tier=tier,
    )

    dur_type = str(meta.get("duration_type") or "").strip().lower() or (
        "minutes" if buff_slot in ("meal", "drink", "narrative") else "turns"
    )
    dur_val = _safe_int(meta.get("duration_value"), 0)
    if dur_val <= 0:
        if buff_slot == "meal":
            dur_val = {3: 90, 2: 180, 1: 300}[tier]
        elif buff_slot == "drink":
            dur_val = {3: 60, 2: 120, 1: 240}[tier]
        elif buff_slot == "narrative":
            dur_val = {3: 4, 2: 6, 1: 8}[tier] if dur_type == "turns" else {3: 60, 2: 120, 1: 180}[tier]
        else:
            dur_val = 3

    ooc_minutes = _safe_int(meta.get("ooc_minutes"), 0)
    expires_at_minute: int | None = None
    if dur_type == "minutes":
        expires_at_minute = safe_now + dur_val
    elif ooc_minutes > 0:
        expires_at_minute = safe_now + ooc_minutes

    thermal_effect = modifiers.get("thermal_effect")
    item_name = str(item.get("name") or meta.get("name") or status_name).strip()

    inst_meta: dict[str, Any] = {
        "consumable_slot": buff_slot,
        "archetype_id": meta.get("archetype_id"),
        "modifiers": modifiers,
        "abs_minute_epoch": "day0",
        "applied_at_minute": safe_now,
        "expires_at_minute": expires_at_minute,
        "thermal_effect": thermal_effect,
        "item_name": item_name,
    }
    if buff_slot == "drink":
        inst_meta["drink_name"] = item_name
    if bool(meta.get("is_alcohol")):
        inst_meta["is_alcohol"] = True
        inst_meta["alcohol_stage"] = "drunk" if is_drunk_escalation else "tipsy"
    if buff_slot == "coating":
        coat_elem, coat_rounds, coat_pct, coat_proc = _resolve_coating_spec(
            meta, item, default_rounds=dur_val
        )
        inst_meta["is_weapon_coating"] = True
        inst_meta["element"] = coat_elem
        inst_meta["rounds"] = coat_rounds
        inst_meta["convert_pct"] = coat_pct
        inst_meta["proc_chance"] = coat_proc
        dur_val = coat_rounds
        dur_type = "turns"

    return {
        "name": status_name,
        "category": category,
        "duration_type": dur_type,
        "remaining_duration": dur_val,
        "max_duration": dur_val,
        "duration": dur_val,
        "intensity_stacks": 1,
        "potency": 0.0,
        "source": str(source or "consumable"),
        "metadata": inst_meta,
    }


def _entry_slot_key(entry: Any) -> str:
    if isinstance(entry, Mapping):
        meta = entry.get("metadata") if isinstance(entry.get("metadata"), Mapping) else {}
        slot = str(meta.get("consumable_slot") or "").strip().lower()
        if slot in _CONSUMABLE_SLOT_NAMES:
            return slot
        if bool(meta.get("is_weapon_coating")):
            return "coating"
        cat = str(entry.get("category") or "").strip().lower()
        if cat in ("meal", "drink"):
            return cat
        raw_label = str(meta.get("raw_tag") or entry.get("name") or "").strip()
        if raw_label and _COATING_OR_IMBUE_RE.match(raw_label):
            return "coating"
        nm_low = _clean_status_name(raw_label).lower()
        if nm_low == "well-fed":
            return "meal"
        if nm_low in ("refreshed", "focused", "tipsy", "drunk"):
            return "drink"
        if nm_low in ("pheromone aura", "relaxed & warm"):
            return "narrative"
    elif isinstance(entry, str):
        raw_s = entry.strip()
        if _COATING_OR_IMBUE_RE.match(raw_s):
            return "coating"
        nm_low = _clean_status_name(raw_s).lower()
        if nm_low == "well-fed":
            return "meal"
        if nm_low in ("refreshed", "focused", "tipsy", "drunk"):
            return "drink"
        if nm_low in ("pheromone aura", "relaxed & warm"):
            return "narrative"
    return ""


def apply_slotted_consumable_status(
    status_effects: list[Any],
    new_inst: dict[str, Any],
) -> tuple[list[Any], dict[str, Any] | None]:
    """Replace any existing status occupying the same `consumable_slot`, returning `(updated, replaced_prev)`."""
    updated: list[Any] = list(status_effects) if isinstance(status_effects, (list, tuple)) else []
    new_slot = _entry_slot_key(new_inst)
    if not new_slot:
        updated.append(copy.deepcopy(new_inst))
        return (updated, None)

    replaced_prev: dict[str, Any] | None = None
    kept: list[Any] = []
    for entry in updated:
        if _entry_slot_key(entry) == new_slot:
            if replaced_prev is None:
                replaced_prev = dict(entry) if isinstance(entry, Mapping) else {"name": str(entry)}
            continue
        kept.append(entry)

    kept.append(copy.deepcopy(new_inst))
    return (kept, replaced_prev)


def _extract_attr_int(attrs: Mapping[str, Any], *keys: str, default: int = 0) -> int:
    if not isinstance(attrs, Mapping):
        return default
    nested = attrs.get("stats") if isinstance(attrs.get("stats"), Mapping) else {}
    for src in (attrs, nested):
        for k in keys:
            if k in src and src[k] is not None:
                return _safe_int(src[k], default)
    return default


def compute_throwable_damage(
    item: Mapping[str, Any],
    attacker_attrs: Mapping[str, Any],
    defender_attrs: Mapping[str, Any],
    *,
    is_splash: bool = False,
    seasonal_combat_mods: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute PER/INT-scaled, capped, DT/DR/affinity-aware throwable damage (Spec §3.4)."""
    from mechanics.combat.formulas import get_elemental_multiplier, get_seasonal_weather_damage_mult

    raw_meta = parse_consumable_metadata(item)
    meta = normalize_consumable_metadata(raw_meta, item)
    tier = max(1, min(3, _safe_int(meta.get("tier"), 3)))
    elem = resolve_canonical_element(str(meta.get("element") or meta.get("damage_type") or "physical"))

    base_item_dmg = _safe_int(meta.get("damage"), _safe_int(item.get("damage"), 0))
    def_immunities = defender_attrs.get("immunities") or ()
    is_immune = bool(
        def_immunities
        and (
            matches_damage_type(list(def_immunities), elem)
            or elem in {str(x).strip().lower() for x in def_immunities if x}
        )
    )
    if base_item_dmg <= 0 or is_immune:
        return {
            "damage": 0,
            "raw_damage": 0,
            "after_affinity": 0.0,
            "after_dr": 0.0,
            "effective_dt": 0,
            "dr_used": 0.0,
            "element": elem,
            "affinity_mult": 1.0,
            "is_splash": bool(is_splash),
            "tier": tier,
            "cap_applied": False,
        }

    per_val = max(0, _extract_attr_int(attacker_attrs, "per", "PER", "per_", default=1))
    int_val = max(0, _extract_attr_int(attacker_attrs, "int", "INT", "int_", default=1))

    base_dmg = _THROWABLE_BASE_DAMAGE[tier]
    stat_term = (per_val * 3 + int_val * 2) * _THROWABLE_STAT_MULT[tier]
    uncapped_raw = base_dmg + stat_term
    raw_cap = _THROWABLE_RAW_CAP[tier]
    cap_applied = uncapped_raw > raw_cap
    capped_raw = min(float(raw_cap), uncapped_raw)

    if is_splash:
        capped_raw *= 0.75
    raw_damage = max(1, int(round(capped_raw)))
    if (
        str(defender_attrs.get("physicality") or "").strip().lower() == "non_corporeal"
        and not is_elemental_or_metaphysical(elem)
    ):
        raw_damage = max(1, int(round(raw_damage * 0.5)))

    armor_type = str(defender_attrs.get("armor_type") or "medium").strip().lower()
    armor_meta = {"armor_type": armor_type}
    affinity_mult = float(get_elemental_multiplier({elem: 1.0}, armor_meta, dict(defender_attrs)))
    amp_map = attacker_attrs.get("elemental_amp")
    if isinstance(amp_map, Mapping) and amp_map:
        amp_bonus = 0.0
        for amp_k, amp_v in amp_map.items():
            if matches_damage_type([str(amp_k)], elem):
                amp_bonus += max(0.0, float(amp_v or 0.0))
        if amp_bonus > 0.0:
            affinity_mult *= (1.0 + min(0.60, amp_bonus))
    eff_seasonal_mods = (
        seasonal_combat_mods
        if isinstance(seasonal_combat_mods, Mapping)
        else attacker_attrs.get("_seasonal_combat_mods")
    )
    if isinstance(eff_seasonal_mods, Mapping):
        affinity_mult *= float(
            get_seasonal_weather_damage_mult(
                elem,
                eff_seasonal_mods,
                target_is_wet=bool(defender_attrs.get("is_wet")),
            )
        )
    after_affinity = raw_damage * affinity_mult

    # Resolve DR from gear_dr (or phys_dr/magic_dr fallbacks), clamped [-0.50, 0.85]
    gear_dr = defender_attrs.get("gear_dr") if isinstance(defender_attrs.get("gear_dr"), Mapping) else {}
    if elem in gear_dr:
        dr_used = _safe_float(gear_dr.get(elem), 0.0)
    elif is_elemental_or_metaphysical(elem):
        dr_used = _safe_float(defender_attrs.get("magic_dr"), 0.0)
    else:
        dr_used = _safe_float(defender_attrs.get("phys_dr"), 0.0)
    dr_used = max(-0.50, min(0.85, dr_used))
    after_dr = after_affinity * (1.0 - dr_used)

    # Resolve DT: AoE elemental/energy blasts face 50% DT effectiveness
    is_elem_or_energy = elem in CANONICAL_ELEMENTS or elem == "energy"
    if is_elemental_or_metaphysical(elem):
        raw_dt = max(
            _safe_int(defender_attrs.get("base_magic_dt"), 0),
            _safe_int(defender_attrs.get("magic_dt"), 0),
        )
    else:
        raw_dt = max(
            _safe_int(defender_attrs.get("base_dt"), 0),
            _safe_int(defender_attrs.get("phys_dt"), 0),
        )
    type_dt_map = defender_attrs.get("type_dt") if isinstance(defender_attrs.get("type_dt"), Mapping) else {}
    raw_dt += _safe_int(type_dt_map.get(elem), 0)
    raw_dt = max(0, raw_dt)

    effective_dt = int(round(raw_dt * 0.50)) if (is_splash and is_elem_or_energy) else raw_dt
    floor_dmg = max(1, int(round(after_affinity * 0.20)))
    final_dmg = max(floor_dmg, int(round(after_dr - effective_dt)))

    return {
        "damage": final_dmg,
        "raw_damage": raw_damage,
        "after_affinity": round(after_affinity, 2),
        "after_dr": round(after_dr, 2),
        "effective_dt": effective_dt,
        "dr_used": round(dr_used, 4),
        "element": elem,
        "affinity_mult": round(affinity_mult, 4),
        "is_splash": bool(is_splash),
        "tier": tier,
        "cap_applied": cap_applied,
    }


def resolve_drink_academic_modifiers(status_effects: Sequence[Any]) -> dict[str, Any]:
    """Return active drink modifiers relevant to Academics (`study_fatigue_shield`, `focus_dc_bonus`, `drink_name`)."""
    has_shield = False
    focus_dc_bonus = 0
    drink_name: str | None = None

    if not isinstance(status_effects, (list, tuple, set)):
        return {"has_study_fatigue_shield": False, "focus_dc_bonus": 0, "drink_name": None}

    for entry in status_effects:
        if not isinstance(entry, Mapping):
            continue
        meta = entry.get("metadata") if isinstance(entry.get("metadata"), Mapping) else {}
        mods = meta.get("modifiers") if isinstance(meta.get("modifiers"), Mapping) else {}
        arch_id = str(meta.get("archetype_id") or "").strip().lower()
        slot = str(meta.get("consumable_slot") or "").strip().lower()
        cat = str(entry.get("category") or "").strip().lower()
        is_drink = slot == "drink" or cat == "drink"

        if bool(mods.get("study_fatigue_shield")):
            has_shield = True
            if drink_name is None:
                drink_name = str(meta.get("drink_name") or meta.get("item_name") or entry.get("name") or "").strip() or None

        if is_drink and arch_id in ("caffeine_brew", "herbal_tea"):
            focus_dc_bonus = min(focus_dc_bonus, -1)
            if drink_name is None:
                drink_name = str(meta.get("drink_name") or meta.get("item_name") or entry.get("name") or "").strip() or None
        elif mods.get("focus_dc_bonus") is not None:
            cand_bonus = _safe_int(mods.get("focus_dc_bonus"), 0)
            if cand_bonus < focus_dc_bonus:
                focus_dc_bonus = cand_bonus
                if drink_name is None:
                    drink_name = str(meta.get("drink_name") or meta.get("item_name") or entry.get("name") or "").strip() or None

    return {
        "has_study_fatigue_shield": has_shield,
        "focus_dc_bonus": focus_dc_bonus,
        "drink_name": drink_name,
    }


def _build_projection_badges(mods: Mapping[str, Any], meta: Mapping[str, Any]) -> list[str]:
    badges: list[str] = []
    sp = mods.get("special_deltas")
    if isinstance(sp, Mapping):
        for stat_k, val in sp.items():
            iv = _safe_int(val, 0)
            if iv != 0:
                badges.append(f"{iv:+d} {str(stat_k).upper()}")
    if mods.get("max_hp_bonus_pct"):
        badges.append(f"+{int(round(_safe_float(mods['max_hp_bonus_pct']) * 100))}% Max HP")
    if mods.get("max_hp_bonus"):
        badges.append(f"+{_safe_int(mods['max_hp_bonus'])} Max HP")
    if mods.get("atk_mult"):
        badges.append(f"+{int(round(_safe_float(mods['atk_mult']) * 100))}% ATK")
    if mods.get("matk_mult"):
        badges.append(f"+{int(round(_safe_float(mods['matk_mult']) * 100))}% MATK")
    if mods.get("dt_flat"):
        badges.append(f"{_safe_int(mods['dt_flat']):+d} DT")
    if mods.get("dr_add"):
        badges.append(f"+{int(round(_safe_float(mods['dr_add']) * 100))}% DR")
    if mods.get("eva_flat"):
        badges.append(f"{_safe_int(mods['eva_flat']):+d} EVA")
    if mods.get("acc_flat"):
        badges.append(f"{_safe_int(mods['acc_flat']):+d} ACC")
    if mods.get("macc_flat"):
        badges.append(f"{_safe_int(mods['macc_flat']):+d} MACC")
    if mods.get("hp_regen"):
        badges.append(f"+{_safe_int(mods['hp_regen'])} HP/r")
    if mods.get("mp_regen"):
        badges.append(f"+{_safe_int(mods['mp_regen'])} MP/r")
    elem_dr = mods.get("elem_dr")
    if isinstance(elem_dr, Mapping):
        for wk, wv in elem_dr.items():
            fv = _safe_float(wv, 0.0)
            if fv != 0.0:
                label = str(wk).replace("_", " ").title()
                badges.append(f"+{int(round(fv * 100))}% {label}")
    if mods.get("study_fatigue_shield"):
        badges.append("Study Shield")
    if mods.get("morale_boost"):
        badges.append("Morale")
    thermal = mods.get("thermal_effect") or meta.get("thermal_effect")
    if thermal:
        badges.append(str(thermal).title())
    return badges


def project_active_consumable_buffs(
    status_effects: Sequence[Any],
    *,
    current_day: int = 1,
    current_minute: int = 0,
) -> list[dict[str, Any]]:
    """Project active consumable buff statuses for Character Sheet / HUD pills."""
    if not isinstance(status_effects, (list, tuple, set)):
        return []

    now_abs_0b = compute_abs_minute_day0(current_day, current_minute)
    now_abs_1b = (max(1, _safe_int(current_day, 1)) * 1440) + (_safe_int(current_minute, 0) % 1440)
    projected: list[dict[str, Any]] = []

    for entry in status_effects:
        if isinstance(entry, Mapping):
            meta = entry.get("metadata") if isinstance(entry.get("metadata"), Mapping) else {}
            mods = meta.get("modifiers") if isinstance(meta.get("modifiers"), Mapping) else {}
            name = _clean_status_name(entry.get("name") or meta.get("raw_tag") or "")
            name_low = name.lower()
            cat = str(entry.get("category") or "").strip().lower()
            slot = _entry_slot_key(entry)
            if not slot and name_low not in _LEGACY_CONSUMABLE_STATUS_NAMES:
                continue

            dur_type = str(entry.get("duration_type") or "").strip().lower()
            remaining_minutes: int | None = None
            remaining_turns: int | None = None

            exp_raw = meta.get("expires_at_minute")
            if exp_raw is not None:
                exp_i = _safe_int(exp_raw, -1)
                if exp_i >= 0:
                    if meta.get("abs_minute_epoch") == "day0":
                        rem_m = exp_i - now_abs_0b
                    else:
                        cmp_now = now_abs_1b if exp_i >= 1440 else now_abs_0b
                        rem_m = exp_i - cmp_now
                    if rem_m <= 0:
                        continue
                    remaining_minutes = rem_m
            elif dur_type == "minutes":
                rem_m = _safe_int(entry.get("remaining_duration"), _safe_int(entry.get("duration"), 0))
                if rem_m <= 0:
                    continue
                remaining_minutes = rem_m

            if dur_type == "turns":
                rem_t = _safe_int(entry.get("remaining_duration"), _safe_int(entry.get("duration"), 0))
                if rem_t <= 0 and remaining_minutes is None:
                    continue
                if rem_t > 0:
                    remaining_turns = rem_t

            thermal_effect = mods.get("thermal_effect") or meta.get("thermal_effect")
            if thermal_effect is not None:
                thermal_effect = str(thermal_effect).strip().lower() or None

            is_negative = bool(
                name_low in _NEGATIVE_BUFF_NAMES or cat in ("debuff", "dot", "cc")
            )
            projected.append({
                "slot": slot or cat or "buff",
                "name": name,
                "category": cat or "buff",
                "summary_badges": _build_projection_badges(mods, meta),
                "remaining_minutes": remaining_minutes,
                "remaining_turns": remaining_turns,
                "thermal_effect": thermal_effect,
                "is_negative": is_negative,
            })
        elif isinstance(entry, str):
            raw_s = entry.strip()
            slot = _entry_slot_key(raw_s)
            name = _clean_status_name(raw_s)
            name_low = name.lower()
            if not slot and name_low not in _LEGACY_CONSUMABLE_STATUS_NAMES:
                continue
            rem_m = None
            rem_t = None
            m_min = re.search(r"\[(\d+)\s*(?:min|m)\]", raw_s, re.IGNORECASE)
            m_trn = re.search(r"\[(\d+)\s*turns?\]", raw_s, re.IGNORECASE)
            if m_min:
                rem_m = int(m_min.group(1))
            if m_trn:
                rem_t = int(m_trn.group(1))
            projected.append({
                "slot": slot or "buff",
                "name": name,
                "category": slot if slot in ("meal", "drink") else "buff",
                "summary_badges": [],
                "remaining_minutes": rem_m,
                "remaining_turns": rem_t,
                "thermal_effect": None,
                "is_negative": name_low in _NEGATIVE_BUFF_NAMES,
            })

    return projected


__all__ = [
    "compute_abs_minute_day0",
    "build_consumable_status_instance",
    "apply_slotted_consumable_status",
    "compute_throwable_damage",
    "resolve_drink_academic_modifiers",
    "project_active_consumable_buffs",
]
