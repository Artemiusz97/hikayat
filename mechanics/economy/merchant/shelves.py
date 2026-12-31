"""Deterministic venue-tier living shelf builder, consumables, pre-modded showcases, and weather promotion.

Belongs here: pure Layer-2 seeded shelf assembly (`local` 12-16, `town` 16-22, `master` 22-30),
full 44-archetype consumable rotation, carry bags, safety gates, pre-modded showcase guards,
unlearned-first spellbook restock ordering, Back-Room Reserves, and severe-weather Featured promotion.
Does not belong here: SQLite persistence (`db/`), HTTP handlers (`api/`), or LLM calls.
"""
from __future__ import annotations

import random
import re
from typing import AbstractSet, Any, Dict, Mapping, Optional, Sequence

from content import scenario_data
from mechanics.items.consumables.metadata import parse_consumable_metadata
from mechanics.items.consumables.synthesizer import synthesize_consumable
from mechanics.items.envelope import serialize_item
from mechanics.items.equipment.metadata import (
    build_equipment_effect_str,
    canonicalize_enchantment_tier,
    canonicalize_quality_tier,
)
from mechanics.items.equipment.slots import (
    _classify_undergarment_kind,
    _collect_tags,
)
from mechanics.items.equipment.tables import derive_legacy_tier
from mechanics.items.mods import (
    _resolve_mod_genre_tags,
    get_compatible_mods,
    install_mod_on_meta,
    is_moddable_item,
    scenario_supports_mod_coexistence,
    validate_mod_install,
)
from mechanics.items.naming import deduplicate_shop_names
from mechanics.items.synthesizer import synthesize_equipment, wrap_metadata_as_item
from mechanics.items.undergarments import generate_random_undergarment
from mechanics.magic.spells import (
    get_merchant_learnable_spells,
    resolve_spell_system_mode,
)
from mechanics.magic.spells.procedural import (
    format_spellbook_item_for_spell,
    generate_procedural_spell,
)
from mechanics.system.elements import resolve_canonical_element

from .gift_catalog import get_themed_gifts
from .pricing_factions import calculate_balanced_price

VENUE_TIER_BUDGETS: dict[str, dict[str, Any]] = {
    "local": {
        "min_items": 12,
        "max_items": 16,
        "quality_tiers": ("crude", "standard"),
        "enchantment_tiers": ("none", "minor"),
        "featured_min": 1,
        "featured_max": 2,
        "back_room_slots": 0,
        "back_room_ranks": (),
        "premodded_min": 0,
        "premodded_max": 0,
        "venue_mod_tier": "street",
    },
    "town": {
        "min_items": 16,
        "max_items": 22,
        "quality_tiers": ("crude", "standard", "fine"),
        "enchantment_tiers": ("none", "minor", "major"),
        "featured_min": 2,
        "featured_max": 3,
        "back_room_slots": 1,
        "back_room_ranks": (1,),
        "premodded_min": 0,
        "premodded_max": 1,
        "venue_mod_tier": "street",
    },
    "master": {
        "min_items": 22,
        "max_items": 30,
        "quality_tiers": ("standard", "fine", "masterwork"),
        "enchantment_tiers": ("minor", "major", "mythic"),
        "featured_min": 3,
        "featured_max": 4,
        "back_room_slots": 2,
        "back_room_ranks": (1, 3),
        "premodded_min": 1,
        "premodded_max": 2,
        "venue_mod_tier": "master",
    },
}

_CAMPUS_LOCATION_MARKERS: tuple[str, ...] = (
    "campus", "academy", "high school", "school store", "school grounds",
    "cafeteria", "canteen", "homeroom", "student union", "co-op",
)
_CARRY_BAG_ARCHETYPES: tuple[str, ...] = (
    "school_satchel", "canvas_backpack", "tote_bag", "binder_folder",
)
_SPELLBOOK_NAME_PREFIXES: tuple[str, ...] = (
    "spellbook:", "grimoire:", "tome:", "scroll:", "schematic:", "aetheric schematic:",
    "master schematic:", "datapad:", "black-ice datapad:", "data shard:",
    "master plan:", "black-ice drive:", "forbidden grimoire:", "blighted tome:", "foul parchment:",
)
_BLOCKED_CHILD_ARCHETYPES: frozenset[str] = frozenset({
    "alcohol_spirit", "aphrodisiac_elixir", "pheromone_perfume",
    "warming_massage_oil", "covert_toxin", "sleeping_draught", "truth_serum",
})
_COMBAT_CONSUMABLE_ARCHETYPES: frozenset[str] = frozenset({
    "burst_heal", "burst_mana", "rejuvenation_draught", "targeted_antidote",
    "coagulant_salve", "panacea_elixir", "fury_elixir", "arcane_surge_elixir",
    "ironhide_elixir", "reflex_stim", "precision_tonic", "aegis_barrier_phial",
    "regeneration_salve", "elemental_ward_tonic", "lucidity_stabilizer",
    "shadow_veil_draught", "weapon_coating", "incendiary_bomb", "cryo_flask",
    "arc_emp_grenade", "caustic_acid_flask", "consecrated_salt_bomb",
    "concussion_charge", "smoke_bomb", "flashbang",
})
_NON_COMBAT_DISALLOWED_TYPES: frozenset[str] = frozenset({
    "weapon", "main weapon", "off-hand weapon", "armor", "spellbook",
})
_SEVERE_WEATHER_COLD = frozenset({"blizzard", "heavy_snow", "light_snow", "snow", "frost", "cold_snap", "freezing"})
_SEVERE_WEATHER_RAIN = frozenset({"heavy_rain", "thunderstorm", "storm", "light_rain", "rain", "monsoon", "typhoon"})
_SEVERE_WEATHER_HEAT = frozenset({"heatwave", "scorching", "drought", "extreme_heat"})
_WEATHER_COLD_RE = re.compile(r"\b(?:parka|winter|coat|overcoat|greatcoat|scarf|warming|insulated|sweater|muffler|thermal)\b")
_WEATHER_RAIN_RE = re.compile(r"\b(?:umbrella|raincoat|poncho|waterproof|rainproof|stormproof|towel|galoshes)\b")
_WEATHER_HEAT_RE = re.compile(
    r"\b(?:chilled|iced|parasol|sun\s*hat|cooling|breathable|linen|cold\s+(?:brew|tea|drink|pack|soda|water|coffee|juice|towel|lemonade))\b"
)
_WEATHER_COMBAT_EXCLUDED_TYPES: frozenset[str] = frozenset({
    "weapon", "main weapon", "off-hand weapon", "spellbook", "coating", "throwable", "tactical",
})
_WEATHER_COMBAT_GEAR_TYPES: frozenset[str] = frozenset({
    "armor", "shield", "head", "headwear", "face", "facewear", "eyewear", "mask", "gloves", "shoes",
})
_NON_WEAPON_SPECIALISTS: frozenset[str] = frozenset({
    "gift_merchant", "accessories_merchant", "convenience_merchant",
    "night_market_merchant", "school_merchant", "adult_store_merchant",
    "magic_merchant", "festival_stall", "student_merchant", "club_merchant",
})

_POTION_RECOVERY_POOL: tuple[str, ...] = (
    "burst_heal", "burst_mana", "rejuvenation_draught",
    "targeted_antidote", "coagulant_salve", "panacea_elixir",
)
_POTION_ELIXIR_POOL: tuple[str, ...] = (
    "fury_elixir", "arcane_surge_elixir", "ironhide_elixir", "reflex_stim",
    "precision_tonic", "aegis_barrier_phial", "regeneration_salve",
    "elemental_ward_tonic", "lucidity_stabilizer", "shadow_veil_draught",
)
_POTION_THROWABLE_POOL: tuple[str, ...] = (
    "incendiary_bomb", "cryo_flask", "arc_emp_grenade", "caustic_acid_flask",
    "consecrated_salt_bomb", "concussion_charge", "smoke_bomb", "flashbang",
)
_COVERT_POOL: tuple[str, ...] = (
    "blade_venom", "covert_toxin", "sleeping_draught", "truth_serum",
)
_FOOD_POOL: tuple[str, ...] = (
    "hearty_meal", "spiced_dish", "sweet_comfort", "fresh_delicate", "trail_ration", "gourmet_feast",
)
_DRINK_POOL: tuple[str, ...] = (
    "caffeine_brew", "herbal_tea", "chilled_refresh", "warm_comfort", "ceremonial_elixir",
)


def _is_campus_shop_location(location: str) -> bool:
    loc_low = str(location or "").strip().lower()
    if not loc_low or "off-campus" in loc_low:
        return False
    return any(tok in loc_low for tok in _CAMPUS_LOCATION_MARKERS)


