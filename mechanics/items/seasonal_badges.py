"""Pure Layer-2 badge and tag extraction helpers for seasonal, weather, and festival items."""
from __future__ import annotations

import copy
import json
from typing import Any, Dict, List, Mapping

from mechanics.items.envelope import extract_item_envelope
from mechanics.items.mods import (
    MOD_CATALOG,
    get_mod_slot_capacity,
    is_moddable_item,
    resolve_item_mod_bonuses,
)
from mechanics.system.elements import (
    ALL_CANONICAL_DAMAGE_TYPES,
    GROUPED_WARD_CLUSTERS,
    get_element_display_key,
    resolve_canonical_element,
)

_EQUIPMENT_SKIP_MOD_KEYS = frozenset({
    "init", "initiative", "init_mod",
    "magic_dt", "magic_dr", "magical_res", "magic_res",
    "phys_dt", "dt", "base_dt",
    "crit_bonus", "crit",
    "block_chance", "block",
    "mp_regen",
    "armor_penetration",
    "str", "str_", "per", "per_", "end", "end_", "cha", "int", "int_", "agi", "luk", "luck",
})

_STAT_LABELS: dict[str, str] = {
    "dt_bonus": "DT Bonus",
    "magic_dt": "Magic DT",
    "def": "DEF",
    "mdef": "MDEF",
    "base_dt": "Base DT",
    "phys_dt": "Phys DT",
    "magic_dr": "Magic DR",
    "ballistic_weave": "Ballistic Weave",
    "ceramic_insert": "Ceramic Insert",
    "anti_puncture": "Anti-Puncture",
    "ablative_coating": "Ablative Coating",
    "thermal_ward": "Thermal Ward",
    "storm_ward": "Storm Ward",
    "terra_ward": "Terra Ward",
    "hazard_ward": "Hazard Ward",
    "astral_ward": "Astral Ward",
    "physical_res": "Physical Res",
    "omni_res": "Omni Res",
    "energy_res": "Energy Res",
    "stun_res": "Stun Res",
    "knockdown_res": "Knockdown Res",
    "hazard_res": "Hazard Res",
    "armor_penetration": "Armor Pen",
    "poise_shred": "Poise Shred",
    "lifesteal": "Lifesteal",
    "ambush_bonus": "Ambush Bonus",
    "elemental_amp": "Elemental Amp",
    "init_mod": "INIT",
    "init": "INIT",
    "initiative": "INIT",
    "block_chance": "Block",
    "block": "Block",
    "crit": "Crit",
    "crit_bonus": "Crit",
    "crit_damage": "Crit DMG",
    "execute_bonus": "Execute Bonus",
    "bleed_chance": "Bleed Chance",
    "first_strike_crit": "First-Strike Crit",
    "spell_crit_bonus": "Spell Crit",
    "max_hp": "Max HP",
    "max_mp": "Max MP",
    "hp_regen": "HP Regen",
    "mp_regen": "MP Regen",
    "hp_on_kill": "HP on Kill",
    "mp_on_kill": "MP on Kill",
    "mp_on_hit": "MP on Hit",
    "counter_thorns": "Counter Thorns",
    "riposte_chance": "Riposte Chance",
    "guard_bonus": "Guard Bonus",
    "status_duration": "Status Duration",
    "blind_immune": "Blind Immunity",
    "gas_immune": "Gas Immunity",
    "hazard_seal": "Hazard Seal",
    "breathability_delta": "Breathability",
    "insulation_delta": "Insulation",
    "suppressed": "Suppressed",
    "mp_discount": "MP Discount",
    "thermal_comfort": "Thermal Comfort",
    "carry_bonus": "Carry Cap",
    "impression_bonus": "Social Impression",
    "stealth": "Stealth",
    "atk": "ATK",
    "matk": "MATK",
    "acc": "ACC",
    "macc": "MACC",
    "eva": "EVA",
    "str": "STR",
    "per": "PER",
    "end": "END",
    "cha": "CHA",
    "int": "INT",
    "agi": "AGI",
    "luk": "LUK",
    "projectile_damage": "Projectile DMG",
    "projectile_damage_delta": "Projectile DMG",
    "mult_delta": "DMG Mult",
    "noise": "Noise",
    "noise_delta": "Noise",
    "concealment": "Concealment",
    "concealment_delta": "Concealment",
}

_ELEMENT_SKIN_LABELS: dict[str, str] = {
    "elements.arc_emp": "Arc / EMP",
    "elements.fire": "Fire",
    "elements.water": "Water",
    "elements.wind": "Wind",
    "elements.earth": "Earth",
    "elements.ice": "Ice",
    "elements.frost": "Frost",
    "elements.cryo": "Cryo",
    "elements.electric": "Electric",
    "elements.lightning": "Lightning",
    "elements.bio": "Bio",
    "elements.poison": "Poison",
    "elements.toxin": "Toxin",
    "elements.arcane": "Arcane",
    "elements.aether": "Aether",
    "elements.holy": "Holy",
    "elements.dark": "Dark",
    "elements.psychic": "Psychic",
    "elements.cognito": "Cognito",
    "elements.neural": "Neural",
    "elements.energy": "Energy",
    "elements.ballistic": "Ballistic",
    "elements.explosive": "Explosive",
    "elements.physical": "Physical",
}

_RATIO_PCT_KEYS: frozenset[str] = frozenset({
    "armor_penetration",
    "poise_shred",
    "lifesteal",
    "ambush_bonus",
    "elemental_amp",
    "crit_damage",
    "execute_bonus",
    "bleed_chance",
    "counter_thorns",
    "riposte_chance",
})

_INT_PCT_KEYS: frozenset[str] = frozenset({
    "block_chance",
    "block",
    "crit",
    "crit_bonus",
    "spell_crit_bonus",
    "first_strike_crit",
})

_BOOLEAN_TRAIT_KEYS: frozenset[str] = frozenset({
    "blind_immune",
    "gas_immune",
    "hazard_seal",
    "suppressed",
})

_MOUNT_GROUP_LABELS: dict[str, str] = {
    "muzzle": "Muzzle",
    "optic": "Optic",
    "underbarrel": "Underbarrel",
    "internals": "Internals",
    "emitter": "Emitter",
    "limbs_string": "Limbs & String",
    "edge_core": "Edge & Core",
    "grip": "Grip",
    "coating": "Coating",
    "guard_hilt": "Guard & Hilt",
    "plating": "Plating",
    "lining": "Lining",
    "system": "System",
}

_MOD_LABELS: dict[str, str] = {
    mod_id: str(entry["name"])
    for mod_id, entry in MOD_CATALOG.items()
}


