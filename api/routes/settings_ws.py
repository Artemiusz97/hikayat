from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect, Query
from ..security import is_debug_operator, verify_debug_access, verify_session_participant, verify_user_access
from .adventure import enrich_session_for_client
from services.examine_service import invalidate_examine_cache
from services.turn_service import get_recent_turn_waterfalls

import config
import db
from db import adb
import game_engine
import llm_client
from content import scenario_data
from mechanics.characters.rosters.origin_mode import is_adult_ahs_operative_fail_closed
from mechanics.combat.enemies import generate_scenario_enemy
from mechanics.combat.simulation_room import (
    COMBAT_SIM_SPAWN_SUB_INTENTS,
    clear_combat_sim_bout,
    spawn_combat_sim_bout_instant,
)
from mechanics.narrative.quests.festival_bounties import (
    sync_festival_bounties_for_session,
    sync_seasonal_apex_contract_for_session,
)
from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context
from mechanics.world.calendar import (
    SEASONS,
    SPIRIT_REALM_ID,
    VALID_SEASONAL_INTENSITIES,
    WEATHER_ARCHETYPES,
    compute_day_and_reanchor_for_date,
    normalize_season_length,
    resolve_calendar_date,
    resolve_year_festivals,
)
from mechanics.world.locations.realms import build_session_realm_summary
from ..deps import (
    distributed_session_lock,
    logger,
    manager,
    SettingsUpdateRequest,
    DebugUpdateRequest,
    ModelProbeRequest,
)

router = APIRouter()


def _is_session_in_temporal_stasis(session_id: int, sess: dict[str, Any]) -> bool:
    if str(sess.get("active_realm_id") or "").strip() == SPIRIT_REALM_ID:
        return True
    try:
        realm_sum = build_session_realm_summary(int(session_id), sess.get("current_node_id"))
        curr_r = realm_sum.get("current_realm") or {}
        if str(curr_r.get("realm_id") or "").strip() == SPIRIT_REALM_ID:
            return True
        ts_raw = curr_r.get("time_scale", 1.0)
        return float(1.0 if ts_raw is None else ts_raw) <= 0.0
    except (TypeError, ValueError):
        return False


def _iter_debug_year_festivals(sess: dict[str, Any], sid: int) -> list[tuple[int, dict[str, Any]]]:
    scen = str(sess.get("scenario") or "fantasy")
    slen = normalize_season_length(sess.get("season_length"))
    c_day = max(1, int(sess.get("current_day") or 1))
    cal_st = sess.get("calendar_state") if isinstance(sess.get("calendar_state"), dict) else {}
    c_date = resolve_calendar_date(c_day, season_length=slen, calendar_state=cal_st)
    curr_y = int(c_date.get("year") or 1)
    is_adult = bool(is_adult_ahs_operative_fail_closed(sess, session_id=sid, scen_key=scen))
    out: list[tuple[int, dict[str, Any]]] = []
    for yr in (curr_y, max(2, curr_y + 1)):
        plan = resolve_year_festivals(
            yr,
            slen,
            scen,
            is_adult_ahs=is_adult,
            lang="en",
            debug_reveal_all=True,
        )
        for ev in plan.get("all_events_list") or ():
            if isinstance(ev, dict):
                out.append((yr, ev))
    return out


def _reanchor_session_calendar_uow(
    debug_sid: int,
    sess: dict[str, Any],
    *,
    target_year: int,
    target_season_idx: int,
    target_dos: int,
) -> tuple[dict[str, Any], int]:
    slen = normalize_season_length(sess.get("season_length"))
    curr_day = max(1, int(sess.get("current_day") or 1))
    cal_state = dict(sess.get("calendar_state") or {})
    target_day, needs_reanchor = compute_day_and_reanchor_for_date(
        target_year,
        target_season_idx,
        target_dos,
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
    ) != (target_year, target_season_idx, target_dos):
        cal_state["anchor"] = {
            "anchor_day": target_day,
            "year": target_year,
            "season_index": target_season_idx,
            "day_of_season": target_dos,
        }
    cal_state.pop("last_observed", None)
    db.update_session(debug_sid, current_day=target_day, calendar_state=cal_state)
    fresh = db.get_session(debug_sid)
    if isinstance(fresh, dict):
        sync_festival_bounties_for_session(debug_sid, fresh, current_day=target_day)
        sync_seasonal_apex_contract_for_session(debug_sid, fresh, current_day=target_day)
        return dict(fresh), target_day
    return {}, target_day


