from __future__ import annotations

import asyncio
import inspect
import time
import db
import game_engine
from content import scenario_data
from typing import Any
from contextlib import nullcontext
from fastapi import (
    APIRouter,
    HTTPException,
    Request,
)
from db import adb
from services.examine_service import invalidate_examine_cache
from services.task_supervisor import task_supervisor
from services.turn_service import TurnPhaseTimer, TurnService, active_turn_timer
from ...security import check_llm_rate_limit, resolve_actor_debug_reveal_all, verify_debug_access, verify_session_participant
from ...deps import (
    ActionRequest,
    CancelTurnRequest,
    RerollImageRequest,
    RetryAdventureRequest,
    ToggleNonLethalRequest,
    ToggleStealthRequest,
    distributed_session_lock,
    logger,
    manager,
    run_idempotent_mutation,
    serializable_action,
    strip_personal_calendar_from_session,
)
from .in_flight import (
    _IN_FLIGHT_TURN_TASKS,
    _LAST_TURN_ERRORS,
    _cancel_session_in_flight_task,
    _get_active_in_flight_turn,
    _load_error_session_snapshot,
    _make_ws_stream_controls,
    _record_last_turn_error,
    _spawn_background_task,
    check_in_flight_guard,
    fail_or_broadcast_error,
    launch_in_flight_ws_task,
)
from .enrichment import (
    _trigger_scene_image_broadcast,
    enrich_session_for_client,
    heal_session_before_projection,
)

router = APIRouter()


def _is_multiplayer_session(sess: dict[str, Any] | None) -> bool:
    if not isinstance(sess, dict):
        return False
    return int(sess.get("capacity") or 1) > 1 or str(sess.get("mode") or "solo").strip().lower() != "solo"


async def _execute_action_locked(
    req: ActionRequest,
    request: Request | None,
    *,
    in_flight_entry: dict[str, Any] | None = None,
    broadcast_error: bool = False,
    pre_locked: bool = False,
    debug_reveal_all: bool = False,
) -> dict | None:
    lock_ctx = nullcontext() if pre_locked else distributed_session_lock(req.session_id)
    _turn_id = (in_flight_entry or {}).get("turn_id")
    phase_timer = TurnPhaseTimer(session_id=req.session_id, turn_id=_turn_id)
    async with lock_ctx:
        with active_turn_timer(phase_timer):
            return await _execute_action_locked_impl(
                req,
                request,
                phase_timer=phase_timer,
                in_flight_entry=in_flight_entry,
                broadcast_error=broadcast_error,
                pre_locked=pre_locked,
                **({"debug_reveal_all": True} if debug_reveal_all else {}),
            )


