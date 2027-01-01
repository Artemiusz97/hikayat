from __future__ import annotations
from collections import Counter
import random
from types import MappingProxyType
from typing import Any, Dict, Mapping, Optional, Sequence

from mechanics.items.tags import is_narrative_item
from mechanics.items.envelope import extract_item_envelope

# -----------------------------------------------------------------------------
# CIVILIAN CLOTHING ARCHETYPES
# Standard clothing provides combat mobility/defense (EVA, ACC, minor DR%),
# style cohesion, and social_affinity_bonus / impression_bonus — never Core
# Attribute bonuses (STR, PER, END, CHA, INT, AGI, LUK).
# NON-ARMOR WEARABLES DO NOT GRANT DT (base_dt: 0, type_dt: {}).
# -----------------------------------------------------------------------------

CLOTHING_INNER_TOPS: Dict[str, Dict[str, Any]] = {
    "casual_shirt": {
        "style": "casual",
        "social_modifiers": {"eva": 2},
        "social_flags": ["comfortable"]
    },
    "blouse": {
        "style": "formal",
        "social_modifiers": {"eva": 1},
        "social_flags": ["elegant"]
    },
    "school_uniform_top": {
        "style": "academic_uniform",
        "social_modifiers": {"eva": 1},
        "social_flags": ["neat"]
    },
    "robe": {
        "style": "traditional",
        "full_body": True,
        "social_modifiers": {"eva": 1},
        "social_flags": ["mystic"]
    },
    "tunic": {
        "style": "casual",
        "social_modifiers": {"eva": 2},
        "social_flags": ["simple"]
    },
    "corset": {
        "style": "period_couture",
        "social_modifiers": {"eva": -1, "physical_res": 3},
        "social_flags": ["alluring", "structured", "imposing"]
    },
    "tank_top": {
        "style": "athletic",
        "social_modifiers": {"eva": 3},
        "social_flags": ["athletic", "breathable", "bold"]
    },
    "sweater": {
        "style": "cozy",
        "social_modifiers": {"ice_res": 4},
        "social_flags": ["warm", "intellectual", "cozy"]
    },
    "bodysuit_top": {
        "style": "futuristic",
        "social_modifiers": {"eva": 3},
        "social_flags": ["aerodynamic", "sleek", "ergonomic"]
    },
    "cropped_uniform_top": {
        "style": "revealing",
        "social_modifiers": {"eva": 2},
        "social_flags": ["provocative", "revealing", "rebellious"]
    },
    "unbuttoned_blouse": {
        "style": "revealing",
        "social_modifiers": {"eva": 2},
        "social_flags": ["provocative", "revealing", "alluring"]
    },
    # New one-piece / inner staples
    "dress": {
        "style": "formal",
        "full_body": True,
        "social_modifiers": {"eva": 1},
        "social_flags": ["elegant", "one_piece"]
    },
    "jumpsuit": {
        "style": "casual",
        "full_body": True,
        "social_modifiers": {"eva": 2, "physical_res": 2},
        "social_flags": ["utilitarian", "one_piece"]
    },
    "undershirt": {
        "style": "casual",
        "social_modifiers": {"eva": 2},
        "social_flags": ["comfortable", "breathable"]
    },
}

CLOTHING_OUTER_TOPS: Dict[str, Dict[str, Any]] = {
    "cardigan": {
        "style": "preppy",
        "social_modifiers": {"eva": 1},
        "social_flags": ["comfortable", "academic", "outerwear"]
    },
    "school_vest": {
        "style": "academic_uniform",
        "social_modifiers": {"eva": 1},
        "social_flags": ["neat", "academic", "outerwear"]
    },
    "jacket": {
        "style": "streetwear",
        "social_modifiers": {"eva": 2},
        "social_flags": ["cool", "outerwear"]
    },
    "hoodie": {
        "style": "cozy",
        "social_modifiers": {"eva": 3},
        "social_flags": ["comfortable", "relaxed", "outerwear"]
    },
    "waistcoat": {
        "style": "period_formal",
        "social_modifiers": {"eva": 1},
        "social_flags": ["dapper", "tailored", "vintage", "outerwear"]
    },
    "tailcoat": {
        "style": "period_formal",
        "social_modifiers": {"eva": 1},
        "social_flags": ["aristocratic", "regal", "ceremonial", "outerwear"]
    },
    "duster_coat": {
        "style": "outerwear",
        "social_modifiers": {"acc": 1, "eva": 1, "physical_res": 4, "ice_res": 5},
        "social_flags": ["rugged", "mysterious", "weatherproof", "outerwear"]
    },
    "shawl": {
        "style": "period_casual",
        "social_modifiers": {"eva": 2, "ice_res": 4},
        "social_flags": ["cozy", "graceful", "vintage", "outerwear"]
    },
    "leather_jacket": {
        "style": "streetwear",
        "social_modifiers": {"physical_res": 5},
        "social_flags": ["rebellious", "tough", "cool", "outerwear"]
    },
    "blazer": {
        "style": "formal",
        "social_modifiers": {"eva": 1},
        "social_flags": ["professional", "authoritative", "outerwear"]
    },
    "techwear_anorak": {
        "style": "techwear",
        "social_modifiers": {"eva": 2, "acc": 1, "energy_res": 3},
        "social_flags": ["waterproof", "tactical", "modular", "outerwear"]
    },
    "holo_jacket": {
        "style": "futuristic",
        "social_modifiers": {"eva": 1, "energy_res": 4},
        "social_flags": ["luminous", "high_tech", "flamboyant", "outerwear"]
    },
    # New outer staples
    "trenchcoat": {
        "style": "outerwear",
        "social_modifiers": {"eva": 1, "physical_res": 3, "ice_res": 4},
        "social_flags": ["weatherproof", "classic", "outerwear"]
    },
    "cloak": {
        "style": "outerwear",
        "social_modifiers": {"eva": 1, "ice_res": 5},
        "social_flags": ["flowing", "weatherproof", "outerwear"]
    },
    "raincoat": {
        "style": "outerwear",
        "social_modifiers": {"eva": 1, "water_res": 6},
        "social_flags": ["waterproof", "practical", "outerwear"]
    },
    "winter_coat": {
        "style": "outerwear",
        "social_modifiers": {"ice_res": 6},
        "social_flags": ["warm", "insulated", "weatherproof", "outerwear"]
    },
}

CLOTHING_TOPS: Mapping[str, Dict[str, Any]] = MappingProxyType({
    **CLOTHING_INNER_TOPS,
    **CLOTHING_OUTER_TOPS,
})

CLOTHING_BOTTOMS: Dict[str, Dict[str, Any]] = {
    # Existing core bottoms
    "micro_pleated_skirt": {
        "style": "revealing",
        "social_modifiers": {"eva": 2},
        "social_flags": ["provocative", "revealing", "short_hem"]
    },
    "trousers": {
        "style": "formal",
        "social_modifiers": {"eva": 1},
        "social_flags": ["professional"]
    },
    "skirt": {
        "style": "casual",
        "social_modifiers": {"eva": 2},
        "social_flags": ["breezy"]
    },
    "shorts": {
        "style": "athletic",
        "social_modifiers": {"eva": 3},
        "social_flags": ["active"]
    },
    "slacks": {
        "style": "academic_uniform",
        "social_modifiers": {"eva": 1},
        "social_flags": ["neat"]
    },
    "jeans": {
        "style": "casual",
        "social_modifiers": {"eva": 2, "physical_res": 2},
        "social_flags": ["durable"]
    },

    # Steampunk & Period Bottoms
    "breeches": {
        "style": "period_formal",
        "social_modifiers": {"eva": 2},
        "social_flags": ["vintage", "aristocratic", "riding"]
    },
    "bustle_skirt": {
        "style": "period_couture",
        "social_modifiers": {"eva": -1, "physical_res": 3},
        "social_flags": ["magnificent", "voluminous", "stately"]
    },
    "culottes": {
        "style": "period_casual",
        "social_modifiers": {"eva": 2},
        "social_flags": ["versatile", "breezy", "practical"]
    },
    "bloomers": {
        "style": "period_casual",
        "social_modifiers": {"eva": 2},
        "social_flags": ["comfortable", "whimsical", "historical"]
    },

    # Modern & Streetwear Bottoms
    "cargo_pants": {
        "style": "streetwear",
        "social_modifiers": {"acc": 1, "eva": 1, "physical_res": 3},
        "social_flags": ["tactical", "multi_pocket", "rugged"]
    },
    "sweatpants": {
        "style": "athletic",
        "social_modifiers": {"eva": 3},
        "social_flags": ["relaxed", "comfortable", "flexible"]
    },
    "leggings": {
        "style": "athletic",
        "social_modifiers": {"eva": 3},
        "social_flags": ["streamlined", "flexible", "lightweight"]
    },
    "kilt": {
        "style": "traditional",
        "social_modifiers": {"eva": 2},
        "social_flags": ["traditional", "breezy", "bold"]
    },

    # Futuristic & Cyberpunk Bottoms
    "techwear_joggers": {
        "style": "techwear",
        "social_modifiers": {"eva": 2, "acc": 1, "physical_res": 3},
        "social_flags": ["harness_strapped", "waterproof", "modular"]
    },
    "syn_leather_pants": {
        "style": "cyberpunk",
        "social_modifiers": {"physical_res": 4},
        "social_flags": ["sleek", "edgy", "glossy"]
    }
}

SCHOOL_EXCLUSIVE_ARCHETYPES: frozenset[str] = frozenset({
    "school_uniform_top",
    "cropped_uniform_top",
    "school_vest",
    "micro_pleated_skirt",
    "cardigan",
    "unbuttoned_blouse",
})

NON_SCHOOL_CLOTHING_INNER_TOPS: tuple[str, ...] = tuple(
    k for k in CLOTHING_INNER_TOPS.keys() if k not in SCHOOL_EXCLUSIVE_ARCHETYPES
)

NON_SCHOOL_CLOTHING_OUTER_TOPS: tuple[str, ...] = tuple(
    k for k in CLOTHING_OUTER_TOPS.keys() if k not in SCHOOL_EXCLUSIVE_ARCHETYPES
)

NON_SCHOOL_CLOTHING_TOPS: tuple[str, ...] = tuple(
    k for k in CLOTHING_TOPS.keys() if k not in SCHOOL_EXCLUSIVE_ARCHETYPES
)

NON_SCHOOL_CLOTHING_BOTTOMS: tuple[str, ...] = tuple(
    k for k in CLOTHING_BOTTOMS.keys() if k not in SCHOOL_EXCLUSIVE_ARCHETYPES
)

