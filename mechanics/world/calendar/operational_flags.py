"""Pure Layer-2 day/year operational schedule & weather deviation flags for calendar HUDs."""
from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence

from .calendar_engine import resolve_calendar_date
from .constants import normalize_season_length
from .festival_engine import resolve_year_festivals
from .seasonal_modifiers import load_seasonal_mechanics_catalog
from .weather_engine import resolve_overlay_profile

_SEVERE_WEATHER_ARCHETYPES: frozenset[str] = frozenset({"blizzard", "thunderstorm"})
_CAMPUS_EVE_FESTIVAL_IDS: frozenset[str] = frozenset({
    "hs_culture_festival",
    "hs_sports_festival",
    "hs_winter_formal_prom",
    "hs_halloween_bash",
    "hs_club_recruitment_fair",
})
_CURFEW_SCHEDULE_GENRES: frozenset[str] = frozenset({"dark_fantasy", "nuclear_post_apocalypse"})
_COASTAL_WINTER_PIVOT_NODES: frozenset[str] = frozenset({
    "loc_seaside_cafe",
    "loc_pool",
    "loc_sandy_beach",
    "loc_campsite",
    "loc_picnic_pavilions",
})
_WINTER_PIVOT_GENRE_KEYS: frozenset[str] = frozenset({
    "high_school",
    "slice_of_life",
    "urban_fantasy",
})


def _fmt_hhmm_minute(minute: int) -> str:
    m = int(minute or 0) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def build_day_operational_flags(
    *,
    calendar_date: Mapping[str, Any],
    day_events: Sequence[Mapping[str, Any]] | None = (),
    prev_day_events: Sequence[Mapping[str, Any]] | None = (),
    next_day_events: Sequence[Mapping[str, Any]] | None = (),
    scen_key: str = "fantasy",
    is_adult_ahs: bool = False,
    weather_day_entry: Mapping[str, Any] | None = None,
    is_temporal_stasis: bool = False,
    has_coastal_winter_venues: Optional[bool] = None,
) -> dict[str, Any]:
    """Build an exception-only dict of active operational schedule/weather deviations for one calendar day."""
    if is_temporal_stasis:
        return {}

    from mechanics.world.presence.world_schedule import (
        is_high_school_setting,
        resolve_genre_schedule_key,
    )

    genre_key = resolve_genre_schedule_key(scen_key)
    is_hs = bool(is_high_school_setting(scen_key) and genre_key == "high_school")
    flags: dict[str, Any] = {}

    visible_today = [
        ev for ev in (day_events or ())
        if isinstance(ev, Mapping) and not bool(ev.get("is_masked_omen"))
    ]

    suspend_classes = False
    campus_open_visitors = False
    ext_until_minute = 0
    today_landmark_ids: set[str] = set()
    for ev in visible_today:
        eid = str(ev.get("id") or "").strip()
        if eid and str(ev.get("kind") or "").lower() == "landmark":
            today_landmark_ids.add(eid)
        ovr = ev.get("schedule_overrides") if isinstance(ev.get("schedule_overrides"), Mapping) else {}
        if ovr.get("suspend_school_classes"):
            suspend_classes = True
        if ev.get("public_visitor_campus") or ovr.get("unlock_campus_weekend"):
            campus_open_visitors = True
        e_ext = int(ovr.get("extended_hours_until_minute") or 0)
        c_close = int(ovr.get("commercial_close_minute") or 0)
        curf_m = int(ovr.get("curfew_minute") or 0)
        if e_ext > 0:
            ext_until_minute = max(ext_until_minute, e_ext)
        elif c_close > 1440 or curf_m > 1440:
            ext_until_minute = max(ext_until_minute, max(c_close, curf_m) - 1440)
        elif c_close > 1320 or curf_m > 1200:
            ext_until_minute = max(ext_until_minute, max(c_close, curf_m))

    wday_idx = int(calendar_date.get("weekday_index") or 0)
    if is_hs and not is_adult_ahs and wday_idx < 5 and suspend_classes:
        flags["classes_suspended"] = True
    if is_hs and campus_open_visitors:
        flags["campus_open_visitors"] = True
    if ext_until_minute > 0:
        flags["extended_hours_until"] = _fmt_hhmm_minute(ext_until_minute)

    if is_hs and not is_adult_ahs:
        for nev in (next_day_events or ()):
            if not isinstance(nev, Mapping) or bool(nev.get("is_masked_omen")):
                continue
            neid = str(nev.get("id") or "").strip()
            if neid and neid in _CAMPUS_EVE_FESTIVAL_IDS and neid not in today_landmark_ids:
                flags["festival_eve_prep"] = True
                break

    for pev in (prev_day_events or ()):
        if not isinstance(pev, Mapping) or bool(pev.get("is_masked_omen")):
            continue
        p_ovr = pev.get("schedule_overrides") if isinstance(pev.get("schedule_overrides"), Mapping) else {}
        p_ext = int(p_ovr.get("extended_hours_until_minute") or 0)
        p_comm = int(p_ovr.get("commercial_close_minute") or 0)
        p_curf = int(p_ovr.get("curfew_minute") or 0)
        if p_ext > 0 or p_comm > 1440 or p_curf > 1440:
            flags["morning_after_late_start"] = True
            break

    season_str = str(calendar_date.get("season") or "spring").strip().lower()
    if season_str == "winter":
        eff_coastal = (
            bool(has_coastal_winter_venues)
            if has_coastal_winter_venues is not None
            else (genre_key in _WINTER_PIVOT_GENRE_KEYS)
        )
        if eff_coastal:
            flags["seasonal_venue_pivot"] = True

    if genre_key in _CURFEW_SCHEDULE_GENRES:
        sunset_min = int(
            1110 if calendar_date.get("sunset_minute") is None else calendar_date.get("sunset_minute")
        )
        curfew_min = min(1440, sunset_min + 60)
        flags["sunset_curfew"] = _fmt_hhmm_minute(curfew_min)

    if isinstance(weather_day_entry, Mapping) and weather_day_entry:
        ov_prof = resolve_overlay_profile(scen_key)
        hz_map = (
            (load_seasonal_mechanics_catalog().get("combat_weather_modifiers") or {})
            .get("genre_overlay_hazards")
            or {}
        )
        ov_hazards = hz_map.get(ov_prof) if isinstance(hz_map.get(ov_prof), Mapping) else {}

        candidate_archs: list[str] = []
        top_arch = str(weather_day_entry.get("archetype") or "").strip().lower()
        if top_arch:
            candidate_archs.append(top_arch)
        raw_periods = weather_day_entry.get("periods")
        if isinstance(raw_periods, Mapping):
            for p_obj in raw_periods.values():
                if isinstance(p_obj, Mapping) and p_obj.get("archetype"):
                    candidate_archs.append(str(p_obj["archetype"]).strip().lower())
        elif isinstance(raw_periods, Sequence) and not isinstance(raw_periods, (str, bytes)):
            for p_obj in raw_periods:
                if isinstance(p_obj, Mapping) and p_obj.get("archetype"):
                    candidate_archs.append(str(p_obj["archetype"]).strip().lower())

        if any(a in _SEVERE_WEATHER_ARCHETYPES or isinstance(ov_hazards.get(a), Mapping) for a in candidate_archs):
            flags["storm_shelter_advisory"] = True

        wf = weather_day_entry.get("weather_front")
        if isinstance(wf, Mapping) and (wf.get("id") or wf.get("name")):
            flags["weather_front"] = {
                "id": str(wf.get("id") or ""),
                "name": str(wf.get("name") or ""),
                "severity": str(wf.get("severity") or "moderate"),
                "category": str(wf.get("category") or "rain"),
                "day_index": int(wf.get("day_index") or 1),
                "duration_days": int(wf.get("duration_days") or 2),
            }

    return flags


