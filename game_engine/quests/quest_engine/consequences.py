"""Quest approach side-effects, failure fallout, expiration, bounty eligibility, and suspect evidence extraction.

Belongs here: approach consequences, strike/failure handling, retaliation triggers, deadline expiration, bounty slot caps/forfeit, and defeated-suspect evidence extraction.
Does not belong here: story quest generation (`story_generation.py`) or pre-turn savepoint orchestration (`pre_turn.py`).
"""
from __future__ import annotations

import re
import time

import db
from content import scenario_data
from mechanics.world.locations import is_school_scenario
from .items_comms import send_quest_comms_message


def apply_quest_approach_effects(
    session_id: int,
    quest: dict,
    waypoint: dict,
    approach: str,
    gold_cost: int,
    party_user_ids: list[int],
    sub_obj: dict = None,
    session: dict = None,
) -> dict:
    """
    Applies approach-specific deterministic side-effects (Buyout/Bribe gold deduction,
    Spare/Fake-Death contact & lorebook updates, or Counter-Offer Betrayal).
    Returns dict with optional 'directive', 'terminated_by_betrayal', etc.
    """
    from mechanics.narrative.quests.blueprints import calculate_quest_buyout_cost
    app = (approach or "").lower()
    qid = quest.get("quest_id", "")
    lead_uid = party_user_ids[0] if party_user_ids else 1

    # 1. Gold Buyout / Bribery
    if app == "buyout_bribe" or "[buyout / bribe" in str(waypoint.get("stage_label", "")).lower():
        cost = gold_cost if gold_cost > 0 else calculate_quest_buyout_cost(quest)
        db.apply_hp_mp_delta(lead_uid, gold_delta=-cost, session_id=session_id)
        db.set_quest_resolution_approach(session_id, qid, "bought_or_bribed")
        stage_desc = waypoint.get("stage_label") or "objective"
        return {
            "directive": f"[MANDATORY QUEST BUYOUT RESOLUTION]: The player paid {cost} Gold to resolve stage '{stage_desc}' of '{quest.get('title')}' via buyout/bribery without risk."
        }

    # 2. Spare & Fake Death
    elif app == "spare_deceive" or "[spare & fake death]" in str(waypoint.get("stage_label", "")).lower():
        db.set_quest_resolution_approach(session_id, qid, "spared_deception")
        target_npc = waypoint.get("target_npc") or quest.get("target_npc") or ""
        if target_npc:
            try:
                db.upsert_lorebook_entity(session_id=session_id, entity_type="person", name=target_npc, status="disappeared")
            except Exception:
                pass
            try:
                db.update_relationship_score(session_id, target_npc, delta_score=15)
            except Exception:
                pass
        target_disp = target_npc or "the target"
        return {
            "directive": f"[MANDATORY SPARE & DECEIVE RESOLUTION]: The player spared {target_disp}, convinced them to vanish into hiding, and secured staged proof of elimination for '{quest.get('title')}'!"
        }

    # 3. Accept Counter-Offer / Betray Client
    elif app == "counter_offer" or "[accept counter-offer]" in str(waypoint.get("stage_label", "")).lower():
        betrayal_gold = int(round(int(quest.get("reward_gold") or 30) * 1.5))
        for uid in (party_user_ids or [lead_uid]):
            db.apply_hp_mp_delta(uid, gold_delta=betrayal_gold, session_id=session_id)
        target_npc = waypoint.get("target_npc") or quest.get("target_npc") or ""
        if target_npc:
            try:
                db.update_relationship_score(session_id, target_npc, delta_score=15)
            except Exception:
                pass
        # Phase 4 Rival Faction Ripple (+5 rep with rival factions when betraying sponsoring faction):
        q_notes = str(quest.get("quest_notes") or "")
        riv_ids = []
        for rm in re.finditer(r'rival_faction:\s*([A-Za-z0-9_-]+)', q_notes, re.IGNORECASE):
            r_val = rm.group(1).strip()
            if r_val and r_val not in riv_ids:
                riv_ids.append(r_val)
        fac_match = re.search(r'(?:^|\||\n)\s*faction:\s*([A-Za-z0-9_-]+)', q_notes, re.IGNORECASE)
        sponsor_fac_id = fac_match.group(1).strip() if fac_match else ""
        if sponsor_fac_id:
            try:
                s_fac = db.get_faction(session_id, sponsor_fac_id)
                if s_fac and s_fac.get("rival_faction_ids"):
                    for r in s_fac["rival_faction_ids"]:
                        if r and str(r).strip() not in riv_ids:
                            riv_ids.append(str(r).strip())
            except Exception:
                pass
        for rid in riv_ids:
            if rid and rid != sponsor_fac_id:
                try:
                    db.upsert_faction(session_id, rid, delta_score=5, notes=f"Betrayed rival operation '{quest.get('title')}'")
                except Exception:
                    pass
        apply_quest_failure_consequences(session_id, quest, party_user_ids, reason="betrayed_client", session=session)
        client_disp = quest.get("client_npc") or "the client"
        return {
            "terminated_by_betrayal": True,
            "betrayal_gold": betrayal_gold,
            "directive": f"[MANDATORY TARGET COUNTER-OFFER ACCEPTED]: The player betrayed {client_disp} and allied with {target_npc or 'the target'} for {betrayal_gold} Gold! The contract is voided and {client_disp} is enraged."
        }

    # 4. Companion Assist
    elif app == "companion_assist" or "[companion assist" in str(waypoint.get("stage_label", "")).lower():
        from mechanics.world.waypoints.choices import get_active_companion_for_waypoint
        active_comp = get_active_companion_for_waypoint(session_id, waypoint)
        if not active_comp:
            all_comps = list(db.get_session_party_npcs(session_id) or []) + list(db.get_temporary_companions(session_id) or [])
            active_comp = all_comps[0] if all_comps else None
        comp_name = (active_comp.get("name") if isinstance(active_comp, dict) else None) or "Companion"
        try:
            db.update_relationship_score(session_id, comp_name, delta_score=3)
        except Exception:
            pass
        return {
            "handled": True,
            "companion_assisted": True,
            "companion_name": comp_name,
            "directive": f"[MANDATORY COMPANION ASSIST]: {comp_name} actively assisted with their specialized expertise to resolve this stage smoothly (+3 Affinity with {comp_name})!",
        }

    # 5. Breakthrough Leverage
    elif app == "breakthrough_leverage" or "[breakthrough leverage]" in str(waypoint.get("stage_label", "")).lower():
        db.set_quest_resolution_approach(session_id, qid, "breakthrough_leverage")
        target_npc = waypoint.get("target_npc") or quest.get("target_npc") or "the target"
        return {
            "handled": True,
            "breakthrough_leveraged": True,
            "directive": f"[MANDATORY BREAKTHROUGH LEVERAGE]: The player confronted {target_npc} with undeniable deductions synthesized from the caseboard, shattering their resistance!",
        }

    # 6. Anomalous Incursions: Out-of-Combat Non-Hostile Entity Containment & Stage 1 Dossier Reveal
    try:
        sess_chk = session if isinstance(session, dict) else (db.get_session(session_id) or {})
        scen_chk = str(sess_chk.get("scenario") or "fantasy")
        if scenario_data.is_anomalous_incursions_scenario(scen_chk):
            from mechanics.world.events.anomalous import (
                is_non_hostile_entity_containment_waypoint,
                extract_non_hostile_entity_name,
                record_contained_anomaly_to_vault_log,
                refund_trick_tax_gold_on_containment,
                reveal_anomaly_dossier,
                handle_secured_object_anomaly_conversion,
            )
            from mechanics.world.anomalies.anomaly_engine import parse_blueprint_from_notes
            so_id_val = waypoint.get("sub_obj_id") if isinstance(waypoint, dict) and waypoint.get("sub_obj_id") is not None else (sub_obj.get("id") if isinstance(sub_obj, dict) else None)
            all_wps_chk = db.get_quest_waypoints(session_id, qid, so_id_val) or []
            wp_stage_idx = int((waypoint or {}).get("stage_index", 1) or 1)
            q_notes_str = str(quest.get("quest_notes") or "")
            if ("anomaly_bp:" in q_notes_str or "anomaly_blueprint:" in q_notes_str) and "dossier_revealed:1" not in q_notes_str:
                reveal_anomaly_dossier(session_id, quest_id=qid)

            if app in ("nh_persuade", "nh_calm", "nh_outwit", "nh_environment", "folklore_offering_rite") or is_non_hostile_entity_containment_waypoint(waypoint, all_wps=all_wps_chk, sub_obj=sub_obj, quest=quest):
                from db.quests import append_quest_note_flag_in_db
                from mechanics.world.folklore.folklore_mechanics import consume_folklore_offering_item, find_matching_offering_in_inventory
                ent_nm = extract_non_hostile_entity_name(quest, sub_obj)
                method_map = {
                    "nh_persuade": "Persuaded & Contained Willingly",
                    "nh_calm": "Calmed & Sealed Non-Lethally",
                    "nh_outwit": "Outwitted into Containment Snare",
                    "nh_environment": "Cornered via Environmental Containment",
                }
                loc_str = str(sess_chk.get("current_location") or quest.get("client_location") or "Metropolitan Grid")
                bp_q = parse_blueprint_from_notes(q_notes_str)
                if app == "folklore_offering_rite":
                    off_m = find_matching_offering_in_inventory(lead_uid, bp_q)
                    if off_m:
                        consume_folklore_offering_item(lead_uid, off_m["item_name"])
                        method_map["folklore_offering_rite"] = f"Appeased via Folklore Offering ({off_m['item_name']})"
                    else:
                        method_map["folklore_offering_rite"] = "Appeased via Folklore Offering"
                method_str = method_map.get(app, "Narrative Field Containment")
                refund_res = refund_trick_tax_gold_on_containment(session_id, lead_uid, quest_id=qid)
                vault_entry = record_contained_anomaly_to_vault_log(
                    session_id=session_id,
                    entity_name=ent_nm,
                    category_tag=(bp_q.get("category_tag") if bp_q else None) or "spatial_warp",
                    subtype="non_hostile_entity",
                    location=loc_str,
                    containment_note=(bp_q.get("containment_note") if bp_q else None) or f"Contained alive during '{quest.get('title', 'Containment Operation')}'.",
                    resolution_method=method_str,
                    user_id=lead_uid,
                    quest_id=qid,
                    sub_obj_id=so_id_val,
                    blueprint=bp_q,
                )
                converted_res = handle_secured_object_anomaly_conversion(
                    session_id=session_id,
                    user_id=lead_uid,
                    blueprint=bp_q,
                    scen_key=scen_chk,
                    entity_name=ent_nm,
                    skip_codex_progress=True,
                )
                secured_key = f"entity_secured_so_{so_id_val}" if so_id_val is not None else "entity_secured"
                append_quest_note_flag_in_db(session_id, qid, secured_key, "1")
                append_quest_note_flag_in_db(session_id, qid, "vault_logged", "1")
                db.set_quest_resolution_approach(session_id, qid, app if app.startswith("nh_") else "non_hostile_contained")
                refund_dir = f" {refund_res['notice']}" if refund_res.get("notice") else ""
                conv_dir = f" {converted_res['notice']}" if converted_res else ""
                return {
                    "handled": True,
                    "entity_contained": True,
                    "trick_tax_refunded": int(refund_res.get("refunded_gold", 0) or 0),
                    "converted_gear": converted_res,
                    "vault_entry": vault_entry,
                    "directive": (
                        f"[MANDATORY NON-HOSTILE CONTAINMENT SUCCESS]: The player successfully contained '{ent_nm}' alive "
                        f"via {method_str} without combat! Narrate sealing it safely into a portable containment unit "
                        f"(logged for {vault_entry['vault_facility']}).{refund_dir}{conv_dir}"
                    ),
                }
    except Exception:
        pass

    return {}


