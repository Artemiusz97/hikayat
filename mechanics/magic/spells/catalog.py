"""Canonical Hikayat Spell Catalog (71 Core + 13 Anomalous Fallbacks),
36 Legacy Spell ID Aliases, Dynamic Cast Modes, and 11 Metamagic Runes.

Layer-2 pure: depends only on ``mechanics.magic.spells.arts`` and stdlib.
"""
from __future__ import annotations

from typing import Any, Mapping

from .arts import ARCANE_ARTS, resolve_spell_system_mode

RUNE_BUDGET_BY_TIER: dict[int, int] = {
    3: 1,
    2: 1,
    1: 2,
}

CAST_MODES: dict[str, dict[str, Any]] = {
    "snap": {
        "id": "snap",
        "label": "Snap",
        "anomalous_label": "Quick Pulse",
        "init_standard": 20,
        "init_heavy": 0,
        "init_by_base": {0: 20, -25: 0},
        "mp_mult": 0.75,
        "power_mult": 0.80,
        "heal_mult": 0.80,
        "barrier_mult": 0.80,
        "buff_mult": 0.80,
        "summon_stat_mult": 0.80,
        "summon_duration_delta": 0,
        "status_chance_delta": -0.10,
        "status_duration_delta": 0,
        "acc_delta": 5,
        "reaction_mult": 1.00,
        "stability_shred_bonus": 0.0,
    },
    "standard": {
        "id": "standard",
        "label": "Standard",
        "anomalous_label": "Standard",
        "init_standard": 0,
        "init_heavy": -25,
        "init_by_base": {0: 0, -25: -25},
        "mp_mult": 1.00,
        "power_mult": 1.00,
        "heal_mult": 1.00,
        "barrier_mult": 1.00,
        "buff_mult": 1.00,
        "summon_stat_mult": 1.00,
        "summon_duration_delta": 0,
        "status_chance_delta": 0.0,
        "status_duration_delta": 0,
        "acc_delta": 0,
        "reaction_mult": 1.00,
        "stability_shred_bonus": 0.0,
    },
    "overcast": {
        "id": "overcast",
        "label": "Overcast",
        "anomalous_label": "Overdrive",
        "init_standard": -25,
        "init_heavy": -25,
        "init_by_base": {0: -25, -25: -25},
        "mp_mult": 1.50,
        "power_mult": 1.40,
        "heal_mult": 1.40,
        "barrier_mult": 1.40,
        "buff_mult": 1.40,
        "summon_stat_mult": 1.40,
        "summon_duration_delta": 1,
        "status_chance_delta": 0.20,
        "status_duration_delta": 1,
        "acc_delta": -5,
        "reaction_mult": 1.25,
        "stability_shred_bonus": 0.35,
    },
}

_ALL_CASTABLE_ROLES: tuple[str, ...] = (
    "attack",
    "support_heal_st",
    "support_heal_aoe",
    "support_ward",
    "support_buff",
    "support_mp",
    "curse_st",
    "curse_aoe",
    "summon",
)

_MP_SPENDING_ROLES: tuple[str, ...] = (
    "attack",
    "support_heal_st",
    "support_heal_aoe",
    "support_ward",
    "support_buff",
    "curse_st",
    "curse_aoe",
    "summon",
)

METAMAGIC_RUNES: dict[str, dict[str, Any]] = {
    "vampiric": {
        "id": "vampiric",
        "name": "Vampiric Touch",
        "type": "leech",
        "leech_pct": 0.25,
        "tiers": (1, 2, 3),
        "compatible_roles": ("attack",),
        "description": "Restores caster HP equal to 25% of damage dealt by this cast.",
    },
    "sundering": {
        "id": "sundering",
        "name": "Sundering",
        "type": "pierce",
        "sunder_pct": 0.35,
        "tiers": (1, 2, 3),
        "compatible_roles": ("attack",),
        "description": "Ignores 35% of target DEF / MDEF (capped at 75% total sunder).",
    },
    "empowered": {
        "id": "empowered",
        "name": "Empowered",
        "type": "power",
        "power_bonus": 0.20,
        "tiers": (1, 2, 3),
        "compatible_roles": _MP_SPENDING_ROLES,
        "description": "+20% spell power, healing, barrier, or summon output.",
    },
    "quickened": {
        "id": "quickened",
        "name": "Quickened",
        "type": "efficiency",
        "mp_reduction_pct": 0.25,
        "tiers": (1, 2, 3),
        "compatible_roles": _MP_SPENDING_ROLES,
        "description": "Reduces MP cost by 25% (minimum 1 MP when base cost > 0).",
    },
    "twinned": {
        "id": "twinned",
        "name": "Twinned",
        "type": "echo",
        "echo_mult": 0.50,
        "tiers": (1, 2, 3),
        "compatible_roles": ("attack", "support_heal_st", "support_ward", "curse_st"),
        "description": "Fires a 50% echo onto a secondary enemy, wounded ally, or second curse target.",
    },
    "cleansing": {
        "id": "cleansing",
        "name": "Cleansing",
        "type": "cleanse",
        "cleanses": True,
        "tiers": (1, 2, 3),
        "compatible_roles": _ALL_CASTABLE_ROLES,
        "description": "Strips 1 negative status ailment from the caster or healed/warded ally.",
    },
    "lingering": {
        "id": "lingering",
        "name": "Lingering",
        "type": "duration",
        "duration_bonus": 1,
        "tiers": (1, 2, 3),
        "compatible_roles": ("attack", "support_ward", "support_buff", "curse_st", "curse_aoe", "summon"),
        "description": "Extends inflicted ailments, buffs, wards, or summons by +1 turn.",
    },
    "warded": {
        "id": "warded",
        "name": "Warded",
        "type": "barrier",
        "temp_hp": 15,
        "tiers": (1, 2, 3),
        "compatible_roles": _ALL_CASTABLE_ROLES,
        "description": "Grants a tier-scaled temporary Ward barrier upon casting.",
    },
    "decoy": {
        "id": "decoy",
        "name": "Mirror Phantasm",
        "type": "decoy",
        "spawns_decoy": True,
        "decoy_turns": 2,
        "tiers": (1, 2, 3),
        "compatible_roles": _ALL_CASTABLE_ROLES,
        "description": "Applies Mirage Decoy [2t] to evade or redirect incoming strikes.",
    },
    "catalytic": {
        "id": "catalytic",
        "name": "Catalytic",
        "type": "reaction",
        "reaction_bonus": 0.25,
        "ailment_chance_bonus": 0.15,
        "tiers": (1, 2, 3),
        "compatible_roles": ("attack", "curse_st", "curse_aoe"),
        "description": "Amplifies elemental reaction multiplier and signature ailment chance.",
    },
    "seeking": {
        "id": "seeking",
        "name": "Seeking",
        "type": "accuracy",
        "acc_bonus": 10,
        "ignores_partial_cover": True,
        "tiers": (1, 2, 3),
        "compatible_roles": ("attack", "curse_st", "curse_aoe"),
        "description": "Ignores partial cover and grants +10 accuracy.",
    },
}


