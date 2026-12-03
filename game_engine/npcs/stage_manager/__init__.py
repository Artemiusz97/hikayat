"""Pre-turn and post-turn stage management package with lossless submodule proxy forwarding.

Belongs here: explicit facade re-exports for all public and test-consumed helpers from `helpers`,
`role_spawning`, `destination_resolver`, `presence_staging`, `pre_turn`, and `post_turn`.
Does not belong here: direct spatial pathfinding implementations (`mechanics/world/locations/`)
or NPC schedule definitions (`mechanics/world/presence/`).
"""
from __future__ import annotations

from db.core.module_proxy import install_submodule_proxy as _install_submodule_proxy
from mechanics.characters.persona.actor_card import derive_initial_micro_blocking
from mechanics.world.locations import RESERVED_STAGE_STATE_KEYS, resolve_player_actor_key

from . import (
    destination_resolver as _destination_resolver_mod,
    helpers as _helpers_mod,
    post_turn as _post_turn_mod,
    pre_turn as _pre_turn_mod,
    presence_staging as _presence_staging_mod,
    role_spawning as _role_spawning_mod,
)
from .helpers import (
    _ensure_parent_facility_seeded,
    _merge_staged_roster_ops,
    _resolve_action_anchor_update,
    _resolve_active_turn_1based,
    _resolve_anchor_char_name,
    _resolve_facility_node_for_stage,
    _run_stage_presence_check,
    _session_has_world_nodes,
)
from .post_turn import (
    apply_llm_actor_pose_micro_updates,
    format_ring2_attentive_peer_cues,
    resolve_post_turn_stage_delta,
    update_stage_blocking_and_composure_post_turn,
)
from .pre_turn import compute_pre_turn_stage
from .role_spawning import _spawn_canonical_role_npc_pre_turn

_SUBMODULES = (
    _helpers_mod,
    _role_spawning_mod,
    _destination_resolver_mod,
    _presence_staging_mod,
    _pre_turn_mod,
    _post_turn_mod,
)
_SUBMODULE_NAMES = frozenset(
    {
        "helpers",
        "role_spawning",
        "destination_resolver",
        "presence_staging",
        "pre_turn",
        "post_turn",
    }
)

_install_submodule_proxy(
    __name__,
    _SUBMODULES,
    _SUBMODULE_NAMES,
    cls_name="_StageManagerPackageModule",
)

__all__ = [
    "RESERVED_STAGE_STATE_KEYS",
    "resolve_player_actor_key",
    "derive_initial_micro_blocking",
    "_resolve_anchor_char_name",
    "_resolve_action_anchor_update",
    "_session_has_world_nodes",
    "_resolve_facility_node_for_stage",
    "_resolve_active_turn_1based",
    "_merge_staged_roster_ops",
    "_ensure_parent_facility_seeded",
    "_run_stage_presence_check",
    "_spawn_canonical_role_npc_pre_turn",
    "compute_pre_turn_stage",
    "apply_llm_actor_pose_micro_updates",
    "update_stage_blocking_and_composure_post_turn",
    "format_ring2_attentive_peer_cues",
    "resolve_post_turn_stage_delta",
]
