from __future__ import annotations

import copy
import json
from typing import Any, Mapping, Sequence

ITEM_PREFIX = "[ITEM_JSON]"
ENVELOPE_PREFIXES: tuple[str, ...] = (
    "[ITEM_JSON]",
    "[GEAR_JSON]",
    "[CONSUMABLE_JSON]",
    "[SPELLBOOK_JSON]",
)


def _extract_tag_set(raw: Any) -> set[str]:
    tags: set[str] = set()
    src = raw
    if isinstance(src, str) and src.strip().startswith(("{", "[")):
        try:
            src = json.loads(src)
        except (ValueError, TypeError):
            pass
    if isinstance(src, Mapping):
        for val in src.values():
            if isinstance(val, (list, tuple, set)):
                tags.update(str(v).strip().lower() for v in val if str(v).strip())
            elif isinstance(val, str) and val.strip():
                tags.add(val.strip().lower())
    elif isinstance(src, (list, tuple, set)):
        tags.update(str(v).strip().lower() for v in src if str(v).strip())
    elif isinstance(src, str) and src.strip():
        tags.add(src.strip().lower())
    return tags


def _append_tag(meta: dict[str, Any], tag: str) -> None:
    clean_tag = str(tag or "").strip()
    if not clean_tag:
        return
    clean_low = clean_tag.lower()
    raw_tags = meta.get("tags")
    if raw_tags is None:
        meta["tags"] = [clean_tag]
        return
    if isinstance(raw_tags, list):
        if clean_low not in {str(t).strip().lower() for t in raw_tags if str(t).strip()}:
            raw_tags.append(clean_tag)
        return
    if isinstance(raw_tags, (tuple, set)):
        existing = list(raw_tags)
        if clean_low not in {str(t).strip().lower() for t in existing if str(t).strip()}:
            existing.append(clean_tag)
        meta["tags"] = existing
        return
    if isinstance(raw_tags, dict):
        if clean_low in _extract_tag_set(raw_tags):
            return
        bucket = raw_tags.get("seasonal")
        if isinstance(bucket, list):
            bucket.append(clean_tag)
        else:
            raw_tags["seasonal"] = [clean_tag]


_EQUIPMENT_SLOTS: frozenset[str] = frozenset({
    "main weapon", "off-hand weapon", "weapon", "shield", "armor",
    "head", "face", "gloves", "shoes", "outer top", "inner top", "top",
    "bottom", "bra", "underwear", "lingerie", "outerwear",
    "accessory", "accessory 1", "accessory 2", "accessory 3", "accessory 4", "accessory 5",
})

_EQUIPMENT_TYPES: frozenset[str] = frozenset({
    "weapon", "main weapon", "off-hand weapon", "shield", "armor",
    "head", "headwear", "helmet", "face", "facewear", "eyewear", "mask",
    "gloves", "handwear", "shoes", "footwear", "clothing",
    "outer top", "inner top", "top", "bottom", "outerwear",
    "bra", "underwear", "lingerie", "accessory", "gear",
})

_NON_EQUIPMENT_TYPES: frozenset[str] = frozenset({
    "consumable", "potion", "food", "drink", "spellbook", "key item", "quest",
})

_ALWAYS_MAGIC_RES_KEYS: frozenset[str] = frozenset({
    "magic_dt", "magic_dr", "magical_res", "magic_res", "omni_res",
    "holy_res", "dark_res", "aether_res", "arcane_res",
    "earth_res", "water_res", "wind_res",
})

_CONDITIONAL_ELEM_RES_KEYS: frozenset[str] = frozenset({
    "fire_res", "ice_res", "shock_res", "poison_res", "energy_res",
})

_FANTASY_DAMAGE_KEYS: frozenset[str] = frozenset({
    "holy", "dark", "aether", "arcane", "ice", "water", "wind", "earth",
})

_MAGIC_TYPE_DT_KEYS: frozenset[str] = frozenset({
    "magical", "holy", "dark", "aether", "arcane", "ice", "water", "wind", "earth",
})


