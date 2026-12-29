from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

_PHONE_MERCHANT_TYPES = frozenset({"online_general", "online_delivery", "school_mart"})

import db
from db import adb
from content import character_data as cd
from content import scenario_data
from mechanics.combat import is_in_combat
from mechanics.system.text_bounds import DISPLAY_TITLE_MAX_LEN, truncate_display_text
from mechanics.economy.merchant import (
    build_festival_stall_store_entry,
    generate_merchant_shop,
    generate_grounded_merchant_rumors,
    reveal_hidden_node_from_rumor,
    get_store_key,
    get_or_create_merchant_catalogue,
    update_merchant_catalogue,
    get_anomalous_shop_faction_context,
    compute_charisma_discount,
    compute_item_resale_payout,
    compute_effective_shop_item_price,
    mark_vault_requisition_claimed,
    stamp_discounted_purchase_metadata,
    validate_or_clear_faction_quartermaster,
)
from mechanics.economy.merchant.shop_generator import _resolve_shop_calendar_context
from mechanics.economy.online_store import (
    SCHOOL_MART_STUDENT_DISCOUNT_PCT,
    STORE_MODE_ONLINE_GENERAL,
    STORE_MODE_SCHOOL_MART,
    compute_phone_item_badges,
    get_eligible_phone_store_categories,
    infer_item_category,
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
from mechanics.world.locations import (
    get_available_merchant_types_for_location,
    is_school_scenario,
)
from mechanics.system.skill_check import resolve_check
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
    MerchantSellRequest,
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


def _resolve_validated_request_merchant_type(
    req_mtype: str | None,
    merchant: dict,
    loc: str,
    scen_key: str,
) -> str:
    """Reject client-supplied merchant_type overrides that are not active or permitted at `loc`."""
    fallback_mtype = str(merchant.get("merchant_type") or "")
    if merchant.get("is_phone_shop") or fallback_mtype.strip().lower() in _PHONE_MERCHANT_TYPES:
        fallback_mtype = ""
    req_clean = str(req_mtype or "").strip()
    if not req_clean or req_clean == fallback_mtype:
        return fallback_mtype
    loc_stores = get_available_merchant_types_for_location(
        loc,
        scen_key=scen_key,
        include_festival_stall=True,
    ) or []
    allowed_loc_types = {str(s.get("type") or "").strip() for s in loc_stores if isinstance(s, dict) and s.get("type")}
    if req_clean in allowed_loc_types:
        return req_clean
    return fallback_mtype


def _enforce_active_physical_merchant_type(
    req_mtype: str | None,
    merchant: dict,
    loc: str,
    scen_key: str,
) -> str:
    """Enforce that physical shop mutations match the currently loaded merchant stall."""
    active_mtype = str(merchant.get("merchant_type") or "").strip()
    if merchant.get("is_phone_shop") or active_mtype.lower() in _PHONE_MERCHANT_TYPES:
        active_mtype = ""
    req_clean = str(req_mtype or "").strip()
    if req_clean and active_mtype and req_clean != active_mtype:
        raise HTTPException(
            status_code=409,
            detail="Active merchant stall has changed. Please reload the shop.",
        )
    return _resolve_validated_request_merchant_type(req_mtype, merchant, loc, scen_key)


def _validate_or_clear_faction_quartermaster(session_id: int, loc: str, merchant: dict) -> tuple[bool, dict]:
    """Verify `is_faction_quartermaster` is anchored to a Faction HQ; clear stale flags if not."""
    return validate_or_clear_faction_quartermaster(session_id, loc, merchant)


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


def _attach_shop_pricing_multipliers(
    shop_ctx: dict[str, Any],
    merchant: dict[str, Any] | None,
    catalogue: dict[str, Any] | None = None,
    *,
    is_phone_shop: bool = False,
) -> dict[str, Any]:
    """Attach festival/clerk shop multipliers when prices are unbaked (v2 single-source-of-truth pricing)."""
    cat_d = catalogue if isinstance(catalogue, dict) else {}
    m_d = merchant if isinstance(merchant, dict) else {}
    is_unbaked = bool(cat_d.get("unbaked_pricing")) if cat_d else bool(m_d.get("unbaked_pricing"))
    if is_unbaked:
        fest_raw = (
            cat_d.get("festival_discount_multiplier")
            if ("festival_discount_multiplier" in cat_d and cat_d.get("festival_discount_multiplier") is not None)
            else m_d.get("festival_discount_multiplier")
        )
        fest_m = float(fest_raw if fest_raw is not None else 1.0)
        clerk_raw = (
            cat_d.get("friend_clerk_multiplier")
            if ("friend_clerk_multiplier" in cat_d and cat_d.get("friend_clerk_multiplier") is not None)
            else m_d.get("friend_clerk_multiplier")
        )
        clerk_m = 1.0 if is_phone_shop else float(clerk_raw if clerk_raw is not None else 1.0)
        shop_ctx["festival_discount_multiplier"] = fest_m
        shop_ctx["friend_clerk_multiplier"] = clerk_m
        if fest_m < 1.0 and not shop_ctx.get("is_monastic_free_shop"):
            shop_ctx["is_festival_discounted_shop"] = True
        if clerk_m < 1.0 and not is_phone_shop:
            shop_ctx["is_friend_discounted_shop"] = True
    return shop_ctx


def _annotate_stock_items(
    raw_stock: list[dict],
    shop_ctx: dict,
    discount_pct: int,
    *,
    equipment: dict[str, Any] | None = None,
    char: dict[str, Any] | None = None,
) -> list[dict]:
    """Annotate in-stock merchant items with effective prices, faction pricing, Quick-Belt, and `vs_equipped` badges."""
    annotated: list[dict] = []
    eq_map = equipment if isinstance(equipment, dict) else {}
    scen_val = str((char or {}).get("scenario") or shop_ctx.get("scenario") or "fantasy")
    is_combat_val = bool(scenario_data.is_combat_enabled(scen_val))
    gender_val = str((char or {}).get("gender") or "Male")
    for item in raw_stock or []:
        if not isinstance(item, dict) or not str(item.get("name") or "").strip() or _stock_item_qty(item) <= 0:
            continue
        base_price = 0 if (item.get("is_birthday_treat") or item.get("price") == 0) else int(item.get("price", 15) or 15)
        final_price = compute_effective_shop_item_price(item, shop_ctx=shop_ctx, discount_pct=discount_pct)
        entry = dict(item)
        entry["base_price"] = base_price
        entry["final_price"] = final_price
        if shop_ctx.get("pricing_badge"):
            entry["faction_pricing_badge"] = shop_ctx["pricing_badge"]
        env_meta = extract_item_envelope(entry)
        entry["tier"] = _resolve_item_tier(entry, env_meta)
        entry["seasonal_badges"] = extract_seasonal_item_badges(entry, eq_meta=env_meta)
        itype_low = str(entry.get("item_type") or env_meta.get("item_type") or "").strip().lower()
        is_consumable_row = (
            itype_low in ("potion", "food", "drink", "consumable", "throwable", "remedy", "elixir")
            or bool(parse_consumable_metadata(entry))
        )
        if is_consumable_row:
            cons_badges = format_consumable_shop_badges(
                entry,
                scenario=scen_val,
                is_combat_enabled=is_combat_val,
            )
            if cons_badges:
                entry["stat_badges"] = cons_badges
        elif itype_low not in ("misc", "gift", "spellbook", "key item", "quest"):
            is_wp = (
                itype_low in ("weapon", "main weapon", "off-hand weapon")
                or str(entry.get("slot") or "").strip() in ("Weapon", "Main Weapon", "Off-Hand Weapon")
            )
            stat_list = format_equipment_stat_badges(
                env_meta,
                is_weapon=is_wp,
                is_narrative=False,
                scenario=scen_val,
            )
            if stat_list:
                entry["stat_badges"] = stat_list
            valid_slots = classify_item_valid_slots(entry, scenario=scen_val, gender=gender_val)
            raw_slot = str(entry.get("slot") or env_meta.get("slot") or "").strip()
            target_slot = valid_slots[0] if valid_slots else (normalize_slot_alias(raw_slot) or "")
            if target_slot:
                cur_eq_item = eq_map.get(target_slot)
                cur_eq_meta = parse_equipment_metadata(cur_eq_item) if isinstance(cur_eq_item, dict) else {}
                entry["vs_equipped"] = build_vs_equipped_rows(
                    env_meta,
                    cur_eq_meta,
                    target_slot=target_slot,
                    is_weapon_slot=is_wp,
                    has_equipped=isinstance(cur_eq_item, dict),
                )
        annotated.append(entry)
    return annotated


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
            if not sess_view.get("seasonal_mechanics_intensity"):
                host_uid = int(sess_view.get("host_user_id") or 0)
                cap = int(sess_view.get("capacity") or 1)
                is_mp = cap > 1 or str(sess_view.get("mode") or "solo").strip().lower() != "solo"
                if not (is_mp and host_uid > 0 and int(user_id) != host_uid):
                    if u_cfg.get("seasonal_mechanics_intensity"):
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
                "block_chance": int(combat_attrs.get("block_chance", 0) or 0),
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


def _resolve_open_venue_stall(
    *,
    session_id: int,
    loc: str,
    scen_key: str,
    cur_day: int,
    cur_min: int,
    turn_no: int,
    skip_type: str,
    venue_avail: dict,
    is_anom_scen: bool,
) -> tuple[str, dict] | None:
    """Finds an open specialist stall or roamer at a multi-stall venue when default merchant_type is off-shift."""
    loc_stores = get_available_merchant_types_for_location(loc, scen_key=scen_key) or []
    open_archs = list(((venue_avail.get("staff_npc") or {}).get("basic_info") or {}).get("merchant_archetypes") or [])
    cand_order: list[str] = []
    for raw_arch in open_archs:
        arch_name = str(raw_arch or "").strip()
        if arch_name and arch_name != skip_type and arch_name not in cand_order and not (is_anom_scen and arch_name in ("spellbook_merchant", "magic_merchant")):
            cand_order.append(arch_name)
    for store_entry in loc_stores:
        st = str(store_entry.get("type") or "").strip()
        if st and st != skip_type and st not in cand_order and not (is_anom_scen and st in ("spellbook_merchant", "magic_merchant")):
            cand_order.append(st)
    for cand in cand_order:
        res = evaluate_shop_staff_availability(
            session_id,
            location_str=loc,
            merchant_type=cand,
            is_phone_shop=False,
            scen_key=scen_key,
            current_day=cur_day,
            current_minute=cur_min,
            turn_number=turn_no,
        )
        if res.get("available"):
            return cand, res
    return None


@router.get("/api/merchant/{session_id}")
async def get_merchant_shop(
    session_id: int,
    user_id: int = Query(...),
    merchant_type: str | None = Query(None),
    is_phone_shop: bool = Query(False),
    store_mode: str | None = Query(None),
    request: Request = None,
):
    """Fetches or generates the active merchant shop (or Smartphone E-Shop) stock and player sell valuations."""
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
    ui_lang = str(
        (m_u_set or {}).get("ui_language")
        or (m_u_set or {}).get("language")
        or session.get("ui_language")
        or session.get("language")
        or "en"
    )

    merchant = dict(session.get("merchant") or {})
    cur_day = int(session.get("current_day", 1) or 1)
    cur_min = int(session.get("current_minute", 480) or 480)
    loc = session.get("current_location", "")
    scen_key = session.get("scenario", "fantasy")
    player_profile = resolve_player_age_profile(session, char)
    is_student = bool(player_profile.get("is_student"))
    in_combat = bool(session.get("in_combat") or is_in_combat(session))

    if is_phone_shop and is_school_mart_requested(store_mode) and not is_student:
        raise HTTPException(status_code=403, detail="SchoolMart student store is only available to student characters.")
    effective_store_mode = (
        normalize_phone_store_mode(store_mode, is_student=is_student)
        if is_phone_shop
        else ""
    )

    if is_phone_shop and merchant_type and (MERCHANT_ARCHETYPES.get(merchant_type) or {}).get("in_person_only"):
        raise HTTPException(
            status_code=403,
            detail="Sanctuary spirit merchants trade strictly in person and never accept remote Smartphone E-Shop orders.",
        )
    explicit_merchant_type = str(merchant_type or "").strip() or None
    prev_m_type = merchant.get("merchant_type") or "general_merchant"
    m_type = (
        ("school_mart" if effective_store_mode == STORE_MODE_SCHOOL_MART else "online_delivery")
        if is_phone_shop
        else (explicit_merchant_type or prev_m_type)
    )
    from content.scenario_data import is_anomalous_incursions_scenario as _is_anom_merch
    is_anom_scen = bool(_is_anom_merch(scen_key))
    if is_anom_scen and m_type in ("spellbook_merchant", "magic_merchant"):
        m_type = "general_merchant"
    # If player explicitly switches store tabs at a street location, clear stale Quartermaster flag
    if not is_phone_shop and explicit_merchant_type and merchant.get("is_faction_quartermaster"):
        merchant["is_faction_quartermaster"] = False
        merchant.pop("quartermaster_faction_arch", None)
    pre_shop_ctx = await adb(
        get_anomalous_shop_faction_context,
        session,
        loc,
        is_phone_shop,
        user_id,
    )
    if not pre_shop_ctx.get("allowed", True):
        raise HTTPException(status_code=403, detail=pre_shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")
    is_monastic_member_shrine = (
        not is_phone_shop
        and pre_shop_ctx.get("shop_faction_archetype") == "monastic_order"
        and pre_shop_ctx.get("player_faction_archetype") == "monastic_order"
    )

    is_qm_active = False
    if not is_phone_shop:
        is_qm_active, updated_m = await adb(_validate_or_clear_faction_quartermaster, session_id, loc, merchant)
        merchant.clear()
        merchant.update(updated_m)

    shop_avail: dict | None = None
    is_shop_open = True
    shop_closed_reason = ""
    staff_keeper_name = ""
    valid_loc_types: list[str] = []
    if not is_phone_shop and not explicit_merchant_type and not is_qm_active:
        loc_stores_init = get_available_merchant_types_for_location(loc, scen_key=scen_key) or []
        valid_loc_types = [
            str(s.get("type") or "").strip()
            for s in loc_stores_init
            if s.get("type") and not (is_anom_scen and s.get("type") in ("spellbook_merchant", "magic_merchant"))
        ]
        if valid_loc_types and m_type not in valid_loc_types:
            m_type = valid_loc_types[0]
    if not is_phone_shop and not is_qm_active:
        turn_no = int(session.get("turn_count") or 0)
        shop_avail = await adb(
            evaluate_shop_staff_availability,
            session_id,
            location_str=loc,
            merchant_type=m_type,
            is_phone_shop=False,
            scen_key=scen_key,
            current_day=cur_day,
            current_minute=cur_min,
            turn_number=turn_no,
            lang=ui_lang,
        )
        if not shop_avail.get("available") and not explicit_merchant_type:
            venue_avail = await adb(
                evaluate_shop_staff_availability,
                session_id,
                location_str=loc,
                merchant_type="",
                is_phone_shop=False,
                scen_key=scen_key,
                current_day=cur_day,
                current_minute=cur_min,
                turn_number=turn_no,
                lang=ui_lang,
            )
            if venue_avail.get("available"):
                picked = await adb(
                    _resolve_open_venue_stall,
                    session_id=session_id,
                    loc=loc,
                    scen_key=scen_key,
                    cur_day=cur_day,
                    cur_min=cur_min,
                    turn_no=turn_no,
                    skip_type=m_type,
                    venue_avail=venue_avail,
                    is_anom_scen=is_anom_scen,
                )
                if picked is not None:
                    m_type, shop_avail = picked
            elif venue_avail.get("reason"):
                shop_avail = venue_avail

        if shop_avail and shop_avail.get("reason") == "club_quartermaster" and valid_loc_types and m_type not in valid_loc_types:
            m_type = "club_merchant" if "club_merchant" in valid_loc_types else valid_loc_types[0]

        is_shop_open = bool(shop_avail.get("available"))
        if not is_shop_open:
            shop_closed_reason = str(shop_avail.get("reason") or "no_merchant")
        elif shop_avail.get("staff_npc"):
            staff_keeper_name = str(shop_avail["staff_npc"].get("name") or "").strip()

    switched_store = bool(
        not is_phone_shop
        and not is_monastic_member_shrine
        and m_type != prev_m_type
        and (bool(explicit_merchant_type) or is_shop_open)
    )
    store_key = (
        f"{loc or 'monastic_shrine'}:monastic_shrine_daily"
        if is_monastic_member_shrine
        else get_store_key(
            merchant,
            is_phone_shop=is_phone_shop,
            merchant_type=m_type,
            location=loc,
            store_mode=effective_store_mode,
        )
    )

    stock_field = (
        ("school_mart_stock" if effective_store_mode == STORE_MODE_SCHOOL_MART else "phone_stock")
        if is_phone_shop
        else "stock"
    )
    moved_store = bool(
        not is_phone_shop
        and not is_monastic_member_shrine
        and merchant.get("active_store_key")
        and store_key != merchant.get("active_store_key")
    )
    cal_sig_ctx = await adb(
        _resolve_shop_calendar_context,
        session,
        scen_key,
        [(dict(char), [])],
        store_kind=(effective_store_mode if is_phone_shop else "merchant"),
    )
    fest_shop_sig = str((cal_sig_ctx or {}).get("festival_shop_sig") or "")
    has_existing_catalogue = isinstance(merchant.get("catalogues"), dict) and store_key in merchant["catalogues"]
    catalogue, needs_restock = get_or_create_merchant_catalogue(
        merchant,
        store_key,
        cur_day,
        cur_min,
        festival_shop_sig=fest_shop_sig,
    )
    if (
        is_phone_shop
        and effective_store_mode == STORE_MODE_ONLINE_GENERAL
        and (
            is_legacy_flat_phone_stock(merchant.get(stock_field))
            or is_legacy_flat_phone_stock((catalogue or {}).get("stock"))
        )
    ):
        needs_restock = True
        merchant[stock_field] = []

    if is_shop_open and needs_restock and (
        switched_store
        or moved_store
        or not merchant.get(stock_field)
        or has_existing_catalogue
    ):
        inv = await adb(db.get_inventory, user_id, char=char)
        party = [(dict(char), inv)]
        arch_meta = MERCHANT_ARCHETYPES.get(m_type, MERCHANT_ARCHETYPES.get("general_merchant", {}))
        restock_name = (
            ("SchoolMart Campus Store" if effective_store_mode == STORE_MODE_SCHOOL_MART else "Express E-Shop Delivery")
            if is_phone_shop
            else (staff_keeper_name or (arch_meta.get("title") if (switched_store or moved_store) else (merchant.get("flavor_name") or arch_meta.get("title") or "Local Merchant")))
        )
        try:
            gen_kwargs = {
                "party": party,
                "merchant_name": restock_name,
                "merchant_description": (
                    arch_meta.get("intro_template", "Order daily essentials for fast delivery.")
                    if is_phone_shop
                    else (arch_meta.get("intro_template") if (switched_store or moved_store) else (merchant.get("flavor_description") or ""))
                ),
                "session": session,
                "is_phone_shop": is_phone_shop,
                "merchant_type": m_type,
            }
            if is_phone_shop:
                gen_kwargs["store_mode"] = effective_store_mode
            try:
                from mechanics.attributes import evaluate_attribute_passives
                from mechanics.combat.attributes import compute_effective_special_modifiers

                _shop_eq_r = [dict(it) for it in (inv or ()) if isinstance(it, dict) and (it.get("equipped") or it.get("is_equipped"))]
                _shop_spec_r = compute_effective_special_modifiers(char or {}, _shop_eq_r)
                _shop_eff_r = _shop_spec_r.get("effective") or {}
                _shop_base_r = (char or {}).get("_base_stats") if isinstance((char or {}).get("_base_stats"), dict) else (_shop_spec_r.get("base") or {})
                _shop_rare_b = float(
                    evaluate_attribute_passives(_shop_eff_r, _shop_base_r, actor_role="player", is_non_combat=True)["non_combat_mods"].get(
                        "rare_find_bonus", 0.0
                    ) or 0.0
                )
                gen_kwargs["rare_find_bonus"] = _shop_rare_b
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                pass
            shop_data = await generate_merchant_shop(**gen_kwargs)
        except Exception:
            if is_phone_shop:
                from mechanics.economy.online_store import build_phone_store_catalog

                cur_meta_fb = scenario_data.get_scenario_currency(scen_key)
                fb_child = bool((cal_sig_ctx or {}).get("is_child_player"))
                fb_nsfw = False if (effective_store_mode == STORE_MODE_SCHOOL_MART or fb_child) else scenario_data.is_nsfw_scenario(scen_key)
                shop_data = build_phone_store_catalog(
                    scen_key,
                    store_mode=effective_store_mode,
                    day=cur_day,
                    is_nsfw=fb_nsfw,
                    player_level=int(char.get("level", 1) or 1),
                    currency=cur_meta_fb.get("name", "Credits"),
                    season=(cal_sig_ctx or {}).get("season"),
                    active_festival_ids=(cal_sig_ctx or {}).get("active_festival_ids"),
                    eve_festival_ids=(cal_sig_ctx or {}).get("eve_festival_ids"),
                    is_furry=(cal_sig_ctx or {}).get("is_furry"),
                    lang=str((cal_sig_ctx or {}).get("lang") or "en"),
                    shop_cache_bust_token=str((cal_sig_ctx or {}).get("shop_cache_bust_token") or ""),
                    season_length=session.get("season_length"),
                    calendar_state=(
                        session.get("calendar_state")
                        if isinstance(session.get("calendar_state"), dict)
                        else session.get("calendar_state_json")
                    ),
                    is_child_player=fb_child,
                )
            else:
                shop_data = {
                    "intro_narrative": arch_meta.get("intro_template") or "Browse wares and trade gear.",
                    "stock": [
                        {"name": "Express Energy Drink", "item_type": "Drink", "description": "Restores 10 HP and 10 MP.", "price": 20, "quantity": 3, "tier": 2},
                        {"name": "Artisan Gift Box", "item_type": "Gift", "description": "A thoughtful gift for a close friend.", "price": 35, "quantity": 2, "tier": 2},
                    ],
                    "rumors": await adb(generate_grounded_merchant_rumors, session_id, scen_key),
                }
        catalogue = update_merchant_catalogue(
            merchant,
            store_key,
            shop_data,
            cur_day,
            cur_min,
            festival_shop_sig=fest_shop_sig,
        )
        merchant[stock_field] = catalogue.get("stock", [])
        if not is_phone_shop:
            merchant["festival_shop_sig"] = fest_shop_sig
            merchant["is_phone_shop"] = False
            merchant["is_phone_shop"] = False
            merchant["merchant_type"] = m_type
            merchant["in_person_only"] = bool(shop_data.get("in_person_only") or arch_meta.get("in_person_only"))
            merchant["active_store_key"] = store_key
            merchant["intro_narrative"] = catalogue.get("intro_narrative", "")
            merchant["rumors"] = catalogue.get("rumors", [])
            merchant["haggle_attempts"] = catalogue.get("haggle_attempts", 0)
            merchant["discount_pct"] = catalogue.get("discount_pct", 0)
            merchant["is_festival_discounted_shop"] = bool(catalogue.get("is_festival_discounted_shop"))
            merchant["festival_discount_multiplier"] = float(catalogue.get("festival_discount_multiplier") or 1.0)
            merchant["is_friend_discounted_shop"] = bool(catalogue.get("is_friend_discounted_shop"))
            merchant["friend_clerk_multiplier"] = float(catalogue.get("friend_clerk_multiplier") or 1.0)
            merchant["unbaked_pricing"] = bool(catalogue.get("unbaked_pricing"))
            merchant["available"] = True
            merchant["restock_day"] = cur_day
        await adb(db.save_merchant_state, session_id, merchant)
    elif is_shop_open and catalogue:
        needs_sync = (
            switched_store
            or moved_store
            or not merchant.get(stock_field)
            or (not is_phone_shop and bool(merchant.get("is_phone_shop")))
        )
        sig_dirty = (not is_phone_shop) and str(merchant.get("festival_shop_sig") or "") != fest_shop_sig
        was_phone_flag = False
        if needs_sync:
            merchant[stock_field] = catalogue.get("stock", [])
            if not is_phone_shop:
                was_phone_flag = bool(merchant.get("is_phone_shop"))
                merchant["is_phone_shop"] = False
                merchant["merchant_type"] = m_type
                merchant["in_person_only"] = bool((MERCHANT_ARCHETYPES.get(m_type) or {}).get("in_person_only"))
                merchant["active_store_key"] = store_key
                merchant["intro_narrative"] = catalogue.get("intro_narrative", "")
                merchant["rumors"] = catalogue.get("rumors", [])
                merchant["haggle_attempts"] = catalogue.get("haggle_attempts", merchant.get("haggle_attempts", 0))
                merchant["discount_pct"] = catalogue.get("discount_pct", merchant.get("discount_pct", 0))
                merchant["is_festival_discounted_shop"] = bool(catalogue.get("is_festival_discounted_shop"))
                merchant["festival_discount_multiplier"] = float(catalogue.get("festival_discount_multiplier") or 1.0)
                merchant["is_friend_discounted_shop"] = bool(catalogue.get("is_friend_discounted_shop"))
                merchant["friend_clerk_multiplier"] = float(catalogue.get("friend_clerk_multiplier") or 1.0)
                merchant["unbaked_pricing"] = bool(catalogue.get("unbaked_pricing"))
                merchant["available"] = True
                merchant["restock_day"] = int(catalogue.get("restock_day") or cur_day)
        if sig_dirty or needs_sync:
            if not is_phone_shop:
                merchant["festival_shop_sig"] = fest_shop_sig
            if not is_phone_shop and "restock_day" not in merchant:
                merchant["restock_day"] = int(catalogue.get("restock_day") or cur_day)
            if switched_store or moved_store or was_phone_flag or sig_dirty:
                await adb(db.save_merchant_state, session_id, merchant)

    _shop_eq_map = await adb(db.get_equipment, user_id, char=char, session_id=session_id) if char else {}
    _shop_eq_items = [dict(v) for v in (_shop_eq_map or {}).values() if isinstance(v, dict)]
    if is_phone_shop:
        if effective_store_mode == STORE_MODE_SCHOOL_MART:
            cha_disc = _compute_charisma_discount(char, {"discount_pct": 0}, equipped_items=_shop_eq_items)
            student_discount_pct = SCHOOL_MART_STUDENT_DISCOUNT_PCT
            discount_pct = min(40, student_discount_pct + cha_disc)
        else:
            student_discount_pct = 0
            discount_pct = 0
    else:
        student_discount_pct = 0
        discount_pct = _compute_charisma_discount(char, merchant, equipped_items=_shop_eq_items)
    shop_ctx = await adb(
        get_anomalous_shop_faction_context,
        session,
        loc,
        is_phone_shop,
        user_id,
    )
    _attach_shop_pricing_multipliers(shop_ctx, merchant, catalogue, is_phone_shop=is_phone_shop)
    if not shop_ctx.get("allowed", True):
        raise HTTPException(status_code=403, detail=shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")
    raw_stock = list(merchant.get(stock_field) or (catalogue.get("stock", []) if catalogue else []) or ())
    if (
        shop_ctx.get("shop_faction_archetype") == "monastic_order"
        and shop_ctx.get("player_faction_archetype") == "monastic_order"
    ):
        raw_stock = [dict(s_it) if isinstance(s_it, dict) else s_it for s_it in raw_stock[:3]]
        for s_it in raw_stock:
            if isinstance(s_it, dict) and int(s_it.get("quantity", 1) or 1) > 1:
                s_it["quantity"] = 1
    if is_shop_open and not is_phone_shop:
        bday_treat_bundle = await adb(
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
        if bday_treat_bundle is not None:
            treat_item, _treat_key, _treat_yr, _treat_day = bday_treat_bundle
            raw_stock = [treat_item, *raw_stock]
    cur_eq_map = (
        await adb(db.call_with_supported_kwargs, db.get_equipment, user_id, char=char, session_id=session_id)
        if is_shop_open
        else {}
    )
    stock = (
        _annotate_stock_items(raw_stock, shop_ctx, discount_pct, equipment=cur_eq_map, char=char)
        if is_shop_open
        else []
    )
    if is_phone_shop:
        eff_combat_flag = bool(scenario_data.is_combat_enabled(scen_key))
        for st_it in stock:
            if isinstance(st_it, dict):
                if not st_it.get("category"):
                    st_it["category"] = infer_item_category(st_it, store_mode=effective_store_mode)
                if not st_it.get("badges"):
                    st_it["badges"] = compute_phone_item_badges(
                        st_it,
                        scenario=scen_key,
                        is_combat_enabled=eff_combat_flag,
                    )

    # Compute sellable items from player inventory
    is_child_shop = is_child_player_profile(session, char)
    inv_items = await adb(db.get_inventory, user_id, char=char, session_id=session_id)
    sellable = []
    for it in inv_items:
        it_dict = dict(it)
        sell_price, reject_reason = compute_item_resale_payout(it_dict, session, char)
        if reject_reason:
            continue
        enriched_sell = _enrich_inventory_item(
            it_dict,
            char,
            cur_eq_map,
            scenario=scen_key,
            is_child=is_child_shop,
        )
        emb_sell_meta = _extract_embedded_envelope_meta(it_dict)
        clean_sell = strip_raw_json_envelopes(enriched_sell.get("clean_effect"))
        if not clean_sell:
            clean_sell = (
                strip_raw_json_envelopes(it_dict.get("effect"))
                or str(emb_sell_meta.get("description") or emb_sell_meta.get("caption") or "").strip()
                or str(it_dict.get("description") or "").strip()
                or str(it_dict.get("name") or "Item").strip()
            )
        enriched_sell["clean_effect"] = clean_sell
        enriched_sell["tier"] = _resolve_item_tier(it_dict, emb_sell_meta)
        enriched_sell["sell_price"] = sell_price
        sellable.append(enriched_sell)

    available_stores = []
    loc_node_id = str(session.get("current_node_id") or "").strip()
    is_spirit_market_loc = False
    if not is_phone_shop:
        loc_stores = get_available_merchant_types_for_location(loc, scen_key=scen_key)
        seen_types = set()
        for s in loc_stores:
            st = s.get("type", "general_merchant")
            if _is_anom_merch(scen_key) and st in ("spellbook_merchant", "magic_merchant"):
                continue
            seen_types.add(st)
            available_stores.append({
                "type": st,
                "title": s.get("title", st),
                "emoji": s.get("emoji", "🛍️"),
                "description": s.get("intro_template", "")
            })
        if isinstance(shop_avail, dict):
            extra_archs = list(shop_avail.get("open_merchant_archetypes") or ())
            if not extra_archs and isinstance(shop_avail.get("staff_npc"), dict):
                extra_archs = list(((shop_avail["staff_npc"].get("basic_info") or {}).get("merchant_archetypes")) or ())
            for st_raw in extra_archs:
                st = str(st_raw or "").strip()
                if not st or st in seen_types or (_is_anom_merch(scen_key) and st in ("spellbook_merchant", "magic_merchant")):
                    continue
                if st in MERCHANT_ARCHETYPES:
                    arch = MERCHANT_ARCHETYPES[st]
                    seen_types.add(st)
                    available_stores.append({
                        "type": st,
                        "title": arch.get("title", st),
                        "emoji": arch.get("emoji", "🛍️"),
                        "description": arch.get("intro_template", ""),
                    })
        from mechanics.world.locations.spirit_realm.folklore_spirit_realm import is_node_in_spirit_realm
        in_spirit_realm_loc = await adb(is_node_in_spirit_realm, session_id, loc_node_id) if loc_node_id else False
        is_spirit_market_loc = bool(
            in_spirit_realm_loc
            or any(
                (MERCHANT_ARCHETYPES.get(s.get("type"), {}) or {}).get("is_night_market_stall")
                for s in loc_stores
            )
        )
        # Ensure specialist tabs are browsable in standard fantasy/sci-fi hubs (suppressed at Veiled Night Market / Spirit Realm stalls)
        from content.scenario_data import is_anomalous_incursions_scenario
        default_tabs = (
            []
            if is_spirit_market_loc
            else (
                ["school_merchant", "cafe_merchant", "clothes_merchant", "gift_merchant"]
                if is_school_scenario(scen_key)
                else (
                    ["general_merchant", "weapon_merchant", "armor_merchant", "potion_merchant", "food_merchant"]
                    if is_anomalous_incursions_scenario(scen_key)
                    else ["general_merchant", "weapon_merchant", "armor_merchant", "potion_merchant", "magic_merchant", "spellbook_merchant", "food_merchant"]
                )
            )
        )
        for dt in default_tabs:
            if dt not in seen_types and dt in MERCHANT_ARCHETYPES:
                arch = MERCHANT_ARCHETYPES[dt]
                available_stores.append({
                    "type": dt,
                    "title": arch.get("title", dt),
                    "emoji": arch.get("emoji", "🛍️"),
                    "description": arch.get("intro_template", "")
                })
        if "festival_stall" not in seen_types:
            fs_entry = build_festival_stall_store_entry(loc)
            if fs_entry is not None:
                available_stores.append(fs_entry)

    raw_rumors = [] if is_phone_shop else (merchant.get("rumors") or [])
    normalized_rumors = []
    for r in raw_rumors:
        if isinstance(r, str):
            normalized_rumors.append({"text": r, "revealed": False})
        elif isinstance(r, dict):
            r_entry = {
                "text": r.get("text", ""),
                "revealed": bool(r.get("revealed", False)),
                "succeeded": r.get("succeeded", True),
            }
            for _rk in ("linked_quest_id", "linked_node_id", "linked_npc", "linked_location"):
                if r.get(_rk):
                    r_entry[_rk] = r[_rk]
            normalized_rumors.append(r_entry)

    arch_info = MERCHANT_ARCHETYPES.get(m_type, {})
    if is_phone_shop:
        from mechanics.phone import get_phone_branding

        ph_brand = get_phone_branding(scen_key, session=session, is_student=is_student, language=ui_lang)
        if effective_store_mode == STORE_MODE_SCHOOL_MART:
            merchant_name = ph_brand.get("school_shop_app_name", "SchoolMart")
            merchant_desc = "Student co-op essentials with automatic -20% student discount."
        else:
            merchant_name = ph_brand.get("shop_app_name", "Online Store")
            merchant_desc = "Order food, drinks, meds, gifts, apparel, and tactical supplies for fast doorstep delivery."
    else:
        merchant_name = (
            staff_keeper_name or (arch_info.get("title") if (switched_store or moved_store) else (merchant.get("flavor_name") or arch_info.get("title") or "Traveling Merchant"))
        )
        if not is_shop_open:
            merchant_desc = str((shop_avail or {}).get("reason_message") or "This shop is currently closed.")
        else:
            merchant_desc = merchant.get("intro_narrative") or merchant.get("flavor_description") or arch_info.get("intro_template") or "Browse wares and trade gear."
    haggle_attempts = 0 if is_phone_shop else int(merchant.get("haggle_attempts", 0) or 0)
    haggle_discount_pct = 0 if is_phone_shop else int(merchant.get("discount_pct", 0) or 0)
    phone_categories = (
        get_eligible_phone_store_categories(
            scen_key,
            store_mode=effective_store_mode,
            is_nsfw=scenario_data.is_nsfw_scenario(scen_key),
        )
        if is_phone_shop
        else []
    )
    delivery_blocked_reason = (
        "Courier delivery is unavailable while in active combat."
        if (is_phone_shop and in_combat)
        else ""
    )

    from mechanics.world.events.spirit_realm_events import get_active_spirit_events
    active_spirit_evts = await adb(get_active_spirit_events, session_id)
    active_evt_keys = {str(e.get("template_key") or "") for e in (active_spirit_evts or []) if isinstance(e, dict)}
    fair_active = "evt_spirit_twin_moon_fair" in active_evt_keys
    auction_active = "evt_spirit_midnight_curio_auction" in active_evt_keys
    lanterns_active = "evt_spirit_drifting_lanterns" in active_evt_keys

    raw_cat_mult = (catalogue or {}).get("festival_discount_multiplier")
    raw_ctx_mult = (cal_sig_ctx or {}).get("festival_discount_multiplier")
    raw_merch_mult = None if is_phone_shop else merchant.get("festival_discount_multiplier")
    eff_fest_disc_mult = 1.0
    if not bool((cal_sig_ctx or {}).get("is_stasis")) and (is_phone_shop or is_shop_open):
        cand_list = (raw_cat_mult, raw_ctx_mult)
        if raw_cat_mult is None and raw_ctx_mult is None:
            cand_list = (raw_merch_mult,)
        for cand_m in cand_list:
            try:
                cand_val = float(cand_m if cand_m is not None else 1.0)
            except (TypeError, ValueError):
                cand_val = 1.0
            if 0.0 < cand_val < 1.0:
                eff_fest_disc_mult = cand_val
                break

    workshop_profile = resolve_workshop_profile(
        m_type,
        scen_key,
        location=loc,
        is_phone_shop=is_phone_shop,
        shop_faction_archetype=shop_ctx.get("shop_faction_archetype"),
        is_faction_quartermaster=bool(is_qm_active),
        is_monastic_free_shop=bool(shop_ctx.get("is_monastic_free_shop")),
        is_nsfw=scenario_data.is_nsfw_scenario(scen_key) and not is_child_player_profile(session, char),
    )
    if not is_phone_shop and not is_shop_open:
        workshop_enabled_out = False
    else:
        workshop_enabled_out = bool(workshop_profile.get("workshop_enabled"))

    return {
        "available": True if is_phone_shop else is_shop_open,
        "shop_closed_reason": "" if is_phone_shop else shop_closed_reason,
        "staff_keeper": "" if is_phone_shop else staff_keeper_name,
        "is_phone_shop": is_phone_shop,
        "workshop_enabled": workshop_enabled_out,
        "workshop_capabilities": dict(workshop_profile.get("capabilities") or {}),
        "is_night_market": is_spirit_market_loc,
        "twin_moon_fair_active": bool(fair_active),
        "curio_auction_active": bool(auction_active),
        "drifting_lanterns_active": bool(lanterns_active),
        "store_mode": effective_store_mode if is_phone_shop else "",
        "categories": phone_categories,
        "in_combat": in_combat,
        "delivery_blocked_reason": delivery_blocked_reason,
        "student_discount_pct": student_discount_pct,
        "merchant_type": m_type,
        "available_stores": available_stores,
        "merchant_name": merchant_name,
        "flavor_name": merchant_name,
        "merchant_description": merchant_desc,
        "greeting": merchant_desc,
        "discount_pct": discount_pct,
        "haggle_discount_pct": haggle_discount_pct,
        "haggle_attempts": haggle_attempts,
        "haggle_attempts_left": max(0, 3 - haggle_attempts),
        "gold": char.get("gold", 0),
        "stock": stock,
        "inventory": stock,
        "pinned_seasonal_items": [dict(x) for x in stock if isinstance(x, dict) and (x.get("festival_limited") or x.get("seasonal_tag"))],
        "festival_shop_sig": fest_shop_sig,
        "festival_discount_multiplier": eff_fest_disc_mult,
        "sellable_items": sellable,
        "rumors": normalized_rumors
    }


@router.post("/api/merchant/haggle")
async def merchant_haggle(req: MerchantHaggleRequest, request: Request = None):
    """Attempts a Charisma + Luck skill check to haggle for an extra +10% shop discount (up to 3 attempts)."""
    if int(req.user_id) <= 0 or int(req.session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    async with distributed_session_lock(req.session_id):
        session = await adb(db.get_session, req.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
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
        await _ensure_merchant_session_member(req.session_id, req.user_id, session)

        char = await _get_session_character(req.user_id, req.session_id)
        if not char:
            raise HTTPException(status_code=404, detail="Character not found")

        merchant = dict(session.get("merchant") or {})
        is_phone = bool(req.is_phone_shop)
        if is_phone:
            await ensure_realm_comms_available(req.session_id, session=session)
            raise HTTPException(
                status_code=400,
                detail="Haggling is only available in person at physical merchant stalls.",
            )
        is_qm_haggle = False
        if not is_phone:
            is_qm_haggle, updated_m = await adb(
                _validate_or_clear_faction_quartermaster,
                req.session_id,
                session.get("current_location") or "",
                merchant,
            )
            merchant.clear()
            merchant.update(updated_m)
        if not is_phone and not is_qm_haggle:
            loc_str = session.get("current_location") or ""
            scen_str = session.get("scenario") or "fantasy"
            val_mtype = _enforce_active_physical_merchant_type(req.merchant_type, merchant, loc_str, scen_str)
            shop_avail = await adb(
                evaluate_shop_staff_availability,
                req.session_id,
                location_str=loc_str,
                merchant_type=val_mtype,
                is_phone_shop=False,
                scen_key=scen_str,
                current_day=session.get("current_day"),
                current_minute=session.get("current_minute"),
                turn_number=int(session.get("turn_count") or 0),
                lang=str(session.get("ui_language") or session.get("language") or "en"),
            )
            if not shop_avail.get("available"):
                raise HTTPException(
                    status_code=400,
                    detail=shop_avail.get("reason_message") or "The merchant counter is closed.",
                )
        attempts = int(merchant.get("haggle_attempts", 0) or 0)
        if attempts >= 3:
            raise HTTPException(status_code=400, detail="The merchant has grown tired of haggling (3/3 attempts used).")

        requirement = 4 + attempts * 2
        settings = await adb(db.get_settings, canonical_id)
        check_mode = (settings or {}).get("debug_check_mode", "off")
        _haggle_eq_map = await adb(db.get_equipment, canonical_id, char=char, session_id=req.session_id) if char else {}
        _haggle_eq_items = [dict(v) for v in (_haggle_eq_map or {}).values() if isinstance(v, dict)]
        from mechanics.attributes import evaluate_attribute_passives
        from mechanics.combat.attributes import compute_effective_special_modifiers

        _haggle_spec = compute_effective_special_modifiers(char, _haggle_eq_items)
        _haggle_eff = _haggle_spec.get("effective") or {}
        _haggle_base = char.get("_base_stats") if isinstance(char.get("_base_stats"), dict) else (_haggle_spec.get("base") or {})
        _haggle_passives = evaluate_attribute_passives(_haggle_eff, _haggle_base, actor_role="player", is_non_combat=True)
        _barter_edge = int((_haggle_passives.get("check_edges") or {}).get("barter", 0) or 0)
        _haggle_nc = _haggle_passives.get("non_combat_mods") or {}
        _haggle_cha = max(1, int(_haggle_eff.get("CHA", char.get("cha", 1)) or 1)) + _barter_edge
        _haggle_luk = max(1, int(_haggle_eff.get("LUK", char.get("luk", 1)) or 1))
        check = resolve_check(
            _haggle_cha,
            requirement,
            _haggle_luk,
            check_mode=check_mode,
            zero_crit_fail_at_50=bool(_haggle_nc.get("zero_crit_fail_at_50_pct_odds")),
            crit_fail_soften_chance=float(_haggle_nc.get("non_combat_crit_fail_soften", 0.0) or 0.0),
        )

        merchant["haggle_attempts"] = attempts + 1
        if check.succeeded:
            merchant["discount_pct"] = min(30, int(merchant.get("discount_pct", 0) or 0) + 10)
            note = (
                f"{char['name']} haggles skillfully! ({check.chance}% chance — {check.tier_label}) "
                f"Shop haggle discount increased to -{merchant['discount_pct']}%!"
            )
        else:
            note = (
                f"{char['name']}'s haggling falls flat ({check.chance}% chance — {check.tier_label}). "
                f"Prices remain unchanged."
            )

        active_key = merchant.get("active_store_key")
        if not bool(req.is_phone_shop) and active_key and isinstance(merchant.get("catalogues"), dict) and active_key in merchant["catalogues"]:
            merchant["catalogues"][active_key]["haggle_attempts"] = merchant["haggle_attempts"]
            merchant["catalogues"][active_key]["discount_pct"] = merchant.get("discount_pct", 0)

        await adb(db.save_merchant_state, req.session_id, merchant)
        total_discount = _compute_charisma_discount(char, merchant, equipped_items=_haggle_eq_items)
        haggle_shop_ctx = await adb(
            get_anomalous_shop_faction_context,
            session,
            session.get("current_location", ""),
            bool(req.is_phone_shop),
            canonical_id,
        )
        _haggle_cat = (
            (merchant.get("catalogues") or {}).get(active_key)
            if (not bool(req.is_phone_shop) and active_key and isinstance(merchant.get("catalogues"), dict))
            else None
        )
        _attach_shop_pricing_multipliers(haggle_shop_ctx, merchant, _haggle_cat, is_phone_shop=bool(req.is_phone_shop))
        raw_haggle_stock = list(
            (merchant.get("phone_stock") if bool(req.is_phone_shop) else merchant.get("stock"))
            or (
                (merchant.get("catalogues") or {}).get(active_key, {}).get("stock", [])
                if (not bool(req.is_phone_shop) and active_key and isinstance(merchant.get("catalogues"), dict))
                else []
            )
        )
        if (
            haggle_shop_ctx.get("shop_faction_archetype") == "monastic_order"
            and haggle_shop_ctx.get("player_faction_archetype") == "monastic_order"
        ):
            raw_haggle_stock = [dict(s_it, quantity=1) if isinstance(s_it, dict) and int(s_it.get("quantity", 1) or 1) > 1 else s_it for s_it in raw_haggle_stock[:3]]
        cur_eq_map = await adb(db.call_with_supported_kwargs, db.get_equipment, req.user_id, char=char, session_id=req.session_id)
        annotated_stock = _annotate_stock_items(raw_haggle_stock, haggle_shop_ctx, total_discount, equipment=cur_eq_map, char=char)

        return {
            "success": True,
            "haggle_succeeded": check.succeeded,
            "chance": check.chance,
            "tier_label": check.tier_label,
            "haggle_attempts": merchant["haggle_attempts"],
            "haggle_attempts_left": max(0, 3 - merchant["haggle_attempts"]),
            "haggle_discount_pct": int(merchant.get("discount_pct", 0) or 0),
            "discount_pct": total_discount,
            "stock": annotated_stock,
            "message": note,
        }


@router.post("/api/merchant/rumor")
async def merchant_reveal_rumor(req: MerchantRumorRequest, request: Request = None):
    """Runs a Charisma check to investigate a merchant rumor and logs it to the session Quest & Clue Caseboard."""
    if int(req.user_id) <= 0 or int(req.session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    _, canonical_id = await verify_session_participant(request, req.session_id, req.user_id)
    async with distributed_session_lock(req.session_id):
        session = await adb(db.get_session, req.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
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
        await _ensure_merchant_session_member(req.session_id, req.user_id, session)

        char = await _get_session_character(req.user_id, req.session_id)
        if not char:
            raise HTTPException(status_code=404, detail="Character not found")

        merchant = dict(session.get("merchant") or {})
        raw_rumors = list(merchant.get("rumors") or [])
        rumors = [
            {"text": r, "revealed": False} if isinstance(r, str) else dict(r)
            for r in raw_rumors
        ]

        if req.rumor_index < 0 or req.rumor_index >= len(rumors):
            raise HTTPException(status_code=404, detail="Rumor not found")

        target_rumor = rumors[req.rumor_index]
        if target_rumor.get("revealed"):
            return {
                "success": True,
                "already_revealed": True,
                "rumor_succeeded": bool(target_rumor.get("succeeded", True)),
                "rumor_text": target_rumor.get("text", ""),
                "message": "This rumor has already been investigated.",
                "rumors": rumors,
            }

        settings = await adb(db.get_settings, canonical_id)
        check_mode = (settings or {}).get("debug_check_mode", "off")
        check = resolve_check(int(char.get("cha", 1) or 1), 5, int(char.get("luk", 1) or 1), check_mode=check_mode)

        target_rumor["revealed"] = True
        target_rumor["succeeded"] = check.succeeded
        rumors[req.rumor_index] = target_rumor
        merchant["rumors"] = rumors

        active_key = merchant.get("active_store_key")
        if active_key and isinstance(merchant.get("catalogues"), dict) and active_key in merchant["catalogues"]:
            merchant["catalogues"][active_key]["rumors"] = rumors

        await adb(db.save_merchant_state, req.session_id, merchant)

        rumor_text = target_rumor.get("text", "")
        if check.succeeded and rumor_text:
            new_history = game_engine.push_history(
                session.get("history", []),
                f"[Rumor] {char['name']} learned: {rumor_text}"
            )
            await adb(
                db.save_session_scene,
                req.session_id,
                session.get("scene_title", ""),
                session.get("narrative", ""),
                session.get("choices", []),
                new_history
            )
            linked_qid = str(target_rumor.get("linked_quest_id") or "").strip()
            linked_nid = str(target_rumor.get("linked_node_id") or "").strip()
            if linked_nid:
                await adb(reveal_hidden_node_from_rumor, req.session_id, linked_nid)
            if linked_qid or linked_nid:
                cur_ch = await adb(db.get_session_chapter, req.session_id) or 1
                await adb(
                    db.add_session_clue,
                    session_id=req.session_id,
                    title=truncate_display_text(rumor_text, DISPLAY_TITLE_MAX_LEN),
                    lead_text=rumor_text,
                    category="testimonial",
                    source_location=session.get("current_location", "Merchant Shop"),
                    linked_npc=str(target_rumor.get("linked_npc") or merchant.get("flavor_name") or merchant.get("name") or "Merchant"),
                    quest_id=linked_qid,
                    chapter=cur_ch,
                )
                msg = f'"{rumor_text}" — Logged to your Clue Caseboard!'
            else:
                msg = f'"{rumor_text}"'
        else:
            msg = f"{char['name']} couldn't get a straight answer ({check.chance}% chance — {check.tier_label})."

        return {
            "success": True,
            "rumor_succeeded": check.succeeded,
            "chance": check.chance,
            "tier_label": check.tier_label,
            "rumor_text": rumor_text if check.succeeded else "",
            "message": msg,
            "rumors": rumors,
        }


async def _execute_merchant_buy_locked(req: MerchantBuyRequest, canonical_id: int) -> dict:
    async with distributed_adventure_lock(canonical_id, req.session_id):
        session = await adb(db.get_session, req.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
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
        await _ensure_merchant_session_member(req.session_id, req.user_id, session)

        char = await _get_session_character(req.user_id, req.session_id)
        if not char:
            raise HTTPException(status_code=404, detail="Character not found")

        merchant = dict(session.get("merchant") or {})
        is_qm_buy = False
        if not bool(req.is_phone_shop):
            is_qm_buy, updated_m = await adb(
                _validate_or_clear_faction_quartermaster,
                req.session_id,
                session.get("current_location") or "",
                merchant,
            )
            merchant.clear()
            merchant.update(updated_m)
        if not bool(req.is_phone_shop) and not is_qm_buy:
            buy_loc = session.get("current_location") or ""
            buy_scen = session.get("scenario") or "fantasy"
            val_buy_mtype = _enforce_active_physical_merchant_type(req.merchant_type, merchant, buy_loc, buy_scen)
            shop_avail = await adb(
                evaluate_shop_staff_availability,
                req.session_id,
                location_str=buy_loc,
                merchant_type=val_buy_mtype,
                is_phone_shop=False,
                scen_key=buy_scen,
                current_day=session.get("current_day"),
                current_minute=session.get("current_minute"),
                turn_number=int(session.get("turn_count") or 0),
                lang=str(session.get("ui_language") or session.get("language") or "en"),
            )
            if not shop_avail.get("available"):
                raise HTTPException(
                    status_code=400,
                    detail=shop_avail.get("reason_message") or "The shop is currently closed.",
                )
        m_arch = MERCHANT_ARCHETYPES.get(str(merchant.get("merchant_type") or merchant.get("type") or ""), {})
        is_in_person_store = bool(merchant.get("in_person_only") or m_arch.get("in_person_only"))
        buy_player_profile = resolve_player_age_profile(session, char)
        buy_is_student = bool(buy_player_profile.get("is_student"))
        buy_store_mode = ""
        target_name_low = req.item_name.strip().lower()
        if req.is_phone_shop:
            await ensure_realm_comms_available(req.session_id, session=session)
            if is_school_mart_requested(req.store_mode) and not buy_is_student:
                raise HTTPException(status_code=403, detail="SchoolMart student store is only available to student characters.")
            if bool(session.get("in_combat") or is_in_combat(session)):
                raise HTTPException(status_code=400, detail="Courier delivery is unavailable while in active combat.")
            buy_store_mode = normalize_phone_store_mode(req.store_mode, is_student=buy_is_student)
            stock_field = "school_mart_stock" if buy_store_mode == STORE_MODE_SCHOOL_MART else "phone_stock"
            phone_list = list(merchant.get(stock_field) or [])
            in_phone_stock = any(
                isinstance(s, dict) and str(s.get("name") or "").strip().lower() == target_name_low
                for s in phone_list
            )
            in_person_match = any(
                isinstance(s, dict) and str(s.get("name") or "").strip().lower() == target_name_low
                for s in (merchant.get("stock") or [])
            )
            explicit_in_person_req = bool(
                (MERCHANT_ARCHETYPES.get(str(req.merchant_type or ""), {}) or {}).get("in_person_only")
            )
            if explicit_in_person_req or (is_in_person_store and not in_phone_stock and (not phone_list or in_person_match)):
                raise HTTPException(
                    status_code=403,
                    detail="Sanctuary spirit merchants trade strictly in person and never accept remote Smartphone E-Shop orders.",
                )
        else:
            stock_field = "stock"
        buy_scen_key = str(session.get("scenario") or "fantasy")
        catalogues_buy = merchant.get("catalogues")
        buy_cat: dict | None = None
        if isinstance(catalogues_buy, dict):
            if req.is_phone_shop:
                p_cat_key_buy = "phone_school_mart" if buy_store_mode == STORE_MODE_SCHOOL_MART else "phone_shop"
                cand_cat = catalogues_buy.get(p_cat_key_buy)
            else:
                eff_cat_key_buy = merchant.get("active_store_key") or get_store_key(
                    merchant,
                    is_phone_shop=False,
                    merchant_type=str(merchant.get("merchant_type") or ""),
                    location=str(session.get("current_location") or ""),
                )
                cand_cat = catalogues_buy.get(eff_cat_key_buy) if eff_cat_key_buy else None
            if isinstance(cand_cat, dict):
                buy_cat = cand_cat

        cal_sig_ctx = await adb(
            _resolve_shop_calendar_context,
            session,
            buy_scen_key,
            [(dict(char), [])],
            store_kind=(buy_store_mode if req.is_phone_shop else "merchant"),
        )
        cur_fest_sig = str((cal_sig_ctx or {}).get("festival_shop_sig") or "")
        if isinstance(buy_cat, dict) and int(buy_cat.get("restock_day", 1) or 0) <= 0:
            raise HTTPException(
                status_code=409,
                detail="Shop inventory was refreshed. Please reload the shop before purchasing.",
            )
        if buy_cat is None and "restock_day" in merchant and int(merchant.get("restock_day") or 0) <= 0:
            raise HTTPException(
                status_code=409,
                detail="Shop inventory was refreshed. Please reload the shop before purchasing.",
            )
        saved_sig = str(
            (
                buy_cat.get("festival_shop_sig")
                if isinstance(buy_cat, dict)
                else ("" if req.is_phone_shop else merchant.get("festival_shop_sig"))
            )
            or ""
        )
        if saved_sig and cur_fest_sig and saved_sig != cur_fest_sig:
            raise HTTPException(
                status_code=409,
                detail="Seasonal shop inventory has expired. Please reload the shop before purchasing.",
            )

        stock_item: dict[str, Any] = {}
        is_virtual_birthday_treat = False
        bday_treat_award_key = ""
        bday_treat_year = 0
        bday_treat_day = 0
        stock = list(merchant.get(stock_field) or [])
        target_idx = next(
            (
                idx
                for idx, s in enumerate(stock)
                if isinstance(s, dict)
                and str(s.get("name") or "").strip().lower() == target_name_low
                and _stock_item_qty(s) > 0
            ),
            None,
        )
        if target_idx is None:
            if not req.is_phone_shop:
                treat_uid = int(char.get("user_id") or canonical_id or req.user_id)
                t_set = (await adb(db.get_settings, treat_uid) or {}) if treat_uid else {}
                treat_lang = str(
                    (t_set or {}).get("ui_language")
                    or (t_set or {}).get("language")
                    or session.get("ui_language")
                    or session.get("language")
                    or "en"
                )
                eff_buy_mtype = str(req.merchant_type or merchant.get("merchant_type") or merchant.get("type") or "")
                treat_status, virtual_treat, award_k, t_yr, t_day = await adb(
                    _inspect_virtual_birthday_treat_buy,
                    req.session_id,
                    session,
                    char,
                    user_id=treat_uid,
                    item_name=req.item_name,
                    merchant_type=eff_buy_mtype,
                    location=str(session.get("current_location") or ""),
                    lang=treat_lang,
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
                raise HTTPException(status_code=404, detail=f"Item '{req.item_name}' is not in stock")
        else:
            stock_item = dict(stock[target_idx])
        stock_meta = stock_item.get("metadata") if isinstance(stock_item.get("metadata"), dict) else {}
        if (stock_item.get("festival_limited") or stock_meta.get("festival_limited")) and (
            (cal_sig_ctx or {}).get("is_stasis") or not (cal_sig_ctx or {}).get("active_festival_ids")
        ):
            raise HTTPException(
                status_code=409,
                detail="This festival-limited item is no longer available.",
            )
        eff_combat_buy = (
            False
            if (req.is_phone_shop and buy_store_mode == STORE_MODE_SCHOOL_MART)
            else bool(scenario_data.is_combat_enabled(buy_scen_key))
        )
        buy_is_child_player = is_child_player_profile(session, char)
        eff_nsfw_buy = (
            False
            if (
                buy_is_child_player
                or (req.is_phone_shop and buy_store_mode == STORE_MODE_SCHOOL_MART)
            )
            else bool(scenario_data.is_nsfw_scenario(buy_scen_key))
        )
        eff_furry_buy = bool(scenario_data.has_tag(buy_scen_key, "furry"))
        is_nsfw_stock_item = bool(
            stock_item.get("requires_nsfw")
            or stock_meta.get("requires_nsfw")
            or str(stock_item.get("category") or stock_meta.get("category") or "").strip().lower() == "adult"
            or str(stock_item.get("store_category") or stock_meta.get("store_category") or "").strip().lower() == "adult"
        )
        if (stock_item.get("combat_only") or stock_meta.get("combat_only")) and not eff_combat_buy:
            raise HTTPException(status_code=403, detail="Combat gear is not available in this scenario or store.")
        if is_nsfw_stock_item and not eff_nsfw_buy:
            raise HTTPException(status_code=403, detail="This item is not enabled for the current scenario or store.")
        if (stock_item.get("requires_furry") or stock_meta.get("requires_furry")) and not eff_furry_buy:
            raise HTTPException(status_code=403, detail="This item is not available for the current scenario.")
        if (stock_item.get("requires_spirit_bazaar") or stock_meta.get("requires_spirit_bazaar")) and (
            req.is_phone_shop or not (cal_sig_ctx or {}).get("include_spirit_bazaar")
        ):
            raise HTTPException(
                status_code=403,
                detail="Spirit Bazaar wares are only available in person during the Dusk Confluence Bazaar.",
            )
        if req.is_phone_shop and (
            stock_meta.get("in_person_only")
            or stock_meta.get("folklore_village")
        ):
            raise HTTPException(
                status_code=403,
                detail="Sanctuary spirit relics can only be acquired in person within the veiled enclave.",
            )
        _buy_eq_map = await adb(db.get_equipment, canonical_id, char=char, session_id=req.session_id) if char else {}
        _buy_eq_items = [dict(v) for v in (_buy_eq_map or {}).values() if isinstance(v, dict)]
        if req.is_phone_shop:
            if buy_store_mode == STORE_MODE_SCHOOL_MART:
                discount_pct = min(40, SCHOOL_MART_STUDENT_DISCOUNT_PCT + _compute_charisma_discount(char, {"discount_pct": 0}, equipped_items=_buy_eq_items))
            else:
                discount_pct = 0
        else:
            discount_pct = _compute_charisma_discount(char, merchant, equipped_items=_buy_eq_items)
        shop_ctx = await adb(
            get_anomalous_shop_faction_context,
            session,
            session.get("current_location", ""),
            bool(req.is_phone_shop),
            canonical_id,
        )
        _attach_shop_pricing_multipliers(shop_ctx, merchant, buy_cat, is_phone_shop=bool(req.is_phone_shop))
        if not shop_ctx.get("allowed", True):
            raise HTTPException(status_code=403, detail=shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")
        if shop_ctx.get("shrine_daily_exhausted"):
            raise HTTPException(status_code=400, detail="Daily Sacred Shrine provisions (3/3) have been claimed today. Stock refreshes tomorrow morning.")
        price = compute_effective_shop_item_price(stock_item, shop_ctx=shop_ctx, discount_pct=discount_pct)

        if (char.get("gold", 0) or 0) < price:
            scen_key = session.get("scenario", "fantasy")
            cur_meta = scenario_data.get_scenario_currency(scen_key)
            need_fmt = scenario_data.format_scenario_currency(price, scen_key)
            have_fmt = scenario_data.format_scenario_currency(char.get("gold", 0) or 0, scen_key)
            raise HTTPException(
                status_code=400,
                detail=f"Not enough {cur_meta['name'].lower()}! Need {need_fmt}, have {have_fmt}.",
            )

        slot_cost = int(stock_item.get("slot_cost", 1) or 1)

        # Embed anti-exploit resale metadata (universal across anomalous shops, SchoolMart, festival/seasonal & mystery items)
        item_eff = str(stock_item.get("effect") or stock_item.get("description", ""))
        is_anom_purchase = scenario_data.is_anomalous_incursions_scenario(session.get("scenario", ""))
        stock_name_low = str(stock_item.get("name") or "").strip().lower()
        is_seasonal_or_mystery = bool(
            stock_item.get("festival_limited")
            or stock_item.get("seasonal_tag")
            or stock_item.get("mystery_kind")
            or any(k in stock_name_low for k in ("angpao", "renewal egg"))
        )

        if (
            is_anom_purchase
            or buy_store_mode == STORE_MODE_SCHOOL_MART
            or int(discount_pct or 0) > 0
            or is_seasonal_or_mystery
            or shop_ctx.get("is_monastic_free_shop")
            or shop_ctx.get("is_public_discounted_shop")
            or shop_ctx.get("is_event_discounted_shop")
            or shop_ctx.get("is_cult_discounted_shop")
            or shop_ctx.get("is_festival_discounted_shop")
            or bool(merchant.get("is_festival_discounted_shop"))
            or float(merchant.get("festival_discount_multiplier") or 1.0) < 1.0
            or bool(merchant.get("is_friend_discounted_shop"))
            or bool((buy_cat or {}).get("is_festival_discounted_shop"))
            or float((buy_cat or {}).get("festival_discount_multiplier") or 1.0) < 1.0
            or bool((buy_cat or {}).get("is_friend_discounted_shop"))
        ):
            item_eff = stamp_discounted_purchase_metadata(
                item_eff,
                price,
                shrine_sacred_grant=bool(shop_ctx.get("is_monastic_free_shop") and price == 0),
                public_requisition_item=bool(shop_ctx.get("is_public_discounted_shop")),
            )

        if not is_virtual_birthday_treat:
            # Decrement stock quantity on a working copy before atomic commit
            stock_item["quantity"] = max(0, _stock_item_qty(stock_item) - 1)
            if stock_item["quantity"] <= 0:
                stock.pop(target_idx)
            else:
                stock[target_idx] = stock_item
            merchant[stock_field] = stock

            # Sync with active catalogue if present
            active_key = merchant.get("active_store_key")
            catalogues = merchant.get("catalogues")
            if isinstance(catalogues, dict):
                if req.is_phone_shop:
                    p_cat_key = "phone_school_mart" if buy_store_mode == STORE_MODE_SCHOOL_MART else "phone_shop"
                    if isinstance(catalogues.get(p_cat_key), dict):
                        catalogues[p_cat_key]["stock"] = stock
                else:
                    eff_cat_key = active_key or get_store_key(
                        merchant,
                        is_phone_shop=False,
                        merchant_type=str(merchant.get("merchant_type") or ""),
                        location=str(session.get("current_location") or ""),
                    )
                    if eff_cat_key and isinstance(catalogues.get(eff_cat_key), dict):
                        catalogues[eff_cat_key]["stock"] = stock

        claimed_reqs = (
            mark_vault_requisition_claimed(session, stock_item.get("name", ""))
            if stock_item.get("is_vault_requisition")
            else None
        )

        target_char_id = int(char["id"])

        def _commit_merchant_purchase():
            with db.UnitOfWork():
                if is_virtual_birthday_treat and bday_treat_award_key:
                    from mechanics.world.calendar import parse_calendar_state, prune_player_birthday_awarded

                    fresh_meta = db.get_session_meta(req.session_id) or {}
                    fresh_cal = parse_calendar_state(fresh_meta.get("calendar_state"))
                    existing_awards = fresh_cal.get("player_birthday_awarded") if isinstance(fresh_cal.get("player_birthday_awarded"), dict) else {}
                    if bday_treat_award_key in existing_awards:
                        raise ValueError("__BIRTHDAY_TREAT_ALREADY_CLAIMED__")
                bought_id = db.atomic_merchant_purchase(
                    req.user_id,
                    stock_item["name"],
                    stock_item.get("item_type", "Item"),
                    item_eff,
                    slot_cost,
                    price,
                    character_id=target_char_id,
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
                    new_claims = int(a_state.get("shrine_free_claims_today", a_state.get("shrine_free_claimed_today", 0)) or 0) + 1
                    a_state["shrine_free_claims_today"] = new_claims
                    a_state["shrine_free_claimed_today"] = new_claims
                    save_anomalous_faction_state(req.session_id, a_state, req.user_id)
                if claimed_reqs is not None:
                    db.update_session(req.session_id, extra={"anomalous_vault_requisitions": claimed_reqs})
                if not is_virtual_birthday_treat:
                    db.save_merchant_state(req.session_id, merchant)
                q_upd = game_engine.evaluate_quest_state_predicates(req.session_id, req.user_id)
                return bought_id, q_upd

        try:
            item_id, quest_updates = await adb(_commit_merchant_purchase)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            if "__BIRTHDAY_TREAT_ALREADY_CLAIMED__" in str(exc):
                raise HTTPException(status_code=409, detail="Complimentary birthday treat already claimed this year.") from exc
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        updated_char = await _get_session_character(req.user_id, req.session_id)

        # Re-annotate stock with updated faction pricing / remaining daily Shrine grants
        post_shop_ctx = await adb(
            get_anomalous_shop_faction_context,
            session,
            session.get("current_location", ""),
            bool(req.is_phone_shop),
            req.user_id,
        )
        eff_char = updated_char or char
        cur_eq_map = await adb(db.call_with_supported_kwargs, db.get_equipment, req.user_id, char=eff_char, session_id=req.session_id)
        annotated_stock = _annotate_stock_items(stock, post_shop_ctx, discount_pct, equipment=cur_eq_map, char=eff_char)
        comfort_patch = await _resolve_live_comfort_patch(req.user_id, req.session_id)

        return {
            "success": True,
            "item_id": item_id,
            "item_name": stock_item["name"],
            "price_paid": price,
            "gold": updated_char.get("gold", 0) if updated_char else 0,
            "stock": annotated_stock,
            "quest_updates": quest_updates or [],
            **comfort_patch,
        }


@router.post("/api/merchant/buy")
async def merchant_buy(req: MerchantBuyRequest, request: Request = None):
    """Purchases an item from the active session merchant or Smartphone E-Shop."""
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


async def _execute_merchant_sell_locked(req: MerchantSellRequest, canonical_id: int) -> dict:
    async with distributed_adventure_lock(canonical_id, req.session_id):
        session = await adb(db.get_session, req.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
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
        await _ensure_merchant_session_member(req.session_id, req.user_id, session)

        char = await _get_session_character(req.user_id, req.session_id)
        if not char:
            raise HTTPException(status_code=404, detail="Character not found")

        merchant = dict(session.get("merchant") or {})
        is_phone = bool(req.is_phone_shop)
        if is_phone:
            await ensure_realm_comms_available(req.session_id, session=session)
            raise HTTPException(
                status_code=400,
                detail="Selling items is only available in person at physical merchant stalls.",
            )
        is_qm_haggle = False
        if not is_phone:
            is_qm_haggle, updated_m = await adb(
                _validate_or_clear_faction_quartermaster,
                req.session_id,
                session.get("current_location") or "",
                merchant,
            )
            merchant.clear()
            merchant.update(updated_m)
        if not is_phone and not is_qm_haggle:
            sell_loc = session.get("current_location") or ""
            sell_scen = session.get("scenario") or "fantasy"
            val_sell_mtype = _enforce_active_physical_merchant_type(req.merchant_type, merchant, sell_loc, sell_scen)
            shop_avail = await adb(
                evaluate_shop_staff_availability,
                req.session_id,
                location_str=sell_loc,
                merchant_type=val_sell_mtype,
                is_phone_shop=False,
                scen_key=sell_scen,
                current_day=session.get("current_day"),
                current_minute=session.get("current_minute"),
                turn_number=int(session.get("turn_count") or 0),
                lang=str(session.get("ui_language") or session.get("language") or "en"),
            )
            if not shop_avail.get("available"):
                raise HTTPException(
                    status_code=400,
                    detail=shop_avail.get("reason_message") or "The shop is currently closed.",
                )

        items = await adb(db.get_inventory, req.user_id, char=char)
        target_item = next((dict(i) for i in items if i.get("id") == req.item_id), None)
        if not target_item:
            raise HTTPException(status_code=404, detail="Item not found in inventory")

        sell_price, reject_reason = compute_item_resale_payout(target_item, session, char)
        if reject_reason:
            raise HTTPException(status_code=400, detail=reject_reason)

        sold = await adb(db.sell_inventory_item, req.user_id, req.item_id, sell_price, character_id=int(char["id"]))
        if not sold:
            raise HTTPException(status_code=400, detail="Could not remove item from inventory")

        updated_char = await _get_session_character(req.user_id, req.session_id)
        comfort_patch = await _resolve_live_comfort_patch(req.user_id, req.session_id)

        return {
            "success": True,
            "item_name": target_item.get("name"),
            "gold_earned": sell_price,
            "gold": updated_char.get("gold", 0) if updated_char else 0,
            **comfort_patch,
        }


@router.post("/api/merchant/sell")
async def merchant_sell(req: MerchantSellRequest, request: Request = None):
    """Sells an unequipped item from the player's inventory to the merchant."""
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


def _check_workshop_room_blocks(session: dict) -> None:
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


def _workshop_error_status(message: str) -> int:
    msg_low = str(message or "").lower()
    if any(tok in msg_low for tok in ("pact-bound", "quest-locked", "blacklisted", "restricted", "access denied")):
        return 403
    return 400


def _resolve_workshop_phone_and_type(
    req_mtype: str | None,
    merchant: dict[str, Any],
    loc: str,
    scen_key: str,
    *,
    is_phone_shop_param: bool = False,
) -> tuple[bool, str]:
    """Resolve `(is_phone, effective_merchant_type)` identically for GET /workshop and POST /workshop/upgrade."""
    req_clean = str(req_mtype or "").strip()
    active_mtype = str(merchant.get("merchant_type") or "").strip()
    req_is_phone = req_clean.lower() in _PHONE_MERCHANT_TYPES
    merch_is_phone = bool(merchant.get("is_phone_shop")) or active_mtype.lower() in _PHONE_MERCHANT_TYPES

    if is_phone_shop_param or req_is_phone:
        return True, req_clean or active_mtype

    if req_clean:
        if merch_is_phone:
            loc_stores = get_available_merchant_types_for_location(
                loc,
                scen_key=scen_key,
                include_festival_stall=True,
            ) or []
            allowed_loc_types = {
                str(s.get("type") or "").strip()
                for s in loc_stores
                if isinstance(s, dict) and s.get("type")
            }
            if req_clean in allowed_loc_types:
                return False, req_clean
            return True, req_clean
        return False, req_clean

    if merch_is_phone:
        return True, active_mtype

    return False, active_mtype or "general_merchant"


@router.get("/api/merchant/{session_id}/workshop")
async def get_merchant_workshop(
    session_id: int,
    user_id: int = Query(...),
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
    """Evaluates physical workshop capabilities, venue caps, and upgrade eligibility for player gear."""
    if int(user_id) <= 0 or int(session_id) <= 0:
        raise HTTPException(status_code=400, detail="Invalid user_id or session_id.")
    session, canonical_id = await verify_session_participant(request, session_id, user_id)
    await verify_user_access(request, user_id)
    _check_workshop_room_blocks(session)

    char = await _get_session_character(user_id, session_id)
    if not char:
        raise HTTPException(status_code=404, detail="Character not found")

    merchant = dict(session.get("merchant") or {})
    loc = str(session.get("current_location") or "")
    scen_key = str(session.get("scenario") or "fantasy")
    is_nsfw_eff = scenario_data.is_nsfw_scenario(scen_key) and not is_child_player_profile(session, char)
    is_phone, eff_mtype = _resolve_workshop_phone_and_type(
        merchant_type,
        merchant,
        loc,
        scen_key,
        is_phone_shop_param=bool(is_phone_shop),
    )

    if is_phone:
        prof = resolve_workshop_profile(
            eff_mtype,
            scen_key,
            location=loc,
            is_phone_shop=True,
            is_nsfw=is_nsfw_eff,
        )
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

    is_qm, updated_m = await adb(_validate_or_clear_faction_quartermaster, session_id, loc, merchant)
    merchant.clear()
    merchant.update(updated_m)

    is_shop_open = True
    if not is_qm:
        shop_avail = await adb(
            evaluate_shop_staff_availability,
            session_id,
            location_str=loc,
            merchant_type=eff_mtype,
            is_phone_shop=False,
            scen_key=scen_key,
            current_day=session.get("current_day"),
            current_minute=session.get("current_minute"),
            turn_number=int(session.get("turn_count") or 0),
            lang=str(session.get("ui_language") or session.get("language") or "en"),
        )
        is_shop_open = bool(shop_avail.get("available"))

    def _load_workshop_view() -> dict[str, Any]:
        with db.ReadUnitOfWork():
            shop_ctx = get_anomalous_shop_faction_context(session, loc, False, canonical_id)
            if not shop_ctx.get("allowed", True):
                raise PermissionError(shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")
            _attach_shop_pricing_multipliers(shop_ctx, merchant, None, is_phone_shop=False)
            inv_rows = db.get_inventory(user_id, char=char, session_id=session_id) or []
            _ws_eq_items = [dict(r) for r in inv_rows if isinstance(r, dict) and (r.get("equipped") or r.get("is_equipped"))]
            disc_pct = _compute_charisma_discount(char, merchant, equipped_items=_ws_eq_items)
            prof = resolve_workshop_profile(
                eff_mtype,
                scen_key,
                location=loc,
                is_phone_shop=False,
                shop_faction_archetype=shop_ctx.get("shop_faction_archetype"),
                is_faction_quartermaster=bool(is_qm),
                is_monastic_free_shop=bool(shop_ctx.get("is_monastic_free_shop")),
                is_nsfw=is_nsfw_eff,
            )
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
                if is_shop_open
                else []
            )
            inv_by_id = {
                int(r["id"]): r
                for r in inv_rows
                if isinstance(r, dict) and r.get("id") is not None
            }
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
                **merchant,
                "shop_faction_archetype": shop_ctx.get("shop_faction_archetype"),
                "is_faction_quartermaster": bool(is_qm),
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
                "workshop_enabled": bool(prof["workshop_enabled"]) and is_shop_open,
                "capabilities": dict(prof["capabilities"]),
                "max_quality": prof["max_quality"],
                "max_enchantment": prof["max_enchantment"],
                "magic_enabled": prof["magic_enabled"],
                "is_anomalous": prof["is_anomalous"],
                "venue_tier": prof["venue_tier"],
                "is_master_venue": prof["is_master_venue"],
                "available_themes": list(prof["available_themes"]),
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

        merchant = dict(session.get("merchant") or {})
        loc = str(session.get("current_location") or "")
        scen_key = str(session.get("scenario") or "fantasy")
        is_phone, resolved_mtype = _resolve_workshop_phone_and_type(
            req.merchant_type,
            merchant,
            loc,
            scen_key,
            is_phone_shop_param=False,
        )
        if is_phone:
            raise HTTPException(
                status_code=400,
                detail="Workshop upgrades are only available in person at physical staffed venues.",
            )

        is_qm, updated_m = await adb(_validate_or_clear_faction_quartermaster, req.session_id, loc, merchant)
        merchant.clear()
        merchant.update(updated_m)

        if not is_qm:
            val_mtype = _enforce_active_physical_merchant_type(req.merchant_type, merchant, loc, scen_key)
            eff_mtype = val_mtype or resolved_mtype
            shop_avail = await adb(
                evaluate_shop_staff_availability,
                req.session_id,
                location_str=loc,
                merchant_type=eff_mtype,
                is_phone_shop=False,
                scen_key=scen_key,
                current_day=session.get("current_day"),
                current_minute=session.get("current_minute"),
                turn_number=int(session.get("turn_count") or 0),
                lang=str(session.get("ui_language") or session.get("language") or "en"),
            )
            if not shop_avail.get("available"):
                raise HTTPException(
                    status_code=400,
                    detail=shop_avail.get("reason_message") or "The workshop counter is closed.",
                )
        else:
            eff_mtype = resolved_mtype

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

                shop_ctx = get_anomalous_shop_faction_context(session, loc, False, canonical_id)
                if not shop_ctx.get("allowed", True):
                    raise PermissionError(shop_ctx.get("access_denied_reason") or "Access denied to this faction store.")
                _attach_shop_pricing_multipliers(shop_ctx, merchant, None, is_phone_shop=False)
                _wsa_eq_items = [dict(r) for r in inv_rows if isinstance(r, dict) and (r.get("equipped") or r.get("is_equipped"))]
                disc_pct = _compute_charisma_discount(char_row, merchant, equipped_items=_wsa_eq_items)
                is_child = is_child_player_profile(session, char_row)
                is_nsfw_eff = scenario_data.is_nsfw_scenario(scen_key) and not is_child

                prof = resolve_workshop_profile(
                    eff_mtype,
                    scen_key,
                    location=loc,
                    is_phone_shop=False,
                    shop_faction_archetype=shop_ctx.get("shop_faction_archetype"),
                    is_faction_quartermaster=bool(is_qm),
                    is_monastic_free_shop=bool(shop_ctx.get("is_monastic_free_shop")),
                    is_nsfw=is_nsfw_eff,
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
                enriched_item = _enrich_inventory_item(
                    dict(updated_row),
                    fresh_char,
                    fresh_eq,
                    scenario=scen_key,
                    is_child=is_child,
                )
                enriched_inv = [
                    _enrich_inventory_item(dict(it), fresh_char, fresh_eq, scenario=scen_key, is_child=is_child)
                    for it in fresh_inv
                ]
                enriched_eq = {
                    s_k: (
                        _enrich_inventory_item(dict(s_v), fresh_char, fresh_eq, scenario=scen_key, is_child=is_child)
                        if isinstance(s_v, dict)
                        else s_v
                    )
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
    """Performs a deterministic physical workshop upgrade, enchant, re-attune, reforge_affix, switch_passive, cleanse, or rename."""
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

        merchant = dict(session.get("merchant") or {})
        loc = str(session.get("current_location") or "")
        scen_key = str(session.get("scenario") or "fantasy")
        is_phone, resolved_mtype = _resolve_workshop_phone_and_type(
            req.merchant_type,
            merchant,
            loc,
            scen_key,
            is_phone_shop_param=False,
        )
        if is_phone:
            raise HTTPException(
                status_code=400,
                detail="Workshop Spellcraft is only available in person at physical staffed venues.",
            )

        is_qm, updated_m = await adb(_validate_or_clear_faction_quartermaster, req.session_id, loc, merchant)
        merchant.clear()
        merchant.update(updated_m)

        if not is_qm:
            val_mtype = _enforce_active_physical_merchant_type(req.merchant_type, merchant, loc, scen_key)
            eff_mtype = val_mtype or resolved_mtype
            shop_avail = await adb(
                evaluate_shop_staff_availability,
                req.session_id,
                location_str=loc,
                merchant_type=eff_mtype,
                is_phone_shop=False,
                scen_key=scen_key,
                current_day=session.get("current_day"),
                current_minute=session.get("current_minute"),
                turn_number=int(session.get("turn_count") or 0),
                lang=str(session.get("ui_language") or session.get("language") or "en"),
            )
            if not shop_avail.get("available"):
                raise HTTPException(
                    status_code=400,
                    detail=shop_avail.get("reason_message") or "The workshop counter is closed.",
                )
        else:
            eff_mtype = resolved_mtype

        def _commit_spellcraft() -> dict[str, Any]:
            with db.UnitOfWork():
                char_row = db.get_character(req.user_id, session_id=req.session_id) or db.get_character(req.user_id)
                if not char_row:
                    raise LookupError("Character not found")
                target_cid = int(char_row["id"])
                shop_ctx = get_anomalous_shop_faction_context(session, loc, False, canonical_id)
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
                    is_faction_quartermaster=bool(is_qm),
                    is_monastic_free_shop=bool(shop_ctx.get("is_monastic_free_shop")),
                    is_nsfw=is_nsfw_eff,
                )
                sess_for_sc = dict(session)
                sess_for_sc["merchant"] = {
                    **merchant,
                    "shop_faction_archetype": shop_ctx.get("shop_faction_archetype"),
                    "is_faction_quartermaster": bool(is_qm),
                }
                char_for_sc = dict(char_row)

                res = apply_spellcraft_action(
                    session=sess_for_sc,
                    char=char_for_sc,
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
    """Performs deterministic Workshop Spellcraft (inscribe_rune, reforge_rune, or commission_grimoire)."""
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
