"""Layer-3 headless game-engine facade uniting turns, NPC casting, state reducers, prompts, and text.

Belongs here: unified root exports re-exported across `game_engine` subpackages so callers pass AST contracts. Does not belong here: SQLite DDL/queries (`db/`) or FastAPI UI transport (`api/`).
"""
from __future__ import annotations

from .text.keywords import *
from .prompts.system_prompts import *
from .prompts.schemas import *
from .core import *
from .core import _get_npc_name, _norm_dialogue_name
from .prompts.context import *
from .prompts.context import _character_sheet_text, _party_sheet_text, _describe_tracked_entity, _history_text, _known_world_text, _style_block, _scenario_block
from .prompts.context import _load_known_world, _world_canon_text, _scene_context_text, _quest_board_parts
from .npcs import *
from .npcs import _sanitize_outcome_person_names, _distribute_fallback_locations
from .quests.quest_engine import *
from .quests.quest_engine import _is_valid_investigation_note, _is_similar_clue, can_accept_festival_bounty, can_accept_side_bounty, can_accept_rumor_investigation, can_accept_minor_bounty
from .quests.quest_engine.items_comms import (
    record_quest_completion_living_world_ripple,
    trigger_bounty_complete_debrief_if_eligible,
)
from .quests.quest_lifecycle import (
    sanitize_dossier_prose,
    compile_campaign_spine_at_turn_zero,
    seed_or_discover_dossier_clue,
    sync_waypoints_from_dossier,
    enrich_dossier_with_utility_llm,
    accept_bounty_contract,
    accept_bounty_contract_async,
    forfeit_side_bounty,
    hot_swap_dossier_entities,
    prewarm_chapter_ahead,
    build_universal_epilogue_choices,
    evaluate_skipped_threatened_optionals,
    record_chapter_bridge_state_event,
    activate_bridged_chapter,
    evaluate_chapter_bridge_pre_turn,
    resolve_chapter_transition,
    resolve_epilogue_choice,
    complete_remediation_bounty_if_linked,
    heal_session_quests_on_load,
    sync_dossier_main_stage_advance,
)
from .quests.quest_turn_resolver import (
    is_approach_burned,
    unlock_hidden_quest_optional,
    resolve_quest_optional_objective,
    resolve_quest_approach_failure,
    evaluate_nonlinear_leads_and_climax_gate,
    resolve_quest_combat_outcome,
    evaluate_intimate_liaison_turn,
    handle_npc_death_or_recruitment_fallout,
    resolve_clue_source_claim,
    resolve_post_turn_dossier_hooks,
)
from .quests.quest_agency import (
    prune_completed_stage_choices,
    quest_supports_suspect_accusation,
    resolve_caseboard_deduction,
    resolve_suspect_accusation,
    acquire_quest_macguffin,
    resolve_quest_turn_in_or_betrayal,
    evaluate_schedule_curfew_and_coop_precedence,
    redact_quest_for_fog_of_war,
    build_fog_of_war_quest_payload,
    build_situation_ui_projection,
    build_fog_of_war_quest_prompt_block,
    format_fow_dossier_for_narrator,
)
from .quests.situation_judge import (
    evaluate_custom_quest_action,
)
from .quests.story_director import (
    resolve_genre_tone_bucket,
    get_prologue_horizon_text,
    build_gm_story_brief,
    resolve_story_director_scene_gate,
    compute_tension_register,
    build_chapter_story_thread,
    build_dramatic_tension_dial,
    build_quest_beat_payoff_directive,
    build_quest_complication_payoff_directive,
    build_quest_closure_payoff_directive,
    build_chapter_wrap_up_payoff_directive,
    build_bounty_closure_payoff_directive,
    build_inciting_hook_directive,
)
from mechanics.narrative.quests.prologue_compiler import (
    is_prologue_quest,
    is_bounty_board_locked_for_prologue,
)
from .state import *
from .state.social import promote_enemy_to_npc, stage_surrendered_enemy_as_neutral_npc
from .turn import *
from .prompts.turn_context import (
    SpatialGraphView,
    TurnExecutionContext,
    TurnContext,
    TurnClockStage,
    CombatStageState,
    EpistemicAndWorldStage,
    TurnNotices,
    resolve_target_turn,
    resolve_pre_turn_quest_res,
)
from .choices_cleaner import (
    clean_choices_impl,
    sanitize_and_diversify_choices,
    build_hybrid_turn_choices,
    is_malformed_choice_label,
    order_choices_canonically,
)
from .text.choice_icons import (
    get_choice_quest_icon,
    get_choice_skill_emoji,
    get_choice_emoji,
    split_outcome_and_next_paragraphs,
)
from .prompts.prompt_layout import build_language_directive, build_side_channel_language_directive, build_closing_reminder
from .text.pronoun_resolver import tag_narrative_pronouns, strip_pronoun_tags, annotate_turn_pronouns
from llm_client import call_llm_json, call_llm_json_stream, call_llm_narrator, call_llm_narrator_stream
from mechanics.characters.rosters.roster_tags import (
    AgeGroup,
    DemographicTier,
    AGE_GROUP_CHILD,
    AGE_GROUP_TEEN,
    AGE_GROUP_YOUNG_ADULT,
    AGE_GROUP_ADULT,
    AGE_GROUP_MIDDLE_AGED,
    AGE_GROUP_ELDER,
    AGE_GROUP_LABELS,
    CANONICAL_AGE_GROUPS,
    PLAYER_ADULT_AGE_GROUPS,
    ADULT_AGE_GROUPS,
    LONG_LIVED_RACE_TOKENS,
    normalize_age_group,
    resolve_immutable_age_group,
    is_child_age_group,
    is_student_age_group,
    is_adult_age_group,
    to_demographic_tier,
    is_long_lived_race,
    is_legacy_underage_numeric,
    age_group_from_numeric_age,
    derive_age_group,
    resolve_record_age_group,
    is_child_record,
    normalize_standing,
    normalize_social_role_type,
    is_anomalous_high_school_contact_eligible,
    is_contact_eligible_demographic,
    is_merchant_character,
    is_student_character,
    resolve_character_badges,
    get_dialogue_register,
    format_dialogue_register_directive,
)
from mechanics.narrative.quests.bounty import (
    generate_bounty_board,
    generate_faction_bounty_board,
    BOUNTY_BOARD_SCHEMA,
)
from mechanics.economy.merchant import (
    generate_merchant_shop,
    merchant_prompt_note,
    evaluate_items_for_sale,
)
from mechanics.world.locations import reconcile_movement_location
from mechanics.social.factions.hierarchy import (
    DeferenceProtocol,
    SocialStanding,
    audit_and_guard_hierarchy_quotes,
    build_actor_speech_register_line,
    build_dialogue_hierarchy_directive,
    build_formal_exit_label,
    build_room_hierarchy_block,
    classify_player_etiquette_intent,
    resolve_deference_protocol,
    resolve_room_hierarchy,
    resolve_social_standing,
)