def format_mount_group_label(mount_group: str) -> str:
    """Return a clean human-readable English label for a weapon/armor mod mount group."""
    low = str(mount_group or "").strip().lower()
    if not low:
        return ""
    return _MOUNT_GROUP_LABELS.get(low, low.replace("_", " ").title())


def format_mod_label(mod_id: str) -> str:
    """Return a clean human-readable English label for a catalogued mod ID."""
    low = str(mod_id or "").strip().lower()
    if not low:
        return ""
    return _MOD_LABELS.get(low, low.replace("_", " ").title())

_EMPTY_MOD_DELTA_SKIP: frozenset[str] = frozenset({
    "dt_bonus", "magic_dt", "init_mod", "crit", "block_chance", "armor_penetration", "mp_regen",
})

_DEFENSIVE_FOLDED_SLOTS: frozenset[str] = frozenset({
    "armor", "shield", "head", "face", "gloves", "shoes",
})

_PASSIVE_PACK_TAGS = frozenset({"umbrella_passive", "parasol_passive", "warmer_passive"})

_BADGE_SPECS: tuple[tuple[str, str, str], ...] = (
    ("passive_pack", "Active in Pack", "sky"),
    ("rainproof", "Rainproof", "sky"),
    ("winter_insulated", "Winter Insulated", "cyan"),
    ("breathable", "Breathable", "emerald"),
    ("rad_sealed", "Hazard Sealed", "amber"),
    ("dries_wet", "Dries Wetness", "teal"),
    ("spirit_bazaar", "Spirit Bazaar", "violet"),
    ("festival_limited", "Festival Limited", "amber"),
    ("festival_attire", "Festival Attire", "rose"),
    ("festival_gift", "Festival Keepsake", "pink"),
    ("mystery_item", "Mystery", "purple"),
)


def _collect_normalized_tags(
    item: Mapping[str, Any] | None,
    eq_meta: Mapping[str, Any] | None = None,
    cons_meta: Mapping[str, Any] | None = None,
) -> tuple[set[str], dict[str, Any]]:
    meta = dict(eq_meta) if isinstance(eq_meta, Mapping) else {}
    if not meta:
        meta = extract_item_envelope(item)
    if isinstance(cons_meta, Mapping):
        for ck, cv in cons_meta.items():
            meta.setdefault(ck, cv)

    tags: set[str] = set()
    for holder in (item, meta):
        if not isinstance(holder, Mapping):
            continue
        raw_tags = holder.get("tags")
        if isinstance(raw_tags, str) and raw_tags.strip().startswith(("{", "[")):
            try:
                raw_tags = json.loads(raw_tags)
            except (ValueError, TypeError):
                pass
        if isinstance(raw_tags, Mapping):
            for val in raw_tags.values():
                if isinstance(val, (list, tuple, set)):
                    tags.update(str(v).strip().lower() for v in val if str(v).strip())
                elif isinstance(val, str) and val.strip():
                    tags.add(val.strip().lower())
        elif isinstance(raw_tags, (list, tuple, set)):
            tags.update(str(v).strip().lower() for v in raw_tags if str(v).strip())
        elif isinstance(raw_tags, str) and raw_tags.strip():
            tags.add(raw_tags.strip().lower())
    return tags, meta


def is_passive_pack_item(
    item: Mapping[str, Any] | None,
    eq_meta: Mapping[str, Any] | None = None,
) -> bool:
    """Return True if an item functions passively from the backpack without equipping."""
    tags, meta = _collect_normalized_tags(item, eq_meta=eq_meta)
    return bool(tags & _PASSIVE_PACK_TAGS)


def can_item_dry_wet(
    item: Mapping[str, Any] | None,
    eq_meta: Mapping[str, Any] | None = None,
    cons_meta: Mapping[str, Any] | None = None,
) -> bool:
    """Return True if an item provides reusable wetness drying without being consumed."""
    tags, meta = _collect_normalized_tags(item, eq_meta=eq_meta, cons_meta=cons_meta)
    if "dries_wet" in tags:
        return True
    name_low = str((item or {}).get("name") or meta.get("name") or "").strip().lower()
    return "sports towel" in name_low or "hachimaki & towel" in name_low


def extract_seasonal_item_badges(
    item: Mapping[str, Any] | None,
    *,
    eq_meta: Mapping[str, Any] | None = None,
    cons_meta: Mapping[str, Any] | None = None,
) -> List[Dict[str, str]]:
    """Return ordered structured seasonal/weather/festival badge descriptors for an item."""
    if not isinstance(item, Mapping):
        return []
    tags, meta = _collect_normalized_tags(item, eq_meta=eq_meta, cons_meta=cons_meta)

    active_keys: set[str] = set()
    if tags & _PASSIVE_PACK_TAGS:
        active_keys.add("passive_pack")
    if tags & {"rainproof", "waterproof", "stormproof", "umbrella_passive"}:
        active_keys.add("rainproof")
    if tags & {"winter_insulated", "insulated", "thermal", "warmer_passive"}:
        active_keys.add("winter_insulated")
    if tags & {"breathable", "summer_wear", "cooling", "parasol_passive"}:
        active_keys.add("breathable")
    if tags & {"rad_sealed", "hazmat", "environmental_seal", "vacuum_sealed"}:
        active_keys.add("rad_sealed")
    if can_item_dry_wet(item, eq_meta=meta, cons_meta=cons_meta):
        active_keys.add("dries_wet")
    if bool(item.get("requires_spirit_bazaar") or meta.get("requires_spirit_bazaar") or ("spirit_bazaar" in tags)):
        active_keys.add("spirit_bazaar")
    if bool(item.get("festival_limited") or meta.get("festival_limited")):
        active_keys.add("festival_limited")
    if tags & {"festival_outfit", "festival_accessory", "festival_attire"}:
        active_keys.add("festival_attire")
    if bool(item.get("festival_gift") or meta.get("festival_gift") or ("festival_gift" in tags)):
        active_keys.add("festival_gift")
    if bool(item.get("mystery_kind") or meta.get("mystery_kind") or ("mystery_item" in tags)):
        active_keys.add("mystery_item")

    return [
        {"key": key, "label": label, "tone": tone}
        for key, label, tone in _BADGE_SPECS
        if key in active_keys
    ]


def extract_seasonal_badge_labels(
    item: Mapping[str, Any] | None,
    *,
    eq_meta: Mapping[str, Any] | None = None,
    cons_meta: Mapping[str, Any] | None = None,
) -> List[str]:
    """Return concise player-facing seasonal/weather/festival labels for compact store cards."""
    return [b["label"] for b in extract_seasonal_item_badges(item, eq_meta=eq_meta, cons_meta=cons_meta)]


