"""Trait-driven equipment synthesizer (Layer 2 — Schema v2).

Derives deterministic weapon stats, damage models, stealth/thermal/social profiles,
and reserved Phase-2 `components` override hooks from structural physical traits.
"""
from __future__ import annotations

import copy
import random
from typing import Any, Dict, List, Mapping, Optional, Tuple

from content.scenario_data import (
    is_anomalous_incursions_scenario,
    is_magic_enabled_scenario,
    is_non_combat_scenario,
)
from mechanics.items.anomalous_gear import (
    ANOMALOUS_ELEMENTS,
    apply_anomalous_gear_enrichment,
)
from mechanics.items.equipment.metadata import (
    canonicalize_enchantment_tier,
    canonicalize_quality_tier,
    normalize_dual_tier_metadata,
)
from mechanics.items.equipment.tables import (
    E3_SIGNATURE_PASSIVES,
    QUALITY_AFFINITY_BONUS,
    QUALITY_STAT_MULTIPLIERS,
    RANDOM_AFFIX_POOL,
    SLOT_ALLOWED_AFFIXES,
)
from mechanics.items.tags import derive_weapon_tags, make_narrative_metadata

# -----------------------------------------------------------------------------
# 1. Trait-Derived Weapon Matrices (Spec §5.2 & §5.3)
# -----------------------------------------------------------------------------

MELEE_MASS_HANDEDNESS_MATRIX: Dict[str, Dict[str, Dict[str, Any]]] = {
    "light": {
        "1H": {
            "multiplier": 0.85, "init_mod": 6, "eva": 4,
            "crit_bonus": 8, "armor_penetration": 0.05, "noise": 2,
        },
        "Versatile": {
            "multiplier": 0.95, "init_mod": 4, "eva": 2,
            "crit_bonus": 6, "armor_penetration": 0.05, "noise": 4,
        },
        "2H": {
            "multiplier": 1.15, "init_mod": 2, "eva": 0,
            "crit_bonus": 4, "armor_penetration": 0.10, "noise": 6,
        },
    },
    "medium": {
        "1H": {
            "multiplier": 1.05, "init_mod": 0, "eva": 0,
            "crit_bonus": 4, "armor_penetration": 0.08, "noise": 6,
        },
        "Versatile": {
            "multiplier": 1.15, "init_mod": 0, "eva": 0,
            "crit_bonus": 4, "armor_penetration": 0.10, "noise": 8,
        },
        "2H": {
            "multiplier": 1.38, "init_mod": -2, "eva": -2,
            "crit_bonus": 4, "armor_penetration": 0.15, "noise": 10,
        },
    },
    "heavy": {
        "1H": {
            "multiplier": 1.20, "init_mod": -4, "eva": -2,
            "crit_bonus": 2, "armor_penetration": 0.15, "noise": 10,
        },
        "Versatile": {
            "multiplier": 1.32, "init_mod": -4, "eva": -2,
            "crit_bonus": 2, "armor_penetration": 0.18, "noise": 12,
        },
        "2H": {
            "multiplier": 1.70, "init_mod": -8, "eva": -4,
            "crit_bonus": 0, "armor_penetration": 0.25, "noise": 14,
        },
    },
}

PROFILE_MODIFIERS: Dict[str, Dict[str, Any]] = {
    "thrust": {"acc": 4, "crit_bonus": 4, "armor_penetration": 0.05, "mult_delta": 0.0, "init_mod": 0, "stagger_bias": False},
    "slash": {"acc": 2, "crit_bonus": 2, "armor_penetration": 0.0, "mult_delta": 0.0, "init_mod": 0, "stagger_bias": False},
    "hack": {"acc": -2, "crit_bonus": 0, "armor_penetration": 0.07, "mult_delta": 0.08, "init_mod": 0, "stagger_bias": False},
    "blunt": {"acc": 0, "crit_bonus": -2, "armor_penetration": 0.15, "mult_delta": 0.0, "init_mod": 0, "stagger_bias": True},
    "reach": {"acc": 2, "crit_bonus": 0, "armor_penetration": 0.0, "mult_delta": 0.0, "init_mod": -2, "stagger_bias": False},
}

PROJECTILE_BASE_PROFILES: Dict[str, Dict[str, Any]] = {
    "pistol_round": {
        "flat_base": 38, "damage_type": "ballistic", "armor_penetration": 0.15,
        "noise": 40, "suppressed_noise": 12, "acc": 6, "concealable": True,
    },
    "scatter_shot": {
        "flat_base": 48, "damage_type": "ballistic", "armor_penetration": 0.10,
        "noise": 52, "acc": -2, "concealable": False,
    },
    "bolt": {
        "flat_base": 44, "damage_type": "physical", "armor_penetration": 0.25,
        "noise": 10, "acc": 8, "concealable": False,
    },
    "energy_cell": {
        "flat_base": 52, "damage_type": "energy", "armor_penetration": 0.20,
        "noise": 26, "acc": 6, "concealable": False,
    },
    "rifle_round": {
        "flat_base": 56, "damage_type": "ballistic", "armor_penetration": 0.25,
        "noise": 55, "acc": 8, "concealable": False,
    },
    "high_caliber_round": {
        "flat_base": 72, "damage_type": "ballistic", "armor_penetration": 0.35,
        "noise": 65, "acc": 6, "concealable": False,
    },
    "explosive_ordnance": {
        "flat_base": 76, "damage_type": "explosive", "armor_penetration": 0.30,
        "noise": 70, "acc": 0, "concealable": False,
    },
    "arrow": {
        "flat_base": 20, "damage_type": "physical", "armor_penetration": 0.10,
        "noise": 6, "acc": 10, "concealable": False,
    },
    "thrown": {
        "flat_base": 16, "damage_type": "physical", "armor_penetration": 0.05,
        "noise": 2, "acc": 10, "concealable": True,
    },
}