def get_spell_rune_role(spell: Mapping[str, Any]) -> str:
    """Classify a spell dictionary into its metamagic compatibility role."""
    disc = str(spell.get("discipline") or "attack").strip().lower()
    tt = str(spell.get("target_type") or "single").strip().lower()
    if disc == "summon" or tt == "summon":
        return "summon"
    if disc == "curse":
        return "curse_aoe" if tt == "aoe" else "curse_st"
    if disc == "support" or tt == "support":
        if int(spell.get("mp_amount") or 0) > 0:
            return "support_mp"
        if int(spell.get("heal_amount") or 0) > 0:
            return "support_heal_aoe" if spell.get("aoe_party") else "support_heal_st"
        if int(spell.get("temp_hp") or 0) > 0 or str(spell.get("stat_target") or "").upper() == "DEF":
            return "support_ward"
        return "support_buff"
    return "attack"


def is_rune_compatible_with_spell(rune_id: str, spell: Mapping[str, Any]) -> bool:
    """Return True if ``rune_id`` is role-compatible with ``spell``."""
    rune = METAMAGIC_RUNES.get(str(rune_id or "").strip().lower())
    if not rune:
        return False
    role = get_spell_rune_role(spell)
    if role not in rune.get("compatible_roles", ()):
        return False
    if rune["id"] == "quickened" and int(spell.get("mp_cost") or 0) <= 0:
        return False
    if rune["id"] == "seeking" and bool(spell.get("auto_hit")):
        return False
    return True


