"""Canonical shop stock row annotator and stable SHA-1 item UID builder.

Belongs here: pure Layer-2 envelope stamping (`item_uid`, category, shelf, Back-Room lock,
`already_learned`, `compute_shop_item_pricing_detail` pricing breakdown, `vs_equipped`,
`stat_badges`, `seasonal_badges`). Does not belong here: DB queries or HTTP routing.
"""
from __future__ import annotations

import hashlib
import random
from typing import AbstractSet, Any, Dict, Mapping, Optional, Sequence

from content import scenario_data
from mechanics.economy.online_store import _CATEGORY_LABELS, infer_item_category
from mechanics.items.envelope import extract_item_envelope
from mechanics.items.equipment.slots import normalize_slot_alias
from mechanics.items.seasonal_badges import (
    build_vs_equipped_rows,
    extract_seasonal_badge_labels,
    format_consumable_shop_badges,
    format_equipment_stat_badges,
)
from mechanics.system.text_bounds import (
    DISPLAY_DESC_MAX_LEN,
    DISPLAY_TITLE_MAX_LEN,
    truncate_display_text,
)

from .pricing_factions import (
    calculate_balanced_price,
    compute_shop_item_pricing_detail,
)
from .shelves import _is_disallowed_spellbook_stock

_KEEP_ITEM_KEYS: tuple[str, ...] = (
    "effect", "metadata", "slot", "slot_cost", "category", "category_label",
    "badges", "requires_nsfw", "full_undergarment_set", "full_body",
    "schema_version", "archetype_id", "consumable_role", "combat_usable",
    "buff_slot", "taste_tags", "purpose_tags", "effect_tags",
    "hp_restore", "mp_restore", "buffs", "cure_status", "inflict_status",
    "damage", "secondary_trait", "element", "tags", "shelf", "back_room_min_rank",
    "is_premodded_showcase", "weather_promoted", "social_affinity_bonus",
)

_EQUIP_TYPES: frozenset[str] = frozenset({
    "weapon", "main weapon", "off-hand weapon", "armor", "shield",
    "head", "headwear", "face", "facewear", "eyewear", "mask",
    "top", "outer top", "inner top", "bottom", "gloves", "shoes",
    "accessory", "clothing", "lingerie", "bra", "underwear", "outerwear",
})
_CONSUMABLE_TYPES: frozenset[str] = frozenset({
    "potion", "food", "drink", "consumable", "remedy",
    "elixir", "coating", "throwable", "tactical",
})
_EXTRA_CATEGORY_LABELS: dict[str, str] = {
    **_CATEGORY_LABELS,
    "spellbooks": "Arcane",
    "items": "Items",
}


def compute_item_uid(
    *,
    session_id: int = 0,
    node_id: str = "",
    vendor_key: str = "",
    restock_day: int = 1,
    item: Mapping[str, Any],
    index: int = 0,
) -> str:
    """Compute a deterministic 12-char lowercase hex SHA-1 UID stable within a restock."""
    meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
    raw = "|".join((
        str(int(session_id or 0)),
        str(node_id or ""),
        str(vendor_key or ""),
        str(int(restock_day or 1)),
        str(index),
        str(item.get("name") or ""),
        str(item.get("item_type") or ""),
        str(item.get("slot") or meta.get("slot") or ""),
        str(item.get("shelf") or "standard"),
        str(int(item.get("price") or 0)),
    ))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _extract_spell_id(item: Mapping[str, Any], meta: Mapping[str, Any]) -> str:
    itype_low = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
    eff = str(item.get("effect") or "")
    is_sb = itype_low == "spellbook" or bool(meta.get("is_spellbook")) or eff.lstrip().startswith("[SPELLBOOK_JSON]")
    if not is_sb:
        return ""
    return str(meta.get("spell_id") or item.get("spell_id") or "").strip()


def _find_equipped_match(
    target_slot: str,
    equipped_items: Sequence[Mapping[str, Any]],
) -> Mapping[str, Any] | None:
    norm_target = normalize_slot_alias(target_slot) or target_slot
    if not norm_target:
        return None
    for eq in equipped_items or ():
        if not isinstance(eq, Mapping):
            continue
        eq_slot = normalize_slot_alias(eq.get("slot"), item=dict(eq)) or str(eq.get("slot") or "")
        if eq_slot == norm_target:
            return eq
    return None


def _clean_effect_summary(item: Mapping[str, Any], stat_badges: Sequence[str]) -> str:
    explicit = str(item.get("clean_effect") or "").strip()
    if explicit:
        return explicit
    raw_eff = str(item.get("effect") or "").strip()
    if raw_eff and not raw_eff.startswith("["):
        return raw_eff
    if stat_badges:
        return " • ".join(stat_badges[:4])
    return str(item.get("description") or "").strip()


