"""Folklore sanctuary, Spirit Crossroads bazaar, and world-event shop stock modifiers.

Belongs here: folklore village trust checks, deterministic folklore catalog stock, permission token injection, and event multipliers. Does not belong here: faction quartermaster prompts or item resale evaluation.
"""
from __future__ import annotations

import json
import random

import db
from content import scenario_data

from .catalog import (
    FOLKLORE_CATALOG_MERCHANT_TYPES,
    MERCHANT_ARCHETYPES,
    SPIRIT_COURT_MERCHANT_HOME_COURT,
    is_lantern_tide,
)


def _get_village_merchant_max_trust(session_id: int | None, village_key: str) -> tuple[int, bool]:
    """Returns (max_relationship_score, has_romantic_tie) among contacts belonging to `village_key`."""
    if not session_id:
        return 0, False
    max_score = 0
    has_rom = False
    try:
        for ct in (db.get_contacts(int(session_id)) or []):
            race = str(ct.get("race") or "").lower()
            p_raw = str(ct.get("personality_json") or "").lower()
            b_raw = str(ct.get("basic_info_json") or "").lower()
            is_match = (
                (village_key == "kitsune" and ("kitsune" in race or '"kitsune"' in p_raw or '"kitsune"' in b_raw))
                or (village_key == "bunian" and ("bunian" in race or '"bunian"' in p_raw or '"bunian"' in b_raw))
                or (village_key == "ghoul" and ("ghoul" in race or '"ghoul"' in p_raw or '"ghoul"' in b_raw))
            )
            if is_match:
                max_score = max(max_score, int(ct.get("relationship_score") or 0))
                if str(ct.get("track") or "").strip().lower() == "romantic":
                    has_rom = True
    except Exception:
        pass
    return max_score, has_rom


