"""FastAPI read-only academics dossier, timetable, semester arc, and homeroom leaderboard route."""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Mapping, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

import db
import localization
from content.data_paths import load_high_school_semester_arcs_catalog
from content.scenario_data import (
    is_anomalous_high_school_scenario,
    is_student_academic_session,
)
from db import adb
from mechanics.academics import (
    EXCUSED_PASSES_AHS_TERM,
    EXCUSED_PASSES_HS_TERM,
    build_academics_hud,
    build_school_class_prompt,
    fast_forward_academics,
    get_days_until_exam,
    get_term_for_season,
    is_regular_school_day,
    is_term_exam_day,
    resolve_class_slot,
    score_to_letter,
)
from mechanics.world.calendar.calendar_engine import resolve_calendar_date

from ...security import verify_session_participant

router = APIRouter()


class FastForwardAcademicsRequest(BaseModel):
    target: str = "next_exam"
    user_id: Optional[int] = None

_AUTUMN_DEFAULT_ANCHOR: dict[str, int] = {
    "anchor_day": 1,
    "year": 1,
    "season_index": 2,
    "day_of_season": 1,
}

_SCAR_TITLES: dict[str, str] = {
    "hs_scar_early_curfew": "Early Campus Curfew",
    "hs_scar_condemned_wing": "Condemned Wing Lockdown",
    "hs_scar_club_lockout": "Clubroom Lockout",
    "hs_scar_conduct_crackdown": "Strict Conduct Crackdown",
}


def _parse_json_mapping(raw: Any) -> dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return {}


