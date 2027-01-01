"""Pre-turn NPC presence staging, rendezvous hydration, threshold gates, witnesses, and folklore hooks.

Belongs here: 6-tier presence graph hydration, schedule boundary departures, multi-turn access
threshold resolution, active quest witness staging, folklore village/crossroads hooks,
scene tension timer escalation, and confidential rendezvous stage isolation.
Does not belong here: movement pathfinding (`destination_resolver.py`) or post-turn deltas (`post_turn.py`).
"""
from __future__ import annotations

from typing import Optional
import json
import logging
import re

import db
from game_engine.core import _get_npc_name
from mechanics.world.presence.schedules import get_time_block_key
from mechanics.world.venues.mobility import get_session_dialogue_partners

from .helpers import (
    _PreTurnStageContext,
    _resolve_active_turn_1based,
    _run_stage_presence_check,
    _session_has_world_nodes,
)

log = logging.getLogger(__name__)


def check_rendezvous_for_stage(
    sctx: _PreTurnStageContext,
    target_loc: str,
    target_nid: Optional[str] = None,
) -> None:
    """Hydrate active commitments/rendezvous participants into the stage cast when at their node."""
    if not sctx.sess_id or not target_loc:
        return
    try:
        from mechanics.system.commitments_engine import get_active_rendezvous_at_node, _canon_key

        s_day = sctx.session.get("current_day") if isinstance(sctx.session, dict) else None
        s_min = sctx.session.get("current_minute") if isinstance(sctx.session, dict) else None

        appts = []
        seen_ids = set()
        if target_nid:
            for r in get_active_rendezvous_at_node(sctx.sess_id, target_nid, current_day=s_day, current_minute=s_min):
                rid = r.get("id") or id(r)
                if rid not in seen_ids:
                    seen_ids.add(rid)
                    appts.append(r)
        for r in get_active_rendezvous_at_node(sctx.sess_id, target_loc, current_day=s_day, current_minute=s_min):
            rid = r.get("id") or id(r)
            if rid not in seen_ids:
                seen_ids.add(rid)
                appts.append(r)

        if not appts and s_min is None:
            eff_day = int(s_day or 1)
            for loc_probe in ([target_nid, target_loc] if target_nid else [target_loc]):
                for r in get_active_rendezvous_at_node(sctx.sess_id, loc_probe, current_day=s_day, current_minute=s_min, enforce_window=False):
                    if int(r.get("scheduled_day") or 1) == eff_day and r.get("origin") in ("dialogue", "phone", "in_person"):
                        rid = r.get("id") or id(r)
                        if rid not in seen_ids:
                            seen_ids.add(rid)
                            appts.append(r)

        if not appts:
            return

        contact_display_map: dict[str, str] = {}
        for c in sctx.get_stage_contacts():
            c_nm = str(c.get("name") or "").strip()
            if not c_nm:
                continue
            for k in (c.get("npc_id"), c_nm, _canon_key(c_nm)):
                if k:
                    contact_display_map[str(k).strip().lower()] = c_nm

        for appt in appts:
            is_conf = bool(appt.get("is_confidential") or (appt.get("metadata") or {}).get("is_romantic"))
            if is_conf:
                sctx.has_confidential_rendezvous = True

            parts = appt.get("participants") or []
            if not parts and appt.get("participants_json"):
                try:
                    parts = json.loads(appt["participants_json"])
                except Exception:
                    parts = []

            spawned_any = False
            if parts:
                for p in parts:
                    p_role = p.get("role", "")
                    p_key = str(p.get("person_key") or p.get("npc_id") or "").strip()
                    if p_role == "organizer" and p_key.lower() == "player":
                        continue
                    if p_key.lower() == "player":
                        continue
                    raw_name = str(p.get("name") or p_key or "").strip()
                    p_name = (
                        contact_display_map.get(p_key.lower())
                        or contact_display_map.get(_canon_key(raw_name))
                        or contact_display_map.get(raw_name.lower())
                        or (raw_name.replace("_", " ").title() if "_" in raw_name else raw_name)
                    )
                    if p_name:
                        sctx.rendezvous_participant_names.add(p_name.strip().lower())
                        if p_key:
                            sctx.rendezvous_participant_names.add(p_key.lower())
                        sctx.add_stage_npc({"name": p_name, "role": "Rendezvous Partner", "status_effects": ["Present"]})
                        if p_name not in sctx.new_partners:
                            sctx.new_partners.append(p_name)
                        spawned_any = True

            # Fallback for single NPC rendezvous
            if not spawned_any:
                raw_npc = str(appt.get("npc_name") or appt.get("target_entity") or "").strip()
                if raw_npc and raw_npc.lower() not in ("group", "player"):
                    npc_name = (
                        contact_display_map.get(raw_npc.lower())
                        or contact_display_map.get(_canon_key(raw_npc))
                        or (raw_npc.replace("_", " ").title() if "_" in raw_npc else raw_npc)
                    )
                    sctx.rendezvous_participant_names.add(npc_name.strip().lower())
                    sctx.rendezvous_participant_names.add(raw_npc.lower())
                    sctx.add_stage_npc({"name": npc_name, "role": "Rendezvous Partner", "status_effects": ["Present"]})
                    if npc_name not in sctx.new_partners:
                        sctx.new_partners.append(npc_name)
            sctx.has_exited_convo = False
    except Exception:
        pass


def apply_presence_outputs(
    sctx: _PreTurnStageContext,
    pres_res: dict,
    *,
    include_tier5: bool = True,
    target_nid: Optional[str] = None,
) -> set[str]:
    """Project `resolve_node_presence` outputs onto `sctx` and return blocked NPC keys."""
    blocked_keys: set[str] = set()
    if not isinstance(pres_res, dict):
        return blocked_keys
    sctx.doorbell_events = list(pres_res.get("doorbell_events") or [])
    sctx.crowd_flavor = str(pres_res.get("crowd_flavor") or "")
    if isinstance(pres_res.get("crowd_state"), dict):
        sctx.crowd_state = dict(pres_res["crowd_state"])
        sctx.crowd_state["overflow_candidates"] = list(sctx.crowd_state.get("overflow_candidates") or [])
        sctx.crowd_state.setdefault("flavor", sctx.crowd_flavor)
    if isinstance(pres_res.get("epistemic_matrix"), dict) and pres_res.get("epistemic_matrix"):
        sctx.epistemic_matrix = dict(pres_res["epistemic_matrix"])
    for dbell in sctx.doorbell_events:
        if not isinstance(dbell, dict):
            continue
        if (
            dbell.get("applicable")
            and not dbell.get("allowed")
            and dbell.get("doorbell_status") != "npc_ringing_player_door"
            and dbell.get("entry_mode") != "doorbell_ringing"
        ):
            d_name = str(dbell.get("name") or dbell.get("npc_name") or dbell.get("npc_id") or "Resident").strip()
            if d_name:
                blocked_keys.add(d_name.lower())
            if dbell.get("npc_id"):
                blocked_keys.add(str(dbell["npc_id"]).strip().lower())
            d_reason = str(dbell.get("reason") or dbell.get("doorbell_status") or "unanswered").strip()
            d_dir = (
                f"[STAGE DIRECTION — DOORBELL UNANSWERED / REFUSED]: {d_name} did not answer the door "
                f"({d_reason}). Do NOT depict {d_name} physically inside the scene or in npcs_present."
            )
            if d_dir not in sctx.stage_directives:
                sctx.stage_directives.append(d_dir)

    tier2_matched = False
    for p_npc in (pres_res.get("present_npcs") or []):
        if not isinstance(p_npc, dict) or not p_npc.get("name"):
            continue
        p_tier = int(p_npc.get("presence_tier") or 5)
        p_reason = str(p_npc.get("presence_reason") or "").strip().lower()
        p_name = str(p_npc["name"]).strip()
        if p_name.lower() in blocked_keys:
            continue
        if p_tier >= 5 and not include_tier5:
            continue
        entry = dict(p_npc)
        entry.setdefault("status_effects", ["Present"])
        if p_tier == 1 or p_reason == "party":
            entry.setdefault("stage_role", "party_companion")
            entry.setdefault("attention_ring", "ring_2_attentive_peer")
        elif p_tier == 2 or p_reason == "commitment":
            tier2_matched = True
            entry.setdefault("role", "Rendezvous Partner")
            if not entry.get("role"):
                entry["role"] = "Rendezvous Partner"
            sctx.rendezvous_participant_names.add(p_name.lower())
            if entry.get("npc_id"):
                sctx.rendezvous_participant_names.add(str(entry["npc_id"]).strip().lower())
            if p_name not in sctx.new_partners:
                sctx.new_partners.append(p_name)
            sctx.has_exited_convo = False
        elif p_tier == 3 or p_reason == "quest_pin":
            entry.setdefault("is_quest_target", True)
            entry.setdefault("stage_role", "room_bystander")
            entry.setdefault("attention_ring", "ring_2_attentive_peer")
        elif p_tier == 4 or p_reason == "doorbell_answered":
            entry.setdefault("role", "Resident")
            entry.setdefault("stage_role", "room_bystander")
            entry.setdefault("attention_ring", "ring_2_attentive_peer")
        else:
            entry.setdefault("role", entry.get("role") or (entry.get("basic_info") or {}).get("role") or "Resident")
            entry.setdefault("stage_role", "room_bystander")
            entry.setdefault("attention_ring", "ring_3_bystander")
            entry["scheduled_station"] = True
        sctx.add_stage_npc(entry, update_live=True)

    if tier2_matched and sctx.sess_id:
        try:
            from mechanics.system.commitments_engine import get_active_rendezvous_at_node
            s_day_t = sctx.session.get("current_day") if isinstance(sctx.session, dict) else None
            s_min_t = sctx.session.get("current_minute") if isinstance(sctx.session, dict) else None
            for loc_p in ([target_nid, sctx.effective_location] if target_nid else [sctx.effective_location]):
                if not loc_p:
                    continue
                for appt in get_active_rendezvous_at_node(sctx.sess_id, loc_p, current_day=s_day_t, current_minute=s_min_t):
                    if bool(appt.get("is_confidential") or (appt.get("metadata") or {}).get("is_romantic")):
                        sctx.has_confidential_rendezvous = True
                        break
        except Exception:
            pass
    elif not tier2_matched and sctx.session.get("current_minute") is None and not _session_has_world_nodes(sctx.sess_id):
        check_rendezvous_for_stage(sctx, sctx.effective_location, target_nid)
    return blocked_keys