# -----------------------------------------------------------------------------
# SCENARIO-SPECIFIC CLOTHING VOCABULARY & CUTS
# -----------------------------------------------------------------------------

SCENARIO_CLOTHING_AFFIXES: Dict[str, Dict[str, Any]] = {
    "fantasy": {
        "archetype_names": {
            # Tops
            "casual_shirt": ["Spun-Linen Shirt", "Peasant Undershirt", "Traveler's Blouse", "Linen Shirt"],
            "blouse": ["Embroidered Silk Blouse", "Courtly Chemise", "Lace Bodice", "Silk Blouse"],
            "school_uniform_top": ["Magic Academy Vestment", "Novice Scholar Shirt", "Apprentice Robelet"],
            "jacket": ["Leather Jerkin", "Embroidered Doublet", "Traveler's Mantle", "Hunter's Vest"],
            "hoodie": ["Traveler's Cloak-Hood", "Wayfarer's Cowl", "Forester's Poncho"],
            "robe": ["Mystic Silk Robes", "Sorcerer's Cassock", "Apprentice Frock", "Woolen Robe"],
            "tunic": ["Embroidered Tunic", "Woolen Tunic", "Peasant Smock", "Linen Tunic"],
            "waistcoat": ["Embroidered Velvet Vest", "Courtier's Waistcoat", "Noble Brocade Vest"],
            "corset": ["Lace-Up Maiden's Bodice", "Embroidered Velvet Stays", "Huntswoman's Leather Corset"],
            "tailcoat": ["Court Archduke's Doublet", "Grand Master's Frock Coat", "Royal Chamberlain Coat"],
            "duster_coat": ["Ranger's Weathered Duster", "Wayfarer's Heavy Mantle", "Warden's Travel Coat"],
            "shawl": ["Woolen Hearth-Shawl", "Elven-Woven Shoulder Wrap", "Silk Maiden's Mantilla"],
            "tank_top": ["Gladiator's Linen Undershirt", "Acrobat's Boddice Wrap", "Training Vest"],
            "sweater": ["Chunky Woolen Knit", "Highland Knitted Pullover", "Monastery Spun Sweater"],
            "leather_jacket": ["Reinforced Hide Jerkin", "Brawler's Studded Vest", "Grizzled Tracker's Coat"],
            "blazer": ["Guildmaster's Pressed Coat", "Chancellor's Trimmed Doublet", "Academy Master's Jacket"],
            "techwear_anorak": ["Enchanted Weather-Cloak", "Wind-Strider Poncho", "Runed Travel Anorak"],
            "bodysuit_top": ["Acrobat's Silk Leotard", "Shadow-Weave Undersuit", "Elven Skin-Tunic"],
            "holo_jacket": ["Glimmer-Silk Starlight Coat", "Prismatic Mirage Mantle", "Fey-Weave Glamour Robe"],
            "dress": ["Embroidered Linen Gown", "Elven Silk Evening Dress", "Traveler's Meadow Dress"],
            "jumpsuit": ["Acrobat's Stitched Jumpsuit", "Alchemist's Work Coverall", "Scout's One-Piece Garb"],
            "undershirt": ["Spun-Linen Undershirt", "Breathable Cotton Shift", "Woven Base Tunic"],
            "trenchcoat": ["Ranger's Oilskin Trenchcoat", "Wayfarer's Long Coat", "Storm-Ward Greatcoat"],
            "cloak": ["Hooded Traveler's Cloak", "Emerald Forest Cloak", "Woolen Warden's Cloak"],
            "raincoat": ["Waxed Canvas Raincoat", "Oilskin Storm Slicker", "Repellent Travel Coat"],
            "winter_coat": ["Fur-Trimmed Wool Coat", "Heavy Hearth Greatcoat", "Quilted Winter Mantle"],
            # Bottoms
            "trousers": ["Traveler's Breeches", "Linen Hose", "Leather-Trimmed Trousers"],
            "skirt": ["Layered Wool Skirt", "Embroidered Peasant Skirt", "Maiden's Long Skirt"],
            "shorts": ["Riding Breeches", "Short Trousers", "Linen Knickers"],
            "slacks": ["Courtier's Slacks", "Gilded Hose", "Formal Trousers"],
            "jeans": ["Roughspun Canvas Breeches", "Toughhide Trousers", "Sturdy Work Pants"],
            "breeches": ["High-Waisted Riding Breeches", "Noble Velvet Court Breeches", "Cavalier Hose"],
            "bustle_skirt": ["Embroidered Royal Ballgown Skirt", "Tiered Velvet Crinoline", "Courtier's Brocade Skirt"],
            "culottes": ["Swashbuckler Split-Skirt", "Falconer's Divided Skirt", "Riding Culottes"],
            "bloomers": ["Lace-Trimmed Under-Bloomers", "Apprentice's Ruffled Pantaloons", "Homestead Bloomers"],
            "cargo_pants": ["Tracker's Pouch-Breeches", "Forager's Canvas Pants", "Wayfarer's Utility Hose"],
            "sweatpants": ["Monastery Drawstring Pants", "Fleece Rest-Hose", "Homestead Cozy Trousers"],
            "leggings": ["Silk Dance Tights", "Hunter's Deerskin Leggings", "Fey-Woven Hose"],
            "kilt": ["Highland Tartan Great Kilt", "Clansman's Pleated Kilt", "Warden's Belted Plaid"],
            "techwear_joggers": ["Scout's Buckled Canvas Pants", "Ranger's Multi-Strap Breeches", "Wind-Weave Trousers"],
            "syn_leather_pants": ["Fitted Beast-Hide Trousers", "Shadow-Thief Leather Pants", "Dark-Stalker Leathers"]
        },
        "prefixes": {
            3: ["Simple", "Spun-Linen", "Peasant", "Traveler's", "Sturdy", "Homestead", "Neat"],
            2: ["Enchanted", "Rune-Embroidered", "Gilded-Silk", "Mithril-Threaded", "Elven-Woven"],
            1: ["Masterwork", "Archon-Weave", "Celestial-Silk", "Ancient Royalty's", "Mythic"]
        },
        "suffixes": {
            2: ["of Elegance", "of the Court", "of Grace", "of Subtle Charms", "of the Woodland"],
            1: ["of the Archon", "of Royal Lineage", "of the Silver Dawn", "of Peerless Splendor"]
        }
    },
    "steampunk": {
        "archetype_names": {
            # Tops
            "casual_shirt": ["Work Shirt", "Cravat Shirt", "Linen Workshirt", "Collared Shirt"],
            "blouse": ["Corseted Blouse", "Lace-Trimmed Blouse", "High-Collar Blouse"],
            "school_uniform_top": ["Academy Vestment", "Apprentice Waistcoat", "Scholastic Smock"],
            "jacket": ["Tweed Jacket", "Brass-Buttoned Waistcoat", "Tailored Tailcoat", "Aviator Jacket"],
            "hoodie": ["Cowl Smock", "Grease-Monkey Shawl", "Boiler Cowl"],
            "robe": ["Alchemical Smock", "Aether-Weaver Robe", "Gentleman's Dressing Gown"],
            "tunic": ["Machinist Smock", "Brass-Trimmed Tunic", "Mechanic Vest"],
            "waistcoat": ["Brass-Buttoned Brocade Waistcoat", "Clockmaker's Doublet Vest", "Artificer's Damask Waistcoat"],
            "corset": ["Steel-Boned Leather Corset", "Riveted Copper Underbust Corset", "Clockwork Gear-Bodice"],
            "tailcoat": ["Victorian Silk Morning Coat", "Gentleman's Formal Tailcoat", "Baron's Double-Breasted Tailcoat"],
            "duster_coat": ["Aeronaut's Oilcloth Duster", "Steam-Train Stoker Greatcoat", "Inspector's Heavy Trenchcoat"],
            "shawl": ["Crocheted Smog-Shawl", "Victorian Woolen Wrap", "Lace Mantilla Capelet"],
            "tank_top": ["Boiler-Stoker Ribbed Undershirt", "Pugilist's Athletic Singlet", "Machinist Sleeveless Shirt"],
            "sweater": ["Cable-Knit Harbor Pullover", "Woolen Boiler-Tender Sweater", "High-Neck Smog Cardigan"],
            "leather_jacket": ["Aviator's Distressed Leather Bomber", "Riveted Aeronaut Vest", "Machinist Hide Coat"],
            "blazer": ["Steam-Guild Crest Blazer", "Patent Office Inspector Blazer", "Savile Row Pinstripe Blazer"],
            "techwear_anorak": ["Pneumatic-Vented Smock", "Vulcanized Rubber Raincoat", "Aetheric Bellows Pullover"],
            "bodysuit_top": ["Galvanic Insulated Under-Jumpsuit", "Aeronaut Flight Leotard", "Diver's Compression Top"],
            "holo_jacket": ["Aetheric Prismatic Greatcoat", "Voltaic Coil Trim Jacket", "Fluorescent Phosphor Vest"],
            "dress": ["Victorian Tea Dress", "Silk Bustle Gown", "Lace-Trimmed Parlor Dress"],
            "jumpsuit": ["Machinist's Boiler Jumpsuit", "Aeronaut Flight Coverall", "Steam-Dock Overalls"],
            "undershirt": ["Ribbed Cotton Undershirt", "Victorian Linen Chemise", "Workshop Base Tee"],
            "trenchcoat": ["Detective's Belted Trenchcoat", "Smog-Resistant Overcoat", "Brass-Buttoned Trench"],
            "cloak": ["Victorian Opera Cloak", "Waxed Smog-Proof Cloak", "Coal-Fog Traveling Cloak"],
            "raincoat": ["Vulcanized Mackintosh Raincoat", "Oiled Canvas Slicker", "Waterproof Dock Coat"],
            "winter_coat": ["Heavy Tweed Winter Coat", "Fur-Collared Aeronaut Coat", "Double-Breasted Wool Overcoat"],
            # Bottoms
            "trousers": ["Pinstripe Trousers", "Pleated Slacks", "Woolen Trousers"],
            "skirt": ["Bustle Skirt", "Pleated Tweed Skirt", "A-Line Long Skirt"],
            "shorts": ["Aviator Knickers", "Mechanic Shorts", "Work Bermudas"],
            "slacks": ["Tailored Pinstripe Slacks", "Victorian Dress Slacks"],
            "jeans": ["Heavy Denim Dungarees", "Reinforced Canvas Trousers", "Oilcloth Pants"],
            "breeches": ["Victorian Riding Breeches", "Aeronaut High-Waist Jodhpurs", "Gentleman's Velvet Breeches"],
            "bustle_skirt": ["Steel-Caged Brocade Bustle Skirt", "Tiered Lace Victorian Crinoline", "Gothic Velvet Bustle"],
            "culottes": ["Velocipede Bicycling Culottes", "Split-Skirts for Aeronautics", "Pleated Canvas Culottes"],
            "bloomers": ["Ruffled Lace Pantaloons", "Victorian Gymnasium Bloomers", "Silk Under-Linen Bloomers"],
            "cargo_pants": ["Machinist Pouch-Pants", "Boiler-Room Utility Trousers", "Artificer Multi-Pocket Chinos"],
            "sweatpants": ["Stoker's Drawstring Lounge Pants", "Woolen Training Joggers", "Loom-Spun Hearth Pants"],
            "leggings": ["Galvanic Thermal Leggings", "Ribbed Woolen Tights", "Aeronaut Flight Under-Tights"],
            "kilt": ["Brass-Pinned Pleated Kilt", "Highland Artificer Tartan Kilt", "Heavy Tweed Belted Plaid"],
            "techwear_joggers": ["Harness-Rigged Clockwork Joggers", "Aether-Insulated Utility Pants", "Brass-Grommet Cargo Pants"],
            "syn_leather_pants": ["Oiled Hide Steampunk Leathers", "Riveted Biker Pants", "Boiler-Treated Leather Trousers"]
        },
        "prefixes": {
            3: ["Tweed", "Brass-Trimmed", "Copper-Lined", "Oilcloth", "Starch-Pressed", "Woolen", "Canvas"],
            2: ["Aether-Insulated", "Galvanic-Threaded", "Gilded-Brocade", "Pneumatic-Tailored", "Velvet-Lined"],
            1: ["Grand Victorian", "Master Artificer's", "Aether-Sovereign's", "Royal Academy", "Dreadnought-Loom"]
        },
        "suffixes": {
            2: ["of High Society", "of the Clockwork Guild", "of Steam & Velvet", "of the Aeronaut"],
            1: ["of the Grand Victorian Era", "of the Artificer Sovereign", "of the Imperial Gentry", "of the High Boiler"]
        }
    },
    "cyberpunk": {
        "archetype_names": {
            # Tops
            "casual_shirt": ["Compression Tee", "Mesh Undershirt", "Tech Tee", "Holo-Tee"],
            "blouse": ["Corporate Silk Shirt", "Sleek Bodysuit Top", "Synthetic Chiffon Blouse"],
            "school_uniform_top": ["MegaCorp Academy Top", "Prep Tech-Vest", "Corporate Cadet Shirt"],
            "jacket": ["Tech-Wear Bomber", "LED Windbreaker", "Holographic Duster", "Synth-Leather Jacket"],
            "hoodie": ["Oversized Tech-Hoodie", "Cowl Pullover", "Netrunner Shadow-Hoodie"],
            "robe": ["Monolithic Kimono", "Holo-Draped Haori", "Augment Technician Smock"],
            "tunic": ["Combat Undershirt", "Nanite Mesh Tunic", "Utility Vest"],
            "waistcoat": ["Kevlar-Lined Formal Vest", "Smart-Fiber Holo-Vest", "Corporate Executive Waistcoat"],
            "corset": ["Carbon-Ribbed Exoskeleton Corset", "Neon Underbust Synth-Corset", "Sub-Dermal Rig Bodice"],
            "tailcoat": ["Neo-Victorian Cyber Tailcoat", "Executive Evening Tux Coat", "Syndicate High-Collar Tails"],
            "duster_coat": ["Netrunner Longcoat", "Optic-Camo Trenchcoat", "Militech Heavy Weather Duster"],
            "shawl": ["Thermal-Weave Shoulder Wrap", "Reflective Cyber-Shawl", "Holo-Fringe Capelet"],
            "tank_top": ["Mesh Cyber-Tank", "Ribbed Crop Workout Top", "Netrunner Cooling Undershirt"],
            "sweater": ["Distressed Glitch-Knit Sweater", "Sub-Zero Thermal Pullover", "Oversized Cyber-Cardigan"],
            "leather_jacket": ["Armored Moto Biker Jacket", "Spiked Synth-Leather Jacket", "Rockstar Studded Bomber"],
            "blazer": ["Arasaka Tailored Cyber-Blazer", "Militech Monofilament Suit Jacket", "Corporate Slit Blazer"],
            "techwear_anorak": ["Molle-Strapped Carbon Anorak", "Waterproof Cyberdeck Pullover", "Ghost-Runner Shell Jacket"],
            "bodysuit_top": ["Nanite Compression Rashguard", "Sub-Dermal Biometric Top", "Reflective Street Bodysuit"],
            "holo_jacket": ["Neon-Piped Holographic Duster", "Photonic Glitch Bomber", "Prismatic LED Party Jacket"],
            "dress": ["High-Slit Synth-Silk Dress", "Holo-Trimmed Club Dress", "Minimalist Corpo Dress"],
            "jumpsuit": ["Street-Tech Utility Jumpsuit", "Carbon-Weave Flightsuit", "Mechanic's Cyber Coverall"],
            "undershirt": ["Compression Base Undershirt", "Cooling Mesh Tee", "Seamless Synth Tank"],
            "trenchcoat": ["Neo-Noir Tech Trenchcoat", "Rain-Slick Cyber Trench", "Reflective Seam Longcoat"],
            "cloak": ["Stealth-Fiber Street Cloak", "Holo-Edge Nomad Cloak", "Draped Techwear Mantle"],
            "raincoat": ["Translucent Vinyl Raincoat", "Neon-Sealed Acid Slicker", "Waterproof Shell Coat"],
            "winter_coat": ["Insulated Thermal Parka", "Padded Tech-Down Coat", "Heated Street Overcoat"],
            # Bottoms
            "trousers": ["Cargo Joggers", "Tech-Wear Trousers", "Tactical Chinos"],
            "skirt": ["Pleated Cyber-Skirt", "Holo-Fringe Skirt", "Neoprene Mini-Skirt"],
            "shorts": ["Synthetic Track Shorts", "Cargo Utility Shorts", "Bicycle Tech-Shorts"],
            "slacks": ["Corporate Slacks", "Carbon-Weave Slacks", "Militech Tailored Pants"],
            "jeans": ["Acid-Wash Cyber-Denims", "Reinforced Biker Jeans", "Distressed Street Jeans"],
            "breeches": ["Cyber-Cavalry Fitted Pants", "High-Tech Equestrian Trousers", "Tactical Jodhpurs"],
            "bustle_skirt": ["Neon-Piped Cyber-Bustle", "Carbon-Ribbed Tiered Skirt", "Gothic-Lolita Cyber-Skirt"],
            "culottes": ["Wide-Leg Cyber-Culottes", "Pleated Tech-Wear Split Skirt", "Asymmetrical Flow Trousers"],
            "bloomers": ["Goth-Tech Ruffled Shorts", "Cyber-Harajuku Bloomers", "Padded Gym Bloomers"],
            "cargo_pants": ["Baggy Skater Cargo Pants", "Tactical Molle Leg-Rig Pants", "Netrunner Multi-Pouch Chinos"],
            "sweatpants": ["Tapered Cyber Joggers", "Oversized Street Track Pants", "Fleece Tech Sweatpants"],
            "leggings": ["Sub-Dermal Circuit Leggings", "Compression Run-Tights", "High-Gloss Neoprene Leggings"],
            "kilt": ["Punk Utility Buckled Kilt", "Cyber-Samurai Pleated Wrap", "Tactical Molle Kilt"],
            "techwear_joggers": ["Strapped Cyber-Cargo Joggers", "Magnetic-Buckled Ankle Pants", "Waterproof Shell Joggers"],
            "syn_leather_pants": ["Mirror-Finish Synth Trousers", "Skin-Tight Biker Leathers", "Chrome-Riveted Moto Pants"]
        },
        "prefixes": {
            3: ["Street-Grade", "Neo-Chic", "Carbon-Weave", "Synth-Leather", "Cargo", "Mesh", "Polymer"],
            2: ["Smart-Woven", "Holographic", "Thermal-Regulated", "Nanite-Laced", "EMP-Shielded", "Sub-Dermal"],
            1: ["Arasaka Executive", "High-Roller", "Black-ICE Woven", "Zero-Day Tailored", "Ghost-Protocol"]
        },
        "suffixes": {
            2: ["of the Street Runner", "of Neon Nights", "of the Nightclub", "of Sub-Dermal Flair"],
            1: ["of the High-Roller", "of Cyber-Dominance", "of the Sprawl Elite", "of the Black Market Syndicate"]
        }
    },
    "sci_fi": {
        "archetype_names": {
            # Tops
            "casual_shirt": ["Thermal Undershirt", "Crew Duty Shirt", "Synthetic Poly-Tee", "Fleet Casual Top"],
            "blouse": ["Diplomatic Envoy Blouse", "Officer's Silk Tunic", "Starch-Pressed Federation Shirt"],
            "school_uniform_top": ["Space Academy Cadet Top", "Orbital Cadet Jacket", "Starfleet Junior Uniform"],
            "jacket": ["Zero-G Flight Jacket", "Station Security Shell", "Solar-Sailor Windbreaker"],
            "hoodie": ["Habitation Pod Pullover", "Astro-Tech Fleece Hoodie", "Orbital Lounge Cowl"],
            "robe": ["Consular Velvet Robe", "Stellar Navigator Shroud", "Cryo-Attendant Gown"],
            "tunic": ["Engine Room Smock", "Bio-Lab Smock", "Colonial Pioneer Tunic"],
            "waistcoat": ["Ambassadorial Brocade Vest", "Naval Formal Waistcoat", "Starlight Officer Vest"],
            "corset": ["Pressure-Compensating Bodice", "G-Force Support Stays", "Sub-Orbital Formal Corset"],
            "tailcoat": ["Interstellar Gala Tailcoat", "Fleet Admiral's Ceremonial Coat", "First Contact Evening Tails"],
            "duster_coat": ["Off-World Dust Duster", "Deep-Space Drifter Trench", "Atmospheric Re-entry Coat"],
            "shawl": ["Thermal-Fleece Shoulder Shawl", "Solar-Reflective Wrap", "Cryo-Recovery Capelet"],
            "tank_top": ["Zero-G Gym Singlet", "Pressurized Workout Tank", "Crew Athletic Undershirt"],
            "sweater": ["Merino Space-Wool Sweater", "Sub-Orbital High-Neck Knit", "Quarters Comfy Cardigan"],
            "leather_jacket": ["Spacer Hide Flight Jacket", "Meteor-Salvager Bomber", "Corsair Heavy Leather Vest"],
            "blazer": ["Planetary Governor Blazer", "Starfleet Officer Blazer", "Trade Federation Dress Jacket"],
            "techwear_anorak": ["Atmospheric Hazard Anorak", "EVA Tethered Windbreaker", "Solar-Flare Shield Pullover"],
            "bodysuit_top": ["Sub-Orbital Compression Undersuit", "Nanite Bio-Telemetry Top", "Zero-G Pilot Leotard"],
            "holo_jacket": ["Photonic Prismatic Flight Jacket", "Chromashift Aurora Duster", "Hard-Light Accent Coat"],
            "dress": ["Orbital Gala Evening Dress", "Diplomatic Envoy Gown", "Zero-G Pleated Dress"],
            "jumpsuit": ["Colony Crew Jumpsuit", "Engineering Duty Coverall", "Zero-G Flight Jumpsuit"],
            "undershirt": ["Thermal Base Undershirt", "Moisture-Wick Crew Tee", "Seamless Liner Shirt"],
            "trenchcoat": ["Off-World Expedition Trench", "Station Officer Longcoat", "Weather-Sealed Trenchcoat"],
            "cloak": ["Solar-Reflective Travel Cloak", "Thermal Void-Weave Cloak", "Consular Shoulder Cloak"],
            "raincoat": ["Hydro-Repel Colony Raincoat", "Synthetic Storm Slicker", "Atmospheric Shell Coat"],
            "winter_coat": ["Cryo-Thermal Field Parka", "Insulated Expedition Coat", "Zero-G Fleece Overcoat"],
            # Bottoms
            "trousers": ["Duty Uniform Trousers", "Fleet Creased Slacks", "Orbital Chinos"],
            "skirt": ["Federation Pleated Skirt", "Diplomatic A-Line Skirt", "Zero-G Magnetized Skirt"],
            "shorts": ["Station Athletic Shorts", "Pioneer Bermudas", "Habitat Rest Shorts"],
            "slacks": ["Starch-Pressed Deck Slacks", "Command Bridge Dress Slacks", "Colonial Officer Trousers"],
            "jeans": ["Heavy Work-Bay Canvas Pants", "Asteroid Miner Denims", "Reinforced Spacer Trousers"],
            "breeches": ["Space-Cavalry Jodhpurs", "Officer Riding Breeches", "Cadet High-Waist Pants"],
            "bustle_skirt": ["Grand Orbital Gala Bustle", "Tiered Fiber-Optic Crinoline", "Ambassadorial Stately Skirt"],
            "culottes": ["Zero-G Wide Split-Skirt", "Bridge Officer Culottes", "Airflow Station Culottes"],
            "bloomers": ["Bio-Habitat Lounge Bloomers", "Pressurized Ruffled Liners", "Quarters Cozy Bloomers"],
            "cargo_pants": ["Asteroid Miner Pouch Cargoes", "Drop-Ship Crew Pants", "Engineer Multi-Tool Pants"],
            "sweatpants": ["Habitat Lounge Joggers", "Fleet Athletic Sweatpants", "Off-Duty Fleece Pants"],
            "leggings": ["G-Force Anti-Blackout Leggings", "Thermal Deck Tights", "Seamless Space Tights"],
            "kilt": ["Clan MacStar Tartan Kilt", "Ceremonial Orbital Kilt", "Planetary Guard Plaid"],
            "techwear_joggers": ["Magnetic-Seam Cargo Joggers", "Pressurized Flight Trousers", "Atmospheric Drop Joggers"],
            "syn_leather_pants": ["Pressurized Synthetic Hide Pants", "Biker Spacer Leathers", "Smuggler Gloss Pants"]
        },
        "prefixes": {
            3: ["Standard-Issue", "Station-Grade", "Fleet-Spec", "Pressurized", "Thermal", "Polymer"],
            2: ["Quantum-Threaded", "Zero-G Woven", "Photonic", "Solar-Insulated", "Bio-Attuned"],
            1: ["Admiral's", "Stellar Sovereignty", "First-Contact", "Omega-Class", "Celestial-Loom"]
        },
        "suffixes": {
            2: ["of the Fleet Vanguard", "of the Colony", "of Zero-Gravity", "of Diplomatic Grace"],
            1: ["of Stellar Eminence", "of the Galactic Council", "of the Starborne Hegemony", "of Absolute Zero"]
        }
    },
    "nuclear_post_apocalypse": {
        "archetype_names": {
            # Tops
            "casual_shirt": ["Rad-Bleached Flannel", "Scavenger Scrap Shirt", "Burlap Undershirt", "Tattered Workshirt"],
            "blouse": ["Frayed Silk Chemise", "Weathered Lace Shirt", "Scavenged Satin Top"],
            "school_uniform_top": ["Pre-War Uniform Top", "Torn Cadet Vest", "Faded Campus Shirt"],
            "jacket": ["Spiked Scavenger Jacket", "Tire-Tread Reinforced Vest", "Wasteland Drifter Coat"],
            "hoodie": ["Scrap-Quilted Cowl", "Ash-Hood Poncho", "Rad-Storm Pullover"],
            "robe": ["Wasteland Cultist Robe", "Plague Shroud", "Mutant Hermit Garb"],
            "tunic": ["Burlap Smock", "Rough Hide Tunic", "Scrap-Stitched Top"],
            "waistcoat": ["Lead-Lined Scavenger Vest", "Pouch-Stitched Scrap Waistcoat", "Pre-War Tux Vest"],
            "corset": ["Bone-Ribbed Leather Bodice", "Scrap-Metal Boned Stays", "Raider Underbust Corset"],
            "tailcoat": ["Pre-War Baron's Tattered Tailcoat", "Grave-Lord's Frock Coat", "Charred Formal Tails"],
            "duster_coat": ["Rad-Wasteland Heavy Duster", "Highwayman Trenchcoat", "Scrap-Hide Longcoat"],
            "shawl": ["Ash-Covered Woolen Shawl", "Scrap-Blanket Poncho", "Tattered Burlap Wrap"],
            "tank_top": ["Scavenger Ribbed Crop Tank", "Dust-Stained Sleeveless Tee", "Pit-Fighter Undershirt"],
            "sweater": ["Moth-Eaten Heavy Knit", "Rad-Shelter Wool Pullover", "Frayed Cardigan"],
            "leather_jacket": ["Spiked Biker Scavenger Leather", "Road-Warrior Armored Jacket", "Distressed Rawhide Coat"],
            "blazer": ["Pre-War Mayor's Moth-Eaten Blazer", "Scavenged Pinstripe Coat", "Bunker Executive Jacket"],
            "techwear_anorak": ["Hazmat-Torn Storm Anorak", "Scavenged NBC Poncho", "Lead-Threaded Windbreaker"],
            "bodysuit_top": ["Old-World Pilot Compression Suit", "Vault-Dweller Under-Jumpsuit", "Rad-Treated Leotard"],
            "holo_jacket": ["Flickering Pre-War Holo-Jacket", "Glitch-Neon Scrap Duster", "Glow-In-The-Dark Rad Coat"],
            "dress": ["Faded Pre-War Sundress", "Patched Oasis Dress", "Scavenged Velvet Gown"],
            "jumpsuit": ["Vault-Spec Utility Jumpsuit", "Patched Mechanic Coverall", "Bunker Crew Jumpsuit"],
            "undershirt": ["Faded Cotton Undershirt", "Ash-Washed Base Tee", "Stitched Linen Liner"],
            "trenchcoat": ["Dust-Worn Drifter Trenchcoat", "Scavenger Canvas Trench", "Lead-Hemmed Longcoat"],
            "cloak": ["Tattered Ash-Storm Cloak", "Wasteland Burlap Cloak", "Patchwork Nomad Cloak"],
            "raincoat": ["Taped Plastic Raincoat", "Acid-Rain Rubber Slicker", "Salvaged Poncho Coat"],
            "winter_coat": ["Quilted Shelter Parka", "Patched Fur Winter Coat", "Heavy Insulated Overcoat"],
            # Bottoms
            "trousers": ["Scavenged Dungarees", "Patched Canvas Trousers", "Ash-Stained Slacks"],
            "skirt": ["Tattered Rag Skirt", "Frayed Burlap Skirt", "Scrap-Hem Skirt"],
            "shorts": ["Cut-Off Scavenger Shorts", "Rough Burlap Shorts", "Torn Khaki Cutoffs"],
            "slacks": ["Stained Pre-War Slacks", "Worn-Out Formal Pants", "Patched Bunker Chinos"],
            "jeans": ["Rad-Bleached Denims", "Scrap-Patched Jeans", "Heavy Grease Pants"],
            "breeches": ["Old-World Riding Jodhpurs", "Scrap-Leather Breeches", "Reinforced Drifter Hose"],
            "bustle_skirt": ["Torn Victorian Lace Bustle", "Scrap-Metal Caged Skirt", "Wasteland Opera Skirt"],
            "culottes": ["Divided Scrap-Canvas Skirt", "Wasteland Riding Culottes", "Burlap Wide Pants"],
            "bloomers": ["Scrap-Linen Ruffled Bloomers", "Pre-War Gym Pantaloons", "Patched Cozy Liners"],
            "cargo_pants": ["Pouch-Lined Survivor Cargos", "Raider Multi-Pocket Pants", "Lead-Pocket Trousers"],
            "sweatpants": ["Ash-Stained Lounge Joggers", "Scavenger Fleece Pants", "Old-World Gym Sweats"],
            "leggings": ["Torn Thermal Tights", "Scrap-Woven Under-Tights", "Deerskin Scrap Leggings"],
            "kilt": ["Tattered Clan Tartan Kilt", "Spiked Raider Scrap Kilt", "Canvas Pleated Wrap"],
            "techwear_joggers": ["Lead-Lined Scavenger Joggers", "Strapped Gas-Mask Pants", "Vault Tactical Cargoes"],
            "syn_leather_pants": ["Grease-Treated Road Leathers", "Spiked Biker Pants", "Rough-Hide Scavenger Leathers"]
        },
        "prefixes": {
            3: ["Weathered", "Tattered", "Patched", "Roughspun", "Frayed", "Ash-Stained", "Scavenged"],
            2: ["Lead-Lined", "Rad-Hardened", "Bone-Adorned", "Scrap-Reinforced", "Spike-Studded"],
            1: ["Doomsday Relic", "Apex Scavenger's", "Wasteland Sovereign's", "Doomsday Heirloom", "Bunker-Heir's"]
        },
        "suffixes": {
            2: ["of the Wasteland Wanderer", "of the Road Warrior", "of the Oasis", "of Scavenger Pride"],
            1: ["of the Last Sovereign", "of the Nuclear Winter", "of the Undying Nomad", "of the Eternal Horizon"]
        }
    },
    "dark_fantasy": {
        "archetype_names": {
            # Tops
            "casual_shirt": ["Roughspun Shirt", "Scavenger Flannel", "Patched Linen Top", "Burlap Shirt"],
            "blouse": ["Mourner's Blouse", "Frayed Silk Shirt", "Weathered Chemise"],
            "school_uniform_top": ["Disheveled Cadet Top", "Frayed Uniform Vest", "Old-World School Top"],
            "jacket": ["Wasteland Duster", "Spiked Leather Vest", "Tattered Trenchcoat", "Scavenger Coat"],
            "hoodie": ["Scrap Cowl Hoodie", "Ragged Ash-Hood", "Survivor Poncho"],
            "robe": ["Cursed Cultist Robe", "Plague-Doc Smock", "Grave-Shrouded Cowl"],
            "tunic": ["Burlap Tunic", "Flesh-Stitched Surcoat", "Rough-Linen Smock"],
            "waistcoat": ["Mourning Velvet Waistcoat", "Inquisitor's Brocade Vest", "Gothic Damask Vest"],
            "corset": ["Gothic Bone-Stiffened Corset", "Vampiric Lace-Up Stays", "Black Velvet Mourning Bodice"],
            "tailcoat": ["Grave-Digger's Tailcoat", "Vampire Lord's Frock Coat", "Undertaker's Morning Coat"],
            "duster_coat": ["Plague Hunter's Heavy Duster", "Inquisitor's Greatcoat", "Graveyard Stalker Trench"],
            "shawl": ["Widow's Mourning Veil Shawl", "Black Woolen Shroud", "Tattered Raven-Feather Capelet"],
            "tank_top": ["Flagellant's Linen Wrap", "Pit-Brawler Undershirt", "Scourged Chest Band"],
            "sweater": ["Heavy Charcoal Knit", "Morgue-Keeper Woolen Pullover", "Gothic Knitted Shroud"],
            "leather_jacket": ["Beast-Hunter Leather Coat", "Blood-Stained Jerkin", "Grim Inquisitor Leathers"],
            "blazer": ["Gothic Magistrate Coat", "Occultist's Formal Blazer", "Dark-Chancellor Doublet"],
            "techwear_anorak": ["Alchemical Oilskin Smock", "Witch-Hunter Weather Cloak", "Blight-Shield Anorak"],
            "bodysuit_top": ["Cursed Flesh-Weave Leotard", "Night-Stalker Silk Undersuit", "Catacomb Diver Wrap"],
            "holo_jacket": ["Ghost-Light Shrouded Coat", "Will-O'-Wisp Luminescent Mantle", "Phantom Silk Duster"],
            "dress": ["Gothic Mourning Dress", "Velvet Catacomb Gown", "Black-Lace Nocturne Dress"],
            "jumpsuit": ["Plague-Keeper Oilskin Suit", "Crypt-Digger Coverall", "Night-Watch Jumpsuit"],
            "undershirt": ["Ashen Linen Undershirt", "Plain Charcoal Shift", "Threadbare Base Tunic"],
            "trenchcoat": ["Inquisitor's Black Trenchcoat", "Rain-Darkened Mourning Coat", "Hex-Lined Longcoat"],
            "cloak": ["Tattered Raven Cloak", "Graveyard Hooded Cloak", "Shadow-Spun Mantle"],
            "raincoat": ["Tarred Oilskin Raincoat", "Black Pitch Storm Coat", "Blight-Shedding Slicker"],
            "winter_coat": ["Heavy Mourning Greatcoat", "Wolfskin Winter Overcoat", "Black-Wool Storm Coat"],
            # Bottoms
            "trousers": ["Scavenged Dungarees", "Patched Canvas Trousers", "Ash-Stained Slacks"],
            "skirt": ["Tattered Rag Skirt", "Frayed Peasant Skirt", "Scrap-Hem Skirt"],
            "shorts": ["Cut-Off Scavenger Shorts", "Rough Burlap Shorts"],
            "slacks": ["Stained Mortuary Slacks", "Worn-Out Formal Pants"],
            "jeans": ["Rad-Bleached Denims", "Scrap-Patched Jeans", "Heavy Grease Jeans"],
            "breeches": ["Inquisitor's Riding Breeches", "Mourning Velvet Hose", "Grave-Stalker Breeches"],
            "bustle_skirt": ["Tiered Black Lace Bustle", "Gothic Funeral Crinoline", "Vampiric Brocade Skirt"],
            "culottes": ["Occultist Divided Skirt", "Gothic Riding Culottes", "Dark Velvet Split-Skirt"],
            "bloomers": ["Widow's Ruffled Pantaloons", "Gothic Lace Bloomers", "Apprentice Shroud Bloomers"],
            "cargo_pants": ["Grave-Robber Pouch Pants", "Plague Doctor Utility Chinos", "Inquisitor Field Trousers"],
            "sweatpants": ["Penitent's Drawstring Pants", "Damp Crypt Fleece Joggers", "Lounge Shroud Trousers"],
            "leggings": ["Spider-Silk Black Tights", "Charcoal Weave Leggings", "Catacomb Stalker Hose"],
            "kilt": ["Blackwatch Tartan Kilt", "Gothic Buckled Plaid", "Mourning Belted Kilt"],
            "techwear_joggers": ["Witch-Hunter Multi-Strap Pants", "Alchemical Bellows Trousers", "Night-Crawl Cargoes"],
            "syn_leather_pants": ["Grave-Treated Hide Pants", "Blackened Beast-Skin Leathers", "Night-Blade Fitted Leathers"]
        },
        "prefixes": {
            3: ["Grim", "Blood-Stained", "Ashen", "Roughspun", "Grave-Dug", "Threadbare", "Charcoal"],
            2: ["Hex-Stitched", "Cursed-Silk", "Sanguine-Threaded", "Grave-Tainted", "Bone-Adorned", "Shadow-Veiled"],
            1: ["Eldritch", "Abyssal-Weave", "Death-Lord's", "Cataclysmic", "Blood-Pact", "Marrow-Forged"]
        },
        "suffixes": {
            2: ["of Mourning", "of the Catacombs", "of the Pale Moon", "of Weeping Shadow"],
            1: ["of the Desolate Throne", "of Eternal Requiem", "of the Grave Lord", "of Black Velvet"]
        }
    },
    "high_school": {
        "archetype_names": {
            # Tops (Whitelisted School & Athletic Garments - Zero Casualwear)
            "cardigan": ["School Knit Cardigan", "Academy Uniform Cardigan", "Pressed Student Cardigan", "Woolen School Cardigan"],
            "school_vest": ["Prep School Sweater Vest", "Uniform Plaid Waistcoat", "Academic Argyle Vest", "School V-Neck Vest"],
            "casual_shirt": ["Collared School Shirt", "Polo Uniform Shirt", "Button-Down Academy Shirt", "Pressed Uniform Polo"],
            "blouse": ["Pressed Sailor Blouse", "Chiffon School Blouse", "Ruffled Collar School Shirt", "Peter Pan Collar Uniform Blouse"],
            "school_uniform_top": ["School Blazer & Shirt", "Junior Sailor Uniform Top", "School Cardigan Uniform", "Academy Uniform Shirt"],
            "jacket": ["Varsity Letterman Jacket", "PE Tracksuit Jacket", "School Athletic Windbreaker", "School Sports Training Jacket"],
            "hoodie": ["School Fleece Pullover", "Campus Track Hoodie"],
            "robe": ["Graduation Robe", "Occult Club Smock"],
            "tunic": ["Art Club Smock", "Uniform Tunic Vest"],
            "waistcoat": ["Prep School Sweater Vest", "Uniform Plaid Waistcoat", "Academic Argyle Vest"],
            "corset": ["Gothic Academy Waist Cincher", "Uniform Bodice Vest"],
            "tailcoat": ["Orchestra Conductor Blazer", "Prom Tuxedo Blazer"],
            "duster_coat": ["Campus Trenchcoat", "School Raincoat"],
            "shawl": ["School Knit Shawl", "Uniform Shoulder Wrap"],
            "tank_top": ["Gym Class Uniform Tank", "PE Track Singlet", "School Athletic Singlet"],
            "sweater": ["Cable-Knit School Cardigan", "School V-Neck Uniform Sweater", "Academy Knit Pullover", "Uniform Vest & Cardigan"],
            "leather_jacket": ["Varsity Leather-Sleeve Jacket", "Club Leader Jacket"],
            "blazer": ["Academy Crest Blazer", "Navy Uniform Blazer", "Classic School Blazer", "Tailored Prep Blazer"],
            "techwear_anorak": ["School Athletic Windbreaker", "Campus Rain Anorak"],
            "bodysuit_top": ["Ballet Dance Leotard", "Swim Team Uniform Rashguard"],
            "holo_jacket": ["Science Club Safety Smock", "School Lab Jacket"],
            "cropped_uniform_top": ["Cropped Uniform Shirt", "Cropped Sailor Top", "Shortened Uniform Cardigan"],
            "unbuttoned_blouse": ["Unbuttoned Uniform Blouse", "Plunging Uniform Shirt", "Open-Collar School Top"],
            "dress": ["School Pinafore Dress", "Classic Jumper Dress", "Festival Sundress"],
            "jumpsuit": ["PE Track Coverall", "Art Club Denim Jumpsuit", "Workshop Utility Jumpsuit"],
            "undershirt": ["Cotton School Undershirt", "Plain White Base Tee", "Breathable Uniform Liner"],
            "trenchcoat": ["Campus Belted Trenchcoat", "Classic Tan School Trench", "Commuter Overcoat"],
            "cloak": ["Rainy-Day Poncho Cloak", "Drama Club Hooded Cloak", "Winter Wool Capelet"],
            "raincoat": ["Clear Vinyl School Raincoat", "Yellow Campus Slicker", "Waterproof Commuter Coat"],
            "winter_coat": ["Heavy Wool Winter Coat", "Padded Campus Down Parka", "Duffle Winter Overcoat"],
            # Bottoms (Whitelisted School & Athletic Garments)
            "trousers": ["Pleated School Trousers", "School Uniform Trousers", "Navy Uniform Pants"],
            "skirt": ["Pleated Plaid Skirt", "A-Line School Uniform Skirt", "Classic Navy Pleated Skirt", "School Sailor Skirt"],
            "shorts": ["PE Athletic Shorts", "Track Gym Shorts", "School Training Shorts"],
            "slacks": ["Pressed Uniform Slacks", "Neat School Slacks", "Tailored School Slacks"],
            "jeans": ["Navy Uniform Slacks", "Tailored Campus Chinos"],
            "breeches": ["Academy Equestrian Breeches", "Formal Uniform Trousers"],
            "bustle_skirt": ["Formal Academy Pleated Skirt", "Uniform Pleated Long Skirt"],
            "culottes": ["School Uniform Culottes", "Academy Pleated Divided Skirt"],
            "bloomers": ["School PE Gym Bloomers", "Academy Athletic Shorts"],
            "cargo_pants": ["PE Uniform Utility Pants", "Campus Track Pants"],
            "sweatpants": ["PE Track Pants", "School Athletic Sweatpants", "Varsity Warm-Up Pants"],
            "leggings": ["School Uniform Opaque Tights", "PE Athletic Leggings"],
            "kilt": ["Academy Tartan Pleated Wrap", "School Tartan Uniform Kilt"],
            "techwear_joggers": ["School Track Trousers", "PE Utility Joggers"],
            "syn_leather_pants": ["Formal Uniform Slacks", "Tailored Academy Trousers"],
            "micro_pleated_skirt": ["Micro Pleated Plaid Skirt", "High-Slit Uniform Skirt", "Mini Sailor Skirt"]
        },
        "prefixes": {
            3: ["Clean", "Campus", "Everyday", "Neat", "Casual", "Standard-Issue", "Comfy"],
            2: ["Tailored", "Designer", "Varsity-Star", "Boutique", "Charming", "Preppy"],
            1: ["Class Valedictorian's", "Custom-Tailored", "Festival Champion's", "Prizewinning", "Heirloom"]
        },
        "suffixes": {
            2: ["of Youth", "of Style", "of the Honor Society", "of Friendship", "of Campus Trend"],
            1: ["of Everlasting Memories", "of Campus Royalty", "of the Grand Festival", "of the Valedictorian"]
        }
    }
}