async def _execute_action_locked_impl(
    req: ActionRequest,
    request: Request | None,
    *,
    phase_timer: TurnPhaseTimer,
    in_flight_entry: dict[str, Any] | None = None,
    broadcast_error: bool = False,
    pre_locked: bool = False,
    debug_reveal_all: bool = False,
) -> dict | None:
    _turn_id = (in_flight_entry or {}).get("turn_id")
    if not check_in_flight_guard(req.session_id, in_flight_entry, pre_locked=pre_locked):
        return None
    _t_preload_route = time.perf_counter()
    session_row = await adb(db.get_session, req.session_id)
    if not session_row:
        await fail_or_broadcast_error(
            req.session_id, 404, "Session not found", broadcast_error=broadcast_error, turn_id=_turn_id
        )
        return None
    session, verified_uid = await verify_session_participant(
        request, req.session_id, req.user_id, require_turn=True, session=session_row
    )
    eff_uid = verified_uid or req.user_id
    if session["status"] != "active":
        await fail_or_broadcast_error(
            req.session_id, 400, "Session is not active", broadcast_error=broadcast_error, turn_id=_turn_id
        )
        return None

    char = await adb(db.get_character, eff_uid)
    if not char:
        await fail_or_broadcast_error(
            req.session_id, 404, "Character not found", broadcast_error=broadcast_error, turn_id=_turn_id
        )
        return None

    raw_db_choices = session.get("choices", []) or []
    if not raw_db_choices or any(not isinstance(c, dict) for c in raw_db_choices):
        choices = await adb(
            game_engine.sanitize_and_diversify_choices,
            raw_db_choices,
            scenario=session.get("scenario", "fantasy"),
            location=session.get("current_location", ""),
            char=dict(char) if char else None,
            dialogue_partner=session.get("dialogue_partner"),
            current_npcs=session.get("current_npcs", []),
            session_id=session.get("id"),
            session=session,
        )
    else:
        choices = [dict(c) for c in raw_db_choices if isinstance(c, dict)]

    from mechanics.social.conversation.conversation_choices import (
        ensure_active_dialogue_exit_choice,
        has_dialogue_exit_choice,
    )
    if not has_dialogue_exit_choice(choices):
        choices = await adb(ensure_active_dialogue_exit_choice, choices, session=session)
    phase_timer.add_ms("preload_ms", (time.perf_counter() - _t_preload_route) * 1000.0)

    is_stealth_req = bool(
        getattr(req, "is_stealth", False)
        or (isinstance(req.action, dict) and req.action.get("is_stealth"))
        or (getattr(req, "stance", "") == "stealth")
        or (isinstance(req.action, dict) and req.action.get("stance") == "stealth")
    )
    stance_req = getattr(req, "stance", None) or (req.action.get("stance") if isinstance(req.action, dict) else None)
    if is_stealth_req and not stance_req:
        stance_req = "stealth"

    raw_pick = {
        "choice_index": req.choice_index,
        "custom_action_text": req.custom_action_text,
        "direct_choice": req.direct_choice,
        "combat_target": req.combat_target,
        "intent": getattr(req, "intent", None) or (req.action.get("intent") if isinstance(req.action, dict) else None),
        "target_npc": getattr(req, "target_npc", None) or (req.action.get("target_npc") if isinstance(req.action, dict) else None),
        "target_prop_slug": getattr(req, "target_prop_slug", None) or (req.action.get("target_prop_slug") if isinstance(req.action, dict) else None),
        "prop_action": getattr(req, "prop_action", None) or (req.action.get("prop_action") if isinstance(req.action, dict) else None),
        "sub_intent": getattr(req, "sub_intent", None) or (req.action.get("sub_intent") if isinstance(req.action, dict) else None),
        "skip_minutes": getattr(req, "skip_minutes", None) if getattr(req, "skip_minutes", None) is not None else (req.action.get("skip_minutes") if isinstance(req.action, dict) else None),
        "sleep_mode": getattr(req, "sleep_mode", None) or (req.action.get("sleep_mode") if isinstance(req.action, dict) else None),
        "is_stealth": is_stealth_req,
        "stance": stance_req,
        "item_id": getattr(req, "item_id", None) if getattr(req, "item_id", None) is not None else (req.action.get("item_id") if isinstance(req.action, dict) else None),
        "target_type": getattr(req, "target_type", None) or (req.action.get("target_type") if isinstance(req.action, dict) else None),
        "target_name": getattr(req, "target_name", None) or (req.action.get("target_name") if isinstance(req.action, dict) else None),
        "target_user_id": getattr(req, "target_user_id", None) if getattr(req, "target_user_id", None) is not None else (req.action.get("target_user_id") if isinstance(req.action, dict) else None),
        "use_mode": getattr(req, "use_mode", None) or (req.action.get("use_mode") if isinstance(req.action, dict) else None),
        "spell_id": getattr(req, "spell_id", None) or (req.action.get("spell_id") if isinstance(req.action, dict) else None),
        "cast_mode": getattr(req, "cast_mode", None) or (req.action.get("cast_mode") if isinstance(req.action, dict) else None),
        "ally_target": getattr(req, "ally_target", None) or (req.action.get("ally_target") if isinstance(req.action, dict) else None),
        "imbue_element": getattr(req, "imbue_element", None) or (req.action.get("imbue_element") if isinstance(req.action, dict) else None),
        "action": req.action if isinstance(req.action, dict) else None,
        "_untrusted_client_pick": True,
        "_combat_sim_route_authorized": bool(getattr(request, "state", None) and getattr(request.state, "_combat_sim_route_authorized", False)),
        "_desire_room_route_authorized": bool(getattr(request, "state", None) and getattr(request.state, "_desire_room_route_authorized", False)),
    }
    try:
        action = await TurnService.prepare_and_roll_action(
            session_id=req.session_id,
            user_id=eff_uid,
            raw_pick=raw_pick,
            session=session,
            char=dict(char),
            choices=choices,
            enforce_explicit_mp=True,
        )
    except (PermissionError, ValueError) as e:
        if broadcast_error:
            await manager.broadcast(req.session_id, {
                "type": "STREAM_ERROR",
                "session_id": req.session_id,
                "error": str(e),
                "status_code": 400,
                **({"turn_id": _turn_id} if _turn_id else {}),
            })
            return None
        raise HTTPException(status_code=400, detail=str(e))

    if session.get("non_lethal_mode"):
        action["is_non_lethal"] = True

    mode = session["mode"]
    is_started_fn = lambda: False
    flush_buffer = None
    safe_action = serializable_action(action)
    if in_flight_entry is not None:
        in_flight_entry["action"] = safe_action

    try:
        user_settings = await adb(db.get_user_settings, eff_uid)
        stream_enabled = user_settings.get("stream_narrative", 1) == 1
        stream_callback = None

        if stream_enabled:
            stream_callback, flush_buffer, is_started_fn = await _make_ws_stream_controls(
                req.session_id,
                eff_uid,
                safe_action,
                mode,
                in_flight_entry=in_flight_entry,
                eager_start=(mode != "sync"),
            )

        heartbeat_stop = asyncio.Event()

        async def _stream_heartbeat():
            while not heartbeat_stop.is_set():
                try:
                    await asyncio.wait_for(heartbeat_stop.wait(), timeout=4.0)
                except asyncio.TimeoutError:
                    await manager.broadcast(req.session_id, {
                        "type": "HEARTBEAT",
                        "status": "processing"
                    })

        hb_task = task_supervisor.spawn(
            _stream_heartbeat(),
            name=f"ws_heartbeat_turn_{req.session_id}",
            drain_on_shutdown=False,
        )

        try:
            resolve_kwargs: dict[str, Any] = {"mode": mode, "stream_callback": stream_callback}
            if getattr(req, "autosave_periodic", None) is not None and callable(
                getattr(TurnService.resolve_action, "__call__", None)
            ):
                try:
                    if "autosave_periodic" in inspect.signature(TurnService.resolve_action).parameters:
                        resolve_kwargs["autosave_periodic"] = bool(req.autosave_periodic)
                except (TypeError, ValueError):
                    pass
            turn_response = await TurnService.resolve_action(req.session_id, eff_uid, action, **resolve_kwargs)
        finally:
            heartbeat_stop.set()
            try:
                await hb_task
            except Exception:
                pass

        if is_started_fn() and flush_buffer is not None:
            await flush_buffer()

        if getattr(turn_response, "scene_persisted", None) is not True:
            from services.turn_service import TurnService as _CanonicalTurnService
            with phase_timer.measure("db_commit_ms"):
                await _CanonicalTurnService._finalize_and_save_scene(
                    session_id=req.session_id,
                    session_obj=turn_response.session,
                    outcome=turn_response.outcome,
                    lead_char=dict(char) if char else None,
                    history=list((turn_response.session or {}).get("history", [])),
                    mode=mode,
                    is_retry=False,
                )
    except ValueError as e:
        if str(e) == "waiting_for_party":
            party = await adb(db.get_session_members, req.session_id)
            fresh_wait_sess = await adb(db.get_session, req.session_id) or session
            picks = fresh_wait_sess.get("pending_picks") or {}
            locked_cnt = len(picks)
            await manager.broadcast(req.session_id, {
                "type": "PICK_LOCKED",
                "user_id": eff_uid,
                "character_name": char["name"],
                "locked_picks": locked_cnt,
                "total": len(party),
                "waiting_count": max(0, len(party) - locked_cnt),
            })
            return {"status": "waiting_for_party", "locked_picks": locked_cnt, "total": len(party)}
        if broadcast_error or is_started_fn():
            _record_last_turn_error(req.session_id, str(e), turn_id=_turn_id)
            err_sess = await _load_error_session_snapshot(req.session_id, eff_uid)
            await manager.broadcast(req.session_id, {
                "type": "STREAM_ERROR",
                "session_id": req.session_id,
                "error": str(e),
                "status_code": 400,
                "session": err_sess,
                **({"turn_id": _turn_id} if _turn_id else {}),
            })
        if broadcast_error:
            return None
        raise
    except Exception as e:
        logger.error("Failed to resolve turn for session %s: %s", req.session_id, e, exc_info=True)
        snapshot = await adb(db.get_turn_snapshot, req.session_id)
        reason = snapshot.get("fallback_reason") if snapshot else None
        if reason == "models_unavailable":
            msg = "The generative models are currently overloaded or unavailable. Your action was saved. Please try again in a moment."
            status_code = 503
        else:
            msg = "Engine failed to resolve the turn. Please try again."
            status_code = 500
        if broadcast_error or is_started_fn():
            _record_last_turn_error(req.session_id, msg, turn_id=_turn_id)
            err_sess = await _load_error_session_snapshot(req.session_id, eff_uid)
            await manager.broadcast(req.session_id, {
                "type": "STREAM_ERROR",
                "session_id": req.session_id,
                "error": msg,
                "status_code": status_code,
                "fallback_reason": reason,
                "session": err_sess,
                **({"turn_id": _turn_id} if _turn_id else {}),
            })
        if broadcast_error:
            return None
        raise HTTPException(status_code=status_code, detail=msg)

    _LAST_TURN_ERRORS.pop(int(req.session_id), None)
    with phase_timer.measure("enrich_ms"):
        raw_fresh_session = await adb(db.get_session, req.session_id)
        pre_roster = None
        if isinstance(raw_fresh_session, dict):
            raw_fresh_copy = dict(raw_fresh_session)
            pre_roster = await adb(heal_session_before_projection, raw_fresh_copy, req.session_id)
            fresh_session = await adb(
                enrich_session_for_client,
                raw_fresh_copy,
                eff_uid,
                pre_agent_roster=pre_roster,
                pre_healed=True,
                **({"debug_reveal_all": True} if debug_reveal_all else {}),
            )
        else:
            fresh_session = await adb(
                enrich_session_for_client,
                raw_fresh_session,
                eff_uid,
                **({"debug_reveal_all": True} if debug_reveal_all else {}),
            )
        if isinstance(fresh_session, dict):
            fresh_session["in_flight_turn"] = None

    arrival_toast = (
        dict(turn_response.season_arrival_toast)
        if isinstance(getattr(turn_response, "season_arrival_toast", None), dict)
        else None
    )
    if arrival_toast and isinstance(fresh_session, dict) and isinstance(fresh_session.get("calendar"), dict):
        fresh_session["calendar"] = {**fresh_session["calendar"], "arrival_toast": dict(arrival_toast)}

    ws_session = fresh_session
    if isinstance(raw_fresh_session, dict) and _is_multiplayer_session(raw_fresh_session):
        if debug_reveal_all:
            ws_session = await adb(
                enrich_session_for_client,
                dict(raw_fresh_session),
                eff_uid,
                read_only=True,
                pre_agent_roster=pre_roster,
                pre_healed=True,
                include_personal_calendar=False,
            )
            if isinstance(ws_session, dict):
                ws_session["in_flight_turn"] = None
                if arrival_toast and isinstance(ws_session.get("calendar"), dict):
                    ws_session["calendar"] = {**ws_session["calendar"], "arrival_toast": dict(arrival_toast)}
        else:
            ws_session = strip_personal_calendar_from_session(ws_session)

    msg_type = "STREAM_END" if is_started_fn() else "NEW_SCENE"
    with phase_timer.measure("ws_broadcast_ms"):
        await manager.broadcast(req.session_id, {
            "type": msg_type,
            "session": ws_session,
            "last_action": safe_action,
            "xp_gained": turn_response.xp_gained,
            "levels_gained": turn_response.levels_gained,
            "sync_timestamp": time.time(),
            **({"season_arrival_toast": arrival_toast} if arrival_toast else {}),
            **({"turn_id": _turn_id} if _turn_id else {}),
        })

    if fresh_session.get("image_gen_enabled") and not (
        isinstance(turn_response.outcome, dict) and turn_response.outcome.get("_skip_auto_scene_image")
    ):
        _spawn_background_task(
            _trigger_scene_image_broadcast(
                req.session_id,
                fresh_session.get("scene_title", ""),
                fresh_session.get("narrative", ""),
                fresh_session.get("current_location", ""),
                fresh_session.get("scenario", "fantasy"),
                image_prompt=None,
                outcome=turn_response.outcome if isinstance(turn_response.outcome, dict) else None,
                action=action,
            )
        )

    phase_timer.commit()
    return {
        "success": True,
        "session": fresh_session,
        "action": safe_action,
        "xp_gained": turn_response.xp_gained,
        "levels_gained": turn_response.levels_gained,
        **({"season_arrival_toast": arrival_toast} if arrival_toast else {}),
    }


