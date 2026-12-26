"""Clothing, undergarment, and accessory synthesis submodule (Layer 2 — Schema v2)."""
from __future__ import annotations

import copy
import random
from typing import Any, Dict, Mapping, Optional

from content.scenario_data import (
    is_anomalous_incursions_scenario,
    is_magic_enabled_scenario,
    is_non_combat_scenario,
    is_nsfw_scenario,
)
from mechanics.characters.persona.core import is_male_gender
from mechanics.items.anomalous_gear import apply_anomalous_gear_enrichment
from mechanics.items.equipment.metadata import (
    canonicalize_enchantment_tier,
    canonicalize_quality_tier,
    normalize_dual_tier_metadata,
)
from mechanics.items.naming import compose_item_name
from mechanics.items.equipment.tables import (
    QUALITY_AFFINITY_BONUS,
    QUALITY_STAT_MULTIPLIERS,
)
from mechanics.items.synthesizer.matrices import (
    ACCESSORY_UTILITY_TAGS,
    CLOTHING_PROFILE_OVERRIDES,
    DEFAULT_ENCHANT_THEMES,
    build_signature_passive,
    extract_component_overrides,
    make_profiles,
    normalize_theme,
    resolve_anomalous_element,
    roll_slot_enchantment_affixes,
)
from mechanics.items.synthesizer.wearables import synthesize_wearable
from mechanics.items.tags import derive_clothing_tags


