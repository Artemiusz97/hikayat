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
from mechanics.attributes.checks import compute_difference_chance
from mechanics.narrative.scene.outcome_resolver import compute_hazard_damage

MIN_CHANCE = 0
MAX_CHANCE = 100
PYRRHIC_MIN_CHANCE = 25
PYRRHIC_WINDOW_PCT = 15
HIGH_CRIT_MULTIPLIER = 2.0
_VALID_CHECK_STATS = frozenset({"STR", "PER", "END", "CHA", "INT", "AGI", "LUK"})


def _coerce_check_mode(check_mode: str, *, allow_pyrrhic: bool = False) -> str:
    """Coerce `always_pyrrhic_success` to `off` unless Pyrrhic outcomes are opted in."""
    if check_mode == "always_pyrrhic_success" and not allow_pyrrhic:
        return "off"
    return check_mode


def success_chance(stat_value: int, requirement: int, check_mode: str = "off") -> int:
    """Return an integer percent chance of success, clamped to [0, 100]."""
    return compute_difference_chance(stat_value, requirement, check_mode=check_mode)


@dataclass
class CheckResult:
    chance: int          # the success % that was used
    roll: float          # internal roll, 0-100 (for debugging/logging only)
    tier: str            # crit_fail | fail | partial_success | success | crit_success
    tier_label: str
    succeeded: bool
    requirement: int = 10 # the DC that was checked against
    softened_by_luck: bool = False
    pyrrhic_eligible: bool = False


def calculate_hazard_damage(requirement: int, tier: str, max_hp: int) -> int:
    """Deterministically calculate non-combat hazard or trap damage via outcome_resolver."""
    return compute_hazard_damage(requirement, tier, max_hp)


def compute_effective_crit_slivers(
    chance: int,
    luck: int = 3,
    check_mode: str = "off",
    *,
    allow_pyrrhic: bool = False,
    zero_crit_fail_at_50: bool = False,
) -> tuple[float, float]:
    """Deterministically compute (crit_success_pct, crit_fail_pct) using Luck + threshold rules."""
    eff_mode = _coerce_check_mode(check_mode, allow_pyrrhic=allow_pyrrhic)
    if eff_mode in ("always_success", "always_fail", "always_pyrrhic_success"):
        return 0.0, 0.0
    if eff_mode == "always_crit_success":
        return 100.0, 0.0
    if eff_mode == "always_crit_fail":
        return 0.0, 100.0

    chance_int = max(MIN_CHANCE, min(MAX_CHANCE, int(round(chance))))
    luck_int = int(luck) if luck is not None else 3
    crit_success_pct, crit_fail_pct = crit_chances(luck_int)

    # Threshold rules for critical failure / success chances:
    # 1. Success rate >= 90% (or >= 50% with LUK 11 Fate-Touched): Impossible to get critical failure.
    if chance_int >= 90 or (zero_crit_fail_at_50 and chance_int >= 50):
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


def classify_middle_band_roll(
    rescaled: float,
    chance: int,
    *,
    allow_pyrrhic: bool = False,
) -> tuple[str, str, bool]:
    """Classify a rescaled [0, 100] middle-band roll into (tier, tier_label, succeeded)."""
    chance_int = max(MIN_CHANCE, min(MAX_CHANCE, int(round(chance))))
    if rescaled <= chance_int:
        return "success", "Success", True
    if allow_pyrrhic and chance_int >= PYRRHIC_MIN_CHANCE:
        pyrrhic_span = min(PYRRHIC_WINDOW_PCT, MAX_CHANCE - chance_int)
        if pyrrhic_span > 0 and rescaled <= chance_int + pyrrhic_span:
            return "partial_success", "Pyrrhic Success", True
    return "fail", "Failure", False


