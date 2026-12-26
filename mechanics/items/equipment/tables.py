from __future__ import annotations
"""
Equipment tier definitions, archetype mappings, affix pools, and scenario vocabulary.
"""
from typing import Dict, Any, List, Tuple

from content.scenario_data import (
    is_anomalous_incursions_scenario,
    is_magic_enabled_scenario,
    resolve_scenario_key,
    resolve_tag_keys,
)

# -----------------------------------------------------------------------------
# 1. ARCHETYPES & ATTRIBUTE TAXONOMY
# -----------------------------------------------------------------------------

# -----------------------------------------------------------------------------
# 2. RARITY & TIER DEFINITIONS (DUAL-AXIS 4x4 & LEGACY READ-COMPAT)
# -----------------------------------------------------------------------------

QUALITY_TIERS: Tuple[str, ...] = ("crude", "standard", "fine", "masterwork")
ENCHANTMENT_TIERS: Tuple[str, ...] = ("none", "minor", "major", "mythic")

QUALITY_TIER_ALIASES: Dict[str, str] = {
    "crude": "crude",
    "worn": "crude",
    "q1": "crude",
    "standard": "standard",
    "regular": "standard",
    "q2": "standard",
    "fine": "fine",
    "high_quality": "fine",
    "fine_wrought": "fine",
    "fine-wrought": "fine",
    "q3": "fine",
    "masterwork": "masterwork",
    "q4": "masterwork",
}

ENCHANTMENT_TIER_ALIASES: Dict[str, str] = {
    "none": "none",
    "mundane": "none",
    "unenchanted": "none",
    "uninfused": "none",
    "e0": "none",
    "minor": "minor",
    "tier_3": "minor",
    "t3": "minor",
    "e1": "minor",
    "major": "major",
    "tier_2": "major",
    "t2": "major",
    "e2": "major",
    "mythic": "mythic",
    "tier_1": "mythic",
    "t1": "mythic",
    "legendary": "mythic",
    "e3": "mythic",
}

QUALITY_NAMES: Dict[str, str] = {
    "crude": "Crude",
    "standard": "Standard",
    "fine": "Fine-Wrought",
    "masterwork": "Masterwork",
    # Legacy read-compat aliases
    "worn": "Crude",
    "regular": "Standard",
    "high_quality": "Fine-Wrought",
}

ENCHANTMENT_NAMES: Dict[str, str] = {
    "none": "Mundane",
    "minor": "Minor Enchantment",
    "major": "Major Enchantment",
    "mythic": "Mythic Relic",
    # Legacy read-compat aliases
    "tier_3": "Minor Enchantment",
    "tier_2": "Major Enchantment",
    "tier_1": "Mythic Relic",
}

QUALITY_STAT_MULTIPLIERS: Dict[str, float] = {
    "crude": 0.85,
    "standard": 1.00,
    "fine": 1.15,
    "masterwork": 1.30,
    # Legacy read-compat aliases
    "worn": 0.85,
    "regular": 1.00,
    "high_quality": 1.15,
}
QUALITY_MULTIPLIERS = QUALITY_STAT_MULTIPLIERS

QUALITY_PRICE_MULTIPLIERS: Dict[str, float] = {
    "crude": 0.55,
    "standard": 1.00,
    "fine": 1.80,
    "masterwork": 3.20,
    # Legacy read-compat aliases
    "worn": 0.55,
    "regular": 1.00,
    "high_quality": 1.80,
}
QUALITY_PRICING_MULTIPLIERS = QUALITY_PRICE_MULTIPLIERS
MERCHANT_QUALITY_MULTIPLIERS = QUALITY_PRICE_MULTIPLIERS

ENCHANTMENT_PREMIUMS: Dict[str, int] = {
    "none": 0,
    "minor": 120,
    "major": 400,
    "mythic": 1350,
    # Legacy read-compat aliases
    "tier_3": 120,
    "tier_2": 400,
    "tier_1": 1350,
}
ENCHANTMENT_PRICE_PREMIUMS = ENCHANTMENT_PREMIUMS
ENCHANTMENT_FLAT_PREMIUMS = ENCHANTMENT_PREMIUMS
MERCHANT_ENCHANTMENT_PREMIUMS = ENCHANTMENT_PREMIUMS

QUALITY_AFFINITY_BONUS: Dict[str, int] = {
    "crude": 0,
    "standard": 0,
    "fine": 2,
    "masterwork": 4,
    # Legacy read-compat aliases
    "worn": 0,
    "regular": 0,
    "high_quality": 2,
}

QUALITY_LABELS_BY_GENRE: Dict[str, Dict[str, Dict[str, str]]] = {
    "fantasy": {
        "gear": {"crude": "Crude", "standard": "Standard", "fine": "Fine-Wrought", "masterwork": "Masterwork"},
        "clothing": {"crude": "Homespun", "standard": "Standard", "fine": "Tailored", "masterwork": "Royal Couture"},
    },
    "modern": {
        "gear": {"crude": "Surplus", "standard": "Factory-Issue", "fine": "Match-Grade", "masterwork": "Custom-Built"},
        "clothing": {"crude": "Thrifted", "standard": "Everyday", "fine": "Boutique", "masterwork": "Artisanal"},
    },
    "high_school": {
        "gear": {"crude": "Surplus", "standard": "Factory-Issue", "fine": "Match-Grade", "masterwork": "Custom-Built"},
        "clothing": {"crude": "Thrifted", "standard": "Everyday", "fine": "Boutique", "masterwork": "Artisanal"},
        "props": {"crude": "Budget", "standard": "Everyday", "fine": "Premium", "masterwork": "Artisanal"},
    },
    "sci_fi": {
        "gear": {"crude": "Scrap-Built", "standard": "Mil-Spec", "fine": "Calibrated", "masterwork": "Apex Prototype"},
        "clothing": {"crude": "Street-Grade", "standard": "Standard-Cut", "fine": "Designer-Line", "masterwork": "Signature Couture"},
    },
    "steampunk": {
        "gear": {"crude": "Rough-Cast", "standard": "Workshop-Grade", "fine": "Clockwork-Fitted", "masterwork": "Grand Artificer's"},
        "clothing": {"crude": "Plain-Weave", "standard": "Haberdashery", "fine": "Bespoke", "masterwork": "Salon Couture"},
    },
    "nuclear_post_apocalypse": {
        "gear": {"crude": "Makeshift", "standard": "Salvaged", "fine": "Reinforced", "masterwork": "Pre-War Mint"},
        "clothing": {"crude": "Patched", "standard": "Scavenged", "fine": "Mended", "masterwork": "Vault Heirloom"},
    },
}