def _stage_movement_presence(sctx: _PreTurnStageContext) -> None:
    """Resolve stage presence after player movement across nodes."""
    # 1. Traveling companions
    for c in sctx.traveling_companions:
        sctx.add_stage_npc(c)

    if not sctx.effective_node_id:
        sctx.effective_node_id = db.resolve_node_id_from_location(sctx.sess_id, sctx.effective_location) if (sctx.sess_id and sctx.effective_location) else None

    if sctx.access_gate_info.get("patrol_npc"):
        sctx.add_stage_npc(sctx.access_gate_info["patrol_npc"])
        patrol_nm = sctx.access_gate_info["patrol_npc"].get("name")
        if patrol_nm and patrol_nm not in sctx.new_partners:
            sctx.new_partners.append(patrol_nm)

    # 2-5. Unified closed-world presence resolver (Tiers 1-6)
    if not sctx.access_gate_info.get("gated") and sctx.sess_id:
        blocked_res_keys: set[str] = set()
        curr_stage_day = int(sctx.session.get("current_day", 1) or 1)
        raw_min = sctx.session.get("current_minute")
        curr_stage_min = int(raw_min) if raw_min is not None else None
        eff_turn_val = _resolve_active_turn_1based(sctx.session)
        try:
            pres_res = _run_stage_presence_check(
                int(sctx.sess_id),
                sctx.effective_node_id,
                sctx.effective_location or "",
                curr_stage_day,
                curr_stage_min,
                sctx.scen_key,
                sctx.build_party_names_set(),
                sctx.actions,
                sctx.session,
                eff_turn_val,
                persist_db=bool(sctx.persist_db),
                staged_ops=sctx.pending_roster_ops,
            )
            blocked_res_keys = apply_presence_outputs(sctx, pres_res, include_tier5=True, target_nid=sctx.effective_node_id)
        except Exception as _pres_err:
            log.debug("resolve_node_presence movement fallback (%s): %s", sctx.effective_node_id, _pres_err)
            blocked_res_keys = set()
            check_rendezvous_for_stage(sctx, sctx.effective_location, sctx.effective_node_id)

        if sctx.target_resident_name and not _session_has_world_nodes(sctx.sess_id):
            min_chk = curr_stage_min if curr_stage_min is not None else 480
            if (
                sctx.target_resident_name.strip().lower() not in blocked_res_keys
                and (420 <= (min_chk % 1440) < 1200)
            ):
                sctx.add_stage_npc({"name": sctx.target_resident_name, "role": "Resident", "status_effects": ["Present"]})

        if not _session_has_world_nodes(sctx.sess_id):
            try:
                from mechanics.world.presence.npc_schedule import dispatch_micro_social_npcs
                for micro_npc in dispatch_micro_social_npcs(sctx.sess_id, sctx.effective_node_id, sctx.session):
                    if isinstance(micro_npc, dict):
                        sctx.add_stage_npc(micro_npc)
                    elif isinstance(micro_npc, str) and micro_npc.strip():
                        sctx.add_stage_npc({"name": micro_npc.strip(), "role": "Companion", "status_effects": ["Present"]})
            except Exception:
                pass

        # Explicitly relocated same-day schedule-departed overrides
        if sctx.effective_location:
            try:
                from mechanics.world.waypoints import check_location_matches_waypoint
                curr_min_rel = int(sctx.session.get("current_minute", 480) or 480)
                curr_day_rel = int(sctx.session.get("current_day", 1) or 1)
                curr_blk_rel = get_time_block_key(curr_min_rel)
                rel_overrides = sctx.session.get("npc_relocated_overrides")
                if not isinstance(rel_overrides, dict) and isinstance(sctx.session.get("extra"), dict):
                    rel_overrides = sctx.session["extra"].get("npc_relocated_overrides")
                if isinstance(rel_overrides, dict):
                    for _, r_rec in rel_overrides.items():
                        if not isinstance(r_rec, dict):
                            continue
                        r_nm = str(r_rec.get("name") or "").strip()
                        r_loc = str(r_rec.get("location") or "").strip()
                        r_nid = str(r_rec.get("node_id") or "").strip()
                        if not r_nm or r_nm.lower() in sctx.seen_stage_names or r_nm.lower() in blocked_res_keys:
                            continue
                        if int(r_rec.get("day") or curr_day_rel) != curr_day_rel:
                            continue
                        dep_min = int(r_rec.get("minute") if r_rec.get("minute") is not None else curr_min_rel)
                        same_blk = (not r_rec.get("block")) or (str(r_rec.get("block")) == curr_blk_rel)
                        if not same_blk and not (0 <= (curr_min_rel - dep_min) <= 180):
                            continue
                        rel_match = False
                        if r_nid and sctx.effective_node_id and sctx.sess_id:
                            rel_match = (
                                r_nid == sctx.effective_node_id
                                or db.is_descendant_of(sctx.sess_id, sctx.effective_node_id, r_nid)
                                or db.is_descendant_of(sctx.sess_id, r_nid, sctx.effective_node_id)
                            )
                        if not rel_match and r_loc:
                            rel_match = check_location_matches_waypoint(
                                sctx.effective_location, r_loc, session_id=sctx.sess_id, current_node_id=sctx.effective_node_id
                            ) or (r_loc.split("➔")[-1].strip().lower() in sctx.effective_location.lower())
                        if rel_match:
                            sctx.add_stage_npc({
                                "name": r_nm,
                                "role": "Resident",
                                "status_effects": ["Present"],
                                "stage_role": "room_bystander",
                                "attention_ring": "ring_3_bystander",
                                "scheduled_station": True,
                            })
            except Exception:
                pass


