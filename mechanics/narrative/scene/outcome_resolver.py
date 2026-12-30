"""Layer-2 deterministic Turn Outcome & Scene Friction Resolver.

Classifies non-combat check outcomes across domains (stealth, social,
exploration, physical hazard, spell strain, quest beat), computes unified
hazard/MP/time/social/stealth costs, tracks per-location Scene Friction
(Strike 1 warning -> Strike 2 pressure -> Strike 3 scene breach), and
emits zero-digit qualitative directives for Z3 prompt reminders.

Pure Layer 2: stdlib + ``typing`` + ``dataclasses`` only.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Literal, Mapping, Sequence

OutcomeDomain = Literal[
    "stealth",
    "social",
    "exploration",
    "physical_hazard",
    "spell_strain",
    "quest_beat",
    "none",
]
FrictionEvent = Literal["none", "reset", "warning", "pressure", "scene_breach"]

_MAX_TICKED_LOCATIONS = 5

_PHYSICAL_PRIMARY_STATS = frozenset({"STR", "AGI", "END"})
_PHYSICAL_SECONDARY_STATS = frozenset({"PER", "INT", "LUK"})
_HAZARD_KEYWORD_RE = re.compile(
    r"\b(?:traps?|hazards?|ambush(?:es)?|defuse|disarm|dodge|evade|parry)\b",
    re.IGNORECASE,
)

_STEALTH_INTENTS = frozenset({
    "stealth",
    "stealth_covert",
    "sneak",
    "hide",
    "infiltrate",
    "pickpocket",
    "lockpick",
})
_SOCIAL_INTENTS = frozenset({
    "social",
    "persuasion",
    "persuade",
    "intimidate",
    "intimidation",
    "deception",
    "bluff",
    "charm",
    "flirt",
    "confession",
    "confess",
    "disclosure",
    "disclose",
    "disclosure_inquiry",
    "romantic_confession",
    "negotiation",
    "negotiate",
    "diplomacy",
    "dialogue",
    "social_invite",
})
_QUEST_BEAT_INTENTS = frozenset({
    "quest_beat",
    "quest",
    "anomalous_site_action",
})

# Worst non-free tier ranking: crit_fail > fail > partial_success > success > crit_success > free
_TIER_RANK: dict[str, int] = {
    "free": 0,
    "crit_success": 1,
    "success": 2,
    "partial_success": 3,
    "fail": 4,
    "crit_fail": 5,
}
_COST_TIERS = frozenset({"partial_success", "fail", "crit_fail"})
_DOMAIN_PRIORITY: dict[OutcomeDomain, int] = {
    "none": 0,
    "exploration": 1,
    "quest_beat": 2,
    "social": 3,
    "stealth": 4,
    "spell_strain": 5,
    "physical_hazard": 6,
}

_HAZARD_BASE_PCT: dict[str, float] = {
    "partial_success": 0.025,
    "fail": 0.05,
    "crit_fail": 0.10,
}
_HAZARD_BOUNDS: dict[str, tuple[int, int]] = {
    "partial_success": (1, 8),
    "fail": (1, 25),
    "crit_fail": (2, 35),
}


@dataclass(frozen=True)
class SceneFrictionState:
    """Rolling per-location scene friction state persisted across turns."""

    location_key: str = ""
    count: int = 0
    last_trigger_turn: int = 0
    threat_clock_ticked_locations: tuple[str, ...] = ()


@dataclass(frozen=True)
class OutcomeResolution:
    """Deterministic non-combat outcome cost and scene friction resolution."""

    primary_tier: str
    domain: OutcomeDomain
    is_pyrrhic: bool
    is_softened_by_luck: bool
    hazard_damage: int
    hazard_damage_by_user: dict[int, int]
    mp_penalty: int
    mp_penalty_by_user: dict[int, int]
    time_penalty_minutes: int
    stealth_alert_delta: int
    social_composure_delta: int
    social_affinity_delta: int
    preserves_quest_approach: bool
    friction_before: int
    friction_after: int
    friction_event: FrictionEvent
    should_tick_threat_clock: bool
    next_friction_state: SceneFrictionState
    cost_summary_tag: str
    compact_directive: str


def _read_attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return default
    try:
        return int(val)
    except (TypeError, ValueError, OverflowError):
        return default


def _normalize_tier_value(raw_tier: str, raw_label: str = "", succeeded: Any = None) -> str:
    for candidate in (raw_tier, raw_label):
        cleaned = str(candidate or "").strip().lower().replace("-", "_").replace(" ", "_")
        if not cleaned:
            continue
        if cleaned in ("crit_success", "critical_success"):
            return "crit_success"
        if cleaned in ("crit_fail", "critical_failure", "critical_fail"):
            return "crit_fail"
        if cleaned in ("fail", "failure"):
            return "fail"
        if cleaned in ("partial_success", "pyrrhic_success", "mixed_success"):
            return "partial_success"
        if cleaned == "success":
            return "success"
        if cleaned == "free":
            return "free"
    if succeeded is False:
        return "fail"
    if succeeded is True:
        return "success"
    return "free"


def is_physical_hazard_action(
    stat: str,
    action_label: str = "",
    *,
    is_combat_capable: bool = True,
    is_social_or_non_physical: bool = False,
    intent: str = "",
) -> bool:
    """Return True when a check represents a physical hazard capable of inflicting HP loss."""
    if not is_combat_capable or is_social_or_non_physical:
        return False
    if str(intent or "").strip().lower() == "anomalous_site_action":
        return False
    stat_upper = str(stat or "").strip().upper()
    if stat_upper in _PHYSICAL_PRIMARY_STATS:
        return True
    if stat_upper in _PHYSICAL_SECONDARY_STATS:
        return bool(_HAZARD_KEYWORD_RE.search(str(action_label or "")))
    return False


def compute_hazard_damage(
    requirement: int,
    tier: str,
    max_hp: int,
    *,
    current_hp: int | None = None,
    is_combat_capable: bool = True,
    is_social_or_non_physical: bool = False,
    hazard_res_pct: float = 0.0,
) -> int:
    """Compute deterministic non-combat hazard HP loss with Pyrrhic non-lethal floor."""
    if not is_combat_capable or is_social_or_non_physical:
        return 0
    norm_tier = _normalize_tier_value(tier)
    base_pct = _HAZARD_BASE_PCT.get(norm_tier)
    if base_pct is None:
        return 0

    eff_req = max(1, _safe_int(requirement, 10))
    eff_max_hp = max(1, _safe_int(max_hp, 100))
    dc_mult = max(0.85, min(1.25, 0.75 + 0.04 * eff_req))
    low, high = _HAZARD_BOUNDS[norm_tier]
    dmg = max(low, min(high, round(eff_max_hp * base_pct * dc_mult)))
    if dmg > 0:
        eff_res = max(0.0, min(0.75, float(hazard_res_pct or 0.0)))
        if eff_res > 0.0:
            dmg = max(1, int(round(dmg * (1.0 - eff_res))))

    if norm_tier == "partial_success" and current_hp is not None:
        dmg = min(dmg, max(0, _safe_int(current_hp, 0) - 1))
    return max(0, int(dmg))


def _dedupe_recent_locations(locations: Sequence[Any], legacy_loc: str = "") -> tuple[str, ...]:
    ordered: list[str] = []
    seen: set[str] = set()
    for item in locations:
        loc = str(item or "").strip()
        if not loc or loc in seen:
            continue
        seen.add(loc)
        ordered.append(loc)
    if legacy_loc and legacy_loc not in seen:
        ordered.append(legacy_loc)
    return tuple(ordered[-_MAX_TICKED_LOCATIONS:])


def normalize_scene_friction_state(
    raw: Mapping[str, Any] | SceneFrictionState | None,
    *,
    location_key: str = "",
) -> SceneFrictionState:
    """Normalize dict/dataclass/legacy scene friction state and reset count on room change."""
    target_loc = str(location_key or "").strip()
    if raw is None:
        return SceneFrictionState(location_key=target_loc)

    old_loc = str(_read_attr_or_key(raw, "location_key", "") or "").strip()
    raw_count = max(0, _safe_int(_read_attr_or_key(raw, "count", 0), 0))
    raw_turn = max(0, _safe_int(_read_attr_or_key(raw, "last_trigger_turn", 0), 0))
    raw_ticked = _read_attr_or_key(raw, "threat_clock_ticked_locations", ())
    if isinstance(raw_ticked, (str, bytes)) or not isinstance(raw_ticked, Sequence):
        raw_ticked = ()

    legacy_ticked = bool(_read_attr_or_key(raw, "threat_clock_ticked_for_location", False))
    legacy_loc = old_loc if (legacy_ticked and old_loc) else ""
    ticked = _dedupe_recent_locations(raw_ticked, legacy_loc=legacy_loc)

    eff_loc = target_loc or old_loc
    room_changed = bool(target_loc and old_loc != target_loc)
    return SceneFrictionState(
        location_key=eff_loc,
        count=0 if room_changed else min(2, raw_count),
        last_trigger_turn=0 if room_changed else raw_turn,
        threat_clock_ticked_locations=ticked,
    )


def _extract_action_details(act: Mapping[str, Any]) -> tuple[str, bool, int, str, str, str]:
    check = _read_attr_or_key(act, "check", None)
    if check is None:
        return "free", False, 10, "", "", ""
    tier = _normalize_tier_value(
        str(_read_attr_or_key(check, "tier", "") or ""),
        str(_read_attr_or_key(check, "tier_label", "") or ""),
        _read_attr_or_key(check, "succeeded", None),
    )
    softened = bool(_read_attr_or_key(check, "softened_by_luck", False))
    raw_req = _read_attr_or_key(act, "requirement", None)
    if raw_req is None:
        raw_req = _read_attr_or_key(check, "requirement", 10)
    req = max(1, _safe_int(raw_req, 10))
    stat = str(_read_attr_or_key(act, "stat", "") or "").strip().upper()
    label = str(
        _read_attr_or_key(act, "label", "")
        or _read_attr_or_key(act, "action_label", "")
        or _read_attr_or_key(act, "action", "")
        or _read_attr_or_key(act, "text", "")
        or ""
    )
    intent = str(
        _read_attr_or_key(act, "intent", "")
        or _read_attr_or_key(act, "sub_intent", "")
        or ""
    ).strip().lower()
    return tier, softened, req, stat, label, intent


def _classify_action_domain(
    act: Mapping[str, Any],
    *,
    stat: str,
    label: str,
    intent: str,
    is_combat_capable: bool,
    skip_spell_strain: bool = False,
) -> OutcomeDomain:
    if not skip_spell_strain:
        mp_cost = _safe_int(_read_attr_or_key(act, "mp_cost", 0), 0)
        if mp_cost > 0:
            return "spell_strain"

    sub_intent = str(_read_attr_or_key(act, "sub_intent", "") or "").strip().lower()
    skill = str(_read_attr_or_key(act, "skill", "") or "").strip().lower()
    category = str(_read_attr_or_key(act, "category", "") or "").strip().lower()
    tokens = {intent, sub_intent, skill, category}

    if bool(_read_attr_or_key(act, "is_stealth", False)) or bool(tokens & _STEALTH_INTENTS):
        return "stealth"

    is_social_flag = (
        bool(_read_attr_or_key(act, "is_social", False))
        or bool(_read_attr_or_key(act, "is_social_or_non_physical", False))
        or bool(tokens & _SOCIAL_INTENTS)
    )
    if is_social_flag or stat == "CHA":
        return "social"

    if is_physical_hazard_action(
        stat,
        label,
        is_combat_capable=is_combat_capable,
        is_social_or_non_physical=is_social_flag,
        intent=intent,
    ):
        return "physical_hazard"

    if bool(_read_attr_or_key(act, "is_quest_beat", False)) or bool(tokens & _QUEST_BEAT_INTENTS):
        return "quest_beat"

    return "exploration"


def _compute_action_mp_penalty(act: Mapping[str, Any]) -> int:
    mp_cost = _safe_int(_read_attr_or_key(act, "mp_cost", 0), 0)
    if mp_cost <= 0:
        return 0
    raw_penalty = max(2, round(mp_cost * 0.5))
    char = _read_attr_or_key(act, "char", None)
    if isinstance(char, Mapping) and "mp" in char and char.get("mp") is not None:
        rem_mp = max(0, _safe_int(char.get("mp"), 0) - mp_cost)
        return min(raw_penalty, rem_mp)
    rem_direct = _read_attr_or_key(act, "remaining_mp", None)
    if rem_direct is not None:
        return min(raw_penalty, max(0, _safe_int(rem_direct, 0)))
    return raw_penalty


def _compute_action_hazard_dmg(
    act: Mapping[str, Any],
    *,
    req: int,
    tier: str,
    default_max_hp: int,
    is_combat_capable: bool,
    effective_max_hp: int | None = None,
    hazard_res_pct: float = 0.0,
) -> int:
    char = _read_attr_or_key(act, "char", None)
    act_max_hp = effective_max_hp if effective_max_hp is not None else default_max_hp
    act_cur_hp: int | None = None
    if char is not None:
        if effective_max_hp is None:
            raw_max = _read_attr_or_key(char, "max_hp", None)
            if raw_max is not None:
                act_max_hp = _safe_int(raw_max, default_max_hp)
        raw_cur = _read_attr_or_key(char, "hp", None)
        if raw_cur is None:
            raw_cur = _read_attr_or_key(char, "current_hp", None)
        if raw_cur is not None:
            act_cur_hp = _safe_int(raw_cur, 0)
    return compute_hazard_damage(
        req,
        tier,
        act_max_hp,
        current_hp=act_cur_hp,
        is_combat_capable=is_combat_capable,
        is_social_or_non_physical=False,
        hazard_res_pct=hazard_res_pct,
    )


def _advance_friction(
    prev_state: SceneFrictionState,
    *,
    primary_tier: str,
    location_key: str,
    turn_number: int,
    is_retry: bool,
    threat_clock_eligible: bool,
) -> tuple[int, int, FrictionEvent, bool, SceneFrictionState]:
    before = prev_state.count
    eff_loc = str(location_key or prev_state.location_key or "").strip()
    ticked_locs = prev_state.threat_clock_ticked_locations

    if is_retry or primary_tier == "free":
        return before, before, "none", False, prev_state

    if primary_tier in ("success", "crit_success"):
        event: FrictionEvent = "reset" if before > 0 else "none"
        next_state = SceneFrictionState(
            location_key=eff_loc,
            count=0,
            last_trigger_turn=prev_state.last_trigger_turn,
            threat_clock_ticked_locations=ticked_locs,
        )
        return before, 0, event, False, next_state

    if primary_tier == "partial_success":
        after = min(2, before + 1)
        event = "warning" if after == 1 else "pressure"
        next_state = SceneFrictionState(
            location_key=eff_loc,
            count=after,
            last_trigger_turn=max(0, int(turn_number)),
            threat_clock_ticked_locations=ticked_locs,
        )
        return before, after, event, False, next_state

    step = 2 if primary_tier == "crit_fail" else 1
    raw_after = before + step
    if raw_after >= 3:
        should_tick = bool(
            threat_clock_eligible
            and not is_retry
            and eff_loc
            and eff_loc not in ticked_locs
        )
        next_ticked = (
            _dedupe_recent_locations(ticked_locs, legacy_loc=eff_loc)
            if should_tick
            else ticked_locs
        )
        next_state = SceneFrictionState(
            location_key=eff_loc,
            count=0,
            last_trigger_turn=max(0, int(turn_number)),
            threat_clock_ticked_locations=next_ticked,
        )
        return before, 3, "scene_breach", should_tick, next_state

    event = "warning" if raw_after == 1 else "pressure"
    next_state = SceneFrictionState(
        location_key=eff_loc,
        count=raw_after,
        last_trigger_turn=max(0, int(turn_number)),
        threat_clock_ticked_locations=ticked_locs,
    )
    return before, raw_after, event, False, next_state


def _build_cost_summary_and_directive(
    *,
    primary_tier: str,
    hazard_damage: int,
    mp_penalty: int,
    time_penalty_minutes: int,
    stealth_alert_delta: int,
    social_composure_delta: int,
    social_affinity_delta: int,
    friction_event: FrictionEvent,
) -> tuple[str, str]:
    if primary_tier not in _COST_TIERS:
        return "none", ""

    cost_tags: list[str] = []
    if hazard_damage > 0:
        if primary_tier == "partial_success":
            cost_tags.append("minor_scrape")
        elif primary_tier == "crit_fail":
            cost_tags.append("severe_injury")
        else:
            cost_tags.append("sharp_injury")
    if mp_penalty > 0:
        cost_tags.append("mana_strain")
    if time_penalty_minutes > 0:
        cost_tags.append("time_delay")
    if stealth_alert_delta > 0:
        cost_tags.append("suspicion_rise")
    if social_composure_delta < 0 or social_affinity_delta < 0:
        cost_tags.append("social_strain")

    if not cost_tags:
        cost_tags.append("complication")

    summary_tag = "+".join(cost_tags)
    tier_word = {
        "partial_success": "pyrrhic_success",
        "fail": "failure",
        "crit_fail": "critical_failure",
    }[primary_tier]

    if friction_event == "scene_breach":
        guidance = "the scene breaks into an urgent escalation or complication"
    elif primary_tier == "partial_success":
        guidance = "succeed at a tangible cost without blocking progress"
    elif primary_tier == "crit_fail":
        guidance = "suffer a severe setback that shifts the situation forward"
    else:
        guidance = "fail forward with an immediate complication"

    directive = (
        f"[OUTCOME & FRICTION: tier={tier_word} | cost={summary_tag} "
        f"| friction={friction_event} — {guidance}]"
    )
    return summary_tag, directive


def resolve_turn_outcome(
    *,
    actions: Sequence[Mapping[str, Any]] | None,
    prev_friction: Mapping[str, Any] | SceneFrictionState | None,
    location_key: str,
    turn_number: int = 0,
    max_hp: int = 100,
    is_combat_capable: bool = True,
    is_in_combat: bool = False,
    has_social_composure: bool = False,
    is_time_frozen: bool = False,
    is_retry: bool = False,
    threat_clock_eligible: bool = False,
    effective_max_hp_by_user: Mapping[int, int] | None = None,
    hazard_res_by_user: Mapping[int, float] | None = None,
) -> OutcomeResolution:
    """Resolve non-combat outcome costs and scene friction."""
    prev_state = normalize_scene_friction_state(prev_friction, location_key=location_key)

    primary_tier = "free"
    is_softened = False
    parsed_actions: list[tuple[Mapping[str, Any], str, int, str, str, str]] = []
    for act in actions or ():
        if not isinstance(act, Mapping):
            continue
        tier, softened, req, stat, label, intent = _extract_action_details(act)
        if softened:
            is_softened = True
        if _TIER_RANK.get(tier, 0) > _TIER_RANK.get(primary_tier, 0):
            primary_tier = tier
        parsed_actions.append((act, tier, req, stat, label, intent))

    is_pyrrhic = primary_tier == "partial_success"
    preserves_quest_approach = primary_tier not in ("fail", "crit_fail")

    if is_in_combat:
        return OutcomeResolution(
            primary_tier=primary_tier,
            domain="none",
            is_pyrrhic=is_pyrrhic,
            is_softened_by_luck=is_softened,
            hazard_damage=0,
            hazard_damage_by_user={},
            mp_penalty=0,
            mp_penalty_by_user={},
            time_penalty_minutes=0,
            stealth_alert_delta=0,
            social_composure_delta=0,
            social_affinity_delta=0,
            preserves_quest_approach=preserves_quest_approach,
            friction_before=prev_state.count,
            friction_after=prev_state.count,
            friction_event="none",
            should_tick_threat_clock=False,
            next_friction_state=prev_state,
            cost_summary_tag="none",
            compact_directive="",
        )

    hazard_by_user: dict[int, int] = {}
    mp_by_user: dict[int, int] = {}
    unkeyed_hazard = 0
    unkeyed_mp = 0
    time_penalty_minutes = 0
    stealth_alert_delta = 0
    social_composure_delta = 0
    social_affinity_delta = 0
    dominant_domain: OutcomeDomain = "none"

    if primary_tier in _COST_TIERS:
        for act, tier, req, stat, label, intent in parsed_actions:
            if tier not in _COST_TIERS:
                continue
            act_domain = _classify_action_domain(
                act,
                stat=stat,
                label=label,
                intent=intent,
                is_combat_capable=is_combat_capable,
            )
            raw_uid = _read_attr_or_key(act, "user_id", None)
            uid = _safe_int(raw_uid, 0) if raw_uid is not None else None

            if act_domain == "spell_strain":
                mp_pen = _compute_action_mp_penalty(act)
                if mp_pen == 0:
                    act_domain = _classify_action_domain(
                        act,
                        stat=stat,
                        label=label,
                        intent=intent,
                        is_combat_capable=is_combat_capable,
                        skip_spell_strain=True,
                    )
                elif tier == "partial_success":
                    if uid is not None:
                        mp_by_user[uid] = max(mp_by_user.get(uid, 0), mp_pen)
                    else:
                        unkeyed_mp = max(unkeyed_mp, mp_pen)

            if _DOMAIN_PRIORITY[act_domain] > _DOMAIN_PRIORITY[dominant_domain]:
                dominant_domain = act_domain

            if act_domain == "physical_hazard":
                eff_cap_u = (
                    effective_max_hp_by_user.get(uid)
                    if (uid is not None and isinstance(effective_max_hp_by_user, Mapping))
                    else None
                )
                hz_res_u = (
                    float(hazard_res_by_user.get(uid, 0.0) or 0.0)
                    if (uid is not None and isinstance(hazard_res_by_user, Mapping))
                    else 0.0
                )
                dmg = _compute_action_hazard_dmg(
                    act,
                    req=req,
                    tier=tier,
                    default_max_hp=max_hp,
                    is_combat_capable=is_combat_capable,
                    effective_max_hp=eff_cap_u,
                    hazard_res_pct=hz_res_u,
                )
                if dmg > 0:
                    if uid is not None:
                        hazard_by_user[uid] = max(hazard_by_user.get(uid, 0), dmg)
                    else:
                        unkeyed_hazard = max(unkeyed_hazard, dmg)
            elif tier == "partial_success":
                if act_domain == "stealth":
                    stealth_alert_delta = max(stealth_alert_delta, 15)
                elif act_domain == "social":
                    if has_social_composure:
                        social_composure_delta = min(social_composure_delta, -6)
                    else:
                        social_affinity_delta = min(social_affinity_delta, -1)
                elif act_domain != "spell_strain":
                    if not is_time_frozen:
                        time_penalty_minutes = max(time_penalty_minutes, 10 if req <= 6 else 15)

    hazard_damage = sum(hazard_by_user.values()) + unkeyed_hazard
    mp_penalty = sum(mp_by_user.values()) + unkeyed_mp

    f_before, f_after, f_event, should_tick, next_state = _advance_friction(
        prev_state,
        primary_tier=primary_tier,
        location_key=location_key,
        turn_number=turn_number,
        is_retry=is_retry,
        threat_clock_eligible=threat_clock_eligible,
    )

    cost_tag, directive = _build_cost_summary_and_directive(
        primary_tier=primary_tier,
        hazard_damage=hazard_damage,
        mp_penalty=mp_penalty,
        time_penalty_minutes=time_penalty_minutes,
        stealth_alert_delta=stealth_alert_delta,
        social_composure_delta=social_composure_delta,
        social_affinity_delta=social_affinity_delta,
        friction_event=f_event,
    )

    return OutcomeResolution(
        primary_tier=primary_tier,
        domain=dominant_domain,
        is_pyrrhic=is_pyrrhic,
        is_softened_by_luck=is_softened,
        hazard_damage=hazard_damage,
        hazard_damage_by_user=hazard_by_user,
        mp_penalty=mp_penalty,
        mp_penalty_by_user=mp_by_user,
        time_penalty_minutes=time_penalty_minutes,
        stealth_alert_delta=stealth_alert_delta,
        social_composure_delta=social_composure_delta,
        social_affinity_delta=social_affinity_delta,
        preserves_quest_approach=preserves_quest_approach,
        friction_before=f_before,
        friction_after=f_after,
        friction_event=f_event,
        should_tick_threat_clock=should_tick,
        next_friction_state=next_state,
        cost_summary_tag=cost_tag,
        compact_directive=directive,
    )


__all__ = [
    "FrictionEvent",
    "OutcomeDomain",
    "OutcomeResolution",
    "SceneFrictionState",
    "compute_hazard_damage",
    "is_physical_hazard_action",
    "normalize_scene_friction_state",
    "resolve_turn_outcome",
]
