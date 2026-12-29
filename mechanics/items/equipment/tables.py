from __future__ import annotations
"""
Equipment tier definitions, archetype mappings, affix pools, and scenario vocabulary.
"""
import copy
from typing import Any, Dict, List, Tuple

from content.scenario_data import (
    is_anomalous_incursions_scenario,
    is_magic_enabled_scenario,
    resolve_scenario_key,
    resolve_tag_keys,
)
from mechanics.items.equipment.affix_catalog import CURATED_AFFIX_POOL
from mechanics.system.elements import THEME_SYNONYMS, resolve_theme_key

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


_SLOT_ALLOWED_KEYS: Tuple[str, ...] = (
    "weapon",
    "off_hand_weapon",
    "shield",
    "armor",
    "combat_wearable",
    "head",
    "face",
    "gloves",
    "shoes",
    "clothing",
    "outer_top",
    "inner_top",
    "bottom",
    "accessory",
    "undergarment",
    "bra",
    "underwear",
)

SLOT_ALLOWED_AFFIXES: Dict[str, frozenset[str]] = {
    slot_k: frozenset(
        affix_k
        for affix_k, affix_def in CURATED_AFFIX_POOL.items()
        if slot_k in affix_def.get("allowed_slots", ())
    )
    for slot_k in _SLOT_ALLOWED_KEYS
}