def annotate_shop_stock(
    raw_stock: Sequence[dict[str, Any]],
    *,
    char: dict[str, Any] | None,
    equipped_items: Sequence[dict[str, Any]],
    shop_ctx: dict[str, Any],
    discount_pct: int,
    loyalty_disc_pct: int,
    haggle_disc_pct: int,
    patronage_rank: int,
    cha_disc_pct: int | None = None,
    learned_spell_ids: AbstractSet[str] = frozenset(),
    is_phone_shop: bool = False,
    store_mode: str = "",
    scen_key: str = "fantasy",
    session_id: int = 0,
    node_id: str = "",
    vendor_key: str = "",
    restock_day: int = 1,
) -> list[dict[str, Any]]:
    """Stamp canonical Spec §2.4 envelope fields onto raw shop stock entries.

    Discount contract:
    - If `cha_disc_pct` is explicitly provided (not `None`), components are stacked as
      `cha_disc_pct + haggle_disc_pct + loyalty_disc_pct` (capped at 40%).
    - If `cha_disc_pct` is `None`, `discount_pct` is treated as the bundled total discount:
      - When `shop_ctx.get("student_discount_applied")` is truthy, `cha_discount_pct=None`
        is passed straight through to `compute_shop_item_pricing_detail()` so `school_mart`'s
        `-20%` student discount is never double-counted.
      - When both `haggle_disc_pct` and `loyalty_disc_pct` are `0`, `discount_pct` is passed
        straight through (so `0` means `0%`; Charisma is never silently inferred from `char`).
      - When `haggle_disc_pct` or `loyalty_disc_pct` is non-zero, the Charisma remainder is
        derived as `max(0, discount_pct - haggle_disc_pct - loyalty_disc_pct)` (again without
        silently inferring Charisma from `char`).
    """
    eff_sid = int(session_id or shop_ctx.get("session_id") or 0)
    eff_nid = str(node_id or shop_ctx.get("node_id") or "")
    eff_vk = str(vendor_key or shop_ctx.get("vendor_key") or "")
    eff_day = int(restock_day or shop_ctx.get("restock_day") or 1)
    eff_store_mode = str(store_mode or shop_ctx.get("store_mode") or "").strip().lower()
    if is_phone_shop and not eff_store_mode:
        eff_store_mode = "online_general"

    pricing_ctx = dict(shop_ctx or {})
    if is_phone_shop:
        pricing_ctx.setdefault("is_phone_shop", True)
    if eff_store_mode:
        pricing_ctx["store_mode"] = eff_store_mode

    safe_haggle = max(0, int(haggle_disc_pct or 0))
    safe_loyalty = max(0, int(loyalty_disc_pct or 0))
    safe_disc = max(0, int(discount_pct or 0))
    student_bundled = bool(pricing_ctx.get("student_discount_applied"))
    cha_disc: int | None
    if cha_disc_pct is not None:
        cha_disc = max(0, int(cha_disc_pct))
        eff_haggle = safe_haggle
        eff_loyalty = safe_loyalty
    elif student_bundled:
        cha_disc = None
        eff_haggle = 0
        eff_loyalty = 0
    elif safe_haggle or safe_loyalty:
        cha_disc = max(0, safe_disc - safe_haggle - safe_loyalty)
        eff_haggle = safe_haggle
        eff_loyalty = safe_loyalty
    else:
        cha_disc = None
        eff_haggle = 0
        eff_loyalty = 0

    del char  # kept in signature for caller compatibility; discounts are explicit or bundled

    learned_set = {str(s).strip() for s in (learned_spell_ids or ()) if str(s or "").strip()}
    rank_val = max(0, int(patronage_rank or 0))
    seen_uids: set[str] = set()
    annotated: list[dict[str, Any]] = []

    for idx, raw_item in enumerate(raw_stock or ()):
        if not isinstance(raw_item, Mapping) or not raw_item.get("name"):
            continue
        item = dict(raw_item)
        meta = extract_item_envelope(
            item,
            prefixes=("[CONSUMABLE_JSON]", "[ITEM_JSON]", "[GEAR_JSON]", "[SPELLBOOK_JSON]"),
            merge_effect_and_metadata=True,
            normalize=False,
        )
        if not isinstance(item.get("metadata"), Mapping) and meta:
            item["metadata"] = meta

        item_uid = compute_item_uid(
            session_id=eff_sid,
            node_id=eff_nid,
            vendor_key=eff_vk,
            restock_day=eff_day,
            item=item,
            index=idx,
        )
        salt = 1
        while item_uid in seen_uids:
            item_uid = compute_item_uid(
                session_id=eff_sid,
                node_id=eff_nid,
                vendor_key=eff_vk,
                restock_day=eff_day,
                item=item,
                index=idx + salt * 10000,
            )
            salt += 1
        seen_uids.add(item_uid)

        cat_key = infer_item_category(item, store_mode=eff_store_mode or "online_general")
        cat_label = str(item.get("category_label") or _EXTRA_CATEGORY_LABELS.get(cat_key, cat_key.replace("_", " ").title()))

        shelf = str(item.get("shelf") or "standard").strip().lower()
        if shelf not in ("featured", "back_room", "standard"):
            shelf = "standard"

        raw_min_rank = item.get("back_room_min_rank")
        br_min_rank = int(raw_min_rank) if (shelf == "back_room" and raw_min_rank is not None) else None
        locked = bool(br_min_rank is not None and rank_val < br_min_rank)
        lock_reason = f"Requires Patronage Rank {br_min_rank}" if locked else ""

        spell_id = _extract_spell_id(item, meta)
        already_learned = bool(spell_id and spell_id in learned_set)

        base_price = max(1, int(item.get("price") or 15))
        pricing = compute_shop_item_pricing_detail(
            item,
            shop_ctx=pricing_ctx,
            discount_pct=safe_disc,
            cha_discount_pct=cha_disc,
            haggle_discount_pct=eff_haggle,
            loyalty_discount_pct=eff_loyalty,
        )

        itype_low = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
        slot_raw = str(item.get("slot") or meta.get("slot") or "").strip()
        is_weapon = itype_low in ("weapon", "main weapon", "off-hand weapon") or slot_raw in ("Weapon", "Main Weapon", "Off-Hand Weapon")
        is_equip = (is_weapon or itype_low in _EQUIP_TYPES or bool(slot_raw)) and itype_low not in _CONSUMABLE_TYPES and itype_low != "spellbook"
        is_consumable = (
            itype_low in _CONSUMABLE_TYPES
            or bool(meta.get("consumable_role") or item.get("consumable_role"))
        ) and not is_equip

        stat_badges: list[str] = []
        vs_equipped: list[dict[str, Any]] = []
        if is_consumable:
            stat_badges = format_consumable_shop_badges(item, scenario=scen_key)
        elif is_equip:
            stat_badges = format_equipment_stat_badges(meta, is_weapon=is_weapon, scenario=scen_key)
            target_slot = normalize_slot_alias(slot_raw, item=item) or slot_raw
            if target_slot:
                eq_match = _find_equipped_match(target_slot, equipped_items)
                cur_meta = (
                    extract_item_envelope(
                        eq_match,
                        prefixes=("[ITEM_JSON]", "[GEAR_JSON]"),
                        merge_effect_and_metadata=True,
                        normalize=False,
                    )
                    if eq_match is not None
                    else None
                )
                vs_equipped = build_vs_equipped_rows(
                    meta,
                    cur_meta,
                    target_slot=target_slot,
                    is_weapon_slot=is_weapon,
                    has_equipped=eq_match is not None,
                )
        elif itype_low == "spellbook":
            stat_badges = ["Spell"]

        seasonal_badges = extract_seasonal_badge_labels(item, eq_meta=meta)
        q_tier = str(item.get("quality_tier") or meta.get("quality_tier") or "").strip().lower() or None
        e_tier = str(item.get("enchantment_tier") or meta.get("enchantment_tier") or "").strip().lower() or None

        item.update({
            "item_uid": item_uid,
            "category": cat_key,
            "category_label": cat_label,
            "shelf": shelf,
            "back_room_min_rank": br_min_rank,
            "locked": locked,
            "lock_reason": lock_reason,
            "already_learned": already_learned,
            "base_price": base_price,
            "final_price": int(pricing["final_price"]),
            "applied_discount_pct": int(pricing["applied_discount_pct"]),
            "discount_breakdown": list(pricing["discount_breakdown"]),
            "delivery_markup_pct": int(pricing["delivery_markup_pct"]),
            "is_protected_price": bool(pricing["is_protected_price"]),
            "quality_tier": q_tier,
            "enchantment_tier": e_tier,
            "stat_badges": stat_badges,
            "seasonal_badges": seasonal_badges,
            "vs_equipped": vs_equipped,
            "clean_effect": _clean_effect_summary(item, stat_badges),
            "social_hints": list(item.get("social_hints") or ()),
            "tactical_hints": list(item.get("tactical_hints") or ()),
        })
        annotated.append(item)

    return annotated