def _is_non_combat_non_magic(scen_key: str) -> tuple[bool, bool]:
    tags_set = {str(t).strip().lower() for t in scenario_data.get_scenario_tags(scen_key)}
    is_pure_sol = "slice_of_life" in tags_set and not (
        tags_set & {"fantasy", "isekai", "urban_fantasy", "cyberpunk", "space", "steampunk", "post_apocalypse", "horror"}
    )
    non_combat = scenario_data.is_non_combat_scenario(scen_key) or not scenario_data.is_combat_enabled(scen_key)
    nc_nm = (non_combat or is_pure_sol) and resolve_spell_system_mode(scen_key) == "none"
    return non_combat, nc_nm


def _is_disallowed_spellbook_stock(
    scen_key: str,
    item_type: str,
    item_name: str,
    effect: str = "",
    metadata: Any = None,
) -> bool:
    is_sb_like = (
        item_type.lower() == "spellbook"
        or str(effect or "").lstrip().startswith("[SPELLBOOK_JSON]")
        or any(item_name.lower().startswith(p) for p in _SPELLBOOK_NAME_PREFIXES)
    )
    if not is_sb_like:
        return False
    mode = resolve_spell_system_mode(scen_key)
    if mode in ("anomalous", "none"):
        return True
    meta = metadata if isinstance(metadata, dict) else {}
    sid = str(meta.get("spell_id") or "").strip()
    if not sid or sid.startswith(("awk_", "spirit_summon_", "pact_")):
        return True
    if sid.startswith("proc_"):
        return not isinstance(meta.get("spell_data"), dict)
    eligible_ids = {str(sp.get("id") or "") for sp in get_merchant_learnable_spells(scen_key)}
    return sid not in eligible_ids


def _weighted_pick(options: Sequence[str], eff_level: int, rng_obj: random.Random) -> str:
    if len(options) <= 1:
        return options[0]
    prog = max(0.0, min(1.0, (eff_level - 1) / 10.0))
    weights = [1.0 + prog * (idx / (len(options) - 1)) * 2.2 + (1.0 - prog) * ((len(options) - 1 - idx) / (len(options) - 1)) * 1.4 for idx in range(len(options))]
    return rng_obj.choices(list(options), weights=weights, k=1)[0]


def _pick_dual_tiers(budget: Mapping[str, Any], scen_key: str, eff_level: int, rng_obj: random.Random, *, is_back_room: bool = False, br_rank: int = 1) -> tuple[str, str]:
    q_opts = tuple(budget["quality_tiers"])
    e_opts = tuple(budget["enchantment_tiers"]) if scenario_data.is_magic_enabled_scenario(scen_key) else ("none",)
    if is_back_room:
        q_pick = q_opts[-1] if br_rank >= 3 or len(q_opts) == 1 else q_opts[min(len(q_opts) - 1, max(1, len(q_opts) - 2))]
        e_pick = e_opts[-1] if (br_rank >= 3 or len(e_opts) == 1) else e_opts[min(len(e_opts) - 1, max(1, len(e_opts) - 2))]
        return q_pick, e_pick
    return _weighted_pick(q_opts, eff_level, rng_obj), _weighted_pick(e_opts, eff_level, rng_obj)


def _rotate_slice(pool: Sequence[str], day: int, count: int, offset: int = 0) -> list[str]:
    if not pool or count <= 0:
        return []
    n = len(pool)
    start = (max(0, int(day or 1) - 1) * max(1, count) + offset) % n
    return [pool[(start + i) % n] for i in range(min(count, n))]


def _make_synth_consumable(
    arch_id: str,
    *,
    tier: int,
    scen_key: str,
    is_nsfw: bool,
    is_child: bool,
    rng_obj: random.Random,
    element: str | None = None,
    taste_tags: list[str] | None = None,
    quantity: int | None = None,
) -> dict[str, Any]:
    it = synthesize_consumable(
        arch_id,
        tier=max(1, min(3, int(tier))),
        genre=scen_key,
        element=element,
        taste_tags=taste_tags,
        is_nsfw=bool(is_nsfw and not is_child),
        is_child=bool(is_child),
        rng=rng_obj,
    )
    meta = parse_consumable_metadata(it)
    if meta:
        it["metadata"] = meta
    if quantity is not None:
        it["quantity"] = max(1, int(quantity))
    return it


def _build_venue_consumable_stock(
    merchant_type: str,
    *,
    scen_key: str,
    party_level: int = 1,
    location: str = "",
    is_nsfw: bool = False,
    is_child_player: bool = False,
    priv_bonus: bool = False,
    faction_element_bias: tuple[str, ...] = (),
    restock_day: int = 1,
    rng: random.Random | None = None,
    expanded: bool = False,
) -> list[dict[str, Any]]:
    """Build specialized Schema v2 consumable stock with deterministic day-rotation across all 44 archetypes."""
    _rng = rng if rng is not None else random.Random(f"cons:{merchant_type}:{scen_key}:{restock_day}:{party_level}")
    non_combat, non_combat_non_magic = _is_non_combat_non_magic(scen_key)
    is_school = scenario_data.is_school_scenario(scen_key)
    on_campus = _is_campus_shop_location(location)
    allow_alc_base = not is_child_player and not (on_campus and merchant_type in ("convenience_merchant", "night_market_merchant", "cafe_merchant", "school_merchant"))
    hi_tier = 1 if (priv_bonus or party_level >= 8) else 2
    mid_tier = 2 if (priv_bonus or party_level >= 4) else 3

    def _s(arch: str, t: int = 3, *, element: str | None = None, taste_tags: list[str] | None = None) -> dict[str, Any]:
        return _make_synth_consumable(arch, tier=t, scen_key=scen_key, is_nsfw=is_nsfw, is_child=is_child_player, rng_obj=_rng, element=element, taste_tags=taste_tags)

    items: list[dict[str, Any]] = []
    if merchant_type == "potion_merchant":
        if non_combat_non_magic:
            items.extend([_s("caffeine_brew", mid_tier), _s("herbal_tea", 2), _s("warm_comfort", 3), _s("chilled_refresh", 3), _s("sweet_comfort", mid_tier)])
            if expanded:
                items.extend([_s("ceremonial_elixir", 2), _s("fresh_delicate", 2)])
        else:
            rec_picks = _POTION_RECOVERY_POOL if expanded else ("burst_heal", "burst_mana", _rotate_slice(("targeted_antidote", "coagulant_salve", "panacea_elixir"), restock_day, 1)[0])
            for arch in rec_picks:
                items.append(_s(arch, hi_tier if arch in ("burst_mana", "panacea_elixir") else mid_tier))
            for arch in _rotate_slice(_POTION_ELIXIR_POOL, restock_day, 5 if expanded else 2):
                items.append(_s(arch, 2 if _rng.random() < 0.65 else hi_tier))
            if not non_combat:
                items.append(_s("weapon_coating", 2))
                for arch in _rotate_slice(_POTION_THROWABLE_POOL, restock_day, 4 if expanded else 1):
                    items.append(_s(arch, mid_tier))
                if any(tok in str(scen_key or "").lower() for tok in ("dark", "anomalous", "cyberpunk", "post_apoc", "fantasy", "isekai")):
                    covert_n = 2 if expanded else 1
                    for c_arch in _rotate_slice(_COVERT_POOL, restock_day, covert_n):
                        if c_arch in _BLOCKED_CHILD_ARCHETYPES and (is_child_player or is_school):
                            continue
                        items.append(_s(c_arch, 3 if not expanded else mid_tier))
    elif merchant_type == "general_merchant":
        if non_combat_non_magic:
            items.extend([_s("herbal_tea", 3), _s("trail_ration", 3), _s("chilled_refresh", 3), _s("warm_comfort", 3)])
        else:
            items.extend([_s("burst_heal", 3), _s("trail_ration", 3), _s("caffeine_brew", 3), _s("warm_comfort", 3)])
            if not non_combat:
                items.append(_s("smoke_bomb", 3))
    elif merchant_type == "cafe_merchant":
        items.extend([_s("caffeine_brew", 3), _s("herbal_tea", 2), _s("chilled_refresh", 3), _s("warm_comfort", 3), _s("sweet_comfort", 3, taste_tags=["sweet", "bakery"])])
        if expanded:
            items.extend([_s("ceremonial_elixir", hi_tier), _s("fresh_delicate", 2)])
    elif merchant_type in ("restaurant_merchant", "food_merchant"):
        for f_arch in _rotate_slice(_FOOD_POOL, restock_day, 6 if expanded else 4):
            items.append(_s(f_arch, hi_tier if f_arch == "gourmet_feast" else mid_tier))
        items.append(_s("herbal_tea" if merchant_type == "restaurant_merchant" else "warm_comfort", 3))
        if expanded:
            items.append(_s("chilled_refresh", 2))
            items.append(_s("ceremonial_elixir", 2))
    elif merchant_type == "tavern_merchant":
        items.extend([_s("hearty_meal", 3), _s("spiced_dish", 2), _s("warm_comfort", 3)])
        if allow_alc_base:
            items.append(_s("alcohol_spirit", 3))
            items.append(_s("alcohol_spirit", 2))
    elif merchant_type == "nightclub_merchant":
        if allow_alc_base:
            items.extend([_s("alcohol_spirit", 2), _s("alcohol_spirit", 1)])
        items.extend([_s("chilled_refresh", 2), _s("sweet_comfort", 2), _s("fresh_delicate", 2)])
    elif merchant_type in ("convenience_merchant", "night_market_merchant"):
        items.extend([_s("caffeine_brew", 3), _s("chilled_refresh", 3), _s("sweet_comfort", 3), _s("spiced_dish", 3), _s("hearty_meal", 3)])
        if allow_alc_base:
            items.append(_s("alcohol_spirit", 3))
    elif merchant_type == "school_merchant":
        items.extend([_s("sweet_comfort", 3, taste_tags=["sweet", "bakery"]), _s("caffeine_brew", 3), _s("chilled_refresh", 3), _s("herbal_tea", 3)])
        if not non_combat and not non_combat_non_magic:
            items.append(_s("burst_heal", 3))
    elif merchant_type in ("student_merchant", "club_merchant"):
        items.extend([_s("caffeine_brew", 3), _s("smoke_bomb", 3)])
        if not is_child_player:
            items.append(_s("alcohol_spirit", 3))
        if not non_combat and not is_school and not is_child_player:
            items.append(_s("sleeping_draught", 3))
    elif merchant_type == "adult_store_merchant":
        if is_nsfw and not is_child_player:
            items.extend([_s("warming_massage_oil", 2), _s("aphrodisiac_elixir", 2), _s("pheromone_perfume", 2)])
    elif merchant_type == "anomalous_quartermaster":
        bias_el: str | None = next((resolve_canonical_element(r) for r in faction_element_bias if resolve_canonical_element(r)), None)
        for arch in ("ironhide_elixir", "lucidity_stabilizer", "consecrated_salt_bomb", "flashbang", "smoke_bomb", "weapon_coating", "burst_heal", "burst_mana"):
            items.append(_s(arch, 2 if arch in ("ironhide_elixir", "lucidity_stabilizer", "weapon_coating", "burst_heal", "burst_mana") else 3, element=bias_el if arch == "weapon_coating" else None))
    return items


