"""Trait-driven equipment synthesizer package (Layer 2 — Schema v2).

Re-exports all matrices, weapon/wearable/clothing/undergarment/accessory synthesizers,
and the unified `synthesize_equipment(...)` dispatcher.
"""
from __future__ import annotations

import random
from typing import Any

from content.scenario_data import (
    is_anomalous_incursions_scenario,
    is_magic_enabled_scenario,
    is_non_combat_scenario,
)
from mechanics.items.anomalous_gear import choose_anomalous_weapon_archetype
from mechanics.items.clothing import can_equip_armor_in_scenario
from mechanics.items.equipment.metadata import (
    canonicalize_enchantment_tier,
    canonicalize_quality_tier,
    roll_enchantment_tier,
    roll_quality_tier,
)
from mechanics.items.equipment.tables import LEGACY_TIER_TO_DUAL_AXIS
from mechanics.items.synthesizer.clothing_acc import (
    synthesize_accessory,
    synthesize_clothing,
    synthesize_undergarment,
)
from mechanics.items.synthesizer.matrices import (
    MELEE_MASS_HANDEDNESS_MATRIX,
    NON_COMBAT_PROP_SPECS,
    PROFILE_MODIFIERS,
    PROJECTILE_BASE_PROFILES,
    WEAPON_ARCHETYPE_ALIASES,
    WEAPON_TRAIT_SPECS,
    wrap_metadata_as_item,
)
from mechanics.items.synthesizer.wearables import (
    synthesize_armor,
    synthesize_shield,
    synthesize_wearable,
)
from mechanics.items.synthesizer.weapons import synthesize_weapon


