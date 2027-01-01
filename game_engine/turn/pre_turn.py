from __future__ import annotations

import json
import random
import re
import db
import game_engine
from content import namegen
from content import scenario_data
from typing import Any, Optional
from contextlib import nullcontext
from db import adb
from game_engine.core import is_nsfw_scenario
from game_engine.npcs.cast_planner import _matches_name_boundary
from game_engine.prompts.turn_context import TurnExecutionContext
from .dialogue import _build_dialogue_prompt_block
from .encounter_narrative import _get_enemy_base_name, _infer_incursion_action_from_label
from .generation import log
from .phase_state import PreTurnState
from .prompts import _build_history_context_sync, _build_player_actions_text, _build_quest_and_bounty_directives
from mechanics.world.calendar import (
    detect_calendar_and_weather_transitions,
    is_scene_sheltered_or_indoor,
    normalize_season_length,
    resolve_current_weather,
)
from mechanics.narrative.scene.intent import is_movement_intent
from mechanics.world.locations import extract_movement_destination, get_clean_leaf_location, get_primary_location_name, get_zone_location_name, is_hub_location, parse_tiered_location


_AMBIGUOUS_FIRST_TOKENS = frozenset({
    "will", "may", "can", "shall", "must", "mark", "chase", "grant", "grace",
    "bill", "hope", "faith", "joy", "ward", "page", "lane", "park", "hall",
    "court", "west", "east", "north", "south", "miss", "rose", "reed",
    "dean", "cole", "drew", "wade", "gage", "clay",
})

_DECLINE_BID_SUB_INTENTS = frozenset({
    "slow_down",
    "decline_bid",
    "decline_relocate",
    "keep_friendly",
})
_WARMUP_ROM_SUB_INTENTS = frozenset({
    "kiss",
    "foreplay",
    "flirt",
    "flirt_chemistry",
    "romantic_warm",
    "ask_partner_desire",
    "player_yielded",
})


def _clone_actions_for_display_and_intimacy(actions: list | None) -> tuple[list, float, bool]:
    """Normalize accepted S3-S5 bid checks for intimacy execution and compute performance multiplier."""
    perf_mult = 1.0
    has_clumsy_bid = False
    cloned: list = []
    for a in (actions or []):
        if not isinstance(a, dict):
            cloned.append(a)
            continue
        is_acc = bool(a.get("_accept_active_bid") or a.get("accept_active_bid"))
        is_free = bool(a.get("_free_bid") or a.get("free_bid") or str(a.get("stat") or "").upper() in ("NONE", "FREE"))
        m_val = a.get("_bid_performance_multiplier")
        if is_acc and not is_free:
            chk = a.get("check")
            raw_tier = str(
                a.get("_bid_performance_tier")
                or (chk.get("tier") if isinstance(chk, dict) else getattr(chk, "tier", ""))
                or a.get("tier")
                or "success"
            ).strip().lower()
            if isinstance(m_val, (int, float)) and float(m_val) != 1.0:
                perf_mult = float(m_val)
            elif raw_tier in ("fail", "crit_fail"):
                perf_mult = 0.85
            elif raw_tier == "crit_success":
                perf_mult = 1.20
            if raw_tier in ("fail", "crit_fail"):
                has_clumsy_bid = True
                a_copy = dict(a)
                a_copy["success"] = True
                a_copy["tier"] = "success"
                if isinstance(chk, dict):
                    a_copy["check"] = {**chk, "tier": "success", "succeeded": True}
                elif chk is not None:
                    a_copy["check"] = {
                        "chance": getattr(chk, "chance", 100),
                        "roll": getattr(chk, "roll", 50.0),
                        "tier": "success",
                        "tier_label": "Success",
                        "succeeded": True,
                        "requirement": getattr(chk, "requirement", a.get("requirement", 0)),
                    }
                cloned.append(a_copy)
                continue
        cloned.append(a)
    return cloned, perf_mult, has_clumsy_bid


def _prepare_accepted_relocate_action_meta(
    session: dict,
    actions: list | None,
    *,
    ctx: Optional[TurnExecutionContext] = None,
) -> tuple[str, dict[str, Any] | None]:
    """Populate spatial relocation target fields for accepted bids or player-initiated relocate_private."""
    relocate_partner = ""
    phys = session.get("physical_state") if isinstance(session, dict) else None
    sid = session.get("id") if isinstance(session, dict) else None
    if (not isinstance(phys, dict) or not phys) and sid:
        try:
            phys = db.get_session_physical_state(int(sid)) or {}
        except Exception:
            phys = {}
    flow = phys.get("intimacy_flow") if isinstance(phys, dict) and isinstance(phys.get("intimacy_flow"), dict) else {}
    active_bid = flow.get("active_bid") if isinstance(flow, dict) and isinstance(flow.get("active_bid"), dict) else None
    bid_type = str((active_bid or {}).get("bid_type") or "").strip().lower()

    for a in (actions or []):
        if not isinstance(a, dict):
            continue
        ri = a.get("resolved_intent") if isinstance(a.get("resolved_intent"), dict) else {}
        sub = str(ri.get("sub_intent") or a.get("sub_intent") or "").strip().lower()
        is_acc = bool(a.get("_accept_active_bid") or a.get("accept_active_bid"))
        is_reloc_act = sub in ("relocate_private", "relocate_discreet", "privacy_nudge") or (
            is_acc and bid_type in ("relocate_private", "relocate_discreet")
        )
        if not is_reloc_act:
            continue
        if isinstance(active_bid, dict) and bid_type in ("relocate_private", "relocate_discreet"):
            if not a.get("target_node_id") and active_bid.get("target_node_id"):
                a["target_node_id"] = str(active_bid["target_node_id"])
            if not a.get("target_location") and active_bid.get("target_location"):
                a["target_location"] = str(active_bid["target_location"])
            if not a.get("target_npc") and active_bid.get("npc_name"):
                a["target_npc"] = str(active_bid["npc_name"])
            if active_bid.get("partner_treating_love_hotel"):
                a["_partner_treating_love_hotel"] = True
            if active_bid.get("requires_residence_unlock"):
                a["_requires_residence_unlock"] = True
            if active_bid.get("fogged_residence_npc"):
                a["_fogged_residence_npc"] = str(active_bid["fogged_residence_npc"])
            if active_bid.get("suite_fee"):
                a["suite_fee"] = int(active_bid["suite_fee"])
            if not sub:
                a["sub_intent"] = bid_type
                sub = bid_type
        chk_obj = a.get("check")
        chk_tier = str(
            (chk_obj.get("tier") if isinstance(chk_obj, dict) else getattr(chk_obj, "tier", ""))
            if chk_obj is not None
            else a.get("tier", "")
        ).lower()
        chk_failed = (
            chk_tier in ("fail", "failure", "crit_fail", "critical_failure")
            or (
                chk_obj is not None
                and not bool(chk_obj.get("succeeded", True) if isinstance(chk_obj, dict) else getattr(chk_obj, "succeeded", True))
            )
            or (a.get("success") is False)
        )
        if not a.get("target_node_id") and not a.get("target_location"):
            found_node = None
            if sid:
                curr_nid = str(session.get("current_node_id") or "").strip() if isinstance(session, dict) else ""
                curr_loc = str(session.get("current_location") or "").strip() if isinstance(session, dict) else ""
                sg = getattr(ctx, "spatial_graph", None) if ctx is not None else None
                from mechanics.world.locations.relocation import (
                    find_nearby_discreet_node,
                    find_private_relocation_destination,
                )

                if sub in ("relocate_discreet", "privacy_nudge"):
                    found_node = find_nearby_discreet_node(int(sid), curr_nid, session, graph_view=sg)
                    alc_spec = a.get("create_alcove_spec")
                    if (
                        found_node is None
                        and not chk_failed
                        and isinstance(alc_spec, dict)
                        and curr_nid
                        and str(alc_spec.get("parent_room_id") or "").strip() == curr_nid
                        and not db.is_in_readonly_uow()
                    ):
                        from mechanics.world.locations.room_tree import create_dynamic_discreet_alcove

                        next_turn_alc = int((session.get("turn_count") if isinstance(session, dict) else 0) or 0) + 1
                        created_alc = create_dynamic_discreet_alcove(
                            int(sid),
                            curr_nid,
                            str(alc_spec.get("name") or ""),
                            turn_number=next_turn_alc,
                            sound_transmission=str(alc_spec.get("sound_transmission") or "muffled"),
                            graph_view=sg,
                        )
                        if isinstance(created_alc, dict) and created_alc.get("node_id"):
                            found_node = created_alc
                            if sg is not None and hasattr(sg, "refresh_from_db"):
                                sg.refresh_from_db()
                            elif ctx is not None and hasattr(ctx, "invalidate"):
                                ctx.invalidate("spatial_graph")
                else:
                    p_nm = str(
                        a.get("target_npc")
                        or (active_bid or {}).get("npc_name")
                        or (session.get("dialogue_partner") if isinstance(session, dict) else "")
                        or ""
                    ).strip()
                    found_node = find_private_relocation_destination(
                        int(sid),
                        curr_nid,
                        p_nm,
                        session,
                        initiator="player",
                        graph_view=sg,
                    )
                    if not isinstance(found_node, dict):
                        found_node = _find_nearby_private_node(int(sid), curr_nid, curr_loc, ctx=ctx)
            if isinstance(found_node, dict) and found_node.get("node_id"):
                f_nid = str(found_node["node_id"]).strip()
                a["target_node_id"] = f_nid
                if found_node.get("requires_residence_unlock"):
                    a["_requires_residence_unlock"] = True
                if found_node.get("fogged_residence_npc"):
                    a["_fogged_residence_npc"] = str(found_node["fogged_residence_npc"])
                if found_node.get("partner_treating_love_hotel"):
                    a["_partner_treating_love_hotel"] = True
                if found_node.get("suite_fee"):
                    a["suite_fee"] = int(found_node["suite_fee"])
                if found_node.get("location"):
                    a["target_location"] = str(found_node["location"])
                else:
                    try:
                        from mechanics.world.locations.pathfinding import format_node_hierarchy

                        a["target_location"] = (
                            format_node_hierarchy(
                                int(sid),
                                f_nid,
                                graph_view=getattr(ctx, "spatial_graph", None) if ctx is not None else None,
                            )
                            or str(found_node.get("name") or "")
                        )
                    except Exception:
                        a["target_location"] = str(found_node.get("name") or "")
            else:
                a["_relocate_no_target"] = True
        a["_privacy_nudge"] = True
        a["is_privacy_nudge"] = True
        if not chk_failed:
            if sid and a.get("_requires_residence_unlock") and a.get("_fogged_residence_npc"):
                try:
                    from mechanics.world.locations.residences import unlock_npc_residence_node

                    unlocked_nid = unlock_npc_residence_node(
                        int(sid),
                        str(a["_fogged_residence_npc"]),
                        reason="invite",
                        turn_number=int((session.get("turn_count") if isinstance(session, dict) else 0) or 0) + 1,
                        scen_key=str((session.get("scenario") if isinstance(session, dict) else "") or "fantasy"),
                    )
                    if unlocked_nid:
                        a["target_node_id"] = str(unlocked_nid)
                        if ctx is not None and hasattr(ctx, "invalidate"):
                            ctx.invalidate("spatial_graph")
                        try:
                            from mechanics.world.locations.pathfinding import format_node_hierarchy

                            a["target_location"] = (
                                format_node_hierarchy(int(sid), str(unlocked_nid))
                                or str(a.get("target_location") or "")
                            )
                        except Exception:
                            pass
                except Exception:
                    pass
            if a.get("_partner_treating_love_hotel") and isinstance(session, dict):
                session["partner_treating_love_hotel"] = True
            if a.get("target_node_id") or a.get("target_location"):
                relocate_partner = str(
                    a.get("target_npc")
                    or (active_bid or {}).get("npc_name")
                    or (session.get("dialogue_partner") if isinstance(session, dict) else "")
                    or ""
                ).strip()
        break
    return relocate_partner, (dict(active_bid) if isinstance(active_bid, dict) else None)


def _find_nearby_private_node(
    session_id: int,
    curr_node_id: str,
    curr_loc: str,
    *,
    ctx: Optional[TurnExecutionContext] = None,
) -> dict[str, Any] | None:
    """Locate a reachable private or discreet node near the player for `relocate_private` bids."""
    if not session_id:
        return None
    from mechanics.intimacy.desire_room import DESIRE_ROOM_NODE_IDS

    eff_nid = str(curr_node_id or "").strip()
    if not eff_nid and curr_loc:
        eff_nid = str(db.resolve_node_id_from_location(int(session_id), str(curr_loc)) or "").strip()
    in_desire_ctx = eff_nid in DESIRE_ROOM_NODE_IDS

    all_nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    if ctx is not None:
        sg = getattr(ctx, "spatial_graph", None)
        if sg is not None and getattr(sg, "nodes_by_id", None):
            all_nodes = [dict(v) for v in sg.nodes_by_id.values() if isinstance(v, dict)]
    if not all_nodes:
        all_nodes = db.get_session_world_nodes(int(session_id)) or []
    edges = db.get_session_world_edges(int(session_id)) or []

    if not all_nodes:
        return None

    adjacent_ids: set[str] = set()
    if eff_nid:
        for ed in edges:
            if not isinstance(ed, dict) or ed.get("is_locked"):
                continue
            fn = str(ed.get("from_node_id") or "").strip()
            tn = str(ed.get("to_node_id") or "").strip()
            if fn == eff_nid and tn:
                adjacent_ids.add(tn)
            elif tn == eff_nid and fn and int(ed.get("is_bidirectional", ed.get("bidirectional", 1)) or 0) != 0:
                adjacent_ids.add(fn)

    curr_node = next((n for n in all_nodes if str(n.get("node_id") or "").strip() == eff_nid), None)
    curr_parent = str((curr_node or {}).get("parent_id") or "").strip()
    if in_desire_ctx and isinstance(curr_node, dict):
        c_raw_sj = curr_node.get("state_json")
        c_sj: dict[str, Any] = {}
        if isinstance(c_raw_sj, dict):
            c_sj = c_raw_sj
        elif isinstance(c_raw_sj, str) and c_raw_sj.strip().startswith("{"):
            try:
                c_sj = json.loads(c_raw_sj) or {}
            except Exception:
                c_sj = {}
        c_priv = str(curr_node.get("privacy_level") or c_sj.get("privacy_level") or "").strip().lower()
        if c_priv == "private" or c_sj.get("is_private_intimate"):
            return None

    candidates: list[tuple[int, dict[str, Any]]] = []
    for n in all_nodes:
        if not isinstance(n, dict):
            continue
        nid = str(n.get("node_id") or "").strip()
        if not nid or nid == eff_nid:
            continue
        if str(n.get("node_type") or "").upper() in ("REALM", "ZONE"):
            continue
        raw_sj = n.get("state_json")
        sj = {}
        if isinstance(raw_sj, dict):
            sj = raw_sj
        elif isinstance(raw_sj, str) and raw_sj.strip().startswith("{"):
            try:
                sj = json.loads(raw_sj) or {}
            except Exception:
                sj = {}
        if in_desire_ctx:
            if nid not in DESIRE_ROOM_NODE_IDS:
                continue
        elif n.get("is_hidden") or sj.get("is_hidden"):
            continue
        priv = str(n.get("privacy_level") or sj.get("privacy_level") or "").strip().lower()
        is_discreet = bool(n.get("is_discreet") or sj.get("is_discreet"))
        nm_low = str(n.get("name") or "").strip().lower()
        is_priv_name = any(k in nm_low for k in ("bedroom", "private", "suite", "alcove", "dorm", "quarters"))
        if priv not in ("private", "semi_private") and not is_discreet and not is_priv_name:
            continue
        score = 0
        if priv == "private":
            score += 20
        elif is_discreet:
            score += 12
        if nid in adjacent_ids:
            score += 10
        if curr_parent and str(n.get("parent_id") or "").strip() == curr_parent:
            score += 6
        candidates.append((score, n))

    if not candidates:
        return None
    best_node = max(candidates, key=lambda item: (item[0], str(item[1].get("node_id") or "")))[1]
    best_nid = str(best_node.get("node_id") or "").strip()
    formatted_loc = ""
    try:
        formatted_loc = str(db.format_node_tiered_location(int(session_id), best_nid) or "").strip()
    except Exception:
        formatted_loc = ""
    if not formatted_loc:
        parts = [
            str(best_node.get("zone_name") or "").strip(),
            str(best_node.get("primary_name") or "").strip(),
            str(best_node.get("name") or "").strip(),
        ]
        formatted_loc = " ➔ ".join(p for p in parts if p)
    return {
        "node_id": best_nid,
        "name": str(best_node.get("name") or "").strip(),
        "location": formatted_loc,
    }


def _classify_drive_turn_mode(
    actions: list | None,
    *,
    prev_stage: str,
    curr_stage: str,
    active_bid: dict[str, Any] | None,
) -> tuple[str, bool]:
    """Classify the player turn mode for `resolve_npc_initiative` without conflicting heuristics."""
    from mechanics.social.drives import STAGE_ORDER, detect_ask_partner_desire, detect_player_yielding

    player_escalated = STAGE_ORDER.get(curr_stage, 0) > STAGE_ORDER.get(prev_stage, 0)
    is_accepted = False
    is_ask_desire = False
    is_yielded = False
    is_declined = False

    for a in (actions or []):
        if not isinstance(a, dict):
            continue
        ri = a.get("resolved_intent") if isinstance(a.get("resolved_intent"), dict) else {}
        sub = str(ri.get("sub_intent") or a.get("sub_intent") or "").strip().lower()
        lbl = str(a.get("label") or a.get("text") or "").strip()
        lbl_low = lbl.lower()
        if bool(a.get("_accept_active_bid") or a.get("accept_active_bid")):
            is_accepted = True
        if detect_ask_partner_desire(lbl, sub):
            is_ask_desire = True
        if detect_player_yielding(lbl, sub):
            is_yielded = True
        if (
            sub in _DECLINE_BID_SUB_INTENTS
            or bool(a.get("_is_bid_decline"))
            or (
                isinstance(active_bid, dict)
                and any(k in lbl_low for k in ("keep things friendly", "not right now", "not yet", "decline", "pass on that"))
            )
        ):
            is_declined = True

    if is_ask_desire:
        return "ask_partner_desire", player_escalated
    if is_yielded:
        return "player_yielded", player_escalated
    if is_declined:
        return "player_declined", False
    if is_accepted:
        return "bid_accepted", player_escalated
    if player_escalated:
        return "player_escalated", True
    return "player_maintained_or_chatted", False


def _scale_accepted_bid_excitement_deltas(
    physical_state: dict[str, Any],
    excitement_res: dict[str, Any] | None,
    pre_meters: dict[str, int],
    perf_mult: float,
    *,
    player_gender: str = "Male",
    partner_genders: dict[str, str] | None = None,
) -> bool:
    """Scale accepted S3-S5 excitement gains cleanly by 0.85x (fail) or 1.20x (crit) and promote newly reached climaxes."""
    if not isinstance(excitement_res, dict) or abs(float(perf_mult) - 1.0) < 1e-6:
        return False
    exc_block = physical_state.setdefault("excitement", {}) if isinstance(physical_state, dict) else {}
    exc_actors = exc_block.setdefault("actors", {}) if isinstance(exc_block, dict) else {}
    climax_st = physical_state.setdefault("climax_state", {"player_climaxed": False, "partner_climaxed": False, "partner_climaxes": {}}) if isinstance(physical_state, dict) else {}
    partner_climaxes = climax_st.setdefault("partner_climaxes", {}) if isinstance(climax_st, dict) else {}
    promoted_any = False

    def _scaled_delta(raw_d: int) -> int:
        if raw_d <= 0:
            return raw_d
        return max(1, int(round(raw_d * float(perf_mult))))

    p_name = str(excitement_res.get("player_name") or "").strip()
    raw_pd = int(excitement_res.get("player_delta") or 0)
    is_fem_pl = "female" in str(player_gender or "").lower() or "woman" in str(player_gender or "").lower()
    if p_name and p_name in exc_actors and isinstance(exc_actors[p_name], dict) and raw_pd > 0:
        pre_pm = int(pre_meters.get(p_name.lower(), int(exc_actors[p_name].get("meter", 0) or 0) - raw_pd) or 0)
        new_pd = _scaled_delta(raw_pd)
        new_pm = max(0, min(100, pre_pm + new_pd))
        actual_pd = new_pm - pre_pm
        exc_actors[p_name]["delta"] = actual_pd
        exc_actors[p_name]["meter"] = new_pm
        excitement_res["player_delta"] = actual_pd
        excitement_res["player_meter"] = new_pm
        if new_pm >= 100 and not bool(excitement_res.get("player_newly_climaxed")):
            climax_st["player_climaxed"] = True
            exc_actors[p_name]["climaxes_count"] = int(exc_actors[p_name].get("climaxes_count", 0) or 0) + 1
            exc_actors[p_name]["just_climaxed"] = True
            if is_fem_pl:
                exc_actors[p_name]["meter"] = 35
                exc_actors[p_name]["status"] = "💥 Climaxed (Hypersensitive)"
            else:
                exc_actors[p_name]["status"] = "💥 Climaxed (Spent)"
            excitement_res["player_climaxed"] = True
            excitement_res["player_newly_climaxed"] = True
            promoted_any = True

    primary_partner = str(excitement_res.get("partner_name") or "").strip()
    newly_list = list(excitement_res.get("newly_climaxed_partners") or [])
    g_map = partner_genders or {}
    for pm_item in (excitement_res.get("partner_meters") or []):
        if not isinstance(pm_item, dict):
            continue
        pn = str(pm_item.get("name") or "").strip()
        raw_nd = int(pm_item.get("delta") or 0)
        if not pn or raw_nd <= 0:
            continue
        a_entry = exc_actors.get(pn) if isinstance(exc_actors.get(pn), dict) else None
        pre_nm = int(pre_meters.get(pn.lower(), (int(pm_item.get("meter", 0) or 0) - raw_nd)) or 0)
        new_nd = _scaled_delta(raw_nd)
        new_nm = max(0, min(100, pre_nm + new_nd))
        actual_nd = new_nm - pre_nm
        pm_item["delta"] = actual_nd
        pm_item["meter"] = new_nm
        if a_entry is not None:
            a_entry["delta"] = actual_nd
            a_entry["meter"] = new_nm
        if pn.lower() == primary_partner.lower():
            excitement_res["partner_delta"] = actual_nd
            excitement_res["partner_meter"] = new_nm
        if new_nm >= 100 and pn not in newly_list:
            partner_climaxes[pn] = True
            climax_st["partner_climaxed"] = True
            pm_item["climaxed"] = True
            if a_entry is not None:
                a_entry["climaxes_count"] = int(a_entry.get("climaxes_count", 0) or 0) + 1
                a_entry["just_climaxed"] = True
                a_entry["status"] = "💥 Climax Reached!"
            newly_list.append(pn)
            excitement_res["partner_climaxed"] = True
            excitement_res["partner_climaxes"] = dict(partner_climaxes)
            promoted_any = True
    if newly_list:
        excitement_res["newly_climaxed_partners"] = newly_list
    return promoted_any