def compute_effective_outcome_bands(
    chance: int,
    luck: int = 3,
    check_mode: str = "off",
    *,
    allow_pyrrhic: bool = False,
    zero_crit_fail_at_50: bool = False,
) -> dict[str, float]:
    """Compute effective 5-tier outcome probability percentages summing to 100.0 plus raw pyrrhic_span."""
    eff_mode = _coerce_check_mode(check_mode, allow_pyrrhic=allow_pyrrhic)
    if eff_mode == "always_success":
        return {
            "crit_fail_pct": 0.0,
            "fail_pct": 0.0,
            "pyrrhic_pct": 0.0,
            "success_pct": 100.0,
            "crit_success_pct": 0.0,
            "pyrrhic_span": 0.0,
        }
    if eff_mode == "always_fail":
        return {
            "crit_fail_pct": 0.0,
            "fail_pct": 100.0,
            "pyrrhic_pct": 0.0,
            "success_pct": 0.0,
            "crit_success_pct": 0.0,
            "pyrrhic_span": 0.0,
        }
    if eff_mode == "always_crit_success":
        return {
            "crit_fail_pct": 0.0,
            "fail_pct": 0.0,
            "pyrrhic_pct": 0.0,
            "success_pct": 0.0,
            "crit_success_pct": 100.0,
            "pyrrhic_span": 0.0,
        }
    if eff_mode == "always_crit_fail":
        return {
            "crit_fail_pct": 100.0,
            "fail_pct": 0.0,
            "pyrrhic_pct": 0.0,
            "success_pct": 0.0,
            "crit_success_pct": 0.0,
            "pyrrhic_span": 0.0,
        }
    if eff_mode == "always_pyrrhic_success":
        return {
            "crit_fail_pct": 0.0,
            "fail_pct": 0.0,
            "pyrrhic_pct": 100.0,
            "success_pct": 0.0,
            "crit_success_pct": 0.0,
            "pyrrhic_span": 100.0,
        }

    chance_int = max(MIN_CHANCE, min(MAX_CHANCE, int(round(chance))))
    crit_success_pct, crit_fail_pct = compute_effective_crit_slivers(
        chance_int,
        luck,
        eff_mode,
        allow_pyrrhic=allow_pyrrhic,
        zero_crit_fail_at_50=zero_crit_fail_at_50,
    )
    band = max(0.0, 100.0 - crit_fail_pct - crit_success_pct)
    pyrrhic_span = (
        float(min(PYRRHIC_WINDOW_PCT, MAX_CHANCE - chance_int))
        if (allow_pyrrhic and chance_int >= PYRRHIC_MIN_CHANCE)
        else 0.0
    )
    success_pct = band * (chance_int / 100.0)
    if pyrrhic_span <= 0.0:
        pyrrhic_pct = 0.0
        if chance_int >= MAX_CHANCE:
            success_pct = band
            fail_pct = 0.0
        else:
            fail_pct = max(0.0, band - success_pct)
    elif chance_int + pyrrhic_span >= MAX_CHANCE:
        pyrrhic_pct = max(0.0, band - success_pct)
        fail_pct = 0.0
    else:
        pyrrhic_pct = band * (pyrrhic_span / 100.0)
        fail_pct = max(0.0, band - success_pct - pyrrhic_pct)

    return {
        "crit_fail_pct": float(crit_fail_pct),
        "fail_pct": float(fail_pct),
        "pyrrhic_pct": float(pyrrhic_pct),
        "success_pct": float(success_pct),
        "crit_success_pct": float(crit_success_pct),
        "pyrrhic_span": float(pyrrhic_span),
    }


def compute_crit_odds(
    chance: int,
    luck: int = 3,
    check_mode: str = "off",
    *,
    allow_pyrrhic: bool = False,
    zero_crit_fail_at_50: bool = False,
) -> tuple[float, float]:
    """Compatibility alias delegating to compute_effective_crit_slivers()."""
    return compute_effective_crit_slivers(
        chance,
        luck,
        check_mode=check_mode,
        allow_pyrrhic=allow_pyrrhic,
        zero_crit_fail_at_50=zero_crit_fail_at_50,
    )


def _study_fatigue_penalty_with_gear(equipped_items: Sequence[Any] | None) -> int:
    """Return softened Study Fatigue penalty (-6 for Q1-Q2, -5 for Q3-Q4) when a study_focus item is equipped."""
    if not equipped_items:
        return -10
    from mechanics.items.envelope import extract_item_envelope

    if isinstance(equipped_items, Mapping):
        items_iter: Sequence[Any] = (
            (equipped_items,)
            if ("slot" in equipped_items or "item_type" in equipped_items)
            else list(equipped_items.values())
        )
    else:
        items_iter = equipped_items

    best_penalty = -10
    for item in items_iter:
        if not isinstance(item, Mapping):
            continue
        if ("equipped" in item or "is_equipped" in item) and not (item.get("equipped") or item.get("is_equipped")):
            continue
        meta = item.get("metadata")
        if not isinstance(meta, Mapping) or not meta:
            meta = extract_item_envelope(item, merge_effect_and_metadata=True) if item.get("effect") else item
        raw_utags = (meta.get("utility_tags") if isinstance(meta, Mapping) else None) or item.get("utility_tags") or ()
        if isinstance(raw_utags, str):
            utags = {raw_utags.strip().lower()}
        elif isinstance(raw_utags, Sequence) and not isinstance(raw_utags, (bytes, str)):
            utags = {str(t or "").strip().lower() for t in raw_utags}
        else:
            utags = set()
        if "study_focus" not in utags:
            continue

        q_raw = str(
            (meta.get("quality_tier") if isinstance(meta, Mapping) else None)
            or item.get("quality_tier")
            or ""
        ).strip().lower()
        if not q_raw:
            raw_tier = (meta.get("tier") if isinstance(meta, Mapping) else None) or item.get("tier")
            if raw_tier in (1, "1"):
                q_raw = "masterwork"
            elif raw_tier in (2, "2"):
                q_raw = "fine"
            else:
                q_raw = "standard"

        softened = -5 if q_raw in ("fine", "masterwork", "high_quality") else -6
        if softened > best_penalty:
            best_penalty = softened
    return min(-1, best_penalty)


OVER_CAPACITY_AGI_CHECK_PENALTY_PCT: int = -10