def _lookup_innate_wearable_mods(arch: str, slot_low: str) -> Mapping[str, Any]:
    if not arch:
        return {}
    if slot_low == "armor":
        from mechanics.items.armors import ARMOR_ARCHETYPES
        return (ARMOR_ARCHETYPES.get(arch) or {}).get("stat_modifiers") or {}
    if slot_low == "shield":
        from mechanics.items.shields import SHIELD_ARCHETYPES
        return (SHIELD_ARCHETYPES.get(arch) or {}).get("stat_modifiers") or {}
    if slot_low == "head":
        from mechanics.items.headwear import HEADWEAR_ARCHETYPES
        return (HEADWEAR_ARCHETYPES.get(arch) or {}).get("stat_modifiers") or {}
    if slot_low == "face":
        from mechanics.items.facewear import FACEWEAR_ARCHETYPES
        return (FACEWEAR_ARCHETYPES.get(arch) or {}).get("stat_modifiers") or {}
    if slot_low == "gloves":
        from mechanics.items.gloves import GLOVE_ARCHETYPES
        return (GLOVE_ARCHETYPES.get(arch) or {}).get("stat_modifiers") or {}
    if slot_low == "shoes":
        from mechanics.items.shoes import SHOE_ARCHETYPES
        return (SHOE_ARCHETYPES.get(arch) or {}).get("stat_modifiers") or {}
    return {}


def _strip_magical_properties_non_magic(
    out: dict[str, Any],
    *,
    is_weapon: bool,
    slot_low: str,
    raw_arch: str,
) -> None:
    """Strip magical enchantments/affixes/spells in non-magical scenarios while preserving tech damage types."""
    had_magic_conv = bool(
        out.get("elem_convert_type")
        or out.get("elem_convert_pct")
        or out.get("is_anomalous")
        or out.get("enchantment_theme")
        or out.get("element")
    )
    out["is_anomalous"] = False
    out["enchantment_theme"] = None
    out["signature_passive"] = None

    for top_k in (
        "granted_spell", "granted_spell_id", "elem_convert_type", "elem_convert_pct",
        "element", "anomalous_passives", "is_cursed_relic", "cursed_drawback",
        "omni_res", "holy_res", "dark_res", "aether_res", "magic_dt", "magic_dr",
        "magical_res", "magic_res",
    ):
        out.pop(top_k, None)

    innate_mods = _lookup_innate_wearable_mods(raw_arch, slot_low)
    for mod_key in ("stat_modifiers", "social_modifiers"):
        mods = out.get(mod_key)
        if not isinstance(mods, dict):
            continue
        for k in list(mods.keys()):
            k_low = str(k).strip().lower()
            if k_low.endswith("_convert") or k_low.endswith("_atk") or k_low in _ALWAYS_MAGIC_RES_KEYS:
                if k_low.endswith("_convert"):
                    had_magic_conv = True
                mods.pop(k, None)
            elif k_low in _CONDITIONAL_ELEM_RES_KEYS and k_low not in innate_mods:
                mods.pop(k, None)

    if isinstance(out.get("type_dt"), dict):
        for k in list(out["type_dt"].keys()):
            if str(k).strip().lower() in _MAGIC_TYPE_DT_KEYS:
                out["type_dt"].pop(k, None)

    if is_weapon:
        from mechanics.items.synthesizer.matrices import WEAPON_ARCHETYPE_ALIASES, WEAPON_TRAIT_SPECS

        canon_arch = WEAPON_ARCHETYPE_ALIASES.get(raw_arch, raw_arch)
        w_spec = WEAPON_TRAIT_SPECS.get(canon_arch)
        if w_spec:
            inherent_dmg = str(w_spec.get("damage_type") or "physical").lower()
        else:
            proj_t = str(out.get("projectile_type") or "").lower()
            if proj_t == "energy_cell":
                inherent_dmg = "energy"
            elif proj_t == "explosive_ordnance":
                inherent_dmg = "explosive"
            elif proj_t in ("pistol_round", "rifle_round", "scatter_shot", "high_caliber_round"):
                inherent_dmg = "ballistic"
            else:
                inherent_dmg = "physical"

        dmg_types = out.get("damage_types")
        if isinstance(dmg_types, dict):
            dmg_keys = {str(k).strip().lower() for k in dmg_types}
            if had_magic_conv or bool(dmg_keys & _FANTASY_DAMAGE_KEYS):
                out["damage_types"] = {inherent_dmg: 1.0}
                if isinstance(out.get("attack_profiles"), dict):
                    for prof in out["attack_profiles"].values():
                        if isinstance(prof, dict) and prof.get("damage_model") != "melee_mult":
                            prof["damage_type"] = inherent_dmg

    if isinstance(out.get("tags"), dict) and isinstance(out["tags"].get("special_traits"), list):
        out["tags"]["special_traits"] = [
            t for t in out["tags"]["special_traits"]
            if str(t).strip().lower() not in ("elemental", "anomalous")
            and not str(t).strip().lower().startswith("elem_")
        ]


