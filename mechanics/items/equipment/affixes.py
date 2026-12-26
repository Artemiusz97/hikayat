"""Curated role-, slot-, and genre-filtered affix pool and profile folding (Layer 2 — Schema v2).

Replaces unconstrained legacy RANDOM_AFFIX_POOL rolling with strict E0-E3 budgets,
grouped defensive wards, role isolation (melee/ranged/catalyst), zero Fantasy/Steampunk
ballistic/tech bleeding, and cross-system profile folding.
"""
from __future__ import annotations

import copy
from typing import Any, Collection, Mapping, Sequence

from content.scenario_data import (
    is_anomalous_incursions_scenario,
    is_magic_enabled_scenario,
    is_non_combat_scenario,
    resolve_scenario_key,
    resolve_tag_keys,
)
from mechanics.system.elements import (
    CANONICAL_ELEMENTS,
    GROUPED_WARD_CLUSTERS,
    resolve_canonical_element,
)

AFFIX_BUDGET_BY_E_TIER: dict[str, int] = {
    "none": 0,
    "minor": 1,
    "major": 2,
    "mythic": 3,
}

_E_TIER_ORDER: dict[str, int] = {
    "none": 0,
    "minor": 1,
    "major": 2,
    "mythic": 3,
}

_NON_ELEMENTAL_THEMES: frozenset[str] = frozenset({"defense", "agility"})
_MAGIC_GENRES: frozenset[str] = frozenset({
    "fantasy",
    "dark_fantasy",
    "isekai",
    "steampunk",
    "urban_fantasy",
    "anomalous",
})

_WEAPON_SLOTS: frozenset[str] = frozenset({"weapon", "off_hand_weapon"})
_DEFENSIVE_SLOTS: frozenset[str] = frozenset({
    "armor",
    "shield",
    "combat_wearable",
    "head",
    "face",
    "gloves",
    "shoes",
})
_CLOTHING_SLOTS: frozenset[str] = frozenset({"clothing", "outer_top", "inner_top", "bottom"})
_ACCESSORY_SLOTS: frozenset[str] = frozenset({"accessory"})
_UNDERGARMENT_SLOTS: frozenset[str] = frozenset({"undergarment", "bra", "underwear", "lingerie"})

_RATIO_STATS: frozenset[str] = frozenset({
    "atk_pct",
    "matk_pct",
    "armor_penetration",
    "poise_shred",
    "lifesteal",
    "ambush_bonus",
})

_PROFILE_ONLY_AFFIXES: frozenset[str] = frozenset({
    "stealth",
    "thermal_comfort",
    "carry_bonus",
})

_CONVERT_RANGES: dict[str, tuple[int, int]] = {
    "minor": (15, 20),
    "major": (25, 35),
    "mythic": (40, 50),
}

_ALL_WEAPON_ROLES: frozenset[str] = frozenset({"melee", "ranged", "catalyst"})


def _build_convert_entries() -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    for elem in CANONICAL_ELEMENTS:
        key = f"{elem}_convert"
        entries[key] = {
            "key": key,
            "category": "offensive",
            "allowed_slots": _WEAPON_SLOTS,
            "allowed_weapon_roles": _ALL_WEAPON_ROLES,
            "allowed_genres": _MAGIC_GENRES,
            "min_e_tier": "minor",
            "ranges": dict(_CONVERT_RANGES),
            "is_pct": True,
            "themes": (elem,),
            "profile_target": None,
            "element": elem,
        }
    return entries


