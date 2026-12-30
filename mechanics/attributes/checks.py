from __future__ import annotations

"""Pure Layer-2 difference-based skill check and opposed social target engine.

Belongs here: difference check curve, unified choice odds evaluation, opposed
social defending-stat / leverage calculations, and Fog-of-War edge hints.
Does not belong here: SQLite access, turn orchestration, or content imports.
"""

from typing import Any, Mapping, Sequence

from .constants import (
    BASE_STAT_VALUE,
    OPPOSED_CATEGORY_OFFSETS,
    OPPOSED_SOCIAL_MATCHUPS,
    STAT_COLUMN_MAP,
)

_HIGH_CRIT_MULTIPLIER: float = 2.0
_PYRRHIC_MIN_CHANCE: int = 25
_PYRRHIC_WINDOW_PCT: int = 15
_BLUFF_CATEGORIES: frozenset[str] = frozenset({"bluff", "lie", "dodge", "deceive"})


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        if isinstance(val, float):
            return int(round(val))
        return int(val)
    except (TypeError, ValueError):
        return int(default)


def _extract_actor_stat(actor: Mapping[str, Any] | None, stat_key: str, default: int = BASE_STAT_VALUE) -> int:
    if not isinstance(actor, Mapping):
        return int(default)
    norm = str(stat_key or "STR").strip().upper()
    if norm == "LUCK":
        norm = "LUK"
    col = STAT_COLUMN_MAP.get(norm, norm.lower())
    nested = actor.get("stats") if isinstance(actor.get("stats"), Mapping) else None
    for src in (actor, nested):
        if not isinstance(src, Mapping):
            continue
        for key in (col, norm, norm.lower()):
            val = src.get(key)
            if val is not None:
                try:
                    return int(val)
                except (TypeError, ValueError):
                    pass
    return int(default)


def _compute_crit_slivers(
    chance: int,
    luck: int = 3,
    *,
    check_mode: str = "off",
    allow_pyrrhic: bool = False,
    zero_crit_fail_at_50: bool = False,
) -> tuple[float, float]:
    """Pure Layer-2 equivalent of `skill_check.compute_effective_crit_slivers`."""
    eff_mode = "off" if (check_mode == "always_pyrrhic_success" and not allow_pyrrhic) else check_mode
    if eff_mode in ("always_success", "always_fail", "always_pyrrhic_success"):
        return 0.0, 0.0
    if eff_mode == "always_crit_success":
        return 100.0, 0.0
    if eff_mode == "always_crit_fail":
        return 0.0, 100.0

    chance_int = max(0, min(100, _safe_int(chance, 0)))
    luck_int = _safe_int(luck, 3)
    crit_success_pct = min(15.0, 3.0 + luck_int * 0.6)
    crit_fail_pct = max(0.5, 3.0 - luck_int * 0.4)

    if chance_int >= 90 or (zero_crit_fail_at_50 and chance_int >= 50):
        crit_fail_pct = 0.0
    if chance_int == 100:
        crit_success_pct = min(50.0, crit_success_pct * _HIGH_CRIT_MULTIPLIER)
    if chance_int <= 20:
        crit_success_pct = 0.0
    if chance_int <= 5:
        crit_fail_pct = min(50.0, crit_fail_pct * _HIGH_CRIT_MULTIPLIER)

    return float(crit_success_pct), float(crit_fail_pct)


def compute_difference_chance(
    eff_stat: int,
    requirement: int,
    *,
    check_mode: str = "off",
) -> int:
    """Compute integer success percentage `[10, 100]` using the difference curve.

    Formula: `clamp(10, 100, 60 + (eff_stat - requirement) * 8)`, returning `100`
    when `requirement <= 0` and respecting debug `check_mode` overrides.
    """
    if check_mode in ("always_success", "always_crit_success"):
        return 100
    if check_mode in ("always_fail", "always_crit_fail"):
        return 0
    req_int = _safe_int(requirement, 5)
    if req_int <= 0:
        return 100
    stat_int = _safe_int(eff_stat, BASE_STAT_VALUE)
    diff = stat_int - req_int
    return int(max(10, min(100, 60 + diff * 8)))


def compute_opposed_edge_hint(eff_player_stat: int, eff_target: int) -> str:
    """Map `(eff_player_stat - eff_target)` to a Fog-of-War qualitative edge enum."""
    diff = _safe_int(eff_player_stat, BASE_STAT_VALUE) - _safe_int(eff_target, BASE_STAT_VALUE)
    if diff >= 4:
        return "overwhelming_edge"
    if diff >= 2:
        return "clear_edge"
    if diff >= -1:
        return "even_match"
    if diff >= -4:
        return "uphill"
    return "formidable"