def _heal_v2_profiles(
    out: dict[str, Any],
    item_map: Mapping[str, Any],
    *,
    q_tier: str,
    res_slot: str,
    res_itype: str,
    raw_arch: str,
    schema_ver: int,
) -> None:
    """Synthesize missing Schema v2 profiles & legacy weapon historical defaults non-destructively."""
    from mechanics.items.equipment.tables import QUALITY_AFFINITY_BONUS, QUALITY_STAT_MULTIPLIERS
    from mechanics.items.synthesizer.matrices import (
        ACCESSORY_UTILITY_TAGS,
        ARMOR_PROFILES,
        CLOTHING_PROFILE_OVERRIDES,
        FACEWEAR_PROFILES,
        GLOVE_PROFILES,
        HEADWEAR_PROFILES,
        MELEE_MASS_HANDEDNESS_MATRIX,
        NON_COMBAT_PROP_SPECS,
        PROJECTILE_BASE_PROFILES,
        SHIELD_PROFILES,
        SHOE_PROFILES,
        TACTICAL_FAMILIES,
        WEAPON_ARCHETYPE_ALIASES,
        WEAPON_TRAIT_SPECS,
        carry_bonus_for_quality,
        make_profiles,
    )

    if not isinstance(out.get("components"), Mapping):
        out["components"] = {}
    else:
        out["components"] = dict(out["components"])

    raw_util = out.get("utility_tags")
    if isinstance(raw_util, list):
        util_tags = list(raw_util)
    elif isinstance(raw_util, (tuple, set)):
        util_tags = list(raw_util)
    else:
        util_tags = []

    slot_low = res_slot.lower()
    itype_low = res_itype.lower()
    is_weapon = (
        slot_low in ("main weapon", "off-hand weapon", "weapon")
        or itype_low in ("weapon", "main weapon", "off-hand weapon")
    )

    if is_weapon:
        arch = raw_arch
        if arch in ("", "unknown"):
            probe_name = str(out.get("name") or item_map.get("name") or "").strip()
            if probe_name:
                from mechanics.items.weapons import deduce_weapon_archetype
                arch = str(deduce_weapon_archetype(probe_name) or "").strip().lower()
        canon_arch = WEAPON_ARCHETYPE_ALIASES.get(arch, arch)
        w_spec = WEAPON_TRAIT_SPECS.get(canon_arch)
        prop_spec = NON_COMBAT_PROP_SPECS.get(canon_arch) if w_spec is None else None

        if w_spec is not None:
            if schema_ver < 2:
                if canon_arch in ("warhammer", "pistol", "revolver", "submachinegun", "arming_sword", "longsword", "bastard_sword", "pollaxe"):
                    out["handedness"] = w_spec["handedness"]
                    out["mass"] = w_spec["mass"]
                if w_spec.get("projectile_type") and not out.get("projectile_type"):
                    out["projectile_type"] = w_spec["projectile_type"]

            func_traits = list(out.get("special_traits") or w_spec.get("special_traits") or [])
            hand = str(out.get("handedness") or w_spec["handedness"])
            mass = str(out.get("mass") or w_spec["mass"])
            dmg_model = str(out.get("damage_model") or w_spec["damage_model"])
            proj_t = out.get("projectile_type") or w_spec.get("projectile_type")
            concealable = bool(w_spec.get("concealable", False))

            try:
                _mult_val = float(out.get("multiplier") if out.get("multiplier") is not None else 1.0)
            except (TypeError, ValueError):
                _mult_val = 1.0
            preserve_legacy_ranged_mult = (
                schema_ver < 2
                and dmg_model in ("projectile_flat", "draw_hybrid")
                and out.get("damage_model") is None
                and out.get("projectile_damage") is None
                and abs(_mult_val - 1.0) > 1e-6
            )

            if not isinstance(out.get("traits"), Mapping):
                traits_dict: dict[str, Any] = {
                    "family": w_spec["family"],
                    "engagement": w_spec["engagement"],
                    "handedness": hand,
                    "mass": mass,
                    "material": w_spec["material"],
                    "projectile_type": proj_t,
                    "attack_modes": list(out.get("attack_types") or w_spec["attack_modes"]),
                    "functional_traits": func_traits,
                    "finesse": bool(w_spec.get("finesse", False)),
                    "concealable": concealable,
                }
                if not preserve_legacy_ranged_mult:
                    traits_dict["damage_model"] = dmg_model
                out["traits"] = traits_dict
            if (
                not preserve_legacy_ranged_mult
                and dmg_model in ("projectile_flat", "draw_hybrid")
                and out.get("projectile_damage") is None
                and proj_t in PROJECTILE_BASE_PROFILES
            ):
                q_mult = QUALITY_STAT_MULTIPLIERS.get(q_tier, 1.0)
                flat_base = int(PROJECTILE_BASE_PROFILES[proj_t]["flat_base"]) + int(w_spec.get("projectile_pattern_mod", 0))
                out["projectile_damage"] = max(1, int(round(flat_base * q_mult)))

            is_suppressed = "suppressed" in {str(t).lower() for t in func_traits} or "suppressed" in str(out.get("name") or item_map.get("name") or "").lower()
            if dmg_model in ("projectile_flat", "draw_hybrid") and proj_t in PROJECTILE_BASE_PROFILES:
                p_prof = PROJECTILE_BASE_PROFILES[proj_t]
                noise = int(p_prof.get("suppressed_noise", p_prof["noise"]) if is_suppressed else p_prof["noise"])
            elif dmg_model == "catalyst":
                noise = 2 if mass == "light" else 6
            else:
                cell = MELEE_MASS_HANDEDNESS_MATRIX.get(mass, MELEE_MASS_HANDEDNESS_MATRIX["medium"]).get(
                    hand, MELEE_MASS_HANDEDNESS_MATRIX["medium"]["1H"]
                )
                noise = int(cell["noise"])
            concealment = 10 if (concealable or is_suppressed) else 0
            social_style = "tactical" if w_spec["family"] in TACTICAL_FAMILIES else ("arcane" if w_spec["family"] == "catalyst" else "martial")
            vis = "concealable" if concealable else ("overt_light" if mass in ("light", "medium") and hand != "2H" else "overt_heavy")
            s_prof, t_prof, soc_prof = make_profiles(
                noise=noise,
                concealment=concealment,
                style=social_style,
                visibility=vis,
                impression_bonus=QUALITY_AFFINITY_BONUS.get(q_tier, 0),
            )
        elif prop_spec is not None:
            hand = str(out.get("handedness") or prop_spec["handedness"])
            mass = str(out.get("mass") or prop_spec["mass"])
            if not isinstance(out.get("traits"), Mapping):
                out["traits"] = {
                    "family": "prop",
                    "engagement": "melee",
                    "handedness": hand,
                    "mass": mass,
                    "material": prop_spec["material"],
                    "damage_model": "narrative",
                    "projectile_type": None,
                    "attack_modes": list(prop_spec["attack_modes"]),
                    "functional_traits": [],
                    "finesse": False,
                    "concealable": mass == "light",
                }
            for u_tag in prop_spec.get("utility_tags") or ():
                if u_tag not in util_tags:
                    util_tags.append(u_tag)
            s_prof, t_prof, soc_prof = make_profiles(
                noise=0,
                concealment=5 if mass == "light" else 0,
                style="casual",
                visibility="concealable",
                impression_bonus=QUALITY_AFFINITY_BONUS.get(q_tier, 0),
            )
        else:
            if not isinstance(out.get("traits"), Mapping):
                out["traits"] = {
                    "family": "blade",
                    "engagement": str(out.get("range_band") or "melee"),
                    "handedness": str(out.get("handedness") or "1H"),
                    "mass": str(out.get("mass") or "medium"),
                    "material": "steel",
                    "damage_model": str(out.get("damage_model") or "melee_mult"),
                    "projectile_type": out.get("projectile_type"),
                    "attack_modes": list(out.get("attack_types") or ["slash"]),
                    "functional_traits": list(out.get("special_traits") or []),
                    "finesse": False,
                    "concealable": False,
                }
            s_prof, t_prof, soc_prof = make_profiles(
                noise=6,
                style="martial",
                visibility="overt_light",
                impression_bonus=QUALITY_AFFINITY_BONUS.get(q_tier, 0),
            )
    else:
        prof: Mapping[str, Any] = {}
        family = "gear"
        default_style = str(out.get("style") or "casual")
        default_vis = "concealable"
        if slot_low == "armor" or itype_low == "armor":
            family = "armor"
            prof = ARMOR_PROFILES.get(raw_arch, {})
            armor_type = str(out.get("armor_type") or "light").lower()
            default_style = "martial"
            default_vis = "concealable" if armor_type == "unarmored" else ("overt_heavy" if armor_type == "heavy" else "overt_light")
        elif slot_low == "shield" or itype_low == "shield":
            prof = SHIELD_PROFILES.get(raw_arch, {})
            family = "bag" if prof.get("carry_bag") else "shield"
            default_style = "casual" if family == "bag" else "martial"
            default_vis = "concealable" if family == "bag" else "overt_light"
            if prof.get("carry_bag") and not any(str(t).startswith("carry_bonus:") for t in util_tags):
                util_tags.append(f"carry_bonus:{carry_bonus_for_quality(q_tier)}")
        elif slot_low == "head" or itype_low in ("head", "headwear", "helmet"):
            family = "head"
            prof = HEADWEAR_PROFILES.get(raw_arch, {})
        elif slot_low == "face" or itype_low in ("face", "facewear", "eyewear", "mask"):
            family = "face"
            prof = FACEWEAR_PROFILES.get(raw_arch, {})
        elif slot_low == "gloves" or itype_low in ("gloves", "handwear", "gauntlets"):
            family = "gloves"
            prof = GLOVE_PROFILES.get(raw_arch, {})
        elif slot_low == "shoes" or itype_low in ("shoes", "footwear", "boots"):
            family = "shoes"
            prof = SHOE_PROFILES.get(raw_arch, {})
        elif slot_low in ("bra", "underwear", "lingerie") or itype_low in ("bra", "underwear", "lingerie"):
            family = "undergarment"
        elif slot_low.startswith("accessory") or itype_low in ("accessory", "ring", "amulet", "necklace", "talisman", "trinket"):
            family = "accessory"
            default_style = "ornamental"
            for u_tag in ACCESSORY_UTILITY_TAGS.get(raw_arch) or ():
                if u_tag not in util_tags:
                    util_tags.append(u_tag)
        else:
            family = "clothing"
            prof = CLOTHING_PROFILE_OVERRIDES.get(raw_arch, {})

        for u_tag in prof.get("utility_tags") or ():
            if u_tag not in util_tags:
                util_tags.append(u_tag)

        inferred_noise = 0
        inferred_conceal = 0
        inferred_breath = 0
        inferred_vis: str | None = None
        if not prof and family in ("armor", "clothing", "shield", "head", "gloves", "shoes", "face"):
            name_low = str(out.get("name") or item_map.get("name") or "").strip().lower()
            armor_cls = str(out.get("armor_class") or item_map.get("armor_class") or out.get("armor_type") or item_map.get("armor_type") or "").strip().lower()
            weight_cls = str(out.get("weight_class") or item_map.get("weight_class") or out.get("weight") or item_map.get("weight") or "").strip().lower()
            flat_tags: set[str] = set()
            for raw_t in (item_map.get("tags"), out.get("tags")):
                if isinstance(raw_t, Mapping):
                    for tv in raw_t.values():
                        if isinstance(tv, (list, tuple, set)):
                            flat_tags.update(str(x).strip().lower() for x in tv if x)
                        elif isinstance(tv, str) and tv.strip():
                            flat_tags.add(tv.strip().lower())
                elif isinstance(raw_t, (list, tuple, set)):
                    flat_tags.update(str(x).strip().lower() for x in raw_t if x)
                elif isinstance(raw_t, str) and raw_t.strip():
                    flat_tags.add(raw_t.strip().lower())

            has_heavy = (
                armor_cls == "heavy"
                or weight_cls == "heavy"
                or "heavy" in flat_tags
                or any(k in name_low for k in ("plate", "power armor", "juggernaut"))
            )
            has_mail_or_med = (
                armor_cls == "medium"
                or weight_cls == "medium"
                or any(k in name_low for k in ("chain", "mail", "scale", "lamellar"))
            )
            has_stealth = any(k in flat_tags for k in ("stealth", "muffled", "silk", "shadow")) or any(
                k in name_low for k in ("stealth", "muffled", "silk", "shadow")
            )
            if has_stealth and not has_heavy and "plate" not in name_low and "mail" not in name_low:
                inferred_noise = 0
                inferred_conceal = 10
                inferred_vis = "concealable"
            elif has_heavy:
                inferred_noise = 25
                inferred_conceal = -10
                inferred_vis = "overt_heavy"
                inferred_breath = -2
            elif has_mail_or_med:
                inferred_noise = 12
                inferred_conceal = 0
                inferred_vis = "overt_heavy"
            elif armor_cls == "light" or weight_cls == "light" or any(k in name_low for k in ("leather", "kevlar", "padded")):
                inferred_noise = 5
                inferred_conceal = 0
                inferred_vis = "concealable" if "kevlar" in name_low else "overt_light"

        vis = str(prof.get("visibility", inferred_vis or default_vis))
        if not isinstance(out.get("traits"), Mapping):
            out["traits"] = {
                "family": family,
                "material": str(prof.get("material", "cloth" if family in ("clothing", "undergarment") else "alloy")),
                "concealable": vis == "concealable",
                "functional_traits": list(out.get("special_traits") or []),
            }
            if family == "clothing":
                out["traits"]["style"] = str(out.get("style") or default_style)
            elif out.get("armor_type"):
                out["traits"]["armor_type"] = str(out["armor_type"])

        s_prof, t_prof, soc_prof = make_profiles(
            noise=int(prof.get("noise", inferred_noise)),
            concealment=int(prof.get("concealment", inferred_conceal)),
            insulation=int(prof.get("insulation", 0)),
            breathability=int(prof.get("breathability", inferred_breath)),
            waterproof=bool(prof.get("waterproof", False)),
            hazard_seal=bool(prof.get("hazard_seal", False)),
            style=str(prof.get("style", default_style)),
            visibility=vis,
            impression_bonus=0 if vis == "overt_heavy" else QUALITY_AFFINITY_BONUS.get(q_tier, 0),
        )

    if not isinstance(out.get("stealth_profile"), Mapping):
        out["stealth_profile"] = s_prof
    if not isinstance(out.get("thermal_profile"), Mapping):
        out["thermal_profile"] = t_prof
    if not isinstance(out.get("social_profile"), Mapping):
        out["social_profile"] = soc_prof
    out["utility_tags"] = util_tags