def synthesize_clothing(
    slot: str,
    archetype: str | None = None,
    *,
    scenario: dict[str, Any] | str | None = "fantasy",
    quality_tier: str = "standard",
    enchantment_tier: str = "none",
    enchantment_theme: str | None = None,
    gender: str | None = None,
    race: str | None = None,
    allow_revealing: bool = False,
    is_faculty: bool = False,
    is_nsfw: bool = False,
    custom_name: str | None = None,
    custom_name_locked: bool = False,
    components: dict[str, Any] | None = None,
    force_cursed: bool | None = None,
    rng: random.Random | None = None,
    description: str = "",
) -> dict[str, Any]:
    """Synthesize a Schema v2 clothing metadata dict (`base_dt=0`, `type_dt={}`, utility/warding only)."""
    from mechanics.items import clothing as cl

    _rng = rng if rng is not None else random
    scen_key = cl.normalize_clothing_scenario(str(scenario or "fantasy"))
    aff_data = cl.SCENARIO_CLOTHING_AFFIXES.get(scen_key, cl.SCENARIO_CLOTHING_AFFIXES["fantasy"])
    is_male = str(gender or "").strip().lower() == "male"
    is_female = str(gender or "").strip().lower() == "female"
    has_tail = cl.is_tailed_race(race or "")

    chosen_arch = str(archetype or "").strip().lower() or None
    if slot == "Top":
        arch_allowed = bool(
            chosen_arch
            and (scen_key == "high_school" or chosen_arch not in cl.SCHOOL_EXCLUSIVE_ARCHETYPES)
        )
        if arch_allowed and chosen_arch in cl.CLOTHING_OUTER_TOPS:
            norm_slot = "Outer Top"
            base_data = cl.CLOTHING_OUTER_TOPS[chosen_arch]
        elif arch_allowed and chosen_arch in cl.CLOTHING_INNER_TOPS:
            norm_slot = "Inner Top"
            if is_male and chosen_arch == "dress":
                chosen_arch = "tunic"
            base_data = cl.CLOTHING_INNER_TOPS[chosen_arch]
        else:
            if scen_key == "high_school":
                if is_faculty:
                    pool = ["blazer", "school_vest", "cardigan"] if is_male else ["blazer", "blouse", "cardigan"]
                elif (is_nsfw or allow_revealing) and _rng.random() < 0.40 and not is_male:
                    pool = ["cropped_uniform_top", "unbuttoned_blouse"]
                else:
                    pool = ["school_uniform_top", "blazer", "sweater", "waistcoat", "blouse", "cardigan", "school_vest"]
            else:
                pool = [k for k in cl.NON_SCHOOL_CLOTHING_TOPS if not (is_male and k == "dress")]
            chosen_arch = str(_rng.choice(pool))
            norm_slot = "Outer Top" if chosen_arch in cl.CLOTHING_OUTER_TOPS else "Inner Top"
            base_data = cl.CLOTHING_TOPS[chosen_arch]
    else:
        norm_slot = slot if slot in ("Outer Top", "Inner Top", "Bottom") else "Inner Top"
        if norm_slot == "Outer Top":
            if chosen_arch not in cl.CLOTHING_OUTER_TOPS or (scen_key != "high_school" and chosen_arch in cl.SCHOOL_EXCLUSIVE_ARCHETYPES):
                if scen_key == "high_school":
                    pool = ["blazer", "school_vest", "cardigan"] if is_faculty else [
                        "blazer", "cardigan", "school_vest", "jacket", "hoodie", "duster_coat", "trenchcoat", "raincoat", "winter_coat",
                    ]
                else:
                    pool = list(cl.NON_SCHOOL_CLOTHING_OUTER_TOPS)
                chosen_arch = str(_rng.choice(pool))
            base_data = cl.CLOTHING_OUTER_TOPS[chosen_arch]
        elif norm_slot == "Inner Top":
            if chosen_arch not in cl.CLOTHING_INNER_TOPS or (scen_key != "high_school" and chosen_arch in cl.SCHOOL_EXCLUSIVE_ARCHETYPES):
                if scen_key == "high_school":
                    if is_faculty:
                        pool = ["blouse", "casual_shirt", "sweater"]
                    elif (is_nsfw or allow_revealing) and _rng.random() < 0.40 and not is_male:
                        pool = ["cropped_uniform_top", "unbuttoned_blouse"]
                    else:
                        pool = ["school_uniform_top", "casual_shirt", "blouse", "sweater", "undershirt"]
                else:
                    pool = [k for k in cl.NON_SCHOOL_CLOTHING_INNER_TOPS if not (is_male and k == "dress")]
                chosen_arch = str(_rng.choice(pool))
            elif is_male and chosen_arch == "dress":
                chosen_arch = "tunic"
            base_data = cl.CLOTHING_INNER_TOPS[chosen_arch]
        else:
            if chosen_arch not in cl.CLOTHING_BOTTOMS or (scen_key != "high_school" and chosen_arch in cl.SCHOOL_EXCLUSIVE_ARCHETYPES):
                if scen_key == "high_school":
                    if is_faculty:
                        pool = ["trousers", "slacks"] if is_male else ["slacks", "skirt"]
                    elif (is_nsfw or allow_revealing) and _rng.random() < 0.40 and is_female:
                        pool = ["micro_pleated_skirt"]
                    elif is_female:
                        pool = ["skirt", "slacks", "trousers"]
                    else:
                        pool = ["trousers", "slacks"]
                else:
                    pool = [k for k in cl.NON_SCHOOL_CLOTHING_BOTTOMS if not (is_male and k in ("skirt", "micro_pleated_skirt"))]
                chosen_arch = str(_rng.choice(pool))
            elif is_male and chosen_arch in ("skirt", "micro_pleated_skirt"):
                chosen_arch = "trousers"
            base_data = cl.CLOTHING_BOTTOMS[chosen_arch]

    q_tier = canonicalize_quality_tier(quality_tier)
    magic_enabled = is_magic_enabled_scenario(scenario)
    is_anom = is_anomalous_incursions_scenario(scenario)
    e_tier = "none" if not magic_enabled else canonicalize_enchantment_tier(enchantment_tier)
    comp_dict = copy.deepcopy(dict(components)) if isinstance(components, Mapping) else {}
    comp_ov = extract_component_overrides(comp_dict)

    mods = dict(base_data.get("social_modifiers") or {})
    if q_tier == "masterwork":
        mods["eva"] = int(mods.get("eva", 0)) + 2
    elif q_tier == "fine":
        mods["eva"] = int(mods.get("eva", 0)) + 1
    for s_k in ("cha", "per"):
        if s_k in mods:
            mods[s_k] = max(-1, min(1, int(mods[s_k])))

    genre_names = aff_data.get("archetype_names", {}).get(chosen_arch)
    pattern = str(_rng.choice(genre_names)) if genre_names else chosen_arch.replace("_", " ").title()
    if is_male and "skirt" in pattern.lower():
        pattern = pattern.replace("Skirt", "Trousers").replace("skirt", "trousers")

    social_flags = list(base_data.get("social_flags") or [])
    if norm_slot == "Bottom":
        if has_tail:
            if "tail" not in pattern.lower():
                pattern = f"Tail-Slotted {pattern}"
            if "tail_slotted" not in social_flags:
                social_flags.append("tail_slotted")
        else:
            pattern = pattern.replace("Tail-Slotted ", "").replace("tail-slotted ", "").replace("Tail-slotted ", "")

    ov = CLOTHING_PROFILE_OVERRIDES.get(chosen_arch, {})
    material = str(comp_ov["material_override"] or ov.get("material", "cotton"))
    aff_bonus = QUALITY_AFFINITY_BONUS.get(q_tier, 0)
    stealth_prof, thermal_prof, social_prof = make_profiles(
        noise=max(0, int(ov.get("noise", 0)) + int(comp_ov["noise_delta"])),
        concealment=int(ov.get("concealment", 0)) + int(comp_ov["concealment_delta"]),
        insulation=int(ov.get("insulation", 0)),
        breathability=int(ov.get("breathability", 0)),
        waterproof=bool(ov.get("waterproof", False)),
        hazard_seal=bool(ov.get("hazard_seal", False)),
        style=str(base_data.get("style", "casual")),
        visibility="concealable",
        impression_bonus=aff_bonus,
    )

    meta: Dict[str, Any] = {
        "schema_version": 2,
        "name": str(custom_name).strip() if custom_name else pattern,
        "description": description,
        "slot": norm_slot,
        "item_type": "Clothing",
        "archetype": chosen_arch,
        "quality_tier": q_tier,
        "enchantment_tier": e_tier,
        "dt_model": "additive_v2",
        "base_dt": 0,
        "dt": 0,
        "type_dt": {},
        "social_modifiers": dict(mods),
        "stat_modifiers": dict(mods),
        "social_affinity_bonus": aff_bonus,
        "social_flags": social_flags,
        "traits": {
            "family": "clothing",
            "style": str(base_data.get("style", "casual")),
            "material": material,
            "concealable": True,
            "functional_traits": list(comp_ov["functional_traits"]),
        },
        "components": comp_dict,
        "stealth_profile": stealth_prof,
        "thermal_profile": thermal_prof,
        "social_profile": social_prof,
        "utility_tags": [],
        "enchantment_theme": None,
        "enchantment_affixes": [],
        "signature_passive": None,
        "name_parts": {"pattern": pattern, "material": material.replace("_", " ").title(), "maker": None, "epithet": None},
        "custom_name_locked": bool(custom_name_locked),
        "tags": derive_clothing_tags(style=str(base_data["style"]), social_vibe=social_flags),
    }
    if base_data.get("full_body") is True:
        meta["full_body"] = True

    if is_anom:
        anom_elem: Optional[str] = None
        if e_tier != "none":
            anom_elem = resolve_anomalous_element(enchantment_theme, None, _rng)
            meta["enchantment_theme"] = normalize_theme(enchantment_theme) or normalize_theme(anom_elem) or anom_elem
        meta = apply_anomalous_gear_enrichment(
            meta,
            enchantment_tier=e_tier,
            element=anom_elem,
            force_cursed=force_cursed,
            rng=_rng,
        )
        meta["schema_version"] = 2
        meta["components"] = comp_dict
        meta["custom_name_locked"] = bool(custom_name_locked)
        meta["base_dt"] = 0
        meta["dt"] = 0
        meta["type_dt"] = {}
    elif e_tier != "none" and magic_enabled:
        chosen_theme = normalize_theme(enchantment_theme) or str(_rng.choice(DEFAULT_ENCHANT_THEMES))
        meta["enchantment_theme"] = chosen_theme
        roll_slot_enchantment_affixes(
            slot_key="clothing",
            stat_mods=meta["stat_modifiers"],
            e_tier=e_tier,
            theme=chosen_theme,
            rng_obj=_rng,
            scenario=scenario,
            meta=meta,
        )
        if e_tier == "mythic":
            meta["signature_passive"] = build_signature_passive(chosen_theme, role="warding")

    meta = normalize_dual_tier_metadata(meta, scenario=scenario)
    if not custom_name:
        composed_name, composed_parts = compose_item_name(
            chosen_arch,
            meta["traits"],
            quality_tier=q_tier,
            enchantment_tier=e_tier,
            enchantment_theme=meta.get("enchantment_theme") or meta.get("element"),
            scenario=scenario,
            name_parts=meta.get("name_parts"),
            rng=_rng,
        )
        meta["name"] = composed_name
        meta["name_parts"] = composed_parts
    return meta


