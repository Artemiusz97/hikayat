"""Structured narrative mechanics namespace covering quest engines and scene/intent helpers.

Belongs here: `quests/` and `scene/` simulation subpackages. Does not belong here: loose root modules, LLM prompt assembly (`game_engine/prompts/`), or delivery adapters (`api/`).
"""

from __future__ import annotations

from .scene import (
    BeatTier,
    FrictionEvent,
    OutcomeDomain,
    OutcomeResolution,
    SceneFrictionState,
    TurnBeatProfile,
    classify_turn_beat,
    compute_hazard_damage,
    is_physical_hazard_action,
    normalize_scene_friction_state,
    resolve_turn_outcome,
)

__all__ = [
    "BeatTier",
    "FrictionEvent",
    "OutcomeDomain",
    "OutcomeResolution",
    "SceneFrictionState",
    "TurnBeatProfile",
    "classify_turn_beat",
    "compute_hazard_damage",
    "is_physical_hazard_action",
    "normalize_scene_friction_state",
    "resolve_turn_outcome",
]