def _stage_same_location_presence(sctx: _PreTurnStageContext) -> tuple[int, Optional[str]]:
    """Resolve stage presence and schedule transitions when remaining in the current location."""
    # Same location: start with current_npcs
    old_npcs = sctx.session.get("current_npcs") or []
    curr_min = int(480 if sctx.session.get("current_minute") is None else sctx.session.get("current_minute"))
    curr_day = int(sctx.session.get("current_day", 1) or 1)
    prev_min = sctx.session.get("_prev_turn_minute")
    prev_day = sctx.session.get("_prev_turn_day")
    curr_node_id_val = sctx.session.get("current_node_id") or (db.resolve_node_id_from_location(sctx.sess_id, sctx.raw_curr) if sctx.sess_id else None)
    bound_info = {"crossed": False}

    _joined_low = {
        str(j or "").strip().lower()
        for j in (
            list(sctx.session.get("joined_activity_partners") or [])
            + [sctx.session.get("joined_activity_npc")]
        )
        if j
    }
    base_keep_low = (
        {p.strip().lower() for p in sctx.new_partners if p}
        | ({str(sctx.session.get("dialogue_partner") or "").strip().lower()} if not sctx.has_exited_convo else set())
        | sctx.build_party_names_set()
        | {str(x).strip().lower() for x in sctx.rendezvous_participant_names if x}
        | _joined_low
    ) - {""}

    if prev_min is not None and (prev_min != curr_min or (prev_day is not None and prev_day != curr_day)):
        from mechanics.world.presence.schedules import (
            build_calendar_schedule_context,
            detect_schedule_boundary_crossed,
        )
        _stg_cal_ctx = build_calendar_schedule_context(
            sctx.sess_id,
            sctx.scen_key,
            curr_day,
            curr_min,
            session=sctx.session,
            nodes_by_id={},
            include_birthdays=False,
        )
        _stg_old_ctx = (
            build_calendar_schedule_context(
                sctx.sess_id,
                sctx.scen_key,
                int(prev_day),
                int(prev_min),
                session=sctx.session,
                nodes_by_id=_stg_cal_ctx.nodes_by_id,
                include_birthdays=False,
            )
            if (prev_day is not None and int(prev_day) != curr_day)
            else _stg_cal_ctx
        )
        bound_info = detect_schedule_boundary_crossed(
            prev_day or curr_day,
            prev_min,
            curr_day,
            curr_min,
            scen_key=sctx.scen_key,
            calendar_ctx=_stg_cal_ctx,
            old_calendar_ctx=_stg_old_ctx,
        )
        if bound_info.get("crossed"):
            trans_lbl = bound_info.get("transition_label") or "Schedule Transition"
            sctx.stage_directives.append(
                f"[STAGE DIRECTION — SCHEDULE TRANSITION ({trans_lbl})]: Time block shifted to {bound_info.get('new_phase')}. "
                f"Ambient room occupants transition to their scheduled locations."
            )
            for n in list(old_npcs):
                n_nm = _get_npc_name(n)
                if not n_nm:
                    continue
                n_low = n_nm.strip().lower()
                if (
                    n_low in base_keep_low
                    or (isinstance(n, dict) and (n.get("quest_witness") or n.get("stage_role") == "party_companion"))
                ):
                    continue
                from mechanics.world.presence.npc_schedule import get_npc_scheduled_node_id
                n_target_nid = get_npc_scheduled_node_id(n, current_minute=curr_min, current_day=curr_day, scen_key=sctx.scen_key, session_id=sctx.sess_id)
                if n_target_nid and curr_node_id_val:
                    is_co_located = (
                        n_target_nid == curr_node_id_val
                        or db.is_descendant_of(sctx.sess_id, curr_node_id_val, n_target_nid)
                        or db.is_descendant_of(sctx.sess_id, n_target_nid, curr_node_id_val)
                    )
                    if not is_co_located:
                        sctx.schedule_departed_npcs.append(n_nm)

    from mechanics.world.presence.presence_graph import collect_relocated_away_keys, slugify_key as _slug_rel
    _wait_low_same = sctx.get_waiting_outside_names_low()
    _reloc_away_same = collect_relocated_away_keys(
        sctx.session,
        str(curr_node_id_val or ""),
        safe_day=curr_day,
        safe_min=curr_min,
        block_key=get_time_block_key(curr_min),
    )
    for n in old_npcs:
        if not isinstance(n, dict):
            continue
        nm = _get_npc_name(n)
        nm_low = nm.strip().lower()
        if not nm or nm in sctx.schedule_departed_npcs:
            continue
        if nm_low in _wait_low_same or str(n.get("npc_id") or "").strip().lower() in _wait_low_same:
            continue
        if (
            nm_low not in base_keep_low
            and (nm_low in _reloc_away_same or _slug_rel(nm_low) in _reloc_away_same or str(n.get("npc_id") or "").strip().lower() in _reloc_away_same)
        ):
            if nm not in sctx.schedule_departed_npcs:
                sctx.schedule_departed_npcs.append(nm)
            continue
        if sctx.has_exited_convo and nm_low in [p.lower() for p in get_session_dialogue_partners(sctx.session)]:
            pass
        sctx.add_stage_npc(n)

    # Traveling/temporary companions and party members who are with the player
    for comp in (
        list(sctx.session.get("temporary_companions") or [])
        + list(sctx.session.get("party_npcs") or [])
        + list(sctx.party or sctx.session.get("party") or [])
    ):
        if isinstance(comp, dict) and comp.get("name"):
            c_name = comp.get("name")
            c_low_same = c_name.strip().lower()
            c_id_same = str(comp.get("npc_id") or "").strip().lower()
            if c_low_same in _wait_low_same or (c_id_same and c_id_same in _wait_low_same):
                continue
            if c_low_same not in sctx.seen_stage_names:
                sctx.add_stage_npc({
                    "name": c_name,
                    "role": comp.get("role") or "Companion",
                    "status_effects": ["Present"],
                    "stage_role": "party_companion",
                    "attention_ring": "ring_2_attentive_peer"
                })

    # Same-location closed-world presence resolver (Tiers 1-6)
    if sctx.sess_id and not sctx.access_gate_info.get("gated"):
        eff_turn_val = _resolve_active_turn_1based(sctx.session)
        raw_min_same = sctx.session.get("current_minute")
        curr_min_same = int(raw_min_same) if raw_min_same is not None else None
        try:
            pres_same = _run_stage_presence_check(
                int(sctx.sess_id),
                curr_node_id_val,
                sctx.effective_location or "",
                curr_day,
                curr_min_same,
                sctx.scen_key,
                sctx.build_party_names_set(),
                sctx.actions,
                sctx.session,
                eff_turn_val,
                persist_db=bool(sctx.persist_db),
                staged_ops=sctx.pending_roster_ops,
            )
            pres_names_low = {
                str(pn.get("name") or "").strip().lower()
                for pn in (pres_same.get("present_npcs") or [])
                if isinstance(pn, dict) and pn.get("name")
            }
            blocked_same = apply_presence_outputs(sctx, pres_same, include_tier5=True, target_nid=curr_node_id_val)
            overflow_names_low = {
                str((pn.get("name") if isinstance(pn, dict) else pn) or "").strip().lower()
                for pn in ((pres_same.get("crowd_state") or {}).get("overflow_candidates") or [])
                if (pn.get("name") if isinstance(pn, dict) else pn)
            } - {""}
            valid_here_low = pres_names_low | overflow_names_low
            keep_active_low = (
                base_keep_low
                | {str(x).strip().lower() for x in sctx.rendezvous_participant_names if x}
            ) - {""}
            if sctx.schedule_departed_npcs:
                _keep_or_valid_low = valid_here_low | keep_active_low
                sctx.schedule_departed_npcs = [
                    sd for sd in sctx.schedule_departed_npcs
                    if str(sd or "").strip().lower() not in _keep_or_valid_low
                    or (
                        str(sd or "").strip().lower() not in keep_active_low
                        and (
                            str(sd or "").strip().lower() in _reloc_away_same
                            or _slug_rel(sd) in _reloc_away_same
                        )
                    )
                ]
            if _session_has_world_nodes(sctx.sess_id) and old_npcs:
                # Every NPC with a deterministic schedule record (closed-world roster AND legacy school
                # directory students) must leave when the resolver no longer places them at this node,
                # on ANY same-location turn (not just the single block-boundary turn).
                scheduled_known_low = {
                    str(r.get("name") or "").strip().lower()
                    for r in (sctx.get_stage_roster() or [])
                    if isinstance(r, dict) and r.get("name")
                }
                old_names_low = {
                    _get_npc_name(on).strip().lower()
                    for on in old_npcs
                    if isinstance(on, dict) and _get_npc_name(on)
                }
                pruned_same = []
                newly_departed: list[str] = []
                already_departed_low = {str(x).strip().lower() for x in sctx.schedule_departed_npcs}
                for sn in sctx.stage_npcs:
                    sn_nm = _get_npc_name(sn)
                    sn_low = sn_nm.strip().lower()
                    is_protected = bool(
                        sn_low in keep_active_low
                        or (isinstance(sn, dict) and (sn.get("quest_witness") or sn.get("stage_role") == "party_companion"))
                    )
                    drop = False
                    if sn_low in blocked_same and not is_protected:
                        drop = True
                    elif (
                        sn_low in scheduled_known_low
                        and sn_low not in valid_here_low
                        and sn_low in old_names_low
                        and not is_protected
                    ):
                        drop = True
                    if drop:
                        sctx.seen_stage_names.discard(sn_low)
                        if sn_low in old_names_low and sn_low not in already_departed_low:
                            sctx.schedule_departed_npcs.append(sn_nm)
                            already_departed_low.add(sn_low)
                            newly_departed.append(sn_nm)
                        continue
                    pruned_same.append(sn)
                sctx.stage_npcs = pruned_same
                if newly_departed and not bound_info.get("crossed"):
                    sctx.stage_directives.append(
                        "[STAGE DIRECTION — SCHEDULE DEPARTURE]: "
                        f"{', '.join(newly_departed)} head off to their scheduled locations and are no longer in the scene. "
                        "Do NOT depict them as present."
                    )
        except Exception as _pres_same_err:
            log.debug("resolve_node_presence same-loc fallback (%s): %s", curr_node_id_val, _pres_same_err)
            check_rendezvous_for_stage(sctx, sctx.effective_location, curr_node_id_val)
    return curr_day, curr_node_id_val


