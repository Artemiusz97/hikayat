"""Core constants and pure coercion helpers for Hikayat's calendar & weather engine."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from mechanics.system.text_bounds import CALENDAR_MAX_PINS_PER_USER, CALENDAR_PIN_TEXT_MAX

VALID_SEASON_LENGTHS: Tuple[int, ...] = (14, 21, 28)
DEFAULT_SEASON_LENGTH: int = 21
VALID_SEASONAL_INTENSITIES: Tuple[str, ...] = ("cozy", "balanced", "harsh")
DEFAULT_SEASONAL_INTENSITY: str = "balanced"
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
    """Coerce a raw season length into one of `(14, 21, 28)`, defaulting to `21`."""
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


def normalize_seasonal_intensity(value: Any) -> str:
    """Normalize a seasonal gameplay intensity into `('cozy', 'balanced', 'harsh')`, defaulting to `'balanced'`."""
    if isinstance(value, bool) or value is None:
        return DEFAULT_SEASONAL_INTENSITY
    clean = str(value).strip().lower()
    return clean if clean in VALID_SEASONAL_INTENSITIES else DEFAULT_SEASONAL_INTENSITY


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


def dedupe_sdxl_tag_chunks(
    chunks: Sequence[str],
    *,
    forbidden_tokens: Sequence[str] = (),
) -> str:
    """Join comma-delimited SDXL tag chunks, deduplicating case-insensitively and dropping forbidden tokens."""
    bad_lower = tuple(str(tok).strip().lower() for tok in (forbidden_tokens or ()) if str(tok).strip())
    out: list[str] = []
    seen: set[str] = set()
    for chunk in chunks:
        for part in str(chunk or "").split(","):
            clean = part.strip()
            low = clean.lower()
            if not clean or low in seen:
                continue
            if bad_lower and any(bad in low for bad in bad_lower):
                continue
            seen.add(low)
            out.append(clean)
    return ", ".join(out)


def prune_year_keyed_map(
    data: Mapping[str, Any] | None,
    current_year: int,
    *,
    prefixes: Sequence[str],
    keep_unmatched: bool = False,
    fallback_value_year_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Keep entries from `(current_year - 1)` onward using `prefix:YEAR:...` keys or an optional mapping year."""
    if not isinstance(data, Mapping):
        return {}
    safe_year = max(1, int(current_year or 1))
    min_keep_year = max(1, safe_year - 1)
    clean_prefixes = [re.escape(str(p)) for p in (prefixes or ()) if str(p)]
    pattern = re.compile(rf"^(?:{'|'.join(clean_prefixes)}):(\d+):") if clean_prefixes else None
    kept: Dict[str, Any] = {}
    for key, val in data.items():
        key_str = str(key)
        match = pattern.match(key_str) if pattern is not None else None
        if match:
            if int(match.group(1)) >= min_keep_year:
                kept[key_str] = val
        elif keep_unmatched:
            kept[key_str] = val
        elif (
            fallback_value_year_key
            and isinstance(val, Mapping)
            and int(val.get(fallback_value_year_key) or safe_year) >= min_keep_year
        ):
            kept[key_str] = val
    return kept


__all__ = [
    "CALENDAR_MAX_PINS_PER_USER",
    "CALENDAR_PIN_TEXT_MAX",
    "DAYS_OF_WEEK",
    "DAYS_OF_WEEK_SHORT",
    "DEFAULT_SEASONAL_INTENSITY",
    "DEFAULT_SEASON_LENGTH",
    "SEASONS",
    "SPIRIT_REALM_ID",
    "VALID_SEASONAL_INTENSITIES",
    "VALID_SEASON_LENGTHS",
    "WEATHER_ARCHETYPES",
    "WEATHER_PERIODS",
    "dedupe_sdxl_tag_chunks",
    "get_weather_period_for_minute",
    "normalize_season_key",
    "normalize_season_length",
    "normalize_seasonal_intensity",
    "parse_calendar_state",
    "prune_year_keyed_map",
]
