from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any, Mapping

from fastapi import APIRouter, HTTPException, Query, Request

log = logging.getLogger(__name__)

_PHONE_MERCHANT_TYPES = frozenset({"online_general", "online_delivery", "school_mart"})
_PHONE_NODE_ID = "__phone__"
_ROAMER_NODE_ID = "__roamer__"


def _is_in_person_only_phone_request(
    req_merchant_type: str | None,
    merchant_blob: Mapping[str, Any] | None,
    *,
    item_name: str = "",
) -> bool:
    """Return True when a remote phone-shop request targets an in-person-only stall or stock."""
    req_mt = str(req_merchant_type or "").strip()
    if req_mt and (
        bool((MERCHANT_ARCHETYPES.get(req_mt, {}) or {}).get("in_person_only"))
        or req_mt in FOLKLORE_CATALOG_MERCHANT_TYPES
    ):
        return True
    blob = merchant_blob if isinstance(merchant_blob, Mapping) else {}
    if (
        bool(blob.get("in_person_only"))
        and req_mt
        and req_mt not in ("online_merchant", "online_general", "school_mart")
    ):
        if req_mt == str(blob.get("merchant_type") or "").strip():
            return True
        target_low = str(item_name or "").strip().lower()
        if target_low:
            in_phys = any(
                isinstance(s, Mapping) and str(s.get("name") or "").strip().lower() == target_low
                for s in (blob.get("stock") or ())
            )
            in_phone = any(
                isinstance(s, Mapping) and str(s.get("name") or "").strip().lower() == target_low
                for s in (blob.get("phone_stock") or ())
            )
            if in_phys and not in_phone:
                return True
    return False

import db
from db import adb
import localization
from content import character_data as cd
from content import scenario_data
from mechanics.combat import is_in_combat
from mechanics.economy.merchant import (
    BUYBACK_CAP_PER_CHARACTER,
    FOLKLORE_CATALOG_MERCHANT_TYPES,
    MERCHANT_ARCHETYPES,
    SPIRIT_COURT_MERCHANT_HOME_COURT,
    VendorDescriptor,
    annotate_shop_stock,
    apply_casualty_replacement_patronage_decay,
    attach_bestiary_prep_hints,
    attach_social_hints,
    award_patronage_points,
    compose_clerk_greeting,
    compute_charisma_discount,
    compute_effective_shop_item_price,
    compute_item_resale_payout,
    compute_item_uid,
    compute_patronage_state,
    compute_trade_patronage_delta,
    generate_merchant_shop,
    get_anomalous_shop_faction_context,
    get_vendor_capabilities,
    mark_vault_requisition_claimed,
    prune_buyback_entries,
    resolve_best_buyer_hint,
    resolve_nearby_district_shops,
    resolve_node_vendors,
    resolve_pyrrhic_haggle,
    resolve_venue_commerce_tier,
    stamp_discounted_purchase_metadata,
)
from mechanics.economy.merchant.pricing_factions import ONLINE_GENERAL_DELIVERY_MULT
from mechanics.economy.merchant.shop_generator import _resolve_shop_calendar_context
from mechanics.economy.online_store import (
    SCHOOL_MART_STUDENT_DISCOUNT_PCT,
    STORE_MODE_ONLINE_GENERAL,
    STORE_MODE_SCHOOL_MART,
    build_phone_store_catalog,
    compute_phone_item_badges,
    get_eligible_phone_store_categories,
    is_legacy_flat_phone_stock,
    is_school_mart_requested,
    normalize_phone_store_mode,
)
from mechanics.characters.physical_state import (
    compute_clothing_summary_badge,
    find_player_actor_key,
    match_actor_key,
)
from mechanics.characters.rosters.origin_mode import (
    is_child_player_profile,
    resolve_player_age_profile,
)
from mechanics.combat import is_in_combat
from mechanics.combat.attributes import calculate_combat_attributes
from mechanics.items import (
    apply_item_to_target,
    is_key_item,
    is_digital_item,
    parse_consumable_metadata,
    classify_and_enrich_ad_hoc_item,
    classify_consumable_usage_mode,
    is_hostile_or_covert_consumable,
)
from mechanics.items.consumables.metadata import (
    can_share_consumable,
    canonicalize_quick_belt_pin_key,
    is_combat_quick_belt_consumable,
    normalize_consumable_metadata,
)
from mechanics.items.envelope import extract_item_envelope
from mechanics.items.equipment import parse_equipment_metadata
from mechanics.items.equipment.slots import (
    COMBAT_STANCE_LABELS,
    classify_item_valid_slots,
    compute_slot_states,
    compute_visible_slots,
    normalize_slot_alias,
)
from mechanics.items.seasonal_badges import (
    build_enriched_equipment_fields,
    build_vs_equipped_rows,
    can_item_dry_wet,
    extract_seasonal_item_badges,
    format_consumable_shop_badges,
    format_equipment_stat_badges,
    is_passive_pack_item,
)
from mechanics.items.workshops import (
    apply_workshop_action,
    evaluate_workshop_inventory,
    resolve_workshop_profile,
)
from mechanics.magic.spells import (
    apply_spellcraft_action,
    get_spellcraft_preview,
)
from mechanics.economy.merchant import MERCHANT_ARCHETYPES
from ..security import verify_session_participant, verify_user_access
from mechanics.world import evaluate_shop_staff_availability
import game_engine
from services.examine_service import invalidate_examine_cache
from ..deps import (
    EquipRequest,
    UnequipRequest,
    SwapHandsRequest,
    ItemDropRequest,
    ItemUseRequest,
    QuickBeltPinRequest,
    MerchantBuyRequest,
    MerchantBuybackRequest,
    MerchantSellRequest,
    MerchantSellBulkRequest,
    MerchantHaggleRequest,
    MerchantRumorRequest,
    WorkshopSpellcraftRequest,
    WorkshopUpgradeRequest,
    distributed_adventure_lock,
    distributed_session_lock,
    ensure_realm_comms_available,
    run_idempotent_mutation,
    serializable_action,
)

router = APIRouter()


async def _get_session_character(user_id: int, session_id: int) -> dict | None:
    """Resolve the session-bound character without bleeding a character bound to another session."""
    def _load() -> dict | None:
        with db.ReadUnitOfWork():
            sess = db.get_session_meta(session_id) if session_id else None
            char = db.get_character(user_id, session_id=session_id)
            if not char:
                char = db.get_character(user_id)
            if not char or not session_id:
                return char
            sess_cid = int((sess or {}).get("character_id") or 0)
            if sess_cid and int(char.get("id") or 0) == sess_cid:
                return char
            bound_sid = int(char.get("active_session_id") or 0)
            if bound_sid and bound_sid != int(session_id):
                return None
            return char

    return await adb(_load)


def _stock_item_qty(entry: dict) -> int:
    """Safely parse stock entry quantity, defaulting missing key to 1 and malformed/None to 0."""
    if "quantity" not in entry:
        return 1
    raw_qty = entry.get("quantity")
    if raw_qty is None:
        return 0
    try:
        return int(raw_qty)
    except (TypeError, ValueError):
        return 0


def _resolve_shop_node_name(session_id: int, session: dict[str, Any]) -> str:
    curr_nid = str(session.get("current_node_id") or "").strip()
    if not curr_nid or not session_id:
        return ""
    try:
        node = db.get_world_node(int(session_id), curr_nid)
        if isinstance(node, dict):
            return str(node.get("name") or "")
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return ""
    return ""


def _resolve_eligible_birthday_treat(
    session_id: int,
    session: dict[str, Any],
    char: dict[str, Any] | None,
    *,
    user_id: int,
    merchant_type: str = "",
    location: str = "",
    lang: str = "en",
    is_phone_shop: bool = False,
    is_shop_open: bool = True,
) -> tuple[dict[str, Any], str, int, int] | None:
    """Return `(treat_item, award_key, year, total_day)` if player is eligible for 1 free birthday treat."""
    if is_phone_shop or not is_shop_open or not isinstance(char, dict) or not session_id:
        return None
    from mechanics.system.calendar_context import _detect_session_stasis
    from mechanics.world.calendar import (
        build_birthday_treat_item,
        is_birthday_treat_venue,
        make_player_birthday_award_key,
        normalize_season_length,
        parse_calendar_state,
        resolve_calendar_date,
        resolve_player_birthdays_for_date,
    )

    eff_loc = str(location or session.get("current_location") or "")
    node_name = _resolve_shop_node_name(int(session_id), session)
    if not is_birthday_treat_venue(merchant_type=merchant_type, location=eff_loc, node_name=node_name):
        return None
    if _detect_session_stasis(session):
        return None
    try:
        from mechanics.world.locations.realms import get_realm_time_scale

        if get_realm_time_scale(int(session_id), session.get("current_node_id")) <= 0.0:
            return None
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass

    meta = db.get_session_meta(int(session_id)) or {}
    cal_state = parse_calendar_state(meta.get("calendar_state") if isinstance(meta.get("calendar_state"), dict) else session.get("calendar_state"))
    cur_day = max(1, int(meta.get("current_day") or session.get("current_day") or 1))
    slen = normalize_season_length(meta.get("season_length") or session.get("season_length"))
    cal_date = resolve_calendar_date(cur_day, season_length=slen, calendar_state=cal_state)

    raw_eff_uid = int(user_id or char.get("user_id") or 0)
    eff_uid = int(db.resolve_canonical_user_id(raw_eff_uid) or raw_eff_uid) if raw_eff_uid > 0 else 0
    if eff_uid <= 0:
        return None
    char_with_uid = dict(char)
    char_with_uid["user_id"] = eff_uid
    if not resolve_player_birthdays_for_date(cal_date, [char_with_uid]):
        return None

    curr_year = max(1, int(cal_date.get("year") or 1))
    award_key = make_player_birthday_award_key(curr_year, eff_uid, "treat")
    awarded_map = cal_state.get("player_birthday_awarded") if isinstance(cal_state.get("player_birthday_awarded"), dict) else {}
    if award_key in awarded_map:
        return None

    scen_key = str(session.get("scenario") or meta.get("scenario") or "fantasy")
    treat_item = build_birthday_treat_item(scen_key, lang=lang, year=curr_year, user_id=eff_uid)
    return treat_item, award_key, curr_year, cur_day


def _inspect_virtual_birthday_treat_buy(
    session_id: int,
    session: dict[str, Any],
    char: dict[str, Any] | None,
    *,
    user_id: int,
    item_name: str,
    merchant_type: str = "",
    location: str = "",
    lang: str = "en",
) -> tuple[str, dict[str, Any] | None, str, int, int]:
    """Resolve virtual 0g birthday treat claim for `_execute_merchant_buy_locked` (`eligible|already_claimed|not_treat`)."""
    target_low = str(item_name or "").strip().lower()
    if not target_low or not isinstance(char, dict) or not session_id:
        return "not_treat", None, "", 0, 0
    from mechanics.system.calendar_context import _detect_session_stasis
    from mechanics.world.calendar import (
        build_birthday_treat_item,
        is_birthday_treat_venue,
        make_player_birthday_award_key,
        normalize_season_length,
        parse_calendar_state,
        resolve_calendar_date,
        resolve_player_birthdays_for_date,
    )

    eff_loc = str(location or session.get("current_location") or "")
    node_name = _resolve_shop_node_name(int(session_id), session)
    if not is_birthday_treat_venue(merchant_type=merchant_type, location=eff_loc, node_name=node_name):
        return "not_treat", None, "", 0, 0
    if _detect_session_stasis(session):
        return "not_treat", None, "", 0, 0
    try:
        from mechanics.world.locations.realms import get_realm_time_scale

        if get_realm_time_scale(int(session_id), session.get("current_node_id")) <= 0.0:
            return "not_treat", None, "", 0, 0
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass

    meta = db.get_session_meta(int(session_id)) or {}
    cal_state = parse_calendar_state(meta.get("calendar_state") if isinstance(meta.get("calendar_state"), dict) else session.get("calendar_state"))
    cur_day = max(1, int(meta.get("current_day") or session.get("current_day") or 1))
    slen = normalize_season_length(meta.get("season_length") or session.get("season_length"))
    cal_date = resolve_calendar_date(cur_day, season_length=slen, calendar_state=cal_state)

    raw_eff_uid = int(user_id or char.get("user_id") or 0)
    eff_uid = int(db.resolve_canonical_user_id(raw_eff_uid) or raw_eff_uid) if raw_eff_uid > 0 else 0
    if eff_uid <= 0:
        return "not_treat", None, "", 0, 0
    char_with_uid = dict(char)
    char_with_uid["user_id"] = eff_uid
    if not resolve_player_birthdays_for_date(cal_date, [char_with_uid]):
        return "not_treat", None, "", 0, 0

    curr_year = max(1, int(cal_date.get("year") or 1))
    scen_key = str(session.get("scenario") or meta.get("scenario") or "fantasy")
    treat_item = build_birthday_treat_item(scen_key, lang=lang, year=curr_year, user_id=eff_uid)
    valid_names = {
        build_birthday_treat_item(scen_key, lang=l_code, year=curr_year, user_id=eff_uid)["name"].strip().lower()
        for l_code in ("en", "pl", "ms", "zh", "de")
    }
    if target_low not in valid_names:
        return "not_treat", None, "", 0, 0

    award_key = make_player_birthday_award_key(curr_year, eff_uid, "treat")
    awarded_map = cal_state.get("player_birthday_awarded") if isinstance(cal_state.get("player_birthday_awarded"), dict) else {}
    if award_key in awarded_map:
        return "already_claimed", treat_item, award_key, curr_year, cur_day
    return "eligible", treat_item, award_key, curr_year, cur_day


def _is_spellbook(item: dict) -> bool:
    if not item or not isinstance(item, dict):
        return False
    it_type = str(item.get("item_type") or "").strip().lower()
    effect = str(item.get("effect") or "").strip()
    name_low = str(item.get("name") or "").strip().lower()
    if it_type == "spellbook" or effect.startswith("[SPELLBOOK_JSON]"):
        return True
    if any(
        name_low.startswith(p)
        for p in (
            "spellbook:",
            "grimoire:",
            "tome:",
            "scroll:",
            "schematic:",
            "aetheric schematic:",
            "master schematic:",
            "datapad:",
            "data shard:",
            "master plan:",
            "black-ice drive:",
            "black-ice datapad:",
            "forbidden grimoire:",
            "blighted tome:",
            "foul parchment:",
        )
    ):
        return True
    return False


def _resolve_valid_slots(
    item: dict,
    eq_meta: dict | None = None,
    *,
    scenario: str | None = None,
    gender: str = "Male",
    is_child: bool = False,
) -> list[str]:
    """Delegate item slot classification directly to the Layer-2 Slot Engine."""
    if not item or not isinstance(item, dict):
        return []
    if is_key_item(item) or is_digital_item(item) or _is_spellbook(item):
        return []
    return classify_item_valid_slots(
        item,
        eq_meta=eq_meta,
        scenario=scenario,
        gender=gender,
        is_child=is_child,
    )


_RAW_JSON_ENVELOPE_RE = re.compile(
    r"\[(?:GEAR|ITEM|SPELLBOOK|CONSUMABLE|DIGITAL)_JSON\](.*)$",
    flags=re.DOTALL,
)


def strip_raw_json_envelopes(raw_text: Any) -> str:
    """Strip raw `[..._JSON]{...}` envelopes even when preceded by narrative prose."""
    text = str(raw_text or "").strip()
    if not text:
        return ""
    return _RAW_JSON_ENVELOPE_RE.sub("", text).strip()


def _extract_embedded_envelope_meta(item: dict[str, Any]) -> dict[str, Any]:
    """Extract structured JSON metadata from `item['metadata']` or any embedded `[..._JSON]` suffix."""
    meta = extract_item_envelope(item)
    if meta:
        return meta
    raw_effect = str(item.get("effect") or "").strip()
    match = _RAW_JSON_ENVELOPE_RE.search(raw_effect)
    if match:
        try:
            loaded = json.loads(match.group(1))
            if isinstance(loaded, dict):
                return loaded
        except (TypeError, ValueError):
            pass
    return {}


def _resolve_item_tier(item: dict[str, Any], env_meta: dict[str, Any] | None = None) -> int:
    """Resolve canonical item tier (1..3) from item fields, embedded metadata, or heuristic."""
    from mechanics.items import parse_item_tier

    for candidate in (item.get("tier"), (env_meta or {}).get("tier")):
        if candidate is not None:
            try:
                t_val = int(candidate)
                if t_val in (1, 2, 3):
                    return t_val
            except (TypeError, ValueError):
                pass
    return int(parse_item_tier(item) or 3)


def _enrich_inventory_item(
    item: dict,
    char: dict,
    equipment: dict,
    *,
    scenario: str | None = None,
    is_child: bool | None = None,
) -> dict:
    from mechanics.items import parse_digital_item_metadata, parse_item_effect
    from mechanics.magic.spells import get_spell, get_all_spells

    it = dict(item)
    key_flag = bool(is_key_item(it))
    dig_flag = bool(is_digital_item(it))
    sb_flag = bool(_is_spellbook(it))

    it["is_key_item"] = key_flag
    it["is_digital_item"] = dig_flag
    it["is_spellbook"] = sb_flag
    pact_locked_flag = bool(it.get("is_pact_locked"))
    it["is_pact_locked"] = pact_locked_flag
    if pact_locked_flag:
        it["can_drop"] = False
        it["can_sell"] = False
        it["can_unequip"] = False

    raw_effect = str(it.get("effect") or "").strip()
    stripped_prose = strip_raw_json_envelopes(raw_effect)
    emb_meta = _extract_embedded_envelope_meta(it)
    meta_source = it if (it.get("metadata") or not emb_meta) else {**it, "metadata": emb_meta}
    eq_meta = parse_equipment_metadata(meta_source) if not (key_flag or dig_flag) else {}
    cons_meta = parse_consumable_metadata(it)
    if cons_meta is None and "[CONSUMABLE_JSON]" in raw_effect and emb_meta:
        cons_meta = emb_meta
    dig_meta = parse_digital_item_metadata(it) if dig_flag else None

    eff_scenario = scenario if scenario is not None else ((char or {}).get("scenario") or None)
    eff_gender = str((char or {}).get("gender") or "")
    eff_is_child = bool(is_child) if is_child is not None else is_child_player_profile(None, char)
    valid_slots = _resolve_valid_slots(
        it,
        eq_meta,
        scenario=eff_scenario,
        gender=eff_gender,
        is_child=eff_is_child,
    )
    it["valid_slots"] = valid_slots
    raw_it_slot = str(it.get("slot") or "").strip()
    if raw_it_slot in cd.EQUIPMENT_SLOTS and valid_slots and raw_it_slot in valid_slots:
        target_slot = raw_it_slot
    else:
        target_slot = valid_slots[0] if valid_slots else ""
    is_weapon_slot = any(s in ("Main Weapon", "Off-Hand Weapon") for s in valid_slots)

    eff_combat_inv = bool(scenario_data.is_combat_enabled(eff_scenario)) if eff_scenario else True
    clean_effect = raw_effect
    category_label = str(it.get("item_type") or "Item").title()
    stats_badges: list[str] = []
    arcane_compatible = True
    from mechanics.items.tags import is_narrative_item
    item_is_narrative = is_narrative_item(it) or is_narrative_item(eq_meta)

    if key_flag:
        category_label = "Key Item / Narrative Artifact"
        clean_effect = strip_raw_json_envelopes(raw_effect.replace("Important narrative item:", "")) or "Essential story artifact."
        stats_badges = ["Plot Artifact", "Indestructible"]
    elif dig_flag:
        category_label = "Digital Media"
        caption = (dig_meta or {}).get("caption") or stripped_prose or str(emb_meta.get("caption") or "")
        contact_name = (dig_meta or {}).get("contact_name") or ""
        clean_effect = f"From {contact_name}: \"{caption}\"" if contact_name else str(caption)
        stats_badges = [str((dig_meta or {}).get("media_type", "photo")).replace("_", " ").title()]
    elif sb_flag:
        category_label = "Spellbook / Grimoire"
        spell_id = eq_meta.get("spell_id")
        sp = eq_meta.get("spell_data") or (get_spell(spell_id) if spell_id else None)
        if not sp:
            parts = str(it.get("name") or "").split(":", 1)
            if len(parts) > 1:
                sp_name_q = parts[1].strip().lower()
                for sid, sdef in get_all_spells().items():
                    if sdef.get("name", "").lower() == sp_name_q:
                        sp = sdef
                        break
        if sp:
            mp_cost = int(sp.get("mp_cost", 0) or 0)
            max_mp = int((char or {}).get("max_mp", 0) or 0)
            arcane_compatible = bool(max_mp >= mp_cost)
            clean_effect = sp.get("description") or f"Teaches {sp.get('name', 'Spell')} ({mp_cost} MP)."
            stats_badges = [
                f"{sp.get('tier_name', 'Basic')} {str(sp.get('discipline', 'Magic')).title()}",
                f"{mp_cost} MP",
                str(sp.get("damage_type", "arcane")).title(),
            ]
        else:
            clean_effect = stripped_prose or "Ancient arcane tome that teaches a spell when studied."
            stats_badges = ["Spell Tome"]
    elif cons_meta or str(it.get("item_type") or "").lower() in (
        "potion", "food", "drink", "consumable", "throwable", "remedy", "elixir"
    ):
        category_label = f"Consumable ({it.get('item_type') or 'Item'})"
        stats_badges.extend(
            format_consumable_shop_badges(
                it,
                scenario=eff_scenario,
                is_combat_enabled=eff_combat_inv,
            )
        )
        clean_effect = (
            (cons_meta or {}).get("description")
            or (cons_meta or {}).get("desc")
            or (cons_meta or {}).get("effect_desc")
            or stripped_prose
            or (", ".join(stats_badges) if stats_badges else "Consumable item.")
        )
    elif valid_slots:
        if item_is_narrative:
            category_label = f"Narrative Gear ({target_slot})"
            stats_badges.extend(format_equipment_stat_badges(eq_meta, is_weapon=is_weapon_slot, is_narrative=True, scenario=eff_scenario))
            desc_from_meta = stripped_prose or eq_meta.get("description") or ""
            clean_effect = desc_from_meta or "Cosmetic / narrative item for roleplay and social actions."
        else:
            category_label = f"Equipment ({target_slot})"
            stats_badges.extend(format_equipment_stat_badges(eq_meta, is_weapon=is_weapon_slot, is_narrative=False, scenario=eff_scenario))
            desc_from_meta = stripped_prose or eq_meta.get("description") or ""
            if desc_from_meta:
                clean_effect = f"{desc_from_meta} ({', '.join(stats_badges)})" if stats_badges else desc_from_meta
            else:
                clean_effect = ", ".join(stats_badges) if stats_badges else "Standard equipment."
    else:
        clean_effect = (
            stripped_prose
            or str(emb_meta.get("description") or emb_meta.get("caption") or "").strip()
            or str(eq_meta.get("description") or "").strip()
            or str(it.get("name") or "Item").strip()
        )

    clean_effect = (
        strip_raw_json_envelopes(clean_effect)
        or str(emb_meta.get("description") or emb_meta.get("caption") or "").strip()
        or str(eq_meta.get("description") or "").strip()
        or str(it.get("description") or "").strip()
        or str(it.get("name") or "Item").strip()
    )

    vs_equipped: list[dict] = []
    if target_slot and valid_slots and not item_is_narrative:
        cur_item = (equipment or {}).get(target_slot)
        cur_meta = parse_equipment_metadata(cur_item) if isinstance(cur_item, dict) else {}
        vs_equipped = build_vs_equipped_rows(
            eq_meta,
            cur_meta,
            target_slot=target_slot,
            is_weapon_slot=is_weapon_slot,
            has_equipped=isinstance(cur_item, dict),
        )

    it["clean_effect"] = clean_effect
    raw_type_low = str(it.get("item_type") or it.get("type") or "").lower()
    if key_flag:
        canonical_category = "Quest"
    elif dig_flag:
        canonical_category = "Digital"
    elif sb_flag or cons_meta or raw_type_low in (
        "potion", "food", "drink", "consumable", "throwable", "remedy", "elixir", "scroll", "spellbook"
    ):
        canonical_category = "Usables"
    elif is_weapon_slot:
        canonical_category = "Weapons"
    elif any(s in valid_slots for s in ("Armor", "Shield", "Head", "Face", "Gloves", "Shoes")):
        canonical_category = "Armor"
    elif any(s in valid_slots for s in ("Inner Top", "Outer Top", "Bottom")):
        canonical_category = "Clothing"
    elif any(s in valid_slots for s in ("Bra", "Underwear")):
        canonical_category = "Undergarments"
    elif any(s.startswith("Accessory") for s in valid_slots):
        canonical_category = "Accessories"
    else:
        canonical_category = "Misc"

    seasonal_badges = extract_seasonal_item_badges(it, eq_meta=eq_meta, cons_meta=cons_meta)
    passive_pack_flag = is_passive_pack_item(it, eq_meta=eq_meta)
    can_dry_flag = can_item_dry_wet(it, eq_meta=eq_meta, cons_meta=cons_meta)
    for s_badge in seasonal_badges:
        lbl = s_badge["label"]
        if lbl and lbl not in stats_badges:
            stats_badges.append(lbl)

    parsed_eff_check = parse_item_effect(it)
    item_is_usable = bool(
        canonical_category in ("Usables", "Digital", "Quest", "Misc")
        or parsed_eff_check.get("hp_restore")
        or parsed_eff_check.get("mp_restore")
        or can_dry_flag
    )
    eff_usage_mode = "mechanical" if can_dry_flag else classify_consumable_usage_mode(it)

    if pact_locked_flag and "[Pact-Bound]" not in stats_badges:
        stats_badges.insert(0, "[Pact-Bound]")

    enriched_eq_fields = build_enriched_equipment_fields(
        eq_meta if (valid_slots and not (key_flag or dig_flag or sb_flag or cons_meta)) else {},
        scenario=eff_scenario,
    )
    it.update(enriched_eq_fields)
    it["seasonal_badges"] = seasonal_badges
    it["is_passive_pack"] = passive_pack_flag
    it["can_dry_wet"] = can_dry_flag
    is_consumable_item = bool(
        not (key_flag or dig_flag or sb_flag)
        and (
            cons_meta
            or raw_type_low in (
                "potion", "food", "drink", "consumable", "throwable", "remedy", "elixir", "tactical", "coating"
            )
        )
    )
    cons_norm = normalize_consumable_metadata(cons_meta, it) if is_consumable_item else {}
    cons_dur_type = str(cons_norm.get("duration_type") or "").strip().lower()
    cons_dur_val = int(cons_norm.get("duration_value") or 0)
    duration_label = (
        f"{cons_dur_val}m"
        if (cons_dur_val > 0 and cons_dur_type == "minutes")
        else (f"{cons_dur_val}t" if (cons_dur_val > 0 and cons_dur_type == "turns") else "")
    )
    cons_role = str(cons_norm.get("consumable_role") or "").strip().lower() or None
    cons_buff_slot = str(cons_norm.get("buff_slot") or "").strip().lower() or None
    cons_arch_low = str(cons_norm.get("archetype_id") or "").strip().lower()
    cons_narr_eff = str(cons_norm.get("narrative_effect") or "").strip().lower() or None

    it["inspect_data"] = {
        "category": canonical_category,
        "category_label": category_label,
        "is_usable": item_is_usable,
        "is_equippable": bool(valid_slots),
        "is_passive_pack": passive_pack_flag,
        "can_dry_wet": can_dry_flag,
        "seasonal_badges": seasonal_badges,
        "usage_mode": eff_usage_mode,
        "is_hostile_consumable": bool(is_hostile_or_covert_consumable(it)),
        "is_key_item": bool(key_flag),
        "stats_summary": " • ".join(stats_badges) if stats_badges else clean_effect,
        "stat_badges": stats_badges,
        "arcane_compatible": arcane_compatible,
        "target_slot": target_slot,
        "vs_equipped": vs_equipped,
        "consumable_role": cons_role if is_consumable_item else None,
        "buff_slot": cons_buff_slot if is_consumable_item else None,
        "combat_usable": bool(is_combat_quick_belt_consumable(it)) if is_consumable_item else False,
        "can_share": bool(can_share_consumable(it)) if is_consumable_item else False,
        "duration_label": duration_label,
        "thermal_effect": cons_norm.get("thermal_effect") if is_consumable_item else None,
        "taste_tags": list(cons_norm.get("taste_tags") or ()) if is_consumable_item else [],
        "non_combat_mode": not eff_combat_inv,
        "is_alcohol": bool(
            cons_norm.get("is_alcohol") or cons_arch_low == "alcohol_spirit"
        ) if is_consumable_item else False,
        "requires_nsfw": bool(
            cons_norm.get("requires_nsfw")
            or cons_arch_low in ("aphrodisiac_elixir", "pheromone_perfume", "warming_massage_oil")
            or cons_narr_eff in ("aphrodisiac_elixir", "pheromone_perfume", "warming_massage_oil")
        ) if is_consumable_item else False,
        "narrative_effect": cons_narr_eff if is_consumable_item else None,
        "pin_key": canonicalize_quick_belt_pin_key(it) if is_consumable_item else "",
        **enriched_eq_fields,
    }
    return serializable_action(it)


