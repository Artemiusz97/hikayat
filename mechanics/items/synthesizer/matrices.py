"""Shared trait matrices, environmental/social profiles, and enchantment helpers (Layer 2 — Schema v2)."""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Mapping, Optional, Tuple

from mechanics.items.anomalous_gear import ANOMALOUS_ELEMENTS
from mechanics.items.equipment.tables import (
    E3_SIGNATURE_PASSIVES,
    RANDOM_AFFIX_POOL,
    SLOT_ALLOWED_AFFIXES,
)

# -----------------------------------------------------------------------------
# 1. Trait-Derived Weapon Matrices (Spec §5.2 & §5.3)
# -----------------------------------------------------------------------------

MELEE_MASS_HANDEDNESS_MATRIX: Dict[str, Dict[str, Dict[str, Any]]] = {
    "light": {
        "1H": {
            "multiplier": 0.85, "init_mod": 6, "eva": 4,
            "crit_bonus": 8, "armor_penetration": 0.05, "noise": 2,
        },
        "Versatile": {
            "multiplier": 0.95, "init_mod": 4, "eva": 2,
            "crit_bonus": 6, "armor_penetration": 0.05, "noise": 4,
        },
        "2H": {
            "multiplier": 1.15, "init_mod": 2, "eva": 0,
            "crit_bonus": 4, "armor_penetration": 0.10, "noise": 6,
        },
    },
    "medium": {
        "1H": {
            "multiplier": 1.05, "init_mod": 0, "eva": 0,
            "crit_bonus": 4, "armor_penetration": 0.08, "noise": 6,
        },
        "Versatile": {
            "multiplier": 1.15, "init_mod": 0, "eva": 0,
            "crit_bonus": 4, "armor_penetration": 0.10, "noise": 8,
        },
        "2H": {
            "multiplier": 1.38, "init_mod": -2, "eva": -2,
            "crit_bonus": 4, "armor_penetration": 0.15, "noise": 10,
        },
    },
    "heavy": {
        "1H": {
            "multiplier": 1.20, "init_mod": -4, "eva": -2,
            "crit_bonus": 2, "armor_penetration": 0.15, "noise": 10,
        },
        "Versatile": {
            "multiplier": 1.32, "init_mod": -4, "eva": -2,
            "crit_bonus": 2, "armor_penetration": 0.18, "noise": 12,
        },
        "2H": {
            "multiplier": 1.70, "init_mod": -8, "eva": -4,
            "crit_bonus": 0, "armor_penetration": 0.25, "noise": 14,
        },
    },
}

PROFILE_MODIFIERS: Dict[str, Dict[str, Any]] = {
    "thrust": {"acc": 4, "crit_bonus": 4, "armor_penetration": 0.05, "mult_delta": 0.0, "init_mod": 0, "stagger_bias": False},
    "slash": {"acc": 2, "crit_bonus": 2, "armor_penetration": 0.0, "mult_delta": 0.0, "init_mod": 0, "stagger_bias": False},
    "hack": {"acc": -2, "crit_bonus": 0, "armor_penetration": 0.07, "mult_delta": 0.08, "init_mod": 0, "stagger_bias": False},
    "blunt": {"acc": 0, "crit_bonus": -2, "armor_penetration": 0.15, "mult_delta": 0.0, "init_mod": 0, "stagger_bias": True},
    "reach": {"acc": 2, "crit_bonus": 0, "armor_penetration": 0.0, "mult_delta": 0.0, "init_mod": -2, "stagger_bias": False},
}

PROJECTILE_BASE_PROFILES: Dict[str, Dict[str, Any]] = {
    "pistol_round": {
        "flat_base": 38, "damage_type": "ballistic", "armor_penetration": 0.15,
        "noise": 40, "suppressed_noise": 12, "acc": 6, "concealable": True,
    },
    "scatter_shot": {
        "flat_base": 48, "damage_type": "ballistic", "armor_penetration": 0.10,
        "noise": 52, "acc": -2, "concealable": False,
    },
    "bolt": {
        "flat_base": 44, "damage_type": "physical", "armor_penetration": 0.25,
        "noise": 10, "acc": 8, "concealable": False,
    },
    "energy_cell": {
        "flat_base": 52, "damage_type": "energy", "armor_penetration": 0.20,
        "noise": 26, "acc": 6, "concealable": False,
    },
    "rifle_round": {
        "flat_base": 56, "damage_type": "ballistic", "armor_penetration": 0.25,
        "noise": 55, "acc": 8, "concealable": False,
    },
    "high_caliber_round": {
        "flat_base": 72, "damage_type": "ballistic", "armor_penetration": 0.35,
        "noise": 65, "acc": 6, "concealable": False,
    },
    "explosive_ordnance": {
        "flat_base": 76, "damage_type": "explosive", "armor_penetration": 0.30,
        "noise": 70, "acc": 0, "concealable": False,
    },
    "arrow": {
        "flat_base": 20, "damage_type": "physical", "armor_penetration": 0.10,
        "noise": 6, "acc": 10, "concealable": False,
    },
    "thrown": {
        "flat_base": 16, "damage_type": "physical", "armor_penetration": 0.05,
        "noise": 2, "acc": 10, "concealable": True,
    },
}

