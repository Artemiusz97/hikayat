"""Single-pass preloaded calendar, festival, weather, and birthday context for O(1) schedule evaluation."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import db
from mechanics.characters.rosters.origin_mode import is_adult_ahs_operative_fail_closed
from mechanics.world.calendar import (
    is_safe_zone_for_birthday_dropby,
    make_player_birthday_award_key,
    normalize_season_length,
    parse_calendar_state,
    resolve_calendar_date,
    resolve_current_weather,
    resolve_festivals_for_date,
    resolve_overlay_profile,
    select_birthday_dropby_contact,
)
from mechanics.world.calendar.operational_flags import (
    build_day_operational_flags,
    build_year_operational_flags,
    resolve_today_and_tomorrow_operational_flags,
)
from mechanics.world.calendar.seasonal_modifiers import load_seasonal_mechanics_catalog
from mechanics.world.locations.constants import (
    _SANCTUARY_EXCLUDED_KEYWORDS,
    _SANCTUARY_PREFERRED_KEYWORDS,
)
from mechanics.world.venues.venue_templates import parse_node_state

from .calendar_redirects import (
    _active_events_list,
    _canon_token,
    get_active_festival_hub_nodes,
    get_npc_morning_after_wake_shift,
    is_node_festival_hub_zone,
    is_node_indoor,
    is_npc_birthday_today,
    is_summer_season,
    is_winter_season,
    resolve_calendar_festival_hub_with_ctx,
    resolve_festival_eve_prep_node,
    resolve_npc_calendar_redirect,
    resolve_storm_shelter_with_ctx,
    resolve_targeted_storm_pivot_node,
    resolve_winter_coastal_pivot_node,
)

_LATE_STAFF_SHIFTS: frozenset[str] = frozenset({"evening", "night", "rotating"})
_SEVERE_WEATHER_ARCHETYPES: frozenset[str] = frozenset({"blizzard", "thunderstorm"})
_CAMPUS_EVE_FESTIVAL_IDS: frozenset[str] = frozenset({
    "hs_culture_festival",
    "hs_sports_festival",
    "hs_winter_formal_prom",
    "hs_halloween_bash",
    "hs_club_recruitment_fair",
})


def _resolve_sanctuary_in_memory(nodes_by_id: Mapping[str, Mapping[str, Any]]) -> str:
    nodes = [n for n in nodes_by_id.values() if isinstance(n, Mapping)]
    if not nodes:
        return ""
    facilities = [n for n in nodes if str(n.get("node_type") or "").upper() == "FACILITY"] or list(nodes)
    for fac in facilities:
        nid = str(fac.get("node_id") or "")
        if nid and parse_node_state(dict(fac)).get("safe_sanctuary_exempt"):
            return nid
    for fac in facilities:
        nid = str(fac.get("node_id") or "")
        tier = str(fac.get("access_tier") or "open").lower()
        blob = f"{nid} {fac.get('name') or ''}".lower()
        if (
            tier == "open"
            and not any(ex in blob for ex in _SANCTUARY_EXCLUDED_KEYWORDS)
            and any(pk in blob for pk in _SANCTUARY_PREFERRED_KEYWORDS)
        ):
            return nid
    for fac in facilities:
        nid = str(fac.get("node_id") or "")
        tier = str(fac.get("access_tier") or "open").lower()
        blob = f"{nid} {fac.get('name') or ''}".lower()
        if tier == "open" and not any(ex in blob for ex in _SANCTUARY_EXCLUDED_KEYWORDS):
            return nid
    return ""


def _build_late_staff_index(roster_rows: Sequence[Mapping[str, Any]] | None) -> tuple[frozenset[str], bool]:
    if roster_rows is None:
        return frozenset(), False
    venues: set[str] = set()
    for row in roster_rows:
        if not isinstance(row, Mapping):
            continue
        status = str(row.get("staff_status") or "active").strip().lower()
        if status and status != "active":
            continue
        basic = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
        if row.get("is_deceased") or basic.get("is_deceased") or row.get("alive") is False or basic.get("alive") is False:
            continue
        wp = str(row.get("workplace_node_id") or basic.get("workplace_node_id") or "").strip().lower()
        if not wp:
            continue
        shift = str(row.get("shift_profile") or basic.get("shift_profile") or "").strip().lower()
        is_24h = bool(row.get("is_24h_station") or basic.get("is_24h_station"))
        if is_24h or shift in _LATE_STAFF_SHIFTS:
            venues.add(wp)
    return frozenset(venues), True


@dataclass
class CalendarScheduleContext:
    """Immutable-contract preloaded schedule, calendar, festival, weather, and birthday snapshot."""

    session_id: int
    scen_key: str
    current_day: int
    current_minute: int
    season_length: int
    calendar_state: dict[str, Any]
    calendar_date: dict[str, Any]
    is_temporal_stasis: bool
    is_adult_ahs: bool
    campus_classes_suspended: bool
    player_classes_suspended: bool
    unlock_campus_weekend: bool
    extended_hours_active_now: bool
    extended_commercial_open_now: bool
    extended_curfew_lifted_now: bool
    extended_hours_until_minute: int
    post_midnight_extended: bool
    same_day_extended_hours: bool
    festival_titles: tuple[str, ...]
    festival_bundle: dict[str, Any]
    has_landmark_festival: bool
    is_major_break_or_night_holiday: bool
    hub_festivals: tuple[dict[str, Any], ...]
    weather_archetype: str
    is_extreme_storm: bool
    active_birthdays: tuple[dict[str, Any], ...]
    birthday_npc_keys: frozenset[str]
    player_household_id: int | None
    birthday_seed: int
    nodes_by_id: Mapping[str, Mapping[str, Any]]
    sanctuary_nid: str
    venues_with_late_staff: frozenset[str]
    has_roster_staff_index: bool
    season: str = ""
    sunrise_minute: int = -1
    sunset_minute: int = -1
    is_festival_eve: bool = False
    eve_festival_ids: tuple[str, ...] = ()
    eve_campus_festival_ids: tuple[str, ...] = ()
    eve_festival_titles: tuple[str, ...] = ()
    is_post_festival_morning_after: bool = False
    morning_after_wake_shift_min: int = 0
    birthday_dropby_npc_key: str = ""
    birthday_dropby_target_node_id: str = ""
    lang: str = "en"
    active_events: tuple[Mapping[str, Any], ...] = ()
    _root_zone_cache: dict[str, str] = field(default_factory=dict, repr=False)
    _indoor_cache: dict[tuple[str, str], bool] = field(default_factory=dict, repr=False)
    _hub_nodes_by_fest: dict[str, list[str]] = field(default_factory=dict, repr=False)
    _shelter_pools: dict[tuple[str, str, bool], list[str]] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        cdate = self.calendar_date if isinstance(self.calendar_date, Mapping) else {}
        if not self.season:
            self.season = str(cdate.get("season") or "spring").strip().lower() or "spring"
        else:
            self.season = str(self.season).strip().lower() or "spring"
        if self.sunrise_minute < 0:
            raw_sr = cdate.get("sunrise_minute")
            self.sunrise_minute = int(360 if raw_sr is None else raw_sr)
        if self.sunset_minute < 0:
            raw_ss = cdate.get("sunset_minute")
            self.sunset_minute = int(1110 if raw_ss is None else raw_ss)


def build_calendar_schedule_context(
    session_id: int,
    scen_key: str,
    current_day: int,
    current_minute: int,
    *,
    session: Mapping[str, Any] | None = None,
    nodes_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    roster_rows: Sequence[Mapping[str, Any]] | None = None,
    contacts: Sequence[Mapping[str, Any]] | None = None,
    characters: Sequence[Mapping[str, Any]] | None = None,
    active_events: Sequence[Mapping[str, Any]] | None = None,
    include_birthdays: bool = True,
    lang: str | None = None,
    debug_reveal_all: bool = False,
    current_node_id: str = "",
    current_location: str = "",
    in_combat: bool = False,
    person_ties: Sequence[Mapping[str, Any]] | None = None,
) -> CalendarScheduleContext:
    """Build an O(1)-query calendar/festival/weather/birthday context from preloaded state."""
    from mechanics.system.calendar_context import _detect_session_stasis, resolve_session_festival_context
    from mechanics.world.presence.world_schedule import resolve_calendar_schedule_overrides

    sid = int(session_id or 0)
    safe_day = max(1, int(current_day or 1))
    safe_min = int(480 if current_minute is None else current_minute) % 1440

    sess_obj: dict[str, Any] = dict(session) if isinstance(session, Mapping) else {}
    if sid > 0 and (
        not sess_obj
        or not sess_obj.get("scenario")
        or "season_length" not in sess_obj
        or ("calendar_state" not in sess_obj and "calendar_state_json" not in sess_obj)
    ):
        db_meta = db.get_session_meta(sid) or {}
        if db_meta:
            merged_meta = dict(db_meta)
            merged_meta.update(sess_obj)
            sess_obj = merged_meta

    eff_scen = str(scen_key or sess_obj.get("scenario") or "fantasy").strip() or "fantasy"
    eff_lang = str(lang or sess_obj.get("language") or "en").strip() or "en"
    eff_events = tuple(_active_events_list(active_events))

    if nodes_by_id is not None:
        eff_nodes: Mapping[str, Mapping[str, Any]] = nodes_by_id
    elif sid > 0:
        world_nodes = db.get_session_world_nodes(sid) or []
        eff_nodes = {
            str(n["node_id"]): n
            for n in world_nodes
            if isinstance(n, Mapping) and n.get("node_id")
        }
    else:
        eff_nodes = {}

    is_adult_ahs = bool(is_adult_ahs_operative_fail_closed(sess_obj or None, session_id=sid, scen_key=eff_scen))

    campus_ovr = resolve_calendar_schedule_overrides(
        scen_key=eff_scen,
        current_day=safe_day,
        current_minute=safe_min,
        session=sess_obj or None,
        session_id=sid,
        is_adult_ahs_override=False,
        nodes_by_id=eff_nodes,
        active_events=active_events,
    )
    is_stasis = bool(campus_ovr.get("is_temporal_stasis")) or _detect_session_stasis(sess_obj)

    eff_nodes_list = list(eff_nodes.values()) if eff_nodes else ([] if nodes_by_id is not None else None)
    eff_contacts_arg = list(contacts) if contacts is not None else ([] if not include_birthdays else None)
    eff_nid_str = str(current_node_id or sess_obj.get("current_node_id") or "").strip()
    eff_loc_str = str(current_location or sess_obj.get("current_location") or "").strip()
    want_player_bday = bool(include_birthdays and not is_stasis and not in_combat and eff_nid_str)
    f_ctx = resolve_session_festival_context(
        sid,
        session=sess_obj or None,
        current_day=safe_day,
        lang=eff_lang,
        nodes=eff_nodes_list,
        contacts=eff_contacts_arg,
        characters=characters,
        debug_reveal_all=debug_reveal_all,
        include_birthdays=bool(include_birthdays and not is_stasis),
        include_player_birthdays=want_player_bday,
        is_temporal_stasis=is_stasis,
    )

    slen = normalize_season_length(f_ctx.get("season_length") or sess_obj.get("season_length"))
    cal_state = parse_calendar_state(f_ctx.get("calendar_state"))
    cal_date = dict(f_ctx.get("calendar_date") or resolve_calendar_date(safe_day, season_length=slen, calendar_state=cal_state))
    season_str = str(cal_date.get("season") or "spring").strip().lower() or "spring"
    sunrise_min = int(360 if cal_date.get("sunrise_minute") is None else cal_date.get("sunrise_minute"))
    sunset_min = int(1110 if cal_date.get("sunset_minute") is None else cal_date.get("sunset_minute"))
    bday_seed = int(f_ctx.get("birthday_seed") or sid or 0)
    player_hh_id = f_ctx.get("player_household_id")

    fest_bundle = dict(f_ctx.get("festival_bundle") or {})
    today_ovr = dict(fest_bundle.get("schedule_overrides") or {})

    if is_stasis:
        campus_classes_suspended = False
        player_classes_suspended = False
        unlock_campus_weekend = False
        ext_active = False
        ext_comm = False
        ext_curfew = False
        ext_until = 0
        post_mid = False
        same_day_ext = False
        fest_titles: tuple[str, ...] = ()
        has_landmark = False
        is_major_holiday = False
        hub_fests: tuple[dict[str, Any], ...] = ()
        w_arch = "clear"
        is_storm = False
        bdays: tuple[dict[str, Any], ...] = ()
        bday_keys: frozenset[str] = frozenset()
        is_fest_eve = False
        eve_fest_ids: tuple[str, ...] = ()
        eve_campus_ids: tuple[str, ...] = ()
        eve_titles: tuple[str, ...] = ()
        is_morning_after = False
        morning_after_shift = 0
    else:
        is_public_campus_festival = bool(campus_ovr.get("public_visitor_campus"))
        campus_classes_suspended = bool(campus_ovr.get("suspend_school_classes")) and not is_public_campus_festival
        player_classes_suspended = bool(campus_ovr.get("suspend_school_classes") and not is_adult_ahs)
        unlock_campus_weekend = bool(campus_ovr.get("unlock_campus_weekend"))
        ext_active = bool(campus_ovr.get("extended_hours_active_now"))
        ext_comm = bool(campus_ovr.get("extended_commercial_open_now"))
        ext_curfew = bool(campus_ovr.get("extended_curfew_lifted_now"))
        ext_until = int(campus_ovr.get("extended_hours_until_minute") or 0)
        post_mid = bool(campus_ovr.get("post_midnight_extended"))
        today_ext_min = int(today_ovr.get("extended_hours_until_minute") or 0)
        today_comm = today_ovr.get("commercial_close_minute")
        today_curf = today_ovr.get("curfew_minute")
        same_day_ext = bool(
            today_ext_min > 0
            or (today_comm is not None and int(today_comm) > 1320)
            or (today_curf is not None and int(today_curf) > 1200)
        )
        fest_titles = tuple(
            str(t).strip()
            for t in (campus_ovr.get("festival_titles") or ())
            if str(t).strip()
        )
        landmarks = [
            ev
            for ev in (fest_bundle.get("landmarks") or ())
            if isinstance(ev, Mapping) and not ev.get("is_masked_omen")
        ]
        has_landmark = bool(landmarks)
        is_major_holiday = bool(has_landmark and (campus_classes_suspended or same_day_ext))

        today_landmark_ids = {
            str(ev.get("id") or "").strip()
            for ev in landmarks
            if str(ev.get("id") or "").strip()
        }
        tomorrow_date = resolve_calendar_date(safe_day + 1, season_length=slen, calendar_state=cal_state)
        tomorrow_bundle = resolve_festivals_for_date(
            tomorrow_date,
            eff_scen,
            is_adult_ahs=is_adult_ahs,
            lang=eff_lang,
            debug_reveal_all=debug_reveal_all,
        )
        eve_id_list: list[str] = []
        eve_campus_list: list[str] = []
        eve_title_list: list[str] = []
        for ev in (tomorrow_bundle.get("landmarks") or ()):
            if not isinstance(ev, Mapping) or ev.get("is_masked_omen"):
                continue
            eid = str(ev.get("id") or "").strip()
            if not eid or eid in today_landmark_ids:
                continue
            if eid not in eve_id_list:
                eve_id_list.append(eid)
            if eid in _CAMPUS_EVE_FESTIVAL_IDS and eid not in eve_campus_list:
                eve_campus_list.append(eid)
            etitle = str(ev.get("title") or "").strip()
            if etitle and etitle not in eve_title_list:
                eve_title_list.append(etitle)
        is_fest_eve = bool(eve_id_list)
        eve_fest_ids = tuple(eve_id_list)
        eve_campus_ids = tuple(eve_campus_list)
        eve_titles = tuple(eve_title_list)

        is_morning_after = False
        morning_after_shift = 0
        if safe_day > 1:
            yest_date = resolve_calendar_date(safe_day - 1, season_length=slen, calendar_state=cal_state)
            yest_bundle = resolve_festivals_for_date(
                yest_date,
                eff_scen,
                is_adult_ahs=is_adult_ahs,
                lang=eff_lang,
                debug_reveal_all=debug_reveal_all,
            )
            yest_ovr = dict(yest_bundle.get("schedule_overrides") or {})
            yest_ext_min = int(yest_ovr.get("extended_hours_until_minute") or 0)
            yest_comm = int(yest_ovr.get("commercial_close_minute") or 0)
            yest_curf = int(yest_ovr.get("curfew_minute") or 0)
            eff_yest_until = yest_ext_min if yest_ext_min > 0 else max(0, max(yest_comm, yest_curf) - 1440)
            if eff_yest_until > 0 and safe_min >= eff_yest_until and not post_mid:
                is_morning_after = True
                morning_after_shift = 90

        raw_hub_fests = [
            dict(ev)
            for ev in list(fest_bundle.get("landmarks") or ()) + list(fest_bundle.get("occult_events") or ())
            if isinstance(ev, Mapping)
            and not ev.get("is_masked_omen")
            and int(ev.get("crowd_pull_pct") or 0) > 0
            and (ev.get("hub_zone_hints") or ())
        ]
        raw_hub_fests.sort(key=lambda item: (-int(item.get("crowd_pull_pct") or 0), str(item.get("id") or "")))
        hub_fests = tuple(raw_hub_fests)

        w_res = resolve_current_weather(
            sid,
            safe_day,
            safe_min,
            season_length=slen,
            calendar_state=cal_state,
            scenario_key=eff_scen,
            include_forecast=False,
        )
        w_active = w_res.get("active") if isinstance(w_res.get("active"), Mapping) else {}
        w_arch = str(w_active.get("archetype") or "clear").strip().lower() or "clear"
        is_storm = w_arch in _SEVERE_WEATHER_ARCHETYPES
        if not is_storm:
            ov_prof = resolve_overlay_profile(eff_scen)
            hz_map = ((load_seasonal_mechanics_catalog().get("combat_weather_modifiers") or {}).get("genre_overlay_hazards") or {})
            is_storm = isinstance((hz_map.get(ov_prof) or {}).get(w_arch), Mapping)

        bdays = tuple(dict(b) for b in (f_ctx.get("active_birthdays") or ()) if isinstance(b, Mapping))
        b_keys: set[str] = set()
        for bd in bdays:
            for fld in ("name", "npc_key", "canon_npc_key"):
                raw_k = str(bd.get(fld) or "").strip().lower()
                if raw_k:
                    b_keys.add(raw_k)
                    slug_k = _canon_token(raw_k)
                    if slug_k:
                        b_keys.add(slug_k)
        bday_keys = frozenset(b_keys)

    sanctuary_nid = _resolve_sanctuary_in_memory(eff_nodes)
    if not sanctuary_nid and nodes_by_id is None and sid > 0:
        try:
            from mechanics.world.locations.access_gate import get_designated_hub_sanctuary_node_id

            sanctuary_nid = str(get_designated_hub_sanctuary_node_id(sid) or "").strip()
        except Exception:
            sanctuary_nid = ""

    late_venues, has_staff_idx = _build_late_staff_index(roster_rows)

    bday_dropby_npc_key = ""
    bday_dropby_target_nid = ""
    if want_player_bday and eff_nid_str:
        active_pb = f_ctx.get("active_player_birthdays") or []
        awarded_map = cal_state.get("player_birthday_awarded") if isinstance(cal_state.get("player_birthday_awarded"), Mapping) else {}
        curr_yr = max(1, int(cal_date.get("year") or 1))
        has_unclaimed_gift = any(
            int(pb.get("user_id") or 0) > 0
            and make_player_birthday_award_key(curr_yr, int(pb.get("user_id") or 0), "gift") not in awarded_map
            for pb in active_pb
            if isinstance(pb, Mapping)
        )
        if has_unclaimed_gift and is_safe_zone_for_birthday_dropby(
            eff_nodes.get(eff_nid_str),
            eff_loc_str,
            in_combat=bool(in_combat),
            is_temporal_stasis=is_stasis,
            active_events=eff_events,
        ):
            dropby_contacts = (
                list(contacts)
                if contacts is not None
                else (db.get_contacts(sid, resolve_relations=False, ensure_scene=False) or [] if sid > 0 else [])
            )
            dropby_ties = (
                list(person_ties)
                if person_ties is not None
                else (db.get_session_active_social_ties(sid) or [] if sid > 0 else [])
            )
            chosen_c = select_birthday_dropby_contact(
                dropby_contacts,
                player_household_id=player_hh_id if isinstance(player_hh_id, int) else None,
                person_ties=dropby_ties,
            )
            if chosen_c:
                bday_dropby_npc_key = _canon_token(
                    chosen_c.get("npc_id") or chosen_c.get("npc_key") or chosen_c.get("name")
                )
                if bday_dropby_npc_key:
                    bday_dropby_target_nid = eff_nid_str

    return CalendarScheduleContext(
        session_id=sid,
        scen_key=eff_scen,
        current_day=safe_day,
        current_minute=safe_min,
        season_length=slen,
        calendar_state=cal_state,
        calendar_date=cal_date,
        is_temporal_stasis=is_stasis,
        is_adult_ahs=is_adult_ahs,
        campus_classes_suspended=campus_classes_suspended,
        player_classes_suspended=player_classes_suspended,
        unlock_campus_weekend=unlock_campus_weekend,
        extended_hours_active_now=ext_active,
        extended_commercial_open_now=ext_comm,
        extended_curfew_lifted_now=ext_curfew,
        extended_hours_until_minute=ext_until,
        post_midnight_extended=post_mid,
        same_day_extended_hours=same_day_ext,
        festival_titles=fest_titles,
        festival_bundle=fest_bundle,
        has_landmark_festival=has_landmark,
        is_major_break_or_night_holiday=is_major_holiday,
        hub_festivals=hub_fests,
        weather_archetype=w_arch,
        is_extreme_storm=is_storm,
        active_birthdays=bdays,
        birthday_npc_keys=bday_keys,
        player_household_id=player_hh_id if isinstance(player_hh_id, int) else None,
        birthday_seed=bday_seed,
        nodes_by_id=eff_nodes,
        sanctuary_nid=sanctuary_nid,
        venues_with_late_staff=late_venues,
        has_roster_staff_index=has_staff_idx,
        season=season_str,
        sunrise_minute=sunrise_min,
        sunset_minute=sunset_min,
        is_festival_eve=is_fest_eve,
        eve_festival_ids=eve_fest_ids,
        eve_campus_festival_ids=eve_campus_ids,
        eve_festival_titles=eve_titles,
        is_post_festival_morning_after=is_morning_after,
        morning_after_wake_shift_min=morning_after_shift,
        birthday_dropby_npc_key=bday_dropby_npc_key,
        birthday_dropby_target_node_id=bday_dropby_target_nid,
        lang=eff_lang,
        active_events=eff_events,
    )


__all__ = [
    "CalendarScheduleContext",
    "build_calendar_schedule_context",
    "build_day_operational_flags",
    "build_year_operational_flags",
    "get_active_festival_hub_nodes",
    "get_npc_morning_after_wake_shift",
    "is_node_festival_hub_zone",
    "is_node_indoor",
    "is_npc_birthday_today",
    "is_summer_season",
    "is_winter_season",
    "resolve_calendar_festival_hub_with_ctx",
    "resolve_festival_eve_prep_node",
    "resolve_npc_calendar_redirect",
    "resolve_storm_shelter_with_ctx",
    "resolve_targeted_storm_pivot_node",
    "resolve_today_and_tomorrow_operational_flags",
    "resolve_winter_coastal_pivot_node",
]
