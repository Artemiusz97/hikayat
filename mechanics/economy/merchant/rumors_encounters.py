"""Grounded merchant rumors, hidden-node discovery, and merchant encounter resolution.

Belongs here: quest/node/local rumor grounding, spatial node unlocks from rumors, and encounter gating. Does not belong here: item pricing or shop stock assembly.
"""
from __future__ import annotations

import json

import db
from content import scenario_data


def reveal_hidden_node_from_rumor(session_id: int, node_id: str) -> bool:
    """DEPRECATED compatibility shim: marks a hidden spatial node discovered in world_nodes.state_json.

    No longer called by `shop_generator.py`; retained strictly for legacy callers until route retirement.
    """
    if not session_id or not node_id:
        return False
    nid_clean = str(node_id).strip()
    if nid_clean == "loc_hidden_kitsune_village" or nid_clean.startswith("sub_kitsune_"):
        node_id = "loc_et_fox_torii_tunnel"
    elif nid_clean == "loc_hidden_bunian_village" or nid_clean.startswith("sub_bunian_"):
        node_id = "loc_bunian_threshold_glade"
    try:
        with db.get_conn() as conn:
            row = conn.execute(
                "SELECT state_json FROM world_nodes WHERE session_id = ? AND node_id = ?",
                (session_id, node_id),
            ).fetchone()
            if not row:
                return False
            try:
                st = json.loads(row["state_json"] or "{}") if row["state_json"] else {}
            except Exception:
                st = {}
            if not isinstance(st, dict):
                st = {}
            st["is_hidden"] = False
            st["discovered"] = True
            conn.execute(
                "UPDATE world_nodes SET state_json = ? WHERE session_id = ? AND node_id = ?",
                (json.dumps(st), session_id, node_id),
            )
            return True
    except Exception:
        return False


