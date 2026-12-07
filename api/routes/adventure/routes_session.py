from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
import db
import game_engine
from typing import Optional
from fastapi import (
    APIRouter,
    Body,
    HTTPException,
    Request,
)
from fastapi.responses import JSONResponse, Response
from db import adb
from content.scenario_data import get_scenario_display_name
from mechanics.system.text_bounds import MAX_ACTIVE_SESSION_SLOTS
from mechanics.world.calendar import (
    build_calendar_hud_payload,
    build_weather_hud_payload,
    build_year_calendar_overview,
    is_scene_sheltered_or_indoor,
    normalize_season_length,
    resolve_calendar_date,
    resolve_current_weather,
)
from mechanics.world.locations.realms import build_session_realm_summary
from services.examine_service import invalidate_examine_cache
from services.storybook_export import (
    build_epub_bytes,
    build_storybook_filename,
    load_save_slot_chronicle_payload,
    load_session_chronicle_payload,
)
from services.turn_service import TurnService
from ...security import (
    check_auth_rate_limit,
    check_llm_rate_limit,
    extract_actor_token,
    extract_verified_token_claims,
    is_local_or_tailscale_origin,
    is_strict_auth_context,
    verify_optional_strict_actor,
    verify_session_participant,
    verify_user_access,
)
from ...deps import (
    EndAdventureRequest,
    JoinAdventureRequest,
    KickMemberRequest,
    LeaveSessionRequest,
    LoadSlotRequest,
    RegenerateInviteRequest,
    ResumeSessionRequest,
    SaveSlotRequest,
    StartAdventureRequest,
    distributed_adventure_lock,
    logger,
    manager,
    run_idempotent_mutation,
)
from .in_flight import (
    _IN_FLIGHT_START_TASKS,
    _LAST_TURN_ERRORS,
    _START_JOBS,
    _cancel_session_in_flight_task,
    _cancel_unstarted_in_flight_entry_locked,
    _get_active_in_flight_start,
    _get_start_job,
    _prune_completed_start_jobs,
    _spawn_background_task,
)
from .enrichment import (
    _trigger_scene_image_broadcast,
    enrich_session_for_client,
    heal_session_before_projection,
)

router = APIRouter()


@router.get("/api/adventure/session-image/{session_id}")
async def get_session_image(session_id: int, request: Request = None):
    """Lightweight polling endpoint returning the latest scene_image_url for active turn reconciliation."""
    sess, _ = await verify_session_participant(request, session_id)
    raw_hist = list(sess.get("history") or [])
    last_img = raw_hist[-1].get("scene_image_url") if (raw_hist and isinstance(raw_hist[-1], dict)) else None
    return {
        "session_id": session_id,
        "scene_image_url": sess.get("scene_image_url") or last_img,
        "history_image_url": last_img,
        "scene_title": sess.get("scene_title", ""),
    }



@router.get("/api/adventure/lobbies")
async def list_open_lobbies(request: Request = None):
    """Lists open public multiplayer adventure sessions available to join."""
    await verify_optional_strict_actor(request)
    raw_lobbies = await adb(db.list_open_lobbies_with_members, 20)
    lobbies = []
    for row in raw_lobbies:
        disp = get_scenario_display_name(row["scenario"])
        lobbies.append({
            **row,
            "scenario_display_name": disp,
            "scene_title": row.get("scene_title") or disp,
            "invite_code": str(row.get("invite_code") or ""),
            "is_public": bool(row.get("is_public")),
        })
    return {"lobbies": lobbies}


@router.get("/api/adventure/character-sessions/{character_id}")
async def get_character_sessions_endpoint(character_id: int, request: Request = None):
    """Returns all active sessions for a character across their active campaign slots."""
    char = await adb(db.get_character_by_id, character_id)
    if not char:
        return {"sessions": []}
    await verify_user_access(request, char["user_id"])
    user_id = char["user_id"]

    def _load_and_enrich_char_sessions() -> list[dict]:
        with db.ReadUnitOfWork():
            sessions = db.get_character_sessions(character_id)
            if not sessions:
                return []
            shared_settings = db.get_settings(user_id) or {}
            shared_inv = db.get_inventory(user_id, char=char) or []
            from db.characters import _apply_debug_stat_override
            sids = [int(s["id"]) for s in sessions if s and s.get("id")]
            pacts_by_sid: dict[int, list[dict]] = {}
            grudges_by_sid: dict[int, list[dict]] = {}
            if sids:
                pacts_by_sid, grudges_by_sid = db.get_sessions_player_pacts_and_grudges_batch(
                    sids, int(user_id), character_id=character_id
                )
            out: list[dict] = []
            for s in sessions:
                s_id = int(s["id"]) if s and s.get("id") else None
                slot_pacts = pacts_by_sid.get(s_id, []) if s_id is not None else []
                slot_grudges = grudges_by_sid.get(s_id, []) if s_id is not None else []
                slot_char = _apply_debug_stat_override(
                    dict(char),
                    settings=shared_settings,
                    session_id=s_id,
                    active_pacts=slot_pacts,
                    active_grudges=slot_grudges,
                )
                out.append(
                    enrich_session_for_client(
                        s,
                        user_id,
                        read_only=True,
                        preloaded_settings=shared_settings,
                        preloaded_char=slot_char,
                        preloaded_inv=shared_inv,
                        preloaded_pacts=slot_pacts,
                        preloaded_physical_state=s.get("physical_state") if isinstance(s.get("physical_state"), dict) else None,
                    )
                )
            return out

    enriched = await adb(_load_and_enrich_char_sessions)
    return {"sessions": enriched}


