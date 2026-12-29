"""Deterministic Living Starting Hooks composer package (Layer 2)."""
from __future__ import annotations

from mechanics.narrative.hooks.cast_binder import bind_hook_cast
from mechanics.narrative.hooks.composer import (
    hydrate_opening_hook,
    is_hook_node_hidden_or_off_primary_realm,
    resolve_and_lock_opening_hook,
    resolve_hook_location_node_tuple,
)
from mechanics.narrative.hooks.personalizer import (
    classify_build_angle,
    collect_live_world_threads,
    sanitize_opening_visual_cues,
    strip_stat_and_tag_leaks,
    sync_initial_holding,
)
from mechanics.narrative.hooks.prompt_context import (
    build_opening_choice_directive,
    build_opening_prompt_sections,
)
from mechanics.narrative.hooks.prop_builder import grant_hook_starting_prop
from mechanics.narrative.hooks.schema import (
    HOOK_BADGE_KEYS,
    SPOILER_HOOK_KEYS,
    HookCastBinding,
    HookPropResult,
    HookTacticalResult,
    HydratedOpeningHook,
    extract_hook_feature_badges,
    normalize_hook_blueprint,
)
from mechanics.narrative.hooks.social_seeder import seed_hook_social_state
from mechanics.narrative.hooks.tactical_seeder import seed_hook_tactical_state

__all__ = [
    "HOOK_BADGE_KEYS",
    "SPOILER_HOOK_KEYS",
    "HookCastBinding",
    "HookPropResult",
    "HookTacticalResult",
    "HydratedOpeningHook",
    "bind_hook_cast",
    "build_opening_choice_directive",
    "build_opening_prompt_sections",
    "classify_build_angle",
    "collect_live_world_threads",
    "extract_hook_feature_badges",
    "grant_hook_starting_prop",
    "hydrate_opening_hook",
    "is_hook_node_hidden_or_off_primary_realm",
    "normalize_hook_blueprint",
    "resolve_and_lock_opening_hook",
    "resolve_hook_location_node_tuple",
    "sanitize_opening_visual_cues",
    "seed_hook_social_state",
    "seed_hook_tactical_state",
    "strip_stat_and_tag_leaks",
    "sync_initial_holding",
]