E3_SIGNATURE_PASSIVE_BRANCHES: Dict[str, Tuple[Dict[str, Any], Dict[str, Any]]] = {
    "fire": (
        {
            "id": "sig_fire_brand",
            "name": "Emberbrand",
            "weapon": {
                "on_hit_debuffs": [{"status": "Burned", "chance": 0.20, "duration": 2}],
                "execute_bonus": 0.10,
            },
            "wearable": {"dr_bonus": {"fire": 12}, "thermal_comfort": 1},
            "warding": {"dr_bonus": {"fire": 12}, "thermal_comfort": 1},
        },
        {
            "id": "sig_fire_pyreburst",
            "name": "Pyreburst",
            "weapon": {
                "crit_damage": 0.18,
                "on_hit_debuffs": [{"status": "Burned", "chance": 0.10, "duration": 2}],
            },
            "wearable": {"counter_thorns": 0.10, "dr_bonus": {"fire": 8}},
            "warding": {"counter_thorns": 0.10, "dr_bonus": {"fire": 8}},
        },
    ),
    "ice": (
        {
            "id": "sig_ice_rime",
            "name": "Rimebound",
            "weapon": {"on_hit_debuffs": [{"status": "Chilled", "chance": 0.20, "duration": 2}]},
            "wearable": {"dr_bonus": {"ice": 12}, "thermal_comfort": 1},
            "warding": {"dr_bonus": {"ice": 12}, "thermal_comfort": 1},
        },
        {
            "id": "sig_ice_glacier",
            "name": "Glacierheart",
            "weapon": {
                "poise_shred": 0.12,
                "on_hit_debuffs": [{"status": "Frozen", "chance": 0.10, "duration": 1}],
            },
            "wearable": {"guard_bonus": 6, "dr_bonus": {"ice": 12}},
            "warding": {"guard_bonus": 6, "dr_bonus": {"ice": 12}},
        },
    ),
    "electric": (
        {
            "id": "sig_electric_arc",
            "name": "Arc-Capacitor",
            "weapon": {
                "on_hit_debuffs": [{"status": "Shocked", "chance": 0.20, "duration": 2}],
                "init_mod": 3,
            },
            "wearable": {"dr_bonus": {"electric": 12}, "init_mod": 3},
            "warding": {"dr_bonus": {"electric": 12}, "init_mod": 3},
        },
        {
            "id": "sig_electric_surge",
            "name": "Overclocked Surge",
            "weapon": {"first_strike_crit": 15, "mp_on_hit": 4},
            "wearable": {"counter_thorns": 0.12, "status_res": {"stun": 15}},
            "warding": {"counter_thorns": 0.12, "status_res": {"stun": 15}},
        },
    ),
    "bio": (
        {
            "id": "sig_bio_blight",
            "name": "Viper-Etched",
            "weapon": {"on_hit_debuffs": [{"status": "Poisoned", "chance": 0.20, "duration": 2}]},
            "wearable": {"dr_bonus": {"bio": 12}, "status_res": {"hazard": 15}},
            "warding": {"dr_bonus": {"bio": 12}, "status_res": {"hazard": 15}},
        },
        {
            "id": "sig_bio_plagueleech",
            "name": "Plagueleech",
            "weapon": {"status_duration": 1, "hp_on_kill": 12},
            "wearable": {"counter_thorns": 0.10, "turn_regen_pct": {"hp": 0.02}},
            "warding": {"counter_thorns": 0.10, "turn_regen_pct": {"hp": 0.02}},
        },
    ),
    "holy": (
        {
            "id": "sig_holy_radiance",
            "name": "Dawnbrand",
            "weapon": {"on_hit_debuffs": [{"status": "Exposed", "chance": 0.20, "duration": 2}]},
            "wearable": {"dr_bonus": {"holy": 12}, "turn_regen_pct": {"hp": 0.02}},
            "warding": {"dr_bonus": {"holy": 12}, "turn_regen_pct": {"hp": 0.02}},
        },
        {
            "id": "sig_holy_sanctum",
            "name": "Aegis Sanctum",
            "weapon": {"hp_on_kill": 14, "execute_bonus": 0.08},
            "wearable": {"guard_bonus": 6, "status_res": {"stun": 20}},
            "warding": {"guard_bonus": 6, "status_res": {"stun": 20}},
        },
    ),
    "dark": (
        {
            "id": "sig_dark_eclipse",
            "name": "Umbral Siphon",
            "weapon": {
                "on_hit_debuffs": [{"status": "Weakened", "chance": 0.20, "duration": 2}],
                "lifesteal": 0.04,
            },
            "wearable": {"dr_bonus": {"dark": 12}, "stealth": 6},
            "warding": {"dr_bonus": {"dark": 12}, "stealth": 6},
        },
        {
            "id": "sig_dark_reaper",
            "name": "Reaper's Toll",
            "weapon": {"execute_bonus": 0.20, "first_strike_crit": 15},
            "wearable": {"hp_on_kill": 12, "ambush_bonus": 0.08},
            "warding": {"hp_on_kill": 12, "ambush_bonus": 0.08},
        },
    ),
    "earth": (
        {
            "id": "sig_earth_tremor",
            "name": "Tectonic Weight",
            "weapon": {
                "on_hit_debuffs": [{"status": "Staggered", "chance": 0.20, "duration": 1}],
                "poise_shred": 0.10,
            },
            "wearable": {"dr_bonus": {"earth": 12}, "status_res": {"knockdown": 15}},
            "warding": {"dr_bonus": {"earth": 12}, "status_res": {"knockdown": 15}},
        },
        {
            "id": "sig_earth_ironroot",
            "name": "Ironroot Bulwark",
            "weapon": {"bleed_chance": 0.15, "armor_penetration": 0.08},
            "wearable": {"guard_bonus": 8, "counter_thorns": 0.12},
            "warding": {"guard_bonus": 8, "counter_thorns": 0.12},
        },
    ),
    "water": (
        {
            "id": "sig_water_surge",
            "name": "Tidecaller",
            "weapon": {"on_hit_debuffs": [{"status": "Soaked", "chance": 0.20, "duration": 2}]},
            "wearable": {"dr_bonus": {"water": 12}, "turn_regen_pct": {"mp": 0.02}},
            "warding": {"dr_bonus": {"water": 12}, "turn_regen_pct": {"mp": 0.02}},
        },
        {
            "id": "sig_water_undertow",
            "name": "Undertow",
            "weapon": {"mp_on_kill": 10, "status_duration": 1},
            "wearable": {"riposte_chance": 0.10, "dr_bonus": {"water": 10}},
            "warding": {"riposte_chance": 0.10, "dr_bonus": {"water": 10}},
        },
    ),
    "wind": (
        {
            "id": "sig_wind_squall",
            "name": "Gale-Woven",
            "weapon": {
                "on_hit_debuffs": [{"status": "Disoriented", "chance": 0.20, "duration": 2}],
                "init_mod": 4,
            },
            "wearable": {"dr_bonus": {"wind": 12}, "eva": 4},
            "warding": {"dr_bonus": {"wind": 12}, "eva": 4},
        },
        {
            "id": "sig_wind_slipstream",
            "name": "Slipstream Edge",
            "weapon": {"riposte_chance": 0.15, "first_strike_crit": 12},
            "wearable": {"init_mod": 8, "eva": 6},
            "warding": {"init_mod": 8, "eva": 6},
        },
    ),
    "arcane": (
        {
            "id": "sig_arcane_conduit",
            "name": "Leyline Conduit",
            "weapon": {"spell_mp_discount_extra": 1, "spell_crit_bonus": 5},
            "wearable": {"turn_regen_pct": {"mp": 0.04}},
            "warding": {"turn_regen_pct": {"mp": 0.04}},
        },
        {
            "id": "sig_arcane_echo",
            "name": "Spellweaver's Echo",
            "weapon": {"crit_damage": 0.20, "mp_on_kill": 10},
            "wearable": {"spell_crit_bonus": 5, "turn_regen_pct": {"mp": 0.02}},
            "warding": {"spell_crit_bonus": 5, "turn_regen_pct": {"mp": 0.02}},
        },
    ),
    "psychic": (
        {
            "id": "sig_psychic_mind",
            "name": "Mind-Piercer",
            "weapon": {
                "on_hit_debuffs": [{"status": "Confused", "chance": 0.20, "duration": 2}],
                "armor_penetration": 0.05,
            },
            "wearable": {
                "dr_bonus": {"psychic": 12},
                "status_res": {"confused": 25, "shaken": 25},
            },
            "warding": {
                "dr_bonus": {"psychic": 12},
                "status_res": {"confused": 25, "shaken": 25},
            },
        },
        {
            "id": "sig_psychic_synapse",
            "name": "Synapse Shatter",
            "weapon": {"crit_damage": 0.18, "status_duration": 1},
            "wearable": {
                "mp_on_hit": 10,
                "status_res": {"confused": 20, "shaken": 20},
            },
            "warding": {
                "mp_on_hit": 10,
                "status_res": {"confused": 20, "shaken": 20},
            },
        },
    ),
    "defense": (
        {
            "id": "sig_defense_bastion",
            "name": "Bastion Ward",
            "weapon": {"armor_penetration": 0.05},
            "wearable": {
                "retaliation_ward": {"chance": 0.15, "status": "Staggered", "duration": 1},
                "turn_regen_pct": {"hp": 0.04},
            },
            "warding": {"dr_bonus": {"physical": 8}},
        },
        {
            "id": "sig_defense_riposte",
            "name": "Vanguard Riposte",
            "weapon": {"riposte_chance": 0.15, "poise_shred": 0.10},
            "wearable": {"counter_thorns": 0.15, "guard_bonus": 6},
            "warding": {"guard_bonus": 6, "dr_bonus": {"physical": 6}},
        },
    ),
    "agility": (
        {
            "id": "sig_agility_tempest",
            "name": "Quicksilver Poise",
            "weapon": {"init_mod": 6, "eva": 5, "armor_penetration": 0.05},
            "wearable": {"init_mod": 6, "eva": 5},
            "warding": {"init_mod": 6, "eva": 5},
        },
        {
            "id": "sig_agility_phantom",
            "name": "Phantom Execution",
            "weapon": {"first_strike_crit": 18, "execute_bonus": 0.15},
            "wearable": {"riposte_chance": 0.15, "stealth": 8},
            "warding": {"riposte_chance": 0.15, "stealth": 8},
        },
    ),
}

