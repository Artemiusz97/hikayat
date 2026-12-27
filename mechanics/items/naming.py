"""Compositional, scenario-aware item naming engine and shop deduplicator (Layer 2).

Pure Layer-2 module: imports only from `content.scenario_data`,
`mechanics.items.equipment.tables`, and the Python standard library.
Never imports from `mechanics.items.synthesizer`, `db/`, `services/`, `api/`, or `fastapi`.
"""
from __future__ import annotations

import json
import random
import re
from typing import Any, Collection, Dict, List, Mapping, Optional, Tuple

from content.scenario_data import (
    is_anomalous_incursions_scenario,
    is_magic_enabled_scenario,
    resolve_scenario_key,
    resolve_tag_keys,
)
from mechanics.items.equipment.tables import (
    ENCHANTMENT_TIER_ALIASES,
    LEGACY_TIER_TO_DUAL_AXIS,
    QUALITY_TIER_ALIASES,
    get_tier_display_label,
)
from mechanics.system.elements import (
    resolve_anomalous_element_key,
    resolve_theme_key,
)

# -----------------------------------------------------------------------------
# 1. Scenario Vocabulary Tables (All 9 Theme Families + Isekai)
# -----------------------------------------------------------------------------

_COMMON_WEAPON_PATTERNS: Dict[str, Tuple[str, ...]] = {
    "arming_sword": ("Arming Sword", "Knightly Sidearm", "Broad-Bladed Sword"),
    "sword": ("Arming Sword", "Broad-Bladed Sword", "Duelist's Blade"),
    "shortsword": ("Shortsword", "Close-Quarters Blade", "Gladius"),
    "bastard_sword": ("Bastard Sword", "Hand-and-a-Half Sword", "War-Blade"),
    "longsword": ("Longsword", "Two-Handed Longsword", "Knightly Longblade"),
    "greatsword": ("Greatsword", "Zweihander", "Montante"),
    "dagger": ("Dagger", "Rondel Dagger", "Stiletto"),
    "rapier": ("Rapier", "Swept-Hilt Rapier", "Estoc"),
    "katana": ("Katana", "Curved Tachi", "Folded Blade"),
    "warhammer": ("Warhammer", "Crow's-Beak Hammer", "Armored Maul"),
    "mace": ("Flanged Mace", "Battle Mace", "Ribbed Cudgel"),
    "axe": ("Bearded Axe", "War Hatchet", "Battle Axe"),
    "cleaver": ("Heavy Cleaver", "Butcher's Chopper", "War Cleaver"),
    "baton": ("Truncheon", "Guard Baton", "Hardwood Cudgel"),
    "fist_weapon": ("Knuckle-Duster", "Spiked Cestus", "Weighted Gauntlet"),
    "whip": ("Plaited Lash", "Braided Whip", "Hunting Whip"),
    "throwing": ("Throwing Knife", "Weighted Dart", "Balanced Kunai"),
    "spear": ("Ash-Shaft Spear", "Boar Spear", "Leaf-Bladed Lance"),
    "polearm": ("Halberd", "Billhook", "Glaive"),
    "pollaxe": ("Pollaxe", "Lucerne Hammer", "Ravensbeak Pollaxe"),
    "bow": ("Recurve Bow", "Longbow", "Hunting Bow"),
    "crossbow": ("Windlass Crossbow", "Heavy Arbalest", "Repeating Crossbow"),
    "pistol": ("Flintlock Pistol", "Duelling Pistol", "Wheel-Lock Sidearm"),
    "revolver": ("Pepperbox Revolver", "Six-Chamber Pistol", "Wheel-Lock Revolver"),
    "submachinegun": ("Volley Carbine", "Multi-Barrel Carbine", "Repeating Repeater"),
    "musket": ("Bayonet Musket", "Rifled Fusil", "Long-Barrelled Musket"),
    "rifle": ("Long Rifle", "Sharpshooter's Carbine", "Rifled Musket"),
    "shotgun": ("Blunderbuss", "Coach Scattergun", "Double-Barrelled Scattergun"),
    "machinegun": ("Crank-Driven Volley Gun", "Rotary Repeater", "Heavy Suppression Gun"),
    "railgun": ("Arc-Rail Cannon", "Coil-Driver Rifle", "Hyper-Velocity Lance"),
    "flamethrower": ("Alchemical Projector", "Pyre-Tank Lance", "Thermal Igniter"),
    "explosive": ("Powder Satchel", "Blast Charge", "Demolition Grenade"),
    "wand": ("Focus Wand", "Carved Rod", "Channeling Wand"),
    "staff": ("Quarterstaff", "Channeling Staff", "Arcane Stave"),
    "improvised": ("Iron Crowbar", "Heavy Pipe", "Bound Cudgel"),
}

_MODERN_FIREARM_PATTERNS: Dict[str, Tuple[str, ...]] = {
    "pistol": ("9mm Service Pistol", "Bureau Sidearm", "Compact Handgun"),
    "revolver": (".357 Service Revolver", "Snub-Nose Revolver", "Heavy Six-Shooter"),
    "submachinegun": ("9mm Tactical SMG", "Compact PDW", "Submachine Carbine"),
    "musket": ("Bayonet Service Carbine", "Long-Barrelled Rifle", "Ceremonial Fusil"),
    "rifle": ("5.56mm Marksman Rifle", "Designated Carbine", "Precision Rifle"),
    "shotgun": ("12-Gauge Combat Shotgun", "Breaching Pump Shotgun", "Tactical Scattergun"),
    "machinegun": ("Squad Automatic LMG", "Belt-Fed Support Gun", "Suppression Machinegun"),
    "baton": ("Collapsible Baton", "Riot Tonfa", "Telescopic Baton"),
    "dagger": ("Combat Knife", "Karambit", "Trench Knife"),
    "katana": ("Carbon-Steel Katana", "Tactical Wakizashi", "Urban Tachi"),
    "fist_weapon": ("Weighted Knuckles", "Reinforced CQC Wraps", "Tactical Cestus"),
}

_SCIFI_WEAPON_PATTERNS: Dict[str, Tuple[str, ...]] = {
    **_MODERN_FIREARM_PATTERNS,
    "pistol": ("Pulse Sidearm", "Mag-Rail Pistol", "Orbital Service Pistol"),
    "revolver": ("Heavy Gyro-Revolver", "Mag-Slug Revolver", "Six-Shot Sidearm"),
    "rifle": ("Gauss Marksman Rifle", "Flechette Carbine", "Pulse Battle Rifle"),
    "shotgun": ("Flechette Scattergun", "Breach Plasma-Shotgun", "Kinetic Riot Gun"),
    "railgun": ("Hyper-Velocity Railgun", "Coilgun Lance", "Anti-Armor Rail Rifle"),
    "flamethrower": ("Plasma Torch Projector", "Thermal Lance", "Fusion Incinerator"),
    "wand": ("Psi-Emitter Wand", "Harmonic Focus Rod", "Neural Conduit"),
    "staff": ("Resonance Stave", "Psi-Amplifier Staff", "Telemetry Conduit Staff"),
}

