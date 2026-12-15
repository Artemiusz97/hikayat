"""Facewear equipment catalog: eyewear, visors, goggles, respirators, and masks across 7 genres."""
from __future__ import annotations

import copy
import random
from typing import Any, Dict, Optional

from mechanics.items.envelope import serialize_item
from mechanics.items.tags import derive_armor_tags

FACEWEAR_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    # ── Civilian & Light Facewear (0 DT, Optics / Social / Style) ───────────
    "ar_glasses": {
        "mass": "light",
        "handedness": "Versatile",
        "armor_type": "unarmored",
        "base_dt": 0,
        "type_dt": {},
        "stat_modifiers": {"per": 1, "acc": 3},
        "protection_types": ["energy", "physical"],
        "special_traits": ["optics", "hud", "datafeed", "smart", "precision"],
    },
    "monocle": {
        "mass": "light",
        "handedness": "Versatile",
        "armor_type": "unarmored",
        "base_dt": 0,
        "type_dt": {},
        "stat_modifiers": {"per": 1, "acc": 2},
        "protection_types": ["social"],
        "special_traits": ["period", "aristocratic", "optics", "civilian"],
    },
    "reading_glasses": {
        "mass": "light",
        "handedness": "Versatile",
        "armor_type": "unarmored",
        "base_dt": 0,
        "type_dt": {},
        "stat_modifiers": {"per": 1, "cha": 1},
        "protection_types": ["social"],
        "special_traits": ["optics", "academic", "civilian"],
    },
    "sunglasses": {
        "mass": "light",
        "handedness": "Versatile",
        "armor_type": "unarmored",
        "base_dt": 0,
        "type_dt": {},
        "stat_modifiers": {"cha": 1, "eva": 1},
        "protection_types": ["social"],
        "special_traits": ["optics", "cool", "civilian"],
    },
    "steampunk_goggles": {
        "mass": "light",
        "handedness": "Versatile",
        "armor_type": "unarmored",
        "base_dt": 0,
        "type_dt": {},
        "stat_modifiers": {"per": 1, "acc": 2},
        "protection_types": ["physical"],
        "special_traits": ["optics", "period", "goggles", "civilian"],
    },
    "cloth_mask": {
        "mass": "light",
        "handedness": "Versatile",
        "armor_type": "unarmored",
        "base_dt": 0,
        "type_dt": {},
        "stat_modifiers": {"eva": 1, "poison_res": 5},
        "protection_types": ["physical"],
        "special_traits": ["civilian", "stealth", "dust_cover"],
    },
    "masquerade_mask": {
        "mass": "light",
        "handedness": "Versatile",
        "armor_type": "unarmored",
        "base_dt": 0,
        "type_dt": {},
        "stat_modifiers": {"cha": 1, "eva": 1},
        "protection_types": ["social"],
        "special_traits": ["civilian", "formal", "disguise"],
    },
    # ── Dedicated Combat & Hazard Facewear (Provides DT / Protection) ───────
    "tech_visor": {
        "mass": "light",
        "handedness": "Versatile",
        "armor_type": "light",
        "base_dt": 1,
        "type_dt": {"energy": 4, "energy_cell": 4},
        "base_acc": 4,
        "stat_modifiers": {"acc": 4, "per": 1, "crit_bonus": 3, "blind_immune": 1},
        "protection_types": ["energy", "physical"],
        "special_traits": ["precision", "optics", "hud", "targeting"],
    },
    "gas_mask": {
        "mass": "medium",
        "handedness": "Versatile",
        "armor_type": "medium",
        "base_dt": 2,
        "type_dt": {"poison": 12, "acid": 10},
        "stat_modifiers": {"gas_immune": 1, "hazard_res": 20, "poison_res": 15},
        "protection_types": ["energy", "magical"],
        "special_traits": ["hazmat", "respirator", "environmental_isolation"],
    },
    "cyber_optics": {
        "mass": "light",
        "handedness": "Versatile",
        "armor_type": "light",
        "base_dt": 1,
        "type_dt": {"energy": 3, "shock": 3},
        "stat_modifiers": {"per": 1, "acc": 4, "crit_bonus": 2},
        "protection_types": ["energy", "physical"],
        "special_traits": ["optics", "hud", "targeting", "cyberware"],
    },
    "respirator_half_mask": {
        "mass": "light",
        "handedness": "Versatile",
        "armor_type": "light",
        "base_dt": 1,
        "type_dt": {"poison": 8, "acid": 6},
        "stat_modifiers": {"hazard_res": 15, "poison_res": 10},
        "protection_types": ["physical", "magical"],
        "special_traits": ["hazmat", "respirator", "tactical"],
    },
    "tactical_eyewear": {
        "mass": "light",
        "handedness": "Versatile",
        "armor_type": "light",
        "base_dt": 1,
        "type_dt": {"ballistic": 2, "energy": 2},
        "stat_modifiers": {"acc": 3, "per": 1, "blind_immune": 1},
        "protection_types": ["ballistic", "energy"],
        "special_traits": ["optics", "tactical", "precision"],
    },
}

