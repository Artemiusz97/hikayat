"""Deterministic physical workshop upgrade engine (Layer 2).

Pure Layer-2 module: resolves venue-tier caps, merchant capabilities, special-item
eligibility, upgrade pricing (with resale-arbitrage guard), deterministic re-synthesis,
and Q4/E3 free rename sanitization. Never imports `db/`, `services/`, `api/`, or `fastapi`.
"""
from __future__ import annotations

import copy
import random
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from content.scenario_data import (
    is_anomalous_incursions_scenario,
    is_magic_enabled_scenario,
    is_nsfw_scenario,
)
from mechanics.economy.merchant.pricing_factions import (
    calculate_balanced_price,
    compute_combined_shop_multiplier,
    stamp_discounted_purchase_metadata,
)
from mechanics.items.anomalous_gear import (
    ANOMALOUS_ELEMENTS,
    get_anomalous_grade1_passive_branches,
    purify_anomalous_relic_meta,
)
from mechanics.items.envelope import extract_item_envelope, serialize_item
from mechanics.items.equipment.metadata import (
    canonicalize_enchantment_tier,
    canonicalize_quality_tier,
    normalize_dual_tier_metadata,
)
from mechanics.items.equipment.slots import normalize_slot_alias
from mechanics.items.equipment.tables import (
    E3_SIGNATURE_PASSIVES,
    ENCHANTMENT_PREMIUMS,
    ENCHANTMENT_TIERS,
    QUALITY_AFFINITY_BONUS,
    QUALITY_STAT_MULTIPLIERS,
    QUALITY_TIERS,
    get_e3_signature_passive_branches,
)
from mechanics.items.mods import (
    install_mod_on_meta,
    remove_mod_from_meta,
    scenario_supports_mod_coexistence,
    validate_mod_install,
)
from mechanics.items.naming import update_name_for_upgrade
from mechanics.items.synthesizer import (
    synthesize_equipment,
    wrap_metadata_as_item,
)
from mechanics.items.synthesizer.matrices import carry_bonus_for_quality
from mechanics.items.weapons import _sanitize_custom_weapon_name
from mechanics.magic.spells.arts import resolve_spell_system_mode
from mechanics.system.elements import (
    is_elemental_or_metaphysical,
    resolve_anomalous_element_key,
    resolve_theme_key,
)
from mechanics.items.workshop_helpers import (
    _is_bag_meta,
    _map_slot_key,
    apply_additive_anomalous_enchant,
    apply_additive_fantasy_enchant,
    apply_reattune_anomalous,
    apply_reattune_fantasy,
    apply_reforge_affix,
    apply_switch_passive,
    build_available_mods_payload,
    build_mod_slots_payload,
    build_reforge_affix_choices,
    build_upgrade_affix_choices,
    build_upgrade_preview,
    collect_conversion_mods_strip_info,
    collect_mods_strip_info,
    compute_install_mod_cost,
    compute_preview_deltas as _compute_preview_deltas,
    deterministic_seed as _deterministic_seed,
    get_mod_catalog_entry,
    lazy_migrate_legacy_dt_model,
    scenario_supports_mods,
)

WORKSHOP_ACTIONS: Tuple[str, ...] = (
    "upgrade_quality",
    "upgrade_enchantment",
    "reattune",
    "reforge_affix",
    "switch_passive",
    "cleanse_curse",
    "install_mod",
    "remove_mod",
    "rename",
)

_PHONE_MERCHANT_TYPES: frozenset[str] = frozenset({
    "online_general",
    "online_delivery",
    "school_mart",
    "online_merchant",
})

_NON_WORKSHOP_MERCHANT_TYPES: frozenset[str] = frozenset({
    "food_merchant",
    "cafe_merchant",
    "restaurant_merchant",
    "convenience_merchant",
    "potion_merchant",
    "gift_merchant",
    "nightclub_merchant",
    "student_merchant",
    "bazaar_foxfire_tea_stall",
    "bazaar_cempaka_kuih_stall",
})

_WEAPON_SLOTS: frozenset[str] = frozenset({
    "Main Weapon",
    "Off-Hand Weapon",
    "Shield",
})

_ARMOR_SLOTS: frozenset[str] = frozenset({
    "Armor",
    "Head",
    "Face",
    "Gloves",
    "Shoes",
    "Shield",
})

_CLOTHING_TAILOR_SLOTS: frozenset[str] = frozenset({
    "Outer Top",
    "Inner Top",
    "Bottom",
    "Head",
    "Face",
    "Gloves",
    "Shoes",
    "Accessory 1",
    "Accessory 2",
    "Accessory 3",
    "Accessory 4",
    "Accessory 5",
})

_UNDERGARMENT_SLOTS: frozenset[str] = frozenset({"Bra", "Underwear"})

_NON_WORKSHOP_ITEM_TYPES: frozenset[str] = frozenset({
    "potion",
    "food",
    "drink",
    "consumable",
    "spellbook",
    "gift",
    "novelty",
    "key item",
    "quest",
    "digital",
    "misc",
})

_MASTER_MERCHANT_TYPES: frozenset[str] = frozenset({
    "brand_clothes_merchant",
    "magic_merchant",
    "spellbook_merchant",
    "kitsune_spirit_merchant",
    "bunian_pusaka_merchant",
    "bazaar_empu_pusaka_stall",
    "bazaar_inari_ofuda_stall",
    "bazaar_songket_silk_stall",
    "bazaar_kagura_mask_stall",
})

_MASTER_FACTION_ARCHETYPES: frozenset[str] = frozenset({
    "public_agency",
    "private_agency_1",
    "private_agency_2",
    "monastic_order",
    "cult_faction",
    "clandestine_faction",
})

_MASTER_LOCATION_RE = re.compile(
    r"\b(?:capital|guild\s+hq|headquarters|hq|master|royal|grand|atelier|"
    r"luxury\s+boutique|shrine|temple|sanctum|containment|r&d|ordnance|"
    r"syndicate|black-bag|vault|citadel|cathedral)\b",
    flags=re.IGNORECASE,
)

_STANDARD_THEMES: Tuple[str, ...] = tuple(E3_SIGNATURE_PASSIVES.keys())
_ANOMALOUS_THEMES: Tuple[str, ...] = tuple(ANOMALOUS_ELEMENTS)

_JSON_TAG_RE = re.compile(
    r"\[(?:ITEM|GEAR|SPELLBOOK|CONSUMABLE|DIGITAL)_JSON\]\s*(?:\{.*\})?",
    flags=re.IGNORECASE | re.DOTALL,
)


def _tier_index(tier: str, ordered: Tuple[str, ...]) -> int:
    try:
        return ordered.index(tier)
    except ValueError:
        return 0


def _next_tier(cur: str, ordered: Tuple[str, ...]) -> Optional[str]:
    idx = _tier_index(cur, ordered)
    if idx + 1 < len(ordered):
        return ordered[idx + 1]
    return None


def _is_pact_bound(item: Mapping[str, Any], meta: Mapping[str, Any]) -> bool:
    if bool(item.get("is_pact_locked") or item.get("is_pact_bound")):
        return True
    if bool(meta.get("is_pact_locked") or meta.get("is_pact_bound")):
        return True
    name_low = str(item.get("name") or meta.get("name") or "").lower()
    return "[pact-bound]" in name_low


def _is_quest_locked(item: Mapping[str, Any], meta: Mapping[str, Any]) -> bool:
    return bool(item.get("is_quest_locked") or meta.get("is_quest_locked"))


def _is_folklore_relic(meta: Mapping[str, Any]) -> bool:
    if str(meta.get("codex_id") or "").strip():
        return True
    relic_prof = meta.get("relic_gear_profile")
    return isinstance(relic_prof, Mapping) and bool(relic_prof)


def _is_undergarment(item: Mapping[str, Any], meta: Mapping[str, Any], slot: str) -> bool:
    if slot in _UNDERGARMENT_SLOTS:
        return True
    it_low = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
    if it_low in ("bra", "underwear", "lingerie"):
        return True
    if bool(meta.get("full_undergarment_set")):
        return True
    traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else {}
    return str(traits.get("family") or "").strip().lower() == "undergarment"


def _is_non_workshop_item(item: Mapping[str, Any], meta: Mapping[str, Any]) -> bool:
    from mechanics.items import is_digital_item, is_key_item

    if is_key_item(dict(item)) or is_digital_item(dict(item)):
        return True
    eff = str(item.get("effect") or "").strip()
    if eff.startswith(("[SPELLBOOK_JSON]", "[CONSUMABLE_JSON]", "[DIGITAL_JSON]")):
        return True
    it_low = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
    return it_low in _NON_WORKSHOP_ITEM_TYPES


def _resolve_item_slot(item: Mapping[str, Any], meta: Mapping[str, Any], *, scenario: dict[str, Any] | str | None) -> str:
    raw_slot = str(item.get("slot") or meta.get("slot") or "").strip()
    if raw_slot in ("Main Weapon", "Off-Hand Weapon", "Shield", "Armor", "Head", "Face", "Gloves", "Shoes", "Outer Top", "Inner Top", "Bottom", "Bra", "Underwear"):
        return raw_slot
    if raw_slot.startswith("Accessory"):
        return raw_slot if raw_slot != "Accessory" else "Accessory 1"
    if raw_slot:
        canon = normalize_slot_alias(raw_slot, item=dict(item), scenario=str(scenario or "fantasy"))
        if canon:
            return canon
    it_low = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
    mapping = {
        "weapon": "Main Weapon",
        "main weapon": "Main Weapon",
        "off-hand weapon": "Off-Hand Weapon",
        "shield": "Shield",
        "armor": "Armor",
        "head": "Head",
        "headwear": "Head",
        "helmet": "Head",
        "face": "Face",
        "facewear": "Face",
        "eyewear": "Face",
        "mask": "Face",
        "gloves": "Gloves",
        "handwear": "Gloves",
        "shoes": "Shoes",
        "footwear": "Shoes",
        "outer top": "Outer Top",
        "outerwear": "Outer Top",
        "inner top": "Inner Top",
        "top": "Inner Top",
        "bottom": "Bottom",
        "clothing": "Outer Top",
        "accessory": "Accessory 1",
        "bra": "Bra",
        "underwear": "Underwear",
        "lingerie": "Bra",
    }
    return mapping.get(it_low, "")