def _evaluate_multi_turn_threshold_gate(
    sctx: _PreTurnStageContext,
    curr_day: int,
    curr_node_id_val: Optional[str],
) -> None:
    """Evaluate multi-turn locked entrance / veil threshold gate actions and barrier state."""
    # Multi-Turn Threshold Evaluation (Turn 2 breach / intercom / sneak / truancy attempt)
    curr_loc = sctx.session.get("current_location", "")
    action_str = " ".join(str(a.get("label", "") if isinstance(a, dict) else a) for a in (sctx.actions or [])).lower()
    _has_threshold_action_kw = any(w in action_str for w in (
        "sneak in", "sneak out", "pick the lock", "pick lock", "climb", "scale", "fence",
        "ring the intercom", "talk your way", "convince the gatekeeper", "excuse", "slip away",
        "return to campus", "turn back", "step away", "unlock",
    ))
    is_threshold_turn = (
        bool(sctx.active_barrier)
        or "outside the locked entrance" in curr_loc.lower()
        or _has_threshold_action_kw
    )
    focal_low = str(sctx.session.get("focal_point") or "").lower()
    curr_nid_thresh = str(sctx.session.get("current_node_id") or "")
    if (
        curr_nid_thresh in ("loc_et_fox_torii_tunnel", "loc_bunian_threshold_glade", "sub_uc_black_font", "sub_ghoul_inner_plaza")
        or "illusion veil" in focal_low
        or "sealed sanctuary veil" in focal_low
        or "sentinel" in focal_low
        or any(w in action_str for w in ("atonement", "sacred aburaage", "bunga rampai", "black myrrh", "cypress incense", "present sacred offering", "outsider toll", "pay toll"))
    ):
        is_threshold_turn = True
    if sctx.player_took_prop_anchor_this_turn and not _has_threshold_action_kw:
        # Player ducked behind / stepped out of a hallway prop while halted at a threshold:
        # keep `active_threshold_barrier` & `barrier_obstacle_choices` intact without wiping `focal_point`.
        is_threshold_turn = False
    if is_threshold_turn and sctx.sess_id:
        curr_node_id = (
            (sctx.active_barrier.get("barrier_node_id") if isinstance(sctx.active_barrier, dict) else None)
            or sctx.session.get("current_node_id")
            or db.resolve_node_id_from_location(sctx.sess_id, curr_loc)
        )
        if curr_node_id:
            try:
                from mechanics.world.locations.access_gate import evaluate_node_access_gate
                _gv_gate = sctx.get_gv()
                sctx.access_gate_info = evaluate_node_access_gate(
                    sctx.sess_id, curr_node_id, sctx.session,
                    actions=sctx.actions, party=sctx.party, companions=sctx.session.get("temporary_companions", []),
                    persist_db=sctx.persist_db,
                    graph_view=_gv_gate,
                )
                if sctx.persist_db and (not sctx.access_gate_info.get("gated") or sctx.access_gate_info.get("unlocked_by")):
                    sctx.invalidate_gv()
                    _gv_gate = sctx.get_gv()
                if isinstance(sctx.access_gate_info.get("staged_folklore_ops"), dict) and sctx.access_gate_info["staged_folklore_ops"]:
                    sctx.pending_folklore_ops.update(sctx.access_gate_info["staged_folklore_ops"])
                if sctx.access_gate_info.get("prompt_directive") and sctx.access_gate_info["prompt_directive"] not in sctx.stage_directives:
                    sctx.stage_directives.append(sctx.access_gate_info["prompt_directive"])
                if sctx.access_gate_info.get("patrol_npc"):
                    sctx.add_stage_npc(sctx.access_gate_info["patrol_npc"])
                    patrol_nm = sctx.access_gate_info["patrol_npc"].get("name")
                    if patrol_nm and patrol_nm not in sctx.new_partners:
                        sctx.new_partners.append(patrol_nm)
                elif not sctx.access_gate_info.get("gated"):
                    sctx.active_barrier = None
                    sctx.session.pop("barrier_obstacle_choices", None)
                    for p_k in list(sctx.player_anchors.keys()):
                        sctx.player_anchors[p_k] = {"focal_point": "", "anchor_prop_slug": "", "cover_active": False}
                    if sctx.access_gate_info.get("returned_to_campus"):
                        from mechanics.world.locations.seeds import get_session_school_name
                        school_zone = get_session_school_name(sctx.sess_id, sctx.scen_key) or "Main Academy Campus"
                        curr_node_id = "loc_courtyard"
                        sctx.effective_node_id = curr_node_id
                        sctx.session["current_node_id"] = curr_node_id
                        sctx.effective_location = f"{school_zone} ➔ Central Courtyard ➔ Main Area"
                        sctx.focal_point = None
                    elif sctx.access_gate_info.get("resolved_target_node_id"):
                        curr_node_id = sctx.access_gate_info["resolved_target_node_id"]
                        sctx.effective_node_id = curr_node_id
                        sctx.session["current_node_id"] = curr_node_id
                        res_node = (
                            _gv_gate.get_node(curr_node_id)
                            if _gv_gate is not None
                            else db.get_world_node(sctx.sess_id, curr_node_id)
                        )
                        if res_node:
                            p_node = (
                                (_gv_gate.get_node(res_node["parent_id"]) if _gv_gate is not None else db.get_world_node(sctx.sess_id, res_node["parent_id"]))
                                if res_node.get("parent_id")
                                else None
                            )
                            z_node = (
                                (_gv_gate.get_node(p_node["parent_id"]) if _gv_gate is not None else db.get_world_node(sctx.sess_id, p_node["parent_id"]))
                                if (p_node and p_node.get("parent_id"))
                                else p_node
                            )
                            zn = z_node["name"] if z_node else "Commercial District"
                            pn = p_node["name"] if (p_node and res_node.get("node_type") == "ROOM") else res_node["name"]
                            sn = res_node["name"] if res_node.get("node_type") == "ROOM" else "Main Area"
                            sctx.effective_location = f"{zn} ➔ {pn} ➔ {sn}"
                        sctx.focal_point = None
                    else:
                        # Unlocked! Clear threshold sub-location and move inside!
                        from mechanics.world.locations.pathfinding import format_node_hierarchy
                        sctx.effective_node_id = curr_node_id
                        node_loc = format_node_hierarchy(sctx.sess_id, curr_node_id, graph_view=_gv_gate) if curr_node_id else ""
                        if node_loc and "➔" in node_loc:
                            sctx.effective_location = node_loc
                        else:
                            sep = "➔" if "➔" in curr_loc else "->"
                            parts = [p.strip() for p in curr_loc.split(sep) if p.strip()]
                            pz = parts[0] if len(parts) >= 1 else "Main Academy Campus"
                            pp = parts[1] if len(parts) >= 2 else (parts[0] if parts else "Main Area")
                            sctx.effective_location = f"{pz} ➔ {pp} ➔ Main Area"
                        sctx.focal_point = None

                    if sctx.effective_node_id and sctx.effective_node_id != curr_node_id_val:
                        try:
                            pres_unlock = _run_stage_presence_check(
                                int(sctx.sess_id),
                                sctx.effective_node_id,
                                sctx.effective_location or "",
                                curr_day,
                                int(sctx.session["current_minute"]) if sctx.session.get("current_minute") is not None else None,
                                sctx.scen_key,
                                sctx.build_party_names_set(),
                                sctx.actions,
                                sctx.session,
                                _resolve_active_turn_1based(sctx.session),
                                persist_db=bool(sctx.persist_db),
                                staged_ops=sctx.pending_roster_ops,
                            )
                            apply_presence_outputs(sctx, pres_unlock, include_tier5=True, target_nid=sctx.effective_node_id)
                        except Exception:
                            pass
                else:
                    if sctx.access_gate_info.get("halt_location_override"):
                        sctx.effective_location = sctx.access_gate_info["halt_location_override"]
                    if sctx.access_gate_info.get("node_id"):
                        curr_node_id = sctx.access_gate_info["node_id"]
                        sctx.effective_node_id = curr_node_id
                        sctx.session["current_node_id"] = curr_node_id
                    sctx.active_barrier = sctx.access_gate_info.get("threshold_barrier") or {
                        "barrier_node_id": str(sctx.access_gate_info.get("node_id") or curr_node_id or ""),
                        "label": str(sctx.access_gate_info.get("focal_point") or "Outside the Locked Entrance"),
                        "reason_code": str(sctx.access_gate_info.get("reason_code") or "locked"),
                    }
                    if sctx.access_gate_info.get("barrier_choices"):
                        sctx.session["barrier_obstacle_choices"] = list(sctx.access_gate_info["barrier_choices"])
                    if not (sctx.player_anchors.get(sctx.lead_act_key) or {}).get("anchor_prop_slug"):
                        sctx.focal_point = sctx.access_gate_info.get("focal_point") or "Outside the Locked Entrance"
            except Exception:
                pass


