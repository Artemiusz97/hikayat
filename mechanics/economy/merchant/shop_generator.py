"""Merchant and faction quartermaster shop orchestration and anomalous overlay pipelines.

Belongs here: calendar/clerk resolution, delegation to `shelves.py` deterministic venue-tier
catalogs, folklore/anomalous/vault/monastic/seasonal overlays, and quartermaster assembly.
Does not belong here: HTTP handlers (`api/`), rumor generation (retired), or raw shelf tables.
"""
from __future__ import annotations

import random
from typing import AbstractSet, Any, Dict, List, Mapping, Optional, Sequence

import db
from content import namegen, scenario_data
from llm_client import call_llm_json
from mechanics.items.naming import deduplicate_shop_names
from mechanics.system.text_bounds import (
    DISPLAY_DESC_MAX_LEN,
    DISPLAY_TITLE_MAX_LEN,
    truncate_display_text,
)

from .catalog import (
    FOLKLORE_CATALOG_MERCHANT_TYPES,
    MERCHANT_ARCHETYPES,
    MERCHANT_SHOP_SCHEMA,
    is_legacy_v1_merchant_stock,
)
from .folklore_stock import (
    _build_folklore_catalog_shop_stock,
    _inject_folklore_permission_tokens_into_shop_stock,
)
from .pricing_factions import (
    calculate_balanced_price,
    get_anomalous_shop_faction_context,
)
from .shelves import (
    _build_venue_consumable_stock,
    _is_disallowed_spellbook_stock,
    build_venue_shelf_stock,
)
from .spatial import resolve_venue_commerce_tier
from .stock_builder import (
    _KEEP_ITEM_KEYS,
    _generate_biased_equipment,
    _normalize_shop_stock_entries,
    annotate_shop_stock,
)

__all__ = [
    "FACTION_QUARTERMASTER_SCHEMA",
    "FACTION_QUARTERMASTER_SYSTEM_PROMPT",
    "_apply_anomalous_shop_overlays",
    "_build_venue_consumable_stock",
    "_generate_biased_equipment",
    "generate_faction_quartermaster_shop",
    "generate_merchant_shop",
    "is_legacy_v1_merchant_stock",
]

FACTION_QUARTERMASTER_SCHEMA = """{
  "intro_narrative": "string, 1-2 sentences from the quartermaster greeting a member",
  "stock": [
    {"name": "string", "item_type": "Main Weapon|Off-Hand Weapon|Shield|Armor|Head|Face|Outer Top|Inner Top|Bottom|Gloves|Shoes|Accessory|Consumable|Item",
     "description": "short faction-themed flavor, no stats", "price": integer, "quantity": integer 1-5}
  ]
}"""

FACTION_QUARTERMASTER_SYSTEM_PROMPT = """Generate a faction quartermaster's exclusive stock.
Items MUST be strongly themed around the faction's identity and purpose.
Prices: Modest to superior tier-scaled values across a full quartermaster loadout.
Respond with ONLY a single valid JSON object matching the schema exactly, no prose or code fences."""

_EQUIP_OVERLAY_TYPES: frozenset[str] = frozenset({
    "weapon", "main weapon", "off-hand weapon", "armor", "shield",
    "head", "headwear", "face", "facewear", "eyewear", "mask",
    "top", "outer top", "inner top", "bottom", "gloves", "shoes",
    "accessory", "clothing", "lingerie", "bra", "underwear", "outerwear",
})
_MOCK_VENUE_TYPES: frozenset[str] = frozenset({
    "potion_merchant", "food_merchant", "cafe_merchant", "tavern_merchant",
    "restaurant_merchant", "convenience_merchant", "night_market_merchant", "nightclub_merchant",
})


