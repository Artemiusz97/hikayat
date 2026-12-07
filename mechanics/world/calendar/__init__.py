"""Deterministic custom calendar, 4 seasons, daylight curves, and multi-period weather engine."""
from __future__ import annotations

from .calendar_engine import (
    build_year_calendar_overview,
    compute_day_and_reanchor_for_date,
    compute_day_for_calendar_date,
    get_seasonal_daylight_phases,
    get_seasonal_time_phase,
    resize_season_length,
    resolve_calendar_date,
)
from .constants import (
    DAYS_OF_WEEK,
    DAYS_OF_WEEK_SHORT,
    DEFAULT_SEASON_LENGTH,
    SEASONS,
    SPIRIT_REALM_ID,
    VALID_SEASON_LENGTHS,
    WEATHER_ARCHETYPES,
    WEATHER_PERIODS,
    get_weather_period_for_minute,
    normalize_season_key,
    normalize_season_length,
    parse_calendar_state,
)
from .formatting import (
    build_calendar_hud_payload,
    build_weather_hud_payload,
    format_calendar_weather_prompt_block,
    format_sdxl_calendar_weather_tags,
)
from .transitions import detect_calendar_and_weather_transitions
from .weather_engine import (
    generate_day_weather_periods,
    is_scene_sheltered_or_indoor,
    resolve_current_weather,
    resolve_overlay_profile,
    should_show_numeric_temp,
)

__all__ = [
    "DAYS_OF_WEEK",
    "DAYS_OF_WEEK_SHORT",
    "DEFAULT_SEASON_LENGTH",
    "SEASONS",
    "SPIRIT_REALM_ID",
    "VALID_SEASON_LENGTHS",
    "WEATHER_ARCHETYPES",
    "WEATHER_PERIODS",
    "build_calendar_hud_payload",
    "build_weather_hud_payload",
    "build_year_calendar_overview",
    "compute_day_and_reanchor_for_date",
    "compute_day_for_calendar_date",
    "detect_calendar_and_weather_transitions",
    "format_calendar_weather_prompt_block",
    "format_sdxl_calendar_weather_tags",
    "generate_day_weather_periods",
    "get_seasonal_daylight_phases",
    "get_seasonal_time_phase",
    "get_weather_period_for_minute",
    "is_scene_sheltered_or_indoor",
    "normalize_season_key",
    "normalize_season_length",
    "parse_calendar_state",
    "resize_season_length",
    "resolve_calendar_date",
    "resolve_current_weather",
    "resolve_overlay_profile",
    "should_show_numeric_temp",
]
