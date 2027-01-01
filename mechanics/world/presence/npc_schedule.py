"""
mechanics/world/presence/npc_schedule.py — Deterministic NPC Daily & Weekend Schedules
=============================================================================
Derives and manages time-of-day and day-of-week (Weekday vs. Weekend) stations
and transitions for NPCs across all genres, with specialized support for High School:

High School NPC Schedule:
  - Wake-Up Time: 07:00 AM (420) | Sleep Time: 10:00 PM (1320)
  - Weekdays (Monday–Friday):
    * 07:00–08:00 (420..479, 'commute'): Students prepare and head to school
      (School Main Gates, Entrance Foyer & Shoe Lockers, Central Courtyard, Homeroom).
    * 08:00–15:00 (480..899, 'morning' / 'lunch' / 'class_afternoon'): Class periods
      and midday lunch break (12:00–13:00). Students attend class and roam around the
      school area; teachers lecture or work in the Staff Room.
    * 15:00–20:00 (900..1199, 'extracurricular'): Extracurricular period. Students do
      club activities (e.g. Auditorium Stage for Theater/Drama Club, Music Room, Fine
      Arts Studio, Student Council Office, Old Storage Room 3-B for Occult Club) and
      jocks/athletes train at sports facilities (Main Gymnasium, Athletic Track &
      Stadium Field, Swimming Pool, Martial Arts Dojo).
    * 20:00–07:00 (1200..1439 & 0..419, 'night'): All students and teachers return home.
  - Weekends (Saturday–Sunday):
    * 07:00–20:00 (420..1199): Students roam freely around the world (Commercial
      District cafes/arcades/stores, Neighborhood Park, Seaside, Mountain Park), while
      some students/athletes hang around the school's unlocked sports facilities or
      club HQs for weekend training and club meetings.
    * 20:00–07:00 (1200..1439 & 0..419): All students and teachers return home.
"""
from __future__ import annotations
from typing import Dict, Any, List, Mapping, Sequence, Tuple, Optional
import hashlib
import json
import re

import db
from .anchor_schedule import (
    _ANCHOR_ORIGINS,
    SHIFT_PROFILES,  # static-check: ignore[unused-import]
    collect_restricted_hobby_node_ids,
    is_npc_on_active_shift,  # static-check: ignore[unused-import]
    resolve_anchor_schedule_nodes,
    select_hobby_roam_node,
)
from ..locations.residences import SHARED_ABSTRACT_RESIDENCE_NODE
from .schedule_blocks import (
    BLOCK_BOUNDARIES,  # static-check: ignore[unused-import]
    SCHEDULE_TIME_BLOCKS,  # static-check: ignore[unused-import]
    get_detailed_npc_time_phase,
    get_time_block_key,
)
from .world_schedule import (
    is_weekend,
    is_high_school_setting,
    is_campus_node_or_location,
    resolve_calendar_schedule_overrides,
)


def _is_school_break_day(
    scen_key: str,
    current_day: int = 1,
    current_minute: Optional[int] = None,
    session_id: Optional[int] = None,
    *,
    calendar_ctx: Any = None,
    active_events: Optional[Sequence[Mapping[str, Any]]] = None,
) -> bool:
    """Return True if today is a weekday where calendar holidays suspend school classes."""
    if not is_high_school_setting(scen_key) or is_weekend(current_day):
        return False
    if calendar_ctx is not None:
        if getattr(calendar_ctx, "is_temporal_stasis", False):
            return False
        return bool(
            getattr(calendar_ctx, "campus_classes_suspended", False)
            and not getattr(calendar_ctx, "unlock_campus_weekend", False)
        )
    safe_min = int(480 if current_minute is None else current_minute) % 1440
    safe_day = int(current_day or 1)
    safe_sid = int(session_id or 0)
    cache_key = ("is_school_break_day", str(scen_key or ""), safe_day, safe_min, safe_sid)
    hit_brk, cached_brk = db.uow_cache_get(cache_key)
    if hit_brk:
        return bool(cached_brk)
    try:
        ovr = resolve_calendar_schedule_overrides(
            scen_key=scen_key,
            current_day=safe_day,
            current_minute=safe_min,
            session_id=safe_sid,
            is_adult_ahs_override=False,
            active_events=active_events,
        )
        res = bool(
            ovr.get("suspend_school_classes")
            and not ovr.get("unlock_campus_weekend")
            and not ovr.get("public_visitor_campus")
        )
        db.uow_cache_set(cache_key, res)
        return res
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return False


def is_schedule_transition_imminent(
    current_minute: int,
    window_minutes: int = 15,
    current_day: int = 1,
    scen_key: str = "high_school_drama",
    *,
    suspend_school_classes: bool = False,
    extended_hours_until_minute: int = 0,
    extended_hours_active: bool = False,
    calendar_ctx: Any = None,
) -> Tuple[bool, str, str, int]:
    """
    Checks if current_minute is within window_minutes prior to a schedule block boundary.
    Returns: (is_imminent, current_block, next_block, minutes_remaining).
    """
    safe_min = int(current_minute or 0) % 1440
    cur_block = get_time_block_key(safe_min)
    weekend = is_weekend(current_day)
    is_hs = is_high_school_setting(scen_key)
    stasis = bool(calendar_ctx is not None and getattr(calendar_ctx, "is_temporal_stasis", False))
    is_break = False if stasis else bool(
        suspend_school_classes
        or (
            calendar_ctx is not None
            and getattr(calendar_ctx, "campus_classes_suspended", False)
            and not getattr(calendar_ctx, "unlock_campus_weekend", False)
        )
    )
    ext_until = 0 if stasis else int(
        extended_hours_until_minute
        or (getattr(calendar_ctx, "extended_hours_until_minute", 0) if calendar_ctx is not None else 0)
        or 0
    )
    ext_active = False if stasis else bool(
        extended_hours_active
        or (
            calendar_ctx is not None
            and (
                getattr(calendar_ctx, "same_day_extended_hours", False)
                or getattr(calendar_ctx, "extended_hours_active_now", False)
            )
        )
    )

    if is_hs and (weekend or is_break):
        active_boundaries = [
            (420, "morning"),
            (720, "lunch"),
            (780, "afternoon"),
            (1020, "evening"),
            (1200, "night"),
        ]
    elif is_hs and not weekend:
        active_boundaries = [
            (420, "commute"),
            (480, "morning"),
            (720, "lunch"),
            (780, "afternoon"),
            (900, "extracurricular"),
            (1020, "evening"),
            (1200, "night"),
        ]
    else:
        active_boundaries = [
            (360, "morning"),
            (720, "lunch"),
            (780, "afternoon"),
            (1020, "evening"),
            (1200, "night"),
        ]

    if _is_anomalous_incursions_setting(scen_key) and not (ext_active and ext_until > 0):
        active_boundaries = list(active_boundaries) + [(1320, "closing")]

    if ext_active and ext_until > 0:
        eff_ext_boundary = ext_until % 1440
        active_boundaries = [
            (eff_ext_boundary, "night") if b_min == 1200 and b_name == "night" else (b_min, b_name)
            for b_min, b_name in active_boundaries
        ]

    for boundary_min, next_block in active_boundaries:
        diff = (boundary_min - safe_min) % 1440
        if 0 < diff <= window_minutes:
            return True, cur_block, next_block, diff

    return False, cur_block, "", 0


def detect_schedule_boundary_crossed(
    old_day: int,
    old_minute: int,
    new_day: int,
    new_minute: int,
    scen_key: str = "high_school_drama",
    *,
    old_suspend_school_classes: bool = False,
    new_suspend_school_classes: bool = False,
    calendar_ctx: Any = None,
    old_calendar_ctx: Any = None,
) -> Dict[str, Any]:
    """
    Deterministically detects if advancing the clock from (old_day, old_minute)
    to (new_day, new_minute) crossed a schedule phase or time-block boundary.

    Returns:
      {
        "crossed": bool,
        "old_phase": str,
        "new_phase": str,
        "old_block": str,
        "new_block": str,
        "day_changed": bool,
        "transition_label": str,
      }
    """
    old_d = int(old_day or 1)
    new_d = int(new_day or old_d)
    old_m = int(old_minute or 480) % 1440
    new_m = int(new_minute or old_m) % 1440

    eff_old_ctx = old_calendar_ctx if old_calendar_ctx is not None else calendar_ctx
    old_stasis = bool(eff_old_ctx is not None and getattr(eff_old_ctx, "is_temporal_stasis", False))
    new_stasis = bool(calendar_ctx is not None and getattr(calendar_ctx, "is_temporal_stasis", False))

    old_brk = False if old_stasis else bool(
        old_suspend_school_classes
        or (
            eff_old_ctx is not None
            and getattr(eff_old_ctx, "campus_classes_suspended", False)
            and not getattr(eff_old_ctx, "unlock_campus_weekend", False)
        )
    )
    new_brk = False if new_stasis else bool(
        new_suspend_school_classes
        or (
            calendar_ctx is not None
            and getattr(calendar_ctx, "campus_classes_suspended", False)
            and not getattr(calendar_ctx, "unlock_campus_weekend", False)
        )
    )

    old_phase = get_detailed_npc_time_phase(
        old_m, current_day=old_d, scen_key=scen_key, suspend_school_classes=old_brk
    )
    new_phase = get_detailed_npc_time_phase(
        new_m, current_day=new_d, scen_key=scen_key, suspend_school_classes=new_brk
    )
    old_block = get_time_block_key(old_m)
    new_block = get_time_block_key(new_m)

    ext_until = 0 if new_stasis else int(
        (getattr(calendar_ctx, "extended_hours_until_minute", 0) if calendar_ctx is not None else 0) or 0
    )
    new_ext_active = False if new_stasis else bool(
        calendar_ctx is not None
        and (
            getattr(calendar_ctx, "extended_hours_active_now", False)
            or getattr(calendar_ctx, "same_day_extended_hours", False)
        )
    )
    old_ext_active = False if old_stasis else bool(
        eff_old_ctx is not None
        and (
            getattr(eff_old_ctx, "extended_hours_active_now", False)
            or getattr(eff_old_ctx, "same_day_extended_hours", False)
        )
    )
    if new_ext_active and ext_until > 0:
        if old_ext_active and ((old_m >= 1020) or (old_m < ext_until)):
            if old_phase == "night":
                old_phase = "evening"
            if old_block == "night":
                old_block = "evening"
        if (new_m >= 1200) or (new_m < ext_until):
            new_phase = "evening"
            new_block = "evening"

    day_changed = (new_d != old_d)
    suppressed_midnight_day_flip = bool(
        day_changed
        and new_d == old_d + 1
        and new_ext_active
        and getattr(calendar_ctx, "post_midnight_extended", False)
        and ext_until > 0
        and old_m >= 1200
        and new_m < ext_until
        and old_phase == new_phase
        and old_block == new_block
    )
    crossed = bool(
        (day_changed and not suppressed_midnight_day_flip)
        or (old_phase != new_phase)
        or (old_block != new_block)
    )

    phase_labels = {
        "commute": "Morning Commute & Arrival (07:00)",
        "morning": "Morning Period (08:00)",
        "lunch": "Midday Lunch Break (12:00)",
        "class_afternoon": "Afternoon Classes (13:00)",
        "extracurricular": "After-School Extracurriculars & Clubs (15:00)",
        "afternoon": "Afternoon Shift",
        "evening": "Evening Hours",
        "night": f"Night & After-Hours ({ext_until // 60:02d}:{ext_until % 60:02d}+)" if (new_ext_active and ext_until > 0) else "Night & After-Hours (20:00+)",
    }
    transition_label = phase_labels.get(new_phase, new_phase.replace("_", " ").title()) if crossed else ""

    return {
        "crossed": crossed,
        "old_phase": old_phase,
        "new_phase": new_phase,
        "old_block": old_block,
        "new_block": new_block,
        "day_changed": day_changed,
        "transition_label": transition_label,
    }


def _is_anomalous_incursions_setting(scen_key: str) -> bool:
    """Returns True if `scen_key` is an Anomalous Incursions / Urban Fantasy scenario."""
    low = str(scen_key or "").strip().lower()
    if any(k in low for k in ("anomalous", "urban_anomalies", "urban_fantasy", "scp")):
        return True
    try:
        from content import scenario_data
        return bool(scenario_data.is_anomalous_incursions_scenario(scen_key))
    except Exception:
        return False


_ROTATING_TEACHER_CLASSROOMS: List[Tuple[str, str]] = [
    ("loc_homeroom", "Main Academy Campus ➔ Main Campus Building ➔ Homeroom Classroom"),
    ("loc_freshman_class", "Main Academy Campus ➔ Main Campus Building ➔ Freshman Classroom 1-A"),
    ("loc_sophomore_class", "Main Academy Campus ➔ Main Campus Building ➔ Sophomore Classroom 2-A"),
    ("loc_junior_class", "Main Academy Campus ➔ Main Campus Building ➔ Junior Classroom 3-B"),
    ("loc_senior_class", "Main Academy Campus ➔ Main Campus Building ➔ Senior Classroom 4-A"),
]


def get_rotating_classroom_for_teacher(
    role: str,
    current_day: int = 1,
    phase: str = "morning",
) -> str:
    """
    Deterministically rotates the 5 classroom subject teachers 1-to-1 across the 5 grade
    classrooms (`loc_homeroom`, `loc_freshman_class`, `loc_sophomore_class`,
    `loc_junior_class`, `loc_senior_class`) during active weekday lectures (`morning` &
    `class_afternoon`). Returns `""` for specialist/non-rotating faculty & staff.
    """
    r_low = str(role or "").strip().lower()
    teacher_idx = -1
    if "mathematics" in r_low or "math " in f"{r_low} ":
        teacher_idx = 0
    elif "history" in r_low or "civics" in r_low:
        teacher_idx = 1
    elif "english" in r_low or "literature" in r_low:
        teacher_idx = 2
    elif "foreign language" in r_low:
        teacher_idx = 3
    elif "biology" in r_low or "ecology" in r_low:
        teacher_idx = 4

    if teacher_idx < 0:
        return ""
    safe_day = max(1, int(current_day or 1))
    aft_shift = 1 if str(phase or "").lower() == "class_afternoon" else 0
    cls_idx = (teacher_idx + safe_day + aft_shift) % len(_ROTATING_TEACHER_CLASSROOMS)
    return _ROTATING_TEACHER_CLASSROOMS[cls_idx][0]


def _resolve_student_classroom_node_and_path(
    npc: Dict[str, Any],
    primary_fac: str = "",
) -> Tuple[str, str]:
    """Resolves the exclusive grade classroom `(node_id, fallback_path)` for a High School student."""
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), dict) else {}
    grade_low = str(npc.get("grade") or basic.get("grade") or "").strip().lower()
    pf_low = str(primary_fac or "").lower()

    if any(k in grade_low for k in ("freshman", "grade 9", "9th", "year 1", "1st")) or "freshman classroom" in pf_low or "1-a" in pf_low:
        return "loc_freshman_class", "Main Academy Campus ➔ Main Campus Building ➔ Freshman Classroom 1-A"
    if any(k in grade_low for k in ("sophomore", "grade 10", "10th", "year 2", "2nd")) or "sophomore classroom" in pf_low or "2-a" in pf_low:
        if "2-b" in pf_low or "homeroom" in pf_low:
            return "loc_homeroom", "Main Academy Campus ➔ Main Campus Building ➔ Classroom 2-B (Homeroom)"
        return "loc_sophomore_class", "Main Academy Campus ➔ Main Campus Building ➔ Sophomore Classroom 2-A"
    if any(k in grade_low for k in ("senior", "grade 12", "12th", "year 4", "4th")) or "senior classroom" in pf_low or "4-a" in pf_low:
        return "loc_senior_class", "Main Academy Campus ➔ Main Campus Building ➔ Senior Classroom 4-A"
    if any(k in grade_low for k in ("junior", "grade 11", "11th", "year 3", "3rd")) or "junior classroom" in pf_low or "3-b" in pf_low:
        if "2-b" in pf_low or "homeroom" in pf_low:
            return "loc_homeroom", "Main Academy Campus ➔ Main Campus Building ➔ Classroom 2-B (Homeroom)"
        return "loc_junior_class", "Main Academy Campus ➔ Main Campus Building ➔ Junior Classroom 3-B"
    hr_path = primary_fac if "homeroom" in pf_low else "Main Academy Campus ➔ Main Campus Building ➔ Homeroom Classroom"
    return "loc_homeroom", hr_path


def _resolve_school_faculty_class_station(
    role: str,
    primary_fac: str = "",
    current_day: int = 1,
    phase: str = "morning",
) -> Tuple[str, str]:
    """Resolves (node_id, fallback_path) for High School faculty & campus staff during weekday class periods."""
    rot_cls = get_rotating_classroom_for_teacher(role, current_day=current_day, phase=phase)
    if rot_cls:
        for c_nid, c_path in _ROTATING_TEACHER_CLASSROOMS:
            if c_nid == rot_cls:
                return c_nid, c_path

    comb = f"{role} {primary_fac}".lower()
    if any(k in comb for k in ("security", "gatekeeper", "patrol", "sentry")) or ("guard" in comb and "basketball" not in comb):
        return "loc_school_gate", "Main Academy Campus ➔ Main Campus Building ➔ School Main Gates"
    if "nurse" in comb or ("infirmary" in comb and "boarded" not in comb):
        return "loc_school_infirmary", "Main Academy Campus ➔ Main Campus Building ➔ School Infirmary"
    if "librarian" in comb or "library" in comb:
        return "loc_library", "Main Academy Campus ➔ Main Campus Building ➔ School Library"
    if any(k in comb for k in ("cafeteria", "chef", "cook", "lunch")):
        return "loc_cafeteria", "Main Academy Campus ➔ Student Commons & Central Plaza ➔ Campus Dining Hall & Cafeteria"
    if any(k in comb for k in ("custodian", "groundskeeper", "janitor")):
        return "loc_greenhouse", "Main Academy Campus ➔ Student Commons & Central Plaza ➔ Botanical Glasshouse"
    if re.search(r"\b(?:science|chem\w*|robotics|physics|lab|labs)\b", comb):
        return "loc_science_lab", "Main Academy Campus ➔ Main Campus Building ➔ Chemistry & Science Lab"
    if any(k in comb for k in ("coach", "pe ", "p.e.", "physical")):
        return "loc_gymnasium", "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Main Gymnasium & Varsity Court"
    if "music" in comb:
        return "loc_old_east_music_room", "Main Academy Campus ➔ General Student Clubroom Wing ➔ Old East Wing Music Room"
    if re.search(r"\b(?:art|arts|fine arts)\b", comb) and "martial" not in comb:
        return "loc_fine_arts_studio", "Main Academy Campus ➔ General Student Clubroom Wing ➔ Fine Arts Studio"
    if "homeroom" in comb:
        return "loc_homeroom", "Main Academy Campus ➔ Main Campus Building ➔ Homeroom Classroom"
    return "loc_staff_room", "Main Academy Campus ➔ Main Campus Building ➔ Teachers' Staff Room"


