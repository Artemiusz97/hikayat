"""Social conversation deck dealing, Band-2 fallbacks, activity tags, pacing, and locale strings.

Belongs here: conversation prompt directives, composure pacing, and localized social feedback pills. Does not belong here: long-term affinity graphs (`mechanics/social/relationships/`) or DB queries (`db/`).
"""
from __future__ import annotations

from .overhear import (
    OverhearBeat,
    eligible_overhear_npcs,
    is_explicit_overhear_action,
    select_ambient_overhear_beat,
)
from .social_profile import (
    LEGACY_TO_SOCIAL_CATEGORY,
    SOCIAL_CATEGORIES,
    NpcSocialProfile,
    canonicalize_social_category,
    classify_custom_social_action,
    evaluate_dialogue_privacy_modifiers,
    evaluate_player_common_ground,
    is_scenario_nsfw_safe,
    resolve_effective_dialogue_privacy,
    resolve_npc_social_profile,
)

__all__ = [
    "LEGACY_TO_SOCIAL_CATEGORY",
    "NpcSocialProfile",
    "OverhearBeat",
    "SOCIAL_CATEGORIES",
    "canonicalize_social_category",
    "classify_custom_social_action",
    "eligible_overhear_npcs",
    "evaluate_dialogue_privacy_modifiers",
    "evaluate_player_common_ground",
    "is_explicit_overhear_action",
    "is_scenario_nsfw_safe",
    "resolve_effective_dialogue_privacy",
    "resolve_npc_social_profile",
    "select_ambient_overhear_beat",
]