_STEAMPUNK_WEAPON_PATTERNS: Dict[str, Tuple[str, ...]] = {
    **_COMMON_WEAPON_PATTERNS,
    "pistol": ("Flintlock Revolver", "Brass Repeating Pistol", "Clockwork Derringer"),
    "revolver": ("Six-Chamber Brass Revolver", "Percussion Revolver", "Clockwork Six-Shooter"),
    "rifle": ("Steam-Assisted Rifle", "Pneumatic Marksman Carbine", "Rifled Repeater"),
    "shotgun": ("Double-Barrelled Coach Gun", "Brass Blunderbuss", "Trench Scattergun"),
    "railgun": ("Voltaic Arc-Rifle", "Coil-Wound Discharge Gun", "Galvanic Cannon"),
    "flamethrower": ("Pressurized Igniter", "Boiler-Tank Flamer", "Naphtha Projector"),
    "wand": ("Aether-Coil Rod", "Brass Tuning Wand", "Filament Focus"),
    "staff": ("Aetheric Regulator Staff", "Copper-Coiled Stave", "Artificer's Rod"),
}

_POSTAPOC_WEAPON_PATTERNS: Dict[str, Tuple[str, ...]] = {
    **_MODERN_FIREARM_PATTERNS,
    "pistol": ("9mm Salvaged Pistol", "Wasteland Sidearm", "Milled Scrap Handgun"),
    "revolver": (".357 Scrap Revolver", "Pipe-Frame Six-Shooter", "Reclaimed Revolver"),
    "rifle": ("Bolt-Action Scrap Rifle", "Salvaged Carbine", "Jury-Rigged Marksman Rifle"),
    "shotgun": ("Sawed-Off Scattergun", "Pipe-Action Shotgun", "Wasteland Trench Gun"),
    "arming_sword": ("Leaf-Spring Machete", "Scrap-Forged Blade", "Rebar Shortsword"),
    "axe": ("Crash Hatchet", "Salvaged Cleaver-Axe", "Split-Gear Tomahawk"),
    "warhammer": ("Rebar Sledge", "Concrete-Breaker Maul", "Piston Warhammer"),
}