def _resolve_school_extracurricular_node(
    role: str,
    club: str,
    trait_names: List[str],
    seed_val: int,
    primary_fac: str = "",
    clique: str = "",
    current_day: int = 1,
) -> Tuple[str, str]:
    """
    Resolves (node_id, fallback_tiered_path) for a High School NPC's club or sport
    during the 15:00–20:00 Extracurricular Period (and weekend club/sport sessions).
    """
    sport_probe = f"{club} {role} {primary_fac}".lower()
    if "coach" in role.lower():
        if int(current_day or 1) % 2 == 0:
            return "loc_gymnasium", "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Main Gymnasium & Varsity Court"
        return "loc_sports_field", "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Athletic Field"
    if clique.lower() == "hedonists" or "velvet basement salon" in sport_probe or role.lower().startswith("salon "):
        return "loc_nsfw_faction_hq", "Main Academy Campus ➔ Velvet Basement Salon ➔ Main Velvet Salon & Chandelier Lounge"
    if "nurse" in role or ("infirmary" in sport_probe and "boarded" not in sport_probe):
        return "loc_school_infirmary", "Main Academy Campus ➔ Main Campus Building ➔ School Infirmary"
    if "swim" in sport_probe or "swimming pool" in sport_probe:
        return "loc_pool", "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Swimming Pool Facility"
    if any(c in sport_probe for c in ("kendo", "martial", "judo", "karate", "aikido", "fencing", "dojo")):
        return "loc_martial_arts_dojo", "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Martial Arts Dojo"
    if any(c in sport_probe for c in ("track", "soccer", "football", "baseball", "tennis", "running", "sprinter", "athletic field", "sports_field")):
        return "loc_sports_field", "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Athletic Field"
    if any(k in sport_probe for k in ("boiler", "abandoned wing", "rust-pipe", "scrapyard")):
        return "loc_delinquent_boiler_den", "Main Academy Campus ➔ Abandoned Old Campus Building ➔ Abandoned Wing Boiler-Room Den"
    if any(k in sport_probe for k in ("behind gym", "shed", "bleacher")):
        return "loc_behind_gym_sheds", "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Behind Gym Storage Sheds"
    if any(c in club for c in ("esports", "e-sports", "gaming", "video game")) or clique.lower() == "gamers":
        return "loc_gaming_clubroom", "Main Academy Campus ➔ General Student Clubroom Wing ➔ Esports & Gaming Clubroom"
    if any(c in club for c in ("gym", "basketball", "volleyball", "athletics", "sports", "badminton", "cheer")):
        return "loc_gymnasium", "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Main Gymnasium & Varsity Court"
    if any(c in club for c in ("drama", "theater", "theatre", "acting", "stage")):
        return "loc_auditorium_stage", "Main Academy Campus ➔ Campus Auditorium & Drama Theater ➔ Main Auditorium Stage & Orchestra Pit"
    if re.search(r"\barts?\b", club) or any(c in club for c in ("drawing", "sculpture", "painting", "manga", "photography")):
        return "loc_fine_arts_studio", "Main Academy Campus ➔ General Student Clubroom Wing ➔ Fine Arts Studio"
    if re.search(r"\bband\b", club) or any(c in club for c in ("music", "orchestra", "choir", "jazz", "guitar", "piano")):
        return "loc_old_east_music_room", "Main Academy Campus ➔ General Student Clubroom Wing ➔ Old East Wing Music Room"
    if any(c in club for c in ("science", "chem", "biology", "astronomy", "robotics", "physics")):
        return "loc_science_lab", "Main Academy Campus ➔ Main Campus Building ➔ Chemistry & Science Lab"
    if any(c in club for c in ("council", "president", "treasurer", "vice president", "secretary")):
        return "loc_student_council", "Main Academy Campus ➔ Student Council Office ➔ Executive Council Chamber"
    if any(c in club for c in ("library", "book", "literature", "literary", "poetry", "reading")):
        return "loc_library", "Main Academy Campus ➔ Main Campus Building ➔ School Library"
    if any(c in club for c in ("broadcast", "newspaper", "media", "journalism", "radio", "press")):
        return "loc_broadcasting_room", "Main Academy Campus ➔ General Student Clubroom Wing ➔ Campus Media & Broadcasting Room"
    if any(c in club for c in ("garden", "botany", "plant", "floral", "horticulture")):
        return "loc_greenhouse", "Main Academy Campus ➔ Student Commons & Central Plaza ➔ Botanical Glasshouse"
    if any(c in club for c in ("occult", "paranormal", "tarot", "mystery", "supernatural")):
        return "loc_old_storage_3b", "Main Academy Campus ➔ General Student Clubroom Wing ➔ Old Storage Room 3-B"

    # Trait / Role fallbacks when no explicit club string is set
    if any(w in role for w in ("custodian", "groundskeeper", "janitor")):
        return "loc_greenhouse", "Main Academy Campus ➔ Student Commons & Central Plaza ➔ Botanical Glasshouse"
    if any(w in role for w in ("chef", "cafeteria", "cook")):
        return "loc_cafeteria", "Main Academy Campus ➔ Student Commons & Central Plaza ➔ Campus Dining Hall & Cafeteria"
    if any(w in role for w in ("teacher", "staff", "principal", "counselor", "dean")):
        return "loc_staff_room", "Main Academy Campus ➔ Main Campus Building ➔ Teachers' Staff Room"
    if "librarian" in role:
        return "loc_library", "Main Academy Campus ➔ Main Campus Building ➔ School Library"
    if any(t in trait_names for t in ("delinquent", "brawler", "rebel", "truant")) or "delinquent" in role.lower():
        if seed_val % 2 == 1:
            return "loc_delinquent_boiler_den", "Main Academy Campus ➔ Abandoned Old Campus Building ➔ Abandoned Wing Boiler-Room Den"
        return "loc_behind_gym_sheds", "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Behind Gym Storage Sheds"
    if any(t in trait_names for t in ("jock", "athletic", "sporty", "runner", "swimmer")) or any(w in role for w in ("jock", "athlete", "captain")):
        sport_opts = [
            ("loc_gymnasium", "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Main Gymnasium & Varsity Court"),
            ("loc_sports_field", "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Athletic Field"),
        ]
        return sport_opts[seed_val % len(sport_opts)]

    default_opts = [
        ("loc_library", "Main Academy Campus ➔ Main Campus Building ➔ School Library"),
        ("loc_courtyard", "Main Academy Campus ➔ Student Commons & Central Plaza ➔ Central Courtyard"),
        ("loc_vending_pavilion", "Main Academy Campus ➔ Student Commons & Central Plaza ➔ Vending Machine Pavilion"),
        ("loc_clubroom_corridor", "Main Academy Campus ➔ General Student Clubroom Wing ➔ Student Clubroom Corridor"),
    ]
    return default_opts[seed_val % len(default_opts)]


_ANOMALOUS_HANGOUT_LEAF_MAP: List[Tuple[str, str]] = [
    ("shattered fountain atrium", "sub_plaza_fountain"),
    ("open-kitchen broth", "sub_ramen_counter_hall"),
    ("warded iron cage", "sub_uni_forbidden_cage"),
    ("lower subway platform", "sub_transit_platform"),
    ("corrugated iron loading bay", "sub_foundry_loading"),
    ("sub-basement morgue", "loc_hosp_morgue"),
    ("window eat-in counter nook", "sub_subkonbini_nook"),
    ("rhythm & fighting cabinet", "sub_cabinet_aisles"),
    ("end-of-pier fishing", "sub_pier_observation"),
    ("duck pond", "sub_park_pond"),
    ("shaded vending machine pavilion", "sub_vending_alcove"),
    ("outdoor running track", "sub_athletic_track"),
    ("80th-floor infinity pool", "sub_sky_infinity_bar"),
    ("panoramic tarmac-view champagne bar", "sub_ap_runway_bar"),
    ("candlelit amphitheater", "sub_auction_amphitheater"),
    ("glass skywalk dining terrace", "sub_plaza_terrace"),
    ("streetwear & designer apparel", "sub_fashion_boutique"),
    ("smoke-hazy billiards lounge", "sub_billiards_lounge"),
    ("brandy & cigar parlour", "sub_elysium_cigar_room"),
    ("gantry crane operator cab", "sub_pier_gantry"),
    ("appraisal desk & leyline map", "sub_curio_appraisal"),
    ("chain-link ring & betting", "sub_fight_cage"),
    ("main cocktail lounge & quartet", "sub_jazz_lounge"),
    ("neon atrium food court", "sub_food_court"),
    ("misty ravine suspension footbridge", "sub_cedar_bridge"),
    ("brass ticket rotunda", "sub_uc_brass_rotunda"),
    ("school rooftop", "loc_school_rooftop"),
    ("stained-glass nave", "sub_cathedral_nave"),
    ("numbers station chamber", "sub_bunker_radio_room"),
    ("still-water ossuary rotunda", "sub_uc_black_font"),
    ("rare book mezzanine", "sub_roastery_mezzanine"),
    ("infinite hall of mirrors", "loc_tp_mirror_labyrinth"),
    ("abandoned fallout control room", "sub_bunker_command"),
    ("under-pier catwalk", "sub_smuggler_pier"),
    ("sub-basement contraband relic stalls", "sub_black_market_bazaar"),
    ("anomaly doppler array", "sub_ap_weather_array"),
    ("rusted freight boxcars", "sub_rail_boxcars"),
    ("velvet hookah & drink parlor", "sub_red_lantern_parlor"),
    ("main worship hall", "loc_et_main_sanctuary"),
    ("five-story pagoda", "loc_et_five_story_pagoda"),
    ("zen rock garden", "loc_et_zen_tea_garden"),
    ("onsen bathhouse", "loc_et_onsen_bathhouse"),
    ("grand torii gate", "loc_et_torii_approach"),
]


def _resolve_anomalous_npc_profile(npc: Dict[str, Any], seed_val: int) -> Dict[str, Any]:
    """
    Deterministically extracts `(faction_id, primary_node_id, secondary_node_id, agent_tier, primary_fac, secondary_fac)`
    for Special Agents, `school_directory` rows, or general urban NPCs in `anomalous_incursions`.
    """
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), dict) else {}
    fac_id = str(
        npc.get("faction_id")
        or npc.get("faction_archetype_key")
        or basic.get("faction_id")
        or ""
    ).strip().lower()

    role = str(npc.get("role") or basic.get("role") or npc.get("occupation") or "").lower()
    club = str(npc.get("club") or basic.get("faction") or "").lower()
    grade = str(npc.get("grade") or "").lower()
    prim_fac = str(npc.get("primary_facility") or basic.get("primary_facility") or basic.get("location") or "").strip()
    sec_fac = str(npc.get("secondary_facility") or basic.get("secondary_facility") or "").strip()
    prim_low = prim_fac.lower()
    sec_low = sec_fac.lower()
    probe = f"{fac_id} {role} {club} {prim_low}"

    if not fac_id:
        if any(k in probe for k in ("hidden sanctum", "hierophant", "cantor of frequencies", "abyssal conduit", "cryptic archivist", "veiled acolyte", "rift-watcher", "cult_faction")):
            fac_id = "cult_faction"
        elif any(k in probe for k in ("shadow exchange", "shadow broker", "wetwork", "black-market quartermaster", "signal interceptor", "relic runner", "covert fixer", "clandestine_faction")):
            fac_id = "clandestine_faction"
        elif any(k in probe for k in ("grand abbot", "barrier wards", "shikigami", "sacred blade", "shrine purification", "wandering ascetic", "novice shrine", "bell-ringer", "eastern grand temple", "monastic")):
            fac_id = "monastic_order"
        elif "operations hq" in prim_low or "operations spire" in prim_low or any(k in role for k in ("managing partner", "field operations commander", "senior occult appraiser", "close-quarters eliminator", "licensed bounty operative", "associate field contractor")):
            fac_id = "private_agency_2"
        elif "tower hq" in prim_low or any(k in role for k in ("chief executive & tactical", "hazard termination commander", "relic acquisition specialist", "ballistic resonance sniper", "contract combat specialist", "junior contract hunter")):
            fac_id = "private_agency_1"
        elif any(k in probe for k in ("bureau", "containment", "probationary", "mitigation", "public_agency", "forensic", "psychic resonance", "spatial recon", "heavy suppression")):
            fac_id = "public_agency"

    tier = int(npc.get("agent_tier") or basic.get("agent_tier") or 0)
    if not tier:
        m_tier = re.search(r"tier\s*(\d+)", grade)
        tier = int(m_tier.group(1)) if m_tier else 2

    p_nid = str(npc.get("primary_node_id") or basic.get("primary_node_id") or "").strip()
    if not p_nid and prim_low:
        if fac_id == "public_agency":
            for kw, nid in (
                ("executive & tactical dispatch", "loc_hq_executive_dispatch"),
                ("psychometric training", "loc_hq_training_range"),
                ("medical & psychic cleansing", "loc_hq_medical_bay"),
                ("occult forensics & entity research", "loc_hq_research_division"),
                ("tactical armory", "loc_hq_tactical_armory"),
                ("subterranean containment", "loc_hq_containment_sector"),
                ("field outfitter", "loc_hq_field_outfitter"),
                ("canteen & espresso", "loc_hq_canteen_cafe"),
                ("operative dormitories", "loc_hq_agent_dormitories"),
                ("main lobby", "loc_hq_main_lobby"),
            ):
                if kw in prim_low:
                    p_nid = nid
                    break
        elif fac_id in ("private_agency_1", "private_agency_2"):
            pfx = "sub_priv1_" if fac_id == "private_agency_1" else "sub_priv2_"
            for kw, sfx in (
                ("dispatch", "dispatch"),
                ("training", "training"),
                ("r&d", "research"),
                ("appraisal division", "research"),
                ("armory", "armory"),
                ("outfitter", "outfitter"),
                ("detox", "medbay"),
                ("canteen", "canteen"),
                ("espresso", "canteen"),
                ("quarters", "quarters"),
                ("vault", "vault"),
                ("lobby", "entrance"),
                ("entrance", "entrance"),
            ):
                if kw in prim_low:
                    p_nid = f"{pfx}{sfx}"
                    break
        elif fac_id == "monastic_order":
            for kw, nid in (
                ("five-story pagoda", "loc_et_five_story_pagoda"),
                ("zen rock garden", "loc_et_zen_tea_garden"),
                ("onsen bathhouse", "loc_et_onsen_bathhouse"),
                ("torii gate", "loc_et_torii_approach"),
                ("main worship hall", "loc_et_main_sanctuary"),
            ):
                if kw in prim_low:
                    p_nid = nid
                    break
        elif fac_id == "cult_faction":
            for kw, nid in (
                ("inner sanctum", "sub_cult_sanctum"),
                ("fracture altar", "sub_cult_altar"),
                ("holding cells", "sub_cult_cells"),
                ("apocrypha reliquary", "sub_cult_reliquary"),
                ("cloister", "sub_cult_cloister"),
                ("threshold entrance", "sub_cult_entrance"),
            ):
                if kw in prim_low:
                    p_nid = nid
                    break
        elif fac_id == "clandestine_faction":
            for kw, nid in (
                ("black-ledger vault", "sub_synd_vault"),
                ("auction pens", "sub_synd_pens"),
                ("brokerage floor", "sub_synd_floor"),
                ("cognitohazard lab", "sub_synd_lab"),
                ("security guardroom", "sub_synd_guardroom"),
                ("vault door entrance", "sub_synd_entrance"),
            ):
                if kw in prim_low:
                    p_nid = nid
                    break

    s_nid = str(npc.get("secondary_node_id") or basic.get("secondary_node_id") or "").strip()
    if not s_nid and sec_low:
        for kw, nid in _ANOMALOUS_HANGOUT_LEAF_MAP:
            if kw in sec_low:
                s_nid = nid
                break

    urban_day_fallbacks = [
        ("sub_plaza_fountain", "City Center ➔ Sunken Plaza Galleria ➔ Shattered Fountain Atrium"),
        ("sub_roastery_mezzanine", "Uptown District ➔ Uptown Roastery & Rare Bookshop ➔ Leather-Armchair Rare Book Mezzanine"),
        ("sub_food_court", "Downtown ➔ Neon Shopping Arcade & Mall ➔ Neon Atrium Food Court"),
        ("sub_park_pond", "Suburban Residential District ➔ Neighborhood Park ➔ Duck Pond & Wooden Footbridge"),
    ]
    urban_eve_fallbacks = [
        ("sub_ramen_counter_hall", "Downtown ➔ Late-Night Ramen & Izakaya Alley ➔ Open-Kitchen Broth & Counter Hall"),
        ("sub_jazz_lounge", "Downtown ➔ Basement Jazz & Cocktail Bar ➔ Main Cocktail Lounge & Quartet Stage"),
        ("sub_cabinet_aisles", "Downtown ➔ 24-Hour Arcade & Billiards Hall ➔ Rhythm & Fighting Cabinet Aisles"),
        ("sub_subkonbini_nook", "Suburban Residential District ➔ 24-Hour Corner Convenience Store ➔ Window Eat-In Counter Nook"),
    ]
    fb_day_nid, fb_day_path = urban_day_fallbacks[seed_val % len(urban_day_fallbacks)]
    fb_eve_nid, fb_eve_path = urban_eve_fallbacks[seed_val % len(urban_eve_fallbacks)]

    return {
        "faction_id": fac_id,
        "agent_tier": tier,
        "primary_node_id": p_nid or fb_day_nid,
        "secondary_node_id": s_nid or fb_eve_nid,
        "primary_path": prim_fac or fb_day_path,
        "secondary_path": sec_fac or fb_eve_path,
    }


def _is_town_citizen_or_youth_peer(npc: Dict[str, Any]) -> bool:
    """Returns True if `npc` is a High School Town Citizen or Out-of-School Youth Peer."""
    if not isinstance(npc, dict):
        return False
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), dict) else {}
    grade = str(npc.get("grade") or basic.get("grade") or "").strip().lower()
    if grade in ("citizen", "youth peer"):
        return True
    summary = str(npc.get("personality_summary") or basic.get("description") or "")
    if "[TownArchetype:" in summary:
        return True
    srt = str(npc.get("social_role_type") or basic.get("social_role_type") or "").strip().lower()
    if srt == "adult_service" and grade != "faculty":
        return True
    from mechanics.characters.rosters.roster_tags import derive_age_group, is_adult_age_group, normalize_standing
    role = str(npc.get("role") or basic.get("role") or basic.get("occupation") or "").strip()
    if role and is_adult_age_group(derive_age_group(grade=grade, role=role, social_role_type=srt)):
        if normalize_standing(role=role, grade=grade) not in ("Faculty", "Staff"):
            return True
    return False


