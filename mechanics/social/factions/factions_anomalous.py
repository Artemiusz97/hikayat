"""Anomalous faction enlistment, promotion reputation tracking, and operative dossier state.

Belongs here: anomalous faction state read/write, promotion reputation updates, transfers, and dossier summaries.
Does not belong here: static faction specs (`factions_catalog.py`) or contact roster syncing (`factions_rosters.py`).
"""
from __future__ import annotations

from typing import Any, Dict

from content import scenario_data
from .factions_access import (
    get_anomalous_faction_perks_list,
    get_anomalous_promotion_tier_info,
    infer_anomalous_faction_archetype,
    is_school_club_faction,
)
from .factions_catalog import (
    ANOMALOUS_OUTLAW_ARCHETYPES,
    get_anomalous_faction_spec,
    get_anomalous_promotion_tiers_for_archetype,
    get_rank_title,
)
from .factions_rosters import ensure_starter_factions


def get_anomalous_faction_state(
    session_id: int,
    user_id: int | None = None,
    *,
    persist_db: bool = True,
) -> Dict[str, Any]:
    """
    Retrieves or initializes the player's Anomalous Incursions Faction & 5-Tier Promotion Meter state.
    """
    import db
    from mechanics.characters.rosters.origin_mode import is_student_operative

    can_write = bool(persist_db) and not db.is_in_readonly_uow()
    session = db.get_session(session_id) or {}
    scen_key = str(session.get("scenario") or "fantasy")
    if not scenario_data.is_anomalous_incursions_scenario(scen_key):
        return {}

    factions = (
        ensure_starter_factions(session_id, scen_key)
        if can_write
        else (db.get_factions(session_id) or [])
    )
    lookup_uid = user_id or session.get("host_user_id")
    char = db.get_character(lookup_uid, session_id=session_id) if lookup_uid else None
    is_student = is_student_operative(session)
    default_free_title = "Independent Student Operative" if is_student else "Independent Freelancer"

    state = dict(session.get("anomalous_faction_state") or {})
    if not state.get("faction_archetype_key"):
        joined_fid = str((char or {}).get("joined_faction_id") or session.get("starting_faction_id") or "").strip().lower()
        matched_fac = next((f for f in factions if (f.get("faction_id") or "").lower() == joined_fid or infer_anomalous_faction_archetype(f) == joined_fid), None)
        if matched_fac and not is_school_club_faction(matched_fac) and not is_student:
            arch = infer_anomalous_faction_archetype(matched_fac)
            fid = matched_fac["faction_id"]
            fname = matched_fac["name"]
            club_id = ""
            club_name = ""
        elif matched_fac and is_school_club_faction(matched_fac):
            arch = "student_freelancer" if is_student else "freelancer"
            fid = matched_fac["faction_id"]
            fname = matched_fac["name"]
            club_id = matched_fac["faction_id"]
            club_name = matched_fac["name"]
        else:
            if joined_fid in ("freelancer", "student_freelancer", "independent_freelancer") or is_student:
                arch = "student_freelancer" if (is_student or joined_fid == "student_freelancer") else "freelancer"
                fid = ""
                fname = default_free_title
                club_id = ""
                club_name = ""
            else:
                pub_fac = next((f for f in factions if infer_anomalous_faction_archetype(f) == "public_agency"), factions[0] if factions else {})
                arch = "public_agency"
                fid = pub_fac.get("faction_id", "")
                fname = pub_fac.get("name", "Public Containment Bureau")
                club_id = ""
                club_name = ""

        rep = max(0, min(100, int(state.get("promotion_rep", 0) or 0)))
        t_info = get_anomalous_promotion_tier_info(rep, arch)
        state = {
            "faction_archetype_key": arch,
            "joined_faction_id": fid,
            "joined_faction_name": fname,
            "joined_club_id": club_id,
            "joined_club_name": club_name,
            "origin_mode": "student" if is_student else "adult",
            "promotion_rep": rep,
            "promotion_tier": t_info["tier"] if arch not in ("freelancer", "student_freelancer") else 0,
            "promotion_title": t_info["title"] if arch not in ("freelancer", "student_freelancer") else default_free_title,
            "salary_ration_suspended": bool(state.get("salary_ration_suspended", False)),
            "shrine_free_claims_today": int(state.get("shrine_free_claims_today", 0) or 0),
            "shrine_free_max_daily": 3,
            "mandatory_bounty_completed_today": bool(state.get("mandatory_bounty_completed_today", False)),
            "mandatory_bounty_id": str(state.get("mandatory_bounty_id") or ""),
            "last_rollover_day": int(state.get("last_rollover_day", 1) or 1),
        }
        if can_write:
            save_anomalous_faction_state(session_id, state, user_id=lookup_uid)
    else:
        arch = state.get("faction_archetype_key", "public_agency")
        rep = max(0, min(100, int(state.get("promotion_rep", 0) or 0)))
        t_info = get_anomalous_promotion_tier_info(rep, arch)
        state["promotion_rep"] = rep
        state["origin_mode"] = "student" if is_student else "adult"
        state["promotion_tier"] = t_info["tier"] if arch not in ("freelancer", "student_freelancer") else 0
        state["promotion_title"] = t_info["title"] if arch not in ("freelancer", "student_freelancer") else default_free_title
        state.setdefault("shrine_free_max_daily", 3)
        state.setdefault("shrine_free_claims_today", 0)
        state.setdefault("salary_ration_suspended", False)
        state.setdefault("mandatory_bounty_completed_today", False)
    return state


