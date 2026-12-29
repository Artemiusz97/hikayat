"""Merchant and faction quartermaster shop generation and anomalous overlay pipelines.

Belongs here: biased procedural/LLM stock generation, anomalous/folklore overlays, and quartermaster shop assembly. Does not belong here: catalogue persistence or resale payout evaluation.
"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional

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

__all__ = [
    "FACTION_QUARTERMASTER_SCHEMA",
    "FACTION_QUARTERMASTER_SYSTEM_PROMPT",
    "generate_faction_quartermaster_shop",
    "generate_merchant_shop",
    "is_legacy_v1_merchant_stock",
]
from .folklore_stock import (
    _build_folklore_catalog_shop_stock,
    _inject_folklore_permission_tokens_into_shop_stock,
)
from .pricing_factions import (
    calculate_balanced_price,
    get_anomalous_shop_faction_context,
)
from .rumors_encounters import generate_grounded_merchant_rumors

_SPELLBOOK_NAME_PREFIXES: tuple[str, ...] = (
    "spellbook:",
    "grimoire:",
    "tome:",
    "scroll:",
    "schematic:",
    "aetheric schematic:",
    "master schematic:",
    "datapad:",
    "black-ice datapad:",
    "data shard:",
    "master plan:",
    "black-ice drive:",
    "forbidden grimoire:",
    "blighted tome:",
    "foul parchment:",
)


def _is_disallowed_spellbook_stock(
    scen_key: str,
    item_type: str,
    item_name: str,
    effect: str = "",
    metadata: Any = None,
) -> bool:
    from mechanics.magic.spells import get_merchant_learnable_spells, resolve_spell_system_mode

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
    if not sid:
        return True
    if sid.startswith(("awk_", "spirit_summon_", "pact_")):
        return True
    if sid.startswith("proc_"):
        return not isinstance(meta.get("spell_data"), dict)
    eligible_ids = {str(sp.get("id") or "") for sp in get_merchant_learnable_spells(scen_key)}
    return sid not in eligible_ids


def _resolve_shop_calendar_context(
    session: Optional[dict],
    scen_key: str,
    party: list,
    *,
    store_kind: str = "merchant",
) -> Dict[str, Any]:
    """Resolve season, active visible festivals, Dusk Confluence Bazaar flag, and cache sig for shops."""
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

    from mechanics.characters.rosters.origin_mode import is_child_player_profile

    is_child_player = is_child_player_profile(sess, lead_char)

    from mechanics.world.calendar import (
        compute_festival_shop_signature,
        get_festival_discount_multiplier,
        normalize_season_length,
        parse_calendar_state,
        resolve_calendar_date,
        resolve_festivals_for_date,
    )

    cal_state = parse_calendar_state(sess.get("calendar_state") or sess.get("calendar_state_json"))
    bust_token = str(cal_state.get("shop_cache_bust_token") or "")
    fest_ids: List[str] = []
    eve_fest_ids: List[str] = []
    season = "spring"
    is_stasis = False
    f_ctx: Optional[Dict[str, Any]] = None

    if sid:
        try:
            from mechanics.system.calendar_context import resolve_session_festival_context

            f_ctx = resolve_session_festival_context(
                sid,
                session=sess,
                current_day=cur_day,
                lang=lang,
                include_birthdays=False,
                calendar_state=cal_state,
            )
            is_stasis = bool(f_ctx.get("is_temporal_stasis"))
            cdate_ctx = f_ctx.get("calendar_date") or {}
            season = str(cdate_ctx.get("season") or "spring")
            bundle = f_ctx.get("festival_bundle") or {}
            fest_ids = [
                str(ev["id"]).strip()
                for ev in (bundle.get("all_events") or ())
                if isinstance(ev, dict) and ev.get("id") and not ev.get("is_masked_omen")
            ]
            if not is_stasis:
                slen_ctx = normalize_season_length(cdate_ctx.get("season_length") or sess.get("season_length"))
                tomorrow_date = resolve_calendar_date(cur_day + 1, season_length=slen_ctx, calendar_state=cal_state)
                same_year = int(tomorrow_date.get("year") or 1) == int(cdate_ctx.get("year") or 1)
                tom_bundle = resolve_festivals_for_date(
                    tomorrow_date,
                    scen_key,
                    is_adult_ahs=bool(f_ctx.get("is_adult_ahs")),
                    discovered_omens=f_ctx.get("discovered_omens"),
                    discovered_villages=f_ctx.get("discovered_villages"),
                    spirit_realm_discovered=bool(f_ctx.get("spirit_realm_discovered")),
                    lang=lang,
                    year_plan=f_ctx.get("year_plan") if same_year else None,
                )
                active_set = set(fest_ids)
                seen_eve: set[str] = set()
                for ev in (tom_bundle.get("all_events") or ()):
                    if not isinstance(ev, dict) or ev.get("is_masked_omen"):
                        continue
                    if ev.get("kind") not in ("landmark", "occult"):
                        continue
                    eid = str(ev.get("id") or "").strip()
                    if eid and eid not in active_set and eid not in seen_eve:
                        seen_eve.add(eid)
                        eve_fest_ids.append(eid)
        except Exception:
            fest_ids = []
            eve_fest_ids = []
    if not sid:
        slen = normalize_season_length(sess.get("season_length"))
        cdate = resolve_calendar_date(cur_day, season_length=slen, calendar_state=cal_state)
        season = str(cdate.get("season") or "spring")
        f_b = resolve_festivals_for_date(cdate, scen_key)
        fest_ids = [
            str(ev["id"]).strip()
            for ev in (f_b.get("all_events") or ())
            if isinstance(ev, dict) and ev.get("id") and not ev.get("is_masked_omen")
        ]
        active_set = set(fest_ids)
        if isinstance(sess.get("eve_festival_ids"), list):
            seen_eve = set()
            for raw_eid in sess["eve_festival_ids"]:
                eid = str(raw_eid or "").strip()
                if eid and eid not in active_set and eid not in seen_eve:
                    seen_eve.add(eid)
                    eve_fest_ids.append(eid)
        elif not (isinstance(sess.get("active_festivals"), list) and sess.get("active_festivals")):
            tomorrow_date = resolve_calendar_date(cur_day + 1, season_length=slen, calendar_state=cal_state)
            tom_bundle = resolve_festivals_for_date(tomorrow_date, scen_key)
            seen_eve = set()
            for ev in (tom_bundle.get("all_events") or ()):
                if not isinstance(ev, dict) or ev.get("is_masked_omen"):
                    continue
                if ev.get("kind") not in ("landmark", "occult"):
                    continue
                eid = str(ev.get("id") or "").strip()
                if eid and eid not in active_set and eid not in seen_eve:
                    seen_eve.add(eid)
                    eve_fest_ids.append(eid)

    if isinstance(sess.get("active_festivals"), list) and not fest_ids:
        fest_ids = [
            str(ev.get("id") if isinstance(ev, dict) else ev).strip()
            for ev in sess["active_festivals"]
            if (ev.get("id") if isinstance(ev, dict) else ev)
        ]
        if eve_fest_ids:
            active_set = set(fest_ids)
            eve_fest_ids = [eid for eid in eve_fest_ids if eid not in active_set]

    clean_store = str(store_kind or "merchant").strip().lower() or "merchant"
    is_nsfw = False if (clean_store == "school_mart" or is_child_player) else bool(scenario_data.is_nsfw_scenario(scen_key))
    is_furry = bool(scenario_data.has_tag(scen_key, "furry"))
    eff_combat = False if clean_store == "school_mart" else bool(scenario_data.is_combat_enabled(scen_key))
    include_bazaar = bool("anomalous_dusk_confluence_bazaar" in fest_ids and not is_stasis and clean_store == "merchant")
    base_sig = compute_festival_shop_signature(
        season=season,
        day=cur_day,
        active_festival_ids=fest_ids,
        eve_festival_ids=eve_fest_ids,
        scenario_key=scen_key,
        is_nsfw=is_nsfw,
        is_furry=is_furry,
        store_kind=clean_store,
        is_combat_enabled=eff_combat,
        include_spirit_bazaar=include_bazaar,
        party_level=p_lvl,
        lang=lang,
        is_child_player=is_child_player,
    )
    full_sig = f"{base_sig}|bust:{bust_token}" if bust_token else base_sig
    fest_disc_mult = get_festival_discount_multiplier(fest_ids, is_stasis=is_stasis)
    return {
        "season": season,
        "day": cur_day,
        "minute": cur_min,
        "lang": lang,
        "party_level": p_lvl,
        "active_festival_ids": fest_ids,
        "eve_festival_ids": eve_fest_ids,
        "is_stasis": is_stasis,
        "is_nsfw": is_nsfw,
        "is_child_player": is_child_player,
        "is_furry": is_furry,
        "include_spirit_bazaar": include_bazaar,
        "shop_cache_bust_token": bust_token,
        "festival_shop_sig": full_sig,
        "festival_discount_multiplier": fest_disc_mult,
    }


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
    """Generates equipment with level-paced tiers, optional faction element (+25% bias), and Faraday/stealth bias."""
    from mechanics.items import generate_random_equipment
    from mechanics.items.anomalous_gear import apply_anomalous_incursions_gear_rules
    from mechanics.items.envelope import serialize_item
    from mechanics.items.equipment.metadata import (
        canonicalize_enchantment_tier,
        canonicalize_quality_tier,
        roll_enchantment_tier,
        roll_quality_tier,
    )
    from mechanics.items.equipment.slots import normalize_slot_alias
    from mechanics.items.equipment.tables import LEGACY_TIER_TO_DUAL_AXIS, derive_legacy_tier

    eff_level = max(1, int(party_level or 1))
    if priv_bonus and eff_level < 4:
        eff_level = 4
    if tier in (1, 2, 3) and (not quality_tier or not enchantment_tier):
        def_q, def_e = LEGACY_TIER_TO_DUAL_AXIS.get(tier, ("standard", "none"))
        q_tier = canonicalize_quality_tier(quality_tier or def_q)
        e_tier = canonicalize_enchantment_tier(enchantment_tier or def_e)
    else:
        q_tier = canonicalize_quality_tier(quality_tier) if quality_tier else roll_quality_tier(level=eff_level)
        e_tier = (
            canonicalize_enchantment_tier(enchantment_tier)
            if enchantment_tier
            else roll_enchantment_tier(level=eff_level, scenario=scen_key)
        )
    eff_tier = derive_legacy_tier(q_tier, e_tier)

    norm_slot = normalize_slot_alias(slot) or slot
    if norm_slot == "Face":
        eq = generate_random_equipment(
            scenario=scen_key,
            slot="Face",
            tier=None,
            private_agency_bonus=priv_bonus,
            quality_tier=q_tier,
            enchantment_tier=e_tier,
            level=eff_level,
        )
    elif norm_slot in ("Main Weapon", "Off-Hand Weapon"):
        eq = generate_random_equipment(
            scenario=scen_key,
            slot="Weapon",
            tier=None,
            private_agency_bonus=priv_bonus,
            quality_tier=q_tier,
            enchantment_tier=e_tier,
            level=eff_level,
        )
        if norm_slot == "Off-Hand Weapon" and isinstance(eq, dict):
            for _ in range(8):
                handed = str((eq.get("metadata") or {}).get("handedness") or "").upper()
                mass = str((eq.get("metadata") or {}).get("mass") or "").lower()
                if handed == "1H" or (handed == "VERSATILE" and mass == "light"):
                    break
                candidate = generate_random_equipment(
                    scenario=scen_key,
                    slot="Weapon",
                    tier=None,
                    private_agency_bonus=priv_bonus,
                    quality_tier=q_tier,
                    enchantment_tier=e_tier,
                    level=eff_level,
                )
                if isinstance(candidate, dict):
                    eq = candidate
            handed = str((eq.get("metadata") or {}).get("handedness") or "").upper()
            mass = str((eq.get("metadata") or {}).get("mass") or "").lower()
            if not (handed == "1H" or (handed == "VERSATILE" and mass == "light")):
                norm_slot = "Main Weapon"
        if isinstance(eq, dict):
            eq["slot"] = norm_slot
            if isinstance(eq.get("metadata"), dict):
                eq["metadata"]["slot"] = norm_slot
                eq["effect"] = serialize_item(eq["metadata"])
    else:
        eq = generate_random_equipment(
            scenario=scen_key,
            slot=norm_slot,
            tier=None,
            private_agency_bonus=priv_bonus,
            quality_tier=q_tier,
            enchantment_tier=e_tier,
            level=eff_level,
        )
    if not isinstance(eq, dict):
        return None
    ctx = shop_ctx or {}
    if scenario_data.is_anomalous_incursions_scenario(scen_key):
        el_bias = tuple(ctx.get("faction_element_bias") or ())
        if el_bias and e_tier != "none" and random.random() < 0.25:
            apply_anomalous_incursions_gear_rules(
                eq,
                scenario=scen_key,
                slot=norm_slot,
                tier=eff_tier,
                private_agency_bonus=priv_bonus,
                force_anomalous=True,
                element=random.choice(el_bias),
            )
            if isinstance(eq.get("metadata"), dict) and norm_slot in ("Main Weapon", "Off-Hand Weapon", "Face"):
                eq["slot"] = norm_slot
                eq["metadata"]["slot"] = norm_slot
                eq["effect"] = serialize_item(eq["metadata"])
        trait_bias = tuple(ctx.get("faction_trait_bias") or ())
        if ("faraday" in trait_bias or "stealth" in trait_bias) and norm_slot in ("Armor", "Outer Top", "Inner Top", "Top", "Shield", "Accessory 1", "Face") and random.random() < 0.25:
            meta = eq.get("metadata")
            if isinstance(meta, dict):
                s_mods = meta.setdefault("stat_modifiers", {})
                if isinstance(s_mods, dict):
                    s_mods["electric_res"] = max(int(s_mods.get("electric_res") or 0), 15)
                    s_mods["stealth"] = max(int(s_mods.get("stealth") or 0), 1)
                passives = meta.setdefault("anomalous_passives", [])
                if isinstance(passives, list):
                    passives.append({
                        "category": "combat_buff",
                        "buff_name": "Faraday Counter-Surveillance Weave",
                        "stat_target": "EVA",
                        "bonus_val": 8,
                        "tier": int(meta.get("tier") or eff_tier or 2),
                        "label": "Faraday Counter-Surveillance Weave (+8% EVA / +15% Electric Res)",
                    })
                eq["effect"] = serialize_item(meta)
    eq["price"] = calculate_balanced_price(
        eq.get("item_type", "Item"),
        eq.get("name", ""),
        tier=eq.get("tier", eff_tier),
        scen_key=scen_key,
        metadata=eq.get("metadata"),
    )
    eq["quantity"] = 1
    return eq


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
    """
    Shared Layer 2 overlay pipeline for Anomalous Incursions shops & faction quartermasters:
    enriches un-enriched equipment (with Cult aether/bio & Syndicate electric/physical bias),
    injects folklore ward pools, handles Monastic daily caps, and surfaces Public Agency Vault requisitions.
    """
    from mechanics.items.equipment import enrich_equipment_item
    from mechanics.items.anomalous_gear import apply_anomalous_incursions_gear_rules

    shop_arch = str(shop_ctx.get("shop_faction_archetype") or "")
    player_arch = str(shop_ctx.get("player_faction_archetype") or session.get("joined_faction", "freelancer") if isinstance(session, dict) else (shop_ctx.get("player_faction_archetype") or "freelancer"))
    priv_bonus = bool(shop_ctx.get("private_agency_bonus", False))
    el_bias = tuple(shop_ctx.get("faction_element_bias") or ())

    from mechanics.items.equipment.slots import normalize_slot_alias

    equip_types = {
        "weapon",
        "main weapon",
        "off-hand weapon",
        "armor",
        "shield",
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
    }
    for item in stock:
        itype = str(item.get("item_type", "")).lower()
        if not item.get("effect"):
            if itype in equip_types or any(
                k in item.get("name", "").lower()
                for k in ("sword", "axe", "bow", "dagger", "shield", "armor", "helm", "glove", "boot", "ring", "amulet", "robe", "tunic", "pistol", "rifle", "shotgun", "katana", "baton")
            ):
                enrich_equipment_item(item, scenario=scen_key)
                if scenario_data.is_anomalous_incursions_scenario(scen_key):
                    chosen_el = random.choice(el_bias) if (el_bias and random.random() < 0.25) else None
                    resolved_slot = normalize_slot_alias(item.get("slot"), item=item) or str(item.get("slot") or "Main Weapon")
                    apply_anomalous_incursions_gear_rules(
                        item,
                        scenario=scen_key,
                        slot=resolved_slot,
                        tier=item.get("tier", 2 if is_quartermaster else 3),
                        private_agency_bonus=priv_bonus,
                        element=chosen_el,
                    )

    if scenario_data.is_anomalous_incursions_scenario(scen_key):
        from mechanics.world.folklore.folklore_mechanics import build_folklore_shop_stock_items

        loc_low = str((session or {}).get("current_location") or "").lower()
        node_low = str((session or {}).get("current_node_id") or "").lower()
        m_name_low = str(merchant_name or "").lower()
        loc_probe = f"{loc_low} {node_low}".strip()
        if shop_arch in ("monastic_order", "cult_faction") or (
            not is_quartermaster and (
                merchant_type == "magic_merchant"
                or any(k in loc_probe or k in m_name_low for k in ("shrine", "torii", "temple", "talisman", "cinnabar"))
            )
        ):
            folklore_pool = "shrine"
        elif shop_arch in ("public_agency", "private_agency_1", "private_agency_2", "clandestine_faction") or (
            not is_quartermaster and merchant_type in ("quartermaster", "armory_merchant", "weapon_merchant")
        ):
            folklore_pool = "quartermaster"
        elif (
            not is_quartermaster
            and (
                merchant_type in (
                    "convenience_merchant",
                    "food_merchant",
                    "night_market_merchant",
                    "general_merchant",
                    "potion_merchant",
                    "gift_merchant",
                    "alchemist",
                )
                or any(k in loc_probe or k in m_name_low for k in ("black_market", "black market", "drifter_bazaar", "forgotten_metro", "peddler", "tinker"))
                or is_phone_shop
            )
        ):
            folklore_pool = "urban_market"
        else:
            folklore_pool = None

        if folklore_pool:
            from mechanics.items.consumables.metadata import (
                normalize_consumable_metadata,
                parse_consumable_metadata,
                serialize_consumable_metadata,
            )

            f_items = build_folklore_shop_stock_items(folklore_pool)
            existing_stock_names = {str(s.get("name", "")).lower() for s in stock if isinstance(s, dict)}
            formatted_f_items = []
            for f_spec in f_items:
                if f_spec["name"].lower() in existing_stock_names:
                    continue
                f_entry: Dict[str, Any] = {
                    "name": f_spec["name"],
                    "type": "Consumable",
                    "item_type": "Consumable",
                    "description": f_spec["desc"],
                    "desc": f_spec["desc"],
                    "price": int(f_spec["price"]),
                    "quantity": 1 if (is_quartermaster and shop_arch == "monastic_order") else 3,
                    "tier": 3,
                    "effect": f_spec["effect"],
                    "appeasement_tags": list(f_spec.get("appeasement_tags") or []),
                }
                raw_f_meta = parse_consumable_metadata(f_entry) or {}
                norm_f_meta = normalize_consumable_metadata(raw_f_meta, f_entry)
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
        _inject_folklore_permission_tokens_into_shop_stock(
            stock,
            session=session if isinstance(session, dict) else None,
            merchant_type=merchant_type,
            is_phone_shop=is_phone_shop,
            party=party,
        )

    if shop_arch == "monastic_order" and (is_quartermaster or player_arch == "monastic_order"):
        perm_tokens = [
            s_it for s_it in stock
            if isinstance(s_it, dict) and (s_it.get("metadata") or {}).get("is_permission_token")
        ]
        non_perm = [
            s_it for s_it in stock
            if not (isinstance(s_it, dict) and (s_it.get("metadata") or {}).get("is_permission_token"))
        ]
        if perm_tokens and not is_quartermaster:
            stock = non_perm[:2] + [perm_tokens[0]]
        else:
            stock = stock[:3]
        for s_it in stock:
            s_it["quantity"] = 1

    if shop_arch == "public_agency" and player_arch == "public_agency" and isinstance(session, dict):
        req_items = list(session.get("anomalous_vault_requisitions") or [])
        if not req_items and session.get("id"):
            try:
                sess_db = db.get_session(int(session["id"])) or {}
                req_items = list(sess_db.get("anomalous_vault_requisitions") or [])
            except Exception:
                req_items = []
        existing_names = {str(s.get("name", "")).lower() for s in stock if isinstance(s, dict)}
        for req_it in req_items:
            if not isinstance(req_it, dict) or req_it.get("requisitioned"):
                continue
            if req_it.get("name") and str(req_it["name"]).lower() not in existing_names:
                req_copy = dict(req_it)
                base_p = int(req_copy.get("price") or calculate_balanced_price(
                    req_copy.get("item_type", "Weapon"),
                    req_copy["name"],
                    tier=int(req_copy.get("tier", 2) or 2),
                    scen_key=scen_key,
                    metadata=req_copy.get("metadata"),
                ))
                req_copy["price"] = base_p
                req_copy["requisition_price"] = max(1, int(round(base_p * 0.50)))
                req_copy["quantity"] = 1
                req_copy["is_vault_requisition"] = True
                stock.insert(0, req_copy)
                existing_names.add(str(req_copy["name"]).lower())

    return stock


def _resolve_active_hs_shop_clerk(
    session: Dict[str, Any],
    scen_key: str,
    party: list,
    merchant_type: str,
    lead_uid: Any,
) -> Optional[Dict[str, Any]]:
    """Resolve the active HS shop clerk inside a single read UoW, honoring student overlays and inactive status."""
    from db.social.roster_adapters import slugify_npc_id
    from mechanics.characters.rosters.employment_policy import (
        collect_excluded_special_agent_keys,
        is_special_agent_npc,
    )
    from mechanics.characters.rosters.town_roster import (
        get_active_shop_clerk_for_location,
        is_student_on_part_time_shift,
        remap_town_node_for_scenario,
    )
    from mechanics.world.presence.anchor_schedule import _is_inactive_staff, is_npc_on_active_shift
    from mechanics.world.venues.slot_resolver import resolve_node_slot_blueprint

    sid = int(session["id"])
    with db.ReadUnitOfWork():
        excl_ids, excl_names = collect_excluded_special_agent_keys(sid, session)
        clerk = get_active_shop_clerk_for_location(
            session_id=sid,
            location_str=str(session.get("current_location") or ""),
            merchant_type=merchant_type,
            user_id=lead_uid,
        )
        wr_rows = db.get_world_roster(sid, include_legacy_rosters=False) or []
        curr_day, curr_min, _ = db.get_session_time(sid)
        safe_day = int(curr_day or 1)
        safe_min = int(curr_min if curr_min is not None else 480)
        curr_nid = str(session.get("current_node_id") or "").strip()
        if not curr_nid and session.get("current_location"):
            curr_nid = str(
                db.resolve_node_id_from_location(sid, str(session.get("current_location") or ""), prefer_facility=True)
                or ""
            ).strip()
        slot_archs_by_key: Dict[str, set[str]] = {}
        if curr_nid:
            node_obj = db.get_world_node(sid, curr_nid)
            ancs = list(db.get_node_ancestors(sid, curr_nid) or []) if isinstance(node_obj, dict) else []
            p_node_obj = dict(ancs[0]) if ancs and isinstance(ancs[0], dict) else None
            fac_node_obj = next(
                (dict(a) for a in ancs if isinstance(a, dict) and str(a.get("node_type") or "").upper() == "FACILITY"),
                None,
            )
            z_node_obj = next(
                (dict(a) for a in ancs if isinstance(a, dict) and str(a.get("node_type") or "").upper() == "ZONE"),
                None,
            )
            r_node_obj = next(
                (dict(a) for a in ancs if isinstance(a, dict) and str(a.get("node_type") or "").upper() == "REALM"),
                None,
            )
            bp_slots = (
                (
                    resolve_node_slot_blueprint(
                        node_obj,
                        scen_key=scen_key,
                        zone_node=z_node_obj,
                        realm_node=r_node_obj,
                        facility_node=fac_node_obj,
                        parent_node=p_node_obj,
                    ).get("staff_slots")
                    or ()
                )
                if isinstance(node_obj, dict)
                else ()
            )
            for sl in bp_slots:
                if not isinstance(sl, dict):
                    continue
                sk = str(sl.get("slot_key") or "").strip()
                if sk:
                    slot_archs_by_key[sk] = {
                        str(a).strip() for a in (sl.get("merchant_archetypes") or ()) if str(a or "").strip()
                    }
            for wr_a in wr_rows:
                wr_a_bi = wr_a.get("basic_info") if isinstance(wr_a.get("basic_info"), dict) else {}
                vsk = str(wr_a_bi.get("venue_slot_key") or "").strip()
                if vsk.startswith(f"{curr_nid}:"):
                    sk_row = vsk.split(":", 1)[1].strip()
                    if sk_row and wr_a_bi.get("merchant_archetypes"):
                        slot_archs_by_key[sk_row] = {
                            str(a).strip() for a in (wr_a_bi.get("merchant_archetypes") or ()) if str(a or "").strip()
                        }

        m_type_clean = str(merchant_type or "").strip()
        if clerk and clerk.get("is_student_part_timer"):
            clerk_nm_low = str(clerk.get("name") or "").strip().lower()
            clerk_slug = slugify_npc_id(clerk_nm_low)
            clerk_wr = next(
                (r for r in wr_rows if str(r.get("name") or "").strip().lower() == clerk_nm_low),
                None,
            )
            clerk_wr_bi = clerk_wr.get("basic_info") if (isinstance(clerk_wr, dict) and isinstance(clerk_wr.get("basic_info"), dict)) else {}
            clerk_skey = str(clerk_wr_bi.get("part_time_slot_key") or "").strip()
            clerk_archs = slot_archs_by_key.get(clerk_skey) or set()
            if (
                clerk_nm_low in excl_names
                or clerk_slug in excl_ids
                or (isinstance(clerk_wr, dict) and (_is_inactive_staff(clerk_wr) or is_special_agent_npc(clerk_wr)))
                or (m_type_clean and clerk_archs and m_type_clean not in clerk_archs)
            ):
                clerk = None

        if curr_nid:
            lead_cid = 0
            if party and isinstance(party[0], (tuple, list)) and isinstance(party[0][0], dict):
                lead_cid = int(party[0][0].get("id") or 0)
            elif lead_uid:
                lead_ch = db.get_character(lead_uid, session_id=sid)
                lead_cid = int((lead_ch or {}).get("id") or 0)

            for wr_cand in wr_rows:
                if str(wr_cand.get("origin") or "").strip().lower() != "campus_seed":
                    continue
                if _is_inactive_staff(wr_cand) or is_special_agent_npc(wr_cand):
                    continue
                cand_id = str(wr_cand.get("npc_id") or "").strip().lower()
                cand_slug = slugify_npc_id(cand_id or wr_cand.get("name"))
                cand_nm = str(wr_cand.get("name") or "").strip().lower()
                if cand_id in excl_ids or cand_slug in excl_ids or slugify_npc_id(cand_nm) in excl_ids or cand_nm in excl_names:
                    continue
                wr_bi = wr_cand.get("basic_info") if isinstance(wr_cand.get("basic_info"), dict) else {}
                ov_nid = str(wr_bi.get("part_time_node_id") or "").strip()
                ov_skey = str(wr_bi.get("part_time_slot_key") or "").strip()
                if not (ov_nid and ov_skey):
                    continue
                if remap_town_node_for_scenario(ov_nid, scen_key) != curr_nid:
                    continue
                ov_archs = slot_archs_by_key.get(ov_skey) or set()
                if m_type_clean and ov_archs and m_type_clean not in ov_archs:
                    continue
                ov_pt = is_student_on_part_time_shift(
                    wr_cand,
                    safe_day,
                    safe_min,
                    session_id=sid,
                )
                if not ov_pt:
                    continue
                ov_contact = db.get_contact(sid, wr_cand["npc_id"], character_id=lead_cid)
                if not ov_contact:
                    ov_contact = db.get_contact(sid, wr_cand["name"], character_id=lead_cid)
                rel_score = ov_contact.get("relationship_score") if isinstance(ov_contact, dict) else None
                ov_aff = int(rel_score) if rel_score is not None else int(wr_cand.get("affinity_score") or 0)
                ov_disc = ov_aff >= 40
                ov_grade = str(wr_bi.get("grade") or wr_cand.get("grade") or "Student").strip()
                clerk = {
                    "name": wr_cand["name"],
                    "role": ov_pt["job_title"],
                    "description": f"{wr_cand['name']} ({ov_grade} classmate working as {ov_pt['job_title']}). {ov_pt['shift_activity']}.",
                    "is_student_part_timer": True,
                    "affinity": ov_aff,
                    "price_multiplier": 0.90 if ov_disc else 1.0,
                    "pricing_badge": "10% Classmate Hookup" if ov_disc else None,
                }
                break

            if clerk is None:
                m_type_clean = str(merchant_type or "").strip()
                for wr_adult in wr_rows:
                    if str(wr_adult.get("origin") or "").strip().lower() not in ("venue_seed", "replacement_hire", "district_merchant"):
                        continue
                    if _is_inactive_staff(wr_adult):
                        continue
                    adult_wp = remap_town_node_for_scenario(str(wr_adult.get("workplace_node_id") or ""), scen_key)
                    if adult_wp != curr_nid:
                        continue
                    adult_bi = wr_adult.get("basic_info") if isinstance(wr_adult.get("basic_info"), dict) else {}
                    adult_archs = {str(a).strip() for a in (adult_bi.get("merchant_archetypes") or ()) if str(a or "").strip()}
                    if m_type_clean and adult_archs and m_type_clean not in adult_archs:
                        continue
                    on_sh, _ = is_npc_on_active_shift(
                        wr_adult,
                        current_minute=safe_min,
                        current_day=safe_day,
                        scen_key=scen_key,
                        session_id=sid,
                    )
                    if on_sh:
                        clerk = {
                            "name": wr_adult["name"],
                            "role": str(wr_adult.get("role") or "Shop Clerk"),
                            "description": f"{wr_adult['name']} ({wr_adult.get('role') or 'Shop Clerk'})",
                            "is_student_part_timer": False,
                            "affinity": int(wr_adult.get("affinity_score") or 0),
                            "price_multiplier": 1.0,
                            "pricing_badge": None,
                        }
                        break
        return clerk


_CAMPUS_LOCATION_MARKERS: tuple[str, ...] = (
    "campus",
    "academy",
    "high school",
    "school store",
    "school grounds",
    "cafeteria",
    "canteen",
    "homeroom",
    "student union",
    "co-op",
)


def _is_campus_shop_location(location: str) -> bool:
    loc_low = str(location or "").strip().lower()
    if not loc_low or "off-campus" in loc_low:
        return False
    return any(tok in loc_low for tok in _CAMPUS_LOCATION_MARKERS)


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
) -> list[dict[str, Any]]:
    """Build specialized Schema v2 consumable stock driven by `VENUE_MENU_PROFILES` and safety gates."""
    from mechanics.items.consumables.catalog import VENUE_MENU_PROFILES
    from mechanics.items.consumables.metadata import parse_consumable_metadata
    from mechanics.items.consumables.synthesizer import synthesize_consumable
    from mechanics.system.elements import resolve_canonical_element

    profile = VENUE_MENU_PROFILES.get(merchant_type)
    if not profile:
        return []

    from mechanics.magic.spells import resolve_spell_system_mode

    tags_set = {str(t).strip().lower() for t in scenario_data.get_scenario_tags(scen_key)}
    is_pure_slice_of_life = "slice_of_life" in tags_set and not (
        tags_set & {"fantasy", "isekai", "urban_fantasy", "cyberpunk", "space", "steampunk", "post_apocalypse", "horror"}
    )
    non_combat = scenario_data.is_non_combat_scenario(scen_key) or not scenario_data.is_combat_enabled(scen_key)
    non_combat_non_magic = (non_combat or is_pure_slice_of_life) and resolve_spell_system_mode(scen_key) == "none"
    is_school = scenario_data.is_school_scenario(scen_key)
    on_campus = _is_campus_shop_location(location)
    allow_alcohol = bool(profile.get("allow_alcohol", False)) and not is_child_player
    if profile.get("campus_alcohol_blocked") and on_campus:
        allow_alcohol = False

    if profile.get("requires_nsfw") and (not is_nsfw or is_child_player):
        return []

    def _synth(arch_id: str, *, tier: int = 3, element: str | None = None, taste_tags: list[str] | None = None) -> dict[str, Any]:
        it = synthesize_consumable(
            arch_id,
            tier=tier,
            genre=scen_key,
            element=element,
            taste_tags=taste_tags,
            is_nsfw=bool(is_nsfw and not is_child_player),
            is_child=bool(is_child_player),
        )
        meta = parse_consumable_metadata(it)
        if meta:
            it["metadata"] = meta
        return it

    items: list[dict[str, Any]] = []
    if merchant_type == "potion_merchant":
        if non_combat_non_magic:
            items.extend([
                _synth("caffeine_brew", tier=2 if priv_bonus else 3),
                _synth("herbal_tea", tier=2),
                _synth("warm_comfort", tier=3),
                _synth("chilled_refresh", tier=3),
                _synth("sweet_comfort", tier=2 if priv_bonus else 3),
            ])
        else:
            hi_tier = 1 if (priv_bonus or party_level >= 10) else 2
            items.append(_synth("burst_heal", tier=2 if priv_bonus else 3))
            items.append(_synth("burst_mana", tier=hi_tier))
            items.append(_synth(random.choice(("targeted_antidote", "coagulant_salve", "panacea_elixir")), tier=2 if priv_bonus else 3))
            elixir_pick = random.sample(
                ("fury_elixir", "arcane_surge_elixir", "ironhide_elixir", "reflex_stim", "precision_tonic", "aegis_barrier_phial", "regeneration_salve", "lucidity_stabilizer", "shadow_veil_draught"),
                k=2,
            )
            items.append(_synth(elixir_pick[0], tier=2))
            items.append(_synth(elixir_pick[1], tier=hi_tier if random.random() < 0.45 else 3))
            if not non_combat:
                items.append(_synth(random.choice(("elemental_ward_tonic", "weapon_coating")), tier=2))
                throwable_pick = random.choice(("incendiary_bomb", "cryo_flask", "caustic_acid_flask", "arc_emp_grenade", "consecrated_salt_bomb", "concussion_charge", "smoke_bomb", "flashbang"))
                items.append(_synth(throwable_pick, tier=3))
                if any(tok in str(scen_key or "").lower() for tok in ("dark", "anomalous", "cyberpunk", "post_apoc", "fantasy")):
                    items.append(_synth("blade_venom", tier=3))
                    if not is_child_player and not is_school:
                        items.append(_synth("sleeping_draught", tier=3))
    elif merchant_type == "general_merchant":
        if non_combat_non_magic:
            items.extend([
                _synth("herbal_tea", tier=3),
                _synth("trail_ration", tier=3),
                _synth(random.choice(("chilled_refresh", "caffeine_brew")), tier=3),
                _synth("warm_comfort", tier=3),
            ])
        else:
            items.extend([
                _synth("burst_heal", tier=3),
                _synth("trail_ration", tier=3),
                _synth(random.choice(("chilled_refresh", "caffeine_brew")), tier=3),
            ])
            if not non_combat:
                items.append(_synth("smoke_bomb", tier=3))
    elif merchant_type == "cafe_merchant":
        items.extend([
            _synth("caffeine_brew", tier=3),
            _synth("herbal_tea", tier=2),
            _synth("chilled_refresh", tier=3),
            _synth("warm_comfort", tier=3),
            _synth("sweet_comfort", tier=3, taste_tags=["sweet", "bakery"]),
        ])
    elif merchant_type in ("restaurant_merchant", "food_merchant"):
        items.extend([
            _synth("hearty_meal", tier=3, taste_tags=["savory", "comfort"]),
            _synth("spiced_dish", tier=2, taste_tags=["spicy", "savory"]),
            _synth("fresh_delicate", tier=2),
            _synth("gourmet_feast", tier=1 if (party_level >= 5 or random.random() < 0.35) else 2),
            _synth("herbal_tea" if merchant_type == "restaurant_merchant" else "warm_comfort", tier=3),
        ])
    elif merchant_type == "tavern_merchant":
        items.extend([
            _synth("hearty_meal", tier=3, taste_tags=["savory", "comfort"]),
            _synth("spiced_dish", tier=2),
            _synth("warm_comfort", tier=3),
        ])
        if allow_alcohol:
            items.append(_synth("alcohol_spirit", tier=3))
            if party_level >= 4 or random.random() < 0.45:
                items.append(_synth("alcohol_spirit", tier=2))
    elif merchant_type == "nightclub_merchant":
        if allow_alcohol:
            items.append(_synth("alcohol_spirit", tier=2))
            items.append(_synth("alcohol_spirit", tier=1))
        items.extend([
            _synth("chilled_refresh", tier=2),
            _synth("sweet_comfort", tier=2),
            _synth("fresh_delicate", tier=2),
        ])
    elif merchant_type == "convenience_merchant":
        items.extend([
            _synth("caffeine_brew", tier=3),
            _synth("chilled_refresh", tier=3),
            _synth("sweet_comfort", tier=3),
            _synth("spiced_dish", tier=3),
            _synth("hearty_meal", tier=3, taste_tags=["savory"]),
        ])
        if allow_alcohol:
            items.append(_synth("alcohol_spirit", tier=3))
    elif merchant_type == "night_market_merchant":
        items.extend([
            _synth("spiced_dish", tier=3),
            _synth("sweet_comfort", tier=2),
            _synth("hearty_meal", tier=3),
            _synth("chilled_refresh", tier=3),
        ])
        if allow_alcohol:
            items.append(_synth("alcohol_spirit", tier=3))
    elif merchant_type == "school_merchant":
        items.extend([
            _synth("sweet_comfort", tier=3, taste_tags=["sweet", "bakery"]),
            _synth("caffeine_brew", tier=3),
            _synth("chilled_refresh", tier=3),
            _synth("herbal_tea", tier=3),
        ])
        if not non_combat and not non_combat_non_magic:
            items.append(_synth("burst_heal", tier=3))
    elif merchant_type in ("student_merchant", "club_merchant"):
        items.extend([
            _synth("caffeine_brew", tier=3),
            _synth("smoke_bomb", tier=3),
        ])
        if allow_alcohol:
            items.append(_synth("alcohol_spirit", tier=3))
        if not non_combat and not is_school and not is_child_player:
            items.append(_synth("sleeping_draught", tier=3))
    elif merchant_type == "adult_store_merchant":
        items.extend([
            _synth("warming_massage_oil", tier=2),
            _synth("aphrodisiac_elixir", tier=2),
            _synth("pheromone_perfume", tier=2),
        ])
    elif merchant_type == "anomalous_quartermaster":
        bias_el: str | None = None
        for raw_el in faction_element_bias:
            canon = resolve_canonical_element(raw_el)
            if canon:
                bias_el = canon
                break
        items.extend([
            _synth("ironhide_elixir", tier=2),
            _synth("lucidity_stabilizer", tier=2),
            _synth("consecrated_salt_bomb", tier=3),
            _synth("flashbang", tier=3),
            _synth("smoke_bomb", tier=3),
            _synth("weapon_coating", tier=2, element=bias_el),
            _synth("burst_heal", tier=2),
            _synth("burst_mana", tier=2),
        ])
    return items


async def generate_merchant_shop(
    party: list,
    merchant_name: str,
    merchant_description: str,
    session: dict,
    is_phone_shop: bool = False,
    merchant_type: str = "general_merchant",
    store_mode: str | None = None,
    rare_find_bonus: float = 0.0,
) -> dict:
    """Generate shop stock and rumors via LLM or deterministic catalog for a specific merchant archetype."""
    names = ", ".join(char["name"] for char, _ in party)
    scen_key = session.get("scenario", "fantasy")
    scen_info = scenario_data.get_scenario(scen_key)

    _is_llm_mocked = hasattr(call_llm_json, "_mock_name")
    effective_store_mode = ""
    if is_phone_shop or merchant_type in ("online_merchant", "school_mart"):
        from mechanics.economy.online_store import (
            build_phone_store_catalog,
            normalize_phone_store_mode,
        )
        from mechanics.characters.rosters.origin_mode import resolve_player_age_profile

        lead_char = {}
        if party and isinstance(party[0], (tuple, list)) and len(party[0]) > 0 and isinstance(party[0][0], dict):
            lead_char = party[0][0]
        elif party and isinstance(party[0], dict):
            lead_char = party[0]

        player_profile = resolve_player_age_profile(session, lead_char)
        requested_mode = store_mode or ("school_mart" if merchant_type == "school_mart" else None)
        effective_store_mode = normalize_phone_store_mode(
            requested_mode, is_student=bool(player_profile.get("is_student"))
        )
        if not _is_llm_mocked:
            cur_day = int((session or {}).get("current_day") or (session or {}).get("in_game_day") or 1)
            p_lvl = int(lead_char.get("level", 1) or 1)
            cur_meta = scenario_data.get_scenario_currency(scen_key)
            cal_shop_ctx = _resolve_shop_calendar_context(
                session,
                scen_key,
                party,
                store_kind=effective_store_mode,
            )
            _cal_st_online = None
            _slen_online = None
            if isinstance(session, dict):
                _slen_online = session.get("season_length")
                _cal_st_online = (
                    session.get("calendar_state")
                    if isinstance(session.get("calendar_state"), dict)
                    else session.get("calendar_state_json")
                )
            return build_phone_store_catalog(
                scen_key,
                store_mode=effective_store_mode,
                day=cur_day,
                is_nsfw=cal_shop_ctx["is_nsfw"],
                player_level=p_lvl,
                currency=cur_meta.get("name", "Credits"),
                season=cal_shop_ctx["season"],
                active_festival_ids=cal_shop_ctx["active_festival_ids"],
                eve_festival_ids=cal_shop_ctx.get("eve_festival_ids") or (),
                is_furry=cal_shop_ctx["is_furry"],
                lang=cal_shop_ctx["lang"],
                shop_cache_bust_token=cal_shop_ctx["shop_cache_bust_token"],
                season_length=_slen_online,
                calendar_state=_cal_st_online,
                is_child_player=bool(cal_shop_ctx.get("is_child_player")),
            )

    archetype = MERCHANT_ARCHETYPES.get(merchant_type, MERCHANT_ARCHETYPES["general_merchant"])
    arch_title = archetype["title"]
    arch_instruction = archetype["instruction"]
    arch_intro = archetype["intro_template"]

    active_hs_clerk = None
    if not is_phone_shop and merchant_type != "online_merchant":
        from mechanics.world.locations import is_school_scenario
        if (is_school_scenario(scen_key) or scenario_data.has_school_campus_mechanics(scen_key)) and isinstance(session, dict) and session.get("id"):
            try:
                lead_uid = None
                if party and isinstance(party[0], (tuple, list)) and len(party[0]) > 1:
                    lead_uid = party[0][1]
                elif isinstance(party[0], dict) if party else False:
                    lead_uid = party[0].get("user_id")
                active_hs_clerk = await db.adb(
                    _resolve_active_hs_shop_clerk,
                    session,
                    scen_key,
                    party,
                    merchant_type,
                    lead_uid,
                )
                if active_hs_clerk and (
                    not merchant_name
                    or merchant_name.strip().lower() in ("merchant", "clerk", "shopkeeper", "vendor", arch_title.lower())
                ):
                    merchant_name = active_hs_clerk["name"]
                    merchant_description = active_hs_clerk.get("description") or merchant_description
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                active_hs_clerk = None

    if is_phone_shop or merchant_type == "online_merchant":
        from mechanics.phone import get_phone_branding
        branding = get_phone_branding(scen_key)
        shop_title = branding["shop_app_name"]
        system_prompt = (
            f"Generate catalog wares for an in-game online storefront / delivery app ({shop_title}) appropriate to the active scenario.\n"
            f"- Intro narrative: A short, welcoming 1-2 sentence app interface greeting or catalog summary (e.g. 'Welcome to {shop_title}! Select your everyday snacks, drinks, study supplies, and daily essentials for immediate delivery.').\n"
            f"- Stock: 6-10 everyday items strictly limited to packaged snacks, bottled/canned drinks, stationery, study aids, and basic daily essentials (Tier 3 and Tier 2 only; NO luxury fashion, jewelry, boutique gifts, hot restaurant meals, or adult items), quantity 1-5 each.\n"
            f"- Rumors: Return empty list [] (rumors are browsed separately via the Gossip Feed app).\n"
            f"Respond with ONLY a single valid JSON object matching the schema exactly, no prose or code fences."
        )
        user_prompt = (
            f"{scenario_data.scenario_prompt_block(scen_info, session_id=int((session or {}).get('id') or 0))}\n\n"
            f"Store App: {shop_title}\n"
            f"Party: {names}\n\n"
            f"Respond with JSON matching exactly this schema:\n{MERCHANT_SHOP_SCHEMA}"
        )
    else:
        system_prompt = (
            f"Generate stock wares and rumors for a {arch_title} appropriate to the active scenario/genre.\n"
            f"- Merchant Specialization Instruction: {arch_instruction}\n"
            f"- Stock: 4-6 items matching the specialization with vivid descriptive flavor. Prices should be placeholder integers.\n"
            f"- Rumors: Exactly 3 short rumors (hooks/gossip) relevant to the merchant's profession.\n"
            f"Respond with ONLY a single valid JSON object matching the schema exactly, no prose or code fences."
        )
        user_prompt = (
            f"{scenario_data.scenario_prompt_block(scen_info, session_id=int((session or {}).get('id') or 0))}\n\n"
            f"Merchant: {merchant_name or arch_title} -- {merchant_description or arch_intro}\n"
            f"Location: {session.get('current_location', 'unknown')}\n"
            f"Party: {names}\n\n"
            f"Respond with JSON matching exactly this schema:\n{MERCHANT_SHOP_SCHEMA}"
        )

    _is_llm_mocked = hasattr(call_llm_json, "_mock_name")
    shop_ctx = get_anomalous_shop_faction_context(session, location=session.get("current_location", ""), is_phone_shop=is_phone_shop)
    cal_shop_ctx = _resolve_shop_calendar_context(
        session if isinstance(session, dict) else None,
        scen_key,
        party,
        store_kind=effective_store_mode or "merchant",
    )
    undergarments_allowed = (
        bool(cal_shop_ctx.get("is_nsfw"))
        and not bool(cal_shop_ctx.get("is_child_player"))
        and effective_store_mode != "school_mart"
    )
    priv_bonus = bool(shop_ctx.get("private_agency_bonus", False))
    _rare_b_clamped = min(0.25, max(0.0, float(rare_find_bonus or 0.0)))
    party_level = max(1, int(cal_shop_ctx.get("party_level") or 1)) + int(round(_rare_b_clamped * 20))

    if _is_llm_mocked:
        result = await call_llm_json(system_prompt, user_prompt, temperature=0.8,
                                      is_nsfw=scenario_data.uses_nsfw_model(scen_key), use_utility=True)
        result = namegen.resolve_tokens_deep(result, scenario=scen_key)
    else:
        from mechanics.items import generate_random_equipment as _gen_eq, generate_random_clothing as _gen_clothing
        from mechanics.items.consumables import generate_procedural_potion, generate_procedural_food, generate_procedural_drink
        from mechanics.items.envelope import serialize_item as _serialize_item
        from mechanics.items.equipment.metadata import (
            roll_enchantment_tier as _roll_e_tier,
            roll_quality_tier as _roll_q_tier,
        )
        procedural_stock = []
        if is_phone_shop or merchant_type == "online_merchant":
            procedural_stock.extend([
                generate_procedural_food(tier=3, taste_tags=["savory"], genre=scen_key),
                generate_procedural_drink(tier=3, genre=scen_key),
                {
                    "name": "Spiral Study Notebook & Gel Pens",
                    "item_type": "Item",
                    "description": "Everyday campus stationery bundle delivered in a padded mailer.",
                    "price": 18,
                    "quantity": 3,
                    "tier": 3,
                },
                {
                    "name": "Pocket Flashcard & Highlighter Kit",
                    "item_type": "Item",
                    "description": "Color-coded revision tabs and study cards for exam prep.",
                    "price": 32,
                    "quantity": 2,
                    "tier": 2,
                },
            ])
            if scenario_data.is_anomalous_high_school_scenario(scen_key):
                for _courier_slot in ("Main Weapon", "Armor", "Accessory 1"):
                    _c_eq = _generate_biased_equipment(
                        scen_key,
                        _courier_slot,
                        None,
                        (_courier_slot == "Main Weapon"),
                        shop_ctx,
                        party_level=max(party_level, 4),
                    )
                    if _c_eq:
                        procedural_stock.append(_c_eq)
                procedural_stock.append(generate_procedural_potion(tier=2, genre=scen_key))
        elif merchant_type in ("weapon_merchant", "weaponsmith"):
            for s in ("Main Weapon", "Off-Hand Weapon", "Shield", "Main Weapon"):
                eq = _generate_biased_equipment(scen_key, s, None, priv_bonus, shop_ctx, party_level=party_level)
                if eq:
                    procedural_stock.append(eq)
        elif merchant_type in ("armor_merchant", "armorer"):
            extra_armor_slot = random.choice(("Outer Top", "Inner Top", "Gloves", "Shoes"))
            for s in ("Armor", "Head", "Face", extra_armor_slot):
                eq = _generate_biased_equipment(scen_key, s, None, priv_bonus, shop_ctx, party_level=party_level)
                if eq:
                    procedural_stock.append(eq)
        elif merchant_type in ("blacksmith", "quartermaster", "general_merchant"):
            slots = ["Main Weapon", "Off-Hand Weapon", "Armor", "Shield", "Head", "Face", "Outer Top", "Inner Top", "Accessory 1", "Gloves", "Shoes"]
            random.shuffle(slots)
            for s in slots[:4]:
                eq = _generate_biased_equipment(scen_key, s, None, priv_bonus, shop_ctx, party_level=party_level)
                if eq:
                    procedural_stock.append(eq)
            if merchant_type == "general_merchant":
                procedural_stock.extend(
                    _build_venue_consumable_stock(
                        "general_merchant",
                        scen_key=scen_key,
                        party_level=party_level,
                        location=str(session.get("current_location") or ""),
                        is_nsfw=bool(cal_shop_ctx.get("is_nsfw")),
                        is_child_player=bool(cal_shop_ctx.get("is_child_player")),
                        priv_bonus=priv_bonus,
                    )
                )
        elif merchant_type in (
            "potion_merchant",
            "food_merchant",
            "cafe_merchant",
            "tavern_merchant",
            "restaurant_merchant",
        ):
            procedural_stock.extend(
                _build_venue_consumable_stock(
                    merchant_type,
                    scen_key=scen_key,
                    party_level=party_level,
                    location=str(session.get("current_location") or ""),
                    is_nsfw=bool(cal_shop_ctx.get("is_nsfw")),
                    is_child_player=bool(cal_shop_ctx.get("is_child_player")),
                    priv_bonus=priv_bonus,
                )
            )
        elif merchant_type == "convenience_merchant":
            procedural_stock.extend(
                _build_venue_consumable_stock(
                    "convenience_merchant",
                    scen_key=scen_key,
                    party_level=party_level,
                    location=str(session.get("current_location") or ""),
                    is_nsfw=bool(cal_shop_ctx.get("is_nsfw")),
                    is_child_player=bool(cal_shop_ctx.get("is_child_player")),
                    priv_bonus=priv_bonus,
                )
            )
            procedural_stock.append(
                {
                    "name": "Clear Vinyl Umbrella",
                    "item_type": "Item",
                    "description": "Sturdy transparent umbrella racked beside the konbini entrance.",
                    "price": 15,
                    "quantity": 4,
                    "tier": 3,
                }
            )
        elif merchant_type == "clothes_merchant":
            for s in ("Inner Top", "Outer Top", "Bottom", "Outer Top", "Bottom"):
                q_c = _roll_q_tier(level=party_level)
                e_c = _roll_e_tier(level=party_level, scenario=scen_key)
                cl = _gen_clothing(scenario=scen_key, slot=s, quality_tier=q_c, enchantment_tier=e_c)
                if cl:
                    cl_tier = int((cl.get("metadata") or {}).get("tier") or 3)
                    cl["price"] = calculate_balanced_price("Clothing", cl.get("name", ""), tier=cl_tier, scen_key=scen_key, metadata=cl.get("metadata"))
                    cl["quantity"] = 1
                    procedural_stock.append(cl)
        elif merchant_type == "brand_clothes_merchant":
            brand_lvl = max(party_level, 7)
            for s in ("Inner Top", "Outer Top", "Bottom", "Outer Top", "Bottom"):
                q_c = _roll_q_tier(level=brand_lvl)
                e_c = _roll_e_tier(level=brand_lvl, scenario=scen_key)
                cl = _gen_clothing(scenario=scen_key, slot=s, quality_tier=q_c, enchantment_tier=e_c)
                if cl:
                    cl_tier = int((cl.get("metadata") or {}).get("tier") or 2)
                    cl["price"] = calculate_balanced_price("Clothing", cl.get("name", ""), tier=cl_tier, scen_key=scen_key, metadata=cl.get("metadata"))
                    cl["quantity"] = 1
                    procedural_stock.append(cl)
        elif merchant_type == "accessories_merchant":
            for s in ("Accessory 1", "Face", "Accessory 1", "Accessory 1"):
                q_a = _roll_q_tier(level=party_level)
                e_a = _roll_e_tier(level=party_level, scenario=scen_key)
                eq = (
                    _generate_biased_equipment(scen_key, "Face", None, False, shop_ctx, party_level=party_level, quality_tier=q_a, enchantment_tier=e_a)
                    if s == "Face"
                    else _gen_eq(scenario=scen_key, slot="Accessory 1", quality_tier=q_a, enchantment_tier=e_a, level=party_level, private_agency_bonus=False)
                )
                if eq:
                    if s == "Accessory 1":
                        eq["item_type"] = "Accessory"
                    eq_tier = int((eq.get("metadata") or {}).get("tier") or 3)
                    eq["price"] = calculate_balanced_price(eq.get("item_type", "Accessory"), eq.get("name", ""), tier=eq_tier, scen_key=scen_key, metadata=eq.get("metadata"))
                    eq["quantity"] = 1
                    procedural_stock.append(eq)
        elif merchant_type == "gift_merchant":
            procedural_stock.extend([
                {
                    "name": "Soft Pastel Plush Mascot",
                    "item_type": "Gift",
                    "description": "Huggable stitched plushie wrapped in a satin ribbon.",
                    "price": 28,
                    "quantity": 3,
                    "tier": 3,
                },
                {
                    "name": "Artisanal Lavender Scented Candle",
                    "item_type": "Gift",
                    "description": "Hand-poured glass jar candle with calming floral notes.",
                    "price": 75,
                    "quantity": 2,
                    "tier": 2,
                },
                {
                    "name": "Handcrafted Silver Music Box",
                    "item_type": "Gift",
                    "description": "Delicate mechanical music box that plays a nostalgic crystalline melody.",
                    "price": 290,
                    "quantity": 1,
                    "tier": 1,
                },
            ])
        elif merchant_type == "night_market_merchant":
            procedural_stock.extend(
                _build_venue_consumable_stock(
                    "night_market_merchant",
                    scen_key=scen_key,
                    party_level=party_level,
                    location=str(session.get("current_location") or ""),
                    is_nsfw=bool(cal_shop_ctx.get("is_nsfw")),
                    is_child_player=bool(cal_shop_ctx.get("is_child_player")),
                    priv_bonus=priv_bonus,
                )
            )
            procedural_stock.append(
                {
                    "name": "Hand-Painted Lantern Hairpin",
                    "item_type": "Accessory",
                    "description": "Artisanal bazaar hairpin enameled with warm festival motifs.",
                    "price": 95,
                    "quantity": 2,
                    "tier": 2,
                }
            )
        elif merchant_type == "nightclub_merchant":
            procedural_stock.extend(
                _build_venue_consumable_stock(
                    "nightclub_merchant",
                    scen_key=scen_key,
                    party_level=party_level,
                    location=str(session.get("current_location") or ""),
                    is_nsfw=bool(cal_shop_ctx.get("is_nsfw")),
                    is_child_player=bool(cal_shop_ctx.get("is_child_player")),
                    priv_bonus=priv_bonus,
                )
            )
        elif merchant_type == "adult_store_merchant":
            if undergarments_allowed:
                from mechanics.items.undergarments import generate_random_undergarment

                lace_meta = {
                    "name": "Sheer Midnight Lace Lingerie Set",
                    "tier": 2,
                    "tier_name": "Superior",
                    "slot": "Bra",
                    "item_type": "Bra",
                    "archetype": "lingerie_set",
                    "full_undergarment_set": True,
                    "requires_nsfw": True,
                    "base_dt": 0,
                    "dt": 0,
                    "type_dt": {},
                    "social_modifiers": {},
                    "stat_modifiers": {},
                    "social_affinity_bonus": 2,
                    "social_flags": ["seductive", "delicate", "intimate", "full_undergarment_set"],
                }
                corset_meta = {
                    "name": "Crimson Silk Couture Corset & Garter",
                    "tier": 1,
                    "tier_name": "Masterwork",
                    "slot": "Bra",
                    "item_type": "Bra",
                    "archetype": "corset_set",
                    "full_undergarment_set": True,
                    "requires_nsfw": True,
                    "base_dt": 0,
                    "dt": 0,
                    "type_dt": {},
                    "social_modifiers": {},
                    "stat_modifiers": {},
                    "social_affinity_bonus": 4,
                    "social_flags": ["seductive", "luxury", "intimate", "full_undergarment_set"],
                }
                # Generate boutique Underwear using non-male gender if needed so NSFW male PCs can still buy gifts for NPCs
                briefs_item = generate_random_undergarment(
                    scenario=scen_key,
                    slot="Underwear",
                    tier=2,
                    gender="Female",
                    is_nsfw=True,
                    is_child=False,
                )
                adult_items = [
                    {
                        "name": lace_meta["name"],
                        "item_type": "Bra",
                        "slot": "Bra",
                        "description": "Delicate scalloped black lace two-piece lingerie set boxed in discreet velvet tissue.",
                        "price": 165,
                        "quantity": 2,
                        "tier": 2,
                        "requires_nsfw": True,
                        "full_undergarment_set": True,
                        "metadata": lace_meta,
                        "effect": _serialize_item(lace_meta),
                    },
                    {
                        "name": corset_meta["name"],
                        "item_type": "Bra",
                        "slot": "Bra",
                        "description": "Bespoke crimson silk corset and matching briefs with satin garter straps.",
                        "price": 520,
                        "quantity": 1,
                        "tier": 1,
                        "requires_nsfw": True,
                        "full_undergarment_set": True,
                        "metadata": corset_meta,
                        "effect": _serialize_item(corset_meta),
                    },
                ]
                if isinstance(briefs_item, dict):
                    briefs_meta = dict(briefs_item.get("metadata") or {})
                    briefs_meta["requires_nsfw"] = True
                    briefs_item["requires_nsfw"] = True
                    briefs_item["metadata"] = briefs_meta
                    briefs_item["effect"] = _serialize_item(briefs_meta)
                    briefs_item["description"] = "Fine scalloped silk and lace briefs folded in discreet velvet wrapping."
                    briefs_item["price"] = calculate_balanced_price(
                        "Underwear",
                        briefs_item.get("name", "Underwear"),
                        tier=int(briefs_meta.get("tier") or 2),
                        scen_key=scen_key,
                        metadata=briefs_meta,
                    )
                    briefs_item["quantity"] = 2
                    briefs_item["tier"] = int(briefs_meta.get("tier") or 2)
                    adult_items.append(briefs_item)
                adult_items.extend([
                    {
                        "name": "Velvet Ribbon Wrist Cuffs",
                        "item_type": "Accessory",
                        "slot": "Accessory 1",
                        "description": "Plush satin-lined cuffs secured with a quick-release silver clasp.",
                        "price": 130,
                        "quantity": 2,
                        "tier": 2,
                        "requires_nsfw": True,
                    },
                ])
                adult_items.extend(
                    _build_venue_consumable_stock(
                        "adult_store_merchant",
                        scen_key=scen_key,
                        party_level=party_level,
                        location=str(session.get("current_location") or ""),
                        is_nsfw=True,
                        is_child_player=bool(cal_shop_ctx.get("is_child_player")),
                        priv_bonus=priv_bonus,
                    )
                )
                procedural_stock.extend(adult_items)
        elif merchant_type == "festival_stall":
            procedural_stock.extend([
                generate_procedural_food(tier=3, taste_tags=["sweet", "savory"], genre=scen_key),
                generate_procedural_drink(tier=3, genre=scen_key),
            ])
        elif merchant_type in FOLKLORE_CATALOG_MERCHANT_TYPES:
            cat_items, cat_clerk, _ = _build_folklore_catalog_shop_stock(session, merchant_type, scen_key)
            if cat_clerk and (not merchant_name or merchant_name.strip().lower() in ("merchant", "clerk", "shopkeeper", "vendor", arch_title.lower())):
                merchant_name = cat_clerk
            procedural_stock.extend(cat_items)
        elif merchant_type == "school_merchant":
            procedural_stock.extend([
                {
                    "name": "Campus Co-op Notebook Set",
                    "item_type": "Item",
                    "description": "Crisp grid-lined notebooks stamped with the academy crest.",
                    "price": 15,
                    "quantity": 5,
                    "tier": 3,
                },
                {
                    "name": "Spare Silk Uniform Ribbon & Tie",
                    "item_type": "Accessory",
                    "description": "Freshly pressed replacement academy neckwear.",
                    "price": 35,
                    "quantity": 3,
                    "tier": 3,
                },
            ])
            procedural_stock.extend(
                _build_venue_consumable_stock(
                    "school_merchant",
                    scen_key=scen_key,
                    party_level=party_level,
                    location=str(session.get("current_location") or ""),
                    is_nsfw=bool(cal_shop_ctx.get("is_nsfw")),
                    is_child_player=bool(cal_shop_ctx.get("is_child_player")),
                    priv_bonus=priv_bonus,
                )
            )
        elif merchant_type in ("student_merchant", "club_merchant"):
            procedural_stock.extend(
                _build_venue_consumable_stock(
                    merchant_type,
                    scen_key=scen_key,
                    party_level=party_level,
                    location=str(session.get("current_location") or ""),
                    is_nsfw=bool(cal_shop_ctx.get("is_nsfw")),
                    is_child_player=bool(cal_shop_ctx.get("is_child_player")),
                    priv_bonus=priv_bonus,
                )
            )
            if merchant_type == "club_merchant":
                procedural_stock.append(
                    {
                        "name": "Custom Embroidered Club Armband",
                        "item_type": "Accessory",
                        "slot": "Accessory 1",
                        "description": "Heavy woven club armband stitched with officer stripes.",
                        "price": 36,
                        "quantity": 2,
                        "tier": 3,
                    }
                )
            else:
                procedural_stock.append(
                    {
                        "name": "Forged Corridor Hall Pass",
                        "item_type": "Item",
                        "description": "Uncannily convincing stamped hall pass tucked inside a folded sleeve.",
                        "price": 32,
                        "quantity": 2,
                        "tier": 2,
                    }
                )
        else:
            slots = ["Main Weapon", "Accessory 1", "Outer Top", "Inner Top", "Shoes"]
            for s in slots[:3]:
                eq = _generate_biased_equipment(scen_key, s, None, priv_bonus, shop_ctx, party_level=party_level)
                if eq:
                    procedural_stock.append(eq)
        result = {
            "intro_narrative": f"{merchant_name or arch_title} welcomes you into the shop.",
            "stock": procedural_stock,
            "rumors": [
                "Trade routes have been lively lately.",
                "Word is, rare goods may be arriving from the capital soon."
            ]
        }

    from mechanics.items import parse_item_tier
    from mechanics.items.equipment.slots import _classify_undergarment_kind, _collect_tags
    from mechanics.economy.online_store import (
        STORE_MODE_SCHOOL_MART,
        compute_phone_item_badges,
        get_eligible_phone_store_categories,
        infer_item_category,
    )
    from mechanics.world.locations import is_school_scenario as _is_hs_scen
    stock = []
    is_phone_like = bool(is_phone_shop or merchant_type in ("online_merchant", "school_mart"))
    for entry in result.get("stock", []) or []:
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        item_name = truncate_display_text(str(entry["name"]), DISPLAY_TITLE_MAX_LEN)
        item_type = str(entry.get("item_type", "Item"))[:30]
        if _is_disallowed_spellbook_stock(
            scen_key,
            item_type,
            item_name,
            str(entry.get("effect") or ""),
            entry.get("metadata"),
        ):
            continue
        entry_meta = entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
        entry_tags = _collect_tags(entry, entry_meta)
        ug_kind = _classify_undergarment_kind(entry, entry_meta, entry_tags)
        itype_low = item_type.lower()
        slot_low = str(entry.get("slot") or entry_meta.get("slot") or "").strip().lower()
        if not undergarments_allowed and (
            itype_low in ("bra", "bralette", "underwear", "panties", "briefs", "lingerie")
            or slot_low in ("bra", "underwear", "lingerie")
            or bool(entry.get("requires_nsfw"))
            or bool(entry_meta.get("requires_nsfw"))
            or ug_kind in ("bra", "underwear")
            or (itype_low == "novelty" and ug_kind is not None)
        ):
            continue
        if is_phone_like and (
            effective_store_mode == STORE_MODE_SCHOOL_MART
            or (_is_hs_scen(scen_key) and not scenario_data.is_nsfw_scenario(scen_key))
        ):
            if item_type.lower() in ("bra", "underwear", "lingerie", "weapon", "main weapon", "off-hand weapon", "shield", "armor", "spellbook", "novelty"):
                continue
        desc = truncate_display_text(str(entry.get("description", "")), DISPLAY_DESC_MAX_LEN)
        tier = parse_item_tier({"name": item_name, "description": desc, "item_type": item_type, "metadata": entry.get("metadata")})
        if is_phone_like and tier == 1:
            tier = 2

        # Calculate balanced pricing
        balanced_price = int(entry.get("price") or 0) or calculate_balanced_price(item_type, item_name, tier=tier, scen_key=scen_key, metadata=entry.get("metadata"))
        try:
            quantity = max(1, min(9, int(entry.get("quantity", 1))))
        except (TypeError, ValueError):
            quantity = 1

        st_entry = {
            "name": item_name,
            "item_type": item_type,
            "description": desc,
            "price": balanced_price,
            "quantity": quantity,
            "tier": tier,
        }
        for keep_k in (
            "effect", "metadata", "slot", "slot_cost", "category", "category_label",
            "badges", "requires_nsfw", "full_undergarment_set", "full_body",
            "schema_version", "archetype_id", "consumable_role", "combat_usable",
            "buff_slot", "taste_tags", "purpose_tags", "effect_tags",
            "hp_restore", "mp_restore", "buffs", "cure_status", "inflict_status",
            "damage", "secondary_trait", "element", "tags",
        ):
            if entry.get(keep_k) is not None:
                st_entry[keep_k] = entry[keep_k]
        if is_phone_like:
            cat_key = infer_item_category(st_entry, store_mode=effective_store_mode or "online_general")
            st_entry.setdefault("category", cat_key)
            eff_phone_combat = (
                False
                if effective_store_mode == STORE_MODE_SCHOOL_MART
                else bool(scenario_data.is_combat_enabled(scen_key))
            )
            st_entry.setdefault(
                "badges",
                compute_phone_item_badges(
                    st_entry,
                    scenario=scen_key,
                    is_combat_enabled=eff_phone_combat,
                ),
            )
        stock.append(st_entry)

    # When LLM-mocked, still inject deterministic Schema v2 consumables for specialty venues
    if _is_llm_mocked and merchant_type in (
        "potion_merchant",
        "food_merchant",
        "cafe_merchant",
        "tavern_merchant",
        "restaurant_merchant",
        "convenience_merchant",
        "night_market_merchant",
        "nightclub_merchant",
    ):
        for v_item in reversed(
            _build_venue_consumable_stock(
                merchant_type,
                scen_key=scen_key,
                party_level=party_level,
                location=str(session.get("current_location") or ""),
                is_nsfw=bool(cal_shop_ctx.get("is_nsfw")),
                is_child_player=bool(cal_shop_ctx.get("is_child_player")),
                priv_bonus=priv_bonus,
            )[:3]
        ):
            stock.insert(0, v_item)

    # Integrate mode-appropriate Learnable Spellbooks / Schematics / Datapads (Disabled in Anomalous & None modes)
    from mechanics.magic.spells import (
        get_merchant_learnable_spells,
        resolve_spell_system_mode,
    )
    from mechanics.magic.spells.procedural import (
        format_spellbook_item_for_spell,
        generate_procedural_spell,
    )

    spell_sys_mode = resolve_spell_system_mode(scen_key)
    if (
        scenario_data.is_combat_enabled(scen_key)
        and spell_sys_mode in ("arcane", "tech_protocol")
        and (merchant_type in ("spellbook_merchant", "magic_merchant", "general_merchant"))
    ):
        learnable_spells = list(get_merchant_learnable_spells(scen_key))
        random.shuffle(learnable_spells)
        count = 4 if merchant_type == "spellbook_merchant" else 2
        chosen_spells = learnable_spells[:count]
        proc_tier = random.choice((2, 3))
        chosen_spells.append(generate_procedural_spell(scenario=scen_key, tier=proc_tier))

        for sp in chosen_spells:
            tier = int(sp.get("tier", 3) or 3)
            sp_price = 80 if tier == 3 else (300 if tier == 2 else 1200)
            stock.append(
                format_spellbook_item_for_spell(
                    sp,
                    scenario=scen_key,
                    price=sp_price,
                    quantity=1,
                )
            )

    stock = _apply_anomalous_shop_overlays(
        stock,
        shop_ctx,
        scen_key,
        session=session if isinstance(session, dict) else None,
        merchant_type=merchant_type,
        merchant_name=merchant_name,
        is_phone_shop=bool(is_phone_shop),
        party=party,
        is_quartermaster=False,
    )

    pinned_seasonal_items: List[Dict[str, Any]] = []
    fest_discount_mult = 1.0
    if not cal_shop_ctx["is_stasis"]:
        from mechanics.world.calendar import build_seasonal_and_festival_shop_items

        s_res = build_seasonal_and_festival_shop_items(
            season=cal_shop_ctx["season"],
            active_festival_ids=cal_shop_ctx["active_festival_ids"],
            eve_festival_ids=cal_shop_ctx.get("eve_festival_ids") or (),
            scenario_key=scen_key,
            party_level=cal_shop_ctx["party_level"],
            store_kind="merchant",
            is_combat_enabled=bool(scenario_data.is_combat_enabled(scen_key)),
            is_nsfw=cal_shop_ctx["is_nsfw"],
            is_furry=cal_shop_ctx["is_furry"],
            include_spirit_bazaar=cal_shop_ctx["include_spirit_bazaar"],
            lang=cal_shop_ctx["lang"],
            day=cal_shop_ctx["day"],
            is_child_player=bool(cal_shop_ctx.get("is_child_player")),
        )
        fest_discount_mult = float(s_res.get("discount_multiplier") or 1.0)
        if fest_discount_mult < 1.0 and not shop_ctx.get("is_monastic_free_shop"):
            shop_ctx["is_festival_discounted_shop"] = True
        existing_low = {str(x.get("name") or "").strip().lower() for x in stock if isinstance(x, dict) and x.get("name")}
        existing_ids = {
            str(x.get("id") or "").strip().lower()
            for x in stock
            if isinstance(x, dict) and str(x.get("id") or "").strip()
        }
        injected_seasonal: List[Dict[str, Any]] = []
        for s_it in s_res.get("items") or ():
            if not isinstance(s_it, dict) or not s_it.get("name"):
                continue
            s_copy = dict(s_it)
            s_copy["pinned_section"] = "festival_limited" if s_copy.get("festival_limited") else "seasonal_essential"
            nm_low = str(s_copy["name"]).strip().lower()
            id_low = str(s_copy.get("id") or "").strip().lower()
            if (id_low and id_low in existing_ids) or nm_low in existing_low:
                continue
            injected_seasonal.append(s_copy)
            pinned_seasonal_items.append(s_copy)
            existing_low.add(nm_low)
            if id_low:
                existing_ids.add(id_low)
        if injected_seasonal:
            stock = injected_seasonal + stock

    llm_rumors = [str(r)[:300] for r in (result.get("rumors") or []) if str(r).strip()]
    if is_phone_shop or merchant_type == "online_merchant":
        rumor_entries = []
    else:
        rumor_entries = generate_grounded_merchant_rumors(
            session.get("id") if isinstance(session, dict) else None,
            scen_key=scen_key,
            fallback_rumors=llm_rumors,
        )

    default_intro = f"{merchant_name or arch_title} welcomes you into the shop."
    intro_text = str(result.get("intro_narrative", "")) or default_intro

    is_friend_discounted = False
    friend_clerk_mult = 1.0
    if active_hs_clerk:
        mult = float(active_hs_clerk.get("price_multiplier") or 1.0)
        if mult < 1.0:
            is_friend_discounted = True
            friend_clerk_mult = mult
        if active_hs_clerk.get("pricing_badge"):
            hookup_note = (
                f"{merchant_name} spots you from behind the counter with a warm grin and quietly rings you up with a friend hookup."
            )
            if merchant_name.lower() not in intro_text.lower():
                intro_text = f"{hookup_note} {intro_text}".strip()
            else:
                intro_text = f"{intro_text.rstrip()} {hookup_note}".strip()

    stock = deduplicate_shop_names(stock, scen_key)

    out_shop = {
        "intro_narrative": intro_text,
        "stock": stock,
        "rumors": rumor_entries,
        "merchant_type": merchant_type,
        "in_person_only": bool((MERCHANT_ARCHETYPES.get(merchant_type) or {}).get("in_person_only")),
        "shop_faction_archetype": shop_ctx.get("shop_faction_archetype"),
        "is_cult_discounted_shop": bool(shop_ctx.get("is_cult_discounted_shop")),
        "festival_shop_sig": cal_shop_ctx["festival_shop_sig"],
        "festival_discount_multiplier": fest_discount_mult,
        "is_festival_discounted_shop": bool(shop_ctx.get("is_festival_discounted_shop")),
        "friend_clerk_multiplier": friend_clerk_mult,
        "is_friend_discounted_shop": is_friend_discounted,
        "unbaked_pricing": True,
        "pinned_seasonal_items": pinned_seasonal_items,
    }
    if is_phone_like:
        out_shop["store_mode"] = effective_store_mode
        out_shop["categories"] = get_eligible_phone_store_categories(
            scen_key, store_mode=effective_store_mode, is_nsfw=bool(cal_shop_ctx.get("is_nsfw"))
        )
    if shop_ctx.get("pricing_badge"):
        out_shop["pricing_badge"] = shop_ctx["pricing_badge"]
    if active_hs_clerk:
        out_shop["merchant_name"] = merchant_name
        out_shop["is_student_part_timer"] = bool(active_hs_clerk.get("is_student_part_timer"))
        if active_hs_clerk.get("pricing_badge"):
            out_shop["pricing_badge"] = active_hs_clerk["pricing_badge"]
    return out_shop


FACTION_QUARTERMASTER_SCHEMA = """{
  "intro_narrative": "string, 1-2 sentences from the quartermaster greeting a member",
  "stock": [
    {"name": "string", "item_type": "Main Weapon|Off-Hand Weapon|Shield|Armor|Head|Face|Outer Top|Inner Top|Bottom|Gloves|Shoes|Accessory|Consumable|Item",
     "description": "short faction-themed flavor, no stats", "price": integer, "quantity": integer 1-5}
  ]
}"""

FACTION_QUARTERMASTER_SYSTEM_PROMPT = """Generate a faction quartermaster's exclusive stock.
Items MUST be strongly themed around the faction's identity and purpose.
Prices: Modest (a few gold to a few dozen gold). Stock: 4-6 items, quantity 1-5 each.
Respond with ONLY a single valid JSON object matching the schema exactly, no prose or code fences."""


async def generate_faction_quartermaster_shop(faction: dict, session: dict) -> dict:
    """
    Generate a faction-exclusive quartermaster shop with themed stock.
    The session's faction discount is applied automatically at purchase time.
    """
    scen_key = session.get("scenario", "fantasy")
    scen_info = scenario_data.get_scenario(scen_key)
    faction_name = faction.get("name", "Faction")
    category = faction.get("category", "guild")
    rep_score = faction.get("reputation_score", 0)
    from mechanics.social.factions.factions_engine import get_faction_discount, infer_anomalous_faction_archetype
    auto_discount = get_faction_discount(rep_score)
    fac_arch = infer_anomalous_faction_archetype(faction) if scenario_data.is_anomalous_incursions_scenario(scen_key) else ""
    sess_qm = dict(session or {})
    sess_qm["merchant"] = dict(
        sess_qm.get("merchant") or {},
        is_faction_quartermaster=True,
        quartermaster_faction_arch=fac_arch,
        active_store_key=f"faction_{fac_arch}",
    )
    qm_ctx = get_anomalous_shop_faction_context(
        sess_qm,
        is_phone_shop=False,
        user_id=int((session or {}).get("user_id") or 0) or None,
    )
    theme_hint = ""
    if fac_arch == "private_agency_1":
        theme_hint = "Theme: Defense and containment conglomerate — sleek smart-linked weapons, defense-catalog model codes, and cleanroom ballisticweave gear.\n"
    elif fac_arch == "private_agency_2":
        theme_hint = "Theme: Boutique partner-owned private agency — custom-tuned firearms, fitted ballistic armor, and calibrated ward instruments.\n"
    elif fac_arch == "cult_faction":
        theme_hint = "Theme: Occult Sanctum armory & apotheca — obsidian ritual blades, warded silk vestments, sanguine ichor distillates, and aether/bio relics.\n"
    elif fac_arch == "clandestine_faction":
        theme_hint = "Theme: Clandestine Syndicate black-bag cage — serial-scrubbed carbines, Faraday-weave coats, stealth optics, and electric/physical ordnance.\n"

    user_prompt = (
        f"{scenario_data.scenario_prompt_block(scen_info, session_id=int((session or {}).get('id') or 0))}\n"
        f"Faction: {faction_name} (Category: {category})\n"
        f"{theme_hint}"
        f"Player Reputation: {rep_score:+d} (Discount: {auto_discount}%)\n"
        f"Generate exclusive member-only quartermaster stock for {faction_name}.\n"
        f"Respond with JSON matching exactly this schema:\n{FACTION_QUARTERMASTER_SCHEMA}"
    )
    _is_llm_mocked = hasattr(call_llm_json, "_mock_name")
    from mechanics.social.factions.factions_engine import is_school_club_faction as _is_hs_club_qm
    priv_bonus_qm = fac_arch in ("private_agency_1", "private_agency_2", "clandestine_faction") or (
        scenario_data.is_anomalous_high_school_scenario(scen_key) and _is_hs_club_qm(faction)
    )
    if _is_llm_mocked:
        result = await call_llm_json(FACTION_QUARTERMASTER_SYSTEM_PROMPT, user_prompt,
                                      temperature=0.7, is_nsfw=scenario_data.uses_nsfw_model(scen_key),
                                      use_utility=True)
        result = namegen.resolve_tokens_deep(result, scenario=scen_key)
    else:
        q_stock = []
        qm_level = max(1, int((session or {}).get("party_level") or (session or {}).get("level") or 4))
        for slot in ["Main Weapon", "Armor", "Accessory 1"]:
            eq = _generate_biased_equipment(scen_key, slot, None, priv_bonus_qm, qm_ctx, party_level=qm_level)
            if eq:
                q_stock.append(eq)
        if scenario_data.is_anomalous_incursions_scenario(scen_key):
            from mechanics.characters.rosters.origin_mode import is_child_player_profile

            q_stock.extend(
                _build_venue_consumable_stock(
                    "anomalous_quartermaster",
                    scen_key=scen_key,
                    party_level=qm_level,
                    location=str((session or {}).get("current_location") or ""),
                    is_nsfw=bool(scenario_data.is_nsfw_scenario(scen_key)),
                    is_child_player=is_child_player_profile(session if isinstance(session, dict) else {}),
                    priv_bonus=priv_bonus_qm,
                    faction_element_bias=tuple(qm_ctx.get("faction_element_bias") or ()),
                )
            )
        if fac_arch == "private_agency_1":
            intro_str = f"The {faction_name} ordnance officer verifies your biometric clearance and unlocks a backlit vault case of smart-linked equipment."
        elif fac_arch == "private_agency_2":
            intro_str = f"The {faction_name} master gunsmith unbolts the vaulted armory door and lays out custom-tuned firearms and ward-fitted gear."
        elif fac_arch == "cult_faction":
            intro_str = f"The {faction_name} apotheca steward unseals the ossuary lockers, offering consecrated athames and distilled reagents."
        elif fac_arch == "clandestine_faction":
            intro_str = f"The {faction_name} arms broker slides open a reinforced blast shutter of scrubbed ordnance and Faraday weaves."
        else:
            intro_str = f"The {faction_name} quartermaster nods at you."
        result = {
            "intro_narrative": intro_str,
            "stock": q_stock,
        }

    stock = []
    for entry in result.get("stock", []) or []:
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        it_name = truncate_display_text(str(entry["name"]), DISPLAY_TITLE_MAX_LEN)
        it_type = str(entry.get("item_type", "Item"))[:30]
        if _is_disallowed_spellbook_stock(
            scen_key,
            it_type,
            it_name,
            str(entry.get("effect") or ""),
            entry.get("metadata"),
        ):
            continue
        try:
            price = max(1, int(entry.get("price", 5)))
        except (TypeError, ValueError):
            price = 5
        try:
            quantity = max(1, min(9, int(entry.get("quantity", 1))))
        except (TypeError, ValueError):
            quantity = 1
        qm_item = {
            "name": it_name,
            "item_type": it_type,
            "description": truncate_display_text(str(entry.get("description", "")), DISPLAY_DESC_MAX_LEN),
            "price": price,
            "quantity": 1 if fac_arch == "monastic_order" else quantity,
        }
        for keep_k in (
            "effect", "metadata", "slot", "slot_cost", "tier",
            "schema_version", "archetype_id", "consumable_role", "combat_usable",
            "buff_slot", "taste_tags", "purpose_tags", "effect_tags",
            "hp_restore", "mp_restore", "buffs", "cure_status", "inflict_status",
            "damage", "secondary_trait", "element", "tags",
        ):
            if entry.get(keep_k) is not None:
                qm_item[keep_k] = entry[keep_k]
        stock.append(qm_item)

    stock = _apply_anomalous_shop_overlays(
        stock,
        qm_ctx,
        scen_key,
        session=session if isinstance(session, dict) else None,
        is_quartermaster=True,
    )
    stock = deduplicate_shop_names(stock, scen_key)
    out_qm = {
        "intro_narrative": truncate_display_text(str(result.get("intro_narrative", f"The {faction_name} quartermaster nods at you.")), DISPLAY_DESC_MAX_LEN),
        "stock": stock,
        "faction_id": faction.get("faction_id", ""),
        "faction_discount_pct": auto_discount,
        "is_faction_quartermaster": True,
        "quartermaster_faction_arch": fac_arch,
        "is_cult_discounted_shop": bool(qm_ctx.get("is_cult_discounted_shop")),
    }
    if qm_ctx.get("pricing_badge"):
        out_qm["pricing_badge"] = qm_ctx["pricing_badge"]
    return out_qm
