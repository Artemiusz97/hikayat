"""Modular Factions & Reputation Engine facade preserving stable `mechanics.social.factions.factions_engine` imports.

Belongs here: lossless re-export barrel and submodule proxy over depth-3 `factions_*.py` siblings.
Does not belong here: SQLite route handlers (`api/`) or standalone business logic.
"""
from __future__ import annotations

from content import scenario_data

from . import factions_access as _factions_access_mod
from . import factions_anomalous as _factions_anomalous_mod
from . import factions_catalog as _factions_catalog_mod
from . import factions_leadership as _factions_leadership_mod
from . import factions_rosters as _factions_rosters_mod
from .factions_access import (
    _MAJOR_CLUB_FACILITY_SPECS,
    check_rival_or_hostile_turf_block,
    get_active_perks,
    get_anomalous_faction_perks_list,
    get_anomalous_promotion_tier_info,
    get_faction_category_tag,
    infer_anomalous_faction_archetype,
    is_nsfw_salon_faction,
    is_school_club_faction,
    resolve_board_club_faction_for_location,
    validate_club_quartermaster_hours,
    validate_faction_hq_action_access,
    validate_major_club_subroom_action,
)
from .factions_anomalous import (
    get_agent_dossier_summary,
    get_anomalous_faction_state,
    join_or_transfer_anomalous_faction,
    save_anomalous_faction_state,
    update_agent_promotion_reputation,
)
from .factions_catalog import (
    ANOMALOUS_DISTRUSTED_ARCHETYPES,
    ANOMALOUS_FACTION_SPECS,
    ANOMALOUS_JOINABLE_ARCHETYPES,
    ANOMALOUS_OUTLAW_ARCHETYPES,
    ANOMALOUS_PROMOTION_TIERS,
    FACTION_HIERARCHIES,
    FACTION_TIERS,
    MAX_REPUTATION,
    MIN_REPUTATION,
    SCHOOL_CLUB_CATEGORIES,
    faction_bonus_active,
    get_anomalous_faction_spec,
    get_anomalous_promotion_tiers_for_archetype,
    get_eligible_rank,
    get_faction_discount,
    get_faction_modifier,
    get_faction_tier,
    get_hierarchy,
    get_rank_title,
    guess_hierarchy_template,
    infer_default_hq_location,
    is_spirit_court_faction,
)
from .factions_leadership import (
    _random_npc_name,
    format_llm_faction_context,
    format_llm_faction_standings,
    format_llm_player_faction_block,
    generate_procedural_leadership_roster,
    get_incumbent_at_rank,
    get_npc_affiliation_chance,
    get_player_faction_social_modifier,
    get_promotion_trial_directive,
    process_faction_succession_on_day_rollover,
    promote_player_in_roster,
    reconcile_faction_officer_binding,
    remove_player_from_roster,
    resolve_faction_bound_slot_holder,
    should_npc_have_faction,
)
from .factions_rosters import (
    _build_school_faction_roster,
    _match_school_roster_to_faction,
    _reconcile_school_starter_factions_and_rivals,
    _reconcile_school_starter_factions_and_rivals_tx,
    _role_leadership_rank_weight,
    _seed_faction_roster_lorebook,
    backfill_missing_faction_npc_ids,
    bind_starter_faction_officers_to_world_roster,
    ensure_session_factions_seeded,
    ensure_starter_factions,
    sync_faction_rosters_with_contacts,
)

from content.module_proxy import install_submodule_proxy as _install_submodule_proxy

_SUBMODULES = (
    _factions_catalog_mod,
    _factions_access_mod,
    _factions_leadership_mod,
    _factions_rosters_mod,
    _factions_anomalous_mod,
)
_SUBMODULE_NAMES = frozenset(
    {
        "factions_catalog",
        "factions_access",
        "factions_leadership",
        "factions_rosters",
        "factions_anomalous",
    }
)

_install_submodule_proxy(
    __name__,
    _SUBMODULES,
    _SUBMODULE_NAMES,
    cls_name="_FactionsEngineFacadeModule",
)

__all__ = [
    "ANOMALOUS_DISTRUSTED_ARCHETYPES",
    "ANOMALOUS_FACTION_SPECS",
    "ANOMALOUS_JOINABLE_ARCHETYPES",
    "ANOMALOUS_OUTLAW_ARCHETYPES",
    "ANOMALOUS_PROMOTION_TIERS",
    "FACTION_HIERARCHIES",
    "FACTION_TIERS",
    "MAX_REPUTATION",
    "MIN_REPUTATION",
    "SCHOOL_CLUB_CATEGORIES",
    "_MAJOR_CLUB_FACILITY_SPECS",
    "_build_school_faction_roster",
    "_match_school_roster_to_faction",
    "_random_npc_name",
    "_reconcile_school_starter_factions_and_rivals",
    "_reconcile_school_starter_factions_and_rivals_tx",
    "_role_leadership_rank_weight",
    "_seed_faction_roster_lorebook",
    "backfill_missing_faction_npc_ids",
    "bind_starter_faction_officers_to_world_roster",
    "check_rival_or_hostile_turf_block",
    "ensure_session_factions_seeded",
    "ensure_starter_factions",
    "faction_bonus_active",
    "format_llm_faction_context",
    "format_llm_faction_standings",
    "format_llm_player_faction_block",
    "generate_procedural_leadership_roster",
    "get_active_perks",
    "get_agent_dossier_summary",
    "get_anomalous_faction_perks_list",
    "get_anomalous_faction_spec",
    "get_anomalous_faction_state",
    "get_anomalous_promotion_tier_info",
    "get_anomalous_promotion_tiers_for_archetype",
    "get_eligible_rank",
    "get_faction_category_tag",
    "get_faction_discount",
    "get_faction_modifier",
    "get_faction_tier",
    "get_hierarchy",
    "get_incumbent_at_rank",
    "get_npc_affiliation_chance",
    "get_player_faction_social_modifier",
    "get_promotion_trial_directive",
    "get_rank_title",
    "guess_hierarchy_template",
    "infer_anomalous_faction_archetype",
    "infer_default_hq_location",
    "is_nsfw_salon_faction",
    "is_school_club_faction",
    "is_spirit_court_faction",
    "join_or_transfer_anomalous_faction",
    "process_faction_succession_on_day_rollover",
    "promote_player_in_roster",
    "reconcile_faction_officer_binding",
    "remove_player_from_roster",
    "resolve_board_club_faction_for_location",
    "resolve_faction_bound_slot_holder",
    "save_anomalous_faction_state",
    "scenario_data",
    "should_npc_have_faction",
    "sync_faction_rosters_with_contacts",
    "update_agent_promotion_reputation",
    "validate_club_quartermaster_hours",
    "validate_faction_hq_action_access",
    "validate_major_club_subroom_action",
]
