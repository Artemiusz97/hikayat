"""
mechanics/world/presence/world_schedule.py — World & Facility Operating Schedule Framework
=================================================================================
Manages time-of-day and day-of-week world schedules across all genres and scenarios,
with deep support for High School scenarios:

1. High School World Schedule:
   - Weekdays (Monday–Friday):
     * 07:00–08:00 (420..479): School area unrestricted (arrival & morning prep).
     * 08:00–15:00 (480..899): Class period (with 12:00–13:00 lunch break). All school
       facilities unlocked; students are FORBIDDEN from leaving school areas.
     * 15:00–20:00 (900..1199): Extracurricular period. Students can roam campus or leave.
       Sports facilities and club HQs are active; unused/hazardous rooms (Empty Classroom,
       School Rooftop, Chemical Storage Closet, and Staff Room after 17:00) are locked.
     * 20:00–07:00 (1200..1439, 0..419): Entire school area is restricted & locked.
       All students and teachers return home. Entering or staying on campus is TRESPASSING.
   - Special Condition — Abandoned School Building (`zone_abandoned_school`):
     * Always remains accessible 24/7 (nobody bothers to lock the doors or patrol it).
   - Weekends (Saturday–Sunday):
     * School is closed. Main Academic Wing and Cafeteria are locked.
     * Limited campus access (07:00–20:00): Sports facilities (`zone_school_athletics`),
       Club HQs (`zone_school_arts`), Courtyard, Main Gates, and Abandoned School are open
       for sports training and club meetings.
     * After 20:00 (20:00–07:00): All school access is restricted / trespassing (except
       the Abandoned School Building).
   - Other Areas (Commercial District, Parks, Residential, Seaside, etc.):
     * District/outdoor areas remain open 24/7.
     * Commercial venues (cafes, stores, restaurants, arcades, karaoke) operate
       08:00–22:00 (480..1320) every day, while the 24-Hour Convenience Store
       (`loc_convenience_store`) remains open 24/7.

2. Extensible Genre Framework:
   - Provides structured world schedule profiles for `high_school`, `slice_of_life`,
     `cyberpunk`, `sci_fi`, `steampunk`, `dark_fantasy`, `nuclear_post_apocalypse`,
     `isekai`, and `fantasy`, plus automatic fallback for any future genre/scenario.
"""
from __future__ import annotations
import json
import re
import sqlite3
from typing import Any, Dict, List, Mapping, Optional, Sequence
from localization import get_calendar_c2_label

_TAVERN_INN_RE = re.compile(
    r"\b(?:tavern|inn|saloon|taproom|bunkhouse|pub|alehouse|cantina)\b",
    re.IGNORECASE,
)


def _fmt_hhmm(minute: int) -> str:
    m = int(minute) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


BREAKFAST_WINDOW: tuple[int, int] = (360, 510)   # 06:00–08:30
DINNER_WINDOW: tuple[int, int] = (1080, 1200)    # 18:00–20:00


def is_household_meal_minute(minute: Optional[int]) -> bool:
    """True during household breakfast (360–510 / 06:00–08:30) or dinner (1080–1200 / 18:00–20:00)."""
    if minute is None:
        return False
    safe_min = int(minute) % 1440
    return (
        BREAKFAST_WINDOW[0] <= safe_min < BREAKFAST_WINDOW[1]
        or DINNER_WINDOW[0] <= safe_min < DINNER_WINDOW[1]
    )


def resolve_player_house_family_room(
    current_minute: Optional[int],
    nodes_by_id: Optional[Mapping[str, Any]] = None,
    *,
    is_asleep: bool = False,
) -> str:
    """Resolve the room inside `loc_player_house` for household family staging.

    Awake household family gathers in `sub_player_kitchen` during breakfast (`360 <= minute < 510`)
    and dinner (`1080 <= minute < 1200`), and in `sub_player_living_room` during other waking home
    hours. Never auto-stages family members inside `sub_player_bedroom`.
    """
    has_map = isinstance(nodes_by_id, Mapping) and bool(nodes_by_id)
    if not is_asleep and is_household_meal_minute(current_minute):
        if not has_map or "sub_player_kitchen" in nodes_by_id:
            return "sub_player_kitchen"
    if not has_map or "sub_player_living_room" in nodes_by_id:
        return "sub_player_living_room"
    return "loc_player_house"


# Canonical scenario schedule profiles for all current and future genres
SCENARIO_WORLD_SCHEDULES: Dict[str, Dict[str, Any]] = {
    "high_school": {
        "genre_family": "high_school",
        "wake_minute": 420,          # 07:00 AM
        "sleep_minute": 1320,        # 10:00 PM (22:00)
        "sleep_end_minute": 420,     # 07:00 AM
        "commercial_open_min": 480,  # 08:00 AM
        "commercial_close_min": 1320,# 10:00 PM (22:00)
        "school_open_min": 420,      # 07:00 AM
        "class_start_min": 480,      # 08:00 AM
        "lunch_start_min": 720,      # 12:00 PM
        "lunch_end_min": 780,        # 01:00 PM (13:00)
        "class_end_min": 900,        # 03:00 PM (15:00)
        "extracurricular_end_min": 1200, # 08:00 PM (20:00)
    },
    "slice_of_life": {
        "genre_family": "slice_of_life",
        "wake_minute": 450,          # 07:30 AM
        "sleep_minute": 1320,        # 10:00 PM
        "sleep_end_minute": 360,     # 06:00 AM
        "commercial_open_min": 480,  # 08:00 AM
        "commercial_close_min": 1320,# 10:00 PM
    },
    "urban_fantasy": {
        "genre_family": "urban_fantasy",
        "wake_minute": 450,          # 07:30 AM
        "sleep_minute": 1380,        # 11:00 PM (23:00)
        "sleep_end_minute": 360,     # 06:00 AM
        "commercial_open_min": 480,  # 08:00 AM
        "commercial_close_min": 1320,# 10:00 PM (22:00)
    },
    "cyberpunk": {
        "genre_family": "cyberpunk",
        "wake_minute": 450,
        "sleep_minute": 1320,
        "sleep_end_minute": 360,
        "commercial_open_min": 0,    # 24/7 neon megacity markets & bars
        "commercial_close_min": 1440,
    },
    "sci_fi": {
        "genre_family": "sci_fi",
        "wake_minute": 450,
        "sleep_minute": 1320,
        "sleep_end_minute": 360,
        "commercial_open_min": 360,  # Station Alpha/Beta cycles
        "commercial_close_min": 1380,
    },
    "steampunk": {
        "genre_family": "steampunk",
        "wake_minute": 450,
        "sleep_minute": 1320,
        "sleep_end_minute": 360,
        "commercial_open_min": 480,
        "commercial_close_min": 1320,
    },
    "dark_fantasy": {
        "genre_family": "dark_fantasy",
        "wake_minute": 450,
        "sleep_minute": 1320,
        "sleep_end_minute": 360,
        "commercial_open_min": 480,
        "commercial_close_min": 1200, # Dusk curfew locking town gates
    },
    "nuclear_post_apocalypse": {
        "genre_family": "post_apocalypse",
        "wake_minute": 450,
        "sleep_minute": 1320,
        "sleep_end_minute": 360,
        "commercial_open_min": 420,
        "commercial_close_min": 1200, # Daylight trading before nocturnal radiation/raiders
    },
    "isekai": {
        "genre_family": "isekai",
        "wake_minute": 450,
        "sleep_minute": 1320,
        "sleep_end_minute": 360,
        "commercial_open_min": 480,
        "commercial_close_min": 1320,
    },
    "fantasy": {
        "genre_family": "fantasy",
        "wake_minute": 450,
        "sleep_minute": 1320,
        "sleep_end_minute": 360,
        "commercial_open_min": 480,
        "commercial_close_min": 1320,
    },
}


def is_weekend(current_day: int) -> bool:
    """
    Returns True if current_day falls on Saturday (Day 6, 13, ...) or Sunday (Day 7, 14, ...).
    Day 1 = Monday.
    """
    day_idx = max(0, int(current_day or 1) - 1) % 7
    return day_idx in (5, 6)


def get_day_type(current_day: int) -> str:
    """Returns 'weekend' for Saturday/Sunday, or 'weekday' for Monday–Friday."""
    return "weekend" if is_weekend(current_day) else "weekday"


def is_high_school_setting(scen_key: str) -> bool:
    """Checks if the scenario key or its genre tags belong to the High School genre."""
    try:
        from content import scenario_data
        return scenario_data.has_school_campus_mechanics(scen_key)
    except Exception:
        s = str(scen_key or "").lower().strip()
        if any(k in s for k in ("high_school", "school", "academy")):
            return True
        try:
            from content.scenario_data import has_tag
            return bool(has_tag(s, "high_school") or has_tag(s, "high_school_drama"))
        except Exception:
            return False


def resolve_genre_schedule_key(scen_key: str = "fantasy") -> str:
    """Resolves any scenario key or custom tag combination to a canonical schedule profile key."""
    s = str(scen_key or "").lower().strip()
    if any(k in s for k in ("anomalous_incursions", "urban_anomalies", "urban_fantasy")):
        return "urban_fantasy"
    if is_high_school_setting(s):
        return "high_school"
    if "slice_of_life" in s:
        return "slice_of_life"
    if "cyberpunk" in s or "cyber" in s:
        return "cyberpunk"
    if any(k in s for k in ("sci_fi", "scifi", "space")):
        return "sci_fi"
    if "steampunk" in s:
        return "steampunk"
    if "dark_fantasy" in s or "grimdark" in s:
        return "dark_fantasy"
    if "apocalypse" in s or "fallout" in s:
        return "nuclear_post_apocalypse"
    if "isekai" in s:
        return "isekai"
    return "fantasy"


def get_scenario_schedule_profile(scen_key: str = "fantasy") -> Dict[str, Any]:
    """Returns the world schedule configuration dictionary for a scenario."""
    key = resolve_genre_schedule_key(scen_key)
    return dict(SCENARIO_WORLD_SCHEDULES.get(key, SCENARIO_WORLD_SCHEDULES["fantasy"]))


def get_scenario_wake_minute(scen_key: str = "fantasy") -> int:
    """
    Returns the canonical morning wake-up minute for the scenario:
    - High School: 420 (07:00 AM) so player & NPCs can prepare for school.
    - Default / Other genres: 450 (07:30 AM).
    """
    profile = get_scenario_schedule_profile(scen_key)
    return int(profile.get("wake_minute", 450))


def get_scenario_sleep_minute(scen_key: str = "fantasy") -> int:
    """Returns the canonical bedtime start minute (default 1320 / 22:00 / 10:00 PM)."""
    profile = get_scenario_schedule_profile(scen_key)
    return int(profile.get("sleep_minute", 1320))


def is_nsfw_faction_hq_node(
    node: Optional[Dict[str, Any]] = None,
    parent_node: Optional[Dict[str, Any]] = None,
    location_str: str = "",
    node_id: str = ""
) -> bool:
    """Returns True if the specific node belongs to the restricted NSFW Faction HQ (`Velvet Basement Salon`)."""
    own_parts = [str(location_str or ""), str(node_id or "")]
    if isinstance(node, dict):
        own_parts.append(str(node.get("node_id") or ""))
        own_parts.append(str(node.get("parent_id") or ""))
        own_parts.append(str(node.get("name") or ""))
    own_combined = " ".join(own_parts).lower()
    return any(
        m in own_combined
        for m in ("loc_nsfw_faction_hq", "loc_nsfw_club_facility", "loc_nsfw_", "velvet basement salon", "velvet basement")
    )