ENCHANTMENT_LABELS_BY_GENRE: Dict[str, Dict[str, str]] = {
    "fantasy": {
        "none": "Unenchanted",
        "minor": "Minor Enchantment",
        "major": "Major Enchantment",
        "mythic": "Mythic Relic",
    },
    "steampunk": {
        "none": "Uninfused",
        "minor": "Aether-Touched",
        "major": "Aether-Infused",
        "mythic": "Aetheric Masterpiece",
    },
    "anomalous": {
        "none": "Mundane",
        "minor": "Grade III — Latent",
        "major": "Grade II — Resonant",
        "mythic": "Grade I — Sovereign",
    },
    "non_magic": {
        "none": "Mundane",
        "minor": "Mundane",
        "major": "Mundane",
        "mythic": "Mundane",
    },
}


def _resolve_label_genre_family(scenario: dict | str | None) -> str:
    """Resolve scenario string or dict into a QUALITY_LABELS_BY_GENRE family key."""
    if is_anomalous_incursions_scenario(scenario):
        return "modern"
    if isinstance(scenario, dict):
        raw_tags = scenario.get("tags")
        tags = resolve_tag_keys(raw_tags) if raw_tags else []
        raw_str = str(scenario.get("key") or scenario.get("scenario") or "").strip().lower()
    else:
        raw_str = str(scenario or "fantasy").strip().lower()
        if raw_str in ("modern", "anomalous"):
            return "modern"
        if raw_str.startswith("custom_combinator_"):
            tags = resolve_tag_keys(raw_str[len("custom_combinator_"):])
        else:
            resolved = resolve_scenario_key(raw_str)
            tags = resolve_tag_keys(resolved)

    tag_set = set(tags)
    if "steampunk" in tag_set or "steampunk" in raw_str:
        return "steampunk"
    if tag_set & {"cyberpunk", "space"} or any(w in raw_str for w in ("cyberpunk", "sci_fi", "scifi")):
        return "sci_fi"
    if "post_apocalypse" in tag_set or any(w in raw_str for w in ("post_apocalypse", "postapoc", "nuclear")):
        return "nuclear_post_apocalypse"
    if tag_set & {"high_school", "slice_of_life"} or any(w in raw_str for w in ("high_school", "slice_of_life")):
        return "high_school"
    if "urban_fantasy" in tag_set or "modern" in raw_str:
        return "modern"
    return "fantasy"


def get_tier_display_label(
    tier_key: str,
    *,
    axis: str,
    scenario: dict | str | None = "fantasy",
    item_category: str = "gear",
) -> str:
    """Return the genre- and category-aware display label for a quality or enchantment tier."""
    axis_norm = str(axis or "quality").strip().lower()
    if axis_norm in ("enchantment", "e"):
        raw_e = str(tier_key or "none").strip().lower().replace(" ", "_").replace("-", "_")
        canon_e = ENCHANTMENT_TIER_ALIASES.get(raw_e, "none")
        if not is_magic_enabled_scenario(scenario):
            return ENCHANTMENT_LABELS_BY_GENRE["non_magic"]["none"]
        raw_str = str(scenario or "").strip().lower() if not isinstance(scenario, dict) else str(
            scenario.get("key") or scenario.get("scenario") or ""
        ).strip().lower()
        if is_anomalous_incursions_scenario(scenario) or "anomalous" in raw_str:
            ench_family = "anomalous"
        elif "steampunk" in raw_str or (isinstance(scenario, dict) and "steampunk" in (scenario.get("tags") or [])):
            ench_family = "steampunk"
        else:
            ench_family = "fantasy"
        return ENCHANTMENT_LABELS_BY_GENRE[ench_family].get(canon_e, ENCHANTMENT_NAMES.get(canon_e, "Mundane"))

    raw_q = str(tier_key or "standard").strip().lower().replace(" ", "_").replace("-", "_")
    canon_q = QUALITY_TIER_ALIASES.get(raw_q, "standard")
    q_family = _resolve_label_genre_family(scenario)
    cat_raw = str(item_category or "gear").strip().lower()
    if cat_raw in (
        "clothing", "apparel", "accessories", "accessory", "undergarment",
        "undergarments", "lingerie", "bra", "underwear", "outer_top", "inner_top", "bottom",
    ):
        cat_key = "clothing"
    elif cat_raw in ("props", "prop", "tools", "tool", "bags", "bag"):
        cat_key = "props" if "props" in QUALITY_LABELS_BY_GENRE[q_family] else "clothing"
    else:
        cat_key = "gear"
    family_map = QUALITY_LABELS_BY_GENRE.get(q_family, QUALITY_LABELS_BY_GENRE["fantasy"])
    cat_map = family_map.get(cat_key, family_map["gear"])
    return cat_map.get(canon_q, QUALITY_NAMES.get(canon_q, "Standard"))


