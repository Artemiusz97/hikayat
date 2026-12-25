"""Milestone evaluation, turn-number resolution, quest updates, and deterministic waypoint progression.

Belongs here: `_status_effect_text`, `_resolve_current_turn_1based`, `_evaluate_npc_milestones`, `_reduce_quests_and_waypoints`, and `_reduce_deterministic_waypoints`.
Does not belong here: HP/MP/inventory mutations (`vitals_factions.py`), physical scene reducers (`physical_*.py`), or FastAPI formatting (`api/`).
"""
from __future__ import annotations

import re
from typing import Any, Optional

import db
import game_engine
from game_engine.prompts.turn_context import (
    TurnExecutionContext,
    resolve_pre_turn_quest_res,
    resolve_target_turn,
)
from mechanics.narrative.scene.events import QuestCompletedEvent, bus


def _status_effect_text(entry: Any) -> str:
    """Extract comparable status text from string or StatusEffectInstance dict entries."""
    if isinstance(entry, dict):
        return str(entry.get("name") or entry.get("condition") or entry.get("tag") or "")
    return str(entry or "")


def _resolve_current_turn_1based(
    session: dict | None,
    outcome: dict | None = None,
    ctx: Optional[TurnExecutionContext] = None,
) -> int:
    """Resolve 1-based monotonic gameplay turn number (0 is reserved for character backstory)."""
    return resolve_target_turn(ctx, session, outcome)