TIER_NAMES = {
    3: "Standard",
    2: "Enchanted",
    1: "Masterwork"
}

def is_clothing_slot(slot: str) -> bool:
    return slot in ("Inner Top", "Outer Top", "Bottom", "Top")

def can_equip_armor_in_scenario(scenario: str) -> bool:
    from content.scenario_data import is_non_combat_scenario
    return not is_non_combat_scenario(scenario)

def can_equip_item_in_scenario(
    item: Any,
    slot: str,
    scenario: str,
    *,
    gender: Optional[str] = None,
    is_child: bool = False,
) -> tuple[bool, str]:
    """
    Validates whether an item can be equipped in the specified slot under the given scenario.
    Enforces NSFW/child/gender gating for `Bra`/`Underwear` in all scenarios and blocks
    combat gear (`Armor`, `Shield`, `Off-Hand Weapon`, non-narrative `Main Weapon`, combat
    headwear/facewear/gloves/shoes) in non-combat scenarios.
    Returns (is_allowed: bool, rejection_message: str).
    """
    from content.scenario_data import is_non_combat_scenario, is_nsfw_scenario
    from mechanics.characters.persona.core import is_male_gender
    from mechanics.items.equipment import parse_equipment_metadata
    from mechanics.items.equipment.slots import (
        _classify_undergarment_kind,
        _collect_tags,
        is_full_undergarment_set,
    )

    if isinstance(item, (tuple, list)):
        item_dict: Dict[str, Any] = {
            "name": str(item[0]) if len(item) > 0 else "",
            "effect": str(item[1]) if len(item) > 1 else "",
            "item_type": slot,
        }
    elif isinstance(item, dict):
        item_dict = item
    else:
        item_dict = {"name": str(item or ""), "effect": "", "item_type": slot}

    meta = parse_equipment_metadata(item_dict) if item_dict else {}
    tags = _collect_tags(item_dict, meta)
    slot_low = str(slot or "").strip().lower()
    item_type_low = str(meta.get("item_type") or item_dict.get("item_type") or "").strip().lower()

    effective_ug_kind = _classify_undergarment_kind(item_dict, meta, tags)
    if slot_low == "bra":
        effective_ug_kind = "bra"
    elif slot_low == "underwear":
        effective_ug_kind = (
            "bra"
            if (item_type_low == "bra" or is_full_undergarment_set(item_dict, meta) or effective_ug_kind == "bra")
            else "underwear"
        )
    elif slot_low == "lingerie" and effective_ug_kind is None:
        effective_ug_kind = "bra"

    if effective_ug_kind in ("bra", "underwear"):
        if not is_nsfw_scenario(scenario) or is_child:
            return False, "🚫 Undergarment slots are only available in adult scenarios for non-child characters."
        if effective_ug_kind == "bra" and gender is not None and is_male_gender(gender):
            return False, "🚫 The Bra slot is not available for male characters."
        return True, ""

    if not is_non_combat_scenario(scenario):
        return True, ""

    if slot in ("Armor", "Shield", "Off-Hand Weapon"):
        return False, (
            "🚫 Combat armor, shields, and off-hand weapons cannot be equipped in a slice-of-life setting.\n"
            "Only civilian clothing (`Inner Top`/`Outer Top`/`Bottom`) and accessories can be worn here."
        )

    # For Main Weapon, Head, Face, Gloves, Shoes: validate item archetype / metadata
    arch = str(meta.get("archetype") or "").strip().lower()
    base_dt = meta.get("base_dt", 0) or 0
    armor_type = str(meta.get("armor_type") or "").strip().lower()
    item_name = str(item_dict.get("name") or meta.get("name") or "").strip().lower()

    if slot in ("Main Weapon", "Weapon"):
        if is_narrative_item(item_dict) or is_narrative_item(meta):
            return True, ""
        return False, (
            "🚫 Combat weapons cannot be equipped in a slice-of-life setting.\n"
            "Only harmless narrative props can be carried in the Main Weapon slot."
        )

    if slot == "Head":
        from mechanics.items.headwear import NON_COMBAT_HEADWEAR_ARCHETYPES
        if arch and arch not in ("", "unknown"):
            is_combat = (arch not in NON_COMBAT_HEADWEAR_ARCHETYPES) or base_dt > 0 or armor_type in ("medium", "heavy")
        else:
            combat_head_keywords = (
                "helm", "greathelm", "sallet", "bascinet", "armet", "kabuto",
                "tactical visor", "gas mask", "combat helmet", "ballistic", "faceplate", "coif", "war helm",
            )
            is_combat = base_dt > 0 or armor_type in ("medium", "heavy") or any(k in item_name for k in combat_head_keywords)
        if is_combat:
            return False, (
                "🚫 Combat helmets and tactical headgear cannot be equipped in a slice-of-life setting.\n"
                "Only civilian headwear (caps, hoods, formal hats, beanies, berets) can be worn here."
            )
    elif slot == "Face":
        from mechanics.items.facewear import NON_COMBAT_FACEWEAR_ARCHETYPES
        if arch and arch not in ("", "unknown"):
            is_combat = (arch not in NON_COMBAT_FACEWEAR_ARCHETYPES) or base_dt > 0 or armor_type in ("medium", "heavy")
        else:
            combat_face_keywords = (
                "gas mask", "tech visor", "tactical visor", "respirator",
                "cyber optics", "tactical eyewear", "ballistic goggles", "combat visor",
            )
            is_combat = base_dt > 0 or armor_type in ("medium", "heavy") or any(k in item_name for k in combat_face_keywords)
        if is_combat:
            return False, (
                "🚫 Combat masks and tactical visors cannot be equipped in a slice-of-life setting.\n"
                "Only civilian facewear (glasses, sunglasses, goggles, cloth or masquerade masks) can be worn here."
            )
    elif slot == "Gloves":
        from mechanics.items.gloves import NON_COMBAT_GLOVE_ARCHETYPES
        if arch and arch not in ("", "unknown"):
            is_combat = (arch not in NON_COMBAT_GLOVE_ARCHETYPES) or armor_type == "heavy" or base_dt > 0
        else:
            combat_glove_keywords = (
                "gauntlet", "cestus", "plated glove", "armored glove",
                "steel mitt", "iron cestus", "power fist", "spiked glove",
            )
            is_combat = base_dt > 0 or armor_type == "heavy" or any(k in item_name for k in combat_glove_keywords)
        if is_combat:
            return False, (
                "🚫 Heavy combat gauntlets cannot be equipped in a slice-of-life setting.\n"
                "Only civilian or light gloves can be worn here."
            )
    elif slot == "Shoes":
        from mechanics.items.shoes import NON_COMBAT_SHOE_ARCHETYPES
        if arch and arch not in ("", "unknown"):
            is_combat = (arch not in NON_COMBAT_SHOE_ARCHETYPES) or armor_type == "heavy" or base_dt > 0
        else:
            combat_shoe_keywords = (
                "sabaton", "greave", "combat boot", "war boot", "iron boot", "steel boot",
                "spiked boot", "plated boot", "armored boot", "tactical boot", "trench boot",
                "steel-toe", "steel toe", "steel-cap", "steel-plated", "iron-tip", "iron-toed",
                "magnetic boot", "grav-anchor", "combat high-top",
            )
            is_combat = base_dt > 0 or armor_type == "heavy" or any(k in item_name for k in combat_shoe_keywords)
        if is_combat:
            return False, (
                "🚫 Combat boots and heavy greaves cannot be equipped in a slice-of-life setting.\n"
                "Only civilian footwear (sneakers, sandals, formal shoes, oxfords) can be worn here."
            )

    return True, ""