def save_anomalous_faction_state(session_id: int, state: Dict[str, Any], user_id: int | None = None) -> Dict[str, Any]:
    """Persists `anomalous_faction_state` to session extra_json and syncs character membership fields."""
    import db
    from mechanics.characters.rosters.origin_mode import is_student_operative

    session = db.get_session(session_id) or {}
    lookup_uid = user_id or session.get("host_user_id")
    char = db.get_character(lookup_uid, session_id=session_id) if lookup_uid else None
    is_student = is_student_operative(session) or str(state.get("origin_mode") or "").lower() == "student"
    default_free_title = "Independent Student Operative" if is_student else "Independent Freelancer"

    arch = str(state.get("faction_archetype_key") or "public_agency").strip().lower()
    rep = max(0, min(100, int(state.get("promotion_rep", 0) or 0)))
    t_info = get_anomalous_promotion_tier_info(rep, arch)
    state["promotion_rep"] = rep
    if arch in ("freelancer", "student_freelancer"):
        state["promotion_tier"] = 0
        state["promotion_title"] = default_free_title
        club_id = str(state.get("joined_club_id") or "").strip()
        club_name = str(state.get("joined_club_name") or "").strip()
        if club_id:
            state["joined_faction_id"] = club_id
            state["joined_faction_name"] = club_name or default_free_title
        else:
            state["joined_faction_id"] = ""
            state["joined_faction_name"] = default_free_title
    else:
        state["promotion_tier"] = t_info["tier"]
        state["promotion_title"] = t_info["title"]

    db.update_session(session_id, extra={"anomalous_faction_state": state})
    if session_id:
        try:
            db.grant_or_relocate_starter_quarters(int(session_id), "student_freelancer" if is_student else arch)
        except Exception:
            pass
    if char and char.get("id"):
        if arch in ("freelancer", "student_freelancer") and state.get("joined_club_id"):
            c_rank = int(state.get("club_rank") or char.get("faction_rank") or 1)
            c_title = str(state.get("club_title") or char.get("faction_title") or "Member")
            db.set_character_faction_membership(
                char["id"],
                str(state["joined_club_id"]),
                c_rank,
                c_title,
            )
        else:
            db.set_character_faction_membership(
                char["id"],
                state.get("joined_faction_id", ""),
                int(state.get("promotion_tier", 0) or 0),
                state.get("promotion_title", ""),
            )
    return state