def apply_quest_failure_consequences(
    session_id: int,
    quest: dict,
    party_user_ids: list[int],
    reason: str = "failed_strikes",
    session: dict = None,
) -> dict:
    """
    Applies hard failure to side/faction bounties, including client affinity drop,
    sponsoring faction reputation penalty, and queuing a Delayed Travel Ambush or PeerPulse scandal.
    """
    qid = quest.get("quest_id", "")
    client_npc = quest.get("client_npc") or ""
    lead_uid = party_user_ids[0] if party_user_ids else 1
    if reason == "betrayed_client":
        progress_note = "Failed (Betrayed Client)"
    elif reason == "entity_escaped":
        progress_note = "Failed (Non-Hostile Target Escaped)"
    elif reason == "killed_non_hostile_target":
        progress_note = "Failed (Non-Hostile Target Killed)"
    else:
        progress_note = "Failed (Target Alerted / Escaped)"
    db.fail_quest_and_waypoints(session_id, qid, resolution_approach=reason, progress_note=progress_note)
    dos_fail = db.get_quest_dossier(session_id, qid)
    if dos_fail:
        try:
            eff_turn_fail = int(db.infer_session_turn(session or db.get_session(session_id) or {}))
            prev_status_f = str(quest.get("status") or "Active")
            prev_tier_f = str(dos_fail.get("outcome_tier") or "")
            if prev_status_f != "Failed":
                db.append_dossier_state_event(session_id, qid, eff_turn_fail, "quest_status", prev_status_f, "Failed")
            if prev_tier_f != "failure":
                db.append_dossier_state_event(session_id, qid, eff_turn_fail, "outcome_tier", prev_tier_f, "failure")
            db.upsert_quest_dossier(session_id, qid, engaged_flag=1, outcome_tier="failure")
        except Exception:
            pass
    if reason in ("entity_escaped", "killed_non_hostile_target"):
        try:
            from mechanics.world.events.anomalous import (
                _prune_anomaly_from_scene_npcs,
                extract_non_hostile_entity_name,
                get_blueprint_alias_names,
            )
            from mechanics.world.anomalies.anomaly_engine import parse_blueprint_from_notes
            _fail_bp = parse_blueprint_from_notes(str(quest.get("quest_notes") or "")) or {}
            _fail_names = get_blueprint_alias_names(_fail_bp, extract_non_hostile_entity_name(quest))
            _prune_anomaly_from_scene_npcs(
                session_id,
                _fail_names[0] if _fail_names else "",
                extra_names=_fail_names[1:],
                session=session,
                persist_db=True,
            )
        except Exception:
            pass

    # Client Affinity fallout
    if client_npc:
        client_delta = -15 if reason == "betrayed_client" else -10
        try:
            db.update_relationship_score(session_id, client_npc, delta_score=client_delta)
        except Exception:
            pass

    # Sponsoring Faction Reputation fallout
    q_notes = str(quest.get("quest_notes") or "")
    fac_match = re.search(r'faction:\s*(?:faction:)?([A-Za-z0-9_-]+)', q_notes, re.IGNORECASE)
    fac_id = fac_match.group(1) if fac_match else ""
    if fac_id:
        fac_norm = fac_id.lower()
        fac_spaced = fac_norm.replace("_", " ")
        try:
            with db.get_conn() as conn:
                conn.execute(
                    """UPDATE factions 
                       SET reputation_score = MAX(-100, MIN(100, reputation_score - 15)), updated_at=? 
                       WHERE session_id=? AND (faction_id=? OR faction_id=? OR lower(name)=? OR lower(name)=?)""",
                    (time.time(), session_id, fac_norm, fac_spaced, fac_norm, fac_spaced)
                )
        except Exception:
            pass

    sess_eff = session if isinstance(session, dict) else (db.get_session(session_id) or {})
    scen = str(sess_eff.get("scenario") or "fantasy")

    # Anomalous Incursions Mandatory Daily Bounty failure penalty (-15 Promotion Rep, guarded against midnight double-penalty)
    promotion_penalty_notice = ""
    try:
        if scenario_data.is_anomalous_incursions_scenario(scen) and (
            "mandatory_daily:1" in q_notes or str(qid).upper().startswith("MAND-")
        ):
            from mechanics.social.factions.factions_engine import (
                get_anomalous_faction_state,
                save_anomalous_faction_state,
                update_agent_promotion_reputation,
            )
            fac_st = get_anomalous_faction_state(session_id, user_id=lead_uid)
            if str(fac_st.get("faction_archetype_key") or "public_agency") != "freelancer" and not fac_st.get("mandatory_bounty_penalized_today", False):
                promo_res = update_agent_promotion_reputation(
                    session_id=session_id,
                    delta_rep=-15,
                    reason=f"Failed Mandatory Daily Dispatch '{quest.get('title', 'Mandatory Bounty')}'",
                    is_missed_mandatory=True,
                    user_id=lead_uid,
                )
                fac_st = promo_res.get("state") or get_anomalous_faction_state(session_id, user_id=lead_uid)
                fac_st["mandatory_bounty_penalized_today"] = True
                save_anomalous_faction_state(session_id, fac_st, user_id=lead_uid)
                promotion_penalty_notice = str(promo_res.get("message") or "")
    except Exception:
        pass

    # Delayed Travel Ambush for combat/criminal blueprints (skip for non-hostile anomaly escape/kill)
    bp = quest.get("blueprint_id") or ""
    if reason not in ("entity_escaped", "killed_non_hostile_target") and bp in ("NEUTRALIZATION", "HEIST_INFILTRATION", "CONTEST_RIVALRY", "EXPLORATION_HAZARD", ""):
        cur_loc = (sess_eff.get("current_location") if sess_eff else "") or ""
        enemy_name = f"{client_npc}'s Enforcer" if (reason == "betrayed_client" and client_npc) else (quest.get("target_npc") or "Vengeful Mercenary")
        retaliation_data = {
            "quest_id": qid,
            "quest_title": quest.get("title", "Bounty"),
            "reason": reason,
            "origin_location": cur_loc,
            "enemy_name": enemy_name,
            "enemy_role": "Mercenary / Bounty Hunter",
        }
        if session is not None:
            session["pending_retaliation"] = retaliation_data
        try:
            db.update_session(session_id, extra={"pending_retaliation": retaliation_data})
        except Exception:
            pass

    # PeerPulse Scandal for Social or School scenarios
    try:
        is_school = is_school_scenario(scen)
    except Exception:
        is_school = False
    if bp == "SOCIAL_MANIPULATION" or is_school:
        try:
            scandal_post = {
                "author_name": "Campus Gossip",
                "author_handle": "@CampusSpill",
                "content": f"Word on the street is someone completely botched their promise on '{quest.get('title')}'... embarrassing!",
                "tag": "#Scandal",
                "clue_hook": quest.get("title", ""),
                "time_ago": "Just now",
            }
            db.save_gossip_feed(session_id, [scandal_post])
        except Exception:
            pass

    promo_dir = f" {promotion_penalty_notice}" if promotion_penalty_notice else ""
    res_payload = {
        "failed": True,
        "reason": reason,
        "directive": f"[MANDATORY QUEST FAILURE & FALLOUT]: Quest '{quest.get('title')}' has FAILED ({reason}).{promo_dir} Narrate the consequences and strained relations vividly.",
    }
    if promotion_penalty_notice:
        res_payload["promotion_penalty_notice"] = promotion_penalty_notice
    return res_payload