def _evaluate_npc_milestones(
    npc_name: str,
    app_dict: dict,
    track: str,
    milestone_ev: str,
    custom_summary: str | None,
    intercourse_exp: str,
    oral_exp: str,
    actions: list,
    narrative_text: str,
    overall_check_success: bool,
    is_player_romantic_action: bool,
    is_player_intimate_action: bool,
    is_player_oral_action: bool,
    is_player_intercourse_action: bool,
    is_player_confession_action: bool,
    is_player_affection_action: bool,
    affection_target_npc: str | None,
    gift_target_npc: str | None,
    gift_item_name: str | None,
    confession_target_npc: str | None,
    first_char_name: str,
    session: dict | None = None,
    single_update: bool = False,
    combined_check_text: str | None = None,
    current_score: int = 100,
) -> tuple[str | None, str, str, str, str, bool, int]:
    """Evaluates intimate and romantic milestones for an NPC from structured action intents.
    Returns: (new_mem, current_intercourse, current_oral, current_manual, track, is_intimate_act, delta_boost)
    """
    from mechanics.intimacy import (
        transition_oral_experience,
        transition_manual_experience,
        transition_anal_experience,
        format_milestone_memory,
        VALID_MILESTONE_EVENTS,
    )
    from mechanics.world.venues.mobility import get_session_dialogue_partners
    from game_engine.text.matching import matches_keyword_boundary

    current_intercourse = intercourse_exp or app_dict.get("intercourse_experience") or "virgin"
    current_oral = oral_exp or app_dict.get("oral_experience") or "inexperienced"
    current_manual = app_dict.get("manual_experience", "inexperienced")
    current_anal = app_dict.get("anal_experience", "inexperienced")
    is_intimate_act = False
    new_mem = None
    delta_boost = 0

    from content import namegen
    npc_low = npc_name.lower().strip() if npc_name else ""
    npc_fst = npc_low.split()[0] if npc_low else ""
    npc_gvn = namegen.extract_first_and_last_name(npc_name)[0].lower().strip() if npc_name else ""
    npc_tokens = {t for t in (npc_fst, npc_gvn) if t and t not in namegen.NAME_PARTICLES_AND_HONORIFICS}

    def _reveal_intimacy(act_type: str):
        nonlocal is_intimate_act
        is_intimate_act = True

        # Strictly reveal only the specific experience track / undergarment involved in the act
        if act_type in ("confession", "kiss", "first_kiss", "date"):
            return

        if act_type == "intercourse":
            app_dict["intercourse_revealed"] = True
            app_dict["underwear_revealed"] = True
        elif act_type in ("oral_give", "oral_receive"):
            app_dict["oral_revealed"] = True
            if act_type == "oral_receive":
                app_dict["underwear_revealed"] = True
        elif act_type in ("manual_give", "manual_receive"):
            app_dict["manual_revealed"] = True
        elif act_type in ("anal_give", "anal_receive", "anal"):
            app_dict["anal_revealed"] = True
            app_dict["underwear_revealed"] = True

    if not overall_check_success:
        app_dict["anal_experience"] = current_anal
        return None, current_intercourse, current_oral, current_manual, track, False, 0

    # Iterate across all co-op actions (D15) to find the action targeting npc_name or carrying structured intent
    action = {}
    for _cand in (actions or []):
        if not isinstance(_cand, dict):
            continue
        _cri = _cand.get("resolved_intent") if isinstance(_cand.get("resolved_intent"), dict) else {}
        _ctgt = str(_cand.get("target_npc") or _cri.get("target_npc") or "").lower().strip()
        _clbl = str(_cand.get("label") or "").lower()
        if _ctgt:
            _t_parts = [p.strip() for p in _ctgt.split(",") if p.strip()]
            if any(
                npc_low == tp or (npc_tokens and npc_tokens & {tp, tp.split()[0]}) or (len(tp.split()[0]) >= 3 and tp.split()[0] in npc_low)
                for tp in _t_parts
            ):
                action = _cand
                break
        elif npc_low and (matches_keyword_boundary(_clbl, npc_low) or (len(npc_fst) >= 3 and matches_keyword_boundary(_clbl, npc_fst))):
            action = _cand
            break
    if not action and actions and isinstance(actions[0], dict):
        action = actions[0]

    r_intent = action.get("resolved_intent") if isinstance(action.get("resolved_intent"), dict) else {}
    sub_intent = str(r_intent.get("sub_intent") or action.get("sub_intent") or "").lower().strip()
    intent_name = str(r_intent.get("intent") or action.get("intent") or "").lower().strip()
    is_player_perspective = bool(sub_intent)

    # Deterministic player-action intent classification (never scrapes LLM prose; resolves custom freeform actions
    # and isolates per-partner clauses in multi-partner scenes)
    if not sub_intent and actions:
        from mechanics.narrative.scene.intent import classify_action_intent, IntentCategory
        _sess_dps = get_session_dialogue_partners(session) if isinstance(session, dict) else []
        _cand_actions = ([action] if isinstance(action, dict) and action else []) + [
            _ca for _ca in (actions or []) if isinstance(_ca, dict) and _ca is not action
        ]
        for _ca in _cand_actions:
            _ca_lbl = str(_ca.get("label") or "").strip()
            if not _ca_lbl:
                continue
            _probe_text = _ca_lbl
            if npc_low and len(_sess_dps) > 1:
                _clauses = [c.strip() for c in re.split(r"\b(?:while|whereas)\b|;", _ca_lbl, flags=re.I) if c.strip()]
                if len(_clauses) > 1:
                    _npc_clauses = [
                        c for c in _clauses
                        if matches_keyword_boundary(c.lower(), npc_low)
                        or (len(npc_fst) >= 3 and matches_keyword_boundary(c.lower(), npc_fst))
                    ]
                    if _npc_clauses:
                        _probe_text = " ".join(_npc_clauses)
            _cls = classify_action_intent(_probe_text)
            if _cls.category == IntentCategory.INTIMATE_ACT and _cls.sub_target:
                intent_name = intent_name or "intimate_act"
                sub_intent = str(_cls.sub_target).lower().strip()
                is_player_perspective = True
                break

    if not intent_name:
        if is_player_confession_action or milestone_ev == "confession":
            intent_name = "romantic_confession"
        elif milestone_ev == "date":
            intent_name = "social_invite"
        elif milestone_ev and milestone_ev in VALID_MILESTONE_EVENTS and milestone_ev != "none":
            intent_name = "intimate_act"

    if not sub_intent and milestone_ev and milestone_ev in VALID_MILESTONE_EVENTS and milestone_ev != "none":
        sub_intent = "anal_receive" if milestone_ev == "anal" else milestone_ev
        is_player_perspective = False

    # Target Isolation & Multi-Partner Disambiguation (Decision Q5 & A5)
    raw_target = str(action.get("target_npc") or r_intent.get("target_npc") or confession_target_npc or affection_target_npc or "").strip()
    if not raw_target and session:
        sess_dps = get_session_dialogue_partners(session) if isinstance(session, dict) else []
        a_lbl = str(action.get("label") or "").lower()
        matching_dps = [
            dp for dp in sess_dps
            if dp and (matches_keyword_boundary(a_lbl, dp.lower()) or (len(dp.split()[0]) >= 3 and matches_keyword_boundary(a_lbl, dp.split()[0].lower())))
        ]
        if matching_dps:
            raw_target = ",".join(matching_dps)
        elif sess_dps:
            raw_target = sess_dps[0]

    if not raw_target:
        is_target = True
    else:
        target_tokens = [t.strip().lower() for t in raw_target.split(",") if t.strip()]
        is_target = False
        for t in target_tokens:
            if not t:
                continue
            t_fst = t.split()[0]
            if npc_low == t or (npc_tokens and npc_tokens & {t, t_fst}) or (len(t_fst) >= 3 and t_fst in npc_low):
                is_target = True
                break

    if not is_target:
        app_dict["anal_experience"] = current_anal
        return None, current_intercourse, current_oral, current_manual, track, False, 0

    # Structured gift memory handling
    if (gift_target_npc and (npc_low == gift_target_npc.lower().strip() or npc_fst == (gift_target_npc.lower().split() or [""])[0])) or intent_name == "gift_offer":
        gift_label = gift_item_name or "a gift"
        new_mem = format_milestone_memory("milestone", first_char_name, custom_summary) if custom_summary else f"Received {gift_label} as a thoughtful gift from {first_char_name}"
        app_dict["anal_experience"] = current_anal
        return new_mem, current_intercourse, current_oral, current_manual, track, False, 0

    _INTIMATE_SUB_INTENTS = {
        "kiss", "first_kiss", "foreplay", "manual_give", "manual_receive", "manual_mutual",
        "oral_give", "oral_receive", "oral_mutual", "intercourse",
        "anal_give", "anal_receive", "anal_mutual", "aftercare", "confession", "romantic_confession", "date", "date_invite", "affection"
    }
    _INTIMATE_INTENTS = {
        "intimate_act", "romantic_confession", "affection_touch", "social_invite", "date_invite"
    }
    is_intimate_intent = (intent_name in _INTIMATE_INTENTS) or (sub_intent in _INTIMATE_SUB_INTENTS)
    if not is_intimate_intent:
        app_dict["anal_experience"] = current_anal
        return None, current_intercourse, current_oral, current_manual, track, False, 0

    if sub_intent == "redress" or intent_name == "redress":
        app_dict["anal_experience"] = current_anal
        return None, current_intercourse, current_oral, current_manual, track, False, 0

    # Male Refractory Soft-Gate: prevent penetrative milestone while male protagonist is in refractory
    if session and isinstance(session, dict) and sub_intent in ("intercourse", "anal_give") and is_player_perspective:
        from mechanics.intimacy.intimate_excitement import is_in_refractory_cooldown
        _phys_st = session.get("_physical_state") or session.get("physical_state") or {}
        if isinstance(_phys_st, dict):
            _in_refr, _ = is_in_refractory_cooldown(session, _phys_st)
            _exc_st = _phys_st.get("excitement") if isinstance(_phys_st.get("excitement"), dict) else {}
            _clm_st = _phys_st.get("climax_state") if isinstance(_phys_st.get("climax_state"), dict) else {}
            _p_char = action.get("char") or session.get("player_character") or {}
            _p_gen = str(_p_char.get("gender") or session.get("lead_character_gender") or "male").lower()
            _is_fem = "female" in _p_gen or "woman" in _p_gen or "girl" in _p_gen
            if not _is_fem and _in_refr and (_exc_st.get("player_in_refractory") or _clm_st.get("player_climaxed") or _exc_st.get("refractory_until_turn")):
                sub_intent = "foreplay"

    app_dict.pop("_accepted_bid_romantic_promotion", None)
    is_accepted_bid_act = bool(action.get("_accept_active_bid") or action.get("accept_active_bid"))
    is_child_eval = bool(
        action.get("_child_romance_blocked")
        or str(app_dict.get("age_group") or "").strip().lower() == "child"
    )
    min_rom_score = 80 if (is_accepted_bid_act and not is_child_eval) else 100

    # Romantic Confession (D6: cold score < 100 keeps track='platonic'; accepted NPC bid unlocks at >= 80)
    if intent_name == "romantic_confession" or sub_intent in ("confession", "romantic_confession"):
        if str(track or "").lower() != "romantic" and int(current_score) < min_rom_score:
            app_dict["anal_experience"] = current_anal
            app_dict["_confession_too_early"] = True
            return None, current_intercourse, current_oral, current_manual, track or "platonic", False, 2
        track = "romantic"
        if is_accepted_bid_act and not is_child_eval:
            app_dict["_accepted_bid_romantic_promotion"] = True
        _reveal_intimacy("confession")
        new_mem = format_milestone_memory("confession", first_char_name, custom_summary)
        app_dict["anal_experience"] = current_anal
        app_dict["_resolved_milestone_event"] = "confession"
        return new_mem, current_intercourse, current_oral, current_manual, track, True, delta_boost

    # Romantic Date (D6: cold score < 100 keeps track='platonic'; accepted NPC bid unlocks at >= 80)
    if (
        sub_intent in ("date", "date_invite")
        or intent_name == "date_invite"
        or (intent_name == "social_invite" and "date" in str(action.get("label", "")).lower())
    ):
        if str(track or "").lower() != "romantic" and int(current_score) < min_rom_score:
            app_dict["anal_experience"] = current_anal
            app_dict["_confession_too_early"] = True
            return None, current_intercourse, current_oral, current_manual, track or "platonic", False, 2
        track = "romantic"
        if is_accepted_bid_act and not is_child_eval:
            app_dict["_accepted_bid_romantic_promotion"] = True
        _reveal_intimacy("date")
        new_mem = format_milestone_memory("date", first_char_name, custom_summary)
        app_dict["anal_experience"] = current_anal
        app_dict["_resolved_milestone_event"] = "date"
        return new_mem, current_intercourse, current_oral, current_manual, track, True, delta_boost

    if sub_intent == "affection":
        new_mem = format_milestone_memory("affection", first_char_name, custom_summary)
        app_dict["anal_experience"] = current_anal
        app_dict["_resolved_milestone_event"] = "affection"
        return new_mem, current_intercourse, current_oral, current_manual, track, False, 3

    # Non-escalated Foreplay
    if not sub_intent or sub_intent == "foreplay":
        if intent_name == "social_invite":
            app_dict["anal_experience"] = current_anal
            return None, current_intercourse, current_oral, current_manual, track, False, 0
        _reveal_intimacy("foreplay")
        app_dict["anal_experience"] = current_anal
        if intent_name == "affection_touch":
            app_dict["_resolved_milestone_event"] = "affection"
        return None, current_intercourse, current_oral, current_manual, track, True, delta_boost

    # Premature finish exit penalty (Decision A6)
    if sub_intent == "aftercare":
        if session and isinstance(session.get("physical_state"), dict):
            excit = session["physical_state"].get("excitement") or {}
            if excit.get("premature_finish") and excit.get("partner_demanded"):
                if action.get("ends_dialogue") or r_intent.get("ends_dialogue"):
                    delta_boost = -5
                    excit["premature_finish"] = False
                    excit["partner_demanded"] = False
        app_dict["anal_experience"] = current_anal
        return None, current_intercourse, current_oral, current_manual, track, False, delta_boost

    # Directional Translation (Decision Q2)
    _DIR_MAP = {
        "oral_give": "oral_receive",
        "oral_receive": "oral_give",
        "manual_give": "manual_receive",
        "manual_receive": "manual_give",
        "manual_mutual": "manual_mutual",
        "anal_give": "anal_receive",
        "anal_receive": "anal_give",
        "anal_mutual": "anal_mutual",
        "oral_mutual": "oral_mutual",
        "intercourse": "intercourse",
        "kiss": "kiss",
        "first_kiss": "first_kiss",
    }
    if is_player_perspective:
        mapped_act = _DIR_MAP.get(sub_intent, sub_intent)
    else:
        mapped_act = sub_intent

    if mapped_act in ("kiss", "first_kiss"):
        has_kissed = bool(app_dict.get("had_first_kiss")) and mapped_act != "first_kiss"
        if not has_kissed and mapped_act == "kiss" and session and session.get("id"):
            try:
                mems = db.get_npc_memories(session["id"], npc_name)
                if any("kiss" in str(m.get("memory_fact") or m.get("summary") or m.get("event") or "").lower() for m in mems):
                    has_kissed = True
            except Exception:
                pass
        if not has_kissed:
            mapped_act = "first_kiss"
            app_dict["had_first_kiss"] = True
        _reveal_intimacy(mapped_act)
        new_mem = format_milestone_memory(mapped_act, first_char_name, custom_summary)
    elif mapped_act == "intercourse":
        current_intercourse = "non_virgin"
        app_dict["had_first_time_with_player"] = True
        _reveal_intimacy("intercourse")
        new_mem = format_milestone_memory("intercourse", first_char_name, custom_summary)
    elif mapped_act == "oral_give":
        current_oral = transition_oral_experience(current_oral, "oral_give")
        _reveal_intimacy("oral_give")
        new_mem = format_milestone_memory("oral_give", first_char_name, custom_summary)
    elif mapped_act == "oral_receive":
        current_oral = transition_oral_experience(current_oral, "oral_receive")
        _reveal_intimacy("oral_receive")
        new_mem = format_milestone_memory("oral_receive", first_char_name, custom_summary)
    elif mapped_act == "manual_give":
        current_manual = transition_manual_experience(current_manual, "manual_give")
        _reveal_intimacy("manual_give")
        new_mem = format_milestone_memory("manual_give", first_char_name, custom_summary)
    elif mapped_act == "manual_receive":
        current_manual = transition_manual_experience(current_manual, "manual_receive")
        _reveal_intimacy("manual_receive")
        new_mem = format_milestone_memory("manual_receive", first_char_name, custom_summary)
    elif mapped_act == "anal_give":
        current_anal = transition_anal_experience(current_anal, "anal_give")
        _reveal_intimacy("anal_give")
        new_mem = format_milestone_memory("anal_give", first_char_name, custom_summary)
    elif mapped_act == "anal_receive":
        current_anal = transition_anal_experience(current_anal, "anal_receive")
        _reveal_intimacy("anal_receive")
        new_mem = format_milestone_memory("anal_receive", first_char_name, custom_summary)
    elif mapped_act == "oral_mutual":
        current_oral = transition_oral_experience(
            transition_oral_experience(current_oral, "oral_give"),
            "oral_receive",
        )
        _reveal_intimacy("oral_give")
        new_mem = format_milestone_memory("oral_mutual", first_char_name, custom_summary)
    elif mapped_act == "manual_mutual":
        current_manual = transition_manual_experience(
            transition_manual_experience(current_manual, "manual_give"),
            "manual_receive",
        )
        _reveal_intimacy("manual_give")
        new_mem = format_milestone_memory("manual_mutual", first_char_name, custom_summary)
    elif mapped_act == "anal_mutual":
        current_anal = transition_anal_experience(
            transition_anal_experience(current_anal, "anal_give"),
            "anal_receive",
        )
        _reveal_intimacy("anal_give")
        new_mem = format_milestone_memory("anal_mutual", first_char_name, custom_summary)
    else:
        _reveal_intimacy(mapped_act)

    if session and isinstance(session.get("physical_state"), dict):
        excit = session["physical_state"].get("excitement") or {}
        if excit.get("premature_finish") and excit.get("partner_demanded"):
            if action.get("ends_dialogue") or r_intent.get("ends_dialogue"):
                delta_boost = -5
                excit["premature_finish"] = False
                excit["partner_demanded"] = False

    app_dict["anal_experience"] = current_anal
    if mapped_act:
        app_dict["_resolved_milestone_event"] = mapped_act
    return new_mem, current_intercourse, current_oral, current_manual, track, is_intimate_act, delta_boost


