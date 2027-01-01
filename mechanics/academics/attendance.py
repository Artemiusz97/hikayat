"""Pure Layer-2 academic session initialization, contextual prompts, class attendance, and missed-window sweep."""
from __future__ import annotations

import copy
import json
import sqlite3
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

import db
from content.scenario_data import (
    is_anomalous_high_school_scenario,
    is_student_academic_session,
)
from mechanics.characters.rosters import school_roster
from mechanics.combat.status_effects import apply_classroom_effort_status
from mechanics.items.consumables.effects import resolve_drink_academic_modifiers
from mechanics.system.skill_check import get_status_check_bonus_pct
from mechanics.world.calendar.calendar_engine import resolve_calendar_date
from mechanics.world.presence.world_schedule import is_campus_node_or_location

from .calendar_terms import (
    count_regular_days_in_term,
    get_days_until_exam,
    get_term_for_season,
    is_regular_school_day,
    is_term_exam_day,
)
from .constants import (
    ACADEMIC_XP,
    EFFORT_POINTS,
    EXCUSED_PASSES_AHS_TERM,
    EXCUSED_PASSES_HS_TERM,
    LATE_PENALTY,
    RUSH_LATE_THRESHOLD,
    SESSION_WINDOWS,
    TERM_TO_SEASON,
)
from .grading import (
    _is_study_location_eligible,
    compute_term_score,
    recompute_ranks_and_honor_rewards,
    score_to_letter,
    seed_homeroom_ranks,
)
from .timetable import resolve_class_slot

_HS_SCAR_CONDUCT_CRACKDOWN = "hs_scar_conduct_crackdown"
_AUTUMN_DEFAULT_ANCHOR: Dict[str, Any] = {
    "anchor": {
        "anchor_day": 1,
        "year": 1,
        "season_index": 2,
        "day_of_season": 1,
    }
}
_SUB_INTENT_SPECS: Dict[str, Tuple[str, str, str]] = {
    "class_extra_effort": ("extra", "attended_extra", "attend_extra"),
    "class_regular": ("regular", "attended_regular", "attend_regular"),
    "class_daydream": ("daydream", "attended_daydream", "attend_daydream"),
    "class_excused_pass": ("excused", "excused", "excused"),
    "class_medical_excuse": ("medical_excuse", "excused", "medical_excuse"),
    "medical_excuse": ("medical_excuse", "excused", "medical_excuse"),
}
_HOMEROOM_ROLES_LOW: Set[str] = {
    str(t.get("role") or "").strip().lower()
    for t in school_roster.HOMEROOM_TEMPLATES
    if t.get("role")
}
_OFF_CAMPUS_HOME_TOKENS: Tuple[str, ...] = (
    "your bedroom",
    "player's house",
    "home bedroom",
    "apartment",
)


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


def _format_hhmm(minute: int) -> str:
    safe_min = max(0, int(minute)) % 1440
    return f"{safe_min // 60:02d}:{safe_min % 60:02d}"


def _resolve_origin_mode(session: Optional[Mapping[str, Any]]) -> str:
    if not isinstance(session, Mapping):
        return ""
    direct = session.get("origin_mode")
    if direct:
        return str(direct)
    extra = _parse_json_dict(session.get("extra") if session.get("extra") is not None else session.get("extra_json"))
    return str(extra.get("origin_mode") or "")


def _excused_pass_cap(scenario_key: str, origin_mode: str) -> int:
    if not is_student_academic_session(scenario_key, origin_mode):
        return 0
    if is_anomalous_high_school_scenario(scenario_key):
        return EXCUSED_PASSES_AHS_TERM
    return EXCUSED_PASSES_HS_TERM


def _resolve_calendar_for_day(
    day_number: int,
    season_length: int,
    calendar_state: Mapping[str, Any],
) -> Dict[str, Any]:
    eff_cal = dict(calendar_state) if isinstance(calendar_state, Mapping) else {}
    if not isinstance(eff_cal.get("anchor"), Mapping):
        eff_cal["anchor"] = dict(_AUTUMN_DEFAULT_ANCHOR["anchor"])
    return resolve_calendar_date(max(1, int(day_number or 1)), season_length=season_length, calendar_state=eff_cal)


def _resolve_calendar_context(
    session_id: int,
    session: Optional[Mapping[str, Any]] = None,
    acad_state: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    sess = dict(session) if isinstance(session, Mapping) else (db.get_session_meta(session_id) or {})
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
        int(
            sess.get("current_day")
            or (acad_state or {}).get("today_day")
            or 1
        ),
    )
    cal_date = _resolve_calendar_for_day(current_day, season_length, cal_state)
    season = str(cal_date["season"])
    year = int(cal_date["year"])
    day_of_season = int(cal_date["day_of_season"])
    term = get_term_for_season(season)
    reg_days = max(1, count_regular_days_in_term(year, season, season_length, scenario_key=scenario_key))
    return {
        "session": sess,
        "scenario_key": scenario_key,
        "origin_mode": origin_mode,
        "calendar_state": cal_state,
        "season_length": int(cal_date["season_length"]),
        "current_day": current_day,
        "year": year,
        "season": season,
        "day_of_season": day_of_season,
        "term": term,
        "regular_days_in_term": reg_days,
    }