_COMBAT_STANCE_SUMMARIES: dict[str, str] = {
    "dual_wield": "+15% DMG, off-hand crit, -3 ACC, -2 EVA",
    "weapon_and_shield": "Main weapon with Shield block & defense",
    "two_handed": "Heavy two-handed grip; off-hand & shield locked",
    "versatile_2h": "+15% DMG, +4% Crit, +2 ACC, -2 EVA",
    "versatile_braced": "Two-handed braced grip: +10% ACC, +6% Crit",
    "finesse_1h": "+2 EVA with single one-handed weapon",
    "offhand_only": "Off-hand weapon active",
    "shield_only": "Defensive shield block active",
    "unarmed": "No weapons or shield equipped",
}


def _build_combat_stance_payload(stance_id: str, combat_attrs: dict[str, Any]) -> dict[str, str]:
    """Build the API combat stance object `{id, label_key, summary}`."""
    label = COMBAT_STANCE_LABELS.get(stance_id, stance_id.replace("_", " ").title())
    summary = _COMBAT_STANCE_SUMMARIES.get(stance_id, label)
    blk = int(combat_attrs.get("block_chance", 0) or 0)
    if stance_id in ("weapon_and_shield", "shield_only") and blk > 0:
        summary = f"{summary} ({blk}% Block)"
    return {
        "id": stance_id,
        "label_key": f"inventory.stance_{stance_id}",
        "summary": summary,
    }


def _compute_player_clothing_status_from_phys(
    phys_st: dict[str, Any] | None,
    char_row: dict[str, Any] | None,
    session_id: int | None,
) -> str:
    """Compute the player's clothing summary badge from loaded physical state."""
    char_dict = dict(char_row) if isinstance(char_row, dict) else {}
    gender = str(char_dict.get("gender") or "Male")
    if not isinstance(phys_st, dict):
        return compute_clothing_summary_badge(None, gender=gender)
    phys_actors = phys_st.get("actors") or {}
    if not isinstance(phys_actors, dict) or not phys_actors:
        return compute_clothing_summary_badge(None, gender=gender)
    char_name = str(char_dict.get("name") or "").strip()
    matched_key: str | None = None
    if char_name:
        cand = match_actor_key(char_name, phys_actors)
        if cand in phys_actors:
            matched_key = cand
    if matched_key is None:
        cand_player = find_player_actor_key(
            phys_actors,
            party=[(char_dict, [])] if char_dict else None,
            session_id=session_id,
        )
        if cand_player in phys_actors:
            matched_key = cand_player
    p_data = phys_actors.get(matched_key) if matched_key else None
    clothing_dict = p_data.get("clothing") if isinstance(p_data, dict) else None
    return compute_clothing_summary_badge(clothing_dict, gender=gender)


async def _resolve_live_comfort_patch(user_id: int, session_id: int | None) -> dict[str, Any]:
    """Compute fresh weather_comfort, active_conditions, and player_clothing_status after mutations."""
    if not session_id or int(session_id or 0) <= 0:
        return {}

    def _load() -> dict[str, Any]:
        from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

        sid_int = int(session_id)
        with db.ReadUnitOfWork():
            sess_row = db.get_session(sid_int)
            if not sess_row:
                return {}
            sess_view = dict(sess_row)
            char_row = db.get_character(int(user_id), session_id=sid_int) or db.get_character(int(user_id))
            u_cfg = db.get_user_settings(int(user_id)) or {}
            if not sess_view.get("seasonal_mechanics_intensity") and u_cfg.get("seasonal_mechanics_intensity"):
                sess_view["seasonal_mechanics_intensity"] = u_cfg["seasonal_mechanics_intensity"]
            inv_rows = db.get_inventory(int(user_id), char=char_row, session_id=sid_int) or []
            eq_rows = [it for it in inv_rows if isinstance(it, dict) and bool(it.get("equipped"))]
            phys_st = db.get_session_physical_state(sid_int) or {}
            lang_val = str(
                sess_view.get("narration_language")
                or sess_view.get("language")
                or u_cfg.get("ui_language")
                or "en"
            )
            s3_ctx = resolve_session_seasonal_mechanics_context(
                sid_int,
                sess_view,
                user_id=int(user_id),
                present_npcs=sess_view.get("current_npcs") or (),
                in_combat=bool(is_in_combat(sess_view)),
                lang=lang_val,
                equipped_items=eq_rows,
                inventory_items=inv_rows,
                physical_state=phys_st if isinstance(phys_st, dict) else {},
                actor_char=char_row or {},
            )
            player_clothing_status = _compute_player_clothing_status_from_phys(
                phys_st if isinstance(phys_st, dict) else None,
                char_row,
                sid_int,
            )
            return {
                "weather_comfort": {
                    **s3_ctx["player_comfort"],
                    "intensity": s3_ctx["intensity"],
                    "duo_umbrella": s3_ctx["duo_umbrella"],
                },
                "active_conditions": s3_ctx["active_conditions"],
                "player_clothing_status": player_clothing_status,
            }

    try:
        return await adb(_load)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return {}


@router.get("/api/inventory/{user_id}")
async def get_inventory(user_id: int, session_id: int | None = None, request: Request = None):
    """Fetches user inventory items and equipped gear with rich inspection metadata."""
    if session_id is not None:
        await verify_session_participant(request, session_id, user_id)
        requested_sid: int | None = int(session_id)
    else:
        await verify_user_access(request, user_id)
        requested_sid = None

    def _load_inventory_data() -> dict[str, Any] | None:
        with db.ReadUnitOfWork():
            eff_sid = requested_sid or db.get_active_session_id_for_user(user_id)
            sess_meta = db.get_session_meta(int(eff_sid)) if eff_sid else None
            char = db.get_character(user_id, session_id=int(eff_sid)) if eff_sid else None
            if not char:
                char = db.get_character(user_id)
            elif eff_sid:
                sess_cid = int((sess_meta or {}).get("character_id") or 0)
                if not (sess_cid and int(char.get("id") or 0) == sess_cid):
                    bound_sid = int(char.get("active_session_id") or 0)
                    if bound_sid and bound_sid != int(eff_sid):
                        char = db.get_character(user_id)
            if not char:
                return None

            char_dict = dict(char)
            active_sid = eff_sid or char_dict.get("active_session_id")
            if active_sid and sess_meta is None:
                sess_meta = db.get_session_meta(int(active_sid))

            items = db.get_inventory(user_id, char=char_dict, session_id=active_sid)
            equipment = db.get_equipment(user_id, char=char_dict, session_id=active_sid)
            capacity = db.get_character_inventory_capacity(user_id, char_dict, active_sid)
            property_bonus_slots = db.get_session_property_slot_bonus(int(active_sid)) if active_sid else 0
            used_slots = db.compute_inventory_used_slots(items)
            is_over_capacity = bool(used_slots > capacity)
            char_dict["is_over_capacity"] = is_over_capacity

            scenario = str((sess_meta or {}).get("scenario") or char_dict.get("scenario") or "fantasy")
            gender = str(char_dict.get("gender") or "")
            is_child = is_child_player_profile(sess_meta, char_dict)

            visible_slots = compute_visible_slots(
                scenario,
                gender=gender,
                is_child=is_child,
                equipment=equipment,
                inventory=items,
            )
            slot_states, stance_id = compute_slot_states(equipment, visible_slots=visible_slots)

            equipped_list = [
                eq_it for eq_it in (equipment or {}).values() if isinstance(eq_it, dict) and eq_it
            ]
            combat_attrs = calculate_combat_attributes(
                char_dict,
                equipped_list,
                scenario=scenario,
                session_id=int(active_sid) if active_sid else None,
                is_over_capacity=is_over_capacity,
            )
            is_non_combat = bool(scenario_data.is_non_combat_scenario(scenario))
            combat_stance = (
                None
                if (is_non_combat and "Main Weapon" not in visible_slots)
                else _build_combat_stance_payload(stance_id, combat_attrs)
            )
            spec_mods = (
                combat_attrs.get("special_modifiers")
                if isinstance(combat_attrs.get("special_modifiers"), dict)
                else {}
            )
            raw_deltas = spec_mods.get("deltas") if isinstance(spec_mods.get("deltas"), dict) else {}
            special_deltas = {str(k): int(v or 0) for k, v in raw_deltas.items()}
            combat_summary = {
                "atk": int(combat_attrs.get("atk", 0) or 0),
                "matk": int(combat_attrs.get("matk", 0) or 0),
                "base_dt": int(combat_attrs.get("base_dt", 0) or 0),
                "eva": int(combat_attrs.get("eva", 0) or 0),
                "acc": int(combat_attrs.get("acc", 0) or 0),
                "crit": float(combat_attrs.get("crit_success", 0.0) or 0.0),
                "initiative": int(combat_attrs.get("initiative", 0) or 0),
                "block_chance": int(combat_attrs.get("block_chance", 0) or 0),
                "is_over_capacity": is_over_capacity,
                "special_deltas": special_deltas,
                "main_hand_model": combat_attrs.get("main_hand_model"),
                "off_hand_model": combat_attrs.get("off_hand_model"),
                "main_hand_power": int(combat_attrs.get("main_hand_power", 0) or 0),
                "off_hand_power": int(combat_attrs.get("off_hand_power", 0) or 0),
                "ranged_atk": (
                    int(combat_attrs["ranged_atk"])
                    if combat_attrs.get("ranged_atk") is not None
                    else None
                ),
            }

            enriched_items = [
                _enrich_inventory_item(
                    dict(i),
                    char_dict,
                    equipment,
                    scenario=scenario,
                    is_child=is_child,
                )
                for i in (items or [])
            ]
            enriched_equipment: dict[str, Any] = {}
            for slot, eq_item in (equipment or {}).items():
                if eq_item and isinstance(eq_item, dict):
                    enriched_equipment[slot] = _enrich_inventory_item(
                        dict(eq_item),
                        char_dict,
                        equipment,
                        scenario=scenario,
                        is_child=is_child,
                    )
                else:
                    enriched_equipment[slot] = eq_item

            return {
                "items": enriched_items,
                "equipment": enriched_equipment,
                "capacity": capacity,
                "property_bonus_slots": property_bonus_slots,
                "used_slots": used_slots,
                "is_over_capacity": is_over_capacity,
                "over_capacity_slots": max(0, int(used_slots) - int(capacity)),
                "gold": char_dict.get("gold", 0),
                "visible_slots": visible_slots,
                "slot_states": slot_states,
                "combat_stance": combat_stance,
                "combat_summary": combat_summary,
                "pinned_quick_belt_keys": db.get_pinned_quick_belt_keys(char_dict),
            }

    payload = await adb(_load_inventory_data)
    if payload is None:
        raise HTTPException(status_code=404, detail="Character not found")
    return payload


def _validate_slot_syntax(raw_slot_val: str | None) -> str:
    """Validate non-empty canonical or recognized legacy slot alias before acquiring session locks."""
    raw_slot = str(raw_slot_val or "").strip()
    if not raw_slot:
        raise HTTPException(status_code=400, detail="Invalid equipment slot")
    if (
        raw_slot not in cd.EQUIPMENT_SLOTS
        and raw_slot.lower() != "lingerie"
        and not normalize_slot_alias(raw_slot, scenario="nsfw_isekai_fantasy", gender="Female", is_child=False)
    ):
        raise HTTPException(status_code=400, detail="Invalid equipment slot")
    return raw_slot


def _resolve_char_gating_context_sync(
    user_id: int,
    lock_sid: int | None,
) -> tuple[dict[str, Any] | None, str, str, bool]:
    """Load character row and `(scenario, gender, is_child)` gating context inside an active UoW."""
    char_row = (
        (db.get_character(user_id, session_id=int(lock_sid)) if lock_sid else None)
        or db.get_character(user_id)
    )
    sess_meta = db.get_session_meta(int(lock_sid)) if lock_sid else None
    eff_scen = str((sess_meta or {}).get("scenario") or (char_row or {}).get("scenario") or "fantasy")
    eff_gender = str((char_row or {}).get("gender") or "")
    eff_child = is_child_player_profile(sess_meta, char_row)
    return char_row, eff_scen, eff_gender, eff_child


def _resolve_unequip_target_slot_sync(
    raw_slot: str,
    user_id: int,
    lock_sid: int | None,
) -> str:
    """Resolve canonical or legacy slot alias for unequip inside an active UoW using real character/session context."""
    if raw_slot in cd.EQUIPMENT_SLOTS:
        return raw_slot

    char_row, eff_scen, eff_gender, eff_child = _resolve_char_gating_context_sync(user_id, lock_sid)
    equipment = db.get_equipment(user_id, char=char_row, session_id=lock_sid) if char_row else {}
    raw_low = raw_slot.lower()

    if raw_low == "top":
        inner_item = equipment.get("Inner Top")
        outer_item = equipment.get("Outer Top")
        if inner_item:
            return (
                normalize_slot_alias(
                    raw_slot,
                    item=inner_item,
                    scenario=eff_scen,
                    gender=eff_gender,
                    is_child=eff_child,
                )
                or "Inner Top"
            )
        if outer_item:
            return (
                normalize_slot_alias(
                    raw_slot,
                    item=outer_item,
                    scenario=eff_scen,
                    gender=eff_gender,
                    is_child=eff_child,
                )
                or "Outer Top"
            )
        return "Inner Top"

    if raw_low == "lingerie":
        from mechanics.items.clothing import can_equip_item_in_scenario

        for cand_slot in ("Bra", "Underwear"):
            cand_item = equipment.get(cand_slot)
            if isinstance(cand_item, dict):
                resolved_cand = normalize_slot_alias(
                    raw_slot,
                    item=cand_item,
                    scenario=eff_scen,
                    gender=eff_gender,
                    is_child=eff_child,
                )
                if resolved_cand in cd.EQUIPMENT_SLOTS:
                    return resolved_cand

        for acc_slot in ("Accessory 1", "Accessory 2", "Accessory 3", "Accessory 4", "Accessory 5"):
            acc_item = equipment.get(acc_slot)
            if isinstance(acc_item, dict):
                resolved_acc = normalize_slot_alias(
                    raw_slot,
                    item=acc_item,
                    scenario=eff_scen,
                    gender=eff_gender,
                    is_child=eff_child,
                )
                if resolved_acc == "Accessory 1":
                    return acc_slot

        allowed_ling, ling_rejection = can_equip_item_in_scenario(
            {"item_type": "Lingerie", "slot": "Lingerie"},
            "Lingerie",
            eff_scen,
            gender=eff_gender,
            is_child=eff_child,
        )
        if not allowed_ling:
            raise ValueError(ling_rejection)
        fallback_ling = normalize_slot_alias(
            raw_slot,
            scenario=eff_scen,
            gender=eff_gender,
            is_child=eff_child,
        )
        if not fallback_ling or fallback_ling not in cd.EQUIPMENT_SLOTS:
            raise ValueError(f"'{raw_slot}' is not a valid equipment slot.")
        return fallback_ling

    canon = normalize_slot_alias(
        raw_slot,
        scenario=eff_scen,
        gender=eff_gender,
        is_child=eff_child,
    )
    if not canon or canon not in cd.EQUIPMENT_SLOTS:
        raise ValueError(f"'{raw_slot}' is not a valid equipment slot.")
    return canon


_COMBAT_SWAPPABLE_SLOTS = frozenset({"Weapon", "Main Weapon", "Off-Hand Weapon", "Shield"})


@router.post("/api/inventory/equip")
async def equip_item(req: EquipRequest, request: Request = None):
    """Equips an inventory item into a slot."""
    if req.session_id:
        _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    else:
        canonical_id = await verify_user_access(request, req.user_id)

    raw_slot = _validate_slot_syntax(req.slot)

    lock_sid = req.session_id or await adb(db.get_active_session_id_for_user, req.user_id)
    async with distributed_adventure_lock(canonical_id, lock_sid):
        def _equip_sync() -> dict[str, Any]:
            with db.UnitOfWork():
                target_slot = raw_slot
                if target_slot not in cd.EQUIPMENT_SLOTS:
                    char_row, eff_scen, eff_gender, eff_child = _resolve_char_gating_context_sync(
                        req.user_id, lock_sid
                    )
                    inv_rows = db.get_inventory(req.user_id, char=char_row, session_id=lock_sid) or []
                    cand_item = next(
                        (dict(r) for r in inv_rows if int(r.get("id") or 0) == int(req.item_id)),
                        None,
                    )
                    canon = normalize_slot_alias(
                        raw_slot,
                        item=cand_item,
                        scenario=eff_scen,
                        gender=eff_gender,
                        is_child=eff_child,
                    )
                    if canon in cd.EQUIPMENT_SLOTS:
                        target_slot = canon
                if lock_sid and target_slot not in _COMBAT_SWAPPABLE_SLOTS:
                    sess_row = db.get_session(int(lock_sid))
                    if sess_row and is_in_combat(dict(sess_row)):
                        raise ValueError("Cannot change armor mid-fight")
                return db.equip_item(
                    req.user_id,
                    req.item_id,
                    target_slot,
                    session_id=lock_sid,
                    return_details=True,
                )

        try:
            details = await adb(_equip_sync)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))
        unequipped_prev = (
            serializable_action(details.get("unequipped_previous"))
            if isinstance(details.get("unequipped_previous"), dict)
            else details.get("unequipped_previous")
        )
        unequipped_items = [
            serializable_action(it) if isinstance(it, dict) else it
            for it in (details.get("unequipped_items") or [])
        ]
        comfort_patch = await _resolve_live_comfort_patch(req.user_id, lock_sid)
        comfort_patch.setdefault("player_clothing_status", compute_clothing_summary_badge(None))
        return {
            "success": True,
            "unequipped_previous": unequipped_prev,
            "unequipped_items": unequipped_items,
            **comfort_patch,
        }


@router.post("/api/inventory/unequip")
async def unequip_slot(req: UnequipRequest, request: Request = None):
    """Unequips an item from an equipment slot."""
    if req.session_id:
        _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    else:
        canonical_id = await verify_user_access(request, req.user_id)
    raw_slot = _validate_slot_syntax(req.slot)

    lock_sid = req.session_id or await adb(db.get_active_session_id_for_user, req.user_id)
    async with distributed_adventure_lock(canonical_id, lock_sid):
        def _unequip_sync() -> dict[str, Any] | None:
            with db.UnitOfWork():
                canon_slot = _resolve_unequip_target_slot_sync(raw_slot, req.user_id, lock_sid)
                if lock_sid and canon_slot not in _COMBAT_SWAPPABLE_SLOTS:
                    sess_row = db.get_session(int(lock_sid))
                    if sess_row and is_in_combat(dict(sess_row)):
                        raise ValueError("Cannot change armor mid-fight")
                return db.unequip_slot(req.user_id, canon_slot, session_id=lock_sid)

        try:
            item = await adb(_unequip_sync)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        safe_item = serializable_action(item) if isinstance(item, dict) else item
        comfort_patch = await _resolve_live_comfort_patch(req.user_id, lock_sid)
        comfort_patch.setdefault("player_clothing_status", compute_clothing_summary_badge(None))
        return {"success": True, "unequipped_item": safe_item, **comfort_patch}


@router.post("/api/inventory/swap-hands")
async def swap_weapon_hands(req: SwapHandsRequest, request: Request = None):
    """Swaps Main Weapon and Off-Hand Weapon slots atomically."""
    if req.session_id:
        _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    else:
        canonical_id = await verify_user_access(request, req.user_id)

    lock_sid = req.session_id or await adb(db.get_active_session_id_for_user, req.user_id)
    async with distributed_adventure_lock(canonical_id, lock_sid):
        try:
            res = await adb(db.swap_weapon_hands, req.user_id, session_id=lock_sid)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        main_weapon = (
            serializable_action(res.get("main_weapon"))
            if isinstance(res.get("main_weapon"), dict)
            else res.get("main_weapon")
        )
        off_hand_weapon = (
            serializable_action(res.get("off_hand_weapon"))
            if isinstance(res.get("off_hand_weapon"), dict)
            else res.get("off_hand_weapon")
        )
        comfort_patch = await _resolve_live_comfort_patch(req.user_id, lock_sid)
        comfort_patch.setdefault("player_clothing_status", compute_clothing_summary_badge(None))
        return {
            "success": True,
            "main_weapon": main_weapon,
            "off_hand_weapon": off_hand_weapon,
            **comfort_patch,
        }


@router.post("/api/inventory/drop")
async def drop_item(req: ItemDropRequest, request: Request = None):
    """Drops/discards an item from the user's inventory onto the active room floor (D20)."""
    if req.session_id:
        _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    else:
        canonical_id = await verify_user_access(request, req.user_id)
    lock_sid = req.session_id or await adb(db.get_active_session_id_for_user, req.user_id)
    async with distributed_adventure_lock(canonical_id, lock_sid):
        actor_char = (
            await _get_session_character(req.user_id, int(lock_sid))
            if lock_sid
            else await adb(db.get_character, req.user_id)
        )
        items = await adb(db.get_inventory, req.user_id, char=actor_char)
        target_item = next((dict(i) for i in (items or []) if i.get("id") == req.item_id), None)
        if target_item and is_key_item(target_item):
            raise HTTPException(status_code=400, detail="Key items cannot be dropped or discarded.")

        removed = await adb(db.remove_item, req.user_id, req.item_id, char=actor_char, session_id=lock_sid)
        if not removed:
            raise HTTPException(status_code=404, detail="Item not found or could not be removed")
        if target_item and not is_digital_item(target_item):
            await adb(db.drop_item_to_session_floor, req.user_id, target_item, session_id=lock_sid)
        if lock_sid:
            try:
                invalidate_examine_cache(lock_sid)
            except Exception:
                pass
        comfort_patch = await _resolve_live_comfort_patch(req.user_id, lock_sid)
        return {"success": True, **comfort_patch}


