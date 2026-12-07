from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect, Query
from ..security import verify_debug_access, verify_session_participant, verify_user_access
from .adventure import enrich_session_for_client
from services.examine_service import invalidate_examine_cache
from services.turn_service import get_recent_turn_waterfalls

import config
import db
from db import adb
import llm_client
from mechanics.combat.enemies import generate_scenario_enemy
from mechanics.system.text_bounds import PARTY_CHAT_MAX
from mechanics.world.calendar import (
    SEASONS,
    WEATHER_ARCHETYPES,
    compute_day_and_reanchor_for_date,
    normalize_season_length,
    resolve_calendar_date,
)
from ..deps import (
    distributed_session_lock,
    logger,
    manager,
    SettingsUpdateRequest,
    DebugUpdateRequest,
)

router = APIRouter()


@router.get("/api/settings/debug/telemetry")
async def get_telemetry(request: Request = None):
    """Returns rolling LLM token/latency telemetry and active circuit-breaker cooldowns."""
    await verify_debug_access(request)
    raw = llm_client.get_llm_telemetry()
    data = dict(raw) if isinstance(raw, dict) else {}
    waterfalls = get_recent_turn_waterfalls()
    primary_model = data.get("primary_model") or getattr(config, "LLM_MODEL", "")
    fallback_models = data.get("fallback_models") or list(getattr(config, "LLM_FALLBACK_MODELS", []))
    data.setdefault("primary_model", primary_model)
    data.setdefault("fallback_models", fallback_models)
    data["turn_waterfalls"] = waterfalls
    return {
        "telemetry": data,
        "turn_waterfalls": waterfalls,
        "primary_model": primary_model,
        "fallback_models": fallback_models,
    }


@router.get("/api/settings/{user_id}")
async def get_settings(user_id: int, request: Request = None):
    """Gets user preferences."""
    await verify_user_access(request, user_id)
    s = await adb(db.get_user_settings, user_id)
    return {"settings": s}


@router.post("/api/settings/{user_id}")
async def save_settings(user_id: int, req: SettingsUpdateRequest, request: Request = None):
    """Saves user preferences."""
    await verify_user_access(request, user_id)
    save_kwargs = {
        "user_id": user_id,
        "language": req.language,
        "ui_language": req.ui_language,
        "narration_language": req.narration_language,
        "verbosity": req.verbosity if req.verbosity is not None else req.narrative_style,
        "narrative_pacing": req.narrative_pacing,
        "dialogue_mode": req.dialogue_mode,
        "image_gen_enabled": req.image_gen_enabled,
        "stream_narrative": req.stream_narrative,
        "show_percentages": req.show_percentages,
        "show_enemy_hp": req.show_enemy_hp,
        "show_enemy_intent": req.show_enemy_intent,
        "image_model": req.image_model,
        "season_length": req.season_length,
    }
    enriched_sess: dict[str, Any] | None = None
    if req.season_length is not None:
        active_sid = await adb(db.get_active_session_id_for_user, user_id)
        if active_sid:
            async with distributed_session_lock(active_sid, owner_id=f"settings:{user_id}"):
                await adb(db.save_user_settings, **save_kwargs)
                active_sess = await adb(db.get_session, active_sid)
                if isinstance(active_sess, dict):
                    is_host_or_solo = (
                        int(active_sess.get("capacity") or 1) <= 1
                        or int(active_sess.get("host_user_id") or 0) == int(user_id)
                    )
                    if is_host_or_solo:
                        invalidate_examine_cache(active_sid)
                    enriched_sess = await adb(
                        enrich_session_for_client, dict(active_sess), user_id, read_only=True
                    )
                    if is_host_or_solo:
                        await manager.broadcast(
                            active_sid,
                            {"type": "SESSION_UPDATED", "session": enriched_sess},
                        )
        else:
            await adb(db.save_user_settings, **save_kwargs)
    else:
        await adb(db.save_user_settings, **save_kwargs)

    settings = await adb(db.get_user_settings, user_id)
    resp: dict[str, Any] = {"success": True, "settings": settings}
    if enriched_sess is not None:
        resp["session"] = enriched_sess
    return resp


