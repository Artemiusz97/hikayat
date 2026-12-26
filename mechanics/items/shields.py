from __future__ import annotations
import random
from typing import Dict, Any, Optional

from mechanics.items.tags import derive_armor_tags

SHIELD_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "buckler": {
        "dt_model": "additive_v2",
        "mass": "light", "handedness": "1H", "block_chance": 15,
        "block_reduction": 0.40, "defend_dt_bonus": 2, "defend_block_bonus": 10, "init_mod": 0,
        "base_dt": 4, "base_magic_dt": 0, "dt_contribution": 4,
        "type_dt": {"slashing": 2, "pistol_round": -2},
        "base_eva": 4
    },
    "heater_shield": {
        "dt_model": "additive_v2",
        "mass": "medium", "handedness": "1H", "block_chance": 25,
        "block_reduction": 0.40, "defend_dt_bonus": 4, "defend_block_bonus": 15, "init_mod": 0,
        "base_dt": 8, "base_magic_dt": 0, "dt_contribution": 8,
        "type_dt": {"slashing": 2, "bolt": -2, "pistol_round": -2},
        "base_eva": 0
    },
    "tower_shield": {
        "dt_model": "additive_v2",
        "mass": "heavy", "handedness": "1H", "block_chance": 40,
        "block_reduction": 0.40, "defend_dt_bonus": 6, "defend_block_bonus": 20, "init_mod": -4,
        "base_dt": 14, "base_magic_dt": 0, "dt_contribution": 14,
        "type_dt": {"physical": 2, "ballistic": 4, "rifle_round": 2, "pistol_round": 4, "high_caliber_round": -6, "scatter_shot": 2, "arrow": 2},
        "base_eva": -6
    },
    "riot_shield": {
        "dt_model": "additive_v2",
        "mass": "medium", "handedness": "1H", "block_chance": 30,
        "block_reduction": 0.40, "defend_dt_bonus": 5, "defend_block_bonus": 15, "init_mod": -2,
        "base_dt": 10, "base_magic_dt": 0, "dt_contribution": 10,
        "type_dt": {"ballistic": 4, "scatter_shot": 6, "blunt": 4, "pistol_round": 4},
        "base_eva": -2
    },
    "energy_shield": {
        "dt_model": "additive_v2",
        "mass": "light", "handedness": "1H", "block_chance": 35,
        "block_reduction": 0.40, "defend_dt_bonus": 4, "defend_block_bonus": 15, "init_mod": 0,
        "base_dt": 6, "base_magic_dt": 12, "dt_contribution": 6,
        "type_dt": {"energy": 12, "energy_cell": 12, "plasma": 8, "arcane": 2},
        "base_eva": 2
    }
}

NON_COMBAT_SHIELD_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "school_satchel": {
        "dt_model": "additive_v2",
        "mass": "light", "handedness": "1H", "block_chance": 0,
        "base_dt": 0, "base_magic_dt": 0, "dt_contribution": 0, "type_dt": {},
        "base_eva": 1, "stat_modifiers": {"cha": 1}
    },
    "canvas_backpack": {
        "dt_model": "additive_v2",
        "mass": "light", "handedness": "1H", "block_chance": 0,
        "base_dt": 0, "base_magic_dt": 0, "dt_contribution": 0, "type_dt": {},
        "base_eva": 0, "stat_modifiers": {"cha": 1}
    },
    "tote_bag": {
        "dt_model": "additive_v2",
        "mass": "light", "handedness": "1H", "block_chance": 0,
        "base_dt": 0, "base_magic_dt": 0, "dt_contribution": 0, "type_dt": {},
        "base_eva": 1, "stat_modifiers": {"cha": 1}
    },
    "binder_folder": {
        "dt_model": "additive_v2",
        "mass": "light", "handedness": "1H", "block_chance": 0,
        "base_dt": 0, "base_magic_dt": 0, "dt_contribution": 0, "type_dt": {},
        "base_eva": 0, "stat_modifiers": {"per": 1}
    }
}

for arch, data in SHIELD_ARCHETYPES.items():
    data["tags"] = derive_armor_tags(
        armor_class="shield",
        protection_types=["energy", "magical"] if "energy" in arch else ["physical", "ballistic"]
    )

for arch, data in NON_COMBAT_SHIELD_ARCHETYPES.items():
    data["tags"] = derive_armor_tags(
        armor_class="civilian_gear",
        protection_types=["social"],
        special_traits=["bag", "storage", "civilian"]
    )