def _make_equipment_item(
    slot: str,
    *,
    scen_key: str,
    q_tier: str,
    e_tier: str,
    eff_level: int,
    rng_obj: random.Random,
    priv_bonus: bool = False,
    allow_nsfw: bool = False,
    is_child: bool = False,
    archetype: str | None = None,
    use_gear_prefix: bool = True,
) -> Optional[Dict[str, Any]]:
    meta = synthesize_equipment(
        slot,
        scenario=scen_key,
        quality_tier=canonicalize_quality_tier(q_tier),
        enchantment_tier=canonicalize_enchantment_tier(e_tier),
        level=eff_level,
        archetype=archetype,
        is_nsfw=bool(allow_nsfw and not is_child),
        is_child=bool(is_child),
        rng=rng_obj,
    )
    if not isinstance(meta, dict):
        return None
    if slot in ("Main Weapon", "Off-Hand Weapon", "Face"):
        meta["slot"] = slot
    item = wrap_metadata_as_item(meta, use_gear_prefix=use_gear_prefix)
    item["price"] = calculate_balanced_price(
        str(item.get("item_type") or "Item"),
        str(item.get("name") or ""),
        tier=derive_legacy_tier(meta.get("quality_tier", q_tier), meta.get("enchantment_tier", e_tier)),
        scen_key=scen_key,
        metadata=meta,
    )
    item["tier"] = int(meta.get("tier") or derive_legacy_tier(meta.get("quality_tier", q_tier), meta.get("enchantment_tier", e_tier)))
    item["quantity"] = 1
    if priv_bonus:
        item["metadata"]["private_agency_bonus"] = True
        item["effect"] = build_equipment_effect_str(item["metadata"]) if use_gear_prefix else serialize_item(item["metadata"])
    return item


def _make_carry_bag(scen_key: str, q_tier: str, eff_level: int, rng_obj: random.Random) -> Optional[Dict[str, Any]]:
    arch = rng_obj.choice(_CARRY_BAG_ARCHETYPES)
    return _make_equipment_item("Shield", scen_key=scen_key, q_tier=q_tier, e_tier="none", eff_level=eff_level, rng_obj=rng_obj, archetype=arch)


def _build_adult_undergarments(scen_key: str, rng_obj: random.Random) -> list[dict[str, Any]]:
    lace_meta = {
        "name": "Sheer Midnight Lace Lingerie Set", "tier": 2, "tier_name": "Superior",
        "slot": "Bra", "item_type": "Bra", "archetype": "lingerie_set",
        "full_undergarment_set": True, "requires_nsfw": True, "base_dt": 0, "dt": 0,
        "type_dt": {}, "social_modifiers": {}, "stat_modifiers": {}, "social_affinity_bonus": 2,
        "social_flags": ["seductive", "delicate", "intimate", "full_undergarment_set"],
    }
    corset_meta = {
        "name": "Crimson Silk Couture Corset & Garter", "tier": 1, "tier_name": "Masterwork",
        "slot": "Bra", "item_type": "Bra", "archetype": "corset_set",
        "full_undergarment_set": True, "requires_nsfw": True, "base_dt": 0, "dt": 0,
        "type_dt": {}, "social_modifiers": {}, "stat_modifiers": {}, "social_affinity_bonus": 4,
        "social_flags": ["seductive", "luxury", "intimate", "full_undergarment_set"],
    }
    out: list[dict[str, Any]] = [
        {"name": lace_meta["name"], "item_type": "Bra", "slot": "Bra", "description": "Delicate scalloped black lace two-piece lingerie set boxed in discreet velvet tissue.", "price": 165, "quantity": 2, "tier": 2, "requires_nsfw": True, "full_undergarment_set": True, "metadata": lace_meta, "effect": serialize_item(lace_meta)},
        {"name": corset_meta["name"], "item_type": "Bra", "slot": "Bra", "description": "Bespoke crimson silk corset and matching briefs with satin garter straps.", "price": 520, "quantity": 1, "tier": 1, "requires_nsfw": True, "full_undergarment_set": True, "metadata": corset_meta, "effect": serialize_item(corset_meta)},
    ]
    briefs = generate_random_undergarment(scenario=scen_key, slot="Underwear", tier=2, gender="Female", is_nsfw=True, is_child=False)
    if isinstance(briefs, dict):
        bmeta = dict(briefs.get("metadata") or {})
        bmeta["requires_nsfw"] = True
        briefs["requires_nsfw"] = True
        briefs["metadata"] = bmeta
        briefs["effect"] = serialize_item(bmeta)
        briefs["description"] = "Fine scalloped silk and lace briefs folded in discreet velvet wrapping."
        briefs["price"] = calculate_balanced_price("Underwear", briefs.get("name", "Underwear"), tier=int(bmeta.get("tier") or 2), scen_key=scen_key, metadata=bmeta)
        briefs["quantity"] = 2
        briefs["tier"] = int(bmeta.get("tier") or 2)
        out.append(briefs)
    out.append({"name": "Velvet Ribbon Wrist Cuffs", "item_type": "Accessory", "slot": "Accessory 1", "description": "Plush satin-lined cuffs secured with a quick-release silver clasp.", "price": 130, "quantity": 2, "tier": 2, "requires_nsfw": True})
    return out


def _build_spellbook_shelf_items(
    scen_key: str,
    *,
    count: int,
    learned_spell_ids: AbstractSet[str],
    seed_prefix: str,
    rng_obj: random.Random,
    commerce_tier: str,
) -> list[dict[str, Any]]:
    mode = resolve_spell_system_mode(scen_key)
    if mode not in ("arcane", "tech_protocol") or not scenario_data.is_combat_enabled(scen_key):
        return []
    all_learnable = list(get_merchant_learnable_spells(scen_key))
    unlearned = [sp for sp in all_learnable if str(sp.get("id") or "") not in learned_spell_ids]
    known = [sp for sp in all_learnable if str(sp.get("id") or "") in learned_spell_ids]
    rng_obj.shuffle(unlearned)
    rng_obj.shuffle(known)

    proc_tiers = (3,) if commerce_tier == "local" else ((2, 3) if commerce_tier == "town" else (1, 2))
    proc_count = 2 if commerce_tier == "master" and count >= 5 else (1 if count >= 2 else 0)
    proc_spells = [
        generate_procedural_spell(scenario=scen_key, tier=proc_tiers[i % len(proc_tiers)], seed=f"{seed_prefix}:proc:{i}")
        for i in range(proc_count)
    ]
    proc_unlearned = [sp for sp in proc_spells if str(sp.get("id") or "") not in learned_spell_ids]
    proc_known = [sp for sp in proc_spells if str(sp.get("id") or "") in learned_spell_ids]

    ordered = (unlearned + proc_unlearned + known + proc_known)[:count]
    items: list[dict[str, Any]] = []
    for sp in ordered:
        t = int(sp.get("tier") or 3)
        price = 80 if t == 3 else (300 if t == 2 else 1200)
        items.append(format_spellbook_item_for_spell(sp, scenario=scen_key, price=price, quantity=1))
    return items