LEGACY_TIER_TO_DUAL_AXIS: Dict[int, Tuple[str, str]] = {
    1: ("masterwork", "mythic"),
    2: ("fine", "major"),
    3: ("standard", "none"),
}


def derive_legacy_tier(quality_tier: str = "standard", enchantment_tier: str = "none") -> int:
    """Derives backward-compatible legacy aggregate tier (1..3) from dual axes."""
    q_raw = str(quality_tier or "standard").strip().lower().replace(" ", "_").replace("-", "_")
    e_raw = str(enchantment_tier or "none").strip().lower().replace(" ", "_").replace("-", "_")
    q = QUALITY_TIER_ALIASES.get(q_raw, "standard")
    e = ENCHANTMENT_TIER_ALIASES.get(e_raw, "none")
    if e == "mythic" or q == "masterwork":
        return 1
    if e in ("minor", "major") or q == "fine":
        return 2
    return 3


_DEFENSIVE_AFFIXES: frozenset[str] = frozenset({
    "dt_bonus", "magic_dt", "def", "mdef", "eva",
    "physical_res", "energy_res",
    "fire_res", "shock_res", "ice_res", "poison_res",
    "holy_res", "dark_res", "earth_res", "water_res", "wind_res",
    "omni_res",
    "ballistic_weave", "ceramic_insert", "anti_puncture", "ablative_coating",
    "stun_res", "knockdown_res", "hazard_res",
    "max_hp", "hp_regen",
})

_WEAPON_AFFIXES: frozenset[str] = frozenset({
    "atk_pct", "matk_pct", "acc", "macc", "crit", "armor_penetration",
    "fire_convert", "shock_convert", "ice_convert", "poison_convert",
    "holy_convert", "dark_convert", "earth_convert", "water_convert",
    "wind_convert", "energy_convert",
    "max_mp", "mp_regen",
})

_CLOTHING_AFFIXES: frozenset[str] = frozenset({
    "fire_res", "shock_res", "ice_res", "poison_res",
    "holy_res", "dark_res", "earth_res", "water_res", "wind_res",
    "energy_res", "omni_res", "magic_dt", "stealth", "eva", "cha", "mp_regen",
})

_ACCESSORY_AFFIXES: frozenset[str] = frozenset({
    "matk_pct", "macc", "acc", "eva", "crit", "cha", "per",
    "fire_res", "shock_res", "ice_res", "poison_res",
    "holy_res", "dark_res", "earth_res", "water_res", "wind_res",
    "energy_res", "omni_res",
    "max_hp", "max_mp", "hp_regen", "mp_regen",
})

SLOT_ALLOWED_AFFIXES: Dict[str, frozenset[str]] = {
    "weapon": _WEAPON_AFFIXES,
    "off_hand_weapon": _WEAPON_AFFIXES,
    "shield": _DEFENSIVE_AFFIXES | frozenset({"block_chance"}),
    "armor": _DEFENSIVE_AFFIXES,
    "combat_wearable": _DEFENSIVE_AFFIXES,
    "head": _DEFENSIVE_AFFIXES,
    "face": _DEFENSIVE_AFFIXES,
    "gloves": _DEFENSIVE_AFFIXES,
    "shoes": _DEFENSIVE_AFFIXES,
    "clothing": _CLOTHING_AFFIXES,
    "outer_top": _CLOTHING_AFFIXES,
    "inner_top": _CLOTHING_AFFIXES,
    "bottom": _CLOTHING_AFFIXES,
    "accessory": _ACCESSORY_AFFIXES,
    "undergarment": frozenset(),
    "bra": frozenset(),
    "underwear": frozenset(),
}