def compute_opposed_social_target(
    category: str,
    npc_stats: Mapping[str, Any],
    *,
    approach_stat: str = "CHA",
    raw_social_mod: int = 0,
    is_warm_flirt: bool = False,
) -> dict[str, Any]:
    """Compute an opposed NPC social target with category offset and `[-4, +4]` leverage clamp."""
    cat_low = str(category or "friendly").strip().lower()
    stat_up = str(approach_stat or "CHA").strip().upper()
    if stat_up == "LUCK":
        stat_up = "LUK"

    matchup = OPPOSED_SOCIAL_MATCHUPS.get(cat_low) or OPPOSED_SOCIAL_MATCHUPS.get(stat_up) or ("CHA", "PER")
    vals = [_extract_actor_stat(npc_stats, s, default=BASE_STAT_VALUE) for s in matchup]
    if cat_low in _BLUFF_CATEGORIES:
        npc_defending_stat = max(vals)
    elif len(vals) == 1:
        npc_defending_stat = vals[0]
    else:
        npc_defending_stat = int(round(sum(vals) / len(vals)))

    if cat_low in ("flirty", "flirt") and is_warm_flirt:
        category_offset = 0
    else:
        category_offset = int(OPPOSED_CATEGORY_OFFSETS.get(cat_low, 0))

    leverage_shift = max(-4, min(4, _safe_int(raw_social_mod, 0)))
    effective_target = max(1, min(14, int(npc_defending_stat) + category_offset + leverage_shift))
    return {
        "npc_defending_stat": int(npc_defending_stat),
        "category_offset": int(category_offset),
        "leverage_shift": int(leverage_shift),
        "effective_target": int(effective_target),
    }


_BINARY_SPECIALIZED_INTENTS = frozenset({
    "pickpocket",
    "gamble",
    "anomalous_site_action",
    "party_recruit",
    "hush_secret",
})
_COMBAT_BINARY_INTENTS = frozenset({
    "combat_attack",
    "combat_magic",
    "combat_tactic",
    "combat_flee",
    "combat_spell",
    "attack",
})
_HARD_INTIMACY_SUBS = frozenset({
    "confess_feelings",
    "propose_romance",
    "ask_consent",
    "force_consume",
    "covert_dose",
    "confession",
})


def is_choice_pyrrhic_eligible(
    choice: Mapping[str, Any],
    *,
    in_combat: bool = False,
    is_hit_chance: bool = False,
) -> bool:
    """Return True when a UI/preview choice is structurally eligible for a Pyrrhic band."""
    if in_combat or is_hit_chance or not isinstance(choice, Mapping):
        return False
    stat_key = str(choice.get("stat") or "").strip().upper()
    if stat_key in ("", "NONE", "FREE", "ITEM"):
        return False
    if choice.get("site_action") or choice.get("is_combat_spell"):
        return False
    if choice.get("spell_id") and str(choice.get("action_category") or "").strip().lower() in ("magic", "spell", "combat"):
        return False
    intent = str(choice.get("intent") or "").strip().lower()
    sub_intent = str(choice.get("sub_intent") or "").strip().lower()
    act_cat = str(choice.get("action_category") or "").strip().lower()
    if intent in _BINARY_SPECIALIZED_INTENTS or sub_intent in _BINARY_SPECIALIZED_INTENTS or act_cat in _BINARY_SPECIALIZED_INTENTS:
        return False
    if intent in _COMBAT_BINARY_INTENTS or sub_intent in _COMBAT_BINARY_INTENTS or act_cat in _COMBAT_BINARY_INTENTS:
        return False
    if sub_intent in _HARD_INTIMACY_SUBS or intent in ("romantic_confession", "intimate_act") or act_cat in ("romantic_confession", "intimate_act"):
        return False
    if choice.get("_accept_active_bid") or choice.get("accept_active_bid"):
        return False
    return True