def _ensure_premodded_showcases(
    stock: list[dict[str, Any]],
    *,
    budget: Mapping[str, Any],
    scen_key: str,
    rng_obj: random.Random,
) -> None:
    if not _resolve_mod_genre_tags(scen_key):
        for it in stock:
            meta = it.get("metadata")
            if isinstance(meta, dict) and isinstance(meta.get("components"), dict):
                meta["components"].pop("mods", None)
        return
    p_min = int(budget["premodded_min"])
    p_max = int(budget["premodded_max"])
    if p_max <= 0:
        return
    venue_mod_tier = str(budget["venue_mod_tier"])
    coexist = scenario_supports_mod_coexistence(scen_key)
    eligible = [
        it for it in stock
        if isinstance(it.get("metadata"), dict)
        and is_moddable_item(it["metadata"], scen_key)
        and it.get("shelf") != "back_room"
    ]
    already_modded = [it for it in eligible if ((it["metadata"].get("components") or {}).get("mods"))]
    target_count = min(len(eligible), max(p_min, min(p_max, len(already_modded) or p_min)))
    chosen: list[dict[str, Any]] = []
    for it in already_modded:
        if len(chosen) >= p_max:
            break
        it["is_premodded_showcase"] = True
        chosen.append(it)

    for it in eligible:
        if len(chosen) >= target_count:
            break
        if it in chosen:
            continue
        meta = dict(it["metadata"])
        has_conv = bool(meta.get("elem_convert_type") and float(meta.get("elem_convert_pct") or 0.0) > 0.0)
        candidates = [
            c for c in get_compatible_mods(meta, scen_key, venue_tier=venue_mod_tier)
            if c.get("installable") and not ((has_conv or coexist) and c.get("is_conversion_mod"))
        ]
        if not candidates:
            continue
        picked = rng_obj.choice(candidates)
        ok, _ = validate_mod_install(meta, picked["mod_id"], scen_key, venue_tier=venue_mod_tier)
        if not ok:
            continue
        updated_meta = install_mod_on_meta(meta, picked["mod_id"], installed_cost=int(picked["base_cost"]))
        it["metadata"] = updated_meta
        it["effect"] = build_equipment_effect_str(updated_meta)
        it["price"] = calculate_balanced_price(
            str(it.get("item_type") or "Item"),
            str(it.get("name") or ""),
            tier=int(it.get("tier") or 2),
            scen_key=scen_key,
            metadata=updated_meta,
        )
        it["is_premodded_showcase"] = True
        chosen.append(it)


def _passes_safety_gates(item: Mapping[str, Any], *, allow_nsfw: bool, is_child: bool, non_combat: bool, non_combat_non_magic: bool, scen_key: str) -> bool:
    meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
    itype_low = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
    slot_low = str(item.get("slot") or meta.get("slot") or "").strip().lower()
    tags = _collect_tags(dict(item), dict(meta))
    ug_kind = _classify_undergarment_kind(dict(item), dict(meta), tags)
    nsfw_ok = bool(allow_nsfw) and not bool(is_child)

    if not nsfw_ok and (
        itype_low in ("bra", "bralette", "underwear", "panties", "briefs", "lingerie", "novelty")
        or slot_low in ("bra", "underwear", "lingerie")
        or bool(item.get("requires_nsfw"))
        or bool(meta.get("requires_nsfw"))
        or ug_kind in ("bra", "underwear")
    ):
        return False

    c_meta = parse_consumable_metadata(dict(item)) or {}
    arch_id = str(item.get("archetype_id") or c_meta.get("archetype_id") or "").strip().lower()
    if is_child and arch_id in _BLOCKED_CHILD_ARCHETYPES:
        return False
    if (non_combat or non_combat_non_magic) and (
        itype_low in _NON_COMBAT_DISALLOWED_TYPES
        or slot_low in ("weapon", "main weapon", "off-hand weapon", "armor")
        or arch_id in _COMBAT_CONSUMABLE_ARCHETYPES
    ):
        return False
    if _is_disallowed_spellbook_stock(scen_key, itype_low, str(item.get("name") or ""), str(item.get("effect") or ""), dict(meta)):
        return False
    return True


def _item_matches_weather(item: Mapping[str, Any], weather_kind: str) -> bool:
    meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
    itype_low = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
    slot_low = str(item.get("slot") or meta.get("slot") or "").strip().lower()
    c_meta = parse_consumable_metadata(dict(item)) or {}
    c_role = str(item.get("consumable_role") or c_meta.get("consumable_role") or "").strip().lower()
    if (
        itype_low in _WEATHER_COMBAT_EXCLUDED_TYPES
        or slot_low in ("weapon", "main weapon", "off-hand weapon")
        or c_role in ("coating", "throwable", "covert")
        or str(c_meta.get("tactical_kind") or "").strip().lower() == "weapon_coating"
    ):
        return False

    thermal = str(c_meta.get("thermal_effect") or meta.get("thermal_effect") or "").strip().lower()
    t_prof = meta.get("thermal_profile") if isinstance(meta.get("thermal_profile"), Mapping) else {}
    tags_low = {str(t).strip().lower() for t in _collect_tags(dict(item), dict(meta))}

    if weather_kind == "cold":
        if (
            thermal == "warming"
            or bool(tags_low & {"winter_insulated", "insulated", "thermal", "warmer_passive"})
            or int(t_prof.get("insulation") or 0) >= 2
        ):
            return True
    elif weather_kind == "rain":
        if (
            thermal == "drying"
            or bool(tags_low & {"rainproof", "waterproof", "stormproof", "umbrella_passive", "dries_wet"})
            or bool(t_prof.get("waterproof"))
        ):
            return True
    elif weather_kind == "heat":
        if (
            thermal == "cooling"
            or bool(tags_low & {"breathable", "summer_wear", "cooling", "parasol_passive"})
            or int(t_prof.get("breathability") or 0) >= 2
        ):
            return True
    else:
        return False

    # Never fall back to generic name/description keywords on armor/shields/combat wearables.
    if itype_low in _WEATHER_COMBAT_GEAR_TYPES or slot_low in ("armor", "shield"):
        return False

    text = f"{item.get('name') or ''} {item.get('description') or ''}".lower()
    if weather_kind == "cold":
        return bool(_WEATHER_COLD_RE.search(text)) and "coating" not in text
    if weather_kind == "rain":
        return bool(_WEATHER_RAIN_RE.search(text))
    if weather_kind == "heat":
        return bool(_WEATHER_HEAT_RE.search(text))
    return False


def _detect_severe_weather_kind(weather_state: Mapping[str, Any] | None) -> str:
    if not isinstance(weather_state, Mapping):
        return ""
    raw = str(
        weather_state.get("weather_archetype")
        or weather_state.get("archetype")
        or weather_state.get("condition")
        or weather_state.get("weather")
        or ""
    ).strip().lower().replace(" ", "_")
    if raw in _SEVERE_WEATHER_COLD:
        return "cold"
    if raw in _SEVERE_WEATHER_RAIN:
        return "rain"
    if raw in _SEVERE_WEATHER_HEAT:
        return "heat"
    return ""


