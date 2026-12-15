"""Strictly NSFW-gated undergarment catalogs (`Bra`, `Underwear`, and 2-piece lingerie sets)."""
from __future__ import annotations

import random
from typing import Any, Dict, Optional

from content.scenario_data import is_nsfw_scenario
from mechanics.characters.persona.core import is_male_gender
from mechanics.items.envelope import serialize_item
from mechanics.items.tags import derive_clothing_tags

BRA_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "cotton_bra": {
        "slot": "Bra",
        "style": "casual",
        "social_flags": ["cotton", "comfortable", "everyday"],
        "full_undergarment_set": False,
    },
    "sports_bra": {
        "slot": "Bra",
        "style": "athletic",
        "social_flags": ["sporty", "breathable", "supportive"],
        "full_undergarment_set": False,
    },
    "lace_bra": {
        "slot": "Bra",
        "style": "luxury",
        "social_flags": ["lace", "alluring", "delicate"],
        "full_undergarment_set": False,
    },
    "silk_bralette": {
        "slot": "Bra",
        "style": "luxury",
        "social_flags": ["silk", "sheer", "alluring"],
        "full_undergarment_set": False,
    },
    "bustier": {
        "slot": "Bra",
        "style": "period_couture",
        "social_flags": ["lace", "structured", "alluring"],
        "full_undergarment_set": False,
    },
    "bandeau": {
        "slot": "Bra",
        "style": "casual",
        "social_flags": ["cotton", "minimal", "sleek"],
        "full_undergarment_set": False,
    },
}

UNDERWEAR_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "cotton_briefs": {
        "slot": "Underwear",
        "style": "casual",
        "social_flags": ["cotton", "comfortable", "everyday"],
        "genders": ("male", "female", "any"),
    },
    "boxers": {
        "slot": "Underwear",
        "style": "casual",
        "social_flags": ["cotton", "relaxed", "everyday"],
        "genders": ("male",),
    },
    "silk_panties": {
        "slot": "Underwear",
        "style": "luxury",
        "social_flags": ["silk", "alluring", "smooth"],
        "genders": ("female", "any"),
    },
    "lace_panties": {
        "slot": "Underwear",
        "style": "luxury",
        "social_flags": ["lace", "sheer", "alluring"],
        "genders": ("female", "any"),
    },
    "thong": {
        "slot": "Underwear",
        "style": "luxury",
        "social_flags": ["sheer", "alluring", "minimal"],
        "genders": ("female", "any"),
    },
    "boyshorts": {
        "slot": "Underwear",
        "style": "athletic",
        "social_flags": ["cotton", "sporty", "comfortable"],
        "genders": ("female", "any"),
    },
}

LINGERIE_SET_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "lingerie_set": {
        "slot": "Bra",
        "style": "luxury",
        "social_flags": ["lace", "silk", "sheer", "alluring"],
        "full_undergarment_set": True,
    },
    "teddy": {
        "slot": "Bra",
        "style": "luxury",
        "social_flags": ["lace", "sheer", "alluring"],
        "full_undergarment_set": True,
    },
    "babydoll": {
        "slot": "Bra",
        "style": "luxury",
        "social_flags": ["silk", "sheer", "alluring"],
        "full_undergarment_set": True,
    },
    "bodysuit_lingerie": {
        "slot": "Bra",
        "style": "luxury",
        "social_flags": ["sheer", "lace", "alluring", "sleek"],
        "full_undergarment_set": True,
    },
    "corset_set": {
        "slot": "Bra",
        "style": "period_couture",
        "social_flags": ["lace", "silk", "alluring", "structured"],
        "full_undergarment_set": True,
    },
}

