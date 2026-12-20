"""Pure Layer-2 academic engine: constants, term calendar, timetable, and rollback replay."""
from __future__ import annotations

from .calendar_terms import (
    count_regular_days_in_term,
    get_days_until_exam,
    get_term_exam_day,
    get_term_for_season,
    is_regular_school_day,
    is_term_exam_day,
)
from .constants import (
    ACADEMIC_XP,
    EFFORT_POINTS,
    EXCUSED_PASSES_AHS_TERM,
    EXCUSED_PASSES_HS_TERM,
    GRADE_SCALE,
    LATE_PENALTY,
    RUSH_LATE_THRESHOLD,
    SEASON_TO_TERM,
    SESSION_WINDOWS,
    TERM_TO_SEASON,
    TOP_RANK_HONOR_GOLD,
)
from .rollback import rollback_academic_state_after_turn
from .timetable import TIMETABLE_SUBJECTS, resolve_class_slot

__all__ = [
    "ACADEMIC_XP",
    "EFFORT_POINTS",
    "EXCUSED_PASSES_AHS_TERM",
    "EXCUSED_PASSES_HS_TERM",
    "GRADE_SCALE",
    "LATE_PENALTY",
    "RUSH_LATE_THRESHOLD",
    "SEASON_TO_TERM",
    "SESSION_WINDOWS",
    "TERM_TO_SEASON",
    "TIMETABLE_SUBJECTS",
    "TOP_RANK_HONOR_GOLD",
    "count_regular_days_in_term",
    "get_days_until_exam",
    "get_term_exam_day",
    "get_term_for_season",
    "is_regular_school_day",
    "is_term_exam_day",
    "resolve_class_slot",
    "rollback_academic_state_after_turn",
]