def merge_normalized_stat_modifiers(meta: Mapping[str, Any] | None) -> Dict[str, Any]:
    """Merge stat_modifiers and non-overlapping social_modifiers without double-counting legacy clones."""
    if not isinstance(meta, Mapping):
        return {}
    stat_raw = meta.get("stat_modifiers") if isinstance(meta.get("stat_modifiers"), Mapping) else {}
    soc_raw = meta.get("social_modifiers") if isinstance(meta.get("social_modifiers"), Mapping) else {}
    merged: Dict[str, Any] = dict(stat_raw)
    is_store_or_seasonal = bool(
        meta.get("seasonal_tag") or meta.get("festival_limited") or meta.get("store_category")
    )
    for sk, sv in soc_raw.items():
        if sk in merged and (merged[sk] == sv or is_store_or_seasonal):
            continue
        try:
            merged[sk] = (merged.get(sk, 0) or 0) + sv
        except TypeError:
            merged[sk] = sv
    try:
        base_dt_val = int(meta.get("base_dt") or meta.get("dt") or 0)
    except (TypeError, ValueError):
        base_dt_val = 0
    if base_dt_val > 0:
        merged.pop("dt", None)
    return merged


def _format_stat_label(stat_key: str) -> str:
    """Return a clean human-readable English label for a stat/affix/resistance key."""
    low = str(stat_key or "").strip().lower()
    if not low:
        return ""
    if low in _STAT_LABELS:
        return _STAT_LABELS[low]
    if low.endswith("_res"):
        chan = low[:-4].replace("_", " ").title()
        return f"{chan} Res"
    if low.endswith("_ward"):
        chan = low[:-5].replace("_", " ").title()
        return f"{chan} Ward"
    if low.endswith("_pct"):
        base = low[:-4]
        return _STAT_LABELS.get(base, base.replace("_", " ").title())
    return low.replace("_", " ").title()


def _format_element_label(raw_elem: str, scenario: dict[str, Any] | str | None = None) -> str:
    """Return a clean genre-aware English display label for an element/channel."""
    cleaned = str(raw_elem or "").strip().lower()
    if not cleaned:
        return ""
    if scenario is not None:
        disp_key = get_element_display_key(cleaned, scenario)
        if disp_key in _ELEMENT_SKIN_LABELS:
            return _ELEMENT_SKIN_LABELS[disp_key]
        return disp_key.split(".")[-1].replace("_", " ").title()
    return _ELEMENT_SKIN_LABELS.get(f"elements.{cleaned}", cleaned.replace("_", " ").title())


def format_stat_badge(stat_key: str, stat_val: Any, *, scenario: dict[str, Any] | str | None = None) -> str:
    """Format a stat, ward, conversion, or resistance modifier cleanly without raw snake_case."""
    key_str = str(stat_key or "").strip()
    low = key_str.lower()
    if low == "elemental_amp" and isinstance(stat_val, Mapping):
        parts = []
        for el_k, el_v in stat_val.items():
            fv = _safe_float(el_v, 0.0)
            if not fv:
                continue
            pct = int(round(fv * 100)) if abs(fv) <= 1.0 else int(round(fv))
            parts.append(f"{pct:+d}% {_format_element_label(str(el_k), scenario)} Amp")
        return ", ".join(parts)
    if low.endswith("_convert"):
        raw_el = low[:-8]
        fv = _safe_float(stat_val, 0.0)
        pct = int(round(fv * 100)) if abs(fv) <= 1.0 else int(round(fv))
        return f"{pct}% {_format_element_label(raw_el, scenario)}"
    label = _format_stat_label(low)
    if low in _BOOLEAN_TRAIT_KEYS:
        return label if bool(stat_val) else ""
    if low.endswith("_res") or low.endswith("_ward"):
        return f"{int(round(_safe_float(stat_val))):+d}% {label}"
    if low in _RATIO_PCT_KEYS:
        fv = _safe_float(stat_val, 0.0)
        pct = int(round(fv * 100)) if abs(fv) <= 1.0 else int(round(fv))
        return f"{pct:+d}% {label}"
    if low.endswith("_pct"):
        fv = _safe_float(stat_val, 0.0)
        pct = int(round(fv * 100)) if abs(fv) <= 2.0 else int(round(fv))
        return f"{pct:+d}% {label}"
    if low in _INT_PCT_KEYS:
        return f"{int(round(_safe_float(stat_val))):+d}% {label}"
    return f"{_safe_float(stat_val):+g} {label}"


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _normalize_dr_fraction(raw: Any) -> float:
    val = _safe_float(raw, 0.0)
    if abs(val) > 1.0:
        val /= 100.0
    return round(val, 4)


def _lookup_item_archetype_defaults(eq_meta: Mapping[str, Any], *, is_weapon: bool = False, slot: str = "") -> Mapping[str, Any]:
    """Return weapon/armor/shield archetype defaults from sibling Layer-2 catalogs."""
    arch = str(eq_meta.get("archetype") or "").strip().lower()
    if not arch:
        return {}
    itype_low = str(eq_meta.get("item_type") or "").strip().lower()
    slot_low = str(slot or eq_meta.get("slot") or "").strip().lower()
    if is_weapon or itype_low in ("weapon", "main weapon", "off-hand weapon") or "weapon" in slot_low:
        from mechanics.items.weapons import NON_COMBAT_WEAPON_ARCHETYPES, WEAPON_ARCHETYPES
        return WEAPON_ARCHETYPES.get(arch) or NON_COMBAT_WEAPON_ARCHETYPES.get(arch) or {}
    if itype_low == "shield" or slot_low == "shield":
        from mechanics.items.shields import SHIELD_ARCHETYPES
        return SHIELD_ARCHETYPES.get(arch) or {}
    from mechanics.items.armors import ARMOR_ARCHETYPES
    return ARMOR_ARCHETYPES.get(arch) or {}


