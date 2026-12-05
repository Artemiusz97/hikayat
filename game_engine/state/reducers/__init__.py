"""Deterministic post-LLM state reducer package with lossless submodule proxy forwarding.

Belongs here: re-exports of `_status_effect_text`, `_resolve_current_turn_1based`, `_evaluate_npc_milestones`, `_reduce_quests_and_waypoints`, `_reduce_vitals_and_inventory`, `_reduce_factions`, `_reduce_deterministic_waypoints`, `_reduce_physical_state_and_memories`, `_reduce_entities_and_gifts`, and `_reduce_media_capture`.
Does not belong here: turn pipeline orchestration (`game_engine/state/core.py`) or SQLite schema definitions (`db/`).
"""
from __future__ import annotations

# Ensure scene EventBus subscribers (QuestCompletedEvent, LocationChangedEvent, etc.) are registered
import mechanics.narrative.scene.event_handlers as _scene_event_handlers
from db.core.module_proxy import install_submodule_proxy as _install_submodule_proxy

from . import (
    entities_media as _entities_media_mod,
    milestones_quests as _milestones_quests_mod,
    physical_intimacy as _physical_intimacy_mod,
    physical_pipeline as _physical_pipeline_mod,
    physical_transitions as _physical_transitions_mod,
    vitals_factions as _vitals_factions_mod,
)
from .entities_media import (
    _reduce_entities_and_gifts,
    _reduce_media_capture,
)
from .milestones_quests import (
    _evaluate_npc_milestones,
    _reduce_deterministic_waypoints,
    _reduce_quests_and_waypoints,
    _resolve_current_turn_1based,
    _status_effect_text,
)
from .physical_pipeline import _reduce_physical_state_and_memories
from .vitals_factions import (
    _reduce_factions,
    _reduce_vitals_and_inventory,
)

_SUBMODULES = (
    _milestones_quests_mod,
    _vitals_factions_mod,
    _physical_transitions_mod,
    _physical_intimacy_mod,
    _physical_pipeline_mod,
    _entities_media_mod,
)
_SUBMODULE_NAMES = frozenset(
    {
        "milestones_quests",
        "vitals_factions",
        "physical_transitions",
        "physical_intimacy",
        "physical_pipeline",
        "entities_media",
    }
)

_install_submodule_proxy(
    __name__,
    _SUBMODULES,
    _SUBMODULE_NAMES,
    cls_name="_StateReducersPackageModule",
)

__all__ = [
    "_status_effect_text",
    "_resolve_current_turn_1based",
    "_evaluate_npc_milestones",
    "_reduce_quests_and_waypoints",
    "_reduce_vitals_and_inventory",
    "_reduce_factions",
    "_reduce_deterministic_waypoints",
    "_reduce_physical_state_and_memories",
    "_reduce_entities_and_gifts",
    "_reduce_media_capture",
]