@router.post("/api/adventure/action")
async def execute_action(req: ActionRequest, request: Request = None):
    """Executes a player choice or custom action in an adventure session."""
    sess_row, verified_uid = await verify_session_participant(
        request, req.session_id, req.user_id, require_turn=False
    )
    eff_actor_uid = int(verified_uid or req.user_id or (sess_row or {}).get("host_user_id") or 0)
    canonical_uid = int(db.resolve_canonical_user_id(eff_actor_uid) or eff_actor_uid)
    is_dbg_reveal = await resolve_actor_debug_reveal_all(request, eff_actor_uid)

    from mechanics.combat.simulation_room import (
        COMBAT_SIM_INTENT,
        COMBAT_SIM_ROOM_NAME,
        build_combat_sim_console_choices,
        is_session_in_combat_sim,
        restore_combat_sim_vitals,
    )
    from mechanics.intimacy.desire_room import (
        DESIRE_ROOM_INTENT,
        DESIRE_ROOM_NODE_IDS,
        build_desire_room_stage_choices,
        get_desire_room_state,
        is_session_in_desire_room,
        reset_desire_room_stamina,
        resolve_desire_room_display_name,
    )
    from localization import get_combat_sim_text, get_desire_room_text

    def _extract_sim_intent_and_sub() -> tuple[str, str]:
        _dc = req.direct_choice if isinstance(req.direct_choice, dict) else {}
        _ac = req.action if isinstance(req.action, dict) else {}
        _it = str(getattr(req, "intent", None) or _ac.get("intent") or _dc.get("intent") or "").strip().lower()
        _si = str(getattr(req, "sub_intent", None) or _ac.get("sub_intent") or _dc.get("sub_intent") or "").strip().lower()
        return _it, _si

    _req_sim_intent, _req_sim_sub = _extract_sim_intent_and_sub()
    _in_sim_route_now = bool(isinstance(sess_row, dict) and is_session_in_combat_sim(sess_row))
    _in_desire_route_now = bool(isinstance(sess_row, dict) and is_session_in_desire_room(sess_row))
    if _req_sim_intent == COMBAT_SIM_INTENT and _req_sim_sub == "combat_sim_enter":
        await verify_debug_access(request)
        if request is not None and hasattr(request, "state"):
            request.state._combat_sim_route_authorized = True
    elif _req_sim_intent == COMBAT_SIM_INTENT and _req_sim_sub == "combat_sim_exit":
        if not _in_sim_route_now:
            raise HTTPException(status_code=400, detail="Not currently inside the Combat Simulation Room.")
        if request is not None and hasattr(request, "state"):
            request.state._combat_sim_route_authorized = True
    elif _req_sim_intent == COMBAT_SIM_INTENT and _req_sim_sub == "combat_sim_restore":
        if not _in_sim_route_now:
            raise HTTPException(status_code=400, detail="Combat Simulator restore is only available inside the simulation room.")
        async with distributed_session_lock(req.session_id):
            def _instant_sim_restore_tx() -> tuple[dict[str, Any], list[dict[str, Any]]]:
                with db.UnitOfWork() as _rst_conn:
                    live_s = db.get_session(req.session_id)
                    if not live_s:
                        raise LookupError("Session not found")
                    if not is_session_in_combat_sim(live_s):
                        raise ValueError("Not currently inside the Combat Simulation Room.")
                    active_e = [
                        e for e in (live_s.get("nearby_enemies") or [])
                        if isinstance(e, dict) and int(e.get("hp", 1) or 0) > 0
                    ]
                    if active_e:
                        raise ValueError("Finish the current simulation bout before using the Vitals Reset Pod.")
                    restore_combat_sim_vitals(req.session_id, conn=_rst_conn)
                    _sim_lang = str(live_s.get("narration_language") or live_s.get("language") or "en")
                    _restore_lbl = get_combat_sim_text("restore_label", _sim_lang)
                    _restore_notice = get_combat_sim_text("restore_notice", _sim_lang)
                    _room_nm = str(live_s.get("scene_title") or get_combat_sim_text("room_name", _sim_lang))
                    _hist = list(live_s.get("history") or [])
                    _hist.append(
                        {
                            "type": "action",
                            "label": _restore_lbl,
                            "stat": "FREE",
                            "tier": "free",
                            "tier_label": "FREE",
                            "outcome_narrative": _restore_notice,
                            "next_narrative": "",
                            "scene_title": _room_nm,
                            "location": COMBAT_SIM_ROOM_NAME,
                            "is_combat_sim": True,
                        }
                    )
                    _console_choices = build_combat_sim_console_choices(_sim_lang)
                    db.save_session_scene(
                        req.session_id,
                        _room_nm,
                        str(live_s.get("narrative") or ""),
                        _console_choices,
                        _hist,
                        nearby_enemies=[],
                        combat_threat_ledger={},
                        combat_boss_telegraph={},
                    )
                    return dict(db.get_session(req.session_id) or live_s), _console_choices

            try:
                _rst_sess, _ = await adb(_instant_sim_restore_tx)
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            invalidate_examine_cache(req.session_id)
            _enriched_rst = await adb(
                enrich_session_for_client,
                _rst_sess,
                eff_actor_uid,
                **({"debug_reveal_all": True} if is_dbg_reveal else {}),
            )
            _ws_rst = strip_personal_calendar_from_session(_enriched_rst) if _is_multiplayer_session(_rst_sess) else _enriched_rst
            await manager.broadcast(
                req.session_id,
                {"type": "NEW_SCENE", "session": serializable_action(_ws_rst)},
            )
            return {
                "status": "resolved",
                "instant_restore": True,
                "session": serializable_action(_enriched_rst),
            }
    elif _req_sim_intent == DESIRE_ROOM_INTENT and _req_sim_sub == "desire_room_enter":
        await verify_debug_access(request)
        _rst_char = await adb(db.get_character, eff_actor_uid, session_id=req.session_id)
        from mechanics.characters.rosters.origin_mode import is_child_player_profile

        if is_child_player_profile(sess_row, _rst_char):
            raise HTTPException(status_code=403, detail="Room of Desires is restricted to adult characters.")
        if request is not None and hasattr(request, "state"):
            request.state._desire_room_route_authorized = True
    elif _req_sim_intent == DESIRE_ROOM_INTENT and _req_sim_sub == "desire_room_exit":
        if not _in_desire_route_now:
            raise HTTPException(status_code=400, detail="Not currently inside the Room of Desires.")
        if request is not None and hasattr(request, "state"):
            request.state._desire_room_route_authorized = True
    elif _req_sim_intent == DESIRE_ROOM_INTENT and _req_sim_sub == "desire_room_reset_stamina":
        if not _in_desire_route_now:
            raise HTTPException(status_code=400, detail="Room of Desires stamina reset is only available inside the Room of Desires.")
        async with distributed_session_lock(req.session_id):
            def _instant_desire_reset_tx() -> tuple[dict[str, Any], list[dict[str, Any]]]:
                with db.UnitOfWork() as _des_conn:
                    live_s = db.get_session(req.session_id)
                    if not live_s:
                        raise LookupError("Session not found")
                    if not is_session_in_desire_room(live_s):
                        raise ValueError("Not currently inside the Room of Desires.")
                    d_state = get_desire_room_state(req.session_id, session=live_s, conn=_des_conn)
                    if str((d_state or {}).get("phase") or "").strip().lower() != "active":
                        raise ValueError("Reset Stamina is only available after partners have spawned.")
                    fresh_phys = reset_desire_room_stamina(req.session_id, conn=_des_conn)
                    fresh_live_s = dict(db.get_session(req.session_id) or live_s)
                    _des_lang = str(fresh_live_s.get("narration_language") or fresh_live_s.get("language") or "en")
                    _reset_lbl = get_desire_room_text("reset_stamina", _des_lang)
                    _reset_notice = get_desire_room_text("reset_stamina_notice", _des_lang)
                    _disp_loc = resolve_desire_room_display_name(
                        str((d_state or {}).get("theme") or "normal"),
                        player_gender=str((d_state or {}).get("player_gender") or "male"),
                        language=_des_lang,
                        node_id=str(fresh_live_s.get("current_node_id") or ""),
                    )
                    _room_nm = str(fresh_live_s.get("scene_title") or _disp_loc)
                    _hist = list(fresh_live_s.get("history") or [])
                    _hist.append(
                        {
                            "type": "action",
                            "label": _reset_lbl,
                            "stat": "FREE",
                            "tier": "free",
                            "tier_label": "FREE",
                            "outcome_narrative": _reset_notice,
                            "next_narrative": "",
                            "scene_title": _room_nm,
                            "location": _disp_loc,
                            "is_desire_room": True,
                        }
                    )
                    _next_choices = build_desire_room_stage_choices(
                        req.session_id,
                        session=fresh_live_s,
                        physical_state=fresh_phys,
                        language=_des_lang,
                        conn=_des_conn,
                    )
                    db.save_session_scene(
                        req.session_id,
                        _room_nm,
                        str(fresh_live_s.get("narrative") or ""),
                        _next_choices,
                        _hist,
                    )
                    return dict(db.get_session(req.session_id) or fresh_live_s), _next_choices

            try:
                _des_sess, _ = await adb(_instant_desire_reset_tx)
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            invalidate_examine_cache(req.session_id)
            _enriched_des = await adb(
                enrich_session_for_client,
                _des_sess,
                eff_actor_uid,
                **({"debug_reveal_all": True} if is_dbg_reveal else {}),
            )
            _ws_des = strip_personal_calendar_from_session(_enriched_des) if _is_multiplayer_session(_des_sess) else _enriched_des
            await manager.broadcast(
                req.session_id,
                {"type": "NEW_SCENE", "session": serializable_action(_ws_des)},
            )
            return {
                "status": "resolved",
                "instant_restore": True,
                "session": serializable_action(_enriched_des),
            }
    elif _in_desire_route_now and (
        _req_sim_intent == "fast_travel"
        or (
            _req_sim_intent == "movement"
            and bool(
                (isinstance(req.direct_choice, dict) and req.direct_choice.get("target_node_id"))
                or (isinstance(req.action, dict) and req.action.get("target_node_id"))
            )
            and not (
                str((sess_row or {}).get("current_node_id") or "").strip() in DESIRE_ROOM_NODE_IDS
                and str(
                    (req.direct_choice.get("target_node_id") if isinstance(req.direct_choice, dict) else None)
                    or (req.action.get("target_node_id") if isinstance(req.action, dict) else None)
                    or ""
                ).strip()
                in DESIRE_ROOM_NODE_IDS
            )
        )
    ):
        _blk_lang_d = str((sess_row or {}).get("narration_language") or (sess_row or {}).get("language") or "en")
        raise HTTPException(status_code=400, detail=get_desire_room_text("blocked_travel", _blk_lang_d))
    elif _in_sim_route_now and (
        _req_sim_intent == "fast_travel"
        or (_req_sim_intent == "movement" and bool(
            (isinstance(req.direct_choice, dict) and req.direct_choice.get("target_node_id"))
            or (isinstance(req.action, dict) and req.action.get("target_node_id"))
        ))
    ):
        _blk_lang = str((sess_row or {}).get("narration_language") or (sess_row or {}).get("language") or "en")
        raise HTTPException(status_code=400, detail=get_combat_sim_text("blocked_travel", _blk_lang))

    async def _exec(idem_handle=None):
        check_llm_rate_limit(
            request,
            canonical_uid,
            bucket="turn",
            capacity=4.0,
            refill_per_sec=0.2,
        )
        if not bool(getattr(req, "async_ws", False)):
            return await _execute_action_locked(
                req,
                request,
                broadcast_error=False,
                **({"debug_reveal_all": True} if is_dbg_reveal else {}),
            )

        async with distributed_session_lock(req.session_id):
            if _get_active_in_flight_turn(req.session_id) is not None:
                raise HTTPException(status_code=409, detail="A turn is already in progress for this session.")

            session_row = await adb(db.get_session, req.session_id)
            if not session_row:
                raise HTTPException(status_code=404, detail="Session not found")
            session, v_uid = await verify_session_participant(
                request, req.session_id, req.user_id, require_turn=True, session=session_row
            )
            eff_uid = v_uid or req.user_id
            if session["status"] != "active":
                raise HTTPException(status_code=400, detail="Session is not active")
            char = await adb(db.get_character, eff_uid)
            if not char:
                raise HTTPException(status_code=404, detail="Character not found")

            raw_choices = session.get("choices") or []
            has_action_payload = (
                req.choice_index is not None
                or bool((req.custom_action_text or "").strip())
                or bool(req.direct_choice)
                or bool(isinstance(req.action, dict) and req.action)
            )
            if not has_action_payload:
                raise HTTPException(status_code=400, detail="No action specified")
            if req.choice_index is not None and raw_choices and not (0 <= int(req.choice_index) < len(raw_choices)):
                raise HTTPException(status_code=400, detail="Invalid choice index")

            if session.get("mode") == "sync":
                members = await adb(db.get_session_members, req.session_id) or []
                picks = session.get("pending_picks") or {}
                combined_keys = {str(k) for k in picks.keys()} | {str(eff_uid)}
                if len(members) > 1 and len(combined_keys) < len(members):
                    return await _execute_action_locked(
                        req,
                        request,
                        broadcast_error=False,
                        pre_locked=True,
                        **({"debug_reveal_all": True} if is_dbg_reveal else {}),
                    )

            turn_id = f"turn_{req.session_id}_{int(time.time() * 1000)}"
            preview_label = (req.custom_action_text or "").strip()
            if not preview_label and req.choice_index is not None and raw_choices:
                chosen_preview = raw_choices[int(req.choice_index)]
                if isinstance(chosen_preview, dict):
                    preview_label = str(chosen_preview.get("label") or chosen_preview.get("text") or "").strip()
                elif isinstance(chosen_preview, str):
                    preview_label = chosen_preview.strip()
            if not preview_label and isinstance(req.action, dict):
                preview_label = str(req.action.get("label") or req.action.get("text") or req.action.get("custom_action_text") or "").strip()

            entry: dict[str, Any] = {
                "turn_id": turn_id,
                "user_id": eff_uid,
                "status": "resolving",
                "action": {"user_id": eff_uid, "label": preview_label or "Action"},
                "started_at": time.time(),
                "cancelled_by_endpoint": False,
                "task": None,
            }
            _IN_FLIGHT_TURN_TASKS[req.session_id] = entry
            _LAST_TURN_ERRORS.pop(int(req.session_id), None)

        async def _run_action_coro():
            await _execute_action_locked(
                req,
                request,
                in_flight_entry=entry,
                broadcast_error=True,
                **({"debug_reveal_all": True} if is_dbg_reveal else {}),
            )

        return launch_in_flight_ws_task(
            req.session_id,
            eff_uid,
            entry,
            _run_action_coro,
            http_error_fallback="Failed to execute action",
            unhandled_error_prefix="Engine failed to resolve the turn",
            log_label="turn",
            idem_handle=idem_handle,
        )

    return await run_idempotent_mutation(
        request,
        canonical_uid,
        "/api/adventure/action",
        _exec,
    )