_HS_NODE_FALLBACK_PATHS: Dict[str, str] = {
    "loc_cafe": "Downtown ➔ Local Café",
    "loc_convenience_store": "Downtown ➔ Convenience Store",
    "loc_arcade": "Downtown ➔ Game Arcade",
    "loc_karaoke": "Downtown ➔ Karaoke Lounge",
    "loc_city_square": "Downtown ➔ City Square",
    "loc_transit_plaza": "Downtown ➔ City Square",
    "loc_restaurant": "Downtown ➔ Downtown Diner & Family Restaurant",
    "loc_clothing_store": "Downtown ➔ Casual Streetwear & Apparel Shop",
    "loc_brand_clothing_store": "Downtown ➔ Luxury Designer Boutique",
    "loc_accessories_store": "Downtown ➔ Accessories & Bijoux Emporium",
    "loc_gift_store": "Downtown ➔ Curio & Gift Shop",
    "loc_night_market": "Downtown ➔ Lantern Night Market & Bazaar",
    "loc_nightclub": "Downtown ➔ Neon Pulse Nightclub",
    "loc_adult_store": "Downtown ➔ Velvet Curtain Adult Boutique",
    "loc_love_hotel": "Downtown ➔ Mirage Boutique Love Hotel",
    "loc_local_park": "Residential Neighborhood ➔ Neighborhood Park",
    "loc_sandy_beach": "Seaside & Coastal Bay ➔ Sandy Beach & Coastline",
    "loc_coastal_pier": "Seaside & Coastal Bay ➔ Boardwalk Pier & Lighthouse",
    "loc_seaside_cafe": "Seaside & Coastal Bay ➔ Seaside Beach Shack",
    "loc_campsite": "Recreational Park ➔ Woodland Campsite & Cabin Grounds",
    "loc_park_lake": "Recreational Park ➔ Park Lake & Boathouse",
    "loc_mountain_lake": "Recreational Park ➔ Park Lake & Boathouse",
    "loc_hilltop_lookout": "Recreational Park ➔ Hilltop Scenic Lookout",
    "loc_summit_lookout": "Recreational Park ➔ Hilltop Scenic Lookout",
    "loc_sakura_grove": "Recreational Park ➔ Sakura Blossom Grove",
    "loc_park_shrine": "Recreational Park ➔ Wayside Shrine & Cedar Path",
    "loc_picnic_pavilions": "Recreational Park ➔ Picnic Pavilions & Open Lawn",
    "loc_school_gate": "Main Academy Campus ➔ Main Campus Building ➔ School Main Gates",
    "loc_entrance_foyer": "Main Academy Campus ➔ Main Campus Building ➔ Entrance Foyer & Shoe Lockers",
    "loc_school_hallway": "Main Academy Campus ➔ Main Campus Building ➔ School Hallways",
    "loc_homeroom": "Main Academy Campus ➔ Main Campus Building ➔ Homeroom Classroom",
    "loc_freshman_class": "Main Academy Campus ➔ Main Campus Building ➔ Freshman Classroom 1-A",
    "loc_sophomore_class": "Main Academy Campus ➔ Main Campus Building ➔ Sophomore Classroom 2-A",
    "loc_junior_class": "Main Academy Campus ➔ Main Campus Building ➔ Junior Classroom 3-B",
    "loc_senior_class": "Main Academy Campus ➔ Main Campus Building ➔ Senior Classroom 4-A",
    "loc_empty_class": "Main Academy Campus ➔ Main Campus Building ➔ Empty Classroom",
    "loc_school_infirmary": "Main Academy Campus ➔ Main Campus Building ➔ School Infirmary",
    "loc_male_restroom": "Main Academy Campus ➔ Main Campus Building ➔ Boys' Restroom",
    "loc_female_restroom": "Main Academy Campus ➔ Main Campus Building ➔ Girls' Restroom",
    "loc_library": "Main Academy Campus ➔ Main Campus Building ➔ School Library",
    "loc_science_lab": "Main Academy Campus ➔ Main Campus Building ➔ Chemistry & Science Lab",
    "loc_staff_room": "Main Academy Campus ➔ Main Campus Building ➔ Teachers' Staff Room",
    "loc_school_rooftop": "Main Academy Campus ➔ Main Campus Building ➔ School Rooftop",
    "loc_gymnasium": "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Main Gymnasium & Varsity Court",
    "loc_athletics_foyer": "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Trophy Hall & Gymnasium Foyer",
    "loc_athletics_board": "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Tournament Roster & Challenge Board",
    "loc_athletics_equipment": "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Varsity Gear & Training Quartermaster",
    "loc_athletics_hydro_room": "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Locked Physio & Hydrotherapy Suite",
    "loc_sports_field": "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Athletic Field",
    "loc_pool": "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Swimming Pool Facility",
    "loc_martial_arts_dojo": "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Martial Arts Dojo",
    "loc_male_shower_room": "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Men's Locker & Shower Room",
    "loc_female_shower_room": "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Women's Locker & Shower Room",
    "loc_behind_gym_sheds": "Main Academy Campus ➔ Varsity Athletic Directorate & Gymnasium ➔ Behind Gym Storage Sheds",
    "loc_courtyard": "Main Academy Campus ➔ Student Commons & Central Plaza ➔ Central Courtyard",
    "loc_cafeteria": "Main Academy Campus ➔ Student Commons & Central Plaza ➔ Campus Dining Hall & Cafeteria",
    "loc_vending_pavilion": "Main Academy Campus ➔ Student Commons & Central Plaza ➔ Vending Machine Pavilion",
    "loc_greenhouse": "Main Academy Campus ➔ Student Commons & Central Plaza ➔ Botanical Glasshouse",
    "loc_student_council_facility": "Main Academy Campus ➔ Student Council Office",
    "loc_stuco_foyer": "Main Academy Campus ➔ Student Council Office ➔ Council Office Reception Foyer",
    "loc_student_council": "Main Academy Campus ➔ Student Council Office ➔ Executive Council Chamber",
    "loc_stuco_notice_board": "Main Academy Campus ➔ Student Council Office ➔ Campus Directive & Petition Board",
    "loc_stuco_quartermaster": "Main Academy Campus ➔ Student Council Office ➔ Council Requisition & Supply Counter",
    "loc_stuco_archive_vault": "Main Academy Campus ➔ Student Council Office ➔ Soundproof Presidential Archive Vault",
    "loc_drama_club_facility": "Main Academy Campus ➔ Campus Auditorium & Drama Theater",
    "loc_drama_foyer": "Main Academy Campus ➔ Campus Auditorium & Drama Theater ➔ Theater Box-Office & Velvet Foyer",
    "loc_auditorium_stage": "Main Academy Campus ➔ Campus Auditorium & Drama Theater ➔ Main Auditorium Stage & Orchestra Pit",
    "loc_drama_callboard": "Main Academy Campus ➔ Campus Auditorium & Drama Theater ➔ Backstage Casting & Production Callboard",
    "loc_drama_wardrobe": "Main Academy Campus ➔ Campus Auditorium & Drama Theater ➔ Costume Wardrobe & Prop Quartermaster",
    "loc_drama_dressing_room": "Main Academy Campus ➔ Campus Auditorium & Drama Theater ➔ Starlet Private Dressing Suite",
    "loc_fine_arts_studio": "Main Academy Campus ➔ General Student Clubroom Wing ➔ Fine Arts Studio",
    "loc_old_east_music_room": "Main Academy Campus ➔ General Student Clubroom Wing ➔ Old East Wing Music Room",
    "loc_broadcasting_room": "Main Academy Campus ➔ General Student Clubroom Wing ➔ Campus Media & Broadcasting Room",
    "loc_clubroom_corridor": "Main Academy Campus ➔ General Student Clubroom Wing ➔ Student Clubroom Corridor",
    "loc_old_storage_3b": "Main Academy Campus ➔ General Student Clubroom Wing ➔ Old Storage Room 3-B",
    "loc_gaming_clubroom": "Main Academy Campus ➔ General Student Clubroom Wing ➔ Esports & Gaming Clubroom",
    "loc_delinquent_boiler_den": "Main Academy Campus ➔ Abandoned Old Campus Building ➔ Abandoned Wing Boiler-Room Den",
    "loc_nsfw_club_facility": "Main Academy Campus ➔ Velvet Basement Salon",
    "loc_nsfw_boiler_stair": "Main Academy Campus ➔ Velvet Basement Salon ➔ Locked Cellar Door & Velvet Stairwell",
    "loc_nsfw_Boiler_stair": "Main Academy Campus ➔ Velvet Basement Salon ➔ Locked Cellar Door & Velvet Stairwell",
    "loc_nsfw_faction_hq": "Main Academy Campus ➔ Velvet Basement Salon ➔ Main Velvet Salon & Chandelier Lounge",
    "loc_nsfw_request_board": "Main Academy Campus ➔ Velvet Basement Salon ➔ Whispered Favors & Secret Ledger",
    "loc_nsfw_boutique": "Main Academy Campus ➔ Velvet Basement Salon ➔ Silk & Curio Apothecary Counter",
    "loc_nsfw_alcoves": "Main Academy Campus ➔ Velvet Basement Salon ➔ Soundproof Curtain Boudoir Alcoves",
}


def is_npc_nocturnal_or_night_shift(
    npc: Dict[str, Any],
    scen_key: str = "fantasy",
    current_day: int = 1,
    session_id: Optional[int] = None,
) -> bool:
    """
    Returns True if the NPC operates on an active nocturnal / night-watch shift
    (preventing waypoints from falsely marking them 'Off-Duty: Sleeping' after 20:00).
    """
    if not isinstance(npc, dict):
        return False

    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), dict) else {}
    shift_prof = str(npc.get("shift_profile") or basic.get("shift_profile") or "").strip().lower()
    is_24h = bool(npc.get("is_24h_station") or basic.get("is_24h_station"))
    is_nocturnal_flag = bool(npc.get("nocturnal") or basic.get("nocturnal"))
    origin_val = str(npc.get("origin") or basic.get("origin") or "").strip().lower()
    staff_stat = str(npc.get("staff_status") or basic.get("staff_status") or "active").strip().lower()
    is_dead = bool(npc.get("is_deceased") or basic.get("is_deceased") or npc.get("alive") is False or basic.get("alive") is False)

    if session_id and not npc.get("_roster_premerged"):
        lookup_key = str(
            npc.get("npc_key")
            or npc.get("npc_id")
            or npc.get("name")
            or basic.get("name")
            or ""
        ).strip()
        if lookup_key:
            try:
                roster_row = db.get_world_roster_npc(
                    int(session_id),
                    lookup_key,
                    include_legacy_rosters=False,
                )
            except Exception:
                roster_row = None
            if isinstance(roster_row, dict):
                r_basic = roster_row.get("basic_info") if isinstance(roster_row.get("basic_info"), dict) else {}
                origin_val = origin_val or str(roster_row.get("origin") or "").strip().lower()
                if not shift_prof:
                    shift_prof = str(roster_row.get("shift_profile") or r_basic.get("shift_profile") or "").strip().lower()
                is_24h = is_24h or bool(roster_row.get("is_24h_station") or r_basic.get("is_24h_station"))
                is_nocturnal_flag = is_nocturnal_flag or bool(roster_row.get("nocturnal") or r_basic.get("nocturnal"))
                db_stat = str(roster_row.get("staff_status") or "active").strip().lower()
                if db_stat != "active":
                    staff_stat = db_stat

    if is_dead or (staff_stat and staff_stat != "active"):
        return False

    if origin_val != "legacy_adapter":
        if shift_prof == "night" or is_24h or is_nocturnal_flag:
            return True
        if origin_val in _ANCHOR_ORIGINS:
            return False

    if is_high_school_setting(scen_key):
        basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), dict) else {}
        if npc.get("is_nocturnal_shift") or basic.get("is_nocturnal_shift"):
            return True
        if _is_town_citizen_or_youth_peer(npc):
            from mechanics.characters.rosters.town_roster import infer_town_schedule_archetype
            return infer_town_schedule_archetype(npc) in (
                "konbini_night", "police_night_patrol", "campus_night_guard",
                "lighthouse_caretaker", "commuter_salaryman",
                "night_merchant_nightclub", "day_night_merchant_adult_store",
            )
        return False
    if not _is_anomalous_incursions_setting(scen_key):
        return False
    name = str(npc.get("name") or "NPC").strip()
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), dict) else {}
    role = str(npc.get("role") or basic.get("role") or npc.get("occupation") or "").lower()
    club = str(npc.get("club") or basic.get("club") or "").lower()
    seed_val = int(hashlib.md5(f"{name}_{role}_{club}".encode("utf-8")).hexdigest(), 16)
    prof = _resolve_anomalous_npc_profile(npc, seed_val)
    fac_id = prof["faction_id"]
    p_nid = prof["primary_node_id"]
    s_nid = prof["secondary_node_id"]

    if fac_id in ("cult_faction", "clandestine_faction"):
        return True
    if s_nid == "sub_uc_brass_rotunda" or "wandering ascetic" in role:
        return True
    if p_nid in ("loc_hq_main_lobby", "loc_hq_containment_sector", "sub_priv1_entrance", "sub_priv2_entrance", "loc_et_torii_approach"):
        return True
    if fac_id in ("public_agency", "private_agency_1", "private_agency_2", "monastic_order") and ((seed_val + int(current_day or 1)) % 3 == 0):
        return True
    return False


def _has_active_club_or_sport(role: str, club: str, trait_names: List[str]) -> bool:
    """Returns True if the NPC belongs to a school club or athletics team."""
    if club and club not in ("none", "unaffiliated", "go-home", "go home club", "faculty"):
        return True
    if any(t in trait_names for t in ("jock", "athletic", "sporty", "dedicated", "disciplined")):
        return True
    if any(w in role for w in ("jock", "athlete", "president", "council", "captain")):
        return True
    return False


def _hydrate_npc_from_db(npc: Dict[str, Any], session_id: Optional[int]) -> Dict[str, Any]:
    """Hydrates missing school NPC identity fields (grade, role, club, clique, primary_facility) from DB."""
    if not isinstance(npc, dict) or not session_id or npc.get("_db_hydrated"):
        return npc

    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), dict) else {}
    name = str(npc.get("name") or basic.get("name") or "").strip()
    grade_val = str(npc.get("grade") or basic.get("grade") or "").strip()
    role = str(npc.get("role") or basic.get("role") or basic.get("occupation") or "").strip().lower()
    club = str(npc.get("club") or basic.get("club") or basic.get("faction") or "").strip().lower()
    clique_val = str(npc.get("clique") or basic.get("clique") or "").strip()
    primary_fac = str(npc.get("primary_facility") or basic.get("primary_facility") or basic.get("location") or "").strip()

    # Hydrate world_roster anchor fields whenever session_id is present (without forcing legacy_adapter rows into anchors)
    world_roster_row: Optional[Dict[str, Any]] = None
    lookup_key = str(
        npc.get("npc_key")
        or npc.get("npc_id")
        or name
        or ""
    ).strip()
    if lookup_key:
        try:
            world_roster_row = db.get_world_roster_npc(
                int(session_id),
                lookup_key,
                include_legacy_rosters=False,
            )
        except Exception:
            world_roster_row = None

    # Only attempt school/contact DB lookup if fundamental identity is missing
    if not grade_val or not role or role == "none":
        try:
            c_row = db.get_contact(session_id, name, resolve_relations=False)
            if c_row:
                b_inf = c_row.get("basic_info") or {}
                if isinstance(b_inf, str):
                    try:
                        b_inf = json.loads(b_inf)
                    except Exception:
                        b_inf = {}
                grade_val = grade_val or str(c_row.get("grade") or b_inf.get("grade") or "").strip()
                if not role or role == "none":
                    role = str(c_row.get("role") or b_inf.get("role") or b_inf.get("occupation") or "").lower()
                if not club:
                    club = str(c_row.get("club") or b_inf.get("club") or b_inf.get("faction") or "").lower()
                if not clique_val:
                    clique_val = str(c_row.get("clique") or b_inf.get("clique") or "").strip()
                if not primary_fac:
                    primary_fac = str(c_row.get("primary_facility") or b_inf.get("primary_facility") or b_inf.get("location") or "").strip()
            if not grade_val or not role or role == "none":
                r_rows = db.get_school_roster(session_id) or []
                for r_item in r_rows:
                    if str(r_item.get("name", "")).strip().lower() == name.lower():
                        grade_val = grade_val or str(r_item.get("grade") or "").strip()
                        if not role or role == "none":
                            role = str(r_item.get("role") or "").lower()
                        if not club:
                            club = str(r_item.get("club") or "").lower()
                        if not clique_val:
                            clique_val = str(r_item.get("clique") or "").strip()
                        if not primary_fac:
                            primary_fac = str(r_item.get("primary_facility") or "").strip()
                        break
        except Exception:
            pass

    hydrated = dict(npc)
    hydrated["_db_hydrated"] = True
    if isinstance(world_roster_row, dict):
        for field in (
            "npc_key",
            "origin",
            "shift_profile",
            "workplace_node_id",
            "hangout_node_id",
            "roaming_route",
            "is_unique_proprietor",
        ):
            cur_v = hydrated.get(field)
            if (cur_v is None or cur_v == "" or cur_v == []) and world_roster_row.get(field) not in (None, ""):
                hydrated[field] = world_roster_row[field]
        wr_status = str(world_roster_row.get("staff_status") or "active").strip().lower()
        if wr_status != "active" or not hydrated.get("staff_status"):
            hydrated["staff_status"] = wr_status
        if "residence_unlocked" in world_roster_row:
            hydrated["residence_unlocked"] = bool(world_roster_row.get("residence_unlocked"))
        if world_roster_row.get("home_node_id"):
            hydrated["home_node_id"] = str(world_roster_row.get("home_node_id") or "").strip()
        wr_basic = world_roster_row.get("basic_info") if isinstance(world_roster_row.get("basic_info"), dict) else {}
        if wr_basic:
            merged_basic = dict(wr_basic)
            if isinstance(hydrated.get("basic_info"), dict):
                merged_basic.update(hydrated["basic_info"])
            hydrated["basic_info"] = merged_basic
    if grade_val:
        hydrated["grade"] = grade_val
    if role:
        hydrated["role"] = role
    if club:
        hydrated["club"] = club
    if clique_val:
        hydrated["clique"] = clique_val
    if primary_fac:
        hydrated["primary_facility"] = primary_fac
    if npc.get("schedule_archetype") or (isinstance(npc.get("basic_info"), dict) and npc["basic_info"].get("schedule_archetype")):
        hydrated["schedule_archetype"] = npc.get("schedule_archetype") or npc["basic_info"].get("schedule_archetype")
    if npc.get("social_role_type") or (isinstance(npc.get("basic_info"), dict) and npc["basic_info"].get("social_role_type")):
        hydrated["social_role_type"] = npc.get("social_role_type") or npc["basic_info"].get("social_role_type")
    return hydrated


def _apply_spare_key_schedule_overrides(
    schedule_nodes: Dict[str, str],
    session_id: Optional[int],
    npc_obj: Dict[str, Any],
    current_day: int,
    scen_key_low: str,
) -> Dict[str, str]:
    if not session_id:
        return schedule_nodes
    try:
        from mechanics.world.locations.realty_catalog import is_anomalous_realty_scenario
        if is_anomalous_realty_scenario(scen_key_low):
            from mechanics.world.locations.residences import resolve_spare_key_evening_visit_node
            sk_eve = resolve_spare_key_evening_visit_node(int(session_id), npc_obj, current_day, "evening")
            if sk_eve:
                schedule_nodes["evening"] = sk_eve
                if "extracurricular" in schedule_nodes:
                    schedule_nodes["extracurricular"] = sk_eve
            sk_aft = resolve_spare_key_evening_visit_node(int(session_id), npc_obj, current_day, "afternoon")
            if sk_aft:
                schedule_nodes["afternoon"] = sk_aft
    except Exception:
        pass
    return schedule_nodes