SCENARIO_NAMING_VOCAB: Dict[str, Dict[str, Any]] = {
    "fantasy": {
        "makers": ("Toledo", "Highmark", "Valen", "Ironhold", "Oakhaven", "Solace"),
        "materials": {
            "metal": {"crude": ("Iron", "Bog-Iron"), "standard": ("Steel", "Tempered Steel"), "fine": ("Blue-Steel", "Folded Steel"), "masterwork": ("Damascus", "Silver-Inlaid Steel")},
            "firearm": {"crude": ("Iron", "Cast-Iron"), "standard": ("Blued-Steel", "Walnut-Stock"), "fine": ("Engraved Steel", "Gilded Brass"), "masterwork": ("Damascus", "Master-Proofed Steel")},
            "wood": {"crude": ("Ash", "Pine"), "standard": ("Yew", "Seasoned Oak"), "fine": ("Heartwood", "Rowan"), "masterwork": ("Elderwood", "Ironwood")},
            "leather": {"crude": ("Rawhide", "Split-Hide"), "standard": ("Boiled Leather", "Cured Hide"), "fine": ("Supple Calfskin", "Tooled Leather"), "masterwork": ("Cuir-Bouilli", "Royal Hide")},
            "cloth": {"crude": ("Homespun", "Coarse Linen"), "standard": ("Linen", "Milled Wool"), "fine": ("Velvet", "Fine Wool"), "masterwork": ("Cashmere", "Royal Silk")},
            "synthetic": {"crude": ("Horn", "Canvas"), "standard": ("Enamel", "Burnished Alloy"), "fine": ("Silvered", "Filigree"), "masterwork": ("Platinum", "Gilded Silk")},
        },
        "patterns": _COMMON_WEAPON_PATTERNS,
    },
    "dark_fantasy": {
        "makers": ("Ravenmoor", "Ashfort", "Duskwell", "Morholt", "Barrowgate", "Vespera"),
        "materials": {
            "metal": {"crude": ("Bog-Iron", "Pitted Iron"), "standard": ("Blackened Steel", "Ash-Tempered Steel"), "fine": ("Cold-Forged Steel", "Blood-Quenched Steel"), "masterwork": ("Obsidian-Edged Steel", "Damascus")},
            "firearm": {"crude": ("Pitted Iron", "Rust-Iron"), "standard": ("Black-Steel", "Dark Walnut"), "fine": ("Etched Black-Steel", "Pewter-Inlaid"), "masterwork": ("Grave-Forged Damascus", "Silver-Proofed")},
            "wood": {"crude": ("Charred Pine", "Dry Ash"), "standard": ("Blackthorn", "Bog-Oak"), "fine": ("Pale Yew", "Ebony"), "masterwork": ("Grave-Yew", "Heart-Ebony")},
            "leather": {"crude": ("Tattered Hide", "Stained Leather"), "standard": ("Smoked Hide", "Darkened Leather"), "fine": ("Oiled Calfskin", "Black Hide"), "masterwork": ("Night-Cured Hide", "Vellum-Trimmed Leather")},
            "cloth": {"crude": ("Sackcloth", "Ashen Linen"), "standard": ("Mourning Wool", "Dark Linen"), "fine": ("Charcoal Broadcloth", "Velvet"), "masterwork": ("Sable Cashmere", "Funeral Silk")},
            "synthetic": {"crude": ("Bone", "Slate"), "standard": ("Tarnished Silver", "Pewter"), "fine": ("Onyx", "Etched Silver"), "masterwork": ("Obsidian", "Blackened Silver")},
        },
        "patterns": _COMMON_WEAPON_PATTERNS,
    },
    "isekai": {
        "makers": ("Aethelgard", "Silvercrown", "Moonbrook", "Starfall", "Valkyrie-Guild", "Sovereign"),
        "materials": {
            "metal": {"crude": ("Guild-Iron", "Bronze"), "standard": ("Guild Steel", "Tempered Steel"), "fine": ("Silvered Steel", "Mithril-Trimmed"), "masterwork": ("Mithril-Alloy", "Orichalcum-Edged")},
            "firearm": {"crude": ("Guild-Iron", "Brass"), "standard": ("Blued-Steel", "Milled Alloy"), "fine": ("Silver-Inlaid", "Precision Steel"), "masterwork": ("Mithril-Bored", "Orichalcum-Frame")},
            "wood": {"crude": ("Birch", "Ash"), "standard": ("Silver-Oak", "Yew"), "fine": ("Moonwood", "Spirit-Cedar"), "masterwork": ("World-Tree Ash", "Star-Yew")},
            "leather": {"crude": ("Boar-Hide", "Rough Hide"), "standard": ("Cured Wyvern-Hide", "Guild Leather"), "fine": ("Supple Beast-Hide", "Tooled Leather"), "masterwork": ("Drake-Scale Leather", "Sovereign Hide")},
            "cloth": {"crude": ("Traveler's Linen", "Homespun"), "standard": ("Guild Wool", "Fine Cotton"), "fine": ("Elven-Weave", "Tailored Silk"), "masterwork": ("Star-Silk", "Royal Cashmere")},
            "synthetic": {"crude": ("Copper", "Resin"), "standard": ("Guild Silver", "Crystal-Inlaid"), "fine": ("Star-Silver", "Moonstone"), "masterwork": ("Orichalcum", "Celestial Platinum")},
        },
        "patterns": _COMMON_WEAPON_PATTERNS,
    },
    "steampunk": {
        "makers": ("Whitmore", "Brasswell", "Cogsworth", "Alderney", "Pendleton", "Barrow & Sons"),
        "materials": {
            "metal": {"crude": ("Cast-Iron", "Pig-Iron"), "standard": ("Riveted Steel", "Brass-Trimmed Steel"), "fine": ("Clockwork Steel", "Gilded Brass"), "masterwork": ("Damascus", "Sheffield Crucible Steel")},
            "firearm": {"crude": ("Cast-Iron", "Rough Brass"), "standard": ("Brass", "Blued-Steel"), "fine": ("Engraved Brass", "Nickel-Plated Steel"), "masterwork": ("Sheffield Blued-Steel", "Precision Brass-Frame")},
            "wood": {"crude": ("Pine", "Rough Walnut"), "standard": ("Walnut", "Oiled Mahogany"), "fine": ("Burled Walnut", "Rosewood"), "masterwork": ("Lacquered Ebony", "Inlaid Mahogany")},
            "leather": {"crude": ("Oiled Hide", "Split-Leather"), "standard": ("Vulcanized Leather", "Saddle Leather"), "fine": ("Burnished Calfskin", "Brass-Buckled Hide"), "masterwork": ("Coach-Grade Leather", "Cordovan")},
            "cloth": {"crude": ("Coarse Canvas", "Plain Twill"), "standard": ("Tweed", "Gabardine"), "fine": ("Herringbone Wool", "Worsted Wool"), "masterwork": ("Cashmere", "Savile Silk")},
            "synthetic": {"crude": ("Tin", "Copper"), "standard": ("Burnished Brass", "Copper-Alloy"), "fine": ("Silver-Plate", "Chrono-Brass"), "masterwork": ("Gilded Platinum", "Precision Nickel-Alloy")},
        },
        "patterns": _STEAMPUNK_WEAPON_PATTERNS,
    },
    "cyberpunk": {
        "makers": ("Kuroda", "Vektor-Dynamics", "Takahashi", "Kestrel", "Sato-Works", "Aegis-Sec"),
        "materials": {
            "metal": {"crude": ("Rebar-Steel", "Stamped Alloy"), "standard": ("Carbon-Steel", "Brushed Alloy"), "fine": ("Monosteel", "Titanium-Edged"), "masterwork": ("Titanium", "Tungsten-Carbide")},
            "firearm": {"crude": ("Stamped Alloy", "Scrap-Polymer"), "standard": ("Polymer", "Polymer-Steel"), "fine": ("Cerakote Alloy", "Carbon-Composite"), "masterwork": ("Titanium", "Custom CNC Alloy")},
            "wood": {"crude": ("Plywood", "Resin"), "standard": ("Laminated Polymer", "Composite"), "fine": ("Carbon-Weave", "Anodized Alloy"), "masterwork": ("Graphene-Core", "Titanium-Composite")},
            "leather": {"crude": ("Cracked Synth-Hide", "Vinyl"), "standard": ("Synth-Leather", "Ballistic Nylon"), "fine": ("Aramid-Lined Leather", "Nanosilk Hide"), "masterwork": ("Ballistic Calfskin", "Reactive Synth-Hide")},
            "cloth": {"crude": ("Poly-Cotton", "Nylon"), "standard": ("Ripstop Nylon", "Cotton-Blend"), "fine": ("Aramid-Weave", "Tech-Gabardine"), "masterwork": ("Nanosilk", "Cashmere-Aramid")},
            "synthetic": {"crude": ("Plastic", "Scrap-Polymer"), "standard": ("Polymer", "Anodized Aluminum"), "fine": ("Carbon-Fiber", "Brushed Chrome"), "masterwork": ("Graphene", "Titanium-Mesh")},
        },
        "patterns": _MODERN_FIREARM_PATTERNS,
    },
    "sci_fi": {
        "makers": ("Helios", "Hyperion", "Aegis-Core", "Nova-Works", "Orion-Fab", "Valkyrie-Orbital"),
        "materials": {
            "metal": {"crude": ("Salvaged Plasteel", "Low-Grade Alloy"), "standard": ("Plasteel", "Titanium-Alloy"), "fine": ("Ceramite", "Aero-Titanium"), "masterwork": ("Neutronium-Laced Alloy", "Hyper-Titanium")},
            "firearm": {"crude": ("Polymer-Scrap", "Stamped Plasteel"), "standard": ("Composite", "Polymer-Alloy"), "fine": ("Ceramite", "Thermal-Alloy"), "masterwork": ("Cryo-Milled Titanium", "Zero-G Alloy")},
            "wood": {"crude": ("Resin", "Composite"), "standard": ("Carbon-Polymer", "Synth-Timber"), "fine": ("Aero-Composite", "Carbon-Lattice"), "masterwork": ("Graphene-Weave", "Crystalline Polymer")},
            "leather": {"crude": ("Bio-Vinyl", "Rough Synth"), "standard": ("Vac-Hide", "Flight Leather"), "fine": ("Thermal-Weave Hide", "Star-Calfskin"), "masterwork": ("Pressure-Sealed Hide", "Nano-Leather")},
            "cloth": {"crude": ("Deck-Cotton", "Poly-Weave"), "standard": ("Nanofiber", "Thermal-Twill"), "fine": ("Orbital Silk", "Phase-Weave"), "masterwork": ("Zero-G Cashmere", "Sovereign Nanoweave")},
            "synthetic": {"crude": ("Resin", "Alloy"), "standard": ("Plasteel", "Ceramite"), "fine": ("Titanium-Composite", "Aero-Carbon"), "masterwork": ("Hyper-Titanium", "Singularity Alloy")},
        },
        "patterns": _SCIFI_WEAPON_PATTERNS,
    },
    "nuclear_post_apocalypse": {
        "makers": ("Vault-7", "Red-Mesa", "Iron-Ditch", "Rustworks", "Beacon-Six", "Cinder-Depot"),
        "materials": {
            "metal": {"crude": ("Scrap-Iron", "Rusted Rebar"), "standard": ("Salvaged Steel", "Spring-Steel"), "fine": ("Tool-Steel", "Pre-War Alloy"), "masterwork": ("Pre-War Titanium", "Crucible Steel")},
            "firearm": {"crude": ("Pipe-Steel", "Scrap-Alloy"), "standard": ("Milled Steel", "Park-Finished Steel"), "fine": ("Pre-War Polymer", "Refurbished Steel"), "masterwork": ("Vault-Grade Alloy", "Pre-War Chrome")},
            "wood": {"crude": ("Splintered Pine", "Driftwood"), "standard": ("Seasoned Ash", "Oiled Walnut"), "fine": ("Hardwood", "Pre-War Walnut"), "masterwork": ("Lacquered Walnut", "Ironwood")},
            "leather": {"crude": ("Patchwork Hide", "Scrap-Leather"), "standard": ("Road-Leather", "Braided Hide"), "fine": ("Heavy Saddle-Hide", "Rad-Tanned Leather"), "masterwork": ("Pre-War Flight Hide", "Vault Calfskin")},
            "cloth": {"crude": ("Tattered Canvas", "Patchwork Cotton"), "standard": ("Heavy Canvas", "Oilcloth"), "fine": ("Waxed Gabardine", "Reinforced Wool"), "masterwork": ("Vault-Weave Cashmere", "Pre-War Gabardine")},
            "synthetic": {"crude": ("Scrap-Tin", "Bakelite"), "standard": ("Lead-Lined Polymer", "Canvas"), "fine": ("Vulcanized Rubber", "Pre-War Alloy"), "masterwork": ("Hermetic Titanium", "Vault-Seal Composite")},
        },
        "patterns": _POSTAPOC_WEAPON_PATTERNS,
    },
    "high_school": {
        "makers": ("Ginza", "Shibuya", "Aoyama", "Kiyosumi", "Seiran", "Sakuragi"),
        "materials": {
            "metal": {"crude": ("Tin-Alloy", "Aluminum"), "standard": ("Brushed Aluminum", "Stainless Steel"), "fine": ("Machined Brass", "Chrome-Steel"), "masterwork": ("Titanium", "Artisan Steel")},
            "firearm": {"crude": ("Plastic", "Die-Cast Alloy"), "standard": ("Polymer", "Steel"), "fine": ("Match Alloy", "Blued-Steel"), "masterwork": ("Custom CNC Alloy", "Titanium")},
            "wood": {"crude": ("Pine", "Plywood"), "standard": ("Spruce", "Maple"), "fine": ("Seasoned Rosewood", "Cedar"), "masterwork": ("Master-Grade Spruce", "Ebony")},
            "leather": {"crude": ("Faux-Leather", "Vinyl"), "standard": ("Cured Leather", "Saddle Leather"), "fine": ("Supple Calfskin", "Full-Grain Leather"), "masterwork": ("Bridle Leather", "Italian Calfskin")},
            "cloth": {"crude": ("Cotton", "Polyester"), "standard": ("Cotton-Blend", "Wool-Blend"), "fine": ("Combed Wool", "Gabardine"), "masterwork": ("Cashmere", "Fine Merino")},
            "synthetic": {"crude": ("Acrylic", "Resin"), "standard": ("Polycarbonate", "Graphite"), "fine": ("Acetate", "Carbon-Graphite"), "masterwork": ("Titanium-Acetate", "Sapphire-Glass")},
        },
        "patterns": _COMMON_WEAPON_PATTERNS,
    },
    "slice_of_life": {
        "makers": ("Aoyama", "Ginza", "Kiyosumi", "Daikanyama", "Harajuku", "Kobe-Craft"),
        "materials": {
            "metal": {"crude": ("Aluminum", "Stamped Steel"), "standard": ("Stainless Steel", "Brass"), "fine": ("Brushed Brass", "Sterling Silver"), "masterwork": ("Artisan Silver", "Titanium")},
            "firearm": {"crude": ("Polymer", "Alloy"), "standard": ("Steel", "Polymer"), "fine": ("Precision Steel", "Alloy"), "masterwork": ("Custom Alloy", "Titanium")},
            "wood": {"crude": ("Pine", "Birch"), "standard": ("Spruce", "Oak"), "fine": ("Cherrywood", "Walnut"), "masterwork": ("Hand-Rubbed Walnut", "Rosewood")},
            "leather": {"crude": ("Faux-Leather", "Canvas-Trim"), "standard": ("Cured Leather", "Suede"), "fine": ("Full-Grain Leather", "Calfskin"), "masterwork": ("Artisan Bridle Leather", "Cordovan")},
            "cloth": {"crude": ("Cotton", "Jersey"), "standard": ("Linen", "Merino Wool"), "fine": ("Twill Wool", "Silk-Blend"), "masterwork": ("Cashmere", "Mulberry Silk")},
            "synthetic": {"crude": ("Resin", "Vinyl"), "standard": ("Acetate", "Canvas"), "fine": ("Tortoiseshell Acetate", "Brushed Alloy"), "masterwork": ("Artisan Acetate", "Platinum-Trim")},
        },
        "patterns": _COMMON_WEAPON_PATTERNS,
    },
    "anomalous_incursions": {
        "makers": ("Kuroda", "Bureau-Spec", "Ginza", "Aoyama", "Containment-Div", "Shibuya"),
        "materials": {
            "metal": {"crude": ("Scrap-Alloy", "Iron"), "standard": ("Carbon-Steel", "Stainless Steel"), "fine": ("High-Carbon Steel", "Folded Steel"), "masterwork": ("Titanium", "Crucible Damascus")},
            "firearm": {"crude": ("Stamped Alloy", "Polymer"), "standard": ("Polymer", "Blued-Steel"), "fine": ("Nitride-Steel", "Match Alloy"), "masterwork": ("Titanium", "Custom CNC Steel")},
            "wood": {"crude": ("Ash", "Pine"), "standard": ("Walnut", "Oak"), "fine": ("Lacquered Rosewood", "Ironwood"), "masterwork": ("Ebony", "Heart-Cedar")},
            "leather": {"crude": ("Split-Hide", "Vinyl"), "standard": ("Cured Leather", "Ballistic Nylon"), "fine": ("Supple Calfskin", "Aramid-Leather"), "masterwork": ("Cordovan", "Tactical Calfskin")},
            "cloth": {"crude": ("Cotton", "Polyester"), "standard": ("Wool-Blend", "Gabardine"), "fine": ("Merino Wool", "Aramid-Twill"), "masterwork": ("Cashmere", "Tailored Silk-Wool")},
            "synthetic": {"crude": ("Resin", "Poly-Alloy"), "standard": ("Polymer", "Composite"), "fine": ("Carbon-Fiber", "Titanium-Trim"), "masterwork": ("Ballistic Titanium", "Sapphire-Composite")},
        },
        "patterns": _MODERN_FIREARM_PATTERNS,
    },
}