@router.get("/api/adventure/examine")
async def examine_adventure_scene(
    session_id: int,
    user_id: int,
    include_prose: bool = False,
    request: Request = None,
):
    """Zero-turn read-only scene inspection snapshot + optional cached async sensory prose."""
    _, verified_uid = await verify_session_participant(request, session_id, user_id)
    check_llm_rate_limit(
        request,
        verified_uid or user_id,
        bucket="utility_llm",
        capacity=6.0,
        refill_per_sec=0.25,
    )
    from services.examine_service import get_examine_payload
    try:
        return await get_examine_payload(session_id, user_id, include_prose=bool(include_prose))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/api/adventure/toggle_stealth")
async def toggle_adventure_stealth(req: ToggleStealthRequest, request: Request = None):
    """Toggles persistent stealth stance ON/OFF for an active adventure session."""
    await verify_session_participant(request, req.session_id, req.user_id)
    is_dbg_reveal = await resolve_actor_debug_reveal_all(request, req.user_id)
    async with distributed_session_lock(req.session_id):
        session_row = await adb(db.get_session, req.session_id)
        if not session_row:
            raise HTTPException(status_code=404, detail="Session not found")

        session = dict(session_row)
        if session["status"] != "active":
            raise HTTPException(status_code=400, detail="Session is not active")

        from mechanics.stealth import (
            toggle_stealth_stance,
            is_actor_hidden,
            project_stealth_state_for_user,
            get_alert_badge_data,
            sync_stealth_choices_for_toggle,
        )
        currently_hidden = is_actor_hidden(session, req.user_id)
        new_active = req.active if req.active is not None else not currently_hidden
        toggle_stealth_stance(session, new_active, user_id=req.user_id)
        updated_choices = await adb(sync_stealth_choices_for_toggle, session, req.user_id, bool(new_active))
        await adb(db.update_session, req.session_id, stealth_state=session["stealth_state"], choices=updated_choices)
        try:
            invalidate_examine_cache(req.session_id)
        except Exception:
            pass
        raw_fresh = await adb(db.get_session, req.session_id)
        fresh = await adb(
            enrich_session_for_client,
            dict(raw_fresh),
            req.user_id,
            **({"debug_reveal_all": True} if is_dbg_reveal else {}),
        )
        if _is_multiplayer_session(raw_fresh):
            if is_dbg_reveal:
                ws_fresh = await adb(
                    enrich_session_for_client,
                    dict(raw_fresh),
                    req.user_id,
                    read_only=True,
                    include_personal_calendar=False,
                )
            else:
                ws_fresh = strip_personal_calendar_from_session(fresh)
        else:
            ws_fresh = fresh

        projected_st = project_stealth_state_for_user(session, req.user_id)
        badge_data = get_alert_badge_data(
            projected_st.get("detection_meter", 0),
            is_hidden=projected_st.get("is_hidden", False),
        )

        await manager.broadcast(req.session_id, {
            "type": "STEALTH_STATE_UPDATED",
            "user_id": req.user_id,
            "stealth_state": projected_st,
            "stealth_badge": badge_data,
            "choices": ws_fresh.get("choices", []),
            "session": ws_fresh,
        })

        return {
            "success": True,
            "stealth_state": projected_st,
            "stealth_badge": badge_data,
            "choices": fresh.get("choices", []),
            "session": fresh,
        }