def resolve_effective_equipment_profile(
    eq_meta: Mapping[str, Any] | None,
    *,
    is_weapon: bool = False,
    slot: str = "",
) -> Dict[str, Any]:
    """Resolve canonical equipment comparison fields across Merchants, SchoolMart, and Festival Shops."""
    meta = dict(eq_meta) if isinstance(eq_meta, Mapping) else {}
    if not meta:
        return {
            "init_mod": 0,
            "phys_dt": 0,
            "magic_dt": 0,
            "magic_dr": 0.0,
            "crit_bonus": 0.0,
            "block_chance": 0.0,
            "range_band": "",
            "mp_regen": 0,
            "multiplier": 0.0,
            "has_range_band": False,
            "projectile_base": 0,
            "has_projectile_base": False,
            "noise": 0,
            "has_noise": False,
            "armor_penetration": 0.0,
            "has_ap": False,
            "style": "",
        }
    mods = merge_normalized_stat_modifiers(meta)
    mod_b = resolve_item_mod_bonuses(meta)
    mod_sd = mod_b["stat_deltas"]
    type_dt = meta.get("type_dt") if isinstance(meta.get("type_dt"), Mapping) else {}
    type_dr = meta.get("type_dr") if isinstance(meta.get("type_dr"), Mapping) else {}
    arch_data = _lookup_item_archetype_defaults(meta, is_weapon=is_weapon, slot=slot)
    tier = int(_safe_float(meta.get("tier", 3), 3.0))

    mod_init_key = next((k for k in ("init", "initiative", "init_mod") if k in mods and mods.get(k) is not None), None)
    if mod_init_key is not None:
        init_mod = int(round(_safe_float(mods.get(mod_init_key))))
    elif meta.get("init_mod") is not None:
        init_mod = int(round(_safe_float(meta.get("init_mod"))))
    else:
        init_mod = int(round(_safe_float(arch_data.get("init_mod", 0))))
    init_mod += int(round(_safe_float(mod_sd.get("init_mod", 0))))

    phys_dt = int(round(_safe_float(meta.get("base_dt", meta.get("dt", type_dt.get("physical", 0))))))
    phys_dt += int(round(_safe_float(mod_sd.get("dt_bonus", 0))))
    is_v2_item = str(meta.get("dt_model") or "").strip().lower() == "additive_v2"
    slot_low = str(slot or meta.get("slot") or "").strip().lower()
    type_low = str(meta.get("item_type") or "").strip().lower()
    is_defensive_folded_slot = (
        slot_low in _DEFENSIVE_FOLDED_SLOTS
        or type_low in _DEFENSIVE_FOLDED_SLOTS
        or type_low in ("headwear", "facewear")
    )
    skip_legacy_magic_dt = (not is_v2_item) and (is_defensive_folded_slot or ("magical" in type_dt))

    if meta.get("base_magic_dt") is not None:
        magic_dt = int(round(_safe_float(meta.get("base_magic_dt"))))
    elif meta.get("magic_dt") is not None:
        magic_dt = int(round(_safe_float(meta.get("magic_dt"))))
    elif type_dt.get("magical") is not None:
        magic_dt = int(round(_safe_float(type_dt.get("magical"))))
    elif isinstance(arch_data.get("type_dt"), Mapping) and arch_data["type_dt"].get("magical") is not None:
        magic_dt = int(round(_safe_float(arch_data["type_dt"].get("magical"))))
    else:
        magic_dt = 0
    if not skip_legacy_magic_dt and mods.get("magic_dt") is not None:
        magic_dt += int(round(_safe_float(mods.get("magic_dt"))))
    magic_dt += int(round(_safe_float(mod_sd.get("magic_dt", 0))))

    if meta.get("magic_dr") is not None:
        magic_dr = _normalize_dr_fraction(meta.get("magic_dr"))
    elif mods.get("magic_dr") is not None:
        magic_dr = _normalize_dr_fraction(mods.get("magic_dr"))
    elif mods.get("magical_res") is not None:
        magic_dr = _normalize_dr_fraction(mods.get("magical_res"))
    elif mods.get("magic_res") is not None:
        magic_dr = _normalize_dr_fraction(mods.get("magic_res"))
    elif type_dr.get("magical") is not None:
        magic_dr = _normalize_dr_fraction(type_dr.get("magical"))
    else:
        magic_dr = 0.0

    base_crit = _safe_float(
        meta.get("crit_bonus")
        if meta.get("crit_bonus") is not None
        else mods.get("crit_bonus", 0.0)
    )
    crit_bonus = base_crit + _safe_float(mods.get("crit", 0.0)) + _safe_float(mod_sd.get("crit", 0.0))
    block_chance = _safe_float(
        meta.get("block_chance")
        if meta.get("block_chance") is not None
        else (mods.get("block_chance") if mods.get("block_chance") is not None else mods.get("block", 0.0))
    ) + _safe_float(mod_sd.get("block_chance", 0.0))

    raw_band = str(meta.get("range_band") or arch_data.get("range_band") or "").strip().lower()
    if not raw_band and is_weapon:
        atk_types = [str(t).strip().lower() for t in (meta.get("attack_types") or arch_data.get("attack_types") or ())]
        raw_band = "ranged" if "ranged" in atk_types else "melee"

    if mods.get("mp_regen") is not None:
        mp_regen = int(round(_safe_float(mods.get("mp_regen"))))
    elif meta.get("mp_regen") is not None:
        mp_regen = int(round(_safe_float(meta.get("mp_regen"))))
    elif isinstance(arch_data.get("mp_regen_by_tier"), Mapping):
        mp_regen = int(round(_safe_float(arch_data["mp_regen_by_tier"].get(tier, 0))))
    else:
        mp_regen = 0
    mp_regen += int(round(_safe_float(mod_sd.get("mp_regen", 0))))

    raw_mult = meta.get("multiplier")
    if raw_mult is None:
        raw_mult = meta.get("damage_mult", 1.0 if is_weapon else 0.0)
    mult = _safe_float(raw_mult, 1.0 if is_weapon else 0.0) + _safe_float(mod_sd.get("mult_delta", 0.0))

    traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else {}
    raw_proj_dmg = meta.get("projectile_damage")
    raw_proj_type = str(meta.get("projectile_type") or traits.get("projectile_type") or "").strip().lower()
    has_projectile_base = raw_proj_dmg is not None or bool(raw_proj_type)
    if raw_proj_dmg is not None:
        projectile_base = int(round(_safe_float(raw_proj_dmg, 0.0)))
    elif raw_proj_type:
        from mechanics.items.equipment.metadata import canonicalize_quality_tier
        from mechanics.items.equipment.tables import QUALITY_STAT_MULTIPLIERS
        from mechanics.items.synthesizer.matrices import PROJECTILE_BASE_PROFILES

        p_prof = PROJECTILE_BASE_PROFILES.get(raw_proj_type, {})
        q_mult = QUALITY_STAT_MULTIPLIERS.get(canonicalize_quality_tier(meta.get("quality_tier", "standard")), 1.0)
        projectile_base = int(round(_safe_float(p_prof.get("flat_base", 0), 0.0) * q_mult))
    else:
        projectile_base = 0
    projectile_base += int(round(_safe_float(mod_sd.get("projectile_damage_delta", 0))))

    stealth_prof = meta.get("stealth_profile") if isinstance(meta.get("stealth_profile"), Mapping) else {}
    has_noise = (
        ("noise" in stealth_prof and stealth_prof.get("noise") is not None)
        or (meta.get("noise") is not None)
        or (mod_b["stealth"]["noise_delta"] != 0)
    )
    noise = (
        int(round(_safe_float(stealth_prof.get("noise") if "noise" in stealth_prof else meta.get("noise"), 0.0)))
        + int(mod_b["stealth"]["noise_delta"])
        if has_noise
        else 0
    )

    has_ap = (
        meta.get("armor_penetration") is not None
        or mods.get("armor_penetration") is not None
        or arch_data.get("armor_penetration") is not None
        or mod_sd.get("armor_penetration") is not None
    )
    if meta.get("armor_penetration") is not None:
        armor_pen = _safe_float(meta.get("armor_penetration"), 0.0)
    elif mods.get("armor_penetration") is not None:
        armor_pen = _safe_float(mods.get("armor_penetration"), 0.0)
    else:
        armor_pen = _safe_float(arch_data.get("armor_penetration"), 0.0)
    armor_pen += _safe_float(mod_sd.get("armor_penetration", 0.0))

    social_prof = meta.get("social_profile") if isinstance(meta.get("social_profile"), Mapping) else {}
    style_val = str(
        social_prof.get("style")
        or social_prof.get("cut_style")
        or meta.get("cut_style")
        or meta.get("style")
        or traits.get("style")
        or ""
    ).strip().lower()

    return {
        "init_mod": init_mod,
        "phys_dt": phys_dt,
        "magic_dt": magic_dt,
        "magic_dr": magic_dr,
        "crit_bonus": crit_bonus,
        "block_chance": block_chance,
        "range_band": raw_band,
        "mp_regen": mp_regen,
        "multiplier": mult,
        "has_range_band": bool(raw_band),
        "projectile_base": projectile_base,
        "has_projectile_base": has_projectile_base,
        "noise": noise,
        "has_noise": has_noise,
        "armor_penetration": armor_pen,
        "has_ap": has_ap,
        "style": style_val,
    }


