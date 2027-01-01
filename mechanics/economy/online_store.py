from __future__ import annotations

"""
Origin-aware Categorized Online Store & SchoolMart Catalog Builder.

Generates deterministic, daily-rotating Tier 2 / Tier 3 delivery catalogs
without LLM latency, gated by scenario tags (combat, magic, NSFW) and
player store mode (`online_general` vs `school_mart`).
"""

import random
import re
from typing import AbstractSet, Any, Mapping, Sequence

from content import scenario_data
from mechanics.items.consumables.metadata import (
    parse_consumable_metadata,
    serialize_consumable_metadata,
)
from mechanics.items.consumables.synthesizer import synthesize_consumable
from mechanics.items.envelope import extract_item_envelope, serialize_item
from mechanics.items.seasonal_badges import extract_seasonal_badge_labels
from mechanics.items.tags import derive_clothing_tags

STORE_MODE_ONLINE_GENERAL = "online_general"
STORE_MODE_SCHOOL_MART = "school_mart"
SCHOOL_MART_STUDENT_DISCOUNT_PCT = 20

_GENERAL_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("all", "All"),
    ("seasonal", "Seasonal / Festival"),
    ("food", "Food"),
    ("drinks", "Drinks"),
    ("meds", "Meds"),
    ("gifts", "Gifts"),
    ("clothing", "Clothing"),
    ("accessories", "Accessories"),
)

_COMBAT_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("weapons", "Weapons"),
    ("armor", "Armor"),
)

_SCHOOL_MART_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("all", "All"),
    ("seasonal", "Seasonal / Festival"),
    ("food", "Snacks & Food"),
    ("drinks", "Drinks"),
    ("stationery", "Study & Stationery"),
    ("apparel", "Apparel"),
    ("gifts", "Gifts"),
    ("meds", "First-Aid"),
)

_CATEGORY_LABELS: dict[str, str] = {
    "all": "All",
    "seasonal": "Seasonal / Festival",
    "food": "Food",
    "drinks": "Drinks",
    "meds": "Meds",
    "gifts": "Gifts",
    "clothing": "Clothing",
    "accessories": "Accessories",
    "weapons": "Weapons",
    "armor": "Armor",
    "arcane": "Arcane",
    "adult": "Adult",
    "stationery": "Study & Stationery",
    "apparel": "Apparel",
}


def is_school_mart_requested(store_mode: str | None) -> bool:
    """Return True if the raw query/request explicitly selects the SchoolMart student storefront."""
    raw = str(store_mode or "").strip().lower()
    return raw in ("school_mart", "school_shop", "schoolmart", "campus_mart", "campus_shop")


def normalize_phone_store_mode(store_mode: str | None, *, is_student: bool = False) -> str:
    """Normalize store_mode to `'school_mart'` (only when `is_student=True`) or `'online_general'`."""
    if is_student and is_school_mart_requested(store_mode):
        return STORE_MODE_SCHOOL_MART
    return STORE_MODE_ONLINE_GENERAL


def is_magic_combat_scenario(scen_key: str) -> bool:
    """Return True for combat worlds in ``arcane`` or ``tech_protocol`` spell mode (excluding school presets)."""
    if not scenario_data.is_combat_enabled(scen_key):
        return False
    if scenario_data.is_school_scenario(scen_key):
        return False
    from mechanics.magic.spells import resolve_spell_system_mode
    return resolve_spell_system_mode(scen_key) in ("arcane", "tech_protocol")


def _has_combat_gear_tab(scen_key: str) -> bool:
    tags = {str(t).strip().lower() for t in scenario_data.get_scenario_tags(scen_key)}
    if not scenario_data.is_combat_enabled(scen_key):
        return False
    if scenario_data.is_school_scenario(scen_key):
        return False
    if "slice_of_life" in tags and not (tags & {"fantasy", "isekai", "urban_fantasy", "cyberpunk", "space", "steampunk", "post_apocalypse", "horror"}):
        return False
    return True


def _resolve_store_theme(scen_key: str) -> str:
    if scenario_data.is_anomalous_incursions_scenario(scen_key):
        return "anomalous_incursions"
    if scenario_data.is_school_scenario(scen_key):
        return "modern"
    k = str(scen_key or "").strip().lower()
    tags = {str(t).strip().lower() for t in scenario_data.get_scenario_tags(scen_key)}
    if "cyberpunk" in tags or "cyberpunk" in k:
        return "cyberpunk"
    if "space" in tags or any(tok in k for tok in ("sci_fi", "scifi", "space")):
        return "sci_fi"
    if "steampunk" in tags or "steampunk" in k:
        return "steampunk"
    if "post_apocalypse" in tags or "apocalypse" in k:
        return "post_apocalypse"
    if tags & {"fantasy", "isekai"}:
        return "fantasy"
    return "modern"


def get_eligible_phone_store_categories(
    scen_key: str,
    *,
    store_mode: str = STORE_MODE_ONLINE_GENERAL,
    is_nsfw: bool | None = None,
) -> list[dict[str, str]]:
    """Return ordered list of `{key, label}` tabs eligible for this scenario and store mode."""
    if store_mode == STORE_MODE_SCHOOL_MART:
        return [{"key": k, "label": lbl} for k, lbl in _SCHOOL_MART_CATEGORIES]

    nsfw_on = scenario_data.is_nsfw_scenario(scen_key) if is_nsfw is None else bool(is_nsfw)
    cats = [{"key": k, "label": lbl} for k, lbl in _GENERAL_CATEGORIES]
    if _has_combat_gear_tab(scen_key):
        for k, lbl in _COMBAT_CATEGORIES:
            cats.append({"key": k, "label": lbl})
    if is_magic_combat_scenario(scen_key):
        theme = _resolve_store_theme(scen_key)
        arcane_lbl = (
            "Schematics" if theme == "steampunk"
            else ("Datapads" if theme in ("cyberpunk", "sci_fi") else "Arcane")
        )
        cats.append({"key": "arcane", "label": arcane_lbl})
    if nsfw_on:
        cats.append({"key": "adult", "label": "Adult"})
    return cats


def compute_phone_item_badges(
    item: Mapping[str, Any],
    *,
    scenario: str | None = None,
    is_combat_enabled: bool | None = None,
) -> list[str]:
    """Compute concise player-facing effect badges exposing combat stats & Quick-Belt previews for online stores."""
    from mechanics.items.seasonal_badges import (
        format_consumable_shop_badges,
        format_equipment_stat_badges,
    )

    if is_combat_enabled is not None:
        eff_combat = bool(is_combat_enabled)
    elif scenario is not None:
        eff_combat = bool(scenario_data.is_combat_enabled(scenario))
    else:
        eff_combat = True

    badges: list[str] = []
    meta = extract_item_envelope(
        item,
        prefixes=("[CONSUMABLE_JSON]", "[ITEM_JSON]", "[GEAR_JSON]", "[SPELLBOOK_JSON]"),
    )
    itype_low = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
    slot_str = str(item.get("slot") or meta.get("slot") or "").strip()
    is_weapon_row = (
        itype_low in ("weapon", "main weapon", "off-hand weapon")
        or slot_str in ("Weapon", "Main Weapon", "Off-Hand Weapon")
    )
    is_equip_row = is_weapon_row or itype_low in ("armor", "shield", "head", "headwear", "face", "facewear", "gloves", "shoes", "accessory", "clothing")
    is_consumable_row = itype_low in (
        "potion", "food", "drink", "consumable", "remedy", "elixir", "coating", "throwable", "tactical"
    ) or bool(
        item.get("hp_restore") or item.get("mp_restore") or meta.get("hp_restore") or meta.get("mp_restore") or meta.get("effect_tags") or meta.get("consumable_role")
    )

    if is_consumable_row:
        badges.extend(
            format_consumable_shop_badges(
                item,
                scenario=scenario,
                is_combat_enabled=eff_combat,
            )
        )
    elif is_equip_row:
        badges.extend(format_equipment_stat_badges(meta, is_weapon=is_weapon_row, is_narrative=False))

    social_mods = meta.get("social_modifiers") if isinstance(meta.get("social_modifiers"), Mapping) else {}
    aff = int(meta.get("social_affinity_bonus") or item.get("social_affinity_bonus") or 0)
    if aff > 0 or itype_low == "gift":
        badges.append("+Affinity")
    if social_mods.get("cha") and not any("CHA" in b for b in badges):
        badges.append(f"+{int(social_mods['cha'])} CHA")
    for s_badge in extract_seasonal_badge_labels(item, eq_meta=meta):
        if s_badge not in badges:
            badges.append(s_badge)
    if str(item.get("category") or "").lower() == "adult" or itype_low in ("lingerie", "bra", "underwear", "novelty"):
        badges.append("NSFW")
    if itype_low == "spellbook":
        badges.append("Spell")
    return list(dict.fromkeys(badges))


def is_legacy_flat_phone_stock(inventory: list[dict] | None) -> bool:
    """Return True if an existing non-empty phone stock lacks v2 category metadata."""
    if not inventory or not isinstance(inventory, list):
        return False
    valid_items = [it for it in inventory if isinstance(it, dict) and it.get("name")]
    if not valid_items:
        return False
    return any(not str(it.get("category") or "").strip() for it in valid_items)


