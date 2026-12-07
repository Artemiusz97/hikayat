"""Season/year rollover and mid-day weather shift transition detection."""
from __future__ import annotations

import copy
from typing import Any, Dict, Mapping, Optional

from .constants import parse_calendar_state


def detect_calendar_and_weather_transitions(
    calendar_date: Mapping[str, Any],
    weather_state: Mapping[str, Any],
    calendar_state: Mapping[str, Any] | str | None = None,
) -> Dict[str, Any]:
    """Detect season/year rollover or same-day weather shift against persisted `last_observed`."""
    state = parse_calendar_state(calendar_state)
    prev = state.get("last_observed")

    curr_year = int(calendar_date.get("year") or 1)
    curr_season = str(calendar_date.get("season") or "spring")
    curr_season_name = str(calendar_date.get("season_name") or curr_season.capitalize())
    curr_season_day = int(calendar_date.get("day_of_season") or 1)
    curr_total_day = int(calendar_date.get("total_day") or 1)

    active = weather_state.get("active") or {}
    curr_period = str(active.get("period") or "morning")
    curr_archetype = str(active.get("archetype") or "clear")
    curr_label = str(active.get("label") or curr_archetype.replace("_", " ").title())

    is_stasis = bool(weather_state.get("is_temporal_stasis"))
    curr_snapshot = {
        "year": curr_year,
        "season": curr_season,
        "total_day": curr_total_day,
        "period": curr_period,
        "archetype": curr_archetype,
    }

    if is_stasis:
        preserved = copy.deepcopy(dict(prev)) if isinstance(prev, Mapping) and prev else curr_snapshot
        return {
            "season_changed": False,
            "year_changed": False,
            "weather_shifted": False,
            "arrival_toast": None,
            "llm_transition_cue": "",
            "next_last_observed": preserved,
        }

    # First observation (Turn 0 / newly migrated legacy save): seed silently with no spurious toast.
    if not isinstance(prev, Mapping) or not prev:
        return {
            "season_changed": False,
            "year_changed": False,
            "weather_shifted": False,
            "arrival_toast": None,
            "llm_transition_cue": "",
            "next_last_observed": curr_snapshot,
        }

    prev_year = int(prev.get("year") or curr_year)
    prev_season = str(prev.get("season") or curr_season)
    prev_total_day = int(prev.get("total_day") or curr_total_day)
    prev_period = str(prev.get("period") or curr_period)
    prev_archetype = str(prev.get("archetype") or curr_archetype)

    if curr_year != prev_year or curr_season != prev_season:
        year_changed = curr_year > prev_year
        arrival_toast: Optional[Dict[str, Any]] = {
            "id": f"season-{curr_year}-{curr_season}",
            "year": curr_year,
            "season": curr_season,
            "season_name": curr_season_name,
            "season_day": curr_season_day,
            "is_new_year": year_changed,
        }
        if year_changed:
            cue = (
                f"A new year has dawned — it is now {curr_season_name} Day {curr_season_day}, Year {curr_year}, "
                f"opening under {curr_label.lower()}. Weave the turn of the year naturally into the scene."
            )
        else:
            cue = (
                f"The season has turned to {curr_season_name} (Day {curr_season_day}, Year {curr_year}), "
                f"bringing {curr_label.lower()}. Reflect subtle seasonal details in the opening sensory prose."
            )
        return {
            "season_changed": True,
            "year_changed": year_changed,
            "weather_shifted": False,
            "arrival_toast": arrival_toast,
            "llm_transition_cue": cue,
            "next_last_observed": curr_snapshot,
        }

    if curr_total_day == prev_total_day and curr_period != prev_period and curr_archetype != prev_archetype:
        cue = (
            f"As {curr_period} settles in, the weather outside shifts toward {curr_label.lower()}; "
            f"note this gradual atmospheric change subtly if relevant to the scene."
        )
        return {
            "season_changed": False,
            "year_changed": False,
            "weather_shifted": True,
            "arrival_toast": None,
            "llm_transition_cue": cue,
            "next_last_observed": curr_snapshot,
        }

    return {
        "season_changed": False,
        "year_changed": False,
        "weather_shifted": False,
        "arrival_toast": None,
        "llm_transition_cue": "",
        "next_last_observed": curr_snapshot,
    }


__all__ = ["detect_calendar_and_weather_transitions"]