def _effect_uses_gear_prefix(item: Mapping[str, Any]) -> bool:
    return str(item.get("effect") or "").strip().startswith("[GEAR_JSON]")


def _extract_prev_paid_and_grant(item: Mapping[str, Any], meta: Mapping[str, Any]) -> Tuple[int, bool]:
    is_grant = bool(
        item.get("shrine_sacred_grant")
        or meta.get("shrine_sacred_grant")
        or item.get("is_birthday_treat")
        or meta.get("is_birthday_treat")
        or item.get("is_birthday_gift")
        or meta.get("is_birthday_gift")
    )
    raw_paid = (
        meta.get("purchase_price_paid")
        if meta.get("purchase_price_paid") is not None
        else item.get("purchase_price_paid")
    )
    prev_paid = 0
    if raw_paid is not None:
        try:
            prev_paid = max(0, int(raw_paid))
        except (TypeError, ValueError):
            prev_paid = 0
    return prev_paid, is_grant


def _compute_discount_factor(
    *,
    discount_pct: int = 0,
    price_multiplier: float = 1.0,
    shop_ctx: Optional[Mapping[str, Any]] = None,
) -> float:
    if isinstance(shop_ctx, Mapping):
        base_mult = compute_combined_shop_multiplier(shop_ctx)
    else:
        try:
            raw_m = float(price_multiplier if price_multiplier is not None else 1.0)
        except (TypeError, ValueError):
            raw_m = 1.0
        base_mult = max(0.50, min(2.00, raw_m if raw_m > 0.0 else 1.0))
    safe_disc = max(0, min(40, int(discount_pct or 0)))
    return round(max(0.50, base_mult * (1.0 - (safe_disc / 100.0))), 4)


def _validate_and_normalize_theme(raw_theme: str | None, *, is_anom: bool, fallback: str | None = None) -> str:
    candidate = str(raw_theme if raw_theme is not None and str(raw_theme).strip() else (fallback or "")).strip()
    if is_anom:
        if not candidate:
            return "aether"
        mapped = resolve_anomalous_element_key(candidate)
        if mapped and mapped in _ANOMALOUS_THEMES:
            return mapped
        raise ValueError(f"Unsupported anomalous resonance element '{raw_theme}'.")
    if not candidate:
        return "arcane"
    mapped = resolve_theme_key(candidate)
    if mapped and mapped in _STANDARD_THEMES:
        return mapped
    raise ValueError(f"Unsupported enchantment theme '{raw_theme}'.")


def _sanitize_rename(raw_name: str | None) -> str:
    stripped = _JSON_TAG_RE.sub(" ", str(raw_name or ""))
    cleaned = _sanitize_custom_weapon_name(stripped, fallback="")
    return cleaned


def _compute_action_raw_cost(
    action: str,
    item: Mapping[str, Any],
    meta: Mapping[str, Any],
    *,
    scenario: dict[str, Any] | str | None,
    target_q: str | None = None,
    target_e: str | None = None,
    is_monastic_free_cleanse: bool = False,
) -> int:
    scen_key = str(scenario if isinstance(scenario, str) else ((scenario or {}).get("key") or (scenario or {}).get("scenario") or "fantasy"))
    item_type = str(item.get("item_type") or meta.get("item_type") or "Item")
    name = str(item.get("name") or meta.get("name") or "Item")
    cur_q = canonicalize_quality_tier(meta.get("quality_tier"))
    cur_e = canonicalize_enchantment_tier(meta.get("enchantment_tier"))

    if action == "rename":
        return 0
    if action == "upgrade_quality" and target_q:
        cur_p = calculate_balanced_price(item_type, name, scen_key=scen_key, quality_tier=cur_q, enchantment_tier=cur_e, metadata=dict(meta))
        tgt_p = calculate_balanced_price(item_type, name, scen_key=scen_key, quality_tier=target_q, enchantment_tier=cur_e, metadata=dict(meta))
        return max(10, int(round((tgt_p - cur_p) * 1.15)))
    if action == "upgrade_enchantment" and target_e:
        cur_p = calculate_balanced_price(item_type, name, scen_key=scen_key, quality_tier=cur_q, enchantment_tier=cur_e, metadata=dict(meta))
        tgt_p = calculate_balanced_price(item_type, name, scen_key=scen_key, quality_tier=cur_q, enchantment_tier=target_e, metadata=dict(meta))
        return max(10, int(round((tgt_p - cur_p) * 1.15)))
    if action == "reattune":
        return max(25, int(round(int(ENCHANTMENT_PREMIUMS.get(cur_e, 0)) * 0.40)))
    if action == "reforge_affix":
        return max(20, int(float(ENCHANTMENT_PREMIUMS.get(cur_e, 0)) * 0.25 + 0.5))
    if action == "switch_passive":
        return max(30, int(float(ENCHANTMENT_PREMIUMS.get("mythic", 1350)) * 0.15 + 0.5))
    if action == "cleanse_curse":
        if is_monastic_free_cleanse:
            return 0
        return max(40, int(round(int(ENCHANTMENT_PREMIUMS.get(cur_e, 0)) * 0.50)))
    return 0


def _scale_meta_for_quality_upgrade(
    prev_meta: Mapping[str, Any],
    *,
    new_q: str,
    scenario: dict[str, Any] | str | None,
) -> Dict[str, Any]:
    """Scale craftsmanship stats cleanly without disturbing enchantment, mods, element, relic spell, or curse."""
    new_meta = copy.deepcopy(dict(prev_meta))
    lazy_migrate_legacy_dt_model(new_meta)
    old_q = canonicalize_quality_tier(prev_meta.get("quality_tier"))
    old_e = canonicalize_enchantment_tier(prev_meta.get("enchantment_tier"))
    old_mult = QUALITY_STAT_MULTIPLIERS.get(old_q, 1.00)
    new_mult = QUALITY_STAT_MULTIPLIERS.get(new_q, 1.00)
    q_ratio = new_mult / old_mult if old_mult > 0 else 1.0

    new_meta["quality_tier"] = new_q
    new_meta["enchantment_tier"] = old_e

    dmg_model = str(new_meta.get("damage_model") or (new_meta.get("traits") or {}).get("damage_model") or "")
    item_type_low = str(new_meta.get("item_type") or "").strip().lower()
    if item_type_low == "weapon":
        if dmg_model == "catalyst":
            old_m = float(new_meta.get("magic_weapon_mult") or new_meta.get("multiplier") or 1.05)
            scaled_m = round(old_m * q_ratio, 2)
            new_meta["magic_weapon_mult"] = scaled_m
            new_meta["multiplier"] = scaled_m
            if isinstance(new_meta.get("attack_profiles"), dict):
                for prof in new_meta["attack_profiles"].values():
                    if isinstance(prof, dict):
                        prof["multiplier"] = scaled_m
            if new_meta.get("mp_discount") is not None:
                if old_e == "mythic" or new_q == "masterwork":
                    new_meta["mp_discount"] = 2
                elif old_e == "major" or new_q == "fine":
                    new_meta["mp_discount"] = 1
                else:
                    new_meta["mp_discount"] = 0
        elif dmg_model in ("projectile_flat", "draw_hybrid"):
            if new_meta.get("projectile_damage") is not None:
                new_meta["projectile_damage"] = max(1, int(round(float(new_meta["projectile_damage"]) * q_ratio)))
            if isinstance(new_meta.get("attack_profiles"), dict):
                for prof in new_meta["attack_profiles"].values():
                    if isinstance(prof, dict) and prof.get("damage_model") == "melee_mult" and prof.get("multiplier") is not None:
                        prof["multiplier"] = round(float(prof["multiplier"]) * q_ratio, 2)
        elif dmg_model != "narrative":
            if new_meta.get("multiplier") is not None:
                new_meta["multiplier"] = round(float(new_meta["multiplier"]) * q_ratio, 2)
            if isinstance(new_meta.get("attack_profiles"), dict):
                for prof in new_meta["attack_profiles"].values():
                    if isinstance(prof, dict) and prof.get("multiplier") is not None:
                        prof["multiplier"] = round(float(prof["multiplier"]) * q_ratio, 2)
    else:
        raw_base_dt = int(new_meta.get("base_dt", 0) or 0)
        if raw_base_dt > 0:
            scaled_dt = max(1, int(round(raw_base_dt * q_ratio)))
            new_meta["base_dt"] = scaled_dt
            if "dt_contribution" in new_meta:
                new_meta["dt_contribution"] = scaled_dt
            if isinstance(new_meta.get("stat_modifiers"), dict) and "base_dt" in new_meta["stat_modifiers"]:
                new_meta["stat_modifiers"]["base_dt"] = scaled_dt
        raw_base_magic_dt = int(new_meta.get("base_magic_dt", 0) or 0)
        if raw_base_magic_dt > 0:
            new_meta["base_magic_dt"] = max(1, int(round(raw_base_magic_dt * q_ratio)))
        if isinstance(new_meta.get("type_dt"), dict) and new_meta["type_dt"]:
            new_meta["type_dt"] = {
                k: int(v) if is_elemental_or_metaphysical(k) else int(round(float(v) * q_ratio))
                for k, v in new_meta["type_dt"].items()
                if isinstance(v, (int, float)) and not isinstance(v, bool)
            }
        old_block = int(new_meta.get("block_chance", 0) or 0)
        if old_block > 0:
            old_q_blk = 10 if old_q == "masterwork" else (5 if old_q == "fine" else 0)
            new_q_blk = 10 if new_q == "masterwork" else (5 if new_q == "fine" else 0)
            new_meta["block_chance"] = max(5, old_block + (new_q_blk - old_q_blk))

    # Clothing / accessory / bag / undergarment craftsmanship adjustments
    old_aff = QUALITY_AFFINITY_BONUS.get(old_q, 0)
    new_aff = QUALITY_AFFINITY_BONUS.get(new_q, 0)
    aff_delta = new_aff - old_aff
    soc_prof = new_meta.get("social_profile")
    if isinstance(soc_prof, dict):
        if soc_prof.get("visibility") != "overt_heavy":
            cur_imp = int(soc_prof.get("impression_bonus", 0) or 0)
            soc_prof["impression_bonus"] = max(0, cur_imp + aff_delta)
    if "social_affinity_bonus" in new_meta:
        new_meta["social_affinity_bonus"] = new_aff

    if item_type_low == "clothing":
        old_q_eva = 2 if old_q == "masterwork" else (1 if old_q == "fine" else 0)
        new_q_eva = 2 if new_q == "masterwork" else (1 if new_q == "fine" else 0)
        eva_delta = new_q_eva - old_q_eva
        if eva_delta:
            s_mods = new_meta.setdefault("stat_modifiers", {})
            soc_mods = new_meta.setdefault("social_modifiers", {})
            s_mods["eva"] = int(s_mods.get("eva", 0) or 0) + eva_delta
            soc_mods["eva"] = int(soc_mods.get("eva", 0) or 0) + eva_delta

    u_tags = list(new_meta.get("utility_tags") or [])
    if _is_bag_meta(new_meta) and any(str(t).startswith("carry_bonus:") for t in u_tags):
        new_cb = carry_bonus_for_quality(new_q)
        new_meta["utility_tags"] = [
            f"carry_bonus:{new_cb}" if str(t).startswith("carry_bonus:") else t
            for t in u_tags
        ]

    name_in = dict(prev_meta)
    name_in["quality_tier"] = old_q
    name_in["enchantment_tier"] = old_e
    new_name, new_parts = update_name_for_upgrade(name_in, old_q, new_q, old_e, old_e, scenario)
    new_meta["name"] = new_name
    new_meta["name_parts"] = new_parts
    return normalize_dual_tier_metadata(new_meta, scenario=scenario)