@router.post("/api/adventure/resume")
async def resume_session_endpoint(req: ResumeSessionRequest, request: Request = None):
    """Switches the active adventure to the selected session/slot and returns enriched session state."""
    session_row, eff_uid = await verify_session_participant(request, req.session_id, req.user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, eff_uid)

    char = None
    if req.character_id is not None:
        char = await adb(db.get_character_by_id, int(req.character_id))
        if not char:
            raise HTTPException(status_code=404, detail="Character not found.")
        if int(char.get("user_id") or 0) != int(canonical_id):
            raise HTTPException(status_code=403, detail="Forbidden: character belongs to another user.")
    if not char:
        char = await adb(db.get_character, canonical_id, session_id=req.session_id)

    if char:
        await adb(db.set_character_active_session, char["id"], req.session_id)

    await adb(db.sync_user_settings_to_session, canonical_id, req.session_id)
    fresh_session = await adb(db.get_session, req.session_id)
    if fresh_session:
        session_row = fresh_session

    try:
        await adb(game_engine.heal_session_quests_on_load, req.session_id)
    except Exception:
        pass

    sess_dict = dict(session_row)
    pre_roster = await adb(heal_session_before_projection, sess_dict, req.session_id)
    enriched = await adb(
        enrich_session_for_client,
        sess_dict,
        canonical_id,
        pre_agent_roster=pre_roster,
        pre_healed=True,
    )
    return {"success": True, "session": enriched}


@router.get("/api/adventure/active-session/{user_id}")
async def get_active_session(user_id: int, request: Request = None):
    """Gets the active adventure session for a user."""
    await verify_user_access(request, user_id)
    session_id = await adb(db.get_active_session_id_for_user, user_id)
    if not session_id:
        return {"has_active_session": False, "session": None}

    session = await adb(db.get_session, session_id)
    if not session:
        return {"has_active_session": False, "session": None}

    session = await adb(enrich_session_for_client, session, user_id, read_only=True)

    return {
        "has_active_session": True,
        "session": session
    }


async def _execute_start_adventure_locked(
    req: StartAdventureRequest,
    canonical_id: int,
    lock_sids: list[int],
) -> dict:
    """Acquire adventure lock, run TurnService.start_adventure, enrich session, and broadcast."""
    async with distributed_adventure_lock(canonical_id, lock_sids):
        for _l_sid in lock_sids:
            _cancel_unstarted_in_flight_entry_locked(_l_sid)
        from api.routes.auth_characters import rebuild_verified_client_starter_loadout
        eff_is_public = bool(req.is_public) if req.is_public is not None else False
        try:
            start_result = await TurnService.start_adventure(
                req.user_id,
                character_id=req.character_id,
                scenario=req.scenario,
                tags=req.tags,
                mode=req.mode,
                capacity=req.capacity,
                slot=req.slot,
                char_class=req.char_class,
                class_description=req.class_description,
                weapon_name=req.weapon_name,
                weapon_description=req.weapon_description,
                starter_loadout=req.starter_loadout,
                starter_loadout_builder=rebuild_verified_client_starter_loadout,
                starting_faction=req.starting_faction,
                origin_mode=getattr(req, "origin_mode", None),
                student_grade=getattr(req, "student_grade", None),
                attribute=req.attribute,
                combat_archetype=req.combat_archetype,
                ability_medium=req.ability_medium,
                stats_override={
                    "str": req.str_val,
                    "per": req.per,
                    "end": req.end,
                    "cha": req.cha,
                    "int": req.int_val,
                    "agi": req.agi,
                    "luk": req.luk,
                },
                appearance=req.appearance,
                stature=getattr(req, "stature", None),
                physique=getattr(req, "physique", None),
                breast_size=req.breast_size,
                penis_size=req.penis_size,
                asset_texture=req.asset_texture,
                rear_size=getattr(req, "rear_size", None),
                rear_texture=getattr(req, "rear_texture", None),
                schedule_chapter_plan=True,
                is_public=eff_is_public,
            )
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except PermissionError as e:
            raise HTTPException(status_code=403, detail=str(e))
        except (ValueError, OverflowError) as e:
            raise HTTPException(status_code=400, detail=str(e))
        except RuntimeError as e:
            raise HTTPException(status_code=500, detail=str(e))

        session_id = start_result["session_id"]
        scenario_key = start_result["scenario_key"]
        scene = start_result["scene"]
        updated_session = start_result["session"]
        updated_session = await adb(enrich_session_for_client, updated_session, req.user_id)

        await manager.broadcast(session_id, {
            "type": "NEW_SCENE",
            "session": updated_session,
            "sync_timestamp": time.time()
        })

        if updated_session.get("image_gen_enabled"):
            _spawn_background_task(
                _trigger_scene_image_broadcast(
                    session_id,
                    updated_session.get("scene_title", ""),
                    updated_session.get("narrative", ""),
                    updated_session.get("current_location", ""),
                    scenario_key,
                    image_prompt=None,
                    outcome=scene,
                )
            )

        return {"success": True, "session": updated_session}