def _stage_active_quest_witnesses(sctx: _PreTurnStageContext) -> None:
    """Stage daytime quest witnesses or strip off-hours witness entries unless actively engaged."""
    if sctx.sess_id and sctx.effective_location and not sctx.access_gate_info.get("gated"):
        try:
            from mechanics.world.waypoints.matching import check_location_matches_waypoint

            wit_curr_min = int(480 if sctx.session.get("current_minute") is None else sctx.session.get("current_minute"))
            wit_is_daytime = 420 <= (wit_curr_min % 1440) < 1320
            wit_dest_nid = (
                sctx.effective_node_id
                or sctx.session.get("current_node_id")
                or db.resolve_node_id_from_location(sctx.sess_id, sctx.effective_location)
            )
            wit_priv_dest = False
            if wit_dest_nid:
                wit_node_obj = db.get_world_node(sctx.sess_id, wit_dest_nid)
                if wit_node_obj and str(wit_node_obj.get("privacy_level") or "").lower() in ("private", "restricted", "discreet"):
                    wit_priv_dest = True
            if not wit_priv_dest:
                eff_low = str(sctx.effective_location or "").lower()
                if any(pk in eff_low for pk in ("bedroom", "dorm room", "private suite", "private quarters")):
                    wit_priv_dest = True

            if not wit_is_daytime:
                keep_wit_names = (
                    {str(p).strip().lower() for p in (sctx.new_partners or []) if p}
                    | {_get_npc_name(c).strip().lower() for c in (sctx.traveling_companions or []) if _get_npc_name(c)}
                )
                filtered_wit_npcs = []
                for sn in sctx.stage_npcs:
                    sn_low = _get_npc_name(sn).strip().lower()
                    if isinstance(sn, dict) and sn.get("quest_witness") and sn_low not in keep_wit_names:
                        sctx.seen_stage_names.discard(sn_low)
                        continue
                    filtered_wit_npcs.append(sn)
                sctx.stage_npcs = filtered_wit_npcs
            elif not wit_priv_dest:
                active_qs = db.get_session_quests(sctx.sess_id, status="Active") or []
                active_qids = {str(aq.get("quest_id") or "") for aq in active_qs if aq.get("quest_id")}
                if active_qids:
                    eff_parts = [p.strip().lower() for p in re.split(r"\s*(?:➔|->|✖)\s*", str(sctx.effective_location)) if p.strip()]
                    cand_lookup: dict[str, dict] = {}
                    for cand in (sctx.get_stage_contacts() + sctx.get_stage_roster()):
                        if isinstance(cand, dict):
                            cnm = str(cand.get("name") or "").strip().lower()
                            if cnm and cnm not in cand_lookup:
                                cand_lookup[cnm] = cand

                    for dos in (db.get_session_quest_dossiers(sctx.sess_id) or []):
                        if str(dos.get("quest_id") or "") not in active_qids:
                            continue
                        clx = dos.get("climax_spec") or {}
                        for st in (clx.get("main_stages") or []):
                            if not isinstance(st, dict) or st.get("is_climax_stage"):
                                continue
                            st_status = str(st.get("status") or "").lower()
                            st_done = bool(st.get("completed") or st_status in ("completed", "bypassed"))
                            st_active = (st_status == "active") or (not st_done and st_status != "locked")
                            for src in (st.get("clue_sources") or []):
                                if not isinstance(src, dict) or str(src.get("kind") or "").lower() != "witness":
                                    continue
                                src_status = str(src.get("status") or "open").lower()
                                eligible = (st_active and src_status == "open") or (st_done and bool(src.get("bonus")) and src_status != "claimed")
                                if not eligible:
                                    continue
                                w_npc = str(src.get("npc_name") or "").strip()
                                w_loc = str(src.get("location") or "").strip()
                                if not w_npc or not w_loc or w_npc.lower() in sctx.seen_stage_names:
                                    continue
                                if not check_location_matches_waypoint(sctx.effective_location, w_loc, session_id=sctx.sess_id):
                                    continue
                                s_parts = [p.strip().lower() for p in re.split(r"\s*(?:➔|->|✖)\s*", w_loc) if p.strip()]
                                if len(s_parts) >= 2:
                                    s_leaf = s_parts[-2] if s_parts[-1] in ("main area", "area", "") else s_parts[-1]
                                    if s_leaf not in eff_parts and (not eff_parts or eff_parts[-1] != s_leaf):
                                        continue
                                base_c = cand_lookup.get(w_npc.lower()) or {}
                                w_role = base_c.get("role") or (base_c.get("basic_info") or {}).get("role") or "Witness"
                                w_grade = base_c.get("grade") or (base_c.get("basic_info") or {}).get("grade") or ""
                                sctx.add_stage_npc({
                                    "name": w_npc,
                                    "role": w_role,
                                    "grade": w_grade,
                                    "status_effects": ["Present"],
                                    "stage_role": "room_bystander",
                                    "attention_ring": "ring_2_attentive_peer",
                                    "is_quest_target": True,
                                    "quest_witness": True,
                                })
        except Exception:
            pass