def _emit_quest_completion_side_effects(
    session_id: int,
    session: dict | None,
    outcome: dict | None,
    quest_id: str,
    *,
    summary: str = "",
) -> None:
    """Idempotently emit remote bounty debrief comms and living-world ripples inside `apply_outcome`."""
    if not session_id or not quest_id:
        return
    from game_engine.quests.quest_engine.items_comms import (
        _extract_present_npc_names,
        record_quest_completion_living_world_ripple,
        trigger_bounty_complete_debrief_if_eligible,
    )

    q_row = db.get_quest_by_id(session_id, str(quest_id))
    if not isinstance(q_row, dict):
        return
    raw_present = (
        (outcome.get("npcs_present") or outcome.get("current_npcs") or None)
        if isinstance(outcome, dict)
        else None
    )
    present_names = _extract_present_npc_names(raw_present, session)
    eff_sum = str(summary or q_row.get("resolution_summary") or q_row.get("objective") or "").strip()
    trigger_bounty_complete_debrief_if_eligible(
        session_id,
        q_row,
        session=session,
        present_npcs=present_names,
        outcome_summary=eff_sum,
    )
    record_quest_completion_living_world_ripple(
        session_id,
        q_row,
        turn_number=db.get_effective_session_turn(session_id, sess=session),
        fallout_summary=eff_sum,
        present_npcs=present_names,
        scenario_key=(session or {}).get("scenario") or None,
    )