def _generate_back_room_item(
    merchant_types: Sequence[str],
    *,
    budget: Mapping[str, Any],
    scen_key: str,
    eff_level: int,
    allow_nsfw: bool,
    is_child: bool,
    non_combat: bool,
    rng_obj: random.Random,
    br_rank: int,
    priv_bonus: bool,
) -> Optional[Dict[str, Any]]:
    q_tier, e_tier = _pick_dual_tiers(budget, scen_key, eff_level, rng_obj, is_back_room=True, br_rank=br_rank)
    primary = merchant_types[0] if merchant_types else "general_merchant"
    if non_combat:
        if primary in ("gift_merchant", "accessories_merchant", "cafe_merchant", "food_merchant", "restaurant_merchant", "festival_stall", "school_merchant"):
            gifts = get_themed_gifts(scen_key, allow_nsfw=allow_nsfw, is_child=is_child, max_tier=1 if br_rank >= 3 else 2)
            if gifts:
                pick = dict(rng_obj.choice(gifts))
                pick["shelf"] = "back_room"
                pick["back_room_min_rank"] = br_rank
                return pick
        slot = rng_obj.choice(("Outer Top", "Inner Top", "Bottom", "Accessory 1"))
        item = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_tier, e_tier="none", eff_level=eff_level, rng_obj=rng_obj, allow_nsfw=allow_nsfw, is_child=is_child)
    elif primary in ("weapon_merchant", "weaponsmith", "blacksmith", "quartermaster"):
        slot = "Main Weapon" if br_rank >= 3 else rng_obj.choice(("Main Weapon", "Off-Hand Weapon", "Shield") if primary != "quartermaster" else ("Main Weapon", "Armor", "Shield"))
        item = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_tier, e_tier=e_tier, eff_level=eff_level, rng_obj=rng_obj, priv_bonus=priv_bonus, allow_nsfw=allow_nsfw, is_child=is_child)
    elif primary in ("armor_merchant", "armorer"):
        slot = "Armor" if br_rank >= 3 else rng_obj.choice(("Armor", "Head", "Shield"))
        item = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_tier, e_tier=e_tier, eff_level=eff_level, rng_obj=rng_obj, priv_bonus=priv_bonus, allow_nsfw=allow_nsfw, is_child=is_child)
    elif primary in ("clothes_merchant", "brand_clothes_merchant"):
        slot = rng_obj.choice(("Outer Top", "Inner Top", "Bottom", "Shoes"))
        item = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_tier, e_tier=e_tier, eff_level=eff_level, rng_obj=rng_obj, allow_nsfw=allow_nsfw, is_child=is_child)
    elif primary == "spellbook_merchant" and resolve_spell_system_mode(scen_key) in ("arcane", "tech_protocol"):
        sp = generate_procedural_spell(scenario=scen_key, tier=1 if br_rank >= 3 else 2, seed=f"br:{scen_key}:{br_rank}:{rng_obj.randint(1, 999999)}")
        item = format_spellbook_item_for_spell(sp, scenario=scen_key, price=1200 if br_rank >= 3 else 340, quantity=1)
    elif primary == "magic_merchant":
        if resolve_spell_system_mode(scen_key) in ("arcane", "tech_protocol") and br_rank >= 3:
            sp = generate_procedural_spell(scenario=scen_key, tier=1, seed=f"br:magic:{scen_key}:{br_rank}:{rng_obj.randint(1, 999999)}")
            item = format_spellbook_item_for_spell(sp, scenario=scen_key, price=1200, quantity=1)
        else:
            slot = "Accessory 1" if br_rank >= 3 else rng_obj.choice(("Accessory 1", "Outer Top", "Inner Top"))
            item = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_tier, e_tier=e_tier, eff_level=eff_level, rng_obj=rng_obj, priv_bonus=priv_bonus, allow_nsfw=allow_nsfw, is_child=is_child)
    elif primary == "adult_store_merchant":
        if allow_nsfw and not is_child:
            adult_pool = _build_adult_undergarments(scen_key, rng_obj)
            pick_arch = "aphrodisiac_elixir" if br_rank >= 3 else "pheromone_perfume"
            item = _make_synth_consumable(pick_arch, tier=1 if br_rank >= 3 else 2, scen_key=scen_key, is_nsfw=True, is_child=False, rng_obj=rng_obj, quantity=1) if br_rank >= 3 else dict(adult_pool[0])
        else:
            gifts = get_themed_gifts(scen_key, allow_nsfw=False, is_child=is_child, max_tier=1 if br_rank >= 3 else 2)
            item = dict(rng_obj.choice(gifts)) if gifts else _make_equipment_item("Accessory 1", scen_key=scen_key, q_tier=q_tier, e_tier="none", eff_level=eff_level, rng_obj=rng_obj, allow_nsfw=False, is_child=is_child)
    elif primary in ("gift_merchant", "accessories_merchant", "festival_stall", "school_merchant"):
        gifts = get_themed_gifts(scen_key, allow_nsfw=allow_nsfw, is_child=is_child, max_tier=1 if br_rank >= 3 else 2)
        if primary == "accessories_merchant" and br_rank < 3:
            item = _make_equipment_item(rng_obj.choice(("Accessory 1", "Face", "Head")), scen_key=scen_key, q_tier=q_tier, e_tier=e_tier, eff_level=eff_level, rng_obj=rng_obj, allow_nsfw=allow_nsfw, is_child=is_child)
        elif gifts:
            item = dict(rng_obj.choice(gifts))
        else:
            item = _make_equipment_item("Accessory 1", scen_key=scen_key, q_tier=q_tier, e_tier="none", eff_level=eff_level, rng_obj=rng_obj, allow_nsfw=allow_nsfw, is_child=is_child)
    elif primary in ("convenience_merchant", "night_market_merchant", "student_merchant", "club_merchant"):
        arch = "gourmet_feast" if primary == "night_market_merchant" else ("ceremonial_elixir" if br_rank >= 3 else "sweet_comfort")
        item = _make_synth_consumable(arch, tier=1 if br_rank >= 3 else 2, scen_key=scen_key, is_nsfw=allow_nsfw, is_child=is_child, rng_obj=rng_obj, quantity=1)
    elif primary in ("potion_merchant", "food_merchant", "cafe_merchant", "restaurant_merchant", "tavern_merchant", "nightclub_merchant"):
        arch = "gourmet_feast" if primary in ("food_merchant", "restaurant_merchant") else ("ceremonial_elixir" if primary in ("cafe_merchant",) else ("panacea_elixir" if br_rank >= 3 else "rejuvenation_draught"))
        if is_child and arch in _BLOCKED_CHILD_ARCHETYPES:
            arch = "rejuvenation_draught"
        item = _make_synth_consumable(arch, tier=1 if br_rank >= 3 else 2, scen_key=scen_key, is_nsfw=allow_nsfw, is_child=is_child, rng_obj=rng_obj, quantity=1)
    elif primary == "general_merchant":
        item = _make_equipment_item(rng_obj.choice(("Main Weapon", "Armor", "Accessory 1")), scen_key=scen_key, q_tier=q_tier, e_tier=e_tier, eff_level=eff_level, rng_obj=rng_obj, priv_bonus=priv_bonus, allow_nsfw=allow_nsfw, is_child=is_child)
    else:
        item = _make_equipment_item(rng_obj.choice(("Outer Top", "Accessory 1", "Face")), scen_key=scen_key, q_tier=q_tier, e_tier=e_tier, eff_level=eff_level, rng_obj=rng_obj, allow_nsfw=allow_nsfw, is_child=is_child)

    if isinstance(item, dict):
        item["shelf"] = "back_room"
        item["back_room_min_rank"] = int(br_rank)
        item["quantity"] = 1
    return item