# -----------------------------------------------------------------------------
# 2. Magic Enhancement Prefixes & Epithets (STRICTLY E1-E3, Magic Genres Only)
# -----------------------------------------------------------------------------

_FANTASY_ENCHANT_PREFIXES: Dict[str, Tuple[str, str, str]] = {
    "fire": ("Ember-Forged", "Flame-Forged", "Sunfire"),
    "ice": ("Frost-Etched", "Glacial", "Absolute-Zero"),
    "electric": ("Spark-Etched", "Storm-Wrought", "Tempest-Born"),
    "bio": ("Venom-Etched", "Blight-Bound", "Deathblight"),
    "holy": ("Blessed", "Radiant", "Seraphic"),
    "dark": ("Shadow-Forged", "Abyssal", "Eclipse-Forged"),
    "earth": ("Stone-Bound", "Tectonic", "Titan-Hewn"),
    "water": ("Tide-Touched", "Torrential", "Leviathan"),
    "wind": ("Zephyr-Carved", "Gale-Woven", "Sky-Sovereign"),
    "arcane": ("Rune-Etched", "Runic", "Astral"),
    "psychic": ("Mind-Etched", "Psionic", "Cerebral"),
    "defense": ("Ward-Etched", "Bulwark", "Aegis-Bound"),
    "agility": ("Fleet-Carved", "Zephyr", "Quicksilver"),
}