def _build_folklore_catalog_shop_stock(
    session: dict | None,
    merchant_type: str,
    scen_key: str,
) -> tuple[list[dict], str, list[str]]:
    """Builds deterministic standing-tiered shop stock, clerk name, and rumors for folklore enclave, 4-wing bazaar, & ranger shops."""
    from mechanics.world.locations.spirit_realm.folklore_veil import (
        is_folklore_permission_token_name,
        load_folklore_villages_catalog,
    )
    from mechanics.items.consumables.metadata import (
        normalize_consumable_metadata,
        serialize_consumable_metadata,
    )
    from mechanics.items.envelope import serialize_item as _serialize_item
    from mechanics.items.equipment.slots import normalize_slot_alias
    from mechanics.magic.spells.spirit_court_perks import get_spirit_court_standing_tier_boost

    cat = load_folklore_villages_catalog()
    m_cat = (cat.get("merchant_catalogs") or {}).get(merchant_type) or {}
    clerk_name = str(m_cat.get("merchant_name") or "")
    sid = int(session["id"]) if isinstance(session, dict) and session.get("id") else None
    cur_day = int((session or {}).get("current_day") or 1) if isinstance(session, dict) else 1
    cur_min = (session or {}).get("current_minute") if isinstance(session, dict) else None

    raw_items = list(m_cat.get("open_stock") or m_cat.get("base_stock") or [])
    price_mult = 1.0
    home_court = str(SPIRIT_COURT_MERCHANT_HOME_COURT.get(merchant_type) or m_cat.get("home_court") or "").strip().lower()

    if home_court in ("kitsune", "bunian", "ghoul"):
        from mechanics.world.locations.spirit_realm.folklore_spirit_realm import (
            get_effective_village_standing,
            get_spirit_court_discount_multiplier,
        )
        court_standing = get_effective_village_standing(sid or 0, home_court)
        if home_court == "ghoul":
            eff_standing = court_standing
            has_rom = False
        else:
            max_trust, has_rom = _get_village_merchant_max_trust(sid, home_court)
            eff_standing = max(max_trust, court_standing)

        tier_boost = get_spirit_court_standing_tier_boost(eff_standing)
        hi_pool = list(m_cat.get("high_tier_themed_stock") or [])
        if hi_pool and tier_boost > 0:
            spawn_prob = min(1.0, 0.35 + tier_boost)
            det_rng = random.Random(f"spirit_shop:{sid}:{cur_day}:{merchant_type}")
            added_hi: list[dict] = []
            for h_item in hi_pool:
                if eff_standing >= 50 or det_rng.random() < spawn_prob:
                    added_hi.append(h_item)
            if not added_hi:
                added_hi.append(hi_pool[0])
            for hi in added_hi:
                hi_copy = dict(hi)
                hi_meta = dict(hi_copy.get("metadata") or {})
                hi_meta["tier_spawn_boost_pct"] = int(round(tier_boost * 100))
                hi_copy["metadata"] = hi_meta
                raw_items.append(hi_copy)

        req_trust = int(m_cat.get("trust_tier_1_min_affinity") or 60)
        if eff_standing >= 70 or eff_standing >= req_trust or has_rom:
            for relic in (m_cat.get("trusted_tier1_stock") or []):
                r_copy = dict(relic)
                r_meta = dict(r_copy.get("metadata") or {})
                if eff_standing >= 70:
                    r_meta["cottage_honoree_relic"] = True
                r_copy["metadata"] = r_meta
                raw_items.append(r_copy)
        if sid:
            price_mult = get_spirit_court_discount_multiplier(sid, home_court)
    elif merchant_type == "crossroads_bazaar_merchant":
        from mechanics.world.locations.spirit_realm.folklore_spirit_realm import (
            get_effective_village_standing,
            get_spirit_court_discount_multiplier,
        )
        standings = {
            vk: get_effective_village_standing(sid or 0, vk)
            for vk in ("kitsune", "bunian", "ghoul")
        }
        best_vk = max(standings, key=lambda k: standings[k])
        best_stand = standings[best_vk]
        if best_stand >= 60:
            raw_items.extend(list(m_cat.get("trusted_tier1_stock") or []))
        if sid and (best_stand >= 20 or best_stand < -10):
            price_mult = get_spirit_court_discount_multiplier(sid, best_vk)

    if is_lantern_tide(cur_min) and m_cat.get("lantern_tide_rare_stock"):
        for lt_item in m_cat["lantern_tide_rare_stock"]:
            lt_copy = dict(lt_item)
            lt_meta = dict(lt_copy.get("metadata") or {})
            lt_meta["lantern_tide_artisan"] = True
            lt_copy["metadata"] = lt_meta
            raw_items.append(lt_copy)

    if sid:
        from mechanics.world.events.spirit_realm_events import has_active_spirit_event

        is_nm_stall = bool(MERCHANT_ARCHETYPES.get(merchant_type, {}).get("is_night_market_stall") or merchant_type == "crossroads_bazaar_merchant")
        if is_nm_stall and has_active_spirit_event(sid, "evt_spirit_twin_moon_fair"):
            combined_fair = list(m_cat.get("lantern_tide_rare_stock") or []) + list(m_cat.get("high_tier_themed_stock") or [])
            if combined_fair:
                existing_fair_names = {
                    str(x.get("name") or "").strip().lower()
                    for x in raw_items
                    if isinstance(x, dict)
                }
                unseen_fair = [
                    x for x in combined_fair
                    if str(x.get("name") or "").strip().lower() not in existing_fair_names
                ]
                fair_pool = unseen_fair or combined_fair
                det_fair = random.Random(f"twin_moon_fair:{sid}:{cur_day}:{merchant_type}")
                picked_fair = dict(det_fair.choice(fair_pool))
                picked_name_l = str(picked_fair.get("name") or "").strip().lower()
                existing_idx = next(
                    (
                        idx for idx, x in enumerate(raw_items)
                        if isinstance(x, dict) and str(x.get("name") or "").strip().lower() == picked_name_l
                    ),
                    None,
                )
                if existing_idx is not None:
                    ex_item = dict(raw_items[existing_idx])
                    ex_meta = dict(ex_item.get("metadata") or {})
                    ex_meta["twin_moon_fair_bonus"] = True
                    ex_item["metadata"] = ex_meta
                    raw_items[existing_idx] = ex_item
                else:
                    f_meta = dict(picked_fair.get("metadata") or {})
                    f_meta["twin_moon_fair_bonus"] = True
                    picked_fair["metadata"] = f_meta
                    raw_items.append(picked_fair)

        is_curio_arcade_stall = merchant_type in ("crossroads_bazaar_merchant", "bazaar_ghoul_curio_stall")
        if is_curio_arcade_stall and has_active_spirit_event(sid, "evt_spirit_midnight_curio_auction"):
            existing_names_pre = {str(x.get("name") or "").strip().lower() for x in raw_items if isinstance(x, dict)}
            for pool_key in ("trusted_tier1_stock", "high_tier_themed_stock", "lantern_tide_rare_stock"):
                c_pool = list(m_cat.get(pool_key) or [])
                if not c_pool:
                    continue
                picked_c = dict(c_pool[0])
                p_name_l = str(picked_c.get("name") or "").strip().lower()
                if p_name_l and p_name_l not in existing_names_pre:
                    c_meta = dict(picked_c.get("metadata") or {})
                    c_meta["midnight_curio_auction"] = True
                    picked_c["metadata"] = c_meta
                    raw_items.append(picked_c)
                    existing_names_pre.add(p_name_l)

    built: list[dict] = []
    for spec in raw_items:
        if not isinstance(spec, dict) or not spec.get("name"):
            continue
        it_name = str(spec["name"])
        raw_itype = str(spec.get("item_type") or "Item")
        is_perm = bool(spec.get("quest_locked")) or is_folklore_permission_token_name(it_name)
        desc_text = str(spec.get("description") or spec.get("effect") or "")
        base_price = int(spec.get("price") or 50)
        eff_price = base_price if is_perm else max(1, int(round(base_price * price_mult)))
        it_copy: dict = {
            "name": it_name,
            "item_type": "Accessory" if is_perm else raw_itype.title(),
            "description": desc_text,
            "price": eff_price,
            "quantity": int(spec.get("quantity") or 1),
            "tier": int(spec.get("tier") or 2),
        }
        if home_court:
            it_copy["home_court"] = home_court
        raw_slot = str(spec.get("slot") or "").strip()
        if raw_slot:
            if raw_slot.lower() in ("chest", "main_hand", "weapon", "top", "lingerie"):
                it_copy["slot"] = normalize_slot_alias(raw_slot, item=spec) or raw_slot
            else:
                it_copy["slot"] = raw_slot
        elif is_perm:
            it_copy["slot"] = "Accessory"
        meta = dict(spec.get("metadata") or {})
        meta.setdefault("name", it_copy["name"])
        meta.setdefault("tier", it_copy["tier"])
        meta.setdefault("item_type", it_copy["item_type"])
        if home_court:
            meta.setdefault("home_court", home_court)
        if it_copy.get("slot"):
            meta.setdefault("slot", it_copy["slot"])
        slot_opt_keys = (
            "full_body",
            "full_undergarment_set",
            "enclosed",
            "coverage",
            "sealed_helmet",
            "unique_equip",
        )
        for opt_key in slot_opt_keys:
            if spec.get(opt_key) is not None:
                meta[opt_key] = spec[opt_key]
        if spec.get("attack") is not None:
            meta.setdefault("attack", int(spec["attack"]))
        if spec.get("defense") is not None:
            meta.setdefault("defense", int(spec["defense"]))
        if desc_text:
            meta.setdefault("description", desc_text)
        if is_perm:
            meta["is_permission_token"] = True
            meta["is_quest_locked"] = 1
            it_copy["is_permission_token"] = True
            it_copy["is_quest_locked"] = 1
        it_copy["metadata"] = meta
        raw_eff = str(spec.get("effect") or "")
        is_consumable_spec = (
            not is_perm
            and it_copy["item_type"].lower()
            in ("consumable", "food", "drink", "potion", "remedy", "elixir", "coating", "throwable", "tactical")
        )
        if is_consumable_spec:
            c_seed = dict(meta)
            for c_key in (
                "archetype_id",
                "consumable_role",
                "sub_role",
                "buff_slot",
                "duration_type",
                "duration_value",
                "hp_restore",
                "mp_restore",
                "buffs",
                "ward_cluster",
                "ward_pct",
                "status_res",
                "cure_status",
                "thermal_effect",
                "morale_boost",
                "study_fatigue_shield",
                "taste_tags",
                "purpose_tags",
                "effect_tags",
                "social_affinity_bonus",
            ):
                if spec.get(c_key) is not None and c_key not in c_seed:
                    c_seed[c_key] = spec.get(c_key)
            if raw_eff and not raw_eff.startswith("["):
                c_seed.setdefault("effect_desc", raw_eff)
            if desc_text:
                c_seed.setdefault("effect_desc", desc_text)
            norm_meta = normalize_consumable_metadata(c_seed, it_copy)
            it_copy["metadata"] = norm_meta
            it_copy["schema_version"] = 2
            it_copy["consumable_role"] = norm_meta.get("consumable_role")
            it_copy["effect"] = serialize_consumable_metadata(norm_meta)
        elif raw_eff.startswith("[ITEM_JSON]") or raw_eff.startswith("[GEAR_JSON]"):
            prefix = "[GEAR_JSON]" if raw_eff.startswith("[GEAR_JSON]") else "[ITEM_JSON]"
            try:
                eff_meta = json.loads(raw_eff[len(prefix):])
            except (TypeError, ValueError, json.JSONDecodeError):
                eff_meta = None
            if isinstance(eff_meta, dict):
                merged = dict(eff_meta)
                missing = False
                for opt_key in slot_opt_keys:
                    if spec.get(opt_key) is not None and merged.get(opt_key) is None:
                        merged[opt_key] = spec[opt_key]
                        missing = True
                if missing:
                    meta.update(merged)
                    it_copy["metadata"] = meta
                    it_copy["effect"] = f"{prefix}{json.dumps(merged)}"
                else:
                    it_copy["effect"] = raw_eff
            else:
                it_copy["effect"] = raw_eff
        else:
            it_copy["effect"] = _serialize_item(meta)
        built.append(it_copy)

    rumors = [
        str(r.get("text"))
        for r in (cat.get("rumors") or cat.get("rumor_templates") or [])
        if isinstance(r, dict) and r.get("text")
    ]
    return built, clerk_name, rumors