def normalize_legacy_item_metadata(
    meta: Mapping[str, Any] | None,
    item: Mapping[str, Any] | None = None,
    *,
    scenario: Mapping[str, Any] | str | None = None,
    gender: str | None = None,
    is_child: bool = False,
) -> dict[str, Any]:
    """Return a defensively normalized copy of parsed item metadata (self-healing legacy saves)."""
    if not isinstance(meta, Mapping):
        return {}
    out: dict[str, Any] = copy.deepcopy(dict(meta))

    # 1. Weapon multiplier fallback (`damage_mult` -> `multiplier`)
    if ("multiplier" not in out or out.get("multiplier") is None) and out.get("damage_mult") is not None:
        try:
            out["multiplier"] = float(out["damage_mult"])
        except (TypeError, ValueError):
            pass

    # 2. Deduplicate legacy cloned `social_modifiers` and redundant `stat_modifiers["dt"]`
    stat_mods_raw = out.get("stat_modifiers") if isinstance(out.get("stat_modifiers"), Mapping) else None
    social_mods_raw = out.get("social_modifiers") if isinstance(out.get("social_modifiers"), Mapping) else None
    stat_mods: dict[str, Any] = dict(stat_mods_raw) if stat_mods_raw is not None else {}
    social_mods: dict[str, Any] = dict(social_mods_raw) if social_mods_raw is not None else {}

    is_store_or_seasonal = bool(
        out.get("seasonal_tag") or out.get("festival_limited") or out.get("store_category")
    )
    if stat_mods and social_mods:
        for sk in list(social_mods.keys()):
            if sk in stat_mods and (social_mods[sk] == stat_mods[sk] or is_store_or_seasonal):
                social_mods.pop(sk, None)

    try:
        base_dt_val = int(out.get("base_dt") or out.get("dt") or 0)
    except (TypeError, ValueError):
        base_dt_val = 0
    if base_dt_val > 0:
        if "dt" in stat_mods:
            stat_mods.pop("dt", None)
        if "dt" in social_mods:
            social_mods.pop("dt", None)

    if stat_mods_raw is not None:
        out["stat_modifiers"] = stat_mods
    if social_mods_raw is not None:
        out["social_modifiers"] = social_mods

    # 3. Delegate slot healing to Layer-2 slot engine (lazy import prevents cycles)
    item_map = item if isinstance(item, Mapping) else {}
    raw_slot = str(out.get("slot") or item_map.get("slot") or "").strip()
    raw_itype = str(out.get("item_type") or item_map.get("item_type") or "").strip()
    tags_low = _extract_tag_set(out.get("tags")) | _extract_tag_set(item_map.get("tags"))

    is_legacy_outerwear = raw_slot.lower() == "outerwear" or raw_itype.lower() == "outerwear"
    is_legacy_lingerie = raw_slot.lower() == "lingerie" or (
        raw_itype.lower() == "lingerie" and raw_slot in ("", "Lingerie")
    )
    if is_legacy_outerwear:
        if raw_itype.lower() in ("", "outerwear"):
            out["item_type"] = "Clothing"
        _append_tag(out, "outerwear")
    elif is_legacy_lingerie:
        _append_tag(out, "lingerie")

    if raw_slot or raw_itype:
        from mechanics.items.equipment.slots import (
            _classify_undergarment_kind,
            _collect_tags,
            _resolve_meta,
            migrate_legacy_slot_for_item,
        )

        probe: dict[str, Any] = dict(item_map)
        probe.pop("metadata", None)
        probe.pop("effect", None)
        probe.update(out)
        if "equipped" in item_map:
            probe["equipped"] = item_map["equipped"]
        if isinstance(scenario, Mapping):
            eff_scenario = str(scenario.get("key") or scenario.get("scenario") or "nsfw_isekai_fantasy")
        elif scenario is not None:
            eff_scenario = str(scenario)
        else:
            eff_scenario = "nsfw_isekai_fantasy"
        eff_gender = gender if gender is not None else ("Female" if scenario is None else "Male")
        migrated_slot, keep_equipped = migrate_legacy_slot_for_item(
            probe,
            scenario=eff_scenario,
            gender=eff_gender,
            is_child=is_child,
        )
        if migrated_slot:
            out["slot"] = migrated_slot
            if is_legacy_lingerie and migrated_slot == "Accessory 1":
                out["item_type"] = "Accessory"
        elif not keep_equipped:
            probe_meta = _resolve_meta(probe)
            probe_tags = _collect_tags(probe, probe_meta)
            probe_ug_kind = _classify_undergarment_kind(probe, probe_meta, probe_tags)
            if (
                is_legacy_lingerie
                or raw_slot.lower() in ("bra", "underwear", "lingerie")
                or probe_ug_kind in ("bra", "underwear")
                or (scenario is not None and raw_itype.lower() in ("bra", "underwear", "lingerie"))
            ):
                out["slot"] = ""

    tags_low |= _extract_tag_set(out.get("tags"))
    if tags_low & {"umbrella_passive", "parasol_passive", "warmer_passive"}:
        if not bool(item_map.get("equipped")):
            out["slot"] = ""
            if str(out.get("item_type") or raw_itype).strip().lower() in ("accessory", "misc", ""):
                out["item_type"] = "Misc"

    # 4. Dual-axis tier healing, magic clamping (ONLY when scenario is explicitly provided), and v2 profile synthesis
    res_slot = str(out.get("slot") or item_map.get("slot") or "").strip()
    res_itype = str(out.get("item_type") or item_map.get("item_type") or "").strip()
    slot_low = res_slot.lower()
    itype_low = res_itype.lower()
    is_equipment_like = (
        slot_low in _EQUIPMENT_SLOTS
        or itype_low in _EQUIPMENT_TYPES
        or any(k in out for k in ("multiplier", "damage_mult", "base_dt", "type_dt", "projectile_type", "archetype"))
    ) and itype_low not in _NON_EQUIPMENT_TYPES

    if is_equipment_like:
        from content.scenario_data import is_magic_enabled_scenario
        from mechanics.items.equipment.metadata import (
            canonicalize_enchantment_tier,
            canonicalize_quality_tier,
        )
        from mechanics.items.equipment.tables import (
            ENCHANTMENT_NAMES,
            LEGACY_TIER_TO_DUAL_AXIS,
            QUALITY_NAMES,
            derive_legacy_tier,
            get_tier_display_label,
        )

        raw_tier_val = out.get("tier") if out.get("tier") is not None else item_map.get("tier")
        try:
            legacy_tier = int(raw_tier_val) if raw_tier_val is not None else 3
            if legacy_tier not in (1, 2, 3):
                legacy_tier = 3
        except (TypeError, ValueError):
            legacy_tier = 3

        def_q, def_e = LEGACY_TIER_TO_DUAL_AXIS.get(legacy_tier, ("standard", "none"))
        q_raw = out.get("quality_tier") or item_map.get("quality_tier")
        e_raw = out.get("enchantment_tier") or item_map.get("enchantment_tier")
        if not e_raw and (out.get("is_anomalous") or out.get("element") or out.get("granted_spell")):
            e_raw = {1: "mythic", 2: "major", 3: "minor"}.get(legacy_tier, "minor")

        q_tier = canonicalize_quality_tier(q_raw if q_raw is not None else def_q)
        e_tier = canonicalize_enchantment_tier(e_raw if e_raw is not None else def_e)

        if slot_low in ("bra", "underwear", "lingerie") or itype_low in ("bra", "underwear", "lingerie"):
            e_tier = "none"

        raw_arch = str(out.get("archetype") or item_map.get("archetype") or "").strip().lower().replace(" ", "_")
        is_weapon = (
            slot_low in ("main weapon", "off-hand weapon", "weapon")
            or itype_low in ("weapon", "main weapon", "off-hand weapon")
        )

        # Review Focus #1: NEVER clamp enchantments when scenario is None; only when an explicit non-magical scenario is passed.
        if scenario is not None and not is_magic_enabled_scenario(scenario):
            e_tier = "none"
            _strip_magical_properties_non_magic(
                out,
                is_weapon=is_weapon,
                slot_low=slot_low,
                raw_arch=raw_arch,
            )

        out["quality_tier"] = q_tier
        out["enchantment_tier"] = e_tier
        out["tier"] = derive_legacy_tier(q_tier, e_tier)
        if scenario is not None:
            q_name = get_tier_display_label(q_tier, axis="quality", scenario=scenario, item_category=itype_low or "gear")
            e_name = get_tier_display_label(e_tier, axis="enchantment", scenario=scenario)
            out["quality_name"] = q_name
            out["enchantment_name"] = e_name
            out["tier_name"] = f"{q_name} ({e_name})" if e_tier != "none" else q_name
        else:
            q_changed = q_raw is None or str(q_raw).strip().lower() != q_tier
            e_changed = e_raw is None or str(e_raw).strip().lower() != e_tier
            q_name = QUALITY_NAMES.get(q_tier, "Standard") if (q_changed or not out.get("quality_name")) else str(out["quality_name"])
            e_name = ENCHANTMENT_NAMES.get(e_tier, "Mundane") if (e_changed or not out.get("enchantment_name")) else str(out["enchantment_name"])
            out["quality_name"] = q_name
            out["enchantment_name"] = e_name
            if q_changed or e_changed or not out.get("tier_name"):
                out["tier_name"] = f"{q_name} ({e_name})" if e_tier != "none" else q_name

        try:
            schema_ver = int(out.get("schema_version") or 1)
        except (TypeError, ValueError):
            schema_ver = 1
        _heal_v2_profiles(
            out,
            item_map,
            q_tier=q_tier,
            res_slot=res_slot,
            res_itype=res_itype,
            raw_arch=raw_arch,
            schema_ver=schema_ver,
        )

    return out