WEAPON_ARCHETYPE_ALIASES: Dict[str, str] = {
    "sword": "arming_sword",
}

WEAPON_TRAIT_SPECS: Dict[str, Dict[str, Any]] = {
    "dagger": {
        "family": "blade", "engagement": "melee", "handedness": "1H", "mass": "light",
        "finesse": True, "attack_modes": ["thrust", "slash"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": True, "material": "steel",
    },
    "rapier": {
        "family": "blade", "engagement": "melee", "handedness": "1H", "mass": "light",
        "finesse": True, "attack_modes": ["thrust"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "steel",
    },
    "fist_weapon": {
        "family": "fist", "engagement": "melee", "handedness": "1H", "mass": "light",
        "finesse": True, "attack_modes": ["blunt", "slash"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": True, "material": "steel",
    },
    "whip": {
        "family": "whip", "engagement": "reach", "handedness": "1H", "mass": "light",
        "finesse": True, "attack_modes": ["slash"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": True, "material": "leather",
    },
    "throwing": {
        "family": "thrown", "engagement": "ranged", "handedness": "1H", "mass": "light",
        "finesse": True, "attack_modes": ["ranged"], "damage_model": "draw_hybrid",
        "projectile_type": "thrown", "damage_type": "physical", "concealable": True,
        "material": "steel", "init_mod": 6, "eva": 4, "crit_bonus": 8,
    },
    "shortsword": {
        "family": "blade", "engagement": "melee", "handedness": "1H", "mass": "medium",
        "finesse": False, "attack_modes": ["slash", "thrust"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "steel",
    },
    "arming_sword": {
        "family": "blade", "engagement": "melee", "handedness": "1H", "mass": "medium",
        "finesse": False, "attack_modes": ["slash", "thrust"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "steel",
    },
    "warhammer": {
        "family": "blunt", "engagement": "melee", "handedness": "Versatile", "mass": "medium",
        "finesse": False, "attack_modes": ["blunt", "thrust"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "steel",
    },
    "mace": {
        "family": "blunt", "engagement": "melee", "handedness": "1H", "mass": "medium",
        "finesse": False, "attack_modes": ["blunt"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "steel",
    },
    "axe": {
        "family": "axe", "engagement": "melee", "handedness": "1H", "mass": "medium",
        "finesse": False, "attack_modes": ["hack", "slash"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "steel",
    },
    "cleaver": {
        "family": "axe", "engagement": "melee", "handedness": "1H", "mass": "medium",
        "finesse": False, "attack_modes": ["hack", "slash"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "steel",
    },
    "baton": {
        "family": "blunt", "engagement": "melee", "handedness": "1H", "mass": "light",
        "finesse": False, "attack_modes": ["blunt"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": True, "material": "alloy",
    },
    "bastard_sword": {
        "family": "blade", "engagement": "melee", "handedness": "Versatile", "mass": "medium",
        "finesse": False, "attack_modes": ["slash", "thrust"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "steel",
    },
    "katana": {
        "family": "blade", "engagement": "melee", "handedness": "Versatile", "mass": "medium",
        "finesse": True, "attack_modes": ["slash", "thrust"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "folded_steel",
    },
    "spear": {
        "family": "polearm", "engagement": "reach", "handedness": "Versatile", "mass": "medium",
        "finesse": False, "attack_modes": ["thrust"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "ash_steel",
    },
    "longsword": {
        "family": "blade", "engagement": "melee", "handedness": "2H", "mass": "medium",
        "finesse": False, "attack_modes": ["slash", "thrust"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "steel",
    },
    "bat": {
        "family": "blunt", "engagement": "melee", "handedness": "2H", "mass": "medium",
        "finesse": False, "attack_modes": ["blunt"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "hardwood",
    },
    "greatsword": {
        "family": "blade", "engagement": "melee", "handedness": "2H", "mass": "heavy",
        "finesse": False, "attack_modes": ["slash", "hack"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "steel",
    },
    "polearm": {
        "family": "polearm", "engagement": "reach", "handedness": "2H", "mass": "heavy",
        "finesse": False, "attack_modes": ["hack", "thrust"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "ash_steel",
    },
    "pollaxe": {
        "family": "polearm", "engagement": "reach", "handedness": "2H", "mass": "heavy",
        "finesse": False, "attack_modes": ["hack", "blunt", "thrust"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": False, "material": "ash_steel",
    },
    "bow": {
        "family": "bow", "engagement": "ranged", "handedness": "2H", "mass": "medium",
        "finesse": False, "attack_modes": ["ranged"], "damage_model": "draw_hybrid",
        "projectile_type": "arrow", "damage_type": "physical", "concealable": False,
        "material": "yew_wood", "init_mod": -2, "eva": 0, "crit_bonus": 4,
    },
    "crossbow": {
        "family": "crossbow", "engagement": "ranged", "handedness": "2H", "mass": "heavy",
        "finesse": False, "attack_modes": ["ranged"], "damage_model": "projectile_flat",
        "projectile_type": "bolt", "damage_type": "physical", "concealable": False,
        "material": "steel_wood", "init_mod": -6, "eva": -2, "crit_bonus": 4,
    },
    "pistol": {
        "family": "firearm", "engagement": "ranged", "handedness": "Versatile", "mass": "light",
        "finesse": False, "attack_modes": ["ranged"], "damage_model": "projectile_flat",
        "projectile_type": "pistol_round", "damage_type": "ballistic", "concealable": True,
        "material": "polymer_steel", "init_mod": 0, "eva": 2, "crit_bonus": 6,
    },
    "revolver": {
        "family": "firearm", "engagement": "ranged", "handedness": "Versatile", "mass": "light",
        "finesse": False, "attack_modes": ["ranged"], "damage_model": "projectile_flat",
        "projectile_type": "pistol_round", "projectile_pattern_mod": 4,
        "damage_type": "ballistic", "concealable": True, "material": "blued_steel",
        "init_mod": 0, "eva": 2, "crit_bonus": 6,
    },
    "submachinegun": {
        "family": "firearm", "engagement": "ranged", "handedness": "Versatile", "mass": "light",
        "finesse": False, "attack_modes": ["ranged", "aoe"], "damage_model": "projectile_flat",
        "projectile_type": "pistol_round", "damage_type": "ballistic", "concealable": True,
        "material": "polymer_steel", "init_mod": 2, "eva": 2, "crit_bonus": 2, "acc_mod": -4,
    },
    "musket": {
        "family": "firearm", "engagement": "ranged", "handedness": "2H", "mass": "medium",
        "finesse": False, "attack_modes": ["ranged", "thrust", "blunt"], "damage_model": "projectile_flat",
        "projectile_type": "rifle_round", "damage_type": "ballistic", "concealable": False,
        "material": "walnut_steel", "init_mod": -6, "eva": -2, "crit_bonus": 4,
        "special_traits": ["bayonet_equipped", "hybrid_melee_ranged"],
    },
    "rifle": {
        "family": "firearm", "engagement": "ranged", "handedness": "2H", "mass": "heavy",
        "finesse": False, "attack_modes": ["ranged"], "damage_model": "projectile_flat",
        "projectile_type": "rifle_round", "damage_type": "ballistic", "concealable": False,
        "material": "composite_steel", "init_mod": -8, "eva": -2, "crit_bonus": 6,
    },
    "shotgun": {
        "family": "firearm", "engagement": "ranged", "handedness": "2H", "mass": "heavy",
        "finesse": False, "attack_modes": ["ranged", "blunt"], "damage_model": "projectile_flat",
        "projectile_type": "scatter_shot", "damage_type": "ballistic", "concealable": False,
        "material": "blued_steel", "init_mod": -8, "eva": -4, "crit_bonus": 0,
    },
    "machinegun": {
        "family": "firearm", "engagement": "ranged", "handedness": "2H", "mass": "heavy",
        "finesse": False, "attack_modes": ["ranged", "aoe"], "damage_model": "projectile_flat",
        "projectile_type": "high_caliber_round", "damage_type": "ballistic", "concealable": False,
        "material": "stamped_steel", "init_mod": -8, "eva": -6, "crit_bonus": -2,
    },
    "railgun": {
        "family": "energy_weapon", "engagement": "ranged", "handedness": "2H", "mass": "heavy",
        "finesse": False, "attack_modes": ["ranged"], "damage_model": "projectile_flat",
        "projectile_type": "high_caliber_round", "damage_type": "energy", "concealable": False,
        "material": "alloy_composite", "init_mod": -8, "eva": -6, "crit_bonus": 10,
    },
    "flamethrower": {
        "family": "energy_weapon", "engagement": "ranged", "handedness": "2H", "mass": "heavy",
        "finesse": False, "attack_modes": ["aoe"], "damage_model": "projectile_flat",
        "projectile_type": "energy_cell", "damage_type": "fire", "concealable": False,
        "material": "alloy_steel", "init_mod": -8, "eva": -4, "crit_bonus": -4,
    },
    "explosive": {
        "family": "explosive", "engagement": "ranged", "handedness": "2H", "mass": "heavy",
        "finesse": False, "attack_modes": ["explosive", "aoe"], "damage_model": "projectile_flat",
        "projectile_type": "explosive_ordnance", "damage_type": "explosive", "concealable": False,
        "material": "casing_alloy", "init_mod": -8, "eva": -6, "crit_bonus": -4,
    },
    "wand": {
        "family": "catalyst", "engagement": "ranged", "handedness": "1H", "mass": "light",
        "finesse": False, "attack_modes": ["magic_channel"], "damage_model": "catalyst",
        "damage_type": "magical", "concealable": True, "material": "yew_wood",
        "catalyst_mult": 1.05, "macc": 6, "eva": 2, "crit_bonus": 2, "init_mod": 2,
    },
    "staff": {
        "family": "catalyst", "engagement": "reach", "handedness": "2H", "mass": "medium",
        "finesse": False, "attack_modes": ["magic_channel", "blunt"], "damage_model": "catalyst",
        "damage_type": "magical", "concealable": False, "material": "oak_wood",
        "catalyst_mult": 1.18, "macc": 8, "eva": 0, "crit_bonus": 4, "init_mod": 2,
        "armor_penetration": 0.05,
    },
    "improvised": {
        "family": "blunt", "engagement": "melee", "handedness": "1H", "mass": "light",
        "finesse": False, "attack_modes": ["blunt"], "damage_model": "melee_mult",
        "damage_type": "physical", "concealable": True, "material": "salvage",
    },
}

_NON_COMBAT_PROP_SPECS: Dict[str, Dict[str, Any]] = {
    "fountain_pen": {"handedness": "1H", "mass": "light", "attack_modes": ["utility"], "material": "lacquer", "utility_tags": ["study_focus"]},
    "mechanical_pencil": {"handedness": "1H", "mass": "light", "attack_modes": ["utility"], "material": "resin", "utility_tags": ["study_focus"]},
    "wooden_ruler": {"handedness": "1H", "mass": "light", "attack_modes": ["utility"], "material": "wood", "utility_tags": []},
    "umbrella": {"handedness": "1H", "mass": "light", "attack_modes": ["utility"], "material": "vinyl", "utility_tags": []},
    "tennis_racket": {"handedness": "1H", "mass": "light", "attack_modes": ["sports"], "material": "graphite", "utility_tags": ["hobby_resonance:sports"]},
    "smart_stylus": {"handedness": "1H", "mass": "light", "attack_modes": ["tech"], "material": "aluminum", "utility_tags": ["study_focus"]},
    "acoustic_guitar": {"handedness": "2H", "mass": "medium", "attack_modes": ["music"], "material": "spruce", "utility_tags": ["hobby_resonance:music"]},
    "lacrosse_stick": {"handedness": "2H", "mass": "medium", "attack_modes": ["sports"], "material": "alloy", "utility_tags": ["hobby_resonance:sports"]},
    "camera": {"handedness": "1H", "mass": "light", "attack_modes": ["tech"], "material": "composite", "utility_tags": ["hobby_resonance:photography"]},
    "sketchbook": {"handedness": "1H", "mass": "light", "attack_modes": ["art"], "material": "paper", "utility_tags": ["study_focus", "hobby_resonance:art"]},
}

_THEME_ALIASES: Dict[str, str] = {
    "electric": "shock",
    "lightning": "shock",
    "bio": "poison",
    "frost": "ice",
    "flame": "fire",
    "aether": "arcane",
    "shadow": "dark",
    "radiant": "holy",
}
_ANOMALOUS_THEME_TO_ELEM: Dict[str, str] = {
    "shock": "electric",
    "lightning": "electric",
    "poison": "bio",
    "arcane": "aether",
    "holy": "aether",
    "dark": "aether",
}
_ELEMENT_CONVERT_KEYS: frozenset[str] = frozenset({
    "fire", "shock", "ice", "poison", "holy", "dark", "earth", "water", "wind", "energy",
})
_DEFAULT_ENCHANT_THEMES: Tuple[str, ...] = tuple(E3_SIGNATURE_PASSIVES.keys())
_E_TIER_TO_AFFIX_RANGE: Dict[str, str] = {
    "minor": "t3_range",
    "major": "t2_range",
    "mythic": "t1_range",
}
_TACTICAL_FAMILIES: frozenset[str] = frozenset({"firearm", "energy_weapon", "explosive"})


def _normalize_theme(raw_theme: str | None) -> Optional[str]:
    if not raw_theme:
        return None
    key = str(raw_theme).strip().lower().replace(" ", "_").replace("-", "_")
    key = _THEME_ALIASES.get(key, key)
    return key if key in E3_SIGNATURE_PASSIVES else None


def _extract_component_overrides(components: Mapping[str, Any] | None) -> Dict[str, Any]:
    """Flatten Phase-2 component override dicts into deltas and functional traits."""
    out: Dict[str, Any] = {
        "material_override": None,
        "noise_delta": 0,
        "concealment_delta": 0,
        "acc_delta": 0,
        "macc_delta": 0,
        "crit_delta": 0,
        "init_delta": 0,
        "eva_delta": 0,
        "ap_delta": 0.0,
        "mult_delta": 0.0,
        "projectile_damage_delta": 0,
        "functional_traits": [],
    }
    if not isinstance(components, Mapping):
        return out

    mat_ov = components.get("material_override")
    if isinstance(mat_ov, str) and mat_ov.strip():
        out["material_override"] = mat_ov.strip().lower()

    for comp_key, comp_val in components.items():
        if comp_key == "material_override" or not isinstance(comp_val, Mapping):
            continue
        if isinstance(comp_val.get("material_override"), str) and comp_val["material_override"].strip():
            out["material_override"] = comp_val["material_override"].strip().lower()
        for int_k in ("noise_delta", "concealment_delta", "acc_delta", "macc_delta", "crit_delta", "init_delta", "eva_delta", "projectile_damage_delta"):
            if comp_val.get(int_k) is not None:
                out[int_k] += int(comp_val[int_k])
        for flt_k in ("ap_delta", "mult_delta"):
            if comp_val.get(flt_k) is not None:
                out[flt_k] += float(comp_val[flt_k])
        if comp_val.get("suppressed") and "suppressed" not in out["functional_traits"]:
            out["functional_traits"].append("suppressed")
        for list_k in ("functional_traits", "special_traits"):
            raw_list = comp_val.get(list_k)
            if isinstance(raw_list, (list, tuple, set)):
                for trait in raw_list:
                    t_str = str(trait).strip()
                    if t_str and t_str not in out["functional_traits"]:
                        out["functional_traits"].append(t_str)
    return out


def _compute_catalyst_mp_discount(quality_tier: str, enchantment_tier: str) -> int:
    if enchantment_tier == "mythic" or quality_tier == "masterwork":
        return 2
    if enchantment_tier == "major" or quality_tier == "fine":
        return 1
    return 0


def _build_signature_passive(theme: str) -> Optional[Dict[str, Any]]:
    sig_def = E3_SIGNATURE_PASSIVES.get(theme)
    if not sig_def:
        return None
    weapon_payload = copy.deepcopy(sig_def.get("weapon") or {})
    return {
        "id": sig_def["id"],
        "name": sig_def["name"],
        "theme": theme,
        **weapon_payload,
    }


def _roll_weapon_enchantment_affixes(
    *,
    meta: Dict[str, Any],
    stat_mods: Dict[str, Any],
    damage_model: str,
    base_dmg_key: str,
    e_tier: str,
    theme: str,
    rng_obj: Any,
) -> None:
    """Roll slot-valid weapon enchantment affixes onto `stat_mods` and update conversion splits."""
    allowed = SLOT_ALLOWED_AFFIXES["weapon"]
    range_key = _E_TIER_TO_AFFIX_RANGE.get(e_tier, "t3_range")
    if e_tier == "minor":
        budget = 1
    elif e_tier == "major":
        budget = rng_obj.randint(2, 3)
    else:
        budget = rng_obj.randint(3, 4)

    excluded: set[str] = set()
    if damage_model == "projectile_flat":
        excluded.update({"atk_pct", "matk_pct", "macc"})
    elif damage_model == "catalyst":
        excluded.update({"atk_pct", "acc"})
    else:
        excluded.update({"matk_pct", "macc"})

    candidates = [
        k for k in allowed
        if k in RANDOM_AFFIX_POOL and k not in excluded
    ]
    if not candidates:
        return

    chosen: List[str] = []
    # Prioritize one deterministic theme-matching affix (conversion or stat)
    conv_pref = f"{theme}_convert"
    if conv_pref in candidates:
        chosen.append(conv_pref)
    else:
        themed_pool = [
            k for k in candidates
            if theme in (RANDOM_AFFIX_POOL[k].get("themes") or ()) and not k.endswith("_convert")
        ]
        if themed_pool:
            chosen.append(rng_obj.choice(themed_pool))

    remaining = [k for k in candidates if k not in chosen]
    # Avoid stacking multiple conflicting *_convert affixes
    has_convert_chosen = any(k.endswith("_convert") for k in chosen)
    if has_convert_chosen:
        remaining = [k for k in remaining if not k.endswith("_convert")]

    need = max(0, budget - len(chosen))
    if need > 0 and remaining:
        sampled: List[str] = []
        pool_copy = list(remaining)
        while len(sampled) < need and pool_copy:
            pick = rng_obj.choice(pool_copy)
            pool_copy.remove(pick)
            sampled.append(pick)
            if pick.endswith("_convert"):
                pool_copy = [k for k in pool_copy if not k.endswith("_convert")]
        chosen.extend(sampled)

    for a_key in chosen:
        a_def = RANDOM_AFFIX_POOL[a_key]
        min_v, max_v = a_def.get(range_key, (1, 5))
        if max_v <= 0:
            continue
        rolled_val = rng_obj.randint(min_v, max_v)
        if a_key in ("atk_pct", "matk_pct"):
            stat_mods[a_key] = round(float(stat_mods.get(a_key, 0.0)) + (rolled_val / 100.0), 2)
        elif a_key.endswith("_convert"):
            conv_pct = min(0.50, round(rolled_val / 100.0, 2))
            elem = a_key[:-len("_convert")]
            stat_mods[a_key] = conv_pct
            meta["elem_convert_type"] = elem
            meta["elem_convert_pct"] = conv_pct
            meta["element"] = elem
            if damage_model == "catalyst":
                meta["damage_types"] = {elem: 1.0}
            elif base_dmg_key == elem:
                meta["damage_types"] = {elem: 1.0}
            else:
                meta["damage_types"] = {base_dmg_key: round(1.0 - conv_pct, 2), elem: conv_pct}
            for prof in (meta.get("attack_profiles") or {}).values():
                if isinstance(prof, dict) and prof.get("damage_model") != "melee_mult":
                    prof["damage_type"] = elem
        elif a_key == "armor_penetration":
            new_ap = min(0.75, round(float(meta.get("armor_penetration", 0.0)) + (rolled_val / 100.0), 2))
            meta["armor_penetration"] = new_ap
            stat_mods["armor_penetration"] = new_ap
        else:
            stat_mods[a_key] = int(stat_mods.get(a_key, 0)) + int(rolled_val)


def synthesize_weapon(
    archetype: str,
    *,
    scenario: dict[str, Any] | str | None = "fantasy",
    quality_tier: str = "standard",
    enchantment_tier: str = "none",
    enchantment_theme: str | None = None,
    custom_name: str | None = None,
    custom_name_locked: bool = False,
    components: dict[str, Any] | None = None,
    force_cursed: bool | None = None,
    rng: random.Random | None = None,
    handedness_override: str | None = None,
    mass_override: str | None = None,
    special_traits: list[str] | None = None,
    element_override: str | None = None,
    armor_penetration_floor: float = 0.0,
    armor_penetration_cap: float | None = None,
    slot: str = "Main Weapon",
    description: str = "",
) -> dict[str, Any]:
    """Synthesize a Schema v2 weapon metadata dict from structural physical traits."""
    _rng = rng if rng is not None else random
    raw_arch = str(archetype or "arming_sword").strip().lower().replace(" ", "_")
    canon_arch = WEAPON_ARCHETYPE_ALIASES.get(raw_arch, raw_arch)

    q_tier = canonicalize_quality_tier(quality_tier)
    q_mult = QUALITY_STAT_MULTIPLIERS.get(q_tier, 1.00)
    magic_enabled = is_magic_enabled_scenario(scenario)
    is_anom = is_anomalous_incursions_scenario(scenario)
    use_non_combat = (
        is_non_combat_scenario(scenario) and not is_anom
    ) or (canon_arch in _NON_COMBAT_PROP_SPECS and canon_arch not in WEAPON_TRAIT_SPECS)

    e_tier = "none" if (not magic_enabled or use_non_combat) else canonicalize_enchantment_tier(enchantment_tier)
    comp_dict = copy.deepcopy(dict(components)) if isinstance(components, Mapping) else {}
    comp_ov = _extract_component_overrides(comp_dict)

    if use_non_combat:
        prop_spec = _NON_COMBAT_PROP_SPECS.get(canon_arch) or {
            "handedness": "1H", "mass": "light", "attack_modes": ["utility"],
            "material": "composite", "utility_tags": [],
        }
        hand = str(handedness_override or prop_spec["handedness"])
        mass = str(mass_override or prop_spec["mass"])
        mat = str(comp_ov["material_override"] or prop_spec["material"])
        modes = list(prop_spec["attack_modes"])
        func_traits = list(dict.fromkeys([*(special_traits or []), *comp_ov["functional_traits"]]))
        pattern = canon_arch.replace("_", " ").title()
        disp_name = str(custom_name).strip() if custom_name else pattern
        meta: Dict[str, Any] = {
            "schema_version": 2,
            "name": disp_name,
            "description": description,
            "slot": slot,
            "item_type": "Weapon",
            "archetype": canon_arch,
            "quality_tier": q_tier,
            "enchantment_tier": "none",
            "mass": mass,
            "handedness": hand,
            "multiplier": 1.0,
            "crit_bonus": 0,
            "init_mod": 0,
            "range_band": "melee",
            "attack_types": modes,
            "attack_profiles": {m: {"multiplier": 1.0, "damage_type": "physical", "acc": 0} for m in modes},
            "damage_types": {"physical": 1.0},
            "traits": {
                "family": "prop",
                "engagement": "melee",
                "handedness": hand,
                "mass": mass,
                "material": mat,
                "damage_model": "narrative",
                "projectile_type": None,
                "attack_modes": modes,
                "functional_traits": func_traits,
                "finesse": False,
                "concealable": mass == "light",
            },
            "components": comp_dict,
            "stealth_profile": {"noise": 0, "concealment": 5 if mass == "light" else 0},
            "thermal_profile": {"insulation": 0, "breathability": 0, "waterproof": False, "hazard_seal": False},
            "social_profile": {
                "style": "casual",
                "visibility": "concealable",
                "impression_bonus": QUALITY_AFFINITY_BONUS.get(q_tier, 0),
            },
            "utility_tags": list(prop_spec.get("utility_tags") or []),
            "enchantment_theme": None,
            "signature_passive": None,
            "name_parts": {"pattern": pattern, "material": mat.replace("_", " ").title(), "maker": None, "epithet": None},
            "custom_name_locked": bool(custom_name_locked),
            "stat_modifiers": {},
            "tags": derive_weapon_tags(
                archetype=canon_arch,
                handedness=hand,
                mass=mass,
                attack_types=modes,
                damage_types=["physical"],
                special_traits=func_traits,
            ),
        }
        meta = make_narrative_metadata(meta)
        meta["description"] = description
        meta["quality_tier"] = q_tier
        meta["enchantment_tier"] = "none"
        meta["custom_name_locked"] = bool(custom_name_locked)
        meta["utility_tags"] = list(prop_spec.get("utility_tags") or [])
        return normalize_dual_tier_metadata(meta, scenario=scenario)

    spec = WEAPON_TRAIT_SPECS.get(canon_arch, WEAPON_TRAIT_SPECS["arming_sword"])
    if canon_arch not in WEAPON_TRAIT_SPECS:
        canon_arch = "arming_sword"

    family = str(spec["family"])
    engagement = str(spec["engagement"])
    handedness = str(handedness_override or spec["handedness"])
    mass = str(mass_override or spec["mass"])
    finesse = bool(spec.get("finesse", False))
    damage_model = str(spec["damage_model"])
    attack_modes = list(spec["attack_modes"])
    base_dmg_type = str(spec.get("damage_type", "physical"))
    material = str(comp_ov["material_override"] or spec.get("material", "steel"))
    proj_type: Optional[str] = spec.get("projectile_type")
    func_traits = list(dict.fromkeys([
        *(spec.get("special_traits") or []),
        *(special_traits or []),
        *comp_ov["functional_traits"],
    ]))
    is_suppressed = "suppressed" in func_traits
    concealable = bool(spec.get("concealable", False))

    base_acc = 0
    base_macc = 0
    base_eva = 0
    crit_bonus = 0
    init_mod = 0
    armor_pen = 0.0
    stagger_bias = False
    multiplier = 1.0
    magic_weapon_mult: Optional[float] = None
    mp_discount: Optional[int] = None
    projectile_damage: Optional[int] = None
    noise = 0
    concealment = 10 if concealable else 0
    attack_profiles: Dict[str, Dict[str, Any]] = {}

    if damage_model == "melee_mult":
        matrix_row = MELEE_MASS_HANDEDNESS_MATRIX.get(mass, MELEE_MASS_HANDEDNESS_MATRIX["medium"])
        cell = matrix_row.get(handedness, matrix_row["1H"])
        primary_mod = PROFILE_MODIFIERS.get(attack_modes[0], {})
        reach_mod = PROFILE_MODIFIERS["reach"] if engagement == "reach" else {}

        raw_mult = float(cell["multiplier"]) + float(primary_mod.get("mult_delta", 0.0)) + float(comp_ov["mult_delta"])
        multiplier = round(raw_mult * q_mult, 2)
        base_acc = int(primary_mod.get("acc", 0)) + int(reach_mod.get("acc", 0)) + int(comp_ov["acc_delta"])
        base_eva = int(cell["eva"]) + int(comp_ov["eva_delta"])
        crit_bonus = int(cell["crit_bonus"]) + int(primary_mod.get("crit_bonus", 0)) + int(comp_ov["crit_delta"])
        init_mod = int(cell["init_mod"]) + int(reach_mod.get("init_mod", 0)) + int(comp_ov["init_delta"])
        armor_pen = float(cell["armor_penetration"]) + float(primary_mod.get("armor_penetration", 0.0)) + float(comp_ov["ap_delta"])
        armor_pen = min(0.35, round(max(0.0, armor_pen), 2))
        stagger_bias = bool(primary_mod.get("stagger_bias", False))
        noise = max(0, int(cell["noise"]) + int(comp_ov["noise_delta"]))
        for mode in attack_modes:
            attack_profiles[mode] = {
                "multiplier": multiplier,
                "damage_type": base_dmg_type,
                "acc": base_acc,
                "damage_model": "melee_mult",
            }
    elif damage_model in ("projectile_flat", "draw_hybrid"):
        proj_key = proj_type or "pistol_round"
        proj_prof = PROJECTILE_BASE_PROFILES.get(proj_key, PROJECTILE_BASE_PROFILES["pistol_round"])
        pattern_mod = int(spec.get("projectile_pattern_mod", 0))
        flat_base = int(proj_prof["flat_base"]) + pattern_mod
        projectile_damage = max(1, int(round(flat_base * q_mult)) + int(comp_ov["projectile_damage_delta"]))
        multiplier = 1.0  # passthrough so formulas.py applies ranged_power without distorting it
        base_acc = int(proj_prof["acc"]) + int(spec.get("acc_mod", 0)) + int(comp_ov["acc_delta"])
        base_eva = int(spec.get("eva", 0)) + int(comp_ov["eva_delta"])
        crit_bonus = int(spec.get("crit_bonus", 0)) + int(comp_ov["crit_delta"])
        init_mod = int(spec.get("init_mod", 0)) + int(comp_ov["init_delta"])
        armor_pen = min(0.35, round(max(0.0, float(proj_prof["armor_penetration"]) + float(comp_ov["ap_delta"])), 2))
        concealable = bool(spec.get("concealable", proj_prof.get("concealable", False)))
        raw_noise = int(proj_prof["noise"])
        if is_suppressed:
            noise = int(proj_prof.get("suppressed_noise", max(10, round(raw_noise * 0.35))))
            concealment = 10
        else:
            noise = raw_noise
            concealment = 10 if concealable else 0
        noise = max(0, noise + int(comp_ov["noise_delta"]))
        for mode in attack_modes:
            if mode in ("ranged", "aoe", "explosive"):
                attack_profiles[mode] = {
                    "multiplier": 1.0,
                    "damage_type": base_dmg_type,
                    "acc": base_acc,
                    "damage_model": damage_model,
                }
            elif mode == "thrust":
                attack_profiles[mode] = {
                    "multiplier": round(1.20 * q_mult, 2),
                    "damage_type": "physical",
                    "acc": 8,
                    "damage_model": "melee_mult",
                }
            elif mode == "blunt":
                attack_profiles[mode] = {
                    "multiplier": round(0.90 * q_mult, 2),
                    "damage_type": "physical",
                    "acc": 2,
                    "damage_model": "melee_mult",
                }
            else:
                attack_profiles[mode] = {
                    "multiplier": 1.0,
                    "damage_type": base_dmg_type,
                    "acc": base_acc,
                    "damage_model": damage_model,
                }
    else:  # catalyst
        base_cat_mult = float(spec.get("catalyst_mult", 1.05)) + float(comp_ov["mult_delta"])
        magic_weapon_mult = round(base_cat_mult * q_mult, 2)
        multiplier = magic_weapon_mult  # attributes.py reads multiplier for magic_weapon_mult
        mp_discount = _compute_catalyst_mp_discount(q_tier, e_tier)
        base_macc = int(spec.get("macc", 6)) + int(comp_ov["macc_delta"])
        base_eva = int(spec.get("eva", 0)) + int(comp_ov["eva_delta"])
        crit_bonus = int(spec.get("crit_bonus", 2)) + int(comp_ov["crit_delta"])
        init_mod = int(spec.get("init_mod", 2)) + int(comp_ov["init_delta"])
        armor_pen = min(0.35, round(max(0.0, float(spec.get("armor_penetration", 0.0)) + float(comp_ov["ap_delta"])), 2))
        noise = max(0, (2 if mass == "light" else 6) + int(comp_ov["noise_delta"]))
        for mode in attack_modes:
            if mode == "magic_channel":
                attack_profiles[mode] = {
                    "multiplier": magic_weapon_mult,
                    "damage_type": base_dmg_type,
                    "acc": base_macc,
                    "damage_model": "catalyst",
                }
            else:
                attack_profiles[mode] = {
                    "multiplier": round(0.90 * q_mult, 2),
                    "damage_type": "physical",
                    "acc": 0,
                    "damage_model": "melee_mult",
                }

    if armor_penetration_floor > 0:
        armor_pen = max(armor_pen, float(armor_penetration_floor))
    if armor_penetration_cap is not None:
        armor_pen = min(armor_pen, float(armor_penetration_cap))
    armor_pen = round(min(0.75, max(0.0, armor_pen)), 2)
    if armor_pen > 0 and "armor_piercing" not in func_traits and comp_ov["ap_delta"] > 0:
        func_traits.append("armor_piercing")

    concealment += int(comp_ov["concealment_delta"])

    stat_mods: Dict[str, Any] = {}
    if base_acc:
        stat_mods["acc"] = base_acc
    if base_macc:
        stat_mods["macc"] = base_macc
    if base_eva:
        stat_mods["eva"] = base_eva
    if armor_pen > 0:
        stat_mods["armor_penetration"] = armor_pen

    pattern = canon_arch.replace("_", " ").title()
    disp_name = str(custom_name).strip() if custom_name else pattern
    social_style = "tactical" if family in _TACTICAL_FAMILIES else ("arcane" if family == "catalyst" else "martial")
    if concealable:
        visibility = "concealable"
    elif mass in ("light", "medium") and handedness != "2H":
        visibility = "overt_light"
    else:
        visibility = "overt_heavy"

    meta = {
        "schema_version": 2,
        "name": disp_name,
        "description": description,
        "slot": slot,
        "item_type": "Weapon",
        "archetype": canon_arch,
        "quality_tier": q_tier,
        "enchantment_tier": e_tier,
        "mass": mass,
        "handedness": handedness,
        "damage_model": damage_model,
        "multiplier": multiplier,
        "crit_bonus": crit_bonus,
        "base_acc": base_acc,
        "base_macc": base_macc,
        "base_eva": base_eva,
        "init_mod": init_mod,
        "range_band": engagement,
        "attack_types": list(attack_modes),
        "attack_profiles": attack_profiles,
        "damage_types": {base_dmg_type: 1.0},
        "armor_penetration": armor_pen,
        "stagger_bias": stagger_bias,
        "traits": {
            "family": family,
            "engagement": engagement,
            "handedness": handedness,
            "mass": mass,
            "material": material,
            "damage_model": damage_model,
            "projectile_type": proj_type,
            "attack_modes": list(attack_modes),
            "functional_traits": func_traits,
            "finesse": finesse,
            "concealable": concealable,
        },
        "components": comp_dict,
        "stealth_profile": {"noise": noise, "concealment": concealment},
        "thermal_profile": {"insulation": 0, "breathability": 0, "waterproof": False, "hazard_seal": False},
        "social_profile": {
            "style": social_style,
            "visibility": visibility,
            "impression_bonus": QUALITY_AFFINITY_BONUS.get(q_tier, 0),
        },
        "utility_tags": [],
        "enchantment_theme": None,
        "signature_passive": None,
        "name_parts": {
            "pattern": pattern,
            "material": material.replace("_", " ").title(),
            "maker": None,
            "epithet": None,
        },
        "custom_name_locked": bool(custom_name_locked),
        "stat_modifiers": stat_mods,
        "special_traits": list(func_traits),
        "tags": derive_weapon_tags(
            archetype=canon_arch,
            handedness=handedness,
            mass=mass,
            attack_types=attack_modes,
            damage_types=[base_dmg_type],
            special_traits=func_traits,
            projectile_type=proj_type,
        ),
    }
    if proj_type is not None:
        meta["projectile_type"] = proj_type
    if projectile_damage is not None:
        meta["projectile_damage"] = projectile_damage
    if magic_weapon_mult is not None:
        meta["magic_weapon_mult"] = magic_weapon_mult
    if mp_discount is not None:
        meta["mp_discount"] = mp_discount

    # Optional explicit elemental split for unenchanted custom starter weapons
    if element_override and not use_non_combat:
        elem_key = str(element_override).strip().lower()
        if damage_model == "catalyst":
            meta["damage_types"] = {elem_key: 1.0}
            meta["element"] = elem_key
            meta["elem_convert_type"] = elem_key
            meta["elem_convert_pct"] = 1.0
            for prof in meta["attack_profiles"].values():
                prof["damage_type"] = elem_key
        elif base_dmg_type == elem_key:
            meta["damage_types"] = {elem_key: 1.0}
            meta["element"] = elem_key
        else:
            meta["damage_types"] = {base_dmg_type: 0.70, elem_key: 0.30}
            meta["element"] = elem_key
            meta["elem_convert_type"] = elem_key
            meta["elem_convert_pct"] = 0.30
            if elem_key in _ELEMENT_CONVERT_KEYS:
                meta["stat_modifiers"][f"{elem_key}_convert"] = 0.30
        st_list = meta["tags"].setdefault("special_traits", [])
        for extra_t in ("elemental", f"elem_{elem_key}"):
            if extra_t not in st_list:
                st_list.append(extra_t)

    # Apply magic-gated Enhancement axis (E0-E3)
    if is_anom:
        anom_elem: Optional[str] = None
        if e_tier != "none":
            raw_t = str(enchantment_theme or element_override or "").strip().lower()
            mapped_t = _ANOMALOUS_THEME_TO_ELEM.get(raw_t, raw_t)
            anom_elem = mapped_t if mapped_t in ANOMALOUS_ELEMENTS else _rng.choice(ANOMALOUS_ELEMENTS)
            meta["enchantment_theme"] = _normalize_theme(raw_t) or _normalize_theme(anom_elem) or anom_elem
        meta = apply_anomalous_gear_enrichment(
            meta,
            enchantment_tier=e_tier,
            element=anom_elem,
            force_cursed=force_cursed,
            rng=_rng,
        )
        meta["schema_version"] = 2
        meta["components"] = comp_dict
    elif e_tier != "none" and magic_enabled:
        chosen_theme = _normalize_theme(enchantment_theme or element_override) or _rng.choice(_DEFAULT_ENCHANT_THEMES)
        meta["enchantment_theme"] = chosen_theme
        _roll_weapon_enchantment_affixes(
            meta=meta,
            stat_mods=meta["stat_modifiers"],
            damage_model=damage_model,
            base_dmg_key=base_dmg_type,
            e_tier=e_tier,
            theme=chosen_theme,
            rng_obj=_rng,
        )
        if e_tier == "mythic":
            meta["signature_passive"] = _build_signature_passive(chosen_theme)
        st_list = meta["tags"].setdefault("special_traits", [])
        if chosen_theme in _ELEMENT_CONVERT_KEYS:
            for extra_t in ("elemental", f"elem_{chosen_theme}"):
                if extra_t not in st_list:
                    st_list.append(extra_t)

    meta = normalize_dual_tier_metadata(meta, scenario=scenario)
    if not custom_name:
        meta["name"] = f"{meta['quality_name']} {pattern}"
    return meta


__all__ = [
    "MELEE_MASS_HANDEDNESS_MATRIX",
    "PROFILE_MODIFIERS",
    "PROJECTILE_BASE_PROFILES",
    "WEAPON_ARCHETYPE_ALIASES",
    "WEAPON_TRAIT_SPECS",
    "synthesize_weapon",
]