def roll_tier() -> int:
    r = random.random()
    if r < 0.05: return 1
    if r < 0.30: return 2
    return 3

def normalize_clothing_scenario(scenario: str) -> str:
    """Normalizes scenario string to canonical clothing genre key."""
    scen = str(scenario or "fantasy").lower().strip()
    if any(w in scen for w in ("steampunk", "clockwork", "victorian")):
        return "steampunk"
    elif any(w in scen for w in ("sci_fi", "scifi", "space")):
        return "sci_fi"
    elif any(w in scen for w in ("cyber", "hacker", "tech")):
        return "cyberpunk"
    elif any(w in scen for w in ("nuclear_post_apocalypse", "apocalypse", "postapoc", "wasteland")):
        return "nuclear_post_apocalypse"
    elif any(w in scen for w in ("dark_fantasy", "grimdark", "curse", "blood", "horror", "grave")):
        return "dark_fantasy"
    elif any(w in scen for w in ("high_school", "slice_of_life", "non_combat")):
        return "high_school"
    return "fantasy"

def is_tailed_race(race: str) -> bool:
    r = str(race or "").strip().lower()
    if not r:
        return False
    if r in ("human", "elf", "dwarf", "gnome", "halfling", "orc", "half-elf", "android", "synth", "cyborg", "clone"):
        return False
    tailed_keywords = (
        "beast", "furry", "anthro", "hybrid", "tail", "cat", "dog", "wolf", "fox", "fennec",
        "kitsune", "tiger", "lion", "cheetah", "leopard", "felid", "feline", "canid", "canine",
        "rabbit", "bunny", "mouse", "rat", "dragon", "lizard", "reptil", "snake", "scaly"
    )
    return any(k in r for k in tailed_keywords)