WEAPON_ARCHETYPE_ALIASES: Dict[str, str] = {
    "sword": "arming_sword",
}

WEAPON_TRAIT_SPECS: Dict[str, Dict[str, Any]] = {
    "dagger": {"family": "blade", "engagement": "melee", "handedness": "1H", "mass": "light", "finesse": True, "attack_modes": ["thrust", "slash"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": True, "material": "steel"},
    "rapier": {"family": "blade", "engagement": "melee", "handedness": "1H", "mass": "light", "finesse": True, "attack_modes": ["thrust"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "steel"},
    "fist_weapon": {"family": "fist", "engagement": "melee", "handedness": "1H", "mass": "light", "finesse": True, "attack_modes": ["blunt", "slash"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": True, "material": "steel"},
    "whip": {"family": "whip", "engagement": "reach", "handedness": "1H", "mass": "light", "finesse": True, "attack_modes": ["slash"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": True, "material": "leather"},
    "throwing": {"family": "thrown", "engagement": "ranged", "handedness": "1H", "mass": "light", "finesse": True, "attack_modes": ["ranged"], "damage_model": "draw_hybrid", "projectile_type": "thrown", "damage_type": "physical", "concealable": True, "material": "steel", "init_mod": 6, "eva": 4, "crit_bonus": 8},
    "shortsword": {"family": "blade", "engagement": "melee", "handedness": "1H", "mass": "medium", "finesse": False, "attack_modes": ["slash", "thrust"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "steel"},
    "arming_sword": {"family": "blade", "engagement": "melee", "handedness": "1H", "mass": "medium", "finesse": False, "attack_modes": ["slash", "thrust"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "steel"},
    "warhammer": {"family": "blunt", "engagement": "melee", "handedness": "Versatile", "mass": "medium", "finesse": False, "attack_modes": ["blunt", "thrust"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "steel"},
    "mace": {"family": "blunt", "engagement": "melee", "handedness": "1H", "mass": "medium", "finesse": False, "attack_modes": ["blunt"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "steel"},
    "axe": {"family": "axe", "engagement": "melee", "handedness": "1H", "mass": "medium", "finesse": False, "attack_modes": ["hack", "slash"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "steel"},
    "cleaver": {"family": "axe", "engagement": "melee", "handedness": "1H", "mass": "medium", "finesse": False, "attack_modes": ["hack", "slash"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "steel"},
    "baton": {"family": "blunt", "engagement": "melee", "handedness": "1H", "mass": "light", "finesse": False, "attack_modes": ["blunt"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": True, "material": "alloy"},
    "bastard_sword": {"family": "blade", "engagement": "melee", "handedness": "Versatile", "mass": "medium", "finesse": False, "attack_modes": ["slash", "thrust"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "steel"},
    "katana": {"family": "blade", "engagement": "melee", "handedness": "Versatile", "mass": "medium", "finesse": True, "attack_modes": ["slash", "thrust"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "folded_steel"},
    "spear": {"family": "polearm", "engagement": "reach", "handedness": "Versatile", "mass": "medium", "finesse": False, "attack_modes": ["thrust"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "ash_steel"},
    "longsword": {"family": "blade", "engagement": "melee", "handedness": "2H", "mass": "medium", "finesse": False, "attack_modes": ["slash", "thrust"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "steel"},
    "bat": {"family": "blunt", "engagement": "melee", "handedness": "2H", "mass": "medium", "finesse": False, "attack_modes": ["blunt"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "hardwood"},
    "greatsword": {"family": "blade", "engagement": "melee", "handedness": "2H", "mass": "heavy", "finesse": False, "attack_modes": ["slash", "hack"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "steel"},
    "polearm": {"family": "polearm", "engagement": "reach", "handedness": "2H", "mass": "heavy", "finesse": False, "attack_modes": ["hack", "thrust"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "ash_steel"},
    "pollaxe": {"family": "polearm", "engagement": "reach", "handedness": "2H", "mass": "heavy", "finesse": False, "attack_modes": ["hack", "blunt", "thrust"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": False, "material": "ash_steel"},
    "bow": {"family": "bow", "engagement": "ranged", "handedness": "2H", "mass": "medium", "finesse": False, "attack_modes": ["ranged"], "damage_model": "draw_hybrid", "projectile_type": "arrow", "damage_type": "physical", "concealable": False, "material": "yew_wood", "init_mod": -2, "eva": 0, "crit_bonus": 4},
    "crossbow": {"family": "crossbow", "engagement": "ranged", "handedness": "2H", "mass": "heavy", "finesse": False, "attack_modes": ["ranged"], "damage_model": "projectile_flat", "projectile_type": "bolt", "damage_type": "physical", "concealable": False, "material": "steel_wood", "init_mod": -6, "eva": -2, "crit_bonus": 4},
    "pistol": {"family": "firearm", "engagement": "ranged", "handedness": "Versatile", "mass": "light", "finesse": False, "attack_modes": ["ranged"], "damage_model": "projectile_flat", "projectile_type": "pistol_round", "damage_type": "ballistic", "concealable": True, "material": "polymer_steel", "init_mod": 0, "eva": 2, "crit_bonus": 6},
    "revolver": {"family": "firearm", "engagement": "ranged", "handedness": "Versatile", "mass": "light", "finesse": False, "attack_modes": ["ranged"], "damage_model": "projectile_flat", "projectile_type": "pistol_round", "projectile_pattern_mod": 4, "damage_type": "ballistic", "concealable": True, "material": "blued_steel", "init_mod": 0, "eva": 2, "crit_bonus": 6},
    "submachinegun": {"family": "firearm", "engagement": "ranged", "handedness": "Versatile", "mass": "light", "finesse": False, "attack_modes": ["ranged", "aoe"], "damage_model": "projectile_flat", "projectile_type": "pistol_round", "damage_type": "ballistic", "concealable": True, "material": "polymer_steel", "init_mod": 2, "eva": 2, "crit_bonus": 2, "acc_mod": -4},
    "musket": {"family": "firearm", "engagement": "ranged", "handedness": "2H", "mass": "medium", "finesse": False, "attack_modes": ["ranged", "thrust", "blunt"], "damage_model": "projectile_flat", "projectile_type": "rifle_round", "damage_type": "ballistic", "concealable": False, "material": "walnut_steel", "init_mod": -6, "eva": -2, "crit_bonus": 4, "special_traits": ["bayonet_equipped", "hybrid_melee_ranged"]},
    "rifle": {"family": "firearm", "engagement": "ranged", "handedness": "2H", "mass": "heavy", "finesse": False, "attack_modes": ["ranged"], "damage_model": "projectile_flat", "projectile_type": "rifle_round", "damage_type": "ballistic", "concealable": False, "material": "composite_steel", "init_mod": -8, "eva": -2, "crit_bonus": 6},
    "shotgun": {"family": "firearm", "engagement": "ranged", "handedness": "2H", "mass": "heavy", "finesse": False, "attack_modes": ["ranged", "blunt"], "damage_model": "projectile_flat", "projectile_type": "scatter_shot", "damage_type": "ballistic", "concealable": False, "material": "blued_steel", "init_mod": -8, "eva": -4, "crit_bonus": 0},
    "machinegun": {"family": "firearm", "engagement": "ranged", "handedness": "2H", "mass": "heavy", "finesse": False, "attack_modes": ["ranged", "aoe"], "damage_model": "projectile_flat", "projectile_type": "high_caliber_round", "damage_type": "ballistic", "concealable": False, "material": "stamped_steel", "init_mod": -8, "eva": -6, "crit_bonus": -2},
    "railgun": {"family": "energy_weapon", "engagement": "ranged", "handedness": "2H", "mass": "heavy", "finesse": False, "attack_modes": ["ranged"], "damage_model": "projectile_flat", "projectile_type": "high_caliber_round", "damage_type": "energy", "concealable": False, "material": "alloy_composite", "init_mod": -8, "eva": -6, "crit_bonus": 10},
    "flamethrower": {"family": "energy_weapon", "engagement": "ranged", "handedness": "2H", "mass": "heavy", "finesse": False, "attack_modes": ["aoe"], "damage_model": "projectile_flat", "projectile_type": "energy_cell", "damage_type": "fire", "concealable": False, "material": "alloy_steel", "init_mod": -8, "eva": -4, "crit_bonus": -4},
    "explosive": {"family": "explosive", "engagement": "ranged", "handedness": "2H", "mass": "heavy", "finesse": False, "attack_modes": ["explosive", "aoe"], "damage_model": "projectile_flat", "projectile_type": "explosive_ordnance", "damage_type": "explosive", "concealable": False, "material": "casing_alloy", "init_mod": -8, "eva": -6, "crit_bonus": -4},
    "wand": {"family": "catalyst", "engagement": "ranged", "handedness": "1H", "mass": "light", "finesse": False, "attack_modes": ["magic_channel"], "damage_model": "catalyst", "damage_type": "magical", "concealable": True, "material": "yew_wood", "catalyst_mult": 1.05, "macc": 6, "eva": 2, "crit_bonus": 2, "init_mod": 2},
    "staff": {"family": "catalyst", "engagement": "reach", "handedness": "2H", "mass": "medium", "finesse": False, "attack_modes": ["magic_channel", "blunt"], "damage_model": "catalyst", "damage_type": "magical", "concealable": False, "material": "oak_wood", "catalyst_mult": 1.18, "macc": 8, "eva": 0, "crit_bonus": 4, "init_mod": 2, "armor_penetration": 0.05},
    "improvised": {"family": "blunt", "engagement": "melee", "handedness": "1H", "mass": "light", "finesse": False, "attack_modes": ["blunt"], "damage_model": "melee_mult", "damage_type": "physical", "concealable": True, "material": "salvage"},
}

NON_COMBAT_PROP_SPECS: Dict[str, Dict[str, Any]] = {
    "fountain_pen": {"handedness": "1H", "mass": "light", "attack_modes": ["utility"], "material": "lacquer", "utility_tags": ["study_focus"]},
    "mechanical_pencil": {"handedness": "1H", "mass": "light", "attack_modes": ["utility"], "material": "resin", "utility_tags": ["study_focus"]},
    "wooden_ruler": {"handedness": "1H", "mass": "light", "attack_modes": ["utility"], "material": "wood", "utility_tags": []},
    "umbrella": {"handedness": "1H", "mass": "light", "attack_modes": ["utility"], "material": "vinyl", "utility_tags": []},
    "tennis_racket": {"handedness": "1H", "mass": "light", "attack_modes": ["sports"], "material": "graphite", "utility_tags": ["hobby_resonance:sports"]},
    "smart_stylus": {"handedness": "1H", "mass": "light", "attack_modes": ["tech"], "material": "aluminum", "utility_tags": ["study_focus"]},
    "acoustic_guitar": {"handedness": "2H", "mass": "medium", "attack_modes": ["music"], "material": "spruce", "utility_tags": ["hobby_resonance:music"]},
    "lacrosse_stick": {"handedness": "2H", "mass": "medium", "attack_modes": ["sports"], "material": "alloy", "utility_tags": ["hobby_resonance:sports"]},
    "camera": {"handedness": "1H", "mass": "light", "attack_modes": ["tech"], "material": "composite", "utility_tags": ["hobby_resonance:photography"]},
    "sketchbook": {"handedness": "1H", "mass": "light", "attack_modes": ["art"], "material": "paper", "utility_tags": ["study_focus", "hobby_resonance:art"]},
}

# -----------------------------------------------------------------------------
# 2. Armor, Shield, Wearable, Clothing & Utility Profile Matrices (Spec §5.4)
# -----------------------------------------------------------------------------

ARMOR_PROFILES: Dict[str, Dict[str, Any]] = {
    "clothes": {"material": "linen", "noise": 0, "concealment": 0, "insulation": 0, "breathability": 1, "waterproof": False, "hazard_seal": False, "visibility": "concealable", "style": "casual"},
    "magic_robe": {"material": "runic_silk", "noise": 0, "concealment": 10, "insulation": 1, "breathability": 1, "waterproof": False, "hazard_seal": False, "visibility": "concealable", "style": "arcane"},
    "leather": {"material": "hardened_leather", "noise": 5, "concealment": 0, "insulation": 1, "breathability": 0, "waterproof": False, "hazard_seal": False, "visibility": "overt_light", "style": "martial"},
    "kevlar": {"material": "aramid_weave", "noise": 5, "concealment": 5, "insulation": 0, "breathability": 0, "waterproof": False, "hazard_seal": False, "visibility": "concealable", "style": "tactical"},
    "chainmail": {"material": "riveted_steel", "noise": 12, "concealment": 0, "insulation": 0, "breathability": -1, "waterproof": False, "hazard_seal": False, "visibility": "overt_heavy", "style": "martial"},
    "lamellar": {"material": "lacquered_steel", "noise": 12, "concealment": 0, "insulation": 0, "breathability": -1, "waterproof": False, "hazard_seal": False, "visibility": "overt_heavy", "style": "martial"},
    "ceramic": {"material": "ceramic_composite", "noise": 14, "concealment": -5, "insulation": 0, "breathability": -1, "waterproof": False, "hazard_seal": False, "visibility": "overt_heavy", "style": "tactical"},
    "plate": {"material": "forged_steel", "noise": 25, "concealment": -10, "insulation": 0, "breathability": -2, "waterproof": False, "hazard_seal": False, "visibility": "overt_heavy", "style": "martial"},
    "composite": {"material": "composite_plate", "noise": 22, "concealment": -10, "insulation": 1, "breathability": -2, "waterproof": False, "hazard_seal": False, "visibility": "overt_heavy", "style": "tactical"},
    "power_armor": {"material": "sealed_alloy", "noise": 25, "concealment": -10, "insulation": 2, "breathability": -2, "waterproof": True, "hazard_seal": True, "visibility": "overt_heavy", "style": "tactical"},
}

SHIELD_PROFILES: Dict[str, Dict[str, Any]] = {
    "buckler": {"material": "steel", "noise": 2, "concealment": 0, "visibility": "overt_light", "style": "martial"},
    "heater_shield": {"material": "steel_wood", "noise": 6, "concealment": -5, "visibility": "overt_heavy", "style": "martial"},
    "tower_shield": {"material": "forged_steel", "noise": 15, "concealment": -10, "visibility": "overt_heavy", "style": "martial"},
    "riot_shield": {"material": "polycarbonate", "noise": 10, "concealment": -10, "visibility": "overt_heavy", "style": "tactical"},
    "energy_shield": {"material": "emitter_alloy", "noise": 4, "concealment": 0, "visibility": "overt_light", "style": "tactical"},
    # Non-combat bags & folders
    "school_satchel": {"material": "leather", "noise": 0, "concealment": 0, "visibility": "concealable", "style": "academic_uniform", "carry_bag": True},
    "canvas_backpack": {"material": "canvas", "noise": 0, "concealment": 0, "visibility": "concealable", "style": "casual", "carry_bag": True},
    "tote_bag": {"material": "cotton", "noise": 0, "concealment": 0, "visibility": "concealable", "style": "casual", "carry_bag": True},
    "binder_folder": {"material": "vinyl", "noise": 0, "concealment": 0, "visibility": "concealable", "style": "academic_uniform", "utility_tags": ["study_focus"]},
}

HEADWEAR_PROFILES: Dict[str, Dict[str, Any]] = {
    "cloth_hood": {"material": "wool", "noise": 0, "concealment": 10, "insulation": 1, "breathability": 0, "visibility": "concealable", "style": "casual"},
    "beanie": {"material": "knit_wool", "noise": 0, "concealment": 0, "insulation": 1, "breathability": 0, "visibility": "concealable", "style": "cozy"},
    "open_helm": {"material": "steel", "noise": 4, "concealment": 0, "insulation": 0, "breathability": 0, "visibility": "overt_light", "style": "martial"},
    "full_greathelm": {"material": "forged_steel", "noise": 10, "concealment": -5, "insulation": 0, "breathability": -1, "visibility": "overt_heavy", "style": "martial"},
    "circlet": {"material": "silver", "noise": 0, "concealment": 0, "insulation": 0, "breathability": 0, "visibility": "concealable", "style": "arcane"},
    "formal_hat": {"material": "felt", "noise": 0, "concealment": 0, "insulation": 0, "breathability": 0, "visibility": "concealable", "style": "formal"},
    "top_hat": {"material": "silk", "noise": 0, "concealment": 0, "insulation": 0, "breathability": 0, "visibility": "concealable", "style": "period_formal"},
}

FACEWEAR_PROFILES: Dict[str, Dict[str, Any]] = {
    "reading_glasses": {"material": "acetate", "noise": 0, "concealment": 0, "visibility": "concealable", "style": "casual", "utility_tags": ["study_focus"]},
    "ar_glasses": {"material": "polymer", "noise": 0, "concealment": 0, "visibility": "concealable", "style": "techwear", "utility_tags": ["study_focus"]},
    "cloth_mask": {"material": "cotton", "noise": 0, "concealment": 10, "visibility": "concealable", "style": "casual"},
    "gas_mask": {"material": "rubber_steel", "noise": 3, "concealment": -5, "breathability": -1, "hazard_seal": True, "visibility": "overt_heavy", "style": "tactical"},
    "respirator_half_mask": {"material": "polymer", "noise": 2, "concealment": 0, "hazard_seal": True, "visibility": "overt_light", "style": "tactical"},
    "tech_visor": {"material": "composite", "noise": 0, "concealment": 0, "visibility": "overt_light", "style": "tactical"},
    "cyber_optics": {"material": "alloy", "noise": 0, "concealment": 0, "visibility": "overt_light", "style": "cyberpunk"},
    "tactical_eyewear": {"material": "polycarbonate", "noise": 0, "concealment": 0, "visibility": "overt_light", "style": "tactical"},
}

GLOVE_PROFILES: Dict[str, Dict[str, Any]] = {
    "heavy_gauntlets": {"material": "forged_steel", "noise": 8, "concealment": -5, "breathability": -1, "visibility": "overt_heavy", "style": "martial"},
    "insulated_gloves": {"material": "rubber_wool", "noise": 0, "concealment": 0, "insulation": 1, "breathability": 0, "waterproof": True, "visibility": "concealable", "style": "outerwear"},
    "leather_gloves": {"material": "leather", "noise": 0, "concealment": 0, "insulation": 1, "breathability": 0, "visibility": "concealable", "style": "casual"},
    "arcane_gloves": {"material": "silk", "noise": 0, "concealment": 0, "visibility": "concealable", "style": "arcane"},
    "fingerless_gloves": {"material": "knit", "noise": 0, "concealment": 0, "breathability": 1, "visibility": "concealable", "style": "streetwear"},
}

SHOE_PROFILES: Dict[str, Dict[str, Any]] = {
    "stealth_boots": {"material": "suede", "noise": 0, "concealment": 10, "visibility": "concealable", "style": "streetwear"},
    "sandals": {"material": "leather", "noise": 0, "concealment": 0, "breathability": 2, "visibility": "concealable", "style": "casual"},
    "combat_boots": {"material": "leather_steel", "noise": 4, "concealment": 0, "insulation": 1, "waterproof": True, "visibility": "overt_light", "style": "tactical"},
    "heavy_greaves": {"material": "forged_steel", "noise": 12, "concealment": -5, "breathability": -1, "visibility": "overt_heavy", "style": "martial"},
    "hazard_boots": {"material": "vulcanized_rubber", "noise": 4, "concealment": 0, "waterproof": True, "hazard_seal": True, "visibility": "overt_light", "style": "tactical"},
    "riding_boots": {"material": "leather", "noise": 2, "concealment": 0, "insulation": 1, "visibility": "concealable", "style": "casual"},
}

CLOTHING_PROFILE_OVERRIDES: Dict[str, Dict[str, Any]] = {
    "winter_coat": {"material": "wool_down", "noise": 0, "concealment": 5, "insulation": 2, "breathability": -1, "waterproof": True},
    "duster_coat": {"material": "oilcloth", "noise": 0, "concealment": 5, "insulation": 1, "breathability": 0, "waterproof": True},
    "trenchcoat": {"material": "gabardine", "noise": 0, "concealment": 5, "insulation": 1, "breathability": 0, "waterproof": True},
    "cloak": {"material": "heavy_wool", "noise": 0, "concealment": 10, "insulation": 1, "breathability": 0, "waterproof": False},
    "raincoat": {"material": "vinyl", "noise": 2, "concealment": 0, "insulation": 0, "breathability": -1, "waterproof": True},
    "techwear_anorak": {"material": "gore_shell", "noise": 0, "concealment": 5, "insulation": 1, "breathability": 0, "waterproof": True},
    "sweater": {"material": "wool", "noise": 0, "concealment": 0, "insulation": 1, "breathability": 0, "waterproof": False},
    "cardigan": {"material": "knit_wool", "noise": 0, "concealment": 0, "insulation": 1, "breathability": 0, "waterproof": False},
    "hoodie": {"material": "fleece", "noise": 0, "concealment": 5, "insulation": 1, "breathability": 0, "waterproof": False},
    "shawl": {"material": "wool", "noise": 0, "concealment": 0, "insulation": 1, "breathability": 0, "waterproof": False},
    "leather_jacket": {"material": "leather", "noise": 2, "concealment": 0, "insulation": 1, "breathability": 0, "waterproof": False},
    "tank_top": {"material": "cotton", "noise": 0, "concealment": 0, "insulation": -1, "breathability": 2, "waterproof": False},
    "shorts": {"material": "cotton", "noise": 0, "concealment": 0, "insulation": -1, "breathability": 2, "waterproof": False},
    "skirt": {"material": "cotton", "noise": 0, "concealment": 0, "insulation": 0, "breathability": 1, "waterproof": False},
    "micro_pleated_skirt": {"material": "polyester", "noise": 0, "concealment": 0, "insulation": -1, "breathability": 2, "waterproof": False},
    "undershirt": {"material": "linen", "noise": 0, "concealment": 0, "insulation": 0, "breathability": 1, "waterproof": False},
    "casual_shirt": {"material": "cotton", "noise": 0, "concealment": 0, "insulation": 0, "breathability": 1, "waterproof": False},
    "tunic": {"material": "linen", "noise": 0, "concealment": 0, "insulation": 0, "breathability": 1, "waterproof": False},
    "jeans": {"material": "denim", "noise": 0, "concealment": 0, "insulation": 1, "breathability": 0, "waterproof": False},
    "cargo_pants": {"material": "canvas", "noise": 0, "concealment": 0, "insulation": 0, "breathability": 0, "waterproof": False},
    "techwear_joggers": {"material": "nylon", "noise": 0, "concealment": 0, "insulation": 0, "breathability": 1, "waterproof": True},
}

ACCESSORY_UTILITY_TAGS: Dict[str, List[str]] = {
    "smartwatch": ["study_focus"],
    "earbuds": ["hobby_resonance:music"],
}

# -----------------------------------------------------------------------------
# 3. Shared Enchantment & Component Helpers
# -----------------------------------------------------------------------------

THEME_ALIASES: Dict[str, str] = {
    "electric": "shock",
    "lightning": "shock",
    "bio": "poison",
    "frost": "ice",
    "flame": "fire",
    "aether": "arcane",
    "shadow": "dark",
    "radiant": "holy",
}
ANOMALOUS_THEME_TO_ELEM: Dict[str, str] = {
    "shock": "electric",
    "lightning": "electric",
    "poison": "bio",
    "arcane": "aether",
    "holy": "aether",
    "dark": "aether",
}
ELEMENT_CONVERT_KEYS: frozenset[str] = frozenset({
    "fire", "shock", "ice", "poison", "holy", "dark", "earth", "water", "wind", "energy",
})
DEFAULT_ENCHANT_THEMES: Tuple[str, ...] = tuple(E3_SIGNATURE_PASSIVES.keys())
E_TIER_TO_AFFIX_RANGE: Dict[str, str] = {
    "minor": "t3_range",
    "major": "t2_range",
    "mythic": "t1_range",
}
TACTICAL_FAMILIES: frozenset[str] = frozenset({"firearm", "energy_weapon", "explosive"})

_RESIST_PROTECTION_MAP: Tuple[Tuple[str, str], ...] = (
    ("fire_res", "fire"),
    ("shock_res", "shock"),
    ("ice_res", "ice"),
    ("poison_res", "poison"),
    ("holy_res", "holy"),
    ("dark_res", "dark"),
    ("earth_res", "earth"),
    ("water_res", "water"),
    ("wind_res", "wind"),
    ("omni_res", "all elements"),
)


def carry_bonus_for_quality(q_tier: str) -> int:
    """Return carry_bonus slots for non-combat bags (Q1-Q2: +2, Q3: +3, Q4: +4)."""
    if q_tier == "masterwork":
        return 4
    if q_tier == "fine":
        return 3
    return 2


def normalize_theme(raw_theme: str | None) -> Optional[str]:
    if not raw_theme:
        return None
    key = str(raw_theme).strip().lower().replace(" ", "_").replace("-", "_")
    key = THEME_ALIASES.get(key, key)
    return key if key in E3_SIGNATURE_PASSIVES else None


def resolve_anomalous_element(
    enchantment_theme: str | None,
    element_override: str | None,
    rng_obj: Any,
) -> str:
    raw_t = str(enchantment_theme or element_override or "").strip().lower()
    mapped = ANOMALOUS_THEME_TO_ELEM.get(raw_t, raw_t)
    return mapped if mapped in ANOMALOUS_ELEMENTS else str(rng_obj.choice(ANOMALOUS_ELEMENTS))


def extract_component_overrides(components: Mapping[str, Any] | None) -> Dict[str, Any]:
    """Flatten Phase-2 component override dicts into deltas and functional traits."""
    out: Dict[str, Any] = {
        "material_override": None,
        "noise_delta": 0,
        "concealment_delta": 0,
        "acc_delta": 0,
        "macc_delta": 0,
        "crit_delta": 0,
        "init_delta": 0,
        "eva_delta": 0,
        "ap_delta": 0.0,
        "mult_delta": 0.0,
        "projectile_damage_delta": 0,
        "functional_traits": [],
    }
    if not isinstance(components, Mapping):
        return out

    mat_ov = components.get("material_override")
    if isinstance(mat_ov, str) and mat_ov.strip():
        out["material_override"] = mat_ov.strip().lower()

    for comp_key, comp_val in components.items():
        if comp_key == "material_override" or not isinstance(comp_val, Mapping):
            continue
        if isinstance(comp_val.get("material_override"), str) and comp_val["material_override"].strip():
            out["material_override"] = comp_val["material_override"].strip().lower()
        for int_k in (
            "noise_delta", "concealment_delta", "acc_delta", "macc_delta",
            "crit_delta", "init_delta", "eva_delta", "projectile_damage_delta",
        ):
            if comp_val.get(int_k) is not None:
                out[int_k] += int(comp_val[int_k])
        for flt_k in ("ap_delta", "mult_delta"):
            if comp_val.get(flt_k) is not None:
                out[flt_k] += float(comp_val[flt_k])
        if comp_val.get("suppressed") and "suppressed" not in out["functional_traits"]:
            out["functional_traits"].append("suppressed")
        for list_k in ("functional_traits", "special_traits"):
            raw_list = comp_val.get(list_k)
            if isinstance(raw_list, (list, tuple, set)):
                for trait in raw_list:
                    t_str = str(trait).strip()
                    if t_str and t_str not in out["functional_traits"]:
                        out["functional_traits"].append(t_str)
    return out


def build_signature_passive(theme: str, *, role: str = "weapon") -> Optional[Dict[str, Any]]:
    sig_def = E3_SIGNATURE_PASSIVES.get(theme)
    if not sig_def:
        return None
    payload = copy.deepcopy(sig_def.get(role) or sig_def.get("wearable") or {})
    return {
        "id": sig_def["id"],
        "name": sig_def["name"],
        "theme": theme,
        **payload,
    }


def make_profiles(
    *,
    noise: int = 0,
    concealment: int = 0,
    insulation: int = 0,
    breathability: int = 0,
    waterproof: bool = False,
    hazard_seal: bool = False,
    style: str = "casual",
    visibility: str = "concealable",
    impression_bonus: int = 0,
) -> Tuple[Dict[str, int], Dict[str, Any], Dict[str, Any]]:
    return (
        {"noise": int(noise), "concealment": int(concealment)},
        {
            "insulation": int(insulation),
            "breathability": int(breathability),
            "waterproof": bool(waterproof),
            "hazard_seal": bool(hazard_seal),
        },
        {
            "style": str(style),
            "visibility": str(visibility),
            "impression_bonus": int(impression_bonus),
        },
    )


def roll_slot_enchantment_affixes(
    *,
    slot_key: str,
    stat_mods: Dict[str, Any],
    e_tier: str,
    theme: str,
    rng_obj: Any,
) -> None:
    """Roll slot-valid non-weapon enchantment affixes onto `stat_mods`."""
    allowed = SLOT_ALLOWED_AFFIXES.get(slot_key, frozenset())
    if not allowed:
        return
    range_key = E_TIER_TO_AFFIX_RANGE.get(e_tier, "t3_range")
    if e_tier == "minor":
        budget = 1
    elif e_tier == "major":
        budget = rng_obj.randint(2, 3)
    else:
        budget = rng_obj.randint(3, 4)

    candidates = [
        k for k in allowed
        if k in RANDOM_AFFIX_POOL
        and not (k == "omni_res" and e_tier == "minor")
        and not (k == "omni_res" and slot_key == "clothing" and e_tier != "mythic")
    ]
    if not candidates:
        return

    chosen: List[str] = []
    themed_pool = [
        k for k in candidates
        if theme in (RANDOM_AFFIX_POOL[k].get("themes") or ())
    ]
    if themed_pool:
        chosen.append(str(rng_obj.choice(themed_pool)))

    remaining = [k for k in candidates if k not in chosen]
    need = max(0, budget - len(chosen))
    while len(chosen) < budget and need > 0 and remaining:
        pick = str(rng_obj.choice(remaining))
        remaining.remove(pick)
        chosen.append(pick)

    for a_key in chosen:
        a_def = RANDOM_AFFIX_POOL[a_key]
        min_v, max_v = a_def.get(range_key, (1, 5))
        if max_v <= 0:
            continue
        rolled_val = int(rng_obj.randint(min_v, max_v))
        if a_key in ("atk_pct", "matk_pct"):
            stat_mods[a_key] = round(float(stat_mods.get(a_key, 0.0)) + (rolled_val / 100.0), 2)
        elif a_key in ("cha", "per"):
            stat_mods[a_key] = max(-1, min(1, int(stat_mods.get(a_key, 0)) + 1))
        else:
            stat_mods[a_key] = int(stat_mods.get(a_key, 0)) + rolled_val


def apply_defensive_affix_effects(meta: Dict[str, Any], stat_mods: Mapping[str, Any]) -> None:
    """Fold DT and ballistic armor affixes onto `base_dt`, `type_dt`, and `protection_types`."""
    base_dt = int(meta.get("base_dt", 0) or 0)
    if "dt_bonus" in stat_mods:
        base_dt += int(stat_mods["dt_bonus"])
    meta["base_dt"] = base_dt
    if "dt_contribution" in meta:
        meta["dt_contribution"] = base_dt

    type_dt = meta.setdefault("type_dt", {})
    if not isinstance(type_dt, dict):
        type_dt = {}
        meta["type_dt"] = type_dt

    if "magic_dt" in stat_mods:
        type_dt["magical"] = int(type_dt.get("magical", base_dt)) + int(stat_mods["magic_dt"])
    if "ballistic_weave" in stat_mods:
        val = int(stat_mods["ballistic_weave"])
        type_dt["pistol_round"] = int(type_dt.get("pistol_round", base_dt)) + val
        type_dt["scatter_shot"] = int(type_dt.get("scatter_shot", base_dt)) + val
    if "ceramic_insert" in stat_mods:
        val = int(stat_mods["ceramic_insert"])
        type_dt["rifle_round"] = int(type_dt.get("rifle_round", base_dt)) + val
        type_dt["high_caliber_round"] = int(type_dt.get("high_caliber_round", base_dt)) + val
    if "anti_puncture" in stat_mods:
        val = int(stat_mods["anti_puncture"])
        type_dt["arrow"] = int(type_dt.get("arrow", base_dt)) + val
        type_dt["bolt"] = int(type_dt.get("bolt", base_dt)) + val
    if "ablative_coating" in stat_mods:
        val = int(stat_mods["ablative_coating"])
        type_dt["energy_cell"] = int(type_dt.get("energy_cell", base_dt)) + val
        type_dt["energy"] = int(type_dt.get("energy", base_dt)) + val

    if "block_chance" in stat_mods and int(meta.get("block_chance", 0) or 0) > 0:
        meta["block_chance"] = int(meta["block_chance"]) + int(stat_mods["block_chance"])

    prots = meta.get("protection_types")
    if isinstance(prots, list):
        for res_key, label in _RESIST_PROTECTION_MAP:
            if res_key in stat_mods and label not in prots:
                prots.append(label)


def wrap_metadata_as_item(metadata: Dict[str, Any], *, use_gear_prefix: bool = False) -> Dict[str, Any]:
    """Wrap synthesized Schema v2 metadata in the standard item envelope dict."""
    from mechanics.items.envelope import serialize_item
    from mechanics.items.equipment.metadata import build_equipment_effect_str

    effect = build_equipment_effect_str(metadata) if use_gear_prefix else serialize_item(metadata)
    item: Dict[str, Any] = {
        "name": str(metadata.get("name") or "Item"),
        "item_type": str(metadata.get("item_type") or "Item"),
        "slot": str(metadata.get("slot") or "Main Weapon"),
        "effect": effect,
        "metadata": metadata,
        "slot_cost": 1,
    }
    if metadata.get("description"):
        item["description"] = str(metadata["description"])
    if metadata.get("price") is not None:
        item["price"] = metadata["price"]
    return item