def get_npc_schedule_node_ids(
    npc: Dict[str, Any],
    scen_key: str = "fantasy",
    current_day: int = 1,
    current_minute: Optional[int] = None,
    session_id: Optional[int] = None,
    *,
    calendar_ctx: Any = None,
    nodes_by_id: Optional[Mapping[str, Any]] = None,
    active_events: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, str]:
    """
    Deterministically computes a schedule dictionary mapping time blocks
    ('morning', 'lunch', 'afternoon', 'evening', 'night', plus High School granular keys
    'commute', 'class_afternoon', 'extracurricular') to canonical graph node_ids.
    """
    if not isinstance(npc, dict):
        return {}

    name = str(npc.get("name") or "NPC").strip()
    basic = npc.get("basic_info") or {}
    role = str(npc.get("role") or basic.get("role") or npc.get("occupation") or "").lower()
    club = str(npc.get("club") or basic.get("club") or "").lower()
    traits = npc.get("unlocked_traits") or npc.get("traits") or basic.get("traits") or []
    trait_names = [str(t.get("name") if isinstance(t, dict) else t).lower() for t in traits if t]

    seed_val = int(hashlib.md5(f"{name}_{role}_{club}".encode("utf-8")).hexdigest(), 16)
    scen_key_low = str(scen_key or "").lower()
    is_school = is_high_school_setting(scen_key_low)
    is_anom_hs = False
    try:
        from content import scenario_data
        is_anom_hs = bool(scenario_data.is_anomalous_high_school_scenario(scen_key_low))
    except Exception:
        is_anom_hs = ("anomalous_high_school" in scen_key_low)
    is_spec_agent = bool(
        npc.get("is_special_agent")
        or basic.get("is_special_agent")
        or str(npc.get("anomalous_npc_tag") or basic.get("anomalous_npc_tag") or "").lower() == "special_agent"
    )
    is_stu_agent = bool(npc.get("is_student_agent") or basic.get("is_student_agent"))
    from mechanics.characters.rosters.roster_tags import _is_agent_tier_grade, is_student_age_group

    grade_raw_low = str(npc.get("grade") or basic.get("grade") or "").strip().lower()
    age_grp_low = str(npc.get("age_group") or basic.get("age_group") or "").strip().lower()
    is_teen_npc = bool(
        is_stu_agent
        or is_student_age_group(age_grp_low)
        or age_grp_low == "student"
        or (not _is_agent_tier_grade(grade_raw_low) and any(g in grade_raw_low for g in ("freshman", "sophomore", "junior", "senior")))
    )
    if is_anom_hs and is_spec_agent and not is_teen_npc:
        is_school = False
    weekend = is_weekend(current_day) or (
        is_school and _is_school_break_day(
            scen_key_low, current_day, current_minute, session_id,
            calendar_ctx=calendar_ctx, active_events=active_events,
        )
    )
    name_slug = re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')

    schedule_nodes: Dict[str, str] = {}
    hydrated_for_anchor = npc if npc.get("_db_hydrated") else _hydrate_npc_from_db(npc, session_id)
    eff_nodes_map: Optional[Mapping[str, Any]] = (
        nodes_by_id
        if isinstance(nodes_by_id, Mapping)
        else (getattr(calendar_ctx, "nodes_by_id", None) if calendar_ctx is not None else None)
    )

    anchor_nodes = resolve_anchor_schedule_nodes(
        hydrated_for_anchor,
        current_day=current_day,
        scen_key=scen_key_low,
        session_id=session_id,
        current_minute=current_minute,
        calendar_ctx=calendar_ctx,
        nodes_by_id=eff_nodes_map,
    )
    if anchor_nodes is not None:
        return _apply_spare_key_schedule_overrides(anchor_nodes, session_id, hydrated_for_anchor, current_day, scen_key_low)

    from mechanics.characters.rosters.roster_tags import npc_is_folklore_villager
    if npc_is_folklore_villager(hydrated_for_anchor):
        from mechanics.characters.rosters.folklore_roster import get_folklore_villager_spec
        from mechanics.characters.races import is_folklore_beast_race
        spec = get_folklore_villager_spec(int(session_id or 0), npc.get("npc_id") or name) if session_id else None
        raw_sched = dict((spec or {}).get("schedule") or basic.get("schedule") or {})
        _r_low_ns = str(npc.get("race") or "").lower()
        _fv_ns = str((spec or {}).get("folklore_village") or basic.get("folklore_village") or "").lower()
        _def_home_ns = (
            "sub_kitsune_inner_plaza"
            if ("kitsune" in _r_low_ns or _fv_ns == "kitsune")
            else ("sub_ghoul_inner_plaza" if ("ghoul" in _r_low_ns or _fv_ns == "ghoul") else "sub_bunian_inner_plaza")
        )
        home_nid = str((spec or {}).get("home_node") or basic.get("home_node") or _def_home_ns)
        villager_nodes = {
            "morning": str(raw_sched.get("morning") or home_nid),
            "lunch": str(raw_sched.get("afternoon") or raw_sched.get("morning") or home_nid),
            "afternoon": str(raw_sched.get("afternoon") or home_nid),
            "evening": str(raw_sched.get("evening") or home_nid),
            "night": str(raw_sched.get("night") or home_nid),
            "commute": str(raw_sched.get("morning") or home_nid),
            "class_afternoon": str(raw_sched.get("afternoon") or home_nid),
            "extracurricular": str(raw_sched.get("evening") or home_nid),
        }
        cur_race = str((spec or {}).get("race") or npc.get("race") or "")
        if is_folklore_beast_race(cur_race):
            return villager_nodes
        return _apply_spare_key_schedule_overrides(villager_nodes, session_id, npc, current_day, scen_key_low)

    if is_school:
        hydrated_npc = hydrated_for_anchor
        grade_val = str(hydrated_npc.get("grade") or "").strip()
        role = str(hydrated_npc.get("role") or "").strip().lower()
        club = str(hydrated_npc.get("club") or "").strip().lower()
        clique_val = str(hydrated_npc.get("clique") or "").strip()
        primary_fac = str(hydrated_npc.get("primary_facility") or "").strip()

        if _is_town_citizen_or_youth_peer(hydrated_npc):
            from mechanics.characters.rosters.town_roster import get_town_citizen_schedule_nodes, infer_town_schedule_archetype
            from mechanics.world.presence.calendar_schedule_ctx import get_npc_morning_after_wake_shift
            from mechanics.world.presence.world_schedule import get_scenario_wake_minute

            tc_nodes = get_town_citizen_schedule_nodes(
                hydrated_npc,
                current_day=current_day,
                seed_val=seed_val,
                current_minute=current_minute,
                scen_key=scen_key_low,
                calendar_ctx=calendar_ctx,
            )
            if calendar_ctx is not None and current_minute is not None:
                tc_arch = infer_town_schedule_archetype(hydrated_npc)
                tc_prof = "pedestrian" if tc_arch in ("park_elder", "dog_walker_jogger", "youth_peer_arcade", "youth_peer_busker", "youth_peer_skater") else "day"
                tc_wake_shift = get_npc_morning_after_wake_shift(
                    calendar_ctx, hydrated_npc, on_rest_day=weekend, shift_profile=tc_prof
                )
                if tc_wake_shift > 0:
                    tc_base_wake = 480 if weekend else int(get_scenario_wake_minute(scen_key_low) or 420)
                    tc_safe_min = int(current_minute) % 1440
                    if tc_safe_min < (tc_base_wake + tc_wake_shift) and tc_nodes.get("night"):
                        tc_phase = get_detailed_npc_time_phase(
                            tc_safe_min, current_day=current_day, scen_key=scen_key_low, calendar_ctx=calendar_ctx
                        )
                        tc_nodes[tc_phase] = tc_nodes["night"]
                        tc_nodes[get_time_block_key(tc_safe_min)] = tc_nodes["night"]
            return _apply_spare_key_schedule_overrides(tc_nodes, session_id, hydrated_npc, current_day, scen_key_low)

        from mechanics.world.presence.calendar_schedule_ctx import is_winter_season

        clique_low = clique_val.lower()
        gender_low = str(npc.get("gender") or basic.get("gender") or "").strip().lower()
        safe_min = (int(current_minute) % 1440) if current_minute is not None else None
        club_node, _ = _resolve_school_extracurricular_node(
            role, club, trait_names, seed_val, primary_fac=primary_fac, clique=clique_low, current_day=current_day
        )
        if is_winter_season(calendar_ctx) and club_node == "loc_pool":
            club_node = "loc_school_athletics" if is_anom_hs else "loc_gymnasium"
        grade_low = grade_val.lower()
        is_student = any(g in grade_low for g in ("freshman", "sophomore", "junior", "senior", "student", "peer"))
        is_faculty = (not is_student) and (
            grade_low in ("faculty", "staff", "citizen")
            or any(
                w in role for w in ("teacher", "staff", "principal", "counselor", "nurse", "librarian", "coach", "custodian", "chef", "dean", "security", "gatekeeper", "patrol")
            )
            or ("guard" in role and "basketball" not in role)
        )
        fac_morning_node, _ = _resolve_school_faculty_class_station(role, primary_fac, current_day=current_day, phase="morning")
        fac_aft_node, _ = _resolve_school_faculty_class_station(role, primary_fac, current_day=current_day, phase="class_afternoon")
        student_cls_node, _ = _resolve_student_classroom_node_and_path(hydrated_npc, primary_fac=primary_fac)
        house_nid = f"loc_{name_slug}_house"
        if is_anom_hs and (is_stu_agent or (is_spec_agent and is_teen_npc)):
            _agent_fac_nid = str(
                hydrated_npc.get("residence_facility_id")
                or npc.get("residence_facility_id")
                or basic.get("residence_facility_id")
                or ""
            ).strip()
            if not _agent_fac_nid:
                try:
                    from mechanics.world.locations.residences import resolve_agent_residence_blueprint
                    _agent_fac_nid = str(
                        resolve_agent_residence_blueprint(int(session_id or 1), hydrated_npc, scen_key=scen_key_low).get("facility_node_id") or ""
                    )
                except Exception:
                    _agent_fac_nid = ""
            if _agent_fac_nid:
                house_nid = _agent_fac_nid

        is_athlete = (not is_faculty) and any(
            c in f"{role} {club} {clique_low}"
            for c in ("swim", "track", "basketball", "martial", "athletic", "sprinter", "runner", "tennis", "athletes")
        )
        shower_nid = "loc_male_shower_room" if gender_low == "male" else "loc_female_shower_room"
        is_nsfw_member = (not is_faculty) and (
            clique_low == "hedonists"
            or npc.get("faction_category") == "nsfw_club"
            or basic.get("faction_category") == "nsfw_club"
            or role.startswith("salon ")
            or "velvet basement salon" in primary_fac.lower()
        )
        is_nsfw_guest = False
        if not is_faculty and not is_nsfw_member and session_id:
            try:
                from content import scenario_data
                if scenario_data.is_nsfw_scenario(scen_key_low):
                    from mechanics.characters.rosters.school_roster import get_nsfw_faction_invited_guest_names
                    is_nsfw_guest = name.lower() in get_nsfw_faction_invited_guest_names(
                        int(session_id), current_day, scen_key=scen_key_low
                    )
            except Exception:
                is_nsfw_guest = False

        if not weekend:
            # WEEKDAY SCHEDULE (Monday - Friday)
            # 0. Commute / Morning Prep (07:00 - 07:59)
            if is_faculty:
                if any(w in role for w in ("guard", "security", "gatekeeper", "patrol")):
                    schedule_nodes["commute"] = "loc_school_gate"
                elif "librarian" in role:
                    schedule_nodes["commute"] = "loc_library"
                elif "chef" in role or "cafeteria" in role:
                    schedule_nodes["commute"] = "loc_cafeteria"
                elif "custodian" in role or "groundskeeper" in role:
                    schedule_nodes["commute"] = "loc_courtyard"
                elif "coach" in role:
                    schedule_nodes["commute"] = "loc_gymnasium"
                else:
                    schedule_nodes["commute"] = "loc_staff_room"
            elif is_athlete and safe_min is not None and 435 <= safe_min < 470 and ("swim" in f"{role} {club}" or seed_val % 2 == 0):
                schedule_nodes["commute"] = shower_nid
            else:
                commute_opts = ["loc_school_gate", "loc_entrance_foyer", "loc_courtyard", student_cls_node]
                schedule_nodes["commute"] = commute_opts[seed_val % len(commute_opts)]

            # 1. Morning Class Period (08:00 - 11:59): Exclusive grade classrooms + rotating teachers
            if is_faculty:
                schedule_nodes["morning"] = fac_morning_node
            else:
                schedule_nodes["morning"] = student_cls_node

            # 2. Lunch Break (12:00 - 12:59)
            if is_faculty:
                if any(w in role for w in ("guard", "security", "gatekeeper", "patrol")):
                    schedule_nodes["lunch"] = "loc_school_gate" if seed_val % 2 == 0 else "loc_cafeteria"
                elif "nurse" in role:
                    schedule_nodes["lunch"] = "loc_school_infirmary"
                elif "librarian" in role:
                    schedule_nodes["lunch"] = "loc_library"
                elif "chef" in role or "cafeteria" in role:
                    schedule_nodes["lunch"] = "loc_cafeteria"
                else:
                    schedule_nodes["lunch"] = "loc_staff_room"
            elif any(t in trait_names for t in ("introverted", "shy", "bookworm", "studious")):
                schedule_nodes["lunch"] = "loc_library"
            elif any(t in trait_names for t in ("athletic", "energetic", "outgoing")):
                schedule_nodes["lunch"] = "loc_courtyard"
            else:
                schedule_nodes["lunch"] = "loc_cafeteria"

            # 3. Afternoon Class Period (13:00 - 14:59): Exclusive grade classrooms + rotating teachers
            if is_faculty:
                schedule_nodes["class_afternoon"] = fac_aft_node
            else:
                schedule_nodes["class_afternoon"] = student_cls_node

            # 4. Extracurricular Period (15:00 - 19:59): Clubs, Sports, Showers, Nurse 17:00 lock, NSFW Salon 16:00-20:00
            if "nurse" in role:
                nurse_after_five = bool(safe_min is not None and safe_min >= 1020)
                schedule_nodes["extracurricular"] = house_nid if nurse_after_five else "loc_school_infirmary"
                schedule_nodes["afternoon"] = "loc_school_infirmary"
                schedule_nodes["evening"] = house_nid
            elif is_faculty and any(w in role for w in ("guard", "security", "gatekeeper", "patrol")):
                schedule_nodes["extracurricular"] = "loc_school_gate"
                schedule_nodes["afternoon"] = "loc_school_gate"
                schedule_nodes["evening"] = "loc_school_gate" if seed_val % 2 == 0 else house_nid
            elif is_nsfw_member or is_nsfw_guest:
                in_weekday_salon = (safe_min is None) or (960 <= safe_min < 1200)
                pre_salon = "loc_clubroom_corridor" if is_nsfw_member else club_node
                schedule_nodes["extracurricular"] = "loc_nsfw_faction_hq" if in_weekday_salon else pre_salon
                schedule_nodes["afternoon"] = pre_salon if (safe_min is not None and safe_min < 960) else "loc_nsfw_faction_hq"
                schedule_nodes["evening"] = "loc_nsfw_faction_hq"
            elif is_athlete and safe_min is not None and (
                1110 <= safe_min < 1170 or (((seed_val + current_day) % 3 == 0) and 990 <= safe_min < 1035)
            ):
                schedule_nodes["extracurricular"] = shower_nid
                schedule_nodes["afternoon"] = shower_nid
                schedule_nodes["evening"] = shower_nid
            else:
                schedule_nodes["extracurricular"] = club_node
                schedule_nodes["afternoon"] = club_node
                schedule_nodes["evening"] = club_node

            # 5. Night (20:00 - 06:59): Everyone returns home
            schedule_nodes["night"] = house_nid

        else:
            # WEEKEND / BREAK SCHEDULE (Saturday - Sunday / School Break)
            in_winter = is_winter_season(calendar_ctx)
            roam_morning = ["loc_cafe", "loc_local_park", "loc_coastal_pier", "loc_park_lake", "loc_sakura_grove", "loc_city_square"]
            roam_lunch = [
                "loc_cafe",
                "loc_restaurant",
                "loc_cafe" if in_winter else "loc_seaside_cafe",
                "loc_arcade",
                "loc_picnic_pavilions",
            ]
            roam_afternoon = [
                "loc_arcade", "loc_karaoke", "loc_clothing_store", "loc_gift_store",
                "loc_sandy_beach", "loc_coastal_pier", "loc_hilltop_lookout", "loc_sakura_grove", "loc_cafe"
            ]
            roam_evening = ["loc_night_market", "loc_karaoke", "loc_arcade", "loc_restaurant", "loc_city_square", "loc_convenience_store"]

            has_club_sport = _has_active_club_or_sport(role, club, trait_names) and not is_faculty
            trains_on_weekend = has_club_sport and ((seed_val + current_day) % 2 == 0) and not is_nsfw_member
            is_sunday = (max(1, int(current_day or 1)) % 7 == 0)

            hs_locked_excl: set[str] = (
                set()
                if getattr(calendar_ctx, "unlock_campus_weekend", False)
                else {
                    "loc_homeroom",
                    "loc_freshman_class",
                    "loc_sophomore_class",
                    "loc_junior_class",
                    "loc_senior_class",
                    "loc_library",
                    "loc_science_lab",
                    "loc_cafeteria",
                    "loc_school_rooftop",
                    "loc_staff_room",
                }
            )
            roam_morn_pick = roam_morning[seed_val % len(roam_morning)]
            roam_lunch_pick = roam_lunch[(seed_val >> 1) % len(roam_lunch)]
            roam_aft_pick = roam_afternoon[(seed_val >> 2) % len(roam_afternoon)]
            roam_eve_pick = roam_evening[(seed_val >> 3) % len(roam_evening)]
            if eff_nodes_map and not is_nsfw_member and not is_nsfw_guest:
                if not trains_on_weekend and not (is_faculty and is_sunday) and not (is_faculty and "coach" in role):
                    hb_m = select_hobby_roam_node(hydrated_for_anchor, scen_key=scen_key_low, seed_int=seed_val, block_key="morning", current_day=current_day, nodes_by_id=eff_nodes_map, excluded_node_ids=hs_locked_excl)
                    hb_a = select_hobby_roam_node(hydrated_for_anchor, scen_key=scen_key_low, seed_int=seed_val, block_key="afternoon", current_day=current_day, nodes_by_id=eff_nodes_map, excluded_node_ids=hs_locked_excl)
                    if hb_m:
                        roam_morn_pick = hb_m
                    if hb_a:
                        roam_aft_pick = hb_a
                if not is_faculty:
                    hb_l = select_hobby_roam_node(hydrated_for_anchor, scen_key=scen_key_low, seed_int=seed_val, block_key="lunch", current_day=current_day, nodes_by_id=eff_nodes_map, excluded_node_ids=hs_locked_excl)
                    hb_e = select_hobby_roam_node(hydrated_for_anchor, scen_key=scen_key_low, seed_int=seed_val, block_key="evening", current_day=current_day, nodes_by_id=eff_nodes_map, excluded_node_ids=hs_locked_excl)
                    if hb_l:
                        roam_lunch_pick = hb_l
                    if hb_e:
                        roam_eve_pick = hb_e

            schedule_nodes["commute"] = house_nid if (is_faculty or seed_val % 2 == 0) else roam_morn_pick
            if is_faculty:
                if "coach" in role and not is_sunday:
                    schedule_nodes["morning"] = "loc_gymnasium" if (int(current_day or 1) % 2 == 0) else "loc_sports_field"
                else:
                    schedule_nodes["morning"] = house_nid if is_sunday else roam_morn_pick
            elif is_athlete and trains_on_weekend and safe_min is not None and 660 <= safe_min < 710:
                schedule_nodes["morning"] = shower_nid
            else:
                schedule_nodes["morning"] = club_node if trains_on_weekend else roam_morn_pick
            schedule_nodes["lunch"] = roam_lunch_pick

            if is_faculty:
                schedule_nodes["class_afternoon"] = house_nid if is_sunday else roam_aft_pick
                schedule_nodes["extracurricular"] = schedule_nodes["class_afternoon"]
                schedule_nodes["afternoon"] = schedule_nodes["class_afternoon"]
                schedule_nodes["evening"] = house_nid
                schedule_nodes["night"] = house_nid
            elif is_nsfw_member or is_nsfw_guest:
                # Weekend Velvet Basement Salon gathering: 15:00–21:00 (900..1259)
                in_wknd_aft = (safe_min is None) or (safe_min >= 900)
                in_wknd_night = bool(safe_min is not None and 1200 <= safe_min < 1260)
                pre_wknd = roam_aft_pick
                schedule_nodes["class_afternoon"] = "loc_nsfw_faction_hq" if in_wknd_aft else pre_wknd
                schedule_nodes["extracurricular"] = schedule_nodes["class_afternoon"]
                schedule_nodes["afternoon"] = schedule_nodes["class_afternoon"]
                schedule_nodes["evening"] = "loc_nsfw_faction_hq"
                schedule_nodes["night"] = "loc_nsfw_faction_hq" if in_wknd_night else house_nid
            else:
                schedule_nodes["class_afternoon"] = club_node if trains_on_weekend else roam_aft_pick
                schedule_nodes["extracurricular"] = schedule_nodes["class_afternoon"]
                schedule_nodes["afternoon"] = schedule_nodes["extracurricular"]
                schedule_nodes["evening"] = roam_eve_pick
                schedule_nodes["night"] = house_nid

        # 6. Student Part-Time Shifts (Mon/Wed/Fri or Tue/Thu 17:00–21:30 + 1 Weekend Day 12:00–17:00; Break Weekdays 12:00–17:00)
        if not is_faculty:
            from mechanics.characters.rosters.town_roster import get_student_part_time_spec, is_student_on_part_time_shift, remap_town_node_for_scenario
            if current_minute is not None:
                active_pt = is_student_on_part_time_shift(
                    npc, current_day, current_minute, session_id=session_id or 0, calendar_ctx=calendar_ctx
                )
                if active_pt:
                    pt_nid = remap_town_node_for_scenario(active_pt["venue_node_id"], scen_key_low)
                    for k_phase in ("lunch", "class_afternoon", "extracurricular", "afternoon", "evening", "night"):
                        schedule_nodes[k_phase] = pt_nid
            else:
                pt_spec = get_student_part_time_spec(npc)
                if pt_spec:
                    pt_nid = remap_town_node_for_scenario(pt_spec["venue_node_id"], scen_key_low)
                    day_mod = max(1, int(current_day or 1)) % 7
                    has_lm = bool(calendar_ctx is not None and not getattr(calendar_ctx, "is_temporal_stasis", False) and (getattr(calendar_ctx, "has_landmark_festival", False) or getattr(calendar_ctx, "is_major_break_or_night_holiday", False)))
                    if not has_lm:
                        if is_weekend(current_day) and day_mod in pt_spec["weekend_mods"]:
                            schedule_nodes["lunch"] = pt_nid
                            schedule_nodes["class_afternoon"] = pt_nid
                            schedule_nodes["extracurricular"] = pt_nid
                            schedule_nodes["afternoon"] = pt_nid
                        elif (not is_weekend(current_day)) and weekend and day_mod in pt_spec["weekday_mods"]:
                            schedule_nodes["lunch"] = pt_nid
                            schedule_nodes["class_afternoon"] = pt_nid
                            schedule_nodes["extracurricular"] = pt_nid
                            schedule_nodes["afternoon"] = pt_nid
                        elif not weekend and day_mod in pt_spec["weekday_mods"]:
                            schedule_nodes["evening"] = pt_nid

        # 7. Student Special Agent after-school / weekend field patrol & club stationing in Anomalous High School
        if is_anom_hs and (is_stu_agent or (is_spec_agent and is_teen_npc)):
            sec_agent_nid = str(npc.get("secondary_node_id") or basic.get("secondary_node_id") or "").strip()
            if sec_agent_nid:
                if not weekend:
                    schedule_nodes["extracurricular"] = sec_agent_nid
                    schedule_nodes["afternoon"] = sec_agent_nid
                    schedule_nodes["evening"] = sec_agent_nid
                else:
                    schedule_nodes["morning"] = sec_agent_nid
                    schedule_nodes["class_afternoon"] = sec_agent_nid
                    schedule_nodes["extracurricular"] = sec_agent_nid
                    schedule_nodes["afternoon"] = sec_agent_nid
                    schedule_nodes["evening"] = sec_agent_nid

        # 8. Morning-After +90m sleep-in for off-duty / weekend / break HS students & faculty
        if weekend and safe_min is not None:
            from mechanics.world.presence.calendar_schedule_ctx import get_npc_morning_after_wake_shift

            hs_wake_shift = get_npc_morning_after_wake_shift(
                calendar_ctx, hydrated_npc, on_rest_day=True, shift_profile=("student" if not is_faculty else "day")
            )
            if hs_wake_shift > 0 and safe_min < (480 + hs_wake_shift):
                hs_phase = get_detailed_npc_time_phase(
                    safe_min, current_day=current_day, scen_key=scen_key_low, calendar_ctx=calendar_ctx
                )
                schedule_nodes[hs_phase] = house_nid
                schedule_nodes[get_time_block_key(safe_min)] = house_nid

    elif _is_anomalous_incursions_setting(scen_key_low):
        prof = _resolve_anomalous_npc_profile(npc, seed_val)
        fac_id = prof["faction_id"]
        tier = prof["agent_tier"]
        p_nid = prof["primary_node_id"]
        s_nid = prof["secondary_node_id"]
        night_watch = is_npc_nocturnal_or_night_shift(npc, scen_key=scen_key_low, current_day=current_day, session_id=session_id)
        is_tp_hangout = s_nid.startswith("loc_tp_")
        agent_home_nid = str(npc.get("residence_facility_id") or basic.get("residence_facility_id") or "").strip()
        if not agent_home_nid and (is_spec_agent or fac_id in ("public_agency", "private_agency_1", "private_agency_2", "monastic_order", "cult_faction", "clandestine_faction")):
            try:
                from mechanics.world.locations.residences import resolve_agent_residence_blueprint
                agent_home_nid = str(resolve_agent_residence_blueprint(int(session_id or 1), npc, scen_key=scen_key_low).get("facility_node_id") or "")
            except Exception:
                agent_home_nid = ""
        if not agent_home_nid:
            agent_home_nid = f"loc_{name_slug}_apartment"

        if fac_id in ("cult_faction", "clandestine_faction"):
            # Nocturnal Covert Operatives: civilian cover by day, active sanctum / rift / black-market ops by night!
            day_cover = "sub_roastery_mezzanine" if is_tp_hangout else s_nid
            schedule_nodes["morning"] = agent_home_nid if ((seed_val + current_day) % 3 == 0) else (day_cover if ((seed_val + current_day) % 2 == 0) else p_nid)
            schedule_nodes["lunch"] = day_cover
            schedule_nodes["afternoon"] = day_cover
            schedule_nodes["evening"] = p_nid
            # During 22:00+ Night Shift, Veiled Acolyte Whisperer converges on Theme Park Hall of Mirrors Anomaly!
            schedule_nodes["night"] = s_nid if (is_tp_hangout or s_nid in ("sub_black_market_bazaar", "sub_red_lantern_parlor", "sub_smuggler_pier")) else p_nid
        elif fac_id == "monastic_order":
            is_student_acolyte = (s_nid == "loc_school_rooftop")
            is_subway_monk = (s_nid == "sub_uc_brass_rotunda")
            if not weekend:
                schedule_nodes["morning"] = s_nid if is_student_acolyte else p_nid
                schedule_nodes["lunch"] = s_nid if is_student_acolyte else "loc_et_zen_tea_garden"
                schedule_nodes["afternoon"] = p_nid
                schedule_nodes["evening"] = s_nid if is_subway_monk else (p_nid if is_student_acolyte else s_nid)
                schedule_nodes["night"] = s_nid if is_subway_monk else (p_nid if night_watch else "fac_temple_residence")
            else:
                on_temple_duty = ((seed_val + current_day) % 2 == 0) or tier >= 4
                schedule_nodes["morning"] = p_nid if on_temple_duty else s_nid
                schedule_nodes["lunch"] = "loc_et_zen_tea_garden" if on_temple_duty else s_nid
                schedule_nodes["afternoon"] = p_nid if on_temple_duty else s_nid
                schedule_nodes["evening"] = s_nid
                schedule_nodes["night"] = s_nid if is_subway_monk else (p_nid if night_watch else "fac_temple_residence")
        elif fac_id in ("public_agency", "private_agency_1", "private_agency_2"):
            canteen_nid = (
                "loc_hq_canteen_cafe" if fac_id == "public_agency"
                else ("sub_priv1_canteen" if fac_id == "private_agency_1" else "sub_priv2_canteen")
            )
            quarters_nid = (
                "loc_hq_agent_dormitories" if fac_id == "public_agency"
                else ("sub_priv1_quarters" if fac_id == "private_agency_1" else "sub_priv2_quarters")
            )
            eff_hangout = canteen_nid if (s_nid in ("sub_vending_alcove", "sub_athletic_track", "loc_school_rooftop") or is_campus_node_or_location(node_id=s_nid, scen_key=scen_key_low)) else s_nid
            if not weekend:
                schedule_nodes["morning"] = p_nid
                schedule_nodes["lunch"] = canteen_nid if (seed_val % 2 == 0) else eff_hangout
                # Tier 1-2 field operatives alternate afternoon HQ duty with metropolitan field patrol
                field_patrol = (tier <= 2 and ((seed_val + current_day) % 2 == 0))
                schedule_nodes["afternoon"] = eff_hangout if field_patrol else p_nid
                schedule_nodes["evening"] = eff_hangout
                if night_watch:
                    schedule_nodes["night"] = p_nid
                elif s_nid in ("sub_ramen_counter_hall", "sub_cabinet_aisles", "sub_subkonbini_nook", "sub_billiards_lounge", "sub_jazz_lounge") and ((seed_val + current_day) % 2 == 1):
                    schedule_nodes["night"] = s_nid
                else:
                    schedule_nodes["night"] = "fac_agency_residence" if fac_id == "public_agency" else agent_home_nid
            else:
                weekend_duty = ((seed_val + current_day) % 2 == 0)
                schedule_nodes["morning"] = p_nid if weekend_duty else eff_hangout
                schedule_nodes["lunch"] = eff_hangout
                schedule_nodes["afternoon"] = p_nid if weekend_duty else eff_hangout
                schedule_nodes["evening"] = eff_hangout
                schedule_nodes["night"] = p_nid if night_watch else ("fac_agency_residence" if fac_id == "public_agency" else agent_home_nid)
        else:
            # General Urban / Civilian / Freelance Contacts in Anomalous Incursions
            schedule_nodes["morning"] = p_nid
            schedule_nodes["lunch"] = "sub_food_court" if (seed_val % 2 == 0) else s_nid
            schedule_nodes["afternoon"] = s_nid if weekend else p_nid
            schedule_nodes["evening"] = s_nid
            if weekend and eff_nodes_map:
                anom_civ_excl = collect_restricted_hobby_node_ids(eff_nodes_map)
                for _blk_u in ("lunch", "afternoon", "evening"):
                    _hb_u = select_hobby_roam_node(
                        hydrated_for_anchor,
                        scen_key=scen_key_low,
                        seed_int=seed_val,
                        block_key=_blk_u,
                        current_day=current_day,
                        nodes_by_id=eff_nodes_map,
                        excluded_node_ids=anom_civ_excl,
                    )
                    if _hb_u:
                        schedule_nodes[_blk_u] = _hb_u
            schedule_nodes["night"] = f"loc_{name_slug}_apartment"

        schedule_nodes.setdefault("commute", schedule_nodes.get("morning", p_nid))
        schedule_nodes.setdefault("class_afternoon", schedule_nodes.get("afternoon", p_nid))
        schedule_nodes.setdefault("extracurricular", schedule_nodes.get("evening", s_nid))

    elif any(k in scen_key_low for k in ("cyberpunk", "sci_fi", "space")):
        if "cyberpunk" in scen_key_low:
            schedule_nodes["morning"] = "loc_corp_tower" if any(w in role for w in ("corpo", "executive", "agent")) else "loc_noodle_bar"
            schedule_nodes["lunch"] = "loc_downtown_plaza"
            if any(w in role for w in ("doctor", "ripper", "medic")):
                schedule_nodes["afternoon"] = "loc_ripperdoc_clinic"
            elif any(w in role for w in ("nomad", "smuggler")):
                schedule_nodes["afternoon"] = "loc_cargo_dock"
            else:
                schedule_nodes["afternoon"] = "loc_neon_alley"
            schedule_nodes["evening"] = "loc_nightclub"
            schedule_nodes["night"] = "loc_luxury_penthouse" if any(w in role for w in ("corpo", "executive")) else f"loc_{name_slug}_capsule"
        else:
            schedule_nodes["morning"] = "loc_bridge" if any(w in role for w in ("captain", "officer", "commander")) else "loc_station_promenade"
            schedule_nodes["lunch"] = "loc_station_promenade"
            if any(w in role for w in ("engineer", "mechanic", "tech")):
                schedule_nodes["afternoon"] = "loc_engineering"
            elif any(w in role for w in ("scientist", "researcher")):
                schedule_nodes["afternoon"] = "loc_research_base"
            else:
                schedule_nodes["afternoon"] = "loc_ship_dock"
            schedule_nodes["evening"] = "loc_station_promenade"
            schedule_nodes["night"] = f"loc_{name_slug}_quarters"

    elif "slice_of_life" in scen_key_low:
        schedule_nodes["morning"] = "loc_sol_roastery"
        schedule_nodes["lunch"] = "loc_sol_ramen_counter"
        if any(w in role for w in ("artist", "designer", "writer", "developer")):
            schedule_nodes["afternoon"] = "loc_sol_cowork_loft"
        elif any(w in role for w in ("athlete", "boxer", "gym")):
            schedule_nodes["afternoon"] = "loc_sol_boxing_gym"
        else:
            schedule_nodes["afternoon"] = "loc_sol_bookstore"
        schedule_nodes["evening"] = "loc_sol_jazz_bar"
        schedule_nodes["night"] = f"loc_{name_slug}_studio"

    elif "steampunk" in scen_key_low:
        schedule_nodes["morning"] = "loc_alchemist_guild"
        schedule_nodes["lunch"] = "loc_gentlemans_club"
        if any(w in role for w in ("mechanist", "inventor", "tinkerer")):
            schedule_nodes["afternoon"] = "loc_mechanist_vaults"
        elif any(w in role for w in ("boiler", "foundry", "furnace")):
            schedule_nodes["afternoon"] = "loc_furnace_complex"
        else:
            schedule_nodes["afternoon"] = "loc_observation_deck"
        schedule_nodes["evening"] = "loc_gentlemans_club"
        schedule_nodes["night"] = f"loc_{name_slug}_cabin"

    elif "dark_fantasy" in scen_key_low:
        schedule_nodes["morning"] = "loc_town_square"
        schedule_nodes["lunch"] = "loc_grim_tavern"
        if any(w in role for w in ("witch", "coven", "occult")):
            schedule_nodes["afternoon"] = "loc_witch_coven"
        elif any(w in role for w in ("guard", "torturer", "knight")):
            schedule_nodes["afternoon"] = "loc_dungeon_keep"
        else:
            schedule_nodes["afternoon"] = "loc_bone_chapel"
        schedule_nodes["evening"] = "loc_grim_tavern"
        schedule_nodes["night"] = f"loc_{name_slug}_cell"

    elif "nuclear_post_apocalypse" in scen_key_low:
        schedule_nodes["morning"] = "loc_scavenger_bazaar"
        schedule_nodes["lunch"] = "loc_saloon"
        if any(w in role for w in ("overseer", "commander")):
            schedule_nodes["afternoon"] = "loc_overseer_office"
        elif any(w in role for w in ("gladiator", "brawler")):
            schedule_nodes["afternoon"] = "loc_gladiator_pit"
        else:
            schedule_nodes["afternoon"] = "loc_subway_terminal"
        schedule_nodes["evening"] = "loc_saloon"
        schedule_nodes["night"] = f"loc_{name_slug}_shelter"

    elif "isekai" in scen_key_low:
        schedule_nodes["morning"] = "loc_summoning_chamber"
        schedule_nodes["lunch"] = "loc_market_district_isekai"
        schedule_nodes["afternoon"] = "loc_elven_sanctuary_isekai"
        schedule_nodes["evening"] = "loc_guild_hall_isekai"
        schedule_nodes["night"] = f"loc_{name_slug}_inn"

    else:
        # Default / Fantasy
        schedule_nodes["morning"] = "loc_guild_hall"
        schedule_nodes["lunch"] = "loc_market_district"
        if any(w in role for w in ("guard", "knight", "soldier", "paladin")):
            schedule_nodes["afternoon"] = "loc_imperial_palace"
        elif any(w in role for w in ("hunter", "tracker")):
            schedule_nodes["afternoon"] = "loc_hunters_trail"
        else:
            schedule_nodes["afternoon"] = "loc_guild_hall"
        schedule_nodes["evening"] = "loc_sailor_tavern"
        schedule_nodes["night"] = f"loc_{name_slug}_quarters"

    if (
        (not is_school)
        and weekend
        and eff_nodes_map
        and (not is_spec_agent)
        and (not npc_is_folklore_villager(hydrated_for_anchor))
        and (not _is_anomalous_incursions_setting(scen_key_low))
    ):
        for _blk_ft in ("afternoon", "evening"):
            _hb_ft = select_hobby_roam_node(hydrated_for_anchor, scen_key=scen_key_low, seed_int=seed_val, block_key=_blk_ft, current_day=current_day, nodes_by_id=eff_nodes_map)
            if _hb_ft:
                schedule_nodes[_blk_ft] = _hb_ft

    if session_id:
        eff_npc = _hydrate_npc_from_db(npc, session_id)
        _apply_spare_key_schedule_overrides(schedule_nodes, session_id, eff_npc, current_day, scen_key_low)
    if (not is_school) and current_minute is not None and calendar_ctx is not None:
        from mechanics.world.presence.calendar_schedule_ctx import get_npc_morning_after_wake_shift
        from mechanics.world.presence.world_schedule import get_scenario_wake_minute

        non_hs_wake_shift = get_npc_morning_after_wake_shift(
            calendar_ctx, npc, on_rest_day=weekend
        )
        if non_hs_wake_shift > 0 and schedule_nodes.get("night"):
            non_hs_safe_min = int(current_minute) % 1440
            non_hs_base_wake = int(get_scenario_wake_minute(scen_key_low) or 450)
            if non_hs_safe_min < (non_hs_base_wake + non_hs_wake_shift):
                non_hs_phase = get_detailed_npc_time_phase(
                    non_hs_safe_min, current_day=current_day, scen_key=scen_key_low, calendar_ctx=calendar_ctx
                )
                schedule_nodes[non_hs_phase] = schedule_nodes["night"]
                schedule_nodes[get_time_block_key(non_hs_safe_min)] = schedule_nodes["night"]
    return schedule_nodes