def build_enriched_equipment_fields(
    eq_meta: Mapping[str, Any] | None,
    *,
    scenario: dict[str, Any] | str | None = None,
) -> Dict[str, Any]:
    """Return canonical structured Schema v2 enrichment fields for API inventory/workshop payloads."""
    meta = dict(eq_meta) if isinstance(eq_meta, Mapping) else {}
    if not meta:
        return {
            "mod_slots": {"used": 0, "max": 0, "eligible": False, "installed": []},
            "grouped_wards": {},
            "signature_passive": None,
            "anomalous_passives": [],
            "cursed_drawback": None,
            "is_purified_relic": False,
            "granted_spell": None,
            "element_display_key": None,
            "dt_model": None,
        }

    mod_b = resolve_item_mod_bonuses(meta)
    installed: List[Dict[str, Any]] = []
    for rec in mod_b["mods"]:
        item_rec = copy.deepcopy(dict(rec))
        inst_cost = max(0, int(item_rec.get("installed_cost", 0) or 0))
        item_rec["refund_on_remove"] = int(round(inst_cost * 0.50))
        installed.append(item_rec)
    eligible = is_moddable_item(meta, scenario) if scenario is not None else False
    max_slots = get_mod_slot_capacity(str(meta.get("quality_tier") or "standard")) if eligible else 0
    if not eligible and installed:
        max_slots = max(get_mod_slot_capacity(str(meta.get("quality_tier") or "standard")), len(installed))

    mods = merge_normalized_stat_modifiers(meta)
    mod_sd = mod_b["stat_deltas"]
    grouped_wards: Dict[str, int] = {}
    for ward_key in GROUPED_WARD_CLUSTERS:
        total_ward = int(round(_safe_float(mods.get(ward_key, 0)) + _safe_float(mod_sd.get(ward_key, 0))))
        if total_ward:
            grouped_wards[ward_key] = total_ward

    sig_raw = meta.get("signature_passive")
    signature_passive = copy.deepcopy(dict(sig_raw)) if isinstance(sig_raw, Mapping) else None

    raw_anom = meta.get("anomalous_passives")
    anomalous_passives = (
        [copy.deepcopy(dict(p)) for p in raw_anom if isinstance(p, Mapping)]
        if isinstance(raw_anom, list)
        else []
    )

    cdb_raw = meta.get("cursed_drawback")
    cursed_drawback = copy.deepcopy(dict(cdb_raw)) if isinstance(cdb_raw, Mapping) else None

    gsp_raw = meta.get("granted_spell")
    granted_spell = copy.deepcopy(dict(gsp_raw)) if isinstance(gsp_raw, Mapping) else None

    raw_elem = str(
        meta.get("element") or meta.get("elem_convert_type") or meta.get("enchantment_theme") or ""
    ).strip().lower()
    element_display_key: str | None = None
    if raw_elem and resolve_canonical_element(raw_elem) in ALL_CANONICAL_DAMAGE_TYPES:
        element_display_key = get_element_display_key(raw_elem, scenario)

    dt_model = str(meta.get("dt_model") or "").strip() or None
    return {
        "mod_slots": {
            "used": len(installed),
            "max": max_slots,
            "eligible": eligible,
            "installed": installed,
        },
        "grouped_wards": grouped_wards,
        "signature_passive": signature_passive,
        "anomalous_passives": anomalous_passives,
        "cursed_drawback": cursed_drawback,
        "is_purified_relic": bool(meta.get("is_purified_relic")),
        "granted_spell": granted_spell,
        "element_display_key": element_display_key,
        "dt_model": dt_model,
    }


