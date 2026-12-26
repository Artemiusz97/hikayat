from __future__ import annotations
import random
import re
from typing import Dict, Any, List, Mapping, Optional

from mechanics.items.tags import derive_weapon_tags, is_narrative_item, make_narrative_metadata
from mechanics.items.envelope import serialize_item

WEAPON_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "dagger": {
        "mass": "light", "handedness": "1H", "attack_types": ["thrust", "slash"],
        "default_damage": {"physical": 1.0}, "multiplier": 0.85, "crit_bonus": 12,
        "base_acc": 8, "base_eva": 4
    },
    "shortsword": {
        "mass": "medium", "handedness": "1H", "attack_types": ["slash", "thrust"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.05, "crit_bonus": 6,
        "base_acc": 2, "base_eva": 0
    },
    "arming_sword": {
        "mass": "medium", "handedness": "1H", "attack_types": ["slash", "thrust"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.05, "crit_bonus": 6,
        "base_acc": 2, "base_eva": 0
    },
    "wand": {
        "mass": "light", "handedness": "1H", "attack_types": ["magic_channel"],
        "default_damage": {"magical": 1.0}, "multiplier": 1.05, "crit_bonus": 2,
        "base_macc": 6, "base_eva": 2
    },
    "pistol": {
        "mass": "light", "handedness": "Versatile", "attack_types": ["ranged"],
        "default_damage": {"ballistic": 1.0}, "multiplier": 1.00, "crit_bonus": 6,
        "base_acc": 6, "base_eva": 2, "projectile_type": "pistol_round"
    },
    "throwing": {
        "mass": "light", "handedness": "1H", "attack_types": ["ranged"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.00, "crit_bonus": 8,
        "base_acc": 10, "base_eva": 4, "projectile_type": "thrown"
    },
    "sword": {
        "mass": "medium", "handedness": "1H", "attack_types": ["slash", "thrust"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.05, "crit_bonus": 6,
        "base_acc": 2, "base_eva": 0
    },
    "bastard_sword": {
        "mass": "medium", "handedness": "Versatile", "attack_types": ["slash", "thrust"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.15, "crit_bonus": 6,
        "base_acc": 2, "base_eva": 0
    },
    "longsword": {
        "mass": "medium", "handedness": "2H", "attack_types": ["slash", "thrust"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.38, "crit_bonus": 6,
        "base_acc": 2, "base_eva": -2
    },
    "axe": {
        "mass": "medium", "handedness": "1H", "attack_types": ["hack", "slash"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.13, "crit_bonus": 4,
        "base_acc": -2, "base_eva": 0
    },
    "mace": {
        "mass": "medium", "handedness": "1H", "attack_types": ["blunt"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.05, "crit_bonus": 2,
        "base_acc": 0, "base_eva": 0
    },
    "spear": {
        "mass": "medium", "handedness": "Versatile", "attack_types": ["thrust"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.15, "crit_bonus": 8,
        "base_acc": 6, "base_eva": 0
    },
    "revolver": {
        "mass": "light", "handedness": "Versatile", "attack_types": ["ranged"],
        "default_damage": {"ballistic": 1.0}, "multiplier": 1.00, "crit_bonus": 6,
        "base_acc": 6, "base_eva": 2, "projectile_type": "pistol_round"
    },
    "greatsword": {
        "mass": "heavy", "handedness": "2H", "attack_types": ["slash", "hack"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.70, "crit_bonus": 2,
        "base_acc": 2, "base_eva": -4
    },
    "polearm": {
        "mass": "heavy", "handedness": "2H", "attack_types": ["hack", "thrust"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.78, "crit_bonus": 0,
        "base_acc": 0, "base_eva": -4
    },
    "pollaxe": {
        "mass": "heavy", "handedness": "2H", "attack_types": ["hack", "blunt", "thrust"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.78, "crit_bonus": 0,
        "base_acc": 0, "base_eva": -4
    },
    "warhammer": {
        "mass": "medium", "handedness": "Versatile", "attack_types": ["blunt", "thrust"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.15, "crit_bonus": 2,
        "base_acc": 0, "base_eva": 0
    },
    "staff": {
        "mass": "medium", "handedness": "2H", "attack_types": ["magic_channel", "blunt"],
        "default_damage": {"magical": 1.0}, "multiplier": 1.18, "crit_bonus": 4,
        "base_macc": 8, "base_eva": 0
    },
    "bow": {
        "mass": "medium", "handedness": "2H", "attack_types": ["ranged"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.00, "crit_bonus": 4,
        "base_acc": 10, "base_eva": 0, "projectile_type": "arrow"
    },
    "crossbow": {
        "mass": "heavy", "handedness": "2H", "attack_types": ["ranged"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.00, "crit_bonus": 4,
        "base_acc": 8, "base_eva": -2, "projectile_type": "bolt"
    },
    "rifle": {
        "mass": "heavy", "handedness": "2H", "attack_types": ["ranged"],
        "default_damage": {"ballistic": 1.0}, "multiplier": 1.00, "crit_bonus": 6,
        "base_acc": 8, "base_eva": -2, "projectile_type": "rifle_round"
    },
    "shotgun": {
        "mass": "heavy", "handedness": "2H", "attack_types": ["ranged", "blunt"],
        "default_damage": {"ballistic": 1.0}, "multiplier": 1.00, "crit_bonus": 0,
        "base_acc": -2, "base_eva": -4, "projectile_type": "scatter_shot"
    },
    "machinegun": {
        "mass": "heavy", "handedness": "2H", "attack_types": ["ranged", "aoe"],
        "default_damage": {"ballistic": 1.0}, "multiplier": 1.00, "crit_bonus": -2,
        "base_acc": 6, "base_eva": -6, "projectile_type": "high_caliber_round"
    },
    "explosive": {
        "mass": "heavy", "handedness": "2H", "attack_types": ["explosive", "aoe"],
        "default_damage": {"explosive": 1.0}, "multiplier": 1.00, "crit_bonus": -4,
        "base_acc": 0, "base_eva": -6, "projectile_type": "explosive_ordnance"
    },
    "musket": {
        "mass": "medium", "handedness": "2H",
        "attack_types": ["ranged", "thrust", "blunt"],
        "attack_profiles": {
            "ranged": {"multiplier": 1.00, "damage_type": "ballistic", "acc": 8, "damage_model": "projectile_flat"},
            "thrust": {"multiplier": 1.20, "damage_type": "physical", "acc": 8, "damage_model": "melee_mult"},
            "blunt":  {"multiplier": 0.90, "damage_type": "physical", "acc": 2, "damage_model": "melee_mult"}
        },
        "default_damage": {"ballistic": 1.0}, "multiplier": 1.00, "crit_bonus": 4,
        "base_acc": 8, "base_eva": -2, "special_traits": ["bayonet_equipped", "hybrid_melee_ranged"],
        "projectile_type": "rifle_round"
    },
    "katana": {
        "mass": "medium", "handedness": "Versatile", "attack_types": ["slash", "thrust"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.15, "crit_bonus": 6,
        "base_acc": 2, "base_eva": 0
    },
    "rapier": {
        "mass": "light", "handedness": "1H", "attack_types": ["thrust"],
        "default_damage": {"physical": 1.0}, "multiplier": 0.85, "crit_bonus": 12,
        "base_acc": 4, "base_eva": 4
    },
    "cleaver": {
        "mass": "medium", "handedness": "1H", "attack_types": ["hack", "slash"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.13, "crit_bonus": 4,
        "base_acc": -2, "base_eva": 0
    },
    "baton": {
        "mass": "light", "handedness": "1H", "attack_types": ["blunt"],
        "default_damage": {"physical": 1.0}, "multiplier": 0.85, "crit_bonus": 6,
        "base_acc": 0, "base_eva": 4
    },
    "bat": {
        "mass": "medium", "handedness": "2H", "attack_types": ["blunt"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.38, "crit_bonus": 2,
        "base_acc": 0, "base_eva": -2
    },
    "whip": {
        "mass": "light", "handedness": "1H", "attack_types": ["slash"],
        "default_damage": {"physical": 1.0}, "multiplier": 0.85, "crit_bonus": 10,
        "base_acc": 4, "base_eva": 4
    },
    "submachinegun": {
        "mass": "light", "handedness": "Versatile", "attack_types": ["ranged", "aoe"],
        "default_damage": {"ballistic": 1.0}, "multiplier": 1.00, "crit_bonus": 2,
        "base_acc": 2, "base_eva": 2, "projectile_type": "pistol_round"
    },
    "railgun": {
        "mass": "heavy", "handedness": "2H", "attack_types": ["ranged"],
        "default_damage": {"energy": 1.0}, "multiplier": 1.00, "crit_bonus": 10,
        "base_acc": 6, "base_eva": -6, "projectile_type": "high_caliber_round"
    },
    "flamethrower": {
        "mass": "heavy", "handedness": "2H", "attack_types": ["aoe"],
        "default_damage": {"fire": 1.0}, "multiplier": 1.00, "crit_bonus": -4,
        "base_acc": 6, "base_eva": -4, "projectile_type": "energy_cell"
    },
    "fist_weapon": {
        "mass": "light", "handedness": "1H", "attack_types": ["blunt", "slash"],
        "default_damage": {"physical": 1.0}, "multiplier": 0.85, "crit_bonus": 10,
        "base_acc": 8, "base_eva": 6
    },
    "improvised": {
        "mass": "light", "handedness": "1H", "attack_types": ["blunt"],
        "default_damage": {"physical": 1.0}, "multiplier": 0.70, "crit_bonus": 0,
        "base_acc": 2, "base_eva": 0
    }
}

NON_COMBAT_WEAPON_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "fountain_pen": {
        "mass": "light", "handedness": "1H", "attack_types": ["utility", "stabbing"],
        "default_damage": {"physical": 1.0}, "multiplier": 0.75, "crit_bonus": 6,
        "base_acc": 3, "base_eva": 0
    },
    "mechanical_pencil": {
        "mass": "light", "handedness": "1H", "attack_types": ["utility", "stabbing"],
        "default_damage": {"physical": 1.0}, "multiplier": 0.70, "crit_bonus": 4,
        "base_acc": 2, "base_eva": 0
    },
    "wooden_ruler": {
        "mass": "light", "handedness": "1H", "attack_types": ["utility", "bludgeoning"],
        "default_damage": {"physical": 1.0}, "multiplier": 0.80, "crit_bonus": 2,
        "base_acc": 2, "base_eva": 1
    },
    "umbrella": {
        "mass": "light", "handedness": "1H", "attack_types": ["utility", "bludgeoning", "stabbing"],
        "default_damage": {"physical": 1.0}, "multiplier": 0.90, "crit_bonus": 4,
        "base_acc": 1, "base_eva": 2
    },
    "tennis_racket": {
        "mass": "light", "handedness": "1H", "attack_types": ["sports", "bludgeoning"],
        "default_damage": {"physical": 1.0}, "multiplier": 0.95, "crit_bonus": 6,
        "base_acc": 3, "base_eva": 2
    },
    "smart_stylus": {
        "mass": "light", "handedness": "1H", "attack_types": ["tech", "stabbing"],
        "default_damage": {"physical": 0.5, "energy": 0.5}, "multiplier": 0.75, "crit_bonus": 5,
        "base_acc": 4, "base_eva": 0
    },
    "acoustic_guitar": {
        "mass": "medium", "handedness": "2H", "attack_types": ["music", "bludgeoning"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.10, "crit_bonus": 5,
        "base_acc": 0, "base_eva": -1
    },
    "lacrosse_stick": {
        "mass": "medium", "handedness": "2H", "attack_types": ["sports", "bludgeoning"],
        "default_damage": {"physical": 1.0}, "multiplier": 1.15, "crit_bonus": 4,
        "base_acc": 2, "base_eva": 0
    },
    "camera": {
        "mass": "light", "handedness": "1H", "attack_types": ["tech", "channeling"],
        "default_damage": {"energy": 1.0}, "multiplier": 0.70, "crit_bonus": 10,
        "base_acc": 4, "base_eva": 0
    },
    "sketchbook": {
        "mass": "light", "handedness": "1H", "attack_types": ["art", "bludgeoning"],
        "default_damage": {"physical": 1.0}, "multiplier": 0.70, "crit_bonus": 3,
        "base_acc": 1, "base_eva": 1
    }
}

_WEAPON_ARCHETYPE_COMBAT_DEFAULTS: Dict[str, tuple[int, str, float]] = {
    # archetype: (init_mod, range_band, armor_penetration)
    "dagger": (6, "melee", 0.10),
    "shortsword": (0, "melee", 0.08),
    "arming_sword": (0, "melee", 0.08),
    "wand": (2, "ranged", 0.00),
    "pistol": (0, "ranged", 0.15),
    "throwing": (6, "ranged", 0.05),
    "sword": (0, "melee", 0.08),
    "bastard_sword": (0, "melee", 0.10),
    "longsword": (-2, "melee", 0.15),
    "axe": (0, "melee", 0.15),
    "mace": (0, "melee", 0.23),
    "spear": (-2, "reach", 0.15),
    "revolver": (0, "ranged", 0.15),
    "greatsword": (-8, "melee", 0.25),
    "polearm": (-10, "reach", 0.32),
    "pollaxe": (-10, "reach", 0.32),
    "warhammer": (0, "melee", 0.25),
    "staff": (2, "reach", 0.05),
    "bow": (-2, "ranged", 0.10),
    "crossbow": (-6, "ranged", 0.25),
    "rifle": (-8, "ranged", 0.25),
    "shotgun": (-8, "ranged", 0.10),
    "machinegun": (-8, "ranged", 0.35),
    "explosive": (-8, "ranged", 0.30),
    "musket": (-6, "ranged", 0.25),
    "katana": (0, "melee", 0.10),
    "rapier": (6, "melee", 0.10),
    "cleaver": (0, "melee", 0.15),
    "baton": (6, "melee", 0.20),
    "bat": (-2, "melee", 0.30),
    "whip": (4, "reach", 0.05),
    "submachinegun": (2, "ranged", 0.15),
    "railgun": (-8, "ranged", 0.35),
    "flamethrower": (-8, "ranged", 0.20),
    "fist_weapon": (6, "melee", 0.20),
    "improvised": (6, "melee", 0.20),
}

for arch, data in list(WEAPON_ARCHETYPES.items()) + list(NON_COMBAT_WEAPON_ARCHETYPES.items()):
    # Populate per-archetype initiative, range band, and base armor penetration defaults
    if arch in _WEAPON_ARCHETYPE_COMBAT_DEFAULTS:
        d_init, d_band, d_ap = _WEAPON_ARCHETYPE_COMBAT_DEFAULTS[arch]
    else:
        d_init = 6 if data.get("mass") == "light" else (0 if data.get("mass") == "medium" else -8)
        d_band = "ranged" if "ranged" in (data.get("attack_types") or []) else "melee"
        d_ap = 0.0
    data.setdefault("init_mod", d_init)
    data.setdefault("range_band", d_band)
    data.setdefault("armor_penetration", d_ap)

    # Ensure attack_profiles exist for every archetype
    if "attack_profiles" not in data:
        base_dmg_type = list(data.get("default_damage", {"physical": 1.0}).keys())[0]
        base_mult = data.get("multiplier", 1.0)
        data["attack_profiles"] = {
            atk_type: {
                "multiplier": base_mult,
                "damage_type": base_dmg_type,
                "acc": data.get("base_acc", 0)
            }
            for atk_type in data.get("attack_types", ["slash"])
        }
    
    # Extract all distinct damage types across profiles
    profile_dmg_types = list({p["damage_type"] for p in data["attack_profiles"].values()})
    
    data["tags"] = derive_weapon_tags(
        archetype=arch,
        handedness=data["handedness"],
        mass=data["mass"],
        attack_types=data["attack_types"],
        damage_types=profile_dmg_types,
        special_traits=data.get("special_traits", []),
        projectile_type=data.get("projectile_type")
    )

THEME_AFFIXES: Dict[str, Dict[str, list[str]]] = {
    "fire": {
        "prefixes_t3": ["Cinder", "Warm", "Ember-Forged", "Smoldering"],
        "prefixes_t2": ["Flame-Forged", "Pyre-Bound", "Blazing", "Magma", "Molten"],
        "prefixes_t1": ["Sunfire", "Infernal", "Phoenix-Forged", "Dragon-Fire", "Hellfire"],
        "suffixes_t2": ["of Embers", "of the Flame", "of Ignition", "of Scorch"],
        "suffixes_t1": ["of the Inferno", "of the Sun-King", "of Cataclysmic Fire", "of the Dragon Core"]
    },
    "shock": {
        "prefixes_t3": ["Static", "Spark", "Charged", "Conducted"],
        "prefixes_t2": ["Storm-Wrought", "Thunderous", "Volt-Charged", "Crackling", "Lightning-Etched"],
        "prefixes_t1": ["Thunder God's", "Tempest-Born", "Supercharged", "Maelstrom", "Ion-Fused"],
        "suffixes_t2": ["of Sparks", "of Thunder", "of the Current", "of Jolt"],
        "suffixes_t1": ["of the Tempest", "of the Thunder God", "of Endless Lightning", "of the Storm Sovereign"]
    },
    "ice": {
        "prefixes_t3": ["Chilled", "Frost", "Cold-Iron", "Brisk"],
        "prefixes_t2": ["Frost-Bound", "Glacial", "Permafrost", "Winter-Touched", "Rime-Carved"],
        "prefixes_t1": ["Absolute-Zero", "Glacier-Heart", "Blizzard-Forged", "Cryo-Relic", "Epoch-Ice"],
        "suffixes_t2": ["of Frost", "of the Glacier", "of Winter", "of Rime"],
        "suffixes_t1": ["of the Eternal Winter", "of Absolute Zero", "of the Blizzard Lord", "of Frozen Epochs"]
    },
    "poison": {
        "prefixes_t3": ["Tainted", "Acidic", "Venom", "Corrosive"],
        "prefixes_t2": ["Venomous", "Toxic", "Serpent's", "Acid-Etched", "Viper-Scaled"],
        "prefixes_t1": ["Deathblight", "Plague-Bringer's", "Apex-Toxic", "Necro-Venom", "Miasmic"],
        "suffixes_t2": ["of Venom", "of the Viper", "of Corrosion", "of Decay"],
        "suffixes_t1": ["of the Black Serpent", "of Pestilence", "of Total Contagion", "of Deathblight"]
    },
    "holy": {
        "prefixes_t3": ["Blessed", "Bright", "Hallowed", "Pure"],
        "prefixes_t2": ["Radiant", "Consecrated", "Divine", "Sun-Blessed", "Luminous"],
        "prefixes_t1": ["Seraphic", "Archangel's", "Heavenly", "God-Touched", "Celestial"],
        "suffixes_t2": ["of Light", "of Dawn", "of the Seraph", "of Grace"],
        "suffixes_t1": ["of the Heavens", "of Eternal Dawn", "of Divine Judgement", "of the Sun Deity"]
    },
    "dark": {
        "prefixes_t3": ["Dusk", "Shaded", "Grim", "Shadow"],
        "prefixes_t2": ["Shadow-Forged", "Abyssal", "Void-Touched", "Nether", "Dread"],
        "prefixes_t1": ["Void-Singularity", "Eclipse-Forged", "Nether-Lord's", "Oblivion", "Doom-Wrought"],
        "suffixes_t2": ["of Shadows", "of the Void", "of Dusk", "of the Nether"],
        "suffixes_t1": ["of the Abyss", "of Eclipse", "of Nether Ruin", "of the World-Ender"]
    },
    "energy": {
        "prefixes_t3": ["Coherent", "Focus", "Charged", "Active"],
        "prefixes_t2": ["Particle-Tuned", "Laser-Honed", "Coherent-Beam", "Disruptor"],
        "prefixes_t1": ["Antimatter-Flux", "Singularity-Arc", "Hyper-Beam", "Tachyon-Emitter"],
        "suffixes_t2": ["of Dispersion", "of Coherence", "of Ionization", "of the Ray"],
        "suffixes_t1": ["of Stellar Fusion", "of the Disintegration Ray", "of Cosmic Flux"]
    },
    "earth": {
        "prefixes_t3": ["Stone", "Clay", "Granite", "Earth-Bound", "Crag"],
        "prefixes_t2": ["Terra-Forged", "Brimstone", "Geomantic", "Obsidian-Vein", "Tectonic"],
        "prefixes_t1": ["Continental-Core", "Pangaea", "Earthshaker", "Colossus-Hewn", "Titan-Terra"],
        "suffixes_t2": ["of Stone", "of the Mountain", "of the Earth", "of Tremors"],
        "suffixes_t1": ["of the Continental Colossus", "of Tectonic Ruin", "of the Deep Earth Lord", "of Pangaea's Core"]
    },
    "water": {
        "prefixes_t3": ["Brook", "Rain", "Tide", "Wave-Touched", "Stream"],
        "prefixes_t2": ["Tidal", "Ocean-Forged", "Torrential", "Riptide", "Aqua-Infused"],
        "prefixes_t1": ["Abyssal-Tide", "Leviathan's", "Maelstrom-Born", "Tsunami-Forged", "Ocean-Sovereign's"],
        "suffixes_t2": ["of the Tides", "of the Current", "of the Wave", "of the Torrent"],
        "suffixes_t1": ["of the Leviathan Core", "of the Abyssal Sea", "of Cataclysmic Deluge", "of the Maelstrom Sovereign"]
    },
    "wind": {
        "prefixes_t3": ["Breeze", "Gust", "Draft", "Wind-Blown", "Zephyr"],
        "prefixes_t2": ["Zephyr-Forged", "Gale-Force", "Tempestuous", "Whirlwind", "Aero-Infused"],
        "prefixes_t1": ["Hurricane-Core", "Sky-Sovereign's", "Typhoon-Born", "Cyclone", "Heavenly-Gale"],
        "suffixes_t2": ["of the Zephyr", "of the Gale", "of Gusts", "of the Wind"],
        "suffixes_t1": ["of the Tempest Sovereign", "of Endless Cyclones", "of the Sky Dominator", "of the Hurricane Eye"]
    }
}

ARMOR_PIERCING_AFFIXES: Dict[str, float] = {
    # 25% DT penetration
    "thermal-chambered": 0.25,
    "valve rupture": 0.25,
    "pressurized": 0.25,
    "spike-studded": 0.25,
    "piercing": 0.25,
    "piston-driven": 0.25,
    "needle-point": 0.25,
    "steam-puncture": 0.25,
    # 30% DT penetration
    "armor-cracking": 0.30,
    "flechette": 0.30,
    # 35% DT penetration
    "blight-edged": 0.35,
    "high-frequency": 0.35,
    "marrow-piercing": 0.35,
    # 40% DT penetration
    "monomolecular": 0.40,
    "mono-wire": 0.40,
    "monowire": 0.40,
    "hyper-coil": 0.40,
    "depleted-uranium": 0.40,
    "nanite-honed": 0.40,
    # 45% DT penetration
    "plasma-sheathed": 0.45,
    # 50% DT penetration
    "soul-rending": 0.50,
    # 55% DT penetration
    "vibro-edged": 0.55,
    "vibro": 0.55,
    "quantum-phase": 0.55,
    "god-slayer": 0.55,
    "tachyon-pulsed": 0.55,
    # 75% DT penetration (Strict 75% Maximum Ceiling)
    "phase-shifted": 0.75,
    "phase-shift": 0.75,
    "star-forged": 0.75,
    "void-touched": 0.75,
    "antimatter": 0.75,
    "singularity": 0.75,
    "zero-day": 0.75,
    "graviton-collapsed": 0.75,
    "chrono-rending": 0.75,
}

SCENARIO_AFFIXES: Dict[str, Dict[str, Any]] = {'fantasy': {'archetype_names': {'sword': ['Arming Sword',
                                           'Broadsword',
                                           'Longsword',
                                           'Knightly Blade',
                                           'Bastard Sword',
                                           'Falchion',
                                           'Side Sword',
                                           'Ritter Sword'],
                                 'dagger': ['Hunting Dagger',
                                            'Stiletto',
                                            'Dirk',
                                            'Poniard',
                                            'Baselard',
                                            'Misericorde',
                                            'Rondel Dagger',
                                            'Boot Knife'],
                                 'greatsword': ['Claymore',
                                                'Zweihander',
                                                'Greatsword',
                                                'Bastard Sword',
                                                'Highland Flamberge',
                                                "Executioner's Blade",
                                                'Kriegsmesser'],
                                 'shortsword': ['Gladius',
                                                'Shortsword',
                                                'Cutlass',
                                                'Seax',
                                                'Spatha',
                                                'Kopis',
                                                'Arming Shortblade'],
                                 'katana': ['Katana', 'Nodachi', 'Wakizashi', 'Tachi', 'Chokuto', 'Nagamaki'],
                                 'rapier': ['Estoc',
                                            'Rapier',
                                            'Duelling Foil',
                                            'Colichemarde',
                                            'Cup-Hilt Rapier',
                                            'Swept-Hilt Blade'],
                                 'axe': ['Battleaxe',
                                         'Bearded Axe',
                                         'War Hatchet',
                                         'Francisca',
                                         'Double-Bitted Greataxe',
                                         'Danish Axe',
                                         'Tabar'],
                                 'mace': ['Spiked Mace',
                                          'Flanged Mace',
                                          'Morningstar',
                                          'Heavy Club',
                                          'Gothic Mace',
                                          'Warmace',
                                          'Bludgeon'],
                                 'warhammer': ['Warhammer',
                                               'Bec de Corbin',
                                               'Lucerne Hammer',
                                               "Horseman's Pick",
                                               'Crushing Sledge',
                                               'Poleaxe Hammer'],
                                 'spear': ['Hunting Spear',
                                           'Javelin',
                                           'Boar Spear',
                                           'Winged Spear',
                                           'Ashen Pike',
                                           'Pilum',
                                           'Dory Spear'],
                                 'polearm': ['Halberd',
                                             'Glaive',
                                             'Partisan',
                                             'Billhook',
                                             'Voulge',
                                             'Guisarme',
                                             'Lochaber Axe'],
                                 'bow': ['Recurve Bow',
                                         'Longbow',
                                         'Yew Shortbow',
                                         'Composite Bow',
                                         'Elven Flatbow',
                                         'War Longbow'],
                                 'crossbow': ['Heavy Arbalest',
                                              'Light Crossbow',
                                              'Siege Crossbow',
                                              'Repeating Cranequin Crossbow',
                                              'Hand Arbalest',
                                              'Windlass Arbalest'],
                                 'staff': ['Mage Staff',
                                           'Gnarled Runestaff',
                                           'Quarterstaff',
                                           'Hardwood Crook',
                                           'Oak Focus Staff',
                                           'Iron-Shod Stave'],
                                 'wand': ['Magic Wand',
                                          'Crystal Wand',
                                          'Focus Rod',
                                          'Yew Scepter',
                                          'Elder Wand',
                                          'Arcane Spindle'],
                                 'whip': ['Leather Bullwhip',
                                          'Barbed Whip',
                                          "Cat-o'-Nine-Tails",
                                          'Scourge',
                                          'Braided Leather Lash',
                                          'Chain Whip'],
                                 'cleaver': ['Iron Cleaver',
                                             "Butcher's Blade",
                                             'Meat Chopper',
                                             'War Cleaver',
                                             'Heavy Falchion Cleaver',
                                             'Bone Chopper'],
                                 'baton': ['Hardwood Truncheon',
                                           'Wooden Baton',
                                           "Watchman's Cudgel",
                                           'Oak Billett',
                                           'Iron-Ringed Baton'],
                                 'bat': ['Heavy Cudgel',
                                         'War Club',
                                         'Spiked Greatclub',
                                         'Knotted Oak Bat',
                                         'Iron-Studded Club'],
                                 'throwing': ['Throwing Daggers',
                                              'Throwing Axes',
                                              'Iron Darts',
                                              'Francisca Blades',
                                              'Chakram Rings',
                                              'Kunai Knives'],
                                 'fist_weapon': ['Iron Cestus',
                                                 'Spiked Knuckles',
                                                 'Bladed Gauntlets',
                                                 "Brawler's Cestus",
                                                 'Studded Leather Wraps',
                                                 'Tiger Claws'],
                                 'improvised': ['Torch',
                                                'Pitchfork',
                                                "Smith's Tongs",
                                                'Iron Candelabra',
                                                "Heavy Miner's Pick",
                                                "Woodcutter's Wedge",
                                                'Sledge Mallet'],
                                 'pistol': ['Flintlock Pistol',
                                            'Dragon Handgun',
                                            'Black-Powder Pistol',
                                            'Queen Anne Pistol',
                                            'Wheellock Pistol',
                                            'Pocket Horse-Pistol'],
                                 'musket': ['Flintlock Musket',
                                            'Matchlock Arquebus',
                                            'Bayoneted Musket',
                                            'Cavalry Caliver',
                                            'Rifled Flintlock',
                                            'Wall-Gun Musket'],
                                 'revolver': ['Pepperbox Pistol',
                                              'Multi-Shot Hand-Cannon',
                                              'Volley Pistol',
                                              'Turret Handgun',
                                              'Rotating Cylinder Wheelgun'],
                                 'rifle': ['Flintlock Long-Rifle',
                                           'Jaeger Rifle',
                                           'Rifled Musketoon',
                                           'Heavy Hunting Arquebus',
                                           "Sharpshooter's Long-Gun"],
                                 'shotgun': ['Blunderbuss',
                                             'Hand Mortar',
                                             'Swivel Gun Scatterbore',
                                             'Dragon Horn Gun',
                                             'Heavy Flared Scattergun'],
                                 'machinegun': ['Volley Gun',
                                                'Repeating Arquebus',
                                                'Multi-Barreled Organ Gun',
                                                'Clockwork Volley Gun',
                                                'Rapid-Fire Ribaudequin'],
                                 'explosive': ['Black-Powder Bomb',
                                               'Dwarven Blast-Flask',
                                               'Alchemical Fire Pot',
                                               'Greek Fire Urn',
                                               'Sulfur Grenade',
                                               'Dwarven Blast-Charge'],
                                 'submachinegun': ['Repeating Crossbow Pistol',
                                                   'Multi-Dart Launcher',
                                                   'Rapid Spring-Caster',
                                                   'Clockwork Repeater',
                                                   'Double-Action Flechette Launcher'],
                                 'railgun': ['Lightning-Rod Caster',
                                             'Arcane Ballista',
                                             'Storm-Pillar Projector',
                                             'Runic Rail-Spike Caster',
                                             'Leyline Accelerator'],
                                 'flamethrower': ['Greek Fire Projector',
                                                  'Dragon-Breath Sprayer',
                                                  'Alchemical Siphon',
                                                  'Brimstone Igniter',
                                                  'Naphtha Fire-Bellows'],
                                 'fountain_pen': ['Classic Quill',
                                                  "Scribe's Dip Pen",
                                                  "Illuminator's Golden Quill",
                                                  'Parchment Calligraphy Pen',
                                                  'Feather Writing Scribe'],
                                 'mechanical_pencil': ['Lead Stylus',
                                                       'Drafting Scribe',
                                                       'Silverpoint Drawing Stylus',
                                                       'Alchemical Marking Scribe'],
                                 'wooden_ruler': ['Carved Wooden Straightedge',
                                                  "Carpenter's Rule",
                                                  'Guild Measuring Rod',
                                                  'Brass-Tipped Oak Ruler'],
                                 'umbrella': ['Oiled Silk Parasol',
                                              'Canopy Umbrella',
                                              'Waxed Linen Rain-Shade',
                                              'Noble Velvet Parasol'],
                                 'tennis_racket': ['Court Racket',
                                                   'Strung Paddle',
                                                   'Jeu de Paume Bat',
                                                   'Parchment-Faced Paddle'],
                                 'smart_stylus': ['Crystal Inscription Stylus',
                                                  'Enchanted Scribe',
                                                  'Rune-Carving Needle',
                                                  'Glow-Gem Stylus'],
                                 'acoustic_guitar': ['Lute',
                                                     "Minstrel's Cittern",
                                                     'Acoustic Mandolin',
                                                     'Bardic Vielle',
                                                     'Chamber Gittern'],
                                 'lacrosse_stick': ['Crosse Staff',
                                                    'Net-Headed Stick',
                                                    'Pouch-Tipped Throwing Staff',
                                                    'Hickory Game Crosse'],
                                 'camera': ['Alchemical Scrying Lens',
                                            'Shadow-Capture Box',
                                            'Camera Obscura',
                                            'Mystic Silver Mirror'],
                                 'sketchbook': ['Parchment Tome',
                                                'Illuminated Grimoire',
                                                'Leatherbound Journal',
                                                'Vellum Bestiary',
                                                "Monk's Codex"]},
             'prefixes_t3': ['Iron',
                             'Steel',
                             'Hardened',
                             'Honed',
                             'Stout',
                             'Sturdy',
                             "Apprentice's",
                             'Tempered',
                             'Forged',
                             'Solid',
                             'Common',
                             'Reliable'],
             'prefixes_t2': ['Runic',
                             'Gilded',
                             'Obsidian',
                             'Mithril',
                             'Flame-Forged',
                             'Frost-Bound',
                             'Storm-Wrought',
                             'Vibro-Edged',
                             'Silver-Plated',
                             'Adamant',
                             'Spell-Woven',
                             "Knight's",
                             "Warden's",
                             'Engraved'],
             'prefixes_t1': ['Sunfire',
                             'Dragon-Forged',
                             'Void-Touched',
                             'Star-Forged',
                             'Celestial',
                             'Abyssal',
                             "God-King's",
                             'Aegis-Bound',
                             'Mythic',
                             "Archon's",
                             'Epoch-Shattering',
                             'Primordial',
                             "Hero's Legacy"],
             'suffixes_t2': ['of Sparks',
                             'of Frost',
                             'of the Guardian',
                             'of Swiftness',
                             'of Piercing',
                             'of Warding',
                             'of Courage',
                             'of Might',
                             'of the Duelist',
                             'of Iron Will',
                             'of the Vanguard',
                             'of Valor'],
             'suffixes_t1': ['of the Dragon Slayer',
                             'of the World-Ender',
                             'of Eternal Dawn',
                             'of Astral Ruin',
                             'of Immortality',
                             'of the High Heavens',
                             'of Unconquered Glory',
                             'of the Archmage',
                             'of the Ancient Kings']},
 'steampunk': {'archetype_names': {'sword': ['Brass-Hilted Saber',
                                             'Steam-Heated Blade',
                                             'Aetheric Cutlass',
                                             'Piston-Assisted Broadsword',
                                             'Clockwork Hanger',
                                             'Pressure-Vented Rapier-Sword',
                                             'Copper-Ribbed Cutlass'],
                                   'dagger': ['Steam-Assisted Stiletto',
                                              'Clockwork Trench Knife',
                                              'Aether-Etched Bodkin',
                                              'Pneumatic Dirk',
                                              'Spring-Loaded Punch Dagger',
                                              'Rivet-Hilted Bodkin'],
                                   'greatsword': ['Hydraulic Executioner Greatsword',
                                                  'Pneumatic Claymore',
                                                  'Gilded-Gear Greatsword',
                                                  'Steam-Piston Zweihander',
                                                  'High-Torque Buster',
                                                  'Flywheel Greatsword'],
                                   'shortsword': ["Machinist's Shortsword",
                                                  'Brass Hanger',
                                                  'Toothed Saw-Sword',
                                                  'Galvanic Shortblade',
                                                  'Pressure Shortsword',
                                                  'Boiler-Plate Cutlass'],
                                   'katana': ['Folded-Brass Katana',
                                              'Steam-Tempered Nodachi',
                                              'Clockwork Razor Katana',
                                              'Galvanic Steel Katana',
                                              'Pneumatic Iaido Blade'],
                                   'rapier': ['Electrified Foil',
                                              'Spring-Loaded Estoc',
                                              'Aether-Channeled Rapier',
                                              'Galvanic Needle Blade',
                                              'Pneumatic Colichemarde',
                                              'Tesla Duelling Foil'],
                                   'axe': ['Boiler-Forged Broadaxe',
                                           'Rivet-Breaker Battleaxe',
                                           'Steam-Cutter Hatchet',
                                           'Pneumatic Cleaving Axe',
                                           'Toothed Gear-Axe',
                                           'Industrial Pipe Axe'],
                                   'mace': ['Cylinder Flail',
                                            'Cogwheel Morningstar',
                                            'Pressure-Vented Mace',
                                            'Steam-Piston Bludgeon',
                                            'Galvanic Flanged Mace',
                                            'Heavy Gear-Head Club'],
                                   'warhammer': ['Piston-Driven Sledge',
                                                 'Heavy Brass Spanner',
                                                 'Hydraulic Maul',
                                                 'Boiler-Plate War Hammer',
                                                 'Steam Forge Hammer',
                                                 'High-Torque Demolition Mallet'],
                                   'spear': ['Galvanic Harpoon',
                                             'Pneumatic Lance',
                                             'Steam-Javelin',
                                             'Pressure-Tipped Pike',
                                             'Spring-Ejecting Spear',
                                             'Boiler-Valve Harpoon'],
                                   'polearm': ['Aetheric Induction Halberd',
                                               'Boiler-Plate Glaive',
                                               'Piston-Gisarme',
                                               'Toothed Steam-Poleaxe',
                                               'Cogwheel Partisan',
                                               'Hydraulic Billhook'],
                                   'bow': ['Compound Cog-Bow',
                                           'Tension-Cabled Longbow',
                                           'Brass Pulley Recurve',
                                           'Hydraulic Draw-Bow',
                                           'Clockwork Heavy Bow'],
                                   'crossbow': ['Pneumatic Arbalest',
                                                'Clockwork Repeating Crossbow',
                                                'Magazine Bolt-Launcher',
                                                'High-Pressure Gas Crossbow',
                                                'Steam-Crank Arbalest',
                                                'Rotary Quarrel Caster'],
                                   'staff': ['Galvanic Induction Staff',
                                             'Aetheric Tuning Stave',
                                             'Boiler-Regulator Staff',
                                             'Tesla Discharge Staff',
                                             'Pressurized Steam Stave',
                                             'Voltaic Coil Staff'],
                                   'wand': ['Voltaic Arc-Wand',
                                            'Miniature Tesla Wand',
                                            'Aether-Prism Baton',
                                            'Brass Spark-Rod',
                                            'Capacitor Discharge Wand',
                                            'Galvanic Tuning Rod'],
                                   'whip': ['Braided Copper Cable Whip',
                                            'Galvanic Shock-Whip',
                                            'Pressurized Chain Whip',
                                            'Pneumatic Segmented Lash',
                                            'Steam-Vented Cable Lash'],
                                   'cleaver': ['Steam-Powered Bone-Saw',
                                               'Brass Meat Cleaver',
                                               'Rivet Cleaver',
                                               'Piston Butcher Blade',
                                               'Rotating Saw Cleaver',
                                               'Industrial Carcass Chopper'],
                                   'baton': ['Galvanic Stun-Baton',
                                             'Brass Heavy Truncheon',
                                             'Steam-Vented Shock Club',
                                             'Pneumatic Security Baton',
                                             'Copper-Core Nightstick'],
                                   'bat': ['Lead-Weighted Iron Bat',
                                           'Reinforced Brass Club',
                                           'Toothed Engine Bat',
                                           'Copper-Plated Cudgel',
                                           'Steel-Cored Riveted Slugger'],
                                   'throwing': ['Spring-Loaded Chakrams',
                                                'Galvanic Spikes',
                                                'Clockwork Flechettes',
                                                'Steam-Vented Throwing Knives',
                                                'Gyro-Darts',
                                                'Rivet Projectiles'],
                                   'fist_weapon': ['Steam-Piston Cestus',
                                                   'Brass Knuckles',
                                                   'Clockwork Power-Grip',
                                                   'Hydraulic Fist Plating',
                                                   'Galvanic Shock-Gauntlets',
                                                   'Pneumatic Ram-Knuckles'],
                                   'improvised': ['Heavy Pipe Wrench',
                                                  'Hot Coal Tongs',
                                                  'Steam Exhaust Pipe',
                                                  'Pressure Valve Iron',
                                                  'Loose Boiler Spanner',
                                                  'Forged Iron Crow-Lever'],
                                   'pistol': ['Brass Pepperbox',
                                              'Clockwork Derringer',
                                              'Pneumatic Hand-Mortar',
                                              'Galvanic Spark Pistol',
                                              'Steam-Dart Pistol',
                                              'High-Pressure Pocket Pistol'],
                                   'musket': ['Galvanic Musket-Rifle',
                                              'Pressure-Cylinder Carbine',
                                              'Bayoneted Steam-Musket',
                                              'Brass Flintlock Arquebus',
                                              'Voltaic Caliver'],
                                   'revolver': ['Galvanic Six-Shooter',
                                                'Brass Cylinder Revolver',
                                                'Pressure-Cylinder Revolver',
                                                'Clockwork Mag-Revolver',
                                                'Heavy Bore Wheel-Gun',
                                                'Aetheric Cartridge Revolver'],
                                   'rifle': ['Pneumatic Steam-Rifle',
                                             'Galvanic Arc-Caster',
                                             'Aetheric Long-Rifle',
                                             'Lever-Action Brass Carbine',
                                             'Compressed-Air Jaeger Rifle',
                                             'Steam-Jacketed Sharpshooter Rifle'],
                                   'shotgun': ['Double-Barreled Blunderbuss',
                                               'Steam-Piston Trench Gun',
                                               'Scatter-Bore Musketoon',
                                               'Galvanic Blast-Cannon',
                                               'Rivet-Firing Trench Sweeper'],
                                   'machinegun': ['Crank Gatling Gun',
                                                  'Steam-Vented Auto-Rifle',
                                                  'Voltaic Chain-Shooter',
                                                  'Clockwork Rotary Gun',
                                                  'Pressurized Belt-Fed Repeater'],
                                   'explosive': ['Pressurized Steam Grenade',
                                                 'Galvanic Concussion Bomb',
                                                 'Dynamite Bundle',
                                                 'Aether-Vapor Flask',
                                                 'Clockwork Shrapnel Mine',
                                                 'Nitroglycerin Canister'],
                                   'submachinegun': ['Piston-Driven Auto-Pistol',
                                                     'Clockwork Sub-Repeater',
                                                     'Compact Coil-SMG',
                                                     'Galvanic Machine Pistol',
                                                     'High-RPM Pneumatic Carbine'],
                                   'railgun': ['Galvanic Coil-Caster',
                                               'Voltaic Induction Accelerator',
                                               'Magnetic Arc-Rifle',
                                               'Capacitor Rail Cannon',
                                               'Aetheric Hyper-Spike Driver'],
                                   'flamethrower': ['Kerosene Pressure-Thrower',
                                                    'Aether-Vented Flame-Lance',
                                                    'Boiler Incinerator',
                                                    'Naphtha Jet Projector',
                                                    'Steam-Atomized Igniter'],
                                   'fountain_pen': ['Brass Reservoir Fountain Pen',
                                                    'Galvanic Stylus Pen',
                                                    'Pneumatic Piston Fountain Pen',
                                                    'Gilded Clockwork Scribe',
                                                    'Pressure-Fed Ink Pen'],
                                   'mechanical_pencil': ['Clockwork Drafting Pencil',
                                                         'Precision Brass Pencil',
                                                         'Knurled Copper Leadholder',
                                                         'Steam-Driven Scribe Pencil'],
                                   'wooden_ruler': ['Brass-Edged Boxwood Ruler',
                                                    'Slide Rule',
                                                    "Machinist's Folding Yardstick",
                                                    "Surveyor's Vernier Scale"],
                                   'umbrella': ['Reinforced Steel-Ribbed Parasol',
                                                'Pneumatic Caned Umbrella',
                                                'Clockwork Deployable Parasol',
                                                'Brass-Spoke Storm Canopy'],
                                   'tennis_racket': ['Victorian Lawn Tennis Racket',
                                                     'Laminated Ash Racket',
                                                     'Brass-Strung Vintage Racket',
                                                     'Spring-Tensioned Paddle'],
                                   'smart_stylus': ['Galvanic Telegraph Stylus',
                                                    'Perforated Card Punch',
                                                    'Electro-Magnetic Transcriber',
                                                    'Aetheric Induction Stylus'],
                                   'acoustic_guitar': ['Resonator Brass Guitar',
                                                       'Parlor Acoustic Guitar',
                                                       'Mechanical Peg Guitar',
                                                       'Galvanic Acoustic Mandolin'],
                                   'lacrosse_stick': ['Lawn Lacrosse Shaft',
                                                      'Steamed Hickory Crosse',
                                                      'Braided Copper Pocket Crosse',
                                                      'Victorian Club Crosse'],
                                   'camera': ['Brass Bellows Daguerreotype Camera',
                                              'Clockwork Field Camera',
                                              'Magnesium Flash Stereoscope',
                                              'Wet-Plate Bellows Lens'],
                                   'sketchbook': ['Architectural Blueprint Folio',
                                                  "Machinist's Linen Sketchbook",
                                                  'Embossed Leather Patent Journal',
                                                  'Vellum Drafting Pad']},
               'prefixes_t3': ['Brass-Plated',
                               'Copper',
                               'Clockwork',
                               'Steam-Vented',
                               'Rivet-Bound',
                               "Machinist's",
                               'Standard',
                               'Cast-Iron',
                               'Toothed',
                               'Gasket-Sealed',
                               'Crank-Driven',
                               'Sprocket-Linked'],
               'prefixes_t2': ['Pneumatic',
                               'Galvanic',
                               'Aether-Tuned',
                               'Boiler-Forged',
                               'Voltaic',
                               'Pressurized',
                               'Gilded-Gear',
                               'High-Torque',
                               'Capacitor-Fed',
                               'Arc-Forged',
                               'Steam-Driven',
                               'Flywheel-Tuned',
                               'Dynamo-Laced'],
               'prefixes_t1': ['Perpetual-Motion',
                               'Grand Victorian',
                               "Master Artificer's",
                               "Aether-Sovereign's",
                               "Dreadnought's",
                               "Tesla's Masterwork",
                               "Ironclad Sovereign's",
                               "Apex Chronometer's",
                               "Royal Inventor's"],
               'suffixes_t2': ['of the Piston',
                               'of Steam Exhaust',
                               'of Galvanic Induction',
                               'of Copper Coils',
                               'of Valve Rupture',
                               'of Escapement',
                               'of High Pressure',
                               'of the Boiler Works',
                               'of Arc Flash',
                               'of High Torque'],
               'suffixes_t1': ['of Clockwork Ruin',
                               'of the Brass Core',
                               'of Endless Pressure',
                               'of the High Boiler',
                               'of Aetheric Resonance',
                               'of the Industrial Revolution',
                               'of Steam Dominance',
                               'of the Iron Sovereign']},
 'cyberpunk': {'archetype_names': {'sword': ['Thermal Katana',
                                             'Vibro-Katana',
                                             'Monomolecular Blade',
                                             'High-Frequency Cutlass',
                                             'Polymer Shock-Blade',
                                             'Neon Edge Longblade',
                                             'High-Tech Katana'],
                                   'dagger': ['Monomolecular Shiv',
                                              'Neuro-Stun Shank',
                                              'Ceramic Tanto',
                                              'Tungsten Bodkin',
                                              'Plasma Trench Knife',
                                              'Carbon-Alloy Scalpel'],
                                   'greatsword': ['Vibro-Executioner Greatsword',
                                                  'Heavy Kinetic Buster Blade',
                                                  'Titanium Greatsword',
                                                  'Monomolecular Zweihander',
                                                  'High-Frequency Cleaver Sword'],
                                   'shortsword': ['Vibro-Wakizashi',
                                                  'Tactical Short-Machete',
                                                  'Alloy Gladius',
                                                  'Tungsten Shortblade',
                                                  'Ceramic Stun-Sword'],
                                   'katana': ['Arasaka Black-Steel Katana',
                                              'Thermal-Edged Katana',
                                              'Smart-Linked Nodachi',
                                              'High-Frequency Katana',
                                              'Ghost-Protocol Shinai'],
                                   'rapier': ['High-Frequency Estoc',
                                              'Needle-Alloy Duelling Blade',
                                              'Shock-Foil',
                                              'Laser-Etched Rapier',
                                              'Polymer Stun-Epee'],
                                   'axe': ['Carbon-Fiber Tactical Axe',
                                           'Thermal-Chambered Hatchet',
                                           'High-Frequency Tomahawk',
                                           'Tungsten Breaching Axe',
                                           'Ceramic Cleaver-Axe'],
                                   'mace': ['Pneumatic Shock-Mace',
                                            'Mag-Pulse Morningstar',
                                            'Kinetic Trench Club',
                                            'EMP Heavy Bludgeon',
                                            'Shock-Spike Mace'],
                                   'warhammer': ['Hydraulic Impact Sledge',
                                                 'High-Yield Kinetic Hammer',
                                                 'Tungsten Breaker',
                                                 'Pneumatic Demolition Maul',
                                                 'Vibro-Sledge'],
                                   'spear': ['Vibro-Spear',
                                             'Thermal-Tipped Lance',
                                             'Composite Tactical Harpoon',
                                             'Smart-Linked Pike',
                                             'Laser-Point Javelin'],
                                   'polearm': ['Mono-Wire Glaive',
                                               'Kinetic Halberd',
                                               'High-Frequency Naginata',
                                               'Tactical Carbon Poleaxe',
                                               'Thermal Halberd'],
                                   'bow': ['Carbon-Weave Smart-Bow',
                                           'High-Draw Kinetic Bow',
                                           'Thermal-Arrow Recurve',
                                           'Laser-Targeted Compound Bow'],
                                   'crossbow': ['Mag-Pulse Crossbow',
                                                'Laser-Guided Bolt Caster',
                                                'Compact Tacti-Crossbow',
                                                'Flechette Crossbow',
                                                'Silent-Kill Crossbow'],
                                   'staff': ['Neuro-Hacker Data-Staff',
                                             'Shock-Discharge Stave',
                                             'Smart-Array Staff',
                                             'Signal-Interception Pike',
                                             'EMP Pulse Stave'],
                                   'wand': ['Cyberdeck Diagnostic Wand',
                                            'Signal-Jammer Baton',
                                            'Short-Range EMP Prod',
                                            'Subdermal Tuning Probe',
                                            'Neuro-Interface Stylus Wand'],
                                   'whip': ['Monomolecular Wire Whip',
                                            'High-Voltage Monocable',
                                            'Electro-Lash',
                                            'Thermal Segmented Whip',
                                            'Smart-Fiber Flail'],
                                   'cleaver': ['Cyber-Street Chopper',
                                               'Thermal Meat Cleaver',
                                               'Alloy Heavy Cleaver',
                                               'High-Frequency Bone-Saw',
                                               'Titanium Meat Cleaver'],
                                   'baton': ['Neural Shock-Baton',
                                             'Riot Suppression Prod',
                                             'EMP Stun-Truncheon',
                                             'Telescopic Steel Baton',
                                             'Mil-Spec Shock-Rod'],
                                   'bat': ['Titanium-Plated Baseball Bat',
                                           'Carbon-Reinforced Street Bat',
                                           'Shock-Studded Slugger',
                                           'Alloy Riot Bat',
                                           'High-Tension Bat'],
                                   'throwing': ['High-Frequency Shuriken',
                                                'Tungsten Throwing Knives',
                                                'Holo-Tracked Kunai',
                                                'Explosive Flechette Darts',
                                                'Ceramic Throwing Spikes'],
                                   'fist_weapon': ['Gorilla Knuckles',
                                                   'Titanium Knuckle-Dusters',
                                                   'Subdermal Punch-Rigs',
                                                   'Shock-Fist Gauntlets',
                                                   'Pneumatic Cestus'],
                                   'improvised': ['Exposed High-Voltage Cable',
                                                  'Shattered Holo-Glass',
                                                  'Lead Pipe',
                                                  'Heavy Welder Rig',
                                                  'Sharp Rebar Chunk'],
                                   'pistol': ['Mil-Spec Handgun',
                                              'Smart Pistol',
                                              'Polymer Heavy Pistol',
                                              'Tactical 9mm',
                                              'Silenced Assassin Sidearm',
                                              'Sub-Sonic Heavy Pistol'],
                                   'musket': ['Heavy Kinetic Anti-Material Carbine',
                                              'Single-Shot Rail-Musket',
                                              'Breach-Loaded Kinetic Lance',
                                              'High-Velocity Slag-Gun'],
                                   'revolver': ['Heavy Hand Cannon',
                                                'Mag-Pulse Six-Shooter',
                                                'Carbon-Frame Revolver',
                                                'High-Caliber Magnum',
                                                'Thermal-Cylinder Revolver'],
                                   'rifle': ['Smart Assault Rifle',
                                             'Sniper Mag-Rifle',
                                             'Kinetic Battle Rifle',
                                             'Bullpup Pulse Rifle',
                                             'High-Frequency DMR',
                                             'Stealth Recon Carbine'],
                                   'shotgun': ['Flechette Scattergun',
                                               'Smart Autoshotgun',
                                               'Mag-Pulse Trench Sweeper',
                                               'Tactical Combat Shotgun',
                                               'Double-Bore Street Sweeper'],
                                   'machinegun': ['Squad Automatic Weapon (SAW)',
                                                  'Heavy Microgun',
                                                  'Rotary Autocannon',
                                                  'Vehicle-Mount Chaingun',
                                                  'Smart Light Machinegun'],
                                   'explosive': ['EMP Grenade',
                                                 'Plasma Thermal Grenade',
                                                 'Micro-Missile Cluster',
                                                 'Concussion Sonic Bomb',
                                                 'Nanite Swarm Grenade'],
                                   'submachinegun': ['Smart Micro-SMG',
                                                     'Hyper-Coil PDW',
                                                     'Sub-Dermal Machine Pistol',
                                                     'Compact Tactical SMG',
                                                     'Burst-Fire Spray Pistol'],
                                   'railgun': ['Linear Rail-Driver',
                                               'Tungsten Hyper-Velocity Rifle',
                                               'Gauss Cannon',
                                               'Heavy Kinetic Rail-Sniper',
                                               'Coil-Accelerated Driver'],
                                   'flamethrower': ['Chemical Flame Projector',
                                                    'Thermal Plasma Burner',
                                                    'Napalm Sprayer',
                                                    'Compact Aerosol Torcher',
                                                    'White-Phosphorus Projector'],
                                   'fountain_pen': ['Corpo Titanium Fountain Pen',
                                                    'Encrypted Fiber Pen',
                                                    'Biometric Signature Stylus',
                                                    'Carbon-Weave Fountain Pen'],
                                   'mechanical_pencil': ['Carbon-Core Drafting Pencil',
                                                         'Micro-Lead Technical Stylus',
                                                         'Tungsten Precision Pencil',
                                                         'Polymer Drafter Pen'],
                                   'wooden_ruler': ['Polycarbonate Tactical Straightedge',
                                                    'Laser-Etched Metal Ruler',
                                                    'Fiberglass Metric Scale',
                                                    'Titanium Rule Bar'],
                                   'umbrella': ['Kevlar-Reinforced Umbrella',
                                                'Holo-Shield Compact Umbrella',
                                                'Carbon-Ribbed Defense Canopy',
                                                'Shock-Tipped Street Parasol'],
                                   'tennis_racket': ['Nanotube Carbon Racket',
                                                     'Shock-Absorbing Power Racket',
                                                     'Graphene Kinetic Racket',
                                                     'Tournament Aero Racket'],
                                   'smart_stylus': ['Haptic Interface Stylus',
                                                    'Neuro-Linked Data Stylus',
                                                    'Quantum Touch Marker',
                                                    'Cyberdeck Direct Stylus'],
                                   'acoustic_guitar': ['Electro-Acoustic Carbon Guitar',
                                                       'Synth-Laced Travel Guitar',
                                                       'Neon-Strung Acoustic',
                                                       'Resonator Composite Guitar'],
                                   'lacrosse_stick': ['Reinforced Riot Lacrosse Stick',
                                                      'Carbon-Polymer Shaft',
                                                      'Titanium-Pocket Game Stick',
                                                      'Tactical Mesh Crosse'],
                                   'camera': ['High-Resolution Cyber-Lens Camera',
                                              'Thermal Surveillance Cam',
                                              'Biometric Recon Imager',
                                              'Micro-Drone Lens Camera'],
                                   'sketchbook': ['OLED Digital Sketchpad',
                                                  'Flexible E-Ink Canvas',
                                                  'Holographic Drafting Folio',
                                                  'Encrypted Data Slate Pad']},
               'prefixes_t3': ['Street-Grade',
                               'Mil-Spec',
                               'Chrome',
                               'Tungsten',
                               'Carbon-Weave',
                               'Reinforced',
                               'Standard-Issue',
                               'Polymer',
                               'Recycled',
                               'Stock',
                               'Urban'],
               'prefixes_t2': ['Overclocked',
                               'Smart-Linked',
                               'Thermal-Chambered',
                               'Monomolecular',
                               'Neuro-Wired',
                               'Sub-Dermal',
                               'High-Frequency',
                               'Cryo-Cooled',
                               'Mag-Pulse',
                               'Laser-Honed',
                               'Cyber-Enhanced',
                               'Bionic'],
               'prefixes_t1': ['Arasaka Prototype',
                               'Kiroshi Masterwork',
                               'Black-ICE',
                               'Ghost-Protocol',
                               'Zero-Day',
                               'Militech Apex',
                               'Hyper-Threaded',
                               'Kang-Tao Singularity',
                               "Netwatch Enforcer's",
                               'Trauma-Team Apex'],
               'suffixes_t2': ['of the Phantom',
                               'of Recoil-Bypass',
                               'of Target-Lock',
                               'of the Mercenary',
                               'of the Street Runner',
                               'of Feedback',
                               'of Signal-Bleed',
                               'of High Voltage',
                               'of Quick-Hack'],
               'suffixes_t1': ['of Cyber-Dominance',
                               'of Neural Decapitation',
                               'of the High-Roller',
                               'of System Overload',
                               'of Total Wipe',
                               'of the Netrunner Sovereign',
                               'of Black Wall Incursion',
                               'of Absolute Override']},
 'nuclear_post_apocalypse': {'archetype_names': {'sword': ['Machete Blade',
                                                           'Lawnmower-Blade Sword',
                                                           'Welded Bumper Sword',
                                                           'Leaf-Spring Longblade',
                                                           'Highway-Sign Saber',
                                                           'Sharpened Scythe-Sword'],
                                                 'dagger': ['Scrap-Metal Shiv',
                                                            'Sharpened Bone Shank',
                                                            'Rusted Screwdriver Knife',
                                                            'Hacksaw-Blade Tanto',
                                                            'Ground File Dagger',
                                                            'Tire-Bead Spike'],
                                                 'greatsword': ['Highway Sign Greatsword',
                                                                'Welded I-Beam Slicer',
                                                                'Scrap-Monster Buster',
                                                                'Corrugated Sheet Claymore',
                                                                'Locomotive Leaf-Spring Slicer'],
                                                 'shortsword': ['Leaf-Spring Shortsword',
                                                                'Ground Tire-Iron Blade',
                                                                'Rusted Cutlass',
                                                                'Sharpened Trowel Blade',
                                                                'Rebar Shortblade'],
                                                 'katana': ['Scrap-Steel Katana',
                                                            'Rebar-Forged Blade',
                                                            'Sharpened Antenna',
                                                            'Automotive Spring Blade',
                                                            'Welded Rail-Steel Katana'],
                                                 'rapier': ['Sharpened Foil Antenna',
                                                            'Ground Raking Rod',
                                                            'Needle Rebar',
                                                            'Sharpened CB Antenna',
                                                            'Fence-Spike Foil'],
                                                 'axe': ['Fire Axe',
                                                         'Woodchopper Hatchet',
                                                         'Scrap-Metal Cleaving Axe',
                                                         'Welded Wheel-Hub Axe',
                                                         'Rusty Broadaxe',
                                                         'Roofing Hatchet'],
                                                 'mace': ['Spiked Pipe Flail',
                                                          'Cog-on-a-Chain',
                                                          'Tire-Rim Morningstar',
                                                          'Concrete Chunk Flail',
                                                          'Heavy Camshaft Mace'],
                                                 'warhammer': ['Engine-Block Sledge',
                                                               'Concrete Sledgehammer',
                                                               'Railroad Spike Maul',
                                                               'Heavy Axle Sledge',
                                                               'Steel I-Beam Mallet'],
                                                 'spear': ['Sharpened Rebar Spear',
                                                           'Bicycle-Frame Javelin',
                                                           'Pipe Harpoon',
                                                           'Scrap-Shear Lance',
                                                           'Stop-Sign Spike'],
                                                 'polearm': ['Stop-Sign Polearm',
                                                             'Scythe Blade on a Pipe',
                                                             'Pitchfork Lance',
                                                             'Rusty Hayfork Poleaxe',
                                                             'Saw-Blade Halberd'],
                                                 'bow': ['PVC Pipe Hunting Bow',
                                                         'Scrap-Wire Longbow',
                                                         'Recurve Cable Bow',
                                                         'Automotive Leaf-Spring Bow'],
                                                 'crossbow': ['Leaf-Spring Crossbow',
                                                              'Jury-Rigged Bolt Hurler',
                                                              'Scrap Wood Arbalest',
                                                              'Bicycle-Chain Crossbow'],
                                                 'staff': ['Glowing Rad-Totem',
                                                           'Mutant-Bone Stave',
                                                           'Lead-Weighted Rod',
                                                           'Rusted Conduit Pipe',
                                                           'Irradiated Antenna Staff'],
                                                 'wand': ['Geiger-Counter Probe',
                                                          'Glowing Uranium Rod',
                                                          'Twisted Wire Focus',
                                                          'Sparking Battery Probe',
                                                          'Lead-Cored Rod'],
                                                 'whip': ['Barbed-Wire Whip',
                                                          'Fan-Belt Lash',
                                                          'Chain Whip',
                                                          'Braided Copper Whip',
                                                          'Studded Hose Lash'],
                                                 'cleaver': ['Stop-Sign Cleaver',
                                                             'Rusted Meat Cleaver',
                                                             'Scrap-Plate Chopper',
                                                             'Sawmill Blade Cleaver',
                                                             'Heavy Bone Chopper'],
                                                 'baton': ['Rusted Lead Pipe',
                                                           'Reinforced Rebar Club',
                                                           'Security Nightstick',
                                                           'Broken Table Leg',
                                                           'Gas Pipe Baton'],
                                                 'bat': ['Barbed-Wire Baseball Bat',
                                                         'Nail-Studded Slugger',
                                                         'Tire-Rubber Wrapped Bat',
                                                         'Aluminum Scrap Bat',
                                                         'Spiked Cricket Bat'],
                                                 'throwing': ['Spiked Bottle-Caps',
                                                              'Sharpened Scrap Blades',
                                                              'Throwing Nails',
                                                              'Hacksaw Throwers',
                                                              'Ground Razor Coins'],
                                                 'fist_weapon': ['Spiked Scrap-Knuckles',
                                                                 'Bicycle-Chain Fist Wraps',
                                                                 'Lead-Weighted Gloves',
                                                                 'Rusted Rebar Knuckles',
                                                                 'Razor-Taped Gloves'],
                                                 'improvised': ['Broken Glass Bottle',
                                                                'Heavy Crowbar',
                                                                'Rusty Tire Iron',
                                                                'Rusted Garden Hoe',
                                                                'Concrete Chunk',
                                                                'Bent Axle Shaft'],
                                                 'pistol': ['Jury-Rigged Pipe Pistol',
                                                            'Welded Scrap-Pistol',
                                                            'Zip Gun',
                                                            'Blowback Pipe 9mm',
                                                            'Match-Head Handgun'],
                                                 'musket': ['Pipe-and-Plank Musket',
                                                            'Black-Powder Scrap Gun',
                                                            'Scavenger Hand Mortar',
                                                            'Bore-Punched Arquebus'],
                                                 'revolver': ['Wasteland Six-Shooter',
                                                              'Brahmin-Bone Revolver',
                                                              'Rusted .44 Handgun',
                                                              'Cylinder Pipe Revolver',
                                                              'Scrap Heavy Magnum'],
                                                 'rifle': ['Pipe Hunting Rifle',
                                                           'Handmade Sporter Carbine',
                                                           'Varmint Scav-Rifle',
                                                           'Welded Bolt-Action Rifle',
                                                           'Scavenger Assault Rifle'],
                                                 'shotgun': ['Sawed-Off Double-Barrel',
                                                             'Pipe Scattergun',
                                                             'Handmade Boomstick',
                                                             'Street Sweeper Pipe Gun',
                                                             'Rusted Break-Action 12g'],
                                                 'machinegun': ['Jury-Rigged Scrap Minigun',
                                                                'Chain-Fed Bastard Gun',
                                                                'Water-Cooled Pipe Machinegun',
                                                                'Welded Drum-Fed Auto-Rifle'],
                                                 'explosive': ['Nuka-Grenade',
                                                               'Molotov Cocktail',
                                                               'Tin-Can Shrapnel Bomb',
                                                               'Fertilizer Blast Pot',
                                                               'Nail Bomb'],
                                                 'submachinegun': ['Pipe Submachinegun',
                                                                   'Scrap Machine Pistol',
                                                                   'Welded Grease-Gun Clone',
                                                                   'Jury-Rigged Auto-Pipe'],
                                                 'railgun': ['Car-Battery Gauss Rifle',
                                                             'Capacitor Discharge Cannon',
                                                             'Scrap Capacitor Rail-Driver',
                                                             'Coil-Wrapped Copper Pipe Gun'],
                                                 'flamethrower': ['Propane-Tank Flamer',
                                                                  'Gasoline Torch Burner',
                                                                  'Pesticide Sprayer Flamegun',
                                                                  'Welder Chemical Burner'],
                                                 'fountain_pen': ['Refilled Syringe Pen',
                                                                  'Carved Bone Nib',
                                                                  'Rusted Dip Pen',
                                                                  'Sharpened Casing Scribe'],
                                                 'mechanical_pencil': ["Chewed Carpenter's Pencil",
                                                                       'Salvaged Lead Pencil',
                                                                       'Scrap Metal Leadholder',
                                                                       'Flattened Wire Scribe'],
                                                 'wooden_ruler': ['Splintered Yardstick',
                                                                  'Scrap Wood Straightedge',
                                                                  'Cracked Plastic Ruler',
                                                                  'Charred Board Rule'],
                                                 'umbrella': ['Tattered Plastic Umbrella',
                                                              'Duct-Taped Parasol',
                                                              'Rusty Wire Frame Canopy',
                                                              'Heavy Tarp Parasol'],
                                                 'tennis_racket': ['Stringless Tennis Racket',
                                                                   'Barbed-Wire Paddle',
                                                                   'Chicken-Wire Racket',
                                                                   'Plywood Bat'],
                                                 'smart_stylus': ['Dead Stylus Core',
                                                                  'Salvaged Touch Probe',
                                                                  'Twisted Wire Probe',
                                                                  'Burnt-Out Scribe Needle'],
                                                 'acoustic_guitar': ['Battered 4-String Acoustic',
                                                                     'Oil-Can Guitar',
                                                                     'Cigar-Box Resonator',
                                                                     'Rusted String Strummer'],
                                                 'lacrosse_stick': ['Chicken-Wire Crosse',
                                                                    'Scrap Pipe Net-Stick',
                                                                    'Bicycle-Rim Net Crosse',
                                                                    'Wire-Mesh Harvester'],
                                                 'camera': ['Scorched Instant Camera',
                                                            'Cracked-Lens Polaroid',
                                                            'Salvaged Surveillance Lens',
                                                            'Rusted Field Camera'],
                                                 'sketchbook': ['Charred Scavenger Journal',
                                                                'Cardboard Binder Notebook',
                                                                'Scrap-Paper Folio',
                                                                'Duct-Taped Wasteland Diary']},
                             'prefixes_t3': ['Scrap-Metal',
                                             'Rusty',
                                             'Spiked',
                                             'Jury-Rigged',
                                             'Makeshift',
                                             'Lead-Lined',
                                             'Weathered',
                                             'Soot-Covered',
                                             'Salvaged',
                                             'Duct-Taped',
                                             'Cobbled'],
                             'prefixes_t2': ['Rad-Hardened',
                                             'Bio-Toxic',
                                             'Reinforced-Steel',
                                             'Wasteland-Master',
                                             'Fuel-Injected',
                                             'Gamma-Tuned',
                                             'Spike-Studded',
                                             'Heavy-Bore',
                                             'Tire-Reinforced',
                                             'Barbed'],
                             'prefixes_t1': ['Doomsday',
                                             'Nuclear-Winter',
                                             'Alpha-Mutant',
                                             'Apex-Scavenger',
                                             'Titan-Forged',
                                             'Irradiated',
                                             'God-Corpse',
                                             'Megaton',
                                             "Fallout Sovereign's"],
                             'suffixes_t2': ['of the Scavenger',
                                             'of the Raider',
                                             'of Rust & Ruin',
                                             'of the Wasteland',
                                             'of the Fallout Shelter',
                                             'of Shrapnel',
                                             'of Highway Blood',
                                             'of Bunker Grit'],
                             'suffixes_t1': ['of Total Extinction',
                                             'of the Apocalypse Sovereign',
                                             'of the Radioactive Storm',
                                             'of Endless Ruin',
                                             'of the Atomic Crater',
                                             'of Megaton Annihilation']},
 'sci_fi': {'archetype_names': {'sword': ['Hard-Light Saber',
                                          'Energy Blade',
                                          'Plasma Cutlass',
                                          'Phase-Shifted Saber',
                                          'Thermal Monoblade',
                                          'Neutron Broadsword'],
                                'dagger': ['Laser Scalpel',
                                           'Phase-Dagger',
                                           'Plasma Shiv',
                                           'Thermal Vibro-Knife',
                                           'Quantum Needler',
                                           'Hard-Light Dirk'],
                                'greatsword': ['Hard-Light Claymore',
                                               'Graviton Greatsword',
                                               'Phase-Shifted Zweihander',
                                               'Plasma Buster Sword',
                                               'Hyper-Kinetic Zweihander'],
                                'shortsword': ['Plasma Short-Blade',
                                               'Light-Alloy Gladius',
                                               'Ion Edge',
                                               'Hard-Light Shortsword',
                                               'Photon Gladius'],
                                'katana': ['Hard-Light Katana',
                                           'Tachyon-Forged Blade',
                                           'Plasma Nodachi',
                                           'Hyper-Coil Katana',
                                           'Phase-Shifted Katana'],
                                'rapier': ['Needle-Laser Foil',
                                           'Phase-Estoc',
                                           'Ion Rapier',
                                           'Hard-Light Duelling Blade',
                                           'Quantum Needle Rapier'],
                                'axe': ['Plasma Battleaxe',
                                        'Graviton Chopper',
                                        'Disruption Hatchet',
                                        'Thermal Greataxe',
                                        'Ion Cleaving Axe'],
                                'mace': ['Concussion War-Mace',
                                         'Pulsar Morningstar',
                                         'Graviton Bludgeon',
                                         'Singularity Flail',
                                         'Phase-Impact Mace'],
                                'warhammer': ['Kinetic Impact Maul',
                                              'Graviton Sledge',
                                              'Phase-Crusher',
                                              'Disruption Hammer',
                                              'Sub-Atomic Breaker'],
                                'spear': ['Plasma Lance', 'Ion Harpoon', 'Vibro-Spear', 'Photon Javelin', 'Phase Pike'],
                                'polearm': ['Force Halberd',
                                            'Vibro-Glaive',
                                            'Phase-Partisan',
                                            'Plasma Poleaxe',
                                            'Graviton Billhook'],
                                'bow': ['Hard-Light Compound Bow',
                                        'Plasma-String Bow',
                                        'Tachyon Arrow Launcher',
                                        'Energy Recurve'],
                                'crossbow': ['Energy Bolt Projector',
                                             'Tachyon Dart Caster',
                                             'Photon Crossbow',
                                             'Graviton Flechette Launcher',
                                             'Phase Arbalest'],
                                'staff': ['Psionic Channeling Staff',
                                          'Quantum Resonance Stave',
                                          'Singularity Staff',
                                          'Ion Conduit Staff',
                                          'Dark-Energy Focus Stave'],
                                'wand': ['Focusing Wand',
                                         'Emitter Rod',
                                         'Neural Tuning Wand',
                                         'Laser Pointer Wand',
                                         'Psionic Focusing Rod'],
                                'whip': ['Plasma Lash',
                                         'Hard-Light Filament Whip',
                                         'Disruption Whip',
                                         'Laser-Braid Whip',
                                         'Graviton Tether Whip'],
                                'cleaver': ['Disruption Cleaver',
                                            'Plasma Meat-Slicer',
                                            'Molecular Axe',
                                            'Sub-Atomic Cleaver',
                                            'Thermal Heavy Blade'],
                                'baton': ['Omni-Tool Stun Baton',
                                          'Concussion Rod',
                                          'Ion Suppression Prod',
                                          'Hard-Light Truncheon',
                                          'Phase-Stun Baton'],
                                'bat': ['Reinforced Carbon Club',
                                        'Shock-Discharge Bat',
                                        'Graviton Impact Bat',
                                        'Kinetic Ballistic Bat'],
                                'throwing': ['Plasma Darts',
                                             'Photon Chakrams',
                                             'Quantum Shuriken',
                                             'Thermal Flechettes',
                                             'Energy Throwing Needles'],
                                'fist_weapon': ['Power-Gauntlets',
                                                'Force-Knuckles',
                                                'Graviton Impact Fist',
                                                'Plasma-Charged Cestus',
                                                'Nanite Brawler Wraps'],
                                'improvised': ['Hydro-Spanner',
                                               'Plasma Torch',
                                               'Laser Welder',
                                               'Magnetic Inductor',
                                               'Coolant Vent Pipe'],
                                'pistol': ['Ion Blaster',
                                           'Plasma Pistol',
                                           'Laser Sidearm',
                                           'Phaser Pistol',
                                           'Quantum Arc Pistol',
                                           'Disruptor Handgun'],
                                'musket': ['High-Energy Particle Rifle',
                                           'Single-Discharge Beam Lance',
                                           'Heavy Beam Arquebus',
                                           'Focused Photon Rifle'],
                                'revolver': ['Heavy Blaster Revolver',
                                             'Plasma Six-Shooter',
                                             'Pulsar Hand Cannon',
                                             'Singularity Revolver',
                                             'Magnetic Mag-Wheel'],
                                'rifle': ['Particle Beam Rifle',
                                          'Pulse Carbine',
                                          'Tachyon Long-Rifle',
                                          'Plasma Rifle',
                                          'Hyper-Coil Battle Rifle',
                                          'Disruptor Sniper'],
                                'shotgun': ['Concussion Scatter-Projector',
                                            'Plasma Spreader',
                                            'Ion Blast-Gun',
                                            'Graviton Trench Gun',
                                            'Wide-Beam Shotgun'],
                                'machinegun': ['Rotary Plasma Autocannon',
                                               'Heavy Pulse Repeater',
                                               'Singularity Minigun',
                                               'Tachyon Gatling Cannon',
                                               'Beam Chaingun'],
                                'explosive': ['Antimatter Grenade',
                                              'Singularity Bomb',
                                              'Quantum Concussion Charge',
                                              'Plasma Cluster Bomb',
                                              'Graviton Imploder'],
                                'submachinegun': ['Pulse SMG',
                                                  'Compact Laser Carbine',
                                                  'Micro-Plasma PDW',
                                                  'Tachyon Spray Gun',
                                                  'Ion Machine Pistol'],
                                'railgun': ['Orbital-Grade Gauss Rifle',
                                            'Magnetic Particle Accelerator',
                                            'Hyper-Velocity Rail-Driver',
                                            'Tachyon Singularity Cannon'],
                                'flamethrower': ['Plasma Projector',
                                                 'Fusion Torch Thrower',
                                                 'Solar Flare Lance',
                                                 'Thermal Plasma Sprayer',
                                                 'Molecular Incinerator'],
                                'fountain_pen': ['Zero-G Pressurized Pen',
                                                 'Nano-Ink Stylus',
                                                 'Molecular Scribe Pen',
                                                 'Quantum Memory Pen'],
                                'mechanical_pencil': ['Tungsten-Core Precision Pencil',
                                                      'Quantum Drafting Marker',
                                                      'Carbon-Micro Lead Pencil',
                                                      'Sub-Atomic Drafter'],
                                'wooden_ruler': ['Synthetic Lattice Straightedge',
                                                 'Optic Measurement Rule',
                                                 'Laser-Calibration Bar',
                                                 'Holo-Metric Gauge'],
                                'umbrella': ['Forcefield Personal Canopy',
                                             'Repulsor Umbrella',
                                             'Plasma-Shield Parasol',
                                             'Deflector Rain Canopy'],
                                'tennis_racket': ['Graviton Kinetic Racket',
                                                  'Magnetic Net Racket',
                                                  'Tachyon Strung Paddle',
                                                  'Hard-Light Kinetic Racket'],
                                'smart_stylus': ['Holoscreen Neural Stylus',
                                                 'Sub-Atomic Interaction Pen',
                                                 'Quantum Entangled Stylus',
                                                 'Haptic Light Wand'],
                                'acoustic_guitar': ['Resonant Carbon-Fiber Guitar',
                                                    'Zero-G Acoustic Instrument',
                                                    'Harmonic Lattice Guitar',
                                                    'Photon-Acoustic Cittern'],
                                'lacrosse_stick': ['Kinetic Kinetic Crosse',
                                                   'Vibration-Damped Sport Shaft',
                                                   'Magnetic Crosse Net',
                                                   'Anti-Grav Lacrosse Stick'],
                                'camera': ['Holographic Quantum Imager',
                                           'Multi-Spectrum Orbital Scanner',
                                           'Sub-Light Phase Camera',
                                           'Gravitational Lens Imager'],
                                'sketchbook': ['Holo-Projection Sketchbook',
                                               'Memory-Alloy Drawing Slate',
                                               'Digital Spatial Canvas',
                                               'Quantum Data Folio']},
            'prefixes_t3': ['Titanium',
                            'Standard-Issue',
                            'Composite',
                            'Field',
                            'Carbon-Alloy',
                            'Ceramic',
                            'Alloy',
                            'Spec-Ops',
                            'Service'],
            'prefixes_t2': ['Overcharged',
                            'Plasma-Infused',
                            'Hyper-Coil',
                            'Nanite-Lined',
                            'Cryo-Cooled',
                            'Quantum-Phase',
                            'Graviton',
                            'Ion-Charged',
                            'Photon-Focus',
                            'Tachyon-Pulsed'],
            'prefixes_t1': ['Supernova',
                            'Antimatter',
                            'Dark-Energy',
                            'Singularity',
                            'Omni-Core',
                            'Chrono-Phase',
                            'Tachyon',
                            "Orbital Sovereign's",
                            'Event-Horizon',
                            'Cosmic-Void'],
            'suffixes_t2': ['of Havoc',
                            'of Overdrive',
                            'of the Vanguard',
                            'of Phase-Shift',
                            'of the Sentinel',
                            'of Target Vector',
                            'of Acceleration',
                            'of Coherence'],
            'suffixes_t1': ['of the Dreadnought',
                            'of Absolute Zero',
                            'of Stellar Annihilation',
                            'of the Singularity Core',
                            'of Orbital Ruin',
                            'of the Galactic Sovereign',
                            'of Starfall']},
 'dark_fantasy': {'archetype_names': {'sword': ['Grave-Knight Arming Sword',
                                                'Bleeding Executioner Blade',
                                                'Cursed Flamberge',
                                                'Ashen Bastard Sword',
                                                'Charnel Longsword',
                                                'Withered Falchion'],
                                      'dagger': ['Sacrificial Kris',
                                                 'Blood-Stained Misericorde',
                                                 'Corpse-Stitcher Bodkin',
                                                 'Soul-Drinking Stiletto',
                                                 'Ritual Flensing Knife',
                                                 'Black-Iron Dirk'],
                                      'greatsword': ['Catacomb Tomb-Cutter',
                                                     'Abyssal Greatsword',
                                                     'Bone-Laced Claymore',
                                                     'Grave-Lord Zweihander',
                                                     "Executioner's Guillo-Blade"],
                                      'shortsword': ['Black-Iron Shortsword',
                                                     'Graveyard Seax',
                                                     'Charnel Gladius',
                                                     'Corrupted Cutlass',
                                                     'Sepulcher Shortblade'],
                                      'katana': ['Blood-Drinker Katana',
                                                 'Cursed Shadow-Blade',
                                                 'Pale-Iron Nodachi',
                                                 'Hollow-Soul Katana',
                                                 'Ashen Wakizashi'],
                                      'rapier': ["Silvered Martyr's Rapier",
                                                 'Tomb-Piercing Estoc',
                                                 'Needle of Torment',
                                                 'Pale Duelling Foil',
                                                 'Bleeding Colichemarde'],
                                      'axe': ["Executioner's Greataxe",
                                              'Blood-Stained Hatchet',
                                              'Crypt-Hewing Axe',
                                              'Skull-Cleaver',
                                              'Blight-Hewn Battleaxe'],
                                      'mace': ['Spiked Catacomb Mace',
                                               'Bone-Studded Club',
                                               'Blackened Morningstar',
                                               'Gargoyle-Head Warmace',
                                               'Tomb-Keeper Flail'],
                                      'warhammer': ["Grave-Digger's Sledge",
                                                    'Ossuary Crushing Maul',
                                                    'Doom-Hammer',
                                                    'Black-Iron War Hammer',
                                                    'Sin-Crusher'],
                                      'spear': ['Impaling Spike',
                                                "Martyr's Spear",
                                                'Grave-Warden Pike',
                                                'Blood-Tipped Javelin',
                                                'Crucifix Spear'],
                                      'polearm': ["Reaper's War-Scythe",
                                                  "Crypt-Keeper's Poleaxe",
                                                  'Blighted Halberd',
                                                  'Soul-Harvester Glaive',
                                                  'Ossuary Billhook'],
                                      'bow': ['Yew Death-Bow',
                                              'Bone-Carved Recurve Bow',
                                              'Hollow-Rib Longbow',
                                              'Shadow-Strung Flatbow'],
                                      'crossbow': ['Black-Iron Arbalest',
                                                   "Torturer's Heavy Crossbow",
                                                   'Grave-Warden Siege Crossbow',
                                                   'Silver-Quarreled Cranequin'],
                                      'staff': ['Marrow-Bone Crook',
                                                'Ossuary Channeling Stave',
                                                'Blighted Ash-Staff',
                                                'Skull-Topped Witch Staff',
                                                "Grim Reaper's Crook"],
                                      'wand': ['Yew Necro-Wand',
                                               'Bone-Carved Hex-Stick',
                                               'Bloodstone Needle',
                                               'Marrow-Cored Wand',
                                               'Witch-Ash Rod'],
                                      'whip': ['Scourge of Penance',
                                               'Barbed Flail-Whip',
                                               'Blood-Braided Cat',
                                               'Thorned Flesh-Lash',
                                               'Sin-Torn Whip'],
                                      'cleaver': ["Torturer's Cleaver",
                                                  'Charnel Chopper',
                                                  'Corpse-Dismemberer',
                                                  "Grave-Butcher's Meat Cleaver",
                                                  'Bone-Splitting Cleaver'],
                                      'baton': ['Grave-Warden Truncheon',
                                                'Black-Iron Rod',
                                                "Tormentor's Cudgel",
                                                "Shackler's Heavy Baton"],
                                      'bat': ["Executioner's Club",
                                              'Spiked Bludgeon',
                                              'Gargoyle-Bone Bat',
                                              'Coffin-Plank Club'],
                                      'throwing': ['Silvered Sacrificial Knives',
                                                   'Bone Darts',
                                                   'Blood-Vial Grenades',
                                                   'Corpse-Iron Spikes',
                                                   'Blackened Chakrams'],
                                      'fist_weapon': ['Iron-Spiked Cestus',
                                                      'Grave-Knight Gauntlets',
                                                      'Claws of Torment',
                                                      'Bone-Spurred Knuckles',
                                                      'Ghoul Claws'],
                                      'improvised': ['Heavy Candelabra',
                                                     'Tombstone Shard',
                                                     'Rusty Grave Shovel',
                                                     'Coffin Crowbar',
                                                     'Iron Portcullis Spike',
                                                     'Charnel Hook'],
                                      'pistol': ['Silvered Flintlock Pistol',
                                                 "Grave-Hunter's Handgun",
                                                 'Witch-Brand Pepperbox',
                                                 "Inquisitor's Hand-Mortar"],
                                      'musket': ["Inquisitor's Silver-Bore Musket",
                                                 'Grave-Watcher Rifle',
                                                 "Witch-Hunter's Matchlock",
                                                 'Black-Powder Caliver'],
                                      'revolver': ['Six-Shot Blood Revolver',
                                                   'Silvered Wheel-Lock Handgun',
                                                   "Inquisitor's Pepperbox",
                                                   'Grave-Warden Wheelgun'],
                                      'rifle': ["Inquisitor's Long-Rifle",
                                                "Witch-Hunter's Stalking Rifle",
                                                'Blight-Chambered Rifle',
                                                'Silver-Grooved Jaeger'],
                                      'shotgun': ['Grave-Bore Blunderbuss',
                                                  'Silver-Loaded Coach Gun',
                                                  "Inquisitor's Scattergun",
                                                  'Corpse-Dust Blunderbuss'],
                                      'machinegun': ['Hex-Forged Volley Gun',
                                                     'Repeating Corpse-Belcher',
                                                     "Inquisitor's Organ Gun",
                                                     'Black-Powder Volley Battery'],
                                      'explosive': ['Blighted Alchemical Flask',
                                                    'Grave-Ash Fire Pot',
                                                    'Cursed Brimstone Urn',
                                                    'Blood-Vapor Grenade'],
                                      'submachinegun': ['Silver-Flechette Dart Launcher',
                                                        'Repeating Crypt-Crossbow',
                                                        'Multi-Quarrel Hand Engine',
                                                        "Witch-Hunter's Fast Repeater"],
                                      'railgun': ['Abyssal Hex-Ballista',
                                                  'Void-Spike Launcher',
                                                  'Grave-Tether Siege Spiker',
                                                  'Occult Accelerator Ballista'],
                                      'flamethrower': ['Corpse-Pyre Burner',
                                                       'Brimstone Projector',
                                                       'Black-Flame Siphon',
                                                       'Hell-Pitch Sprayer'],
                                      'fountain_pen': ['Raven-Quill Dipping Pen',
                                                       'Bone Inscription Pen',
                                                       'Dried-Blood Scribe',
                                                       'Obsidian Dipping Stylus'],
                                      'mechanical_pencil': ['Lead-Cored Bone Stylus',
                                                            'Grave-Marker Pencil',
                                                            'Blackened Silverpoint',
                                                            'Crypt Scribe Lead'],
                                      'wooden_ruler': ['Coffin-Wood Straightedge',
                                                       'Catacomb Ruler',
                                                       'Tombstone Measuring Rod',
                                                       'Gallows-Wood Rule'],
                                      'umbrella': ['Mourning Lace Parasol',
                                                   'Black Shroud Umbrella',
                                                   'Funeral Silk Parasol',
                                                   'Torn Raven-Feather Canopy'],
                                      'tennis_racket': ['Torture-Frame Racket',
                                                        'Strung Sinew Paddle',
                                                        'Grave-Bone Racket',
                                                        'Ashen Court Paddle'],
                                      'smart_stylus': ['Bloodstone Ritual Stylus',
                                                       'Hex-Tuned Scribe',
                                                       'Cursed Bone Stylus',
                                                       'Occult Sigil Scribe'],
                                      'acoustic_guitar': ['Dark-Stained Funeral Lute',
                                                          'Grave-Hymn Acoustic Guitar',
                                                          'Bleeding String Cittern',
                                                          "Mourner's Acoustic Gittern"],
                                      'lacrosse_stick': ['Bone-Hooped Net Stick',
                                                         "Executioner's Reach Stick",
                                                         'Ossuary Net Staff',
                                                         'Crypt Reach Stick'],
                                      'camera': ['Spirit-Trap Scrying Box',
                                                 'Shadow-Plate Camera',
                                                 'Catacomb Daguerreotype',
                                                 'Occult Soul-Capture Box'],
                                      'sketchbook': ['Flesh-Bound Bestiary',
                                                     'Necromantic Grimoire',
                                                     'Ashen Journal',
                                                     'Sepulcher Sketchbook']},
                  'prefixes_t3': ['Weathered',
                                  'Blood-Stained',
                                  'Grim',
                                  'Jagged',
                                  'Ashen',
                                  'Roughspun',
                                  'Grave-Dug',
                                  'Charred',
                                  'Tarnished',
                                  'Blighted'],
                  'prefixes_t2': ['Hex-Forged',
                                  'Cursed',
                                  'Grave-Tainted',
                                  'Sanguine',
                                  'Blight-Edged',
                                  'Bone-Carved',
                                  'Shadow-Veiled',
                                  'Misericorde',
                                  'Tormented',
                                  'Soul-Drinking',
                                  'Catacomb'],
                  'prefixes_t1': ['Eldritch',
                                  'Abyssal-Vein',
                                  "Death-Lord's",
                                  "God-Slayer's",
                                  'Cataclysmic',
                                  'Blood-Pact',
                                  'Marrow-Forged',
                                  'Sepulchral',
                                  "Void-Gargoyle's",
                                  "Nether-Demon's"],
                  'suffixes_t2': ['of Torment',
                                  'of the Grave',
                                  'of the Pale Moon',
                                  'of Weeping Shadow',
                                  'of the Hex-Binder',
                                  'of Bloodletting',
                                  'of Carrion',
                                  'of the Martyr'],
                  'suffixes_t1': ['of Eternal Damnation',
                                  'of the Abyssal Void',
                                  'of Endless Agony',
                                  'of the Desolate Throne',
                                  'of Black Plague',
                                  'of the Withered Soul']},
 'high_school': {'archetype_names': {'fountain_pen': ['Classic Fountain Pen',
                                                      'Gold-Nib Ink Pen',
                                                      'Calligraphy Fountain Pen',
                                                      'Vintage Lacquered Pen',
                                                      'Executive Resin Pen',
                                                      'Student Dip Pen'],
                                     'mechanical_pencil': ['Drafting Pencil',
                                                           'High-Precision Mechanical Pencil',
                                                           'Student Pencil',
                                                           'Metal-Knurled Leadholder',
                                                           'Rotary Retractable Pencil',
                                                           'Fine-Line 0.3mm Pencil'],
                                     'wooden_ruler': ['Hardwood Straightedge',
                                                      'Classroom Bamboo Ruler',
                                                      'Drafting Ruler',
                                                      'Beveled Maple Yardstick',
                                                      'Varnished Millimeter Scale',
                                                      'Chalkboard Meter Stick'],
                                     'umbrella': ['Vinyl Clear Umbrella',
                                                  'Foldable Compact Umbrella',
                                                  'Plaid Travel Umbrella',
                                                  'Reinforced Storm Parasol',
                                                  'Pastel Canvas Umbrella',
                                                  'Monogrammed Golf Umbrella'],
                                     'tennis_racket': ['Graphite Tennis Racket',
                                                       'Varsity Tournament Racket',
                                                       'Alloy Tennis Racket',
                                                       'Carbon Pro-Tour Racket',
                                                       'Vintage Wooden Tennis Racket',
                                                       'Aero-Dynamic Badminton Racket'],
                                     'smart_stylus': ['Digital Tablet Stylus',
                                                      'Pressure-Sensitive Smart Pen',
                                                      'Rechargeable Stylus',
                                                      'Magnetic Tablet Pencil',
                                                      'Precision Drawing Pen',
                                                      'Multi-Tip Digital Stylus'],
                                     'acoustic_guitar': ['Spruce Acoustic Guitar',
                                                         'Vintage Classical Guitar',
                                                         'Campfire Acoustic',
                                                         'Dreadnought Flat-Top',
                                                         'Sunburst Folk Guitar',
                                                         'Nylon-String Parlor Guitar'],
                                     'lacrosse_stick': ['Varsity Lacrosse Stick',
                                                        'Carbon Lacrosse Shaft',
                                                        'Mesh-Pocket Attack Crosse',
                                                        'Defensive Titanium Shaft',
                                                        'Tournament Stick'],
                                     'camera': ['DSLR Photography Camera',
                                                'Vintage Film Camera',
                                                'Mirrorless Street Camera',
                                                'Rangefinder 35mm Camera',
                                                'Instant Film Polaroid',
                                                'Compact Street Shooter'],
                                     'sketchbook': ['Hardcover Art Sketchbook',
                                                    'Spiral Watercolor Pad',
                                                    'Pocket Sketch Pad',
                                                    'Toned-Tan Visual Journal',
                                                    'Heavyweight Mixed Media Pad',
                                                    'Moleskine Notebook'],
                                     'bat': ['Varsity Aluminum Baseball Bat',
                                             'Wooden Softball Bat',
                                             'Maple Wood Fungo Bat',
                                             'Composite Slugger Bat',
                                             'Rubberized T-Ball Bat'],
                                     'baton': ['Track & Field Relay Baton',
                                               'Marching Band Baton',
                                               'Cheerleading Twirling Baton',
                                               'Drum Major Mace Baton',
                                               'Anodized Aluminum Relay Rod'],
                                     'sword': ['Kendo Shinai',
                                               'Fencing Foil',
                                               'Stage Prop Broadsword',
                                               'Foam Sparring Sword',
                                               'Cosplay Foam Katana',
                                               'Drama Club Rapier'],
                                     'katana': ['Bamboo Shinai',
                                                'Wooden Bokken',
                                                'Red Oak Training Katana',
                                                'Rubber Sparring Tanto',
                                                'Suburito Heavy Practice Sword'],
                                     'rapier': ['Fencing Practice Epee',
                                                'Stage Prop Foil',
                                                'Electric Fencing Sabre',
                                                'Blunted Practice Foil',
                                                'Drama Club Duelling Sword'],
                                     'bow': ['Archery Club Recurve Bow',
                                             'Practice Target Bow',
                                             'Takedown Fiberglass Bow',
                                             "Beginner's Target Longbow"],
                                     'fist_weapon': ['Boxing Handwraps',
                                                     'Karate Sparring Mitts',
                                                     'Padded Taekwondo Gloves',
                                                     'MMA Training Gloves',
                                                     'Muay Thai Elastic Wraps'],
                                     'improvised': ['Rolled-Up Textbook',
                                                    'Gym Class Whistle',
                                                    'Metal Thermos',
                                                    'Stainless Water Bottle',
                                                    'Heavy Chemistry Encyclopedia',
                                                    'Stapler Mallet',
                                                    'Chalkboard Eraser']},
                 'prefixes_t3': ['Standard',
                                 'Student',
                                 'Classroom',
                                 'Campus',
                                 'Clean',
                                 'Everyday',
                                 'Casual',
                                 'Practical',
                                 'Handy',
                                 'Club-Issue'],
                 'prefixes_t2': ['Tailored',
                                 'Designer',
                                 'Honors',
                                 'Varsity',
                                 'Vintage',
                                 'Preppy',
                                 'Trendy',
                                 'Customized',
                                 'Artistic',
                                 'Top-Ranked',
                                 'Disciplinary'],
                 'prefixes_t1': ["Student Council President's",
                                 "Valedictorian's",
                                 "Festival Champion's",
                                 'Custom-Tailored',
                                 'Prizewinning',
                                 "Campus Legend's",
                                 "Grandmaster's",
                                 'Hall of Fame'],
                 'suffixes_t2': ['of the Honor Roll',
                                 'of Youth',
                                 'of the Study Group',
                                 'of Style',
                                 'of Friendship',
                                 'of Victory',
                                 'of Teamwork',
                                 'of Campus Spirit'],
                 'suffixes_t1': ['of Everlasting Memories',
                                 'of the Grand Festival',
                                 'of Pure Romance',
                                 'of the Campus Legend',
                                 'of the Championship',
                                 'of Golden Graduation']},
 'slice_of_life': {'archetype_names': {'fountain_pen': ['Executive Rollerball Pen',
                                                        'Journalist Brass Fountain Pen',
                                                        'Custom Studio Stylus Pen'],
                                       'wooden_ruler': ['Architect Aluminum Scale',
                                                        'Drafting Studio Straightedge',
                                                        'Tailor Hardwood Yardstick'],
                                       'tennis_racket': ['Carbon-Fiber Squash Racket',
                                                         'Community Club Tennis Racket',
                                                         'Heavyweight Badminton Racket'],
                                       'mechanical_pencil': ['Drafting Lead Holder',
                                                             'Precision Metal Pencil',
                                                             'Studio Sketching Pencil'],
                                       'umbrella': ['Heavy Steel Umbrella',
                                                    'Windproof Doorman Umbrella',
                                                    'Fiberglass Storm Umbrella'],
                                       'smart_stylus': ['Creative Loft Tablet Stylus',
                                                        'Digital Retouching Pen',
                                                        'Bluetooth Presenter Wand'],
                                       'acoustic_guitar': ['Busker Dreadnought Guitar',
                                                           'Hardshell Guitar Case',
                                                           'Live-House Electric Bass'],
                                       'lacrosse_stick': ['Street Hockey Stick',
                                                          'Weighted Billiard Cue',
                                                          'Two-Piece Pool Cue'],
                                       'sketchbook': ['Leather-Bound Case File',
                                                      'Hardcover Photo Portfolio',
                                                      'Heavy Coffee-Table Artbook'],
                                       'camera': ['Heavy Camera Monopod',
                                                  'Stabilized Vlog Gimbal Rig',
                                                  'Vintage 35mm Rangefinder'],
                                       'bat': ['Aluminum Baseball Bat',
                                               'Weighted Billiard Cue',
                                               'Skateboard with Steel Trucks',
                                               'Hardshell Guitar Case'],
                                       'baton': ['Collapsible Security Baton',
                                                 'Hardened Steel U-Lock',
                                                 'High-Voltage Stun Flashlight',
                                                 'Reinforced Leather Briefcase'],
                                       'fist_weapon': ['Taped Boxing Wraps',
                                                       'Weighted Sparring Mitts',
                                                       'Padded Knuckle Cycling Gloves',
                                                       'Street-Brawler Brass Knuckles'],
                                       'warhammer': ['Heavy Cast-Iron Skillet',
                                                     'Auto-Shop Torque Wrench',
                                                     'Harbor Pier Crowbar'],
                                       'mace': ['Hardened Steel U-Lock',
                                                'Bartender Stainless Cocktail Shaker',
                                                'Heavy Espresso Tamper'],
                                       'dagger': ['Box-Cutter Utility Knife',
                                                  'Chef Pairing Knife',
                                                  'Folding Pocket Multi-Tool'],
                                       'sword': ['Heavy Steel Umbrella',
                                                 'Antique Pawn-Shop Cane Sword',
                                                 'Stage-Prop Display Katana'],
                                       'pistol': ['High-Voltage Stun Flashlight',
                                                  'Pressurized Pepper-Gel Projector',
                                                  'Compact Flare Launcher'],
                                       'staff': ['Heavy Camera Monopod',
                                                 'Weighted Billiard Cue',
                                                 'Brushed-Steel Mic Stand'],
                                       'improvised': ['Reinforced Leather Briefcase',
                                                      'Heavy Cast-Iron Skillet',
                                                      'Stainless Steel Thermos',
                                                      'Hardbound Evidence Portfolio']},
                   'prefixes_t3': ['Everyday',
                                   'Downtown',
                                   'Street-Smart',
                                   'Neighborhood',
                                   'Practical',
                                   'Courier-Grade',
                                   'Late-Shift',
                                   'Casual',
                                   'Sturdy',
                                   'Vintage'],
                   'prefixes_t2': ['Artisanal',
                                   'Custom-Built',
                                   'Bespoke',
                                   'Heavyweight',
                                   'Nightlife',
                                   'Studio-Grade',
                                   'Pro-Spec',
                                   'Reinforced',
                                   'Designer',
                                   'Back-Alley'],
                   'prefixes_t1': ["District Legend's",
                                   "Undefeated Champion's",
                                   'Master-Crafted',
                                   'Limited-Edition',
                                   "Headline Maker's",
                                   "King of the Arcade's"],
                   'suffixes_t2': ['of the Night Shift',
                                   'of Street Cred',
                                   'of the Shopping Arcade',
                                   'of the Regular',
                                   'of the Back Alley',
                                   'of the Hustle'],
                   'suffixes_t1': ['of the City Legend',
                                   'of Midnight Encore',
                                   'of Unbroken Grit',
                                   'of the Downtown Crown',
                                   'of the Main Stage']}}


def normalize_weapon_scenario(scenario: str) -> str:
    """Normalizes scenario string to canonical weapon affix key."""
    scen = str(scenario or "fantasy").lower().strip()
    if any(w in scen for w in ("steampunk", "clockwork", "victorian", "aether", "boiler")):
        return "steampunk"
    if any(w in scen for w in ("cyberpunk", "cyber", "hacker", "techie", "netrunner")):
        return "cyberpunk"
    if any(w in scen for w in ("apocalypse", "apocalyptic", "wasteland", "fallout", "rad", "nuclear", "postapoc")):
        return "nuclear_post_apocalypse"
    if any(w in scen for w in ("sci_fi", "scifi", "space", "future", "marine", "star")):
        return "sci_fi"
    if any(w in scen for w in ("dark_fantasy", "grim", "gothic", "eldritch", "curse", "blood", "horror", "grave")):
        return "dark_fantasy"
    if any(w in scen for w in ("slice_of_life", "slice", "cozy", "cafe")):
        return "slice_of_life"
    if any(w in scen for w in ("school", "drama", "modern", "academy", "non_combat")):
        return "high_school"
    return "fantasy"

def roll_tier() -> int:
    r = random.random()
    if r < 0.05: return 1
    if r < 0.30: return 2
    return 3

def _compile_wb_pattern(keywords: tuple[str, ...] | list[str]) -> re.Pattern[str]:
    """Compile a case-insensitive word-boundary regex for keyword matching."""
    ordered = sorted({str(k).strip().lower() for k in keywords if str(k).strip()}, key=len, reverse=True)
    return re.compile(r"\b(?:" + "|".join(re.escape(k) for k in ordered) + r")\b", re.IGNORECASE)


_ARCHETYPE_KEYWORD_CHECKS: list[tuple[re.Pattern[str], str]] = [
    (_compile_wb_pattern(["bayoneted musket", "flintlock musket", "rifle-musket", "musket", "muskets", "arquebus", "matchlock"]), "musket"),
    (_compile_wb_pattern(["greatsword", "greatswords", "great sword", "claymore", "claymores", "zweihander", "zweihänder", "montante", "flamberge", "kriegsmesser", "buster sword", "executioner's blade", "ultra greatsword"]), "greatsword"),
    (_compile_wb_pattern(["arming sword", "arming swords", "knightly blade", "side sword", "ritter sword"]), "arming_sword"),
    (_compile_wb_pattern(["bastard sword", "bastard swords", "hand-and-a-half sword", "hand and a half sword"]), "bastard_sword"),
    (_compile_wb_pattern(["longsword", "longswords", "long sword", "langschwert"]), "longsword"),
    (_compile_wb_pattern(["machete", "machetes", "shortsword", "shortswords", "short sword", "shortblade", "short blade", "gladius", "cutlass", "seax", "spatha", "kopis", "kukri"]), "shortsword"),
    (_compile_wb_pattern(["submachinegun", "submachine gun", "submachine-gun", "sub-machine gun", "smg", "machine pistol", "pdw", "smart-pdw", "auto-pistol", "microuzi", "uzi"]), "submachinegun"),
    (_compile_wb_pattern(["railgun", "railguns", "rail gun", "rail-gun", "coilgun", "coil gun", "gauss cannon", "mass driver", "electromagnetic cannon"]), "railgun"),
    (_compile_wb_pattern(["flamethrower", "flamethrowers", "flame thrower", "flame-thrower", "pyro projector", "incinerator", "napalm projector"]), "flamethrower"),
    (_compile_wb_pattern(["pipe rifle", "sniper rifle", "hunting rifle", "assault rifle", "battle rifle", "marksman rifle", "precision rifle", "pulse rifle", "laser rifle", "plasma rifle", "gauss rifle", "sniper", "dmr", "carbine", "carbines", "rifle", "rifles", "long-gun", "long gun"]), "rifle"),
    (_compile_wb_pattern(["shotgun", "shotguns", "scattergun", "scatterer", "pump-action", "double-barrel", "sawed-off", "sawn-off", "blunderbuss"]), "shotgun"),
    (_compile_wb_pattern(["machinegun", "machine gun", "machine-gun", "minigun", "gatling", "lmg", "hmg", "autocannon", "rotary cannon", "squad automatic"]), "machinegun"),
    (_compile_wb_pattern(["explosive", "explosives", "grenade", "grenades", "grenade launcher", "rocket launcher", "rpg", "bomb", "bombs", "dynamite", "satchel charge", "molotov", "c4", "detonator", "mortar", "landmine", "trip mine", "proximity mine"]), "explosive"),
    (_compile_wb_pattern(["chainsaw", "chainsaws", "chain-saw", "sawblade", "sawblades", "saw-blade", "bone-saw", "bonesaw", "chainblade", "cleaver", "cleavers", "meat cleaver"]), "cleaver"),
    (_compile_wb_pattern(["kendo sword", "bokken", "shinai", "katana", "katanas", "odachi", "nodachi", "wakizashi", "tanto", "tachi", "nagamaki", "chokuto", "uchigatana", "plasma katana", "beam katana", "vibro-katana"]), "katana"),
    (_compile_wb_pattern(["pollaxe", "pollaxes", "poleaxe", "poleaxes", "pole axe", "pole-axe", "lucerne", "lucerne hammer", "bec de corbin"]), "pollaxe"),
    (_compile_wb_pattern(["polearm", "polearms", "scythe", "scythes", "war scythe", "halberd", "halberds", "naginata", "glaive", "glaives", "pike", "pikes", "bardiche", "billhook", "guandao", "partisan", "voulge", "guisarme"]), "polearm"),
    (_compile_wb_pattern(["fountain pen"]), "fountain_pen"),
    (_compile_wb_pattern(["mechanical pencil"]), "mechanical_pencil"),
    (_compile_wb_pattern(["wooden ruler"]), "wooden_ruler"),
    (_compile_wb_pattern(["tennis racket"]), "tennis_racket"),
    (_compile_wb_pattern(["smart stylus", "stylus"]), "smart_stylus"),
    (_compile_wb_pattern(["acoustic guitar", "guitar"]), "acoustic_guitar"),
    (_compile_wb_pattern(["lacrosse stick"]), "lacrosse_stick"),
    (_compile_wb_pattern(["heavy camera", "camera"]), "camera"),
    (_compile_wb_pattern(["textbook", "sketchbook"]), "sketchbook"),
    (_compile_wb_pattern(["baseball bat", "wooden bat", "spiked bat", "cricket bat", "aluminum bat", "billiard cue", "skateboard", "guitar case"]), "bat"),
    (_compile_wb_pattern(["pepper spray", "candelabra"]), "improvised"),
    (_compile_wb_pattern(["stun baton", "stun-baton", "shock baton", "taser", "tasers", "stun gun", "tonfa", "baton", "batons", "nightstick", "truncheon", "lead-pipe", "lead pipe", "pipe baton", "stun flashlight", "blackjack", "enforcer rod", "cattle prod"]), "baton"),
    (_compile_wb_pattern(["u-lock", "cocktail shaker", "espresso tamper"]), "mace"),
    (_compile_wb_pattern(["sledgehammer", "heavy spanner", "spanner", "wrench", "skillet", "warhammer", "warhammers", "war hammer", "hammer", "hammers", "maul", "mauls", "ram-hammer"]), "warhammer"),
    (_compile_wb_pattern(["chakram", "chakrams", "shuriken", "kunai set", "kunai", "throwing knife", "throwing knives", "throwing dagger", "throwing axe", "throwing star", "dart", "darts", "boomerang", "bolas", "slingshot"]), "throwing"),
    (_compile_wb_pattern(["revolver", "revolvers", "six-shooter", "six shooter", "derringer", "flintlock", "handcannon", "hand cannon", "hand-cannon", "magnum", "snub-revolver", "wheellock"]), "revolver"),
    (_compile_wb_pattern(["needlegun", "needle gun", "flechette pistol", "plasma torch", "utility cutter", "stun projector", "pistol", "pistols", "blaster", "blasters", "handgun", "handguns", "sidearm", "sidearms", "pulse pistol", "laser pistol", "plasma pistol", "flare launcher", "flare gun", "pepper-gel projector"]), "pistol"),
    (_compile_wb_pattern(["harpoon", "steam harpoon", "spear", "spears", "javelin", "javelins", "trident", "tridents", "lance", "lances", "pilum", "yari"]), "spear"),
    (_compile_wb_pattern(["crossbow", "crossbows", "arbalest", "hand crossbow", "bolt thrower"]), "crossbow"),
    (_compile_wb_pattern(["rapier", "rapiers", "estoc", "epee", "duelling foil", "foil", "colichemarde", "cane sword"]), "rapier"),
    (_compile_wb_pattern(["whip", "whips", "bullwhip", "chain whip", "razor whip", "monowhip", "mono-whip", "kusarigama", "lash"]), "whip"),
    (_compile_wb_pattern(["fist_weapon", "fist weapon", "fists", "fist", "katar", "katars", "knuckle", "knuckles", "brass knuckles", "knuckle duster", "claw", "claws", "gauntlet", "gauntlets", "cestus", "caestus", "boxing wraps", "sparring mitts", "punch dagger", "power fist", "hand wraps"]), "fist_weapon"),
    (_compile_wb_pattern(["dagger", "daggers", "stiletto", "stilettos", "knife", "knives", "dirk", "dirks", "vajra", "karambit", "kris", "combat blade", "trench knife", "boot knife", "switchblade", "push dagger", "balisong", "misericorde", "poniard", "rondel"]), "dagger"),
    (_compile_wb_pattern(["mace", "maces", "flanged mace", "morningstar", "morning star", "club", "clubs", "flail", "flails", "bludgeon", "warmace"]), "mace"),
    (_compile_wb_pattern(["grimoire", "grimoires", "tome", "tomes", "spellbook", "orb", "orbs", "catalyst", "catalysts", "arcane focus", "spell focus", "wand", "wands", "athame", "censer"]), "wand"),
    (_compile_wb_pattern(["staff", "staves", "quarterstaff", "rod", "rods", "stave", "scepter", "sceptre", "crozier", "monopod", "mic stand"]), "staff"),
    (_compile_wb_pattern(["bow", "bows", "shortbow", "shortbows", "longbow", "longbows", "recurve", "compound bow", "greatbow", "yumi", "flatbow"]), "bow"),
    (_compile_wb_pattern(["greataxe", "greataxes", "great axe", "great-axe", "battleaxe", "battle axe", "hatchet", "hatchets", "tomahawk", "tomahawks", "chopper", "axe", "axes", "crash axe", "francisca", "tabar", "labrys"]), "axe"),
    (_compile_wb_pattern(["plasma blade", "beam saber", "beam sabre", "energy blade", "lightsaber", "light saber", "laser sword", "runeblade", "rune blade", "sword", "swords", "blade", "blades", "scimitar", "scimitars", "saber", "sabers", "sabre", "sabres", "broadsword", "broadswords", "falchion", "shamshir", "talwar", "jian"]), "sword"),
    (_compile_wb_pattern(["improvised", "crowbar", "prybar", "frying pan", "shovel", "spade", "broom", "mop", "thermos", "briefcase", "toolbox", "broken bottle"]), "improvised"),
    (_compile_wb_pattern(["umbrella", "parasol"]), "umbrella"),
    (_compile_wb_pattern(["pen"]), "fountain_pen"),
    (_compile_wb_pattern(["pencil"]), "mechanical_pencil"),
    (_compile_wb_pattern(["ruler"]), "wooden_ruler"),
    (_compile_wb_pattern(["bat", "bats"]), "bat"),
]

_HANDEDNESS_2H_EXPLICIT_RE = _compile_wb_pattern([
    "two-handed", "two handed", "2h",
])
_HANDEDNESS_1H_EXPLICIT_RE = _compile_wb_pattern([
    "one-handed", "one handed", "1h",
])
_HANDEDNESS_2H_HEAVY_RE = _compile_wb_pattern([
    "greataxe", "great axe", "great-axe", "greataxes",
    "odachi", "nodachi", "zweihander", "claymore", "greatsword", "great sword",
    "heavy", "massive", "oversized", "colossal",
])
_HANDEDNESS_1H_LIGHT_RE = _compile_wb_pattern([
    "compact", "concealed", "light", "lightweight", "ultralight",
    "featherweight", "pocket", "snub", "sawed-off", "sawn-off",
])

_ELEMENT_CUE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("fire", _compile_wb_pattern([
        "fire", "flame", "flames", "flaming", "ember", "embers", "inferno", "infernal",
        "pyre", "blaze", "blazing", "scorch", "scorching", "molten", "magma",
        "incendiary", "thermokinetic", "pyro",
    ])),
    ("ice", _compile_wb_pattern([
        "ice", "icy", "frost", "frostbite", "frozen", "glacial", "glacier",
        "cryo", "blizzard", "rime", "hoarfrost", "subzero", "sub-zero", "zero-kelvin",
    ])),
    ("shock", _compile_wb_pattern([
        "shock", "shocking", "lightning", "thunder", "thunderous", "volt", "voltage",
        "voltaic", "electric", "electrical", "electro", "static", "arc", "spark",
        "storm", "tempest", "tesla", "fulminating",
    ])),
    ("poison", _compile_wb_pattern([
        "poison", "poisoned", "poisonous", "venom", "venomous", "toxic", "toxin",
        "acid", "acidic", "corrosive", "blight", "plague", "miasma", "septic",
    ])),
    ("energy", _compile_wb_pattern([
        "energy", "plasma", "laser", "photon", "ion", "particle", "coherent",
        "disruptor", "tachyon", "beam",
    ])),
    ("holy", _compile_wb_pattern([
        "holy", "sacred", "blessed", "divine", "radiant", "consecrated", "hallowed",
        "sanctified", "seraphic", "celestial", "angelic", "ofuda", "purifying",
        "sun-blessed",
    ])),
    ("dark", _compile_wb_pattern([
        "dark", "darkness", "shadow", "shadowy", "void", "abyssal", "umbral",
        "necrotic", "cursed", "dread", "eclipse", "nether", "oblivion", "unholy", "grim",
    ])),
]

_TRAIT_SUPPRESSED_RE = _compile_wb_pattern([
    "suppressed", "silenced", "silencer", "suppressor", "subsonic", "muffled",
])
_TRAIT_SILVERED_RE = _compile_wb_pattern([
    "silvered", "silver-plated", "silver-edged", "silver-inlaid", "silver-core", "silver-tipped", "silver",
])
_TRAIT_BAYONET_RE = _compile_wb_pattern([
    "bayonet", "bayoneted", "bayonet-equipped", "underbarrel blade", "under-barrel blade",
])
_AP_HIGH_RE = _compile_wb_pattern([
    "monomolecular", "mono-molecular", "mono-wire", "monowire",
    "armor-piercing", "armor piercing", "vibro", "vibro-edged",
    "flechette", "depleted-uranium", "nanite-honed",
])
_AP_MED_RE = _compile_wb_pattern([
    "piercing", "bodkin", "needle-point", "needlepoint",
    "armor-cracking", "spike-studded",
])

_ARCHETYPE_LABELS: Dict[str, str] = {
    "arming_sword": "Arming Sword",
    "bastard_sword": "Bastard Sword",
    "longsword": "Longsword",
    "pollaxe": "Pollaxe",
    "fist_weapon": "Fist Weapon",
    "submachinegun": "Submachinegun",
    "machinegun": "Machinegun",
}

_NON_MAGIC_ALLOWED_DAMAGE_TYPES: frozenset[str] = frozenset({
    "physical", "ballistic", "energy", "fire", "shock",
})


def _match_archetype_in_text(text: str, pool_dict: Dict[str, Any] | None = None) -> Optional[str]:
    clean = str(text or "").strip()
    if not clean:
        return None
    for pat, arch_key in _ARCHETYPE_KEYWORD_CHECKS:
        if pat.search(clean):
            if pool_dict is None or arch_key in pool_dict or arch_key in WEAPON_ARCHETYPES:
                return arch_key
    if pool_dict:
        for k in pool_dict:
            k_pat = _compile_wb_pattern([k, k.replace("_", " ")])
            if k_pat.search(clean):
                return k
    for k in WEAPON_ARCHETYPES:
        k_pat = _compile_wb_pattern([k, k.replace("_", " ")])
        if k_pat.search(clean):
            if pool_dict is None or k in pool_dict or k in WEAPON_ARCHETYPES:
                return k
    return None


def deduce_weapon_archetype(
    name: str,
    pool_dict: Dict[str, Any] | None = None,
    description: str = "",
) -> str:
    """Deduces the most suitable weapon archetype key using word-boundary matching,
    prioritizing the weapon name before inspecting its description."""
    matched = _match_archetype_in_text(name, pool_dict=pool_dict)
    if matched:
        return matched
    if description:
        matched_desc = _match_archetype_in_text(description, pool_dict=pool_dict)
        if matched_desc:
            return matched_desc
    if pool_dict:
        return list(pool_dict.keys())[0]
    return "sword"


def _is_non_combat_weapon_scenario(scenario: str) -> bool:
    scen_key = normalize_weapon_scenario(scenario)
    try:
        from mechanics.items.anomalous_gear import is_anomalous_scenario
        if is_anomalous_scenario(scenario):
            return False
    except Exception:
        pass
    try:
        from content.scenario_data import is_non_combat_scenario
        return bool(is_non_combat_scenario(scenario) or scen_key == "high_school")
    except Exception:
        return scen_key == "high_school"


def _sanitize_custom_weapon_name(raw_name: str, fallback: str = "Custom Weapon") -> str:
    from mechanics.system.input_sanitizer import _strip_reserved_tokens
    cleaned = _strip_reserved_tokens(raw_name or "")
    cleaned = re.sub(r"[\[\]<>\r\n\t]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > 80:
        cleaned = cleaned[:80].rstrip()
    return cleaned if cleaned else fallback


def classify_custom_weapon(
    name: str,
    description: str = "",
    scenario: str = "fantasy",
    archetype_override: str | None = None,
) -> Dict[str, Any]:
    """Deterministically classifies a custom weapon's archetype, handedness, mass,
    bounded elemental affinity, capped starter armor penetration, and starter traits."""
    use_non_combat = _is_non_combat_weapon_scenario(scenario)
    pool_dict = NON_COMBAT_WEAPON_ARCHETYPES if use_non_combat else WEAPON_ARCHETYPES

    ov_clean = str(archetype_override or "").strip().lower().replace(" ", "_")
    inferred_from_override = False
    if ov_clean and ov_clean != "auto" and (
        ov_clean in WEAPON_ARCHETYPES or (use_non_combat and ov_clean in NON_COMBAT_WEAPON_ARCHETYPES)
    ):
        arch = ov_clean
        inferred_from_override = True
    else:
        arch = deduce_weapon_archetype(name, pool_dict=pool_dict, description=description)

    base_data = (
        (NON_COMBAT_WEAPON_ARCHETYPES.get(arch) if use_non_combat else None)
        or WEAPON_ARCHETYPES.get(arch)
        or NON_COMBAT_WEAPON_ARCHETYPES.get(arch)
        or WEAPON_ARCHETYPES["sword"]
    )
    handedness = str(base_data.get("handedness", "1H"))
    mass = str(base_data.get("mass", "medium"))

    name_txt = str(name or "").strip()
    desc_txt = str(description or "").strip()
    combined_txt = f"{name_txt} {desc_txt}".strip()
    is_breaching_entry_tool = any(
        k in name_txt.lower() for k in ("breaching maul", "breaching sledgehammer")
    )

    # Handedness & mass cues (explicit 2H/1H takes priority over light/heavy modifiers)
    if _HANDEDNESS_2H_EXPLICIT_RE.search(combined_txt):
        handedness = "2H"
        if _HANDEDNESS_2H_HEAVY_RE.search(combined_txt):
            mass = "heavy"
    elif is_breaching_entry_tool:
        handedness = "1H" if _HANDEDNESS_1H_EXPLICIT_RE.search(combined_txt) else "Versatile"
        if _HANDEDNESS_2H_HEAVY_RE.search(combined_txt):
            mass = "heavy"
    elif _HANDEDNESS_1H_EXPLICIT_RE.search(combined_txt):
        handedness = "1H"
        if _HANDEDNESS_1H_LIGHT_RE.search(combined_txt):
            mass = "light"
    elif _HANDEDNESS_1H_LIGHT_RE.search(combined_txt) and not _HANDEDNESS_2H_HEAVY_RE.search(combined_txt):
        handedness = "1H"
        mass = "light"
    elif _HANDEDNESS_2H_HEAVY_RE.search(combined_txt):
        handedness = "2H"
        mass = "heavy"

    # Elemental cues (prioritize name over description; reject fantasy elements in non-magic genres)
    from content.scenario_data import is_magic_enabled_scenario

    magic_enabled = is_magic_enabled_scenario(scenario)
    element: Optional[str] = None
    if not use_non_combat:
        for elem_key, elem_pat in _ELEMENT_CUE_PATTERNS:
            if name_txt and elem_pat.search(name_txt):
                element = elem_key
                break
        if element is None and desc_txt:
            for elem_key, elem_pat in _ELEMENT_CUE_PATTERNS:
                if elem_pat.search(desc_txt):
                    element = elem_key
                    break
        if element is not None and not magic_enabled and element not in _NON_MAGIC_ALLOWED_DAMAGE_TYPES:
            element = None

    # Bounded starter traits
    special_traits: List[str] = list(base_data.get("special_traits", []))
    if _TRAIT_SUPPRESSED_RE.search(combined_txt) and "suppressed" not in special_traits:
        special_traits.append("suppressed")
    if _TRAIT_SILVERED_RE.search(combined_txt) and "silvered" not in special_traits:
        special_traits.append("silvered")
    if _TRAIT_BAYONET_RE.search(combined_txt) and "bayonet_equipped" not in special_traits:
        special_traits.append("bayonet_equipped")

    # Capped starter armor penetration (<= 0.15)
    ap_val = 0.0
    if not use_non_combat:
        if _AP_HIGH_RE.search(combined_txt):
            ap_val = 0.15
        elif _AP_MED_RE.search(combined_txt):
            ap_val = 0.10
        ap_val = round(min(0.15, ap_val), 2)
        if ap_val > 0 and "armor_piercing" not in special_traits:
            special_traits.append("armor_piercing")

    return {
        "archetype": arch,
        "handedness": handedness,
        "mass": mass,
        "element": element,
        "armor_penetration": ap_val,
        "special_traits": special_traits,
        "inferred_from_override": inferred_from_override,
    }


def build_custom_weapon_item(
    name: str,
    description: str = "",
    scenario: str = "fantasy",
    archetype_override: str | None = None,
    tier: int = 3,
    preserve_exact_name: bool = True,
    preferred_damage_type: str | None = None,
) -> Dict[str, Any]:
    """Builds a balanced Tier-3 starter custom weapon item via synthesizer.py.

    Strictly clamps custom starter weapons to tier=3, quality_tier="standard",
    enchantment_tier="none", custom_name_locked=True, canonical archetype stats,
    and bounded elemental splits (rejecting fantasy elements in non-magic genres).
    """
    from content.scenario_data import is_magic_enabled_scenario
    from mechanics.items.synthesizer import synthesize_weapon
    from mechanics.system.input_sanitizer import sanitize_prompt_lore
    from mechanics.system.text_bounds import WEAPON_DESC_MAX

    clean_name = _sanitize_custom_weapon_name(name, fallback="Custom Weapon")
    clean_desc = sanitize_prompt_lore(description, max_len=WEAPON_DESC_MAX)

    use_non_combat = _is_non_combat_weapon_scenario(scenario)
    magic_enabled = is_magic_enabled_scenario(scenario)
    try:
        from mechanics.items.anomalous_gear import is_anomalous_scenario, apply_anomalous_incursions_gear_rules
        is_anom_scen = is_anomalous_scenario(scenario)
    except Exception:
        is_anom_scen = False
        apply_anomalous_incursions_gear_rules = None  # type: ignore[assignment]

    cls_info = classify_custom_weapon(
        clean_name,
        description=clean_desc,
        scenario=scenario,
        archetype_override=archetype_override,
    )
    arch = cls_info["archetype"]
    clamped_tier = 3
    handedness = cls_info["handedness"]
    mass = cls_info["mass"]
    active_element = cls_info["element"]
    ap_val = cls_info["armor_penetration"]
    special_traits = list(cls_info["special_traits"])

    if preferred_damage_type is not None and not use_non_combat:
        pref_clean = str(preferred_damage_type).strip().lower()
        if pref_clean:
            if magic_enabled or pref_clean in _NON_MAGIC_ALLOWED_DAMAGE_TYPES:
                if pref_clean not in ("physical", "ballistic"):
                    active_element = pref_clean
                else:
                    active_element = None
            elif active_element is not None and active_element not in _NON_MAGIC_ALLOWED_DAMAGE_TYPES:
                active_element = None
    elif active_element is not None and not magic_enabled and active_element not in _NON_MAGIC_ALLOWED_DAMAGE_TYPES:
        active_element = None

    spec_base_ap = 0.0
    if is_anom_scen and preserve_exact_name:
        base_ap_meta = synthesize_weapon(
            arch,
            scenario=scenario,
            quality_tier="standard",
            enchantment_tier="none",
            handedness_override=handedness,
            mass_override=mass,
            special_traits=special_traits,
            element_override=active_element if not use_non_combat else None,
            armor_penetration_floor=0.0,
            armor_penetration_cap=None,
            slot="Weapon",
            description=clean_desc,
        )
        spec_base_ap = float(base_ap_meta.get("armor_penetration", 0.0) or 0.0)

    metadata = synthesize_weapon(
        arch,
        scenario=scenario,
        quality_tier="standard",
        enchantment_tier="none",
        custom_name=clean_name,
        custom_name_locked=True,
        handedness_override=handedness,
        mass_override=mass,
        special_traits=special_traits,
        element_override=active_element if not use_non_combat else None,
        armor_penetration_floor=ap_val if not use_non_combat else 0.0,
        armor_penetration_cap=max(0.15, spec_base_ap) if (is_anom_scen and preserve_exact_name) else None,
        slot="Weapon",
        description=clean_desc,
    )
    # Preserve exact alias key (e.g., "sword") when classified directly for backward compatibility
    metadata["archetype"] = arch
    if isinstance(metadata.get("tags"), dict):
        metadata["tags"]["archetype"] = arch
    metadata["tier"] = clamped_tier
    metadata["quality_tier"] = "standard"
    metadata["enchantment_tier"] = "none"
    metadata["custom_name_locked"] = True
    metadata["is_custom_weapon"] = True
    if is_anom_scen and preserve_exact_name:
        metadata["is_anomalous"] = False

    res_item: Dict[str, Any] = {
        "name": metadata["name"],
        "item_type": "Weapon",
        "slot": "Weapon",
        "description": clean_desc,
        "effect": serialize_item(metadata),
        "metadata": metadata,
        "slot_cost": 1,
    }

    if is_anom_scen and not preserve_exact_name and apply_anomalous_incursions_gear_rules is not None:
        res_item = apply_anomalous_incursions_gear_rules(
            res_item,
            scenario=scenario,
            slot="Weapon",
            tier=clamped_tier,
        )
        res_item["metadata"]["tier"] = clamped_tier
        res_item["metadata"]["quality_tier"] = "standard"
        if not res_item["metadata"].get("is_anomalous"):
            res_item["metadata"]["enchantment_tier"] = "none"
        res_item["metadata"]["custom_name_locked"] = preserve_exact_name
        res_item["metadata"]["description"] = clean_desc
        res_item["description"] = clean_desc
        res_item["effect"] = serialize_item(res_item["metadata"])

    return res_item


_RANGED_PROFILE_ARCHETYPES = frozenset({
    "bow", "crossbow", "pistol", "revolver", "rifle", "shotgun",
    "machinegun", "submachinegun", "musket", "throwing", "railgun",
    "explosive", "flamethrower", "gun", "firearm", "carbine", "smg", "sniper",
})


def get_weapon_attack_profiles(weapon_meta: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return split Melee or Ranged tactical attack profiles for a weapon metadata dict.

    Melee:
      - quick (+20 INIT, +10 ACC, 0.85x)
      - standard (0 INIT, 0 ACC, 1.00x)
      - heavy (-25 INIT, -5 ACC, 1.35x, +0.15 AP, Stagger/Expose on crit)
    Ranged:
      - snap_shot (+20 INIT, -5 ACC, 0.85x)
      - standard (0 INIT, 0 ACC, 1.00x)
      - aimed_shot (-25 INIT, +12 ACC, +10% Crit, 1.25x, +0.15 AP)
    """
    meta = dict(weapon_meta or {})
    arch = str(meta.get("archetype") or "").strip().lower()
    base_data = WEAPON_ARCHETYPES.get(arch) or NON_COMBAT_WEAPON_ARCHETYPES.get(arch) or {}
    atk_types = [str(t or "").strip().lower() for t in (meta.get("attack_types") or base_data.get("attack_types") or [])]
    explicit_band = str(meta.get("range_band") or "").strip().lower()
    default_band = str(base_data.get("range_band") or "").strip().lower()
    if explicit_band in ("melee", "reach", "ranged"):
        range_band = explicit_band
    elif default_band in ("melee", "reach", "ranged"):
        range_band = default_band
    elif any(t in ("ranged", "firearm") for t in atk_types) or arch in _RANGED_PROFILE_ARCHETYPES:
        range_band = "ranged"
    else:
        range_band = "melee"

    dmg_map = meta.get("damage_types") or base_data.get("default_damage") or {"physical": 1.0}
    pri_dmg_type = next(iter(dmg_map.keys()), "physical") if isinstance(dmg_map, Mapping) else "physical"
    is_ranged = (
        any(t in ("ranged", "firearm") for t in atk_types)
        or arch in _RANGED_PROFILE_ARCHETYPES
        or (range_band == "ranged" and "magic_channel" not in atk_types)
    )
    if is_ranged:
        return [
            {
                "id": "snap_shot",
                "label": "Snap Shot",
                "init_priority": 20,
                "acc_mod": -5,
                "dmg_mult": 0.85,
                "ap_bonus": 0.0,
                "crit_bonus": 0,
                "on_crit_status": None,
                "range_band": "ranged",
                "attack_type": "ranged",
                "damage_type": str(pri_dmg_type),
                "choice_type": "RANGED_ATTACK",
                "stat": "AGI",
            },
            {
                "id": "standard",
                "label": "Standard Shot",
                "init_priority": 0,
                "acc_mod": 0,
                "dmg_mult": 1.00,
                "ap_bonus": 0.0,
                "crit_bonus": 0,
                "on_crit_status": None,
                "range_band": "ranged",
                "attack_type": "ranged",
                "damage_type": str(pri_dmg_type),
                "choice_type": "RANGED_ATTACK",
                "stat": "PER",
            },
            {
                "id": "aimed_shot",
                "label": "Aimed Shot",
                "init_priority": -25,
                "acc_mod": 12,
                "dmg_mult": 1.25,
                "ap_bonus": 0.15,
                "crit_bonus": 10,
                "on_crit_status": None,
                "range_band": "ranged",
                "attack_type": "ranged",
                "damage_type": str(pri_dmg_type),
                "choice_type": "RANGED_ATTACK",
                "stat": "PER",
            },
        ]

    melee_types = [t for t in atk_types if t in ("slash", "thrust", "hack", "blunt", "club")]
    if not melee_types:
        melee_types = ["blunt" if arch in ("staff", "mace", "warhammer", "bat", "baton", "fist_weapon") else "slash"]
    std_type = melee_types[0]
    quick_type = "thrust" if "thrust" in melee_types else std_type
    heavy_type = "hack" if "hack" in melee_types else ("blunt" if "blunt" in melee_types else std_type)
    heavy_crit_status = "Staggered" if heavy_type in ("blunt", "club", "hack") else "Exposed"
    eff_band = "reach" if range_band == "reach" else "melee"

    return [
        {
            "id": "quick",
            "label": "Quick Strike",
            "init_priority": 20,
            "acc_mod": 10,
            "dmg_mult": 0.85,
            "ap_bonus": 0.0,
            "crit_bonus": 0,
            "on_crit_status": None,
            "range_band": eff_band,
            "attack_type": quick_type,
            "damage_type": str(pri_dmg_type),
            "choice_type": "MELEE_BLUNT" if quick_type in ("blunt", "club") else "MELEE_SLASHING_PIERCING",
            "stat": "AGI",
        },
        {
            "id": "standard",
            "label": "Standard Strike",
            "init_priority": 0,
            "acc_mod": 0,
            "dmg_mult": 1.00,
            "ap_bonus": 0.0,
            "crit_bonus": 0,
            "on_crit_status": None,
            "range_band": eff_band,
            "attack_type": std_type,
            "damage_type": str(pri_dmg_type),
            "choice_type": "MELEE_BLUNT" if std_type in ("blunt", "club") else "MELEE_SLASHING_PIERCING",
            "stat": "STR",
        },
        {
            "id": "heavy",
            "label": "Heavy Blow",
            "init_priority": -25,
            "acc_mod": -5,
            "dmg_mult": 1.35,
            "ap_bonus": 0.15,
            "crit_bonus": 0,
            "on_crit_status": heavy_crit_status,
            "range_band": eff_band,
            "attack_type": heavy_type,
            "damage_type": str(pri_dmg_type),
            "choice_type": "MELEE_BLUNT" if heavy_type in ("blunt", "club") else "MELEE_SLASHING_PIERCING",
            "stat": "STR",
        },
    ]


def get_weapon_archetype_options() -> List[Dict[str, str]]:
    """Returns canonical weapon archetype options for UI dropdown selectors."""
    options: List[Dict[str, str]] = []
    for key, data in WEAPON_ARCHETYPES.items():
        options.append({
            "key": key,
            "label": _ARCHETYPE_LABELS.get(key) or key.replace("_", " ").title(),
            "handedness": str(data.get("handedness", "1H")),
            "mass": str(data.get("mass", "medium")),
        })
    return options


def summarize_weapon_profile(item_or_meta: Dict[str, Any] | None) -> Dict[str, Any]:
    """Summarizes weapon metadata/item dicts into a compact UI preview payload."""
    from mechanics.items.tags import get_flat_tag_list
    from mechanics.items.envelope import parse_item

    meta: Dict[str, Any] = {}
    if isinstance(item_or_meta, dict):
        if isinstance(item_or_meta.get("metadata"), dict):
            meta = dict(item_or_meta["metadata"])
        elif isinstance(item_or_meta.get("effect"), str):
            parsed = parse_item(item_or_meta["effect"])
            meta = dict(parsed) if isinstance(parsed, dict) else dict(item_or_meta)
        else:
            meta = dict(item_or_meta)

    arch = str(meta.get("archetype") or "sword")
    base_data = WEAPON_ARCHETYPES.get(arch) or NON_COMBAT_WEAPON_ARCHETYPES.get(arch) or WEAPON_ARCHETYPES["sword"]
    arch_label = _ARCHETYPE_LABELS.get(arch) or arch.replace("_", " ").title()
    handedness = str(meta.get("handedness") or base_data.get("handedness", "1H"))
    mass = str(meta.get("mass") or base_data.get("mass", "medium"))
    attack_types = list(meta.get("attack_types") or base_data.get("attack_types", ["slash"]))
    damage_types = dict(meta.get("damage_types") or base_data.get("default_damage", {"physical": 1.0}))
    multiplier = float(meta["multiplier"] if meta.get("multiplier") is not None else base_data.get("multiplier", 1.0))
    crit_bonus = int(meta["crit_bonus"] if meta.get("crit_bonus") is not None else base_data.get("crit_bonus", 0))
    element = meta.get("element") or meta.get("elem_convert_type") or None

    raw_tags = meta.get("tags")
    if isinstance(raw_tags, dict):
        special_traits = list(raw_tags.get("special_traits") or [])
    else:
        special_traits = list(meta.get("special_traits") or [])
    if meta.get("armor_penetration") and "armor_piercing" not in special_traits:
        special_traits.append("armor_piercing")

    flat_tags = list(dict.fromkeys(str(t) for t in get_flat_tag_list(meta) if t))
    return {
        "archetype": arch,
        "archetype_label": arch_label,
        "handedness": handedness,
        "mass": mass,
        "attack_types": attack_types,
        "damage_types": damage_types,
        "multiplier": multiplier,
        "crit_bonus": crit_bonus,
        "element": element,
        "tags": flat_tags,
        "special_traits": special_traits,
    }

def generate_random_equipment(
    scenario: str = "fantasy",
    slot: str = "Weapon",
    tier: Optional[int] = None,
    archetype: Optional[str] = None,
    name: Optional[str] = None,
    element: Optional[str] = None,
    private_agency_bonus: bool = False,
    force_anomalous: Optional[bool] = None,
    force_granted_spell: Optional[bool] = None,
) -> Dict[str, Any]:
    item_tier = tier if tier in (1, 2, 3) else roll_tier()
    scen_key = normalize_weapon_scenario(scenario)
    from mechanics.items.anomalous_gear import (
        is_anomalous_scenario,
        choose_anomalous_weapon_archetype,
        apply_anomalous_incursions_gear_rules,
    )
    is_anom_scen = is_anomalous_scenario(scenario)
    
    # Check if scenario is non-combat / slice-of-life
    try:
        from content.scenario_data import is_non_combat_scenario
        use_non_combat = (is_non_combat_scenario(scenario) or scen_key == "high_school") and not is_anom_scen
    except Exception:
        use_non_combat = scen_key == "high_school" and not is_anom_scen
        
    pool_dict = NON_COMBAT_WEAPON_ARCHETYPES if use_non_combat else WEAPON_ARCHETYPES
    
    if archetype and (archetype in pool_dict or archetype in WEAPON_ARCHETYPES):
        arch = archetype
    elif name:
        arch = deduce_weapon_archetype(name, pool_dict)
    elif is_anom_scen:
        arch = choose_anomalous_weapon_archetype()
    else:
        arch = random.choice(list(pool_dict.keys()))
        
    base_data = pool_dict.get(arch) or WEAPON_ARCHETYPES.get(arch) or pool_dict[list(pool_dict.keys())[0]]
    
    scen_affixes = SCENARIO_AFFIXES.get(scen_key, SCENARIO_AFFIXES["fantasy"])
    
    # Resolve active element if applicable
    active_element = element
    if not active_element and not use_non_combat and scen_key in ("fantasy", "dark_fantasy", "sci_fi"):
        if arch in ("wand", "staff"):
            active_element = random.choice(list(THEME_AFFIXES.keys()))
        elif item_tier == 1 and random.random() < 0.40:
            active_element = random.choice(list(THEME_AFFIXES.keys()))
        elif item_tier == 2 and random.random() < 0.25:
            active_element = random.choice(list(THEME_AFFIXES.keys()))

    if name:
        item_name = str(name).strip()
    else:
        genre_names = scen_affixes.get("archetype_names", {}).get(arch)
        if genre_names:
            base_name = random.choice(genre_names)
        else:
            base_name = arch.replace("_", " ").title()

        if active_element and active_element in THEME_AFFIXES:
            elem_affix = THEME_AFFIXES[active_element]
            scen_prefixes = scen_affixes.get(f"prefixes_t{item_tier}", ["Fine"])
            scen_suffixes = scen_affixes.get(f"suffixes_t{item_tier}", ["of Power"])
            elem_prefixes = elem_affix.get(f"prefixes_t{item_tier}", scen_prefixes)
            elem_suffixes = elem_affix.get(f"suffixes_t{item_tier}", scen_suffixes)
            if item_tier == 3:
                item_name = f"{random.choice(scen_prefixes)} {base_name}"
            else:
                if random.random() < 0.5:
                    prefix = random.choice(elem_prefixes)
                    suffix = random.choice(scen_suffixes)
                else:
                    prefix = random.choice(scen_prefixes)
                    suffix = random.choice(elem_suffixes)
                item_name = f"{prefix} {base_name} {suffix}"
        else:
            prefix_pool = scen_affixes.get(f"prefixes_t{item_tier}", ["Fine"])
            suffix_pool = scen_affixes.get(f"suffixes_t{item_tier}", ["of Power"])
            if item_tier == 3:
                item_name = f"{random.choice(prefix_pool)} {base_name}"
            else:
                item_name = f"{random.choice(prefix_pool)} {base_name} {random.choice(suffix_pool)}"
        
    stat_mods: Dict[str, Any] = {}
    name_lower = item_name.lower()
    eff_handedness = (
        "Versatile"
        if any(k in name_lower for k in ("breaching maul", "breaching sledgehammer"))
        else base_data.get("handedness", "1H")
    )
    if eff_handedness != base_data.get("handedness", "1H"):
        profile_dmg_types = list(
            {p["damage_type"] for p in base_data.get("attack_profiles", {}).values()}
        ) or list(base_data.get("default_damage", {"physical": 1.0}).keys())
        tags_dict = derive_weapon_tags(
            archetype=arch,
            handedness=eff_handedness,
            mass=base_data.get("mass", "medium"),
            attack_types=base_data.get("attack_types", ["blunt"]),
            damage_types=profile_dmg_types,
            special_traits=base_data.get("special_traits", []),
            projectile_type=base_data.get("projectile_type"),
        )
    else:
        tags_dict = dict(base_data["tags"])

    # Check for armor piercing affixes and archetype base AP
    ap_val = float(base_data.get("armor_penetration", 0.0)) if not use_non_combat else 0.0
    for affix_key, val in ARMOR_PIERCING_AFFIXES.items():
        if affix_key in name_lower:
            ap_val = max(ap_val, val)
    ap_val = min(0.75, ap_val)  # Strict 75% ceiling
    if ap_val > 0:
        stat_mods["armor_penetration"] = ap_val
        if "special_traits" not in tags_dict:
            tags_dict["special_traits"] = []
        if "armor_piercing" not in tags_dict["special_traits"]:
            tags_dict["special_traits"].append("armor_piercing")

    # Elemental damage infusion
    dmg_types = dict(base_data["default_damage"])
    atk_profiles = dict(base_data.get("attack_profiles", {}))
    if active_element and not use_non_combat:
        if arch in ("wand", "staff"):
            dmg_types = {active_element: 1.0}
            for p_k, p_v in atk_profiles.items():
                atk_profiles[p_k] = dict(p_v)
                atk_profiles[p_k]["damage_type"] = active_element
        else:
            dmg_types = {"physical": 0.5, active_element: 0.5}
            for p_k, p_v in atk_profiles.items():
                atk_profiles[p_k] = dict(p_v)
                atk_profiles[p_k]["damage_type"] = active_element
        if "special_traits" not in tags_dict:
            tags_dict["special_traits"] = []
        if "elemental" not in tags_dict["special_traits"]:
            tags_dict["special_traits"].append("elemental")
        tags_dict["special_traits"].append(f"elem_{active_element}")

    metadata = {
        "name": item_name,
        "tier": item_tier,
        "slot": "Weapon",
        "item_type": "Weapon",
        "archetype": arch,
        "mass": base_data.get("mass", "medium"),
        "handedness": eff_handedness,
        "multiplier": base_data["multiplier"],
        "crit_bonus": base_data.get("crit_bonus", 0),
        "init_mod": int(base_data.get("init_mod", 0)),
        "range_band": str(base_data.get("range_band", "melee")),
        "attack_types": list(base_data["attack_types"]),
        "attack_profiles": atk_profiles,
        "damage_types": dmg_types,
        "tags": tags_dict,
        "stat_modifiers": stat_mods
    }
    if active_element and not use_non_combat:
        metadata["element"] = active_element
    if ap_val > 0:
        metadata["armor_penetration"] = ap_val
    if "projectile_type" in base_data:
        metadata["projectile_type"] = base_data["projectile_type"]

    if use_non_combat:
        metadata = make_narrative_metadata(metadata)
    
    res_item = {
        "name": item_name,
        "item_type": "Weapon",
        "slot": "Weapon",
        "effect": serialize_item(metadata),
        "metadata": metadata,
        "slot_cost": 1
    }
    if is_anom_scen and not name:
        res_item = apply_anomalous_incursions_gear_rules(
            res_item,
            scenario=scenario,
            slot="Weapon",
            tier=item_tier,
            private_agency_bonus=private_agency_bonus,
            force_anomalous=force_anomalous,
            force_granted_spell=force_granted_spell,
        )
    elif is_anom_scen and name:
        # Preserve explicit name while still rolling anomalous/non-anomalous rules unless explicitly forced
        explicit_name = item_name.strip()
        eff_force = force_anomalous
        if eff_force is None and "anomalous" in explicit_name.lower():
            eff_force = True
        res_item = apply_anomalous_incursions_gear_rules(
            res_item,
            scenario=scenario,
            slot="Weapon",
            tier=item_tier,
            private_agency_bonus=private_agency_bonus,
            force_anomalous=eff_force,
            force_granted_spell=force_granted_spell,
        )
        clean_exp = explicit_name.replace("[Anomalous]", "").strip()
        if res_item.get("metadata", {}).get("is_anomalous"):
            from mechanics.items.anomalous_gear import ANOMALOUS_ELEMENT_AFFIXES
            elem = str(res_item["metadata"].get("element") or "dark")
            affix_info = ANOMALOUS_ELEMENT_AFFIXES.get(elem, ANOMALOUS_ELEMENT_AFFIXES["dark"])
            prefix = random.choice(affix_info["prefixes"])
            final_w_name = f"[Anomalous] {prefix} {clean_exp}" if not explicit_name.startswith("[Anomalous]") else explicit_name
        else:
            final_w_name = clean_exp
        res_item["name"] = final_w_name
        res_item["metadata"]["name"] = final_w_name
        res_item["effect"] = serialize_item(res_item["metadata"])
    return res_item

def generate_starting_weapons(scenario: str = "fantasy", count: int = 6) -> List[Dict[str, Any]]:
    """Generates procedural starting weapons using the new weapon generation system."""
    return [generate_random_equipment(scenario=scenario, slot="Weapon", tier=3) for _ in range(count)]

def format_equipment_card(metadata: Dict[str, Any]) -> str:
    tier = metadata.get("tier", 3)
    name = metadata.get("name", "Weapon")
    arch = metadata.get("archetype", "weapon").replace("_", " ").title()
    mult = metadata.get("multiplier", 1.0)
    crit = metadata.get("crit_bonus", 0)
    hand = metadata.get("handedness", "1H")
    mass = metadata.get("mass", "medium").title()

    if is_narrative_item(metadata):
        lines = [
            f"**{name}** (Tier {tier})",
            f"**Slot:** Weapon • **Archetype:** {arch}",
            f"**Mass:** {mass} • **Handedness:** {hand}",
            f"🏷️ **Category:** Narrative Item (Cosmetic / Roleplay)",
            f"📖 **Usage:** Flavor, Story & Social Actions (No Combat Stats)"
        ]
        if hand == "2H":
            lines.append("⚠️ *Two-Handed: Held with both hands.*")
        from mechanics.items.tags import get_flat_tag_list
        tags = get_flat_tag_list(metadata)
        if tags:
            tag_badges = " ".join(f"`#{t}`" for t in tags[:6])
            lines.append(f"🏷️ **Tags:** {tag_badges}")
        soc = metadata.get("social_modifiers", {})
        if soc:
            soc_parts = [f"`{val:+d} {stat.upper()}`" for stat, val in soc.items() if val]
            if soc_parts:
                lines.append(f"✨ **Social Presence:** {' '.join(soc_parts)}")
        return "\n".join(lines)
    
    profiles = metadata.get("attack_profiles", {})
    if profiles and len(profiles) > 1:
        prof_parts = [
            f"{atype.title()}: {p['multiplier']}x ({p['damage_type'].title()})"
            for atype, p in profiles.items()
        ]
        modes_str = " • ".join(prof_parts)
    else:
        atk_types = ", ".join(t.title() for t in metadata.get("attack_types", []))
        modes_str = f"{mult}x ({atk_types})"
    
    lines = [
        f"**{name}** (Tier {tier})",
        f"**Slot:** Weapon • **Archetype:** {arch}",
        f"**Mass:** {mass} • **Handedness:** {hand}"
    ]
    if "projectile_type" in metadata:
        lines.append(f"**Ammo/Projectile:** {metadata['projectile_type'].replace('_', ' ').title()}")
    lines.extend([
        f"**Attack Modes:** {modes_str}",
        f"**Crit Bonus:** +{crit}%"
    ])
    if metadata.get("armor_penetration"):
        ap_pct = int(round(metadata["armor_penetration"] * 100))
        lines.append(f"🎯 **Armor Piercing:** Ignores {ap_pct}% of Target DT")
    if hand == "2H":
        lines.append("⚠️ *Two-Handed: Cannot be used with a shield.*")
    elif hand == "Versatile":
        lines.append("🔄 *Versatile: +15% Damage Multiplier & +4% Crit when two-handed (no shield).*")
    granted_sp = metadata.get("granted_spell")
    if isinstance(granted_sp, dict) and granted_sp.get("name"):
        lines.append(f"✨ **Grants Ability (While Equipped):** {granted_sp['name']} ({granted_sp.get('mp_cost', 10)} MP)")
    return "\n".join(lines)
