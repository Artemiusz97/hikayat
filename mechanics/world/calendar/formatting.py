"""Formatting helpers for LLM prompt atmosphere, SDXL visual tags, and HUD payloads."""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

from content.data_paths import load_calendar_weather_catalog

from .constants import normalize_season_key


def _format_temp_phrase(period_entry: Mapping[str, Any]) -> str:
    feel = str(period_entry.get("feel_label") or period_entry.get("feel_band") or "Mild")
    if bool(period_entry.get("show_temp_c")):
        temp_c = int(period_entry.get("temp_c") or 0)
        return f"{temp_c}°C ({feel})"
    return feel


def format_calendar_weather_prompt_block(
    calendar_date: Mapping[str, Any],
    weather_state: Mapping[str, Any],
    *,
    is_indoor: bool = False,
    transition_cue: str = "",
) -> str:
    """Format seasonal date and weather state into clean narrative context without stat leaks."""
    active = dict(weather_state.get("active") or {})
    is_stasis = bool(weather_state.get("is_temporal_stasis"))
    year = int(calendar_date.get("year") or 1)
    season_name = str(calendar_date.get("season_name") or str(calendar_date.get("season") or "spring").capitalize())
    season_day = int(calendar_date.get("day_of_season") or 1)
    weekday_name = str(calendar_date.get("weekday_name") or "Monday")

    period = str(active.get("period") or "morning").capitalize()
    label = str(active.get("label") or "Clear Sky")
    temp_phrase = _format_temp_phrase(active)
    sensory_cue = str(active.get("llm_indoor_cue") if is_indoor else active.get("llm_outdoor_cue") or "").strip()

    lines: List[str] = ["SEASON & WEATHER:"]
    if is_stasis:
        paused = weather_state.get("mortal_world_paused") or {}
        paused_label = str(paused.get("label") or "").strip()
        mortal_note = f"{weekday_name}, {season_name} {season_day}, Year {year} (Temporal Stasis — Mortal Calendar Paused"
        if paused_label:
            mortal_note += f"; mortal weather outside paused at {paused_label}"
        mortal_note += ")"
        lines.append(f"- Mortal Date: {mortal_note}")
        lines.append(f"- Spirit Realm Atmosphere ({period}): {label}, {temp_phrase}")
    else:
        lines.append(f"- Date: {weekday_name}, {season_name} {season_day}, Year {year}")
        lines.append(f"- Weather ({period}): {label}, {temp_phrase}")

    if sensory_cue:
        lines.append(f"- Sensory Cue: {sensory_cue}")

    if is_indoor:
        lines.append(
            "- Sheltered Interior Rule: The scene is indoors/sheltered. Weather remains strictly outside windows, walls, or shutters — keep floors and characters dry indoors."
        )

    clean_transition = str(transition_cue or "").strip()
    if clean_transition:
        lines.append(f"- Shift Note: {clean_transition}")

    return "\n".join(lines) + "\n"


def format_sdxl_calendar_weather_tags(
    calendar_date: Mapping[str, Any],
    weather_state: Mapping[str, Any],
    *,
    is_indoor: bool = False,
) -> str:
    """Return authoritative SDXL/Illustrious environmental tags honoring indoor/stasis rules."""
    active = dict(weather_state.get("active") or {})
    is_stasis = bool(weather_state.get("is_temporal_stasis"))
    tags: List[str] = []

    if is_indoor:
        raw_indoor = str(active.get("sdxl_indoor_tags") or "sheltered interior, window ambient light").strip()
        if raw_indoor:
            tags.append(raw_indoor)
        tags.append("ethereal lantern interior" if is_stasis else "dry sheltered indoor lighting")
    else:
        raw_outdoor = str(active.get("sdxl_outdoor_tags") or "").strip()
        if raw_outdoor:
            tags.append(raw_outdoor)
        if is_stasis:
            tags.append("timeless ethereal spirit realm atmosphere")
        else:
            catalog = load_calendar_weather_catalog()
            season_key = normalize_season_key(calendar_date.get("season"))
            season_tag = str(((catalog.get("seasons") or {}).get(season_key) or {}).get("sdxl_outdoor_tag") or "").strip()
            if season_tag:
                tags.append(season_tag)

    return ", ".join(part for part in tags if part)


def build_calendar_hud_payload(
    calendar_date: Mapping[str, Any],
    *,
    is_temporal_stasis: bool = False,
    realm_name: str = "",
    arrival_toast: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Build JSON-safe Calendar HUD payload for `session['calendar']` and API delivery."""
    return {
        "year": int(calendar_date.get("year") or 1),
        "season": str(calendar_date.get("season") or "spring"),
        "season_index": int(calendar_date.get("season_index") or 0),
        "season_name": str(calendar_date.get("season_name") or "Spring"),
        "season_short": str(calendar_date.get("season_short") or "Spr"),
        "season_icon_key": str(calendar_date.get("season_icon_key") or "flower2"),
        "season_emoji": str(calendar_date.get("season_emoji") or "🌸"),
        "accent_token": str(calendar_date.get("accent_token") or "emerald"),
        "day_of_season": int(calendar_date.get("day_of_season") or 1),
        "season_length": int(calendar_date.get("season_length") or 14),
        "days_per_year": int(calendar_date.get("days_per_year") or 56),
        "total_day": int(calendar_date.get("total_day") or 1),
        "weekday_index": int(calendar_date.get("weekday_index") or 0),
        "weekday_name": str(calendar_date.get("weekday_name") or "Monday"),
        "weekday_short": str(calendar_date.get("weekday_short") or "Mon"),
        "sunrise_minute": int(calendar_date.get("sunrise_minute") or 360),
        "sunset_minute": int(calendar_date.get("sunset_minute") or 1110),
        "is_temporal_stasis": bool(is_temporal_stasis),
        "realm_name": str(realm_name or ""),
        "arrival_toast": dict(arrival_toast) if isinstance(arrival_toast, Mapping) else None,
    }


def build_weather_hud_payload(
    weather_state: Mapping[str, Any],
    calendar_date: Mapping[str, Any],
) -> Dict[str, Any]:
    """Build JSON-safe Weather HUD payload for `session['weather']` and forecast modal."""
    active = dict(weather_state.get("active") or {})
    paused = weather_state.get("mortal_world_paused")
    next_hint = weather_state.get("next_period_hint")
    return {
        "active": active,
        "overlay_profile": str(weather_state.get("overlay_profile") or active.get("overlay_profile") or "standard"),
        "mortal_world_paused": dict(paused) if isinstance(paused, Mapping) else None,
        "today_periods": [dict(p) for p in (weather_state.get("today_periods") or [])],
        "next_period_hint": dict(next_hint) if isinstance(next_hint, Mapping) else None,
        "forecast_7d": [dict(d) for d in (weather_state.get("forecast_7d") or [])],
        "is_override": bool(weather_state.get("is_override")),
        "is_indoor": bool(weather_state.get("is_indoor")),
        "is_temporal_stasis": bool(weather_state.get("is_temporal_stasis")),
        "season": str(calendar_date.get("season") or "spring"),
        "season_name": str(calendar_date.get("season_name") or "Spring"),
        "year": int(calendar_date.get("year") or 1),
        "day_of_season": int(calendar_date.get("day_of_season") or 1),
    }


__all__ = [
    "build_calendar_hud_payload",
    "build_weather_hud_payload",
    "format_calendar_weather_prompt_block",
    "format_sdxl_calendar_weather_tags",
]