def _generate_biased_equipment(
    scen_key: str,
    slot: str,
    tier: Optional[int],
    priv_bonus: bool,
    shop_ctx: Optional[Dict[str, Any]] = None,
    *,
    party_level: int = 1,
    quality_tier: Optional[str] = None,
    enchantment_tier: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Generate equipment with level-paced tiers and optional anomalous element/Faraday bias."""
    from mechanics.items import generate_random_equipment
    from mechanics.items.anomalous_gear import apply_anomalous_incursions_gear_rules
    from mechanics.items.envelope import serialize_item
    from mechanics.items.equipment.metadata import (
        canonicalize_enchantment_tier, canonicalize_quality_tier, roll_enchantment_tier, roll_quality_tier,
    )
    from mechanics.items.equipment.tables import LEGACY_TIER_TO_DUAL_AXIS, derive_legacy_tier

    eff_level = max(4 if priv_bonus else 1, int(party_level or 1))
    if tier in (1, 2, 3) and (not quality_tier or not enchantment_tier):
        def_q, def_e = LEGACY_TIER_TO_DUAL_AXIS.get(tier, ("standard", "none"))
        q_tier = canonicalize_quality_tier(quality_tier or def_q)
        e_tier = canonicalize_enchantment_tier(enchantment_tier or def_e)
    else:
        q_tier = canonicalize_quality_tier(quality_tier) if quality_tier else roll_quality_tier(level=eff_level)
        e_tier = canonicalize_enchantment_tier(enchantment_tier) if enchantment_tier else roll_enchantment_tier(level=eff_level, scenario=scen_key)
    eff_tier = derive_legacy_tier(q_tier, e_tier)
    norm_slot = normalize_slot_alias(slot) or slot
    gen_slot = "Weapon" if norm_slot in ("Main Weapon", "Off-Hand Weapon") else norm_slot
    eq = generate_random_equipment(
        scenario=scen_key, slot=gen_slot, tier=None, private_agency_bonus=priv_bonus,
        quality_tier=q_tier, enchantment_tier=e_tier, level=eff_level,
    )
    if norm_slot == "Off-Hand Weapon" and isinstance(eq, dict):
        for _ in range(8):
            handed = str((eq.get("metadata") or {}).get("handedness") or "").upper()
            mass = str((eq.get("metadata") or {}).get("mass") or "").lower()
            if handed == "1H" or (handed == "VERSATILE" and mass == "light"):
                break
            cand = generate_random_equipment(scenario=scen_key, slot="Weapon", tier=None, private_agency_bonus=priv_bonus, quality_tier=q_tier, enchantment_tier=e_tier, level=eff_level)
            if isinstance(cand, dict):
                eq = cand
        handed = str((eq.get("metadata") or {}).get("handedness") or "").upper()
        mass = str((eq.get("metadata") or {}).get("mass") or "").lower()
        if not (handed == "1H" or (handed == "VERSATILE" and mass == "light")):
            norm_slot = "Main Weapon"
    if not isinstance(eq, dict):
        return None
    if norm_slot in ("Main Weapon", "Off-Hand Weapon", "Face") and isinstance(eq.get("metadata"), dict):
        eq["slot"] = norm_slot
        eq["metadata"]["slot"] = norm_slot
        eq["effect"] = serialize_item(eq["metadata"])
    ctx = shop_ctx or {}
    if scenario_data.is_anomalous_incursions_scenario(scen_key):
        el_bias = tuple(ctx.get("faction_element_bias") or ())
        if el_bias and e_tier != "none" and random.random() < 0.25:
            apply_anomalous_incursions_gear_rules(eq, scenario=scen_key, slot=norm_slot, tier=eff_tier, private_agency_bonus=priv_bonus, force_anomalous=True, element=random.choice(el_bias))
            if isinstance(eq.get("metadata"), dict) and norm_slot in ("Main Weapon", "Off-Hand Weapon", "Face"):
                eq["slot"] = norm_slot
                eq["metadata"]["slot"] = norm_slot
                eq["effect"] = serialize_item(eq["metadata"])
        trait_bias = tuple(ctx.get("faction_trait_bias") or ())
        if ("faraday" in trait_bias or "stealth" in trait_bias) and norm_slot in ("Armor", "Outer Top", "Inner Top", "Top", "Shield", "Accessory 1", "Face") and random.random() < 0.25 and isinstance(eq.get("metadata"), dict):
            meta = eq["metadata"]
            s_mods = meta.setdefault("stat_modifiers", {})
            if isinstance(s_mods, dict):
                s_mods["electric_res"] = max(int(s_mods.get("electric_res") or 0), 15)
                s_mods["stealth"] = max(int(s_mods.get("stealth") or 0), 1)
            passives = meta.setdefault("anomalous_passives", [])
            if isinstance(passives, list):
                passives.append({"category": "combat_buff", "buff_name": "Faraday Counter-Surveillance Weave", "stat_target": "EVA", "bonus_val": 8, "tier": int(meta.get("tier") or eff_tier or 2), "label": "Faraday Counter-Surveillance Weave (+8% EVA / +15% Electric Res)"})
            eq["effect"] = serialize_item(meta)
    eq["price"] = calculate_balanced_price(eq.get("item_type", "Item"), eq.get("name", ""), tier=eq.get("tier", eff_tier), scen_key=scen_key, metadata=eq.get("metadata"))
    eq["quantity"] = 1
    return eq


def _normalize_shop_stock_entries(
    raw_entries: Sequence[dict[str, Any]],
    *,
    scen_key: str,
    undergarments_allowed: bool,
    is_phone_like: bool,
    effective_store_mode: str,
) -> list[dict[str, Any]]:
    from mechanics.economy.online_store import STORE_MODE_SCHOOL_MART, compute_phone_item_badges
    from mechanics.items import parse_item_tier
    from mechanics.items.equipment.slots import _classify_undergarment_kind, _collect_tags
    from mechanics.world.locations import is_school_scenario as _is_hs_scen

    stock: list[dict[str, Any]] = []
    for entry in raw_entries or ():
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        item_name = truncate_display_text(str(entry["name"]), DISPLAY_TITLE_MAX_LEN)
        item_type = str(entry.get("item_type", "Item"))[:30]
        if _is_disallowed_spellbook_stock(scen_key, item_type, item_name, str(entry.get("effect") or ""), entry.get("metadata")):
            continue
        meta = entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
        ug_kind = _classify_undergarment_kind(entry, meta, _collect_tags(entry, meta))
        itype_low = item_type.lower()
        slot_low = str(entry.get("slot") or meta.get("slot") or "").strip().lower()
        if not undergarments_allowed and (itype_low in ("bra", "bralette", "underwear", "panties", "briefs", "lingerie") or slot_low in ("bra", "underwear", "lingerie") or entry.get("requires_nsfw") or meta.get("requires_nsfw") or ug_kind in ("bra", "underwear") or (itype_low == "novelty" and ug_kind is not None)):
            continue
        if is_phone_like and (effective_store_mode == STORE_MODE_SCHOOL_MART or (_is_hs_scen(scen_key) and not scenario_data.is_nsfw_scenario(scen_key))):
            if itype_low in ("bra", "underwear", "lingerie", "weapon", "main weapon", "off-hand weapon", "shield", "armor", "spellbook", "novelty"):
                continue
        desc = truncate_display_text(str(entry.get("description", "")), DISPLAY_DESC_MAX_LEN)
        tier = parse_item_tier({"name": item_name, "description": desc, "item_type": item_type, "metadata": entry.get("metadata")})
        if is_phone_like and tier == 1:
            tier = 2
        price = int(entry.get("price") or 0) or calculate_balanced_price(item_type, item_name, tier=tier, scen_key=scen_key, metadata=entry.get("metadata"))
        try:
            qty = max(1, min(9, int(entry.get("quantity", 1))))
        except (TypeError, ValueError):
            qty = 1
        st_entry: dict[str, Any] = {"name": item_name, "item_type": item_type, "description": desc, "price": price, "quantity": qty, "tier": tier}
        for keep_k in _KEEP_ITEM_KEYS:
            if entry.get(keep_k) is not None:
                st_entry[keep_k] = entry[keep_k]
        if is_phone_like:
            st_entry.setdefault("category", infer_item_category(st_entry, store_mode=effective_store_mode or "online_general"))
            eff_combat = False if effective_store_mode == STORE_MODE_SCHOOL_MART else bool(scenario_data.is_combat_enabled(scen_key))
            st_entry.setdefault("badges", compute_phone_item_badges(st_entry, scenario=scen_key, is_combat_enabled=eff_combat))
        stock.append(st_entry)
    return stock


__all__ = [
    "_KEEP_ITEM_KEYS",
    "_generate_biased_equipment",
    "_normalize_shop_stock_entries",
    "annotate_shop_stock",
    "compute_item_uid",
]