def _stage_folklore_village_presence(sctx: _PreTurnStageContext) -> None:
    """Run folklore village roster seeding, sparring/truce/sanctuary pacts, and cast hydration."""
    from content import scenario_data as _fk_scen_data
    if sctx.sess_id and (
        _fk_scen_data.is_anomalous_incursions_scenario(sctx.scen_key)
        or _fk_scen_data.is_anomalous_high_school_scenario(sctx.scen_key)
        or "urban_anomalies" in str(sctx.scen_key).lower()
    ):
        try:
            from mechanics.characters.rosters.folklore_roster import (
                ensure_folklore_villager_roster,
                ensure_spirit_crossroads_roster,
                get_scheduled_crossroads_npcs_for_node,
                get_scheduled_villagers_for_node,
                hydrate_crossroads_cast_for_node,
                hydrate_village_cast_for_node,
                resolve_glamour_wanderer_interaction,
            )
            from mechanics.world.locations.spirit_realm.folklore_spirit_realm import (
                SPIRIT_SPARRING_ROOMS,
                is_node_in_crossroads_truce,
                is_node_in_sanctuary_pact_zone,
                is_node_in_spirit_realm,
                resolve_crossroads_neutral_truce_ejection,
                resolve_spirit_sparring_drill,
            )
            from mechanics.world.locations.spirit_realm.folklore_veil import (
                VEILED_INNER_ROOM_IDS,
                apply_sanctuary_treaty_violation,
                maybe_evaluate_leyline_passage,
                preview_sanctuary_treaty_violation,
                resolve_folklore_village_for_node,
            )

            eff_turn_num = _resolve_active_turn_1based(sctx.session)
            ensure_folklore_villager_roster(sctx.sess_id, session=sctx.session, persist_db=sctx.persist_db)
            if not sctx.persist_db:
                sctx.pending_folklore_ops["ensure_roster"] = True

            active_stage_nid = str(
                (sctx.effective_node_id or "")
                or sctx.session.get("current_node_id")
                or ""
            ).strip()
            v_key_here, _ = resolve_folklore_village_for_node(sctx.sess_id, active_stage_nid) if active_stage_nid else (None, None)

            act_text_combined = " ".join(str(a.get("label", "") if isinstance(a, dict) else a) for a in (sctx.actions or [])).lower()
            lead_act_dict = sctx.actions[0] if (sctx.actions and isinstance(sctx.actions[0], dict)) else {}
            lead_intent_low = str(lead_act_dict.get("intent") or "").strip().lower()
            is_sparring_action = bool(
                active_stage_nid in SPIRIT_SPARRING_ROOMS
                and (
                    lead_intent_low == "spirit_spar_drill"
                    or any(tok in act_text_combined for tok in ("spar", "drill", "practice", "form", "katana", "bokken", "silat", "stance"))
                )
            )
            sanctuary_vk = is_node_in_sanctuary_pact_zone(
                active_stage_nid,
                action_intent=lead_intent_low,
                action_label=act_text_combined,
            )
            in_crossroads_truce = is_node_in_crossroads_truce(active_stage_nid)
            is_hostile_verb = bool(
                (
                    lead_intent_low in (
                        "combat_hostile",
                        "combat_attack",
                        "combat",
                        "attack",
                        "hostile",
                        "hostile_action",
                        "offensive_spell",
                    )
                    or bool(re.search(r"\b(attack|strike|slash|shoot|stab|ambush|assault|hostile)\b", act_text_combined))
                    or any(
                        kw in act_text_combined
                        for kw in (
                            "deploy containment",
                            "throw containment",
                            "contain spirit",
                            "capture villager",
                            "exorcise villager",
                        )
                    )
                )
                and not any(benign in act_text_combined for benign in ("friendly spar", "practice", "apologize", "atonement"))
            )

            if is_sparring_action:
                spar_stat = str(lead_act_dict.get("stat") or "AGI").strip().upper()
                spar_uid = int((sctx.session or {}).get("host_user_id") or 0)
                if sctx.persist_db:
                    spar_res = resolve_spirit_sparring_drill(
                        sctx.sess_id,
                        active_stage_nid,
                        stat=spar_stat,
                        user_id=spar_uid or None,
                        turn_number=eff_turn_num,
                    )
                    sctx.stage_directives.append(
                        f"[STAGE DIRECTION — FRIENDLY SPIRIT SPARRING DRILL]: Non-lethal sparring drill completed "
                        f"({spar_res.get('buff_name', 'Stance')}, +{spar_res.get('xp_gained', 0)} XP, +3 Court standing, 0 HP harm)."
                    )
                else:
                    sctx.pending_folklore_ops["sparring_drill"] = {
                        "node_id": active_stage_nid,
                        "stat": spar_stat,
                        "user_id": spar_uid,
                    }
                    sctx.stage_directives.append(
                        "[STAGE DIRECTION — FRIENDLY SPIRIT SPARRING DRILL]: Non-lethal sparring practice begins in the courtyard (Sanctuary Pact exempt; zero lethal risk)."
                    )
            elif is_hostile_verb and in_crossroads_truce:
                if sctx.persist_db:
                    truce_res = resolve_crossroads_neutral_truce_ejection(
                        sctx.sess_id,
                        turn_number=eff_turn_num,
                    )
                else:
                    sctx.pending_folklore_ops["crossroads_truce_ejection"] = True
                    truce_res = {
                        "expelled": True,
                        "ejected_node_id": "sub_wilds_ward_camp",
                        "ejected_location": db.format_node_tiered_location(sctx.sess_id, "sub_wilds_ward_camp")
                        or "The Weeping Bleedwood — Untamed Spirit Wilds ➔ Joint Ward-Stone Perimeter Camp ➔ Joint Frontier Ward-Stone Triage Camp",
                        "prompt_directive": (
                            "[STAGE DIRECTION — DUSK CONFLUENCE NEUTRAL TRUCE]: Market wardens dissolve the brawl beneath golden "
                            "truce-lanterns, escorting the party 15 minutes down the mist-path to the Joint Ward-Stone Perimeter Camp without banishing either village."
                        ),
                    }
                if truce_res.get("expelled"):
                    sctx.is_movement = True
                    sctx.effective_node_id = truce_res["ejected_node_id"]
                    sctx.effective_location = truce_res["ejected_location"]
                    sctx.movement_dest_str = sctx.effective_location
                    sctx.focal_point = None
                    sctx.stage_directives.append(truce_res["prompt_directive"])
            elif is_hostile_verb and sanctuary_vk:
                if sctx.persist_db:
                    expel_res = apply_sanctuary_treaty_violation(
                        sctx.sess_id,
                        sanctuary_vk,
                        turn_number=eff_turn_num,
                        session=sctx.session,
                    )
                else:
                    expel_res = preview_sanctuary_treaty_violation(
                        sctx.sess_id,
                        sanctuary_vk,
                        session=sctx.session,
                    )
                    if expel_res.get("expelled"):
                        sctx.pending_folklore_ops["treaty_violation_village"] = sanctuary_vk
                if expel_res.get("expelled"):
                    sctx.is_movement = True
                    sctx.effective_node_id = expel_res["ejected_node_id"]
                    sctx.effective_location = expel_res["ejected_location"]
                    sctx.movement_dest_str = sctx.effective_location
                    sctx.focal_point = None
                    sctx.stage_npcs = [
                        n for n in sctx.stage_npcs
                        if not (
                            (n.get("basic_info") or {}).get("is_folklore_villager")
                            or (n.get("basic_info") or {}).get("anomalous_npc_tag") == "folklore_villager"
                        )
                    ]
                    sctx.seen_stage_names = {_get_npc_name(n).strip().lower() for n in sctx.stage_npcs if _get_npc_name(n)}
                    sctx.stage_directives.append(expel_res["prompt_directive"])
            else:
                ley_res = maybe_evaluate_leyline_passage(
                    sctx.sess_id,
                    session=sctx.session,
                    actions=sctx.actions,
                    party=sctx.party,
                    turn_number=eff_turn_num,
                    persist_db=sctx.persist_db,
                )
                if ley_res and ley_res.get("unlocked"):
                    if not sctx.persist_db:
                        sctx.pending_folklore_ops["unlock_leyline_reason"] = str(ley_res.get("reason") or "leyline_attuned")
                    sctx.stage_directives.append(
                        "[STAGE DIRECTION — LEYLINE SPIRIT PASSAGE ATTUNED]: The hidden mountain root-arch and azure foxfire shrine resonate in unison, "
                        "opening a 2-minute Leyline Spirit Passage linking Sato-no-Inari and Kampung Kayangan!"
                    )

                if active_stage_nid and not sctx.access_gate_info.get("gated"):
                    folklore_candidate_nodes = (
                        set(VEILED_INNER_ROOM_IDS["kitsune"])
                        | set(VEILED_INNER_ROOM_IDS["bunian"])
                        | set(VEILED_INNER_ROOM_IDS["ghoul"])
                        | {
                            "loc_et_fox_torii_tunnel",
                            "loc_bunian_threshold_glade",
                            "sub_uc_black_font",
                            "loc_es_lantern_tea_street",
                            "sub_es_lantern_steps",
                            "loc_es_bamboo_footbath_bridge",
                            "sub_es_vermilion_bridge",
                            "loc_forest_trails",
                            "sub_trail_gateway",
                            "sub_cedar_bridge",
                            "loc_hosp_emergency_triage",
                            "loc_hosp_morgue",
                            "sub_crypt_ossuary",
                            "sub_uc_salvage_stalls",
                            "sub_uc_tunnel_cantina",
                        }
                    )
                    in_spirit_now = is_node_in_spirit_realm(sctx.sess_id, active_stage_nid)
                    curr_min_fk = int(sctx.session.get("current_minute", 480) or 480)
                    if in_spirit_now and (
                        active_stage_nid.startswith((
                            "loc_crossroads_", "sub_crossroads_",
                            "loc_wilds_", "sub_wilds_",
                            "loc_peaks_", "sub_peaks_",
                            "loc_mire_", "sub_mire_",
                            "loc_boneyard_", "sub_boneyard_",
                        ))
                    ):
                        ensure_spirit_crossroads_roster(sctx.sess_id, session=sctx.session, persist_db=sctx.persist_db)
                        if sctx.persist_db:
                            xr_here = hydrate_crossroads_cast_for_node(
                                sctx.sess_id,
                                active_stage_nid,
                                current_minute=curr_min_fk,
                                turn_number=eff_turn_num,
                            )
                        else:
                            xr_here = get_scheduled_crossroads_npcs_for_node(
                                sctx.sess_id,
                                active_stage_nid,
                                current_minute=curr_min_fk,
                                session=sctx.session,
                                persist_db=False,
                            )
                            if xr_here:
                                sctx.pending_folklore_ops["hydrate_crossroads_node"] = {
                                    "node_id": active_stage_nid,
                                    "current_minute": curr_min_fk,
                                }
                        for x_ct in xr_here:
                            if len(sctx.stage_npcs) >= 5:
                                break
                            x_nm = _get_npc_name(x_ct)
                            if not x_nm or x_nm.strip().lower() in sctx.seen_stage_names:
                                continue
                            x_bi = x_ct.get("basic_info") if isinstance(x_ct.get("basic_info"), dict) else {}
                            sctx.add_stage_npc({
                                "npc_id": x_ct.get("npc_id"),
                                "name": x_nm,
                                "role": x_ct.get("role") or x_bi.get("role") or "Spirit Conduit Resident",
                                "race": x_ct.get("race") or x_bi.get("race") or "",
                                "gender": x_ct.get("gender") or x_bi.get("gender") or "",
                                "appearance": x_ct.get("appearance") or {},
                                "basic_info": x_bi,
                                "relationship_score": x_ct.get("relationship_score", 0),
                                "track": x_ct.get("track", "platonic"),
                                "status_effects": ["Present"],
                                "stage_role": "room_bystander",
                                "attention_ring": "ring_3_bystander",
                            })
                    if active_stage_nid in folklore_candidate_nodes or in_spirit_now:
                        if sctx.persist_db:
                            villagers_here = hydrate_village_cast_for_node(
                                sctx.sess_id,
                                active_stage_nid,
                                current_minute=curr_min_fk,
                                turn_number=eff_turn_num,
                            )
                        else:
                            villagers_here = get_scheduled_villagers_for_node(
                                sctx.sess_id,
                                active_stage_nid,
                                current_minute=curr_min_fk,
                                session=sctx.session,
                                persist_db=False,
                            )
                            if villagers_here:
                                sctx.pending_folklore_ops["hydrate_node"] = {
                                    "node_id": active_stage_nid,
                                    "current_minute": curr_min_fk,
                                }
                        if villagers_here and sctx.persist_db:
                            sctx.cached_stage_contacts = None
                        fk_added = 0
                        for v_ct in villagers_here:
                            if fk_added >= 3 or len(sctx.stage_npcs) >= 5:
                                break
                            v_nm = _get_npc_name(v_ct)
                            if not v_nm or v_nm.strip().lower() in sctx.seen_stage_names:
                                continue
                            v_bi = v_ct.get("basic_info") if isinstance(v_ct.get("basic_info"), dict) else {}
                            sctx.add_stage_npc({
                                "npc_id": v_ct.get("npc_id"),
                                "name": v_nm,
                                "role": v_ct.get("role") or v_bi.get("role") or "Folklore Resident",
                                "race": v_ct.get("race") or v_bi.get("race") or "",
                                "gender": v_ct.get("gender") or v_bi.get("gender") or "",
                                "appearance": v_ct.get("appearance") or {},
                                "basic_info": v_bi,
                                "relationship_score": v_ct.get("relationship_score", 0),
                                "track": v_ct.get("track", "platonic"),
                                "status_effects": ["Present"],
                                "stage_role": "room_bystander",
                                "attention_ring": "ring_2_attentive_peer" if (v_bi.get("is_sovereign") or v_bi.get("is_royal_heir")) else "ring_3_bystander",
                            })
                            fk_added += 1

                        has_ghoul_wanderer = any(
                            "ghoul" in str(v.get("folklore_village") or v.get("race") or "").lower()
                            for v in (villagers_here or [])
                        )
                        if villagers_here and (has_ghoul_wanderer or (540 <= (curr_min_fk % 1440) <= 1020)) and not in_spirit_now and active_stage_nid not in (
                            set(VEILED_INNER_ROOM_IDS["kitsune"]) | set(VEILED_INNER_ROOM_IDS["bunian"]) | set(VEILED_INNER_ROOM_IDS["ghoul"])
                        ):
                            chk_fk = lead_act_dict.get("check")
                            chk_fk_tier = str(
                                (chk_fk.get("tier") if isinstance(chk_fk, dict) else getattr(chk_fk, "tier", ""))
                                if chk_fk is not None else ""
                            ).lower()
                            chk_fk_req = int(
                                lead_act_dict.get("requirement")
                                or (
                                    (chk_fk.get("dc") if isinstance(chk_fk, dict) else getattr(chk_fk, "dc", 0))
                                    if chk_fk is not None else 0
                                )
                                or 0
                            )
                            fk_target_mentioned = bool(
                                any(
                                    kw in act_text_combined
                                    for kw in (
                                        "glamour", "disguise", "illusion", "tell", "suzu", "cempaka", "serunai",
                                        "signet", "catacomb", "myrrh", "canine", "fang", "ghoul",
                                        "ear", "tail", "shadow", "wanderer", "stranger", "traveller", "traveler",
                                        "spirit", "fox", "bunian",
                                    )
                                )
                                or any(
                                    tok in act_text_combined
                                    for v in villagers_here
                                    for tok in (_get_npc_name(v) or "").lower().split()
                                    if len(tok) >= 3
                                )
                            )
                            fk_per_ok = bool(
                                str(lead_act_dict.get("stat") or "").upper() == "PER"
                                and chk_fk_tier in ("critical_success", "crit_success", "success", "partial_success")
                                and (fk_target_mentioned or chk_fk_req >= 13)
                                and not (0 < chk_fk_req < 13 and not fk_target_mentioned)
                            )
                            fk_favor_ok = any(
                                fw in act_text_combined
                                for fw in ("help ", "assist ", "offer ", "share tea", "guide ", "return ", "favor")
                            ) and fk_target_mentioned
                            if fk_per_ok or fk_favor_ok:
                                lead_uid = int(
                                    (sctx.party[0][0].get("user_id") if (sctx.party and sctx.party[0] and isinstance(sctx.party[0][0], dict)) else 0)
                                    or sctx.session.get("host_user_id")
                                    or 0
                                )
                                glam_res = resolve_glamour_wanderer_interaction(
                                    sctx.sess_id,
                                    active_stage_nid,
                                    current_minute=curr_min_fk,
                                    per_passed=fk_per_ok,
                                    favor_completed=fk_favor_ok,
                                    user_id=lead_uid,
                                    persist_db=sctx.persist_db,
                                    turn_number=eff_turn_num,
                                )
                                if glam_res.get("token_granted"):
                                    if sctx.persist_db:
                                        sctx.cached_stage_contacts = None
                                    else:
                                        sctx.pending_folklore_ops["glamour_grant"] = {
                                            "node_id": active_stage_nid,
                                            "current_minute": curr_min_fk,
                                            "per_passed": fk_per_ok,
                                            "favor_completed": fk_favor_ok,
                                            "user_id": lead_uid,
                                        }
                                    sctx.stage_directives.append(
                                        f"[STAGE DIRECTION — FOLKLORE GLAMOUR GIFT]: Impressed by your courtesy and insight, "
                                        f"{(glam_res.get('villager') or {}).get('name', 'the disguised spirit')} smiles knowingly and presses "
                                        f"a sacred {glam_res['token_name']} into your hand as a token of safe passage."
                                    )
        except Exception as _fk_stage_err:
            log.debug("Folklore stage hook skipped: %s", _fk_stage_err)


