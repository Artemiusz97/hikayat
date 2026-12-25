"""Pre-turn waypoint progression passes for top-level quests and multi-stage sub-objectives.

Belongs here: top-level quest waypoint resolution and sub-objective waypoint/dossier/clue progression called by `_resolve_pre_turn_quests_impl`.
Does not belong here: SQLite savepoint wrapping, chapter climax transitions, or caseboard deduction synthesis (`pre_turn.py`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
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


def _tone_bucket_for_session(session: dict[str, Any] | None) -> str:
    from game_engine.quests.story_director import resolve_genre_tone_bucket

    if not isinstance(session, dict):
        return "fantasy"
    raw_tags = session.get("custom_tags")
    tags = list(raw_tags) if isinstance(raw_tags, (list, tuple)) else None
    return resolve_genre_tone_bucket(str(session.get("scenario") or "fantasy"), tags)


def _extract_stage_payoff_meta(
    session_id: int,
    quest_id: str,
    stage_index: int,
    res_meta: dict[str, Any] | None = None,
) -> tuple[dict[str, str], dict[str, str], list[str]]:
    """Read-only lookup for stage `beat_contract`, `key_clue` preview, and open approaches."""
    beat_out = {"reveal": "", "handover": "", "next_pointer": ""}
    kc_preview = {"title": "", "lead_text": "", "discovery_text": ""}
    open_approaches: list[str] = []
    if not session_id or not quest_id:
        return beat_out, kc_preview, open_approaches
    dos = db.get_quest_dossier(session_id, quest_id)
    if not isinstance(dos, dict):
        return beat_out, kc_preview, open_approaches
    climax = dos.get("climax_spec") if isinstance(dos.get("climax_spec"), dict) else {}
    stages = [s for s in (climax.get("main_stages") or []) if isinstance(s, dict)]
    target_st = None
    for st in stages:
        if int(st.get("stage_index") or 0) == int(stage_index):
            target_st = st
            break
    if target_st is None:
        return beat_out, kc_preview, open_approaches
    bc = target_st.get("beat_contract") if isinstance(target_st.get("beat_contract"), dict) else {}
    beat_out["reveal"] = str(bc.get("reveal") or "").strip()
    beat_out["handover"] = str(bc.get("handover") or "").strip()
    beat_out["next_pointer"] = str(bc.get("next_pointer") or "").strip()

    kc = target_st.get("key_clue") if isinstance(target_st.get("key_clue"), dict) else {}
    kc_preview["title"] = str(kc.get("title") or target_st.get("stage_label") or "").strip()
    kc_preview["lead_text"] = str(kc.get("lead_text") or beat_out["reveal"] or "").strip()

    matched_src_id = str((res_meta or {}).get("matched_clue_source_id") or "").strip()
    matched_src_dict = (res_meta or {}).get("matched_clue_source") if isinstance((res_meta or {}).get("matched_clue_source"), dict) else {}
    disc_txt = str(matched_src_dict.get("discovery_text") or "").strip()
    sources = [s for s in (target_st.get("clue_sources") or []) if isinstance(s, dict)]
    for src in sources:
        src_id = str(src.get("source_id") or "").strip()
        if matched_src_id and src_id == matched_src_id and not disc_txt:
            disc_txt = str(src.get("discovery_text") or src.get("approach_hint") or "").strip()
        if str(src.get("status") or "open").lower() == "open":
            hint = str(src.get("approach_hint") or src.get("label") or "").strip()
            if hint:
                open_approaches.append(hint)
    if not disc_txt and sources:
        disc_txt = str(sources[0].get("discovery_text") or sources[0].get("approach_hint") or "").strip()
    kc_preview["discovery_text"] = disc_txt
    return beat_out, kc_preview, open_approaches


def _emit_skipped_sequence_break_payoffs(
    ctx: _PreTurnWaypointContext,
    q: dict[str, Any],
    qid: str,
    wp_match: dict[str, Any] | None,
) -> None:
    """Emit full `[QUEST BEAT PAYOFF]` directives for any earlier Prologue beat(s) auto-cleared via sequence-breaking."""
    if not isinstance(wp_match, dict) or not wp_match.get("_sequence_break"):
        return
    skipped_indices = list(wp_match.get("_skipped_stage_indices") or [])
    skipped_labels = list(wp_match.get("_skipped_stage_labels") or [])
    if not skipped_indices:
        return
    from game_engine.quests.story_director import build_quest_beat_payoff_directive
    tone_b = _tone_bucket_for_session(ctx.session)
    for pos, sk_idx in enumerate(skipped_indices):
        beat_sk, kc_sk, _ = _extract_stage_payoff_meta(ctx.session_id, qid, int(sk_idx))
        sk_lbl = str(skipped_labels[pos] if pos < len(skipped_labels) else "") or f"Stage {sk_idx}"
        ctx.directives.append(
            build_quest_beat_payoff_directive(
                quest_title=str(q.get("title") or "Quest"),
                stage_label=sk_lbl,
                reveal=beat_sk.get("reveal") or "",
                handover=beat_sk.get("handover") or "",
                next_pointer=beat_sk.get("next_pointer") or str(wp_match.get("stage_label") or ""),
                key_clue_lead=kc_sk.get("lead_text") or "",
                tone_bucket=tone_b,
            )
        )


def _record_preview_key_clue(
    ctx: _PreTurnWaypointContext,
    q: dict[str, Any],
    qid: str,
    kc: dict[str, str],
) -> None:
    """Record quest-scoped key clue preview; only story quests populate unscoped `preview_key_clue`."""
    if not (kc.get("lead_text") or kc.get("discovery_text")):
        return
    if qid and qid not in ctx.preview_key_clues_by_qid:
        ctx.preview_key_clues_by_qid[qid] = dict(kc)
    is_story = bool(q.get("is_story_quest") or q.get("quest_type") in ("Story Quest", "Main Quest"))
    if is_story and not ctx.preview_key_clue:
        ctx.preview_key_clue.update(kc)


def _optional_effect_lines(opt_delta: dict[str, Any]) -> list[str]:
    effects: list[str] = []
    if int(opt_delta.get("aid_dc_reduction") or 0) > 0:
        effects.append("the final confrontation is weakened")
    if opt_delta.get("bypass_unlocked"):
        effects.append("a bypass route into the climax is now unlocked")
    if opt_delta.get("threat_clock_pushed_back"):
        effects.append("mounting opposition pressure has been pushed back")
    if opt_delta.get("discovered_clue"):
        effects.append("fresh corroborating evidence emerged for the case")
    if opt_delta.get("alternative_deal"):
        effects.append("an alternative bargain reshapes the outcome")
    return effects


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
    preview_key_clue: dict[str, str] = field(default_factory=dict)
    preview_key_clues_by_qid: dict[str, dict[str, str]] = field(default_factory=dict)
    optional_consequences: list[dict[str, Any]] = field(default_factory=list)


def resolve_top_level_quest_waypoint(
    ctx: _PreTurnWaypointContext,
    q: dict[str, Any],
    qid: str,
    has_structured_main: bool,
) -> bool:
    """Resolve top-level single-track quest waypoints; return True to skip remaining passes for this quest."""
    from mechanics.world.waypoints import (
        does_action_target_waypoint,
        normalize_waypoint_trigger,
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
    act_sub_intent = str(fa.get("sub_intent") or "").strip().lower()
    act_is_nsfw = bool(fa.get("is_nsfw") or fa.get("is_nsfw_action") or fa.get("is_desire_room_choice"))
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
        trig = normalize_waypoint_trigger(
            active_wp.get("completion_trigger"),
            target_npc=str(active_wp.get("target_npc") or ""),
        )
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
                action_sub_intent=act_sub_intent,
                is_nsfw_action=act_is_nsfw,
                session=session,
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
                        action_sub_intent=act_sub_intent,
                        is_nsfw_action=act_is_nsfw,
                        session=session,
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
                        granted_item = None
                        if not res_adv.get("all_stages_complete"):
                            if ("anomaly_bp:" in str(q.get("quest_notes") or "") or "anomaly_blueprint:" in str(q.get("quest_notes") or "")) and "dossier_revealed:1" not in str(q.get("quest_notes") or ""):
                                try:
                                    from mechanics.world.events.anomalous import reveal_anomaly_dossier
                                    reveal_anomaly_dossier(session_id, quest_id=qid)
                                except Exception:
                                    pass
                            granted_item = grant_stage_acquisition_item_if_needed(
                                session_id=session_id,
                                quest=q,
                                completed_stage_index=res_adv.get("completed_stage_index", 1),
                                total_stages=res_adv.get("total_stages", 2),
                                party_user_ids=party_uids,
                            )
                            dm_dir3 = trigger_stage2_midquest_comms_if_eligible(session_id, q, session=session)
                            if dm_dir3:
                                directives.append(dm_dir3)

                        _emit_skipped_sequence_break_payoffs(ctx, q, qid, wp_match)
                        comp_st_top = int(res_adv.get("completed_stage_index") or res_adv.get("stage_completed") or active_wp.get("stage_index") or 1)
                        nxt_wp_top = res_adv.get("next_waypoint") or {}
                        nxt_st_top = int(nxt_wp_top.get("stage_index") or (comp_st_top + 1)) if nxt_wp_top else comp_st_top
                        all_done_top = bool(res_adv.get("all_stages_complete"))
                        beat_top, kc_top, _ = _extract_stage_payoff_meta(session_id, qid, comp_st_top, res_adv)
                        _record_preview_key_clue(ctx, q, qid, kc_top)
                        staged_advances[f"{qid}:None"] = {
                            "quest_id": qid,
                            "sub_obj_id": None,
                            "completed_stage": comp_st_top,
                            "next_stage": nxt_st_top,
                            "total_stages": int(res_adv.get("total_stages") or 2),
                            "next_waypoint": nxt_wp_top,
                            "all_stages_complete": all_done_top,
                            "stage_label": str((wp_match or active_wp).get("stage_label") or res_adv.get("stage_label") or ""),
                            "reveal": beat_top.get("reveal") or "",
                            "handover": beat_top.get("handover") or str(granted_item or ""),
                            "next_pointer": beat_top.get("next_pointer") or (str(nxt_wp_top.get("stage_label") or "") if not all_done_top else ""),
                            "key_clue_lead": kc_top.get("lead_text") or "",
                            "key_clue_title": kc_top.get("title") or "",
                        }
                        from game_engine.quests.story_director import build_quest_beat_payoff_directive
                        directives.append(
                            build_quest_beat_payoff_directive(
                                quest_title=str(q.get("title") or "Quest"),
                                stage_label=str((wp_match or active_wp).get("stage_label") or res_adv.get("stage_label") or ""),
                                reveal=beat_top.get("reveal") or "",
                                handover=beat_top.get("handover") or str(granted_item or ""),
                                next_pointer=beat_top.get("next_pointer") or (str(nxt_wp_top.get("stage_label") or "") if not all_done_top else ""),
                                key_clue_lead=kc_top.get("lead_text") or "",
                                tone_bucket=_tone_bucket_for_session(session),
                            )
                        )

                        if all_done_top and not ctx.should_defer_turn_in(session_id, q):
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
                    if strike_res:
                        from game_engine.quests.story_director import build_quest_complication_payoff_directive
                        fail_st_top = int(active_wp.get("stage_index") or 1)
                        _, _, open_apprs_top = _extract_stage_payoff_meta(session_id, qid, fail_st_top)
                        directives.append(
                            build_quest_complication_payoff_directive(
                                quest_title=str(q.get("title") or "Quest"),
                                complication_text=str(strike_res.get("directive") or "The approach hit unexpected resistance."),
                                open_approaches=open_apprs_top,
                                tone_bucket=_tone_bucket_for_session(session),
                            )
                        )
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
        normalize_waypoint_trigger,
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
    act_sub_intent = str(fa.get("sub_intent") or "").strip().lower()
    act_is_nsfw = bool(fa.get("is_nsfw") or fa.get("is_nsfw_action") or fa.get("is_desire_room_choice"))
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
                so_trig = normalize_waypoint_trigger(
                    so_wp.get("completion_trigger"),
                    target_npc=str(so_wp.get("target_npc") or ""),
                )
                if so_trig in ("skill_check", "action", "inspect_prop", "talk_to_npc", "resource_progress", "defeat_target", "key_clue"):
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
                        action_sub_intent=act_sub_intent,
                        is_nsfw_action=act_is_nsfw,
                        session=session,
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
                                action_sub_intent=act_sub_intent,
                                is_nsfw_action=act_is_nsfw,
                                session=session,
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
                                _emit_skipped_sequence_break_payoffs(ctx, q, qid, wp_match_so)
                                comp_st_so = int(res_so.get("matched_clue_stage_index") or res_so.get("completed_stage_index") or res_so.get("stage_completed") or so_wp.get("stage_index") or 1)
                                beat_so, kc_so, _ = _extract_stage_payoff_meta(session_id, qid, comp_st_so, res_so)
                                _record_preview_key_clue(ctx, q, qid, kc_so)
                                granted_item_so = None
                                if not res_so.get("all_stages_complete"):
                                    if ("anomaly_bp:" in str(q.get("quest_notes") or "") or "anomaly_blueprint:" in str(q.get("quest_notes") or "")) and "dossier_revealed:1" not in str(q.get("quest_notes") or ""):
                                        try:
                                            from mechanics.world.events.anomalous import reveal_anomaly_dossier
                                            reveal_anomaly_dossier(session_id, quest_id=qid)
                                        except Exception:
                                            pass
                                    granted_item_so = grant_stage_acquisition_item_if_needed(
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
                                        "stage_label": str((wp_match_so or so_wp).get("stage_label") or res_so.get("stage_label") or ""),
                                        "reveal": beat_so.get("reveal") or "",
                                        "handover": beat_so.get("handover") or str(granted_item_so or ""),
                                        "next_pointer": beat_so.get("next_pointer") or str(nxt_lbl),
                                        "key_clue_lead": kc_so.get("lead_text") or "",
                                        "key_clue_title": kc_so.get("title") or "",
                                    }
                                    from game_engine.quests.story_director import build_quest_beat_payoff_directive
                                    directives.append(
                                        build_quest_beat_payoff_directive(
                                            quest_title=str(q.get("title") or "Quest"),
                                            stage_label=str((wp_match_so or so_wp).get("stage_label") or res_so.get("stage_label") or so.get("text") or ""),
                                            reveal=beat_so.get("reveal") or "",
                                            handover=beat_so.get("handover") or str(granted_item_so or ""),
                                            next_pointer=beat_so.get("next_pointer") or str(nxt_lbl),
                                            key_clue_lead=kc_so.get("lead_text") or "",
                                            tone_bucket=_tone_bucket_for_session(session),
                                        )
                                    )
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
                                    tot_st_done = int(res_so.get("total_stages") or comp_st_so or 1)
                                    st_lbl_done = str((wp_match_so or so_wp).get("stage_label") or res_so.get("stage_label") or so.get("text") or "")
                                    staged_advances[f"{qid}:{so_id}"] = {
                                        "quest_id": qid,
                                        "sub_obj_id": so_id,
                                        "completed_stage": comp_st_so,
                                        "next_stage": comp_st_so,
                                        "total_stages": tot_st_done,
                                        "next_waypoint": {},
                                        "all_stages_complete": True,
                                        "stage_label": st_lbl_done,
                                        "reveal": beat_so.get("reveal") or "",
                                        "handover": beat_so.get("handover") or "",
                                        "next_pointer": beat_so.get("next_pointer") or "",
                                        "key_clue_lead": kc_so.get("lead_text") or "",
                                        "key_clue_title": kc_so.get("title") or "",
                                    }
                                    if (
                                        not bool(so.get("is_optional"))
                                        or beat_so.get("reveal")
                                        or kc_so.get("lead_text")
                                        or beat_so.get("handover")
                                        or beat_so.get("next_pointer")
                                    ):
                                        from game_engine.quests.story_director import build_quest_beat_payoff_directive
                                        directives.append(
                                            build_quest_beat_payoff_directive(
                                                quest_title=str(q.get("title") or "Quest"),
                                                stage_label=st_lbl_done,
                                                reveal=beat_so.get("reveal") or "",
                                                handover=beat_so.get("handover") or "",
                                                next_pointer=beat_so.get("next_pointer") or "",
                                                key_clue_lead=kc_so.get("lead_text") or "",
                                                tone_bucket=_tone_bucket_for_session(session),
                                            )
                                        )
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
                                from game_engine.quests.story_director import build_quest_complication_payoff_directive
                                fail_st_so = int(so_wp.get("stage_index") or 1)
                                _, _, open_apprs_so = _extract_stage_payoff_meta(session_id, qid, fail_st_so)
                                directives.append(
                                    build_quest_complication_payoff_directive(
                                        quest_title=str(q.get("title") or "Quest"),
                                        complication_text=str(strike_res.get("directive") or "The approach hit unexpected resistance."),
                                        open_approaches=open_apprs_so,
                                        tone_bucket=_tone_bucket_for_session(session),
                                    )
                                )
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
                                if isinstance(_opt_res, dict) and _opt_res.get("success"):
                                    _opt_delta = {
                                        "quest_id": qid,
                                        "optional_id": str(_opt_res.get("optional_id") or so.get("optional_id") or ""),
                                        "role": str(_opt_res.get("role") or so.get("role") or "aid"),
                                        "aid_dc_reduction": int(_opt_res.get("aid_dc_reduction") or 0),
                                        "bypass_unlocked": bool(_opt_res.get("bypass_unlocked")),
                                        "threat_clock_pushed_back": bool(_opt_res.get("threat_clock_pushed_back")),
                                        "discovered_clue": _opt_res.get("discovered_clue"),
                                        "alternative_deal": str(_opt_res.get("outcome_tier") or "") == "alternative_deal",
                                    }
                                    ctx.optional_consequences.append(_opt_delta)
                                    _opt_effects = _optional_effect_lines(_opt_delta)
                                    if _opt_effects:
                                        from game_engine.quests.story_director import build_quest_beat_payoff_directive
                                        directives.append(
                                            build_quest_beat_payoff_directive(
                                                quest_title=str(q.get("title") or "Quest"),
                                                stage_label=str(so.get("text") or "Optional Objective"),
                                                optional_effects=_opt_effects,
                                                tone_bucket=_tone_bucket_for_session(session),
                                            )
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
