"""Deterministic pre-turn quest, clue deduction, reward claim, and chapter climax orchestration.

Belongs here: savepoint-guarded dry-run wrapper (`persist_db=False`), dossier turn-in deferral check, and `_resolve_pre_turn_quests_impl` composing `pre_turn_waypoints`.
Does not belong here: per-waypoint traversal loops (`pre_turn_waypoints.py`) or story quest generation (`story_generation.py`).
"""
from __future__ import annotations

import asyncio
import copy
import logging
import time

import db
from content import scenario_data
from .consequences import (
    check_and_expire_overdue_quests,
    trigger_pending_retaliation_if_eligible,
)
from .items_comms import (
    _extract_present_npc_names,
    _is_npc_in_present_list,
    _resolve_quest_client_name,
    consume_quest_delivery_item_if_needed,
    record_quest_completion_living_world_ripple,
    trigger_bounty_complete_debrief_if_eligible,
    trigger_stage2_midquest_comms_if_eligible,
)
from .pre_turn_waypoints import (
    _PreTurnWaypointContext,
    resolve_sub_objective_waypoints,
    resolve_top_level_quest_waypoint,
)
from .story_generation import sync_deterministic_campaign_goals
from .updates import evaluate_quest_state_predicates

logger = logging.getLogger(__name__)


def _is_custom_judge_quest_relevant(
    dossier: dict,
    *,
    current_node_id: str,
    present_npcs: list,
    dialogue_partners: list,
) -> bool:
    """Return True only when the player is at a quest-relevant room or beside a quest-linked NPC."""
    from mechanics.narrative.quests.situation_evaluator import _alias_set, _npc_in_scene

    climax = dossier.get("climax_spec") if isinstance(dossier.get("climax_spec"), dict) else {}
    sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), dict) else {}
    climax_sg = sg.get("climax") if isinstance(sg.get("climax"), dict) else {}
    cur_nid = str(current_node_id or "").strip()

    relevant_nodes: set[str] = set()
    relevant_npcs: set[str] = set()

    for anc in (sg.get("anchors") or []):
        if not isinstance(anc, dict):
            continue
        if str(anc.get("status") or "open").strip().lower() not in ("open", "active"):
            continue
        if anc.get("node_id"):
            relevant_nodes.add(str(anc["node_id"]).strip())
        relevant_npcs.update(_alias_set(anc.get("npc_id"), anc.get("npc_name")))

    for obj in (sg.get("objectives") or []):
        if not isinstance(obj, dict):
            continue
        if str(obj.get("status") or "active").strip().lower() not in ("active", "open", "ready"):
            continue
        if obj.get("target_node_id"):
            relevant_nodes.add(str(obj["target_node_id"]).strip())
        relevant_npcs.update(_alias_set(obj.get("target_npc_id")))

    for alt in (sg.get("alternates") or []):
        if not isinstance(alt, dict):
            continue
        if str(alt.get("status") or "active").strip().lower() not in ("active", "open"):
            continue
        if alt.get("target_node_id"):
            relevant_nodes.add(str(alt["target_node_id"]).strip())
        if alt.get("is_discovered"):
            relevant_npcs.update(_alias_set(alt.get("target_npc_id")))

    cb = dossier.get("cast_bindings") if isinstance(dossier.get("cast_bindings"), dict) else {}
    cb_client = cb.get("client") if isinstance(cb.get("client"), dict) else {}
    if cb_client:
        relevant_npcs.update(_alias_set(cb_client.get("npc_id"), cb_client.get("name")))
    if climax_sg.get("is_location_known") and climax_sg.get("node_id"):
        relevant_nodes.add(str(climax_sg["node_id"]).strip())
    if climax_sg.get("is_culprit_known"):
        relevant_npcs.update(_alias_set(climax_sg.get("culprit_npc_id"), climax.get("true_culprit")))

    if cur_nid and cur_nid in relevant_nodes:
        return True
    return _npc_in_scene(relevant_npcs, present_npcs, dialogue_partners)


def _extract_present_npc_ids(present_npcs: list, dialogue_partners: list) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in (*(present_npcs or ()), *(dialogue_partners or ())):
        raw_vals = (
            (item.get("npc_id"), item.get("name"))
            if isinstance(item, dict)
            else (item,)
        )
        for val in raw_vals:
            cleaned = str(val or "").strip()
            low = cleaned.lower()
            if cleaned and low not in seen:
                seen.add(low)
                out.append(cleaned)
    return out


def _load_judge_nodes_by_id(session_id: int, dossier: dict) -> dict[str, dict]:
    """Pre-fetch world_nodes synchronously for secret-location leak checks (empty when location is known)."""
    climax = dossier.get("climax_spec") if isinstance(dossier.get("climax_spec"), dict) else {}
    sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), dict) else {}
    climax_sg = sg.get("climax") if isinstance(sg.get("climax"), dict) else {}
    if session_id <= 0 or bool(climax_sg.get("is_location_known", False)):
        return {}
    try:
        return {
            str(row["node_id"]).strip(): row
            for row in (db.get_session_world_nodes(int(session_id)) or [])
            if isinstance(row, dict) and row.get("node_id")
        }
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as exc:
        logger.debug("world_nodes lookup skipped before custom judge: %s", exc)
        return {}


def _run_custom_judge_sync(coro) -> dict | None:
    """Execute the pure async custom judge safely from sync/worker-thread pre-turn code."""
    from game_engine.quests.situation_judge import _JUDGE_TIMEOUT_SECONDS

    wait_timeout = float(_JUDGE_TIMEOUT_SECONDS) + 2.0
    try:
        asyncio.get_running_loop()
        # Running directly on an active event-loop thread: never block/deadlock the loop.
        coro.close()
        logger.debug("Skipped sync custom judge call on an already-running event loop thread.")
        return None
    except RuntimeError:
        pass

    main_loop = db.get_main_event_loop()
    if main_loop is not None:
        future = None
        try:
            future = asyncio.run_coroutine_threadsafe(coro, main_loop)
            return future.result(timeout=wait_timeout)
        except (NameError, UnboundLocalError, ImportError):
            if future is not None:
                future.cancel()
            raise
        except Exception as exc:
            if future is not None:
                future.cancel()
            else:
                coro.close()
            logger.warning("Custom quest judge future failed or timed out: %s", exc)
            return None

    try:
        return asyncio.run(asyncio.wait_for(coro, timeout=wait_timeout))
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as exc:
        logger.warning("Custom quest judge call failed or timed out: %s", exc)
        return None