def _inject_folklore_permission_tokens_into_shop_stock(
    stock: list[dict],
    session: dict | None,
    merchant_type: str,
    is_phone_shop: bool,
    party: list | None = None,
) -> None:
    """
    Injects quest-locked Permission Tokens into in-person Sanctuary Temple & Wilderness Ranger Station shops
    when the party does not already carry them, and enforces enclave trust-tiered stock when mocked.
    """
    if is_phone_shop or merchant_type == "online_merchant" or not isinstance(session, dict):
        return
    scen_key = str(session.get("scenario") or "")
    if not scenario_data.is_anomalous_incursions_scenario(scen_key) and "urban_anomalies" not in scen_key.lower():
        return

    from mechanics.world.locations.spirit_realm.folklore_veil import load_folklore_villages_catalog
    cat = load_folklore_villages_catalog()
    tokens_meta = cat.get("permission_tokens") or {}

    sid = int(session.get("id") or 0)
    loc_low = str(session.get("current_location") or "").lower()
    loc_id = str(session.get("current_node_id") or session.get("current_location_id") or "").lower()

    owned_low: set[str] = set()
    for member in (party or []):
        c_obj = member[0] if isinstance(member, (tuple, list)) else member
        uid = int(c_obj.get("user_id") or 0) if isinstance(c_obj, dict) else 0
        if uid:
            try:
                for inv_it in (db.get_inventory(uid) or []):
                    owned_low.add(str(inv_it.get("name") or "").strip().lower())
            except Exception:
                pass
    if not owned_low and sid:
        try:
            for ch in (db.get_session_characters(sid) or []):
                if ch.get("user_id"):
                    for inv_it in (db.get_inventory(int(ch["user_id"])) or []):
                        owned_low.add(str(inv_it.get("name") or "").strip().lower())
        except Exception:
            pass

    existing_names = {str(s.get("name") or "").strip().lower() for s in stock if isinstance(s, dict)}

    # 1. Enclave & 4-wing Night Market stalls always carry their deterministic folklore catalog wares (even if LLM was mocked)
    if merchant_type in FOLKLORE_CATALOG_MERCHANT_TYPES:
        enclave_items, _, _ = _build_folklore_catalog_shop_stock(session, merchant_type, scen_key)
        for eit in enclave_items:
            eit_low = eit["name"].strip().lower()
            if eit.get("is_permission_token") and eit_low in owned_low:
                continue
            if eit_low not in existing_names:
                stock.append(eit)
                existing_names.add(eit_low)

    # 2. Fox-Fire Brass Suzu Bell at Sacred Mountain Sanctuary Temple / Omikuji / Lantern Tea Street
    at_sanctuary_bell_shop = (
        loc_id in ("loc_et_omikuji_shop", "loc_eastern_temple", "loc_et_torii_approach", "loc_es_lantern_tea_street", "sub_es_tea_arcade", "sub_es_wagashi_teahouse")
        or any(k in loc_low for k in ("omikuji", "talisman stand", "eastern grand temple", "lantern pilgrimage", "tea street"))
    )
    k_tok = tokens_meta.get("fox_fire_suzu_bell") or tokens_meta.get("kitsune") or {}
    k_name = str(k_tok.get("name") or "Fox-Fire Brass Suzu Bell")
    if at_sanctuary_bell_shop and k_name.lower() not in owned_low and k_name.lower() not in existing_names:
        k_meta = {
            "name": k_name,
            "item_type": "Accessory",
            "slot": "Accessory",
            "tier": 2,
            "is_permission_token": True,
            "is_quest_locked": 1,
            "veil_village_key": "kitsune",
            "description": str(k_tok.get("description") or ""),
        }
        stock.append({
            "name": k_name,
            "item_type": "Accessory",
            "slot": "Accessory",
            "description": str(k_tok.get("description") or "Consecrated shrine bell that parts the fox-shrine veil."),
            "price": int(k_tok.get("price") or k_tok.get("shop_price") or 180),
            "quantity": 1,
            "tier": 2,
            "is_permission_token": True,
            "is_quest_locked": 1,
            "metadata": k_meta,
            "effect": f"[ITEM_JSON]{json.dumps(k_meta)}",
        })
        existing_names.add(k_name.lower())

    # 3. Cempaka Brass Serunai at Wilderness Ranger Station
    at_ranger_shop = (
        merchant_type == "ranger_station_outfitter"
        or loc_id in ("loc_ranger_station", "sub_ranger_counter", "sub_ranger_station_counter", "sub_ranger_permit_desk")
        or any(k in loc_low for k in ("ranger station", "park ranger", "ranger field station", "trailhead information counter", "trailhead outpost", "trail permit"))
    )
    b_tok = tokens_meta.get("cempaka_brass_serunai") or tokens_meta.get("bunian") or {}
    b_name = str(b_tok.get("name") or "Cempaka Brass Serunai")
    if at_ranger_shop and b_name.lower() not in owned_low and b_name.lower() not in existing_names:
        b_meta = {
            "name": b_name,
            "item_type": "Accessory",
            "slot": "Accessory",
            "tier": 2,
            "is_permission_token": True,
            "is_quest_locked": 1,
            "veil_village_key": "bunian",
            "description": str(b_tok.get("description") or ""),
        }
        stock.append({
            "name": b_name,
            "item_type": "Accessory",
            "slot": "Accessory",
            "description": str(b_tok.get("description") or "Engraved brass reed flute scented with cempaka resin that parts the Bunian mist."),
            "price": int(b_tok.get("price") or b_tok.get("shop_price") or 180),
            "quantity": 1,
            "tier": 2,
            "is_permission_token": True,
            "is_quest_locked": 1,
            "metadata": b_meta,
            "effect": f"[ITEM_JSON]{json.dumps(b_meta)}",
        })
        existing_names.add(b_name.lower())

    # 4. Bone-Etched Catacomb Signet at Undercity Drifter Bazaar / Salvage Stalls
    at_drifter_bazaar = (
        loc_id in ("loc_uc_drifter_bazaar", "sub_uc_salvage_stalls", "sub_uc_tunnel_cantina")
        or any(k in loc_low for k in ("drifter bazaar", "salvage stall", "salvage bazaar", "undercity bazaar"))
    )
    g_tok = tokens_meta.get("bone_etched_catacomb_signet") or tokens_meta.get("ghoul") or {}
    g_name = str(g_tok.get("name") or "Bone-Etched Catacomb Signet")
    if at_drifter_bazaar and g_name.lower() not in owned_low and g_name.lower() not in existing_names:
        g_meta = {
            "name": g_name,
            "item_type": "Accessory",
            "slot": "Accessory",
            "tier": 2,
            "is_permission_token": True,
            "is_quest_locked": 1,
            "veil_village_key": "ghoul",
            "description": str(g_tok.get("description") or ""),
        }
        stock.append({
            "name": g_name,
            "item_type": "Accessory",
            "slot": "Accessory",
            "description": str(g_tok.get("description") or "Blackened silver catacomb signet that unlocks the Undercity Black-Water Font toward The Pale Ossuary."),
            "price": int(g_tok.get("price") or g_tok.get("shop_price") or 180),
            "quantity": 1,
            "tier": 2,
            "is_permission_token": True,
            "is_quest_locked": 1,
            "metadata": g_meta,
            "effect": f"[ITEM_JSON]{json.dumps(g_meta)}",
        })
        existing_names.add(g_name.lower())


def _apply_world_event_shop_multiplier(ctx: dict, session: dict | None, is_phone_shop: bool = False) -> dict:
    if is_phone_shop or not isinstance(session, dict) or not session.get("id"):
        return ctx
    try:
        from mechanics.world.events.modifiers import compute_merchant_event_multiplier
        snap = session.get("_world_events_snapshot") or db.get_world_events_snapshot(int(session["id"]))
        loc_nid = str(session.get("current_node_id") or session.get("current_location_id") or "")
        ev_mult = compute_merchant_event_multiplier(snap, location_node_id=loc_nid)
        if ev_mult != 1.0 and not ctx.get("is_monastic_free_shop"):
            raw_base = float(ctx.get("unclamped_price_multiplier", ctx.get("price_multiplier", 1.0)) or 1.0)
            combined_raw = raw_base * float(ev_mult)
            ctx["unclamped_price_multiplier"] = round(combined_raw, 4)
            ctx["price_multiplier"] = round(max(0.5, min(2.0, combined_raw)), 3)
            if ev_mult < 1.0:
                ctx["is_event_discounted_shop"] = True
    except Exception:
        pass
    return ctx