CORE_SPELLS: dict[str, dict[str, Any]] = {
    # =========================================================================
    # CONDUIT (30 spells: 10 non-psychic elements x 3 distinct tiered roles)
    # =========================================================================
    # --- Fire ---
    "firebolt_t3_st": {
        "id": "firebolt_t3_st", "name": "Firebolt", "emoji": "🔥",
        "art": "conduit", "discipline": "attack", "damage_type": "fire",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.2, "init_priority": 0, "is_silent": False,
        "status_ailment": "Burned", "dot_damage": 8,
        "description": "Hurls an incendiary mote of fire that may scorch the target over time.",
    },
    "ignition_nova_t2_aoe": {
        "id": "ignition_nova_t2_aoe", "name": "Ignition Nova", "emoji": "💥",
        "art": "conduit", "discipline": "attack", "damage_type": "fire",
        "tier": 2, "tier_name": "Advanced", "target_type": "aoe",
        "mp_cost": 20, "power_mult": 1.5, "init_priority": -25, "is_silent": False,
        "description": "Triggers an expanding thermal detonation scorching all enemies.",
    },
    "hellfire_inferno_t1_aoe": {
        "id": "hellfire_inferno_t1_aoe", "name": "Hellfire Inferno", "emoji": "🌋",
        "art": "conduit", "discipline": "attack", "damage_type": "fire",
        "tier": 1, "tier_name": "Master", "target_type": "aoe",
        "mp_cost": 36, "power_mult": 2.4, "init_priority": -25, "is_silent": False,
        "status_ailment": "Burned", "dot_damage": 20,
        "description": "Summons a torrential inferno of brimstone and hellfire upon all hostiles.",
    },

    # --- Water ---
    "water_jet_t3_st": {
        "id": "water_jet_t3_st", "name": "Water Jet", "emoji": "💧",
        "art": "conduit", "discipline": "attack", "damage_type": "water",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.2, "init_priority": 0, "is_silent": False,
        "description": "Fires a high-pressure jet stream of water.",
    },
    "tidal_wave_t2_aoe": {
        "id": "tidal_wave_t2_aoe", "name": "Tidal Wave", "emoji": "🌊",
        "art": "conduit", "discipline": "attack", "damage_type": "water",
        "tier": 2, "tier_name": "Advanced", "target_type": "aoe",
        "mp_cost": 20, "power_mult": 1.5, "init_priority": -25, "is_silent": False,
        "description": "Summons an unstoppable cresting tidal tsunami across all hostiles.",
    },
    "leviathan_maelstrom_t1_aoe": {
        "id": "leviathan_maelstrom_t1_aoe", "name": "Leviathan Maelstrom", "emoji": "🌀",
        "art": "conduit", "discipline": "attack", "damage_type": "water",
        "tier": 1, "tier_name": "Master", "target_type": "aoe",
        "mp_cost": 36, "power_mult": 2.4, "init_priority": -25, "is_silent": False,
        "description": "Summons a roaring leviathan whirlpool drowning all opposition.",
    },

    # --- Ice ---
    "ice_shard_t3_st": {
        "id": "ice_shard_t3_st", "name": "Ice Shard", "emoji": "❄️",
        "art": "conduit", "discipline": "attack", "damage_type": "ice",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.2, "init_priority": 0, "is_silent": False,
        "description": "Shoots a needle-sharp icicle at high velocity.",
    },
    "blizzard_storm_t2_aoe": {
        "id": "blizzard_storm_t2_aoe", "name": "Blizzard Storm", "emoji": "🌨️",
        "art": "conduit", "discipline": "attack", "damage_type": "ice",
        "tier": 2, "tier_name": "Advanced", "target_type": "aoe",
        "mp_cost": 20, "power_mult": 1.5, "init_priority": -25, "is_silent": False,
        "status_ailment": "Chilled", "dot_damage": 10,
        "description": "Summons a howling sub-zero blizzard across the entire field.",
    },
    "absolute_zero_t1_st": {
        "id": "absolute_zero_t1_st", "name": "Absolute Zero Lance", "emoji": "🧊",
        "art": "conduit", "discipline": "attack", "damage_type": "ice",
        "tier": 1, "tier_name": "Master", "target_type": "single",
        "mp_cost": 26, "power_mult": 3.2, "init_priority": -25, "is_silent": False,
        "status_ailment": "Frozen", "dot_damage": 25,
        "description": "Drops local temperature to absolute zero, shattering atomic bonds in target.",
    },

    # --- Electric ---
    "spark_jolt_t3_st": {
        "id": "spark_jolt_t3_st", "name": "Spark Jolt", "emoji": "⚡",
        "art": "conduit", "discipline": "attack", "damage_type": "shock",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.2, "init_priority": 0, "is_silent": False,
        "description": "Zaps a target with crackling high-voltage electrostatic discharge.",
    },
    "chain_lightning_t2_chain": {
        "id": "chain_lightning_t2_chain", "name": "Chain Lightning", "emoji": "⚡",
        "art": "conduit", "discipline": "attack", "damage_type": "shock",
        "tier": 2, "tier_name": "Advanced", "target_type": "chain",
        "mp_cost": 16, "power_mult": 1.5, "init_priority": 0, "is_silent": False,
        "acc_mod": 10, "crit_bonus": 0.0, "max_bounces": 3, "decay_rate": 0.25,
        "status_ailment": "Shocked", "dot_damage": 12,
        "description": "Fires a high-voltage electric arc that leaps from foe to foe.",
    },
    "thunder_gods_wrath_t1_aoe": {
        "id": "thunder_gods_wrath_t1_aoe", "name": "Thunder God's Wrath", "emoji": "⚡",
        "art": "conduit", "discipline": "attack", "damage_type": "shock",
        "tier": 1, "tier_name": "Master", "target_type": "aoe",
        "mp_cost": 36, "power_mult": 2.4, "init_priority": -25, "is_silent": False,
        "status_ailment": "Shocked", "dot_damage": 22,
        "description": "Brings the wrath of the storm god, raining catastrophic lightning bolts upon all enemies.",
    },

    # --- Earth ---
    "stone_spike_t3_st": {
        "id": "stone_spike_t3_st", "name": "Stone Spike", "emoji": "🪨",
        "art": "conduit", "discipline": "attack", "damage_type": "earth",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.2, "init_priority": 0, "is_silent": False,
        "description": "Shoots a sharp bedrock spike from the earth directly into a target.",
    },
    "earthquake_t2_aoe": {
        "id": "earthquake_t2_aoe", "name": "Earthquake Rupture", "emoji": "🌋",
        "art": "conduit", "discipline": "attack", "damage_type": "earth",
        "tier": 2, "tier_name": "Advanced", "target_type": "aoe",
        "mp_cost": 20, "power_mult": 1.5, "init_priority": -25, "is_silent": False,
        "description": "Shatters the foundation beneath all enemies with seismic fury.",
    },
    "meteor_drop_t1_st": {
        "id": "meteor_drop_t1_st", "name": "Meteor Drop", "emoji": "☄️",
        "art": "conduit", "discipline": "attack", "damage_type": "earth",
        "tier": 1, "tier_name": "Master", "target_type": "single",
        "mp_cost": 26, "power_mult": 3.2, "init_priority": -25, "is_silent": False,
        "description": "Pulls a flaming planetary meteor from orbit into an enemy target.",
    },

    # --- Wind ---
    "gale_blade_t3_st": {
        "id": "gale_blade_t3_st", "name": "Gale Blade", "emoji": "💨",
        "art": "conduit", "discipline": "attack", "damage_type": "wind",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.2, "init_priority": 0, "is_silent": False,
        "description": "Slices a target with a pressurized crescent blade of wind.",
    },
    "vortex_cyclone_t2_aoe": {
        "id": "vortex_cyclone_t2_aoe", "name": "Vortex Cyclone", "emoji": "🌪️",
        "art": "conduit", "discipline": "attack", "damage_type": "wind",
        "tier": 2, "tier_name": "Advanced", "target_type": "aoe",
        "mp_cost": 20, "power_mult": 1.5, "init_priority": -25, "is_silent": False,
        "description": "Whips up a destructive whirlwind shredding all foes in its radius.",
    },
    "sky_ripping_hurricane_t1_aoe": {
        "id": "sky_ripping_hurricane_t1_aoe", "name": "Sky-Ripping Hurricane", "emoji": "🌀",
        "art": "conduit", "discipline": "attack", "damage_type": "wind",
        "tier": 1, "tier_name": "Master", "target_type": "aoe",
        "mp_cost": 36, "power_mult": 2.4, "init_priority": -25, "is_silent": False,
        "description": "Unleashes a category-5 typhoon storm across the entire battleground.",
    },

    # --- Bio / Poison ---
    "venom_dart_t3_st": {
        "id": "venom_dart_t3_st", "name": "Venom Dart", "emoji": "🧪",
        "art": "conduit", "discipline": "attack", "damage_type": "poison",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.1, "init_priority": 0, "is_silent": False,
        "status_ailment": "Poisoned", "dot_damage": 10,
        "description": "Shoots an acidic venom quill infecting the target with lingering poison.",
    },
    "venomous_cloud_t2_aoe": {
        "id": "venomous_cloud_t2_aoe", "name": "Venomous Cloud", "emoji": "☣️",
        "art": "conduit", "discipline": "attack", "damage_type": "poison",
        "tier": 2, "tier_name": "Advanced", "target_type": "aoe",
        "mp_cost": 20, "power_mult": 1.3, "init_priority": -25, "is_silent": False,
        "status_ailment": "Poisoned", "dot_damage": 14,
        "description": "Spreads a dense choking smog of bio-toxins over all enemies.",
    },
    "deathblight_needle_t1_st": {
        "id": "deathblight_needle_t1_st", "name": "Deathblight Needle", "emoji": "☠️",
        "art": "conduit", "discipline": "attack", "damage_type": "poison",
        "tier": 1, "tier_name": "Master", "target_type": "single",
        "mp_cost": 26, "power_mult": 3.0, "init_priority": -25, "is_silent": False,
        "status_ailment": "Poisoned", "dot_damage": 32,
        "description": "Injects an incurable necro-toxin into an enemy's vital core.",
    },

    # --- Arcane ---
    "arcane_dart_t3_st": {
        "id": "arcane_dart_t3_st", "name": "Arcane Dart", "emoji": "🔮",
        "art": "conduit", "discipline": "attack", "damage_type": "magical",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.2, "init_priority": 0, "is_silent": False,
        "description": "Fires a concentrated missile of raw arcane force at a single foe.",
    },
    "arcane_barrage_t2_aoe": {
        "id": "arcane_barrage_t2_aoe", "name": "Arcane Barrage", "emoji": "✨",
        "art": "conduit", "discipline": "attack", "damage_type": "magical",
        "tier": 2, "tier_name": "Advanced", "target_type": "aoe",
        "mp_cost": 20, "power_mult": 1.5, "init_priority": -25, "is_silent": False,
        "description": "Unleashes a relentless storm of seeking arcane orbs across the battlefield.",
    },
    "astral_beam_t1_st": {
        "id": "astral_beam_t1_st", "name": "Astral Beam", "emoji": "🌌",
        "art": "conduit", "discipline": "attack", "damage_type": "magical",
        "tier": 1, "tier_name": "Master", "target_type": "single",
        "mp_cost": 26, "power_mult": 3.2, "init_priority": -25, "is_silent": False,
        "description": "Channels a devastating beam of pure cosmic destruction into a single target.",
    },

    # --- Holy ---
    "radiant_spark_t3_st": {
        "id": "radiant_spark_t3_st", "name": "Radiant Spark", "emoji": "✨",
        "art": "conduit", "discipline": "attack", "damage_type": "holy",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.2, "init_priority": 0, "is_silent": False,
        "description": "Emits a beam of consecrated holy luminescence.",
    },
    "divine_radiance_t2_aoe": {
        "id": "divine_radiance_t2_aoe", "name": "Divine Radiance", "emoji": "☀️",
        "art": "conduit", "discipline": "attack", "damage_type": "holy",
        "tier": 2, "tier_name": "Advanced", "target_type": "aoe",
        "mp_cost": 20, "power_mult": 1.5, "init_priority": -25, "is_silent": False,
        "description": "Floods the battlefield with celestial daylight scorching all darkness.",
    },
    "heavens_judgement_t1_st": {
        "id": "heavens_judgement_t1_st", "name": "Heaven's Judgement", "emoji": "🌟",
        "art": "conduit", "discipline": "attack", "damage_type": "holy",
        "tier": 1, "tier_name": "Master", "target_type": "single",
        "mp_cost": 26, "power_mult": 3.2, "init_priority": -25, "is_silent": False,
        "description": "Summons a gigantic blade of holy light descending directly onto a foe.",
    },

    # --- Dark ---
    "shadow_bolt_t3_st": {
        "id": "shadow_bolt_t3_st", "name": "Shadow Bolt", "emoji": "🌑",
        "art": "conduit", "discipline": "attack", "damage_type": "dark",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.2, "init_priority": 0, "is_silent": False,
        "description": "Hurls a bolt of condensed dark ether at a single enemy.",
    },
    "nether_grasp_t2_aoe": {
        "id": "nether_grasp_t2_aoe", "name": "Nether Grasp", "emoji": "🖤",
        "art": "conduit", "discipline": "attack", "damage_type": "dark",
        "tier": 2, "tier_name": "Advanced", "target_type": "aoe",
        "mp_cost": 20, "power_mult": 1.5, "init_priority": -25, "is_silent": False,
        "description": "Ghostly shadow hands erupt from the ground, crushing all enemies.",
    },
    "void_singularity_t1_st": {
        "id": "void_singularity_t1_st", "name": "Void Singularity", "emoji": "🕳️",
        "art": "conduit", "discipline": "attack", "damage_type": "dark",
        "tier": 1, "tier_name": "Master", "target_type": "single",
        "mp_cost": 26, "power_mult": 3.2, "init_priority": -25, "is_silent": False,
        "description": "Opens a micro black hole within a single foe, collapsing their lifeforce.",
    },

    # =========================================================================
    # NOETICS (6 spells: Psychic offense, stealth, Tactical Intel)
    # =========================================================================
    "mind_spike_t3_st": {
        "id": "mind_spike_t3_st", "name": "Mind Spike", "emoji": "🧠",
        "art": "noetics", "discipline": "attack", "damage_type": "psychic",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.2, "init_priority": 0, "is_silent": False,
        "status_ailment": "Confused",
        "description": "Drives a lance of psychic pressure into a target's mind, risking confusion.",
    },
    "synapse_cascade_t2_chain": {
        "id": "synapse_cascade_t2_chain", "name": "Synapse Cascade", "emoji": "🧠",
        "art": "noetics", "discipline": "attack", "damage_type": "psychic",
        "tier": 2, "tier_name": "Advanced", "target_type": "chain",
        "mp_cost": 16, "power_mult": 1.5, "init_priority": 0, "is_silent": False,
        "acc_mod": 10, "crit_bonus": 0.0, "max_bounces": 3, "decay_rate": 0.25,
        "status_ailment": "Confused",
        "description": "Discharges a telepathic shockwave that arcs across hostile minds.",
    },
    "psionic_collapse_t1_aoe": {
        "id": "psionic_collapse_t1_aoe", "name": "Psionic Collapse", "emoji": "🔮",
        "art": "noetics", "discipline": "attack", "damage_type": "psychic",
        "tier": 1, "tier_name": "Master", "target_type": "aoe",
        "mp_cost": 34, "power_mult": 2.3, "init_priority": -25, "is_silent": False,
        "acc_mod": -5, "glance_floor": 0.35, "status_ailment": "Stunned",
        "description": "Crushes all nearby minds beneath an overwhelming psionic pressure dome.",
    },
    "phantom_veil_t3_st": {
        "id": "phantom_veil_t3_st", "name": "Phantom Veil", "emoji": "👤",
        "art": "noetics", "discipline": "support", "damage_type": "psychic",
        "tier": 3, "tier_name": "Basic", "target_type": "support", "auto_hit": True,
        "mp_cost": 7, "buff_pct": 0.15, "stat_target": "EVA", "duration": 2,
        "grants_stealth": True, "init_priority": 0, "is_silent": True,
        "description": "Weaves a silent sensory shroud that blurs presence and aids stealth.",
    },
    "dark_mist_t3_aoe": {
        "id": "dark_mist_t3_aoe", "name": "Blinding Mist", "emoji": "🌫️",
        "art": "noetics", "discipline": "curse", "damage_type": "dark",
        "tier": 3, "tier_name": "Basic", "target_type": "aoe",
        "mp_cost": 10, "debuff_pct": 0.15, "stat_target": "ACC", "duration": 2,
        "status_ailment": "Blinded", "init_priority": 0, "is_silent": True,
        "description": "Blinds all hostiles with silent dark fog, obscuring sightlines and lowering accuracy.",
    },
    "foresight_lens_t2_st": {
        "id": "foresight_lens_t2_st", "name": "Foresight Lens", "emoji": "👁️",
        "art": "noetics", "discipline": "support", "damage_type": "psychic",
        "tier": 2, "tier_name": "Advanced", "target_type": "support", "auto_hit": True,
        "mp_cost": 12, "buff_pct": 0.20, "stat_target": "ACC", "duration": 3,
        "status_ailment": "Weakpoint Analyzed", "reveals_tactical_intel": True,
        "init_priority": 0, "is_silent": True,
        "description": "Projects a silent precognitive lens revealing enemy openings and sharpening aim.",
    },

    # =========================================================================
    # BASTION (8 spells: Healing, temp_hp Wards, Cleanse, Party Sanctuary)
    # =========================================================================
    "mend_t3_st": {
        "id": "mend_t3_st", "name": "Mend", "emoji": "💚",
        "art": "bastion", "discipline": "support", "damage_type": "holy",
        "tier": 3, "tier_name": "Basic", "target_type": "support", "auto_hit": True,
        "mp_cost": 6, "heal_amount": 25, "init_priority": 0, "is_silent": False,
        "description": "Knits flesh and restores vitality to self or an ally.",
    },
    "greater_heal_t2_st": {
        "id": "greater_heal_t2_st", "name": "Greater Heal", "emoji": "💚",
        "art": "bastion", "discipline": "support", "damage_type": "holy",
        "tier": 2, "tier_name": "Advanced", "target_type": "support", "auto_hit": True,
        "mp_cost": 14, "heal_amount": 65, "init_priority": 0, "is_silent": False,
        "description": "Restores substantial vitality with powerful radiant rejuvenation.",
    },
    "divine_restoration_t1_st": {
        "id": "divine_restoration_t1_st", "name": "Divine Restoration", "emoji": "💖",
        "art": "bastion", "discipline": "support", "damage_type": "holy",
        "tier": 1, "tier_name": "Master", "target_type": "support", "auto_hit": True,
        "mp_cost": 24, "heal_amount": 150, "init_priority": 0, "is_silent": False,
        "description": "Channels supreme celestial energy for massive single-target restoration.",
    },
    "aegis_ward_t3_st": {
        "id": "aegis_ward_t3_st", "name": "Aegis Ward", "emoji": "🛡️",
        "art": "bastion", "discipline": "support", "damage_type": "magical",
        "tier": 3, "tier_name": "Basic", "target_type": "support", "auto_hit": True,
        "mp_cost": 6, "buff_pct": 0.15, "stat_target": "DEF", "duration": 2, "temp_hp": 18,
        "status_ailment": "Fortified", "init_priority": 0, "is_silent": False,
        "description": "Raises an arcane ward barrier shielding an ally against incoming blows.",
    },
    "diamond_shell_t2_st": {
        "id": "diamond_shell_t2_st", "name": "Diamond Shell", "emoji": "🛡️",
        "art": "bastion", "discipline": "support", "damage_type": "magical",
        "tier": 2, "tier_name": "Advanced", "target_type": "support", "auto_hit": True,
        "mp_cost": 12, "buff_pct": 0.25, "stat_target": "DEF", "duration": 3, "temp_hp": 35,
        "status_ailment": "Fortified", "init_priority": 0, "is_silent": False,
        "description": "Encases an ally in a crystalline ward barrier bolstering defense.",
    },
    "invulnerable_bastion_t1_st": {
        "id": "invulnerable_bastion_t1_st", "name": "Invulnerable Bastion", "emoji": "🛡️",
        "art": "bastion", "discipline": "support", "damage_type": "magical",
        "tier": 1, "tier_name": "Master", "target_type": "support", "auto_hit": True,
        "mp_cost": 22, "buff_pct": 0.40, "stat_target": "DEF", "duration": 3, "temp_hp": 65,
        "status_ailment": "Invulnerable", "init_priority": 0, "is_silent": False,
        "description": "Constructs an impenetrable citadel ward shielding the target.",
    },
    "purify_ward_t3_st": {
        "id": "purify_ward_t3_st", "name": "Purify Ward", "emoji": "✨",
        "art": "bastion", "discipline": "support", "damage_type": "holy",
        "tier": 3, "tier_name": "Basic", "target_type": "support", "auto_hit": True,
        "mp_cost": 8, "buff_pct": 0.15, "stat_target": "DEF", "duration": 2, "temp_hp": 15,
        "cleanses": True, "status_ailment": "Fortified", "init_priority": 0, "is_silent": False,
        "description": "Cleanses hostile afflictions and wraps the target in a light protective ward.",
    },
    "sanctuary_pulse_t2_aoe": {
        "id": "sanctuary_pulse_t2_aoe", "name": "Sanctuary Pulse", "emoji": "🕊️",
        "art": "bastion", "discipline": "support", "damage_type": "holy",
        "tier": 2, "tier_name": "Advanced", "target_type": "support", "auto_hit": True,
        "mp_cost": 18, "heal_amount": 40, "temp_hp": 20, "aoe_party": True, "duration": 2,
        "status_ailment": "Fortified", "init_priority": 0, "is_silent": False,
        "description": "Radiates a soothing sanctuary wave that heals and shields the entire party.",
    },

    # =========================================================================
    # BANE (6 spells: Curses, Corrosion, Slow, Siphon)
    # =========================================================================
    "weaken_t3_st": {
        "id": "weaken_t3_st", "name": "Weaken Hex", "emoji": "💀",
        "art": "bane", "discipline": "curse", "damage_type": "dark",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "debuff_pct": 0.15, "stat_target": "ATK", "duration": 2,
        "status_ailment": "Weakened", "init_priority": 0, "is_silent": True,
        "description": "Silently saps a target's offensive strength and magical output.",
    },
    "corrode_armor_t3_st": {
        "id": "corrode_armor_t3_st", "name": "Corrode Armor", "emoji": "🧪",
        "art": "bane", "discipline": "curse", "damage_type": "poison",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "debuff_pct": 0.15, "stat_target": "DEF", "duration": 2,
        "status_ailment": "Exposed", "init_priority": 0, "is_silent": False,
        "description": "Dissolves target armor plating, leaving defenses exposed.",
    },
    "slow_t3_st": {
        "id": "slow_t3_st", "name": "Entangle Slow", "emoji": "🕸️",
        "art": "bane", "discipline": "curse", "damage_type": "earth",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "debuff_pct": 0.15, "stat_target": "AGI", "duration": 2,
        "status_ailment": "Slowed", "init_priority": 0, "is_silent": True,
        "description": "Quietly binds a foe's footing, dragging down initiative and evasion.",
    },
    "hex_of_torpor_t2_st": {
        "id": "hex_of_torpor_t2_st", "name": "Hex of Torpor", "emoji": "🕸️",
        "art": "bane", "discipline": "curse", "damage_type": "dark",
        "tier": 2, "tier_name": "Advanced", "target_type": "single",
        "mp_cost": 12, "debuff_pct": 0.25, "stat_target": "ATK", "duration": 3,
        "init_penalty": -15, "status_ailment": "Weakened", "init_priority": 0, "is_silent": True,
        "description": "Lays a heavy silent hex that dulls a target's strikes and reaction speed.",
    },
    "siphon_blight_t2_st": {
        "id": "siphon_blight_t2_st", "name": "Siphon Blight", "emoji": "☣️",
        "art": "bane", "discipline": "curse", "damage_type": "poison",
        "tier": 2, "tier_name": "Advanced", "target_type": "single",
        "mp_cost": 14, "debuff_pct": 0.20, "stat_target": "DEF", "duration": 3,
        "dot_damage": 14, "leech_pct": 0.25, "status_ailment": "Poisoned",
        "init_priority": 0, "is_silent": False,
        "description": "Infects an enemy with virulent bio-blight that drains vitality back to the caster.",
    },
    "total_debilitation_t1_st": {
        "id": "total_debilitation_t1_st", "name": "Total Debilitation", "emoji": "☠️",
        "art": "bane", "discipline": "curse", "damage_type": "dark",
        "tier": 1, "tier_name": "Master", "target_type": "single",
        "mp_cost": 22, "debuff_pct": 0.40, "stat_target": "ATK", "duration": 3,
        "status_ailment": "Crippled", "init_priority": 0, "is_silent": False,
        "description": "Inflicts a crushing master curse severely crippling enemy combat power.",
    },

    # =========================================================================
    # CALLING (13 spells: 3 Conjured Weapons + 10 Summons)
    # =========================================================================
    "conjure_blade_t3_st": {
        "id": "conjure_blade_t3_st", "name": "Conjure Blade", "emoji": "🗡️",
        "art": "calling", "discipline": "attack", "damage_type": "physical",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.2, "init_priority": 0, "is_silent": False,
        "description": "Manifests a spectral steel blade that lunges forward into target.",
    },
    "blade_tempest_t2_aoe": {
        "id": "blade_tempest_t2_aoe", "name": "Blade Tempest", "emoji": "⚔️",
        "art": "calling", "discipline": "attack", "damage_type": "physical",
        "tier": 2, "tier_name": "Advanced", "target_type": "aoe",
        "mp_cost": 20, "power_mult": 1.5, "init_priority": -25, "is_silent": False,
        "description": "Orchestrates a spinning storm of dozens of conjured steel swords.",
    },
    "thousand_swords_t1_aoe": {
        "id": "thousand_swords_t1_aoe", "name": "Thousand Sword Rain", "emoji": "⚔️",
        "art": "calling", "discipline": "attack", "damage_type": "physical",
        "tier": 1, "tier_name": "Master", "target_type": "aoe",
        "mp_cost": 36, "power_mult": 2.4, "init_priority": -25, "is_silent": False,
        "description": "Blankets the sky with a thousand ethereal blades that rain upon all enemies.",
    },
    "raise_skeletons_t3_st": {
        "id": "raise_skeletons_t3_st", "name": "Raise Skeletons", "emoji": "💀",
        "art": "calling", "discipline": "summon", "damage_type": "necrotic",
        "tier": 3, "tier_name": "Basic", "target_type": "summon", "auto_hit": True,
        "mp_cost": 10, "summon_template": "skeleton", "summon_count": 2,
        "summon_duration": 3, "summon_archetype": "Skirmisher",
        "init_priority": 0, "is_silent": False,
        "description": "Animates Dread Skeletons from bone shards to fight at your side.",
    },
    "call_spirit_wolves_t3_st": {
        "id": "call_spirit_wolves_t3_st", "name": "Call Spirit Wolves", "emoji": "🐺",
        "art": "calling", "discipline": "summon", "damage_type": "physical",
        "tier": 3, "tier_name": "Basic", "target_type": "summon", "auto_hit": True,
        "mp_cost": 10, "summon_template": "spirit_wolf", "summon_count": 2,
        "summon_duration": 3, "summon_archetype": "Stalker",
        "init_priority": 0, "is_silent": False,
        "description": "Summons ethereal Spirit Wolves with high evasion to flank hostiles.",
    },
    "conjure_flame_imps_t3_st": {
        "id": "conjure_flame_imps_t3_st", "name": "Conjure Flame Imps", "emoji": "🔥",
        "art": "calling", "discipline": "summon", "damage_type": "fire",
        "tier": 3, "tier_name": "Basic", "target_type": "summon", "auto_hit": True,
        "mp_cost": 10, "summon_template": "fire_imp", "summon_count": 2,
        "summon_duration": 3, "summon_archetype": "Skirmisher",
        "init_priority": 0, "is_silent": False,
        "description": "Summons minor Flame Imps hurling fiery projectiles.",
    },
    "guardian_wisp_t3_st": {
        "id": "guardian_wisp_t3_st", "name": "Guardian Wisp", "emoji": "✨",
        "art": "calling", "discipline": "summon", "damage_type": "radiant",
        "tier": 3, "tier_name": "Basic", "target_type": "summon", "auto_hit": True,
        "mp_cost": 8, "summon_template": "guardian_wisp", "summon_count": 1,
        "summon_duration": 3, "summon_archetype": "Caster",
        "init_priority": 0, "is_silent": False,
        "description": "Summons a benevolent spirit wisp to protect and heal the party.",
    },
    "deploy_micro_drones_t3_st": {
        "id": "deploy_micro_drones_t3_st", "name": "Deploy Micro-Drones", "emoji": "🤖",
        "art": "calling", "discipline": "summon", "damage_type": "lightning",
        "tier": 3, "tier_name": "Basic", "target_type": "summon", "auto_hit": True,
        "mp_cost": 10, "summon_template": "micro_drone", "summon_count": 2,
        "summon_duration": 3, "summon_archetype": "Security Drone",
        "init_priority": 0, "is_silent": False,
        "description": "Launches hovering attack drones equipped with pulse emitters.",
    },
    "summon_ghoul_pack_t2_st": {
        "id": "summon_ghoul_pack_t2_st", "name": "Summon Ghoul Pack", "emoji": "🧟",
        "art": "calling", "discipline": "summon", "damage_type": "poison",
        "tier": 2, "tier_name": "Advanced", "target_type": "summon", "auto_hit": True,
        "mp_cost": 18, "summon_template": "ghoul", "summon_count": 2,
        "summon_duration": 4, "summon_archetype": "Brute",
        "init_priority": 0, "is_silent": False,
        "description": "Summons ravenous Flesh Ghouls that rend enemy armor.",
    },
    "summon_dire_bear_t2_st": {
        "id": "summon_dire_bear_t2_st", "name": "Summon Dire Bear", "emoji": "🐻",
        "art": "calling", "discipline": "summon", "damage_type": "physical",
        "tier": 2, "tier_name": "Advanced", "target_type": "summon", "auto_hit": True,
        "mp_cost": 18, "summon_template": "dire_bear", "summon_count": 1,
        "summon_duration": 4, "summon_archetype": "Guardian",
        "init_priority": 0, "is_silent": False,
        "description": "Calls forth a massive primal Dire Bear to hold the frontline.",
    },
    "summon_celestial_sentinel_t2_st": {
        "id": "summon_celestial_sentinel_t2_st", "name": "Celestial Sentinel", "emoji": "🛡️",
        "art": "calling", "discipline": "summon", "damage_type": "radiant",
        "tier": 2, "tier_name": "Advanced", "target_type": "summon", "auto_hit": True,
        "mp_cost": 18, "summon_template": "celestial_sentinel", "summon_count": 1,
        "summon_duration": 4, "summon_archetype": "Guardian",
        "init_priority": 0, "is_silent": False,
        "description": "Summons a radiant winged champion with a holy shield to guard the party.",
    },
    "awaken_bone_colossus_t1_st": {
        "id": "awaken_bone_colossus_t1_st", "name": "Awaken Bone Colossus", "emoji": "☠️",
        "art": "calling", "discipline": "summon", "damage_type": "necrotic",
        "tier": 1, "tier_name": "Master", "target_type": "summon", "auto_hit": True,
        "mp_cost": 30, "summon_template": "bone_colossus", "summon_count": 1,
        "summon_duration": 5, "summon_archetype": "Guardian",
        "init_priority": -25, "is_silent": False,
        "description": "Assembles a towering juggernaut of calcified bone to dominate the battlefield.",
    },
    "wrath_of_nature_hydra_t1_st": {
        "id": "wrath_of_nature_hydra_t1_st", "name": "Wrath of Nature: Apex Hydra", "emoji": "🐉",
        "art": "calling", "discipline": "summon", "damage_type": "poison",
        "tier": 1, "tier_name": "Master", "target_type": "summon", "auto_hit": True,
        "mp_cost": 30, "summon_template": "hydra", "summon_count": 1,
        "summon_duration": 5, "summon_archetype": "Brute",
        "init_priority": -25, "is_silent": False,
        "description": "Unleashes a primordial multi-headed apex hydra tearing through hostiles.",
    },

    # =========================================================================
    # FLUX (8 spells: MP Recovery, Battle Surges, Haste, Elemental Imbue)
    # =========================================================================
    "clarity_t3_st": {
        "id": "clarity_t3_st", "name": "Clarity Focus", "emoji": "💙",
        "art": "flux", "discipline": "support", "damage_type": "magical",
        "tier": 3, "tier_name": "Basic", "target_type": "support", "auto_hit": True,
        "mp_cost": 0, "mp_amount": 15, "cast_mode_locked": "standard",
        "init_priority": 0, "is_silent": False,
        "description": "Deep meditation restoring mana reserves over the round.",
    },
    "mana_tide_t2_st": {
        "id": "mana_tide_t2_st", "name": "Mana Surge", "emoji": "💙",
        "art": "flux", "discipline": "support", "damage_type": "magical",
        "tier": 2, "tier_name": "Advanced", "target_type": "support", "auto_hit": True,
        "mp_cost": 0, "mp_amount": 35, "cast_mode_locked": "standard",
        "init_priority": 0, "is_silent": False,
        "description": "Taps into ambient leylines, rapidly replenishing mana reserves.",
    },
    "war_cry_t3_st": {
        "id": "war_cry_t3_st", "name": "War Cry", "emoji": "⚔️",
        "art": "flux", "discipline": "support", "damage_type": "physical",
        "tier": 3, "tier_name": "Basic", "target_type": "support", "auto_hit": True,
        "mp_cost": 6, "buff_pct": 0.15, "stat_target": "ATK", "duration": 2,
        "status_ailment": "Empowered", "init_priority": 0, "is_silent": False,
        "description": "Bolsters combat spirit, amplifying physical and arcane strikes.",
    },
    "empower_surge_t2_st": {
        "id": "empower_surge_t2_st", "name": "Empower Surge", "emoji": "⚔️",
        "art": "flux", "discipline": "support", "damage_type": "magical",
        "tier": 2, "tier_name": "Advanced", "target_type": "support", "auto_hit": True,
        "mp_cost": 12, "buff_pct": 0.25, "stat_target": "ATK", "duration": 3,
        "status_ailment": "Empowered", "init_priority": 0, "is_silent": False,
        "description": "Surges arcane force into weapons, sharply raising attack power.",
    },
    "overwhelming_might_t1_st": {
        "id": "overwhelming_might_t1_st", "name": "Overwhelming Might", "emoji": "💥",
        "art": "flux", "discipline": "support", "damage_type": "magical",
        "tier": 1, "tier_name": "Master", "target_type": "support", "auto_hit": True,
        "mp_cost": 22, "buff_pct": 0.40, "stat_target": "ATK", "duration": 3,
        "status_ailment": "Empowered", "init_priority": 0, "is_silent": False,
        "description": "Channels raw destructive might to dramatically empower an ally.",
    },
    "zephyr_step_t3_st": {
        "id": "zephyr_step_t3_st", "name": "Zephyr Step", "emoji": "💨",
        "art": "flux", "discipline": "support", "damage_type": "wind",
        "tier": 3, "tier_name": "Basic", "target_type": "support", "auto_hit": True,
        "mp_cost": 6, "buff_pct": 0.15, "stat_target": "AGI", "duration": 2,
        "status_ailment": "Haste", "init_priority": 0, "is_silent": False,
        "description": "Lightens footwork with wind currents, boosting speed and evasion.",
    },
    "haste_surge_t2_st": {
        "id": "haste_surge_t2_st", "name": "Haste Surge", "emoji": "💨",
        "art": "flux", "discipline": "support", "damage_type": "wind",
        "tier": 2, "tier_name": "Advanced", "target_type": "support", "auto_hit": True,
        "mp_cost": 12, "buff_pct": 0.25, "stat_target": "AGI", "duration": 3,
        "status_ailment": "Haste", "init_priority": 0, "is_silent": False,
        "description": "Accelerates temporal flow around an ally, elevating agility and initiative.",
    },
    "elemental_imbue_t3_st": {
        "id": "elemental_imbue_t3_st", "name": "Elemental Imbue", "emoji": "🌀",
        "art": "flux", "discipline": "support", "damage_type": "arcane",
        "tier": 3, "tier_name": "Basic", "target_type": "support", "auto_hit": True,
        "mp_cost": 8, "imbue_turns": 3, "duration": 3, "default_imbue_element": "arcane",
        "status_ailment": "Empowered", "init_priority": 0, "is_silent": False,
        "description": "Infuses a weapon and catalyst with a chosen element for sustained dual-element strikes.",
    },
}