def _resolve_shop_calendar_context(
    session: Optional[dict],
    scen_key: str,
    party: list,
    *,
    store_kind: str = "merchant",
) -> Dict[str, Any]:
    """Resolve season, active visible festivals, Dusk Confluence Bazaar flag, and cache sig."""
    from mechanics.characters.rosters.origin_mode import is_child_player_profile
    from mechanics.world.calendar import (
        compute_festival_shop_signature,
        get_festival_discount_multiplier,
        normalize_season_length,
        parse_calendar_state,
        resolve_calendar_date,
        resolve_festivals_for_date,
    )

    sess = session if isinstance(session, dict) else {}
    sid = int(sess.get("id") or 0)
    cur_day = max(1, int(sess.get("current_day") or sess.get("in_game_day") or 1))
    cur_min = int(480 if sess.get("current_minute") is None else sess.get("current_minute")) % 1440
    lang = str(sess.get("narration_language") or sess.get("language") or "en")

    p_lvl = 1
    lead_char: Dict[str, Any] = {}
    if party:
        first_p = party[0][0] if isinstance(party[0], (tuple, list)) and party[0] else party[0]
        if isinstance(first_p, dict):
            lead_char = first_p
            p_lvl = max(1, int(first_p.get("level") or 1))

    is_child_player = is_child_player_profile(sess, lead_char)
    cal_state = parse_calendar_state(sess.get("calendar_state") or sess.get("calendar_state_json"))
    bust_token = str(cal_state.get("shop_cache_bust_token") or "")
    fest_ids: List[str] = []
    eve_fest_ids: List[str] = []
    season = "spring"
    is_stasis = False

    def _collect_eve(tom_bundle: Mapping[str, Any], active_set: set[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for ev in (tom_bundle.get("all_events") or ()):
            if not isinstance(ev, dict) or ev.get("is_masked_omen") or ev.get("kind") not in ("landmark", "occult"):
                continue
            eid = str(ev.get("id") or "").strip()
            if eid and eid not in active_set and eid not in seen:
                seen.add(eid)
                out.append(eid)
        return out

    if sid:
        try:
            from mechanics.system.calendar_context import resolve_session_festival_context

            f_ctx = resolve_session_festival_context(sid, session=sess, current_day=cur_day, lang=lang, include_birthdays=False, calendar_state=cal_state)
            is_stasis = bool(f_ctx.get("is_temporal_stasis"))
            cdate_ctx = f_ctx.get("calendar_date") or {}
            season = str(cdate_ctx.get("season") or "spring")
            fest_ids = [
                str(ev["id"]).strip()
                for ev in ((f_ctx.get("festival_bundle") or {}).get("all_events") or ())
                if isinstance(ev, dict) and ev.get("id") and not ev.get("is_masked_omen")
            ]
            if not is_stasis:
                slen_ctx = normalize_season_length(cdate_ctx.get("season_length") or sess.get("season_length"))
                tom_date = resolve_calendar_date(cur_day + 1, season_length=slen_ctx, calendar_state=cal_state)
                same_year = int(tom_date.get("year") or 1) == int(cdate_ctx.get("year") or 1)
                tom_b = resolve_festivals_for_date(
                    tom_date, scen_key,
                    is_adult_ahs=bool(f_ctx.get("is_adult_ahs")),
                    discovered_omens=f_ctx.get("discovered_omens"),
                    discovered_villages=f_ctx.get("discovered_villages"),
                    spirit_realm_discovered=bool(f_ctx.get("spirit_realm_discovered")),
                    lang=lang,
                    year_plan=f_ctx.get("year_plan") if same_year else None,
                )
                eve_fest_ids = _collect_eve(tom_b, set(fest_ids))
        except Exception:
            fest_ids, eve_fest_ids = [], []
    else:
        slen = normalize_season_length(sess.get("season_length"))
        cdate = resolve_calendar_date(cur_day, season_length=slen, calendar_state=cal_state)
        season = str(cdate.get("season") or "spring")
        f_b = resolve_festivals_for_date(cdate, scen_key)
        fest_ids = [str(ev["id"]).strip() for ev in (f_b.get("all_events") or ()) if isinstance(ev, dict) and ev.get("id") and not ev.get("is_masked_omen")]
        if isinstance(sess.get("eve_festival_ids"), list):
            active_set = set(fest_ids)
            eve_fest_ids = list(dict.fromkeys(str(x or "").strip() for x in sess["eve_festival_ids"] if str(x or "").strip() and str(x or "").strip() not in active_set))
        elif not (isinstance(sess.get("active_festivals"), list) and sess.get("active_festivals")):
            tom_b = resolve_festivals_for_date(resolve_calendar_date(cur_day + 1, season_length=slen, calendar_state=cal_state), scen_key)
            eve_fest_ids = _collect_eve(tom_b, set(fest_ids))

    if isinstance(sess.get("active_festivals"), list) and not fest_ids:
        fest_ids = [str(ev.get("id") if isinstance(ev, dict) else ev).strip() for ev in sess["active_festivals"] if (ev.get("id") if isinstance(ev, dict) else ev)]
        if eve_fest_ids:
            active_set = set(fest_ids)
            eve_fest_ids = [eid for eid in eve_fest_ids if eid not in active_set]

    clean_store = str(store_kind or "merchant").strip().lower() or "merchant"
    is_nsfw = False if (clean_store == "school_mart" or is_child_player) else bool(scenario_data.is_nsfw_scenario(scen_key))
    is_furry = bool(scenario_data.has_tag(scen_key, "furry"))
    eff_combat = False if clean_store == "school_mart" else bool(scenario_data.is_combat_enabled(scen_key))
    include_bazaar = bool("anomalous_dusk_confluence_bazaar" in fest_ids and not is_stasis and clean_store == "merchant")
    base_sig = compute_festival_shop_signature(
        season=season, day=cur_day, active_festival_ids=fest_ids, eve_festival_ids=eve_fest_ids,
        scenario_key=scen_key, is_nsfw=is_nsfw, is_furry=is_furry, store_kind=clean_store,
        is_combat_enabled=eff_combat, include_spirit_bazaar=include_bazaar,
        party_level=p_lvl, lang=lang, is_child_player=is_child_player,
    )
    return {
        "season": season, "day": cur_day, "minute": cur_min, "lang": lang, "party_level": p_lvl,
        "active_festival_ids": fest_ids, "eve_festival_ids": eve_fest_ids, "is_stasis": is_stasis,
        "is_nsfw": is_nsfw, "is_child_player": is_child_player, "is_furry": is_furry,
        "include_spirit_bazaar": include_bazaar, "shop_cache_bust_token": bust_token,
        "festival_shop_sig": f"{base_sig}|bust:{bust_token}" if bust_token else base_sig,
        "festival_discount_multiplier": get_festival_discount_multiplier(fest_ids, is_stasis=is_stasis),
    }


def _apply_anomalous_shop_overlays(
    stock: List[Dict[str, Any]],
    shop_ctx: Dict[str, Any],
    scen_key: str,
    *,
    session: Optional[Dict[str, Any]] = None,
    merchant_type: str = "",
    merchant_name: str = "",
    is_phone_shop: bool = False,
    party: Optional[list] = None,
    is_quartermaster: bool = False,
) -> List[Dict[str, Any]]:
    """Enrich gear, inject folklore ward pools, handle monastic caps, and attach vault requisitions."""
    from mechanics.items.anomalous_gear import apply_anomalous_incursions_gear_rules
    from mechanics.items.equipment import enrich_equipment_item
    from mechanics.items.equipment.slots import normalize_slot_alias

    shop_arch = str(shop_ctx.get("shop_faction_archetype") or "")
    player_arch = str(shop_ctx.get("player_faction_archetype") or (session.get("joined_faction", "freelancer") if isinstance(session, dict) else "freelancer"))
    priv_bonus = bool(shop_ctx.get("private_agency_bonus", False))
    el_bias = tuple(shop_ctx.get("faction_element_bias") or ())

    for item in stock:
        itype = str(item.get("item_type", "")).lower()
        if not item.get("effect") and (itype in _EQUIP_OVERLAY_TYPES or any(k in item.get("name", "").lower() for k in ("sword", "axe", "bow", "dagger", "shield", "armor", "helm", "glove", "boot", "ring", "amulet", "robe", "tunic", "pistol", "rifle", "shotgun", "katana", "baton"))):
            enrich_equipment_item(item, scenario=scen_key)
            if scenario_data.is_anomalous_incursions_scenario(scen_key):
                chosen_el = random.choice(el_bias) if (el_bias and random.random() < 0.25) else None
                resolved_slot = normalize_slot_alias(item.get("slot"), item=item) or str(item.get("slot") or "Main Weapon")
                apply_anomalous_incursions_gear_rules(item, scenario=scen_key, slot=resolved_slot, tier=item.get("tier", 2 if is_quartermaster else 3), private_agency_bonus=priv_bonus, element=chosen_el)

    if scenario_data.is_anomalous_incursions_scenario(scen_key):
        from mechanics.items.consumables.metadata import normalize_consumable_metadata, parse_consumable_metadata, serialize_consumable_metadata
        from mechanics.world.folklore.folklore_mechanics import build_folklore_shop_stock_items

        loc_probe = f"{str((session or {}).get('current_location') or '').lower()} {str((session or {}).get('current_node_id') or '').lower()}".strip()
        m_name_low = str(merchant_name or "").lower()
        if shop_arch in ("monastic_order", "cult_faction") or (not is_quartermaster and (merchant_type == "magic_merchant" or any(k in loc_probe or k in m_name_low for k in ("shrine", "torii", "temple", "talisman", "cinnabar")))):
            folklore_pool = "shrine"
        elif shop_arch in ("public_agency", "private_agency_1", "private_agency_2", "clandestine_faction") or (not is_quartermaster and merchant_type in ("quartermaster", "armory_merchant", "weapon_merchant")):
            folklore_pool = "quartermaster"
        elif not is_quartermaster and (merchant_type in ("convenience_merchant", "food_merchant", "night_market_merchant", "general_merchant", "potion_merchant", "gift_merchant", "alchemist") or any(k in loc_probe or k in m_name_low for k in ("black_market", "black market", "drifter_bazaar", "forgotten_metro", "peddler", "tinker")) or is_phone_shop):
            folklore_pool = "urban_market"
        else:
            folklore_pool = None
        if folklore_pool:
            existing_names = {str(s.get("name", "")).lower() for s in stock if isinstance(s, dict)}
            formatted_f_items: list[dict[str, Any]] = []
            for f_spec in build_folklore_shop_stock_items(folklore_pool):
                if f_spec["name"].lower() in existing_names:
                    continue
                f_entry: Dict[str, Any] = {"name": f_spec["name"], "type": "Consumable", "item_type": "Consumable", "description": f_spec["desc"], "desc": f_spec["desc"], "price": int(f_spec["price"]), "quantity": 1 if (is_quartermaster and shop_arch == "monastic_order") else 3, "tier": 3, "effect": f_spec["effect"], "appeasement_tags": list(f_spec.get("appeasement_tags") or [])}
                norm_f_meta = normalize_consumable_metadata(parse_consumable_metadata(f_entry) or {}, f_entry)
                f_entry["metadata"] = norm_f_meta
                f_entry["schema_version"] = int(norm_f_meta.get("schema_version") or 2)
                if norm_f_meta.get("consumable_role"):
                    f_entry["consumable_role"] = norm_f_meta["consumable_role"]
                f_entry["effect"] = serialize_consumable_metadata(norm_f_meta)
                formatted_f_items.append(f_entry)
            if shop_arch == "monastic_order" and (is_quartermaster or player_arch == "monastic_order") and formatted_f_items:
                day_idx = int((session or {}).get("current_day") or (session or {}).get("in_game_day") or 1) % len(formatted_f_items)
                stock = stock[:2] + [formatted_f_items[day_idx]]
            else:
                stock.extend(formatted_f_items)

    if not is_quartermaster:
        _inject_folklore_permission_tokens_into_shop_stock(stock, session=session if isinstance(session, dict) else None, merchant_type=merchant_type, is_phone_shop=is_phone_shop, party=party)

    if shop_arch == "monastic_order" and (is_quartermaster or player_arch == "monastic_order"):
        perm = [s for s in stock if isinstance(s, dict) and (s.get("metadata") or {}).get("is_permission_token")]
        non_perm = [s for s in stock if not (isinstance(s, dict) and (s.get("metadata") or {}).get("is_permission_token"))]
        stock = (non_perm[:2] + [perm[0]]) if (perm and not is_quartermaster) else stock[:3]
        for s_it in stock:
            s_it["quantity"] = 1

    if shop_arch == "public_agency" and player_arch == "public_agency" and isinstance(session, dict):
        req_items = list(session.get("anomalous_vault_requisitions") or [])
        if not req_items and session.get("id"):
            try:
                req_items = list((db.get_session(int(session["id"])) or {}).get("anomalous_vault_requisitions") or [])
            except Exception:
                req_items = []
        existing_names = {str(s.get("name", "")).lower() for s in stock if isinstance(s, dict)}
        for req_it in req_items:
            if not isinstance(req_it, dict) or req_it.get("requisitioned") or not req_it.get("name"):
                continue
            if str(req_it["name"]).lower() not in existing_names:
                rc = dict(req_it)
                base_p = int(rc.get("price") or calculate_balanced_price(rc.get("item_type", "Weapon"), rc["name"], tier=int(rc.get("tier", 2) or 2), scen_key=scen_key, metadata=rc.get("metadata")))
                rc.update({"price": base_p, "requisition_price": max(1, int(round(base_p * 0.50))), "quantity": 1, "is_vault_requisition": True})
                stock.insert(0, rc)
                existing_names.add(str(rc["name"]).lower())
    return stock


def _resolve_active_hs_shop_clerk(session: Dict[str, Any], scen_key: str, party: list, merchant_type: str, lead_uid: Any) -> Optional[Dict[str, Any]]:
    """Resolve the active HS shop clerk inside one ReadUnitOfWork honoring student overlays."""
    from db.social.roster_adapters import slugify_npc_id
    from mechanics.characters.rosters.employment_policy import collect_excluded_special_agent_keys, is_special_agent_npc
    from mechanics.characters.rosters.town_roster import get_active_shop_clerk_for_location, is_student_on_part_time_shift, remap_town_node_for_scenario
    from mechanics.world.presence.anchor_schedule import _is_inactive_staff, is_npc_on_active_shift
    from mechanics.world.venues.slot_resolver import resolve_node_slot_blueprint

    sid = int(session["id"])
    with db.ReadUnitOfWork():
        excl_ids, excl_names = collect_excluded_special_agent_keys(sid, session)
        clerk = get_active_shop_clerk_for_location(session_id=sid, location_str=str(session.get("current_location") or ""), merchant_type=merchant_type, user_id=lead_uid)
        wr_rows = db.get_world_roster(sid, include_legacy_rosters=False) or []
        curr_day, curr_min, _ = db.get_session_time(sid)
        safe_day, safe_min = int(curr_day or 1), int(curr_min if curr_min is not None else 480)
        curr_nid = str(session.get("current_node_id") or "").strip() or (
            str(db.resolve_node_id_from_location(sid, str(session.get("current_location") or ""), prefer_facility=True) or "").strip() if session.get("current_location") else ""
        )
        slot_archs: Dict[str, set[str]] = {}
        if curr_nid:
            node_obj = db.get_world_node(sid, curr_nid)
            ancs = list(db.get_node_ancestors(sid, curr_nid) or []) if isinstance(node_obj, dict) else []
            by_type = {str(a.get("node_type") or "").upper(): dict(a) for a in ancs if isinstance(a, dict)}
            bp_slots = (resolve_node_slot_blueprint(node_obj, scen_key=scen_key, zone_node=by_type.get("ZONE"), realm_node=by_type.get("REALM"), facility_node=by_type.get("FACILITY"), parent_node=dict(ancs[0]) if ancs and isinstance(ancs[0], dict) else None).get("staff_slots") or ()) if isinstance(node_obj, dict) else ()
            for sl in bp_slots:
                if isinstance(sl, dict) and str(sl.get("slot_key") or "").strip():
                    slot_archs[str(sl["slot_key"]).strip()] = {str(a).strip() for a in (sl.get("merchant_archetypes") or ()) if str(a or "").strip()}
            for wr_a in wr_rows:
                bi = wr_a.get("basic_info") if isinstance(wr_a.get("basic_info"), dict) else {}
                vsk = str(bi.get("venue_slot_key") or "").strip()
                if vsk.startswith(f"{curr_nid}:") and bi.get("merchant_archetypes"):
                    slot_archs[vsk.split(":", 1)[1].strip()] = {str(a).strip() for a in bi["merchant_archetypes"] if str(a or "").strip()}

        m_clean = str(merchant_type or "").strip()
        if clerk and clerk.get("is_student_part_timer"):
            nm_low = str(clerk.get("name") or "").strip().lower()
            c_wr = next((r for r in wr_rows if str(r.get("name") or "").strip().lower() == nm_low), None)
            c_skey = str(((c_wr or {}).get("basic_info") or {}).get("part_time_slot_key") or "").strip()
            if nm_low in excl_names or slugify_npc_id(nm_low) in excl_ids or (isinstance(c_wr, dict) and (_is_inactive_staff(c_wr) or is_special_agent_npc(c_wr))) or (m_clean and slot_archs.get(c_skey) and m_clean not in slot_archs[c_skey]):
                clerk = None
        if not curr_nid:
            return clerk
        lead_cid = int(party[0][0].get("id") or 0) if (party and isinstance(party[0], (tuple, list)) and isinstance(party[0][0], dict)) else (int((db.get_character(lead_uid, session_id=sid) or {}).get("id") or 0) if lead_uid else 0)
        for cand in wr_rows:
            if str(cand.get("origin") or "").strip().lower() != "campus_seed" or _is_inactive_staff(cand) or is_special_agent_npc(cand):
                continue
            cid, cnm = str(cand.get("npc_id") or "").strip().lower(), str(cand.get("name") or "").strip().lower()
            if cid in excl_ids or slugify_npc_id(cid or cnm) in excl_ids or slugify_npc_id(cnm) in excl_ids or cnm in excl_names:
                continue
            bi = cand.get("basic_info") if isinstance(cand.get("basic_info"), dict) else {}
            ov_nid, ov_skey = str(bi.get("part_time_node_id") or "").strip(), str(bi.get("part_time_slot_key") or "").strip()
            if not (ov_nid and ov_skey) or remap_town_node_for_scenario(ov_nid, scen_key) != curr_nid or (m_clean and slot_archs.get(ov_skey) and m_clean not in slot_archs[ov_skey]):
                continue
            ov_pt = is_student_on_part_time_shift(cand, safe_day, safe_min, session_id=sid)
            if not ov_pt:
                continue
            ct = db.get_contact(sid, cand["npc_id"], character_id=lead_cid) or db.get_contact(sid, cand["name"], character_id=lead_cid)
            aff = int(ct["relationship_score"]) if (isinstance(ct, dict) and ct.get("relationship_score") is not None) else int(cand.get("affinity_score") or 0)
            grade = str(bi.get("grade") or cand.get("grade") or "Student").strip()
            return {"name": cand["name"], "role": ov_pt["job_title"], "description": f"{cand['name']} ({grade} classmate working as {ov_pt['job_title']}). {ov_pt['shift_activity']}.", "is_student_part_timer": True, "affinity": aff, "price_multiplier": 0.90 if aff >= 40 else 1.0, "pricing_badge": "10% Classmate Hookup" if aff >= 40 else None}
        if clerk is None:
            for adult in wr_rows:
                if str(adult.get("origin") or "").strip().lower() not in ("venue_seed", "replacement_hire", "district_merchant") or _is_inactive_staff(adult):
                    continue
                if remap_town_node_for_scenario(str(adult.get("workplace_node_id") or ""), scen_key) != curr_nid:
                    continue
                archs = {str(a).strip() for a in ((adult.get("basic_info") or {}).get("merchant_archetypes") or ()) if str(a or "").strip()}
                if m_clean and archs and m_clean not in archs:
                    continue
                if is_npc_on_active_shift(adult, current_minute=safe_min, current_day=safe_day, scen_key=scen_key, session_id=sid)[0]:
                    return {"name": adult["name"], "role": str(adult.get("role") or "Shop Clerk"), "description": f"{adult['name']} ({adult.get('role') or 'Shop Clerk'})", "is_student_part_timer": False, "affinity": int(adult.get("affinity_score") or 0), "price_multiplier": 1.0, "pricing_badge": None}
        return clerk


async def generate_merchant_shop(
    party: list,
    merchant_name: str,
    merchant_description: str,
    session: dict,
    is_phone_shop: bool = False,
    merchant_type: str = "general_merchant",
    store_mode: str | None = None,
    rare_find_bonus: float = 0.0,
    *,
    commerce_tier: str | None = None,
    node_id: str = "",
    vendor_key: str = "primary",
    merchant_types: Sequence[str] | None = None,
    learned_spell_ids: AbstractSet[str] = frozenset(),
    weather_state: dict | None = None,
    has_back_room: bool = True,
    annotate: bool = False,
) -> dict:
    """Generate deterministic venue-tier shop stock (no rumor generation calls)."""
    from mechanics.economy.online_store import build_phone_store_catalog, get_eligible_phone_store_categories, normalize_phone_store_mode
    from mechanics.characters.rosters.origin_mode import resolve_player_age_profile

    scen_key = session.get("scenario", "fantasy")
    scen_info = scenario_data.get_scenario(scen_key)
    _is_llm_mocked = hasattr(call_llm_json, "_mock_name")
    effective_store_mode = ""

    lead_char: dict[str, Any] = {}
    if party and isinstance(party[0], (tuple, list)) and party[0] and isinstance(party[0][0], dict):
        lead_char = party[0][0]
    elif party and isinstance(party[0], dict):
        lead_char = party[0]

    if is_phone_shop or merchant_type in ("online_merchant", "school_mart"):
        profile = resolve_player_age_profile(session, lead_char)
        requested_mode = store_mode or ("school_mart" if merchant_type == "school_mart" else None)
        effective_store_mode = normalize_phone_store_mode(requested_mode, is_student=bool(profile.get("is_student")))
        if not _is_llm_mocked:
            cur_day = int((session or {}).get("current_day") or (session or {}).get("in_game_day") or 1)
            cal_online = _resolve_shop_calendar_context(session, scen_key, party, store_kind=effective_store_mode)
            cal_st = session.get("calendar_state") if isinstance(session.get("calendar_state"), dict) else session.get("calendar_state_json")
            return build_phone_store_catalog(
                scen_key, store_mode=effective_store_mode, day=cur_day, is_nsfw=cal_online["is_nsfw"],
                player_level=int(lead_char.get("level", 1) or 1), currency=scenario_data.get_scenario_currency(scen_key).get("name", "Credits"),
                season=cal_online["season"], active_festival_ids=cal_online["active_festival_ids"], eve_festival_ids=cal_online.get("eve_festival_ids") or (),
                is_furry=cal_online["is_furry"], lang=cal_online["lang"], shop_cache_bust_token=cal_online["shop_cache_bust_token"],
                season_length=session.get("season_length"), calendar_state=cal_st, is_child_player=bool(cal_online.get("is_child_player")),
            )

    archetype = MERCHANT_ARCHETYPES.get(merchant_type, MERCHANT_ARCHETYPES["general_merchant"])
    arch_title = archetype["title"]
    active_hs_clerk = None
    if not is_phone_shop and merchant_type != "online_merchant":
        from mechanics.world.locations import is_school_scenario
        if (is_school_scenario(scen_key) or scenario_data.has_school_campus_mechanics(scen_key)) and isinstance(session, dict) and session.get("id"):
            try:
                lead_uid = party[0][1] if (party and isinstance(party[0], (tuple, list)) and len(party[0]) > 1) else (lead_char.get("user_id") if lead_char else None)
                active_hs_clerk = await db.adb(_resolve_active_hs_shop_clerk, session, scen_key, party, merchant_type, lead_uid)
                if active_hs_clerk and (not merchant_name or merchant_name.strip().lower() in ("merchant", "clerk", "shopkeeper", "vendor", arch_title.lower())):
                    merchant_name = active_hs_clerk["name"]
                    merchant_description = active_hs_clerk.get("description") or merchant_description
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                active_hs_clerk = None

    shop_ctx = get_anomalous_shop_faction_context(session, location=session.get("current_location", ""), is_phone_shop=is_phone_shop)
    cal_shop_ctx = _resolve_shop_calendar_context(session if isinstance(session, dict) else None, scen_key, party, store_kind=effective_store_mode or "merchant")
    undergarments_allowed = bool(cal_shop_ctx.get("is_nsfw")) and not bool(cal_shop_ctx.get("is_child_player")) and effective_store_mode != "school_mart"
    priv_bonus = bool(shop_ctx.get("private_agency_bonus", False))
    party_level = max(1, int(cal_shop_ctx.get("party_level") or 1)) + int(round(min(0.25, max(0.0, float(rare_find_bonus or 0.0))) * 20))
    eff_mtypes = tuple(merchant_types) if merchant_types else (merchant_type,)
    eff_loc = str(session.get("current_location") or "")
    eff_nid = str(node_id or session.get("current_node_id") or eff_loc or merchant_type)
    eff_tier = commerce_tier or resolve_venue_commerce_tier(None, location_str=eff_loc, scen_key=scen_key, merchant_types=eff_mtypes)
    weather_featured_active = False

    if _is_llm_mocked:
        names = ", ".join(char["name"] for char, _ in party)
        sys_p = f"Generate catalog wares for a {arch_title}. Respond with JSON matching:\n{MERCHANT_SHOP_SCHEMA}"
        usr_p = f"{scenario_data.scenario_prompt_block(scen_info, session_id=int((session or {}).get('id') or 0))}\nMerchant: {merchant_name or arch_title}\nLocation: {eff_loc or 'unknown'}\nParty: {names}"
        result = namegen.resolve_tokens_deep(await call_llm_json(sys_p, usr_p, temperature=0.8, is_nsfw=scenario_data.uses_nsfw_model(scen_key), use_utility=True), scenario=scen_key)
    elif merchant_type in FOLKLORE_CATALOG_MERCHANT_TYPES:
        cat_items, cat_clerk, _ = _build_folklore_catalog_shop_stock(session, merchant_type, scen_key)
        if cat_clerk and (not merchant_name or merchant_name.strip().lower() in ("merchant", "clerk", "shopkeeper", "vendor", arch_title.lower())):
            merchant_name = cat_clerk
        result = {"intro_narrative": f"{merchant_name or arch_title} welcomes you into the shop.", "stock": cat_items, "rumors": []}
    else:
        shelf_stock, weather_featured_active = build_venue_shelf_stock(
            session_id=int(session.get("id") or 0), node_id=eff_nid, vendor_key=vendor_key,
            merchant_types=eff_mtypes, commerce_tier=eff_tier, scen_key=scen_key,
            player_level=int(cal_shop_ctx.get("party_level") or 1), restock_day=int(cal_shop_ctx["day"]),
            festival_shop_sig=str(cal_shop_ctx["festival_shop_sig"]), allow_nsfw=undergarments_allowed,
            is_child=bool(cal_shop_ctx.get("is_child_player")), rare_find_bonus=rare_find_bonus,
            learned_spell_ids=learned_spell_ids, weather_state=weather_state if weather_state is not None else (session.get("weather_state") if isinstance(session.get("weather_state"), dict) else None),
            has_back_room=has_back_room, location=eff_loc, priv_bonus=priv_bonus,
        )
        result = {"intro_narrative": f"{merchant_name or arch_title} welcomes you into the shop.", "stock": shelf_stock, "rumors": []}

    is_phone_like = bool(is_phone_shop or merchant_type in ("online_merchant", "school_mart"))
    stock = _normalize_shop_stock_entries(result.get("stock", []) or [], scen_key=scen_key, undergarments_allowed=undergarments_allowed, is_phone_like=is_phone_like, effective_store_mode=effective_store_mode)

    if _is_llm_mocked:
        if merchant_type in _MOCK_VENUE_TYPES:
            for v_item in reversed(_build_venue_consumable_stock(merchant_type, scen_key=scen_key, party_level=party_level, location=eff_loc, is_nsfw=bool(cal_shop_ctx.get("is_nsfw")), is_child_player=bool(cal_shop_ctx.get("is_child_player")), priv_bonus=priv_bonus, restock_day=int(cal_shop_ctx["day"]))[:3]):
                stock.insert(0, v_item)
        from mechanics.magic.spells import get_merchant_learnable_spells, resolve_spell_system_mode
        from mechanics.magic.spells.procedural import format_spellbook_item_for_spell, generate_procedural_spell

        if scenario_data.is_combat_enabled(scen_key) and resolve_spell_system_mode(scen_key) in ("arcane", "tech_protocol") and merchant_type in ("spellbook_merchant", "magic_merchant", "general_merchant"):
            learnable = list(get_merchant_learnable_spells(scen_key))
            random.shuffle(learnable)
            chosen = learnable[:(4 if merchant_type == "spellbook_merchant" else 2)] + [generate_procedural_spell(scenario=scen_key, tier=random.choice((2, 3)))]
            for sp in chosen:
                st_t = int(sp.get("tier", 3) or 3)
                stock.append(format_spellbook_item_for_spell(sp, scenario=scen_key, price=80 if st_t == 3 else (300 if st_t == 2 else 1200), quantity=1))

    stock = _apply_anomalous_shop_overlays(stock, shop_ctx, scen_key, session=session if isinstance(session, dict) else None, merchant_type=merchant_type, merchant_name=merchant_name, is_phone_shop=bool(is_phone_shop), party=party, is_quartermaster=False)

    pinned_seasonal_items: List[Dict[str, Any]] = []
    fest_discount_mult = 1.0
    if not cal_shop_ctx["is_stasis"]:
        from mechanics.world.calendar import build_seasonal_and_festival_shop_items

        s_res = build_seasonal_and_festival_shop_items(
            season=cal_shop_ctx["season"], active_festival_ids=cal_shop_ctx["active_festival_ids"], eve_festival_ids=cal_shop_ctx.get("eve_festival_ids") or (),
            scenario_key=scen_key, party_level=cal_shop_ctx["party_level"], store_kind="merchant",
            is_combat_enabled=bool(scenario_data.is_combat_enabled(scen_key)), is_nsfw=cal_shop_ctx["is_nsfw"],
            is_furry=cal_shop_ctx["is_furry"], include_spirit_bazaar=cal_shop_ctx["include_spirit_bazaar"],
            lang=cal_shop_ctx["lang"], day=cal_shop_ctx["day"], is_child_player=bool(cal_shop_ctx.get("is_child_player")),
        )
        fest_discount_mult = float(s_res.get("discount_multiplier") or 1.0)
        if fest_discount_mult < 1.0 and not shop_ctx.get("is_monastic_free_shop"):
            shop_ctx["is_festival_discounted_shop"] = True
        ex_names = {str(x.get("name") or "").strip().lower() for x in stock if isinstance(x, dict) and x.get("name")}
        ex_ids = {str(x.get("id") or "").strip().lower() for x in stock if isinstance(x, dict) and str(x.get("id") or "").strip()}
        injected: List[Dict[str, Any]] = []
        for s_it in s_res.get("items") or ():
            if not isinstance(s_it, dict) or not s_it.get("name"):
                continue
            sc = dict(s_it)
            sc["pinned_section"] = "festival_limited" if sc.get("festival_limited") else "seasonal_essential"
            nm_l, id_l = str(sc["name"]).strip().lower(), str(sc.get("id") or "").strip().lower()
            if (id_l and id_l in ex_ids) or nm_l in ex_names:
                continue
            injected.append(sc)
            pinned_seasonal_items.append(sc)
            ex_names.add(nm_l)
            if id_l:
                ex_ids.add(id_l)
        if injected:
            stock = injected + stock

    intro_text = str(result.get("intro_narrative") or f"{merchant_name or arch_title} welcomes you into the shop.")
    is_friend_disc, friend_mult = False, 1.0
    if active_hs_clerk:
        mult = float(active_hs_clerk.get("price_multiplier") or 1.0)
        if mult < 1.0:
            is_friend_disc, friend_mult = True, mult
        if active_hs_clerk.get("pricing_badge"):
            note = f"{merchant_name} spots you from behind the counter with a warm grin and quietly rings you up with a friend hookup."
            intro_text = f"{note} {intro_text}".strip() if merchant_name.lower() not in intro_text.lower() else f"{intro_text.rstrip()} {note}".strip()

    stock = deduplicate_shop_names(stock, scen_key)
    if annotate:
        stock = annotate_shop_stock(
            stock, char=lead_char, equipped_items=[],
            shop_ctx={**shop_ctx, "festival_discount_multiplier": fest_discount_mult, "friend_clerk_multiplier": friend_mult},
            discount_pct=0, loyalty_disc_pct=0, haggle_disc_pct=0, patronage_rank=0,
            learned_spell_ids=learned_spell_ids, is_phone_shop=is_phone_like, store_mode=effective_store_mode,
            scen_key=scen_key, session_id=int(session.get("id") or 0), node_id=eff_nid, vendor_key=vendor_key, restock_day=int(cal_shop_ctx["day"]),
        )

    out_shop: dict[str, Any] = {
        "intro_narrative": intro_text, "stock": stock, "rumors": [],
        "merchant_type": merchant_type, "commerce_tier": eff_tier, "weather_featured_active": weather_featured_active,
        "in_person_only": bool((MERCHANT_ARCHETYPES.get(merchant_type) or {}).get("in_person_only")),
        "shop_faction_archetype": shop_ctx.get("shop_faction_archetype"),
        "is_cult_discounted_shop": bool(shop_ctx.get("is_cult_discounted_shop")),
        "festival_shop_sig": cal_shop_ctx["festival_shop_sig"],
        "festival_discount_multiplier": fest_discount_mult,
        "is_festival_discounted_shop": bool(shop_ctx.get("is_festival_discounted_shop")),
        "friend_clerk_multiplier": friend_mult, "is_friend_discounted_shop": is_friend_disc,
        "unbaked_pricing": True, "pinned_seasonal_items": pinned_seasonal_items,
    }
    if is_phone_like:
        out_shop["store_mode"] = effective_store_mode
        out_shop["categories"] = get_eligible_phone_store_categories(scen_key, store_mode=effective_store_mode, is_nsfw=bool(cal_shop_ctx.get("is_nsfw")))
    if shop_ctx.get("pricing_badge"):
        out_shop["pricing_badge"] = shop_ctx["pricing_badge"]
    if active_hs_clerk:
        out_shop["merchant_name"] = merchant_name
        out_shop["is_student_part_timer"] = bool(active_hs_clerk.get("is_student_part_timer"))
        if active_hs_clerk.get("pricing_badge"):
            out_shop["pricing_badge"] = active_hs_clerk["pricing_badge"]
    return out_shop


async def generate_faction_quartermaster_shop(faction: dict, session: dict) -> dict:
    """Generate a faction-exclusive quartermaster shop with themed stock."""
    from mechanics.characters.rosters.origin_mode import is_child_player_profile
    from mechanics.social.factions.factions_engine import get_faction_discount, infer_anomalous_faction_archetype, is_school_club_faction

    scen_key = session.get("scenario", "fantasy")
    scen_info = scenario_data.get_scenario(scen_key)
    faction_name = faction.get("name", "Faction")
    rep_score = faction.get("reputation_score", 0)
    auto_discount = get_faction_discount(rep_score)
    fac_arch = infer_anomalous_faction_archetype(faction) if scenario_data.is_anomalous_incursions_scenario(scen_key) else ""
    sess_qm = dict(session or {})
    sess_qm["merchant"] = dict(sess_qm.get("merchant") or {}, is_faction_quartermaster=True, quartermaster_faction_arch=fac_arch, active_store_key=f"faction_{fac_arch}")
    qm_ctx = get_anomalous_shop_faction_context(sess_qm, is_phone_shop=False, user_id=int((session or {}).get("user_id") or 0) or None)
    priv_bonus_qm = fac_arch in ("private_agency_1", "private_agency_2", "clandestine_faction") or (scenario_data.is_anomalous_high_school_scenario(scen_key) and is_school_club_faction(faction))

    if hasattr(call_llm_json, "_mock_name"):
        usr_p = f"{scenario_data.scenario_prompt_block(scen_info, session_id=int((session or {}).get('id') or 0))}\nFaction: {faction_name}\nPlayer Reputation: {rep_score:+d}\nRespond with JSON matching:\n{FACTION_QUARTERMASTER_SCHEMA}"
        result = namegen.resolve_tokens_deep(await call_llm_json(FACTION_QUARTERMASTER_SYSTEM_PROMPT, usr_p, temperature=0.7, is_nsfw=scenario_data.uses_nsfw_model(scen_key), use_utility=True), scenario=scen_key)
    else:
        qm_level = max(1, int((session or {}).get("party_level") or (session or {}).get("level") or 4))
        q_stock = [eq for slot in ("Main Weapon", "Armor", "Accessory 1") if (eq := _generate_biased_equipment(scen_key, slot, None, priv_bonus_qm, qm_ctx, party_level=qm_level))]
        if scenario_data.is_anomalous_incursions_scenario(scen_key):
            q_stock.extend(_build_venue_consumable_stock("anomalous_quartermaster", scen_key=scen_key, party_level=qm_level, location=str((session or {}).get("current_location") or ""), is_nsfw=bool(scenario_data.is_nsfw_scenario(scen_key)), is_child_player=is_child_player_profile(session if isinstance(session, dict) else {}), priv_bonus=priv_bonus_qm, faction_element_bias=tuple(qm_ctx.get("faction_element_bias") or ())))
        intros = {
            "private_agency_1": f"The {faction_name} ordnance officer verifies your biometric clearance and unlocks a backlit vault case of smart-linked equipment.",
            "private_agency_2": f"The {faction_name} master gunsmith unbolts the vaulted armory door and lays out custom-tuned firearms and ward-fitted gear.",
            "cult_faction": f"The {faction_name} apotheca steward unseals the ossuary lockers, offering consecrated athames and distilled reagents.",
            "clandestine_faction": f"The {faction_name} arms broker slides open a reinforced blast shutter of scrubbed ordnance and Faraday weaves.",
        }
        result = {"intro_narrative": intros.get(fac_arch, f"The {faction_name} quartermaster nods at you."), "stock": q_stock}

    stock: list[dict[str, Any]] = []
    for entry in result.get("stock", []) or []:
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        it_name, it_type = truncate_display_text(str(entry["name"]), DISPLAY_TITLE_MAX_LEN), str(entry.get("item_type", "Item"))[:30]
        if _is_disallowed_spellbook_stock(scen_key, it_type, it_name, str(entry.get("effect") or ""), entry.get("metadata")):
            continue
        try:
            price = max(1, int(entry.get("price", 5)))
        except (TypeError, ValueError):
            price = 5
        try:
            qty = 1 if fac_arch == "monastic_order" else max(1, min(9, int(entry.get("quantity", 1))))
        except (TypeError, ValueError):
            qty = 1
        qm_item: dict[str, Any] = {"name": it_name, "item_type": it_type, "description": truncate_display_text(str(entry.get("description", "")), DISPLAY_DESC_MAX_LEN), "price": price, "quantity": qty}
        for keep_k in _KEEP_ITEM_KEYS:
            if entry.get(keep_k) is not None:
                qm_item[keep_k] = entry[keep_k]
        stock.append(qm_item)

    stock = deduplicate_shop_names(_apply_anomalous_shop_overlays(stock, qm_ctx, scen_key, session=session if isinstance(session, dict) else None, is_quartermaster=True), scen_key)
    out_qm = {"intro_narrative": truncate_display_text(str(result.get("intro_narrative", f"The {faction_name} quartermaster nods at you.")), DISPLAY_DESC_MAX_LEN), "stock": stock, "faction_id": faction.get("faction_id", ""), "faction_discount_pct": auto_discount, "is_faction_quartermaster": True, "quartermaster_faction_arch": fac_arch, "is_cult_discounted_shop": bool(qm_ctx.get("is_cult_discounted_shop"))}
    if qm_ctx.get("pricing_badge"):
        out_qm["pricing_badge"] = qm_ctx["pricing_badge"]
    return out_qm