def generate_random_clothing(
    scenario: str = "fantasy",
    slot: str = "Inner Top",
    tier: Optional[int] = None,
    archetype: Optional[str] = None,
    gender: Optional[str] = None,
    race: Optional[str] = None,
    allow_revealing: bool = False,
    quality_tier: Optional[str] = None,
    enchantment_tier: Optional[str] = None,
    is_faculty: bool = False,
    is_nsfw: bool = False,
) -> Dict[str, Any]:
    from mechanics.items.equipment.tables import LEGACY_TIER_TO_DUAL_AXIS
    from mechanics.items.equipment.metadata import (
        canonicalize_enchantment_tier,
        canonicalize_quality_tier,
        roll_enchantment_tier,
        roll_quality_tier,
    )
    from mechanics.items.synthesizer import synthesize_clothing, wrap_metadata_as_item

    if tier in (1, 2, 3) and (not quality_tier or not enchantment_tier):
        def_q, def_e = LEGACY_TIER_TO_DUAL_AXIS.get(tier, ("standard", "none"))
        q_tier = canonicalize_quality_tier(quality_tier or def_q)
        e_tier = canonicalize_enchantment_tier(enchantment_tier or def_e)
    else:
        q_tier = canonicalize_quality_tier(quality_tier) if quality_tier else roll_quality_tier()
        e_tier = (
            canonicalize_enchantment_tier(enchantment_tier)
            if enchantment_tier
            else roll_enchantment_tier(scenario=scenario)
        )

    metadata = synthesize_clothing(
        slot,
        archetype,
        scenario=scenario,
        quality_tier=q_tier,
        enchantment_tier=e_tier,
        gender=gender,
        race=race,
        allow_revealing=allow_revealing,
        is_faculty=is_faculty,
        is_nsfw=is_nsfw,
    )
    # Preserve caller's exact slot name (e.g. legacy "Top" if passed directly)
    metadata["slot"] = slot
    return wrap_metadata_as_item(metadata)