def synthesize_undergarment(
    archetype: str | None = None,
    *,
    scenario: dict[str, Any] | str | None = "nsfw_isekai_fantasy",
    slot: str | None = None,
    quality_tier: str = "standard",
    enchantment_tier: str = "none",
    gender: str = "Female",
    is_nsfw: bool = True,
    is_child: bool = False,
    custom_name: str | None = None,
    custom_name_locked: bool = False,
    components: dict[str, Any] | None = None,
    rng: random.Random | None = None,
    description: str = "",
) -> dict[str, Any] | None:
    """Synthesize a strictly NSFW-gated Schema v2 undergarment (`E0 none`, `0 DT`, `{}` combat stats)."""
    from mechanics.items import undergarments as ug

    if not is_nsfw or is_child or not is_nsfw_scenario(scenario):
        return None

    _rng = rng if rng is not None else random
    arch_in = str(archetype or "").strip().lower() or None
    if slot in ("Bra", "Underwear"):
        target_slot = slot
    elif arch_in in ug.BRA_ARCHETYPES or arch_in in ug.LINGERIE_SET_ARCHETYPES:
        target_slot = "Bra"
    else:
        target_slot = "Underwear"

    is_male = is_male_gender(gender)
    if target_slot == "Bra" and is_male:
        return None

    scen_key = ug.normalize_undergarment_scenario(str(scenario or "fantasy"))
    aff_data = ug.SCENARIO_UNDERGARMENT_AFFIXES.get(scen_key, ug.SCENARIO_UNDERGARMENT_AFFIXES["fantasy"])

    is_full_set = False
    if target_slot == "Bra":
        if arch_in and arch_in in ug.LINGERIE_SET_ARCHETYPES:
            chosen_arch = arch_in
            base_data = ug.LINGERIE_SET_ARCHETYPES[chosen_arch]
            is_full_set = True
        elif arch_in and arch_in in ug.BRA_ARCHETYPES:
            chosen_arch = arch_in
            base_data = ug.BRA_ARCHETYPES[chosen_arch]
        else:
            combined = {**ug.BRA_ARCHETYPES, **ug.LINGERIE_SET_ARCHETYPES}
            chosen_arch = str(_rng.choice(list(combined.keys())))
            base_data = combined[chosen_arch]
            is_full_set = bool(base_data.get("full_undergarment_set"))
        item_type = "Bra"
    else:
        if arch_in and arch_in in ug.UNDERWEAR_ARCHETYPES:
            chosen_arch = arch_in
        elif is_male:
            chosen_arch = str(_rng.choice(["cotton_briefs", "boxers"]))
        else:
            chosen_arch = str(_rng.choice([k for k in ug.UNDERWEAR_ARCHETYPES if k != "boxers"]))
        base_data = ug.UNDERWEAR_ARCHETYPES[chosen_arch]
        item_type = "Underwear"

    q_tier = canonicalize_quality_tier(quality_tier)
    aff_bonus = QUALITY_AFFINITY_BONUS.get(q_tier, 0)
    style = str(base_data.get("style") or "casual")
    social_flags = list(base_data.get("social_flags") or [])
    if is_full_set and "full_undergarment_set" not in social_flags:
        social_flags.append("full_undergarment_set")

    genre_names = aff_data.get("archetype_names", {}).get(chosen_arch, [chosen_arch.replace("_", " ").title()])
    pattern = str(_rng.choice(genre_names))
    comp_dict = copy.deepcopy(dict(components)) if isinstance(components, Mapping) else {}
    stealth_prof, thermal_prof, social_prof = make_profiles(
        noise=0,
        concealment=0,
        breathability=1 if style == "athletic" else 0,
        style=style,
        visibility="concealable",
        impression_bonus=aff_bonus,
    )

    meta: Dict[str, Any] = {
        "schema_version": 2,
        "name": str(custom_name).strip() if custom_name else pattern,
        "description": description,
        "slot": target_slot,
        "item_type": item_type,
        "archetype": chosen_arch,
        "quality_tier": q_tier,
        "enchantment_tier": "none",  # Always locked E0
        "is_anomalous": False,
        "dt_model": "additive_v2",
        "base_dt": 0,
        "dt": 0,
        "type_dt": {},
        "stat_modifiers": {},
        "social_modifiers": {},
        "social_affinity_bonus": aff_bonus,
        "social_flags": social_flags,
        "full_undergarment_set": is_full_set,
        "traits": {
            "family": "undergarment",
            "style": style,
            "material": "silk" if "silk" in social_flags else ("lace" if "lace" in social_flags else "cotton"),
            "concealable": True,
            "functional_traits": [],
        },
        "components": comp_dict,
        "stealth_profile": stealth_prof,
        "thermal_profile": thermal_prof,
        "social_profile": social_prof,
        "utility_tags": [],
        "enchantment_theme": None,
        "enchantment_affixes": [],
        "signature_passive": None,
        "name_parts": {"pattern": pattern, "material": style.title(), "maker": None, "epithet": None},
        "custom_name_locked": bool(custom_name_locked),
        "tags": derive_clothing_tags(style=style, social_vibe=social_flags),
    }
    meta = normalize_dual_tier_metadata(meta, scenario=scenario)
    if not custom_name:
        composed_name, composed_parts = compose_item_name(
            chosen_arch,
            meta["traits"],
            quality_tier=q_tier,
            enchantment_tier="none",
            scenario=scenario,
            name_parts=meta.get("name_parts"),
            rng=_rng,
        )
        meta["name"] = composed_name
        meta["name_parts"] = composed_parts
    return meta


