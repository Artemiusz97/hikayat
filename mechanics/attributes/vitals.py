from __future__ import annotations

"""Pure Layer-2 vitals derivation across players, companions, NPCs, and enemies.

Belongs here: unified HP/MP/regen formulas and role-scaled combatant vitals.
Does not belong here: SQLite access, turn orchestration, or content imports.
"""

from typing import Any, Mapping

from .constants import BASE_STAT_VALUE, ROLE_VITAL_SCALARS


def _extract_stat(stats: Mapping[str, Any] | None, *keys: str, default: int = BASE_STAT_VALUE) -> int:
    if not isinstance(stats, Mapping):
        return int(default)
    nested = stats.get("stats") if isinstance(stats.get("stats"), Mapping) else None
    for src in (stats, nested):
        if not isinstance(src, Mapping):
            continue
        for key in keys:
            val = src.get(key)
            if val is not None:
                try:
                    return int(val)
                except (TypeError, ValueError):
                    pass
    return int(default)


def derive_hp(endurance: int, level: int = 1) -> int:
    """Compute unified base Max HP from Endurance and character level."""
    lvl = max(1, int(level or 1))
    end = max(1, int(endurance or 1))
    return 200 + (lvl - 1) * 14 + end * 45


def derive_mp(endurance: int, intelligence: int | None = None, level: int = 1) -> int:
    """Compute unified base Max MP from Endurance, Intelligence, and level.

    Single-argument legacy callers (`derive_mp(end)`) default Intelligence to `end`.
    """
    lvl = max(1, int(level or 1))
    end = max(1, int(endurance or 1))
    int_v = end if intelligence is None else max(1, int(intelligence or 1))
    return 45 + (lvl - 1) * 4 + int_v * 18 + end * 5


def derive_regen(endurance: int, intelligence: int = 1) -> tuple[int, int]:
    """Return `(hp_regen_per_turn, mp_regen_per_turn)` from Endurance and Intelligence."""
    end = max(1, int(endurance or 1))
    int_v = max(1, int(intelligence or 1))
    return (max(1, end), max(1, (int_v // 2) + (end // 4)))


def compute_role_vitals(
    level: int,
    stats: Mapping[str, Any] | None,
    role_tier: str = "standard",
    *,
    is_civilian: bool = False,
    is_mundane: bool = False,
    is_summon: bool = False,
) -> tuple[int, int]:
    """Compute `(max_hp, max_mp)` scaled by `ROLE_VITAL_SCALARS` for any actor role."""
    lvl = max(1, int(level or 1))
    end_v = max(1, _extract_stat(stats, "END", "end_", "end", default=1))
    int_v = max(1, _extract_stat(stats, "INT", "int_", "int", default=1))

    base_hp = derive_hp(end_v, lvl)
    base_mp = derive_mp(end_v, int_v, lvl)

    tier_key = "civilian" if is_civilian else str(role_tier or "standard").strip().lower()
    hp_mult, mp_mult = ROLE_VITAL_SCALARS.get(tier_key, ROLE_VITAL_SCALARS["standard"])
    if is_mundane:
        mp_mult = 0.0

    min_hp = 1 if is_summon else 40
    max_hp = max(min_hp, int(round(base_hp * hp_mult)))
    max_mp = 0 if mp_mult <= 0.0 else max(1, int(round(base_mp * mp_mult)))
    return (max_hp, max_mp)