def update_agent_promotion_reputation(
    session_id: int,
    delta_rep: int,
    reason: str = "",
    is_mandatory_completion: bool = False,
    is_missed_mandatory: bool = False,
    user_id: int | None = None,
) -> Dict[str, Any]:
    """
    Adjusts the player's 0-100 Agent Promotion Meter in Anomalous Incursions.
    Automatically promotes or demotes across Tiers 1-5, enforces the 0 Rep floor without expulsion,
    and manages the salary/ration suspension flag when missing a mandatory bounty at 0 Rep.
    """
    state = get_anomalous_faction_state(session_id, user_id=user_id)
    if not state or state.get("faction_archetype_key") in ("freelancer", "student_freelancer"):
        return {"changed": False, "state": state, "message": ""}

    old_rep = int(state.get("promotion_rep", 0) or 0)
    old_tier = int(state.get("promotion_tier", 1) or 1)
    old_title = state.get("promotion_title", "Probationary Agent")

    if is_missed_mandatory and old_rep == 0:
        state["salary_ration_suspended"] = True

    arch = str(state.get("faction_archetype_key") or "")
    new_rep = max(0, min(100, old_rep + int(delta_rep or 0)))
    t_info = get_anomalous_promotion_tier_info(new_rep, arch)
    new_tier = t_info["tier"]
    new_title = t_info["title"]

    if is_mandatory_completion or (delta_rep > 0 and is_mandatory_completion):
        state["salary_ration_suspended"] = False
        state["mandatory_bounty_completed_today"] = True

    import db as _db_fac
    sess_row = _db_fac.get_session(session_id) or {}
    turn_now = int(sess_row.get("turn_count", 0) or 0)
    rep_hist = list(state.get("rep_history") or [])
    rep_hist.append({
        "turn": turn_now,
        "delta": int(delta_rep or 0),
        "old_rep": old_rep,
        "new_rep": new_rep,
        "reason": reason,
    })
    state["rep_history"] = rep_hist
    state["promotion_rep"] = new_rep
    state["promotion_tier"] = new_tier
    state["promotion_title"] = new_title
    save_anomalous_faction_state(session_id, state, user_id=user_id)

    promoted = new_tier > old_tier
    demoted = new_tier < old_tier
    msg_parts = [f"Agent Reputation {'+' if delta_rep >= 0 else ''}{delta_rep} ({old_rep} -> {new_rep}/100)"]
    if reason:
        msg_parts.append(f"[{reason}]")
    if promoted:
        msg_parts.append(f"🎖️ PROMOTED to Tier {new_tier}: {new_title}!")
    elif demoted:
        msg_parts.append(f"⚠️ DEMOTED to Tier {new_tier}: {new_title}!")
    elif is_missed_mandatory and old_rep == 0:
        msg_parts.append("⚠️ Probationary Floor (0 Rep) violation: Daily Salary / Shrine Ration privileges suspended until a Mandatory Bounty is completed!")

    return {
        "changed": True,
        "old_rep": old_rep,
        "new_rep": new_rep,
        "old_tier": old_tier,
        "new_tier": new_tier,
        "old_title": old_title,
        "new_title": new_title,
        "promoted": promoted,
        "demoted": demoted,
        "salary_ration_suspended": state.get("salary_ration_suspended", False),
        "state": state,
        "message": " ".join(msg_parts),
    }