NON_COMBAT_FACEWEAR_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "ar_glasses": FACEWEAR_ARCHETYPES["ar_glasses"],
    "monocle": FACEWEAR_ARCHETYPES["monocle"],
    "reading_glasses": FACEWEAR_ARCHETYPES["reading_glasses"],
    "sunglasses": FACEWEAR_ARCHETYPES["sunglasses"],
    "steampunk_goggles": FACEWEAR_ARCHETYPES["steampunk_goggles"],
    "cloth_mask": FACEWEAR_ARCHETYPES["cloth_mask"],
    "masquerade_mask": FACEWEAR_ARCHETYPES["masquerade_mask"],
}

for _arch, _data in FACEWEAR_ARCHETYPES.items():
    _data["tags"] = derive_armor_tags(
        armor_class=_data["armor_type"],
        protection_types=_data["protection_types"],
        special_traits=_data.get("special_traits", []),
    )

SCENARIO_FACEWEAR_AFFIXES: Dict[str, Dict[str, Any]] = {
    "fantasy": {
        "archetype_names": {
            "ar_glasses": ["Alchemist's Scrying Specs", "Enchanted Divination Lenses", "True-Sight Spectacles"],
            "tech_visor": ["Hawkeye Focusing Visor", "Archer's Gem-Cut Lens", "Runic Targeting Visor"],
            "gas_mask": ["Plague Doctor's Beaked Mask", "Alchemist's Filter Mask", "Asbestos Ash Mask"],
            "monocle": ["Gem-Cut Reading Monocle", "Sage's Discerning Lens", "Court Scribe's Eyepiece"],
            "reading_glasses": ["Scholar's Brass Spectacles", "Archivist's Reading Glasses", "Scribe's Half-Moon Specs"],
            "sunglasses": ["Smoked Quartz Shades", "Sun-Glare Tinted Lenses", "Noble's Amber Spectacles"],
            "steampunk_goggles": ["Artificer's Leather Goggles", "Sandstorm Riding Goggles", "Forge-Tender's Glass Goggles"],
            "cloth_mask": ["Silk Bandit Half-Mask", "Traveler's Dust Scarf", "Ranger's Linen Face Wrap"],
            "masquerade_mask": ["Gilded Court Masquerade Mask", "Feathered Velvet Domino Mask", "Elven Silver Half-Mask"],
            "cyber_optics": ["Arcane Sight Ocular", "Runed Crystal Eye-Lens", "Seer's Focusing Rig"],
            "respirator_half_mask": ["Herb-Stuffed Apothecary Mask", "Charcoal Filter Faceplate", "Swamp-Walker Respirator"],
            "tactical_eyewear": ["Ranger's Clear-Shot Goggles", "Hawkeye Shielded Lenses", "Warden's Windproof Specs"],
        },
        "prefixes_t3": ["Polished", "Brass", "Sturdy", "Apprentice's", "Fine", "Linen"],
        "prefixes_t2": ["Runic", "Gilded", "Mithril", "Moonlit", "Spell-Glass"],
        "prefixes_t1": ["Sunfire", "Dragon-Glass", "Celestial", "Archmage's", "Star-Sight"],
        "suffixes_t2": ["of Clarity", "of Keen Sight", "of the Seer", "of Ward-Weaving"],
        "suffixes_t1": ["of True Vision", "of the Astral Eye", "of Peerless Focus", "of Divine Sight"],
    },
    "steampunk": {
        "archetype_names": {
            "ar_glasses": ["Multi-Lens Jeweler's Loupe", "Aether-Calibrated Spectacles", "Galvanic HUD Specs"],
            "tech_visor": ["Multi-Lens Brass Visor", "Aether-Spectrum Visor", "Galvanic Arc-Spectacles"],
            "gas_mask": ["Brass Filter Canister Mask", "Mine-Shaft Respirator", "Steam-Vented Chem-Mask"],
            "monocle": ["Magnifying Brass Monocle", "Aether-Tuned Scrying Loupe", "Baron's Gilded Monocle"],
            "reading_glasses": ["Wire-Rimmed Victorian Specs", "Watchmaker's Reading Glasses", "Pince-Nez Brass Spectacles"],
            "sunglasses": ["Smoked-Glass Aviator Shades", "Tinted Boiler-Glare Specs", "Amber Clockwork Shades"],
            "steampunk_goggles": ["Riveted Brass Aviator Goggles", "Multi-Aperture Tinker Goggles", "Copper-Rimmed Airship Goggles"],
            "cloth_mask": ["Soaked-Linen Smog Mask", "Stoker's Coal-Dust Wrap", "Victorian Wool Scarf-Mask"],
            "masquerade_mask": ["Filigree Clockwork Domino Mask", "Velvet Opera Half-Mask", "Gilded Mechanical Mask"],
            "cyber_optics": ["Aetheric Bionic Ocular", "Clockwork Reticle Eyepiece", "Voltaic Targeting Lens"],
            "respirator_half_mask": ["Twin-Valve Brass Respirator", "Steam-Dock Half-Mask", "Apothecary Charcoal Mask"],
            "tactical_eyewear": ["Shatterproof Brass Field Goggles", "Sharpshooter's Flip-Lens", "Aeronaut Safety Specs"],
        },
        "prefixes_t3": ["Brass-Rimmed", "Copper-Wired", "Machinist's", "Steam-Vented", "Rivet-Bound", "Standard"],
        "prefixes_t2": ["Galvanic", "Aether-Tuned", "Pneumatic", "Boiler-Forged", "Voltaic"],
        "prefixes_t1": ["Perpetual-Motion", "Grand Victorian", "Master Artificer's", "Dreadnought's", "Aether-Sovereign's"],
        "suffixes_t2": ["of the Piston", "of Copper Induction", "of Cogwheel Precision", "of Smog-Filtering"],
        "suffixes_t1": ["of Endless Pressure", "of the Brass Sovereign", "of Aetheric Sight", "of Chrono-Precision"],
    },
    "cyberpunk": {
        "archetype_names": {
            "ar_glasses": ["Neural-Linked HUD Shades", "Ono-Sendai Cyberspecs", "Polarized Smart-Glasses"],
            "tech_visor": ["Kiroshi Neural HUD Visor", "Smart-Link Targeting Visor", "Monolith Holo-Visor"],
            "gas_mask": ["Anti-Smog Street Respirator", "Mil-Spec Tactical Gas Mask", "Hazmat Bio-Filter Mask"],
            "monocle": ["Kiroshi Optical Monocle", "Targeting Reticle Smart-Glass", "HUD Data-Loupe"],
            "reading_glasses": ["Blue-Light Corpo Frames", "Minimalist Titanium Specs", "Smart-Focus Reading Glasses"],
            "sunglasses": ["Mirror-Chrome Street Shades", "Neon-Rimmed Wrap Shades", "Corpo Polarized Sunglasses"],
            "steampunk_goggles": ["Retro-Mech Chrome Goggles", "Neon-Trimmed Biker Goggles", "Workshop Laser Goggles"],
            "cloth_mask": ["Anti-Cam Techwear Mask", "Neon-Piped Street Mask", "Carbon-Mesh Dust Mask"],
            "masquerade_mask": ["Holo-Projector Club Mask", "Encrypted Identity Half-Mask", "Neon-Lace Cyber Domino"],
            "cyber_optics": ["Kiroshi Mk.IV Optic Array", "Mil-Spec Thermal Oculars", "Smart-Target Cyber Optics"],
            "respirator_half_mask": ["Dual-Filter Cyber Respirator", "Acid-Rain Half-Mask", "Street-Doc Bio-Mask"],
            "tactical_eyewear": ["Ballistic Smart-Goggles", "Anti-Flash Combat Shades", "SWAT Tactical Eyewear"],
        },
        "prefixes_t3": ["Street-Grade", "Mil-Spec", "Carbon-Weave", "Chrome", "Reinforced", "Standard-Issue"],
        "prefixes_t2": ["Overclocked", "Smart-Linked", "Sub-Dermal", "Nanite-Laced", "Thermal-Tuned"],
        "prefixes_t1": ["Arasaka Prototype", "Black-ICE", "Zero-Day", "Militech Apex", "Ghost-Protocol"],
        "suffixes_t2": ["of Target-Acquisition", "of the Netrunner", "of the Phantom", "of Data-Sync"],
        "suffixes_t1": ["of Cyber-Dominance", "of System Override", "of the Apex Syndicate", "of Omnisight"],
    },
    "sci_fi": {
        "archetype_names": {
            "ar_glasses": ["Holovision Spatial Spectacles", "Sub-Orbital Nav Specs", "Stellar Cartography Glasses"],
            "tech_visor": ["Holographic Tactical HUD", "Quantum Targeting Visor", "Target-Vector Visor"],
            "gas_mask": ["Sealed Void-Breathing Mask", "Atmospheric Filter Rig", "Hazard Plasma Mask"],
            "monocle": ["Stellar Navigation Monocle", "Sub-Orbital Scanning Loupe", "Atmospheric Analyzer Lens"],
            "reading_glasses": ["Featherlight Polymer Specs", "Fleet Bridge Reading Glasses", "Holo-Display Eyeglasses"],
            "sunglasses": ["Solar-Flare Polarized Shades", "Orbital Glare Sunglasses", "Diplomatic Chrome Shades"],
            "steampunk_goggles": ["Asteroid-Miner Dust Goggles", "EVA Welding Goggles", "Off-World Pressure Goggles"],
            "cloth_mask": ["Sterile Bio-Filter Wrap", "Habitat Dust Scarf", "Cryo-Recovery Cloth Mask"],
            "masquerade_mask": ["Hard-Light Gala Mask", "Photonic Envoy Half-Mask", "Zero-G Ball Domino Mask"],
            "cyber_optics": ["Positronic Optic Array", "Multi-Spectrum Recon Optics", "Quantum Reticle Rig"],
            "respirator_half_mask": ["Atmo-Scrubber Half-Mask", "Colony Hazard Respirator", "Compact Rebreather Mask"],
            "tactical_eyewear": ["Impact-Rated Recon Goggles", "Star-Marine Flash Shades", "Ballistic Hull Eyewear"],
        },
        "prefixes_t3": ["Titanium", "Composite", "Field", "Standard-Issue", "Carbon-Alloy", "Ceramic"],
        "prefixes_t2": ["Overcharged", "Plasma-Infused", "Nanite-Lined", "Quantum-Phase", "Cryo-Cooled"],
        "prefixes_t1": ["Supernova", "Singularity", "Antimatter", "Chrono-Phase", "Omni-Core"],
        "suffixes_t2": ["of the Vanguard", "of Vector-Lock", "of Phase-Shift", "of the Orbital Marine"],
        "suffixes_t1": ["of Stellar Superiority", "of the Singularity Core", "of Cosmic Clarity", "of Absolute Zero"],
    },
    "nuclear_post_apocalypse": {
        "archetype_names": {
            "ar_glasses": ["Cracked Pip-Goggles", "Scrap HUD Spectacles", "Jury-Rigged Targeting Glasses"],
            "tech_visor": ["Cracked Tactical Visor", "Jury-Rigged Scav Visor", "Salvaged HUD Visor"],
            "gas_mask": ["Military Surplus Gas Mask", "Canister Rad-Respirator", "Hose-Fed Fallout Mask"],
            "monocle": ["Cracked Watch-Glass Monocle", "Welder's Eyepiece Lens", "Scrap Scrying Glass"],
            "reading_glasses": ["Taped Pre-War Reading Glasses", "Bent Wire Library Specs", "Bunker Archivist Glasses"],
            "sunglasses": ["Scratched Highwayman Shades", "Pre-War Aviator Sunglasses", "Ash-Glare Tinted Specs"],
            "steampunk_goggles": ["Dust-Bowl Brass Goggles", "Welder's Scrap Goggles", "Raider Motorcycle Goggles"],
            "cloth_mask": ["Ash-Stained Bandana Mask", "Rad-Dust Rag Wrap", "Scavenger Cloth Faceguard"],
            "masquerade_mask": ["Painted Porcelain Raider Mask", "Scrap-Tin Festival Mask", "Bone-Trimmed Half-Mask"],
            "cyber_optics": ["Salvaged Targeting Optics", "Battery-Rigged Night Optics", "Corroded Recon Oculars"],
            "respirator_half_mask": ["Taped Charcoal Half-Mask", "Surplus Rad-Respirator", "Filter-Canister Nose Mask"],
            "tactical_eyewear": ["Shattered Riot Goggles", "Pre-War Ballistic Glasses", "Sandstorm Combat Eyewear"],
        },
        "prefixes_t3": ["Scrap-Metal", "Rusty", "Jury-Rigged", "Weathered", "Makeshift", "Lead-Lined"],
        "prefixes_t2": ["Rad-Hardened", "Reinforced-Steel", "Wasteland-Master", "Gamma-Tuned", "Dust-Sealed"],
        "prefixes_t1": ["Doomsday", "Nuclear-Winter", "Apex-Scavenger", "Bunker-Heir's", "Irradiated"],
        "suffixes_t2": ["of the Scavenger", "of Rust & Ruin", "of the Fallout Shelter", "of Ash-Proof Sight"],
        "suffixes_t1": ["of Total Survival", "of the Wasteland Sovereign", "of the Rad-Storm", "of Clear Horizons"],
    },
    "dark_fantasy": {
        "archetype_names": {
            "ar_glasses": ["Hex-Glass Spectacles", "Corpse-Gazing Lorgnette", "Mourning Veil Glasses"],
            "tech_visor": ["Oculus of Hex-Sight", "Blood-Glass Scrying Visor", "Inquisitor's Brass Visor"],
            "gas_mask": ["Corpse-Ash Death Mask", "Bone-Carved Ash-Filter", "Plague-Doctor Iron Muzzle"],
            "monocle": ["Corpse-Eye Magnifier", "Hex-Weaver's Smoky Monocle", "Sanguine Glass Eyepiece"],
            "reading_glasses": ["Tarnished Crypt-Scribe Specs", "Black-Iron Reading Glasses", "Gothic Half-Moon Spectacles"],
            "sunglasses": ["Obsidian Mourning Shades", "Eclipse-Tinted Spectacles", "Widow's Smoked Lenses"],
            "steampunk_goggles": ["Grave-Digger's Brass Goggles", "Alchemist's Blight Goggles", "Iron-Rimmed Ash Goggles"],
            "cloth_mask": ["Mourner's Black Linen Mask", "Executioner's Mouth Wrap", "Crypt-Dust Silk Scarf"],
            "masquerade_mask": ["Weeping Porcelain Half-Mask", "Obsidian Raven Domino Mask", "Bone-Filigree Ball Mask"],
            "cyber_optics": ["Abyssal Oculus Rig", "Hex-Bound Third-Eye Lens", "Eldritch Sight Array"],
            "respirator_half_mask": ["Incense-Lined Plague Half-Mask", "Ash-Bound Filter Mask", "Sanguine Miasma Guard"],
            "tactical_eyewear": ["Witch-Hunter's Amber Goggles", "Blight-Shield Field Specs", "Inquisitorial Sight-Glasses"],
        },
        "prefixes_t3": ["Blood-Stained", "Weathered", "Grim", "Ashen", "Tarnished", "Grave-Dug"],
        "prefixes_t2": ["Hex-Forged", "Cursed", "Grave-Tainted", "Sanguine", "Shadow-Veiled"],
        "prefixes_t1": ["Eldritch", "Abyssal-Vein", "Death-Lord's", "Blood-Pact", "Marrow-Forged"],
        "suffixes_t2": ["of Torment", "of the Pale Moon", "of the Grave", "of Weeping Shadow"],
        "suffixes_t1": ["of Eternal Night", "of the Abyssal Void", "of the Desolate Throne", "of Dark Sight"],
    },
    "high_school": {
        "archetype_names": {
            "ar_glasses": ["Smart Study Glasses", "Fashion Blue-Light Specs", "Augmented Classroom Glasses"],
            "tech_visor": ["Robotics Club HUD Visor", "Esports Display Visor", "Lab Projection Visor"],
            "gas_mask": ["Science Lab Safety Respirator", "Art Club Paint Mask", "Industrial Workshop Mask"],
            "monocle": ["Reading Magnifier Lens", "Retro Costume Monocle", "Drama Club Eyepiece"],
            "reading_glasses": ["Classic Tortoiseshell Glasses", "Student Reading Specs", "Round Wireframe Glasses"],
            "sunglasses": ["Trendy UV Sunglasses", "Summer Festival Shades", "Retro Club Sunglasses"],
            "steampunk_goggles": ["Cosplay Brass Goggles", "Shop Class Safety Goggles", "Festival Airship Goggles"],
            "cloth_mask": ["Cotton Allergy Mask", "Sleek Black Fashion Mask", "Pastel Cloth Face Mask"],
            "masquerade_mask": ["Drama Club Masquerade Mask", "School Festival Domino Mask", "Velvet Prom Half-Mask"],
            "cyber_optics": ["AR Gaming Optics", "Robotics Sensor Eyepiece", "Drone-Pilot FPV Optics"],
            "respirator_half_mask": ["Chemistry Lab Half-Mask", "Spray-Paint Filter Mask", "Woodshop Dust Respirator"],
            "tactical_eyewear": ["Airsoft Safety Goggles", "Protective Sport Goggles", "Track Cycling Eyewear"],
        },
        "prefixes_t3": ["Standard", "Student", "Clean", "Campus", "Everyday", "Casual"],
        "prefixes_t2": ["Designer", "Tailored", "Trendy", "Honors", "Preppy", "Boutique"],
        "prefixes_t1": ["Valedictorian's", "Festival Champion's", "Custom-Crafted", "Student Council", "Iconic"],
        "suffixes_t2": ["of the Study Group", "of Style", "of Youth", "of Clarity"],
        "suffixes_t1": ["of Everlasting Memories", "of the Grand Festival", "of the Honor Roll", "of Campus Legend"],
    },
}