def generate_grounded_merchant_rumors(
    session_id: int | None,
    scen_key: str = "fantasy",
    fallback_rumors: list | None = None,
) -> list[dict]:
    """DEPRECATED compatibility shim: live rumor generation is retired from `shop_generator.py`.

    Retained strictly for legacy callers until `POST /api/merchant/rumor` is retired with HTTP 410 Gone.
    Players converse directly with shopkeeper NPCs for rumors and leads.
    """
    rumor_entries: list[dict] = []
    seen_texts: set[str] = set()

    if session_id:
        try:
            quests = (db.get_session_quests(session_id, status="Active") or []) + (
                db.get_session_quests(session_id, status="Available") or []
            )
            for q in quests:
                if len(rumor_entries) >= 2:
                    break
                qid = str(q.get("quest_id") or "").strip()
                if not qid:
                    continue
                q_title = str(q.get("title") or "an ongoing matter").strip()
                wp = db.get_active_waypoint(session_id, qid, None)
                if not wp and isinstance(q.get("sub_objectives"), list):
                    for so in q["sub_objectives"]:
                        if isinstance(so, dict) and not so.get("completed") and so.get("id") is not None:
                            wp = db.get_active_waypoint(session_id, qid, so["id"])
                            if wp:
                                break
                t_loc = str((wp or {}).get("target_location") or "").strip()
                t_npc = str((wp or {}).get("target_npc") or q.get("target_npc") or "").strip()
                if t_npc and t_loc:
                    r_txt = f"Word around here is {t_npc} was recently spotted near {t_loc} regarding {q_title}."
                elif t_loc:
                    r_txt = f"Locals keep whispering about unusual activity around {t_loc} tied to {q_title}."
                elif t_npc:
                    r_txt = f"People have been asking quiet questions about {t_npc} and {q_title}."
                else:
                    obj_txt = str(q.get("objective") or q_title).strip().rstrip(".")
                    r_txt = f"Have you heard about {q_title}? Folks say someone needs to {obj_txt[:120].lower()}."
                if r_txt.lower() not in seen_texts:
                    seen_texts.add(r_txt.lower())
                    rumor_entries.append({
                        "text": r_txt[:300],
                        "revealed": False,
                        "linked_quest_id": qid,
                        "linked_npc": t_npc,
                        "linked_location": t_loc,
                    })
        except Exception:
            pass

        if len(rumor_entries) < 3:
            try:
                from mechanics.world.locations.pathfinding import is_node_hidden
                nodes = db.get_session_world_nodes(session_id) or []
                node_by_id = {n.get("node_id"): n for n in nodes if isinstance(n, dict)}
                for n in nodes:
                    if len(rumor_entries) >= 3:
                        break
                    if not isinstance(n, dict) or not is_node_hidden(n):
                        continue
                    nid = str(n.get("node_id") or "").strip()
                    nname = str(n.get("name") or "").strip()
                    if not nid or not nname:
                        continue
                    if nid.startswith(("sub_kitsune_", "sub_bunian_")):
                        continue
                    if nid in ("loc_hidden_kitsune_village", "loc_hidden_bunian_village"):
                        thresh_id = "loc_et_fox_torii_tunnel" if nid == "loc_hidden_kitsune_village" else "loc_bunian_threshold_glade"
                        r_txt = (
                            "Pilgrims swear that at dusk, the vermilion torii behind the Eastern Grand Temple shimmer with blue fox-fire when a brass shrine bell rings."
                            if nid == "loc_hidden_kitsune_village"
                            else "Hikers near the Mist-Veiled Banyan Glade claim cempaka blossoms drift out of thin air when a reed serunai echoes at twilight."
                        )
                        if r_txt.lower() not in seen_texts:
                            seen_texts.add(r_txt.lower())
                            rumor_entries.append({
                                "text": r_txt[:300],
                                "revealed": False,
                                "linked_node_id": thresh_id,
                                "linked_location": nname,
                            })
                        continue
                    parent_obj = node_by_id.get(n.get("parent_id")) or {}
                    p_name = str(parent_obj.get("name") or "nearby").strip()
                    r_txt = f"Not many outsiders know this, but there's a hidden passage to {nname} tucked away near {p_name}."
                    if r_txt.lower() not in seen_texts:
                        seen_texts.add(r_txt.lower())
                        rumor_entries.append({
                            "text": r_txt[:300],
                            "revealed": False,
                            "linked_node_id": nid,
                            "linked_location": nname,
                        })
            except Exception:
                pass

        if len(rumor_entries) < 3:
            try:
                world_locals = db.get_world_roster(session_id, include_legacy_rosters=False) or []
                active_locals = [
                    r for r in world_locals
                    if str(r.get("staff_status") or "active").lower() == "active"
                    and str(r.get("origin") or "") in ("roaming_citizen", "district_merchant", "civic_staff", "roaming_merchant", "campus_seed")
                    and str(r.get("name") or "").strip()
                ]
                if active_locals:
                    curr_day_r, _, _ = db.get_session_time(session_id)
                    picked_r = active_locals[(int(curr_day_r or 1) * 7 + len(rumor_entries)) % len(active_locals)]
                    p_name = str(picked_r.get("name") or "").strip()
                    p_role = str(picked_r.get("role") or "local").strip()
                    p_node_id = str(picked_r.get("workplace_node_id") or "").strip()
                    p_node_obj = db.get_world_node(session_id, p_node_id) if p_node_id else None
                    p_loc_lbl = str((p_node_obj or {}).get("name") or p_node_id.replace("loc_", "").replace("_", " ").title() or "downtown").strip()
                    r_txt = f"Word from regulars: {p_name} ({p_role}) mentioned heavy foot traffic around {p_loc_lbl} earlier today."
                    if r_txt.lower() not in seen_texts:
                        seen_texts.add(r_txt.lower())
                        rumor_entries.append({"text": r_txt[:300], "revealed": False})
            except Exception:
                pass

    for raw_r in (fallback_rumors or []):
        if len(rumor_entries) >= 3:
            break
        txt = str(raw_r.get("text") if isinstance(raw_r, dict) else raw_r or "").strip()[:300]
        if txt and txt.lower() not in seen_texts:
            seen_texts.add(txt.lower())
            rumor_entries.append({"text": txt, "revealed": False})

    while len(rumor_entries) < 3:
        amb = "Business has been steady lately, though everyone's keeping a close eye on local affairs."
        if len(rumor_entries) == 1:
            amb = "Regulars say supplies have been tighter than usual this week."
        elif len(rumor_entries) == 2:
            amb = "The merchant has nothing more to share on that front."
        rumor_entries.append({"text": amb, "revealed": False})

    return rumor_entries[:3]


