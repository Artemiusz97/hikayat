"""Layer-2 deterministic Turn Beat-Weight Director.

Classifies a turn into independent ``outcome_weight`` (@@OUTCOME) and
``story_weight`` (@@NEXT) tiers with zero-digit pacing-elasticity phrases
and qualitative protagonist-speech restraint cues for Z3 prompt closing
reminders. Pure Layer 2: stdlib + ``typing`` + ``dataclasses`` only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Literal, Mapping, Sequence, Tuple

BeatTier = Literal["light", "standard", "heavy"]

_VALID_PACINGS: Tuple[str, ...] = ("concise", "adaptive", "novelistic")
_PACING_ALIASES: Dict[str, str] = {
    "balanced": "adaptive",
    "default": "adaptive",
    "standard": "adaptive",
    "direct": "concise",
}

_VALID_DIALOGUE_MODES: Tuple[str, ...] = ("off", "natural", "rich", "script")
_DIALOGUE_ALIASES: Dict[str, str] = {
    "adaptive": "natural",
    "balanced": "natural",
    "minimal": "natural",
    "default": "natural",
    "concise": "natural",
    "atmospheric": "natural",
}
_VALID_PROTAGONIST_VOICES: Tuple[str, ...] = ("silent", "balanced", "voiced")
_PROTAGONIST_VOICE_ALIASES: Dict[str, str] = {
    "mute": "silent",
    "quiet": "silent",
    "default": "balanced",
    "standard": "balanced",
    "natural": "balanced",
    "expressive": "voiced",
    "speaking": "voiced",
    "talkative": "voiced",
}

_ELASTICITY_PHRASES: Dict[str, Dict[BeatTier, str]] = {
    "concise": {
        "light": "a brief sentence or two",
        "standard": "a single tight focused beat",
        "heavy": "one punchy short paragraph",
    },
    "adaptive": {
        "light": "brief & direct",
        "standard": "focused single beat",
        "heavy": "expand naturally until the dramatic shift lands",
    },
    "novelistic": {
        "light": "compact unhurried beat",
        "standard": "layered unhurried paragraph",
        "heavy": "expansive slow-burn sequence",
    },
}

_SPEECH_HINTS: Dict[str, str] = {
    "off": "no spoken quotes",
    "natural": "NPC-led speech; keep PC spoken lines brief & faithful to chosen action",
    "rich": "NPC-led banter in prose; keep PC lines concise & faithful",
    "script": "brief faithful PC line in script form; NPC lines carry the reply",
}

_SOCIAL_PIVOT_INTENTS = frozenset({
    "disclosure",
    "confession",
    "persuasion",
    "persuade",
    "confess",
    "disclose",
})

_STAGE_SHIFT_INTENTS = frozenset({
    "stage_shift",
    "intimate_stage_shift",
    "escalate_stage",
})


@dataclass(frozen=True)
class TurnBeatProfile:
    """Deterministic beat-weight profile emitted into Z3 closing reminders."""

    outcome_weight: BeatTier
    story_weight: BeatTier
    scene_kind: str
    pacing: str
    dialogue_mode: str
    protagonist_speech_hint: str
    reason_tags: tuple[str, ...]
    compact_directive: str


def _normalize_pacing(raw: str | None) -> str:
    val = str(raw or "").strip().lower()
    val = _PACING_ALIASES.get(val, val)
    return val if val in _VALID_PACINGS else "adaptive"


def _normalize_dialogue_mode(raw: str | None) -> str:
    val = str(raw or "").strip().lower()
    val = _DIALOGUE_ALIASES.get(val, val)
    return val if val in _VALID_DIALOGUE_MODES else "natural"


def _normalize_protagonist_voice(raw: str | None) -> str:
    val = str(raw or "").strip().lower()
    val = _PROTAGONIST_VOICE_ALIASES.get(val, val)
    return val if val in _VALID_PROTAGONIST_VOICES else "balanced"


def _read_attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _normalize_single_check_tier(check: Any) -> str:
    if check is None:
        return ""
    raw_tier = str(_read_attr_or_key(check, "tier", "") or "").strip().lower()
    raw_label = str(_read_attr_or_key(check, "tier_label", "") or "").strip().lower()
    for candidate in (raw_tier, raw_label):
        if not candidate:
            continue
        cleaned = candidate.replace("-", "_").replace(" ", "_")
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
    return ""


def _extract_primary_check_tier(actions: Sequence[Mapping[str, Any] | str] | None) -> str:
    if not actions:
        return ""
    best = ""
    rank = {"": 0, "success": 1, "partial_success": 2, "fail": 3, "crit_fail": 4, "crit_success": 5}
    for act in actions:
        if isinstance(act, str):
            continue
        check = _read_attr_or_key(act, "check", None)
        tier = _normalize_single_check_tier(check)
        if rank.get(tier, 0) > rank.get(best, 0):
            best = tier
    return best


def _has_intimacy_stage_shift(
    actions: Sequence[Mapping[str, Any] | str] | None,
    intimate_stage: str,
) -> bool:
    stage_str = str(intimate_stage or "")
    if "->" in stage_str or "→" in stage_str:
        return True
    if not actions:
        return False
    for act in actions:
        if isinstance(act, str):
            continue
        if bool(_read_attr_or_key(act, "stage_shifted", False)):
            return True
        sub_intent = str(_read_attr_or_key(act, "sub_intent", "") or "").strip().lower()
        intent = str(_read_attr_or_key(act, "intent", "") or "").strip().lower()
        if sub_intent in _STAGE_SHIFT_INTENTS or intent in _STAGE_SHIFT_INTENTS:
            return True
    return False


def _has_social_pivotal_check(actions: Sequence[Mapping[str, Any] | str] | None) -> bool:
    if not actions:
        return False
    for act in actions:
        if isinstance(act, str):
            continue
        if (
            bool(_read_attr_or_key(act, "is_disclosure", False))
            or bool(_read_attr_or_key(act, "is_confession", False))
            or bool(_read_attr_or_key(act, "is_persuasion", False))
        ):
            return True
        sub_intent = str(_read_attr_or_key(act, "sub_intent", "") or "").strip().lower()
        intent = str(_read_attr_or_key(act, "intent", "") or "").strip().lower()
        skill = str(_read_attr_or_key(act, "skill", "") or "").strip().lower()
        if (
            sub_intent in _SOCIAL_PIVOT_INTENTS
            or intent in _SOCIAL_PIVOT_INTENTS
            or skill in _SOCIAL_PIVOT_INTENTS
        ):
            return True
    return False


def _is_quiet_free_action(actions: Sequence[Mapping[str, Any] | str] | None) -> bool:
    if not actions:
        return False
    for act in actions:
        if isinstance(act, str):
            continue
        if _read_attr_or_key(act, "check", None) is not None:
            return False
        stat = str(_read_attr_or_key(act, "stat", "") or "").strip().upper()
        if stat not in ("NONE", "FREE", ""):
            return False
    return True


def _resolve_beat_classification(
    *,
    actions: Sequence[Mapping[str, Any] | str] | None,
    norm_scene_mode: str,
    primary_tier: str,
    is_movement: bool,
    has_exited_convo: bool,
    ambush_triggered: bool,
    cast_arrivals_count: int,
    cast_departures_count: int,
    has_quest_payoff: bool,
    has_quest_closure: bool,
    has_quest_complication: bool,
    norm_tension: str,
    in_active_intimacy: bool,
    intimate_stage: str,
    is_climax_beat: bool,
    is_desire_setup: bool,
    enemies_defeated_count: int,
    is_combat_exchange: bool,
    is_major_milestone: bool,
) -> tuple[str, BeatTier, BeatTier, list[str]]:
    is_crit = primary_tier in ("crit_success", "crit_fail")
    is_fail = primary_tier == "fail"
    is_convergence = norm_tension == "Convergence Point"
    tags: list[str] = []

    if is_desire_setup:
        tags.append("desire_setup")
        return "desire_setup", "light", "light", tags

    if in_active_intimacy and is_climax_beat:
        tags.append("intimacy_climax")
        return "intimacy", "heavy", "standard", tags

    if is_major_milestone:
        tags.append("major_milestone")
        return "milestone", "heavy", "heavy", tags

    if in_active_intimacy and _has_intimacy_stage_shift(actions, intimate_stage):
        tags.append("intimacy_stage_shift")
        return "intimacy", "standard", "standard", tags

    if in_active_intimacy:
        tags.append("intimacy_ongoing")
        return "intimacy", "standard", "light", tags

    if is_combat_exchange or norm_scene_mode == "combat":
        tags.append("combat")
        outcome_w: BeatTier = "standard"
        story_w: BeatTier = "standard"
        if is_crit or enemies_defeated_count > 0 or ambush_triggered:
            outcome_w = "heavy"
            if is_crit:
                tags.append(primary_tier)
            if enemies_defeated_count > 0:
                tags.append("enemy_defeated")
            if ambush_triggered:
                tags.append("ambush")
        if ambush_triggered or has_quest_closure:
            story_w = "heavy"
            if has_quest_closure:
                tags.append("quest_closure")
        return "combat", outcome_w, story_w, tags

    if has_quest_closure or has_quest_payoff:
        tags.append("quest_closure" if has_quest_closure else "quest_payoff")
        outcome_w = "heavy" if (has_quest_closure or is_crit) else "standard"
        return "quest_payoff", outcome_w, "heavy", tags

    if has_quest_complication:
        tags.append("quest_complication")
        story_w = "heavy" if is_convergence else "standard"
        if is_convergence:
            tags.append("convergence_point")
        return "quest_complication", "standard", story_w, tags

    if has_exited_convo and not is_movement:
        tags.append("convo_exit")
        return "convo_exit", "light", "light", tags

    if is_movement:
        tags.append("movement")
        if has_exited_convo:
            tags.append("convo_exit")
        outcome_w = "standard" if (is_crit or ambush_triggered) else "light"
        return "movement", outcome_w, "heavy", tags

    if norm_scene_mode == "dialogue":
        tags.append("dialogue")
        social_pivot = _has_social_pivotal_check(actions)
        outcome_w = "standard" if (is_crit or is_fail or social_pivot) else "light"
        story_w = (
            "heavy"
            if (is_convergence or cast_arrivals_count > 0 or cast_departures_count > 0)
            else "standard"
        )
        if cast_arrivals_count > 0:
            tags.append("cast_arrival")
        if cast_departures_count > 0:
            tags.append("cast_departure")
        if is_convergence:
            tags.append("convergence_point")
        return "dialogue", outcome_w, story_w, tags

    if _is_quiet_free_action(actions):
        tags.append("quiet_free_action")
        return "exploration", "light", "standard", tags

    tags.append("exploration")
    outcome_w = "heavy" if is_crit else "standard"
    story_w = "heavy" if (cast_arrivals_count > 0 or is_convergence) else "standard"
    if is_crit:
        tags.append(primary_tier)
    if cast_arrivals_count > 0:
        tags.append("cast_arrival")
    if is_convergence:
        tags.append("convergence_point")
    return "exploration", outcome_w, story_w, tags


def classify_turn_beat(
    *,
    actions: Sequence[Mapping[str, Any] | str] | None = None,
    scene_mode: str = "exploration",
    pacing: str = "adaptive",
    dialogue_mode: str = "natural",
    protagonist_voice: str = "balanced",
    is_movement: bool = False,
    has_exited_convo: bool = False,
    ambush_triggered: bool = False,
    cast_arrivals_count: int = 0,
    cast_departures_count: int = 0,
    has_quest_payoff: bool = False,
    has_quest_closure: bool = False,
    has_quest_complication: bool = False,
    tension_register: str = "",
    in_active_intimacy: bool = False,
    intimate_stage: str = "",
    is_climax_beat: bool = False,
    is_desire_setup: bool = False,
    enemies_defeated_count: int = 0,
    is_combat_exchange: bool = False,
    is_major_milestone: bool = False,
    is_retry: bool = False,
    outcome_resolution: Any = None,
) -> TurnBeatProfile:
    """Classify a single turn into a deterministic ``TurnBeatProfile``."""
    eff_pacing = _normalize_pacing(pacing)
    eff_dialogue = _normalize_dialogue_mode(dialogue_mode)
    eff_voice = _normalize_protagonist_voice(protagonist_voice)
    norm_scene_mode = str(scene_mode or "exploration").strip().lower()
    norm_tension = str(tension_register or "").strip()
    primary_tier = _extract_primary_check_tier(actions)

    scene_kind, outcome_weight, story_weight, tags = _resolve_beat_classification(
        actions=actions,
        norm_scene_mode=norm_scene_mode,
        primary_tier=primary_tier,
        is_movement=is_movement,
        has_exited_convo=has_exited_convo,
        ambush_triggered=ambush_triggered,
        cast_arrivals_count=cast_arrivals_count,
        cast_departures_count=cast_departures_count,
        has_quest_payoff=has_quest_payoff,
        has_quest_closure=has_quest_closure,
        has_quest_complication=has_quest_complication,
        norm_tension=norm_tension,
        in_active_intimacy=in_active_intimacy,
        intimate_stage=intimate_stage,
        is_climax_beat=is_climax_beat,
        is_desire_setup=is_desire_setup,
        enemies_defeated_count=enemies_defeated_count,
        is_combat_exchange=is_combat_exchange,
        is_major_milestone=is_major_milestone,
    )

    res_tier = str(_read_attr_or_key(outcome_resolution, "primary_tier", "") or "").strip().lower()
    is_pyrrhic = primary_tier == "partial_success" or bool(_read_attr_or_key(outcome_resolution, "is_pyrrhic", False)) or res_tier == "partial_success"
    if is_pyrrhic and not is_desire_setup:
        if outcome_weight == "light":
            outcome_weight = "standard"
        if "partial_success" not in tags:
            tags.append("partial_success")

    res_friction = str(_read_attr_or_key(outcome_resolution, "friction_event", "") or "").strip().lower()
    if res_friction == "scene_breach" and not is_desire_setup:
        story_weight = "heavy"
        if "scene_breach" not in tags:
            tags.append("scene_breach")

    if is_retry:
        tags.append("retry")

    phrases = _ELASTICITY_PHRASES[eff_pacing]
    outcome_phrase = phrases[outcome_weight]
    story_phrase = phrases[story_weight]
    speech_hint = _SPEECH_HINTS[eff_dialogue]
    if eff_dialogue != "off":
        if eff_voice == "silent":
            speech_hint = "SILENT PC (zero PC spoken quotes; express PC via action/gesture only; NPCs speak normally)"
            tags.append("silent_protagonist")
        elif eff_voice == "voiced":
            speech_hint = (
                "expressive faithful PC script lines; NPCs volley naturally"
                if eff_dialogue == "script"
                else "expressive in-character PC spoken lines faithful to chosen action; NPCs volley naturally"
            )
            tags.append("voiced_protagonist")
    compact_directive = (
        f"[TURN BEAT WEIGHT: outcome={outcome_weight} ({outcome_phrase}) "
        f"| story={story_weight} ({story_phrase}) "
        f"| speech={speech_hint}]"
    )

    return TurnBeatProfile(
        outcome_weight=outcome_weight,
        story_weight=story_weight,
        scene_kind=scene_kind,
        pacing=eff_pacing,
        dialogue_mode=eff_dialogue,
        protagonist_speech_hint=speech_hint,
        reason_tags=tuple(tags),
        compact_directive=compact_directive,
    )


__all__ = [
    "BeatTier",
    "TurnBeatProfile",
    "classify_turn_beat",
]