def join_or_transfer_anomalous_faction(
    session_id: int,
    target_faction_or_archetype: str,
    user_id: int | None = None,
) -> Dict[str, Any]:
    """
    Enlists a Freelancer or transfers an existing Agent into one of the 6 joinable adult factions
    (or resigns to Independent Freelancer), resetting Promotion Tier to Tier 1 (0 Rep).
    In `anomalous_high_school`, enforces asymmetric membership:
    - Student Operatives may join High School Clubs, but cannot join adult Anomalous Agencies/Factions.
    - Adult Operatives may join all 6 adult Anomalous Factions, but cannot join High School Clubs.
    """
    import db
    from mechanics.characters.rosters.origin_mode import (
        is_student_operative,
        is_adult_operative,
        get_session_origin_mode,
    )

    sess = db.get_session(session_id) or {}
    scen_key = str(sess.get("scenario") or "anomalous_incursions")
    factions = ensure_starter_factions(session_id, scen_key)
    target_clean = str(target_faction_or_archetype or "").strip().lower()
    is_anom_hs = scenario_data.is_anomalous_high_school_scenario(scen_key)

    is_student = is_student_operative(sess) or (get_session_origin_mode(sess) == "student")
    is_adult = is_adult_operative(sess) or (get_session_origin_mode(sess) == "adult")

    if target_clean in ("student_freelancer", "student"):
        if not is_anom_hs:
            return {
                "success": False,
                "error": "Student Freelancer is only available in Anomalous High scenarios.",
            }
        if is_adult:
            return {
                "success": False,
                "error": "Adult Special Agents cannot operate as High School Student Freelancers or adopt student origin.",
            }

    default_free_title = "Independent Student Operative" if is_student else "Independent Freelancer"

    def _abandon_old_bounties(target_arch: str) -> None:
        try:
            from mechanics.narrative.quests.bounty import parse_anomalous_quest_board_source
            active_qs = db.get_session_quests(session_id, status="Active") or []
            allowed_keep = {"freelance_app", "story_quest", "spirit_court"}
            if target_arch and target_arch not in ("freelancer", "student_freelancer"):
                allowed_keep.add(target_arch)
            for aq in active_qs:
                qid = str(aq.get("quest_id") or "")
                qnotes = str(aq.get("quest_notes") or "")
                is_mand = qid.upper().startswith("MAND-") or "mandatory_daily:1" in qnotes
                b_src = parse_anomalous_quest_board_source(aq, session_id=session_id)
                if is_mand or (b_src not in allowed_keep):
                    db.update_quest_status(session_id, qid, "Abandoned")
        except Exception:
            pass

    def _cleanup_post_transfer(target_arch: str) -> list[str]:
        notices: list[str] = []
        # 1. Sync faction standings (+25 own, -25 rivals) & lorebook dispositions
        try:
            is_target_outlaw = target_arch in ANOMALOUS_OUTLAW_ARCHETYPES
            spec_tgt = get_anomalous_faction_spec(target_arch)
            tgt_rivals = set(spec_tgt.get("rivals") or ())
            for f_row in factions:
                f_a = infer_anomalous_faction_archetype(f_row)
                cur_rep = int(f_row.get("reputation_score") or 0)
                if f_a == target_arch and target_arch not in ("freelancer", "student_freelancer"):
                    if cur_rep < 25:
                        db.upsert_faction(session_id, name=f_row["name"], delta_score=25 - cur_rep)
                elif f_a in ANOMALOUS_OUTLAW_ARCHETYPES or (is_target_outlaw and f_a in tgt_rivals):
                    if cur_rep > -25:
                        db.upsert_faction(session_id, name=f_row["name"], delta_score=-25 - cur_rep)
        except Exception:
            pass
        try:
            from mechanics.characters.rosters.agent_roster import sync_agent_lorebook_dispositions
            sync_agent_lorebook_dispositions(session_id, target_arch, scen_key=scen_key)
        except Exception:
            pass

        # 2. Escort player out of restricted inner HQ wings they no longer own
        try:
            sess_now = db.get_session(session_id) or sess
            cur_nid = str(sess_now.get("current_node_id") or "").strip().lower()
            cur_loc_low = str(sess_now.get("current_location") or "").lower()
            inner_hq_map = (
                ("sub_cult_", "sub_cult_entrance", "cult_faction", ("sub_cult_entrance",)),
                ("sub_synd_", "sub_synd_entrance", "clandestine_faction", ("sub_synd_entrance",)),
                ("sub_priv1_", "sub_priv1_entrance", "private_agency_1", ("sub_priv1_entrance", "sub_priv1_dispatch")),
                ("sub_priv2_", "sub_priv2_entrance", "private_agency_2", ("sub_priv2_entrance", "sub_priv2_dispatch")),
                ("loc_et_five_story_pagoda", "loc_et_main_sanctuary", "monastic_order", ()),
                ("loc_et_reliquary_pagoda", "loc_et_main_sanctuary", "monastic_order", ()),
                ("loc_et_exorcist_dojo", "loc_et_main_sanctuary", "monastic_order", ()),
            )
            escort_nid = ""
            is_outlaw_starter_res = (
                cur_nid.startswith(("sub_cult_res_", "sub_synd_res_"))
                or "sub_cult_res_" in cur_loc_low
                or "sub_synd_res_" in cur_loc_low
            )
            if not is_outlaw_starter_res:
                for pfx, ent_nid, owner_arch, safe_set in inner_hq_map:
                    if (cur_nid.startswith(pfx) or pfx in cur_loc_low) and cur_nid not in safe_set and target_arch != owner_arch:
                        escort_nid = ent_nid
                        break
            if not escort_nid and cur_nid.startswith("loc_hq_") and cur_nid not in (
                "loc_hq_main_lobby", "loc_hq_tactical_armory", "loc_hq_field_outfitter", "loc_hq_medical_bay", "loc_hq_canteen_cafe"
            ) and target_arch != "public_agency":
                escort_nid = "loc_hq_main_lobby"
            if escort_nid:
                escort_loc = db.format_node_tiered_location(session_id, escort_nid) or escort_nid
                db.update_session(session_id, current_node_id=escort_nid, current_location=escort_loc)
                notices.append(f"Escorted out of restricted quarters to {escort_loc}.")
        except Exception:
            pass

        # 3. Evict incompatible party companions (prevents free rank-requisition carryover exploit)
        try:
            party_npcs = db.get_session_party_npcs(session_id) or []
            if party_npcs:
                from mechanics.characters.rosters.agent_roster import evaluate_anomalous_companion_recruitment
                sess_post = db.get_session(session_id) or sess
                eff_uid = int(user_id or sess_post.get("host_user_id") or 0)
                contacts = db.get_contacts(session_id, resolve_relations=False, ensure_scene=False) or []
                c_by_name = {str(c.get("name") or "").strip().lower(): c for c in contacts if isinstance(c, dict) and c.get("name")}
                kept_party = []
                evicted_names = []
                for p_comp in party_npcs:
                    if not isinstance(p_comp, dict):
                        continue
                    p_nm = str(p_comp.get("name") or "").strip()
                    p_low = p_nm.lower()
                    matched_c = c_by_name.get(p_low) or dict(p_comp)
                    aff = int(matched_c.get("relationship_score") or matched_c.get("affinity") or 0)
                    binfo = matched_c.get("basic_info") if isinstance(matched_c.get("basic_info"), dict) else {}
                    is_anom_comp = bool(
                        binfo.get("is_special_agent")
                        or p_comp.get("is_special_agent")
                        or p_comp.get("anomalous_npc_tag") in ("special_agent", "folklore_villager")
                        or binfo.get("anomalous_npc_tag") in ("special_agent", "folklore_villager")
                        or p_comp.get("faction_id")
                    )
                    if is_anom_comp and eff_uid:
                        rec_chk = evaluate_anomalous_companion_recruitment(sess_post, eff_uid, matched_c, affinity_score=aff)
                        if not rec_chk.get("allowed"):
                            evicted_names.append(p_nm)
                            continue
                    kept_party.append(p_comp)
                if evicted_names:
                    db.set_session_party_npcs(session_id, kept_party)
                    notices.append(f"Removed ineligible squadmate(s) after transfer: {', '.join(evicted_names)}.")
        except Exception:
            pass
        return notices

    if target_clean in ("freelancer", "student_freelancer", "independent_freelancer", "leave", "independent", "none", ""):
        chosen_key = "student_freelancer" if (is_student or target_clean == "student_freelancer") else "freelancer"
        with db.UnitOfWork():
            _abandon_old_bounties(chosen_key)
            state = get_anomalous_faction_state(session_id, user_id=user_id)
            state.update({
                "faction_archetype_key": chosen_key,
                "joined_faction_id": "",
                "joined_faction_name": default_free_title,
                "joined_club_id": "",
                "joined_club_name": "",
                "club_rank": 0,
                "club_title": "",
                "origin_mode": "student" if is_student else "adult",
                "promotion_rep": 0,
                "promotion_tier": 0,
                "promotion_title": default_free_title,
                "salary_ration_suspended": False,
                "mandatory_bounty_completed_today": False,
                "mandatory_bounty_id": "",
            })
            save_anomalous_faction_state(session_id, state, user_id=user_id)
            extra_notes = _cleanup_post_transfer(chosen_key)
        msg = f"You are now operating as an {default_free_title}."
        if extra_notes:
            msg += " " + " ".join(extra_notes)
        return {
            "success": True,
            "state": state,
            "message": msg,
        }

    matched_fac = None
    for f in factions:
        arch = infer_anomalous_faction_archetype(f)
        if target_clean in (
            (f.get("faction_id") or "").lower(),
            (f.get("name") or "").lower(),
            arch,
        ):
            matched_fac = f
            break
    if not matched_fac and target_clean == "private_agency":
        matched_fac = next((f for f in factions if infer_anomalous_faction_archetype(f) == "private_agency_1"), None)

    if not matched_fac:
        return {"success": False, "error": f"Faction '{target_faction_or_archetype}' not found."}

    if str(matched_fac.get("category") or "").strip().lower() == "spirit_court":
        return {
            "success": False,
            "error": (
                f"{matched_fac.get('name', 'Spirit Court')} is an autonomous Spirit Realm Court; "
                "you earn standing and hospitality there without leaving your human Agency or Club."
            ),
        }

    if is_school_club_faction(matched_fac):
        if not is_student:
            return {
                "success": False,
                "error": "Adult Special Agents cannot join High School student clubs.",
            }
        template = matched_fac.get("hierarchy_template") or matched_fac.get("category") or "club"
        rank_1_title = get_rank_title(template, 1)
        state = get_anomalous_faction_state(session_id, user_id=user_id)
        chosen_key = "student_freelancer" if (is_student or target_clean == "student_freelancer") else "freelancer"
        state.update({
            "faction_archetype_key": chosen_key,
            "joined_faction_id": matched_fac["faction_id"],
            "joined_faction_name": matched_fac["name"],
            "joined_club_id": matched_fac["faction_id"],
            "joined_club_name": matched_fac["name"],
            "club_rank": 1,
            "club_title": rank_1_title,
            "origin_mode": "student",
            "promotion_rep": 0,
            "promotion_tier": 0,
            "promotion_title": default_free_title,
            "salary_ration_suspended": False,
            "mandatory_bounty_completed_today": False,
            "mandatory_bounty_id": "",
        })
        save_anomalous_faction_state(session_id, state, user_id=user_id)
        return {
            "success": True,
            "faction": matched_fac,
            "state": state,
            "message": f"Joined {matched_fac['name']} as a Rank 1 {rank_1_title}!",
        }

    arch = infer_anomalous_faction_archetype(matched_fac)
    if is_student:
        return {
            "success": False,
            "error": (
                "Student Special Agents cannot formally enlist in adult Anomalous Agencies. "
                "You may join High School Clubs on campus and accept freelance contracts from the Public Agency."
            ),
        }

    t1 = get_anomalous_promotion_tier_info(0, arch)
    with db.UnitOfWork():
        _abandon_old_bounties(arch)
        state = get_anomalous_faction_state(session_id, user_id=user_id)
        state.update({
            "faction_archetype_key": arch,
            "joined_faction_id": matched_fac["faction_id"],
            "joined_faction_name": matched_fac["name"],
            "joined_club_id": "",
            "joined_club_name": "",
            "origin_mode": "adult",
            "promotion_rep": 0,
            "promotion_tier": 1,
            "promotion_title": t1["title"],
            "salary_ration_suspended": False,
            "mandatory_bounty_completed_today": False,
            "mandatory_bounty_id": "",
        })
        save_anomalous_faction_state(session_id, state, user_id=user_id)
        extra_notes = _cleanup_post_transfer(arch)
        try:
            from mechanics.narrative.quests.prologue_compiler import is_bounty_board_locked_for_prologue
            cur_day = int(sess.get("current_day", 1) or 1)
            if sess.get("id") and not is_bounty_board_locked_for_prologue(sess):
                from mechanics.narrative.quests.bounty import dispatch_anomalous_mandatory_daily_bounty
                mand_q = dispatch_anomalous_mandatory_daily_bounty(
                    session_id=session_id,
                    current_day=cur_day,
                    faction_archetype_key=arch,
                    faction_name=matched_fac["name"],
                    scen_key=scen_key,
                )
                if mand_q and mand_q.get("quest_id"):
                    state = get_anomalous_faction_state(session_id, user_id=user_id)
                    state["mandatory_bounty_id"] = mand_q["quest_id"]
                    save_anomalous_faction_state(session_id, state, user_id=user_id)
        except Exception:
            pass
        try:
            from mechanics.characters.rosters.agent_roster import hydrate_faction_colleagues_to_contacts
            hydrate_faction_colleagues_to_contacts(session_id, arch, scen_key=scen_key)
        except Exception:
            pass
    msg = f"Enlisted with {matched_fac['name']} as a Tier 1 {t1['title']} (0/100 Rep)!"
    if extra_notes:
        msg += " " + " ".join(extra_notes)
    return {
        "success": True,
        "faction": matched_fac,
        "state": state,
        "message": msg,
    }


