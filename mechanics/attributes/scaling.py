from __future__ import annotations

"""Pure Layer-2 level scaling, XP curves, chapter floors, and virtual loadouts.

Belongs here: brisk Level 1-50 XP progression, chapter minimum level floors,
encounter target level calculation, catch-up XP multiplier, and level-scaled
enemy/NPC virtual combat loadouts.
Does not belong here: SQLite access, turn orchestration, or content imports.
"""

from typing import Any, Mapping

from .constants import MAX_LEVEL

_TIER_OFFENSE_TABLE: dict[int, tuple[int, float]] = {
    1: (0, 0.0),
    2: (0, 1.00),
    3: (30, 0.25),
    4: (56, 0.45),
    5: (92, 0.50),
}

_TIER_OFFENSE_PER_LEVEL: dict[int, float] = {
    1: 1.5,
    2: 2.2,
    3: 2.8,
    4: 3.4,
    5: 4.0,
}

_TIER_AP_BASE: dict[int, float] = {
    3: 0.05,
    4: 0.12,
    5: 0.20,
}

_HEAVY_ARCHETYPES: frozenset[str] = frozenset({
    "Guardian",
    "Heavy Mech",
    "Heavy Borg",
    "Cursed Construct",
})
_MEDIUM_ARCHETYPES: frozenset[str] = frozenset({
    "Brute",
    "Rad-Mutant",
    "Bio-Horror Brute",
    "Security Drone",
    "Corporate Operative",
})
_CASTER_ARCHETYPES: frozenset[str] = frozenset({
    "Caster",
    "Psionic Alien",
    "Netrunner Spec-Op",
    "Cognitohazard Caster",
})
_LIGHT_ARCHETYPES: frozenset[str] = frozenset({
    "Skirmisher",
    "Stalker",
    "Chrome Cyberhound",
    "Feral Beast",
    "Void Swarm",
    "Spatial Stalker",
    "Campus Bully",
    "Hall Monitor",
    "Rival Debater",
    "Gossip Monger",
    "Scrap-Scavenger",
})


def xp_needed_for_level(level: int) -> int:
    """Return XP required to advance from `level` to `level + 1`."""
    lvl = max(1, int(level or 1))
    return 75 + (lvl - 1) * 35


