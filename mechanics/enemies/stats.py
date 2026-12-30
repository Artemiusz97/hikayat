"""Unified [1, 10] enemy core attributes and vitals derivation.

Pure Layer-2 module: zero direct imports from `db/`, `services/`, `api/`, or `fastapi`.
"""
from __future__ import annotations

import random
from typing import Any, Mapping

from mechanics.attributes import MAX_STAT_VALUE, compute_role_vitals
from mechanics.combat.loadouts import (
    ALL_STATS,
    TIER_RANK_TO_ROLE,
    build_combatant_stat_sheet,
)

MIN_STAT_VALUE: int = 1
MIN_ENEMY_HP: int = 25
MIN_HP_SCALE: float = 0.80
MAX_HP_SCALE: float = 1.25
HP_VARIANCE_HALF_SPAN: float = 0.08
MAX_SPECIES_STAT_BIAS: int = 2

# Canonical role -> legacy scaling archetype mapping aligned with v5.0 `scale_virtual_loadout`.
ROLE_TO_LEGACY_ARCHETYPE: dict[str, str] = {
    "skirmisher": "Skirmisher",
    "brute": "Brute",
    "marksman": "Ranger",
    "vanguard": "Guardian",
    "stalker": "Stalker",
    "caster": "Caster",
    "support": "Caster",
    "swarmer": "Void Swarm",
    "controller": "Netrunner Spec-Op",
    "brawler": "Campus Bully",
}


def resolve_role_tier(tier_rank: int) -> str:
    """Clamp numeric tier rank `[1..5]` and map it onto a canonical `ROLE_VITAL_SCALARS` key."""
    eff_tier = max(1, min(5, int(tier_rank or 2)))
    return TIER_RANK_TO_ROLE.get(eff_tier, "standard")


def resolve_role_legacy_archetype(
    role: Mapping[str, Any] | str | None,
    *,
    is_mundane: bool = False,
) -> str:
    """Map a combat role dict or ID onto its canonical v5.0 `scale_virtual_loadout` archetype."""
    role_id = (
        str(role.get("role_id") or "").strip().lower()
        if isinstance(role, Mapping)
        else str(role or "").strip().lower()
    )
    if is_mundane and role_id in ("caster", "support", "controller"):
        return "Skirmisher" if role_id == "support" else "Campus Bully"
    if role_id in ROLE_TO_LEGACY_ARCHETYPE:
        return ROLE_TO_LEGACY_ARCHETYPE[role_id]
    if isinstance(role, Mapping):
        legacy_list = role.get("legacy_archetypes") or ()
        if legacy_list:
            return str(legacy_list[0]).strip() or "Skirmisher"
    return "Skirmisher"


def _extract_combat_chassis(chassis: Mapping[str, Any]) -> Mapping[str, Any]:
    raw_cc = chassis.get("combat_chassis")
    return raw_cc if isinstance(raw_cc, Mapping) else {}


def _extract_stat_bias(chassis: Mapping[str, Any]) -> dict[str, int]:
    cc = _extract_combat_chassis(chassis)
    raw_bias = cc.get("stat_bias")
    if not isinstance(raw_bias, Mapping):
        raw_bias = chassis.get("stat_bias")
    if not isinstance(raw_bias, Mapping):
        return {}
    out: dict[str, int] = {}
    for key, val in raw_bias.items():
        stat_key = str(key or "").strip().upper()
        if stat_key not in ALL_STATS:
            continue
        try:
            delta = int(val)
        except (TypeError, ValueError):
            continue
        out[stat_key] = max(-MAX_SPECIES_STAT_BIAS, min(MAX_SPECIES_STAT_BIAS, delta))
    return out


def _extract_clamped_hp_scale(chassis: Mapping[str, Any]) -> float:
    cc = _extract_combat_chassis(chassis)
    raw_scale = cc.get("hp_scale")
    if raw_scale is None:
        raw_scale = chassis.get("hp_scale")
    try:
        scale = float(raw_scale) if raw_scale is not None else 1.0
    except (TypeError, ValueError):
        scale = 1.0
    return max(MIN_HP_SCALE, min(MAX_HP_SCALE, scale))


def build_unified_enemy_stats(
    chassis: Mapping[str, Any],
    role: Mapping[str, Any],
    level: int,
    tier_rank: int,
    *,
    rng: random.Random | None = None,
) -> dict[str, int]:
    """Build `[1, 10]`-clamped Core Attributes from role priorities and species `stat_bias`.

    Enemies never receive player/companion Breakpoints or Tier-11 Apex values.
    """
    _ = rng  # Accepted for signature parity; core attributes stay deterministic for balance.
    lvl = max(1, int(level or 1))
    role_tier = resolve_role_tier(tier_rank)
    legacy_arch = resolve_role_legacy_archetype(role)
    primary = [str(s).upper() for s in (role.get("primary_stats") or ())] or None
    forbidden = [str(s).upper() for s in (role.get("forbidden_stats") or ())] or None

    base_stats = build_combatant_stat_sheet(
        lvl,
        legacy_arch,
        role_tier=role_tier,
        custom_primary=primary,
        custom_forbidden=forbidden,
    )
    bias = _extract_stat_bias(chassis)
    return {
        stat: max(MIN_STAT_VALUE, min(MAX_STAT_VALUE, int(base_stats.get(stat, 2)) + bias.get(stat, 0)))
        for stat in ALL_STATS
    }


def compute_unified_enemy_vitals(
    chassis: Mapping[str, Any],
    stats: Mapping[str, Any],
    level: int,
    tier_rank: int,
    *,
    is_mundane: bool = False,
    rng: random.Random | None = None,
) -> tuple[int, int]:
    """Compute `(max_hp, max_mp)` via `compute_role_vitals`, clamped `hp_scale`, and `±8%` HP variance."""
    lvl = max(1, int(level or 1))
    role_tier = resolve_role_tier(tier_rank)
    base_hp, base_mp = compute_role_vitals(
        lvl,
        stats,
        role_tier=role_tier,
        is_mundane=bool(is_mundane),
    )
    hp_scale = _extract_clamped_hp_scale(chassis)
    picker = rng if rng is not None else random.Random()
    variance = picker.uniform(1.0 - HP_VARIANCE_HALF_SPAN, 1.0 + HP_VARIANCE_HALF_SPAN)
    max_hp = max(MIN_ENEMY_HP, int(round(base_hp * hp_scale * variance)))
    max_mp = 0 if is_mundane else max(0, int(base_mp))
    return (max_hp, max_mp)


__all__ = [
    "HP_VARIANCE_HALF_SPAN",
    "MAX_HP_SCALE",
    "MAX_SPECIES_STAT_BIAS",
    "MIN_ENEMY_HP",
    "MIN_HP_SCALE",
    "MIN_STAT_VALUE",
    "ROLE_TO_LEGACY_ARCHETYPE",
    "build_unified_enemy_stats",
    "compute_unified_enemy_vitals",
    "resolve_role_legacy_archetype",
    "resolve_role_tier",
]
