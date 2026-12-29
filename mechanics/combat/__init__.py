"""Deterministic tactical combat engine (SPECIAL stats, DT/DR, enemy AI, sparring, loadouts).

Belongs here: combat formulas, turn loops, targeting, status effects, and post-combat loot reconciliation. Does not belong here: item catalog definitions (`mechanics/items/`) or FastAPI UI views (`api/`).
"""
from .formulas import *
from .sparring import *
from .types import *
from .damage import *
from .status_effects import *
from .loadouts import *
from .targeting import *
from .player_spells import *
from .player_turn import *
from .ally_turn import *
from .enemy_turn import *
from .precompute import *
from .reconcile import *
from .post_combat import *
from .enemies import *
from .enemy_profiles import *
from .core import *
from .awakened_resonance import *
from .simulation_room import *
from .formulas import (
    compute_crit_chance,
    compute_hit_chance,
    resolve_attack_roll,
)
from .status_effects import (
    COMBAT_STATUS_CATEGORIES,
    STATUS_REGISTRY,
    apply_status_effect,
    clear_combat_statuses,
    clear_hostile_statuses,
    compute_hybrid_dot_potency,
    extract_status_effect_modifiers,
    get_status_stat_modifiers,
    hydrate_weapon_coating,
    is_weapon_coating_status,
    lookup_status_registry_entry,
    parse_weapon_coating_from_statuses,
    tick_dot_damage,
    tick_status_instance_timers,
)
from .attributes import (
    build_equipment_by_slot,
    calculate_combat_attributes,
    compute_effective_special_modifiers,
    format_combat_attributes_text,
)
from .enemy_profiles import (
    TIER_OFFENSE_BONUS_TABLE,
)
from .vitals_ledger import (
    VALID_VITALS_EVENT_KINDS,
    VitalsLedgerEntry,
    create_vitals_ledger,
    record_vitals_event,
    to_serializable_ledger,
)
from .bridge import (
    CombatContext,
    CombatModifierChip,
    CombatScenarioAdapter,
    StandardCombatAdapter,
    emit_combat_event,
    gather_combat_context,
    get_scenario_adapter,
    register_context_provider,
    register_scenario_adapter,
)
from .adapters import AnomalousCombatAdapter
from .bridges import (
    AFFINITY_DEVOTED_THRESHOLD,
    AFFINITY_TRUSTED_THRESHOLD,
    AUTHORITY_STANDING_THRESHOLD,
    CAMARADERIE_ELITE_BOSS_DELTA,
    CAMARADERIE_STANDARD_DELTA,
    GUARDIAN_INTERCEPT_DAMAGE_MULT,
    HEAVY_COVER_RANGED_DT_BONUS,
    HEAVY_COVER_RANGED_EVA_BONUS,
    HEAVY_HIT_COMPOSURE_HP_RATIO,
    LIGHT_COVER_RANGED_DT_BONUS,
    LIGHT_COVER_RANGED_EVA_BONUS,
    LOUD_COMBAT_NOISE_THRESHOLD,
    MORALE_PARLEY_HP_THRESHOLD,
    PRONE_INIT_MOD,
    PRONE_MELEE_EVA_MOD,
    PRONE_RANGED_EVA_MOD,
    RESTRAINED_EVA_MOD,
    RESTRAINED_INIT_MOD,
    SYNERGY_FOLLOWUP_DAMAGE_MULT,
    TACTICAL_INTEL_ACC_BONUS,
    TACTICAL_INTEL_WEAKNESS_DMG_MULT,
    TRAIT_AI_GROUPS,
    anchor_actor_cover,
    apply_combat_acoustic_alert,
    apply_combat_garment_and_composure_wear,
    classify_combat_action_noise,
    clear_actor_cover,
    compute_break_free_chance,
    compute_combat_vanish_odds,
    compute_effective_cover_modifiers,
    compute_morale_parley_bonus,
    handle_social_combat_ended,
    handle_spatial_combat_ended,
    handle_spatial_combat_round_resolved,
    handle_world_combat_ended,
    is_session_realm_locked_down,
    is_tactical_intel_round_one,
    register_all_combat_bridges,
    register_social_bridge,
    register_spatial_bridge,
    register_world_bridge,
    resolve_actor_posture_state,
    resolve_attack_range_band,
    resolve_best_room_cover_prop,
    resolve_combat_retreat,
    resolve_companion_affinity,
    resolve_companion_trait_ai_profile,
    resolve_cover_bonuses,
    social_context_provider,
    spatial_context_provider,
    world_context_provider,
)
from .initiative import (
    ACTION_PRIORITY,
    SIDE_RANK,
    compute_initiative_score,
    get_action_priority,
    predict_initiative_order,
    sort_turn_queue,
)
from .custom_classifier import (
    classify_custom_combat_action,
)
from .round_engine import (
    build_round_queue,
    evaluate_pre_lethal_hooks,
    execute_dynamic_round,
)
from .report import (
    TERMINAL_OUTCOMES,
    build_combat_report,
    is_auto_non_lethal_scenario,
    resolve_scenario_extraction,
    stabilize_downed_companions,
)
from .player_spells import compute_hybrid_spell_heal
from .player_turn import resolve_player_step
from .ally_turn import resolve_ally_step
from .enemy_turn import resolve_enemy_step