def synthesize_equipment(
    slot_or_type: str,
    *,
    scenario: dict[str, Any] | str | None = "fantasy",
    quality_tier: str | None = None,
    enchantment_tier: str | None = None,
    level: int = 1,
    archetype: str | None = None,
    tier: int | None = None,
    name: str | None = None,
    enchantment_theme: str | None = None,
    custom_name_locked: bool = False,
    components: dict[str, Any] | None = None,
    force_cursed: bool | None = None,
    gender: str = "Female",
    race: str | None = None,
    is_nsfw: bool = True,
    is_child: bool = False,
    allow_revealing: bool = False,
    is_faculty: bool = False,
    rng: random.Random | None = None,
    description: str = "",
) -> dict[str, Any] | None:
    """Unified Schema v2 equipment synthesizer across all 18 canonical slots."""
    _rng = rng if rng is not None else random
    raw_slot = str(slot_or_type or "Main Weapon").strip()
    slot_low = raw_slot.lower()

    if tier in (1, 2, 3) and (not quality_tier or not enchantment_tier):
        def_q, def_e = LEGACY_TIER_TO_DUAL_AXIS.get(tier, ("standard", "none"))
        q_tier = canonicalize_quality_tier(quality_tier or def_q)
        e_tier = canonicalize_enchantment_tier(enchantment_tier or def_e)
    else:
        q_tier = canonicalize_quality_tier(quality_tier) if quality_tier else roll_quality_tier(level=level, rng=_rng)
        e_tier = (
            canonicalize_enchantment_tier(enchantment_tier)
            if enchantment_tier
            else roll_enchantment_tier(level=level, scenario=scenario, rng=_rng)
        )

    if not is_magic_enabled_scenario(scenario):
        e_tier = "none"

    if slot_low in ("bra", "underwear", "lingerie"):
        target_ug = "Bra" if slot_low == "bra" else "Underwear"
        return synthesize_undergarment(
            archetype,
            scenario=scenario,
            slot=target_ug,
            quality_tier=q_tier,
            enchantment_tier="none",
            gender=gender,
            is_nsfw=is_nsfw,
            is_child=is_child,
            custom_name=name,
            custom_name_locked=custom_name_locked,
            components=components,
            rng=_rng,
            description=description,
        )

    if slot_low in ("outer top", "inner top", "bottom", "top", "clothing", "outerwear"):
        if slot_low in ("outer top", "outerwear"):
            target_cloth = "Outer Top"
        elif slot_low == "bottom":
            target_cloth = "Bottom"
        else:
            target_cloth = "Inner Top"
        return synthesize_clothing(
            target_cloth,
            archetype,
            scenario=scenario,
            quality_tier=q_tier,
            enchantment_tier=e_tier,
            enchantment_theme=enchantment_theme,
            gender=gender,
            race=race,
            allow_revealing=allow_revealing,
            is_faculty=is_faculty,
            is_nsfw=is_nsfw,
            custom_name=name,
            custom_name_locked=custom_name_locked,
            components=components,
            force_cursed=force_cursed,
            rng=_rng,
            description=description,
        )

    if slot_low in ("armor", "body", "chest"):
        is_anom = is_anomalous_incursions_scenario(scenario)
        scen_str = str(scenario or "fantasy")
        if not can_equip_armor_in_scenario(scen_str) and not is_anom:
            return synthesize_clothing(
                "Outer Top",
                archetype,
                scenario=scenario,
                quality_tier=q_tier,
                enchantment_tier="none",
                gender=gender,
                race=race,
                is_nsfw=is_nsfw,
                custom_name=name,
                custom_name_locked=custom_name_locked,
                components=components,
                rng=_rng,
                description=description,
            )
        return synthesize_armor(
            archetype,
            scenario=scenario,
            slot="Armor",
            quality_tier=q_tier,
            enchantment_tier=e_tier,
            enchantment_theme=enchantment_theme,
            custom_name=name,
            custom_name_locked=custom_name_locked,
            components=components,
            force_cursed=force_cursed,
            rng=_rng,
            description=description,
        )

    if slot_low == "shield":
        return synthesize_shield(
            archetype,
            scenario=scenario,
            slot="Shield",
            quality_tier=q_tier,
            enchantment_tier=e_tier,
            enchantment_theme=enchantment_theme,
            custom_name=name,
            custom_name_locked=custom_name_locked,
            components=components,
            force_cursed=force_cursed,
            rng=_rng,
            description=description,
        )

    if slot_low in ("head", "headwear", "helmet", "face", "facewear", "eyewear", "mask", "goggles", "gloves", "glove", "hands", "gauntlets", "shoes", "boots", "feet", "footwear"):
        return synthesize_wearable(
            raw_slot,
            archetype,
            scenario=scenario,
            quality_tier=q_tier,
            enchantment_tier=e_tier,
            enchantment_theme=enchantment_theme,
            custom_name=name,
            custom_name_locked=custom_name_locked,
            components=components,
            force_cursed=force_cursed,
            rng=_rng,
            description=description,
        )

    if slot_low.startswith("accessory") or slot_low in ("ring", "amulet", "necklace", "talisman", "trinket"):
        acc_slot = raw_slot if raw_slot.startswith("Accessory") else "Accessory 1"
        return synthesize_accessory(
            archetype,
            scenario=scenario,
            slot=acc_slot,
            quality_tier=q_tier,
            enchantment_tier=e_tier,
            enchantment_theme=enchantment_theme,
            custom_name=name,
            custom_name_locked=custom_name_locked,
            components=components,
            force_cursed=force_cursed,
            rng=_rng,
            description=description,
        )

    # Default: weapon (`Main Weapon`, `Off-Hand Weapon`, `Weapon`)
    is_offhand = slot_low in ("off-hand weapon", "off_hand_weapon", "off-hand", "offhand")
    canon_slot = "Off-Hand Weapon" if is_offhand else ("Main Weapon" if slot_low in ("main weapon", "main_weapon") else "Weapon")
    chosen_arch = archetype
    is_anom = is_anomalous_incursions_scenario(scenario)
    is_nc = is_non_combat_scenario(scenario) and not is_anom
    if not chosen_arch:
        if is_nc:
            chosen_arch = str(_rng.choice(list(NON_COMBAT_PROP_SPECS.keys())))
        elif is_anom:
            chosen_arch = choose_anomalous_weapon_archetype()
        elif is_offhand:
            one_hand_pool = [
                k for k, v in WEAPON_TRAIT_SPECS.items()
                if v.get("handedness") == "1H" or (v.get("handedness") == "Versatile" and v.get("mass") == "light")
            ]
            chosen_arch = str(_rng.choice(one_hand_pool))
        else:
            chosen_arch = str(_rng.choice(list(WEAPON_TRAIT_SPECS.keys())))
    return synthesize_weapon(
        chosen_arch,
        scenario=scenario,
        quality_tier=q_tier,
        enchantment_tier=e_tier,
        enchantment_theme=enchantment_theme,
        custom_name=name,
        custom_name_locked=custom_name_locked,
        components=components,
        force_cursed=force_cursed,
        rng=_rng,
        slot=canon_slot,
        description=description,
    )


__all__ = [
    "MELEE_MASS_HANDEDNESS_MATRIX",
    "PROFILE_MODIFIERS",
    "PROJECTILE_BASE_PROFILES",
    "WEAPON_ARCHETYPE_ALIASES",
    "WEAPON_TRAIT_SPECS",
    "synthesize_weapon",
    "synthesize_armor",
    "synthesize_shield",
    "synthesize_wearable",
    "synthesize_clothing",
    "synthesize_undergarment",
    "synthesize_accessory",
    "synthesize_equipment",
    "wrap_metadata_as_item",
]