async def _finalize_debug_session_update(
    debug_sid: int,
    user_id: int,
    updated_raw: dict[str, Any],
    eff_dbg_reveal: bool,
) -> dict[str, Any]:
    invalidate_examine_cache(debug_sid)
    updated_session = await adb(
        enrich_session_for_client,
        updated_raw,
        user_id,
        read_only=True,
        **({"debug_reveal_all": True} if eff_dbg_reveal else {}),
    )
    await manager.broadcast(debug_sid, {"type": "SESSION_UPDATED", "session": updated_session})
    return updated_session


def _build_debug_seasonal_snapshot(
    session_id: int,
    sess: dict[str, Any],
    *,
    user_id: Optional[int] = None,
) -> dict[str, Any]:
    ctx = resolve_session_seasonal_mechanics_context(
        int(session_id),
        sess,
        user_id=user_id,
    )
    return {
        "session_id": int(session_id),
        "intensity": ctx["intensity"],
        "season": ctx["season"],
        "weather_archetype": ctx["weather_archetype"],
        "overlay_profile": ctx["overlay_profile"],
        "is_indoor": ctx["is_indoor"],
        "is_temporal_stasis": ctx["is_temporal_stasis"],
        "active_conditions": ctx["active_conditions"],
        "player_comfort": ctx["player_comfort"],
        "duo_umbrella": ctx["duo_umbrella"],
    }


@router.get("/api/settings/debug/telemetry")
async def get_telemetry(session_id: Optional[int] = None, request: Request = None):
    """Returns rolling LLM token/latency telemetry and active circuit-breaker cooldowns."""
    await verify_debug_access(request)
    eff_uid: Optional[int] = None
    if session_id is not None:
        _, eff_uid = await verify_session_participant(request, session_id)
    raw = llm_client.get_llm_telemetry()
    data = dict(raw) if isinstance(raw, dict) else {}
    waterfalls = get_recent_turn_waterfalls()
    primary_model = data.get("primary_model") or getattr(config, "LLM_MODEL", "")
    fallback_models = data.get("fallback_models") or list(getattr(config, "LLM_FALLBACK_MODELS", []))
    data.setdefault("primary_model", primary_model)
    data.setdefault("fallback_models", fallback_models)
    data["turn_waterfalls"] = waterfalls

    seasonal_snap: dict[str, Any] | None = None
    if session_id is not None:
        def _load_telemetry_seasonal() -> dict[str, Any] | None:
            with db.ReadUnitOfWork():
                sess = db.get_session_meta(int(session_id), include_world_node=True) or {}
                if not sess:
                    return None
                return _build_debug_seasonal_snapshot(int(session_id), sess, user_id=eff_uid)

        seasonal_snap = await adb(_load_telemetry_seasonal)

    return {
        "telemetry": data,
        "turn_waterfalls": waterfalls,
        "primary_model": primary_model,
        "fallback_models": fallback_models,
        "seasonal_mechanics_intensities": list(VALID_SEASONAL_INTENSITIES),
        "seasonal_mechanics": seasonal_snap,
    }


