"""Pre-turn CastPlanner, stage management, presence enforcement, and dialogue tracking subpackage.

Belongs here: authoritative scene cast staging (`CastPlan`), descriptor presence, and NPC reconciliation guards. Does not belong here: NPC schedule definitions (`mechanics/world/presence/`) or relationship math (`mechanics/social/`).
"""
from .cast_planner import (
    CastPlan,
    plan_pre_turn,
    render_stage_plan,
    apply_cast_events,
    get_cast_state,
    is_closed_world_session,
    resolve_present_pose_actor,
    save_cast_state,
)
"""NPC dialogue tracking, room presence, and post-turn entity reconciliation."""
from .dialogue_tracking import (
    DIALOGUE_STALL_VERBS,
    count_dialogue_stall_turns,
    format_dialogue_stall_directive,
    compute_scene_beat_linger_turns,
    format_organic_npc_initiative_directive,
    build_scene_escalation_and_consequence_directives,
    evaluate_and_tick_scene_tension_timer,
    get_session_dialogue_partners,
    is_dialogue_partner,
    is_npc_invited_in_action,
    can_chime_in_to_dialogue,
    evaluate_scene_attention_transition,
    DIALOGUE_TITLE_WORDS,
)
from .presence import (
    sync_hostile_entities,
    has_implied_hostile_combat_prose,
    reconcile_implied_hostile_encounter,
    classify_scene_npcs,
    is_mentioned_only_in_absence_or_memory,
    reset_departed_guest_locations,
    _distribute_fallback_locations,
)
from .reconciliation import (
    process_scene_npcs,
    _sanitize_outcome_person_names,
)
from mechanics.world.locations import get_player_anchor_record
from .stage_manager import (
    RESERVED_STAGE_STATE_KEYS,
    apply_llm_actor_pose_micro_updates,
    compute_pre_turn_stage,
    format_ring2_attentive_peer_cues,
    resolve_player_actor_key,
    resolve_post_turn_stage_delta,
    update_stage_blocking_and_composure_post_turn,
    derive_initial_micro_blocking,
)

__all__ = [
    "CastPlan",
    "plan_pre_turn",
    "render_stage_plan",
    "apply_cast_events",
    "get_cast_state",
    "is_closed_world_session",
    "resolve_present_pose_actor",
    "save_cast_state",
    "DIALOGUE_STALL_VERBS",
    "DIALOGUE_TITLE_WORDS",
    "count_dialogue_stall_turns",
    "format_dialogue_stall_directive",
    "compute_scene_beat_linger_turns",
    "format_organic_npc_initiative_directive",
    "build_scene_escalation_and_consequence_directives",
    "evaluate_and_tick_scene_tension_timer",
    "get_session_dialogue_partners",
    "is_dialogue_partner",
    "is_npc_invited_in_action",
    "can_chime_in_to_dialogue",
    "evaluate_scene_attention_transition",
    "sync_hostile_entities",
    "has_implied_hostile_combat_prose",
    "reconcile_implied_hostile_encounter",
    "classify_scene_npcs",
    "is_mentioned_only_in_absence_or_memory",
    "reset_departed_guest_locations",
    "_distribute_fallback_locations",
    "process_scene_npcs",
    "_sanitize_outcome_person_names",
    "RESERVED_STAGE_STATE_KEYS",
    "apply_llm_actor_pose_micro_updates",
    "compute_pre_turn_stage",
    "format_ring2_attentive_peer_cues",
    "get_player_anchor_record",
    "resolve_player_actor_key",
    "resolve_post_turn_stage_delta",
    "update_stage_blocking_and_composure_post_turn",
    "derive_initial_micro_blocking",
]