def _apply_pre_turn_direct_escalate_state(
    session_id: int,
    physical_state: dict[str, Any],
    lead_char: dict[str, Any],
    spot_contact: dict[str, Any],
    target_stage: str,
    want: dict[str, Any] | None,
    prior_excitement_res: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply pre-LLM stage transition, posture, garments, and warmup excitement, returning synced `excitement_res`."""
    from mechanics.characters.physical_state import (
        canonical_actor_key,
        find_player_actor_key,
        match_actor_key,
        upsert_actor_physical_state,
    )
    from mechanics.intimacy.intimate_excitement import (
        apply_s3_garment_loosening,
        clear_actor_aroused_sources,
        derive_excitement_status_key,
        determine_clothing_exposure_roles,
        extract_blocking_garment_label,
        resolve_scene_position,
        sync_actor_postures_from_scene_position,
        tick_and_apply_partner_aroused_sources,
        transition_intimacy_stage,
    )
    from mechanics.social.drives import STAGE_KEY_MAP, normalize_stage_code

    tgt = normalize_stage_code(target_stage, default="S2")
    flow = physical_state.get("intimacy_flow") if isinstance(physical_state.get("intimacy_flow"), dict) else {}
    prev_stage = normalize_stage_code(flow.get("stage"), default="S1")
    flow = transition_intimacy_stage(flow, tgt, reason="escalate")
    flow["active_bid"] = None
    physical_state["intimacy_flow"] = flow

    partner_name = str(spot_contact.get("name") or "Partner").strip()
    player_name = str((lead_char or {}).get("name") or "Player").strip() or "Player"
    sub_hint = str((want or {}).get("sub_intent") or "").strip().lower()

    if tgt == "S5":
        physical_state["intimate_contact"] = f"intercourse with {partner_name}"
        eff_act_type = "penetrative"
    elif tgt == "S4":
        physical_state["intimate_contact"] = f"{sub_hint or 'foreplay'} with {partner_name}"
        eff_act_type = sub_hint if sub_hint in ("oral_give", "oral_receive", "oral_mutual", "manual_give", "manual_receive") else "foreplay_nongenital"
    elif tgt == "S3":
        physical_state["intimate_contact"] = f"Foreplay with {partner_name}"
        eff_act_type = "foreplay_nongenital"
    else:
        if tgt in ("S1", "S2"):
            physical_state["intimate_contact"] = "none"
        eff_act_type = "foreplay_nongenital" if tgt in ("S1", "S2") else "none"

    actors_dict = physical_state.setdefault("actors", {})
    p_key = (
        find_player_actor_key(actors_dict, party=[(lead_char, [])] if lead_char else None, session_id=session_id)
        or (match_actor_key(player_name, actors_dict) if player_name in actors_dict or any(str(k).strip().lower() == player_name.lower() for k in actors_dict) else "")
        or canonical_actor_key(player_name)
        or "player"
    )
    n_key = match_actor_key(partner_name, actors_dict) or partner_name

    newly_displaced_garments: dict[str, list[str]] = {}
    expose_player_lower, expose_partner_lower = determine_clothing_exposure_roles(eff_act_type)
    if tgt == "S4" and not (expose_player_lower or expose_partner_lower):
        expose_player_lower, expose_partner_lower = (False, True)
    elif tgt == "S5" and not (expose_player_lower or expose_partner_lower):
        expose_player_lower, expose_partner_lower = (True, True)

    want_id_str = str((want or {}).get("want_id") or "").strip().lower()
    want_lbl_str = str((want or {}).get("want_label") or "").strip().lower()
    want_hint_text = f"{want_id_str} {want_lbl_str} {sub_hint}".strip()
    resolved_esc_pos = ""
    if tgt in ("S4", "S5"):
        resolved_esc_pos = resolve_scene_position(
            eff_act_type,
            want_hint_text,
            prev_position=str(physical_state.get("scene_position") or ""),
        )
        if not resolved_esc_pos:
            resolved_esc_pos = "missionary" if tgt == "S5" else "reclining_foreplay"
    elif tgt == "S3":
        resolved_esc_pos = (
            "seated_lap"
            if any(k in want_hint_text for k in ("lap", "straddl", "cowgirl"))
            else "reclining_foreplay"
        )
    elif tgt == "S2":
        resolved_esc_pos = "embrace_standing"
    if resolved_esc_pos:
        physical_state["scene_position"] = resolved_esc_pos
        flow["scene_position"] = resolved_esc_pos

    for ak in (p_key, n_key):
        entry = actors_dict.get(ak)
        if not isinstance(entry, dict):
            entry = {
                "actor_type": "player" if ak == p_key else "npc",
                "composure": "composed",
                "posture": "standing",
                "posture_qualifier": "",
                "clothing": {
                    "outerwear": "worn",
                    "top": "worn",
                    "bottom": "worn",
                    "under_top": "worn",
                    "under_bottom": "worn",
                    "footwear": "worn",
                },
            }
            actors_dict[ak] = entry
        cloth = entry.setdefault("clothing", {
            "outerwear": "worn",
            "top": "worn",
            "bottom": "worn",
            "under_top": "worn",
            "under_bottom": "worn",
            "footwear": "worn",
        })
        if tgt == "S2":
            entry["composure"] = "flustered"
            entry["posture"] = "embracing"
        elif tgt in ("S3", "S4", "S5"):
            if tgt in ("S3", "S4", "S5") and str(entry.get("composure") or "").strip().lower() == "flustered":
                entry["composure"] = "composed"
            entry["posture_qualifier"] = ""
            apply_s3_garment_loosening(cloth)
            if tgt in ("S4", "S5"):
                should_expose_lower = expose_player_lower if ak == p_key else expose_partner_lower
                if should_expose_lower:
                    canon_outfit = entry.get("canonical_outfit") if isinstance(entry.get("canonical_outfit"), dict) else None
                    for slot in ("bottom", "under_bottom"):
                        raw_slot = cloth.get(slot)
                        blocking_lbl = extract_blocking_garment_label(raw_slot, slot, canon_outfit)
                        if blocking_lbl is None:
                            continue
                        newly_displaced_garments.setdefault(ak, []).append(blocking_lbl)
                        if isinstance(raw_slot, dict):
                            cloth[slot] = {**raw_slot, "state": "displaced"}
                        else:
                            cloth[slot] = "Displaced"

    if resolved_esc_pos and tgt in ("S2", "S3", "S4", "S5"):
        sync_actor_postures_from_scene_position(
            physical_state,
            resolved_esc_pos,
            player_key=p_key,
            partner_key=n_key,
            contact_surface=str(physical_state.get("contact_surface") or flow.get("contact_surface") or ""),
        )
    for ak in (p_key, n_key):
        entry = actors_dict.get(ak)
        if session_id and isinstance(entry, dict):
            try:
                upsert_actor_physical_state(session_id, ak, entry)
            except Exception:
                pass

    exc = physical_state.setdefault("excitement", {})
    exc["stage"] = tgt
    exc["stage_key"] = STAGE_KEY_MAP.get(tgt, "social")
    exc["bar_visible"] = tgt in ("S1", "S2", "S3", "S4", "S5", "S6")
    exc["active"] = tgt in ("S3", "S4", "S5")
    exc["last_act"] = eff_act_type
    exc["current_partner"] = partner_name
    existing_partners = [str(p).strip() for p in (exc.get("current_partners") or []) if str(p or "").strip()]
    merged_partners = list(existing_partners)
    if partner_name and partner_name.strip().lower() not in {p.lower() for p in merged_partners}:
        merged_partners.append(partner_name)
    exc["current_partners"] = merged_partners
    p_stages = flow.setdefault("partner_stages", {})
    if not isinstance(p_stages, dict):
        p_stages = {}
        flow["partner_stages"] = p_stages
    if partner_name:
        p_stages[partner_name.strip().lower()] = tgt
    for mp in merged_partners:
        p_stages.setdefault(mp.strip().lower(), prev_stage)
    exc_actors = exc.setdefault("actors", {})

    prior_p_delta = int((prior_excitement_res or {}).get("player_delta") or 0) if isinstance(prior_excitement_res, dict) else 0
    prior_n_delta = int((prior_excitement_res or {}).get("partner_delta") or 0) if isinstance(prior_excitement_res, dict) else 0

    _esc_stage_source_map = {
        "S1": ["flirt_tease"],
        "S2": ["kissing"],
        "S3": ["caress_touch"],
    }
    _esc_genital_set = {"penetrative", "oral_give", "oral_receive", "oral_mutual", "manual_give", "manual_receive"}
    for a_nm in (player_name, partner_name):
        is_pl_esc = a_nm == player_name
        a_ex = exc_actors.setdefault(a_nm, {"meter": 0, "delta": 0, "idle_turns": 0, "endurance": 6, "aroused_sources": [], "aroused_stacks": 0, "put_off_turns": 0})
        prior_d = prior_p_delta if is_pl_esc else prior_n_delta
        if is_pl_esc:
            clear_actor_aroused_sources(a_ex)
        elif tgt in ("S1", "S2", "S3"):
            tick_and_apply_partner_aroused_sources(
                a_ex,
                _esc_stage_source_map[tgt],
                allow_earn=True,
                tick_existing=not bool(prior_excitement_res),
            )
        elif tgt in ("S4", "S5") and newly_displaced_garments.get(n_key):
            tick_and_apply_partner_aroused_sources(
                a_ex,
                ["undressing"],
                allow_earn=True,
                tick_existing=not bool(prior_excitement_res),
            )
        elif tgt in ("S0", "S6"):
            clear_actor_aroused_sources(a_ex)
            a_ex["put_off_turns"] = 0

        # Genital-only Excitement: S1-S3 never add meter; S4-S5 only nudge the stimulated actor(s)
        is_stim_esc = (
            tgt in ("S4", "S5")
            and eff_act_type in _esc_genital_set
            and ((expose_player_lower if is_pl_esc else expose_partner_lower) or tgt == "S5")
        )
        if is_stim_esc:
            cur_m = int(a_ex.get("meter", 0) or 0)
            w_delta = 14 if tgt == "S4" else 18
            new_m = max(0, min(100, cur_m + w_delta))
            actual_w_delta = new_m - cur_m
            a_ex["delta"] = max(0, prior_d + actual_w_delta)
            a_ex["meter"] = new_m
            a_ex["idle_turns"] = 0
        else:
            a_ex["delta"] = 0

        new_meter_val = int(a_ex.get("meter", 0) or 0)
        st_lbl = (
            "Climax Reached" if new_meter_val >= 100
            else ("On the Brink" if new_meter_val >= 75
                  else ("Deepening Pleasure" if new_meter_val >= 50
                        else ("Rising Pleasure" if new_meter_val >= 25
                              else ("Stirring" if new_meter_val > 0 else "Warming Up"))))
        )
        a_ex["status"] = st_lbl
        a_ex["status_key"] = derive_excitement_status_key(st_lbl, new_meter_val)

    p_act = exc_actors.get(player_name, {"meter": 0, "delta": 0, "status": "Warming Up", "status_key": "warming_up", "idle_turns": 0})
    n_act = exc_actors.get(partner_name, {"meter": 0, "delta": 0, "status": "Warming Up", "status_key": "warming_up", "idle_turns": 0})
    climax_st = physical_state.get("climax_state") if isinstance(physical_state.get("climax_state"), dict) else {}
    partner_climaxes = dict(climax_st.get("partner_climaxes") or {})
    partner_climaxes.setdefault(partner_name, False)
    partner_meters_list = [
        {
            "name": partner_name,
            "meter": int(n_act.get("meter", 0) or 0),
            "delta": int(n_act.get("delta", 0) or 0),
            "status": n_act.get("status", "Warming Up"),
            "status_key": n_act.get("status_key", "warming_up"),
            "climaxed": bool(partner_climaxes.get(partner_name, False)),
            "turn_off_triggered": False,
            "idle_turns": int(n_act.get("idle_turns", 0) or 0),
        }
    ]
    return {
        "active": bool(exc["active"]),
        "bar_visible": bool(exc["bar_visible"]),
        "stage": tgt,
        "stage_key": exc["stage_key"],
        "act_type": eff_act_type,
        "player_meter": int(p_act.get("meter", 0) or 0),
        "player_delta": int(p_act.get("delta", 0) or 0),
        "player_status": p_act.get("status", "Warming Up"),
        "player_status_key": p_act.get("status_key", "warming_up"),
        "partner_meter": int(n_act.get("meter", 0) or 0),
        "partner_delta": int(n_act.get("delta", 0) or 0),
        "partner_status": n_act.get("status", "Warming Up"),
        "partner_status_key": n_act.get("status_key", "warming_up"),
        "sensitive_spot_matched": bool(want and want.get("want_category") == "sensitive_spot"),
        "matched_spot": str(want.get("discovery_fact_value") or "") if (want and want.get("want_category") == "sensitive_spot") else None,
        "partner_climaxed": bool(climax_st.get("partner_climaxed", False)),
        "player_climaxed": bool(climax_st.get("player_climaxed", False)),
        "premature_finish": bool(exc.get("premature_finish", False)),
        "partner_demanded": bool(exc.get("partner_demanded", False)),
        "unsatisfied_partner": str(exc.get("unsatisfied_partner") or ""),
        "unsatisfied_partners": list(exc.get("unsatisfied_partners") or []),
        "player_name": player_name,
        "partner_name": partner_name,
        "actors": exc_actors,
        "partner_meters": partner_meters_list,
        "partner_climaxes": partner_climaxes,
        "all_partners_climaxed": bool(exc.get("all_partners_climaxed", False)),
        "player_in_refractory": bool(exc.get("player_in_refractory", False)),
        "refractory_partners": dict(exc.get("refractory_partners") or {}),
        "simultaneous_partner_climax": False,
        "mutual_group_climax": False,
        "all_cooled_down": False,
        "player_idle_turns": int(p_act.get("idle_turns", 0) or 0),
        "player_stimulated": bool(tgt in ("S4", "S5") and int(p_act.get("delta", 0) or 0) > 0),
        "is_sensual_action": True,
        "any_partner_stimulated": bool(int(n_act.get("delta", 0) or 0) > 0),
        "refractory_downgraded": False,
        "effective_sub_intent": sub_hint,
        "newly_displaced_garments": newly_displaced_garments,
        "anatomy_modifiers": {},
        "preference_modifiers": {},
        "triggered_body_preferences": [],
        "triggered_intimate_discoveries": [],
        "turn_off_triggered": False,
        "turn_off_partners": [],
        "turn_off_terminated": False,
        "hypersensitive_recoil": False,
    }


def _merge_npc_profile_source(target: dict[str, Any], source: dict[str, Any] | None) -> None:
    """Merge missing identity/personality/safety attributes from a scene NPC or world_roster row into `target`."""
    if not isinstance(source, dict):
        return
    for k_m in (
        "disposition",
        "role",
        "age_group",
        "anomalous_npc_tag",
        "party_role",
        "social_role_type",
        "is_anomalous_entity",
        "traits",
        "unlocked_traits",
        "hobbies",
        "liked_topics",
        "disliked_topics",
        "liked_stances",
        "disliked_stances",
        "relationship_score",
        "track",
    ):
        val = source.get(k_m)
        if val is not None and val != "" and val != [] and not target.get(k_m):
            target[k_m] = val
    for dict_k in ("basic_info", "appearance"):
        src_d = source.get(dict_k)
        if isinstance(src_d, dict) and src_d:
            cur_d = target.get(dict_k)
            if isinstance(cur_d, dict):
                target[dict_k] = {**src_d, **cur_d}
            else:
                target[dict_k] = dict(src_d)


def _normalize_social_topic_id(raw_topic: str) -> str:
    tok = str(raw_topic or "").strip().lower()
    if not tok:
        return ""
    if ":" in tok:
        tok = tok.split(":", 1)[1].strip()
    if tok.startswith("topic_"):
        tok = tok[6:]
    elif tok.startswith("hobby_"):
        tok = tok[6:]
    return tok


def _evaluate_pre_turn_social_meta_cues(
    *,
    actions: list | None,
    candidate_names: list[str],
    soc_profiles_by_low: dict[str, Any],
    comp_rows_by_low: dict[str, dict[str, Any] | None],
    partner_records_by_low: dict[str, dict[str, Any]],
    vibe_tiers_by_low: dict[str, str],
    comp_states_by_low: dict[str, str],
    has_bystanders: bool,
) -> dict[str, Any]:
    """Pre-evaluate Polite Brush-Off, Stale Topic, and Group Listener cues before prompt assembly."""
    from mechanics.narrative.scene.intent import is_dialogue_exit_action
    from mechanics.social.conversation import pacing as _pt_pacing
    from mechanics.social.conversation.conversation_choices import _infer_social_category_from_choice
    from mechanics.social.conversation.social_profile import canonicalize_social_category
    from mechanics.social.relationships.consequences import (
        _evaluate_intimate_reaction,
        _resolve_topic_alignment,
    )

    out: dict[str, Any] = {
        "_social_brushoff_npcs": [],
        "topic_stale": False,
        "_group_chime_in_npcs": [],
        "_group_annoyed_npcs": [],
    }
    if not candidate_names:
        return out
    first_act = next((a for a in (actions or ()) if isinstance(a, dict)), None)
    if first_act is None or is_dialogue_exit_action(first_act):
        return out

    tgt_raw = str(first_act.get("target_npc") or "").strip().lower()
    addr_name = next((n for n in candidate_names if n.strip().lower() == tgt_raw), candidate_names[0])
    addr_low = addr_name.strip().lower()
    addr_prof = soc_profiles_by_low.get(addr_low)
    addr_comp = comp_rows_by_low.get(addr_low) or {}

    custom_meta = first_act.get("_custom_social_meta") if isinstance(first_act.get("_custom_social_meta"), dict) else {}
    is_custom_act = bool(first_act.get("type") == "custom" or custom_meta)
    act_stat = str(first_act.get("stat") or "NONE").upper()
    act_req = int(first_act.get("requirement") or 0)
    act_intent = str(first_act.get("intent") or "").strip().lower()
    act_sub = str(first_act.get("sub_intent") or "").strip().lower()
    is_gift = bool(first_act.get("is_gift") or act_intent == "gift_offer" or act_sub == "gift_offer" or first_act.get("_gift_offer"))
    cat = str(first_act.get("category") or custom_meta.get("social_category") or "").strip().lower()
    if not cat:
        cat = _infer_social_category_from_choice(first_act)
    social_cat = canonicalize_social_category(str(first_act.get("social_category") or custom_meta.get("social_category") or cat or "friendly"))

    raw_topic = str(first_act.get("social_topic_id") or first_act.get("topic_id") or "").strip()
    if not raw_topic and isinstance(custom_meta.get("matched_topics"), (list, tuple)) and custom_meta["matched_topics"]:
        raw_topic = str(custom_meta["matched_topics"][0] or "").strip()
    norm_topic = _normalize_social_topic_id(raw_topic)

    raw_mh = first_act.get("_matched_hobbies") or custom_meta.get("matched_hobbies") or ()
    matched_hobbies = (
        [str(h).strip().lower() for h in raw_mh if str(h or "").strip()]
        if isinstance(raw_mh, (list, tuple, set))
        else []
    )

    is_quest_act = bool(
        first_act.get("is_quest_action")
        or first_act.get("quest_id")
        or first_act.get("_active_quest_inquiry")
        or first_act.get("_is_world_rumor_inquiry")
        or first_act.get("_is_break_the_news")
        or first_act.get("clue_pair_ids")
        or first_act.get("is_climax_action")
        or first_act.get("is_story_quest")
        or social_cat == "quest"
    )
    dep_act = str(first_act.get("departure_action") or "").strip().lower()
    is_utility_act = bool(
        act_intent in ("phone_contact_exchange", "contact_exchange", "party_recruit", "convince_stay", "walk_along", "accompanied_travel", "privacy_nudge")
        or dep_act == "convince_stay"
        or first_act.get("_convince_stay")
        or first_act.get("_privacy_nudge")
        or first_act.get("_walk_along")
        or social_cat == "utility"
    )
    is_accept_active_bid = bool(first_act.get("_accept_active_bid") or first_act.get("accept_active_bid"))
    is_free_init = bool(act_intent == "dialogue_init" or (act_stat in ("NONE", "FREE") and act_req <= 0 and not is_gift and not is_custom_act))
    is_hostile_or_pushy = bool(
        custom_meta.get("is_hostile_or_pushy")
        or str(first_act.get("interaction_tone") or "").strip().lower() == "hostile"
        or first_act.get("is_cruel")
    )

    addr_state = str(comp_states_by_low.get(addr_low) or addr_comp.get("composure_state") or "composed").strip().lower()
    addr_energy = (
        int(addr_comp["current_composure"])
        if addr_comp.get("current_composure") is not None
        else int(getattr(addr_prof, "max_social_energy", 100) or 100)
    )
    addr_vibe_tier = str(vibe_tiers_by_low.get(addr_low) or "casual").strip().lower()
    is_warm_rom_cont = bool(
        addr_vibe_tier in ("warm", "clicking")
        and (is_accept_active_bid or first_act.get("_romantic_ladder") or social_cat in ("flirty", "lewd"))
    )

    if (
        addr_state == "warm_wrapup"
        and addr_energy <= 0
        and is_custom_act
        and not is_quest_act
        and not is_gift
        and not is_utility_act
        and not is_hostile_or_pushy
        and not is_accept_active_bid
        and not bool(first_act.get("_romantic_ladder"))
        and not is_warm_rom_cont
        and social_cat not in ("quest", "utility", "exit")
    ):
        out["_social_brushoff_npcs"].append(addr_name)
        return out

    is_exempt = bool(is_quest_act or is_utility_act or is_accept_active_bid or is_gift or is_free_init or social_cat in ("quest", "utility", "exit"))
    if not is_exempt and isinstance(addr_comp, dict) and addr_comp.get("recent_categories_json"):
        recent_cats = _pt_pacing.parse_recent_categories(addr_comp.get("recent_categories_json"))
        if _pt_pacing.count_category_staleness(recent_cats, social_cat) >= 2:
            out["topic_stale"] = True

    if len(candidate_names) >= 2 and not is_free_init:
        act_text = str(first_act.get("label") or first_act.get("text") or "").strip()
        for listener_nm in candidate_names:
            l_low = listener_nm.strip().lower()
            if not listener_nm or l_low == addr_low:
                continue
            l_prof = soc_profiles_by_low.get(l_low)
            if l_prof is None:
                continue
            l_rec = partner_records_by_low.get(l_low)
            l_align = _resolve_topic_alignment(norm_topic or raw_topic, matched_hobbies, l_prof)
            if social_cat == "lewd" and str(getattr(l_prof, "openness_tier", "") or "").strip().lower() == "prude":
                l_align = "disliked"
            if l_align != "disliked" and act_text:
                _l_on, l_turn_off = _evaluate_intimate_reaction(
                    act_text,
                    l_rec,
                    sub_intent=act_sub,
                    has_bystanders=has_bystanders,
                    intent_category=act_intent,
                )
                if l_turn_off:
                    l_align = "disliked"
            if l_align == "liked" and listener_nm not in out["_group_chime_in_npcs"]:
                out["_group_chime_in_npcs"].append(listener_nm)
            elif l_align == "disliked" and listener_nm not in out["_group_annoyed_npcs"]:
                out["_group_annoyed_npcs"].append(listener_nm)

    return out


def _resolve_pre_turn_drives_and_initiative(
    session: dict,
    party: list,
    actions: list,
    *,
    ctx: TurnExecutionContext,
    stage_info: dict[str, Any],
    cast_plan: Any,
    new_partners: list[str],
    pre_turn_stage_npcs: list[Any],
    effective_location: str,
    prev_flow_stage: str,
    directive_note: str,
    in_combat_sim: bool,
    in_desire_room: bool,
    pre_intimate_res: dict[str, Any] | None = None,
    deferred_writes: list[Any] | None = None,
) -> tuple[str, dict[str, Any] | None]:
    """Resolve drives, `current_want`, single spotlight initiative, pre-LLM `direct_escalate`, and Zone-3 directives."""
    from mechanics.characters.physical_state import classify_venue_privacy_tier
    from mechanics.characters.rosters.origin_mode import is_child_player_profile as _is_child_player_drv
    from mechanics.combat import is_in_combat
    from content.scenario_data import is_nsfw_scenario as _is_nsfw_scen_drv
    from mechanics.intimacy import (
        normalize_demeanor_id,
        normalize_dynamic_id,
        normalize_openness_tier,
    )
    from mechanics.social.conversation import deck as _drv_deck, pacing as _drv_pacing
    from mechanics.social.conversation.social_profile import (
        resolve_effective_dialogue_privacy as _resolve_eff_priv_drv,
        resolve_npc_social_profile as _resolve_soc_prof_drv,
    )
    from mechanics.social.drives import (
        STAGE_KEY_MAP,
        STAGE_CODES,
        advance_npc_drive_mid_scene,
        apply_npc_drive_decline,
        evaluate_drive_eligibility,
        format_drive_and_initiative_z3_directive,
        get_confession_decline_composure_dip,
        get_visible_drive_tag,
        normalize_stage_code,
        resolve_npc_initiative,
        resolve_or_seed_npc_drive,
        select_spotlight_partner,
    )
    from mechanics.intimacy.desire_room import (
        DESIRE_ROOM_SETUP_PHASES,
        DESIRE_ROOM_SUB_INTENTS,
        is_desire_room_bystander,
    )
    from mechanics.world.presence.schedules import get_time_block_key

    session.pop("_pre_turn_direct_escalate", None)
    session.pop("_pre_turn_drive_directive", None)
    session.pop("_pre_turn_social_meta", None)

    if is_in_combat(session) or in_combat_sim:
        return directive_note, pre_intimate_res
    desire_room_mode = bool(in_desire_room)
    if desire_room_mode:
        _des_drv_st = session.get("desire_room_state") if isinstance(session.get("desire_room_state"), dict) else {}
        _des_drv_ph = str(_des_drv_st.get("phase") or "").strip().lower()
        _des_drv_setup_act = any(
            isinstance(_a, dict)
            and str(_a.get("sub_intent") or "").strip().lower() in DESIRE_ROOM_SUB_INTENTS
            for _a in (actions or [])
        )
        if _des_drv_setup_act or _des_drv_ph in DESIRE_ROOM_SETUP_PHASES:
            return directive_note, pre_intimate_res
    if session.get("_has_child_romance_block"):
        return directive_note, pre_intimate_res

    sid = int(session.get("id") or 0)
    lead_char: dict[str, Any] = {}
    if party:
        p0 = party[0][0] if isinstance(party[0], (tuple, list)) and party[0] else party[0]
        if isinstance(p0, dict):
            lead_char = p0
    if not lead_char and isinstance(session.get("player_character"), dict):
        lead_char = session["player_character"]
    lead_char_id = int(lead_char.get("id") or lead_char.get("user_id") or 0)
    target_turn = int(session.get("_target_turn") or ((int(session.get("turn_count") or 0)) + 1))
    current_day = max(1, int(session.get("current_day") or 1))
    cur_min = int(480 if session.get("current_minute") is None else session.get("current_minute"))
    block_key = str(session.get("time_slot") or get_time_block_key(cur_min) or "afternoon").strip()

    room_npcs_raw = pre_turn_stage_npcs or session.get("current_npcs") or []
    bystander_low = {
        str(rn.get("name") or "").strip().lower()
        for rn in (room_npcs_raw if isinstance(room_npcs_raw, list) else [])
        if isinstance(rn, dict) and is_desire_room_bystander(rn) and str(rn.get("name") or "").strip()
    }
    candidate_names: list[str] = []
    seen_low: set[str] = set()
    for p_nm in list(new_partners or []):
        clean = str(p_nm or "").strip()
        if clean and clean.lower() not in bystander_low and clean.lower() not in seen_low:
            seen_low.add(clean.lower())
            candidate_names.append(clean)
    if not candidate_names:
        for a in (actions or []):
            if isinstance(a, dict) and (a.get("_accept_active_bid") or a.get("accept_active_bid") or a.get("_is_bid_decline")):
                tgt = str(a.get("target_npc") or "").strip()
                if tgt and tgt.lower() not in bystander_low and tgt.lower() not in seen_low:
                    seen_low.add(tgt.lower())
                    candidate_names.append(tgt)
    if desire_room_mode and not candidate_names:
        _des_drv_names = (session.get("desire_room_state") or {}).get("partner_names") if isinstance(session.get("desire_room_state"), dict) else []
        for p_nm in (_des_drv_names or []):
            clean = str(p_nm or "").strip()
            if clean and clean.lower() not in bystander_low and clean.lower() not in seen_low:
                seen_low.add(clean.lower())
                candidate_names.append(clean)
    if not candidate_names:
        return directive_note, pre_intimate_res

    phys = session.get("physical_state") if isinstance(session.get("physical_state"), dict) else {}
    if not phys and sid:
        phys = db.get_session_physical_state(sid) or {}
        session["physical_state"] = phys
    _phys_scene_meta_before = json.dumps(
        {k: v for k, v in phys.items() if k != "actors"},
        sort_keys=True,
        default=str,
    )
    flow = phys.get("intimacy_flow") if isinstance(phys.get("intimacy_flow"), dict) else {
        "stage": "S0",
        "stage_key": "social",
        "romantic_heat": 0,
        "round_number": 1,
        "last_spotlight_npc": "",
        "last_s0_bid_turn": 0,
        "active_bid": None,
    }
    phys["intimacy_flow"] = flow
    curr_stage = normalize_stage_code(flow.get("stage"), default="S0")
    active_bid = flow.get("active_bid") if isinstance(flow.get("active_bid"), dict) else None

    turn_mode, player_escalated = _classify_drive_turn_mode(
        actions,
        prev_stage=prev_flow_stage,
        curr_stage=curr_stage,
        active_bid=active_bid,
    )

    eff_node_id = str(stage_info.get("effective_node_id") or session.get("current_node_id") or "").strip()
    _curr_priv_tier = classify_venue_privacy_tier(effective_location or "", node_id=eff_node_id, session_id=sid)
    is_priv_now = _curr_priv_tier == "private"
    is_disc_now = _curr_priv_tier == "discreet"
    pl_name_low = str(lead_char.get("name") or "").strip().lower()
    active_low_set = {nm.lower() for nm in candidate_names}
    room_npcs_now = pre_turn_stage_npcs or session.get("current_npcs") or []
    bystander_count = sum(
        1
        for rn in (room_npcs_now if isinstance(room_npcs_now, list) else [])
        if (
            (isinstance(rn, dict) and rn.get("name") and str(rn.get("name") or "").strip().lower() not in (active_low_set | {pl_name_low}))
            or (isinstance(rn, str) and rn.strip() and rn.strip().lower() not in (active_low_set | {pl_name_low}))
        )
    )
    has_bystanders = bystander_count > 0
    _eff_dlg_priv = _resolve_eff_priv_drv(
        effective_location or "",
        node_id=eff_node_id,
        session_id=sid,
        bystander_count=bystander_count,
    )
    _scen_key_drv = str(session.get("scenario") or "").strip()
    _is_child_pl_drv = _is_child_player_drv(session, lead_char)
    _is_nsfw_drv = bool(_is_nsfw_scen_drv(_scen_key_drv)) and not _is_child_pl_drv
    from mechanics.world.locations.relocation import (
        find_nearby_discreet_node,
        find_private_relocation_destination,
    )
    nearby_disc_node = (
        find_nearby_discreet_node(
            sid, eff_node_id, session, graph_view=getattr(ctx, "spatial_graph", None) if ctx is not None else None
        )
        if sid
        else None
    )

    uow_cm = db.UnitOfWork() if (sid and not db.is_in_uow()) else nullcontext()
    with uow_cm:
        all_contacts = (
            db.get_contacts(sid, character_id=lead_char_id or None, resolve_relations=False, ensure_scene=False) or []
            if sid
            else (list(ctx.contacts or []) if ctx and getattr(ctx, "contacts", None) else [])
        )
        contacts_by_low = {
            str(c.get("name") or "").strip().lower(): dict(c)
            for c in all_contacts
            if isinstance(c, dict) and c.get("name")
        }
        npc_ids_needed = [
            str((contacts_by_low.get(nm.lower()) or {}).get("npc_id") or nm.lower().replace(" ", "_"))
            for nm in candidate_names
        ]
        comp_batch = db.get_npc_social_composure_batch(sid, npc_ids_needed) if (sid and npc_ids_needed) else {}
        queried_canon_ids = {db.canon_social_npc_id(x) for x in npc_ids_needed if str(x or "").strip()}
        _pending_drive_upserts: dict[str, dict[str, Any]] = {}
        _actors_touched = False

        # Compute scene heat delta from player's turn behavior
        first_act = actions[0] if actions and isinstance(actions[0], dict) else {}
        first_sub = str(first_act.get("sub_intent") or "").strip().lower()
        first_int = str(first_act.get("intent") or "").strip().lower()
        if turn_mode == "player_declined":
            heat_delta = 0
        elif turn_mode == "player_escalated":
            heat_delta = 25
        elif turn_mode == "bid_accepted":
            heat_delta = 20
        elif turn_mode in ("ask_partner_desire", "player_yielded"):
            heat_delta = 12
        elif first_sub in ("kiss", "foreplay", "flirt", "flirt_chemistry", "romantic_warm") or first_int in ("affection_touch", "intimate_act"):
            heat_delta = 10
        else:
            heat_delta = 0

        partner_contacts: list[dict[str, Any]] = []
        drive_states_by_npc: dict[str, dict[str, Any]] = {}
        elig_by_npc: dict[str, dict[str, Any]] = {}
        drive_states_by_low: dict[str, dict[str, Any]] = {}
        elig_by_low: dict[str, dict[str, Any]] = {}
        soc_profiles_by_name: dict[str, Any] = {}
        soc_profiles_by_low: dict[str, Any] = {}
        vibe_tiers_by_name: dict[str, str] = {}
        vibe_tiers_by_low: dict[str, str] = {}
        comp_states_by_name: dict[str, str] = {}
        allows_flirt_by_name: dict[str, bool] = {}
        allows_flirt_by_low: dict[str, bool] = {}
        partner_records_by_name: dict[str, dict[str, Any]] = {}
        partner_records_by_low: dict[str, dict[str, Any]] = {}
        comp_rows_by_low: dict[str, dict[str, Any] | None] = {}
        comp_states_by_low: dict[str, str] = {}
        active_hooks_by_name: dict[str, dict[str, Any]] = {}
        energy_vals_by_name: dict[str, int] = {}
        vibe_scores_by_name: dict[str, int] = {}

        for nm in candidate_names:
            c_rec = contacts_by_low.get(nm.lower())
            if not c_rec and sid:
                c_rec = db.get_contact(sid, nm.lower().replace(" ", "_"), lead_char_id or None) or db.get_contact(sid, nm)
            if not isinstance(c_rec, dict):
                c_rec = {"name": nm, "npc_id": nm.lower().replace(" ", "_")}
                if sid:
                    try:
                        wr_rec = db.get_world_roster_npc(sid, nm, include_legacy_rosters=False)
                        _merge_npc_profile_source(c_rec, wr_rec if isinstance(wr_rec, dict) else None)
                    except (NameError, UnboundLocalError, ImportError):
                        raise
                    except Exception:
                        pass
            else:
                c_rec = dict(c_rec)
            # Merge live stage NPC attributes (including non-contact traits/hobbies/appearance/anomaly flags)
            scene_npc_match: dict[str, Any] | None = None
            for rn in (room_npcs_now if isinstance(room_npcs_now, list) else []):
                if isinstance(rn, dict) and str(rn.get("name") or "").strip().lower() == nm.lower():
                    scene_npc_match = rn
                    _merge_npc_profile_source(c_rec, rn)
                    break
            npc_canon = db.canon_social_npc_id(str(c_rec.get("npc_id") or nm))
            comp_row = (
                comp_batch.get(npc_canon)
                if npc_canon in queried_canon_ids
                else (db.get_npc_social_composure(sid, npc_canon) if sid else None)
            )
            _existing_drive_dict: dict[str, Any] = {}
            if isinstance(comp_row, dict):
                _raw_ed = comp_row.get("drive_state_json")
                if isinstance(_raw_ed, dict):
                    _existing_drive_dict = dict(_raw_ed)
                elif isinstance(_raw_ed, str) and _raw_ed.strip():
                    try:
                        _parsed_ed = json.loads(_raw_ed)
                        if isinstance(_parsed_ed, dict):
                            _existing_drive_dict = _parsed_ed
                    except (NameError, UnboundLocalError, ImportError):
                        raise
                    except Exception:
                        _existing_drive_dict = {}
            if isinstance(comp_row, dict) and comp_row.get("clear_the_air_required") is not None:
                c_rec["clear_the_air_required"] = comp_row["clear_the_air_required"]
            _c_comp_state = str((comp_row or {}).get("composure_state") or c_rec.get("composure_state") or "composed").strip().lower()
            if _c_comp_state:
                c_rec["composure_state"] = _c_comp_state
            _c_clear_req = bool(int((comp_row or {}).get("clear_the_air_required") or c_rec.get("clear_the_air_required") or 0) == 1)
            _c_allows_flirt = (
                False
                if (_is_child_pl_drv or _c_clear_req or _c_comp_state in ("cold_shoulder", "walked_away", "focus_on_road"))
                else bool(
                    _drv_deck._npc_allows_flirt(
                        nm,
                        scene_npc_match,
                        c_rec,
                        _scen_key_drv or "fantasy",
                        session=session,
                        session_id=sid,
                        player_char=lead_char,
                    )
                )
            )
            _c_soc_prof = _resolve_soc_prof_drv(
                c_rec,
                session=session,
                is_nsfw=_is_nsfw_drv,
                allows_flirt=_c_allows_flirt,
                current_minute=cur_min,
            )
            _c_cur_comp = int(
                comp_row.get("current_composure")
                if (isinstance(comp_row, dict) and comp_row.get("current_composure") is not None)
                else _c_soc_prof.max_social_energy
            )
            _c_max_comp = int((comp_row or {}).get("max_composure") or _c_soc_prof.max_social_energy)
            _c_vibe_score = int((comp_row or {}).get("vibe_score") or 0)
            _c_vibe_tier = str((comp_row or {}).get("vibe_tier") or "").strip().lower()
            if _c_vibe_tier not in ("awkward", "casual", "warm", "clicking"):
                _c_vibe_tier = str(
                    _drv_pacing.derive_energy_band_and_vibe(
                        _c_cur_comp,
                        _c_max_comp,
                        _c_vibe_score,
                        _c_comp_state,
                        clear_the_air_required=_c_clear_req,
                    ).get("vibe_tier")
                    or "casual"
                )

            elig = evaluate_drive_eligibility(
                c_rec,
                player_char=lead_char,
                session=session,
                composure_row=comp_row,
                existing_partner_name="",
                is_private_venue_now=is_priv_now,
                desire_room_mode=desire_room_mode,
            )
            _comp_for_resolve = (
                comp_row
                if isinstance(comp_row, dict)
                else ({} if npc_canon in queried_canon_ids else None)
            )
            d_state = resolve_or_seed_npc_drive(
                sid,
                c_rec,
                player_char=lead_char,
                session=session,
                current_day=current_day,
                block_key=block_key,
                composure_row=_comp_for_resolve,
                existing_partner_name="",
                is_private_venue_now=is_priv_now,
                desire_room_mode=desire_room_mode,
                eligibility=elig,
                persist=False,
            )
            app = c_rec.get("appearance") if isinstance(c_rec.get("appearance"), dict) else {}
            op_tier = normalize_openness_tier(app.get("erotic_openness") or app.get("openness") or "moderate")
            dyn_id = normalize_dynamic_id(app.get("intimate_dynamic") or app.get("dynamic") or "reciprocal", default="reciprocal")
            dem_id = normalize_demeanor_id(app.get("intimate_demeanor") or app.get("demeanor") or "tender", default="tender")

            if turn_mode == "player_declined":
                d_state.pop("active_steered_hook", None)
                if isinstance(active_bid, dict) and active_bid.get("bid_type"):
                    decl_kind = str(active_bid["bid_type"]).strip().lower()
                elif first_sub in ("romantic_confession", "confession"):
                    decl_kind = "romantic_confession"
                elif first_sub in ("date_invite", "date"):
                    decl_kind = "date_invite"
                elif first_sub == "decline_relocate":
                    _ab_bt = str((active_bid or {}).get("bid_type") or "").strip().lower()
                    decl_kind = _ab_bt if _ab_bt in ("relocate_discreet", "relocate_private") else "relocate_private"
                elif curr_stage in ("S1", "S2", "S3", "S4", "S5") or str(d_state.get("state") or "").lower() in ("wants_romance", "lustful"):
                    decl_kind = "intimacy_bid"
                else:
                    decl_kind = "social_s0"
                d_state = apply_npc_drive_decline(
                    d_state,
                    decline_kind=decl_kind,
                    current_day=current_day,
                    block_key=block_key,
                )
                if decl_kind in ("romantic_confession", "date_invite") and sid and isinstance(comp_row, dict):
                    dip = get_confession_decline_composure_dip(dem_id)
                    if dip:
                        new_comp = max(10, int(comp_row.get("current_composure", 100) or 100) - dip)
                        db.upsert_npc_social_composure(
                            sid,
                            npc_canon,
                            current_composure=new_comp,
                            turn_updated=target_turn,
                        )
            elif curr_stage == "S6" or "aftercare" in str(phys.get("intimate_contact") or "").lower():
                if elig.get("allow_afterglow"):
                    d_state = dict(d_state)
                    d_state["state"] = "afterglow"
            elif heat_delta > 0:
                d_state = advance_npc_drive_mid_scene(
                    d_state,
                    heat_delta=heat_delta,
                    eligibility=elig,
                    openness_tier=op_tier,
                    dynamic_id=dyn_id,
                    reinitiated_by_player=(turn_mode in ("player_escalated", "bid_accepted", "ask_partner_desire")),
                )

            if bool(first_act.get("_steered_reply")):
                _act_tgt_low = str(first_act.get("target_npc") or "").strip().lower()
                if not _act_tgt_low or _act_tgt_low == nm.strip().lower():
                    d_state.pop("active_steered_hook", None)

            if sid and (
                not isinstance(comp_row, dict)
                or json.dumps(d_state, sort_keys=True, default=str)
                != json.dumps(_existing_drive_dict, sort_keys=True, default=str)
            ):
                _pending_drive_upserts[npc_canon] = dict(d_state)
            _drv_map = session.setdefault("npc_drives", {})
            _drv_map[nm] = dict(d_state)
            if c_rec.get("name") and str(c_rec["name"]).strip() != nm:
                _drv_map[str(c_rec["name"]).strip()] = dict(d_state)

            c_rec["_resolved_demeanor_id"] = dem_id
            c_rec["_resolved_dynamic_id"] = dyn_id
            partner_contacts.append(c_rec)
            nm_low = nm.strip().lower()
            drive_states_by_npc[nm] = d_state
            elig_by_npc[nm] = elig
            drive_states_by_low[nm_low] = d_state
            elig_by_low[nm_low] = elig
            soc_profiles_by_name[nm] = _c_soc_prof
            soc_profiles_by_low[nm_low] = _c_soc_prof
            vibe_tiers_by_name[nm] = _c_vibe_tier
            vibe_tiers_by_low[nm_low] = _c_vibe_tier
            comp_states_by_name[nm] = _c_comp_state
            comp_states_by_low[nm_low] = _c_comp_state
            comp_rows_by_low[nm_low] = comp_row if isinstance(comp_row, dict) else None
            allows_flirt_by_name[nm] = _c_allows_flirt
            allows_flirt_by_low[nm_low] = _c_allows_flirt
            partner_records_by_name[nm] = c_rec
            partner_records_by_low[nm_low] = c_rec
            energy_vals_by_name[nm] = _c_cur_comp
            vibe_scores_by_name[nm] = _c_vibe_score
            if isinstance(d_state.get("active_steered_hook"), dict):
                active_hooks_by_name[nm] = dict(d_state["active_steered_hook"])
            c_rec_low = str(c_rec.get("name") or "").strip().lower()
            if c_rec_low and c_rec_low != nm_low:
                drive_states_by_low[c_rec_low] = d_state
                elig_by_low[c_rec_low] = elig
                soc_profiles_by_low[c_rec_low] = _c_soc_prof
                vibe_tiers_by_low[c_rec_low] = _c_vibe_tier
                allows_flirt_by_low[c_rec_low] = _c_allows_flirt
                if isinstance(d_state.get("active_steered_hook"), dict):
                    active_hooks_by_name[str(c_rec["name"]).strip()] = dict(d_state["active_steered_hook"])

        if turn_mode in ("bid_accepted", "player_declined"):
            flow["active_bid"] = None

        exc_block = phys.get("excitement") if isinstance(phys.get("excitement"), dict) else {}
        exc_actors = exc_block.get("actors") if isinstance(exc_block.get("actors"), dict) else {}
        climax_st = phys.get("climax_state") if isinstance(phys.get("climax_state"), dict) else {}
        player_climaxed = bool(climax_st.get("player_climaxed"))

        spot_contact = select_spotlight_partner(
            partner_contacts,
            last_spotlight_npc=str(flow.get("last_spotlight_npc") or ""),
            drive_states=drive_states_by_npc,
            excitement_actors=exc_actors,
            player_climaxed=player_climaxed,
        )

        if isinstance(spot_contact, dict) and spot_contact.get("name"):
            spot_name = str(spot_contact["name"]).strip()
            spot_low = spot_name.lower()
            spot_canon = db.canon_social_npc_id(str(spot_contact.get("npc_id") or spot_name))
            spot_drive = drive_states_by_low.get(spot_low, drive_states_by_npc.get(spot_name, {}))
            spot_elig = elig_by_low.get(spot_low, elig_by_npc.get(spot_name, {}))
            nearby_priv_node = (
                find_private_relocation_destination(
                    sid,
                    eff_node_id,
                    spot_name,
                    session,
                    contact=spot_contact,
                    initiator="npc",
                    partner_names=candidate_names,
                    party=party,
                    graph_view=getattr(ctx, "spatial_graph", None) if ctx is not None else None,
                )
                if sid
                else None
            )
            spot_vibe_tier = vibe_tiers_by_low.get(spot_low, "casual")
            spot_soc_profile = soc_profiles_by_low.get(spot_low)
            spot_allows_flirt = bool(allows_flirt_by_low.get(spot_low, False))
            spot_mutual_ties: list[dict[str, Any]] = []
            if sid and spot_vibe_tier in ("warm", "clicking"):
                try:
                    from mechanics.social.relationships import relationship_graph as _rg_drv

                    raw_ties = _rg_drv.get_ties(sid, spot_canon, active_only=True) or []
                    for _t_row in raw_ties:
                        if not isinstance(_t_row, dict):
                            continue
                        _ok = str(_t_row.get("other_person_key") or "").strip()
                        if not _ok or _rg_drv.is_player_person_key(_ok):
                            continue
                        if str(_t_row.get("tie_type") or "").strip().lower() in ("friendship", "best_friend", "rival", "rivalry", "affection", "dating"):
                            spot_mutual_ties.append(_t_row)
                            if len(spot_mutual_ties) >= 4:
                                break
                except Exception:
                    spot_mutual_ties = []
            init_res = resolve_npc_initiative(
                session,
                spot_contact,
                player_char=lead_char,
                stage=curr_stage,
                drive_state=spot_drive,
                eligibility=spot_elig,
                player_turn_mode=turn_mode,
                player_escalated=player_escalated,
                is_private_venue_now=is_priv_now,
                is_discreet_venue_now=is_disc_now,
                has_bystanders=has_bystanders,
                nearby_private_node=nearby_priv_node,
                nearby_discreet_node=nearby_disc_node,
                turn_number=target_turn,
                last_s0_bid_turn=int(flow.get("last_s0_bid_turn") or 0),
                desire_room_mode=desire_room_mode,
                vibe_tier=spot_vibe_tier,
                npc_profile=spot_soc_profile,
                is_nsfw=_is_nsfw_drv,
                allows_flirt=spot_allows_flirt,
                effective_privacy=_eff_dlg_priv,
                mutual_ties=spot_mutual_ties,
            )

            mode = str(init_res.get("mode") or "none").strip().lower()
            want = init_res.get("want") if isinstance(init_res.get("want"), dict) else None

            if mode == "direct_escalate":
                tgt_st = normalize_stage_code(init_res.get("stage_target"), default=curr_stage)
                prior_exc_res = (
                    pre_intimate_res.get("excitement_res")
                    if isinstance(pre_intimate_res, dict) and isinstance(pre_intimate_res.get("excitement_res"), dict)
                    else (session.get("_pre_turn_excitement_res") if isinstance(session.get("_pre_turn_excitement_res"), dict) else None)
                )
                esc_exc_res = _apply_pre_turn_direct_escalate_state(
                    sid,
                    phys,
                    lead_char,
                    spot_contact,
                    tgt_st,
                    want,
                    prior_excitement_res=prior_exc_res,
                )
                _actors_touched = True
                session["_pre_turn_excitement_res"] = esc_exc_res
                esc_displaced = esc_exc_res.get("newly_displaced_garments") or {}
                esc_barrier_dir = ""
                if esc_displaced:
                    from mechanics.intimacy.intimate_excitement import format_clothing_barrier_directive
                    esc_barrier_dir = format_clothing_barrier_directive(esc_displaced)
                if isinstance(pre_intimate_res, dict):
                    pre_intimate_res["excitement_res"] = esc_exc_res
                    pre_intimate_res["physical_state"] = phys
                    if esc_barrier_dir:
                        pre_dirs = list(pre_intimate_res.get("directives") or [])
                        if esc_barrier_dir not in pre_dirs:
                            pre_dirs.append(esc_barrier_dir)
                        pre_intimate_res["directives"] = pre_dirs
                else:
                    pre_intimate_res = {
                        "action_classified": {
                            "act_type": esc_exc_res.get("act_type", "foreplay_nongenital"),
                            "player_stimulated": bool(esc_exc_res.get("player_stimulated")),
                            "partner_stimulated": bool(esc_exc_res.get("any_partner_stimulated")),
                            "target_partner": spot_name,
                        },
                        "excitement_res": esc_exc_res,
                        "physical_state": phys,
                        "directives": [esc_barrier_dir] if esc_barrier_dir else [],
                    }
                if esc_barrier_dir and esc_barrier_dir not in directive_note:
                    directive_note = f"{directive_note}\n{esc_barrier_dir}\n" if directive_note else f"\n{esc_barrier_dir}\n"
                curr_stage = tgt_st
                flow["last_spotlight_npc"] = spot_name
                session["_pre_turn_direct_escalate"] = {
                    "npc_name": spot_name,
                    "stage_target": tgt_st,
                    "want": want,
                }
            elif mode == "bid":
                bid_type_res = str(init_res.get("bid_type") or "want").strip().lower()
                flow["active_bid"] = {
                    "npc_name": spot_name,
                    "bid_type": bid_type_res,
                    "stage_target": str(init_res.get("stage_target") or curr_stage),
                    "want_id": str((want or {}).get("want_id") or ""),
                    "want_label": str((want or {}).get("want_label") or ""),
                    "choice_label": str((want or {}).get("choice_label") or ""),
                    "sub_intent": str((want or {}).get("sub_intent") or ""),
                    "want_category": str((want or {}).get("want_category") or ""),
                    "target_node_id": str(init_res.get("target_node_id") or ""),
                    "target_location": str(init_res.get("target_location") or ""),
                    "suite_fee": int(init_res.get("suite_fee") or 0),
                    "partner_treating_love_hotel": bool(init_res.get("partner_treating_love_hotel")),
                    "requires_residence_unlock": bool(init_res.get("requires_residence_unlock")),
                    "fogged_residence_npc": str(init_res.get("fogged_residence_npc") or ""),
                    "created_turn": target_turn,
                    "guaranteed_consent": bool(init_res.get("guaranteed_consent", True)),
                }
                flow["last_spotlight_npc"] = spot_name
                if bid_type_res == "social_s0":
                    flow["last_s0_bid_turn"] = target_turn
                    spot_drive = dict(spot_drive)
                    spot_drive["last_bid_turn"] = target_turn
                    if init_res.get("s0_drive"):
                        spot_drive["s0_drive"] = str(init_res["s0_drive"])
                    new_hook = init_res.get("active_steered_hook")
                    if isinstance(new_hook, dict) and new_hook.get("key") and new_hook.get("label"):
                        spot_drive["active_steered_hook"] = dict(new_hook)
                        rec_hooks = [str(k) for k in (spot_drive.get("recent_steered_hooks") or []) if str(k or "").strip()]
                        rec_tok = f"{new_hook.get('hook_type', '')}:{new_hook.get('key', '')}"
                        if rec_tok not in rec_hooks:
                            rec_hooks.append(rec_tok)
                        spot_drive["recent_steered_hooks"] = rec_hooks[-6:]
                        active_hooks_by_name[spot_name] = dict(new_hook)
                    drive_states_by_npc[spot_name] = spot_drive
                    for _k_ds in list(drive_states_by_npc.keys()):
                        if str(_k_ds).strip().lower() == spot_low:
                            drive_states_by_npc[_k_ds] = spot_drive
                    drive_states_by_low[spot_low] = spot_drive
                    session.setdefault("npc_drives", {})[spot_name] = dict(spot_drive)
                    if sid:
                        _pending_drive_upserts[spot_canon] = dict(spot_drive)

            # Persist AT MOST ONE targeted granular discovery item when a real profile preference is revealed
            if (
                sid
                and lead_char_id
                and isinstance(want, dict)
                and not (
                    mode == "bid"
                    and str(init_res.get("bid_type") or "").strip().lower()
                    in ("date_invite", "romantic_confession")
                )
                and want.get("discovery_fact_category")
                and want.get("discovery_fact_key")
                and want.get("discovery_fact_value")
                and not spot_elig.get("is_child")
                and (turn_mode == "ask_partner_desire" or mode in ("bid", "direct_escalate"))
            ):
                try:
                    db.record_contact_dossier_discoveries(
                        sid,
                        spot_canon,
                        [
                            {
                                "fact_category": str(want["discovery_fact_category"]),
                                "fact_key": str(want["discovery_fact_key"]),
                                "fact_value": str(want["discovery_fact_value"]),
                            }
                        ],
                        character_ids=[lead_char_id],
                        discovered_turn=target_turn,
                        primary_character_id=lead_char_id,
                        discovery_source="partner_want",
                    )
                except Exception as _want_disc_err:
                    log.debug("Partner want discovery skipped cleanly: %s", _want_disc_err)

            z3_dir = format_drive_and_initiative_z3_directive(
                init_res,
                spot_contact,
                stage=curr_stage,
                demeanor_id=str(spot_contact.get("_resolved_demeanor_id") or "tender"),
                dynamic_id=str(spot_contact.get("_resolved_dynamic_id") or "reciprocal"),
                scene_position=str(phys.get("scene_position") or ""),
            )
            if z3_dir:
                session["_pre_turn_drive_directive"] = z3_dir
                if z3_dir not in directive_note:
                    directive_note = f"{directive_note}\n{z3_dir}\n" if directive_note else f"\n{z3_dir}\n"

        _turn_meta_cues = _evaluate_pre_turn_social_meta_cues(
            actions=actions,
            candidate_names=candidate_names,
            soc_profiles_by_low=soc_profiles_by_low,
            comp_rows_by_low=comp_rows_by_low,
            partner_records_by_low=partner_records_by_low,
            vibe_tiers_by_low=vibe_tiers_by_low,
            comp_states_by_low=comp_states_by_low,
            has_bystanders=has_bystanders,
        )
        session["_pre_turn_social_meta"] = {
            "profiles": soc_profiles_by_name,
            "vibe_tiers": vibe_tiers_by_name,
            "composure_states": comp_states_by_name,
            "allows_flirt_by_npc": allows_flirt_by_name,
            "partner_records": partner_records_by_name,
            "active_steered_hooks": active_hooks_by_name,
            "effective_privacy": _eff_dlg_priv,
            "bystander_count": bystander_count,
            "is_nsfw": _is_nsfw_drv,
            "energy_values": energy_vals_by_name,
            "vibe_scores": vibe_scores_by_name,
            "_social_brushoff_npcs": _turn_meta_cues["_social_brushoff_npcs"],
            "topic_stale": _turn_meta_cues["topic_stale"],
            "_group_chime_in_npcs": _turn_meta_cues["_group_chime_in_npcs"],
            "_group_annoyed_npcs": _turn_meta_cues["_group_annoyed_npcs"],
            "_social_departure_directives": [],
        }

        # Expose live visible drive & excitement stage hints on present NPC dicts (never leaking s0_drive/heat)
        drive_states_by_low = {str(k).strip().lower(): v for k, v in drive_states_by_npc.items()}
        elig_by_low = {str(k).strip().lower(): v for k, v in elig_by_npc.items()}
        exc_now_post = phys.get("excitement") if isinstance(phys.get("excitement"), dict) else {}
        eff_stage_post = normalize_stage_code(flow.get("stage"), default=curr_stage)
        eff_stage_key_post = STAGE_KEY_MAP.get(eff_stage_post, "social")
        eff_bar_vis = bool(exc_now_post.get("bar_visible")) or (eff_stage_post in STAGE_CODES[1:])
        eff_exc_active = bool(exc_now_post.get("active")) and (eff_stage_post in ("S3", "S4", "S5"))
        for container in (session.get("current_npcs") or [], pre_turn_stage_npcs or [], getattr(cast_plan, "present_npcs", None) or []):
            for npc_entry in container:
                if not isinstance(npc_entry, dict) or is_desire_room_bystander(npc_entry):
                    continue
                nm_e_low = str(npc_entry.get("name") or "").strip().lower()
                if nm_e_low in drive_states_by_low:
                    el = elig_by_low.get(nm_e_low, {})
                    el_ok = bool(el.get("allow_wants_romance") or el.get("allow_lustful") or el.get("allow_afterglow"))
                    npc_entry["visible_drive_state"] = get_visible_drive_tag(
                        drive_states_by_low[nm_e_low],
                        eligibility_ok=el_ok,
                    )
                    npc_entry["excitement_bar_visible"] = eff_bar_vis
                    npc_entry["excitement_active"] = eff_exc_active
                    npc_entry["excitement_stage"] = eff_stage_post
                    npc_entry["excitement_stage_key"] = eff_stage_key_post

        _phys_scene_meta_after = json.dumps(
            {k: v for k, v in phys.items() if k != "actors"},
            sort_keys=True,
            default=str,
        )
        _phys_dirty = bool(_actors_touched or (_phys_scene_meta_after != _phys_scene_meta_before))
        if sid and (_pending_drive_upserts or _phys_dirty):
            _upserts_snap = {k: dict(v) for k, v in _pending_drive_upserts.items()}
            _sync_flag = bool(_actors_touched)
            _phys_ref = phys
            _t_upd = target_turn
            _sid_cap = sid
            _dirty_phys = _phys_dirty

            def _flush_drive_and_phys_writes() -> None:
                for _p_nid, _p_ds in _upserts_snap.items():
                    db.upsert_npc_drive_state(_sid_cap, _p_nid, _p_ds, turn_updated=_t_upd)
                if _dirty_phys:
                    db.update_session_physical_state(_sid_cap, _phys_ref, sync_tables=_sync_flag)

            if deferred_writes is not None and not _actors_touched:
                deferred_writes.append(_flush_drive_and_phys_writes)
            else:
                _flush_drive_and_phys_writes()

    return directive_note, pre_intimate_res


def _label_mentions_npc(npc_name: str, text_lbl: str, *, peer_names: Any = None) -> bool:
    """Return True when `text_lbl` unmistakably names `npc_name` or a disambiguated token."""
    nm_clean = (npc_name or "").strip()
    lbl_clean = (text_lbl or "").strip()
    if not nm_clean or not lbl_clean:
        return False
    if _matches_name_boundary(nm_clean, lbl_clean):
        return True
    toks = namegen.get_unique_person_tokens(nm_clean, peer_names=peer_names, min_len=2)
    for tok in toks:
        t_low = str(tok or "").strip().lower()
        if not t_low:
            continue
        if " " in t_low:
            if _matches_name_boundary(t_low, lbl_clean):
                return True
        elif t_low in _AMBIGUOUS_FIRST_TOKENS:
            if re.search(r"(?<!\w)" + re.escape(t_low.capitalize()) + r"(?!\w)", lbl_clean):
                return True
        elif _matches_name_boundary(t_low, lbl_clean):
            return True
    return False


def _pick_present_classmates(acad_res: dict[str, Any], session_id: int) -> list[str]:
    """Select 2-3 classmate display names for classroom narration prose."""
    picked: list[str] = []
    seen_low: set[str] = set()

    def _add(raw_name: Any) -> None:
        clean = str(raw_name or "").strip()
        if not clean or len(picked) >= 3:
            return
        low = clean.lower()
        if low in seen_low:
            return
        seen_low.add(low)
        picked.append(clean)

    for row in (acad_res.get("ranks") or ()):
        if isinstance(row, dict) and int(row.get("is_player") or 0) == 0:
            _add(row.get("display_name") or row.get("name"))
            if len(picked) >= 3:
                return picked
    for npc in (acad_res.get("seated_party_npcs") or ()):
        if isinstance(npc, dict):
            _add(npc.get("name") or npc.get("display_name"))
            if len(picked) >= 3:
                return picked
    if session_id and len(picked) < 2:
        try:
            for row in (db.get_school_roster(int(session_id)) or ()):
                if isinstance(row, dict):
                    _add(row.get("name"))
                    if len(picked) >= 3:
                        break
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
    return picked


def _resolve_pre_turn_academic_action(
    session: dict,
    party: list,
    actions: list,
    *,
    session_id_val: Any,
    prev_day: int,
    prev_min: int,
    is_retry: bool,
) -> tuple[dict[str, Any] | None, bool, bool]:
    """Execute `attend_class` / `academic_study` (and guard `take_term_exam`) before stage/clock logic.

    Returns `(academic_scene_result, skip_clock_staging, stage_study_clock)`.
    """
    if not isinstance(session, dict) or not session_id_val:
        return None, False, False
    sid = int(session_id_val)
    target_turn = int(session.get("_target_turn") or (int(session.get("turn_count") or 0) + 1))

    target_act: dict[str, Any] | None = None
    act_kind = ""
    for _act in (actions or ()):
        if not isinstance(_act, dict):
            continue
        _ai = str(_act.get("intent") or "").strip().lower()
        _as = str(_act.get("sub_intent") or "").strip().lower()
        if _ai == "attend_class":
            target_act, act_kind = _act, "class"
            break
        if _as == "academic_study":
            target_act, act_kind = _act, "study"
            break
        if _ai == "take_term_exam":
            target_act, act_kind = _act, "exam"
            break
    if target_act is None:
        return None, False, False

    def _refresh_party_char(target_uid: int) -> None:
        fresh_c = db.get_character(target_uid, session_id=sid)
        if not isinstance(fresh_c, dict):
            return
        for _pi, _pe in enumerate(party or ()):
            if isinstance(_pe, (tuple, list)) and _pe and isinstance(_pe[0], dict) and int(_pe[0].get("user_id") or 0) == target_uid:
                _pe[0].update(fresh_c)
                break
            if isinstance(_pe, dict) and int(_pe.get("user_id") or 0) == target_uid:
                _pe.update(fresh_c)
                break

    existing_res = target_act.get("_academic_resolved")
    if isinstance(existing_res, dict):
        _refreshed_uids: set[int] = set()
        for _act_r in (actions or ()):
            if not isinstance(_act_r, dict):
                continue
            _ar_r = _act_r.get("_academic_resolved")
            if isinstance(_ar_r, dict) and _ar_r.get("ok"):
                _r_uid = int(_act_r.get("user_id") or (_act_r.get("char") or {}).get("user_id") or 0)
                if _r_uid > 0 and _r_uid not in _refreshed_uids:
                    _refreshed_uids.add(_r_uid)
                    _refresh_party_char(_r_uid)
        if existing_res.get("ok") and act_kind == "class":
            existing_res.setdefault("kind", "class")
            if not existing_res.get("present_classmates"):
                existing_res["present_classmates"] = _pick_present_classmates(existing_res, sid)
            session["current_day"] = int(existing_res.get("day") or prev_day)
            _cls_new_min = existing_res.get("new_minute")
            session["current_minute"] = int(_cls_new_min if _cls_new_min is not None else prev_min)
            if existing_res.get("effort") != "excused" and existing_res.get("target_location"):
                session["current_location"] = str(existing_res["target_location"])
                fresh_m = db.get_session_meta(sid) or {}
                if fresh_m.get("current_node_id"):
                    session["current_node_id"] = fresh_m["current_node_id"]
                session["dialogue_partner"] = None
                session["dialogue_partners"] = []
            return existing_res, bool(existing_res.get("_clock_already_jumped", True)), False
        if existing_res.get("ok") and act_kind == "study":
            existing_res.setdefault("kind", "study")
            if existing_res.get("_clock_already_jumped"):
                session["current_day"] = int(existing_res.get("day") or prev_day)
                _st_new_min = existing_res.get("new_minute")
                session["current_minute"] = int(_st_new_min if _st_new_min is not None else prev_min)
                return existing_res, True, False
            return existing_res, False, True
        if existing_res.get("ok") and act_kind == "exam":
            existing_res.setdefault("kind", "exam")
            session["current_day"] = int(existing_res.get("day") or prev_day)
            _ex_new_min = existing_res.get("new_minute")
            session["current_minute"] = int(_ex_new_min if _ex_new_min is not None else prev_min)
            return existing_res, bool(existing_res.get("_clock_already_jumped", True)), False
        return existing_res, False, False

    if is_retry:
        return None, False, False

    lead_char = (
        party[0][0]
        if party and isinstance(party[0], (tuple, list)) and party[0] and isinstance(party[0][0], dict)
        else (party[0] if party and isinstance(party[0], dict) else {})
    )
    uid = int(target_act.get("user_id") or lead_char.get("user_id") or 0)
    if uid <= 0:
        return None, False, False

    from mechanics.academics import attendance as _acad_att_pt
    from mechanics.academics import exams as _acad_ex_pt
    from mechanics.academics import grading as _acad_grad_pt

    if act_kind == "exam":
        approach = str(target_act.get("sub_intent") or "exam_steady").strip().lower() or "exam_steady"
        raw_slot = target_act.get("session_slot")
        slot_val = int(raw_slot) if str(raw_slot or "").isdigit() and int(raw_slot) in (1, 2) else 0
        if slot_val not in (1, 2):
            prompt_info = _acad_att_pt.build_school_class_prompt(session, uid, prev_min, in_combat=False)
            if isinstance(prompt_info, dict) and prompt_info.get("session_slot") in (1, 2):
                slot_val = int(prompt_info["session_slot"])
            else:
                m_day = int(prev_min) % 1440
                slot_val = 1 if m_day <= 600 else 2
        char_obj_ex = db.get_character(uid, session_id=sid) or lead_char or {}
        stats_map_ex = {
            "STR": char_obj_ex.get("str_", char_obj_ex.get("str", 5)),
            "PER": char_obj_ex.get("per_", char_obj_ex.get("per", 5)),
            "END": char_obj_ex.get("end_", char_obj_ex.get("end", 5)),
            "CHA": char_obj_ex.get("cha", 5),
            "INT": char_obj_ex.get("int_", char_obj_ex.get("int", 5)),
            "AGI": char_obj_ex.get("agi", 5),
            "LUK": char_obj_ex.get("luk", 5),
        }
        raw_effects_ex = char_obj_ex.get("status_effects")
        if isinstance(raw_effects_ex, str) and raw_effects_ex.strip():
            try:
                parsed_fx = json.loads(raw_effects_ex)
                effects_ex = parsed_fx if isinstance(parsed_fx, list) else [raw_effects_ex]
            except (TypeError, ValueError, json.JSONDecodeError):
                effects_ex = [raw_effects_ex]
        elif isinstance(raw_effects_ex, list):
            effects_ex = list(raw_effects_ex)
        else:
            effects_ex = []
        res_ex = _acad_ex_pt.resolve_term_exam(
            sid,
            uid,
            slot_val,
            approach,
            target_turn,
            character_stats=stats_map_ex,
            status_effects=effects_ex,
        )
        if isinstance(res_ex, dict) and res_ex.get("ok"):
            res_ex["kind"] = "exam"
            res_ex["exam_slot_resolved"] = True
            res_ex["_pre_jump_day"] = prev_day
            res_ex["_pre_jump_minute"] = prev_min
            session["current_day"] = int(res_ex.get("day") or prev_day)
            session["current_minute"] = int(res_ex.get("new_minute") or prev_min)
            _refresh_party_char(uid)
            if res_ex.get("trigger_epilogue"):
                try:
                    from game_engine.quests.quest_lifecycle import trigger_graduation_or_promotion_epilogue as _trig_ep_pt
                    _ep_res_pt = _trig_ep_pt(sid, turn_number=target_turn)
                    res_ex["epilogue_result"] = _ep_res_pt
                    if isinstance(_ep_res_pt, dict):
                        if "epilogue_ready" in _ep_res_pt:
                            session["epilogue_ready"] = bool(_ep_res_pt["epilogue_ready"])
                        if "permanent_school_break" in _ep_res_pt:
                            session["permanent_school_break"] = bool(_ep_res_pt["permanent_school_break"])
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as _ep_err_pt:
                    log.warning("trigger_graduation_or_promotion_epilogue in pre_turn failed (non-fatal): %s", _ep_err_pt)
            target_act["_academic_resolved"] = res_ex
            return res_ex, True, False
        target_act["_academic_resolved"] = (
            res_ex if isinstance(res_ex, dict) else {"ok": False, "kind": "exam", "reason": "exam_failed", "exam_slot_resolved": False}
        )
        return target_act["_academic_resolved"], False, False

    if act_kind == "class":
        sub_int = str(target_act.get("sub_intent") or "class_regular").strip().lower() or "class_regular"
        raw_slot = target_act.get("session_slot")
        slot_val = int(raw_slot) if str(raw_slot or "").isdigit() and int(raw_slot) in (1, 2) else 0
        if slot_val not in (1, 2):
            prompt_info = _acad_att_pt.build_school_class_prompt(session, uid, prev_min, in_combat=False)
            if isinstance(prompt_info, dict) and prompt_info.get("session_slot") in (1, 2):
                slot_val = int(prompt_info["session_slot"])
            else:
                m_day = int(prev_min) % 1440
                slot_val = 1 if 420 <= m_day <= 510 else (2 if 720 <= m_day <= 810 else 1)
        res_cls = _acad_att_pt.resolve_attend_class(
            sid,
            uid,
            sub_int,
            slot_val,
            target_turn,
        )
        if isinstance(res_cls, dict) and res_cls.get("ok"):
            res_cls["kind"] = "class"
            res_cls["present_classmates"] = _pick_present_classmates(res_cls, sid)
            session["current_day"] = int(res_cls.get("day") or prev_day)
            session["current_minute"] = int(res_cls.get("new_minute") or prev_min)
            if res_cls.get("effort") != "excused" and res_cls.get("target_location"):
                session["current_location"] = str(res_cls["target_location"])
                fresh_m = db.get_session_meta(sid) or {}
                if fresh_m.get("current_node_id"):
                    session["current_node_id"] = fresh_m["current_node_id"]
                session["dialogue_partner"] = None
                session["dialogue_partners"] = []
            _refresh_party_char(uid)
            target_act["_academic_resolved"] = res_cls
            return res_cls, True, False
        target_act["_academic_resolved"] = res_cls if isinstance(res_cls, dict) else {"ok": False, "reason": "attend_failed"}
        return target_act["_academic_resolved"], False, False

    # act_kind == "study"
    char_obj = db.get_character(uid, session_id=sid) or lead_char or {}
    stats_map = {
        "STR": char_obj.get("str_", char_obj.get("str", 5)),
        "PER": char_obj.get("per_", char_obj.get("per", 5)),
        "END": char_obj.get("end_", char_obj.get("end", 5)),
        "CHA": char_obj.get("cha", 5),
        "INT": char_obj.get("int_", char_obj.get("int", 5)),
        "AGI": char_obj.get("agi", 5),
        "LUK": char_obj.get("luk", 5),
    }
    res_st = _acad_grad_pt.resolve_study(
        sid,
        uid,
        f"player:{uid}",
        stats_map,
        str(session.get("current_location") or ""),
        prev_day,
        prev_min,
        target_turn,
    )
    if isinstance(res_st, dict) and res_st.get("ok"):
        res_st["kind"] = "study"
        _refresh_party_char(uid)
        target_act["_academic_resolved"] = res_st
        return res_st, False, True
    target_act["_academic_resolved"] = res_st if isinstance(res_st, dict) else {"ok": False, "reason": "study_failed"}
    return target_act["_academic_resolved"], False, False


async def run_pre_turn_phase(
    session: dict,
    party: list,
    actions: list,
    *,
    is_retry: bool = False,
    ctx: Optional[TurnExecutionContext] = None,
) -> PreTurnState:
    return await adb(
        _run_pre_turn_phase_sync,
        session,
        party,
        actions,
        is_retry=is_retry,
        ctx=ctx,
    )


def _run_pre_turn_phase_sync(
    session: dict,
    party: list,
    actions: list,
    *,
    is_retry: bool = False,
    ctx: Optional[TurnExecutionContext] = None,
) -> PreTurnState:
    session_id_val = session.get("id") if isinstance(session, dict) else None
    with (db.UnitOfWork() if session_id_val else nullcontext()):
        return _run_pre_turn_phase_impl(
            session,
            party,
            actions,
            is_retry=is_retry,
            ctx=ctx,
        )


def _run_pre_turn_phase_impl(
    session: dict,
    party: list,
    actions: list,
    *,
    is_retry: bool = False,
    ctx: Optional[TurnExecutionContext] = None,
) -> PreTurnState:
    from mechanics.combat import is_in_combat
    from mechanics.system.time_engine import calculate_action_time_cost, format_llm_time_context, is_sleep_action
    from mechanics.world.venues.mobility import get_session_dialogue_partners
    session_id_val = session.get('id')
    if ctx is None:
        if session_id_val:
            ctx = TurnExecutionContext.load_snapshot(session_id_val, session, party, actions)
        else:
            ctx = TurnExecutionContext(session_id_val, session, party=party, actions=actions)
    elif session_id_val and "world_bundle" not in ctx._cache:
        ctx.hydrate_snapshot()
    if isinstance(session, dict):
        session["_ctx"] = ctx
    _deferred_last_combat_upd: Optional[tuple[int, int, Any]] = None

    _pre_turn_dialogue_partners_raw = [
        str(p).strip() for p in (get_session_dialogue_partners(session) or []) if str(p or "").strip()
    ]
    pre_turn_enemy_names = {
        _get_enemy_base_name(m.get("name", "")).lower()
        for m in (session.get("nearby_enemies") or [])
        if isinstance(m, dict) and m.get("hp", 1) > 0 and m.get("name")
    }

    _actions_for_display, _accepted_bid_perf_mult, _has_clumsy_accepted_bid = _clone_actions_for_display_and_intimacy(actions)
    actions_text = _build_player_actions_text(_actions_for_display, session=session)
    _relocate_partner_name, _ = _prepare_accepted_relocate_action_meta(session, actions, ctx=ctx)

    # Pre-turn deterministic causal pipeline (D3):
    # Spatial/Dijkstra runs FIRST inside compute_pre_turn_stage, then _stage_clock_after_movement
    # computes the exact clock advancement in memory WITHOUT mutating SQLite before the LLM finishes!
    _pre_turn_sleep_info = None
    _pre_turn_time_info = None
    _staged_time_op = None
    _sleep_autowalk_node_id = ""
    _sleep_autowalk_loc = ""
    _sleep_autowalk_directive = ""
    scen_key = session.get("scenario", "fantasy") if isinstance(session, dict) else "fantasy"

    from mechanics.combat.simulation_room import (
        COMBAT_SIM_INTENT,
        COMBAT_SIM_PROPS,
        COMBAT_SIM_ROOM_ID,
        COMBAT_SIM_ROOM_NAME,
        COMBAT_SIM_SPAWN_SUB_INTENTS,
        enter_combat_sim_room,
        generate_combat_sim_enemies,
        get_combat_sim_snapshot,
        is_session_in_combat_sim,
    )
    _sim_sub_intent = ""
    _sim_travel_blocked = False
    for _sa in (actions or []):
        if isinstance(_sa, dict):
            if str(_sa.get("intent") or "").strip().lower() == COMBAT_SIM_INTENT:
                _sim_sub_intent = str(_sa.get("sub_intent") or "").strip().lower()
            if _sa.get("_combat_sim_travel_blocked"):
                _sim_travel_blocked = True
    _sim_is_enter = _sim_sub_intent == "combat_sim_enter"
    _sim_is_exit = _sim_sub_intent == "combat_sim_exit"
    _sim_is_spawn = _sim_sub_intent in COMBAT_SIM_SPAWN_SUB_INTENTS
    _sim_exit_origin_loc = ""
    if _sim_is_enter and isinstance(session, dict) and session_id_val:
        if not is_session_in_combat_sim(session):
            _sim_turn_no = int(session.get("turn_count") or 0) + 1
            _sim_snap = enter_combat_sim_room(int(session_id_val), turn_number=_sim_turn_no)
            session["_sim_entered_this_turn"] = True
            session["current_node_id"] = COMBAT_SIM_ROOM_ID
            session["current_location"] = COMBAT_SIM_ROOM_NAME
            session["focal_point"] = ""
            session["dialogue_partner"] = None
            session["nearby_enemies"] = []
            session["current_npcs"] = list((_sim_snap or {}).get("origin_party_npcs") or session.get("party_npcs") or [])
            session["merchant"] = {}
            session["in_combat_sim"] = True
            _sim_ex = dict(session.get("extra") or {}) if isinstance(session.get("extra"), dict) else {}
            _sim_ex["in_combat_sim"] = True
            session["extra"] = _sim_ex
            session["current_world_node"] = db.get_world_node(int(session_id_val), COMBAT_SIM_ROOM_ID)
            if ctx is not None:
                ctx.invalidate("spatial_graph")
    elif _sim_is_exit and isinstance(session, dict):
        session["nearby_enemies"] = []
        if session_id_val:
            _sim_exit_snap = get_combat_sim_snapshot(int(session_id_val))
            _sim_exit_origin_loc = str((_sim_exit_snap or {}).get("origin_location") or "")
            _sim_exit_origin_nid = str((_sim_exit_snap or {}).get("origin_node_id") or "")
            if _sim_exit_origin_nid:
                session["_sim_exit_origin_node_id"] = _sim_exit_origin_nid
    _in_combat_sim = bool(isinstance(session, dict) and (is_session_in_combat_sim(session) or _sim_is_enter))

    from mechanics.intimacy.desire_room import (
        DESIRE_ROOM_ALCOVE_NODE_ID,
        DESIRE_ROOM_COUNT_MAP,
        DESIRE_ROOM_DEFAULT_NAME,
        DESIRE_ROOM_ENTRY_ATMOSPHERE,
        DESIRE_ROOM_INTENT,
        DESIRE_ROOM_JP_SPECIES_MAP,
        DESIRE_ROOM_LOUNGE_NODE_ID,
        DESIRE_ROOM_NODE_ID,
        DESIRE_ROOM_PICK_MAP,
        DESIRE_ROOM_SETUP_PHASES,
        DESIRE_ROOM_THEMES,
        activate_desire_room_partners,
        apply_desire_room_phase_jump,
        enter_desire_room,
        get_desire_room_snapshot,
        get_desire_room_state,
        is_desire_room_bystander,
        is_session_in_desire_room,
        resolve_desire_room_display_name,
        save_desire_room_state,
        select_desire_room_theme,
        summon_campaign_contact_into_desire_room,
        sync_lounge_bystanders_in_npcs,
    )
    _des_sub_intent = ""
    _des_chosen_act: dict[str, Any] = {}
    _des_travel_blocked = False
    for _da in (actions or []):
        if isinstance(_da, dict):
            if str(_da.get("intent") or "").strip().lower() == DESIRE_ROOM_INTENT:
                _des_sub_intent = str(_da.get("sub_intent") or "").strip().lower()
                _des_chosen_act = _da
            if _da.get("_desire_room_travel_blocked"):
                _des_travel_blocked = True
    _des_is_enter = _des_sub_intent == "desire_room_enter"
    _des_is_exit = _des_sub_intent == "desire_room_exit"
    _des_theme_pick = DESIRE_ROOM_PICK_MAP.get(_des_sub_intent, "")
    _des_count_pick = DESIRE_ROOM_COUNT_MAP.get(_des_sub_intent, "")
    _des_jp_pick = _des_sub_intent if _des_sub_intent in DESIRE_ROOM_JP_SPECIES_MAP else ""
    _des_jump_kind = (
        "high_heat"
        if _des_sub_intent == "desire_room_jump_high_heat"
        else ("aftercare" if _des_sub_intent == "desire_room_jump_aftercare" else "")
    )
    _des_exit_origin_loc = ""
    _des_spawned_partners: list[dict] = []
    _des_spawn_turn = False
    _des_lead_char = (
        party[0][0]
        if party and isinstance(party[0], (tuple, list)) and party[0] and isinstance(party[0][0], dict)
        else (party[0] if party and isinstance(party[0], dict) else {})
    )
    _des_player_gender = str((_des_lead_char or {}).get("gender") or (_des_lead_char or {}).get("sex") or "male").strip()
    _des_lang = str((session or {}).get("narration_language") or (session or {}).get("language") or "en") if isinstance(session, dict) else "en"
    _des_room_state: dict = (
        get_desire_room_state(int(session_id_val or 0), session=session)
        if isinstance(session, dict) and session_id_val
        else {}
    )
    if _des_is_enter and isinstance(session, dict) and session_id_val:
        if not is_session_in_desire_room(session):
            _des_turn_no = int(session.get("turn_count") or 0) + 1
            enter_desire_room(int(session_id_val), turn_number=_des_turn_no, player_char=_des_lead_char)
            session["_desire_entered_this_turn"] = True
            session["current_node_id"] = DESIRE_ROOM_NODE_ID
            session["current_location"] = DESIRE_ROOM_DEFAULT_NAME
            session["focal_point"] = ""
            session["dialogue_partner"] = None
            session["dialogue_partners"] = []
            session["nearby_enemies"] = []
            session["current_npcs"] = []
            session["party_npcs"] = []
            session["merchant"] = {}
            session["in_desire_room"] = True
            _des_ex = dict(session.get("extra") or {}) if isinstance(session.get("extra"), dict) else {}
            _des_ex["in_desire_room"] = True
            _des_ex["desire_room_entered_turn"] = _des_turn_no
            _des_room_state = get_desire_room_state(int(session_id_val))
            _des_ex["desire_room_state"] = _des_room_state
            session["extra"] = _des_ex
            session["desire_room_state"] = _des_room_state
            session["physical_state"] = db.get_session_physical_state(int(session_id_val)) or session.get("physical_state") or {}
            session["current_world_node"] = db.get_world_node(int(session_id_val), DESIRE_ROOM_NODE_ID)
            if ctx is not None:
                ctx.invalidate("spatial_graph")
    elif _des_theme_pick and isinstance(session, dict) and session_id_val:
        _des_room_state = select_desire_room_theme(
            int(session_id_val),
            _des_theme_pick,
            player_gender=_des_player_gender,
            language=_des_lang,
        )
        _target_des_nid = DESIRE_ROOM_LOUNGE_NODE_ID if _des_theme_pick == "lounge" else DESIRE_ROOM_NODE_ID
        _des_disp = resolve_desire_room_display_name(
            _des_theme_pick,
            player_gender=_des_player_gender,
            language=_des_lang,
            node_id=_target_des_nid,
        )
        session["current_node_id"] = _target_des_nid
        session["current_location"] = _des_disp
        session["focal_point"] = ""
        session["desire_room_state"] = _des_room_state
        _des_ex = dict(session.get("extra") or {}) if isinstance(session.get("extra"), dict) else {}
        _des_ex["desire_room_state"] = _des_room_state
        session["extra"] = _des_ex
        session["physical_state"] = db.get_session_physical_state(int(session_id_val)) or session.get("physical_state") or {}
        session["current_world_node"] = db.get_world_node(int(session_id_val), _target_des_nid)
        if ctx is not None:
            ctx.invalidate("spatial_graph")
    elif _des_sub_intent == "desire_room_summon_contact" and isinstance(session, dict) and session_id_val:
        _des_room_state = get_desire_room_state(int(session_id_val), session=session)
        _des_room_state["phase"] = "choose_contact"
        _des_room_state = save_desire_room_state(int(session_id_val), _des_room_state)
        session["desire_room_state"] = _des_room_state
        _des_ex = dict(session.get("extra") or {}) if isinstance(session.get("extra"), dict) else {}
        _des_ex["desire_room_state"] = _des_room_state
        session["extra"] = _des_ex
    elif _des_sub_intent == "desire_room_back_to_count" and isinstance(session, dict) and session_id_val:
        _des_room_state = get_desire_room_state(int(session_id_val), session=session)
        _des_room_state["phase"] = "choose_count"
        _des_room_state = save_desire_room_state(int(session_id_val), _des_room_state)
        session["desire_room_state"] = _des_room_state
        _des_ex = dict(session.get("extra") or {}) if isinstance(session.get("extra"), dict) else {}
        _des_ex["desire_room_state"] = _des_room_state
        session["extra"] = _des_ex
    elif _des_sub_intent == "desire_room_pick_contact" and isinstance(session, dict) and session_id_val:
        _des_room_state = get_desire_room_state(int(session_id_val), session=session)
        _pick_cid = str(_des_chosen_act.get("contact_npc_id") or _des_chosen_act.get("target_npc") or "").strip()
        if not is_retry or not (_des_room_state.get("partner_names")):
            _des_spawned_partners, _des_room_state = summon_campaign_contact_into_desire_room(
                int(session_id_val),
                _pick_cid,
                player_char=_des_lead_char,
                turn_number=int(session.get("turn_count") or 0) + 1,
                language=_des_lang,
            )
        else:
            _des_spawned_partners = list(session.get("current_npcs") or [])
        _des_spawn_turn = True
        _des_p_names = list(_des_room_state.get("partner_names") or [])
        if _des_spawned_partners:
            session["current_npcs"] = list(_des_spawned_partners)
        session["dialogue_partners"] = list(_des_p_names)
        session["dialogue_partner"] = _des_p_names[0] if _des_p_names else None
        session["physical_state"] = db.get_session_physical_state(int(session_id_val)) or session.get("physical_state") or {}
        session["desire_room_state"] = _des_room_state
        _des_ex = dict(session.get("extra") or {}) if isinstance(session.get("extra"), dict) else {}
        _des_ex["desire_room_state"] = _des_room_state
        session["extra"] = _des_ex
    elif _des_count_pick and isinstance(session, dict) and session_id_val:
        _des_room_state = get_desire_room_state(int(session_id_val), session=session)
        _des_theme_now = str(_des_room_state.get("theme") or "normal").strip().lower()
        if _des_theme_now == "japanese":
            _des_room_state["phase"] = "choose_japanese_species"
            _des_room_state["count_key"] = _des_count_pick
            _des_room_state = save_desire_room_state(int(session_id_val), _des_room_state)
        else:
            if not is_retry or not (_des_room_state.get("partner_names")):
                _des_spawned_partners, _des_room_state = activate_desire_room_partners(
                    int(session_id_val),
                    player_char=_des_lead_char,
                    scenario=scen_key,
                    count_key=_des_count_pick,
                    turn_number=int(session.get("turn_count") or 0) + 1,
                )
            else:
                _des_spawned_partners = list(session.get("current_npcs") or [])
            _des_spawn_turn = True
            _des_p_names = list(_des_room_state.get("partner_names") or [])
            if _des_spawned_partners:
                session["current_npcs"] = list(_des_spawned_partners)
            session["dialogue_partners"] = list(_des_p_names)
            session["dialogue_partner"] = _des_p_names[0] if _des_p_names else None
            session["physical_state"] = db.get_session_physical_state(int(session_id_val)) or session.get("physical_state") or {}
        session["desire_room_state"] = _des_room_state
        _des_ex = dict(session.get("extra") or {}) if isinstance(session.get("extra"), dict) else {}
        _des_ex["desire_room_state"] = _des_room_state
        session["extra"] = _des_ex
    elif _des_jp_pick and isinstance(session, dict) and session_id_val:
        _des_room_state = get_desire_room_state(int(session_id_val), session=session)
        _des_cnt_k = str(_des_room_state.get("count_key") or "1").strip().lower()
        _des_sp_slug = DESIRE_ROOM_JP_SPECIES_MAP[_des_jp_pick][1]
        if not is_retry or not (_des_room_state.get("partner_names")):
            _des_spawned_partners, _des_room_state = activate_desire_room_partners(
                int(session_id_val),
                player_char=_des_lead_char,
                scenario=scen_key,
                count_key=_des_cnt_k,
                species_key=_des_sp_slug,
                turn_number=int(session.get("turn_count") or 0) + 1,
            )
        else:
            _des_spawned_partners = list(session.get("current_npcs") or [])
        _des_spawn_turn = True
        _des_p_names = list(_des_room_state.get("partner_names") or [])
        if _des_spawned_partners:
            session["current_npcs"] = list(_des_spawned_partners)
        session["dialogue_partners"] = list(_des_p_names)
        session["dialogue_partner"] = _des_p_names[0] if _des_p_names else None
        session["physical_state"] = db.get_session_physical_state(int(session_id_val)) or session.get("physical_state") or {}
        session["desire_room_state"] = _des_room_state
        _des_ex = dict(session.get("extra") or {}) if isinstance(session.get("extra"), dict) else {}
        _des_ex["desire_room_state"] = _des_room_state
        session["extra"] = _des_ex
    elif _des_jump_kind and isinstance(session, dict) and session_id_val:
        if not is_retry:
            _jumped_phys = apply_desire_room_phase_jump(
                int(session_id_val),
                _des_jump_kind,
                player_char=_des_lead_char,
                session=session,
            )
            session["physical_state"] = _jumped_phys
            _fresh_s_jump = db.get_session_meta(int(session_id_val))
            if isinstance(_fresh_s_jump, dict):
                session["current_npcs"] = list(_fresh_s_jump.get("current_npcs") or session.get("current_npcs") or [])
            if isinstance(_des_lead_char, dict) and _des_lead_char.get("user_id"):
                _fresh_pc_jump = db.get_character(int(_des_lead_char["user_id"]), session_id=int(session_id_val))
                if isinstance(_fresh_pc_jump, dict) and "status_effects" in _fresh_pc_jump:
                    _des_lead_char["status_effects"] = list(_fresh_pc_jump["status_effects"] or [])
    elif _des_is_exit and isinstance(session, dict):
        session["nearby_enemies"] = []
        if session_id_val:
            _des_exit_snap = get_desire_room_snapshot(int(session_id_val))
            _des_exit_origin_loc = str((_des_exit_snap or {}).get("origin_location") or "")
            _des_exit_origin_nid = str((_des_exit_snap or {}).get("origin_node_id") or "")
            if _des_exit_origin_nid:
                session["_des_exit_origin_node_id"] = _des_exit_origin_nid
    _in_desire_room = bool(isinstance(session, dict) and (is_session_in_desire_room(session) or _des_is_enter))
    _des_phase = str((_des_room_state or {}).get("phase") or "").strip().lower()

    prev_day = int(session.get("current_day", 1) or 1) if isinstance(session, dict) else 1
    prev_min = int(480 if session.get("current_minute") is None else session.get("current_minute")) if isinstance(session, dict) else 480
    _orig_loc_before_stage = str(session.get("current_location") or "") if isinstance(session, dict) else ""
    _orig_nid_before_stage = str(session.get("current_node_id") or "").strip() if isinstance(session, dict) else ""
    _pre_turn_weather_travel_cue = ""
    _academic_scene_result: dict[str, Any] | None = None
    _acad_skip_clock = False
    _acad_stage_study_clock = False
    party_uids: list = []
    if not is_retry:
        if session_id_val:
            try:
                prev_day, prev_min, _ = db.get_session_time(session_id_val)
            except Exception:
                prev_day = int(session.get("current_day", 1) or 1)
                prev_min = int(480 if session.get("current_minute") is None else session.get("current_minute"))
        else:
            prev_day = int(session.get("current_day", 1) or 1)
            prev_min = int(480 if session.get("current_minute") is None else session.get("current_minute"))

        session["_prev_turn_day"] = prev_day
        session["_prev_turn_minute"] = prev_min
        ctx.clock.prev_turn_day = prev_day
        ctx.clock.prev_turn_minute = prev_min

        party_uids = []
        for char in (party or []):
            if isinstance(char, dict) and "user_id" in char:
                party_uids.append(char["user_id"])
            elif isinstance(char, (tuple, list)) and char and isinstance(char[0], dict) and "user_id" in char[0]:
                party_uids.append(char[0]["user_id"])

        if not _in_combat_sim and not _in_desire_room:
            _academic_scene_result, _acad_skip_clock, _acad_stage_study_clock = _resolve_pre_turn_academic_action(
                session,
                party,
                actions,
                session_id_val=session_id_val,
                prev_day=prev_day,
                prev_min=prev_min,
                is_retry=is_retry,
            )
            if _acad_skip_clock and isinstance(_academic_scene_result, dict):
                _acad_old_day = int(
                    _academic_scene_result["_pre_jump_day"]
                    if _academic_scene_result.get("_pre_jump_day") is not None
                    else prev_day
                )
                _acad_old_min = int(
                    _academic_scene_result["_pre_jump_minute"]
                    if _academic_scene_result.get("_pre_jump_minute") is not None
                    else prev_min
                )
                _acad_new_day = int(
                    _academic_scene_result.get("day")
                    or prev_day
                )
                _raw_acad_new_min = _academic_scene_result.get("new_minute")
                _acad_new_min = int(_raw_acad_new_min if _raw_acad_new_min is not None else prev_min)
                _pre_turn_time_info = {
                    "session_id": session_id_val,
                    "old_day": _acad_old_day,
                    "new_day": _acad_new_day,
                    "old_minute": _acad_old_min,
                    "new_minute": _acad_new_min,
                    "days_elapsed": max(0, _acad_new_day - _acad_old_day),
                    "minutes_elapsed": max(0, (_acad_new_day - _acad_old_day) * 1440 + _acad_new_min - _acad_old_min),
                    "day_rolled_over": _acad_new_day > _acad_old_day,
                    "fatigue_applied": [],
                }
                _staged_time_op = None
                session["_staged_time_op"] = None
                ctx.clock.staged_time_op = None
            elif _acad_stage_study_clock and isinstance(_academic_scene_result, dict):
                _study_old_day = int(
                    _academic_scene_result["_pre_jump_day"]
                    if _academic_scene_result.get("_pre_jump_day") is not None
                    else prev_day
                )
                _study_old_min = int(
                    _academic_scene_result["_pre_jump_minute"]
                    if _academic_scene_result.get("_pre_jump_minute") is not None
                    else prev_min
                )
                _study_mins = int(_academic_scene_result.get("minutes_spent") or 60)
                _staged_time_op = {"op": "advance", "delta_minutes": _study_mins, "party_uids": party_uids}
                _study_new_day = _study_old_day + ((_study_old_min + _study_mins) // 1440)
                _study_new_min = (_study_old_min + _study_mins) % 1440
                _pre_turn_time_info = {
                    "session_id": session_id_val,
                    "old_day": _study_old_day,
                    "new_day": _study_new_day,
                    "old_minute": _study_old_min,
                    "new_minute": _study_new_min,
                    "days_elapsed": _study_new_day - _study_old_day,
                    "minutes_elapsed": _study_mins,
                    "day_rolled_over": _study_new_day > _study_old_day,
                    "fatigue_applied": [],
                }
                session["current_day"] = _study_new_day
                session["current_minute"] = _study_new_min
                session["_staged_time_op"] = _staged_time_op
                ctx.clock.staged_time_op = _staged_time_op

        def _stage_clock_after_movement(
            is_movement: bool = False,
            effective_location: str = "",
            effective_node_id: str | None = None,
            travel_minutes: int | None = None,
            blocked_invalid_exit: bool = False,
        ) -> None:
            nonlocal _pre_turn_sleep_info, _pre_turn_time_info, _staged_time_op, _pre_turn_weather_travel_cue
            nonlocal _sleep_autowalk_node_id, _sleep_autowalk_loc, _sleep_autowalk_directive
            from mechanics.system.time_engine import (
                get_location_sleep_context,
                is_nap_action,
                format_clock,
                get_day_of_week,
            )
            from mechanics.world.presence.world_schedule import get_scenario_wake_minute

            first_act = actions[0] if actions else {}
            first_lbl = str(first_act.get("label") or "") if isinstance(first_act, dict) else str(first_act)
            explicit_skip = min(
                1440,
                max(0, max([int((a.get("skip_minutes") or 0) if isinstance(a, dict) else 0) for a in (actions or [])] or [0])),
            )
            sleep_mode = ""
            for a_sm in (actions or []):
                if isinstance(a_sm, dict) and a_sm.get("sleep_mode"):
                    sleep_mode = str(a_sm["sleep_mode"]).lower()
                    break

            curr_loc_str = effective_location or session.get("current_location", "")
            _first_act_dict_sl = actions[0] if (actions and isinstance(actions[0], dict)) else {}
            _first_act_int_sl = str(
                (_first_act_dict_sl.get("resolved_intent") or {}).get("intent")
                if isinstance(_first_act_dict_sl.get("resolved_intent"), dict)
                else (_first_act_dict_sl.get("intent") or "")
            ).strip().lower()
            _is_combat_sl = bool(game_engine.get_active_enemies(session)) if isinstance(session, dict) else False
            _block_auto_sleep_nap = bool(
                _in_desire_room
                or _is_combat_sl
                or (
                    sleep_mode not in ("sleep", "nap")
                    and _first_act_int_sl in ("intimate_act", "affection_touch", "dialogue_init", "romantic_confession")
                )
            )
            if _block_auto_sleep_nap:
                is_sleep = False
                is_nap, nap_dur = False, 0
            else:
                is_nap, nap_dur = is_nap_action(first_lbl)
                if sleep_mode == "nap" and explicit_skip > 0:
                    is_nap, nap_dur = True, explicit_skip
                is_sleep = (
                    any(is_sleep_action(a.get("label", "") if isinstance(a, dict) else str(a)) for a in (actions or []))
                    or sleep_mode == "sleep"
                    or (not is_nap and sleep_mode != "nap" and _first_act_int_sl == "rest_sleep")
                )

            # Full sleep from a living room / salon / tea hall / kitchen inside either a
            # materialized unit (including open wilderness cabins and owned units) OR an
            # owned static multi-room home (`loc_player_house`, Tier 2-3 estates, Spirit
            # Court Villas) auto-walks to the property's bedroom node before resolving
            # sleep_ctx for full bed rest, provided sleeping there is permitted (`can_sleep`).
            # Actual session/stage_info mutation is deferred until before plan_pre_turn() so
            # session state and stage_info stay synchronized during cast planning.
            sleep_ctx = None
            if session_id_val and not _block_auto_sleep_nap and is_sleep and not is_nap and sleep_mode != "nap":
                cur_nid_sl = str(effective_node_id or session.get("current_node_id") or "").strip()
                if cur_nid_sl:
                    from mechanics.world.locations.pathfinding import format_node_hierarchy
                    from mechanics.world.locations.realty_catalog import (
                        STARTER_QUARTERS_MAP,
                        find_realty_by_node_id,
                    )
                    from mechanics.world.locations.residences import get_player_owned_or_starter_property_for_node
                    from mechanics.world.locations.room_tree import (
                        CONTAINER_SPACE_ROLES,
                        get_descendants_in_memory,
                        get_node_space_role,
                        get_owning_facility_in_memory,
                        get_owning_unit_in_memory,
                    )
                    _gv_sl = getattr(ctx, "graph_view", None)
                    if _gv_sl is not None and getattr(_gv_sl, "nodes_by_id", None) and cur_nid_sl in _gv_sl.nodes_by_id:
                        _nmap_sl = _gv_sl.nodes_by_id
                    else:
                        _rows_sl = db.get_session_world_nodes(session_id_val) or []
                        _nmap_sl = {str(r["node_id"]): dict(r) for r in _rows_sl if r.get("node_id")}
                    _cur_node_sl = _nmap_sl.get(cur_nid_sl)
                    _cur_name_low = str((_cur_node_sl or {}).get("name") or "").lower()
                    _living_or_kitchen_kws = (
                        "living room", "living area", "living lounge", "sitting room",
                        "sitting hall", "hearth room", "hearth & sitting", "hearth",
                        "salon", "tea hall", "tea room", "tea parlor", "parlor",
                        "lounge", "sunroom", "kitchenette", "kitchen", "galley", "pantry",
                    )
                    _living_or_kitchen_slugs = (
                        "living_room", "kitchenette", "kitchen", "hearth_room",
                        "tea_room", "tea_parlor", "sitting_hall", "hearth_hall",
                        "parlor", "salon", "lounge", "sunroom", "galley",
                    )
                    _bed_nid_sl = ""
                    _can_autowalk_sl = False
                    _cur_slug_low = ""
                    _owning_unit_sl = get_owning_unit_in_memory(cur_nid_sl, _nmap_sl)
                    if _owning_unit_sl:
                        _unit_id_sl = str(_owning_unit_sl.get("node_id") or "")
                        _cur_slug_low = (
                            cur_nid_sl[len(_unit_id_sl) + 2:].lower()
                            if cur_nid_sl.startswith(f"{_unit_id_sl}__")
                            else ""
                        )
                        _default_bed_sl = f"{_unit_id_sl}__bedroom"
                        if _default_bed_sl in _nmap_sl:
                            _bed_nid_sl = _default_bed_sl
                        else:
                            _unit_desc_sl = [
                                d for d in get_descendants_in_memory(_unit_id_sl, _nmap_sl)
                                if str(d.get("node_type") or "").upper() == "ROOM"
                                and get_node_space_role(d) not in CONTAINER_SPACE_ROLES
                                and get_node_space_role(d) != "alcove"
                            ]
                            _bed_candidates_sl: list[tuple[int, str]] = []
                            for _d_sl in _unit_desc_sl:
                                _d_id_sl = str(_d_sl.get("node_id") or "")
                                _d_slug_sl = (
                                    _d_id_sl[len(_unit_id_sl) + 2:].lower()
                                    if _d_id_sl.startswith(f"{_unit_id_sl}__")
                                    else _d_id_sl.lower()
                                )
                                _d_nm_sl = str(_d_sl.get("name") or "").lower()
                                if (
                                    _d_slug_sl in ("bedroom", "bunk_bedroom", "master_bedroom", "sleeping_room")
                                    or "bedroom" in _d_nm_sl
                                    or "sleeping chamber" in _d_nm_sl
                                ):
                                    _priv_rank_sl = 0 if str(_d_sl.get("privacy_level") or "").lower() == "private" else 1
                                    _bed_candidates_sl.append((_priv_rank_sl, _d_id_sl))
                            if _bed_candidates_sl:
                                _bed_candidates_sl.sort()
                                _bed_nid_sl = _bed_candidates_sl[0][1]
                        if _bed_nid_sl and cur_nid_sl != _bed_nid_sl:
                            _owned_prop_sl = get_player_owned_or_starter_property_for_node(
                                session_id_val, node_id=_unit_id_sl, session=session
                            )
                            _unit_tier_sl = str(_owning_unit_sl.get("access_tier") or "").strip().lower()
                            _can_autowalk_sl = bool(
                                _owned_prop_sl
                                or _unit_tier_sl == "open"
                                or _unit_id_sl.lower() in ("sub_love_hotel_mirrored", "sub_love_hotel_jacuzzi")
                            )
                    else:
                        _fac_sl = get_owning_facility_in_memory(cur_nid_sl, _nmap_sl)
                        _fac_id_sl = str((_fac_sl or {}).get("node_id") or "").strip()
                        _owned_prop_sl = get_player_owned_or_starter_property_for_node(
                            session_id_val, node_id=cur_nid_sl, session=session
                        )
                        if not _owned_prop_sl and _fac_id_sl:
                            _owned_prop_sl = get_player_owned_or_starter_property_for_node(
                                session_id_val, node_id=_fac_id_sl, session=session
                            )
                        if _owned_prop_sl:
                            _cat_sl = _owned_prop_sl.get("catalog_entry") if isinstance(_owned_prop_sl.get("catalog_entry"), dict) else {}
                            _bed_nid_sl = str(
                                _owned_prop_sl.get("bedroom_node_id")
                                or _cat_sl.get("bedroom_node_id")
                                or ""
                            ).strip()
                            if not _bed_nid_sl and _fac_id_sl:
                                _realty_sl = find_realty_by_node_id(_fac_id_sl, session_or_id=session)
                                if _realty_sl and _realty_sl.get("bedroom_node_id"):
                                    _bed_nid_sl = str(_realty_sl["bedroom_node_id"]).strip()
                            if not _bed_nid_sl and _fac_id_sl:
                                for _st_spec_sl in STARTER_QUARTERS_MAP.values():
                                    if _st_spec_sl.get("facility_node_id") == _fac_id_sl and _st_spec_sl.get("bedroom_node_id"):
                                        _bed_nid_sl = str(_st_spec_sl["bedroom_node_id"]).strip()
                                        break
                            if not _bed_nid_sl and _fac_id_sl == "loc_player_house":
                                _bed_nid_sl = "sub_player_bedroom"
                            _can_autowalk_sl = bool(_bed_nid_sl and _bed_nid_sl in _nmap_sl)

                    _cur_id_low_sl = cur_nid_sl.lower()
                    _is_living_or_kitchen = (
                        _cur_slug_low in _living_or_kitchen_slugs
                        or any(_cur_id_low_sl.endswith(f"_{_s_sl}") for _s_sl in _living_or_kitchen_slugs)
                        or any(kw in _cur_name_low for kw in _living_or_kitchen_kws)
                    )
                    if (
                        _can_autowalk_sl
                        and _bed_nid_sl
                        and cur_nid_sl != _bed_nid_sl
                        and _bed_nid_sl in _nmap_sl
                        and get_node_space_role(_cur_node_sl) != "alcove"
                        and _is_living_or_kitchen
                    ):
                        _bed_loc_sl = format_node_hierarchy(session_id_val, _bed_nid_sl)
                        _bed_sleep_ctx = get_location_sleep_context(
                            _bed_loc_sl,
                            props=session.get("physical_state", {}).get("props") if isinstance(session.get("physical_state"), dict) else None,
                            scenario=scen_key,
                            session_id=session_id_val,
                            node_id=_bed_nid_sl,
                        )
                        if _bed_sleep_ctx.get("can_sleep", False):
                            _old_rm_sl = str((_cur_node_sl or {}).get("name") or "the living area")
                            _bed_rm_sl = str((_nmap_sl[_bed_nid_sl]).get("name") or "the bedroom")
                            sleep_ctx = _bed_sleep_ctx
                            effective_node_id = _bed_nid_sl
                            curr_loc_str = _bed_loc_sl
                            _sleep_autowalk_node_id = _bed_nid_sl
                            _sleep_autowalk_loc = _bed_loc_sl
                            _sleep_autowalk_directive = (
                                f"[STAGE DIRECTION]: Retiring from {_old_rm_sl} to sleep in {_bed_rm_sl}."
                            )

            if sleep_ctx is None:
                sleep_ctx = get_location_sleep_context(
                    curr_loc_str,
                    props=session.get("physical_state", {}).get("props") if isinstance(session.get("physical_state"), dict) else None,
                    scenario=scen_key,
                    session_id=session_id_val,
                    node_id=effective_node_id or session.get("current_node_id"),
                )

            def _scale_realm_minutes(minutes: int, scale: float) -> int:
                if minutes <= 0 or scale <= 0.0:
                    return 0
                if scale == 1.0:
                    return int(minutes)
                return max(1, int(round(float(minutes) * float(scale))))

            realm_time_scale = 1.0
            if session_id_val:
                try:
                    from mechanics.world.locations.realms import (
                        get_node_realm_id_in_memory,
                        get_node_realm_in_memory,
                        get_realm_rules,
                    )
                    rows_clk = db.get_session_world_nodes(session_id_val) or []
                    nmap_clk = {str(r["node_id"]): dict(r) for r in rows_clk if r.get("node_id")}
                    curr_nid_clk = str(effective_node_id or session.get("current_node_id") or "").strip()
                    prev_nid_clk = str(session.get("previous_node_id") or "").strip()
                    scale_nid_clk = curr_nid_clk
                    if is_movement and prev_nid_clk and curr_nid_clk and prev_nid_clk != curr_nid_clk:
                        prev_rid_clk = get_node_realm_id_in_memory(prev_nid_clk, nmap_clk)
                        curr_rid_clk = get_node_realm_id_in_memory(curr_nid_clk, nmap_clk)
                        if prev_rid_clk and curr_rid_clk and prev_rid_clk != curr_rid_clk:
                            scale_nid_clk = prev_nid_clk
                    r_node_clk = get_node_realm_in_memory(scale_nid_clk, nmap_clk) if scale_nid_clk else None
                    if r_node_clk:
                        ts_val = get_realm_rules(r_node_clk).get("time_scale", 1.0)
                        realm_time_scale = max(0.0, float(ts_val if ts_val is not None else 1.0))
                except (NameError, UnboundLocalError, ImportError, TypeError):
                    raise
                except Exception:
                    realm_time_scale = 1.0

            if realm_time_scale <= 0.0:
                if session_id_val and is_sleep and sleep_ctx.get("can_sleep", False):
                    rec_ratio = float(sleep_ctx.get("recovery_ratio", 1.0))
                    surf_lbl = sleep_ctx.get("surface_label", "Bed")
                    _staged_time_op = {
                        "op": "sleep",
                        "scen_key": scen_key,
                        "recovery_ratio": rec_ratio,
                        "surface_label": surf_lbl,
                        "party_uids": party_uids,
                        "freeze_clock": True,
                    }
                    _pre_turn_sleep_info = {
                        "session_id": session_id_val,
                        "new_day": prev_day,
                        "new_minute": prev_min,
                        "clock_display": format_clock(prev_min),
                        "day_name": get_day_of_week(prev_day),
                        "fatigue_cleared": [],
                        "hp_restored": True,
                        "mp_restored": True,
                        "recovery_ratio": rec_ratio,
                        "surface_label": surf_lbl,
                    }
                elif session_id_val and is_nap and sleep_ctx.get("can_sleep", False):
                    rec_ratio = float(sleep_ctx.get("recovery_ratio", 1.0))
                    surf_lbl = sleep_ctx.get("surface_label", "Bed")
                    _staged_time_op = {
                        "op": "nap",
                        "nap_minutes": nap_dur,
                        "clock_minutes": 0,
                        "recovery_ratio": rec_ratio,
                        "surface_label": surf_lbl,
                        "party_uids": party_uids,
                        "freeze_clock": True,
                    }
                    _pre_turn_sleep_info = {
                        "session_id": session_id_val,
                        "new_day": prev_day,
                        "new_minute": prev_min,
                        "clock_display": format_clock(prev_min),
                        "day_name": get_day_of_week(prev_day),
                        "nap_minutes": nap_dur,
                        "recovery_ratio": rec_ratio,
                        "surface_label": surf_lbl,
                    }
                else:
                    # Temporal isolation: freeze current_day / current_minute so outside deadlines never tick
                    _staged_time_op = {"op": "advance", "delta_minutes": 0, "party_uids": party_uids}
                    _pre_turn_time_info = {
                        "session_id": session_id_val,
                        "old_day": prev_day,
                        "new_day": prev_day,
                        "old_minute": prev_min,
                        "new_minute": prev_min,
                        "days_elapsed": 0,
                        "minutes_elapsed": 0,
                        "day_rolled_over": False,
                        "fatigue_applied": [],
                    }
                session["current_day"] = prev_day
                session["current_minute"] = prev_min
                session["_staged_time_op"] = _staged_time_op
                ctx.clock.staged_time_op = _staged_time_op
                return

            if not session_id_val:
                if is_sleep:
                    session["current_day"] = prev_day + 1
                    session["current_minute"] = 420
                else:
                    time_delta = 0 if blocked_invalid_exit else (
                        max(0, int(travel_minutes))
                        if (is_movement and travel_minutes is not None)
                        else calculate_action_time_cost(
                            first_act,
                            scen_key=scen_key,
                            old_loc=session.get("current_location", ""),
                            new_loc=curr_loc_str,
                            is_dialogue=False,
                            is_combat=False,
                            session_id=0,
                        )
                    )
                    session["current_day"] = prev_day + ((prev_min + time_delta) // 1440)
                    session["current_minute"] = (prev_min + time_delta) % 1440
                return

            if is_sleep:
                wake_m = int(get_scenario_wake_minute(scen_key))
                if sleep_ctx.get("can_sleep", False):
                    rec_ratio = float(sleep_ctx.get("recovery_ratio", 1.0))
                    if realm_time_scale != 1.0:
                        raw_sl_min = (wake_m - prev_min) if wake_m > prev_min else (1440 - prev_min + wake_m)
                        scaled_sl_min = _scale_realm_minutes(raw_sl_min, realm_time_scale)
                        new_day = prev_day + ((prev_min + scaled_sl_min) // 1440)
                        new_min = (prev_min + scaled_sl_min) % 1440
                    else:
                        scaled_sl_min = None
                        new_day = prev_day + 1 if prev_min >= wake_m else prev_day
                        new_min = wake_m
                    surf_lbl = sleep_ctx.get("surface_label", "Bed")
                    _staged_time_op = {
                        "op": "sleep",
                        "scen_key": scen_key,
                        "recovery_ratio": rec_ratio,
                        "surface_label": surf_lbl,
                        "party_uids": party_uids,
                    }
                    if scaled_sl_min is not None:
                        _staged_time_op["override_clock_minutes"] = scaled_sl_min
                    _pre_turn_sleep_info = {
                        "session_id": session_id_val,
                        "new_day": new_day,
                        "new_minute": new_min,
                        "clock_display": format_clock(new_min),
                        "day_name": get_day_of_week(new_day),
                        "fatigue_cleared": [],
                        "hp_restored": True,
                        "mp_restored": True,
                        "recovery_ratio": rec_ratio,
                        "surface_label": surf_lbl,
                    }
                    session["current_day"] = new_day
                    session["current_minute"] = new_min
                else:
                    wait_minutes = (wake_m - prev_min) if wake_m > prev_min else (1440 - prev_min + wake_m)
                    wait_minutes = _scale_realm_minutes(wait_minutes, realm_time_scale)
                    new_day = prev_day + ((prev_min + wait_minutes) // 1440)
                    new_min = (prev_min + wait_minutes) % 1440
                    _staged_time_op = {"op": "advance", "delta_minutes": wait_minutes, "party_uids": party_uids}
                    _pre_turn_time_info = {
                        "session_id": session_id_val,
                        "old_day": prev_day,
                        "new_day": new_day,
                        "old_minute": prev_min,
                        "new_minute": new_min,
                        "days_elapsed": new_day - prev_day,
                        "minutes_elapsed": wait_minutes,
                        "day_rolled_over": new_day > prev_day,
                        "fatigue_applied": [],
                    }
                    session["current_day"] = new_day
                    session["current_minute"] = new_min
            elif is_nap:
                clock_nap_dur = _scale_realm_minutes(nap_dur, realm_time_scale)
                new_day = prev_day + ((prev_min + clock_nap_dur) // 1440)
                new_min = (prev_min + clock_nap_dur) % 1440
                if sleep_ctx.get("can_sleep", False):
                    rec_ratio = float(sleep_ctx.get("recovery_ratio", 1.0))
                    surf_lbl = sleep_ctx.get("surface_label", "Bed")
                    _staged_time_op = {
                        "op": "nap",
                        "nap_minutes": nap_dur,
                        "clock_minutes": clock_nap_dur,
                        "recovery_ratio": rec_ratio,
                        "surface_label": surf_lbl,
                        "party_uids": party_uids,
                    }
                    _pre_turn_sleep_info = {
                        "session_id": session_id_val,
                        "new_day": new_day,
                        "new_minute": new_min,
                        "clock_display": format_clock(new_min),
                        "day_name": get_day_of_week(new_day),
                        "nap_minutes": nap_dur,
                        "clock_minutes": clock_nap_dur,
                        "recovery_ratio": rec_ratio,
                        "surface_label": surf_lbl,
                    }
                else:
                    _staged_time_op = {"op": "advance", "delta_minutes": clock_nap_dur, "party_uids": party_uids}
                    _pre_turn_time_info = {
                        "session_id": session_id_val,
                        "old_day": prev_day,
                        "new_day": new_day,
                        "old_minute": prev_min,
                        "new_minute": new_min,
                        "days_elapsed": new_day - prev_day,
                        "minutes_elapsed": clock_nap_dur,
                        "day_rolled_over": new_day > prev_day,
                        "fatigue_applied": [],
                    }
                session["current_day"] = new_day
                session["current_minute"] = new_min
            elif explicit_skip > 0 or sleep_mode == "wait":
                raw_skip_m = min(1440, explicit_skip) if explicit_skip > 0 else 60
                skip_m = _scale_realm_minutes(raw_skip_m, realm_time_scale)
                new_day = prev_day + ((prev_min + skip_m) // 1440)
                new_min = (prev_min + skip_m) % 1440
                _staged_time_op = {"op": "advance", "delta_minutes": skip_m, "party_uids": party_uids}
                _pre_turn_time_info = {
                    "session_id": session_id_val,
                    "old_day": prev_day,
                    "new_day": new_day,
                    "old_minute": prev_min,
                    "new_minute": new_min,
                    "days_elapsed": new_day - prev_day,
                    "minutes_elapsed": skip_m,
                    "day_rolled_over": new_day > prev_day,
                    "fatigue_applied": [],
                }
                session["current_day"] = new_day
                session["current_minute"] = new_min
            else:
                is_dialogue_active = bool(get_session_dialogue_partners(session))
                is_combat_active = bool(is_in_combat(session))
                old_loc_val = _orig_loc_before_stage or session.get("current_location", "")
                _rows_trv: list = []
                _dest_node_clk = None
                _orig_node_clk = None
                _dest_nid_trv = str(effective_node_id or session.get("current_node_id") or "").strip()
                _orig_nid_trv = str(session.get("previous_node_id") or _orig_nid_before_stage or "").strip()
                if session_id_val:
                    try:
                        _rows_trv = db.get_session_world_nodes(session_id_val) or []
                        _nmap_trv = {str(r["node_id"]): dict(r) for r in _rows_trv if r.get("node_id")}
                        _dest_node_clk = _nmap_trv.get(_dest_nid_trv)
                        _orig_node_clk = _nmap_trv.get(_orig_nid_trv)
                    except Exception:
                        _rows_trv = []
                        _dest_node_clk = None
                        _orig_node_clk = None

                from mechanics.system.seasonal_context import (
                    build_session_travel_weather_context,
                    evaluate_travel_weather_delay_from_context,
                )

                _wt_delay = 0
                _pre_turn_weather_travel_cue = ""
                if blocked_invalid_exit:
                    time_delta = 0
                elif is_movement and travel_minutes is not None:
                    base_trv = max(0, int(travel_minutes))
                    time_delta = base_trv
                    if base_trv > 0 and session_id_val and realm_time_scale > 0.0:
                        try:
                            _tw_ctx = build_session_travel_weather_context(
                                int(session_id_val),
                                session,
                                party=party,
                                nodes=_rows_trv,
                                current_node=_orig_node_clk or _dest_node_clk,
                                current_day=prev_day,
                                current_minute=prev_min,
                            )
                            _wt_res = evaluate_travel_weather_delay_from_context(
                                _tw_ctx,
                                old_loc=str(old_loc_val),
                                new_loc=str(curr_loc_str),
                                origin_node_id=_orig_nid_trv,
                                dest_node_id=_dest_nid_trv,
                            )
                            _wt_delay = int(_wt_res.get("delay_minutes") or 0)
                            time_delta = base_trv + _wt_delay
                            if _wt_delay > 0:
                                _pre_turn_weather_travel_cue = str(_wt_res.get("llm_travel_cue") or "")
                        except (NameError, UnboundLocalError, ImportError):
                            raise
                        except Exception:
                            _wt_delay = 0
                else:
                    _tw_ctx = None
                    _act_lbl_low = str((first_act or {}).get("label") or "").lower()
                    _has_loc_diff = bool(old_loc_val and curr_loc_str and old_loc_val != curr_loc_str)
                    _travel_verbs_fb = (
                        "travel to", "travel toward", "head to", "head toward",
                        "walk to", "journey to", "depart toward", "go to", "move to", "commute to",
                    )
                    _inter_zone_kw_fb = (
                        "district", "downtown", "suburb", "city", "zone",
                        "station", "valley", "mountains", "forest",
                    )
                    _combat_kw_fb = ("attack", "strike", "cast ", "shoot", "defend", "brace", "dodge")
                    _is_label_only_inter_zone = (
                        not _has_loc_diff
                        and not is_combat_active
                        and not any(kw in _act_lbl_low for kw in _combat_kw_fb)
                        and any(tv in _act_lbl_low for tv in _travel_verbs_fb)
                        and any(kw in _act_lbl_low for kw in _inter_zone_kw_fb)
                    )
                    if session_id_val and realm_time_scale > 0.0 and (_has_loc_diff or _is_label_only_inter_zone):
                        try:
                            _tw_ctx = build_session_travel_weather_context(
                                int(session_id_val),
                                session,
                                party=party,
                                nodes=_rows_trv,
                                current_node=_orig_node_clk or _dest_node_clk,
                                current_day=prev_day,
                                current_minute=prev_min,
                            )
                        except (NameError, UnboundLocalError, ImportError):
                            raise
                        except Exception:
                            _tw_ctx = None
                    time_delta = calculate_action_time_cost(
                        first_act,
                        scen_key=scen_key,
                        old_loc=old_loc_val,
                        new_loc=curr_loc_str,
                        is_dialogue=is_dialogue_active,
                        is_combat=is_combat_active,
                        session_id=session_id_val,
                        session=session,
                        travel_weather_ctx=_tw_ctx,
                        origin_node_id=_orig_nid_trv,
                        dest_node_id=_dest_nid_trv,
                    )
                    if time_delta > 0 and _tw_ctx is not None:
                        try:
                            if _has_loc_diff:
                                _wt_res = evaluate_travel_weather_delay_from_context(
                                    _tw_ctx,
                                    old_loc=str(old_loc_val),
                                    new_loc=str(curr_loc_str),
                                    origin_node_id=_orig_nid_trv,
                                    dest_node_id=_dest_nid_trv,
                                )
                            else:
                                _wt_res = evaluate_travel_weather_delay_from_context(
                                    _tw_ctx,
                                    is_inter_zone=True,
                                    is_same_building=False,
                                    is_origin_enclosed=False,
                                    is_dest_enclosed=False,
                                    origin_is_transit_hub=False,
                                    dest_is_transit_hub=False,
                                )
                            _wt_delay = int(_wt_res.get("delay_minutes") or 0)
                            if _wt_delay > 0:
                                _pre_turn_weather_travel_cue = str(_wt_res.get("llm_travel_cue") or "")
                        except (NameError, UnboundLocalError, ImportError):
                            raise
                        except Exception:
                            _wt_delay = 0
                if realm_time_scale != 1.0:
                    time_delta = _scale_realm_minutes(time_delta, realm_time_scale)
                new_day = prev_day + ((prev_min + time_delta) // 1440)
                new_min = (prev_min + time_delta) % 1440
                _dest_indoor_travel = is_scene_sheltered_or_indoor(
                    session,
                    current_node=_dest_node_clk,
                    location=str(curr_loc_str or old_loc_val or ""),
                )
                _old_indoor_travel = (
                    is_scene_sheltered_or_indoor(
                        session,
                        current_node=_orig_node_clk,
                        location=str(old_loc_val),
                    )
                    if (old_loc_val or _orig_node_clk)
                    else _dest_indoor_travel
                )
                _crossed_buildings = False
                if is_movement and _old_indoor_travel and _dest_indoor_travel and time_delta >= 15:
                    def _facility_key(loc_text: str, node_row: Optional[dict[str, Any]]) -> str:
                        segs = [s.strip().lower() for s in re.split(r"➔|->|\|", str(loc_text or "")) if s.strip()]
                        if len(segs) >= 2:
                            return "|".join(segs[:2])
                        if isinstance(node_row, dict):
                            return str(node_row.get("parent_id") or node_row.get("node_id") or "").strip().lower()
                        return segs[0] if segs else ""

                    _old_fac = _facility_key(str(old_loc_val), _orig_node_clk)
                    _dest_fac = _facility_key(str(curr_loc_str), _dest_node_clk)
                    if _old_fac and _dest_fac and _old_fac != _dest_fac:
                        _crossed_buildings = True
                _is_outdoor_travel = bool(
                    is_movement and ((not _dest_indoor_travel) or (not _old_indoor_travel) or _crossed_buildings)
                )
                _staged_time_op = {
                    "op": "advance",
                    "delta_minutes": time_delta,
                    "party_uids": party_uids,
                    "is_outdoor_travel": _is_outdoor_travel,
                }
                _pre_turn_time_info = {
                    "session_id": session_id_val,
                    "old_day": prev_day,
                    "new_day": new_day,
                    "old_minute": prev_min,
                    "new_minute": new_min,
                    "days_elapsed": new_day - prev_day,
                    "minutes_elapsed": time_delta,
                    "weather_delay_minutes": _wt_delay,
                    "day_rolled_over": new_day > prev_day,
                    "fatigue_applied": [],
                }
                session["current_day"] = new_day
                session["current_minute"] = new_min

            if _staged_time_op is not None:
                session["_staged_time_op"] = _staged_time_op
                ctx.clock.staged_time_op = _staged_time_op
        if _acad_skip_clock or _acad_stage_study_clock:
            _stage_clock_after_movement = None
    else:
        _stage_clock_after_movement = None

    from game_engine.npcs import compute_pre_turn_stage
    from game_engine.npcs.cast_planner import (
        plan_pre_turn,
        render_stage_plan,
        sync_npc_stage_roles_with_partners,
    )

    def _run_pre_turn_stage_and_cast_bundle() -> tuple[dict, Any]:
        nonlocal _pre_turn_sleep_info, _staged_time_op, _pre_turn_time_info
        _st = compute_pre_turn_stage(
            session,
            actions,
            party=party,
            ctx=ctx,
            persist_db=False,
            stage_clock_cb=_stage_clock_after_movement,
        )
        if (_st.get("pending_folklore_ops") or {}).get("treaty_violation_village") and not is_retry:
            exp_new_day = prev_day + ((prev_min + 30) // 1440)
            exp_new_min = (prev_min + 30) % 1440
            session["current_day"] = exp_new_day
            session["current_minute"] = exp_new_min
            if session_id_val:
                _pre_turn_sleep_info = None
                _staged_time_op = {"op": "advance", "delta_minutes": 30, "party_uids": party_uids}
                _pre_turn_time_info = {
                    "session_id": session_id_val,
                    "old_day": prev_day,
                    "new_day": exp_new_day,
                    "old_minute": prev_min,
                    "new_minute": exp_new_min,
                    "days_elapsed": exp_new_day - prev_day,
                    "minutes_elapsed": 30,
                    "day_rolled_over": exp_new_day > prev_day,
                    "fatigue_applied": [],
                }
                session["_staged_time_op"] = _staged_time_op
                ctx.clock.staged_time_op = _staged_time_op
        if _sleep_autowalk_node_id:
            _st["effective_node_id"] = _sleep_autowalk_node_id
            _st["effective_location"] = _sleep_autowalk_loc
            _st["is_movement"] = True
            session["current_node_id"] = _sleep_autowalk_node_id
            session["current_location"] = _sleep_autowalk_loc
            if _sleep_autowalk_directive and _sleep_autowalk_directive not in (_st.get("stage_directives") or []):
                _st.setdefault("stage_directives", []).append(_sleep_autowalk_directive)
        _cp = plan_pre_turn(
            session,
            party,
            actions,
            stage_info=_st,
            is_combat=bool(is_in_combat(session)),
            new_loc=_st["effective_location"],
            persist_db=False,
        )
        return _st, _cp

    stage_info, cast_plan = _run_pre_turn_stage_and_cast_bundle()
    if (
        isinstance(_academic_scene_result, dict)
        and _academic_scene_result.get("ok")
        and _academic_scene_result.get("kind") == "class"
        and _academic_scene_result.get("effort") != "excused"
        and _academic_scene_result.get("target_location")
    ):
        stage_info["effective_location"] = str(_academic_scene_result["target_location"])
        stage_info["is_movement"] = True
        if cast_plan is not None:
            cast_plan.dialogue_partners = []
    _des_theme_disp = str((_des_room_state or {}).get("theme") or "").strip().lower()
    if _relocate_partner_name and not _in_combat_sim and (not _in_desire_room or (_des_theme_disp == "lounge" and _des_phase == "active")):
        _reloc_low = _relocate_partner_name.lower()
        if not any(str(p or "").strip().lower() == _reloc_low for p in (stage_info.get("new_partners") or [])):
            stage_info.setdefault("new_partners", []).append(_relocate_partner_name)
        if cast_plan is not None and not any(str(p or "").strip().lower() == _reloc_low for p in (cast_plan.dialogue_partners or [])):
            cast_plan.dialogue_partners.append(_relocate_partner_name)
        _cur_dps_rel = list(session.get("dialogue_partners") or [])
        if not any(str(p or "").strip().lower() == _reloc_low for p in _cur_dps_rel):
            _cur_dps_rel.append(_relocate_partner_name)
            session["dialogue_partners"] = _cur_dps_rel
        if not session.get("dialogue_partner"):
            session["dialogue_partner"] = _relocate_partner_name
        _st_npcs_rel = stage_info.get("stage_npcs")
        if isinstance(_st_npcs_rel, list) and not any(
            str((n.get("name") if isinstance(n, dict) else n) or "").strip().lower() == _reloc_low
            for n in _st_npcs_rel
        ):
            _rel_rec = (
                db.get_contact(int(session_id_val), _reloc_low.replace(" ", "_"))
                if session_id_val
                else None
            ) or {"name": _relocate_partner_name, "npc_id": _reloc_low.replace(" ", "_")}
            _st_npcs_rel.append(_rel_rec)
            session["current_npcs"] = list(_st_npcs_rel)
    if _in_combat_sim and not _sim_is_exit:
        stage_info["is_movement"] = False
        stage_info["effective_location"] = COMBAT_SIM_ROOM_NAME
        stage_info["movement_dest_str"] = ""
        session["current_node_id"] = COMBAT_SIM_ROOM_ID
        session["current_location"] = COMBAT_SIM_ROOM_NAME
        session["current_day"] = prev_day
        session["current_minute"] = prev_min
        _staged_time_op = None
        _pre_turn_sleep_info = None
        _pre_turn_time_info = None
        session["_staged_time_op"] = None
        ctx.clock.staged_time_op = None
    elif _in_desire_room and not _des_is_exit:
        _des_theme_disp = str((_des_room_state or {}).get("theme") or "").strip().lower()
        _st_des_nid = str(stage_info.get("effective_node_id") or "").strip()
        _cur_des_nid = str(session.get("current_node_id") or "").strip()
        if _des_theme_disp == "lounge":
            if _st_des_nid in (DESIRE_ROOM_LOUNGE_NODE_ID, DESIRE_ROOM_ALCOVE_NODE_ID) and not _des_travel_blocked:
                _eff_des_nid = _st_des_nid
            elif _cur_des_nid in (DESIRE_ROOM_LOUNGE_NODE_ID, DESIRE_ROOM_ALCOVE_NODE_ID):
                _eff_des_nid = _cur_des_nid
            else:
                _eff_des_nid = DESIRE_ROOM_LOUNGE_NODE_ID
        else:
            _eff_des_nid = DESIRE_ROOM_NODE_ID

        _is_intra_lounge_move = bool(
            _des_theme_disp == "lounge"
            and not _des_travel_blocked
            and _eff_des_nid in (DESIRE_ROOM_LOUNGE_NODE_ID, DESIRE_ROOM_ALCOVE_NODE_ID)
            and bool(stage_info.get("is_movement"))
        )
        _des_disp_loc = (
            resolve_desire_room_display_name(
                _des_theme_disp,
                player_gender=str((_des_room_state or {}).get("player_gender") or _des_player_gender or "male"),
                language=_des_lang,
                node_id=_eff_des_nid,
            )
            if _des_theme_disp
            else DESIRE_ROOM_DEFAULT_NAME
        )
        if not _is_intra_lounge_move:
            stage_info["is_movement"] = False
            stage_info["movement_dest_str"] = ""
        stage_info["effective_location"] = _des_disp_loc
        stage_info["effective_node_id"] = _eff_des_nid
        session["current_node_id"] = _eff_des_nid
        session["current_location"] = _des_disp_loc
        if _des_theme_disp == "lounge" and isinstance(_des_room_state, dict):
            _next_venue = "alcove" if _eff_des_nid == DESIRE_ROOM_ALCOVE_NODE_ID else "lounge"
            if _des_room_state.get("active_venue") != _next_venue:
                _des_room_state["active_venue"] = _next_venue
                if session_id_val:
                    _des_room_state = save_desire_room_state(int(session_id_val), _des_room_state)
                session["desire_room_state"] = _des_room_state
                _des_ex_v = dict(session.get("extra") or {}) if isinstance(session.get("extra"), dict) else {}
                _des_ex_v["desire_room_state"] = _des_room_state
                session["extra"] = _des_ex_v
                _lounge_spec = DESIRE_ROOM_THEMES["lounge"]
                _next_props = _lounge_spec["alcove_props"] if _eff_des_nid == DESIRE_ROOM_ALCOVE_NODE_ID else _lounge_spec["props"]
                _phys_v = session.get("physical_state") if isinstance(session.get("physical_state"), dict) else {}
                _phys_v["props"] = {str(p): "intact" for p in _next_props}
                session["physical_state"] = _phys_v
        if _des_phase in DESIRE_ROOM_SETUP_PHASES:
            cast_plan.dialogue_partners = []
            stage_info["new_partners"] = []
        elif _des_phase == "active":
            _des_keep_names = [
                str(n).strip()
                for n in ((_des_room_state or {}).get("partner_names") or [])
                if str(n).strip()
            ]
            if _des_keep_names:
                _des_by_low: dict[str, Any] = {}
                for _sn_d in list(session.get("current_npcs") or []) + list(stage_info.get("stage_npcs") or []):
                    if isinstance(_sn_d, dict) and is_desire_room_bystander(_sn_d):
                        continue
                    _snm_d = game_engine._get_npc_name(_sn_d).strip().lower()
                    if _snm_d and _snm_d not in _des_by_low:
                        _des_by_low[_snm_d] = _sn_d
                _missing_des_names = [nm for nm in _des_keep_names if nm.strip().lower() not in _des_by_low]
                if _missing_des_names and session_id_val:
                    try:
                        _des_contacts = db.get_contacts(int(session_id_val)) or []
                    except Exception:
                        _des_contacts = []
                    for _dc in _des_contacts:
                        if isinstance(_dc, dict):
                            _dnm = str(_dc.get("name") or "").strip().lower()
                            if _dnm and _dnm not in _des_by_low:
                                _des_by_low[_dnm] = _dc
                cast_plan.dialogue_partners = list(_des_keep_names)
                stage_info["new_partners"] = list(_des_keep_names)
                session["dialogue_partners"] = list(_des_keep_names)
                session["dialogue_partner"] = _des_keep_names[0]
                _cleaned_stage_npcs = [
                    sn for sn in (stage_info.get("stage_npcs") or [])
                    if not (isinstance(sn, dict) and is_desire_room_bystander(sn))
                ]
                _curr_stage_low = {
                    game_engine._get_npc_name(sn).strip().lower()
                    for sn in _cleaned_stage_npcs
                    if game_engine._get_npc_name(sn)
                }
                for _des_keep_nm in _des_keep_names:
                    _dk_low = _des_keep_nm.strip().lower()
                    if _dk_low not in _curr_stage_low:
                        _healed_rec = _des_by_low.get(_dk_low) or {
                            "name": _des_keep_nm,
                            "npc_id": f"desire_{_dk_low.replace(' ', '_')}",
                            "role": "Desire Room Partner",
                            "disposition": "friendly",
                            "is_desire_room_partner": True,
                        }
                        _cleaned_stage_npcs.append(_healed_rec)
                        _curr_stage_low.add(_dk_low)
                if _des_theme_disp == "lounge":
                    _cleaned_stage_npcs = sync_lounge_bystanders_in_npcs(
                        _cleaned_stage_npcs,
                        current_node_id=_eff_des_nid,
                        bystanders_enabled=bool((_des_room_state or {}).get("bystanders_enabled", True)),
                        language=_des_lang,
                    )
                stage_info["stage_npcs"] = _cleaned_stage_npcs
                if _missing_des_names or not session.get("current_npcs") or _des_theme_disp == "lounge":
                    session["current_npcs"] = list(_cleaned_stage_npcs)
    elif _in_desire_room and _des_is_exit:
        cast_plan.dialogue_partners = []
        stage_info["new_partners"] = []
    new_partners = stage_info["new_partners"]
    has_exited_convo = stage_info["has_exited_convo"]
    effective_location = stage_info["effective_location"]
    pre_turn_stage_npcs = stage_info["stage_npcs"]
    movement_dest_str = stage_info["movement_dest_str"]
    new_partners = cast_plan.dialogue_partners
    stage_info["new_partners"] = list(new_partners)
    _comp_low_pre = {
        game_engine._get_npc_name(c).strip().lower()
        for c in (list(session.get("party_npcs") or []) + list(session.get("temporary_companions") or []))
        if game_engine._get_npc_name(c)
    }
    sync_npc_stage_roles_with_partners(pre_turn_stage_npcs, new_partners, party_companion_lowers=_comp_low_pre)
    sync_npc_stage_roles_with_partners(cast_plan.present_npcs, new_partners, party_companion_lowers=_comp_low_pre)
    _stage_st_sync = session.get("scene_stage_state") if isinstance(session, dict) else None
    if isinstance(_stage_st_sync, dict) and new_partners:
        for _np_sync in new_partners:
            _np_low_sync = str(_np_sync or "").strip().lower()
            _st_entry_sync = _stage_st_sync.get(_np_low_sync) if _np_low_sync else None
            if isinstance(_st_entry_sync, dict) and isinstance(_st_entry_sync.get("micro_blocking"), dict):
                _mb_sync = _st_entry_sync["micro_blocking"]
                if _mb_sync.get("proximity") == "across_room":
                    _mb_sync["proximity"] = "conversational_distance"
                if _mb_sync.get("prop_focus") == "absorbed":
                    _mb_sync["prop_focus"] = "paused_attentive"
    if cast_plan.has_exited_convo:
        has_exited_convo = True

    if not _in_desire_room and not _in_combat_sim:
        try:
            from mechanics.social.conversation.activity_tags import sync_scene_npc_activities

            sync_scene_npc_activities(
                pre_turn_stage_npcs,
                session=session,
                dialogue_partners=new_partners,
                location=effective_location,
                node_id=str(stage_info.get("effective_node_id") or session.get("current_node_id") or ""),
                scenario=scen_key,
            )
            if cast_plan is not None and isinstance(cast_plan.present_npcs, list):
                sync_scene_npc_activities(
                    cast_plan.present_npcs,
                    session=session,
                    dialogue_partners=new_partners,
                    location=effective_location,
                    node_id=str(stage_info.get("effective_node_id") or session.get("current_node_id") or ""),
                    scenario=scen_key,
                )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as _act_sync_err:
            log.debug("Pre-turn activity sync skipped (non-fatal): %s", _act_sync_err)

    from mechanics.characters.physical_state import (
        build_physical_prompt_block,
        is_erotic_intimate_contact as _core_is_erotic,
        detect_intimate_disengagement as _core_is_disengage,
    )
    from mechanics.intimacy.intimate_excitement import classify_intimate_act as _core_classify_act

    _pre_phys = (
        (session.get("physical_state") if isinstance(session.get("physical_state"), dict) and session.get("physical_state") else None)
        or (db.get_session_physical_state(session.get("id")) if session.get("id") else None)
        or {}
    )
    _pre_ic_str = str(_pre_phys.get("intimate_contact", "") if isinstance(_pre_phys, dict) else "")
    _cand_core_partners = list(new_partners or [])
    for _existing_dp in get_session_dialogue_partners(session):
        if _existing_dp and _existing_dp not in _cand_core_partners:
            _cand_core_partners.append(_existing_dp)
    if not _cand_core_partners:
        _cand_core_partners = ["Partner"]

    _EROTIC_SUB_INTENTS_CORE = {
        "intercourse", "oral_give", "oral_receive", "oral_mutual",
        "manual_give", "manual_receive", "manual_mutual",
        "anal_give", "anal_receive", "anal_mutual",
    }
    _is_nsfw_pre = bool(is_nsfw_scenario(session.get("scenario")))
    _pre_flow_dict = _pre_phys.get("intimacy_flow") if isinstance(_pre_phys, dict) and isinstance(_pre_phys.get("intimacy_flow"), dict) else {}
    _pre_flow_stage = str(_pre_flow_dict.get("stage") or "S0").strip().upper()
    _initiating_erotic_act = False
    _is_warmup_rom_act = False
    _has_redress_or_aftercare_act = False
    if _is_nsfw_pre:
        for _pa in (actions or []):
            if not isinstance(_pa, dict):
                continue
            _pchk = _pa.get("check")
            _ptier = getattr(_pchk, "tier", None) or (_pchk.get("tier") if isinstance(_pchk, dict) else None)
            _pa_ok = bool(_pa.get("_accept_active_bid") or _pa.get("accept_active_bid")) or not (_pa.get("success") is False or _ptier in ("fail", "crit_fail"))
            _pa_ri = _pa.get("resolved_intent") if isinstance(_pa.get("resolved_intent"), dict) else {}
            _pa_sub = str(_pa_ri.get("sub_intent") or _pa.get("sub_intent") or "").lower().strip()
            _pa_int = str(_pa_ri.get("intent") or _pa.get("intent") or "").lower().strip()
            if _pa_sub in ("aftercare", "redress"):
                _has_redress_or_aftercare_act = True
            if not _pa_ok:
                continue
            if _pa_sub in _EROTIC_SUB_INTENTS_CORE or (_pa_int == "intimate_act" and _pa_sub not in ("kiss", "foreplay", "aftercare", "redress", "")):
                _initiating_erotic_act = True
                break
            if _pa_sub in _WARMUP_ROM_SUB_INTENTS or _pa_int in ("affection_touch", "intimate_act"):
                _is_warmup_rom_act = True
            if not _pa_sub and not _pa_int:
                _pa_lbl = str(_pa.get("label") or "")
                if _pa_lbl:
                    for _cp_cand in _cand_core_partners:
                        if _core_classify_act(_pa_lbl, intimate_contact_str=_pre_ic_str, partner_name=_cp_cand).get("act_type", "none") not in ("none", "foreplay_nongenital"):
                            _initiating_erotic_act = True
                            break
                if _initiating_erotic_act:
                    break

    _has_decline_only_act = any(
        isinstance(_pa, dict)
        and str((_pa.get("resolved_intent") or {}).get("sub_intent") or _pa.get("sub_intent") or "").strip().lower()
        in ("decline_bid", "decline_relocate", "keep_friendly")
        for _pa in (actions or [])
    )
    _in_intimate_for_core = bool(
        _is_nsfw_pre
        and not _core_is_disengage(actions)
        and not (_in_desire_room and (_des_is_exit or _des_phase in DESIRE_ROOM_SETUP_PHASES))
        and (_core_is_erotic(_pre_ic_str) or _initiating_erotic_act or _des_jump_kind == "high_heat")
    )
    _should_run_pre_intimacy = bool(
        _is_nsfw_pre
        and not _has_decline_only_act
        and not (_in_desire_room and (_des_is_exit or _des_phase in DESIRE_ROOM_SETUP_PHASES))
        and (
            _in_intimate_for_core
            or _core_is_erotic(_pre_ic_str)
            or _has_redress_or_aftercare_act
            or bool(_des_jump_kind)
            or _pre_flow_stage in ("S1", "S2", "S3", "S4", "S5")
            or _is_warmup_rom_act
        )
    )
    _in_aftercare_for_core = bool(
        _is_nsfw_pre
        and (not _core_is_disengage(actions))
        and not (_in_desire_room and (_des_is_exit or _des_phase in DESIRE_ROOM_SETUP_PHASES))
        and ("aftercare" in _pre_ic_str.lower() or _has_redress_or_aftercare_act or _des_jump_kind == "aftercare")
    )

    simultaneity_note = ""
    if len(actions) > 1:
        simultaneity_note = (
            "\nThese actions happened AT THE SAME TIME, not in sequence. Decide "
            "whether they synergize (e.g. a flanking attack plus a distraction "
            "compound for a better result), conflict/waste each other (e.g. one "
            "blocks the other's approach), or are simply independent -- and let "
            "that shape how the actions play out across `@@OUTCOME` and `@@NEXT`.\n"
        )

    if isinstance(session, dict):
        session["_pre_turn_tension_register"] = ""
    active_quests_str = ""
    if not _in_intimate_for_core and not _in_aftercare_for_core and not _in_desire_room:
        story_quest_context, side_bounties_context = _build_quest_and_bounty_directives(session, ctx, include_fow=False)
        if story_quest_context.strip():
            active_quests_str += f"### PRIMARY STORY QUEST\n{story_quest_context}\n\n"
        if side_bounties_context.strip():
            active_quests_str += f"### SECONDARY SIDE BOUNTIES\n{side_bounties_context}\n\n"
        if active_quests_str:
            active_quests_str += "[QUEST PRESENCE NOTE: Characters mentioned in the above quests or bounties are NOT necessarily in the current room. Do NOT include them in the scene or dialogue unless they are explicitly listed in `NPCs currently present` or actively introduced.]\n\n"

    from mechanics.combat import precompute_combat_turn
    _pre_turn_incursion_notice = ""
    _pre_turn_incursion_directive = ""
    _skip_precompute_for_incursion = False
    _pre_turn_site_items_by_uid: dict[int, list[str]] = {}
    if scenario_data.is_anomalous_incursions_scenario(session.get("scenario", "")) and actions and session.get("id") and not _in_desire_room:
        first_inc_act = actions[0] if isinstance(actions[0], dict) else {}
        inc_lbl_low = str(first_inc_act.get("label") or "").strip().lower()
        inc_action_key = str(first_inc_act.get("incursion_action") or "").strip().lower()
        is_inc_tagged = bool(
            first_inc_act.get("incursion_id")
            or first_inc_act.get("intent") == "anomalous_incursion_action"
            or "(optional)" in inc_lbl_low
        )
        has_subdue_enemy_now = any(
            isinstance(e, dict)
            and (e.get("requires_non_lethal_subdue") or e.get("is_anomalous_manifestation"))
            and e.get("hp", 0) > 0
            for e in (session.get("nearby_enemies") or [])
        )
        if not inc_action_key:
            inc_action_key = _infer_incursion_action_from_label(
                inc_lbl_low,
                is_inc_tagged=is_inc_tagged,
                has_subdue_enemy_now=has_subdue_enemy_now,
                first_inc_act=first_inc_act,
            )
            if not inc_action_key and session.get("dialogue_partner"):
                _cand_freeform = str(
                    first_inc_act.get("raw_text")
                    or ("" if first_inc_act.get("_server_stamped") else (first_inc_act.get("text") or first_inc_act.get("label") or ""))
                ).strip()
                if _cand_freeform:
                    try:
                        from mechanics.world.events.anomalous import _resolve_active_non_hostile_anomaly_context
                        from mechanics.world.folklore.folklore_mechanics import has_active_dialogue_trap, evaluate_dialogue_trap_response
                        _dp_ctx = _resolve_active_non_hostile_anomaly_context(
                            int(session["id"]),
                            session=session,
                            entity_name=str(session.get("dialogue_partner") or ""),
                        )
                        if _dp_ctx and has_active_dialogue_trap(_dp_ctx.get("blueprint")):
                            if evaluate_dialogue_trap_response(_dp_ctx.get("blueprint"), player_text=_cand_freeform).get("matched"):
                                inc_action_key = "question_trap_freeform"
                    except Exception:
                        pass
        site_action_key = str(first_inc_act.get("site_action") or "").strip().lower()
        if first_inc_act.get("intent") == "anomalous_site_action" and site_action_key in ("puzzle_step", "harvest", "overdraw"):
            try:
                from mechanics.world.anomalies.sites import (
                    resolve_anomalous_site_puzzle_step,
                    resolve_site_harvest_action,
                )
                party_uids_s = [uid for uid in party_uids if uid]
                lead_s_uid = party_uids_s[0] if party_uids_s else session.get("host_user_id")
                site_id_s = str(first_inc_act.get("site_id") or session.get("current_node_id") or "").strip()
                turn_num_s = len(session.get("history") or []) + 1
                scen_s = str(session.get("scenario") or "anomalous_incursions")
                chk_s = first_inc_act.get("check") or first_inc_act.get("check_result")
                if site_action_key == "puzzle_step":
                    site_res = resolve_anomalous_site_puzzle_step(
                        int(session["id"]),
                        int(lead_s_uid or 1),
                        site_id_s,
                        step_index=first_inc_act.get("step_index"),
                        stat_used=str(first_inc_act.get("stat") or ""),
                        pre_rolled_check=chk_s,
                        use_ward=bool(first_inc_act.get("use_ward")),
                        ward_item_name=str(first_inc_act.get("ward_item_name") or ""),
                        session=session,
                        party=party,
                        scen_key=scen_s,
                        turn_number=turn_num_s,
                    )
                else:
                    site_res = resolve_site_harvest_action(
                        int(session["id"]),
                        int(lead_s_uid or 1),
                        site_id_s,
                        mode=site_action_key,
                        pre_rolled_check=chk_s,
                        scen_key=scen_s,
                        turn_number=turn_num_s,
                    )
                fresh_site_sess = db.get_session(int(session["id"])) or {}
                session["nearby_enemies"] = fresh_site_sess.get("nearby_enemies", [])
                if lead_s_uid:
                    fresh_lead_char = db.get_character(int(lead_s_uid))
                    if isinstance(fresh_lead_char, dict) and party and isinstance(party[0], (tuple, list)) and isinstance(party[0][0], dict):
                        party[0][0].update(fresh_lead_char)
                if site_res.get("items_gained_names") and lead_s_uid:
                    _pre_turn_site_items_by_uid.setdefault(int(lead_s_uid), []).extend(
                        str(x) for x in site_res["items_gained_names"] if x
                    )
                if site_res.get("composure_shift") and isinstance(session.get("physical_state"), dict):
                    _p_actors_s = session["physical_state"].get("actors")
                    if isinstance(_p_actors_s, dict) and isinstance(_p_actors_s.get("player"), dict):
                        _p_actors_s["player"]["composure"] = site_res["composure_shift"]
                if site_res.get("directive"):
                    _pre_turn_incursion_directive = str(site_res["directive"])
                if site_res.get("message"):
                    _pre_turn_incursion_notice = str(site_res["message"])
                if site_res.get("combat_started") or site_res.get("resolved") or site_res.get("pacified"):
                    _skip_precompute_for_incursion = True
            except Exception as _site_err:
                log.warning("Failed pre-turn anomalous site action: %s", _site_err)
        elif inc_action_key:
            try:
                from mechanics.world.events.anomalous import (
                    resolve_non_hostile_incursion_action,
                    resolve_anomalous_combat_containment,
                    resolve_anomaly_dialogue_inquiry,
                )
                party_uids_inc = [uid for uid in party_uids if uid]
                lead_inc_uid = party_uids_inc[0] if party_uids_inc else session.get("host_user_id")
                _freeform_inc_txt = str(
                    first_inc_act.get("raw_text")
                    or ("" if first_inc_act.get("_server_stamped") else (first_inc_act.get("text") or first_inc_act.get("label") or ""))
                ).strip()
                if inc_action_key.startswith(("anomaly_inquiry", "anomaly_pattern", "question_trap")) or inc_action_key in ("converse", "study_pattern"):
                    inc_res = resolve_anomaly_dialogue_inquiry(
                        session_id=int(session["id"]),
                        entity_name=str(first_inc_act.get("target_npc") or session.get("dialogue_partner") or ""),
                        quest_id=str(first_inc_act.get("quest_id") or ""),
                        sub_obj_id=first_inc_act.get("sub_obj_id"),
                        incursion_id=str(first_inc_act.get("incursion_id") or ""),
                        breach_id=str(first_inc_act.get("breach_id") or first_inc_act.get("incursion_id") or ""),
                        inquiry_type=inc_action_key,
                        player_text=_freeform_inc_txt,
                        user_id=lead_inc_uid,
                        session=session,
                    )
                elif (
                    inc_action_key in ("subdue", "combat_persuade", "sever_tether", "invoke_patron_authority", "accept_boss_pact_surrender")
                    or (inc_action_key == "folklore_offering_rite" and has_subdue_enemy_now)
                ):
                    inc_res = resolve_anomalous_combat_containment(
                        session_id=int(session["id"]),
                        user_id=lead_inc_uid,
                        action_type=inc_action_key,
                        incursion_id=str(first_inc_act.get("incursion_id") or ""),
                        quest_id=str(first_inc_act.get("quest_id") or ""),
                        pre_rolled_check=first_inc_act.get("check"),
                        party_user_ids=party_uids_inc,
                    )
                else:
                    inc_res = resolve_non_hostile_incursion_action(
                        session_id=int(session["id"]),
                        incursion_id=str(first_inc_act.get("incursion_id") or ""),
                        user_id=lead_inc_uid,
                        action_type=inc_action_key,
                        stat_used=str(first_inc_act.get("stat") or ""),
                        pre_rolled_check=first_inc_act.get("check"),
                        player_text=_freeform_inc_txt,
                    )
                fresh_inc_sess = db.get_session(int(session["id"])) or {}
                session["nearby_enemies"] = fresh_inc_sess.get("nearby_enemies", [])
                session["current_npcs"] = fresh_inc_sess.get("current_npcs", session.get("current_npcs", []))
                session["daily_incursions"] = fresh_inc_sess.get("daily_incursions", session.get("daily_incursions", []))
                session["daily_breaches"] = fresh_inc_sess.get("daily_breaches", session.get("daily_breaches", []))
                _unmasked_prev = str(inc_res.get("unmasked_from") or "").strip()
                if _unmasked_prev:
                    _um_low = _unmasked_prev.lower()
                    new_partners[:] = [p for p in new_partners if str(p or "").strip().lower() != _um_low]
                    if cast_plan is not None:
                        cast_plan.dialogue_partners = [p for p in cast_plan.dialogue_partners if str(p or "").strip().lower() != _um_low]
                        cast_plan.present_npcs = [p for p in cast_plan.present_npcs if str(p or "").strip().lower() != _um_low]
                if inc_res.get("dialogue_partner"):
                    dp_anom = str(inc_res["dialogue_partner"]).strip()
                    session["dialogue_partner"] = dp_anom
                    session["dialogue_partners"] = [dp_anom]
                    if dp_anom not in new_partners:
                        new_partners.append(dp_anom)
                    if cast_plan is not None and dp_anom not in cast_plan.dialogue_partners:
                        cast_plan.dialogue_partners.append(dp_anom)
                elif inc_res.get("resolved") or inc_res.get("combat_started") or inc_res.get("escaped") or fresh_inc_sess.get("dialogue_partner") is None:
                    if not fresh_inc_sess.get("dialogue_partner"):
                        _prev_dp = str(session.get("dialogue_partner") or "").strip().lower()
                        session["dialogue_partner"] = None
                        session["dialogue_partners"] = []
                        if _prev_dp:
                            new_partners[:] = [p for p in new_partners if str(p or "").strip().lower() != _prev_dp]
                            if cast_plan is not None:
                                cast_plan.dialogue_partners = [p for p in cast_plan.dialogue_partners if str(p or "").strip().lower() != _prev_dp]
                                cast_plan.present_npcs = [p for p in cast_plan.present_npcs if str(p or "").strip().lower() != _prev_dp]
                if inc_res.get("directive"):
                    _pre_turn_incursion_directive = str(inc_res["directive"])
                if inc_res.get("message"):
                    _pre_turn_incursion_notice = str(inc_res["message"])
                    if not _pre_turn_incursion_directive:
                        _clean_inc_msg = re.sub(r"\s*\([A-Z]{3}(?:\s+check)?\s+\d+\s+vs\s+DC\s+\d+[^)]*\)", "", str(inc_res["message"]))
                        _clean_inc_msg = re.sub(r"<=\s*\d+%\s*HP", "critically weakened", _clean_inc_msg)
                        _clean_inc_msg = re.sub(r"\(?\b\d+\s*/\s*\d+\s*HP\b\)?", "", _clean_inc_msg)
                        _clean_inc_msg = re.sub(r"\(\s*[^()]*?[+-]\d+\s*(?:DC|HP|MP|XP|G)\b[^()]*\)", "", _clean_inc_msg)
                        _pre_turn_incursion_directive = (
                            f"[ANOMALOUS CONTAINMENT OUTCOME DIRECTIVE]:\n"
                            f"- {_clean_inc_msg}\n"
                            f"- In `@@OUTCOME`, narrate the immediate containment/engagement action and result cleanly in the active narrative style.\n"
                            f"- In `@@NEXT`, narrate the entity's and surrounding world's fallout from this result.\n"
                            f"- Do NOT echo raw DC integers, roll totals, or HP percentages in narrative prose."
                        )
                if inc_res.get("combat_started") or inc_res.get("subdued") or inc_res.get("resolved"):
                    _skip_precompute_for_incursion = True
                    if inc_res.get("subdued") or inc_res.get("resolved"):
                        try:
                            from mechanics.combat import cleanup_anomalous_combat_session_state
                            cleanup_anomalous_combat_session_state(session)
                        except Exception:
                            pass
                elif inc_res.get("combat_continues") and isinstance(first_inc_act, dict):
                    # Non-damage containment turn (Persuade/Calm/Tether/Rite or premature Subdue): enemy still acts,
                    # but the player deals no lethal damage. Only FAILED attempts are stamped as a failed tier
                    # (which grants the enemy its accuracy punish); a successful mid-combat tether seal stays a success.
                    first_inc_act["incursion_non_damage_turn"] = True
                    first_inc_act["combat_tactical_archetype"] = "combat_parley"
                    first_inc_act.pop("check", None)
                    if inc_res.get("success"):
                        first_inc_act["tier"] = "success"
                        first_inc_act["success"] = True
                    else:
                        first_inc_act["tier"] = "fail"
                        first_inc_act["success"] = False
            except Exception as _inc_err:
                log.warning("Failed pre-turn anomalous incursion resolution: %s", _inc_err)

    mode = "combat" if (is_in_combat(session) and not _skip_precompute_for_incursion) else "narrative"
    _breach_round_dirs: list[str] = []
    try:
        from mechanics.characters.rosters.anomalous_npc_tags import apply_breach_civilian_round_rules
        _, _breach_round_dirs = apply_breach_civilian_round_rules(
            session,
            str(session.get("scenario") or ""),
            stage_info=stage_info,
        )
        if _breach_round_dirs and isinstance(stage_info, dict) and isinstance(stage_info.get("stage_npcs"), list):
            pre_turn_stage_npcs = stage_info["stage_npcs"]
    except Exception as _br_err:
        log.debug("Breach civilian round rules check skipped: %s", _br_err)

    precomputed = None
    if mode == "combat":
        def _load_combat_precomputed_bundle() -> tuple[dict[int, dict], dict | None]:
            from content import character_data as _cd_eq
            eq_by_uid: dict[int, dict] = {}
            with db.UnitOfWork():
                for _p_entry in (party or []):
                    _p_char = _p_entry[0] if isinstance(_p_entry, (tuple, list)) and _p_entry else _p_entry
                    _p_inv = (
                        _p_entry[1]
                        if isinstance(_p_entry, (tuple, list)) and len(_p_entry) > 1 and isinstance(_p_entry[1], list)
                        else None
                    )
                    if isinstance(_p_char, dict) and _p_char.get("user_id"):
                        _p_uid = int(_p_char["user_id"])
                        if _p_uid not in eq_by_uid:
                            if _p_inv is not None:
                                from mechanics.combat.attributes import build_equipment_by_slot as _build_eq_by_slot
                                _equipped_list = [
                                    dict(it)
                                    for it in _p_inv
                                    if isinstance(it, dict) and it.get("equipped") and it.get("slot")
                                ]
                                _by_slot = _build_eq_by_slot(_equipped_list)
                                eq_by_uid[_p_uid] = {slot: _by_slot.get(slot) for slot in _cd_eq.EQUIPMENT_SLOTS}
                            else:
                                eq_by_uid[_p_uid] = db.get_equipment(
                                    _p_uid,
                                    char=_p_char,
                                    session_id=session.get("id") if isinstance(session, dict) else None,
                                ) or {}
                ctx.combat.preloaded_equipment_by_uid = eq_by_uid
                if isinstance(session, dict):
                    session["_preloaded_equipment_by_uid"] = eq_by_uid
                return eq_by_uid, precompute_combat_turn(session, party, actions, persist_db=False)

        _prev_preloaded_eq = session.get("_preloaded_equipment_by_uid") if isinstance(session, dict) else None
        try:
            _, precomputed = _load_combat_precomputed_bundle()
        finally:
            ctx.combat.preloaded_equipment_by_uid = {}
            if isinstance(session, dict):
                if _prev_preloaded_eq is not None:
                    session["_preloaded_equipment_by_uid"] = _prev_preloaded_eq
                else:
                    session.pop("_preloaded_equipment_by_uid", None)

    from mechanics.system.memory.budget import DynamicTokenBudget
    budget = DynamicTokenBudget.from_session(session, party, actions)

    hist_text = _build_history_context_sync(
        session,
        ctx,
        budget=budget,
        actions=actions,
        effective_location=effective_location or "",
        pre_turn_stage_npcs=pre_turn_stage_npcs if (stage_info.get("is_movement") or pre_turn_stage_npcs) else None,
    )
    
    directive_note = ""
    if precomputed and precomputed.get("directive"):
        directive_note = f"\n{precomputed['directive']}\n"
    if _pre_turn_incursion_directive:
        directive_note += f"\n{_pre_turn_incursion_directive}\n"
    if _sim_is_enter:
        _props_str = ", ".join(COMBAT_SIM_PROPS)
        _comp_names = [
            game_engine._get_npc_name(c)
            for c in (session.get("party_npcs") or [])
            if game_engine._get_npc_name(c)
        ]
        _comp_clause = (
            f" Accompanying party members ({', '.join(_comp_names)}) are teleported in alongside them."
            if _comp_names
            else ""
        )
        directive_note += (
            f"\n[MANDATORY COMBAT SIMULATION ENTRY DIRECTIVE]: The player is suddenly teleported into the sterile, "
            f"white-and-slate holodeck **Combat Simulation Room** (debug sandbox). Describe the flash of spatial "
            f"relocation and the chamber's clinical features ({_props_str}).{_comp_clause} "
            f"There are NO active enemies yet — end the scene with the room awaiting console selection. "
            f"Set `scene_title` to '{COMBAT_SIM_ROOM_NAME}'.\n"
        )
    elif _sim_is_exit:
        _ret_dest = _sim_exit_origin_loc or "their previous location"
        directive_note += (
            f"\n[MANDATORY COMBAT SIMULATION EXIT DIRECTIVE]: The Combat Simulation Room dissolves in a clean grid "
            f"de-materialization, all simulated wounds, exhaustion, gear, and combat projections vanish instantaneously, "
            f"and the player (and any accompanying party members) materialize back at **{_ret_dest}** exactly as they "
            f"were before entering. Do NOT spawn enemies or continue combat.\n"
        )
    elif _sim_is_spawn:
        _cur_enemies_sim = [
            e for e in (session.get("nearby_enemies") or [])
            if isinstance(e, dict) and int(e.get("hp", 1) or 0) > 0
        ]
        if not _cur_enemies_sim or not is_retry:
            _sim_chap = int(session.get("current_chapter", 1) or 1)
            _sim_lang = str(session.get("narration_language") or session.get("language") or "en")
            _sim_min = int(720 if session.get("current_minute") is None else session.get("current_minute"))
            _spawned_sim = generate_combat_sim_enemies(
                _sim_sub_intent,
                party,
                scen_key,
                _sim_chap,
                language=_sim_lang,
                session_id=int(session_id_val or 0) or None,
                current_minute=_sim_min,
            )
            session["nearby_enemies"] = _spawned_sim
            _cur_enemies_sim = _spawned_sim
        new_partners = []
        if cast_plan is not None:
            cast_plan.dialogue_partners = []
        _sim_e_desc = ", ".join(
            f"{e.get('name', 'Adversary')} ({e.get('tier', 'standard')})"
            for e in _cur_enemies_sim
        )
        directive_note += (
            f"\n[MANDATORY COMBAT SIMULATION SPAWN DIRECTIVE]: Overhead holodeck projection emitters flare to life "
            f"in the Combat Simulation Room and materialize the following simulated hostiles: {_sim_e_desc}. "
            f"Narrate their dramatic materialization onto the glowing calibration grid and how the party prepares "
            f"for combat. DO NOT resolve the fight on this turn!\n"
        )
    elif _in_combat_sim and _sim_travel_blocked:
        directive_note += (
            "\n[SEALED SIMULATION CHAMBER DIRECTIVE]: The player attempted to leave or travel outside the Combat "
            "Simulation Room naturally. Emphasize that the seamless reinforced holodeck walls have NO physical exits "
            "and spatial travel is locked; only the **Leave Simulation Room** console option returns them to the real world.\n"
        )
    if _des_is_enter:
        directive_note += (
            "\n[MANDATORY ROOM OF DESIRES ENTRY DIRECTIVE]: The protagonist's vision suddenly blurs at the edges; "
            "sound softens, they black out cleanly for a timeless beat, and then wake back up with heavy, hazy vision "
            "lying flat on a feather-soft bed ({atmo}). Describe how their eyes slowly try to make out the dim, "
            "dreamlike surroundings around the bed. No partner is visible yet. Set `scene_title` to '{title}'.\n".format(
                atmo=DESIRE_ROOM_ENTRY_ATMOSPHERE,
                title=DESIRE_ROOM_DEFAULT_NAME,
            )
        )
    elif _des_theme_pick:
        _t_spec = DESIRE_ROOM_THEMES.get(_des_theme_pick, DESIRE_ROOM_THEMES["normal"])
        _t_props = ", ".join(_t_spec.get("props") or ())
        _t_nid = DESIRE_ROOM_LOUNGE_NODE_ID if _des_theme_pick == "lounge" else DESIRE_ROOM_NODE_ID
        _t_name = resolve_desire_room_display_name(
            _des_theme_pick,
            player_gender=_des_player_gender,
            language=_des_lang,
            node_id=_t_nid,
        )
        directive_note += (
            f"\n[MANDATORY ROOM OF DESIRES REVEAL DIRECTIVE]: In `@@OUTCOME`, the dreamlike haze clears as the player's "
            f"selection takes hold. In `@@NEXT`, the room resolves into **{_t_name}** ({_t_spec.get('atmosphere', '')}; "
            f"props: {_t_props}) in the active narrative style, with alluring blurred silhouettes or indistinct figure(s) "
            f"close beside them awaiting the next choice. Do NOT reveal explicit species features or full dialogue yet, "
            f"and do NOT re-explain details already covered in `@@OUTCOME`.\n"
        )
    elif _des_sub_intent == "desire_room_summon_contact":
        directive_note += (
            "\n[MANDATORY ROOM OF DESIRES CONTACT PICKER DIRECTIVE]: In `@@OUTCOME`, the protagonist reaches into memory "
            "for familiar faces; in `@@NEXT`, the haze stirs just beyond reach, awaiting their choice of who appears.\n"
        )
    elif _des_count_pick and _des_phase == "choose_japanese_species":
        directive_note += (
            "\n[MANDATORY JAPANESE SUITE EARS REVEAL DIRECTIVE]: Through the warm amber glow of paper andon lanterns and silk "
            "shoji shadows beside the futon in the Japanese-Themed Tatami Suite, the player vaguely notices animal ears at "
            "the top of the silhouette(s) and a softly swaying tail behind them in the shadow. "
            "HARD CONSTRAINTS (NO PREMATURE APPEARANCE SPOILERS): The partner species has NOT been chosen yet — STRICTLY FORBID "
            "naming cat vs. fox, half-beast vs. full beastfolk, facial features, eye/hair/fur/skin color, outfits/yukatas, "
            "body proportions, names, or spoken dialogue. "
            "Keep `@@NEXT` focused strictly on the immediate choice ahead without re-explaining details covered in `@@OUTCOME`.\n"
        )
    elif _des_spawn_turn:
        _sp_theme_now = str((_des_room_state or {}).get("theme") or "normal").strip().lower()
        _sp_count_now = str((_des_room_state or {}).get("count_key") or "1").strip().lower()
        _sp_desc_lines = []
        for _sp_p in (_des_spawned_partners or session.get("current_npcs") or []):
            if not isinstance(_sp_p, dict) or is_desire_room_bystander(_sp_p):
                continue
            _sp_app = _sp_p.get("appearance") if isinstance(_sp_p.get("appearance"), dict) else {}
            _sp_feat = _sp_app.get("distinctive_features") or ""
            _sp_outf = _sp_app.get("outfit_style") or ""
            _sp_desc_lines.append(
                f"{_sp_p.get('name', 'Partner')} ({_sp_p.get('race', '')}, {_sp_p.get('gender', '')}; "
                f"outfit: {_sp_outf}" + (f"; features: {_sp_feat}" if _sp_feat else "") + ")"
            )
        _sp_summary = "; ".join(_sp_desc_lines) or ", ".join(_des_room_state.get("partner_names") or [])
        _group_note = (
            " This is a deeply warm all-inclusive 2+1 group dynamic where everyone is drawn mutually to BOTH the protagonist and each other."
            if _sp_count_now == "2_1"
            else ""
        )
        _sel_brevity_note = (
            " Focus `@@NEXT` on the immediate moment ahead without re-explaining details already covered in `@@OUTCOME`."
            if (_des_count_pick or _des_jp_pick)
            else ""
        )
        directive_note += (
            f"\n[MANDATORY ROOM OF DESIRES PARTNER MATERIALIZATION DIRECTIVE ({_sp_theme_now.upper()})]: The hazy silhouettes "
            f"resolve clearly beside the bed: {_sp_summary}.{_group_note} Describe their appearance in the active narrative style, "
            f"including body language, specific outfit state, and any demon horns/bat-wings/tail/fangs or animal ears/tail/fur, "
            f"greeting the protagonist with unmistakable, breathless romantic fondness. SKIP stiff introductions or casual small talk — "
            f"generate 5–6 strictly romantic, sensual, or intimate `@@CHOICES`.{_sel_brevity_note}\n"
        )
    elif _des_jump_kind == "high_heat":
        directive_note += (
            "\n[MANDATORY ROOM OF DESIRES HIGH-HEAT DIRECTIVE]: Time flashes forward straight into breathless, skin-to-skin "
            "high heat on the bed — outer garments loosened or cast aside, pulses racing on the brink of climax (~80% excitement), "
            "with every touch charged and urgent. Keep all 5–6 `@@CHOICES` centered on active, heated intimacy.\n"
        )
    elif _des_jump_kind == "aftercare":
        directive_note += (
            "\n[MANDATORY ROOM OF DESIRES AFTERCARE DIRECTIVE]: Time drifts gently forward into warm, mutually satisfied "
            "post-intimate aftercare — glowing skin, tangled limbs under soft sheets, unhurried pillow talk, tender cuddling, "
            "and lingering warmth in the quiet bedroom. Respect post-climax recovery sensations and keep `@@CHOICES` tender, "
            "romantic, and aftercare-focused (no casual errands).\n"
        )
    elif _des_is_exit:
        _des_ret_dest = _des_exit_origin_loc or "their waking surroundings"
        directive_note += (
            f"\n[MANDATORY ROOM OF DESIRES WAKE-UP EXIT DIRECTIVE]: The intoxicating dream bedroom dissolves softly like "
            f"morning mist fading from the mind. The protagonist blinks awake back at **{_des_ret_dest}** with their "
            f"real-world state completely intact. None of the dream companions follow or remain.\n"
        )
    elif _in_desire_room and _des_travel_blocked:
        directive_note += (
            "\n[SEALED ROOM OF DESIRES DIRECTIVE]: The protagonist tried to walk out or travel away naturally, only for "
            "the threshold to shimmer back into plush twilight stillness. Spatial travel is locked inside this debug dream; "
            "only the **Wake Up & Leave Room of Desires** option ends the dream.\n"
        )
    elif _in_desire_room and _des_phase == "active":
        directive_note += (
            "\n[ROOM OF DESIRES SCENE RULE]: Keep all narration and all 5–6 `@@CHOICES` focused exclusively on romantic, "
            "sensual, intimate, or aftercare interaction (NEVER inject casual errands, mundane small talk, hiring, recruitment, "
            "or contact-number prompts). However, if the player touches or proposes a partner's actual Turn-Off or fumbles, "
            "react naturally with real recoil and lowered warmth.\n"
        )
    try:
        from mechanics.magic.pacts import (
            PACT_TURN_INTENTS,
            build_pact_turn_intent_directive,
            build_pact_turn_stage_direction,
            is_entity_contracts_scenario,
        )
        if is_entity_contracts_scenario(session.get("scenario", "")):
            _pact_z3_events = []
            for _pa_z3 in (actions or []):
                if not isinstance(_pa_z3, dict):
                    continue
                if _pa_z3.get("is_pact_skill") or str(_pa_z3.get("spell_id") or "").startswith("pact_"):
                    _meta_z3 = _pa_z3.get("_pact_cast_meta") if isinstance(_pa_z3.get("_pact_cast_meta"), dict) else {}
                    _actor_nm_z3 = str((_pa_z3.get("char") or {}).get("name") or "You")
                    _pat_nm_z3 = str(_meta_z3.get("patron_name") or _pa_z3.get("patron_name") or "the covenanted entity")
                    _pact_z3_events.append({
                        "type": "lethal_overdraw" if _pa_z3.get("is_lethal_overdraw") else "pact_cast",
                        "actor": _actor_nm_z3,
                        "patron_name": _pat_nm_z3,
                    })
                _pa_int_z3 = str(_pa_z3.get("intent") or "").strip().lower()
                if _pa_int_z3 in PACT_TURN_INTENTS or _pa_int_z3 in ("pact_ward_glass_blocked", "pact_provoke_wild"):
                    _pi_dir = build_pact_turn_intent_directive(
                        _pa_z3,
                        session,
                        _pa_z3.get("char") or {},
                        scenario_or_key=session.get("scenario", ""),
                    )
                    if _pi_dir and _pi_dir not in directive_note:
                        directive_note += f"\n{_pi_dir}\n"
            if _pact_z3_events:
                _pact_z3_dir = build_pact_turn_stage_direction(_pact_z3_events)
                if _pact_z3_dir:
                    directive_note += f"\n{_pact_z3_dir}\n"
    except Exception:
        pass

    # Pre-turn stage directives (hybrid sublocations, schedule shifts, canonical role spawns, tension timers)
    if stage_info.get("stage_directives"):
        for sdir in stage_info["stage_directives"]:
            if sdir and sdir not in directive_note:
                directive_note += f"\n{sdir}\n"
    for bdir in _breach_round_dirs:
        if bdir and bdir not in directive_note:
            directive_note += f"\n{bdir}\n"

    # --- DETERMINISTIC PRE-TURN ENGINES (Python-First, 0 Arbiter LLM calls) ---
    from game_engine.state.core import resolve_pre_turn_vitals_and_resources
    from game_engine.state.social import resolve_pre_turn_social_and_disclosures
    from mechanics.narrative.scene.outcome_resolver import (
        _classify_action_domain,
        _extract_action_details,
        resolve_turn_outcome,
    )

    _oc_cid_by_uid: dict[int, int] = {}
    for _pe_oc in (party or ()):
        _pc_oc = _pe_oc[0] if isinstance(_pe_oc, (tuple, list)) and _pe_oc else _pe_oc
        if isinstance(_pc_oc, dict) and _pc_oc.get("user_id") is not None and _pc_oc.get("id"):
            _oc_cid_by_uid[int(_pc_oc["user_id"])] = int(_pc_oc["id"])

    _oc_social_targets: list[str] = []
    _oc_social_actor_cids: dict[str, int] = {}
    _oc_fallback_cid = 0
    _oc_seen_tgts: set[str] = set()
    for _oa in (actions or ()):
        if not isinstance(_oa, dict):
            continue
        _o_tier, _o_soft, _o_req, _o_stat, _o_lbl, _o_int = _extract_action_details(_oa)
        _o_dom = _classify_action_domain(
            _oa,
            stat=_o_stat,
            label=_o_lbl,
            intent=_o_int,
            is_combat_capable=not scenario_data.is_non_combat_scenario(scen_key),
        )
        if _o_dom == "social" and _o_tier == "partial_success":
            _o_char = _oa.get("char") if isinstance(_oa.get("char"), dict) else {}
            _o_uid = _oa.get("user_id") if _oa.get("user_id") is not None else _o_char.get("user_id")
            _o_cid = int(
                _o_char.get("id")
                or _oa.get("character_id")
                or (_oc_cid_by_uid.get(int(_o_uid)) if _o_uid is not None else 0)
                or 0
            )
            _o_tgt = str(_oa.get("target_npc") or _oa.get("combat_target") or "").strip()
            if _o_tgt and _o_tgt.lower() not in _oc_seen_tgts:
                _oc_seen_tgts.add(_o_tgt.lower())
                _oc_social_targets.append(_o_tgt)
                if _o_cid > 0:
                    _oc_social_actor_cids[_o_tgt] = _o_cid
            elif not _o_tgt and _o_cid > 0 and not _oc_fallback_cid:
                _oc_fallback_cid = _o_cid
    if not _oc_social_targets:
        _fallback_dps_oc = list(new_partners or ()) or (
            list(session.get("dialogue_partners") or ())
            if isinstance(session, dict)
            else []
        )
        if not _fallback_dps_oc and isinstance(session, dict) and session.get("dialogue_partner"):
            _fallback_dps_oc = [str(session["dialogue_partner"])]
        for _fdp in _fallback_dps_oc[:1]:
            _fdp_s = str(_fdp or "").strip()
            if _fdp_s and _fdp_s.lower() not in _oc_seen_tgts:
                _oc_seen_tgts.add(_fdp_s.lower())
                _oc_social_targets.append(_fdp_s)
                if _oc_fallback_cid > 0:
                    _oc_social_actor_cids[_fdp_s] = _oc_fallback_cid

    _oc_lead_char = (
        party[0][0]
        if party and isinstance(party[0], (tuple, list)) and party[0] and isinstance(party[0][0], dict)
        else (party[0] if party and isinstance(party[0], dict) else None)
    )
    _oc_max_hp = max(1, int((_oc_lead_char or {}).get("max_hp") or 100))
    _oc_loc_key = str(
        stage_info.get("effective_node_id")
        or effective_location
        or (session.get("current_node_id") if isinstance(session, dict) else "")
        or (session.get("current_location") if isinstance(session, dict) else "")
        or ""
    ).strip()
    _oc_turn_num = int(
        (
            session.get("_target_turn")
            or (int(session.get("turn_count") or 0) + 1)
        )
        if isinstance(session, dict)
        else 1
    )
    _oc_is_acad_class = bool(
        isinstance(_academic_scene_result, dict)
        and _academic_scene_result.get("ok")
        and _academic_scene_result.get("kind") == "class"
    )
    _oc_realm_scale = 1.0
    if isinstance(session, dict) and session.get("time_scale") is not None:
        try:
            _oc_realm_scale = max(0.0, float(session["time_scale"]))
        except (TypeError, ValueError):
            _oc_realm_scale = 1.0

    def _run_pre_turn_deterministic_engines() -> tuple[dict, dict, dict, Any, dict[str, Any]]:
        nonlocal _oc_realm_scale
        with (db.ReadUnitOfWork() if (isinstance(session, dict) and session.get("id")) else nullcontext()):
            _oc_eff_nid = str(
                stage_info.get("effective_node_id")
                or (session.get("current_node_id") if isinstance(session, dict) else "")
                or ""
            ).strip()
            if session_id_val and _oc_eff_nid:
                try:
                    from mechanics.world.locations.realms import get_realm_time_scale

                    _node_scale_oc = max(0.0, float(get_realm_time_scale(int(session_id_val), _oc_eff_nid)))
                    _oc_realm_scale = min(_oc_realm_scale, _node_scale_oc)
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    pass

            _oc_is_time_frozen = bool(
                _oc_realm_scale <= 0.0
                or _in_desire_room
                or _in_combat_sim
                or _oc_is_acad_class
                or _acad_skip_clock
            )
            _oc_comp_batch: dict[str, Any] = {}
            if session_id_val and _oc_social_targets and not _in_combat_sim and not _in_desire_room:
                try:
                    _oc_comp_batch = db.get_npc_social_composure_batch(int(session_id_val), _oc_social_targets) or {}
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    _oc_comp_batch = {}
            _oc_has_social_comp = any(isinstance(v, dict) and v for v in _oc_comp_batch.values())

            _oc_tc_eligible = False
            if session_id_val and not _in_combat_sim and not _in_desire_room:
                try:
                    from mechanics.narrative.quests.threat_clock import (
                        _ensure_clock_dict,
                        _is_in_climax_combat,
                        _is_v2_dossier_dict,
                        is_threat_clock_eligible,
                    )

                    _oc_sq = getattr(ctx, "story_quest", None) or db.get_minimal_story_quest(int(session_id_val), None)
                    _oc_qid = str((_oc_sq or {}).get("quest_id") or "").strip()
                    _oc_dos = db.get_quest_dossier(int(session_id_val), _oc_qid) if _oc_qid else None
                    if isinstance(_oc_dos, dict):
                        if _is_v2_dossier_dict(_oc_dos):
                            from mechanics.narrative.quests.heat_engine import _ensure_heat_dict, is_heat_eligible

                            _oc_c_v2 = _oc_dos.get("climax_spec") or {}
                            _oc_sg_v2 = _oc_c_v2.get("situation_graph") or {}
                            _oc_h_v2 = _ensure_heat_dict(dict(_oc_sg_v2), True, default_time_pressure=True)
                            _oc_lclk_v2 = _oc_c_v2.get("threat_clock") if isinstance(_oc_c_v2.get("threat_clock"), dict) else {}
                            _oc_eng_v2 = bool(_oc_h_v2.get("engaged") or int(_oc_dos.get("engaged_flag") or 0) != 0)
                            _oc_pau_v2 = bool(
                                _oc_h_v2.get("paused")
                                or _oc_lclk_v2.get("paused_by_breakthrough")
                                or _is_in_climax_combat(session, _oc_qid, _oc_c_v2)
                            )
                            _oc_tc_eligible = bool(is_heat_eligible(session, _oc_sq, _oc_dos) and _oc_eng_v2 and not _oc_pau_v2)
                        else:
                            _oc_c_v1 = _oc_dos.get("climax_spec") or {}
                            _oc_clk_v1 = _ensure_clock_dict(dict(_oc_c_v1), True)
                            _oc_eng_v1 = int(_oc_dos.get("engaged_flag") or 0) != 0
                            _oc_pau_v1 = bool(
                                _oc_clk_v1.get("paused_by_breakthrough")
                                or _oc_clk_v1.get("paused")
                                or _is_in_climax_combat(session, _oc_qid, _oc_c_v1)
                            )
                            _oc_tc_eligible = bool(
                                is_threat_clock_eligible(session, _oc_sq, _oc_dos) and _oc_eng_v1 and not _oc_pau_v1
                            )
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    _oc_tc_eligible = False

            _oc_eff_max_hp_by_uid: dict[int, int] = {}
            _oc_hazard_res_by_uid: dict[int, float] = {}
            _oc_has_hazard_tier = any(
                str(
                    a.get("tier")
                    or ((a.get("check") or {}).get("tier") if isinstance(a.get("check"), dict) else "")
                    or ""
                ).strip().lower() in ("partial_success", "fail", "crit_fail")
                for a in (actions or ())
                if isinstance(a, dict)
            )
            if (
                not is_retry
                and not scenario_data.is_non_combat_scenario(scen_key)
                and not (is_in_combat(session) or _in_combat_sim)
                and _oc_has_hazard_tier
            ):
                try:
                    from mechanics.combat.attributes import (
                        calculate_combat_attributes as _calc_cbt_attrs_oc,
                        compute_actor_effective_caps as _comp_eff_caps_oc,
                    )

                    for _oc_p_entry in (party or ()):
                        _oc_pc = _oc_p_entry[0] if isinstance(_oc_p_entry, (tuple, list)) and _oc_p_entry else _oc_p_entry
                        _oc_pinv = _oc_p_entry[1] if isinstance(_oc_p_entry, (tuple, list)) and len(_oc_p_entry) > 1 and isinstance(_oc_p_entry[1], list) else []
                        if not isinstance(_oc_pc, dict) or _oc_pc.get("user_id") is None:
                            continue
                        _oc_puid = int(_oc_pc["user_id"])
                        _oc_peq = [it for it in _oc_pinv if isinstance(it, dict) and it.get("equipped")]
                        _oc_eff_hp, _ = _comp_eff_caps_oc(_oc_pc, _oc_peq, scenario=scen_key, session_id=session_id_val or None)
                        _oc_eff_max_hp_by_uid[_oc_puid] = max(1, int(_oc_eff_hp))
                        _oc_cattrs = _calc_cbt_attrs_oc(_oc_pc, _oc_peq, scenario=scen_key, allow_non_combat=True, session_id=session_id_val or None)
                        _oc_hz_val = max(0.0, min(0.75, float(_oc_cattrs.get("hazard_res", 0) or 0) / 100.0))
                        from mechanics.magic.pacts import has_pact_hazard_halving
                        if session_id_val and is_entity_contracts_scenario(scen_key):
                            _oc_pacts = list(_oc_pc.get("active_pacts") or []) or db.get_player_active_pacts(int(session_id_val), _oc_puid)
                            if _oc_pacts and has_pact_hazard_halving(_oc_pacts, scen_key):
                                _oc_hz_val = max(0.50, min(0.75, _oc_hz_val + 0.50 * (1.0 - _oc_hz_val)))
                        _oc_hazard_res_by_uid[_oc_puid] = _oc_hz_val
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    pass

            _oc_res = resolve_turn_outcome(
                actions=actions,
                prev_friction=session.get("scene_friction") if isinstance(session, dict) else None,
                location_key=_oc_loc_key,
                turn_number=_oc_turn_num,
                max_hp=_oc_eff_max_hp_by_uid.get(int((_oc_lead_char or {}).get("user_id") or 0), _oc_max_hp),
                is_combat_capable=not scenario_data.is_non_combat_scenario(scen_key),
                is_in_combat=bool(is_in_combat(session) or _in_combat_sim),
                has_social_composure=_oc_has_social_comp,
                is_time_frozen=_oc_is_time_frozen,
                is_retry=bool(is_retry),
                threat_clock_eligible=_oc_tc_eligible,
                effective_max_hp_by_user=_oc_eff_max_hp_by_uid or None,
                hazard_res_by_user=_oc_hazard_res_by_uid or None,
            )

            _vitals = resolve_pre_turn_vitals_and_resources(
                session,
                party,
                actions,
                persist_db=False,
                outcome_resolution=_oc_res,
            )
            if isinstance(session, dict):
                _staged_inv_gift_set = {
                    str(g.get("target_name") or "").strip().lower()
                    for g in (_vitals.get("staged_npc_gifts") or [])
                    if isinstance(g, dict) and str(g.get("target_name") or "").strip()
                }
                if _staged_inv_gift_set and session.get("id"):
                    from mechanics.system.calendar_context import _resolve_canonical_gift_npc_key

                    _extra_canon_targets: set[str] = set()
                    for _tg_raw in _staged_inv_gift_set:
                        _tg_canon = _resolve_canonical_gift_npc_key(_tg_raw, session_id=int(session["id"]))
                        if _tg_canon:
                            _extra_canon_targets.add(_tg_canon)
                            _extra_canon_targets.add(_tg_canon.replace("_", " "))
                    _staged_inv_gift_set.update(_extra_canon_targets)
                session["_staged_inventory_gift_targets"] = _staged_inv_gift_set
                session["_has_child_romance_block"] = any(
                    isinstance(a, dict) and a.get("_child_romance_blocked")
                    for a in (actions or [])
                )
            _social = resolve_pre_turn_social_and_disclosures(
                session, party, actions, new_dialogue_partners=new_partners, persist_db=False
            )
            _hs_events: dict = {}
            try:
                from mechanics.world.locations.seeds import is_school_scenario as _is_hs_scen
                if _is_hs_scen(session.get("scenario", "")) and not _in_combat_sim and not _in_desire_room:
                    from mechanics.intimacy.discreet_encounters import evaluate_high_school_turn_events
                    _hs_events = evaluate_high_school_turn_events(
                        session,
                        party,
                        actions,
                        effective_location=str(effective_location or session.get("current_location") or ""),
                        effective_node_id=str(stage_info.get("effective_node_id") or session.get("current_node_id") or ""),
                    )
            except Exception as _hs_ev_err:
                log.warning("Failed evaluating High School turn events: %s", _hs_ev_err)
            return _vitals, _social, _hs_events, _oc_res, _oc_comp_batch

    pre_vitals_res, pre_social_res, hs_turn_events, outcome_resolution, _oc_comp_batch_res = (
        _run_pre_turn_deterministic_engines()
    )
    if not is_retry and outcome_resolution is not None:
        _nfs_pre = outcome_resolution.next_friction_state
        _scene_friction_pre = {
            "location_key": str(_nfs_pre.location_key or ""),
            "count": int(_nfs_pre.count or 0),
            "last_trigger_turn": int(_nfs_pre.last_trigger_turn or 0),
            "threat_clock_ticked_locations": [str(x) for x in (_nfs_pre.threat_clock_ticked_locations or ())],
        }
        if isinstance(session, dict):
            session["scene_friction"] = _scene_friction_pre

        _oc_time_pen = int(outcome_resolution.time_penalty_minutes or 0)
        if _oc_time_pen > 0:
            if isinstance(_staged_time_op, dict) and str(_staged_time_op.get("op") or "") == "advance":
                _staged_time_op["delta_minutes"] = int(_staged_time_op.get("delta_minutes") or 0) + _oc_time_pen
                _tot_delta_oc = int(_staged_time_op["delta_minutes"])
            elif _staged_time_op is None:
                _tot_delta_oc = _oc_time_pen
                _staged_time_op = {
                    "op": "advance",
                    "delta_minutes": _tot_delta_oc,
                    "party_uids": party_uids,
                }
            else:
                _tot_delta_oc = 0
            if _tot_delta_oc > 0 and isinstance(session, dict):
                session["_staged_time_op"] = _staged_time_op
                ctx.clock.staged_time_op = _staged_time_op
                _oc_new_day = prev_day + ((prev_min + _tot_delta_oc) // 1440)
                _oc_new_min = (prev_min + _tot_delta_oc) % 1440
                session["current_day"] = _oc_new_day
                session["current_minute"] = _oc_new_min
                if isinstance(_pre_turn_time_info, dict):
                    _oc_old_day = int(_pre_turn_time_info.get("old_day") or prev_day)
                    _pre_turn_time_info["new_day"] = _oc_new_day
                    _pre_turn_time_info["new_minute"] = _oc_new_min
                    _pre_turn_time_info["days_elapsed"] = max(0, _oc_new_day - _oc_old_day)
                    _pre_turn_time_info["minutes_elapsed"] = int(_pre_turn_time_info.get("minutes_elapsed") or 0) + _oc_time_pen
                    _pre_turn_time_info["day_rolled_over"] = _oc_new_day > _oc_old_day
                else:
                    _pre_turn_time_info = {
                        "session_id": session_id_val,
                        "old_day": prev_day,
                        "new_day": _oc_new_day,
                        "old_minute": prev_min,
                        "new_minute": _oc_new_min,
                        "days_elapsed": _oc_new_day - prev_day,
                        "minutes_elapsed": _tot_delta_oc,
                        "day_rolled_over": _oc_new_day > prev_day,
                        "fatigue_applied": [],
                    }

        _oc_stealth_delta = int(outcome_resolution.stealth_alert_delta or 0)
        if (
            _oc_stealth_delta > 0
            and outcome_resolution.primary_tier == "partial_success"
            and isinstance(session, dict)
            and not any(isinstance(a, dict) and isinstance(a.get("stealth_outcome"), dict) for a in (actions or ()))
        ):
            from mechanics.stealth import get_alert_stage, get_session_stealth_state, set_session_stealth_state

            _st_oc = get_session_stealth_state(session)
            _new_meter_oc = max(0, min(95, int(_st_oc.get("detection_meter") or 0) + _oc_stealth_delta))
            _st_oc["detection_meter"] = _new_meter_oc
            _st_oc["alert_level"] = get_alert_stage(_new_meter_oc)
            _st_oc["unpatrolled_turns"] = 0
            _st_oc["alert_event"] = "suspicion_raised"
            set_session_stealth_state(session, _st_oc)

        _oc_comp_d = int(outcome_resolution.social_composure_delta or 0)
        _oc_aff_d = int(outcome_resolution.social_affinity_delta or 0)
        if (_oc_comp_d < 0 or _oc_aff_d < 0) and _oc_social_targets and isinstance(pre_social_res, dict):
            _staged_oc_comp: dict[str, int] = {}
            _staged_oc_aff: dict[str, int] = {}
            _staged_oc_cids: dict[str, int] = {}
            for _st_tgt in _oc_social_targets:
                _canon_tgt = db.canon_social_npc_id(_st_tgt)
                _has_row_tgt = bool(
                    (isinstance(_oc_comp_batch_res.get(_canon_tgt), dict) and _oc_comp_batch_res.get(_canon_tgt))
                    or (isinstance(_oc_comp_batch_res.get(_st_tgt), dict) and _oc_comp_batch_res.get(_st_tgt))
                )
                if _has_row_tgt and _oc_comp_d < 0:
                    _staged_oc_comp[_st_tgt] = _oc_comp_d
                else:
                    _staged_oc_aff[_st_tgt] = _oc_aff_d if _oc_aff_d < 0 else -1
                if _oc_social_actor_cids.get(_st_tgt):
                    _staged_oc_cids[_st_tgt] = int(_oc_social_actor_cids[_st_tgt])
            if _staged_oc_comp:
                pre_social_res["staged_outcome_composure_deltas"] = _staged_oc_comp
            if _staged_oc_aff:
                pre_social_res["staged_outcome_affinity_deltas"] = _staged_oc_aff
            if _staged_oc_cids:
                pre_social_res["staged_outcome_actor_cids"] = _staged_oc_cids
            if isinstance(session, dict):
                session["_pre_turn_social_res"] = pre_social_res
    for p_dir in (pre_vitals_res.get("stage_directives") or pre_vitals_res.get("directives") or []):
        if p_dir and p_dir not in directive_note:
            directive_note += f"\n{p_dir}\n"
    for s_dir in (pre_social_res.get("directives") or []):
        if s_dir and s_dir not in directive_note:
            directive_note += f"\n{s_dir}\n"
    if isinstance(session, dict):
        session["_etiquette_breach_turn"] = bool(pre_social_res.get("etiquette_breach_turn"))
    _forced_exit_etq = [
        str(x).strip().lower()
        for x in (pre_social_res.get("forced_dialogue_exit_npcs") or [])
        if str(x or "").strip()
    ]
    if _forced_exit_etq:
        _f_set_etq = set(_forced_exit_etq)
        new_partners[:] = [p for p in new_partners if str(p or "").strip().lower() not in _f_set_etq]
        if cast_plan is not None:
            cast_plan.dialogue_partners = [
                p for p in (cast_plan.dialogue_partners or []) if str(p or "").strip().lower() not in _f_set_etq
            ]
        if isinstance(session, dict):
            _rem_dps = [
                p for p in (session.get("dialogue_partners") or []) if str(p or "").strip().lower() not in _f_set_etq
            ]
            session["dialogue_partners"] = _rem_dps
            session["dialogue_partner"] = _rem_dps[0] if _rem_dps else None
        if not new_partners:
            has_exited_convo = True
    if isinstance(hs_turn_events, dict) and hs_turn_events:
        if hs_turn_events.get("override_location"):
            effective_location = hs_turn_events["override_location"]
            session["current_location"] = effective_location
        if hs_turn_events.get("override_node_id"):
            stage_info["effective_node_id"] = hs_turn_events["override_node_id"]
            session["current_node_id"] = hs_turn_events["override_node_id"]
        if hs_turn_events.get("dialogue_partners"):
            _hs_dps = [str(p).strip() for p in hs_turn_events["dialogue_partners"] if str(p or "").strip()]
            if _hs_dps:
                session["dialogue_partners"] = list(_hs_dps)
                session["dialogue_partner"] = _hs_dps[0]
                for _hp in _hs_dps:
                    if not any(str(x).strip().lower() == _hp.lower() for x in new_partners):
                        new_partners.append(_hp)
                if cast_plan is not None:
                    for _hp in _hs_dps:
                        if not any(str(x).strip().lower() == _hp.lower() for x in (cast_plan.dialogue_partners or [])):
                            cast_plan.dialogue_partners.append(_hp)
                        if not any(
                            str((n.get("name") if isinstance(n, dict) else n) or "").strip().lower() == _hp.lower()
                            for n in (cast_plan.present_npcs or [])
                        ):
                            cast_plan.present_npcs.append({"name": _hp, "stage_role": "active_partner", "attention_ring": "ring_1_primary"})
                has_exited_convo = False
        for hs_dir in (hs_turn_events.get("directives") or []):
            if hs_dir and hs_dir not in directive_note:
                directive_note += f"\n{hs_dir}\n"

    # Render the Stage Plan only AFTER etiquette forced exits / HS events have pruned dialogue partners,
    # so the LLM never sees a terminated audience partner listed as still active.
    if cast_plan is not None:
        stage_plan_text = render_stage_plan(cast_plan)
        directive_note += f"\n{stage_plan_text}\n"

    _anom_domain_res: dict = {}
    _staged_domain_vitals: dict | None = None
    try:
        from mechanics.world.anomalies.sites.domain_rules import evaluate_turn_domain_effects

        def _eval_domain_effects_bundle() -> dict:
            _dom_node = None
            _dom_sid = int(session.get("id") or 0)
            if _dom_sid:
                _dom_nid = str(stage_info.get("effective_node_id") or session.get("current_node_id") or "")
                with db.UnitOfWork():
                    if _dom_nid:
                        _dom_node = db.get_world_node(_dom_sid, _dom_nid)
                    _res_dom = evaluate_turn_domain_effects(
                        _dom_sid,
                        session,
                        party,
                        curr_node=_dom_node,
                        actions=actions,
                        persist_db=False,
                        is_retry=is_retry,
                    )
                    if _res_dom.get("composure_shift") or _res_dom.get("wet_flag"):
                        from mechanics.characters.physical_state import find_player_actor_key, upsert_actor_physical_state
                        _phys_dom = db.get_session_physical_state(_dom_sid)
                        if isinstance(_phys_dom, dict) and isinstance(_phys_dom.get("actors"), dict):
                            _pk_dom = find_player_actor_key(_phys_dom["actors"], party=party, session_id=_dom_sid)
                            if _pk_dom:
                                _u_dom = {}
                                if _res_dom.get("composure_shift"):
                                    _u_dom["composure"] = _res_dom["composure_shift"]
                                if _res_dom.get("wet_flag"):
                                    _u_dom["is_wet"] = True
                                upsert_actor_physical_state(_dom_sid, _pk_dom, _u_dom)
                    return _res_dom
            return evaluate_turn_domain_effects(
                0,
                session,
                party,
                curr_node=None,
                actions=actions,
                persist_db=False,
                is_retry=is_retry,
            )

        if not _in_combat_sim and not _in_desire_room:
            _anom_domain_res = _eval_domain_effects_bundle()
            _dom_hp_d = int(_anom_domain_res.get("hp_delta") or 0)
            _dom_mp_d = int(_anom_domain_res.get("mp_delta") or 0)
            if _dom_hp_d != 0 or _dom_mp_d != 0:
                _dom_lead_c = (
                    party[0][0]
                    if party and isinstance(party[0], (tuple, list)) and party[0]
                    else (party[0] if party else None)
                )
                _dom_uid = (
                    int(_dom_lead_c["user_id"])
                    if isinstance(_dom_lead_c, dict) and _dom_lead_c.get("user_id")
                    else session.get("host_user_id")
                )
                if _dom_uid:
                    _staged_domain_vitals = {
                        "user_id": int(_dom_uid),
                        "hp_delta": _dom_hp_d,
                        "mp_delta": _dom_mp_d,
                    }
            for _dd in (_anom_domain_res.get("stage_directives") or []):
                if _dd and _dd not in directive_note:
                    directive_note += f"\n{_dd}\n"
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as _dom_err:
        log.warning("Failed evaluating anomalous domain effects: %s", _dom_err)

    if _has_clumsy_accepted_bid:
        directive_note += (
            "\n[STAGE DIRECTION — ACCEPTED BID EXECUTION]: The player accepted their partner's invitation and proceeds "
            "with mutual willingness, though slightly clumsy or nervous timing dampens peak momentum slightly (no rejection).\n"
        )
    pre_intimate_res = None
    if _is_nsfw_pre and _should_run_pre_intimacy:
        from mechanics.intimacy.intimate_excitement import resolve_pre_turn_intimacy_and_clothing
        _phys_pre_step = session.get("physical_state") if isinstance(session.get("physical_state"), dict) else {}
        _exc_pre_step = _phys_pre_step.get("excitement") if isinstance(_phys_pre_step.get("excitement"), dict) else {}
        _pre_step_meters = {
            str(k or "").strip().lower(): int((v or {}).get("meter", 0) or 0)
            for k, v in (_exc_pre_step.get("actors") or {}).items()
            if isinstance(v, dict)
        }
        pre_intimate_res = resolve_pre_turn_intimacy_and_clothing(
            session, party, _actions_for_display, new_partners=new_partners
        )
        if abs(_accepted_bid_perf_mult - 1.0) >= 1e-6 and isinstance(pre_intimate_res, dict):
            _lead_g_scale = str(
                (party[0][0].get("gender") if party and isinstance(party[0], (tuple, list)) and isinstance(party[0][0], dict) else (party[0].get("gender") if party and isinstance(party[0], dict) else "Male"))
                or "Male"
            )
            _promoted_scaled = _scale_accepted_bid_excitement_deltas(
                session.get("physical_state") if isinstance(session.get("physical_state"), dict) else {},
                pre_intimate_res.get("excitement_res"),
                _pre_step_meters,
                _accepted_bid_perf_mult,
                player_gender=_lead_g_scale,
            )
            if isinstance(pre_intimate_res.get("excitement_res"), dict):
                session["_pre_turn_excitement_res"] = pre_intimate_res["excitement_res"]
                if _promoted_scaled:
                    from mechanics.intimacy.intimate_excitement import _build_climax_directives
                    _phys_sc = session.get("physical_state") if isinstance(session.get("physical_state"), dict) else {}
                    _pl_nm_sc = str(pre_intimate_res["excitement_res"].get("player_name") or "Player")
                    _existing_pre_dirs = [d for d in (pre_intimate_res.get("directives") or []) if "CLIMAX DIRECTIVE" not in str(d)]
                    _new_clim_dirs = _build_climax_directives(_pl_nm_sc, pre_intimate_res["excitement_res"], _phys_sc)
                    _existing_pre_dirs.extend(_new_clim_dirs)
                    pre_intimate_res["directives"] = _existing_pre_dirs
        if isinstance(pre_intimate_res, dict):
            _post_int_exc = pre_intimate_res.get("excitement_res") if isinstance(pre_intimate_res.get("excitement_res"), dict) else {}
            if _post_int_exc.get("active") and not _in_intimate_for_core:
                _in_intimate_for_core = True
        for i_dir in (pre_intimate_res.get("directives") or []):
            if i_dir and i_dir not in directive_note:
                directive_note += f"\n{i_dir}\n"

    _deferred_drive_writes: list[Any] = []
    directive_note, pre_intimate_res = _resolve_pre_turn_drives_and_initiative(
        session,
        party,
        actions,
        ctx=ctx,
        stage_info=stage_info,
        cast_plan=cast_plan,
        new_partners=new_partners,
        pre_turn_stage_npcs=pre_turn_stage_npcs,
        effective_location=effective_location,
        prev_flow_stage=_pre_flow_stage,
        directive_note=directive_note,
        in_combat_sim=_in_combat_sim,
        in_desire_room=_in_desire_room,
        pre_intimate_res=pre_intimate_res,
        deferred_writes=_deferred_drive_writes,
    )
    if session.get("_pre_turn_direct_escalate") and not _in_intimate_for_core:
        _esc_st_post = str((session.get("_pre_turn_direct_escalate") or {}).get("stage_target") or "").upper()
        if _esc_st_post in ("S3", "S4", "S5"):
            _in_intimate_for_core = True

    if _in_desire_room:
        pre_quest_res = {"directives": [], "completed_quests": []}
    else:
        from game_engine.quests.quest_engine import resolve_pre_turn_quests_and_clues
        _old_loc_for_quests = session.get("current_location")
        if effective_location:
            session["current_location"] = effective_location
        pre_quest_res = resolve_pre_turn_quests_and_clues(
            session, party, actions, persist_db=False
        )
        if isinstance(pre_quest_res, dict):
            ctx.world_stage.pre_turn_quest_res = pre_quest_res
        if _old_loc_for_quests:
            session["current_location"] = _old_loc_for_quests
        for q_dir in (pre_quest_res.get("directives") or []):
            if q_dir and q_dir not in directive_note:
                directive_note += f"\n{q_dir}\n"

    # in_dialogue_mode prevents duplicate stall directive injection — dialogue_prompt_block
    # is the single authoritative prompt section for dialogue stall notes.
    _pre_turn_dialogue_partners = [str(p).strip().lower() for p in (get_session_dialogue_partners(session) or []) if p]
    _in_dialogue_mode = bool(_pre_turn_dialogue_partners)

    if not _in_intimate_for_core and not _in_aftercare_for_core and not _in_desire_room:
        escalation_directives = game_engine.build_scene_escalation_and_consequence_directives(
            session, party, actions, ctx.story_quest, in_dialogue_mode=_in_dialogue_mode
        )
        if escalation_directives:
            directive_note += f"\n{escalation_directives}\n"

    # --- HYBRID ENCOUNTER ENGINE (5-10% chance in dangerous/non-combat locations) ---
    ambush_triggered = False
    ambush_monsters = []
    scen_key = session.get("scenario", "fantasy")
    _enc_loc = str(effective_location or session.get("current_location") or "")
    _enc_nid = str(stage_info.get("effective_node_id") or session.get("current_node_id") or "")
    _has_active_incursion_here = False
    if scenario_data.is_anomalous_incursions_scenario(scen_key) and session.get("id"):
        try:
            from mechanics.world.events.anomalous import (
                get_active_incursion_at_location,
                is_non_hostile_entity_containment_waypoint,
            )
            from mechanics.world.waypoints.core import get_active_local_quest_hooks
            _has_active_incursion_here = bool(get_active_incursion_at_location(int(session["id"]), _enc_loc, _enc_nid))
            if not _has_active_incursion_here:
                _local_q_hooks = (get_active_local_quest_hooks(int(session["id"]), _enc_loc)) or []
                _has_active_incursion_here = any(is_non_hostile_entity_containment_waypoint(w) for w in _local_q_hooks)
            if scenario_data.is_anomalous_high_school_scenario(scen_key) and not _has_active_incursion_here:
                try:
                    from mechanics.world.events.anomalous import check_or_roll_school_hours_anomalous_incident, get_dormant_after_hours_incursion_at_location
                    _day_inc = check_or_roll_school_hours_anomalous_incident(
                        int(session["id"]),
                        int(session.get("current_day", 1) or 1),
                        int(480 if session.get("current_minute") is None else session.get("current_minute")),
                    )
                    if _day_inc:
                        _has_active_incursion_here = True
                    else:
                        _dormant_inc = get_dormant_after_hours_incursion_at_location(
                            int(session["id"]),
                            _enc_loc,
                            _enc_nid,
                        )
                        if _dormant_inc and _dormant_inc.get("foreshadow_clue"):
                            directive_note += f"\n[ATMOSPHERE / FORESHADOWING]: {_dormant_inc['foreshadow_clue']}\n"
                except Exception:
                    pass
        except Exception:
            _has_active_incursion_here = False
    # --- Post-combat breathing room & peaceful-dialogue protection ---
    _turn_now = int(session.get("turn_count") or 0)
    if is_in_combat(session) and session.get("id"):
        _prev_lct = session.get("_last_combat_turn")
        _prev_lcl = session.get("_last_combat_location")
        session["_last_combat_turn"] = _turn_now
        session["_last_combat_location"] = _enc_loc
        ctx.combat.last_combat_turn = _turn_now
        ctx.combat.last_combat_location = _enc_loc
        if _prev_lct != _turn_now or _prev_lcl != _enc_loc:
            _deferred_last_combat_upd = (int(session["id"]), _turn_now, _enc_loc)
    _last_cbt_turn = ctx.combat.last_combat_turn if ctx.combat.last_combat_turn is not None else session.get("_last_combat_turn")
    _turns_since_combat = (_turn_now - int(_last_cbt_turn)) if isinstance(_last_cbt_turn, (int, float)) else 99
    _eff_last_combat_loc = ctx.combat.last_combat_location or str(session.get("_last_combat_location") or "")
    _same_room_as_last_combat = bool(
        _enc_loc and _eff_last_combat_loc.strip().lower() == _enc_loc.strip().lower()
    )
    _random_ambush_on_cooldown = _turns_since_combat <= 2
    _act_dicts = [a for a in (actions or []) if isinstance(a, dict)]
    _explicit_quest_action = any(
        a.get("quest_id") or a.get("lead_id") or "quest" in str(a.get("intent") or "").lower()
        for a in _act_dicts
    )
    _hostile_action = any(
        str(a.get("intent") or "").lower() in ("attack", "combat", "combat_action", "ability", "spell", "confront")
        or any(w in str(a.get("label") or "").lower() for w in ("attack", "confront", "ambush", "fight", "strike"))
        for a in _act_dicts
    )
    _peaceful_dialogue_action = bool(_in_dialogue_mode) and not _explicit_quest_action and not _hostile_action and all(
        str(a.get("intent") or "").lower() in ("", "dialogue", "social", "general_action", "persuade", "negotiate", "ask", "talk")
        for a in _act_dicts
    )
    _quest_spawn_on_cooldown = _same_room_as_last_combat and _turns_since_combat <= 1 and not _explicit_quest_action
    try:
        from mechanics.narrative.scene.dossier_compiler import is_safe_sanctuary_location as _is_sanctuary
        _in_safe_sanctuary = _is_sanctuary(_enc_loc)
    except Exception:
        _in_safe_sanctuary = False
    # Deterministic Predetermined Quest Encounter Spawner (Climax Boss & Lead Combat Rosters)
    if (
        not is_in_combat(session)
        and not _in_combat_sim
        and not _in_desire_room
        and not _has_active_incursion_here
        and not is_retry
        and not _in_intimate_for_core
        and not _in_aftercare_for_core
        and not _quest_spawn_on_cooldown
        and not (_in_safe_sanctuary and not _explicit_quest_action)
        and scenario_data.is_mechanic_enabled(scen_key, "tactical_combat")
        and session.get("id")
        and _enc_loc
    ):
        try:
            _completed_qids_pre = {
                str(cq) for cq in ((pre_quest_res or {}).get("completed_quests") or []) if cq
            }
            from mechanics.world.waypoints.matching import check_location_matches_waypoint as _chk_loc_match
            _enc_loc_low = _enc_loc.strip().lower()
            _q_sp_sid = int(session["id"])

            def _eval_quest_encounter_spawner() -> Optional[tuple[list[dict], dict, bool]]:
                from mechanics.narrative.quests.heat_engine import _is_v2_dossier
                from mechanics.narrative.quests.situation_evaluator import (
                    is_confrontational_action,
                    is_private_or_restricted_climax_node,
                )

                _v2_nodes_by_id: Optional[dict[str, dict]] = None
                _v2_confront_act = any(is_confrontational_action(a) for a in _act_dicts)
                _enc_nid_str = str(_enc_nid or "").strip()

                with db.UnitOfWork():
                    _q_dossiers = db.get_session_quest_dossiers(_q_sp_sid, status_stage="compiled") or []
                    for _qd in _q_dossiers:
                        _qid = str(_qd.get("quest_id") or "")
                        if not _qid or _qid in _completed_qids_pre:
                            continue
                        _q_row = db.get_quest_by_id(_q_sp_sid, _qid)
                        if not _q_row or str(_q_row.get("status") or "").lower() != "active":
                            continue
                        _climax = _qd.get("climax_spec") or {}
                        _c_loc = str(_climax.get("location") or "").strip().lower()
                        _c_target = str(_climax.get("target_npc") or "").strip().lower()
                        _talking_to_target = bool(_c_target) and any(_c_target in p or p in _c_target for p in _pre_turn_dialogue_partners)
                        _is_rush_action = any(
                            bool(a.get("rush_climax")) and str(a.get("quest_id") or "") == _qid
                            for a in _act_dicts
                        )
                        _is_v2_qd = _is_v2_dossier(_qd)
                        if _is_v2_qd:
                            if _v2_nodes_by_id is None:
                                _v2_nodes_by_id = {
                                    str(n.get("node_id") or "").strip(): n
                                    for n in (db.get_session_world_nodes(_q_sp_sid) or [])
                                    if isinstance(n, dict) and n.get("node_id")
                                }
                            _sg_v2 = _climax.get("situation_graph") if isinstance(_climax.get("situation_graph"), dict) else {}
                            _clx_sg_v2 = _sg_v2.get("climax") if isinstance(_sg_v2.get("climax"), dict) else {}
                            _c_nid_v2 = str(_clx_sg_v2.get("node_id") or _climax.get("node_id") or "").strip()
                            _culp_id_v2 = str(_clx_sg_v2.get("culprit_npc_id") or "").strip().lower()
                            _is_priv_v2 = is_private_or_restricted_climax_node(
                                _v2_nodes_by_id.get(_c_nid_v2),
                                node_id=_c_nid_v2,
                                nodes_by_id=_v2_nodes_by_id,
                                climax_spec=_climax,
                            )
                            _in_c_loc_v2 = bool(_c_loc or _c_nid_v2) and _chk_loc_match(
                                _enc_loc,
                                str(_climax.get("location") or ""),
                                session_id=_q_sp_sid,
                                current_node_id=_enc_nid_str or None,
                                target_node_id=_c_nid_v2 or None,
                            )
                            _has_explicit_target_v2 = any(
                                str(a.get("target_npc") or a.get("target_npc_id") or a.get("combat_target") or "").strip()
                                for a in _act_dicts
                            )
                            _act_targets_culp_v2 = bool(
                                (_talking_to_target and not _has_explicit_target_v2)
                                or any(
                                    (_c_target and _c_target in str(a.get("target_npc") or a.get("combat_target") or a.get("label") or "").lower())
                                    or (_culp_id_v2 and _culp_id_v2 == str(a.get("target_npc_id") or "").strip().lower())
                                    for a in _act_dicts
                                )
                            )
                            _v2_should_break = bool(
                                _is_rush_action
                                or (_in_c_loc_v2 and _is_priv_v2 and not _peaceful_dialogue_action)
                                or (_v2_confront_act and _act_targets_culp_v2)
                                or (
                                    bool(_climax.get("is_unlocked"))
                                    and _in_c_loc_v2
                                    and (
                                        any(
                                            bool(a.get("is_climax_action"))
                                            and str(a.get("quest_id") or "") == _qid
                                            for a in _act_dicts
                                        )
                                        or not _climax.get("boss_escalation_only")
                                    )
                                )
                            )
                            if not _v2_should_break:
                                continue
                            if (
                                not _climax.get("boss_defeated")
                                and isinstance(_climax.get("boss_sheet"), dict)
                            ):
                                if not _climax.get("is_unlocked"):
                                    try:
                                        from game_engine.quests.quest_turn_resolver import evaluate_nonlinear_leads_and_climax_gate as _eval_rush
                                        _eval_rush(_q_sp_sid, _qid, rush_climax=True)
                                        _qd_rushed = db.get_quest_dossier(_q_sp_sid, _qid)
                                        if _qd_rushed and isinstance(_qd_rushed.get("climax_spec"), dict):
                                            _climax = _qd_rushed["climax_spec"]
                                    except (NameError, UnboundLocalError, ImportError):
                                        raise
                                    except Exception as _rush_exc:
                                        log.warning("v2 organic sequence-break failed for %s: %s", _qid, _rush_exc, exc_info=True)
                                _boss_unit = dict(_climax["boss_sheet"])
                                try:
                                    from mechanics.narrative.scene.dossier_compiler import hydrate_boss_sheet_from_quest_blueprint
                                    _boss_unit = hydrate_boss_sheet_from_quest_blueprint(_boss_unit, _q_row)
                                except Exception:
                                    pass
                                _boss_unit["linked_quest_id"] = _qid
                                _reinf_units = []
                                for _rf in (_climax.get("reinforcements") or []):
                                    if isinstance(_rf, dict) and int(_rf.get("hp", 1) or 1) > 0:
                                        _rf_copy = dict(_rf)
                                        _rf_copy["linked_quest_id"] = _qid
                                        _reinf_units.append(_rf_copy)
                                return (
                                    [_boss_unit] + _reinf_units,
                                    {"quest_id": _qid, "is_climax_boss": True},
                                    True,
                                )
                            continue
                        _has_incomplete_main = any(
                            isinstance(_ms, dict)
                            and not _ms.get("is_climax_stage")
                            and str(_ms.get("status") or "").lower() not in ("completed", "bypassed")
                            for _ms in (_climax.get("main_stages") or [])
                        )
                        _boss_raw_cur = _climax.get("boss_sheet") if isinstance(_climax.get("boss_sheet"), dict) else {}
                        _already_rushed_climax = bool(_boss_raw_cur.get("rushed_un_nerfed"))
                        if _has_incomplete_main and not _is_rush_action and not _already_rushed_climax:
                            continue
                        _climax_escalated = bool(
                            not _climax.get("boss_escalation_only")
                            or _climax.get("escalated")
                            or _climax.get("ambush_unlocked")
                            or _hostile_action
                            or _is_rush_action
                        )
                        if (
                            _climax.get("is_unlocked")
                            and not _climax.get("boss_defeated")
                            and isinstance(_climax.get("boss_sheet"), dict)
                            and _climax_escalated
                            and not (_peaceful_dialogue_action and not _talking_to_target)
                            and _c_loc
                            and _chk_loc_match(_enc_loc, str(_climax.get("location") or ""), session_id=_q_sp_sid)
                        ):
                            if _is_rush_action:
                                try:
                                    from game_engine.quests.quest_turn_resolver import evaluate_nonlinear_leads_and_climax_gate as _eval_rush
                                    _eval_rush(_q_sp_sid, _qid, rush_climax=True)
                                    _qd_rushed = db.get_quest_dossier(_q_sp_sid, _qid)
                                    if _qd_rushed and isinstance(_qd_rushed.get("climax_spec"), dict):
                                        _climax = _qd_rushed["climax_spec"]
                                except (NameError, UnboundLocalError, ImportError):
                                    raise
                                except Exception as _rush_exc:
                                    log.warning("Climax rush evaluation failed for %s: %s", _qid, _rush_exc, exc_info=True)
                            _boss_unit = dict(_climax["boss_sheet"])
                            try:
                                from mechanics.narrative.scene.dossier_compiler import hydrate_boss_sheet_from_quest_blueprint
                                _boss_unit = hydrate_boss_sheet_from_quest_blueprint(_boss_unit, _q_row)
                            except Exception:
                                pass
                            _boss_unit["linked_quest_id"] = _qid
                            _reinf_units = []
                            for _rf in (_climax.get("reinforcements") or []):
                                if isinstance(_rf, dict) and int(_rf.get("hp", 1) or 1) > 0:
                                    _rf_copy = dict(_rf)
                                    _rf_copy["linked_quest_id"] = _qid
                                    _reinf_units.append(_rf_copy)
                            return (
                                [_boss_unit] + _reinf_units,
                                {"quest_id": _qid, "is_climax_boss": True},
                                True,
                            )
                        for _ld in (_qd.get("leads_graph") or []):
                            if not isinstance(_ld, dict):
                                continue
                            _ld_loc = str(_ld.get("target_location") or _ld.get("location") or "").strip().lower()
                            if (
                                _ld.get("encounter_roster")
                                and not _ld.get("roster_cleared")
                                and not _peaceful_dialogue_action
                                and str(_ld.get("status") or "").lower() != "completed"
                                and _ld_loc
                                and (_ld_loc in _enc_loc_low or _enc_loc_low in _ld_loc)
                            ):
                                _spawned_lead = []
                                for _le in (_ld.get("encounter_roster") or []):
                                    if isinstance(_le, dict):
                                        _le_copy = dict(_le)
                                        _le_copy.setdefault("hp", int(_le_copy.get("max_hp") or 24))
                                        _le_copy["linked_quest_id"] = _qid
                                        _spawned_lead.append(_le_copy)
                                if _spawned_lead:
                                    return (
                                        _spawned_lead,
                                        {"quest_id": _qid, "is_climax_boss": False, "lead_id": _ld.get("lead_id")},
                                        False,
                                    )
                    return None

            _q_sp_res = _eval_quest_encounter_spawner()
            if _q_sp_res is not None:
                _spawned_units, _q_enc_meta, _is_climax_enc = _q_sp_res
                session["nearby_enemies"] = _spawned_units
                session["_active_quest_encounter"] = _q_enc_meta
                ctx.combat.active_quest_encounter = _q_enc_meta
                new_partners = []
                if cast_plan is not None:
                    cast_plan.dialogue_partners = []
                _in_dialogue_mode = False
                _names = ", ".join(m["name"] for m in _spawned_units if m.get("name"))
                party_names_str = ", ".join(
                    c.get("name", "Hero")
                    for c, _ in (party or [])
                    if isinstance(c, dict) and c.get("name")
                ) or "the player"
                present_npc_names = [
                    game_engine._get_npc_name(n)
                    for n in (session.get("current_npcs") or [])
                    if game_engine._get_npc_name(n) and game_engine._get_npc_name(n).lower() != "none"
                ]
                npc_react_clause = f" and present characters ({', '.join(present_npc_names)})" if present_npc_names else ""
                if _is_climax_enc:
                    directive_note += (
                        f"\n[MANDATORY QUEST ENCOUNTER DIRECTIVE]: Predetermined quest adversaries ({_names}) confront the party! "
                        f"In `@@OUTCOME`, narrate the immediate reveal/trigger as {party_names_str} encounter(s) {_names}; "
                        f"in `@@NEXT`, stage the hostile confrontation and explicitly describe how {party_names_str}{npc_react_clause} react. "
                        f"DO NOT resolve the battle this turn; set the stage for combat!\n"
                    )
                else:
                    directive_note += (
                        f"\n[MANDATORY QUEST ENCOUNTER DIRECTIVE]: Hostile guards/adversaries ({_names}) confront the party! "
                        f"In `@@OUTCOME`, narrate the immediate trigger/discovery bringing {_names} face-to-face with {party_names_str}; "
                        f"in `@@NEXT`, stage the hostile confrontation and explicitly describe how {party_names_str}{npc_react_clause} react. "
                        f"DO NOT resolve the battle this turn; set the stage for combat!\n"
                    )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
    if (
        not is_in_combat(session)
        and not _in_combat_sim
        and not _in_desire_room
        and not _has_active_incursion_here
        and not is_retry
        and not _in_intimate_for_core
        and not _in_aftercare_for_core
        and not _random_ambush_on_cooldown
        and not _peaceful_dialogue_action
        and scenario_data.is_mechanic_enabled(scen_key, "tactical_combat")
        and (
            (scenario_data.is_anomalous_incursions_scenario(scen_key) and _turn_now > 1)
            or (not scenario_data.is_anomalous_incursions_scenario(scen_key) and not is_hub_location(_enc_loc))
        )
    ):
        from mechanics.combat.enemies import generate_balanced_encounter, should_allow_random_encounter
        _cur_min_enc = int(720 if session.get("current_minute") is None else session.get("current_minute"))
        allow_enc, enc_prob = should_allow_random_encounter(
            scen_key=scen_key,
            location_name=_enc_loc,
            location_id=_enc_nid,
            current_minute=_cur_min_enc,
            session_id=int(session.get("id") or 0),
            turn_count=_turn_now,
        )
        if allow_enc and random.random() < enc_prob:
            party_dicts = [char for char, _ in party] if party else []
            cur_chapter = int(session.get("current_chapter", 1) or 1)
            _is_tp_wp = (
                scenario_data.is_anomalous_incursions_scenario(scen_key)
                and (0 <= (_cur_min_enc % 1440) < 180)
                and any(k in f"{_enc_nid} {_enc_loc}".lower() for k in ("loc_theme_park", "loc_tp_", "theme park", "amusement resort"))
            )
            eff_chapter = cur_chapter + 1 if _is_tp_wp else cur_chapter
            new_monsters, xp_mult = generate_balanced_encounter(
                party_dicts, scen_key, _enc_loc or "area", eff_chapter,
                language=session.get("narration_language") or session.get("language", "en"),
                current_minute=_cur_min_enc,
            )
            for _m in new_monsters:
                if isinstance(_m, dict):
                    _m["is_random_encounter"] = True
                    if _is_tp_wp:
                        _m["is_witching_peak"] = True
                        _m["anomalous_loot_bonus"] = 0.20
            # Pre-inject them into session so they appear in prompt
            session["nearby_enemies"] = new_monsters
            ambush_triggered = True
            ambush_monsters = list(new_monsters)
            # Break peaceful 1-on-1 dialogue lock when an ambush interrupts the scene
            new_partners = []
            if cast_plan is not None:
                cast_plan.dialogue_partners = []
            _in_dialogue_mode = False
            names = ", ".join(m["name"] for m in new_monsters if m.get("name"))
            party_names_str = ", ".join(
                c.get("name", "Hero")
                for c, _ in (party or [])
                if isinstance(c, dict) and c.get("name")
            ) or "the player"
            present_npc_names = [
                game_engine._get_npc_name(n)
                for n in (session.get("current_npcs") or [])
                if game_engine._get_npc_name(n) and game_engine._get_npc_name(n).lower() != "none"
            ]
            npc_react_clause = (
                f" and present characters ({', '.join(present_npc_names)})"
                if present_npc_names
                else ""
            )
            directive_note += (
                f"\n[MANDATORY AMBUSH DIRECTIVE]: Enemies ({names}) have suddenly ambushed the party! "
                f"In `@@OUTCOME`, narrate the protagonist's action interrupted by the sudden strike/appearance of {names}; "
                f"in `@@NEXT`, stage the ambush threat and explicitly describe how {party_names_str}{npc_react_clause} react "
                f"(drawing weapons, shouting warnings, taking defensive stances). "
                f"DO NOT resolve the fight this turn; just spring the trap!\n"
            )



    movement_dest_str = stage_info.get("movement_dest_str") or ""
    # --- TRAVEL & TRANSIT DIRECTIVE ---

    if not is_in_combat(session):
        _origin_loc_pre = str(stage_info.get("old_location") or session.get("current_location") or "")
        _origin_z_pre = get_zone_location_name(_origin_loc_pre) if _origin_loc_pre else ""
        _origin_p_pre = get_primary_location_name(_origin_loc_pre) if _origin_loc_pre else ""
        _old_fp_pre = str(stage_info.get("old_focal_point") or "").strip()

        def _extract_dest_from_action_or_stage(act_obj: Any, act_label: str) -> tuple[str, str, str] | None:
            _cname = str(session.get("character_name") or "")
            t_loc_act = str(act_obj.get("target_location") or "").strip() if isinstance(act_obj, dict) else ""
            if not t_loc_act and isinstance(act_obj, dict):
                t_nid_act = str(act_obj.get("target_node_id") or "").strip()
                if t_nid_act and session.get("id"):
                    try:
                        t_loc_act = str(db.format_node_tiered_location(session["id"], t_nid_act) or "").strip()
                    except Exception:
                        t_loc_act = ""
            if t_loc_act:
                tz, tp, ts = parse_tiered_location(t_loc_act, scen_key, session_id=session["id"], char_name=_cname)
                if tz and tp:
                    return (tz, tp, ts or "")
            parsed_d = extract_movement_destination(act_label, session["id"], current_zone=_origin_z_pre, scen_key=scen_key)
            if parsed_d:
                return (parsed_d[0], parsed_d[1], parsed_d[2] if len(parsed_d) > 2 else "")
            if stage_info.get("is_movement") and effective_location and effective_location != _origin_loc_pre:
                tz, tp, ts = parse_tiered_location(effective_location, scen_key, session_id=session["id"], char_name=_cname)
                if tz and tp:
                    return (tz, tp, ts or "")
            return None

        _travel_dir_emitted = False
        for a in actions:
            if _travel_dir_emitted:
                break
            a_int = str(a.get("intent") or "").strip().lower() if isinstance(a, dict) else ""
            has_struct_dest = isinstance(a, dict) and bool(a.get("target_location") or a.get("target_node_id"))
            if a_int and a_int != "general_action" and not is_movement_intent(a_int) and not has_struct_dest:
                continue

            label = a.get("label", "") if isinstance(a, dict) else str(a)

            action_dest = _extract_dest_from_action_or_stage(a, label)

            if action_dest:
                _travel_dir_emitted = True

                dest_z, dest_p, dest_sub = action_dest
                movement_dest_str = f'{dest_z} \u2794 {dest_p}'

                cur_loc = _origin_loc_pre

                old_primary = _origin_p_pre

                is_crit_fail = bool(a.get("check") and getattr(a["check"], "tier", "") == "crit_fail")

                if is_crit_fail:

                    directive_note += (

                        f"\n[TRAVEL COMPLICATION DIRECTIVE]: The party attempted to travel from [{cur_loc or old_primary}] to [{dest_z} ➔ {dest_p}] but suffered a Critical Failure! "

                        f"Narrate their departure attempt and a sudden catastrophe, ambush, or hazard blocking their journey on route.\n"

                    )

                else:
                    is_gated = bool(stage_info.get("access_gate", {}).get("gated"))
                    is_blocked_exit = bool(stage_info.get("blocked_invalid_exit"))
                    if not is_gated and not is_blocked_exit:
                        traveling_companions, left_behind_patrons = game_engine.classify_scene_npcs(session, actions, old_primary=old_primary, dest_primary=dest_p)
                        comp_names = [c["name"] for c in traveling_companions if c.get("name")]
                        patron_names = [p["name"] for p in left_behind_patrons if p.get("name")]
                        comp_str = ", ".join(comp_names) if comp_names else "None (traveling solo)"

                        _is_cw = bool(getattr(cast_plan, "closed_world", False))
                        _staged_here_low = {
                            game_engine._get_npc_name(sn).strip().lower()
                            for sn in (pre_turn_stage_npcs or [])
                            if game_engine._get_npc_name(sn)
                        }
                        _filter_cw_or_staged = bool(_is_cw or pre_turn_stage_npcs)

                        # Check if action or active quest specifies a target resident / station within dest_p
                        target_station_sub = None
                        target_resident_name = None

                        facility_residents = []
                        if not _is_cw:
                            try:
                                facility_residents = db.get_school_characters_by_facility(
                                    session["id"],
                                    f"{dest_z} ➔ {dest_p}",
                                    limit=6,
                                )
                            except Exception:
                                facility_residents = []
                            if _filter_cw_or_staged and facility_residents:
                                facility_residents = [
                                    fr for fr in facility_residents
                                    if str(fr.get("name") or "").strip().lower() in _staged_here_low
                                ]

                        # 1. Check if action mentions one of the facility residents
                        for fr in facility_residents:
                            fr_nm = str(fr.get("name") or "").strip()
                            if fr_nm and _label_mentions_npc(fr_nm, label, peer_names=facility_residents):
                                fr_fac = fr.get("primary_facility") or ""
                                if fr_fac:
                                    _, _, fr_s = parse_tiered_location(fr_fac, scen_key, session_id=session["id"])
                                    if fr_s and fr_s not in ("Main Area", ""):
                                        target_station_sub = fr_s
                                        target_resident_name = fr.get("name")
                                        break

                        # 2. Check active quest sub-objectives if not found yet
                        if not target_station_sub:
                            try:
                                for sub_objs in (db.get_active_quest_sub_objectives(session["id"])):
                                    for so in sub_objs:
                                        if not so.get("completed"):
                                            t_loc = so.get("target_location", "")
                                            t_npc_raw = str(so.get("target_npc") or "").strip()
                                            t_npc_allowed = (not t_npc_raw) or (not _filter_cw_or_staged) or (t_npc_raw.lower() in _staged_here_low)
                                            if t_loc and t_npc_allowed:
                                                qz, qp, qs = parse_tiered_location(t_loc, scen_key, session_id=session["id"])
                                                if qp.lower() == dest_p.lower() and qs and qs not in ("Main Area", ""):
                                                    if not t_npc_raw or _label_mentions_npc(t_npc_raw, label):
                                                        target_station_sub = qs
                                                        target_resident_name = t_npc_raw or None
                                                        break
                                    if target_station_sub:
                                        break
                            except Exception:
                                pass

                        eff_leaf = ""
                        if effective_location and effective_location != cur_loc:
                            _raw_leaf = get_clean_leaf_location(effective_location, default="")
                            if _raw_leaf and _raw_leaf.strip().lower() != dest_p.strip().lower():
                                eff_leaf = _raw_leaf
                        loc_prompt_target = target_station_sub or eff_leaf or dest_sub
                        dest_full_str = (
                            f"{dest_z} ➔ {dest_p} ➔ {loc_prompt_target}"
                            if (loc_prompt_target and loc_prompt_target.strip().lower() != dest_p.strip().lower())
                            else f"{dest_z} ➔ {dest_p}"
                        )
                        if not loc_prompt_target:
                            loc_prompt_target = dest_p
                        orig_leaf = get_clean_leaf_location(cur_loc, default="") if cur_loc else ""
                        travel_mins = int(stage_info.get("travel_minutes_elapsed") or 0)
                        trav_ids = list(stage_info.get("route_traversed_nodes") or [])
                        route_hop_names: list[str] = []
                        if session.get("id") and len(trav_ids) >= 2:
                            try:
                                def _resolve_route_hop_names() -> list[str]:
                                    w_nodes = db.get_session_world_nodes(session["id"]) or []
                                    id_to_nm = {str(n.get("node_id") or ""): str(n.get("name") or "").strip() for n in w_nodes if isinstance(n, dict)}
                                    out_nms: list[str] = []
                                    for nid_hop in trav_ids:
                                        nm_h = id_to_nm.get(str(nid_hop), "")
                                        if nm_h and (not out_nms or out_nms[-1].lower() != nm_h.lower()):
                                            out_nms.append(nm_h)
                                    return out_nms
                                route_hop_names = _resolve_route_hop_names()
                            except Exception:
                                route_hop_names = []
                        same_primary = bool(old_primary and dest_p and old_primary.strip().lower() == dest_p.strip().lower())
                        origin_spot_clause = f" (starting spot: {_old_fp_pre})" if _old_fp_pre else ""
                        route_clause = (
                            " ➔ ".join(route_hop_names[:6])
                            if len(route_hop_names) >= 2
                            else f"{old_primary or cur_loc} ➔ {dest_p}"
                        )
                        time_clause = f" (~{travel_mins} min transit)" if travel_mins > 0 else ""
                        if not same_primary or travel_mins >= 5:
                            directive_note += (
                                f"\n[TRAVEL DEPARTURE, TRANSIT & ARRIVAL DIRECTIVE]:\n"
                                f"- Departure Origin: '{cur_loc or old_primary}'{origin_spot_clause}.\n"
                                f"- Transit Path: {route_clause}{time_clause}.\n"
                                f"- Arrival Destination: '{dest_full_str}'.\n"
                                f"- `@@OUTCOME` (Result Narration — DEPARTURE & TRANSIT): Begin in '{cur_loc or old_primary}' and explicitly narrate how the protagonist wraps up or steps away from that location, exits {old_primary or 'the prior site'}, and travels the route toward {dest_p}. Do NOT start `@@OUTCOME` already inside '{loc_prompt_target}'.\n"
                                f"- `@@NEXT` (Scene Continuation — ARRIVAL): Depict crossing the threshold into '{dest_full_str}', establishing the destination's props and atmosphere and encountering ONLY the characters in `PRESENT CHARACTERS IN IMMEDIATE SCENE`.\n"
                            )
                        else:
                            directive_note += (
                                f"\n[LOCAL TRANSITION — LEAVING & ENTERING DIRECTIVE]:\n"
                                f"- Origin Room: '{orig_leaf or cur_loc}'{origin_spot_clause} -> Destination Room: '{loc_prompt_target}' inside {dest_p}.\n"
                                f"- `@@OUTCOME` (Result Narration — LEAVING & WALKING OVER): Narrate stepping away from '{orig_leaf or cur_loc}', leaving the room, and moving through {dest_p} to reach '{loc_prompt_target}'.\n"
                                f"- `@@NEXT` (Scene Continuation — ENTRY): Depict entering '{dest_full_str}' and interacting with the immediate room and ONLY characters in `PRESENT CHARACTERS IN IMMEDIATE SCENE`.\n"
                            )
                        if target_resident_name and target_station_sub:
                            directive_note += f"- Target Resident: {target_resident_name} is stationed at {target_station_sub}.\n"
                        directive_note += f"- Companions traveling with the party: {comp_str}.\n"

                        if patron_names:
                            patron_str = ", ".join(patron_names)
                            directive_note += (
                                f"- Patrons left behind at {old_primary} (DO NOT NARRATE OR DEPICT IN THIS SCENE): {patron_str}.\n"
                            )
                        _arrival_cast_emitted = bool(_is_cw or pre_turn_stage_npcs)
                        if _arrival_cast_emitted:
                            staged_names_csv = ", ".join(
                                game_engine._get_npc_name(sn)
                                for sn in (pre_turn_stage_npcs or [])
                                if game_engine._get_npc_name(sn)
                            ) or "None (Empty room)"
                            directive_note += (
                                f"- Arrival Room Cast (Authoritative): ONLY depict {staged_names_csv} inside '{dest_full_str}' on arrival. "
                                f"Do NOT invent new named locals or pull off-room facility occupants into the scene.\n"
                            )
                        else:
                            directive_note += f"- Local environment: Introduce or focus on local NPCs native to {dest_p}.\n"

                        if facility_residents:
                            resident_lines = []
                            for fr in facility_residents:
                                fr_name = fr.get("name")
                                fr_role = fr.get("role") or ""
                                fr_gender = fr.get("gender") or ""
                                fr_fac = fr.get("primary_facility") or ""
                                _, _, fr_s = parse_tiered_location(fr_fac, scen_key, session_id=session["id"]) if fr_fac else ("", "", "")
                                station_txt = f" @ {fr_s}" if fr_s and fr_s not in ("Main Area", "") else ""
                                gender_txt = f", {fr_gender}" if fr_gender else ""
                                resident_lines.append(f"  * {fr_name} ({fr_role}{gender_txt}){station_txt}")
                            if resident_lines:
                                if _arrival_cast_emitted:
                                    directive_note += (
                                        f"- Staged Facility Occupants present at {dest_full_str}:\n"
                                        + "\n".join(resident_lines) + "\n"
                                    )
                                else:
                                    directive_note += (
                                        f"- Optional Local Facility Directory for {dest_p} (off-room unless introduced):\n"
                                        + "\n".join(resident_lines) + "\n"
                                    )



                    # Check for pending phone appointments at this arrival destination

                    try:

                        from mechanics.world.waypoints import check_location_matches_waypoint

                        dest_full = f"{dest_z} ➔ {dest_p}"

                        pending_appts = ctx.pending_appointments

                        for appt in pending_appts:

                            appt_loc = appt.get("rendezvous_location", "")

                            npc_name = appt.get("npc_name", "")

                            if appt_loc and npc_name and check_location_matches_waypoint(dest_full, appt_loc):

                                directive_note += (

                                    f"\n[MANDATORY MEETUP RENDEZVOUS ON ARRIVAL ({npc_name})]:\n"

                                    f"- {npc_name} agreed via DM to meet here at {appt_loc} and is actively waiting for the player.\n"

                                    f"- This is a PRIVATE meeting/rendezvous between the player and {npc_name}. Uninvited peers or classmates from prior locations (such as homeroom or hallways) are NOT present and must NOT be mentioned in this scene.\n"

                                    f"- In `@@OUTCOME`, narrate arriving at the rendezvous spot; in `@@NEXT`, narrate {npc_name}'s presence and greeting.\n"

                                    f"- You MUST depict {npc_name} physically present in the scene and generate direct conversational choices with {npc_name} in `@@CHOICES` (emit `cast: engage | {npc_name} | meetup` in `@@META` if initiating dialogue).\n"

                                    f"- Ensure the scene reflects the rendezvous area (e.g. '{appt_loc}').\n"

                                )

                    except Exception:

                        pass

                break



    session_for_phys = dict(session)
    if stage_info.get("is_movement"):
        session_for_phys["current_location"] = effective_location
        session_for_phys["current_npcs"] = pre_turn_stage_npcs
    # Pre-turn deterministic player posture/gear/accessory preview so Z3 sees the new state immediately
    try:
        import copy as _copy_pt
        from mechanics.characters.physical_state import (
            find_player_actor_key as _pt_find_player_actor_key,
            resolve_gear_and_garment_action as _pt_resolve_gear_action,
            resolve_posture_shift_from_action as _pt_resolve_posture_shift,
        )
        from game_engine.state.helpers import is_check_success as _pt_chk_ok

        _pt_raw_phys = session_for_phys.get("physical_state")
        if isinstance(_pt_raw_phys, dict) and isinstance(_pt_raw_phys.get("actors"), dict) and actions:
            _pt_phys = _copy_pt.deepcopy(_pt_raw_phys)
            _pt_pk = _pt_find_player_actor_key(_pt_phys["actors"], party=party, session_id=int(session.get("id") or 0))
            if _pt_pk and isinstance(_pt_phys["actors"].get(_pt_pk), dict):
                _pt_pact = _pt_phys["actors"][_pt_pk]
                _pt_cloth = _pt_pact.setdefault("clothing", {})
                _pt_canon = _pt_pact.get("canonical_outfit") if isinstance(_pt_pact.get("canonical_outfit"), dict) else {}
                _pt_inv = (party[0][1] if (party and isinstance(party[0], (tuple, list)) and len(party[0]) > 1) else [])
                _pt_wpn_parts = [
                    str(it.get("name")).strip()
                    for it in (_pt_inv or [])
                    if isinstance(it, dict)
                    and ("equipped" not in it or bool(it.get("equipped")))
                    and it.get("slot") in ("Main Weapon", "Weapon", "Mainhand", "Main Hand", "Off-Hand Weapon", "Shield", "Offhand", "Off-hand", "Off Hand")
                    and it.get("name")
                ]
                _pt_eq_wpn = " & ".join(_pt_wpn_parts) if _pt_wpn_parts else None
                _pt_mutated = False
                for _pa in actions:
                    if not isinstance(_pa, dict):
                        continue
                    if _pa.get("success") is False or not _pt_chk_ok(_pa.get("check"), default_if_none=True):
                        continue
                    _pa_txt = str(_pa.get("custom_action_text") or _pa.get("label") or _pa.get("action") or _pa.get("text") or "").strip()
                    _pt_ps = _pt_resolve_posture_shift(
                        _pa_txt,
                        is_stealth=bool(_pa.get("is_stealth") or str(_pa.get("stance") or "").lower() == "stealth"),
                    )
                    if _pt_ps is not None:
                        _pt_pact["posture"] = _pt_ps[1]
                        _pt_mutated = True
                    _pt_gg = _pt_resolve_gear_action(
                        _pa_txt,
                        current_holding=str(_pt_pact.get("holding") or ""),
                        clothing=_pt_cloth,
                        canonical_outfit=_pt_canon,
                        equipped_weapon=_pt_eq_wpn,
                    )
                    for _gk, _gv in _pt_gg["clothing_updates"].items():
                        _pt_cloth[_gk] = _gv
                        _pt_mutated = True
                    if _pt_gg["holding"] is not None:
                        _pt_pact["holding"] = _pt_gg["holding"]
                        _pt_mutated = True
                if _pt_mutated:
                    session_for_phys["physical_state"] = _pt_phys
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    phys_prompt_block = build_physical_prompt_block(
        session_for_phys, party,
        is_combat=is_in_combat(session),
        is_nsfw=is_nsfw_scenario(session.get("scenario")),
        actions=actions
    )




    scene_loc = effective_location if effective_location else session.get('current_location', '')
    scene_npcs_for_prompt = pre_turn_stage_npcs if (stage_info.get("is_movement") or pre_turn_stage_npcs) else session.get('current_npcs', [])
    from game_engine.turn.generation import extract_deterministic_recall_query

    def _pre_prompt_read_bundle() -> tuple:
        sid_val = session.get("id")
        _seeded_locs_pre_read = False
        if sid_val:
            from mechanics.world.locations import is_location_engine_enabled, ensure_session_locations_seeded
            if is_location_engine_enabled(scen_key):
                _lead_nm_seed = (
                    party[0][0].get("name", "")
                    if (party and isinstance(party[0], (tuple, list)) and isinstance(party[0][0], dict))
                    else ""
                )
                _changes_before_seed: int | None = None
                if db.is_in_uow():
                    with db.get_conn() as _seed_conn:
                        _changes_before_seed = _seed_conn.total_changes
                ensure_session_locations_seeded(sid_val, scen_key, char_name=_lead_nm_seed)
                _seed_mutated_graph = True
                if _changes_before_seed is not None and db.is_in_uow():
                    with db.get_conn() as _seed_conn:
                        _seed_mutated_graph = _seed_conn.total_changes != _changes_before_seed
                _seeded_locs_pre_read = True
                if ctx is not None and _seed_mutated_graph:
                    ctx.invalidate("spatial_graph")

        uow_cm = db.ReadUnitOfWork() if sid_val else nullcontext()
        with uow_cm:
            dlg_blk = _build_dialogue_prompt_block(session, ctx, new_partners, party, actions)
            if sid_val:
                try:
                    c_day, c_min, _ = db.get_session_time(sid_val)
                except Exception:
                    c_day, c_min = int(session.get("current_day", 1) or 1), int(480 if session.get("current_minute") is None else session.get("current_minute"))
            else:
                c_day, c_min = int(session.get("current_day", 1) or 1), int(480 if session.get("current_minute") is None else session.get("current_minute"))

            w_bundle = dict(ctx.world_bundle) if sid_val else game_engine._load_known_world(sid_val, seed_factions=False)
            w_bundle["session"] = session
            w_bundle["_ctx"] = ctx
            r_scene_ctx = game_engine._scene_context_text(
                sid_val,
                scene_loc,
                scene_npcs_for_prompt,
                4,
                hist_text,
                w_bundle,
                ensure_locations_seeded=(not _seeded_locs_pre_read),
                static_only=True,
            )
            wp_blk = ""
            cb_blk = ""
            fow_blk = ""
            if not _in_intimate_for_core and not _in_aftercare_for_core and not _in_desire_room:
                wp_blk, cb_blk = game_engine._quest_board_parts(
                    sid_val,
                    scene_loc,
                    movement_dest_str,
                    session=session,
                )
                fow_blk = game_engine.build_fog_of_war_quest_prompt_block(
                    sid_val,
                    session,
                    bool(_in_intimate_for_core),
                )

            recall_hits: list[str] = []
            for a in (actions or []):
                if isinstance(a, dict) and a.get("active_recall"):
                    recall_hits.extend(a["active_recall"])
                elif isinstance(a, dict) and sid_val:
                    recall_q = extract_deterministic_recall_query(a.get("label", ""), session_id=sid_val)
                    if recall_q:
                        try:
                            det_recalls = db.active_recall_search(sid_val, recall_q)
                            if det_recalls:
                                a["active_recall"] = det_recalls
                                recall_hits.extend(det_recalls)
                        except Exception:
                            pass

            we_snap_res = (
                ctx.world_stage.world_events_snapshot
                if ctx.world_stage.world_events_snapshot
                else session.get("_world_events_snapshot")
            )
            if not we_snap_res and session.get("_world_events_snapshot") is None and sid_val:
                try:
                    we_snap_res = db.get_world_events_snapshot(int(sid_val))
                    if isinstance(we_snap_res, dict):
                        ctx.world_stage.world_events_snapshot = we_snap_res
                except Exception:
                    we_snap_res = None

            c_node_cal = None
            c_realm_cal = ""
            c_stasis_cal = False
            if sid_val:
                eff_nid_cal = str(stage_info.get("effective_node_id") or session.get("current_node_id") or "").strip()
                if eff_nid_cal:
                    try:
                        c_node_cal = db.get_world_node(int(sid_val), eff_nid_cal)
                        from mechanics.world.locations.realms import get_node_realm, get_node_realm_id, get_realm_rules
                        r_node_cal = get_node_realm(int(sid_val), eff_nid_cal)
                        c_realm_cal = str(
                            (r_node_cal or {}).get("realm_id")
                            or get_node_realm_id(int(sid_val), eff_nid_cal)
                            or ""
                        )
                        if r_node_cal is not None:
                            c_stasis_cal = float(get_realm_rules(r_node_cal).get("time_scale", 1.0) or 0.0) <= 0.0
                    except (NameError, UnboundLocalError, ImportError):
                        raise
                    except Exception:
                        c_node_cal = None
                        c_realm_cal = ""
                        c_stasis_cal = False

            c_contacts_cal: list[dict] = []
            c_ties_cal: list[dict] = []
            c_nodes_cal: list[dict] = []
            if sid_val:
                try:
                    c_contacts_cal = db.get_contacts(int(sid_val), resolve_relations=False, ensure_scene=False) or []
                    c_ties_cal = db.get_session_active_social_ties(int(sid_val)) or []
                    if not c_stasis_cal:
                        c_nodes_cal = db.get_session_world_nodes(int(sid_val)) or []
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    c_contacts_cal = []
                    c_ties_cal = []
                    c_nodes_cal = []

            return dlg_blk, c_day, c_min, w_bundle, r_scene_ctx, wp_blk, cb_blk, fow_blk, recall_hits, we_snap_res, c_node_cal, c_realm_cal, c_stasis_cal, c_contacts_cal, c_ties_cal, c_nodes_cal

    (
        dialogue_prompt_block,
        curr_day,
        curr_min,
        world_bundle,
        raw_scene_ctx,
        wp_block,
        caseboard_block,
        fow_dossier_block,
        active_recall_blocks,
        _we_snap,
        _curr_node_cal,
        _curr_realm_cal,
        _curr_stasis_cal,
        _cal_contacts,
        _cal_ties,
        _cal_nodes,
    ) = _pre_prompt_read_bundle()

    _staged_clk = (
        _pre_turn_sleep_info
        if isinstance(_pre_turn_sleep_info, dict)
        else (_pre_turn_time_info if isinstance(_pre_turn_time_info, dict) else None)
    )
    eff_cal_day = (
        int(_staged_clk["new_day"])
        if (_staged_clk and _staged_clk.get("new_day") is not None)
        else int(curr_day or session.get("current_day") or 1)
    )
    eff_cal_min = (
        int(_staged_clk["new_minute"])
        if (_staged_clk and _staged_clk.get("new_minute") is not None)
        else int(480 if curr_min is None else curr_min)
    )
    from mechanics.system.calendar_context import (
        build_seasonal_turn_prose_cue,
        build_session_festival_callback_cues,
        has_child_npc_in_scene,
        resolve_session_festival_context,
        resolve_session_seasonal_mechanics_context,
        sync_scene_outdoor_wetness,
    )
    from mechanics.world.calendar import (
        build_birthday_keepsake_gift,
        is_safe_zone_for_birthday_dropby,
        make_player_birthday_award_key,
        parse_calendar_state,
        select_birthday_dropby_contact,
    )
    from mechanics.world.calendar.seasonal_modifiers import sanitize_seasonal_prose
    _cal_slen = normalize_season_length(session.get("season_length"))
    _cal_state = (
        session.get("calendar_state")
        if isinstance(session.get("calendar_state"), dict)
        else session.get("calendar_state_json")
    )
    _eff_cal_indoor = is_scene_sheltered_or_indoor(
        session,
        current_node=_curr_node_cal if isinstance(_curr_node_cal, dict) else session.get("current_world_node"),
        location=str(scene_loc or session.get("current_location") or ""),
        realm_id=_curr_realm_cal,
    )
    _cal_lang = str(session.get("narration_language") or session.get("language") or "en")
    _eff_cal_weather = resolve_current_weather(
        int(session_id_val or 0),
        eff_cal_day,
        eff_cal_min,
        season_length=_cal_slen,
        calendar_state=_cal_state,
        scenario_key=scen_key,
        realm_id=_curr_realm_cal,
        is_temporal_stasis=_curr_stasis_cal,
        is_indoor=_eff_cal_indoor,
        lang=_cal_lang,
    )
    _has_child_block_cal = any(
        isinstance(a, dict) and a.get("_child_romance_blocked")
        for a in (actions or [])
    )
    _scene_npcs_cal = (
        list(cast_plan.present_npcs)
        if (cast_plan is not None and getattr(cast_plan, "present_npcs", None))
        else list(session.get("current_npcs") or [])
    )
    _strip_nsfw_cal = _has_child_block_cal or has_child_npc_in_scene(
        _scene_npcs_cal,
        contacts=_cal_contacts,
        scen_key=scen_key,
    )
    _party_chars_cal = [
        p[0] if isinstance(p, (tuple, list)) and isinstance(p[0], dict) else p
        for p in (party or ())
        if (isinstance(p, (tuple, list)) and p and isinstance(p[0], dict)) or isinstance(p, dict)
    ]
    _fest_ctx = resolve_session_festival_context(
        int(session_id_val or 0),
        session,
        current_day=eff_cal_day,
        lang=_cal_lang,
        nodes=_cal_nodes,
        contacts=_cal_contacts,
        characters=_party_chars_cal,
        strip_nsfw=_strip_nsfw_cal,
        include_birthdays=True,
        include_player_birthdays=True,
        is_temporal_stasis=_curr_stasis_cal,
        calendar_state=_cal_state,
    )
    _eff_cal_date = _fest_ctx["calendar_date"]
    _fest_bundle = _fest_ctx.get("festival_bundle") or {}
    _active_bdays = _fest_ctx.get("active_birthdays") or []
    _active_player_bdays = _fest_ctx.get("active_player_birthdays") or []
    _festival_callback_cues = build_session_festival_callback_cues(
        int(session_id_val or 0),
        _cal_state,
        _eff_cal_date,
        _fest_bundle,
        contacts=_cal_contacts,
        person_ties=_cal_ties,
        lang=_cal_lang,
        is_temporal_stasis=_curr_stasis_cal,
    )
    _cal_trans = detect_calendar_and_weather_transitions(
        _eff_cal_date,
        _eff_cal_weather,
        _cal_state,
        active_festivals=_fest_bundle,
        active_birthdays=_active_bdays,
        active_player_birthdays=_active_player_bdays,
        lang=_cal_lang,
    )
    _cal_transition_cue = str(_cal_trans.get("llm_transition_cue") or "").strip()
    _pending_cal_last_obs = _cal_trans.get("next_last_observed")
    _pending_season_toast = _cal_trans.get("arrival_toast")
    _pending_disc_omens = list(_cal_trans.get("newly_discovered_omens") or [])
    _is_silent_p2_seed = bool(_cal_trans.get("is_silent_phase2_seed"))
    _visible_fest_ids = sorted(
        str(ev["id"])
        for ev in (_fest_bundle.get("all_events") or ())
        if isinstance(ev, dict)
        and ev.get("kind") in ("landmark", "occult")
        and not ev.get("is_masked_omen")
        and str(ev.get("id") or "").strip()
    )
    _active_w_dict = _eff_cal_weather.get("active") if isinstance(_eff_cal_weather, dict) else {}
    _active_front_dict = _eff_cal_weather.get("active_front") if isinstance(_eff_cal_weather, dict) else None
    _active_front_epoch_id = str((_active_front_dict or {}).get("id") or "")
    _bday_epoch_ids = sorted(
        {
            str(b.get("npc_key") or b.get("name") or "").strip().lower()
            for b in (_active_bdays or ())
            if isinstance(b, dict) and str(b.get("npc_key") or b.get("name") or "").strip()
        }
        | {
            f"p_{int(pb.get('user_id') or 0)}"
            for pb in (_active_player_bdays or ())
            if isinstance(pb, dict) and int(pb.get("user_id") or 0) > 0
        }
    )
    _weather_epoch_key = (
        f"{_eff_cal_date.get('season', 'spring')}|"
        f"{(_active_w_dict or {}).get('archetype', 'clear')}|"
        f"{_active_front_epoch_id}|"
        f"{1 if _curr_stasis_cal else 0}|"
        f"{','.join(_visible_fest_ids)}|"
        f"{int(eff_cal_day or 1)}|"
        f"{','.join(_bday_epoch_ids)}"
    )
    _sess_for_time = dict(session) if isinstance(session, dict) else {}
    _sess_for_time["current_location"] = scene_loc
    _sess_for_time["current_day"] = eff_cal_day
    _sess_for_time["current_minute"] = eff_cal_min
    if isinstance(_curr_node_cal, dict):
        _sess_for_time["current_world_node"] = _curr_node_cal
        if _curr_node_cal.get("node_id"):
            _sess_for_time["current_node_id"] = _curr_node_cal["node_id"]
    if _curr_realm_cal:
        _sess_for_time["active_realm_id"] = _curr_realm_cal
    _pre_wet_phys: dict[str, Any] | None = None
    from game_engine.prompts.prompt_layout import is_turn_in_stealth

    _eff_in_combat = bool(is_in_combat(session) or ambush_triggered)
    _eff_in_stealth = is_turn_in_stealth(session, actions)
    if _eff_in_combat:
        _eff_scene_mode = "combat"
        if not budget.is_combat():
            from mechanics.system.memory.budget import DynamicTokenBudget
            budget = DynamicTokenBudget.from_session(session, party, actions, mode_override="combat")
    elif _in_intimate_for_core:
        _eff_scene_mode = "nsfw_intimate"
    elif new_partners:
        _eff_scene_mode = "dialogue"
    else:
        _eff_scene_mode = (
            budget.mode.value if hasattr(budget.mode, "value") else str(budget.mode or "exploration")
        )
    _eff_cal_sensory = str(
        ((_eff_cal_weather or {}).get("active") or {}).get("llm_indoor_cue" if _eff_cal_indoor else "llm_outdoor_cue")
        or ""
    ).strip()
    _seasonal_cue_parts: list[str] = []
    _seen_seasonal_low: set[str] = set()
    with (db.ReadUnitOfWork() if session_id_val else nullcontext()):
        if session_id_val:
            try:
                _wet_res = sync_scene_outdoor_wetness(
                    int(session_id_val),
                    _sess_for_time,
                    party=party,
                    present_npcs=_scene_npcs_cal,
                    weather_payload=_eff_cal_weather,
                    is_indoor=_eff_cal_indoor,
                    in_combat=_eff_in_combat,
                    persist_db=False,
                    nodes=_cal_nodes,
                )
                if isinstance(_wet_res, dict) and isinstance(_wet_res.get("physical_state"), dict):
                    _pre_wet_phys = _wet_res["physical_state"]
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _wet_err:
                log.debug("Pre-turn outdoor wetness sync skipped: %s", _wet_err)

        _sc_pre: dict[str, Any] = {}
        try:
            _sc_pre = resolve_session_seasonal_mechanics_context(
                int(session_id_val or 0),
                _sess_for_time,
                party=party,
                present_npcs=_scene_npcs_cal,
                weather_payload=_eff_cal_weather,
                festival_ctx=_fest_ctx,
                is_indoor=_eff_cal_indoor,
                in_combat=_eff_in_combat,
                in_stealth=_eff_in_stealth,
                ambush_triggered=bool(ambush_triggered),
                physical_state=_pre_wet_phys,
                contacts=_cal_contacts,
                nodes=_cal_nodes,
                lang=_cal_lang,
            )
            _phys_pre_src = (
                _pre_wet_phys
                if isinstance(_pre_wet_phys, dict)
                else (_sc_pre.get("physical_state") if isinstance(_sc_pre.get("physical_state"), dict) else None)
            )
            if not (isinstance(_phys_pre_src, dict) and isinstance(_phys_pre_src.get("actors"), dict)) and session_id_val:
                _phys_pre_src = db.get_session_physical_state(int(session_id_val)) or {}
            _shared_cue = build_seasonal_turn_prose_cue(
                _sc_pre,
                scene_npcs=list(_scene_npcs_cal or ()),
                physical_state=_phys_pre_src if isinstance(_phys_pre_src, dict) else None,
                sensory_cue=_eff_cal_sensory,
            )
            if _shared_cue:
                _seasonal_cue_parts.append(_shared_cue)
                _seen_seasonal_low.add(_shared_cue.lower())
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as _sc_err:
            log.debug("Pre-turn seasonal context skipped: %s", _sc_err)
    _pending_birthday_gifts: list[dict[str, Any]] = []
    if (
        not is_retry
        and not _curr_stasis_cal
        and not _eff_in_combat
        and not _in_intimate_for_core
        and not _in_aftercare_for_core
        and not _in_desire_room
        and _active_player_bdays
    ):
        _parsed_cal_state_bday = parse_calendar_state(_cal_state)
        _bday_awarded_map = (
            _parsed_cal_state_bday.get("player_birthday_awarded")
            if isinstance(_parsed_cal_state_bday.get("player_birthday_awarded"), dict)
            else {}
        )
        _curr_yr_bday = max(1, int(_eff_cal_date.get("year") or 1))
        _safe_zone_ok = is_safe_zone_for_birthday_dropby(
            _curr_node_cal if isinstance(_curr_node_cal, dict) else session.get("current_world_node"),
            str(scene_loc or session.get("current_location") or ""),
            in_combat=_eff_in_combat,
            is_temporal_stasis=_curr_stasis_cal,
            active_events=_we_snap,
        )
        if _safe_zone_ok:
            _dropby_contact = select_birthday_dropby_contact(
                _cal_contacts,
                player_household_id=_fest_ctx.get("player_household_id"),
                person_ties=_cal_ties,
            )
            if isinstance(_dropby_contact, dict):
                _giver_name = str(_dropby_contact.get("display_name") or _dropby_contact.get("name") or "").strip()
                if _giver_name:
                    _unclaimed_pbs = [
                        pb
                        for pb in _active_player_bdays
                        if isinstance(pb, dict)
                        and int(pb.get("user_id") or 0) > 0
                        and make_player_birthday_award_key(_curr_yr_bday, int(pb.get("user_id") or 0), "gift") not in _bday_awarded_map
                    ]
                    if _unclaimed_pbs:
                        # Ensure the close contact is staged into the safe-zone scene if presence did not already include them
                        _giver_low = _giver_name.lower()
                        _already_in_scene = any(
                            game_engine._get_npc_name(sn).strip().lower() == _giver_low
                            for sn in (scene_npcs_for_prompt or ())
                        )
                        if not _already_in_scene:
                            _staged_dropby_npc = {
                                "name": _giver_name,
                                "npc_key": str(_dropby_contact.get("npc_id") or _dropby_contact.get("npc_key") or _giver_name),
                                "npc_id": str(_dropby_contact.get("npc_id") or ""),
                                "role": str(_dropby_contact.get("role") or "Close Friend"),
                                "is_birthday_dropby": True,
                            }
                            if isinstance(scene_npcs_for_prompt, list):
                                scene_npcs_for_prompt.append(_staged_dropby_npc)
                            if isinstance(_scene_npcs_cal, list):
                                _scene_npcs_cal.append(_staged_dropby_npc)
                        for _pb_row in _unclaimed_pbs:
                            _pb_uid = int(_pb_row.get("user_id") or 0)
                            _pb_cid = int(_pb_row.get("character_id") or 0)
                            _pb_cname = str(_pb_row.get("name") or "Traveler").strip() or "Traveler"
                            _pb_aw_k = make_player_birthday_award_key(_curr_yr_bday, _pb_uid, "gift")
                            _pb_gift = build_birthday_keepsake_gift(
                                scen_key,
                                _giver_name,
                                year=_curr_yr_bday,
                                user_id=_pb_uid,
                                lang=_cal_lang,
                            )
                            _pending_birthday_gifts.append(
                                {
                                    "user_id": _pb_uid,
                                    "character_id": _pb_cid,
                                    "award_key": _pb_aw_k,
                                    "year": _curr_yr_bday,
                                    "total_day": int(eff_cal_day or 1),
                                    "giver_name": _giver_name,
                                    "gift": _pb_gift,
                                }
                            )
                            _pb_cue = sanitize_seasonal_prose(
                                f"{_giver_name} stops by to congratulate {_pb_cname} and leaves a thoughtful birthday keepsake ({_pb_gift['name']})."
                            )
                            if _pb_cue and _pb_cue.lower() not in _seen_seasonal_low:
                                _seasonal_cue_parts.append(_pb_cue)
                                _seen_seasonal_low.add(_pb_cue.lower())

    if _pre_turn_weather_travel_cue and not _curr_stasis_cal:
        _clean_wt_cue = sanitize_seasonal_prose(_pre_turn_weather_travel_cue)
        if _clean_wt_cue and _clean_wt_cue.lower() not in _seen_seasonal_low:
            _seasonal_cue_parts.append(_clean_wt_cue)
            _seen_seasonal_low.add(_clean_wt_cue.lower())
    _seasonal_turn_cue = sanitize_seasonal_prose(" ".join(_seasonal_cue_parts)) if _seasonal_cue_parts else ""

    time_prompt_block = format_llm_time_context(
        eff_cal_day,
        eff_cal_min,
        scen_key,
        session=_sess_for_time,
        calendar_date=_eff_cal_date,
        weather_state=_eff_cal_weather,
        is_indoor=_eff_cal_indoor,
        transition_cue="",
        active_festivals=_fest_bundle,
        active_birthdays=_active_bdays,
        active_player_birthdays=_active_player_bdays,
        festival_callback_cues=_festival_callback_cues,
        has_child_romance_block=_strip_nsfw_cal,
        scene_mode=_eff_scene_mode,
        lang=_cal_lang,
    )

    _hist_tail_pre = list(session.get("history") or [])[-1:] if isinstance(session, dict) else []
    _last_turn_summary = (
        game_engine._history_text(_hist_tail_pre, session_id=session_id_val)
        if _hist_tail_pre
        else ""
    )

    _pre_meta_cal = session.get("_pre_turn_social_meta") if isinstance(session, dict) else None
    if isinstance(_pre_meta_cal, dict):
        if isinstance(_eff_cal_weather, dict):
            _cal_w_active = _eff_cal_weather.get("active") if isinstance(_eff_cal_weather.get("active"), dict) else {}
            _cal_w_arch = str(_cal_w_active.get("archetype") or _eff_cal_weather.get("archetype") or "").strip()
            if _cal_w_arch:
                _pre_meta_cal["weather_archetype"] = _cal_w_arch
        if isinstance(_eff_cal_date, dict) and _eff_cal_date.get("season"):
            _pre_meta_cal["season"] = str(_eff_cal_date["season"])
        _fest_items = (
            (_fest_bundle.get("landmarks") or [])
            if isinstance(_fest_bundle, dict)
            else (_fest_bundle if isinstance(_fest_bundle, (list, tuple)) else [])
        )
        if _fest_items:
            _pre_meta_cal["active_festival_titles"] = [
                str(f.get("title") or f.get("name") or "").strip()
                for f in _fest_items
                if isinstance(f, dict) and str(f.get("title") or f.get("name") or "").strip()
            ]
            _pre_meta_cal["active_festival_keys"] = [
                str(f.get("id") or f.get("festival_key") or f.get("key") or "").strip()
                for f in _fest_items
                if isinstance(f, dict) and str(f.get("id") or f.get("festival_key") or f.get("key") or "").strip()
            ]

    _precomputed_dep_bundle = None
    if (new_partners or has_exited_convo) and not _in_intimate_for_core and not _in_desire_room and not is_in_combat(session):
        try:
            from mechanics.social.conversation.conversation_choices import (
                build_conversation_prompt_directive,
                evaluate_conversation_departure_turn,
            )
            from mechanics.social.conversation import deck as _core_deck

            _dep_eval = evaluate_conversation_departure_turn(
                session=session,
                actions=actions,
                new_partners=new_partners,
                has_exited_convo=has_exited_convo,
                party=party,
                stage_info=stage_info,
                pre_turn_partners=_pre_turn_dialogue_partners_raw,
            )
            _dep_dir_note = str(_dep_eval.get("directive_note") or "")
            _dep_list = list(_dep_eval.get("departing_for_schedule") or [])
            _active_p = list(_dep_eval.get("active_partners") or [])
            _dep_profiles = _dep_eval.get("partner_profiles") or {}
            _dep_cue_lines = [
                _ln.strip()
                for _ln in _dep_dir_note.splitlines()
                if any(
                    _tag in _ln
                    for _tag in (
                        "[STAY EXTENSION ENDED",
                        "[URGENT SCHEDULE DEPARTURE",
                        "[SCHEDULE DEPARTURE",
                    )
                )
            ]
            if _dep_cue_lines:
                _pre_meta_dep = session.setdefault("_pre_turn_social_meta", {})
                if isinstance(_pre_meta_dep, dict):
                    _existing_dep_dirs = list(_pre_meta_dep.get("_social_departure_directives") or ())
                    for _dl in _dep_cue_lines:
                        if _dl not in _existing_dep_dirs:
                            _existing_dep_dirs.append(_dl)
                    _pre_meta_dep["_social_departure_directives"] = _existing_dep_dirs
            if cast_plan is not None:
                cast_plan.dialogue_partners = [
                    p for p in cast_plan.dialogue_partners
                    if any(p.strip().lower() == np.strip().lower() for np in _active_p)
                ]
                for _dep_rec in _dep_list:
                    _dep_nm = str(_dep_rec.get("name") or "").strip()
                    if _dep_nm and _dep_nm not in cast_plan.departing_npcs:
                        cast_plan.departing_npcs.append(_dep_nm)
            if _active_p:
                if isinstance(session.get("_dealt_social_seeds"), list) and session.get("_dealt_social_seeds"):
                    _valid_np_low = {str(np).strip().lower() for np in _active_p if str(np).strip()}
                    _kept_seeds = [
                        s for s in session["_dealt_social_seeds"]
                        if isinstance(s, dict) and str(s.get("target_npc") or "").strip().lower() in _valid_np_low
                    ]
                    if not _kept_seeds:
                        try:
                            _kept_seeds = _core_deck.deal_social_deck_seeds(
                                session=session,
                                partners=_active_p,
                                party=party,
                                current_npcs=session.get("pre_turn_stage_npcs") or session.get("current_npcs") or [],
                                desired_count=4,
                            )
                        except Exception:
                            _kept_seeds = []
                    session["_dealt_social_seeds"] = _kept_seeds
                _lead_p_low = str(_active_p[0]).strip().lower()
                _dep_dir_note += build_conversation_prompt_directive(
                    session,
                    _active_p,
                    party=party,
                    preloaded_profile=_dep_profiles.get(_lead_p_low),
                )
                _precomputed_dep_bundle = (_dep_dir_note, _dep_list, _active_p, False)
            else:
                session.pop("_dealt_social_seeds", None)
                _precomputed_dep_bundle = (_dep_dir_note, _dep_list, _active_p, True)
        except Exception as _conv_dep_err:
            log.warning("Failed evaluating conversation departure state: %s", _conv_dep_err)

    if _deferred_drive_writes:
        for _dw_fn in _deferred_drive_writes:
            _dw_fn()
    session.pop("npc_drives", None)

    if _deferred_last_combat_upd is not None:
        _lct_sid, _lct_turn, _lct_loc = _deferred_last_combat_upd
        try:
            db.update_session(
                _lct_sid,
                extra={"_last_combat_turn": _lct_turn, "_last_combat_location": _lct_loc},
            )
        except Exception:
            pass

    _tension_register_pre = (
        str(session.get("_pre_turn_tension_register") or "")
        if isinstance(session, dict)
        else ""
    )
    _is_desire_setup_pre = bool(
        _des_is_enter
        or _des_theme_pick
        or _des_sub_intent == "desire_room_summon_contact"
        or (_des_count_pick and _des_phase == "choose_japanese_species")
    ) and not bool(_des_spawn_turn)
    _q_dirs_joined_pre = (
        "\n".join(str(d) for d in (pre_quest_res.get("directives") or ()) if d)
        if isinstance(pre_quest_res, dict)
        else ""
    )
    _all_q_dir_txt_pre = f"{directive_note}\n{_q_dirs_joined_pre}"
    _quest_beat_flags_pre = {
        "has_payoff": bool("[QUEST BEAT PAYOFF]" in _all_q_dir_txt_pre),
        "has_closure": bool(
            "[QUEST CLOSURE PAYOFF]" in _all_q_dir_txt_pre
            or "[CHAPTER WRAP-UP PAYOFF]" in _all_q_dir_txt_pre
            or "[BOUNTY CLOSURE PAYOFF]" in _all_q_dir_txt_pre
            or (isinstance(pre_quest_res, dict) and bool(pre_quest_res.get("completed_quests")))
        ),
        "has_complication": bool("[QUEST COMPLICATION PAYOFF]" in _all_q_dir_txt_pre),
    }
    _dead_pre_set: set[str] = set()
    if isinstance(precomputed, dict):
        for _de_pre in (precomputed.get("dead_enemies") or ()):
            _dn_pre = str(_de_pre.get("name") if isinstance(_de_pre, dict) else (_de_pre or "")).strip().lower()
            if _dn_pre:
                _dead_pre_set.add(_dn_pre)
        _cbt_rep_pre = precomputed.get("combat_report")
        if isinstance(_cbt_rep_pre, dict):
            for _ce_pre in (_cbt_rep_pre.get("enemies") or ()):
                if isinstance(_ce_pre, dict) and str(_ce_pre.get("status") or "").strip().lower() == "defeated":
                    _dn_pre = str(_ce_pre.get("name") or "").strip().lower()
                    if _dn_pre:
                        _dead_pre_set.add(_dn_pre)
    _enemies_defeated_count_pre = len(_dead_pre_set)

    from mechanics.narrative.quests.prologue_compiler import is_prologue_quest as _is_pro_q_pre

    _camp_phase_pre = ""
    if isinstance(session, dict):
        _camp_phase_pre = str(
            session.get("campaign_phase")
            or ((session.get("extra") or {}).get("campaign_phase") if isinstance(session.get("extra"), dict) else "")
            or ""
        ).strip().lower()
    _story_q_pre = getattr(ctx, "story_quest", None) if ctx is not None else None
    _is_prologue_ctx = bool(_camp_phase_pre == "prologue" or _is_pro_q_pre(_story_q_pre))
    _has_prologue_beat = bool(
        _is_prologue_ctx
        and (
            _quest_beat_flags_pre["has_payoff"]
            or _quest_beat_flags_pre["has_closure"]
            or (
                isinstance(pre_quest_res, dict)
                and (pre_quest_res.get("staged_advances") or pre_quest_res.get("completed_sub_quests"))
            )
        )
    )
    _is_chapter_climax_pre = bool(
        (isinstance(pre_quest_res, dict) and pre_quest_res.get("chapter_climax"))
        or (
            isinstance(session, dict)
            and isinstance(session.get("_active_quest_encounter"), dict)
            and session["_active_quest_encounter"].get("is_climax_boss")
        )
        or any(
            isinstance(_act_m, dict) and (_act_m.get("is_climax_action") or _act_m.get("rush_climax"))
            for _act_m in (actions or ())
        )
        or "[CHAPTER WRAP-UP PAYOFF]" in _all_q_dir_txt_pre
        or "[MANDATORY CHAPTER CLIMAX RESOLUTION]" in _all_q_dir_txt_pre
        or "[MANDATORY PYRRHIC CLIMAX RESOLUTION]" in _all_q_dir_txt_pre
    )
    _is_campaign_ending_pre = bool(
        (isinstance(session, dict) and session.get("epilogue_ready"))
        or _camp_phase_pre == "epilogue"
        or "[MANDATORY CAMPAIGN EPILOGUE RESOLUTION]" in _all_q_dir_txt_pre
    )
    _is_major_milestone_pre = bool(
        not _in_desire_room
        and not _in_combat_sim
        and (_has_prologue_beat or _is_chapter_climax_pre or _is_campaign_ending_pre)
    )

    return PreTurnState(
        _anom_domain_res=_anom_domain_res,
        _in_aftercare_for_core=_in_aftercare_for_core,
        _in_intimate_for_core=_in_intimate_for_core,
        _pre_turn_dialogue_partners=_pre_turn_dialogue_partners,
        _pre_turn_incursion_notice=_pre_turn_incursion_notice,
        _pre_turn_site_items_by_uid=_pre_turn_site_items_by_uid,
        _pre_turn_sleep_info=_pre_turn_sleep_info,
        _pre_turn_time_info=_pre_turn_time_info,
        _staged_domain_vitals=_staged_domain_vitals,
        _staged_time_op=_staged_time_op,
        _we_snap=_we_snap,
        actions_text=actions_text,
        active_quests_str=active_quests_str,
        active_recall_blocks=active_recall_blocks,
        ambush_monsters=ambush_monsters,
        ambush_triggered=ambush_triggered,
        budget=budget,
        caseboard_block=caseboard_block,
        cast_plan=cast_plan,
        ctx=ctx,
        dialogue_prompt_block=dialogue_prompt_block,
        directive_note=directive_note,
        effective_location=effective_location,
        fow_dossier_block=fow_dossier_block,
        has_exited_convo=has_exited_convo,
        hist_text=hist_text,
        hs_turn_events=hs_turn_events,
        mode=mode,
        new_partners=new_partners,
        phys_prompt_block=phys_prompt_block,
        pre_intimate_res=pre_intimate_res,
        pre_quest_res=pre_quest_res,
        pre_social_res=pre_social_res,
        pre_turn_enemy_names=pre_turn_enemy_names,
        pre_turn_stage_npcs=pre_turn_stage_npcs,
        pre_vitals_res=pre_vitals_res,
        precomputed=precomputed,
        raw_scene_ctx=raw_scene_ctx,
        scen_key=scen_key,
        scene_loc=scene_loc,
        scene_npcs_for_prompt=scene_npcs_for_prompt,
        session_id_val=session_id_val,
        simultaneity_note=simultaneity_note,
        stage_info=stage_info,
        time_prompt_block=time_prompt_block,
        world_bundle=world_bundle,
        wp_block=wp_block,
        last_turn_summary=_last_turn_summary,
        precomputed_departure_bundle=_precomputed_dep_bundle,
        calendar_transition_cue=_cal_transition_cue,
        seasonal_turn_cue=_seasonal_turn_cue,
        weather_epoch_key=_weather_epoch_key,
        _pending_calendar_last_observed=_pending_cal_last_obs,
        _pending_season_arrival_toast=_pending_season_toast,
        _pending_discovered_omens=_pending_disc_omens,
        _is_silent_phase2_seed=_is_silent_p2_seed,
        active_player_birthdays=_active_player_bdays,
        festival_callback_cues=_festival_callback_cues,
        pending_birthday_gifts=_pending_birthday_gifts,
        seasonal_mechanics_ctx=dict(_sc_pre) if isinstance(_sc_pre, dict) else {},
        active_realm_id=str(_curr_realm_cal or ""),
        academic_scene_result=_academic_scene_result,
        tension_register=_tension_register_pre,
        is_desire_setup=_is_desire_setup_pre,
        quest_beat_flags=_quest_beat_flags_pre,
        enemies_defeated_count=_enemies_defeated_count_pre,
        is_major_milestone=_is_major_milestone_pre,
        outcome_resolution=outcome_resolution,
    )