@router.post("/api/adventure/start")
async def start_adventure(req: StartAdventureRequest, request: Request = None):
    """Starts a new adventure session (Solo or Multiplayer) and generates the opening scene."""
    await verify_user_access(request, req.user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, req.user_id)
    if req.slot is None:
        pre_target_slot = 1
    else:
        if isinstance(req.slot, bool):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid campaign slot (must be 1–{MAX_ACTIVE_SESSION_SLOTS}).",
            )
        try:
            pre_target_slot = int(req.slot)
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid campaign slot (must be 1–{MAX_ACTIVE_SESSION_SLOTS}).",
            ) from exc
        if not (1 <= pre_target_slot <= MAX_ACTIVE_SESSION_SLOTS):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid campaign slot (must be 1–{MAX_ACTIVE_SESSION_SLOTS}).",
            )
    check_llm_rate_limit(
        request,
        canonical_id,
        bucket="turn",
        capacity=4.0,
        refill_per_sec=0.2,
    )
    pre_char = None
    if req.character_id is not None:
        pre_char = await adb(db.get_character_by_id, int(req.character_id))
        if not pre_char:
            raise HTTPException(status_code=404, detail="Character not found. Create a character first!")
        if int(pre_char.get("user_id") or 0) != int(canonical_id):
            raise HTTPException(status_code=403, detail="Forbidden: character belongs to another user.")
    if not pre_char:
        pre_char = await adb(db.get_character, canonical_id)
    pre_slot_sess = (
        await adb(db.get_character_session_in_slot, pre_char["id"], pre_target_slot)
        if pre_char
        else None
    )
    lock_sids = [
        int(s)
        for s in (
            (pre_char or {}).get("active_session_id"),
            (pre_slot_sess or {}).get("id"),
        )
        if s
    ]
    if (pre_slot_sess or {}).get("id"):
        await _cancel_session_in_flight_task(int(pre_slot_sess["id"]))
        _LAST_TURN_ERRORS.pop(int(pre_slot_sess["id"]), None)
    if _get_active_in_flight_start(canonical_id) is not None:
        raise HTTPException(
            status_code=409,
            detail="Adventure start already in progress for this user. Please wait.",
        )

    if not req.async_start:
        return await _execute_start_adventure_locked(req, canonical_id, lock_sids)

    _prune_completed_start_jobs()
    start_id = uuid.uuid4().hex
    entry: dict = {
        "start_id": start_id,
        "user_id": int(canonical_id),
        "status": "running",
        "started_at": time.time(),
        "finished_at": None,
        "session": None,
        "error": None,
        "status_code": None,
        "task": None,
    }
    _IN_FLIGHT_START_TASKS[int(canonical_id)] = entry
    _START_JOBS[start_id] = entry

    async def _run_start_bg() -> None:
        try:
            result = await _execute_start_adventure_locked(req, canonical_id, lock_sids)
            entry["status"] = "completed"
            entry["session"] = result.get("session")
            entry["finished_at"] = time.time()
        except asyncio.CancelledError:
            entry["status"] = "failed"
            entry["status_code"] = 500
            entry["error"] = "Adventure embarkation cancelled."
            entry["finished_at"] = time.time()
            raise
        except HTTPException as http_err:
            entry["status"] = "failed"
            entry["status_code"] = http_err.status_code
            entry["error"] = str(http_err.detail or "Failed to embark on adventure.")
            entry["finished_at"] = time.time()
        except Exception as exc:
            logger.error("Unhandled async embark error for user %s: %s", canonical_id, exc, exc_info=True)
            entry["status"] = "failed"
            entry["status_code"] = 500
            entry["error"] = str(exc) or "Failed to embark on adventure."
            entry["finished_at"] = time.time()
        finally:
            if _IN_FLIGHT_START_TASKS.get(int(canonical_id)) is entry:
                _IN_FLIGHT_START_TASKS.pop(int(canonical_id), None)

    release_reservation = True
    try:
        bg_task = _spawn_background_task(_run_start_bg())
        entry["task"] = bg_task
        release_reservation = False
        return JSONResponse(
            status_code=202,
            content={
                "status": "accepted",
                "start_id": start_id,
                "user_id": int(canonical_id),
                "started_at": entry["started_at"],
            },
        )
    finally:
        if release_reservation and _IN_FLIGHT_START_TASKS.get(int(canonical_id)) is entry:
            _IN_FLIGHT_START_TASKS.pop(int(canonical_id), None)