@router.get("/api/debug/{user_id}")
async def get_debug_settings(user_id: int, request: Request = None):
    """Get debug stat/check/reveal flags and rolling LLM telemetry for an authorized operator."""
    await verify_debug_access(request)
    await verify_user_access(request, user_id)
    s = await adb(db.get_settings, user_id)
    raw_tel = llm_client.get_llm_telemetry()
    tel_data = dict(raw_tel) if isinstance(raw_tel, dict) else {}
    waterfalls = get_recent_turn_waterfalls()
    tel_data["turn_waterfalls"] = waterfalls
    return {
        "user_id": user_id,
        "debug_stat_mode": s.get("debug_stat_mode", "off"),
        "debug_check_mode": s.get("debug_check_mode", "off"),
        "debug_reveal_all_info": s.get("debug_reveal_all_info", 0),
        "telemetry": tel_data,
        "turn_waterfalls": waterfalls,
    }


@router.post("/api/debug/{user_id}")
async def save_debug_settings(user_id: int, req: DebugUpdateRequest, request: Request = None):
    """Apply debug sandbox overrides or spawn/heal actions for an authorized operator."""
    await verify_debug_access(request)
    await verify_user_access(request, user_id)
    if req.session_id is not None:
        await verify_session_participant(request, req.session_id, user_id)
    updates = {}
    if req.debug_stat_mode is not None:
        await adb(db.apply_stat_mode, user_id, req.debug_stat_mode)
        updates["debug_stat_mode"] = req.debug_stat_mode
    if req.debug_check_mode is not None:
        updates["debug_check_mode"] = req.debug_check_mode
    if req.debug_reveal_all_info is not None:
        updates["debug_reveal_all_info"] = req.debug_reveal_all_info
    if updates:
        await adb(db.update_settings, user_id, **updates)

    extra_payload = {}
    debug_sid: int | None = None
    if req.action == "hp_to_1":
        await adb(db.set_hp_to_one, user_id)
    elif req.action == "full_heal":
        await adb(db.heal_full, user_id)
    elif req.action == "force_enemy":
        debug_sid = req.session_id or await adb(db.get_active_session_id_for_user, user_id)
        if debug_sid:
            session = await adb(db.get_session, debug_sid)
            if session:
                scen = session.get("scenario", "fantasy")
                loc = session.get("current_location") or "Unknown"
                chap = await adb(db.get_session_chapter, debug_sid) or 1
                enemy = await adb(generate_scenario_enemy, scen, loc, chap)
                enemy["hp"] = 100
                enemy["max_hp"] = 100
                enemies = list(session.get("nearby_enemies") or [])
                enemies.append(enemy)
                await adb(db.update_session_enemies, debug_sid, enemies)
                invalidate_examine_cache(debug_sid)
                updated_session = await adb(db.get_session, debug_sid)
                if updated_session is not None:
                    updated_session = await adb(enrich_session_for_client, dict(updated_session), user_id)
                extra_payload["enemy_spawned"] = enemy
                extra_payload["nearby_enemies"] = enemies
                extra_payload["session"] = updated_session
    elif req.action in ("set_calendar_date", "set_weather_override", "reset_weather_override"):
        debug_sid = req.session_id or await adb(db.get_active_session_id_for_user, user_id)
        if not debug_sid:
            raise HTTPException(status_code=404, detail="No active session found")
        if req.session_id is None:
            await verify_session_participant(request, debug_sid, user_id)

        if req.action == "set_calendar_date":
            if req.target_year is not None and (
                isinstance(req.target_year, bool) or not (1 <= int(req.target_year) <= 9999)
            ):
                raise HTTPException(status_code=400, detail="target_year must be between 1 and 9999")
            if isinstance(req.target_day_of_season, bool):
                raise HTTPException(status_code=400, detail="Invalid target_day_of_season")
            target_season_clean: str | None = None
            if req.target_season is not None:
                target_season_clean = str(req.target_season).strip().lower()
                if target_season_clean not in SEASONS:
                    raise HTTPException(status_code=400, detail=f"Invalid target_season: {req.target_season}")

            def _apply_set_calendar_date() -> dict:
                with db.UnitOfWork():
                    sess = db.get_session(debug_sid)
                    if not sess:
                        raise LookupError("Session not found")
                    slen = normalize_season_length(sess.get("season_length"))
                    curr_day = max(1, int(sess.get("current_day") or 1))
                    cal_state = dict(sess.get("calendar_state") or {})
                    curr_date = resolve_calendar_date(curr_day, season_length=slen, calendar_state=cal_state)

                    eff_year = int(req.target_year) if req.target_year is not None else int(curr_date["year"])
                    eff_season_idx = (
                        SEASONS.index(target_season_clean)
                        if target_season_clean is not None
                        else int(curr_date["season_index"])
                    )
                    if req.target_day_of_season is not None:
                        eff_dos = int(req.target_day_of_season)
                        if not (1 <= eff_dos <= slen):
                            raise ValueError(f"target_day_of_season must be between 1 and {slen}")
                    else:
                        eff_dos = min(slen, int(curr_date["day_of_season"]))

                    target_day, needs_reanchor = compute_day_and_reanchor_for_date(
                        eff_year,
                        eff_season_idx,
                        eff_dos,
                        curr_day,
                        season_length=slen,
                        calendar_state=cal_state,
                    )
                    resolved_target = resolve_calendar_date(
                        target_day,
                        season_length=slen,
                        calendar_state=cal_state,
                    )
                    if needs_reanchor or (
                        int(resolved_target["year"]),
                        int(resolved_target["season_index"]),
                        int(resolved_target["day_of_season"]),
                    ) != (eff_year, eff_season_idx, eff_dos):
                        cal_state["anchor"] = {
                            "anchor_day": target_day,
                            "year": eff_year,
                            "season_index": eff_season_idx,
                            "day_of_season": eff_dos,
                        }
                    cal_state.pop("last_observed", None)
                    db.update_session(debug_sid, current_day=target_day, calendar_state=cal_state)
                    fresh = db.get_session(debug_sid)
                    return dict(fresh) if isinstance(fresh, dict) else {}

            async with distributed_session_lock(debug_sid, owner_id=f"debug:{user_id}"):
                try:
                    updated_raw = await adb(_apply_set_calendar_date)
                except LookupError as exc:
                    raise HTTPException(status_code=404, detail=str(exc)) from exc
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                invalidate_examine_cache(debug_sid)
                updated_session = await adb(enrich_session_for_client, updated_raw, user_id, read_only=True)
                await manager.broadcast(debug_sid, {"type": "SESSION_UPDATED", "session": updated_session})
                extra_payload["session"] = updated_session

        elif req.action == "set_weather_override":
            w_ov = str(req.weather_override or "").strip().lower()
            if w_ov not in WEATHER_ARCHETYPES:
                raise HTTPException(status_code=400, detail=f"Invalid weather_override: {req.weather_override}")

            def _apply_set_weather() -> dict:
                with db.UnitOfWork():
                    sess = db.get_session(debug_sid)
                    if not sess:
                        raise LookupError("Session not found")
                    cal_state = dict(sess.get("calendar_state") or {})
                    cal_state["weather_override"] = w_ov
                    db.update_session(debug_sid, calendar_state=cal_state)
                    fresh = db.get_session(debug_sid)
                    return dict(fresh) if isinstance(fresh, dict) else {}

            async with distributed_session_lock(debug_sid, owner_id=f"debug:{user_id}"):
                try:
                    updated_raw = await adb(_apply_set_weather)
                except LookupError as exc:
                    raise HTTPException(status_code=404, detail=str(exc)) from exc
                invalidate_examine_cache(debug_sid)
                updated_session = await adb(enrich_session_for_client, updated_raw, user_id, read_only=True)
                await manager.broadcast(debug_sid, {"type": "SESSION_UPDATED", "session": updated_session})
                extra_payload["session"] = updated_session

        else:

            def _apply_reset_weather() -> dict:
                with db.UnitOfWork():
                    sess = db.get_session(debug_sid)
                    if not sess:
                        raise LookupError("Session not found")
                    cal_state = dict(sess.get("calendar_state") or {})
                    cal_state.pop("weather_override", None)
                    db.update_session(debug_sid, calendar_state=cal_state)
                    fresh = db.get_session(debug_sid)
                    return dict(fresh) if isinstance(fresh, dict) else {}

            async with distributed_session_lock(debug_sid, owner_id=f"debug:{user_id}"):
                try:
                    updated_raw = await adb(_apply_reset_weather)
                except LookupError as exc:
                    raise HTTPException(status_code=404, detail=str(exc)) from exc
                invalidate_examine_cache(debug_sid)
                updated_session = await adb(enrich_session_for_client, updated_raw, user_id, read_only=True)
                await manager.broadcast(debug_sid, {"type": "SESSION_UPDATED", "session": updated_session})
                extra_payload["session"] = updated_session

    elif req.action == "reset_all":
        await adb(db.apply_stat_mode, user_id, "off")
        await adb(
            db.update_settings,
            user_id,
            debug_stat_mode="off",
            debug_check_mode="off",
            debug_reveal_all_info=0,
        )
        debug_sid = req.session_id or await adb(db.get_active_session_id_for_user, user_id)
        if debug_sid:
            if req.session_id is None:
                await verify_session_participant(request, debug_sid, user_id)

            def _reset_session_weather_override() -> dict | None:
                with db.UnitOfWork():
                    sess = db.get_session(debug_sid)
                    if not sess:
                        return None
                    cal_state = dict(sess.get("calendar_state") or {})
                    if "weather_override" in cal_state:
                        cal_state.pop("weather_override", None)
                        db.update_session(debug_sid, calendar_state=cal_state)
                        fresh = db.get_session(debug_sid)
                        return dict(fresh) if isinstance(fresh, dict) else None
                    return None

            async with distributed_session_lock(debug_sid, owner_id=f"debug:{user_id}"):
                reset_sess_raw = await adb(_reset_session_weather_override)
                if isinstance(reset_sess_raw, dict):
                    invalidate_examine_cache(debug_sid)
                    updated_reset_session = await adb(
                        enrich_session_for_client, reset_sess_raw, user_id, read_only=True
                    )
                    await manager.broadcast(debug_sid, {"type": "SESSION_UPDATED", "session": updated_reset_session})
                    extra_payload["session"] = updated_reset_session

    if req.debug_reveal_all_info is not None or req.action == "reset_all":
        if debug_sid is None:
            debug_sid = req.session_id or await adb(db.get_active_session_id_for_user, user_id)
        if debug_sid:
            invalidate_examine_cache(debug_sid)

    s = await adb(db.get_settings, user_id)
    char = await adb(db.get_character, user_id)
    return {
        "success": True,
        "user_id": user_id,
        "debug_stat_mode": s.get("debug_stat_mode", "off"),
        "debug_check_mode": s.get("debug_check_mode", "off"),
        "debug_reveal_all_info": s.get("debug_reveal_all_info", 0),
        "hp": char.get("hp") if char else None,
        "max_hp": char.get("max_hp") if char else None,
        **extra_payload,
    }


