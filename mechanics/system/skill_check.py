"""
Skill Check Engine (no dice).

Every action tests a Core Attribute against a "requirement" number set by
the AI for that scene (roughly on the same scale as the attributes
themselves). Your success chance is a function of how your stat compares
to the requirement:

    success_chance = clamp(stat / requirement * 100, 0, 100)

On top of that, Luck adds a flat critical-success / critical-failure sliver
that applies regardless of the base skill roll -- see
content.character_data.crit_chances().
"""
from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from content.character_data import crit_chances

MIN_CHANCE = 0
MAX_CHANCE = 100
HIGH_CRIT_MULTIPLIER = 2.0
_VALID_CHECK_STATS = frozenset({"STR", "PER", "END", "CHA", "INT", "AGI", "LUK"})


def success_chance(stat_value: int, requirement: int, check_mode: str = "off") -> int:
    """Return an integer percent chance of success, clamped to [0, 100]."""
    if check_mode in ("always_success", "always_crit_success"):
        return MAX_CHANCE
    if check_mode in ("always_fail", "always_crit_fail"):
        return MIN_CHANCE
    if requirement <= 0:
        return MAX_CHANCE
    pct = (stat_value / requirement) * 100
    return int(max(MIN_CHANCE, min(MAX_CHANCE, round(pct))))


@dataclass
class CheckResult:
    chance: int          # the success % that was used
    roll: float          # internal roll, 0-100 (for debugging/logging only)
    tier: str            # crit_fail | fail | success | crit_success
    tier_label: str
    succeeded: bool
    requirement: int = 10 # the DC that was checked against


def calculate_hazard_damage(requirement: int, tier: str, max_hp: int) -> int:
    """
    Deterministically calculate non-combat hazard or trap damage based on the check requirement (DC)
    and the failure tier.
    """
    if tier not in ("fail", "crit_fail"):
        return 0
    
    # Base damage driven by requirement
    base_dmg = requirement * 2
    if tier == "crit_fail":
        base_dmg = int(requirement * 3.5)
        
    # Cap at a reasonable % of max hp so a single trap doesn't instakill unless very low level
    cap = max_hp * 0.4 if tier == "fail" else max_hp * 0.7
    
    # Ensure at least 1 damage
    return max(1, int(min(base_dmg, cap)))


def compute_effective_crit_slivers(chance: int, luck: int = 3, check_mode: str = "off") -> tuple[float, float]:
    """Deterministically compute (crit_success_pct, crit_fail_pct) using Luck + threshold rules."""
    if check_mode in ("always_success", "always_fail"):
        return 0.0, 0.0
    if check_mode == "always_crit_success":
        return 100.0, 0.0
    if check_mode == "always_crit_fail":
        return 0.0, 100.0

    chance_int = max(MIN_CHANCE, min(MAX_CHANCE, int(round(chance))))
    luck_int = int(luck) if luck is not None else 3
    crit_success_pct, crit_fail_pct = crit_chances(luck_int)

    # Threshold rules for critical failure / success chances:
    # 1. Success rate >= 90%: Impossible to get critical failure.
    if chance_int >= 90:
        crit_fail_pct = 0.0
    # 2. Success rate == 100%: High chance for critical success.
    if chance_int == 100:
        crit_success_pct = min(50.0, crit_success_pct * HIGH_CRIT_MULTIPLIER)

    # 3. Success rate <= 20%: Impossible to get critical success.
    if chance_int <= 20:
        crit_success_pct = 0.0
    # 4. Success rate <= 5%: High chance for critical failure.
    if chance_int <= 5:
        crit_fail_pct = min(50.0, crit_fail_pct * HIGH_CRIT_MULTIPLIER)

    return float(crit_success_pct), float(crit_fail_pct)


def compute_crit_odds(chance: int, luck: int = 3, check_mode: str = "off") -> tuple[float, float]:
    """Compatibility alias delegating to compute_effective_crit_slivers()."""
    return compute_effective_crit_slivers(chance, luck, check_mode=check_mode)