_STEAMPUNK_ENCHANT_PREFIXES: Dict[str, Tuple[str, str, str]] = {
    "fire": ("Spark-Valved", "Pyre-Pressurized", "Boiler-Sun"),
    "ice": ("Cryo-Valved", "Frost-Jacketed", "Zero-Gauge"),
    "electric": ("Galvanic", "Voltaic", "Tesla-Wound"),
    "bio": ("Vitriol-Laced", "Alchemical", "Miasma-Sealed"),
    "holy": ("Brass-Consecrated", "Aether-Blessed", "Solar-Clockwork"),
    "dark": ("Soot-Shrouded", "Umbral-Valved", "Eclipse-Geared"),
    "earth": ("Piston-Weighted", "Iron-Boiler", "Tectonic-Geared"),
    "water": ("Steam-Condensed", "Hydro-Valved", "Tidal-Pressurized"),
    "wind": ("Pneumatic", "Aether-Vented", "Zephyr-Turbine"),
    "arcane": ("Aether-Tuned", "Aether-Infused", "Aetheric"),
    "psychic": ("Mesmeric", "Aether-Neural", "Phrenic-Geared"),
    "defense": ("Rivet-Warded", "Boiler-Shielded", "Aegis-Geared"),
    "agility": ("Escapement-Tuned", "Gyro-Balanced", "Chrono-Wound"),
}

_ANOMALOUS_ENCHANT_PREFIXES: Dict[str, Tuple[str, str, str]] = {
    "fire": ("Pyro-Latent", "Thermokinetic", "Cremation-Sealed"),
    "ice": ("Cryo-Latent", "Cryo-Resonant", "Zero-Kelvin"),
    "electric": ("Static-Latent", "Electro-Anomalous", "Fulminating"),
    "bio": ("Bio-Latent", "Bio-Aberrant", "Contagion-Warped"),
    "holy": ("Ofuda-Touched", "Shrine-Resonant", "Astral-Sanctified"),
    "dark": ("Void-Latent", "Void-Touched", "Event-Horizon"),
    "earth": ("Lithic-Latent", "Graviton-Weighted", "Monolith-Sealed"),
    "water": ("Hydro-Latent", "Hydro-Anomalous", "Abyssal-Tide"),
    "wind": ("Aero-Latent", "Vacuum-Shearing", "Kamaitachi-Bound"),
    "physical": ("Vector-Latent", "Kinetic-Amplified", "Monomolecular"),
    "aether": ("Hume-Latent", "Hume-Warped", "Non-Euclidean"),
    "arcane": ("Hume-Latent", "Hume-Warped", "Non-Euclidean"),
    "psychic": ("Cognito-Latent", "Cognito-Resonant", "Noospheric"),
    "defense": ("Phase-Latent", "Hume-Stabilized", "Bastion-Locked"),
    "agility": ("Phase-Latent", "Vector-Shifted", "Blink-Calibrated"),
}

_FANTASY_E3_EPITHETS: Dict[str, Tuple[str, ...]] = {
    "fire": ("of Dawn", "of the Inferno", "of Ignition"),
    "ice": ("of Winter", "of the Glacier", "of Permafrost"),
    "electric": ("of Thunder", "of the Tempest", "of Lightning"),
    "bio": ("of Decay", "of the Black Serpent", "of Blight"),
    "holy": ("of Dawn", "of Grace", "of Celestial Light"),
    "dark": ("of the Eclipse", "of Shadows", "of the Abyss"),
    "earth": ("of the Monolith", "of Tremors", "of Stone"),
    "water": ("of the Tides", "of the Deep", "of Deluge"),
    "wind": ("of the Gale", "of the Zephyr", "of the Sky"),
    "arcane": ("of Arcana", "of Astral Ruin", "of Leylines"),
    "psychic": ("of the Mind's Eye", "of Lucidity", "of Psychic Ruin"),
    "defense": ("of the Bastion", "of the Guardian", "of Fortitude"),
    "agility": ("of Swiftness", "of the Phantom", "of Quicksilver"),
}

_STEAMPUNK_E3_EPITHETS: Dict[str, Tuple[str, ...]] = {
    "fire": ("of the High Boiler", "of Furnace Ignition", "of Brass Flame"),
    "ice": ("of Cryo-Pressure", "of Frost-Condensation", "of Stasis"),
    "electric": ("of Galvanic Induction", "of the Dynamo", "of Voltaic Arc"),
    "bio": ("of Alchemical Vitriol", "of the Alembic", "of Corrosion"),
    "holy": ("of Radiant Brass", "of the Grand Bell", "of Dawn"),
    "dark": ("of the Black Valve", "of Soot & Shadow", "of Eclipse"),
    "earth": ("of the Iron Piston", "of Heavy Flywheel", "of Stone"),
    "water": ("of Endless Steam", "of the Condenser", "of High Tide"),
    "wind": ("of Pneumatic Shear", "of the Brass Turbine", "of Zephyr"),
    "arcane": ("of Aetheric Resonance", "of Clockwork Mastery", "of the Ether"),
    "psychic": ("of the Mesmer Coil", "of Lucid Thought", "of the Aether-Mind"),
    "defense": ("of the Ironclad", "of Boiler Bastion", "of Riveted Guard"),
    "agility": ("of Perpetual Motion", "of the Escapement", "of Precision"),
}

_ANOMALOUS_E3_CODENAMES: Dict[str, Tuple[str, ...]] = {
    "fire": ("Emberwell", "Pyreline", "Flashpoint"),
    "ice": ("Frostlock", "Zero-Kelvin", "Rimegate"),
    "electric": ("Arcbreak", "Dead-Channel", "Voltwire"),
    "bio": ("Sporeveil", "Blightcell", "Miasma-9"),
    "holy": ("Dawnseal", "Shrinegate", "Kagura-Zero"),
    "dark": ("Voidglass", "Null-Eclipse", "Event-Zero"),
    "earth": ("Monolith", "Gravwell", "Bedrock-IV"),
    "water": ("Tidewall", "Trench-Zero", "Deepcurrent"),
    "wind": ("Galewire", "Shearline", "Vacuum-7"),
    "physical": ("Vectorlock", "Apex-Shear", "Impact-Zero"),
    "aether": ("Nullvector", "Hume-Zero", "Riftkey"),
    "arcane": ("Nullvector", "Hume-Zero", "Riftkey"),
    "psychic": ("Mindglass", "Cognito-Zero", "Noosphere"),
    "defense": ("Aegis-Null", "Bastion-IX", "Phasewall"),
    "agility": ("Blinkstep", "Slipvector", "Phantom-IV"),
}


# -----------------------------------------------------------------------------
# 3. Scenario, Category, and Material Helpers
# -----------------------------------------------------------------------------