def is_abandoned_school_node(
    node: Optional[Dict[str, Any]] = None,
    parent_node: Optional[Dict[str, Any]] = None,
    location_str: str = "",
    node_id: str = ""
) -> bool:
    """
    Returns True if the node or location belongs to the Abandoned Old Campus Building zone
    (`zone_abandoned_school` and its child facilities/rooms), excluding the gated NSFW Faction HQ.
    Per world schedule rules, nobody bothers to lock the doors or check this area,
    so it remains unrestricted and accessible 24/7.
    """
    if is_nsfw_faction_hq_node(node, parent_node, location_str=location_str):
        return False
    parts = [str(location_str or "")]
    if node_id:
        parts.append(str(node_id))
    for n in (node, parent_node):
        if isinstance(n, dict):
            parts.append(str(n.get("node_id") or ""))
            parts.append(str(n.get("parent_id") or ""))
            parts.append(str(n.get("name") or ""))
    combined = " ".join(parts).lower()
    # Active Occult Clubroom (`loc_old_storage_3b` under `loc_school_clubs`) in AHS is a clubroom, not abandoned.
    if (
        (isinstance(node, dict) and str(node.get("parent_id") or "").strip().lower() == "loc_school_clubs")
        or (isinstance(parent_node, dict) and str(parent_node.get("node_id") or "").strip().lower() == "loc_school_clubs")
        or "general student clubroom wing" in combined
        or "loc_school_clubs" in combined
    ):
        return False
    abandoned_markers = (
        "zone_abandoned_school",
        "bld_abandoned_school",
        "abandoned old campus",
        "old showa campus",
        "derelict old campus",
        "decaying clock tower",
        "forgotten clock tower",
        "clock tower",
        "heritage wing",
        "showa campus",
        "loc_clock_tower",
        "sub_old_wing_doors",
        "padlocked heritage wing",
        "sub_old_storage_3b",
        "dusty annex clockwork archive",
        "sub_clock_tower_gears",
        "clock tower belfry",
        "loc_old_storage_3b",
        "old storage room 3-b",
        "storage room 3-b",
        "loc_derelict_gym",
        "derelict old gymnasium",
        "loc_old_infirmary",
        "boarded old infirmary",
        "loc_sealed_custodian_closet",
        "sealed boiler-hall supply closet",
        "loc_ruined_hallway",
        "overgrown hallway",
        "dark_equipment_room",
        "sub_dark_equipment_room",
        "loc_abandoned_boiler_cellar",
        "loc_delinquent_boiler_den",
        "abandoned wing boiler-room den",
        "boiler-room den",
        "boiler cellar", "loc_abandoned_school_wing", "wing_abandoned_boiler", "sub_custodian_boiler_locker", "custodian's boiler-room locker",
    )
    return any(m in combined for m in abandoned_markers)


def is_university_node_or_location(
    node: Optional[Dict[str, Any]] = None,
    parent_node: Optional[Dict[str, Any]] = None,
    location_str: str = "",
    node_id: str = "",
) -> bool:
    """True when node, parent, or path belongs to the 24/7 University campus (`zone_university` / `loc_uni_*`)."""
    parts = [str(location_str or ""), str(node_id or "")]
    for n in (node, parent_node):
        if isinstance(n, dict):
            parts.extend((str(n.get("node_id") or ""), str(n.get("parent_id") or ""), str(n.get("name") or "")))
    combined = " ".join(parts).lower()
    return any(m in combined for m in ("zone_university", "loc_university", "loc_uni_", "sub_uni_", "university & parapsychology"))


def is_campus_node_or_location(
    node: Optional[Dict[str, Any]] = None,
    parent_node: Optional[Dict[str, Any]] = None,
    location_str: str = "",
    node_id: str = "",
    session_id: int = 0,
    scen_key: str = "high_school_drama",
) -> bool:
    """
    Determines whether a node or tiered location string is part of the school campus.
    """
    if is_university_node_or_location(node, parent_node, location_str=location_str, node_id=node_id):
        return False
    if isinstance(node, dict) and str(node.get("category") or "").lower() == "academic":
        return True
    if isinstance(parent_node, dict) and str(parent_node.get("category") or "").lower() == "academic":
        return True

    parts = [str(location_str or "")]
    if node_id:
        parts.append(str(node_id))
    for n in (node, parent_node):
        if isinstance(n, dict):
            parts.append(str(n.get("node_id") or ""))
            parts.append(str(n.get("parent_id") or ""))
            parts.append(str(n.get("name") or ""))
    combined = " ".join(parts).lower()

    # Explicitly exclude residential & commercial off-campus markers
    if any(off in combined for off in (
        "zone_commercial", "zone_downtown", "zone_residential", "zone_seaside_bay",
        "zone_mountain_park", "zone_recreational_park", "zone_university", "loc_university", "loc_uni_", "sub_uni_", "university",
        "zone_eastern_sanctuary", "zone_woods_reserve", "loc_hidden_kitsune_village", "loc_hidden_bunian_village",
        "realm_veiled_spirit_world", "zone_spirit_kitsune", "zone_spirit_bunian", "zone_spirit_ghoul",
        "zone_spirit_crossroads", "zone_spirit_wilds", "zone_spirit_peaks", "zone_spirit_mire", "zone_spirit_boneyard",
        "loc_hidden_ghoul_village", "loc_kitsune_", "loc_bunian_", "loc_ghoul_", "loc_crossroads_", "loc_wilds_",
        "loc_peaks_", "loc_mire_", "loc_boneyard_", "fac_kitsune_guest_villa", "fac_bunian_guest_house", "fac_ghoul_guest_manor",
        "loc_eastern_temple", "loc_es_lantern_tea_street", "loc_es_bamboo_footbath_bridge",
        "loc_bunian_threshold_glade", "loc_et_fox_torii_tunnel",
        "loc_player_house", "sub_player_bedroom", "fac_agency_residence", "fac_downtown_walkup",
        "fac_temple_residence", "fac_suburbs_townhouse", "fac_tenement_flat", "fac_container_loft",
        "fac_vault_safehouse", "fac_shophouse_loft", "fac_highrise_condo", "fac_ocean_bungalow",
        "fac_onsen_villa", "fac_sovereign_mansion", "fac_npc_res_", "sub_npc_ent_", "sub_npc_bed_",
        "loc_cafe", "loc_arcade",
        "loc_convenience_store", "loc_bookstore", "loc_fashion_boutique",
        "loc_karaoke_box", "loc_ramen_shop", "loc_local_park", "loc_city_square",
        "loc_restaurant", "loc_clothing_store", "loc_brand_clothing_store",
        "loc_accessories_store", "loc_gift_store", "loc_night_market",
        "loc_nightclub", "loc_adult_store", "loc_love_hotel",
        "loc_park_lake", "loc_hilltop_lookout", "loc_sakura_grove",
        "loc_park_shrine", "loc_picnic_pavilions"
    )):
        return False

    campus_markers = (
        "zone_school_main", "zone_school_commons", "zone_school_athletics",
        "zone_school_arts", "zone_abandoned_school",
        "bld_school_academic", "bld_school_athletics", "bld_school_commons",
        "bld_school_arts", "bld_abandoned_school",
        "academy", "school", "athletics", "commons", "annex", "academic wing",
        "science wing", "chemistry lab", "chemistry & science lab",
        "homeroom", "classroom", "staff room", "school library", "science lab",
        "school infirmary", "infirmary", "boys' restroom", "girls' restroom",
        "shower room", "locker & shower",
        "school rooftop", "school main gates", "entrance foyer", "shoe lockers",
        "central courtyard", "campus dining hall", "vending machine pavilion",
        "botanical glasshouse", "main gymnasium", "athletic track", "swimming pool",
        "martial arts dojo", "behind gym", "student council", "auditorium",
        "music room", "fine arts studio", "broadcasting room", "clubroom",
        "abandoned old campus", "old storage room 3-b", "clock tower", "velvet basement",
        "loc_homeroom", "loc_freshman_class", "loc_sophomore_class", "loc_junior_class", "loc_senior_class",
        "loc_empty_class", "loc_under_stairwell", "loc_school_infirmary",
        "loc_male_restroom", "loc_female_restroom", "loc_male_shower_room", "loc_female_shower_room",
        "loc_staff_room", "loc_library",
        "loc_science_lab", "loc_rooftop", "loc_school_gate", "loc_entrance_foyer",
        "loc_courtyard", "loc_cafeteria", "loc_vending_pavilion", "loc_vending_alcove", "loc_greenhouse",
        "loc_gardening_shed", "loc_janitor_alcove",
        "loc_gymnasium", "loc_sports_field", "loc_pool", "loc_martial_arts_dojo",
        "loc_behind_gym_sheds", "loc_sports_equipment_shed",
        "loc_student_council", "loc_auditorium_stage", "loc_auditorium",
        "loc_old_east_music_room", "loc_old_music_room", "loc_fine_arts_studio", "loc_art_studio",
        "loc_broadcasting_room", "loc_broadcast_room", "loc_clubroom_corridor", "loc_clubroom_wing",
        "loc_backstage_loft", "loc_backstage_prop_loft", "loc_soundproof_practice_booth", "loc_nsfw_faction_hq",
        "loc_student_council_facility", "loc_drama_club_facility", "loc_sports_club_facility", "loc_nsfw_club_facility",
        "loc_stuco_", "loc_drama_", "loc_athletics_", "loc_nsfw_",
        "loc_gaming_clubroom", "esports & gaming clubroom",
        "loc_delinquent_boiler_den", "abandoned wing boiler-room den",
        "zone_school_campus", "loc_main_academic", "loc_school_commons", "loc_school_club_annex",
        "loc_abandoned_school_wing", "loc_13th_stairwell", "sub_custodian_boiler_locker", "loc_school_rooftop",
    )
    if any(m in combined for m in campus_markers):
        return True

    if session_id and is_high_school_setting(scen_key):
        try:
            import db as _ws_db

            cz_key = ("campus_zone_names", int(session_id), str(scen_key or ""))
            hit_cz, cached_cz = _ws_db.uow_cache_get(cz_key)
            if hit_cz and isinstance(cached_cz, tuple):
                campus_zones = cached_cz
            else:
                from mechanics.world.locations.seeds import (
                    get_session_school_name,
                    get_session_athletics_complex_name,
                    get_session_student_commons_name,
                    get_session_cultural_arts_name,
                    get_session_abandoned_campus_name,
                )
                campus_zones = (
                    get_session_school_name(session_id, scen_key),
                    get_session_athletics_complex_name(session_id, scen_key),
                    get_session_student_commons_name(session_id, scen_key),
                    get_session_cultural_arts_name(session_id, scen_key),
                    get_session_abandoned_campus_name(session_id, scen_key),
                )
                _ws_db.uow_cache_set(cz_key, campus_zones)
            for cz in campus_zones:
                if cz and cz.lower() in combined:
                    return True
        except Exception:
            pass

    return False


_HS_SCAR_EARLY_CURFEW = "hs_scar_early_curfew"
_HS_SCAR_CONDEMNED_WING = "hs_scar_condemned_wing"
_HS_SCAR_CLUB_LOCKOUT = "hs_scar_club_lockout"
_HS_SCAR_MORALE_SLUMP = "hs_scar_morale_slump"
_HS_SCAR_HERITAGE_CLOSURE = "hs_scar_heritage_closure"
_KNOWN_HS_SCARS = (
    _HS_SCAR_EARLY_CURFEW,
    _HS_SCAR_CONDEMNED_WING,
    _HS_SCAR_CLUB_LOCKOUT,
    _HS_SCAR_MORALE_SLUMP,
    _HS_SCAR_HERITAGE_CLOSURE,
)
_HS_ATHLETIC_LOCKOUT_MARKERS = (
    "zone_school_athletics",
    "bld_school_athletics",
    "loc_gymnasium", "main gymnasium",
    "loc_sports_field", "athletic track", "stadium field", "running track", "dugout",
    "loc_sports_club_facility", "loc_athletics_",
    "loc_sports_equipment_shed", "equipment shed",
    "loc_behind_gym_sheds", "behind gym",
    "loc_pool", "swimming pool",
    "loc_martial_arts_dojo", "martial arts dojo",
)
_HS_HERITAGE_LOCKOUT_MARKERS = (
    "old wing", "old_wing", "loc_old_wing",
    "heritage wing", "heritage_wing", "loc_heritage_wing",
    "heritage hall", "heritage showcase",
    "council_archives", "archive files", "clockwork archive",
    "loc_auditorium_stage", "loc_auditorium",
)
_HS_CLUBROOM_LOCKOUT_MARKERS = (
    "zone_school_arts",
    "bld_school_arts",
    "loc_student_council", "student council",
    "loc_auditorium_stage", "loc_auditorium", "auditorium", "backstage",
    "loc_old_east_music_room", "loc_old_music_room", "music room", "piano",
    "loc_fine_arts_studio", "loc_art_studio", "fine arts", "easel", "pottery",
    "loc_broadcasting_room", "loc_broadcast_room", "broadcasting",
    "loc_clubroom_corridor", "loc_clubroom_wing", "clubroom",
    "loc_backstage_loft", "loc_backstage_prop_loft", "backstage prop loft", "prop loft",
    "loc_soundproof_practice_booth", "practice booth",
    "loc_student_council_facility", "loc_drama_club_facility",
    "loc_stuco_", "loc_drama_",
    "loc_gaming_clubroom", "esports & gaming",
    "loc_old_storage_3b", "old storage room 3-b",
    "loc_school_clubs", "loc_school_club_annex", "club_facility",
)


