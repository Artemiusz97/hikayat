"""Pre-turn waypoint progression passes for top-level quests and multi-stage sub-objectives.

Belongs here: top-level quest waypoint resolution and sub-objective waypoint/dossier/clue progression called by `_resolve_pre_turn_quests_impl`.
Does not belong here: SQLite savepoint wrapping, chapter climax transitions, or caseboard deduction synthesis (`pre_turn.py`).
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any, Callable

import db
from .consequences import apply_quest_approach_effects, handle_failed_quest_skill_check
from .items_comms import (
    consume_quest_delivery_item_if_needed,
    grant_stage_acquisition_item_if_needed,
    trigger_stage2_midquest_comms_if_eligible,
)

logger = logging.getLogger(__name__)


@dataclass
class _PreTurnWaypointContext:
    """Shared context and mutable accumulators passed across pre-turn quest waypoint passes."""

    session_id: int
    session: dict[str, Any]
    cur_loc: str
    party_uids: list[int]
    persist_db: bool
    fa: dict[str, Any]
    action_str: str
    is_success: bool
    check_tier: str
    is_quest_action: bool
    action_quest_id: str
    action_sub_obj_id: Any
    act_approach: str
    act_intent: str
    act_contract_type: str
    act_gold_cost: int
    resolves_so_id: Any
    should_defer_turn_in: Callable[[int, dict[str, Any]], bool]
    directives: list[str]
    completed_quests: list[dict[str, Any]]
    advanced_stages: list[dict[str, Any]]
    advanced_keys: list[tuple[str, Any]]
    quests_advanced_this_turn: list[str]
    waypoint_notices: list[dict[str, Any]]
    completed_sub_quests: list[dict[str, Any]]
    staged_advances: dict[str, dict[str, Any]]


def resolve_top_level_quest_waypoint(
    ctx: _PreTurnWaypointContext,
    q: dict[str, Any],
    qid: str,
    has_structured_main: bool,
) -> bool:
    """Resolve top-level single-track quest waypoints; return True to skip remaining passes for this quest."""
    from mechanics.world.waypoints import (
        does_action_target_waypoint,
        try_advance_on_arrival,
        try_complete_on_skill_check,
    )

    session_id = ctx.session_id
    session = ctx.session
    cur_loc = ctx.cur_loc
    party_uids = ctx.party_uids
    persist_db = ctx.persist_db
    fa = ctx.fa
    action_str = ctx.action_str
    is_success = ctx.is_success
    check_tier = ctx.check_tier
    is_quest_action = ctx.is_quest_action
    action_quest_id = ctx.action_quest_id
    action_sub_obj_id = ctx.action_sub_obj_id
    act_approach = ctx.act_approach
    act_intent = ctx.act_intent
    act_contract_type = ctx.act_contract_type
    act_gold_cost = ctx.act_gold_cost
    directives = ctx.directives
    completed_quests = ctx.completed_quests
    advanced_stages = ctx.advanced_stages
    advanced_keys = ctx.advanced_keys
    quests_advanced_this_turn = ctx.quests_advanced_this_turn
    waypoint_notices = ctx.waypoint_notices
    staged_advances = ctx.staged_advances

    # 1. Check top-level quest waypoints (bounties / single-track quests)
    active_wp = None if has_structured_main else db.get_active_waypoint(session_id, qid, None)
    if active_wp:
        trig = active_wp.get("completion_trigger") or "arrival"
        is_rumor_inquiry_on_this_quest = (
            is_success
            and bool(fa.get("_is_world_rumor_inquiry"))
            and (
                action_quest_id == qid
                or (qid.startswith(("MNR-", "RMR-")) and (not action_quest_id or action_quest_id == qid))
            )
        )
        if is_rumor_inquiry_on_this_quest:
            res_adv = db.advance_waypoint(session_id, qid, active_wp["stage_index"], None)
            stage_notice = {
                "quest_id": qid,
                "sub_obj_id": None,
                "stage_completed": active_wp["stage_index"],
                "stage_label": active_wp.get("stage_label", ""),
                "next_waypoint": dict(res_adv) if res_adv else None,
                "all_stages_complete": res_adv is None,
                "trigger": "skill_check",
                "quest_completed": res_adv is None,
            }
            advanced_stages.append({"quest_id": qid, "res": stage_notice})
            advanced_keys.append((qid, None))
            waypoint_notices.append(stage_notice)
            if stage_notice.get("all_stages_complete") and not ctx.should_defer_turn_in(session_id, q):
                completed_quests.append(q)
                return True
        elif trig == "arrival":
            if act_approach in ("wait_for_window", "wait_until_morning"):
                return True
            res_adv = try_advance_on_arrival(session_id, qid, None, cur_loc)
            if res_adv:
                advanced_stages.append({"quest_id": qid, "res": res_adv})
                advanced_keys.append((qid, None))
                waypoint_notices.append(res_adv)
                if not res_adv.get("all_stages_complete"):
                    if ("anomaly_bp:" in str(q.get("quest_notes") or "") or "anomaly_blueprint:" in str(q.get("quest_notes") or "")) and "dossier_revealed:1" not in str(q.get("quest_notes") or ""):
                        try:
                            from mechanics.world.events.anomalous import reveal_anomaly_dossier
                            reveal_anomaly_dossier(session_id, quest_id=qid)
                        except Exception:
                            pass
                    grant_stage_acquisition_item_if_needed(
                        session_id=session_id,
                        quest=q,
                        completed_stage_index=res_adv.get("completed_stage_index", 1),
                        total_stages=res_adv.get("total_stages", 2),
                        party_user_ids=party_uids,
                    )
                    dm_dir2 = trigger_stage2_midquest_comms_if_eligible(session_id, q, session=session)
                    if dm_dir2:
                        directives.append(dm_dir2)
                if res_adv.get("all_stages_complete") and not ctx.should_defer_turn_in(session_id, q):
                    completed_quests.append(q)
        elif trig in ("skill_check", "action", "inspect_prop", "talk_to_npc", "resource_progress", "defeat_target", "key_clue"):
            wp_match = does_action_target_waypoint(
                session_id=session_id,
                quest_id=qid,
                sub_obj_id=None,
                current_location=cur_loc,
                action_text=action_str,
                narrative="",
                sub_obj_text="",
                is_quest_action=is_quest_action,
                action_quest_id=action_quest_id,
                action_sub_obj_id=action_sub_obj_id,
                action_intent=act_intent,
                action_contract_type=act_contract_type,
            )
            if wp_match:
                if act_approach in ("wait_for_window", "wait_until_morning"):
                    return True
                if act_approach.startswith(("anomaly_inquiry", "anomaly_pattern", "question_trap")) or bool(fa.get("is_anomaly_inquiry")):
                    try:
                        from mechanics.world.events.anomalous import resolve_anomaly_dialogue_inquiry
                        _fa_freeform = str(
                            fa.get("raw_text")
                            or ("" if fa.get("_server_stamped") else (fa.get("text") or fa.get("label") or ""))
                        ).strip()
                        inq_res = resolve_anomaly_dialogue_inquiry(
                            session_id=session_id,
                            quest_id=qid,
                            sub_obj_id=None,
                            inquiry_type=act_approach or "anomaly_inquiry",
                            player_text=_fa_freeform,
                            user_id=(party_uids[0] if party_uids else None),
                            session=session,
                        )
                        if inq_res.get("directive"):
                            directives.append(inq_res["directive"])
                    except Exception:
                        pass
                    return True
                if act_approach == "counter_offer":
                    betray_res = apply_quest_approach_effects(
                        session_id=session_id,
                        quest=q,
                        waypoint=active_wp,
                        approach="counter_offer",
                        gold_cost=0,
                        party_user_ids=party_uids,
                        session=session,
                    )
                    if betray_res.get("directive"):
                        directives.append(betray_res["directive"])
                    return True
                elif is_success:
                    res_adv = try_complete_on_skill_check(
                        session_id=session_id,
                        quest_id=qid,
                        sub_obj_id=None,
                        current_location=cur_loc,
                        check_success=True,
                        check_result_tier=check_tier,
                        action_text=action_str,
                        is_quest_action=is_quest_action,
                        action_quest_id=action_quest_id,
                        action_sub_obj_id=action_sub_obj_id,
                        action_intent=act_intent,
                        action_contract_type=act_contract_type,
                    )
                    if res_adv:
                        if res_adv.get("is_bonus_clue"):
                            if session_id:
                                try:
                                    from game_engine.quests.quest_turn_resolver import resolve_clue_source_claim
                                    b_res = resolve_clue_source_claim(
                                        session_id,
                                        qid,
                                        stage_index=int(res_adv.get("matched_clue_stage_index") or 1),
                                        source_id=str(res_adv.get("matched_clue_source_id") or ""),
                                        cur_loc=cur_loc,
                                        is_bonus=True,
                                        persist_db=persist_db,
                                    )
                                    if b_res.get("directive"):
                                        directives.append(b_res["directive"])
                                except Exception as _b_err:
                                    logger.debug("Bonus clue claim failed: %s", _b_err)
                            waypoint_notices.append(res_adv)
                            return True
                        if persist_db and session_id and (res_adv.get("trigger") == "key_clue" or res_adv.get("matched_clue_source_id")):
                            try:
                                from game_engine.quests.quest_turn_resolver import resolve_clue_source_claim
                                resolve_clue_source_claim(
                                    session_id,
                                    qid,
                                    stage_index=int(res_adv.get("matched_clue_stage_index") or res_adv.get("stage_completed") or 1),
                                    source_id=str(res_adv.get("matched_clue_source_id") or ""),
                                    cur_loc=cur_loc,
                                    is_bonus=False,
                                )
                            except Exception as _kc_err:
                                logger.debug("Key clue claim sync failed: %s", _kc_err)
                        elif persist_db and session_id and q.get("is_story_quest"):
                            try:
                                from mechanics.narrative.quests.threat_clock import mark_chapter_clock_engaged
                                mark_chapter_clock_engaged(session_id, qid)
                            except Exception:
                                pass
                        advanced_stages.append({"quest_id": qid, "res": res_adv})
                        advanced_keys.append((qid, None))
                        waypoint_notices.append(res_adv)
                        appr_eff = apply_quest_approach_effects(
                            session_id=session_id,
                            quest=q,
                            waypoint=wp_match or active_wp,
                            approach=act_approach,
                            gold_cost=act_gold_cost,
                            party_user_ids=party_uids,
                            session=session,
                        )
                        if appr_eff.get("directive"):
                            directives.append(appr_eff["directive"])
                        if not res_adv.get("all_stages_complete"):
                            grant_stage_acquisition_item_if_needed(
                                session_id=session_id,
                                quest=q,
                                completed_stage_index=res_adv.get("completed_stage_index", 1),
                                total_stages=res_adv.get("total_stages", 2),
                                party_user_ids=party_uids,
                            )
                            dm_dir3 = trigger_stage2_midquest_comms_if_eligible(session_id, q, session=session)
                            if dm_dir3:
                                directives.append(dm_dir3)

                        if res_adv.get("all_stages_complete") and not ctx.should_defer_turn_in(session_id, q):
                            completed_quests.append(q)
                else:
                    strike_res = handle_failed_quest_skill_check(
                        session_id=session_id,
                        quest=q,
                        waypoint=wp_match or active_wp,
                        check_result_tier=check_tier,
                        party_user_ids=party_uids,
                        session=session,
                    )
                    if strike_res and strike_res.get("directive"):
                        directives.append(strike_res["directive"])
                    if strike_res and strike_res.get("stage_advanced"):
                        advanced_keys.append((qid, None))
                        if qid not in quests_advanced_this_turn:
                            quests_advanced_this_turn.append(qid)
                        comp_st = int(strike_res.get("completed_stage") or 1)
                        nxt_wp = strike_res.get("next_waypoint") or {}
                        nxt_st = int(strike_res.get("next_stage") or (comp_st + 1))
                        staged_advances[f"{qid}:None"] = {
                            "quest_id": qid,
                            "sub_obj_id": None,
                            "completed_stage": comp_st,
                            "next_stage": nxt_st,
                            "next_waypoint": nxt_wp,
                            "fail_forward": True,
                        }
                        waypoint_notices.append({
                            "quest_id": qid,
                            "sub_obj_id": None,
                            "completed_stage_index": comp_st,
                            "stage_index": comp_st,
                            "status": "completed",
                            "next_stage": nxt_st,
                            "next_waypoint": nxt_wp,
                            "fail_forward": True,
                        })
                        if strike_res.get("all_stages_complete") and not ctx.should_defer_turn_in(session_id, q):
                            completed_quests.append(q)
    return False


def resolve_sub_objective_waypoints(
    ctx: _PreTurnWaypointContext,
    q: dict[str, Any],
    qid: str,
) -> None:
    """Resolve multi-stage sub-objective waypoints, dossiers, and objective clue leads for a quest."""
    from mechanics.world.waypoints import (
        does_action_target_waypoint,
        try_advance_on_arrival,
        try_complete_on_skill_check,
    )

    session_id = ctx.session_id
    session = ctx.session
    cur_loc = ctx.cur_loc
    party_uids = ctx.party_uids
    persist_db = ctx.persist_db
    fa = ctx.fa
    action_str = ctx.action_str
    is_success = ctx.is_success
    check_tier = ctx.check_tier
    is_quest_action = ctx.is_quest_action
    action_quest_id = ctx.action_quest_id
    action_sub_obj_id = ctx.action_sub_obj_id
    act_approach = ctx.act_approach
    act_intent = ctx.act_intent
    act_contract_type = ctx.act_contract_type
    act_gold_cost = ctx.act_gold_cost
    directives = ctx.directives
    completed_quests = ctx.completed_quests
    advanced_stages = ctx.advanced_stages
    advanced_keys = ctx.advanced_keys
    quests_advanced_this_turn = ctx.quests_advanced_this_turn
    waypoint_notices = ctx.waypoint_notices
    staged_advances = ctx.staged_advances
    resolves_so_id = ctx.resolves_so_id
    completed_sub_quests = ctx.completed_sub_quests

    # 2. Check sub-objective waypoints (Story Quests & multi-branch quests)
    sub_objs = q.get("sub_objectives") or []
    if isinstance(sub_objs, list) and sub_objs:
        sub_dirty = False
        for so in sub_objs:
            if not isinstance(so, dict) or so.get("completed"):
                continue
            so_id = so.get("id")
            if so_id is None:
                continue
            if (qid, so_id) in advanced_keys or (so_id == 0 and (qid, None) in advanced_keys):
                continue
            so_wp = db.get_active_waypoint(session_id, qid, so_id)
            so_done = False
            if so_wp:
                so_trig = so_wp.get("completion_trigger") or "arrival"
                if so_trig == "arrival":
                    if act_approach in ("wait_for_window", "wait_until_morning"):
                        continue
                    res_so = try_advance_on_arrival(session_id, qid, so_id, cur_loc)
                    if res_so:
                        advanced_stages.append({"quest_id": qid, "sub_obj_id": so_id, "res": res_so})
                        advanced_keys.append((qid, so_id))
                        waypoint_notices.append(res_so)
                        if not res_so.get("all_stages_complete"):
                            if ("anomaly_bp:" in str(q.get("quest_notes") or "") or "anomaly_blueprint:" in str(q.get("quest_notes") or "")) and "dossier_revealed:1" not in str(q.get("quest_notes") or ""):
                                try:
                                    from mechanics.world.events.anomalous import reveal_anomaly_dossier
                                    reveal_anomaly_dossier(session_id, quest_id=qid)
                                except Exception:
                                    pass
                            grant_stage_acquisition_item_if_needed(
                                session_id=session_id,
                                quest=q,
                                completed_stage_index=res_so.get("completed_stage_index", 1),
                                total_stages=res_so.get("total_stages", 2),
                                party_user_ids=party_uids,
                                sub_obj=so,
                            )
                            comp_st = int(res_so.get("completed_stage_index") or res_so.get("stage_completed") or 1)
                            nxt_wp = res_so.get("next_waypoint") or {}
                            nxt_lbl = nxt_wp.get("stage_label") or "Proceed to next waypoint"
                            nxt_st = int(nxt_wp.get("stage_index") or (comp_st + 1))
                            tot_st = int(res_so.get("total_stages") or 3)
                            directives.append(
                                f"[QUEST STAGE ADVANCEMENT]: Sub-objective '{so.get('text', '')}' for quest '{q.get('title')}' "
                                f"advanced to Stage {nxt_st}/{tot_st}: '{nxt_lbl}'. "
                                f"Narrate this arrival milestone vividly and set up the immediate challenge."
                            )
                        if res_so.get("all_stages_complete"):
                            so_done = True
                elif so_trig in ("skill_check", "action", "inspect_prop", "talk_to_npc", "resource_progress", "defeat_target", "key_clue"):
                    wp_match_so = does_action_target_waypoint(
                        session_id=session_id,
                        quest_id=qid,
                        sub_obj_id=so_id,
                        current_location=cur_loc,
                        action_text=action_str,
                        narrative="",
                        sub_obj_text=str(so.get("text") or ""),
                        is_quest_action=is_quest_action,
                        action_quest_id=action_quest_id,
                        action_sub_obj_id=action_sub_obj_id,
                        action_intent=act_intent,
                        action_contract_type=act_contract_type,
                    )
                    if wp_match_so:
                        if act_approach in ("wait_for_window", "wait_until_morning"):
                            break
                        if act_approach.startswith(("anomaly_inquiry", "anomaly_pattern", "question_trap")) or bool(fa.get("is_anomaly_inquiry")):
                            try:
                                from mechanics.world.events.anomalous import resolve_anomaly_dialogue_inquiry
                                _fa_so_freeform = str(
                                    fa.get("raw_text")
                                    or ("" if fa.get("_server_stamped") else (fa.get("text") or fa.get("label") or ""))
                                ).strip()
                                inq_res_so = resolve_anomaly_dialogue_inquiry(
                                    session_id=session_id,
                                    quest_id=qid,
                                    sub_obj_id=so_id,
                                    inquiry_type=act_approach or "anomaly_inquiry",
                                    player_text=_fa_so_freeform,
                                    user_id=(party_uids[0] if party_uids else None),
                                    session=session,
                                )
                                if inq_res_so.get("directive"):
                                    directives.append(inq_res_so["directive"])
                            except Exception:
                                pass
                            break
                        if act_approach == "counter_offer":
                            betray_res = apply_quest_approach_effects(
                                session_id=session_id,
                                quest=q,
                                waypoint=so_wp,
                                approach="counter_offer",
                                gold_cost=0,
                                party_user_ids=party_uids,
                                sub_obj=so,
                                session=session,
                            )
                            if betray_res.get("directive"):
                                directives.append(betray_res["directive"])
                            break
                        elif is_success:
                            res_so = try_complete_on_skill_check(
                                session_id=session_id,
                                quest_id=qid,
                                sub_obj_id=so_id,
                                current_location=cur_loc,
                                check_success=True,
                                check_result_tier=check_tier,
                                action_text=action_str,
                                sub_obj_text=str(so.get("text") or ""),
                                is_quest_action=is_quest_action,
                                action_quest_id=action_quest_id,
                                action_sub_obj_id=action_sub_obj_id,
                                action_intent=act_intent,
                                action_contract_type=act_contract_type,
                            )
                            if res_so:
                                if res_so.get("is_bonus_clue"):
                                    if session_id:
                                        try:
                                            from game_engine.quests.quest_turn_resolver import resolve_clue_source_claim
                                            b_res_so = resolve_clue_source_claim(
                                                session_id,
                                                qid,
                                                stage_index=int(res_so.get("matched_clue_stage_index") or 1),
                                                source_id=str(res_so.get("matched_clue_source_id") or ""),
                                                cur_loc=cur_loc,
                                                is_bonus=True,
                                                persist_db=persist_db,
                                            )
                                            if b_res_so.get("directive"):
                                                directives.append(b_res_so["directive"])
                                        except Exception as _b_so_err:
                                            logger.debug("Sub-obj bonus clue claim failed: %s", _b_so_err)
                                    waypoint_notices.append(res_so)
                                    break
                                _kc_synced_here = False
                                if persist_db and session_id and (res_so.get("trigger") == "key_clue" or res_so.get("matched_clue_source_id")):
                                    try:
                                        from game_engine.quests.quest_turn_resolver import resolve_clue_source_claim
                                        resolve_clue_source_claim(
                                            session_id,
                                            qid,
                                            stage_index=int(res_so.get("matched_clue_stage_index") or res_so.get("stage_completed") or 1),
                                            source_id=str(res_so.get("matched_clue_source_id") or ""),
                                            cur_loc=cur_loc,
                                            is_bonus=False,
                                        )
                                        _kc_synced_here = True
                                    except Exception as _kc_so_err:
                                        logger.debug("Sub-obj key clue claim sync failed: %s", _kc_so_err)
                                elif persist_db and session_id and q.get("is_story_quest"):
                                    try:
                                        from mechanics.narrative.quests.threat_clock import mark_chapter_clock_engaged
                                        mark_chapter_clock_engaged(session_id, qid)
                                    except Exception:
                                        pass
                                advanced_stages.append({"quest_id": qid, "sub_obj_id": so_id, "res": res_so})
                                advanced_keys.append((qid, so_id))
                                waypoint_notices.append(res_so)
                                appr_eff = apply_quest_approach_effects(
                                    session_id=session_id,
                                    quest=q,
                                    waypoint=wp_match_so or so_wp,
                                    approach=act_approach,
                                    gold_cost=act_gold_cost,
                                    party_user_ids=party_uids,
                                    sub_obj=so,
                                    session=session,
                                )
                                if appr_eff.get("directive"):
                                    directives.append(appr_eff["directive"])
                                if not res_so.get("all_stages_complete"):
                                    grant_stage_acquisition_item_if_needed(
                                        session_id=session_id,
                                        quest=q,
                                        completed_stage_index=res_so.get("completed_stage_index", 1),
                                        total_stages=res_so.get("total_stages", 2),
                                        party_user_ids=party_uids,
                                        sub_obj=so,
                                    )
                                    comp_st = int(res_so.get("completed_stage_index") or res_so.get("stage_completed") or 1)
                                    nxt_wp = res_so.get("next_waypoint") or {}
                                    nxt_lbl = nxt_wp.get("stage_label") or "Proceed to next waypoint"
                                    nxt_st = int(nxt_wp.get("stage_index") or (comp_st + 1))
                                    tot_st = int(res_so.get("total_stages") or 3)
                                    directives.append(
                                        f"[QUEST STAGE ADVANCEMENT]: Sub-objective '{so.get('text', '')}' for quest '{q.get('title')}' "
                                        f"advanced to Stage {nxt_st}/{tot_st}: '{nxt_lbl}'. "
                                        f"Narrate this skill check breakthrough vividly and set up the next hurdle."
                                    )
                                    staged_advances[f"{qid}:{so_id}"] = {
                                        "quest_id": qid,
                                        "sub_obj_id": so_id,
                                        "completed_stage": comp_st,
                                        "next_stage": nxt_st,
                                        "total_stages": tot_st,
                                        "next_waypoint": nxt_wp,
                                    }
                                    if persist_db and session_id:
                                        stg_arch = str(so.get("archetype") or q.get("quest_type") or "Objective").lower()
                                        stg_npc = str(nxt_wp.get("target_npc") or so.get("target_npc") or "")
                                        if so_id == 0 and not _kc_synced_here:
                                            try:
                                                from game_engine.quests.quest_lifecycle import sync_dossier_main_stage_advance
                                                sync_dossier_main_stage_advance(session_id, qid, comp_st)
                                            except Exception as _sync_mid_err:
                                                logger.debug("Intermediate stage dossier sync failed: %s", _sync_mid_err)
                                        elif so_id != 0 and ("investigat" in stg_arch or "clue" in stg_arch) and comp_st >= 1:
                                            try:
                                                from mechanics.narrative.quests.clues import categorize_clue
                                                c_lead = f"Evidence fragment uncovered during '{so.get('text', '')}'"
                                                db.add_session_clue(
                                                    session_id=session_id,
                                                    title=f"Clue: {str(so.get('text', 'Lead'))[:35]}",
                                                    lead_text=c_lead,
                                                    category=categorize_clue(c_lead),
                                                    source_location=cur_loc,
                                                    linked_npc=stg_npc,
                                                    quest_id=qid,
                                                    chapter=int(session.get("current_chapter") or session.get("chapter") or 1) if session else 1,
                                                )
                                            except Exception as _clue_err:
                                                logger.debug("Failed adding intermediate stage clue: %s", _clue_err)
                                        elif ("diplo" in stg_arch or "social" in stg_arch) and stg_npc and comp_st == 2:
                                            try:
                                                db.update_relationship_score(session_id, stg_npc, delta_score=2)
                                            except Exception as _rel_err:
                                                logger.debug("Failed updating relationship score: %s", _rel_err)
                                if res_so.get("all_stages_complete"):
                                    so_done = True
                        else:
                            strike_res = handle_failed_quest_skill_check(
                                session_id=session_id,
                                quest=q,
                                waypoint=wp_match_so or so_wp,
                                check_result_tier=check_tier,
                                party_user_ids=party_uids,
                                sub_obj=so,
                                session=session,
                            )
                            if strike_res and strike_res.get("directive"):
                                directives.append(strike_res["directive"])
                            if strike_res:
                                is_dire = strike_res.get("status") == "dire_cost"
                                if is_dire:
                                    so_done = bool(strike_res.get("all_stages_complete", True))
                                elif strike_res.get("stage_advanced") and strike_res.get("all_stages_complete"):
                                    so_done = True
                                if strike_res.get("stage_advanced") and (not is_dire or not so_done):
                                    advanced_keys.append((qid, so_id))
                                    comp_st = int(strike_res.get("completed_stage") or 1)
                                    nxt_wp = strike_res.get("next_waypoint") or {}
                                    nxt_st = int(strike_res.get("next_stage") or (comp_st + 1))
                                    adv_entry = {
                                        "quest_id": qid,
                                        "sub_obj_id": so_id,
                                        "completed_stage": comp_st,
                                        "next_stage": nxt_st,
                                        "next_waypoint": nxt_wp,
                                        "fail_forward": True,
                                    }
                                    notice_entry = {
                                        "quest_id": qid,
                                        "sub_obj_id": so_id,
                                        "completed_stage_index": comp_st,
                                        "stage_index": comp_st,
                                        "status": "completed",
                                        "next_stage": nxt_st,
                                        "next_waypoint": nxt_wp,
                                        "fail_forward": True,
                                    }
                                    if is_dire:
                                        adv_entry["dire_cost"] = True
                                        notice_entry["dire_cost"] = True
                                    staged_advances[f"{qid}:{so_id}"] = adv_entry
                                    waypoint_notices.append(notice_entry)
                                    if is_dire and session_id:
                                        _q_dc = db.get_quest_by_id(session_id, qid)
                                        if _q_dc and isinstance(_q_dc.get("sub_objectives"), list):
                                            sub_objs = _q_dc["sub_objectives"]
                                            q["sub_objectives"] = sub_objs

            if not so_done and resolves_so_id is not None and str(resolves_so_id) == str(so_id) and is_success:
                so_done = True
                advanced_keys.append((qid, so_id))
            if so_done:
                so["completed"] = True
                so["status"] = "completed"
                sub_dirty = True
                if session_id:
                    try:
                        _dos_chk = db.get_quest_dossier(session_id, qid)
                        if _dos_chk and _dos_chk.get("status_stage") == "compiled":
                            if bool(so.get("is_optional")):
                                from game_engine.quests.quest_turn_resolver import resolve_quest_optional_objective
                                _opt_res = resolve_quest_optional_objective(
                                    session_id=session_id,
                                    quest_id=qid,
                                    optional_id=str(so.get("optional_id") or ""),
                                    sub_obj_id=int(so_id),
                                    approach=act_approach or "PER",
                                    succeeded=True,
                                    check_result_tier=check_tier,
                                    party_user_ids=party_uids,
                                )
                                _q_ref = db.get_quest_by_id(session_id, qid)
                                if _q_ref and isinstance(_q_ref.get("sub_objectives"), list):
                                    sub_objs = _q_ref["sub_objectives"]
                                    q["sub_objectives"] = sub_objs
                                    q["status"] = _q_ref.get("status", q.get("status"))
                            elif int(so_id) == 0:
                                _climax_c = dict(_dos_chk.get("climax_spec") or {})
                                _ms_c = [dict(ms, status="completed", completed=True) for ms in (_climax_c.get("main_stages") or [])]
                                if _ms_c:
                                    _climax_c["main_stages"] = _ms_c
                                _climax_c["completed"] = True
                                _saved_d = db.upsert_quest_dossier(session_id, qid, climax_spec=_climax_c)
                                if _saved_d:
                                    db.sync_quest_projection_from_dossier(session_id, qid, dossier=_saved_d)
                    except Exception as _dos_sync_err:
                        logger.debug("Optional/Main dossier sync skipped: %s", _dos_sync_err)
                consume_quest_delivery_item_if_needed(
                    session_id=session_id,
                    quest=q,
                    party_user_ids=party_uids,
                    sub_obj=so,
                )
                completed_sub_quests.append({
                    "quest_id": qid,
                    "quest_title": q.get("title", "Quest"),
                    "sub_obj_id": so_id,
                    "text": so.get("text", so_id),
                })
                directives.append(
                    f"[MANDATORY QUEST OBJECTIVE COMPLETE]: Sub-objective '{so.get('text', so_id)}' for quest '{q.get('title')}' is completed! Narrate the breakthrough/discovery vividly."
                )
                # Phase 5 Q2: Pre-Registered Objective Clue Discovery
                c_lead = so.get("clue") or so.get("clue_lead")
                if not c_lead:
                    t_text = str(so.get("text") or "")
                    if any(k in t_text.lower() for k in ("investigate", "discover", "uncover", "search", "interview", "interrogate", "examine", "clue", "evidence", "find")):
                        c_lead = f"Discovered lead: {t_text}"
                if c_lead and session_id:
                    try:
                        from mechanics.narrative.quests.clues import categorize_clue
                        cur_ch = int(session.get("current_chapter") or session.get("chapter") or 1) if session else 1
                        cid = db.add_session_clue(
                            session_id=session_id,
                            title=f"Lead: {str(so.get('text', 'Evidence'))[:40]}",
                            lead_text=str(c_lead),
                            category=categorize_clue(str(c_lead)),
                            source_location=cur_loc,
                            linked_npc=str(so_wp.get("target_npc") if so_wp else "") or str(q.get("target_npc") or ""),
                            quest_id=qid,
                            chapter=cur_ch,
                        )
                        if cid:
                            directives.append(
                                f"[MANDATORY CLUE DISCOVERY]: Evidence recorded to Caseboard: '{c_lead}'"
                            )
                    except Exception as e:
                        logger.warning("Failed to record pre-registered clue: %s", e)
                break
        if sub_dirty and session_id and str(q.get("status") or "Active") == "Active":
            try:
                has_struct_so = any(isinstance(s, dict) and ("is_optional" in s or s.get("id") == 0) for s in sub_objs)
                main_sos = [s for s in sub_objs if isinstance(s, dict) and not bool(s.get("is_optional"))]
                if has_struct_so and main_sos:
                    m0_s = main_sos[0]
                    prog_str = (
                        "1/1 Main Objective"
                        if m0_s.get("completed")
                        else f"{int(m0_s.get('completed_stages') or 0)}/{max(1, int(m0_s.get('total_stages') or 1))} Main Stages"
                    )
                else:
                    done_cnt = sum(1 for s in sub_objs if isinstance(s, dict) and s.get("completed"))
                    prog_str = f"{done_cnt}/{len(sub_objs)} Cleared"
                db.upsert_quest(
                    session_id=session_id,
                    quest_id=qid,
                    quest_type=q.get("quest_type") or "Story Quest",
                    title=q.get("title") or "Quest",
                    objective=q.get("objective") or "",
                    progress=prog_str,
                    current_clues=q.get("current_clues") or "",
                    status=q.get("status") or "Active",
                    reward_xp=int(q.get("reward_xp") or 100),
                    reward_gold=int(q.get("reward_gold") or 30),
                    is_story_quest=int(q.get("is_story_quest") or 0),
                    clues_required=int(q.get("clues_required") or (len(main_sos) if main_sos else len(sub_objs))),
                    sub_objectives=sub_objs,
                )
            except Exception:
                pass
            if not q.get("is_story_quest") and db.is_quest_main_objectives_complete(sub_objs):
                if q not in completed_quests and not ctx.should_defer_turn_in(session_id, q):
                    completed_quests.append(q)