def _extract_garment_layer_state(garments: Mapping[str, Any], key: str) -> tuple[bool, str]:
    """Return `(present, normalized_state)` for a garment layer key inside a physical_state map."""
    if not isinstance(garments, Mapping) or key not in garments:
        return False, ""
    from mechanics.characters.physical_state.garments_db import normalize_garment_state

    entry = garments.get(key)
    if isinstance(entry, Mapping):
        st_raw = str(entry.get("state") or "").strip().lower()
        return True, (normalize_garment_state(st_raw) if st_raw else "")
    raw = str(entry or "").strip().lower()
    if not raw:
        return True, ""
    return True, normalize_garment_state(raw)


def _has_equipped_non_concealable_armor(inventory: list) -> bool:
    from mechanics.items.equipment.slots import derive_armor_coverage
    for row in inventory:
        if not isinstance(row, Mapping):
            continue
        if not (row.get("equipped") or row.get("is_equipped")):
            continue
        if str(row.get("slot") or "").strip() == "Armor":
            if derive_armor_coverage(row) != "concealable":
                return True
    return False


def _has_equipped_full_body_top(inventory: list) -> bool:
    from mechanics.items.equipment.slots import is_full_body_garment
    for row in inventory:
        if not isinstance(row, Mapping):
            continue
        if not (row.get("equipped") or row.get("is_equipped")):
            continue
        if str(row.get("slot") or "").strip() in ("Inner Top", "Top") and is_full_body_garment(row):
            return True
    return False