def _stage_patron_dwelling_and_astral_presence(sctx: _PreTurnStageContext) -> None:
    """Stage isolated dwelling-bound Patron NPCs or private Sanctuary Astral Communion projections."""
    if not sctx.sess_id:
        return
    try:
        from mechanics.magic.pacts import (
            BLACK_MARKET_ROTATION_IDS,
            build_patron_npc_actor,
            build_patron_scene_directives,
            get_patron_by_id,
            has_companion_vault_sponsorship,
            is_entity_contracts_scenario,
            is_patron_allowed_in_scenario,
            resolve_dwelling_patron_id,
        )
        if not is_entity_contracts_scenario(sctx.scen_key):
            return

        # Idempotent backfill for existing campaigns: run inline only when persist_db=True,
        # otherwise stage for apply_outcome's atomic UnitOfWork so live preparation stays read-only.
        if not sctx.session.get("_patron_dwellings_synced_v1"):
            if sctx.persist_db:
                try:
                    db.ensure_session_patron_dwellings_seeded(sctx.sess_id, sctx.scen_key)
                    db.refresh_stale_folklore_contract_schedules(sctx.sess_id)
                    sctx.session["_patron_dwellings_synced_v1"] = True
                    db.update_session(sctx.sess_id, extra={"_patron_dwellings_synced_v1": True})
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as exc:
                    log.debug("Patron dwelling backfill skipped for session %s: %s", sctx.sess_id, exc)
            else:
                sctx.pending_roster_ops["patron_dwelling_backfill"] = {"scen_key": sctx.scen_key}

        active_nid = str((sctx.effective_node_id or "") or sctx.session.get("current_node_id") or "").strip()
        cur_day = max(1, int(sctx.session.get("current_day") or 1))
        cur_min = int(sctx.session.get("current_minute") or 480)
        contained_records = list(sctx.session.get("contained_anomalies_log") or [])
        host_uid = int(sctx.session.get("host_user_id") or 0)
        char = db.get_character(host_uid, session_id=sctx.sess_id) if host_uid else {}
        active_pacts = db.get_player_active_pacts(sctx.sess_id, host_uid) if host_uid else []
        pacts_by_pid = {str(p.get("patron_id") or ""): p for p in active_pacts if isinstance(p, dict)}
        enemies_alive = [
            e for e in (sctx.session.get("nearby_enemies") or ())
            if isinstance(e, dict) and int(e.get("hp", 0) or 0) > 0
        ]

        staged_patron_npcs: list[dict] = []

        # 1. Clear or re-stage Sanctuary Astral Communion projection
        astral_info = sctx.session.get("_active_astral_patron")
        if isinstance(astral_info, dict) and astral_info.get("patron_id"):
            ast_pid = str(astral_info["patron_id"]).strip()
            ast_nid = str(astral_info.get("node_id") or "").strip()
            if (
                sctx.has_exited_convo
                or enemies_alive
                or (sctx.is_movement and ast_nid and active_nid and active_nid != ast_nid)
                or ast_pid not in pacts_by_pid
            ):
                sctx.session.pop("_active_astral_patron", None)
                if sctx.persist_db:
                    db.update_session(sctx.sess_id, extra={"_active_astral_patron": None})
                else:
                    sctx.relocation_extra_updates["_active_astral_patron"] = None
                _expired_names_low: set[str] = set()
                _kept_stage_npcs: list[dict] = []
                for _sn_ast in sctx.stage_npcs:
                    if isinstance(_sn_ast, dict) and _sn_ast.get("is_astral_communion"):
                        _sn_pid = str(_sn_ast.get("patron_id") or "").strip()
                        if not _sn_pid or _sn_pid == ast_pid:
                            _exp_nm = _get_npc_name(_sn_ast).strip()
                            if _exp_nm:
                                _expired_names_low.add(_exp_nm.lower())
                                sctx.seen_stage_names.discard(_exp_nm.lower())
                            continue
                    _kept_stage_npcs.append(_sn_ast)
                sctx.stage_npcs = _kept_stage_npcs
                if _expired_names_low:
                    sctx.new_partners = [
                        _np for _np in sctx.new_partners
                        if str(_np or "").strip().lower() not in _expired_names_low
                    ]
            else:
                ast_pat = get_patron_by_id(
                    ast_pid,
                    scenario_or_key=sctx.scen_key,
                    contained_records=contained_records,
                )
                if ast_pat and is_patron_allowed_in_scenario(ast_pat, sctx.scen_key):
                    ast_actor = build_patron_npc_actor(
                        ast_pat,
                        char=char,
                        is_astral_communion=True,
                        is_bound_to_player=True,
                        bound_contract_row=pacts_by_pid.get(ast_pid),
                        scenario_or_key=sctx.scen_key,
                    )
                    sctx.add_stage_npc(ast_actor)
                    if ast_actor["name"] not in sctx.new_partners:
                        sctx.new_partners.append(ast_actor["name"])
                    staged_patron_npcs.append(ast_actor)

        # 2. Dwelling-bound Patron NPC (fixed cell, wild dwelling, captured specimen, or rotating auction cage)
        if active_nid and not sctx.access_gate_info.get("gated"):
            n_state = db.get_world_node_state(sctx.sess_id, active_nid) or {}
            if n_state.get("is_patron_dwelling"):
                allowed_rotation = [
                    pid
                    for pid in BLACK_MARKET_ROTATION_IDS
                    if (
                        (p_cand := get_patron_by_id(pid, scenario_or_key=sctx.scen_key))
                        and is_patron_allowed_in_scenario(p_cand, sctx.scen_key)
                    )
                ]
                dwell_pid = resolve_dwelling_patron_id(
                    n_state,
                    session_id=sctx.sess_id,
                    current_day=cur_day,
                    rotation_pool=allowed_rotation,
                )
                if dwell_pid:
                    # Enforce legal vault membership/sponsorship/rank-3+ or outlaw membership/sponsorship/raid access
                    f_gate = str(n_state.get("faction_gate") or "").strip().lower()
                    authorized = True
                    if f_gate and not sctx.access_gate_info.get("force_open"):
                        from mechanics.social.factions.factions_engine import (
                            ANOMALOUS_OUTLAW_ARCHETYPES,
                            get_anomalous_faction_state,
                        )
                        f_st = get_anomalous_faction_state(sctx.sess_id, user_id=host_uid, persist_db=False)
                        p_arch = str(f_st.get("faction_archetype_key") or "").strip().lower()
                        p_rank = int(f_st.get("rank_tier") or f_st.get("rank") or 1)
                        sponsored, _ = has_companion_vault_sponsorship(sctx.session, host_uid, f_gate)
                        is_outlaw = f_gate in ANOMALOUS_OUTLAW_ARCHETYPES
                        is_raiding = bool(sctx.session.get("is_raiding_outlaw_hq") or n_state.get("breached_by_player"))
                        authorized = (
                            (p_arch == f_gate)
                            or sponsored
                            or (not is_outlaw and p_arch not in ANOMALOUS_OUTLAW_ARCHETYPES and p_rank >= 3)
                            or (is_outlaw and is_raiding)
                        )
                    if authorized:
                        dwell_pat = get_patron_by_id(
                            dwell_pid,
                            scenario_or_key=sctx.scen_key,
                            contained_records=contained_records,
                        )
                        if dwell_pat and is_patron_allowed_in_scenario(dwell_pat, sctx.scen_key):
                            # Avoid duplicate staging when astral communion already matches this dwelling patron
                            if not any(sn.get("patron_id") == dwell_pid for sn in staged_patron_npcs):
                                is_bound = dwell_pid in pacts_by_pid
                                spurned = db.is_patron_spurned_for_holder(sctx.sess_id, host_uid, dwell_pid) if host_uid else False
                                ex_row = db.get_exclusive_tier3_holder(
                                    sctx.sess_id, dwell_pid, exclude_holder_id=str(host_uid)
                                ) if host_uid else None
                                ex_holder = (
                                    str((ex_row.get("metadata") or {}).get("holder_name") or ex_row.get("holder_id"))
                                    if ex_row else ""
                                )
                                dwell_actor = build_patron_npc_actor(
                                    dwell_pat,
                                    char=char,
                                    is_containment_chamber=bool(n_state.get("is_containment_chamber")),
                                    is_astral_communion=False,
                                    is_bound_to_player=is_bound,
                                    bound_contract_row=pacts_by_pid.get(dwell_pid),
                                    is_spurned=spurned,
                                    exclusive_tier3_holder=ex_holder,
                                    scenario_or_key=sctx.scen_key,
                                )
                                sctx.add_stage_npc(dwell_actor)
                                if sctx.is_movement and not sctx.has_exited_convo and dwell_actor["name"] not in sctx.new_partners:
                                    sctx.new_partners.append(dwell_actor["name"])
                                staged_patron_npcs.append(dwell_actor)

        if staged_patron_npcs:
            for p_dir in build_patron_scene_directives(
                staged_patron_npcs,
                current_minute=cur_min,
                scenario_or_key=sctx.scen_key,
            ):
                if p_dir and p_dir not in sctx.stage_directives:
                    sctx.stage_directives.append(p_dir)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as _pat_stage_err:
        log.debug("Patron staging skipped: %s", _pat_stage_err)