def infer_item_category(item: Mapping[str, Any], *, store_mode: str = STORE_MODE_ONLINE_GENERAL) -> str:
    """Infer a category key for fallback/mocked items lacking an explicit `category` field."""
    explicit = str(item.get("category") or "").strip().lower()
    if explicit:
        return explicit
    itype = str(item.get("item_type") or item.get("type") or "").strip().lower()
    name_low = str(item.get("name") or "").strip().lower()
    if itype in ("lingerie", "bra", "underwear", "bralette", "panties", "briefs", "novelty") or any(w in name_low for w in ("lingerie", "corset", "massage oil", "cuffs")):
        return "adult"
    if itype == "spellbook":
        return "arcane"
    if itype in ("weapon", "main weapon", "off-hand weapon"):
        return "weapons"
    if itype in ("armor", "shield", "head", "headwear"):
        return "armor"
    if itype in ("food", "snack"):
        return "food"
    if itype == "drink":
        return "drinks"
    if itype in ("potion",):
        return "meds"
    if itype in ("gift",):
        return "gifts"
    if itype in ("clothing", "top", "outer top", "inner top", "bottom", "gloves", "shoes", "outerwear"):
        return "apparel" if store_mode == STORE_MODE_SCHOOL_MART else "clothing"
    if itype in ("accessory", "gadget", "face", "facewear", "eyewear", "mask"):
        return "accessories"
    if itype in ("stationery", "study aid"):
        return "stationery" if store_mode == STORE_MODE_SCHOOL_MART else "gifts"
    if any(w in name_low for w in ("medkit", "bandage", "tonic", "antidote", "vitamin", "stim")):
        return "meds"
    if any(w in name_low for w in ("energy drink", "latte", "tea", "coffee", "soda", "elixir")):
        return "drinks"
    if any(w in name_low for w in ("bento", "croissant", "ramen", "ration", "bread")):
        return "food"
    return "stationery" if store_mode == STORE_MODE_SCHOOL_MART else "accessories"


def _make_consumable(
    name: str,
    *,
    category: str,
    item_type: str,
    description: str,
    tier: int,
    price: int,
    quantity: int,
    hp_restore: int = 0,
    mp_restore: int = 0,
    buffs: dict[str, Any] | None = None,
    cure_status: list[str] | None = None,
    taste_tags: list[str] | None = None,
    purpose_tags: list[str] | None = None,
    effect_tags: list[str] | None = None,
    social_affinity_bonus: int = 0,
) -> dict[str, Any]:
    clamped_tier = 2 if int(tier or 3) <= 2 else 3
    meta: dict[str, Any] = {
        "name": name,
        "item_type": item_type,
        "tier": clamped_tier,
        "purpose_tags": list(purpose_tags or ["utility"]),
        "effect_tags": list(effect_tags or []),
        "taste_tags": list(taste_tags or []),
        "hp_restore": int(hp_restore or 0),
        "mp_restore": int(mp_restore or 0),
        "buffs": dict(buffs or {}),
        "cure_status": list(cure_status or []),
        "damage": 0,
    }
    if social_affinity_bonus:
        meta["social_affinity_bonus"] = int(social_affinity_bonus)
    if category == "adult":
        meta["requires_nsfw"] = True
    cat_label = _CATEGORY_LABELS.get(category, category.title())
    item = {
        "name": name,
        "item_type": item_type,
        "description": description,
        "price": max(1, int(price)),
        "quantity": max(1, int(quantity)),
        "tier": clamped_tier,
        "category": category,
        "category_label": cat_label,
        "hp_restore": int(hp_restore or 0),
        "mp_restore": int(mp_restore or 0),
        "metadata": meta,
        "effect": serialize_consumable_metadata(meta),
    }
    if category == "adult":
        item["requires_nsfw"] = True
    item["badges"] = compute_phone_item_badges(item)
    return item


def _wrap_synth_phone_item(
    archetype_id: str,
    *,
    category: str,
    tier: int,
    genre: str,
    scen_key: str,
    is_combat_enabled: bool,
    taste_tags: list[str] | None = None,
    is_nsfw: bool = False,
    is_child: bool = False,
    quantity: int = 4,
    name_override: str | None = None,
) -> dict[str, Any]:
    clamped_tier = 2 if int(tier or 3) <= 2 else 3
    item = synthesize_consumable(
        archetype_id,
        tier=clamped_tier,
        genre=genre,
        taste_tags=taste_tags,
        is_nsfw=is_nsfw,
        is_child=is_child,
        name_override=name_override,
    )
    meta = parse_consumable_metadata(item) or {}
    item["category"] = category
    item["category_label"] = _CATEGORY_LABELS.get(category, category.title())
    item["quantity"] = max(1, int(quantity))
    item["metadata"] = meta
    if category == "adult" or meta.get("requires_nsfw"):
        item["requires_nsfw"] = True
    item["badges"] = compute_phone_item_badges(
        item,
        scenario=scen_key,
        is_combat_enabled=is_combat_enabled,
    )
    return item


def _make_equipment_entry(
    name: str,
    *,
    category: str,
    item_type: str,
    slot: str,
    description: str,
    tier: int,
    price: int,
    quantity: int = 2,
    damage_mult: float | None = None,
    dt: int = 0,
    stat_modifiers: dict[str, Any] | None = None,
    social_affinity_bonus: int = 0,
    social_flags: list[str] | None = None,
    style: str = "casual",
    handedness: str | None = None,
    archetype: str | None = None,
    extra_tags: Sequence[str] | None = None,
    full_undergarment_set: bool | None = None,
    full_body: bool | None = None,
    requires_nsfw: bool | None = None,
) -> dict[str, Any]:
    clamped_tier = 2 if int(tier or 3) <= 2 else 3
    base_dt_val = int(dt or 0)
    mods = {
        str(k): v
        for k, v in (stat_modifiers or {}).items()
        if not (base_dt_val > 0 and str(k).lower() == "dt")
        and str(k).lower() not in ("str", "str_", "per", "per_", "end", "end_", "cha", "int", "int_", "agi", "luk", "luck")
    }
    is_ug = item_type in ("Lingerie", "Bra", "Underwear")
    eff_requires_nsfw = bool(category == "adult" or is_ug) if requires_nsfw is None else bool(requires_nsfw)
    if item_type in ("Clothing", "Lingerie", "Bra", "Underwear"):
        tags_list = list(derive_clothing_tags(style=style, social_vibe=list(social_flags or [])) or [])
        if is_ug and eff_requires_nsfw and "lingerie" not in {str(t).lower() for t in tags_list}:
            tags_list.append("lingerie")
    else:
        tags_list = [item_type.lower(), f"tier_{clamped_tier}"]
    for et in (extra_tags or ()):
        clean_et = str(et or "").strip()
        if clean_et and clean_et.lower() not in {str(t).lower() for t in tags_list}:
            tags_list.append(clean_et)

    meta: dict[str, Any] = {
        "name": name,
        "description": description,
        "tier": clamped_tier,
        "tier_name": "Superior" if clamped_tier == 2 else "Standard",
        "slot": slot,
        "item_type": item_type,
        "base_dt": base_dt_val,
        "dt": base_dt_val,
        "type_dt": {},
        "stat_modifiers": mods,
        "social_modifiers": {},
        "tags": tags_list,
    }
    if damage_mult is not None:
        meta["multiplier"] = float(damage_mult)
    if handedness:
        meta["handedness"] = handedness
    if archetype:
        meta["archetype"] = archetype
    if social_affinity_bonus:
        meta["social_affinity_bonus"] = int(social_affinity_bonus)
    if social_flags:
        meta["social_flags"] = list(social_flags)
    if full_undergarment_set is not None:
        meta["full_undergarment_set"] = bool(full_undergarment_set)
    if full_body is not None:
        meta["full_body"] = bool(full_body)
    if eff_requires_nsfw:
        meta["requires_nsfw"] = True
    item = {
        "name": name,
        "item_type": item_type,
        "slot": slot,
        "slot_cost": 1,
        "description": description,
        "price": max(1, int(price)),
        "quantity": max(1, int(quantity)),
        "tier": clamped_tier,
        "category": category,
        "category_label": _CATEGORY_LABELS.get(category, category.title()),
        "metadata": meta,
        "effect": serialize_item(meta),
    }
    if full_undergarment_set:
        item["full_undergarment_set"] = True
    if eff_requires_nsfw:
        item["requires_nsfw"] = True
    item["badges"] = compute_phone_item_badges(item)
    return item


def _rotate_pick(pool: list[dict[str, Any]], *, day: int, count: int, pinned_first: int = 0) -> list[dict[str, Any]]:
    if len(pool) <= count:
        return [dict(x) for x in pool]
    pinned = [dict(x) for x in pool[:pinned_first]]
    rest = pool[pinned_first:]
    if not rest:
        return pinned
    offset = max(0, int(day or 1) - 1) % len(rest)
    rotated = rest[offset:] + rest[:offset]
    needed = max(0, count - len(pinned))
    return pinned + [dict(x) for x in rotated[:needed]]


def _build_non_combat_meds_pool(
    *,
    genre: str,
    scen_key: str,
    is_combat_enabled: bool = False,
) -> list[dict[str, Any]]:
    """Build wellness/first-aid meds stock with non-empty non-combat badges (no mana/combat potions)."""
    return [
        _wrap_synth_phone_item(
            "caffeine_brew",
            category="meds",
            tier=2,
            genre=genre,
            scen_key=scen_key,
            is_combat_enabled=is_combat_enabled,
            taste_tags=["coffee", "caffeine"],
            quantity=3,
            name_override="Restorative Focus Vitamin Shot",
        ),
        _wrap_synth_phone_item(
            "herbal_tea",
            category="meds",
            tier=3,
            genre=genre,
            scen_key=scen_key,
            is_combat_enabled=is_combat_enabled,
            taste_tags=["herbal", "tea"],
            quantity=4,
            name_override="Soothing Apothecary Herbal Tonic",
        ),
        _wrap_synth_phone_item(
            "warm_comfort",
            category="meds",
            tier=3,
            genre=genre,
            scen_key=scen_key,
            is_combat_enabled=is_combat_enabled,
            taste_tags=["warm", "sweet"],
            quantity=4,
            name_override="Warm Ginger Recovery Brew",
        ),
        _wrap_synth_phone_item(
            "chilled_refresh",
            category="meds",
            tier=3,
            genre=genre,
            scen_key=scen_key,
            is_combat_enabled=is_combat_enabled,
            taste_tags=["citrus", "refreshing"],
            quantity=4,
            name_override="Cooling Electrolyte Citrus Relief",
        ),
    ]