def get_status_check_bonus_pct(
    status_effects: Sequence[Any],
    stat_name: str,
    *,
    equipped_items: Sequence[Any] | None = None,
    end_study_fatigue_cap: int | None = None,
    is_over_capacity: bool = False,
) -> int:
    """Returns percentage skill-check shift from classroom status effects and over-capacity encumbrance for ``stat_name``.

    - Over Carry Capacity: ``-10`` on ``AGI``
    - ``Study Fatigue``: ``-10`` on ``PER`` / ``CHA`` (softened to ``-6`` Q1-Q2 or ``-5`` Q3-Q4
      with ``study_focus`` gear, taking best-of ``max(gear_pen, end_pen)`` with END 4/7 caps)
    - ``Mental Burnout``: ``-15`` on all Core Attribute stats
    - ``Refreshed Mind``: ``+10`` on ``CHA`` / ``LUK``
    """
    stat_key = str(stat_name or "").strip().upper()
    if stat_key == "LUCK":
        stat_key = "LUK"
    if stat_key not in _VALID_CHECK_STATS:
        return 0
    bonus = OVER_CAPACITY_AGI_CHECK_PENALTY_PCT if (is_over_capacity and stat_key == "AGI") else 0
    if not status_effects:
        return bonus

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
    elif status_effects:
        entries = status_effects
    else:
        entries = ()

    seen: set[str] = set()
    study_fatigue_pen: int | None = None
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
            if study_fatigue_pen is None:
                gear_pen = _study_fatigue_penalty_with_gear(equipped_items)
                if end_study_fatigue_cap is not None:
                    end_pen = min(0, int(end_study_fatigue_cap))
                    study_fatigue_pen = max(gear_pen, end_pen)
                else:
                    study_fatigue_pen = gear_pen
            bonus += study_fatigue_pen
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
    *,
    allow_pyrrhic: bool = False,
    zero_crit_fail_at_50: bool = False,
    crit_fail_soften_chance: float = 0.0,
    **kwargs: Any,
) -> CheckResult:
    if requirement is None:
        requirement = kwargs.get("dc", 10)
    requirement = int(requirement)
    eff_mode = _coerce_check_mode(check_mode, allow_pyrrhic=allow_pyrrhic)
    if eff_mode == "always_success":
        return CheckResult(MAX_CHANCE, 50.0, "success", "Success", True, requirement=requirement)
    if eff_mode == "always_fail":
        return CheckResult(MIN_CHANCE, 50.0, "fail", "Failure", False, requirement=requirement)
    if eff_mode == "always_crit_success":
        return CheckResult(MAX_CHANCE, 99.0, "crit_success", "Critical Success", True, requirement=requirement)
    if eff_mode == "always_crit_fail":
        return CheckResult(MIN_CHANCE, 1.0, "crit_fail", "Critical Failure", False, requirement=requirement)

    chance = success_chance(stat_value, requirement)
    bonus_pct = int(status_bonus_pct or 0)
    if bonus_pct:
        chance = max(MIN_CHANCE, min(MAX_CHANCE, chance + bonus_pct))
    if eff_mode == "always_pyrrhic_success":
        return CheckResult(
            chance,
            50.0,
            "partial_success",
            "Pyrrhic Success",
            True,
            requirement=requirement,
            pyrrhic_eligible=True,
        )

    pyrrhic_eligible = bool(allow_pyrrhic and chance >= PYRRHIC_MIN_CHANCE and chance < MAX_CHANCE)
    crit_success_pct, crit_fail_pct = compute_effective_crit_slivers(
        chance,
        luck,
        eff_mode,
        allow_pyrrhic=allow_pyrrhic,
        zero_crit_fail_at_50=bool(zero_crit_fail_at_50),
    )

    roll = random.uniform(0, 100)

    if roll < crit_fail_pct:
        soften_ch = max(0.0, min(1.0, float(crit_fail_soften_chance or 0.0)))
        if soften_ch > 0.0 and random.random() < soften_ch:
            return CheckResult(
                chance,
                roll,
                "fail",
                "Failure",
                False,
                requirement=requirement,
                softened_by_luck=True,
                pyrrhic_eligible=pyrrhic_eligible,
            )
        return CheckResult(
            chance,
            roll,
            "crit_fail",
            "Critical Failure",
            False,
            requirement=requirement,
            pyrrhic_eligible=pyrrhic_eligible,
        )
    if roll > 100 - crit_success_pct:
        return CheckResult(
            chance,
            roll,
            "crit_success",
            "Critical Success",
            True,
            requirement=requirement,
            pyrrhic_eligible=pyrrhic_eligible,
        )

    # Rescale the remaining middle band back to 0-100 so the flat crit
    # slivers don't skew the effective success rate away from `chance`.
    band = 100 - crit_fail_pct - crit_success_pct
    band = max(0.001, band)
    rescaled = (roll - crit_fail_pct) / band * 100

    tier, tier_label, succeeded = classify_middle_band_roll(
        rescaled,
        chance,
        allow_pyrrhic=allow_pyrrhic,
    )
    return CheckResult(
        chance,
        roll,
        tier,
        tier_label,
        succeeded,
        requirement=requirement,
        pyrrhic_eligible=pyrrhic_eligible,
    )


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