SCENARIO_UNDERGARMENT_AFFIXES: Dict[str, Dict[str, Any]] = {
    "fantasy": {
        "archetype_names": {
            "cotton_bra": ["Linen Under-Bodice", "Soft Cotton Bandeau-Bra", "Traveler's Everyday Bra"],
            "sports_bra": ["Scout's Fitted Chest Wrap", "Acrobat's Support Bra", "Training Linen Wrap"],
            "lace_bra": ["Elven-Lace Bra", "Embroidered Court Bra", "Delicate Floral Lace Bra"],
            "silk_bralette": ["Moon-Silk Bralette", "Shimmer-Silk Bralette", "Noblewoman's Silk Bralette"],
            "bustier": ["Velvet Stays Bustier", "Ribbon-Laced Court Bustier", "Gilded Maiden's Bustier"],
            "bandeau": ["Spun-Linen Bandeau", "Silk Wrap Bandeau", "Minimalist Chest Band"],
            "cotton_briefs": ["Linen Smallclothes", "Soft Cotton Briefs", "Traveler's Everyday Briefs"],
            "boxers": ["Loose Linen Drawers", "Cotton Traveler's Boxers", "Stitched Smallclothes Shorts"],
            "silk_panties": ["Moon-Silk Panties", "Courtly Silk Briefs", "Embroidered Satin Panties"],
            "lace_panties": ["Elven-Lace Panties", "Delicate Floral Lace Panties", "Whisper-Lace Briefs"],
            "thong": ["Ribbon-Tied Silk Thong", "Minimalist Lace Thong", "Delicate Sheer Thong"],
            "boyshorts": ["Fitted Linen Boyshorts", "Acrobat's Boyshorts", "Soft Ribbed Shorties"],
            "lingerie_set": ["Midnight Lace Lingerie Set", "Elven-Silk Matching Set", "Courtly Ribbon Set"],
            "teddy": ["Sheer Moon-Silk Teddy", "Floral Lace Teddy", "Velvet-Trimmed Teddy"],
            "babydoll": ["Floating Silk Babydoll", "Gossamer Lace Babydoll", "Starlit Chemise Babydoll"],
            "bodysuit_lingerie": ["Enchanted Lace Bodysuit", "Sheer Silk Bodysuit", "Gilded Trim Bodysuit"],
            "corset_set": ["Noblewoman's Corset Set", "Lace-Up Ribbon Corset Set", "Brocade Garter Set"],
        },
        "prefixes": {
            3: ["Simple", "Soft", "Clean", "Linen", "Everyday"],
            2: ["Silken", "Embroidered", "Charming", "Elven-Lace", "Delicate"],
            1: ["Royal Court", "Celestial-Silk", "Master-Tailored", "Gossamer", "Opulent"],
        },
        "suffixes": {
            2: ["of Grace", "of Whispered Silk", "of Allure", "of Velvet Nights"],
            1: ["of Enchantment", "of Royal Intimacy", "of Moonlit Allure", "of Peerless Elegance"],
        },
    },
    "dark_fantasy": {
        "archetype_names": {
            "cotton_bra": ["Charcoal Cotton Bra", "Ashen Linen Under-Wrap", "Plain Mourning Bra"],
            "sports_bra": ["Strapped Huntress Bra", "Matte Compression Wrap", "Dark Training Bra"],
            "lace_bra": ["Black-Rose Lace Bra", "Gothic Spiderweb Bra", "Crimson-Trimmed Lace Bra"],
            "silk_bralette": ["Obsidian Silk Bralette", "Blood-Red Satin Bralette", "Velvet-Edged Bralette"],
            "bustier": ["Gothic Velvet Bustier", "Boned Lace Bustier", "Nocturne Corset Bustier"],
            "bandeau": ["Charcoal Ribbon Bandeau", "Black Silk Chest Band", "Simple Shadow Bandeau"],
            "cotton_briefs": ["Charcoal Cotton Briefs", "Dark Linen Smallclothes", "Plain Ash Briefs"],
            "boxers": ["Dark Linen Boxers", "Charcoal Drawstring Boxers", "Loose Night Boxers"],
            "silk_panties": ["Obsidian Silk Panties", "Crimson Satin Panties", "Moonless Silk Briefs"],
            "lace_panties": ["Black-Lace Gothic Panties", "Rose-Thorn Lace Briefs", "Sheer Velvet-Trim Panties"],
            "thong": ["Shadow-Lace Thong", "Crimson Ribbon Thong", "Minimalist Noir Thong"],
            "boyshorts": ["Charcoal Knit Boyshorts", "Lace-Hemmed Dark Shorties", "Fitted Raven Boyshorts"],
            "lingerie_set": ["Midnight Mourning Lingerie Set", "Crimson & Lace Set", "Obsidian Velvet Set"],
            "teddy": ["Sheer Raven-Lace Teddy", "Blood-Silk Gothic Teddy", "Nocturne Mesh Teddy"],
            "babydoll": ["Ghost-Silk Babydoll", "Weeping-Lace Babydoll", "Shadow-Trimmed Babydoll"],
            "bodysuit_lingerie": ["Obsidian Lace Bodysuit", "Strapped Noir Bodysuit", "Velvet-Mesh Bodysuit"],
            "corset_set": ["Vampiric Lace Corset Set", "Gothic Ribbon Corset Set", "Bloodstone Garter Set"],
        },
        "prefixes": {
            3: ["Plain", "Charcoal", "Soft", "Shadow", "Everyday"],
            2: ["Velvet-Trimmed", "Nocturne", "Crimson-Laced", "Delicate", "Smoky"],
            1: ["Midnight Velvet", "Gothic Couture", "Sanguine-Silk", "Royal Nocturne", "Opulent"],
        },
        "suffixes": {
            2: ["of Twilight", "of Black Lace", "of the Pale Moon", "of Velvet Shadow"],
            1: ["of Midnight Allure", "of Eternal Nocturne", "of Dark Elegance", "of Silent Temptation"],
        },
    },
    "steampunk": {
        "archetype_names": {
            "cotton_bra": ["Cotton Eyelet Bra", "Victorian Daily Chemise-Bra", "Cream Linen Bra"],
            "sports_bra": ["Active Aeronaut Wrap", "Ribbed Cotton Support Bra", "Workshop Movement Bra"],
            "lace_bra": ["Ivory Victorian Lace Bra", "Scalloped Lace Bra", "Clockwork-Trimmed Lace Bra"],
            "silk_bralette": ["Burgundy Satin Bralette", "Champagne Silk Bralette", "Pearl-Button Bralette"],
            "bustier": ["Steel-Boned Velvet Bustier", "Copper-Clasp Satin Bustier", "Edwardian Lace Bustier"],
            "bandeau": ["Ivory Ribbon Bandeau", "Pleated Silk Bandeau", "Trimmed Under-Band"],
            "cotton_briefs": ["Cotton Ribbed Briefs", "Cream Smallclothes Briefs", "Tailored Everyday Briefs"],
            "boxers": ["Striped Cotton Boxers", "Button-Fly Linen Boxers", "Gentleman's Lounge Boxers"],
            "silk_panties": ["Champagne Silk Panties", "Burgundy Satin Panties", "Edwardian Silk Briefs"],
            "lace_panties": ["Ivory Eyelet Lace Panties", "Ruffled Lace Panties", "Scalloped Vintage Briefs"],
            "thong": ["Silk-Ribbon Vintage Thong", "Lace-Medallion Thong", "Delicate Satin Thong"],
            "boyshorts": ["Vintage Lace-Hem Boyshorts", "Cotton Bloomers Shorties", "Tailored Ribbon Boyshorts"],
            "lingerie_set": ["Victorian Lace Lingerie Set", "Burgundy Satin Matching Set", "Pearl-Clasp Bridal Set"],
            "teddy": ["Eyelet Lace Vintage Teddy", "Satin Ribbon Teddy", "Champagne Silk Teddy"],
            "babydoll": ["Chiffon Edwardian Babydoll", "Lace-Trimmed Cream Babydoll", "Tulle Ribbon Babydoll"],
            "bodysuit_lingerie": ["Lace-Overlay Vintage Bodysuit", "Satin-Paneled Bodysuit", "Corseted Lace Bodysuit"],
            "corset_set": ["Artificer's Lace Corset Set", "Victorian Ribbon Corset Set", "Velvet Garter Set"],
        },
        "prefixes": {
            3: ["Simple", "Ivory", "Cotton", "Neat", "Everyday"],
            2: ["Ribbon-Laced", "Champagne", "Victorian", "Satin-Edged", "Tailored"],
            1: ["Savile Couture", "Duchess's", "Gilded-Silk", "Heirloom Lace", "Grand Salon"],
        },
        "suffixes": {
            2: ["of High Society", "of Satin & Lace", "of Parlor Charm", "of Refinement"],
            1: ["of the Grand Salon", "of Imperial Grace", "of Velvet Opulence", "of Timeless Allure"],
        },
    },
    "cyberpunk": {
        "archetype_names": {
            "cotton_bra": ["Seamless Synth-Cotton Bra", "Minimalist Matte Bra", "Everyday Mesh-Trim Bra"],
            "sports_bra": ["Carbon-Weave Sports Bra", "Racerback Runner Bra", "Neon-Piped Active Bra"],
            "lace_bra": ["Cyber-Lace Strappy Bra", "Neon-Trimmed Lace Bra", "Holographic Lace Bra"],
            "silk_bralette": ["Liquid-Silk Bralette", "Chrome-Clasp Bralette", "Chameleon Satin Bralette"],
            "bustier": ["Strapped Synth-Leather Bustier", "LED-Piped Mesh Bustier", "Structured Club Bustier"],
            "bandeau": ["Seamless Tech Bandeau", "Matte Compression Bandeau", "Reflective Trim Bandeau"],
            "cotton_briefs": ["Seamless Synth Briefs", "Matte Everyday Briefs", "Micro-Fiber Comfort Briefs"],
            "boxers": ["Micro-Mesh Street Boxers", "Neon-Band Tech Boxers", "Breathable Active Boxers"],
            "silk_panties": ["Gloss Satin Cyber Panties", "Liquid-Silk Briefs", "Holo-Trimmed Satin Panties"],
            "lace_panties": ["Laser-Cut Lace Panties", "Strapped Cyber Lace Briefs", "Sheer Mesh-Lace Panties"],
            "thong": ["Minimalist Strappy Thong", "Neon-Piped Cyber Thong", "Seamless Sheer Thong"],
            "boyshorts": ["Racerback Mesh Boyshorts", "Neon-Hemmed Shorties", "Compression Lounge Boyshorts"],
            "lingerie_set": ["Neon-Lace Cyber Lingerie Set", "Strapped Noir Matching Set", "Liquid-Silk Sprawl Set"],
            "teddy": ["Sheer Laser-Mesh Teddy", "Holo-Accent Lace Teddy", "Strapped Nightclub Teddy"],
            "babydoll": ["Iridescent Sheer Babydoll", "Chiffon Neon-Edge Babydoll", "Translucent Silk Babydoll"],
            "bodysuit_lingerie": ["High-Gloss Mesh Bodysuit", "Strapped Cyber-Lace Bodysuit", "Cut-Out Sheer Bodysuit"],
            "corset_set": ["Synth-Leather Corset Set", "Strapped Harness Corset Set", "Chrome-Clasp Garter Set"],
        },
        "prefixes": {
            3: ["Clean", "Matte", "Seamless", "Everyday", "Basic"],
            2: ["Boutique", "Laser-Cut", "Neon-Piped", "Chameleon", "Strappy"],
            1: ["Corpo Couture", "Holographic", "Executive", "VIP-Lounge", "Prismatic"],
        },
        "suffixes": {
            2: ["of Neon Nights", "of the Afterparty", "of Sleek Allure", "of Gloss"],
            1: ["of the Penthouse", "of Nightlife Glamour", "of Pure Allure", "of Elite Style"],
        },
    },
    "sci_fi": {
        "archetype_names": {
            "cotton_bra": ["Zero-G Comfort Bra", "Crew Standard Cotton Bra", "Breathable Thermal Bra"],
            "sports_bra": ["Orbital Training Sports Bra", "Aero-Mesh Active Bra", "Fleet PT Support Bra"],
            "lace_bra": ["Luminescent Lace Bra", "Starlight-Weave Lace Bra", "Colony Boutique Lace Bra"],
            "silk_bralette": ["Aurora-Silk Bralette", "Pearl-Sheen Bralette", "Weightless Satin Bralette"],
            "bustier": ["Contoured Satin Bustier", "Stellar-Trimmed Bustier", "Diplomatic Gala Bustier"],
            "bandeau": ["Seamless Station Bandeau", "Cooling Fiber Bandeau", "Minimalist Crew Bandeau"],
            "cotton_briefs": ["Fleet Standard Briefs", "Zero-G Comfort Briefs", "Thermal Knit Briefs"],
            "boxers": ["Crew Lounge Boxers", "Moisture-Wick Boxers", "Soft Station Boxers"],
            "silk_panties": ["Aurora-Silk Panties", "Zero-G Satin Briefs", "Pearl-Lustre Panties"],
            "lace_panties": ["Starlight-Lace Panties", "Delicate Mesh-Lace Briefs", "Orbital Boutique Panties"],
            "thong": ["Weightless Silk Thong", "Seamless Sheer Thong", "Silver-Thread Thong"],
            "boyshorts": ["Athletic Crew Boyshorts", "Seamless Lounge Shorties", "Soft Thermal Boyshorts"],
            "lingerie_set": ["Starlight Lace Lingerie Set", "Aurora-Silk Matching Set", "Orbital Gala Set"],
            "teddy": ["Sheer Nebula-Lace Teddy", "Pearl-Silk Teddy", "Celestial Mesh Teddy"],
            "babydoll": ["Floating Chiffon Babydoll", "Star-Sheer Babydoll", "Silk Drape Babydoll"],
            "bodysuit_lingerie": ["Seamless Sheer Bodysuit", "Starlight-Lace Bodysuit", "Satin Trim Bodysuit"],
            "corset_set": ["Gala Satin Corset Set", "Orbital Lace Corset Set", "Silver-Clasp Garter Set"],
        },
        "prefixes": {
            3: ["Crew-Issue", "Clean", "Soft", "Standard", "Everyday"],
            2: ["Boutique", "Pearl-Sheen", "Starlight", "Weightless", "Tailored"],
            1: ["Luxury Liner", "Celestial Couture", "Admiral's Gala", "Aurora-Silk", "Opulent"],
        },
        "suffixes": {
            2: ["of Soft Starlight", "of Comfort", "of Quiet Elegance", "of Orbit"],
            1: ["of Stellar Allure", "of First-Contact Grace", "of Luminous Silk", "of Supreme Polish"],
        },
    },
    "nuclear_post_apocalypse": {
        "archetype_names": {
            "cotton_bra": ["Patched Cotton Bra", "Sun-Bleached Everyday Bra", "Salvaged Soft Bra"],
            "sports_bra": ["Sturdy Runner Sports Bra", "Bunker PT Support Bra", "Compression Active Bra"],
            "lace_bra": ["Pre-War Vintage Lace Bra", "Kept-Safe Floral Lace Bra", "Heirloom Lace Bra"],
            "silk_bralette": ["Pre-War Satin Bralette", "Oasis Silk Bralette", "Preserved Soft Bralette"],
            "bustier": ["Renovated Satin Bustier", "Ribbon-Laced Pre-War Bustier", "Leather-Trim Bustier"],
            "bandeau": ["Soft Cloth Bandeau", "Salvaged Knit Bandeau", "Simple Wrap Bandeau"],
            "cotton_briefs": ["Bunker Cotton Briefs", "Clean Everyday Briefs", "Preserved Knit Briefs"],
            "boxers": ["Faded Plaid Boxers", "Loose Bunker Boxers", "Soft Cotton Boxers"],
            "silk_panties": ["Preserved Satin Panties", "Oasis Silk Briefs", "Vintage Silk Panties"],
            "lace_panties": ["Pre-War Lace Panties", "Kept-Safe Floral Briefs", "Delicate Vintage Panties"],
            "thong": ["Saved Pre-War Thong", "Thin Ribbon Thong", "Minimalist Satin Thong"],
            "boyshorts": ["Bunker Knit Boyshorts", "Soft Ribbed Shorties", "Clean Cotton Boyshorts"],
            "lingerie_set": ["Pristine Pre-War Lingerie Set", "Oasis Satin Matching Set", "Saved Lace Set"],
            "teddy": ["Preserved Silk Teddy", "Vintage Lace Teddy", "Kept-Safe Sheer Teddy"],
            "babydoll": ["Pre-War Chiffon Babydoll", "Soft Vintage Babydoll", "Oasis Sheer Babydoll"],
            "bodysuit_lingerie": ["Preserved Mesh Bodysuit", "Vintage Lace Bodysuit", "Satin Trim Bodysuit"],
            "corset_set": ["Heirloom Satin Corset Set", "Saved Lace Corset Set", "Oasis Garter Set"],
        },
        "prefixes": {
            3: ["Clean", "Simple", "Soft", "Everyday", "Bunker"],
            2: ["Preserved", "Pre-War", "Oasis", "Boutique", "Restored"],
            1: ["Mint-Condition", "Vault Heirloom", "Rare Vintage", "Luxury Pre-War", "Treasured"],
        },
        "suffixes": {
            2: ["of the Oasis", "of Better Days", "of Quiet Luxury", "of Comfort"],
            1: ["of the Old World", "of Untouched Silk", "of Golden Memories", "of Rare Allure"],
        },
    },
    "high_school": {
        "archetype_names": {
            "cotton_bra": ["Soft Cotton T-Shirt Bra", "Everyday Pastel Bra", "Simple Ribbed Bra"],
            "sports_bra": ["PE Racerback Sports Bra", "Breathable Track Bra", "Athletic Support Bra"],
            "lace_bra": ["Delicate Floral Lace Bra", "Boutique Scalloped Bra", "Ribbon-Trim Lace Bra"],
            "silk_bralette": ["Satin Triangle Bralette", "Pastel Silk Bralette", "Sheer Trim Bralette"],
            "bustier": ["Lace-Trimmed Satin Bustier", "Strapless Ribbon Bustier", "Fitted Boutique Bustier"],
            "bandeau": ["Seamless Cotton Bandeau", "Ribbed Strapless Bandeau", "Soft Lounge Bandeau"],
            "cotton_briefs": ["Everyday Cotton Briefs", "Simple Ribbed Briefs", "Pastel Knit Briefs"],
            "boxers": ["Classic Cotton Boxers", "Checkered Lounge Boxers", "Soft Knit Boxers"],
            "silk_panties": ["Pastel Satin Panties", "Soft Silk Briefs", "Bow-Trimmed Satin Panties"],
            "lace_panties": ["Floral Lace Panties", "Sheer Scalloped Briefs", "Ribbon-Trim Lace Panties"],
            "thong": ["Seamless Satin Thong", "Delicate Lace Thong", "Bow-Accent Sheer Thong"],
            "boyshorts": ["Soft Cotton Boyshorts", "Lace-Hem Lounge Shorties", "Sporty Ribbed Boyshorts"],
            "lingerie_set": ["Midnight Lace Lingerie Set", "Pastel Satin Matching Set", "Delicate Floral Set"],
            "teddy": ["Sheer Floral Lace Teddy", "Satin Ribbon Teddy", "Soft Mesh Teddy"],
            "babydoll": ["Chiffon Bow Babydoll", "Pastel Sheer Babydoll", "Lace-Trimmed Babydoll"],
            "bodysuit_lingerie": ["Delicate Lace Bodysuit", "Sheer Mesh Bodysuit", "Satin Trim Bodysuit"],
            "corset_set": ["Ribbon-Lace Corset Set", "Boutique Satin Corset Set", "Lace Garter Set"],
        },
        "prefixes": {
            3: ["Simple", "Soft", "Cotton", "Clean", "Everyday"],
            2: ["Boutique", "Pastel", "Delicate", "Ribbon-Trimmed", "Satin"],
            1: ["Designer", "Luxury Silk", "Haute Boutique", "Signature", "Exquisite"],
        },
        "suffixes": {
            2: ["of Soft Comfort", "of Delicate Charm", "of Lace", "of Style"],
            1: ["of Silk Elegance", "of Peerless Allure", "of Velvet Nights", "of Pure Luxury"],
        },
    },
}


