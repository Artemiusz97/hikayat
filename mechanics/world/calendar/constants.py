"""Core constants and pure coercion helpers for Hikayat's calendar & weather engine."""
from __future__ import annotations

import json
from typing import Any, Dict, Mapping, Tuple

VALID_SEASON_LENGTHS: Tuple[int, ...] = (14, 21, 28)
DEFAULT_SEASON_LENGTH: int = 14
SEASONS: Tuple[str, ...] = ("spring", "summer", "autumn", "winter")
WEATHER_PERIODS: Tuple[str, ...] = ("morning", "afternoon", "evening", "night")
WEATHER_ARCHETYPES: Tuple[str, ...] = (
    "clear",
    "partly_cloudy",
    "overcast",
    "breeze",
    "fog",
    "light_rain",
    "heavy_rain",
    "thunderstorm",
    "heatwave",
    "light_snow",
    "heavy_snow",
    "blizzard",
)
DAYS_OF_WEEK: Tuple[str, ...] = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
DAYS_OF_WEEK_SHORT: Tuple[str, ...] = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
SPIRIT_REALM_ID: str = "realm_veiled_spirit_world"


def normalize_season_length(value: Any) -> int:
    """Coerce a raw season length into one of `(14, 21, 28)`, defaulting to `14`."""
    if isinstance(value, bool) or value is None:
        return DEFAULT_SEASON_LENGTH
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return DEFAULT_SEASON_LENGTH
    return parsed if parsed in VALID_SEASON_LENGTHS else DEFAULT_SEASON_LENGTH


def normalize_season_key(value: Any) -> str:
    """Normalize a raw season string into one of `SEASONS`, defaulting to `'spring'`."""
    clean = str(value or "spring").strip().lower()
    return clean if clean in SEASONS else "spring"


def parse_calendar_state(calendar_state: Mapping[str, Any] | str | None) -> Dict[str, Any]:
    """Parse `sessions.calendar_state_json` (JSON str, Mapping, or None) into a plain dict copy."""
    if isinstance(calendar_state, Mapping):
        return dict(calendar_state)
    if isinstance(calendar_state, str) and calendar_state.strip():
        try:
            loaded = json.loads(calendar_state)
            if isinstance(loaded, dict):
                return loaded
        except (ValueError, TypeError):
            return {}
    return {}


def get_weather_period_for_minute(minute: int) -> str:
    """Return the weather period key (`morning`, `afternoon`, `evening`, `night`) for minute `0..1439`."""
    try:
        safe_min = int(minute if minute is not None else 480) % 1440
    except (TypeError, ValueError):
        safe_min = 480
    if 360 <= safe_min < 720:
        return "morning"
    if 720 <= safe_min < 1020:
        return "afternoon"
    if 1020 <= safe_min < 1200:
        return "evening"
    return "night"


__all__ = [
    "DAYS_OF_WEEK",
    "DAYS_OF_WEEK_SHORT",
    "DEFAULT_SEASON_LENGTH",
    "SEASONS",
    "SPIRIT_REALM_ID",
    "VALID_SEASON_LENGTHS",
    "WEATHER_ARCHETYPES",
    "WEATHER_PERIODS",
    "get_weather_period_for_minute",
    "normalize_season_key",
    "normalize_season_length",
    "parse_calendar_state",
]
