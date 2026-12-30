"""Pure Layer-2 enemy taxonomy, synthesis, move kits, tactical AI, packs, and Bestiary package.

Belongs here: catalog accessors, 5-pillar chassis taxonomy, unified stats/vitals, Option A gear
synthesis, procedural move kits, tactical AI, coordinated encounter packs, and Bestiary payloads.
Does not belong here: SQLite persistence (`db/`), turn orchestration (`services/`), or delivery (`api/`).
"""
from __future__ import annotations

from .ai import (
    apply_leader_death_morale_cascade,
    evaluate_morale_profile_rout,
    select_enemy_action,
)
from .anomalous_bridge import (
    capture_singular_folklore_state,
    instantiate_unified_anomaly_enemy,
    restore_singular_folklore_state,
)
from .bestiary import (
    BESTIARY_ARCHIVE_MODE_LABELS,
    BESTIARY_ELEMENT_LABELS,
    BESTIARY_STAGE_LABELS,
    BESTIARY_STAGE_RANK,
    BESTIARY_TAB_LABELS,
    build_bestiary_payload,
    compute_bestiary_stage,
)
from .catalog import (
    DEFAULT_GENRE_FAMILY,
    DEFAULT_LINEAGE_ID,
    DEFAULT_ROLE_ID,
    get_affix,
    get_lineage,
    get_pack_templates,
    get_role,
    get_species,
    list_species_for_genre,
    map_legacy_archetype_to_role,
    resolve_enemy_genre_family,
)
from .equipment import (
    build_carried_consumable_cues,
    build_visible_gear_summary,
    extract_enemy_loot_candidates,
    synthesize_enemy_loadout,
)
from .moves import (
    build_boss_phase2_shift_spec,
    build_boss_telegraph_spec,
    build_enemy_move_kit,
)
from .npc_bridge import (
    VALID_PROMOTION_OUTCOMES,
    adapt_hostile_npc_for_combat,
    attach_npc_identity,
    build_npc_promotion_payload,
    compute_npc_capable_parley_check,
    compute_npc_capable_parley_mod,
    should_attach_npc_identity,
)
from .packs import (
    generate_coordinated_pack,
    generate_enemy,
    hydrate_custom_llm_enemy,
)
from .stats import (
    HP_VARIANCE_HALF_SPAN,
    MAX_HP_SCALE,
    MAX_SPECIES_STAT_BIAS,
    MIN_ENEMY_HP,
    MIN_HP_SCALE,
    MIN_STAT_VALUE,
    ROLE_TO_LEGACY_ARCHETYPE,
    build_unified_enemy_stats,
    compute_unified_enemy_vitals,
    resolve_role_legacy_archetype,
    resolve_role_tier,
)
from .taxonomy import (
    classify_custom_enemy_spec,
    compose_enemy_appearance,
    compute_chassis_stealth_modifiers,
    compute_size_locomotion_modifiers,
    derive_chassis_status_immunities,
    hydrate_legacy_enemy,
    is_incorporeal_combatant,
    resolve_canonical_affinities,
    resolve_species_chassis,
    roll_canonical_affixes,
)

__all__ = [
    "BESTIARY_ARCHIVE_MODE_LABELS",
    "BESTIARY_ELEMENT_LABELS",
    "BESTIARY_STAGE_LABELS",
    "BESTIARY_STAGE_RANK",
    "BESTIARY_TAB_LABELS",
    "DEFAULT_GENRE_FAMILY",
    "DEFAULT_LINEAGE_ID",
    "DEFAULT_ROLE_ID",
    "HP_VARIANCE_HALF_SPAN",
    "MAX_HP_SCALE",
    "MAX_SPECIES_STAT_BIAS",
    "MIN_ENEMY_HP",
    "MIN_HP_SCALE",
    "MIN_STAT_VALUE",
    "ROLE_TO_LEGACY_ARCHETYPE",
    "VALID_PROMOTION_OUTCOMES",
    "adapt_hostile_npc_for_combat",
    "apply_leader_death_morale_cascade",
    "attach_npc_identity",
    "build_bestiary_payload",
    "build_boss_phase2_shift_spec",
    "build_boss_telegraph_spec",
    "build_carried_consumable_cues",
    "build_enemy_move_kit",
    "build_npc_promotion_payload",
    "build_unified_enemy_stats",
    "build_visible_gear_summary",
    "capture_singular_folklore_state",
    "classify_custom_enemy_spec",
    "compose_enemy_appearance",
    "compute_bestiary_stage",
    "compute_chassis_stealth_modifiers",
    "compute_npc_capable_parley_check",
    "compute_npc_capable_parley_mod",
    "compute_size_locomotion_modifiers",
    "compute_unified_enemy_vitals",
    "derive_chassis_status_immunities",
    "evaluate_morale_profile_rout",
    "extract_enemy_loot_candidates",
    "generate_coordinated_pack",
    "generate_enemy",
    "get_affix",
    "get_lineage",
    "get_pack_templates",
    "get_role",
    "get_species",
    "hydrate_custom_llm_enemy",
    "hydrate_legacy_enemy",
    "instantiate_unified_anomaly_enemy",
    "is_incorporeal_combatant",
    "list_species_for_genre",
    "map_legacy_archetype_to_role",
    "resolve_canonical_affinities",
    "resolve_enemy_genre_family",
    "resolve_role_legacy_archetype",
    "resolve_role_tier",
    "resolve_species_chassis",
    "restore_singular_folklore_state",
    "roll_canonical_affixes",
    "select_enemy_action",
    "should_attach_npc_identity",
    "synthesize_enemy_loadout",
]