def _resynthesize_for_enchant_change(
    prev_meta: Mapping[str, Any],
    *,
    item_id: Any,
    slot: str,
    new_e: str,
    chosen_theme: str,
    scenario: dict[str, Any] | str | None,
) -> Dict[str, Any]:
    """Deterministically re-synthesize gear for Enchant or Re-Attune with force_cursed=False."""
    old_q = canonicalize_quality_tier(prev_meta.get("quality_tier"))
    old_e = canonicalize_enchantment_tier(prev_meta.get("enchantment_tier"))
    arch = str(prev_meta.get("archetype") or "").strip().lower() or None
    prev_parts = dict(prev_meta.get("name_parts") or {}) if isinstance(prev_meta.get("name_parts"), Mapping) else {}
    seed = _deterministic_seed(item_id, arch, slot, old_q, new_e, chosen_theme, scenario)
    rng_obj = random.Random(seed)
    comp_dict = copy.deepcopy(dict(prev_meta.get("components") or {})) if isinstance(prev_meta.get("components"), Mapping) else {}
    locked = bool(prev_meta.get("custom_name_locked"))

    synth_meta = synthesize_equipment(
        slot,
        scenario=scenario,
        quality_tier=old_q,
        enchantment_tier=new_e,
        archetype=arch,
        name=str(prev_meta.get("name") or "") if locked else None,
        enchantment_theme=chosen_theme,
        custom_name_locked=locked,
        components=comp_dict,
        force_cursed=False,
        is_nsfw=is_nsfw_scenario(scenario),
        rng=rng_obj,
        description=str(prev_meta.get("description") or ""),
    )
    if synth_meta is None:
        raise ValueError("This item cannot be enchanted in the current scenario.")

    # Hard paid-workshop safety invariant: never roll or retain a curse from enchanting
    synth_meta["is_cursed_relic"] = False
    synth_meta.pop("cursed_drawback", None)
    synth_meta.pop("anomalous_curse", None)

    # Preserve academic / campus / utility / garment / relic metadata verbatim
    prev_soc = prev_meta.get("social_profile") if isinstance(prev_meta.get("social_profile"), Mapping) else {}
    prev_traits = prev_meta.get("traits") if isinstance(prev_meta.get("traits"), Mapping) else {}
    if prev_soc.get("style"):
        synth_meta.setdefault("social_profile", {})["style"] = prev_soc["style"]
    if prev_traits.get("style"):
        synth_meta.setdefault("traits", {})["style"] = prev_traits["style"]

    merged_u_tags: List[str] = []
    for tag in [*(prev_meta.get("utility_tags") or []), *(synth_meta.get("utility_tags") or [])]:
        t_str = str(tag).strip()
        if not t_str:
            continue
        if t_str.startswith("carry_bonus:"):
            t_str = f"carry_bonus:{carry_bonus_for_quality(old_q)}"
        if t_str not in merged_u_tags:
            merged_u_tags.append(t_str)
    synth_meta["utility_tags"] = merged_u_tags

    if prev_meta.get("social_flags"):
        s_flags = list(synth_meta.get("social_flags") or [])
        for fl in prev_meta["social_flags"]:
            if fl not in s_flags:
                s_flags.append(fl)
        synth_meta["social_flags"] = s_flags

    if prev_meta.get("full_body"):
        synth_meta["full_body"] = True
    if prev_meta.get("full_undergarment_set"):
        synth_meta["full_undergarment_set"] = True

    is_bag_family = (
        str(prev_traits.get("family") or "").strip().lower() == "bag"
        or str((synth_meta.get("traits") or {}).get("family") or "").strip().lower() == "bag"
    )
    if is_bag_family:
        synth_meta.setdefault("traits", {})["family"] = "bag"
    if is_bag_family or slot in ("Outer Top", "Inner Top", "Bottom", "Accessory 1", "Accessory 2", "Accessory 3", "Accessory 4", "Accessory 5"):
        synth_meta["base_dt"] = 0
        if "dt" in synth_meta:
            synth_meta["dt"] = 0
        if is_bag_family or "dt_contribution" in synth_meta:
            synth_meta["dt_contribution"] = 0
        synth_meta["type_dt"] = {}
        if is_bag_family:
            synth_meta["block_chance"] = 0

    if not locked and prev_parts:
        name_seed = dict(synth_meta)
        kept_parts = dict(synth_meta.get("name_parts") or {})
        for pk in ("pattern", "maker"):
            if prev_parts.get(pk):
                kept_parts[pk] = prev_parts[pk]
        name_seed["name_parts"] = kept_parts
        name_seed["enchantment_theme"] = synth_meta.get("enchantment_theme") or chosen_theme
        name_seed["element"] = synth_meta.get("element") or chosen_theme
        new_name, new_parts = update_name_for_upgrade(name_seed, old_q, old_q, old_e, new_e, scenario)
        synth_meta["name"] = new_name
        synth_meta["name_parts"] = new_parts

    return normalize_dual_tier_metadata(synth_meta, scenario=scenario)


def _cleanse_curse_in_place(prev_meta: Mapping[str, Any], *, scenario: dict[str, Any] | str | None) -> Dict[str, Any]:
    """Remove curses, restore opposite-element penalties, and purify Anomalous relics (1.5x -> 1.15x)."""
    new_meta = purify_anomalous_relic_meta(dict(prev_meta))
    return normalize_dual_tier_metadata(new_meta, scenario=scenario)