def normalize_facewear_scenario(scenario: str) -> str:
    """Normalizes scenario string to canonical facewear genre key."""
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
    if any(w in scen for w in ("school", "drama", "modern", "slice", "academy", "non_combat")):
        return "high_school"
    return "fantasy"


def roll_tier() -> int:
    """Rolls facewear rarity tier (1=5%, 2=25%, 3=70%)."""
    r = random.random()
    if r < 0.05:
        return 1
    if r < 0.30:
        return 2
    return 3


def generate_random_equipment(
    scenario: str = "fantasy",
    slot: str = "Face",
    tier: Optional[int] = None,
    archetype: Optional[str] = None,
) -> Dict[str, Any]:
    """Generates a procedurally themed Facewear item for the canonical 'Face' slot."""
    item_tier = tier if tier in (1, 2, 3) else roll_tier()
    scen_key = normalize_facewear_scenario(scenario)

    try:
        from content.scenario_data import is_non_combat_scenario
        is_non_combat = is_non_combat_scenario(scenario) or scen_key == "high_school"
    except ValueError:
        is_non_combat = scen_key == "high_school"

    pool_dict = NON_COMBAT_FACEWEAR_ARCHETYPES if is_non_combat else FACEWEAR_ARCHETYPES

    if archetype and archetype in pool_dict:
        arch = archetype
    elif archetype and archetype in FACEWEAR_ARCHETYPES and not is_non_combat:
        arch = archetype
    else:
        arch = random.choice(list(pool_dict.keys()))

    base_data = FACEWEAR_ARCHETYPES[arch]
    tier_mult = 1.0 if item_tier == 3 else (1.20 if item_tier == 2 else 1.45)

    base_dt = int(round(base_data["base_dt"] * tier_mult)) if base_data["base_dt"] > 0 else 0
    type_dt = (
        {k: int(round(v * tier_mult)) for k, v in base_data.get("type_dt", {}).items()}
        if base_dt > 0
        else {}
    )

    stat_mods: Dict[str, Any] = {}
    for k, v in base_data.get("stat_modifiers", {}).items():
        if k in ("int", "luck", "luk", "str", "end", "agi"):
            continue
        if isinstance(v, float):
            stat_mods[k] = round(v * tier_mult, 2)
        elif isinstance(v, int):
            scaled = int(round(v * tier_mult))
            if k in ("cha", "per"):
                scaled = max(-1, min(1, scaled))
            stat_mods[k] = scaled
        else:
            stat_mods[k] = v

    if base_dt > 0:
        stat_mods["base_dt"] = base_dt

    scen_affixes = SCENARIO_FACEWEAR_AFFIXES.get(scen_key, SCENARIO_FACEWEAR_AFFIXES["fantasy"])
    genre_names = scen_affixes.get("archetype_names", {}).get(arch, [arch.replace("_", " ").title()])
    base_name = random.choice(genre_names)

    prefix_pool = scen_affixes.get(f"prefixes_t{item_tier}", ["Fine"])
    suffix_pool = scen_affixes.get(f"suffixes_t{item_tier}", ["of Clarity"])
    prefix = random.choice(prefix_pool)
    if item_tier == 3:
        name = f"{prefix} {base_name}"
    else:
        name = f"{prefix} {base_name} {random.choice(suffix_pool)}"

    metadata: Dict[str, Any] = {
        "name": name,
        "tier": item_tier,
        "slot": "Face",
        "item_type": "Facewear",
        "archetype": arch,
        "mass": base_data.get("mass", "light"),
        "handedness": base_data.get("handedness", "Versatile"),
        "armor_type": base_data.get("armor_type", "unarmored"),
        "base_dt": base_dt,
        "type_dt": type_dt,
        "tags": copy.deepcopy(base_data["tags"]),
        "stat_modifiers": stat_mods,
    }

    return {
        "name": name,
        "item_type": "Facewear",
        "slot": "Face",
        "effect": serialize_item(metadata),
        "metadata": metadata,
        "slot_cost": 1,
    }