def _is_extreme_weather_shelter_active(
    session_id: int,
    scen_key: str,
    current_day: int,
    current_minute: int,
    *,
    session: Optional[Mapping[str, Any]] = None,
) -> Tuple[bool, str]:
    """Return `(is_extreme_storm, weather_archetype)` for active mortal outdoor weather."""
    try:
        from content.data_paths import load_seasonal_mechanics_catalog
        from mechanics.system.calendar_context import _detect_session_stasis
        from mechanics.world.calendar import (
            SPIRIT_REALM_ID,
            normalize_season_length,
            resolve_current_weather,
            resolve_overlay_profile,
        )
        from mechanics.world.locations.realms.hierarchy import get_node_realm, get_realm_rules

        sess = dict(session) if isinstance(session, Mapping) else (db.get_session_meta(int(session_id)) or {})
        safe_day = max(1, int(current_day or 1))
        safe_min = int(480 if current_minute is None else current_minute) % 1440
        eff_scen = str(sess.get("scenario") or scen_key or "fantasy")
        curr_nid = str(sess.get("current_node_id") or "").strip()
        cal_raw = sess.get("calendar_state") if sess.get("calendar_state") is not None else sess.get("calendar_state_json")
        try:
            cal_key = json.dumps(cal_raw, sort_keys=True, default=str) if isinstance(cal_raw, Mapping) else str(cal_raw or "")
        except Exception:
            cal_key = str(cal_raw or "")
        rh = sess.get("realm_hud")
        rh_rid = str(rh.get("realm_id") or "") if isinstance(rh, Mapping) else ""
        rh_ts = str(rh.get("time_scale") or "") if isinstance(rh, Mapping) else ""
        shelter_key = (
            "extreme_weather_shelter",
            int(session_id or 0),
            eff_scen,
            safe_day,
            safe_min,
            curr_nid,
            str(sess.get("season_length") or ""),
            cal_key,
            bool(sess.get("is_temporal_stasis")),
            rh_rid,
            rh_ts,
        )
        hit_sh, cached_sh = db.uow_cache_get(shelter_key)
        if hit_sh and isinstance(cached_sh, tuple) and len(cached_sh) == 2:
            return bool(cached_sh[0]), str(cached_sh[1])

        if _detect_session_stasis(sess):
            db.uow_cache_set(shelter_key, (False, "clear"))
            return False, "clear"
        if curr_nid:
            if isinstance(rh, dict) and (rh.get("realm_id") is not None or rh.get("time_scale") is not None):
                rh_ts_val = rh.get("time_scale", 1.0)
                if str(rh.get("realm_id") or "").strip() == SPIRIT_REALM_ID or (rh_ts_val is not None and float(rh_ts_val) <= 0.0):
                    db.uow_cache_set(shelter_key, (False, "clear"))
                    return False, "clear"
            else:
                r_node = get_node_realm(int(session_id), curr_nid)
                if isinstance(r_node, dict):
                    r_ts = get_realm_rules(r_node).get("time_scale", 1.0)
                    if str(r_node.get("node_id") or "").strip() == SPIRIT_REALM_ID or (r_ts is not None and float(r_ts) <= 0.0):
                        db.uow_cache_set(shelter_key, (False, "clear"))
                        return False, "clear"

        w_res = resolve_current_weather(
            int(session_id),
            safe_day,
            safe_min,
            season_length=normalize_season_length(sess.get("season_length")),
            calendar_state=cal_raw,
            scenario_key=eff_scen,
            include_forecast=False,
        )
        active = w_res.get("active") if isinstance(w_res.get("active"), dict) else {}
        arch = str(active.get("archetype") or "clear").strip().lower()
        if arch in ("blizzard", "thunderstorm"):
            db.uow_cache_set(shelter_key, (True, arch))
            return True, arch
        ov = resolve_overlay_profile(eff_scen)
        hz_map = ((load_seasonal_mechanics_catalog().get("combat_weather_modifiers") or {}).get("genre_overlay_hazards") or {})
        if isinstance((hz_map.get(ov) or {}).get(arch), dict):
            db.uow_cache_set(shelter_key, (True, arch))
            return True, arch
        db.uow_cache_set(shelter_key, (False, arch))
        return False, arch
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return False, "clear"


