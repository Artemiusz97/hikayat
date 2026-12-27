"""Shared pure age-weighted partner & ex-partner demographic roller.

Belongs here: deterministic life-stage gap distributions modulated by openness,
canonical personality traits, intimate dynamic, and partner context (with a strict
non-`child` floor). Does not belong here: SQLite queries (`db/`), turn orchestration
(`game_engine/`), or delivery adapters (`api/`).
"""
from __future__ import annotations

from typing import Any, Optional, Sequence

from content.namegen.person_generator import generate_role_for_age_group
from mechanics.characters.rosters.roster_tags import (
    AGE_GROUP_ADULT,
    AGE_GROUP_CHILD,
    AGE_GROUP_ELDER,
    AGE_GROUP_MIDDLE_AGED,
    AGE_GROUP_TEEN,
    AGE_GROUP_YOUNG_ADULT,
    normalize_age_group,
)

ADULT_PARTNER_LADDER: tuple[str, ...] = (
    AGE_GROUP_TEEN,
    AGE_GROUP_YOUNG_ADULT,
    AGE_GROUP_ADULT,
    AGE_GROUP_MIDDLE_AGED,
    AGE_GROUP_ELDER,
)

_CONSERVATIVE_TRAITS: frozenset[str] = frozenset({
    "reserved", "guarded", "hesitant", "anxious", "honorable", "diligent", "devoted",
})
_BOLD_TRAITS: frozenset[str] = frozenset({
    "ambitious", "outgoing", "competitive", "playful", "eccentric",
})
_UNINHIBITED_TRAITS: frozenset[str] = frozenset({
    "flirtatious", "delinquent", "mischievous", "cynical",
})
_OLDER_TILT_TRAITS: frozenset[str] = frozenset({
    "ambitious", "flirtatious", "delinquent", "devoted", "anxious", "hesitant",
})
_YOUNGER_TILT_TRAITS: frozenset[str] = frozenset({
    "protective", "commanding", "proud", "warm", "gentle",
})


def _norm_openness_tier(raw: Any) -> str:
    low = str(raw or "moderate").strip().lower()
    if any(k in low for k in ("shameless", "lewd")):
        return "shameless"
    if any(k in low for k in ("bold", "uninhibited")):
        return "bold"
    if any(k in low for k in ("prude", "modest", "chaste")):
        return "prude"
    return "moderate"


def _norm_traits(traits: Sequence[Any] | str | None) -> set[str]:
    if not traits:
        return set()
    items = [t.strip() for t in traits.split(",")] if isinstance(traits, str) else list(traits)
    out: set[str] = set()
    for it in items:
        raw = it.get("name") if isinstance(it, dict) else it
        val = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
        if val:
            out.add(val)
    return out