def _build_school_mart_pools(day: int, *, scen_key: str = "high_school_drama") -> dict[str, list[dict[str, Any]]]:
    from mechanics.magic.spells import resolve_spell_system_mode

    eff_combat = bool(scenario_data.is_combat_enabled(scen_key) and _has_combat_gear_tab(scen_key))
    food_pool = [
        _wrap_synth_phone_item("hearty_meal", category="food", tier=2, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, taste_tags=["savory"], quantity=4),
        _wrap_synth_phone_item("sweet_comfort", category="food", tier=3, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, taste_tags=["sweet", "bakery"], quantity=5),
        _wrap_synth_phone_item("trail_ration", category="food", tier=3, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, taste_tags=["savory"], quantity=5),
        _wrap_synth_phone_item("fresh_delicate", category="food", tier=2, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, taste_tags=["vegetarian"], quantity=4),
        _wrap_synth_phone_item("spiced_dish", category="food", tier=2, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, taste_tags=["spicy", "hearty"], quantity=3),
    ]
    drinks_pool = [
        _wrap_synth_phone_item("caffeine_brew", category="drinks", tier=2, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, taste_tags=["tea", "caffeine"], quantity=4),
        _wrap_synth_phone_item("chilled_refresh", category="drinks", tier=3, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, taste_tags=["boba", "sweet"], quantity=5),
        _wrap_synth_phone_item("caffeine_brew", category="drinks", tier=3, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, taste_tags=["coffee", "caffeine"], quantity=5),
        _wrap_synth_phone_item("chilled_refresh", category="drinks", tier=3, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, taste_tags=["citrus", "refreshing"], quantity=5),
        _wrap_synth_phone_item("herbal_tea", category="drinks", tier=2, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, taste_tags=["tea", "sweet"], quantity=3),
    ]
    stationery_pool = [
        _make_consumable("Portable Fast-Charger Power Bank", category="stationery", item_type="Gadget", description="Compact campus USB-C battery pack keeping study tablets charged.", tier=2, price=45, quantity=2, buffs={"int": 1}, purpose_tags=["utility"]),
        _make_consumable("Exam Cram Flashcards", category="stationery", item_type="Study Aid", description="Color-coded revision deck boosting test recall.", tier=2, price=18, quantity=4, buffs={"int": 1}, purpose_tags=["utility"]),
        _make_consumable("A5 Grid Study Notebook Pack", category="stationery", item_type="Stationery", description="Three fountain-pen friendly notebooks bound in matte slate.", tier=3, price=14, quantity=5, purpose_tags=["utility"]),
        _make_consumable("Pastel Gel Pen & Highlighter Set", category="stationery", item_type="Stationery", description="Quick-dry study pens and soft pastel markers.", tier=3, price=12, quantity=5, purpose_tags=["utility"]),
        _make_consumable("Quiet Noise-Reducing Earbuds", category="stationery", item_type="Gadget", description="Campus-approved study earbuds for blocking library chatter.", tier=2, price=55, quantity=2, buffs={"per": 1}, purpose_tags=["utility"]),
    ]
    apparel_pool = [
        _make_equipment_entry("Pressed Navy School Blazer", category="apparel", item_type="Clothing", slot="Outer Top", description="Crisp student blazer with breathable lining for homeroom.", tier=2, price=75, quantity=2, stat_modifiers={"eva": 2}, social_affinity_bonus=2, social_flags=["neat", "academic"], style="academic_uniform"),
        _make_equipment_entry("Campus Varsity Track Jacket", category="apparel", item_type="Clothing", slot="Outer Top", description="Lightweight athletic zip jacket approved for PE and club commutes.", tier=3, price=48, quantity=3, stat_modifiers={"eva": 3}, social_flags=["athletic", "cool"], style="athletic"),
        _make_equipment_entry("Comfy Oversized Knit Cardigan", category="apparel", item_type="Clothing", slot="Outer Top", description="Soft cream cardigan worn over crisp school shirts.", tier=2, price=68, quantity=2, stat_modifiers={"eva": 1}, social_affinity_bonus=2, social_flags=["cozy", "preppy"], style="preppy"),
        _make_equipment_entry("Classic Dark Pleated Trousers & Skirt Set", category="apparel", item_type="Clothing", slot="Bottom", description="Tailored student-cut uniform bottoms built for daily wear.", tier=3, price=42, quantity=3, stat_modifiers={"eva": 2}, social_flags=["neat"], style="academic_uniform"),
        _make_equipment_entry("Cushioned Campus Canvas Sneakers", category="apparel", item_type="Clothing", slot="Shoes", description="Clean everyday court sneakers sized for dashing before first bell.", tier=3, price=44, quantity=3, stat_modifiers={"eva": 3}, social_flags=["comfortable"], style="casual"),
    ]
    gifts_pool = [
        _make_consumable("Cute Mascot Phone Charm", category="gifts", item_type="Gift", description="Adorable acrylic charm loved by classmates.", tier=2, price=28, quantity=3, social_affinity_bonus=2, purpose_tags=["gift"], effect_tags=["morale_boost"]),
        _make_consumable("Gourmet Truffle Chocolates", category="gifts", item_type="Gift", description="Ribbons-wrapped chocolate assortment ideal for sharing.", tier=2, price=38, quantity=3, social_affinity_bonus=2, taste_tags=["sweet"], purpose_tags=["gift"], effect_tags=["morale_boost"]),
        _make_consumable("Sakura Pressed-Bookmark Gift Set", category="gifts", item_type="Gift", description="Laminated cherry-blossom bookmarks tucked inside a kraft envelope.", tier=3, price=18, quantity=4, social_affinity_bonus=1, purpose_tags=["gift"]),
        _make_consumable("Scented Lavender Hand Cream", category="gifts", item_type="Gift", description="Calming pocket hand lotion popular around campus.", tier=3, price=24, quantity=4, social_affinity_bonus=1, purpose_tags=["gift"]),
        _make_consumable("Plush Shiba Keyring Mascot", category="gifts", item_type="Gift", description="Soft mini plushie ready to clip onto any school bag.", tier=2, price=32, quantity=3, social_affinity_bonus=2, purpose_tags=["gift"]),
    ]
    if not eff_combat and resolve_spell_system_mode(scen_key) == "none":
        meds_pool = _build_non_combat_meds_pool(
            genre="high_school",
            scen_key=scen_key,
            is_combat_enabled=eff_combat,
        )
    else:
        meds_pool = [
            _wrap_synth_phone_item("burst_heal", category="meds", tier=3, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, quantity=4),
            _wrap_synth_phone_item("panacea_elixir", category="meds", tier=3, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, quantity=4),
            _wrap_synth_phone_item("rejuvenation_draught", category="meds", tier=2, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, quantity=3),
            _wrap_synth_phone_item("burst_mana", category="meds", tier=2, genre="high_school", scen_key=scen_key, is_combat_enabled=eff_combat, quantity=3),
        ]
    return {
        "food": _rotate_pick(food_pool, day=day, count=4, pinned_first=1),
        "drinks": _rotate_pick(drinks_pool, day=day, count=4, pinned_first=1),
        "stationery": _rotate_pick(stationery_pool, day=day, count=4, pinned_first=1),
        "apparel": _rotate_pick(apparel_pool, day=day, count=4),
        "gifts": _rotate_pick(gifts_pool, day=day, count=4),
        "meds": _rotate_pick(meds_pool, day=day, count=4),
    }