def handle_failed_quest_skill_check(
    session_id: int,
    quest: dict,
    waypoint: dict,
    check_result_tier: str,
    party_user_ids: list[int],
    sub_obj: dict = None,
    session: dict = None,
    approach: str = "",
) -> dict | None:
    """
    Delegates quest skill check failure handling to `resolve_quest_approach_failure`
    (Approach Burn + Engaged Alert Meter for compiled `QuestDossier` quests, with
    Stage-1 immunity, Companion Rescue Shield, Anomalous containment branching, and
    legacy 2-strike compatibility).
    """
    from game_engine.quests.quest_turn_resolver import resolve_quest_approach_failure
    eff_appr = str(approach or waypoint.get("approach") or waypoint.get("stat") or "CHECK")
    return resolve_quest_approach_failure(
        session_id=session_id,
        quest=quest,
        waypoint=waypoint,
        approach=eff_appr,
        check_result_tier=check_result_tier,
        party_user_ids=party_user_ids,
        sub_obj=sub_obj,
        session=session,
    )


def trigger_pending_retaliation_if_eligible(
    session_id: int,
    current_location: str,
    session: dict = None,
) -> dict | None:
    """
    Checks if a pending retaliation ambush is scheduled and the player has traveled
    to a non-safe location away from the origin location.
    """
    if not session or not current_location:
        return None
    retaliation = session.get("pending_retaliation")
    if not retaliation or not isinstance(retaliation, dict):
        return None
    origin = retaliation.get("origin_location", "")
    if origin and current_location.strip().lower() == origin.strip().lower():
        return None
    safe_words = ("bedroom", "dorm", "quarters", "apartment", "sanctuary", "infirmary", "inn room")
    if any(sw in current_location.lower() for sw in safe_words):
        return None

    enemy_name = retaliation.get("enemy_name") or "Vengeful Mercenary"
    ambush_enemy = {
        "name": enemy_name,
        "enemy_name": enemy_name,
        "hp": 35,
        "max_hp": 35,
        "attack": 8,
        "defense": 4,
        "role": retaliation.get("enemy_role") or "Ambush Mercenary",
        "description": f"A hostile tracker sent in retaliation for the contract '{retaliation.get('quest_title')}'.",
        "is_retaliation_ambush": True,
    }
    nearby = list(session.get("nearby_enemies") or [])
    nearby.append(ambush_enemy)
    session["nearby_enemies"] = nearby
    session["pending_retaliation"] = None
    try:
        db.update_session(session_id, nearby_enemies=nearby, extra={"pending_retaliation": None})
    except Exception:
        pass

    return {
        "enemy_name": enemy_name,
        "quest_title": retaliation.get("quest_title", ""),
        "directive": f"[MANDATORY RETALIATION AMBUSH]: {enemy_name} ambushes the player at {current_location} in retaliation for '{retaliation.get('quest_title')}'! Narrate the surprise attack vividly."
    }


