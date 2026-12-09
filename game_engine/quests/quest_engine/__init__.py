"""Turn-time quest engine package: Story Quest generation, updates, consequences, and pre-turn resolution.

Belongs here: lossless re-export barrel and proxy binding across `story_generation`, `updates`, `items_comms`, `consequences`, `pre_turn_waypoints`, and `pre_turn`.
Does not belong here: static quest blueprints (`mechanics/narrative/quests/`) or SQLite quest storage (`db/quests/`).
"""
from __future__ import annotations

import db
from db.core.module_proxy import install_submodule_proxy as _install_submodule_proxy

from . import (
    consequences as _consequences_mod,
    items_comms as _items_comms_mod,
    pre_turn as _pre_turn_mod,
    pre_turn_waypoints as _pre_turn_waypoints_mod,
    story_generation as _story_generation_mod,
    updates as _updates_mod,
)
from .consequences import (
    apply_quest_approach_effects,
    apply_quest_failure_consequences,
    can_accept_festival_bounty,
    can_accept_minor_bounty,
    can_accept_rumor_investigation,
    can_accept_side_bounty,
    check_and_expire_overdue_quests,
    check_and_extract_defeated_suspect_evidence,
    forfeit_side_bounty,
    handle_failed_quest_skill_check,
    is_quest_in_turn_in_grace_period,
    trigger_pending_retaliation_if_eligible,
)
from .items_comms import (
    consume_quest_delivery_item_if_needed,
    grant_stage_acquisition_item_if_needed,
    send_quest_comms_message,
    trigger_stage2_midquest_comms_if_eligible,
)
from .pre_turn import (
    _resolve_pre_turn_quests_impl,
    _should_defer_dossier_turn_in,
    resolve_pre_turn_quests_and_clues,
)
from .story_generation import (
    _is_similar_clue,
    _is_valid_investigation_note,
    create_contextual_story_quest_data,
    ensure_story_quest_exists,
    generate_story_quest,
    sync_deterministic_campaign_goals,
)
from .updates import (
    apply_quest_update,
    evaluate_quest_state_predicates,
)

_SUBMODULES = (
    _items_comms_mod,
    _story_generation_mod,
    _updates_mod,
    _consequences_mod,
    _pre_turn_waypoints_mod,
    _pre_turn_mod,
)
_SUBMODULE_NAMES = frozenset(
    {
        "story_generation",
        "updates",
        "items_comms",
        "consequences",
        "pre_turn_waypoints",
        "pre_turn",
    }
)

_install_submodule_proxy(
    __name__,
    _SUBMODULES,
    _SUBMODULE_NAMES,
    cls_name="_QuestEnginePackageModule",
)

__all__ = [
    "apply_quest_approach_effects",
    "apply_quest_failure_consequences",
    "apply_quest_update",
    "can_accept_festival_bounty",
    "can_accept_minor_bounty",
    "can_accept_rumor_investigation",
    "can_accept_side_bounty",
    "check_and_expire_overdue_quests",
    "check_and_extract_defeated_suspect_evidence",
    "consume_quest_delivery_item_if_needed",
    "create_contextual_story_quest_data",
    "ensure_story_quest_exists",
    "evaluate_quest_state_predicates",
    "forfeit_side_bounty",
    "generate_story_quest",
    "grant_stage_acquisition_item_if_needed",
    "handle_failed_quest_skill_check",
    "is_quest_in_turn_in_grace_period",
    "resolve_pre_turn_quests_and_clues",
    "send_quest_comms_message",
    "sync_deterministic_campaign_goals",
    "trigger_pending_retaliation_if_eligible",
    "trigger_stage2_midquest_comms_if_eligible",
]
