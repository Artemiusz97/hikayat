"""Lossless ``components['mods']`` overlay mutations, bonus aggregation, and preinstall rolling (Layer 2)."""
from __future__ import annotations

import copy
import random
from typing import Any, Mapping

from mechanics.items.equipment.metadata import canonicalize_quality_tier
from mechanics.items.mods.catalog import MOD_CATALOG
from mechanics.items.mods.rules import (
    _get_installed_mods,
    _has_active_weapon_conversion,
    _is_record_conversion_mod,
    get_compatible_mods,
    get_mod_slot_capacity,
    is_moddable_item,
    scenario_supports_mod_coexistence,
)
from mechanics.system.elements import CANONICAL_ELEMENTS, resolve_canonical_element

_INT_STAT_KEYS: tuple[str, ...] = (
    "acc", "macc", "eva", "crit", "spell_crit_bonus", "init_mod",
    "str", "per", "end", "cha", "int", "agi", "luk",
    "max_hp", "max_mp", "hp_regen", "mp_regen",
    "block_chance", "dt_bonus", "magic_dt",
    "energy_res", "thermal_ward", "storm_ward", "terra_ward", "hazard_ward", "astral_ward",
    "physical_res", "omni_res",
    "stun_res", "knockdown_res", "hazard_res",
    "blind_immune", "gas_immune",
    "stealth", "projectile_damage_delta",
    "hp_on_kill", "mp_on_kill", "mp_on_hit",
    "guard_bonus", "status_duration", "first_strike_crit",
)
_FLOAT_STAT_KEYS: tuple[str, ...] = (
    "armor_penetration", "poise_shred", "mult_delta", "lifesteal", "ambush_bonus",
    "crit_damage", "execute_bonus", "counter_thorns", "riposte_chance", "bleed_chance",
)
_FALLBACK_COST_BY_TIER: dict[int, int] = {1: 110, 2: 200, 3: 420}
_PREINSTALL_ROLL_RULES: dict[str, tuple[float, int, int, str]] = {
    "crude": (0.0, 0, 0, "street"),
    "standard": (0.20, 1, 1, "street"),
    "fine": (0.45, 1, 1, "street"),
    "masterwork": (0.75, 1, 2, "master"),
}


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
    record: dict[str, Any] = {
        "mod_id": mod_def["mod_id"],
        "mount_group": mod_def["mount_group"],
        "name_key": mod_def["name_key"],
        "tier": int(mod_def["tier"]),
        "installed_cost": cost,
        "deltas": copy.deepcopy(mod_def["deltas"]),
    }
    if mod_def["is_conversion_mod"]:
        record["is_conversion_mod"] = True
    mods_list.append(record)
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


def strip_conflicting_conversion_mods(
    meta: Mapping[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]], int]:
    """Strip only conversion mod(s) (incl. same-element) and keep all non-conversion mods intact."""
    updated = copy.deepcopy(dict(meta))
    comps = updated.get("components")
    if not isinstance(comps, dict) or not isinstance(comps.get("mods"), list):
        return (updated, [], 0)

    kept: list[Any] = []
    stripped: list[dict[str, Any]] = []
    for rec in comps["mods"]:
        if isinstance(rec, Mapping) and _is_record_conversion_mod(rec):
            stripped.append(copy.deepcopy(dict(rec)))
        else:
            kept.append(rec)

    if not stripped:
        return (updated, [], 0)

    if kept:
        comps["mods"] = kept
    else:
        comps.pop("mods", None)

    total_cost = 0
    refund_credit = 0
    for rec in stripped:
        cost = max(0, int(rec.get("installed_cost", 0) or 0))
        total_cost += cost
        refund_credit += int(round(cost * 0.50))

    if updated.get("purchase_price_paid") is not None and total_cost > 0:
        updated["purchase_price_paid"] = max(0, int(updated["purchase_price_paid"]) - total_cost)
    return (updated, stripped, max(0, refund_credit))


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
    """Roll pre-installed compatible mods by Quality tier (Q1:0%, Q2:20%, Q3:45%, Q4:75%).

    In coexistence scenarios (Steampunk, Anomalous, Hybrid) and whenever an active weapon
    conversion is present, rolls non-conversion mods only.
    """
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

    has_conv = _has_active_weapon_conversion(updated)
    coexist = scenario_supports_mod_coexistence(scenario)
    capacity = get_mod_slot_capacity(q_tier)
    target_count = min(capacity, min_cnt if min_cnt == max_cnt else int(_rng.randint(min_cnt, max_cnt)))
    for _ in range(target_count):
        candidates = [
            entry for entry in get_compatible_mods(updated, scenario, venue_tier=venue_tier)
            if entry["installable"] and not ((has_conv or coexist) and entry["is_conversion_mod"])
        ]
        if not candidates:
            break
        picked = _rng.choice(candidates)
        cost = 0 if is_loot else int(picked["base_cost"])
        updated = install_mod_on_meta(updated, picked["mod_id"], installed_cost=cost)
    return updated


__all__ = [
    "install_mod_on_meta",
    "remove_mod_from_meta",
    "resolve_item_mod_bonuses",
    "roll_preinstalled_mods",
    "strip_all_mods_for_awakening",
    "strip_conflicting_conversion_mods",
]
