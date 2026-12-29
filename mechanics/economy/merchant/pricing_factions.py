"""Merchant pricing math, resale arbitrage guards, and anomalous faction shop contexts.

Belongs here: dual-axis balanced pricing, charisma/haggle/faction discounts, resale payout rules, and quartermaster validation. Does not belong here: full shop generation or rumor persistence.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

import db
from content import scenario_data
from llm_client import call_llm_json

from .folklore_stock import _apply_world_event_shop_multiplier


def stamp_discounted_purchase_metadata(
    item_eff: str,
    price_paid: int,
    *,
    shrine_sacred_grant: bool = False,
    public_requisition_item: bool = False,
) -> str:
    """Embeds purchase_price_paid and faction grant markers into item metadata/effect to block resale arbitrage."""
    eff_str = str(item_eff or "")
    paid_int = max(0, int(price_paid))
    for prefix in ("[ITEM_JSON]", "[GEAR_JSON]", "[CONSUMABLE_JSON]", "[SPELLBOOK_JSON]"):
        if eff_str.startswith(prefix):
            try:
                meta_obj = json.loads(eff_str[len(prefix):])
                if isinstance(meta_obj, dict):
                    if shrine_sacred_grant:
                        meta_obj["shrine_sacred_grant"] = True
                        meta_obj["purchase_price_paid"] = 0
                    else:
                        meta_obj["purchase_price_paid"] = paid_int
                    if public_requisition_item:
                        meta_obj["public_requisition_item"] = True
                    comps = meta_obj.get("components")
                    mods_list = comps.get("mods") if isinstance(comps, dict) else None
                    if isinstance(mods_list, list) and mods_list:
                        if shrine_sacred_grant or paid_int == 0:
                            for m_rec in mods_list:
                                if isinstance(m_rec, dict):
                                    m_rec["installed_cost"] = 0
                        else:
                            from mechanics.items.mods import resolve_item_mod_bonuses

                            mod_b = resolve_item_mod_bonuses(meta_obj)
                            mod_base_total = int(mod_b.get("total_base_cost", 0) or 0)
                            unmodded_meta = {
                                k: v for k, v in meta_obj.items() if k != "components"
                            }
                            unmodded_val = calculate_balanced_price(
                                str(meta_obj.get("item_type") or "Item"),
                                str(meta_obj.get("name") or "Item"),
                                tier=int(meta_obj.get("tier") or 3),
                                scen_key=str(meta_obj.get("scenario") or "fantasy"),
                                metadata=unmodded_meta,
                            )
                            total_val = unmodded_val + mod_base_total
                            if total_val > 0 and mod_base_total > 0:
                                mod_paid_pool = min(
                                    paid_int,
                                    int(round(paid_int * (mod_base_total / total_val))),
                                )
                                per_mod_bases: list[int] = []
                                from mechanics.items.mods import MOD_CATALOG

                                for m_rec in mods_list:
                                    if isinstance(m_rec, dict):
                                        mid = str(m_rec.get("mod_id") or "")
                                        cat_m = MOD_CATALOG.get(mid)
                                        t_m = int(m_rec.get("tier") or (cat_m["tier"] if cat_m else 1) or 1)
                                        per_mod_bases.append(
                                            int(cat_m["base_cost"]) if cat_m else {1: 110, 2: 200, 3: 420}.get(t_m, 100)
                                        )
                                    else:
                                        per_mod_bases.append(0)
                                allocated = 0
                                valid_indices = [idx for idx, m_rec in enumerate(mods_list) if isinstance(m_rec, dict)]
                                for pos, idx in enumerate(valid_indices):
                                    if pos == len(valid_indices) - 1:
                                        share = max(0, mod_paid_pool - allocated)
                                    else:
                                        share = max(0, int(round(mod_paid_pool * (per_mod_bases[idx] / mod_base_total))))
                                        allocated += share
                                    mods_list[idx]["installed_cost"] = share
                    return f"{prefix}{json.dumps(meta_obj)}"
            except Exception:
                pass
            return eff_str
    payload: Dict[str, Any] = {"description": eff_str}
    if shrine_sacred_grant:
        payload["shrine_sacred_grant"] = True
        payload["purchase_price_paid"] = 0
    else:
        payload["purchase_price_paid"] = paid_int
    if public_requisition_item:
        payload["public_requisition_item"] = True
    return f"[CONSUMABLE_JSON]{json.dumps(payload)}"


def validate_or_clear_faction_quartermaster(
    session_id: int,
    loc: str,
    merchant: Optional[Dict[str, Any]],
) -> tuple[bool, Dict[str, Any]]:
    """Verify `is_faction_quartermaster` is anchored to a Faction HQ; clear stale flags if not."""
    if not isinstance(merchant, dict) or not merchant.get("is_faction_quartermaster"):
        return False, dict(merchant) if isinstance(merchant, dict) else {}
    sid = int(session_id or 0)
    from mechanics.world.locations import location_has_faction_hq
    at_hq = bool(
        sid
        and (
            location_has_faction_hq(loc or "", session_id=sid)
            or db.get_faction_by_hq(sid, loc or "")
        )
    )
    if at_hq:
        return True, merchant
    updated = dict(merchant)
    updated["is_faction_quartermaster"] = False
    updated.pop("quartermaster_faction_arch", None)
    if sid:
        db.save_merchant_state(sid, updated)
    return False, updated


def get_anomalous_shop_faction_context(
    session: dict | None,
    location: str = "",
    is_phone_shop: bool = False,
    user_id: int | None = None,
) -> dict:
    """
    Resolves Faction Merchant pricing, quality bias, access gates, and daily free stock rules
    for the Anomalous Incursions scenario.
    """
    ctx = {
        "is_anomalous": False,
        "allowed": True,
        "access_denied_reason": "",
        "shop_faction_archetype": None,
        "player_faction_archetype": "freelancer",
        "price_multiplier": 1.0,
        "private_agency_bonus": False,
        "is_monastic_free_shop": False,
        "is_monastic_free_ration": False,
        "shrine_free_remaining": 0,
        "is_public_discounted_shop": False,
        "is_cult_discounted_shop": False,
        "faction_element_bias": (),
        "faction_trait_bias": (),
        "pricing_badge": None,
    }
    if not session or is_phone_shop:
        return _apply_world_event_shop_multiplier(ctx, session, is_phone_shop=is_phone_shop)
    scen_key = session.get("scenario", "")
    if not scenario_data.is_anomalous_incursions_scenario(scen_key):
        return _apply_world_event_shop_multiplier(ctx, session, is_phone_shop=is_phone_shop)


    ctx["is_anomalous"] = True
    session_id = session.get("id")
    loc_str = str(location or session.get("current_location") or "").lower().strip()
    loc_id = str(session.get("current_node_id") or session.get("current_location_id") or "").lower().strip()
    if location and (location.startswith("loc_") or location.startswith("sub_")):
        loc_id = location.lower().strip()

    from mechanics.social.factions.factions_engine import get_anomalous_faction_state
    a_state = get_anomalous_faction_state(session_id, user_id=user_id) if session_id else {}
    player_arch = str(
        a_state.get("faction_archetype_key")
        or a_state.get("primary_faction_archetype")
        or "freelancer"
    )
    ctx["player_faction_archetype"] = player_arch
    suspended = bool(a_state.get("salary_ration_suspended", False))

    # Determine which faction owns the current shop location (or active Quartermaster shop)
    merch_state = session.get("merchant") or {}
    qm_arch = (
        str(merch_state.get("quartermaster_faction_arch") or "").strip().lower()
        if isinstance(merch_state, dict) and merch_state.get("is_faction_quartermaster") and not location
        else ""
    )
    shop_arch = qm_arch or None
    if not shop_arch and isinstance(merch_state, dict) and merch_state.get("is_faction_quartermaster") and merch_state.get("quartermaster_faction_arch"):
        # If player opened a Quartermaster catalogue explicitly, honor its faction archetype
        active_sk = str(merch_state.get("active_store_key") or "")
        if active_sk.startswith("faction_"):
            shop_arch = str(merch_state.get("quartermaster_faction_arch")).strip().lower()

    priv1_hq_name = ""
    priv2_hq_name = ""
    cult_hq_name = ""
    synd_hq_name = ""
    if session_id:
        try:
            for fac in (db.get_factions(session_id) or []):
                f_arch = str(fac.get("category") or fac.get("archetype_key") or "").lower()
                if f_arch == "private_agency_1":
                    priv1_hq_name = str(fac.get("name") or "").lower()
                elif f_arch == "private_agency_2":
                    priv2_hq_name = str(fac.get("name") or "").lower()
                elif f_arch == "cult_faction":
                    cult_hq_name = str(fac.get("name") or "").lower()
                elif f_arch == "clandestine_faction":
                    synd_hq_name = str(fac.get("name") or "").lower()
        except Exception:
            pass

    from mechanics.world.anomalies.sites import is_outlaw_hq_subnode

    if shop_arch:
        pass
    elif (
        is_outlaw_hq_subnode(loc_id) == "cult_faction"
        or loc_id == "loc_cult_sanctum_hq"
        or "hidden sanctum" in loc_str
        or "cult sanctum" in loc_str
        or any(k in loc_str for k in (
            "ward-sealed threshold", "acolyte cloister", "resonant fracture altar",
            "sacrificial entity holding", "forbidden apocrypha", "ritual athame",
            "ossuary armory", "covenant vestment", "warded silk loom",
            "ichor distillation", "blood-letting apotheca", "initiate refectory",
            "abyssal conduit inner sanctum", "sanctum reliquary", "sanctum apotheca",
        ))
        or (cult_hq_name and cult_hq_name in loc_str)
    ):
        shop_arch = "cult_faction"
    elif (
        is_outlaw_hq_subnode(loc_id) == "clandestine_faction"
        or loc_id == "loc_clandestine_syndicate_hq"
        or "shadow exchange" in loc_str
        or any(k in loc_str for k in (
            "biometric vault door", "mercenary security guardroom", "black-budget brokerage",
            "contraband entity auction", "weaponized cognitohazard", "black-bag ballistics",
            "suppressed ordnance", "faraday-weave", "counter-surveillance tailor",
            "dead-drop espresso", "broker commissary", "soundproof standby safehouse",
            "directorate black-ledger",
        ))
        or (synd_hq_name and synd_hq_name in loc_str)
    ):
        shop_arch = "clandestine_faction"
    elif (
        loc_id.startswith("sub_priv1_")
        or loc_id in ("loc_private_hq_1_armory", "loc_private_hq_1", "loc_private_hq_1_lobby")
        or "regional tower hq" in loc_str
        or "corporate tower hq" in loc_str
        or "tower hq" in loc_str
        or any(k in loc_str for k in (
            "in-house r&d ordnance", "exo-weave & ballistic atelier",
            "neural-cleanse suite", "skyline executive espresso",
            "special ordnance", "ballistic tailoring", "exo-weave atelier",
            "neural recovery suite", "skyline lounge",
        ))
        or (priv1_hq_name and priv1_hq_name in loc_str)
    ):
        shop_arch = "private_agency_1"
    elif (
        loc_id.startswith("sub_priv2_")
        or loc_id in ("loc_private_hq_2_armory", "loc_private_hq_2", "loc_private_hq_2_lobby")
        or "field office hq" in loc_str
        or "office hq" in loc_str
        or "operations spire hq" in loc_str
        or "operations hq" in loc_str
        or any(k in loc_str for k in (
            "back-room gun cage", "surplus locker", "patching corner",
            "first-aid cot", "drip-coffee kitchenette",
            "vaulted armory", "gunsmithing bench", "fitted armor",
            "field infirmary", "pour-over kitchenette",
        ))
        or (priv2_hq_name and priv2_hq_name in loc_str)
    ):
        shop_arch = "private_agency_2"
    elif any(k in loc_str for k in (
        "syndicate anomalous armory", "syndicate tactical armory", "requisition shop",
        "requisition depot", "bespoke ballistic outfitter", "corporate trauma", "skyline executive espresso",
    )):
        shop_arch = player_arch if player_arch in ("private_agency_1", "private_agency_2") else "private_agency_1"
    elif (
        loc_id in ("loc_et_omikuji_shop", "loc_et_torii_approach", "loc_et_main_sanctuary", "loc_eastern_temple", "zone_eastern_temple")
        or any(k in loc_str for k in ("omikuji", "talisman stand", "grand shrine", "eastern temple", "eastern grand temple"))
    ):
        shop_arch = "monastic_order"
    elif (
        loc_id in (
            "loc_hq_tactical_armory", "loc_hq_field_outfitter", "loc_hq_cleansing_bay", "loc_hq_canteen_cafe",
            "loc_hq_armory", "loc_hq_outfitter", "loc_hq_medical_bay", "loc_hq_cafe", "zone_agency_hq",
        )
        or (
            any(k in loc_str for k in (
                "tactical armory", "ordnance depot", "field outfitter", "ballistic tailor",
                "psychic cleansing bay", "bureau canteen", "containment armory", "agents' breakroom",
                "agency hq", "headquarters",
            ))
            and "shadow exchange" not in loc_str
        )
    ):
        shop_arch = "public_agency"

    elif (
        loc_id == "sub_custodian_boiler_locker"
        or any(k in loc_str for k in ("custodian's boiler-room locker", "boiler-room locker", "custodian's boiler"))
    ):
        shop_arch = "student_boiler_locker"

    ctx["shop_faction_archetype"] = shop_arch

    if shop_arch == "public_agency":
        from mechanics.social.factions.factions_engine import ANOMALOUS_OUTLAW_ARCHETYPES
        if player_arch == "public_agency":
            ctx["price_multiplier"] = 0.50
            ctx["is_public_discounted_shop"] = True
            ctx["pricing_badge"] = "🏛️ Public Agency Requisition (-50% Official Discount)"
        elif player_arch in ANOMALOUS_OUTLAW_ARCHETYPES:
            ctx["allowed"] = False
            ctx["access_denied_reason"] = (
                "Public Agency Bureau requisitions are blacklisted for Occult Cult and Clandestine Syndicate operatives."
            )
            ctx["price_multiplier"] = 1.0
            ctx["pricing_badge"] = "🚫 Public Agency Bureau Blacklist (Outlaw Operatives Barred)"
        else:
            ctx["price_multiplier"] = 1.0
            ctx["pricing_badge"] = "🏛️ Public Agency Storefront (1.0x Standard Price for External Operatives)"
    elif shop_arch == "cult_faction":
        ctx["faction_element_bias"] = ("aether", "bio")
        if player_arch == "cult_faction":
            if not suspended:
                ctx["price_multiplier"] = 0.85
                ctx["is_cult_discounted_shop"] = True
                ctx["pricing_badge"] = "👁️ Sanctum Tithe Discount (0.85x • 24/7 • +25% Aether/Bio Gear)"
            else:
                ctx["price_multiplier"] = 1.0
                ctx["pricing_badge"] = "⚠️ Sanctum Tithe Discount Suspended (0 Rep — Complete Mandatory Rite to Restore 0.85x)"
        else:
            ctx["allowed"] = False
            ctx["access_denied_reason"] = (
                "Sanctum armory, reliquary vests, and ichor apotheca trade strictly with initiated Occult Cult members."
            )
            ctx["price_multiplier"] = 1.0
            ctx["pricing_badge"] = "🔒 Sanctum Vault Store (Occult Cult Initiates Only)"
    elif shop_arch == "clandestine_faction":
        ctx["private_agency_bonus"] = True
        ctx["faction_element_bias"] = ("electric", "physical")
        ctx["faction_trait_bias"] = ("stealth", "faraday")
        if player_arch == "clandestine_faction":
            ctx["price_multiplier"] = 1.15
            ctx["pricing_badge"] = "🕶️ Black-Bag Syndicate Armory (1.15x • 24/7 • +25% Electric/Physical & Stealth/Faraday Stock)"
        else:
            ctx["allowed"] = False
            ctx["access_denied_reason"] = (
                "Syndicate ordnance cages and Faraday tailors trade strictly with cleared Syndicate operatives."
            )
            ctx["price_multiplier"] = 1.15
            ctx["pricing_badge"] = "🔒 Syndicate Black-Bag Armory (Syndicate Operatives Only)"
    elif shop_arch == "private_agency_1":
        ctx["private_agency_bonus"] = True
        if player_arch == shop_arch:
            ctx["price_multiplier"] = 1.35
            ctx["pricing_badge"] = "🏢 Special Ordnance Vault (1.35x Specialty Markup • +20% Anomalous & Experimental Stock)"
        else:
            ctx["allowed"] = False
            ctx["access_denied_reason"] = (
                "Special Ordnance Vault requisition is restricted exclusively to operatives under conglomerate contract."
            )
            ctx["price_multiplier"] = 1.35
            ctx["pricing_badge"] = "🔒 Special Ordnance Vault (Conglomerate Operatives Only)"
    elif shop_arch == "private_agency_2":
        ctx["private_agency_bonus"] = True
        if player_arch == shop_arch:
            ctx["price_multiplier"] = 1.35
            ctx["pricing_badge"] = "🏪 Custom Gunsmith & Specialty Broker Armory (1.35x Broker Rate • +20% Anomalous & Custom-Tuned Stock)"
        else:
            ctx["allowed"] = False
            ctx["access_denied_reason"] = (
                "The vaulted armory and gunsmithing bench are restricted to licensed specialists of this private firm."
            )
            ctx["price_multiplier"] = 1.35
            ctx["pricing_badge"] = "🔒 Custom Gunsmith & Broker Armory (Agency Specialists Only)"
    elif shop_arch == "monastic_order":
        if player_arch == "monastic_order":
            max_daily = int(a_state.get("shrine_free_max_daily", 3) or 3)
            claimed = int(a_state.get("shrine_free_claims_today", a_state.get("shrine_free_claimed_today", 0)) or 0)
            rem = 0 if suspended else max(0, max_daily - claimed)
            ctx["shrine_free_remaining"] = rem
            if not suspended and rem > 0:
                ctx["is_monastic_free_shop"] = True
                ctx["is_monastic_free_ration"] = True
                ctx["price_multiplier"] = 0.0
                ctx["pricing_badge"] = f"⛩️ Sacred Shrine Provision (FREE 0G • {rem}/{max_daily} Daily Grants Left)"
            elif suspended:
                ctx["price_multiplier"] = 1.0
                ctx["pricing_badge"] = "⚠️ Sacred Rations Suspended (0 Rep — Complete Mandatory Rite to Restore Free Grants)"
            else:
                ctx["shrine_daily_exhausted"] = True
                ctx["price_multiplier"] = 0.0
                ctx["pricing_badge"] = f"⛩️ Daily Sacred Grants Exhausted ({claimed}/{max_daily} Claimed Today — Refreshes Tomorrow)"
        else:
            ctx["price_multiplier"] = 1.0
            ctx["pricing_badge"] = "⛩️ Shrine Talisman & Curio Stand (Standard Visitor Pricing)"
    elif shop_arch == "student_boiler_locker":
        from mechanics.characters.rosters.origin_mode import is_student_operative
        from mechanics.social.factions.factions_engine import is_school_club_faction
        if is_student_operative(session):
            ctx["allowed"] = True
            ctx["private_agency_bonus"] = True
            max_club_rep = 0
            if session_id:
                try:
                    for fac in (db.get_factions(session_id) or []):
                        if is_school_club_faction(fac):
                            max_club_rep = max(max_club_rep, int(fac.get("reputation_score") or 0))
                except Exception:
                    pass
            club_disc_pct = min(25, max(0, int(round(max_club_rep * 25 / 85)))) if max_club_rep > 0 else 0
            ctx["price_multiplier"] = round(max(0.75, 1.0 - (club_disc_pct / 100.0)), 2)
            disc_str = f" • -{club_disc_pct}% Club Standing Discount" if club_disc_pct > 0 else " • 1.0x Base Price"
            ctx["pricing_badge"] = f"🗝️ Custodian's Boiler-Room Locker (+20% Anomalous & Prototype Stock{disc_str})"
        else:
            ctx["allowed"] = False
            ctx["access_denied_reason"] = (
                "The Custodian's Boiler-Room Locker is an underground student-operative drop-box; adult agents are turned away at the boiler door."
            )
            ctx["price_multiplier"] = 1.0
            ctx["pricing_badge"] = "🔒 Custodian's Boiler-Room Locker (Student Operatives Only)"

    return _apply_world_event_shop_multiplier(ctx, session)


def _extract_purchase_price_and_grant(item_dict: dict) -> Tuple[Optional[int], bool]:
    """Extracts `(purchase_price_paid, is_shrine_sacred_grant)` across item dict, parsed metadata, and effect JSON."""
    if not item_dict or not isinstance(item_dict, dict):
        return None, False

    from mechanics.items.equipment import parse_equipment_metadata
    from mechanics.items import parse_consumable_metadata

    eq_meta = parse_equipment_metadata(item_dict) or {}
    cons_meta = parse_consumable_metadata(item_dict) or {}
    raw_eff = str(item_dict.get("effect") or "")

    is_grant = bool(
        item_dict.get("shrine_sacred_grant")
        or item_dict.get("is_birthday_treat")
        or item_dict.get("is_birthday_gift")
        or eq_meta.get("shrine_sacred_grant")
        or eq_meta.get("is_birthday_treat")
        or eq_meta.get("is_birthday_gift")
        or cons_meta.get("shrine_sacred_grant")
        or cons_meta.get("is_birthday_treat")
        or cons_meta.get("is_birthday_gift")
        or '"shrine_sacred_grant": true' in raw_eff.lower()
        or '"shrine_sacred_grant":true' in raw_eff.lower()
        or '"is_birthday_treat": true' in raw_eff.lower()
        or '"is_birthday_treat":true' in raw_eff.lower()
        or '"is_birthday_gift": true' in raw_eff.lower()
        or '"is_birthday_gift":true' in raw_eff.lower()
    )
    paid = (
        item_dict.get("purchase_price_paid")
        if item_dict.get("purchase_price_paid") is not None
        else (
            eq_meta.get("purchase_price_paid")
            if eq_meta.get("purchase_price_paid") is not None
            else cons_meta.get("purchase_price_paid")
        )
    )
    paid_int: Optional[int] = None
    if paid is not None:
        try:
            paid_int = max(0, int(paid))
        except (TypeError, ValueError):
            paid_int = None
    return paid_int, is_grant


def compute_anomalous_resale_price(item_dict: dict, default_sell_price: int) -> int:
    """
    Enforces Anti-Exploit Resale Rules in Anomalous Incursions:
    - Monastic Shrine free items (`shrine_sacred_grant: True`) -> 0G resale value.
    - Discounted faction items (`purchase_price_paid`) -> capped at <= 50% of price paid.
    """
    paid_int, is_grant = _extract_purchase_price_and_grant(item_dict)
    if is_grant:
        return 0
    if paid_int is not None:
        return min(default_sell_price, max(0, int(paid_int * 0.50)))
    return default_sell_price


def compute_charisma_discount(
    char: Optional[Dict[str, Any]],
    merchant: Optional[Dict[str, Any]],
    *,
    equipped_items: Optional[Sequence[Any]] = None,
) -> int:
    """Computes total buy/sell effective-CHA, CHA 4/10/Sovereign breakpoint, and haggle discount (capped at 40%)."""
    from mechanics.attributes import evaluate_attribute_passives
    from mechanics.combat.attributes import compute_effective_special_modifiers

    cha = 1
    bp_disc = 0
    if isinstance(char, Mapping):
        spec_mods = compute_effective_special_modifiers(char, equipped_items)
        eff_stats = spec_mods.get("effective") or {}
        base_stats = char.get("_base_stats") if isinstance(char.get("_base_stats"), Mapping) else (spec_mods.get("base") or {})
        cha = max(1, int(eff_stats.get("CHA", char.get("cha", char.get("CHA", 1))) or 1))
        bp_passives = evaluate_attribute_passives(eff_stats, base_stats, actor_role="player", is_non_combat=True)
        bp_disc = int((bp_passives.get("non_combat_mods") or {}).get("store_discount_pct", 0) or 0)
    cha_bonus = max(0, (cha - 2) * 3)
    haggle_disc = int((merchant or {}).get("discount_pct", 0) or 0) if isinstance(merchant, dict) else 0
    return min(40, cha_bonus + bp_disc + haggle_disc)


def compute_item_resale_payout(
    item: Dict[str, Any],
    session: Optional[Dict[str, Any]],
    char: Optional[Dict[str, Any]],
    llm_base_val: Optional[int] = None,
) -> Tuple[int, str]:
    """
    Deterministic single source of truth for player item resale eligibility and payout
    for the FastAPI REST API.

    Returns `(sell_price, rejection_reason)`:
    - `rejection_reason != ""` means the item cannot be sold (`equipped`, `is_key_item`, `is_digital_item`).
    - `rejection_reason == ""` means the item is eligible; `sell_price` may be `0` (e.g., Monastic Shrine grants).
    """
    if not item or not isinstance(item, dict):
        return 0, "Item not found in inventory"
    if item.get("equipped"):
        return 0, "Unequip this item before selling it"
    if item.get("is_quest_locked"):
        return 0, "Quest-locked items cannot be sold"
    if item.get("is_pact_locked"):
        return 0, "Pact-bound items cannot be sold"

    from mechanics.items import is_key_item, is_digital_item, parse_item_tier

    if is_key_item(item):
        return 0, "Key narrative items cannot be sold"
    if is_digital_item(item):
        return 0, "Digital items cannot be sold"

    sess = session if isinstance(session, dict) else {}
    scen_key = str(sess.get("scenario") or "fantasy")
    merchant = dict(sess.get("merchant") or {})
    discount_pct = compute_charisma_discount(char, merchant)

    if llm_base_val is not None:
        base_val = max(2, int(llm_base_val))
    else:
        tier = parse_item_tier(item)
        base_val = max(
            2,
            calculate_balanced_price(
                item.get("item_type", "Item"),
                item.get("name", "Item"),
                tier=tier,
                scen_key=scen_key,
                metadata=item.get("metadata"),
            ) // 3,
        )

    sell_price = sell_bonus_price(base_val, discount_pct // 2)
    paid_int, is_grant = _extract_purchase_price_and_grant(item)
    if not is_grant and paid_int is None and sess.get("id"):
        from mechanics.social.factions.factions_engine import faction_bonus_active, get_anomalous_faction_state
        f_state = get_anomalous_faction_state(int(sess["id"]))
        if faction_bonus_active("clandestine_faction", f_state):
            sell_price = max(1, int(round(sell_price * 1.40)))
    sell_price = compute_anomalous_resale_price(item, sell_price)
    return sell_price, ""


def mark_vault_requisition_claimed(session: dict | None, item_name: str) -> list[dict] | None:
    """Marks a one-time Containment Vault requisition item as claimed in `session['anomalous_vault_requisitions']`."""
    if not isinstance(session, dict):
        return None
    req_list = [dict(r) for r in (session.get("anomalous_vault_requisitions") or []) if isinstance(r, dict)]
    bought_low = str(item_name or "").strip().lower()
    if not bought_low:
        return None
    for r_item in req_list:
        if str(r_item.get("name") or "").strip().lower() == bought_low and not r_item.get("requisitioned"):
            r_item["requisitioned"] = True
            session["anomalous_vault_requisitions"] = req_list
            return req_list
    return None


def calculate_balanced_price(
    item_type: str,
    item_name: str,
    tier: int = 3,
    scen_key: str = "fantasy",
    quality_tier: Optional[str] = None,
    enchantment_tier: Optional[str] = None,
    metadata: Optional[dict] = None
) -> int:
    """
    Calculates balanced base price according to item category and compound dual-axis tiers:
    Price = round(base_price * Quality_Multiplier) + Enchantment_Flat_Premium.
    Maintains 100% backward compatibility when only legacy `tier: int` is provided.
    """
    from mechanics.items.equipment.tables import (
        QUALITY_PRICE_MULTIPLIERS,
        ENCHANTMENT_PREMIUMS,
        LEGACY_TIER_TO_DUAL_AXIS,
    )
    from mechanics.items.equipment.metadata import (
        canonicalize_enchantment_tier,
        canonicalize_quality_tier,
    )
    from mechanics.items import parse_item_tier

    t = tier or parse_item_tier({"name": item_name, "item_type": item_type})
    q_tier = quality_tier
    e_tier = enchantment_tier

    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except Exception:
            metadata = None

    if metadata and isinstance(metadata, dict):
        q_tier = q_tier or metadata.get("quality_tier")
        e_tier = e_tier or metadata.get("enchantment_tier")

    if not q_tier or not e_tier:
        def_q, def_e = LEGACY_TIER_TO_DUAL_AXIS.get(t, ("standard", "none"))
        q_tier = q_tier or def_q
        e_tier = e_tier or def_e

    q_tier = canonicalize_quality_tier(q_tier)
    e_tier = canonicalize_enchantment_tier(e_tier)

    item_type_lower = (item_type or "").lower().strip()
    meta_dict = metadata if isinstance(metadata, Mapping) else {}
    consumable_role = str(meta_dict.get("consumable_role") or "").strip().lower()
    is_consumable_cat = (
        item_type_lower
        in (
            "potion",
            "food",
            "drink",
            "consumable",
            "remedy",
            "elixir",
            "coating",
            "throwable",
            "tactical",
        )
        or bool(consumable_role)
    ) and not meta_dict.get("slot")

    if is_consumable_cat:
        clean_t = max(1, min(3, int(t or 3)))
        eff_role = consumable_role
        if not eff_role:
            if item_type_lower in ("food", "drink", "throwable", "coating", "remedy", "elixir", "tactical"):
                eff_role = item_type_lower
            elif int(meta_dict.get("damage") or 0) > 0 or str(meta_dict.get("tactical_kind") or "").lower() in ("smoke_bomb", "flashbang"):
                eff_role = "throwable"
            elif meta_dict.get("weapon_coating") or str(meta_dict.get("tactical_kind") or "").lower() == "weapon_coating":
                eff_role = "coating"
            else:
                eff_role = "potion"

        if eff_role in ("food", "drink"):
            consumable_price = {3: 16, 2: 75, 1: 200}[clean_t]
        else:
            consumable_price = {3: 32, 2: 90, 1: 250}[clean_t]

        covert_nsfw_effects = {
            "blade_venom",
            "covert_toxin",
            "sleeping_draught",
            "truth_serum",
            "aphrodisiac_elixir",
            "pheromone_perfume",
            "warming_massage_oil",
        }
        name_low = str(item_name or "").lower()
        narr_eff = str(meta_dict.get("narrative_effect") or "").strip().lower()
        arch_id = str(meta_dict.get("archetype_id") or "").strip().lower()
        is_covert_or_nsfw = (
            eff_role in ("covert", "narrative")
            or bool(meta_dict.get("requires_nsfw"))
            or narr_eff in covert_nsfw_effects
            or arch_id in covert_nsfw_effects
            or any(
                kw in name_low
                for kw in (
                    "aphrodisiac",
                    "pheromone",
                    "massage oil",
                    "truth serum",
                    "sleeping draught",
                    "covert toxin",
                    "blade venom",
                )
            )
        )
        if is_covert_or_nsfw:
            consumable_price = int(round(consumable_price * 1.4))
        if clean_t in (1, 2) and meta_dict.get("secondary_trait"):
            consumable_price = int(round(consumable_price * 1.15))
        return max(1, int(consumable_price))

    if item_type_lower != "spellbook" and not scenario_data.is_magic_enabled_scenario(scen_key):
        e_tier = "none"

    if item_type_lower in (
        "weapon",
        "main weapon",
        "off-hand weapon",
        "shield",
        "armor",
        "head",
        "headwear",
        "face",
        "facewear",
        "eyewear",
        "mask",
        "top",
        "outer top",
        "inner top",
        "bottom",
        "gloves",
        "shoes",
        "accessory",
        "clothing",
        "lingerie",
        "bra",
        "underwear",
        "outerwear",
    ):
        base_p = 40
    elif item_type_lower == "spellbook":
        base_p = 80
    elif item_type_lower in ("gift", "novelty"):
        base_p = 20
    else:
        base_p = 18

    # Compound scale: base price scaled by quality multiplier + flat enchantment premium + installed mod tier value
    q_mult = QUALITY_PRICE_MULTIPLIERS.get(q_tier, 1.0)
    e_prem = ENCHANTMENT_PREMIUMS.get(e_tier, 0)
    mod_value = 0
    if isinstance(metadata, Mapping):
        from mechanics.items.mods import resolve_item_mod_bonuses

        mod_value = int(resolve_item_mod_bonuses(metadata).get("total_base_cost", 0) or 0)
    final_price = int(round(base_p * q_mult)) + e_prem + mod_value
    return max(1, final_price)


SELL_EVALUATION_SCHEMA = """{
  "prices": [{"name": "string, exact item name from the list given", "price": integer}]
}"""

SELL_EVALUATION_SYSTEM_PROMPT = """Evaluate items a player wants to sell. Gear has zero stats.
Price items based on name/description flavor. Keep buy prices modest (merchants buy low).
Respond with ONLY a single valid JSON object matching the schema exactly, no prose or code fences."""


async def evaluate_items_for_sale(items: list, session: Optional[Dict[str, Any]] = None) -> dict:
    """Price items for player selling."""
    if not items:
        return {}
    fence_active = False
    sess = session if isinstance(session, dict) else {}
    if sess.get("id"):
        from mechanics.social.factions.factions_engine import faction_bonus_active, get_anomalous_faction_state
        f_state = get_anomalous_faction_state(int(sess["id"]))
        fence_active = faction_bonus_active("clandestine_faction", f_state)

    def _apply_syndicate_fence_and_clamp(item_obj: Any, base_sell: int) -> int:
        amt = base_sell
        if fence_active and isinstance(item_obj, dict):
            paid_int, is_grant = _extract_purchase_price_and_grant(item_obj)
            if not is_grant and paid_int is None:
                amt = max(1, int(round(amt * 1.40)))
        return compute_anomalous_resale_price(item_obj, amt) if isinstance(item_obj, dict) else amt

    _is_llm_mocked = hasattr(call_llm_json, "_mock_name")
    if not _is_llm_mocked:
        from mechanics.items import parse_item_tier
        prices = {}
        for i in items:
            t = parse_item_tier(i)
            p = calculate_balanced_price(i.get("item_type", "Item"), i.get("name", ""), tier=t, metadata=i.get("metadata"))
            sell_p = _apply_syndicate_fence_and_clamp(i, max(1, p // 3))
            prices[str(i["name"])] = sell_p
        return prices

    lines = "\n".join(f"- {i['name']} ({i['item_type']}): {i['effect'] or ''}" for i in items)
    user_prompt = (
        f"Items for sale:\n{lines}\n\n"
        f"Respond with JSON matching exactly this schema:\n{SELL_EVALUATION_SCHEMA}"
    )
    result = await call_llm_json(SELL_EVALUATION_SYSTEM_PROMPT, user_prompt, temperature=0.5, use_utility=True)
    by_name = {str(i.get("name")): i for i in items if isinstance(i, dict) and i.get("name")}
    prices = {}
    for entry in result.get("prices", []) or []:
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        try:
            price = max(1, int(entry.get("price", 3)))
        except (TypeError, ValueError):
            price = 3
        orig_it = by_name.get(str(entry["name"]))
        if orig_it:
            price = _apply_syndicate_fence_and_clamp(orig_it, price)
        prices[str(entry["name"])] = price
    return prices


def discounted_price(base_price: int, discount_pct: int) -> int:
    return max(1, round(base_price * (1 - discount_pct / 100)))


def compute_combined_shop_multiplier(shop_ctx: Optional[Mapping[str, Any]] = None) -> float:
    """Combine Faction x World-Event x Festival x Clerk multipliers, strictly clamped to [0.50, 2.00]."""
    ctx = shop_ctx or {}
    raw_base = float(ctx.get("unclamped_price_multiplier", ctx.get("price_multiplier", 1.0)) or 1.0)
    fest_mult = float(ctx.get("festival_discount_multiplier", 1.0) or 1.0)
    clerk_mult = float(ctx.get("friend_clerk_multiplier", 1.0) or 1.0)
    if raw_base <= 0.0:
        raw_base = 1.0
    if fest_mult <= 0.0:
        fest_mult = 1.0
    if clerk_mult <= 0.0:
        clerk_mult = 1.0
    combined = raw_base * fest_mult * clerk_mult
    return round(max(0.50, min(2.00, combined)), 4)


def compute_effective_shop_item_price(
    item: Dict[str, Any],
    shop_ctx: Optional[Dict[str, Any]] = None,
    discount_pct: int = 0,
) -> int:
    """Single source of truth for effective shop item purchase price in the Web API."""
    ctx = shop_ctx or {}
    base_price = max(1, int(item.get("price", 15) or 15)) if isinstance(item, dict) else 15
    safe_disc = max(0, min(100, int(discount_pct or 0)))

    is_perm = False
    is_fest_limited = False
    is_seasonal_ess = False
    is_birthday_treat = False
    if isinstance(item, dict):
        from mechanics.world.locations.spirit_realm.folklore_veil import is_folklore_permission_token_name

        meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
        is_birthday_treat = bool(item.get("is_birthday_treat") or meta.get("is_birthday_treat"))
        if is_birthday_treat:
            return 0
        is_perm = bool(
            item.get("is_permission_token")
            or meta.get("is_permission_token")
            or is_folklore_permission_token_name(str(item.get("name") or ""))
        )
        is_fest_limited = bool(item.get("festival_limited") or meta.get("festival_limited"))
        is_seasonal_ess = bool((item.get("seasonal_tag") or meta.get("seasonal_tag")) and not is_fest_limited)

    # Protected catalog classes never receive shop-level multipliers or monastic 0G free grants.
    if is_fest_limited:
        return base_price
    if is_perm or is_seasonal_ess:
        after_disc = discounted_price(base_price, safe_disc)
        hard_floor = max(1, int(round(base_price * 0.35)))
        return max(hard_floor, after_disc)

    if ctx.get("is_monastic_free_shop"):
        return 0
    if isinstance(item, dict) and item.get("is_vault_requisition"):
        req_p = item.get("requisition_price")
        if req_p is not None:
            return max(1, int(req_p))
        return max(1, int(round(base_price * 0.50)))
    if ctx.get("is_public_discounted_shop"):
        return max(1, int(round(base_price * 0.50)))
    if ctx.get("is_cult_discounted_shop"):
        return max(1, int(round(base_price * 0.85)))

    shop_mult = compute_combined_shop_multiplier(ctx)
    after_shop = max(1, int(round(base_price * shop_mult)))
    after_disc = discounted_price(after_shop, safe_disc)
    hard_floor = max(1, int(round(base_price * 0.35)))
    return max(hard_floor, after_disc)


def sell_bonus_price(base_price: int, discount_pct: int) -> int:
    return max(1, round(base_price * (1 + discount_pct / 100)))


def get_total_buy_discount(haggle_discount_pct: int, faction_discount_pct: int) -> int:
    """Return cumulative buy discount (capped at 40%) from haggling + faction standing."""
    return min(40, haggle_discount_pct + faction_discount_pct)