E3_SIGNATURE_PASSIVES: Dict[str, Dict[str, Any]] = {
    "fire": {
        "id": "sig_fire_brand",
        "name": "Emberbrand",
        "weapon": {"on_hit_debuffs": [{"status": "Burned", "chance": 0.20, "duration": 2}]},
        "wearable": {"dr_bonus": {"fire": 12}},
        "warding": {"dr_bonus": {"fire": 12}},
    },
    "ice": {
        "id": "sig_ice_rime",
        "name": "Rimebound",
        "weapon": {"on_hit_debuffs": [{"status": "Chilled", "chance": 0.20, "duration": 2}]},
        "wearable": {"dr_bonus": {"ice": 12}},
        "warding": {"dr_bonus": {"ice": 12}},
    },
    "shock": {
        "id": "sig_shock_arc",
        "name": "Arc-Capacitor",
        "weapon": {"on_hit_debuffs": [{"status": "Shocked", "chance": 0.20, "duration": 2}]},
        "wearable": {"dr_bonus": {"shock": 12}},
        "warding": {"dr_bonus": {"shock": 12}},
    },
    "poison": {
        "id": "sig_poison_blight",
        "name": "Viper-Etched",
        "weapon": {"on_hit_debuffs": [{"status": "Poisoned", "chance": 0.20, "duration": 2}]},
        "wearable": {"dr_bonus": {"poison": 12}},
        "warding": {"dr_bonus": {"poison": 12}},
    },
    "holy": {
        "id": "sig_holy_radiance",
        "name": "Dawnbrand",
        "weapon": {"on_hit_debuffs": [{"status": "Exposed", "chance": 0.20, "duration": 2}]},
        "wearable": {"dr_bonus": {"holy": 12}},
        "warding": {"dr_bonus": {"holy": 12}},
    },
    "dark": {
        "id": "sig_dark_eclipse",
        "name": "Umbral Siphon",
        "weapon": {"on_hit_debuffs": [{"status": "Weakened", "chance": 0.20, "duration": 2}]},
        "wearable": {"dr_bonus": {"dark": 12}},
        "warding": {"dr_bonus": {"dark": 12}},
    },
    "earth": {
        "id": "sig_earth_tremor",
        "name": "Tectonic Weight",
        "weapon": {"on_hit_debuffs": [{"status": "Staggered", "chance": 0.20, "duration": 1}]},
        "wearable": {"dr_bonus": {"earth": 12}},
        "warding": {"dr_bonus": {"earth": 12}},
    },
    "water": {
        "id": "sig_water_surge",
        "name": "Tidecaller",
        "weapon": {"on_hit_debuffs": [{"status": "Soaked", "chance": 0.20, "duration": 2}]},
        "wearable": {"dr_bonus": {"water": 12}},
        "warding": {"dr_bonus": {"water": 12}},
    },
    "wind": {
        "id": "sig_wind_squall",
        "name": "Gale-Woven",
        "weapon": {"on_hit_debuffs": [{"status": "Disoriented", "chance": 0.20, "duration": 2}]},
        "wearable": {"dr_bonus": {"wind": 12}},
        "warding": {"dr_bonus": {"wind": 12}},
    },
    "arcane": {
        "id": "sig_arcane_conduit",
        "name": "Leyline Conduit",
        "weapon": {"spell_mp_discount_extra": 1, "spell_crit_bonus": 5},
        "wearable": {"turn_regen_pct": {"mp": 0.04}},
        "warding": {"turn_regen_pct": {"mp": 0.04}},
    },
    "defense": {
        "id": "sig_defense_bastion",
        "name": "Bastion Ward",
        "weapon": {"armor_penetration": 0.05},
        "wearable": {"retaliation_ward": {"chance": 0.15, "status": "Staggered", "duration": 1}, "turn_regen_pct": {"hp": 0.04}},
        "warding": {"dr_bonus": {"physical": 8}},
    },
    "agility": {
        "id": "sig_agility_tempest",
        "name": "Quicksilver Poise",
        "weapon": {"init_mod": 6, "eva": 5, "armor_penetration": 0.05},
        "wearable": {"init_mod": 6, "eva": 5},
        "warding": {"init_mod": 6, "eva": 5},
    },
}

TIER_NAMES = {
    3: "Standard",
    2: "Enchanted / Superior",
    1: "Legendary / Relic"
}

TIER_WEIGHTS = {
    3: 0.70,  # 70% Common / Standard
    2: 0.25,  # 25% Rare / Enchanted
    1: 0.05   # 5% Legendary / Masterwork
}

TIER_EMOJIS = {
    3: "⚪",
    2: "🔷",
    1: "👑"
}

# -----------------------------------------------------------------------------
# 3. PROCEDURAL AFFIX & MULTI-ATTRIBUTE GENERATION POOLS
# -----------------------------------------------------------------------------