def _is_undergarment_exposed(slot_kind: str, physical_state: Mapping[str, Any] | None, inventory: list) -> bool:
    """Return True only when an undergarment is exposed by intimate contact or displaced/removed outer layers."""
    if not isinstance(physical_state, Mapping) or not physical_state:
        return False
    intimate = physical_state.get("intimate_contact")
    if intimate not in ("", "none", None, False):
        return True
    garments = physical_state.get("garments")
    if not isinstance(garments, Mapping):
        garments = physical_state.get("clothing")
    if not isinstance(garments, Mapping):
        garments = physical_state

    if slot_kind == "bra":
        top_present, top_state = _extract_garment_layer_state(garments, "top")
        outer_present, outer_state = _extract_garment_layer_state(garments, "outerwear")
        if not top_present and not outer_present:
            return False
        exposed_states = {"removed", "displaced", "disheveled", "none"}
        if top_present and top_state not in exposed_states:
            return False
        if outer_present and outer_state not in exposed_states:
            return False
        if _has_equipped_non_concealable_armor(inventory) and (not outer_present or outer_state not in exposed_states):
            return False
        return True

    if slot_kind == "underwear":
        bot_present, bot_state = _extract_garment_layer_state(garments, "bottom")
        if not bot_present:
            return False
        exposed_lower = {"removed", "displaced", "none"}
        if bot_state not in exposed_lower:
            return False
        if _has_equipped_full_body_top(inventory):
            top_present, top_state = _extract_garment_layer_state(garments, "top")
            if not top_present or top_state not in exposed_lower:
                return False
        return True
    return False


def get_equipped_clothing_affinity_bonus(
    inventory: list | None,
    physical_state: Mapping[str, Any] | None = None,
) -> tuple[int, str]:
    """
    Returns (affinity_bonus, item_name) from the highest-tier equipped civilian garment/accessory.
    - Tier 3 Standard: +0 affinity
    - Tier 2 Stylish / Brand: +2 affinity
    - Tier 1 Luxury / Haute Couture: +4 affinity
    - Undergarments (`Bra`, `Underwear`) fail-closed to 0 unless `physical_state` confirms exposure
      or active intimate contact.
    """
    if not isinstance(inventory, list) or not inventory:
        return 0, ""
    best_bonus = 0
    best_name = ""
    fashion_types = {
        "clothing", "top", "inner top", "outer top", "bottom", "accessory",
        "lingerie", "bra", "underwear", "outerwear", "shoes", "head", "headwear",
        "face", "facewear", "gloves",
    }
    equippable_fashion_slots = (
        "Inner Top", "Outer Top", "Top", "Bottom", "Outerwear", "Shoes",
        "Head", "Face", "Gloves", "Bra", "Underwear",
        "Accessory 1", "Accessory 2", "Accessory 3", "Accessory 4", "Accessory 5", "Lingerie",
    )
    from mechanics.items.equipment.slots import _classify_undergarment_kind, _collect_tags

    for inv_item in inventory:
        if not isinstance(inv_item, dict):
            continue
        item_slot = str(inv_item.get("slot") or "").strip()
        has_eq_key = "equipped" in inv_item or "is_equipped" in inv_item
        is_eq = (
            bool(inv_item.get("equipped") or inv_item.get("is_equipped"))
            if has_eq_key
            else (item_slot in equippable_fashion_slots)
        )
        if not is_eq:
            continue
        meta = inv_item.get("metadata") if isinstance(inv_item.get("metadata"), dict) and inv_item.get("metadata") else None
        if not meta and inv_item.get("effect"):
            try:
                meta = extract_item_envelope(inv_item, merge_effect_and_metadata=True)
            except (TypeError, ValueError):
                meta = None
        itype = str(inv_item.get("item_type") or (meta or {}).get("item_type") or "").strip().lower()
        slot_low = item_slot.lower()
        tags = _collect_tags(inv_item, meta or {})
        ug_kind = _classify_undergarment_kind(inv_item, meta or {}, tags)
        if slot_low == "bra" or itype == "bra" or ug_kind == "bra":
            if not _is_undergarment_exposed("bra", physical_state, inventory):
                continue
        elif slot_low == "underwear" or itype == "underwear" or ug_kind == "underwear":
            if not _is_undergarment_exposed("underwear", physical_state, inventory):
                continue
        elif (slot_low == "lingerie" or itype == "lingerie") and ug_kind != "choker":
            if not _is_undergarment_exposed("bra", physical_state, inventory):
                continue
        bonus = 0
        if isinstance(meta, dict) and meta.get("social_affinity_bonus") is not None:
            try:
                bonus = int(meta.get("social_affinity_bonus") or 0)
            except (TypeError, ValueError):
                bonus = 0
        else:
            if itype in fashion_types:
                t_val = int((meta or {}).get("tier") or inv_item.get("tier") or 3)
                if t_val == 1:
                    bonus = 4
                elif t_val == 2:
                    bonus = 2
        if itype in fashion_types and isinstance(meta, dict) and isinstance(meta.get("social_profile"), Mapping):
            try:
                imp_bonus = int(meta["social_profile"].get("impression_bonus") or 0)
            except (TypeError, ValueError):
                imp_bonus = 0
            if imp_bonus > bonus:
                bonus = imp_bonus
        if bonus > best_bonus:
            best_bonus = min(6, bonus)
            best_name = str(inv_item.get("name") or (meta or {}).get("name") or "Stylish Outfit")
    return best_bonus, best_name


def format_clothing_card(metadata: Dict[str, Any]) -> str:
    name = metadata.get("name", "Clothing")
    tier_name = metadata.get("tier_name", "Standard")
    tags = metadata.get("tags")
    if isinstance(tags, dict):
        style = str(tags.get("style") or metadata.get("style") or "casual").title()
    else:
        style = str(metadata.get("style") or "casual").title()
    social_mods = metadata.get("social_modifiers") or metadata.get("stat_modifiers") or {}
    social_flags = ", ".join(metadata.get("social_flags", []))
    aff_bonus = int(metadata.get("social_affinity_bonus") or 0)

    mods_parts = []
    # Combat mobility/precision modifiers (never Core Attributes)
    for k in ("eva", "acc"):
        v_num = float(social_mods.get(k) or 0)
        if v_num > 0:
            v_disp = int(v_num) if v_num.is_integer() else v_num
            mods_parts.append(f"+{v_disp} {k.upper()}")
        elif v_num < 0:
            v_disp = int(v_num) if v_num.is_integer() else v_num
            mods_parts.append(f"{v_disp} {k.upper()}")
    # Damage reduction percentages (DR%)
    res_tuples = (
        ("physical_res", "Phys DR"), ("energy_res", "Energy DR"), ("fire_res", "Fire DR"),
        ("ice_res", "Cold DR"), ("shock_res", "Shock DR"), ("poison_res", "Poison DR"),
        ("holy_res", "Holy DR"), ("dark_res", "Dark DR"), ("earth_res", "Earth DR"),
        ("water_res", "Water DR"), ("wind_res", "Wind DR")
    )
    for r_k, r_label in res_tuples:
        r_val = float(social_mods.get(r_k) or 0)
        if r_val > 0:
            r_disp = int(r_val) if r_val.is_integer() else r_val
            mods_parts.append(f"+{r_disp}% {r_label}")

    mods_str = ", ".join(mods_parts) or "None"

    lines = [
        f"**{name}** ({tier_name})",
        f"**Slot:** {metadata.get('slot', 'Clothing')} • **Style:** {style}",
        f"**Modifiers:** {mods_str}",
    ]
    if aff_bonus > 0:
        lines.append(f"**Social Impression:** +{aff_bonus} Affinity")
    lines.append(f"**Vibe:** {social_flags}")
    return "\n".join(lines)


