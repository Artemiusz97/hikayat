"""Hikayat Bounty Board & Quest Archetypes facade preserving stable `mechanics.narrative.quests.bounty` imports.

Belongs here: lossless re-export barrel and submodule proxy over depth-3 `bounty_*.py` siblings.
Does not belong here: SQLite persistence (`db/quests/`) or Web UI rendering (`api/`).
"""
from __future__ import annotations

import db
from content import scenario_data
from llm_client import call_llm_json
from mechanics.narrative.scene.dossier_compiler import is_safe_sanctuary_location

from . import bounty_board as _bounty_board_mod
from . import bounty_catalog as _bounty_catalog_mod
from . import bounty_factions as _bounty_factions_mod
from . import bounty_lifecycle as _bounty_lifecycle_mod
from . import bounty_scoping as _bounty_scoping_mod
from . import festival_bounties as _festival_bounties_mod
from .bounty_board import (
    _build_school_club_fallback_bounties,
    generate_bounty_board,
)
from .bounty_catalog import (
    ANOMALOUS_BOUNTY_ARCHETYPES,
    ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS,
    ARCHETYPES_BY_SCENARIO,
    BOUNTY_BOARD_SCHEMA,
    BOUNTY_BOARD_SYSTEM_PROMPT,
    QUEST_TYPE_ICONS,
    _resolve_session_location,
    _safe_bounty_int,
    build_bounty_system_prompt,
    get_archetypes_for_scenario,
    get_bounty_board_title_name,
    get_quest_type_icon,
    get_scenario_archetype_prompt_note,
    log,
    resolve_bounty_archetype_key,
    resolve_or_seed_bounty_client,
)
from .bounty_factions import (
    FACTION_BOUNTY_SCHEMA,
    FACTION_BOUNTY_SYSTEM_PROMPT,
    build_consequence_followup_bounty,
    generate_faction_bounty_board,
    get_faction_rep_reward_from_quest,
    seed_contact_commission_if_eligible,
)
from .bounty_lifecycle import (
    dispatch_anomalous_mandatory_daily_bounty,
    evaluate_anomalous_bounty_eligibility,
    parse_anomalous_quest_board_source,
    replenish_daily_bounties_deterministic,
    should_confiscate_anomalous_combat_loot,
)
from .bounty_scoping import (
    _ANOMALOUS_CONSOLIDATED_COMPLEX_IDS,
    _ANOMALOUS_SAFE_HQ_FACILITY_IDS,
    _FACTION_BOARD_SOURCES,
    _SCHOOL_BOARD_SOURCES,
    _SCHOOL_QUEST_TYPE_TOKENS,
    _SCHOOL_TEXT_TOKENS,
    _build_anomalous_fallback_bounties,
    _collect_anomalous_bounty_candidate_locations,
    _extract_bounties_list,
    _filter_general_bounties,
    _filter_locations_anti_self_target,
    _filter_locs_by_realm,
    _get_session_curr_realm_id,
    _should_wiretap_reveal_dossier,
    classify_bounty_scope,
    cleanup_stale_adult_school_bounties,
    is_school_bounty_quest,
)
from .festival_bounties import (
    extract_apex_quest_metadata,
    is_festival_bounty_quest,
    is_seasonal_apex_contract,
    record_seasonal_apex_completion_and_grant_trophy,
    sync_festival_bounties_for_session,
    sync_seasonal_apex_contract_for_session,
)
from content.module_proxy import install_submodule_proxy as _install_submodule_proxy

_SUBMODULES = (
    _bounty_catalog_mod,
    _bounty_scoping_mod,
    _bounty_board_mod,
    _bounty_factions_mod,
    _bounty_lifecycle_mod,
    _festival_bounties_mod,
)
_SUBMODULE_NAMES = frozenset(
    {
        "bounty_catalog",
        "bounty_scoping",
        "bounty_board",
        "bounty_factions",
        "bounty_lifecycle",
        "festival_bounties",
    }
)

_install_submodule_proxy(
    __name__,
    _SUBMODULES,
    _SUBMODULE_NAMES,
    cls_name="_BountyFacadeModule",
)

__all__ = [
    "ANOMALOUS_BOUNTY_ARCHETYPES",
    "ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS",
    "ARCHETYPES_BY_SCENARIO",
    "BOUNTY_BOARD_SCHEMA",
    "BOUNTY_BOARD_SYSTEM_PROMPT",
    "FACTION_BOUNTY_SCHEMA",
    "FACTION_BOUNTY_SYSTEM_PROMPT",
    "QUEST_TYPE_ICONS",
    "_ANOMALOUS_CONSOLIDATED_COMPLEX_IDS",
    "_ANOMALOUS_SAFE_HQ_FACILITY_IDS",
    "_FACTION_BOARD_SOURCES",
    "_SCHOOL_BOARD_SOURCES",
    "_SCHOOL_QUEST_TYPE_TOKENS",
    "_SCHOOL_TEXT_TOKENS",
    "_build_anomalous_fallback_bounties",
    "_build_school_club_fallback_bounties",
    "_collect_anomalous_bounty_candidate_locations",
    "_extract_bounties_list",
    "_filter_general_bounties",
    "_filter_locations_anti_self_target",
    "_filter_locs_by_realm",
    "_get_session_curr_realm_id",
    "_resolve_session_location",
    "_safe_bounty_int",
    "_should_wiretap_reveal_dossier",
    "build_bounty_system_prompt",
    "build_consequence_followup_bounty",
    "call_llm_json",
    "classify_bounty_scope",
    "cleanup_stale_adult_school_bounties",
    "db",
    "dispatch_anomalous_mandatory_daily_bounty",
    "evaluate_anomalous_bounty_eligibility",
    "extract_apex_quest_metadata",
    "generate_bounty_board",
    "generate_faction_bounty_board",
    "get_archetypes_for_scenario",
    "get_bounty_board_title_name",
    "get_faction_rep_reward_from_quest",
    "get_quest_type_icon",
    "get_scenario_archetype_prompt_note",
    "is_festival_bounty_quest",
    "is_safe_sanctuary_location",
    "is_school_bounty_quest",
    "is_seasonal_apex_contract",
    "log",
    "parse_anomalous_quest_board_source",
    "record_seasonal_apex_completion_and_grant_trophy",
    "replenish_daily_bounties_deterministic",
    "resolve_bounty_archetype_key",
    "resolve_or_seed_bounty_client",
    "scenario_data",
    "seed_contact_commission_if_eligible",
    "should_confiscate_anomalous_combat_loot",
    "sync_festival_bounties_for_session",
    "sync_seasonal_apex_contract_for_session",
]