@router.post("/api/inventory/quick-belt/pin")
async def pin_quick_belt_consumables(req: QuickBeltPinRequest, request: Request = None):
    """Updates the character's pinned Quick-Belt consumable keys (deduplicated, capped at 4) in skill_progress."""
    await verify_user_access(request, req.user_id)
    if req.session_id is not None:
        await verify_session_participant(request, int(req.session_id), req.user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, req.user_id)

    def _pin_sync() -> list[str]:
        with db.UnitOfWork():
            char = (
                db.get_character_by_id(int(req.character_id), include_overrides=False)
                if req.character_id is not None
                else db.get_character(canonical_id, session_id=req.session_id, include_overrides=False)
            )
            if not char or int(char.get("user_id") or 0) != int(canonical_id):
                raise LookupError("Character not found")
            return db.set_pinned_quick_belt_keys(
                canonical_id,
                list(req.keys or ()),
                char=char,
                character_id=int(char["id"]),
                session_id=req.session_id,
            )

    try:
        pinned = await adb(_pin_sync)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"success": True, "pinned_quick_belt_keys": pinned}


@router.post("/api/inventory/use")
async def use_item(req: ItemUseRequest, request: Request = None):
    """Uses a consumable item, reads a spellbook, or inspects a key/digital item."""
    if req.session_id:
        _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    else:
        canonical_id = await verify_user_access(request, req.user_id)
    lock_sid = req.session_id or await adb(db.get_active_session_id_for_user, req.user_id)
    async with distributed_adventure_lock(canonical_id, lock_sid):
        actor_char = (
            await _get_session_character(req.user_id, int(lock_sid))
            if lock_sid
            else await adb(db.get_character, req.user_id)
        )
        items = await adb(db.get_inventory, req.user_id, char=actor_char)
        target_item = next((dict(i) for i in items if i.get("id") == req.item_id), None)
        if not target_item:
            raise HTTPException(status_code=404, detail="Item not found in inventory")

        session = None
        if lock_sid:
            sess_row = await adb(db.get_session, lock_sid)
            if sess_row:
                session = dict(sess_row)

        eff_ttype = str(req.target_type or "self").strip().lower()
        if isinstance(session, dict) and is_in_combat(session):
            if not is_combat_quick_belt_consumable(target_item):
                norm_t = normalize_consumable_metadata(parse_consumable_metadata(target_item), target_item)
                role_low = str(norm_t.get("consumable_role") or "").strip().lower()
                itype_low = str(target_item.get("item_type") or "").strip().lower()
                if role_low in ("food", "drink") or itype_low in ("food", "drink"):
                    raise HTTPException(status_code=400, detail="Food and drinks can only be consumed outside combat.")
                raise HTTPException(status_code=400, detail="This item cannot be used in combat.")
            raise HTTPException(status_code=400, detail="In combat, using an item consumes a turn.")
        if eff_ttype in ("npc", "contact"):
            raise HTTPException(status_code=400, detail="Using an item on an NPC requires a story turn.")
        if eff_ttype == "companion":
            if not lock_sid or not isinstance(session, dict):
                raise HTTPException(status_code=400, detail="Active session required to target a party companion.")
            party_list = list(session.get("party_npcs") or ())
            if not party_list:
                party_list = list(await adb(db.get_session_party_npcs, int(lock_sid)) or ())
            tname_low = str(req.target_name or "").strip().lower()
            if not tname_low or not any(
                isinstance(pn, dict) and str(pn.get("name") or "").strip().lower() == tname_low
                for pn in party_list
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Only active party companions can be targeted with Quick Use; NPCs require a story turn.",
                )
            if is_hostile_or_covert_consumable(target_item):
                raise HTTPException(
                    status_code=400,
                    detail="Hostile or covert consumables targeting a companion require a story turn.",
                )
        u_mode = classify_consumable_usage_mode(target_item)
        if u_mode == "narrative":
            raise HTTPException(status_code=400, detail="Narrative consumables must be used during a story turn.")

        eff_target_uid = int(req.user_id)
        if eff_ttype == "player" and req.target_user_id is not None:
            if not lock_sid:
                raise HTTPException(status_code=400, detail="Active session required to target another player.")
            target_uid_int = int(req.target_user_id)
            if target_uid_int != int(req.user_id):
                allowed_uids = set(await adb(db.get_session_participant_user_ids, lock_sid) or [])
                if not allowed_uids or target_uid_int not in allowed_uids:
                    raise HTTPException(status_code=403, detail="Target player is not in your session.")
            eff_target_uid = target_uid_int

        if (
            str(target_item.get("item_type") or "").strip().lower()
            in ("potion", "food", "drink", "consumable", "throwable", "remedy", "elixir")
            and not parse_consumable_metadata(target_item)
        ):
            scen_key = (session or {}).get("scenario", "fantasy")
            enriched = classify_and_enrich_ad_hoc_item(target_item.get("name", "Item"), scen_key)
            if enriched.get("effect"):
                target_item["effect"] = enriched["effect"]

        success, message = await adb(
            apply_item_to_target,
            req.user_id,
            target_item,
            eff_ttype or "self",
            req.target_name or "self",
            session=session,
            target_user_id=eff_target_uid,
            mode="use",
        )
        if not success:
            raise HTTPException(status_code=400, detail=message)

        char = (
            await _get_session_character(req.user_id, int(lock_sid))
            if lock_sid
            else await adb(db.get_character, req.user_id)
        )
        comfort_patch = await _resolve_live_comfort_patch(req.user_id, lock_sid)
        return {
            "success": True,
            "message": message,
            "character": dict(char) if char else None,
            **comfort_patch,
        }


def _compute_charisma_discount(
    char: dict,
    merchant: dict,
    *,
    equipped_items: list[dict[str, Any]] | None = None,
) -> int:
    return compute_charisma_discount(char, merchant, equipped_items=equipped_items)


async def _ensure_merchant_session_member(session_id: int, user_id: int, session: dict) -> None:
    if int(user_id) <= 0 or int(session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    allowed_uids = set(await adb(db.get_session_participant_user_ids, session_id) or [])
    if not allowed_uids and isinstance(session, dict) and session.get("host_user_id"):
        allowed_uids = {int(session["host_user_id"])}
    if not allowed_uids or int(user_id) not in allowed_uids:
        raise HTTPException(status_code=403, detail="You are not an active participant of this session.")


def _canon_faction_vendor_key(raw_key: str | None) -> str:
    """Normalize legacy `faction_{id}` vendor aliases to canonical `faction:{id}`."""
    clean = str(raw_key or "").strip()
    if clean.startswith("faction_") and not clean.startswith("faction:"):
        return "faction:" + clean[len("faction_"):]
    return clean


def _vendor_to_dict(v: VendorDescriptor) -> dict[str, Any]:
    return {
        "vendor_key": v.vendor_key,
        "vendor_kind": v.vendor_kind,
        "merchant_types": list(v.merchant_types),
        "primary_merchant_type": v.primary_merchant_type,
        "display_name": v.display_name,
        "subtitle": v.subtitle,
        "emoji": v.emoji,
        "clerk_npc_id": v.clerk_npc_id,
        "clerk_name": v.clerk_name,
        "clerk_role": v.clerk_role,
        "shift_label": v.shift_label,
        "hours_summary": v.hours_summary,
        "is_open": bool(v.is_open),
        "closed_reason": v.closed_reason,
        "closed_message": v.closed_message,
        "commerce_tier": v.commerce_tier,
        "in_person_only": bool(v.in_person_only),
        "is_multi_stall": bool(v.is_multi_stall),
        "home_spirit_court": v.home_spirit_court,
        "faction_id": v.faction_id,
        "faction_archetype": v.faction_archetype,
    }


def _vendor_to_available_store(v: VendorDescriptor) -> dict[str, Any]:
    return {
        "vendor_key": v.vendor_key,
        "vendor_kind": v.vendor_kind,
        "type": v.primary_merchant_type,
        "merchant_types": list(v.merchant_types),
        "title": v.display_name,
        "emoji": v.emoji,
        "description": v.subtitle,
        "is_open": bool(v.is_open),
        "hours_summary": v.hours_summary,
        "closed_reason": v.closed_reason,
        "closed_message": v.closed_message,
    }


def _resolve_storage_node_id(
    vendor: VendorDescriptor | None,
    current_node_id: str,
    loc: str,
    *,
    is_phone_shop: bool,
) -> str:
    if is_phone_shop:
        return _PHONE_NODE_ID
    if vendor is not None and vendor.vendor_kind == "roamer":
        return _ROAMER_NODE_ID
    return str(current_node_id or loc or "unknown_node").strip()


def _vendor_caps(
    vendor: VendorDescriptor | None,
    *,
    is_phone_shop: bool = False,
    store_mode: str = "",
    loc: str = "",
    node: dict[str, Any] | None = None,
) -> dict[str, bool]:
    from mechanics.world.venues.venue_templates import is_kiosk_location

    if is_phone_shop:
        return get_vendor_capabilities(
            "phone",
            is_phone_shop=True,
            store_mode=store_mode,
        )
    if vendor is None:
        return {
            "can_haggle": False,
            "has_patronage": False,
            "has_clerk_synergy": False,
            "has_back_room": False,
            "can_sell": False,
            "can_buyback": False,
            "can_workshop": False,
        }
    is_monastic = (
        vendor.vendor_kind == "quartermaster"
        and (
            vendor.faction_archetype == "monastic_order"
            or vendor.vendor_key.endswith(":monastic_daily")
        )
    )
    is_spirit = bool(
        vendor.home_spirit_court
        or any(mt in SPIRIT_COURT_MERCHANT_HOME_COURT or mt == "crossroads_bazaar_merchant" for mt in vendor.merchant_types)
    )
    kiosk_flag = bool(is_kiosk_location(loc, node=node)) if loc else False
    return get_vendor_capabilities(
        vendor.vendor_kind,
        merchant_type=vendor.primary_merchant_type,
        kiosk_bypass=kiosk_flag,
        is_spirit_enclave=is_spirit,
        is_monastic_shrine=is_monastic,
    )


def _match_vendor_request(
    vendors: list[VendorDescriptor],
    *,
    req_vendor_key: str | None,
    req_merchant_type: str | None,
    merchant_blob: dict[str, Any],
) -> VendorDescriptor | None:
    req_vk = str(req_vendor_key or "").strip()
    req_mt = str(req_merchant_type or "").strip()
    if req_vk:
        req_vk_canon = _canon_faction_vendor_key(req_vk)
        for v in vendors:
            if v.vendor_key == req_vk or _canon_faction_vendor_key(v.vendor_key) == req_vk_canon:
                return v
        raise PermissionError("That merchant is not at your current location. Travel there to trade.")

    if req_mt:
        req_mt_canon = _canon_faction_vendor_key(req_mt)
        matches: list[VendorDescriptor] = []
        for v in vendors:
            if (
                req_mt in v.merchant_types
                or v.vendor_key == req_mt
                or _canon_faction_vendor_key(v.vendor_key) == req_mt_canon
                or (req_mt == "faction_quartermaster" and v.vendor_kind == "quartermaster")
                or (req_mt == "festival_stall" and v.vendor_kind == "festival")
            ):
                matches.append(v)
        if not matches:
            raise PermissionError("That merchant is not at your current location. Travel there to trade.")
        open_match = next((m for m in matches if m.is_open), None)
        return open_match or matches[0]

    if not vendors:
        return None
    if merchant_blob.get("is_faction_quartermaster"):
        qm_open = next((v for v in vendors if v.vendor_kind == "quartermaster" and v.is_open), None)
        if qm_open is not None:
            return qm_open
        qm_any = next((v for v in vendors if v.vendor_kind == "quartermaster"), None)
        if qm_any is not None:
            return qm_any
    open_first = next((v for v in vendors if v.is_open), None)
    return open_first or vendors[0]


def _resolve_physical_spatial_state_sync(
    session_id: int,
    session: dict[str, Any],
    user_id: int,
    *,
    req_vendor_key: str | None = None,
    req_merchant_type: str | None = None,
    lang: str = "en",
) -> dict[str, Any]:
    """Resolve `current_node`, co-located vendors, selected vendor, and nearby district shops."""
    sid = int(session_id or 0)
    loc = str(session.get("current_location") or "")
    scen_key = str(session.get("scenario") or "fantasy")
    cur_day = max(1, int(session.get("current_day") or 1))
    cur_min = int(480 if session.get("current_minute") is None else session.get("current_minute")) % 1440
    turn_no = int(session.get("turn_count") or 0)
    merchant_blob = dict(session.get("merchant") or {})

    current_node_id = str(session.get("current_node_id") or "").strip()
    if not current_node_id and loc and sid > 0:
        current_node_id = str(db.resolve_node_id_from_location(sid, loc, prefer_facility=True) or "").strip()

    world_nodes = list(db.get_session_world_nodes(sid) or []) if sid > 0 else []
    current_node: dict[str, Any] | None = None
    if current_node_id:
        current_node = next(
            (dict(n) for n in world_nodes if isinstance(n, dict) and str(n.get("node_id") or "").strip() == current_node_id),
            None,
        )
        if current_node is None and sid > 0:
            fetched = db.get_world_node(sid, current_node_id)
            if isinstance(fetched, dict):
                current_node = dict(fetched)

    roster_rows = list(db.get_world_roster(sid, include_legacy_rosters=False) or []) if sid > 0 else []
    vendors = list(
        resolve_node_vendors(
            sid,
            session=session,
            current_node=current_node,
            world_nodes=world_nodes,
            roster_rows=roster_rows,
            current_day=cur_day,
            current_minute=cur_min,
            turn_number=turn_no,
            scen_key=scen_key,
            lang=lang,
            user_id=user_id,
        )
        or ()
    )

    from content.scenario_data import is_anomalous_incursions_scenario as _is_anom_scen

    if _is_anom_scen(scen_key):
        filtered_vendors: list[VendorDescriptor] = []
        for v in vendors:
            if v.vendor_kind == "stall" and v.primary_merchant_type in ("spellbook_merchant", "magic_merchant"):
                continue
            filtered_vendors.append(v)
        vendors = filtered_vendors

    # Preserve compatibility for legacy no-node test harnesses that monkeypatch evaluate_shop_staff_availability.
    if current_node is None and not world_nodes:
        req_clean_mt = str(req_merchant_type or merchant_blob.get("merchant_type") or "").strip()
        avail_override = evaluate_shop_staff_availability(
            sid,
            location_str=loc,
            merchant_type=req_clean_mt,
            is_phone_shop=False,
            scen_key=scen_key,
            current_day=cur_day,
            current_minute=cur_min,
            turn_number=turn_no,
            lang=lang,
        )
        if isinstance(avail_override, dict):
            ov_open = bool(avail_override.get("available"))
            ov_staff = avail_override.get("staff_npc") if isinstance(avail_override.get("staff_npc"), dict) else {}
            ov_reason = "" if ov_open else str(avail_override.get("reason") or "off_shift")
            ov_msg = "" if ov_open else str(avail_override.get("reason_message") or "")
            if not vendors and ov_open and (merchant_blob.get("stock") or req_clean_mt):
                fb_mt = req_clean_mt or "general_merchant"
                fb_arch = MERCHANT_ARCHETYPES.get(fb_mt) or {}
                vendors = [
                    VendorDescriptor(
                        vendor_key="primary",
                        vendor_kind="primary",
                        merchant_types=(fb_mt,),
                        primary_merchant_type=fb_mt,
                        display_name=str(merchant_blob.get("flavor_name") or ov_staff.get("name") or fb_arch.get("title") or "Merchant"),
                        subtitle=str(fb_arch.get("title") or "Merchant"),
                        emoji=str(fb_arch.get("emoji") or "🛍️"),
                        clerk_npc_id=str(ov_staff.get("npc_id") or ""),
                        clerk_name=str(ov_staff.get("name") or merchant_blob.get("flavor_name") or ""),
                        clerk_role=str(ov_staff.get("role") or ""),
                        shift_label="Day Shift",
                        hours_summary="08:00–18:00",
                        is_open=True,
                        closed_reason="",
                        closed_message="",
                        commerce_tier=resolve_venue_commerce_tier(None, location_str=loc, scen_key=scen_key, merchant_types=(fb_mt,)),
                        in_person_only=bool(fb_arch.get("in_person_only")),
                        is_multi_stall=False,
                        home_spirit_court=str(SPIRIT_COURT_MERCHANT_HOME_COURT.get(fb_mt) or ""),
                        faction_id="",
                        faction_archetype="",
                    )
                ]
            elif vendors:
                v0 = vendors[0]
                vendors[0] = VendorDescriptor(
                    vendor_key=v0.vendor_key,
                    vendor_kind=v0.vendor_kind,
                    merchant_types=v0.merchant_types,
                    primary_merchant_type=v0.primary_merchant_type,
                    display_name=str(merchant_blob.get("flavor_name") or v0.display_name),
                    subtitle=v0.subtitle,
                    emoji=v0.emoji,
                    clerk_npc_id=str(ov_staff.get("npc_id") or v0.clerk_npc_id),
                    clerk_name=str(ov_staff.get("name") or v0.clerk_name),
                    clerk_role=str(ov_staff.get("role") or v0.clerk_role),
                    shift_label=v0.shift_label,
                    hours_summary=v0.hours_summary,
                    is_open=ov_open,
                    closed_reason=ov_reason,
                    closed_message=ov_msg,
                    commerce_tier=v0.commerce_tier,
                    in_person_only=v0.in_person_only,
                    is_multi_stall=v0.is_multi_stall,
                    home_spirit_court=v0.home_spirit_court,
                    faction_id=v0.faction_id,
                    faction_archetype=v0.faction_archetype,
                )

    selected = _match_vendor_request(
        vendors,
        req_vendor_key=req_vendor_key,
        req_merchant_type=req_merchant_type,
        merchant_blob=merchant_blob,
    )
    nearby_shops = (
        resolve_nearby_district_shops(
            sid,
            current_node=current_node,
            world_nodes=world_nodes,
            roster_rows=roster_rows,
            current_day=cur_day,
            current_minute=cur_min,
            scen_key=scen_key,
            lang=lang,
        )
        if current_node is not None
        else []
    )
    clerk_row = None
    if selected is not None and selected.clerk_npc_id:
        clerk_row = next(
            (r for r in roster_rows if str(r.get("npc_id") or "").strip() == selected.clerk_npc_id),
            None,
        )
    return {
        "current_node_id": current_node_id,
        "current_node": current_node,
        "vendors": vendors,
        "selected": selected,
        "nearby_shops": nearby_shops,
        "roster_rows": roster_rows,
        "clerk_row": clerk_row,
        "loc": loc,
        "scen_key": scen_key,
        "cur_day": cur_day,
        "cur_min": cur_min,
        "turn_no": turn_no,
    }


def _load_or_import_shop_row_sync(
    session_id: int,
    storage_node_id: str,
    vendor_key: str,
    merchant_blob: dict[str, Any],
    *,
    current_turn: int,
    is_phone_shop: bool = False,
    store_mode: str = "",
) -> dict[str, Any] | None:
    row = db.get_session_shop(session_id, storage_node_id, vendor_key)
    if row is None:
        row = db.import_legacy_merchant_json_if_needed(
            session_id,
            storage_node_id,
            vendor_key,
            merchant_blob,
            current_turn=current_turn,
        )
        if (
            row is not None
            and int(row.get("restock_day") or 0) <= 0
            and row.get("stock")
            and "restock_day" not in (merchant_blob or {})
        ):
            row = db.upsert_session_shop(
                session_id,
                storage_node_id,
                vendor_key,
                {"restock_day": 1},
            )
    if row is None and not is_phone_shop and vendor_key == "primary" and isinstance(merchant_blob, dict):
        legacy_stock = merchant_blob.get("stock")
        active_sk = str(merchant_blob.get("active_store_key") or "").strip()
        if isinstance(legacy_stock, list) and legacy_stock and not active_sk:
            row = db.upsert_session_shop(
                session_id,
                storage_node_id,
                vendor_key,
                {
                    "merchant_types": [str(merchant_blob.get("merchant_type") or "general_merchant")],
                    "commerce_tier": str(merchant_blob.get("commerce_tier") or "local"),
                    "created_turn": max(0, int(current_turn or 0)),
                    "restock_day": max(0, int(merchant_blob.get("restock_day") or 1)),
                    "restock_minute": int(merchant_blob.get("restock_minute") or 0),
                    "festival_shop_sig": str(merchant_blob.get("festival_shop_sig") or ""),
                    "stock": list(legacy_stock),
                    "haggle_attempts": int(merchant_blob.get("haggle_attempts") or 0),
                    "haggle_discount_pct": int(merchant_blob.get("discount_pct") or 0),
                    "haggle_locked_today": bool(merchant_blob.get("haggle_locked_today")),
                    "pricing_meta": {
                        "intro_narrative": str(merchant_blob.get("intro_narrative") or merchant_blob.get("flavor_description") or ""),
                        "flavor_name": str(merchant_blob.get("flavor_name") or ""),
                        "is_festival_discounted_shop": bool(merchant_blob.get("is_festival_discounted_shop")),
                        "festival_discount_multiplier": float(merchant_blob.get("festival_discount_multiplier") or 1.0),
                        "is_friend_discounted_shop": bool(merchant_blob.get("is_friend_discounted_shop")),
                        "friend_clerk_multiplier": float(merchant_blob.get("friend_clerk_multiplier") or 1.0),
                        "unbaked_pricing": bool(merchant_blob.get("unbaked_pricing")),
                    },
                },
            )
    if row is None and is_phone_shop and isinstance(merchant_blob, dict):
        field = "school_mart_stock" if store_mode == STORE_MODE_SCHOOL_MART else "phone_stock"
        legacy_phone = merchant_blob.get(field)
        if isinstance(legacy_phone, list) and legacy_phone and not is_legacy_flat_phone_stock(legacy_phone):
            row = db.upsert_session_shop(
                session_id,
                storage_node_id,
                vendor_key,
                {
                    "merchant_types": [vendor_key],
                    "commerce_tier": "local",
                    "created_turn": max(0, int(current_turn or 0)),
                    "restock_day": max(1, int(merchant_blob.get("restock_day") or 1)),
                    "stock": list(legacy_phone),
                    "pricing_meta": {"unbaked_pricing": True},
                },
            )
    return row


def _sync_thin_merchant_mirror_sync(
    session_id: int,
    existing_merchant: dict[str, Any],
    *,
    available: bool,
    vendor: VendorDescriptor | None,
    flavor_name: str = "",
    flavor_description: str = "",
    restock_day: int | None = None,
) -> None:
    """Update only thin encounter mirror fields without clobbering legacy catalogues/refresh nonce."""
    mirror = dict(existing_merchant or {})
    mirror["available"] = bool(available)
    if vendor is not None:
        mirror["active_vendor_key"] = vendor.vendor_key
        mirror["merchant_type"] = vendor.primary_merchant_type
        mirror["is_faction_quartermaster"] = bool(vendor.vendor_kind == "quartermaster")
        if vendor.vendor_kind == "quartermaster" and vendor.faction_archetype:
            mirror["quartermaster_faction_arch"] = vendor.faction_archetype
        elif vendor.vendor_kind != "quartermaster":
            mirror.pop("quartermaster_faction_arch", None)
        mirror["in_person_only"] = bool(vendor.in_person_only)
    if flavor_name:
        mirror["flavor_name"] = flavor_name
    if flavor_description:
        mirror["flavor_description"] = flavor_description
    if restock_day is not None:
        mirror["restock_day"] = int(restock_day)
    mirror["is_phone_shop"] = False
    db.save_merchant_state(session_id, mirror)


def _resolve_clerk_affinity_and_social_sync(
    session_id: int,
    character_id: int,
    vendor: VendorDescriptor | None,
) -> tuple[int, list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Fetch met contacts, discovered likes, and active clerk affinity inside one ReadUnitOfWork."""
    with db.ReadUnitOfWork():
        contacts = list(
            db.get_contacts(
                session_id,
                character_id=character_id,
                resolve_relations=False,
                ensure_scene=False,
            )
            or ()
        )
        npc_ids = [
            str(c.get("npc_id") or "").strip()
            for c in contacts
            if isinstance(c, dict) and str(c.get("npc_id") or "").strip()
        ]
        disc_map = (
            db.get_contact_dossier_discoveries_batch(session_id, character_id, npc_ids)
            if npc_ids
            else {}
        )
    clerk_aff = 0
    if vendor is not None and (vendor.clerk_npc_id or vendor.clerk_name):
        c_nid = vendor.clerk_npc_id.strip().lower()
        c_nm = vendor.clerk_name.strip().lower()
        matched = next(
            (
                c for c in contacts
                if isinstance(c, dict)
                and (
                    (c_nid and str(c.get("npc_id") or "").strip().lower() == c_nid)
                    or (c_nm and str(c.get("name") or "").strip().lower() == c_nm)
                )
            ),
            None,
        )
        if isinstance(matched, dict) and matched.get("relationship_score") is not None:
            try:
                clerk_aff = int(matched.get("relationship_score") or 0)
            except (TypeError, ValueError):
                clerk_aff = 0
    return clerk_aff, contacts, disc_map


def _filter_buyback_for_player(
    entries: list[dict[str, Any]] | None,
    user_id: int,
    character_id: int,
) -> list[dict[str, Any]]:
    uid = int(user_id)
    cid = int(character_id)
    out: list[dict[str, Any]] = []
    for entry in entries or ():
        if not isinstance(entry, dict):
            continue
        try:
            e_uid = int(entry.get("seller_user_id"))
            e_cid = int(entry.get("seller_character_id"))
        except (TypeError, ValueError):
            continue
        if e_uid == uid and e_cid == cid:
            out.append(dict(entry))
    return out


def _attach_unbaked_spirit_and_pricing_ctx(
    session_id: int,
    shop_ctx: dict[str, Any],
    pricing_meta: dict[str, Any],
    *,
    vendor: VendorDescriptor | None,
    is_phone_shop: bool,
    store_mode: str,
) -> dict[str, Any]:
    out = dict(shop_ctx or {})
    if is_phone_shop:
        out["is_phone_shop"] = True
        out["store_mode"] = store_mode
        if store_mode == STORE_MODE_SCHOOL_MART:
            out["is_school_mart"] = True
            out["student_discount_pct"] = SCHOOL_MART_STUDENT_DISCOUNT_PCT
            out["student_discount_applied"] = True
            out["delivery_markup_mult"] = 1.0
        else:
            out["is_online_general"] = True
            out["delivery_markup_mult"] = ONLINE_GENERAL_DELIVERY_MULT
        fest_raw = pricing_meta.get("festival_discount_multiplier")
        if fest_raw is not None:
            out["festival_discount_multiplier"] = float(fest_raw)
        return out

    is_unbaked = bool(pricing_meta.get("unbaked_pricing"))
    if is_unbaked:
        fest_m = float(pricing_meta.get("festival_discount_multiplier") if pricing_meta.get("festival_discount_multiplier") is not None else 1.0)
        clerk_m = float(pricing_meta.get("friend_clerk_multiplier") if pricing_meta.get("friend_clerk_multiplier") is not None else 1.0)
        out["festival_discount_multiplier"] = fest_m
        out["friend_clerk_multiplier"] = clerk_m
        if fest_m < 1.0 and not out.get("is_monastic_free_shop"):
            out["is_festival_discounted_shop"] = True
        if clerk_m < 1.0:
            out["is_friend_discounted_shop"] = True
        if vendor is not None and vendor.home_spirit_court and session_id > 0:
            from mechanics.world.locations import get_spirit_court_discount_multiplier

            out["spirit_court_multiplier"] = float(
                get_spirit_court_discount_multiplier(session_id, vendor.home_spirit_court) or 1.0
            )
    return out


def _prepare_stock_rows_for_pricing(
    raw_stock: list[dict[str, Any]],
    pricing_meta: dict[str, Any],
) -> list[dict[str, Any]]:
    is_unbaked = bool(pricing_meta.get("unbaked_pricing"))
    out: list[dict[str, Any]] = []
    for item in raw_stock or ():
        if not isinstance(item, dict) or not str(item.get("name") or "").strip() or _stock_item_qty(item) <= 0:
            continue
        row = dict(item)
        if is_unbaked and "unbaked_pricing" not in row:
            row["unbaked_pricing"] = True
        out.append(row)
    return out


def _annotate_shop_response_stock(
    raw_stock: list[dict[str, Any]],
    *,
    char: dict[str, Any] | None,
    eq_map: dict[str, Any],
    shop_ctx: dict[str, Any],
    pricing_meta: dict[str, Any],
    cha_disc: int,
    haggle_disc: int,
    loyalty_disc: int,
    patronage_rank: int,
    learned_spell_ids: set[str],
    is_phone_shop: bool,
    store_mode: str,
    scen_key: str,
    session_id: int,
    storage_node_id: str,
    vendor_key: str,
    restock_day: int,
    contacts: list[dict[str, Any]],
    disc_likes_by_cid: dict[str, list[dict[str, Any]]],
    bestiary_records: list[dict[str, Any]],
    ui_lang: str,
) -> list[dict[str, Any]]:
    prepared = _prepare_stock_rows_for_pricing(raw_stock, pricing_meta)
    eq_items = [dict(v) for v in (eq_map or {}).values() if isinstance(v, dict)]
    if is_phone_shop and store_mode == STORE_MODE_SCHOOL_MART:
        bundle_disc = min(40, SCHOOL_MART_STUDENT_DISCOUNT_PCT + cha_disc)
        stock = annotate_shop_stock(
            prepared,
            char=char,
            equipped_items=eq_items,
            shop_ctx=shop_ctx,
            discount_pct=bundle_disc,
            loyalty_disc_pct=0,
            haggle_disc_pct=0,
            patronage_rank=0,
            cha_disc_pct=None,
            learned_spell_ids=learned_spell_ids,
            is_phone_shop=True,
            store_mode=STORE_MODE_SCHOOL_MART,
            scen_key=scen_key,
            session_id=session_id,
            node_id=storage_node_id,
            vendor_key=vendor_key,
            restock_day=restock_day,
        )
    elif is_phone_shop:
        stock = annotate_shop_stock(
            prepared,
            char=char,
            equipped_items=eq_items,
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
            session_id=session_id,
            node_id=storage_node_id,
            vendor_key=vendor_key,
            restock_day=restock_day,
        )
    else:
        total_disc = min(40, cha_disc + haggle_disc + loyalty_disc)
        stock = annotate_shop_stock(
            prepared,
            char=char,
            equipped_items=eq_items,
            shop_ctx=shop_ctx,
            discount_pct=total_disc,
            loyalty_disc_pct=loyalty_disc,
            haggle_disc_pct=haggle_disc,
            patronage_rank=patronage_rank,
            cha_disc_pct=cha_disc,
            learned_spell_ids=learned_spell_ids,
            is_phone_shop=False,
            store_mode="",
            scen_key=scen_key,
            session_id=session_id,
            node_id=storage_node_id,
            vendor_key=vendor_key,
            restock_day=restock_day,
        )

    eff_combat = bool(scenario_data.is_combat_enabled(scen_key)) and not (
        is_phone_shop and store_mode == STORE_MODE_SCHOOL_MART
    )
    badge_txt = shop_ctx.get("pricing_badge")
    for row in stock:
        if row.get("tier") not in (1, 2, 3):
            row["tier"] = _resolve_item_tier(row)
        if badge_txt:
            row["faction_pricing_badge"] = badge_txt
        if is_phone_shop and not row.get("badges"):
            row["badges"] = compute_phone_item_badges(
                row,
                scenario=scen_key,
                is_combat_enabled=eff_combat,
            )
    attach_social_hints(
        stock,
        contacts=contacts,
        discovered_likes_by_contact=disc_likes_by_cid,
        lang=ui_lang,
    )
    attach_bestiary_prep_hints(
        stock,
        bestiary_records=bestiary_records,
        is_combat_enabled=eff_combat,
        lang=ui_lang,
    )
    return stock


def _resolve_ui_lang(char: dict[str, Any] | None, session: dict[str, Any], user_settings: dict[str, Any] | None) -> str:
    return str(
        (user_settings or {}).get("ui_language")
        or (user_settings or {}).get("language")
        or session.get("ui_language")
        or session.get("language")
        or (char or {}).get("language")
        or "en"
    ).strip().lower()[:2] or "en"


def _maybe_record_milestone_memory_sync(
    session_id: int,
    session: dict[str, Any],
    vendor: VendorDescriptor | None,
    pricing_meta: dict[str, Any],
    *,
    is_phone_shop: bool,
    old_rank: int,
    new_rank: int,
    has_patronage: bool,
    cur_day: int,
    char_name: str,
    event_kind: str = "",
    item_name: str = "",
    is_high_tier_purchase: bool = False,
) -> dict[str, Any]:
    """Emit deduplicated milestone `npc_memories` at `turn_index = turn_count + 1` inside caller's UoW."""
    meta = dict(pricing_meta or {})
    if is_phone_shop or vendor is None or not vendor.clerk_name or vendor.vendor_kind == "festival":
        return meta
    recorded = dict(meta.get("memory_milestones") or {})
    turn_idx = max(1, int(session.get("turn_count") or 0) + 1)
    changed = False

    if has_patronage and new_rank >= 2 and old_rank < new_rank:
        m_key = f"rank:{new_rank}"
        if m_key not in recorded:
            rank_word = "VIP" if new_rank >= 3 else "valued regular"
            db.add_npc_memory(
                session_id,
                vendor.clerk_name,
                turn_idx,
                f"{char_name} became a {rank_word} patron at the counter.",
                sentiment_delta=1,
                importance=2,
            )
            recorded[m_key] = cur_day
            changed = True

    if is_high_tier_purchase and item_name:
        m_key = f"q4:{cur_day}:{item_name.strip().lower()}"
        if m_key not in recorded:
            db.add_npc_memory(
                session_id,
                vendor.clerk_name,
                turn_idx,
                f"{char_name} commissioned the signature piece {item_name}.",
                sentiment_delta=1,
                importance=2,
            )
            recorded[m_key] = cur_day
            changed = True

    if event_kind == "crit_fail":
        m_key = f"crit_fail:{cur_day}:{vendor.vendor_key}"
        if m_key not in recorded:
            db.add_npc_memory(
                session_id,
                vendor.clerk_name,
                turn_idx,
                f"{char_name} pushed bargaining too far and offended the counter.",
                sentiment_delta=-1,
                importance=1,
            )
            recorded[m_key] = cur_day
            changed = True

    if changed:
        meta["memory_milestones"] = recorded
    return meta


def _is_signature_tier_item(item: dict[str, Any]) -> bool:
    meta = extract_item_envelope(item)
    q_tier = str(item.get("quality_tier") or meta.get("quality_tier") or "").strip().lower()
    e_tier = str(item.get("enchantment_tier") or meta.get("enchantment_tier") or "").strip().lower()
    anom_grade = item.get("anomalous_grade") if item.get("anomalous_grade") is not None else meta.get("anomalous_grade")
    if q_tier == "masterwork" or e_tier == "mythic":
        return True
    try:
        return int(anom_grade) == 1
    except (TypeError, ValueError):
        return False


def _extract_spellbook_spell_id(item: dict[str, Any]) -> str:
    if not _is_spellbook(item):
        return ""
    meta = _extract_embedded_envelope_meta(item)
    sp_id = str(item.get("spell_id") or meta.get("spell_id") or "").strip()
    if sp_id:
        return sp_id
    name = str(item.get("name") or "")
    if ":" in name:
        from mechanics.magic.spells import get_all_spells

        sp_name_q = name.split(":", 1)[1].strip().lower()
        for sid, sdef in get_all_spells().items():
            if str((sdef or {}).get("name") or "").strip().lower() == sp_name_q:
                return str(sid)
    return ""


def _build_quick_action_metadata(
    item_dict: dict[str, Any],
    *,
    quantity: int,
    eq_map: dict[str, Any],
    scen_key: str,
    gender: str,
    is_child: bool,
) -> dict[str, Any]:
    eq_meta = parse_equipment_metadata(item_dict)
    valid_slots = _resolve_valid_slots(
        item_dict,
        eq_meta,
        scenario=scen_key,
        gender=gender,
        is_child=is_child,
    )
    quick_equip_eligible = False
    quick_equip_slot = ""
    quick_equip_is_swap = False
    if int(quantity) == 1 and valid_slots:
        quick_equip_eligible = True
        first_empty = next((s for s in valid_slots if not isinstance((eq_map or {}).get(s), dict)), None)
        if first_empty:
            quick_equip_slot = first_empty
            quick_equip_is_swap = False
        else:
            quick_equip_slot = valid_slots[0]
            quick_equip_is_swap = True

    quick_belt_eligible = False
    quick_belt_pin_key = ""
    if is_combat_quick_belt_consumable(item_dict) or bool(parse_consumable_metadata(item_dict)):
        pin_key = canonicalize_quick_belt_pin_key(item_dict)
        if pin_key:
            quick_belt_eligible = True
            quick_belt_pin_key = pin_key
    return {
        "quick_equip_eligible": quick_equip_eligible,
        "quick_equip_slot": quick_equip_slot,
        "quick_equip_is_swap": quick_equip_is_swap,
        "quick_belt_eligible": quick_belt_eligible,
        "quick_belt_pin_key": quick_belt_pin_key,
    }


def _check_merchant_room_blocks(session: dict[str, Any]) -> None:
    from mechanics.combat.simulation_room import is_session_in_combat_sim
    from mechanics.intimacy.desire_room import is_session_in_desire_room

    if is_session_in_combat_sim(session):
        from localization import get_combat_sim_text

        _sim_lang = str(session.get("narration_language") or session.get("language") or "en")
        raise HTTPException(status_code=400, detail=get_combat_sim_text("blocked_commerce", _sim_lang))
    if is_session_in_desire_room(session):
        from localization import get_desire_room_text

        _des_lang = str(session.get("narration_language") or session.get("language") or "en")
        raise HTTPException(status_code=400, detail=get_desire_room_text("blocked_commerce", _des_lang))


def _resolve_active_weather_and_events_sync(session_id: int, session: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]], list[dict[str, Any]]]:
    weather = session.get("weather_state") if isinstance(session.get("weather_state"), dict) else None
    macro_events: list[dict[str, Any]] = []
    spirit_events: list[dict[str, Any]] = []
    if session_id > 0:
        from mechanics.world.events.spirit_realm_events import get_active_spirit_events

        with db.ReadUnitOfWork():
            macro_events = list(
                db.get_world_events(session_id, entity_type="macro_event", include_hidden=False, statuses=("active",)) or ()
            )
            spirit_events = list(get_active_spirit_events(session_id) or ())
    return weather, macro_events, spirit_events