@router.post("/api/adventure/toggle_non_lethal")
async def toggle_adventure_non_lethal(req: ToggleNonLethalRequest, request: Request = None):
    """Toggles persistent non-lethal combat mode ON/OFF for an active adventure session."""
    await verify_session_participant(request, req.session_id, req.user_id)
    is_dbg_reveal = await resolve_actor_debug_reveal_all(request, req.user_id)
    async with distributed_session_lock(req.session_id):
        session_row = await adb(db.get_session, req.session_id)
        if not session_row:
            raise HTTPException(status_code=404, detail="Session not found")

        session = dict(session_row)
        if session["status"] != "active":
            raise HTTPException(status_code=400, detail="Session is not active")

        cur_val = bool(session.get("non_lethal_mode", False))
        new_val = req.active if req.active is not None else not cur_val
        await adb(db.update_session, req.session_id, extra={"non_lethal_mode": new_val})
        raw_fresh = await adb(db.get_session, req.session_id)
        fresh = await adb(
            enrich_session_for_client,
            dict(raw_fresh),
            req.user_id,
            **({"debug_reveal_all": True} if is_dbg_reveal else {}),
        )
        if _is_multiplayer_session(raw_fresh):
            if is_dbg_reveal:
                ws_fresh = await adb(
                    enrich_session_for_client,
                    dict(raw_fresh),
                    req.user_id,
                    read_only=True,
                    include_personal_calendar=False,
                )
            else:
                ws_fresh = strip_personal_calendar_from_session(fresh)
        else:
            ws_fresh = fresh

        await manager.broadcast(req.session_id, {
            "type": "SESSION_UPDATED",
            "session": ws_fresh,
            "non_lethal_mode": new_val,
        })

        return {
            "success": True,
            "session_id": req.session_id,
            "non_lethal_mode": new_val,
            "session": fresh,
        }


async def _execute_retry_narration_locked(
    req: RetryAdventureRequest,
    uid: int | None,
    *,
    in_flight_entry: dict[str, Any] | None = None,
    broadcast_error: bool = False,
    pre_locked: bool = False,
    session_row: dict[str, Any] | None = None,
    debug_reveal_all: bool = False,
) -> dict | None:
    lock_ctx = nullcontext() if pre_locked else distributed_session_lock(req.session_id)
    _turn_id = (in_flight_entry or {}).get("turn_id")
    async with lock_ctx:
        if not check_in_flight_guard(req.session_id, in_flight_entry, pre_locked=pre_locked):
            return None
        if session_row is None:
            session_row = await adb(db.get_session, req.session_id)
        if not session_row:
            await fail_or_broadcast_error(
                req.session_id, 404, "Session not found", broadcast_error=broadcast_error, turn_id=_turn_id
            )
            return None

        session = dict(session_row)
        eff_uid = uid or session.get("host_user_id")
        _, party = await adb(db.preload_turn_party_bundle, req.session_id)
        if not party and eff_uid:
            c = await adb(db.get_character, eff_uid, session_id=req.session_id)
            if c:
                inv = await adb(db.get_inventory, eff_uid, char=c)
                party = [(dict(c), list(inv or []))]

        actor_char = party[0][0] if party else {"user_id": eff_uid or 0, "name": "Adventurer", "max_hp": 100, "per_": 5, "luk": 5}
        is_started_fn = lambda: False
        flush_buffer = None
        stream_callback = None
        if in_flight_entry is not None:
            retry_action = dict(in_flight_entry.get("action") or {"label": "Regenerating scene..."})
            user_settings = await adb(db.get_user_settings, eff_uid) if eff_uid else {}
            if (user_settings or {}).get("stream_narrative", 1) == 1:
                stream_callback, flush_buffer, is_started_fn = await _make_ws_stream_controls(
                    req.session_id,
                    int(eff_uid or 0),
                    retry_action,
                    str(session.get("mode") or "solo"),
                    in_flight_entry=in_flight_entry,
                    eager_start=False,
                )

        heartbeat_stop = asyncio.Event()

        async def _retry_heartbeat():
            while not heartbeat_stop.is_set():
                try:
                    await asyncio.wait_for(heartbeat_stop.wait(), timeout=4.0)
                except asyncio.TimeoutError:
                    await manager.broadcast(req.session_id, {
                        "type": "HEARTBEAT",
                        "status": "processing",
                    })

        hb_task = (
            task_supervisor.spawn(
                _retry_heartbeat(),
                name=f"ws_heartbeat_retry_{req.session_id}",
                drain_on_shutdown=False,
            )
            if in_flight_entry is not None
            else None
        )
        try:
            retry_kwargs: dict[str, Any] = {}
            if stream_callback is not None:
                retry_kwargs["stream_callback"] = stream_callback
            if getattr(req, "autosave_periodic", None) is not None:
                try:
                    if "autosave_periodic" in inspect.signature(TurnService.retry_narration).parameters:
                        retry_kwargs["autosave_periodic"] = bool(req.autosave_periodic)
                except (TypeError, ValueError):
                    pass
            turn_response = await TurnService.retry_narration(req.session_id, eff_uid, **retry_kwargs)
            if is_started_fn() and flush_buffer is not None:
                await flush_buffer()
            if getattr(turn_response, "scene_persisted", None) is not True:
                from services.turn_service import TurnService as _CanonicalTurnService
                await _CanonicalTurnService._finalize_and_save_scene(
                    session_id=req.session_id,
                    session_obj=session,
                    outcome=turn_response.outcome,
                    lead_char=dict(actor_char) if actor_char else None,
                    history=list((turn_response.session or {}).get("history", [])),
                    mode=session.get("mode"),
                    is_retry=True,
                )
        except Exception as e:
            logger.error(f"Error retrying adventure scene: {e}")
            snapshot = await adb(db.get_turn_snapshot, req.session_id)
            reason = snapshot.get("fallback_reason") if snapshot else None
            if reason == "models_unavailable":
                msg = "The generative models are currently overloaded or unavailable. Please try again in a moment."
                status_code = 503
            else:
                msg = "Failed to retry scene. Please try again."
                status_code = 500
            if broadcast_error or is_started_fn():
                _record_last_turn_error(req.session_id, msg, turn_id=_turn_id)
                err_sess = await _load_error_session_snapshot(req.session_id, eff_uid)
                await manager.broadcast(req.session_id, {
                    "type": "STREAM_ERROR",
                    "session_id": req.session_id,
                    "error": msg,
                    "status_code": status_code,
                    "fallback_reason": reason,
                    "session": err_sess,
                    **({"turn_id": _turn_id} if _turn_id else {}),
                })
            if broadcast_error:
                return None
            raise HTTPException(status_code=status_code, detail=msg)
        finally:
            heartbeat_stop.set()
            if hb_task is not None:
                try:
                    await hb_task
                except Exception:
                    pass

        _LAST_TURN_ERRORS.pop(int(req.session_id), None)
        updated_session = await adb(db.get_session, req.session_id)
        enriched_session = await adb(
            enrich_session_for_client,
            updated_session,
            eff_uid,
            **({"debug_reveal_all": True} if debug_reveal_all else {}),
        )
        if isinstance(enriched_session, dict):
            enriched_session["in_flight_turn"] = None

        ws_session = enriched_session
        if _is_multiplayer_session(updated_session):
            if debug_reveal_all:
                ws_session = await adb(
                    enrich_session_for_client,
                    updated_session,
                    eff_uid,
                    read_only=True,
                    include_personal_calendar=False,
                )
                if isinstance(ws_session, dict):
                    ws_session["in_flight_turn"] = None
            else:
                ws_session = strip_personal_calendar_from_session(ws_session)

        msg_type = "STREAM_END" if is_started_fn() else "NEW_SCENE"
        await manager.broadcast(req.session_id, {
            "type": msg_type,
            "session": ws_session,
            "sync_timestamp": time.time(),
            **({"turn_id": _turn_id} if _turn_id else {}),
        })

        if enriched_session.get("image_gen_enabled"):
            _spawn_background_task(
                _trigger_scene_image_broadcast(
                    req.session_id,
                    enriched_session.get("scene_title", ""),
                    enriched_session.get("narrative", ""),
                    enriched_session.get("current_location", ""),
                    enriched_session.get("scenario", "fantasy"),
                    image_prompt=None,
                    outcome=turn_response.outcome
                    if isinstance(getattr(turn_response, "outcome", None), dict)
                    else None,
                )
            )

        return {"success": True, "session": enriched_session}


