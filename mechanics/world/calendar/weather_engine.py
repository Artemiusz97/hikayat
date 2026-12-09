"""Deterministic multi-period weather Markov simulation, overlays, and indoor/stasis resolution."""
from __future__ import annotations

import hashlib
import random
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from content.data_paths import load_calendar_weather_catalog

from .calendar_engine import resolve_calendar_date
from .festival_engine import get_festival_weather_bias, has_active_landmark_festival
from .constants import (
    DAYS_OF_WEEK,
    DAYS_OF_WEEK_SHORT,
    DEFAULT_SEASON_LENGTH,
    SEASONS,
    SPIRIT_REALM_ID,
    WEATHER_ARCHETYPES,
    WEATHER_PERIODS,
    get_weather_period_for_minute,
    normalize_season_key,
    normalize_season_length,
    parse_calendar_state,
)

_LANDMARK_EXTREME_DOWNGRADE: Dict[str, str] = {
    "blizzard": "light_snow",
    "heavy_snow": "light_snow",
    "thunderstorm": "light_rain",
    "heavy_rain": "light_rain",
    "heatwave": "partly_cloudy",
}

_MULTIWORD_INDOOR_PHRASES: Tuple[str, ...] = (
    "ship bridge",
    "command bridge",
    "bridge deck",
    "observation deck",
    "waiting room",
    "control room",
    "living room",
    "common room",
    "locker room",
    "dining hall",
    "taproom & hearth",
)

_OUTDOOR_LEAF_WORDS = frozenset({
    "courtyard",
    "plaza",
    "square",
    "street",
    "avenue",
    "road",
    "alley",
    "park",
    "rooftop",
    "roof",
    "meadow",
    "forest",
    "woods",
    "trail",
    "path",
    "garden",
    "field",
    "beach",
    "shore",
    "pier",
    "dock",
    "gate",
    "quad",
    "balcony",
    "terrace",
    "veranda",
    "camp",
    "wilderness",
    "moor",
    "bridge",
    "crossing",
    "lawn",
    "market",
    "promenade",
    "exterior",
    "outdoors",
    "outside",
    "glade",
    "riverbank",
    "clearing",
})

_INDOOR_LEAF_WORDS = frozenset({
    "bunker",
    "vault",
    "dungeon",
    "cavern",
    "cave",
    "tunnel",
    "subway",
    "station",
    "corridor",
    "hallway",
    "room",
    "classroom",
    "homeroom",
    "office",
    "dorm",
    "dormitory",
    "bedroom",
    "kitchen",
    "kitchenette",
    "bathroom",
    "shower",
    "tavern",
    "taproom",
    "inn",
    "library",
    "archives",
    "stacks",
    "laboratory",
    "lab",
    "clinic",
    "infirmary",
    "hospital",
    "ward",
    "cafeteria",
    "canteen",
    "gym",
    "basement",
    "cellar",
    "attic",
    "hall",
    "chamber",
    "chambers",
    "throne",
    "lobby",
    "foyer",
    "cockpit",
    "cabin",
    "deckhouse",
    "warehouse",
    "store",
    "shop",
    "cafe",
    "restaurant",
    "cathedral",
    "church",
    "temple",
    "sanctuary",
    "atelier",
    "studio",
    "auditorium",
    "inside",
    "indoors",
    "interior",
    "quarters",
    "suite",
    "apartment",
    "house",
    "home",
    "study",
    "lounge",
    "pavilion",
    "istana",
    "manor",
    "crypt",
    "morgue",
    "galley",
    "stateroom",
    "locker",
    "elevator",
    "underground",
    "sublevel",
    "sealed",
    "shelter",
})


def _blake2b_seed(*parts: Any) -> int:
    """Return a deterministic 64-bit unsigned integer seed via BLAKE2b (never touches global RNG)."""
    h = hashlib.blake2b(digest_size=8)
    for part in parts:
        h.update(str(part).encode("utf-8", errors="replace"))
        h.update(b"\x1f")
    return int.from_bytes(h.digest(), "big")