def _resolve_severe_weather_shelter_node(
    session_id: int,
    npc: Dict[str, Any],
    scen_key: str,
    current_day: int,
    current_minute: Optional[int],
    base_sched_nid: str,
    *,
    active_events: Optional[List[Dict[str, Any]]] = None,
    sanctuary_nid: str = "",
    session: Optional[Mapping[str, Any]] = None,
) -> str:
    """Move non-essential outdoor NPCs to nearby unlocked indoor shelter during extreme storms."""
    if not session_id or not isinstance(npc, dict):
        return ""
    try:
        from mechanics.world.calendar import is_scene_sheltered_or_indoor
        from mechanics.world.events.modifiers import _is_essential_staff_role, is_node_locked_by_event
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return ""

    if _is_essential_staff_role(npc):
        return ""

    safe_min = int(720 if current_minute is None else current_minute) % 1440
    is_storm, _ = _is_extreme_weather_shelter_active(
        int(session_id), scen_key, int(current_day or 1), safe_min, session=session
    )
    if not is_storm:
        return ""

    all_nodes = db.get_session_world_nodes(int(session_id)) or []
    if not all_nodes:
        return ""
    nodes_by_id = {str(n["node_id"]): n for n in all_nodes if isinstance(n, dict) and n.get("node_id")}
    base_node = nodes_by_id.get(str(base_sched_nid or ""))
    if base_node and is_scene_sheltered_or_indoor(
        None,
        current_node=base_node,
        location=str(base_node.get("name") or base_sched_nid),
    ):
        return ""
    if not base_node and base_sched_nid and is_scene_sheltered_or_indoor(None, location=str(base_sched_nid)):
        return ""

    def _root_zone_id_sh(nid_str: str) -> str:
        cur = nid_str
        for _ in range(5):
            obj = nodes_by_id.get(cur)
            if not obj:
                break
            if str(obj.get("node_type") or "").upper() == "ZONE":
                return str(obj["node_id"])
            cur = str(obj.get("parent_id") or "")
            if not cur:
                break
        return ""

    def _is_unlocked_indoor(nid_str: str) -> bool:
        n_obj = nodes_by_id.get(nid_str)
        if not n_obj:
            return False
        if not is_scene_sheltered_or_indoor(None, current_node=n_obj, location=str(n_obj.get("name") or nid_str)):
            return False
        if str(n_obj.get("access_tier") or "open").lower() != "open":
            return False
        if active_events and is_node_locked_by_event(active_events, nid_str, safe_sanctuary_node_id=sanctuary_nid):
            return False
        return True

    if base_sched_nid in ("loc_sports_field", "loc_pool", "loc_behind_gym_sheds"):
        for ath_cand in ("loc_gymnasium", "loc_martial_arts_dojo", "loc_school_athletics"):
            if ath_cand in nodes_by_id and _is_unlocked_indoor(ath_cand):
                return ath_cand

    home_nid = str(npc.get("home_node_id") or "").strip()
    if home_nid and _is_unlocked_indoor(home_nid):
        return home_nid

    base_zone = _root_zone_id_sh(str(base_sched_nid or ""))
    _SHELTER_KW = ("cafe", "tavern", "inn", "lounge", "library", "common", "lobby", "sanctuary", "hall", "shop")
    same_zone_cands: List[str] = []
    any_zone_cands: List[str] = []
    for nid_cand, n_cand in nodes_by_id.items():
        ntype = str(n_cand.get("node_type") or "").upper()
        if ntype not in ("FACILITY", "ROOM"):
            continue
        if str(n_cand.get("privacy_level") or "").lower() == "private":
            continue
        if not _is_unlocked_indoor(nid_cand):
            continue
        nm_low = str(n_cand.get("name") or nid_cand).lower()
        is_pub_shelter = any(k in nm_low for k in _SHELTER_KW)
        if base_zone and _root_zone_id_sh(nid_cand) == base_zone and is_pub_shelter:
            same_zone_cands.append(nid_cand)
        elif is_pub_shelter:
            any_zone_cands.append(nid_cand)

    pool = sorted(same_zone_cands) or sorted(any_zone_cands)
    if pool:
        npc_ident = str(npc.get("npc_key") or npc.get("npc_id") or npc.get("name") or "")
        idx = int.from_bytes(
            hashlib.blake2b(f"storm_shelter:{session_id}:{current_day}:{npc_ident}".encode("utf-8"), digest_size=8).digest(),
            "big",
        ) % len(pool)
        return pool[idx]
    if sanctuary_nid and _is_unlocked_indoor(sanctuary_nid):
        return sanctuary_nid
    return ""