ANOMALOUS_LEGACY_SPELLS: dict[str, dict[str, Any]] = {
    "spatial_vector_dart_t3_st": {
        "id": "spatial_vector_dart_t3_st", "name": "Spatial Vector Spike", "emoji": "🌀",
        "art": "conduit", "anomalous_only": True, "discipline": "attack", "damage_type": "magical",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.3, "init_priority": 0, "is_silent": False,
        "description": "Compresses local spatial coordinates into a high-velocity vector spike that pierces anomalous wards.",
    },
    "reality_anchor_ward_t3_st": {
        "id": "reality_anchor_ward_t3_st", "name": "Reality Anchor Field", "emoji": "🛡️",
        "art": "bastion", "anomalous_only": True, "discipline": "support", "damage_type": "magical",
        "tier": 3, "tier_name": "Basic", "target_type": "support", "auto_hit": True,
        "mp_cost": 7, "buff_pct": 0.20, "stat_target": "DEF", "duration": 3,
        "init_priority": 0, "is_silent": False,
        "description": "Projects a localized Hume-stabilizing containment barrier.",
    },
    "cognito_suppress_t3_st": {
        "id": "cognito_suppress_t3_st", "name": "Cognitohazard Dampener", "emoji": "🧠",
        "art": "noetics", "anomalous_only": True, "discipline": "curse", "damage_type": "magical",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 7, "debuff_pct": 0.20, "stat_target": "ATK", "duration": 3,
        "init_priority": 0, "is_silent": False,
        "description": "Disrupts an entity's memetic frequency, suppressing its offensive manifestation.",
    },
    "sacred_ofuda_purge_t3_st": {
        "id": "sacred_ofuda_purge_t3_st", "name": "Sacred Ofuda Seal", "emoji": "✨",
        "art": "conduit", "anomalous_only": True, "discipline": "attack", "damage_type": "holy",
        "tier": 3, "tier_name": "Basic", "target_type": "single",
        "mp_cost": 6, "power_mult": 1.3, "init_priority": 0, "is_silent": False,
        "description": "Hurls consecrated shrine talismans that ignite on contact with paranormal entities.",
    },
    "cellular_resuscitate_t3_st": {
        "id": "cellular_resuscitate_t3_st", "name": "Bio-Resonance Mend", "emoji": "💚",
        "art": "bastion", "anomalous_only": True, "discipline": "support", "damage_type": "holy",
        "tier": 3, "tier_name": "Basic", "target_type": "support", "auto_hit": True,
        "mp_cost": 8, "heal_amount": 28, "init_priority": 0, "is_silent": False,
        "description": "Accelerates cellular regeneration via resonant bio-frequencies.",
    },
    "telekinetic_crush_t2_st": {
        "id": "telekinetic_crush_t2_st", "name": "Telekinetic Graviton Press", "emoji": "🌌",
        "art": "conduit", "anomalous_only": True, "discipline": "attack", "damage_type": "earth",
        "tier": 2, "tier_name": "Advanced", "target_type": "single",
        "mp_cost": 14, "power_mult": 2.1, "status_ailment": "Stunned",
        "init_priority": 0, "is_silent": False,
        "description": "Multiplies local gravity tenfold around a target, crushing it into the pavement.",
    },
    "resonance_cascade_t2_aoe": {
        "id": "resonance_cascade_t2_aoe", "name": "Psychokinetic Shockwave", "emoji": "⚡",
        "art": "conduit", "anomalous_only": True, "discipline": "attack", "damage_type": "shock",
        "tier": 2, "tier_name": "Advanced", "target_type": "aoe",
        "mp_cost": 18, "power_mult": 1.6, "status_ailment": "Shocked", "dot_damage": 12,
        "init_priority": -25, "is_silent": False,
        "description": "Unleashes an expanding electromagnetic and psychokinetic pulse across all hostiles.",
    },
    "summon_shikigami_hounds_t2_st": {
        "id": "summon_shikigami_hounds_t2_st", "name": "Invoke Shikigami Hounds", "emoji": "🐺",
        "art": "calling", "anomalous_only": True, "discipline": "summon", "damage_type": "holy",
        "tier": 2, "tier_name": "Advanced", "target_type": "summon", "auto_hit": True,
        "mp_cost": 16, "summon_template": "shikigami_hound", "summon_count": 2,
        "summon_duration": 3, "summon_archetype": "Stalker",
        "init_priority": 0, "is_silent": False,
        "description": "Breathes spiritual life into twin paper-talisman Shikigami hounds to hunt down anomalies.",
    },
    "entropy_siphon_t2_st": {
        "id": "entropy_siphon_t2_st", "name": "Abyssal Entropy Drain", "emoji": "🌑",
        "art": "bane", "anomalous_only": True, "discipline": "attack", "damage_type": "dark",
        "tier": 2, "tier_name": "Advanced", "target_type": "single",
        "mp_cost": 14, "power_mult": 2.0, "affixes": ["vampiric"],
        "init_priority": 0, "is_silent": False,
        "description": "Draws out the target's anomalous vitality through a dark rift, leeching vitality.",
    },
    "singularity_collapse_t1_aoe": {
        "id": "singularity_collapse_t1_aoe", "name": "Ultimate: Non-Euclidean Singularity", "emoji": "🕳️",
        "art": "conduit", "anomalous_only": True, "discipline": "attack", "damage_type": "dark",
        "tier": 1, "tier_name": "Master", "target_type": "aoe",
        "mp_cost": 34, "power_mult": 2.6, "affixes": ["sundering"],
        "init_priority": -25, "is_silent": False,
        "description": "SIGNATURE ULTIMATE: Collapses local three-dimensional space into a temporary event horizon.",
    },
    "heavenly_seal_exorcism_t1_st": {
        "id": "heavenly_seal_exorcism_t1_st", "name": "Ultimate: Grand Shrine Sovereign Seal", "emoji": "⛩️",
        "art": "conduit", "anomalous_only": True, "discipline": "attack", "damage_type": "holy",
        "tier": 1, "tier_name": "Master", "target_type": "single",
        "mp_cost": 28, "power_mult": 3.4, "affixes": ["sundering", "cleansing"],
        "init_priority": -25, "is_silent": False,
        "description": "SIGNATURE ULTIMATE: Manifests an eight-fold Torii gate of purifying light to obliterate an anomaly.",
    },
    "zero_point_rupture_t1_st": {
        "id": "zero_point_rupture_t1_st", "name": "Ultimate: Zero-Point Vector Severance", "emoji": "⚡",
        "art": "conduit", "anomalous_only": True, "discipline": "attack", "damage_type": "shock",
        "tier": 1, "tier_name": "Master", "target_type": "single",
        "mp_cost": 28, "power_mult": 3.4, "crit_bonus": 0.25, "affixes": ["sundering"],
        "init_priority": -25, "is_silent": False,
        "description": "SIGNATURE ULTIMATE: Overclocks anomalous weapon resonance to slice directly through dimensional seams.",
    },
    "ouroboros_event_horizon_t1_aoe": {
        "id": "ouroboros_event_horizon_t1_aoe", "name": "Ultimate: Crimson Eclipse Convergence", "emoji": "🩸",
        "art": "conduit", "anomalous_only": True, "discipline": "attack", "damage_type": "fire",
        "tier": 1, "tier_name": "Master", "target_type": "aoe",
        "mp_cost": 34, "power_mult": 2.5, "status_ailment": "Burned", "dot_damage": 24,
        "affixes": ["vampiric"], "init_priority": -25, "is_silent": False,
        "description": "SIGNATURE ULTIMATE: Unleashes a cataclysmic crimson flare across the entire zone.",
    },
}