def format_equipment_stat_badges(
    eq_meta: Mapping[str, Any] | None,
    *,
    is_weapon: bool = False,
    is_narrative: bool = False,
    scenario: dict[str, Any] | str | None = None,
) -> List[str]:
    """Build clean non-duplicated equipment stat badges with human-readable labels, passives, wards, and mods."""
    if not isinstance(eq_meta, Mapping):
        return []
    badges: List[str] = []
    if is_narrative:
        badges.append("Narrative Item")
        for mk, mv in merge_normalized_stat_modifiers(eq_meta).items():
            if mv:
                formatted = format_stat_badge(mk, mv, scenario=scenario)
                if formatted:
                    badges.append(formatted)
        return list(dict.fromkeys(badges))

    prof = resolve_effective_equipment_profile(eq_meta, is_weapon=is_weapon)
    mod_b = resolve_item_mod_bonuses(eq_meta)
    emitted_convert_elems: set[str] = set()

    if is_weapon:
        hand = eq_meta.get("handedness", "1H")
        badges.append(f"{prof['multiplier']:.2f}x DMG")
        if prof["crit_bonus"]:
            badges.append(f"+{prof['crit_bonus']:g}% Crit")
        badges.append(str(hand))
        if prof["range_band"]:
            badges.append(f"Range: {prof['range_band'].title()}")
        conv_pct = _safe_float(eq_meta.get("elem_convert_pct"), 0.0)
        conv_type = str(eq_meta.get("elem_convert_type") or "").strip().lower()
        if conv_pct > 0 and conv_type:
            badges.append(f"{int(round(conv_pct * 100))}% {_format_element_label(conv_type, scenario)}")
            emitted_convert_elems.add(conv_type)
            emitted_convert_elems.add(resolve_canonical_element(conv_type))
        elif mod_b["elem_convert"]:
            for mod_el, mod_pct in mod_b["elem_convert"].items():
                if mod_pct > 0:
                    badges.append(f"{int(round(float(mod_pct) * 100))}% {_format_element_label(mod_el, scenario)}")
                    emitted_convert_elems.add(str(mod_el).strip().lower())
                    emitted_convert_elems.add(resolve_canonical_element(mod_el))
    elif prof["crit_bonus"]:
        badges.append(f"+{prof['crit_bonus']:g}% Crit")

    if prof["init_mod"] != 0:
        badges.append(f"{prof['init_mod']:+d} INIT")
    if prof["phys_dt"]:
        badges.append(f"+{prof['phys_dt']} Phys DT")
    if prof["magic_dt"]:
        badges.append(f"+{prof['magic_dt']} Magic DT")
    if prof["magic_dr"]:
        badges.append(f"+{int(round(prof['magic_dr'] * 100))}% Magic DR")
    if prof["block_chance"]:
        badges.append(f"+{prof['block_chance']:g}% Block")
    if prof["armor_penetration"]:
        badges.append(f"+{int(round(prof['armor_penetration'] * 100))}% AP")
    if prof["mp_regen"]:
        badges.append(f"+{prof['mp_regen']} MP Regen")

    if eq_meta.get("is_anomalous"):
        elem_lbl = _format_element_label(str(eq_meta.get("element") or "arcane"), scenario)
        badges.append(f"⚡ Anomalous ({elem_lbl})")
    granted_sp = eq_meta.get("granted_spell")
    if isinstance(granted_sp, Mapping) and granted_sp.get("name"):
        badges.append(f"✨ Grants: {granted_sp['name']}")

    sig_passive = eq_meta.get("signature_passive")
    if isinstance(sig_passive, Mapping):
        sig_name = str(sig_passive.get("name") or "").strip()
        if sig_name:
            badges.append(f"Passive: {sig_name}")
        else:
            debuffs = sig_passive.get("on_hit_debuffs")
            if isinstance(debuffs, list) and debuffs and isinstance(debuffs[0], Mapping):
                badges.append(f"Passive: {debuffs[0].get('status', 'Resonant')} on hit")

    anom_passives = eq_meta.get("anomalous_passives")
    if isinstance(anom_passives, list):
        for p_entry in anom_passives:
            if isinstance(p_entry, Mapping) and str(p_entry.get("label") or "").strip():
                badges.append(str(p_entry["label"]).strip())

    if eq_meta.get("is_purified_relic"):
        badges.append("Purified Relic")

    cursed_db = eq_meta.get("cursed_drawback")
    if isinstance(cursed_db, Mapping) and str(cursed_db.get("label") or "").strip():
        badges.append(str(cursed_db["label"]).strip())
    elif eq_meta.get("is_cursed_relic"):
        badges.append("Cursed Relic")

    installed_mods = mod_b["mods"]
    if scenario is not None and is_moddable_item(eq_meta, scenario):
        mod_cap = max(get_mod_slot_capacity(str(eq_meta.get("quality_tier") or "standard")), len(installed_mods))
        if mod_cap > 0:
            badges.append(f"Mods {len(installed_mods)}/{mod_cap}")
    elif installed_mods:
        mod_cap = max(get_mod_slot_capacity(str(eq_meta.get("quality_tier") or "standard")), len(installed_mods))
        badges.append(f"Mods {len(installed_mods)}/{mod_cap}")

    combined_mods: Dict[str, Any] = dict(merge_normalized_stat_modifiers(eq_meta))
    for md_k, md_v in mod_b["stat_deltas"].items():
        md_low = str(md_k or "").strip().lower()
        if not md_v or md_low in _EMPTY_MOD_DELTA_SKIP or md_low in ("mult_delta", "projectile_damage_delta"):
            continue
        if isinstance(md_v, (int, float)) and not isinstance(md_v, bool):
            if isinstance(combined_mods.get(md_k), Mapping):
                continue
            combined_mods[md_k] = _safe_float(combined_mods.get(md_k, 0)) + float(md_v)

    for mk, mv in combined_mods.items():
        mk_low = str(mk or "").strip().lower()
        if not mv or mk_low in _EQUIPMENT_SKIP_MOD_KEYS:
            continue
        if mk_low.endswith("_convert"):
            raw_el = mk_low[:-8]
            canon_el = resolve_canonical_element(raw_el)
            if raw_el in emitted_convert_elems or canon_el in emitted_convert_elems:
                continue
            emitted_convert_elems.add(raw_el)
            emitted_convert_elems.add(canon_el)
        if mk_low == "elemental_amp" and isinstance(mv, Mapping):
            for amp_el, amp_val in mv.items():
                formatted_amp = format_stat_badge("elemental_amp", {amp_el: amp_val}, scenario=scenario)
                if formatted_amp:
                    badges.append(formatted_amp)
            continue
        formatted = format_stat_badge(mk, mv, scenario=scenario)
        if formatted:
            badges.append(formatted)
    return list(dict.fromkeys(badges))