def _collect_archetype_items(
    merchant_type: str,
    *,
    budget: Mapping[str, Any],
    commerce_tier: str,
    scen_key: str,
    eff_level: int,
    restock_day: int,
    allow_nsfw: bool,
    is_child: bool,
    non_combat: bool,
    non_combat_non_magic: bool,
    learned_spell_ids: AbstractSet[str],
    seed_prefix: str,
    rng_obj: random.Random,
    location: str,
    priv_bonus: bool,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    def _eq(slot: str, *, q_ov: str | None = None, e_ov: str | None = None) -> None:
        q_t, e_t = _pick_dual_tiers(budget, scen_key, eff_level, rng_obj)
        built = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_ov or q_t, e_tier=e_ov or e_t, eff_level=eff_level, rng_obj=rng_obj, priv_bonus=priv_bonus, allow_nsfw=allow_nsfw, is_child=is_child)
        if built:
            items.append(built)

    if merchant_type in ("weapon_merchant", "weaponsmith"):
        if not non_combat:
            for slot in ("Main Weapon", "Off-Hand Weapon", "Shield", "Main Weapon", "Main Weapon", "Off-Hand Weapon", "Shield", "Main Weapon", "Main Weapon", "Off-Hand Weapon"):
                _eq(slot)
            items.extend(_build_venue_consumable_stock("potion_merchant", scen_key=scen_key, party_level=eff_level, location=location, is_nsfw=allow_nsfw, is_child_player=is_child, priv_bonus=priv_bonus, restock_day=restock_day, rng=rng_obj)[:2])
            bag = _make_carry_bag(scen_key, budget["quality_tiers"][-1], eff_level, rng_obj)
            if bag:
                items.append(bag)
        else:
            for slot in ("Outer Top", "Accessory 1", "Gloves", "Shoes"):
                _eq(slot)
    elif merchant_type in ("armor_merchant", "armorer"):
        if not non_combat:
            for slot in ("Armor", "Head", "Face", "Gloves", "Shoes", "Armor", "Shield", "Head", "Face", "Gloves", "Shoes"):
                _eq(slot)
            bag = _make_carry_bag(scen_key, budget["quality_tiers"][-1], eff_level, rng_obj)
            if bag:
                items.append(bag)
        else:
            for slot in ("Outer Top", "Inner Top", "Bottom", "Head", "Face", "Gloves", "Shoes"):
                _eq(slot)
    elif merchant_type in ("clothes_merchant", "brand_clothes_merchant"):
        b_lvl = max(eff_level, 7) if merchant_type == "brand_clothes_merchant" else eff_level
        for slot in ("Inner Top", "Outer Top", "Bottom", "Shoes", "Gloves", "Head", "Face", "Outer Top", "Inner Top", "Bottom", "Shoes", "Accessory 1"):
            q_t, e_t = _pick_dual_tiers(budget, scen_key, b_lvl, rng_obj)
            built = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_t, e_tier="none" if non_combat else e_t, eff_level=b_lvl, rng_obj=rng_obj, allow_nsfw=allow_nsfw, is_child=is_child)
            if built:
                items.append(built)
        bag = _make_carry_bag(scen_key, budget["quality_tiers"][-1], b_lvl, rng_obj)
        if bag:
            items.append(bag)
        if allow_nsfw and not is_child and merchant_type == "brand_clothes_merchant":
            items.extend(_build_adult_undergarments(scen_key, rng_obj)[:2])
    elif merchant_type == "accessories_merchant":
        for slot in ("Face", "Accessory 1", "Accessory 1", "Head", "Face", "Accessory 1", "Accessory 1", "Gloves"):
            _eq(slot)
        items.extend(get_themed_gifts(scen_key, allow_nsfw=allow_nsfw, is_child=is_child, max_tier=3)[:4])
    elif merchant_type == "gift_merchant":
        gifts = get_themed_gifts(scen_key, allow_nsfw=allow_nsfw, is_child=is_child, max_tier=3)
        if commerce_tier == "local":
            gifts = [g for g in gifts if int(g["tier"]) >= 2] or gifts
        items.extend(gifts)
        _eq("Accessory 1")
        bag = _make_carry_bag(scen_key, budget["quality_tiers"][0], eff_level, rng_obj)
        if bag:
            items.append(bag)
    elif merchant_type == "spellbook_merchant":
        sb_count = 6 if commerce_tier == "local" else (8 if commerce_tier == "town" else 10)
        items.extend(_build_spellbook_shelf_items(scen_key, count=sb_count, learned_spell_ids=learned_spell_ids, seed_prefix=seed_prefix, rng_obj=rng_obj, commerce_tier=commerce_tier))
        for arch in ("burst_mana", "arcane_surge_elixir", "ceremonial_elixir", "herbal_tea"):
            items.append(_make_synth_consumable(arch, tier=2 if commerce_tier != "local" else 3, scen_key=scen_key, is_nsfw=allow_nsfw, is_child=is_child, rng_obj=rng_obj))
        _eq("Accessory 1")
    elif merchant_type == "magic_merchant":
        items.extend(_build_spellbook_shelf_items(scen_key, count=3, learned_spell_ids=learned_spell_ids, seed_prefix=seed_prefix, rng_obj=rng_obj, commerce_tier=commerce_tier))
        for slot in ("Accessory 1", "Accessory 1", "Face", "Outer Top", "Inner Top"):
            _eq(slot)
        items.extend([_make_synth_consumable("burst_mana", tier=2, scen_key=scen_key, is_nsfw=allow_nsfw, is_child=is_child, rng_obj=rng_obj), _make_synth_consumable("elemental_ward_tonic", tier=2, scen_key=scen_key, is_nsfw=allow_nsfw, is_child=is_child, rng_obj=rng_obj), _make_synth_consumable("ceremonial_elixir", tier=2, scen_key=scen_key, is_nsfw=allow_nsfw, is_child=is_child, rng_obj=rng_obj)])
    elif merchant_type == "blacksmith":
        if not non_combat:
            for slot in ("Main Weapon", "Off-Hand Weapon", "Shield", "Armor", "Head", "Gloves", "Shoes", "Main Weapon", "Armor"):
                _eq(slot)
            items.extend(_build_venue_consumable_stock("potion_merchant", scen_key=scen_key, party_level=eff_level, location=location, is_nsfw=allow_nsfw, is_child_player=is_child, priv_bonus=priv_bonus, restock_day=restock_day, rng=rng_obj)[:2])
            bag = _make_carry_bag(scen_key, budget["quality_tiers"][-1], eff_level, rng_obj)
            if bag:
                items.append(bag)
        else:
            for slot in ("Outer Top", "Gloves", "Shoes", "Accessory 1"):
                _eq(slot)
    elif merchant_type == "quartermaster":
        if not non_combat:
            for slot in ("Main Weapon", "Off-Hand Weapon", "Armor", "Shield", "Head", "Face", "Gloves", "Shoes", "Accessory 1"):
                _eq(slot)
            qm_cons = "anomalous_quartermaster" if scenario_data.is_anomalous_incursions_scenario(scen_key) else "general_merchant"
            items.extend(_build_venue_consumable_stock(qm_cons, scen_key=scen_key, party_level=eff_level, location=location, is_nsfw=allow_nsfw, is_child_player=is_child, priv_bonus=priv_bonus, restock_day=restock_day, rng=rng_obj))
            bag = _make_carry_bag(scen_key, budget["quality_tiers"][-1], eff_level, rng_obj)
            if bag:
                items.append(bag)
        else:
            for slot in ("Outer Top", "Inner Top", "Shoes", "Accessory 1"):
                _eq(slot)
            bag = _make_carry_bag(scen_key, budget["quality_tiers"][0], eff_level, rng_obj)
            if bag:
                items.append(bag)
    elif merchant_type == "festival_stall":
        for f_arch in _rotate_slice(("sweet_comfort", "spiced_dish", "hearty_meal", "chilled_refresh", "warm_comfort", "herbal_tea"), restock_day, 5):
            items.append(_make_synth_consumable(f_arch, tier=2 if f_arch == "spiced_dish" else 3, scen_key=scen_key, is_nsfw=allow_nsfw, is_child=is_child, rng_obj=rng_obj))
        items.extend(get_themed_gifts(scen_key, allow_nsfw=allow_nsfw, is_child=is_child, max_tier=3)[:5])
        for slot in ("Outer Top", "Inner Top", "Face", "Accessory 1"):
            _eq(slot, e_ov="none")
    elif merchant_type == "adult_store_merchant":
        if allow_nsfw and not is_child:
            items.extend(_build_adult_undergarments(scen_key, rng_obj))
            items.extend(_build_venue_consumable_stock("adult_store_merchant", scen_key=scen_key, party_level=eff_level, location=location, is_nsfw=True, is_child_player=False, priv_bonus=priv_bonus, restock_day=restock_day, rng=rng_obj, expanded=True))
            items.extend(get_themed_gifts(scen_key, allow_nsfw=True, is_child=False, max_tier=3)[:4])
        else:
            items.extend(get_themed_gifts(scen_key, allow_nsfw=False, is_child=is_child, max_tier=3)[:4])
    elif merchant_type in ("potion_merchant", "food_merchant", "cafe_merchant", "restaurant_merchant", "tavern_merchant", "nightclub_merchant", "convenience_merchant", "night_market_merchant", "school_merchant", "student_merchant", "club_merchant"):
        items.extend(_build_venue_consumable_stock(merchant_type, scen_key=scen_key, party_level=eff_level, location=location, is_nsfw=allow_nsfw, is_child_player=is_child, priv_bonus=priv_bonus, restock_day=restock_day, rng=rng_obj, expanded=(commerce_tier != "local")))
        if merchant_type == "convenience_merchant":
            items.append({"name": "Clear Vinyl Umbrella", "item_type": "Item", "description": "Sturdy transparent umbrella racked beside the konbini entrance.", "price": 15, "quantity": 4, "tier": 3, "tags": ["umbrella_passive", "rainproof"]})
            if scenario_data.is_anomalous_incursions_scenario(scen_key) or scenario_data.is_anomalous_high_school_scenario(scen_key):
                items.extend([
                    {"name": "Fried Tofu (Inari)", "item_type": "Consumable", "description": "Sweet simmered aburaage pockets prized by shrine fox spirits.", "price": 18, "quantity": 4, "tier": 3, "tags": ["fried_tofu", "offering"]},
                    {"name": "Prime Beef Jerky", "item_type": "Consumable", "description": "Savory dried beef strips suitable as a hound-pact offering.", "price": 24, "quantity": 3, "tier": 3, "tags": ["meat", "offering"]},
                    {"name": "Glass Marbles", "item_type": "Item", "description": "A rattling net pouch of translucent blue marbles.", "price": 12, "quantity": 3, "tier": 3, "tags": ["marble", "offering"]},
                    {"name": "Mineral Bath Salts", "item_type": "Item", "description": "Scented cedar-and-sulfur bath salts sealed in foil.", "price": 22, "quantity": 3, "tier": 3, "tags": ["bath", "salt", "offering"]},
                ])
        elif merchant_type == "school_merchant":
            items.append({"name": "Campus Co-op Notebook Set", "item_type": "Item", "description": "Crisp grid-lined notebooks stamped with the academy crest.", "price": 15, "quantity": 5, "tier": 3})
            items.append({"name": "Spare Silk Uniform Ribbon & Tie", "item_type": "Accessory", "slot": "Accessory 1", "description": "Freshly pressed replacement academy neckwear.", "price": 35, "quantity": 3, "tier": 3})
            bag = _make_carry_bag(scen_key, "standard", eff_level, rng_obj)
            if bag:
                items.append(bag)
        elif merchant_type == "club_merchant":
            items.append({"name": "Custom Embroidered Club Armband", "item_type": "Accessory", "slot": "Accessory 1", "description": "Heavy woven club armband stitched with officer stripes.", "price": 36, "quantity": 2, "tier": 3})
        elif merchant_type == "student_merchant":
            items.append({"name": "Forged Corridor Hall Pass", "item_type": "Item", "description": "Uncannily convincing stamped hall pass tucked inside a folded sleeve.", "price": 32, "quantity": 2, "tier": 2})
        elif merchant_type == "night_market_merchant":
            items.append({"name": "Hand-Painted Lantern Hairpin", "item_type": "Accessory", "slot": "Accessory 1", "description": "Artisanal bazaar hairpin enameled with warm festival motifs.", "price": 95, "quantity": 2, "tier": 2})
            if scenario_data.is_anomalous_incursions_scenario(scen_key) or scenario_data.is_anomalous_high_school_scenario(scen_key):
                items.extend([
                    {"name": "White Incense Bundle", "item_type": "Item", "description": "Pale consecrated incense sticks favored by shrine spirits.", "price": 20, "quantity": 5, "tier": 3, "tags": ["incense", "offering"]},
                    {"name": "Pulut Kuning Offering", "item_type": "Consumable", "description": "Turmeric glutinous rice paired with a boiled egg for traditional acacak rites.", "price": 28, "quantity": 3, "tier": 3, "tags": ["pulut", "rice", "egg", "offering"]},
                    {"name": "Cold-Iron Oil", "item_type": "Item", "description": "Fragrant kemboja-infused oil for maintaining iron wards and seals.", "price": 25, "quantity": 3, "tier": 3, "tags": ["oil", "iron", "offering"]},
                    {"name": "Salted Rye Bread", "item_type": "Consumable", "description": "Coarse dark rye dusted with sea salt for forest-spirit tribute.", "price": 16, "quantity": 4, "tier": 3, "tags": ["bread", "salt", "offering"]},
                ])
        items.extend(get_themed_gifts(scen_key, allow_nsfw=allow_nsfw, is_child=is_child, max_tier=3)[:3])
    elif merchant_type == "general_merchant":
        slots = ("Outer Top", "Inner Top", "Bottom", "Shoes", "Accessory 1", "Gloves", "Head") if non_combat else ("Main Weapon", "Off-Hand Weapon", "Armor", "Shield", "Outer Top", "Inner Top", "Shoes", "Head", "Face", "Accessory 1")
        for slot in slots[:6]:
            _eq(slot)
        items.extend(_build_venue_consumable_stock("general_merchant", scen_key=scen_key, party_level=eff_level, location=location, is_nsfw=allow_nsfw, is_child_player=is_child, priv_bonus=priv_bonus, restock_day=restock_day, rng=rng_obj))
        bag = _make_carry_bag(scen_key, budget["quality_tiers"][0], eff_level, rng_obj)
        if bag:
            items.append(bag)
        items.extend(get_themed_gifts(scen_key, allow_nsfw=allow_nsfw, is_child=is_child, max_tier=3)[:3])
        if not non_combat_non_magic:
            items.extend(_build_spellbook_shelf_items(scen_key, count=2, learned_spell_ids=learned_spell_ids, seed_prefix=f"{seed_prefix}:gen", rng_obj=rng_obj, commerce_tier=commerce_tier))
    else:
        for slot in ("Outer Top", "Inner Top", "Bottom", "Shoes", "Accessory 1"):
            _eq(slot, e_ov="none" if non_combat else None)
        items.extend(_build_venue_consumable_stock("general_merchant", scen_key=scen_key, party_level=eff_level, location=location, is_nsfw=allow_nsfw, is_child_player=is_child, priv_bonus=priv_bonus, restock_day=restock_day, rng=rng_obj))
        bag = _make_carry_bag(scen_key, budget["quality_tiers"][0], eff_level, rng_obj)
        if bag:
            items.append(bag)
        items.extend(get_themed_gifts(scen_key, allow_nsfw=allow_nsfw, is_child=is_child, max_tier=3)[:3])
    return items