async def _execute_opening_retry_locked(
    req: RetryAdventureRequest,
    uid: int | None,
    *,
    session_row: dict[str, Any] | None = None,
    in_flight_entry: dict[str, Any] | None = None,
    broadcast_error: bool = False,
    pre_locked: bool = False,
    debug_reveal_all: bool = False,
) -> dict | None:
    lock_ctx = nullcontext() if pre_locked else distributed_session_lock(req.session_id)
    _turn_id = (in_flight_entry or {}).get("turn_id")
    async with lock_ctx:
        if not check_in_flight_guard(req.session_id, in_flight_entry, pre_locked=pre_locked):
            return None

        if session_row is None:
            session_row = await adb(db.get_session, req.session_id)
        if not session_row:
            await fail_or_broadcast_error(
                req.session_id, 404, "Session not found", broadcast_error=broadcast_error, turn_id=_turn_id
            )
            return None

        session = dict(session_row)
        eff_uid = uid or session.get("host_user_id")
        _, party = await adb(db.preload_turn_party_bundle, req.session_id)
        if not party and eff_uid:
            c = await adb(db.get_character, eff_uid, session_id=req.session_id)
            if c:
                inv = await adb(db.get_inventory, eff_uid, char=c)
                party = [(dict(c), list(inv or []))]

        actor_char = party[0][0] if party else {"user_id": eff_uid or 0, "name": "Adventurer", "max_hp": 100, "per_": 5, "luk": 5}

        # Turn 0: Opening scene retry
        # Capture Anomalous scenario starting faction, origin, hook, and calendar anchor BEFORE reset wipes child tables
        import json as _rt_json
        from mechanics.characters.rosters.origin_mode import is_child_player_profile
        from mechanics.narrative.hooks import hydrate_opening_hook, resolve_and_lock_opening_hook
        from mechanics.social.factions.factions_engine import ensure_session_factions_seeded
        from mechanics.world.locations.graph_seeder import ensure_session_spatial_graph_seeded
        from mechanics.characters.rosters.population_seeder import (
            ensure_world_population_seeded,
            is_population_seeding_supported,
        )
        from mechanics.world.venues.world_forge_seeder import forge_world_state

        _retry_scen = str(session.get("scenario") or "fantasy")
        _prev_extra = session.get("extra") if isinstance(session.get("extra"), dict) else {}
        _prev_fac_state = session.get("anomalous_faction_state") if isinstance(session.get("anomalous_faction_state"), dict) else {}
        _prev_origin = str(session.get("origin_mode") or "")
        _prev_grade = str(session.get("student_grade") or "Sophomore")
        _prev_faction = str(
            session.get("anomalous_starting_faction")
            or _prev_fac_state.get("faction_archetype_key")
            or ("student_freelancer" if _prev_origin == "student" else "public_agency")
        )
        _prev_hook_id = str(
            session.get("selected_starting_hook_id") or _prev_extra.get("selected_starting_hook_id") or ""
        ).strip()
        if _prev_hook_id.lower() == "random":
            _prev_hook_id = ""
        _prev_cal_state = session.get("calendar_state") if isinstance(session.get("calendar_state"), dict) else {}
        _has_cal_anchor = isinstance(_prev_cal_state.get("anchor"), dict) and bool(_prev_cal_state.get("anchor"))
        _eff_academic_origin = _prev_origin or (
            _prev_faction if scenario_data.is_anomalous_high_school_scenario(_retry_scen) else ""
        )
        _retry_user_settings = await adb(db.get_user_settings, eff_uid) if eff_uid else {}
        _retry_char_app: dict[str, Any] = {}
        if isinstance(actor_char, dict):
            raw_r_app = actor_char.get("appearance")
            if isinstance(raw_r_app, dict):
                _retry_char_app = raw_r_app
            elif isinstance(raw_r_app, str) and raw_r_app.strip():
                try:
                    parsed_r_app = _rt_json.loads(raw_r_app)
                    if isinstance(parsed_r_app, dict):
                        _retry_char_app = parsed_r_app
                except (ValueError, TypeError):
                    _retry_char_app = {}
        _is_child_retry = is_child_player_profile(
            {
                **session,
                "origin_mode": _prev_origin,
                "player_age_group": (_retry_user_settings or {}).get("player_age_group")
                or _retry_char_app.get("age_group"),
            },
            actor_char if isinstance(actor_char, dict) else None,
        )

        # Purge Turn 0 child rows + all previously granted starting props so stale entities/props never bleed into fresh scene rolls
        pre_retry_snap = await adb(db.snapshot_opening_retry_state, req.session_id)
        await adb(db.reset_session_for_opening_retry, req.session_id, eff_uid or 0)
        try:
            session = dict(await adb(db.get_session, req.session_id) or session)
            _, reloaded_party = await adb(db.preload_turn_party_bundle, req.session_id)
            if not reloaded_party and eff_uid:
                c = await adb(db.get_character, eff_uid, session_id=req.session_id)
                if c:
                    inv = await adb(db.get_inventory, eff_uid, char=c)
                    reloaded_party = [(dict(c), list(inv or []))]
            if reloaded_party:
                party = reloaded_party
            elif not party:
                party = []
            actor_char = party[0][0] if party else actor_char
            _retry_char_name = actor_char.get("name", "") if isinstance(actor_char, dict) else ""
            session["current_npcs"] = []
            session["dialogue_partner"] = None
            session["nearby_enemies"] = []
            if _prev_origin:
                session["origin_mode"] = _prev_origin

            # Step 3: Re-seed factions and spatial graph before resolving hook.
            await adb(ensure_session_factions_seeded, req.session_id, _retry_scen)
            await adb(ensure_session_spatial_graph_seeded, req.session_id, _retry_scen, char_name=_retry_char_name)

            # Step 4: Resolve and lock opening hook ONCE (preserving explicit hook; re-rolling random).
            hook_ctx = await adb(
                resolve_and_lock_opening_hook,
                session,
                scenario_key=_retry_scen,
                char_name=_retry_char_name,
                faction_key=_prev_faction if scenario_data.is_anomalous_incursions_scenario(_retry_scen) else None,
                hook_id=_prev_hook_id or None,
                is_child=_is_child_retry,
                persist_db=True,
            )

            # Step 5: Anomalous bootstrap reuses locked hook_ctx (no double-roll).
            if scenario_data.is_anomalous_incursions_scenario(_retry_scen):
                from mechanics.world.events.anomalous import bootstrap_anomalous_session
                await adb(
                    db.call_with_supported_kwargs,
                    bootstrap_anomalous_session,
                    req.session_id,
                    _retry_scen,
                    eff_uid or 0,
                    _prev_faction,
                    _retry_char_name,
                    _prev_origin,
                    _prev_grade,
                    starting_hook_id=hook_ctx.get("hook_id") or hook_ctx.get("id") or (_prev_hook_id or None),
                    hook_ctx=hook_ctx,
                )
                session = dict(await adb(db.get_session, req.session_id) or session)
                if _prev_origin and not session.get("origin_mode"):
                    session["origin_mode"] = _prev_origin
                session["current_npcs"] = []
                session["dialogue_partner"] = None
                session["nearby_enemies"] = []

            # Step 6: Seed world population (Turn 0) & forge macro world state.
            if is_population_seeding_supported(_retry_scen):
                await adb(
                    ensure_world_population_seeded, req.session_id, _retry_scen, session=session, turn_number=0
                )
            await forge_world_state(session, party)

            # Step 7: Re-seed academics with locked starting_minute if session has a calendar anchor.
            if _has_cal_anchor:
                def _reseed_academic_retry_sync() -> None:
                    from mechanics.academics import attendance as _acad_attendance
                    import localization as _retry_loc

                    acad_party: list[dict[str, Any]] = []
                    for _pc_entry in (party or ()):
                        _pc_row = _pc_entry[0] if isinstance(_pc_entry, (tuple, list)) and _pc_entry else _pc_entry
                        if isinstance(_pc_row, dict):
                            _p_uid = _pc_row.get("user_id") if _pc_row.get("user_id") is not None else (eff_uid or 0)
                            acad_party.append({
                                "user_id": int(_p_uid),
                                "actor_key": f"player:{int(_p_uid)}",
                                "display_name": str(_pc_row.get("name") or "Student"),
                                "name": str(_pc_row.get("name") or "Student"),
                                "char_id": _pc_row.get("id"),
                            })
                    _start_min = (
                        int(hook_ctx["starting_minute"])
                        if hook_ctx.get("starting_minute") is not None
                        else int(session.get("current_minute") if session.get("current_minute") is not None else 480)
                    )
                    with db.UnitOfWork():
                        _init_res = _acad_attendance.initialize_academic_session(
                            req.session_id,
                            _retry_scen,
                            _eff_academic_origin,
                            acad_party,
                            _start_min,
                            turn_number=0,
                        )
                        if _init_res and _init_res.get("initialized"):
                            _r_lang = str(session.get("narration_language") or session.get("language") or "en")
                            db.upsert_quest(
                                req.session_id,
                                quest_id=f"acad_main_{req.session_id}",
                                quest_type=_retry_loc.get_academic_string("academic_main_badge", language=_r_lang),
                                title=_retry_loc.get_academic_string("academic_year_title", language=_r_lang),
                                objective="Complete all four school terms from Autumn Term 1 through the Final Exam in Term 4.",
                                progress="Term 1 Autumn",
                                status="Active",
                                reward_xp=250,
                                reward_gold=100,
                                is_story_quest=0,
                                clues_required=0,
                                sub_objectives=[
                                    {"id": 1, "label": "Term 1 Autumn", "status": "active", "completed": False},
                                    {"id": 2, "label": "Term 2 Winter", "status": "pending", "completed": False},
                                    {"id": 3, "label": "Term 3 Spring", "status": "pending", "completed": False},
                                    {"id": 4, "label": "Term 4 Final Exam", "status": "pending", "completed": False},
                                ],
                            )

                await adb(_reseed_academic_retry_sync)

            # Step 8: Hydrate opening hook deterministically inside one UnitOfWork.
            hydrated = await adb(
                hydrate_opening_hook,
                session,
                party,
                hook_ctx,
                is_child=_is_child_retry,
                persist_db=True,
            )
            if _prev_hook_id.lower().startswith("random:"):
                _prev_rand_tok = _prev_hook_id.lower()
                await adb(db.update_session, req.session_id, extra={"selected_starting_hook_id": _prev_rand_tok})
                if not isinstance(session.get("extra"), dict):
                    session["extra"] = {}
                session["extra"]["selected_starting_hook_id"] = _prev_rand_tok
                session["selected_starting_hook_id"] = _prev_rand_tok
            elif not _prev_hook_id:
                await adb(db.update_session, req.session_id, extra={"selected_starting_hook_id": None})
                session.pop("selected_starting_hook_id", None)
                if isinstance(session.get("extra"), dict):
                    session["extra"].pop("selected_starting_hook_id", None)
            if hydrated.prop_results:
                _, reloaded_party_after = await adb(db.preload_turn_party_bundle, req.session_id)
                if reloaded_party_after:
                    party = reloaded_party_after
                    actor_char = party[0][0] if party else actor_char

            pending_tc_delta = int(getattr(getattr(hydrated, "tactical", None), "threat_clock_delta_pending", 0) or 0)
            retry_weather_policy = str(hook_ctx.get("weather_policy") or "live")

            async def _run_eager_retry_plan(sq_qid: str) -> Any:
                try:
                    from mechanics.narrative.quests.chapter_plan import compile_or_apply_eager_quest_plan
                    return await compile_or_apply_eager_quest_plan(
                        req.session_id, sq_qid, timeout_seconds=25.0, defer_apply=True
                    )
                except Exception as _bg_retry_err:
                    logger.debug("Ch.1 retry eager ChapterPlan skipped: %s", _bg_retry_err)
                    return None

            # Step 9 + 9b + 10: Story quest & Campaign Spine, deferred threat clock delta, opening scene generation.
            sq_retry = await adb(game_engine.ensure_story_quest_exists, session)
            sq_retry_id = str((sq_retry or {}).get("quest_id") or "")
            if pending_tc_delta > 0 and sq_retry:
                from mechanics.narrative.quests.threat_clock import apply_opening_hook_threat_clock_delta
                await adb(
                    apply_opening_hook_threat_clock_delta,
                    req.session_id,
                    pending_tc_delta,
                    current_day=int(session.get("current_day") or 1),
                    current_minute=int(session.get("current_minute") or 480),
                )
            if sq_retry_id:
                scene, eager_retry_plan = await asyncio.gather(
                    game_engine.generate_opening_scene(
                        session, party, hook_ctx=hook_ctx, hydrated=hydrated
                    ),
                    _run_eager_retry_plan(sq_retry_id),
                )
                if eager_retry_plan:
                    try:
                        from mechanics.narrative.quests.chapter_plan import apply_chapter_plan_to_dossier
                        await adb(apply_chapter_plan_to_dossier, req.session_id, sq_retry_id, eager_retry_plan)
                    except Exception as _apply_retry_err:
                        logger.debug("Ch.1 retry eager ChapterPlan apply skipped: %s", _apply_retry_err)
            else:
                scene = await game_engine.generate_opening_scene(
                    session, party, hook_ctx=hook_ctx, hydrated=hydrated
                )
            # Step 11: Commit opening scene preserving authoritative enemies, cast, and weather policy.
            await TurnService.commit_opening_scene(
                req.session_id,
                session,
                party,
                scene,
                char_row=actor_char if isinstance(actor_char, dict) else None,
                scenario_key=_retry_scen,
                weather_policy=retry_weather_policy,
            )
        except Exception as e:
            logger.error(f"Error retrying opening scene: {e}", exc_info=True)
            if pre_retry_snap is not None:
                try:
                    await adb(db.restore_opening_retry_state, pre_retry_snap)
                except Exception as restore_err:
                    logger.warning("Failed restoring Turn-0 retry state for session %s: %s", req.session_id, restore_err)
            msg = "Failed to retry opening scene. Please try again."
            if broadcast_error:
                _record_last_turn_error(req.session_id, msg, turn_id=_turn_id)
                err_sess = await _load_error_session_snapshot(req.session_id, eff_uid)
                await manager.broadcast(req.session_id, {
                    "type": "STREAM_ERROR",
                    "session_id": req.session_id,
                    "error": msg,
                    "status_code": 500,
                    "session": err_sess,
                    **({"turn_id": _turn_id} if _turn_id else {}),
                })
                return None
            raise HTTPException(status_code=500, detail=msg)

        _LAST_TURN_ERRORS.pop(int(req.session_id), None)
        updated_session = await adb(db.get_session, req.session_id)
        enriched_session = await adb(
            enrich_session_for_client,
            updated_session,
            eff_uid,
            **({"debug_reveal_all": True} if debug_reveal_all else {}),
        )
        if isinstance(enriched_session, dict):
            enriched_session["in_flight_turn"] = None

        ws_session = enriched_session
        if _is_multiplayer_session(updated_session):
            if debug_reveal_all:
                ws_session = await adb(
                    enrich_session_for_client,
                    updated_session,
                    eff_uid,
                    read_only=True,
                    include_personal_calendar=False,
                )
                if isinstance(ws_session, dict):
                    ws_session["in_flight_turn"] = None
            else:
                ws_session = strip_personal_calendar_from_session(ws_session)

        await manager.broadcast(req.session_id, {
            "type": "NEW_SCENE",
            "session": ws_session,
            "sync_timestamp": time.time(),
            **({"turn_id": _turn_id} if _turn_id else {}),
        })
        return {"success": True, "session": enriched_session}