def format_consumable_shop_badges(
    item: Mapping[str, Any] | None,
    *,
    scenario: dict[str, Any] | str | None = None,
    is_combat_enabled: bool = True,
) -> List[str]:
    """Return role- and scenario-aware badges for consumable shop cards."""
    if not isinstance(item, Mapping):
        return []
    from mechanics.items.consumables.metadata import (
        can_share_consumable,
        get_hybrid_restore_spec,
        is_combat_quick_belt_consumable,
        normalize_consumable_metadata,
        parse_consumable_metadata,
        parse_item_effect,
    )

    eff_combat = bool(is_combat_enabled)
    if eff_combat and scenario is not None:
        from content import scenario_data

        if not scenario_data.is_combat_enabled(scenario):
            eff_combat = False

    item_dict = dict(item)
    raw_meta = parse_consumable_metadata(item_dict) or {}
    norm_meta = normalize_consumable_metadata(raw_meta, item_dict)
    parsed = parse_item_effect(item_dict)
    tier = int(parsed.get("tier") or norm_meta.get("tier") or item_dict.get("tier") or 3)
    role = str(norm_meta.get("consumable_role") or parsed.get("consumable_role") or "potion").strip().lower()
    combat_usable = is_combat_quick_belt_consumable(item_dict)

    eff_tags = {str(t).strip().lower() for t in (norm_meta.get("effect_tags") or ())}
    purpose_tags = {str(t).strip().lower() for t in (norm_meta.get("purpose_tags") or ())}
    taste_labels = [
        str(t).strip().replace("_", " ").title()
        for t in (norm_meta.get("taste_tags") or ())
        if str(t).strip()
    ]
    dur_type = str(norm_meta.get("duration_type") or "").strip().lower()
    dur_val = int(norm_meta.get("duration_value") or 0)
    dur_label = (
        f"{dur_val}m"
        if (dur_val > 0 and dur_type == "minutes")
        else (f"{dur_val}t" if (dur_val > 0 and dur_type == "turns") else "")
    )

    thermal = str(norm_meta.get("thermal_effect") or "").strip().lower()
    has_morale = bool(norm_meta.get("morale_boost") or "morale_boost" in eff_tags or "morale" in purpose_tags)
    arch_id = str(norm_meta.get("archetype_id") or "").strip().lower()
    has_focus = bool(
        norm_meta.get("study_fatigue_shield")
        or arch_id in ("caffeine_brew", "herbal_tea")
        or "focus" in purpose_tags
        or "focus_buff" in eff_tags
    )
    shareable = can_share_consumable(item_dict)
    raw_buffs = parsed.get("buffs")
    buffs: Mapping[str, Any] = (
        raw_buffs
        if isinstance(raw_buffs, Mapping)
        else (norm_meta.get("buffs") if isinstance(norm_meta.get("buffs"), Mapping) else {})
    )

    badges: List[str] = []
    if not eff_combat:
        if has_focus:
            badges.append("Focus")
        if has_morale:
            badges.append("Morale")
        if thermal in ("warming", "cooling", "drying"):
            badges.append(thermal.title())
        non_combat_stat_keys = {
            "cha", "int", "per", "end", "agi", "luk",
            "social_dc_mod", "flirty_dc_mod", "vibe_bonus",
        }
        for bk, bv in buffs.items():
            bk_low = str(bk or "").strip().lower()
            if bk_low in non_combat_stat_keys:
                num = _safe_float(bv, 0.0)
                if num:
                    if bk_low in ("social_dc_mod", "flirty_dc_mod"):
                        badges.append(f"{int(round(num)):+d} {'Flirty' if 'flirty' in bk_low else 'Social'} DC")
                    elif bk_low == "vibe_bonus":
                        badges.append(f"{int(round(num)):+d} Vibe")
                    else:
                        badges.append(f"{int(round(num)):+d} {bk_low.upper()}")
        if dur_label:
            badges.append(f"Duration: {dur_label}")
        if taste_labels:
            badges.append(f"Taste: {', '.join(taste_labels[:2])}")
        if shareable:
            badges.append("Shareable")
        return list(dict.fromkeys(badges))

    hp_val = int(item_dict.get("hp_restore") or parsed.get("hp_restore") or 0)
    mp_val = int(item_dict.get("mp_restore") or parsed.get("mp_restore") or 0)
    if hp_val > 0 or "healing" in eff_tags:
        hp_floor, hp_pct = get_hybrid_restore_spec(tier, role=role, resource="hp")
        badges.append(f"HP: max({hp_floor}, {int(round(hp_pct * 100))}%)")
    if mp_val > 0 or "mana_restore" in eff_tags:
        mp_floor, mp_pct = get_hybrid_restore_spec(tier, role=role, resource="mp")
        badges.append(f"MP: max({mp_floor}, {int(round(mp_pct * 100))}%)")

    dmg_val = int(parsed.get("damage") or 0)
    if dmg_val > 0:
        delivery = str(norm_meta.get("delivery") or "").strip().lower()
        if delivery == "splash_aoe":
            badges.append(f"AoE DMG: {dmg_val}")
        else:
            badges.append(f"{dmg_val} DMG")

    t_kind = parsed.get("tactical_kind")
    if t_kind == "smoke_bomb":
        badges.append(f"+{int(parsed.get('vanish_eva_bonus') or 20)} Vanish")
    elif t_kind == "flashbang":
        badges.append("Blinded + Staggered")
    elif t_kind == "weapon_coating" and isinstance(parsed.get("weapon_coating"), Mapping):
        wc = parsed["weapon_coating"]
        badges.append(
            f"{_format_element_label(str(wc.get('element') or ''), scenario)} Coat ({int(wc.get('rounds') or 3)}r)"
        )

    ward_cluster = str(norm_meta.get("ward_cluster") or "").strip().lower()
    ward_pct = _safe_float(norm_meta.get("ward_pct"), 0.0)
    if ward_cluster and ward_pct:
        badges.append(f"+{int(round(ward_pct * 100))}% {_format_stat_label(ward_cluster)}")

    if parsed.get("cure_status"):
        badges.append("Cleanse")

    for bk, bv in buffs.items():
        bk_low = str(bk or "").strip().lower()
        fv = _safe_float(bv, 0.0)
        if not fv:
            continue
        if bk_low.endswith(("_pct", "_mult")) or bk_low in ("dr", "dr_add", "crit_flat", "tactile_excitement_mult"):
            pct_v = int(round(fv * 100)) if abs(fv) <= 1.0 else int(round(fv))
            lbl = bk_low.replace("_pct", "").replace("_mult", "").replace("_add", "").replace("_flat", "").upper()
            badges.append(f"{pct_v:+d}% {lbl}")
        else:
            lbl = bk_low.replace("_flat", "").replace("_mod", "").upper()
            badges.append(f"{int(round(fv)):+d} {lbl}")

    if not combat_usable:
        badges.append("OOC Prep")
        if dur_label:
            badges.append(f"Duration: {dur_label}")
        if thermal in ("warming", "cooling", "drying"):
            badges.append(thermal.title())
        if has_focus:
            badges.append("Focus")
        if has_morale:
            badges.append("Morale")
        if shareable:
            badges.append("Shareable")
    else:
        if dur_label:
            badges.append(f"Duration: {dur_label}")
        if (
            int(parsed.get("action_priority") or 0) >= 100
            or hp_val > 0
            or mp_val > 0
            or dmg_val > 0
            or bool(buffs)
            or bool(parsed.get("cure_status"))
            or t_kind is not None
        ):
            badges.append("+100 INIT")

    return list(dict.fromkeys(badges))


