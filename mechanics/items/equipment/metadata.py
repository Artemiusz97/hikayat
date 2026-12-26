from __future__ import annotations
"""
Equipment metadata parsing, 2H detection, tier rolling, and JSON effect serialization.
"""
import json
import random
from typing import Dict, Any, Tuple

from content.scenario_data import is_magic_enabled_scenario
from mechanics.items.envelope import extract_item_envelope, normalize_legacy_item_metadata
from .tables import *


def canonicalize_quality_tier(raw: Any) -> str:
    """Canonicalizes legacy or display quality strings to Q1..Q4 ('crude'..'masterwork')."""
    if raw is None:
        return "standard"
    key = str(raw).strip().lower().replace(" ", "_").replace("-", "_")
    return QUALITY_TIER_ALIASES.get(key, "standard")


def canonicalize_enchantment_tier(raw: Any) -> str:
    """Canonicalizes legacy or display enchantment strings to E0..E3 ('none'..'mythic')."""
    if raw is None:
        return "none"
    key = str(raw).strip().lower().replace(" ", "_").replace("-", "_")
    return ENCHANTMENT_TIER_ALIASES.get(key, "none")


def roll_tier() -> int:
    """Rolls an item tier according to weighted chances (3: 70%, 2: 25%, 1: 5%)."""
    r = random.random()
    if r < TIER_WEIGHTS[1]:
        return 1
    elif r < TIER_WEIGHTS[1] + TIER_WEIGHTS[2]:
        return 2
    return 3


def roll_quality_tier(level: int = 1, rng: Any = None) -> str:
    """Rolls a canonical Q1..Q4 quality tier with level-paced weights (Spec §8.1)."""
    try:
        lvl = int(level or 1)
    except (TypeError, ValueError):
        lvl = 1
    if lvl >= 7:
        weights = (0.05, 0.35, 0.38, 0.22)
    elif lvl >= 4:
        weights = (0.12, 0.50, 0.28, 0.10)
    else:
        weights = (0.30, 0.55, 0.13, 0.02)

    rand_fn = rng.random if rng is not None else random.random
    r = rand_fn()
    cumulative = 0.0
    for tier_key, w in zip(QUALITY_TIERS, weights):
        cumulative += w
        if r < cumulative:
            return tier_key
    return QUALITY_TIERS[-1]


def roll_enchantment_tier(
    level: int = 1,
    scenario: dict | str | None = "fantasy",
    rng: Any = None,
) -> str:
    """Rolls a canonical E0..E3 enchantment tier, strictly gated by magic-enabled scenarios."""
    if not is_magic_enabled_scenario(scenario):
        return "none"
    try:
        lvl = int(level or 1)
    except (TypeError, ValueError):
        lvl = 1
    if lvl >= 7:
        weights = (0.35, 0.28, 0.24, 0.13)
    elif lvl >= 4:
        weights = (0.55, 0.25, 0.15, 0.05)
    else:
        weights = (0.75, 0.18, 0.06, 0.01)

    rand_fn = rng.random if rng is not None else random.random
    r = rand_fn()
    cumulative = 0.0
    for tier_key, w in zip(ENCHANTMENT_TIERS, weights):
        cumulative += w
        if r < cumulative:
            return tier_key
    return ENCHANTMENT_TIERS[-1]


def parse_dual_axis_tiers(
    item_or_meta: Dict[str, Any],
    *,
    scenario: dict | str | None = None,
) -> Tuple[str, str, int]:
    """
    Extracts canonical (quality_tier, enchantment_tier, legacy_tier) from an item or metadata dict.
    Backwards compatible: if dual-axis tiers are missing, deterministically derives them from legacy 'tier'.
    """
    if not item_or_meta or not isinstance(item_or_meta, dict):
        return ("standard", "none", 3)

    meta = item_or_meta.get("metadata") if isinstance(item_or_meta.get("metadata"), dict) else item_or_meta
    q_tier = meta.get("quality_tier")
    e_tier = meta.get("enchantment_tier")
    raw_tier = meta.get("tier")

    try:
        legacy_tier = int(raw_tier) if raw_tier is not None else 3
        if legacy_tier not in (1, 2, 3):
            legacy_tier = 3
    except (TypeError, ValueError):
        legacy_tier = 3

    if not q_tier or not e_tier:
        def_q, def_e = LEGACY_TIER_TO_DUAL_AXIS.get(legacy_tier, ("standard", "none"))
        q_tier = q_tier or def_q
        e_tier = e_tier or def_e

    q_str = canonicalize_quality_tier(q_tier)
    e_str = canonicalize_enchantment_tier(e_tier)
    if scenario is not None and not is_magic_enabled_scenario(scenario):
        e_str = "none"
    derived_legacy = derive_legacy_tier(q_str, e_str)
    return (q_str, e_str, derived_legacy)


