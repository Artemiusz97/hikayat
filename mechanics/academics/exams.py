"""Pure Layer-2 2-paper term exams, missed exam rollover finalization, and academic fast-forward engine."""
from __future__ import annotations

import importlib
import importlib.util
import inspect
import json
import sqlite3
import sys
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

import db
from content.scenario_data import (
    is_anomalous_incursions_scenario,
    is_student_academic_session,
)
from mechanics.combat.status_effects import apply_classroom_effort_status
from mechanics.items.consumables.effects import resolve_drink_academic_modifiers
from mechanics.system.skill_check import get_status_check_bonus_pct, resolve_check
from mechanics.world.calendar.birthdays import resolve_player_birthdays_for_date
from mechanics.world.calendar.calendar_engine import resolve_calendar_date
from mechanics.world.calendar.festival_engine import (
    resolve_festivals_for_date,
    resolve_year_festivals,
)
from mechanics.world.events.anomalous.reputation import process_anomalous_daily_rollover

from .calendar_terms import (
    count_regular_days_in_term,
    get_term_for_season,
    is_term_exam_day,
)
from .constants import SESSION_WINDOWS, TERM_TO_SEASON
from .grading import (
    compute_term_score,
    compute_year_final_grade,
    recompute_ranks_and_honor_rewards,
    score_to_letter,
)

_VALID_EXAM_APPROACHES: frozenset[str] = frozenset({"exam_focus", "exam_steady", "exam_gamble"})
_VALID_FAST_FORWARD_TARGETS: frozenset[str] = frozenset({"next_exam", "final_exam_week"})
_SCAR_HARSH_PROCTORING: str = "hs_scar_harsh_proctoring"
_AUTUMN_DEFAULT_ANCHOR: Dict[str, Any] = {
    "anchor_day": 1,
    "year": 1,
    "season_index": 2,
    "day_of_season": 1,
}

# Optional Task 15 hook registry (`expire_and_scar_term_arc`).
_term_arc_rollover_hook: Optional[Callable[..., Any]] = None


def register_term_arc_rollover_hook(hook: Optional[Callable[..., Any]]) -> None:
    """Register or clear the optional semester-arc rollover hook called when a term ends."""
    global _term_arc_rollover_hook
    _term_arc_rollover_hook = hook


def _call_term_arc_rollover_hook(
    session_id: int,
    term: int,
    day_number: int,
    turn_number: int,
) -> Optional[Dict[str, Any]]:
    hook = _term_arc_rollover_hook
    if hook is None:
        mod = sys.modules.get("mechanics.academics.semester_arcs")
        if mod is None and importlib.util.find_spec("mechanics.academics.semester_arcs") is not None:
            mod = importlib.import_module("mechanics.academics.semester_arcs")
        if mod is not None:
            hook = getattr(mod, "expire_and_scar_term_arc", None)
    if not callable(hook):
        return None
    sig = inspect.signature(hook)
    candidate_kwargs: Dict[str, Any] = {
        "term": int(term),
        "day_number": int(day_number),
        "turn_number": int(turn_number),
    }
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
    filtered_kwargs = (
        candidate_kwargs
        if has_var_kw
        else {k: v for k, v in candidate_kwargs.items() if k in sig.parameters}
    )
    res = hook(int(session_id), **filtered_kwargs)
    return dict(res) if isinstance(res, Mapping) else {"result": res}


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