def build_vs_equipped_rows(
    eq_meta: Mapping[str, Any] | None,
    cur_meta: Mapping[str, Any] | None,
    *,
    target_slot: str,
    is_weapon_slot: bool,
    has_equipped: bool,
) -> List[Dict[str, Any]]:
    """Build consistent `vs_equipped` comparison rows exposing INIT, Phys DT, Magic DT, Magic DR/Ward, Crit, Block, Range, and MP Regen."""
    new_prof = resolve_effective_equipment_profile(eq_meta, is_weapon=is_weapon_slot, slot=target_slot)
    cur_prof = (
        resolve_effective_equipment_profile(cur_meta, is_weapon=is_weapon_slot, slot=target_slot)
        if has_equipped
        else {
            "init_mod": 0,
            "phys_dt": 0,
            "magic_dt": 0,
            "magic_dr": 0.0,
            "crit_bonus": 0.0,
            "block_chance": 0.0,
            "range_band": "",
            "mp_regen": 0,
            "multiplier": 0.0,
            "has_range_band": False,
            "projectile_base": 0,
            "has_projectile_base": False,
            "noise": 0,
            "has_noise": False,
            "armor_penetration": 0.0,
            "has_ap": False,
            "style": "",
        }
    )

    rows: List[Dict[str, Any]] = []
    if is_weapon_slot:
        d_mult = round(new_prof["multiplier"] - cur_prof["multiplier"], 2)
        rows.append({
            "label": "Multiplier",
            "current": f"{cur_prof['multiplier']:.2f}x",
            "new": f"{new_prof['multiplier']:.2f}x",
            "delta": d_mult,
            "is_upgrade": d_mult > 0,
        })

    if cur_prof["has_projectile_base"] or new_prof["has_projectile_base"]:
        d_pb = int(new_prof["projectile_base"] - cur_prof["projectile_base"])
        rows.append({
            "label": "Projectile Base",
            "current": f"{cur_prof['projectile_base']}",
            "new": f"{new_prof['projectile_base']}",
            "delta": d_pb,
            "is_upgrade": d_pb > 0,
        })

    d_init = int(new_prof["init_mod"] - cur_prof["init_mod"])
    rows.append({
        "label": "INIT",
        "current": f"{cur_prof['init_mod']:+d}",
        "new": f"{new_prof['init_mod']:+d}",
        "delta": d_init,
        "is_upgrade": d_init > 0,
    })

    d_phys = int(new_prof["phys_dt"] - cur_prof["phys_dt"])
    rows.append({
        "label": "Phys DT",
        "current": f"{cur_prof['phys_dt']} DT",
        "new": f"{new_prof['phys_dt']} DT",
        "delta": d_phys,
        "is_upgrade": d_phys > 0,
    })

    d_mdt = int(new_prof["magic_dt"] - cur_prof["magic_dt"])
    rows.append({
        "label": "Magic DT",
        "current": f"{cur_prof['magic_dt']} DT",
        "new": f"{new_prof['magic_dt']} DT",
        "delta": d_mdt,
        "is_upgrade": d_mdt > 0,
    })

    cur_mdr_pct = int(round(cur_prof["magic_dr"] * 100))
    new_mdr_pct = int(round(new_prof["magic_dr"] * 100))
    d_mdr = new_mdr_pct - cur_mdr_pct
    rows.append({
        "label": "Magic DR/Ward",
        "current": f"{cur_mdr_pct}%",
        "new": f"{new_mdr_pct}%",
        "delta": d_mdr,
        "is_upgrade": d_mdr > 0,
    })

    d_crit = round(new_prof["crit_bonus"] - cur_prof["crit_bonus"], 1)
    rows.append({
        "label": "Crit",
        "current": f"+{cur_prof['crit_bonus']:g}%",
        "new": f"+{new_prof['crit_bonus']:g}%",
        "delta": d_crit,
        "is_upgrade": d_crit > 0,
    })

    d_blk = round(new_prof["block_chance"] - cur_prof["block_chance"], 1)
    rows.append({
        "label": "Block",
        "current": f"{cur_prof['block_chance']:g}%",
        "new": f"{new_prof['block_chance']:g}%",
        "delta": d_blk,
        "is_upgrade": d_blk > 0,
    })

    if is_weapon_slot or cur_prof["range_band"] or new_prof["range_band"]:
        cur_r = cur_prof["range_band"].title() if cur_prof["range_band"] else "—"
        new_r = new_prof["range_band"].title() if new_prof["range_band"] else "—"
        rows.append({
            "label": "Range",
            "current": cur_r,
            "new": new_r,
            "delta": None,
            "change_type": "categorical",
            "display": f"{cur_r} → {new_r}" if cur_r != new_r else new_r,
            "is_upgrade": False,
        })

    if cur_prof["has_ap"] or new_prof["has_ap"]:
        cur_ap_pct = int(round(cur_prof["armor_penetration"] * 100))
        new_ap_pct = int(round(new_prof["armor_penetration"] * 100))
        d_ap = new_ap_pct - cur_ap_pct
        rows.append({
            "label": "AP",
            "current": f"{cur_ap_pct}%",
            "new": f"{new_ap_pct}%",
            "delta": d_ap,
            "is_upgrade": d_ap > 0,
        })

    if cur_prof["has_noise"] or new_prof["has_noise"]:
        d_noise = int(new_prof["noise"] - cur_prof["noise"])
        rows.append({
            "label": "Noise",
            "current": f"{cur_prof['noise']}",
            "new": f"{new_prof['noise']}",
            "delta": d_noise,
            "is_upgrade": d_noise < 0,
        })

    if cur_prof["style"] or new_prof["style"]:
        cur_st = cur_prof["style"].replace("_", " ").title() if cur_prof["style"] else "—"
        new_st = new_prof["style"].replace("_", " ").title() if new_prof["style"] else "—"
        rows.append({
            "label": "Style",
            "current": cur_st,
            "new": new_st,
            "delta": None,
            "change_type": "categorical",
            "display": f"{cur_st} → {new_st}" if cur_st != new_st else new_st,
            "is_upgrade": False,
        })

    d_mpr = int(new_prof["mp_regen"] - cur_prof["mp_regen"])
    rows.append({
        "label": "MP Regen",
        "current": f"+{cur_prof['mp_regen']}",
        "new": f"+{new_prof['mp_regen']}",
        "delta": d_mpr,
        "is_upgrade": d_mpr > 0,
    })

    cur_mods = merge_normalized_stat_modifiers(cur_meta if has_equipped else {})
    new_mods = merge_normalized_stat_modifiers(eq_meta)
    for k in sorted(set(cur_mods.keys()) | set(new_mods.keys())):
        k_low = str(k or "").strip().lower()
        if k_low in _EQUIPMENT_SKIP_MOD_KEYS or k_low.endswith("_convert"):
            continue
        raw_c = cur_mods.get(k, 0)
        raw_n = new_mods.get(k, 0)
        if isinstance(raw_c, Mapping) or isinstance(raw_n, Mapping):
            continue
        c_val = _safe_float(raw_c)
        n_val = _safe_float(raw_n)
        if c_val == 0 and n_val == 0:
            continue
        d_val = round(n_val - c_val, 2)
        rows.append({
            "label": _format_stat_label(k),
            "current": f"{c_val:+g}",
            "new": f"{n_val:+g}",
            "delta": d_val,
            "is_upgrade": d_val > 0,
        })
    return rows
