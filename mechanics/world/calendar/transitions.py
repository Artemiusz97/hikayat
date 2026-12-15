"""Season/year rollover, festival arrival, and mid-day weather shift transition detection."""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Mapping, Optional, Sequence

import localization

from .constants import parse_calendar_state
from .formatting import _sanitize_narrative_cue, compact_hud_birthday


def _extract_festival_events(active_festivals: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None) -> List[Dict[str, Any]]:
    if active_festivals is None:
        return []
    if isinstance(active_festivals, Mapping):
        if isinstance(active_festivals.get("all_events"), Sequence):
            return [dict(ev) for ev in active_festivals["all_events"] if isinstance(ev, Mapping)]
        combined: List[Dict[str, Any]] = []
        seen: set[str] = set()
        for key in ("landmarks", "occult_events", "windows"):
            for ev in active_festivals.get(key) or ():
                if isinstance(ev, Mapping):
                    eid = str(ev.get("id") or "")
                    if eid and eid not in seen:
                        seen.add(eid)
                        combined.append(dict(ev))
        return combined
    if isinstance(active_festivals, Sequence) and not isinstance(active_festivals, (str, bytes)):
        return [dict(ev) for ev in active_festivals if isinstance(ev, Mapping)]
    return []


def _pick_primary_festival(events: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    landmarks = [ev for ev in events if ev.get("kind") == "landmark"]
    chosen = landmarks[0] if landmarks else events[0]
    return dict(chosen)


def detect_calendar_and_weather_transitions(
    calendar_date: Mapping[str, Any],
    weather_state: Mapping[str, Any],
    calendar_state: Mapping[str, Any] | str | None = None,
    *,
    active_festivals: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None = None,
    active_birthdays: Sequence[Mapping[str, Any]] | None = None,
    active_player_birthdays: Sequence[Mapping[str, Any]] | None = None,
    lang: str = "en",
) -> Dict[str, Any]:
    """Detect season/year rollover, festival arrival, or same-day weather shift cleanly."""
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

    has_festival_arg = active_festivals is not None
    all_fest_events = _extract_festival_events(active_festivals)
    visible_festivals = [
        ev
        for ev in all_fest_events
        if ev.get("kind") in ("landmark", "occult")
        and not bool(ev.get("is_masked_omen"))
        and str(ev.get("id") or "").strip()
    ]
    curr_visible_ids = [str(ev["id"]) for ev in visible_festivals]
    secret_enclave_ids = [
        str(ev["id"])
        for ev in all_fest_events
        if str(ev.get("occult_visibility") or "") == "secret_enclave"
        and not bool(ev.get("is_masked_omen"))
        and str(ev.get("id") or "").strip()
    ]

    curr_snapshot: Dict[str, Any] = {
        "year": curr_year,
        "season": curr_season,
        "total_day": curr_total_day,
        "period": curr_period,
        "archetype": curr_archetype,
    }
    if has_festival_arg:
        curr_snapshot["observed_festival_day"] = curr_total_day
        curr_snapshot["observed_festival_ids"] = list(curr_visible_ids)
    has_player_bday_arg = active_player_birthdays is not None
    if has_player_bday_arg:
        curr_snapshot["observed_player_birthday_day"] = curr_total_day

    if is_stasis:
        preserved = copy.deepcopy(dict(prev)) if isinstance(prev, Mapping) and prev else curr_snapshot
        return {
            "season_changed": False,
            "year_changed": False,
            "weather_shifted": False,
            "festival_changed": False,
            "player_birthday_changed": False,
            "newly_entered_festival_ids": [],
            "newly_discovered_omens": [],
            "is_silent_phase2_seed": False,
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
            "festival_changed": False,
            "player_birthday_changed": False,
            "newly_entered_festival_ids": [],
            "newly_discovered_omens": [],
            "is_silent_phase2_seed": has_festival_arg,
            "arrival_toast": None,
            "llm_transition_cue": "",
            "next_last_observed": curr_snapshot,
        }

    prev_year = int(prev.get("year") or curr_year)
    prev_season = str(prev.get("season") or curr_season)
    prev_total_day = int(prev.get("total_day") or curr_total_day)
    prev_period = str(prev.get("period") or curr_period)
    prev_archetype = str(prev.get("archetype") or curr_archetype)

    season_changed = curr_year != prev_year or curr_season != prev_season
    year_changed = bool(season_changed and curr_year > prev_year)

    is_silent_phase2_seed = False
    newly_entered_objs: List[Dict[str, Any]] = []
    newly_discovered_omens: List[str] = []

    if has_festival_arg:
        if "observed_festival_day" not in prev:
            # Phase-1 snapshot loaded onto Phase-2: seed observed festival state silently.
            is_silent_phase2_seed = True
        else:
            prev_obs_day = int(prev.get("observed_festival_day") or prev_total_day)
            prev_obs_ids = {str(x) for x in (prev.get("observed_festival_ids") or ()) if str(x).strip()}
            day_advanced = curr_total_day != prev_obs_day or season_changed
            if day_advanced:
                same_season_observed = (
                    curr_year == prev_year
                    and curr_season == prev_season
                )
                newly_entered_objs = [
                    ev
                    for ev in visible_festivals
                    if not (same_season_observed and str(ev["id"]) in prev_obs_ids)
                ]
                known_omens = {str(x).strip() for x in (state.get("discovered_omens") or ()) if str(x).strip()}
                newly_discovered_omens = [oid for oid in secret_enclave_ids if oid not in known_omens]

    festival_changed = bool(newly_entered_objs)
    newly_entered_ids = [str(ev["id"]) for ev in newly_entered_objs]

    arrival_toast: Optional[Dict[str, Any]] = None
    cue_parts: List[str] = []

    if season_changed:
        if year_changed:
            cue_parts.append(
                f"A new year has dawned — it is now {curr_season_name} Day {curr_season_day}, Year {curr_year}, "
                f"opening under {curr_label.lower()}. Weave the turn of the year naturally into the scene."
            )
        else:
            cue_parts.append(
                f"The season has turned to {curr_season_name} (Day {curr_season_day}, Year {curr_year}), "
                f"bringing {curr_label.lower()}. Reflect subtle seasonal details in the opening sensory prose."
            )

    if festival_changed:
        primary = _pick_primary_festival(newly_entered_objs)
        fest_summary = [
            {
                "id": str(ev["id"]),
                "title": str(ev.get("title") or ev["id"]),
                "short_summary": str(ev.get("short_summary") or ""),
                "titles": dict(ev.get("titles") or {}),
                "short_summaries": dict(ev.get("short_summaries") or {}),
                "emoji": str(ev.get("emoji") or "🎉"),
                "kind": str(ev.get("kind") or "landmark"),
                "is_occult": bool(ev.get("is_occult")),
            }
            for ev in newly_entered_objs
        ]
        titles_joined = " & ".join(
            _sanitize_narrative_cue(item["title"]) or "Festival"
            for item in fest_summary
        )
        cue_parts.append(
            f"Today marks {titles_joined}; let banners, crowds, stalls, or atmospheric omens echo naturally in the scene."
        )
        toast_kind = "season_and_festival" if season_changed else "festival"
        toast_id = (
            f"season-festival-{curr_year}-{curr_season}-{primary['id']}"
            if season_changed
            else f"festival-{curr_year}-{curr_season}-{curr_season_day}-{primary['id']}"
        )
        arrival_toast = {
            "id": toast_id,
            "kind": toast_kind,
            "year": curr_year,
            "season": curr_season,
            "season_name": curr_season_name,
            "season_day": curr_season_day,
            "is_new_year": year_changed,
            "festival_id": str(primary["id"]),
            "festival_title": str(primary.get("title") or primary["id"]),
            "festival_summary": str(primary.get("short_summary") or ""),
            "festival_titles": dict(primary.get("titles") or {}),
            "festival_summaries": dict(primary.get("short_summaries") or {}),
            "festival_emoji": str(primary.get("emoji") or "🎉"),
            "festival_kind": str(primary.get("kind") or "landmark"),
            "is_occult": bool(primary.get("is_occult")),
            "festivals": fest_summary,
        }
    elif season_changed:
        arrival_toast = {
            "id": f"season-{curr_year}-{curr_season}",
            "kind": "season",
            "year": curr_year,
            "season": curr_season,
            "season_name": curr_season_name,
            "season_day": curr_season_day,
            "is_new_year": year_changed,
        }

    weather_shifted = False
    if (
        not season_changed
        and not festival_changed
        and curr_total_day == prev_total_day
        and curr_period != prev_period
        and curr_archetype != prev_archetype
    ):
        weather_shifted = True
        cue_parts.append(
            f"As {curr_period} settles in, the weather outside shifts toward {curr_label.lower()}; "
            f"note this gradual atmospheric change subtly if relevant to the scene."
        )

    if not is_silent_phase2_seed and (curr_total_day != prev_total_day or season_changed) and active_birthdays:
        bday_names = [
            _sanitize_narrative_cue(str(b.get("name") or b.get("npc_key") or ""))
            for b in active_birthdays
            if isinstance(b, Mapping) and str(b.get("name") or b.get("npc_key") or "").strip()
        ]
        bday_names = [n for n in bday_names if n]
    else:
        bday_names = []

    player_bday_list = [
        {
            "user_id": int(pb.get("user_id") or 0),
            "character_id": int(pb.get("character_id") or 0),
            "name": _sanitize_narrative_cue(str(pb.get("name") or "Traveler")) or "Traveler",
            "season": str(pb.get("season") or curr_season),
            "day_of_season": int(pb.get("day_of_season") or curr_season_day),
            "is_player": True,
        }
        for pb in (active_player_birthdays or ())
        if isinstance(pb, Mapping) and str(pb.get("name") or "").strip()
    ]
    prev_pb_day = int(prev.get("observed_player_birthday_day") or prev_total_day)
    player_bday_day_advanced = bool(curr_total_day != prev_pb_day or curr_total_day != prev_total_day or season_changed)
    player_birthday_changed = bool(not is_silent_phase2_seed and player_bday_list and player_bday_day_advanced)

    if player_birthday_changed:
        eff_lang = str(lang or "en").strip().lower().split("-")[0][:2]
        p_names_joined = ", ".join(pb["name"] for pb in player_bday_list[:4])
        shared_npcs_hud = [compact_hud_birthday(b) for b in (active_birthdays or ()) if isinstance(b, Mapping)]
        shared_flag = bool(bday_names)
        if shared_flag:
            cue_parts.append(
                f"Shared Birthday! Today is both {p_names_joined}'s birthday and {', '.join(bday_names[:3])}'s birthday — celebrate the shared occasion naturally."
            )
        else:
            cue_parts.append(
                f"Today is {p_names_joined}'s birthday — weave warm wishes, treats, or subtle celebratory moments naturally into the scene."
            )

        bday_title = localization.get_calendar_c2_label("player_birthday_toast_title", language=eff_lang)
        shared_note = (
            localization.get_calendar_c2_label("shared_birthday_toast_note", language=eff_lang).replace(
                "{names}", ", ".join(bday_names[:3])
            )
            if shared_flag
            else ""
        )
        combined_kinds: List[str] = []
        if season_changed:
            combined_kinds.append("season")
        if festival_changed:
            combined_kinds.append("festival")
        combined_kinds.append("player_birthday")
        if shared_flag:
            combined_kinds.append("shared_birthday")

        if arrival_toast is not None:
            if season_changed and festival_changed:
                arrival_toast["kind"] = "season_festival_and_player_birthday"
            elif festival_changed:
                arrival_toast["kind"] = "festival_and_player_birthday"
            elif season_changed:
                arrival_toast["kind"] = "season_and_player_birthday"
            arrival_toast["id"] = f"{arrival_toast['id']}-pbday"
            arrival_toast["has_player_birthday"] = True
            arrival_toast["player_birthdays"] = player_bday_list
            arrival_toast["player_birthday_title"] = bday_title
            arrival_toast["has_shared_birthday"] = shared_flag
            arrival_toast["shared_npc_birthdays"] = shared_npcs_hud
            arrival_toast["shared_birthday_note"] = shared_note
            arrival_toast["combined_kinds"] = combined_kinds
        else:
            arrival_toast = {
                "id": f"player-birthday-{curr_year}-{curr_season}-{curr_season_day}",
                "kind": "player_birthday",
                "year": curr_year,
                "season": curr_season,
                "season_name": curr_season_name,
                "season_day": curr_season_day,
                "is_new_year": year_changed,
                "has_player_birthday": True,
                "player_birthdays": player_bday_list,
                "player_birthday_title": bday_title,
                "has_shared_birthday": shared_flag,
                "shared_npc_birthdays": shared_npcs_hud,
                "shared_birthday_note": shared_note,
                "combined_kinds": combined_kinds,
            }
    elif bday_names:
        cue_parts.append(f"Today is also the birthday of {', '.join(bday_names[:3])}.")

    return {
        "season_changed": season_changed,
        "year_changed": year_changed,
        "weather_shifted": weather_shifted,
        "festival_changed": festival_changed,
        "player_birthday_changed": player_birthday_changed,
        "newly_entered_festival_ids": newly_entered_ids,
        "newly_discovered_omens": newly_discovered_omens,
        "is_silent_phase2_seed": is_silent_phase2_seed,
        "arrival_toast": arrival_toast,
        "llm_transition_cue": _sanitize_narrative_cue(" ".join(cue_parts)),
        "next_last_observed": curr_snapshot,
    }


__all__ = ["detect_calendar_and_weather_transitions"]