def _build_general_theme_pools(
    theme: str,
    scen_key: str,
    *,
    day: int,
    has_combat: bool,
    has_arcane: bool,
    is_nsfw: bool,
    is_child_player: bool = False,
) -> dict[str, list[dict[str, Any]]]:
    from mechanics.magic.spells import resolve_spell_system_mode

    eff_combat = bool(scenario_data.is_combat_enabled(scen_key))
    is_non_combat_non_magic = (not eff_combat or not has_combat) and resolve_spell_system_mode(scen_key) == "none"
    pool_combat = bool(eff_combat and has_combat and not is_non_combat_non_magic)
    skin_genre = theme if theme in ("fantasy", "cyberpunk", "sci_fi", "steampunk", "post_apocalypse", "anomalous_incursions") else "high_school"

    food_pool = [
        _wrap_synth_phone_item("hearty_meal", category="food", tier=2, genre=skin_genre, scen_key=scen_key, is_combat_enabled=pool_combat, taste_tags=["savory", "hearty"], quantity=4),
        _wrap_synth_phone_item("spiced_dish", category="food", tier=3, genre=skin_genre, scen_key=scen_key, is_combat_enabled=pool_combat, taste_tags=["spicy", "savory"], quantity=5),
        _wrap_synth_phone_item("sweet_comfort", category="food", tier=3, genre=skin_genre, scen_key=scen_key, is_combat_enabled=pool_combat, taste_tags=["sweet", "bakery"], quantity=5),
        _wrap_synth_phone_item("fresh_delicate", category="food", tier=2, genre=skin_genre, scen_key=scen_key, is_combat_enabled=pool_combat, quantity=4),
        _wrap_synth_phone_item("trail_ration", category="food", tier=3, genre=skin_genre, scen_key=scen_key, is_combat_enabled=pool_combat, quantity=5),
    ]
    drinks_pool = [
        _wrap_synth_phone_item("caffeine_brew", category="drinks", tier=2, genre=skin_genre, scen_key=scen_key, is_combat_enabled=pool_combat, taste_tags=["coffee", "caffeine"], quantity=4),
        _wrap_synth_phone_item("herbal_tea", category="drinks", tier=2, genre=skin_genre, scen_key=scen_key, is_combat_enabled=pool_combat, taste_tags=["herbal", "tea"], quantity=4),
        _wrap_synth_phone_item("chilled_refresh", category="drinks", tier=3, genre=skin_genre, scen_key=scen_key, is_combat_enabled=pool_combat, taste_tags=["citrus", "fizzy"], quantity=5),
        _wrap_synth_phone_item("warm_comfort", category="drinks", tier=3, genre=skin_genre, scen_key=scen_key, is_combat_enabled=pool_combat, taste_tags=["warm", "sweet"], quantity=4),
    ]
    if not is_child_player:
        drinks_pool.insert(
            0,
            _wrap_synth_phone_item("alcohol_spirit", category="drinks", tier=3, genre=skin_genre, scen_key=scen_key, is_combat_enabled=pool_combat, is_child=False, quantity=4),
        )

    if is_non_combat_non_magic:
        meds_pool = _build_non_combat_meds_pool(
            genre=skin_genre,
            scen_key=scen_key,
            is_combat_enabled=False,
        )
    elif theme == "anomalous_incursions":
        meds_pool = [
            _wrap_synth_phone_item("burst_heal", category="meds", tier=3, genre="anomalous_incursions", scen_key=scen_key, is_combat_enabled=eff_combat, quantity=4),
            _wrap_synth_phone_item("burst_mana", category="meds", tier=2, genre="anomalous_incursions", scen_key=scen_key, is_combat_enabled=eff_combat, quantity=3),
            _wrap_synth_phone_item("lucidity_stabilizer", category="meds", tier=2, genre="anomalous_incursions", scen_key=scen_key, is_combat_enabled=eff_combat, quantity=3),
            _wrap_synth_phone_item("panacea_elixir", category="meds", tier=2, genre="anomalous_incursions", scen_key=scen_key, is_combat_enabled=eff_combat, quantity=3),
            _wrap_synth_phone_item("ironhide_elixir", category="meds", tier=2, genre="anomalous_incursions", scen_key=scen_key, is_combat_enabled=eff_combat, quantity=3),
        ]
    else:
        meds_pool = [
            _wrap_synth_phone_item("burst_heal", category="meds", tier=3, genre=skin_genre, scen_key=scen_key, is_combat_enabled=eff_combat, quantity=4),
            _wrap_synth_phone_item("burst_mana", category="meds", tier=2, genre=skin_genre, scen_key=scen_key, is_combat_enabled=eff_combat, quantity=3),
            _wrap_synth_phone_item("burst_heal", category="meds", tier=2, genre=skin_genre, scen_key=scen_key, is_combat_enabled=eff_combat, quantity=3),
            _wrap_synth_phone_item("panacea_elixir", category="meds", tier=2, genre=skin_genre, scen_key=scen_key, is_combat_enabled=eff_combat, quantity=3),
        ]

    if theme == "fantasy":
        gifts_pool = [
            _make_consumable("Gilded Songbird Brooch Gift Box", category="gifts", item_type="Gift", description="Velvet-boxed keepsake prized by nobles and companions.", tier=2, price=45, quantity=3, social_affinity_bonus=2, purpose_tags=["gift"]),
            _make_consumable("Pressed Moonflower Ribbon Set", category="gifts", item_type="Gift", description="Fragrant dried blossoms wrapped in silk cord.", tier=3, price=20, quantity=4, social_affinity_bonus=1, purpose_tags=["gift"]),
            _make_consumable("Carved Amber Scent Vial", category="gifts", item_type="Gift", description="Warm cedar-and-amber perfume bottle ready for gifting.", tier=2, price=42, quantity=3, social_affinity_bonus=2, purpose_tags=["gift"]),
            _make_consumable("Hand-Painted Porcelain Tea Cup", category="gifts", item_type="Gift", description="Fine guildware ceramic packed in straw cushioning.", tier=3, price=24, quantity=4, social_affinity_bonus=1, purpose_tags=["gift"]),
        ]
        clothing_pool = [
            _make_equipment_entry("Embroidered Traveler's Linen Tunic", category="clothing", item_type="Clothing", slot="Inner Top", description="Breathable city tunic tailored for guild halls.", tier=3, price=42, quantity=3, stat_modifiers={"eva": 2}, social_flags=["comfortable"], style="casual"),
            _make_equipment_entry("Tailored Velvet Envoy Coat", category="clothing", item_type="Clothing", slot="Outer Top", description="Sharp deep-plum coat that turns heads in court squares.", tier=2, price=88, quantity=2, stat_modifiers={"eva": 2}, social_affinity_bonus=2, social_flags=["elegant"], style="formal"),
            _make_equipment_entry("Reinforced Nomad Wool Trousers", category="clothing", item_type="Clothing", slot="Bottom", description="Sturdy stitched trousers built for long caravan roads.", tier=3, price=40, quantity=3, stat_modifiers={"eva": 2}, social_flags=["rugged"], style="casual"),
            _make_equipment_entry("Supple Calfskin Courier Boots", category="clothing", item_type="Clothing", slot="Shoes", description="Soft-soled boots favoring nimble street footing.", tier=2, price=74, quantity=2, stat_modifiers={"eva": 3}, social_flags=["cool"], style="casual"),
        ]
        accessories_pool = [
            _make_equipment_entry("Silver Compass Signet Ring", category="accessories", item_type="Accessory", slot="Accessory 1", description="Finely etched guild signet aiding perception in dim halls.", tier=2, price=76, quantity=2, stat_modifiers={"acc": 2, "eva": 2}, social_affinity_bonus=1),
            _make_equipment_entry("Woven Silk Wayfarer Scarf", category="accessories", item_type="Accessory", slot="Accessory 1", description="Light scarf lending easy charm in tavern talks.", tier=3, price=38, quantity=3, stat_modifiers={"eva": 1}, social_affinity_bonus=1, social_flags=["graceful"]),
            _make_equipment_entry("Brass Astrolabe Pocket Charm", category="accessories", item_type="Accessory", slot="Accessory 2", description="Tiny calibrated star charm prized by scouts.", tier=2, price=70, quantity=2, stat_modifiers={"crit": 3, "eva": 2}),
            _make_equipment_entry("Leather Scout Satchel Belt", category="accessories", item_type="Accessory", slot="Accessory 2", description="Organized belt pouch keeping potions quick to draw.", tier=3, price=36, quantity=3, stat_modifiers={"eva": 2}),
        ]
        weapons_pool = [
            _make_equipment_entry("Tempered Steel Longsword", category="weapons", item_type="Weapon", slot="Main Weapon", description="Well-balanced courier-delivered guild blade.", tier=3, price=75, quantity=2, damage_mult=1.15, stat_modifiers={"atk": 4}, handedness="Versatile", archetype="sword"),
            _make_equipment_entry("Runed Finewood Hunter Bow", category="weapons", item_type="Weapon", slot="Main Weapon", description="Recurve longbow braced with etched brass tips.", tier=2, price=155, quantity=1, damage_mult=1.28, stat_modifiers={"atk": 8, "acc": 4}, handedness="2H", archetype="bow"),
            _make_equipment_entry("Silver-Inlaid Duelist Sabre", category="weapons", item_type="Weapon", slot="Main Weapon", description="Swift curved sabre suited for tight alley skirmishes.", tier=2, price=160, quantity=1, damage_mult=1.28, stat_modifiers={"atk": 7, "eva": 3}, handedness="1H", archetype="sword"),
            _make_equipment_entry("Oak-Shafted Iron Halberd", category="weapons", item_type="Weapon", slot="Main Weapon", description="Reliable polearm shipped in disassembled crate sections.", tier=3, price=82, quantity=2, damage_mult=1.18, stat_modifiers={"atk": 5}, handedness="2H", archetype="polearm"),
        ]
        armor_pool = [
            _make_equipment_entry("Studded Leather Brigandine", category="armor", item_type="Armor", slot="Armor", description="Flexible boiled-leather chestpiece with iron rivets.", tier=3, price=70, quantity=2, dt=4),
            _make_equipment_entry("Artisan Scale-Mail Hauberk", category="armor", item_type="Armor", slot="Armor", description="Interlocking bronze-steel scales balancing protection and poise.", tier=2, price=150, quantity=1, dt=7, stat_modifiers={"eva": 2}),
            _make_equipment_entry("Padded Ranger Gambeson", category="armor", item_type="Armor", slot="Armor", description="Quilted linen coat absorbing blunt blows cleanly.", tier=3, price=62, quantity=2, dt=3, stat_modifiers={"eva": 2}),
            _make_equipment_entry("Oak-Core Kite Shield", category="armor", item_type="Shield", slot="Shield", description="Iron-rimmed shield strapped for courier freight.", tier=2, price=125, quantity=1, dt=6),
        ]
    elif theme in ("cyberpunk", "sci_fi", "steampunk", "post_apocalypse"):
        # Distinct sci-fi / tech / industrial retail flavor
        prefix_f = {"cyberpunk": "Synth", "sci_fi": "Orbital", "steampunk": "Brasswork", "post_apocalypse": "Vault-Sealed"}[theme]
        gifts_pool = [
            _make_consumable(f"{prefix_f} Holo-Locket Keepsake", category="gifts", item_type="Gift", description="Compact brushed-alloy locket displaying stored stills.", tier=2, price=42, quantity=3, social_affinity_bonus=2, purpose_tags=["gift"]),
            _make_consumable(f"{prefix_f} Artisan Synth-Truffle Box", category="gifts", item_type="Gift", description="Luxury courier confection packed in foil.", tier=2, price=38, quantity=3, social_affinity_bonus=2, taste_tags=["sweet"], purpose_tags=["gift"]),
            _make_consumable(f"{prefix_f} Aromatic Vapor Diffuser", category="gifts", item_type="Gift", description="Pocket cedar-amber diffuser prized in cramped quarters.", tier=3, price=22, quantity=4, social_affinity_bonus=1, purpose_tags=["gift"]),
            _make_consumable(f"{prefix_f} Enamel Faction Pin Set", category="gifts", item_type="Gift", description="Collectible enamel pins packed on velvet card.", tier=3, price=20, quantity=4, social_affinity_bonus=1, purpose_tags=["gift"]),
        ]
        clothing_pool = [
            _make_equipment_entry(f"{prefix_f} Weatherproof Field Jacket", category="clothing", item_type="Clothing", slot="Outer Top", description="Clean everyday outerwear tailored for city corridors.", tier=2, price=82, quantity=2, stat_modifiers={"eva": 2}, social_affinity_bonus=2, social_flags=["cool"], style="techwear"),
            _make_equipment_entry(f"{prefix_f} Breathable Utility Shirt", category="clothing", item_type="Clothing", slot="Inner Top", description="Soft wrinkle-resistant knit top in slate charcoal.", tier=3, price=40, quantity=3, stat_modifiers={"eva": 2}, social_flags=["comfortable"], style="casual"),
            _make_equipment_entry(f"{prefix_f} Articulated Cargo Slacks", category="clothing", item_type="Clothing", slot="Bottom", description="Gusseted courier slacks built for nimble movement.", tier=3, price=44, quantity=3, stat_modifiers={"eva": 2}, social_flags=["tactical"], style="casual"),
            _make_equipment_entry(f"{prefix_f} Mag-Grip Street Boots", category="clothing", item_type="Clothing", slot="Shoes", description="All-weather boots with high-traction soles.", tier=2, price=74, quantity=2, stat_modifiers={"eva": 3}, social_flags=["cool"], style="casual"),
        ]
        accessories_pool = [
            _make_equipment_entry(f"{prefix_f} Anti-Glare Optic Specs", category="accessories", item_type="Facewear", slot="Face", description="Polarized frames improving clarity in harsh neon.", tier=3, price=38, quantity=3, stat_modifiers={"acc": 2}, archetype="reading_glasses"),
            _make_equipment_entry(f"{prefix_f} Smart Diagnostic Wristband", category="accessories", item_type="Accessory", slot="Accessory 1", description="Low-profile biometric watch syncing courier telemetry.", tier=2, price=78, quantity=2, stat_modifiers={"acc": 2, "eva": 2}),
            _make_equipment_entry(f"{prefix_f} Insulated Multi-Tool Clip", category="accessories", item_type="Accessory", slot="Accessory 2", description="Precision pocket clip prized by couriers and engineers.", tier=2, price=68, quantity=2, stat_modifiers={"macc": 2, "eva": 1}),
            _make_equipment_entry(f"{prefix_f} Weatherproof Courier Sling", category="accessories", item_type="Accessory", slot="Accessory 2", description="Compact cross-body pouch keeping med-patches handy.", tier=3, price=34, quantity=3, stat_modifiers={"eva": 2}),
        ]
        weapons_pool = [
            _make_equipment_entry(f"{prefix_f} Compact Sidearm Pistol", category="weapons", item_type="Weapon", slot="Main Weapon", description="Standard retail personal-defense sidearm.", tier=3, price=78, quantity=2, damage_mult=1.15, stat_modifiers={"atk": 4}, handedness="1H", archetype="pistol"),
            _make_equipment_entry(f"{prefix_f} High-Velocity Carbine", category="weapons", item_type="Weapon", slot="Main Weapon", description="Modular commercial security carbine in padded case.", tier=2, price=165, quantity=1, damage_mult=1.28, stat_modifiers={"atk": 8, "acc": 4}, handedness="2H", archetype="rifle"),
            _make_equipment_entry(f"{prefix_f} Monomolecular Combat Knife", category="weapons", item_type="Weapon", slot="Main Weapon", description="Balanced Alloy survival blade for close quarters.", tier=2, price=145, quantity=2, damage_mult=1.25, stat_modifiers={"atk": 7, "eva": 3}, handedness="1H", archetype="dagger"),
            _make_equipment_entry(f"{prefix_f} Stun-Shock Baton", category="weapons", item_type="Weapon", slot="Main Weapon", description="Rechargeable security baton for non-lethal defense.", tier=3, price=70, quantity=2, damage_mult=1.12, stat_modifiers={"atk": 4}, handedness="1H", archetype="mace"),
        ]
        armor_pool = [
            _make_equipment_entry(f"{prefix_f} Kevlar-Weave Street Vest", category="armor", item_type="Armor", slot="Armor", description="Concealable civilian ballistic vest.", tier=3, price=72, quantity=2, dt=4),
            _make_equipment_entry(f"{prefix_f} Composite Tactical Rig", category="armor", item_type="Armor", slot="Armor", description="Segmented ceramic-polymer torso plate.", tier=2, price=155, quantity=1, dt=7, stat_modifiers={"eva": 2}),
            _make_equipment_entry(f"{prefix_f} Reinforced Hazard Coat", category="armor", item_type="Armor", slot="Armor", description="Abrasion-resistant trench liner with padded plates.", tier=3, price=65, quantity=2, dt=3, stat_modifiers={"eva": 2}),
            _make_equipment_entry(f"{prefix_f} Collapsible Ballistic Buckler", category="armor", item_type="Shield", slot="Shield", description="Lightweight folding shield built for urban extraction.", tier=2, price=130, quantity=1, dt=6),
        ]
    else:
        # Modern / Anomalous / High School city online retail (MetroMart / QuickMart / City Online Store)
        gifts_pool = [
            _make_consumable("Gourmet Truffle Chocolates", category="gifts", item_type="Gift", description="Artisan confectionery wrapped in satin ribbon.", tier=2, price=38, quantity=3, social_affinity_bonus=2, taste_tags=["sweet"], purpose_tags=["gift"], effect_tags=["morale_boost"]),
            _make_consumable("Artisanal Cedar & Jasmine Candle", category="gifts", item_type="Gift", description="Hand-poured glass jar candle boxed with a gift tag.", tier=2, price=44, quantity=3, social_affinity_bonus=2, purpose_tags=["gift"]),
            _make_consumable("Scented Lavender Hand Cream", category="gifts", item_type="Gift", description="Calming floral hand lotion packaged for easy gifting.", tier=3, price=24, quantity=4, social_affinity_bonus=1, purpose_tags=["gift"]),
            _make_consumable("Single-Origin Pour-Over Coffee Gift Tin", category="gifts", item_type="Gift", description="Small-batch roasted beans admired by busy professionals.", tier=2, price=46, quantity=3, social_affinity_bonus=2, purpose_tags=["gift"]),
            _make_consumable("Cute Mascot Phone Charm", category="gifts", item_type="Gift", description="Collectible acrylic mascot charm sealed in a gift pouch.", tier=3, price=22, quantity=4, social_affinity_bonus=1, purpose_tags=["gift"]),
        ]
        clothing_pool = [
            _make_equipment_entry("Tailored Charcoal Trench Coat", category="clothing", item_type="Clothing", slot="Outer Top", description="Sharp weather-resistant trench worn by city detectives and operatives.", tier=2, price=92, quantity=2, stat_modifiers={"eva": 2}, social_affinity_bonus=2, social_flags=["professional", "cool"], style="outerwear"),
            _make_equipment_entry("Crisp Oxford Button-Down Shirt", category="clothing", item_type="Clothing", slot="Inner Top", description="Easy-care cotton shirt looking sharp under any jacket.", tier=3, price=44, quantity=3, stat_modifiers={"eva": 1}, social_affinity_bonus=1, social_flags=["neat"], style="formal"),
            _make_equipment_entry("Heavyweight Urban Zip Hoodie", category="clothing", item_type="Clothing", slot="Outer Top", description="Warm fleece hoodie suited for casual evening errands.", tier=3, price=40, quantity=3, stat_modifiers={"eva": 3}, social_flags=["comfortable", "relaxed"], style="cozy"),
            _make_equipment_entry("Stretch-Twill Metro Trousers", category="clothing", item_type="Clothing", slot="Bottom", description="Tailored dark trousers engineered for long days on foot.", tier=2, price=72, quantity=2, stat_modifiers={"eva": 2}, social_affinity_bonus=1, social_flags=["professional"], style="formal"),
            _make_equipment_entry("All-Weather Leather Chelsea Boots", category="clothing", item_type="Clothing", slot="Shoes", description="Clean waterproof boots pairing comfort with polish.", tier=2, price=78, quantity=2, stat_modifiers={"eva": 3}, social_flags=["cool"], style="formal"),
        ]
        accessories_pool = [
            _make_equipment_entry("Polarized Anti-Glare Eyeglasses", category="accessories", item_type="Facewear", slot="Face", description="Lightweight titanium frames sharpening detail vision.", tier=2, price=68, quantity=2, stat_modifiers={"acc": 2}, social_affinity_bonus=1, archetype="reading_glasses"),
            _make_equipment_entry("Portable Fast-Charger Power Bank", category="accessories", item_type="Accessory", slot="Accessory 1", description="High-capacity slim battery pack keeping comms devices topped up.", tier=2, price=45, quantity=3, stat_modifiers={"eva": 1}),
            _make_equipment_entry("Insulated Matte Steel Tumbler", category="accessories", item_type="Accessory", slot="Accessory 2", description="Keeps coffee piping hot through late briefings.", tier=3, price=32, quantity=4, stat_modifiers={}, social_affinity_bonus=1),
            _make_equipment_entry("Chronograph Steel Wristwatch", category="accessories", item_type="Accessory", slot="Accessory 2", description="Waterproof quartz timepiece prized for clean punctuation.", tier=2, price=84, quantity=2, stat_modifiers={"acc": 2}, social_affinity_bonus=2),
        ]
        weapons_pool = [
            _make_equipment_entry("Reinforced Tactical Service Pistol", category="weapons", item_type="Weapon", slot="Main Weapon", description="Commercial licensed 9mm defense pistol shipped via bonded courier.", tier=3, price=82, quantity=2, damage_mult=1.15, stat_modifiers={"atk": 4}, handedness="1H", archetype="pistol"),
            _make_equipment_entry("Tungsten Collapsible Strike Baton", category="weapons", item_type="Weapon", slot="Main Weapon", description="Concealable hardened steel baton locking cleanly on snap.", tier=3, price=68, quantity=2, damage_mult=1.14, stat_modifiers={"atk": 4, "eva": 2}, handedness="1H", archetype="mace"),
            _make_equipment_entry("Resonance-Edge Combat Tanto", category="weapons", item_type="Weapon", slot="Main Weapon", description="Precision alloy blade balanced for rapid field containment.", tier=2, price=155, quantity=1, damage_mult=1.28, stat_modifiers={"atk": 8, "eva": 2}, handedness="1H", archetype="dagger"),
            _make_equipment_entry("Precision Suppressed Marksman Carbine", category="weapons", item_type="Weapon", slot="Main Weapon", description="Commercial field carbine packed in discreet foam hardcase.", tier=2, price=175, quantity=1, damage_mult=1.30, stat_modifiers={"atk": 9, "acc": 4}, handedness="2H", archetype="rifle"),
        ]
        armor_pool = [
            _make_equipment_entry("Concealed Kevlar Courier Jacket", category="armor", item_type="Armor", slot="Armor", description="Discreet everyday jacket lined with Tier 3 aramid weave.", tier=3, price=74, quantity=2, dt=4),
            _make_equipment_entry("Ballistic Containment Trench Plate", category="armor", item_type="Armor", slot="Armor", description="Superior modular trauma liner built beneath street attire.", tier=2, price=158, quantity=1, dt=7, stat_modifiers={"eva": 2}),
            _make_equipment_entry("Padded Metro Riot Vest", category="armor", item_type="Armor", slot="Armor", description="Sturdy shock-absorbing vest for dangerous district runs.", tier=3, price=66, quantity=2, dt=4),
            _make_equipment_entry("Compact Polycarbonate Buckler", category="armor", item_type="Shield", slot="Shield", description="Clear forearm shield rated against sudden ambushes.", tier=2, price=125, quantity=1, dt=6),
        ]

    pools: dict[str, list[dict[str, Any]]] = {
        "food": _rotate_pick(food_pool, day=day, count=4, pinned_first=1 if theme == "modern" else 0),
        "drinks": _rotate_pick(drinks_pool, day=day, count=5 if not is_child_player else 4, pinned_first=1 if not is_child_player else (1 if theme == "modern" else 0)),
        "meds": _rotate_pick(meds_pool, day=day, count=4),
        "gifts": _rotate_pick(gifts_pool, day=day, count=4),
        "clothing": _rotate_pick(clothing_pool, day=day, count=4),
        "accessories": _rotate_pick(accessories_pool, day=day, count=4, pinned_first=1 if theme == "modern" else 0),
    }

    if has_combat:
        pools["weapons"] = _rotate_pick(weapons_pool, day=day, count=4)
        pools["armor"] = _rotate_pick(armor_pool, day=day, count=4)

    if has_arcane:
        from mechanics.magic.spells import get_merchant_learnable_spells
        from mechanics.magic.spells.procedural import (
            format_spellbook_item_for_spell,
            generate_procedural_spell,
        )

        eligible_spells = [
            sp for sp in get_merchant_learnable_spells(scen_key)
            if isinstance(sp, dict) and int(sp.get("tier", 3) or 3) in (2, 3)
        ]
        arcane_label = (
            "Schematics" if theme == "steampunk"
            else ("Datapads" if theme in ("cyberpunk", "sci_fi") else "Arcane")
        )
        arcane_pool: list[dict[str, Any]] = []
        for sp in eligible_spells:
            t_val = 2 if int(sp.get("tier", 3) or 3) == 2 else 3
            s_price = 280 if t_val == 2 else 85
            sp_item = format_spellbook_item_for_spell(
                sp,
                scenario=scen_key,
                price=s_price,
                quantity=1,
                category="arcane",
                category_label=arcane_label,
            )
            sp_item["badges"] = compute_phone_item_badges(sp_item, scenario=scen_key, is_combat_enabled=eff_combat)
            arcane_pool.append(sp_item)

        picked_arcane = _rotate_pick(arcane_pool, day=day, count=3)
        proc_tier = 2 if (int(day or 1) % 2 == 0) else 3
        proc_sp = generate_procedural_spell(
            scenario=scen_key,
            tier=proc_tier,
            seed=f"online_store:{scen_key}:{int(day or 1)}",
        )
        proc_item = format_spellbook_item_for_spell(
            proc_sp,
            scenario=scen_key,
            price=280 if proc_tier == 2 else 85,
            quantity=1,
            category="arcane",
            category_label=arcane_label,
            include_spell_data=True,
        )
        proc_item["badges"] = compute_phone_item_badges(proc_item, scenario=scen_key, is_combat_enabled=eff_combat)
        picked_arcane.append(proc_item)
        pools["arcane"] = picked_arcane

    if is_nsfw and not is_child_player:
        adult_pool = [
            _make_equipment_entry(
                "Sheer Midnight Lace Lingerie Set",
                category="adult",
                item_type="Bra",
                slot="Bra",
                description="Delicate scalloped black lace two-piece lingerie set boxed in discreet velvet packaging.",
                tier=2,
                price=145,
                quantity=2,
                stat_modifiers={},
                social_affinity_bonus=2,
                social_flags=["seductive", "intimate"],
                style="lingerie",
                archetype="lingerie_set",
                full_undergarment_set=True,
                requires_nsfw=True,
                extra_tags=["lingerie", "full_undergarment_set"],
            ),
            _make_equipment_entry(
                "Sheer Satin & Lace Briefs",
                category="adult",
                item_type="Underwear",
                slot="Underwear",
                description="Scalloped silk and lace briefs shipped discreetly in matte velvet wrapping.",
                tier=2,
                price=75,
                quantity=2,
                stat_modifiers={},
                social_affinity_bonus=2,
                social_flags=["silk", "alluring"],
                style="luxury",
                archetype="silk_panties",
                requires_nsfw=True,
                extra_tags=["lingerie"],
            ),
            _wrap_synth_phone_item(
                "warming_massage_oil",
                category="adult",
                tier=3,
                genre=skin_genre,
                scen_key=scen_key,
                is_combat_enabled=pool_combat,
                is_nsfw=True,
                is_child=False,
                quantity=3,
            ),
            _wrap_synth_phone_item(
                "aphrodisiac_elixir",
                category="adult",
                tier=2,
                genre=skin_genre,
                scen_key=scen_key,
                is_combat_enabled=pool_combat,
                is_nsfw=True,
                is_child=False,
                quantity=3,
            ),
            _wrap_synth_phone_item(
                "pheromone_perfume",
                category="adult",
                tier=2,
                genre=skin_genre,
                scen_key=scen_key,
                is_combat_enabled=pool_combat,
                is_nsfw=True,
                is_child=False,
                quantity=3,
            ),
            _make_equipment_entry(
                "Satin Ribbon Wrist Restraints",
                category="adult",
                item_type="Accessory",
                slot="Accessory 2",
                description="Plush satin-lined cuffs shipped in an unmarked matte parcel.",
                tier=2,
                price=110,
                quantity=2,
                stat_modifiers={},
                social_affinity_bonus=2,
                social_flags=["intimate"],
                requires_nsfw=True,
            ),
            _make_equipment_entry(
                "Silk Halter Babydoll & Garter Set",
                category="adult",
                item_type="Bra",
                slot="Bra",
                description="Lightweight blush silk two-piece set packed discreetly for doorstep drop.",
                tier=3,
                price=85,
                quantity=2,
                stat_modifiers={},
                social_affinity_bonus=1,
                social_flags=["seductive", "delicate"],
                style="lingerie",
                archetype="babydoll",
                full_undergarment_set=True,
                requires_nsfw=True,
                extra_tags=["lingerie", "full_undergarment_set"],
            ),
        ]
        pools["adult"] = _rotate_pick(adult_pool, day=day, count=len(adult_pool), pinned_first=5)

    return pools