@router.get("/api/adventure/start-status/{user_id}/{start_id}")
async def get_start_adventure_status(user_id: int, start_id: str, request: Request = None):
    """Returns status and result of an async embarkation job for the requesting user."""
    await verify_user_access(request, user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, user_id)
    job = _get_start_job(start_id)
    if not job or int(job.get("user_id") or 0) != int(canonical_id):
        raise HTTPException(status_code=404, detail="Embarkation job not found.")
    if job["status"] == "running":
        return {
            "status": "running",
            "start_id": start_id,
            "elapsed_seconds": round(max(0.0, time.time() - float(job.get("started_at") or time.time())), 1),
        }
    if job["status"] == "completed":
        return {
            "status": "completed",
            "start_id": start_id,
            "success": True,
            "session": job["session"],
        }
    return {
        "status": "failed",
        "start_id": start_id,
        "error": job.get("error") or "Failed to embark on adventure.",
        "status_code": int(job.get("status_code") or 500),
    }


@router.post("/api/adventure/join")
async def join_adventure(req: JoinAdventureRequest, request: Request = None):
    """Joins an existing multiplayer adventure session by invite code (or session ID on localhost/Tailscale)."""
    check_auth_rate_limit(request, bucket="adventure_join", limit=15, window_seconds=60.0)
    eff_uid = await verify_user_access(request, req.user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, eff_uid)
    raw_code = str(req.invite_code or req.join_code or "").strip()
    if not raw_code:
        raise HTTPException(status_code=400, detail="Invite code is required.")

    matched_by_code = await adb(db.get_session_by_invite_code, raw_code)
    if matched_by_code is not None:
        session_id = int(matched_by_code["id"])
    elif raw_code.isdigit():
        if not is_local_or_tailscale_origin(request):
            raise HTTPException(
                status_code=403,
                detail="Numeric session ID join is restricted to localhost or Tailscale. Please use an invite code.",
            )
        session_id = int(raw_code)
    else:
        raise HTTPException(status_code=404, detail="Active adventure session not found with that invite code.")

    async with distributed_adventure_lock(canonical_id, session_id):
        session_row = await adb(db.get_session, session_id)
        if not session_row or session_row.get("status") not in ("waiting", "active"):
            raise HTTPException(status_code=404, detail="Active adventure session not found with that invite code.")

        mode = str(session_row.get("mode") or "solo").strip().lower()
        capacity = int(session_row.get("capacity") or 1)
        if mode == "solo" or capacity <= 1:
            raise HTTPException(status_code=403, detail="Cannot join a private solo adventure session.")

        char = await adb(db.get_character, canonical_id)
        if not char:
            raise HTTPException(status_code=404, detail="Character not found. Create a character first.")

        session_fresh, join_err = await adb(db.join_multiplayer_session, session_id, canonical_id, char["id"])
        if join_err == "not_found":
            raise HTTPException(status_code=404, detail="Active adventure session not found with that invite code.")
        if join_err == "full":
            raise HTTPException(status_code=400, detail="This adventure session is already full.")
        session = await adb(enrich_session_for_client, dict(session_fresh), canonical_id)

    await manager.broadcast_presence(session_id)
    return {"success": True, "session": session}


@router.post("/api/adventure/{session_id}/invite/regenerate")
async def regenerate_invite_code(
    session_id: int,
    req: Optional[RegenerateInviteRequest] = Body(default=None),
    request: Request = None,
):
    """Rotate the invite code for an active/waiting co-op session (host-only)."""
    session_row, eff_uid = await verify_session_participant(
        request,
        session_id,
        req.user_id if req is not None else None,
    )
    canonical_id = await adb(db.resolve_canonical_user_id, eff_uid)
    host_uid = int(session_row.get("host_user_id") or 0)
    if host_uid not in (int(eff_uid), int(canonical_id)):
        raise HTTPException(status_code=403, detail="Only the session host can regenerate the invite code.")
    mode = str(session_row.get("mode") or "solo").strip().lower()
    capacity = int(session_row.get("capacity") or 1)
    if mode == "solo" or capacity <= 1:
        raise HTTPException(status_code=400, detail="Solo sessions do not support invite codes.")

    async with distributed_adventure_lock(canonical_id, session_id):
        new_code = await adb(db.regenerate_session_invite_code, session_id)
    if not new_code:
        raise HTTPException(status_code=404, detail="Active adventure session not found.")
    return {"success": True, "session_id": int(session_id), "invite_code": new_code}