async def _execute_retry_dispatch_locked(
    req: RetryAdventureRequest,
    uid: int | None,
    *,
    in_flight_entry: dict[str, Any] | None = None,
    broadcast_error: bool = False,
    debug_reveal_all: bool = False,
) -> dict | None:
    _turn_id = (in_flight_entry or {}).get("turn_id")
    async with distributed_session_lock(req.session_id):
        if not check_in_flight_guard(req.session_id, in_flight_entry):
            return None

        session_row = await adb(db.get_session, req.session_id)
        if not session_row:
            await fail_or_broadcast_error(
                req.session_id, 404, "Session not found", broadcast_error=broadcast_error, turn_id=_turn_id
            )
            return None

        history = list((session_row or {}).get("history") or [])
        if not history:
            return await _execute_opening_retry_locked(
                req,
                uid,
                session_row=session_row,
                in_flight_entry=in_flight_entry,
                broadcast_error=broadcast_error,
                pre_locked=True,
                **({"debug_reveal_all": True} if debug_reveal_all else {}),
            )
        return await _execute_retry_narration_locked(
            req,
            uid,
            in_flight_entry=in_flight_entry,
            broadcast_error=broadcast_error,
            pre_locked=True,
            session_row=session_row,
            **({"debug_reveal_all": True} if debug_reveal_all else {}),
        )