def _resolve_online_commerce_tier(player_level: int) -> tuple[str, int, int]:
    """Map player level to online commercial breadth (`local` 16-20, `town` 22-28, `master` 28-36)."""
    lvl = max(1, int(player_level or 1))
    if lvl <= 3:
        return "local", 16, 20
    if lvl <= 7:
        return "town", 22, 28
    return "master", 28, 36


def _is_in_person_exclusive(item: Mapping[str, Any]) -> bool:
    """Return True if an item is strictly restricted to physical in-person venues."""
    if not isinstance(item, Mapping):
        return True
    meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
    if item.get("shelf") == "back_room" or item.get("back_room_min_rank") is not None:
        return True
    for flag in (
        "in_person_only",
        "is_permission_token",
        "is_vault_requisition",
        "is_birthday_treat",
        "shrine_sacred_grant",
        "is_monastic_free_shop",
    ):
        if item.get(flag) or meta.get(flag):
            return True
    from mechanics.world.locations.spirit_realm.folklore_veil import (
        is_folklore_permission_token_name,
    )

    if is_folklore_permission_token_name(str(item.get("name") or "")):
        return True
    return False


def _bucket_shelf_item_for_online(
    item: Mapping[str, Any],
    *,
    has_combat: bool,
    has_arcane: bool,
    eff_nsfw: bool,
    is_child_player: bool,
    is_non_combat_non_magic: bool,
) -> str | None:
    """Map a shelves.py item into an eligible online_general category tab or None if excluded."""
    if _is_in_person_exclusive(item):
        return None
    meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
    itype_low = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
    slot_low = str(item.get("slot") or meta.get("slot") or "").strip().lower()
    c_meta = parse_consumable_metadata(dict(item)) or {}
    c_role = str(item.get("consumable_role") or c_meta.get("consumable_role") or "").strip().lower()
    arch_id = str(item.get("archetype_id") or c_meta.get("archetype_id") or "").strip().lower()

    if itype_low in ("bra", "bralette", "underwear", "panties", "briefs", "lingerie", "novelty") or slot_low in ("bra", "underwear", "lingerie") or item.get("requires_nsfw") or meta.get("requires_nsfw"):
        return "adult" if (eff_nsfw and not is_child_player) else None
    if itype_low == "spellbook":
        return "arcane" if has_arcane else None
    if itype_low in ("weapon", "main weapon", "off-hand weapon") or slot_low in ("weapon", "main weapon", "off-hand weapon"):
        if not has_combat or slot_low == "off-hand weapon" or itype_low == "off-hand weapon":
            return None
        return "weapons"
    if itype_low == "shield" or slot_low == "shield":
        if int(meta.get("carry_bonus") or 0) > 0:
            return "accessories"
        return "armor" if has_combat else None
    if itype_low == "armor" or slot_low == "armor":
        return "armor" if has_combat else None
    if itype_low == "gift":
        return "gifts"
    if itype_low in ("food", "snack"):
        return "food"
    if itype_low == "drink":
        return "drinks"
    if itype_low in ("potion", "remedy", "elixir", "coating", "throwable", "tactical") or c_role in ("recovery", "elixir", "coating", "throwable"):
        if is_non_combat_non_magic:
            return None
        return "meds"
    if arch_id in ("caffeine_brew", "herbal_tea", "chilled_refresh", "warm_comfort", "alcohol_spirit", "ceremonial_elixir"):
        return "drinks"
    if arch_id in ("hearty_meal", "spiced_dish", "sweet_comfort", "fresh_delicate", "trail_ration", "gourmet_feast"):
        return "food"
    if itype_low in ("face", "facewear", "eyewear", "mask", "accessory") or slot_low in ("face", "accessory 1", "accessory 2", "accessory 3"):
        return "accessories"
    if itype_low in ("clothing", "top", "outer top", "inner top", "bottom", "gloves", "shoes", "head", "headwear", "outerwear") or slot_low in ("outer top", "inner top", "bottom", "shoes", "gloves", "head"):
        return "clothing"
    return "accessories"