def is_quest_in_turn_in_grace_period(session_id: int, quest: dict | str) -> bool:
    """
    Returns True if the quest has reached its final Client Turn-In stage (Stage >= 3 or final stage
    targeting the client / delivery), freezing the deadline timer so it can never expire while turning in.
    """
    if isinstance(quest, str):
        qid = quest
        quest = db.get_quest_by_id(session_id, qid) or {}
    else:
        qid = (quest or {}).get("quest_id", "")
    all_wps = db.get_quest_waypoints(session_id, qid, None) or []
    active_wp = db.get_active_waypoint(session_id, qid, None)
    if not active_wp or len(all_wps) < 2:
        return False
    max_stage = max(int(w.get("stage_index", 1)) for w in all_wps)
    curr_stage = int(active_wp.get("stage_index", 1))
    if curr_stage < max_stage:
        return False
    lbl_low = str(active_wp.get("stage_label") or "").lower()
    client_npc = str(quest.get("client_npc") or "").strip().lower()
    wp_npc = str(active_wp.get("target_npc") or "").strip().lower()
    if client_npc and wp_npc == client_npc:
        return True
    if any(w in lbl_low for w in ("turn in", "deliver", "report", "hand over", "return to", "claim", "confirm")):
        return True
    if curr_stage >= 3:
        return True
    return False