@router.post("/api/settings/debug/probe-models")
async def probe_models(req: ModelProbeRequest = None, request: Request = None):
    """Run on-demand deterministic behavioral readiness probes on configured LLM routes."""
    await verify_debug_access(request)
    body = req or ModelProbeRequest()
    return await llm_client.probe_model_readiness(
        lang=body.lang or "en",
        include_utility=bool(body.include_utility),
        include_nsfw=bool(body.include_nsfw),
    )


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
    is_dbg_op = await is_debug_operator(request)
    save_kwargs = {
        "user_id": user_id,
        "language": req.language,
        "ui_language": req.ui_language,
        "narration_language": req.narration_language,
        "verbosity": req.verbosity if req.verbosity is not None else req.narrative_style,
        "narrative_pacing": req.narrative_pacing,
        "dialogue_mode": req.dialogue_mode,
        "protagonist_voice": req.protagonist_voice,
        "image_gen_enabled": req.image_gen_enabled,
        "stream_narrative": req.stream_narrative,
        "show_percentages": req.show_percentages,
        "show_enemy_hp": req.show_enemy_hp,
        "show_enemy_intent": req.show_enemy_intent,
        "show_social_meter": req.show_social_meter,
        "image_model": req.image_model,
        "season_length": req.season_length,
        "seasonal_mechanics_intensity": req.seasonal_mechanics_intensity,
        "sdxl_intimate_explicitness": req.sdxl_intimate_explicitness,
        "sdxl_intimate_framing": req.sdxl_intimate_framing,
    }
    enriched_sess: dict[str, Any] | None = None
    if req.season_length is not None or req.seasonal_mechanics_intensity is not None:
        active_sid = await adb(db.get_active_session_id_for_user, user_id)
        if active_sid:
            async with distributed_session_lock(active_sid, owner_id=f"settings:{user_id}"):
                await adb(db.save_user_settings, **save_kwargs)
                active_sess = await adb(db.get_session, active_sid)
                if isinstance(active_sess, dict):
                    is_host_or_solo = int(active_sess.get("host_user_id") or 0) in (0, int(user_id))
                    if is_host_or_solo:
                        invalidate_examine_cache(active_sid)
                    raw_settings = await adb(db.get_settings, user_id) if is_dbg_op else {}
                    is_dbg_reveal = bool(is_dbg_op and int((raw_settings or {}).get("debug_reveal_all_info") or 0))
                    enriched_sess = await adb(
                        enrich_session_for_client,
                        dict(active_sess),
                        user_id,
                        read_only=True,
                        **({"debug_reveal_all": True} if is_dbg_reveal else {}),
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
async def get_debug_settings(user_id: int, session_id: Optional[int] = None, request: Request = None):
    """Get debug stat/check/reveal flags, available festivals, and rolling LLM telemetry for an authorized operator."""
    await verify_debug_access(request)
    await verify_user_access(request, user_id)
    if session_id is not None:
        await verify_session_participant(request, session_id, user_id)

    def _load_debug_settings_and_festivals() -> tuple[dict, list[dict], dict[str, Any] | None]:
        with db.ReadUnitOfWork():
            settings_row = db.get_settings(user_id)
            eff_sid = session_id or db.get_active_session_id_for_user(user_id)
            avail_fests: list[dict] = []
            seasonal_snap: dict[str, Any] | None = None
            if eff_sid:
                sess = db.get_session_meta(eff_sid, include_world_node=True) or {}
                if sess and session_id is None:
                    part_uids = set(db.get_session_participant_user_ids(eff_sid) or [])
                    if int(sess.get("host_user_id") or 0) != int(user_id) and int(user_id) not in part_uids:
                        sess = {}
                if sess:
                    seasonal_snap = _build_debug_seasonal_snapshot(int(eff_sid), sess, user_id=user_id)
                    seen_ids: set[str] = set()
                    for yr, ev in _iter_debug_year_festivals(sess, eff_sid):
                        eid = str(ev.get("id") or "")
                        if not eid or eid in seen_ids or ev.get("kind") == "window":
                            continue
                        seen_ids.add(eid)
                        avail_fests.append(
                            {
                                "id": eid,
                                "title": str(ev.get("title") or eid),
                                "titles": dict(ev.get("titles") or {}),
                                "emoji": str(ev.get("emoji") or "🎉"),
                                "kind": str(ev.get("kind") or "landmark"),
                                "season": str(ev.get("season") or "spring"),
                                "start_day": int(ev.get("start_day") or 1),
                                "end_day": int(ev.get("end_day") or 1),
                                "min_year": int(ev.get("min_year") or 1),
                                "target_year": yr,
                                "is_occult": bool(ev.get("is_occult")),
                                "occult_visibility": ev.get("occult_visibility"),
                            }
                        )
            return settings_row, avail_fests, seasonal_snap

    s, available_festivals, seasonal_mechanics = await adb(_load_debug_settings_and_festivals)
    raw_tel = llm_client.get_llm_telemetry()
    tel_data = dict(raw_tel) if isinstance(raw_tel, dict) else {}
    waterfalls = get_recent_turn_waterfalls()
    tel_data["turn_waterfalls"] = waterfalls
    return {
        "user_id": user_id,
        "debug_stat_mode": s.get("debug_stat_mode", "off"),
        "debug_check_mode": s.get("debug_check_mode", "off"),
        "debug_reveal_all_info": s.get("debug_reveal_all_info", 0),
        "seasonal_mechanics_intensity": s.get("seasonal_mechanics_intensity", "balanced"),
        "seasonal_mechanics": seasonal_mechanics,
        "available_festivals": available_festivals,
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

    cur_dbg_settings = await adb(db.get_settings, user_id)
    eff_dbg_reveal = False if req.action == "reset_all" else bool(
        int((cur_dbg_settings or {}).get("debug_reveal_all_info") or 0)
    )

    extra_payload = {}
    debug_sid: int | None = None
    if req.action == "hp_to_1":
        await adb(db.set_hp_to_one, user_id)
    elif req.action == "full_heal":
        await adb(db.heal_full, user_id)
    elif req.action == "force_enemy":
        debug_sid = req.session_id or await adb(db.get_active_session_id_for_user, user_id)
        if debug_sid:
            if req.session_id is None:
                await verify_session_participant(request, debug_sid, user_id)
            async with distributed_session_lock(debug_sid, owner_id=f"debug:{user_id}"):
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
                        updated_session = await adb(
                            enrich_session_for_client,
                            dict(updated_session),
                            user_id,
                            **({"debug_reveal_all": True} if eff_dbg_reveal else {}),
                        )
                    extra_payload["enemy_spawned"] = enemy
                    extra_payload["nearby_enemies"] = enemies
                    extra_payload["session"] = updated_session
    elif req.action == "combat_sim_clear_bout":
        debug_sid = req.session_id or await adb(db.get_active_session_id_for_user, user_id)
        if not debug_sid:
            raise HTTPException(status_code=404, detail="No active session found")
        if req.session_id is None:
            await verify_session_participant(request, debug_sid, user_id)

        def _apply_sim_clear_bout() -> tuple[dict[str, Any], dict[str, Any]]:
            with db.UnitOfWork() as _sim_c_conn:
                cleared = clear_combat_sim_bout(debug_sid, conn=_sim_c_conn)
            fresh = db.get_session(debug_sid)
            return (dict(fresh) if isinstance(fresh, dict) else {}), cleared

        async with distributed_session_lock(debug_sid, owner_id=f"debug:{user_id}"):
            try:
                updated_raw, cleared_meta = await adb(_apply_sim_clear_bout)
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            extra_payload["cleared_enemies"] = cleared_meta.get("cleared_enemies", 0)
            extra_payload["nearby_enemies"] = []
            extra_payload["session"] = await _finalize_debug_session_update(
                debug_sid,
                user_id,
                updated_raw,
                eff_dbg_reveal,
            )
    elif req.action in COMBAT_SIM_SPAWN_SUB_INTENTS:
        debug_sid = req.session_id or await adb(db.get_active_session_id_for_user, user_id)
        if not debug_sid:
            raise HTTPException(status_code=404, detail="No active session found")
        if req.session_id is None:
            await verify_session_participant(request, debug_sid, user_id)

        def _apply_sim_instant_spawn() -> tuple[dict[str, Any], list[dict[str, Any]]]:
            with db.UnitOfWork() as _sim_s_conn:
                spawned_meta = spawn_combat_sim_bout_instant(debug_sid, req.action, conn=_sim_s_conn)
                enemies_out = list(spawned_meta.get("enemies") or [])
                fresh_sess = db.get_session(debug_sid)
                if isinstance(fresh_sess, dict):
                    lead_ch = db.get_character(user_id, session_id=debug_sid)
                    party_arg: list[Any] = []
                    if isinstance(lead_ch, dict):
                        lead_inv = db.get_inventory(user_id, lead_ch, session_id=debug_sid) or []
                        party_arg.append((lead_ch, lead_inv))
                    deck_choices = game_engine.build_hybrid_turn_choices(
                        [],
                        session=fresh_sess,
                        party=party_arg,
                        result={"nearby_enemies": enemies_out},
                    )
                    db.update_session(debug_sid, choices=deck_choices)
                    fresh_sess = db.get_session(debug_sid) or fresh_sess
                return (dict(fresh_sess) if isinstance(fresh_sess, dict) else {}), enemies_out

        async with distributed_session_lock(debug_sid, owner_id=f"debug:{user_id}"):
            try:
                updated_raw, spawned_enemies = await adb(_apply_sim_instant_spawn)
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            extra_payload["enemy_spawned"] = spawned_enemies
            extra_payload["nearby_enemies"] = spawned_enemies
            extra_payload["session"] = await _finalize_debug_session_update(
                debug_sid,
                user_id,
                updated_raw,
                eff_dbg_reveal,
            )
    elif req.action in ("set_calendar_date", "jump_to_festival", "set_weather_override", "reset_weather_override"):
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
                    if _is_session_in_temporal_stasis(debug_sid, sess):
                        raise ValueError("Cannot change calendar date while in temporal stasis (Spirit Realm).")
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

                    fresh_out, _ = _reanchor_session_calendar_uow(
                        debug_sid,
                        sess,
                        target_year=eff_year,
                        target_season_idx=eff_season_idx,
                        target_dos=eff_dos,
                    )
                    return fresh_out

            async with distributed_session_lock(debug_sid, owner_id=f"debug:{user_id}"):
                try:
                    updated_raw = await adb(_apply_set_calendar_date)
                except LookupError as exc:
                    raise HTTPException(status_code=404, detail=str(exc)) from exc
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                extra_payload["session"] = await _finalize_debug_session_update(
                    debug_sid,
                    user_id,
                    updated_raw,
                    eff_dbg_reveal,
                )

        elif req.action == "jump_to_festival":
            fest_id_req = str(req.festival_id or "").strip()
            if not fest_id_req:
                raise HTTPException(status_code=400, detail="festival_id is required for jump_to_festival")

            def _apply_jump_to_festival() -> tuple[dict, dict]:
                with db.UnitOfWork():
                    sess = db.get_session(debug_sid)
                    if not sess:
                        raise LookupError("Session not found")
                    if _is_session_in_temporal_stasis(debug_sid, sess):
                        raise ValueError("Cannot jump to a festival while in temporal stasis (Spirit Realm).")
                    scen = str(sess.get("scenario") or "fantasy")
                    slen = normalize_season_length(sess.get("season_length"))
                    matched_ev: dict | None = None
                    matched_year = 1
                    for yr, ev in _iter_debug_year_festivals(sess, debug_sid):
                        if str(ev.get("id") or "") == fest_id_req:
                            matched_ev = dict(ev)
                            matched_year = yr
                            break
                    if matched_ev is None:
                        raise ValueError(f"Festival '{fest_id_req}' not available in scenario '{scen}'")
                    if str(matched_ev.get("kind") or "") == "window":
                        raise ValueError(f"'{fest_id_req}' is a seasonal window, not a jumpable festival.")

                    target_season_str = str(matched_ev.get("season") or "spring").strip().lower()
                    eff_season_idx = SEASONS.index(target_season_str) if target_season_str in SEASONS else 0
                    eff_dos = min(slen, max(1, int(matched_ev.get("start_day") or 1)))
                    fresh_out, target_day = _reanchor_session_calendar_uow(
                        debug_sid,
                        sess,
                        target_year=matched_year,
                        target_season_idx=eff_season_idx,
                        target_dos=eff_dos,
                    )
                    jumped_summary = {
                        "id": str(matched_ev.get("id") or fest_id_req),
                        "title": str(matched_ev.get("title") or fest_id_req),
                        "year": matched_year,
                        "season": target_season_str,
                        "day_of_season": eff_dos,
                        "total_day": target_day,
                    }
                    return fresh_out, jumped_summary

            async with distributed_session_lock(debug_sid, owner_id=f"debug:{user_id}"):
                try:
                    updated_raw, jumped_meta = await adb(_apply_jump_to_festival)
                except LookupError as exc:
                    raise HTTPException(status_code=404, detail=str(exc)) from exc
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                extra_payload["session"] = await _finalize_debug_session_update(
                    debug_sid,
                    user_id,
                    updated_raw,
                    eff_dbg_reveal,
                )
                extra_payload["jumped_festival"] = jumped_meta

        elif req.action == "set_weather_override":
            w_ov = str(req.weather_override or "").strip().lower()
            if w_ov not in WEATHER_ARCHETYPES:
                raise HTTPException(status_code=400, detail=f"Invalid weather_override: {req.weather_override}")

            def _apply_set_weather() -> dict:
                with db.UnitOfWork():
                    sess = db.get_session(debug_sid)
                    if not sess:
                        raise LookupError("Session not found")
                    if _is_session_in_temporal_stasis(debug_sid, sess):
                        raise ValueError("Cannot override weather while in a temporal stasis realm")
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
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                extra_payload["session"] = await _finalize_debug_session_update(
                    debug_sid,
                    user_id,
                    updated_raw,
                    eff_dbg_reveal,
                )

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
                extra_payload["session"] = await _finalize_debug_session_update(
                    debug_sid,
                    user_id,
                    updated_raw,
                    eff_dbg_reveal,
                )

    elif req.action in ("spawn_seasonal_apex", "force_festival_shop_refresh"):
        debug_sid = req.session_id or await adb(db.get_active_session_id_for_user, user_id)
        if not debug_sid:
            raise HTTPException(status_code=404, detail="No active session found")
        if req.session_id is None:
            await verify_session_participant(request, debug_sid, user_id)

        if req.action == "spawn_seasonal_apex":
            def _apply_spawn_seasonal_apex() -> tuple[dict, dict]:
                with db.UnitOfWork():
                    sess = db.get_session(debug_sid)
                    if not sess:
                        raise LookupError("Session not found")
                    if _is_session_in_temporal_stasis(debug_sid, sess):
                        raise ValueError("Cannot spawn seasonal Apex Contract while in temporal stasis.")
                    scen = str(sess.get("scenario") or "fantasy")
                    if not scenario_data.is_combat_enabled(scen):
                        raise ValueError(f"Scenario '{scen}' is non-combat and cannot spawn an Apex Contract.")
                    apex_res = sync_seasonal_apex_contract_for_session(debug_sid, sess, force_spawn=True)
                    fresh = db.get_session(debug_sid)
                    return (dict(fresh) if isinstance(fresh, dict) else dict(sess)), dict(apex_res)

            async with distributed_session_lock(debug_sid, owner_id=f"debug:{user_id}"):
                try:
                    updated_raw, apex_sync = await adb(_apply_spawn_seasonal_apex)
                except LookupError as exc:
                    raise HTTPException(status_code=404, detail=str(exc)) from exc
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                extra_payload["apex_contract_sync"] = apex_sync
                extra_payload["session"] = await _finalize_debug_session_update(
                    debug_sid,
                    user_id,
                    updated_raw,
                    eff_dbg_reveal,
                )

        else:
            def _apply_force_festival_shop_refresh() -> dict:
                with db.UnitOfWork():
                    sess = db.get_session(debug_sid)
                    if not sess:
                        raise LookupError("Session not found")
                    if _is_session_in_temporal_stasis(debug_sid, sess):
                        raise ValueError("Cannot refresh festival shop cache while in temporal stasis.")
                    raw_merch = sess.get("merchant")
                    if isinstance(raw_merch, dict):
                        merchant = dict(raw_merch)
                    elif isinstance(sess.get("merchant_json"), str) and sess["merchant_json"].strip():
                        try:
                            loaded_m = json.loads(sess["merchant_json"])
                            merchant = dict(loaded_m) if isinstance(loaded_m, dict) else {}
                        except Exception:
                            merchant = {}
                    else:
                        merchant = {}
                    db.invalidate_session_shop_stocks(debug_sid, clear_buyback=True, reset_haggle=True)
                    merchant["festival_shop_sig"] = ""
                    merchant["restock_day"] = 0
                    merchant.pop("last_restock_day", None)
                    merchant["shop_refresh_nonce"] = int(merchant.get("shop_refresh_nonce") or 0) + 1
                    merchant["stock"] = []
                    merchant["phone_stock"] = []
                    merchant["school_mart_stock"] = []
                    catalogues = merchant.get("catalogues")
                    if isinstance(catalogues, dict):
                        updated_cats: dict[str, Any] = {}
                        for ckey, cval in catalogues.items():
                            if isinstance(cval, dict):
                                next_cat = {**cval, "festival_shop_sig": "", "restock_day": 0, "stock": []}
                                next_cat.pop("last_restock_day", None)
                                updated_cats[ckey] = next_cat
                            else:
                                updated_cats[ckey] = cval
                        merchant["catalogues"] = updated_cats
                    db.save_merchant_state(debug_sid, merchant)
                    fresh = db.get_session(debug_sid)
                    return dict(fresh) if isinstance(fresh, dict) else dict(sess)

            async with distributed_session_lock(debug_sid, owner_id=f"debug:{user_id}"):
                try:
                    updated_raw = await adb(_apply_force_festival_shop_refresh)
                except LookupError as exc:
                    raise HTTPException(status_code=404, detail=str(exc)) from exc
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                invalidate_examine_cache(debug_sid)
                extra_payload["festival_shop_refreshed"] = True
                extra_payload["session"] = await _finalize_debug_session_update(
                    debug_sid,
                    user_id,
                    updated_raw,
                    eff_dbg_reveal,
                )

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
                    extra_payload["session"] = await _finalize_debug_session_update(
                        debug_sid, user_id, reset_sess_raw, False
                    )

    if req.debug_reveal_all_info is not None or req.action == "reset_all":
        if debug_sid is None:
            debug_sid = req.session_id or await adb(db.get_active_session_id_for_user, user_id)
        if debug_sid:
            if req.session_id is None and "session" not in extra_payload:
                await verify_session_participant(request, debug_sid, user_id)
            invalidate_examine_cache(debug_sid)
            if "session" not in extra_payload:
                async with distributed_session_lock(debug_sid, owner_id=f"debug:{user_id}"):
                    raw_dbg_sess = await adb(db.get_session, debug_sid)
                    if isinstance(raw_dbg_sess, dict):
                        extra_payload["session"] = await _finalize_debug_session_update(
                            debug_sid, user_id, dict(raw_dbg_sess), eff_dbg_reveal
                        )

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
    except WebSocketDisconnect:
        manager.disconnect(session_id, websocket)
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        manager.disconnect(session_id, websocket)