def _delta_distribution(open_tier: str, trait_set: set[str], partner_context: str) -> tuple[int, int, int, int]:
    """Returns `(w0, w1, w2, w3)` summing to 100 for absolute tier distance `|Δ|`."""
    if open_tier == "shameless" or (trait_set & _UNINHIBITED_TRAITS):
        w0, w1, w2, w3 = 38, 36, 20, 6
    elif open_tier == "bold" or (trait_set & _BOLD_TRAITS):
        w0, w1, w2, w3 = 55, 33, 10, 2
    elif open_tier == "prude" or (trait_set & _CONSERVATIVE_TRAITS):
        w0, w1, w2, w3 = 88, 11, 1, 0
    else:
        w0, w1, w2, w3 = 72, 23, 4, 1

    ctx_low = str(partner_context or "ex_partner").strip().lower()
    if ctx_low in ("casual_hookup", "fwb", "secret_affair"):
        shift = min(10, max(0, w0 - 15))
        w0 -= shift
        w1 += shift // 2
        w2 += shift - (shift // 2)
    return (w0, w1, w2, w3)


def _roll_older_probability(
    subject_idx: int,
    open_tier: str,
    trait_set: set[str],
    intimate_dynamic: str,
) -> int:
    """Probability (0..100) that a cross-bracket roll goes older (`+Δ`) instead of younger (`-Δ`)."""
    if subject_idx <= 0:
        return 100
    if subject_idx >= len(ADULT_PARTNER_LADDER) - 1:
        return 0

    prob = 50
    dyn = str(intimate_dynamic or "").strip().lower()
    if trait_set & _OLDER_TILT_TRAITS:
        prob += 18
    if any(k in dyn for k in ("submissive", "bratty", "yielding", "eager")):
        prob += 18
    if open_tier in ("bold", "shameless") and subject_idx <= 1:
        prob += 12

    if trait_set & _YOUNGER_TILT_TRAITS:
        prob -= 18
    if any(k in dyn for k in ("dominant", "assertive", "commanding", "top")):
        prob -= 18

    return max(10, min(90, prob))


def _resolve_marital_status(
    subject_age_group: str,
    partner_context: str,
    h_int: int,
) -> tuple[str, str]:
    ctx_low = str(partner_context or "ex_partner").strip().lower()
    if ctx_low != "current_partner":
        return ("dating", "Past Romantic Partner")
    roll = ((h_int // 23) + 17) % 100
    if subject_age_group in (AGE_GROUP_TEEN, AGE_GROUP_YOUNG_ADULT):
        return ("dating", "Dating / Partner")
    if subject_age_group == AGE_GROUP_ADULT:
        if roll < 20:
            return ("married", "Spouse / Married")
        return ("dating", "Dating / Partner")
    # middle_aged / elder
    if roll < 70:
        return ("married", "Spouse / Married")
    return ("dating", "Dating / Partner")


def roll_partner_demographic_and_role(
    subject_age_group: str,
    *,
    openness: str = "moderate",
    traits: Sequence[Any] | str = (),
    intimate_dynamic: str = "",
    partner_context: str = "ex_partner",
    scenario: str = "fantasy",
    hash_val: int = 0,
) -> Optional[dict[str, str]]:
    """Deterministically rolls partner `age_group`, age-appropriate `role`, and marital label.

    Returns `None` when `subject_age_group` is `'child'` (never rolls a partner for a child
    and never rolls `'child'` as a partner).
    """
    norm_sub = normalize_age_group(subject_age_group)
    if norm_sub == AGE_GROUP_CHILD:
        return None
    if norm_sub not in ADULT_PARTNER_LADDER:
        norm_sub = AGE_GROUP_YOUNG_ADULT

    h_int = abs(int(hash_val or 0))
    open_tier = _norm_openness_tier(openness)
    trait_set = _norm_traits(traits)
    sub_idx = ADULT_PARTNER_LADDER.index(norm_sub)

    w0, w1, w2, _w3 = _delta_distribution(open_tier, trait_set, partner_context)
    dist_roll = (h_int * 31 + 17) % 100
    if dist_roll < w0:
        abs_delta = 0
    elif dist_roll < w0 + w1:
        abs_delta = 1
    elif dist_roll < w0 + w1 + w2:
        abs_delta = 2
    else:
        abs_delta = 3

    if abs_delta == 0:
        partner_idx = sub_idx
    else:
        older_prob = _roll_older_probability(sub_idx, open_tier, trait_set, intimate_dynamic)
        dir_roll = (h_int * 47 + 29) % 100
        go_older = dir_roll < older_prob
        cand_idx = sub_idx + abs_delta if go_older else sub_idx - abs_delta
        if cand_idx < 0:
            cand_idx = min(len(ADULT_PARTNER_LADDER) - 1, sub_idx + abs_delta)
        elif cand_idx >= len(ADULT_PARTNER_LADDER):
            cand_idx = max(0, sub_idx - abs_delta)
        partner_idx = max(0, min(len(ADULT_PARTNER_LADDER) - 1, cand_idx))

    partner_age_group = ADULT_PARTNER_LADDER[partner_idx]
    role = generate_role_for_age_group(scenario=scenario, age_group=partner_age_group, hash_val=h_int)
    marital_tie_type, relationship_label = _resolve_marital_status(norm_sub, partner_context, h_int)

    return {
        "age_group": partner_age_group,
        "role": role,
        "marital_tie_type": marital_tie_type,
        "relationship_label": relationship_label,
    }