_COHESION_CLOTHING_SLOTS: frozenset[str] = frozenset({
    "inner top", "outer top", "top", "bottom", "shoes",
})
_ARMOR_VISIBILITY_SLOTS: frozenset[str] = frozenset({
    "armor", "shield", "head", "face", "gloves", "shoes",
})
_CLOTHING_SAFE_SLOTS: frozenset[str] = frozenset({
    "inner top", "outer top", "top", "bottom", "bra", "underwear", "lingerie",
})
_CLOTHING_SAFE_TYPES: frozenset[str] = frozenset({
    "clothing", "top", "inner top", "outer top", "bottom", "bra", "underwear", "lingerie",
})
_OVERT_HEAVY_ARCHETYPES: frozenset[str] = frozenset({
    "chainmail", "lamellar", "ceramic", "plate", "composite", "power_armor",
    "heater_shield", "tower_shield", "riot_shield",
    "full_greathelm", "gas_mask", "heavy_gauntlets", "heavy_greaves",
})
_OVERT_LIGHT_ARCHETYPES: frozenset[str] = frozenset({
    "leather", "buckler", "energy_shield", "open_helm",
    "respirator_half_mask", "tech_visor", "cyber_optics", "tactical_eyewear",
    "combat_boots", "hazard_boots",
})
_CONCEALABLE_ARMOR_ARCHETYPES: frozenset[str] = frozenset({
    "kevlar", "magic_robe", "clothes",
})
_NON_CIVILIAN_VENUE_TOKENS: tuple[str, ...] = (
    "combat", "dungeon", "wilderness", "battlefield", "arena", "raid",
    "ruins", "wasteland", "sewer", "rift", "incursion_zone", "anomaly_zone",
    "forest", "cave", "caverns", "swamp",
)
_CIVILIAN_VENUE_TOKENS: tuple[str, ...] = (
    "cafe", "café", "coffee", "restaurant", "diner", "bakery",
    "school", "campus", "academy", "classroom", "homeroom", "library",
    "hall", "office", "salon", "boutique", "shop", "store", "mall",
    "plaza", "lounge", "bar", "club", "tavern", "inn", "hotel",
    "formal", "gala", "ball", "court", "palace", "temple", "shrine",
    "church", "clinic", "hospital", "apartment", "dorm", "house",
    "home", "bedroom", "park", "street", "downtown", "suburb", "civilian",
)


def _extract_item_meta_for_cohesion(item: Mapping[str, Any]) -> dict[str, Any]:
    raw_meta = item.get("metadata")
    if isinstance(raw_meta, Mapping) and raw_meta:
        meta = dict(raw_meta)
    elif item.get("effect"):
        try:
            meta = extract_item_envelope(item, merge_effect_and_metadata=True)
        except (TypeError, ValueError):
            meta = dict(item)
    else:
        meta = dict(item)
    return meta


def _resolve_item_armor_visibility(
    item: Mapping[str, Any],
    meta: Mapping[str, Any],
    slot_low: str,
    item_type: str,
    arch: str,
) -> str:
    # Review Focus #4: clothing / school uniform slots are never classified as overt_heavy armor
    if slot_low in _CLOTHING_SAFE_SLOTS or item_type in _CLOTHING_SAFE_TYPES:
        return "concealable"

    social_prof = meta.get("social_profile")
    if not isinstance(social_prof, Mapping):
        social_prof = item.get("social_profile")
    raw_vis = str(
        (social_prof.get("visibility") if isinstance(social_prof, Mapping) else None)
        or meta.get("visibility")
        or item.get("visibility")
        or ""
    ).strip().lower()
    if raw_vis in ("concealable", "overt_light", "overt_heavy"):
        return raw_vis

    if slot_low not in _ARMOR_VISIBILITY_SLOTS and item_type not in ("armor", "shield", "headwear", "head", "facewear", "face", "gloves", "shoes"):
        return "concealable"

    armor_type = str(meta.get("armor_type") or item.get("armor_type") or "").strip().lower()
    traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else {}
    concealable_flag = traits.get("concealable")

    if arch in _CONCEALABLE_ARMOR_ARCHETYPES or armor_type == "unarmored" or concealable_flag is True:
        return "concealable"
    if arch in _OVERT_HEAVY_ARCHETYPES or armor_type == "heavy":
        return "overt_heavy"
    if slot_low == "armor" or item_type == "armor":
        if arch in _OVERT_LIGHT_ARCHETYPES or armor_type == "light":
            return "overt_light"
        if armor_type == "medium" or int(meta.get("base_dt") or 0) >= 8:
            return "overt_heavy"
        return "overt_light" if int(meta.get("base_dt") or 0) > 0 else "concealable"
    if arch in _OVERT_LIGHT_ARCHETYPES or int(meta.get("base_dt") or 0) > 0:
        return "overt_light"
    return "concealable"


def _resolve_item_cut_style(
    item: Mapping[str, Any],
    meta: Mapping[str, Any],
    arch: str,
) -> str:
    social_prof = meta.get("social_profile")
    if not isinstance(social_prof, Mapping):
        social_prof = item.get("social_profile")
    traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else {}
    tags = meta.get("tags") if isinstance(meta.get("tags"), Mapping) else {}
    raw_style = (
        (social_prof.get("cut_style") if isinstance(social_prof, Mapping) else None)
        or (social_prof.get("style") if isinstance(social_prof, Mapping) else None)
        or meta.get("cut_style")
        or meta.get("style")
        or item.get("cut_style")
        or item.get("style")
        or traits.get("style")
        or tags.get("style")
        or ""
    )
    style = str(raw_style).strip().lower()
    if not style and arch:
        if arch in CLOTHING_TOPS:
            style = str(CLOTHING_TOPS[arch].get("style") or "").strip().lower()
        elif arch in CLOTHING_BOTTOMS:
            style = str(CLOTHING_BOTTOMS[arch].get("style") or "").strip().lower()
    return style


def _is_civilian_social_venue(venue_context: Mapping[str, Any] | None) -> bool:
    if not isinstance(venue_context, Mapping) or not venue_context:
        return True
    if venue_context.get("in_combat") is True or venue_context.get("is_civilian") is False:
        return False
    if venue_context.get("is_civilian") is True or venue_context.get("is_formal") is True:
        return True
    probe = " ".join(
        str(venue_context.get(k) or "")
        for k in (
            "venue_type",
            "venue_archetype",
            "venue",
            "venue_name",
            "location",
            "node_id",
            "category",
        )
    ).strip().lower()
    priv = str(venue_context.get("social_privacy") or venue_context.get("privacy_tier") or "").strip().lower()
    if any(tok in probe for tok in _CIVILIAN_VENUE_TOKENS):
        return True
    if any(tok in probe for tok in _NON_CIVILIAN_VENUE_TOKENS):
        return False
    if priv in ("public", "discreet", "private"):
        return True
    return True


def evaluate_outfit_cohesion(
    equipped_items: Sequence[Mapping[str, Any]],
    venue_context: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate visible outfit style cohesion and armor social visibility (Spec §6.3)."""
    if isinstance(equipped_items, Mapping):
        if "slot" in equipped_items or "item_type" in equipped_items:
            items_iter: Sequence[Mapping[str, Any]] = (equipped_items,)
        else:
            items_iter = [v for v in equipped_items.values() if isinstance(v, Mapping)]
    else:
        items_iter = equipped_items or ()

    has_overt_heavy = False
    has_overt_light = False
    visible_styles_by_slot: dict[str, str] = {}

    for idx, item in enumerate(items_iter):
        if not isinstance(item, Mapping):
            continue
        if ("equipped" in item or "is_equipped" in item) and not (item.get("equipped") or item.get("is_equipped")):
            continue

        meta = _extract_item_meta_for_cohesion(item)
        slot_raw = str(item.get("slot") or meta.get("slot") or "").strip()
        slot_low = slot_raw.lower()
        item_type = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
        arch = str(item.get("archetype") or meta.get("archetype") or "").strip().lower()

        vis = _resolve_item_armor_visibility(item, meta, slot_low, item_type, arch)
        if vis == "overt_heavy":
            has_overt_heavy = True
        elif vis == "overt_light":
            has_overt_light = True

        is_visible_clothing = (
            slot_low in _COHESION_CLOTHING_SLOTS
            or item_type in ("clothing", "top", "inner top", "outer top", "bottom")
            or (slot_low == "armor" and vis == "overt_light")
        )
        if is_visible_clothing and vis != "overt_heavy":
            style = _resolve_item_cut_style(item, meta, arch)
            if style and style not in ("none", "unknown"):
                canon_slot = "inner top" if slot_low == "top" else (slot_low or f"slot_{idx}")
                visible_styles_by_slot[canon_slot] = style

    if has_overt_heavy:
        civilian_venue = _is_civilian_social_venue(venue_context)
        return {
            "cohesive": False,
            "dominant_style": None,
            "social_energy_delta": -5 if civilian_venue else 0,
            "vibe_delta": -1 if civilian_venue else 0,
            "armor_visibility": "overt_heavy",
            "intimidate_bonus": 8,
        }

    style_counts = Counter(visible_styles_by_slot.values())
    cohesive = False
    dominant_style: str | None = None
    if style_counts:
        top_style, top_count = style_counts.most_common(1)[0]
        if top_count >= 2:
            cohesive = True
            dominant_style = top_style

    armor_visibility = "overt_light" if has_overt_light else "concealable"
    return {
        "cohesive": cohesive,
        "dominant_style": dominant_style,
        "social_energy_delta": 5 if cohesive else 0,
        "vibe_delta": 1 if cohesive else 0,
        "armor_visibility": armor_visibility,
        "intimidate_bonus": 0,
    }