def resolve_overlay_profile(scenario_key: str, *, realm_id: str = "") -> str:
    """Map `(scenario_key, realm_id)` onto one of the 6 catalog genre/realm weather overlays."""
    clean_realm = str(realm_id or "").strip().lower()
    if clean_realm:
        overlays = load_calendar_weather_catalog().get("genre_overlays") or {}
        for profile_key, spec in overlays.items():
            realm_ids = [str(r).strip().lower() for r in (spec.get("realm_ids") or [])]
            if clean_realm in realm_ids:
                return str(profile_key)
        if clean_realm == SPIRIT_REALM_ID or "spirit" in clean_realm:
            return "spirit_realm"

    scen = str(scenario_key or "fantasy").strip().lower()
    overlays = load_calendar_weather_catalog().get("genre_overlays") or {}
    for profile_key, spec in overlays.items():
        if scen in [str(s).strip().lower() for s in (spec.get("scenarios") or [])]:
            return str(profile_key)

    if any(tok in scen for tok in ("post_apoc", "postapoc", "apocalypse", "fallout")):
        return "post_apoc"
    if "cyber" in scen:
        return "cyberpunk"
    if any(tok in scen for tok in ("dark_fantasy", "darkfantasy", "grimdark")):
        return "dark_fantasy"
    if any(tok in scen for tok in ("sci_fi", "scifi", "space")):
        return "sci_fi"
    return "standard"


def should_show_numeric_temp(scenario_key: str, *, realm_id: str = "") -> bool:
    """Return True when numeric `°C` readings belong in the setting; False for pure fantasy/spirit."""
    clean_realm = str(realm_id or "").strip().lower()
    if clean_realm == SPIRIT_REALM_ID or "spirit" in clean_realm:
        return False

    catalog = load_calendar_weather_catalog()
    scen = str(scenario_key or "fantasy").strip().lower()
    if scen in {str(s).strip().lower() for s in (catalog.get("qualitative_only_scenarios") or [])}:
        return False
    if scen in {str(s).strip().lower() for s in (catalog.get("numeric_temp_scenarios") or [])}:
        return True

    modern_tokens = (
        "high_school",
        "school",
        "slice_of_life",
        "anomalous",
        "incursion",
        "cyber",
        "sci_fi",
        "scifi",
        "space",
        "steampunk",
        "post_apoc",
        "postapoc",
        "apocalypse",
        "modern",
        "urban",
    )
    if any(tok in scen for tok in modern_tokens):
        return True
    return False


def is_scene_sheltered_or_indoor(
    session: Mapping[str, Any] | None,
    *,
    current_node: Mapping[str, Any] | None = None,
    location: str = "",
    realm_id: str = "",
) -> bool:
    """Detect whether the current location is sheltered/indoor from node metadata or 3-tier path."""
    if isinstance(current_node, Mapping) and current_node.get("is_enclosed") is not None:
        try:
            return bool(int(current_node["is_enclosed"]))
        except (TypeError, ValueError):
            return bool(current_node["is_enclosed"])

    loc_raw = str(location or (session or {}).get("location") or "").strip().lower()
    if not loc_raw:
        return False

    segments = [s.strip() for s in re.split(r"➔|->|\|", loc_raw) if s.strip()]
    leaf = segments[-1] if segments else loc_raw

    for phrase in _MULTIWORD_INDOOR_PHRASES:
        if phrase in leaf:
            return True

    leaf_words = set(re.findall(r"[a-z]+", leaf))
    if leaf_words & _OUTDOOR_LEAF_WORDS:
        return False

    if leaf_words & _INDOOR_LEAF_WORDS:
        return True

    full_words = set(re.findall(r"[a-z]+", loc_raw))
    if not (leaf_words & _OUTDOOR_LEAF_WORDS) and (full_words & _INDOOR_LEAF_WORDS):
        return True

    return False


