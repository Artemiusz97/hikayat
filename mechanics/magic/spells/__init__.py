"""Canonical spell registry, class/awakened kits, Spirit Court perks, and procedural spell scaling.

Belongs here: spell definitions, scaling formulas, and kit assignment builders. Does not belong here: combat turn targeting (`mechanics/combat/player_spells.py`) or DB storage (`db/`).
"""
from .registry import (
    SPELL_REGISTRY,
    get_spell,
    get_all_spells,
    register_spell,
    load_all_procedural_spells,
    set_active_empowered_spells_context,
)
from .kits import (
    get_starter_spells,
    get_anomalous_starting_innate_abilities,
    format_spell_choice_label,
    calculate_spell_damage,
)
from .procedural import (
    generate_procedural_spell,
    generate_procedural_spellbook_item,
    generate_spell_name,
    DND_SCHOOLS,
    DND_DAMAGE_TYPES,
    DND_SHAPES,
    METAMAGIC_AFFIX_POOL,
    SUMMON_TEMPLATES,
    SCENARIO_SPELL_AFFIXES,
    normalize_scenario_key,
)
from .awakened_kits import (
    ANOMALOUS_ATTRIBUTES,
    COMBAT_ARCHETYPES,
    ABILITY_MEDIUMS,
    MEDIUM_STAT_SYNERGY,
    ATTRIBUTE_META,
    ARCHETYPE_META,
    MEDIUM_META,
    normalize_anomalous_attribute,
    derive_default_3axis,
    build_awakened_kit_ids,
    get_awakened_basic_strike,
    get_actor_spell,
    ensure_awakened_kits_registered,
)
from .spirit_court_perks import (
    SPIRIT_COURT_VILLAGE_KEYS,
    SPIRIT_COURT_FACTION_ID_BY_VILLAGE,
    SPIRIT_COURT_VILLAGE_BY_FACTION_ID,
    SPIRIT_COURT_SWORN_ALLY_THRESHOLD,
    SPIRIT_COURT_SWORN_ALLY_SPECS,
    SPIRIT_COURT_SUMMON_SPELLS,
    SPIRIT_COURT_SUMMON_TEMPLATES,
    resolve_village_key_for_spirit_faction,
    get_spirit_court_standing_tier_boost,
    get_spirit_court_active_perks,
    get_active_sworn_ally_courts,
    get_spirit_court_stat_bonuses,
    apply_spirit_court_stat_bonuses,
    get_active_spirit_court_summon_spell_ids,
    is_spirit_court_summon_spell_active,
    register_spirit_court_summons,
)
