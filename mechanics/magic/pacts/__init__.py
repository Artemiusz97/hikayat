"""Entity contracts, patron appraisals, geas obligations, and pact ritual resolvers.

Belongs here: patron catalog rules, taste appraisals, formatting, and pact execution logic. Does not belong here: SQLite contract tables (`db/characters/contracts.py`) or WebSocket routes (`api/routes/contracts.py`).
"""
from __future__ import annotations

from .catalog import (
    PATRONS_DATA_PATH,
    VALID_ARCHETYPES,
    apply_patron_variant_and_locale,
    build_pact_spell_def,
    build_pact_spell_id,
    ensure_pact_spells_registered,
    get_bespoke_patrons,
    get_patron_by_id,
    is_entity_contracts_scenario,
    is_patron_allowed_in_scenario,
    load_entity_patrons_catalog,
    synthesize_folklore_patron,
    synthesize_procedural_sapient_patron,
)
from .appraisal import (
    APPRAISAL_COST_MULTIPLIERS,
    RESONANCE_XP_THRESHOLDS,
    STAT_COL_MAP,
    apply_active_pact_modifiers,
    build_pact_bound_gear_spec,
    can_afford_stat_locks,
    compute_pact_cast_costs,
    compute_tier_locks_for_patron,
    evaluate_patron_appraisal,
    get_pact_bounty_payout_multiplier,
    get_pact_potion_heal_multiplier,
    get_pact_slot_capacity,
    get_unmodified_base_max_hp,
    get_unmodified_base_stat,
    has_pact_hazard_halving,
)
from .dwellings import (
    AUCTION_CAGE_IDS,
    CONTAINMENT_CHAMBER_SPECS,
    FACTION_CAPTURE_PARENT_MAP,
    INTAKE_WING_SPECS,
    PATRON_TITHE_VENUE_OVERRIDE,
    TITHE_VENUE_GROUPS,
    VAULT_PARENT_NODE_IDS,
    WILD_DWELLING_ASSIGNMENTS,
    evaluate_patron_tithe_venue,
    get_chamber_spec_by_node_id,
    get_chamber_specs_for_scenario,
    get_primary_dwelling_node_ids_for_patron,
    resolve_capture_vault_parent_id,
    resolve_patron_tithe_venue_group,
    resolve_weekly_auction_cage_patron_id,
)
from .encounters import (
    build_patron_npc_actor,
    build_patron_scene_directives,
    is_patron_entity_actor,
    resolve_dwelling_patron_id,
)
from .formatting import (
    build_actor_pact_tell_phrase,
    build_pact_turn_stage_direction,
    collect_pact_sdxl_tags,
)
from .taboos import evaluate_turn_pact_taboo_breaches
from .turn_actions import (
    PACT_TURN_INTENTS,
    build_contextual_pact_scene_choices,
    build_deaths_door_combat_choice,
    build_pact_turn_intent_directive,
    build_patron_dialogue_choices,
    classify_freeform_patron_intent,
    compute_tithe_status_for_contract,
    execute_pact_turn_intent,
    match_hostile_patron_target,
    refresh_or_create_tithe_commitment_in_conn,
    resolve_patron_dwelling_link,
    validate_pact_turn_intent_feasibility,
)
from .resolver import (
    BLACK_MARKET_ROTATION_IDS,
    CAMPUS_SEVEN_MYSTERIES_IDS,
    DEATHS_DOOR_PATRON_IDS,
    VAULT_FACTION_RULES,
    assign_special_agent_contracts,
    build_contracts_overview_payload,
    can_perform_peaceful_medical_or_shrine_scrub,
    can_perform_remote_pact_ritual,
    compute_pact_field_dc_modifier,
    compute_pact_travel_time_multiplier,
    evaluate_kin_authority,
    evaluate_post_turn_pact_costs_and_breaches,
    execute_pact_ritual_action,
    get_available_patrons_for_context,
    has_companion_vault_sponsorship,
    resolve_pact_occult_calendar_resonance,
    settle_post_social_intimate_pact_tithes,
    spawn_manifestation_exorcism_boss,
    spawn_wild_patron_boss,
)
