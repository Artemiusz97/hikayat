"""Deterministic post-LLM state reducers, vitals/resource normalization, and turn history pushers.

Belongs here: reducer pipelines (`reducers.py`, `social.py`), pre-turn resource resolution, and scene payload extractors. Does not belong here: raw SQLite table definitions (`db/`) or FastAPI WebSocket emission (`api/`).
"""
from __future__ import annotations

from .constants import (_ITEM_BLOCKLIST, ENABLE_DYNAMIC_MULTIPASS)
from .helpers import (extract_scene_fields, get_combined_narrative, is_check_success)
from .core import (log, resolve_pre_turn_vitals_and_resources, apply_outcome, push_history)
from .reducers import (_evaluate_npc_milestones, _reduce_quests_and_waypoints, _reduce_vitals_and_inventory, _reduce_factions, _reduce_deterministic_waypoints, _reduce_physical_state_and_memories, _reduce_entities_and_gifts, _reduce_media_capture)
from .social import (_reduce_social_and_milestones)

__all__ = ['_ITEM_BLOCKLIST', 'ENABLE_DYNAMIC_MULTIPASS', 'log', 'extract_scene_fields', 'get_combined_narrative', 'is_check_success', 'resolve_pre_turn_vitals_and_resources', 'apply_outcome', 'push_history', '_evaluate_npc_milestones', '_reduce_quests_and_waypoints', '_reduce_vitals_and_inventory', '_reduce_factions', '_reduce_deterministic_waypoints', '_reduce_physical_state_and_memories', '_reduce_entities_and_gifts', '_reduce_media_capture', '_reduce_social_and_milestones']
