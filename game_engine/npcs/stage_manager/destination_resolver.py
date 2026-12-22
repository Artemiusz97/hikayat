"""Pre-turn spatial destination resolution, realm routing, micro-positioning, and stealth eviction.

Belongs here: combat retreat routing, party cohesion / privacy-nudge deflection,
freeform & graph pathfinding, starship/chinatown shortcut actions, realm companion warding,
hydrated legacy fallback, prop anchor positioning, and restricted-zone stealth eviction.
Does not belong here: 6-tier NPC presence resolution (`presence_staging.py`) or role spawning (`role_spawning.py`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional
import json
import logging
import re

import db
from game_engine.core import _get_npc_name
from game_engine.npcs.presence import classify_scene_npcs
from mechanics.combat import is_in_combat
from mechanics.world.locations import (
    extract_movement_destination,
    parse_tiered_location,
    resolve_player_actor_key,
)

from .helpers import (
    _PreTurnStageContext,
    _resolve_action_anchor_update,
    _resolve_active_turn_1based,
    _resolve_anchor_char_name,
)

log = logging.getLogger(__name__)

_ALLOWED_FREEFORM_MOVE_INTENTS = (
    "",
    "general_action",
    "movement",
    "travel",
    "fast_travel",
    "move",
    "social_invite",
    "accompanied_travel",
    "dialogue_init",
)


@dataclass
class _MoveResolutionState:
    """Intermediate movement and relocation state shared across destination-resolution helpers."""

    target_nid: Optional[str] = None
    target_loc_candidate: Optional[str] = None
    target_realm_candidate: str = ""
    vessel_realm_candidate: str = ""
    move_sub_intent: str = ""
    move_action_dict: dict[str, Any] = field(default_factory=dict)
    move_action_lbl: str = ""
    move_action_intent: str = ""
    is_privacy_action: bool = False
    privacy_partner_name: str = ""
    privacy_check_passed: bool = True
    priv_nudge_act: Optional[dict[str, Any]] = None
    curr_nid: Optional[str] = None
    curr_realm_id: str = ""
    gv: Any = None
    vessel_action_handled: bool = False


def _resolve_combat_flee(sctx: _PreTurnStageContext) -> None:
    """Resolve combat retreat / flee movement back to the previous spatial node."""
    is_flee = any(
        (isinstance(a, dict) and (a.get("sub_intent") == "combat_flee" or a.get("intent") == "combat_flee"))
        for a in (sctx.actions or [])
    )
    if is_flee and sctx.sess_id:
        from mechanics.world.locations.pathfinding import resolve_flee_destination
        curr_nid = sctx.session.get("current_node_id") or db.resolve_node_id_from_location(sctx.sess_id, sctx.raw_curr)
        prev_nid = sctx.session.get("previous_node_id") or (sctx.session.get("extra") or {}).get("previous_node_id")
        flee_nid, flee_loc = resolve_flee_destination(sctx.sess_id, curr_nid, prev_nid)
        if flee_nid and flee_loc:
            sctx.is_movement = True
            sctx.effective_location = flee_loc
            sctx.effective_node_id = flee_nid
            sctx.movement_dest_str = flee_loc
            sctx.stage_directives.append(f"[STAGE DIRECTION — COMBAT RETREAT]: Fled combat back to {flee_loc}.")


def _check_party_cohesion_and_privacy_nudge(
    sctx: _PreTurnStageContext,
    mstate: _MoveResolutionState,
) -> None:
    """Apply multiplayer local-first deferral and privacy-nudge deflection checks."""
    from mechanics.world.locations.movement import is_movement_action

    if len(sctx.actions) > 1:
        move_reqs = 0
        local_reqs = 0
        for a_chk in sctx.actions:
            a_lbl_chk = a_chk.get("label", "") if isinstance(a_chk, dict) else str(a_chk)
            a_int_chk = str(a_chk.get("intent") or "").strip().lower() if isinstance(a_chk, dict) else ""
            is_a_move = bool(
                (isinstance(a_chk, dict) and (a_chk.get("target_node_id") or a_chk.get("target_location")))
                or (a_int_chk in _ALLOWED_FREEFORM_MOVE_INTENTS and is_movement_action(a_lbl_chk))
            )
            if is_a_move:
                move_reqs += 1
            else:
                local_reqs += 1
        if move_reqs > 0 and local_reqs > 0:
            sctx.party_cohesion_deferred = True
            sctx.session["travel_minutes_elapsed"] = 0
            sctx.stage_directives.append(
                "[STAGE DIRECTION — PARTY COHESION]: Party movement deferred because a teammate is acting locally in the current room."
            )

    mstate.priv_nudge_act = next(
        (a for a in sctx.actions if isinstance(a, dict) and (
            a.get("_privacy_nudge")
            or a.get("is_privacy_nudge")
            or str(a.get("sub_intent") or "").lower() in ("privacy_nudge", "relocate_discreet", "relocate_private")
            or "for privacy" in str(a.get("label") or "").lower()
        )),
        None
    )

    if mstate.priv_nudge_act and not sctx.party_cohesion_deferred:
        mstate.is_privacy_action = True
        mstate.privacy_partner_name = str(mstate.priv_nudge_act.get("target_npc") or sctx.session.get("dialogue_partner") or "")
        chk_obj = mstate.priv_nudge_act.get("check")
        chk_tier = str(
            (chk_obj.get("tier") if isinstance(chk_obj, dict) else getattr(chk_obj, "tier", ""))
            if chk_obj is not None
            else mstate.priv_nudge_act.get("tier", "")
        ).lower()
        chk_failed = chk_tier in ("fail", "failure", "crit_fail", "critical_failure") or (
            chk_obj is not None
            and not bool(chk_obj.get("succeeded", True) if isinstance(chk_obj, dict) else getattr(chk_obj, "succeeded", True))
        )
        if mstate.priv_nudge_act.get("success") is False:
            chk_failed = True

        if chk_failed:
            mstate.privacy_check_passed = False
            mstate.target_nid = None
            mstate.target_loc_candidate = None
            mstate.move_action_lbl = ""
            mstate.move_action_intent = ""
            p_display = mstate.privacy_partner_name or "Your partner"
            p_key = re.sub(r'[^a-z0-9_]+', '_', p_display.lower().strip())
            is_priv_reloc = (
                str(mstate.priv_nudge_act.get("sub_intent") or "").strip().lower() == "relocate_private"
                or str(mstate.priv_nudge_act.get("_relocation_tier") or "").strip().lower() == "private"
            )
            on_shift_deflect = bool(mstate.priv_nudge_act.get("_partner_on_shift"))
            if not on_shift_deflect and sctx.sess_id and mstate.privacy_partner_name:
                try:
                    from mechanics.world.locations.relocation import _is_partner_on_active_shift

                    on_shift_deflect, _ = _is_partner_on_active_shift(
                        int(sctx.sess_id), mstate.privacy_partner_name, None, sctx.session
                    )
                except Exception:
                    on_shift_deflect = False
            if on_shift_deflect:
                sctx.stage_directives.append(
                    f"[STAGE DIRECTION — PRIVACY DEFLECTED]: {p_display} is currently on shift and cannot step away from their post right now, politely declining. The conversation remains in {sctx.raw_curr}."
                )
            else:
                sctx.stage_directives.append(
                    f"[STAGE DIRECTION — PRIVACY DEFLECTED]: {p_display} politely declines or deflects moving to a more private spot right now. The conversation remains in {sctx.raw_curr}."
                )
            sctx.session["travel_minutes_elapsed"] = 0
            if "extra" not in sctx.session or not isinstance(sctx.session["extra"], dict):
                sctx.session["extra"] = {}
            defl_stamp = (
                int(sctx.session.get("current_day", 1) or 1),
                int(sctx.session.get("current_minute", 480) or 480),
            )
            if is_priv_reloc:
                sctx.session["extra"][f"private_deflected_{p_key}"] = defl_stamp
                sctx.relocation_extra_updates[f"private_deflected_{p_key}"] = list(defl_stamp)
            else:
                sctx.session["extra"][f"discreet_deflected_{p_key}"] = defl_stamp
                sctx.session["extra"][f"privacy_deflected_{p_key}"] = defl_stamp
                sctx.relocation_extra_updates[f"discreet_deflected_{p_key}"] = list(defl_stamp)
                sctx.relocation_extra_updates[f"privacy_deflected_{p_key}"] = list(defl_stamp)
        elif mstate.priv_nudge_act.get("_relocate_no_target"):
            mstate.target_nid = None
            mstate.target_loc_candidate = None
            mstate.move_action_lbl = ""
            mstate.move_action_intent = ""
            p_display = mstate.privacy_partner_name or "your partner"
            sctx.stage_directives.append(
                f"[STAGE DIRECTION — NO NEARBY PRIVATE SPOT]: No other private or secluded room exists nearby. Remain in the current room with {p_display}; do NOT invent a non-existent stairwell/room or send {p_display} away."
            )
            sctx.session["travel_minutes_elapsed"] = 0


def _scan_actions_and_match_destination(
    sctx: _PreTurnStageContext,
    mstate: _MoveResolutionState,
) -> None:
    """Scan player actions for explicit/freeform/waypoint/follow destinations and hybrid probes."""
    from mechanics.world.locations.movement import is_movement_action

    _reloc_no_tgt = bool(mstate.priv_nudge_act and mstate.priv_nudge_act.get("_relocate_no_target"))
    if not sctx.party_cohesion_deferred and not _reloc_no_tgt and not (mstate.is_privacy_action and not mstate.privacy_check_passed):
        for a in sctx.actions:
            if not isinstance(a, dict):
                a_lbl = str(a)
                if is_movement_action(a_lbl) and not mstate.move_action_lbl:
                    mstate.move_action_lbl = a_lbl
                continue
            a_lbl = str(a.get("label") or "")
            a_int = str(a.get("intent") or "").strip().lower()
            a_sub_int = str(a.get("sub_intent") or "").strip().lower()
            if a_sub_int in (
                "portal_cross",
                "starship_jump",
                "recall_starship",
                "unseal_chinatown_shortcut",
                "overland_spirit_trail",
            ):
                mstate.move_sub_intent = a_sub_int
                mstate.move_action_dict = dict(a)
                mstate.target_realm_candidate = str(a.get("target_realm_id") or "").strip()
                mstate.vessel_realm_candidate = str(a.get("vessel_realm_id") or "").strip()
            if a.get("target_node_id"):
                mstate.target_nid = a["target_node_id"]
                if not mstate.move_action_dict:
                    mstate.move_action_dict = dict(a)
                mstate.move_action_lbl = a_lbl
                mstate.move_action_intent = a_int or "movement"
                if not mstate.target_realm_candidate:
                    mstate.target_realm_candidate = str(a.get("target_realm_id") or "").strip()
                if not mstate.vessel_realm_candidate:
                    mstate.vessel_realm_candidate = str(a.get("vessel_realm_id") or "").strip()
                break
            if a.get("target_location"):
                mstate.target_loc_candidate = a["target_location"]
                mstate.move_action_lbl = a_lbl
                mstate.move_action_intent = a_int or "movement"
                break
            if a_int in _ALLOWED_FREEFORM_MOVE_INTENTS and is_movement_action(a_lbl) and not mstate.move_action_lbl:
                mstate.move_action_lbl = a_lbl
                mstate.move_action_intent = a_int

    mstate.curr_nid = sctx.session.get("current_node_id") or (db.resolve_node_id_from_location(sctx.sess_id, sctx.raw_curr) if sctx.sess_id else None)
    mstate.gv = sctx.get_gv()
    mstate.curr_realm_id = ""
    if sctx.sess_id and mstate.curr_nid:
        try:
            if mstate.gv is not None and mstate.gv.nodes_by_id:
                mstate.curr_realm_id = mstate.gv.realm_id_by_node.get(str(mstate.curr_nid), "")
            else:
                from mechanics.world.locations.realms import get_node_realm_id
                mstate.curr_realm_id = get_node_realm_id(sctx.sess_id, str(mstate.curr_nid))
        except Exception:
            mstate.curr_realm_id = ""

    if not sctx.party_cohesion_deferred and not (mstate.is_privacy_action and not mstate.privacy_check_passed) and not mstate.target_nid and mstate.target_loc_candidate and sctx.sess_id:
        mstate.target_nid = db.resolve_node_id_from_location(sctx.sess_id, mstate.target_loc_candidate, preferred_realm_id=mstate.curr_realm_id)

    # Freeform text matching (A10) — strictly gated on movement intent + word boundaries
    if not sctx.party_cohesion_deferred and not (mstate.is_privacy_action and not mstate.privacy_check_passed) and not mstate.target_nid and sctx.sess_id and mstate.curr_nid:
        from mechanics.world.locations.pathfinding import (
            match_freeform_spatial_destination,
            resolve_unmatched_movement_destination,
        )
        for a in sctx.actions:
            lbl = a.get("label", "") if isinstance(a, dict) else str(a)
            a_int = str(a.get("intent") or "").strip().lower() if isinstance(a, dict) else ""
            a_sub = str(a.get("sub_intent") or "").strip().lower() if isinstance(a, dict) else ""
            if (
                isinstance(a, dict)
                and (a_sub == "deduce_clues" or a.get("clue_pair_ids"))
                and not a.get("target_node_id")
                and not a.get("target_location")
            ):
                continue
            if a_int not in _ALLOWED_FREEFORM_MOVE_INTENTS:
                continue
            matched_nid = match_freeform_spatial_destination(
                sctx.sess_id,
                mstate.curr_nid,
                lbl,
                intent=a_int,
                graph_view=mstate.gv,
            )
            if matched_nid:
                mstate.target_nid = matched_nid
                break

        # If still not matched and action is "Follow <NPC>" / "Go with <NPC>" / quest action, check NPC's relocated/rendezvous/scheduled node or quest waypoint
        if not mstate.target_nid:
            for a in sctx.actions:
                lbl = a.get("label", "") if isinstance(a, dict) else str(a)
                lbl_low = lbl.lower()
                # 1. Quest waypoint target_location fallback if moving for a quest
                if isinstance(a, dict) and (a.get("is_quest_action") or a.get("quest_id")) and is_movement_action(lbl):
                    try:
                        from mechanics.world.waypoints.matching import resolve_effective_waypoint_location
                        for wp in db.get_all_session_active_waypoints(sctx.sess_id):
                            if wp.get("quest_id") == a.get("quest_id") and (a.get("sub_obj_id") is None or wp.get("sub_obj_id") == a.get("sub_obj_id")):
                                wp_loc = resolve_effective_waypoint_location(sctx.sess_id, wp) or wp.get("target_location", "")
                                if wp_loc:
                                    wp_nid = db.resolve_node_id_from_location(sctx.sess_id, wp_loc)
                                    if wp_nid and wp_nid != mstate.curr_nid:
                                        mstate.target_nid = wp_nid
                                        break
                    except Exception:
                        pass
                if mstate.target_nid:
                    break
                # 2. Accompanied "Follow <NPC>" / "Go with <NPC>" destination lookup
                if any(k in lbl_low for k in ("follow ", "go with ", "walk with ", "accompany ", "join ")):
                    cand_npc = (a.get("target_npc") if isinstance(a, dict) else "") or sctx.session.get("dialogue_partner") or ""
                    if not cand_npc:
                        m_f = re.search(r"\b(?:follow|go with|walk with|accompany|join)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", lbl)
                        if m_f:
                            cand_npc = m_f.group(1).strip()
                    if cand_npc:
                        reloc_map = (sctx.session.get("extra") or {}).get("npc_relocated_overrides") or {}
                        for rk, rv in reloc_map.items():
                            if cand_npc.lower() in rk.lower() or rk.lower() in cand_npc.lower():
                                r_loc = rv.get("location") if isinstance(rv, dict) else str(rv)
                                r_nid = db.resolve_node_id_from_location(sctx.sess_id, r_loc) if r_loc else None
                                if r_nid and r_nid != mstate.curr_nid:
                                    mstate.target_nid = r_nid
                                    break
                        if not mstate.target_nid:
                            try:
                                from mechanics.world.presence.npc_schedule import get_npc_scheduled_node_id
                                s_nid = get_npc_scheduled_node_id(
                                    {"name": cand_npc},
                                    current_minute=int(sctx.session.get("current_minute") or 480),
                                    current_day=int(sctx.session.get("current_day") or 1),
                                    scen_key=sctx.scen_key,
                                    session_id=sctx.sess_id,
                                )
                                if s_nid and s_nid != mstate.curr_nid:
                                    mstate.target_nid = s_nid
                            except Exception:
                                pass
                if mstate.target_nid:
                    break

        # Open-World vs. Campus Freeform Unmatched Destination Resolution (D10)
        if not mstate.target_nid and (mstate.target_loc_candidate or mstate.move_action_lbl):
            cand_act = sctx.actions[0] if sctx.actions else {}
            cand_lbl = mstate.move_action_lbl or (cand_act.get("label", "") if isinstance(cand_act, dict) else str(cand_act))
            # Check micro-positioning / hybrid sub-location first so local room props aren't flagged as invalid exits
            from mechanics.world.locations.seeds import get_detailed_node_props
            _probe_props = (
                get_detailed_node_props(
                    int(sctx.sess_id or 0),
                    str(mstate.curr_nid or ""),
                    scenario_key=sctx.scen_key,
                    props_ctx=mstate.gv.props_ctx if mstate.gv is not None else None,
                )
                if mstate.curr_nid
                else []
            )
            _probe_act = cand_act if isinstance(cand_act, dict) and cand_act.get("label") == cand_lbl else {"label": cand_lbl, "target_prop_slug": cand_act.get("target_prop_slug") if isinstance(cand_act, dict) else ""}
            _probe_cname = _resolve_anchor_char_name(cand_act, party=sctx.party)
            hybrid_probe = _resolve_action_anchor_update(
                _probe_act,
                sess_id=sctx.sess_id,
                raw_curr=sctx.raw_curr,
                curr_node_id=mstate.curr_nid,
                scen_key=sctx.scen_key,
                detailed_props=_probe_props,
                char_name=_probe_cname,
            )
            is_threshold_turn_back = any(k in cand_lbl.lower() for k in ("turn back", "step away", "step back", "return to campus"))
            if hybrid_probe.get("matched") and not (mstate.is_privacy_action and not mstate.privacy_check_passed):
                if hybrid_probe.get("kind") == "step_out":
                    _pa_step = {"focal_point": "", "anchor_prop_slug": "", "cover_active": False}
                    if _probe_cname:
                        _pa_step["char_name"] = _probe_cname
                    sctx.player_anchors[sctx.lead_act_key] = _pa_step
                    sctx.player_took_prop_anchor_this_turn = True
                    sctx.anchored_actor_keys.add(sctx.lead_act_key)
                    sctx.focal_point = ""
                    sctx.session["focal_point"] = ""
                    sctx.lead_anchor_shifted = True
                elif hybrid_probe.get("kind") == "focal_point":
                    _prev_a_p = dict(sctx.player_anchors.get(sctx.lead_act_key) or {})
                    _new_fp_p = str(hybrid_probe.get("focal_point") or "")
                    _new_slug_p = str(hybrid_probe.get("anchor_prop_slug") or "")
                    _new_cov_p = bool(hybrid_probe.get("cover_active", False))
                    sctx.focal_point = _new_fp_p
                    sctx.session["focal_point"] = sctx.focal_point
                    _pa_fp = {
                        "focal_point": _new_fp_p,
                        "anchor_prop_slug": _new_slug_p,
                        "cover_active": _new_cov_p,
                    }
                    if _probe_cname:
                        _pa_fp["char_name"] = _probe_cname
                    sctx.player_anchors[sctx.lead_act_key] = _pa_fp
                    sctx.player_took_prop_anchor_this_turn = True
                    sctx.anchored_actor_keys.add(sctx.lead_act_key)
                    if _prev_a_p.get("anchor_prop_slug") != _new_slug_p or _prev_a_p.get("focal_point") != _new_fp_p:
                        sctx.lead_anchor_shifted = True
                elif hybrid_probe.get("kind") == "architectural_room":
                    mstate.target_nid = hybrid_probe.get("node_id")
                    if hybrid_probe.get("location"):
                        mstate.target_loc_candidate = hybrid_probe["location"]
                        sctx.effective_location = hybrid_probe["location"]
                        sctx.movement_dest_str = sctx.effective_location
                        sctx.is_movement = True
                    if mstate.target_nid:
                        sctx.effective_node_id = mstate.target_nid
                        sctx.invalidate_gv()
                        mstate.gv = sctx.get_gv()
            elif not hybrid_probe.get("matched") and not is_threshold_turn_back:
                unmatched_res = resolve_unmatched_movement_destination(
                    sctx.sess_id,
                    mstate.curr_nid,
                    target_location_str=mstate.target_loc_candidate or "",
                    action_text=cand_lbl,
                    scen_key=sctx.scen_key,
                )
                if unmatched_res.get("blocked"):
                    sctx.blocked_invalid_exit = True
                    sctx.session["travel_minutes_elapsed"] = 0
                    if unmatched_res.get("directive"):
                        sctx.stage_directives.append(unmatched_res["directive"])
                elif unmatched_res.get("spawned_node_id"):
                    mstate.target_nid = unmatched_res["spawned_node_id"]
                    sctx.invalidate_gv()
                    mstate.gv = sctx.get_gv()
                    if unmatched_res.get("directive"):
                        sctx.stage_directives.append(unmatched_res["directive"])


def _handle_vessel_and_shortcut_actions(
    sctx: _PreTurnStageContext,
    mstate: _MoveResolutionState,
) -> None:
    """Execute starship jump/recall or Chinatown canal shortcut unsealing when triggered."""
    if (
        not sctx.party_cohesion_deferred
        and not (mstate.is_privacy_action and not mstate.privacy_check_passed)
        and mstate.move_sub_intent in ("starship_jump", "recall_starship")
        and sctx.sess_id
        and mstate.curr_nid
    ):
        from mechanics.world.locations.realms import (
            check_realm_comms_available,
            execute_recall_starship,
            execute_starship_jump,
            get_realm_rules,
            is_at_access_point_in_memory,
        )
        _cur_turn_num = len(sctx.session.get("history") or []) + 1
        _nodes_map_v = (
            dict(mstate.gv.nodes_by_id)
            if (mstate.gv is not None and mstate.gv.nodes_by_id)
            else {n["node_id"]: n for n in (db.get_session_world_nodes(sctx.sess_id) or []) if n.get("node_id")}
        )
        if mstate.move_sub_intent == "starship_jump":
            _v_rid = mstate.vessel_realm_candidate or mstate.curr_realm_id
            _v_rules = get_realm_rules(_nodes_map_v.get(_v_rid))
            if not _v_rules.get("is_mobile_vessel") or str(_v_rules.get("bridge_node_id") or "") != str(mstate.curr_nid):
                sctx.blocked_invalid_exit = True
                sctx.session["travel_minutes_elapsed"] = 0
                sctx.stage_directives.append("[STAGE DIRECTION — FTL JUMP DENIED]: Must be at the vessel's Bridge to plot an FTL jump.")
            else:
                _j_res = execute_starship_jump(sctx.sess_id, _v_rid, mstate.target_realm_candidate, turn_number=_cur_turn_num, persist_db=sctx.persist_db)
                if _j_res.get("success"):
                    if sctx.persist_db:
                        sctx.invalidate_gv()
                        mstate.gv = sctx.get_gv()
                    else:
                        sctx.pending_realm_ops["starship_jump"] = {
                            "vessel_realm_id": _v_rid,
                            "target_realm_id": mstate.target_realm_candidate,
                            "turn_number": _cur_turn_num,
                        }
                    sctx.session["travel_minutes_elapsed"] = int(_j_res.get("travel_minutes") or 45)
                    sctx.stage_directives.append(
                        f"[STAGE DIRECTION — FTL JUMP]: Plotted an FTL jump to orbit {_j_res.get('target_realm_name', mstate.target_realm_candidate)}. "
                        f"Remain aboard {sctx.raw_curr} until disembarking via the Airlock."
                    )
                else:
                    sctx.blocked_invalid_exit = True
                    sctx.session["travel_minutes_elapsed"] = 0
                    sctx.stage_directives.append(f"[STAGE DIRECTION — FTL JUMP BLOCKED]: {_j_res.get('reason', 'Unable to plot jump.')}")
            mstate.vessel_action_handled = True
        elif mstate.move_sub_intent == "recall_starship":
            _r_rules = get_realm_rules(_nodes_map_v.get(mstate.curr_realm_id))
            _dock_nid = str(_r_rules.get("dock_node_id") or "")
            _comms_chk = check_realm_comms_available(sctx.sess_id, str(mstate.curr_nid))
            if not _comms_chk.get("available"):
                sctx.blocked_invalid_exit = True
                sctx.session["travel_minutes_elapsed"] = 0
                sctx.stage_directives.append(f"[STAGE DIRECTION — NO SIGNAL]: {_comms_chk.get('reason', 'Comms are isolated in this realm.')}")
            elif not _dock_nid or not is_at_access_point_in_memory(str(mstate.curr_nid), _dock_nid, _nodes_map_v):
                sctx.blocked_invalid_exit = True
                sctx.session["travel_minutes_elapsed"] = 0
                sctx.stage_directives.append("[STAGE DIRECTION — RECALL DENIED]: Must be at an orbital dock or spaceport to recall the vessel.")
            else:
                _rc_res = execute_recall_starship(
                    sctx.sess_id,
                    mstate.vessel_realm_candidate,
                    str(mstate.curr_nid),
                    turn_number=_cur_turn_num,
                    persist_db=sctx.persist_db,
                )
                if _rc_res.get("success"):
                    if sctx.persist_db:
                        sctx.invalidate_gv()
                        mstate.gv = sctx.get_gv()
                    else:
                        sctx.pending_realm_ops["recall_starship"] = {
                            "vessel_realm_id": _rc_res.get("vessel_realm_id", mstate.vessel_realm_candidate),
                            "current_node_id": str(mstate.curr_nid),
                            "turn_number": _cur_turn_num,
                        }
                    sctx.session["travel_minutes_elapsed"] = int(_rc_res.get("travel_minutes") or 45)
                    sctx.stage_directives.append(
                        f"[STAGE DIRECTION — STARSHIP RECALLED]: Autopilot recalled {_rc_res.get('vessel_name', 'your vessel')} to dock at {sctx.raw_curr}."
                    )
                else:
                    sctx.blocked_invalid_exit = True
                    sctx.session["travel_minutes_elapsed"] = 0
                    sctx.stage_directives.append(f"[STAGE DIRECTION — RECALL BLOCKED]: {_rc_res.get('reason', 'Unable to recall vessel.')}")
            mstate.vessel_action_handled = True

    if (
        not mstate.vessel_action_handled
        and not sctx.party_cohesion_deferred
        and not (mstate.is_privacy_action and not mstate.privacy_check_passed)
        and mstate.move_sub_intent == "unseal_chinatown_shortcut"
        and sctx.sess_id
    ):
        from mechanics.world.locations.spirit_realm.folklore_spirit_realm import (
            can_unseal_chinatown_shortcut,
            unseal_chinatown_shortcut,
        )
        _unseal_m = str(mstate.move_action_dict.get("unseal_method") or "").strip().lower()
        if not _unseal_m:
            _act_stat_u = str(mstate.move_action_dict.get("stat") or "").upper()
            _act_lbl_u = str(mstate.move_action_dict.get("label") or "").lower()
            if _act_stat_u == "PER":
                _unseal_m = "per"
            elif "reputation" in _act_lbl_u or "favor" in _act_lbl_u or "court" in _act_lbl_u:
                _unseal_m = "reputation"
            else:
                _unseal_m = "gold"
        _chk_u = mstate.move_action_dict.get("check")
        _per_roll_u = (
            _chk_u.get("total")
            if isinstance(_chk_u, dict)
            else (getattr(_chk_u, "total", None) if _chk_u is not None else None)
        )
        _uid_u = int((sctx.session or {}).get("host_user_id") or 0)
        _cur_turn_u = _resolve_active_turn_1based(sctx.session)
        if sctx.persist_db:
            _ur = unseal_chinatown_shortcut(
                sctx.sess_id,
                method=_unseal_m,
                user_id=_uid_u or None,
                per_roll=_per_roll_u,
                turn_number=_cur_turn_u,
                from_node_id=str(mstate.curr_nid or ""),
            )
            if _ur.get("ok"):
                sctx.invalidate_gv()
                mstate.gv = sctx.get_gv()
        else:
            _ct_chk = can_unseal_chinatown_shortcut(sctx.sess_id, user_id=_uid_u or None)
            _ur = {"ok": False}
            if str(mstate.curr_nid or "") == "sub_ct_curio_stalls":
                _ur = {"ok": False, "reason": "spirit_side_unlock_only"}
            elif _ct_chk.get("unlocked"):
                _ur = {"ok": True, "already_unlocked": True}
            elif _unseal_m == "gold" and _ct_chk.get("can_gold"):
                _ur = {"ok": True, "method": "gold"}
            elif _unseal_m == "reputation" and _ct_chk.get("can_rep"):
                _ur = {"ok": True, "method": "reputation"}
            elif _unseal_m == "per" and int(_per_roll_u or 0) >= 12:
                _ur = {"ok": True, "method": "per"}
            if _ur.get("ok") and not _ur.get("already_unlocked"):
                sctx.pending_folklore_ops["unseal_chinatown"] = {
                    "method": _unseal_m,
                    "user_id": _uid_u,
                    "per_roll": _per_roll_u,
                    "from_node_id": str(mstate.curr_nid or ""),
                }
        if _ur.get("ok"):
            sctx.stage_directives.append(
                "[STAGE DIRECTION — CHINATOWN SPIRIT SHORTCUT UNSEALED]: The stone lantern pier chimes softly "
                "as a misty canal shortcut unseals between Boundary Mist-Wharf and Chinatown's Curio Stalls."
            )
        else:
            sctx.blocked_invalid_exit = True
            sctx.session["travel_minutes_elapsed"] = 0
            sctx.stage_directives.append(
                "[STAGE DIRECTION — CHINATOWN SHORTCUT STILL SEALED]: The canal mist refuses to part until the Spirit-side rite is fulfilled."
            )
        mstate.vessel_action_handled = True


def _evaluate_spatial_route_and_realm_transitions(
    sctx: _PreTurnStageContext,
    mstate: _MoveResolutionState,
) -> None:
    """Evaluate spatial route, cross-realm portals, folklore attunements, loops, and realm wards."""
    if not mstate.vessel_action_handled and not sctx.party_cohesion_deferred and not (mstate.is_privacy_action and not mstate.privacy_check_passed) and mstate.target_nid and sctx.sess_id:
        from mechanics.world.locations.pathfinding import find_spatial_path, evaluate_spatial_route, is_node_hidden
        from mechanics.world.locations.realms import (
            discover_realm,
            find_nearest_access_point_for_realm,
            get_node_realm_id_in_memory,
            get_portal_edges_in_memory,
            get_realm_rules,
            is_at_access_point_in_memory,
        )
        _use_gv_route = mstate.gv is not None and bool(mstate.gv.nodes)
        _nodes_list_r = list(mstate.gv.nodes) if _use_gv_route else (db.get_session_world_nodes(sctx.sess_id) or [])
        _nodes_map_r = dict(mstate.gv.nodes_by_id) if _use_gv_route else {n["node_id"]: n for n in _nodes_list_r if n.get("node_id")}
        _edges_list_r = list(mstate.gv.edges) if _use_gv_route else (db.get_session_world_edges(sctx.sess_id) or [])
        _eff_curr_realm = mstate.curr_realm_id or (
            mstate.gv.realm_id_by_node.get(str(mstate.curr_nid), "")
            if _use_gv_route and mstate.curr_nid
            else (get_node_realm_id_in_memory(str(mstate.curr_nid), _nodes_map_r) if mstate.curr_nid else "")
        )
        _target_realm = mstate.target_realm_candidate or (
            mstate.gv.realm_id_by_node.get(str(mstate.target_nid), "")
            if _use_gv_route
            else get_node_realm_id_in_memory(str(mstate.target_nid), _nodes_map_r)
        )
        route: list[str] = []
        _allow_cross = False

        if not mstate.curr_nid or mstate.target_nid == mstate.curr_nid:
            route = [mstate.target_nid]
        elif _eff_curr_realm and _target_realm and _eff_curr_realm != _target_realm:
            _curr_realm_rules = get_realm_rules(_nodes_map_r.get(_eff_curr_realm))
            _portals_here = [
                p for p in get_portal_edges_in_memory(_nodes_map_r, _edges_list_r, from_realm_id=_eff_curr_realm, include_hidden=False)
                if p.get("target_realm_id") == _target_realm
                and is_at_access_point_in_memory(str(mstate.curr_nid), str(p.get("from_node_id") or ""), _nodes_map_r)
            ]
            _FOLKLORE_THRESHOLD_PAIRS = {
                ("loc_et_fox_torii_tunnel", "sub_kitsune_inner_plaza"),
                ("loc_kitsune_torii_approach", "sub_kitsune_inner_plaza"),
                ("loc_bunian_threshold_glade", "sub_bunian_inner_plaza"),
                ("loc_bunian_mist_glade", "sub_bunian_inner_plaza"),
                ("sub_uc_black_font", "sub_ghoul_inner_plaza"),
                ("sub_kitsune_inner_plaza", "loc_et_fox_torii_tunnel"),
                ("sub_bunian_inner_plaza", "loc_bunian_threshold_glade"),
                ("sub_ghoul_inner_plaza", "sub_uc_black_font"),
            }
            _is_folklore_threshold_cross = (str(mstate.curr_nid), str(mstate.target_nid)) in _FOLKLORE_THRESHOLD_PAIRS
            if (_portals_here or _is_folklore_threshold_cross) and (
                _curr_realm_rules.get("exit_mode") == "lockdown_until_cleared"
                and not _curr_realm_rules.get("pacified")
            ):
                sctx.blocked_invalid_exit = True
                sctx.session["travel_minutes_elapsed"] = 0
                sctx.stage_directives.append(
                    "[STAGE DIRECTION — REALM LOCKDOWN]: The return portal is sealed until this anomalous rift is pacified or cleared."
                )
            elif _portals_here or _is_folklore_threshold_cross:
                _allow_cross = True
                route = find_spatial_path(sctx.sess_id, mstate.curr_nid, mstate.target_nid, allow_cross_realm=True, graph_view=mstate.gv)
            else:
                _ap_info = find_nearest_access_point_for_realm(sctx.sess_id, str(mstate.curr_nid), _target_realm)
                _ap_nid_raw = (_ap_info.get("access_point_node_id") or _ap_info.get("node_id") or _ap_info.get("from_node_id")) if _ap_info else ""
                if _ap_nid_raw:
                    _ap_nid = str(_ap_nid_raw)
                    _ap_nm = str(_ap_info.get("access_point_name") or _ap_info.get("from_node_name") or _ap_nid)
                    mstate.target_nid = _ap_nid
                    mstate.target_loc_candidate = ""
                    route = [str(mstate.curr_nid)] if str(mstate.curr_nid) == _ap_nid else find_spatial_path(sctx.sess_id, mstate.curr_nid, _ap_nid, allow_cross_realm=False, graph_view=mstate.gv)
                    sctx.stage_directives.append(
                        f"[STAGE DIRECTION — ACCESS POINT ARRIVAL]: Direct cross-realm fast travel is blocked; routed first to Access Point {_ap_nm}."
                    )
                else:
                    sctx.blocked_invalid_exit = True
                    sctx.session["travel_minutes_elapsed"] = 0
                    sctx.stage_directives.append(
                        "[STAGE DIRECTION — CROSS-REALM ROUTE UNAVAILABLE]: No known Access Point leads to that realm from here."
                    )
        else:
            route = find_spatial_path(sctx.sess_id, mstate.curr_nid, mstate.target_nid, allow_cross_realm=False, graph_view=mstate.gv)

        if not route and not sctx.blocked_invalid_exit:
            dest_node = mstate.gv.get_node(mstate.target_nid) if _use_gv_route else db.get_world_node(sctx.sess_id, mstate.target_nid)
            if dest_node and is_node_hidden(dest_node):
                sctx.stage_directives.append("[STAGE DIRECTION — ACCESS BLOCKED]: Location is hidden or undiscovered.")
                sctx.blocked_invalid_exit = True
                sctx.session["travel_minutes_elapsed"] = 0
        elif route and not sctx.blocked_invalid_exit:
            dest_node = mstate.gv.get_node(mstate.target_nid) if _use_gv_route else db.get_world_node(sctx.sess_id, mstate.target_nid)
            dest_primary = (dest_node.get("name") if dest_node else "") or ""
            t_comps, l_patrons = classify_scene_npcs(sctx.session, sctx.actions, old_primary=sctx.old_primary, dest_primary=dest_primary)
            sctx.traveling_companions = list(t_comps or [])
            existing_comp_names = {_get_npc_name(c).lower() for c in sctx.traveling_companions if _get_npc_name(c)}
            carried_reloc_partners: list[str] = []
            if mstate.is_privacy_action and mstate.privacy_check_passed:
                from mechanics.world.venues.mobility import get_session_dialogue_partners

                raw_dp_list = list(get_session_dialogue_partners(sctx.session) or [])
                if mstate.privacy_partner_name:
                    raw_dp_list.insert(0, mstate.privacy_partner_name)
                seen_dp_lows: set[str] = set()
                for dp_raw in raw_dp_list:
                    dp_nm = str(dp_raw or "").strip()
                    if not dp_nm:
                        continue
                    dp_low = dp_nm.lower()
                    if dp_low in seen_dp_lows:
                        continue
                    seen_dp_lows.add(dp_low)
                    carried_reloc_partners.append(dp_nm)
                    if dp_low not in existing_comp_names:
                        p_npc = next(
                            (n for n in (sctx.session.get("current_npcs") or []) if _get_npc_name(n).lower() == dp_low),
                            None,
                        )
                        if p_npc:
                            sctx.traveling_companions.append(p_npc)
                        else:
                            sctx.traveling_companions.append(
                                {"name": dp_nm, "role": "Dialogue Partner", "status_effects": ["Present"]}
                            )
                        existing_comp_names.add(dp_low)
            for tc in (sctx.session.get("temporary_companions") or []):
                tc_name = _get_npc_name(tc)
                if tc_name and tc_name.lower() not in existing_comp_names:
                    sctx.traveling_companions.append(tc)
                    existing_comp_names.add(tc_name.lower())
            for pn in (sctx.session.get("party_npcs") or []):
                pn_name = _get_npc_name(pn)
                if pn_name and pn_name.lower() not in existing_comp_names:
                    sctx.traveling_companions.append(pn)
                    existing_comp_names.add(pn_name.lower())
            sctx.left_behind_patrons = l_patrons or []
            _pre_route_wait_list = list(
                sctx.session.get("waiting_outside_companions")
                if "waiting_outside_companions" in sctx.session
                else ((sctx.session.get("extra") or {}).get("waiting_outside_companions") or [])
            )
            _pre_route_wait_names = {_get_npc_name(c).lower() for c in _pre_route_wait_list if _get_npc_name(c)}

            route_res = evaluate_spatial_route(
                sctx.sess_id, route, sctx.session,
                party=sctx.party, actions=sctx.actions,
                traveling_companions=sctx.traveling_companions,
                persist_db=sctx.persist_db,
                graph_view=mstate.gv,
            )
            if sctx.persist_db and (route_res.get("unlocked_edges") or route_res.get("unlocked_nodes")):
                sctx.invalidate_gv()
                mstate.gv = sctx.get_gv()
            if isinstance(route_res.get("staged_folklore_ops"), dict) and route_res["staged_folklore_ops"]:
                sctx.pending_folklore_ops.update(route_res["staged_folklore_ops"])
            sctx.is_movement = True
            sctx.route_traversed_nodes = list(route_res.get("traversed_nodes") or [])
            sctx.effective_location = route_res["effective_location"]
            sctx.effective_node_id = route_res["effective_node_id"]
            sctx.movement_dest_str = sctx.effective_location
            _dest_realm_after = (
                mstate.gv.realm_id_by_node.get(str(sctx.effective_node_id or ""), "")
                if _use_gv_route and sctx.effective_node_id
                else (get_node_realm_id_in_memory(str(sctx.effective_node_id or ""), _nodes_map_r) if sctx.effective_node_id else "")
            )
            if not route_res.get("gated"):
                from mechanics.world.locations.spirit_realm.folklore_spirit_realm import (
                    SPIRIT_REALM_ID as _FK_SPIRIT_REALM_ID,
                    SPIRIT_ZONE_BY_VILLAGE as _FK_ZONE_BY_V,
                    infer_spirit_village_for_node as _infer_vk,
                    is_node_in_crossroads_truce as _in_xroads,
                    on_enter_village_overland_from_spirit_realm as _on_ov_enter,
                    on_exit_village_to_human_threshold as _on_bd_exit,
                    on_visit_spirit_crossroads as _on_xroads_visit,
                )
                _fk_tnum = _resolve_active_turn_1based(sctx.session)
                if str(mstate.curr_nid) in ("sub_kitsune_inner_plaza", "sub_bunian_inner_plaza", "sub_ghoul_inner_plaza") and str(sctx.effective_node_id) in ("loc_et_fox_torii_tunnel", "loc_bunian_threshold_glade", "sub_uc_black_font"):
                    _vk_bd = (
                        "kitsune"
                        if str(sctx.effective_node_id) == "loc_et_fox_torii_tunnel"
                        else ("bunian" if str(sctx.effective_node_id) == "loc_bunian_threshold_glade" else "ghoul")
                    )
                    if sctx.persist_db:
                        _on_bd_exit(sctx.sess_id, _vk_bd, turn_number=_fk_tnum)
                        sctx.invalidate_gv()
                    else:
                        sctx.pending_folklore_ops["backdoor_attune_village"] = _vk_bd
                    sctx.stage_directives.append(
                        "[STAGE DIRECTION — BACK-DOOR PORTAL ATTUNED]: Stepping outward from the Spirit Enclave attunes your resonance to its mortal threshold."
                    )
                if _in_xroads(str(sctx.effective_node_id or "")):
                    if sctx.persist_db:
                        _on_xroads_visit(sctx.sess_id, turn_number=_fk_tnum)
                        sctx.invalidate_gv()
                    else:
                        sctx.pending_folklore_ops["visit_spirit_crossroads"] = True
                if _eff_curr_realm == _FK_SPIRIT_REALM_ID and _dest_realm_after == _FK_SPIRIT_REALM_ID:
                    _vk_ov = _infer_vk(str(sctx.effective_node_id or ""))
                    if _vk_ov in ("kitsune", "bunian", "ghoul"):
                        _src_z_ov = _nodes_map_r.get(str(mstate.curr_nid), {}).get("parent_id")
                        _src_fac_ov = _nodes_map_r.get(str(_src_z_ov or ""), {}).get("parent_id")
                        _already_in_vk = (
                            str(mstate.curr_nid).startswith(f"sub_{_vk_ov}_")
                            or str(mstate.curr_nid).startswith(f"loc_{_vk_ov}_")
                            or str(_src_z_ov or "") == _FK_ZONE_BY_V[_vk_ov]
                            or str(_src_fac_ov or "") == _FK_ZONE_BY_V[_vk_ov]
                        )
                        if not _already_in_vk:
                            if sctx.persist_db:
                                _on_ov_enter(sctx.sess_id, _vk_ov, turn_number=_fk_tnum)
                                sctx.invalidate_gv()
                            else:
                                sctx.pending_folklore_ops["overland_enter_village"] = _vk_ov
            if _eff_curr_realm and _dest_realm_after and _dest_realm_after != _eff_curr_realm:
                sctx.crossed_realm = True
                sctx.dest_r_rules = get_realm_rules(_nodes_map_r.get(_dest_realm_after))
                _cur_turn_num_d = len(sctx.session.get("history") or []) + 1
                if sctx.persist_db:
                    discover_realm(sctx.sess_id, _dest_realm_after, turn_number=_cur_turn_num_d)
                    sctx.invalidate_gv()
                else:
                    sctx.pending_realm_ops["discover_realm_id"] = {
                        "realm_id": _dest_realm_after,
                        "turn_number": _cur_turn_num_d,
                    }
            _spatial_loop_rerouted = False

            if sctx.sess_id and mstate.curr_nid and sctx.effective_node_id:
                try:
                    from mechanics.world.anomalies.sites.domain_rules import evaluate_spatial_loop_travel
                    _sl_res = evaluate_spatial_loop_travel(
                        sctx.sess_id,
                        sctx.session,
                        mstate.curr_nid,
                        sctx.effective_node_id,
                        party=sctx.party,
                        actions=sctx.actions,
                        persist_db=sctx.persist_db,
                    )
                    if _sl_res.get("stage_directive"):
                        sctx.stage_directives.append(_sl_res["stage_directive"])
                    if _sl_res.get("rerouted"):
                        _spatial_loop_rerouted = True
                        sctx.effective_node_id = _sl_res["reroute_node_id"]
                        if _sl_res.get("reroute_location"):
                            sctx.effective_location = _sl_res["reroute_location"]
                        sctx.movement_dest_str = sctx.effective_location
                        route_res["travel_minutes"] = int(route_res.get("travel_minutes") or 0) + int(_sl_res.get("extra_minutes") or 15)
                        if sctx.persist_db and _sl_res.get("composure_shift"):
                            from mechanics.characters.physical_state import find_player_actor_key, upsert_actor_physical_state
                            _phys_sl = db.get_session_physical_state(sctx.sess_id)
                            if isinstance(_phys_sl, dict) and isinstance(_phys_sl.get("actors"), dict):
                                _pk_sl = find_player_actor_key(_phys_sl["actors"], party=sctx.party, session_id=sctx.sess_id)
                                if _pk_sl:
                                    upsert_actor_physical_state(sctx.sess_id, _pk_sl, {"composure": _sl_res["composure_shift"]})
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as _sl_err:
                    log.warning("Spatial loop check error: %s", _sl_err)

            # Ensure explicit target_location on privacy/relocation actions is never regressed by parent room hierarchy
            if (
                not _spatial_loop_rerouted
                and not route_res.get("gated")
                and mstate.is_privacy_action
                and mstate.privacy_check_passed
                and mstate.priv_nudge_act
                and not mstate.priv_nudge_act.get("_relocate_no_target")
            ):
                dest_loc = mstate.priv_nudge_act.get("target_location") or mstate.target_loc_candidate
                dest_nid = mstate.priv_nudge_act.get("target_node_id") or mstate.target_nid
                dest_focal = mstate.priv_nudge_act.get("focal_point")
                if dest_loc:
                    sctx.effective_location = dest_loc
                    sctx.movement_dest_str = dest_loc
                if dest_nid:
                    sctx.effective_node_id = dest_nid
                if dest_focal:
                    sctx.focal_point = dest_focal
                    sctx.session["focal_point"] = dest_focal
                else:
                    sctx.focal_point = None
                    sctx.session["focal_point"] = None
                all_p_label = ", ".join(carried_reloc_partners) if carried_reloc_partners else mstate.privacy_partner_name
                is_priv_dest = (
                    str(mstate.priv_nudge_act.get("sub_intent") or "").strip().lower() == "relocate_private"
                    or str(mstate.priv_nudge_act.get("_relocation_tier") or "").strip().lower() == "private"
                )
                hdr = "PRIVATE RELOCATION" if is_priv_dest else "SECLUDED RELOCATION"
                sctx.stage_directives.append(
                    f"[STAGE DIRECTION — {hdr}]: Stepped into {sctx.effective_location} with {all_p_label} for privacy. "
                    f"All participants are now situated in {sctx.effective_location}."
                )
                # Pin carried partners in npc_relocated_overrides so schedule won't yank on-shift staff back mid-scene
                if sctx.effective_node_id and carried_reloc_partners:
                    from mechanics.world.presence.npc_schedule import get_time_block_key

                    prev_reloc = dict(
                        sctx.session.get("npc_relocated_overrides")
                        if isinstance(sctx.session.get("npc_relocated_overrides"), dict)
                        else ((sctx.session.get("extra") or {}).get("npc_relocated_overrides") or {})
                    )
                    r_day = int(sctx.session.get("current_day") or 1)
                    r_min = int(sctx.session.get("current_minute") or 480)
                    r_blk = get_time_block_key(r_min % 1440)
                    for cp_nm in carried_reloc_partners:
                        cp_key = re.sub(r"[^a-z0-9_]+", "_", cp_nm.lower().strip())
                        if not cp_key:
                            continue
                        prev_reloc[cp_key] = {
                            "name": cp_nm,
                            "location": str(sctx.effective_location or ""),
                            "node_id": str(sctx.effective_node_id or ""),
                            "departed_from_node_id": str(mstate.curr_nid or ""),
                            "departed_from_location": str(sctx.raw_curr or ""),
                            "day": r_day,
                            "minute": r_min,
                            "block": r_blk,
                        }
                    sctx.session["npc_relocated_overrides"] = prev_reloc
                    if "extra" not in sctx.session or not isinstance(sctx.session["extra"], dict):
                        sctx.session["extra"] = {}
                    sctx.session["extra"]["npc_relocated_overrides"] = dict(prev_reloc)
                    sctx.relocation_extra_updates["npc_relocated_overrides"] = dict(prev_reloc)
            elif not _spatial_loop_rerouted and not route_res.get("gated") and mstate.target_loc_candidate and mstate.target_loc_candidate != sctx.effective_location:
                _eff_str = str(sctx.effective_location or "").strip()
                _cand_str = str(mstate.target_loc_candidate or "").strip()
                _eff_parts = [p.strip() for p in _eff_str.split("➔") if p.strip()]
                _cand_parts = [p.strip() for p in _cand_str.split("➔") if p.strip()]
                _cand_is_parent_prefix = bool(
                    _eff_parts
                    and _cand_parts
                    and len(_cand_parts) < len(_eff_parts)
                    and [p.lower() for p in _eff_parts[: len(_cand_parts)]] == [p.lower() for p in _cand_parts]
                )
                if not _eff_str or (len(_cand_parts) >= len(_eff_parts) and not _cand_is_parent_prefix):
                    sctx.effective_location = _cand_str
                    sctx.movement_dest_str = _cand_str

            if route_res.get("gated"):
                if sctx.effective_node_id and sctx.effective_node_id != sctx.prev_node_id:
                    for p_k in list(sctx.player_anchors.keys()):
                        sctx.player_anchors[p_k] = {
                            "focal_point": "",
                            "anchor_prop_slug": "",
                            "cover_active": False,
                        }
                sctx.active_barrier = route_res.get("active_threshold_barrier") or {
                    "barrier_node_id": str(route_res.get("barrier_node_id") or ""),
                    "label": str(route_res.get("focal_point") or "Outside the Locked Entrance"),
                    "reason_code": str((route_res.get("access_gate") or {}).get("reason_code") or "locked"),
                }
                existing_lead_a = sctx.player_anchors.get(sctx.lead_act_key) or {}
                if route_res.get("focal_point") and not existing_lead_a.get("anchor_prop_slug"):
                    sctx.focal_point = route_res["focal_point"]
                    sctx.session["focal_point"] = sctx.focal_point
            else:
                if sctx.effective_node_id and sctx.effective_node_id != sctx.prev_node_id:
                    sctx.active_barrier = None
                    sctx.session.pop("barrier_obstacle_choices", None)
                    sctx.focal_point = str(route_res.get("focal_point") or "").strip() or None
                    sctx.session["focal_point"] = sctx.focal_point
                    for p_k in list(sctx.player_anchors.keys()):
                        sctx.player_anchors[p_k] = {
                            "focal_point": str(route_res.get("focal_point") or ""),
                            "anchor_prop_slug": "",
                            "cover_active": False,
                        }
                if route_res.get("focal_point") and not (mstate.is_privacy_action and mstate.priv_nudge_act and not mstate.priv_nudge_act.get("focal_point")):
                    sctx.focal_point = route_res["focal_point"]
                    sctx.session["focal_point"] = sctx.focal_point
                    sctx.player_anchors[sctx.lead_act_key] = {
                        "focal_point": str(sctx.focal_point or ""),
                        "anchor_prop_slug": "",
                        "cover_active": False,
                    }
            if mstate.curr_nid:
                sctx.session["previous_node_id"] = mstate.curr_nid
                if "extra" not in sctx.session or not isinstance(sctx.session["extra"], dict):
                    sctx.session["extra"] = {}
                sctx.session["extra"]["previous_node_id"] = mstate.curr_nid
            sctx.session["travel_minutes_elapsed"] = route_res["travel_minutes"]
            sctx.traveling_companions = list(route_res["traveling_companions"] or [])
            if sctx.crossed_realm:
                _cur_wait_list = list(
                    sctx.session.get("waiting_outside_companions")
                    if "waiting_outside_companions" in sctx.session
                    else ((sctx.session.get("extra") or {}).get("waiting_outside_companions") or [])
                )
                existing_comp_names = {_get_npc_name(c).lower() for c in sctx.traveling_companions if _get_npc_name(c)}
                if sctx.dest_r_rules.get("restrict_companions"):
                    _ward_candidates = []
                    _ward_seen_names = set()
                    for _wc_grp in (
                        sctx.traveling_companions,
                        sctx.session.get("party_npcs") or (),
                        sctx.session.get("temporary_companions") or (),
                    ):
                        for _wc_raw in _wc_grp:
                            _wc_obj = _wc_raw[0] if isinstance(_wc_raw, (tuple, list)) and _wc_raw else _wc_raw
                            if isinstance(_wc_obj, dict):
                                _wc_nm = _get_npc_name(_wc_obj).lower()
                                if _wc_nm and _wc_nm not in _ward_seen_names:
                                    _ward_candidates.append(dict(_wc_obj))
                                    _ward_seen_names.add(_wc_nm)
                            elif isinstance(_wc_obj, str) and _wc_obj.strip():
                                _wc_nm = _wc_obj.strip().lower()
                                if _wc_nm not in _ward_seen_names:
                                    _ward_candidates.append({"name": _wc_obj.strip(), "role": "Companion"})
                                    _ward_seen_names.add(_wc_nm)
                    if _ward_candidates:
                        _wait_out = list(_cur_wait_list)
                        _wait_names = {_get_npc_name(c).lower() for c in _wait_out if _get_npc_name(c)}
                        for _tc_wait in _ward_candidates:
                            _tc_nm = _get_npc_name(_tc_wait).lower()
                            if _tc_nm and _tc_nm not in _wait_names:
                                _wait_out.append(_tc_wait)
                                _wait_names.add(_tc_nm)
                            elif not _tc_nm and _tc_wait not in _wait_out:
                                _wait_out.append(_tc_wait)
                        sctx.session["waiting_outside_companions"] = _wait_out
                        if "extra" not in sctx.session or not isinstance(sctx.session["extra"], dict):
                            sctx.session["extra"] = {}
                        sctx.session["extra"]["waiting_outside_companions"] = list(_wait_out)
                        sctx.waiting_outside_companions_dirty = True
                        sctx.traveling_companions = []
                        sctx.stage_directives.append(
                            "[STAGE DIRECTION — REALM COMPANION WARD]: Companions cannot pass this threshold and wait by the portal for your return."
                        )
                elif not sctx.dest_r_rules.get("restrict_companions") and (_cur_wait_list or _pre_route_wait_list):
                    _rejoin_pool = _cur_wait_list or _pre_route_wait_list
                    sctx.session["waiting_outside_companions"] = []
                    if "extra" not in sctx.session or not isinstance(sctx.session["extra"], dict):
                        sctx.session["extra"] = {}
                    sctx.session["extra"]["waiting_outside_companions"] = []
                    sctx.waiting_outside_companions_dirty = True
                    for _w_comp in _rejoin_pool:
                        _w_nm = _get_npc_name(_w_comp).lower()
                        if _w_nm and _w_nm not in existing_comp_names:
                            sctx.traveling_companions.append(_w_comp)
                            existing_comp_names.add(_w_nm)
                    if not any("COMPANION REUNION" in str(d) for d in (route_res.get("stage_directives") or [])):
                        sctx.stage_directives.append(
                            "[STAGE DIRECTION — COMPANION REUNION]: Companions waiting at the threshold rejoin your party."
                        )
            elif _dest_realm_after and get_realm_rules(_nodes_map_r.get(_dest_realm_after)).get("restrict_companions"):
                _ward_intra = list(_pre_route_wait_list)
                _ward_intra_names = {_get_npc_name(c).lower() for c in _ward_intra if _get_npc_name(c)}
                for _tc_i in sctx.traveling_companions:
                    _tc_inm = _get_npc_name(_tc_i).lower()
                    if _tc_inm and _tc_inm not in _ward_intra_names:
                        _ward_intra.append(_tc_i)
                        _ward_intra_names.add(_tc_inm)
                if _ward_intra:
                    sctx.session["waiting_outside_companions"] = _ward_intra
                    if "extra" not in sctx.session or not isinstance(sctx.session["extra"], dict):
                        sctx.session["extra"] = {}
                    sctx.session["extra"]["waiting_outside_companions"] = list(_ward_intra)
                sctx.traveling_companions = []
            sctx.stage_directives.extend(route_res["stage_directives"])
            _post_route_wait_list = list(sctx.session.get("waiting_outside_companions") or [])
            _post_route_wait_names = {_get_npc_name(c).lower() for c in _post_route_wait_list if _get_npc_name(c)}
            if _post_route_wait_names != _pre_route_wait_names:
                sctx.waiting_outside_companions_dirty = True
                if "extra" not in sctx.session or not isinstance(sctx.session["extra"], dict):
                    sctx.session["extra"] = {}
                sctx.session["extra"]["waiting_outside_companions"] = list(_post_route_wait_list)
            sctx.unlocked_edges = list(route_res.get("unlocked_edges") or [])
            sctx.unlocked_nodes = list(route_res.get("unlocked_nodes") or [])
            sctx.consumed_key_items = list(route_res.get("consumed_key_items") or [])
            sctx.access_gate_info = route_res.get("access_gate") or {
                "gated": route_res["gated"],
                "barrier_node_id": route_res["barrier_node_id"],
                "barrier_choices": route_res.get("barrier_choices") or [],
            }
            if route_res.get("barrier_choices"):
                sctx.session["barrier_obstacle_choices"] = list(route_res["barrier_choices"])
            elif not route_res.get("gated"):
                sctx.session.pop("barrier_obstacle_choices", None)


def _resolve_legacy_movement_fallback(
    sctx: _PreTurnStageContext,
    mstate: _MoveResolutionState,
) -> None:
    """Resolve destination via legacy location text parser when session lacks a spatial graph node."""
    if not sctx.party_cohesion_deferred and not sctx.blocked_invalid_exit and not sctx.is_movement and not mstate.curr_nid:
        for a in sctx.actions:
            label = a.get("label", "") if isinstance(a, dict) else str(a)
            action_dest = extract_movement_destination(label, sctx.sess_id, current_zone=sctx.parsed_z, scen_key=sctx.scen_key)
            if action_dest:
                dest_z, dest_p = action_dest
                sctx.movement_dest_str = f"{dest_z} ➔ {dest_p}"
                is_crit_fail = bool(a.get("check") and getattr(a["check"], "tier", "") == "crit_fail") if isinstance(a, dict) else False

                if not is_crit_fail:
                    sctx.is_movement = True
                    # Classify companions traveling vs left behind
                    t_comps, l_patrons = classify_scene_npcs(sctx.session, sctx.actions, old_primary=sctx.old_primary, dest_primary=dest_p)
                    sctx.traveling_companions = t_comps or []
                    sctx.left_behind_patrons = l_patrons or []

                    # Scan facility residents for target station
                    lbl_lower = (label or "").lower()
                    sctx.facility_residents = []
                    if sctx.sess_id:
                        try:
                            sctx.facility_residents = db.get_school_characters_by_facility(sctx.sess_id, f"{dest_z} ➔ {dest_p}", limit=6)
                        except Exception:
                            sctx.facility_residents = []

                    for fr in sctx.facility_residents:
                        fr_nm = (fr.get("name") or "").strip().lower()
                        if fr_nm and (fr_nm in lbl_lower or (len(fr_nm.split()) > 1 and fr_nm.split()[0] in lbl_lower)):
                            fr_fac = fr.get("primary_facility") or ""
                            if fr_fac:
                                _, _, fr_s = parse_tiered_location(fr_fac, sctx.scen_key, session_id=sctx.sess_id)
                                if fr_s and fr_s not in ("Main Area", ""):
                                    sctx.target_station_sub = fr_s
                                    sctx.target_resident_name = fr.get("name")
                                    break

                    # Check quest sub-objectives if target station not found
                    if not sctx.target_station_sub and sctx.sess_id:
                        try:
                            with db.get_conn() as _c_conn:
                                q_rows = _c_conn.execute(
                                    "SELECT sub_objectives_json FROM quests WHERE session_id=? AND status='Active'",
                                    (sctx.sess_id,)
                                ).fetchall()
                                for qr in q_rows:
                                    sub_objs = json.loads(qr["sub_objectives_json"] or "[]")
                                    for so in sub_objs:
                                        if not so.get("completed"):
                                             t_loc = so.get("target_location", "")
                                             t_npc = (so.get("target_npc") or "").strip().lower()
                                             if t_loc:
                                                 qz, qp, qs = parse_tiered_location(t_loc, sctx.scen_key, session_id=sctx.sess_id)
                                                 if qp.lower() == dest_p.lower() and qs and qs not in ("Main Area", ""):
                                                     if not t_npc or (t_npc in lbl_lower or (len(t_npc.split()) > 1 and t_npc.split()[0] in lbl_lower)):
                                                         sctx.target_station_sub = qs
                                                         sctx.target_resident_name = so.get("target_npc")
                                                         break
                                    if sctx.target_station_sub:
                                        break
                        except Exception:
                            pass

                    from mechanics.world.locations.hierarchy import resolve_default_sublocation
                    loc_prompt_target = sctx.target_station_sub or resolve_default_sublocation(dest_p, dest_z, session_id=sctx.sess_id, scenario_key=sctx.scen_key)
                    sctx.effective_location = f"{dest_z} ➔ {dest_p} ➔ {loc_prompt_target}"
                break


def _resolve_non_movement_micro_positioning(
    sctx: _PreTurnStageContext,
    mstate: _MoveResolutionState,
) -> None:
    """Evaluate per-player micro-positioning props (`step_out`, `focal_point`, `architectural_room`)."""
    if not sctx.party_cohesion_deferred and not sctx.blocked_invalid_exit and not sctx.is_movement and sctx.actions and not (mstate.is_privacy_action and not mstate.privacy_check_passed):
        c_node = sctx.session.get("current_node_id") or (db.resolve_node_id_from_location(sctx.sess_id, sctx.raw_curr) if sctx.sess_id else None)
        from mechanics.world.locations.seeds import get_detailed_node_props
        _gv_props = sctx.get_gv()
        _stage_room_props = (
            get_detailed_node_props(
                int(sctx.sess_id or 0),
                str(c_node or ""),
                scenario_key=sctx.scen_key,
                props_ctx=_gv_props.props_ctx if _gv_props is not None else None,
            )
            if c_node
            else []
        )
        for _act_idx, _act_obj in enumerate(sctx.actions):
            _act_key = resolve_player_actor_key(_act_obj, session=sctx.session, party=sctx.party)
            _prev_anchor = dict(sctx.player_anchors.get(_act_key) or {})
            _act_cname = _resolve_anchor_char_name(_act_obj, party=sctx.party)
            _upd_anchor = _resolve_action_anchor_update(
                _act_obj,
                sess_id=sctx.sess_id,
                raw_curr=sctx.raw_curr,
                curr_node_id=c_node,
                scen_key=sctx.scen_key,
                detailed_props=_stage_room_props,
                char_name=_act_cname,
            )
            if not _upd_anchor.get("matched"):
                continue
            if _upd_anchor.get("kind") == "step_out":
                _pa_step2 = {
                    "focal_point": "",
                    "anchor_prop_slug": "",
                    "cover_active": False,
                }
                if _act_cname:
                    _pa_step2["char_name"] = _act_cname
                sctx.player_anchors[_act_key] = _pa_step2
                sctx.player_took_prop_anchor_this_turn = True
                sctx.anchored_actor_keys.add(_act_key)
                if _act_idx == 0:
                    sctx.focal_point = ""
                    sctx.session["focal_point"] = ""
                    sctx.lead_anchor_shifted = True
                    sctx.stage_directives.append(
                        f"[STAGE DIRECTION — MICRO-POSITIONING]: Player stepped out from cover into {sctx.effective_location}."
                    )
            elif _upd_anchor.get("kind") == "focal_point":
                _new_fp = str(_upd_anchor.get("focal_point") or "")
                _new_slug = str(_upd_anchor.get("anchor_prop_slug") or "")
                _new_cov = bool(_upd_anchor.get("cover_active", False))
                _pa_fp2 = {
                    "focal_point": _new_fp,
                    "anchor_prop_slug": _new_slug,
                    "cover_active": _new_cov,
                }
                if _act_cname:
                    _pa_fp2["char_name"] = _act_cname
                sctx.player_anchors[_act_key] = _pa_fp2
                sctx.player_took_prop_anchor_this_turn = True
                sctx.anchored_actor_keys.add(_act_key)
                if _act_idx == 0:
                    sctx.focal_point = _new_fp
                    sctx.session["focal_point"] = sctx.focal_point
                    if _prev_anchor.get("anchor_prop_slug") != _new_slug or _prev_anchor.get("focal_point") != _new_fp:
                        sctx.lead_anchor_shifted = True
                    _act_lbl_low = str(_act_obj.get("label", "") if isinstance(_act_obj, dict) else _act_obj).lower()
                    _act_sub_low = str(_act_obj.get("sub_intent", "") if isinstance(_act_obj, dict) else "").lower()
                    sctx.lead_action_stealth_or_retreat = bool(
                        _new_cov
                        or _act_sub_low in ("hide", "dialogue_exit")
                        or (isinstance(_act_obj, dict) and (_act_obj.get("is_stealth") or _act_obj.get("stance") == "stealth"))
                        or any(k in _act_lbl_low for k in ("hide", "sneak", "duck", "crouch", "step back", "back away", "retreat", "walk away"))
                    )
                    sctx.stage_directives.append(
                        f"[STAGE DIRECTION — MICRO-POSITIONING]: Player stays inside {sctx.effective_location} "
                        f"and shifts focus to '{sctx.focal_point}'. Do NOT move the player to another building or room."
                    )
            elif _upd_anchor.get("kind") == "architectural_room" and _act_idx == 0:
                sctx.is_movement = True
                sctx.effective_location = _upd_anchor["location"]
                sctx.movement_dest_str = sctx.effective_location
                if _upd_anchor.get("node_id"):
                    sctx.effective_node_id = _upd_anchor["node_id"]
                sctx.active_barrier = None
                sctx.session.pop("barrier_obstacle_choices", None)
                sctx.focal_point = None
                sctx.session["focal_point"] = None
                for p_k in list(sctx.player_anchors.keys()):
                    sctx.player_anchors[p_k] = {"focal_point": "", "anchor_prop_slug": "", "cover_active": False}
                pz, pp, _ = parse_tiered_location(sctx.effective_location, sctx.scen_key, session_id=sctx.sess_id)
                t_comps, l_patrons = classify_scene_npcs(sctx.session, sctx.actions, old_primary=sctx.old_primary, dest_primary=pp)
                sctx.traveling_companions = t_comps or []
                if mstate.is_privacy_action and mstate.privacy_check_passed and mstate.privacy_partner_name:
                    p_low = mstate.privacy_partner_name.lower().strip()
                    existing_comp_names = {_get_npc_name(c).lower() for c in sctx.traveling_companions if _get_npc_name(c)}
                    if p_low not in existing_comp_names:
                        p_npc = next((n for n in (sctx.session.get("current_npcs") or []) if _get_npc_name(n).lower() == p_low), None)
                        if p_npc:
                            sctx.traveling_companions.append(p_npc)
                            existing_comp_names.add(p_low)
                sctx.left_behind_patrons = l_patrons or []
                sctx.stage_directives.append(f"[STAGE DIRECTION — ARCHITECTURAL EXPLORATION]: Entered inner chamber {sctx.effective_location}.")


def _check_stealth_failure_forced_eviction(sctx: _PreTurnStageContext) -> None:
    """Forcibly evict the player when a covert check fails inside a restricted/curfew zone."""
    if not sctx.party_cohesion_deferred and sctx.sess_id and sctx.actions and not sctx.is_movement:
        try:
            from mechanics.stealth import (
                break_stealth,
                is_strict_trespass_or_restricted_stealth_zone,
                record_failed_stealth_lockout,
            )
            from mechanics.world.locations.access_gate import get_node_effective_access_info
            from mechanics.world.locations.pathfinding import resolve_safe_open_eviction_destination

            lead_act = sctx.actions[0] if isinstance(sctx.actions[0], dict) else {}
            chk_obj = lead_act.get("check")
            chk_tier = str(
                (chk_obj.get("tier") if isinstance(chk_obj, dict) else getattr(chk_obj, "tier", ""))
                if chk_obj is not None
                else lead_act.get("tier", "")
            ).lower()
            chk_failed = chk_tier in ("fail", "failure", "crit_fail", "critical_failure") or (
                chk_obj is not None
                and not bool(chk_obj.get("succeeded", True) if isinstance(chk_obj, dict) else getattr(chk_obj, "succeeded", True))
            )
            act_lbl_low = str(lead_act.get("label") or lead_act.get("text") or "").lower()
            is_covert_attempt = bool(
                lead_act.get("is_stealth")
                or lead_act.get("stance") == "stealth"
                or str(lead_act.get("intent") or "").lower() in ("stealth_covert", "stealth")
                or str(lead_act.get("action_category") or "").lower() == "stealth"
                or str(lead_act.get("approach") or "").lower() == "stealth_guile"
                or any(
                    w in act_lbl_low
                    for w in (
                        "sneak", "infiltrate", "lockpick", "pick the lock", "slip past",
                        "creep", "[stealth", "[diversion", "shadow step", "careful bypass",
                    )
                )
            )
            if chk_failed and is_covert_attempt:
                c_nid = str(sctx.session.get("current_node_id") or db.resolve_node_id_from_location(sctx.sess_id, sctx.raw_curr) or "").strip()
                c_day = int(sctx.session.get("current_day", 1) or 1)
                c_min = int(sctx.session.get("current_minute", 480) or 480)
                record_failed_stealth_lockout(sctx.session, node_id=c_nid, label=str(lead_act.get("label") or ""))
                acc_here = (
                    get_node_effective_access_info(sctx.sess_id, c_nid, current_day=c_day, current_minute=c_min, scen_key=sctx.scen_key)
                    if c_nid
                    else {}
                )
                in_restricted_or_curfew = bool(
                    acc_here.get("access_tier") in ("restricted", "private", "locked")
                    or acc_here.get("curfew_active")
                    or acc_here.get("is_trespassing")
                    or acc_here.get("schedule_locked")
                    or is_strict_trespass_or_restricted_stealth_zone(sctx.session, lead_act)
                )
                if in_restricted_or_curfew:
                    evict_nid, evict_loc = resolve_safe_open_eviction_destination(
                        sctx.sess_id,
                        c_nid,
                        current_day=c_day,
                        current_minute=c_min,
                        scen_key=sctx.scen_key,
                        current_location=sctx.raw_curr,
                        previous_node_id=sctx.session.get("previous_node_id"),
                    )
                    if evict_loc and evict_loc != sctx.raw_curr:
                        sctx.is_movement = True
                        sctx.effective_location = evict_loc
                        sctx.effective_node_id = evict_nid or c_nid
                        sctx.movement_dest_str = evict_loc
                        sctx.session["travel_minutes_elapsed"] = int(sctx.session.get("travel_minutes_elapsed") or 0) + 10
                        break_stealth(sctx.session, reason="evicted_from_restricted_area", break_all=True)
                        sctx.stage_directives.append(
                            f"[MANDATORY OUTCOME — STEALTH FAILURE & IMMEDIATE EVICTION]: "
                            f"The player failed their stealth check ('{lead_act.get('label', 'stealth attempt')}') inside {sctx.raw_curr}. "
                            f"They were immediately spotted by security/authority and forcibly escorted out to '{evict_loc}'. "
                            f"Place the end of the turn at '{evict_loc}'."
                        )
        except Exception:
            pass


def resolve_pre_turn_destination_and_movement(sctx: _PreTurnStageContext) -> None:
    """Resolve pre-turn retreat, movement routing, realm transitions, micro-positioning, and eviction."""
    _resolve_combat_flee(sctx)
    if not sctx.is_movement and not is_in_combat(sctx.session) and sctx.actions:
        mstate = _MoveResolutionState()
        _check_party_cohesion_and_privacy_nudge(sctx, mstate)
        _scan_actions_and_match_destination(sctx, mstate)
        _handle_vessel_and_shortcut_actions(sctx, mstate)
        _evaluate_spatial_route_and_realm_transitions(sctx, mstate)
        _resolve_legacy_movement_fallback(sctx, mstate)
        _resolve_non_movement_micro_positioning(sctx, mstate)
        _check_stealth_failure_forced_eviction(sctx)