RANDOM_AFFIX_POOL: Dict[str, Dict[str, Any]] = {
    # Offensive Multiplier Affixes
    "atk_pct": {
        "type": "offensive", "stat": "atk_pct", "label": "ATK Power", "icon": "⚔️",
        "t3_range": (4, 8), "t2_range": (9, 15), "t1_range": (16, 25), "is_pct": True,
        "themes": ["defense", "agility", "arcane"]
    },
    "matk_pct": {
        "type": "offensive", "stat": "matk_pct", "label": "MATK Power", "icon": "🔮",
        "t3_range": (4, 8), "t2_range": (9, 15), "t1_range": (16, 25), "is_pct": True,
        "themes": ["arcane", "holy", "dark"]
    },
    "acc": {
        "type": "offensive", "stat": "acc", "label": "ACC", "icon": "🎯",
        "t3_range": (3, 6), "t2_range": (6, 10), "t1_range": (10, 16), "is_pct": True,
        "themes": ["agility", "arcane"]
    },
    "macc": {
        "type": "offensive", "stat": "macc", "label": "MACC", "icon": "💫",
        "t3_range": (3, 6), "t2_range": (6, 10), "t1_range": (10, 16), "is_pct": True,
        "themes": ["arcane", "holy"]
    },
    "crit": {
        "type": "offensive", "stat": "crit", "label": "CRIT", "icon": "🌟",
        "t3_range": (3, 5), "t2_range": (5, 9), "t1_range": (9, 15), "is_pct": True,
        "themes": ["agility", "dark"]
    },
    # Elemental Damage Conversion Affixes (converts % of player attack to element)
    "fire_convert": {
        "type": "offensive", "stat": "fire_convert", "label": "Fire Conversion", "icon": "🔥",
        "t3_range": (15, 20), "t2_range": (25, 35), "t1_range": (40, 50), "is_pct": True,
        "themes": ["fire"]
    },
    "shock_convert": {
        "type": "offensive", "stat": "shock_convert", "label": "Shock Conversion", "icon": "⚡",
        "t3_range": (15, 20), "t2_range": (25, 35), "t1_range": (40, 50), "is_pct": True,
        "themes": ["shock"]
    },
    "ice_convert": {
        "type": "offensive", "stat": "ice_convert", "label": "Frost Conversion", "icon": "❄️",
        "t3_range": (15, 20), "t2_range": (25, 35), "t1_range": (40, 50), "is_pct": True,
        "themes": ["ice"]
    },
    "poison_convert": {
        "type": "offensive", "stat": "poison_convert", "label": "Poison Conversion", "icon": "🧪",
        "t3_range": (15, 20), "t2_range": (25, 35), "t1_range": (40, 50), "is_pct": True,
        "themes": ["poison"]
    },
    "holy_convert": {
        "type": "offensive", "stat": "holy_convert", "label": "Holy Conversion", "icon": "✨",
        "t3_range": (15, 20), "t2_range": (25, 35), "t1_range": (40, 50), "is_pct": True,
        "themes": ["holy"]
    },
    "dark_convert": {
        "type": "offensive", "stat": "dark_convert", "label": "Dark Conversion", "icon": "🌑",
        "t3_range": (15, 20), "t2_range": (25, 35), "t1_range": (40, 50), "is_pct": True,
        "themes": ["dark"]
    },
    "earth_convert": {
        "type": "offensive", "stat": "earth_convert", "label": "Earth Conversion", "icon": "🪨",
        "t3_range": (15, 20), "t2_range": (25, 35), "t1_range": (40, 50), "is_pct": True,
        "themes": ["earth"]
    },
    "water_convert": {
        "type": "offensive", "stat": "water_convert", "label": "Water Conversion", "icon": "🌊",
        "t3_range": (15, 20), "t2_range": (25, 35), "t1_range": (40, 50), "is_pct": True,
        "themes": ["water"]
    },
    "wind_convert": {
        "type": "offensive", "stat": "wind_convert", "label": "Wind Conversion", "icon": "🌪️",
        "t3_range": (15, 20), "t2_range": (25, 35), "t1_range": (40, 50), "is_pct": True,
        "themes": ["wind"]
    },
    "energy_convert": {
        "type": "offensive", "stat": "energy_convert", "label": "Energy Conversion", "icon": "⚡",
        "t3_range": (15, 20), "t2_range": (25, 35), "t1_range": (40, 50), "is_pct": True,
        "themes": ["arcane", "shock"]
    },

    # Defensive & Damage Threshold (DT) Affixes
    "dt_bonus": {
        "type": "defensive", "stat": "dt_bonus", "label": "Hardened Plating", "icon": "🛡️",
        "t3_range": (2, 4), "t2_range": (5, 8), "t1_range": (9, 15), "is_pct": False,
        "themes": ["defense"]
    },
    "magic_dt": {
        "type": "defensive", "stat": "magic_dt", "label": "Arcane Warding", "icon": "🔮",
        "t3_range": (3, 5), "t2_range": (6, 10), "t1_range": (11, 18), "is_pct": False,
        "themes": ["arcane", "holy"]
    },
    "def": {
        "type": "defensive", "stat": "def", "label": "Armor Rating (DEF & DT)", "icon": "🛡️",
        "t3_range": (4, 8), "t2_range": (8, 14), "t1_range": (14, 22), "is_pct": False,
        "themes": ["defense"]
    },
    "mdef": {
        "type": "defensive", "stat": "mdef", "label": "Arcane Defense (MDEF & Magic DT)", "icon": "✨",
        "t3_range": (4, 8), "t2_range": (8, 14), "t1_range": (14, 22), "is_pct": False,
        "themes": ["arcane", "defense"]
    },
    "eva": {
        "type": "defensive", "stat": "eva", "label": "EVA", "icon": "💨",
        "t3_range": (3, 6), "t2_range": (6, 10), "t1_range": (10, 16), "is_pct": True,
        "themes": ["agility"]
    },
    "block_chance": {
        "type": "defensive", "stat": "block_chance", "label": "Block Rate", "icon": "🛡️",
        "t3_range": (4, 8), "t2_range": (8, 14), "t1_range": (14, 20), "is_pct": True,
        "themes": ["defense"]
    },

    # Damage Resistance (DR%) Affixes
    "physical_res": {
        "type": "resistance", "stat": "physical_res", "label": "Kinetic Dampening", "icon": "🪨",
        "t3_range": (6, 10), "t2_range": (11, 18), "t1_range": (19, 28), "is_pct": True,
        "themes": ["defense"]
    },
    "energy_res": {
        "type": "resistance", "stat": "energy_res", "label": "Energy Dissipation", "icon": "⚡",
        "t3_range": (10, 18), "t2_range": (18, 28), "t1_range": (28, 40), "is_pct": True,
        "themes": ["arcane", "shock"]
    },
    "fire_res": {
        "type": "resistance", "stat": "fire_res", "label": "Fire Res", "icon": "🔥",
        "t3_range": (10, 18), "t2_range": (18, 28), "t1_range": (28, 40), "is_pct": True,
        "themes": ["fire"]
    },
    "shock_res": {
        "type": "resistance", "stat": "shock_res", "label": "Shock Res", "icon": "⚡",
        "t3_range": (10, 18), "t2_range": (18, 28), "t1_range": (28, 40), "is_pct": True,
        "themes": ["shock"]
    },
    "ice_res": {
        "type": "resistance", "stat": "ice_res", "label": "Ice Res", "icon": "❄️",
        "t3_range": (10, 18), "t2_range": (18, 28), "t1_range": (28, 40), "is_pct": True,
        "themes": ["ice"]
    },
    "poison_res": {
        "type": "resistance", "stat": "poison_res", "label": "Poison Res", "icon": "🧪",
        "t3_range": (10, 18), "t2_range": (18, 28), "t1_range": (28, 40), "is_pct": True,
        "themes": ["poison"]
    },
    "holy_res": {
        "type": "resistance", "stat": "holy_res", "label": "Holy Res", "icon": "✨",
        "t3_range": (10, 18), "t2_range": (18, 28), "t1_range": (28, 40), "is_pct": True,
        "themes": ["holy"]
    },
    "dark_res": {
        "type": "resistance", "stat": "dark_res", "label": "Dark Res", "icon": "🌑",
        "t3_range": (10, 18), "t2_range": (18, 28), "t1_range": (28, 40), "is_pct": True,
        "themes": ["dark"]
    },
    "earth_res": {
        "type": "resistance", "stat": "earth_res", "label": "Earth Res", "icon": "🪨",
        "t3_range": (10, 18), "t2_range": (18, 28), "t1_range": (28, 40), "is_pct": True,
        "themes": ["earth", "defense"]
    },
    "water_res": {
        "type": "resistance", "stat": "water_res", "label": "Water Res", "icon": "🌊",
        "t3_range": (10, 18), "t2_range": (18, 28), "t1_range": (28, 40), "is_pct": True,
        "themes": ["water"]
    },
    "wind_res": {
        "type": "resistance", "stat": "wind_res", "label": "Wind Res", "icon": "🌪️",
        "t3_range": (10, 18), "t2_range": (18, 28), "t1_range": (28, 40), "is_pct": True,
        "themes": ["wind", "agility"]
    },
    "omni_res": {
        "type": "resistance", "stat": "omni_res", "label": "Omni Res", "icon": "🌈",
        "t3_range": (0, 0), "t2_range": (8, 14), "t1_range": (15, 25), "is_pct": True,
        "themes": ["arcane", "holy"]
    },

    # Ballistic & Projectile Armor Defense Affixes
    "ballistic_weave": {
        "type": "resistance", "stat": "ballistic_weave", "label": "Ballistic Weave", "icon": "🛡️",
        "t3_range": (6, 10), "t2_range": (10, 16), "t1_range": (16, 24), "is_pct": False,
        "themes": ["defense"]
    },
    "ceramic_insert": {
        "type": "resistance", "stat": "ceramic_insert", "label": "Ceramic Plating", "icon": "🪨",
        "t3_range": (6, 10), "t2_range": (10, 16), "t1_range": (16, 24), "is_pct": False,
        "themes": ["defense"]
    },
    "anti_puncture": {
        "type": "resistance", "stat": "anti_puncture", "label": "Anti-Puncture", "icon": "🗡️",
        "t3_range": (6, 10), "t2_range": (10, 14), "t1_range": (14, 20), "is_pct": False,
        "themes": ["defense"]
    },
    "ablative_coating": {
        "type": "resistance", "stat": "ablative_coating", "label": "Ablative Coating", "icon": "✨",
        "t3_range": (6, 10), "t2_range": (10, 16), "t1_range": (16, 24), "is_pct": False,
        "themes": ["arcane", "defense"]
    },

    # Vitals & Recovery Affixes
    "max_hp": {
        "type": "vitals", "stat": "max_hp", "label": "Max HP", "icon": "❤️",
        "t3_range": (10, 20), "t2_range": (20, 40), "t1_range": (40, 75), "is_pct": False,
        "themes": ["defense"]
    },
    "max_mp": {
        "type": "vitals", "stat": "max_mp", "label": "Max MP", "icon": "💙",
        "t3_range": (8, 15), "t2_range": (15, 30), "t1_range": (30, 60), "is_pct": False,
        "themes": ["arcane"]
    },
    "hp_regen": {
        "type": "vitals", "stat": "hp_regen", "label": "HP Regen", "icon": "💚",
        "t3_range": (1, 2), "t2_range": (2, 4), "t1_range": (4, 8), "is_pct": False,
        "themes": ["holy"]
    },
    "mp_regen": {
        "type": "vitals", "stat": "mp_regen", "label": "MP Regen", "icon": "💙",
        "t3_range": (1, 2), "t2_range": (2, 4), "t1_range": (4, 7), "is_pct": False,
        "themes": ["arcane"]
    }
}