def _enrich_online_general_pools_from_shelves(
    pools: dict[str, list[dict[str, Any]]],
    *,
    scen_key: str,
    commerce_tier: str,
    eff_level: int,
    eff_day: int,
    fest_shop_sig: str,
    eff_nsfw: bool,
    is_child_player: bool,
    has_combat: bool,
    has_arcane: bool,
    learned_spell_ids: AbstractSet[str],
) -> None:
    """Supplement theme signature pools with level-paced shelves.py stock across commercial categories."""
    from mechanics.items.mods import _resolve_mod_genre_tags
    from mechanics.magic.spells import resolve_spell_system_mode
    from .merchant.shelves import _make_carry_bag, build_venue_shelf_stock

    is_non_combat_non_magic = (not scenario_data.is_combat_enabled(scen_key) or not has_combat) and resolve_spell_system_mode(scen_key) == "none"
    arch_groups: list[tuple[str, ...]] = [
        ("food_merchant", "cafe_merchant"),
        ("potion_merchant",),
        ("gift_merchant",),
        ("clothes_merchant",),
        ("accessories_merchant",),
    ]
    if has_combat:
        arch_groups.extend([("weapon_merchant",), ("armor_merchant",)])
    if has_arcane:
        arch_groups.append(("spellbook_merchant",))
    if eff_nsfw and not is_child_player:
        arch_groups.append(("adult_store_merchant",))

    seen_names: set[str] = {
        str(it.get("name") or "").strip().lower()
        for items in pools.values()
        for it in items
        if isinstance(it, Mapping) and it.get("name")
    }
    rng_bag = random.Random(f"online_bag:{scen_key}:{eff_day}:{eff_level}")
    bag_item = _make_carry_bag(scen_key, "masterwork" if commerce_tier == "master" else ("fine" if commerce_tier == "town" else "standard"), eff_level, rng_bag)
    if isinstance(bag_item, dict) and bag_item.get("name"):
        bn_low = str(bag_item["name"]).strip().lower()
        if bn_low not in seen_names:
            seen_names.add(bn_low)
            pools.setdefault("accessories", []).append(bag_item)

    for idx, mtypes in enumerate(arch_groups):
        shelf_items, _ = build_venue_shelf_stock(
            session_id=0,
            node_id=f"__phone__:{idx}",
            vendor_key=STORE_MODE_ONLINE_GENERAL,
            merchant_types=mtypes,
            commerce_tier=commerce_tier,
            scen_key=scen_key,
            player_level=eff_level,
            restock_day=eff_day,
            festival_shop_sig=fest_shop_sig,
            allow_nsfw=bool(eff_nsfw and not is_child_player),
            is_child=bool(is_child_player),
            learned_spell_ids=learned_spell_ids,
            has_back_room=False,
        )
        for raw_it in shelf_items:
            if not isinstance(raw_it, dict) or not raw_it.get("name"):
                continue
            bucket = _bucket_shelf_item_for_online(
                raw_it,
                has_combat=has_combat,
                has_arcane=has_arcane,
                eff_nsfw=eff_nsfw,
                is_child_player=is_child_player,
                is_non_combat_non_magic=is_non_combat_non_magic,
            )
            if not bucket:
                continue
            it_copy = dict(raw_it)
            if commerce_tier == "local":
                it_copy["tier"] = 2 if int(it_copy.get("tier") or 3) <= 2 else 3
            nm_low = str(it_copy["name"]).strip().lower()
            if nm_low in seen_names:
                continue
            seen_names.add(nm_low)
            # Keep pre-modded showcases near the front of their category at town/master breadth
            if it_copy.get("is_premodded_showcase") and _resolve_mod_genre_tags(scen_key):
                pools.setdefault(bucket, []).insert(0, it_copy)
            else:
                pools.setdefault(bucket, []).append(it_copy)