@router.websocket("/ws/session/{session_id}")
async def websocket_session(websocket: WebSocket, session_id: int, user_id: int = Query(...)):
    try:
        _, verified_uid = await verify_session_participant(websocket, session_id, user_id)
    except HTTPException:
        await websocket.close(code=1008)
        return
    await manager.connect(session_id, verified_uid, websocket)
    try:
        # Close TOCTOU gap if the host kicked this member during websocket.accept()
        await verify_session_participant(websocket, session_id, verified_uid)
    except HTTPException:
        manager.disconnect(session_id, websocket)
        try:
            await websocket.close(code=4003)
        except Exception:
            pass
        try:
            await manager.broadcast_presence(session_id)
        except Exception:
            pass
        return
    try:
        while True:
            try:
                data = await websocket.receive_json()
            except (ValueError, json.JSONDecodeError):
                continue
            if not isinstance(data, dict):
                continue
            msg_type = data.get("type")
            if msg_type == "PING":
                await manager.send_personal(session_id, websocket, {"type": "PONG"})
            elif msg_type == "CHAT":
                raw_msg = str(data.get("message") or "").replace("\r\n", "\n").replace("\r", "\n")
                trimmed_msg = raw_msg.strip()
                if not trimmed_msg:
                    continue
                if len(trimmed_msg) > PARTY_CHAT_MAX:
                    await manager.send_personal(
                        session_id,
                        websocket,
                        {
                            "type": "ERROR",
                            "code": "MESSAGE_TOO_LONG",
                            "max_length": PARTY_CHAT_MAX,
                        },
                    )
                    continue
                char_row = await adb(db.get_character, verified_uid)
                sender_name = (char_row.get("name") if isinstance(char_row, dict) else None) or f"User {verified_uid}"
                await manager.broadcast(session_id, {
                    "type": "CHAT_MESSAGE",
                    "user_id": verified_uid,
                    "sender": sender_name,
                    "message": trimmed_msg,
                })
    except WebSocketDisconnect:
        manager.disconnect(session_id, websocket)
        try:
            await manager.broadcast_presence(session_id)
        except Exception:
            pass
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        manager.disconnect(session_id, websocket)
        try:
            await manager.broadcast_presence(session_id)
        except Exception:
            pass