_ALLOWED_MERCHANT_ENCOUNTER_REASONS: frozenset[str] = frozenset({
    "roaming_merchant",
    "world_event_bypass",
    "kiosk_bypass",
    "active_staff",
    "replacement_hired",
    "legacy_no_graph",
})


def apply_merchant_encounter_result(session_id: int, encounter: dict | list | None) -> dict:
    session = db.get_session_meta(session_id) if session_id else None
    prev_merchant_raw: str | None = None
    prev_merchant_dict: dict | None = None
    if session_id:
        hit_m, cached_m = db.uow_cache_get(("session_merchant_json", int(session_id)))
        if hit_m:
            raw_m = cached_m
        else:
            with db.get_conn() as conn:
                m_row = conn.execute("SELECT merchant_json FROM sessions WHERE id=?", (session_id,)).fetchone()
                raw_m = (m_row["merchant_json"] if m_row and m_row["merchant_json"] else "{}")
                db.uow_cache_set(("session_merchant_json", int(session_id)), raw_m, conn=conn)
        if raw_m:
            prev_merchant_raw = raw_m if isinstance(raw_m, str) else json.dumps(raw_m)
            try:
                parsed_m = json.loads(prev_merchant_raw)
                if isinstance(parsed_m, dict):
                    prev_merchant_dict = parsed_m
            except Exception:
                prev_merchant_dict = None
    merchant = dict(prev_merchant_dict) if prev_merchant_dict else {"available": False, "flavor_name": "", "tier": 1, "inventory": []}
    if isinstance(encounter, list):
        encounter = encounter[0] if encounter and isinstance(encounter[0], dict) else {}
    elif not isinstance(encounter, dict):
        encounter = {}

    present = bool(encounter.get("present"))
    scen_key = session.get("scenario", "") if session else ""
    from mechanics.world.locations import is_school_scenario, location_has_merchant_shop
    from mechanics.world.venues.venue_seeder import evaluate_shop_staff_availability, heal_stale_civic_hq_staff

    if session_id and session:
        heal_stale_civic_hq_staff(session_id, scen_key=scen_key)

    if not session or is_school_scenario(scen_key):
        present = False  # In high school settings, never spawn random wandering roadside merchants
    elif present and not scenario_data.is_mechanic_enabled(scen_key, "merchant_encounters"):
        present = False
    elif present:
        cur_loc = str(session.get("current_location") or "").strip()
        cur_day = int(session.get("current_day") or 1)
        cur_min = int(session.get("current_minute") if session.get("current_minute") is not None else 480)
        turn_no = int(session.get("turn_count") or 0)
        avail = evaluate_shop_staff_availability(
            session_id,
            location_str=cur_loc,
            merchant_type="",
            scen_key=scen_key,
            current_day=cur_day,
            current_minute=cur_min,
            turn_number=turn_no,
        )
        reason = str(avail.get("reason") or "")
        if not avail.get("available") or reason not in _ALLOWED_MERCHANT_ENCOUNTER_REASONS:
            present = False
        elif reason == "legacy_no_graph" and not location_has_merchant_shop(cur_loc, scen_key=scen_key):
            present = False
        elif reason == "roaming_merchant":
            present_names = {
                str(n.get("name") or "").strip().lower()
                for n in (session.get("current_npcs") or [])
                if isinstance(n, dict) and n.get("name")
            } | {
                str(n).strip().lower()
                for n in (session.get("current_npcs") or [])
                if isinstance(n, str) and n.strip()
            }
            if present_names:
                enc_name = str(encounter.get("name") or "").strip().lower()
                staff_name = str((avail.get("staff_npc") or {}).get("name") or "").strip().lower()
                if enc_name not in present_names and staff_name not in present_names:
                    present = False

    merchant["available"] = present
    merchant["active"] = False
    merchant["is_phone_shop"] = False
    merchant["is_faction_quartermaster"] = False
    merchant["flavor_name"] = encounter.get("name", "") if present else ""
    merchant["flavor_description"] = encounter.get("description", "") if present else ""
    new_merchant_json = json.dumps(merchant)
    if new_merchant_json != prev_merchant_raw and (prev_merchant_dict is None or merchant != prev_merchant_dict):
        db.save_merchant_state(session_id, merchant)
    return merchant