def stage_pre_turn_presence(sctx: _PreTurnStageContext) -> None:
    """Stage NPCs for arrival vs same-location turns, threshold gates, witnesses, and folklore realms."""
    if sctx.is_movement:
        _stage_movement_presence(sctx)
    else:
        curr_day, curr_node_id_val = _stage_same_location_presence(sctx)
        _evaluate_multi_turn_threshold_gate(sctx, curr_day, curr_node_id_val)
    _stage_active_quest_witnesses(sctx)
    _stage_folklore_village_presence(sctx)
    _stage_patron_dwelling_and_astral_presence(sctx)


def apply_scene_tension_timer_and_isolation(sctx: _PreTurnStageContext) -> None:
    """Tick deterministic scene tension timers, enforce confidential rendezvous isolation, and add crowd flavor."""
    from game_engine.npcs.dialogue_tracking import evaluate_and_tick_scene_tension_timer
    tension_res = evaluate_and_tick_scene_tension_timer(
        sctx.session, actions=sctx.actions, is_movement=sctx.is_movement, access_gated=bool(sctx.access_gate_info.get("gated"))
    )
    if tension_res.get("spawned_patrol_npc"):
        sctx.add_stage_npc(tension_res["spawned_patrol_npc"])
        p_nm = tension_res["spawned_patrol_npc"].get("name")
        if p_nm and p_nm not in sctx.new_partners:
            sctx.new_partners.append(p_nm)
    if tension_res.get("spawned_hostile_enemy"):
        curr_hostiles = sctx.session.setdefault("nearby_enemies", [])
        if not any(_get_npc_name(m).lower() == tension_res["spawned_hostile_enemy"].get("name", "").lower() for m in curr_hostiles if isinstance(m, dict)):
            curr_hostiles.append(tension_res["spawned_hostile_enemy"])
    if tension_res.get("stage_direction"):
        sctx.stage_directives.append(tension_res["stage_direction"])

    # Invariant 4: Stage Isolation for confidential / romantic 1-on-1 dates
    if sctx.has_confidential_rendezvous and sctx.rendezvous_participant_names:
        from game_engine.npcs.dialogue_tracking import is_npc_invited_in_action
        filtered_stage = []
        isolated_any = False
        for snpc in sctx.stage_npcs:
            s_name = (snpc.get("name") or "").strip().lower()
            if s_name in sctx.rendezvous_participant_names or is_npc_invited_in_action(s_name, sctx.actions):
                filtered_stage.append(snpc)
            elif snpc.get("role") == "Rendezvous Partner":
                filtered_stage.append(snpc)
            else:
                sctx.seen_stage_names.discard(s_name)
                isolated_any = True
        sctx.stage_npcs = filtered_stage
        if isolated_any:
            sctx.stage_directives.append(
                "[STAGE DIRECTION — PRIVATE RENDEZVOUS]: Confidential 1-on-1 meetup. Party companions step aside and wait in the outer antechamber."
            )

    # Tier 6 Ambient Crowd Flavor Directive (unnamed venue crowd or Tier 5 overflow crowd per F2)
    if sctx.crowd_flavor and not sctx.access_gate_info.get("gated"):
        crowd_dir = (
            f"[AMBIENT CROWD FLAVOR — UNNAMED BACKGROUND ONLY]: {sctx.crowd_flavor} "
            "Background figures beyond the named scene cast are unnamed atmosphere only — do NOT invent or name unrepresented individuals."
        )
        if crowd_dir not in sctx.stage_directives:
            sctx.stage_directives.append(crowd_dir)