def _parse_json_list(raw: Any) -> List[Any]:
    if isinstance(raw, (list, tuple)):
        return list(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return []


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


def _resolve_origin_mode(session: Optional[Mapping[str, Any]]) -> str:
    if not isinstance(session, Mapping):
        return ""
    direct = session.get("origin_mode")
    if direct:
        return str(direct)
    extra = _parse_json_dict(session.get("extra") if session.get("extra") is not None else session.get("extra_json"))
    return str(extra.get("origin_mode") or "")


def _resolve_calendar_for_day(
    day_number: int,
    season_length: int,
    calendar_state: Mapping[str, Any],
) -> Dict[str, Any]:
    eff_cal = dict(calendar_state) if isinstance(calendar_state, Mapping) else {}
    if not isinstance(eff_cal.get("anchor"), Mapping):
        eff_cal["anchor"] = dict(_AUTUMN_DEFAULT_ANCHOR)
    return resolve_calendar_date(max(1, int(day_number or 1)), season_length=season_length, calendar_state=eff_cal)


def _resolve_exam_calendar_context(
    session_id: int,
    acad_state: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    sess = db.get_session_meta(session_id) or {}
    scenario_key = str(sess.get("scenario") or "high_school_drama")
    origin_mode = _resolve_origin_mode(sess)
    cal_state = _parse_json_dict(
        sess.get("calendar_state") if sess.get("calendar_state") is not None else sess.get("calendar_state_json")
    )
    season_length = int(sess.get("season_length") or cal_state.get("season_length") or 21)
    if cal_state.get("season_length"):
        season_length = int(cal_state["season_length"])
    current_day = max(
        1,
        int(sess.get("current_day") or (acad_state or {}).get("today_day") or 1),
    )
    cal_date = _resolve_calendar_for_day(current_day, season_length, cal_state)
    season = str(cal_date["season"])
    cal_year = int(cal_date["year"])
    day_of_season = int(cal_date["day_of_season"])
    school_year = int((acad_state or {}).get("school_year_number") or cal_year or 1)
    term = int((acad_state or {}).get("current_term") or get_term_for_season(season))
    reg_days = max(1, count_regular_days_in_term(cal_year, season, int(cal_date["season_length"]), scenario_key=scenario_key))
    return {
        "session": sess,
        "scenario_key": scenario_key,
        "origin_mode": origin_mode,
        "calendar_state": cal_state,
        "season_length": int(cal_date["season_length"]),
        "current_day": current_day,
        "cal_year": cal_year,
        "school_year": school_year,
        "season": season,
        "day_of_season": day_of_season,
        "term": max(1, min(4, term)),
        "regular_days_in_term": reg_days,
    }


def _has_active_scar(
    session_id: int,
    session: Optional[Mapping[str, Any]],
    scar_key: str,
) -> bool:
    target = str(scar_key or "").strip().lower()
    if not target:
        return False
    if isinstance(session, Mapping) and isinstance(session.get("active_scars"), (list, tuple, set)):
        for raw_s in session.get("active_scars") or ():
            if target in str(raw_s or "").strip().lower():
                return True

    events: Optional[Sequence[Any]] = None
    if isinstance(session, Mapping):
        if "macro_events" in session and isinstance(session.get("macro_events"), Sequence):
            events = session["macro_events"]
        elif "world_events" in session and isinstance(session.get("world_events"), Sequence):
            events = session["world_events"]

    if events is None and session_id > 0:
        try:
            events = db.get_world_events(session_id, entity_type="macro_event") or []
        except sqlite3.OperationalError:
            events = []

    for ev in events or ():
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


def _has_active_semester_arc(session_id: int, acad_state: Optional[Mapping[str, Any]]) -> bool:
    if session_id > 0:
        try:
            events = db.get_world_events(session_id, entity_type="macro_event") or []
        except sqlite3.OperationalError:
            events = []
        for ev in events:
            if not isinstance(ev, Mapping):
                continue
            if str(ev.get("status") or "active").strip().lower() != "active":
                continue
            meta = _parse_json_dict(ev.get("metadata") if ev.get("metadata") is not None else ev.get("metadata_json"))
            ek = str(ev.get("event_key") or "").strip().lower()
            tk = str(ev.get("template_key") or "").strip().lower()
            if meta.get("is_semester_arc") or meta.get("arc_id") or ek.startswith(("hs_arc_", "semester_arc_")) or tk.startswith(("hs_arc_", "semester_arc_")):
                return True
    outcomes = _parse_json_dict((acad_state or {}).get("arc_outcomes_json"))
    active_arc = outcomes.get("active_arc")
    if isinstance(active_arc, Mapping) and str(active_arc.get("status") or "active").strip().lower() == "active":
        return True
    rolled = _parse_json_list((acad_state or {}).get("rolled_arc_ids_json"))
    for entry in rolled:
        if isinstance(entry, Mapping) and str(entry.get("status") or "active").strip().lower() == "active":
            return True
        if isinstance(entry, str) and entry.strip():
            info = outcomes.get(entry.strip())
            if not isinstance(info, Mapping) or str(info.get("status") or "active").strip().lower() == "active":
                return True
    return False


def _get_stat_value(stats: Mapping[str, Any], key: str, default: int = 10) -> int:
    key_u = key.upper()
    aliases = {
        "STR": ("STR", "str_", "str"),
        "PER": ("PER", "per_", "per"),
        "END": ("END", "end_", "end"),
        "CHA": ("CHA", "cha"),
        "INT": ("INT", "int_", "int"),
        "AGI": ("AGI", "agi"),
        "LUK": ("LUK", "luk", "luck"),
        "WIS": ("WIS", "wis"),
    }.get(key_u, (key_u, key_u.lower()))
    for alias in aliases:
        if alias in stats and stats[alias] is not None:
            return int(stats[alias])
    return int(default)


def _compute_prep_ratio(term_bucket: Mapping[str, Any], reg_days: int, study_pts_fallback: float = 0.0) -> float:
    if term_bucket.get("class_pct") is not None or term_bucket.get("study_pct") is not None:
        c_pct = _clamp(float(term_bucket.get("class_pct") or 0.0), 0.0, 100.0)
        s_pct = _clamp(float(term_bucket.get("study_pct") or 0.0), 0.0, 100.0)
    else:
        att_pts = float(term_bucket.get("attendance_pts") or 0.0)
        stu_pts = float(term_bucket.get("study_pts") if "study_pts" in term_bucket else study_pts_fallback)
        eval_res = compute_term_score(att_pts, stu_pts, None, max(1, int(reg_days)))
        c_pct = float(eval_res["class_pct"])
        s_pct = float(eval_res["study_pct"])
    return _clamp((0.55 * c_pct + 0.15 * s_pct) / 70.0, 0.0, 1.0)


def _compute_prep_dc_shift(term: int, prep_ratio: float) -> int:
    ratio = _clamp(float(prep_ratio), 0.0, 1.0)
    if int(term) >= 4:
        return max(-5, min(3, int(round(3.0 - (ratio * 8.0)))))
    return max(-4, min(0, -int(round(ratio * 4.0))))


def _score_exam_paper(approach: str, tier: str, prep_ratio: float, status_bonus_pct: int) -> float:
    tier_low = str(tier or "fail").strip().lower()
    prep = _clamp(float(prep_ratio), 0.0, 1.0)
    bonus_pts = max(-6.0, min(6.0, float(status_bonus_pct) * 0.2))
    if approach == "exam_focus":
        base_map = {"crit_success": 96.0, "success": 83.0, "fail": 48.0, "crit_fail": 28.0}
        prep_gain = 4.0 if tier_low == "crit_success" else 10.0
    elif approach == "exam_gamble":
        base_map = {"crit_success": 97.0, "success": 72.0, "fail": 28.0, "crit_fail": 14.0}
        prep_gain = 3.0 if tier_low == "crit_success" else 14.0
    else:  # exam_steady
        base_map = {"crit_success": 88.0, "success": 72.0, "fail": 54.0, "crit_fail": 40.0}
        prep_gain = 6.0 if tier_low == "crit_success" else 10.0
    base = base_map.get(tier_low, 50.0)
    return round(_clamp(base + prep * prep_gain + bonus_pts, 0.0, 100.0), 2)


def _compute_exam_xp(term: int, tier: str) -> int:
    tier_low = str(tier or "fail").strip().lower()
    if tier_low == "crit_success":
        return 150
    if tier_low == "success":
        return 125 if int(term) >= 4 else 110
    if tier_low == "fail":
        return 85
    return 75


def _update_academic_main_quest(session_id: int, *, next_term: int, completed: bool) -> None:
    qid = f"acad_main_{int(session_id)}"
    existing = db.get_quest_by_id(int(session_id), qid)
    if existing is None:
        return
    if completed:
        db.update_quest_status(int(session_id), qid, "Completed")
        return
    import localization as _ex_loc

    sess_meta = db.get_session_meta(int(session_id)) or {}
    lang = str(sess_meta.get("narration_language") or sess_meta.get("language") or "en")
    season_label = TERM_TO_SEASON.get(next_term, "autumn").capitalize()
    label = f"Term {next_term} Final Exam" if next_term == 4 else f"Term {next_term} {season_label}"
    subs: List[Dict[str, Any]] = []
    for t_idx in (1, 2, 3, 4):
        s_lbl = "Term 4 Final Exam" if t_idx == 4 else f"Term {t_idx} {TERM_TO_SEASON[t_idx].capitalize()}"
        if t_idx < next_term:
            subs.append({"id": t_idx, "label": s_lbl, "status": "completed", "completed": True})
        elif t_idx == next_term:
            subs.append({"id": t_idx, "label": s_lbl, "status": "active", "completed": False})
        else:
            subs.append({"id": t_idx, "label": s_lbl, "status": "pending", "completed": False})
    db.upsert_quest(
        int(session_id),
        quest_id=qid,
        quest_type=str(existing.get("quest_type") or _ex_loc.get_academic_string("academic_main_badge", language=lang)),
        title=str(existing.get("title") or _ex_loc.get_academic_string("academic_year_title", language=lang)),
        objective=str(existing.get("objective") or "Complete all four school terms."),
        progress=label,
        status="Active",
        reward_xp=int(existing.get("reward_xp") or 250),
        reward_gold=int(existing.get("reward_gold") or 100),
        is_story_quest=int(existing.get("is_story_quest") or 0),
        clues_required=int(existing.get("clues_required") or 0),
        sub_objectives=subs,
    )


def _extract_player_uid(actor_key: str) -> Optional[int]:
    if actor_key.startswith("player:"):
        tail = actor_key.split(":", 1)[1].strip()
        if tail.isdigit():
            return int(tail)
    return None


def _finalize_term_bucket(
    term_bucket: Dict[str, Any],
    *,
    reg_days: int,
    paper1_score: float,
    paper2_score: float,
    study_pts_fallback: float,
) -> Dict[str, Any]:
    att_pts = float(term_bucket.get("attendance_pts") or 0.0)
    study_pts = float(term_bucket.get("study_pts") if "study_pts" in term_bucket else study_pts_fallback)
    exam_score = round((float(paper1_score) + float(paper2_score)) / 2.0, 2)
    term_eval = compute_term_score(att_pts, study_pts, exam_score, max(1, int(reg_days)))
    term_bucket["paper1_score"] = round(float(paper1_score), 2)
    term_bucket["paper2_score"] = round(float(paper2_score), 2)
    term_bucket["exam_score"] = exam_score
    term_bucket["exam_pct"] = term_eval["exam_pct"]
    term_bucket["class_pct"] = term_eval["class_pct"]
    term_bucket["study_pct"] = term_eval["study_pct"]
    term_bucket["attendance_pts"] = att_pts
    term_bucket["study_pts"] = study_pts
    term_bucket["final_term_score"] = term_eval["final_term_score"]
    term_bucket["grade_letter"] = term_eval["grade_letter"]
    term_bucket["finalized"] = True
    return term_eval


def resolve_term_exam(
    session_id: int,
    user_id: int,
    session_slot: int,
    approach: str,
    turn_number: int,
    character_stats: Mapping[str, Any] | None = None,
    status_effects: Sequence[Any] = (),
) -> Dict[str, Any]:
    """Resolve one paper (slot 1 or 2) of a uniform 2-paper term exam on Exam Day."""
    sid = int(session_id or 0)
    uid = int(user_id)
    slot = int(session_slot or 0)
    norm_approach = str(approach or "").strip().lower()
    if sid <= 0 or slot not in (1, 2):
        return {"ok": False, "kind": "exam", "reason": "invalid_session_slot", "exam_slot_resolved": False}
    if norm_approach not in _VALID_EXAM_APPROACHES:
        return {
            "ok": False,
            "kind": "exam",
            "reason": "invalid_approach",
            "approach": norm_approach,
            "exam_slot_resolved": False,
        }

    actor_key = f"player:{uid}"

    with db.UnitOfWork() as conn:
        acad_state = db.get_academic_state(sid, conn=conn)
        if acad_state is None or int(acad_state.get("is_active", 0) or 0) == 0:
            return {"ok": False, "kind": "exam", "reason": "academic_inactive", "exam_slot_resolved": False}
        if int(acad_state.get("permanent_school_break") or 0) == 1:
            return {"ok": False, "kind": "exam", "reason": "permanent_school_break", "exam_slot_resolved": False}

        ctx = _resolve_exam_calendar_context(sid, acad_state=acad_state)
        sess = ctx["session"]
        scenario_key = ctx["scenario_key"]
        origin_mode = ctx["origin_mode"]
        if not is_student_academic_session(scenario_key, origin_mode):
            return {"ok": False, "kind": "exam", "reason": "not_eligible", "exam_slot_resolved": False}

        if not is_term_exam_day(
            ctx["cal_year"],
            ctx["season"],
            ctx["day_of_season"],
            ctx["season_length"],
            scenario_key=scenario_key,
            permanent_school_break=False,
        ):
            return {"ok": False, "kind": "exam", "reason": "not_exam_day", "exam_slot_resolved": False}

        # Derive exam term from calendar season on Exam Day so co-op players finishing at different
        # times on the same Exam Day always write into the same term bucket.
        term = get_term_for_season(ctx["season"])
        school_year = ctx["school_year"]
        current_day = ctx["current_day"]
        reg_days = ctx["regular_days_in_term"]
        cur_min = int(sess.get("current_minute") if sess.get("current_minute") is not None else 480)
        min_of_day = cur_min % 1440
        consec_awake = int(sess.get("consecutive_days_awake") or 0)
        new_minute = max(min_of_day, int(SESSION_WINDOWS[slot][3]))

        stu = db.get_academic_student(sid, actor_key, conn=conn)
        if stu is not None and int(stu.get("final_exam_completed") or 0) == 1 and term == 4:
            return {"ok": False, "kind": "exam", "reason": "final_exam_already_completed", "exam_slot_resolved": False}

        term_scores = _parse_json_dict((stu or {}).get("term_scores_json"))
        term_key = str(term)
        term_bucket = dict(term_scores.get(term_key) or {}) if isinstance(term_scores.get(term_key), Mapping) else {}
        paper_key = f"paper{slot}_score"
        stu_day = int((stu or {}).get("today_day") or 1)
        slot_col = "session1_status" if slot == 1 else "session2_status"
        cur_slot_status = (
            "pending"
            if (stu is None or stu_day < current_day)
            else str(stu.get(slot_col) or "pending").strip().lower()
        )
        if term_bucket.get(paper_key) is not None or cur_slot_status not in ("pending", ""):
            return {
                "ok": False,
                "kind": "exam",
                "reason": "slot_already_resolved",
                "slot_status": cur_slot_status,
                "exam_slot_resolved": False,
            }

        char = db.get_character(uid, session_id=sid)
        existing_effects = _parse_character_effects(char)
        eff_status_list = list(status_effects) if status_effects else existing_effects
        eq_list: List[Dict[str, Any]] = []
        if char is not None:
            try:
                eq_raw = db.get_equipment(uid, char=char, session_id=sid)
                if isinstance(eq_raw, Mapping):
                    eq_list = [dict(v) for v in eq_raw.values() if isinstance(v, Mapping)]
                elif isinstance(eq_raw, (list, tuple)):
                    eq_list = [dict(v) for v in eq_raw if isinstance(v, Mapping)]
            except sqlite3.OperationalError:
                eq_list = []

        from mechanics.attributes import evaluate_attribute_passives
        from mechanics.combat.attributes import compute_effective_special_modifiers

        char_for_mods: Dict[str, Any] = dict(char) if isinstance(char, Mapping) else {}
        char_for_mods["status_effects"] = eff_status_list
        eff_mods = compute_effective_special_modifiers(char_for_mods, eq_list)
        gear_deltas = eff_mods.get("gear_deltas") or {}
        status_deltas = eff_mods.get("status_deltas") or {}

        stats_map: Mapping[str, Any] = character_stats if isinstance(character_stats, Mapping) else {}
        base_str = _get_stat_value(stats_map, "STR", 5)
        base_end = _get_stat_value(stats_map, "END", 5)
        base_agi = _get_stat_value(stats_map, "AGI", 5)
        base_int = _get_stat_value(stats_map, "INT", 10)
        base_per = _get_stat_value(stats_map, "PER", base_int)
        base_wis = _get_stat_value(stats_map, "WIS", base_per)
        base_cha = _get_stat_value(stats_map, "CHA", 8)
        base_luk = _get_stat_value(stats_map, "LUK", 5)

        str_val = max(1, base_str + int(gear_deltas.get("STR", 0) or 0) + int(status_deltas.get("STR", 0) or 0))
        end_val = max(1, base_end + int(gear_deltas.get("END", 0) or 0) + int(status_deltas.get("END", 0) or 0))
        agi_val = max(1, base_agi + int(gear_deltas.get("AGI", 0) or 0) + int(status_deltas.get("AGI", 0) or 0))
        int_val = max(
            1,
            base_int + int(gear_deltas.get("INT", 0) or 0) + int(status_deltas.get("INT", 0) or 0),
        )
        per_val = max(
            1,
            base_per + int(gear_deltas.get("PER", 0) or 0) + int(status_deltas.get("PER", 0) or 0),
        )
        wis_val = (
            per_val
            if ("WIS" not in stats_map and "wis" not in stats_map)
            else max(1, base_wis)
        )
        cha_val = max(
            1,
            base_cha + int(gear_deltas.get("CHA", 0) or 0) + int(status_deltas.get("CHA", 0) or 0),
        )
        luk_val = max(
            1,
            base_luk + int(gear_deltas.get("LUK", 0) or 0) + int(status_deltas.get("LUK", 0) or 0),
        )

        eff_stats_exam: Dict[str, int] = {
            "STR": str_val,
            "PER": per_val,
            "END": end_val,
            "CHA": cha_val,
            "INT": int_val,
            "AGI": agi_val,
            "LUK": luk_val,
        }
        base_stats_exam: Dict[str, int] = {
            "STR": base_str,
            "PER": base_per,
            "END": base_end,
            "CHA": base_cha,
            "INT": base_int,
            "AGI": base_agi,
            "LUK": base_luk,
        }
        nc_mods_exam = evaluate_attribute_passives(
            eff_stats_exam,
            base_stats_exam,
            actor_role="player",
            is_non_combat=True,
        )["non_combat_mods"]
        sf_pen_cap_exam: Optional[int] = (
            int(nc_mods_exam["study_fatigue_penalty_cap"])
            if int(nc_mods_exam.get("study_fatigue_penalty_cap", -10)) > -10
            else None
        )
        sf_dur_mult_exam = float(nc_mods_exam.get("study_fatigue_duration_mult", 1.0))
        academic_gain_mult_exam = float(nc_mods_exam.get("academic_gain_mult", 1.0))

        if norm_approach == "exam_focus":
            primary_stat = int_val
            status_bonus = get_status_check_bonus_pct(
                eff_status_list,
                "INT",
                equipped_items=eq_list,
                end_study_fatigue_cap=sf_pen_cap_exam,
            )
        elif norm_approach == "exam_steady":
            primary_stat = int(round((int_val + wis_val) / 2.0))
            status_bonus = get_status_check_bonus_pct(
                eff_status_list,
                "INT",
                equipped_items=eq_list,
                end_study_fatigue_cap=sf_pen_cap_exam,
            )
        else:  # exam_gamble
            primary_stat = int(round((luk_val + cha_val) / 2.0))
            status_bonus = int(
                round(
                    (
                        get_status_check_bonus_pct(
                            eff_status_list,
                            "LUK",
                            equipped_items=eq_list,
                            end_study_fatigue_cap=sf_pen_cap_exam,
                        )
                        + get_status_check_bonus_pct(
                            eff_status_list,
                            "CHA",
                            equipped_items=eq_list,
                            end_study_fatigue_cap=sf_pen_cap_exam,
                        )
                    )
                    / 2.0
                )
            )

        drink_mods = resolve_drink_academic_modifiers(eff_status_list)
        focus_dc_bonus = (
            int(drink_mods.get("focus_dc_bonus") or 0)
            if norm_approach in ("exam_focus", "exam_steady")
            else 0
        )

        prep_ratio = _compute_prep_ratio(term_bucket, reg_days, float((stu or {}).get("study_points_term") or 0.0))
        base_dc = 7 if term >= 4 else 5
        prep_dc_shift = _compute_prep_dc_shift(term, prep_ratio)
        scar_dc_penalty = 2 if _has_active_scar(sid, sess, _SCAR_HARSH_PROCTORING) else 0
        eff_dc = max(2, base_dc + prep_dc_shift + scar_dc_penalty + focus_dc_bonus)

        check_res = resolve_check(
            stat_value=primary_stat,
            requirement=eff_dc,
            luck=luk_val,
            status_bonus_pct=status_bonus,
        )
        paper_score = _score_exam_paper(norm_approach, check_res.tier, prep_ratio, status_bonus)
        if academic_gain_mult_exam != 1.0:
            paper_score = round(_clamp(paper_score * academic_gain_mult_exam, 0.0, 100.0), 2)
        if nc_mods_exam.get("exam_mastery"):
            paper_score = round(_clamp(max(80.0, paper_score * 1.10), 0.0, 100.0), 2)
        xp_gained = _compute_exam_xp(term, check_res.tier)

        # Advance session clock BEFORE stamping Study Fatigue so expiry timestamp matches post-exam minute.
        db.update_session_time(sid, current_day, new_minute, consec_awake)

        status_applied: Optional[Dict[str, Any]] = None
        now_abs_minute = ((max(1, int(current_day)) - 1) * 1440) + (int(new_minute) % 1440)
        if norm_approach == "exam_focus" and char is not None and char.get("id"):
            from .attendance import consume_study_fatigue_shield

            shield_res = consume_study_fatigue_shield(existing_effects)
            if shield_res["absorbed"]:
                db.set_status_effects(
                    uid,
                    shield_res["status_effects"],
                    session_id=sid,
                    character_id=int(char["id"]),
                )
                status_applied = {
                    "absorbed_by": shield_res.get("drink_name") or "Drink",
                    "shield_consumed": True,
                }
            else:
                status_res = apply_classroom_effort_status(
                    existing_effects,
                    "extra",
                    now_minute=now_abs_minute,
                    duration_mult=sf_dur_mult_exam,
                    burnout_immune=bool(nc_mods_exam.get("study_fatigue_burnout_immune")),
                )
                applied_tag = status_res.get("applied_tag")
                db.set_status_effects(
                    uid,
                    status_res["status_effects"],
                    session_id=sid,
                    character_id=int(char["id"]),
                )
                if applied_tag:
                    applied_inst = next(
                        (
                            item
                            for item in reversed(status_res["status_effects"])
                            if isinstance(item, Mapping)
                            and str(item.get("name") or "").strip().lower() == str(applied_tag).strip().lower()
                        ),
                        {},
                    )
                    inst_meta = _parse_json_dict(applied_inst.get("metadata"))
                    status_applied = {
                        "name": applied_tag,
                        "applied_at_minute": inst_meta.get("applied_at_minute", now_abs_minute),
                        "expires_at_minute": inst_meta.get("expires_at_minute"),
                    }

        levels_gained: List[Any] = []
        if char is not None:
            levels_gained = db.add_xp(uid, xp_gained, session_id=sid) or []

        term_bucket[paper_key] = paper_score
        term_bucket[f"paper{slot}_approach"] = norm_approach
        term_bucket[f"paper{slot}_tier"] = str(check_res.tier)

        s1_status = "pending" if (stu is None or stu_day < current_day) else str(stu.get("session1_status") or "pending")
        s2_status = "pending" if (stu is None or stu_day < current_day) else str(stu.get("session2_status") or "pending")
        if slot == 1:
            s1_status = "exam_taken"
        else:
            s2_status = "exam_taken"
            if term_bucket.get("paper1_score") is None:
                term_bucket["paper1_score"] = 0.0
                term_bucket["paper1_missed"] = True
                s1_status = "skipped"

        p1_val = term_bucket.get("paper1_score")
        p2_val = term_bucket.get("paper2_score")
        finalized = p1_val is not None and p2_val is not None

        term_eval: Optional[Dict[str, Any]] = None
        year_grade: Optional[Dict[str, Any]] = None
        new_term = term
        trigger_epilogue = False
        arc_rollover: Optional[Dict[str, Any]] = None
        final_grade_score: Optional[float] = None
        final_grade_letter = str((stu or {}).get("final_grade_letter") or "")
        final_rank: Optional[int] = (stu or {}).get("final_rank")
        final_exam_completed = int((stu or {}).get("final_exam_completed") or 0)
        excused_used = int((stu or {}).get("excused_passes_used_term") or 0)
        study_pts_term = float((stu or {}).get("study_points_term") or 0.0)

        if finalized:
            term_eval = _finalize_term_bucket(
                term_bucket,
                reg_days=reg_days,
                paper1_score=float(p1_val),
                paper2_score=float(p2_val),
                study_pts_fallback=study_pts_term,
            )
        term_scores[term_key] = term_bucket

        if finalized and term >= 4:
            year_grade = compute_year_final_grade(term_scores)
            final_grade_score = float(year_grade["final_grade_score"])
            final_grade_letter = str(year_grade["grade_letter"])
            final_exam_completed = 1
        elif finalized and term < 4:
            new_term = term + 1
            excused_used = 0
            study_pts_term = 0.0

        updated_stu = db.upsert_academic_student(
            sid,
            actor_key,
            user_id=uid,
            term_scores=term_scores,
            today_day=current_day,
            session1_status=s1_status,
            session2_status=s2_status,
            extra_effort_today=0 if (stu is None or stu_day < current_day) else int(stu.get("extra_effort_today") or 0),
            studied_today=0 if (stu is None or stu_day < current_day) else int(stu.get("studied_today") or 0),
            excused_passes_used_term=excused_used,
            study_points_term=study_pts_term,
            final_exam_completed=final_exam_completed,
            final_grade_score=final_grade_score if finalized and term >= 4 else (stu or {}).get("final_grade_score"),
            final_grade_letter=final_grade_letter,
            final_rank=final_rank,
            updated_turn=int(turn_number),
            conn=conn,
        )

        all_students_finalized = False
        if finalized:
            all_students = db.list_academic_students(sid, conn=conn)
            if term >= 4:
                all_students_finalized = bool(all_students) and all(
                    int(s.get("final_exam_completed") or 0) == 1 for s in all_students
                )
            else:
                all_students_finalized = bool(all_students) and all(
                    bool(
                        _parse_json_dict(
                            _parse_json_dict(s.get("term_scores_json")).get(term_key)
                        ).get("finalized")
                    )
                    for s in all_students
                )

        cur_state_term = int(acad_state.get("current_term") or 1)
        target_state_term = (term + 1) if (finalized and term < 4 and all_students_finalized) else term
        state_current_term = max(cur_state_term, target_state_term)
        updated_state = db.upsert_academic_state(
            sid,
            school_year_number=school_year,
            current_term=state_current_term,
            today_day=max(int(acad_state.get("today_day") or 1), current_day),
            updated_turn=int(turn_number),
            conn=conn,
        )

        rank_res = recompute_ranks_and_honor_rewards(
            sid,
            turn_number=int(turn_number),
            is_fast_forward=False,
            grant_honor_gold=False,
        )
        ranks_out = rank_res["ranks"]

        if finalized and term >= 4:
            player_rank_row = next((r for r in ranks_out if str(r.get("actor_key") or "") == actor_key), None)
            if player_rank_row:
                final_rank = int(player_rank_row.get("current_rank") or 0) or None
            updated_stu = db.upsert_academic_student(
                sid,
                actor_key,
                final_rank=final_rank,
                updated_turn=int(turn_number),
                conn=conn,
            )
            if all_students_finalized:
                trigger_epilogue = True
                _update_academic_main_quest(sid, next_term=4, completed=True)
                arc_rollover = _call_term_arc_rollover_hook(sid, term=4, day_number=current_day, turn_number=int(turn_number))
        elif finalized and all_students_finalized:
            _update_academic_main_quest(sid, next_term=state_current_term, completed=False)
            arc_rollover = _call_term_arc_rollover_hook(sid, term=term, day_number=current_day, turn_number=int(turn_number))

        if arc_rollover is not None:
            updated_state = db.get_academic_state(sid, conn=conn) or updated_state
            ranks_out = db.list_academic_ranks(sid, conn=conn) or ranks_out

        check_dict: Dict[str, Any] = {
            "chance": int(check_res.chance),
            "roll": float(check_res.roll),
            "tier": str(check_res.tier),
            "tier_label": str(check_res.tier_label),
            "succeeded": bool(check_res.succeeded),
            "requirement": int(check_res.requirement),
        }
        ev_type = "final_exam" if (finalized and term >= 4) else "exam"
        db.append_academic_event(
            sid,
            actor_key,
            term,
            current_day,
            slot,
            ev_type,
            points_delta=0.0,
            is_late=0,
            metadata={
                "approach": norm_approach,
                "paper_number": slot,
                "paper_score": paper_score,
                "paper1_score": float(p1_val) if p1_val is not None else None,
                "paper2_score": float(p2_val) if p2_val is not None else None,
                "exam_score": term_eval["exam_pct"] if term_eval else None,
                "base_dc": base_dc,
                "prep_dc_shift": prep_dc_shift,
                "scar_dc_penalty": scar_dc_penalty,
                "focus_dc_bonus": focus_dc_bonus,
                "effective_dc": eff_dc,
                "status_bonus_pct": status_bonus,
                "xp_gained": xp_gained,
                "finalized": finalized,
                "new_term": state_current_term,
                "final_grade_score": final_grade_score,
                "final_grade_letter": final_grade_letter,
                "final_rank": final_rank,
                "trigger_epilogue": trigger_epilogue,
                "school_year_number": school_year,
                "check_result": check_dict,
                "student_snapshot": updated_stu,
                "state_snapshot": updated_state,
                "ranks_snapshot": ranks_out,
            },
            turn_number=int(turn_number),
            conn=conn,
        )

    import localization as _ex_ret_loc

    lang_ret = str(sess.get("narration_language") or sess.get("language") or "en")
    return {
        "ok": True,
        "kind": "exam",
        "exam_slot_resolved": True,
        "actor_key": actor_key,
        "term": term,
        "new_term": state_current_term,
        "day": current_day,
        "session_slot": slot,
        "paper_number": slot,
        "paper_title": _ex_ret_loc.get_school_banner_string(
            "paper_morning" if slot == 1 else "paper_afternoon",
            language=lang_ret,
        ),
        "approach": norm_approach,
        "paper_score": paper_score,
        "paper1_score": float(p1_val) if p1_val is not None else None,
        "paper2_score": float(p2_val) if p2_val is not None else None,
        "exam_score": term_eval["exam_pct"] if term_eval else None,
        "base_dc": base_dc,
        "prep_dc_shift": prep_dc_shift,
        "scar_dc_penalty": scar_dc_penalty,
        "focus_dc_bonus": focus_dc_bonus,
        "effective_dc": eff_dc,
        "status_bonus_pct": status_bonus,
        "check_result": check_dict,
        "xp_gained": xp_gained,
        "levels_gained": levels_gained,
        "status_applied": status_applied,
        "prev_minute": cur_min,
        "new_minute": new_minute,
        "finalized": finalized,
        "term_score": term_eval,
        "year_grade": year_grade,
        "final_grade_score": final_grade_score,
        "final_grade_letter": final_grade_letter,
        "final_rank": final_rank,
        "trigger_epilogue": trigger_epilogue,
        "arc_rollover": arc_rollover,
        "ranks": ranks_out,
        "student": updated_stu,
    }


def finalize_missed_exam_day(
    session_id: int,
    term: int,
    day_number: int,
    turn_number: int,
) -> Dict[str, Any]:
    """Auto-score 0% on any missed paper for `term`, finalize term/year grade, and advance term or complete Year."""
    sid = int(session_id or 0)
    safe_term = max(1, min(4, int(term or 1)))
    day_num = max(1, int(day_number or 1))
    if sid <= 0:
        return {"ok": False, "reason": "invalid_session", "trigger_epilogue": False}

    with db.UnitOfWork() as conn:
        acad_state = db.get_academic_state(sid, conn=conn)
        if acad_state is None or int(acad_state.get("is_active", 0) or 0) == 0:
            return {"ok": False, "reason": "academic_inactive", "trigger_epilogue": False}
        if int(acad_state.get("permanent_school_break") or 0) == 1:
            return {"ok": False, "reason": "permanent_school_break", "trigger_epilogue": False}

        ctx = _resolve_exam_calendar_context(sid, acad_state=acad_state)
        school_year = ctx["school_year"]
        season_for_term = TERM_TO_SEASON.get(safe_term, ctx["season"])
        reg_days = max(
            1,
            count_regular_days_in_term(
                ctx["cal_year"],
                season_for_term,
                ctx["season_length"],
                scenario_key=ctx["scenario_key"],
            ),
        )

        students = db.list_academic_students(sid, conn=conn)
        cur_state_term = int(acad_state.get("current_term") or safe_term)
        term_key = str(safe_term)
        all_students_term_finalized = bool(students) and all(
            bool(
                _parse_json_dict(
                    _parse_json_dict(s.get("term_scores_json")).get(term_key)
                ).get("finalized")
            )
            for s in students
        )
        if safe_term < 4 and cur_state_term > safe_term and (not students or all_students_term_finalized):
            return {
                "ok": True,
                "already_finalized": True,
                "term": safe_term,
                "new_term": cur_state_term,
                "trigger_epilogue": False,
                "students": [],
            }
        if safe_term == 4 and students and all(int(s.get("final_exam_completed") or 0) == 1 for s in students):
            first = students[0]
            t4_b = _parse_json_dict(_parse_json_dict(first.get("term_scores_json")).get("4"))
            return {
                "ok": True,
                "already_finalized": True,
                "term": 4,
                "new_term": 4,
                "paper1_score": float(t4_b.get("paper1_score") or 0.0),
                "paper2_score": float(t4_b.get("paper2_score") or 0.0),
                "final_grade_score": first.get("final_grade_score"),
                "final_grade_letter": str(first.get("final_grade_letter") or ""),
                "trigger_epilogue": True,
                "students": students,
            }

        next_term = 4 if safe_term >= 4 else (safe_term + 1)
        trigger_epilogue = safe_term >= 4
        finalized_records: List[Dict[str, Any]] = []
        pending_events: List[Dict[str, Any]] = []

        for stu in students:
            akey = str(stu.get("actor_key") or "").strip()
            if not akey:
                continue
            uid = stu.get("user_id") if stu.get("user_id") is not None else _extract_player_uid(akey)
            term_scores = _parse_json_dict(stu.get("term_scores_json"))
            term_bucket = dict(term_scores.get(term_key) or {}) if isinstance(term_scores.get(term_key), Mapping) else {}
            if term_bucket.get("finalized") or (safe_term >= 4 and int(stu.get("final_exam_completed") or 0) == 1):
                continue
            s1_status = str(stu.get("session1_status") or "pending").strip().lower()
            s2_status = str(stu.get("session2_status") or "pending").strip().lower()

            if term_bucket.get("paper1_score") is None:
                term_bucket["paper1_score"] = 0.0
                term_bucket["paper1_missed"] = True
                s1_status = "skipped"
            if term_bucket.get("paper2_score") is None:
                term_bucket["paper2_score"] = 0.0
                term_bucket["paper2_missed"] = True
                s2_status = "skipped"

            p1_score = float(term_bucket["paper1_score"])
            p2_score = float(term_bucket["paper2_score"])
            term_eval = _finalize_term_bucket(
                term_bucket,
                reg_days=reg_days,
                paper1_score=p1_score,
                paper2_score=p2_score,
                study_pts_fallback=float(stu.get("study_points_term") or 0.0),
            )
            term_scores[term_key] = term_bucket

            year_grade: Optional[Dict[str, Any]] = None
            final_exam_completed = int(stu.get("final_exam_completed") or 0)
            final_grade_score = stu.get("final_grade_score")
            final_grade_letter = str(stu.get("final_grade_letter") or "")
            excused_used = int(stu.get("excused_passes_used_term") or 0)
            study_pts_term = float(stu.get("study_points_term") or 0.0)

            if safe_term >= 4:
                year_grade = compute_year_final_grade(term_scores)
                final_grade_score = float(year_grade["final_grade_score"])
                final_grade_letter = str(year_grade["grade_letter"])
                final_exam_completed = 1
            else:
                excused_used = 0
                study_pts_term = 0.0

            updated_stu = db.upsert_academic_student(
                sid,
                akey,
                user_id=int(uid) if uid is not None else None,
                term_scores=term_scores,
                today_day=max(int(stu.get("today_day") or 1), day_num),
                session1_status=s1_status,
                session2_status=s2_status,
                extra_effort_today=0,
                studied_today=0,
                excused_passes_used_term=excused_used,
                study_points_term=study_pts_term,
                final_exam_completed=final_exam_completed,
                final_grade_score=final_grade_score,
                final_grade_letter=final_grade_letter,
                updated_turn=int(turn_number),
                conn=conn,
            )
            rec = {
                "actor_key": akey,
                "paper1_score": p1_score,
                "paper2_score": p2_score,
                "exam_score": term_eval["exam_pct"],
                "term_score": term_eval,
                "year_grade": year_grade,
                "final_grade_score": final_grade_score,
                "final_grade_letter": final_grade_letter,
                "student": updated_stu,
            }
            finalized_records.append(rec)
            pending_events.append(
                {
                    "actor_key": akey,
                    "event_type": "final_exam" if safe_term >= 4 else "term_rollover",
                    "metadata": {
                        "reason": "missed_exam_day",
                        "paper1_score": p1_score,
                        "paper2_score": p2_score,
                        "exam_score": term_eval["exam_pct"],
                        "final_grade_score": final_grade_score,
                        "final_grade_letter": final_grade_letter,
                        "trigger_epilogue": trigger_epilogue,
                        "new_term": next_term,
                        "school_year_number": school_year,
                        "student_snapshot": updated_stu,
                    },
                }
            )

        updated_state = db.upsert_academic_state(
            sid,
            school_year_number=school_year,
            current_term=max(cur_state_term, next_term),
            today_day=max(int(acad_state.get("today_day") or 1), day_num),
            updated_turn=int(turn_number),
            conn=conn,
        )

        rank_res = recompute_ranks_and_honor_rewards(
            sid,
            turn_number=int(turn_number),
            is_fast_forward=False,
            grant_honor_gold=False,
        )
        ranks_out = rank_res["ranks"]

        if safe_term >= 4:
            for idx, rec in enumerate(finalized_records):
                akey = rec["actor_key"]
                p_row = next((r for r in ranks_out if str(r.get("actor_key") or "") == akey), None)
                if p_row:
                    f_rank = int(p_row.get("current_rank") or 0) or None
                    updated_s = db.upsert_academic_student(
                        sid,
                        akey,
                        final_rank=f_rank,
                        updated_turn=int(turn_number),
                        conn=conn,
                    )
                    rec["student"] = updated_s
                    rec["final_rank"] = f_rank
                    pending_events[idx]["metadata"]["student_snapshot"] = updated_s
                    pending_events[idx]["metadata"]["final_rank"] = f_rank
            _update_academic_main_quest(sid, next_term=4, completed=True)
        else:
            _update_academic_main_quest(sid, next_term=next_term, completed=False)

        arc_rollover = _call_term_arc_rollover_hook(
            sid,
            term=safe_term,
            day_number=day_num,
            turn_number=int(turn_number),
        )
        if arc_rollover is not None:
            updated_state = db.get_academic_state(sid, conn=conn) or updated_state
            ranks_out = db.list_academic_ranks(sid, conn=conn) or ranks_out

        if not pending_events:
            db.append_academic_event(
                sid,
                "homeroom",
                safe_term,
                day_num,
                0,
                "final_exam" if safe_term >= 4 else "term_rollover",
                points_delta=0.0,
                is_late=0,
                metadata={
                    "reason": "missed_exam_day",
                    "new_term": next_term,
                    "trigger_epilogue": trigger_epilogue,
                    "school_year_number": school_year,
                    "state_snapshot": updated_state,
                    "ranks_snapshot": ranks_out,
                },
                turn_number=int(turn_number),
                conn=conn,
            )
        else:
            for idx, ev in enumerate(pending_events):
                meta = dict(ev["metadata"])
                if idx == len(pending_events) - 1:
                    meta["state_snapshot"] = updated_state
                    meta["ranks_snapshot"] = ranks_out
                db.append_academic_event(
                    sid,
                    ev["actor_key"],
                    safe_term,
                    day_num,
                    0,
                    ev["event_type"],
                    points_delta=0.0,
                    is_late=0,
                    metadata=meta,
                    turn_number=int(turn_number),
                    conn=conn,
                )

    lead = finalized_records[0] if finalized_records else {}
    return {
        "ok": True,
        "already_finalized": False,
        "term": safe_term,
        "new_term": next_term,
        "day_number": day_num,
        "paper1_score": float(lead.get("paper1_score", 0.0)),
        "paper2_score": float(lead.get("paper2_score", 0.0)),
        "exam_score": float(lead.get("exam_score", 0.0)),
        "term_score": lead.get("term_score"),
        "year_grade": lead.get("year_grade"),
        "final_grade_score": lead.get("final_grade_score"),
        "final_grade_letter": str(lead.get("final_grade_letter") or ""),
        "final_rank": lead.get("final_rank"),
        "trigger_epilogue": trigger_epilogue,
        "arc_rollover": arc_rollover,
        "students": finalized_records,
        "ranks": ranks_out,
    }


def _collect_active_commitment_days(session_id: int) -> Dict[int, str]:
    days_map: Dict[int, str] = {}
    try:
        appointments = db.get_active_rendezvous_appointments(int(session_id)) or []
    except sqlite3.OperationalError:
        return days_map
    for appt in appointments:
        if not isinstance(appt, Mapping):
            continue
        status_low = str(appt.get("status") or "scheduled").strip().lower()
        if status_low in ("cancelled", "canceled", "completed", "expired", "missed"):
            continue
        sched_day = int(appt.get("scheduled_day") or 0)
        if sched_day > 0 and sched_day not in days_map:
            days_map[sched_day] = str(appt.get("npc_name") or appt.get("title") or appt.get("npc_id") or "Scheduled Event").strip()
    return days_map


def fast_forward_academics(
    session_id: int,
    user_id: int,
    target: str,
) -> Dict[str, Any]:
    """Fast-forward academic days to `next_exam` or Term 4 `final_exam_week`, halting at key events and paying 0G."""
    sid = int(session_id or 0)
    uid = int(user_id)
    norm_target = str(target or "").strip().lower()
    if sid <= 0:
        return {"ok": False, "reason": "invalid_session"}
    if norm_target not in _VALID_FAST_FORWARD_TARGETS:
        return {"ok": False, "reason": "invalid_target", "target": norm_target}

    actor_key = f"player:{uid}"

    with db.UnitOfWork() as conn:
        acad_state = db.get_academic_state(sid, conn=conn)
        if acad_state is None or int(acad_state.get("is_active", 0) or 0) == 0:
            return {"ok": False, "reason": "academic_inactive"}
        if int(acad_state.get("permanent_school_break") or 0) == 1:
            return {"ok": False, "reason": "permanent_school_break"}

        ctx = _resolve_exam_calendar_context(sid, acad_state=acad_state)
        sess = ctx["session"]
        scenario_key = ctx["scenario_key"]
        origin_mode = ctx["origin_mode"]
        if not is_student_academic_session(scenario_key, origin_mode):
            return {"ok": False, "reason": "not_eligible"}

        stu = db.get_academic_student(sid, actor_key, conn=conn)
        anomaly_defeated = bool(int(acad_state.get("anomaly_defeated") or 0))
        final_exam_completed = bool(int((stu or {}).get("final_exam_completed") or 0))
        if norm_target == "final_exam_week":
            if not anomaly_defeated:
                return {"ok": False, "reason": "anomaly_not_defeated"}
            if final_exam_completed:
                return {"ok": False, "reason": "final_exam_already_completed"}

        from_day = ctx["current_day"]
        turn_number = int(sess.get("turn_count") or acad_state.get("updated_turn") or 0)
        season_length = ctx["season_length"]
        cal_state = ctx["calendar_state"]
        has_active_arc = _has_active_semester_arc(sid, acad_state)

        already_at_target = is_term_exam_day(
            ctx["cal_year"],
            ctx["season"],
            ctx["day_of_season"],
            season_length,
            scenario_key=scenario_key,
            permanent_school_break=False,
        ) and (norm_target == "next_exam" or ctx["term"] == 4)
        if already_at_target:
            ranks_now = db.list_academic_ranks(sid, conn=conn)
            return {
                "ok": True,
                "target": norm_target,
                "from_day": from_day,
                "landed_day": from_day,
                "landed_term": ctx["term"],
                "days_advanced": 0,
                "stopped_early": False,
                "stopped_reason": "already_exam_day",
                "stopped_reason_label": "Exam Day",
                "stop_event": None,
                "is_exam_day": True,
                "arc_warning": has_active_arc,
                "allowance_gold": 0,
                "honor_gold": 0,
                "gold_granted": 0,
                "intermediate_exams_finalized": [],
                "ranks": ranks_now,
            }

        party_chars: List[Mapping[str, Any]] = []
        player_char = db.get_character(uid, session_id=sid)
        if isinstance(player_char, Mapping):
            party_chars.append(player_char)

        commitment_days = _collect_active_commitment_days(sid)
        year_plans: Dict[int, Any] = {}

        def _get_year_plan(yr: int) -> Any:
            if yr not in year_plans:
                year_plans[yr] = resolve_year_festivals(yr, season_length, scenario_key)
            return year_plans[yr]

        max_steps = (4 * season_length) + 7
        landed_day = from_day
        landed_term = ctx["term"]
        landed_is_exam = False
        stopped_early = False
        stopped_reason = ""
        stopped_reason_label = ""
        stop_event: Optional[Dict[str, Any]] = None
        intermediate_finalized: List[Dict[str, Any]] = []

        from_season_term = get_term_for_season(ctx["season"])
        from_is_exam = is_term_exam_day(
            ctx["cal_year"],
            ctx["season"],
            ctx["day_of_season"],
            season_length,
            scenario_key=scenario_key,
            permanent_school_break=False,
        )
        if norm_target == "final_exam_week" and from_season_term < 4 and from_is_exam:
            inter_from = finalize_missed_exam_day(
                sid,
                term=from_season_term,
                day_number=from_day,
                turn_number=turn_number,
            )
            intermediate_finalized.append(inter_from)

        for step in range(1, max_steps + 1):
            d = from_day + step
            cal_d = _resolve_calendar_for_day(d, season_length, cal_state)
            d_year = int(cal_d["year"])
            d_season = str(cal_d["season"])
            d_dos = int(cal_d["day_of_season"])
            d_slen = int(cal_d["season_length"])
            d_term = get_term_for_season(d_season)

            landed_day = d
            landed_term = d_term

            fest_bundle = resolve_festivals_for_date(
                cal_d,
                scenario_key,
                year_plan=_get_year_plan(d_year),
            )
            landmarks = [
                ev for ev in (fest_bundle.get("landmarks") or ())
                if isinstance(ev, Mapping) and not ev.get("is_masked_omen")
            ]
            if landmarks:
                title = str(landmarks[0].get("title") or landmarks[0].get("id") or "Festival")
                stopped_early = True
                stopped_reason = "landmark_festival"
                stopped_reason_label = title
                stop_event = {"type": "landmark_festival", "day": d, "title": title}
                break

            bdays = resolve_player_birthdays_for_date(cal_d, party_chars)
            if bdays:
                bday_name = str(bdays[0].get("name") or "Player")
                stopped_early = True
                stopped_reason = "player_birthday"
                stopped_reason_label = f"{bday_name}'s Birthday"
                stop_event = {"type": "player_birthday", "day": d, "title": stopped_reason_label}
                break

            if d in commitment_days:
                rv_label = commitment_days[d]
                stopped_early = True
                stopped_reason = "active_commitment"
                stopped_reason_label = rv_label
                stop_event = {"type": "active_commitment", "day": d, "title": rv_label}
                break

            d_is_exam = is_term_exam_day(
                d_year,
                d_season,
                d_dos,
                d_slen,
                scenario_key=scenario_key,
                permanent_school_break=False,
            )
            if d_is_exam:
                if norm_target == "next_exam" or d_term == 4:
                    landed_is_exam = True
                    break
                inter_res = finalize_missed_exam_day(sid, term=d_term, day_number=d, turn_number=turn_number)
                intermediate_finalized.append(inter_res)

        if landed_day > from_day:
            if is_anomalous_incursions_scenario(scenario_key):
                process_anomalous_daily_rollover(
                    sid,
                    new_day=landed_day,
                    party_uids=[uid],
                    is_fast_forward=True,
                )
            db.update_session_time(sid, landed_day, 480, 0)

        updated_stu = None
        if stu is not None or landed_day > from_day:
            updated_stu = db.upsert_academic_student(
                sid,
                actor_key,
                user_id=uid,
                today_day=landed_day,
                session1_status="pending" if landed_day > from_day else (stu or {}).get("session1_status", "pending"),
                session2_status="pending" if landed_day > from_day else (stu or {}).get("session2_status", "pending"),
                extra_effort_today=0 if landed_day > from_day else int((stu or {}).get("extra_effort_today") or 0),
                studied_today=0 if landed_day > from_day else int((stu or {}).get("studied_today") or 0),
                updated_turn=turn_number,
                conn=conn,
            )

        fresh_state = db.get_academic_state(sid, conn=conn) or acad_state
        fresh_school_year = max(int(fresh_state.get("school_year_number") or 1), ctx["school_year"])
        fresh_current_term = max(int(fresh_state.get("current_term") or 1), landed_term)
        updated_state = db.upsert_academic_state(
            sid,
            school_year_number=fresh_school_year,
            current_term=fresh_current_term,
            today_day=max(int(fresh_state.get("today_day") or 1), landed_day),
            updated_turn=turn_number,
            conn=conn,
        )

        rank_res = recompute_ranks_and_honor_rewards(
            sid,
            turn_number=turn_number,
            is_fast_forward=True,
            grant_honor_gold=False,
        )
        ranks_out = rank_res["ranks"]

        db.append_academic_event(
            sid,
            actor_key,
            fresh_current_term,
            landed_day,
            0,
            "fast_forward",
            points_delta=0.0,
            is_late=0,
            metadata={
                "target": norm_target,
                "from_day": from_day,
                "landed_day": landed_day,
                "stopped_early": stopped_early,
                "stopped_reason": stopped_reason,
                "allowance_gold": 0,
                "honor_gold": 0,
                "school_year_number": fresh_school_year,
                "student_snapshot": updated_stu,
                "state_snapshot": updated_state,
                "ranks_snapshot": ranks_out,
            },
            turn_number=turn_number,
            conn=conn,
        )

    return {
        "ok": True,
        "target": norm_target,
        "from_day": from_day,
        "landed_day": landed_day,
        "landed_term": landed_term,
        "days_advanced": max(0, landed_day - from_day),
        "stopped_early": stopped_early,
        "stopped_reason": stopped_reason,
        "stopped_reason_label": stopped_reason_label,
        "stop_event": stop_event,
        "is_exam_day": landed_is_exam,
        "arc_warning": has_active_arc,
        "allowance_gold": 0,
        "honor_gold": 0,
        "gold_granted": 0,
        "intermediate_exams_finalized": intermediate_finalized,
        "ranks": ranks_out,
    }


__all__ = [
    "register_term_arc_rollover_hook",
    "resolve_term_exam",
    "finalize_missed_exam_day",
    "fast_forward_academics",
    "score_to_letter",
]