def get_status_check_bonus_pct(status_effects: Sequence[Any], stat_name: str) -> int:
    """Returns percentage skill-check shift from classroom status effects for ``stat_name``.

    - ``Study Fatigue``: ``-10`` on ``PER`` / ``CHA``
    - ``Mental Burnout``: ``-15`` on all SPECIAL stats
    - ``Refreshed Mind``: ``+10`` on ``CHA`` / ``LUK``
    """
    stat_key = str(stat_name or "").strip().upper()
    if stat_key == "LUCK":
        stat_key = "LUK"
    if stat_key not in _VALID_CHECK_STATS or not status_effects:
        return 0

    if isinstance(status_effects, str):
        s = status_effects.strip()
        if not s:
            return 0
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                entries: Sequence[Any] = parsed if isinstance(parsed, list) else [parsed]
            except Exception:
                entries = [s]
        else:
            entries = [s]
    elif isinstance(status_effects, Mapping):
        entries = [status_effects]
    else:
        entries = status_effects

    bonus = 0
    seen: set[str] = set()
    for item in entries:
        if isinstance(item, Mapping):
            raw_name = str(item.get("name") or (item.get("metadata") or {}).get("raw_tag") or "").strip()
        else:
            raw_name = str(item or "").strip()
        if not raw_name:
            continue
        clean_low = re.sub(r"\s*\[.*?\]", "", raw_name).strip().lower()
        if not clean_low or clean_low in seen:
            continue
        seen.add(clean_low)
        if clean_low == "study fatigue" and stat_key in ("PER", "CHA"):
            bonus -= 10
        elif clean_low == "mental burnout":
            bonus -= 15
        elif clean_low == "refreshed mind" and stat_key in ("CHA", "LUK"):
            bonus += 10
    return bonus


def resolve_check(
    stat_value: int,
    requirement: Optional[int] = None,
    luck: int = 3,
    check_mode: str = "off",
    status_bonus_pct: int = 0,
    **kwargs: Any,
) -> CheckResult:
    if requirement is None:
        requirement = kwargs.get("dc", 10)
    requirement = int(requirement)
    if check_mode == "always_success":
        return CheckResult(MAX_CHANCE, 50.0, "success", "Success", True, requirement=requirement)
    if check_mode == "always_fail":
        return CheckResult(MIN_CHANCE, 50.0, "fail", "Failure", False, requirement=requirement)
    if check_mode == "always_crit_success":
        return CheckResult(MAX_CHANCE, 99.0, "crit_success", "Critical Success", True, requirement=requirement)
    if check_mode == "always_crit_fail":
        return CheckResult(MIN_CHANCE, 1.0, "crit_fail", "Critical Failure", False, requirement=requirement)

    chance = success_chance(stat_value, requirement)
    bonus_pct = int(status_bonus_pct or 0)
    if bonus_pct:
        chance = max(MIN_CHANCE, min(MAX_CHANCE, chance + bonus_pct))
    crit_success_pct, crit_fail_pct = compute_effective_crit_slivers(chance, luck)

    roll = random.uniform(0, 100)

    if roll < crit_fail_pct:
        return CheckResult(chance, roll, "crit_fail", "Critical Failure", False, requirement=requirement)
    if roll > 100 - crit_success_pct:
        return CheckResult(chance, roll, "crit_success", "Critical Success", True, requirement=requirement)

    # Rescale the remaining middle band back to 0-100 so the flat crit
    # slivers don't skew the effective success rate away from `chance`.
    band = 100 - crit_fail_pct - crit_success_pct
    band = max(0.001, band)
    rescaled = (roll - crit_fail_pct) / band * 100

    if rescaled <= chance:
        return CheckResult(chance, roll, "success", "Success", True, requirement=requirement)
    return CheckResult(chance, roll, "fail", "Failure", False, requirement=requirement)


def is_check_success(check_obj, default_if_none: bool = True) -> bool:
    """Canonical evaluator for stat/skill check success across all engine structures.
    Safely handles CheckResult objects, dicts, and uppercase/lowercase tier strings.
    """
    if not check_obj:
        return default_if_none
    if hasattr(check_obj, "succeeded") and check_obj.succeeded is not None:
        return bool(check_obj.succeeded)
    if hasattr(check_obj, "is_success") and check_obj.is_success is not None:
        return bool(check_obj.is_success)
    if hasattr(check_obj, "success") and check_obj.success is not None:
        return bool(check_obj.success)
    if hasattr(check_obj, "tier") and check_obj.tier is not None:
        return str(check_obj.tier).lower() in ("success", "critical_success", "crit_success", "partial_success")
    if hasattr(check_obj, "result_tier") and check_obj.result_tier is not None:
        return str(check_obj.result_tier).lower() in ("success", "critical_success", "crit_success", "partial_success")
    if isinstance(check_obj, dict):
        if check_obj.get("succeeded") is not None:
            return bool(check_obj["succeeded"])
        if check_obj.get("is_success") is not None:
            return bool(check_obj["is_success"])
        if check_obj.get("success") is not None:
            return bool(check_obj["success"])
        tier_val = check_obj.get("tier") if check_obj.get("tier") is not None else check_obj.get("result_tier")
        if tier_val is not None:
            return str(tier_val).lower() in ("success", "critical_success", "crit_success", "partial_success")
    return default_if_none