@router.post("/api/adventure/retry")
async def retry_adventure_scene(req: RetryAdventureRequest, request: Request = None):
    """Re-generates the current scene when fallback generation occurred or retry is requested."""
    session_pre, verified_uid_pre = await verify_session_participant(request, req.session_id, req.user_id)
    eff_actor_uid = int((verified_uid_pre or req.user_id) or (session_pre or {}).get("host_user_id") or 0)
    canonical_uid = int(db.resolve_canonical_user_id(eff_actor_uid) or eff_actor_uid)
    is_dbg_reveal = await resolve_actor_debug_reveal_all(request, eff_actor_uid)

    async def _exec(idem_handle=None):
        check_llm_rate_limit(
            request,
            canonical_uid,
            bucket="turn",
            capacity=4.0,
            refill_per_sec=0.2,
        )
        if not bool(getattr(req, "async_ws", False)):
            eff_uid = verified_uid_pre or req.user_id
            return await _execute_retry_dispatch_locked(
                req,
                eff_uid,
                broadcast_error=False,
                **({"debug_reveal_all": True} if is_dbg_reveal else {}),
            )

        async with distributed_session_lock(req.session_id):
            if _get_active_in_flight_turn(req.session_id) is not None:
                raise HTTPException(status_code=409, detail="A turn is already in progress for this session.")
            session_row = await adb(db.get_session, req.session_id)
            if not session_row:
                raise HTTPException(status_code=404, detail="Session not found")
            session_peek, verified_uid = await verify_session_participant(
                request, req.session_id, req.user_id, session=session_row
            )
            eff_uid = (verified_uid or req.user_id) or session_peek.get("host_user_id")
            turn_id = f"retry_{req.session_id}_{int(time.time() * 1000)}"
            entry: dict[str, Any] = {
                "turn_id": turn_id,
                "user_id": eff_uid,
                "status": "resolving",
                "action": {"user_id": eff_uid, "label": "Regenerating scene..."},
                "started_at": time.time(),
                "cancelled_by_endpoint": False,
                "task": None,
            }
            _IN_FLIGHT_TURN_TASKS[req.session_id] = entry
            _LAST_TURN_ERRORS.pop(int(req.session_id), None)

        async def _run_retry_coro():
            await _execute_retry_dispatch_locked(
                req,
                eff_uid,
                in_flight_entry=entry,
                broadcast_error=True,
                **({"debug_reveal_all": True} if is_dbg_reveal else {}),
            )

        return launch_in_flight_ws_task(
            req.session_id,
            eff_uid,
            entry,
            _run_retry_coro,
            http_error_fallback="Failed to retry scene",
            unhandled_error_prefix="Failed to retry scene",
            log_label="retry",
            idem_handle=idem_handle,
        )

    return await run_idempotent_mutation(
        request,
        canonical_uid,
        "/api/adventure/retry",
        _exec,
    )


@router.post("/api/adventure/cancel")
async def cancel_in_flight_turn(req: CancelTurnRequest, request: Request = None):
    """Cancels an in-flight asynchronous turn task, awaits rollback, and broadcasts TURN_CANCELLED."""
    _, verified_uid = await verify_session_participant(request, req.session_id, req.user_id)
    eff_uid = verified_uid or req.user_id or 0
    is_dbg_reveal = await resolve_actor_debug_reveal_all(request, eff_uid)
    pre_sess = await adb(db.get_session, req.session_id)
    pre_turn_count = int((pre_sess or {}).get("turn_count") or 0)
    active_entry = _get_active_in_flight_turn(req.session_id)
    had_active = active_entry is not None
    cancelled_turn_id = active_entry.get("turn_id") if isinstance(active_entry, dict) else None
    stopped = await _cancel_session_in_flight_task(req.session_id)
    if had_active and not stopped:
        raise HTTPException(
            status_code=504,
            detail="Turn cancellation is still finalizing; please retry in a moment.",
        )

    async with distributed_session_lock(req.session_id):
        fresh_session = await adb(db.get_session, req.session_id)
        enriched_session = (
            await adb(
                enrich_session_for_client,
                fresh_session,
                eff_uid,
                **({"debug_reveal_all": True} if is_dbg_reveal else {}),
            )
            if fresh_session
            else None
        )
        if isinstance(enriched_session, dict):
            enriched_session["in_flight_turn"] = None

        post_turn_count = int((fresh_session or {}).get("turn_count") or 0)
        already_committed = bool(had_active and fresh_session and post_turn_count > pre_turn_count)

    ws_session = enriched_session
    if fresh_session and _is_multiplayer_session(fresh_session):
        if is_dbg_reveal:
            ws_session = await adb(
                enrich_session_for_client,
                fresh_session,
                eff_uid,
                read_only=True,
                include_personal_calendar=False,
            )
            if isinstance(ws_session, dict):
                ws_session["in_flight_turn"] = None
        else:
            ws_session = strip_personal_calendar_from_session(ws_session)

    if already_committed:
        await manager.broadcast(req.session_id, {
            "type": "NEW_SCENE",
            "session": ws_session,
            "sync_timestamp": time.time(),
            **({"turn_id": cancelled_turn_id} if cancelled_turn_id else {}),
        })
        return {
            "status": "completed",
            "session_id": req.session_id,
            "session": enriched_session,
            **({"turn_id": cancelled_turn_id} if cancelled_turn_id else {}),
        }

    await manager.broadcast(req.session_id, {
        "type": "TURN_CANCELLED",
        "session_id": req.session_id,
        "session": ws_session,
        "sync_timestamp": time.time(),
        **({"turn_id": cancelled_turn_id} if cancelled_turn_id else {}),
    })
    return {
        "status": "cancelled",
        "session_id": req.session_id,
        "session": enriched_session,
        **({"turn_id": cancelled_turn_id} if cancelled_turn_id else {}),
    }


@router.post("/api/adventure/reroll_image")
async def reroll_adventure_image(req: RerollImageRequest, request: Request = None):
    """Regenerates only the scene image for the active turn without touching the story narrative."""
    session, verified_uid = await verify_session_participant(request, req.session_id, req.user_id)
    check_llm_rate_limit(
        request,
        verified_uid or req.user_id or (session or {}).get("host_user_id") or 0,
        bucket="image",
        capacity=2.0,
        refill_per_sec=1.0 / 15.0,
    )
    if str(session.get("image_gen_enabled") or "0").lower() in ("0", "disabled", "false"):
        raise HTTPException(status_code=400, detail="Image generation is disabled in settings")

    # Extract last history outcome if available to rebuild accurate context
    raw_hist = list(session.get("history") or [])
    last_entry = raw_hist[-1] if (raw_hist and isinstance(raw_hist[-1], dict)) else {}

    local_url = await _trigger_scene_image_broadcast(
        req.session_id,
        scene_title=session.get("scene_title", ""),
        narrative=session.get("narrative", ""),
        location=session.get("current_location", ""),
        scenario=session.get("scenario", "fantasy"),
        outcome=last_entry,
        force=True,
    )
    return {"success": True, "image_url": local_url}