def evaluate_choice_odds(
    char: Mapping[str, Any],
    choice: Mapping[str, Any],
    *,
    effective_stats: Mapping[str, int] | None = None,
    bonus_entries: Sequence[Mapping[str, Any]] = (),
    status_bonus_pct: int = 0,
    edge_extra: int = 0,
    stealth_pct: int | None = None,
    check_mode: str = "off",
    luck_override: int | None = None,
    edge_hint: str | None = None,
    zero_crit_fail_at_50: bool = False,
    allow_pyrrhic: bool = False,
) -> dict[str, Any]:
    """Evaluate canonical choice check odds, crit slivers, and breakdown metadata."""
    raw_stat = str(choice.get("stat") or "STR").strip().upper()
    stat_key = "LUK" if raw_stat == "LUCK" else raw_stat
    req_raw = choice.get("requirement", 5)
    requirement = _safe_int(req_raw, 5) if req_raw is not None else 5

    raw_hit = choice.get("hit_chance")
    hit_override: int | None = None
    if raw_hit is not None:
        try:
            hit_override = max(0, min(100, int(round(float(raw_hit)))))
        except (TypeError, ValueError):
            hit_override = None

    is_hit_chance = hit_override is not None
    is_stealth = (stealth_pct is not None) and not is_hit_chance
    eff_stat_key = "AGI" if is_stealth else stat_key

    base_stat = _extract_actor_stat(char, eff_stat_key, default=BASE_STAT_VALUE)
    bonuses_list: list[dict[str, Any]] = [dict(b) for b in bonus_entries if isinstance(b, Mapping)]

    if isinstance(effective_stats, Mapping) and (
        eff_stat_key in effective_stats or STAT_COLUMN_MAP.get(eff_stat_key, "") in effective_stats
    ):
        eff_stat_pre = _extract_actor_stat(effective_stats, eff_stat_key, default=base_stat)
    else:
        bonus_sum = sum(_safe_int(b.get("delta"), 0) for b in bonuses_list)
        eff_stat_pre = base_stat + bonus_sum

    edge_val = _safe_int(edge_extra, 0)
    if edge_val != 0:
        bonuses_list.append({"source": "attribute_edge", "delta": edge_val})
    effective_stat = max(1, eff_stat_pre + edge_val)

    eff_mode = "off" if (check_mode == "always_pyrrhic_success" and not allow_pyrrhic) else check_mode

    if eff_mode in ("always_success", "always_crit_success"):
        chance = 100
    elif eff_mode in ("always_fail", "always_crit_fail"):
        chance = 0
    elif is_hit_chance:
        chance = int(hit_override if hit_override is not None else 100)
    elif is_stealth:
        chance = max(0, min(100, _safe_int(stealth_pct, 0)))
    else:
        chance = compute_difference_chance(effective_stat, requirement, check_mode=eff_mode)
        sb_pct = _safe_int(status_bonus_pct, 0)
        if sb_pct != 0 and requirement > 0:
            chance = max(0, min(100, chance + sb_pct))

    if luck_override is not None:
        eff_luck = max(1, _safe_int(luck_override, 1))
    elif isinstance(effective_stats, Mapping) and ("LUK" in effective_stats or "luk" in effective_stats):
        eff_luck = max(1, _extract_actor_stat(effective_stats, "LUK", default=1))
    else:
        eff_luck = max(1, _extract_actor_stat(char, "LUK", default=1))

    crit_success_pct, crit_fail_pct = _compute_crit_slivers(
        chance,
        eff_luck,
        check_mode=eff_mode,
        allow_pyrrhic=allow_pyrrhic,
        zero_crit_fail_at_50=bool(zero_crit_fail_at_50),
    )
    if eff_mode == "always_pyrrhic_success":
        pyrrhic_pct = 100.0
    elif eff_mode in ("always_success", "always_crit_success", "always_fail", "always_crit_fail"):
        pyrrhic_pct = 0.0
    elif allow_pyrrhic and _PYRRHIC_MIN_CHANCE <= chance < 100:
        pyrrhic_span = min(_PYRRHIC_WINDOW_PCT, 100 - chance)
        band = max(0.0, 100.0 - crit_success_pct - crit_fail_pct)
        pyrrhic_pct = band * (pyrrhic_span / 100.0)
    else:
        pyrrhic_pct = 0.0
    resolved_hint = edge_hint if edge_hint is not None else compute_opposed_edge_hint(effective_stat, requirement)

    return {
        "stat": eff_stat_key,
        "base_stat": int(base_stat),
        "effective_stat": int(effective_stat),
        "requirement": int(requirement),
        "chance": int(chance),
        "bonuses": bonuses_list,
        "crit_success_pct": round(float(crit_success_pct), 1),
        "crit_fail_pct": round(float(crit_fail_pct), 1),
        "pyrrhic_pct": round(float(pyrrhic_pct), 1),
        "is_stealth": bool(is_stealth),
        "stealth_pct": int(stealth_pct) if is_stealth and stealth_pct is not None else None,
        "is_hit_chance": bool(is_hit_chance),
        "edge_hint": resolved_hint,
    }