@router.post("/api/adventure/{session_id}/kick")
async def kick_session_member(
    session_id: int,
    req: KickMemberRequest,
    request: Request = None,
):
    """Remove a target participant from a co-op session and disconnect their WebSocket (host-only)."""
    session_row, eff_uid = await verify_session_participant(request, session_id, req.user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, eff_uid)
    host_uid = int(session_row.get("host_user_id") or 0)
    if host_uid not in (int(eff_uid), int(canonical_id)):
        raise HTTPException(status_code=403, detail="Only the session host can remove party members.")
    target_uid = int(req.target_user_id)
    if target_uid in (int(eff_uid), int(canonical_id)):
        raise HTTPException(status_code=400, detail="Cannot kick yourself. Use leave session instead.")

    new_invite_code: Optional[str] = None
    async with distributed_adventure_lock(canonical_id, session_id):
        result, err = await adb(db.leave_or_kick_multiplayer_session, session_id, target_uid)
        if err not in ("not_found", "not_member") and result is not None and not result.get("session_finished"):
            new_invite_code = await adb(db.regenerate_session_invite_code, session_id)
    if err in ("not_found", "not_member") or result is None:
        raise HTTPException(status_code=404, detail="Target member not found in this session.")

    await manager.disconnect_user(
        session_id,
        target_uid,
        event_type="KICKED",
        reason="You have been removed from this session by the host.",
        close_code=4003,
    )
    if not result.get("session_finished"):
        await manager.broadcast_presence(session_id)
    return {
        "success": True,
        "session_id": int(session_id),
        "removed_user_id": result["removed_user_id"],
        "remaining_members": result["remaining_members"],
        "new_host_user_id": result["new_host_user_id"],
        "host_transferred": result["host_transferred"],
        "session_finished": result["session_finished"],
        "invite_code": new_invite_code,
    }


@router.post("/api/adventure/{session_id}/leave")
async def leave_session(
    session_id: int,
    req: Optional[LeaveSessionRequest] = Body(default=None),
    request: Request = None,
):
    """Leave an adventure session, transferring host role if needed or finishing if empty."""
    _, eff_uid = await verify_session_participant(
        request,
        session_id,
        req.user_id if req is not None else None,
    )
    canonical_id = await adb(db.resolve_canonical_user_id, eff_uid)

    async with distributed_adventure_lock(canonical_id, session_id):
        result, err = await adb(db.leave_or_kick_multiplayer_session, session_id, canonical_id)
    if err in ("not_found", "not_member") or result is None:
        raise HTTPException(status_code=404, detail="Active session membership not found.")

    await manager.disconnect_user(
        session_id,
        canonical_id,
        event_type="LEFT_SESSION",
        reason="You left the adventure session.",
        close_code=1000,
    )
    if not result.get("session_finished"):
        await manager.broadcast_presence(session_id)
    return {
        "success": True,
        "session_id": int(session_id),
        "removed_user_id": result["removed_user_id"],
        "remaining_members": result["remaining_members"],
        "new_host_user_id": result["new_host_user_id"],
        "host_transferred": result["host_transferred"],
        "session_finished": result["session_finished"],
    }


@router.post("/api/adventure/end")
async def end_adventure(req: EndAdventureRequest, request: Request = None):
    """Ends/finishes an active adventure session."""
    _, verified_uid = await verify_session_participant(request, req.session_id, req.user_id)
    await _cancel_session_in_flight_task(req.session_id)
    async with distributed_adventure_lock(verified_uid, req.session_id):
        _cancel_unstarted_in_flight_entry_locked(req.session_id)
        await adb(db.finish_session, req.session_id)
    return {"success": True, "session_id": req.session_id}


MAX_SAVE_IMPORT_BYTES = 15 * 1024 * 1024
_HEADER_SAFE_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _build_safe_download_filename(raw_title: Optional[str], suffix: str) -> str:
    slug = _HEADER_SAFE_SLUG_RE.sub("-", str(raw_title or "hikayat-save").lower()).strip("-")[:56] or "hikayat-save"
    return f"{slug}{suffix}"