def _parse_json_mapping(val: Any) -> Dict[str, Any]:
    if isinstance(val, Mapping):
        return dict(val)
    if isinstance(val, str) and val.strip():
        try:
            parsed = json.loads(val)
            return dict(parsed) if isinstance(parsed, Mapping) else {}
        except Exception:
            return {}
    return {}


def _extract_active_scar_keys_from_events(events: Any) -> tuple[str, ...]:
    if not events:
        return ()
    found: List[str] = []
    for ev in events:
        if not isinstance(ev, Mapping):
            continue
        status = str(ev.get("status") or "active").strip().lower()
        if status != "active":
            continue
        meta = _parse_json_mapping(ev.get("metadata") if ev.get("metadata") is not None else ev.get("metadata_json"))
        mods = _parse_json_mapping(ev.get("modifiers") if ev.get("modifiers") is not None else ev.get("modifiers_json"))
        haystack = " ".join(
            str(x or "").strip().lower()
            for x in (
                ev.get("event_key"),
                ev.get("template_key"),
                meta.get("scar_key"),
                meta.get("scar_type"),
                mods.get("scar_key"),
                mods.get("scar_type"),
            )
            if x
        )
        for scar in _KNOWN_HS_SCARS:
            if scar in haystack and scar not in found:
                found.append(scar)
    return tuple(found)


def _get_session_permanent_school_break(
    session_id: int = 0,
    session: Optional[Mapping[str, Any]] = None,
) -> bool:
    if isinstance(session, Mapping) and session.get("permanent_school_break") is not None:
        return bool(int(session.get("permanent_school_break") or 0))
    sid = int(session_id or (session.get("id") if isinstance(session, Mapping) else 0) or 0)
    if sid <= 0:
        return False
    import db as _ws_db

    get_acad_fn = getattr(_ws_db, "get_academic_state", None)
    if callable(get_acad_fn):
        try:
            acad = get_acad_fn(sid)
            if isinstance(acad, Mapping):
                return bool(int(acad.get("permanent_school_break") or 0))
            return False
        except sqlite3.OperationalError:
            return False
    try:
        with _ws_db.get_conn() as conn:
            row = conn.execute(
                "SELECT permanent_school_break FROM session_academic_state WHERE session_id = ? LIMIT 1",
                (sid,),
            ).fetchone()
            if row is not None:
                val = row["permanent_school_break"] if hasattr(row, "keys") else row[0]
                return bool(int(val or 0))
    except sqlite3.OperationalError:
        return False
    return False


def _get_session_active_scar_keys(
    session_id: int = 0,
    session: Optional[Mapping[str, Any]] = None,
    active_events: Any = None,
) -> tuple[str, ...]:
    scars: List[str] = []
    if isinstance(session, Mapping) and isinstance(session.get("active_scars"), (list, tuple, set)):
        for raw_s in session.get("active_scars") or ():
            s_tok = str(raw_s or "").strip().lower()
            if s_tok and s_tok not in scars:
                scars.append(s_tok)

    ev_list = active_events
    if ev_list is None and isinstance(session, Mapping):
        if "macro_events" in session:
            ev_list = session.get("macro_events")
        elif "world_events" in session:
            ev_list = session.get("world_events")

    sid = int(session_id or (session.get("id") if isinstance(session, Mapping) else 0) or 0)
    if ev_list is None and sid > 0:
        try:
            import db as _ws_db
            ev_list = _ws_db.get_world_events(sid, entity_type="macro_event") or []
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            ev_list = []

    for scar in _extract_active_scar_keys_from_events(ev_list):
        if scar not in scars:
            scars.append(scar)
    return tuple(scars)


def resolve_school_schedule_flags(
    minute: int,
    is_weekday: bool,
    permanent_school_break: bool = False,
    active_scars: Sequence[str] = (),
    is_adult_ahs: bool = False,
) -> Dict[str, Any]:
    """Resolve student school schedule flags under permanent_school_break and WorldScar overrides."""
    safe_min = int(0 if minute is None else minute) % 1440
    scar_set = {str(s or "").strip().lower() for s in (active_scars or ()) if str(s or "").strip()}

    if is_adult_ahs:
        return {
            "mode": "adult_operative_unrestricted",
            "suspend_school_classes": False,
            "extracurricular_end_min": 1200,
            "campus_gates_locked": False,
            "clubrooms_locked": False,
            "club_lockout_active": False,
            "condemned_wing_active": _HS_SCAR_CONDEMNED_WING in scar_set,
            "morale_slump_active": _HS_SCAR_MORALE_SLUMP in scar_set,
            "heritage_closure_active": _HS_SCAR_HERITAGE_CLOSURE in scar_set,
            "is_adult_ahs": True,
            "active_scars": tuple(sorted(scar_set)),
        }

    has_early_curfew = _HS_SCAR_EARLY_CURFEW in scar_set
    has_club_lockout = _HS_SCAR_CLUB_LOCKOUT in scar_set
    has_condemned_wing = _HS_SCAR_CONDEMNED_WING in scar_set
    has_morale_slump = _HS_SCAR_MORALE_SLUMP in scar_set
    has_heritage_closure = _HS_SCAR_HERITAGE_CLOSURE in scar_set

    extracurricular_end_min = 1020 if has_early_curfew else 1200
    suspend_classes = bool(permanent_school_break)
    campus_gates_locked = bool(safe_min >= extracurricular_end_min or safe_min < 420)
    is_weekend_or_break = (not bool(is_weekday)) or suspend_classes
    clubrooms_locked = bool(campus_gates_locked or (has_club_lockout and is_weekend_or_break))

    if campus_gates_locked:
        mode = "after_hours_restricted"
    elif not bool(is_weekday):
        mode = "weekend_daytime"
    elif suspend_classes:
        mode = "school_break_daytime"
    elif 420 <= safe_min < 480:
        mode = "school_arrival_prep"
    elif 480 <= safe_min < 900:
        mode = "class_hours_lunch" if 720 <= safe_min < 780 else "class_hours"
    else:
        mode = "extracurricular_period"

    return {
        "mode": mode,
        "suspend_school_classes": suspend_classes,
        "extracurricular_end_min": extracurricular_end_min,
        "campus_gates_locked": campus_gates_locked,
        "clubrooms_locked": clubrooms_locked,
        "club_lockout_active": has_club_lockout,
        "condemned_wing_active": has_condemned_wing,
        "morale_slump_active": has_morale_slump,
        "heritage_closure_active": has_heritage_closure,
        "is_adult_ahs": False,
        "active_scars": tuple(sorted(scar_set)),
    }