SCENARIO_SHIELD_AFFIXES: Dict[str, Dict[str, Any]] = {
    "fantasy": {
        "archetype_names": {
            "buckler": ["Duelist's Iron Buckler", "Target Shield", "Round Parry Shield"],
            "heater_shield": ["Knight's Crested Heater", "Armored Heraldic Shield", "Crusader's Heater"],
            "tower_shield": ["Towering Aegis Pavise", "Citadel Wall Shield", "Iron Bastion Shield"],
            "riot_shield": ["Reinforced Iron Pavise", "Infantry Wall Guard", "Phalanx Shield"],
            "energy_shield": ["Runic Arcane Barrier", "Sun-Blessed Aegis", "Prismatic Shield"]
        },
        "prefixes_t3": ["Iron", "Steel", "Stout", "Hardened", "Honed", "Apprentice's", "Sturdy"],
        "prefixes_t2": ["Runic", "Gilded", "Mithril", "Moonlit", "Spell-Forged", "Aegis-Bound"],
        "prefixes_t1": ["Sunfire", "Dragon-Forged", "Celestial", "Abyssal-Bound", "God-King's"],
        "suffixes_t2": ["of Warding", "of the Guardian", "of Deflection", "of Fortitude", "of the Bastion"],
        "suffixes_t1": ["of the Dragon Slayer", "of Divine Aegis", "of the Unbroken Fortress", "of Absolute Protection"]
    },
    "steampunk": {
        "archetype_names": {
            "buckler": ["Brass-Rimmed Parrying Buckler", "Clockwork Deflector Disc", "Rivet-Bound Roundel"],
            "heater_shield": ["Boiler-Plate Heater Shield", "Riveted Brass Pavise", "Aeronaut's Deflection Shield"],
            "tower_shield": ["Steam-Vented Bulkhead Shield", "Hydraulic Pressure Barricade", "Ironclad Siege Mantlet"],
            "riot_shield": ["Copper-Reinforced Trench Barrier", "Machinist's Blast Pavise", "Stoker's Iron Shutter"],
            "energy_shield": ["Galvanic Arc-Deflector", "Voltaic Induction Barrier", "Aether-Charged Repulsor"]
        },
        "prefixes_t3": ["Brass-Rimmed", "Copper-Wired", "Machinist's", "Steam-Vented", "Rivet-Bound", "Standard"],
        "prefixes_t2": ["Galvanic", "Aether-Tuned", "Pneumatic", "Boiler-Forged", "Voltaic", "Clockwork-Laced"],
        "prefixes_t1": ["Perpetual-Motion", "Grand Victorian", "Tesla's Masterwork", "Dreadnought's", "Aether-Sovereign's"],
        "suffixes_t2": ["of the Piston", "of Steam Exhaust", "of Copper Induction", "of Cogwheel Deflection"],
        "suffixes_t1": ["of Endless Pressure", "of the Brass Sovereign", "of Aetheric Synthesis", "of the Iron Leviathan"]
    },
    "cyberpunk": {
        "archetype_names": {
            "buckler": ["Tactical Wrist-Mounted Buckler", "Micro-Barrier Kinetic Disc", "Chrome Parry Disc"],
            "heater_shield": ["Ballistic Polymer Shield", "Enforcer Tactical Wedge", "Armored Wedge Barrier"],
            "tower_shield": ["Heavy SWAT Mobile Barricade", "Titanium Enforcer Wall", "Breaching Mantlet"],
            "riot_shield": ["Polycarbonate Tactical Riot Shield", "Mil-Spec Blast Shield", "Crowd-Control Barrier"],
            "energy_shield": ["Hard-Light Holographic Aegis", "Overclocked Kinetic Barrier", "Nano-Grid Deflector"]
        },
        "prefixes_t3": ["Street-Grade", "Mil-Spec", "Carbon-Weave", "Chrome", "Reinforced", "Standard-Issue"],
        "prefixes_t2": ["Overclocked", "Smart-Linked", "High-Frequency", "Sub-Dermal", "Nanite-Laced", "Thermal-Chambered"],
        "prefixes_t1": ["Arasaka Prototype", "Black-ICE", "Zero-Day", "Militech Apex", "Ghost-Protocol", "Hyper-Threaded"],
        "suffixes_t2": ["of Kinetic Dampening", "of Recoil-Absorption", "of the Netrunner", "of Target-Lock"],
        "suffixes_t1": ["of Cyber-Dominance", "of Impenetrable ICE", "of the Apex Syndicate", "of Total Defense"]
    },
    "nuclear_post_apocalypse": {
        "archetype_names": {
            "buckler": ["Hubcap Parrying Buckler", "Saucepan Lid Buckler", "Spiked Trash-Can Lid"],
            "heater_shield": ["Welded Stop-Sign Shield", "Car-Hood Angled Shield", "Scrap-Metal Wedge"],
            "tower_shield": ["Welded Car-Door Tower Shield", "Corrugated Tin Barricade", "Heavy Oil-Drum Mantlet"],
            "riot_shield": ["Reinforced Highway Sign Shield", "Barbed-Wire Riot Board", "Tire-Tread Fragment Shield"],
            "energy_shield": ["Sparking Rad-Siphon Barrier", "Mutant-Core Glowing Aegis", "Tesla Scrap-Coil Field"]
        },
        "prefixes_t3": ["Scrap-Metal", "Rusty", "Jury-Rigged", "Weathered", "Makeshift", "Spiked", "Lead-Lined"],
        "prefixes_t2": ["Rad-Hardened", "Bio-Toxic", "Reinforced-Steel", "Wasteland-Master", "Gamma-Tuned", "Spike-Studded"],
        "prefixes_t1": ["Doomsday", "Nuclear-Winter", "Alpha-Mutant", "Apex-Scavenger", "God-Corpse", "Irradiated"],
        "suffixes_t2": ["of the Scavenger", "of Rust & Ruin", "of the Raider", "of the Fallout Shelter"],
        "suffixes_t1": ["of Total Extinction", "of the Wasteland Tyrant", "of the Radioactive Storm", "of Endless Survival"]
    },
    "sci_fi": {
        "archetype_names": {
            "buckler": ["Mag-Pulse Kinetic Buckler", "Sub-Compact Deflector Disc", "Nano-Alloy Wrist Disc"],
            "heater_shield": ["Composite Tactical Aegis", "Vanguard Kinetic Wedge", "Polymer Fleet Shield"],
            "tower_shield": ["Deployable Heavy Drop-Barrier", "Titanium Dreadnought Mantlet", "Orbital Marine Wall"],
            "riot_shield": ["Transparent Nanite Riot Shield", "Plasma Dispersion Guard", "Colony Security Barrier"],
            "energy_shield": ["Plasma-Field Deflector", "Quantum-Phase Barrier Shield", "Tachyon Repulsor Aegis"]
        },
        "prefixes_t3": ["Titanium", "Composite", "Field", "Standard-Issue", "Carbon-Alloy", "Ceramic"],
        "prefixes_t2": ["Overcharged", "Plasma-Infused", "Hyper-Coil", "Nanite-Lined", "Quantum-Phase", "Cryo-Cooled"],
        "prefixes_t1": ["Supernova", "Singularity", "Antimatter", "Chrono-Phase", "Omni-Core", "Dark-Energy"],
        "suffixes_t2": ["of the Vanguard", "of Phase-Shift", "of the Orbital Marine", "of Deflection"],
        "suffixes_t1": ["of Stellar Superiority", "of the Singularity Core", "of Cosmic Fortification", "of Absolute Zero"]
    },
    "dark_fantasy": {
        "archetype_names": {
            "buckler": ["Skull-Faced Iron Buckler", "Grave-Robber's Target", "Bloodied Round Shield"],
            "heater_shield": ["Cursed Black-Iron Heater", "Defiled Tombstone Shield", "Inquisitor's Iron Cross Shield"],
            "tower_shield": ["Crypt-Door Tower Shield", "Abyssal Great-Pavise", "Bone-Lined Sanguine Wall"],
            "riot_shield": ["Torturer's Spiked Iron Shutter", "Blighted Wooden Pavise", "Blackened Executioner Guard"],
            "energy_shield": ["Eldritch Hex-Ward Barrier", "Soul-Drain Spectral Aegis", "Abyssal Shroud Deflector"]
        },
        "prefixes_t3": ["Blood-Stained", "Weathered", "Grim", "Jagged", "Ashen", "Roughspun", "Grave-Dug"],
        "prefixes_t2": ["Hex-Forged", "Cursed", "Grave-Tainted", "Sanguine", "Blight-Edged", "Bone-Carved", "Shadow-Veiled"],
        "prefixes_t1": ["Eldritch", "Abyssal-Vein", "Death-Lord's", "Cataclysmic", "Blood-Pact", "Marrow-Forged"],
        "suffixes_t2": ["of Torment", "of the Pale Moon", "of the Grave", "of Weeping Shadow", "of Hex-Binding"],
        "suffixes_t1": ["of Eternal Damnation", "of the Abyssal Void", "of Endless Agony", "of the Desolate Bastion"]
    },
    "high_school": {
        "archetype_names": {
            "school_satchel": ["Leather School Satchel", "Classic Briefcase Satchel", "Vintage Student Satchel"],
            "canvas_backpack": ["Canvas Student Backpack", "Varsity Daypack", "Reinforced Bookbag"],
            "tote_bag": ["Cotton Library Tote Bag", "Pastel Shoulder Tote", "Art Club Canvas Tote"],
            "binder_folder": ["Hardcover Ring Binder", "Student Council File Portfolio", "Organized Study Binder"]
        },
        "prefixes_t3": ["Standard", "Student", "Clean", "Campus", "Everyday", "Casual", "School"],
        "prefixes_t2": ["Varsity", "Tailored", "Customized", "Honors", "Trendy", "Preppy", "Club-Captain's"],
        "prefixes_t1": ["Student Council President's", "Valedictorian's", "Championship", "Festival Champion's", "Campus Legend's"],
        "suffixes_t2": ["of the Study Group", "of Friendship", "of Style", "of Youth", "of the Honor Roll"],
        "suffixes_t1": ["of Everlasting Memories", "of the Grand Festival", "of Pure Dedication", "of the Campus Legend"]
    },
    "slice_of_life": {
        "archetype_names": {
            "buckler": ["Heavy Stainless Serving Tray", "Alloy Trash-Can Lid", "Padded Boxing Focus Mitt"],
            "heater_shield": ["Reinforced Courier Messenger Bag", "Hardshell Acoustic Guitar Case", "Heavy Steel Street-Sign"],
            "tower_shield": ["Heavy Rolling Café Menu Board", "Reinforced Delivery Hand-Truck", "Solid Oak Bar-Table Top"],
            "riot_shield": ["Polycarbonate Bouncer's Guard", "Armored Security Briefcase", "Heavy Acrylic Display Guard"],
            "energy_shield": ["High-Lumen Strobe Blinder Rig", "Ultrasonic Acoustic Deterrent", "Magnetic Deflection Vest-Pack"],
            "school_satchel": ["Leather Crossbody Messenger Bag", "Vintage Detective Satchel", "Weatherproof Courier Bag"],
            "canvas_backpack": ["Roll-Top Bike Courier Backpack", "Padded Camera Gear Rucksack", "Commuter Canvas Daypack"],
            "tote_bag": ["Heavy Vinyl Record Tote", "Organic Market Canvas Tote", "Boutique Shopping Tote"],
            "binder_folder": ["Leather-Bound Case File Dossier", "Freelancer's Client Portfolio", "Hardcover Press Clipboard"]
        },
        "prefixes_t3": ["Everyday", "Downtown", "Streetwise", "Vintage", "Sturdy", "Casual", "Commuter"],
        "prefixes_t2": ["Custom", "Heavy-Duty", "Bespoke", "Nightlife", "Reinforced", "Weatherproof", "Prime"],
        "prefixes_t1": ["Metropolitan", "Unstoppable", "Legendary", "Kingpin's", "Gold-Label", "Masterwork"],
        "suffixes_t2": ["of the Night Shift", "of the Back Alley", "of Street Cred", "of the Hustle", "of Deflection"],
        "suffixes_t1": ["of the City Legend", "of Untouchable Style", "of the Urban Dragon", "of the Sleepless City"]
    }
}

