"""
Anchor-node schedule system for closed-world NPCs, rotating roamers,
staff shift/rest-day cadence, and residential fog-of-war abstraction.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Tuple

import db
from ..locations.residence_fog import (
    SHARED_ABSTRACT_RESIDENCE_NODE,
    can_materialize_npc_residence,
)
from .calendar_schedule_ctx import (
    get_npc_morning_after_wake_shift,
    is_summer_season,
    is_winter_season,
    resolve_npc_calendar_redirect,
    resolve_winter_coastal_pivot_node,
)
from .schedule_blocks import get_detailed_npc_time_phase, get_time_block_key
from .world_schedule import (
    is_campus_node_or_location,
    is_high_school_setting,
    is_household_meal_minute,
    is_weekend,
    resolve_player_house_family_room,
)


SHIFT_PROFILES: Dict[str, Dict[str, Any]] = {
    "day": {
        "work_windows": [(480, 1080)],       # 08:00 - 18:00
        "hangout_windows": [(1080, 1260)],   # 18:00 - 21:00
        "sleep_windows": [(1260, 1440), (0, 480)],
        "supports_rest_day": True,
        "weekday_only": False,
    },
    "evening": {
        "work_windows": [(840, 1380)],       # 14:00 - 23:00
        "hangout_windows": [(540, 840)],     # 09:00 - 14:00
        "sleep_windows": [(1380, 1440), (0, 540)],
        "supports_rest_day": True,
        "weekday_only": False,
    },
    "night": {
        "work_windows": [(1200, 1440), (0, 300)],  # 20:00 - 05:00
        "hangout_windows": [(840, 1200)],          # 14:00 - 20:00
        "sleep_windows": [(300, 840)],             # 05:00 - 14:00
        "supports_rest_day": True,
        "weekday_only": False,
    },
    "student": {
        "work_windows": [(480, 930)],        # 08:00 - 15:30 weekdays
        "hangout_windows": [(930, 1260)],    # 15:30 - 21:00 (all day weekends)
        "sleep_windows": [(1260, 1440), (0, 480)],
        "supports_rest_day": False,
        "weekday_only": True,
    },
    "rotating": {
        "work_windows": [(420, 660), (960, 1200)],     # 07:00-11:00 & 16:00-20:00
        "hangout_windows": [(660, 960), (1200, 1320)], # 11:00-16:00 & 20:00-22:00
        "sleep_windows": [(1320, 1440), (0, 420)],
        "supports_rest_day": True,
        "weekday_only": False,
    },
    "roaming_merchant": {
        "work_windows": [(480, 1200)],       # 08:00 - 20:00 along rotating route
        "hangout_windows": [(1200, 1260)],   # 20:00 - 21:00
        "sleep_windows": [(1260, 1440), (0, 480)],
        "supports_rest_day": False,
        "weekday_only": False,
    },
    "pedestrian": {
        "work_windows": [(420, 1320)],       # 07:00 - 22:00 walking 3-5 stop daily route loop
        "hangout_windows": [(1320, 1380)],   # 22:00 - 23:00
        "sleep_windows": [(1380, 1440), (0, 420)],
        "supports_rest_day": False,
        "weekday_only": False,
    },
    "street_vendor": {
        "work_windows": [(480, 1200)],       # 08:00 - 20:00 (nocturnal peddlers override to 19:00 - 03:00)
        "hangout_windows": [(1200, 1260)],
        "sleep_windows": [(1260, 1440), (0, 480)],
        "supports_rest_day": False,
        "weekday_only": False,
    },
}

_NOCTURNAL_VENDOR_WINDOWS: Dict[str, List[Tuple[int, int]]] = {
    "work_windows": [(1140, 1440), (0, 180)],   # 19:00 - 03:00
    "hangout_windows": [(180, 240)],
    "sleep_windows": [(240, 1140)],
}

_PEDESTRIAN_BLOCK_STEPS: Dict[str, int] = {
    "commute": 0,
    "morning": 0,
    "lunch": 1,
    "class_afternoon": 1,
    "afternoon": 2,
    "extracurricular": 2,
    "evening": 3,
}

_SHIFT_ALIASES: Dict[str, str] = {"roaming": "roaming_merchant"}

_ANCHOR_ORIGINS: FrozenSet[str] = frozenset({
    "venue_seed",
    "role_slot_fill",
    "roaming_merchant",
    "replacement_hire",
    "quest_seed",
    "district_merchant",
    "civic_staff",
    "roaming_citizen",
    "campus_seed",
})

_BLOCK_ORDER: Tuple[str, ...] = (
    "morning",
    "lunch",
    "afternoon",
    "evening",
    "night",
    "commute",
    "class_afternoon",
    "extracurricular",
)

_STATIC_BLOCK_ROLES: Dict[str, Dict[str, str]] = {
    "day": {
        "commute": "home",
        "morning": "work",
        "lunch": "work",
        "class_afternoon": "work",
        "afternoon": "work",
        "extracurricular": "work",
        "evening": "hangout",
        "night": "home",
    },
    "evening": {
        "commute": "home",
        "morning": "hangout",
        "lunch": "hangout",
        "class_afternoon": "work",
        "afternoon": "work",
        "extracurricular": "work",
        "evening": "work",
        "night": "home",
    },
    "night": {
        "commute": "home",
        "morning": "home",
        "lunch": "home",
        "class_afternoon": "home",
        "afternoon": "hangout",
        "extracurricular": "hangout",
        "evening": "work",
        "night": "work",
    },
    "student": {
        "commute": "work",
        "morning": "work",
        "lunch": "work",
        "class_afternoon": "work",
        "afternoon": "hangout",
        "extracurricular": "hangout",
        "evening": "hangout",
        "night": "home",
    },
    "rotating": {
        "commute": "work",
        "morning": "work",
        "lunch": "hangout",
        "class_afternoon": "hangout",
        "afternoon": "hangout",
        "extracurricular": "work",
        "evening": "work",
        "night": "home",
    },
    "roaming_merchant": {
        "commute": "work",
        "morning": "work",
        "lunch": "work",
        "class_afternoon": "work",
        "afternoon": "work",
        "extracurricular": "work",
        "evening": "work",
        "night": "home",
    },
    "pedestrian": {
        "commute": "work",
        "morning": "work",
        "lunch": "work",
        "class_afternoon": "work",
        "afternoon": "work",
        "extracurricular": "work",
        "evening": "work",
        "night": "home",
    },
    "street_vendor": {
        "commute": "work",
        "morning": "work",
        "lunch": "work",
        "class_afternoon": "work",
        "afternoon": "work",
        "extracurricular": "work",
        "evening": "work",
        "night": "home",
    },
}

_NOCTURNAL_VENDOR_ROLES: Dict[str, str] = {
    "commute": "hangout",
    "morning": "home",
    "lunch": "home",
    "class_afternoon": "home",
    "afternoon": "home",
    "extracurricular": "home",
    "evening": "work",
    "night": "work",
}

_CLOSES_AT_22_VENUES: FrozenSet[str] = frozenset({
    "loc_theme_park",
    "loc_occult_curio_shop",
    "loc_downtown_shopping_arcade",
    "loc_downtown_game_arcade",
    "loc_downtown_ramen_alley",
    "loc_uptown_roastery",
    "loc_haute_couture_salon",
    "loc_harbor_fish_market",
    "loc_suburb_laundry",
    "loc_es_lantern_tea_street",
    "loc_ct_herbal_apothecary",
    "loc_restaurant",
    "loc_brand_clothing_store",
    "loc_night_market",
    "loc_arcade",
})

_SUMMER_EXTENDED_23_VENUES: FrozenSet[str] = frozenset({
    "loc_seaside_cafe",
    "loc_night_market",
})

_CAMPUS_WEEKEND_ROAM_POOL: Tuple[str, ...] = (
    "loc_cafe",
    "loc_city_square",
    "loc_arcade",
    "loc_local_park",
    "loc_coastal_pier",
)

_CAMPUS_ACADEMIC_BREAK_OFF_WORKPLACES: FrozenSet[str] = frozenset({
    "loc_homeroom",
    "loc_freshman_class",
    "loc_sophomore_class",
    "loc_junior_class",
    "loc_senior_class",
    "loc_library",
    "loc_science_lab",
    "loc_cafeteria",
    "loc_staff_room",
    "loc_school_infirmary",
    "loc_school_rooftop",
    "loc_entrance_foyer",
})

_OUTDOOR_MOBILE_SHIFTS: FrozenSet[str] = frozenset({"street_vendor", "roaming_merchant", "pedestrian"})


def _is_campus_school_break(calendar_ctx: Any) -> bool:
    return bool(
        calendar_ctx is not None
        and not getattr(calendar_ctx, "is_temporal_stasis", False)
        and getattr(calendar_ctx, "campus_classes_suspended", False)
        and not getattr(calendar_ctx, "unlock_campus_weekend", False)
    )


def _in_windows(minute: int, windows: List[Tuple[int, int]]) -> bool:
    m = int(minute) % 1440
    return any(start <= m < end for start, end in windows)


def _normalize_shift_profile(raw_profile: Any, has_route: bool = False) -> str:
    cleaned = str(raw_profile or "").strip().lower()
    if cleaned in _SHIFT_ALIASES:
        cleaned = _SHIFT_ALIASES[cleaned]
    if cleaned in SHIFT_PROFILES:
        return cleaned
    if has_route:
        return "roaming_merchant"
    return "day"


def _parse_roaming_route(raw_route: Any) -> List[str]:
    if isinstance(raw_route, str):
        stripped = raw_route.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            try:
                raw_route = json.loads(stripped)
            except Exception:
                raw_route = [part.strip() for part in stripped.split(",")]
        else:
            raw_route = [part.strip() for part in stripped.split(",")]
    if isinstance(raw_route, (list, tuple)):
        return [str(stop).strip() for stop in raw_route if str(stop or "").strip()]
    return []


def _extract_lookup_key(npc: Mapping[str, Any]) -> str:
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    return str(npc.get("npc_key") or npc.get("npc_id") or npc.get("name") or basic.get("name") or "").strip()


_ANCHOR_SEED_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _canonical_seed_key(npc: Mapping[str, Any]) -> str:
    """Produces a deterministic hash key consistent across DB rows and raw NPC dicts."""
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    raw_name = str(npc.get("name") or basic.get("name") or "").strip().lower()
    if raw_name:
        slug = _ANCHOR_SEED_SLUG_RE.sub("_", raw_name).strip("_")
        if slug:
            return slug
    return _extract_lookup_key(npc).lower() or "npc"


def _deterministic_seed_int(seed_key: str) -> int:
    digest = hashlib.md5(seed_key.encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


def _merge_roster_context(
    npc: Mapping[str, Any],
    session_id: Optional[int],
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """
    Merges caller NPC dict with world_roster DB truth (excluding legacy adapters
    in DB lookup per Ruling 6) so persisted locks, staff statuses, and home nodes stay fresh.
    """
    eff: Dict[str, Any] = dict(npc) if isinstance(npc, Mapping) else {}
    in_basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    eff_basic: Dict[str, Any] = dict(in_basic)

    db_row: Optional[Dict[str, Any]] = None
    lookup_key = _extract_lookup_key(eff)
    if session_id and lookup_key and not eff.get("_roster_premerged"):
        try:
            db_row = db.get_world_roster_npc(int(session_id), lookup_key, include_legacy_rosters=False)
        except Exception:
            db_row = None

    if isinstance(db_row, dict):
        db_basic = db_row.get("basic_info") if isinstance(db_row.get("basic_info"), Mapping) else {}
        merged_basic = dict(db_basic)
        merged_basic.update(eff_basic)
        eff_basic = merged_basic

        for field in (
            "npc_key", "name", "role", "gender", "origin", "shift_profile",
            "workplace_node_id", "hangout_node_id", "roaming_route", "is_unique_proprietor",
        ):
            cur_val = eff.get(field)
            if cur_val is None or cur_val == "" or cur_val == []:
                if field in db_row and db_row[field] not in (None, ""):
                    eff[field] = db_row[field]

        # DB row is strictly authoritative over stale caller dicts (prevents stale dict rollback bypass)
        db_status = str(db_row.get("staff_status") or "active").strip().lower() or "active"
        eff["staff_status"] = db_status
        eff_basic["staff_status"] = db_status
        if "affinity_score" in db_row:
            eff["affinity_score"] = db_row.get("affinity_score")
            eff_basic["affinity_score"] = db_row.get("affinity_score")
        if "tier_status" in db_row:
            eff["tier_status"] = db_row.get("tier_status")
        unlocked_db = bool(db_row.get("residence_unlocked"))
        db_home = str(db_row.get("home_node_id") or "").strip()
        eff["residence_unlocked"] = unlocked_db
        eff_basic["residence_unlocked"] = unlocked_db
        eff["home_node_id"] = db_home
        if db_home:
            eff_basic["home_node_id"] = db_home
        else:
            eff_basic.pop("home_node_id", None)
        for stale_key in ("is_romantic", "romantic_partner", "relationship_tier"):
            if stale_key in db_basic:
                eff_basic[stale_key] = db_basic[stale_key]
                eff[stale_key] = db_basic[stale_key]
            else:
                eff_basic.pop(stale_key, None)
                eff.pop(stale_key, None)

    eff["basic_info"] = eff_basic
    return eff, db_row


def _is_inactive_staff(eff: Mapping[str, Any]) -> bool:
    basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    status = str(eff.get("staff_status") or basic.get("staff_status") or "active").strip().lower()
    if status and status != "active":
        return True
    if bool(eff.get("is_deceased") or basic.get("is_deceased")):
        return True
    if eff.get("alive") is False or basic.get("alive") is False:
        return True
    return False


def _is_24h_station(eff: Mapping[str, Any]) -> bool:
    basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    return bool(eff.get("is_24h_station") or basic.get("is_24h_station"))


def _is_anchor_npc(eff: Mapping[str, Any], db_row: Optional[Dict[str, Any]]) -> bool:
    basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    origin = str(eff.get("origin") or basic.get("origin") or "").strip().lower()
    route = _parse_roaming_route(eff.get("roaming_route") or basic.get("roaming_route"))
    use_anchor = bool(eff.get("use_anchor_schedule") or basic.get("use_anchor_schedule"))

    # Ruling 6: isolate legacy_adapter rows unless explicitly opted into anchor schedules or given a route
    if origin == "legacy_adapter" and not use_anchor and not route:
        return False

    if db_row is not None:
        return True
    if origin in _ANCHOR_ORIGINS:
        return True
    if use_anchor or route:
        return True
    return bool(eff.get("workplace_node_id") or eff.get("hangout_node_id") or _is_24h_station(eff))


def _effective_shift_windows(
    shift_key: str,
    profile: Mapping[str, Any],
    eff: Mapping[str, Any],
) -> Tuple[List[Tuple[int, int]], List[Tuple[int, int]], List[Tuple[int, int]]]:
    basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    if shift_key == "street_vendor" and bool(eff.get("nocturnal") or basic.get("nocturnal")):
        return (
            _NOCTURNAL_VENDOR_WINDOWS["work_windows"],
            _NOCTURNAL_VENDOR_WINDOWS["hangout_windows"],
            _NOCTURNAL_VENDOR_WINDOWS["sleep_windows"],
        )
    if shift_key == "evening":
        work_nid = str(eff.get("workplace_node_id") or basic.get("workplace_node_id") or "").strip().lower()
        if bool(eff.get("closes_at_20") or basic.get("closes_at_20")):
            return [(840, 1200)], [(540, 840)], [(1260, 1440), (0, 480)]
        if bool(eff.get("closes_at_22") or basic.get("closes_at_22")) or work_nid in _CLOSES_AT_22_VENUES:
            return [(840, 1320)], [(540, 840)], [(1320, 1440), (0, 540)]
    return (
        profile["work_windows"],
        profile["hangout_windows"],
        profile["sleep_windows"],
    )


def _subtract_interval(windows: List[Tuple[int, int]], start_cut: int, end_cut: int) -> List[Tuple[int, int]]:
    out: List[Tuple[int, int]] = []
    for ws, we in windows:
        if we <= start_cut or ws >= end_cut:
            out.append((ws, we))
        else:
            if ws < start_cut:
                out.append((ws, start_cut))
            if we > end_cut:
                out.append((end_cut, we))
    return out


def _apply_seasonal_shift_windows(
    shift_key: str,
    work_windows: List[Tuple[int, int]],
    hangout_windows: List[Tuple[int, int]],
    sleep_windows: List[Tuple[int, int]],
    eff: Mapping[str, Any],
    work_node: str,
    calendar_ctx: Any = None,
) -> Tuple[List[Tuple[int, int]], List[Tuple[int, int]], List[Tuple[int, int]]]:
    """Extend Summer operating shifts to 23:00 (1380) for `loc_seaside_cafe` and `loc_night_market`."""
    if not is_summer_season(calendar_ctx):
        return work_windows, hangout_windows, sleep_windows
    basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    wp = str(work_node or eff.get("workplace_node_id") or basic.get("workplace_node_id") or "").strip().lower()
    if wp not in _SUMMER_EXTENDED_23_VENUES:
        return work_windows, hangout_windows, sleep_windows
    is_nocturnal_vendor = shift_key == "street_vendor" and bool(eff.get("nocturnal") or basic.get("nocturnal"))
    if shift_key not in ("day", "evening", "rotating", "roaming_merchant", "street_vendor") or is_nocturnal_vendor:
        return work_windows, hangout_windows, sleep_windows

    new_work = list(work_windows)
    new_hangout = list(hangout_windows)
    new_sleep = list(sleep_windows)
    if new_work:
        last_s, last_e = new_work[-1]
        if last_e < 1380:
            new_work[-1] = (last_s, 1380)
        ext_start = min(last_s, last_e)
        new_hangout = _subtract_interval(new_hangout, ext_start, 1380)
        new_sleep = _subtract_interval(new_sleep, ext_start, 1380)
    return new_work, new_hangout, new_sleep


def _apply_morning_after_wake_shift_windows(
    shift_key: str,
    work_windows: List[Tuple[int, int]],
    hangout_windows: List[Tuple[int, int]],
    sleep_windows: List[Tuple[int, int]],
    eff: Mapping[str, Any],
    wake_shift: int,
) -> Tuple[List[Tuple[int, int]], List[Tuple[int, int]], List[Tuple[int, int]]]:
    """Shift wake windows +90m for non-essential off-duty / weekend / break NPCs after 01:00 nights."""
    if wake_shift <= 0:
        return work_windows, hangout_windows, sleep_windows
    new_work = list(work_windows)
    new_hangout = list(hangout_windows)
    new_sleep: List[Tuple[int, int]] = []
    max_wake_end = 0
    for s_m, e_m in sleep_windows:
        if s_m == 0 and 0 < e_m < 1080:
            new_end = min(1440, e_m + wake_shift)
            max_wake_end = max(max_wake_end, new_end)
            new_sleep.append((0, new_end))
        else:
            new_sleep.append((s_m, e_m))
    if max_wake_end > 0:
        new_hangout = _subtract_interval(new_hangout, 0, max_wake_end)
        if shift_key == "pedestrian":
            new_work = _subtract_interval(new_work, 0, max_wake_end)
    return new_work, new_hangout, new_sleep


def _apply_extended_festival_shift_windows(
    shift_key: str,
    work_windows: List[Tuple[int, int]],
    hangout_windows: List[Tuple[int, int]],
    sleep_windows: List[Tuple[int, int]],
    eff: Mapping[str, Any],
    scen_key: str,
    work_node: str,
    calendar_ctx: Any = None,
    has_late_coworker: Optional[bool] = None,
) -> Tuple[List[Tuple[int, int]], List[Tuple[int, int]], List[Tuple[int, int]]]:
    """Extends festival-night shifts continuously to 01:00 without an 18:00-22:00 dark gap."""
    if calendar_ctx is None or getattr(calendar_ctx, "is_temporal_stasis", False):
        return work_windows, hangout_windows, sleep_windows

    same_day_ext = bool(getattr(calendar_ctx, "same_day_extended_hours", False))
    post_mid_ext = bool(
        getattr(calendar_ctx, "post_midnight_extended", False)
        and getattr(calendar_ctx, "extended_hours_active_now", False)
    )
    if not same_day_ext and not post_mid_ext:
        return work_windows, hangout_windows, sleep_windows

    basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    is_nocturnal_vendor = shift_key == "street_vendor" and bool(eff.get("nocturnal") or basic.get("nocturnal"))

    eligible = shift_key in ("evening", "rotating", "roaming_merchant") or (
        shift_key == "street_vendor" and not is_nocturnal_vendor
    )
    if not eligible and shift_key == "day":
        wp = str(work_node or eff.get("workplace_node_id") or basic.get("workplace_node_id") or "").strip()
        if wp and not is_campus_node_or_location(node_id=wp, scen_key=scen_key):
            if has_late_coworker is not None:
                late_coworker = bool(has_late_coworker)
            elif getattr(calendar_ctx, "has_roster_staff_index", False):
                late_coworker = wp.lower() in getattr(calendar_ctx, "venues_with_late_staff", ())
            else:
                late_coworker = not bool(eff.get("is_unique_proprietor") or basic.get("is_unique_proprietor"))
            eligible = not late_coworker

    if not eligible:
        return work_windows, hangout_windows, sleep_windows

    new_work = list(work_windows)
    new_hangout = list(hangout_windows)
    new_sleep = list(sleep_windows)
    until_min = min(1440, max(0, int(getattr(calendar_ctx, "extended_hours_until_minute", 0) or 60)))

    if same_day_ext and new_work:
        last_s, last_e = new_work[-1]
        if last_e < 1440:
            new_work[-1] = (last_s, 1440)
        ext_start = min(last_s, last_e)
        new_hangout = _subtract_interval(new_hangout, ext_start, 1440)
        new_sleep = _subtract_interval(new_sleep, ext_start, 1440)

    if post_mid_ext and until_min > 0:
        new_work.append((0, until_min))
        new_hangout = _subtract_interval(new_hangout, 0, until_min)
        new_sleep = _subtract_interval(new_sleep, 0, until_min)

    return new_work, new_hangout, new_sleep


def _remap_campus_node(node_id: str, scen_key: str) -> str:
    nid = str(node_id or "").strip()
    if not nid:
        return ""
    if nid in ("loc_male_shower_room", "loc_female_shower_room"):
        from content import scenario_data as _as_sd
        if _as_sd.is_anomalous_high_school_scenario(scen_key):
            return "loc_school_athletics"
        return nid
    from mechanics.characters.rosters.population_seeder import _remap_node_for_scenario
    return _remap_node_for_scenario(nid, scen_key)


_RESTRICTED_HOBBY_VENUES: FrozenSet[str] = frozenset({
    "bureau",
    "containment",
    "investigation_hub",
})
_RESTRICTED_HOBBY_NODE_TOKENS: Tuple[str, ...] = (
    "fac_agency_",
    "loc_hq_",
    "sub_priv1_",
    "sub_priv2_",
    "sub_cult_",
    "sub_synd_",
    "containment",
    "bureau",
    "investigation_hub",
    "agency_hq",
    "agency_residence",
)


def _is_restricted_hobby_node(nid: str, n_obj: Mapping[str, Any], venue_key: str) -> bool:
    """Return True if a node is Veil/agency/containment restricted for non-Special-Agent NPCs."""
    if venue_key in _RESTRICTED_HOBBY_VENUES:
        return True
    if (
        n_obj.get("is_restricted")
        or n_obj.get("restricted")
        or n_obj.get("agency_only")
        or n_obj.get("special_agent_only")
    ):
        return True
    scope = str(n_obj.get("access_scope") or "").strip().lower()
    if scope in ("agency", "restricted", "containment", "secret", "special_agent"):
        return True
    probe = f"{nid} {n_obj.get('name') or ''} {n_obj.get('node_type') or ''} {n_obj.get('location_type') or ''}".lower()
    return any(tok in probe for tok in _RESTRICTED_HOBBY_NODE_TOKENS)


def collect_restricted_hobby_node_ids(nodes_by_id: Optional[Mapping[str, Any]]) -> set[str]:
    """Return node IDs restricted from non-Special-Agent hobby roaming."""
    if not isinstance(nodes_by_id, Mapping) or not nodes_by_id:
        return set()
    from mechanics.social.conversation.activity_tags import _resolve_venue_key

    restricted: set[str] = set()
    for raw_nid, n_obj in nodes_by_id.items():
        nid = str(raw_nid or "").strip()
        if not nid or not isinstance(n_obj, Mapping):
            continue
        v_key = _resolve_venue_key(
            f"{nid} {n_obj.get('name') or ''}",
            str(n_obj.get("node_type") or n_obj.get("location_type") or ""),
        )
        if _is_restricted_hobby_node(nid, n_obj, v_key):
            restricted.add(nid)
    return restricted


def select_hobby_roam_node(
    npc: Mapping[str, Any],
    *,
    scen_key: str,
    seed_int: int,
    block_key: str,
    current_day: int,
    nodes_by_id: Optional[Mapping[str, Any]] = None,
    excluded_node_ids: Optional[set[str]] = None,
    weight_pct: int = 55,
) -> str:
    """Deterministically bias free-time roaming toward matching hobby venue nodes (~55%)."""
    if not isinstance(nodes_by_id, Mapping) or not nodes_by_id:
        return ""
    try:
        from mechanics.characters.rosters.anomalous_npc_tags import (
            TAG_SPECIAL_AGENT,
            classify_anomalous_npc_tag,
        )
        from mechanics.characters.traits.hobbies_topics import (
            HOBBY_CATALOG,
            derive_npc_hobbies_and_topics,
            extract_persisted_hobbies,
        )
        from mechanics.social.conversation.activity_tags import _resolve_venue_key
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return ""

    npc_tag = classify_anomalous_npc_tag(dict(npc), session_id=0, scen_key=scen_key or "fantasy", read_only=True)
    is_special_agent = npc_tag == TAG_SPECIAL_AGENT

    hobbies = extract_persisted_hobbies(npc)
    if not hobbies:
        hobbies = list(derive_npc_hobbies_and_topics(npc, scenario=scen_key or "fantasy").get("hobbies") or ())
    allowed_venues: set[str] = set()
    for hid in hobbies:
        spec = HOBBY_CATALOG.get(hid)
        if not spec:
            continue
        for v_key in (spec.get("venues") or ()):
            vk = str(v_key or "").strip().lower()
            if not vk or vk == "residence":
                continue
            if not is_special_agent and vk in _RESTRICTED_HOBBY_VENUES:
                continue
            allowed_venues.add(vk)
    if not allowed_venues:
        return ""

    excl = excluded_node_ids or set()
    matching_nids: list[str] = []
    for raw_nid in sorted(nodes_by_id.keys()):
        nid = str(raw_nid or "").strip()
        if not nid or nid in excl:
            continue
        n_obj = nodes_by_id.get(raw_nid)
        if not isinstance(n_obj, Mapping):
            continue
        if str(n_obj.get("privacy_level") or "").strip().lower() == "private":
            continue
        n_name = str(n_obj.get("name") or "")
        n_type = str(n_obj.get("node_type") or n_obj.get("location_type") or "")
        v_key = _resolve_venue_key(f"{nid} {n_name}", n_type)
        if v_key == "residence":
            continue
        if not is_special_agent and _is_restricted_hobby_node(nid, n_obj, v_key):
            continue
        if v_key in allowed_venues:
            matching_nids.append(nid)
    if not matching_nids:
        return ""

    roll_hex = hashlib.md5(
        f"hobby_roam:{seed_int}:{int(current_day or 1)}:{block_key}".encode("utf-8", errors="ignore")
    ).hexdigest()
    if (int(roll_hex[:8], 16) % 100) >= weight_pct:
        return ""
    return matching_nids[int(roll_hex[8:16], 16) % len(matching_nids)]


def _resolve_campus_seed_student_schedule(
    eff: Mapping[str, Any],
    *,
    current_day: int,
    scen_key: str,
    current_minute: Optional[int],
    session_id: Optional[int] = None,
    home_node: str,
    seed_key: str,
    work_node: str,
    hangout_node: str,
    calendar_ctx: Any = None,
    nodes_by_id: Optional[Mapping[str, Any]] = None,
) -> Dict[str, str]:
    from mechanics.characters.rosters.town_roster import is_student_on_part_time_shift, remap_town_node_for_scenario

    basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    grade_low = str(eff.get("grade") or basic.get("grade") or "").strip().lower()
    role_low = str(eff.get("role") or basic.get("role") or basic.get("occupation") or "").strip().lower()
    club_low = str(eff.get("club") or basic.get("club") or "").strip().lower()
    gender_low = str(eff.get("gender") or basic.get("gender") or "").strip().lower()
    traits = eff.get("unlocked_traits") or eff.get("traits") or basic.get("traits") or []
    trait_blob = " ".join(
        str(t.get("name") if isinstance(t, Mapping) else t).lower()
        for t in (traits if isinstance(traits, (list, tuple)) else [traits])
        if t
    )

    if "freshman" in grade_low or "9" in grade_low:
        raw_cls = "loc_freshman_class"
    elif "sophomore" in grade_low or "10" in grade_low:
        raw_cls = "loc_sophomore_class"
    elif "junior" in grade_low or "11" in grade_low:
        raw_cls = "loc_junior_class"
    elif "senior" in grade_low or "12" in grade_low:
        raw_cls = "loc_senior_class"
    else:
        raw_cls = "loc_homeroom"

    cls_node = _remap_campus_node(raw_cls, scen_key)
    club_node = work_node or hangout_node or cls_node
    seed_int = _deterministic_seed_int(seed_key)

    locked_weekend_campus = {
        cls_node,
        _remap_campus_node("loc_homeroom", scen_key),
        _remap_campus_node("loc_freshman_class", scen_key),
        _remap_campus_node("loc_sophomore_class", scen_key),
        _remap_campus_node("loc_junior_class", scen_key),
        _remap_campus_node("loc_senior_class", scen_key),
        _remap_campus_node("loc_library", scen_key),
        _remap_campus_node("loc_science_lab", scen_key),
        _remap_campus_node("loc_cafeteria", scen_key),
        _remap_campus_node("loc_school_rooftop", scen_key),
    }

    if not is_weekend(current_day) and not _is_campus_school_break(calendar_ctx):
        commute_pool = (
            _remap_campus_node("loc_school_gate", scen_key),
            _remap_campus_node("loc_entrance_foyer", scen_key),
            _remap_campus_node("loc_courtyard", scen_key),
            cls_node,
        )
        commute_nid = commute_pool[seed_int % len(commute_pool)]

        if any(k in trait_blob for k in ("introverted", "shy", "bookworm", "studious")) or seed_int % 5 == 0:
            lunch_nid = _remap_campus_node("loc_library", scen_key)
        elif any(k in trait_blob for k in ("athletic", "energetic", "outgoing")) or seed_int % 5 == 1:
            lunch_nid = _remap_campus_node("loc_courtyard", scen_key)
        else:
            lunch_nid = _remap_campus_node("loc_cafeteria", scen_key)

        schedule: Dict[str, str] = {
            "commute": commute_nid,
            "morning": cls_node,
            "lunch": lunch_nid,
            "class_afternoon": cls_node,
            "extracurricular": club_node,
            "afternoon": club_node,
            "evening": club_node,
            "night": home_node,
        }

        is_athlete = any(
            k in f"{role_low} {club_low}"
            for k in ("swim", "track", "martial", "athletic", "kendo", "kyudo", "sport", "sprinter", "relay")
        )
        if is_winter_season(calendar_ctx) and club_node == "loc_pool":
            club_node = _remap_campus_node("loc_gymnasium", scen_key)
        schedule["extracurricular"] = club_node
        schedule["afternoon"] = club_node
        schedule["evening"] = club_node
        if is_athlete and current_minute is not None:
            safe_min = int(current_minute) % 1440
            if 1110 <= safe_min < 1170:
                shower_nid = _remap_campus_node(
                    "loc_male_shower_room" if gender_low == "male" else "loc_female_shower_room",
                    scen_key,
                )
                schedule[
                    get_detailed_npc_time_phase(
                        safe_min,
                        current_day=int(current_day or 1),
                        scen_key=scen_key,
                        calendar_ctx=calendar_ctx,
                    )
                ] = shower_nid
                schedule[get_time_block_key(safe_min)] = shower_nid
    else:
        if is_winter_season(calendar_ctx) and club_node == "loc_pool":
            club_node = _remap_campus_node("loc_gymnasium", scen_key)
        is_weekend_club = ((seed_int + max(1, int(current_day or 1))) % 2 == 0) and bool(club_node) and club_node not in locked_weekend_campus
        roam_stops = [remap_town_node_for_scenario(n, scen_key) for n in _CAMPUS_WEEKEND_ROAM_POOL]
        if hangout_node and not is_campus_node_or_location(node_id=hangout_node, scen_key=scen_key) and hangout_node not in roam_stops:
            roam_stops.insert(0, hangout_node)
        roam_morn = roam_stops[seed_int % len(roam_stops)]
        roam_aft = roam_stops[(seed_int + 1) % len(roam_stops)]
        roam_eve = roam_stops[(seed_int + 2) % len(roam_stops)]
        eff_hobby_excl = set() if getattr(calendar_ctx, "unlock_campus_weekend", False) else locked_weekend_campus
        hb_eve = select_hobby_roam_node(
            eff,
            scen_key=scen_key,
            seed_int=seed_int,
            block_key="evening",
            current_day=current_day,
            nodes_by_id=nodes_by_id,
            excluded_node_ids=eff_hobby_excl,
        )
        if hb_eve:
            roam_eve = hb_eve
        if not is_weekend_club:
            hb_morn = select_hobby_roam_node(
                eff,
                scen_key=scen_key,
                seed_int=seed_int,
                block_key="morning",
                current_day=current_day,
                nodes_by_id=nodes_by_id,
                excluded_node_ids=eff_hobby_excl,
            )
            hb_aft = select_hobby_roam_node(
                eff,
                scen_key=scen_key,
                seed_int=seed_int,
                block_key="afternoon",
                current_day=current_day,
                nodes_by_id=nodes_by_id,
                excluded_node_ids=eff_hobby_excl,
            )
            if hb_morn:
                roam_morn = hb_morn
            if hb_aft:
                roam_aft = hb_aft

        if is_weekend_club:
            schedule = {
                "commute": club_node,
                "morning": club_node,
                "lunch": club_node,
                "class_afternoon": club_node,
                "extracurricular": club_node,
                "afternoon": club_node,
                "evening": roam_eve,
                "night": home_node,
            }
        else:
            schedule = {
                "commute": roam_morn,
                "morning": roam_morn,
                "lunch": roam_morn,
                "class_afternoon": roam_aft,
                "extracurricular": roam_aft,
                "afternoon": roam_aft,
                "evening": roam_eve,
                "night": home_node,
            }
        wake_shift = get_npc_morning_after_wake_shift(
            calendar_ctx, eff, on_rest_day=True, shift_profile="student"
        )
        if wake_shift > 0 and current_minute is not None:
            safe_min_stu = int(current_minute) % 1440
            if safe_min_stu < (480 + wake_shift):
                schedule[
                    get_detailed_npc_time_phase(
                        safe_min_stu,
                        current_day=int(current_day or 1),
                        scen_key=scen_key,
                        calendar_ctx=calendar_ctx,
                    )
                ] = home_node
                schedule[get_time_block_key(safe_min_stu)] = home_node

    if current_minute is not None and basic.get("part_time_shift"):
        safe_min = int(current_minute) % 1440
        pt_spec = is_student_on_part_time_shift(
            eff,
            current_day,
            safe_min,
            session_id=int(session_id or 0),
            calendar_ctx=calendar_ctx,
        )
        if pt_spec and pt_spec.get("venue_node_id"):
            pt_venue = remap_town_node_for_scenario(str(pt_spec["venue_node_id"]), scen_key)
            schedule[
                get_detailed_npc_time_phase(
                    safe_min,
                    current_day=int(current_day or 1),
                    scen_key=scen_key,
                    calendar_ctx=calendar_ctx,
                )
            ] = pt_venue
            schedule[get_time_block_key(safe_min)] = pt_venue

    return schedule


def _resolve_youth_peer_schedule(
    eff: Mapping[str, Any],
    *,
    current_day: int,
    scen_key: str,
    current_minute: Optional[int],
    home_node: str,
    seed_key: str,
    calendar_ctx: Any = None,
) -> Dict[str, str]:
    basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    is_truant = bool(eff.get("is_truant_peer") or basic.get("is_truant_peer"))
    away_node = "loc_rival_academy_away"

    commute_node = _resolve_active_work_node(
        eff, current_day, seed_key, block_key="commute", shift_key="pedestrian", calendar_ctx=calendar_ctx
    ) or home_node
    aft_town_node = _resolve_active_work_node(
        eff, current_day, seed_key, block_key="afternoon", shift_key="pedestrian", calendar_ctx=calendar_ctx
    ) or commute_node
    extra_town_node = _resolve_active_work_node(
        eff, current_day, seed_key, block_key="extracurricular", shift_key="pedestrian", calendar_ctx=calendar_ctx
    ) or aft_town_node
    eve_town_node = _resolve_active_work_node(
        eff, current_day, seed_key, block_key="evening", shift_key="pedestrian", calendar_ctx=calendar_ctx
    ) or extra_town_node

    if not is_weekend(current_day) and not _is_campus_school_break(calendar_ctx):
        schedule: Dict[str, str] = {
            "commute": commute_node,
            "morning": away_node,
            "lunch": away_node,
            "class_afternoon": aft_town_node if is_truant else away_node,
            "afternoon": aft_town_node if is_truant else away_node,
            "extracurricular": extra_town_node,
            "evening": eve_town_node,
            "night": home_node,
        }
        if current_minute is not None:
            safe_min = int(current_minute) % 1440
            phase_key = get_detailed_npc_time_phase(
                safe_min, current_day=int(current_day or 1), scen_key=scen_key, calendar_ctx=calendar_ctx
            )
            canon_key = get_time_block_key(safe_min)
            if 480 <= safe_min < 780 or (780 <= safe_min < 900 and not is_truant):
                target_now = away_node
            elif 900 <= safe_min < 1260 or (780 <= safe_min < 900 and is_truant):
                step_blk = "afternoon" if safe_min < 900 else ("extracurricular" if safe_min < 1080 else "evening")
                target_now = _resolve_active_work_node(
                    eff, current_day, seed_key, block_key=step_blk, shift_key="pedestrian", calendar_ctx=calendar_ctx
                ) or extra_town_node
            elif 420 <= safe_min < 480:
                target_now = commute_node
            else:
                target_now = home_node
            schedule[phase_key] = target_now
            schedule[canon_key] = target_now
        return schedule

    morn_we = _resolve_active_work_node(
        eff, current_day, seed_key, block_key="morning", shift_key="pedestrian", calendar_ctx=calendar_ctx
    ) or commute_node
    lunch_we = _resolve_active_work_node(
        eff, current_day, seed_key, block_key="lunch", shift_key="pedestrian", calendar_ctx=calendar_ctx
    ) or morn_we
    schedule = {
        "commute": home_node,
        "morning": morn_we,
        "lunch": lunch_we,
        "class_afternoon": aft_town_node,
        "afternoon": aft_town_node,
        "extracurricular": extra_town_node,
        "evening": eve_town_node,
        "night": home_node,
    }
    wake_shift_yp = get_npc_morning_after_wake_shift(
        calendar_ctx,
        eff,
        on_rest_day=(is_weekend(current_day) or _is_campus_school_break(calendar_ctx)),
        shift_profile="pedestrian",
    )
    if current_minute is not None:
        safe_min = int(current_minute) % 1440
        phase_key = get_detailed_npc_time_phase(
            safe_min, current_day=int(current_day or 1), scen_key=scen_key, calendar_ctx=calendar_ctx
        )
        canon_key = get_time_block_key(safe_min)
        if (480 + wake_shift_yp) <= safe_min < 1260:
            step_node = _resolve_active_work_node(
                eff, current_day, seed_key, block_key=canon_key, shift_key="pedestrian", calendar_ctx=calendar_ctx
            ) or morn_we
        else:
            step_node = home_node
        schedule[phase_key] = step_node
        schedule[canon_key] = step_node
    return schedule


def _maybe_pivot_winter_work_node(
    raw_nid: str,
    eff: Mapping[str, Any],
    shift_key: str,
    calendar_ctx: Any,
) -> str:
    nid = str(raw_nid or "").strip()
    if nid in ("loc_seaside_cafe", "loc_pool") and is_winter_season(calendar_ctx):
        origin_low = str(eff.get("origin") or (eff.get("basic_info") or {}).get("origin") or "").strip().lower()
        is_merch = bool(
            nid == "loc_seaside_cafe"
            and shift_key != "pedestrian"
            and origin_low != "roaming_citizen"
        )
        pivoted = resolve_winter_coastal_pivot_node(calendar_ctx, eff, nid, is_merchant=is_merch)
        if pivoted:
            return pivoted
    return nid


def _resolve_active_work_node(
    eff: Mapping[str, Any],
    current_day: int,
    seed_key: str,
    block_key: str = "",
    shift_key: str = "",
    *,
    calendar_ctx: Any = None,
) -> str:
    basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    day_offset = max(0, int(current_day or 1) - 1)
    if shift_key == "pedestrian":
        we_route = _parse_roaming_route(eff.get("weekend_route") or basic.get("weekend_route"))
        route = (
            we_route
            if ((is_weekend(current_day) or _is_campus_school_break(calendar_ctx)) and we_route)
            else _parse_roaming_route(eff.get("roaming_route") or basic.get("roaming_route"))
        )
        if route:
            step = _PEDESTRIAN_BLOCK_STEPS.get(block_key, 0)
            idx = (_deterministic_seed_int(seed_key) + day_offset + step) % len(route)
            return _maybe_pivot_winter_work_node(route[idx], eff, shift_key, calendar_ctx)
    route = _parse_roaming_route(eff.get("roaming_route") or basic.get("roaming_route"))
    if route:
        if shift_key == "street_vendor":
            half_step = 1 if block_key in ("afternoon", "extracurricular", "evening", "night") else 0
            idx = (_deterministic_seed_int(seed_key) + day_offset + half_step) % len(route)
            return _maybe_pivot_winter_work_node(route[idx], eff, shift_key, calendar_ctx)
        idx = (_deterministic_seed_int(seed_key) + day_offset) % len(route)
        return _maybe_pivot_winter_work_node(route[idx], eff, shift_key, calendar_ctx)
    raw_wp = str(eff.get("workplace_node_id") or basic.get("workplace_node_id") or "").strip()
    return _maybe_pivot_winter_work_node(raw_wp, eff, shift_key, calendar_ctx)


def _resolve_secondary_station_node(
    eff: Mapping[str, Any],
    shift_key: str,
    work_node: str,
    current_day: int,
    *,
    scen_key: str = "",
    calendar_ctx: Any = None,
) -> str:
    """Return secondary teaching station for day-shift weekday class blocks, else ''."""
    if shift_key != "day" or not work_node:
        return ""
    if is_weekend(current_day) or _is_campus_school_break(calendar_ctx):
        return ""
    basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    sec_node = str(eff.get("secondary_station_node_id") or basic.get("secondary_station_node_id") or "").strip()
    if not sec_node or sec_node == work_node:
        return ""
    sec_sched = str(eff.get("secondary_station_schedule") or basic.get("secondary_station_schedule") or "").strip().lower()
    if not sec_sched:
        slot_key = str(basic.get("venue_slot_key") or eff.get("venue_slot_key") or "").strip().lower()
        role_blob = str(eff.get("role") or basic.get("role") or basic.get("occupation") or "").strip().lower()
        origin_low = str(eff.get("origin") or basic.get("origin") or "").strip().lower()
        is_faculty_slot = bool(
            "teacher" in slot_key
            or "teacher" in role_blob
            or "coach" in role_blob
            or "instructor" in role_blob
            or "professor" in role_blob
            or "faculty" in role_blob
            or (origin_low == "campus_seed" and str(eff.get("grade") or basic.get("grade") or "").strip().lower() == "staff")
            or (is_high_school_setting(scen_key) and "staff_room" in work_node.lower())
        )
        if not is_faculty_slot:
            return ""
        sec_sched = "weekday_class_blocks"
    if sec_sched != "weekday_class_blocks":
        return ""
    return sec_node


def _is_rest_or_off_day(
    eff: Mapping[str, Any],
    profile: Mapping[str, Any],
    current_day: int,
    seed_key: str,
    *,
    scen_key: str = "",
    calendar_ctx: Any = None,
    current_minute: Optional[int] = None,
) -> bool:
    if _is_24h_station(eff):
        return False
    is_break = _is_campus_school_break(calendar_ctx)
    if bool(profile.get("weekday_only")) and (is_weekend(current_day) or is_break):
        return True
    if is_break:
        basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
        origin_low = str(eff.get("origin") or basic.get("origin") or "").strip().lower()
        grade_low = str(eff.get("grade") or basic.get("grade") or "").strip().lower()
        if origin_low == "campus_seed" and grade_low == "staff":
            wp_raw = str(eff.get("workplace_node_id") or basic.get("workplace_node_id") or "").strip()
            if wp_raw:
                eff_scen = scen_key or str(getattr(calendar_ctx, "scen_key", "") or "")
                break_off_nodes = set(_CAMPUS_ACADEMIC_BREAK_OFF_WORKPLACES)
                if eff_scen:
                    break_off_nodes |= {_remap_campus_node(n, eff_scen) for n in _CAMPUS_ACADEMIC_BREAK_OFF_WORKPLACES}
                if wp_raw in break_off_nodes or wp_raw.lower() in break_off_nodes:
                    return True
    if bool(profile.get("supports_rest_day")) and not bool(eff.get("is_unique_proprietor")):
        eff_day = max(1, int(current_day or 1))
        if (
            calendar_ctx is not None
            and getattr(calendar_ctx, "post_midnight_extended", False)
            and current_minute is not None
            and (int(current_minute) % 1440) < max(0, int(getattr(calendar_ctx, "extended_hours_until_minute", 0) or 60))
        ):
            eff_day = max(1, eff_day - 1)
        rest_seed = _deterministic_seed_int(seed_key)
        return ((rest_seed + eff_day) % 7) == 0
    return False


def _resolve_home_node(
    eff: Mapping[str, Any],
    session_id: Optional[int],
    scen_key: str,
    seed_key: str,
) -> str:
    basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    raw_home = str(eff.get("home_node_id") or basic.get("home_node_id") or "").strip()
    if not can_materialize_npc_residence(session_id, eff):
        return SHARED_ABSTRACT_RESIDENCE_NODE
    if raw_home and raw_home != SHARED_ABSTRACT_RESIDENCE_NODE:
        return raw_home
    if session_id:
        try:
            from ..locations.residences import is_adult_special_agent_contact, resolve_agent_residence_blueprint

            if is_adult_special_agent_contact(eff) or bool(eff.get("is_special_agent") or eff.get("is_student_agent")):
                bp = resolve_agent_residence_blueprint(int(session_id), eff, scen_key=scen_key)
                bed_nid = str(bp.get("bedroom_node_id") or "").strip()
                if bed_nid:
                    return bed_nid
            nodes = {n["node_id"]: n for n in db.get_session_world_nodes(int(session_id))}
            for cand in (f"sub_npc_res_{seed_key}", f"fac_npc_res_{seed_key}"):
                if cand in nodes:
                    return cand
        except Exception:
            pass
    return SHARED_ABSTRACT_RESIDENCE_NODE


def _resolve_materialized_unit_rooms(
    home_node: str,
    nodes_by_id: Mapping[str, Any] | None,
    session_id: Optional[int],
) -> tuple[str, str, str]:
    """Return (awake_node_id, sleep_node_id, kitchen_node_id) for materialized unit containers."""
    hn = str(home_node or "").strip()
    if not hn or hn == SHARED_ABSTRACT_RESIDENCE_NODE:
        return hn, hn, hn
    eff_map: Mapping[str, Any] | None = nodes_by_id if isinstance(nodes_by_id, Mapping) and nodes_by_id else None
    if eff_map is None and session_id:
        try:
            raw_nodes = db.get_session_world_nodes(int(session_id)) or []
            eff_map = {str(n["node_id"]): n for n in raw_nodes if isinstance(n, Mapping) and n.get("node_id")}
        except Exception:
            eff_map = None
    if not eff_map:
        return hn, hn, hn
    unit_node = eff_map.get(hn)
    if not isinstance(unit_node, Mapping):
        return hn, hn, hn
    from ..locations.room_tree import (
        CONTAINER_SPACE_ROLES,
        _parse_state_json,
        get_children_in_memory,
        get_node_space_role,
        resolve_landing_node_id,
    )
    if get_node_space_role(unit_node) not in CONTAINER_SPACE_ROLES:
        return hn, hn, hn
    children = [
        c for c in get_children_in_memory(hn, eff_map)
        if str(c.get("node_type") or "").upper() == "ROOM"
    ]
    if not children and _parse_state_json(unit_node).get("unit_materialized") is not True:
        return hn, hn, hn
    living_cand = f"{hn}__living_room"
    awake_nid = living_cand if living_cand in eff_map else resolve_landing_node_id(hn, eff_map)
    kitchen_cand = f"{hn}__kitchen"
    kitchen_nid = kitchen_cand if kitchen_cand in eff_map else awake_nid
    bedroom_cand = f"{hn}__bedroom"
    if bedroom_cand in eff_map:
        sleep_nid = bedroom_cand
    else:
        bed_child = next(
            (
                str(c.get("node_id") or "")
                for c in children
                if str(c.get("privacy_level") or "").strip().lower() == "private"
                and "bed" in f"{c.get('node_id') or ''} {c.get('name') or ''}".lower()
            ),
            "",
        )
        sleep_nid = bed_child or awake_nid
    if not awake_nid or awake_nid == hn:
        return hn, hn, hn
    return awake_nid, (sleep_nid or awake_nid), (kitchen_nid or awake_nid)


def _apply_unit_home_room_staging(
    schedule: Dict[str, str],
    home_node: str,
    awake_home_node: str,
    sleep_home_node: str,
    *,
    kitchen_home_node: str = "",
    current_minute: Optional[int] = None,
    sleep_windows: list[tuple[int, int]] | None = None,
    phase_key: str = "",
    canon_key: str = "",
    nodes_by_id: Optional[Mapping[str, Any]] = None,
) -> Dict[str, str]:
    """Map home entries to kitchen (meal hours), living room (awake), or bedroom (asleep; never for player house)."""
    if not home_node:
        return schedule
    is_asleep_now = bool(
        current_minute is not None
        and sleep_windows
        and _in_windows(int(current_minute) % 1440, sleep_windows)
    )
    in_meal_now = bool(not is_asleep_now and is_household_meal_minute(current_minute))

    if home_node in ("loc_player_house", "sub_player_bedroom"):
        awake_target = resolve_player_house_family_room(
            None, nodes_by_id, is_asleep=False
        )
        sleep_target = resolve_player_house_family_room(
            None, nodes_by_id, is_asleep=True
        )
        meal_target = resolve_player_house_family_room(
            current_minute, nodes_by_id, is_asleep=is_asleep_now
        )
        out = dict(schedule)
        for blk, val in out.items():
            if val not in ("loc_player_house", "sub_player_bedroom"):
                continue
            if current_minute is not None and blk in (phase_key, canon_key):
                out[blk] = meal_target
            elif blk in ("night", "late_night"):
                out[blk] = sleep_target
            else:
                out[blk] = awake_target
        return out

    if awake_home_node == home_node:
        return schedule
    eff_kitchen = kitchen_home_node or awake_home_node
    out = dict(schedule)
    for blk, val in out.items():
        if val != home_node:
            continue
        if current_minute is not None and blk in (phase_key, canon_key):
            if is_asleep_now:
                out[blk] = sleep_home_node
            elif in_meal_now:
                out[blk] = eff_kitchen
            else:
                out[blk] = awake_home_node
        elif blk in ("night", "late_night"):
            out[blk] = sleep_home_node
        else:
            out[blk] = awake_home_node
    return out


def resolve_anchor_schedule_nodes(
    npc: Mapping[str, Any],
    current_day: int = 1,
    scen_key: str = "fantasy",
    session_id: Optional[int] = None,
    current_minute: Optional[int] = None,
    *,
    calendar_ctx: Any = None,
    has_late_coworker: Optional[bool] = None,
    nodes_by_id: Optional[Mapping[str, Any]] = None,
) -> Optional[Dict[str, str]]:
    """
    Resolves canonical 8-block anchor-node schedule (morning, lunch, afternoon, evening,
    night, commute, class_afternoon, extracurricular) for world-roster NPCs, returning
    None for legacy High School / Folklore / Anomalous NPCs.
    """
    if not isinstance(npc, Mapping):
        return None

    eff, db_row = _merge_roster_context(npc, session_id)
    if not _is_anchor_npc(eff, db_row):
        return None

    basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    seed_key = _canonical_seed_key(eff)
    route = _parse_roaming_route(eff.get("roaming_route") or basic.get("roaming_route"))
    shift_key = _normalize_shift_profile(eff.get("shift_profile") or basic.get("shift_profile"), has_route=bool(route))
    profile = SHIFT_PROFILES[shift_key]

    work_node = _resolve_active_work_node(eff, current_day, seed_key, shift_key=shift_key, calendar_ctx=calendar_ctx)
    work_windows, hangout_windows, sleep_windows = _effective_shift_windows(shift_key, profile, eff)
    work_windows, hangout_windows, sleep_windows = _apply_seasonal_shift_windows(
        shift_key,
        work_windows,
        hangout_windows,
        sleep_windows,
        eff,
        work_node,
        calendar_ctx=calendar_ctx,
    )
    work_windows, hangout_windows, sleep_windows = _apply_extended_festival_shift_windows(
        shift_key,
        work_windows,
        hangout_windows,
        sleep_windows,
        eff,
        scen_key,
        work_node,
        calendar_ctx=calendar_ctx,
        has_late_coworker=has_late_coworker,
    )
    hangout_node = str(eff.get("hangout_node_id") or basic.get("hangout_node_id") or "").strip()
    home_node = _resolve_home_node(eff, session_id, scen_key, seed_key)

    # Inactive staff take precedence over 24h station duty
    if _is_inactive_staff(eff):
        return {block: home_node for block in _BLOCK_ORDER}

    if _is_24h_station(eff) and work_node:
        return {block: work_node for block in _BLOCK_ORDER}

    origin_low = str(eff.get("origin") or basic.get("origin") or "").strip().lower()
    grade_low = str(eff.get("grade") or basic.get("grade") or "").strip().lower()
    eff_nodes_map: Optional[Mapping[str, Any]] = (
        nodes_by_id
        if isinstance(nodes_by_id, Mapping)
        else (getattr(calendar_ctx, "nodes_by_id", None) if calendar_ctx is not None else None)
    )
    def _finalize_home_room_staging(
        sched_map: Dict[str, str],
        eff_sleep_windows: list[tuple[int, int]],
    ) -> Dict[str, str]:
        local_nodes_map: Optional[Mapping[str, Any]] = eff_nodes_map
        if (
            local_nodes_map is None
            and session_id
            and home_node
            and home_node != SHARED_ABSTRACT_RESIDENCE_NODE
        ):
            try:
                raw_nodes = db.get_session_world_nodes(int(session_id)) or []
                local_nodes_map = {
                    str(n["node_id"]): n
                    for n in raw_nodes
                    if isinstance(n, Mapping) and n.get("node_id")
                }
            except Exception:
                local_nodes_map = None
        awake_home_nid, sleep_home_nid, kitchen_home_nid = _resolve_materialized_unit_rooms(
            home_node, local_nodes_map, session_id
        )
        if awake_home_nid == home_node and home_node not in ("loc_player_house", "sub_player_bedroom"):
            return sched_map
        eff_phase_k = ""
        eff_canon_k = ""
        if current_minute is not None:
            sm_u = int(current_minute) % 1440
            eff_phase_k = get_detailed_npc_time_phase(
                sm_u, current_day=int(current_day or 1), scen_key=scen_key, calendar_ctx=calendar_ctx
            )
            eff_canon_k = get_time_block_key(sm_u)
        return _apply_unit_home_room_staging(
            sched_map,
            home_node,
            awake_home_nid,
            sleep_home_nid,
            kitchen_home_node=kitchen_home_nid,
            current_minute=current_minute,
            sleep_windows=eff_sleep_windows,
            phase_key=eff_phase_k,
            canon_key=eff_canon_k,
            nodes_by_id=local_nodes_map,
        )

    if origin_low == "campus_seed" and grade_low != "staff" and is_high_school_setting(scen_key):
        stu_sched = _resolve_campus_seed_student_schedule(
            eff,
            current_day=int(current_day or 1),
            scen_key=scen_key,
            current_minute=current_minute,
            session_id=session_id,
            home_node=home_node,
            seed_key=seed_key,
            work_node=work_node,
            hangout_node=hangout_node,
            calendar_ctx=calendar_ctx,
            nodes_by_id=eff_nodes_map,
        )
        return _finalize_home_room_staging(stu_sched, sleep_windows)

    if grade_low == "youth peer" and shift_key == "pedestrian":
        yp_sched = _resolve_youth_peer_schedule(
            eff,
            current_day=int(current_day or 1),
            scen_key=scen_key,
            current_minute=current_minute,
            home_node=home_node,
            seed_key=seed_key,
            calendar_ctx=calendar_ctx,
        )
        return _finalize_home_room_staging(yp_sched, sleep_windows)

    off_day = _is_rest_or_off_day(
        eff,
        profile,
        current_day,
        seed_key,
        scen_key=scen_key,
        calendar_ctx=calendar_ctx,
        current_minute=current_minute,
    )
    wake_shift = get_npc_morning_after_wake_shift(
        calendar_ctx,
        eff,
        on_rest_day=off_day,
        shift_profile=shift_key,
    )
    work_windows, hangout_windows, sleep_windows = _apply_morning_after_wake_shift_windows(
        shift_key,
        work_windows,
        hangout_windows,
        sleep_windows,
        eff,
        wake_shift,
    )
    fallback_hangout = hangout_node or (work_node if shift_key in ("roaming_merchant", "street_vendor", "pedestrian") else home_node)

    if shift_key == "street_vendor" and bool(eff.get("nocturnal") or basic.get("nocturnal")):
        roles = dict(_NOCTURNAL_VENDOR_ROLES)
    else:
        roles = dict(_STATIC_BLOCK_ROLES[shift_key])
    secondary_node = ""
    if off_day:
        for blk, r in list(roles.items()):
            if r == "work":
                roles[blk] = "hangout"
    else:
        secondary_node = _resolve_secondary_station_node(
            eff,
            shift_key,
            work_node,
            current_day,
            scen_key=scen_key,
            calendar_ctx=calendar_ctx,
        )
        if secondary_node:
            # Morning prep (07:00-07:59) puts faculty at their primary staff room.
            roles["commute"] = "work"

    pt_venue = ""
    if current_minute is not None:
        safe_min = int(current_minute) % 1440
        phase_key = get_detailed_npc_time_phase(
            safe_min, current_day=int(current_day or 1), scen_key=scen_key, calendar_ctx=calendar_ctx
        )
        canon_key = get_time_block_key(safe_min)
        if not off_day and (_in_windows(safe_min, work_windows) or (secondary_node and 420 <= safe_min < 480)):
            role_now = "work"
        elif _in_windows(safe_min, hangout_windows) or (
            off_day and not _in_windows(safe_min, sleep_windows)
        ):
            role_now = "hangout"
        else:
            role_now = "home"
        roles[phase_key] = role_now
        roles[canon_key] = role_now
        if basic.get("part_time_shift"):
            from mechanics.characters.rosters.town_roster import is_student_on_part_time_shift, remap_town_node_for_scenario
            pt_spec = is_student_on_part_time_shift(
                eff, current_day, safe_min, session_id=int(session_id or 0), calendar_ctx=calendar_ctx
            )
            if pt_spec and pt_spec.get("venue_node_id"):
                pt_venue = remap_town_node_for_scenario(str(pt_spec["venue_node_id"]), scen_key)

    schedule: Dict[str, str] = {}
    seed_int = _deterministic_seed_int(seed_key)
    for block in _BLOCK_ORDER:
        role_b = roles[block]
        if role_b == "work":
            blk_work = _resolve_active_work_node(
                eff, current_day, seed_key, block_key=block, shift_key=shift_key, calendar_ctx=calendar_ctx
            )
            if secondary_node and (
                block in ("morning", "class_afternoon")
                or (block == "afternoon" and current_minute is not None and 780 <= (int(current_minute) % 1440) < 900)
            ):
                schedule[block] = secondary_node
            else:
                schedule[block] = blk_work or work_node or fallback_hangout or home_node
        elif role_b == "hangout":
            hb_node = ""
            if eff_nodes_map and block in ("morning", "lunch", "class_afternoon", "extracurricular", "afternoon", "evening") and (
                off_day or block in ("afternoon", "evening", "extracurricular")
            ):
                hb_node = select_hobby_roam_node(
                    eff,
                    scen_key=scen_key,
                    seed_int=seed_int,
                    block_key=block,
                    current_day=current_day,
                    nodes_by_id=eff_nodes_map,
                )
            schedule[block] = hb_node or fallback_hangout or home_node
        else:
            schedule[block] = home_node
    if pt_venue and current_minute is not None:
        safe_min = int(current_minute) % 1440
        schedule[
            get_detailed_npc_time_phase(
                safe_min, current_day=int(current_day or 1), scen_key=scen_key, calendar_ctx=calendar_ctx
            )
        ] = pt_venue
        schedule[get_time_block_key(safe_min)] = pt_venue
    return _finalize_home_room_staging(schedule, sleep_windows)


def is_npc_on_active_shift(
    npc: Mapping[str, Any],
    current_minute: int = 600,
    current_day: int = 1,
    scen_key: str = "fantasy",
    session_id: Optional[int] = None,
    *,
    calendar_ctx: Any = None,
    has_late_coworker: Optional[bool] = None,
) -> Tuple[bool, str]:
    """
    Checks whether an anchor-scheduled NPC is currently working on shift at `current_minute`.
    Returns (True, active_work_node_id) or (False, "").
    """
    if not isinstance(npc, Mapping):
        return False, ""

    eff, db_row = _merge_roster_context(npc, session_id)
    if not _is_anchor_npc(eff, db_row):
        return False, ""
    if _is_inactive_staff(eff):
        return False, ""

    basic = eff.get("basic_info") if isinstance(eff.get("basic_info"), Mapping) else {}
    safe_min = int(current_minute) % 1440
    if basic.get("part_time_shift"):
        from mechanics.characters.rosters.town_roster import is_student_on_part_time_shift, remap_town_node_for_scenario
        pt_spec = is_student_on_part_time_shift(
            eff, current_day, safe_min, session_id=int(session_id or 0), calendar_ctx=calendar_ctx
        )
        if pt_spec and pt_spec.get("venue_node_id"):
            return True, remap_town_node_for_scenario(str(pt_spec["venue_node_id"]), scen_key)

    seed_key = _canonical_seed_key(eff)
    origin_low_shift = str(eff.get("origin") or basic.get("origin") or "").strip().lower()
    grade_low_shift = str(eff.get("grade") or basic.get("grade") or "").strip().lower()
    if origin_low_shift == "campus_seed" and grade_low_shift != "staff" and is_high_school_setting(scen_key):
        # Campus students follow the granular commute/class/club phase map from
        # `resolve_anchor_schedule_nodes`; their club room is NOT a work shift during class hours.
        return False, ""
    route = _parse_roaming_route(eff.get("roaming_route") or basic.get("roaming_route"))
    shift_key = _normalize_shift_profile(eff.get("shift_profile") or basic.get("shift_profile"), has_route=bool(route))
    profile = SHIFT_PROFILES[shift_key]
    canon_block = get_time_block_key(safe_min)
    work_node = _resolve_active_work_node(
        eff, current_day, seed_key, block_key=canon_block, shift_key=shift_key, calendar_ctx=calendar_ctx
    )
    if not work_node:
        return False, ""

    if _is_24h_station(eff):
        return True, work_node

    work_windows, hangout_windows, sleep_windows = _effective_shift_windows(shift_key, profile, eff)
    work_windows, hangout_windows, sleep_windows = _apply_seasonal_shift_windows(
        shift_key,
        work_windows,
        hangout_windows,
        sleep_windows,
        eff,
        work_node,
        calendar_ctx=calendar_ctx,
    )
    work_windows, _, sleep_windows = _apply_extended_festival_shift_windows(
        shift_key,
        work_windows,
        hangout_windows,
        sleep_windows,
        eff,
        scen_key,
        work_node,
        calendar_ctx=calendar_ctx,
        has_late_coworker=has_late_coworker,
    )

    grade_low = str(eff.get("grade") or basic.get("grade") or "").strip().lower()
    if grade_low == "youth peer" and shift_key == "pedestrian":
        is_truant = bool(eff.get("is_truant_peer") or basic.get("is_truant_peer"))
        is_brk_or_wknd = is_weekend(current_day) or _is_campus_school_break(calendar_ctx)
        wake_shift_yp = get_npc_morning_after_wake_shift(
            calendar_ctx, eff, on_rest_day=is_brk_or_wknd, shift_profile="pedestrian"
        )
        if not is_brk_or_wknd:
            if safe_min < 420 or safe_min >= 1260 or (480 <= safe_min < 780) or (780 <= safe_min < 900 and not is_truant):
                return False, ""
        else:
            if safe_min < (480 + wake_shift_yp) or safe_min >= 1260:
                return False, ""
        return True, work_node

    off_day_shift = _is_rest_or_off_day(
        eff,
        profile,
        current_day,
        seed_key,
        scen_key=scen_key,
        calendar_ctx=calendar_ctx,
        current_minute=safe_min,
    )
    if off_day_shift:
        return False, ""

    secondary_node = _resolve_secondary_station_node(
        eff,
        shift_key,
        work_node,
        current_day,
        scen_key=scen_key,
        calendar_ctx=calendar_ctx,
    )
    if secondary_node:
        if 420 <= safe_min < 480:
            return True, work_node
        if (480 <= safe_min < 720) or (780 <= safe_min < 900):
            return True, secondary_node

    wake_shift_ped = get_npc_morning_after_wake_shift(
        calendar_ctx, eff, on_rest_day=False, shift_profile=shift_key
    )
    if shift_key == "pedestrian" and wake_shift_ped > 0:
        work_windows, _, _ = _apply_morning_after_wake_shift_windows(
            shift_key, work_windows, hangout_windows, sleep_windows, eff, wake_shift_ped
        )

    if _in_windows(safe_min, work_windows):
        return True, work_node

    return False, ""


def resolve_counter_clerk_handoff(
    facility_node_id: str,
    adult_staff: List[Mapping[str, Any]],
    student_overlays: List[Mapping[str, Any]],
    *,
    current_day: int,
    current_minute: int,
    scen_key: str = "high_school_drama",
    session_id: Optional[int] = None,
    calendar_ctx: Any = None,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """Hand off a commercial counter between a student part-time overlay and the adult base clerk.

    Student staffs M/W/F or T/Th 17:00-21:30 and assigned weekend 12:00-17:00 unless
    past 21:30 curfew, on an off-day, `in_party`/inactive, or committed on a date;
    otherwise the adult shift clerk covers seamlessly.
    """
    from mechanics.characters.rosters.employment_policy import (
        collect_excluded_special_agent_keys,
        is_special_agent_npc,
    )
    from mechanics.characters.rosters.town_roster import (
        is_student_on_part_time_shift,
        remap_town_node_for_scenario,
    )
    from db.social.roster_adapters import slugify_npc_id

    target_nid = str(facility_node_id or "").strip()
    safe_day = max(1, int(current_day or 1))
    safe_min = int(current_minute if current_minute is not None else 600) % 1440
    eff_sid = int(session_id or 0)
    excl_ids, excl_names = collect_excluded_special_agent_keys(eff_sid) if eff_sid > 0 else (set(), set())

    for stu in student_overlays:
        if not isinstance(stu, Mapping):
            continue
        if _is_inactive_staff(stu) or is_special_agent_npc(stu):
            continue
        stu_id = str(stu.get("npc_id") or "").strip().lower()
        stu_slug = slugify_npc_id(stu_id or stu.get("name"))
        stu_name = str(stu.get("name") or "").strip().lower()
        if stu_id in excl_ids or stu_slug in excl_ids or slugify_npc_id(stu_name) in excl_ids or stu_name in excl_names:
            continue
        stu_basic = stu.get("basic_info") if isinstance(stu.get("basic_info"), Mapping) else {}
        pt_nid = str(stu.get("part_time_node_id") or stu_basic.get("part_time_node_id") or "").strip()
        if pt_nid and target_nid and remap_town_node_for_scenario(pt_nid, scen_key) != target_nid:
            continue
        pt_spec = is_student_on_part_time_shift(
            dict(stu),
            safe_day,
            safe_min,
            session_id=eff_sid,
            calendar_ctx=calendar_ctx,
        )
        if not pt_spec:
            continue
        spec_nid = remap_town_node_for_scenario(str(pt_spec.get("venue_node_id") or pt_nid), scen_key)
        if not target_nid or spec_nid == target_nid:
            return dict(stu), "part_time_staff"

    if adult_staff:
        chosen = next(
            (s for s in adult_staff if str(s.get("origin") or "").strip().lower() == "replacement_hire"),
            adult_staff[0],
        )
        reason = "replacement_hired" if str(chosen.get("origin") or "").strip().lower() == "replacement_hire" else "active_staff"
        return dict(chosen), reason

    return None, ""


def resolve_anchor_effective_node(
    npc: Mapping[str, Any],
    current_day: int = 1,
    current_minute: int = 480,
    scen_key: str = "fantasy",
    session_id: Optional[int] = None,
    *,
    calendar_ctx: Any = None,
    has_late_coworker: Optional[bool] = None,
    active_events: Any = None,
) -> Tuple[Optional[Dict[str, str]], Tuple[bool, str], str, Optional[Dict[str, Any]]]:
    """Resolve effective schedule, active shift, and calendar/weather redirect in one pass."""
    if not isinstance(npc, Mapping):
        return None, (False, ""), "", None

    eff, db_row = _merge_roster_context(npc, session_id)
    if not _is_anchor_npc(eff, db_row):
        return None, (False, ""), "", None

    eff_merged = dict(eff)
    eff_merged["_roster_premerged"] = True

    anchor_nodes = resolve_anchor_schedule_nodes(
        eff_merged,
        current_day=current_day,
        scen_key=scen_key,
        session_id=session_id,
        current_minute=current_minute,
        calendar_ctx=calendar_ctx,
        has_late_coworker=has_late_coworker,
    )
    if anchor_nodes is None:
        return None, (False, ""), "", None

    shift_res = is_npc_on_active_shift(
        eff_merged,
        current_minute=current_minute,
        current_day=current_day,
        scen_key=scen_key,
        session_id=session_id,
        calendar_ctx=calendar_ctx,
        has_late_coworker=has_late_coworker,
    )
    on_shift, shift_nid = bool(shift_res[0]), str(shift_res[1] or "")

    if (
        calendar_ctx is None
        or getattr(calendar_ctx, "is_temporal_stasis", False)
        or _is_inactive_staff(eff_merged)
        or _is_24h_station(eff_merged)
    ):
        return anchor_nodes, (on_shift, shift_nid), "", None

    basic = eff_merged.get("basic_info") if isinstance(eff_merged.get("basic_info"), Mapping) else {}
    safe_min = int(current_minute if current_minute is not None else 480) % 1440
    phase_key = get_detailed_npc_time_phase(
        safe_min,
        current_day=int(current_day or 1),
        scen_key=scen_key,
        calendar_ctx=calendar_ctx,
    )
    canon_key = get_time_block_key(safe_min)
    base_nid = str(anchor_nodes.get(phase_key) or anchor_nodes.get(canon_key) or "").strip()

    origin_low = str(eff_merged.get("origin") or basic.get("origin") or "").strip().lower()
    grade_low = str(eff_merged.get("grade") or basic.get("grade") or "").strip().lower()
    is_break = _is_campus_school_break(calendar_ctx)
    in_mandatory_class = bool(
        origin_low == "campus_seed"
        and grade_low != "staff"
        and is_high_school_setting(scen_key)
        and not is_weekend(current_day)
        and not is_break
        and 480 <= safe_min < 900
        and not on_shift
    )

    route = _parse_roaming_route(eff_merged.get("roaming_route") or basic.get("roaming_route"))
    shift_key = _normalize_shift_profile(eff_merged.get("shift_profile") or basic.get("shift_profile"), has_route=bool(route))
    is_outdoor_mobile = shift_key in _OUTDOOR_MOBILE_SHIFTS
    is_stationary_on_shift = bool(on_shift and not is_outdoor_mobile)

    redir_nid, ov_reason, ov_meta = resolve_npc_calendar_redirect(
        calendar_ctx,
        eff_merged,
        base_nid,
        in_mandatory_class=in_mandatory_class,
        is_stationary_on_shift=is_stationary_on_shift,
        is_on_shift=on_shift,
        active_events=active_events,
    )
    if (not ov_reason or not redir_nid) and is_winter_season(calendar_ctx):
        unpivoted_nodes = resolve_anchor_schedule_nodes(
            eff_merged,
            current_day=current_day,
            scen_key=scen_key,
            session_id=session_id,
            current_minute=current_minute,
            calendar_ctx=None,
            has_late_coworker=has_late_coworker,
        )
        raw_unpivoted_nid = str(
            (unpivoted_nodes or {}).get(phase_key) or (unpivoted_nodes or {}).get(canon_key) or ""
        ).strip()
        if (
            raw_unpivoted_nid
            and base_nid
            and raw_unpivoted_nid != base_nid
            and raw_unpivoted_nid in ("loc_seaside_cafe", "loc_pool")
        ):
            ov_reason = "winter_seasonal_pivot"
            redir_nid = base_nid
            ov_meta = {"keep_on_shift": bool(on_shift), "origin_node_id": raw_unpivoted_nid}
    if not ov_reason or not redir_nid:
        return anchor_nodes, (on_shift, shift_nid), "", None

    eff_nodes = dict(anchor_nodes)
    eff_nodes[phase_key] = redir_nid
    eff_nodes[canon_key] = redir_nid

    if ov_reason == "storm_shelter":
        keep_on_shift = bool((ov_meta or {}).get("keep_on_shift"))
        if keep_on_shift and shift_key in ("street_vendor", "roaming_merchant") and on_shift:
            shift_nid = redir_nid
        elif is_outdoor_mobile:
            on_shift, shift_nid = False, ""
    elif ov_reason == "winter_seasonal_pivot" and bool((ov_meta or {}).get("keep_on_shift")) and on_shift:
        shift_nid = redir_nid
    elif ov_reason == "festival_hub" and shift_key in ("street_vendor", "roaming_merchant") and on_shift:
        shift_nid = redir_nid

    return eff_nodes, (on_shift, shift_nid), ov_reason, ov_meta