def build_year_operational_flags(
    *,
    overview: Mapping[str, Any],
    year_plan: Mapping[str, Any],
    prev_year_plan: Mapping[str, Any] | None = None,
    next_year_plan: Mapping[str, Any] | None = None,
    weather_by_day: Mapping[str, Mapping[str, Any]] | None = None,
    scen_key: str = "fantasy",
    is_adult_ahs: bool = False,
    nodes_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    is_temporal_stasis: bool = False,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Build `(operational_flags_by_day, operational_flags_by_season_day)` for an overview year."""
    if is_temporal_stasis:
        return {}, {}

    from mechanics.world.presence.world_schedule import resolve_genre_schedule_key

    genre_key = resolve_genre_schedule_key(scen_key)
    if nodes_by_id:
        node_ids_low = {str(nid or "").strip().lower() for nid in nodes_by_id.keys()}
        has_coastal = bool(node_ids_low & _COASTAL_WINTER_PIVOT_NODES) or (genre_key in _WINTER_PIVOT_GENRE_KEYS)
    else:
        has_coastal = genre_key in _WINTER_PIVOT_GENRE_KEYS

    slen = normalize_season_length(overview.get("season_length"))
    seasons_seq = ("spring", "summer", "autumn", "winter")
    by_sday_curr = (year_plan.get("by_season_day") or {}) if isinstance(year_plan, Mapping) else {}
    by_sday_prev = (prev_year_plan.get("by_season_day") or {}) if isinstance(prev_year_plan, Mapping) else {}
    by_sday_next = (next_year_plan.get("by_season_day") or {}) if isinstance(next_year_plan, Mapping) else {}
    seasons_meta: dict[str, Mapping[str, Any]] = {
        str(s_obj.get("key") or ""): s_obj
        for s_obj in (overview.get("seasons") or ())
        if isinstance(s_obj, Mapping)
    }

    today_obj = overview.get("today") if isinstance(overview.get("today"), Mapping) else {}
    curr_total_day = max(1, int(today_obj.get("total_day") or 1))
    weather_map = weather_by_day if isinstance(weather_by_day, Mapping) else {}

    def _adjacent_events(s_idx: int, dos: int, offset: int) -> Sequence[Mapping[str, Any]]:
        if offset < 0:
            if dos > 1:
                return by_sday_curr.get(f"{seasons_seq[s_idx]}:{dos - 1}") or ()
            if s_idx > 0:
                return by_sday_curr.get(f"{seasons_seq[s_idx - 1]}:{slen}") or ()
            if by_sday_prev:
                return by_sday_prev.get(f"winter:{slen}") or ()
            return ()
        if dos < slen:
            return by_sday_curr.get(f"{seasons_seq[s_idx]}:{dos + 1}") or ()
        if s_idx < len(seasons_seq) - 1:
            return by_sday_curr.get(f"{seasons_seq[s_idx + 1]}:1") or ()
        if by_sday_next:
            return by_sday_next.get("spring:1") or ()
        return ()

    by_day: dict[str, dict[str, Any]] = {}
    by_sday: dict[str, dict[str, Any]] = {}
    for s_obj in (overview.get("seasons") or ()):
        if not isinstance(s_obj, Mapping):
            continue
        s_key = str(s_obj.get("key") or "spring")
        s_idx = int(s_obj.get("index") or seasons_seq.index(s_key))
        sunset_min = int(
            1110 if (seasons_meta.get(s_key) or {}).get("sunset_minute") is None else seasons_meta[s_key]["sunset_minute"]
        )
        for week in (s_obj.get("weeks") or ()):
            for d_cell in (week or ()):
                if not isinstance(d_cell, Mapping) or d_cell.get("has_exact_day") is False:
                    continue
                dos = int(d_cell.get("day_of_season") or 1)
                t_day = d_cell.get("total_day")
                sday_k = f"{s_key}:{dos}"
                cell_date = {
                    **d_cell,
                    "season": s_key,
                    "season_index": s_idx,
                    "day_of_season": dos,
                    "sunset_minute": sunset_min,
                }
                w_entry = None
                if t_day is not None:
                    td_int = int(t_day)
                    if curr_total_day <= td_int <= curr_total_day + 7:
                        w_entry = weather_map.get(str(td_int))
                day_flags = build_day_operational_flags(
                    calendar_date=cell_date,
                    day_events=by_sday_curr.get(sday_k) or (),
                    prev_day_events=_adjacent_events(s_idx, dos, -1),
                    next_day_events=_adjacent_events(s_idx, dos, 1),
                    scen_key=scen_key,
                    is_adult_ahs=is_adult_ahs,
                    weather_day_entry=w_entry,
                    is_temporal_stasis=False,
                    has_coastal_winter_venues=has_coastal,
                )
                if day_flags:
                    by_sday[sday_k] = day_flags
                    if t_day is not None:
                        by_day[str(int(t_day))] = dict(day_flags)

    return by_day, by_sday


def resolve_today_and_tomorrow_operational_flags(
    *,
    curr_day: int,
    cal_date: Mapping[str, Any],
    season_length: int,
    calendar_state: Mapping[str, Any],
    scen_key: str,
    fest_ctx: Mapping[str, Any],
    year_plans_cache: dict[int, dict[str, Any]],
    weather_today_entry: Mapping[str, Any] | None = None,
    weather_tomorrow_entry: Mapping[str, Any] | None = None,
    has_coastal_winter_venues: Optional[bool] = None,
    today_events_override: Sequence[Mapping[str, Any]] | None = None,
    overview_flags_by_day: Mapping[str, Mapping[str, Any]] | None = None,
    target_year: int | None = None,
    is_temporal_stasis: bool = False,
    lang: str = "en",
    debug_reveal_all: bool = False,
    discovered_villages: Sequence[str] | None = None,
    spirit_realm_discovered: Optional[bool] = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Resolve `(today_operational_flags, tomorrow_operational_flags)` and memoize adjacent-year plans."""
    if is_temporal_stasis:
        return {}, {}

    curr_y_int = int(cal_date["year"])
    slen = normalize_season_length(season_length)
    is_adult_ahs = bool(fest_ctx.get("is_adult_ahs"))
    disc_omens = fest_ctx.get("discovered_omens")
    eff_villages = list(discovered_villages if discovered_villages is not None else (fest_ctx.get("discovered_villages") or ()))
    eff_spirit = bool(spirit_realm_discovered if spirit_realm_discovered is not None else fest_ctx.get("spirit_realm_discovered"))

    def _get_year_plan(yr: int) -> dict[str, Any]:
        cached = year_plans_cache.get(yr)
        if isinstance(cached, dict) and cached:
            return cached
        plan = resolve_year_festivals(
            yr,
            slen,
            scen_key,
            is_adult_ahs=is_adult_ahs,
            discovered_omens=disc_omens,
            discovered_villages=eff_villages,
            spirit_realm_discovered=eff_spirit,
            lang=lang,
            debug_reveal_all=bool(debug_reveal_all),
        )
        year_plans_cache[yr] = plan
        return plan

    curr_y_plan = year_plans_cache.get(curr_y_int)
    if not isinstance(curr_y_plan, dict) or not curr_y_plan:
        fest_yp = fest_ctx.get("year_plan")
        if isinstance(fest_yp, dict) and fest_yp:
            curr_y_plan = fest_yp
            year_plans_cache[curr_y_int] = fest_yp
        else:
            curr_y_plan = _get_year_plan(curr_y_int)

    today_flags: dict[str, Any] | None = None
    tomorrow_flags: dict[str, Any] | None = None
    if overview_flags_by_day is not None and target_year is not None and int(target_year) == curr_y_int:
        if str(curr_day) in overview_flags_by_day:
            today_flags = dict(overview_flags_by_day[str(curr_day)])
        if str(curr_day + 1) in overview_flags_by_day:
            tomorrow_flags = dict(overview_flags_by_day[str(curr_day + 1)])

    if today_flags is not None and tomorrow_flags is not None:
        return today_flags, tomorrow_flags

    next_cal_d = resolve_calendar_date(curr_day + 1, season_length=slen, calendar_state=calendar_state)
    next_y_plan = _get_year_plan(int(next_cal_d["year"]))
    next_evs = (next_y_plan.get("by_season_day") or {}).get(
        f"{next_cal_d['season']}:{int(next_cal_d['day_of_season'])}"
    ) or ()

    if today_events_override is not None:
        today_evs = today_events_override
    else:
        today_evs = (curr_y_plan.get("by_season_day") or {}).get(
            f"{cal_date['season']}:{int(cal_date['day_of_season'])}"
        ) or ()

    if today_flags is None:
        prev_evs: Any = ()
        if curr_day > 1:
            prev_cal_d = resolve_calendar_date(curr_day - 1, season_length=slen, calendar_state=calendar_state)
            prev_y_plan = _get_year_plan(int(prev_cal_d["year"]))
            prev_evs = (prev_y_plan.get("by_season_day") or {}).get(
                f"{prev_cal_d['season']}:{int(prev_cal_d['day_of_season'])}"
            ) or ()
        today_flags = build_day_operational_flags(
            calendar_date=cal_date,
            day_events=today_evs,
            prev_day_events=prev_evs,
            next_day_events=next_evs,
            scen_key=scen_key,
            is_adult_ahs=is_adult_ahs,
            weather_day_entry=weather_today_entry,
            is_temporal_stasis=False,
            has_coastal_winter_venues=has_coastal_winter_venues,
        )

    if tomorrow_flags is None:
        next2_cal_d = resolve_calendar_date(curr_day + 2, season_length=slen, calendar_state=calendar_state)
        next2_y_plan = _get_year_plan(int(next2_cal_d["year"]))
        next2_evs = (next2_y_plan.get("by_season_day") or {}).get(
            f"{next2_cal_d['season']}:{int(next2_cal_d['day_of_season'])}"
        ) or ()
        tomorrow_flags = build_day_operational_flags(
            calendar_date=next_cal_d,
            day_events=next_evs,
            prev_day_events=today_evs,
            next_day_events=next2_evs,
            scen_key=scen_key,
            is_adult_ahs=is_adult_ahs,
            weather_day_entry=weather_tomorrow_entry,
            is_temporal_stasis=False,
            has_coastal_winter_venues=has_coastal_winter_venues,
        )

    return today_flags, tomorrow_flags


__all__ = [
    "build_day_operational_flags",
    "build_year_operational_flags",
    "resolve_today_and_tomorrow_operational_flags",
]