@router.get("/api/saves/export/{user_id}")
async def export_save_bundle(user_id: int, slot_name: Optional[str] = None, request: Request = None):
    """Exports a portable `.hikayat.json` save bundle for a named slot or the active session."""
    await verify_user_access(request, user_id)
    try:
        bundle = await adb(db.export_adventure_save_bundle, user_id, slot_name=slot_name)
    except ValueError as e:
        msg = str(e)
        status = 404 if "not found" in msg.lower() else 400
        raise HTTPException(status_code=status, detail=msg)
    fname = _build_safe_download_filename(bundle.get("slot_name") or bundle.get("scenario"), ".hikayat.json")
    return JSONResponse(
        content=bundle,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/api/saves/import")
async def import_save_bundle(request: Request):
    """Validates and imports a portable `.hikayat.json` save bundle (capped at 15 MB)."""
    pre_token = extract_actor_token(request)
    if pre_token is not None:
        if extract_verified_token_claims(pre_token) is None:
            raise HTTPException(status_code=401, detail="Authentication required or invalid actor token.")
    elif is_strict_auth_context(request):
        raise HTTPException(status_code=401, detail="Authentication required or invalid actor token.")

    raw_cl = request.headers.get("content-length")
    if raw_cl is not None:
        try:
            if int(raw_cl) > MAX_SAVE_IMPORT_BYTES:
                raise HTTPException(status_code=413, detail="Save bundle exceeds the 15 MB import limit.")
        except ValueError:
            pass

    chunks: list[bytes] = []
    total_bytes = 0
    async for chunk in request.stream():
        if not chunk:
            continue
        total_bytes += len(chunk)
        if total_bytes > MAX_SAVE_IMPORT_BYTES:
            raise HTTPException(status_code=413, detail="Save bundle exceeds the 15 MB import limit.")
        chunks.append(chunk)

    try:
        payload = json.loads(b"".join(chunks).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Expected a JSON object payload.")

    raw_uid = payload.get("user_id")
    if isinstance(raw_uid, bool) or raw_uid is None:
        raise HTTPException(status_code=400, detail="user_id is required.")
    try:
        req_user_id = int(raw_uid)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid user_id.")

    bundle = payload.get("bundle")
    if not isinstance(bundle, dict):
        raise HTTPException(status_code=400, detail="bundle object is required.")
    slot_name = payload.get("slot_name")
    if slot_name is not None and not isinstance(slot_name, str):
        raise HTTPException(status_code=400, detail="slot_name must be a string.")
    create_new_char = bool(payload.get("create_new_character", False))

    eff_uid = await verify_user_access(request, req_user_id)
    active_sid = await adb(db.get_active_session_id_for_user, eff_uid)
    async with distributed_adventure_lock(eff_uid, active_sid):
        try:
            res = await adb(
                db.import_adventure_save_bundle,
                eff_uid,
                bundle,
                slot_name=slot_name,
                create_new_character=create_new_char,
            )
            return {"success": True, **res}
        except (ValueError, OverflowError) as e:
            raise HTTPException(status_code=400, detail=str(e))


@router.get("/api/saves/{user_id}/{slot_name}/export/epub")
async def export_save_slot_epub(
    user_id: int,
    slot_name: str,
    include_images: bool = True,
    request: Request = None,
):
    """Exports an EPUB3 storybook built from a saved adventure checkpoint."""
    await verify_user_access(request, user_id)
    try:
        payload = await adb(load_save_slot_chronicle_payload, user_id, slot_name)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    epub_bytes = await adb(build_epub_bytes, payload, include_images=bool(include_images))
    filename = build_storybook_filename(payload, ".epub")
    return Response(
        content=epub_bytes,
        media_type="application/epub+zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/api/saves/{user_id}/{slot_name}/chronicle")
async def get_save_slot_chronicle(user_id: int, slot_name: str, request: Request = None):
    """Returns a sanitized chronicle payload for a saved slot so Markdown/HTML can be exported client-side."""
    await verify_user_access(request, user_id)
    try:
        payload = await adb(load_save_slot_chronicle_payload, user_id, slot_name)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {
        "success": True,
        "chronicle": payload,
        "session": payload,
        "character": payload.get("character"),
        "tapestry": payload.get("tapestry"),
    }


@router.get("/api/adventure/{session_id}/export/epub")
async def export_adventure_epub(
    session_id: int,
    include_images: bool = True,
    request: Request = None,
):
    """Exports an EPUB3 storybook for a live adventure session."""
    _, eff_uid = await verify_session_participant(request, session_id)
    try:
        payload = await adb(load_session_chronicle_payload, session_id, eff_uid)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    epub_bytes = await adb(build_epub_bytes, payload, include_images=bool(include_images))
    filename = build_storybook_filename(payload, ".epub")
    return Response(
        content=epub_bytes,
        media_type="application/epub+zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/api/saves/{user_id}")
async def list_saves(user_id: int, request: Request = None):
    """Lists all adventure save slots for the user's active character."""
    await verify_user_access(request, user_id)
    saves = await adb(db.list_adventure_saves, user_id)
    enriched_saves = []
    manual_count = 0
    autosave_count = 0
    for s in saves:
        sd = dict(s)
        if sd.get("scenario"):
            sd["scenario_display_name"] = get_scenario_display_name(sd["scenario"])
        if sd.get("is_autosave"):
            autosave_count += 1
        else:
            manual_count += 1
        enriched_saves.append(sd)
    return {
        "saves": enriched_saves,
        "manual_count": manual_count,
        "autosave_count": autosave_count,
        "manual_limit": db.MAX_SAVE_SLOTS_PER_CHAR,
        "autosave_limit": db.MAX_AUTOSAVE_SLOTS_PER_CHAR,
    }


@router.post("/api/saves/save")
async def save_slot(req: SaveSlotRequest, request: Request = None):
    """Creates or overwrites a named adventure checkpoint save slot."""
    canonical_uid = await verify_user_access(request, req.user_id)

    async def _exec(_handle=None):
        active_sid = await adb(db.get_active_session_id_for_user, req.user_id)
        async with distributed_adventure_lock(req.user_id, active_sid):
            try:
                res = await adb(db.save_adventure_slot, req.user_id, req.slot_name, overwrite=req.overwrite)
                return res
            except (ValueError, OverflowError) as e:
                raise HTTPException(status_code=400, detail=str(e))

    return await run_idempotent_mutation(
        request,
        canonical_uid,
        "/api/saves/save",
        _exec,
    )


@router.post("/api/saves/load")
async def load_slot(req: LoadSlotRequest, request: Request = None):
    """Restores a named adventure save slot into a fresh active session."""
    await verify_user_access(request, req.user_id)
    active_sid = await adb(db.get_active_session_id_for_user, req.user_id)
    if active_sid:
        await _cancel_session_in_flight_task(active_sid)
    async with distributed_adventure_lock(req.user_id, active_sid):
        _cancel_unstarted_in_flight_entry_locked(active_sid)
        try:
            res = await adb(db.load_adventure_slot, req.user_id, req.slot_name)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))

    session_id = res.get("id") or res.get("session_id")
    try:
        if active_sid:
            invalidate_examine_cache(active_sid)
        if session_id and session_id != active_sid:
            invalidate_examine_cache(session_id)
    except Exception:
        pass
    updated_session = await adb(db.get_session, session_id) if session_id else res
    if updated_session:
        updated_session = await adb(enrich_session_for_client, updated_session, req.user_id)
        await manager.broadcast(session_id, {
            "type": "NEW_SCENE",
            "session": updated_session,
            "sync_timestamp": time.time()
        })

    return {
        "success": True,
        "loaded": res,
        "session": updated_session
    }