def _pad_stock_to_min(
    stock: list[dict[str, Any]],
    *,
    target_min: int,
    merchant_types: Sequence[str],
    budget: Mapping[str, Any],
    scen_key: str,
    eff_level: int,
    allow_nsfw: bool,
    is_child: bool,
    non_combat: bool,
    rng_obj: random.Random,
    priv_bonus: bool,
    restock_day: int,
) -> None:
    primary = merchant_types[0] if merchant_types else "general_merchant"
    gifts = get_themed_gifts(scen_key, allow_nsfw=allow_nsfw, is_child=is_child, max_tier=3)
    food_drink_cycle = tuple(
        a for a in (*_FOOD_POOL, *_DRINK_POOL) if not (is_child and a in _BLOCKED_CHILD_ARCHETYPES)
    )
    combat_cycle = tuple(
        a for a in (*_POTION_RECOVERY_POOL, *_POTION_ELIXIR_POOL, *_POTION_THROWABLE_POOL)
        if not (is_child and a in _BLOCKED_CHILD_ARCHETYPES)
    )
    attempts = 0
    while len(stock) < target_min and attempts < 40:
        attempts += 1
        if primary in ("weapon_merchant", "weaponsmith", "blacksmith", "quartermaster") and not non_combat:
            slot = ("Main Weapon", "Off-Hand Weapon", "Shield", "Armor")[attempts % 4] if primary in ("blacksmith", "quartermaster") else ("Main Weapon", "Off-Hand Weapon", "Shield")[attempts % 3]
            q_t, e_t = _pick_dual_tiers(budget, scen_key, eff_level, rng_obj)
            it = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_t, e_tier=e_t, eff_level=eff_level, rng_obj=rng_obj, priv_bonus=priv_bonus, allow_nsfw=allow_nsfw, is_child=is_child)
        elif primary in ("armor_merchant", "armorer") and not non_combat:
            slot = ("Armor", "Head", "Face", "Gloves", "Shoes", "Shield")[attempts % 6]
            q_t, e_t = _pick_dual_tiers(budget, scen_key, eff_level, rng_obj)
            it = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_t, e_tier=e_t, eff_level=eff_level, rng_obj=rng_obj, priv_bonus=priv_bonus, allow_nsfw=allow_nsfw, is_child=is_child)
        elif primary in ("clothes_merchant", "brand_clothes_merchant", "accessories_merchant"):
            slot = ("Accessory 1", "Face", "Head", "Gloves")[attempts % 4] if primary == "accessories_merchant" else ("Outer Top", "Inner Top", "Bottom", "Shoes", "Gloves", "Head", "Face", "Accessory 1")[attempts % 8]
            q_t, e_t = _pick_dual_tiers(budget, scen_key, eff_level, rng_obj)
            it = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_t, e_tier="none" if non_combat else e_t, eff_level=eff_level, rng_obj=rng_obj, allow_nsfw=allow_nsfw, is_child=is_child)
        elif primary == "magic_merchant":
            if attempts % 2 == 0:
                arch = ("burst_mana", "elemental_ward_tonic", "ceremonial_elixir", "herbal_tea")[attempts % 4]
                it = _make_synth_consumable(arch, tier=2 if budget["venue_mod_tier"] == "master" else 3, scen_key=scen_key, is_nsfw=allow_nsfw, is_child=is_child, rng_obj=rng_obj)
            else:
                slot = ("Accessory 1", "Face", "Outer Top", "Inner Top")[attempts % 4]
                q_t, e_t = _pick_dual_tiers(budget, scen_key, eff_level, rng_obj)
                it = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_t, e_tier="none" if non_combat else e_t, eff_level=eff_level, rng_obj=rng_obj, allow_nsfw=allow_nsfw, is_child=is_child)
        elif primary in ("potion_merchant",) and not non_combat:
            arch = combat_cycle[(restock_day + attempts) % len(combat_cycle)]
            it = _make_synth_consumable(arch, tier=2 if budget["venue_mod_tier"] == "master" else 3, scen_key=scen_key, is_nsfw=allow_nsfw, is_child=is_child, rng_obj=rng_obj)
        elif primary in ("food_merchant", "cafe_merchant", "restaurant_merchant", "tavern_merchant", "nightclub_merchant", "convenience_merchant", "night_market_merchant", "school_merchant", "festival_stall", "student_merchant", "club_merchant"):
            arch = food_drink_cycle[(restock_day + attempts) % len(food_drink_cycle)]
            it = _make_synth_consumable(arch, tier=2 if attempts % 2 == 0 else 3, scen_key=scen_key, is_nsfw=allow_nsfw, is_child=is_child, rng_obj=rng_obj)
        elif primary in _NON_WEAPON_SPECIALISTS:
            if gifts and attempts % 2 == 0:
                it = dict(gifts[attempts % len(gifts)])
            else:
                slot = ("Outer Top", "Inner Top", "Face", "Accessory 1")[attempts % 4]
                q_t, e_t = _pick_dual_tiers(budget, scen_key, eff_level, rng_obj)
                it = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_t, e_tier="none", eff_level=eff_level, rng_obj=rng_obj, allow_nsfw=allow_nsfw, is_child=is_child)
        elif gifts and attempts % 2 == 0:
            it = dict(gifts[attempts % len(gifts)])
        elif primary == "general_merchant" and not non_combat:
            slot = ("Main Weapon", "Armor", "Accessory 1", "Shoes")[attempts % 4]
            q_t, e_t = _pick_dual_tiers(budget, scen_key, eff_level, rng_obj)
            it = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_t, e_tier=e_t, eff_level=eff_level, rng_obj=rng_obj, allow_nsfw=allow_nsfw, is_child=is_child)
        else:
            slot = ("Outer Top", "Bottom", "Shoes", "Accessory 1")[attempts % 4]
            q_t, e_t = _pick_dual_tiers(budget, scen_key, eff_level, rng_obj)
            it = _make_equipment_item(slot, scen_key=scen_key, q_tier=q_t, e_tier="none" if non_combat else e_t, eff_level=eff_level, rng_obj=rng_obj, allow_nsfw=allow_nsfw, is_child=is_child)
        if isinstance(it, dict):
            stock.append(it)