def _resolve_feel_band(temp_c: int, catalog: Mapping[str, Any]) -> Dict[str, str]:
    bands = catalog.get("feel_bands") or []
    for band in bands:
        max_c = band.get("max_c")
        if max_c is None or temp_c <= int(max_c):
            key = str(band.get("key") or "mild")
            return {"key": key, "label": str(band.get("label") or key.capitalize())}
    return {"key": "mild", "label": "Mild"}


def _weighted_choice(rng: random.Random, candidates: Sequence[str], weights: Sequence[float]) -> str:
    total = sum(w for w in weights if w > 0.0)
    if total <= 0.0:
        return candidates[0]
    pick = rng.uniform(0.0, total)
    acc = 0.0
    for item, weight in zip(candidates, weights):
        if weight <= 0.0:
            continue
        acc += weight
        if pick <= acc:
            return item
    return candidates[-1]


def _pick_initial_archetype(
    rng: random.Random,
    season_priors: Mapping[str, Any],
    overlay_mults: Mapping[str, Any],
) -> str:
    weights: List[float] = []
    for arch in WEATHER_ARCHETYPES:
        base_w = float(season_priors.get(arch, 0.0) or 0.0)
        mult_w = float(overlay_mults.get(arch, 1.0) if arch in overlay_mults else 1.0)
        weights.append(max(0.0, base_w * mult_w))
    if sum(weights) <= 0.0:
        return "clear"
    return _weighted_choice(rng, WEATHER_ARCHETYPES, weights)


def _step_markov_archetype(
    rng: random.Random,
    prev_arch: str,
    season_priors: Mapping[str, Any],
    overlay_mults: Mapping[str, Any],
    transitions: Mapping[str, Any],
    *,
    period_bias: Optional[Mapping[str, Any]] = None,
) -> str:
    compat = transitions.get(prev_arch) or {}
    pref_set = {
        str(a).strip().lower()
        for a in ((period_bias or {}).get("preferred") or ())
        if str(a).strip()
    }
    bias_mult = float((period_bias or {}).get("weight_multiplier") or 1.0)
    min_bias_w = float((period_bias or {}).get("min_base_weight") or 0.0)

    weights: List[float] = []
    for cand in WEATHER_ARCHETYPES:
        prior = float(season_priors.get(cand, 0.0) or 0.0)
        mult = float(overlay_mults.get(cand, 1.0) if cand in overlay_mults else 1.0)
        trans_w = float(compat.get(cand, 0.0) or 0.0)
        w = max(0.0, prior * mult * trans_w)
        if cand in pref_set:
            eff_prior = max(prior, 5.0)
            w = max(w * bias_mult, min_bias_w * max(0.3, eff_prior / 10.0))
        weights.append(w)
    if sum(weights) > 0.0:
        return _weighted_choice(rng, WEATHER_ARCHETYPES, weights)
    return _pick_initial_archetype(rng, season_priors, overlay_mults)


