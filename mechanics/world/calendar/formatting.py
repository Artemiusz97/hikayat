"""Formatting helpers for LLM prompt atmosphere, SDXL visual tags, and HUD payloads."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence

from content.data_paths import load_calendar_weather_catalog

from .constants import dedupe_sdxl_tag_chunks, normalize_season_key

_FORBIDDEN_INDOOR_WEATHER_TOKENS = (
    "wet pavement",
    "falling rain",
    "falling snow",
    "raindrops on skin",
    "downpour",
)
_LEAK_TOKEN_RE = re.compile(
    r"\[[A-Z0-9_]+(?:_JSON|:[^\]]*)\]|\[(?:ITEM|GEAR|SPELLBOOK)_JSON\]"
    r"|\b(?:DC|HP|MP)\s*:?\s*\d+(?:\s*/\s*\d+)?|\b\d+(?:\s*/\s*\d+)?\s*(?:HP|MP|DC|%)\b"
    r"|\b\d+\s*/\s*\d+\b",
    re.IGNORECASE,
)


def _format_temp_phrase(period_entry: Mapping[str, Any]) -> str:
    feel = str(period_entry.get("feel_label") or period_entry.get("feel_band") or "Mild")
    if bool(period_entry.get("show_temp_c")):
        temp_c = int(period_entry.get("temp_c") or 0)
        return f"{temp_c}°C ({feel})"
    return feel


def _sanitize_narrative_cue(text: str) -> str:
    cleaned = _LEAK_TOKEN_RE.sub("", str(text or ""))
    return re.sub(r"\s+", " ", cleaned).strip()


def _extract_bundle_parts(
    active_festivals: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None,
) -> tuple[List[Dict[str, Any]], Dict[str, Any]]:
    if active_festivals is None:
        return [], {}
    if isinstance(active_festivals, Mapping):
        raw_events = active_festivals.get("all_events")
        if isinstance(raw_events, Sequence):
            events = [dict(ev) for ev in raw_events if isinstance(ev, Mapping)]
        else:
            events = []
            seen: set[str] = set()
            for key in ("landmarks", "occult_events", "windows"):
                for ev in active_festivals.get(key) or ():
                    if isinstance(ev, Mapping):
                        eid = str(ev.get("id") or "")
                        if eid and eid not in seen:
                            seen.add(eid)
                            events.append(dict(ev))
        overrides = dict(active_festivals.get("schedule_overrides") or {})
        return events, overrides
    if isinstance(active_festivals, Sequence) and not isinstance(active_festivals, (str, bytes)):
        return [dict(ev) for ev in active_festivals if isinstance(ev, Mapping)], {}
    return [], {}


def compact_hud_festival(
    ev: Mapping[str, Any],
    *,
    masked_index: Optional[int] = None,
) -> Dict[str, Any]:
    """Serialize one festival/omen event for HUD/REST delivery with full masked-omen redaction."""
    masked = bool(ev.get("is_masked_omen"))
    season = str(ev.get("season") or "spring")
    start_day = int(ev["start_day"]) if ev.get("start_day") is not None else None
    if masked:
        base_fid = f"masked_omen_{season}_{start_day if start_day is not None else 1}"
        fid = f"{base_fid}_{masked_index}" if (masked_index is not None and masked_index > 0) else base_fid
    else:
        fid = str(ev.get("id") or "")
    return {
        "id": fid,
        "title": str(ev.get("title") or fid),
        "short_summary": str(ev.get("short_summary") or ""),
        "kind": str(ev.get("kind") or "landmark"),
        "layer": str(ev.get("layer") or "generic"),
        "emoji": "❔" if masked else str(ev.get("emoji") or "🎉"),
        "icon_key": "help-circle" if masked else str(ev.get("icon_key") or "sparkles"),
        "accent_token": "violet" if masked else str(ev.get("accent_token") or "amber"),
        "season": season,
        "days": [int(d) for d in (ev.get("days") or [])],
        "start_day": start_day,
        "end_day": int(ev["end_day"]) if ev.get("end_day") is not None else None,
        "is_occult": bool(ev.get("is_occult")),
        "is_masked_omen": masked,
        "is_nsfw_event": False if masked else bool(ev.get("is_nsfw_event")),
        "conflict_mode": "coexist" if masked else str(ev.get("conflict_mode") or "coexist"),
        "twists_id": None if masked else ev.get("twists_id"),
        "has_bounties": False if masked else bool(ev.get("bounty_templates")),
        "titles": {} if masked else dict(ev.get("titles") or {}),
        "short_summaries": {} if masked else dict(ev.get("short_summaries") or {}),
        "public_visitor_campus": False if masked else bool(ev.get("public_visitor_campus")),
        "gift_bonus": 0 if masked else int(ev.get("gift_bonus") or 0),
        "activities": [] if masked else [str(a) for a in (ev.get("activities") or ())[:4]],
        "schedule_overrides": {} if masked else dict(ev.get("schedule_overrides") or {}),
    }


def compact_hud_festivals(events: Sequence[Mapping[str, Any]] | None) -> List[Dict[str, Any]]:
    """Serialize a list of festivals while assigning collision-safe IDs to masked omens sharing a date."""
    masked_counts: Dict[tuple[str, int], int] = {}
    out: List[Dict[str, Any]] = []
    for ev in events or ():
        if not isinstance(ev, Mapping):
            continue
        if bool(ev.get("is_masked_omen")):
            season = str(ev.get("season") or "spring")
            start_day = int(ev["start_day"]) if ev.get("start_day") is not None else 1
            key = (season, start_day)
            idx = masked_counts.get(key, 0)
            masked_counts[key] = idx + 1
            out.append(compact_hud_festival(ev, masked_index=idx))
        else:
            out.append(compact_hud_festival(ev))
    return out


_compact_hud_festival = compact_hud_festival


def compact_hud_birthday(bday: Mapping[str, Any]) -> Dict[str, Any]:
    """Serialize one visible NPC birthday entry for HUD/REST delivery."""
    return {
        "npc_key": str(bday.get("npc_key") or ""),
        "canon_npc_key": str(bday.get("canon_npc_key") or ""),
        "name": str(bday.get("name") or bday.get("npc_key") or ""),
        "season": str(bday.get("season") or "spring"),
        "day_of_season": int(bday.get("day_of_season") or 1),
        "track": str(bday.get("track") or "platonic"),
        "role": str(bday.get("role") or ""),
    }


_compact_hud_birthday = compact_hud_birthday


def format_calendar_weather_prompt_block(
    calendar_date: Mapping[str, Any],
    weather_state: Mapping[str, Any],
    *,
    is_indoor: bool = False,
    transition_cue: str = "",
    active_festivals: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None = None,
    active_birthdays: Sequence[Mapping[str, Any]] | None = None,
    has_child_romance_block: bool = False,
) -> str:
    """Format seasonal date, weather, active festivals, and birthdays without stat leaks."""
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

    clean_transition = _sanitize_narrative_cue(transition_cue)
    if clean_transition:
        lines.append(f"- Shift Note: {clean_transition}")

    if not is_stasis:
        events, sched_overrides = _extract_bundle_parts(active_festivals)
        filtered_events: List[Dict[str, Any]] = []
        for ev in events:
            if has_child_romance_block and bool(ev.get("is_nsfw_event")):
                continue
            filtered_events.append(ev)

        fest_lines: List[str] = []
        activities_pool: List[str] = []
        seen_acts: set[str] = set()

        for ev in filtered_events:
            if ev.get("is_masked_omen"):
                cue_text = _sanitize_narrative_cue(str(ev.get("llm_cue") or ""))
                if cue_text:
                    fest_lines.append(f"- Subtle Atmospheric Omen: {cue_text}")
                continue
            title = _sanitize_narrative_cue(str(ev.get("title") or ev.get("id") or "Festival")) or "Festival"
            raw_cue = ev.get("base_llm_cue") if has_child_romance_block else ev.get("llm_cue")
            cue_text = _sanitize_narrative_cue(str(raw_cue or ev.get("llm_cue") or ""))
            tag_suffix = " (Occult Omen)" if ev.get("is_occult") else (" (Seasonal)" if ev.get("kind") == "window" else "")
            if cue_text:
                fest_lines.append(f"- {title}{tag_suffix}: {cue_text}")
            else:
                fest_lines.append(f"- {title}{tag_suffix}")
            for act in ev.get("activities") or ():
                clean_act = _sanitize_narrative_cue(str(act))
                low_act = clean_act.lower()
                if clean_act and low_act not in seen_acts and len(activities_pool) < 4:
                    seen_acts.add(low_act)
                    activities_pool.append(clean_act)

        if filtered_events:
            if sched_overrides.get("suspend_school_classes"):
                fest_lines.append("- Schedule Note: Regular school classes are suspended today for the seasonal break/event.")
            if sched_overrides.get("unlock_campus_weekend"):
                fest_lines.append("- Schedule Note: Academy campus gates are open to public visitors today.")
            if sched_overrides.get("extended_hours_until_minute"):
                fest_lines.append("- Schedule Note: Festival stalls, venues, and local transit stay open for late-night festival hours past midnight.")
            if activities_pool:
                fest_lines.append(f"- Suggested Activities: {'; '.join(activities_pool)}")

        bday_names = [
            _sanitize_narrative_cue(str(b.get("name") or b.get("npc_key") or ""))
            for b in (active_birthdays or ())
            if isinstance(b, Mapping) and str(b.get("name") or b.get("npc_key") or "").strip()
        ]
        bday_names = [n for n in bday_names if n]
        if bday_names:
            fest_lines.append(
                f"- Today's Birthdays: {', '.join(bday_names)} (warm wishes or thoughtful gifts are warmly remembered today)."
            )

        if fest_lines:
            lines.append("ACTIVE FESTIVALS & SEASONAL EVENTS:")
            lines.extend(fest_lines)

    return "\n".join(lines) + "\n"


def format_sdxl_calendar_weather_tags(
    calendar_date: Mapping[str, Any],
    weather_state: Mapping[str, Any],
    *,
    is_indoor: bool = False,
    active_festivals: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None = None,
    has_child_romance_block: bool = False,
) -> str:
    """Return authoritative SDXL/Illustrious environmental and festival tags honoring indoor/stasis/child guards."""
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

    if not is_stasis and active_festivals is not None:
        events, _ = _extract_bundle_parts(active_festivals)
        for ev in events:
            if has_child_romance_block and bool(ev.get("is_nsfw_event")):
                continue
            if bool(ev.get("is_masked_omen")):
                continue
            if is_indoor:
                raw_tag = ev.get("base_sdxl_indoor_tags") if has_child_romance_block else ev.get("sdxl_indoor_tags")
            else:
                raw_tag = ev.get("base_sdxl_outdoor_tags") if has_child_romance_block else ev.get("sdxl_outdoor_tags")
            clean_tag = str(raw_tag or "").strip()
            if clean_tag:
                tags.append(clean_tag)

    return dedupe_sdxl_tag_chunks(
        tags,
        forbidden_tokens=_FORBIDDEN_INDOOR_WEATHER_TOKENS if is_indoor else (),
    )


def build_calendar_hud_payload(
    calendar_date: Mapping[str, Any],
    *,
    is_temporal_stasis: bool = False,
    realm_name: str = "",
    arrival_toast: Optional[Mapping[str, Any]] = None,
    active_festivals: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None = None,
    active_birthdays: Sequence[Mapping[str, Any]] | None = None,
    next_festival: Optional[Mapping[str, Any]] = None,
    upcoming_7d_markers: Optional[Sequence[Mapping[str, Any]]] = None,
    has_occult_layer: Optional[bool] = None,
) -> Dict[str, Any]:
    """Build JSON-safe Calendar HUD payload for `session['calendar']` and API delivery."""
    stasis = bool(is_temporal_stasis)
    events, _ = _extract_bundle_parts(active_festivals)
    hud_festivals = [] if stasis else compact_hud_festivals([ev for ev in events if ev.get("kind") != "window"])
    hud_windows = [] if stasis else compact_hud_festivals([ev for ev in events if ev.get("kind") == "window"])
    has_landmark = bool(
        not stasis
        and any(ev.get("kind") in ("landmark", "occult") and not ev.get("is_masked_omen") for ev in events)
    )
    eff_occult_layer = (
        bool(has_occult_layer)
        if has_occult_layer is not None
        else bool(isinstance(active_festivals, Mapping) and active_festivals.get("has_occult_layer"))
    )
    hud_birthdays = (
        []
        if stasis
        else [compact_hud_birthday(b) for b in (active_birthdays or ()) if isinstance(b, Mapping)]
    )
    hud_markers = [dict(m) for m in (upcoming_7d_markers or ()) if isinstance(m, Mapping)]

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
        "is_temporal_stasis": stasis,
        "realm_name": str(realm_name or ""),
        "arrival_toast": dict(arrival_toast) if isinstance(arrival_toast, Mapping) else None,
        "active_festivals": hud_festivals,
        "active_windows": hud_windows,
        "has_active_landmark_festival": has_landmark,
        "has_occult_layer": eff_occult_layer,
        "active_birthdays": hud_birthdays,
        "next_festival": dict(next_festival) if isinstance(next_festival, Mapping) else None,
        "upcoming_7d_markers": hud_markers,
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
    "compact_hud_birthday",
    "compact_hud_festival",
    "compact_hud_festivals",
    "format_calendar_weather_prompt_block",
    "format_sdxl_calendar_weather_tags",
]