def _parse_json_list(raw: Any) -> list[Any]:
    if isinstance(raw, list):
        return list(raw)
    if isinstance(raw, tuple):
        return list(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return []


def _resolve_origin_mode(session: Mapping[str, Any]) -> str:
    direct = session.get("origin_mode")
    if direct:
        return str(direct)
    extra = _parse_json_mapping(
        session.get("extra") if session.get("extra") is not None else session.get("extra_json")
    )
    return str(extra.get("origin_mode") or "")


def _resolve_localized_scar_title(scar_key: str, language: str = "en") -> str:
    norm = str(scar_key or "").strip().lower()
    lang_code = str(language or "en").strip().lower().split("-")[0][:2] or "en"
    try:
        catalog = load_high_school_semester_arcs_catalog()
        for plot in (catalog.get("plots") or {}).values():
            if not isinstance(plot, Mapping):
                continue
            scar_cfg = plot.get("scar") or {}
            if str(scar_cfg.get("scar_type") or "").strip().lower() == norm:
                title_map = scar_cfg.get("title")
                if isinstance(title_map, Mapping):
                    localized = title_map.get(lang_code) or title_map.get("en")
                    if localized and str(localized).strip():
                        return str(localized).strip()
                elif isinstance(title_map, str) and title_map.strip():
                    return title_map.strip()
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return _SCAR_TITLES.get(norm, scar_key)


def _extract_scar_and_arc_projections(
    macro_events: list[dict[str, Any]],
    acad_state: Mapping[str, Any] | None,
    *,
    language: str = "en",
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    scars: list[dict[str, Any]] = []
    seen_scars: set[str] = set()
    active_arc: dict[str, Any] | None = None
    arc_fallback_title = localization.get_academic_string("active_arc", language=language) if str(language or "en").lower().split("-")[0][:2] != "en" else "Semester Arc"

    for ev in macro_events:
        if not isinstance(ev, Mapping):
            continue
        status = str(ev.get("status") or "active").strip().lower()
        if status != "active":
            continue
        meta = _parse_json_mapping(ev.get("metadata") if ev.get("metadata") is not None else ev.get("metadata_json"))
        mods = _parse_json_mapping(ev.get("modifiers") if ev.get("modifiers") is not None else ev.get("modifiers_json"))
        ev_key = str(ev.get("event_key") or "").strip()
        tmpl_key = str(ev.get("template_key") or "").strip()
        candidates = (
            ev_key,
            tmpl_key,
            str(meta.get("scar_key") or "").strip(),
            str(meta.get("scar_type") or "").strip(),
            str(mods.get("scar_key") or "").strip(),
            str(mods.get("scar_type") or "").strip(),
        )
        matched_scar = next((c for c in candidates if c.lower().startswith("hs_scar_")), "")
        if matched_scar and matched_scar.lower() not in seen_scars:
            seen_scars.add(matched_scar.lower())
            scars.append(
                {
                    "scar_key": matched_scar,
                    "title": str(ev.get("title") or _resolve_localized_scar_title(matched_scar, language)),
                    "description": str(ev.get("description") or ""),
                    "status": status,
                    "event_key": ev_key or matched_scar,
                }
            )
            continue

        is_arc_ev = bool(
            meta.get("is_semester_arc")
            or meta.get("arc_id")
            or ev_key.lower().startswith(("hs_arc_", "semester_arc_"))
            or tmpl_key.lower().startswith(("hs_arc_", "semester_arc_"))
        )
        if active_arc is None and is_arc_ev:
            active_arc = {
                "arc_id": str(meta.get("arc_id") or ev_key or tmpl_key),
                "title": str(ev.get("title") or arc_fallback_title),
                "description": str(ev.get("description") or ""),
                "status": status,
                "term": int(meta.get("term") or (acad_state or {}).get("current_term") or 1),
            }

    arc_outcomes = _parse_json_mapping((acad_state or {}).get("arc_outcomes_json"))
    rolled_arcs = _parse_json_list((acad_state or {}).get("rolled_arc_ids_json"))

    if active_arc is None:
        if isinstance(arc_outcomes.get("active_arc"), Mapping):
            active_arc = dict(arc_outcomes["active_arc"])
        elif rolled_arcs:
            latest_arc = rolled_arcs[-1]
            if isinstance(latest_arc, Mapping):
                active_arc = dict(latest_arc)
            elif str(latest_arc or "").strip():
                arc_id = str(latest_arc).strip()
                outcome_info = arc_outcomes.get(arc_id)
                if isinstance(outcome_info, Mapping):
                    active_arc = {"arc_id": arc_id, **dict(outcome_info)}
                else:
                    active_arc = {
                        "arc_id": arc_id,
                        "title": arc_id.replace("_", " ").title(),
                        "status": "active",
                        "term": int((acad_state or {}).get("current_term") or 1),
                    }

    raw_scars_from_outcomes = arc_outcomes.get("active_scars") or arc_outcomes.get("scars") or []
    if isinstance(raw_scars_from_outcomes, list):
        for raw_s in raw_scars_from_outcomes:
            if isinstance(raw_s, Mapping):
                s_key = str(raw_s.get("scar_key") or raw_s.get("id") or "").strip()
                if s_key and s_key.lower() not in seen_scars:
                    seen_scars.add(s_key.lower())
                    scars.append(
                        {
                            "scar_key": s_key,
                            "title": str(raw_s.get("title") or _resolve_localized_scar_title(s_key, language)),
                            "description": str(raw_s.get("description") or ""),
                            "status": str(raw_s.get("status") or "active"),
                        }
                    )
            elif str(raw_s or "").strip():
                s_key = str(raw_s).strip()
                if s_key.lower() not in seen_scars:
                    seen_scars.add(s_key.lower())
                    scars.append(
                        {
                            "scar_key": s_key,
                            "title": _resolve_localized_scar_title(s_key, language),
                            "description": "",
                            "status": "active",
                        }
                    )

    return active_arc, scars


@router.get("/api/adventure/academics/{session_id}")
async def get_session_academics(
    session_id: int,
    user_id: Optional[int] = None,
    request: Request = None,
) -> dict[str, Any]:
    """Returns read-only academic standing, timetable, term scores, semester arc, scars, and homeroom leaderboard."""
    _, eff_uid = await verify_session_participant(request, session_id, user_id=user_id)

    def _load_academics_payload() -> dict[str, Any]:
        with db.ReadUnitOfWork():
            sess = db.get_session_meta(session_id) or {}
            acad_state = db.get_academic_state(session_id)
            scenario_key = str(sess.get("scenario") or "")
            origin_mode = _resolve_origin_mode(sess)
            eligible = bool(
                sess
                and acad_state is not None
                and int(acad_state.get("is_active", 0) or 0) != 0
                and is_student_academic_session(scenario_key, origin_mode)
            )

            cal_state = _parse_json_mapping(
                sess.get("calendar_state")
                if sess.get("calendar_state") is not None
                else sess.get("calendar_state_json")
            )
            if not isinstance(cal_state.get("anchor"), Mapping):
                cal_state["anchor"] = dict(_AUTUMN_DEFAULT_ANCHOR)
            season_length = int(sess.get("season_length") or cal_state.get("season_length") or 21)
            current_day = max(
                1,
                int(sess.get("current_day") or (acad_state or {}).get("today_day") or 1),
            )
            raw_min = sess.get("current_minute")
            current_minute = int(480 if raw_min is None else raw_min) % 1440
            cal_date = resolve_calendar_date(current_day, season_length=season_length, calendar_state=cal_state)
            season = str(cal_date["season"])
            cal_year = int(cal_date["year"])
            year_num = int((acad_state or {}).get("school_year_number") or cal_year or 1)
            day_of_season = int(cal_date["day_of_season"])
            term = int((acad_state or {}).get("current_term") or get_term_for_season(season))
            sess_lang = str(sess.get("narration_language") or sess.get("language") or "en")

            eff_player_uid = int(eff_uid or sess.get("host_user_id") or 0)
            actor_key = f"player:{eff_player_uid}" if eff_player_uid > 0 else ""
            stu = db.get_academic_student(session_id, actor_key) if actor_key else None
            ranks = db.list_academic_ranks(session_id)

            try:
                macro_events = db.get_world_events(session_id, entity_type="macro_event") or []
            except sqlite3.OperationalError:
                macro_events = []
            active_arc, scars = _extract_scar_and_arc_projections(macro_events, acad_state, language=sess_lang)

            term_scores = _parse_json_mapping((stu or {}).get("term_scores_json"))
            raw_attendance_stats = _parse_json_mapping((stu or {}).get("attendance_stats_json"))
            attendance_stats = dict(raw_attendance_stats)
            att_extra = int(raw_attendance_stats.get("attend_extra") or 0)
            att_reg = int(raw_attendance_stats.get("attend_regular") or 0)
            att_day = int(raw_attendance_stats.get("attend_daydream") or 0)
            att_late = int(raw_attendance_stats.get("late") or 0)
            att_skip = int(raw_attendance_stats.get("skipped") or 0)
            att_skip_cd = int(raw_attendance_stats.get("skipped_crackdown") or 0)
            if "on_time" not in attendance_stats:
                attendance_stats["on_time"] = max(0, att_extra + att_reg + att_day - att_late)
            attendance_stats["skipped_total"] = att_skip + att_skip_cd
            past_years = _parse_json_list((acad_state or {}).get("past_years_json"))

            excused_cap = (
                (EXCUSED_PASSES_AHS_TERM if is_anomalous_high_school_scenario(scenario_key) else EXCUSED_PASSES_HS_TERM)
                if eligible
                else 0
            )
            excused_used = int((stu or {}).get("excused_passes_used_term") or 0)
            excused_left = max(0, excused_cap - excused_used)
            stu_day = int((stu or {}).get("today_day") or 1)
            same_or_newer_day = stu is not None and stu_day >= current_day
            studied_today = bool(same_or_newer_day and int((stu or {}).get("studied_today") or 0) != 0)
            extra_effort_today = bool(same_or_newer_day and int((stu or {}).get("extra_effort_today") or 0) != 0)
            s1_status = str((stu or {}).get("session1_status") or "pending").strip().lower() if same_or_newer_day else "pending"
            s2_status = str((stu or {}).get("session2_status") or "pending").strip().lower() if same_or_newer_day else "pending"

            hud = build_academics_hud(sess, eff_player_uid) if (eligible and eff_player_uid > 0) else None
            class_prompt = (
                build_school_class_prompt(sess, eff_player_uid, current_minute, in_combat=bool(sess.get("in_combat")))
                if (eligible and eff_player_uid > 0)
                else None
            )

            permanent_break = bool(int((acad_state or {}).get("permanent_school_break") or 0))
            anomaly_defeated = bool(int((acad_state or {}).get("anomaly_defeated") or 0))
            final_exam_completed = bool(int((stu or {}).get("final_exam_completed") or 0))
            is_exam = (
                is_term_exam_day(
                    cal_year,
                    season,
                    day_of_season,
                    season_length,
                    scenario_key=scenario_key,
                    permanent_school_break=permanent_break,
                )
                if eligible
                else False
            )
            is_reg = (
                is_regular_school_day(
                    cal_year,
                    season,
                    day_of_season,
                    season_length,
                    scenario_key=scenario_key,
                    permanent_school_break=permanent_break,
                )
                if eligible
                else False
            )
            days_until_exam = (
                get_days_until_exam(
                    cal_year,
                    season,
                    day_of_season,
                    season_length,
                    scenario_key=scenario_key,
                )
                if eligible
                else 0
            )
            timetable = (
                [{**resolve_class_slot(session_id, term, day_of_season, slot), "session_slot": slot} for slot in (1, 2)]
                if eligible
                else []
            )

            leaderboard: list[dict[str, Any]] = []
            for row in ranks:
                score_val = round(float(row.get("current_score") or 0.0), 2)
                leaderboard.append(
                    {
                        "actor_key": str(row.get("actor_key") or ""),
                        "display_name": str(row.get("display_name") or ""),
                        "role_label": str(row.get("role_label") or ""),
                        "club_name": str(row.get("club_name") or ""),
                        "is_player": bool(int(row.get("is_player") or 0)),
                        "baseline_aptitude": round(float(row.get("baseline_aptitude") or 72.0), 2),
                        "current_score": score_val,
                        "grade_letter": score_to_letter(score_val),
                        "prev_rank": int(row.get("prev_rank") or 0),
                        "current_rank": int(row.get("current_rank") or 0),
                        "status": str(row.get("status") or "active"),
                    }
                )

            return {
                "is_active": eligible,
                "school_year_number": year_num,
                "current_term": term,
                "term_scores": term_scores,
                "past_years": past_years,
                "today": {
                    "day": current_day,
                    "day_of_season": day_of_season,
                    "season": season,
                    "term": term,
                    "session1_status": s1_status or "pending",
                    "session2_status": s2_status or "pending",
                    "extra_effort_today": extra_effort_today,
                    "studied_today": studied_today,
                    "is_exam_day": is_exam,
                    "is_regular_school_day": is_reg,
                    "days_until_exam": days_until_exam,
                    "permanent_school_break": permanent_break,
                    "anomaly_defeated": anomaly_defeated,
                    "can_fast_forward_exam_week": bool(hud.get("can_fast_forward_exam_week")) if hud else False,
                    "excused_passes_left": excused_left,
                    "player_score": hud.get("player_score") if hud else 0.0,
                    "player_letter": hud.get("player_letter") if hud else "",
                    "player_rank": hud.get("player_rank") if hud else 0,
                    "total_students": len(leaderboard),
                    "timetable": timetable,
                    "school_class_prompt": class_prompt,
                },
                "attendance_stats": attendance_stats,
                "study": {
                    "studied_today": studied_today,
                    "study_points_term": round(float((stu or {}).get("study_points_term") or 0.0), 4),
                    "excused_passes_used_term": excused_used,
                    "excused_passes_left": excused_left,
                    "final_exam_completed": final_exam_completed,
                    "final_grade_score": (stu or {}).get("final_grade_score"),
                    "final_grade_letter": str((stu or {}).get("final_grade_letter") or ""),
                    "final_rank": (stu or {}).get("final_rank"),
                },
                "active_arc": active_arc,
                "scars": scars,
                "leaderboard": leaderboard,
            }

    return await adb(_load_academics_payload)


@router.post("/api/adventure/academics/{session_id}/fast-forward")
async def fast_forward_session_academics(
    session_id: int,
    payload: FastForwardAcademicsRequest,
    request: Request,
    user_id: Optional[int] = None,
) -> dict[str, Any]:
    """Fast-forwards academic calendar days to the next exam or Term 4 final exam week with 0G allowance/honor payout."""
    if user_id is not None and payload.user_id is not None and int(user_id) != int(payload.user_id):
        raise HTTPException(status_code=400, detail="user_id_mismatch")
    req_uid = user_id if user_id is not None else payload.user_id
    _, eff_uid = await verify_session_participant(request, session_id, user_id=req_uid)
    eff_player_uid = int(eff_uid or 0)
    if eff_player_uid <= 0:
        raise HTTPException(status_code=403, detail="unauthorized_participant")

    def _run_fast_forward() -> dict[str, Any]:
        result = fast_forward_academics(session_id, eff_player_uid, payload.target)
        if result.get("ok"):
            sess_fresh = db.get_session_meta(session_id) or {}
            result["academics_hud"] = build_academics_hud(sess_fresh, eff_player_uid)
        return result

    ff_res = await adb(_run_fast_forward)
    if not ff_res.get("ok"):
        raise HTTPException(
            status_code=400,
            detail=str(ff_res.get("reason") or "fast_forward_failed"),
        )
    return ff_res