def _reduce_quests_and_waypoints(
    session_id: int,
    session: dict,
    party_uids: list,
    outcome: dict,
    actions: list,
    items_gained_by_user: dict,
    ctx: Optional[TurnExecutionContext] = None,
):
    """Extracted Phase 2B Reducer for Quest and Waypoint Updates."""
      # Process quest_updates array from OUTCOME_SCHEMA (preserving any pre-turn deterministic rewards/sub-quests)
    quest_reward_notices = list(outcome.get("_quest_reward_notices") or [])
    completed_sub_quests = list(outcome.get("_completed_sub_quests") or [])
    # Phase 5: Commit staged pre-turn quest/clue/climax execution atomically inside apply_outcome UnitOfWork (D3)
    pre_q = resolve_pre_turn_quest_res(ctx, session, outcome)
    if isinstance(pre_q, dict) and pre_q.get("_needs_db_commit") and session_id:
        _saved_loc = session.get("current_location")
        _had_in_combat = "is_in_combat" in session
        _saved_in_combat = session.get("is_in_combat")
        _outcome_in_combat = bool(
            outcome.get("_combat_log")
            or outcome.get("_enemy_attack_notice")
            or game_engine.get_active_enemies(outcome)
        )
        if pre_q.get("_effective_location"):
            session["current_location"] = pre_q["_effective_location"]
        if pre_q.get("_pre_chapter") is not None:
            session["chapter"] = pre_q["_pre_chapter"]
        if _outcome_in_combat:
            session["is_in_combat"] = True
        try:
            pre_q = game_engine.resolve_pre_turn_quests_and_clues(
                session,
                party=pre_q.get("_party_snapshot") or [c for c in (db.get_character(u, session_id=session_id) for u in (party_uids or []) if u) if c],
                actions=actions,
                persist_db=True,
            )
        finally:
            if _outcome_in_combat:
                if _had_in_combat:
                    session["is_in_combat"] = _saved_in_combat
                else:
                    session.pop("is_in_combat", None)
        if ctx is not None:
            ctx.world_stage.pre_turn_quest_res = pre_q
        if isinstance(outcome, dict):
            outcome["_pre_turn_quests"] = pre_q
        if _saved_loc and not outcome.get("location"):
            session["current_location"] = _saved_loc
    if pre_q and isinstance(pre_q, dict):
        if pre_q.get("story_feed_banners") and isinstance(outcome, dict):
            _cur_banners = list(outcome.get("_story_feed_banners") or [])
            _seen_b = {
                (str(b.get("kind") or ""), int(b.get("chapter") or 0), str(b.get("title") or ""))
                for b in _cur_banners
                if isinstance(b, dict)
            }
            for _b in pre_q["story_feed_banners"]:
                if isinstance(_b, dict):
                    _bk = (str(_b.get("kind") or ""), int(_b.get("chapter") or 0), str(_b.get("title") or ""))
                    if _bk not in _seen_b:
                        _seen_b.add(_bk)
                        _cur_banners.append(dict(_b))
            if _cur_banners:
                outcome["_story_feed_banners"] = _cur_banners
        if pre_q.get("chapter_bridge_res") and isinstance(outcome, dict):
            outcome["_chapter_bridge_res"] = pre_q["chapter_bridge_res"]
        if isinstance(outcome, dict):
            _bridge_dirs = [
                str(_d).strip()
                for _d in (pre_q.get("directives") or [])
                if _d and any(
                    _tag in str(_d)
                    for _tag in (
                        "[CHAPTER WRAP-UP PAYOFF]",
                        "[NEXT CHAPTER BUILD-UP & INCITING HOOK]",
                        "[CHAPTER DEBRIEF WITH ",
                        "[CHAPTER AFTERMATH INTERLUDE]",
                    )
                )
            ]
            if _bridge_dirs:
                outcome["_chapter_bridge_directive"] = "\n\n".join(_bridge_dirs)
        for rn in pre_q.get("reward_notices", []):
            if rn not in quest_reward_notices:
                quest_reward_notices.append(rn)
        for csq in pre_q.get("completed_sub_quests", []):
            if csq not in completed_sub_quests:
                completed_sub_quests.append(csq)
        if int(pre_q.get("deduction_xp_bonus") or 0) > 0:
            outcome["_deduction_xp_bonus"] = int(pre_q["deduction_xp_bonus"])
        if pre_q.get("quests_advanced_this_turn"):
            cur_qadv = list((outcome.get("_quests_advanced_this_turn") if isinstance(outcome, dict) else None) or [])
            if ctx is not None:
                for aq_ctx in ctx.world_stage.just_advanced_quest_ids:
                    if aq_ctx and aq_ctx not in cur_qadv:
                        cur_qadv.append(aq_ctx)
            for aq in pre_q["quests_advanced_this_turn"]:
                if aq and aq not in cur_qadv:
                    cur_qadv.append(aq)
            if ctx is not None:
                ctx.world_stage.just_advanced_quest_ids = list(cur_qadv)
            if isinstance(outcome, dict):
                outcome["_quests_advanced_this_turn"] = cur_qadv
    newly_discovered_clues = []
    already_claimed_qids = {
        str(rn.get("quest_id"))
        for rn in quest_reward_notices
        if isinstance(rn, dict) and rn.get("quest_id")
    }
    updated_quest_ids = set(already_claimed_qids)
    # D11: Arbitrary LLM quest_updates are ignored; only _server_authoritative entries are processed
    for qu in outcome.get("quest_updates") or []:
        if not isinstance(qu, dict) or not qu.get("_server_authoritative"):
            continue
        qid = qu.get("quest_id")
        if qid:
            updated_quest_ids.add(str(qid))
            if str(qid) in already_claimed_qids:
                continue
        notice = game_engine.apply_quest_update(session_id, qu, party_user_ids=party_uids, outcome=outcome, actions=actions)
        if notice:
            if notice.get("claimed"):
                if qid:
                    notice.setdefault("quest_id", str(qid))
                quest_reward_notices.append(notice)
            if notice.get("newly_completed_sub_quests"):
                completed_sub_quests.extend(notice["newly_completed_sub_quests"])
            if notice.get("newly_discovered_clue"):
                newly_discovered_clues.append(notice["newly_discovered_clue"])
  
    # Deterministic fallback for active Story Quest if LLM omitted it from quest_updates
    active_sq = db.get_active_story_quest(session_id)
    if active_sq and active_sq.get("quest_id") not in updated_quest_ids:
        sub_objs = active_sq.get("sub_objectives", [])
        all_sub_done = bool(sub_objs and db.is_quest_main_objectives_complete(sub_objs))
        action_is_climax = any(
            bool(a.get("is_climax_action")) or
            str(a.get("contract_type", "")).lower() == "climax" or
            "[story climax]" in str(a.get("label", "")).lower() or
            "[climax]" in str(a.get("label", "")).lower() or
            "story climax" in str(a.get("label", "")).lower() or
            "⚡" in str(a.get("label", ""))
            for a in (actions or [])
        )
        action_succeeded = any(
            (hasattr(a.get("check"), "succeeded") and a["check"].succeeded) or
            (isinstance(a.get("check"), dict) and a["check"].get("succeeded")) or
            (a.get("stat") in ("NONE", "FREE") or a.get("requirement", 0) <= 0)
            for a in (actions or [])
        )
        if all_sub_done and action_is_climax and action_succeeded:
            synth_update = {
                "quest_id": active_sq["quest_id"],
                "title": active_sq["title"],
                "status": "Completed",
                "sub_objectives": sub_objs
            }
            notice = game_engine.apply_quest_update(session_id, synth_update, party_user_ids=party_uids, outcome=outcome, actions=actions)
            if notice and notice.get("claimed"):
                if active_sq.get("quest_id"):
                    notice.setdefault("quest_id", str(active_sq["quest_id"]))
                quest_reward_notices.append(notice)
  
    if quest_reward_notices:
        outcome["_quest_reward_notices"] = quest_reward_notices
        if session_id:
            for _rn_fx in quest_reward_notices:
                if isinstance(_rn_fx, dict) and _rn_fx.get("claimed") and _rn_fx.get("quest_id"):
                    _emit_quest_completion_side_effects(
                        session_id,
                        session,
                        outcome,
                        str(_rn_fx["quest_id"]),
                    )
    if completed_sub_quests:
        outcome["_completed_sub_quests"] = completed_sub_quests
    is_combat = bool(outcome and (outcome.get("_combat_log") or outcome.get("_enemy_attack_notice") or game_engine.get_active_enemies(outcome)))
    if newly_discovered_clues and not is_combat:
        outcome["_newly_discovered_clue"] = newly_discovered_clues[0]
    else:
        outcome.pop("_newly_discovered_clue", None)
  
    for rn in quest_reward_notices:
        ritem = rn.get("item")
        if ritem:
            already_granted = bool(rn.get("_item_granted_in_db"))
            for uid in party_uids:
                if already_granted:
                    if ritem not in items_gained_by_user.get(uid, []):
                        items_gained_by_user.setdefault(uid, []).append(ritem)
                else:
                    added_id = db.add_item(uid, ritem, "Quest Reward", "Reward from completed objective")
                    if added_id is not None:
                        items_gained_by_user.setdefault(uid, []).append(ritem)
                    else:
                        p_state = (db.get_session_physical_state(session_id) if session_id else None) or (
                            session.get("physical_state") if isinstance(session, dict) else {}
                        ) or {}
                        dropped_items = p_state.setdefault("dropped_items", [])
                        if ritem not in dropped_items:
                            dropped_items.append(ritem)
                        if len(dropped_items) > 10:
                            del dropped_items[:-10]
                        if isinstance(session, dict):
                            session["physical_state"] = p_state
                        if session_id:
                            try:
                                db.update_session_physical_state(session_id, p_state)
                            except Exception:
                                pass
                        items_gained_by_user.setdefault(uid, []).append(f"{ritem} (Lost: Inventory Full! Dropped to ground)")
            rn["_item_granted_in_db"] = True
    if session_id:
        try:
            game_engine.sync_deterministic_campaign_goals(session_id)
        except Exception:
            pass


