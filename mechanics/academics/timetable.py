"""Deterministic high school class timetable and live faculty/room resolution."""
from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Mapping, Optional, Tuple

import db
from mechanics.characters.rosters import school_roster

# Canonical 8-subject rotation: (subject_name, faculty_role, default_campus_room)
TIMETABLE_SUBJECTS: Tuple[Tuple[str, str, str], ...] = (
    ("Mathematics", "Mathematics Teacher", "Homeroom"),
    ("Chemistry", "Chemistry Teacher", "Chemistry & Science Lab"),
    ("History & Civics", "History & Civics Teacher", "Senior Classroom 4-A"),
    ("English Literature", "English Literature Teacher", "School Library"),
    ("Biology", "Biology & Ecology Teacher", "Chemistry & Science Lab"),
    ("Computer Science", "Computer Science & Robotics Teacher", "Chemistry & Science Lab"),
    ("Arts & Music", "Arts & Music Teacher", "Old East Wing Music Room"),
    ("Physical Education", "Head Varsity Athletics Coach", "Main Gymnasium"),
)


_STUDENT_GRADES_LOWER = frozenset({"freshman", "sophomore", "junior", "senior", "student"})


def _is_student_grade(grade_text: Any) -> bool:
    return str(grade_text or "").strip().lower() in _STUDENT_GRADES_LOWER


def _match_faculty_role(role_text: str, target_role: str) -> bool:
    r_low = str(role_text or "").strip().lower()
    t_low = target_role.strip().lower()
    if not r_low:
        return False
    if r_low == t_low:
        return True
    # Support partial matches (e.g. "Biology Teacher" vs "Biology & Ecology Teacher")
    lead_token = t_low.split("&")[0].replace("teacher", "").replace("head varsity", "").strip()
    if lead_token == "arts":
        if "martial arts" in r_low or "fine arts" in r_low:
            return False
        return any(tok in r_low for tok in ("arts & music", "arts teacher", "art teacher", "music teacher"))
    return bool(lead_token and lead_token in r_low)


def _extract_contact_role(contact: Mapping[str, Any]) -> str:
    basic = contact.get("basic_info")
    if isinstance(basic, Mapping) and basic.get("role"):
        return str(basic["role"])
    return str(contact.get("role") or "")


def _is_active_staff_room_faculty(row: Mapping[str, Any]) -> bool:
    status = str(row.get("staff_status") or "active").strip().lower()
    if status != "active":
        return False
    origin = str(row.get("origin") or "").strip().lower()
    return origin != "school_directory"


def _is_legacy_faculty_entry(entry: Mapping[str, Any]) -> bool:
    grade_low = str(entry.get("grade") or "").strip().lower()
    if grade_low == "faculty":
        return True
    role_low = str(entry.get("role") or "").strip().lower()
    return any(tok in role_low for tok in ("teacher", "coach", "principal", "dean", "counselor"))


def _is_legacy_faculty_contact(contact: Mapping[str, Any]) -> bool:
    basic = contact.get("basic_info")
    grade_val = contact.get("grade")
    if isinstance(basic, Mapping):
        if basic.get("grade") is not None and str(basic.get("grade")).strip():
            grade_val = basic.get("grade")
        if _is_student_grade(grade_val):
            return False
        if basic.get("is_faculty"):
            return True
        if str(grade_val or "").strip().lower() == "faculty":
            return True
    elif _is_student_grade(grade_val):
        return False
    role_text = _extract_contact_role(contact)
    return any(_match_faculty_role(role_text, target_role) for _, target_role, _ in TIMETABLE_SUBJECTS)


def _match_staff_room_faculty(
    staff_rows: List[Dict[str, Any]],
    faculty_role: str,
    contact_id_by_npc_id: Mapping[str, int],
    contact_id_by_name: Mapping[str, int],
) -> Tuple[str, Optional[int]]:
    for row in staff_rows:
        if not _is_active_staff_room_faculty(row):
            continue
        basic = row.get("basic_info")
        pub_role = str(basic.get("public_role") or "") if isinstance(basic, Mapping) else ""
        if _match_faculty_role(str(row.get("role") or ""), faculty_role) or (
            pub_role and _match_faculty_role(pub_role, faculty_role)
        ):
            matched_name = str(row.get("name") or "").strip()
            if not matched_name:
                continue
            nid_low = str(row.get("npc_id") or "").strip().lower()
            cid = contact_id_by_npc_id.get(nid_low) or contact_id_by_name.get(matched_name.lower())
            return matched_name, cid
    return "", None