def synthesize_accessory(
    archetype: str | None = None,
    *,
    scenario: dict[str, Any] | str | None = "fantasy",
    slot: str = "Accessory 1",
    quality_tier: str = "standard",
    enchantment_tier: str = "none",
    enchantment_theme: str | None = None,
    custom_name: str | None = None,
    custom_name_locked: bool = False,
    components: dict[str, Any] | None = None,
    force_cursed: bool | None = None,
    rng: random.Random | None = None,
    description: str = "",
) -> dict[str, Any]:
    """Synthesize a Schema v2 accessory metadata dict (`base_dt=0`, `type_dt={}`)."""
    from mechanics.items import accessories as acc
    from mechanics.items.equipment.tables import ENCHANTMENT_PREMIUMS, QUALITY_PRICE_MULTIPLIERS

    arch_in = str(archetype or "").strip().lower() or None
    if arch_in == "monocle":
        return synthesize_wearable(
            "Face", "monocle", scenario=scenario, quality_tier=quality_tier,
            enchantment_tier=enchantment_tier, enchantment_theme=enchantment_theme,
            custom_name=custom_name, custom_name_locked=custom_name_locked,
            components=components, force_cursed=force_cursed, rng=rng, description=description,
        )

    _rng = rng if rng is not None else random
    scen_key = acc.normalize_accessory_scenario(str(scenario or "fantasy"))
    is_anom = is_anomalous_incursions_scenario(scenario)
    is_non_combat = (is_non_combat_scenario(scenario) or scen_key == "high_school") and not is_anom
    pool_dict = acc.NON_COMBAT_ACCESSORY_ARCHETYPES if is_non_combat else acc.ACCESSORY_ARCHETYPES

    if arch_in and arch_in in pool_dict:
        chosen_arch = arch_in
    elif arch_in and arch_in in acc.ACCESSORY_ARCHETYPES and not is_non_combat:
        chosen_arch = arch_in
    else:
        matching = list(pool_dict.keys()) if is_non_combat else [a for a, d in pool_dict.items() if d.get("slot") == slot]
        chosen_arch = str(_rng.choice(matching if matching else list(pool_dict.keys())))

    base_data = pool_dict.get(chosen_arch) or acc.ACCESSORY_ARCHETYPES.get(chosen_arch) or next(iter(pool_dict.values()))
    actual_slot = slot if str(slot).startswith("Accessory") else str(base_data.get("slot", "Accessory 1"))

    q_tier = canonicalize_quality_tier(quality_tier)
    q_mult = QUALITY_STAT_MULTIPLIERS.get(q_tier, 1.00)
    magic_enabled = is_magic_enabled_scenario(scenario)
    e_tier = "none" if (not magic_enabled or is_non_combat) else canonicalize_enchantment_tier(enchantment_tier)
    comp_dict = copy.deepcopy(dict(components)) if isinstance(components, Mapping) else {}
    comp_ov = extract_component_overrides(comp_dict)

    stat_mods: Dict[str, Any] = {}
    for k, v in base_data.items():
        if k in ("slot", "tags", "type_dt", "base_dt", "unique_equip") or isinstance(v, bool):
            continue
        raw_key = k[5:] if k.startswith("base_") else k
        if raw_key in ("int", "luck", "luk", "str", "end", "agi"):
            continue
        if isinstance(v, (int, float)):
            if raw_key in ("cha", "per"):
                stat_mods[raw_key] = max(-1, min(1, int(round(v))))
            elif isinstance(v, float):
                stat_mods[raw_key] = round(v * q_mult, 2)
            else:
                stat_mods[raw_key] = int(round(v * q_mult))

    scen_aff = acc.SCENARIO_ACCESSORY_AFFIXES.get(scen_key, acc.SCENARIO_ACCESSORY_AFFIXES["fantasy"])
    genre_names = scen_aff.get("archetype_names", {}).get(chosen_arch, [chosen_arch.replace("_", " ").title()])
    pattern = str(_rng.choice(genre_names))
    material = str(comp_ov["material_override"] or "alloy")
    aff_bonus = QUALITY_AFFINITY_BONUS.get(q_tier, 0)
    stealth_prof, thermal_prof, social_prof = make_profiles(
        noise=0,
        concealment=0,
        style="casual" if is_non_combat else "ornamental",
        visibility="concealable",
        impression_bonus=aff_bonus,
    )
    price = int(round(35 * QUALITY_PRICE_MULTIPLIERS.get(q_tier, 1.0))) + ENCHANTMENT_PREMIUMS.get(e_tier, 0)

    meta: Dict[str, Any] = {
        "schema_version": 2,
        "name": str(custom_name).strip() if custom_name else pattern,
        "description": description,
        "slot": actual_slot,
        "item_type": "Accessory",
        "archetype": chosen_arch,
        "quality_tier": q_tier,
        "enchantment_tier": e_tier,
        "dt_model": "additive_v2",
        "base_dt": 0,
        "dt_contribution": 0,
        "type_dt": {},
        "price": price,
        "social_affinity_bonus": aff_bonus,
        "traits": {
            "family": "accessory",
            "material": material,
            "concealable": True,
            "functional_traits": list(comp_ov["functional_traits"]),
        },
        "components": comp_dict,
        "stealth_profile": stealth_prof,
        "thermal_profile": thermal_prof,
        "social_profile": social_prof,
        "utility_tags": list(ACCESSORY_UTILITY_TAGS.get(chosen_arch) or []),
        "enchantment_theme": None,
        "enchantment_affixes": [],
        "signature_passive": None,
        "name_parts": {"pattern": pattern, "material": material.replace("_", " ").title(), "maker": None, "epithet": None},
        "custom_name_locked": bool(custom_name_locked),
        "stat_modifiers": stat_mods,
        "tags": copy.deepcopy(base_data.get("tags", {})),
    }
    if base_data.get("unique_equip"):
        meta["unique_equip"] = True

    if is_anom and not is_non_combat:
        anom_elem: Optional[str] = None
        if e_tier != "none":
            anom_elem = resolve_anomalous_element(enchantment_theme, None, _rng)
            meta["enchantment_theme"] = normalize_theme(enchantment_theme) or normalize_theme(anom_elem) or anom_elem
        meta = apply_anomalous_gear_enrichment(
            meta,
            enchantment_tier=e_tier,
            element=anom_elem,
            force_cursed=force_cursed,
            rng=_rng,
        )
        meta["schema_version"] = 2
        meta["components"] = comp_dict
        meta["custom_name_locked"] = bool(custom_name_locked)
        meta["base_dt"] = 0
        meta["dt_contribution"] = 0
        meta["type_dt"] = {}
    elif e_tier != "none" and magic_enabled and not is_non_combat:
        chosen_theme = normalize_theme(enchantment_theme) or str(_rng.choice(DEFAULT_ENCHANT_THEMES))
        meta["enchantment_theme"] = chosen_theme
        roll_slot_enchantment_affixes(
            slot_key="accessory",
            stat_mods=meta["stat_modifiers"],
            e_tier=e_tier,
            theme=chosen_theme,
            rng_obj=_rng,
            scenario=scenario,
            meta=meta,
        )
        if e_tier == "mythic":
            meta["signature_passive"] = build_signature_passive(chosen_theme, role="warding")

    meta = normalize_dual_tier_metadata(meta, scenario=scenario)
    if not custom_name:
        composed_name, composed_parts = compose_item_name(
            chosen_arch,
            meta["traits"],
            quality_tier=q_tier,
            enchantment_tier=e_tier,
            enchantment_theme=meta.get("enchantment_theme") or meta.get("element"),
            scenario=scenario,
            name_parts=meta.get("name_parts"),
            rng=_rng,
        )
        meta["name"] = composed_name
        meta["name_parts"] = composed_parts
    return meta