def _select_balanced_online_stock(
    pools: Mapping[str, list[dict[str, Any]]],
    *,
    categories: Sequence[dict[str, str]],
    target_total: int,
    max_total: int,
    scen_key: str,
    eff_phone_combat: bool,
) -> list[dict[str, Any]]:
    """Select pinned seasonal items plus round-robin commercial items up to target_total."""
    selected: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    seen_ids: set[str] = set()

    def _try_add(raw_it: Mapping[str, Any], cat_key: str, cat_label: str) -> bool:
        if _is_in_person_exclusive(raw_it):
            return False
        it_copy = dict(raw_it)
        it_copy["category"] = cat_key
        it_copy["category_label"] = cat_label
        if not it_copy.get("badges"):
            it_copy["badges"] = compute_phone_item_badges(
                it_copy,
                scenario=scen_key,
                is_combat_enabled=eff_phone_combat,
            )
        low_n = str(it_copy.get("name") or "").strip().lower()
        low_id = str(it_copy.get("id") or "").strip().lower()
        if not low_n or low_n in seen_names or (low_id and low_id in seen_ids):
            return False
        seen_names.add(low_n)
        if low_id:
            seen_ids.add(low_id)
        selected.append(it_copy)
        return True

    cat_map = {c["key"]: c["label"] for c in categories if c["key"] != "all"}
    # 1. Build per-category queues first so we know minimum category reservation
    queues: list[tuple[str, str, list[dict[str, Any]]]] = []
    for c in categories:
        ck = c["key"]
        if ck in ("all", "seasonal"):
            continue
        items = list(pools.get(ck, ()))
        if items:
            queues.append((ck, c["label"], items))

    def _cat_min_take(ck: str, q_len: int) -> int:
        if ck == "adult":
            return min(5, q_len)
        if ck == "meds" and q_len >= 2:
            return 2
        return 1

    min_non_seasonal = sum(_cat_min_take(ck, len(q_items)) for ck, _, q_items in queues)

    # 2. Pin festival-limited and seasonal items without crowding out required category minimums
    raw_seasonal = list(pools.get("seasonal", ()))
    fest_limited = [s for s in raw_seasonal if s.get("festival_limited")]
    seasonal_other = [s for s in raw_seasonal if not s.get("festival_limited")]
    seasonal_cap = max(len(fest_limited), max_total - min_non_seasonal)
    for s_it in (fest_limited + seasonal_other)[:seasonal_cap]:
        if len(selected) >= max_total:
            break
        _try_add(s_it, "seasonal", cat_map.get("seasonal", "Seasonal / Festival"))

    # 3. Guarantee minimum picks per non-empty category (adult gets Bra/Underwear + 3 vials)
    for ck, clabel, q_items in queues:
        min_take = _cat_min_take(ck, len(q_items))
        taken = 0
        while q_items and taken < min_take and len(selected) < max_total:
            if _try_add(q_items.pop(0), ck, clabel):
                taken += 1

    # Round-robin across remaining category items up to target_total
    progressed = True
    while len(selected) < target_total and progressed:
        progressed = False
        for ck, clabel, q_items in queues:
            if len(selected) >= target_total:
                break
            while q_items:
                if _try_add(q_items.pop(0), ck, clabel):
                    progressed = True
                    break

    return selected


