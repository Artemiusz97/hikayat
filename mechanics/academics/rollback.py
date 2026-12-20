"""Deterministic academic event-ledger replay for turn rollback and Turn-0 reset."""
from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import nullcontext
from typing import Any, Dict, List, Mapping, Optional

import db

log = logging.getLogger(__name__)

_STATUS_BY_EVENT_TYPE: Dict[str, str] = {
    "attend_extra": "attended_extra",
    "attend_regular": "attended_regular",
    "attend_daydream": "attended_daydream",
    "excused": "excused",
    "skipped": "skipped",
    "skipped_crackdown": "skipped",
}


def _parse_json_dict(raw: Any) -> Dict[str, Any]:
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


def _extract_player_uid(actor_key: str) -> Optional[int]:
    if actor_key.startswith("player:"):
        tail = actor_key.split(":", 1)[1].strip()
        if tail.isdigit():
            return int(tail)
    return None


def _default_student_state(user_id: Optional[int] = None) -> Dict[str, Any]:
    return {
        "user_id": user_id,
        "term_scores": {},
        "attendance_stats": {},
        "today_day": 1,
        "session1_status": "pending",
        "session2_status": "pending",
        "extra_effort_today": 0,
        "studied_today": 0,
        "excused_passes_used_term": 0,
        "study_points_term": 0.0,
        "final_exam_completed": 0,
        "final_grade_score": None,
        "final_grade_letter": "",
        "final_rank": None,
        "updated_turn": 0,
    }


def _apply_student_snapshot(stu: Dict[str, Any], snap: Mapping[str, Any]) -> None:
    if "user_id" in snap:
        uid = snap.get("user_id")
        stu["user_id"] = int(uid) if uid is not None else None
    if "term_scores" in snap and isinstance(snap["term_scores"], Mapping):
        stu["term_scores"] = dict(snap["term_scores"])
    elif "term_scores_json" in snap:
        stu["term_scores"] = _parse_json_dict(snap["term_scores_json"])
    if "attendance_stats" in snap and isinstance(snap["attendance_stats"], Mapping):
        stu["attendance_stats"] = dict(snap["attendance_stats"])
    elif "attendance_stats_json" in snap:
        stu["attendance_stats"] = _parse_json_dict(snap["attendance_stats_json"])

    for int_key in (
        "today_day",
        "extra_effort_today",
        "studied_today",
        "excused_passes_used_term",
        "final_exam_completed",
        "updated_turn",
    ):
        if int_key in snap and snap[int_key] is not None:
            stu[int_key] = int(bool(snap[int_key])) if int_key in ("extra_effort_today", "studied_today", "final_exam_completed") else int(snap[int_key])

    for str_key in ("session1_status", "session2_status", "final_grade_letter"):
        if str_key in snap and snap[str_key] is not None:
            stu[str_key] = str(snap[str_key])

    if "study_points_term" in snap and snap["study_points_term"] is not None:
        stu["study_points_term"] = float(snap["study_points_term"])

    if "final_grade_score" in snap:
        fgs = snap["final_grade_score"]
        stu["final_grade_score"] = float(fgs) if fgs is not None else None

    if "final_rank" in snap:
        fr = snap["final_rank"]
        stu["final_rank"] = int(fr) if fr is not None else None


