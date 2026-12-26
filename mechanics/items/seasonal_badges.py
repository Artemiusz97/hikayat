"""Pure Layer-2 badge and tag extraction helpers for seasonal, weather, and festival items."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Mapping

from mechanics.items.envelope import extract_item_envelope

_EQUIPMENT_SKIP_MOD_KEYS = frozenset({
    "init", "initiative", "init_mod",
    "magic_dt", "magic_dr", "magical_res", "magic_res",
    "phys_dt", "dt", "base_dt",
    "crit_bonus", "crit",
    "block_chance", "block",
    "mp_regen",
    "armor_penetration",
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


def format_stat_badge(stat_key: str, stat_val: Any) -> str:
    """Format a stat or resistance modifier cleanly for inventory inspection badges."""
    key_str = str(stat_key or "").strip()
    low = key_str.lower()
    if low.endswith("_res"):
        chan = low[:-4].replace("_", " ").title()
        return f"{int(float(stat_val)):+d}% {chan} Res"
    if low.endswith("_pct"):
        return f"{int(float(stat_val) * 100):+d}% {key_str[:-4].upper()}"
    return f"{float(stat_val):+g} {key_str.upper()}"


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

    phys_dt = int(round(_safe_float(meta.get("base_dt", meta.get("dt", type_dt.get("physical", 0))))))
    if meta.get("magic_dt") is not None:
        magic_dt = int(round(_safe_float(meta.get("magic_dt"))))
    elif mods.get("magic_dt") is not None:
        magic_dt = int(round(_safe_float(mods.get("magic_dt"))))
    elif type_dt.get("magical") is not None:
        magic_dt = int(round(_safe_float(type_dt.get("magical"))))
    elif isinstance(arch_data.get("type_dt"), Mapping) and arch_data["type_dt"].get("magical") is not None:
        magic_dt = int(round(_safe_float(arch_data["type_dt"].get("magical"))))
    else:
        magic_dt = 0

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

    crit_bonus = _safe_float(
        meta.get("crit_bonus")
        if meta.get("crit_bonus") is not None
        else (mods.get("crit_bonus") if mods.get("crit_bonus") is not None else mods.get("crit", 0.0))
    )
    block_chance = _safe_float(
        meta.get("block_chance")
        if meta.get("block_chance") is not None
        else (mods.get("block_chance") if mods.get("block_chance") is not None else mods.get("block", 0.0))
    )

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

    raw_mult = meta.get("multiplier")
    if raw_mult is None:
        raw_mult = meta.get("damage_mult", 1.0 if is_weapon else 0.0)
    mult = _safe_float(raw_mult, 1.0 if is_weapon else 0.0)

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

    stealth_prof = meta.get("stealth_profile") if isinstance(meta.get("stealth_profile"), Mapping) else {}
    has_noise = ("noise" in stealth_prof and stealth_prof.get("noise") is not None) or (meta.get("noise") is not None)
    noise = int(round(_safe_float(stealth_prof.get("noise") if "noise" in stealth_prof else meta.get("noise"), 0.0))) if has_noise else 0

    has_ap = (
        meta.get("armor_penetration") is not None
        or mods.get("armor_penetration") is not None
        or arch_data.get("armor_penetration") is not None
    )
    if meta.get("armor_penetration") is not None:
        armor_pen = _safe_float(meta.get("armor_penetration"), 0.0)
    elif mods.get("armor_penetration") is not None:
        armor_pen = _safe_float(mods.get("armor_penetration"), 0.0)
    else:
        armor_pen = _safe_float(arch_data.get("armor_penetration"), 0.0)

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


def format_equipment_stat_badges(
    eq_meta: Mapping[str, Any] | None,
    *,
    is_weapon: bool = False,
    is_narrative: bool = False,
) -> List[str]:
    """Build clean non-duplicated equipment stat badges exposing INIT, Phys/Magic DT, Magic DR, Crit, Block, Range, and MP Regen."""
    if not isinstance(eq_meta, Mapping):
        return []
    badges: List[str] = []
    if is_narrative:
        badges.append("Narrative Item")
        for mk, mv in merge_normalized_stat_modifiers(eq_meta).items():
            if mv:
                badges.append(format_stat_badge(mk, mv))
        return badges

    prof = resolve_effective_equipment_profile(eq_meta, is_weapon=is_weapon)
    if is_weapon:
        hand = eq_meta.get("handedness", "1H")
        badges.append(f"{prof['multiplier']:.2f}x DMG")
        if prof["crit_bonus"]:
            badges.append(f"+{prof['crit_bonus']:g}% Crit")
        badges.append(str(hand))
        if prof["range_band"]:
            badges.append(f"Range: {prof['range_band'].title()}")
        conv_pct = float(eq_meta.get("elem_convert_pct") or 0.0)
        conv_type = str(eq_meta.get("elem_convert_type") or "").strip()
        if conv_pct > 0 and conv_type:
            badges.append(f"{int(round(conv_pct * 100))}% {conv_type.title()}")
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
        badges.append(f"⚡ Anomalous ({str(eq_meta.get('element') or 'Arcane').title()})")
    granted_sp = eq_meta.get("granted_spell")
    if isinstance(granted_sp, dict) and granted_sp.get("name"):
        badges.append(f"✨ Grants: {granted_sp['name']}")

    for mk, mv in merge_normalized_stat_modifiers(eq_meta).items():
        if not mv or str(mk or "").strip().lower() in _EQUIPMENT_SKIP_MOD_KEYS:
            continue
        badges.append(format_stat_badge(mk, mv))
    return badges


def format_consumable_shop_badges(item: Mapping[str, Any] | None) -> List[str]:
    """Return Quick-Belt hybrid restore (`max(flat, X%)`), tactical effect, and `+100 INIT` badges for shop previews."""
    if not isinstance(item, Mapping):
        return []
    from mechanics.items.consumables.metadata import (
        get_hybrid_restore_spec,
        parse_consumable_metadata,
        parse_item_effect,
    )

    badges: List[str] = []
    meta = parse_consumable_metadata(dict(item)) or {}
    parsed = parse_item_effect(dict(item))
    tier = int(parsed.get("tier") or item.get("tier") or 3)
    floor_val, pct = get_hybrid_restore_spec(tier)
    pct_int = int(round(pct * 100))
    eff_tags = {str(t).strip().lower() for t in (meta.get("effect_tags") or ())}

    hp_val = int(item.get("hp_restore") or parsed.get("hp_restore") or 0)
    mp_val = int(item.get("mp_restore") or parsed.get("mp_restore") or 0)
    if hp_val > 0 or "healing" in eff_tags:
        badges.append(f"HP: max({floor_val}, {pct_int}%)")
    if mp_val > 0 or "mana_restore" in eff_tags:
        badges.append(f"MP: max({floor_val}, {pct_int}%)")
    if int(parsed.get("damage") or 0) > 0:
        badges.append(f"{int(parsed['damage'])} DMG")

    t_kind = parsed.get("tactical_kind")
    if t_kind == "smoke_bomb":
        badges.append(f"+{int(parsed.get('vanish_eva_bonus') or 20)} Vanish")
    elif t_kind == "flashbang":
        badges.append("Blinded + Staggered")
    elif t_kind == "weapon_coating" and isinstance(parsed.get("weapon_coating"), Mapping):
        wc = parsed["weapon_coating"]
        badges.append(f"{str(wc.get('element') or '').title()} Coat ({int(wc.get('rounds') or 3)}r)")

    if parsed.get("cure_status"):
        badges.append("Cleanse")
    for bk, bv in (parsed.get("buffs") or {}).items():
        if str(bk).endswith("_pct") or bk == "dr":
            badges.append(f"+{int(round(float(bv) * 100))}% {str(bk).replace('_pct', '').upper()}")
        else:
            badges.append(f"+{bv} {str(bk).upper()}")

    if int(parsed.get("action_priority") or 0) >= 100 or hp_val > 0 or mp_val > 0:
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
        if str(k or "").strip().lower() in _EQUIPMENT_SKIP_MOD_KEYS:
            continue
        c_val = _safe_float(cur_mods.get(k, 0))
        n_val = _safe_float(new_mods.get(k, 0))
        if c_val == 0 and n_val == 0:
            continue
        d_val = round(n_val - c_val, 2)
        rows.append({
            "label": k.upper(),
            "current": f"{c_val:+g}",
            "new": f"{n_val:+g}",
            "delta": d_val,
            "is_upgrade": d_val > 0,
        })
    return rows