def check_and_expire_overdue_quests(
    session_id: int,
    party_user_ids: list[int] = None,
    session: dict = None,
) -> dict:
    """
    Sweeps active non-story quests for expired deadlines.
    - Respects the Stage 3 Client Turn-In Grace Rule (never expires on the turn-in stage).
    - Applies Rival Claim / Expired Contract mild fallout (-5 client affinity, -5 faction rep, no ambush).
    - Tags quests within 24 hours of deadline with '[⏰ <24h Left]'.
    """
    if not session_id:
        return {"expired_quests": [], "directives": []}

    curr_day, curr_min, _ = db.get_session_time(session_id)
    active_quests = db.get_session_quests(session_id, status="Active", resolve_schedule=False) or []
    expired_quests = []
    directives = []

    for q in active_quests:
        if q.get("is_story_quest"):
            continue
        d_day = q.get("deadline_day")
        if d_day is None:
            continue
        d_day = int(d_day)
        d_min = int(q.get("deadline_minute") if q.get("deadline_minute") is not None else 1200)
        qid = q.get("quest_id", "")

        # Stage 3 Client Turn-In Grace Rule
        if is_quest_in_turn_in_grace_period(session_id, q):
            continue

        is_expired = (curr_day > d_day) or (curr_day == d_day and curr_min >= d_min)
        if is_expired:
            db.expire_quest_and_waypoints(session_id, qid)
            dos_exp = db.get_quest_dossier(session_id, qid)
            if dos_exp:
                try:
                    eff_turn_exp = int(db.infer_session_turn(session or db.get_session(session_id) or {}))
                    prev_status_e = str(q.get("status") or "Active")
                    prev_tier_e = str(dos_exp.get("outcome_tier") or "")
                    if prev_status_e != "Failed":
                        db.append_dossier_state_event(session_id, qid, eff_turn_exp, "quest_status", prev_status_e, "Failed")
                    if prev_tier_e != "failure":
                        db.append_dossier_state_event(session_id, qid, eff_turn_exp, "outcome_tier", prev_tier_e, "failure")
                    db.upsert_quest_dossier(session_id, qid, engaged_flag=1, outcome_tier="failure")
                except Exception:
                    pass
            is_fest_expired = (
                str(qid or "").strip().upper().startswith("FEST-")
                or "festival_bounty:1" in str(q.get("quest_notes") or "").lower()
            )
            client_npc = q.get("client_npc") or ""
            if client_npc and not is_fest_expired:
                try:
                    db.update_relationship_score(session_id, client_npc, delta_score=-5)
                except Exception:
                    pass
            q_notes = str(q.get("quest_notes") or "")
            fac_match = re.search(r'faction:\s*(?:faction:)?([A-Za-z0-9_\-\s]+?)(?:\||,|$|\n)', q_notes, re.IGNORECASE)
            fac_id = fac_match.group(1).strip() if fac_match else ""
            if not fac_id:
                fac_id = str(q.get("target_faction") or "").strip()
            if fac_id and not is_fest_expired:
                fac_norm = fac_id.lower().replace(" ", "_")
                fac_spaced = fac_id.lower().replace("_", " ")
                try:
                    with db.get_conn() as conn:
                        conn.execute(
                            """UPDATE factions
                               SET reputation_score = MAX(-100, MIN(100, reputation_score - 5)), updated_at=?
                               WHERE session_id=? AND (faction_id=? OR faction_id=? OR lower(name)=? OR lower(name)=?)""",
                            (time.time(), session_id, fac_norm, fac_spaced, fac_norm, fac_spaced)
                        )
                except Exception:
                    pass
            expired_quests.append(qid)
            if is_fest_expired:
                directives.append(
                    f"[FESTIVAL COMMISSION CONCLUDED]: The aftermath window for '{q.get('title')}' has ended with the festival; the contract closed quietly."
                )
            else:
                directives.append(
                    f"[QUEST CONTRACT EXPIRED]: The deadline for '{q.get('title')}' has expired! A rival mercenary company claimed the target. Mild standing penalty applied (-5 affinity/reputation)."
                )
        else:
            # Check if within 24 hours (1440 mins)
            mins_remaining = (d_day - curr_day) * 1440 + (d_min - curr_min)
            if 0 < mins_remaining <= 1440:
                prog = str(q.get("progress") or "")
                if "[⏰ <24h Left]" not in prog:
                    new_prog = f"{prog} [⏰ <24h Left]".strip()
                    with db.get_conn() as conn:
                        conn.execute(
                            "UPDATE quests SET progress=?, updated_at=? WHERE session_id=? AND quest_id=?",
                            (new_prog, time.time(), session_id, qid)
                        )
                # Phase 4 Comms: Send 24h deadline reminder warning DM
                from mechanics.narrative.quests.blueprints import has_quest_note_flag
                from db.quests import append_quest_note_flag_in_db
                q_notes = str(q.get("quest_notes") or "")
                if not has_quest_note_flag(q_notes, "deadline_dm_sent"):
                    append_quest_note_flag_in_db(session_id, qid, "deadline_dm_sent", "1")
                    sender = q.get("client_npc") or "Guild Registry"
                    scen = (session.get("scenario") if session else "") or "fantasy"
                    dm_dir = send_quest_comms_message(
                        session_id=session_id,
                        sender_npc_id=sender,
                        msg_type="deadline_24h_warning",
                        quest_title=q.get("title", "Bounty"),
                        scen_key=scen,
                    )
                    if dm_dir:
                        directives.append(dm_dir)

    return {
        "expired_quests": expired_quests,
        "expired_quest_ids": expired_quests,
        "directives": directives,
    }