LEGACY_SPELL_ID_ALIASES: dict[str, str] = {
    # Conduit - Arcane (3)
    "arcane_burst_t3_aoe": "arcane_barrage_t2_aoe",
    "arcane_lance_t2_st": "arcane_dart_t3_st",
    "astral_cataclysm_t1_aoe": "astral_beam_t1_st",
    # Conduit - Fire (3)
    "flame_wave_t3_aoe": "ignition_nova_t2_aoe",
    "pyroblast_t2_st": "firebolt_t3_st",
    "dragons_breath_t1_st": "hellfire_inferno_t1_aoe",
    # Conduit - Electric (4)
    "chain_lightning_t3_chain": "chain_lightning_t2_chain",
    "lightning_strike_t2_st": "spark_jolt_t3_st",
    "thunder_surge_t2_aoe": "chain_lightning_t2_chain",
    "ion_cannon_t1_st": "thunder_gods_wrath_t1_aoe",
    # Conduit - Ice (3)
    "frost_cone_t3_aoe": "blizzard_storm_t2_aoe",
    "glacial_spike_t2_st": "ice_shard_t3_st",
    "glacial_ruin_t1_aoe": "absolute_zero_t1_st",
    # Conduit - Water (3)
    "tidal_splash_t3_aoe": "tidal_wave_t2_aoe",
    "hydro_surge_t2_st": "water_jet_t3_st",
    "abyssal_torrent_t1_st": "leviathan_maelstrom_t1_aoe",
    # Conduit - Earth (3)
    "tremor_shock_t3_aoe": "earthquake_t2_aoe",
    "boulder_crush_t2_st": "stone_spike_t3_st",
    "continental_shatter_t1_aoe": "meteor_drop_t1_st",
    # Conduit - Wind (3)
    "wind_gust_t3_aoe": "vortex_cyclone_t2_aoe",
    "sonic_blade_t2_st": "gale_blade_t3_st",
    "razor_tempest_t1_st": "sky_ripping_hurricane_t1_aoe",
    # Conduit - Bio / Poison (3)
    "toxic_miasma_t3_aoe": "venomous_cloud_t2_aoe",
    "noxious_blast_t2_st": "venom_dart_t3_st",
    "plaguewind_t1_aoe": "deathblight_needle_t1_st",
    # Conduit - Holy (3)
    "holy_light_t3_aoe": "divine_radiance_t2_aoe",
    "sunburst_smite_t2_st": "radiant_spark_t3_st",
    "solar_ascension_t1_aoe": "heavens_judgement_t1_st",
    # Conduit - Dark (3)
    "shadow_veil_t3_aoe": "nether_grasp_t2_aoe",
    "abyssal_spike_t2_st": "shadow_bolt_t3_st",
    "eclipse_of_ruin_t1_aoe": "void_singularity_t1_st",
    # Calling (3)
    "iron_shrapnel_t3_aoe": "blade_tempest_t2_aoe",
    "conjure_greatsword_t2_st": "blade_tempest_t2_aoe",
    "executioners_blade_t1_st": "thousand_swords_t1_aoe",
    # Bane (2)
    "enfeeble_t2_st": "hex_of_torpor_t2_st",
    "acid_nova_t2_aoe": "venomous_cloud_t2_aoe",
}