def _extract_homeroom_classmates(
    session_id: int,
    roster: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    by_facility = [
        dict(r)
        for r in roster
        if "student desks cluster" in str(r.get("primary_facility") or "").lower()
    ]
    if len(by_facility) >= 16:
        selected = by_facility[:16]
    else:
        fallback = [
            dict(r)
            for r in roster
            if str(r.get("role") or "").strip().lower() in _HOMEROOM_ROLES_LOW
            and str(r.get("clique") or "").strip().lower() != "upperclassmen"
        ]
        selected = (by_facility if len(by_facility) > len(fallback) else fallback)[:16]

    contact_ids_by_name: Dict[str, int] = {}
    if session_id > 0:
        try:
            contacts = db.get_contacts(session_id, resolve_relations=False, ensure_scene=False)
        except sqlite3.OperationalError:
            contacts = []
        for c in contacts:
            nm = str(c.get("name") or "").strip().lower()
            raw_id = c.get("id")
            if nm and raw_id:
                contact_ids_by_name[nm] = int(raw_id)

    for peer in selected:
        nm = str(peer.get("name") or "").strip().lower()
        if nm in contact_ids_by_name and not peer.get("contact_id"):
            peer["contact_id"] = contact_ids_by_name[nm]
    return selected


def _ensure_homeroom_classmates(session_id: int, scenario_key: str) -> List[Dict[str, Any]]:
    roster = db.get_school_roster(session_id)
    if not roster:
        generated = school_roster.generate_campus_directory(session_id, scen_key=scenario_key)
        if generated:
            db.save_school_roster(session_id, generated)
            roster = db.get_school_roster(session_id) or generated
    return _extract_homeroom_classmates(session_id, roster)


def _resolve_room_node_id(session_id: int, room_name: str) -> Optional[str]:
    if session_id <= 0 or not room_name:
        return None
    target = room_name.strip().lower()
    try:
        nodes = db.get_session_world_nodes(session_id) or []
    except sqlite3.OperationalError:
        return None
    exact_match: Optional[str] = None
    partial_match: Optional[str] = None
    for node in nodes:
        if not isinstance(node, Mapping):
            continue
        nid = str(node.get("node_id") or "").strip()
        nm = str(node.get("name") or "").strip().lower()
        if not nid or not nm:
            continue
        if nm == target:
            exact_match = nid
            break
        if partial_match is None and (target in nm or nm in target):
            partial_match = nid
    return exact_match or partial_match


_GRADE_CLASSROOM_IDS: Dict[str, str] = {
    "freshman": "loc_freshman_class",
    "sophomore": "loc_sophomore_class",
    "junior": "loc_junior_class",
    "senior": "loc_senior_class",
}


def resolve_player_homeroom_location(session_id: int, user_id: Optional[int] = None) -> str:
    """Resolve the player's school/homeroom full path from live `world_nodes`, or '' if no campus exists."""
    sid = int(session_id or 0)
    if sid <= 0:
        return ""
    try:
        all_nodes = db.get_session_world_nodes(sid) or []
    except sqlite3.OperationalError:
        return ""
    if not all_nodes:
        return ""
    nodes_by_id: Dict[str, Mapping[str, Any]] = {
        str(n.get("node_id") or "").strip(): n
        for n in all_nodes
        if isinstance(n, Mapping) and str(n.get("node_id") or "").strip()
    }
    if not nodes_by_id:
        return ""

    # Find campus zone
    campus_zone_id = "zone_school_campus" if "zone_school_campus" in nodes_by_id else ""
    if not campus_zone_id:
        for nid, node in nodes_by_id.items():
            if str(node.get("node_type") or "").strip().upper() == "ZONE" and (
                "school" in nid.lower() or "campus" in nid.lower()
            ):
                campus_zone_id = nid
                break

    def _is_under_campus(node_id: str) -> bool:
        if not campus_zone_id:
            return False
        cur = node_id
        seen: Set[str] = set()
        while cur and cur not in seen:
            seen.add(cur)
            if cur == campus_zone_id:
                return True
            parent = str((nodes_by_id.get(cur) or {}).get("parent_id") or "").strip()
            cur = parent
        return False

    # 1. Try grade-exclusive classroom matching the player character's grade
    target_node_id = ""
    if user_id:
        try:
            sess_meta_g = db.get_session_meta(sid) or {}
        except sqlite3.OperationalError:
            sess_meta_g = {}
        try:
            char_row = db.get_character(int(user_id), session_id=sid) or {}
        except sqlite3.OperationalError:
            char_row = {}
        extra_c = char_row.get("extra") if isinstance(char_row.get("extra"), Mapping) else {}
        app_c = char_row.get("appearance") if isinstance(char_row.get("appearance"), Mapping) else {}
        if isinstance(char_row.get("appearance"), str) and char_row["appearance"].strip().startswith("{"):
            try:
                _parsed_app_g = json.loads(char_row["appearance"])
                if isinstance(_parsed_app_g, Mapping):
                    app_c = _parsed_app_g
            except (ValueError, TypeError):
                app_c = {}
        raw_grade = str(
            sess_meta_g.get("student_grade")
            or char_row.get("student_grade")
            or app_c.get("student_grade")
            or char_row.get("grade")
            or char_row.get("school_grade")
            or extra_c.get("student_grade")
            or extra_c.get("grade")
            or extra_c.get("school_grade")
            or ""
        ).strip().lower()
        if raw_grade in _GRADE_CLASSROOM_IDS:
            cand_id = _GRADE_CLASSROOM_IDS[raw_grade]
            if cand_id in nodes_by_id:
                target_node_id = cand_id

    # 2. Fallback to sub_homeroom
    if not target_node_id and "sub_homeroom" in nodes_by_id:
        target_node_id = "sub_homeroom"

    # 3. Fallback to any homeroom ROOM under the campus zone
    if not target_node_id and campus_zone_id:
        for nid, node in nodes_by_id.items():
            if str(node.get("node_type") or "").strip().upper() != "ROOM":
                continue
            if not _is_under_campus(nid):
                continue
            nm_low = str(node.get("name") or "").strip().lower()
            if "homeroom" in nid.lower() or "homeroom" in nm_low:
                target_node_id = nid
                break

    # 4. Fallback to loc_school_academic
    if not target_node_id and "loc_school_academic" in nodes_by_id:
        target_node_id = "loc_school_academic"

    if not target_node_id:
        return ""

    # Walk parent_id chain up to ZONE (excluding REALM)
    chain_names: List[str] = []
    cur_id = target_node_id
    seen_walk: Set[str] = set()
    while cur_id and cur_id not in seen_walk:
        seen_walk.add(cur_id)
        cur_node = nodes_by_id.get(cur_id)
        if not isinstance(cur_node, Mapping):
            break
        ntype = str(cur_node.get("node_type") or "").strip().upper()
        if ntype == "REALM":
            break
        nm = str(cur_node.get("name") or "").strip()
        if nm:
            chain_names.append(nm)
        if ntype == "ZONE":
            break
        cur_id = str(cur_node.get("parent_id") or "").strip()

    if not chain_names:
        return ""
    chain_names.reverse()
    raw_path = " ➔ ".join(chain_names)
    try:
        sess_meta = db.get_session_meta(sid) or {}
    except sqlite3.OperationalError:
        sess_meta = {}
    scen_key = str(sess_meta.get("scenario") or "high_school_drama").strip() or "high_school_drama"
    from mechanics.world.locations.hierarchy import (
        dedupe_location_stutter,
        resolve_session_location_tokens,
    )

    return dedupe_location_stutter(resolve_session_location_tokens(sid, raw_path, scen_key))


def build_academic_main_sub_objectives(
    current_term: int,
    *,
    target_location: str = "",
    all_completed: bool = False,
) -> List[Dict[str, Any]]:
    """Build the 4 canonical academic term rows with only `current_term` active and future terms locked."""
    cur = max(1, min(4, int(current_term or 1)))
    clean_loc = str(target_location or "").strip()
    subs: List[Dict[str, Any]] = []
    for t_idx in (1, 2, 3, 4):
        season_label = TERM_TO_SEASON.get(t_idx, "autumn").capitalize()
        s_lbl = "Term 4 Final Exam" if t_idx == 4 else f"Term {t_idx} {season_label}"
        if all_completed or t_idx < cur:
            subs.append({"id": t_idx, "label": s_lbl, "status": "completed", "completed": True})
        elif t_idx == cur:
            entry: Dict[str, Any] = {"id": t_idx, "label": s_lbl, "status": "active", "completed": False}
            if clean_loc:
                entry["target_location"] = clean_loc
            subs.append(entry)
        else:
            subs.append({"id": t_idx, "label": s_lbl, "status": "locked", "completed": False})
    return subs


def _compute_needs_travel(
    session_id: int,
    session: Mapping[str, Any],
    scenario_key: str,
) -> bool:
    loc_str = str(session.get("current_location") or "").strip()
    node_id = str(session.get("current_node_id") or "").strip()
    if not loc_str and not node_id:
        return False
    loc_low = loc_str.lower()
    if not node_id and any(tok in loc_low for tok in _OFF_CAMPUS_HOME_TOKENS):
        return True
    return not is_campus_node_or_location(
        location_str=loc_str,
        node_id=node_id,
        session_id=session_id,
        scen_key=scenario_key,
    )


def _has_conduct_crackdown_scar(
    session_id: int,
    session: Optional[Mapping[str, Any]] = None,
) -> bool:
    if isinstance(session, Mapping) and isinstance(session.get("active_scars"), (list, tuple, set)):
        for raw_s in session.get("active_scars") or ():
            if _HS_SCAR_CONDUCT_CRACKDOWN in str(raw_s or "").strip().lower():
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
        status = str(ev.get("status") or "active").strip().lower()
        if status != "active":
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
        if _HS_SCAR_CONDUCT_CRACKDOWN in haystack:
            return True
    return False


def _find_appointment_conflict(
    session_id: int,
    current_day: int,
    current_minute: int,
    session_end_minute: int,
) -> Optional[Dict[str, Any]]:
    if session_id <= 0:
        return None
    try:
        appointments = db.get_active_rendezvous_appointments(session_id) or []
    except sqlite3.OperationalError:
        return None

    for appt in appointments:
        if not isinstance(appt, Mapping):
            continue
        if int(appt.get("scheduled_day") or 1) != int(current_day):
            continue
        start_min = int(appt.get("start_minute") or 0)
        if int(current_minute) <= start_min <= int(session_end_minute):
            import localization as _att_loc

            npc_name = str(appt.get("npc_name") or appt.get("npc_id") or "").strip()
            sess_meta_cf = db.get_session_meta(session_id) or {}
            lang_cf = str(sess_meta_cf.get("narration_language") or sess_meta_cf.get("language") or "en")
            if not npc_name:
                npc_name = _att_loc.get_school_banner_string("someone", language=lang_cf)
            hhmm = _format_hhmm(start_min)
            return {
                "npc_name": npc_name,
                "minute": start_min,
                "label": _att_loc.get_school_banner_string("conflict_warning", language=lang_cf, name=npc_name, time=hhmm),
            }
    return None


def _partition_party_npcs(
    session_id: int,
    homeroom_classmates: Sequence[Mapping[str, Any]],
    waiting_until_minute: int,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    try:
        party_npcs = db.get_session_party_npcs(session_id) or []
    except sqlite3.OperationalError:
        return [], []

    peer_ids: Set[str] = set()
    peer_names: Set[str] = set()
    for peer in homeroom_classmates:
        pid = str(peer.get("npc_id") or "").strip().lower()
        pnm = str(peer.get("name") or "").strip().lower()
        if pid:
            peer_ids.add(pid)
        if pnm:
            peer_names.add(pnm)

    seated: List[Dict[str, Any]] = []
    parked: List[Dict[str, Any]] = []
    for raw_npc in party_npcs:
        if isinstance(raw_npc, Mapping):
            npc_dict = dict(raw_npc)
        else:
            name_str = str(raw_npc or "").strip()
            if not name_str:
                continue
            npc_dict = {"name": name_str}
        nid = str(npc_dict.get("npc_id") or npc_dict.get("id") or "").strip().lower()
        nnm = str(npc_dict.get("name") or "").strip().lower()
        is_peer = bool(npc_dict.get("is_homeroom_peer")) or (nid and nid in peer_ids) or (nnm and nnm in peer_names)
        if is_peer:
            seated.append(npc_dict)
        else:
            npc_dict["waiting_until_minute"] = int(waiting_until_minute)
            parked.append(npc_dict)
    return seated, parked


def _student_slot_status(
    student_row: Optional[Mapping[str, Any]],
    day_number: int,
    session_slot: int,
) -> str:
    if student_row is None:
        return "pending"
    stu_day = int(student_row.get("today_day") or 1)
    if day_number > stu_day:
        return "pending"
    col = "session1_status" if session_slot == 1 else "session2_status"
    return str(student_row.get(col) or "pending").strip().lower() or "pending"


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


def consume_study_fatigue_shield(status_effects: Sequence[Any]) -> Dict[str, Any]:
    """Absorb 1 Study Fatigue when an active drink provides `study_fatigue_shield`, flipping it False."""
    drink_mods = resolve_drink_academic_modifiers(status_effects)
    if not drink_mods.get("has_study_fatigue_shield"):
        return {"absorbed": False, "drink_name": None, "status_effects": list(status_effects)}

    updated: List[Any] = []
    consumed = False
    drink_name = drink_mods.get("drink_name")
    for entry in status_effects:
        if not consumed and isinstance(entry, Mapping):
            meta = entry.get("metadata") if isinstance(entry.get("metadata"), Mapping) else {}
            mods = meta.get("modifiers") if isinstance(meta.get("modifiers"), Mapping) else {}
            if bool(mods.get("study_fatigue_shield")):
                cloned = copy.deepcopy(dict(entry))
                cloned_meta = dict(cloned.get("metadata") or {})
                cloned_mods = dict(cloned_meta.get("modifiers") or {})
                cloned_mods["study_fatigue_shield"] = False
                cloned_meta["modifiers"] = cloned_mods
                cloned["metadata"] = cloned_meta
                if drink_name is None:
                    drink_name = str(
                        cloned_meta.get("drink_name")
                        or cloned_meta.get("item_name")
                        or cloned.get("name")
                        or "Drink"
                    ).strip()
                updated.append(cloned)
                consumed = True
                continue
        updated.append(entry)
    return {
        "absorbed": consumed,
        "drink_name": drink_name,
        "status_effects": updated,
    }


def initialize_academic_session(
    session_id: int,
    scenario_key: str,
    origin_mode: str,
    party_members: list[dict],
    starting_minute: int,
    turn_number: int = 0,
) -> dict:
    """Seed academic state, student rows (with Day-1 late-hook waivers), and 16 homeroom classmates."""
    sid = int(session_id or 0)
    if sid <= 0 or not is_student_academic_session(scenario_key, origin_mode):
        return {
            "initialized": False,
            "is_active": False,
            "reason": "not_eligible",
        }

    start_min = int(starting_minute if starting_minute is not None else 480)
    s1_status = "waived" if start_min > SESSION_WINDOWS[1][2] else "pending"
    s2_status = "waived" if start_min > SESSION_WINDOWS[2][2] else "pending"
    excused_cap = _excused_pass_cap(scenario_key, origin_mode)

    party_entries: List[Dict[str, Any]] = []
    for idx, member in enumerate(party_members or ()):
        if not isinstance(member, Mapping):
            continue
        raw_uid = member.get("user_id")
        uid = int(raw_uid) if raw_uid is not None else (idx + 1)
        actor_key = str(member.get("actor_key") or f"player:{uid}").strip()
        if not actor_key:
            continue
        entry = dict(member)
        entry["user_id"] = uid
        entry["actor_key"] = actor_key
        party_entries.append(entry)

    homeroom_classmates = _ensure_homeroom_classmates(sid, scenario_key)

    if not db.is_in_readonly_uow():
        try:
            existing_staff = db.get_world_roster(
                sid, workplace_node_id="loc_staff_room", include_legacy_rosters=False
            )
            has_roster_faculty = any(
                str(r.get("staff_status") or "active").strip().lower() == "active"
                and str(r.get("origin") or "").strip().lower() != "school_directory"
                for r in existing_staff
            )
            has_legacy_faculty = any(
                str(r.get("grade") or "").strip().lower() == "faculty"
                for r in db.get_school_roster(sid)
            )
            if not has_roster_faculty and not has_legacy_faculty and db.get_world_node(sid, "loc_staff_room"):
                from mechanics.world import ensure_venue_staff_seeded

                ensure_venue_staff_seeded(
                    sid,
                    "loc_staff_room",
                    scen_key=scenario_key,
                    current_day=1,
                    turn_number=int(turn_number),
                )
        except sqlite3.OperationalError:
            pass

    if is_anomalous_high_school_scenario(scenario_key):
        sess_meta = db.get_session_meta(sid) or {}
        if not is_student_academic_session(scenario_key, _resolve_origin_mode(sess_meta)):
            db.update_session(sid, extra={"origin_mode": "student"})

    with db.UnitOfWork() as conn:
        state_row = db.upsert_academic_state(
            sid,
            is_active=1,
            school_year_number=1,
            current_term=1,
            today_day=1,
            permanent_school_break=0,
            anomaly_defeated=0,
            updated_turn=int(turn_number),
            conn=conn,
        )

        student_rows: List[Dict[str, Any]] = []
        for entry in party_entries:
            stu_row = db.upsert_academic_student(
                sid,
                entry["actor_key"],
                user_id=entry["user_id"],
                term_scores={},
                attendance_stats={},
                today_day=1,
                session1_status=s1_status,
                session2_status=s2_status,
                extra_effort_today=0,
                studied_today=0,
                excused_passes_used_term=0,
                study_points_term=0.0,
                final_exam_completed=0,
                final_grade_score=None,
                final_grade_letter="",
                final_rank=None,
                updated_turn=int(turn_number),
                conn=conn,
            )
            student_rows.append(stu_row)

        seeded_ranks = seed_homeroom_ranks(
            sid,
            party_entries,
            homeroom_classmates,
            turn_number=int(turn_number),
        )

        if student_rows:
            for idx, stu_row in enumerate(student_rows):
                meta: Dict[str, Any] = {
                    "starting_minute": start_min,
                    "school_year_number": 1,
                    "session1_status": s1_status,
                    "session2_status": s2_status,
                    "excused_passes_cap": excused_cap,
                    "student_snapshot": stu_row,
                    "state_snapshot": state_row,
                }
                if idx == len(student_rows) - 1:
                    meta["ranks_snapshot"] = seeded_ranks
                db.append_academic_event(
                    sid,
                    str(stu_row["actor_key"]),
                    1,
                    1,
                    0,
                    "academic_init",
                    points_delta=0.0,
                    is_late=0,
                    metadata=meta,
                    turn_number=int(turn_number),
                    conn=conn,
                )
        else:
            db.append_academic_event(
                sid,
                "homeroom",
                1,
                1,
                0,
                "academic_init",
                points_delta=0.0,
                is_late=0,
                metadata={
                    "starting_minute": start_min,
                    "school_year_number": 1,
                    "state_snapshot": state_row,
                    "ranks_snapshot": seeded_ranks,
                },
                turn_number=int(turn_number),
                conn=conn,
            )

    return {
        "initialized": True,
        "is_active": True,
        "state": state_row,
        "students": student_rows,
        "ranks": seeded_ranks,
        "session1_status": s1_status,
        "session2_status": s2_status,
        "excused_passes_cap": excused_cap,
    }


def build_school_class_prompt(
    session: dict,
    user_id: int,
    current_minute: int,
    in_combat: bool,
) -> dict | None:
    """Return contextual class/exam prompt or non-class study prompt eligibility, else `None`."""
    if in_combat or not isinstance(session, Mapping):
        return None
    sid = int(session.get("id") or 0)
    if sid <= 0:
        return None

    cal = _resolve_calendar_context(sid, session=session)
    scenario_key = cal["scenario_key"]
    origin_mode = cal["origin_mode"]
    if not is_student_academic_session(scenario_key, origin_mode):
        return None

    acad_state = db.get_academic_state(sid)
    if acad_state is None or int(acad_state.get("is_active", 0) or 0) == 0:
        return None
    if int(acad_state.get("permanent_school_break") or 0) == 1:
        return None

    actor_key = f"player:{int(user_id)}"
    stu = db.get_academic_student(sid, actor_key)
    current_day = cal["current_day"]
    day_of_season = cal["day_of_season"]
    year = cal["year"]
    season = cal["season"]
    season_length = cal["season_length"]
    term = cal["term"]
    min_of_day = int(current_minute if current_minute is not None else 0) % 1440

    excused_cap = _excused_pass_cap(scenario_key, origin_mode)
    excused_used = int((stu or {}).get("excused_passes_used_term") or 0)
    excused_passes_left = max(0, excused_cap - excused_used)

    is_exam = is_term_exam_day(
        year,
        season,
        day_of_season,
        season_length,
        scenario_key=scenario_key,
        permanent_school_break=False,
    )
    is_reg = is_regular_school_day(
        year,
        season,
        day_of_season,
        season_length,
        scenario_key=scenario_key,
        permanent_school_break=False,
    )

    if is_reg or is_exam:
        for slot in (1, 2):
            early_arrival, bell_start, late_cutoff, session_end = SESSION_WINDOWS[slot]
            if not (early_arrival <= min_of_day <= late_cutoff):
                continue
            slot_status = _student_slot_status(stu, current_day, slot)
            if slot_status != "pending":
                continue

            needs_travel = _compute_needs_travel(sid, session, scenario_key)
            is_late = (
                min_of_day > RUSH_LATE_THRESHOLD[slot]
                if needs_travel
                else min_of_day > bell_start
            )
            slot_info = resolve_class_slot(sid, term, day_of_season, slot)
            payload: Dict[str, Any] = {
                "kind": "exam" if is_exam else "class",
                "session_slot": slot,
                "term": term,
                "day": current_day,
                "day_of_season": day_of_season,
                "subject": slot_info["subject"],
                "teacher_name": slot_info["teacher_name"],
                "teacher_contact_id": slot_info["teacher_contact_id"],
                "room_name": slot_info["room_name"],
                "is_late": is_late,
                "minutes_remaining": max(0, late_cutoff - min_of_day),
                "needs_travel": needs_travel,
                "excused_passes_left": excused_passes_left,
                "conduct_crackdown": _has_conduct_crackdown_scar(sid, session),
            }
            conflict = _find_appointment_conflict(sid, current_day, min_of_day, session_end)
            if conflict is not None:
                payload["appointment_conflict"] = conflict
            if is_exam:
                import localization as _att_ex_loc

                lang_ex = str(session.get("narration_language") or session.get("language") or "en")
                payload["exam_stage"] = {
                    "term": term,
                    "paper_number": slot,
                    "paper_title": _att_ex_loc.get_school_banner_string(
                        "paper_morning" if slot == 1 else "paper_afternoon",
                        language=lang_ex,
                    ),
                    "is_final_exam": term == 4,
                    "approaches": ["exam_focus", "exam_steady", "exam_gamble"],
                }
            return payload

    location_name = str(session.get("current_location") or "")
    already_studied = bool(
        stu is not None
        and int(stu.get("today_day") or 1) >= current_day
        and int(stu.get("studied_today") or 0) != 0
    )
    if _is_study_location_eligible(location_name) and not already_studied:
        return {
            "kind": "study",
            "session_slot": None,
            "term": term,
            "day": current_day,
            "day_of_season": day_of_season,
            "excused_passes_left": excused_passes_left,
            "study_prompt": {
                "eligible": True,
                "location_name": location_name,
                "minutes_cost": 60,
                "already_studied_today": False,
            },
        }
    return None


def build_academics_hud(session: dict, user_id: int) -> dict | None:
    """Return read-only compact academics HUD projection for the requesting player, or `None`."""
    if not isinstance(session, Mapping):
        return None
    sid = int(session.get("id") or 0)
    if sid <= 0:
        return None

    acad_state = db.get_academic_state(sid)
    if acad_state is None or int(acad_state.get("is_active", 0) or 0) == 0:
        return None

    cal = _resolve_calendar_context(sid, session=session, acad_state=acad_state)
    scenario_key = cal["scenario_key"]
    origin_mode = cal["origin_mode"]
    if not is_student_academic_session(scenario_key, origin_mode):
        return None

    actor_key = f"player:{int(user_id)}"
    stu = db.get_academic_student(sid, actor_key)
    ranks = db.list_academic_ranks(sid)
    player_rank_row = next((r for r in ranks if str(r.get("actor_key") or "") == actor_key), None)

    term = cal["term"]
    season = cal["season"]
    cal_year = int(cal["year"])
    year = int(acad_state.get("school_year_number") or cal_year or 1)
    day_of_season = cal["day_of_season"]
    season_length = cal["season_length"]
    current_day = cal["current_day"]
    permanent_break = bool(int(acad_state.get("permanent_school_break") or 0))
    anomaly_defeated = bool(int(acad_state.get("anomaly_defeated") or 0))
    final_exam_completed = bool(int((stu or {}).get("final_exam_completed") or 0))

    days_until_exam = get_days_until_exam(cal_year, season, day_of_season, season_length, scenario_key=scenario_key)
    is_exam_day = is_term_exam_day(
        cal_year,
        season,
        day_of_season,
        season_length,
        scenario_key=scenario_key,
        permanent_school_break=permanent_break,
    )

    player_score = (
        float(player_rank_row["current_score"])
        if player_rank_row and player_rank_row.get("current_score") is not None
        else 72.0
    )
    player_rank = int(player_rank_row.get("current_rank") or 0) if player_rank_row else 0
    excused_cap = _excused_pass_cap(scenario_key, origin_mode)
    excused_used = int((stu or {}).get("excused_passes_used_term") or 0)
    studied_today = bool(
        stu is not None
        and int(stu.get("today_day") or 1) >= current_day
        and int(stu.get("studied_today") or 0) != 0
    )

    from .exams import _has_active_semester_arc

    has_active_arc = _has_active_semester_arc(sid, acad_state)

    return {
        "is_active": True,
        "term": term,
        "term_label": f"Term {term} ({season.capitalize()})",
        "season": season,
        "school_year_number": year,
        "days_until_exam": days_until_exam,
        "is_exam_day": is_exam_day,
        "permanent_school_break": permanent_break,
        "anomaly_defeated": anomaly_defeated,
        "final_exam_completed": final_exam_completed,
        "has_active_arc": has_active_arc,
        "can_fast_forward_exam_week": bool(
            (not permanent_break)
            and (days_until_exam > 1 or (anomaly_defeated and not final_exam_completed))
        ),
        "studied_today": studied_today,
        "player_score": round(player_score, 2),
        "player_letter": score_to_letter(player_score),
        "player_rank": player_rank,
        "total_students": len(ranks),
        "session1_status": _student_slot_status(stu, current_day, 1),
        "session2_status": _student_slot_status(stu, current_day, 2),
        "excused_passes_left": max(0, excused_cap - excused_used),
    }


def resolve_attend_class(
    session_id: int,
    user_id: int,
    sub_intent: str,
    session_slot: int,
    turn_number: int,
) -> dict:
    """Resolve a 1-turn class attendance or AHS excused pass, jumping the clock before stamping status effects."""
    sid = int(session_id or 0)
    uid = int(user_id)
    slot = int(session_slot or 0)
    if sid <= 0 or slot not in SESSION_WINDOWS:
        return {"ok": False, "reason": "invalid_session_slot"}

    norm_sub = str(sub_intent or "").strip().lower()
    if norm_sub not in _SUB_INTENT_SPECS:
        return {"ok": False, "reason": "invalid_sub_intent", "sub_intent": norm_sub}
    effort_key, slot_status_val, event_type = _SUB_INTENT_SPECS[norm_sub]
    actor_key = f"player:{uid}"

    with db.UnitOfWork() as conn:
        acad_state = db.get_academic_state(sid, conn=conn)
        if acad_state is None or int(acad_state.get("is_active", 0) or 0) == 0:
            return {"ok": False, "reason": "academic_inactive"}
        if int(acad_state.get("permanent_school_break") or 0) == 1:
            return {"ok": False, "reason": "permanent_school_break"}

        cal = _resolve_calendar_context(sid, acad_state=acad_state)
        sess = cal["session"]
        scenario_key = cal["scenario_key"]
        origin_mode = cal["origin_mode"]
        if not is_student_academic_session(scenario_key, origin_mode):
            return {"ok": False, "reason": "not_eligible"}

        current_day = cal["current_day"]
        day_of_season = cal["day_of_season"]
        cal_year = cal["year"]
        season = cal["season"]
        season_length = cal["season_length"]
        year = int(acad_state.get("school_year_number") or cal_year or 1)
        term = cal["term"]
        reg_days = cal["regular_days_in_term"]
        cur_min = int(sess.get("current_minute") if sess.get("current_minute") is not None else 480)
        min_of_day = cur_min % 1440
        consec_awake = int(sess.get("consecutive_days_awake") or 0)

        if not is_regular_school_day(
            cal_year,
            season,
            day_of_season,
            season_length,
            scenario_key=scenario_key,
            permanent_school_break=False,
        ):
            return {"ok": False, "reason": "not_school_day"}

        stu = db.get_academic_student(sid, actor_key, conn=conn)
        cur_slot_status = _student_slot_status(stu, current_day, slot)
        if cur_slot_status != "pending":
            return {
                "ok": False,
                "reason": "slot_already_resolved",
                "slot_status": cur_slot_status,
            }

        early_arrival, bell_start, late_cutoff, session_end = SESSION_WINDOWS[slot]
        is_medical_excuse = effort_key == "medical_excuse"
        window_end = session_end if is_medical_excuse else late_cutoff
        if min_of_day < early_arrival or min_of_day > window_end:
            return {
                "ok": False,
                "reason": "outside_session_window",
                "session_slot": slot,
                "current_minute": min_of_day,
            }

        excused_cap = _excused_pass_cap(scenario_key, origin_mode)
        excused_used = int((stu or {}).get("excused_passes_used_term") or 0)
        new_excused_used = excused_used
        if effort_key == "excused":
            if excused_cap <= 0:
                return {
                    "ok": False,
                    "reason": "excused_pass_unavailable",
                    "excused_passes_left": 0,
                }
            if excused_used >= excused_cap:
                return {
                    "ok": False,
                    "reason": "no_excused_passes_left",
                    "excused_passes_left": 0,
                }
            new_excused_used = excused_used + 1
        excused_passes_left = max(0, excused_cap - new_excused_used)

        needs_travel = _compute_needs_travel(sid, sess, scenario_key)
        has_crackdown = _has_conduct_crackdown_scar(sid, sess)
        is_excused = effort_key in ("excused", "medical_excuse")

        if is_medical_excuse:
            is_late = False
            late_deduction = 0.0
            points_delta = float(EFFORT_POINTS["medical_excuse"])
        elif is_excused:
            is_late = False
            late_deduction = 0.0
            points_delta = float(EFFORT_POINTS["excused"])
        else:
            is_late = (
                min_of_day > RUSH_LATE_THRESHOLD[slot]
                if needs_travel
                else min_of_day > bell_start
            )
            if is_late:
                late_deduction = LATE_PENALTY * 1.5 if has_crackdown else LATE_PENALTY
            else:
                late_deduction = 0.0
            points_delta = round(float(EFFORT_POINTS[effort_key]) - late_deduction, 4)

        slot_info = resolve_class_slot(sid, term, day_of_season, slot)
        target_location = str(sess.get("current_location") or "") if is_excused else slot_info["room_name"]
        new_minute = cur_min if is_medical_excuse else max(min_of_day, int(session_end))

        # Review Focus #2: Advance session clock FIRST, THEN stamp status effects at `new_minute`.
        if not is_medical_excuse:
            db.update_session_time(sid, current_day, new_minute, consec_awake)
        if not is_excused:
            target_node_id = _resolve_room_node_id(sid, target_location)
            db.update_session(
                sid,
                current_location=target_location,
                current_node_id=target_node_id,
            )
            if sess.get("dialogue_partner"):
                db.update_session_dialogue_partner(sid, None)

        char = db.get_character(uid, session_id=sid)
        existing_effects = _parse_character_effects(char)
        status_applied: Optional[Dict[str, Any]] = None
        hp_mp_restore_pct = 0.0
        hp_delta = 0
        mp_delta = 0
        now_abs_minute = ((max(1, int(current_day)) - 1) * 1440) + (int(new_minute) % 1440)
        if not is_excused and effort_key in ("extra", "daydream"):
            shield_res = (
                consume_study_fatigue_shield(existing_effects)
                if effort_key == "extra"
                else {"absorbed": False, "drink_name": None, "status_effects": existing_effects}
            )
            if shield_res["absorbed"]:
                if char is not None and char.get("id"):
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
                from mechanics.attributes import evaluate_attribute_passives
                from mechanics.combat.attributes import compute_effective_special_modifiers

                _att_eq_items: List[Dict[str, Any]] = []
                if char is not None:
                    try:
                        _att_eq_map = db.get_equipment(uid, char=char, session_id=sid) or {}
                        _att_eq_items = [v for v in _att_eq_map.values() if isinstance(v, dict)]
                    except sqlite3.OperationalError:
                        _att_eq_items = []
                _att_spec = compute_effective_special_modifiers(char or {}, _att_eq_items)
                _att_eff = _att_spec.get("effective") or {}
                _att_base = (char or {}).get("_base_stats") if isinstance((char or {}).get("_base_stats"), Mapping) else (_att_spec.get("base") or {})
                _att_nc = evaluate_attribute_passives(_att_eff, _att_base, actor_role="player", is_non_combat=True)["non_combat_mods"]
                _att_sf_dur_mult = float(_att_nc.get("study_fatigue_duration_mult", 1.0))
                _att_burnout_immune = bool(_att_nc.get("study_fatigue_burnout_immune"))
                _att_sf_cap_raw = int(_att_nc.get("study_fatigue_penalty_cap", -10))
                _att_sf_cap: Optional[int] = _att_sf_cap_raw if _att_sf_cap_raw > -10 else None
                status_res = apply_classroom_effort_status(
                    existing_effects,
                    effort_key,
                    now_minute=now_abs_minute,
                    duration_mult=_att_sf_dur_mult,
                    burnout_immune=_att_burnout_immune,
                )
                applied_tag = status_res.get("applied_tag")
                hp_mp_restore_pct = float(status_res.get("hp_mp_restore_pct") or 0.0)
                if char is not None and char.get("id"):
                    db.set_status_effects(
                        uid,
                        status_res["status_effects"],
                        session_id=sid,
                        character_id=int(char["id"]),
                    )
                    if hp_mp_restore_pct > 0.0:
                        hp_delta = int(round(int(char.get("max_hp") or 0) * hp_mp_restore_pct))
                        mp_delta = int(round(int(char.get("max_mp") or 0) * hp_mp_restore_pct))
                        if hp_delta or mp_delta:
                            db.apply_hp_mp_delta(
                                uid,
                                hp_delta=hp_delta,
                                mp_delta=mp_delta,
                                session_id=sid,
                                character_id=int(char["id"]),
                                char=char,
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
                    eq_items_study: List[Dict[str, Any]] = list(_att_eq_items)
                    eff_fatigue_pct = (
                        get_status_check_bonus_pct(
                            status_res["status_effects"],
                            "PER",
                            equipped_items=eq_items_study,
                            end_study_fatigue_cap=_att_sf_cap,
                        )
                        if str(applied_tag).strip().lower() == "study fatigue"
                        else 0
                    )
                    status_applied = {
                        "name": applied_tag,
                        "applied_at_minute": inst_meta.get("applied_at_minute", now_abs_minute),
                        "expires_at_minute": inst_meta.get("expires_at_minute"),
                        "duration_type": applied_inst.get("duration_type"),
                        "remaining_duration": applied_inst.get("remaining_duration"),
                        "hp_mp_restore_pct": hp_mp_restore_pct,
                        "cleared_fatigued": bool(status_res.get("cleared_fatigued")),
                        "study_focus_active": bool(eff_fatigue_pct > -10 and str(applied_tag).strip().lower() == "study fatigue"),
                        "effective_study_fatigue_pct": eff_fatigue_pct,
                        "instance": dict(applied_inst) if isinstance(applied_inst, Mapping) else {},
                    }

        xp_gained = int(ACADEMIC_XP.get(effort_key, 0))
        levels_gained: List[Any] = []
        if xp_gained > 0 and char is not None:
            levels_gained = db.add_xp(uid, xp_gained, session_id=sid) or []

        homeroom_classmates = _ensure_homeroom_classmates(sid, scenario_key)
        if is_excused:
            seated_party_npcs: List[Dict[str, Any]] = []
            parked_party_npcs: List[Dict[str, Any]] = []
            dialogue_exit = False
        else:
            seated_party_npcs, parked_party_npcs = _partition_party_npcs(
                sid,
                homeroom_classmates,
                waiting_until_minute=new_minute,
            )
            dialogue_exit = True

        term_scores = _parse_json_dict((stu or {}).get("term_scores_json"))
        term_key = str(term)
        term_bucket = dict(term_scores.get(term_key) or {}) if isinstance(term_scores.get(term_key), Mapping) else {}
        new_att_pts = round(float(term_bucket.get("attendance_pts") or 0.0) + points_delta, 4)
        study_pts = float(term_bucket.get("study_pts") if "study_pts" in term_bucket else ((stu or {}).get("study_points_term") or 0.0))
        exam_raw = term_bucket.get("exam_score")
        term_eval = compute_term_score(
            new_att_pts,
            study_pts,
            float(exam_raw) if exam_raw is not None else None,
            reg_days,
        )
        term_bucket["attendance_pts"] = new_att_pts
        term_bucket["study_pts"] = study_pts
        term_bucket["class_pct"] = term_eval["class_pct"]
        term_bucket["study_pct"] = term_eval["study_pct"]
        term_bucket["final_term_score"] = term_eval["final_term_score"]
        term_bucket["grade_letter"] = term_eval["grade_letter"]
        term_scores[term_key] = term_bucket

        att_stats = _parse_json_dict((stu or {}).get("attendance_stats_json"))
        att_stats[event_type] = int(att_stats.get(event_type) or 0) + 1
        if is_late:
            att_stats["late"] = int(att_stats.get("late") or 0) + 1

        stu_upsert_kwargs: Dict[str, Any] = {
            "user_id": uid,
            "term_scores": term_scores,
            "attendance_stats": att_stats,
            "today_day": current_day,
            "excused_passes_used_term": new_excused_used,
            "updated_turn": int(turn_number),
            "conn": conn,
        }
        if stu is None or int(stu.get("today_day") or 1) < current_day:
            stu_upsert_kwargs["session1_status"] = "pending"
            stu_upsert_kwargs["session2_status"] = "pending"
            stu_upsert_kwargs["extra_effort_today"] = 0
            stu_upsert_kwargs["studied_today"] = 0
        if slot == 1:
            stu_upsert_kwargs["session1_status"] = slot_status_val
        else:
            stu_upsert_kwargs["session2_status"] = slot_status_val
        if effort_key == "extra":
            stu_upsert_kwargs["extra_effort_today"] = 1

        updated_stu = db.upsert_academic_student(sid, actor_key, **stu_upsert_kwargs)

        updated_state = db.upsert_academic_state(
            sid,
            school_year_number=year,
            current_term=term,
            today_day=current_day,
            updated_turn=int(turn_number),
            conn=conn,
        )

        rank_res = recompute_ranks_and_honor_rewards(
            sid,
            turn_number=int(turn_number),
            is_fast_forward=False,
            grant_honor_gold=True,
        )

        db.append_academic_event(
            sid,
            actor_key,
            term,
            current_day,
            slot,
            event_type,
            points_delta=points_delta,
            is_late=int(is_late),
            metadata={
                "sub_intent": norm_sub,
                "effort": effort_key,
                "subject": slot_info["subject"],
                "teacher_name": slot_info["teacher_name"],
                "room_name": target_location,
                "needs_travel": needs_travel,
                "conduct_crackdown": has_crackdown,
                "late_penalty": late_deduction,
                "xp_gained": xp_gained,
                "prev_minute": cur_min,
                "new_minute": new_minute,
                "status_applied_tag": status_applied.get("name") if status_applied else None,
                "expires_at_minute": status_applied.get("expires_at_minute") if status_applied else None,
                "shield_absorbed_by": status_applied.get("absorbed_by") if status_applied else None,
                "excused_passes_left": excused_passes_left,
                "school_year_number": year,
                "student_snapshot": updated_stu,
                "state_snapshot": updated_state,
                "ranks_snapshot": rank_res["ranks"],
            },
            turn_number=int(turn_number),
            conn=conn,
        )

    return {
        "ok": True,
        "actor_key": actor_key,
        "session_slot": slot,
        "term": term,
        "day": current_day,
        "sub_intent": norm_sub,
        "effort": effort_key,
        "slot_status": slot_status_val,
        "subject": slot_info["subject"],
        "teacher_name": slot_info["teacher_name"],
        "teacher_contact_id": slot_info["teacher_contact_id"],
        "room_name": slot_info["room_name"],
        "target_location": target_location,
        "needs_travel": needs_travel,
        "is_late": is_late,
        "late_penalty": late_deduction,
        "conduct_crackdown": has_crackdown,
        "points_delta": points_delta,
        "xp_gained": xp_gained,
        "levels_gained": levels_gained,
        "prev_minute": cur_min,
        "new_minute": new_minute,
        "status_applied": status_applied,
        "hp_mp_restore_pct": hp_mp_restore_pct,
        "hp_delta": hp_delta,
        "mp_delta": mp_delta,
        "dialogue_exit": dialogue_exit,
        "seated_party_npcs": seated_party_npcs,
        "parked_party_npcs": parked_party_npcs,
        "excused_passes_left": excused_passes_left,
        "term_score": term_eval,
        "ranks": rank_res["ranks"],
        "student": updated_stu,
    }


def detect_and_apply_missed_sessions(
    session_id: int,
    prev_day: int,
    prev_minute: int,
    new_day: int,
    new_minute: int,
    turn_number: int,
    in_combat: bool = False,
    skip_actor_keys: set[str] | None = None,
) -> dict:
    """Sweep crossed regular-class deadlines (`510` / `810`), waiving in combat and penalizing skips otherwise."""
    sid = int(session_id or 0)
    p_day = max(1, int(prev_day or 1))
    n_day = max(1, int(new_day or 1))
    p_min = int(prev_minute if prev_minute is not None else 0)
    n_min = int(new_minute if new_minute is not None else 0)
    empty_res: Dict[str, Any] = {
        "ok": True,
        "skipped": [],
        "waived": [],
        "notices": [],
        "conduct_crackdown": False,
        "ranks": [],
        "finalized_exams": [],
    }
    if sid <= 0 or n_day < p_day or (n_day == p_day and n_min <= p_min):
        return empty_res

    with db.UnitOfWork() as conn:
        acad_state = db.get_academic_state(sid, conn=conn)
        if acad_state is None or int(acad_state.get("is_active", 0) or 0) == 0:
            return empty_res
        if int(acad_state.get("permanent_school_break") or 0) == 1:
            return empty_res

        sess = db.get_session_meta(sid) or {}
        scenario_key = str(sess.get("scenario") or "high_school_drama")
        origin_mode = _resolve_origin_mode(sess)
        if not is_student_academic_session(scenario_key, origin_mode):
            return empty_res

        students = db.list_academic_students(sid, conn=conn)
        if not students:
            return empty_res

        cal_state = _parse_json_dict(
            sess.get("calendar_state") if sess.get("calendar_state") is not None else sess.get("calendar_state_json")
        )
        season_length = int(sess.get("season_length") or cal_state.get("season_length") or 21)
        if cal_state.get("season_length"):
            season_length = int(cal_state["season_length"])

        has_crackdown = _has_conduct_crackdown_scar(sid, sess)
        skip_penalty = float(EFFORT_POINTS["skipped_crackdown"] if has_crackdown else EFFORT_POINTS["skipped"])
        skip_event_type = "skipped_crackdown" if has_crackdown else "skipped"
        excluded_keys = set(skip_actor_keys or ())

        def _build_stu_cache(raw_students: Sequence[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
            cache: Dict[str, Dict[str, Any]] = {}
            for s_row in raw_students:
                s_akey = str(s_row.get("actor_key") or "").strip()
                if not s_akey:
                    continue
                cache[s_akey] = {
                    "stu_day": int(s_row.get("today_day") or 1),
                    "term_scores": _parse_json_dict(s_row.get("term_scores_json")),
                    "att_stats": _parse_json_dict(s_row.get("attendance_stats_json")),
                    "s1_status": str(s_row.get("session1_status") or "pending").strip().lower() or "pending",
                    "s2_status": str(s_row.get("session2_status") or "pending").strip().lower() or "pending",
                    "extra_today": int(s_row.get("extra_effort_today") or 0),
                    "studied_today": int(s_row.get("studied_today") or 0),
                    "study_pts_term": float(s_row.get("study_points_term") or 0.0),
                }
            return cache

        def _flush_pending_events(ev_list: List[Dict[str, Any]], *, attach_tail: bool = False, state_snap: Any = None, ranks_snap: Any = None) -> None:
            for idx, ev in enumerate(ev_list):
                meta = dict(ev["metadata"])
                if attach_tail and idx == len(ev_list) - 1:
                    meta["state_snapshot"] = state_snap
                    meta["ranks_snapshot"] = ranks_snap
                db.append_academic_event(
                    sid,
                    ev["actor_key"],
                    ev["term"],
                    ev["day_number"],
                    ev["session_slot"],
                    ev["event_type"],
                    points_delta=ev["points_delta"],
                    is_late=0,
                    metadata=meta,
                    turn_number=int(turn_number),
                    conn=conn,
                )
            ev_list.clear()

        end_cal = _resolve_calendar_for_day(n_day, season_length, cal_state)
        end_term = get_term_for_season(str(end_cal["season"]))
        end_year = int(acad_state.get("school_year_number") or end_cal["year"] or 1)

        stu_cache = _build_stu_cache(students)
        skipped_list: List[Dict[str, Any]] = []
        waived_list: List[Dict[str, Any]] = []
        notices: List[Dict[str, Any]] = []
        pending_events: List[Dict[str, Any]] = []
        finalized_exams: List[Dict[str, Any]] = []
        ranks_out: List[Dict[str, Any]] = []
        any_mutated = False
        events_flushed_any = False

        # Process crossed regular class windows and exam days strictly in chronological day order
        # so Term T exams finalize and reset `study_points_term` BEFORE Term T+1 windows are swept.
        from .exams import finalize_missed_exam_day

        for day_num in range(p_day, n_day + 1):
            cal_d = _resolve_calendar_for_day(day_num, season_length, cal_state)
            d_year = int(cal_d["year"])
            d_season = str(cal_d["season"])
            d_dos = int(cal_d["day_of_season"])
            d_slen = int(cal_d["season_length"])
            d_term = get_term_for_season(d_season)

            if is_term_exam_day(
                d_year,
                d_season,
                d_dos,
                d_slen,
                scenario_key=scenario_key,
                permanent_school_break=False,
            ):
                if (day_num < n_day or (day_num == n_day and n_min > SESSION_WINDOWS[2][2])) and not in_combat:
                    all_student_keys = set(stu_cache.keys())
                    all_covered_same_day = bool(all_student_keys) and all_student_keys.issubset(excluded_keys)
                    if day_num == n_day and all_covered_same_day:
                        continue
                    if pending_events:
                        _flush_pending_events(pending_events)
                        events_flushed_any = True
                    if any_mutated or day_num > int(acad_state.get("today_day") or 1):
                        acad_state = db.upsert_academic_state(
                            sid,
                            school_year_number=int(acad_state.get("school_year_number") or d_year or 1),
                            current_term=max(int(acad_state.get("current_term") or 1), d_term),
                            today_day=max(int(acad_state.get("today_day") or 1), day_num),
                            updated_turn=int(turn_number),
                            conn=conn,
                        )
                    ex_res = finalize_missed_exam_day(sid, d_term, day_num, int(turn_number))
                    if ex_res.get("ok") and not ex_res.get("already_finalized"):
                        finalized_exams.append(ex_res)
                        ranks_out = ex_res.get("ranks") or ranks_out
                        notices.append(
                            {
                                "actor_key": "homeroom",
                                "day": day_num,
                                "term": d_term,
                                "status": "missed_exam_finalized",
                                "trigger_epilogue": bool(ex_res.get("trigger_epilogue")),
                            }
                        )
                    students = db.list_academic_students(sid, conn=conn)
                    acad_state = db.get_academic_state(sid, conn=conn) or acad_state
                    stu_cache = _build_stu_cache(students)
                continue

            if not is_regular_school_day(
                d_year,
                d_season,
                d_dos,
                d_slen,
                scenario_key=scenario_key,
                permanent_school_break=False,
            ):
                continue

            d_reg_days = max(1, count_regular_days_in_term(d_year, d_season, d_slen, scenario_key=scenario_key))
            cur_acad_term = int(acad_state.get("current_term") or 1)
            for slot in (1, 2):
                cutoff = SESSION_WINDOWS[slot][2]
                after_prev = (day_num > p_day) or (p_min <= cutoff)
                past_cutoff = (day_num < n_day) or (n_min > cutoff)
                if not (after_prev and past_cutoff):
                    continue
                for akey, st in stu_cache.items():
                    if akey in excluded_keys:
                        continue
                    if day_num < st["stu_day"]:
                        continue
                    if day_num > st["stu_day"]:
                        st["stu_day"] = day_num
                        st["s1_status"] = "pending"
                        st["s2_status"] = "pending"
                        st["extra_today"] = 0
                        st["studied_today"] = 0

                    cur_status = st["s1_status"] if slot == 1 else st["s2_status"]
                    if cur_status != "pending":
                        continue

                    if in_combat:
                        if slot == 1:
                            st["s1_status"] = "waived"
                        else:
                            st["s2_status"] = "waived"
                        ev_type = "combat_waived"
                        delta = 0.0
                        item_record = {
                            "actor_key": akey,
                            "day": day_num,
                            "session_slot": slot,
                            "term": d_term,
                            "status": "waived",
                            "points_delta": 0.0,
                            "reason": "in_combat",
                        }
                        waived_list.append(item_record)
                    else:
                        if slot == 1:
                            st["s1_status"] = "skipped"
                        else:
                            st["s2_status"] = "skipped"
                        ev_type = skip_event_type
                        delta = skip_penalty
                        t_key = str(d_term)
                        t_bucket = (
                            dict(st["term_scores"].get(t_key) or {})
                            if isinstance(st["term_scores"].get(t_key), Mapping)
                            else {}
                        )
                        new_att = round(float(t_bucket.get("attendance_pts") or 0.0) + delta, 4)
                        t_study = float(
                            t_bucket.get("study_pts")
                            if "study_pts" in t_bucket
                            else (st["study_pts_term"] if d_term == cur_acad_term else 0.0)
                        )
                        t_exam = t_bucket.get("exam_score")
                        t_eval = compute_term_score(
                            new_att,
                            t_study,
                            float(t_exam) if t_exam is not None else None,
                            d_reg_days,
                        )
                        t_bucket["attendance_pts"] = new_att
                        t_bucket["study_pts"] = t_study
                        t_bucket["class_pct"] = t_eval["class_pct"]
                        t_bucket["study_pct"] = t_eval["study_pct"]
                        t_bucket["final_term_score"] = t_eval["final_term_score"]
                        t_bucket["grade_letter"] = t_eval["grade_letter"]
                        st["term_scores"][t_key] = t_bucket
                        st["att_stats"][skip_event_type] = int(st["att_stats"].get(skip_event_type) or 0) + 1
                        item_record = {
                            "actor_key": akey,
                            "day": day_num,
                            "session_slot": slot,
                            "term": d_term,
                            "status": "skipped",
                            "points_delta": delta,
                            "conduct_crackdown": has_crackdown,
                        }
                        skipped_list.append(item_record)

                    notices.append(dict(item_record))
                    any_mutated = True
                    updated_stu = db.upsert_academic_student(
                        sid,
                        akey,
                        term_scores=st["term_scores"],
                        attendance_stats=st["att_stats"],
                        today_day=st["stu_day"],
                        session1_status=st["s1_status"],
                        session2_status=st["s2_status"],
                        extra_effort_today=st["extra_today"],
                        studied_today=st["studied_today"],
                        updated_turn=int(turn_number),
                        conn=conn,
                    )
                    pending_events.append(
                        {
                            "actor_key": akey,
                            "term": d_term,
                            "day_number": day_num,
                            "session_slot": slot,
                            "event_type": ev_type,
                            "points_delta": delta,
                            "metadata": {
                                "conduct_crackdown": has_crackdown,
                                "in_combat": bool(in_combat),
                                "school_year_number": d_year,
                                "student_snapshot": updated_stu,
                            },
                        }
                    )

        for akey, st in stu_cache.items():
            if akey in excluded_keys:
                continue
            if n_day > st["stu_day"]:
                st["stu_day"] = n_day
                st["s1_status"] = "pending"
                st["s2_status"] = "pending"
                st["extra_today"] = 0
                st["studied_today"] = 0
                any_mutated = True
                updated_stu = db.upsert_academic_student(
                    sid,
                    akey,
                    today_day=st["stu_day"],
                    session1_status=st["s1_status"],
                    session2_status=st["s2_status"],
                    extra_effort_today=st["extra_today"],
                    studied_today=st["studied_today"],
                    updated_turn=int(turn_number),
                    conn=conn,
                )
                pending_events.append(
                    {
                        "actor_key": akey,
                        "term": end_term,
                        "day_number": n_day,
                        "session_slot": 0,
                        "event_type": "day_advance",
                        "points_delta": 0.0,
                        "metadata": {
                            "school_year_number": end_year,
                            "student_snapshot": updated_stu,
                        },
                    }
                )

        updated_state = acad_state
        if any_mutated or n_day > p_day:
            preserved_term = max(int(acad_state.get("current_term") or 1), end_term)
            updated_state = db.upsert_academic_state(
                sid,
                school_year_number=end_year,
                current_term=preserved_term,
                today_day=max(int(acad_state.get("today_day") or 1), n_day),
                updated_turn=int(turn_number),
                conn=conn,
            )
            rank_res = recompute_ranks_and_honor_rewards(
                sid,
                turn_number=int(turn_number),
                is_fast_forward=False,
                grant_honor_gold=True,
            )
            ranks_out = rank_res["ranks"]

        if pending_events:
            _flush_pending_events(pending_events, attach_tail=True, state_snap=updated_state, ranks_snap=ranks_out)
        elif (any_mutated or n_day > p_day) and not events_flushed_any and not finalized_exams:
            db.append_academic_event(
                sid,
                "homeroom",
                end_term,
                n_day,
                0,
                "day_advance",
                points_delta=0.0,
                is_late=0,
                metadata={
                    "school_year_number": end_year,
                    "state_snapshot": updated_state,
                    "ranks_snapshot": ranks_out,
                },
                turn_number=int(turn_number),
                conn=conn,
            )

    return {
        "ok": True,
        "skipped": skipped_list,
        "waived": waived_list,
        "notices": notices,
        "conduct_crackdown": has_crackdown,
        "ranks": ranks_out,
        "finalized_exams": finalized_exams,
    }


def file_medical_excuse_for_extraction(
    session_id: int,
    user_id: int,
    *,
    current_day: int | None = None,
    current_minute: int | None = None,
    turn_number: int = 0,
    session: Mapping[str, Any] | None = None,
    persist_db: bool = True,
) -> dict[str, Any]:
    """File a pass-exempt neutral (`0.0` pts) medical excuse on school-hours `defeat_extracted`.

    Supports both `high_school_drama` (0 excused pass cap) and `anomalous_high` without
    consuming `EXCUSED_PASSES_*_TERM`. Performs zero DB writes when `persist_db=False`.
    """
    sid = int(session_id or 0)
    uid = int(user_id or 0)
    if sid <= 0 or uid <= 0:
        return {"filed": False, "eligible": False, "reason": "invalid_ids", "points_delta": 0.0}

    sess_meta = dict(session) if isinstance(session, Mapping) else (db.get_session_meta(sid) or {})
    scenario_key = str(sess_meta.get("scenario") or "").strip().lower()
    if scenario_key not in ("high_school_drama", "anomalous_high") and not is_anomalous_high_school_scenario(scenario_key):
        return {"filed": False, "eligible": False, "reason": "not_school_scenario", "points_delta": 0.0}
    origin_mode = _resolve_origin_mode(sess_meta)
    if not is_student_academic_session(scenario_key, origin_mode):
        return {"filed": False, "eligible": False, "reason": "not_student_session", "points_delta": 0.0}

    acad_state = db.get_academic_state(sid)
    if acad_state is None or int(acad_state.get("is_active", 0) or 0) == 0:
        return {"filed": False, "eligible": False, "reason": "academic_inactive", "points_delta": 0.0}
    if int(acad_state.get("permanent_school_break") or 0) == 1:
        return {"filed": False, "eligible": False, "reason": "permanent_school_break", "points_delta": 0.0}

    cal = _resolve_calendar_context(sid, session=sess_meta, acad_state=acad_state)
    eff_day = max(1, int(current_day if current_day is not None else cal["current_day"]))
    cal_date = _resolve_calendar_for_day(eff_day, cal["season_length"], cal["calendar_state"])
    if not is_regular_school_day(
        int(cal_date["year"]),
        str(cal_date["season"]),
        int(cal_date["day_of_season"]),
        int(cal_date["season_length"]),
        scenario_key=scenario_key,
        permanent_school_break=False,
    ):
        return {"filed": False, "eligible": False, "reason": "not_school_day", "points_delta": 0.0}

    eff_min = int(
        current_minute
        if current_minute is not None
        else (sess_meta.get("current_minute") if sess_meta.get("current_minute") is not None else 0)
    ) % 1440
    matched_slot: Optional[int] = None
    for slot in (1, 2):
        early_arrival, _bell_start, _late_cutoff, session_end = SESSION_WINDOWS[slot]
        if early_arrival <= eff_min <= session_end:
            matched_slot = slot
            break
    if matched_slot is None:
        return {"filed": False, "eligible": False, "reason": "outside_school_hours", "points_delta": 0.0}

    actor_key = f"player:{uid}"
    stu = db.get_academic_student(sid, actor_key)
    cur_slot_status = _student_slot_status(stu, eff_day, matched_slot)
    if cur_slot_status == "excused":
        return {
            "filed": True,
            "eligible": True,
            "already_excused": True,
            "session_slot": matched_slot,
            "points_delta": 0.0,
            "pass_exempt": True,
        }
    if cur_slot_status != "pending":
        return {
            "filed": False,
            "eligible": False,
            "reason": "slot_already_resolved",
            "slot_status": cur_slot_status,
            "session_slot": matched_slot,
            "points_delta": 0.0,
        }

    if not persist_db:
        return {
            "filed": False,
            "eligible": True,
            "dry_run": True,
            "session_slot": matched_slot,
            "points_delta": float(EFFORT_POINTS["medical_excuse"]),
            "pass_exempt": True,
        }

    # Resolve inside UnitOfWork using the pre-extraction school day & minute (without shifting session clock).
    prev_day_db, prev_min_db, prev_awake_db = db.get_session_time(sid)
    res_meta: Dict[str, Any]
    try:
        db.update_session_time(sid, eff_day, eff_min, prev_awake_db)
        res_meta = resolve_attend_class(
            sid,
            uid,
            "medical_excuse",
            matched_slot,
            int(turn_number),
        )
    finally:
        db.update_session_time(sid, prev_day_db, prev_min_db, prev_awake_db)

    if res_meta.get("ok"):
        return {
            "filed": True,
            "eligible": True,
            "session_slot": matched_slot,
            "points_delta": float(EFFORT_POINTS["medical_excuse"]),
            "pass_exempt": True,
            "term": int(res_meta.get("term") or cal["term"]),
            "day": eff_day,
        }
    return {
        "filed": False,
        "eligible": False,
        "reason": str(res_meta.get("reason") or "failed"),
        "session_slot": matched_slot,
        "points_delta": 0.0,
    }


__all__ = [
    "initialize_academic_session",
    "build_school_class_prompt",
    "build_academics_hud",
    "build_academic_main_sub_objectives",
    "resolve_player_homeroom_location",
    "resolve_attend_class",
    "detect_and_apply_missed_sessions",
    "file_medical_excuse_for_extraction",
]