def get_agent_dossier_summary(
    session_id: int,
    user_id: int | None = None,
    *,
    persist_db: bool = True,
) -> Dict[str, Any]:
    """
    Returns the complete Agent Dossier & 5-Tier Promotion Meter summary for Dual UI display
    in both the Factions/Codex Modal and the Smartphone Bounty/Dispatch App.
    """
    import db
    from content import namegen
    can_write = bool(persist_db) and not db.is_in_readonly_uow()
    session = db.get_session(session_id) or {}
    scen_key = str(session.get("scenario") or "fantasy")
    if not scenario_data.is_anomalous_incursions_scenario(scen_key):
        return {"is_anomalous_incursions": False}
    state = get_anomalous_faction_state(session_id, user_id=user_id, persist_db=can_write)
    arch = state.get("faction_archetype_key", "public_agency")
    rep = int(state.get("promotion_rep", 0) or 0)
    tier_info = get_anomalous_promotion_tier_info(rep, arch)
    tiers_list = get_anomalous_promotion_tiers_for_archetype(arch)
    suspended = bool(state.get("salary_ration_suspended", False))
    daily_salary = tier_info["daily_salary"] if (arch == "public_agency" and not suspended) else 0
    cataclysm = session.get("world_ending_anomaly")
    if not cataclysm:
        cataclysm = namegen.generate_world_ending_anomaly_profile(hash_val=int(session_id or 1))
        if can_write:
            try:
                db.update_session(session_id, extra={"world_ending_anomaly": cataclysm})
                session["world_ending_anomaly"] = cataclysm
            except Exception:
                pass
    contained_log = session.get("contained_anomalies_log") or []
    daily_incursions = session.get("daily_incursions") or session.get("daily_breaches") or []
    return {
        "is_anomalous_incursions": True,
        "faction_archetype_key": arch,
        "joined_faction_id": state.get("joined_faction_id", ""),
        "joined_faction_name": state.get("joined_faction_name", "Independent Freelancer"),
        "promotion_rep": rep,
        "promotion_tier": int(state.get("promotion_tier", 0) or 0),
        "promotion_title": state.get("promotion_title", "Independent Freelancer"),
        "tier_min_rep": tier_info["min_rep"],
        "tier_max_rep": tier_info["max_rep"],
        "next_tier_rep": tier_info["next_tier_rep"],
        "promotion_tiers": tiers_list,
        "daily_salary": daily_salary,
        "base_tier_salary": tier_info["daily_salary"] if arch == "public_agency" else 0,
        "salary_ration_suspended": suspended,
        "shrine_free_claims_today": int(state.get("shrine_free_claims_today", 0) or 0),
        "shrine_free_max_daily": int(state.get("shrine_free_max_daily", 3) or 3),
        "mandatory_bounty_completed_today": bool(state.get("mandatory_bounty_completed_today", False)),
        "mandatory_bounty_id": state.get("mandatory_bounty_id", ""),
        "active_perks": get_anomalous_faction_perks_list(arch, state.get("promotion_tier", 1), suspended),
        "contained_anomalies_log": contained_log,
        "contained_anomalies_count": len(contained_log),
        "active_daily_incursions": [inc for inc in daily_incursions if not inc.get("resolved")],
        "active_daily_breaches": [inc for inc in daily_incursions if not inc.get("resolved")],
        "world_ending_anomaly": cataclysm,
        "endless_mode_unlocked": bool(session.get("endless_mode_unlocked", False)),
    }