@router.delete("/api/saves/{user_id}/{slot_name}")
async def delete_save(user_id: int, slot_name: str, request: Request = None):
    """Deletes a named adventure save slot."""
    await verify_user_access(request, user_id)
    deleted = await adb(db.delete_adventure_save, user_id, slot_name)
    if not deleted:
        raise HTTPException(status_code=404, detail="Save slot not found")
    return {"success": True}


@router.get("/api/adventure/{session_id}/calendar")
async def get_session_calendar(
    session_id: int,
    user_id: Optional[int] = None,
    year: Optional[int] = None,
    request: Request = None,
):
    """Returns read-only 4-season calendar overview, 7-day weather, commitment, and world-event markers."""
    await verify_session_participant(request, session_id, user_id)

    def _load_calendar_overview() -> dict | None:
        with db.ReadUnitOfWork():
            sess = db.get_session_meta(session_id, include_world_node=True)
            if not sess:
                return None
            curr_day = max(1, int(sess.get("current_day") or 1))
            raw_min = sess.get("current_minute")
            curr_min = int(480 if raw_min is None else raw_min) % 1440
            slen = normalize_season_length(sess.get("season_length"))
            cal_state = sess.get("calendar_state") if isinstance(sess.get("calendar_state"), dict) else {}
            cal_date = resolve_calendar_date(curr_day, season_length=slen, calendar_state=cal_state)

            realm_sum = build_session_realm_summary(session_id, sess.get("current_node_id"))
            curr_r = realm_sum.get("current_realm") or {}
            realm_id = str(curr_r.get("realm_id") or "")
            realm_name = str(curr_r.get("name") or "")
            ts_raw = curr_r.get("time_scale", 1.0)
            try:
                is_stasis = float(1.0 if ts_raw is None else ts_raw) <= 0.0
            except (TypeError, ValueError):
                is_stasis = False

            target_year = max(1, min(9999, int(year))) if year is not None else int(cal_date["year"])
            overview = build_year_calendar_overview(
                target_year,
                curr_day,
                season_length=slen,
                calendar_state=cal_state,
            )
            is_indoor = is_scene_sheltered_or_indoor(
                sess,
                current_node=sess.get("current_world_node") if isinstance(sess.get("current_world_node"), dict) else None,
                location=str(sess.get("current_location") or ""),
                realm_id=realm_id,
            )
            weather_state = resolve_current_weather(
                int(session_id),
                curr_day,
                curr_min,
                season_length=slen,
                calendar_state=cal_state,
                scenario_key=str(sess.get("scenario") or "fantasy"),
                realm_id=realm_id,
                is_temporal_stasis=is_stasis,
                is_indoor=is_indoor,
            )
            cal_hud = build_calendar_hud_payload(
                cal_date,
                is_temporal_stasis=is_stasis,
                realm_name=realm_name,
                arrival_toast=None,
            )
            weather_hud = build_weather_hud_payload(weather_state, cal_date)

            weather_by_day: dict[str, dict] = {}
            active_w = weather_hud.get("active")
            if isinstance(active_w, dict) and active_w:
                weather_by_day[str(curr_day)] = {
                    "total_day": curr_day,
                    "day_offset": 0,
                    "archetype": active_w.get("archetype"),
                    "label": active_w.get("label"),
                    "short_label": active_w.get("short_label"),
                    "icon_key": active_w.get("icon_key"),
                    "particle_kind": active_w.get("particle_kind"),
                    "feel_band": active_w.get("feel_band"),
                    "feel_label": active_w.get("feel_label"),
                    "temp_c": active_w.get("temp_c"),
                    "show_temp_c": bool(active_w.get("show_temp_c")),
                }
            for fc in weather_hud.get("forecast_7d") or []:
                if isinstance(fc, dict) and fc.get("total_day") is not None:
                    weather_by_day[str(int(fc["total_day"]))] = dict(fc)

            commitments_by_day: dict[str, list[dict]] = {}
            active_statuses = {"active", "pending", "approaching", "arrived", "in_progress"}
            for cm in db.get_all_session_commitments(session_id) or []:
                if not isinstance(cm, dict):
                    continue
                st = str(cm.get("status") or "").strip().lower()
                if st not in active_statuses:
                    continue
                try:
                    s_day = max(1, int(cm.get("scheduled_day") or 1))
                except (TypeError, ValueError):
                    s_day = 1
                commitments_by_day.setdefault(str(s_day), []).append(
                    {
                        "id": cm.get("id"),
                        "commitment_key": str(cm.get("commitment_key") or ""),
                        "commitment_type": str(cm.get("commitment_type") or "rendezvous"),
                        "target_entity": str(cm.get("target_entity") or ""),
                        "target_location": str(cm.get("target_location") or ""),
                        "scheduled_day": s_day,
                        "start_minute": cm.get("start_minute"),
                        "end_minute": cm.get("end_minute"),
                        "status": st,
                        "title": str(cm.get("title") or cm.get("description") or ""),
                    }
                )

            events_by_day: dict[str, list[dict]] = {}
            we_snap = db.get_world_events_snapshot(session_id) or {}
            visible_events = [
                *(we_snap.get("active_macro_events") or []),
                *(we_snap.get("active_minor_events") or []),
                *(we_snap.get("discovered_rumors") or []),
            ]
            seen_day_keys: dict[str, set[str]] = {}
            for ev in visible_events:
                if not isinstance(ev, dict):
                    continue
                ev_key = str(ev.get("event_key") or ev.get("id") or "")
                ev_summary = {
                    "event_key": ev_key,
                    "entity_type": str(ev.get("entity_type") or ""),
                    "event_subtype": str(ev.get("event_subtype") or ""),
                    "title": str(ev.get("title") or ""),
                    "location_name": str(ev.get("location_name") or ""),
                    "status": str(ev.get("status") or "active"),
                    "expires_day": ev.get("expires_day"),
                }
                target_days = {str(curr_day)}
                if ev.get("expires_day") is not None:
                    try:
                        exp_d = max(1, int(ev["expires_day"]))
                        target_days.add(str(exp_d))
                    except (TypeError, ValueError):
                        pass
                for dk in target_days:
                    dset = seen_day_keys.setdefault(dk, set())
                    if ev_key and ev_key in dset:
                        continue
                    if ev_key:
                        dset.add(ev_key)
                    events_by_day.setdefault(dk, []).append(dict(ev_summary))

            return {
                "session_id": int(session_id),
                "year": int(overview["year"]),
                "season_length": int(overview["season_length"]),
                "days_per_year": int(overview["days_per_year"]),
                "today": overview["today"],
                "seasons": overview["seasons"],
                "calendar": cal_hud,
                "weather": weather_hud,
                "weather_by_day": weather_by_day,
                "commitments_by_day": commitments_by_day,
                "events_by_day": events_by_day,
                "is_temporal_stasis": bool(is_stasis),
                "realm_name": realm_name,
            }

    payload = await adb(_load_calendar_overview)
    if payload is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return payload