def _resolve_naming_vocab_key(scenario: dict[str, Any] | str | None) -> str:
    """Resolve scenario string or dict into a curated `SCENARIO_NAMING_VOCAB` key."""
    if is_anomalous_incursions_scenario(scenario):
        return "anomalous_incursions"
    if isinstance(scenario, dict):
        raw_tags = scenario.get("tags")
        tags = resolve_tag_keys(raw_tags) if raw_tags else []
        raw_str = str(scenario.get("key") or scenario.get("scenario") or "").strip().lower()
    else:
        raw_str = str(scenario or "fantasy").strip().lower()
        if raw_str.startswith("custom_combinator_"):
            tags = resolve_tag_keys(raw_str[len("custom_combinator_"):])
        else:
            resolved = resolve_scenario_key(raw_str)
            tags = resolve_tag_keys(resolved)

    tag_set = set(tags)
    if "steampunk" in tag_set or "steampunk" in raw_str:
        return "steampunk"
    if "cyberpunk" in tag_set or "cyberpunk" in raw_str:
        return "cyberpunk"
    if "space" in tag_set or any(w in raw_str for w in ("sci_fi", "scifi")):
        return "sci_fi"
    if "post_apocalypse" in tag_set or any(w in raw_str for w in ("post_apocalypse", "postapoc", "nuclear")):
        return "nuclear_post_apocalypse"
    if "high_school" in tag_set or "high_school" in raw_str:
        return "high_school"
    if "slice_of_life" in tag_set or "slice_of_life" in raw_str:
        return "slice_of_life"
    if "grimdark" in tag_set or "dark_fantasy" in raw_str:
        return "dark_fantasy"
    if "isekai" in tag_set or "isekai" in raw_str:
        return "isekai"
    return "fantasy"


def _canon_quality(raw_q: str | None) -> str:
    key = str(raw_q or "standard").strip().lower().replace(" ", "_").replace("-", "_")
    return QUALITY_TIER_ALIASES.get(key, "standard")


def _canon_enchantment(raw_e: str | None, *, magic_enabled: bool) -> str:
    if not magic_enabled:
        return "none"
    key = str(raw_e or "none").strip().lower().replace(" ", "_").replace("-", "_")
    return ENCHANTMENT_TIER_ALIASES.get(key, "none")


def _infer_item_category(traits: Mapping[str, Any]) -> str:
    fam = str(traits.get("family") or "").strip().lower()
    if fam in ("clothing", "undergarment", "accessory"):
        return "clothing"
    if fam in ("prop", "bag"):
        return "props"
    return "gear"


def _infer_material_bucket(traits: Mapping[str, Any]) -> str:
    fam = str(traits.get("family") or "").strip().lower()
    mat = str(traits.get("material") or "").strip().lower()
    if fam == "firearm" or fam == "energy_weapon" or fam == "explosive":
        return "firearm"
    if fam in ("clothing", "undergarment") or any(
        w in mat for w in ("cotton", "wool", "silk", "linen", "fleece", "lace", "gabardine", "oilcloth", "vinyl", "nylon", "polyester", "denim", "canvas", "cashmere")
    ):
        return "cloth"
    if any(w in mat for w in ("leather", "hide", "suede", "calfskin")):
        return "leather"
    if fam in ("bow", "catalyst") or any(w in mat for w in ("wood", "oak", "yew", "ash", "spruce", "walnut", "paper")):
        return "wood"
    if fam == "accessory" or any(w in mat for w in ("polymer", "plastic", "acetate", "resin", "graphite", "rubber", "ceramic", "aramid", "composite")):
        return "synthetic"
    return "metal"


def _join_non_redundant(*tokens: Optional[str]) -> str:
    """Join non-empty display tokens while avoiding consecutive or embedded word duplicates."""
    out: List[str] = []
    seen_words: set[str] = set()
    for tok in tokens:
        clean = str(tok or "").strip()
        if not clean:
            continue
        words = [w.lower() for w in re.findall(r"[a-z0-9]+", clean.lower())]
        if words and all(w in seen_words for w in words):
            continue
        out.append(clean)
        seen_words.update(words)
    return " ".join(out)