def format_equipment_card(metadata: Dict[str, Any]) -> str:
    """Formats a player-facing facewear card without raw HP/MP/DT/DC numbers or JSON tags."""
    tier = metadata.get("tier", 3)
    name = metadata.get("name", "Facewear")
    arch = str(metadata.get("archetype", "facewear")).replace("_", " ").title()
    traits_raw = metadata.get("tags", {})
    traits: list[str] = []
    if isinstance(traits_raw, dict):
        traits = [str(t).replace("_", " ").title() for t in traits_raw.get("special_traits", [])]
    elif isinstance(traits_raw, list):
        traits = [str(t).replace("_", " ").title() for t in traits_raw]

    has_guard = int(metadata.get("base_dt", 0) or 0) > 0
    guard_label = "Reinforced Guard" if has_guard else "Light Civilian Fit"
    type_dt = metadata.get("type_dt", {})
    res_labels = ", ".join(k.replace("_", " ").title() for k, v in type_dt.items() if v > 0) or "None"
    trait_line = ", ".join(traits) if traits else "Standard Eyewear"

    lines = [
        f"**{name}** (Tier {tier} Facewear — {arch})",
        f"• **Profile**: {guard_label}",
        f"• **Traits**: {trait_line}",
        f"• **Coverage Against**: {res_labels}",
    ]
    return "\n".join(lines)