def build_venue_shelf_stock(
    *,
    session_id: int,
    node_id: str,
    vendor_key: str,
    merchant_types: Sequence[str],
    commerce_tier: str,
    scen_key: str,
    player_level: int,
    restock_day: int,
    festival_shop_sig: str = "",
    allow_nsfw: bool = False,
    is_child: bool = False,
    rare_find_bonus: float = 0.0,
    learned_spell_ids: AbstractSet[str] = frozenset(),
    weather_state: dict | None = None,
    has_back_room: bool = True,
    location: str = "",
    priv_bonus: bool = False,
) -> tuple[list[dict[str, Any]], bool]:
    """Build deterministic seeded shelf stock scaled by venue commerce tier.

    Returns `(raw_stock, weather_featured_active)`.
    """
    tier_key = str(commerce_tier or "local").strip().lower()
    if tier_key not in VENUE_TIER_BUDGETS:
        tier_key = "local"
    budget = VENUE_TIER_BUDGETS[tier_key]
    mtypes = tuple(dict.fromkeys(str(m).strip() for m in merchant_types if str(m or "").strip())) or ("general_merchant",)
    seed_str = f"shop:{int(session_id or 0)}:{node_id}:{vendor_key}:{int(restock_day or 1)}:{festival_shop_sig}"
    rng_obj = random.Random(seed_str)
    rare_clamped = min(0.25, max(0.0, float(rare_find_bonus or 0.0)))
    eff_level = max(1, int(player_level or 1) + int(round(rare_clamped * 20)))
    non_combat, non_combat_non_magic = _is_non_combat_non_magic(scen_key)

    raw_pool: list[dict[str, Any]] = []
    for idx, mt in enumerate(mtypes):
        raw_pool.extend(
            _collect_archetype_items(
                mt,
                budget=budget,
                commerce_tier=tier_key,
                scen_key=scen_key,
                eff_level=eff_level,
                restock_day=restock_day,
                allow_nsfw=allow_nsfw,
                is_child=is_child,
                non_combat=non_combat,
                non_combat_non_magic=non_combat_non_magic,
                learned_spell_ids=learned_spell_ids,
                seed_prefix=f"{seed_str}:{idx}",
                rng_obj=rng_obj,
                location=location,
                priv_bonus=priv_bonus,
            )
        )

    raw_pool = [
        it for it in raw_pool
        if isinstance(it, dict) and it.get("name")
        and _passes_safety_gates(it, allow_nsfw=allow_nsfw, is_child=is_child, non_combat=non_combat, non_combat_non_magic=non_combat_non_magic, scen_key=scen_key)
    ]

    br_items: list[dict[str, Any]] = []
    if has_back_room:
        for br_rank in budget["back_room_ranks"]:
            br_it = _generate_back_room_item(
                mtypes,
                budget=budget,
                scen_key=scen_key,
                eff_level=eff_level,
                allow_nsfw=allow_nsfw,
                is_child=is_child,
                non_combat=non_combat,
                rng_obj=rng_obj,
                br_rank=int(br_rank),
                priv_bonus=priv_bonus,
            )
            if br_it and _passes_safety_gates(br_it, allow_nsfw=allow_nsfw, is_child=is_child, non_combat=non_combat, non_combat_non_magic=non_combat_non_magic, scen_key=scen_key):
                br_items.append(br_it)

    target_total = rng_obj.randint(int(budget["min_items"]), int(budget["max_items"]))
    regular_target = max(1, target_total - len(br_items))
    regular_pool = raw_pool

    if len(regular_pool) < regular_target:
        _pad_stock_to_min(
            regular_pool,
            target_min=regular_target,
            merchant_types=mtypes,
            budget=budget,
            scen_key=scen_key,
            eff_level=eff_level,
            allow_nsfw=allow_nsfw,
            is_child=is_child,
            non_combat=non_combat,
            rng_obj=rng_obj,
            priv_bonus=priv_bonus,
            restock_day=restock_day,
        )
        regular_pool = [
            it for it in regular_pool
            if isinstance(it, dict) and it.get("name")
            and _passes_safety_gates(it, allow_nsfw=allow_nsfw, is_child=is_child, non_combat=non_combat, non_combat_non_magic=non_combat_non_magic, scen_key=scen_key)
        ]

    # Deduplicate by display name, preserving unlearned-first spellbook ordering
    deduped = deduplicate_shop_names(regular_pool + br_items, scen_key)
    dedup_br = [it for it in deduped if it.get("shelf") == "back_room"]
    dedup_reg = [it for it in deduped if it.get("shelf") != "back_room"]

    # Trim regular items down to regular_target while prioritizing spellbooks (unlearned first),
    # essential slot coverage, and pre-modded candidates
    if len(dedup_reg) > regular_target:
        if any(str(it.get("item_type") or "").lower() == "spellbook" for it in dedup_reg):
            unlearned_sbs = [it for it in dedup_reg if str(it.get("item_type") or "").lower() == "spellbook" and str((it.get("metadata") or {}).get("spell_id") or "") not in learned_spell_ids]
            known_sbs = [it for it in dedup_reg if str(it.get("item_type") or "").lower() == "spellbook" and str((it.get("metadata") or {}).get("spell_id") or "") in learned_spell_ids]
            others = [it for it in dedup_reg if str(it.get("item_type") or "").lower() != "spellbook"]
            dedup_reg = (unlearned_sbs + known_sbs + others)[:regular_target]
        else:
            dedup_reg = dedup_reg[:regular_target]

    # Assign default shelf="standard" and promote pre-modded showcases + featured picks
    for it in dedup_reg:
        it.setdefault("shelf", "standard")
        it.setdefault("back_room_min_rank", None)

    _ensure_premodded_showcases(dedup_reg, budget=budget, scen_key=scen_key, rng_obj=rng_obj)

    featured_target = rng_obj.randint(int(budget["featured_min"]), int(budget["featured_max"]))
    featured_count = 0
    for it in dedup_reg:
        if it.get("is_premodded_showcase") and featured_count < featured_target:
            it["shelf"] = "featured"
            featured_count += 1

    # Severe-weather Featured promotion (max 2 existing comfort items; never invent out-of-archetype stock)
    weather_kind = _detect_severe_weather_kind(weather_state)
    weather_featured_active = False
    if weather_kind:
        promoted = 0
        for it in dedup_reg:
            if promoted >= 2:
                break
            if _item_matches_weather(it, weather_kind):
                it["shelf"] = "featured"
                it["weather_promoted"] = True
                promoted += 1
        weather_featured_active = promoted > 0
        featured_count = sum(1 for it in dedup_reg if it.get("shelf") == "featured")

    for it in dedup_reg:
        if featured_count >= featured_target:
            break
        if it.get("shelf") != "featured" and str(it.get("item_type") or "").lower() != "spellbook":
            it["shelf"] = "featured"
            featured_count += 1

    # Preserve unlearned-first invariant for spellbooks across the combined shelf
    final_stock = dedup_reg + dedup_br
    spell_positions = [i for i, it in enumerate(final_stock) if str(it.get("item_type") or "").lower() == "spellbook" and it.get("shelf") != "back_room"]
    if spell_positions:
        sb_slice = [final_stock[i] for i in spell_positions]
        sb_unlearned = [it for it in sb_slice if str((it.get("metadata") or {}).get("spell_id") or "") not in learned_spell_ids]
        sb_known = [it for it in sb_slice if str((it.get("metadata") or {}).get("spell_id") or "") in learned_spell_ids]
        for pos, it in zip(spell_positions, sb_unlearned + sb_known):
            final_stock[pos] = it

    return final_stock, weather_featured_active


__all__ = [
    "VENUE_TIER_BUDGETS",
    "_build_venue_consumable_stock",
    "_is_campus_shop_location",
    "_is_disallowed_spellbook_stock",
    "build_venue_shelf_stock",
]