def resolve_calendar_schedule_overrides(
    scen_key: str = "fantasy",
    current_day: int = 1,
    current_minute: int = 480,
    session: Optional[Dict[str, Any]] = None,
    session_id: int = 0,
    *,
    is_adult_ahs_override: Optional[bool] = None,
    graph_view: Any = None,
    nodes_by_id: Optional[Mapping[str, Any]] = None,
    active_events: Any = None,
) -> Dict[str, Any]:
    """Resolve active calendar schedule overrides including post-midnight festival extensions."""
    from mechanics.world.calendar import (
        normalize_season_length,
        parse_calendar_state,
        resolve_calendar_date,
        resolve_festivals_for_date,
    )

    safe_day = max(1, int(current_day or 1))
    safe_min = int(0 if current_minute is None else current_minute) % 1440

    import db as _ws_db

    ovr_cache_key: Optional[tuple[Any, ...]] = None
    if session is None and session_id and nodes_by_id is None and graph_view is None:
        ovr_cache_key = (
            "cal_sched_ovr",
            int(session_id),
            str(scen_key or ""),
            safe_day,
            safe_min,
            is_adult_ahs_override,
        )
        hit_ovr, cached_ovr = _ws_db.uow_cache_get(ovr_cache_key)
        if hit_ovr and isinstance(cached_ovr, dict):
            return _ws_db.uow_fast_copy(cached_ovr)

    sess_obj: Dict[str, Any] = dict(session) if isinstance(session, dict) else {}
    if not sess_obj and session_id:
        try:
            sess_obj = _ws_db.get_session_meta(int(session_id)) or {}
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            sess_obj = {}

    is_ahs = False
    is_adult_ahs = False
    try:
        from content import scenario_data as _ws_sd
        is_ahs = bool(_ws_sd.is_anomalous_high_school_scenario(scen_key))
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        is_ahs = ("anomalous_high_school" in str(scen_key or "").lower())

    if is_ahs:
        if is_adult_ahs_override is not None:
            is_adult_ahs = bool(is_adult_ahs_override)
        elif sess_obj or session_id:
            try:
                from mechanics.characters.rosters.origin_mode import is_adult_ahs_operative_fail_closed
                is_adult_ahs = bool(
                    is_adult_ahs_operative_fail_closed(sess_obj or None, session_id=int(session_id or 0), scen_key=scen_key)
                )
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                is_adult_ahs = False

    is_stasis = bool(sess_obj.get("is_temporal_stasis"))
    if not is_stasis:
        try:
            from mechanics.system.calendar_context import _detect_session_stasis
            is_stasis = bool(_detect_session_stasis(sess_obj))
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            is_stasis = False
    eff_sid = int(session_id or sess_obj.get("id") or 0)
    curr_nid = str(sess_obj.get("current_node_id") or "").strip()
    if not is_stasis and eff_sid and curr_nid:
        try:
            from mechanics.world.calendar import SPIRIT_REALM_ID
            rh = sess_obj.get("realm_hud")
            rh_resolved = False
            if isinstance(rh, Mapping) and (rh.get("realm_id") is not None or rh.get("time_scale") is not None):
                rh_rid = str(rh.get("realm_id") or "").strip()
                rh_ts = rh.get("time_scale", 1.0)
                if rh_rid == SPIRIT_REALM_ID or (rh_ts is not None and float(rh_ts) <= 0.0):
                    is_stasis = True
                rh_resolved = True
            if not rh_resolved:
                from mechanics.world.locations.realms.hierarchy import (
                    get_node_realm,
                    get_node_realm_in_memory,
                    get_realm_rules,
                )
                eff_nodes_map: Optional[Mapping[str, Any]] = (
                    nodes_by_id
                    if isinstance(nodes_by_id, Mapping)
                    else (
                        getattr(graph_view, "nodes_by_id", None)
                        if graph_view is not None and isinstance(getattr(graph_view, "nodes_by_id", None), Mapping)
                        else None
                    )
                )
                realm_node = (
                    get_node_realm_in_memory(curr_nid, eff_nodes_map)
                    if eff_nodes_map is not None
                    else get_node_realm(eff_sid, curr_nid)
                )
                if isinstance(realm_node, Mapping):
                    r_nid = str(realm_node.get("node_id") or "").strip()
                    r_rules = get_realm_rules(realm_node)
                    r_ts = r_rules.get("time_scale", 1.0)
                    if r_nid == SPIRIT_REALM_ID or (r_ts is not None and float(r_ts) <= 0.0):
                        is_stasis = True
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
    if is_stasis:
        res_stasis = {
            "is_adult_ahs": is_adult_ahs,
            "is_temporal_stasis": True,
            "season": "",
            "sunrise_minute": 360,
            "sunset_minute": 1110,
            "suspend_school_classes": False,
            "unlock_campus_weekend": False,
            "public_visitor_campus": False,
            "commercial_close_minute": None,
            "curfew_minute": None,
            "extended_hours_until_minute": 0,
            "extended_hours_active_now": False,
            "extended_commercial_open_now": False,
            "extended_curfew_lifted_now": False,
            "post_midnight_extended": False,
            "festival_titles": [],
            "permanent_school_break": False,
            "extracurricular_end_min": 1200,
            "campus_gates_locked": False,
            "clubrooms_locked": False,
            "club_lockout_active": False,
            "active_scars": [],
        }
        if ovr_cache_key is not None:
            _ws_db.uow_cache_set(ovr_cache_key, _ws_db.uow_fast_copy(res_stasis))
        return res_stasis

    slen = normalize_season_length(sess_obj.get("season_length"))
    cal_state = parse_calendar_state(
        sess_obj.get("calendar_state")
        if isinstance(sess_obj.get("calendar_state"), dict)
        else sess_obj.get("calendar_state_json")
    )

    today_date = resolve_calendar_date(safe_day, season_length=slen, calendar_state=cal_state)
    today_bundle = resolve_festivals_for_date(today_date, scen_key, is_adult_ahs=is_adult_ahs)
    today_ovr = dict(today_bundle.get("schedule_overrides") or {})

    is_hs_setting = is_high_school_setting(scen_key)
    perm_break = _get_session_permanent_school_break(eff_sid, sess_obj) if (is_hs_setting and not is_adult_ahs) else False
    active_scars = _get_session_active_scar_keys(eff_sid, sess_obj, active_events=active_events) if (is_hs_setting and not is_adult_ahs) else ()
    suspend_school_classes = (bool(today_ovr.get("suspend_school_classes")) or perm_break) and not is_adult_ahs
    school_flags = resolve_school_schedule_flags(
        minute=safe_min,
        is_weekday=not is_weekend(safe_day),
        permanent_school_break=suspend_school_classes,
        active_scars=active_scars,
        is_adult_ahs=is_adult_ahs,
    )
    unlock_campus_weekend = bool(today_ovr.get("unlock_campus_weekend"))
    public_visitor_campus = bool(today_ovr.get("public_visitor_campus"))
    comm_close_ovr = int(today_ovr["commercial_close_minute"]) if today_ovr.get("commercial_close_minute") is not None else None
    curfew_ovr = int(today_ovr["curfew_minute"]) if today_ovr.get("curfew_minute") is not None else None
    ext_until_min = int(today_ovr["extended_hours_until_minute"]) if today_ovr.get("extended_hours_until_minute") is not None else 0

    same_day_extended = bool(
        (ext_until_min > 0 or (comm_close_ovr is not None and comm_close_ovr > 1320) or (curfew_ovr is not None and curfew_ovr > 1200))
    )
    extended_commercial_open_now = bool(
        safe_min >= 1320 and (ext_until_min > 0 or (comm_close_ovr is not None and comm_close_ovr > 1320))
    )
    extended_curfew_lifted_now = bool(
        safe_min >= 1200 and (ext_until_min > 0 or (curfew_ovr is not None and curfew_ovr > 1200))
    )
    extended_hours_active_now = bool(
        safe_min >= 1200 and same_day_extended
    )
    post_midnight_extended = False

    festival_titles: List[str] = [
        str(ev.get("title") or "").strip()
        for ev in (today_bundle.get("all_events") or ())
        if isinstance(ev, dict) and not ev.get("is_masked_omen") and str(ev.get("title") or "").strip()
    ]

    if safe_day > 1 and safe_min < 240:
        yest_date = resolve_calendar_date(safe_day - 1, season_length=slen, calendar_state=cal_state)
        yest_bundle = resolve_festivals_for_date(yest_date, scen_key, is_adult_ahs=is_adult_ahs)
        yest_ovr = dict(yest_bundle.get("schedule_overrides") or {})
        yest_ext = int(yest_ovr.get("extended_hours_until_minute") or 0)
        yest_comm = int(yest_ovr.get("commercial_close_minute") or 0)
        yest_curfew = int(yest_ovr.get("curfew_minute") or 0)
        eff_yest_until = yest_ext if yest_ext > 0 else max(0, max(yest_comm, yest_curfew) - 1440)
        if eff_yest_until > 0 and safe_min < eff_yest_until:
            post_midnight_extended = True
            extended_hours_active_now = True
            if yest_ext > 0 or yest_comm > 1440:
                extended_commercial_open_now = True
                comm_close_ovr = max(comm_close_ovr or 0, yest_comm or (1440 + eff_yest_until))
            if yest_ext > 0 or yest_curfew > 1440:
                extended_curfew_lifted_now = True
                curfew_ovr = max(curfew_ovr or 0, yest_curfew or (1440 + eff_yest_until))
            ext_until_min = max(ext_until_min, eff_yest_until)
            for yev in (yest_bundle.get("all_events") or ()):
                if isinstance(yev, dict) and not yev.get("is_masked_omen") and str(yev.get("title") or "").strip():
                    yt = str(yev["title"]).strip()
                    if yt not in festival_titles:
                        festival_titles.append(yt)

    res = {
        "is_adult_ahs": is_adult_ahs,
        "is_temporal_stasis": False,
        "season": str(today_date.get("season") or "spring").strip().lower() or "spring",
        "sunrise_minute": int(360 if today_date.get("sunrise_minute") is None else today_date.get("sunrise_minute")),
        "sunset_minute": int(1110 if today_date.get("sunset_minute") is None else today_date.get("sunset_minute")),
        "suspend_school_classes": suspend_school_classes,
        "unlock_campus_weekend": unlock_campus_weekend,
        "public_visitor_campus": public_visitor_campus,
        "commercial_close_minute": comm_close_ovr,
        "curfew_minute": curfew_ovr,
        "extended_hours_until_minute": ext_until_min,
        "extended_hours_active_now": extended_hours_active_now,
        "extended_commercial_open_now": extended_commercial_open_now,
        "extended_curfew_lifted_now": extended_curfew_lifted_now,
        "post_midnight_extended": post_midnight_extended,
        "festival_titles": festival_titles,
        "permanent_school_break": bool(perm_break and not is_adult_ahs),
        "extracurricular_end_min": int(school_flags["extracurricular_end_min"]),
        "campus_gates_locked": bool(school_flags["campus_gates_locked"]),
        "clubrooms_locked": bool(school_flags["clubrooms_locked"]),
        "club_lockout_active": bool(school_flags["club_lockout_active"]),
        "morale_slump_active": bool(school_flags["morale_slump_active"]),
        "heritage_closure_active": bool(school_flags["heritage_closure_active"]),
        "active_scars": list(active_scars),
    }
    if ovr_cache_key is not None:
        _ws_db.uow_cache_set(ovr_cache_key, _ws_db.uow_fast_copy(res))
    return res


