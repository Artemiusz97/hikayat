"""Quest, bounty, Caseboard clue, waypoint, and campaign epilogue persistence (`db.quests`).

Belongs here: SQLite helpers for quests, bounty boards, clues, waypoints, and epilogue branches with proxy support. Does not belong here: clue deduction scoring (`mechanics/narrative/quests/`) or API payloads (`api/routes/codex_phone/`).
"""
from __future__ import annotations

import db
from ..core import UnitOfWork, _safe_int_db, get_conn
from ..core.module_proxy import install_submodule_proxy as _install_submodule_proxy
from . import (
    bounties as _mod_bounties,
    clues as _mod_clues,
    core as _mod_core,
    epilogue as _mod_epilogue,
)
from .bounties import (
    claim_quest_reward,
    expire_quest_and_waypoints,
    fail_quest_and_waypoints,
    increment_quest_strikes,
    reset_quest_strikes,
    set_quest_resolution_approach,
)
from .clues import (
    add_session_clue,
    apply_caseboard_breakthrough_to_quests,
    get_session_clue_by_id,
    get_session_clues,
    synthesize_deduction_clue,
    verify_session_clue,
)
from .core import (
    _clean_sub_objectives_for_storage,
    _enrich_quest_dict,
    _hydrate_quest_waypoint_for_enrichment,
    _normalize_loc_arrow,
    _preload_waypoint_schedule_ctx,
    _serialize_quest_anomaly_blueprint_col,
    append_quest_note_flag_in_db,
    compute_quest_main_progress_ratio,
    delete_quest_waypoints,
    get_active_quest_sub_objectives,
    get_active_story_quest,
    get_minimal_story_quest,
    get_quest_by_id,
    get_quest_waypoint_target_location,
    get_quests,
    get_session_quests,
    is_quest_main_objectives_complete,
    update_quest_anomaly_blueprint,
    update_quest_status,
    upsert_quest,
)
from .epilogue import (
    _hydrate_waypoint_row,
    _loc_leaf_norm,
    _stage_has_genuine_clue_evidence,
    advance_waypoint,
    batch_update_quest_waypoint_labels,
    get_active_waypoint,
    get_all_session_active_waypoints,
    get_quest_waypoint_labels,
    get_quest_waypoints,
    get_session_campaign_goals,
    get_session_chapter,
    get_story_active_waypoints_for_schedule,
    mark_sub_objective_completed_in_quest,
    reconcile_structured_quest_split_brain,
    save_quest_waypoints,
    set_session_chapter,
    sync_quest_projection_from_dossier,
    unlock_climax_waypoint,
    update_session_campaign_goals,
    update_waypoint_resource_progress,
)

_SUBMODULES = (_mod_core, _mod_epilogue, _mod_clues, _mod_bounties)
_SUBMODULE_NAMES = frozenset({"core", "epilogue", "clues", "bounties"})

_install_submodule_proxy(__name__, _SUBMODULES, _SUBMODULE_NAMES, cls_name="_QuestsPackageModule")

__all__ = [
    "UnitOfWork",
    "_clean_sub_objectives_for_storage",
    "_enrich_quest_dict",
    "_hydrate_quest_waypoint_for_enrichment",
    "_hydrate_waypoint_row",
    "_loc_leaf_norm",
    "_normalize_loc_arrow",
    "_preload_waypoint_schedule_ctx",
    "_safe_int_db",
    "_serialize_quest_anomaly_blueprint_col",
    "_stage_has_genuine_clue_evidence",
    "add_session_clue",
    "advance_waypoint",
    "append_quest_note_flag_in_db",
    "apply_caseboard_breakthrough_to_quests",
    "batch_update_quest_waypoint_labels",
    "claim_quest_reward",
    "compute_quest_main_progress_ratio",
    "db",
    "delete_quest_waypoints",
    "expire_quest_and_waypoints",
    "fail_quest_and_waypoints",
    "get_active_quest_sub_objectives",
    "get_active_story_quest",
    "get_active_waypoint",
    "get_all_session_active_waypoints",
    "get_conn",
    "get_minimal_story_quest",
    "get_quest_by_id",
    "get_quest_waypoint_labels",
    "get_quest_waypoint_target_location",
    "get_quest_waypoints",
    "get_quests",
    "get_session_campaign_goals",
    "get_session_chapter",
    "get_session_clue_by_id",
    "get_session_clues",
    "get_session_quests",
    "get_story_active_waypoints_for_schedule",
    "increment_quest_strikes",
    "is_quest_main_objectives_complete",
    "mark_sub_objective_completed_in_quest",
    "reconcile_structured_quest_split_brain",
    "reset_quest_strikes",
    "save_quest_waypoints",
    "set_quest_resolution_approach",
    "set_session_chapter",
    "sync_quest_projection_from_dossier",
    "synthesize_deduction_clue",
    "unlock_climax_waypoint",
    "update_quest_anomaly_blueprint",
    "update_quest_status",
    "update_session_campaign_goals",
    "update_waypoint_resource_progress",
    "upsert_quest",
    "verify_session_clue",
]