def forfeit_side_bounty(
    session_id: int,
    quest_id: str,
    party_user_ids: list[int] = None,
    user_id: int | None = None,
) -> dict:
    """
    Delegates side-bounty forfeit/abandonment to `quest_lifecycle.forfeit_side_bounty`
    (enforcing Co-op Host Guard and Commitment Point-of-No-Return anti-cheese rules).
    """
    from game_engine.quests.quest_lifecycle import forfeit_side_bounty as _lifecycle_forfeit

    q = db.get_quest_by_id(session_id, quest_id) or {}
    client_npc = q.get("client_npc") or ""
    res = _lifecycle_forfeit(
        session_id=session_id,
        quest_id=quest_id,
        party_user_ids=party_user_ids,
        user_id=user_id,
    )
    if res.get("success"):
        res.setdefault("quest_id", quest_id)
        res.setdefault("title", q.get("title", "Bounty"))
        res.setdefault("client_affinity_delta", -5 if res.get("status") == "Abandoned" else -15)
        res.setdefault(
            "directive",
            f"[SIDE BOUNTY FORFEITED]: The contract '{q.get('title', 'Bounty')}' was {str(res.get('status', 'Abandoned')).lower()}."
            if res.get("status") != "Abandoned"
            else f"[SIDE BOUNTY FORFEITED]: The contract '{q.get('title', 'Bounty')}' was abandoned (-5 Affinity with {client_npc or 'the client'}).",
        )
    return res