def cumulative_xp_for_level(level: int) -> int:
    """Return total cumulative XP required to reach `level` from Level 1."""
    lvl = max(1, int(level or 1))
    if lvl <= 1:
        return 0
    steps = lvl - 1
    return steps * 75 + 35 * (steps * (steps - 1) // 2)


def chapter_level_floor(chapter: int) -> int:
    """Return the soft-gated minimum encounter level for `chapter`."""
    ch = max(1, int(chapter or 1))
    if ch <= 1:
        return 1
    return min(45, (ch - 1) * 4)


def compute_encounter_target_level(
    party_avg_level: int,
    chapter: int,
    *,
    tier_rank: int = 2,
    level_modifier: int = 0,
) -> int:
    """Compute a clamped `[1, 50]` encounter target level from party level and chapter floor.

    When `chapter_floor > party_avg_level`, negative `level_modifier` values are
    narrowed so rushed chapters remain a meaningful soft gate.
    """
    party_lvl = max(1, int(party_avg_level or 1))
    ch_floor = chapter_level_floor(chapter)
    base_target = max(party_lvl, ch_floor)

    eff_tier = max(1, min(5, int(tier_rank if tier_rank is not None else 2)))
    tier_offset = {1: 0, 2: 0, 3: 1, 4: 2, 5: 3}.get(eff_tier, 0)

    mod = int(level_modifier or 0)
    if ch_floor > party_lvl and mod < -1:
        mod = max(-1, int(round(mod / 2.0)))

    return max(1, min(MAX_LEVEL, base_target + tier_offset + mod))


def compute_catchup_xp_mult(player_level: int, foe_level: int) -> float:
    """Return catch-up XP multiplier (`1.0..2.0`) when defeating higher-level foes."""
    p_lvl = max(1, int(player_level or 1))
    f_lvl = max(1, int(foe_level or 1))
    bonus = min(1.0, max(0, f_lvl - p_lvl) * 0.12)
    return round(1.0 + bonus, 4)


def _default_arch_profile(archetype: str) -> tuple[int, int, float, float, int, int]:
    """Return `(base_dt, base_magic_dt, dt_per_lvl, mdt_per_lvl, arch_atk, arch_matk)`."""
    arch = str(archetype or "").strip()
    if arch in _HEAVY_ARCHETYPES:
        return (20, 8, 1.1, 0.45, 16, 0)
    if arch in _CASTER_ARCHETYPES:
        return (2, 12, 0.5, 0.80, 0, 15)
    if arch in ("Security Drone", "Corporate Operative"):
        return (10, 2, 0.8, 0.35, 14, 0)
    if arch in _MEDIUM_ARCHETYPES:
        return (12, 4, 0.8, 0.35, 12, 0)
    if arch in ("Campus Bully", "Hall Monitor"):
        return (7, 4, 0.5, 0.30, 10, 0)
    if arch in ("Rival Debater", "Gossip Monger"):
        return (4, 6, 0.5, 0.30, 8, 0)
    if arch in _LIGHT_ARCHETYPES:
        return (6, 2, 0.5, 0.30, 12, 0)
    return (8, 4, 0.7, 0.35, 10, 0)


def scale_virtual_loadout(
    archetype: str,
    level: int,
    tier_rank: int = 2,
    *,
    base_profile: Mapping[str, Any] | None = None,
    is_civilian: bool = False,
    is_special_agent: bool = False,
) -> dict[str, Any]:
    """Compute level- and tier-scaled virtual weapon/armor numbers for non-player combatants."""
    lvl = max(1, int(level or 1))
    level_steps = max(0, lvl - 1)
    eff_tier = 1 if is_civilian else max(1, min(5, int(tier_rank if tier_rank is not None else 2)))

    prof_dt, prof_mdt, dt_rate, mdt_rate, def_atk, def_matk = _default_arch_profile(archetype)
    base_ap = 0.0
    if isinstance(base_profile, Mapping):
        if base_profile.get("base_dt") is not None:
            prof_dt = int(base_profile["base_dt"])
        if base_profile.get("base_magic_dt") is not None:
            prof_mdt = int(base_profile["base_magic_dt"])
        if base_profile.get("atk_bonus") is not None:
            def_atk = int(base_profile["atk_bonus"])
        if base_profile.get("matk_bonus") is not None:
            def_matk = int(base_profile["matk_bonus"])
        if base_profile.get("armor_penetration") is not None:
            base_ap = float(base_profile["armor_penetration"])

    if is_civilian:
        atk_bonus = int(round(4 + level_steps * 0.8))
        matk_bonus = 0
        base_dt = 2 + int(level_steps * 0.15)
        base_magic_dt = 2 + int(level_steps * 0.15)
        armor_pen = 0.0
    else:
        flat_offset, arch_mult = _TIER_OFFENSE_TABLE[eff_tier]
        offense_rate = _TIER_OFFENSE_PER_LEVEL[eff_tier] + (0.3 if is_special_agent else 0.0)
        offense_growth = int(round(level_steps * offense_rate))

        atk_bonus = int(round(flat_offset + def_atk * arch_mult)) + offense_growth if def_atk > 0 else 0
        matk_bonus = int(round(flat_offset + def_matk * arch_mult)) + offense_growth if def_matk > 0 else 0

        base_dt = int(prof_dt) + int(level_steps * dt_rate) + (2 if is_special_agent else 0)
        base_magic_dt = int(prof_mdt) + int(level_steps * mdt_rate) + (2 if is_special_agent else 0)

        tier_ap = _TIER_AP_BASE.get(eff_tier, 0.0)
        lvl_ap = min(0.15, level_steps * 0.003) if eff_tier >= 3 else 0.0
        agent_ap = 0.05 if (is_special_agent and eff_tier >= 3) else 0.0
        armor_pen = round(min(0.50, max(0.0, base_ap + tier_ap + lvl_ap + agent_ap)), 4)

    return {
        "atk_bonus": int(atk_bonus),
        "matk_bonus": int(matk_bonus),
        "base_dt": int(base_dt),
        "base_magic_dt": int(base_magic_dt),
        "armor_penetration": float(armor_pen),
    }
