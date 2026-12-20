"""Normalized SQLite persistence for high school academics, attendance, ranks, and semester arcs.

Belongs here: CRUD and turn-scoped event ledger helpers for `session_academic_state`,
`session_academic_students`, `session_academic_ranks`, and `session_academic_events`
using `get_conn()` / `UnitOfWork()` (never raw `conn.commit()`).
Does not belong here: academic scoring formulas, timetable rules, or event replay (`mechanics/academics/`).
"""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import nullcontext
from typing import Any, Mapping, Sequence

from ..core import UnitOfWork, _conn_ctx, uow_cache_get, uow_cache_set

_UNSET: Any = object()


def _encode_json_field(
    value: Any,
    raw_json: str | None,
    default_json: str,
) -> tuple[bool, str]:
    """Encode an optional Python object or raw JSON string, tracking whether the caller supplied it."""
    if value is not None:
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return True, default_json
            try:
                json.loads(text)
                return True, value
            except (TypeError, ValueError, json.JSONDecodeError):
                return True, default_json
        return True, json.dumps(value, default=str)
    if raw_json is not None:
        text = str(raw_json).strip()
        if not text:
            return True, default_json
        try:
            json.loads(text)
            return True, str(raw_json)
        except (TypeError, ValueError, json.JSONDecodeError):
            return True, default_json
    return False, default_json


def get_academic_state(
    session_id: int,
    *,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any] | None:
    """Return the session-wide academic state row, or `None` if absent."""
    if not session_id:
        return None
    cache_key = ("academic_state", int(session_id))
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return cached
    with _conn_ctx(conn) as c:
        row = c.execute(
            "SELECT * FROM session_academic_state WHERE session_id = ? LIMIT 1",
            (int(session_id),),
        ).fetchone()
    res = dict(row) if row is not None else None
    uow_cache_set(cache_key, res, conn=conn, copy_value=True)
    return res