def _reduce_deterministic_waypoints(
    session_id: int,
    session: dict,
    outcome: dict,
    party_uids: list,
    actions: list,
    ctx: Optional[TurnExecutionContext] = None,
):
    """Extracted Phase 2B Reducer for Deterministic Waypoint Triggers."""
      # ---------------------------------------------------------------- Waypoint Progression Engine
    # 1. Deterministic Arrival Triggers
    from mechanics.world.waypoints import try_advance_on_arrival, try_complete_on_skill_check
    current_location = outcome.get("location") or (session.get("current_location") if session else "") or ""
    waypoint_notices = list(outcome.get("_waypoint_notices") or [])
    pre_quest_info = resolve_pre_turn_quest_res(ctx, session, outcome) or {}
    advanced_this_turn = {
        (k[0], k[1])
        for k in (pre_quest_info.get("advanced_keys") or [])
        if isinstance(k, (tuple, list)) and len(k) == 2
    }  # Track (qid, so_id) to prevent pre-turn + post-turn multi-stage cascading in a single turn
    ctx_qadv = list(ctx.world_stage.just_advanced_quest_ids) if ctx is not None else []
    advanced_main_qids: set[str] = {
        str(q)
        for q in (
            list(outcome.get("_quests_advanced_this_turn") or [])
            + ctx_qadv
            + list(pre_quest_info.get("quests_advanced_this_turn") or [])
        )
        if q
    }
    for ak_qid, ak_so in advanced_this_turn:
        if ak_qid and ak_so in (None, 0):
            advanced_main_qids.add(str(ak_qid))

    def _record_main_adv(adv_qid: str) -> None:
        if not adv_qid:
            return
        advanced_main_qids.add(adv_qid)
        if ctx is not None and adv_qid not in ctx.world_stage.just_advanced_quest_ids:
            ctx.world_stage.just_advanced_quest_ids.append(adv_qid)
        if isinstance(outcome, dict):
            q_list = list(outcome.get("_quests_advanced_this_turn") or [])
            if adv_qid not in q_list:
                q_list.append(adv_qid)
                outcome["_quests_advanced_this_turn"] = q_list

    # We need to check all active quests & sub-objectives against current location
    active_quests = db.get_session_quests(session_id, status="Active", resolve_schedule=False)
    for q in active_quests:
        qid = q["quest_id"]
        sub_objs = q.get("sub_objectives", []) or []
        has_structured_main = bool(isinstance(sub_objs, list) and any(isinstance(so, dict) and so.get("id") == 0 for so in sub_objs))
        # Check parent quest (e.g. legacy Bounties) if not already advanced pre-turn and not structured sub_obj=0
        n = (
            try_advance_on_arrival(session_id, qid, None, current_location)
            if (not has_structured_main and qid not in advanced_main_qids and (qid, None) not in advanced_this_turn)
            else None
        )
        if n:
            waypoint_notices.append(n)
            advanced_this_turn.add((qid, None))
            _record_main_adv(qid)
            if n.get("all_stages_complete"):
                evt = QuestCompletedEvent(session_id=session_id, quest_id=qid, party_uids=party_uids)
                bus.publish(evt)
                bounty_reward = evt.result
                if bounty_reward and bounty_reward.get("claimed"):
                    bounty_reward.setdefault("quest_id", qid)
                    if "_quest_reward_notices" not in outcome:
                        outcome["_quest_reward_notices"] = []
                    outcome["_quest_reward_notices"].append(bounty_reward)
                    _emit_quest_completion_side_effects(session_id, session, outcome, qid)
        elif not q.get("is_story_quest"):
            # Self-healing: if an active bounty has already completed all waypoints but was not yet claimed
            wps = db.get_quest_waypoints(session_id, qid, None)
            if wps and all(w.get("status") == "completed" for w in wps):
                evt = QuestCompletedEvent(session_id=session_id, quest_id=qid, party_uids=party_uids)
                bus.publish(evt)
                bounty_reward = evt.result
                if bounty_reward and bounty_reward.get("claimed"):
                    bounty_reward.setdefault("quest_id", qid)
                    if "_quest_reward_notices" not in outcome:
                        outcome["_quest_reward_notices"] = []
                    outcome["_quest_reward_notices"].append(bounty_reward)
                    _emit_quest_completion_side_effects(session_id, session, outcome, qid)
        
        # Check sub-objectives (allow any order, but max 1 completion per turn)
        if not any(k[0] == qid and k[1] is not None for k in advanced_this_turn):
            for so in sub_objs:
                if isinstance(so, dict) and not so.get("completed"):
                    so_id = so.get("id")
                    if so_id == 0 and qid in advanced_main_qids:
                        continue
                    if so_id is not None and (qid, so_id) not in advanced_this_turn:
                        n = try_advance_on_arrival(session_id, qid, so_id, current_location)
                        if n:
                            waypoint_notices.append(n)
                            advanced_this_turn.add((qid, so_id))
                            if so_id == 0:
                                _record_main_adv(qid)
                            comp_st = int(n.get("completed_stage_index") or n.get("stage_completed") or 1)
                            if so_id == 0 and comp_st >= 1:
                                try:
                                    from game_engine.quests.quest_lifecycle import sync_dossier_main_stage_advance
                                    sync_dossier_main_stage_advance(session_id, qid, comp_st)
                                except Exception:
                                    pass
                            break
  
    # Advance rendezvous appointments to 'arrived' when player reaches rendezvous location within active window
    try:
        from mechanics.system.commitments_engine import get_active_rendezvous_at_node, advance_rendezvous_to_arrived
        active_commits = get_active_rendezvous_at_node(session_id, current_location)
        for cm in active_commits:
            if cm.get("status") in ("pending", "approaching"):
                advance_rendezvous_to_arrived(session_id, cm["id"], "player")
    except Exception:
        pass
  
    # 2. Deterministic Skill Check Triggers
    # COMBAT GUARD: Generic attacks against random enemies must NOT automatically
    # complete non-combat exploration / investigation / puzzle / social quest waypoints!
    is_combat = bool(outcome and (outcome.get("_combat_log") or outcome.get("_enemy_attack_notice") or game_engine.get_active_enemies(outcome)))
    has_action_fail = any(
        (hasattr(a.get("check"), "succeeded") and a["check"].succeeded is False) or
        (isinstance(a.get("check"), dict) and a["check"].get("succeeded") is False)
        for a in (actions or [])
    )
    has_action_success = any(
        (hasattr(a.get("check"), "succeeded") and a["check"].succeeded is True) or
        (isinstance(a.get("check"), dict) and a["check"].get("succeeded") is True) or
        (a.get("stat") in ("NONE", "FREE") or (a.get("requirement") or 0) <= 0)
        for a in (actions or [])
    )
    if actions:
        has_success = has_action_success and not has_action_fail
    else:
        has_success = False
        for co in outcome.get("character_outcomes", []) or []:
            if isinstance(co, dict):
                if int(co.get("hp_change") or 0) > -10 and not co.get("status_effects"):
                    has_success = True
                    break
  
    if has_success:
        check_tier = "success"
        for a in (actions or []):
            chk = a.get("check")
            if chk:
                tier_val = getattr(chk, "tier", None) or (chk.get("tier") if isinstance(chk, dict) else None)
                if tier_val:
                    check_tier = tier_val
                    break
        active_enemies = (game_engine.get_active_enemies(outcome) or game_engine.get_active_enemies(session)) if outcome else []
        has_active_hostiles = bool(active_enemies and not outcome.get("_combat_resolved"))
        turn_count = len(session.get("history", [])) if session else 0
        action_text_combined = " ".join(str(a.get("label", "")) for a in actions if isinstance(a, dict))
        # Use only immediate outcome narrative, not future ambient prompt (next_narrative)
        narr_text_combined = outcome.get("outcome_narrative") or ""
        is_quest_act = any(a.get("is_quest_action") for a in actions if isinstance(a, dict))
        quest_action_qid = next((str(a.get("quest_id", "")) for a in actions if isinstance(a, dict) and a.get("is_quest_action")), "")
        quest_action_sub_id = next((a.get("sub_obj_id") for a in actions if isinstance(a, dict) and a.get("is_quest_action")), None)
        quest_action_intent = next((str(a.get("intent") or "") for a in actions if isinstance(a, dict) and a.get("is_quest_action")), "")
        quest_action_ctype = next((str(a.get("contract_type") or "") for a in actions if isinstance(a, dict) and a.get("is_quest_action")), "")
        is_travel_only_act = any(
            isinstance(a, dict) and (
                str(a.get("contract_type") or "").strip().lower() == "travel"
                or str(a.get("intent") or "").strip().lower() in ("movement", "travel", "fast_travel", "move")
            )
            for a in actions
        )
        is_movement_act = any(
            a.get("is_movement") or
            a.get("type") == "travel" or
            a.get("contract_type") == "travel" or
            str(a.get("intent") or "").strip().lower() in ("movement", "travel", "fast_travel", "move") or
            any(str(a.get("label", "")).strip().lower().startswith(pfx) for pfx in ("i travel to", "travel to", "i head to", "head to", "i walk to", "walk to", "i go to", "go to", "i move to", "move to", "i return to", "return to", "i leave for", "leave for", "i journey to", "journey to"))
            for a in actions if isinstance(a, dict)
        )
  
        from mechanics.world.venues.mobility import get_session_dialogue_partners
        active_dp_names = [p.lower() for p in get_session_dialogue_partners(session)]
        in_active_dialogue = bool(active_dp_names)
  
        # Pure movement/travel turns without explicit quest binding only advance arrival waypoints,
        # never skill check / investigation / dialogue / interaction waypoints!
        # Strike-free sapient/compulsive anomaly lore/pattern inquiries also never complete containment skill-check stages!
        is_anomaly_inquiry_act = any(
            a.get("is_anomaly_inquiry")
            or str(a.get("approach") or "").startswith(("anomaly_inquiry", "anomaly_pattern"))
            or str(a.get("incursion_action") or "").startswith(("anomaly_inquiry", "anomaly_pattern"))
            or str(a.get("incursion_action") or "") in ("converse", "study_pattern")
            for a in actions if isinstance(a, dict)
        )
        from mechanics.narrative.quests.prologue_compiler import is_prologue_quest

        def _is_imr_prologue_beat1(q_obj: dict, wp_obj: dict) -> bool:
            if int(wp_obj.get("stage_index") or 0) != 1:
                return False
            qid_chk = str(q_obj.get("quest_id") or "")
            if not is_prologue_quest(q_obj):
                return False
            dos_chk = db.get_quest_dossier(session_id, qid_chk) if session_id and qid_chk else None
            arch_chk = str(((dos_chk or {}).get("climax_spec") or {}).get("archetype") or "").strip().lower()
            return arch_chk == "in_media_res"

        if not is_travel_only_act and not (is_movement_act and not is_quest_act) and not is_anomaly_inquiry_act:
            for q in active_quests:
                qid = q["quest_id"]
                q_subs = q.get("sub_objectives", []) or []
                has_structured_main = bool(isinstance(q_subs, list) and any(isinstance(so, dict) and so.get("id") == 0 for so in q_subs))
                if not has_structured_main and qid not in advanced_main_qids and (qid, None) not in advanced_this_turn:
                    active_wp = db.get_active_waypoint(session_id, qid, None)
                    if active_wp:
                        label_lower = (active_wp.get("stage_label") or "").lower()
                        target_npc = (active_wp.get("target_npc") or "").strip().lower()
                        # In active dialogue, un-tagged actions must not advance unrelated non-dialogue/environmental waypoints
                        if in_active_dialogue and not is_quest_act:
                            if not target_npc or not any(target_npc in dp or dp in target_npc for dp in active_dp_names):
                                active_wp = None
                        if active_wp:
                            is_combat_wp = any(k in label_lower for k in ("defeat", "battle", "kill", "fight", "slay", "destroy", "overcome")) or _is_imr_prologue_beat1(q, active_wp)
                            if not is_combat or (is_combat_wp and outcome.get("_combat_resolved")):
                                n = try_complete_on_skill_check(
                                    session_id, qid, None, current_location, True, check_tier,
                                    action_text=action_text_combined, narrative=narr_text_combined,
                                    is_quest_action=is_quest_act, action_quest_id=quest_action_qid,
                                    action_sub_obj_id=quest_action_sub_id,
                                    action_intent=quest_action_intent,
                                    action_contract_type=quest_action_ctype,
                                )
                                if n:
                                    waypoint_notices.append(n)
                                    if not n.get("is_bonus_clue"):
                                        advanced_this_turn.add((qid, None))
                                        _record_main_adv(qid)
                                    if n.get("all_stages_complete"):
                                        evt = QuestCompletedEvent(session_id=session_id, quest_id=qid, party_uids=party_uids)
                                        bus.publish(evt)
                                        bounty_reward = evt.result
                                        if bounty_reward and bounty_reward.get("claimed"):
                                            bounty_reward.setdefault("quest_id", qid)
                                            if "_quest_reward_notices" not in outcome:
                                                outcome["_quest_reward_notices"] = []
                                            outcome["_quest_reward_notices"].append(bounty_reward)
                                            _emit_quest_completion_side_effects(session_id, session, outcome, qid)
                
                # Check sub-objectives (allow any order, but max 1 completion per turn)
                if not any(k[0] == qid and k[1] is not None for k in advanced_this_turn):
                    for so in q_subs:
                        if isinstance(so, dict) and not so.get("completed"):
                            so_id = so.get("id")
                            if so_id == 0 and qid in advanced_main_qids:
                                continue
                            if so_id is not None and (qid, so_id) not in advanced_this_turn:
                                active_wp = db.get_active_waypoint(session_id, qid, so_id)
                                if active_wp:
                                    target_npc = (active_wp.get("target_npc") or "").strip().lower()
                                    # In active dialogue, un-tagged actions must not advance unrelated non-dialogue/environmental waypoints
                                    if in_active_dialogue and not is_quest_act:
                                        if not target_npc or not any(target_npc in dp or dp in target_npc for dp in active_dp_names):
                                            continue
                                    label_lower = (active_wp.get("stage_label") or "").lower()
                                    is_imr_pro_b1 = _is_imr_prologue_beat1(q, active_wp)
                                    is_combat_wp = any(k in label_lower for k in ("defeat", "battle", "kill", "fight", "slay", "destroy", "overcome")) or is_imr_pro_b1
                                    so_text_lower = (so.get("text") or "").lower()
                                    requires_combat_or_delve = any(kw in so_text_lower for kw in ("survive", "defeat", "slay", "kill", "recover", "retrieve", "escape", "delve", "combat", "fight", "confront", "infiltrate"))
      
                                    if has_active_hostiles and requires_combat_or_delve:
                                        continue
                                    if turn_count <= 1 and not is_imr_pro_b1 and any(kw in so_text_lower for kw in ("survive", "recover the", "retrieve the", "slay the", "defeat the", "delve through")):
                                        continue
      
                                    if not is_combat or (is_combat_wp and outcome.get("_combat_resolved")):
                                        n = try_complete_on_skill_check(
                                            session_id, qid, so_id, current_location, True, check_tier,
                                            action_text=action_text_combined, narrative=narr_text_combined,
                                            sub_obj_text=so.get("text", ""),
                                            is_quest_action=is_quest_act, action_quest_id=quest_action_qid,
                                            action_sub_obj_id=quest_action_sub_id,
                                            action_intent=quest_action_intent,
                                            action_contract_type=quest_action_ctype,
                                        )
                                        if n:
                                            waypoint_notices.append(n)
                                            if not n.get("is_bonus_clue"):
                                                advanced_this_turn.add((qid, so_id))
                                                if so_id == 0:
                                                    _record_main_adv(qid)
                                                comp_st = int(n.get("completed_stage_index") or n.get("stage_completed") or 1)
                                                if so_id == 0 and comp_st >= 1:
                                                    try:
                                                        from game_engine.quests.quest_lifecycle import sync_dossier_main_stage_advance
                                                        sync_dossier_main_stage_advance(session_id, qid, comp_st)
                                                    except Exception:
                                                        pass
                                            break
  
    if waypoint_notices:
        outcome["_waypoint_notices"] = waypoint_notices
