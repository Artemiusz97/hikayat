"""Action intent classification, internal scene event bus, examination, and dossier compilation.

Belongs here: NLU intent parsing, scene event dispatchers, zero-turn examine builders, and fallback choice generators. Does not belong here: LLM transport calls (`llm_client/`) or choice post-cleaning (`game_engine/choices_cleaner/`).
"""

from __future__ import annotations

from .beat_director import BeatTier, TurnBeatProfile, classify_turn_beat
from .choice_director import (
    ChoiceFocusProfile,
    build_choice_focus_directive,
    cap_dialogue_utilities,
    extract_soft_build_synergy,
    is_near_repeat_of_recent_action,
    should_surface_dialogue_utility,
)
from .outcome_resolver import (
    FrictionEvent,
    OutcomeDomain,
    OutcomeResolution,
    SceneFrictionState,
    compute_hazard_damage,
    is_physical_hazard_action,
    normalize_scene_friction_state,
    resolve_turn_outcome,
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