def canonicalize_spell_id(spell_id: str | None) -> str:
    """Resolve retired or renamed legacy spell IDs onto canonical catalog IDs."""
    raw = str(spell_id or "").strip()
    if not raw:
        return ""
    if raw in LEGACY_SPELL_ID_ALIASES:
        return LEGACY_SPELL_ID_ALIASES[raw]
    low = raw.lower()
    if low in LEGACY_SPELL_ID_ALIASES:
        return LEGACY_SPELL_ID_ALIASES[low]
    return raw


def get_merchant_learnable_spells(scenario: Any = None) -> list[dict[str, Any]]:
    """Return canonical learnable spells eligible for merchant spellbook/schematic/datapad stock.

    Excludes ``anomalous_only``, ``awk_*``, ``spirit_summon_*``, and ``pact_*`` entries,
    and returns ``[]`` for ``"none"`` or ``"anomalous"`` scenarios.
    """
    mode = resolve_spell_system_mode(scenario)
    if mode in ("none", "anomalous"):
        return []
    out: list[dict[str, Any]] = []
    for sid, sp in CORE_SPELLS.items():
        if sp.get("anomalous_only"):
            continue
        if str(sid).startswith(("awk_", "spirit_summon_", "pact_")):
            continue
        out.append(dict(sp))
    return out


__all__ = [
    "ANOMALOUS_LEGACY_SPELLS",
    "ARCANE_ARTS",
    "CAST_MODES",
    "CORE_SPELLS",
    "LEGACY_SPELL_ID_ALIASES",
    "METAMAGIC_RUNES",
    "RUNE_BUDGET_BY_TIER",
    "canonicalize_spell_id",
    "get_merchant_learnable_spells",
    "get_spell_rune_role",
    "is_rune_compatible_with_spell",
]