def _is_outdoor_hub_during_storm(
    session_id: int,
    scen_key: str,
    current_day: int,
    current_minute: Optional[int],
    hub_nid: str,
) -> bool:
    """True when an extreme storm is active and ``hub_nid`` is an exposed outdoor node."""
    if not session_id or not hub_nid:
        return False
    try:
        from mechanics.world.calendar import is_scene_sheltered_or_indoor

        safe_min = int(720 if current_minute is None else current_minute) % 1440
        is_storm, _ = _is_extreme_weather_shelter_active(int(session_id), scen_key, int(current_day or 1), safe_min)
        if not is_storm:
            return False
        hub_node = db.get_world_node(int(session_id), str(hub_nid))
        return not is_scene_sheltered_or_indoor(
            None,
            current_node=hub_node if isinstance(hub_node, dict) else None,
            location=str((hub_node or {}).get("name") or hub_nid) if isinstance(hub_node, dict) else str(hub_nid),
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return False


def resolve_storm_shelter_for_location(
    session_id: int,
    target_node_id: str,
    *,
    scen_key: str = "",
    current_day: int = 1,
    current_minute: Optional[int] = None,
    same_zone_only: bool = True,
    seed_key: str = "",
) -> Tuple[str, str]:
    """Return ``(shelter_node_id, shelter_name)`` for an outdoor target during an extreme storm.

    Picks a deterministic unlocked, non-private indoor public shelter in the same zone as
    ``target_node_id``. Returns ``("", "")`` when no storm is active, the target is already
    sheltered, or (with ``same_zone_only``) no shelter exists in that zone (pure wilderness).
    """
    if not session_id or not target_node_id:
        return "", ""
    try:
        from mechanics.world.calendar import is_scene_sheltered_or_indoor
        from mechanics.world.events.modifiers import is_node_locked_by_event

        sess = db.get_session_meta(int(session_id)) or {}
        eff_scen = str(scen_key or sess.get("scenario") or "fantasy")
        safe_min = int(720 if current_minute is None else current_minute) % 1440
        is_storm, _ = _is_extreme_weather_shelter_active(
            int(session_id), eff_scen, int(current_day or 1), safe_min, session=sess
        )
        if not is_storm:
            return "", ""
        all_nodes = db.get_session_world_nodes(int(session_id)) or []
        nodes_by_id = {str(n["node_id"]): n for n in all_nodes if isinstance(n, dict) and n.get("node_id")}
        tgt = nodes_by_id.get(str(target_node_id))
        if tgt is None or is_scene_sheltered_or_indoor(None, current_node=tgt, location=str(tgt.get("name") or target_node_id)):
            return "", ""
        ev_list = db.get_world_events(int(session_id), entity_type="macro_event") or []

        def _root_zone(nid_str: str) -> str:
            cur = nid_str
            for _ in range(5):
                obj = nodes_by_id.get(cur)
                if not obj:
                    break
                if str(obj.get("node_type") or "").upper() == "ZONE":
                    return str(obj["node_id"])
                cur = str(obj.get("parent_id") or "")
                if not cur:
                    break
            return ""

        tgt_zone = _root_zone(str(target_node_id))
        _SHELTER_KW = ("cafe", "tavern", "inn", "lounge", "library", "common", "lobby", "sanctuary", "hall", "shop")
        cands: List[str] = []
        for nid_c, n_c in nodes_by_id.items():
            if str(n_c.get("node_type") or "").upper() not in ("FACILITY", "ROOM"):
                continue
            if str(n_c.get("privacy_level") or "").lower() == "private":
                continue
            if str(n_c.get("access_tier") or "open").lower() != "open":
                continue
            nm_low = str(n_c.get("name") or nid_c).lower()
            if not any(k in nm_low for k in _SHELTER_KW):
                continue
            if not is_scene_sheltered_or_indoor(None, current_node=n_c, location=str(n_c.get("name") or nid_c)):
                continue
            if ev_list and is_node_locked_by_event(ev_list, nid_c):
                continue
            if same_zone_only and (not tgt_zone or _root_zone(nid_c) != tgt_zone):
                continue
            cands.append(nid_c)
        if not cands:
            return "", ""
        cands.sort()
        idx = int.from_bytes(
            hashlib.blake2b(
                f"storm_rv_shelter:{session_id}:{current_day}:{target_node_id}:{seed_key}".encode("utf-8"),
                digest_size=8,
            ).digest(),
            "big",
        ) % len(cands)
        pick = cands[idx]
        return pick, str((nodes_by_id.get(pick) or {}).get("name") or pick)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return "", ""


def _resolve_calendar_festival_hub_node(
    session_id: int,
    npc: Dict[str, Any],
    scen_key: str,
    current_day: int,
    current_minute: Optional[int],
    base_sched_nid: str,
    *,
    active_events: Optional[List[Dict[str, Any]]] = None,
    sanctuary_nid: str = "",
    session: Optional[Mapping[str, Any]] = None,
) -> str:
    """Deterministically pull eligible non-essential NPCs toward matching festival hub nodes."""
    if not session_id or not isinstance(npc, dict):
        return ""
    try:
        from mechanics.characters.rosters.roster_tags import npc_is_folklore_villager
        from mechanics.system.calendar_context import resolve_session_festival_context
        from mechanics.world.calendar import (
            normalize_season_length,
            parse_calendar_state,
            resolve_calendar_date,
            resolve_festivals_for_date,
        )
        from mechanics.world.events.modifiers import _is_essential_staff_role, is_node_locked_by_event
        from mechanics.world.events.spirit_realm_events import infer_spirit_zone_for_node
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return ""

    if _is_essential_staff_role(npc):
        return ""

    sess_obj = dict(session) if isinstance(session, Mapping) else (db.get_session_meta(int(session_id)) or {})
    safe_min = int(720 if current_minute is None else current_minute) % 1440
    if not (360 <= safe_min < 1320):
        cal_ovr = resolve_calendar_schedule_overrides(
            scen_key=scen_key,
            current_day=int(current_day or 1),
            current_minute=safe_min,
            session=sess_obj or None,
            session_id=int(session_id),
        )
        if not bool(cal_ovr.get("extended_hours_active_now")):
            return ""

    # Fast pure-Python pre-check: avoid world_nodes veil DB scan when no hub-pull festival exists on this date.
    slen = normalize_season_length(sess_obj.get("season_length"))
    cal_state = parse_calendar_state(
        sess_obj.get("calendar_state")
        if isinstance(sess_obj.get("calendar_state"), Mapping)
        else sess_obj.get("calendar_state_json")
    )
    fast_date = resolve_calendar_date(max(1, int(current_day or 1)), season_length=slen, calendar_state=cal_state)
    fast_bundle = resolve_festivals_for_date(fast_date, scen_key, debug_reveal_all=True)
    if not any(
        isinstance(ev, dict)
        and ev.get("kind") in ("landmark", "occult")
        and int(ev.get("crowd_pull_pct") or 0) > 0
        and (ev.get("hub_zone_hints") or [])
        for ev in (fast_bundle.get("all_events") or ())
    ):
        return ""

    f_ctx = resolve_session_festival_context(
        int(session_id),
        session=sess_obj or None,
        current_day=int(current_day or 1),
        include_birthdays=False,
    )
    if f_ctx.get("is_temporal_stasis"):
        return ""

    bundle = f_ctx.get("festival_bundle") or {}
    cand_fests = [
        ev
        for ev in list(bundle.get("landmarks") or []) + list(bundle.get("occult_events") or [])
        if isinstance(ev, dict)
        and not ev.get("is_masked_omen")
        and int(ev.get("crowd_pull_pct") or 0) > 0
        and (ev.get("hub_zone_hints") or [])
    ]
    if not cand_fests:
        return ""
    cand_fests.sort(key=lambda item: (-int(item.get("crowd_pull_pct") or 0), str(item.get("id") or "")))

    is_spirit_npc = bool(
        npc_is_folklore_villager(npc)
        or str(npc.get("folklore_village") or "").strip().lower() in ("kitsune", "bunian", "ghoul", "crossroads")
        or infer_spirit_zone_for_node(str(npc.get("home_node_id") or ""))
        or infer_spirit_zone_for_node(str(base_sched_nid or ""))
    )

    npc_ident = str(npc.get("npc_key") or npc.get("npc_id") or npc.get("name") or "").strip().lower()
    if not npc_ident:
        return ""

    all_nodes = db.get_session_world_nodes(int(session_id)) or []
    if not all_nodes:
        return ""
    nodes_by_id = {str(n["node_id"]): n for n in all_nodes if isinstance(n, dict) and n.get("node_id")}

    def _root_zone_id(nid_str: str) -> str:
        cur = nid_str
        for _ in range(5):
            obj = nodes_by_id.get(cur)
            if not obj:
                break
            if str(obj.get("node_type") or "").upper() == "ZONE":
                return str(obj["node_id"])
            cur = str(obj.get("parent_id") or "")
            if not cur:
                break
        return ""

    _HS_ZONE_ALIASES = {
        "zone_school_main": ("zone_school_main", "zone_school_campus", "bld_school_commons", "zone_school_commons", "zone_school_athletics", "zone_school_arts"),
        "zone_school_campus": ("zone_school_campus", "zone_school_main", "bld_school_commons", "zone_school_commons", "zone_school_athletics", "zone_school_arts"),
        "zone_seaside_beach": ("zone_seaside_beach", "zone_seaside_bay", "zone_sol_harbor_pier", "zone_downtown"),
        "zone_eastern_sanctuary": ("zone_eastern_sanctuary", "zone_recreational_park", "zone_downtown", "zone_sol_nightlife"),
        "zone_sol_harbor_pier": ("zone_sol_harbor_pier", "zone_seaside_bay", "zone_seaside_beach", "zone_downtown"),
        "zone_city_center": ("zone_city_center", "zone_downtown", "zone_sol_shopping_arcade"),
        "zone_sol_shopping_arcade": ("zone_sol_shopping_arcade", "zone_downtown", "zone_city_center"),
        "zone_sol_nightlife": ("zone_sol_nightlife", "zone_downtown"),
        "zone_downtown": ("zone_downtown", "zone_city_center", "zone_sol_shopping_arcade", "zone_sol_nightlife"),
        "zone_woods_reserve": ("zone_woods_reserve", "zone_recreational_park"),
        "zone_capital_city": ("zone_capital_city", "zone_capital_city_isekai", "zone_central_plains"),
        "zone_capital_city_isekai": ("zone_capital_city_isekai", "zone_capital_city"),
    }
    _RESIDENTIAL_PREFIXES = (
        "loc_player_house",
        "sub_player_bedroom",
        "fac_agency_residence",
        "fac_npc_res_",
        "sub_npc_res_",
        "sub_npc_ent_",
        "sub_npc_bed_",
        "loc_nsfw_",
        "loc_abandoned_",
    )

    for fest in cand_fests:
        hints = [str(z).strip().lower() for z in (fest.get("hub_zone_hints") or []) if str(z).strip()]
        rev_vk = str(fest.get("reveal_village_key") or "").strip().lower()
        is_spirit_fest = bool(
            rev_vk in ("kitsune", "bunian", "ghoul", "spirit_realm")
            or any(h.startswith("zone_spirit_") or "spirit_realm" in h for h in hints)
        )
        # Skip Spirit Realm villagers on mortal holidays and mortal NPCs on Spirit Realm holidays.
        if is_spirit_npc and not any(h.startswith("zone_spirit_") for h in hints) and not is_spirit_fest:
            continue
        if (not is_spirit_npc) and is_spirit_fest:
            continue

        pull_pct = int(fest.get("crowd_pull_pct") or 0)
        digest = hashlib.blake2b(
            f"fest_hub:{int(session_id)}:{int(current_day or 1)}:{fest.get('id')}:{npc_ident}".encode(
                "utf-8", errors="replace"
            ),
            digest_size=8,
        ).digest()
        bucket = int.from_bytes(digest, "big") % 100
        if bucket >= pull_pct:
            continue

        expanded_hints: List[str] = []
        for h in hints:
            for al in _HS_ZONE_ALIASES.get(h, (h,)):
                if al not in expanded_hints:
                    expanded_hints.append(al)

        cand_nodes: List[str] = []
        for h in expanded_hints:
            is_h_spirit = h.startswith("zone_spirit_") or bool(infer_spirit_zone_for_node(h))
            if is_spirit_npc != is_h_spirit:
                continue
            for n in all_nodes:
                nid = str(n.get("node_id") or "")
                low_nid = nid.lower()
                ntype = str(n.get("node_type") or "").upper()
                if not nid or ntype not in ("FACILITY", "ROOM"):
                    continue
                if low_nid.startswith(_RESIDENTIAL_PREFIXES):
                    continue
                if str(n.get("access_tier") or "open").lower() != "open":
                    continue
                if str(n.get("privacy_level") or "").lower() == "private":
                    continue
                z_id = _root_zone_id(nid).lower()
                p_id = str(n.get("parent_id") or "").lower()
                if z_id == h or p_id == h or low_nid == h:
                    if active_events and is_node_locked_by_event(
                        active_events, nid, safe_sanctuary_node_id=sanctuary_nid
                    ):
                        continue
                    cand_nodes.append(nid)
            if cand_nodes:
                break

        if cand_nodes:
            is_storm_fest, _ = _is_extreme_weather_shelter_active(
                int(session_id), scen_key, int(current_day or 1), safe_min
            )
            eff_cands = cand_nodes
            if is_storm_fest:
                from mechanics.world.calendar import is_scene_sheltered_or_indoor

                indoor_cands = [
                    nid_c
                    for nid_c in cand_nodes
                    if is_scene_sheltered_or_indoor(
                        None,
                        current_node=nodes_by_id.get(nid_c),
                        location=str((nodes_by_id.get(nid_c) or {}).get("name") or nid_c),
                    )
                ]
                if indoor_cands:
                    eff_cands = indoor_cands
            pick_idx = int.from_bytes(
                hashlib.blake2b(f"fest_hub_pick:{fest.get('id')}:{npc_ident}".encode("utf-8"), digest_size=8).digest(),
                "big",
            ) % len(eff_cands)
            return eff_cands[pick_idx]

    return ""


def get_npc_scheduled_node_id(
    npc: Dict[str, Any],
    current_minute: int = 480,
    scen_key: str = "fantasy",
    time_slot: str = "",
    current_day: int = 1,
    session_id: Optional[int] = None,
    story_waypoints: Optional[List[Dict[str, Any]]] = None,
    active_events: Optional[List[Dict[str, Any]]] = None,
    *,
    calendar_ctx: Any = None,
) -> str:
    """Returns the canonical node_id where the NPC is scheduled at (current_minute, current_day) or time_slot."""
    story_nid = ""
    date_nid = ""
    if session_id:
        npc_nm_clean = str(npc.get("name") or "").strip().lower()
        if npc_nm_clean:
            try:
                if story_waypoints is not None:
                    sq_wp = story_waypoints
                else:
                    sq_wp = db.get_story_active_waypoints_for_schedule(int(session_id))
                for r in sq_wp:
                    blob = f"{r['stage_label'] or ''} {r['objective'] or ''}".lower()
                    if npc_nm_clean in blob:
                        story_nid = str(r["target_node_id"])
                        break
            except Exception:
                pass
        try:
            from mechanics.system.commitments_engine import inject_npc_schedule_overrides
            npc_id = str(npc.get("npc_id") or npc.get("name") or "").strip().lower().replace(" ", "_")
            override = inject_npc_schedule_overrides(session_id, npc_id, current_day, current_minute)
            if override and override.get("node_id"):
                date_nid = str(override["node_id"])
        except Exception:
            pass
        if story_nid:
            return story_nid
        if date_nid:
            return date_nid

    valid_blocks = (
        "morning", "lunch", "afternoon", "evening", "night",
        "commute", "class_afternoon", "extracurricular"
    )
    ts_low = str(time_slot or "").lower().strip()
    if ts_low in valid_blocks:
        block_key = ts_low
    else:
        block_key = get_detailed_npc_time_phase(
            current_minute, current_day=current_day, scen_key=scen_key, calendar_ctx=calendar_ctx
        )
    node_sched = get_npc_schedule_node_ids(
        npc,
        scen_key=scen_key,
        current_day=current_day,
        current_minute=current_minute,
        session_id=session_id,
        calendar_ctx=calendar_ctx,
        active_events=active_events,
    )
    base_sched_nid = node_sched.get(block_key, node_sched.get(get_time_block_key(current_minute), node_sched.get("morning", "loc_homeroom")))

    in_mandatory_class = (
        is_high_school_setting(scen_key)
        and (not is_weekend(current_day))
        and (not _is_school_break_day(
            scen_key, current_day, current_minute, session_id,
            calendar_ctx=calendar_ctx, active_events=active_events,
        ))
        and block_key in ("morning", "class_afternoon")
    )
    if session_id or calendar_ctx is not None:
        ev_list: Optional[List[Dict[str, Any]]] = None
        sanctuary_nid = str(getattr(calendar_ctx, "sanctuary_nid", "") or "") if calendar_ctx is not None else ""
        try:
            from mechanics.world.events.modifiers import is_node_locked_by_event, resolve_npc_stationing_with_events
            ev_list = (
                active_events
                if active_events is not None
                else (db.get_world_events(session_id, entity_type="macro_event") if session_id else None)
            )
            if ev_list:
                if not sanctuary_nid and session_id:
                    from mechanics.world.locations.access_gate import get_designated_hub_sanctuary_node_id
                    sanctuary_nid = get_designated_hub_sanctuary_node_id(session_id)
                if is_node_locked_by_event(ev_list, base_sched_nid, safe_sanctuary_node_id=sanctuary_nid):
                    return resolve_npc_stationing_with_events(
                        ev_list,
                        npc,
                        scheduled_node_id=base_sched_nid,
                        date_node_id=date_nid,
                        story_node_id=story_nid,
                        safe_sanctuary_node_id=sanctuary_nid,
                    )
        except Exception:
            ev_list = None

        safe_curr_min = int(480 if current_minute is None else current_minute) % 1440
        is_ext_night = bool(calendar_ctx is not None and getattr(calendar_ctx, "extended_hours_active_now", False))
        # Tier 5 precedence: Crisis Lockdown (above) > Implicated World-Event NPC > Severe Weather Shelter
        # (when the festival hub is outdoor) > Calendar Festival Hub > Generic World-Event Crowd Pull > Base.
        if (
            ev_list
            and not in_mandatory_class
            and (360 <= safe_curr_min < 1320 or is_ext_night)
            and block_key != "night"
        ):
            try:
                from mechanics.world.events.modifiers import find_implicated_event_node

                implicated_nid = find_implicated_event_node(ev_list, npc, safe_sanctuary_node_id=sanctuary_nid)
                if implicated_nid:
                    return implicated_nid
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                pass

        if not in_mandatory_class:
            is_pt_on_shift = False
            if current_minute is not None and is_high_school_setting(scen_key) and not _is_town_citizen_or_youth_peer(npc):
                from mechanics.characters.rosters.town_roster import is_student_on_part_time_shift

                is_pt_on_shift = bool(
                    is_student_on_part_time_shift(
                        npc, current_day, safe_curr_min, session_id=int(session_id or 0), calendar_ctx=calendar_ctx
                    )
                )
            if calendar_ctx is not None:
                from mechanics.world.presence.calendar_schedule_ctx import resolve_npc_calendar_redirect

                eff_cal_nid, ov_reason, _ = resolve_npc_calendar_redirect(
                    calendar_ctx,
                    npc,
                    base_sched_nid,
                    in_mandatory_class=in_mandatory_class,
                    is_stationary_on_shift=False,
                    is_on_shift=is_pt_on_shift,
                    active_events=ev_list,
                )
                if ov_reason and eff_cal_nid:
                    return eff_cal_nid
            elif session_id:
                _cal_sess_meta = db.get_session_meta(int(session_id)) or {}
                fest_hub_nid = _resolve_calendar_festival_hub_node(
                    int(session_id),
                    npc,
                    scen_key,
                    current_day,
                    current_minute,
                    base_sched_nid,
                    active_events=ev_list,
                    sanctuary_nid=sanctuary_nid,
                    session=_cal_sess_meta,
                )
                if fest_hub_nid:
                    if not _is_outdoor_hub_during_storm(int(session_id), scen_key, current_day, current_minute, fest_hub_nid):
                        return fest_hub_nid
                    fest_hub_nid = ""

                shelter_nid = _resolve_severe_weather_shelter_node(
                    int(session_id),
                    npc,
                    scen_key,
                    current_day,
                    current_minute,
                    base_sched_nid,
                    active_events=ev_list,
                    sanctuary_nid=sanctuary_nid,
                    session=_cal_sess_meta,
                )
                if shelter_nid:
                    return shelter_nid

        if ev_list and (360 <= safe_curr_min < 1320 or is_ext_night) and block_key != "night" and not in_mandatory_class:
            try:
                from mechanics.world.events.modifiers import resolve_npc_stationing_with_events
                return resolve_npc_stationing_with_events(
                    ev_list,
                    npc,
                    scheduled_node_id=base_sched_nid,
                    date_node_id=date_nid,
                    story_node_id=story_nid,
                    safe_sanctuary_node_id=sanctuary_nid,
                )
            except Exception:
                pass

    return base_sched_nid


def get_npc_schedule(
    npc: Dict[str, Any],
    scen_key: str = "fantasy",
    session_id: Optional[int] = None,
    current_day: int = 1,
    current_minute: Optional[int] = None,
    *,
    calendar_ctx: Any = None,
) -> Dict[str, str]:
    """
    Deterministically computes a schedule dictionary mapping time blocks to tiered location names.
    Includes standard keys ('morning', 'lunch', 'afternoon', 'evening', 'night') and High School
    phase keys ('commute', 'class_afternoon', 'extracurricular').
    When session_id is provided, resolves canonical node_ids to personalized session place names.
    """
    if not isinstance(npc, dict):
        return {}

    hydrated_npc = npc if npc.get("_db_hydrated") else _hydrate_npc_from_db(npc, session_id)
    name = str(hydrated_npc.get("name") or "NPC").strip()
    basic = hydrated_npc.get("basic_info") or {}
    role = str(hydrated_npc.get("role") or basic.get("role") or hydrated_npc.get("occupation") or "").lower()
    club = str(hydrated_npc.get("club") or basic.get("club") or "").lower()
    primary_fac = str(hydrated_npc.get("primary_facility") or basic.get("primary_facility") or basic.get("location") or "").strip()
    home_loc = str(hydrated_npc.get("residence_location") or basic.get("residence_location") or hydrated_npc.get("home_location") or basic.get("home_location") or "").strip()
    traits = hydrated_npc.get("unlocked_traits") or hydrated_npc.get("traits") or basic.get("traits") or []
    trait_names = [str(t.get("name") if isinstance(t, dict) else t).lower() for t in traits if t]

    seed_val = int(hashlib.md5(f"{name}_{role}_{club}".encode("utf-8")).hexdigest(), 16)
    is_school = is_high_school_setting(scen_key)
    is_anom_hs_s = False
    try:
        from content import scenario_data
        is_anom_hs_s = bool(scenario_data.is_anomalous_high_school_scenario(scen_key))
    except Exception:
        is_anom_hs_s = ("anomalous_high_school" in str(scen_key or "").lower())
    is_spec_s = bool(
        hydrated_npc.get("is_special_agent")
        or basic.get("is_special_agent")
        or str(hydrated_npc.get("anomalous_npc_tag") or basic.get("anomalous_npc_tag") or "").lower() == "special_agent"
    )
    is_stu_s = bool(hydrated_npc.get("is_student_agent") or basic.get("is_student_agent"))
    from mechanics.characters.rosters.roster_tags import _is_agent_tier_grade, is_student_age_group

    grade_s_low = str(hydrated_npc.get("grade") or basic.get("grade") or "").strip().lower()
    age_s_low = str(hydrated_npc.get("age_group") or basic.get("age_group") or "").strip().lower()
    is_teen_s = bool(
        is_stu_s
        or is_student_age_group(age_s_low)
        or age_s_low == "student"
        or (not _is_agent_tier_grade(grade_s_low) and any(g in grade_s_low for g in ("freshman", "sophomore", "junior", "senior")))
    )
    if is_anom_hs_s and is_spec_s and not is_teen_s:
        is_school = False
    weekend = is_weekend(current_day) or (
        is_school and _is_school_break_day(scen_key, current_day, current_minute, session_id, calendar_ctx=calendar_ctx)
    )

    node_sched = get_npc_schedule_node_ids(
        hydrated_npc,
        scen_key=scen_key,
        current_day=current_day,
        current_minute=current_minute,
        session_id=session_id,
        calendar_ctx=calendar_ctx,
    )
    schedule: Dict[str, str] = {}
    origin_s = str(hydrated_npc.get("origin") or basic.get("origin") or "").strip().lower()
    is_anchor_npc = bool(
        (origin_s in _ANCHOR_ORIGINS and origin_s != "legacy_adapter")
        or (origin_s != "legacy_adapter" and (hydrated_npc.get("use_anchor_schedule") or basic.get("use_anchor_schedule")))
    )

    if is_anchor_npc and node_sched:
        for blk, nid in node_sched.items():
            clean_nid = str(nid or "").strip()
            if clean_nid == SHARED_ABSTRACT_RESIDENCE_NODE:
                schedule[blk] = "Residential District (Unknown Address)"
            elif clean_nid == "loc_rival_academy_away":
                schedule[blk] = "Neighboring St. Jude's High School (In Class)"
            elif clean_nid in _HS_NODE_FALLBACK_PATHS:
                schedule[blk] = _HS_NODE_FALLBACK_PATHS[clean_nid]
            elif any(clean_nid.lower().startswith(p) for p in ("sub_npc_res_", "fac_npc_res_", "npc_res_")):
                schedule[blk] = home_loc or "Private Residence"
            else:
                trimmed = clean_nid
                for p in ("sub_", "fac_", "loc_", "zone_"):
                    if trimmed.lower().startswith(p):
                        trimmed = trimmed[len(p):]
                        break
                schedule[blk] = trimmed.replace("_", " ").strip().title() or (home_loc or "Local Area")

    elif is_school:
        if _is_town_citizen_or_youth_peer(hydrated_npc):
            sec_fac = str(hydrated_npc.get("secondary_facility") or basic.get("secondary_facility") or "").strip()
            for blk, nid in node_sched.items():
                if nid == str(hydrated_npc.get("primary_node_id") or "") and primary_fac:
                    schedule[blk] = primary_fac
                elif nid == str(hydrated_npc.get("secondary_node_id") or "") and sec_fac:
                    schedule[blk] = sec_fac
                elif nid in _HS_NODE_FALLBACK_PATHS:
                    schedule[blk] = _HS_NODE_FALLBACK_PATHS[nid]
                elif nid == "loc_downtown_office_away":
                    schedule[blk] = "Metropolitan Office District (Away on Workday Commute)"
                elif nid == "loc_rival_academy_away":
                    schedule[blk] = "Neighboring St. Jude's High School (In Class)"
                else:
                    schedule[blk] = home_loc or "Residential Neighborhood ➔ Private Residence"
        else:
            grade_val = str(hydrated_npc.get("grade") or basic.get("grade") or "").strip()
            clique_val = str(hydrated_npc.get("clique") or basic.get("clique") or "").strip()
            clique_low = clique_val.lower()
            _, club_path = _resolve_school_extracurricular_node(
                role, club, trait_names, seed_val, primary_fac=primary_fac, clique=clique_low
            )
            grade_low = grade_val.lower()
            is_student = any(g in grade_low for g in ("freshman", "sophomore", "junior", "senior", "student", "peer"))
            is_faculty = (not is_student) and (
                grade_low in ("faculty", "staff", "citizen")
                or any(
                    w in role for w in ("teacher", "staff", "principal", "counselor", "nurse", "librarian", "coach", "custodian", "chef", "dean", "security", "gatekeeper", "patrol")
                )
                or ("guard" in role and "basketball" not in role)
            )
            _, student_cls_path = _resolve_student_classroom_node_and_path(hydrated_npc, primary_fac=primary_fac)
            sec_fac = str(npc.get("secondary_facility") or basic.get("secondary_facility") or "").strip()

            for blk, nid in node_sched.items():
                if nid in ("loc_homeroom", "loc_freshman_class", "loc_sophomore_class", "loc_junior_class", "loc_senior_class"):
                    if not is_faculty and nid == "loc_homeroom" and "homeroom" in primary_fac.lower():
                        schedule[blk] = primary_fac
                    else:
                        schedule[blk] = _HS_NODE_FALLBACK_PATHS.get(nid, student_cls_path)
                elif nid in _HS_NODE_FALLBACK_PATHS:
                    fb_p = _HS_NODE_FALLBACK_PATHS[nid]
                    leaf_kw = fb_p.split(" ➔ ")[-1].lower()
                    if primary_fac and leaf_kw in primary_fac.lower():
                        schedule[blk] = primary_fac
                    elif sec_fac and leaf_kw in sec_fac.lower():
                        schedule[blk] = sec_fac
                    elif blk in ("extracurricular", "afternoon", "evening") and nid not in (
                        "loc_male_shower_room", "loc_female_shower_room", "loc_nsfw_faction_hq", "loc_school_infirmary"
                    ) and club_path and leaf_kw in club_path.lower():
                        schedule[blk] = club_path
                    else:
                        schedule[blk] = fb_p
                elif nid == str(hydrated_npc.get("secondary_node_id") or basic.get("secondary_node_id") or "") and sec_fac:
                    schedule[blk] = sec_fac
                else:
                    schedule[blk] = home_loc or "Residential Neighborhood ➔ Residential Area"

    elif _is_anomalous_incursions_setting(scen_key):
        prof = _resolve_anomalous_npc_profile(npc, seed_val)
        p_path = prof["primary_path"]
        s_path = prof["secondary_path"]
        fac_id = prof["faction_id"]
        night_watch = is_npc_nocturnal_or_night_shift(hydrated_npc, scen_key=scen_key, current_day=current_day, session_id=session_id)
        is_tp_hangout = str(prof["secondary_node_id"]).startswith("loc_tp_")

        if fac_id in ("cult_faction", "clandestine_faction"):
            day_cover_path = (
                "Uptown District ➔ Uptown Roastery & Rare Bookshop ➔ Leather-Armchair Rare Book Mezzanine"
                if is_tp_hangout
                else s_path
            )
            schedule["morning"] = day_cover_path if ((seed_val + current_day) % 2 == 0) else p_path
            schedule["lunch"] = day_cover_path
            schedule["afternoon"] = day_cover_path
            schedule["evening"] = p_path
            schedule["night"] = s_path if is_tp_hangout else p_path
        elif fac_id == "monastic_order":
            is_student_acolyte = (prof["secondary_node_id"] == "loc_school_rooftop")
            is_subway_monk = (prof["secondary_node_id"] == "sub_uc_brass_rotunda")
            schedule["morning"] = s_path if (is_student_acolyte and not weekend) else p_path
            schedule["lunch"] = s_path if (is_student_acolyte and not weekend) else "Sacred Mountain Sanctuary & Onsen Quarter ➔ Eastern Grand Temple & Sanctuary ➔ Zen Rock Garden & Bamboo Tea House"
            schedule["afternoon"] = p_path if (not weekend or ((seed_val + current_day) % 2 == 0)) else s_path
            schedule["evening"] = p_path if (is_student_acolyte and not weekend) else s_path
            schedule["night"] = s_path if is_subway_monk else (p_path if night_watch else (home_loc or "Sacred Mountain Sanctuary & Onsen Quarter ➔ Outer Cloister Initiate Quarters"))
        else:
            on_weekend_duty = ((seed_val + current_day) % 2 == 0)
            field_patrol = (prof["agent_tier"] <= 2 and ((seed_val + current_day) % 2 == 0))
            schedule["morning"] = p_path if (not weekend or on_weekend_duty) else s_path
            schedule["lunch"] = p_path if (not weekend and seed_val % 2 == 0) else s_path
            schedule["afternoon"] = (s_path if field_patrol else p_path) if not weekend else (p_path if on_weekend_duty else s_path)
            schedule["evening"] = s_path
            if not night_watch and not home_loc and fac_id == "public_agency":
                from ..locations import get_session_agency_residence_name
                _dyn_res_name = get_session_agency_residence_name(int(session_id or 0), scen_key)
                schedule["night"] = f"Downtown Central City Center ➔ {_dyn_res_name}"
            else:
                schedule["night"] = p_path if night_watch else (home_loc or "Downtown ➔ Private Apartment")

        schedule.setdefault("commute", schedule.get("morning", p_path))
        schedule.setdefault("class_afternoon", schedule.get("afternoon", p_path))
        schedule.setdefault("extracurricular", schedule.get("evening", s_path))

    else:
        base_primary = primary_fac or "Adventurer's Guild ➔ Guild Hall"
        schedule["morning"] = base_primary

        lunch_opts = [
            "Local Tavern ➔ Common Room",
            "Market Square ➔ Open Plaza",
            base_primary,
        ]
        schedule["lunch"] = lunch_opts[seed_val % len(lunch_opts)]

        if any(w in role for w in ("guard", "knight", "soldier", "paladin")):
            schedule["afternoon"] = "Town Barracks ➔ Training Grounds"
        elif any(w in role for w in ("merchant", "shopkeeper", "vendor")):
            schedule["afternoon"] = "Market Square ➔ Trading Stall"
        elif any(w in role for w in ("scholar", "mage", "wizard", "alchemist")):
            schedule["afternoon"] = "Arcane Archives ➔ Study Alcove"
        else:
            afternoon_opts = [
                "Adventurer's Guild ➔ Quest Board",
                "Market Square ➔ Crafting District",
                base_primary,
            ]
            schedule["afternoon"] = afternoon_opts[seed_val % len(afternoon_opts)]

        schedule["evening"] = "Local Tavern ➔ Corner Booth"
        schedule["night"] = home_loc or "Tavern Inn ➔ Guest Quarters"

    # If session_id or preloaded calendar_ctx nodes exist, overlay resolved world_nodes paths and Circadian Crisis Shifts
    if session_id or (calendar_ctx is not None and getattr(calendar_ctx, "nodes_by_id", None)):
        if calendar_ctx is not None and getattr(calendar_ctx, "nodes_by_id", None):
            node_map = {str(k): v for k, v in calendar_ctx.nodes_by_id.items()}
        elif session_id:
            session_nodes = db.get_session_world_nodes(session_id) or []
            node_map = {n["node_id"]: n for n in session_nodes} if session_nodes else {}
        else:
            node_map = {}

        def _fmt_node_path(nid_key: str) -> str:
            if nid_key not in node_map:
                return ""
            n_obj = node_map[nid_key]
            if n_obj.get("parent_id") and n_obj["parent_id"] in node_map:
                parent_obj = node_map[n_obj["parent_id"]]
                if parent_obj.get("parent_id") and parent_obj["parent_id"] in node_map:
                    grand_obj = node_map[parent_obj["parent_id"]]
                    return f"{grand_obj['name']} ➔ {parent_obj['name']} ➔ {n_obj['name']}"
                return f"{parent_obj['name']} ➔ {n_obj['name']}"
            return str(n_obj.get("name") or "")

        if node_map:
            resolved_schedule: Dict[str, str] = {}
            for block, nid in node_sched.items():
                fmt_p = _fmt_node_path(nid)
                if fmt_p:
                    resolved_schedule[block] = fmt_p
            if resolved_schedule:
                schedule.update(resolved_schedule)

        # Circadian Crisis Shifts: evacuate/reroute non-enforcer NPCs out of locked-down or Peak-scarred facilities
        if session_id:
            try:
                ev_list = db.get_world_events(session_id, entity_type="macro_event") or []
                crisis_events = [
                    ev
                    for ev in ev_list
                    if isinstance(ev, dict)
                    and ev.get("status") == "active"
                    and (
                        (ev.get("modifiers") or {}).get("is_locked")
                        or (ev.get("modifiers") or {}).get("lockdown_nodes")
                        or (ev.get("modifiers") or {}).get("martial_law_lockdown")
                        or (ev.get("metadata") or {}).get("scar_tier") == "peak"
                    )
                ]
                if crisis_events and not any(w in role for w in ("inquisitor", "enforcer", "warden", "sentinel", "occupier")):
                    from mechanics.world.locations.access_gate import get_designated_hub_sanctuary_node_id
                    from mechanics.world.events.modifiers import is_node_locked_by_event

                    sanctuary_nid = (
                        str(getattr(calendar_ctx, "sanctuary_nid", "") or "")
                        if calendar_ctx is not None
                        else get_designated_hub_sanctuary_node_id(int(session_id))
                    )
                    sanc_target_nid = sanctuary_nid
                    if sanctuary_nid and node_map:
                        open_rooms = [
                            n["node_id"]
                            for n in node_map.values()
                            if str(n.get("parent_id") or "") == sanctuary_nid
                            and str(n.get("access_tier") or "open").lower() == "open"
                        ]
                        if open_rooms:
                            sanc_target_nid = open_rooms[0]
                    sanctuary_path = _fmt_node_path(sanc_target_nid) if sanc_target_nid else ""
                    if sanctuary_path:
                        cur_ch = int(db.get_session_chapter(int(session_id)) or 1)
                        martial_curfew = cur_ch in (8, 9) and any(
                            bool((ev.get("modifiers") or {}).get("martial_law_lockdown")) for ev in crisis_events
                        )
                        for block, loc_str in list(schedule.items()):
                            if node_sched.get(block) == SHARED_ABSTRACT_RESIDENCE_NODE:
                                continue
                            loc_low = str(loc_str or "").strip().lower()
                            loc_nid = node_sched.get(block) or (
                                db.resolve_node_id_from_location(int(session_id), loc_str) if loc_str else ""
                            ) or ""
                            fac_nid = (
                                str(node_map[loc_nid].get("parent_id") or "")
                                if (loc_nid in node_map and str(node_map[loc_nid].get("node_type") or "").upper() == "ROOM")
                                else loc_nid
                            )
                            if sanctuary_nid and (loc_nid == sanctuary_nid or fac_nid == sanctuary_nid):
                                continue
                            locked_hit = bool(
                                (loc_nid and is_node_locked_by_event(crisis_events, loc_nid, safe_sanctuary_node_id=sanctuary_nid))
                                or (fac_nid and is_node_locked_by_event(crisis_events, fac_nid, safe_sanctuary_node_id=sanctuary_nid))
                            )
                            scar_hit = any(
                                (ev.get("metadata") or {}).get("scar_tier") == "peak"
                                and any(
                                    len(seg.strip()) >= 4 and seg.strip().lower() in loc_low
                                    for seg in str(ev.get("location_name") or "").split("➔")[-1:]
                                )
                                for ev in crisis_events
                            )
                            curfew_hit = bool(martial_curfew and block in ("evening", "night"))
                            if locked_hit or scar_hit or curfew_hit:
                                if block == "night" and home_loc and home_loc.strip().lower() != loc_low:
                                    schedule[block] = home_loc
                                else:
                                    schedule[block] = sanctuary_path
            except Exception:
                pass

    for block, nid in node_sched.items():
        if nid == SHARED_ABSTRACT_RESIDENCE_NODE and block in schedule:
            schedule[block] = "Residential District (Unknown Address)"

    return schedule


def get_npc_scheduled_location(
    npc: Dict[str, Any],
    current_minute: int = 480,
    scen_key: str = "fantasy",
    time_slot: str = "",
    session_id: Optional[int] = None,
    current_day: int = 1,
    *,
    calendar_ctx: Any = None,
) -> str:
    """Returns the authoritative scheduled location for the given NPC at (current_minute, current_day) or time_slot."""
    if session_id:
        try:
            from mechanics.system.commitments_engine import inject_npc_schedule_overrides
            npc_id = str(npc.get("npc_id") or npc.get("name") or "").strip().lower().replace(" ", "_")
            override = inject_npc_schedule_overrides(session_id, npc_id, current_day, current_minute)
            if override and override.get("location"):
                return override["location"]
        except Exception:
            pass

    valid_blocks = (
        "morning", "lunch", "afternoon", "evening", "night",
        "commute", "class_afternoon", "extracurricular"
    )
    ts_low = str(time_slot or "").lower().strip()
    if ts_low in valid_blocks:
        block_key = ts_low
    else:
        block_key = get_detailed_npc_time_phase(
            current_minute, current_day=current_day, scen_key=scen_key, calendar_ctx=calendar_ctx
        )
    if calendar_ctx is not None:
        eff_nid = get_npc_scheduled_node_id(
            npc,
            current_minute=current_minute,
            scen_key=scen_key,
            time_slot=time_slot,
            current_day=current_day,
            session_id=session_id,
            calendar_ctx=calendar_ctx,
        )
        if eff_nid == SHARED_ABSTRACT_RESIDENCE_NODE:
            return "Residential District (Unknown Address)"
        nodes_map = getattr(calendar_ctx, "nodes_by_id", None) or {}
        if eff_nid and eff_nid in nodes_map:
            n_obj = nodes_map[eff_nid]
            p_id = str(n_obj.get("parent_id") or "")
            p_obj = nodes_map.get(p_id) if p_id else None
            gp_id = str(p_obj.get("parent_id") or "") if isinstance(p_obj, Mapping) else ""
            gp_obj = nodes_map.get(gp_id) if gp_id else None
            if isinstance(gp_obj, Mapping) and isinstance(p_obj, Mapping):
                return f"{gp_obj.get('name', '')} ➔ {p_obj.get('name', '')} ➔ {n_obj.get('name', '')}".strip(" ➔")
            if isinstance(p_obj, Mapping):
                return f"{p_obj.get('name', '')} ➔ {n_obj.get('name', '')}".strip(" ➔")
            return str(n_obj.get("name") or "")
    sched = get_npc_schedule(
        npc,
        scen_key=scen_key,
        session_id=session_id,
        current_day=current_day,
        current_minute=current_minute,
        calendar_ctx=calendar_ctx,
    )
    return sched.get(block_key, sched.get(get_time_block_key(current_minute), sched.get("morning", "")))


def is_npc_eligible_for_private_room(
    npc_name: str,
    session: dict,
    node_id: str = "",
) -> bool:
    """
    Checks if an NPC is eligible to be physically present inside a private, restricted,
    or discreet room (Decision 4 - Micro Social JIT Dispatch & Private Room Shield):
      1. Active dialogue partner with the player
      2. Active rendezvous commitment scheduled for this time/location
      3. Companion with elevated affinity (affinity >= 40) or romance track
      4. Station authority: NPC is resident/owner or assigned official (e.g., nurse, dorm resident)
    """
    if not npc_name:
        return False
    nm_low = str(npc_name).strip().lower()

    # 1. Active dialogue partner
    active_partners = [str(p).strip().lower() for p in (session.get("dialogue_partners") or [])]
    if session.get("dialogue_partner"):
        active_partners.append(str(session["dialogue_partner"]).strip().lower())
    if nm_low in active_partners:
        return True

    # 2. Traveling companion check
    comps = session.get("temporary_companions") or []
    for c in comps:
        if isinstance(c, dict):
            c_name = str(c.get("name") or "").strip().lower()
            if c_name == nm_low or nm_low in c_name:
                if c.get("is_romantic") or int(c.get("affinity", 0) or 0) >= 40:
                    return True

    # 3. Rendezvous commitments check
    session_id = session.get("id") or session.get("session_id")
    if session_id:
        nm_slug = re.sub(r"[^a-z0-9]+", "_", nm_low).strip("_")
        nm_forms = {k for k in (nm_low, nm_slug) if k}
        active_rv_statuses = ("active", "confirmed", "in_progress", "pending", "approaching", "arrived")
        try:
            rows = [
                r
                for r in (db.get_all_session_commitments(int(session_id)) or ())
                if str(r.get("commitment_type") or "") == "rendezvous"
            ]
            for r in rows:
                if str(r["status"] or "").strip().lower() not in active_rv_statuses:
                    continue
                t_ent = str(r["target_entity"] or "").strip().lower()
                t_forms = {k for k in (t_ent, t_ent.replace("_", " "), re.sub(r"[^a-z0-9]+", "_", t_ent).strip("_")) if k}
                if nm_forms & t_forms:
                    return True
                p_raw = r["participants_json"]
                if isinstance(p_raw, str) and p_raw.strip():
                    try:
                        p_list = json.loads(p_raw)
                    except (ValueError, TypeError):
                        p_list = []
                else:
                    p_list = p_raw if isinstance(p_raw, list) else []
                for p in p_list:
                    vals = (
                        (p.get("person_key"), p.get("npc_id"), p.get("name"), p.get("npc_name"))
                        if isinstance(p, dict)
                        else (p,)
                    )
                    for v in vals:
                        vs = str(v or "").strip().lower()
                        if not vs or vs == "player" or vs.startswith("player:"):
                            continue
                        v_forms = {k for k in (vs, vs.replace("_", " "), re.sub(r"[^a-z0-9]+", "_", vs).strip("_")) if k}
                        if nm_forms & v_forms:
                            return True
        except Exception:
            pass

    # 4. Spare-key home access & station authority check
    if node_id and session_id:
        try:
            from mechanics.world.locations.access_gate import has_npc_authority_for_node
            from mechanics.world.locations.residences import (
                get_player_owned_or_starter_property_for_node,
                is_npc_active_spare_key_holder,
            )

            prop = get_player_owned_or_starter_property_for_node(int(session_id), node_id, session=session)
            if prop and not prop.get("is_starter"):
                if is_npc_active_spare_key_holder(int(session_id), npc_name, prop.get("spare_keys") or {}):
                    return True

            node_obj = db.get_world_node(int(session_id), node_id)
            if node_obj:
                parent_obj = db.get_world_node(int(session_id), node_obj["parent_id"]) if node_obj.get("parent_id") else None
                npc_obj = _hydrate_npc_from_db({"name": npc_name}, int(session_id))
                if node_id in ("sub_kitsune_sovereign_pavilion", "sub_bunian_royal_istana"):
                    n_bi = npc_obj.get("basic_info") if isinstance(npc_obj.get("basic_info"), dict) else {}
                    if n_bi.get("is_sovereign") or n_bi.get("is_royal_heir"):
                        if (node_id == "sub_kitsune_sovereign_pavilion" and n_bi.get("folklore_village") == "kitsune") or (
                            node_id == "sub_bunian_royal_istana" and n_bi.get("folklore_village") == "bunian"
                        ):
                            return True
                if has_npc_authority_for_node(npc_obj, node_obj, parent_obj):
                    return True
        except Exception:
            pass

    return False


def dispatch_micro_social_npcs(
    session_id: int,
    node_id: str,
    session: dict,
) -> list[dict]:
    """
    Dispatches JIT micro-social NPCs into private/discreet nodes based on ongoing
    affinity, commitments, and companion status, filtering out ambient crowds.
    """
    if not session_id or not node_id:
        return []
    eligible: list[dict] = []
    comps = session.get("temporary_companions") or []
    for c in comps:
        if isinstance(c, dict):
            c_nm = c.get("name") or ""
            if is_npc_eligible_for_private_room(c_nm, session, node_id=node_id):
                eligible.append(dict(c))
    return eligible