def _resolve_faculty_for_role(
    session_id: int,
    faculty_role: str,
) -> Tuple[str, Optional[int]]:
    """Resolve faculty name and `contacts.id` from `world_roster` first, then legacy `school_directory`."""
    sid = int(session_id or 0)
    matched_name = ""
    matched_contact_id: Optional[int] = None

    if sid > 0:
        try:
            contacts: List[Dict[str, Any]] = db.get_contacts(
                sid,
                resolve_relations=False,
                ensure_scene=False,
            )
        except sqlite3.OperationalError:
            contacts = []
        contact_id_by_npc_id: Dict[str, int] = {}
        contact_id_by_name: Dict[str, int] = {}
        for contact in contacts:
            raw_id = contact.get("id")
            if not raw_id:
                continue
            cid = int(raw_id)
            c_nid = str(contact.get("npc_id") or "").strip().lower()
            c_nm = str(contact.get("name") or "").strip().lower()
            if c_nid:
                contact_id_by_npc_id[c_nid] = cid
            if c_nm:
                contact_id_by_name[c_nm] = cid

        # 1. Query world_roster active loc_staff_room faculty first
        try:
            staff_rows: List[Dict[str, Any]] = db.get_world_roster(
                sid,
                workplace_node_id="loc_staff_room",
                include_legacy_rosters=False,
            )
        except sqlite3.OperationalError:
            staff_rows = []
        active_staff_rows = [r for r in staff_rows if _is_active_staff_room_faculty(r)]
        matched_name, matched_contact_id = _match_staff_room_faculty(
            active_staff_rows,
            faculty_role,
            contact_id_by_npc_id,
            contact_id_by_name,
        )
        if matched_name:
            return matched_name, matched_contact_id

        try:
            roster = db.get_school_roster(sid)
        except sqlite3.OperationalError:
            roster = []
        has_legacy_faculty = any(_is_legacy_faculty_entry(entry) for entry in roster) or any(
            _is_legacy_faculty_contact(contact) for contact in contacts
        )

        # 2. Lazily seed loc_staff_room only when both world_roster and legacy school_directory lack faculty
        if not active_staff_rows and not has_legacy_faculty and not db.is_in_readonly_uow():
            try:
                staff_node = db.get_world_node(sid, "loc_staff_room")
            except sqlite3.OperationalError:
                staff_node = None
            if isinstance(staff_node, Mapping):
                try:
                    sess_meta = db.get_session_meta(sid) or {}
                except sqlite3.OperationalError:
                    sess_meta = {}
                eff_scen = str(sess_meta.get("scenario") or "high_school_drama").strip() or "high_school_drama"
                from mechanics.world import ensure_venue_staff_seeded

                ensure_venue_staff_seeded(
                    sid,
                    "loc_staff_room",
                    scen_key=eff_scen,
                    current_day=1,
                    turn_number=0,
                    session=sess_meta,
                )
                try:
                    reseeded_rows = db.get_world_roster(
                        sid,
                        workplace_node_id="loc_staff_room",
                        include_legacy_rosters=False,
                    )
                except sqlite3.OperationalError:
                    reseeded_rows = []
                matched_name, matched_contact_id = _match_staff_room_faculty(
                    reseeded_rows,
                    faculty_role,
                    contact_id_by_npc_id,
                    contact_id_by_name,
                )
                if matched_name:
                    return matched_name, matched_contact_id

        # 3. Fallback: contacts (legacy contact-only saves), then school_directory (legacy mid-campaign saves)
        for contact in contacts:
            basic_c = contact.get("basic_info")
            c_grade = basic_c.get("grade") if isinstance(basic_c, Mapping) and basic_c.get("grade") else contact.get("grade")
            if _is_student_grade(c_grade):
                continue
            if _match_faculty_role(_extract_contact_role(contact), faculty_role):
                matched_name = str(contact.get("name") or "").strip()
                raw_id = contact.get("id")
                matched_contact_id = int(raw_id) if raw_id else None
                if matched_name:
                    return matched_name, matched_contact_id

        for entry in roster:
            if _is_student_grade(entry.get("grade")):
                continue
            if _match_faculty_role(str(entry.get("role") or ""), faculty_role):
                matched_name = str(entry.get("name") or "").strip()
                if matched_name:
                    c_id = contact_id_by_name.get(matched_name.lower())
                    return matched_name, c_id

    # Pure deterministic fallback from school_roster faculty templates when session roster is absent
    for idx, tmpl in enumerate(school_roster.FACULTY_TEMPLATES):
        if _match_faculty_role(str(tmpl.get("role") or ""), faculty_role):
            gender = str(tmpl.get("gender") or "female")
            prefix = (
                "Dr."
                if "Chemistry" in faculty_role
                else ("Coach" if "Coach" in faculty_role else ("Mr." if gender == "male" else "Ms."))
            )
            return f"{prefix} {faculty_role.split()[0]} Faculty #{idx + 1}", None

    return faculty_role, None


def resolve_class_slot(
    session_id: int,
    term: int,
    day_of_season: int,
    session_slot: int,
) -> Dict[str, Any]:
    """Deterministically resolve `(term, day_of_season, session_slot)` to subject, faculty, and room."""
    safe_term = max(1, int(term or 1))
    safe_day = max(1, int(day_of_season or 1))
    slot_idx = 0 if int(session_slot or 1) <= 1 else 1

    # Stride 2 across 8 subjects guarantees slot 1 != slot 2 on any day and full 8-subject coverage every 4 days
    subj_idx = ((safe_term - 1) * 3 + (safe_day - 1) * 2 + slot_idx) % len(TIMETABLE_SUBJECTS)
    subject, faculty_role, room_name = TIMETABLE_SUBJECTS[subj_idx]
    teacher_name, teacher_contact_id = _resolve_faculty_for_role(session_id, faculty_role)

    return {
        "subject": subject,
        "teacher_name": teacher_name,
        "teacher_contact_id": teacher_contact_id,
        "room_name": room_name,
    }


__all__ = [
    "TIMETABLE_SUBJECTS",
    "resolve_class_slot",
]