def _apply_student_delta(
    stu: Dict[str, Any],
    *,
    term: int,
    day_number: int,
    session_slot: int,
    event_type: str,
    points_delta: float,
    is_late: int,
    meta: Mapping[str, Any],
) -> None:
    term_key = str(max(1, term))
    term_bucket = stu["term_scores"].setdefault(term_key, {})
    if not isinstance(term_bucket, dict):
        term_bucket = {}
        stu["term_scores"][term_key] = term_bucket

    if event_type in _STATUS_BY_EVENT_TYPE:
        status_val = _STATUS_BY_EVENT_TYPE[event_type]
        if session_slot == 1:
            stu["session1_status"] = status_val
        elif session_slot == 2:
            stu["session2_status"] = status_val
        if event_type == "attend_extra":
            stu["extra_effort_today"] = 1
        if event_type == "excused":
            stu["excused_passes_used_term"] = int(stu["excused_passes_used_term"]) + 1
        term_bucket["attendance_pts"] = round(
            float(term_bucket.get("attendance_pts") or 0.0) + float(points_delta),
            4,
        )
        stats = stu["attendance_stats"]
        stats[event_type] = int(stats.get(event_type) or 0) + 1
        if is_late:
            stats["late"] = int(stats.get("late") or 0) + 1
    elif event_type in ("study", "study_session"):
        stu["studied_today"] = 1
        stu["study_points_term"] = round(float(stu["study_points_term"]) + float(points_delta), 4)
        term_bucket["study_pts"] = round(
            float(term_bucket.get("study_pts") or 0.0) + float(points_delta),
            4,
        )
    elif event_type in ("final_exam", "exam"):
        if event_type == "final_exam" or int(term or 0) >= 4:
            stu["final_exam_completed"] = 1
        if meta.get("final_grade_score") is not None:
            stu["final_grade_score"] = float(meta["final_grade_score"])
        if meta.get("final_grade_letter") is not None:
            stu["final_grade_letter"] = str(meta["final_grade_letter"])
        if meta.get("final_rank") is not None:
            stu["final_rank"] = int(meta["final_rank"])
    elif event_type in ("term_rollover", "term_advance", "new_term"):
        stu["today_day"] = max(1, day_number)
        stu["session1_status"] = "pending"
        stu["session2_status"] = "pending"
        stu["extra_effort_today"] = 0
        stu["studied_today"] = 0
        stu["excused_passes_used_term"] = 0
        stu["study_points_term"] = 0.0
        stu["final_exam_completed"] = 0
        stu["final_grade_score"] = None
        stu["final_grade_letter"] = ""
        stu["final_rank"] = None
    elif event_type in ("year_rollover", "new_year"):
        stu["term_scores"] = {}
        stu["attendance_stats"] = {}
        stu["today_day"] = max(1, day_number)
        stu["session1_status"] = "pending"
        stu["session2_status"] = "pending"
        stu["extra_effort_today"] = 0
        stu["studied_today"] = 0
        stu["excused_passes_used_term"] = 0
        stu["study_points_term"] = 0.0
        stu["final_exam_completed"] = 0
        stu["final_grade_score"] = None
        stu["final_grade_letter"] = ""
        stu["final_rank"] = None
    elif event_type in ("new_day", "day_advance"):
        stu["today_day"] = max(1, day_number)
        stu["session1_status"] = "pending"
        stu["session2_status"] = "pending"
        stu["extra_effort_today"] = 0
        stu["studied_today"] = 0


def _apply_state_snapshot(state_buf: Dict[str, Any], snap: Mapping[str, Any]) -> None:
    for int_key in ("school_year_number", "current_term", "today_day", "updated_turn"):
        if int_key in snap and snap[int_key] is not None:
            state_buf[int_key] = int(snap[int_key])
    for bool_key in ("is_active", "permanent_school_break", "anomaly_defeated"):
        if bool_key in snap and snap[bool_key] is not None:
            state_buf[bool_key] = int(bool(snap[bool_key]))
    for json_key, raw_key in (
        ("rolled_arc_ids_json", "rolled_arc_ids"),
        ("arc_outcomes_json", "arc_outcomes"),
        ("past_years_json", "past_years"),
    ):
        if raw_key in snap and snap[raw_key] is not None:
            val = snap[raw_key]
            state_buf[json_key] = val if isinstance(val, str) else json.dumps(val, default=str)
        elif json_key in snap and snap[json_key] is not None:
            state_buf[json_key] = str(snap[json_key])