E3_SIGNATURE_PASSIVES: Dict[str, Dict[str, Any]] = {
    theme: branches[0] for theme, branches in E3_SIGNATURE_PASSIVE_BRANCHES.items()
}

E3_SIGNATURE_PASSIVE_ALIASES: Dict[str, str] = dict(THEME_SYNONYMS)


def get_e3_signature_passive(theme: str | None) -> Dict[str, Any] | None:
    """Lookup an E3 signature passive entry by canonical theme or legacy alias."""
    canon = resolve_theme_key(theme)
    return E3_SIGNATURE_PASSIVES.get(canon) if canon else None


def get_e3_signature_passive_branches(theme: str | None) -> List[Dict[str, Any]]:
    """Return deep copies of the Branch A and Branch B E3 passive definitions for ``theme``."""
    canon = resolve_theme_key(theme)
    branches = E3_SIGNATURE_PASSIVE_BRANCHES.get(canon) if canon else None
    if not branches:
        return []
    return [copy.deepcopy(b) for b in branches]


def build_signature_passive(
    theme: str | None,
    *,
    role: str = "weapon",
    passive_id: str | None = None,
) -> Dict[str, Any] | None:
    """Build a flattened E3 signature passive payload for ``theme``, ``role``, and optional ``passive_id``."""
    canon = resolve_theme_key(theme)
    branches = E3_SIGNATURE_PASSIVE_BRANCHES.get(canon) if canon else None
    if not branches:
        return None
    chosen = branches[0]
    if passive_id:
        pid = str(passive_id).strip()
        for candidate in branches:
            if candidate.get("id") == pid:
                chosen = candidate
                break
    payload = copy.deepcopy(chosen.get(role) or chosen.get("wearable") or {})
    return {
        "id": chosen["id"],
        "name": chosen["name"],
        "theme": canon,
        **payload,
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
# 3. SCENARIO EQUIPMENT VOCABULARY (RANDOM_AFFIX_POOL retired — use CURATED_AFFIX_POOL)
# -----------------------------------------------------------------------------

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