def _build_period_entry(
    *,
    period: str,
    archetype: str,
    season_key: str,
    overlay_profile: str,
    temp_c: int,
    show_temp_c: bool,
    catalog: Mapping[str, Any],
) -> Dict[str, Any]:
    archetypes = catalog.get("weather_archetypes") or {}
    base = archetypes.get(archetype) or archetypes.get("clear") or {}
    seasons = catalog.get("seasons") or {}
    season_spec = seasons.get(season_key) or {}
    overlays = catalog.get("genre_overlays") or {}
    overlay_spec = overlays.get(overlay_profile) or {}

    arch_ovr = (overlay_spec.get("archetypes") or {}).get(archetype) or {}
    season_ovr = ((overlay_spec.get("season_archetypes") or {}).get(season_key) or {}).get(archetype) or {}

    particle_kind = str(
        season_ovr.get("particle_kind")
        or arch_ovr.get("particle_kind")
        or (season_spec.get("particle_overrides") or {}).get(archetype)
        or base.get("particle_kind")
        or "none"
    )
    feel = _resolve_feel_band(temp_c, catalog)

    return {
        "period": period,
        "archetype": archetype,
        "overlay_profile": overlay_profile,
        "label": str(season_ovr.get("label") or arch_ovr.get("label") or base.get("default_label") or archetype.replace("_", " ").title()),
        "short_label": str(season_ovr.get("short_label") or arch_ovr.get("short_label") or base.get("default_short_label") or archetype.replace("_", " ").title()),
        "icon_key": str(season_ovr.get("icon_key") or arch_ovr.get("icon_key") or base.get("icon_key") or "sun"),
        "particle_kind": particle_kind,
        "temp_c": int(temp_c),
        "show_temp_c": bool(show_temp_c),
        "feel_band": feel["key"],
        "feel_label": feel["label"],
        "llm_outdoor_cue": str(season_ovr.get("llm_outdoor_cue") or arch_ovr.get("llm_outdoor_cue") or base.get("llm_outdoor_cue") or ""),
        "llm_indoor_cue": str(season_ovr.get("llm_indoor_cue") or arch_ovr.get("llm_indoor_cue") or base.get("llm_indoor_cue") or ""),
        "sdxl_outdoor_tags": str(season_ovr.get("sdxl_outdoor_tags") or arch_ovr.get("sdxl_outdoor_tags") or base.get("sdxl_outdoor_tags") or ""),
        "sdxl_indoor_tags": str(season_ovr.get("sdxl_indoor_tags") or arch_ovr.get("sdxl_indoor_tags") or base.get("sdxl_indoor_tags") or ""),
    }


def _compute_period_temp_c(
    *,
    period: str,
    archetype: str,
    season_spec: Mapping[str, Any],
    day_offset_c: int,
    catalog: Mapping[str, Any],
) -> int:
    ranges = season_spec.get("base_temp_c") or {}
    bounds = ranges.get(period) or [12, 18]
    lo = int(bounds[0])
    hi = int(bounds[1]) if len(bounds) > 1 else lo
    base_mid = round((lo + hi) / 2.0)
    arch_delta = int(((catalog.get("weather_archetypes") or {}).get(archetype) or {}).get("temp_delta_c") or 0)
    return int(base_mid + day_offset_c + arch_delta)


