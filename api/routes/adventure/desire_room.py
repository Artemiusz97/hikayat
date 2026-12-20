"""Dedicated FastAPI sandbox endpoints for zero-LLM Room of Desires controls."""
from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

import db
from db import adb
from localization import get_desire_room_text
from mechanics.intimacy.desire_room import (
    DESIRE_ROOM_ALCOVE_NODE_ID,
    DESIRE_ROOM_LOUNGE_NODE_ID,
    apply_desire_room_stage_switch,
    build_desire_room_setup_choices,
    build_desire_room_stage_choices,
    get_desire_room_state,
    is_session_in_desire_room,
    list_eligible_desire_summon_contacts,
    reroll_desire_room,
    resolve_desire_room_display_name,
    summon_campaign_contact_into_desire_room,
    switch_desire_room_venue,
    tune_desire_room_partner,
)
from services.examine_service import invalidate_examine_cache

from ...deps import (
    distributed_session_lock,
    manager,
    serializable_action,
    strip_personal_calendar_from_session,
)
from ...security import resolve_actor_debug_reveal_all, verify_session_participant
from .enrichment import enrich_session_for_client
from .routes_turn import _is_multiplayer_session

router = APIRouter()


class DesireStageRequest(BaseModel):
    user_id: int
    stage: Literal["S1", "S2", "S3", "S4", "S5", "S6"]


class DesireTunePartnerRequest(BaseModel):
    user_id: int
    partner_npc_id: str = Field(..., min_length=1)
    drive_state: Optional[Literal["neutral", "wants_romance", "lustful", "afterglow"]] = None
    openness: Optional[Literal["prude", "moderate", "bold", "shameless"]] = None
    demeanor: Optional[Literal["witty", "tender", "composed", "ardent", "candid", "bashful", "sultry"]] = None
    dynamic: Optional[
        Literal["commanding", "provocateur", "surrendering", "voracious", "unhurried", "devoted", "reciprocal"]
    ] = None
    experience_mode: Optional[Literal["virgin", "experienced"]] = None
    turn_offs_mode: Optional[Literal["default", "none", "strict_discretion"]] = None
    preset: Optional[Literal["hidden_fire", "all_talk_tease", "shameless_initiator"]] = None


class DesireVenueRequest(BaseModel):
    user_id: int
    target_venue: Optional[Literal["lounge", "alcove"]] = None
    bystanders_enabled: Optional[bool] = None


class DesireRerollRequest(BaseModel):
    user_id: int


class DesireSummonContactRequest(BaseModel):
    user_id: int
    contact_npc_id: str = Field(..., min_length=1)