def resolve_workshop_profile(
    merchant_type: str | None,
    scenario: dict[str, Any] | str | None,
    *,
    location: str = "",
    is_phone_shop: bool = False,
    shop_faction_archetype: str | None = None,
    is_faction_quartermaster: bool = False,
    is_monastic_free_shop: bool = False,
    is_nsfw: Optional[bool] = None,
    merchant_types: Sequence[str] | None = None,
    commerce_tier: str | None = None,
) -> Dict[str, Any]:
    """Resolve physical workshop capabilities and venue-tier caps for a merchant venue."""
    mtypes: list[str] = []
    for raw_mt in (list(merchant_types or ()) + ([merchant_type] if merchant_type else [])):
        cleaned = str(raw_mt or "").strip().lower()
        if cleaned and cleaned not in mtypes:
            mtypes.append(cleaned)
    if not mtypes:
        mtypes = [""]

    loc_str = str(location or "").strip()
    fac_arch = str(shop_faction_archetype or "").strip().lower()
    magic_enabled = is_magic_enabled_scenario(scenario)
    is_anom = is_anomalous_incursions_scenario(scenario)
    eff_nsfw = bool(is_nsfw_scenario(scenario)) if is_nsfw is None else bool(is_nsfw)

    non_empty_mtypes = [mt for mt in mtypes if mt]
    if is_phone_shop or (non_empty_mtypes and all(mt in _PHONE_MERCHANT_TYPES for mt in non_empty_mtypes)):
        return {
            "workshop_enabled": False,
            "venue_tier": "none",
            "is_master_venue": False,
            "magic_enabled": magic_enabled,
            "is_anomalous": is_anom,
            "max_quality": None,
            "max_enchantment": "none",
            "capabilities": {
                "quality_slots": [],
                "enchant_enabled": False,
                "reattune_enabled": False,
                "cleanse_curse_enabled": False,
                "mods_enabled": False,
                "tailor_undergarments": False,
                "rename_enabled": False,
                "spellcraft_enabled": False,
            },
            "available_themes": [],
            "shop_faction_archetype": fac_arch or None,
            "is_monastic_free_shop": False,
        }

    tier_override = str(commerce_tier or "").strip().lower()
    if tier_override in ("local", "town", "street"):
        is_master_venue = False
    elif tier_override == "master":
        is_master_venue = True
    else:
        is_master_venue = bool(
            any(mt in _MASTER_MERCHANT_TYPES for mt in mtypes)
            or is_faction_quartermaster
            or fac_arch in _MASTER_FACTION_ARCHETYPES
            or _MASTER_LOCATION_RE.search(loc_str)
        )

    scen_has_mods = scenario_supports_mods(scenario)
    spell_mode = resolve_spell_system_mode(scenario)
    is_faction_venue = bool(is_faction_quartermaster or fac_arch in _MASTER_FACTION_ARCHETYPES)

    quality_slots: set[str] = set()
    enchant_enabled = False
    mods_enabled = False
    spellcraft_enabled = False

    for mt in mtypes:
        arch_slots: set[str] = set()
        arch_enchant = False

        if mt in ("weapon_merchant", "bazaar_empu_pusaka_stall", "bunian_pusaka_merchant"):
            arch_slots.update(_WEAPON_SLOTS)
        elif mt in ("armor_merchant", "ranger_station_outfitter"):
            arch_slots.update(_ARMOR_SLOTS)
        elif mt in ("clothes_merchant", "accessories_merchant", "bazaar_songket_silk_stall", "bazaar_kagura_mask_stall"):
            arch_slots.update(_CLOTHING_TAILOR_SLOTS)
        elif mt == "brand_clothes_merchant":
            arch_slots.update(_CLOTHING_TAILOR_SLOTS)
            if eff_nsfw:
                arch_slots.update(_UNDERGARMENT_SLOTS)
        elif mt == "adult_store_merchant":
            if eff_nsfw:
                arch_slots.update(_UNDERGARMENT_SLOTS | {"Outer Top", "Inner Top", "Bottom"})
        elif mt in ("magic_merchant", "spellbook_merchant", "kitsune_spirit_merchant", "bazaar_inari_ofuda_stall", "bazaar_ghoul_curio_stall", "crossroads_bazaar_merchant"):
            arch_enchant = magic_enabled
        elif mt in ("general_merchant", "night_market_merchant", "festival_stall", "club_merchant"):
            arch_slots.update(_WEAPON_SLOTS | _ARMOR_SLOTS | _CLOTHING_TAILOR_SLOTS)
            arch_enchant = magic_enabled
        elif mt not in _NON_WORKSHOP_MERCHANT_TYPES and is_faction_venue:
            arch_slots.update(_WEAPON_SLOTS | _ARMOR_SLOTS | _CLOTHING_TAILOR_SLOTS)
            arch_enchant = magic_enabled

        if is_faction_venue and mt not in _NON_WORKSHOP_MERCHANT_TYPES:
            arch_slots.update(_WEAPON_SLOTS | _ARMOR_SLOTS | _CLOTHING_TAILOR_SLOTS)
            arch_enchant = magic_enabled

        if not magic_enabled:
            arch_enchant = False

        quality_slots.update(arch_slots)
        enchant_enabled = enchant_enabled or arch_enchant
        arch_workshop = bool(arch_slots or arch_enchant)
        if scen_has_mods and arch_workshop and mt != "adult_store_merchant":
            mods_enabled = True
        is_master_faction_arch = bool(is_faction_venue and mt not in _NON_WORKSHOP_MERCHANT_TYPES)
        if spell_mode == "arcane" and (
            mt in ("magic_merchant", "spellbook_merchant", "general_merchant")
            or is_master_faction_arch
        ):
            spellcraft_enabled = True

    max_quality = ("masterwork" if is_master_venue else "fine") if quality_slots else None
    max_enchantment = ("mythic" if is_master_venue else "major") if enchant_enabled else "none"
    workshop_enabled = bool(quality_slots or enchant_enabled)

    return {
        "workshop_enabled": workshop_enabled,
        "venue_tier": "master" if is_master_venue else "street",
        "is_master_venue": is_master_venue,
        "magic_enabled": magic_enabled,
        "is_anomalous": is_anom,
        "max_quality": max_quality,
        "max_enchantment": max_enchantment,
        "capabilities": {
            "quality_slots": sorted(quality_slots),
            "enchant_enabled": bool(enchant_enabled),
            "reattune_enabled": bool(enchant_enabled),
            "cleanse_curse_enabled": bool(enchant_enabled),
            "mods_enabled": bool(mods_enabled),
            "tailor_undergarments": bool(_UNDERGARMENT_SLOTS.issubset(quality_slots)),
            "rename_enabled": bool(workshop_enabled),
            "spellcraft_enabled": bool(spellcraft_enabled),
        },
        "available_themes": list(_ANOMALOUS_THEMES if is_anom else _STANDARD_THEMES) if enchant_enabled else [],
        "shop_faction_archetype": fac_arch or None,
        "is_monastic_free_shop": bool(is_monastic_free_shop),
    }


def _empty_preview() -> Dict[str, Any]:
    return build_upgrade_preview({}, {})


