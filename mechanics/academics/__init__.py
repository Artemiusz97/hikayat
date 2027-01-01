"""Pure Layer-2 academic engine: constants, term calendar, timetable, grading, and rollback replay."""
from __future__ import annotations

from .attendance import (
    build_academic_main_sub_objectives,
    build_academics_hud,
    build_school_class_prompt,
    detect_and_apply_missed_sessions,
    file_medical_excuse_for_extraction,
    initialize_academic_session,
    resolve_attend_class,
    resolve_player_homeroom_location,
)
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
from .exams import (
    fast_forward_academics,
    finalize_missed_exam_day,
    register_term_arc_rollover_hook,
    resolve_term_exam,
)
from .grading import (
    compute_term_score,
    compute_year_final_grade,
    recompute_ranks_and_honor_rewards,
    resolve_study,
    score_to_letter,
    seed_homeroom_ranks,
)
from .rollback import rollback_academic_state_after_turn
from .semester_arcs import (
    activate_next_semester_arc_chapter,
    clear_year_campus_scars,
    draw_semester_arcs,
    expire_and_scar_term_arc,
    select_framed_classmate,
)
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
    "activate_next_semester_arc_chapter",
    "build_academic_main_sub_objectives",
    "build_academics_hud",
    "build_school_class_prompt",
    "clear_year_campus_scars",
    "compute_term_score",
    "compute_year_final_grade",
    "count_regular_days_in_term",
    "detect_and_apply_missed_sessions",
    "draw_semester_arcs",
    "expire_and_scar_term_arc",
    "fast_forward_academics",
    "file_medical_excuse_for_extraction",
    "finalize_missed_exam_day",
    "get_days_until_exam",
    "get_term_exam_day",
    "get_term_for_season",
    "initialize_academic_session",
    "is_regular_school_day",
    "is_term_exam_day",
    "recompute_ranks_and_honor_rewards",
    "register_term_arc_rollover_hook",
    "resolve_attend_class",
    "resolve_class_slot",
    "resolve_player_homeroom_location",
    "resolve_study",
    "resolve_term_exam",
    "rollback_academic_state_after_turn",
    "score_to_letter",
    "seed_homeroom_ranks",
    "select_framed_classmate",
]