def upsert_academic_state(
    session_id: int,
    *,
    is_active: int | bool | None = None,
    school_year_number: int | None = None,
    current_term: int | None = None,
    today_day: int | None = None,
    permanent_school_break: int | bool | None = None,
    anomaly_defeated: int | bool | None = None,
    rolled_arc_ids: Sequence[Any] | str | None = None,
    rolled_arc_ids_json: str | None = None,
    arc_outcomes: Mapping[str, Any] | str | None = None,
    arc_outcomes_json: str | None = None,
    past_years: Sequence[Any] | str | None = None,
    past_years_json: str | None = None,
    updated_turn: int | None = None,
    updated_at: float | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Insert or update the session-wide academic state row, preserving omitted scalar and JSON columns."""
    sid = int(session_id)
    has_arcs, arcs_str = _encode_json_field(rolled_arc_ids, rolled_arc_ids_json, "[]")
    has_outcomes, outcomes_str = _encode_json_field(arc_outcomes, arc_outcomes_json, "{}")
    has_past, past_str = _encode_json_field(past_years, past_years_json, "[]")
    ts = float(updated_at) if updated_at is not None else time.time()

    with _conn_ctx(conn) as c:
        c.execute(
            """INSERT INTO session_academic_state (
                   session_id, is_active, school_year_number, current_term, today_day,
                   permanent_school_break, anomaly_defeated,
                   rolled_arc_ids_json, arc_outcomes_json, past_years_json,
                   updated_turn, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(session_id) DO UPDATE SET
                   is_active = CASE WHEN ? THEN excluded.is_active ELSE session_academic_state.is_active END,
                   school_year_number = CASE WHEN ? THEN excluded.school_year_number ELSE session_academic_state.school_year_number END,
                   current_term = CASE WHEN ? THEN excluded.current_term ELSE session_academic_state.current_term END,
                   today_day = CASE WHEN ? THEN excluded.today_day ELSE session_academic_state.today_day END,
                   permanent_school_break = CASE WHEN ? THEN excluded.permanent_school_break ELSE session_academic_state.permanent_school_break END,
                   anomaly_defeated = CASE WHEN ? THEN excluded.anomaly_defeated ELSE session_academic_state.anomaly_defeated END,
                   rolled_arc_ids_json = CASE WHEN ? THEN excluded.rolled_arc_ids_json ELSE session_academic_state.rolled_arc_ids_json END,
                   arc_outcomes_json = CASE WHEN ? THEN excluded.arc_outcomes_json ELSE session_academic_state.arc_outcomes_json END,
                   past_years_json = CASE WHEN ? THEN excluded.past_years_json ELSE session_academic_state.past_years_json END,
                   updated_turn = CASE WHEN ? THEN excluded.updated_turn ELSE session_academic_state.updated_turn END,
                   updated_at = excluded.updated_at""",
            (
                sid,
                int(bool(is_active)) if is_active is not None else 1,
                int(school_year_number) if school_year_number is not None else 1,
                int(current_term) if current_term is not None else 1,
                int(today_day) if today_day is not None else 1,
                int(bool(permanent_school_break)) if permanent_school_break is not None else 0,
                int(bool(anomaly_defeated)) if anomaly_defeated is not None else 0,
                arcs_str,
                outcomes_str,
                past_str,
                int(updated_turn) if updated_turn is not None else 0,
                ts,
                int(is_active is not None),
                int(school_year_number is not None),
                int(current_term is not None),
                int(today_day is not None),
                int(permanent_school_break is not None),
                int(anomaly_defeated is not None),
                int(has_arcs),
                int(has_outcomes),
                int(has_past),
                int(updated_turn is not None),
            ),
        )
        row = c.execute(
            "SELECT * FROM session_academic_state WHERE session_id = ? LIMIT 1",
            (sid,),
        ).fetchone()
    return dict(row) if row is not None else {}


def get_academic_student(
    session_id: int,
    actor_key: str,
    *,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any] | None:
    """Return a single player's academic state row for `(session_id, actor_key)`."""
    if not session_id or not actor_key:
        return None
    cache_key = ("academic_student", int(session_id), str(actor_key))
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return cached
    with _conn_ctx(conn) as c:
        row = c.execute(
            "SELECT * FROM session_academic_students WHERE session_id = ? AND actor_key = ? LIMIT 1",
            (int(session_id), str(actor_key)),
        ).fetchone()
    res = dict(row) if row is not None else None
    uow_cache_set(cache_key, res, conn=conn, copy_value=True)
    return res


def list_academic_students(
    session_id: int,
    *,
    conn: sqlite3.Connection | None = None,
) -> list[dict[str, Any]]:
    """Return all academic student rows for a session ordered by `actor_key`."""
    if not session_id:
        return []
    cache_key = ("academic_students", int(session_id))
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return cached
    with _conn_ctx(conn) as c:
        rows = c.execute(
            "SELECT * FROM session_academic_students WHERE session_id = ? ORDER BY actor_key ASC",
            (int(session_id),),
        ).fetchall()
    res = [dict(r) for r in rows]
    uow_cache_set(cache_key, res, conn=conn, copy_value=True)
    return res


def upsert_academic_student(
    session_id: int,
    actor_key: str,
    *,
    user_id: int | None = _UNSET,
    term_scores: Mapping[str, Any] | str | None = None,
    term_scores_json: str | None = None,
    attendance_stats: Mapping[str, Any] | str | None = None,
    attendance_stats_json: str | None = None,
    today_day: int | None = None,
    session1_status: str | None = None,
    session2_status: str | None = None,
    extra_effort_today: int | bool | None = None,
    studied_today: int | bool | None = None,
    excused_passes_used_term: int | None = None,
    study_points_term: float | None = None,
    final_exam_completed: int | bool | None = None,
    final_grade_score: Any = _UNSET,
    final_grade_letter: str | None = None,
    final_rank: Any = _UNSET,
    updated_turn: int | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Insert or update a student row for `(session_id, actor_key)`, preserving omitted fields on update."""
    sid = int(session_id)
    akey = str(actor_key)
    has_uid = user_id is not _UNSET
    uid_val = None if (not has_uid or user_id is None) else int(user_id)
    has_scores, scores_str = _encode_json_field(term_scores, term_scores_json, "{}")
    has_att, att_str = _encode_json_field(attendance_stats, attendance_stats_json, "{}")
    has_fgs = final_grade_score is not _UNSET
    fgs_val = None if (not has_fgs or final_grade_score is None) else float(final_grade_score)
    has_fr = final_rank is not _UNSET
    fr_val = None if (not has_fr or final_rank is None) else int(final_rank)

    with _conn_ctx(conn) as c:
        c.execute(
            """INSERT INTO session_academic_students (
                   session_id, actor_key, user_id, term_scores_json, attendance_stats_json,
                   today_day, session1_status, session2_status, extra_effort_today, studied_today,
                   excused_passes_used_term, study_points_term, final_exam_completed,
                   final_grade_score, final_grade_letter, final_rank, updated_turn
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(session_id, actor_key) DO UPDATE SET
                   user_id = CASE WHEN ? THEN excluded.user_id ELSE session_academic_students.user_id END,
                   term_scores_json = CASE WHEN ? THEN excluded.term_scores_json ELSE session_academic_students.term_scores_json END,
                   attendance_stats_json = CASE WHEN ? THEN excluded.attendance_stats_json ELSE session_academic_students.attendance_stats_json END,
                   today_day = CASE WHEN ? THEN excluded.today_day ELSE session_academic_students.today_day END,
                   session1_status = CASE WHEN ? THEN excluded.session1_status ELSE session_academic_students.session1_status END,
                   session2_status = CASE WHEN ? THEN excluded.session2_status ELSE session_academic_students.session2_status END,
                   extra_effort_today = CASE WHEN ? THEN excluded.extra_effort_today ELSE session_academic_students.extra_effort_today END,
                   studied_today = CASE WHEN ? THEN excluded.studied_today ELSE session_academic_students.studied_today END,
                   excused_passes_used_term = CASE WHEN ? THEN excluded.excused_passes_used_term ELSE session_academic_students.excused_passes_used_term END,
                   study_points_term = CASE WHEN ? THEN excluded.study_points_term ELSE session_academic_students.study_points_term END,
                   final_exam_completed = CASE WHEN ? THEN excluded.final_exam_completed ELSE session_academic_students.final_exam_completed END,
                   final_grade_score = CASE WHEN ? THEN excluded.final_grade_score ELSE session_academic_students.final_grade_score END,
                   final_grade_letter = CASE WHEN ? THEN excluded.final_grade_letter ELSE session_academic_students.final_grade_letter END,
                   final_rank = CASE WHEN ? THEN excluded.final_rank ELSE session_academic_students.final_rank END,
                   updated_turn = CASE WHEN ? THEN excluded.updated_turn ELSE session_academic_students.updated_turn END""",
            (
                sid,
                akey,
                uid_val,
                scores_str,
                att_str,
                int(today_day) if today_day is not None else 1,
                str(session1_status) if session1_status is not None else "pending",
                str(session2_status) if session2_status is not None else "pending",
                int(bool(extra_effort_today)) if extra_effort_today is not None else 0,
                int(bool(studied_today)) if studied_today is not None else 0,
                int(excused_passes_used_term) if excused_passes_used_term is not None else 0,
                float(study_points_term) if study_points_term is not None else 0.0,
                int(bool(final_exam_completed)) if final_exam_completed is not None else 0,
                fgs_val,
                str(final_grade_letter) if final_grade_letter is not None else "",
                fr_val,
                int(updated_turn) if updated_turn is not None else 0,
                int(has_uid),
                int(has_scores),
                int(has_att),
                int(today_day is not None),
                int(session1_status is not None),
                int(session2_status is not None),
                int(extra_effort_today is not None),
                int(studied_today is not None),
                int(excused_passes_used_term is not None),
                int(study_points_term is not None),
                int(final_exam_completed is not None),
                int(has_fgs),
                int(final_grade_letter is not None),
                int(has_fr),
                int(updated_turn is not None),
            ),
        )
        row = c.execute(
            "SELECT * FROM session_academic_students WHERE session_id = ? AND actor_key = ? LIMIT 1",
            (sid, akey),
        ).fetchone()
    return dict(row) if row is not None else {}


def list_academic_ranks(
    session_id: int,
    *,
    conn: sqlite3.Connection | None = None,
) -> list[dict[str, Any]]:
    """Return homeroom rank rows ordered by rank (ranked > 0 first, then score desc, actor_key asc)."""
    if not session_id:
        return []
    cache_key = ("academic_ranks", int(session_id))
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return cached
    with _conn_ctx(conn) as c:
        rows = c.execute(
            """SELECT * FROM session_academic_ranks
               WHERE session_id = ?
               ORDER BY CASE WHEN current_rank > 0 THEN 0 ELSE 1 END ASC,
                        current_rank ASC,
                        current_score DESC,
                        actor_key ASC""",
            (int(session_id),),
        ).fetchall()
    res = [dict(r) for r in rows]
    uow_cache_set(cache_key, res, conn=conn, copy_value=True)
    return res


def replace_academic_ranks(
    session_id: int,
    rows: Sequence[Mapping[str, Any]],
    *,
    conn: sqlite3.Connection | None = None,
) -> list[dict[str, Any]]:
    """Atomically replace all `session_academic_ranks` rows for a session."""
    if not session_id:
        return []
    sid = int(session_id)
    ctx = nullcontext(conn) if conn is not None else UnitOfWork()
    with ctx as c:
        c.execute("DELETE FROM session_academic_ranks WHERE session_id = ?", (sid,))
        if rows:
            params = [
                (
                    sid,
                    str(r["actor_key"]),
                    str(r.get("display_name") or ""),
                    str(r.get("role_label") or ""),
                    str(r.get("club_name") or ""),
                    int(bool(r.get("is_player", 0))),
                    72.0 if r.get("baseline_aptitude") is None else float(r["baseline_aptitude"]),
                    72.0 if r.get("current_score") is None else float(r["current_score"]),
                    int(r.get("prev_rank", 0) or 0),
                    int(r.get("current_rank", 0) or 0),
                    str(r.get("status") or "active"),
                    int(r.get("updated_turn", 0) or 0),
                )
                for r in rows
            ]
            c.executemany(
                """INSERT INTO session_academic_ranks (
                       session_id, actor_key, display_name, role_label, club_name,
                       is_player, baseline_aptitude, current_score,
                       prev_rank, current_rank, status, updated_turn
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                params,
            )
        return list_academic_ranks(sid, conn=c)


def append_academic_event(
    session_id: int,
    actor_key: str,
    term: int,
    day_number: int,
    session_slot: int,
    event_type: str,
    points_delta: float = 0.0,
    is_late: int | bool = 0,
    metadata: Mapping[str, Any] | str | None = None,
    *,
    turn_number: int = 0,
    created_at: float | None = None,
    conn: sqlite3.Connection | None = None,
) -> int:
    """Append an immutable turn-stamped event to `session_academic_events` and return its row ID."""
    meta_str = (
        metadata
        if isinstance(metadata, str)
        else json.dumps(dict(metadata) if isinstance(metadata, Mapping) else {}, default=str)
    )
    ts = float(created_at) if created_at is not None else time.time()
    with _conn_ctx(conn) as c:
        cur = c.execute(
            """INSERT INTO session_academic_events (
                   session_id, actor_key, term, day_number, session_slot,
                   event_type, points_delta, is_late, metadata_json, turn_number, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                int(session_id),
                str(actor_key),
                int(term),
                int(day_number),
                int(session_slot),
                str(event_type),
                float(points_delta),
                int(bool(is_late)),
                meta_str,
                int(turn_number),
                ts,
            ),
        )
    return int(cur.lastrowid or 0)


def list_academic_events(
    session_id: int,
    *,
    actor_key: str | None = None,
    up_to_turn: int | None = None,
    term: int | None = None,
    conn: sqlite3.Connection | None = None,
) -> list[dict[str, Any]]:
    """Return academic ledger events ordered deterministically by `(turn_number ASC, id ASC)`."""
    if not session_id:
        return []
    clauses = ["session_id = ?"]
    params: list[Any] = [int(session_id)]
    if actor_key is not None:
        clauses.append("actor_key = ?")
        params.append(str(actor_key))
    if up_to_turn is not None:
        clauses.append("turn_number <= ?")
        params.append(int(up_to_turn))
    if term is not None:
        clauses.append("term = ?")
        params.append(int(term))
    sql = (
        f"SELECT * FROM session_academic_events WHERE {' AND '.join(clauses)} "
        "ORDER BY turn_number ASC, id ASC"
    )
    with _conn_ctx(conn) as c:
        rows = c.execute(sql, tuple(params)).fetchall()
    return [dict(r) for r in rows]


def delete_academic_events_after_turn(
    session_id: int,
    target_turn: int,
    *,
    conn: sqlite3.Connection | None = None,
) -> int:
    """Delete academic events recorded strictly after `target_turn` and return deleted row count."""
    if not session_id:
        return 0
    with _conn_ctx(conn) as c:
        cur = c.execute(
            "DELETE FROM session_academic_events WHERE session_id = ? AND turn_number > ?",
            (int(session_id), int(target_turn)),
        )
    return int(cur.rowcount or 0)


def reset_academic_tables(
    session_id: int,
    *,
    conn: sqlite3.Connection | None = None,
) -> dict[str, int]:
    """Delete all academic rows for `session_id` in purge order inside the caller's or a new UnitOfWork."""
    sid = int(session_id)
    if not sid:
        return {
            "session_academic_events": 0,
            "session_academic_ranks": 0,
            "session_academic_students": 0,
            "session_academic_state": 0,
        }
    counts: dict[str, int] = {}
    ctx = nullcontext(conn) if conn is not None else UnitOfWork()
    with ctx as c:
        for table in (
            "session_academic_events",
            "session_academic_ranks",
            "session_academic_students",
            "session_academic_state",
        ):
            cur = c.execute(f"DELETE FROM {table} WHERE session_id = ?", (sid,))
            counts[table] = int(cur.rowcount or 0)
    return counts