def build_phone_store_catalog(
    scen_key: str,
    *,
    store_mode: str = STORE_MODE_ONLINE_GENERAL,
    day: int = 1,
    is_nsfw: bool | None = None,
    player_level: int = 1,
    currency: str = "Credits",
    season: str | None = None,
    active_festival_ids: Sequence[str] | None = None,
    eve_festival_ids: Sequence[str] | None = None,
    is_furry: bool | None = None,
    lang: str = "en",
    shop_cache_bust_token: str = "",
    season_length: int | None = None,
    calendar_state: Any = None,
    is_child_player: bool = False,
    learned_spell_ids: AbstractSet[str] = frozenset(),
) -> dict[str, Any]:
    """Build deterministic categorized online store stock (`online_general` or `school_mart`)."""
    del currency  # Reserved for future scaling hooks
    from mechanics.economy.merchant.shelves import _make_carry_bag
    from mechanics.economy.merchant.stock_builder import annotate_shop_stock

    nsfw_on = scenario_data.is_nsfw_scenario(scen_key) if is_nsfw is None else bool(is_nsfw)
    furry_on = bool(scenario_data.has_tag(scen_key, "furry")) if is_furry is None else bool(is_furry)
    mode = STORE_MODE_SCHOOL_MART if store_mode == STORE_MODE_SCHOOL_MART else STORE_MODE_ONLINE_GENERAL
    eff_nsfw = False if (mode == STORE_MODE_SCHOOL_MART or bool(is_child_player)) else nsfw_on
    eff_level = max(1, int(player_level or 1))
    eff_day = max(1, int(day or 1))
    commerce_tier, min_items, max_items = _resolve_online_commerce_tier(eff_level)
    categories = get_eligible_phone_store_categories(scen_key, store_mode=mode, is_nsfw=eff_nsfw)

    if mode == STORE_MODE_SCHOOL_MART:
        pools = _build_school_mart_pools(day=eff_day, scen_key=scen_key)
        bag_rng = random.Random(f"school_mart_bag:{scen_key}:{eff_day}")
        sm_bag = _make_carry_bag("high_school_drama", "standard", 2, bag_rng)
        if isinstance(sm_bag, dict) and sm_bag.get("name"):
            sm_bag["tier"] = 2 if int(sm_bag.get("tier") or 3) <= 2 else 3
            pools.setdefault("apparel", []).append(sm_bag)
        intro = "Welcome to SchoolMart! Verified student discounts (-20%) applied across snacks, study supplies, and campus essentials."
        merchant_type = "school_mart"
    else:
        theme = _resolve_store_theme(scen_key)
        pools = _build_general_theme_pools(
            theme,
            scen_key,
            day=eff_day,
            has_combat=_has_combat_gear_tab(scen_key),
            has_arcane=is_magic_combat_scenario(scen_key),
            is_nsfw=eff_nsfw,
            is_child_player=bool(is_child_player),
        )
        intro = "Order food, drinks, meds, gifts, apparel, and tactical supplies for fast doorstep delivery."
        merchant_type = "online_merchant"

    from mechanics.world.calendar import (
        build_seasonal_and_festival_shop_items,
        normalize_season_length,
        parse_calendar_state,
        resolve_calendar_date,
    )

    eff_slen = normalize_season_length(season_length)
    eff_cal_st = parse_calendar_state(calendar_state)
    eff_season = str(
        season or resolve_calendar_date(eff_day, season_length=eff_slen, calendar_state=eff_cal_st).get("season") or "spring"
    ).strip().lower()
    eff_fests = [str(f).strip() for f in (active_festival_ids or ()) if str(f).strip()]
    eff_eve_fests = [str(f).strip() for f in (eve_festival_ids or ()) if str(f).strip()]
    seasonal_bundle = build_seasonal_and_festival_shop_items(
        season=eff_season,
        active_festival_ids=eff_fests,
        eve_festival_ids=eff_eve_fests,
        scenario_key=scen_key,
        party_level=eff_level,
        store_kind=mode,
        is_combat_enabled=bool(scenario_data.is_combat_enabled(scen_key)),
        is_nsfw=eff_nsfw,
        is_furry=furry_on,
        include_spirit_bazaar=False,
        lang=lang or "en",
        day=eff_day,
        is_child_player=bool(is_child_player),
    )
    disc_mult = float(seasonal_bundle.get("discount_multiplier") or 1.0)
    seasonal_items = list(seasonal_bundle.get("items") or ())

    mapped_seasonal: list[dict[str, Any]] = []
    for s_it in seasonal_items:
        s_copy = dict(s_it)
        if _is_in_person_exclusive(s_copy):
            continue
        if not eff_nsfw and (
            s_copy.get("requires_nsfw")
            or str(s_copy.get("slot") or "").strip().lower() in ("bra", "underwear", "lingerie")
        ):
            continue
        raw_cat = str(s_copy.get("store_category") or s_copy.get("category") or "seasonal").strip().lower()
        if mode == STORE_MODE_SCHOOL_MART and raw_cat == "clothing":
            s_copy["store_category"] = "apparel"
        s_copy["pinned_section"] = "festival_limited" if s_copy.get("festival_limited") else "seasonal_essential"
        mapped_seasonal.append(s_copy)
    pools["seasonal"] = mapped_seasonal

    base_sig = str(seasonal_bundle.get("signature") or "")
    fest_shop_sig = f"{base_sig}|bust:{shop_cache_bust_token}" if shop_cache_bust_token else base_sig

    eff_phone_combat = (
        False
        if (mode == STORE_MODE_SCHOOL_MART or not _has_combat_gear_tab(scen_key))
        else bool(scenario_data.is_combat_enabled(scen_key))
    )

    if mode == STORE_MODE_ONLINE_GENERAL:
        _enrich_online_general_pools_from_shelves(
            pools,
            scen_key=scen_key,
            commerce_tier=commerce_tier,
            eff_level=eff_level,
            eff_day=eff_day,
            fest_shop_sig=fest_shop_sig,
            eff_nsfw=eff_nsfw,
            is_child_player=bool(is_child_player),
            has_combat=_has_combat_gear_tab(scen_key),
            has_arcane=is_magic_combat_scenario(scen_key),
            learned_spell_ids=learned_spell_ids,
        )
        rng_pick = random.Random(f"online_total:{scen_key}:{eff_day}:{eff_level}")
        target_total = rng_pick.randint(min_items, max_items)
        raw_stock = _select_balanced_online_stock(
            pools,
            categories=categories,
            target_total=target_total,
            max_total=max_items,
            scen_key=scen_key,
            eff_phone_combat=eff_phone_combat,
        )
        shop_ctx: dict[str, Any] = {
            "store_mode": STORE_MODE_ONLINE_GENERAL,
            "is_phone_shop": True,
            "delivery_markup_mult": 1.20,
            "festival_discount_multiplier": disc_mult,
        }
        annotated = annotate_shop_stock(
            raw_stock,
            char=None,
            equipped_items=[],
            shop_ctx=shop_ctx,
            discount_pct=0,
            loyalty_disc_pct=0,
            haggle_disc_pct=0,
            patronage_rank=0,
            cha_disc_pct=0,
            learned_spell_ids=learned_spell_ids,
            is_phone_shop=True,
            store_mode=STORE_MODE_ONLINE_GENERAL,
            scen_key=scen_key,
            session_id=0,
            node_id="__phone__",
            vendor_key=STORE_MODE_ONLINE_GENERAL,
            restock_day=eff_day,
        )
        delivery_markup_pct = 20
        student_discount_pct = 0
        discount_pct = 0
    else:
        raw_stock = []
        seen_names: set[str] = set()
        seen_ids: set[str] = set()
        for cat_entry in categories:
            cat_key = cat_entry["key"]
            if cat_key == "all":
                continue
            for item in pools.get(cat_key, []):
                if _is_in_person_exclusive(item):
                    continue
                item_copy = dict(item)
                item_copy["tier"] = 2 if int(item_copy.get("tier") or 3) <= 2 else 3
                item_copy["category"] = cat_key
                item_copy["category_label"] = cat_entry["label"]
                if not item_copy.get("badges"):
                    item_copy["badges"] = compute_phone_item_badges(
                        item_copy,
                        scenario=scen_key,
                        is_combat_enabled=eff_phone_combat,
                    )
                low_n = str(item_copy.get("name") or "").strip().lower()
                low_id = str(item_copy.get("id") or "").strip().lower()
                if (low_id and low_id in seen_ids) or not low_n or low_n in seen_names:
                    continue
                seen_names.add(low_n)
                if low_id:
                    seen_ids.add(low_id)
                raw_stock.append(item_copy)

        shop_ctx = {
            "store_mode": STORE_MODE_SCHOOL_MART,
            "is_phone_shop": True,
            "student_discount_applied": True,
            "student_discount_pct": SCHOOL_MART_STUDENT_DISCOUNT_PCT,
        }
        annotated = annotate_shop_stock(
            raw_stock,
            char=None,
            equipped_items=[],
            shop_ctx=shop_ctx,
            discount_pct=SCHOOL_MART_STUDENT_DISCOUNT_PCT,
            loyalty_disc_pct=0,
            haggle_disc_pct=0,
            patronage_rank=0,
            cha_disc_pct=None,
            learned_spell_ids=learned_spell_ids,
            is_phone_shop=True,
            store_mode=STORE_MODE_SCHOOL_MART,
            scen_key=scen_key,
            session_id=0,
            node_id="__phone__",
            vendor_key=STORE_MODE_SCHOOL_MART,
            restock_day=eff_day,
        )
        delivery_markup_pct = 0
        student_discount_pct = SCHOOL_MART_STUDENT_DISCOUNT_PCT
        discount_pct = SCHOOL_MART_STUDENT_DISCOUNT_PCT

    for st_it in annotated:
        if commerce_tier == "local" or mode == STORE_MODE_SCHOOL_MART:
            st_it["tier"] = 2 if int(st_it.get("tier") or 3) <= 2 else 3
        if not st_it.get("badges"):
            st_it["badges"] = compute_phone_item_badges(
                st_it,
                scenario=scen_key,
                is_combat_enabled=eff_phone_combat,
            )

    _ = re  # Keep module pattern consistent
    return {
        "intro_narrative": intro,
        "stock": annotated,
        "rumors": [],
        "merchant_type": merchant_type,
        "store_mode": mode,
        "categories": categories,
        "commerce_tier": commerce_tier,
        "delivery_markup_pct": delivery_markup_pct,
        "student_discount_pct": student_discount_pct,
        "discount_pct": discount_pct,
        "in_person_only": False,
        "shop_faction_archetype": None,
        "is_cult_discounted_shop": False,
        "festival_shop_sig": fest_shop_sig,
        "festival_discount_multiplier": disc_mult,
        "is_festival_discounted_shop": disc_mult < 1.0,
        "unbaked_pricing": True,
        "pinned_seasonal_items": [dict(x) for x in annotated if x.get("festival_limited") or x.get("seasonal_tag")],
    }


generate_online_store_catalog = build_phone_store_catalog
