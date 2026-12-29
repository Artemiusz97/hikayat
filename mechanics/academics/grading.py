"""Pure Layer-2 academic grading, 17-student homeroom leaderboard, honor perk, and 1/day study recovery."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import db
from mechanics.items.consumables.effects import resolve_drink_academic_modifiers
from mechanics.system.skill_check import get_status_check_bonus_pct, resolve_check
from mechanics.world.calendar.calendar_engine import resolve_calendar_date

from .calendar_terms import count_regular_days_in_term, is_regular_school_day
from .constants import ACADEMIC_XP, GRADE_SCALE, TERM_TO_SEASON, TOP_RANK_HONOR_GOLD

_SCAR_MORALE_SLUMP: str = "hs_scar_morale_slump"
_AUTUMN_DEFAULT_ANCHOR: Dict[str, int] = {
    "anchor_day": 1,
    "year": 1,
    "season_index": 2,
    "day_of_season": 1,
}

_STUDY_ELIGIBLE_ROOMS: Tuple[str, ...] = (
    "school library",
    "your bedroom",
    "homeroom",
)

# Archetype baseline aptitude bounds (all strictly within [56.0, 92.0])
_ROLE_APTITUDE_BANDS: Tuple[Tuple[Tuple[str, ...], Tuple[float, float]], ...] = (
    (("honor student", "tutor"), (86.0, 92.0)),
    (("class representative", "secretary", "student council"), (82.0, 90.0)),
    (("bookworm", "academics"), (82.0, 90.0)),
    (("volunteer", "columnist", "journalism"), (74.0, 84.0)),
    (("gamer", "tech", "drama"), (72.0, 82.0)),
    (("artist", "barista", "popular", "trendsetter"), (65.0, 77.0)),
    (("track", "sprinter", "athlete"), (62.0, 74.0)),
    (("musician", "daydream", "transfer"), (60.0, 71.0)),
    (("slacker", "clown", "delinquent", "rebel"), (56.0, 65.0)),
)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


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


def _deterministic_unit_float(seed_text: str) -> float:
    digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
    raw_int = int.from_bytes(digest[:8], "big")
    return raw_int / float(2**64 - 1)


def _archetype_aptitude(
    session_id: int,
    actor_key: str,
    role_label: str,
    club_name: str,
    clique_name: str,
) -> float:
    haystack = f"{role_label} {club_name} {clique_name}".lower()
    low, high = 66.0, 81.0
    for tokens, band in _ROLE_APTITUDE_BANDS:
        if any(tok in haystack for tok in tokens):
            low, high = band
            break
    jitter = _deterministic_unit_float(f"{session_id}:aptitude:{actor_key}:{role_label}")
    val = low + (high - low) * jitter
    return round(_clamp(val, 56.0, 92.0), 2)


def _classmate_day_score(
    session_id: int,
    actor_key: str,
    baseline_aptitude: float,
    term: int,
    day_number: int,
    status: str,
) -> float:
    if term <= 1 and day_number <= 1:
        return round(_clamp(baseline_aptitude, 50.0, 96.0), 2)
    unit = _deterministic_unit_float(f"{session_id}:drift:{actor_key}:{term}:{day_number}")
    drift = (unit * 5.0) - 2.5
    if str(status or "").strip().lower() == "suspended":
        drift -= 4.0
    return round(_clamp(baseline_aptitude + drift, 50.0, 96.0), 2)


def _is_study_location_eligible(location_name: str) -> bool:
    raw = str(location_name or "").strip().lower()
    if not raw:
        return False
    segments = [
        seg.strip()
        for chunk in raw.replace("->", "➔").replace("|", "➔").replace("/", "➔").split("➔")
        for seg in [chunk.strip()]
        if seg
    ]
    for target in _STUDY_ELIGIBLE_ROOMS:
        if target in raw or any(target in seg for seg in segments):
            return True
    return False


def _parse_character_effects(char: Optional[Mapping[str, Any]]) -> List[Any]:
    if not isinstance(char, Mapping):
        return []
    raw = char.get("status_effects")
    if isinstance(raw, list):
        return list(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            return [raw]
    return []


def _has_active_scar_event(session_id: int, scar_key: str) -> bool:
    if session_id <= 0 or not scar_key:
        return False
    target = str(scar_key).strip().lower()
    try:
        events = db.get_world_events(session_id, entity_type="macro_event") or []
    except sqlite3.OperationalError:
        return False
    for ev in events:
        if not isinstance(ev, Mapping):
            continue
        if str(ev.get("status") or "active").strip().lower() != "active":
            continue
        meta = _parse_json_dict(ev.get("metadata") if ev.get("metadata") is not None else ev.get("metadata_json"))
        mods = _parse_json_dict(ev.get("modifiers") if ev.get("modifiers") is not None else ev.get("modifiers_json"))
        haystack = " ".join(
            str(x or "").strip().lower()
            for x in (
                ev.get("event_key"),
                ev.get("template_key"),
                meta.get("scar_key"),
                meta.get("scar_type"),
                mods.get("scar_key"),
                mods.get("scar_type"),
            )
            if x
        )
        if target in haystack:
            return True
    return False


def _resolve_calendar_year(
    sess_meta: Optional[Mapping[str, Any]],
    year: int,
    term: int,
    today_day: int,
    season_length: int,
) -> int:
    cal_state = _parse_json_dict(
        (sess_meta or {}).get("calendar_state")
        if (sess_meta or {}).get("calendar_state") is not None
        else (sess_meta or {}).get("calendar_state_json")
    )
    if cal_state:
        eff_cal = dict(cal_state)
        if not isinstance(eff_cal.get("anchor"), Mapping):
            eff_cal["anchor"] = dict(_AUTUMN_DEFAULT_ANCHOR)
        return int(resolve_calendar_date(today_day, season_length=season_length, calendar_state=eff_cal)["year"])
    return int(year) + (1 if int(term) >= 3 else 0)


def _resolve_term_calendar_context(
    session_id: int,
    academic_state: Optional[Mapping[str, Any]],
) -> Tuple[int, int, int, int, str, str]:
    state = academic_state or {}
    year = max(1, int(state.get("school_year_number") or 1))
    term = max(1, min(4, int(state.get("current_term") or 1)))
    today_day = max(1, int(state.get("today_day") or 1))

    sess_meta = db.get_session_meta(session_id) if session_id > 0 else None
    scenario_key = str((sess_meta or {}).get("scenario") or "high_school_drama")
    season_length = int((sess_meta or {}).get("season_length") or 21)
    cal_state = _parse_json_dict(
        (sess_meta or {}).get("calendar_state")
        if (sess_meta or {}).get("calendar_state") is not None
        else (sess_meta or {}).get("calendar_state_json")
    )
    if cal_state:
        if cal_state.get("season_length"):
            season_length = int(cal_state["season_length"])
        if cal_state.get("year") and not state:
            year = max(1, int(cal_state["year"]))
        if cal_state.get("day_of_season") and not state:
            today_day = max(1, int(cal_state["day_of_season"]))

    season = TERM_TO_SEASON.get(term, "autumn")
    cal_year = _resolve_calendar_year(sess_meta, year, term, today_day, season_length)
    reg_days = max(1, count_regular_days_in_term(cal_year, season, season_length, scenario_key=scenario_key))
    return year, term, today_day, reg_days, season, scenario_key


def _resolve_season_length(session_id: int) -> int:
    sess_meta = db.get_session_meta(session_id) if session_id > 0 else None
    season_length = int((sess_meta or {}).get("season_length") or 21)
    cal_state = (sess_meta or {}).get("calendar_state") or {}
    if isinstance(cal_state, Mapping) and cal_state.get("season_length"):
        season_length = int(cal_state["season_length"])
    return max(14, season_length)


def score_to_letter(score: float) -> str:
    """Map numeric 0–100 academic score to S/A/B/C/D/F grade letter."""
    val = float(score if score is not None else 0.0)
    for threshold, letter in GRADE_SCALE:
        if val >= threshold:
            return letter
    return "F"


def compute_term_score(
    attendance_pts: float,
    study_pts: float,
    exam_score: float | None,
    regular_days_in_term: int,
) -> Dict[str, Any]:
    """Compute normalized term standing (55% class / 15% study / 30% exam; 55/15 pre-exam)."""
    reg_days = max(1, int(regular_days_in_term or 1))
    max_session_pts = round(float(reg_days) * 2.0 * 4.5, 4)
    max_study_pts = round(max(6.0, float(reg_days) * 1.5), 4)

    class_pct = round(_clamp((float(attendance_pts or 0.0) / max_session_pts) * 100.0, 0.0, 100.0), 4)
    study_pct = round(_clamp((float(study_pts or 0.0) / max_study_pts) * 100.0, 0.0, 100.0), 4)

    if exam_score is None:
        exam_pct: Optional[float] = None
        raw_final = (0.55 * class_pct + 0.15 * study_pct) / 0.70
    else:
        exam_pct = round(_clamp(float(exam_score), 0.0, 100.0), 4)
        raw_final = 0.55 * class_pct + 0.15 * study_pct + 0.30 * exam_pct

    final_term_score = round(_clamp(raw_final, 0.0, 100.0), 4)
    return {
        "class_pct": class_pct,
        "study_pct": study_pct,
        "exam_pct": exam_pct,
        "final_term_score": final_term_score,
        "grade_letter": score_to_letter(final_term_score),
        "max_session_pts": max_session_pts,
        "max_study_pts": max_study_pts,
    }


def compute_year_final_grade(term_scores: Mapping[Any, Mapping[str, Any]]) -> Dict[str, Any]:
    """Compute year final grade: 45% Terms 1–3 avg + 15% Term 4 Class/Study + 40% Term 4 Final Exam."""
    scores_map: Mapping[Any, Mapping[str, Any]] = term_scores if isinstance(term_scores, Mapping) else {}

    t13_vals: List[float] = []
    for term_idx in (1, 2, 3):
        bucket = scores_map.get(str(term_idx)) or scores_map.get(term_idx) or {}
        if not isinstance(bucket, Mapping):
            t13_vals.append(0.0)
            continue
        raw_val = bucket.get("final_term_score")
        if raw_val is None:
            raw_val = bucket.get("score")
        if raw_val is None and ("attendance_pts" in bucket or "study_pts" in bucket):
            reg = max(1, int(bucket.get("regular_days_in_term") or 10))
            ex = bucket.get("exam_score")
            if ex is None and bucket.get("exam_pct") is not None:
                ex = bucket.get("exam_pct")
            raw_val = compute_term_score(
                float(bucket.get("attendance_pts") or 0.0),
                float(bucket.get("study_pts") or 0.0),
                float(ex) if ex is not None else None,
                reg,
            )["final_term_score"]
        t13_vals.append(_clamp(float(raw_val or 0.0), 0.0, 100.0))

    terms_1_to_3_avg = sum(t13_vals) / 3.0

    t4 = scores_map.get("4") or scores_map.get(4) or {}
    if not isinstance(t4, Mapping):
        t4 = {}

    if t4.get("class_pct") is not None or t4.get("study_pct") is not None:
        c_pct = _clamp(float(t4.get("class_pct") or 0.0), 0.0, 100.0)
        s_pct = _clamp(float(t4.get("study_pct") or 0.0), 0.0, 100.0)
        t4_prep_pct = (0.55 * c_pct + 0.15 * s_pct) / 0.70
    elif t4.get("attendance_pts") is not None or t4.get("study_pts") is not None:
        reg4 = max(1, int(t4.get("regular_days_in_term") or 10))
        t4_prep_pct = float(
            compute_term_score(
                float(t4.get("attendance_pts") or 0.0),
                float(t4.get("study_pts") or 0.0),
                None,
                reg4,
            )["final_term_score"]
        )
    else:
        raw_t4_prep = t4.get("final_term_score") if t4.get("final_term_score") is not None else t4.get("score")
        t4_prep_pct = _clamp(float(raw_t4_prep or 0.0), 0.0, 100.0)

    raw_exam = t4.get("exam_pct") if t4.get("exam_pct") is not None else t4.get("exam_score")
    t4_exam_pct = _clamp(float(raw_exam or 0.0), 0.0, 100.0)

    final_grade_score = round(
        _clamp(0.45 * terms_1_to_3_avg + 0.15 * t4_prep_pct + 0.40 * t4_exam_pct, 0.0, 100.0),
        2,
    )
    return {
        "final_grade_score": final_grade_score,
        "grade_letter": score_to_letter(final_grade_score),
        "terms_1_to_3_avg": round(terms_1_to_3_avg, 4),
        "term4_prep_pct": round(t4_prep_pct, 4),
        "term4_exam_pct": round(t4_exam_pct, 4),
    }


def _compute_player_leaderboard_score(
    rank_row: Mapping[str, Any],
    student_row: Optional[Mapping[str, Any]],
    *,
    year: int,
    term: int,
    today_day: int,
    reg_days: int,
    season: str,
    season_length: int,
    scenario_key: str,
) -> float:
    baseline = float(rank_row.get("baseline_aptitude") or 72.0)
    if student_row is None:
        return round(baseline, 2)

    if int(student_row.get("final_exam_completed") or 0) and student_row.get("final_grade_score") is not None:
        return round(_clamp(float(student_row["final_grade_score"]), 0.0, 100.0), 2)

    term_scores = _parse_json_dict(student_row.get("term_scores_json"))
    bucket = term_scores.get(str(term))
    if not isinstance(bucket, Mapping):
        bucket = {}

    att_stats = _parse_json_dict(student_row.get("attendance_stats_json"))
    has_att_key = "attendance_pts" in bucket and bucket.get("attendance_pts") is not None
    has_study_key = "study_pts" in bucket and bucket.get("study_pts") is not None
    exam_raw = bucket.get("exam_score") if bucket.get("exam_score") is not None else bucket.get("exam_pct")

    if exam_raw is not None:
        res = compute_term_score(
            float(bucket.get("attendance_pts") or 0.0),
            float(bucket.get("study_pts") or 0.0),
            float(exam_raw),
            reg_days,
        )
        return round(float(res["final_term_score"]), 2)

    if not has_att_key and not has_study_key:
        if bucket.get("final_term_score") is not None:
            return round(_clamp(float(bucket["final_term_score"]), 0.0, 100.0), 2)
        if not att_stats and float(student_row.get("study_points_term") or 0.0) <= 0.0:
            return round(baseline, 2)

    att_pts = float(bucket.get("attendance_pts") or 0.0)
    stu_pts = float(bucket.get("study_pts") if has_study_key else (student_row.get("study_points_term") or 0.0))

    # Live standing normalizes against elapsed expected sessions so Day-1 attendance competes fairly with 56-92 peers
    prior_reg_days = sum(
        1
        for dos in range(1, min(max(1, today_day) - 1, season_length) + 1)
        if is_regular_school_day(year, season, dos, season_length, scenario_key=scenario_key)
    )
    today_is_reg = is_regular_school_day(year, season, today_day, season_length, scenario_key=scenario_key)
    resolved_today = 0
    if int(student_row.get("today_day") or 1) == today_day:
        for slot_col in ("session1_status", "session2_status"):
            st = str(student_row.get(slot_col) or "pending").strip().lower()
            if st not in ("pending", "waived", ""):
                resolved_today += 1

    if resolved_today > 0 or not today_is_reg:
        expected_sessions = prior_reg_days * 2 + resolved_today
    else:
        expected_sessions = prior_reg_days * 2

    if expected_sessions <= 0 and att_pts == 0.0 and stu_pts == 0.0 and not att_stats:
        return round(baseline, 2)

    pace_reg_days = max(1, prior_reg_days + (1 if (today_is_reg and resolved_today > 0) else 0))
    full_max_study_pts = max(6.0, float(reg_days) * 1.5)
    pace_max_study_pts = min(full_max_study_pts, max(3.0, float(pace_reg_days) * 1.5))

    if expected_sessions <= 0 and att_pts == 0.0:
        class_pct = _clamp(baseline, 0.0, 100.0)
    else:
        pace_max_session_pts = max(4.5, float(max(1, expected_sessions)) * 4.5)
        class_pct = _clamp((att_pts / pace_max_session_pts) * 100.0, 0.0, 100.0)

    study_pct = _clamp((stu_pts / pace_max_study_pts) * 100.0, 0.0, 100.0)
    live_score = _clamp((0.55 * class_pct + 0.15 * study_pct) / 0.70, 0.0, 100.0)
    return round(live_score, 2)


def seed_homeroom_ranks(
    session_id: int,
    party_entries: Sequence[Mapping[str, Any]],
    classmates: Sequence[Mapping[str, Any]],
    turn_number: int = 0,
) -> List[Dict[str, Any]]:
    """Seed the Day-1 homeroom leaderboard (16 classmates + party player(s)) with deterministic 56–92 aptitudes."""
    sid = int(session_id)
    rows: List[Dict[str, Any]] = []
    seen_keys: set[str] = set()

    for idx, entry in enumerate(party_entries or ()):
        if not isinstance(entry, Mapping):
            continue
        raw_uid = entry.get("user_id")
        uid = int(raw_uid) if raw_uid is not None else (idx + 1)
        actor_key = str(entry.get("actor_key") or f"player:{uid}").strip()
        if not actor_key or actor_key in seen_keys:
            continue
        seen_keys.add(actor_key)
        baseline = round(_clamp(float(entry.get("baseline_aptitude") or 72.0), 0.0, 100.0), 2)
        rows.append(
            {
                "actor_key": actor_key,
                "display_name": str(entry.get("name") or entry.get("display_name") or f"Student {uid}"),
                "role_label": str(entry.get("role_label") or entry.get("role") or entry.get("grade") or "Student"),
                "club_name": str(entry.get("club_name") or entry.get("club") or ""),
                "is_player": 1,
                "baseline_aptitude": baseline,
                "current_score": baseline,
                "prev_rank": 0,
                "current_rank": 0,
                "status": str(entry.get("status") or "active"),
                "updated_turn": int(turn_number),
            }
        )

    for idx, peer in enumerate(classmates or ()):
        if not isinstance(peer, Mapping):
            continue
        raw_cid = peer.get("contact_id") if peer.get("contact_id") is not None else peer.get("id")
        if peer.get("actor_key"):
            actor_key = str(peer["actor_key"]).strip()
        elif isinstance(raw_cid, int) and raw_cid > 0:
            actor_key = f"npc:{raw_cid}"
        elif isinstance(raw_cid, str) and raw_cid.strip().isdigit() and int(raw_cid.strip()) > 0:
            actor_key = f"npc:{int(raw_cid.strip())}"
        elif peer.get("npc_id"):
            actor_key = f"npc:{str(peer['npc_id']).strip()}"
        else:
            actor_key = f"npc:classmate_{idx + 1}"

        if actor_key in seen_keys:
            actor_key = f"{actor_key}_{idx + 1}"
        seen_keys.add(actor_key)

        role_label = str(peer.get("role_label") or peer.get("role") or "Classmate")
        club_name = str(peer.get("club_name") or peer.get("club") or "")
        clique_name = str(peer.get("clique") or "")
        baseline = _archetype_aptitude(sid, actor_key, role_label, club_name, clique_name)

        rows.append(
            {
                "actor_key": actor_key,
                "display_name": str(peer.get("name") or peer.get("display_name") or f"Classmate {idx + 1}"),
                "role_label": role_label,
                "club_name": club_name,
                "is_player": 0,
                "baseline_aptitude": baseline,
                "current_score": baseline,
                "prev_rank": 0,
                "current_rank": 0,
                "status": str(peer.get("status") or "active"),
                "updated_turn": int(turn_number),
            }
        )

    rows.sort(key=lambda r: (-float(r["current_score"]), str(r["actor_key"])))
    for rank_idx, row in enumerate(rows, start=1):
        row["current_rank"] = rank_idx

    return db.replace_academic_ranks(sid, rows)


def recompute_ranks_and_honor_rewards(
    session_id: int,
    turn_number: int,
    is_fast_forward: bool = False,
    *,
    grant_honor_gold: bool = True,
) -> Dict[str, Any]:
    """Recompute homeroom leaderboard ranks, grant +10G Top-3 daily honor stipend (0G in fast-forward), and emit Bottom-3 flag."""
    sid = int(session_id)
    if sid <= 0:
        return {
            "ranks": [],
            "honor_recipients": [],
            "bottom_three_players": [],
            "bottom_three_warning": False,
            "gold_granted": 0,
        }

    with db.UnitOfWork() as conn:
        state = db.get_academic_state(sid, conn=conn)
        ranks = db.list_academic_ranks(sid, conn=conn)
        if not ranks:
            return {
                "ranks": [],
                "honor_recipients": [],
                "bottom_three_players": [],
                "bottom_three_warning": False,
                "gold_granted": 0,
            }

        students = db.list_academic_students(sid, conn=conn)
        students_by_key = {str(s["actor_key"]): s for s in students if s.get("actor_key")}

        year, term, today_day, reg_days, season, scenario_key = _resolve_term_calendar_context(sid, state)
        season_length = _resolve_season_length(sid)
        sess_meta_rk = db.get_session_meta(sid) if sid > 0 else None
        cal_year_rk = _resolve_calendar_year(sess_meta_rk, year, term, today_day, season_length)
        morale_slump_active = _has_active_scar_event(sid, _SCAR_MORALE_SLUMP)

        updated_rows: List[Dict[str, Any]] = []
        for r in ranks:
            row = dict(r)
            akey = str(row.get("actor_key") or "")
            row["prev_rank"] = int(row.get("current_rank") or 0)
            row["updated_turn"] = int(turn_number)

            if int(row.get("is_player") or 0) == 1:
                row["current_score"] = _compute_player_leaderboard_score(
                    row,
                    students_by_key.get(akey),
                    year=cal_year_rk,
                    term=term,
                    today_day=today_day,
                    reg_days=reg_days,
                    season=season,
                    season_length=season_length,
                    scenario_key=scenario_key,
                )
            else:
                baseline = float(row.get("baseline_aptitude") or 72.0)
                npc_score = _classmate_day_score(
                    sid,
                    akey,
                    baseline,
                    term,
                    today_day,
                    str(row.get("status") or "active"),
                )
                if morale_slump_active:
                    npc_score = round(max(0.0, npc_score - 4.0), 2)
                row["current_score"] = npc_score
            updated_rows.append(row)

        updated_rows.sort(key=lambda item: (-float(item.get("current_score") or 0.0), str(item.get("actor_key") or "")))
        for rank_idx, item in enumerate(updated_rows, start=1):
            item["current_rank"] = rank_idx

        saved_ranks = db.replace_academic_ranks(sid, updated_rows, conn=conn)

        total_students = len(saved_ranks)
        bottom_cutoff = max(0, total_students - 3)
        honor_recipients: List[str] = []
        bottom_three_players: List[str] = []
        gold_granted = 0

        existing_term_events = db.list_academic_events(sid, term=term, conn=conn)

        for row in saved_ranks:
            if int(row.get("is_player") or 0) != 1:
                continue
            akey = str(row["actor_key"])
            rank_pos = int(row.get("current_rank") or 0)

            if total_students >= 3 and rank_pos > bottom_cutoff:
                bottom_three_players.append(akey)

            if rank_pos <= 3 and grant_honor_gold and not is_fast_forward:
                already_paid_today = any(
                    str(ev.get("actor_key") or "") == akey
                    and str(ev.get("event_type") or "") == "honor_stipend"
                    and int(ev.get("day_number") or 0) == today_day
                    and int(_parse_json_dict(ev.get("metadata_json")).get("school_year_number") or 1) == year
                    for ev in existing_term_events
                )
                if not already_paid_today:
                    uid = _extract_player_uid(akey)
                    if uid is not None:
                        _honor_payout = TOP_RANK_HONOR_GOLD
                        try:
                            from mechanics.attributes import evaluate_attribute_passives
                            from mechanics.combat.attributes import compute_effective_special_modifiers

                            _h_char = db.get_character(uid, session_id=sid) or {}
                            _h_eq_map = db.get_equipment(uid, char=_h_char, session_id=sid) or {} if _h_char else {}
                            _h_eq = [v for v in _h_eq_map.values() if isinstance(v, dict)]
                            _h_spec = compute_effective_special_modifiers(_h_char, _h_eq)
                            _h_eff = _h_spec.get("effective") or {}
                            _h_base = _h_char.get("_base_stats") if isinstance(_h_char.get("_base_stats"), Mapping) else (_h_spec.get("base") or {})
                            _h_pt_b = float(
                                evaluate_attribute_passives(_h_eff, _h_base, actor_role="player", is_non_combat=True)["non_combat_mods"].get(
                                    "part_time_payout_mult_bonus", 0.0
                                ) or 0.0
                            )
                            if _h_pt_b > 0.0:
                                _honor_payout = max(TOP_RANK_HONOR_GOLD, int(round(TOP_RANK_HONOR_GOLD * (1.0 + _h_pt_b))))
                        except (NameError, UnboundLocalError, ImportError):
                            raise
                        except Exception:
                            _honor_payout = TOP_RANK_HONOR_GOLD
                        updated_char = db.apply_hp_mp_delta(
                            uid,
                            gold_delta=_honor_payout,
                            session_id=sid,
                        )
                        if updated_char is not None:
                            gold_granted += _honor_payout
                            honor_recipients.append(akey)
                            db.append_academic_event(
                                sid,
                                akey,
                                term,
                                today_day,
                                0,
                                "honor_stipend",
                                points_delta=0.0,
                                is_late=0,
                                metadata={
                                    "gold_delta": _honor_payout,
                                    "school_year_number": year,
                                    "rank": rank_pos,
                                    "ranks_snapshot": saved_ranks,
                                },
                                turn_number=int(turn_number),
                                conn=conn,
                            )

        if grant_honor_gold and not honor_recipients and int(turn_number) > 0:
            db.append_academic_event(
                sid,
                "homeroom",
                term,
                today_day,
                0,
                "rank_recompute",
                points_delta=0.0,
                is_late=0,
                metadata={
                    "school_year_number": year,
                    "is_fast_forward": bool(is_fast_forward),
                    "ranks_snapshot": saved_ranks,
                },
                turn_number=int(turn_number),
                conn=conn,
            )

    return {
        "ranks": saved_ranks,
        "honor_recipients": honor_recipients,
        "bottom_three_players": bottom_three_players,
        "bottom_three_warning": bool(bottom_three_players),
        "gold_granted": gold_granted,
    }


def resolve_study(
    session_id: int,
    user_id: int,
    actor_key: str,
    character_stats: Mapping[str, Any],
    location_name: str,
    current_day: int,
    current_minute: int,
    turn_number: int,
) -> Dict[str, Any]:
    """Resolve 1/day 60-minute INT study recovery in School Library, Your Bedroom, or Homeroom (+2..+4 pts, +15 XP)."""
    sid = int(session_id)
    uid = int(user_id)
    akey = str(actor_key or f"player:{uid}").strip()
    day_num = max(1, int(current_day or 1))

    if not _is_study_location_eligible(location_name):
        return {
            "ok": False,
            "reason": "invalid_location",
            "location_name": location_name,
        }

    with db.UnitOfWork() as conn:
        state = db.get_academic_state(sid, conn=conn)
        if state is not None and int(state.get("is_active", 1) or 0) == 0:
            return {"ok": False, "reason": "academic_inactive"}
        if state is not None and int(state.get("permanent_school_break") or 0) == 1:
            return {"ok": False, "reason": "permanent_school_break"}

        stu = db.get_academic_student(sid, akey, conn=conn)
        if stu is not None:
            stu_day = int(stu.get("today_day") or 1)
            if stu_day >= day_num and int(stu.get("studied_today") or 0) != 0:
                return {"ok": False, "reason": "already_studied_today"}

        char_study = db.get_character(uid, session_id=sid)
        effects_study = _parse_character_effects(char_study)
        eq_list_study: List[Dict[str, Any]] = []
        if char_study is not None:
            try:
                eq_raw_study = db.get_equipment(uid, char=char_study, session_id=sid)
                if isinstance(eq_raw_study, Mapping):
                    eq_list_study = [dict(v) for v in eq_raw_study.values() if isinstance(v, Mapping)]
                elif isinstance(eq_raw_study, (list, tuple)):
                    eq_list_study = [dict(v) for v in eq_raw_study if isinstance(v, Mapping)]
            except sqlite3.OperationalError:
                eq_list_study = []

        from mechanics.attributes import evaluate_attribute_passives
        from mechanics.combat.attributes import compute_effective_special_modifiers

        eff_mods_study = compute_effective_special_modifiers(char_study or {}, eq_list_study)
        gear_deltas_study = eff_mods_study.get("gear_deltas") or {}
        status_deltas_study = eff_mods_study.get("status_deltas") or {}

        stats_map = character_stats if isinstance(character_stats, Mapping) else {}
        raw_str = stats_map.get("STR", stats_map.get("str_", stats_map.get("str", 5)))
        raw_per = stats_map.get("PER", stats_map.get("per_", stats_map.get("per", 5)))
        raw_end = stats_map.get("END", stats_map.get("end_", stats_map.get("end", 5)))
        raw_cha = stats_map.get("CHA", stats_map.get("cha", 5))
        raw_int = stats_map.get("INT", stats_map.get("int_", stats_map.get("int", 10)))
        raw_agi = stats_map.get("AGI", stats_map.get("agi", 5))
        raw_luk = stats_map.get("LUK", stats_map.get("luk", stats_map.get("luck", 5)))
        int_val = max(
            1,
            int(raw_int if raw_int is not None else 10)
            + int(gear_deltas_study.get("INT", 0) or 0)
            + int(status_deltas_study.get("INT", 0) or 0),
        )
        luk_val = max(
            1,
            int(raw_luk if raw_luk is not None else 5)
            + int(gear_deltas_study.get("LUK", 0) or 0)
            + int(status_deltas_study.get("LUK", 0) or 0),
        )
        eff_stats_study: Dict[str, int] = {
            "STR": max(1, int(raw_str if raw_str is not None else 5) + int(gear_deltas_study.get("STR", 0) or 0) + int(status_deltas_study.get("STR", 0) or 0)),
            "PER": max(1, int(raw_per if raw_per is not None else 5) + int(gear_deltas_study.get("PER", 0) or 0) + int(status_deltas_study.get("PER", 0) or 0)),
            "END": max(1, int(raw_end if raw_end is not None else 5) + int(gear_deltas_study.get("END", 0) or 0) + int(status_deltas_study.get("END", 0) or 0)),
            "CHA": max(1, int(raw_cha if raw_cha is not None else 5) + int(gear_deltas_study.get("CHA", 0) or 0) + int(status_deltas_study.get("CHA", 0) or 0)),
            "INT": int_val,
            "AGI": max(1, int(raw_agi if raw_agi is not None else 5) + int(gear_deltas_study.get("AGI", 0) or 0) + int(status_deltas_study.get("AGI", 0) or 0)),
            "LUK": luk_val,
        }
        base_stats_study: Dict[str, int] = {
            "STR": max(1, int(raw_str if raw_str is not None else 5)),
            "PER": max(1, int(raw_per if raw_per is not None else 5)),
            "END": max(1, int(raw_end if raw_end is not None else 5)),
            "CHA": max(1, int(raw_cha if raw_cha is not None else 5)),
            "INT": max(1, int(raw_int if raw_int is not None else 10)),
            "AGI": max(1, int(raw_agi if raw_agi is not None else 5)),
            "LUK": max(1, int(raw_luk if raw_luk is not None else 5)),
        }
        nc_mods_study = evaluate_attribute_passives(
            eff_stats_study,
            base_stats_study,
            actor_role="player",
            is_non_combat=True,
        )["non_combat_mods"]
        sf_pen_cap_study: Optional[int] = (
            int(nc_mods_study["study_fatigue_penalty_cap"])
            if int(nc_mods_study.get("study_fatigue_penalty_cap", -10)) > -10
            else None
        )
        academic_gain_mult_study = float(nc_mods_study.get("academic_gain_mult", 1.0))

        int_status_bonus = get_status_check_bonus_pct(
            effects_study,
            "INT",
            equipped_items=eq_list_study,
            end_study_fatigue_cap=sf_pen_cap_study,
        )
        drink_mods_study = resolve_drink_academic_modifiers(effects_study)
        study_dc = max(2, 5 + int(drink_mods_study.get("focus_dc_bonus") or 0))
        check_res = resolve_check(
            stat_value=int_val,
            requirement=study_dc,
            luck=luk_val,
            status_bonus_pct=int_status_bonus,
        )
        tier_low = str(check_res.tier or "").lower()
        if tier_low == "crit_success":
            study_pts_gained = 4.0
        elif tier_low == "success":
            study_pts_gained = 3.0
        else:
            study_pts_gained = 2.0
        if academic_gain_mult_study != 1.0:
            study_pts_gained = round(study_pts_gained * academic_gain_mult_study, 4)
        if nc_mods_study.get("study_efficiency_bonus"):
            study_pts_gained = round(study_pts_gained * 1.15, 4)

        year, term, _state_day, reg_days, _season, _scenario_key = _resolve_term_calendar_context(sid, state)
        term_key = str(term)

        term_scores = _parse_json_dict((stu or {}).get("term_scores_json"))
        term_bucket = dict(term_scores.get(term_key) or {}) if isinstance(term_scores.get(term_key), Mapping) else {}
        new_term_study = round(float(term_bucket.get("study_pts") or 0.0) + study_pts_gained, 4)
        att_pts = float(term_bucket.get("attendance_pts") or 0.0)
        exam_raw = term_bucket.get("exam_score")
        term_eval = compute_term_score(
            att_pts,
            new_term_study,
            float(exam_raw) if exam_raw is not None else None,
            reg_days,
        )
        term_bucket["attendance_pts"] = att_pts
        term_bucket["study_pts"] = new_term_study
        term_bucket["class_pct"] = term_eval["class_pct"]
        term_bucket["study_pct"] = term_eval["study_pct"]
        term_bucket["final_term_score"] = term_eval["final_term_score"]
        term_bucket["grade_letter"] = term_eval["grade_letter"]
        term_scores[term_key] = term_bucket

        total_study_term = round(float((stu or {}).get("study_points_term") or 0.0) + study_pts_gained, 4)
        upsert_kwargs: Dict[str, Any] = {
            "user_id": uid,
            "term_scores": term_scores,
            "today_day": day_num,
            "studied_today": 1,
            "study_points_term": total_study_term,
            "updated_turn": int(turn_number),
            "conn": conn,
        }
        if stu is None or int(stu.get("today_day") or 1) < day_num:
            upsert_kwargs["session1_status"] = "pending"
            upsert_kwargs["session2_status"] = "pending"
            upsert_kwargs["extra_effort_today"] = 0

        updated_stu = db.upsert_academic_student(sid, akey, **upsert_kwargs)

        xp_gained = int(ACADEMIC_XP.get("study", 15))
        levels_gained = db.add_xp(uid, xp_gained, session_id=sid) or []

        rank_res = recompute_ranks_and_honor_rewards(
            sid,
            turn_number=int(turn_number),
            is_fast_forward=False,
            grant_honor_gold=False,
        )

        minutes_spent = 60
        new_minute = int(current_minute or 0) + minutes_spent
        check_dict = {
            "tier": check_res.tier,
            "tier_label": check_res.tier_label,
            "succeeded": bool(check_res.succeeded),
            "chance": float(check_res.chance),
            "requirement": int(check_res.requirement),
        }
        db.append_academic_event(
            sid,
            akey,
            term,
            day_num,
            0,
            "study",
            points_delta=study_pts_gained,
            is_late=0,
            metadata={
                "location_name": str(location_name),
                "minutes_spent": minutes_spent,
                "new_minute": new_minute,
                "xp_gained": xp_gained,
                "school_year_number": year,
                "check_result": check_dict,
                "student_snapshot": updated_stu,
                "ranks_snapshot": rank_res["ranks"],
            },
            turn_number=int(turn_number),
            conn=conn,
        )

    return {
        "ok": True,
        "actor_key": akey,
        "study_pts_gained": study_pts_gained,
        "study_points_term": total_study_term,
        "xp_gained": xp_gained,
        "levels_gained": levels_gained,
        "minutes_spent": minutes_spent,
        "new_minute": new_minute,
        "location_name": str(location_name),
        "check_result": check_dict,
        "term_score": term_eval,
        "ranks": rank_res["ranks"],
    }


__all__ = [
    "score_to_letter",
    "compute_term_score",
    "compute_year_final_grade",
    "seed_homeroom_ranks",
    "recompute_ranks_and_honor_rewards",
    "resolve_study",
]