CURATED_AFFIX_POOL: dict[str, dict[str, Any]] = {
    # --- Offensive (Weapon & Accessory) ---
    "atk_pct": {
        "key": "atk_pct",
        "category": "offensive",
        "allowed_slots": _WEAPON_SLOTS,
        "allowed_weapon_roles": frozenset({"melee", "ranged"}),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (4, 8), "major": (9, 15), "mythic": (16, 25)},
        "is_pct": True,
        "themes": ("defense", "agility"),
        "profile_target": None,
    },
    "matk_pct": {
        "key": "matk_pct",
        "category": "offensive",
        "allowed_slots": _WEAPON_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset({"catalyst"}),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (4, 8), "major": (9, 15), "mythic": (16, 25)},
        "is_pct": True,
        "themes": ("arcane", "holy", "dark", "psychic"),
        "profile_target": None,
    },
    "acc": {
        "key": "acc",
        "category": "offensive",
        "allowed_slots": _WEAPON_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset({"melee", "ranged"}),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (3, 6), "major": (6, 10), "mythic": (10, 16)},
        "is_pct": True,
        "themes": ("agility", "wind"),
        "profile_target": None,
    },
    "macc": {
        "key": "macc",
        "category": "offensive",
        "allowed_slots": _WEAPON_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset({"catalyst"}),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (3, 6), "major": (6, 10), "mythic": (10, 16)},
        "is_pct": True,
        "themes": ("arcane", "holy", "psychic"),
        "profile_target": None,
    },
    "crit": {
        "key": "crit",
        "category": "offensive",
        "allowed_slots": _WEAPON_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": _ALL_WEAPON_ROLES,
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (3, 5), "major": (5, 9), "mythic": (9, 15)},
        "is_pct": True,
        "themes": ("agility", "dark", "fire", "electric"),
        "profile_target": None,
    },
    **_build_convert_entries(),
    # --- Tactical (Weapons & Status Resists) ---
    "armor_penetration": {
        "key": "armor_penetration",
        "category": "tactical",
        "allowed_slots": _WEAPON_SLOTS,
        "allowed_weapon_roles": frozenset({"melee", "ranged"}),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (5, 8), "major": (9, 14), "mythic": (15, 20)},
        "is_pct": True,
        "themes": ("defense", "earth", "psychic"),
        "profile_target": None,
    },
    "poise_shred": {
        "key": "poise_shred",
        "category": "tactical",
        "allowed_slots": _WEAPON_SLOTS,
        "allowed_weapon_roles": frozenset({"melee"}),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (8, 12), "major": (13, 18), "mythic": (19, 25)},
        "is_pct": True,
        "themes": ("earth", "defense"),
        "profile_target": None,
    },
    "lifesteal": {
        "key": "lifesteal",
        "category": "tactical",
        "allowed_slots": _WEAPON_SLOTS,
        "allowed_weapon_roles": frozenset({"melee"}),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (3, 5), "major": (6, 8), "mythic": (9, 12)},
        "is_pct": True,
        "themes": ("dark", "bio"),
        "profile_target": None,
    },
    "ambush_bonus": {
        "key": "ambush_bonus",
        "category": "tactical",
        "allowed_slots": _WEAPON_SLOTS,
        "allowed_weapon_roles": frozenset({"melee", "ranged"}),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (10, 15), "major": (16, 22), "mythic": (23, 30)},
        "is_pct": True,
        "themes": ("agility", "dark"),
        "profile_target": None,
    },
    "elemental_amp": {
        "key": "elemental_amp",
        "category": "tactical",
        "allowed_slots": _WEAPON_SLOTS,
        "allowed_weapon_roles": frozenset({"catalyst"}),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (8, 12), "major": (13, 18), "mythic": (19, 25)},
        "is_pct": True,
        "themes": CANONICAL_ELEMENTS,
        "profile_target": None,
    },
    "init_mod": {
        "key": "init_mod",
        "category": "tactical",
        "allowed_slots": _WEAPON_SLOTS,
        "allowed_weapon_roles": _ALL_WEAPON_ROLES,
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (2, 3), "major": (4, 5), "mythic": (6, 8)},
        "is_pct": False,
        "themes": ("agility", "wind", "electric"),
        "profile_target": None,
    },
    "stun_res": {
        "key": "stun_res",
        "category": "tactical",
        "allowed_slots": _DEFENSIVE_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (10, 15), "major": (16, 25), "mythic": (26, 35)},
        "is_pct": True,
        "themes": ("defense", "electric"),
        "profile_target": None,
    },
    "knockdown_res": {
        "key": "knockdown_res",
        "category": "tactical",
        "allowed_slots": _DEFENSIVE_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (10, 15), "major": (16, 25), "mythic": (26, 35)},
        "is_pct": True,
        "themes": ("defense", "earth"),
        "profile_target": None,
    },
    "hazard_res": {
        "key": "hazard_res",
        "category": "tactical",
        "allowed_slots": _DEFENSIVE_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (10, 15), "major": (16, 25), "mythic": (26, 35)},
        "is_pct": True,
        "themes": ("bio", "defense"),
        "profile_target": None,
    },
    # --- Defensive ---
    "dt_bonus": {
        "key": "dt_bonus",
        "category": "defensive",
        "allowed_slots": _DEFENSIVE_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (2, 4), "major": (5, 8), "mythic": (9, 15)},
        "is_pct": False,
        "themes": ("defense", "earth"),
        "profile_target": None,
    },
    "magic_dt": {
        "key": "magic_dt",
        "category": "defensive",
        "allowed_slots": _DEFENSIVE_SLOTS | _CLOTHING_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (3, 5), "major": (6, 10), "mythic": (11, 18)},
        "is_pct": False,
        "themes": ("arcane", "holy", "psychic"),
        "profile_target": None,
    },
    "eva": {
        "key": "eva",
        "category": "defensive",
        "allowed_slots": _DEFENSIVE_SLOTS | _CLOTHING_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (3, 6), "major": (6, 10), "mythic": (10, 16)},
        "is_pct": True,
        "themes": ("agility", "wind"),
        "profile_target": None,
    },
    "block_chance": {
        "key": "block_chance",
        "category": "defensive",
        "allowed_slots": frozenset({"shield"}),
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (4, 8), "major": (8, 14), "mythic": (14, 20)},
        "is_pct": True,
        "themes": ("defense",),
        "profile_target": None,
    },
    # --- Grouped Wards & Broad Resistances ---
    "thermal_ward": {
        "key": "thermal_ward",
        "category": "ward",
        "allowed_slots": _DEFENSIVE_SLOTS | _CLOTHING_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (10, 16), "major": (17, 25), "mythic": (26, 35)},
        "is_pct": True,
        "themes": GROUPED_WARD_CLUSTERS["thermal_ward"],
        "profile_target": None,
    },
    "storm_ward": {
        "key": "storm_ward",
        "category": "ward",
        "allowed_slots": _DEFENSIVE_SLOTS | _CLOTHING_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (10, 16), "major": (17, 25), "mythic": (26, 35)},
        "is_pct": True,
        "themes": GROUPED_WARD_CLUSTERS["storm_ward"],
        "profile_target": None,
    },
    "hazard_ward": {
        "key": "hazard_ward",
        "category": "ward",
        "allowed_slots": _DEFENSIVE_SLOTS | _CLOTHING_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (10, 16), "major": (17, 25), "mythic": (26, 35)},
        "is_pct": True,
        "themes": GROUPED_WARD_CLUSTERS["hazard_ward"],
        "profile_target": None,
    },
    "astral_ward": {
        "key": "astral_ward",
        "category": "ward",
        "allowed_slots": _DEFENSIVE_SLOTS | _CLOTHING_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (10, 16), "major": (17, 25), "mythic": (26, 35)},
        "is_pct": True,
        "themes": GROUPED_WARD_CLUSTERS["astral_ward"],
        "profile_target": None,
    },
    "physical_res": {
        "key": "physical_res",
        "category": "ward",
        "allowed_slots": _DEFENSIVE_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (6, 10), "major": (11, 18), "mythic": (19, 28)},
        "is_pct": True,
        "themes": ("defense",),
        "profile_target": None,
    },
    "omni_res": {
        "key": "omni_res",
        "category": "ward",
        "allowed_slots": _DEFENSIVE_SLOTS | _CLOTHING_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "major",
        "slot_min_e_tier": {
            "clothing": "mythic",
            "outer_top": "mythic",
            "inner_top": "mythic",
            "bottom": "mythic",
        },
        "ranges": {"minor": (0, 0), "major": (8, 14), "mythic": (15, 25)},
        "is_pct": True,
        "themes": ("arcane", "holy", "psychic"),
        "profile_target": None,
    },
    # --- Vitals & Recovery ---
    "max_hp": {
        "key": "max_hp",
        "category": "vitals",
        "allowed_slots": _DEFENSIVE_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (10, 20), "major": (20, 40), "mythic": (40, 75)},
        "is_pct": False,
        "themes": ("defense", "earth"),
        "profile_target": None,
    },
    "max_mp": {
        "key": "max_mp",
        "category": "vitals",
        "allowed_slots": _WEAPON_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset({"catalyst"}),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (8, 15), "major": (15, 30), "mythic": (30, 60)},
        "is_pct": False,
        "themes": ("arcane", "water", "psychic"),
        "profile_target": None,
    },
    "hp_regen": {
        "key": "hp_regen",
        "category": "vitals",
        "allowed_slots": _DEFENSIVE_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (1, 2), "major": (2, 4), "mythic": (4, 8)},
        "is_pct": False,
        "themes": ("holy", "water"),
        "profile_target": None,
    },
    "mp_regen": {
        "key": "mp_regen",
        "category": "vitals",
        "allowed_slots": _WEAPON_SLOTS | _CLOTHING_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset({"catalyst"}),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (1, 2), "major": (2, 4), "mythic": (4, 7)},
        "is_pct": False,
        "themes": ("arcane", "water", "psychic"),
        "profile_target": None,
    },
    # --- Cross-System Profiles ---
    "stealth": {
        "key": "stealth",
        "category": "cross_system",
        "allowed_slots": _WEAPON_SLOTS | _DEFENSIVE_SLOTS | _CLOTHING_SLOTS,
        "allowed_weapon_roles": frozenset({"ranged"}),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (4, 6), "major": (7, 10), "mythic": (11, 15)},
        "is_pct": False,
        "themes": ("agility", "dark"),
        "profile_target": "stealth_profile",
    },
    "thermal_comfort": {
        "key": "thermal_comfort",
        "category": "cross_system",
        "allowed_slots": _DEFENSIVE_SLOTS | _CLOTHING_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (1, 1), "major": (1, 2), "mythic": (2, 3)},
        "is_pct": False,
        "themes": ("fire", "ice"),
        "profile_target": "thermal_profile",
    },
    "cha": {
        "key": "cha",
        "category": "cross_system",
        "allowed_slots": _CLOTHING_SLOTS | _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (1, 1), "major": (1, 1), "mythic": (1, 1)},
        "is_pct": False,
        "themes": ("holy", "psychic", "arcane"),
        "profile_target": "social_profile",
    },
    "per": {
        "key": "per",
        "category": "cross_system",
        "allowed_slots": _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (1, 1), "major": (1, 1), "mythic": (1, 1)},
        "is_pct": False,
        "themes": ("wind", "psychic", "agility"),
        "profile_target": None,
    },
    "carry_bonus": {
        "key": "carry_bonus",
        "category": "cross_system",
        "allowed_slots": _ACCESSORY_SLOTS,
        "allowed_weapon_roles": frozenset(),
        "allowed_genres": _MAGIC_GENRES,
        "min_e_tier": "minor",
        "ranges": {"minor": (1, 1), "major": (2, 2), "mythic": (3, 4)},
        "is_pct": False,
        "themes": ("earth", "defense", "arcane"),
        "profile_target": "utility_tags",
    },
}


