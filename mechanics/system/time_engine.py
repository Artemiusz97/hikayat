from __future__ import annotations
"""
Time & Day/Night Engine for Hikayat.

Provides:
- 24-hour clock simulation (00:00 - 23:59) stored in minutes from midnight (0..1439).
- Weekday tracking (Monday - Sunday).
- Time-of-day phases (Dawn, Morning, Afternoon, Dusk, Night, Midnight) with emoji.
- Setting-aware travel and action time calculations (Modern vs Wilderness/Fantasy).
- Progressive multi-stage fatigue tracking for staying awake past dawn (05:00 AM).
- Bedtime & Sleep resolution (advances to 07:30 AM, restores HP/MP, clears fatigue, rolls Day +1).
- LLM prompt context formatting for narrative atmosphere and lighting.
"""
import json
import logging
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import db
from mechanics.world.calendar import (
    format_calendar_weather_prompt_block,
    get_seasonal_time_phase,
    is_scene_sheltered_or_indoor,
    normalize_season_length,
    resolve_calendar_date,
    resolve_current_weather,
)

log = logging.getLogger("hikayat.time_engine")

DAYS_OF_WEEK = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]

# Time of day phases mapped by minute from midnight (0..1439)
# Format: (start_minute, end_minute, phase_name, emoji, lighting_desc)
TIME_PHASES = [
    (300, 479, "Early Morning", "🌅", "Crisp dawn light, pale morning sky, cool morning air"),
    (480, 719, "Morning", "☀️", "Bright daylight, active morning bustle"),
    (720, 1019, "Afternoon", "☀️", "Warm sun, midday to late afternoon light"),
    (1020, 1199, "Evening", "🌇", "Golden hour dusk, long shadows, twilight glow"),
    (1200, 1439, "Night", "🌙", "Dark night sky, artificial lighting, moonlit atmosphere"),
    (0, 299, "Midnight", "🌌", "Dead of night, dim shadows, late-night stillness"),
]


def is_modern_setting(scen_key: str) -> bool:
    """Checks if scenario has modern/fast transit."""
    if not scen_key:
        return False
    s = str(scen_key).lower()
    return any(m in s for m in [
        "high_school", "school", "cyber", "scifi", "sci_fi", "modern",
        "anomalous", "incursion", "urban_fantasy", "urban_anomalies", "slice_of_life"
    ])


def format_clock(minute: int) -> str:
    """Formats minutes from midnight into 24-hour HH:MM format."""
    safe_min = int(minute or 0) % 1440
    hour = safe_min // 60
    rem_min = safe_min % 60
    return f"{hour:02d}:{rem_min:02d}"


def get_time_of_day_phase(minute: int, season: str = "spring") -> Tuple[str, str, str]:
    """Returns (phase_name, emoji, lighting_description) adjusted for the active season."""
    try:
        safe_min = int(0 if minute is None else minute) % 1440
    except (TypeError, ValueError):
        safe_min = 480
    return get_seasonal_time_phase(safe_min, season=season)


def get_day_of_week(current_day: int) -> str:
    """Returns standard weekday name for current_day (Day 1 = Monday)."""
    day_idx = max(0, int(current_day or 1) - 1) % len(DAYS_OF_WEEK)
    return DAYS_OF_WEEK[day_idx]


def resolve_session_season_key(session: Optional[Dict[str, Any]], current_day: Optional[int] = None) -> str:
    """Resolve the active season key for a session (calendar payload first, then calendar math)."""
    sess = session if isinstance(session, dict) else {}
    cal = sess.get("calendar")
    if isinstance(cal, dict) and str(cal.get("season") or "").strip() and (
        current_day is None or cal.get("total_day") is None or int(cal.get("total_day") or 0) == int(current_day)
    ):
        return str(cal["season"]).strip().lower()
    try:
        cal_state = (
            sess.get("calendar_state")
            if isinstance(sess.get("calendar_state"), dict)
            else sess.get("calendar_state_json")
        )
        day_val = int(current_day if current_day is not None else (sess.get("current_day") or 1))
        eff = resolve_calendar_date(
            day_val,
            season_length=normalize_season_length(sess.get("season_length")),
            calendar_state=cal_state,
        )
        return str(eff.get("season") or "spring")
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return "spring"


def format_time_header(current_day: int, current_minute: int, season: str = "spring") -> str:
    """Formats the time display for the adventure dashboard.
    Example: 📅 Monday | 🕒 08:30 (Morning ☀️)
    """
    day_name = get_day_of_week(current_day)
    clock_str = format_clock(current_minute)
    phase_name, emoji, _ = get_time_of_day_phase(current_minute, season=season or "spring")
    return f"📅 {day_name} | 🕒 {clock_str} ({phase_name} {emoji})"


def is_sleep_time(current_minute: int, scen_key: str | None = None) -> bool:
    """Returns True if it is bedtime (>= 22:00 / 10:00 PM or before morning wake-up: 07:00 AM for High School, 06:00 AM default)."""
    safe_min = int(current_minute or 0) % 1440
    wake_cutoff = 360
    if scen_key:
        try:
            from mechanics.world.presence.world_schedule import is_high_school_setting, get_scenario_wake_minute
            if is_high_school_setting(scen_key):
                wake_cutoff = get_scenario_wake_minute(scen_key)
        except Exception:
            pass
    return safe_min >= 1320 or safe_min < wake_cutoff


def is_sleep_action(action_label: str) -> bool:
    """Checks if an action string represents sleeping / turning in for the night."""
    if not action_label:
        return False
    lbl = str(action_label).lower().strip()
    keywords = (
        "sleep until morning", "sleep through the night", "call it a night",
        "go to sleep", "head to sleep", "sleep in your bed", "sleep in bed",
        "turn in for the night", "rest until morning", "sleep until tomorrow",
        "[rest] sleep", "sleep until 7", "sleep until 07", "sleep until 8",
    )
    for kw in keywords:
        if kw.startswith("["):
            if kw in lbl:
                return True
        elif re.search(rf"\b{re.escape(kw)}\b", lbl):
            return True
    return False


_NAP_HOUR_RE = re.compile(r"\b(\d+)\s*(?:hour|hr)s?\s+nap\b", re.IGNORECASE)
_NAP_MIN_RE = re.compile(r"\b(\d+)\s*(?:minute|min)s?\s+nap\b", re.IGNORECASE)
_NAP_INTENT_RE = re.compile(
    r"(?:^\s*nap\s*$|\b(?:power|short|quick|brief|cat)\s*nap\b|"
    r"\b(?:take|have|catch|grab|lie\s+down(?:\s+for)?)\s+(?:a\s+)?(?:[a-z0-9\-]+\s+)?nap\b|"
    r"\bnap\s+(?:for|on|in|until)\b)",
    re.IGNORECASE,
)


def is_nap_action(action_label: str) -> Tuple[bool, int]:
    """Detects if an action corresponds to taking a nap and returns (is_nap, duration_minutes)."""
    t = str(action_label or "").strip().lower()
    if not t:
        return False, 0
    m_hr = _NAP_HOUR_RE.search(t)
    if m_hr:
        hours = int(m_hr.group(1))
        return True, max(30, min(360, hours * 60))
    m_min = _NAP_MIN_RE.search(t)
    if m_min:
        mins = int(m_min.group(1))
        return True, max(15, min(360, mins))
    if not _NAP_INTENT_RE.search(t):
        return False, 0
    if re.search(r"\b(?:power|short|quick|brief|cat)\s*nap\b", t):
        return True, 60
    return True, 120


def scenario_allows_camp_sleep(scen_key: str = "") -> bool:
    """Returns True if the scenario allows camping/sleeping anywhere (pure wilderness fantasy / post-apocalypse).
    Modern, urban, high school, slice-of-life, cyberpunk, sci-fi, and steampunk settings REQUIRE a bed or sofa/couch.
    """
    s = str(scen_key or "").lower().strip()
    if not s:
        return True
    MODERN_OR_URBAN_TAGS = {
        "anomalous", "incursion", "urban_fantasy", "urban_anomalies", "scp", "control",
        "high_school", "school", "slice_of_life", "modern", "cyberpunk", "cyber",
        "sci_fi", "scifi", "space", "steampunk", "noir"
    }
    if any(k in s for k in MODERN_OR_URBAN_TAGS):
        return False
    try:
        from content.scenario_data import has_tag
        for t in MODERN_OR_URBAN_TAGS:
            if has_tag(s, t):
                return False
    except Exception:
        pass
    return True


BED_KEYWORDS = {
    "bed", "beds", "bedroom", "bedrooms", "bunk", "bunks", "berth", "berths",
    "futon", "futons", "cot", "cots", "mattress", "hammock", "dorm", "dormitory",
    "dormitories", "stateroom", "suite", "tatami", "studio", "bungalow", "penthouse", "loft", "billet", "quarters"
}

COUCH_KEYWORDS = {
    "sofa", "sofas", "couch", "couches", "divan", "settee", "davenport", "daybed"
}

FALSE_BED_SUBSTRINGS = {
    "planter bed", "flower bed", "riverbed", "bed of nails", "tanning bed", "rockbed", "sea bed", "seabed"
}

NON_SLEEPING_SUBLOC_WORDS = {
    "entrance", "doorway", "foyer", "lobby", "corridor",
    "hallway", "walkway", "stairwell", "elevator", "porch", "mailbox",
    "balcony", "bathroom", "shower", "locker", "lockers", "kitchen", "kitchenette", "galley",
    "garage", "courtyard", "street", "alley", "roof", "rooftop", "airlock",
}