def _evaluate_item_actions(
    item: Mapping[str, Any],
    meta: Mapping[str, Any],
    workshop_profile: Mapping[str, Any],
    *,
    scenario: dict[str, Any] | str | None,
    discount_pct: int,
    price_multiplier: float,
    shop_ctx: Optional[Mapping[str, Any]],
    shrine_free_remaining: int,
    preview_theme: str | None = None,
    preview_item_id: int | None = None,
    preview_affix_key: str | None = None,
) -> Dict[str, Any]:
    slot = _resolve_item_slot(item, meta, scenario=scenario)
    slot_key, _, sig_role = _map_slot_key(slot, meta)
    caps = workshop_profile.get("capabilities") or {}
    quality_slots = set(caps.get("quality_slots") or ())
    max_q = workshop_profile.get("max_quality")
    max_e = str(workshop_profile.get("max_enchantment") or "none")
    magic_enabled = bool(workshop_profile.get("magic_enabled"))
    enchant_enabled = bool(caps.get("enchant_enabled")) and magic_enabled
    mods_enabled = bool(caps.get("mods_enabled"))
    is_master = bool(workshop_profile.get("is_master_venue"))
    is_anom = bool(workshop_profile.get("is_anomalous") or is_anomalous_incursions_scenario(scenario))
    venue_tier = str(workshop_profile.get("venue_tier") or "street")
    is_monastic_free = bool(workshop_profile.get("is_monastic_free_shop")) and int(shrine_free_remaining or 0) > 0

    cur_q = canonicalize_quality_tier(meta.get("quality_tier"))
    cur_e = canonicalize_enchantment_tier(meta.get("enchantment_tier")) if magic_enabled else "none"
    pact_bound = _is_pact_bound(item, meta)
    quest_locked = _is_quest_locked(item, meta)
    is_relic = _is_folklore_relic(meta)
    is_ug = _is_undergarment(item, meta, slot)
    is_cursed = bool(meta.get("is_cursed_relic") or meta.get("cursed_drawback") or meta.get("anomalous_curse"))
    can_rename = bool(cur_q == "masterwork" or cur_e == "mythic")

    item_matches_preview = preview_item_id is None or str(item.get("id") or "") == str(preview_item_id)
    item_preview_theme = preview_theme if item_matches_preview else None
    item_preview_affix = preview_affix_key if item_matches_preview else None

    disc_factor = _compute_discount_factor(
        discount_pct=discount_pct,
        price_multiplier=price_multiplier,
        shop_ctx=shop_ctx,
    )
    mod_slots = build_mod_slots_payload(meta, scenario)
    available_mods = build_available_mods_payload(
        meta,
        scenario,
        venue_tier=venue_tier,
        disc_factor=disc_factor,
        mods_enabled=mods_enabled and not (pact_bound or quest_locked),
    )

    def _finalize_cost(raw_c: int, *, free_ok: bool = False) -> int:
        if free_ok and raw_c == 0:
            return 0
        return max(1, int(round(raw_c * disc_factor))) if raw_c > 0 else 0

    def _apply_mod_refund_clamp(
        base_fee: int,
        mods_to_strip: List[Dict[str, Any]],
        mod_refund_credit: int,
        warnings_list: List[str],
    ) -> int:
        if not mods_to_strip:
            return base_fee
        if "mods_will_be_stripped" not in warnings_list:
            warnings_list.append("mods_will_be_stripped")
        net_fee = base_fee - mod_refund_credit
        if net_fee < 0:
            if "mod_refund_exceeds_fee" not in warnings_list:
                warnings_list.append("mod_refund_exceeds_fee")
            return 0
        return net_fee

    locked_reasons: List[str] = []
    if not workshop_profile.get("workshop_enabled"):
        locked_reasons.append("Workshop services are unavailable at this venue.")
    if pact_bound:
        locked_reasons.append("Pact-bound items cannot be modified at a workshop.")
    if quest_locked:
        locked_reasons.append("Quest-locked items cannot be modified at a workshop.")

    actions: Dict[str, Dict[str, Any]] = {}
    hard_block = locked_reasons[0] if locked_reasons else ""
    item_id = item.get("id") or meta.get("name")
    affix_choices: List[Dict[str, Any]] = []
    reforge_choices_by_affix: Dict[str, List[Dict[str, Any]]] = {}
    passive_choices: List[Dict[str, Any]] = []
    passive_choices_by_theme: Dict[str, List[Dict[str, Any]]] = {}

    # 1. upgrade_quality
    next_q = _next_tier(cur_q, QUALITY_TIERS)
    if hard_block:
        actions["upgrade_quality"] = {"available": False, "reason": hard_block, "cost": None, "raw_cost": None, "gold_delta": 0, "target_quality_tier": next_q, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not slot or slot not in quality_slots:
        actions["upgrade_quality"] = {"available": False, "reason": "This venue cannot craft or tailor this item slot.", "cost": None, "raw_cost": None, "gold_delta": 0, "target_quality_tier": next_q, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not next_q:
        actions["upgrade_quality"] = {"available": False, "reason": "Item is already at Masterwork quality.", "cost": None, "raw_cost": None, "gold_delta": 0, "target_quality_tier": None, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not max_q or _tier_index(next_q, QUALITY_TIERS) > _tier_index(str(max_q), QUALITY_TIERS):
        actions["upgrade_quality"] = {"available": False, "reason": f"This venue's craftsmanship cap is {max_q}.", "cost": None, "raw_cost": None, "gold_delta": 0, "target_quality_tier": next_q, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    else:
        raw_q = _compute_action_raw_cost("upgrade_quality", item, meta, scenario=scenario, target_q=next_q)
        final_q = _finalize_cost(raw_q)
        preview_q = _scale_meta_for_quality_upgrade(meta, new_q=next_q, scenario=scenario)
        q_preview = build_upgrade_preview(meta, preview_q)
        actions["upgrade_quality"] = {
            "available": True,
            "reason": "",
            "cost": final_q,
            "raw_cost": raw_q,
            "gold_delta": -final_q,
            "target_quality_tier": next_q,
            "preview_deltas": q_preview["stat_deltas"],
            "upgrade_preview": q_preview,
        }

    # 2. upgrade_enchantment
    next_e = _next_tier(cur_e, ENCHANTMENT_TIERS)
    existing_item_theme = str((meta.get("element") if is_anom else meta.get("enchantment_theme")) or "").strip()
    eff_preview_theme = _validate_and_normalize_theme(
        None if (cur_e != "none" and existing_item_theme) else item_preview_theme,
        is_anom=is_anom,
        fallback=existing_item_theme,
    )
    if hard_block:
        actions["upgrade_enchantment"] = {"available": False, "reason": hard_block, "cost": None, "raw_cost": None, "gold_delta": 0, "target_enchantment_tier": next_e, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not magic_enabled:
        actions["upgrade_enchantment"] = {"available": False, "reason": "Magical enhancements are disabled in this scenario.", "cost": None, "raw_cost": None, "gold_delta": 0, "target_enchantment_tier": None, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not enchant_enabled:
        actions["upgrade_enchantment"] = {"available": False, "reason": "This venue does not offer enchantment services.", "cost": None, "raw_cost": None, "gold_delta": 0, "target_enchantment_tier": next_e, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif is_ug:
        actions["upgrade_enchantment"] = {"available": False, "reason": "Undergarments cannot be enchanted.", "cost": None, "raw_cost": None, "gold_delta": 0, "target_enchantment_tier": None, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif is_relic:
        actions["upgrade_enchantment"] = {"available": False, "reason": "Canonical Folklore relics have locked enchantment tiers.", "cost": None, "raw_cost": None, "gold_delta": 0, "target_enchantment_tier": None, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not next_e:
        actions["upgrade_enchantment"] = {"available": False, "reason": "Item is already at Mythic enhancement.", "cost": None, "raw_cost": None, "gold_delta": 0, "target_enchantment_tier": None, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif _tier_index(next_e, ENCHANTMENT_TIERS) > _tier_index(max_e, ENCHANTMENT_TIERS):
        actions["upgrade_enchantment"] = {"available": False, "reason": f"This venue's enhancement cap is {max_e}.", "cost": None, "raw_cost": None, "gold_delta": 0, "target_enchantment_tier": next_e, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    else:
        raw_e = _compute_action_raw_cost("upgrade_enchantment", item, meta, scenario=scenario, target_e=next_e)
        base_final_e = _finalize_cost(raw_e)
        affix_choices = build_upgrade_affix_choices(
            meta,
            item_id=item_id,
            slot=slot,
            new_e=next_e,
            chosen_theme=eff_preview_theme,
            scenario=scenario,
            is_anom=is_anom,
        )
        selected_choice: Optional[Dict[str, Any]] = None
        if item_preview_affix and affix_choices:
            req_low = str(item_preview_affix).strip().lower()
            selected_choice = next(
                (c for c in affix_choices if str(c.get("key") or "").strip().lower() == req_low),
                affix_choices[0],
            )
        elif affix_choices:
            selected_choice = affix_choices[0]

        introduces_conv = bool(
            slot_key == "weapon"
            and (is_anom or (selected_choice and str(selected_choice.get("key") or "").endswith("_convert")))
        )
        if not scenario_supports_mod_coexistence(scenario):
            mods_to_strip, mod_refund_credit = collect_mods_strip_info(meta) if cur_e == "none" else ([], 0)
        elif introduces_conv:
            mods_to_strip, mod_refund_credit = collect_conversion_mods_strip_info(meta)
        else:
            mods_to_strip, mod_refund_credit = ([], 0)

        warnings: List[str] = []
        final_e = _apply_mod_refund_clamp(base_final_e, mods_to_strip, mod_refund_credit, warnings)

        selected_key = str(selected_choice["key"]) if selected_choice else None
        added_aff: List[Dict[str, Any]] = []
        if is_anom:
            preview_e = apply_additive_anomalous_enchant(
                meta,
                item_id=item_id,
                slot=slot,
                new_e=next_e,
                chosen_elem=eff_preview_theme,
                scenario=scenario,
                affix_choice_key=selected_key,
            )
        else:
            preview_e, added_aff = apply_additive_fantasy_enchant(
                meta,
                item_id=item_id,
                slot=slot,
                new_e=next_e,
                chosen_theme=eff_preview_theme,
                scenario=scenario,
                affix_choice_key=selected_key,
            )
        e_preview = build_upgrade_preview(
            meta,
            preview_e,
            added_affixes=added_aff,
            warnings=warnings,
            mods_to_strip=mods_to_strip,
            mod_refund_credit=mod_refund_credit,
        )
        actions["upgrade_enchantment"] = {
            "available": True,
            "reason": "",
            "cost": final_e,
            "raw_cost": raw_e,
            "gold_delta": -final_e,
            "target_enchantment_tier": next_e,
            "mods_to_strip": e_preview["mods_to_strip"],
            "mod_refund_credit": mod_refund_credit,
            "warnings": warnings,
            "preview_deltas": e_preview["stat_deltas"],
            "upgrade_preview": e_preview,
        }

    # 3. reattune
    if hard_block:
        actions["reattune"] = {"available": False, "reason": hard_block, "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not magic_enabled:
        actions["reattune"] = {"available": False, "reason": "Re-attunement is disabled in this scenario.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not enchant_enabled:
        actions["reattune"] = {"available": False, "reason": "This venue does not offer re-attunement.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif is_ug:
        actions["reattune"] = {"available": False, "reason": "Undergarments cannot be attuned.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif is_relic:
        actions["reattune"] = {"available": False, "reason": "Canonical Folklore relics cannot be re-attuned.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif cur_e == "none":
        actions["reattune"] = {"available": False, "reason": "Enchant this item before re-attuning it.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    else:
        raw_r = _compute_action_raw_cost("reattune", item, meta, scenario=scenario)
        base_final_r = _finalize_cost(raw_r)
        r_warnings: List[str] = []
        removed_aff: List[Dict[str, Any]] = []
        added_r: List[Dict[str, Any]] = []
        r_mods_strip: List[Dict[str, Any]] = []
        r_mod_credit = 0
        preview_re_meta: Mapping[str, Any] = meta
        if not is_anom and not (isinstance(meta.get("enchantment_affixes"), list) and len(meta["enchantment_affixes"]) > 0):
            r_warnings.append("legacy_affixes_will_reroll")
        elif not is_anom:
            removed_aff = [copy.deepcopy(dict(a)) for a in meta.get("enchantment_affixes") or [] if isinstance(a, Mapping)]
        if item_preview_theme:
            re_theme = _validate_and_normalize_theme(item_preview_theme, is_anom=is_anom, fallback="")
            if is_anom:
                preview_re_meta = apply_reattune_anomalous(
                    meta, item_id=item_id, slot=slot, chosen_elem=re_theme, scenario=scenario,
                )
                if slot_key == "weapon" and (meta.get("components") or {}).get("mods"):
                    r_mods_strip, r_mod_credit = collect_conversion_mods_strip_info(meta)
            else:
                preview_re_meta, added_r, removed_aff, r_warnings = apply_reattune_fantasy(
                    meta,
                    item_id=item_id,
                    slot=slot,
                    chosen_theme=re_theme,
                    scenario=scenario,
                    resynthesize_fn=_resynthesize_for_enchant_change,
                )
                if "mods_will_be_stripped" in r_warnings:
                    r_mods_strip, r_mod_credit = collect_conversion_mods_strip_info(meta)

        final_r = _apply_mod_refund_clamp(base_final_r, r_mods_strip, r_mod_credit, r_warnings)
        r_preview = build_upgrade_preview(
            meta,
            preview_re_meta,
            added_affixes=added_r,
            removed_affixes=removed_aff,
            warnings=r_warnings,
            mods_to_strip=r_mods_strip,
            mod_refund_credit=r_mod_credit,
        )
        actions["reattune"] = {
            "available": True,
            "reason": "",
            "cost": final_r,
            "raw_cost": raw_r,
            "gold_delta": -final_r,
            "mods_to_strip": r_preview["mods_to_strip"],
            "mod_refund_credit": r_mod_credit,
            "warnings": r_warnings,
            "preview_deltas": r_preview["stat_deltas"],
            "upgrade_preview": r_preview,
        }

    # 4. reforge_affix
    has_explicit_affixes = isinstance(meta.get("enchantment_affixes"), list) and len(meta["enchantment_affixes"]) > 0
    has_anom_passives = isinstance(meta.get("anomalous_passives"), list) and len(meta["anomalous_passives"]) > 0
    if hard_block:
        actions["reforge_affix"] = {"available": False, "reason": hard_block, "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not magic_enabled:
        actions["reforge_affix"] = {"available": False, "reason": "Affix reforging is disabled in this scenario.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not enchant_enabled:
        actions["reforge_affix"] = {"available": False, "reason": "This venue does not offer affix reforging.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif is_ug:
        actions["reforge_affix"] = {"available": False, "reason": "Undergarments cannot be enchanted.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif is_relic:
        actions["reforge_affix"] = {"available": False, "reason": "Canonical Folklore relics cannot be reforged.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif cur_e == "none":
        actions["reforge_affix"] = {"available": False, "reason": "Enchant this item before reforging an affix.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif is_anom and slot_key == "weapon":
        actions["reforge_affix"] = {"available": False, "reason": "Anomalous weapons cannot reforge affixes; use Re-Attune or Switch Passive.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif is_anom and (slot_key == "accessory" or not has_anom_passives):
        actions["reforge_affix"] = {"available": False, "reason": "This Anomalous item has no reforgable passives.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not is_anom and not has_explicit_affixes:
        actions["reforge_affix"] = {"available": False, "reason": "Re-attune this legacy item once to migrate its affixes for reforging", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    else:
        raw_rf = _compute_action_raw_cost("reforge_affix", item, meta, scenario=scenario)
        base_final_rf = _finalize_cost(raw_rf)
        if is_anom:
            for p_entry in meta.get("anomalous_passives") or []:
                if not isinstance(p_entry, Mapping):
                    continue
                p_key = (
                    f"combat_buff:{str(p_entry.get('stat_target') or 'ACC').strip().upper()}"
                    if p_entry.get("category") == "combat_buff"
                    else str(p_entry.get("category") or "")
                )
                if p_key:
                    reforge_choices_by_affix[p_key] = build_reforge_affix_choices(
                        meta,
                        item_id=item_id,
                        slot=slot,
                        replace_affix_key=p_key,
                        scenario=scenario,
                        is_anom=True,
                    )
        else:
            for a_entry in meta.get("enchantment_affixes") or []:
                if not isinstance(a_entry, Mapping) or not a_entry.get("key"):
                    continue
                a_key = str(a_entry["key"]).strip().lower()
                reforge_choices_by_affix[a_key] = build_reforge_affix_choices(
                    meta,
                    item_id=item_id,
                    slot=slot,
                    replace_affix_key=a_key,
                    scenario=scenario,
                    is_anom=False,
                )

        rf_warnings: List[str] = []
        rf_mods_strip: List[Dict[str, Any]] = []
        rf_mod_credit = 0
        if (
            not is_anom
            and slot_key == "weapon"
            and item_preview_affix
            and str(item_preview_affix).strip().lower().endswith("_convert")
            and any(
                str(c.get("key") or "").strip().lower() == str(item_preview_affix).strip().lower()
                for cands in reforge_choices_by_affix.values()
                for c in cands
            )
        ):
            rf_mods_strip, rf_mod_credit = collect_conversion_mods_strip_info(meta)

        final_rf = _apply_mod_refund_clamp(base_final_rf, rf_mods_strip, rf_mod_credit, rf_warnings)
        rf_preview = build_upgrade_preview(
            meta,
            meta,
            warnings=rf_warnings,
            mods_to_strip=rf_mods_strip,
            mod_refund_credit=rf_mod_credit,
        )
        actions["reforge_affix"] = {
            "available": True,
            "reason": "",
            "cost": final_rf,
            "raw_cost": raw_rf,
            "gold_delta": -final_rf,
            "mods_to_strip": rf_preview["mods_to_strip"],
            "mod_refund_credit": rf_mod_credit,
            "warnings": rf_warnings,
            "preview_deltas": {},
            "upgrade_preview": rf_preview,
        }

    # 5. switch_passive
    if hard_block:
        actions["switch_passive"] = {"available": False, "reason": hard_block, "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not magic_enabled:
        actions["switch_passive"] = {"available": False, "reason": "Signature passive switching is disabled in this scenario.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not enchant_enabled:
        actions["switch_passive"] = {"available": False, "reason": "This venue does not offer passive switching.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not is_master:
        actions["switch_passive"] = {"available": False, "reason": "Signature passive switching requires a Master workshop venue.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif is_ug:
        actions["switch_passive"] = {"available": False, "reason": "Undergarments cannot be enchanted.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif is_relic:
        actions["switch_passive"] = {"available": False, "reason": "Canonical Folklore relics have locked signature passives.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif cur_e != "mythic":
        actions["switch_passive"] = {"available": False, "reason": "Signature passive switching unlocks at Mythic (Grade I).", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    else:
        raw_sp = _compute_action_raw_cost("switch_passive", item, meta, scenario=scenario)
        final_sp = _finalize_cost(raw_sp)
        actions["switch_passive"] = {
            "available": True,
            "reason": "",
            "cost": final_sp,
            "raw_cost": raw_sp,
            "gold_delta": -final_sp,
            "preview_deltas": {},
            "upgrade_preview": _empty_preview(),
        }

    # Populate passive_choices & passive_choices_by_theme when E2->E3 or E3
    if enchant_enabled and not is_ug and not is_relic and (cur_e == "mythic" or next_e == "mythic"):
        if cur_e == "mythic":
            active_theme = _validate_and_normalize_theme(
                None,
                is_anom=is_anom,
                fallback=str(
                    (meta.get("element") if is_anom else meta.get("enchantment_theme"))
                    or (meta.get("signature_passive") or {}).get("theme")
                    or ""
                ),
            )
        else:
            active_theme = eff_preview_theme

        if is_anom:
            anom_role = "weapon" if slot_key == "weapon" else "wearable"
            passive_choices = get_anomalous_grade1_passive_branches(active_theme, role=anom_role)
            passive_choices_by_theme = {
                el: get_anomalous_grade1_passive_branches(el, role=anom_role)
                for el in _ANOMALOUS_THEMES
            }
        else:
            passive_choices = get_e3_signature_passive_branches(active_theme)
            passive_choices_by_theme = {
                th: get_e3_signature_passive_branches(th)
                for th in _STANDARD_THEMES
            }

    # 6. cleanse_curse
    if hard_block:
        actions["cleanse_curse"] = {"available": False, "reason": hard_block, "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not magic_enabled:
        actions["cleanse_curse"] = {"available": False, "reason": "Curse cleansing is disabled in this scenario.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not enchant_enabled:
        actions["cleanse_curse"] = {"available": False, "reason": "This venue does not offer curse cleansing.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not is_cursed:
        actions["cleanse_curse"] = {"available": False, "reason": "Item is not cursed.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    else:
        raw_c = _compute_action_raw_cost("cleanse_curse", item, meta, scenario=scenario, is_monastic_free_cleanse=is_monastic_free)
        final_c = _finalize_cost(raw_c, free_ok=True)
        cleansed_preview = _cleanse_curse_in_place(meta, scenario=scenario)
        c_preview = build_upgrade_preview(meta, cleansed_preview)
        c_deltas = dict(c_preview["stat_deltas"])
        c_deltas["is_cursed_relic"] = False
        if cleansed_preview.get("is_purified_relic"):
            c_deltas["is_purified_relic"] = True
        c_preview["stat_deltas"] = c_deltas
        actions["cleanse_curse"] = {
            "available": True,
            "reason": "",
            "cost": final_c,
            "raw_cost": raw_c,
            "gold_delta": -final_c,
            "preview_deltas": c_deltas,
            "upgrade_preview": c_preview,
        }

    # 5. install_mod
    installable_mods = [m for m in available_mods if m.get("installable")]
    if hard_block:
        actions["install_mod"] = {"available": False, "reason": hard_block, "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not mods_enabled:
        actions["install_mod"] = {"available": False, "reason": "This venue does not offer mod installation.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not mod_slots["eligible"]:
        actions["install_mod"] = {"available": False, "reason": "This item cannot accept tactical mods.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif mod_slots["used"] >= mod_slots["max"]:
        actions["install_mod"] = {"available": False, "reason": "All mod slots on this item are occupied.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not installable_mods:
        actions["install_mod"] = {"available": False, "reason": "No compatible mods available at this venue.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    else:
        min_cost = min(int(m["price"]) for m in installable_mods)
        actions["install_mod"] = {
            "available": True,
            "reason": "",
            "cost": min_cost,
            "raw_cost": min(int(m["raw_cost"]) for m in installable_mods),
            "gold_delta": -min_cost,
            "preview_deltas": {},
            "upgrade_preview": _empty_preview(),
        }

    # 6. remove_mod
    if hard_block:
        actions["remove_mod"] = {"available": False, "reason": hard_block, "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not mods_enabled:
        actions["remove_mod"] = {"available": False, "reason": "This venue does not offer mod removal.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not mod_slots["installed"]:
        actions["remove_mod"] = {"available": False, "reason": "No mods are installed on this item.", "cost": None, "raw_cost": None, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    else:
        max_refund = max(int(m.get("refund_on_remove", 0) or 0) for m in mod_slots["installed"])
        actions["remove_mod"] = {
            "available": True,
            "reason": "",
            "cost": 0,
            "raw_cost": 0,
            "gold_delta": max_refund,
            "preview_deltas": {},
            "upgrade_preview": build_upgrade_preview(meta, meta, mod_refund_credit=max_refund),
        }

    # 7. rename
    if hard_block:
        actions["rename"] = {"available": False, "reason": hard_block, "cost": None, "raw_cost": 0, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    elif not can_rename:
        actions["rename"] = {"available": False, "reason": "Free renaming unlocks at Masterwork (Q4) or Mythic (E3).", "cost": None, "raw_cost": 0, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}
    else:
        actions["rename"] = {"available": True, "reason": "", "cost": 0, "raw_cost": 0, "gold_delta": 0, "preview_deltas": {}, "upgrade_preview": _empty_preview()}

    if is_relic and "Canonical Folklore relics lock element and enchantment tier." not in locked_reasons:
        locked_reasons.append("Canonical Folklore relics lock element and enchantment tier.")

    eligible = any(bool(a.get("available")) for a in actions.values())
    primary_action = next(
        (actions[k] for k in ("upgrade_quality", "upgrade_enchantment", "cleanse_curse", "reattune", "reforge_affix", "switch_passive", "install_mod", "remove_mod", "rename") if actions[k]["available"]),
        None,
    )
    return {
        "slot": slot,
        "quality_tier": cur_q,
        "enchantment_tier": cur_e,
        "is_folklore_relic": is_relic,
        "is_cursed": is_cursed,
        "is_purified_relic": bool(meta.get("is_purified_relic")),
        "can_rename": bool(actions["rename"]["available"]),
        "eligible": eligible,
        "locked_reasons": locked_reasons,
        "mod_slots": mod_slots,
        "available_mods": available_mods,
        "affix_choices": affix_choices,
        "reforge_choices_by_affix": reforge_choices_by_affix,
        "passive_choices": passive_choices,
        "passive_choices_by_theme": passive_choices_by_theme,
        "actions": actions,
        "cost": primary_action["cost"] if primary_action else None,
        "preview_deltas": primary_action["preview_deltas"] if primary_action else {},
    }


def evaluate_workshop_inventory(
    items: List[Dict[str, Any]],
    workshop_profile: Mapping[str, Any],
    *,
    scenario: dict[str, Any] | str | None = "fantasy",
    discount_pct: int = 0,
    price_multiplier: float = 1.0,
    shop_ctx: Optional[Mapping[str, Any]] = None,
    shrine_free_remaining: int = 0,
    preview_theme: str | None = None,
    preview_item_id: int | None = None,
    preview_affix_key: str | None = None,
) -> List[Dict[str, Any]]:
    """Evaluate player inventory items against active workshop capabilities, caps, and costs."""
    evaluated: List[Dict[str, Any]] = []
    for raw_item in items or []:
        if not isinstance(raw_item, Mapping):
            continue
        meta = extract_item_envelope(raw_item)
        if not meta:
            continue
        is_protected_gear = _is_pact_bound(raw_item, meta) or _is_quest_locked(raw_item, meta)
        if not is_protected_gear and _is_non_workshop_item(raw_item, meta):
            continue
        eval_info = _evaluate_item_actions(
            raw_item,
            meta,
            workshop_profile,
            scenario=scenario,
            discount_pct=discount_pct,
            price_multiplier=price_multiplier,
            shop_ctx=shop_ctx,
            shrine_free_remaining=shrine_free_remaining,
            preview_theme=preview_theme,
            preview_item_id=preview_item_id,
            preview_affix_key=preview_affix_key,
        )
        if not eval_info["slot"]:
            continue
        norm_meta = normalize_dual_tier_metadata(dict(meta), scenario=scenario)
        evaluated.append({
            "item_id": raw_item.get("id"),
            "name": str(raw_item.get("name") or norm_meta.get("name") or "Item"),
            "item_type": str(raw_item.get("item_type") or norm_meta.get("item_type") or "Item"),
            "slot": eval_info["slot"],
            "equipped": bool(raw_item.get("equipped")),
            "quality_tier": eval_info["quality_tier"],
            "enchantment_tier": eval_info["enchantment_tier"],
            "quality_name": norm_meta.get("quality_name"),
            "enchantment_name": norm_meta.get("enchantment_name"),
            "custom_name_locked": bool(norm_meta.get("custom_name_locked")),
            "is_folklore_relic": eval_info["is_folklore_relic"],
            "is_cursed": eval_info["is_cursed"],
            "is_purified_relic": eval_info["is_purified_relic"],
            "can_rename": eval_info["can_rename"],
            "eligible": eval_info["eligible"],
            "locked_reasons": eval_info["locked_reasons"],
            "mod_slots": eval_info["mod_slots"],
            "available_mods": eval_info["available_mods"],
            "affix_choices": eval_info["affix_choices"],
            "reforge_choices_by_affix": eval_info["reforge_choices_by_affix"],
            "passive_choices": eval_info["passive_choices"],
            "passive_choices_by_theme": eval_info["passive_choices_by_theme"],
            "cost": eval_info["cost"],
            "preview_deltas": eval_info["preview_deltas"],
            "actions": eval_info["actions"],
        })
    return evaluated


def apply_workshop_action(
    item: Mapping[str, Any],
    action: str,
    workshop_profile: Mapping[str, Any],
    *,
    scenario: dict[str, Any] | str | None = "fantasy",
    theme: str | None = None,
    element: str | None = None,
    mod_id: str | None = None,
    custom_name: str | None = None,
    affix_choice_key: str | None = None,
    replace_affix_key: str | None = None,
    passive_id: str | None = None,
    discount_pct: int = 0,
    price_multiplier: float = 1.0,
    shop_ctx: Optional[Mapping[str, Any]] = None,
    shrine_free_remaining: int = 0,
) -> Dict[str, Any]:
    """Deterministically apply a workshop action, returning updated item, non-negative cost, and signed gold_delta."""
    act = str(action or "").strip().lower()
    if act not in WORKSHOP_ACTIONS:
        raise ValueError(f"Unsupported workshop action '{action}'.")
    if not workshop_profile.get("workshop_enabled"):
        raise ValueError("Workshops are only available in person at physical staffed venues.")

    item_copy = copy.deepcopy(dict(item))
    meta = extract_item_envelope(item_copy)
    if _is_pact_bound(item_copy, meta):
        raise ValueError("Pact-bound items cannot be modified at a workshop.")
    if _is_quest_locked(item_copy, meta):
        raise ValueError("Quest-locked items cannot be modified at a workshop.")
    if not meta or _is_non_workshop_item(item_copy, meta):
        raise ValueError("This item cannot be upgraded at a workshop.")

    eval_info = _evaluate_item_actions(
        item_copy,
        meta,
        workshop_profile,
        scenario=scenario,
        discount_pct=discount_pct,
        price_multiplier=price_multiplier,
        shop_ctx=shop_ctx,
        shrine_free_remaining=shrine_free_remaining,
    )
    action_info = eval_info["actions"][act]
    if act not in ("install_mod", "remove_mod") and not action_info["available"]:
        raise ValueError(action_info["reason"] or f"Action '{act}' is not available for this item.")

    slot = eval_info["slot"]
    old_q = eval_info["quality_tier"]
    old_e = eval_info["enchantment_tier"]
    is_anom = bool(workshop_profile.get("is_anomalous") or is_anomalous_incursions_scenario(scenario))
    is_relic = eval_info["is_folklore_relic"]
    venue_tier = str(workshop_profile.get("venue_tier") or "street")
    caps = workshop_profile.get("capabilities") or {}
    disc_factor = _compute_discount_factor(
        discount_pct=discount_pct,
        price_multiplier=price_multiplier,
        shop_ctx=shop_ctx,
    )
    raw_cost = int(action_info["raw_cost"] or 0)
    actual_paid = int(action_info["cost"] or 0)
    gold_delta = -actual_paid
    prev_paid, prev_is_grant = _extract_prev_paid_and_grant(item_copy, meta)
    pub_req = bool(meta.get("public_requisition_item") or item_copy.get("public_requisition_item"))
    item_id = item_copy.get("id") or meta.get("name")
    new_meta: Dict[str, Any] = {}
    mods_stripped_cost = 0
    refund_amount = 0
    added_affixes: List[Dict[str, Any]] = []
    removed_affixes: List[Dict[str, Any]] = []
    warnings: List[str] = list(action_info.get("warnings") or [])
    mods_to_strip: List[Dict[str, Any]] = []
    mod_refund_credit = 0

    def _finalize_net_fee(base_raw: int, stripped_mods: Sequence[Mapping[str, Any]], credit: int, warn_list: List[str]) -> int:
        base_fee = max(1, int(round(base_raw * disc_factor))) if base_raw > 0 else 0
        if not stripped_mods:
            return base_fee
        if "mods_will_be_stripped" not in warn_list:
            warn_list.append("mods_will_be_stripped")
        net = base_fee - credit
        if net < 0:
            if "mod_refund_exceeds_fee" not in warn_list:
                warn_list.append("mod_refund_exceeds_fee")
            return 0
        return net

    if act == "upgrade_quality":
        next_q = str(action_info["target_quality_tier"])
        new_meta = _scale_meta_for_quality_upgrade(meta, new_q=next_q, scenario=scenario)
    elif act == "upgrade_enchantment":
        next_e = str(action_info["target_enchantment_tier"])
        chosen_theme = _validate_and_normalize_theme(
            theme or element,
            is_anom=is_anom,
            fallback=str(meta.get("element") or meta.get("enchantment_theme") or ""),
        )
        if is_anom:
            new_meta = apply_additive_anomalous_enchant(
                meta,
                item_id=item_id,
                slot=slot,
                new_e=next_e,
                chosen_elem=chosen_theme,
                scenario=scenario,
                affix_choice_key=affix_choice_key,
                passive_id=passive_id,
            )
        else:
            new_meta, added_affixes = apply_additive_fantasy_enchant(
                meta,
                item_id=item_id,
                slot=slot,
                new_e=next_e,
                chosen_theme=chosen_theme,
                scenario=scenario,
                affix_choice_key=affix_choice_key,
                passive_id=passive_id,
            )
        # Recompute actual stripped mods & net fee for the exact validated choice
        warnings = []
        if not scenario_supports_mod_coexistence(scenario):
            mods_to_strip, mod_refund_credit = collect_mods_strip_info(meta) if old_e == "none" else ([], 0)
        else:
            orig_mods = (meta.get("components") or {}).get("mods") or []
            after_mods = (new_meta.get("components") or {}).get("mods") or []
            if len(orig_mods) > len(after_mods):
                mods_to_strip, mod_refund_credit = collect_conversion_mods_strip_info(meta)
            else:
                mods_to_strip, mod_refund_credit = ([], 0)
        mods_stripped_cost = sum(max(0, int(m.get("installed_cost", 0) or 0)) for m in mods_to_strip)
        actual_paid = _finalize_net_fee(raw_cost, mods_to_strip, mod_refund_credit, warnings)
        gold_delta = -actual_paid
    elif act == "reattune":
        if is_relic:
            raise ValueError("Canonical Folklore relics cannot be re-attuned.")
        chosen_theme = _validate_and_normalize_theme(theme or element, is_anom=is_anom, fallback="")
        warnings = []
        if is_anom:
            new_meta = apply_reattune_anomalous(
                meta,
                item_id=item_id,
                slot=slot,
                chosen_elem=chosen_theme,
                scenario=scenario,
                passive_id=passive_id,
            )
            orig_mods = (meta.get("components") or {}).get("mods") or []
            after_mods = (new_meta.get("components") or {}).get("mods") or []
            if len(orig_mods) > len(after_mods):
                mods_to_strip, mod_refund_credit = collect_conversion_mods_strip_info(meta)
        else:
            new_meta, added_affixes, removed_affixes, warnings = apply_reattune_fantasy(
                meta,
                item_id=item_id,
                slot=slot,
                chosen_theme=chosen_theme,
                scenario=scenario,
                resynthesize_fn=_resynthesize_for_enchant_change,
                passive_id=passive_id,
            )
            if "mods_will_be_stripped" in warnings:
                mods_to_strip, mod_refund_credit = collect_conversion_mods_strip_info(meta)
        mods_stripped_cost = sum(max(0, int(m.get("installed_cost", 0) or 0)) for m in mods_to_strip)
        actual_paid = _finalize_net_fee(raw_cost, mods_to_strip, mod_refund_credit, warnings)
        gold_delta = -actual_paid
    elif act == "reforge_affix":
        if not replace_affix_key or not str(replace_affix_key).strip():
            raise ValueError("Please specify replace_affix_key to reforge.")
        new_meta, added_affixes, removed_affixes, warnings, mods_to_strip, mod_refund_credit = apply_reforge_affix(
            meta,
            item_id=item_id,
            slot=slot,
            replace_affix_key=str(replace_affix_key),
            affix_choice_key=affix_choice_key,
            scenario=scenario,
            is_anom=is_anom,
        )
        mods_stripped_cost = sum(max(0, int(m.get("installed_cost", 0) or 0)) for m in mods_to_strip)
        actual_paid = _finalize_net_fee(raw_cost, mods_to_strip, mod_refund_credit, warnings)
        gold_delta = -actual_paid
    elif act == "switch_passive":
        if not passive_id or not str(passive_id).strip():
            raise ValueError("Please specify a passive_id to switch to.")
        new_meta = apply_switch_passive(
            meta,
            slot=slot,
            passive_id=str(passive_id),
            scenario=scenario,
            is_anom=is_anom,
        )
    elif act == "cleanse_curse":
        new_meta = _cleanse_curse_in_place(meta, scenario=scenario)
    elif act == "install_mod":
        if not caps.get("mods_enabled"):
            raise ValueError("This venue does not offer mod installation.")
        if not mod_id:
            raise ValueError("Please specify a mod_id to install.")
        ok, reason = validate_mod_install(meta, mod_id, scenario, venue_tier=venue_tier)
        if not ok:
            raise ValueError(f"Cannot install mod '{mod_id}': {reason}.")
        mod_def = get_mod_catalog_entry(mod_id)
        if not mod_def:
            raise ValueError(f"Unknown mod '{mod_id}'.")
        raw_cost, actual_paid = compute_install_mod_cost(mod_def, disc_factor=disc_factor)
        gold_delta = -actual_paid
        stamped_cost = 0 if prev_is_grant else actual_paid
        mod_meta_in = dict(meta)
        if not prev_is_grant and meta.get("purchase_price_paid") is None and item_copy.get("purchase_price_paid") is not None:
            mod_meta_in["purchase_price_paid"] = prev_paid
        new_meta = install_mod_on_meta(mod_meta_in, mod_id, installed_cost=stamped_cost)
    elif act == "remove_mod":
        if not caps.get("mods_enabled"):
            raise ValueError("This venue does not offer mod removal.")
        if not mod_id:
            raise ValueError("Please specify a mod_id to remove.")
        installed = (meta.get("components") or {}).get("mods") or []
        if not any(isinstance(m, Mapping) and str(m.get("mod_id") or "") == str(mod_id) for m in installed):
            raise ValueError(f"Mod '{mod_id}' is not installed on this item.")
        mod_meta_in = dict(meta)
        if not prev_is_grant and meta.get("purchase_price_paid") is None and item_copy.get("purchase_price_paid") is not None:
            mod_meta_in["purchase_price_paid"] = prev_paid
        new_meta, refund_amount = remove_mod_from_meta(mod_meta_in, mod_id)
        raw_cost = 0
        actual_paid = 0
        gold_delta = refund_amount
    else:  # rename
        cleaned = _sanitize_rename(custom_name)
        if not cleaned:
            raise ValueError("Please provide a valid custom name.")
        new_meta = copy.deepcopy(dict(meta))
        new_meta["name"] = cleaned
        new_meta["custom_name_locked"] = True
        new_meta = normalize_dual_tier_metadata(new_meta, scenario=scenario)

    # Preserve arbitrage & provenance markers and accumulate purchase_price_paid cleanly
    if act in ("install_mod", "remove_mod"):
        if prev_is_grant:
            new_meta["shrine_sacred_grant"] = True
            new_meta["purchase_price_paid"] = 0
        elif "purchase_price_paid" not in new_meta and (item_copy.get("purchase_price_paid") is not None or "purchase_price_paid" in meta):
            new_meta["purchase_price_paid"] = prev_paid
    elif act in ("rename", "switch_passive") or (act == "cleanse_curse" and actual_paid == 0):
        if prev_is_grant:
            new_meta["shrine_sacred_grant"] = True
            new_meta["purchase_price_paid"] = 0
        elif "purchase_price_paid" in meta or item_copy.get("purchase_price_paid") is not None:
            new_meta["purchase_price_paid"] = prev_paid
    elif act == "reforge_affix":
        if prev_is_grant:
            new_meta["shrine_sacred_grant"] = True
            new_meta["purchase_price_paid"] = 0
        elif "purchase_price_paid" in meta or item_copy.get("purchase_price_paid") is not None:
            new_meta["purchase_price_paid"] = max(0, prev_paid - mods_stripped_cost)
    elif prev_is_grant:
        new_meta["shrine_sacred_grant"] = True
        new_meta["purchase_price_paid"] = 0
    else:
        adjusted_prev_paid = max(0, prev_paid - mods_stripped_cost)
        new_meta["purchase_price_paid"] = adjusted_prev_paid + actual_paid

    if pub_req:
        new_meta["public_requisition_item"] = True

    use_gear_prefix = _effect_uses_gear_prefix(item_copy)
    wrapped = wrap_metadata_as_item(new_meta, use_gear_prefix=use_gear_prefix)
    eff_str = wrapped["effect"]

    has_mods = bool((new_meta.get("components") or {}).get("mods"))
    if act in ("install_mod", "remove_mod") or has_mods:
        # Preserve exact per-mod installed_cost written by install_mod_on_meta / remove_mod_from_meta
        # (stamp_discounted_purchase_metadata reallocates installed_cost across mods proportionally).
        if not eff_str.startswith(("[ITEM_JSON]", "[GEAR_JSON]")):
            eff_str = serialize_item(new_meta)
    elif act not in ("rename", "switch_passive", "reforge_affix") and not (act == "cleanse_curse" and actual_paid == 0):
        if prev_is_grant:
            eff_str = stamp_discounted_purchase_metadata(
                eff_str,
                0,
                shrine_sacred_grant=True,
                public_requisition_item=pub_req,
            )
        else:
            eff_str = stamp_discounted_purchase_metadata(
                eff_str,
                int(new_meta.get("purchase_price_paid") or 0),
                shrine_sacred_grant=False,
                public_requisition_item=pub_req,
            )
    elif prev_is_grant:
        eff_str = stamp_discounted_purchase_metadata(
            eff_str,
            0,
            shrine_sacred_grant=True,
            public_requisition_item=pub_req,
        )
    elif not eff_str.startswith(("[ITEM_JSON]", "[GEAR_JSON]")):
        eff_str = serialize_item(new_meta)

    item_copy["name"] = str(new_meta.get("name") or item_copy.get("name") or "Item")
    item_copy["effect"] = eff_str
    item_copy["metadata"] = new_meta
    if "purchase_price_paid" in new_meta:
        item_copy["purchase_price_paid"] = new_meta["purchase_price_paid"]

    deltas = _compute_preview_deltas(meta, new_meta)
    preview = build_upgrade_preview(
        meta,
        new_meta,
        added_affixes=added_affixes,
        removed_affixes=removed_affixes,
        warnings=warnings,
        mods_to_strip=mods_to_strip,
        mod_refund_credit=mod_refund_credit,
    )
    return {
        "action": act,
        "item": item_copy,
        "name": item_copy["name"],
        "effect": eff_str,
        "slot": slot,
        "metadata": new_meta,
        "cost": actual_paid,
        "raw_cost": raw_cost,
        "gold_delta": gold_delta,
        "refund": refund_amount,
        "mod_id": mod_id,
        "purchase_price_paid": new_meta.get("purchase_price_paid"),
        "old_quality_tier": old_q,
        "new_quality_tier": new_meta.get("quality_tier"),
        "old_enchantment_tier": old_e,
        "new_enchantment_tier": new_meta.get("enchantment_tier"),
        "preview_deltas": deltas,
        "upgrade_preview": preview,
    }


__all__ = [
    "WORKSHOP_ACTIONS",
    "resolve_workshop_profile",
    "evaluate_workshop_inventory",
    "apply_workshop_action",
]