def _enforce_e0_non_magic_guard(name: str) -> str:
    """Hard guard ensuring E0 names never contain '[anomalous]' or ' of the '."""
    cleaned = re.sub(r"\[anomalous\]\s*", "", str(name or ""), flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"\s+of\s+the\s+.*$", "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned or "Standard Item"


def _pick_pattern(
    archetype: str,
    vocab: Mapping[str, Any],
    existing_parts: Mapping[str, Any],
    rng_obj: Any,
    *,
    variant_idx: int = 0,
) -> str:
    explicit_pattern = existing_parts.get("pattern")
    if isinstance(explicit_pattern, str) and explicit_pattern.strip() and variant_idx == 0:
        return explicit_pattern.strip()
    arch_key = str(archetype or "item").strip().lower().replace(" ", "_")
    patterns_map = vocab.get("patterns") or {}
    candidates = patterns_map.get(arch_key)
    if isinstance(candidates, (tuple, list)) and candidates:
        if variant_idx > 0:
            return str(candidates[variant_idx % len(candidates)])
        return str(rng_obj.choice(candidates))
    if isinstance(explicit_pattern, str) and explicit_pattern.strip():
        return explicit_pattern.strip()
    return arch_key.replace("_", " ").title()


def _pick_material(
    traits: Mapping[str, Any],
    vocab: Mapping[str, Any],
    q_tier: str,
    existing_parts: Mapping[str, Any],
    rng_obj: Any,
    *,
    variant_idx: int = 0,
) -> str:
    # Keep explicit material only when it's not a raw underscore token and we aren't rotating for dedup
    explicit_mat = existing_parts.get("material")
    if (
        variant_idx == 0
        and isinstance(explicit_mat, str)
        and explicit_mat.strip()
        and "_" not in explicit_mat
        and q_tier in ("standard", "fine")
    ):
        # For Q1 crude and Q4 masterwork, allow tier-voiced material upgrade unless locked elsewhere
        pass
    bucket = _infer_material_bucket(traits)
    mat_table = (vocab.get("materials") or {}).get(bucket) or {}
    choices = mat_table.get(q_tier) or mat_table.get("standard") or ("Steel",)
    if variant_idx > 0:
        return str(choices[variant_idx % len(choices)])
    if isinstance(explicit_mat, str) and explicit_mat.strip() and q_tier == "standard" and variant_idx == 0:
        # Clean underscore tokens into natural words if passed from synthesizer
        raw_clean = explicit_mat.replace("_", " ").strip()
        if raw_clean.lower() in {c.lower() for c in choices}:
            return raw_clean
    return str(rng_obj.choice(choices))


def _pick_maker(
    vocab: Mapping[str, Any],
    q_tier: str,
    existing_parts: Mapping[str, Any],
    rng_obj: Any,
    *,
    variant_idx: int = 0,
) -> Optional[str]:
    if q_tier not in ("fine", "masterwork"):
        return existing_parts.get("maker") if isinstance(existing_parts.get("maker"), str) else None
    explicit_maker = existing_parts.get("maker")
    makers = vocab.get("makers") or ("Artisan",)
    if isinstance(explicit_maker, str) and explicit_maker.strip() and variant_idx == 0:
        return explicit_maker.strip()
    if variant_idx > 0:
        return str(makers[variant_idx % len(makers)])
    return str(rng_obj.choice(makers))


def _resolve_enchant_strings(
    *,
    vocab_key: str,
    scenario: dict[str, Any] | str | None,
    e_tier: str,
    enchantment_theme: str | None,
    existing_parts: Mapping[str, Any],
    rng_obj: Any,
) -> Tuple[Optional[str], Optional[str], bool]:
    """Return (enchant_prefix, epithet, is_anomalous_voice)."""
    if e_tier == "none":
        return (None, None, False)

    is_anom = vocab_key == "anomalous_incursions" or is_anomalous_incursions_scenario(scenario)
    is_steam = vocab_key == "steampunk"
    raw_t = str(enchantment_theme or "arcane").strip().lower().replace(" ", "_").replace("-", "_")
    if is_anom:
        if raw_t in ("physical", "aether"):
            theme = raw_t
        else:
            theme = resolve_theme_key(raw_t) or resolve_anomalous_element_key(raw_t) or "aether"
    else:
        theme = resolve_theme_key(raw_t) or "arcane"

    tier_idx = 0 if e_tier == "minor" else (1 if e_tier == "major" else 2)

    if is_anom:
        p_tuple = _ANOMALOUS_ENCHANT_PREFIXES.get(theme) or _ANOMALOUS_ENCHANT_PREFIXES["aether"]
        prefix = p_tuple[tier_idx]
        epithet: Optional[str] = None
        if e_tier == "mythic":
            ex_ep = existing_parts.get("epithet")
            if isinstance(ex_ep, str) and ex_ep.strip() and not ex_ep.lower().startswith("of "):
                epithet = ex_ep.strip()
            else:
                codes = _ANOMALOUS_E3_CODENAMES.get(theme) or _ANOMALOUS_E3_CODENAMES["aether"]
                epithet = str(rng_obj.choice(codes))
        return (prefix, epithet, True)

    if is_steam:
        p_tuple = _STEAMPUNK_ENCHANT_PREFIXES.get(theme) or _STEAMPUNK_ENCHANT_PREFIXES["arcane"]
        prefix = p_tuple[tier_idx]
        epithet = None
        if e_tier == "mythic":
            ex_ep = existing_parts.get("epithet")
            if isinstance(ex_ep, str) and ex_ep.strip():
                epithet = ex_ep.strip()
            else:
                ep_choices = _STEAMPUNK_E3_EPITHETS.get(theme) or _STEAMPUNK_E3_EPITHETS["arcane"]
                epithet = str(rng_obj.choice(ep_choices))
        return (prefix, epithet, False)

    p_tuple = _FANTASY_ENCHANT_PREFIXES.get(theme) or _FANTASY_ENCHANT_PREFIXES["arcane"]
    prefix = p_tuple[tier_idx]
    epithet = None
    if e_tier == "mythic":
        ex_ep = existing_parts.get("epithet")
        if isinstance(ex_ep, str) and ex_ep.strip():
            epithet = ex_ep.strip()
        else:
            ep_choices = _FANTASY_E3_EPITHETS.get(theme) or _FANTASY_E3_EPITHETS["arcane"]
            epithet = str(rng_obj.choice(ep_choices))
    return (prefix, epithet, False)


def _format_candidate_name(
    *,
    q_tier: str,
    e_tier: str,
    q_label: str,
    pattern: str,
    material: str,
    maker: Optional[str],
    ench_prefix: Optional[str],
    epithet: Optional[str],
    is_anom_voice: bool,
) -> str:
    """Assemble display name following Spec §7 tiered voice curve."""
    if e_tier == "none":
        if q_tier == "fine":
            core = _join_non_redundant(q_label, maker, pattern)
        elif q_tier == "masterwork":
            core = _join_non_redundant(maker, q_label, material, pattern)
        else:
            core = _join_non_redundant(q_label, material, pattern)
        return _enforce_e0_non_magic_guard(core)

    # Magic-enabled E1-E3
    if q_tier == "fine":
        base_core = _join_non_redundant(maker, pattern)
    elif q_tier == "masterwork":
        base_core = _join_non_redundant(maker, material, pattern)
    elif q_tier == "crude":
        base_core = _join_non_redundant(q_label, material, pattern)
    else:
        base_core = _join_non_redundant(material, pattern)

    if is_anom_voice:
        head = f"[Anomalous] {_join_non_redundant(ench_prefix, base_core)}"
        if e_tier == "mythic" and epithet:
            return f"{head} — '{epithet}'"
        return head

    if e_tier == "mythic" and epithet:
        return _join_non_redundant(ench_prefix, base_core, epithet)
    return _join_non_redundant(ench_prefix, base_core)


# -----------------------------------------------------------------------------
# 4. Public API
# -----------------------------------------------------------------------------

def compose_item_name(
    archetype: str,
    traits: Mapping[str, Any] | None = None,
    *,
    quality_tier: str = "standard",
    enchantment_tier: str = "none",
    enchantment_theme: str | None = None,
    scenario: dict[str, Any] | str | None = "fantasy",
    name_parts: Mapping[str, Any] | None = None,
    used_names: Collection[str] | None = None,
    rng: Any = None,
) -> Tuple[str, Dict[str, Any]]:
    """Compose a scenario-aware display name and structured `name_parts` dict.

    Enforces strict `E0 none` non-magic guard (zero `" of the "` or `"[anomalous]"`).
    """
    _rng = rng if rng is not None else random
    trait_map: Mapping[str, Any] = traits if isinstance(traits, Mapping) else {}
    existing_parts: Dict[str, Any] = dict(name_parts) if isinstance(name_parts, Mapping) else {}

    vocab_key = _resolve_naming_vocab_key(scenario)
    vocab = SCENARIO_NAMING_VOCAB.get(vocab_key, SCENARIO_NAMING_VOCAB["fantasy"])

    q_tier = _canon_quality(quality_tier)
    is_undergarment = str(trait_map.get("family") or "").strip().lower() == "undergarment"
    magic_enabled = is_magic_enabled_scenario(scenario) and not is_undergarment
    e_tier = _canon_enchantment(enchantment_tier, magic_enabled=magic_enabled)

    item_cat = _infer_item_category(trait_map)
    q_label = get_tier_display_label(q_tier, axis="quality", scenario=scenario, item_category=item_cat)

    used_low = {str(u).strip().lower() for u in (used_names or ()) if str(u).strip()}

    chosen_name = ""
    chosen_parts: Dict[str, Any] = {}

    for attempt in range(12):
        pat = _pick_pattern(archetype, vocab, existing_parts, _rng, variant_idx=attempt)
        mat = _pick_material(trait_map, vocab, q_tier, existing_parts, _rng, variant_idx=attempt)
        mkr = _pick_maker(vocab, q_tier, existing_parts, _rng, variant_idx=attempt)
        ench_prefix, epithet, is_anom_voice = _resolve_enchant_strings(
            vocab_key=vocab_key,
            scenario=scenario,
            e_tier=e_tier,
            enchantment_theme=enchantment_theme,
            existing_parts=existing_parts,
            rng_obj=_rng,
        )
        candidate = _format_candidate_name(
            q_tier=q_tier,
            e_tier=e_tier,
            q_label=q_label,
            pattern=pat,
            material=mat,
            maker=mkr,
            ench_prefix=ench_prefix,
            epithet=epithet,
            is_anom_voice=is_anom_voice,
        )
        chosen_name = candidate
        chosen_parts = {
            "pattern": pat,
            "material": mat,
            "maker": mkr,
            "epithet": epithet if e_tier == "mythic" else None,
        }
        if not used_low or candidate.strip().lower() not in used_low:
            break

    if used_low and chosen_name.strip().lower() in used_low:
        base_candidate = chosen_name
        idx = 2
        while f"{base_candidate} ({idx})".lower() in used_low:
            idx += 1
        chosen_name = f"{base_candidate} ({idx})"

    return chosen_name, chosen_parts


def update_name_for_upgrade(
    metadata: Mapping[str, Any],
    old_q: str,
    new_q: str,
    old_e: str,
    new_e: str,
    scenario: dict[str, Any] | str | None = "fantasy",
) -> Tuple[str, Dict[str, Any]]:
    """Re-compose item name after workshop upgrade while honoring `custom_name_locked` and `name_parts`."""
    if not isinstance(metadata, Mapping):
        return ("Item", {"pattern": "Item", "material": None, "maker": None, "epithet": None})

    existing_name = str(metadata.get("name") or "").strip()
    existing_parts = dict(metadata.get("name_parts") or {}) if isinstance(metadata.get("name_parts"), Mapping) else {}

    if metadata.get("custom_name_locked"):
        return (existing_name, existing_parts)

    arch = str(metadata.get("archetype") or "item").strip().lower()
    traits = metadata.get("traits") if isinstance(metadata.get("traits"), Mapping) else {}
    if not existing_parts.get("pattern"):
        existing_parts["pattern"] = arch.replace("_", " ").title()

    canon_new_q = _canon_quality(new_q)
    is_undergarment = str(traits.get("family") or "").strip().lower() == "undergarment"
    magic_enabled = is_magic_enabled_scenario(scenario) and not is_undergarment
    canon_new_e = _canon_enchantment(new_e, magic_enabled=magic_enabled)
    if canon_new_e != "mythic":
        existing_parts["epithet"] = None

    theme = metadata.get("enchantment_theme") or metadata.get("element")
    return compose_item_name(
        arch,
        traits,
        quality_tier=canon_new_q,
        enchantment_tier=canon_new_e,
        enchantment_theme=str(theme) if theme else None,
        scenario=scenario,
        name_parts=existing_parts,
    )


_ANOMALOUS_LEGACY_TO_E_TIER: Dict[int, str] = {
    1: "mythic",
    2: "major",
    3: "minor",
}


def _resolve_meta_dual_tiers(
    meta: Mapping[str, Any],
    *,
    fallback_tier: Any = None,
) -> Tuple[str, str]:
    """Derive `(quality_tier, enchantment_tier)` from explicit dual-axis fields or legacy `tier`/`is_anomalous`."""
    raw_tier = meta.get("tier") if meta.get("tier") is not None else fallback_tier
    try:
        legacy_tier = int(raw_tier) if raw_tier is not None and not isinstance(raw_tier, bool) else None
    except (TypeError, ValueError):
        legacy_tier = None

    leg_q, leg_e = (
        LEGACY_TIER_TO_DUAL_AXIS.get(legacy_tier, ("standard", "none"))
        if legacy_tier in LEGACY_TIER_TO_DUAL_AXIS
        else ("standard", "none")
    )

    raw_q = meta.get("quality_tier")
    q_tier = str(raw_q).strip() if isinstance(raw_q, str) and raw_q.strip() else leg_q

    raw_e = meta.get("enchantment_tier")
    if isinstance(raw_e, str) and raw_e.strip():
        e_tier = raw_e.strip()
    elif meta.get("is_anomalous") is True:
        e_tier = _ANOMALOUS_LEGACY_TO_E_TIER.get(legacy_tier, "minor")
    elif meta.get("is_anomalous") is False:
        e_tier = "none"
    else:
        e_tier = leg_e

    return q_tier, e_tier


def _reserialize_item_effect(item: Dict[str, Any], meta: Dict[str, Any]) -> None:
    raw_eff = str(item.get("effect") or "")
    for prefix in ("[GEAR_JSON]", "[SPELLBOOK_JSON]", "[CONSUMABLE_JSON]", "[ITEM_JSON]"):
        if raw_eff.startswith(prefix):
            item["effect"] = f"{prefix}{json.dumps(meta)}"
            return
    if raw_eff == "":
        is_sb = bool(meta.get("is_spellbook")) or str(meta.get("item_type") or "").strip().lower() == "spellbook"
        prefix = "[SPELLBOOK_JSON]" if is_sb else "[ITEM_JSON]"
        item["effect"] = f"{prefix}{json.dumps(meta)}"


def deduplicate_shop_names(
    items: List[Dict[str, Any]],
    scenario: dict[str, Any] | str | None = "fantasy",
) -> List[Dict[str, Any]]:
    """Ensure no two stocked items in a merchant stall share the same display name."""
    if not items:
        return []

    seen: set[str] = set()
    out: List[Dict[str, Any]] = []

    for entry in items:
        if not isinstance(entry, dict):
            continue
        item = dict(entry)
        raw_name = str(item.get("name") or "").strip()
        if not raw_name:
            out.append(item)
            continue

        low_name = raw_name.lower()
        if low_name not in seen:
            seen.add(low_name)
            out.append(item)
            continue

        meta_raw = item.get("metadata")
        meta = dict(meta_raw) if isinstance(meta_raw, dict) else None
        is_locked = bool(meta.get("custom_name_locked")) if meta is not None else False
        raw_arch = str(meta.get("archetype") or "").strip() if meta is not None else ""
        meta_itype_low = str(
            (meta.get("item_type") if meta is not None else None) or item.get("item_type") or ""
        ).strip().lower()
        is_spellbook = (bool(meta.get("is_spellbook")) if meta is not None else False) or (
            meta_itype_low == "spellbook"
        )

        if meta is not None and not is_locked and raw_arch and not is_spellbook:
            arch = raw_arch
            traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else {}
            q_tier, e_tier = _resolve_meta_dual_tiers(meta, fallback_tier=item.get("tier"))
            theme = meta.get("enchantment_theme") or meta.get("element") or meta.get("anomalous_element")
            parts = dict(meta.get("name_parts") or {}) if isinstance(meta.get("name_parts"), Mapping) else None
            # Allow pattern/maker rotation on collision by clearing maker and letting compose_item_name vary
            if isinstance(parts, dict):
                parts.pop("maker", None)
            new_name, new_parts = compose_item_name(
                arch,
                traits,
                quality_tier=q_tier,
                enchantment_tier=e_tier,
                enchantment_theme=str(theme) if theme else None,
                scenario=scenario,
                name_parts=parts,
                used_names=seen,
            )
            item["name"] = new_name
            meta["name"] = new_name
            meta["name_parts"] = new_parts
            item["metadata"] = meta
            _reserialize_item_effect(item, meta)
            seen.add(new_name.strip().lower())
            out.append(item)
            continue

        # Fallback disambiguation for plain consumables/gifts or custom-locked items
        idx = 2
        candidate = f"{raw_name} ({idx})"
        while candidate.lower() in seen:
            idx += 1
            candidate = f"{raw_name} ({idx})"
        item["name"] = candidate
        if meta is not None:
            meta["name"] = candidate
            item["metadata"] = meta
            _reserialize_item_effect(item, meta)
        seen.add(candidate.lower())
        out.append(item)

    return out