_UNAVAILABLE_CUSTOM_JUDGE_SENTINEL: dict[str, object] = {
    "accepted": False,
    "resolution_kind": "none",
    "heat_delta": 0,
    "reasoning": "judge_unavailable",
}


def _run_pending_custom_judges(session: dict, pending_candidates: list[dict]) -> bool:
    """Run queued custom-judge LLM calls outside any open SQLite transaction; return True if any accepted."""
    if not pending_candidates:
        return False
    import game_engine as _ge_cj

    cj_cache = session.setdefault("_custom_judge_cache", {}) if isinstance(session, dict) else {}
    any_accepted = False
    for cand in pending_candidates:
        cj_res = _run_custom_judge_sync(
            _ge_cj.evaluate_custom_quest_action(
                cand["session_id"],
                cand["dossier"],
                action_text=cand["action_text"],
                current_node_id=cand["current_node_id"],
                present_npc_ids=cand["present_npc_ids"],
                is_success=cand["is_success"],
                physical_lock_blocked=cand["physical_lock_blocked"],
                nodes_by_id=cand["nodes_by_id"],
            )
        )
        effective_res = cj_res if isinstance(cj_res, dict) else dict(_UNAVAILABLE_CUSTOM_JUDGE_SENTINEL)
        if isinstance(cj_cache, dict):
            cj_cache[cand["cache_key"]] = effective_res
        if effective_res.get("accepted"):
            any_accepted = True
    return any_accepted


def resolve_pre_turn_quests_and_clues(
    session: dict,
    party: list = None,
    actions: list = None,
    persist_db: bool = True,
) -> dict:
    """
    Deterministic pre-turn quest, clue, and chapter climax resolution engine.
    When persist_db=False (live turn pipeline), executes inside a rolled-back SQLite SAVEPOINT
    so LLM failures never mutate DB state, and commits atomically inside apply_outcome (D3).
    Uncached custom-judge LLM calls run strictly outside any open UnitOfWork/savepoint.
    """
    session_id = (session.get("id") or 0) if isinstance(session, dict) else 0
    if not persist_db and session_id:
        pre_ch = session.get("chapter", 1) if isinstance(session, dict) else 1
        eff_loc = session.get("current_location") or ""
        sess_snap = dict(session) if isinstance(session, dict) else None
        cj_cache = session.setdefault("_custom_judge_cache", {}) if isinstance(session, dict) else {}
        pending_candidates: list[dict] = []
        with db.UnitOfWork() as uow_conn:
            with db.savepoint(uow_conn, "sp_pre_turn_quests", rollback_always=True):
                res = _resolve_pre_turn_quests_impl(
                    session,
                    party=party,
                    actions=actions,
                    persist_db=False,
                    collect_custom_judge_candidates=pending_candidates,
                )
        if pending_candidates and _run_pending_custom_judges(session, pending_candidates):
            if isinstance(session, dict) and sess_snap is not None:
                session.clear()
                session.update(sess_snap)
                session["_custom_judge_cache"] = cj_cache
            # Pass 2 reads strictly from cache (never makes network calls inside the savepoint).
            with db.UnitOfWork() as uow_conn:
                with db.savepoint(uow_conn, "sp_pre_turn_quests", rollback_always=True):
                    res = _resolve_pre_turn_quests_impl(
                        session,
                        party=party,
                        actions=actions,
                        persist_db=False,
                        collect_custom_judge_candidates=[],
                    )
        res["_needs_db_commit"] = True
        res["_pre_chapter"] = pre_ch
        res["_effective_location"] = eff_loc
        res["_party_snapshot"] = party
        if isinstance(session, dict):
            session["_pre_turn_quest_res"] = res
        return res
    return _resolve_pre_turn_quests_impl(session, party=party, actions=actions, persist_db=persist_db)


def _should_defer_dossier_turn_in(session_id: int, quest: dict) -> bool:
    """Prevents legacy waypoint auto-claim from bypassing direct_client handoff, twists, or MacGuffin choices.
    Pure `in_field` contracts (even with an upfront advance taken) auto-complete and deduct the advance automatically.
    """
    if not session_id or not isinstance(quest, dict):
        return False
    if quest.get("is_story_quest") or quest.get("quest_type") in ("Story Quest", "Main Quest"):
        return False
    qid = str(quest.get("quest_id") or "")
    if not qid:
        return False
    dos = db.get_quest_dossier(session_id, qid)
    if not dos or dos.get("status_stage") != "compiled":
        return False
    t_rules = dos.get("turn_in_rules") or {}
    t_item = dos.get("tangible_item") or {}
    twist = dos.get("twist_spec") or {}
    return bool(
        t_rules.get("mode") == "direct_client"
        or (t_item.get("has_item") and t_item.get("disposition") in ("unclaimed", "acquired"))
        or (twist.get("has_twist") and twist.get("is_discovered"))
    )