def generate_day_weather_periods(
    session_id: int,
    year: int,
    season: str,
    day_of_season: int,
    *,
    season_length: int = DEFAULT_SEASON_LENGTH,
    scenario_key: str = "fantasy",
    realm_id: str = "",
) -> Dict[str, Dict[str, Any]]:
    """Deterministically generate all 4 daily weather periods via BLAKE2b + isolated RNG."""
    catalog = load_calendar_weather_catalog()
    seasons = catalog.get("seasons") or {}
    overlays = catalog.get("genre_overlays") or {}
    transitions = catalog.get("archetype_transitions") or {}

    sid = int(session_id or 0)
    safe_year = max(1, int(year or 1))
    season_key = normalize_season_key(season)
    slen = normalize_season_length(season_length)
    safe_dos = max(1, int(day_of_season or 1))
    overlay_profile = resolve_overlay_profile(scenario_key, realm_id=realm_id)
    show_temp_c = should_show_numeric_temp(scenario_key, realm_id=realm_id)

    season_spec = seasons.get(season_key) or seasons.get("spring") or {}
    season_priors = season_spec.get("weather_priors") or {}
    overlay_spec = overlays.get(overlay_profile) or {}
    overlay_mults = overlay_spec.get("prior_multipliers") or {}

    start_d = 1 if safe_dos <= 60 else (safe_dos - 28)
    if start_d == 1:
        s_idx = SEASONS.index(season_key)
        prev_season = SEASONS[(s_idx - 1) % len(SEASONS)]
        prev_priors = (seasons.get(prev_season) or {}).get("weather_priors") or season_priors
        entry_rng = random.Random(_blake2b_seed(sid, safe_year, season_key, "season_entry", overlay_profile))
        prev_night = _pick_initial_archetype(entry_rng, prev_priors, overlay_mults)
    else:
        burnin_rng = random.Random(_blake2b_seed(sid, safe_year, season_key, start_d - 1, "burnin", overlay_profile))
        prev_night = _pick_initial_archetype(burnin_rng, season_priors, overlay_mults)

    target_periods: Dict[str, Dict[str, Any]] = {}
    for d in range(start_d, safe_dos + 1):
        day_rng = random.Random(_blake2b_seed(sid, safe_year, season_key, d, overlay_profile))
        day_temp_jitter = day_rng.randint(-2, 2)
        day_bias = (
            {}
            if overlay_profile == "spirit_realm"
            else get_festival_weather_bias(safe_year, season_key, d, slen, scenario_key)
        )
        has_landmark = (
            False
            if overlay_profile == "spirit_realm"
            else has_active_landmark_festival(safe_year, season_key, d, slen, scenario_key)
        )
        prev_arch = prev_night
        chosen_by_period: Dict[str, str] = {}
        for period in WEATHER_PERIODS:
            p_bias = day_bias.get(period)
            curr_arch = _step_markov_archetype(
                day_rng,
                prev_arch,
                season_priors,
                overlay_mults,
                transitions,
                period_bias=p_bias,
            )
            if has_landmark and curr_arch in _LANDMARK_EXTREME_DOWNGRADE:
                pref_arches = {
                    str(a).strip().lower()
                    for a in ((p_bias or {}).get("preferred") or ())
                    if str(a).strip()
                }
                if curr_arch not in pref_arches and not (pref_arches & set(_LANDMARK_EXTREME_DOWNGRADE)):
                    curr_arch = _LANDMARK_EXTREME_DOWNGRADE[curr_arch]
            chosen_by_period[period] = curr_arch
            prev_arch = curr_arch
        prev_night = chosen_by_period["night"]

        if d == safe_dos:
            for period in WEATHER_PERIODS:
                arch = chosen_by_period[period]
                temp_c = _compute_period_temp_c(
                    period=period,
                    archetype=arch,
                    season_spec=season_spec,
                    day_offset_c=day_temp_jitter,
                    catalog=catalog,
                )
                target_periods[period] = _build_period_entry(
                    period=period,
                    archetype=arch,
                    season_key=season_key,
                    overlay_profile=overlay_profile,
                    temp_c=temp_c,
                    show_temp_c=show_temp_c,
                    catalog=catalog,
                )

    return target_periods


def _extract_valid_override(state: Mapping[str, Any]) -> Optional[str]:
    raw = state.get("weather_override")
    if isinstance(raw, str):
        cand = raw.strip().lower()
        return cand if cand in WEATHER_ARCHETYPES else None
    if isinstance(raw, Mapping):
        cand = str(raw.get("archetype") or "").strip().lower()
        return cand if cand in WEATHER_ARCHETYPES else None
    return None


def _apply_override_to_periods(
    periods: Dict[str, Dict[str, Any]],
    *,
    current_period: str,
    override_arch: Optional[str],
    season_key: str,
    overlay_profile: str,
    show_temp_c: bool,
) -> Tuple[Dict[str, Dict[str, Any]], bool]:
    if not override_arch:
        return periods, False
    catalog = load_calendar_weather_catalog()
    season_spec = (catalog.get("seasons") or {}).get(season_key) or {}
    temp_c = _compute_period_temp_c(
        period=current_period,
        archetype=override_arch,
        season_spec=season_spec,
        day_offset_c=0,
        catalog=catalog,
    )
    updated = {k: dict(v) for k, v in periods.items()}
    updated[current_period] = _build_period_entry(
        period=current_period,
        archetype=override_arch,
        season_key=season_key,
        overlay_profile=overlay_profile,
        temp_c=temp_c,
        show_temp_c=show_temp_c,
        catalog=catalog,
    )
    return updated, True