def extract_item_envelope(
    item: Mapping[str, Any] | None,
    *,
    prefixes: Sequence[str] = ENVELOPE_PREFIXES,
    merge_effect_and_metadata: bool = False,
    normalize: bool = True,
) -> dict[str, Any]:
    """Extract structured JSON metadata from item['metadata'] and/or item['effect'] envelope."""
    if not isinstance(item, Mapping):
        return {}

    parsed: dict[str, Any] = {}
    raw_meta = item.get("metadata")
    if isinstance(raw_meta, Mapping) and not merge_effect_and_metadata:
        parsed = dict(raw_meta)
    else:
        eff = str(item.get("effect") or "").strip()
        for prefix in prefixes:
            if eff.startswith(prefix):
                try:
                    loaded = json.loads(eff[len(prefix):])
                    if isinstance(loaded, Mapping):
                        parsed.update(loaded)
                except (ValueError, TypeError):
                    pass
                break
        if isinstance(raw_meta, Mapping):
            parsed.update(raw_meta)

    if not parsed:
        return {}
    return normalize_legacy_item_metadata(parsed, item) if normalize else parsed


def serialize_item(data: dict) -> str:
    """Serializes item metadata into [ITEM_JSON]{...} format."""
    return f"{ITEM_PREFIX}{json.dumps(data, separators=(',', ':'))}"


def parse_item(item: dict) -> dict:
    """Reads the effect field and returns a unified dict."""
    if not item or not isinstance(item, dict):
        return {}
    return extract_item_envelope(item, prefixes=(ITEM_PREFIX,))


def is_item_json(item: dict) -> bool:
    """Returns True if the item is encoded with the ITEM_PREFIX."""
    if not item or not isinstance(item, dict):
        return False
    effect = str(item.get("effect", ""))
    return effect.startswith(ITEM_PREFIX)