def _resolve_pre_turn_quests_impl(
    session: dict,
    party: list = None,
    actions: list = None,
    persist_db: bool = True,
    collect_custom_judge_candidates: list[dict] | None = None,
) -> dict:
    from mechanics.world.waypoints import get_story_quest_climax_location
    from mechanics.narrative.quests.blueprints import classify_choice_approach
    from mechanics.system.skill_check import is_check_success

    session_id = session.get("id") or 0
    cur_loc = session.get("current_location") or ""

    action_str = ""
    is_success = False
    fa = {}
    if actions:
        # D15 Multiplayer Co-op: prefer any action explicitly targeting a quest, climax, or clue deduction
        selected_raw = actions[0]
        for cand_a in actions:
            if isinstance(cand_a, dict) and (
                cand_a.get("is_quest_action")
                or cand_a.get("quest_id")
                or cand_a.get("is_climax_action")
                or str(cand_a.get("sub_intent") or "").lower() == "deduce_clues"
                or "story climax" in str(cand_a.get("label") or cand_a.get("action") or "").lower()
                or "⚡" in str(cand_a.get("label") or "")
            ):
                selected_raw = cand_a
                break
        fa = selected_raw if isinstance(selected_raw, dict) else {}
        if isinstance(selected_raw, dict):
            action_str = str(fa.get("label") or fa.get("action") or "")
            is_success = is_check_success(fa.get("check"), default_if_none=True)
        else:
            action_str = str(selected_raw or "")
            is_success = True
    act_low = action_str.lower()

    check_obj = fa.get("check") if isinstance(fa, dict) else None
    raw_tier = getattr(check_obj, "result_tier", None) or getattr(check_obj, "tier", None) if check_obj else None
    if raw_tier is None and isinstance(check_obj, dict):
        raw_tier = check_obj.get("result_tier") or check_obj.get("tier")
    check_tier = str(raw_tier or ("success" if is_success else "failure")).lower()
    is_quest_action = bool(fa.get("is_quest_action"))
    action_quest_id = str(fa.get("quest_id") or "")
    action_sub_obj_id = fa.get("sub_obj_id")
    act_approach = str(fa.get("approach") or classify_choice_approach(action_str))
    act_intent = str(fa.get("intent") or "").strip().lower()
    act_contract_type = str(fa.get("contract_type") or "").strip().lower()
    act_gold_cost = int(fa.get("gold_cost") or 0)
    act_wait_minutes = int(fa.get("wait_minutes") or 0)

    party_list = party or []
    party_uids = [
        (c[0]["user_id"] if isinstance(c, (tuple, list)) else c["user_id"])
        for c in party_list if isinstance(c, dict) or (isinstance(c, (tuple, list)) and isinstance(c[0], dict))
    ]
    if not party_uids and session.get("host_user_id"):
        party_uids = [session["host_user_id"]]
    if not party_uids and session.get("user_id"):
        party_uids = [session["user_id"]]
    if not party_uids:
        party_uids = [1]

    # Pre-turn evaluate quest state predicates (inventory pre-completion, etc.)
    if session_id:
        evaluate_quest_state_predicates(session_id=session_id, user_id=party_uids[0] if party_uids else None)

    directives = []

    # In-world server-stamped Quest Agency resolution dispatch (Confront/Accuse/Deliver/Blackmail/Side-Switch/MacGuffin)
    _q_res_action = str(fa.get("quest_resolution_action") or "").strip().lower() if isinstance(fa, dict) else ""
    if _q_res_action and action_quest_id and session_id:
        from game_engine.quests.quest_agency import (
            resolve_quest_turn_in_or_betrayal,
            resolve_suspect_accusation,
        )
        _eff_turn_qa = int(session.get("turn_count") or len(session.get("history") or []) or 1)
        _qa_uid = int(party_uids[0] if party_uids else 1)
        if _q_res_action in ("accuse_private", "accuse_formal"):
            _acc_target = str(fa.get("target_npc") or "").strip()
            _acc_mode = "private" if _q_res_action == "accuse_private" else "formal"
            _acc_res = resolve_suspect_accusation(
                session_id,
                action_quest_id,
                _acc_target,
                mode=_acc_mode,
                user_id=_qa_uid,
                turn_number=_eff_turn_qa,
            )
            if _acc_res.get("success"):
                _tag = "QUEST CONFRONTATION OUTCOME" if _acc_mode == "private" else "PUBLIC ACCUSATION OUTCOME"
                directives.append(
                    f"[{_tag}]: {_acc_res.get('message', 'Suspect accusation resolved.')} "
                    "Dramatize this moment in full dialogue and character reaction in the current scene."
                )
            else:
                directives.append(f"[QUEST ACTION BLOCKED]: {_acc_res.get('reason', 'Could not confront suspect here.')}")
        elif _q_res_action.startswith("turn_in_"):
            _disp_map = {
                "turn_in_deliver": "deliver",
                "turn_in_side_switch": "side_switch",
                "turn_in_blackmail": "blackmail_client",
                "turn_in_keep": "keep",
                "turn_in_fence": "fence",
                "turn_in_destroy": "destroy",
            }
            _qa_disp = _disp_map.get(_q_res_action)
            if _qa_disp:
                _ti_res = resolve_quest_turn_in_or_betrayal(
                    session_id,
                    action_quest_id,
                    _qa_uid,
                    disposition=_qa_disp,
                    party_user_ids=party_uids,
                    current_location=cur_loc,
                    turn_number=_eff_turn_qa,
                )
                if _ti_res.get("success"):
                    directives.append(
                        f"[CONTRACT RESOLUTION OUTCOME — {_qa_disp.upper()}]: "
                        f"Status={_ti_res.get('quest_status', 'Resolved')}, payout={_ti_res.get('gold_awarded', 0)}. "
                        "Narrate the exact in-world handoff, betrayal, blackmail, or item disposal cleanly."
                    )
                else:
                    directives.append(f"[QUEST ACTION BLOCKED]: {_ti_res.get('reason', 'Could not resolve contract here.')}")

    # Fast-forward time if wait action selected
    if act_approach in ("wait_for_window", "wait_until_morning") and act_wait_minutes > 0 and session_id:
        try:
            from mechanics.system.time_engine import (
                advance_time,
                format_clock,
                get_time_of_day_phase,
                resolve_session_season_key,
            )
            time_adv = advance_time(session_id, delta_minutes=act_wait_minutes, party_uids=party_uids)
            new_day = time_adv.get("new_day", 1)
            new_min = time_adv.get("new_minute", 480)
            if isinstance(session, dict):
                session["current_day"] = new_day
                session["current_minute"] = new_min
            clock_str = format_clock(new_min)
            phase_name, emoji, _ = get_time_of_day_phase(
                new_min, season=resolve_session_season_key(session if isinstance(session, dict) else None, new_day)
            )
            directives.append(f"⏳ Time passed: waited {act_wait_minutes} minutes ({clock_str}, {phase_name} {emoji}).")
        except Exception as e:
            logger.warning("Failed to advance time for wait action: %s", e)

    # Check and expire overdue quests (grace period protected)
    if session_id:
        exp_res = check_and_expire_overdue_quests(session_id, party_user_ids=party_uids, session=session)
        if exp_res.get("directives"):
            directives.extend(exp_res["directives"])

    # Check for pending travel retaliation ambush
    retaliation_res = trigger_pending_retaliation_if_eligible(session_id, cur_loc, session=session)
    if retaliation_res and retaliation_res.get("directive"):
        directives.append(retaliation_res["directive"])

    active_quests = db.get_session_quests(session_id, status="Active") if session_id else []
    completed_quests = []
    advanced_stages = []
    advanced_keys = []
    quests_advanced_this_turn: list[str] = []
    waypoint_notices = []
    completed_sub_quests = []
    staged_advances = {}
    preview_key_clue: dict[str, str] = {}
    preview_key_clues_by_qid: dict[str, dict[str, str]] = {}
    optional_consequences: list[dict] = []
    situation_eval_results: list[dict] = []

    resolves_so_id = None
    if actions and isinstance(actions[0], dict):
        resolves_so_id = actions[0].get("resolves_sub_obj_id")

    from mechanics.narrative.quests.heat_engine import _is_v2_dossier
    from mechanics.narrative.quests.situation_evaluator import evaluate_situation_turn

    _ev_cur_node_id = str(session.get("current_node_id") or (session.get("world_node") or {}).get("node_id") or "")
    _ev_present_npcs = list(session.get("current_npcs") or session.get("present_npcs") or [])
    _ev_dialogue_partners = list(session.get("dialogue_partners") or [])
    _ev_acting_uid = int(fa.get("user_id") or (party_uids[0] if party_uids else 1))
    _ev_stealth_stage = str(session.get("stealth_alert_stage") or (session.get("stealth_state") or {}).get("alert_stage") or "")
    _ev_commitments = tuple(session.get("_cached_commitments") or ())
    _ev_epistemic = tuple(session.get("_epistemic_events") or ())
    _ev_inventory = tuple(fa.get("inventory_items") or session.get("_cached_inventory") or ())
    _ev_factions = tuple(session.get("_cached_factions") or ())
    _ev_codex_rec = bool(session.get("_codex_recognized") or fa.get("codex_recognized"))

    wp_ctx = _PreTurnWaypointContext(
        session_id=session_id,
        session=session,
        cur_loc=cur_loc,
        party_uids=party_uids,
        persist_db=persist_db,
        fa=fa,
        action_str=action_str,
        is_success=is_success,
        check_tier=check_tier,
        is_quest_action=is_quest_action,
        action_quest_id=action_quest_id,
        action_sub_obj_id=action_sub_obj_id,
        act_approach=act_approach,
        act_intent=act_intent,
        act_contract_type=act_contract_type,
        act_gold_cost=act_gold_cost,
        resolves_so_id=resolves_so_id,
        should_defer_turn_in=_should_defer_dossier_turn_in,
        directives=directives,
        completed_quests=completed_quests,
        advanced_stages=advanced_stages,
        advanced_keys=advanced_keys,
        quests_advanced_this_turn=quests_advanced_this_turn,
        waypoint_notices=waypoint_notices,
        completed_sub_quests=completed_sub_quests,
        staged_advances=staged_advances,
        preview_key_clue=preview_key_clue,
        preview_key_clues_by_qid=preview_key_clues_by_qid,
        optional_consequences=optional_consequences,
    )

    for q in active_quests:
        qid = q.get("quest_id")
        if not qid:
            continue
        dm_dir = trigger_stage2_midquest_comms_if_eligible(session_id, q, session=session)
        if dm_dir:
            directives.append(dm_dir)

        dos_v2 = db.get_quest_dossier(session_id, qid) if session_id else None
        if (
            dos_v2
            and str(dos_v2.get("status_stage") or "") == "compiled"
            and _is_v2_dossier(dos_v2)
            and not (_q_res_action and action_quest_id == qid)
        ):
            ev_res = evaluate_situation_turn(
                session_id,
                dos_v2,
                action=fa,
                current_node_id=_ev_cur_node_id,
                current_location=cur_loc,
                present_npcs=_ev_present_npcs,
                dialogue_partners=_ev_dialogue_partners,
                acting_user_id=_ev_acting_uid,
                is_success=is_success,
                check_tier=check_tier,
                stealth_alert_stage=_ev_stealth_stage,
                active_commitments=_ev_commitments,
                epistemic_events=_ev_epistemic,
                inventory_items=_ev_inventory,
                user_factions=_ev_factions,
                codex_recognized=_ev_codex_rec,
            )
            if ev_res.get("needs_custom_judge"):
                _is_real_custom_turn = bool(
                    is_success
                    and (fa.get("custom_action_text") or fa.get("is_custom_action"))
                    and not fa.get("is_quest_action")
                    and not fa.get("_server_stamped")
                    and action_str.strip()
                )
                _eff_nid_cj = _ev_cur_node_id or (
                    str(db.resolve_node_id_from_location(session_id, cur_loc) or "")
                    if (session_id and cur_loc)
                    else ""
                )
                if _is_real_custom_turn and _is_custom_judge_quest_relevant(
                    dos_v2,
                    current_node_id=_eff_nid_cj,
                    present_npcs=_ev_present_npcs,
                    dialogue_partners=_ev_dialogue_partners,
                ):
                    import game_engine as _ge_cj
                    from game_engine.quests.situation_judge import apply_custom_judge_verdict

                    _cj_turn = db.get_effective_session_turn(session_id, sess=session) if session_id else 0
                    _cj_ch = int(session.get("current_chapter") or session.get("chapter") or 1) if isinstance(session, dict) else 1
                    _cj_cache = session.setdefault("_custom_judge_cache", {}) if isinstance(session, dict) else {}
                    _cj_key = (qid, _cj_turn, action_str.strip())
                    _cj_res = _cj_cache.get(_cj_key) if isinstance(_cj_cache, dict) else None
                    if _cj_res is None:
                        _cj_nodes = _load_judge_nodes_by_id(session_id, dos_v2)
                        _cj_present_ids = _extract_present_npc_ids(_ev_present_npcs, _ev_dialogue_partners)
                        _cj_locked = bool(fa.get("physical_lock_blocked") or fa.get("_physical_lock_blocked"))
                        if collect_custom_judge_candidates is not None:
                            collect_custom_judge_candidates.append({
                                "session_id": session_id,
                                "dossier": copy.deepcopy(dos_v2),
                                "action_text": action_str.strip(),
                                "current_node_id": _eff_nid_cj,
                                "present_npc_ids": _cj_present_ids,
                                "is_success": is_success,
                                "physical_lock_blocked": _cj_locked,
                                "nodes_by_id": _cj_nodes,
                                "cache_key": _cj_key,
                            })
                        elif db.is_in_uow():
                            logger.debug(
                                "Skipped uncached custom judge call inside active UnitOfWork for quest %s.",
                                qid,
                            )
                        else:
                            _cj_res = _run_custom_judge_sync(
                                _ge_cj.evaluate_custom_quest_action(
                                    session_id,
                                    dos_v2,
                                    action_text=action_str.strip(),
                                    current_node_id=_eff_nid_cj,
                                    present_npc_ids=_cj_present_ids,
                                    is_success=is_success,
                                    physical_lock_blocked=_cj_locked,
                                    nodes_by_id=_cj_nodes,
                                )
                            )
                            if isinstance(_cj_cache, dict):
                                _cj_cache[_cj_key] = (
                                    _cj_res if isinstance(_cj_res, dict) else dict(_UNAVAILABLE_CUSTOM_JUDGE_SENTINEL)
                                )
                    if isinstance(_cj_res, dict) and _cj_res.get("accepted"):
                        _cj_apply = apply_custom_judge_verdict(
                            session_id,
                            dos_v2,
                            _cj_res,
                            current_node_id=_eff_nid_cj,
                            chapter=_cj_ch,
                            turn_number=_cj_turn,
                        )
                        ev_res["custom_judge"] = dict(_cj_res)
                        if _cj_apply.get("applied"):
                            ev_res["mutated"] = True
                            if _cj_apply.get("directive"):
                                ev_res["directives"] = [*(ev_res.get("directives") or ()), str(_cj_apply["directive"])]
            _ev_req_disp = str(ev_res.get("requested_turn_in_disposition") or "").strip()
            _ev_auto_ti = bool(ev_res.get("auto_complete_in_field"))
            _ev_ti_resolved = False
            if (_ev_auto_ti or _ev_req_disp) and session_id:
                from game_engine.quests.quest_agency import resolve_quest_turn_in_or_betrayal as _resolve_ev_ti

                _ev_ti_qid = str(ev_res.get("turn_in_quest_id") or qid)
                _ev_ti_turn = db.get_effective_session_turn(session_id, sess=session)
                _ev_ti_uid = int(_ev_acting_uid or (party_uids[0] if party_uids else 1))
                _ev_ti_res = _resolve_ev_ti(
                    session_id,
                    _ev_ti_qid,
                    _ev_ti_uid,
                    disposition=_ev_req_disp or "deliver",
                    party_user_ids=party_uids,
                    current_location=cur_loc,
                    turn_number=_ev_ti_turn,
                )
                if _ev_ti_res.get("success"):
                    ev_res["mutated"] = True
                    _ev_ti_resolved = True
                    ev_res["directives"] = [
                        *(ev_res.get("directives") or ()),
                        f"Contract resolved ({_ev_req_disp or 'deliver'}).",
                    ]
                    _refreshed_ev_ti = db.get_quest_dossier(session_id, _ev_ti_qid)
                    if _refreshed_ev_ti and isinstance(_refreshed_ev_ti.get("climax_spec"), dict):
                        ev_res["updated_climax_spec"] = copy.deepcopy(_refreshed_ev_ti["climax_spec"])
                elif _ev_req_disp:
                    ev_res["directives"] = [
                        *(ev_res.get("directives") or ()),
                        str(_ev_ti_res.get("reason") or "Could not resolve contract yet."),
                    ]
            if ev_res.get("mutated") or ev_res.get("sequence_broken") or ev_res.get("directives") or ev_res.get("needs_custom_judge"):
                situation_eval_results.append({"quest_id": qid, **ev_res})
            for _ev_dir in (ev_res.get("directives") or ()):
                if _ev_dir:
                    directives.append(str(_ev_dir))
            _ev_sg = ((ev_res.get("updated_climax_spec") or {}).get("situation_graph") or {})
            _ev_t_rules = dos_v2.get("turn_in_rules") if isinstance(dos_v2.get("turn_in_rules"), dict) else {}
            _ev_ti_mode = str(_ev_t_rules.get("mode") or _ev_sg.get("turn_in_mode") or "in_field").strip().lower()
            _ev_climax_hit = bool(
                q.get("is_story_quest")
                and not _ev_ti_resolved
                and _ev_ti_mode != "direct_client"
                and ("story climax" in act_low or "⚡" in action_str or bool(fa.get("is_climax_action")) or int(fa.get("stage_index") or 0) == 99)
                and is_success
            )
            if (ev_res.get("mutated") or ev_res.get("sequence_broken") or _ev_sg.get("status") == "completed") and not _ev_climax_hit:
                continue

        sub_objs = q.get("sub_objectives") or []
        has_structured_main = bool(isinstance(sub_objs, list) and any(isinstance(so, dict) and so.get("id") == 0 for so in sub_objs))
        if not (isinstance(dos_v2, dict) and _is_v2_dossier(dos_v2) and q.get("is_story_quest") and is_success and ("story climax" in act_low or "⚡" in action_str or bool(fa.get("is_climax_action")) or int(fa.get("stage_index") or 0) == 99)):
            if resolve_top_level_quest_waypoint(wp_ctx, q, qid, has_structured_main):
                continue
            resolve_sub_objective_waypoints(wp_ctx, q, qid)

        # Check if climax action was executed for a story quest (standard or premature per A11)
        if q.get("is_story_quest"):
            sq, climax_loc = get_story_quest_climax_location(session_id, allow_premature=True)
            if sq and sq.get("quest_id") == qid:
                if ("story climax" in act_low or "⚡" in action_str or bool(fa.get("is_climax_action")) or int(fa.get("stage_index") or 0) == 99):
                    sub_objs_done = db.is_quest_main_objectives_complete(q.get("sub_objectives") or [])
                    if is_success:
                        _clx_dos_def = db.get_quest_dossier(session_id, qid) if session_id else None
                        _clx_spec_def = (
                            (_clx_dos_def.get("climax_spec") or {})
                            if isinstance(_clx_dos_def, dict) and str(_clx_dos_def.get("status_stage") or "") == "compiled"
                            else {}
                        )
                        _scen_k_def = str((session or {}).get("scenario") or "fantasy")
                        _defer_for_climax_boss = bool(
                            _clx_spec_def
                            and _clx_spec_def.get("is_unlocked")
                            and not _clx_spec_def.get("boss_defeated")
                            and isinstance(_clx_spec_def.get("boss_sheet"), dict)
                            and scenario_data.is_mechanic_enabled(_scen_k_def, "tactical_combat")
                            and (
                                bool(fa.get("rush_climax"))
                                or not _clx_spec_def.get("boss_escalation_only")
                                or _clx_spec_def.get("escalated")
                                or _clx_spec_def.get("ambush_unlocked")
                            )
                        )
                        if not _defer_for_climax_boss:
                            # Auto-mark Main (non-optional) sub-objectives as cleared on successful climax; keep skipped/failed Optionals truthful!
                            for s in (q.get("sub_objectives") or []):
                                if isinstance(s, dict) and not bool(s.get("is_optional")):
                                    s["completed"] = True
                                    s["status"] = "completed"
                            if q not in completed_quests:
                                completed_quests.append(q)
                    else:
                        if not sub_objs_done:
                            # Phase 5 A11: Premature confrontation failure -> immediate escape/escalation +2 strikes
                            strike_res = db.increment_quest_strikes(session_id, qid, delta=2)
                            directives.append(
                                f"[PREMATURE CLIMAX FAILED - {strike_res['strikes']}/{strike_res['max_strikes']} STRIKES]: Confronting the threat without full evidence backfired! The suspect evaded capture and opposition is on alert."
                            )
                        else:
                            strike_res = db.increment_quest_strikes(session_id, qid, delta=2 if check_tier == "critical_failure" else 1)
                            if strike_res["failed"] or check_tier == "critical_failure":
                                db.set_quest_resolution_approach(session_id, qid, "pyrrhic_climax")
                                q["resolution_approach"] = "pyrrhic_climax"
                                q["reward_xp"] = max(25, int(int(q.get("reward_xp") or 100) * 0.5))
                                q["reward_gold"] = max(10, int(int(q.get("reward_gold") or 30) * 0.5))
                                db.apply_hp_mp_delta(party_uids[0], hp_delta=-10, session_id=session_id)
                                directives.append(
                                    f"[MANDATORY PYRRHIC CLIMAX RESOLUTION]: The Chapter Climax '{q.get('title')}' concluded with bittersweet compromise and dark consequences! Complete the climax and narrate the heavy toll."
                                )
                                if q not in completed_quests:
                                    completed_quests.append(q)
                            else:
                                directives.append(
                                    f"[QUEST COMPLICATION - {strike_res['strikes']}/{strike_res['max_strikes']} STRIKES]: The Story Climax check met unexpected resistance! The stakes escalate for the final push."
                                )

    # Award rewards deterministically for newly completed quests
    reward_notices = []
    for cq in completed_quests:
        cq_id = cq["quest_id"]
        consume_quest_delivery_item_if_needed(
            session_id=session_id,
            quest=cq,
            party_user_ids=party_uids,
        )

        claim_res = None
        try:
            claim_res = db.claim_quest_reward(session_id, cq_id, party_uids)
        except Exception:
            try:
                with db.get_conn() as _conn:
                    _conn.execute("UPDATE quests SET status='Completed', updated_at=? WHERE session_id=? AND quest_id=?", (time.time(), session_id, cq_id))
            except Exception:
                pass

        xp = int(cq.get("reward_xp") or 100)
        gold = int(cq.get("reward_gold") or 30)
        ritem = cq.get("reward_item") or ""
        notice = {
            "claimed": True,
            "title": cq.get("title", "Quest"),
            "quest_type": cq.get("quest_type") or ("Story Quest" if cq.get("is_story_quest") else "Side Bounty"),
            "is_story_quest": bool(cq.get("is_story_quest") or cq.get("quest_type") in ("Story Quest", "Main Quest")),
            "xp": xp,
            "gold": gold,
            "item": ritem,
            "quest_id": cq_id,
            "levels_gained": (claim_res or {}).get("levels_gained", {}) if isinstance(claim_res, dict) else {},
            "_item_granted_in_db": bool(isinstance(claim_res, dict) and claim_res.get("_item_granted_in_db")),
        }
        reward_notices.append(notice)
        try:
            from mechanics.world.events import on_quest_or_bounty_completed
            c_day, c_min, _ = db.get_session_time(session_id)
            sess_snap = db.get_session(session_id) or {}
            on_quest_or_bounty_completed(
                session_id=session_id,
                quest_id=cq_id,
                current_day=c_day,
                current_minute=c_min,
                turn_number=db.infer_session_turn(sess_snap),
                quest_type=str(cq.get("quest_type") or "bounty"),
                is_story_quest=bool(cq.get("is_story_quest")),
            )
        except Exception:
            pass
        directives.append(
            f"[MANDATORY QUEST OBJECTIVE COMPLETE]: Quest '{cq.get('title')}' is completed! Narrate the breakthrough/success vividly."
        )
        from game_engine.quests.story_director import (
            build_bounty_closure_payoff_directive,
            resolve_genre_tone_bucket,
        )
        from mechanics.narrative.quests.prologue_compiler import is_prologue_quest

        _dos_cq = db.get_quest_dossier(session_id, cq_id) if session_id else None
        _is_story_cq = bool(
            cq.get("is_story_quest") or cq.get("quest_type") in ("Story Quest", "Main Quest")
        )
        _is_pro_cq = is_prologue_quest(cq) or is_prologue_quest(_dos_cq)
        _t_rules_cq = (
            _dos_cq.get("turn_in_rules")
            if isinstance(_dos_cq, dict) and isinstance(_dos_cq.get("turn_in_rules"), dict)
            else {}
        )
        _is_direct_cq = str(_t_rules_cq.get("mode") or "") == "direct_client"
        _present_cq = _extract_present_npc_names(None, session)
        _client_cq = _resolve_quest_client_name(cq, _dos_cq)
        _client_present_cq = _is_npc_in_present_list(_client_cq, _present_cq) if _client_cq else False
        _raw_sum_cq = str(cq.get("resolution_summary") or cq.get("objective") or "").strip()
        if not _is_story_cq and not _is_pro_cq and not _is_direct_cq:
            if not any("[BOUNTY CLOSURE PAYOFF]" in str(d) for d in directives):
                _raw_tags_cq = session.get("custom_tags") if isinstance(session, dict) else None
                _tags_cq = list(_raw_tags_cq) if isinstance(_raw_tags_cq, (list, tuple)) else None
                directives.append(
                    build_bounty_closure_payoff_directive(
                        quest_title=str(cq.get("title") or "Bounty"),
                        client_name=_client_cq,
                        client_present=_client_present_cq,
                        outcome_summary=_raw_sum_cq,
                        tone_bucket=resolve_genre_tone_bucket(
                            str((session or {}).get("scenario") or "fantasy"),
                            _tags_cq,
                        ),
                    )
                )
            if persist_db and session_id:
                _debrief_dir = trigger_bounty_complete_debrief_if_eligible(
                    session_id,
                    cq,
                    session=session,
                    present_npcs=_present_cq,
                    outcome_summary=_raw_sum_cq,
                )
                if _debrief_dir:
                    directives.append(_debrief_dir)
        if persist_db and session_id:
            _dos_climax_cq = (
                _dos_cq.get("climax_spec")
                if isinstance(_dos_cq, dict) and isinstance(_dos_cq.get("climax_spec"), dict)
                else {}
            )
            _fallout_cq = (
                str(_dos_climax_cq.get("climax_fallout_hook") or "").strip() or _raw_sum_cq
                if (_is_story_cq or _is_pro_cq)
                else _raw_sum_cq
            )
            record_quest_completion_living_world_ripple(
                session_id,
                cq,
                turn_number=db.get_effective_session_turn(session_id, sess=session),
                fallout_summary=_fallout_cq,
                present_npcs=_present_cq,
                scenario_key=str((session or {}).get("scenario") or "fantasy"),
            )

    # Interactive Caseboard Deductive Synthesis via explicit turn action (D18: no silent 0-XP auto-consumption)
    deduction_xp_bonus = 0
    is_deduce_action = (
        str(fa.get("sub_intent") or "").lower() == "deduce_clues"
        or str(fa.get("intent") or "").lower() == "deduce_clues"
        or "[synthesize leads]" in act_low
    )
    if session_id and is_deduce_action:
        if is_success:
            try:
                from mechanics.narrative.quests.clues import evaluate_clue_deduction
                scen_k = session.get("scenario", "fantasy") if session else "fantasy"
                matched_deduction = None
                explicit_pair = fa.get("clue_pair_ids")
                if isinstance(explicit_pair, list) and len(explicit_pair) == 2:
                    ca = db.get_session_clue_by_id(int(explicit_pair[0]))
                    cb = db.get_session_clue_by_id(int(explicit_pair[1]))
                    if ca and cb and not ca.get("is_consumed") and not cb.get("is_consumed"):
                        ok_d, b_title, b_text = evaluate_clue_deduction(ca, cb, scen_key=scen_k)
                        if ok_d:
                            matched_deduction = (ca, cb, b_title, b_text)
                if not matched_deduction:
                    open_clues = [
                        c for c in (db.get_session_clues(session_id, is_verified=0) or [])
                        if not c.get("is_consumed") and c.get("category") != "deduction"
                    ]
                    for i in range(len(open_clues)):
                        for j in range(i + 1, len(open_clues)):
                            ca, cb = open_clues[i], open_clues[j]
                            ok_d, b_title, b_text = evaluate_clue_deduction(ca, cb, scen_key=scen_k)
                            if ok_d:
                                matched_deduction = (ca, cb, b_title, b_text)
                                break
                        if matched_deduction:
                            break
                if matched_deduction:
                    ca, cb, b_title, b_text = matched_deduction
                    db.synthesize_deduction_clue(
                        session_id,
                        [ca["id"], cb["id"]],
                        b_title,
                        b_text,
                        chapter=int(session.get("current_chapter") or session.get("chapter") or 1) if session else 1,
                    )
                    for uid in party_uids:
                        try:
                            db.add_xp(uid, 50, session_id=session_id)
                        except Exception:
                            pass
                    deduction_xp_bonus = 50
                    directives.append(
                        f"[STAGE DIRECTION — BREAKTHROUGH SYNTHESIZED]: Synthesized '{b_title}' from caseboard evidence (+50 XP)! {b_text}"
                    )
            except Exception as e:
                logger.warning("Failed during interactive caseboard deductive synthesis: %s", e)
        else:
            directives.append(
                "[STAGE DIRECTION — DEDUCTION INCONCLUSIVE]: You cross-referenced the evidence leads, but couldn't quite connect the full picture yet (leads remain unconsumed)."
            )

    # Two-Phase Chapter Climax System (Phase 5 Q4) + Option 1 Inter-Chapter Bridge
    chapter_climax = False
    story_feed_banners: list[dict] = []
    chapter_bridge_res: dict | None = None
    cur_ch = int(session.get("current_chapter") or session.get("chapter") or 1) if session else 1
    has_completed_sq = bool(completed_quests and any(q.get("is_story_quest") for q in completed_quests))

    if has_completed_sq and session_id:
        from game_engine.quests.quest_lifecycle import resolve_chapter_transition
        sq_item = next((q for q in (completed_quests or []) if q.get("is_story_quest")), None) or {}
        ch_res = resolve_chapter_transition(
            session_id=session_id,
            quest=sq_item,
            status="Completed",
            party_user_ids=party_uids,
            outcome=session if isinstance(session, dict) else None,
        )
        if ch_res.get("story_feed_banners"):
            story_feed_banners.extend(dict(b) for b in ch_res["story_feed_banners"] if isinstance(b, dict))
        if ch_res.get("epilogue_ready"):
            if isinstance(session, dict):
                session["epilogue_ready"] = True
                session["epilogue_choices"] = ch_res.get("epilogue_choices") or []
                session["chronicle_tapestry"] = ch_res.get("chronicle_tapestry") or {}
                session["chapter_climax_phase"] = "resolved"
            directives.append(
                str(
                    ch_res.get("directive")
                    or "[MANDATORY CAMPAIGN EPILOGUE RESOLUTION]: Chapter 11 playable epilogue completed! Present the 4-Slide Chronicle Tapestry and Post-Game Epilogue choice."
                )
            )
            chapter_climax = True
        elif ch_res.get("campaign_phase") == "chapter_aftermath":
            if isinstance(session, dict):
                session["chapter"] = int(ch_res.get("chapter") or cur_ch)
                session["campaign_phase"] = "chapter_aftermath"
                session["chapter_bridge"] = ch_res.get("chapter_bridge")
                session["chapter_climax_phase"] = "resolved"
            if ch_res.get("directive"):
                directives.append(str(ch_res["directive"]))
            chapter_bridge_res = ch_res
            chapter_climax = True
        else:
            next_ch = int(ch_res.get("next_chapter") or ch_res.get("chapter") or (cur_ch + 1))
            if isinstance(session, dict):
                session["chapter"] = next_ch
                session["chapter_climax_phase"] = "resolved"
            if ch_res.get("directive"):
                directives.append(str(ch_res["directive"]))
            else:
                directives.append(
                    f"[MANDATORY CHAPTER CLIMAX RESOLUTION]: Chapter {cur_ch} climax successfully concluded! Transition into Chapter {next_ch}."
                )
            chapter_climax = True
    elif session_id:
        _bridge_phase = str(session.get("campaign_phase") or "").strip().lower() if isinstance(session, dict) else ""
        if not _bridge_phase and isinstance(session, dict) and isinstance(session.get("extra"), dict):
            _bridge_phase = str(session["extra"].get("campaign_phase") or "").strip().lower()
        if _bridge_phase == "chapter_aftermath":
            from game_engine.quests.quest_lifecycle import evaluate_chapter_bridge_pre_turn
            _in_cbt_bridge = bool(
                isinstance(session, dict)
                and (session.get("is_in_combat") or session.get("in_combat") or session.get("nearby_enemies"))
            )
            chapter_bridge_res = evaluate_chapter_bridge_pre_turn(
                session,
                actions,
                persist_db=persist_db,
                in_combat=_in_cbt_bridge,
            )
            for _b_dir in (chapter_bridge_res.get("directives") or []):
                if _b_dir:
                    directives.append(str(_b_dir))
            for _b_ban in (chapter_bridge_res.get("story_feed_banners") or []):
                if isinstance(_b_ban, dict):
                    story_feed_banners.append(dict(_b_ban))
        active_sq = db.get_active_story_quest(session_id)
        if active_sq:
            sq_subs = active_sq.get("sub_objectives", []) or []
            if sq_subs and db.is_quest_main_objectives_complete(sq_subs):
                if isinstance(session, dict):
                    session["chapter_climax_phase"] = "setup" 

    if session_id:
        try:
            sync_deterministic_campaign_goals(session_id)
        except Exception:
            pass

    for ak_qid, ak_so in advanced_keys:
        if ak_qid and ak_so in (None, 0) and ak_qid not in quests_advanced_this_turn:
            quests_advanced_this_turn.append(ak_qid)

    res = {
        "completed_quests": [q.get("quest_id") for q in completed_quests],
        "reward_notices": reward_notices,
        "waypoint_notices": waypoint_notices,
        "completed_sub_quests": completed_sub_quests,
        "advanced_keys": advanced_keys,
        "quests_advanced_this_turn": quests_advanced_this_turn,
        "directives": directives,
        "chapter_climax": chapter_climax,
        "deduction_xp_bonus": deduction_xp_bonus,
        "staged_advances": staged_advances,
        "preview_key_clue": preview_key_clue,
        "preview_key_clues_by_qid": preview_key_clues_by_qid,
        "optional_consequences": optional_consequences,
        "situation_eval_results": situation_eval_results,
        "story_feed_banners": story_feed_banners,
        "chapter_bridge_res": chapter_bridge_res,
    }
    session["_pre_turn_quest_res"] = res
    return res