def _build_forecast_7d(
    *,
    session_id: int,
    start_day: int,
    season_length: int,
    calendar_state: Mapping[str, Any],
    scenario_key: str,
    realm_id: str,
) -> List[Dict[str, Any]]:
    catalog = load_calendar_weather_catalog()
    out: List[Dict[str, Any]] = []
    for offset in range(1, 8):
        target_day = start_day + offset
        cdate = resolve_calendar_date(target_day, season_length=season_length, calendar_state=calendar_state)
        day_periods = generate_day_weather_periods(
            session_id,
            int(cdate["year"]),
            str(cdate["season"]),
            int(cdate["day_of_season"]),
            season_length=season_length,
            scenario_key=scenario_key,
            realm_id=realm_id,
        )
        dominant = day_periods["afternoon"]
        temps = [int(day_periods[p]["temp_c"]) for p in WEATHER_PERIODS]
        t_min = min(temps)
        t_max = max(temps)
        f_min = _resolve_feel_band(t_min, catalog)
        f_max = _resolve_feel_band(t_max, catalog)
        out.append(
            {
                "day_offset": offset,
                "total_day": int(cdate["total_day"]),
                "year": int(cdate["year"]),
                "season": str(cdate["season"]),
                "day_of_season": int(cdate["day_of_season"]),
                "weekday_index": int(cdate["weekday_index"]),
                "weekday_name": DAYS_OF_WEEK[int(cdate["weekday_index"])],
                "weekday_short": DAYS_OF_WEEK_SHORT[int(cdate["weekday_index"])],
                "archetype": dominant["archetype"],
                "label": dominant["label"],
                "short_label": dominant["short_label"],
                "icon_key": dominant["icon_key"],
                "particle_kind": dominant["particle_kind"],
                "temp_min_c": t_min,
                "temp_max_c": t_max,
                "feel_min": f_min["label"],
                "feel_max": f_max["label"],
                "show_temp_c": bool(dominant["show_temp_c"]),
                "periods": {p: dict(day_periods[p]) for p in WEATHER_PERIODS},
            }
        )
    return out


