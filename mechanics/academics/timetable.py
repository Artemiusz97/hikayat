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


def _match_faculty_role(role_text: str, target_role: str) -> bool:
    r_low = str(role_text or "").strip().lower()
    t_low = target_role.strip().lower()
    if not r_low:
        return False
    if r_low == t_low:
        return True
    # Support partial matches (e.g. "Biology Teacher" vs "Biology & Ecology Teacher")
    lead_token = t_low.split("&")[0].replace("teacher", "").replace("head varsity", "").strip()
    return bool(lead_token and lead_token in r_low)


def _extract_contact_role(contact: Mapping[str, Any]) -> str:
    basic = contact.get("basic_info")
    if isinstance(basic, Mapping) and basic.get("role"):
        return str(basic["role"])
    return str(contact.get("role") or "")


def _resolve_faculty_for_role(
    session_id: int,
    faculty_role: str,
) -> Tuple[str, Optional[int]]:
    """Look up live faculty contact/roster name and `contacts.id` without mutating DB state."""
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
        for contact in contacts:
            if _match_faculty_role(_extract_contact_role(contact), faculty_role):
                matched_name = str(contact.get("name") or "").strip()
                raw_id = contact.get("id")
                matched_contact_id = int(raw_id) if raw_id else None
                if matched_name:
                    return matched_name, matched_contact_id

        try:
            roster = db.get_school_roster(sid)
        except sqlite3.OperationalError:
            roster = []
        for entry in roster:
            if _match_faculty_role(str(entry.get("role") or ""), faculty_role):
                matched_name = str(entry.get("name") or "").strip()
                if matched_name:
                    return matched_name, matched_contact_id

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
