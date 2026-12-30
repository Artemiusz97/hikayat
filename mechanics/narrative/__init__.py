"""Structured narrative mechanics namespace covering quest engines and scene/intent helpers.

Belongs here: `quests/` and `scene/` simulation subpackages. Does not belong here: loose root modules, LLM prompt assembly (`game_engine/prompts/`), or delivery adapters (`api/`).
"""

from __future__ import annotations

from .scene import (
    BeatTier,
    ChoiceFocusProfile,
    FrictionEvent,
    OutcomeDomain,
    OutcomeResolution,
    SceneFrictionState,
    TurnBeatProfile,
    build_choice_focus_directive,
    cap_dialogue_utilities,
    classify_turn_beat,
    compute_hazard_damage,
    extract_soft_build_synergy,
    is_near_repeat_of_recent_action,
    is_physical_hazard_action,
    normalize_scene_friction_state,
    resolve_turn_outcome,
    should_surface_dialogue_utility,
)

__all__ = [
    "BeatTier",
    "ChoiceFocusProfile",
    "FrictionEvent",
    "OutcomeDomain",
    "OutcomeResolution",
    "SceneFrictionState",
    "TurnBeatProfile",
    "build_choice_focus_directive",
    "cap_dialogue_utilities",
    "classify_turn_beat",
    "compute_hazard_damage",
    "extract_soft_build_synergy",
    "is_near_repeat_of_recent_action",
    "is_physical_hazard_action",
    "normalize_scene_friction_state",
    "resolve_turn_outcome",
    "should_surface_dialogue_utility",
]