def _check_casualty_replacement_sync(
    session_id: int,
    storage_node_id: str,
    vendor_key: str,
    shop_row: dict[str, Any],
    clerk_row: dict[str, Any] | None,
    has_patronage: bool,
) -> dict[str, Any]:
    if not has_patronage or not isinstance(clerk_row, dict):
        return shop_row
    binfo = clerk_row.get("basic_info") if isinstance(clerk_row.get("basic_info"), dict) else {}
    is_rep = (
        str(clerk_row.get("origin") or "").strip().lower() == "replacement_hire"
        or bool(binfo.get("is_replacement_hire"))
    )
    if not is_rep:
        return shop_row
    rep_id = str(clerk_row.get("npc_id") or "").strip()
    new_pts, new_meta, changed = apply_casualty_replacement_patronage_decay(
        int(shop_row.get("patronage_points") or 0),
        shop_row.get("pricing_meta"),
        replacement_npc_id=rep_id,
    )
    if not changed:
        return shop_row
    return db.upsert_session_shop(
        session_id,
        storage_node_id,
        vendor_key,
        {"patronage_points": new_pts, "pricing_meta": new_meta},
    )


def _needs_shop_restock(
    shop_row: dict[str, Any] | None,
    *,
    cur_day: int,
    fest_shop_sig: str,
    is_phone_shop: bool,
    store_mode: str,
) -> bool:
    if shop_row is None:
        return True
    saved_day = int(shop_row.get("restock_day") or 0)
    if saved_day <= 0 or saved_day < cur_day:
        return True
    if is_phone_shop and store_mode == STORE_MODE_ONLINE_GENERAL and is_legacy_flat_phone_stock(shop_row.get("stock")):
        return True
    if not is_phone_shop and fest_shop_sig:
        saved_sig = str(shop_row.get("festival_shop_sig") or "")
        if saved_sig and saved_sig != fest_shop_sig:
            return True
    return False


def _enforce_spatial_for_mutation(
    spatial: dict[str, Any],
    *,
    ui_lang: str,
) -> VendorDescriptor:
    vendor: VendorDescriptor | None = spatial.get("selected")
    if vendor is None:
        raise HTTPException(
            status_code=400,
            detail=localization.get_merchant_ui_label("closed_mutating_rejected", ui_lang),
        )
    if not vendor.is_open:
        if str(vendor.closed_reason or "").strip().lower() in (
            "faction_access_denied",
            "faction_restricted",
            "faction_blacklist",
            "blacklisted",
        ):
            raise HTTPException(
                status_code=403,
                detail=vendor.closed_message or "Access denied to this faction store.",
            )
        raise HTTPException(
            status_code=400,
            detail=vendor.closed_message or localization.get_merchant_ui_label("closed_mutating_rejected", ui_lang),
        )
    return vendor


def _vendor_scoped_session(
    session: dict[str, Any],
    vendor: VendorDescriptor | None,
    *,
    is_phone_shop: bool = False,
) -> dict[str, Any]:
    """Return a shallow session copy whose `merchant` strictly matches `vendor` (prevents stale QM bleed)."""
    scoped = dict(session)
    m = dict(session.get("merchant") or {})
    if is_phone_shop:
        m["is_phone_shop"] = True
        m["is_faction_quartermaster"] = False
        m.pop("quartermaster_faction_arch", None)
    elif vendor is not None and vendor.vendor_kind == "quartermaster":
        m["is_phone_shop"] = False
        m["is_faction_quartermaster"] = True
        if vendor.faction_archetype:
            m["quartermaster_faction_arch"] = vendor.faction_archetype
        else:
            m.pop("quartermaster_faction_arch", None)
        m["active_vendor_key"] = vendor.vendor_key
        m["active_store_key"] = vendor.vendor_key
    else:
        m["is_phone_shop"] = False
        m["is_faction_quartermaster"] = False
        m.pop("quartermaster_faction_arch", None)
        if vendor is not None:
            m["active_vendor_key"] = vendor.vendor_key
            m["active_store_key"] = vendor.vendor_key
        else:
            m.pop("active_vendor_key", None)
            m.pop("active_store_key", None)
    scoped["merchant"] = m
    return scoped


def _effective_haggle_state(shop_row: dict[str, Any] | None, cur_day: int) -> tuple[int, int, bool]:
    """Return `(attempts, discount_pct, locked_today)` scoped strictly to `pricing_meta['haggle_day']` (fallback `restock_day`)."""
    if shop_row is None:
        return 0, 0, False
    pmeta = shop_row.get("pricing_meta") if isinstance(shop_row.get("pricing_meta"), dict) else {}
    h_day_raw = pmeta.get("haggle_day")
    if h_day_raw is not None:
        try:
            h_day = int(h_day_raw)
        except (TypeError, ValueError):
            h_day = 0
    else:
        h_day = int(shop_row.get("restock_day") or 0)
    if h_day != int(cur_day):
        return 0, 0, False
    return (
        int(shop_row.get("haggle_attempts") or 0),
        int(shop_row.get("haggle_discount_pct") or 0),
        bool(shop_row.get("haggle_locked_today")),
    )


def _active_day_buyback(shop_row: dict[str, Any] | None, cur_day: int) -> list[dict[str, Any]]:
    """Keep only Buyback entries sold on `cur_day` (survives stale `restock_day < cur_day` GET restocks)."""
    if shop_row is None:
        return []
    out: list[dict[str, Any]] = []
    for entry in (shop_row.get("buyback") or ()):
        if not isinstance(entry, dict):
            continue
        try:
            sold_day = int(entry.get("sold_day") or 0)
        except (TypeError, ValueError):
            sold_day = 0
        if sold_day == int(cur_day):
            out.append(dict(entry))
    return out


