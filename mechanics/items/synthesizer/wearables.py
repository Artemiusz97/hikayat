"""Armor, shield, and combat wearable synthesis submodule (Layer 2 — Schema v2)."""
from __future__ import annotations

import copy
import random
from typing import Any, Dict, List, Mapping, Optional

from content.scenario_data import (
    is_anomalous_incursions_scenario,
    is_magic_enabled_scenario,
    is_non_combat_scenario,
)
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
    ARMOR_PROFILES,
    DEFAULT_ENCHANT_THEMES,
    FACEWEAR_PROFILES,
    GLOVE_PROFILES,
    HEADWEAR_PROFILES,
    SHIELD_PROFILES,
    SHOE_PROFILES,
    apply_defensive_affix_effects,
    build_signature_passive,
    carry_bonus_for_quality,
    extract_component_overrides,
    make_profiles,
    normalize_theme,
    resolve_anomalous_element,
    roll_slot_enchantment_affixes,
)


def _scale_stat_mods(raw_mods: Mapping[str, Any], q_mult: float) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in raw_mods.items():
        if str(k).lower() in ("str", "str_", "per", "per_", "end", "end_", "cha", "int", "int_", "agi", "luk", "luck"):
            continue
        if k in ("blind_immune", "gas_immune"):
            if v:
                out[k] = 1
        elif isinstance(v, bool):
            continue
        elif isinstance(v, float):
            out[k] = round(v * q_mult, 2)
        elif isinstance(v, int):
            out[k] = int(round(v * q_mult))
        else:
            out[k] = v
    return out


def _apply_wearable_magic(
    meta: Dict[str, Any],
    *,
    slot_key: str,
    scenario: dict[str, Any] | str | None,
    e_tier: str,
    enchantment_theme: str | None,
    force_cursed: bool | None,
    comp_dict: Dict[str, Any],
    custom_name_locked: bool,
    rng_obj: Any,
) -> Dict[str, Any]:
    magic_enabled = is_magic_enabled_scenario(scenario)
    is_anom = is_anomalous_incursions_scenario(scenario)
    if is_anom:
        anom_elem: Optional[str] = None
        if e_tier != "none":
            anom_elem = resolve_anomalous_element(enchantment_theme, None, rng_obj)
            meta["enchantment_theme"] = normalize_theme(enchantment_theme) or normalize_theme(anom_elem) or anom_elem
        meta = apply_anomalous_gear_enrichment(
            meta,
            enchantment_tier=e_tier,
            element=anom_elem,
            force_cursed=force_cursed,
            rng=rng_obj,
        )
        meta["schema_version"] = 2
        meta["components"] = comp_dict
        meta["custom_name_locked"] = bool(custom_name_locked)
        return meta

    if e_tier != "none" and magic_enabled:
        chosen_theme = normalize_theme(enchantment_theme) or str(rng_obj.choice(DEFAULT_ENCHANT_THEMES))
        meta["enchantment_theme"] = chosen_theme
        stat_mods = meta.setdefault("stat_modifiers", {})
        roll_slot_enchantment_affixes(
            slot_key=slot_key,
            stat_mods=stat_mods,
            e_tier=e_tier,
            theme=chosen_theme,
            rng_obj=rng_obj,
            scenario=scenario,
            meta=meta,
        )
        if slot_key in ("armor", "shield", "head", "face", "gloves", "shoes"):
            apply_defensive_affix_effects(meta, stat_mods)
        if e_tier == "mythic":
            role = "warding" if slot_key in ("clothing", "accessory") else "wearable"
            meta["signature_passive"] = build_signature_passive(chosen_theme, role=role)
    return meta