def get_world_schedule_state(
    scen_key: str = "fantasy",
    current_day: int = 1,
    current_minute: int = 480,
    session: Optional[Dict[str, Any]] = None,
    session_id: int = 0,
    *,
    graph_view: Any = None,
    nodes_by_id: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Computes the active World Schedule state for any scenario, day, and minute.
    """
    safe_min = int(current_minute or 0) % 1440
    weekend = is_weekend(current_day)
    day_type = "weekend" if weekend else "weekday"
    profile = get_scenario_schedule_profile(scen_key)
    genre_family = profile["genre_family"]

    cal_ovr = resolve_calendar_schedule_overrides(
        scen_key=scen_key,
        current_day=current_day,
        current_minute=safe_min,
        session=session,
        session_id=session_id,
        graph_view=graph_view,
        nodes_by_id=nodes_by_id,
    )
    is_adult_ahs = bool(cal_ovr["is_adult_ahs"])
    try:
        from content import scenario_data as _ws_sd
        is_ahs = bool(_ws_sd.is_anomalous_high_school_scenario(scen_key))
    except Exception:
        is_ahs = ("anomalous_high_school" in str(scen_key or "").lower())
    if is_ahs and is_adult_ahs:
        genre_family = "urban_fantasy"

    comm_open = int(profile.get("commercial_open_min", 480))
    comm_close = int(profile.get("commercial_close_min", 1320))
    if genre_family in ("dark_fantasy", "post_apocalypse") and not cal_ovr.get("is_temporal_stasis"):
        sunset_m = int(1110 if cal_ovr.get("sunset_minute") is None else cal_ovr.get("sunset_minute"))
        comm_close = min(1440, sunset_m + 60)
    if cal_ovr.get("commercial_close_minute") is not None and not cal_ovr.get("post_midnight_extended"):
        comm_close = max(comm_close, int(cal_ovr["commercial_close_minute"]))
    commercial_venues_open = bool(
        cal_ovr.get("extended_commercial_open_now")
        or ((comm_open <= safe_min < comm_close) if comm_open < comm_close else True)
    )
    fest_title_str = ", ".join(cal_ovr.get("festival_titles") or [])

    if genre_family == "high_school":
        extra_end = int(cal_ovr.get("extracurricular_end_min") or 1200)
        extra_end_hhmm = _fmt_hhmm(extra_end)
        if (cal_ovr.get("public_visitor_campus") or (weekend and cal_ovr.get("unlock_campus_weekend"))) and 420 <= safe_min < extra_end:
            period_key = "weekend_campus_festival" if weekend else "weekday_campus_festival"
            period_label = (
                f"Weekend Campus Festival (Public Visitor Access 07:00–{extra_end_hhmm})"
                if weekend
                else f"Campus Festival Day (Classes Suspended · Public Visitor Access 07:00–{extra_end_hhmm})"
            )
            school_open = True
            school_status = "weekend_festival_open" if weekend else "campus_festival_open"
            can_leave_campus = True
            is_trespassing = False
            holiday_ctx = f" for {fest_title_str}" if fest_title_str else ""
            narrative_directive = (
                f"Academy campus gates are OPEN to students and public visitors{holiday_ctx} (07:00–{extra_end_hhmm})! "
                "The Main Academic Wing, Cafeteria, Courtyard, Auditorium, Sports Facilities, and Clubrooms are open "
                "with festival stalls and booths (inner security/staff closets remain locked)."
            )
        elif not weekend and cal_ovr.get("suspend_school_classes") and 420 <= safe_min < extra_end:
            period_key = "school_break_daytime"
            period_label = f"School Break / Holiday (Classes Suspended 07:00–{extra_end_hhmm})"
            school_open = False
            school_status = "school_break"
            can_leave_campus = True
            is_trespassing = False
            holiday_ctx = f" ({fest_title_str})" if fest_title_str else ""
            narrative_directive = (
                f"School classes are suspended today for the seasonal break/holiday{holiday_ctx}! "
                "Students have no class lockdown and are free to stay off-campus, visit commercial/festival districts, "
                "or enjoy sports grounds and club rooms (academic classrooms and dining hall are closed)."
            )
        elif not weekend:
            # MONDAY - FRIDAY
            if 420 <= safe_min < 480:
                period_key = "school_arrival_prep"
                period_label = "Morning Arrival & School Prep (07:00–08:00)"
                school_open = True
                school_status = "open_unrestricted"
                can_leave_campus = True
                is_trespassing = False
                narrative_directive = (
                    "School gates and facilities are open and unrestricted (07:00–08:00 AM). "
                    "Students and teachers are commuting to campus, changing shoes at the lockers, "
                    "and gathering in homerooms before the 08:00 AM first bell."
                )
            elif 480 <= safe_min < 900:
                is_lunch = (720 <= safe_min < 780)
                period_key = "class_hours_lunch" if is_lunch else "class_hours"
                period_label = (
                    "School Lunch Break (12:00–13:00 | Class Hours Lockdown 08:00–15:00)"
                    if is_lunch
                    else "Active Class Hours (08:00–15:00 | Leaving Campus Forbidden)"
                )
                school_open = True
                school_status = "in_session_lockdown"
                can_leave_campus = False
                is_trespassing = False
                if is_lunch:
                    narrative_directive = (
                        "School is in session for the midday Lunch Break (12:00–13:00). "
                        "Students stream out of classrooms to eat in the Cafeteria, Central Courtyard, "
                        "and Library. All school facilities are unlocked, but students remain forbidden "
                        "from leaving school grounds until 15:00 (3:00 PM)."
                    )
                else:
                    narrative_directive = (
                        "School is actively in session (08:00–15:00). All school facilities are unlocked. "
                        "Narrate students attending lectures, taking notes in classrooms, or moving between "
                        "periods when bells ring. Students are strictly FORBIDDEN from leaving the school "
                        "areas until 15:00 (3:00 PM)."
                    )
            elif 900 <= safe_min < extra_end:
                period_key = "extracurricular_period"
                period_label = f"After-School Extracurricular Period (15:00–{extra_end_hhmm})"
                school_open = True
                school_status = "extracurricular_open"
                can_leave_campus = True
                is_trespassing = False
                narrative_directive = (
                    f"It is the After-School Extracurricular Period (15:00–{extra_end_hhmm}). Students may freely "
                    "roam the school areas or leave campus. Club members gather in clubrooms (e.g., "
                    "Auditorium/Theater, Music Room, Fine Arts Studio, Student Council) and athletes train "
                    "at sports facilities, while restricted rooms (School Rooftop, Chemical Storage Closet, "
                    "and Staff Room & School Infirmary after 17:00) are locked."
                )
            elif cal_ovr.get("extended_curfew_lifted_now"):
                period_key = "festival_extended_night"
                period_label = "Festival Extended Night Hours (Open until 01:00)"
                school_open = True
                school_status = "festival_extended_hours"
                can_leave_campus = True
                is_trespassing = False
                holiday_ctx = f" for {fest_title_str}" if fest_title_str else ""
                narrative_directive = (
                    f"Late-night festival hours are extended until 01:00 AM{holiday_ctx}! "
                    "Evening curfews are relaxed while festival crowds and open-air stalls stay lively past midnight."
                )
            else:
                # 20:00 - 07:00
                period_key = "after_hours_restricted"
                period_label = "After-Hours Campus Lockdown & Trespassing (20:00–07:00)"
                school_open = False
                school_status = "restricted_trespassing"
                can_leave_campus = True
                is_trespassing = True
                narrative_directive = (
                    "The entire school campus is CLOSED and RESTRICTED (20:00–07:00). All students and "
                    "teachers have returned home, and all school facilities are locked. Staying at or "
                    "entering the school during these hours is considered TRESPASSING (except the "
                    "Abandoned Old Campus Building, which remains unlocked and unpatrolled 24/7)."
                )
        else:
            # SATURDAY - SUNDAY (WEEKEND)
            if 420 <= safe_min < extra_end:
                period_key = "weekend_daytime"
                period_label = f"Weekend Limited Campus Access (07:00–{extra_end_hhmm})"
                school_open = False
                school_status = "weekend_limited"
                can_leave_campus = True
                is_trespassing = False
                narrative_directive = (
                    "School is closed for the weekend (Saturday/Sunday). Almost all academic facilities "
                    "(Main Academic Wing and Cafeteria) are locked, but limited access to school areas "
                    "is permitted until 20:00: Sports Facilities and Club HQs are open for weekend "
                    "sports training and club meetings, while most students roam the town freely."
                )
            elif cal_ovr.get("extended_curfew_lifted_now"):
                period_key = "festival_extended_night"
                period_label = "Festival Extended Night Hours (Open until 01:00)"
                school_open = True
                school_status = "festival_extended_hours"
                can_leave_campus = True
                is_trespassing = False
                holiday_ctx = f" for {fest_title_str}" if fest_title_str else ""
                narrative_directive = (
                    f"Weekend festival night hours are extended until 01:00 AM{holiday_ctx}! "
                    "Late-night curfews are lifted while celebrations and festival grounds remain open."
                )
            else:
                # 20:00 - 07:00 Weekend Night
                period_key = "after_hours_restricted"
                period_label = "Weekend Night Campus Lockdown & Trespassing (20:00–07:00)"
                school_open = False
                school_status = "restricted_trespassing"
                can_leave_campus = True
                is_trespassing = True
                narrative_directive = (
                    "It is after 20:00 (8:00 PM) on the weekend. All access to the school campus is "
                    "restricted and locked until 07:00 AM; being on campus is considered TRESPASSING "
                    "(except the Abandoned Old Campus Building, which remains unlocked 24/7)."
                )

        if cal_ovr.get("extended_commercial_open_now"):
            comm_status_note = (
                "Festival Late-Night Extension active: commercial shops, food stalls, cafés, "
                "and night-market vendors remain OPEN past midnight until 01:00 AM!"
            )
        elif is_ahs:
            if safe_min >= 1320 or safe_min < 480:
                metro_note = (
                    "Metropolitan retail shops are closed (22:00–08:00), while 24/7 Agency HQ divisions, "
                    "Chinatown Night Market (18:00–03:00), Velvet Mirage Club, Rusty Pipe Bar, Drifter Bazaar, "
                    "and Airport Skyline Lounge remain open. The Theme Park Zone is in its 22:00–08:00 Anomalous Shift!"
                )
            elif 1200 <= safe_min < 1320:
                tp_warn = (
                    " Theme Park gates broadcast final 22:00 closing warnings before the Anomalous Shift begins."
                    if safe_min >= 1290
                    else " Theme Park evening lights remain open until 22:00."
                )
                metro_note = (
                    "Metropolitan shops, cafés, Chinatown Night Market, and nightlife districts are open until 22:00+."
                    + tp_warn
                )
            else:
                metro_note = (
                    "Metropolitan commercial shops, cafés, 24/7 Agency divisions, and the Theme Park (daytime hours) are open (08:00–22:00)."
                    if commercial_venues_open
                    else "Early-morning metropolitan transit and 24/7 convenience stores are open before retail shops open at 08:00."
                )
            comm_status_note = metro_note
        else:
            comm_status_note = (
                "Commercial shops, cafés, restaurants, and arcades are OPEN (08:00–22:00 daily)."
                if commercial_venues_open
                else "Commercial shops, cafés, restaurants, and arcades are CLOSED (open 08:00–22:00 daily; only outdoor streets/parks and the 24-Hour Convenience Store remain open)."
            )

        return {
            "genre_family": genre_family,
            "is_weekend": weekend,
            "day_type": day_type,
            "period_key": period_key,
            "period_label": period_label,
            "school_open": school_open,
            "school_status": school_status,
            "can_leave_campus": can_leave_campus,
            "is_trespassing_on_campus": is_trespassing,
            "commercial_venues_open": commercial_venues_open,
            "commercial_status_note": comm_status_note,
            "wake_minute": profile["wake_minute"],
            "sleep_minute": profile["sleep_minute"],
            "calendar_schedule_overrides": cal_ovr,
            "narrative_directive": f"{narrative_directive} {comm_status_note}",
        }

    # Non-school genres (Urban Fantasy, Slice of Life, Cyberpunk, Sci-Fi, Steampunk, Fantasy, Isekai, Post-Apoc)
    if 420 <= safe_min < 1200:
        period_key = "weekend_daytime" if weekend else "daytime_operations"
        period_label = "Weekend Daytime Activity" if weekend else "Standard Daytime Operations"
        if genre_family == "urban_fantasy":
            if is_ahs and is_adult_ahs and (cal_ovr.get("public_visitor_campus") or (weekend and cal_ovr.get("unlock_campus_weekend"))):
                ahs_campus_note = " (Academy campus grounds are open to public festival visitors today until 20:00.)"
            elif is_ahs and is_adult_ahs:
                ahs_campus_note = " (Academy classes/extracurriculars are active for students until 20:00.)"
            else:
                ahs_campus_note = ""
            narrative_directive = (
                f"Metropolitan daytime operations are active ({'Weekend' if weekend else 'Weekday'}). "
                f"{'Commercial districts, transit hubs, cafés, and agency headquarters are open (Theme Park operates normal family hours).' if commercial_venues_open else 'Early morning transit rush before commercial storefronts open at 08:00; 24/7 Agency HQ and convenience stores are active.'}"
                + ahs_campus_note
            )
        else:
            narrative_directive = (
                f"Daytime operations are active ({'Weekend' if weekend else 'Weekday'}). "
                f"{'Commercial venues and guild halls are open.' if commercial_venues_open else 'Early morning preparation before commercial venues open at 08:00.'}"
            )
    else:
        period_key = "festival_extended_night" if cal_ovr.get("extended_commercial_open_now") else "night_operations"
        period_label = (
            "Festival Extended Night Hours (Open until 01:00)"
            if cal_ovr.get("extended_commercial_open_now")
            else "Nighttime / After-Hours (20:00–07:00)"
        )
        if genre_family == "urban_fantasy":
            ahs_campus_note = (
                " (Academy campus is locked down to students after 20:00, though adult Agency operatives retain clearance.)"
                if (is_ahs and is_adult_ahs)
                else ""
            )
            if cal_ovr.get("extended_commercial_open_now"):
                narrative_directive = (
                    f"Festival Late-Night Hours (open until 01:00 AM) are in effect{f' for {fest_title_str}' if fest_title_str else ''}. "
                    "Commercial storefronts, cafés, night stalls, and festival venues remain OPEN past midnight until 01:00 AM!"
                    + ahs_campus_note
                )
            elif 1200 <= safe_min < 1320:
                closing_warn = (
                    " Theme Park loudspeakers broadcast final 22:00 closing announcements as staff usher late visitors toward the gates before the Anomalous Shift begins!"
                    if safe_min >= 1290
                    else " Theme Park evening lights are still open to the public until 22:00."
                )
                narrative_directive = (
                    "Metropolitan late-evening hours (20:00–22:00) are in effect. Standard commercial storefronts remain open until 22:00, "
                    "while nightlife alleys, 24/7 Agency HQ divisions, and transit corridors are bustling."
                    + closing_warn
                    + ahs_campus_note
                )
            else:
                anomalous_shift_note = (
                    " The Theme Park Zone has entered its 22:00–08:00 Anomalous Shift!"
                    if (safe_min >= 1320 or safe_min < 480)
                    else ""
                )
                narrative_directive = (
                    "Metropolitan nighttime hours are in effect. Standard daytime retail storefronts shutter from 22:00–08:00, "
                    "while 24/7 Agency HQ operations, metro transit, nightlife districts, and emergency hospitals remain open."
                    + anomalous_shift_note
                    + ahs_campus_note
                )
        else:
            if cal_ovr.get("extended_commercial_open_now"):
                narrative_directive = (
                    f"Festival Late-Night Hours (open until 01:00 AM) are active{f' for {fest_title_str}' if fest_title_str else ''}: "
                    "market stalls, shops, taverns, and lantern plazas stay open past midnight until 01:00 AM."
                )
            else:
                narrative_directive = (
                    "Nighttime hours are in effect. "
                    + ("24/7 neon nightlife and street markets remain active." if genre_family == "cyberpunk" else "Standard daytime shops are shuttered for the night (08:00–22:00 daily), while taverns, inns, and outdoor districts remain accessible.")
                )

    return {
        "genre_family": genre_family,
        "is_weekend": weekend,
        "day_type": day_type,
        "period_key": period_key,
        "period_label": period_label,
        "school_open": False,
        "school_status": "n/a",
        "can_leave_campus": True,
        "is_trespassing_on_campus": False,
        "commercial_venues_open": commercial_venues_open,
        "commercial_status_note": (
            "Commercial venues and festival stalls remain OPEN until 01:00 AM."
            if cal_ovr.get("extended_commercial_open_now")
            else (
                f"Commercial venues open ({_fmt_hhmm(comm_open)}–{_fmt_hhmm(comm_close)})."
                if commercial_venues_open
                else f"Commercial venues closed ({_fmt_hhmm(comm_close)}–{_fmt_hhmm(comm_open)})."
            )
        ),
        "wake_minute": profile["wake_minute"],
        "sleep_minute": profile["sleep_minute"],
        "calendar_schedule_overrides": cal_ovr,
        "narrative_directive": narrative_directive,
    }


def _node_is_anomalous_flag(node: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(node, dict):
        return False
    if node.get("is_anomalous"):
        return True
    raw_st = str(node.get("state_json") or "").lower()
    return '"is_anomalous": true' in raw_st or '"is_anomalous":true' in raw_st


def evaluate_world_schedule_node_access(
    node: Dict[str, Any],
    parent_node: Optional[Dict[str, Any]] = None,
    scen_key: str = "high_school_drama",
    current_day: int = 1,
    current_minute: int = 480,
    session_id: int = 0,
    session: Optional[Dict[str, Any]] = None,
    *,
    graph_view: Any = None,
    nodes_by_id: Optional[Mapping[str, Any]] = None,
    calendar_ctx: Any = None,
    active_events: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Evaluates dynamic world-schedule facility locks for a node at (current_day, current_minute).
    Returns:
      - schedule_locked (bool)
      - is_trespassing (bool)
      - force_open (bool)
      - badge_override (str)
      - curfew_label (str)
      - reason_code (str)
      - reason_label (str)
    """
    if not isinstance(node, dict):
        return {"schedule_locked": False, "is_trespassing": False, "force_open": False}

    safe_min = int(current_minute or 0) % 1440
    weekend = is_weekend(current_day)
    n_id = str(node.get("node_id") or "").lower()
    n_name = str(node.get("name") or "").lower()
    n_type = str(node.get("node_type") or "").upper()
    n_cat = str(node.get("category") or "").lower()
    p_id = str((parent_node or {}).get("node_id") or node.get("parent_id") or "").lower()
    p_name = str((parent_node or {}).get("name") or "").lower()
    combined = f"{n_id} {n_name} {p_id} {p_name}"

    genre_family = resolve_genre_schedule_key(scen_key)
    if calendar_ctx is not None:
        _ctx_stasis = bool(getattr(calendar_ctx, "is_temporal_stasis", False))
        _ctx_is_adult = bool(getattr(calendar_ctx, "is_adult_ahs", False))
        _ctx_fb_ovr = ((getattr(calendar_ctx, "festival_bundle", {}) or {}).get("schedule_overrides") or {}) if not _ctx_stasis else {}
        _ctx_perm_break = False if (_ctx_stasis or _ctx_is_adult) else _get_session_permanent_school_break(session_id, session)
        _ctx_scars = () if (_ctx_stasis or _ctx_is_adult) else _get_session_active_scar_keys(
            session_id,
            session,
            active_events=(active_events if active_events is not None else getattr(calendar_ctx, "active_events", None)),
        )
        _ctx_suspend = False if _ctx_stasis else ((bool(getattr(calendar_ctx, "campus_classes_suspended", False)) or _ctx_perm_break) and not _ctx_is_adult)
        _ctx_school_flags = resolve_school_schedule_flags(
            minute=safe_min,
            is_weekday=not weekend,
            permanent_school_break=_ctx_suspend,
            active_scars=_ctx_scars,
            is_adult_ahs=_ctx_is_adult,
        )
        cal_ovr = {
            "is_adult_ahs": _ctx_is_adult,
            "is_temporal_stasis": _ctx_stasis,
            "season": "" if _ctx_stasis else str(getattr(calendar_ctx, "season", "") or (getattr(calendar_ctx, "calendar_date", {}) or {}).get("season") or "spring").strip().lower(),
            "sunrise_minute": 360 if _ctx_stasis else int(getattr(calendar_ctx, "sunrise_minute", 360) if getattr(calendar_ctx, "sunrise_minute", -1) >= 0 else 360),
            "sunset_minute": 1110 if _ctx_stasis else int(getattr(calendar_ctx, "sunset_minute", 1110) if getattr(calendar_ctx, "sunset_minute", -1) >= 0 else 1110),
            "suspend_school_classes": _ctx_suspend,
            "unlock_campus_weekend": False if _ctx_stasis else bool(getattr(calendar_ctx, "unlock_campus_weekend", False)),
            "public_visitor_campus": False if _ctx_stasis else bool(_ctx_fb_ovr.get("public_visitor_campus", False)),
            "extended_hours_until_minute": 0 if _ctx_stasis else int(getattr(calendar_ctx, "extended_hours_until_minute", 0) or 0),
            "extended_hours_active_now": False if _ctx_stasis else bool(getattr(calendar_ctx, "extended_hours_active_now", False)),
            "extended_commercial_open_now": False if _ctx_stasis else bool(getattr(calendar_ctx, "extended_commercial_open_now", False)),
            "extended_curfew_lifted_now": False if _ctx_stasis else bool(getattr(calendar_ctx, "extended_curfew_lifted_now", False)),
            "post_midnight_extended": False if _ctx_stasis else bool(getattr(calendar_ctx, "post_midnight_extended", False)),
            "festival_titles": [] if _ctx_stasis else list(getattr(calendar_ctx, "festival_titles", ()) or ()),
            "permanent_school_break": _ctx_perm_break,
            "extracurricular_end_min": int(_ctx_school_flags["extracurricular_end_min"]),
            "campus_gates_locked": bool(_ctx_school_flags["campus_gates_locked"]),
            "clubrooms_locked": bool(_ctx_school_flags["clubrooms_locked"]),
            "club_lockout_active": bool(_ctx_school_flags["club_lockout_active"]),
            "morale_slump_active": bool(_ctx_school_flags["morale_slump_active"]),
            "heritage_closure_active": bool(_ctx_school_flags["heritage_closure_active"]),
            "active_scars": list(_ctx_scars),
        }
    else:
        cal_ovr = resolve_calendar_schedule_overrides(
            scen_key=scen_key,
            current_day=current_day,
            current_minute=safe_min,
            session=session,
            session_id=session_id,
            graph_view=graph_view,
            nodes_by_id=nodes_by_id,
            active_events=active_events,
        )
    is_stasis = bool(cal_ovr.get("is_temporal_stasis"))
    eff_season = "" if is_stasis else str(cal_ovr.get("season") or "spring").strip().lower()
    eff_sunset_min = int(1110 if cal_ovr.get("sunset_minute") is None else cal_ovr.get("sunset_minute"))

    # 0. Special Rule: Theme Park & Amusement Resort (`zone_theme_park`) closes at 22:00 (10:00 PM)
    # and manifests its anomalous state from 22:00 (1320) until it reopens at 08:00 AM (480).
    if (genre_family == "urban_fantasy" or "anomalous" in str(scen_key or "").lower()) and any(k in combined for k in ("zone_theme_park", "loc_theme_park", "theme park", "amusement resort", "loc_tp_")):
        if safe_min >= 1320 or safe_min < 480:
            return {
                "schedule_locked": False,
                "is_trespassing": True,
                "force_open": False,
                "badge_override": "Anomalous Shift (22:00–08:00)",
                "curfew_label": "22:00–08:00",
                "reason_code": "theme_park_anomalous_shift",
                "reason_label": "Theme Park Closed to Public — Anomalous Nighttime Manifestation Active (22:00–08:00)",
            }
        return {
            "schedule_locked": False,
            "is_trespassing": False,
            "force_open": True,
            "badge_override": "Open (08:00–22:00)",
            "curfew_label": "",
            "reason_code": "",
            "reason_label": "",
        }

    # 0b. NSFW Secret Society HQ (`loc_nsfw_faction_hq` / `Velvet Basement Salon`):
    # Located inside Abandoned School Building so it has no 20:00 campus curfew,
    # while preserving its `restricted` speakeasy access tier (not force_open).
    if is_nsfw_faction_hq_node(node, parent_node):
        return {
            "schedule_locked": False,
            "is_trespassing": False,
            "force_open": False,
            "badge_override": "",
            "curfew_label": "",
            "reason_code": "",
            "reason_label": "",
        }

    # 1. Special Rule: Abandoned School Building (`zone_abandoned_school`) is ALWAYS accessible 24/7
    if is_abandoned_school_node(node, parent_node):
        return {
            "schedule_locked": False,
            "is_trespassing": False,
            "force_open": True,
            "badge_override": "Open",
            "curfew_label": "",
            "reason_code": "",
            "reason_label": "",
        }

    # 2. District / Zone nodes remain open 24/7 (unless it's a school zone after 20:00)
    if n_type == "ZONE" and n_cat != "academic":
        return {"schedule_locked": False, "is_trespassing": False, "force_open": False}

    # 2b. Condemned/anomalous commercial, civic & public sites remain enterable 24/7
    # (Theme Park night shift handled in Rule 0; HQs & academic breaches gated in later rules)
    _is_hq_node = any(hq in combined for hq in ("loc_cult_", "sub_cult_", "loc_clandestine_", "sub_synd_", "loc_hq_", "loc_private_hq_", "loc_et_"))
    if n_cat in ("commercial", "civic", "public", "") and not _is_hq_node and (
        _node_is_anomalous_flag(node) or _node_is_anomalous_flag(parent_node) or any(
            k in combined
            for k in (
                "loc_endless_dept_store",
                "loc_static_cinema",
                "loc_ct_blood_jade_vault",
                "loc_crimson_auction_house",
                "loc_ct_paper_opera",
                "loc_drydock_shipyard",
            )
        )
    ):
        return {
            "schedule_locked": False,
            "is_trespassing": False,
            "force_open": False,
            "clear_curfew": True,
            "badge_override": "Open (Anomalous Site)",
        }

    # 2c. Seasonal Venues (Winter Off-Season soft-shutters & quiet enterable outdoors; no-op in stasis)
    if not is_stasis and eff_season == "winter":
        eff_ws_lang = (
            str(
                getattr(calendar_ctx, "lang", None)
                or (session.get("language") if isinstance(session, Mapping) else None)
                or "en"
            ).strip()
            or "en"
        )
        is_winter_shuttered_seaside = (
            n_id == "loc_seaside_cafe"
            or p_id == "loc_seaside_cafe"
            or any(k in combined for k in ("seaside beach shack", "seaside cafe", "seaside café"))
        )
        if is_winter_shuttered_seaside:
            return {
                "schedule_locked": True,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": get_calendar_c2_label("winter_off_season_closed_badge", language=eff_ws_lang),
                "curfew_label": get_calendar_c2_label("winter_off_season_label", language=eff_ws_lang),
                "reason_code": "seasonal_closed",
                "reason_label": get_calendar_c2_label("winter_off_season_seaside_reason", language=eff_ws_lang),
            }
        is_winter_shuttered_pool = (
            n_id == "loc_pool"
            or p_id == "loc_pool"
            or "swimming pool" in combined
        )
        if is_winter_shuttered_pool:
            return {
                "schedule_locked": True,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": get_calendar_c2_label("winter_off_season_closed_badge", language=eff_ws_lang),
                "curfew_label": get_calendar_c2_label("winter_off_season_label", language=eff_ws_lang),
                "reason_code": "seasonal_closed",
                "reason_label": get_calendar_c2_label("winter_off_season_pool_reason", language=eff_ws_lang),
            }
        if n_id in ("loc_sandy_beach", "loc_campsite", "loc_picnic_pavilions") or p_id in ("loc_sandy_beach", "loc_campsite", "loc_picnic_pavilions"):
            return {
                "schedule_locked": False,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": get_calendar_c2_label("winter_off_season_quiet_badge", language=eff_ws_lang),
                "curfew_label": "",
                "reason_code": "seasonal_off_season_quiet",
                "reason_label": get_calendar_c2_label("winter_off_season_quiet_reason", language=eff_ws_lang),
            }

    # 3. Commercial Venues: Cafes, stores, restaurants, arcades, karaoke, and specialty nightlife
    if n_cat == "commercial" or n_id in ("loc_seaside_cafe", "loc_night_market") or p_id in ("loc_seaside_cafe", "loc_night_market"):

        # Explicit 24-hour facilities (Convenience Store, City Square, Love Hotel, Skyline Lounge, Kōban Police Box, etc.) stay open 24/7
        is_explicit_24h = any(
            k in combined for k in (
                "convenience_store", "convenience store", "24-hour", "24h",
                "transit_plaza", "loc_city_square", "city square",
                "loc_love_hotel", "love hotel", "mirage boutique love hotel", "touchscreen check-in",
                "loc_ap_skyline_lounge", "skyline lounge",
                "bus_shelter", "bus terminal", "koban", "kōban",
                "police box", "shopping_crosswalk", "pedestrian crosswalk",
                "sub_square_fountain", "sub_square_underpass",
            )
        )
        if is_explicit_24h:
            return {"schedule_locked": False, "is_trespassing": False, "force_open": True, "badge_override": "Open (24/7)"}

        # Custom High School Downtown venue operating windows:
        # 3a. Chinatown Night Market (`loc_ct_night_market`): 18:00 (1080) to 03:00 (180)
        if any(k in combined for k in ("loc_ct_night_market", "chinatown night market")):
            if safe_min >= 1080 or safe_min < 180:
                return {"schedule_locked": False, "is_trespassing": False, "force_open": True, "badge_override": "Open (18:00–03:00)"}
            return {
                "schedule_locked": True,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": "Closed (Open 18:00–03:00)",
                "curfew_label": "03:00–18:00",
                "reason_code": "commercial_closed",
                "reason_label": "Chinatown Night Market Closed (Open 18:00–03:00 Nightly)",
            }

        # 3a-hs. Lantern Night Market & Bazaar (`loc_night_market`): 18:00 (1080) to 22:00 (1320), Summer 23:00 (1380), or 01:00 on festival nights
        if any(k in combined for k in ("loc_night_market", "lantern night market", "night market & bazaar")):
            nm_close = 1380 if (not is_stasis and eff_season == "summer") else 1320
            nm_close_lbl = _fmt_hhmm(nm_close)
            if 1080 <= safe_min < nm_close or cal_ovr.get("extended_commercial_open_now"):
                return {
                    "schedule_locked": False,
                    "is_trespassing": False,
                    "force_open": True,
                    "badge_override": "Open (Festival Hours until 01:00)" if cal_ovr.get("extended_commercial_open_now") else f"Open (18:00–{nm_close_lbl})",
                }
            return {
                "schedule_locked": True,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": f"Closed (Open 18:00–{nm_close_lbl})",
                "curfew_label": f"{nm_close_lbl}–18:00",
                "reason_code": "commercial_closed",
                "reason_label": f"Lantern Night Market Closed (Open 18:00–{nm_close_lbl} Daily)",
            }

        # 3a-seaside. Seaside Beach Shack (`loc_seaside_cafe`): Summer extended until 23:00 (1380), or 01:00 on festival nights
        if n_id == "loc_seaside_cafe" or p_id == "loc_seaside_cafe" or any(k in combined for k in ("seaside beach shack", "seaside cafe", "seaside café")):
            if cal_ovr.get("extended_commercial_open_now"):
                return {
                    "schedule_locked": False,
                    "is_trespassing": False,
                    "force_open": True,
                    "badge_override": "Open (Festival Hours until 01:00)",
                }
            sc_open = 480
            sc_close = 1380 if (not is_stasis and eff_season == "summer") else 1320
            sc_close_lbl = _fmt_hhmm(sc_close)
            if sc_open <= safe_min < sc_close:
                return {
                    "schedule_locked": False,
                    "is_trespassing": False,
                    "force_open": False,
                    "badge_override": f"Open (08:00–{sc_close_lbl})" if sc_close == 1380 else "",
                }
            return {
                "schedule_locked": True,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": f"Closed ({sc_close_lbl}–08:00)",
                "curfew_label": f"{sc_close_lbl}–08:00",
                "reason_code": "commercial_closed",
                "reason_label": f"Seaside Beach Shack Closed (Open 08:00–{sc_close_lbl} Daily)",
            }

        # 3b. Neon Pulse Nightclub (`loc_nightclub`): 18:00 (1080) to 02:00 (120)
        if any(k in combined for k in ("loc_nightclub", "neon pulse nightclub")):
            if safe_min >= 1080 or safe_min < 120:
                return {"schedule_locked": False, "is_trespassing": False, "force_open": True, "badge_override": "Open (18:00–02:00)"}
            return {
                "schedule_locked": True,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": "Closed (Open 18:00–02:00)",
                "curfew_label": "02:00–18:00",
                "reason_code": "commercial_closed",
                "reason_label": "Nightclub Closed (Open 18:00–02:00 Nightly)",
            }

        # 3c. Velvet Curtain Adult Boutique (`loc_adult_store`): 12:00 (720) to 00:00 (1440), or 01:00 on festival nights
        if any(k in combined for k in ("loc_adult_store", "velvet curtain adult boutique")):
            if 720 <= safe_min < 1440 or cal_ovr.get("extended_commercial_open_now"):
                return {
                    "schedule_locked": False,
                    "is_trespassing": False,
                    "force_open": True,
                    "badge_override": "Open (Festival Hours until 01:00)" if cal_ovr.get("extended_commercial_open_now") else "Open (12:00–00:00)",
                }
            return {
                "schedule_locked": True,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": "Closed (Open 12:00–00:00)",
                "curfew_label": "00:00–12:00",
                "reason_code": "commercial_closed",
                "reason_label": "Adult Boutique Closed (Open 12:00–00:00 Daily)",
            }

        # 3d. Luxury Designer Boutique (`loc_brand_clothing_store`): 10:00 (600) to 22:00 (1320), or 01:00 on festival nights
        if any(k in combined for k in ("loc_brand_clothing_store", "luxury designer boutique")):
            if cal_ovr.get("extended_commercial_open_now"):
                return {"schedule_locked": False, "is_trespassing": False, "force_open": True, "badge_override": "Open (Festival Hours until 01:00)"}
            if 600 <= safe_min < 1320:
                return {"schedule_locked": False, "is_trespassing": False, "force_open": False, "badge_override": "Open (10:00–22:00)"}
            return {
                "schedule_locked": True,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": "Closed (Open 10:00–22:00)",
                "curfew_label": "22:00–10:00",
                "reason_code": "commercial_closed",
                "reason_label": "Luxury Designer Boutique Closed (Open 10:00–22:00 Daily)",
            }

        # Urban Fantasy / Cyberpunk dedicated late-night & nocturnal venues stay open after 22:00
        if (genre_family in ("urban_fantasy", "cyberpunk") or "anomalous" in str(scen_key or "").lower()) and any(
            k in combined for k in (
                "late-night", "izakaya", "jazz", "cocktail", "red-lantern",
                "black market", "masquerade auction", "sky-high penthouse", "fight pit",
                "loc_velvet_mirage_club", "velvet mirage",
                "loc_rusty_pipe_bar", "rusty pipe",
                "loc_uc_drifter_bazaar", "drifter bazaar",
            )
        ):
            return {"schedule_locked": False, "is_trespassing": False, "force_open": True, "badge_override": "Open (Late-Night)"}

        is_outdoor_street = any(k in combined for k in (
            "street", "plaza", "avenue", "promenade", "alley", "district", "city square", "underpass"
        )) and not any(v in combined for v in ("cafe", "café", "arcade", "bookstore", "boutique", "emporium", "shop", "store", "karaoke", "ramen", "restaurant", "diner", "bazaar", "nightclub"))
        if is_outdoor_street:
            return {"schedule_locked": False, "is_trespassing": False, "force_open": True, "badge_override": "Open (24/7)"}

        # Dark Fantasy / Nuclear Post-Apocalypse: taverns, inns, and saloons stay accessible past dusk curfew
        if genre_family in ("dark_fantasy", "nuclear_post_apocalypse") and _TAVERN_INN_RE.search(combined):
            return {
                "schedule_locked": False,
                "is_trespassing": False,
                "force_open": True,
                "badge_override": "Open (Tavern/Inn)",
            }

        # Standard commercial operating hours: 08:00 (480) to 22:00 (1320), extended to 01:00 on festival nights
        if cal_ovr.get("extended_commercial_open_now"):
            return {
                "schedule_locked": False,
                "is_trespassing": False,
                "force_open": True,
                "badge_override": "Open (Festival Hours until 01:00)",
            }
        profile = get_scenario_schedule_profile(scen_key)
        c_open = int(profile.get("commercial_open_min", 480))
        c_close = int(profile.get("commercial_close_min", 1320))
        if genre_family in ("dark_fantasy", "nuclear_post_apocalypse") and not is_stasis:
            c_close = min(1440, eff_sunset_min + 60)
        if c_open < c_close and (safe_min < c_open or safe_min >= c_close):
            open_hhmm = _fmt_hhmm(c_open)
            close_hhmm = _fmt_hhmm(c_close)
            return {
                "schedule_locked": True,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": f"Closed ({close_hhmm}–{open_hhmm})",
                "curfew_label": f"{close_hhmm}–{open_hhmm}",
                "reason_code": "commercial_closed",
                "reason_label": f"Commercial Venue Closed (Open {open_hhmm}–{close_hhmm} Daily)",
            }
        return {"schedule_locked": False, "is_trespassing": False, "force_open": False}

    # 4. High School Academic / Campus Facilities
    if n_cat == "academic" and is_high_school_setting(scen_key):
        # 4.0a University campus facilities remain open 24/7
        if is_university_node_or_location(node, parent_node):
            return {
                "schedule_locked": False,
                "is_trespassing": False,
                "force_open": False,
                "clear_curfew": True,
            }

        # 4.0b Adult Special Agents in Anomalous High School are exempt from student curfews & weekend closures
        from mechanics.characters.rosters.origin_mode import is_adult_ahs_operative_fail_closed
        if is_adult_ahs_operative_fail_closed(session, session_id=session_id, scen_key=scen_key):
            return {
                "schedule_locked": False,
                "is_trespassing": False,
                "force_open": False,
                "clear_curfew": True,
            }

        # 4.0c Loc 13th Stairwell active nocturnal anomaly breach window (20:00-06:00)
        if any(k in combined for k in ("loc_13th_stairwell", "sub_4th_floor_landing", "sub_mirror_washroom", "sub_13th_step")) and (safe_min >= 1200 or safe_min < 360):
            # If the anomaly site was pacified or an incursion explicitly targeting this stairwell was resolved, re-engage curfew.
            sess_obj = session if isinstance(session, dict) else {}
            if not sess_obj and session_id:
                try:
                    import db as _db
                    sess_obj = _db.get_session(int(session_id)) or {}
                except Exception:
                    sess_obj = {}
            stair_pacified = False
            if session_id:
                try:
                    from mechanics.world.anomalies.sites.catalog import is_site_pacified
                    stair_pacified = bool(is_site_pacified(int(session_id), site_id="loc_13th_stairwell", node_id=n_id))
                except Exception:
                    stair_pacified = False
            incursions = sess_obj.get("daily_incursions") or []
            stair_inc_ids = {"loc_13th_stairwell", "sub_4th_floor_landing", "sub_mirror_washroom", "sub_13th_step"}
            stair_incs = [
                inc for inc in incursions
                if isinstance(inc, dict) and str(inc.get("node_id") or "").lower() in stair_inc_ids
            ]
            only_resolved_breach = bool(stair_incs) and all(bool(inc.get("resolved")) for inc in stair_incs)
            if not stair_pacified and not only_resolved_breach:
                return {
                    "schedule_locked": False,
                    "is_trespassing": False,
                    "force_open": False,
                    "clear_curfew": True,
                    "badge_override": "Anomalous Breach (Unlocked)",
                    "curfew_label": "20:00–06:00",
                    "reason_code": "after_hours_anomaly_breach",
                    "reason_label": "Resonance Breach Entry (Active After-Hours Anomaly 20:00–06:00)",
                }

        _inner_restricted_markers = (
            "chemical_closet",
            "chemical storage",
            "council_archives",
            "archive files",
            "soundproof_closet",
            "loc_staff_room",
            "staff room",
            "teachers' staff",
            "teacher's desk",
            "print room",
            "loc_rooftop",
            "school rooftop",
        )

        extra_end = int(cal_ovr.get("extracurricular_end_min") or 1200)
        extra_end_hhmm = _fmt_hhmm(extra_end)

        # 4.0d Active Campus Scar Closures (Morale Slump athletic lock / Heritage Closure old wing & archive lock)
        if cal_ovr.get("heritage_closure_active") and any(hm in combined for hm in _HS_HERITAGE_LOCKOUT_MARKERS):
            return {
                "schedule_locked": True,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": "Locked (Heritage Closure)",
                "curfew_label": "Heritage Closure",
                "reason_code": "heritage_closure",
                "reason_label": "Heritage Wing & Archive Sealed Until Next Academic Year",
            }
        if cal_ovr.get("morale_slump_active") and any(am in combined for am in _HS_ATHLETIC_LOCKOUT_MARKERS):
            return {
                "schedule_locked": True,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": "Locked (Morale Slump)",
                "curfew_label": "Facility Closed",
                "reason_code": "morale_slump",
                "reason_label": "Athletic Facilities Closed Due to Campus Morale Slump",
            }

        # 4a. After-Hours Campus Lockdown & Trespassing: 20:00 (1200) [or 17:00 (1020) under hs_scar_early_curfew] to 07:00 (420)
        if safe_min >= extra_end or safe_min < 420:
            if cal_ovr.get("extended_curfew_lifted_now"):
                if any(k in combined for k in _inner_restricted_markers):
                    return {
                        "schedule_locked": True,
                        "is_trespassing": False,
                        "force_open": False,
                        "badge_override": "Locked (Restricted)",
                        "curfew_label": "Restricted Faculty/Closet Room",
                        "reason_code": "restricted",
                        "reason_label": "Inner security and faculty rooms remain locked during festival hours.",
                    }
                return {
                    "schedule_locked": False,
                    "is_trespassing": False,
                    "force_open": True,
                    "clear_curfew": True,
                    "badge_override": "Open (Festival Night until 01:00)",
                }
            return {
                "schedule_locked": True,
                "is_trespassing": True,
                "force_open": False,
                "badge_override": f"Curfew / Trespassing ({extra_end_hhmm}–07:00)",
                "curfew_label": f"{extra_end_hhmm}–07:00",
                "reason_code": "curfew",
                "reason_label": f"After-Hours Campus Lockdown & Trespassing ({extra_end_hhmm}–07:00)",
            }

        # 4b. Weekend Daytime (07:00–20:00), Campus Festival Day (public_visitor_campus), OR School Break Weekday
        is_campus_festival_open = bool(
            (weekend and cal_ovr.get("unlock_campus_weekend"))
            or (not weekend and cal_ovr.get("public_visitor_campus"))
        )
        is_break_weekday = (not weekend) and bool(cal_ovr.get("suspend_school_classes")) and not is_campus_festival_open
        if weekend or is_break_weekday or is_campus_festival_open:
            if (weekend or is_break_weekday) and cal_ovr.get("club_lockout_active") and any(cm in combined for cm in _HS_CLUBROOM_LOCKOUT_MARKERS):
                return {
                    "schedule_locked": True,
                    "is_trespassing": False,
                    "force_open": False,
                    "badge_override": "Locked (Club Lockout)",
                    "curfew_label": "Club Lockout",
                    "reason_code": "club_lockout",
                    "reason_label": "Clubrooms Locked by Administrative Lockout (Weekends & School Breaks)",
                }
            if is_campus_festival_open:
                if any(k in combined for k in _inner_restricted_markers):
                    return {
                        "schedule_locked": True,
                        "is_trespassing": False,
                        "force_open": False,
                        "badge_override": "Locked (Restricted)",
                        "curfew_label": "Restricted Faculty/Closet Room",
                        "reason_code": "restricted",
                        "reason_label": "Inner security and faculty closets remain locked during Campus Festival.",
                    }
                return {
                    "schedule_locked": False,
                    "is_trespassing": False,
                    "force_open": True,
                    "clear_curfew": True,
                    "badge_override": "Open (Campus Festival 07:00–20:00)",
                }

            # Campus Dining Hall / Cafeteria is explicitly closed on weekends & school breaks
            if n_id == "loc_cafeteria" or "dining hall" in n_name or "cafeteria" in n_name:
                return {
                    "schedule_locked": True,
                    "is_trespassing": False,
                    "force_open": False,
                    "badge_override": "Locked (School Break)" if is_break_weekday else "Locked (Weekend)",
                    "curfew_label": "School Break" if is_break_weekday else "Weekend Closure",
                    "reason_code": "school_break_closed" if is_break_weekday else "weekend_closed",
                    "reason_label": (
                        "Classes Suspended for School Break (Sports Facilities & Club HQs Open)"
                        if is_break_weekday
                        else "School Closed for Weekend (Only Sports Facilities & Club HQs Open)"
                    ),
                }

            # Open on weekends / school breaks: Sports Facilities, Club HQs / Cultural Arts, Courtyard, Main Gates, and Discreet Sheds/Booths
            weekend_open_markers = (
                "zone_school_athletics", "zone_school_arts",
                "bld_school_athletics", "loc_school_athletics", "wing_athletics_aquatics", "bld_school_arts", "bld_school_commons",
                "loc_gymnasium", "main gymnasium", "basketball", "bleachers", "locker",
                "loc_male_shower_room", "loc_female_shower_room", "shower room",
                "loc_sports_field", "athletic track", "stadium field", "running track", "dugout",
                "loc_pool", "swimming pool", "diving", "poolside",
                "loc_martial_arts_dojo", "martial arts dojo", "tatami", "shinai",
                "loc_behind_gym_sheds", "behind gym",
                "loc_sports_equipment_shed", "equipment shed",
                "loc_student_council", "student council",
                "loc_auditorium_stage", "loc_auditorium", "auditorium", "backstage",
                "loc_old_east_music_room", "loc_old_music_room", "music room", "piano",
                "loc_fine_arts_studio", "loc_art_studio", "fine arts", "easel", "pottery",
                "loc_broadcasting_room", "loc_broadcast_room", "broadcasting", "media",
                "loc_clubroom_corridor", "loc_clubroom_wing", "clubroom",
                "loc_backstage_loft", "loc_backstage_prop_loft", "backstage prop loft", "prop loft",
                "loc_soundproof_practice_booth", "practice booth",
                "loc_school_gate", "school main gates", "front gate", "bike racks", "notice board",
                "loc_courtyard", "central courtyard", "fountain", "cherry tree",
                "loc_vending_pavilion", "loc_vending_alcove", "vending machine",
                "loc_greenhouse", "botanical glasshouse", "greenhouse",
                "loc_gardening_shed", "gardening shed",
                "loc_janitor_alcove", "utility alcove",
                "loc_student_council_facility", "loc_drama_club_facility", "loc_sports_club_facility",
                "loc_nsfw_club_facility", "loc_stuco_", "loc_drama_", "loc_athletics_",
                "loc_gaming_clubroom", "esports & gaming", "loc_old_storage_3b", "old storage room 3-b",
                "loc_delinquent_boiler_den", "boiler-room den",
            )
            # Restricted sub-rooms inside club wing still keep their own lock (e.g. Council Archives & Safe)
            if any(r in combined for r in ("council_archives", "archive files & safe", "soundproof_closet")):
                return {"schedule_locked": False, "is_trespassing": False, "force_open": False}

            if any(m in combined for m in weekend_open_markers):
                return {"schedule_locked": False, "is_trespassing": False, "force_open": False}

            # All other school facilities (Main Academic Wing: Classrooms, Infirmary, Library,
            # Science Lab, Staff Room, Rooftop, Entrance Foyer, Hallways, and Cafeteria) are locked on weekends / breaks
            return {
                "schedule_locked": True,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": "Locked (School Break)" if is_break_weekday else "Locked (Weekend)",
                "curfew_label": "School Break" if is_break_weekday else "Weekend Closure",
                "reason_code": "school_break_closed" if is_break_weekday else "weekend_closed",
                "reason_label": (
                    "Classes Suspended for School Break (Sports Facilities & Club HQs Open)"
                    if is_break_weekday
                    else "School Closed for Weekend (Only Sports Facilities & Club HQs Open)"
                ),
            }

        # 4c. Weekday Extracurricular Period (15:00–20:00 [or 17:00 under hs_scar_early_curfew] on Monday–Friday)
        if 900 <= safe_min < extra_end:
            # Campus discreet rooms (`loc_empty_class`, `loc_under_stairwell`, etc.) remain open until 20:00.
            # Hazardous/staff rooms locked during extracurriculars:
            # School Rooftop, Chemical Storage Closet, and Staff Room & School Infirmary after 17:00 (1020)
            is_rooftop = any(k in combined for k in ("loc_rooftop", "school rooftop"))
            is_chem_closet = any(k in combined for k in ("chemical_closet", "chemical storage"))
            is_staff_room = any(k in combined for k in ("loc_staff_room", "staff room", "teachers' staff"))
            is_infirmary = any(k in combined for k in ("loc_school_infirmary", "school infirmary"))
            is_staff_or_nurse_late = (is_staff_room or is_infirmary) and safe_min >= 1020

            if is_rooftop or is_chem_closet or is_staff_or_nurse_late:
                return {
                    "schedule_locked": True,
                    "is_trespassing": False,
                    "force_open": False,
                    "badge_override": "Locked (After 17:00)" if is_staff_or_nurse_late else "Locked (After-School)",
                    "curfew_label": "17:00–07:00" if is_staff_or_nurse_late else "15:00–07:00",
                    "reason_code": "restricted",
                    "reason_label": (
                        "Locked After Faculty & Nurse Departure (17:00–07:00)"
                        if is_staff_or_nurse_late
                        else "Locked During Extracurricular Hours (15:00–20:00)"
                    ),
                }

        # 4d. Weekday Open School Hours (07:00–15:00 on Monday–Friday):
        # General academic facilities and campus wings are unlocked, except inner security/restricted
        # rooms (Chemical Closet, Council Archives, Soundproof Closet, Staff Room, and locked School Rooftop).
        if 420 <= safe_min < 900:
            is_inner_restricted = any(k in combined for k in (
                "chemical_closet", "chemical storage",
                "council_archives", "archive files",
                "soundproof_closet",
                "loc_staff_room", "staff room", "teachers' staff", "teacher's desk", "print room",
                "loc_rooftop", "school rooftop",
            ))
            if not is_inner_restricted:
                return {
                    "schedule_locked": False,
                    "is_trespassing": False,
                    "force_open": True,
                    "badge_override": "Open",
                }

    if n_id in ("loc_et_fox_torii_tunnel", "loc_bunian_threshold_glade"):
        from mechanics.world.locations.spirit_realm.folklore_veil import is_twilight_veil_thinning

        if is_twilight_veil_thinning(safe_min, season=(eff_season if not is_stasis else None)):
            return {
                "schedule_locked": False,
                "is_trespassing": False,
                "force_open": False,
                "badge_override": "Twilight Veil Thinning",
                "reason_code": "twilight_veil_thinning",
            }

    return {"schedule_locked": False, "is_trespassing": False, "force_open": False}
