"""Deterministic 4-season calendar math, seasonal daylight phases, and mid-campaign resizing."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional, Tuple

from content.data_paths import load_calendar_weather_catalog

from .constants import (
    DAYS_OF_WEEK,
    DAYS_OF_WEEK_SHORT,
    DEFAULT_SEASON_LENGTH,
    SEASONS,
    normalize_season_key,
    normalize_season_length,
    parse_calendar_state,
)


def _season_entry(season: str) -> Dict[str, Any]:
    catalog = load_calendar_weather_catalog()
    seasons = catalog.get("seasons") or {}
    key = normalize_season_key(season)
    return dict(seasons.get(key) or seasons.get("spring") or {})


def get_seasonal_daylight_phases(season: str) -> List[Dict[str, Any]]:
    """Return a copy of the 6 seasonal daylight phase descriptors covering `0..1439`."""
    entry = _season_entry(season)
    return [dict(p) for p in (entry.get("phases") or [])]


def get_seasonal_time_phase(minute: int, season: str = "spring") -> Tuple[str, str, str]:
    """Return `(phase_name, emoji, lighting_description)` adjusted for seasonal sunrise/sunset."""
    try:
        safe_min = int(minute if minute is not None else 480) % 1440
    except (TypeError, ValueError):
        safe_min = 480
    for phase in get_seasonal_daylight_phases(season):
        start = int(phase.get("start", 0))
        end = int(phase.get("end", 1439))
        if start <= safe_min <= end:
            return (
                str(phase.get("name") or "Day"),
                str(phase.get("emoji") or "☀️"),
                str(phase.get("lighting") or "Ambient light"),
            )
    return "Day", "☀️", "Ambient light"


def _safe_int(
    value: Any,
    default: int,
    *,
    min_val: Optional[int] = None,
    max_val: Optional[int] = None,
) -> int:
    """Safely coerce an int-like value (rejecting bool and non-finite floats) with optional bounds."""
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if min_val is not None and parsed < min_val:
        parsed = min_val
    if max_val is not None and parsed > max_val:
        parsed = max_val
    return parsed


def _reduce_day_of_season(day_of_season: int, season_length: int) -> int:
    """Reduce `day_of_season` into `1..season_length` in O(1) steps while preserving Mon–Sun weekday."""
    reduced = max(1, day_of_season)
    if reduced > season_length:
        reduced -= ((reduced - season_length + 6) // 7) * 7
    if reduced < 1:
        reduced = 1
    return reduced


def _extract_anchor(calendar_state: Mapping[str, Any] | str | None, season_length: int) -> Tuple[int, int, int, int]:
    """Return validated `(anchor_day, anchor_year, anchor_season_index, anchor_day_of_season)`."""
    state = parse_calendar_state(calendar_state)
    raw = state.get("anchor")
    if not isinstance(raw, Mapping):
        return 1, 1, 0, 1
    for key in ("anchor_day", "year", "season_index", "day_of_season"):
        v = raw.get(key)
        if isinstance(v, bool) or (isinstance(v, float) and not math.isfinite(v)):
            return 1, 1, 0, 1
    anchor_day = _safe_int(raw.get("anchor_day", 1), 1, min_val=1, max_val=1_000_000)
    anchor_year = _safe_int(raw.get("year", 1), 1, min_val=1, max_val=9999)
    anchor_s_idx = _safe_int(raw.get("season_index", 0), 0)
    if anchor_s_idx < 0 or anchor_s_idx >= len(SEASONS):
        anchor_s_idx = 0
    anchor_dos = _reduce_day_of_season(_safe_int(raw.get("day_of_season", 1), 1, min_val=1), season_length)
    return anchor_day, anchor_year, anchor_s_idx, anchor_dos


def _build_date_dict(
    *,
    year: int,
    season_index: int,
    day_of_season: int,
    season_length: int,
    total_day: int,
) -> Dict[str, Any]:
    season_key = SEASONS[season_index % len(SEASONS)]
    entry = _season_entry(season_key)
    weekday_index = (day_of_season - 1) % 7
    return {
        "year": year,
        "season": season_key,
        "season_index": season_index,
        "season_name": str(entry.get("name") or season_key.capitalize()),
        "season_short": str(entry.get("short_name") or season_key[:3].capitalize()),
        "season_icon_key": str(entry.get("icon_key") or "flower2"),
        "season_emoji": str(entry.get("emoji") or "🌸"),
        "accent_token": str(entry.get("accent_token") or "emerald"),
        "day_of_season": day_of_season,
        "season_length": season_length,
        "days_per_year": season_length * len(SEASONS),
        "weekday_index": weekday_index,
        "weekday_name": DAYS_OF_WEEK[weekday_index],
        "weekday_short": DAYS_OF_WEEK_SHORT[weekday_index],
        "total_day": total_day,
        "sunrise_minute": int(entry.get("sunrise_minute", 360)),
        "sunset_minute": int(entry.get("sunset_minute", 1110)),
    }


def resolve_calendar_date(
    current_day: int,
    season_length: int = DEFAULT_SEASON_LENGTH,
    calendar_state: Mapping[str, Any] | str | None = None,
) -> Dict[str, Any]:
    """Resolve an engine `current_day` (>= 1) to its structured `(year, season, day_of_season, weekday)`."""
    slen = normalize_season_length(season_length)
    days_per_year = slen * len(SEASONS)
    safe_day = _safe_int(current_day, 1, min_val=1, max_val=10_000_000)

    anchor_day, a_year, a_s_idx, a_dos = _extract_anchor(calendar_state, slen)
    anchor_cal_idx = (a_year - 1) * days_per_year + a_s_idx * slen + (a_dos - 1)
    target_cal_idx = max(0, anchor_cal_idx + (safe_day - anchor_day))

    year = (target_cal_idx // days_per_year) + 1
    rem = target_cal_idx % days_per_year
    season_index = rem // slen
    day_of_season = (rem % slen) + 1

    return _build_date_dict(
        year=year,
        season_index=season_index,
        day_of_season=day_of_season,
        season_length=slen,
        total_day=safe_day,
    )


def resize_season_length(
    current_day: int,
    old_length: int,
    new_length: int,
    calendar_state: Mapping[str, Any] | str | None = None,
) -> Tuple[int, Dict[str, Any]]:
    """Resize season length mid-campaign while preserving Year, Season, and exact Mon–Sun weekday."""
    safe_day = _safe_int(current_day, 1, min_val=1, max_val=1_000_000)
    old_slen = normalize_season_length(old_length)
    target_slen = normalize_season_length(new_length)

    state = parse_calendar_state(calendar_state)
    current = resolve_calendar_date(safe_day, season_length=old_slen, calendar_state=state)
    new_dos = _reduce_day_of_season(int(current["day_of_season"]), target_slen)

    state["anchor"] = {
        "anchor_day": safe_day,
        "year": int(current["year"]),
        "season_index": int(current["season_index"]),
        "day_of_season": new_dos,
    }
    return target_slen, state


def compute_day_and_reanchor_for_date(
    target_year: int,
    target_season_index: int,
    target_day_of_season: int,
    current_day: int,
    season_length: int = DEFAULT_SEASON_LENGTH,
    calendar_state: Mapping[str, Any] | str | None = None,
) -> Tuple[int, bool]:
    """Map `(year, season_index, day_of_season)` to `(target_day >= 1, needs_reanchor)`.

    After a mid-campaign season expansion (for example `14 -> 28` on Day 15), earlier dates in the
    anchored year/season can compute `raw_day < 1`; in that case this returns `(1, True)` so callers
    know `calendar_state['anchor']` must be re-anchored to match the requested calendar date.
    """
    slen = normalize_season_length(season_length)
    days_per_year = slen * len(SEASONS)
    anchor_day, a_year, a_s_idx, a_dos = _extract_anchor(calendar_state, slen)

    safe_y = _safe_int(target_year, 1, min_val=1, max_val=9999)
    safe_s = _safe_int(target_season_index, 0, min_val=0, max_val=len(SEASONS) - 1)
    safe_dos = _safe_int(target_day_of_season, 1, min_val=1, max_val=slen)

    anchor_cal_idx = (a_year - 1) * days_per_year + a_s_idx * slen + (a_dos - 1)
    target_cal_idx = (safe_y - 1) * days_per_year + safe_s * slen + (safe_dos - 1)
    raw_day = anchor_day + (target_cal_idx - anchor_cal_idx)
    return max(1, raw_day), raw_day < 1


def compute_day_for_calendar_date(
    target_year: int,
    target_season_index: int,
    target_day_of_season: int,
    current_day: int,
    season_length: int = DEFAULT_SEASON_LENGTH,
    calendar_state: Mapping[str, Any] | str | None = None,
) -> int:
    """Inverse mapping from `(year, season_index, day_of_season)` to engine `current_day` (`>= 1`).

    Clamps at `1` if a prior mid-campaign season resize placed the target date before Day 1;
    callers that require exact calendar parity should call `compute_day_and_reanchor_for_date`.
    """
    target_day, _needs_reanchor = compute_day_and_reanchor_for_date(
        target_year,
        target_season_index,
        target_day_of_season,
        current_day,
        season_length=season_length,
        calendar_state=calendar_state,
    )
    return target_day


def build_year_calendar_overview(
    year: int,
    current_day: int,
    season_length: int = DEFAULT_SEASON_LENGTH,
    calendar_state: Mapping[str, Any] | str | None = None,
) -> Dict[str, Any]:
    """Build a 4-season × weeks × 7-day calendar grid overview for the requested `year`."""
    slen = normalize_season_length(season_length)
    days_per_year = slen * len(SEASONS)
    safe_year = _safe_int(year, 1, min_val=1, max_val=9999)
    state = parse_calendar_state(calendar_state)
    today = resolve_calendar_date(current_day, season_length=slen, calendar_state=state)
    today_tuple = (int(today["year"]), int(today["season_index"]), int(today["day_of_season"]))

    anchor_day, a_year, a_s_idx, a_dos = _extract_anchor(state, slen)
    anchor_cal_idx = (a_year - 1) * days_per_year + a_s_idx * slen + (a_dos - 1)

    seasons_out: List[Dict[str, Any]] = []
    for s_idx, s_key in enumerate(SEASONS):
        entry = _season_entry(s_key)
        weeks: List[List[Dict[str, Any]]] = []
        current_week: List[Dict[str, Any]] = []
        for dos in range(1, slen + 1):
            cell_cal_idx = (safe_year - 1) * days_per_year + s_idx * slen + (dos - 1)
            raw_day = anchor_day + (cell_cal_idx - anchor_cal_idx)
            cell_tuple = (safe_year, s_idx, dos)
            w_idx = (dos - 1) % 7
            current_week.append(
                {
                    "year": safe_year,
                    "season": s_key,
                    "season_index": s_idx,
                    "day_of_season": dos,
                    "weekday_index": w_idx,
                    "weekday_name": DAYS_OF_WEEK[w_idx],
                    "weekday_short": DAYS_OF_WEEK_SHORT[w_idx],
                    "total_day": max(1, raw_day),
                    "has_exact_day": raw_day >= 1,
                    "is_today": cell_tuple == today_tuple,
                    "is_past": cell_tuple < today_tuple,
                    "is_future": cell_tuple > today_tuple,
                }
            )
            if len(current_week) == 7:
                weeks.append(current_week)
                current_week = []
        if current_week:
            weeks.append(current_week)

        seasons_out.append(
            {
                "key": s_key,
                "index": s_idx,
                "name": str(entry.get("name") or s_key.capitalize()),
                "short_name": str(entry.get("short_name") or s_key[:3].capitalize()),
                "icon_key": str(entry.get("icon_key") or "flower2"),
                "emoji": str(entry.get("emoji") or "🌸"),
                "accent_token": str(entry.get("accent_token") or "emerald"),
                "sunrise_minute": int(entry.get("sunrise_minute", 360)),
                "sunset_minute": int(entry.get("sunset_minute", 1110)),
                "weeks": weeks,
            }
        )

    return {
        "year": safe_year,
        "season_length": slen,
        "days_per_year": days_per_year,
        "today": today,
        "seasons": seasons_out,
    }


__all__ = [
    "build_year_calendar_overview",
    "compute_day_and_reanchor_for_date",
    "compute_day_for_calendar_date",
    "get_seasonal_daylight_phases",
    "get_seasonal_time_phase",
    "resize_season_length",
    "resolve_calendar_date",
]