def can_accept_festival_bounty(session_id: int) -> bool:
    """Checks if session is below the max active festival bounties concurrency cap of 2."""
    active_fest = [
        q for q in (db.get_session_quests(session_id, status="Active") or [])
        if str(q.get("quest_id") or "").upper().startswith("FEST-")
        or "festival_bounty:1" in str(q.get("quest_notes") or "").lower()
    ]
    return len(active_fest) < 2


def can_accept_side_bounty(session_id: int, quest: dict | None = None) -> bool:
    """Checks if session is below the max active side bounties concurrency cap of 3 (exempting mandatory dispatches, rumor leads, loyalty quests, Spirit Court commissions, festival bounties, and seasonal Apex contracts)."""
    from mechanics.narrative.quests.festival_bounties import is_seasonal_apex_contract
    from mechanics.narrative.quests.spirit_court_bounties import (
        can_accept_spirit_court_commission,
        is_spirit_court_quest,
    )

    if isinstance(quest, dict):
        if is_spirit_court_quest(quest):
            allowed, _ = can_accept_spirit_court_commission(session_id, quest)
            return allowed
        if is_seasonal_apex_contract(quest):
            return True
        q_notes = str(quest.get("quest_notes") or "")
        q_id = str(quest.get("quest_id") or "").upper()
        if q_id.startswith("FEST-") or "festival_bounty:1" in q_notes.lower():
            return can_accept_festival_bounty(session_id)
        if q_id.startswith("MAND-") or "mandatory_daily:1" in q_notes:
            return True
        if q_id.startswith("RMR-") or "rumor_investigation:1" in q_notes:
            return True
        if q_id.startswith("MNR-") or "minor_bounty:1" in q_notes:
            return True
        if q_id.startswith("CLR-") or "loyalty_quest:1" in q_notes:
            return True
    active_bounties = [
        q for q in (db.get_session_quests(session_id, status="Active") or [])
        if not q.get("is_story_quest")
        and not is_spirit_court_quest(q)
        and not is_seasonal_apex_contract(q)
        and not str(q.get("quest_id") or "").upper().startswith("FEST-")
        and "festival_bounty:1" not in str(q.get("quest_notes") or "").lower()
        and not str(q.get("quest_id") or "").upper().startswith("MAND-")
        and "mandatory_daily:1" not in str(q.get("quest_notes") or "")
        and not str(q.get("quest_id") or "").upper().startswith("RMR-")
        and "rumor_investigation:1" not in str(q.get("quest_notes") or "")
        and not str(q.get("quest_id") or "").upper().startswith("CLR-")
        and "loyalty_quest:1" not in str(q.get("quest_notes") or "")
        and not str(q.get("quest_id") or "").upper().startswith("MNR-")
        and "minor_bounty:1" not in str(q.get("quest_notes") or "")
    ]
    return len(active_bounties) < 3