def _normalize_slot_key(slot_key: str) -> str:
    raw = str(slot_key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if raw in ("main_weapon", "weapon"):
        return "weapon"
    if raw in ("off_hand_weapon", "off_hand", "offhand"):
        return "off_hand_weapon"
    if raw.startswith("accessory"):
        return "accessory"
    if raw in _UNDERGARMENT_SLOTS:
        return "undergarment"
    if raw in ("outer_top", "inner_top", "bottom", "clothing"):
        return raw
    if raw in ("armor", "body", "chest"):
        return "armor"
    if raw == "shield":
        return "shield"
    if raw in ("head", "headwear", "helmet"):
        return "head"
    if raw in ("face", "facewear", "eyewear", "mask", "goggles"):
        return "face"
    if raw in ("gloves", "glove", "hands", "gauntlets"):
        return "gloves"
    if raw in ("shoes", "boots", "feet", "footwear"):
        return "shoes"
    if raw == "combat_wearable":
        return "combat_wearable"
    return raw


def _normalize_affix_theme(theme: str | None) -> str | None:
    if not theme:
        return None
    raw = str(theme).strip().lower().replace("-", "_").replace(" ", "_")
    if raw in _NON_ELEMENTAL_THEMES:
        return raw
    canon = resolve_canonical_element(raw)
    if canon in CANONICAL_ELEMENTS:
        return canon
    return raw


def _resolve_affix_genre(scenario: dict[str, Any] | str | None) -> str:
    if scenario is None:
        return "fantasy"
    if not is_magic_enabled_scenario(scenario):
        return "non_magic"
    if is_non_combat_scenario(scenario) and not is_anomalous_incursions_scenario(scenario):
        return "non_combat"
    if is_anomalous_incursions_scenario(scenario):
        return "anomalous"
    if isinstance(scenario, Mapping):
        raw_tags = scenario.get("tags")
        tags = set(resolve_tag_keys(raw_tags)) if raw_tags else set()
        raw_str = str(scenario.get("key") or scenario.get("id") or scenario.get("scenario") or "").strip().lower()
    else:
        raw_str = str(scenario or "fantasy").strip().lower()
        if raw_str.startswith("custom_combinator_"):
            tags = set(resolve_tag_keys(raw_str[len("custom_combinator_"):]))
        else:
            tags = set(resolve_tag_keys(resolve_scenario_key(raw_str)))
    if "steampunk" in tags or "steampunk" in raw_str:
        return "steampunk"
    if "dark_fantasy" in tags or "dark_fantasy" in raw_str:
        return "dark_fantasy"
    if "isekai" in tags or "isekai" in raw_str:
        return "isekai"
    if "urban_fantasy" in tags or "urban_fantasy" in raw_str:
        return "urban_fantasy"
    return "fantasy"


def resolve_weapon_role(meta: Mapping[str, Any]) -> str:
    """Classify a weapon metadata dict as 'melee', 'ranged', or 'catalyst'."""
    traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else {}
    damage_model = str(meta.get("damage_model") or traits.get("damage_model") or "").strip().lower()
    family = str(traits.get("family") or "").strip().lower()
    arch = str(meta.get("archetype") or "").strip().lower()
    raw_modes = meta.get("attack_types") or traits.get("attack_modes") or ()
    modes = {str(m).strip().lower() for m in raw_modes if m}

    if damage_model == "catalyst" or "magic_channel" in modes or family == "catalyst" or arch in ("wand", "staff"):
        return "catalyst"
    if (
        damage_model in ("projectile_flat", "draw_hybrid")
        or "ranged" in modes
        or family in ("bow", "crossbow", "firearm", "energy_weapon", "explosive", "thrown")
    ):
        return "ranged"
    return "melee"


def get_eligible_affixes(
    slot_key: str,
    scenario: dict[str, Any] | str | None,
    *,
    weapon_role: str | None = None,
    e_tier: str = "minor",
    theme: str | None = None,
    exclude_keys: Collection[str] = (),
) -> list[str]:
    """Return all curated affix keys eligible for the given slot, scenario, role, tier, and theme."""
    norm_slot = _normalize_slot_key(slot_key)
    if norm_slot in _UNDERGARMENT_SLOTS:
        return []
    tier_norm = str(e_tier or "none").strip().lower()
    tier_rank = _E_TIER_ORDER.get(tier_norm, 0)
    if tier_rank <= 0:
        return []
    genre = _resolve_affix_genre(scenario)
    if genre not in _MAGIC_GENRES:
        return []

    is_weapon_slot = norm_slot in _WEAPON_SLOTS
    eff_role = str(weapon_role or "melee").strip().lower() if is_weapon_slot else None
    norm_theme = _normalize_affix_theme(theme)
    excluded = {str(k) for k in exclude_keys if k}
    has_existing_convert = any(k.endswith("_convert") for k in excluded)

    eligible: list[str] = []
    for a_key, a_def in CURATED_AFFIX_POOL.items():
        if a_key in excluded:
            continue
        if norm_slot not in a_def["allowed_slots"]:
            continue
        if genre not in a_def["allowed_genres"]:
            continue
        min_tier = a_def.get("slot_min_e_tier", {}).get(norm_slot, a_def["min_e_tier"])
        if tier_rank < _E_TIER_ORDER.get(min_tier, 1):
            continue
        if is_weapon_slot:
            allowed_roles = a_def["allowed_weapon_roles"]
            if allowed_roles and eff_role not in allowed_roles:
                continue
        if a_key.endswith("_convert"):
            if has_existing_convert:
                continue
            if norm_theme is not None and a_key != f"{norm_theme}_convert":
                continue
        eligible.append(a_key)
    return eligible


def roll_curated_affixes(
    *,
    slot_key: str,
    scenario: dict[str, Any] | str | None,
    e_tier: str,
    theme: str,
    weapon_role: str | None = None,
    rng_obj: Any = None,
    count: int | None = None,
    exclude_keys: Collection[str] = (),
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Roll strictly budgeted curated affixes and return `(affix_entries, stat_deltas)`."""
    import random as _random

    _rng = rng_obj if rng_obj is not None else _random
    tier_norm = str(e_tier or "none").strip().lower()
    budget = AFFIX_BUDGET_BY_E_TIER.get(tier_norm, 0) if count is None else max(0, int(count))
    if budget <= 0:
        return ([], {})

    norm_theme = _normalize_affix_theme(theme) or "arcane"
    candidates = get_eligible_affixes(
        slot_key,
        scenario,
        weapon_role=weapon_role,
        e_tier=tier_norm,
        theme=norm_theme,
        exclude_keys=exclude_keys,
    )
    if not candidates:
        return ([], {})

    chosen: list[str] = []
    conv_pref = f"{norm_theme}_convert"
    if conv_pref in candidates:
        chosen.append(conv_pref)
    else:
        themed_pool = [
            k for k in candidates
            if norm_theme in (CURATED_AFFIX_POOL[k].get("themes") or ()) and not k.endswith("_convert")
        ]
        if themed_pool:
            chosen.append(str(_rng.choice(themed_pool)))

    remaining = [k for k in candidates if k not in chosen]
    if any(k.endswith("_convert") for k in chosen):
        remaining = [k for k in remaining if not k.endswith("_convert")]

    while len(chosen) < budget and remaining:
        pick = str(_rng.choice(remaining))
        remaining.remove(pick)
        chosen.append(pick)
        if pick.endswith("_convert"):
            remaining = [k for k in remaining if not k.endswith("_convert")]

    affix_entries: list[dict[str, Any]] = []
    stat_deltas: dict[str, Any] = {}

    for a_key in chosen:
        a_def = CURATED_AFFIX_POOL[a_key]
        lo, hi = a_def["ranges"].get(tier_norm, (0, 0))
        if hi <= 0:
            continue
        rolled_int = int(_rng.randint(lo, hi))
        is_pct = bool(a_def["is_pct"])

        if a_key.endswith("_convert"):
            elem = str(a_def.get("element") or a_key[:-len("_convert")])
            ratio_val = min(0.50, round(rolled_int / 100.0, 2))
            entry: dict[str, Any] = {
                "key": a_key,
                "value": ratio_val,
                "tier": tier_norm,
                "is_pct": True,
                "element": elem,
            }
            affix_entries.append(entry)
            stat_deltas[a_key] = ratio_val
        elif a_key == "elemental_amp":
            amp_elem = norm_theme if norm_theme in CANONICAL_ELEMENTS else "arcane"
            ratio_val = min(0.60, round(rolled_int / 100.0, 2))
            affix_entries.append({
                "key": a_key,
                "value": ratio_val,
                "tier": tier_norm,
                "is_pct": True,
                "element": amp_elem,
            })
            amp_map = stat_deltas.setdefault("elemental_amp", {})
            amp_map[amp_elem] = round(float(amp_map.get(amp_elem, 0.0)) + ratio_val, 2)
        elif a_key in _RATIO_STATS:
            ratio_val = round(rolled_int / 100.0, 2)
            if a_key == "lifesteal":
                ratio_val = min(0.12, ratio_val)
            elif a_key == "poise_shred":
                ratio_val = min(0.60, ratio_val)
            elif a_key == "ambush_bonus":
                ratio_val = min(0.50, ratio_val)
            affix_entries.append({
                "key": a_key,
                "value": ratio_val,
                "tier": tier_norm,
                "is_pct": is_pct,
            })
            stat_deltas[a_key] = round(float(stat_deltas.get(a_key, 0.0)) + ratio_val, 2)
        elif a_key in ("cha", "per"):
            clamped_stat = max(-1, min(1, int(rolled_int)))
            affix_entries.append({
                "key": a_key,
                "value": clamped_stat,
                "tier": tier_norm,
                "is_pct": False,
            })
            stat_deltas[a_key] = max(-1, min(1, int(stat_deltas.get(a_key, 0)) + clamped_stat))
        else:
            affix_entries.append({
                "key": a_key,
                "value": rolled_int,
                "tier": tier_norm,
                "is_pct": is_pct,
            })
            stat_deltas[a_key] = int(stat_deltas.get(a_key, 0)) + rolled_int

    return (affix_entries, stat_deltas)


def apply_affix_stat_deltas(
    meta: dict[str, Any],
    stat_deltas: Mapping[str, Any],
    *,
    damage_model: str = "melee_mult",
    base_dmg_key: str = "physical",
) -> None:
    """Apply rolled `stat_deltas` onto `meta['stat_modifiers']` and synchronized weapon fields."""
    if not stat_deltas:
        return
    stat_mods: dict[str, Any] = meta.setdefault("stat_modifiers", {})
    for k, val in stat_deltas.items():
        if k in _PROFILE_ONLY_AFFIXES:
            continue
        if k.endswith("_convert"):
            for existing_k in [ek for ek in stat_mods if ek.endswith("_convert")]:
                stat_mods.pop(existing_k, None)
            conv_pct = min(0.50, round(float(val), 2))
            elem = k[:-len("_convert")]
            stat_mods[k] = conv_pct
            meta["elem_convert_type"] = elem
            meta["elem_convert_pct"] = conv_pct
            meta["element"] = elem
            if damage_model == "catalyst" or base_dmg_key == elem:
                meta["damage_types"] = {elem: 1.0}
            else:
                meta["damage_types"] = {base_dmg_key: round(1.0 - conv_pct, 2), elem: conv_pct}
            for prof in (meta.get("attack_profiles") or {}).values():
                if isinstance(prof, dict) and prof.get("damage_model") != "melee_mult":
                    prof["damage_type"] = elem
        elif k == "elemental_amp" and isinstance(val, Mapping):
            existing_amp = stat_mods.get("elemental_amp")
            amp_dict = copy.deepcopy(dict(existing_amp)) if isinstance(existing_amp, Mapping) else {}
            for amp_el, amp_v in val.items():
                amp_key = str(amp_el or "").strip().lower()
                if amp_key:
                    amp_dict[amp_key] = min(0.60, round(float(amp_dict.get(amp_key, 0.0)) + float(amp_v), 2))
            stat_mods["elemental_amp"] = amp_dict
        elif k == "armor_penetration":
            new_ap = min(0.75, round(float(meta.get("armor_penetration", 0.0) or 0.0) + float(val), 2))
            meta["armor_penetration"] = new_ap
            stat_mods["armor_penetration"] = new_ap
        elif k == "init_mod":
            new_init = int(meta.get("init_mod", 0) or 0) + int(val)
            meta["init_mod"] = new_init
            stat_mods["init_mod"] = new_init
        elif k in ("atk_pct", "matk_pct", "poise_shred", "lifesteal", "ambush_bonus"):
            new_f = round(float(stat_mods.get(k, 0.0) or 0.0) + float(val), 2)
            if k == "lifesteal":
                new_f = min(0.12, new_f)
            elif k == "poise_shred":
                new_f = min(0.60, new_f)
            elif k == "ambush_bonus":
                new_f = min(0.50, new_f)
            stat_mods[k] = new_f
        elif k in ("cha", "per"):
            stat_mods[k] = max(-1, min(1, int(stat_mods.get(k, 0) or 0) + int(val)))
        else:
            stat_mods[k] = int(stat_mods.get(k, 0) or 0) + int(val)


def fold_affix_profiles(meta: dict[str, Any], affixes: Sequence[Mapping[str, Any]]) -> None:
    """Fold cross-system affixes into stealth, thermal, social profiles, and utility_tags."""
    for entry in affixes or ():
        if not isinstance(entry, Mapping):
            continue
        key = str(entry.get("key") or "").strip().lower()
        raw_val = entry.get("value", 0)
        try:
            val = int(round(float(raw_val or 0)))
        except (TypeError, ValueError):
            continue
        if val <= 0:
            continue

        if key == "stealth":
            sp = meta.setdefault("stealth_profile", {"noise": 0, "concealment": 0})
            if isinstance(sp, dict):
                noise_cut = max(1, int(round(val / 2)))
                sp["noise"] = max(0, int(sp.get("noise", 0) or 0) - noise_cut)
                sp["concealment"] = int(sp.get("concealment", 0) or 0) + val
        elif key == "thermal_comfort":
            tp = meta.setdefault(
                "thermal_profile",
                {"insulation": 0, "breathability": 0, "waterproof": False, "hazard_seal": False},
            )
            if isinstance(tp, dict):
                tp["insulation"] = int(tp.get("insulation", 0) or 0) + val
                tp["breathability"] = int(tp.get("breathability", 0) or 0) + val
        elif key == "cha":
            stat_mods = meta.setdefault("stat_modifiers", {})
            if isinstance(stat_mods, dict):
                stat_mods["cha"] = max(-1, min(1, max(int(stat_mods.get("cha", 0) or 0), val)))
            soc = meta.setdefault(
                "social_profile",
                {"style": "casual", "visibility": "concealable", "impression_bonus": 0},
            )
            if isinstance(soc, dict):
                soc["impression_bonus"] = int(soc.get("impression_bonus", 0) or 0) + max(1, val)
        elif key == "carry_bonus":
            tags = meta.setdefault("utility_tags", [])
            if isinstance(tags, list):
                existing_idx: int | None = None
                existing_val = 0
                for idx, tag in enumerate(tags):
                    tag_s = str(tag or "")
                    if tag_s.startswith("carry_bonus:"):
                        existing_idx = idx
                        try:
                            existing_val = int(tag_s.split(":", 1)[1].strip())
                        except (TypeError, ValueError):
                            existing_val = 0
                        break
                updated_tag = f"carry_bonus:{existing_val + val}"
                if existing_idx is not None:
                    tags[existing_idx] = updated_tag
                else:
                    tags.append(updated_tag)


__all__ = [
    "AFFIX_BUDGET_BY_E_TIER",
    "CURATED_AFFIX_POOL",
    "apply_affix_stat_deltas",
    "fold_affix_profiles",
    "get_eligible_affixes",
    "resolve_weapon_role",
    "roll_curated_affixes",
]
