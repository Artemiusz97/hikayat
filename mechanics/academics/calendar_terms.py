"""Pure Layer-2 academic term, exam-day, and school-day calendar helpers."""
from __future__ import annotations

from typing import List

from mechanics.world.calendar.constants import (
    normalize_season_key,
    normalize_season_length,
)
from mechanics.world.calendar.festival_engine import (
    resolve_festivals_for_date,
    resolve_year_festivals,
)

from .constants import SEASON_TO_TERM


def get_term_for_season(season: str) -> int:
    """Map a calendar season (`autumn`, `winter`, `spring`, `summer`) to term `1..4`."""
    norm = normalize_season_key(season)
    return int(SEASON_TO_TERM.get(norm, 1))


def _is_weekend_day(day_of_season: int) -> bool:
    """Return True when `day_of_season` (1-indexed, Day 1 = Monday) falls on Saturday or Sunday."""
    return (max(1, int(day_of_season)) - 1) % 7 in (5, 6)


def _active_school_weekdays_in_term(
    year: int,
    season: str,
    season_length: int,
    scenario_key: str = "high_school_drama",
) -> List[int]:
    """Return sorted `day_of_season` integers that are non-weekend, non-suspended school weekdays."""
    safe_year = max(1, int(year or 1))
    slen = normalize_season_length(season_length)
    norm_season = normalize_season_key(season)
    year_plan = resolve_year_festivals(safe_year, slen, scenario_key)

    weekdays: List[int] = []
    for dos in range(1, slen + 1):
        if _is_weekend_day(dos):
            continue
        bundle = resolve_festivals_for_date(
            {
                "year": safe_year,
                "season": norm_season,
                "day_of_season": dos,
                "season_length": slen,
            },
            scenario_key,
            year_plan=year_plan,
        )
        overrides = bundle.get("schedule_overrides") or {}
        if overrides.get("suspend_school_classes"):
            continue
        weekdays.append(dos)
    return weekdays


def get_term_exam_day(
    season: str,
    season_length: int,
    scenario_key: str = "high_school_drama",
    year: int = 1,
) -> int:
    """Return Exam Day (`day_of_season`), defined as the final non-holiday, non-weekend weekday in the term."""
    slen = normalize_season_length(season_length)
    weekdays = _active_school_weekdays_in_term(year, season, slen, scenario_key=scenario_key)
    if weekdays:
        return int(weekdays[-1])
    # Defensive fallback if all days were externally suspended
    for dos in range(slen, 0, -1):
        if not _is_weekend_day(dos):
            return dos
    return slen


def is_term_exam_day(
    year: int,
    season: str,
    day_of_season: int,
    season_length: int,
    scenario_key: str = "high_school_drama",
    permanent_school_break: bool = False,
) -> bool:
    """Return True when the given calendar date is the term's Final Exam Day."""
    if permanent_school_break:
        return False
    slen = normalize_season_length(season_length)
    dos = int(day_of_season or 0)
    if dos < 1 or dos > slen:
        return False
    exam_day = get_term_exam_day(season, slen, scenario_key=scenario_key, year=year)
    return dos == exam_day


def is_regular_school_day(
    year: int,
    season: str,
    day_of_season: int,
    season_length: int,
    scenario_key: str = "high_school_drama",
    permanent_school_break: bool = False,
) -> bool:
    """Return True when classes are in regular session (excludes weekends, suspending holidays, and Exam Day)."""
    if permanent_school_break:
        return False
    slen = normalize_season_length(season_length)
    dos = int(day_of_season or 0)
    if dos < 1 or dos > slen:
        return False
    if _is_weekend_day(dos):
        return False
    weekdays = _active_school_weekdays_in_term(year, season, slen, scenario_key=scenario_key)
    if dos not in weekdays:
        return False
    return dos != int(weekdays[-1])


def count_regular_days_in_term(
    year: int,
    season: str,
    season_length: int,
    scenario_key: str = "high_school_drama",
) -> int:
    """Return the count of regular school days in the term (excluding weekends, holidays, and Exam Day)."""
    weekdays = _active_school_weekdays_in_term(year, season, season_length, scenario_key=scenario_key)
    return max(0, len(weekdays) - 1)


def get_days_until_exam(
    year: int,
    season: str,
    day_of_season: int,
    season_length: int,
    scenario_key: str = "high_school_drama",
) -> int:
    """Return non-negative calendar days remaining from `day_of_season` until Exam Day."""
    exam_day = get_term_exam_day(season, season_length, scenario_key=scenario_key, year=year)
    return max(0, exam_day - int(day_of_season or 1))


__all__ = [
    "get_term_for_season",
    "get_term_exam_day",
    "is_regular_school_day",
    "is_term_exam_day",
    "count_regular_days_in_term",
    "get_days_until_exam",
]