def can_accept_rumor_investigation(session_id: int) -> bool:
    """Checks if session is below the max active rumor investigations concurrency cap of 2."""
    active_rumors = [
        q for q in (db.get_session_quests(session_id, status="Active") or [])
        if str(q.get("quest_id") or "").upper().startswith("RMR-")
        or "rumor_investigation:1" in str(q.get("quest_notes") or "")
    ]
    return len(active_rumors) < 2


def can_accept_minor_bounty(session_id: int) -> bool:
    """Checks if session is below the max active minor bounties concurrency cap of 2."""
    active_minor = [
        q for q in (db.get_session_quests(session_id, status="Active") or [])
        if str(q.get("quest_id") or "").upper().startswith("MNR-")
        or "minor_bounty:1" in str(q.get("quest_notes") or "")
    ]
    return len(active_minor) < 2


def check_and_extract_defeated_suspect_evidence(session_id: int, defeated_npc_name: str, cur_loc: str = "") -> dict | None:
    """
    Fail-Forward Pocket Evidence Drop per Phase 5 contract A14:
    If an investigation suspect is defeated in combat before formal interrogation,
    extracts their vital evidence from personal effects into session_clues with genre-grounded wording.
    """
    if not session_id or not defeated_npc_name:
        return None
    d_low = defeated_npc_name.strip().lower()
    sess = db.get_session(session_id) or {}
    scen_low = str(sess.get("scenario") or "fantasy").lower()
    if any(k in scen_low for k in ("cyber", "sci", "space", "post_apoc")):
        artifact_desc = "an encrypted datapad and access passkey"
        cat_val = "digital"
    elif any(k in scen_low for k in ("school", "modern", "slice", "anomalous", "academy", "campus")):
        artifact_desc = "a hidden notebook and locker key"
        cat_val = "document"
    else:
        artifact_desc = "a wax-sealed ledger and signet key"
        cat_val = "document"

    active_quests = db.get_session_quests(session_id, status="Active") or []
    for q in active_quests:
        target_npc = str(q.get("target_npc") or "").strip().lower()
        sub_objs = q.get("sub_objectives") or []
        is_suspect = (target_npc and target_npc in d_low) or any(
            isinstance(so, dict) and d_low in str(so.get("text", "")).lower() for so in sub_objs
        ) or (d_low in str(q.get("objective", "")).lower())
        if is_suspect:
            cur_ch = db.get_session_chapter(session_id) or 1
            title = f"Pocket Evidence: {defeated_npc_name}"
            lead_text = f"Recovered from the personal effects of {defeated_npc_name}: {artifact_desc} confirming their involvement in '{q.get('title')}'."
            cid = db.add_session_clue(
                session_id=session_id,
                title=title,
                lead_text=lead_text,
                category=cat_val,
                source_location=cur_loc,
                linked_npc=defeated_npc_name,
                quest_id=q.get("quest_id", ""),
                chapter=cur_ch,
            )
            return {
                "clue_id": cid,
                "title": title,
                "lead_text": lead_text,
                "quest_id": q.get("quest_id", ""),
                "directive": f"[FAIL-FORWARD EVIDENCE RECOVERED]: Vital evidence extracted from {defeated_npc_name}'s personal effects!",
            }
    return None