def get_location_sleep_context(
    location_name: str,
    props: Optional[List[str]] = None,
    scenario: str = "",
    session_id: Optional[int] = None,
    node_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Evaluates whether the current environment provides a viable sleeping/napping surface."""
    prop_rest_mult = 1.0
    if not scenario and session_id:
        try:
            scenario = str((db.get_session(int(session_id)) or {}).get("scenario") or "")
        except Exception:
            scenario = ""
    try:
        from mechanics.world.anomalies.sites.domain_rules import is_sleep_blocked_in_anomalous_zone
        cur_min_sleep = 720
        if session_id:
            try:
                cur_min_sleep = int(db.get_session_time(int(session_id))[1] or 720)
            except Exception:
                cur_min_sleep = 720
        blocked_sleep, sleep_block_reason = is_sleep_blocked_in_anomalous_zone(
            session_id=int(session_id or 0),
            location_name=location_name,
            node_id=node_id or "",
            current_minute=cur_min_sleep,
            scen_key=scenario or "fantasy",
        )
        if blocked_sleep:
            return {
                "surface": "none",
                "can_sleep": False,
                "recovery_ratio": 0.0,
                "surface_label": "Quarantine Hazard",
                "blocked_by_anomaly": True,
                "reason": sleep_block_reason,
            }
    except Exception:
        pass
    if scenario_allows_camp_sleep(scenario):
        return {
            "surface": "camp",
            "can_sleep": True,
            "recovery_ratio": round(1.0 * prop_rest_mult, 3),
            "surface_label": "Camp",
            "reason": "Wilderness/fantasy environment permits making camp anywhere."
        }

    if props is None and session_id:
        try:
            phys = db.get_session_physical_state(session_id)
            if isinstance(phys, dict):
                props = phys.get("props")
        except Exception:
            props = None

    loc_str = str(location_name or "").lower()
    props_str = " ".join(str(p).lower() for p in (props or []))

    # Split 3-tier breadcrumb to inspect the active leaf sub-location
    loc_segments = [s.strip() for s in re.split(r"➔|->|\|", loc_str) if s.strip()]
    leaf_loc = loc_segments[-1] if loc_segments else loc_str
    leaf_only_words = set(re.findall(r"[a-z]+", leaf_loc))
    leaf_and_props = f"{leaf_loc} {props_str}"
    for fb in FALSE_BED_SUBSTRINGS:
        leaf_and_props = leaf_and_props.replace(fb, " ")
    leaf_words = set(re.findall(r"[a-z]+", leaf_and_props))

    leaf_has_explicit_bed = (
        any(k in leaf_words for k in ("bed", "beds", "bedroom", "bedrooms", "bunk", "bunks", "berth", "berths", "futon", "futons", "cot", "cots", "mattress", "hammock", "stateroom"))
        or any(k in leaf_and_props for k in ("sleeping quarters", "sleeping cabin", "captain's cabin", "bunk bed", "brass bed", "studio loft"))
    )
    leaf_has_explicit_couch = (
        any(k in leaf_words for k in COUCH_KEYWORDS)
        or any(k in leaf_and_props for k in ("lounge couch", "rec couch", "velvet divan", "lounge seating", "living room", "living lounge", "velvet lounge", "operative lounge", "vip booth", "private karaoke room", "clubroom sofa"))
    )

    # Entrance / Foyer / Non-Sleeping Sub-Location Guard:
    # Standing in a foyer, entrance doorway, porch, bathroom, kitchen, or hallway inside a residential/dorm building
    # does NOT grant a sleeping surface unless that specific leaf room or its props explicitly contain a bed/couch.
    if len(loc_segments) >= 2 and (bool(leaf_only_words & NON_SLEEPING_SUBLOC_WORDS) or "keycard desk" in leaf_loc):
        if not leaf_has_explicit_bed and not leaf_has_explicit_couch:
            return {
                "surface": "none",
                "can_sleep": False,
                "recovery_ratio": 0.0,
                "surface_label": "None",
                "reason": "No bed or sofa/couch in this immediate area. Time skip will only pass time with 0% recovery."
            }

    combined_env = f"{loc_str} {props_str}"
    clean_env = combined_env
    for fb in FALSE_BED_SUBSTRINGS:
        clean_env = clean_env.replace(fb, " ")

    prop_rest_mult = 1.0
    if session_id:
        try:
            from mechanics.world.locations.residences import get_player_owned_or_starter_property_for_node
            sess_sleep = db.get_session(int(session_id)) or {}
            resolved_loc_nid = str(node_id or "") or ((db.resolve_node_id_from_location(int(session_id), location_name) or "") if location_name else "")
            nid_sleep = resolved_loc_nid or str(sess_sleep.get("current_node_id") or "")
            if nid_sleep:
                owned_sleep = get_player_owned_or_starter_property_for_node(int(session_id), nid_sleep, session=sess_sleep)
                if owned_sleep and owned_sleep.get("catalog_entry"):
                    prop_rest_mult = max(1.0, float(owned_sleep["catalog_entry"].get("rest_multiplier") or 1.0))
        except Exception:
            prop_rest_mult = 1.0

    sanctuary_bed_unlocked = False
    spirit_lodging_res: dict[str, Any] | None = None
    if session_id:
        try:
            from mechanics.world.locations.spirit_realm.folklore_veil import get_folklore_sanctuary_rest_multiplier
            sess_sanc = db.get_session(int(session_id)) or {}
            res_sanc_nid = str(node_id or "") or ((db.resolve_node_id_from_location(int(session_id), location_name) or "") if location_name else "")
            sanc_nid = res_sanc_nid or str(sess_sanc.get("current_node_id") or "")
            if sanc_nid in ("sub_kitsune_sovereign_pavilion", "sub_bunian_royal_istana"):
                sanc_mult = get_folklore_sanctuary_rest_multiplier(
                    int(session_id),
                    sanc_nid,
                    active_companions=(sess_sanc.get("temporary_companions") or []) + (sess_sanc.get("party_npcs") or []),
                )
                if sanc_mult > 1.0:
                    prop_rest_mult = max(prop_rest_mult, float(sanc_mult))
                    sanctuary_bed_unlocked = True
            elif sanc_nid == "sub_crossroads_inn_chambers":
                spirit_lodging_res = {
                    "surface": "bed",
                    "can_sleep": True,
                    "recovery_ratio": round(1.0 * prop_rest_mult, 3),
                    "surface_label": "Spirit Inn Chambers",
                    "reason": "Clean tatami & cotton bedding at the Two-Moons River Tea-Pavilion Inn Chambers (100% rest recovery).",
                }
            elif sanc_nid in ("sub_kitsune_autumn_rotenburo", "sub_kitsune_bamboo_bath", "sub_bunian_waterfall_grotto"):
                spirit_lodging_res = {
                    "surface": "couch",
                    "can_sleep": True,
                    "recovery_ratio": round(max(1.15, prop_rest_mult), 3),
                    "surface_label": "Spirit Spring / Onsen Respite",
                    "reason": "Warm mineral waters and drifting incense restore vitality deeply (115% restorative spirit soak).",
                }
        except Exception:
            pass
    if sanctuary_bed_unlocked:
        return {
            "surface": "bed",
            "can_sleep": True,
            "recovery_ratio": round(1.0 * prop_rest_mult, 3),
            "surface_label": "Sacred Sanctuary Pavilion",
            "reason": "Welcomed inside the Sovereign/Royal Folklore Pavilion (150% sacred rest recovery).",
        }
    if spirit_lodging_res is not None:
        return spirit_lodging_res

    # If the active leaf sub-location explicitly provides a couch and lacks a dedicated bed,
    # prioritize the local room's couch over facility-wide building nouns (e.g. "studio", "dorm")
    if leaf_has_explicit_couch and not leaf_has_explicit_bed:
        return {
            "surface": "couch",
            "can_sleep": True,
            "recovery_ratio": round(0.5 * prop_rest_mult, 3),
            "surface_label": "Sofa / Couch",
            "reason": "Sofa / couch available (50% recovery)."
        }

    # 1. Check for dedicated bed surfaces (100% recovery)
    words = set(re.findall(r"[a-z]+", clean_env))
    if (
        leaf_has_explicit_bed
        or any(k in words for k in BED_KEYWORDS)
        or any(k in clean_env for k in ("sleeping quarters", "rest quarters", "crew quarters", "personal quarters", "living quarters", "sleeping cabin", "captain's cabin", "bunk bed", "brass bed", "studio loft"))
    ):
        return {
            "surface": "bed",
            "can_sleep": True,
            "recovery_ratio": round(1.0 * prop_rest_mult, 3),
            "surface_label": "Bed",
            "reason": "Dedicated bed / sleeping quarters available (100% recovery)."
        }

    # 2. Check for sofa / couch surfaces (50% recovery)
    if (
        leaf_has_explicit_couch
        or any(k in words for k in COUCH_KEYWORDS)
        or any(k in clean_env for k in ("lounge couch", "rec couch", "velvet divan", "lounge seating", "living room", "living lounge", "velvet lounge", "operative lounge", "vip booth", "private karaoke room", "clubroom sofa"))
    ):
        return {
            "surface": "couch",
            "can_sleep": True,
            "recovery_ratio": round(0.5 * prop_rest_mult, 3),
            "surface_label": "Sofa / Couch",
            "reason": "Sofa / couch available (50% recovery)."
        }

    return {
        "surface": "none",
        "can_sleep": False,
        "recovery_ratio": 0.0,
        "surface_label": "None",
        "reason": "No bed or sofa/couch in vicinity. Time skip will only pass time with 0% recovery."
    }


def calculate_action_time_cost(
    action: dict | str,
    scen_key: str = "fantasy",
    old_loc: str = "",
    new_loc: str = "",
    is_dialogue: bool = False,
    is_combat: bool = False,
    session_id: int = 0,
    *,
    session: Optional[Mapping[str, Any]] = None,
    travel_weather_ctx: Optional[Mapping[str, Any]] = None,
    origin_node_id: str = "",
    dest_node_id: str = "",
) -> int:
    raw_lbl = action.get("label") if isinstance(action, dict) else action
    lbl = str(raw_lbl or "").lower().strip()
    
    # 1. Free / Ambient Actions (Observation, Redressing, Dropping burden)
    if isinstance(action, dict) and str(action.get("stat", "")).upper() == "FREE":
        return 0

    # 1.5 Sleep Action handled separately by apply_sleep_rest
    if is_sleep_action(lbl):
        return 0

    # 1.75 Explicit Rendezvous / Clock Wait Action ("Wait for X until 4:00 PM")
    if "wait" in lbl and "until" in lbl:
        import re as _re
        m_wait = _re.search(r"until\s+(\d{1,2}):(\d{2})\s*(am|pm)?", lbl, _re.IGNORECASE)
        if m_wait:
            wh = int(m_wait.group(1))
            wm = int(m_wait.group(2))
            ampm = (m_wait.group(3) or "").lower()
            if ampm == "pm" and wh < 12:
                wh += 12
            elif ampm == "am" and wh == 12:
                wh = 0
            target_min = (wh % 24) * 60 + (wm % 60)
            if session_id:
                try:
                    _, curr_min, _ = db.get_session_time(session_id)
                    delta = (target_min - int(curr_min)) % 1440
                    return delta if delta > 0 else 5
                except Exception:
                    pass
            return 30

    # 2. Combat Encounter turn
    if is_combat or any(kw in lbl for kw in ["attack", "strike", "cast ", "shoot", "defend", "brace", "dodge"]):
        return 5

    def _apply_pact_transit_compression(base_mins: int) -> int:
        if base_mins <= 0 or not session_id:
            return base_mins
        try:
            from mechanics.magic.pacts import compute_pact_travel_time_multiplier, is_entity_contracts_scenario
            if not is_entity_contracts_scenario(scen_key):
                return base_mins
            act_uid = int(action.get("user_id") or (action.get("char") or {}).get("user_id") or 0) if isinstance(action, dict) else 0
            if not act_uid:
                sess_tr = db.get_session(int(session_id)) or {}
                act_uid = int(sess_tr.get("host_user_id") or 0)
                cur_day_tr = int(sess_tr.get("current_day") or 1)
            else:
                cur_day_tr, _, _ = db.get_session_time(int(session_id))
            if not act_uid:
                return base_mins
            pacts_tr = db.get_player_active_pacts(int(session_id), act_uid)
            if not pacts_tr:
                return base_mins
            t_mult, zero_ckey = compute_pact_travel_time_multiplier(
                pacts_tr,
                current_day=int(cur_day_tr or 1),
                scenario_or_key=scen_key,
            )
            if zero_ckey:
                db.mark_pact_zero_minute_step_used(int(session_id), zero_ckey, int(cur_day_tr or 1))
                return 0
            if 0.0 < t_mult < 1.0:
                return max(1, int(round(base_mins * t_mult)))
        except Exception:
            pass
        return base_mins

    # 3. Location Travel & Movement
    try:
        if old_loc and new_loc and old_loc != new_loc:
            from mechanics.world.venues.mobility import calculate_route_travel_time
            base_travel = calculate_route_travel_time(old_loc, new_loc, scen_key=scen_key, session_id=session_id)
            weather_delay = 0
            if base_travel > 0 and (session_id or session is not None or travel_weather_ctx is not None):
                try:
                    from mechanics.system.seasonal_context import (
                        evaluate_travel_weather_delay_from_context,
                        resolve_session_outdoor_travel_weather_delay,
                    )

                    act_uid_w = (
                        int(action.get("user_id") or (action.get("char") or {}).get("user_id") or 0)
                        if isinstance(action, dict)
                        else 0
                    )
                    if travel_weather_ctx is not None:
                        w_res = evaluate_travel_weather_delay_from_context(
                            travel_weather_ctx,
                            old_loc=old_loc,
                            new_loc=new_loc,
                            origin_node_id=origin_node_id,
                            dest_node_id=dest_node_id,
                        )
                    else:
                        w_res = resolve_session_outdoor_travel_weather_delay(
                            int(session_id or 0),
                            session,
                            old_loc=old_loc,
                            new_loc=new_loc,
                            origin_node_id=origin_node_id,
                            dest_node_id=dest_node_id,
                            user_id=act_uid_w or None,
                        )
                    weather_delay = int(w_res.get("delay_minutes") or 0)
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    weather_delay = 0
            return _apply_pact_transit_compression(base_travel + weather_delay)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass

    # Check by action keywords if explicit travel was requested in action label
    travel_verbs = ["travel to", "travel toward", "head to", "head toward", "walk to", "journey to", "depart toward", "go to", "move to", "commute to"]
    if any(tv in lbl for tv in travel_verbs):
        is_modern = is_modern_setting(scen_key)
        if any(kw in lbl for kw in ["district", "downtown", "suburb", "city", "zone", "station", "valley", "mountains", "forest"]):
            base_fb = 25 if is_modern else 120
            fb_delay = 0
            if session_id or session is not None or travel_weather_ctx is not None:
                try:
                    from mechanics.system.seasonal_context import (
                        evaluate_travel_weather_delay_from_context,
                        resolve_session_outdoor_travel_weather_delay,
                    )

                    act_uid_fb = (
                        int(action.get("user_id") or (action.get("char") or {}).get("user_id") or 0)
                        if isinstance(action, dict)
                        else 0
                    )
                    if travel_weather_ctx is not None:
                        w_fb = evaluate_travel_weather_delay_from_context(
                            travel_weather_ctx,
                            is_inter_zone=True,
                            is_same_building=False,
                            is_origin_enclosed=False,
                            is_dest_enclosed=False,
                            origin_is_transit_hub=False,
                            dest_is_transit_hub=False,
                        )
                    else:
                        w_fb = resolve_session_outdoor_travel_weather_delay(
                            int(session_id or 0),
                            session,
                            user_id=act_uid_fb or None,
                            is_inter_zone=True,
                            is_same_building=False,
                            is_origin_enclosed=False,
                            is_dest_enclosed=False,
                            origin_is_transit_hub=False,
                            dest_is_transit_hub=False,
                        )
                    fb_delay = int(w_fb.get("delay_minutes") or 0)
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    fb_delay = 0
            return _apply_pact_transit_compression(base_fb + fb_delay)
        return _apply_pact_transit_compression(5 if is_modern else 15)

    # 4. Dialogue / Social Turn
    if is_dialogue or any(kw in lbl for kw in ["talk", "speak", "discuss", "chat", "ask", "inquire", "whisper", "comfort", "tease", "flirt", "confess"]):
        return 2

    # 5. Investigation / Search / Examination / Anomalous Site Puzzle or Harvest
    if isinstance(action, dict) and str(action.get("intent") or "").strip().lower() == "anomalous_site_action" and not is_combat:
        return 10
    if any(kw in lbl for kw in ["search", "investigate", "inspect", "examine", "study", "read", "scavenge", "loot", "look around", "survey"]):
        return 10

    # 6. Default Exploration Action
    return 5


def run_boundary_autonomy_and_epistemic_tick(
    session_id: int,
    old_day: int,
    old_minute: int,
    new_day: int,
    new_minute: int,
    *,
    party_uids: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """
    Executes Part A off-screen NPC autonomy (`D8–D11`) and Part B epistemic gossip/decay/alibi
    ticks (`B4, B5, B8, B11, B16`) once per crossed time-block or day boundary inside a single `UnitOfWork`.
    """
    from mechanics.world.presence.schedule_blocks import get_time_block_key

    o_day = max(1, int(old_day or 1))
    n_day = max(1, int(new_day or o_day))
    o_min = int(old_minute or 0) % 1440
    n_min = int(new_minute or 0) % 1440
    old_block = get_time_block_key(o_min)
    new_block = get_time_block_key(n_min)
    if n_day == o_day and old_block == new_block:
        return {"boundary_crossed": False}

    from mechanics.phone.branding import get_phone_branding, scenario_has_smartphone
    from mechanics.social.relationships import relationship_graph as rg
    from mechanics.world.presence.npc_autonomy import compute_boundary_autonomy_deltas

    sid = int(session_id or 0)
    if not sid:
        return {"boundary_crossed": False}

    session = db.get_session(sid) or {}
    scen_key = str(session.get("scenario") or "fantasy").strip().lower()
    turn_no = int(db.get_effective_session_turn(sid, sess=session) or 0)
    eff_lang = str(session.get("ui_language") or session.get("language") or "en").strip().lower()[:2] or "en"
    world_nodes = db.get_session_world_nodes(sid) or []
    nodes_by_id = {
        str(n["node_id"]): n
        for n in world_nodes
        if isinstance(n, Mapping) and n.get("node_id")
    }
    roster_rows = db.get_world_roster(sid, include_legacy_rosters=False) or []
    contacts = db.get_contacts(sid) or []
    active_events = db.get_world_events(sid, include_hidden=True, statuses=("active", "escalating")) or []

    all_ties: List[Dict[str, Any]] = []
    with db.get_conn() as read_conn:
        tie_rows = read_conn.execute(
            "SELECT * FROM social_ties WHERE session_id = ? AND status = 'active'",
            (sid,),
        ).fetchall()
        all_ties = [dict(r) for r in tie_rows]

    def _key_of(row: Dict[str, Any]) -> str:
        return str(row.get("person_key") or row.get("npc_id") or row.get("name") or "").strip().lower().replace(" ", "_")

    party_key_set: set[str] = set()
    for row in roster_rows:
        rk = _key_of(row)
        if not rk:
            continue
        if row.get("is_companion"):
            party_key_set.add(rk)
    for c_row in contacts:
        ck = _key_of(c_row)
        if not ck:
            continue
        if c_row.get("in_party") or c_row.get("is_companion"):
            party_key_set.add(ck)

    deltas = compute_boundary_autonomy_deltas(
        sid,
        old_day=o_day,
        old_min=o_min,
        new_day=n_day,
        new_min=n_min,
        scen_key=scen_key,
        roster_rows=roster_rows,
        contacts=contacts,
        all_ties=all_ties,
        party_keys=frozenset(party_key_set),
        active_events=active_events,
        turn_number=turn_no,
        session=session,
        nodes_by_id=nodes_by_id,
        lang=eff_lang,
    )

    epistemic_res: Dict[str, Any] = {}
    with db.UnitOfWork() as conn:
        for top in deltas.get("tie_ops") or []:
            t_op = top.get("op")
            if t_op == "nudge":
                rg.record_tie_nudge(
                    sid,
                    str(top.get("person_a") or ""),
                    str(top.get("person_b") or ""),
                    str(top.get("axis") or ""),
                    float(top.get("delta") or 0.0),
                    turn=int(top.get("turn") or turn_no),
                    conn=conn,
                )
            elif t_op == "evolve_tie":
                ttype = str(top.get("tie_type") or "friend")
                rg.form_tie(
                    sid,
                    str(top.get("person_a") or ""),
                    str(top.get("person_b") or ""),
                    ttype,
                    closeness=int(top.get("closeness") or 50),
                    visibility=top.get("visibility"),
                    turn=int(top.get("turn") or turn_no),
                    origin="autonomy_evolution",
                    supersede=ttype in ("dating", "best_friend"),
                    materialize=False,
                    conn=conn,
                )
            elif t_op == "breakup":
                rg.end_all_romantic_ties(
                    sid,
                    str(top.get("person_a") or ""),
                    str(top.get("person_b") or ""),
                    turn=int(top.get("turn") or turn_no),
                    reason=str(top.get("reason") or "breakup"),
                    materialize=False,
                    conn=conn,
                )
        r_muts = deltas.get("roster_mutations") or []
        if r_muts:
            db.apply_world_roster_autonomy_mutations(sid, r_muts, turn_number=turn_no, conn=conn)

    raw_gossip = deltas.get("gossip_posts") or []
    if raw_gossip and scenario_has_smartphone(scen_key):
        try:
            branding = get_phone_branding(scen_key, session=session, language=eff_lang)
            default_feed = str(branding.get("feed_app_name") or "PeerPulse").strip() or "PeerPulse"
            default_handle = f"@{re.sub(r'[^a-z0-9]+', '', default_feed.lower()) or 'peerpulse'}"
            formatted_posts = [
                {
                    "author_name": str(gp.get("author_name") or default_feed),
                    "author_handle": str(gp.get("author_handle") or default_handle),
                    "content": str(gp.get("summary") or gp.get("content") or "").strip(),
                    "tag": str(gp.get("tag") or "#Gossip"),
                    "clue_hook": str(gp.get("clue_hook") or ""),
                    "time_ago": str(gp.get("time_ago") or "Just now"),
                }
                for gp in raw_gossip
                if isinstance(gp, dict) and (gp.get("summary") or gp.get("content"))
            ]
            if formatted_posts:
                db.save_gossip_feed(sid, formatted_posts)
        except Exception as _gp_err:
            log.debug("Autonomy gossip feed write skipped for session %s: %s", sid, _gp_err)

    for ping in deltas.get("dm_pings") or []:
        try:
            from mechanics.phone.messaging import enqueue_autonomy_hangout_ping
            enqueue_autonomy_hangout_ping(sid, ping)
        except Exception as _ping_err:
            log.debug("Autonomy DM ping skipped for session %s: %s", sid, _ping_err)

    return {
        "boundary_crossed": True,
        "old_block": old_block,
        "new_block": new_block,
        "tie_ops_applied": len(deltas.get("tie_ops") or []),
        "roster_mutations_applied": len(deltas.get("roster_mutations") or []),
        "dm_pings_queued": len(deltas.get("dm_pings") or []),
        "epistemic": epistemic_res,
    }


def _apply_outdoor_travel_fatigue(session_id: int, party_uids: List[int]) -> List[str]:
    """Escalate party fatigue by 1 mild tier on Harsh extreme outdoor travel (strictly 0 HP drain)."""
    notices: List[str] = []
    for uid in party_uids:
        try:
            char = db.get_character(uid, session_id=session_id)
            if not char:
                continue
            raw_status = char.get("status_effects") or "[]"
            if isinstance(raw_status, str):
                try:
                    status_list = json.loads(raw_status)
                except Exception:
                    status_list = [raw_status]
            elif isinstance(raw_status, list):
                status_list = list(raw_status)
            else:
                status_list = []

            cleaned = [
                (s.get("name", "") if isinstance(s, dict) else str(s)).strip()
                for s in status_list
                if (s.get("name", "") if isinstance(s, dict) else str(s)).strip()
            ]
            low_set = {s.lower() for s in cleaned}
            if "delirious" in low_set:
                continue
            if "exhausted" in low_set:
                new_list = [s for s in cleaned if s.lower() != "exhausted"] + ["Delirious"]
                new_tag = "Delirious"
            elif "fatigued" in low_set or "sleep deprived" in low_set:
                new_list = [s for s in cleaned if s.lower() not in ("fatigued", "sleep deprived")] + ["Exhausted"]
                new_tag = "Exhausted"
            else:
                new_list = cleaned + ["Fatigued"]
                new_tag = "Fatigued"
            db.set_status_effects(uid, new_list, session_id=session_id, character_id=char.get("id"))
            notices.append(f"{char.get('name', 'Traveler')} grew **{new_tag}** from harsh weather travel")
        except Exception as e:
            log.warning("Failed applying harsh outdoor travel fatigue for user %s: %s", uid, e)
    return notices


def advance_time(
    session_id: int,
    delta_minutes: int,
    party_uids: Optional[List[int]] = None,
    *,
    is_outdoor_travel: bool = False,
    travel_fatigue_delta: Optional[int] = None,
    session_meta: Optional[Dict[str, Any]] = None,
    current_realm_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Advances session time by delta_minutes.
    Handles minute overflow, day incrementation, and character days_adventured tracking.
    Returns summary dict of state changes.
    """
    if delta_minutes <= 0:
        sess = db.get_session(session_id) or {}
        return {
            "session_id": session_id,
            "old_day": sess.get("current_day", 1),
            "new_day": sess.get("current_day", 1),
            "old_minute": sess.get("current_minute", 480),
            "new_minute": sess.get("current_minute", 480),
            "days_elapsed": 0,
            "minutes_elapsed": 0,
            "day_rolled_over": False,
            "consecutive_days_awake": sess.get("consecutive_days_awake", 0),
            "fatigue_applied": []
        }

    curr_day, curr_min, consecutive_awake = db.get_session_time(session_id)
    total_minutes = curr_min + delta_minutes
    
    days_elapsed = total_minutes // 1440
    new_minute = total_minutes % 1440
    new_day = curr_day + days_elapsed
    day_rolled = days_elapsed > 0

    if day_rolled:
        # Persist new day/clock before day-rollover helpers that may read DB session day directly
        db.update_session_time(
            session_id=session_id,
            current_day=new_day,
            current_minute=new_minute,
            consecutive_days_awake=consecutive_awake + days_elapsed
        )

    # Check rendezvous appointment reminders, proactive storm relocations & stand-up expirations
    weather_rainchecks: List[Dict[str, Any]] = []
    flaked_commitments: List[Dict[str, Any]] = []
    storm_relocations: List[Dict[str, Any]] = []
    try:
        from mechanics.system.commitments_engine import audit_and_expire_commitments
        _audited_adv = audit_and_expire_commitments(
            session_id,
            new_day,
            new_minute,
            session_meta=session_meta,
            proactive_events_out=storm_relocations,
        )
        weather_rainchecks = [e for e in (_audited_adv or []) if isinstance(e, dict) and e.get("weather_raincheck")]
        flaked_commitments = [e for e in (_audited_adv or []) if isinstance(e, dict) and not e.get("weather_raincheck")]
    except Exception as e:
        log.warning("Failed processing commitments audit/expiration for session %s: %s", session_id, e)

    # If day rolled over, clear temporary companions (return home)
    if day_rolled:
        try:
            db.clear_temporary_companions(session_id)
        except Exception:
            pass

        # Phase 4 Daily Board, Festival & Seasonal Apex Bounty Replenishment:
        try:
            from mechanics.narrative.quests.bounty import (
                replenish_daily_bounties_deterministic,
                sync_festival_bounties_for_session,
                sync_seasonal_apex_contract_for_session,
            )
            sync_festival_bounties_for_session(session_id, current_day=new_day)
            sync_seasonal_apex_contract_for_session(session_id, current_day=new_day)
            existing_quests = db.get_session_quests(session_id)
            if existing_quests:
                replenish_daily_bounties_deterministic(session_id, sync_festivals=False)
        except Exception as e:
            log.warning("Failed daily bounty replenishment for session %s: %s", session_id, e)

        # Anomalous Incursions Daily Rollover (Salary, Mandatory Bounty Audit & Dispatch, 2-3 Daily Incursions)
        try:
            from mechanics.world.events.anomalous import process_anomalous_daily_rollover
            process_anomalous_daily_rollover(session_id, new_day, party_uids=party_uids)
        except Exception as e:
            log.warning("Failed anomalous daily rollover for session %s: %s", session_id, e)

    # If day rolled over, increment days_adventured for all party members
    if day_rolled and party_uids:
        for uid in party_uids:
            try:
                db.increment_days_adventured(uid, delta=days_elapsed, session_id=session_id)
            except Exception as e:
                log.warning("Failed to increment days_adventured for user %s: %s", uid, e)

    # Check for fatigue escalation if crossing dawn (05:00 AM / minute 300) without sleeping
    fatigue_notices = []
    if (curr_min < 300 and new_minute >= 300) or days_elapsed > 0:
        fatigue_notices = check_and_apply_fatigue(session_id, party_uids or [])

    eff_travel_fatigue = 0
    if is_outdoor_travel and delta_minutes >= 45 and party_uids:
        if travel_fatigue_delta is not None:
            eff_travel_fatigue = max(0, int(travel_fatigue_delta))
            if eff_travel_fatigue > 0:
                fatigue_notices.extend(_apply_outdoor_travel_fatigue(session_id, party_uids))
        else:
            from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

            fatigued_uids: List[int] = []
            for uid in party_uids:
                try:
                    sc_ctx = resolve_session_seasonal_mechanics_context(
                        session_id,
                        user_id=uid,
                        is_indoor=False,
                    )
                    uid_delta = max(0, int((sc_ctx.get("player_comfort") or {}).get("travel_fatigue_delta") or 0))
                    if uid_delta > 0:
                        eff_travel_fatigue = max(eff_travel_fatigue, uid_delta)
                        fatigued_uids.append(uid)
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    continue
            if fatigued_uids:
                fatigue_notices.extend(_apply_outdoor_travel_fatigue(session_id, fatigued_uids))

    threat_clock_tick = None
    try:
        from mechanics.narrative.quests.threat_clock import tick_threat_clock
        threat_clock_tick = tick_threat_clock(
            session_id,
            new_day,
            new_minute,
            turn_number=db.get_effective_session_turn(session_id),
        )
    except Exception as e:
        log.warning("Failed ticking Threat Clock for session %s: %s", session_id, e)

    _deferred_pity: dict[str, Any] = {}
    try:
        import inspect
        from mechanics.world.events.engine import advance_world_pulse
        _awp_sig = inspect.signature(advance_world_pulse)
        _awp_has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in _awp_sig.parameters.values())
        _awp_kw: Dict[str, Any] = {
            "session_id": session_id,
            "delta_minutes": delta_minutes,
            "current_day": new_day,
            "current_minute": new_minute,
            "is_sleep_skip": False,
        }
        if _awp_has_var_kw or "defer_pity_write" in _awp_sig.parameters:
            _awp_kw["defer_pity_write"] = _deferred_pity
        if session_meta is not None and (_awp_has_var_kw or "session_meta" in _awp_sig.parameters):
            _awp_kw["session_meta"] = session_meta
        if current_realm_id is not None and (_awp_has_var_kw or "current_realm_id" in _awp_sig.parameters):
            _awp_kw["current_realm_id"] = current_realm_id
        advance_world_pulse(**_awp_kw)
    except Exception as e:
        log.warning("Failed advancing world pulse for session %s: %s", session_id, e)

    if not day_rolled:
        db.update_session_time(
            session_id=session_id,
            current_day=new_day,
            current_minute=new_minute,
            consecutive_days_awake=consecutive_awake + days_elapsed,
            event_pity_counter=_deferred_pity.get("event_pity_counter"),
            rumor_pity_counter=_deferred_pity.get("rumor_pity_counter"),
            minor_event_pity_counter=_deferred_pity.get("minor_event_pity_counter"),
        )
    elif _deferred_pity:
        db.update_session_world_pity_state(
            session_id,
            event_pity_counter=_deferred_pity["event_pity_counter"],
            rumor_pity_counter=_deferred_pity["rumor_pity_counter"],
            minor_event_pity_counter=_deferred_pity["minor_event_pity_counter"],
        )

    boundary_tick = {}
    try:
        boundary_tick = run_boundary_autonomy_and_epistemic_tick(
            session_id,
            curr_day,
            curr_min,
            new_day,
            new_minute,
            party_uids=party_uids,
        )
    except Exception as e:
        log.warning("Failed running boundary autonomy/epistemic tick for session %s: %s", session_id, e)

    new_abs_minute = ((max(1, int(new_day)) - 1) * 1440) + (int(new_minute) % 1440)
    if party_uids:
        from mechanics.combat.status_effects import expire_timed_status_effects

        for uid in party_uids:
            try:
                char = db.get_character(uid, session_id=session_id, include_overrides=False)
                if not char:
                    continue
                raw_status = char.get("status_effects") or "[]"
                if isinstance(raw_status, str):
                    try:
                        parsed_status = json.loads(raw_status)
                        status_list = parsed_status if isinstance(parsed_status, list) else [raw_status]
                    except Exception:
                        status_list = [raw_status]
                elif isinstance(raw_status, list):
                    status_list = list(raw_status)
                else:
                    status_list = []
                if not status_list:
                    continue
                expired_list = expire_timed_status_effects(status_list, new_abs_minute)
                if len(expired_list) != len(status_list) or expired_list != status_list:
                    db.set_status_effects(uid, expired_list, session_id=session_id, character_id=char.get("id"))
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as e:
                log.warning("Failed expiring timed statuses for user %s: %s", uid, e)

    return {
        "session_id": session_id,
        "old_day": curr_day,
        "new_day": new_day,
        "old_minute": curr_min,
        "new_minute": new_minute,
        "days_elapsed": days_elapsed,
        "minutes_elapsed": delta_minutes,
        "day_rolled_over": day_rolled,
        "consecutive_days_awake": consecutive_awake + days_elapsed,
        "fatigue_applied": fatigue_notices,
        "travel_fatigue_applied": eff_travel_fatigue > 0,
        "travel_fatigue_delta": eff_travel_fatigue,
        "weather_rainchecks": weather_rainchecks,
        "flaked_commitments": flaked_commitments,
        "storm_relocations": storm_relocations,
        "threat_clock_tick": threat_clock_tick,
        "boundary_tick": boundary_tick,
    }