def _require_active_desire_session(
    session_id: int,
    *,
    conn: Any,
    require_active_phase: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    live_s = dict(db.get_session(session_id) or {})
    if not live_s:
        raise LookupError("Session not found")
    if not is_session_in_desire_room(live_s):
        raise ValueError("Not currently inside the Room of Desires.")
    d_state = get_desire_room_state(session_id, session=live_s, conn=conn)
    if require_active_phase and str((d_state or {}).get("phase") or "").strip().lower() != "active":
        raise ValueError("Room of Desires sandbox controls require active partners.")
    return live_s, d_state


def _append_notice_and_save_scene(
    session_id: int,
    live_s: dict[str, Any],
    d_state: dict[str, Any],
    *,
    label: str,
    notice: str,
    next_choices: list[dict[str, Any]],
    lang: str,
) -> dict[str, Any]:
    theme = str((d_state or {}).get("theme") or "normal").strip().lower()
    p_gender = str((d_state or {}).get("player_gender") or "male")
    curr_nid = str(live_s.get("current_node_id") or "")
    disp_loc = (
        resolve_desire_room_display_name(theme, player_gender=p_gender, language=lang, node_id=curr_nid)
        if theme
        else str(live_s.get("current_location") or "")
    )
    room_nm = str(live_s.get("scene_title") or disp_loc)
    hist = list(live_s.get("history") or [])
    if notice:
        hist.append(
            {
                "type": "action",
                "label": label,
                "stat": "FREE",
                "tier": "free",
                "tier_label": "FREE",
                "outcome_narrative": notice,
                "next_narrative": "",
                "scene_title": room_nm,
                "location": disp_loc,
                "is_desire_room": True,
            }
        )
    db.save_session_scene(
        session_id,
        room_nm,
        str(live_s.get("narrative") or ""),
        next_choices,
        hist,
    )
    return dict(db.get_session(session_id) or live_s)


async def _finalize_desire_sandbox_response(
    session_id: int,
    updated_sess: dict[str, Any],
    eff_actor_uid: int,
    is_dbg_reveal: bool,
    *,
    extra_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    invalidate_examine_cache(session_id)
    enriched = await adb(
        enrich_session_for_client,
        updated_sess,
        eff_actor_uid,
        **({"debug_reveal_all": True} if is_dbg_reveal else {}),
    )
    ws_sess = (
        strip_personal_calendar_from_session(enriched)
        if _is_multiplayer_session(updated_sess)
        else enriched
    )
    await manager.broadcast(
        session_id,
        {"type": "UPDATE_SCENE", "session": serializable_action(ws_sess)},
    )
    payload: dict[str, Any] = {
        "status": "resolved",
        "session": serializable_action(enriched),
    }
    if extra_payload:
        payload.update(extra_payload)
    return payload


@router.post("/api/adventure/desire-room/{session_id}/stage")
async def set_desire_room_stage(session_id: int, req: DesireStageRequest, request: Request = None):
    """Instantly switch Room of Desires intimacy stage (S1-S6) without an LLM call."""
    _, verified_uid = await verify_session_participant(request, session_id, req.user_id, require_turn=True)
    eff_uid = int(verified_uid or req.user_id or 0)
    is_dbg_reveal = await resolve_actor_debug_reveal_all(request, eff_uid)

    async with distributed_session_lock(session_id):
        def _tx() -> tuple[dict[str, Any], str]:
            with db.UnitOfWork() as conn:
                live_s, d_state = _require_active_desire_session(session_id, conn=conn, require_active_phase=True)
                lang = str(live_s.get("narration_language") or live_s.get("language") or "en")
                res = apply_desire_room_stage_switch(session_id, req.stage, session=live_s, conn=conn)
                fresh_s = dict(db.get_session(session_id) or live_s)
                next_choices = build_desire_room_stage_choices(
                    session_id,
                    session=fresh_s,
                    physical_state=res.get("physical_state"),
                    language=lang,
                    conn=conn,
                )
                notice = get_desire_room_text(f"stage_{req.stage.lower()}_notice", lang)
                updated_s = _append_notice_and_save_scene(
                    session_id,
                    fresh_s,
                    d_state,
                    label=req.stage,
                    notice=notice,
                    next_choices=next_choices,
                    lang=lang,
                )
                return updated_s, str(res.get("stage") or req.stage)

        try:
            updated_sess, stage_out = await adb(_tx)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return await _finalize_desire_sandbox_response(
            session_id,
            updated_sess,
            eff_uid,
            is_dbg_reveal,
            extra_payload={"stage": stage_out},
        )


@router.post("/api/adventure/desire-room/{session_id}/tune-partner")
async def tune_desire_partner_endpoint(session_id: int, req: DesireTunePartnerRequest, request: Request = None):
    """Live zero-LLM update of an active Desire Room partner's drive, 4/7/7 axes, experience, or turn-offs."""
    _, verified_uid = await verify_session_participant(request, session_id, req.user_id, require_turn=True)
    eff_uid = int(verified_uid or req.user_id or 0)
    is_dbg_reveal = await resolve_actor_debug_reveal_all(request, eff_uid)

    async with distributed_session_lock(session_id):
        def _tx() -> tuple[dict[str, Any], dict[str, Any]]:
            with db.UnitOfWork() as conn:
                live_s, d_state = _require_active_desire_session(session_id, conn=conn, require_active_phase=True)
                lang = str(live_s.get("narration_language") or live_s.get("language") or "en")
                res = tune_desire_room_partner(
                    session_id,
                    req.partner_npc_id,
                    drive_state=req.drive_state,
                    openness=req.openness,
                    demeanor=req.demeanor,
                    dynamic=req.dynamic,
                    experience_mode=req.experience_mode,
                    turn_offs_mode=req.turn_offs_mode,
                    preset=req.preset,
                    session=live_s,
                    conn=conn,
                )
                fresh_s = dict(db.get_session(session_id) or live_s)
                next_choices = build_desire_room_stage_choices(
                    session_id,
                    session=fresh_s,
                    language=lang,
                    conn=conn,
                )
                p_name = str(res.get("partner_name") or req.partner_npc_id)
                notice = get_desire_room_text("tune_partner_notice", lang).format(name=p_name)
                updated_s = _append_notice_and_save_scene(
                    session_id,
                    fresh_s,
                    d_state,
                    label=p_name,
                    notice=notice,
                    next_choices=next_choices,
                    lang=lang,
                )
                return updated_s, dict(res.get("tune_state") or {})

        try:
            updated_sess, tune_state = await adb(_tx)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return await _finalize_desire_sandbox_response(
            session_id,
            updated_sess,
            eff_uid,
            is_dbg_reveal,
            extra_payload={"tune_state": tune_state},
        )


@router.post("/api/adventure/desire-room/{session_id}/venue")
async def switch_desire_venue_endpoint(session_id: int, req: DesireVenueRequest, request: Request = None):
    """Switch between Velvet Lounge and Private Alcove or toggle ambient bystanders without LLM calls."""
    _, verified_uid = await verify_session_participant(request, session_id, req.user_id, require_turn=True)
    eff_uid = int(verified_uid or req.user_id or 0)
    is_dbg_reveal = await resolve_actor_debug_reveal_all(request, eff_uid)

    async with distributed_session_lock(session_id):
        def _tx() -> tuple[dict[str, Any], dict[str, Any]]:
            with db.UnitOfWork() as conn:
                live_s, _d_state = _require_active_desire_session(session_id, conn=conn, require_active_phase=True)
                lang = str(live_s.get("narration_language") or live_s.get("language") or "en")
                v_res = switch_desire_room_venue(
                    session_id,
                    target_venue=req.target_venue,
                    bystanders_enabled=req.bystanders_enabled,
                    language=lang,
                    conn=conn,
                )
                fresh_s = dict(db.get_session(session_id) or live_s)
                next_choices = build_desire_room_stage_choices(
                    session_id,
                    session=fresh_s,
                    physical_state=v_res.get("physical_state"),
                    language=lang,
                    conn=conn,
                )
                notice_parts: list[str] = []
                if req.target_venue == "alcove":
                    notice_parts.append(get_desire_room_text("venue_alcove_notice", lang))
                elif req.target_venue == "lounge":
                    notice_parts.append(get_desire_room_text("venue_lounge_notice", lang))
                if req.bystanders_enabled is not None and v_res.get("node_id") == DESIRE_ROOM_LOUNGE_NODE_ID:
                    notice_parts.append(
                        get_desire_room_text(
                            "bystanders_on_notice" if v_res.get("bystanders_enabled") else "bystanders_off_notice",
                            lang,
                        )
                    )
                if not notice_parts:
                    v_key = "venue_alcove_notice" if v_res.get("node_id") == DESIRE_ROOM_ALCOVE_NODE_ID else "venue_lounge_notice"
                    notice_parts.append(get_desire_room_text(v_key, lang))
                updated_d_state = dict(v_res.get("desire_room_state") or {})
                lbl = str(v_res.get("location") or resolve_desire_room_display_name("lounge", language=lang))
                updated_s = _append_notice_and_save_scene(
                    session_id,
                    fresh_s,
                    updated_d_state,
                    label=lbl,
                    notice=" ".join(notice_parts),
                    next_choices=next_choices,
                    lang=lang,
                )
                return updated_s, v_res

        try:
            updated_sess, v_res = await adb(_tx)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return await _finalize_desire_sandbox_response(
            session_id,
            updated_sess,
            eff_uid,
            is_dbg_reveal,
            extra_payload={
                "active_venue": v_res.get("active_venue"),
                "bystanders_enabled": v_res.get("bystanders_enabled"),
            },
        )


@router.post("/api/adventure/desire-room/{session_id}/reroll")
async def reroll_desire_room_endpoint(session_id: int, req: DesireRerollRequest, request: Request = None):
    """Reset the active Desire Room back to room selection while preserving the outer waking snapshot."""
    _, verified_uid = await verify_session_participant(request, session_id, req.user_id, require_turn=True)
    eff_uid = int(verified_uid or req.user_id or 0)
    is_dbg_reveal = await resolve_actor_debug_reveal_all(request, eff_uid)

    async with distributed_session_lock(session_id):
        def _tx() -> dict[str, Any]:
            with db.UnitOfWork() as conn:
                live_s, _d_state = _require_active_desire_session(
                    session_id,
                    conn=conn,
                    require_active_phase=False,
                )
                lang = str(live_s.get("narration_language") or live_s.get("language") or "en")
                next_state = reroll_desire_room(session_id, language=lang, conn=conn)
                fresh_s = dict(db.get_session(session_id) or live_s)
                next_choices = build_desire_room_setup_choices(
                    "choose_room",
                    player_gender=str(next_state.get("player_gender") or "male"),
                    language=lang,
                )
                notice = get_desire_room_text("reroll_notice", lang)
                return _append_notice_and_save_scene(
                    session_id,
                    fresh_s,
                    next_state,
                    label=get_desire_room_text("reroll_label", lang),
                    notice=notice,
                    next_choices=next_choices,
                    lang=lang,
                )

        try:
            updated_sess = await adb(_tx)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return await _finalize_desire_sandbox_response(
            session_id,
            updated_sess,
            eff_uid,
            is_dbg_reveal,
            extra_payload={"phase": "choose_room"},
        )


@router.post("/api/adventure/desire-room/{session_id}/summon-contact")
async def summon_desire_contact_endpoint(session_id: int, req: DesireSummonContactRequest, request: Request = None):
    """Summon an eligible campaign contact into the active Room of Desires at max romantic affinity."""
    _, verified_uid = await verify_session_participant(request, session_id, req.user_id, require_turn=True)
    eff_uid = int(verified_uid or req.user_id or 0)
    is_dbg_reveal = await resolve_actor_debug_reveal_all(request, eff_uid)

    async with distributed_session_lock(session_id):
        def _tx() -> tuple[dict[str, Any], str]:
            with db.UnitOfWork() as conn:
                live_s, _d_state = _require_active_desire_session(
                    session_id,
                    conn=conn,
                    require_active_phase=False,
                )
                lang = str(live_s.get("narration_language") or live_s.get("language") or "en")
                turn_no = int(live_s.get("turn_count") or 1)
                _npcs, next_state = summon_campaign_contact_into_desire_room(
                    session_id,
                    req.contact_npc_id,
                    turn_number=turn_no,
                    language=lang,
                    conn=conn,
                )
                fresh_s = dict(db.get_session(session_id) or live_s)
                next_choices = build_desire_room_stage_choices(
                    session_id,
                    session=fresh_s,
                    language=lang,
                    conn=conn,
                )
                p_name = str((next_state.get("partner_names") or [req.contact_npc_id])[0])
                notice = get_desire_room_text("summon_contact_notice", lang).format(name=p_name)
                updated_s = _append_notice_and_save_scene(
                    session_id,
                    fresh_s,
                    next_state,
                    label=p_name,
                    notice=notice,
                    next_choices=next_choices,
                    lang=lang,
                )
                return updated_s, p_name

        try:
            updated_sess, summoned_name = await adb(_tx)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return await _finalize_desire_sandbox_response(
            session_id,
            updated_sess,
            eff_uid,
            is_dbg_reveal,
            extra_payload={"summoned_name": summoned_name},
        )


@router.get("/api/adventure/desire-room/{session_id}/eligible-contacts")
async def get_eligible_desire_contacts(
    session_id: int,
    user_id: int = Query(...),
    request: Request = None,
):
    """Return existing campaign contacts eligible to be summoned into the Room of Desires."""
    await verify_session_participant(request, session_id, user_id, require_turn=False)

    def _read() -> list[dict[str, Any]]:
        with db.ReadUnitOfWork() as conn:
            live_s = dict(db.get_session(session_id) or {})
            if not live_s:
                raise LookupError("Session not found")
            if not is_session_in_desire_room(live_s):
                raise ValueError("Not currently inside the Room of Desires.")
            return list_eligible_desire_summon_contacts(session_id, session=live_s, conn=conn)

    try:
        contacts = await adb(_read)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"contacts": contacts}