def normalize_undergarment_scenario(scenario: str) -> str:
    """Normalizes scenario string to canonical undergarment genre key."""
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


def _roll_tier() -> int:
    r = random.random()
    if r < 0.05:
        return 1
    if r < 0.30:
        return 2
    return 3


def generate_random_undergarment(
    scenario: str = "fantasy",
    slot: str = "Underwear",
    tier: Optional[int] = None,
    archetype: Optional[str] = None,
    gender: str = "Female",
    is_nsfw: bool = True,
    is_child: bool = False,
) -> dict[str, Any] | None:
    """Generates a strictly NSFW-gated undergarment dict (`0 DT`, `{}` combat stats), or `None` if gated out."""
    if not is_nsfw or is_child or not is_nsfw_scenario(scenario):
        return None
    if slot not in ("Bra", "Underwear"):
        return None
    is_male = is_male_gender(gender)
    if slot == "Bra" and is_male:
        return None

    item_tier = tier if tier in (1, 2, 3) else _roll_tier()
    scen_key = normalize_undergarment_scenario(scenario)
    affix_data = SCENARIO_UNDERGARMENT_AFFIXES.get(scen_key, SCENARIO_UNDERGARMENT_AFFIXES["fantasy"])

    is_full_set = False
    if slot == "Bra":
        if archetype and archetype in LINGERIE_SET_ARCHETYPES:
            chosen_arch = archetype
            base_data = LINGERIE_SET_ARCHETYPES[chosen_arch]
            is_full_set = True
        elif archetype and archetype in BRA_ARCHETYPES:
            chosen_arch = archetype
            base_data = BRA_ARCHETYPES[chosen_arch]
            is_full_set = False
        else:
            combined_bra_pool: Dict[str, Dict[str, Any]] = {**BRA_ARCHETYPES, **LINGERIE_SET_ARCHETYPES}
            chosen_arch = random.choice(list(combined_bra_pool.keys()))
            base_data = combined_bra_pool[chosen_arch]
            is_full_set = bool(base_data.get("full_undergarment_set"))
        item_type = "Bra"
    else:
        if archetype and archetype in UNDERWEAR_ARCHETYPES:
            chosen_arch = archetype
        elif is_male:
            chosen_arch = random.choice(["cotton_briefs", "boxers"])
        else:
            female_pool = [k for k in UNDERWEAR_ARCHETYPES.keys() if k != "boxers"]
            chosen_arch = random.choice(female_pool)
        base_data = UNDERWEAR_ARCHETYPES[chosen_arch]
        item_type = "Underwear"

    genre_names = affix_data.get("archetype_names", {}).get(chosen_arch, [chosen_arch.replace("_", " ").title()])
    base_name = random.choice(genre_names)
    prefixes = affix_data.get("prefixes", {})
    suffixes = affix_data.get("suffixes", {})
    tier_names = {3: "Standard", 2: "Stylish", 1: "Luxury"}
    tier_name = tier_names.get(item_tier, "Standard")

    if item_tier == 1:
        pref = random.choice(prefixes.get(1, ["Luxury"]))
        suff_list = suffixes.get(1, [])
        name = f"{pref} {base_name} {random.choice(suff_list)}" if suff_list else f"{pref} {base_name}"
        social_affinity_bonus = 4
    elif item_tier == 2:
        pref = random.choice(prefixes.get(2, ["Delicate"]))
        suff_list = suffixes.get(2, [])
        name = f"{pref} {base_name} {random.choice(suff_list)}" if suff_list and random.random() < 0.65 else f"{pref} {base_name}"
        social_affinity_bonus = 2
    else:
        pref_list = prefixes.get(3, [])
        name = f"{random.choice(pref_list)} {base_name}" if pref_list and random.random() < 0.45 else base_name
        social_affinity_bonus = 0

    social_flags = list(base_data.get("social_flags", []))
    if is_full_set and "full_undergarment_set" not in social_flags:
        social_flags.append("full_undergarment_set")

    metadata: Dict[str, Any] = {
        "name": name,
        "tier": item_tier,
        "tier_name": tier_name,
        "slot": slot,
        "item_type": item_type,
        "archetype": chosen_arch,
        "base_dt": 0,
        "dt": 0,
        "type_dt": {},
        "stat_modifiers": {},
        "social_modifiers": {},
        "social_affinity_bonus": social_affinity_bonus,
        "social_flags": social_flags,
        "full_undergarment_set": is_full_set,
        "tags": derive_clothing_tags(style=str(base_data.get("style") or "casual"), social_vibe=social_flags),
    }

    return {
        "name": name,
        "item_type": item_type,
        "slot": slot,
        "effect": serialize_item(metadata),
        "metadata": metadata,
        "slot_cost": 1,
    }


def format_undergarment_card(metadata: Dict[str, Any]) -> str:
    """Formats a player-facing undergarment card without raw stat numbers or JSON tags."""
    name = metadata.get("name", "Undergarment")
    tier_name = metadata.get("tier_name", "Standard")
    slot = metadata.get("slot", "Underwear")
    tags = metadata.get("tags")
    if isinstance(tags, dict):
        style = str(tags.get("style") or "casual").replace("_", " ").title()
    else:
        style = "Casual"
    flags = ", ".join(str(f).replace("_", " ") for f in metadata.get("social_flags", []) if f != "full_undergarment_set")
    lines = [
        f"**{name}** ({tier_name})",
        f"**Slot:** {slot} • **Style:** {style}",
    ]
    if metadata.get("full_undergarment_set"):
        lines.append("**Coverage:** Matching Two-Piece Set (occupies Bra and Underwear)")
    if flags:
        lines.append(f"**Vibe:** {flags}")
    return "\n".join(lines)