def rollback_academic_state_after_turn(
    session_id: int,
    target_turn: int,
    *,
    conn: sqlite3.Connection | None = None,
) -> Dict[str, Any]:
    """Rebuild academic state, student rows, and ranks from surviving `session_academic_events` (<= `target_turn`)."""
    sid = int(session_id or 0)
    if sid <= 0:
        return {
            "state_restored": False,
            "students_rebuilt": 0,
            "ranks_rebuilt": 0,
            "events_replayed": 0,
        }

    t_num = max(0, int(target_turn))
    ctx = nullcontext(conn) if conn is not None else db.UnitOfWork()
    with ctx as c:
        existing_state = db.get_academic_state(sid, conn=c)
        surviving_events = db.list_academic_events(sid, up_to_turn=t_num, conn=c)
        if existing_state is None and not surviving_events:
            return {
                "state_restored": False,
                "students_rebuilt": 0,
                "ranks_rebuilt": 0,
                "events_replayed": 0,
            }

        existing_students = db.list_academic_students(sid, conn=c)
        existing_ranks = db.list_academic_ranks(sid, conn=c)

        parsed_events: List[tuple[Dict[str, Any], Dict[str, Any]]] = [
            (ev, _parse_json_dict(ev.get("metadata_json")))
            for ev in surviving_events
        ]
        has_state_snap = any(isinstance(meta.get("state_snapshot"), Mapping) for _, meta in parsed_events)

        initial_state_updated_turn: Optional[int] = None
        if existing_state is not None:
            needs_state_reset = has_state_snap or int(existing_state.get("updated_turn") or 0) > t_num
            if needs_state_reset:
                state_buf: Dict[str, Any] = {
                    "is_active": int(existing_state.get("is_active", 1)),
                    "school_year_number": 1,
                    "current_term": 1,
                    "today_day": 1,
                    "permanent_school_break": 0,
                    "anomaly_defeated": 0,
                    "rolled_arc_ids_json": str(existing_state.get("rolled_arc_ids_json") or "[]"),
                    "arc_outcomes_json": "{}",
                    "past_years_json": "[]",
                    "updated_turn": 0,
                }
            else:
                initial_state_updated_turn = int(existing_state.get("updated_turn") or 0)
                state_buf = {
                    "is_active": int(existing_state.get("is_active", 1)),
                    "school_year_number": int(existing_state.get("school_year_number") or 1),
                    "current_term": int(existing_state.get("current_term") or 1),
                    "today_day": int(existing_state.get("today_day") or 1),
                    "permanent_school_break": int(existing_state.get("permanent_school_break") or 0),
                    "anomaly_defeated": int(existing_state.get("anomaly_defeated") or 0),
                    "rolled_arc_ids_json": str(existing_state.get("rolled_arc_ids_json") or "[]"),
                    "arc_outcomes_json": str(existing_state.get("arc_outcomes_json") or "{}"),
                    "past_years_json": str(existing_state.get("past_years_json") or "[]"),
                    "updated_turn": initial_state_updated_turn,
                }
        else:
            state_buf = {
                "is_active": 1,
                "school_year_number": 1,
                "current_term": 1,
                "today_day": 1,
                "permanent_school_break": 0,
                "anomaly_defeated": 0,
                "rolled_arc_ids_json": "[]",
                "arc_outcomes_json": "{}",
                "past_years_json": "[]",
                "updated_turn": 0,
            }

        students_map: Dict[str, Dict[str, Any]] = {}
        for s_row in existing_students:
            akey = str(s_row.get("actor_key") or "").strip()
            if not akey:
                continue
            uid_raw = s_row.get("user_id")
            students_map[akey] = _default_student_state(
                user_id=int(uid_raw) if uid_raw is not None else _extract_player_uid(akey)
            )

        last_ranks_snapshot: Optional[List[Mapping[str, Any]]] = None

        for ev, meta in parsed_events:
            ev_turn = int(ev.get("turn_number") or 0)
            ev_term = int(ev.get("term") or state_buf["current_term"] or 1)
            ev_day = int(ev.get("day_number") or state_buf["today_day"] or 1)
            ev_slot = int(ev.get("session_slot") or 0)
            ev_type = str(ev.get("event_type") or "").strip().lower()
            ev_delta = float(ev.get("points_delta") or 0.0)
            ev_late = int(bool(ev.get("is_late")))
            akey = str(ev.get("actor_key") or "").strip()

            state_snap = meta.get("state_snapshot")
            if isinstance(state_snap, Mapping):
                _apply_state_snapshot(state_buf, state_snap)
            elif initial_state_updated_turn is None or ev_turn > initial_state_updated_turn:
                if ev_type in ("year_rollover", "new_year"):
                    state_buf["school_year_number"] = int(
                        meta.get("school_year_number") or (int(state_buf["school_year_number"]) + 1)
                    )
                    state_buf["current_term"] = max(1, ev_term)
                    state_buf["today_day"] = max(1, ev_day)
                elif ev_type in ("term_rollover", "term_advance", "new_term"):
                    state_buf["current_term"] = max(1, ev_term)
                    state_buf["today_day"] = max(1, ev_day)
                elif ev_type in ("permanent_break", "permanent_school_break"):
                    state_buf["permanent_school_break"] = 1
                elif ev_type == "anomaly_defeated":
                    state_buf["anomaly_defeated"] = 1
                else:
                    if ev_term > 0:
                        state_buf["current_term"] = ev_term
                    if ev_day > 0:
                        state_buf["today_day"] = max(int(state_buf["today_day"] or 1), ev_day)
            state_buf["updated_turn"] = max(int(state_buf.get("updated_turn") or 0), ev_turn)

            if isinstance(meta.get("ranks_snapshot"), list):
                last_ranks_snapshot = [
                    dict(r) for r in meta["ranks_snapshot"] if isinstance(r, Mapping) and r.get("actor_key")
                ]

            stu_snap = meta.get("student_snapshot")
            if akey and (akey.startswith("player:") or akey in students_map or isinstance(stu_snap, Mapping)):
                stu = students_map.setdefault(
                    akey,
                    _default_student_state(user_id=_extract_player_uid(akey)),
                )
                if ev_day > int(stu["today_day"] or 1):
                    stu["today_day"] = ev_day
                    stu["session1_status"] = "pending"
                    stu["session2_status"] = "pending"
                    stu["extra_effort_today"] = 0
                    stu["studied_today"] = 0
                if isinstance(stu_snap, Mapping):
                    _apply_student_snapshot(stu, stu_snap)
                else:
                    _apply_student_delta(
                        stu,
                        term=ev_term,
                        day_number=ev_day,
                        session_slot=ev_slot,
                        event_type=ev_type,
                        points_delta=ev_delta,
                        is_late=ev_late,
                        meta=meta,
                    )
                stu["updated_turn"] = max(int(stu.get("updated_turn") or 0), ev_turn)

        db.upsert_academic_state(
            sid,
            is_active=state_buf["is_active"],
            school_year_number=state_buf["school_year_number"],
            current_term=state_buf["current_term"],
            today_day=state_buf["today_day"],
            permanent_school_break=state_buf["permanent_school_break"],
            anomaly_defeated=state_buf["anomaly_defeated"],
            rolled_arc_ids_json=state_buf["rolled_arc_ids_json"],
            arc_outcomes_json=state_buf["arc_outcomes_json"],
            past_years_json=state_buf["past_years_json"],
            updated_turn=state_buf["updated_turn"],
            conn=c,
        )

        # Prune non-host student rows created strictly after target_turn with zero surviving events or rank snapshot references
        surviving_event_keys = {
            str(ev.get("actor_key") or "").strip()
            for ev, _ in parsed_events
            if str(ev.get("actor_key") or "").strip()
        }
        ranks_snap_keys = {
            str(r.get("actor_key") or "").strip()
            for r in (last_ranks_snapshot or ())
            if str(r.get("actor_key") or "").strip()
        }
        sess_meta_rb = db.get_session_meta(sid) or {}
        host_uid_rb = sess_meta_rb.get("host_user_id")
        host_key_rb = f"player:{int(host_uid_rb)}" if host_uid_rb is not None else ""
        pruned_keys: set[str] = set()
        for s_row in existing_students:
            akey_p = str(s_row.get("actor_key") or "").strip()
            if not akey_p:
                continue
            if (
                int(s_row.get("updated_turn") or 0) > t_num
                and akey_p not in surviving_event_keys
                and akey_p not in ranks_snap_keys
                and akey_p != host_key_rb
            ):
                students_map.pop(akey_p, None)
                pruned_keys.add(akey_p)
        if pruned_keys:
            c.executemany(
                "DELETE FROM session_academic_students WHERE session_id = ? AND actor_key = ?",
                [(sid, pk) for pk in sorted(pruned_keys)],
            )

        for akey, stu in students_map.items():
            db.upsert_academic_student(
                sid,
                akey,
                user_id=stu["user_id"],
                term_scores=stu["term_scores"],
                attendance_stats=stu["attendance_stats"],
                today_day=stu["today_day"],
                session1_status=stu["session1_status"],
                session2_status=stu["session2_status"],
                extra_effort_today=stu["extra_effort_today"],
                studied_today=stu["studied_today"],
                excused_passes_used_term=stu["excused_passes_used_term"],
                study_points_term=stu["study_points_term"],
                final_exam_completed=stu["final_exam_completed"],
                final_grade_score=stu["final_grade_score"],
                final_grade_letter=stu["final_grade_letter"],
                final_rank=stu["final_rank"],
                updated_turn=stu["updated_turn"],
                conn=c,
            )

        ranks_rebuilt = 0
        if last_ranks_snapshot is not None:
            saved_ranks = db.replace_academic_ranks(sid, last_ranks_snapshot, conn=c)
            ranks_rebuilt = len(saved_ranks)
        elif existing_ranks:
            needs_rank_reset = t_num == 0 or any(int(r.get("updated_turn") or 0) > t_num for r in existing_ranks)
            if needs_rank_reset:
                if t_num > 0:
                    log.warning(
                        "Academic rollback for session %s to turn %s found rank mutations after target turn "
                        "without a surviving ranks_snapshot; resetting leaderboard uniformly from baseline and "
                        "surviving student event scores.",
                        sid,
                        t_num,
                    )
                rebuilt_ranks: List[Dict[str, Any]] = []
                for r in existing_ranks:
                    rk = dict(r)
                    rk["status"] = "active"
                    akey_r = str(rk.get("actor_key") or "")
                    baseline = float(rk.get("baseline_aptitude") or 72.0)
                    stu_replayed = students_map.get(akey_r)
                    # Reconstruct uniformly from baseline (and surviving replayed student scores when t_num > 0)
                    # so Turn-0 baselines and unlogged Turn-t_num mutations are never mixed.
                    if t_num > 0 and stu_replayed is not None and int(stu_replayed.get("updated_turn") or 0) > 0:
                        if stu_replayed.get("final_grade_score") is not None:
                            rk["current_score"] = float(stu_replayed["final_grade_score"])
                        else:
                            cur_term_key = str(max(1, int(state_buf.get("current_term") or 1)))
                            t_bucket = (stu_replayed.get("term_scores") or {}).get(cur_term_key) or {}
                            delta_sum = float(t_bucket.get("attendance_pts") or 0.0) + float(
                                t_bucket.get("study_pts") or 0.0
                            )
                            rk["current_score"] = round(max(0.0, min(100.0, baseline + delta_sum)), 4)
                        rk["prev_rank"] = 0
                        rk["updated_turn"] = int(stu_replayed.get("updated_turn") or 0)
                    else:
                        rk["current_score"] = baseline
                        rk["prev_rank"] = 0
                        rk["updated_turn"] = 0
                    rebuilt_ranks.append(rk)
                rebuilt_ranks.sort(
                    key=lambda item: (-float(item.get("current_score") or 0.0), str(item.get("actor_key") or ""))
                )
                for idx, item in enumerate(rebuilt_ranks, start=1):
                    item["current_rank"] = idx
                saved_ranks = db.replace_academic_ranks(sid, rebuilt_ranks, conn=c)
                ranks_rebuilt = len(saved_ranks)
            else:
                ranks_rebuilt = len(existing_ranks)

        return {
            "state_restored": True,
            "students_rebuilt": len(students_map),
            "ranks_rebuilt": ranks_rebuilt,
            "events_replayed": len(parsed_events),
        }


__all__ = [
    "rollback_academic_state_after_turn",
]