def apply_sleep_rest(
    session_id: int,
    party_uids: List[int],
    wake_minute: Optional[int] = None,
    scen_key: str = "",
    recovery_ratio: float = 1.0,
    surface_label: str = "Bed",
    freeze_clock: bool = False,
    override_clock_minutes: Optional[int] = None,
    cozy_recovery_bonus: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Executes a full night's sleep.
    - Advances clock to wake_minute (07:00 AM / 420 mins for High School, 07:30 AM / 450 mins for others),
      unless freeze_clock=True (stasis) or override_clock_minutes is provided (scaled realm time).
    - Skips external world day-rollover side effects when freeze_clock=True or clock does not cross a day.
    - Restores character HP/MP according to recovery_ratio (100% for Bed/Camp, 50% for Sofa/Couch).
    - Clears all fatigue, knockout/triage recovery, and intimate refractory/arousal status effects.
    - Restores canonical morning outfits and resets refractory state while preserving pockets_emptied.
    - Re-syncs room NPCs to morning schedule (when a normal/overnight sleep rolls the world).
    - Resets consecutive_days_awake to 0.
    """
    curr_day, curr_min, _ = db.get_session_time(session_id)
    session = db.get_session(session_id)
    eff_scen = scen_key or (session.get("scenario", "fantasy") if isinstance(session, dict) else "fantasy")
    if wake_minute is None:
        from mechanics.world.presence.world_schedule import get_scenario_wake_minute
        wake_minute = get_scenario_wake_minute(eff_scen)

    if freeze_clock:
        new_day = int(curr_day)
        new_minute = int(curr_min)
    elif override_clock_minutes is not None:
        ov_m = max(0, int(override_clock_minutes))
        new_day = int(curr_day) + ((int(curr_min) + ov_m) // 1440)
        new_minute = (int(curr_min) + ov_m) % 1440
    else:
        # If sleeping before midnight (e.g. 22:00) or past morning wake-up (e.g. 08:00 AM),
        # sleep until next morning -> Day + 1.
        # If sleeping in early morning hours before wake-up (e.g. 02:00 AM), wake at morning same day.
        new_day = curr_day + 1 if curr_min >= int(wake_minute) else curr_day
        new_minute = int(wake_minute)

    clock_advanced = (not freeze_clock) and (new_day != curr_day or new_minute != curr_min)
    day_rolled_over = (not freeze_clock) and (new_day > curr_day)
    is_normal_overnight = (not freeze_clock) and (override_clock_minutes is None)

    db.update_session_time(
        session_id=session_id,
        current_day=new_day,
        current_minute=new_minute,
        consecutive_days_awake=0
    )

    weather_rainchecks: List[Dict[str, Any]] = []
    flaked_commitments: List[Dict[str, Any]] = []
    storm_relocations: List[Dict[str, Any]] = []
    if clock_advanced:
        try:
            from mechanics.system.commitments_engine import audit_and_expire_commitments
            _audited_sl = audit_and_expire_commitments(
                session_id,
                new_day,
                new_minute,
                session_meta=session,
                proactive_events_out=storm_relocations,
            )
            weather_rainchecks = [e for e in (_audited_sl or []) if isinstance(e, dict) and e.get("weather_raincheck")]
            flaked_commitments = [e for e in (_audited_sl or []) if isinstance(e, dict) and not e.get("weather_raincheck")]
        except Exception as e:
            log.warning("Failed processing commitments audit/expiration on sleep for session %s: %s", session_id, e)

    if not freeze_clock:
        try:
            db.clear_temporary_companions(session_id)
        except Exception:
            pass

    if day_rolled_over:
        try:
            from mechanics.world.events.anomalous import process_anomalous_daily_rollover
            process_anomalous_daily_rollover(session_id, new_day, party_uids=party_uids)
        except Exception as e:
            log.warning("Failed anomalous daily rollover on sleep for session %s: %s", session_id, e)
        try:
            from mechanics.narrative.quests.bounty import (
                replenish_daily_bounties_deterministic,
                sync_festival_bounties_for_session,
                sync_seasonal_apex_contract_for_session,
            )
            sync_festival_bounties_for_session(session_id, current_day=new_day)
            sync_seasonal_apex_contract_for_session(session_id, current_day=new_day)
            replenish_daily_bounties_deterministic(session_id, sync_festivals=False)
        except Exception as e:
            log.warning("Failed daily bounty replenishment on sleep for session %s: %s", session_id, e)

    if clock_advanced:
        try:
            from mechanics.world.events.engine import advance_world_pulse
            raw_sleep_delta = ((new_day - curr_day) * 1440) + (new_minute - curr_min)
            sleep_delta = max(1, raw_sleep_delta) if override_clock_minutes is not None else max(480, raw_sleep_delta)
            advance_world_pulse(
                session_id=session_id,
                delta_minutes=sleep_delta,
                current_day=new_day,
                current_minute=new_minute,
                is_sleep_skip=True,
            )
        except Exception as e:
            log.warning("Failed advancing world pulse on sleep for session %s: %s", session_id, e)

    sleep_clock_tick = None
    if clock_advanced:
        try:
            from mechanics.narrative.quests.threat_clock import tick_threat_clock
            sleep_clock_tick = tick_threat_clock(
                session_id,
                new_day,
                new_minute,
                turn_number=db.get_effective_session_turn(session_id),
            )
        except Exception as e:
            log.warning("Failed ticking Threat Clock on sleep for session %s: %s", session_id, e)

    # Restock all merchant catalogues upon sleeping / morning wake-up (when world advances a day/normal night)
    if day_rolled_over or is_normal_overnight:
        try:
            db.invalidate_session_shop_stocks(session_id, clear_buyback=True, reset_haggle=True)
            merchant = (
                session.get("merchant")
                if isinstance(session, dict) and isinstance(session.get("merchant"), dict)
                else None
            )
            if merchant is None:
                fresh_sess = db.get_session(session_id)
                if isinstance(fresh_sess, dict) and isinstance(fresh_sess.get("merchant"), dict):
                    merchant = dict(fresh_sess["merchant"])
                else:
                    with db.get_conn() as _m_conn:
                        _m_row = _m_conn.execute(
                            "SELECT merchant_json FROM sessions WHERE id = ?",
                            (session_id,),
                        ).fetchone()
                    if _m_row is not None:
                        _raw_mj = _m_row["merchant_json"]
                        if isinstance(_raw_mj, str) and _raw_mj.strip():
                            try:
                                _parsed_mj = json.loads(_raw_mj)
                                merchant = dict(_parsed_mj) if isinstance(_parsed_mj, dict) else {}
                            except Exception:
                                merchant = {}
                        else:
                            merchant = {}
            if isinstance(merchant, dict):
                merchant["catalogues"] = {}
                merchant["stock"] = []
                merchant["shop_refresh_nonce"] = int(merchant.get("shop_refresh_nonce") or 0) + 1
                if isinstance(session, dict):
                    session["merchant"] = merchant
                db.save_merchant_state(session_id, merchant)
        except Exception as e:
            log.error("Failed to clear merchant catalogues on sleep for session %s: %s", session_id, e)

    fatigue_effects_cleared = []
    banquet_bonus = {"active": False, "rest_multiplier": 1.0, "buff_name": ""}
    try:
        from mechanics.world.events.spirit_realm_events import get_bunian_banquet_rest_bonus
        banquet_bonus = get_bunian_banquet_rest_bonus(session_id, str((session or {}).get("current_node_id") or ""))
    except Exception:
        pass
    eff_recovery_ratio = max(float(recovery_ratio), float(banquet_bonus.get("rest_multiplier") or 1.0)) if banquet_bonus.get("active") else float(recovery_ratio)
    eff_cozy_bonus = 0.0
    if cozy_recovery_bonus is not None:
        eff_cozy_bonus = max(0.0, float(cozy_recovery_bonus))
    elif session_id:
        try:
            from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

            sc_rest = resolve_session_seasonal_mechanics_context(
                session_id,
                session,
                user_id=party_uids[0] if party_uids else None,
            )
            eff_cozy_bonus = max(0.0, float((sc_rest.get("player_comfort") or {}).get("cozy_indoor_recovery_bonus") or 0.0))
        except Exception:
            eff_cozy_bonus = 0.0
    if eff_cozy_bonus > 0 and eff_recovery_ratio < 1.0:
        eff_recovery_ratio = min(1.0, round(eff_recovery_ratio + eff_cozy_bonus, 4))

    for uid in party_uids:
        try:
            char = db.get_character(uid, session_id=session_id)
            if not char:
                continue

            # 1. Clear fatigue, knockout/triage recovery, and intimate status effects FIRST (D17)
            raw_status = char.get("status_effects") or "[]"
            status_list = []
            if isinstance(raw_status, str):
                try:
                    status_list = json.loads(raw_status)
                except Exception:
                    status_list = [raw_status]
            elif isinstance(raw_status, list):
                status_list = list(raw_status)

            from mechanics.combat.status_effects import (
                clear_classroom_fatigue_statuses,
                expire_timed_status_effects,
            )

            wake_abs_minute = ((max(1, int(new_day)) - 1) * 1440) + (int(new_minute) % 1440)
            cls_clear = clear_classroom_fatigue_statuses(status_list, reason="rest_sleep")
            cleared_cls_tags = list(cls_clear["cleared_tags"])
            fatigue_effects_cleared.extend(cleared_cls_tags)
            status_after_cls = expire_timed_status_effects(cls_clear["status_effects"], wake_abs_minute)

            fatigue_names = {
                "fatigued",
                "exhausted",
                "delirious",
                "sleep deprived",
                "exhausted / recovering",
                "stabilized / triage recovery",
                "refractory",
                "satisfied",
                "aroused",
                "breathless",
                "spent",
            }
            timed_clear_prefixes = ("aroused [", "refractory [", "satisfied [", "breathless [")
            filtered_status = []
            for s in status_after_cls:
                s_str = (s.get("name", "") if isinstance(s, dict) else str(s)).strip()
                s_low = s_str.lower()
                if s_low in fatigue_names or any(s_low.startswith(pfx) for pfx in timed_clear_prefixes):
                    fatigue_effects_cleared.append(s_str)
                else:
                    filtered_status.append(s if isinstance(s, dict) else s_str)

            existing_names = {
                (item.get("name", "") if isinstance(item, dict) else str(item)).strip()
                for item in filtered_status
            }
            if banquet_bonus.get("active") and banquet_bonus.get("buff_name"):
                b_tag = str(banquet_bonus["buff_name"])
                if b_tag not in existing_names:
                    filtered_status.append(b_tag)
                    existing_names.add(b_tag)

            if eff_cozy_bonus > 0:
                cozy_tag = "Warm Hearth Rested [+1 CHA] [3 turns]"
                if cozy_tag not in existing_names:
                    filtered_status.append(cozy_tag)
                    existing_names.add(cozy_tag)

            if (
                cleared_cls_tags
                or len(filtered_status) != len(status_list)
                or banquet_bonus.get("active")
                or eff_cozy_bonus > 0
            ):
                db.set_status_effects(uid, filtered_status, session_id=session_id, character_id=char.get("id"))

            # 2. Compute effective HP/MP caps from post-sleep statuses + equipped gear and restore vitals
            from mechanics.combat.attributes import compute_actor_effective_caps

            eq_map = db.call_with_supported_kwargs(
                db.get_equipment,
                uid,
                char=char,
                session_id=session_id,
            ) or {}
            eq_list = [v for v in eq_map.values() if isinstance(v, dict)]
            eff_max_hp, eff_max_mp = compute_actor_effective_caps(
                {**char, "status_effects": filtered_status},
                eq_list,
                scenario=eff_scen,
                session_id=session_id,
            )
            curr_hp = char.get("hp", eff_max_hp)
            curr_mp = char.get("mp", eff_max_mp)
            new_hp = min(eff_max_hp, int(curr_hp + eff_max_hp * eff_recovery_ratio)) if eff_recovery_ratio < 1.0 else eff_max_hp
            new_mp = min(eff_max_mp, int(curr_mp + eff_max_mp * eff_recovery_ratio)) if eff_recovery_ratio < 1.0 else eff_max_mp
            db.update_character_fields(uid, session_id=session_id, character_id=char.get("id"), hp=new_hp, mp=new_mp)

            # 3. Increment days adventured only when an external day rolls over or normal overnight sleep
            if day_rolled_over or is_normal_overnight:
                db.increment_days_adventured(uid, delta=1, session_id=session_id, character_id=char.get("id"))

        except Exception as e:
            log.error("Failed to apply sleep rest to user %s: %s", uid, e, exc_info=True)

    # 4. Reset intimate refractory / excitement & restore morning outfits while preserving pockets_emptied (D17)
    try:
        phys_st = db.get_session_physical_state(session_id)
        if isinstance(phys_st, dict):
            preserved_pockets = list(phys_st.get("pockets_emptied") or [])
            phys_st["intimate_contact"] = "none"
            exc = phys_st.get("excitement")
            if isinstance(exc, dict):
                exc["active"] = False
                exc["level"] = 0
                exc["partner_levels"] = {}
                exc["refractory_until_turn"] = 0
                exc["refractory_until_minute"] = None
                exc["player_in_refractory"] = False
                exc["refractory_partners"] = {}
            from mechanics.characters.physical_state import restore_equipped_outfit
            party_for_outfit = [
                (c_obj, db.get_inventory(u_id, char=c_obj, session_id=session_id))
                for u_id in party_uids
                if u_id and (c_obj := db.get_character(u_id, session_id=session_id))
            ]
            phys_st = restore_equipped_outfit(
                phys_st,
                party_for_outfit,
                scen_key=eff_scen,
                session_id=session_id,
                session=session if isinstance(session, dict) else None,
            )
            phys_st["pockets_emptied"] = preserved_pockets
            db.update_session_physical_state(session_id, phys_st)
    except Exception as e:
        log.warning("Failed overnight physical/outfit reset for session %s: %s", session_id, e)

    # 5. Morning NPC schedule re-sync (retaining romantic sleepover partners in private rooms) (D17)
    morning_npcs: Optional[List[Dict[str, Any]]] = None
    if day_rolled_over or is_normal_overnight:
        morning_npcs = []
        try:
            fresh_sess = db.get_session(session_id) or session or {}
            curr_loc = str(fresh_sess.get("current_location") or "").strip()
            curr_nid = str(fresh_sess.get("current_node_id") or "").strip()
            prev_npcs = list(fresh_sess.get("current_npcs") or [])
            if curr_loc:
                from mechanics.world.presence.npc_schedule import get_npc_scheduled_location
                from mechanics.world.waypoints import check_location_matches_waypoint

                is_private_room = any(
                    kw in curr_loc.lower()
                    for kw in ("bedroom", "quarters", "suite", "dorm", "cabin", "inn room", "apartment", "home", "house")
                ) or ("bed" in str(surface_label or "").lower())
                if curr_nid:
                    w_node = db.get_world_node(session_id, curr_nid)
                    if w_node and str(w_node.get("privacy_level") or w_node.get("privacy") or "").lower() == "private":
                        is_private_room = True

                contacts = db.get_contacts(session_id) or []
                contact_by_name = {
                    str(c.get("name") or "").strip().lower(): c
                    for c in contacts
                    if isinstance(c, dict) and c.get("name")
                }
                seen_names: set[str] = set()

                for n in prev_npcs:
                    n_dict = dict(n) if isinstance(n, dict) else {"name": str(n)}
                    nm = str(n_dict.get("name") or "").strip()
                    if not nm:
                        continue
                    nm_low = nm.lower()
                    c_row = contact_by_name.get(nm_low)
                    is_perm_comp = bool(n_dict.get("is_companion") and not n_dict.get("is_temporary"))
                    is_romantic_sleepover = bool(
                        is_private_room
                        and c_row
                        and str(c_row.get("track") or "").lower() == "romantic"
                    )
                    sched_loc = get_npc_scheduled_location(
                        c_row or n_dict,
                        current_minute=new_minute,
                        scen_key=eff_scen,
                        session_id=session_id,
                        current_day=new_day,
                    )
                    is_sched_here = bool(
                        sched_loc
                        and (
                            check_location_matches_waypoint(curr_loc, sched_loc)
                            or check_location_matches_waypoint(sched_loc, curr_loc)
                        )
                    )
                    if is_perm_comp or is_romantic_sleepover or is_sched_here:
                        seen_names.add(nm_low)
                        morning_npcs.append(n_dict)

                for c_row in contacts:
                    nm = str(c_row.get("name") or "").strip()
                    if not nm or nm.lower() in seen_names:
                        continue
                    if str(c_row.get("status") or "").lower() in ("dead", "deceased"):
                        continue
                    sched_loc = get_npc_scheduled_location(
                        c_row,
                        current_minute=new_minute,
                        scen_key=eff_scen,
                        session_id=session_id,
                        current_day=new_day,
                    )
                    if sched_loc and (
                        check_location_matches_waypoint(curr_loc, sched_loc)
                        or check_location_matches_waypoint(sched_loc, curr_loc)
                    ):
                        seen_names.add(nm.lower())
                        morning_npcs.append({
                            "name": nm,
                            "role": c_row.get("role") or "Resident",
                            "status_effects": ["Present"],
                        })

                db.update_session(session_id, current_npcs=morning_npcs)
        except Exception as e:
            log.warning("Failed morning NPC schedule re-sync for session %s: %s", session_id, e)

    sleep_boundary_tick = {}
    if clock_advanced:
        try:
            sleep_boundary_tick = run_boundary_autonomy_and_epistemic_tick(
                session_id,
                curr_day,
                curr_min,
                new_day,
                new_minute,
                party_uids=party_uids,
            )
        except Exception as e:
            log.warning("Failed running sleep boundary autonomy/epistemic tick for session %s: %s", session_id, e)

    return {
        "session_id": session_id,
        "new_day": new_day,
        "new_minute": new_minute,
        "clock_display": format_clock(new_minute),
        "day_name": get_day_of_week(new_day),
        "fatigue_cleared": fatigue_effects_cleared,
        "hp_restored": True,
        "mp_restored": True,
        "recovery_ratio": eff_recovery_ratio,
        "cozy_shelter_bonus_applied": eff_cozy_bonus > 0,
        "cozy_recovery_bonus": eff_cozy_bonus,
        "banquet_buff_applied": bool(banquet_bonus.get("active")),
        "banquet_buff_name": str(banquet_bonus.get("buff_name") or ""),
        "surface_label": surface_label,
        "morning_npcs": morning_npcs,
        "weather_rainchecks": weather_rainchecks,
        "flaked_commitments": flaked_commitments,
        "storm_relocations": storm_relocations,
        "threat_clock_tick": sleep_clock_tick,
        "boundary_tick": sleep_boundary_tick,
    }


def apply_nap_rest(
    session_id: int,
    party_uids: List[int],
    nap_minutes: int = 120,
    recovery_ratio: float = 1.0,
    surface_label: str = "Bed",
    freeze_clock: bool = False,
    clock_minutes: Optional[int] = None,
    cozy_recovery_bonus: Optional[float] = None,
    session: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Advances time by eff_clock_mins (or freezes when freeze_clock=True) and restores proportional HP/MP."""
    curr_day, curr_min, _ = db.get_session_time(session_id)
    eff_clock_mins = 0 if freeze_clock else (
        max(0, int(clock_minutes)) if clock_minutes is not None else max(0, int(nap_minutes))
    )
    new_total = curr_min + eff_clock_mins
    new_day = curr_day + (new_total // 1440)
    new_min = new_total % 1440
    weather_rainchecks: List[Dict[str, Any]] = []
    flaked_commitments: List[Dict[str, Any]] = []
    storm_relocations: List[Dict[str, Any]] = []
    if eff_clock_mins > 0:
        db.update_session_time(session_id=session_id, current_day=new_day, current_minute=new_min)

        try:
            from mechanics.system.commitments_engine import audit_and_expire_commitments
            eff_sess_meta = session if isinstance(session, dict) else (db.get_session_meta(session_id) or {})
            _audited_nap = audit_and_expire_commitments(
                session_id,
                new_day,
                new_min,
                session_meta=eff_sess_meta,
                proactive_events_out=storm_relocations,
            )
            weather_rainchecks = [e for e in (_audited_nap or []) if isinstance(e, dict) and e.get("weather_raincheck")]
            flaked_commitments = [e for e in (_audited_nap or []) if isinstance(e, dict) and not e.get("weather_raincheck")]
        except Exception as e:
            log.warning("Failed processing commitments audit/expiration on nap for session %s: %s", session_id, e)

    eff_cozy_bonus = 0.0
    if cozy_recovery_bonus is not None:
        eff_cozy_bonus = max(0.0, float(cozy_recovery_bonus))
    elif session_id:
        try:
            from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

            sc_nap = resolve_session_seasonal_mechanics_context(
                session_id,
                user_id=party_uids[0] if party_uids else None,
            )
            eff_cozy_bonus = max(0.0, float((sc_nap.get("player_comfort") or {}).get("cozy_indoor_recovery_bonus") or 0.0))
        except Exception:
            eff_cozy_bonus = 0.0

    eff_ratio = (float(nap_minutes) / 480.0) * (float(recovery_ratio) + eff_cozy_bonus)
    for uid in party_uids:
        try:
            char = db.get_character(uid, session_id=session_id)
            if not char:
                continue

            from mechanics.combat.attributes import compute_actor_effective_caps
            from mechanics.combat.status_effects import (
                clear_classroom_fatigue_statuses,
                expire_timed_status_effects,
            )

            raw_status = char.get("status_effects") or "[]"
            if isinstance(raw_status, str):
                try:
                    parsed_nap_st = json.loads(raw_status)
                    status_list = parsed_nap_st if isinstance(parsed_nap_st, list) else [raw_status]
                except Exception:
                    status_list = [raw_status]
            elif isinstance(raw_status, list):
                status_list = list(raw_status)
            else:
                status_list = []

            nap_changed = False
            nap_clear = clear_classroom_fatigue_statuses(status_list, reason="nap")
            if nap_clear["cleared_tags"]:
                status_list = nap_clear["status_effects"]
                nap_changed = True
            nap_end_abs_minute = ((max(1, int(new_day)) - 1) * 1440) + (int(new_min) % 1440)
            after_nap_exp = expire_timed_status_effects(status_list, nap_end_abs_minute)
            if len(after_nap_exp) != len(status_list) or after_nap_exp != status_list:
                status_list = after_nap_exp
                nap_changed = True

            if nap_minutes >= 120:
                status_low = [str(s.get("name") if isinstance(s, dict) else s).lower() for s in status_list]
                if "delirious" in status_low:
                    status_list = [s for s in status_list if str(s.get("name") if isinstance(s, dict) else s).lower() != "delirious"] + ["Exhausted"]
                    nap_changed = True
                elif "exhausted" in status_low:
                    status_list = [s for s in status_list if str(s.get("name") if isinstance(s, dict) else s).lower() != "exhausted"] + ["Fatigued"]
                    nap_changed = True
                elif "fatigued" in status_low:
                    status_list = [s for s in status_list if str(s.get("name") if isinstance(s, dict) else s).lower() != "fatigued"]
                    nap_changed = True

            if nap_changed:
                db.set_status_effects(uid, status_list, session_id=session_id, character_id=char.get("id"))

            nap_scen = str((session or {}).get("scenario") or char.get("scenario") or "fantasy")
            eq_map = db.call_with_supported_kwargs(
                db.get_equipment,
                uid,
                char=char,
                session_id=session_id,
            ) or {}
            eq_list = [v for v in eq_map.values() if isinstance(v, dict)]
            eff_max_hp, eff_max_mp = compute_actor_effective_caps(
                {**char, "status_effects": status_list},
                eq_list,
                scenario=nap_scen,
                session_id=session_id,
            )
            curr_hp = char.get("hp", eff_max_hp)
            curr_mp = char.get("mp", eff_max_mp)
            add_hp = int(eff_max_hp * eff_ratio)
            add_mp = int(eff_max_mp * eff_ratio)
            db.update_character_fields(
                uid,
                session_id=session_id,
                character_id=char.get("id"),
                hp=min(eff_max_hp, curr_hp + add_hp),
                mp=min(eff_max_mp, curr_mp + add_mp),
            )
        except Exception as e:
            log.warning("Failed to apply nap rest: %s", e)

    nap_boundary_tick = {}
    if eff_clock_mins > 0:
        try:
            nap_boundary_tick = run_boundary_autonomy_and_epistemic_tick(
                session_id,
                curr_day,
                curr_min,
                new_day,
                new_min,
                party_uids=party_uids,
            )
        except Exception as e:
            log.warning("Failed running nap boundary autonomy/epistemic tick for session %s: %s", session_id, e)

    return {
        "session_id": session_id,
        "new_day": new_day,
        "new_minute": new_min,
        "clock_display": format_clock(new_min),
        "day_name": get_day_of_week(new_day),
        "nap_minutes": nap_minutes,
        "recovery_ratio": recovery_ratio,
        "cozy_shelter_bonus_applied": eff_cozy_bonus > 0,
        "cozy_recovery_bonus": eff_cozy_bonus,
        "surface_label": surface_label,
        "weather_rainchecks": weather_rainchecks,
        "flaked_commitments": flaked_commitments,
        "storm_relocations": storm_relocations,
        "boundary_tick": nap_boundary_tick,
    }


def check_and_apply_fatigue(session_id: int, party_uids: List[int]) -> List[str]:
    """
    Checks if party members pulled an all-nighter past 05:00 AM and applies progressive fatigue.
    - Stage 1 (1 night missed): Fatigued (-1 PER, -1 AGI)
    - Stage 2 (2 nights missed): Exhausted (-2 PER, -2 AGI, -2 INT)
    - Stage 3 (3+ nights missed): Delirious (-3 all stats)
    """
    _, curr_min, consecutive_awake = db.get_session_time(session_id)
    if curr_min < 300 and consecutive_awake == 0:
        return []

    applied_notices = []
    
    stage = 1
    if consecutive_awake >= 2:
        stage = 3
    elif consecutive_awake == 1:
        stage = 2

    stage_tags = {
        1: "Fatigued",
        2: "Exhausted",
        3: "Delirious"
    }
    chosen_tag = stage_tags.get(stage, "Fatigued")

    for uid in party_uids:
        try:
            char = db.get_character(uid, session_id=session_id)
            if not char:
                continue
            
            raw_status = char.get("status_effects") or "[]"
            status_list = []
            if isinstance(raw_status, str):
                try:
                    status_list = json.loads(raw_status)
                except Exception:
                    status_list = [raw_status]
            elif isinstance(raw_status, list):
                status_list = list(raw_status)

            # Remove lower tier fatigue effects if upgrading
            fatigue_names = {"fatigued", "exhausted", "delirious", "sleep deprived"}
            filtered_status = [
                (s.get("name", "") if isinstance(s, dict) else str(s)).strip()
                for s in status_list
                if (s.get("name", "") if isinstance(s, dict) else str(s)).strip().lower() not in fatigue_names
            ]
            
            filtered_status.append(chosen_tag)
            db.set_status_effects(uid, filtered_status, session_id=session_id, character_id=char.get("id"))
            applied_notices.append(f"{char['name']} is now **{chosen_tag}**")
        except Exception as e:
            log.warning("Failed to apply fatigue to user %s: %s", uid, e)

    return applied_notices


def format_llm_time_context(
    current_day: int,
    current_minute: int,
    scen_key: str = "fantasy",
    session: Optional[Dict[str, Any]] = None,
    *,
    calendar_date: Optional[Dict[str, Any]] = None,
    weather_state: Optional[Dict[str, Any]] = None,
    is_indoor: Optional[bool] = None,
    transition_cue: str = "",
    active_festivals: Any = None,
    active_birthdays: Optional[Sequence[Dict[str, Any]]] = None,
    active_player_birthdays: Optional[Sequence[Dict[str, Any]]] = None,
    festival_callback_cues: Optional[Sequence[str]] = None,
    has_child_romance_block: bool = False,
    scene_mode: str = "exploration",
    lang: Optional[str] = None,
) -> str:
    """
    Formats the time block, seasonal calendar/weather state, and World Schedule state
    for injection into the game engine's user_prompt.
    """
    sess_dict = session if isinstance(session, dict) else {}
    cal_state = (
        sess_dict.get("calendar_state")
        if isinstance(sess_dict.get("calendar_state"), dict)
        else sess_dict.get("calendar_state_json")
    )
    season_len = normalize_season_length(sess_dict.get("season_length"))
    eff_cal = (
        dict(calendar_date)
        if isinstance(calendar_date, dict)
        else resolve_calendar_date(current_day, season_length=season_len, calendar_state=cal_state)
    )
    season_key = str(eff_cal.get("season") or "spring")
    day_name = str(eff_cal.get("weekday_name") or get_day_of_week(current_day))
    clock_str = format_clock(current_minute)
    phase_name, emoji, lighting = get_time_of_day_phase(current_minute, season=season_key)

    context_lines = [
        f"IN-GAME TIME & ENVIRONMENT:",
        f"- Current Time: {day_name} (Day {current_day}), {clock_str} [{phase_name} {emoji}]",
        f"- Atmosphere & Lighting: {lighting}.",
    ]

    if is_sleep_time(current_minute, scen_key=scen_key):
        _ext_hours_now = False
        try:
            from mechanics.world.presence.world_schedule import resolve_calendar_schedule_overrides

            _ext_ovr = resolve_calendar_schedule_overrides(
                scen_key=scen_key,
                current_day=int(current_day or 1),
                current_minute=int(current_minute or 0) % 1440,
                session=sess_dict or None,
                session_id=int(sess_dict.get("id") or 0),
            )
            _ext_hours_now = bool((_ext_ovr or {}).get("extended_hours_active_now"))
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            _ext_hours_now = False
        if _ext_hours_now:
            context_lines.append(
                f"- Late-Night Flavor: It is late evening / nighttime ({clock_str}), but festival extended hours keep "
                "stalls, venues, and festival grounds open and lively; characters may still feel natural weariness."
            )
        else:
            context_lines.append(
                f"- Late-Night Flavor: It is late evening / nighttime ({clock_str}). Most shops and facilities are closed, hallways/streets are quiet, and characters feel natural weariness if active."
            )
    else:
        context_lines.append(
            f"- Day Progression: Daytime activities, ambient NPCs, and normal operations are active."
        )

    try:
        from mechanics.world.presence.world_schedule import get_world_schedule_state
        ws_state = get_world_schedule_state(
            scen_key=scen_key,
            current_day=current_day,
            current_minute=current_minute,
            session=session,
            session_id=int(sess_dict.get("id") or 0),
        )
        context_lines.append(
            f"- Active World Schedule [{ws_state.get('day_type', 'weekday').capitalize()} — {ws_state.get('period_label', '')}]: {ws_state.get('narrative_directive', '')}"
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass

    realm_hud = sess_dict.get("realm_hud") if isinstance(sess_dict.get("realm_hud"), dict) else {}
    realm_id = str(realm_hud.get("realm_id") or sess_dict.get("active_realm_id") or "").strip()
    time_scale_val = realm_hud.get("time_scale")
    is_stasis = False
    if time_scale_val is not None:
        try:
            is_stasis = float(time_scale_val) <= 0.0
        except (TypeError, ValueError):
            is_stasis = False
    eff_node = sess_dict.get("current_world_node") if isinstance(sess_dict.get("current_world_node"), dict) else None
    eff_indoor = (
        bool(is_indoor)
        if is_indoor is not None
        else is_scene_sheltered_or_indoor(
            sess_dict,
            current_node=eff_node,
            location=str(sess_dict.get("current_location") or ""),
            realm_id=realm_id,
        )
    )
    eff_lang = str(lang or sess_dict.get("narration_language") or sess_dict.get("language") or "en").strip().lower().split("-")[0]
    if isinstance(weather_state, dict):
        eff_weather = weather_state
    else:
        eff_weather = resolve_current_weather(
            int(sess_dict.get("id") or 0),
            int(current_day or 1),
            int(0 if current_minute is None else current_minute),
            season_length=int(eff_cal.get("season_length") or season_len),
            calendar_state=cal_state,
            scenario_key=str(scen_key or "fantasy"),
            realm_id=realm_id,
            is_temporal_stasis=is_stasis,
            is_indoor=eff_indoor,
            lang=eff_lang,
        )
    eff_festivals = active_festivals
    eff_birthdays = active_birthdays
    if not is_stasis and (eff_festivals is None or eff_birthdays is None):
        try:
            sid_t = int(sess_dict.get("id") or 0)
            if sid_t > 0:
                from mechanics.system.calendar_context import resolve_session_festival_context

                _t_fctx = resolve_session_festival_context(
                    sid_t,
                    sess_dict,
                    current_day=int(eff_cal.get("total_day") or current_day or 1),
                    lang=eff_lang,
                    strip_nsfw=bool(has_child_romance_block),
                    include_birthdays=(eff_birthdays is None),
                    is_temporal_stasis=is_stasis,
                    calendar_date=eff_cal,
                    calendar_state=cal_state,
                )
                if eff_festivals is None:
                    eff_festivals = _t_fctx.get("festival_bundle")
                if eff_birthdays is None:
                    eff_birthdays = _t_fctx.get("active_birthdays")
            elif eff_festivals is None:
                from mechanics.world.calendar import resolve_festivals_for_date

                eff_festivals = resolve_festivals_for_date(
                    eff_cal,
                    str(scen_key or "fantasy"),
                    lang=eff_lang,
                    strip_nsfw=bool(has_child_romance_block),
                )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    cal_block = format_calendar_weather_prompt_block(
        eff_cal,
        eff_weather,
        is_indoor=eff_indoor,
        transition_cue=transition_cue,
        active_festivals=eff_festivals,
        active_birthdays=eff_birthdays,
        active_player_birthdays=active_player_birthdays,
        festival_callback_cues=festival_callback_cues,
        has_child_romance_block=has_child_romance_block,
        scene_mode=scene_mode,
        lang=eff_lang,
    ).rstrip()
    if cal_block:
        context_lines.append(cal_block)

    return "\n".join(context_lines) + "\n"