def normalize_dual_tier_metadata(
    metadata: Dict[str, Any],
    *,
    scenario: dict | str | None = None,
) -> Dict[str, Any]:
    """Ensures metadata has synchronized canonical quality_tier, enchantment_tier, and legacy tier."""
    if not isinstance(metadata, dict):
        return {}
    q_t, e_t, l_t = parse_dual_axis_tiers(metadata, scenario=scenario)
    metadata["quality_tier"] = q_t
    metadata["enchantment_tier"] = e_t
    metadata["tier"] = l_t
    if scenario is not None:
        item_cat = str(metadata.get("item_type") or "gear").strip().lower()
        q_name = get_tier_display_label(q_t, axis="quality", scenario=scenario, item_category=item_cat)
        e_name = get_tier_display_label(e_t, axis="enchantment", scenario=scenario)
    else:
        q_name = QUALITY_NAMES.get(q_t, "Standard")
        e_name = ENCHANTMENT_NAMES.get(e_t, "Mundane")
    metadata["quality_name"] = q_name
    metadata["enchantment_name"] = e_name
    metadata["tier_name"] = f"{q_name} ({e_name})" if e_t != "none" else q_name
    return metadata



def is_two_handed(item: Any) -> bool:
    """Checks if an item, archetype, or item name represents a 2-handed weapon."""
    if not item:
        return False
    if isinstance(item, dict):
        # Check explicit metadata
        meta = parse_equipment_metadata(item)
        if meta.get("handedness") == "2H":
            return True
        if meta.get("handedness") in ("1H", "Versatile"):
            return False
        name_str = item.get("name", "").lower()
        arch = meta.get("archetype", "").lower()
    elif isinstance(item, str):
        name_str = item.lower()
        arch = name_str
    else:
        return False

    if any(k in name_str for k in ("breaching maul", "breaching sledgehammer")):
        return False

    from localization import TWO_HANDED_ARCHETYPES, TWO_HANDED_KEYWORDS

    if any(k in arch for k in TWO_HANDED_ARCHETYPES):
        return True
    if any(k in name_str for k in TWO_HANDED_KEYWORDS):
        return True
    return False


def build_equipment_effect_str(metadata: Dict[str, Any]) -> str:
    """Serializes structured equipment metadata into a JSON string for SQLite storage."""
    return f"[GEAR_JSON]{json.dumps(metadata)}"


def parse_equipment_metadata(item: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extracts structured gear metadata from an item dictionary, parsing JSON from
    the 'effect' string or falling back to intelligent archetype heuristics.
    Ensures dual-axis tiers (quality_tier, enchantment_tier) and legacy tier aggregate
    are always normalized and populated.
    """
    if not item or not isinstance(item, dict):
        return {}

    parsed = extract_item_envelope(
        item,
        prefixes=("[ITEM_JSON]", "[GEAR_JSON]", "[SPELLBOOK_JSON]"),
        normalize=False,
    )
    if parsed:
        return normalize_dual_tier_metadata(normalize_legacy_item_metadata(parsed, item))

    if "base_dt" in item or "multiplier" in item or "damage_mult" in item or "type_dt" in item:
        return normalize_dual_tier_metadata(normalize_legacy_item_metadata(dict(item), item))

    # Minimal default for unknown un-encoded items
    default_meta = {
        "name": item.get("name", "Unknown Item"),
        "item_type": item.get("item_type", "Item"),
        "archetype": "unknown",
        "tier": 3,
        "quality_tier": "standard",
        "enchantment_tier": "none",
        "base_dt": 0,
        "multiplier": 1.0,
        "stat_modifiers": {}
    }
    return normalize_dual_tier_metadata(default_meta)


