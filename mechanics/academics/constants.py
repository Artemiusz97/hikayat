"""Pure Layer-2 constants and grading/effort tables for high school academics."""
from __future__ import annotations

from typing import Dict, Tuple

# Class session minute windows per slot: (early_arrival, bell_start, late_cutoff, session_end)
SESSION_WINDOWS: Dict[int, Tuple[int, int, int, int]] = {
    1: (465, 480, 510, 600),
    2: (765, 780, 810, 900),
}

# Rush/travel late threshold minute for each session slot
RUSH_LATE_THRESHOLD: Dict[int, int] = {
    1: 470,
    2: 770,
}

# Effort & attendance point deltas per resolved slot action
EFFORT_POINTS: Dict[str, float] = {
    "extra": 6.0,
    "regular": 4.0,
    "daydream": 1.0,
    "excused": 2.0,
    "skipped": -4.0,
    "skipped_crackdown": -6.0,
}

# Point deduction applied when attending a session late
LATE_PENALTY: float = 1.0

# Academic XP awards by effort/study mode
ACADEMIC_XP: Dict[str, int] = {
    "extra": 25,
    "regular": 15,
    "daydream": 0,
    "study": 15,
    "skipped": 0,
}

# Termly excused absence passes by scenario variant
EXCUSED_PASSES_AHS_TERM: int = 3
EXCUSED_PASSES_HS_TERM: int = 0

# Honor roll gold reward for top homeroom rank
TOP_RANK_HONOR_GOLD: int = 10

# Canonical descending (minimum_score, letter_grade) scale
GRADE_SCALE: Tuple[Tuple[float, str], ...] = (
    (97.0, "A+"),
    (93.0, "A"),
    (90.0, "A-"),
    (87.0, "B+"),
    (83.0, "B"),
    (80.0, "B-"),
    (77.0, "C+"),
    (73.0, "C"),
    (70.0, "C-"),
    (67.0, "D+"),
    (63.0, "D"),
    (60.0, "D-"),
    (0.0, "F"),
)

# Academic year season-to-term mapping (Autumn starts the school year as Term 1)
SEASON_TO_TERM: Dict[str, int] = {
    "autumn": 1,
    "winter": 2,
    "spring": 3,
    "summer": 4,
}

TERM_TO_SEASON: Dict[int, str] = {
    1: "autumn",
    2: "winter",
    3: "spring",
    4: "summer",
}

__all__ = [
    "SESSION_WINDOWS",
    "RUSH_LATE_THRESHOLD",
    "EFFORT_POINTS",
    "LATE_PENALTY",
    "ACADEMIC_XP",
    "EXCUSED_PASSES_AHS_TERM",
    "EXCUSED_PASSES_HS_TERM",
    "TOP_RANK_HONOR_GOLD",
    "GRADE_SCALE",
    "SEASON_TO_TERM",
    "TERM_TO_SEASON",
]
