"""Turn-time social, relationship, commitment, disclosure, and etiquette package.

Belongs here: lossless re-export barrel and proxy binding across `helpers`, `contact_updates`, `milestones_ripples`, `post_turn`, `pre_turn_factions`, and `pre_turn`.
Does not belong here: SQLite persistence tables (`db/social/`) or FastAPI formatting (`api/`).
"""
from __future__ import annotations

import db
from db.core.module_proxy import install_submodule_proxy as _install_submodule_proxy

from . import (
    contact_updates as _contact_updates_mod,
    enemy_promotion as _enemy_promotion_mod,
    helpers as _helpers_mod,
    milestones_ripples as _milestones_ripples_mod,
    post_turn as _post_turn_mod,
    pre_turn as _pre_turn_mod,
    pre_turn_factions as _pre_turn_factions_mod,
)
from .enemy_promotion import promote_enemy_to_npc, stage_surrendered_enemy_as_neutral_npc
from .helpers import (
    _is_child_npc_for_social,
    _promote_roster_npc_to_contact,
    _resolve_player_social_impression_bonus,
    _resolve_social_npc_age_group,
)
from .post_turn import _reduce_social_and_milestones
from .pre_turn import resolve_pre_turn_social_and_disclosures

_SUBMODULES = (
    _helpers_mod,
    _contact_updates_mod,
    _enemy_promotion_mod,
    _milestones_ripples_mod,
    _post_turn_mod,
    _pre_turn_factions_mod,
    _pre_turn_mod,
)
_SUBMODULE_NAMES = frozenset(
    {
        "helpers",
        "contact_updates",
        "enemy_promotion",
        "milestones_ripples",
        "post_turn",
        "pre_turn_factions",
        "pre_turn",
    }
)

_install_submodule_proxy(
    __name__,
    _SUBMODULES,
    _SUBMODULE_NAMES,
    cls_name="_StateSocialPackageModule",
)

__all__ = [
    "resolve_pre_turn_social_and_disclosures",
    "_reduce_social_and_milestones",
    "_resolve_player_social_impression_bonus",
    "_resolve_social_npc_age_group",
    "_is_child_npc_for_social",
    "_promote_roster_npc_to_contact",
    "promote_enemy_to_npc",
    "stage_surrendered_enemy_as_neutral_npc",
]