THEME_VOCABULARY: Dict[str, Dict[str, List[str]]] = {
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
    "defense": {
        "prefixes_t3": ["Stout", "Sturdy", "Hardened", "Reinforced"],
        "prefixes_t2": ["Adamantine", "Bulwark", "Mountain-Hewn", "Ironclad", "Fortified"],
        "prefixes_t1": ["Titan-Forged", "Colossus", "Invulnerable", "Aegis-Bound", "Bastion"],
        "suffixes_t2": ["of Fortitude", "of the Guardian", "of the Mountain", "of Iron"],
        "suffixes_t1": ["of the Titan", "of Invulnerability", "of the Mountain King", "of Unyielding Bastion"]
    },
    "agility": {
        "prefixes_t3": ["Light", "Quick", "Nimble", "Fleet"],
        "prefixes_t2": ["Zephyr", "Feather-Light", "Wind-Carved", "Phantom", "Swiftwing"],
        "prefixes_t1": ["Temporal", "Sonic-Speed", "Mirage", "Shadow-Step", "Gale-Sovereign"],
        "suffixes_t2": ["of Swiftness", "of the Zephyr", "of the Duelist", "of Haste"],
        "suffixes_t1": ["of the Wind God", "of Instant Reflexes", "of the Phantom Lord", "of Temporal Grace"]
    },
    "arcane": {
        "prefixes_t3": ["Rune", "Focus", "Apprentice's", "Mystic"],
        "prefixes_t2": ["Runic", "Gilded", "Mithril", "Eldritch", "Sorcerer's"],
        "prefixes_t1": ["Astral", "Archmage's", "Cosmic", "Leyline-Master's", "Mythic"],
        "suffixes_t2": ["of Warding", "of Arcana", "of the Mystic", "of Focus"],
        "suffixes_t1": ["of Astral Ruin", "of the Archmage", "of Infinite Leylines", "of Immortality"]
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

SCENARIO_AFFIXES: Dict[str, Dict[str, List[str]]] = {
    "fantasy": {
        "prefixes_t3": ["Iron", "Steel", "Hardened", "Honed", "Stout", "Sturdy", "Apprentice's"],
        "prefixes_t2": ["Runic", "Gilded", "Obsidian", "Mithril", "Flame-Forged", "Frost-Bound", "Storm-Wrought"],
        "prefixes_t1": ["Sunfire", "Dragon-Forged", "Void-Touched", "Celestial", "Abyssal", "God-King's", "Aegis-Bound"],
        "suffixes_t2": ["of Sparks", "of Frost", "of the Guardian", "of Swiftness", "of Piercing", "of Warding"],
        "suffixes_t1": ["of the Dragon Slayer", "of the World-Ender", "of Eternal Dawn", "of Astral Ruin", "of Immortality"]
    },
    "scifi": {
        "prefixes_t3": ["Titanium", "Standard-Issue", "Composite", "Field", "Carbon", "Alloy"],
        "prefixes_t2": ["Overcharged", "Plasma-Infused", "Hyper-Coil", "Nanite-Lined", "Cryo-Cooled", "Quantum"],
        "prefixes_t1": ["Supernova", "Antimatter", "Dark-Energy", "Singularity", "Omni-Core", "Chrono-Phase"],
        "suffixes_t2": ["of Havoc", "of Overdrive", "of the Vanguard", "of Phase-Shift", "of the Sentinel"],
        "suffixes_t1": ["of the Dreadnought", "of Absolute Zero", "of Stellar Annihilation", "of the Singularity"]
    },
    "cyberpunk": {
        "prefixes_t3": ["Militech", "Street-Grade", "Chrome", "Reinforced", "Tungsten", "Cyber"],
        "prefixes_t2": ["Overclocked", "Smart-Linked", "Thermal-Chambered", "Neuro-Wired", "Sub-Dermal"],
        "prefixes_t1": ["Arasaka Prototype", "Black-ICE", "Kiroshi Masterwork", "Ghost-Protocol", "Zero-Day"],
        "suffixes_t2": ["of the Phantom", "of the Mercenary", "of Recoil-Bypass", "of Target-Lock"],
        "suffixes_t1": ["of Cyber-Dominance", "of the High-Roller", "of Neural Decapitation"]
    },
    "postapoc": {
        "prefixes_t3": ["Scrap-Metal", "Rusty", "Spiked", "Jury-Rigged", "Makeshift", "Lead-Lined"],
        "prefixes_t2": ["Rad-Hardened", "Bio-Toxic", "Reinforced-Steel", "Wasteland-Master", "Fuel-Injected"],
        "prefixes_t1": ["Doomsday", "Nuclear-Winter", "Alpha-Mutant", "Apex-Scavenger", "Titan-Forged"],
        "suffixes_t2": ["of the Scavenger", "of the Raider", "of Rust & Ruin", "of the Wasteland"],
        "suffixes_t1": ["of Total Extinction", "of the Apocalypse Sovereign", "of the Radioactive Storm"]
    },
    "high_school": {
        "prefixes_t3": ["Standard", "Student", "Classroom", "Campus", "Clean", "Everyday", "Casual"],
        "prefixes_t2": ["Tailored", "Designer", "Honors", "Varsity", "Vintage", "Preppy", "Trendy"],
        "prefixes_t1": ["Student Council President's", "Valedictorian's", "Festival Champion's", "Custom-Tailored", "Prizewinning"],
        "suffixes_t2": ["of the Honor Roll", "of Youth", "of the Study Group", "of Style", "of Friendship"],
        "suffixes_t1": ["of Everlasting Memories", "of the Grand Festival", "of Pure Romance", "of the Campus Legend"]
    },
    "slice_of_life": {
        "prefixes_t3": ["Cozy", "Comfy", "Pastel", "Handmade", "Simple", "Favorite"],
        "prefixes_t2": ["Artisanal", "Boutique", "Charming", "Warm", "Sentimental", "Aesthetic"],
        "prefixes_t1": ["Heirloom", "Beloved", "Prizewinning", "Heartwarming", "Iconic"],
        "suffixes_t2": ["of Cozy Days", "of the Neighborhood", "of Sunny Afternoons", "of Heartfelt Bonds"],
        "suffixes_t1": ["of Cherished Moments", "of Endless Spring", "of True Harmony"]
    },
    "steampunk": {
        "prefixes_t3": ["Brass-Plated", "Copper", "Clockwork", "Steam-Vented", "Rivet-Bound", "Machinist's", "Standard"],
        "prefixes_t2": ["Pneumatic", "Galvanic", "Aether-Tuned", "Boiler-Forged", "Voltaic", "Pressurized", "Gilded-Gear"],
        "prefixes_t1": ["Perpetual-Motion", "Grand Victorian", "Master Artificer's", "Aether-Sovereign's", "Dreadnought's", "Tesla's Masterwork"],
        "suffixes_t2": ["of the Piston", "of Steam Exhaust", "of Galvanic Induction", "of Copper Coils", "of Valve Rupture"],
        "suffixes_t1": ["of Clockwork Ruin", "of the Brass Core", "of Endless Pressure", "of the High Boiler", "of Aetheric Resonance"]
    },
    "dark_fantasy": {
        "prefixes_t3": ["Weathered", "Blood-Stained", "Grim", "Jagged", "Ashen", "Roughspun", "Grave-Dug"],
        "prefixes_t2": ["Hex-Forged", "Cursed", "Grave-Tainted", "Sanguine", "Blight-Edged", "Bone-Carved", "Shadow-Veiled"],
        "prefixes_t1": ["Eldritch", "Abyssal-Vein", "Death-Lord's", "God-Slayer's", "Cataclysmic", "Blood-Pact", "Marrow-Forged"],
        "suffixes_t2": ["of Torment", "of the Grave", "of the Pale Moon", "of Weeping Shadow", "of the Hex-Binder"],
        "suffixes_t1": ["of Eternal Damnation", "of the Abyssal Void", "of Endless Agony", "of the Desolate Throne"]
    },
    "non_combat": {
        "prefixes_t3": ["Standard", "Casual", "Everyday", "Neat", "Simple"],
        "prefixes_t2": ["Stylish", "Bespoke", "Polished", "Trendy", "Elegant"],
        "prefixes_t1": ["Masterpiece", "Signature", "Iconic", "Prestige", "Exquisite"],
        "suffixes_t2": ["of Personal Flair", "of Elegance", "of Leisure", "of Everyday Joy"],
        "suffixes_t1": ["of Perfection", "of Unforgettable Memories", "of Peerless Charm"]
    }
}

# Alias mappings for scenario keys
SCENARIO_AFFIXES["sci_fi"] = SCENARIO_AFFIXES["scifi"]
SCENARIO_AFFIXES["nuclear_post_apocalypse"] = SCENARIO_AFFIXES["postapoc"]

def normalize_equipment_scenario(scenario: str) -> str:
    """Normalizes scenario input string to canonical equipment affix key."""
    scen = str(scenario or "fantasy").lower().strip()
    if any(w in scen for w in ("steampunk", "clockwork", "victorian", "aether", "boiler")):
        return "steampunk"
    if any(w in scen for w in ("cyberpunk", "cyber", "hacker", "techie", "netrunner")):
        return "cyberpunk"
    if any(w in scen for w in ("apocalypse", "apocalyptic", "wasteland", "fallout", "rad", "nuclear", "postapoc")):
        return "postapoc"
    if any(w in scen for w in ("sci_fi", "scifi", "space", "future", "marine", "star")):
        return "scifi"
    if any(w in scen for w in ("dark_fantasy", "grim", "gothic", "eldritch", "curse", "blood", "horror", "grave")):
        return "dark_fantasy"
    if any(w in scen for w in ("high_school", "school", "academy", "campus", "student")):
        return "high_school"
    if any(w in scen for w in ("slice_of_life", "cozy", "cafe", "slice")):
        return "slice_of_life"
    if any(w in scen for w in ("non_combat",)):
        return "non_combat"
    return "fantasy"

NON_COMBAT_WEAPON_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "fountain_pen": {"name": "Fountain Pen", "mass": "light", "handedness": "1H", "attack_types": ["utility"]},
    "mechanical_pencil": {"name": "Mechanical Pencil", "mass": "light", "handedness": "1H", "attack_types": ["utility"]},
    "wooden_ruler": {"name": "Wooden Ruler", "mass": "light", "handedness": "1H", "attack_types": ["utility"]},
    "umbrella": {"name": "Vinyl Umbrella", "mass": "light", "handedness": "1H", "attack_types": ["utility"]},
    "tennis_racket": {"name": "Tennis Racket", "mass": "light", "handedness": "1H", "attack_types": ["sports"]},
    "smart_stylus": {"name": "Digital Stylus", "mass": "light", "handedness": "1H", "attack_types": ["tech"]},
    "acoustic_guitar": {"name": "Acoustic Guitar", "mass": "medium", "handedness": "2H", "attack_types": ["music"]},
    "sketchbook": {"name": "Hardcover Sketchbook", "mass": "light", "handedness": "1H", "attack_types": ["art"]}
}

NON_COMBAT_ARMOR_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "school_blazer": {"name": "School Blazer", "armor_type": "clothing", "protection_types": ["style"]},
    "cardigan": {"name": "Knitted Cardigan", "armor_type": "clothing", "protection_types": ["warmth"]},
    "sailor_uniform": {"name": "Sailor Uniform Top", "armor_type": "clothing", "protection_types": ["style"]},
    "pleated_skirt": {"name": "Pleated Uniform Skirt", "armor_type": "clothing", "protection_types": ["style"]},
    "uniform_slacks": {"name": "Pressed Uniform Slacks", "armor_type": "clothing", "protection_types": ["style"]},
    "hoodie": {"name": "Casual Streetwear Hoodie", "armor_type": "clothing", "protection_types": ["comfort"]},
    "tracksuit": {"name": "PE Athletic Tracksuit", "armor_type": "clothing", "protection_types": ["athletic"]}
}

NON_COMBAT_SHIELD_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "school_satchel": {"name": "Leather School Satchel", "mass": "light", "handedness": "1H", "block_chance": 0},
    "canvas_backpack": {"name": "Canvas Student Backpack", "mass": "light", "handedness": "1H", "block_chance": 0},
    "tote_bag": {"name": "Cotton Tote Bag", "mass": "light", "handedness": "1H", "block_chance": 0},
    "binder_folder": {"name": "Hardcover Ring Binder", "mass": "light", "handedness": "1H", "block_chance": 0}
}

NON_COMBAT_ACCESSORY_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "school_ribbon": {"slot": "Accessory 1", "name": "Silk Uniform Ribbon"},
    "enamel_badge": {"slot": "Accessory 2", "name": "Student Council Enamel Pin"},
    "smartwatch": {"slot": "Accessory 3", "name": "Modern Smartwatch"},
    "charm_keychain": {"slot": "Accessory 4", "name": "Cute Mascot Keychain"},
    "earbuds": {"slot": "Accessory 1", "name": "Wireless Earbuds"}
}

# -----------------------------------------------------------------------------
# 4. METADATA PARSING, SERIALIZATION & CARD FORMATTING
# -----------------------------------------------------------------------------

