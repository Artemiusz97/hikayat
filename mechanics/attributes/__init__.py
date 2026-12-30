from __future__ import annotations

"""Pure Layer-2 Core Attributes package facade.

Re-exports all public constants, vital formulas, scaling helpers, and
difference-check evaluators from `mechanics/attributes/`.
"""

from .apex import (
    BREAKPOINT_SPECS,
    build_qualitative_actor_cue,
    compute_allocation_preview,
    evaluate_attribute_passives,
    resolve_apex_stat,
    resolve_aptitude_build_title,
)
from .checks import (
    compute_difference_chance,
    compute_opposed_edge_hint,
    compute_opposed_social_target,
    evaluate_choice_odds,
    is_choice_pyrrhic_eligible,
)
from .constants import (
    APEX_MIN_LEVEL,
    APEX_POINT_COST,
    APEX_STAT_VALUE,
    APEX_TITLES,
    APTITUDE_BUILD_TITLES,
    ATTRIBUTE_GROUPS,
    BASE_STAT_VALUE,
    CLASS_SUGGESTED_SPREADS,
    CORE_ATTRIBUTES,
    MAX_LEVEL,
    MAX_STAT_VALUE,
    OPPOSED_CATEGORY_OFFSETS,
    OPPOSED_SOCIAL_MATCHUPS,
    POINT_BUY_POOL,
    ROLE_VITAL_SCALARS,
    STAT_COLUMN_MAP,
    XP_REWARDS,
)
from .npc_profiles import (
    compute_npc_stat_budget,
    generate_npc_intrinsic_profile,
    resolve_npc_dossier_visibility,
)
from .scaling import (
    chapter_level_floor,
    compute_catchup_xp_mult,
    compute_encounter_target_level,
    cumulative_xp_for_level,
    scale_virtual_loadout,
    xp_needed_for_level,
)
from .vitals import (
    compute_role_vitals,
    derive_hp,
    derive_mp,
    derive_regen,
)

__all__ = [
    "APEX_MIN_LEVEL",
    "APEX_POINT_COST",
    "APEX_STAT_VALUE",
    "APEX_TITLES",
    "APTITUDE_BUILD_TITLES",
    "ATTRIBUTE_GROUPS",
    "BASE_STAT_VALUE",
    "BREAKPOINT_SPECS",
    "CLASS_SUGGESTED_SPREADS",
    "CORE_ATTRIBUTES",
    "MAX_LEVEL",
    "MAX_STAT_VALUE",
    "OPPOSED_CATEGORY_OFFSETS",
    "OPPOSED_SOCIAL_MATCHUPS",
    "POINT_BUY_POOL",
    "ROLE_VITAL_SCALARS",
    "STAT_COLUMN_MAP",
    "XP_REWARDS",
    "build_qualitative_actor_cue",
    "chapter_level_floor",
    "compute_allocation_preview",
    "compute_catchup_xp_mult",
    "compute_difference_chance",
    "compute_encounter_target_level",
    "compute_npc_stat_budget",
    "compute_opposed_edge_hint",
    "compute_opposed_social_target",
    "compute_role_vitals",
    "cumulative_xp_for_level",
    "derive_hp",
    "derive_mp",
    "derive_regen",
    "evaluate_attribute_passives",
    "evaluate_choice_odds",
    "generate_npc_intrinsic_profile",
    "is_choice_pyrrhic_eligible",
    "resolve_apex_stat",
    "resolve_aptitude_build_title",
    "resolve_npc_dossier_visibility",
    "scale_virtual_loadout",
    "xp_needed_for_level",
]