def resolve_current_weather(
    session_id: int,
    current_day: int,
    current_minute: int,
    *,
    season_length: int = DEFAULT_SEASON_LENGTH,
    calendar_state: Mapping[str, Any] | str | None = None,
    scenario_key: str = "fantasy",
    realm_id: str = "",
    is_temporal_stasis: bool = False,
    is_indoor: bool = False,
) -> Dict[str, Any]:
    """Resolve current period weather, stasis paused mortal weather, 4-period timeline, and 7d forecast."""
    slen = normalize_season_length(season_length)
    state = parse_calendar_state(calendar_state)
    cal_date = resolve_calendar_date(current_day, season_length=slen, calendar_state=state)
    current_period = get_weather_period_for_minute(current_minute)
    override_arch = _extract_valid_override(state)

    mortal_profile = resolve_overlay_profile(scenario_key, realm_id="")
    mortal_periods_natural = generate_day_weather_periods(
        session_id,
        int(cal_date["year"]),
        str(cal_date["season"]),
        int(cal_date["day_of_season"]),
        season_length=slen,
        scenario_key=scenario_key,
        realm_id="",
    )
    mortal_periods, mortal_is_override = _apply_override_to_periods(
        mortal_periods_natural,
        current_period=current_period,
        override_arch=override_arch,
        season_key=str(cal_date["season"]),
        overlay_profile=mortal_profile,
        show_temp_c=should_show_numeric_temp(scenario_key, realm_id=""),
    )

    if is_temporal_stasis:
        effective_realm = realm_id or SPIRIT_REALM_ID
        active_profile = resolve_overlay_profile(scenario_key, realm_id=effective_realm)
        active_periods = generate_day_weather_periods(
            session_id,
            int(cal_date["year"]),
            str(cal_date["season"]),
            int(cal_date["day_of_season"]),
            season_length=slen,
            scenario_key=scenario_key,
            realm_id=effective_realm,
        )
        is_override = False
        forecast_realm = effective_realm
        mortal_world_paused: Optional[Dict[str, Any]] = dict(mortal_periods[current_period])
        mortal_world_paused["season"] = cal_date["season"]
        mortal_world_paused["season_name"] = cal_date["season_name"]
        mortal_world_paused["day_of_season"] = cal_date["day_of_season"]
        mortal_world_paused["year"] = cal_date["year"]
        mortal_world_paused["is_override"] = mortal_is_override
    else:
        active_profile = mortal_profile
        active_periods = mortal_periods
        is_override = mortal_is_override
        forecast_realm = realm_id
        mortal_world_paused = None
        if realm_id:
            realm_profile = resolve_overlay_profile(scenario_key, realm_id=realm_id)
            if realm_profile != mortal_profile:
                realm_periods_natural = generate_day_weather_periods(
                    session_id,
                    int(cal_date["year"]),
                    str(cal_date["season"]),
                    int(cal_date["day_of_season"]),
                    season_length=slen,
                    scenario_key=scenario_key,
                    realm_id=realm_id,
                )
                active_periods, is_override = _apply_override_to_periods(
                    realm_periods_natural,
                    current_period=current_period,
                    override_arch=override_arch,
                    season_key=str(cal_date["season"]),
                    overlay_profile=realm_profile,
                    show_temp_c=should_show_numeric_temp(scenario_key, realm_id=realm_id),
                )
                active_profile = realm_profile

    active = dict(active_periods[current_period])
    active["is_indoor"] = bool(is_indoor)
    active["is_temporal_stasis"] = bool(is_temporal_stasis)
    active["is_override"] = bool(is_override)

    today_periods: List[Dict[str, Any]] = []
    for p in WEATHER_PERIODS:
        item = dict(active_periods[p])
        item["is_current"] = p == current_period
        today_periods.append(item)

    try:
        safe_min = int(current_minute if current_minute is not None else 480) % 1440
    except (TypeError, ValueError):
        safe_min = 480

    p_idx = WEATHER_PERIODS.index(current_period)
    if p_idx < len(WEATHER_PERIODS) - 1:
        next_item = active_periods[WEATHER_PERIODS[p_idx + 1]]
    elif safe_min < 360:
        # Pre-dawn (00:00–05:59): next chronological period is this same day's morning.
        next_item = active_periods["morning"]
    else:
        tmrw = resolve_calendar_date(int(cal_date["total_day"]) + 1, season_length=slen, calendar_state=state)
        tmrw_periods = generate_day_weather_periods(
            session_id,
            int(tmrw["year"]),
            str(tmrw["season"]),
            int(tmrw["day_of_season"]),
            season_length=slen,
            scenario_key=scenario_key,
            realm_id=forecast_realm,
        )
        next_item = tmrw_periods["morning"]

    next_period_hint: Optional[Dict[str, Any]] = None
    if next_item["archetype"] != active["archetype"]:
        next_period_hint = {
            "period": next_item["period"],
            "archetype": next_item["archetype"],
            "label": next_item["label"],
            "short_label": next_item["short_label"],
            "icon_key": next_item["icon_key"],
        }

    forecast_7d = _build_forecast_7d(
        session_id=session_id,
        start_day=int(cal_date["total_day"]),
        season_length=slen,
        calendar_state=state,
        scenario_key=scenario_key,
        realm_id=forecast_realm,
    )

    return {
        "active": active,
        "overlay_profile": active_profile,
        "mortal_world_paused": mortal_world_paused,
        "today_periods": today_periods,
        "next_period_hint": next_period_hint,
        "forecast_7d": forecast_7d,
        "is_override": bool(is_override),
        "is_indoor": bool(is_indoor),
        "is_temporal_stasis": bool(is_temporal_stasis),
    }


__all__ = [
    "generate_day_weather_periods",
    "is_scene_sheltered_or_indoor",
    "resolve_current_weather",
    "resolve_overlay_profile",
    "should_show_numeric_temp",
]