def synthesize_armor(
    archetype: str | None = None,
    *,
    scenario: dict[str, Any] | str | None = "fantasy",
    slot: str = "Armor",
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
    """Synthesize a Schema v2 armor metadata dict with single-source quality_mult scaling."""
    from mechanics.items.armors import ARMOR_ARCHETYPES, SCENARIO_ARMOR_AFFIXES, normalize_armor_scenario

    _rng = rng if rng is not None else random
    combat_pool = [k for k in ARMOR_ARCHETYPES if k != "clothes"]
    arch = str(archetype or "").strip().lower()
    if arch not in ARMOR_ARCHETYPES:
        arch = str(_rng.choice(combat_pool))
    base_data = ARMOR_ARCHETYPES[arch]
    prof = ARMOR_PROFILES.get(arch, ARMOR_PROFILES["leather"])

    q_tier = canonicalize_quality_tier(quality_tier)
    q_mult = QUALITY_STAT_MULTIPLIERS.get(q_tier, 1.00)
    magic_enabled = is_magic_enabled_scenario(scenario)
    e_tier = "none" if not magic_enabled else canonicalize_enchantment_tier(enchantment_tier)
    comp_dict = copy.deepcopy(dict(components)) if isinstance(components, Mapping) else {}
    legacy_comp_dict = {k: v for k, v in comp_dict.items() if k != "mods"}
    comp_ov = extract_component_overrides(legacy_comp_dict)

    base_dt = int(round(int(base_data.get("base_dt", 0)) * q_mult))
    base_magic_dt = int(round(int(base_data.get("base_magic_dt", 0)) * q_mult))
    type_dt = {k: int(round(v * q_mult)) for k, v in (base_data.get("type_dt") or {}).items()}
    init_mod = int(base_data.get("init_mod", 0)) + int(comp_ov["init_delta"])
    base_eva = int(base_data.get("base_eva", 0)) + int(comp_ov["eva_delta"])
    stagger_resist = float(base_data.get("stagger_resist", 0.0))

    stat_mods: Dict[str, Any] = _scale_stat_mods(base_data.get("stat_modifiers") or {}, q_mult)
    if base_dt > 0:
        stat_mods["base_dt"] = base_dt
    if base_eva != 0 or "base_eva" in base_data:
        stat_mods["eva"] = base_eva
    if init_mod != 0:
        stat_mods["init_mod"] = init_mod

    mp_regen_table = base_data.get("mp_regen_by_tier")
    mp_regen_val = 0
    if isinstance(mp_regen_table, Mapping):
        if q_tier == "masterwork":
            mp_regen_val = int(mp_regen_table.get(1, 3))
        elif q_tier == "fine":
            mp_regen_val = int(mp_regen_table.get(2, 2))
        else:
            mp_regen_val = int(mp_regen_table.get(3, 1))
        if mp_regen_val > 0:
            stat_mods["mp_regen"] = mp_regen_val

    scen_key = normalize_armor_scenario(str(scenario or "fantasy"))
    scen_aff = SCENARIO_ARMOR_AFFIXES.get(scen_key, SCENARIO_ARMOR_AFFIXES["fantasy"])
    genre_names = scen_aff.get("archetype_names", {}).get(arch, [arch.replace("_", " ").title()])
    pattern = str(_rng.choice(genre_names))
    material = str(comp_ov["material_override"] or prof["material"])

    stealth_prof, thermal_prof, social_prof = make_profiles(
        noise=max(0, int(prof["noise"]) + int(comp_ov["noise_delta"])),
        concealment=int(prof["concealment"]) + int(comp_ov["concealment_delta"]),
        insulation=int(prof["insulation"]),
        breathability=int(prof["breathability"]),
        waterproof=bool(prof["waterproof"]),
        hazard_seal=bool(prof["hazard_seal"]),
        style=str(prof["style"]),
        visibility=str(prof["visibility"]),
        impression_bonus=0 if prof["visibility"] == "overt_heavy" else QUALITY_AFFINITY_BONUS.get(q_tier, 0),
    )

    meta: Dict[str, Any] = {
        "schema_version": 2,
        "name": str(custom_name).strip() if custom_name else pattern,
        "description": description,
        "slot": slot or "Armor",
        "item_type": "Armor",
        "archetype": arch,
        "armor_type": str(base_data.get("armor_type", "light")),
        "coverage": str(base_data.get("coverage", "standard")),
        "protection_types": list(base_data.get("protection_types", ["physical"])),
        "quality_tier": q_tier,
        "enchantment_tier": e_tier,
        "dt_model": "additive_v2",
        "base_dt": base_dt,
        "base_magic_dt": base_magic_dt,
        "type_dt": type_dt,
        "base_eva": base_eva,
        "init_mod": init_mod,
        "stagger_resist": stagger_resist,
        "traits": {
            "family": "armor",
            "armor_type": str(base_data.get("armor_type", "light")),
            "coverage": str(base_data.get("coverage", "standard")),
            "material": material,
            "concealable": prof["visibility"] == "concealable",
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
        "stat_modifiers": stat_mods,
        "tags": copy.deepcopy(base_data.get("tags", {})),
    }
    if mp_regen_val > 0:
        meta["mp_regen"] = mp_regen_val
    if base_data.get("sealed_helmet") is not None:
        meta["sealed_helmet"] = bool(base_data["sealed_helmet"])

    meta = _apply_wearable_magic(
        meta,
        slot_key="armor",
        scenario=scenario,
        e_tier=e_tier,
        enchantment_theme=enchantment_theme,
        force_cursed=force_cursed,
        comp_dict=comp_dict,
        custom_name_locked=custom_name_locked,
        rng_obj=_rng,
    )
    meta = normalize_dual_tier_metadata(meta, scenario=scenario)
    if not comp_dict and not custom_name and not custom_name_locked:
        from mechanics.items.mods import roll_preinstalled_mods

        meta = roll_preinstalled_mods(meta, scenario, quality_tier=q_tier, is_loot=True, rng=_rng)
    if not custom_name:
        composed_name, composed_parts = compose_item_name(
            arch,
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


def synthesize_shield(
    archetype: str | None = None,
    *,
    scenario: dict[str, Any] | str | None = "fantasy",
    slot: str = "Shield",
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
    """Synthesize a Schema v2 shield or non-combat carry bag metadata dict."""
    from mechanics.items.shields import (
        NON_COMBAT_SHIELD_ARCHETYPES,
        SCENARIO_SHIELD_AFFIXES,
        SHIELD_ARCHETYPES,
        normalize_shield_scenario,
    )

    _rng = rng if rng is not None else random
    scen_key = normalize_shield_scenario(str(scenario or "fantasy"))
    is_anom = is_anomalous_incursions_scenario(scenario)
    is_non_combat = (is_non_combat_scenario(scenario) or scen_key == "high_school") and not is_anom
    pool_dict = NON_COMBAT_SHIELD_ARCHETYPES if is_non_combat else SHIELD_ARCHETYPES

    arch_in = str(archetype or "").strip().lower()
    if arch_in in NON_COMBAT_SHIELD_ARCHETYPES:
        arch = arch_in
        base_data = NON_COMBAT_SHIELD_ARCHETYPES[arch]
        is_bag_item = True
    elif arch_in in SHIELD_ARCHETYPES and not is_non_combat:
        arch = arch_in
        base_data = SHIELD_ARCHETYPES[arch]
        is_bag_item = False
    else:
        arch = str(_rng.choice(list(pool_dict.keys())))
        base_data = pool_dict[arch]
        is_bag_item = arch in NON_COMBAT_SHIELD_ARCHETYPES

    prof = SHIELD_PROFILES.get(arch, SHIELD_PROFILES["heater_shield"])
    q_tier = canonicalize_quality_tier(quality_tier)
    q_mult = QUALITY_STAT_MULTIPLIERS.get(q_tier, 1.00)
    magic_enabled = is_magic_enabled_scenario(scenario)
    e_tier = "none" if (not magic_enabled or is_non_combat) else canonicalize_enchantment_tier(enchantment_tier)
    comp_dict = copy.deepcopy(dict(components)) if isinstance(components, Mapping) else {}
    legacy_comp_dict = {k: v for k, v in comp_dict.items() if k != "mods"}
    comp_ov = extract_component_overrides(legacy_comp_dict)

    base_dt = 0 if is_bag_item else int(round(int(base_data.get("base_dt", 0)) * q_mult))
    base_magic_dt = 0 if is_bag_item else int(round(int(base_data.get("base_magic_dt", 0)) * q_mult))
    type_dt = {} if is_bag_item else {k: int(round(v * q_mult)) for k, v in (base_data.get("type_dt") or {}).items()}
    raw_block = int(base_data.get("block_chance", 0))
    if is_bag_item or raw_block <= 0:
        block_chance = 0
    else:
        q_block = 10 if q_tier == "masterwork" else (5 if q_tier == "fine" else 0)
        block_chance = max(5, raw_block + q_block)

    init_mod = int(base_data.get("init_mod", 0)) + int(comp_ov["init_delta"])
    base_eva = int(base_data.get("base_eva", 0)) + int(comp_ov["eva_delta"])
    stat_mods = _scale_stat_mods(base_data.get("stat_modifiers") or {}, 1.0 if is_bag_item else q_mult)
    if base_dt > 0:
        stat_mods["base_dt"] = base_dt
    if "base_eva" in base_data and "eva" not in stat_mods:
        stat_mods["eva"] = base_eva
    if init_mod != 0:
        stat_mods["init_mod"] = init_mod

    utility_tags: List[str] = list(prof.get("utility_tags") or [])
    if prof.get("carry_bag"):
        utility_tags.append(f"carry_bonus:{carry_bonus_for_quality(q_tier)}")

    scen_aff = SCENARIO_SHIELD_AFFIXES.get(scen_key, SCENARIO_SHIELD_AFFIXES["fantasy"])
    genre_names = scen_aff.get("archetype_names", {}).get(arch, [arch.replace("_", " ").title()])
    pattern = str(_rng.choice(genre_names))
    material = str(comp_ov["material_override"] or prof["material"])

    stealth_prof, thermal_prof, social_prof = make_profiles(
        noise=max(0, int(prof["noise"]) + int(comp_ov["noise_delta"])),
        concealment=int(prof["concealment"]) + int(comp_ov["concealment_delta"]),
        style=str(prof["style"]),
        visibility=str(prof["visibility"]),
        impression_bonus=QUALITY_AFFINITY_BONUS.get(q_tier, 0) if is_bag_item else 0,
    )

    meta: Dict[str, Any] = {
        "schema_version": 2,
        "name": str(custom_name).strip() if custom_name else pattern,
        "description": description,
        "slot": slot or "Shield",
        "item_type": "Shield",
        "archetype": arch,
        "mass": str(base_data.get("mass", "light")),
        "handedness": str(base_data.get("handedness", "1H")),
        "quality_tier": q_tier,
        "enchantment_tier": e_tier,
        "block_chance": block_chance,
        "block_reduction": float(base_data.get("block_reduction", 0.40 if block_chance > 0 else 0.0)),
        "defend_dt_bonus": 0 if is_bag_item else int(base_data.get("defend_dt_bonus", 0)),
        "defend_block_bonus": 0 if is_bag_item else int(base_data.get("defend_block_bonus", 0)),
        "init_mod": init_mod,
        "dt_model": "additive_v2",
        "base_dt": base_dt,
        "base_magic_dt": base_magic_dt,
        "dt_contribution": base_dt,
        "base_eva": base_eva,
        "type_dt": type_dt,
        "traits": {
            "family": "bag" if is_bag_item else "shield",
            "mass": str(base_data.get("mass", "light")),
            "handedness": str(base_data.get("handedness", "1H")),
            "material": material,
            "concealable": prof["visibility"] == "concealable",
            "functional_traits": list(comp_ov["functional_traits"]),
        },
        "components": comp_dict,
        "stealth_profile": stealth_prof,
        "thermal_profile": thermal_prof,
        "social_profile": social_prof,
        "utility_tags": utility_tags,
        "enchantment_theme": None,
        "enchantment_affixes": [],
        "signature_passive": None,
        "name_parts": {"pattern": pattern, "material": material.replace("_", " ").title(), "maker": None, "epithet": None},
        "custom_name_locked": bool(custom_name_locked),
        "stat_modifiers": stat_mods,
        "tags": copy.deepcopy(base_data.get("tags", {})),
    }
    if is_bag_item and is_non_combat:
        meta["is_narrative"] = True
        meta["is_cosmetic"] = True
    if is_bag_item:
        if e_tier != "none" and magic_enabled:
            meta = _apply_wearable_magic(
                meta,
                slot_key="clothing",
                scenario=scenario,
                e_tier=e_tier,
                enchantment_theme=enchantment_theme,
                force_cursed=force_cursed,
                comp_dict=comp_dict,
                custom_name_locked=custom_name_locked,
                rng_obj=_rng,
            )
            meta["base_dt"] = 0
            meta["base_magic_dt"] = 0
            meta["dt"] = 0
            meta["dt_contribution"] = 0
            meta["type_dt"] = {}
            meta["block_chance"] = 0
    else:
        meta = _apply_wearable_magic(
            meta,
            slot_key="shield",
            scenario=scenario,
            e_tier=e_tier,
            enchantment_theme=enchantment_theme,
            force_cursed=force_cursed,
            comp_dict=comp_dict,
            custom_name_locked=custom_name_locked,
            rng_obj=_rng,
        )
    meta = normalize_dual_tier_metadata(meta, scenario=scenario)
    if not comp_dict and not custom_name and not custom_name_locked:
        from mechanics.items.mods import roll_preinstalled_mods

        meta = roll_preinstalled_mods(meta, scenario, quality_tier=q_tier, is_loot=True, rng=_rng)
    if not custom_name:
        composed_name, composed_parts = compose_item_name(
            arch,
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


def synthesize_wearable(
    slot: str,
    archetype: str | None = None,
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
    description: str = "",
) -> dict[str, Any]:
    """Synthesize a Schema v2 wearable (`Armor`, `Shield`, `Head`, `Face`, `Gloves`, `Shoes`)."""
    slot_low = str(slot or "Head").strip().lower()
    if slot_low in ("armor", "body", "chest"):
        return synthesize_armor(
            archetype, scenario=scenario, slot="Armor", quality_tier=quality_tier,
            enchantment_tier=enchantment_tier, enchantment_theme=enchantment_theme,
            custom_name=custom_name, custom_name_locked=custom_name_locked,
            components=components, force_cursed=force_cursed, rng=rng, description=description,
        )
    if slot_low == "shield":
        return synthesize_shield(
            archetype, scenario=scenario, slot="Shield", quality_tier=quality_tier,
            enchantment_tier=enchantment_tier, enchantment_theme=enchantment_theme,
            custom_name=custom_name, custom_name_locked=custom_name_locked,
            components=components, force_cursed=force_cursed, rng=rng, description=description,
        )

    from mechanics.items import facewear, gloves, headwear, shoes

    arch_in = str(archetype or "").strip().lower()
    if slot_low in ("head", "headwear", "helmet") and arch_in in headwear.MIGRATED_FACEWEAR_ARCHETYPES:
        slot_low = "face"

    _rng = rng if rng is not None else random
    is_anom = is_anomalous_incursions_scenario(scenario)
    if slot_low in ("face", "facewear", "eyewear", "mask", "goggles"):
        canon_slot, item_type, slot_key = "Face", "Facewear", "face"
        full_pool, nc_pool = facewear.FACEWEAR_ARCHETYPES, facewear.NON_COMBAT_FACEWEAR_ARCHETYPES
        aff_map = facewear.SCENARIO_FACEWEAR_AFFIXES
        scen_key = facewear.normalize_facewear_scenario(str(scenario or "fantasy"))
        prof_map = FACEWEAR_PROFILES
    elif slot_low in ("gloves", "glove", "hands", "gauntlets"):
        canon_slot, item_type, slot_key = "Gloves", "Gloves", "gloves"
        full_pool, nc_pool = gloves.GLOVE_ARCHETYPES, gloves.NON_COMBAT_GLOVE_ARCHETYPES
        aff_map = gloves.SCENARIO_GLOVES_AFFIXES
        scen_key = gloves.normalize_gloves_scenario(str(scenario or "fantasy"))
        prof_map = GLOVE_PROFILES
    elif slot_low in ("shoes", "boots", "feet", "footwear"):
        canon_slot, item_type, slot_key = "Shoes", "Shoes", "shoes"
        full_pool, nc_pool = shoes.SHOE_ARCHETYPES, shoes.NON_COMBAT_SHOE_ARCHETYPES
        aff_map = shoes.SCENARIO_SHOES_AFFIXES
        scen_key = shoes.normalize_shoes_scenario(str(scenario or "fantasy"))
        prof_map = SHOE_PROFILES
    else:
        canon_slot, item_type, slot_key = "Head", "Headwear", "head"
        full_pool, nc_pool = headwear.HEADWEAR_ARCHETYPES, headwear.NON_COMBAT_HEADWEAR_ARCHETYPES
        aff_map = headwear.SCENARIO_HEADWEAR_AFFIXES
        scen_key = headwear.normalize_headwear_scenario(str(scenario or "fantasy"))
        prof_map = HEADWEAR_PROFILES

    is_non_combat = (is_non_combat_scenario(scenario) or scen_key == "high_school") and not is_anom
    pick_pool = nc_pool if is_non_combat else full_pool
    if arch_in in pick_pool:
        arch = arch_in
    elif arch_in in full_pool and not is_non_combat:
        arch = arch_in
    else:
        arch = str(_rng.choice(list(pick_pool.keys())))

    base_data = full_pool[arch]
    prof = prof_map.get(arch, {})
    q_tier = canonicalize_quality_tier(quality_tier)
    q_mult = QUALITY_STAT_MULTIPLIERS.get(q_tier, 1.00)
    magic_enabled = is_magic_enabled_scenario(scenario)
    e_tier = "none" if (not magic_enabled or is_non_combat) else canonicalize_enchantment_tier(enchantment_tier)
    comp_dict = copy.deepcopy(dict(components)) if isinstance(components, Mapping) else {}
    legacy_comp_dict = {k: v for k, v in comp_dict.items() if k != "mods"}
    comp_ov = extract_component_overrides(legacy_comp_dict)

    base_dt_raw = int(base_data.get("base_dt", 0) or 0)
    base_magic_dt_raw = int(base_data.get("base_magic_dt", 0) or 0)
    base_dt = int(round(base_dt_raw * q_mult)) if (base_dt_raw > 0 and not is_non_combat) else 0
    base_magic_dt = int(round(base_magic_dt_raw * q_mult)) if (base_magic_dt_raw > 0 and not is_non_combat) else 0
    type_dt = (
        {k: int(round(v * q_mult)) for k, v in (base_data.get("type_dt") or {}).items()}
        if (base_dt > 0 or base_magic_dt > 0)
        else {}
    )
    stat_mods = _scale_stat_mods(base_data.get("stat_modifiers") or {}, q_mult)
    if base_dt > 0:
        stat_mods["base_dt"] = base_dt

    scen_aff = aff_map.get(scen_key, aff_map["fantasy"])
    genre_names = scen_aff.get("archetype_names", {}).get(arch, [arch.replace("_", " ").title()])
    pattern = str(_rng.choice(genre_names))
    material = str(comp_ov["material_override"] or prof.get("material", "cloth"))
    armor_type = str(base_data.get("armor_type", "unarmored"))
    default_vis = "concealable" if base_dt == 0 else ("overt_heavy" if armor_type == "heavy" else "overt_light")
    visibility = str(prof.get("visibility", default_vis))

    stealth_prof, thermal_prof, social_prof = make_profiles(
        noise=max(0, int(prof.get("noise", 0)) + int(comp_ov["noise_delta"])),
        concealment=int(prof.get("concealment", 0)) + int(comp_ov["concealment_delta"]),
        insulation=int(prof.get("insulation", 0)),
        breathability=int(prof.get("breathability", 0)),
        waterproof=bool(prof.get("waterproof", False)),
        hazard_seal=bool(prof.get("hazard_seal", False)),
        style=str(prof.get("style", "casual")),
        visibility=visibility,
        impression_bonus=QUALITY_AFFINITY_BONUS.get(q_tier, 0) if visibility == "concealable" else 0,
    )

    meta: Dict[str, Any] = {
        "schema_version": 2,
        "name": str(custom_name).strip() if custom_name else pattern,
        "description": description,
        "slot": canon_slot,
        "item_type": item_type,
        "archetype": arch,
        "mass": str(base_data.get("mass", "light")),
        "handedness": str(base_data.get("handedness", "Versatile")),
        "armor_type": armor_type,
        "quality_tier": q_tier,
        "enchantment_tier": e_tier,
        "dt_model": "additive_v2",
        "base_dt": base_dt,
        "base_magic_dt": base_magic_dt,
        "type_dt": type_dt,
        "traits": {
            "family": slot_key,
            "armor_type": armor_type,
            "mass": str(base_data.get("mass", "light")),
            "material": material,
            "concealable": visibility == "concealable",
            "functional_traits": list(comp_ov["functional_traits"]),
        },
        "components": comp_dict,
        "stealth_profile": stealth_prof,
        "thermal_profile": thermal_prof,
        "social_profile": social_prof,
        "utility_tags": list(prof.get("utility_tags") or []),
        "enchantment_theme": None,
        "enchantment_affixes": [],
        "signature_passive": None,
        "name_parts": {"pattern": pattern, "material": material.replace("_", " ").title(), "maker": None, "epithet": None},
        "custom_name_locked": bool(custom_name_locked),
        "stat_modifiers": stat_mods,
        "tags": copy.deepcopy(base_data.get("tags", {})),
    }
    if base_data.get("enclosed") is not None:
        meta["enclosed"] = bool(base_data["enclosed"])

    if not is_non_combat and (base_dt > 0 or e_tier != "none"):
        meta = _apply_wearable_magic(
            meta,
            slot_key=slot_key,
            scenario=scenario,
            e_tier=e_tier,
            enchantment_theme=enchantment_theme,
            force_cursed=force_cursed,
            comp_dict=comp_dict,
            custom_name_locked=custom_name_locked,
            rng_obj=_rng,
        )
    meta = normalize_dual_tier_metadata(meta, scenario=scenario)
    if not comp_dict and not custom_name and not custom_name_locked:
        from mechanics.items.mods import roll_preinstalled_mods

        meta = roll_preinstalled_mods(meta, scenario, quality_tier=q_tier, is_loot=True, rng=_rng)
    if not custom_name:
        composed_name, composed_parts = compose_item_name(
            arch,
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