def normalize_shield_scenario(scenario: str) -> str:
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

def generate_random_equipment(scenario: str = "fantasy", slot: str = "Shield", tier: Optional[int] = None, archetype: Optional[str] = None) -> Dict[str, Any]:
    from mechanics.items.equipment.tables import LEGACY_TIER_TO_DUAL_AXIS
    from mechanics.items.equipment.metadata import roll_enchantment_tier, roll_quality_tier
    from mechanics.items.synthesizer import synthesize_shield, wrap_metadata_as_item

    if tier in (1, 2, 3):
        q_tier, e_tier = LEGACY_TIER_TO_DUAL_AXIS.get(tier, ("standard", "none"))
    else:
        q_tier = roll_quality_tier()
        e_tier = roll_enchantment_tier(scenario=scenario)

    metadata = synthesize_shield(
        archetype,
        scenario=scenario,
        slot=slot or "Shield",
        quality_tier=q_tier,
        enchantment_tier=e_tier,
    )
    return wrap_metadata_as_item(metadata)

def format_equipment_card(metadata: Dict[str, Any]) -> str:
    tier = metadata.get("tier", 3)
    name = metadata.get("name", "Shield")
    arch = metadata.get("archetype", "shield").replace("_", " ").title()
    base_dt = metadata.get("base_dt", metadata.get("dt_contribution", 0))
    block = metadata.get("block_chance", 0)
    type_dt = metadata.get("type_dt", {})
    base_eva = metadata.get("base_eva", metadata.get("stat_modifiers", {}).get("eva", 0))
    
    type_dt_str = ", ".join(f"{k.title()}: {v}" for k, v in type_dt.items()) or "None"
    eva_str = f" • **EVA Mod:** {base_eva:+d}%" if base_eva != 0 else ""
    
    lines = [
        f"**{name}** (Tier {tier})",
        f"**Slot:** Shield • **Archetype:** {arch}{eva_str}",
        f"**Block Chance:** {block}% (40% Reduction) • **Base DT:** {base_dt}",
        f"**Type DT:** {type_dt_str}"
    ]
    return "\n".join(lines)