@router.get("/api/merchant/{session_id}")
async def get_merchant_shop(
    session_id: int,
    user_id: int = Query(...),
    vendor_key: str | None = Query(None),
    merchant_type: str | None = Query(None),
    is_phone_shop: bool = Query(False),
    store_mode: str | None = Query(None),
    request: Request = None,
):
    """Fetches or generates the spatially validated merchant shop (or Smartphone E-Shop) with patronage, hints, and buyback."""
    if int(user_id) <= 0 or int(session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    session, _ = await verify_session_participant(request, session_id, user_id)
    if is_phone_shop:
        await ensure_realm_comms_available(session_id, session=session)

    char = await _get_session_character(user_id, session_id)
    if not char:
        raise HTTPException(status_code=404, detail="Character not found")

    m_set_uid = int(char.get("user_id") or user_id)
    m_u_set = (await adb(db.get_settings, m_set_uid) or {}) if m_set_uid else {}
    ui_lang = _resolve_ui_lang(char, session, m_u_set)
    cur_day = max(1, int(session.get("current_day", 1) or 1))
    cur_min = int(480 if session.get("current_minute") is None else session.get("current_minute")) % 1440
    loc = str(session.get("current_location") or "")
    scen_key = str(session.get("scenario") or "fantasy")
    merchant_blob = dict(session.get("merchant") or {})
    player_profile = resolve_player_age_profile(session, char)
    is_student = bool(player_profile.get("is_student"))
    in_combat = bool(session.get("in_combat") or is_in_combat(session))
    char_id = int(char["id"])

    effective_store_mode = ""
    vendor: VendorDescriptor | None = None
    co_located: list[VendorDescriptor] = []
    nearby_shops: list[dict[str, Any]] = []
    current_node: dict[str, Any] | None = None
    clerk_row: dict[str, Any] | None = None
    storage_node_id = _PHONE_NODE_ID
    active_vendor_key = ""

    if is_phone_shop:
        if is_school_mart_requested(store_mode) and not is_student:
            raise HTTPException(status_code=403, detail="SchoolMart student store is only available to student characters.")
        effective_store_mode = normalize_phone_store_mode(store_mode, is_student=is_student)
        if _is_in_person_only_phone_request(merchant_type, merchant_blob):
            raise HTTPException(
                status_code=403,
                detail="Sanctuary spirit merchants trade strictly in person and never accept remote Smartphone E-Shop orders.",
            )
        active_vendor_key = effective_store_mode
        storage_node_id = _PHONE_NODE_ID
    else:
        try:
            spatial = await adb(
                _resolve_physical_spatial_state_sync,
                session_id,
                session,
                user_id,
                req_vendor_key=vendor_key,
                req_merchant_type=merchant_type,
                lang=ui_lang,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        vendor = spatial["selected"]
        co_located = list(spatial["vendors"] or [])
        nearby_shops = list(spatial["nearby_shops"] or [])
        current_node = spatial["current_node"]
        clerk_row = spatial["clerk_row"]
        active_vendor_key = vendor.vendor_key if vendor is not None else ""
        storage_node_id = _resolve_storage_node_id(
            vendor,
            str(spatial["current_node_id"] or ""),
            loc,
            is_phone_shop=False,
        )

    m_type = (
        ("school_mart" if effective_store_mode == STORE_MODE_SCHOOL_MART else "online_merchant")
        if is_phone_shop
        else (vendor.primary_merchant_type if vendor is not None else "general_merchant")
    )
    caps = _vendor_caps(
        vendor,
        is_phone_shop=is_phone_shop,
        store_mode=effective_store_mode,
        loc=loc,
        node=current_node,
    )
    scoped_session = _vendor_scoped_session(session, vendor, is_phone_shop=is_phone_shop)
    pre_shop_ctx = await adb(get_anomalous_shop_faction_context, scoped_session, loc, is_phone_shop, user_id)
    if not pre_shop_ctx.get("allowed", True):
        raise HTTPException(status_code=403, detail=pre_shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")

    cal_sig_ctx = await adb(
        _resolve_shop_calendar_context,
        session,
        scen_key,
        [(dict(char), [])],
        store_kind=(effective_store_mode if is_phone_shop else "merchant"),
    )
    fest_shop_sig = str((cal_sig_ctx or {}).get("festival_shop_sig") or "")
    is_shop_open = True if is_phone_shop else bool(vendor is not None and vendor.is_open)
    shop_closed_reason = "" if is_shop_open else (vendor.closed_reason if vendor is not None else "no_merchant")
    closed_message = (
        ""
        if is_shop_open
        else (
            vendor.closed_message
            if (vendor is not None and vendor.closed_message)
            else localization.get_merchant_ui_label("closed_no_staff", ui_lang)
        )
    )
    hours_summary = "Open 24h" if is_phone_shop else (vendor.hours_summary if vendor is not None else "")

    def _load_shop_read_bundle() -> tuple[dict[str, Any] | None, int, list[dict[str, Any]], dict[str, list[dict[str, Any]]], list[dict[str, Any]], set[str], dict[str, Any], list[dict[str, Any]]]:
        row = (
            _load_or_import_shop_row_sync(
                session_id,
                storage_node_id,
                active_vendor_key,
                merchant_blob,
                current_turn=int(session.get("turn_count") or 0),
                is_phone_shop=is_phone_shop,
                store_mode=effective_store_mode,
            )
            if active_vendor_key
            else None
        )
        if row is not None and not is_phone_shop:
            row = _check_casualty_replacement_sync(
                session_id,
                storage_node_id,
                active_vendor_key,
                row,
                clerk_row,
                bool(caps["has_patronage"]),
            )
        clerk_aff, contacts, disc_map = _resolve_clerk_affinity_and_social_sync(session_id, char_id, vendor if not is_phone_shop else None)
        with db.ReadUnitOfWork():
            bestiary = list((db.get_session_bestiary_records(session_id) or {}).values())
            learned = {
                str(s).strip()
                for s in (db.get_learned_spells(user_id, char=char, character_id=char_id, session_id=session_id) or ())
                if str(s or "").strip()
            }
            eq_map = db.call_with_supported_kwargs(db.get_equipment, user_id, char=char, session_id=session_id) or {}
            inv_items = list(db.get_inventory(user_id, char=char, session_id=session_id) or ())
        return row, clerk_aff, contacts, disc_map, bestiary, learned, eq_map, inv_items

    shop_row, clerk_aff, contacts, disc_map, bestiary_records, learned_spells, cur_eq_map, inv_items = await adb(_load_shop_read_bundle)
    weather_state, macro_events, spirit_events = await adb(_resolve_active_weather_and_events_sync, session_id, session)

    needs_restock = bool(
        is_shop_open
        and active_vendor_key
        and _needs_shop_restock(
            shop_row,
            cur_day=cur_day,
            fest_shop_sig=fest_shop_sig,
            is_phone_shop=is_phone_shop,
            store_mode=effective_store_mode,
        )
    )
    if needs_restock:
        party = [(dict(char), inv_items)]
        arch_meta = MERCHANT_ARCHETYPES.get(m_type, MERCHANT_ARCHETYPES.get("general_merchant", {}))
        restock_name = (
            ("SchoolMart Campus Store" if effective_store_mode == STORE_MODE_SCHOOL_MART else "Express E-Shop Delivery")
            if is_phone_shop
            else (vendor.clerk_name or vendor.display_name if vendor is not None else str(arch_meta.get("title") or "Local Merchant"))
        )
        try:
            gen_kwargs: dict[str, Any] = {
                "party": party,
                "merchant_name": restock_name,
                "merchant_description": str(arch_meta.get("intro_template") or ""),
                "session": scoped_session,
                "is_phone_shop": is_phone_shop,
                "merchant_type": m_type,
                "commerce_tier": vendor.commerce_tier if vendor is not None else None,
                "node_id": storage_node_id,
                "vendor_key": active_vendor_key,
                "merchant_types": list(vendor.merchant_types) if vendor is not None else None,
                "learned_spell_ids": learned_spells,
                "weather_state": weather_state,
                "has_back_room": bool(caps["has_back_room"]),
            }
            if is_phone_shop:
                gen_kwargs["store_mode"] = effective_store_mode
                fb_child = bool((cal_sig_ctx or {}).get("is_child_player"))
                fb_nsfw = False if (effective_store_mode == STORE_MODE_SCHOOL_MART or fb_child) else scenario_data.is_nsfw_scenario(scen_key)
                shop_data = build_phone_store_catalog(
                    scen_key,
                    store_mode=effective_store_mode,
                    day=cur_day,
                    is_nsfw=fb_nsfw,
                    player_level=int(char.get("level", 1) or 1),
                    currency=scenario_data.get_scenario_currency(scen_key).get("name", "Credits"),
                    season=(cal_sig_ctx or {}).get("season"),
                    active_festival_ids=(cal_sig_ctx or {}).get("active_festival_ids"),
                    eve_festival_ids=(cal_sig_ctx or {}).get("eve_festival_ids"),
                    is_furry=(cal_sig_ctx or {}).get("is_furry"),
                    lang=ui_lang,
                    shop_cache_bust_token=str((cal_sig_ctx or {}).get("shop_cache_bust_token") or ""),
                    season_length=session.get("season_length"),
                    calendar_state=(
                        session.get("calendar_state")
                        if isinstance(session.get("calendar_state"), dict)
                        else session.get("calendar_state_json")
                    ),
                    is_child_player=fb_child,
                    learned_spell_ids=learned_spells,
                )
            else:
                shop_data = await generate_merchant_shop(**gen_kwargs)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as exc:
            log.warning(
                "Shop generation fallback triggered (session=%s, node=%s, vendor=%s): %s",
                session_id,
                storage_node_id,
                active_vendor_key,
                exc,
            )
            shop_data = {
                "intro_narrative": str(arch_meta.get("intro_template") or "Browse wares and trade gear."),
                "stock": [
                    {"name": "Express Energy Drink", "item_type": "Drink", "description": "Restores 10 HP and 10 MP.", "price": 20, "quantity": 3, "tier": 2},
                    {"name": "Artisan Gift Box", "item_type": "Gift", "description": "A thoughtful gift for a close friend.", "price": 35, "quantity": 2, "tier": 2},
                ],
                "weather_featured_active": False,
                "unbaked_pricing": True,
            }

        prev_meta = dict((shop_row or {}).get("pricing_meta") or {})
        eff_hag_att, eff_hag_disc, eff_hag_lock = _effective_haggle_state(shop_row, cur_day)
        eff_bb_today = _active_day_buyback(shop_row, cur_day)
        pricing_meta_new = {
            **prev_meta,
            "intro_narrative": str(shop_data.get("intro_narrative") or ""),
            "weather_featured_active": bool(shop_data.get("weather_featured_active")),
            "is_festival_discounted_shop": bool(shop_data.get("is_festival_discounted_shop")),
            "festival_discount_multiplier": float(shop_data.get("festival_discount_multiplier") if shop_data.get("festival_discount_multiplier") is not None else 1.0),
            "is_friend_discounted_shop": bool(shop_data.get("is_friend_discounted_shop")),
            "friend_clerk_multiplier": float(shop_data.get("friend_clerk_multiplier") if shop_data.get("friend_clerk_multiplier") is not None else 1.0),
            "unbaked_pricing": bool(shop_data.get("unbaked_pricing", True)),
        }
        new_stock = list(shop_data.get("stock") or [])
        upsert_payload: dict[str, Any] = {
            "merchant_types": list(vendor.merchant_types) if vendor is not None else [active_vendor_key],
            "commerce_tier": str(shop_data.get("commerce_tier") or (vendor.commerce_tier if vendor is not None else "local")),
            "restock_day": cur_day,
            "restock_minute": cur_min,
            "festival_shop_sig": fest_shop_sig,
            "stock": new_stock,
            "buyback": eff_bb_today,
            "haggle_attempts": eff_hag_att,
            "haggle_discount_pct": eff_hag_disc,
            "haggle_locked_today": eff_hag_lock,
            "patronage_points": int((shop_row or {}).get("patronage_points") or 0),
            "pricing_meta": pricing_meta_new,
        }

        def _persist_restock() -> dict[str, Any]:
            with db.UnitOfWork():
                saved = db.upsert_session_shop(session_id, storage_node_id, active_vendor_key, upsert_payload)
                if not is_phone_shop and vendor is not None:
                    _sync_thin_merchant_mirror_sync(
                        session_id,
                        merchant_blob,
                        available=True,
                        vendor=vendor,
                        flavor_name=vendor.clerk_name or vendor.display_name,
                        flavor_description=str(shop_data.get("intro_narrative") or ""),
                        restock_day=cur_day,
                    )
                return saved

        shop_row = await adb(_persist_restock)
    elif (
        not is_phone_shop
        and vendor is not None
        and (
            not merchant_blob.get("active_vendor_key")
            or str(merchant_blob.get("active_vendor_key") or "") != vendor.vendor_key
            or bool(merchant_blob.get("is_faction_quartermaster")) != (vendor.vendor_kind == "quartermaster")
        )
    ):
        await adb(
            _sync_thin_merchant_mirror_sync,
            session_id,
            merchant_blob,
            available=is_shop_open,
            vendor=vendor,
            flavor_name=vendor.clerk_name or vendor.display_name,
            flavor_description=closed_message if not is_shop_open else str(((shop_row or {}).get("pricing_meta") or {}).get("intro_narrative") or ""),
            restock_day=int((shop_row or {}).get("restock_day") or cur_day),
        )

    pricing_meta = dict((shop_row or {}).get("pricing_meta") or {})
    patronage_pts = int((shop_row or {}).get("patronage_points") or 0) if (shop_row and caps["has_patronage"]) else 0
    patronage_state = compute_patronage_state(
        patronage_pts,
        clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0),
    )
    eq_items = [dict(v) for v in (cur_eq_map or {}).values() if isinstance(v, dict)]
    cha_disc = compute_charisma_discount(char, {"discount_pct": 0}, equipped_items=eq_items)
    eff_hag_att, eff_hag_disc, eff_hag_lock = _effective_haggle_state(shop_row, cur_day)
    haggle_attempts = 0 if (is_phone_shop or not caps["can_haggle"]) else eff_hag_att
    haggle_locked = False if (is_phone_shop or not caps["can_haggle"]) else eff_hag_lock
    haggle_disc = 0 if (is_phone_shop or not caps["can_haggle"]) else eff_hag_disc
    loyalty_disc = int(patronage_state["buy_discount_pct"]) if caps["has_patronage"] else 0
    pat_sell_bonus = int(patronage_state["sell_bonus_pct"]) if caps["has_patronage"] else 0
    if is_phone_shop:
        if effective_store_mode == STORE_MODE_SCHOOL_MART:
            student_discount_pct = SCHOOL_MART_STUDENT_DISCOUNT_PCT
            discount_pct = min(40, student_discount_pct + cha_disc)
            delivery_markup_pct = 0
        else:
            student_discount_pct = 0
            discount_pct = 0
            delivery_markup_pct = int(round((ONLINE_GENERAL_DELIVERY_MULT - 1.0) * 100))
    else:
        student_discount_pct = 0
        delivery_markup_pct = 0
        discount_pct = min(40, cha_disc + haggle_disc + loyalty_disc)

    shop_ctx = _attach_unbaked_spirit_and_pricing_ctx(
        session_id,
        pre_shop_ctx,
        pricing_meta,
        vendor=vendor,
        is_phone_shop=is_phone_shop,
        store_mode=effective_store_mode,
    )
    raw_stock = list((shop_row or {}).get("stock") or ()) if is_shop_open else []
    if (
        is_shop_open
        and shop_ctx.get("shop_faction_archetype") == "monastic_order"
        and shop_ctx.get("player_faction_archetype") == "monastic_order"
    ):
        raw_stock = [dict(s_it, quantity=1) if isinstance(s_it, dict) and int(s_it.get("quantity", 1) or 1) > 1 else s_it for s_it in raw_stock[:3]]
    if is_shop_open and not is_phone_shop:
        bday_bundle = await adb(
            _resolve_eligible_birthday_treat,
            session_id,
            session,
            char,
            user_id=user_id,
            merchant_type=m_type,
            location=loc,
            lang=ui_lang,
            is_phone_shop=False,
            is_shop_open=True,
        )
        if bday_bundle is not None:
            raw_stock = [bday_bundle[0], *raw_stock]

    stock = (
        _annotate_shop_response_stock(
            raw_stock,
            char=char,
            eq_map=cur_eq_map,
            shop_ctx=shop_ctx,
            pricing_meta=pricing_meta,
            cha_disc=cha_disc,
            haggle_disc=haggle_disc,
            loyalty_disc=loyalty_disc,
            patronage_rank=int(patronage_state["rank"]) if caps["has_patronage"] else 0,
            learned_spell_ids=learned_spells,
            is_phone_shop=is_phone_shop,
            store_mode=effective_store_mode,
            scen_key=scen_key,
            session_id=session_id,
            storage_node_id=storage_node_id,
            vendor_key=active_vendor_key,
            restock_day=int((shop_row or {}).get("restock_day") or cur_day),
            contacts=contacts,
            disc_likes_by_cid=disc_map,
            bestiary_records=bestiary_records,
            ui_lang=ui_lang,
        )
        if is_shop_open
        else []
    )

    is_child_shop = is_child_player_profile(session, char)
    vendor_mtypes = tuple(vendor.merchant_types) if vendor is not None else ()
    fac_arch = str(shop_ctx.get("shop_faction_archetype") or (vendor.faction_archetype if vendor is not None else "") or "")
    sellable: list[dict[str, Any]] = []
    if is_shop_open and not is_phone_shop and caps["can_sell"]:
        for it in inv_items:
            it_dict = dict(it)
            sell_price, reject_reason, resale_meta = compute_item_resale_payout(
                it_dict,
                scoped_session,
                char,
                vendor_archetypes=vendor_mtypes,
                patronage_sell_bonus_pct=pat_sell_bonus,
                faction_archetype=fac_arch,
                lang=ui_lang,
                return_meta=True,
            )
            rej_code = str(resale_meta.get("rejection_code") or "")
            if reject_reason and rej_code != "cursed_relic":
                continue
            enriched_sell = _enrich_inventory_item(
                it_dict,
                char,
                cur_eq_map,
                scenario=scen_key,
                is_child=is_child_shop,
            )
            emb_sell_meta = _extract_embedded_envelope_meta(it_dict)
            clean_sell = strip_raw_json_envelopes(enriched_sell.get("clean_effect")) or (
                strip_raw_json_envelopes(it_dict.get("effect"))
                or str(emb_sell_meta.get("description") or emb_sell_meta.get("caption") or "").strip()
                or str(it_dict.get("description") or "").strip()
                or str(it_dict.get("name") or "Item").strip()
            )
            enriched_sell["clean_effect"] = clean_sell
            enriched_sell["tier"] = _resolve_item_tier(it_dict, emb_sell_meta)
            enriched_sell["sell_price"] = 0 if rej_code == "cursed_relic" else int(sell_price)
            enriched_sell["can_sell"] = rej_code != "cursed_relic"
            enriched_sell["sell_blocked_reason"] = reject_reason if rej_code == "cursed_relic" else ""
            enriched_sell["rejection_code"] = rej_code
            enriched_sell["is_specialist"] = bool(resale_meta.get("is_specialist"))
            enriched_sell["specialty_bonus_applied"] = bool(resale_meta.get("specialty_bonus_applied"))
            enriched_sell["anti_arbitrage_capped"] = bool(resale_meta.get("anti_arbitrage_capped"))
            enriched_sell["best_buyer_hint"] = (
                None
                if (rej_code == "cursed_relic" or resale_meta.get("is_specialist"))
                else resolve_best_buyer_hint(it_dict, nearby_shops, lang=ui_lang)
            )
            sellable.append(enriched_sell)

    buyback_items = (
        _filter_buyback_for_player(_active_day_buyback(shop_row, cur_day), user_id, char_id)
        if (is_shop_open and not is_phone_shop and caps["can_buyback"])
        else []
    )
    active_evt_keys = {str(e.get("template_key") or "") for e in (spirit_events or ()) if isinstance(e, dict)}
    festival_active = bool((cal_sig_ctx or {}).get("active_festival_ids")) and not bool((cal_sig_ctx or {}).get("is_stasis"))

    if is_phone_shop:
        from mechanics.phone import get_phone_branding

        ph_brand = get_phone_branding(scen_key, session=session, is_student=is_student, language=ui_lang)
        if effective_store_mode == STORE_MODE_SCHOOL_MART:
            merchant_name = ph_brand.get("school_shop_app_name", "SchoolMart")
            merchant_desc = "Student co-op essentials with automatic -20% student discount."
        else:
            merchant_name = ph_brand.get("shop_app_name", "Online Store")
            merchant_desc = "Order food, drinks, meds, gifts, apparel, and tactical supplies for fast doorstep delivery."
        greeting = merchant_desc
        clerk_payload = None
    else:
        merchant_name = (
            vendor.display_name
            if vendor is not None
            else "Closed Counter"
        )
        merchant_desc = (
            closed_message
            if not is_shop_open
            else str(pricing_meta.get("intro_narrative") or (vendor.subtitle if vendor is not None else ""))
        )
        greeting = (
            closed_message
            if not is_shop_open
            else compose_clerk_greeting(
                vendor if vendor is not None else {},
                patronage_rank=int(patronage_state["rank"]),
                clerk_affinity=clerk_aff,
                weather_state=weather_state,
                active_events=macro_events,
                festival_active=festival_active,
                lang=ui_lang,
            )
        )
        clerk_payload = (
            {
                "npc_id": vendor.clerk_npc_id,
                "name": vendor.clerk_name,
                "role": vendor.clerk_role,
                "shift_label": vendor.shift_label,
                "affinity": clerk_aff,
                "can_talk": bool(is_shop_open and vendor.clerk_name and not in_combat),
            }
            if (vendor is not None and vendor.clerk_name)
            else None
        )

    phone_categories = (
        get_eligible_phone_store_categories(
            scen_key,
            store_mode=effective_store_mode,
            is_nsfw=scenario_data.is_nsfw_scenario(scen_key) and not is_child_shop,
        )
        if is_phone_shop
        else []
    )
    delivery_blocked_reason = (
        "Courier delivery is unavailable while in active combat."
        if (is_phone_shop and in_combat)
        else ""
    )
    workshop_profile = resolve_workshop_profile(
        m_type,
        scen_key,
        location=loc,
        is_phone_shop=is_phone_shop,
        shop_faction_archetype=shop_ctx.get("shop_faction_archetype"),
        is_faction_quartermaster=bool(vendor is not None and vendor.vendor_kind == "quartermaster"),
        is_monastic_free_shop=bool(shop_ctx.get("is_monastic_free_shop")),
        is_nsfw=scenario_data.is_nsfw_scenario(scen_key) and not is_child_shop,
        merchant_types=vendor_mtypes if vendor_mtypes else None,
        commerce_tier=vendor.commerce_tier if vendor is not None else None,
    )
    workshop_enabled_out = bool(workshop_profile.get("workshop_enabled")) if (is_shop_open and not is_phone_shop and caps["can_workshop"]) else False
    eff_fest_mult = float(pricing_meta.get("festival_discount_multiplier") if pricing_meta.get("festival_discount_multiplier") is not None else 1.0)
    if eff_fest_mult <= 0.0 or eff_fest_mult > 1.0 or bool((cal_sig_ctx or {}).get("is_stasis")):
        eff_fest_mult = 1.0
    is_spirit_market = bool(vendor is not None and (vendor.home_spirit_court or any((MERCHANT_ARCHETYPES.get(mt) or {}).get("is_night_market_stall") for mt in vendor.merchant_types)))

    return {
        "available": is_shop_open,
        "shop_closed_reason": shop_closed_reason,
        "closed_message": closed_message,
        "hours_summary": hours_summary,
        "vendor_key": active_vendor_key,
        "vendor_kind": "phone" if is_phone_shop else (vendor.vendor_kind if vendor is not None else ""),
        "commerce_tier": str((shop_row or {}).get("commerce_tier") or (vendor.commerce_tier if vendor is not None else "local")),
        "staff_keeper": "" if is_phone_shop else (vendor.clerk_name if vendor is not None else ""),
        "clerk": clerk_payload,
        "co_located_vendors": [] if is_phone_shop else [_vendor_to_dict(v) for v in co_located],
        "available_stores": [] if is_phone_shop else [_vendor_to_available_store(v) for v in co_located],
        "nearby_shops": [] if is_phone_shop else nearby_shops,
        "is_phone_shop": is_phone_shop,
        "workshop_enabled": workshop_enabled_out,
        "workshop_capabilities": dict(workshop_profile.get("capabilities") or {}),
        "capabilities": dict(caps),
        "is_night_market": is_spirit_market,
        "twin_moon_fair_active": "evt_spirit_twin_moon_fair" in active_evt_keys,
        "curio_auction_active": "evt_spirit_midnight_curio_auction" in active_evt_keys,
        "drifting_lanterns_active": "evt_spirit_drifting_lanterns" in active_evt_keys,
        "store_mode": effective_store_mode if is_phone_shop else "",
        "categories": phone_categories,
        "in_combat": in_combat,
        "delivery_blocked_reason": delivery_blocked_reason,
        "student_discount_pct": student_discount_pct,
        "delivery_markup_pct": delivery_markup_pct,
        "merchant_type": m_type,
        "merchant_types": list(vendor_mtypes) if not is_phone_shop else [m_type],
        "merchant_name": merchant_name,
        "flavor_name": merchant_name,
        "merchant_description": merchant_desc,
        "greeting": greeting,
        "weather_featured_active": bool(pricing_meta.get("weather_featured_active")),
        "patronage": patronage_state,
        "discount_pct": discount_pct,
        "haggle_discount_pct": haggle_disc,
        "haggle_attempts": haggle_attempts,
        "haggle_attempts_left": 0 if (haggle_locked or not caps["can_haggle"]) else max(0, 3 - haggle_attempts),
        "haggle_locked_today": haggle_locked,
        "gold": int(char.get("gold", 0) or 0),
        "stock": stock,
        "inventory": stock,
        "pinned_seasonal_items": [dict(x) for x in stock if isinstance(x, dict) and (x.get("festival_limited") or x.get("seasonal_tag"))],
        "festival_shop_sig": fest_shop_sig,
        "festival_discount_multiplier": eff_fest_mult,
        "sellable_items": sellable,
        "buyback_items": buyback_items,
        "rumors": [],
    }


@router.post("/api/merchant/haggle")
async def merchant_haggle(req: MerchantHaggleRequest, request: Request = None):
    """Attempts a 5-tier Pyrrhic fail-forward haggle check with daily lock, Patronage delta, and Crit-Fail memory ripple."""
    if int(req.user_id) <= 0 or int(req.session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    async with distributed_session_lock(req.session_id):
        session = await adb(db.get_session, req.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        _check_merchant_room_blocks(session)
        await _ensure_merchant_session_member(req.session_id, req.user_id, session)

        char = await _get_session_character(req.user_id, req.session_id)
        if not char:
            raise HTTPException(status_code=404, detail="Character not found")

        if bool(req.is_phone_shop):
            await ensure_realm_comms_available(req.session_id, session=session)
            raise HTTPException(status_code=400, detail="Haggling is only available in person at physical merchant stalls.")

        settings = await adb(db.get_settings, canonical_id)
        ui_lang = _resolve_ui_lang(char, session, settings)
        try:
            spatial = await adb(
                _resolve_physical_spatial_state_sync,
                req.session_id,
                session,
                req.user_id,
                req_vendor_key=req.vendor_key,
                req_merchant_type=req.merchant_type,
                lang=ui_lang,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        vendor = _enforce_spatial_for_mutation(spatial, ui_lang=ui_lang)
        caps = _vendor_caps(vendor, loc=spatial["loc"], node=spatial["current_node"])
        if not caps["can_haggle"]:
            raise HTTPException(status_code=400, detail="This counter does not accept haggling.")

        storage_node_id = _resolve_storage_node_id(vendor, spatial["current_node_id"], spatial["loc"], is_phone_shop=False)
        cur_day = int(spatial["cur_day"])
        char_id = int(char["id"])
        merchant_blob = dict(session.get("merchant") or {})

        scoped_session = _vendor_scoped_session(session, vendor, is_phone_shop=False)

        def _load_haggle_inputs():
            row = _load_or_import_shop_row_sync(
                req.session_id,
                storage_node_id,
                vendor.vendor_key,
                merchant_blob,
                current_turn=int(session.get("turn_count") or 0),
            )
            if row is not None:
                row = _check_casualty_replacement_sync(
                    req.session_id, storage_node_id, vendor.vendor_key, row, spatial["clerk_row"], bool(caps["has_patronage"])
                )
            clerk_aff, contacts, disc_map = _resolve_clerk_affinity_and_social_sync(req.session_id, char_id, vendor)
            with db.ReadUnitOfWork():
                eq_map = db.call_with_supported_kwargs(db.get_equipment, canonical_id, char=char, session_id=req.session_id) or {}
                learned = {str(s).strip() for s in (db.get_learned_spells(req.user_id, char=char, character_id=char_id, session_id=req.session_id) or ()) if str(s or "").strip()}
                bestiary = list((db.get_session_bestiary_records(req.session_id) or {}).values())
                shop_ctx = get_anomalous_shop_faction_context(scoped_session, spatial["loc"], False, canonical_id)
            return row, clerk_aff, contacts, disc_map, eq_map, learned, bestiary, shop_ctx

        shop_row, clerk_aff, contacts, disc_map, eq_map, learned_spells, bestiary_records, pre_shop_ctx = await adb(_load_haggle_inputs)
        if not pre_shop_ctx.get("allowed", True):
            raise HTTPException(status_code=403, detail=pre_shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")

        cur_attempts, cur_disc, cur_locked = _effective_haggle_state(shop_row, cur_day)
        eq_items = [dict(v) for v in (eq_map or {}).values() if isinstance(v, dict)]
        check_mode = (settings or {}).get("debug_check_mode", "off")

        h_res = resolve_pyrrhic_haggle(
            char,
            haggle_attempts=cur_attempts,
            current_discount_pct=cur_disc,
            haggle_locked_today=cur_locked,
            equipped_items=eq_items,
            check_mode=check_mode,
            lang=ui_lang,
        )
        if h_res["blocked"]:
            raise HTTPException(status_code=400, detail=h_res["message"])

        old_pts = int((shop_row or {}).get("patronage_points") or 0)
        old_meta = dict((shop_row or {}).get("pricing_meta") or {})
        old_pat_state = compute_patronage_state(old_pts, clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0))

        def _commit_haggle() -> dict[str, Any]:
            with db.UnitOfWork():
                new_pts = old_pts
                new_meta = {**old_meta, "haggle_day": cur_day}
                if caps["has_patronage"] and int(h_res["patronage_delta"] or 0) != 0:
                    new_pts, new_meta, _ = award_patronage_points(
                        old_pts,
                        new_meta,
                        delta=int(h_res["patronage_delta"]),
                        current_day=cur_day,
                    )
                new_pat_state = compute_patronage_state(new_pts, clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0))
                new_meta = _maybe_record_milestone_memory_sync(
                    req.session_id,
                    scoped_session,
                    vendor,
                    new_meta,
                    is_phone_shop=False,
                    old_rank=int(old_pat_state["rank"]),
                    new_rank=int(new_pat_state["rank"]),
                    has_patronage=bool(caps["has_patronage"]),
                    cur_day=cur_day,
                    char_name=str(char.get("name") or "Traveler"),
                    event_kind=str(h_res["outcome_tier"]),
                )
                saved = db.upsert_session_shop(
                    req.session_id,
                    storage_node_id,
                    vendor.vendor_key,
                    {
                        "merchant_types": list(vendor.merchant_types),
                        "commerce_tier": vendor.commerce_tier,
                        "restock_day": int((shop_row or {}).get("restock_day") or 0),
                        "haggle_attempts": int(h_res["haggle_attempts"]),
                        "haggle_discount_pct": int(h_res["haggle_discount_pct"]),
                        "haggle_locked_today": bool(h_res["haggle_locked_today"]),
                        "patronage_points": new_pts,
                        "pricing_meta": new_meta,
                    },
                )
                return saved

        updated_row = await adb(_commit_haggle)
        new_meta = dict(updated_row.get("pricing_meta") or {})
        new_pat = compute_patronage_state(
            int(updated_row.get("patronage_points") or 0) if caps["has_patronage"] else 0,
            clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0),
        )
        cha_disc = compute_charisma_discount(char, {"discount_pct": 0}, equipped_items=eq_items)
        loyalty_disc = int(new_pat["buy_discount_pct"]) if caps["has_patronage"] else 0
        haggle_disc = int(updated_row.get("haggle_discount_pct") or 0)
        total_disc = min(40, cha_disc + haggle_disc + loyalty_disc)
        shop_ctx = _attach_unbaked_spirit_and_pricing_ctx(
            req.session_id,
            pre_shop_ctx,
            new_meta,
            vendor=vendor,
            is_phone_shop=False,
            store_mode="",
        )
        annotated_stock = _annotate_shop_response_stock(
            list(updated_row.get("stock") or []),
            char=char,
            eq_map=eq_map,
            shop_ctx=shop_ctx,
            pricing_meta=new_meta,
            cha_disc=cha_disc,
            haggle_disc=haggle_disc,
            loyalty_disc=loyalty_disc,
            patronage_rank=int(new_pat["rank"]) if caps["has_patronage"] else 0,
            learned_spell_ids=learned_spells,
            is_phone_shop=False,
            store_mode="",
            scen_key=spatial["scen_key"],
            session_id=req.session_id,
            storage_node_id=storage_node_id,
            vendor_key=vendor.vendor_key,
            restock_day=int(updated_row.get("restock_day") or cur_day),
            contacts=contacts,
            disc_likes_by_cid=disc_map,
            bestiary_records=bestiary_records,
            ui_lang=ui_lang,
        )
        chk = h_res["check"]
        return {
            "success": True,
            "outcome_tier": h_res["outcome_tier"],
            "haggle_succeeded": bool(h_res["haggle_succeeded"]),
            "pyrrhic": bool(h_res["pyrrhic"]),
            "haggle_locked_today": bool(h_res["haggle_locked_today"]),
            "chance": int(chk.chance) if chk is not None else 0,
            "tier_label": str(chk.tier_label) if chk is not None else h_res["outcome_tier"],
            "haggle_attempts": int(h_res["haggle_attempts"]),
            "haggle_attempts_left": int(h_res["haggle_attempts_left"]),
            "haggle_discount_pct": haggle_disc,
            "discount_pct": total_disc,
            "patronage": new_pat,
            "stock": annotated_stock,
            "message": h_res["message"],
        }


@router.post("/api/merchant/rumor", deprecated=True)
async def merchant_reveal_rumor(req: MerchantRumorRequest, request: Request = None):
    """Deprecated: merchant rumors are now discovered directly by speaking with the merchant NPC in the scene."""
    if int(req.user_id) <= 0 or int(req.session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    settings = await adb(db.get_settings, canonical_id)
    lang = str((settings or {}).get("ui_language") or (settings or {}).get("language") or "en")
    raise HTTPException(
        status_code=410,
        detail=localization.get_merchant_ui_label("rumor_deprecated", lang),
    )


async def _execute_merchant_buy_locked(req: MerchantBuyRequest, canonical_id: int) -> dict:
    async with distributed_adventure_lock(canonical_id, req.session_id):
        session = await adb(db.get_session, req.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        _check_merchant_room_blocks(session)
        await _ensure_merchant_session_member(req.session_id, req.user_id, session)

        char = await _get_session_character(req.user_id, req.session_id)
        if not char:
            raise HTTPException(status_code=404, detail="Character not found")

        settings = await adb(db.get_settings, canonical_id)
        ui_lang = _resolve_ui_lang(char, session, settings)
        is_phone = bool(req.is_phone_shop)
        scen_key = str(session.get("scenario") or "fantasy")
        loc = str(session.get("current_location") or "")
        cur_day = max(1, int(session.get("current_day") or 1))
        char_id = int(char["id"])
        qty = max(1, min(20, int(req.quantity or 1)))
        merchant_blob = dict(session.get("merchant") or {})
        player_profile = resolve_player_age_profile(session, char)
        is_student = bool(player_profile.get("is_student"))

        vendor: VendorDescriptor | None = None
        spatial: dict[str, Any] = {}
        buy_store_mode = ""
        if is_phone:
            await ensure_realm_comms_available(req.session_id, session=session)
            if is_school_mart_requested(req.store_mode) and not is_student:
                raise HTTPException(status_code=403, detail="SchoolMart student store is only available to student characters.")
            if bool(session.get("in_combat") or is_in_combat(session)):
                raise HTTPException(status_code=400, detail="Courier delivery is unavailable while in active combat.")
            if _is_in_person_only_phone_request(req.merchant_type, merchant_blob, item_name=req.item_name):
                raise HTTPException(
                    status_code=403,
                    detail="Sanctuary spirit merchants trade strictly in person and never accept remote Smartphone E-Shop orders.",
                )
            buy_store_mode = normalize_phone_store_mode(req.store_mode, is_student=is_student)
            storage_node_id = _PHONE_NODE_ID
            active_vendor_key = buy_store_mode
        else:
            try:
                spatial = await adb(
                    _resolve_physical_spatial_state_sync,
                    req.session_id,
                    session,
                    req.user_id,
                    req_vendor_key=req.vendor_key,
                    req_merchant_type=req.merchant_type,
                    lang=ui_lang,
                )
            except PermissionError as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
            vendor = _enforce_spatial_for_mutation(spatial, ui_lang=ui_lang)
            storage_node_id = _resolve_storage_node_id(vendor, spatial["current_node_id"], loc, is_phone_shop=False)
            active_vendor_key = vendor.vendor_key

        caps = _vendor_caps(
            vendor,
            is_phone_shop=is_phone,
            store_mode=buy_store_mode,
            loc=loc,
            node=spatial.get("current_node"),
        )
        cal_sig_ctx = await adb(
            _resolve_shop_calendar_context,
            session,
            scen_key,
            [(dict(char), [])],
            store_kind=(buy_store_mode if is_phone else "merchant"),
        )
        cur_fest_sig = str((cal_sig_ctx or {}).get("festival_shop_sig") or "")

        scoped_session = _vendor_scoped_session(session, vendor, is_phone_shop=is_phone)

        def _load_buy_bundle():
            row = _load_or_import_shop_row_sync(
                req.session_id,
                storage_node_id,
                active_vendor_key,
                merchant_blob,
                current_turn=int(session.get("turn_count") or 0),
                is_phone_shop=is_phone,
                store_mode=buy_store_mode,
            )
            if row is not None and not is_phone:
                row = _check_casualty_replacement_sync(
                    req.session_id, storage_node_id, active_vendor_key, row, spatial.get("clerk_row"), bool(caps["has_patronage"])
                )
            clerk_aff, contacts, disc_map = _resolve_clerk_affinity_and_social_sync(req.session_id, char_id, vendor)
            with db.ReadUnitOfWork():
                eq_map = db.call_with_supported_kwargs(db.get_equipment, canonical_id, char=char, session_id=req.session_id) or {}
                learned = {str(s).strip() for s in (db.get_learned_spells(req.user_id, char=char, character_id=char_id, session_id=req.session_id) or ()) if str(s or "").strip()}
                bestiary = list((db.get_session_bestiary_records(req.session_id) or {}).values())
                shop_ctx = get_anomalous_shop_faction_context(scoped_session, loc, is_phone, canonical_id)
            return row, clerk_aff, contacts, disc_map, eq_map, learned, bestiary, shop_ctx

        shop_row, clerk_aff, contacts, disc_map, eq_map, learned_spells, bestiary_records, pre_shop_ctx = await adb(_load_buy_bundle)
        if not pre_shop_ctx.get("allowed", True):
            raise HTTPException(status_code=403, detail=pre_shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")
        if pre_shop_ctx.get("shrine_daily_exhausted"):
            raise HTTPException(status_code=400, detail="Daily Sacred Shrine provisions (3/3) have been claimed today. Stock refreshes tomorrow morning.")
        if pre_shop_ctx.get("is_monastic_free_shop"):
            shrine_rem = int(pre_shop_ctx.get("shrine_free_remaining") or 0)
            if qty > 1 or qty > shrine_rem:
                raise HTTPException(
                    status_code=400,
                    detail=f"Sacred Shrine provisions are limited to 1 per item and cannot exceed remaining daily grants ({shrine_rem} left today).",
                )

        pricing_meta = dict((shop_row or {}).get("pricing_meta") or {})
        stock = [dict(s) for s in ((shop_row or {}).get("stock") or ()) if isinstance(s, dict)]
        target_name_low = req.item_name.strip().lower()
        target_uid = str(req.item_uid or "").strip()
        target_idx: int | None = None
        if target_uid:
            restock_day_uid = int((shop_row or {}).get("restock_day") or cur_day)
            for idx, s_it in enumerate(stock):
                if _stock_item_qty(s_it) <= 0:
                    continue
                cand_uid = str(s_it.get("item_uid") or "") or compute_item_uid(
                    session_id=req.session_id,
                    node_id=storage_node_id,
                    vendor_key=active_vendor_key,
                    restock_day=restock_day_uid,
                    item=s_it,
                    index=idx,
                )
                if cand_uid == target_uid:
                    target_idx = idx
                    break
        if target_idx is None:
            target_idx = next(
                (
                    idx for idx, s_it in enumerate(stock)
                    if str(s_it.get("name") or "").strip().lower() == target_name_low
                    and _stock_item_qty(s_it) > 0
                ),
                None,
            )

        stock_item: dict[str, Any] = {}
        is_virtual_birthday_treat = False
        bday_treat_award_key = ""
        bday_treat_year = 0
        bday_treat_day = 0
        if target_idx is None:
            if not is_phone and qty == 1:
                treat_uid = int(char.get("user_id") or canonical_id or req.user_id)
                eff_buy_mt = vendor.primary_merchant_type if vendor is not None else str(req.merchant_type or "")
                treat_status, virtual_treat, award_k, t_yr, t_day = await adb(
                    _inspect_virtual_birthday_treat_buy,
                    req.session_id,
                    session,
                    char,
                    user_id=treat_uid,
                    item_name=req.item_name,
                    merchant_type=eff_buy_mt,
                    location=loc,
                    lang=ui_lang,
                )
                if treat_status == "already_claimed":
                    raise HTTPException(status_code=409, detail="Complimentary birthday treat already claimed this year.")
                if treat_status == "eligible" and isinstance(virtual_treat, dict):
                    is_virtual_birthday_treat = True
                    stock_item = dict(virtual_treat)
                    bday_treat_award_key = award_k
                    bday_treat_year = t_yr
                    bday_treat_day = t_day

        if not is_virtual_birthday_treat:
            if shop_row is not None and int(shop_row.get("restock_day") or 0) <= 0:
                raise HTTPException(status_code=409, detail="Shop inventory was refreshed. Please reload the shop before purchasing.")
            saved_sig = str((shop_row or {}).get("festival_shop_sig") or "")
            if saved_sig and cur_fest_sig and saved_sig != cur_fest_sig:
                raise HTTPException(status_code=409, detail="Seasonal shop inventory has expired. Please reload the shop before purchasing.")
            if target_idx is None:
                raise HTTPException(status_code=404, detail=f"Item '{req.item_name}' is not in stock")
            stock_item = dict(stock[target_idx])

        if not is_virtual_birthday_treat:
            rem_qty = _stock_item_qty(stock_item)
            if qty > rem_qty:
                raise HTTPException(status_code=400, detail=f"Only {rem_qty} left in stock.")

        stock_meta = stock_item.get("metadata") if isinstance(stock_item.get("metadata"), dict) else {}
        if (stock_item.get("festival_limited") or stock_meta.get("festival_limited")) and (
            (cal_sig_ctx or {}).get("is_stasis") or not (cal_sig_ctx or {}).get("active_festival_ids")
        ):
            raise HTTPException(status_code=409, detail="This festival-limited item is no longer available.")

        old_pts = int((shop_row or {}).get("patronage_points") or 0) if caps["has_patronage"] else 0
        pat_state = compute_patronage_state(old_pts, clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0))
        pat_rank = int(pat_state["rank"]) if caps["has_patronage"] else 0

        if str(stock_item.get("shelf") or "").strip().lower() == "back_room" and stock_item.get("back_room_min_rank") is not None:
            min_rank = int(stock_item["back_room_min_rank"])
            if not caps["has_back_room"] or pat_rank < min_rank:
                rank_lbl = localization.get_merchant_ui_label(
                    {1: "rank_regular", 2: "rank_valued_patron", 3: "rank_vip"}.get(min_rank, "rank_vip"),
                    ui_lang,
                )
                raise HTTPException(
                    status_code=403,
                    detail=localization.get_merchant_ui_label("back_room_locked", ui_lang, rank=rank_lbl),
                )

        spell_id = _extract_spellbook_spell_id(stock_item)
        if spell_id and spell_id in learned_spells:
            raise HTTPException(
                status_code=400,
                detail=localization.get_merchant_ui_label("spellbook_already_learned", ui_lang),
            )

        eff_combat_buy = False if (is_phone and buy_store_mode == STORE_MODE_SCHOOL_MART) else bool(scenario_data.is_combat_enabled(scen_key))
        buy_is_child = is_child_player_profile(session, char)
        eff_nsfw_buy = False if (buy_is_child or (is_phone and buy_store_mode == STORE_MODE_SCHOOL_MART)) else bool(scenario_data.is_nsfw_scenario(scen_key))
        eff_furry_buy = bool(scenario_data.has_tag(scen_key, "furry"))
        is_nsfw_item = bool(
            stock_item.get("requires_nsfw")
            or stock_meta.get("requires_nsfw")
            or str(stock_item.get("category") or stock_meta.get("category") or "").strip().lower() == "adult"
            or str(stock_item.get("store_category") or stock_meta.get("store_category") or "").strip().lower() == "adult"
        )
        if (stock_item.get("combat_only") or stock_meta.get("combat_only")) and not eff_combat_buy:
            raise HTTPException(status_code=403, detail="Combat gear is not available in this scenario or store.")
        if is_nsfw_item and not eff_nsfw_buy:
            raise HTTPException(status_code=403, detail="This item is not enabled for the current scenario or store.")
        if (stock_item.get("requires_furry") or stock_meta.get("requires_furry")) and not eff_furry_buy:
            raise HTTPException(status_code=403, detail="This item is not available for the current scenario.")
        if (stock_item.get("requires_spirit_bazaar") or stock_meta.get("requires_spirit_bazaar")) and (
            is_phone or not (cal_sig_ctx or {}).get("include_spirit_bazaar")
        ):
            raise HTTPException(status_code=403, detail="Spirit Bazaar wares are only available in person during the Dusk Confluence Bazaar.")
        if is_phone and (stock_meta.get("in_person_only") or stock_meta.get("folklore_village")):
            raise HTTPException(status_code=403, detail="Sanctuary spirit relics can only be acquired in person within the veiled enclave.")

        eq_items = [dict(v) for v in (eq_map or {}).values() if isinstance(v, dict)]
        cha_disc = compute_charisma_discount(char, {"discount_pct": 0}, equipped_items=eq_items)
        _buy_hag_att, buy_hag_disc, _buy_hag_lock = _effective_haggle_state(shop_row, cur_day)
        haggle_disc = 0 if (is_phone or not caps["can_haggle"]) else buy_hag_disc
        loyalty_disc = int(pat_state["buy_discount_pct"]) if caps["has_patronage"] else 0
        shop_ctx = _attach_unbaked_spirit_and_pricing_ctx(
            req.session_id,
            pre_shop_ctx,
            pricing_meta,
            vendor=vendor,
            is_phone_shop=is_phone,
            store_mode=buy_store_mode,
        )
        priced_item = dict(stock_item)
        if pricing_meta.get("unbaked_pricing") and "unbaked_pricing" not in priced_item:
            priced_item["unbaked_pricing"] = True

        if is_phone and buy_store_mode == STORE_MODE_SCHOOL_MART:
            unit_price = compute_effective_shop_item_price(
                priced_item,
                shop_ctx=shop_ctx,
                discount_pct=min(40, SCHOOL_MART_STUDENT_DISCOUNT_PCT + cha_disc),
            )
        elif is_phone:
            unit_price = compute_effective_shop_item_price(
                priced_item,
                shop_ctx=shop_ctx,
                discount_pct=0,
                cha_discount_pct=0,
                haggle_discount_pct=0,
                loyalty_discount_pct=0,
            )
        else:
            unit_price = compute_effective_shop_item_price(
                priced_item,
                shop_ctx=shop_ctx,
                discount_pct=min(40, cha_disc + haggle_disc + loyalty_disc),
                cha_discount_pct=cha_disc,
                haggle_discount_pct=haggle_disc,
                loyalty_discount_pct=loyalty_disc,
            )
        total_price = int(unit_price) * qty

        if int(char.get("gold", 0) or 0) < total_price:
            cur_meta = scenario_data.get_scenario_currency(scen_key)
            need_fmt = scenario_data.format_scenario_currency(total_price, scen_key)
            have_fmt = scenario_data.format_scenario_currency(char.get("gold", 0) or 0, scen_key)
            raise HTTPException(status_code=400, detail=f"Not enough {cur_meta['name'].lower()}! Need {need_fmt}, have {have_fmt}.")

        slot_cost = int(stock_item.get("slot_cost", 1) or 1)
        base_price_stamp = max(0, int(stock_item.get("price") or unit_price)) if (is_phone and buy_store_mode == STORE_MODE_ONLINE_GENERAL) else unit_price
        raw_item_eff = str(stock_item.get("effect") or stock_item.get("description", ""))
        itype_buy_low = str(stock_item.get("item_type") or "").strip().lower()
        if (
            not raw_item_eff.lstrip().startswith("[")
            and itype_buy_low in ("potion", "food", "drink", "consumable", "remedy", "elixir")
        ):
            hp_m = re.search(r"(\d+)\s*hp\b", raw_item_eff, flags=re.IGNORECASE)
            mp_m = re.search(r"(\d+)\s*mp\b", raw_item_eff, flags=re.IGNORECASE)
            if hp_m or mp_m:
                cons_stub: dict[str, Any] = {"description": raw_item_eff, "combat_usable": True}
                if hp_m:
                    cons_stub["hp_restore"] = int(hp_m.group(1))
                if mp_m:
                    cons_stub["mp_restore"] = int(mp_m.group(1))
                raw_item_eff = f"[CONSUMABLE_JSON]{json.dumps(cons_stub)}"
        item_eff = stamp_discounted_purchase_metadata(
            raw_item_eff,
            base_price_stamp,
            shrine_sacred_grant=bool(shop_ctx.get("is_monastic_free_shop") and unit_price == 0),
            public_requisition_item=bool(shop_ctx.get("is_public_discounted_shop")),
        )

        if not is_virtual_birthday_treat:
            new_rem = max(0, _stock_item_qty(stock_item) - qty)
            if new_rem <= 0:
                stock.pop(target_idx)
            else:
                stock_item["quantity"] = new_rem
                stock[target_idx] = stock_item

        claimed_reqs = (
            mark_vault_requisition_claimed(session, stock_item.get("name", ""))
            if stock_item.get("is_vault_requisition")
            else None
        )
        is_sig_buy = _is_signature_tier_item(stock_item)

        def _commit_buy():
            with db.UnitOfWork():
                if is_virtual_birthday_treat and bday_treat_award_key:
                    from mechanics.world.calendar import parse_calendar_state

                    fresh_meta = db.get_session_meta(req.session_id) or {}
                    fresh_cal = parse_calendar_state(fresh_meta.get("calendar_state"))
                    existing_awards = fresh_cal.get("player_birthday_awarded") if isinstance(fresh_cal.get("player_birthday_awarded"), dict) else {}
                    if bday_treat_award_key in existing_awards:
                        raise ValueError("__BIRTHDAY_TREAT_ALREADY_CLAIMED__")
                bought_ids = db.atomic_merchant_purchase_many(
                    req.user_id,
                    stock_item["name"],
                    stock_item.get("item_type", "Item"),
                    item_eff,
                    slot_cost,
                    total_price,
                    quantity=qty,
                    character_id=char_id,
                    session_id=req.session_id,
                )
                if is_virtual_birthday_treat and bday_treat_award_key:
                    from mechanics.world.calendar import parse_calendar_state, prune_player_birthday_awarded

                    fresh_meta = db.get_session_meta(req.session_id) or {}
                    fresh_cal = parse_calendar_state(fresh_meta.get("calendar_state"))
                    pruned = prune_player_birthday_awarded(fresh_cal.get("player_birthday_awarded"), bday_treat_year)
                    pruned[bday_treat_award_key] = bday_treat_day
                    fresh_cal["player_birthday_awarded"] = pruned
                    db.update_session(req.session_id, calendar_state=fresh_cal)
                if shop_ctx.get("is_monastic_free_shop") and not is_virtual_birthday_treat:
                    from mechanics.social.factions.factions_engine import get_anomalous_faction_state, save_anomalous_faction_state

                    a_state = get_anomalous_faction_state(req.session_id, req.user_id)
                    new_claims = int(a_state.get("shrine_free_claims_today", a_state.get("shrine_free_claimed_today", 0)) or 0) + qty
                    a_state["shrine_free_claims_today"] = new_claims
                    a_state["shrine_free_claimed_today"] = new_claims
                    save_anomalous_faction_state(req.session_id, a_state, req.user_id)
                if claimed_reqs is not None:
                    db.update_session(req.session_id, extra={"anomalous_vault_requisitions": claimed_reqs})

                new_pts = old_pts
                new_meta = dict(pricing_meta)
                if caps["has_patronage"] and total_price > 0 and not is_virtual_birthday_treat and not shop_ctx.get("is_monastic_free_shop"):
                    p_delta = compute_trade_patronage_delta("buy", total_price)
                    new_pts, new_meta, _ = award_patronage_points(old_pts, new_meta, delta=p_delta, current_day=cur_day)
                new_pat_state = compute_patronage_state(new_pts, clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0))
                new_meta = _maybe_record_milestone_memory_sync(
                    req.session_id,
                    session,
                    vendor,
                    new_meta,
                    is_phone_shop=is_phone,
                    old_rank=pat_rank,
                    new_rank=int(new_pat_state["rank"]),
                    has_patronage=bool(caps["has_patronage"]),
                    cur_day=cur_day,
                    char_name=str(char.get("name") or "Traveler"),
                    item_name=str(stock_item["name"]),
                    is_high_tier_purchase=is_sig_buy,
                )
                saved_shop = db.upsert_session_shop(
                    req.session_id,
                    storage_node_id,
                    active_vendor_key,
                    {
                        "merchant_types": list(vendor.merchant_types) if vendor is not None else [active_vendor_key],
                        "commerce_tier": str((shop_row or {}).get("commerce_tier") or (vendor.commerce_tier if vendor is not None else "local")),
                        "restock_day": (
                            int((shop_row or {}).get("restock_day") or 0)
                            if is_virtual_birthday_treat
                            else int((shop_row or {}).get("restock_day") or cur_day)
                        ),
                        "stock": stock,
                        "patronage_points": new_pts,
                        "pricing_meta": new_meta,
                    },
                )
                q_upd = game_engine.evaluate_quest_state_predicates(req.session_id, req.user_id)
                return bought_ids, q_upd, saved_shop

        try:
            bought_ids, quest_updates, updated_shop = await adb(_commit_buy)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            if "__BIRTHDAY_TREAT_ALREADY_CLAIMED__" in str(exc):
                raise HTTPException(status_code=409, detail="Complimentary birthday treat already claimed this year.") from exc
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        updated_char = await _get_session_character(req.user_id, req.session_id)
        eff_char = updated_char or char
        post_shop_ctx = await adb(get_anomalous_shop_faction_context, scoped_session, loc, is_phone, req.user_id)
        new_meta = dict(updated_shop.get("pricing_meta") or {})
        post_shop_ctx = _attach_unbaked_spirit_and_pricing_ctx(
            req.session_id, post_shop_ctx, new_meta, vendor=vendor, is_phone_shop=is_phone, store_mode=buy_store_mode
        )
        new_pat = compute_patronage_state(
            int(updated_shop.get("patronage_points") or 0) if caps["has_patronage"] else 0,
            clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0),
        )
        new_loyalty_disc = int(new_pat["buy_discount_pct"]) if caps["has_patronage"] else 0
        annotated_stock = _annotate_shop_response_stock(
            list(updated_shop.get("stock") or []),
            char=eff_char,
            eq_map=eq_map,
            shop_ctx=post_shop_ctx,
            pricing_meta=new_meta,
            cha_disc=cha_disc,
            haggle_disc=haggle_disc,
            loyalty_disc=new_loyalty_disc,
            patronage_rank=int(new_pat["rank"]) if caps["has_patronage"] else 0,
            learned_spell_ids=learned_spells,
            is_phone_shop=is_phone,
            store_mode=buy_store_mode,
            scen_key=scen_key,
            session_id=req.session_id,
            storage_node_id=storage_node_id,
            vendor_key=active_vendor_key,
            restock_day=int(updated_shop.get("restock_day") or cur_day),
            contacts=contacts,
            disc_likes_by_cid=disc_map,
            bestiary_records=bestiary_records,
            ui_lang=ui_lang,
        )
        quick_meta = _build_quick_action_metadata(
            {**stock_item, "effect": item_eff},
            quantity=qty,
            eq_map=eq_map,
            scen_key=scen_key,
            gender=str(eff_char.get("gender") or ""),
            is_child=buy_is_child,
        )
        comfort_patch = await _resolve_live_comfort_patch(req.user_id, req.session_id)
        return {
            "success": True,
            "item_id": bought_ids[0],
            "purchased_item_ids": bought_ids,
            "item_name": stock_item["name"],
            "quantity": qty,
            "price_paid": total_price,
            "unit_price_paid": unit_price,
            "gold": int(eff_char.get("gold", 0) or 0),
            "patronage": new_pat,
            "stock": annotated_stock,
            "quest_updates": quest_updates or [],
            **quick_meta,
            **comfort_patch,
        }


@router.post("/api/merchant/buy")
async def merchant_buy(req: MerchantBuyRequest, request: Request = None):
    """Purchases 1..20 units from the active spatially validated merchant or Smartphone E-Shop."""
    if int(req.user_id) <= 0 or int(req.session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    eff_canonical = int(db.resolve_canonical_user_id(canonical_id) or canonical_id)
    return await run_idempotent_mutation(
        request,
        eff_canonical,
        "/api/merchant/buy",
        lambda _handle: _execute_merchant_buy_locked(req, canonical_id),
    )


def _make_buyback_entry(
    item: dict[str, Any],
    *,
    user_id: int,
    character_id: int,
    sell_price: int,
    cur_day: int,
    cur_min: int,
    is_specialist: bool,
) -> dict[str, Any]:
    return {
        "buyback_id": f"bb_{uuid.uuid4().hex[:12]}",
        "seller_user_id": int(user_id),
        "seller_character_id": int(character_id),
        "name": str(item.get("name") or "Item"),
        "item_type": str(item.get("item_type") or "Item"),
        "effect": str(item.get("effect") or ""),
        "slot_cost": int(item.get("slot_cost", 1) or 1),
        "sell_price": int(sell_price),
        "sold_day": int(cur_day),
        "sold_minute": int(cur_min),
        "is_specialist": bool(is_specialist),
        "metadata": dict(item.get("metadata") or {}) if isinstance(item.get("metadata"), dict) else {},
    }


async def _execute_merchant_sell_locked(req: MerchantSellRequest, canonical_id: int) -> dict:
    async with distributed_adventure_lock(canonical_id, req.session_id):
        session = await adb(db.get_session, req.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        _check_merchant_room_blocks(session)
        await _ensure_merchant_session_member(req.session_id, req.user_id, session)

        char = await _get_session_character(req.user_id, req.session_id)
        if not char:
            raise HTTPException(status_code=404, detail="Character not found")

        if bool(req.is_phone_shop):
            await ensure_realm_comms_available(req.session_id, session=session)
            raise HTTPException(status_code=400, detail="Selling items is only available in person at physical merchant stalls.")

        settings = await adb(db.get_settings, canonical_id)
        ui_lang = _resolve_ui_lang(char, session, settings)
        try:
            spatial = await adb(
                _resolve_physical_spatial_state_sync,
                req.session_id,
                session,
                req.user_id,
                req_vendor_key=req.vendor_key,
                req_merchant_type=req.merchant_type,
                lang=ui_lang,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        vendor = _enforce_spatial_for_mutation(spatial, ui_lang=ui_lang)
        caps = _vendor_caps(vendor, loc=spatial["loc"], node=spatial["current_node"])
        if not caps["can_sell"]:
            raise HTTPException(status_code=400, detail="This counter does not buy items.")

        storage_node_id = _resolve_storage_node_id(vendor, spatial["current_node_id"], spatial["loc"], is_phone_shop=False)
        cur_day = int(spatial["cur_day"])
        cur_min = int(spatial["cur_min"])
        char_id = int(char["id"])
        merchant_blob = dict(session.get("merchant") or {})

        scoped_session = _vendor_scoped_session(session, vendor, is_phone_shop=False)

        def _load_sell_ctx():
            row = _load_or_import_shop_row_sync(
                req.session_id, storage_node_id, vendor.vendor_key, merchant_blob, current_turn=int(session.get("turn_count") or 0)
            )
            if row is not None:
                row = _check_casualty_replacement_sync(
                    req.session_id, storage_node_id, vendor.vendor_key, row, spatial["clerk_row"], bool(caps["has_patronage"])
                )
            clerk_aff, _c, _d = _resolve_clerk_affinity_and_social_sync(req.session_id, char_id, vendor)
            with db.ReadUnitOfWork():
                items = list(db.get_inventory(req.user_id, char=char, session_id=req.session_id) or ())
                shop_ctx = get_anomalous_shop_faction_context(scoped_session, spatial["loc"], False, canonical_id)
            return row, clerk_aff, items, shop_ctx

        shop_row, clerk_aff, items, shop_ctx = await adb(_load_sell_ctx)
        if not shop_ctx.get("allowed", True):
            raise HTTPException(status_code=403, detail=shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")

        target_item = next((dict(i) for i in items if int(i.get("id") or 0) == int(req.item_id)), None)
        if not target_item:
            raise HTTPException(status_code=404, detail="Item not found in inventory")

        old_pts = int((shop_row or {}).get("patronage_points") or 0) if caps["has_patronage"] else 0
        old_pat = compute_patronage_state(old_pts, clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0))
        pat_sell_bonus = int(old_pat["sell_bonus_pct"]) if caps["has_patronage"] else 0
        fac_arch = str(shop_ctx.get("shop_faction_archetype") or vendor.faction_archetype or "")

        sell_price, reject_reason, resale_meta = compute_item_resale_payout(
            target_item,
            scoped_session,
            char,
            vendor_archetypes=vendor.merchant_types,
            patronage_sell_bonus_pct=pat_sell_bonus,
            faction_archetype=fac_arch,
            lang=ui_lang,
            return_meta=True,
        )
        if reject_reason:
            raise HTTPException(status_code=400, detail=reject_reason)

        existing_bb = _active_day_buyback(shop_row, cur_day)
        bb_entry = _make_buyback_entry(
            target_item,
            user_id=req.user_id,
            character_id=char_id,
            sell_price=int(sell_price),
            cur_day=cur_day,
            cur_min=cur_min,
            is_specialist=bool(resale_meta.get("is_specialist")),
        )
        pruned_bb = prune_buyback_entries([*existing_bb, bb_entry], cap_per_character=BUYBACK_CAP_PER_CHARACTER)

        def _commit_sell():
            with db.UnitOfWork():
                sold = db.sell_inventory_item(req.user_id, req.item_id, int(sell_price), character_id=char_id)
                if not sold:
                    raise ValueError("Could not remove item from inventory")
                new_pts = old_pts
                new_meta = dict((shop_row or {}).get("pricing_meta") or {})
                if caps["has_patronage"]:
                    p_delta = compute_trade_patronage_delta("sell", int(sell_price))
                    new_pts, new_meta, _ = award_patronage_points(old_pts, new_meta, delta=p_delta, current_day=cur_day)
                new_pat_state = compute_patronage_state(new_pts, clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0))
                new_meta = _maybe_record_milestone_memory_sync(
                    req.session_id,
                    session,
                    vendor,
                    new_meta,
                    is_phone_shop=False,
                    old_rank=int(old_pat["rank"]),
                    new_rank=int(new_pat_state["rank"]),
                    has_patronage=bool(caps["has_patronage"]),
                    cur_day=cur_day,
                    char_name=str(char.get("name") or "Traveler"),
                )
                saved = db.upsert_session_shop(
                    req.session_id,
                    storage_node_id,
                    vendor.vendor_key,
                    {
                        "merchant_types": list(vendor.merchant_types),
                        "commerce_tier": vendor.commerce_tier,
                        "restock_day": int((shop_row or {}).get("restock_day") or 0),
                        "buyback": pruned_bb,
                        "patronage_points": new_pts,
                        "pricing_meta": new_meta,
                    },
                )
                return saved

        try:
            updated_shop = await adb(_commit_sell)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        updated_char = await _get_session_character(req.user_id, req.session_id)
        new_pat = compute_patronage_state(
            int(updated_shop.get("patronage_points") or 0) if caps["has_patronage"] else 0,
            clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0),
        )
        comfort_patch = await _resolve_live_comfort_patch(req.user_id, req.session_id)
        return {
            "success": True,
            "item_name": target_item.get("name"),
            "gold_earned": int(sell_price),
            "specialty_bonus_applied": bool(resale_meta.get("specialty_bonus_applied")),
            "gold": int(updated_char.get("gold", 0) or 0) if updated_char else 0,
            "buyback_items": _filter_buyback_for_player(updated_shop.get("buyback") or [], req.user_id, char_id),
            "patronage": new_pat,
            **comfort_patch,
        }


@router.post("/api/merchant/sell")
async def merchant_sell(req: MerchantSellRequest, request: Request = None):
    """Sells an unequipped item to the spatially validated merchant with specialty resale and Buyback retention."""
    if int(req.user_id) <= 0 or int(req.session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    eff_canonical = int(db.resolve_canonical_user_id(canonical_id) or canonical_id)
    return await run_idempotent_mutation(
        request,
        eff_canonical,
        "/api/merchant/sell",
        lambda _handle: _execute_merchant_sell_locked(req, canonical_id),
    )


async def _execute_merchant_sell_bulk_locked(req: MerchantSellBulkRequest, canonical_id: int) -> dict:
    async with distributed_adventure_lock(canonical_id, req.session_id):
        session = await adb(db.get_session, req.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        _check_merchant_room_blocks(session)
        await _ensure_merchant_session_member(req.session_id, req.user_id, session)

        char = await _get_session_character(req.user_id, req.session_id)
        if not char:
            raise HTTPException(status_code=404, detail="Character not found")

        raw_ids = [int(i) for i in (req.item_ids or ())]
        if not raw_ids or len(raw_ids) != len(set(raw_ids)):
            raise HTTPException(status_code=400, detail="item_ids must contain 1 to 50 unique item IDs.")

        settings = await adb(db.get_settings, canonical_id)
        ui_lang = _resolve_ui_lang(char, session, settings)
        try:
            spatial = await adb(
                _resolve_physical_spatial_state_sync,
                req.session_id,
                session,
                req.user_id,
                req_vendor_key=req.vendor_key,
                req_merchant_type=req.merchant_type,
                lang=ui_lang,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        vendor = _enforce_spatial_for_mutation(spatial, ui_lang=ui_lang)
        caps = _vendor_caps(vendor, loc=spatial["loc"], node=spatial["current_node"])
        if not caps["can_sell"]:
            raise HTTPException(status_code=400, detail="This counter does not buy items.")

        storage_node_id = _resolve_storage_node_id(vendor, spatial["current_node_id"], spatial["loc"], is_phone_shop=False)
        cur_day = int(spatial["cur_day"])
        cur_min = int(spatial["cur_min"])
        char_id = int(char["id"])
        merchant_blob = dict(session.get("merchant") or {})

        scoped_session = _vendor_scoped_session(session, vendor, is_phone_shop=False)

        def _load_bulk_ctx():
            row = _load_or_import_shop_row_sync(
                req.session_id, storage_node_id, vendor.vendor_key, merchant_blob, current_turn=int(session.get("turn_count") or 0)
            )
            if row is not None:
                row = _check_casualty_replacement_sync(
                    req.session_id, storage_node_id, vendor.vendor_key, row, spatial["clerk_row"], bool(caps["has_patronage"])
                )
            clerk_aff, _c, _d = _resolve_clerk_affinity_and_social_sync(req.session_id, char_id, vendor)
            with db.ReadUnitOfWork():
                items = list(db.get_inventory(req.user_id, char=char, session_id=req.session_id) or ())
                shop_ctx = get_anomalous_shop_faction_context(scoped_session, spatial["loc"], False, canonical_id)
            return row, clerk_aff, items, shop_ctx

        shop_row, clerk_aff, items, shop_ctx = await adb(_load_bulk_ctx)
        if not shop_ctx.get("allowed", True):
            raise HTTPException(status_code=403, detail=shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")

        by_id = {int(i["id"]): dict(i) for i in items if isinstance(i, dict) and i.get("id") is not None}
        old_pts = int((shop_row or {}).get("patronage_points") or 0) if caps["has_patronage"] else 0
        old_pat = compute_patronage_state(old_pts, clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0))
        pat_sell_bonus = int(old_pat["sell_bonus_pct"]) if caps["has_patronage"] else 0
        fac_arch = str(shop_ctx.get("shop_faction_archetype") or vendor.faction_archetype or "")

        payouts: list[tuple[int, int]] = []
        sold_names: list[str] = []
        bb_new: list[dict[str, Any]] = []
        for iid in raw_ids:
            it_obj = by_id.get(iid)
            if not it_obj:
                raise HTTPException(status_code=404, detail=f"Item {iid} not found in inventory")
            sell_price, reject_reason, resale_meta = compute_item_resale_payout(
                it_obj,
                scoped_session,
                char,
                vendor_archetypes=vendor.merchant_types,
                patronage_sell_bonus_pct=pat_sell_bonus,
                faction_archetype=fac_arch,
                lang=ui_lang,
                return_meta=True,
            )
            if reject_reason:
                raise HTTPException(status_code=400, detail=f"{it_obj.get('name', iid)}: {reject_reason}")
            payouts.append((iid, int(sell_price)))
            sold_names.append(str(it_obj.get("name") or "Item"))
            bb_new.append(
                _make_buyback_entry(
                    it_obj,
                    user_id=req.user_id,
                    character_id=char_id,
                    sell_price=int(sell_price),
                    cur_day=cur_day,
                    cur_min=cur_min,
                    is_specialist=bool(resale_meta.get("is_specialist")),
                )
            )

        total_gold = sum(p for _, p in payouts)
        existing_bb = _active_day_buyback(shop_row, cur_day)
        pruned_bb = prune_buyback_entries([*existing_bb, *bb_new], cap_per_character=BUYBACK_CAP_PER_CHARACTER)

        def _commit_sell_bulk():
            with db.UnitOfWork():
                paid_total = db.sell_inventory_items_bulk(req.user_id, payouts, char=char, character_id=char_id)
                if paid_total != total_gold:
                    raise ValueError("Bulk sale failed validation; no items were sold.")
                sold_count = len(payouts)
                new_pts = old_pts
                new_meta = dict((shop_row or {}).get("pricing_meta") or {})
                if caps["has_patronage"]:
                    p_delta = compute_trade_patronage_delta("sell", total_gold)
                    new_pts, new_meta, _ = award_patronage_points(old_pts, new_meta, delta=p_delta, current_day=cur_day)
                new_pat_state = compute_patronage_state(new_pts, clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0))
                new_meta = _maybe_record_milestone_memory_sync(
                    req.session_id,
                    session,
                    vendor,
                    new_meta,
                    is_phone_shop=False,
                    old_rank=int(old_pat["rank"]),
                    new_rank=int(new_pat_state["rank"]),
                    has_patronage=bool(caps["has_patronage"]),
                    cur_day=cur_day,
                    char_name=str(char.get("name") or "Traveler"),
                )
                saved = db.upsert_session_shop(
                    req.session_id,
                    storage_node_id,
                    vendor.vendor_key,
                    {
                        "merchant_types": list(vendor.merchant_types),
                        "commerce_tier": vendor.commerce_tier,
                        "restock_day": int((shop_row or {}).get("restock_day") or 0),
                        "buyback": pruned_bb,
                        "patronage_points": new_pts,
                        "pricing_meta": new_meta,
                    },
                )
                return sold_count, saved

        try:
            sold_count, updated_shop = await adb(_commit_sell_bulk)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        updated_char = await _get_session_character(req.user_id, req.session_id)
        new_pat = compute_patronage_state(
            int(updated_shop.get("patronage_points") or 0) if caps["has_patronage"] else 0,
            clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0),
        )
        comfort_patch = await _resolve_live_comfort_patch(req.user_id, req.session_id)
        return {
            "success": True,
            "sold_count": int(sold_count),
            "sold_names": sold_names,
            "gold_earned": int(total_gold),
            "gold": int(updated_char.get("gold", 0) or 0) if updated_char else 0,
            "buyback_items": _filter_buyback_for_player(updated_shop.get("buyback") or [], req.user_id, char_id),
            "patronage": new_pat,
            **comfort_patch,
        }


@router.post("/api/merchant/sell-bulk")
async def merchant_sell_bulk(req: MerchantSellBulkRequest, request: Request = None):
    """Atomically sells 1..50 unique unequipped items with single-tx capped Patronage and top-15 highest-payout Buyback."""
    if int(req.user_id) <= 0 or int(req.session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    eff_canonical = int(db.resolve_canonical_user_id(canonical_id) or canonical_id)
    return await run_idempotent_mutation(
        request,
        eff_canonical,
        "/api/merchant/sell-bulk",
        lambda _handle: _execute_merchant_sell_bulk_locked(req, canonical_id),
    )


async def _execute_merchant_buyback_locked(req: MerchantBuybackRequest, canonical_id: int) -> dict:
    async with distributed_adventure_lock(canonical_id, req.session_id):
        session = await adb(db.get_session, req.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        _check_merchant_room_blocks(session)
        await _ensure_merchant_session_member(req.session_id, req.user_id, session)

        char = await _get_session_character(req.user_id, req.session_id)
        if not char:
            raise HTTPException(status_code=404, detail="Character not found")

        settings = await adb(db.get_settings, canonical_id)
        ui_lang = _resolve_ui_lang(char, session, settings)
        try:
            spatial = await adb(
                _resolve_physical_spatial_state_sync,
                req.session_id,
                session,
                req.user_id,
                req_vendor_key=req.vendor_key,
                req_merchant_type=req.merchant_type,
                lang=ui_lang,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        vendor = _enforce_spatial_for_mutation(spatial, ui_lang=ui_lang)
        caps = _vendor_caps(vendor, loc=spatial["loc"], node=spatial["current_node"])
        if not caps["can_buyback"]:
            raise HTTPException(status_code=400, detail="This counter does not offer Buyback.")

        storage_node_id = _resolve_storage_node_id(vendor, spatial["current_node_id"], spatial["loc"], is_phone_shop=False)
        cur_day = int(spatial["cur_day"])
        char_id = int(char["id"])
        merchant_blob = dict(session.get("merchant") or {})

        scoped_session = _vendor_scoped_session(session, vendor, is_phone_shop=False)

        def _load_bb():
            row = _load_or_import_shop_row_sync(
                req.session_id, storage_node_id, vendor.vendor_key, merchant_blob, current_turn=int(session.get("turn_count") or 0)
            )
            clerk_aff, _c, _d = _resolve_clerk_affinity_and_social_sync(req.session_id, char_id, vendor)
            with db.ReadUnitOfWork():
                shop_ctx = get_anomalous_shop_faction_context(scoped_session, spatial["loc"], False, canonical_id)
            return row, clerk_aff, shop_ctx

        shop_row, clerk_aff, shop_ctx = await adb(_load_bb)
        if not shop_ctx.get("allowed", True):
            raise HTTPException(status_code=403, detail=shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")

        all_bb = _active_day_buyback(shop_row, cur_day)
        target_idx = next((idx for idx, e in enumerate(all_bb) if str(e.get("buyback_id") or "") == str(req.buyback_id or "").strip()), None)
        if target_idx is None:
            raise HTTPException(status_code=404, detail="Buyback item not found.")

        entry = all_bb[target_idx]
        if int(entry.get("seller_user_id") or -1) != int(req.user_id) or int(entry.get("seller_character_id") or -1) != char_id:
            raise HTTPException(status_code=403, detail="You can only buy back items sold by your own character.")

        buyback_price = max(0, int(entry.get("sell_price") or 0))
        if int(char.get("gold", 0) or 0) < buyback_price:
            raise HTTPException(status_code=400, detail="Not enough gold to buy back this item.")

        remaining_bb = [e for idx, e in enumerate(all_bb) if idx != target_idx]

        def _commit_buyback():
            with db.UnitOfWork():
                restored_id = db.atomic_merchant_purchase(
                    req.user_id,
                    str(entry.get("name") or "Item"),
                    str(entry.get("item_type") or "Item"),
                    str(entry.get("effect") or ""),
                    int(entry.get("slot_cost", 1) or 1),
                    buyback_price,
                    character_id=char_id,
                )
                saved = db.upsert_session_shop(
                    req.session_id,
                    storage_node_id,
                    vendor.vendor_key,
                    {
                        "buyback": remaining_bb,
                    },
                )
                return restored_id, saved

        try:
            restored_id, updated_shop = await adb(_commit_buyback)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        updated_char = await _get_session_character(req.user_id, req.session_id)
        pat_state = compute_patronage_state(
            int(updated_shop.get("patronage_points") or 0) if caps["has_patronage"] else 0,
            clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0),
        )
        comfort_patch = await _resolve_live_comfort_patch(req.user_id, req.session_id)
        return {
            "success": True,
            "item_id": int(restored_id),
            "item_name": str(entry.get("name") or "Item"),
            "price_paid": buyback_price,
            "gold": int(updated_char.get("gold", 0) or 0) if updated_char else 0,
            "buyback_items": _filter_buyback_for_player(updated_shop.get("buyback") or [], req.user_id, char_id),
            "patronage": pat_state,
            **comfort_patch,
        }


@router.post("/api/merchant/buyback")
async def merchant_buyback(req: MerchantBuybackRequest, request: Request = None):
    """Restores a same-day sold item owned by the requesting character at exact sell_price with 0 Patronage gain."""
    if int(req.user_id) <= 0 or int(req.session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    eff_canonical = int(db.resolve_canonical_user_id(canonical_id) or canonical_id)
    return await run_idempotent_mutation(
        request,
        eff_canonical,
        "/api/merchant/buyback",
        lambda _handle: _execute_merchant_buyback_locked(req, canonical_id),
    )


def _check_workshop_room_blocks(session: dict) -> None:
    _check_merchant_room_blocks(session)


def _workshop_error_status(message: str) -> int:
    msg_low = str(message or "").lower()
    if any(tok in msg_low for tok in ("pact-bound", "quest-locked", "blacklisted", "restricted", "access denied")):
        return 403
    return 400


def _is_phone_workshop_request(req_mtype: str | None, *, is_phone_shop_param: bool = False) -> bool:
    return bool(is_phone_shop_param or str(req_mtype or "").strip().lower() in _PHONE_MERCHANT_TYPES)


@router.get("/api/merchant/{session_id}/workshop")
async def get_merchant_workshop(
    session_id: int,
    user_id: int = Query(...),
    vendor_key: str | None = Query(None),
    merchant_type: str | None = Query(None),
    is_phone_shop: bool = Query(False),
    preview_theme: str | None = Query(None),
    preview_item_id: int | None = Query(None),
    preview_affix_key: str | None = Query(None),
    spell_action: str | None = Query(None),
    spell_id: str | None = Query(None),
    spell_tier: int = Query(3),
    spell_art: str = Query("any"),
    spell_element: str = Query("any"),
    request: Request = None,
):
    """Evaluates spatially validated physical workshop capabilities, venue caps, and upgrade eligibility."""
    if int(user_id) <= 0 or int(session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    session, canonical_id = await verify_session_participant(request, session_id, user_id)
    await verify_user_access(request, user_id)
    _check_workshop_room_blocks(session)

    char = await _get_session_character(user_id, session_id)
    if not char:
        raise HTTPException(status_code=404, detail="Character not found")

    loc = str(session.get("current_location") or "")
    scen_key = str(session.get("scenario") or "fantasy")
    is_nsfw_eff = scenario_data.is_nsfw_scenario(scen_key) and not is_child_player_profile(session, char)
    settings = await adb(db.get_settings, canonical_id)
    ui_lang = _resolve_ui_lang(char, session, settings)

    merchant_blob_ws = dict(session.get("merchant") or {})
    spatial: dict[str, Any] = {}
    if _is_phone_workshop_request(merchant_type, is_phone_shop_param=bool(is_phone_shop)):
        is_phone_ws = True
    else:
        is_phone_ws = False
        try:
            spatial = await adb(
                _resolve_physical_spatial_state_sync,
                session_id,
                session,
                user_id,
                req_vendor_key=vendor_key,
                req_merchant_type=merchant_type,
                lang=ui_lang,
            )
        except PermissionError as exc:
            if merchant_blob_ws.get("is_phone_shop"):
                is_phone_ws = True
            else:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
    if is_phone_ws:
        eff_mtype = str(merchant_type or "online_general").strip()
        prof = resolve_workshop_profile(eff_mtype, scen_key, location=loc, is_phone_shop=True, is_nsfw=is_nsfw_eff)
        sc_preview = get_spellcraft_preview(
            session=session,
            char=char,
            merchant_type=eff_mtype,
            is_master_venue=bool(prof["is_master_venue"]),
            is_phone_shop=True,
            tier=spell_tier,
            art=spell_art,
            element=spell_element,
            spell_id=spell_id,
            action=spell_action,
        )
        return {
            "workshop_enabled": False,
            "capabilities": dict(prof["capabilities"]),
            "max_quality": prof["max_quality"],
            "max_enchantment": prof["max_enchantment"],
            "magic_enabled": prof["magic_enabled"],
            "is_anomalous": prof["is_anomalous"],
            "venue_tier": prof["venue_tier"],
            "is_master_venue": prof["is_master_venue"],
            "available_themes": [],
            "merchant_type": eff_mtype,
            "gold": char.get("gold", 0),
            "discount_pct": 0,
            "items": [],
            "spellcraft": sc_preview,
        }

    vendor = spatial["selected"]
    is_shop_open = bool(vendor is not None and vendor.is_open)
    eff_mtype = vendor.primary_merchant_type if vendor is not None else "general_merchant"
    eff_mtypes = vendor.merchant_types if vendor is not None else (eff_mtype,)
    is_qm = bool(vendor is not None and vendor.vendor_kind == "quartermaster")
    storage_node_id = _resolve_storage_node_id(vendor, spatial["current_node_id"], loc, is_phone_shop=False)
    caps = _vendor_caps(vendor, loc=loc, node=spatial["current_node"])
    merchant_blob = dict(session.get("merchant") or {})

    scoped_session = _vendor_scoped_session(session, vendor, is_phone_shop=False)
    cur_day = int(spatial["cur_day"])

    def _load_workshop_view() -> dict[str, Any]:
        shop_row = (
            _load_or_import_shop_row_sync(
                session_id, storage_node_id, vendor.vendor_key, merchant_blob, current_turn=int(session.get("turn_count") or 0)
            )
            if vendor is not None
            else None
        )
        if shop_row is not None and vendor is not None:
            shop_row = _check_casualty_replacement_sync(
                session_id, storage_node_id, vendor.vendor_key, shop_row, spatial.get("clerk_row"), bool(caps["has_patronage"])
            )
        clerk_aff, _c, _d = _resolve_clerk_affinity_and_social_sync(session_id, int(char["id"]), vendor)
        with db.ReadUnitOfWork():
            shop_ctx = get_anomalous_shop_faction_context(scoped_session, loc, False, canonical_id)
            if not shop_ctx.get("allowed", True):
                raise PermissionError(shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")
            p_meta = dict((shop_row or {}).get("pricing_meta") or {})
            shop_ctx = _attach_unbaked_spirit_and_pricing_ctx(
                session_id, shop_ctx, p_meta, vendor=vendor, is_phone_shop=False, store_mode=""
            )
            inv_rows = db.get_inventory(user_id, char=char, session_id=session_id) or []
            eq_items = [dict(r) for r in inv_rows if isinstance(r, dict) and (r.get("equipped") or r.get("is_equipped"))]
            cha_disc = compute_charisma_discount(char, {"discount_pct": 0}, equipped_items=eq_items)
            _ws_hag_att, ws_hag_disc, _ws_hag_lock = _effective_haggle_state(shop_row, cur_day)
            h_disc = ws_hag_disc if caps["can_haggle"] else 0
            pat_st = compute_patronage_state(
                int((shop_row or {}).get("patronage_points") or 0) if caps["has_patronage"] else 0,
                clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0),
            )
            disc_pct = min(40, cha_disc + h_disc + (int(pat_st["buy_discount_pct"]) if caps["has_patronage"] else 0))
            prof = resolve_workshop_profile(
                eff_mtype,
                scen_key,
                location=loc,
                is_phone_shop=False,
                shop_faction_archetype=shop_ctx.get("shop_faction_archetype"),
                is_faction_quartermaster=is_qm,
                is_monastic_free_shop=bool(shop_ctx.get("is_monastic_free_shop")),
                is_nsfw=is_nsfw_eff,
                merchant_types=eff_mtypes,
                commerce_tier=vendor.commerce_tier if vendor is not None else None,
            )
            ws_allowed = bool(prof["workshop_enabled"]) and is_shop_open and bool(caps["can_workshop"])
            items_eval = (
                evaluate_workshop_inventory(
                    inv_rows,
                    prof,
                    scenario=scen_key,
                    discount_pct=disc_pct,
                    shop_ctx=shop_ctx,
                    shrine_free_remaining=int(shop_ctx.get("shrine_free_remaining") or 0),
                    preview_theme=preview_theme,
                    preview_item_id=preview_item_id,
                    preview_affix_key=preview_affix_key,
                )
                if ws_allowed
                else []
            )
            inv_by_id = {int(r["id"]): r for r in inv_rows if isinstance(r, dict) and r.get("id") is not None}
            empty_preview = {
                "added_affixes": [],
                "removed_affixes": [],
                "signature_passive_preview": None,
                "stat_deltas": {},
                "warnings": [],
                "mods_to_strip": [],
                "mod_refund_credit": 0,
            }
            for item_eval in items_eval:
                raw_row = inv_by_id.get(int(item_eval.get("item_id") or -1))
                eq_meta = extract_item_envelope(raw_row) if raw_row else {}
                eq_fields = build_enriched_equipment_fields(eq_meta, scenario=scen_key)
                for field_k, field_v in eq_fields.items():
                    if field_k == "mod_slots":
                        item_eval.setdefault(field_k, field_v)
                    else:
                        item_eval[field_k] = field_v
                act_map = item_eval.get("actions") if isinstance(item_eval.get("actions"), dict) else {}
                chosen_preview = None
                for act_k in ("upgrade_enchantment", "upgrade_quality", "cleanse_curse", "reattune", "reforge_affix", "switch_passive", "remove_mod"):
                    act_entry = act_map.get(act_k)
                    if isinstance(act_entry, dict) and act_entry.get("available") and isinstance(act_entry.get("upgrade_preview"), dict):
                        chosen_preview = act_entry["upgrade_preview"]
                        break
                item_eval["upgrade_preview"] = chosen_preview if chosen_preview is not None else dict(empty_preview)
            sess_for_sc = dict(session)
            sess_for_sc["merchant"] = {
                **merchant_blob,
                "shop_faction_archetype": shop_ctx.get("shop_faction_archetype"),
                "is_faction_quartermaster": is_qm,
            }
            sc_preview = get_spellcraft_preview(
                session=sess_for_sc,
                char=char,
                merchant_type=eff_mtype,
                is_master_venue=bool(prof["is_master_venue"]),
                is_phone_shop=False,
                tier=spell_tier,
                art=spell_art,
                element=spell_element,
                spell_id=spell_id,
                action=spell_action,
            )
            if not is_shop_open:
                sc_preview["available"] = False
                sc_preview["reason"] = "The workshop counter is closed."
            return {
                "workshop_enabled": ws_allowed,
                "capabilities": dict(prof["capabilities"]),
                "max_quality": prof["max_quality"],
                "max_enchantment": prof["max_enchantment"],
                "magic_enabled": prof["magic_enabled"],
                "is_anomalous": prof["is_anomalous"],
                "venue_tier": prof["venue_tier"],
                "is_master_venue": prof["is_master_venue"],
                "available_themes": list(prof["available_themes"]),
                "vendor_key": vendor.vendor_key if vendor is not None else "",
                "merchant_type": eff_mtype,
                "gold": char.get("gold", 0),
                "discount_pct": disc_pct,
                "items": items_eval,
                "spellcraft": sc_preview,
            }

    try:
        return await adb(_load_workshop_view)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _execute_workshop_upgrade_locked(req: WorkshopUpgradeRequest, canonical_id: int) -> dict:
    async with distributed_session_lock(req.session_id):
        session = await adb(db.get_session, req.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        _check_workshop_room_blocks(session)
        await _ensure_merchant_session_member(req.session_id, req.user_id, session)

        if _is_phone_workshop_request(req.merchant_type):
            raise HTTPException(
                status_code=400,
                detail="Workshop upgrades are only available in person at physical staffed venues.",
            )

        char_meta = await _get_session_character(req.user_id, req.session_id)
        settings = await adb(db.get_settings, canonical_id)
        ui_lang = _resolve_ui_lang(char_meta, session, settings)
        loc = str(session.get("current_location") or "")
        scen_key = str(session.get("scenario") or "fantasy")

        try:
            spatial = await adb(
                _resolve_physical_spatial_state_sync,
                req.session_id,
                session,
                req.user_id,
                req_vendor_key=req.vendor_key,
                req_merchant_type=req.merchant_type,
                lang=ui_lang,
            )
        except PermissionError as exc:
            if dict(session.get("merchant") or {}).get("is_phone_shop"):
                raise HTTPException(
                    status_code=400,
                    detail="Workshop upgrades are only available in person at physical staffed venues.",
                ) from exc
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        vendor = _enforce_spatial_for_mutation(spatial, ui_lang=ui_lang)
        eff_mtype = vendor.primary_merchant_type
        eff_mtypes = vendor.merchant_types
        is_qm = bool(vendor.vendor_kind == "quartermaster")
        storage_node_id = _resolve_storage_node_id(vendor, spatial["current_node_id"], loc, is_phone_shop=False)
        caps = _vendor_caps(vendor, loc=loc, node=spatial["current_node"])
        if not caps["can_workshop"]:
            raise HTTPException(status_code=400, detail="Workshops are unavailable at this venue.")
        merchant_blob = dict(session.get("merchant") or {})

        scoped_session = _vendor_scoped_session(session, vendor, is_phone_shop=False)
        cur_day = int(spatial["cur_day"])

        def _commit_workshop_upgrade() -> dict[str, Any]:
            with db.UnitOfWork():
                char_row = db.get_character(req.user_id, session_id=req.session_id) or db.get_character(req.user_id)
                if not char_row:
                    raise LookupError("Character not found")
                target_cid = int(char_row["id"])
                inv_rows = db.get_inventory(req.user_id, char=char_row, session_id=req.session_id) or []
                target_item = next(
                    (dict(r) for r in inv_rows if int(r.get("id") or 0) == int(req.item_id)),
                    None,
                )
                if not target_item:
                    raise LookupError("Item not found in inventory")

                shop_row = _load_or_import_shop_row_sync(
                    req.session_id, storage_node_id, vendor.vendor_key, merchant_blob, current_turn=int(session.get("turn_count") or 0)
                )
                if shop_row is not None:
                    shop_row = _check_casualty_replacement_sync(
                        req.session_id, storage_node_id, vendor.vendor_key, shop_row, spatial.get("clerk_row"), bool(caps["has_patronage"])
                    )
                clerk_aff, _c, _d = _resolve_clerk_affinity_and_social_sync(req.session_id, target_cid, vendor)
                shop_ctx = get_anomalous_shop_faction_context(scoped_session, loc, False, canonical_id)
                if not shop_ctx.get("allowed", True):
                    raise PermissionError(shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")
                p_meta = dict((shop_row or {}).get("pricing_meta") or {})
                shop_ctx = _attach_unbaked_spirit_and_pricing_ctx(
                    req.session_id, shop_ctx, p_meta, vendor=vendor, is_phone_shop=False, store_mode=""
                )
                eq_items = [dict(r) for r in inv_rows if isinstance(r, dict) and (r.get("equipped") or r.get("is_equipped"))]
                cha_disc = compute_charisma_discount(char_row, {"discount_pct": 0}, equipped_items=eq_items)
                _wsa_hag_att, wsa_hag_disc, _wsa_hag_lock = _effective_haggle_state(shop_row, cur_day)
                h_disc = wsa_hag_disc if caps["can_haggle"] else 0
                pat_st = compute_patronage_state(
                    int((shop_row or {}).get("patronage_points") or 0) if caps["has_patronage"] else 0,
                    clerk_affinity=(clerk_aff if caps["has_clerk_synergy"] else 0),
                )
                disc_pct = min(40, cha_disc + h_disc + (int(pat_st["buy_discount_pct"]) if caps["has_patronage"] else 0))
                is_child = is_child_player_profile(session, char_row)
                is_nsfw_eff = scenario_data.is_nsfw_scenario(scen_key) and not is_child

                prof = resolve_workshop_profile(
                    eff_mtype,
                    scen_key,
                    location=loc,
                    is_phone_shop=False,
                    shop_faction_archetype=shop_ctx.get("shop_faction_archetype"),
                    is_faction_quartermaster=is_qm,
                    is_monastic_free_shop=bool(shop_ctx.get("is_monastic_free_shop")),
                    is_nsfw=is_nsfw_eff,
                    merchant_types=eff_mtypes,
                    commerce_tier=vendor.commerce_tier,
                )
                if not prof.get("workshop_enabled"):
                    raise ValueError("Workshops are unavailable at this venue.")

                res = apply_workshop_action(
                    target_item,
                    req.action,
                    prof,
                    scenario=scen_key,
                    theme=req.theme,
                    element=req.element,
                    mod_id=req.mod_id,
                    custom_name=req.custom_name,
                    affix_choice_key=req.affix_choice_key,
                    replace_affix_key=req.replace_affix_key,
                    passive_id=req.passive_id,
                    discount_pct=disc_pct,
                    shop_ctx=shop_ctx,
                    shrine_free_remaining=int(shop_ctx.get("shrine_free_remaining") or 0),
                )
                actual_paid = max(0, int(res.get("cost") or 0))
                raw_gold_delta = res.get("gold_delta")
                gold_delta = int(raw_gold_delta) if raw_gold_delta is not None else -actual_paid
                cur_gold = int(char_row.get("gold", 0) or 0)
                if gold_delta < 0 and cur_gold < -gold_delta:
                    need_amount = -gold_delta
                    cur_meta = scenario_data.get_scenario_currency(scen_key)
                    need_fmt = scenario_data.format_scenario_currency(need_amount, scen_key)
                    have_fmt = scenario_data.format_scenario_currency(cur_gold, scen_key)
                    raise ValueError(f"Not enough {cur_meta['name'].lower()}! Need {need_fmt}, have {have_fmt}.")

                if gold_delta != 0:
                    updated_char_bal = db.apply_hp_mp_delta(req.user_id, gold_delta=gold_delta, character_id=target_cid)
                    if updated_char_bal is None:
                        raise RuntimeError(f"Failed to apply workshop gold delta ({gold_delta}) for user {req.user_id}")
                elif req.action == "cleanse_curse" and shop_ctx.get("is_monastic_free_shop"):
                    from mechanics.social.factions.factions_engine import get_anomalous_faction_state, save_anomalous_faction_state

                    a_state = get_anomalous_faction_state(req.session_id, req.user_id)
                    new_claims = int(a_state.get("shrine_free_claims_today", a_state.get("shrine_free_claimed_today", 0)) or 0) + 1
                    a_state["shrine_free_claims_today"] = new_claims
                    a_state["shrine_free_claimed_today"] = new_claims
                    save_anomalous_faction_state(req.session_id, a_state, req.user_id)

                updated_row = db.update_inventory_item(
                    req.user_id,
                    req.item_id,
                    name=res["name"],
                    effect=res["effect"],
                    char=char_row,
                    character_id=target_cid,
                    session_id=req.session_id,
                )
                if not updated_row:
                    raise LookupError("Item not found in inventory")

                db.invalidate_uow_cache()
                fresh_char = db.get_character(req.user_id, session_id=req.session_id) or char_row
                fresh_inv = db.get_inventory(req.user_id, char=fresh_char, session_id=req.session_id) or []
                fresh_eq = db.call_with_supported_kwargs(
                    db.get_equipment,
                    req.user_id,
                    char=fresh_char,
                    session_id=req.session_id,
                ) or {}
                learned_spells_out: list[str] | None = None
                if scenario_data.is_anomalous_incursions_scenario(scen_key) and bool(updated_row.get("equipped")):
                    from mechanics.items.anomalous_gear import sync_equipped_anomalous_spells

                    sync_res = sync_equipped_anomalous_spells(
                        req.user_id,
                        char=fresh_char,
                        character_id=int(fresh_char.get("id") or target_cid),
                        session_id=req.session_id,
                    )
                    if isinstance(sync_res, dict) and isinstance(sync_res.get("learned_spells"), list):
                        learned_spells_out = list(sync_res["learned_spells"])
                    db.invalidate_uow_cache()
                    fresh_char = db.get_character(req.user_id, session_id=req.session_id) or fresh_char
                if learned_spells_out is None:
                    learned_spells_out = list(
                        db.get_learned_spells(
                            req.user_id,
                            char=fresh_char,
                            character_id=int(fresh_char.get("id") or target_cid),
                            session_id=req.session_id,
                        )
                        or ()
                    )
                eq_list = [v for v in fresh_eq.values() if isinstance(v, dict)]
                combat_attrs = calculate_combat_attributes(
                    fresh_char,
                    eq_list,
                    scenario=scen_key,
                    session_id=req.session_id,
                )
                enriched_item = _enrich_inventory_item(dict(updated_row), fresh_char, fresh_eq, scenario=scen_key, is_child=is_child)
                enriched_inv = [_enrich_inventory_item(dict(it), fresh_char, fresh_eq, scenario=scen_key, is_child=is_child) for it in fresh_inv]
                enriched_eq = {
                    s_k: (_enrich_inventory_item(dict(s_v), fresh_char, fresh_eq, scenario=scen_key, is_child=is_child) if isinstance(s_v, dict) else s_v)
                    for s_k, s_v in fresh_eq.items()
                }
                return {
                    "success": True,
                    "action": res["action"],
                    "item": enriched_item,
                    "price_paid": actual_paid,
                    "gold_delta": gold_delta,
                    "refund": int(res.get("refund") or 0),
                    "gold": fresh_char.get("gold", 0),
                    "inventory": enriched_inv,
                    "equipment": enriched_eq,
                    "learned_spells": learned_spells_out,
                    "combat_attributes": serializable_action(combat_attrs),
                    "preview_deltas": res["preview_deltas"],
                    "upgrade_preview": res.get("upgrade_preview"),
                }

        try:
            payload = await adb(_commit_workshop_upgrade)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=_workshop_error_status(str(exc)), detail=str(exc)) from exc

        comfort_patch = await _resolve_live_comfort_patch(req.user_id, req.session_id)
        return {**payload, **comfort_patch}


@router.post("/api/merchant/workshop/upgrade")
async def merchant_workshop_upgrade(req: WorkshopUpgradeRequest, request: Request = None):
    """Performs a deterministic spatially validated physical workshop upgrade, enchant, re-attune, reforge_affix, switch_passive, cleanse, or rename."""
    if int(req.user_id) <= 0 or int(req.session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    await verify_user_access(request, req.user_id)
    eff_canonical = int(db.resolve_canonical_user_id(canonical_id) or canonical_id)
    return await run_idempotent_mutation(
        request,
        eff_canonical,
        "/api/merchant/workshop/upgrade",
        lambda _handle: _execute_workshop_upgrade_locked(req, canonical_id),
    )


async def _execute_workshop_spellcraft_locked(req: WorkshopSpellcraftRequest, canonical_id: int) -> dict:
    async with distributed_session_lock(req.session_id):
        session = await adb(db.get_session, req.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        _check_workshop_room_blocks(session)
        await _ensure_merchant_session_member(req.session_id, req.user_id, session)

        if _is_phone_workshop_request(req.merchant_type):
            raise HTTPException(
                status_code=400,
                detail="Workshop Spellcraft is only available in person at physical staffed venues.",
            )

        char_meta = await _get_session_character(req.user_id, req.session_id)
        settings = await adb(db.get_settings, canonical_id)
        ui_lang = _resolve_ui_lang(char_meta, session, settings)
        loc = str(session.get("current_location") or "")
        scen_key = str(session.get("scenario") or "fantasy")

        try:
            spatial = await adb(
                _resolve_physical_spatial_state_sync,
                req.session_id,
                session,
                req.user_id,
                req_vendor_key=req.vendor_key,
                req_merchant_type=req.merchant_type,
                lang=ui_lang,
            )
        except PermissionError as exc:
            if dict(session.get("merchant") or {}).get("is_phone_shop"):
                raise HTTPException(
                    status_code=400,
                    detail="Workshop Spellcraft is only available in person at physical staffed venues.",
                ) from exc
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        vendor = _enforce_spatial_for_mutation(spatial, ui_lang=ui_lang)
        eff_mtype = vendor.primary_merchant_type
        eff_mtypes = vendor.merchant_types
        is_qm = bool(vendor.vendor_kind == "quartermaster")
        caps = _vendor_caps(vendor, loc=loc, node=spatial["current_node"])
        if not caps["can_workshop"]:
            raise HTTPException(status_code=400, detail="Workshops are unavailable at this venue.")
        merchant_blob = dict(session.get("merchant") or {})

        scoped_session = _vendor_scoped_session(session, vendor, is_phone_shop=False)

        def _commit_spellcraft() -> dict[str, Any]:
            with db.UnitOfWork():
                char_row = db.get_character(req.user_id, session_id=req.session_id) or db.get_character(req.user_id)
                if not char_row:
                    raise LookupError("Character not found")
                target_cid = int(char_row["id"])
                shop_ctx = get_anomalous_shop_faction_context(scoped_session, loc, False, canonical_id)
                if not shop_ctx.get("allowed", True):
                    raise PermissionError(shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")

                is_child = is_child_player_profile(session, char_row)
                is_nsfw_eff = scenario_data.is_nsfw_scenario(scen_key) and not is_child
                prof = resolve_workshop_profile(
                    eff_mtype,
                    scen_key,
                    location=loc,
                    is_phone_shop=False,
                    shop_faction_archetype=shop_ctx.get("shop_faction_archetype"),
                    is_faction_quartermaster=is_qm,
                    is_monastic_free_shop=bool(shop_ctx.get("is_monastic_free_shop")),
                    is_nsfw=is_nsfw_eff,
                    merchant_types=eff_mtypes,
                    commerce_tier=vendor.commerce_tier,
                )
                sess_for_sc = dict(session)
                sess_for_sc["merchant"] = {
                    **merchant_blob,
                    "shop_faction_archetype": shop_ctx.get("shop_faction_archetype"),
                    "is_faction_quartermaster": is_qm,
                }
                res = apply_spellcraft_action(
                    session=sess_for_sc,
                    char=dict(char_row),
                    action=req.action,
                    merchant_type=eff_mtype,
                    is_master_venue=bool(prof.get("is_master_venue")),
                    is_phone_shop=False,
                    choice_key=req.choice_key,
                    spell_id=req.spell_id,
                    slot_index=req.slot_index,
                    tier=req.tier,
                    art=req.art,
                    element=req.element,
                )

                gold_delta = int(res.get("gold_delta") or 0)
                if gold_delta != 0:
                    updated_char_bal = db.apply_hp_mp_delta(req.user_id, gold_delta=gold_delta, character_id=target_cid)
                    if updated_char_bal is None:
                        raise RuntimeError(f"Failed to apply spellcraft gold delta ({gold_delta}) for user {req.user_id}")

                if res["action"] == "commission_grimoire" and isinstance(res.get("procedural_spell"), dict):
                    db.learn_spell(
                        req.user_id,
                        str(res["spell_id"]),
                        spell_data=res["procedural_spell"],
                        char=char_row,
                        character_id=target_cid,
                        session_id=req.session_id,
                    )
                    db.update_spell_progress(
                        req.user_id,
                        {"spell_commission_count": res["skill_progress"].get("spell_commission_count", 0)},
                        char=char_row,
                        character_id=target_cid,
                        session_id=req.session_id,
                    )
                else:
                    db.update_spell_progress(
                        req.user_id,
                        {
                            "inscribed_spell_runes": res["skill_progress"].get("inscribed_spell_runes", {}),
                            "spell_reforge_counts": res["skill_progress"].get("spell_reforge_counts", {}),
                        },
                        char=char_row,
                        character_id=target_cid,
                        session_id=req.session_id,
                    )

                db.invalidate_uow_cache()
                fresh_char = db.get_character(req.user_id, session_id=req.session_id) or char_row
                fresh_progress = db.get_skill_progress(fresh_char)
                fresh_learned = db.get_learned_spells(req.user_id, char=fresh_char, character_id=target_cid, session_id=req.session_id)
                sc_preview = get_spellcraft_preview(
                    session=sess_for_sc,
                    char=fresh_char,
                    merchant_type=eff_mtype,
                    is_master_venue=bool(prof.get("is_master_venue")),
                    is_phone_shop=False,
                    tier=3 if req.tier is None else int(req.tier),
                    art=req.art,
                    element=req.element,
                    spell_id=res.get("spell_id") or req.spell_id,
                    action=res["action"],
                )
                return {
                    "success": True,
                    "action": res["action"],
                    "spell_id": res["spell_id"],
                    "cost": int(res.get("cost") or 0),
                    "price_paid": int(res.get("cost") or 0),
                    "gold_delta": gold_delta,
                    "gold": int(fresh_char.get("gold") or 0),
                    "runes": list(res.get("runes") or []),
                    "rune_id": res.get("rune_id"),
                    "replaced_rune": res.get("replaced_rune"),
                    "procedural_spell": res.get("procedural_spell"),
                    "learned_spells": fresh_learned,
                    "skill_progress": fresh_progress,
                    "spellcraft": sc_preview,
                }

        try:
            return await adb(_commit_spellcraft)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=_workshop_error_status(str(exc)), detail=str(exc)) from exc


@router.post("/api/merchant/workshop/spellcraft")
async def merchant_workshop_spellcraft(req: WorkshopSpellcraftRequest, request: Request = None):
    """Performs deterministic spatially validated Workshop Spellcraft (inscribe_rune, reforge_rune, or commission_grimoire)."""
    if int(req.user_id) <= 0 or int(req.session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    await verify_user_access(request, req.user_id)
    eff_canonical = int(db.resolve_canonical_user_id(canonical_id) or canonical_id)
    return await run_idempotent_mutation(
        request,
        eff_canonical,
        "/api/merchant/workshop/spellcraft",
        lambda _handle: _execute_workshop_spellcraft_locked(req, canonical_id),
    )
