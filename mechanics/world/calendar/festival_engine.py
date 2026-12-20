"""Pure Layer-2 multi-layer festival, seasonal window, and occult omen resolution engine."""
from __future__ import annotations

import copy
import functools
import re
from typing import Any, Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from content import scenario_data
from content.data_paths import (
    load_festivals_catalog as _canonical_load_festivals_catalog,
    register_catalog_cache_clear_hook,
)

load_festivals_catalog = _canonical_load_festivals_catalog

from .constants import (
    DEFAULT_SEASON_LENGTH,
    SEASONS,
    WEATHER_ARCHETYPES,
    dedupe_sdxl_tag_chunks,
    normalize_season_key,
    normalize_season_length,
)

_LAYER_PRIORITY: Dict[str, int] = {
    "generic": 0,
    "modern_day": 1,
    "high_school": 2,
    "anomalous_incursions": 3,
    "modifier": 4,
}

_SUPPORTED_LOCALES: Tuple[str, ...] = ("en", "pl", "ms", "de", "zh")
_AROUSAL_MIN: float = 0.5
_AROUSAL_MAX: float = 2.0
_DC_MOD_MIN: int = -4
_DC_MOD_MAX: int = 4


def _clamp_arousal(value: float) -> float:
    return max(_AROUSAL_MIN, min(_AROUSAL_MAX, round(float(value), 4)))


def _clamp_dc_mod(value: int) -> int:
    return max(_DC_MOD_MIN, min(_DC_MOD_MAX, int(value)))


def _normalize_lang(lang: str | None) -> str:
    code = scenario_data.normalize_locale_code(lang or "en")
    return code if code in _SUPPORTED_LOCALES else "en"


def resolve_scenario_festival_profile(
    scenario_key: str | Mapping[str, Any] | None,
    *,
    is_adult_ahs: bool = False,
) -> Dict[str, Any]:
    """Resolve active festival layers, genre overlay, and tag gates for a scenario and player origin."""
    raw_input = dict(scenario_key) if isinstance(scenario_key, Mapping) else scenario_key
    canon_key = scenario_data.resolve_scenario_key(raw_input)
    base_key = scenario_data.get_base_scenario_key(canon_key)
    tags_list = scenario_data.get_scenario_tags(canon_key)
    tags = {str(t).strip().lower() for t in tags_list if str(t).strip()}

    is_furry = bool(scenario_data.has_tag(canon_key, "furry") or "furry" in tags)
    is_nsfw = bool(scenario_data.is_nsfw_scenario(canon_key))
    is_gore = bool(scenario_data.is_gore_scenario(canon_key))
    is_hs = bool(scenario_data.is_high_school_scenario(canon_key))
    is_ahs = bool(scenario_data.is_anomalous_high_school_scenario(canon_key))
    is_anom = bool(scenario_data.is_anomalous_incursions_scenario(canon_key))
    is_slice_of_life = "slice_of_life" in tags or "slice_of_life" in canon_key or base_key == "slice_of_life"
    is_modern_day = bool(is_hs or is_ahs or is_anom or is_slice_of_life)

    adult_ahs_active = bool(is_adult_ahs and is_ahs)
    layers: List[str] = ["generic"]
    if is_modern_day:
        layers.append("modern_day")
    if is_hs or is_ahs:
        layers.append("high_school")
    if is_anom or is_ahs:
        layers.append("anomalous_incursions")
    layers.append("modifier")

    if is_modern_day:
        genre_overlay = "modern_day"
    elif "isekai" in tags or "isekai" in canon_key or "isekai" in base_key:
        genre_overlay = "isekai"
    elif "grimdark" in tags or "dark_fantasy" in tags or "dark_fantasy" in canon_key or "dark_fantasy" in base_key:
        genre_overlay = "dark_fantasy"
    elif "steampunk" in tags or "steampunk" in canon_key or "steampunk" in base_key:
        genre_overlay = "steampunk"
    elif "cyberpunk" in tags or "cyberpunk" in canon_key or "cyberpunk" in base_key:
        genre_overlay = "cyberpunk"
    elif "space" in tags or "sci_fi" in tags or "sci_fi" in canon_key or "sci_fi" in base_key:
        genre_overlay = "sci_fi"
    elif "post_apocalypse" in tags or "post_apoc" in canon_key or "post_apocalypse" in base_key:
        genre_overlay = "post_apocalypse"
    else:
        genre_overlay = "fantasy"

    phone_tone = "student" if (is_hs or is_ahs) and not adult_ahs_active else "metro"

    return {
        "scenario_key": canon_key,
        "base_scenario_key": base_key,
        "tags": sorted(tags),
        "layers": layers,
        "genre_overlay": genre_overlay,
        "is_modern_day": is_modern_day,
        "is_high_school": is_hs,
        "is_anomalous": is_anom,
        "is_anomalous_high_school": is_ahs,
        "is_slice_of_life": is_slice_of_life,
        "is_adult_ahs": adult_ahs_active,
        "high_school_public_campus_only": adult_ahs_active,
        "phone_tone": phone_tone,
        "has_occult_layer": bool(is_anom or is_ahs),
        "is_furry": is_furry,
        "is_nsfw": is_nsfw,
        "is_gore": is_gore,
    }


def _resolve_event_days(ev: Mapping[str, Any], *, year: int, season_length: int) -> List[int]:
    """Return sorted active `day_of_season` integers for `(ev, year, season_length)`."""
    slen = normalize_season_length(season_length)
    min_year = int(ev.get("min_year") or 1)
    if year < min_year:
        return []

    season = normalize_season_key(ev.get("season"))
    anchor_rule = str(ev.get("anchor_rule") or "").strip()

    if anchor_rule == "spring_day_1_y2plus":
        return [1] if season == "spring" and year >= max(2, min_year) else []

    days_by_len = ev.get("days_by_length")
    if isinstance(days_by_len, Mapping) and str(slen) in days_by_len:
        raw_days = days_by_len[str(slen)] or []
        return sorted({int(d) for d in raw_days if 1 <= int(d) <= slen})

    span_by_len = ev.get("span_by_length")
    if isinstance(span_by_len, Mapping) and str(slen) in span_by_len:
        pair = span_by_len[str(slen)] or []
        if len(pair) >= 2:
            start = max(1, int(pair[0]))
            end = min(slen, int(pair[1]))
            if start <= end:
                return list(range(start, end + 1))
        return []

    if anchor_rule in ("first_weekend", "first_saturday"):
        return [6]
    if anchor_rule == "first_sunday":
        return [7]
    if anchor_rule == "mid_weekend":
        return [6] if slen == 14 else [13]
    if anchor_rule in ("last_weekend", "last_saturday"):
        return [slen - 1]
    if anchor_rule == "last_sunday":
        return [slen]
    if anchor_rule == "last_friday":
        return [max(1, slen - 2)]
    if anchor_rule == "last_day":
        return [slen]
    return []


def _matches_tag_gates(
    ev: Mapping[str, Any],
    profile: Mapping[str, Any],
    *,
    strip_nsfw: bool = False,
) -> bool:
    req_tags = [str(t).strip().lower() for t in (ev.get("requires_tags") or []) if str(t).strip()]
    prof_tags = set(profile.get("tags") or [])
    for tag in req_tags:
        if tag == "furry":
            if not profile.get("is_furry"):
                return False
        elif tag == "nsfw":
            if not profile.get("is_nsfw") or strip_nsfw:
                return False
        elif tag == "gore":
            if not (profile.get("is_gore") and profile.get("has_occult_layer")):
                return False
        elif tag not in prof_tags:
            return False

    if bool(ev.get("requires_nsfw")) and (not profile.get("is_nsfw") or strip_nsfw):
        return False
    if bool(ev.get("requires_gore")) and not (profile.get("is_gore") and profile.get("has_occult_layer")):
        return False
    return True


def _is_secret_enclave_revealed(
    ev: Mapping[str, Any],
    *,
    discovered_omens: Set[str],
    discovered_villages: Set[str],
    spirit_realm_discovered: bool,
    debug_reveal_all: bool,
) -> bool:
    if str(ev.get("occult_visibility") or "") != "secret_enclave":
        return True
    if debug_reveal_all:
        return True
    if str(ev.get("id") or "") in discovered_omens:
        return True
    village_key = str(ev.get("reveal_village_key") or "").strip().lower()
    if village_key == "spirit_realm" and spirit_realm_discovered:
        return True
    if village_key and village_key in discovered_villages:
        return True
    return False


def _materialize_event(
    raw_ev: Mapping[str, Any],
    *,
    days: List[int],
    profile: Mapping[str, Any],
    lang: str,
    masked_copy: Mapping[str, Any],
    discovered_omens: Set[str],
    discovered_villages: Set[str],
    spirit_realm_discovered: bool,
    debug_reveal_all: bool,
    strip_nsfw: bool,
) -> Dict[str, Any]:
    titles = dict(raw_ev.get("titles") or {})
    summaries = dict(raw_ev.get("short_summaries") or {})
    llm_cue = str(raw_ev.get("llm_cue") or "").strip()
    sdxl_out = str(raw_ev.get("sdxl_outdoor_tags") or "").strip()
    sdxl_in = str(raw_ev.get("sdxl_indoor_tags") or "").strip()

    overlay_key = str(profile.get("genre_overlay") or "")
    genre_overlays = raw_ev.get("genre_overlays") or {}
    if isinstance(genre_overlays, Mapping) and overlay_key in genre_overlays:
        ov = genre_overlays[overlay_key] or {}
        if isinstance(ov.get("titles"), Mapping):
            titles.update(ov["titles"])
        if isinstance(ov.get("short_summaries"), Mapping):
            summaries.update(ov["short_summaries"])
        if ov.get("llm_cue"):
            llm_cue = str(ov["llm_cue"]).strip()
        if ov.get("sdxl_outdoor_tags"):
            sdxl_out = str(ov["sdxl_outdoor_tags"]).strip()
        if ov.get("sdxl_indoor_tags"):
            sdxl_in = str(ov["sdxl_indoor_tags"]).strip()

    title = str(titles.get(lang) or titles.get("en") or raw_ev.get("id") or "Festival")
    short_summary = str(summaries.get(lang) or summaries.get("en") or "")

    flavor_mods = raw_ev.get("flavor_modifiers") or {}
    arousal_mult = float(raw_ev.get("arousal_multiplier") or 1.0)
    if not profile.get("is_nsfw") or strip_nsfw:
        arousal_mult = 1.0

    # Apply non-NSFW tag flavors cleanly first (saving SFW base cues for child-safety defense-in-depth).
    if isinstance(flavor_mods, Mapping):
        if profile.get("is_furry") and isinstance(flavor_mods.get("furry"), Mapping):
            fmod = flavor_mods["furry"]
            if fmod.get("llm_addendum"):
                llm_cue = f"{llm_cue} {str(fmod['llm_addendum']).strip()}".strip()
            if fmod.get("sdxl_tags_add"):
                sdxl_out = dedupe_sdxl_tag_chunks([sdxl_out, str(fmod["sdxl_tags_add"])])
                sdxl_in = dedupe_sdxl_tag_chunks([sdxl_in, str(fmod["sdxl_tags_add"])])

        if profile.get("is_gore") and profile.get("has_occult_layer") and isinstance(flavor_mods.get("gore"), Mapping):
            gmod = flavor_mods["gore"]
            if gmod.get("llm_addendum"):
                llm_cue = f"{llm_cue} {str(gmod['llm_addendum']).strip()}".strip()
            if gmod.get("sdxl_tags_add"):
                sdxl_out = dedupe_sdxl_tag_chunks([sdxl_out, str(gmod["sdxl_tags_add"])])

    base_llm_cue = llm_cue
    base_sdxl_out = sdxl_out
    base_sdxl_in = sdxl_in
    has_nsfw_flavor = False

    if isinstance(flavor_mods, Mapping) and profile.get("is_nsfw") and not strip_nsfw:
        if isinstance(flavor_mods.get("nsfw"), Mapping):
            nmod = flavor_mods["nsfw"]
            has_nsfw_flavor = True
            if nmod.get("llm_addendum"):
                llm_cue = f"{llm_cue} {str(nmod['llm_addendum']).strip()}".strip()
            if nmod.get("sdxl_tags_add"):
                sdxl_out = dedupe_sdxl_tag_chunks([sdxl_out, str(nmod["sdxl_tags_add"])])
                sdxl_in = dedupe_sdxl_tag_chunks([sdxl_in, str(nmod["sdxl_tags_add"])])
            if nmod.get("arousal_multiplier") is not None:
                arousal_mult = max(arousal_mult, float(nmod["arousal_multiplier"]))

        if profile.get("is_furry") and isinstance(flavor_mods.get("furry_nsfw"), Mapping):
            fnmod = flavor_mods["furry_nsfw"]
            has_nsfw_flavor = True
            if fnmod.get("llm_addendum"):
                llm_cue = f"{llm_cue} {str(fnmod['llm_addendum']).strip()}".strip()
            if fnmod.get("sdxl_tags_add"):
                sdxl_out = dedupe_sdxl_tag_chunks([sdxl_out, str(fnmod["sdxl_tags_add"])])
                sdxl_in = dedupe_sdxl_tag_chunks([sdxl_in, str(fnmod["sdxl_tags_add"])])
            if fnmod.get("arousal_multiplier") is not None:
                arousal_mult = max(arousal_mult, float(fnmod["arousal_multiplier"]))

    sched_ovr = copy.deepcopy(dict(raw_ev.get("schedule_overrides") or {}))
    if profile.get("high_school_public_campus_only"):
        sched_ovr.pop("suspend_school_classes", None)

    is_revealed = _is_secret_enclave_revealed(
        raw_ev,
        discovered_omens=discovered_omens,
        discovered_villages=discovered_villages,
        spirit_realm_discovered=spirit_realm_discovered,
        debug_reveal_all=debug_reveal_all,
    )
    is_masked_omen = not is_revealed

    activities = list(raw_ev.get("activities") or [])
    bounty_templates = copy.deepcopy(list(raw_ev.get("bounty_templates") or []))
    phone_buzz = copy.deepcopy(raw_ev.get("phone_buzz")) if raw_ev.get("phone_buzz") else None
    conflict_mode = str(raw_ev.get("conflict_mode") or "coexist")
    twists_id = raw_ev.get("twists_id")
    reveal_village_key = raw_ev.get("reveal_village_key")
    public_visitor_campus = bool(raw_ev.get("public_visitor_campus"))
    accent_token = str(raw_ev.get("accent_token") or "amber")
    hub_zone_hints = list(raw_ev.get("hub_zone_hints") or [])
    crowd_pull_pct = int(raw_ev.get("crowd_pull_pct") or 0)
    gift_bonus = int(raw_ev.get("gift_bonus") or 0)
    gift_bonus_reason = raw_ev.get("gift_bonus_reason")
    suppress_random = copy.deepcopy(
        raw_ev.get("suppress_random_world_events") or {"subtypes": [], "template_keys": []}
    )
    dc_mods = {
        str(k).upper(): _clamp_dc_mod(int(v))
        for k, v in (raw_ev.get("dc_modifiers") or {}).items()
    }

    if is_masked_omen:
        m_titles = masked_copy.get("titles") or {}
        m_sums = masked_copy.get("short_summaries") or {}
        title = str(m_titles.get(lang) or m_titles.get("en") or "??? — Uncharted Omen")
        short_summary = str(m_sums.get(lang) or m_sums.get("en") or "Whispers point to a hidden date.")
        llm_cue = str(masked_copy.get("llm_cue") or "").strip()
        base_llm_cue = llm_cue
        sdxl_out = str(masked_copy.get("sdxl_outdoor_tags") or "").strip()
        sdxl_in = str(masked_copy.get("sdxl_indoor_tags") or "").strip()
        base_sdxl_out = sdxl_out
        base_sdxl_in = sdxl_in
        activities = []
        bounty_templates = []
        phone_buzz = None
        sched_ovr = {}
        dc_mods = {}
        hub_zone_hints = []
        crowd_pull_pct = 0
        gift_bonus = 0
        gift_bonus_reason = None
        arousal_mult = 1.0
        has_nsfw_flavor = False
        conflict_mode = "coexist"
        twists_id = None
        reveal_village_key = None
        public_visitor_campus = False
        suppress_random = {"subtypes": [], "template_keys": []}
        accent_token = "violet"

    return {
        "id": str(raw_ev.get("id") or ""),
        "layer": str(raw_ev.get("layer") or "generic"),
        "kind": str(raw_ev.get("kind") or "landmark"),
        "slot_id": str(raw_ev.get("slot_id") or ""),
        "conflict_mode": conflict_mode,
        "twists_id": twists_id,
        "season": normalize_season_key(raw_ev.get("season")),
        "days": list(days),
        "start_day": days[0] if days else None,
        "end_day": days[-1] if days else None,
        "min_year": int(raw_ev.get("min_year") or 1),
        "public_visitor_campus": public_visitor_campus,
        "occult_visibility": raw_ev.get("occult_visibility"),
        "is_occult": str(raw_ev.get("kind") or "") == "occult",
        "is_masked_omen": is_masked_omen,
        "reveal_village_key": reveal_village_key,
        "is_nsfw_event": False if is_masked_omen else bool(raw_ev.get("requires_nsfw")),
        "has_nsfw_flavor": has_nsfw_flavor,
        "icon_key": "help-circle" if is_masked_omen else str(raw_ev.get("icon_key") or "sparkles"),
        "emoji": "❔" if is_masked_omen else str(raw_ev.get("emoji") or "🎉"),
        "accent_token": accent_token,
        "title": title,
        "short_summary": short_summary,
        "titles": {k: title if is_masked_omen else str(v) for k, v in titles.items()},
        "short_summaries": {k: short_summary if is_masked_omen else str(v) for k, v in summaries.items()},
        "llm_cue": llm_cue,
        "base_llm_cue": base_llm_cue,
        "activities": activities,
        "sdxl_outdoor_tags": sdxl_out,
        "sdxl_indoor_tags": sdxl_in,
        "base_sdxl_outdoor_tags": base_sdxl_out,
        "base_sdxl_indoor_tags": base_sdxl_in,
        "schedule_overrides": sched_ovr,
        "hub_zone_hints": hub_zone_hints,
        "crowd_pull_pct": crowd_pull_pct,
        "gift_bonus": gift_bonus,
        "gift_bonus_reason": gift_bonus_reason,
        "arousal_multiplier": _clamp_arousal(arousal_mult),
        "dc_modifiers": dc_mods,
        "suppress_random_world_events": suppress_random,
        "weather_bias": copy.deepcopy(raw_ev.get("weather_bias")) if raw_ev.get("weather_bias") else None,
        "bounty_templates": bounty_templates,
        "phone_buzz": phone_buzz,
    }


def _profile_cache_key(profile: Mapping[str, Any]) -> Tuple[Any, ...]:
    return (
        tuple(profile["layers"]),
        bool(profile.get("high_school_public_campus_only")),
        bool(profile.get("is_furry")),
        bool(profile.get("is_nsfw")),
        bool(profile.get("is_gore")),
        bool(profile.get("has_occult_layer")),
        tuple(profile.get("tags") or ()),
    )


def _select_active_raw_events_uncached(
    year: int,
    season_length: int,
    profile: Mapping[str, Any],
    *,
    strip_nsfw: bool = False,
    catalog: Mapping[str, Any],
) -> Dict[str, Tuple[int, Dict[str, Any], List[int]]]:
    """Filter catalog events for `(year, season_length, profile)` and resolve override conflicts."""
    raw_events = catalog.get("events") or []
    allowed_layers = set(profile["layers"])
    high_school_public_only = bool(profile.get("high_school_public_campus_only"))

    candidates: List[Tuple[int, int, Dict[str, Any], List[int]]] = []
    for idx, ev in enumerate(raw_events):
        if not isinstance(ev, Mapping):
            continue
        layer = str(ev.get("layer") or "generic")
        if layer not in allowed_layers:
            continue
        if layer == "high_school" and high_school_public_only and not bool(ev.get("public_visitor_campus")):
            continue
        if not _matches_tag_gates(ev, profile, strip_nsfw=strip_nsfw):
            continue
        days = _resolve_event_days(ev, year=year, season_length=season_length)
        if not days:
            continue
        candidates.append((_LAYER_PRIORITY.get(layer, 0), idx, dict(ev), days))

    # Apply layer conflict resolution in strict ascending layer priority order.
    candidates.sort(key=lambda item: (item[0], item[1]))
    active_by_id: Dict[str, Tuple[int, Dict[str, Any], List[int]]] = {}
    for prio, _idx, ev, days in candidates:
        eid = str(ev.get("id") or "")
        cmode = str(ev.get("conflict_mode") or "coexist")
        if cmode == "override":
            rep_slot = str(ev.get("replaces_slot") or "").strip()
            rep_id = str(ev.get("replaces_id") or "").strip()
            for existing_id in list(active_by_id.keys()):
                ex_prio, ex_ev, _ = active_by_id[existing_id]
                if ex_prio >= prio:
                    continue
                if rep_slot and str(ex_ev.get("slot_id") or "") == rep_slot:
                    active_by_id.pop(existing_id, None)
                elif rep_id and existing_id == rep_id:
                    active_by_id.pop(existing_id, None)
        active_by_id[eid] = (prio, ev, days)
    return active_by_id


@functools.lru_cache(maxsize=512)
def _select_active_raw_events_cached(
    year: int,
    season_length: int,
    prof_key: Tuple[Any, ...],
    strip_nsfw: bool,
) -> Tuple[
    Dict[str, Tuple[int, Dict[str, Any], List[int]]],
    frozenset[Tuple[str, int]],
    Dict[Tuple[str, int], Dict[str, Dict[str, Any]]],
]:
    layers, hs_pub_only, is_furry, is_nsfw, is_gore, has_occult, tags = prof_key
    profile = {
        "layers": layers,
        "high_school_public_campus_only": hs_pub_only,
        "is_furry": is_furry,
        "is_nsfw": is_nsfw,
        "is_gore": is_gore,
        "has_occult_layer": has_occult,
        "tags": tags,
    }
    active_by_id = _select_active_raw_events_uncached(
        year,
        season_length,
        profile,
        strip_nsfw=strip_nsfw,
        catalog=_canonical_load_festivals_catalog(),
    )
    landmark_days: Set[Tuple[str, int]] = set()
    weather_bias_by_day: Dict[Tuple[str, int], Dict[str, Dict[str, Any]]] = {}
    for _eid, (_prio, ev, days) in active_by_id.items():
        ev_season = normalize_season_key(ev.get("season"))
        is_landmark = (
            (not bool(ev.get("is_masked_omen")))
            and str(ev.get("kind") or "").strip().lower() == "landmark"
        )
        wb = ev.get("weather_bias")
        has_wb = isinstance(wb, Mapping) and bool(wb)
        for d_num in days:
            key = (ev_season, d_num)
            if is_landmark:
                landmark_days.add(key)
            if has_wb:
                bucket = weather_bias_by_day.setdefault(key, {})
                for period_key, spec in wb.items():
                    if isinstance(spec, Mapping):
                        bucket[str(period_key)] = copy.deepcopy(dict(spec))
    return active_by_id, frozenset(landmark_days), weather_bias_by_day


register_catalog_cache_clear_hook(_select_active_raw_events_cached.cache_clear)


def _select_active_raw_events(
    year: int,
    season_length: int,
    profile: Mapping[str, Any],
    *,
    strip_nsfw: bool = False,
    catalog: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Tuple[int, Dict[str, Any], List[int]]]:
    """Filter catalog events for `(year, season_length, profile)` and resolve override conflicts."""
    if catalog is None and load_festivals_catalog is _canonical_load_festivals_catalog:
        active_by_id, _landmark_days, _wb = _select_active_raw_events_cached(
            int(year),
            int(season_length),
            _profile_cache_key(profile),
            bool(strip_nsfw),
        )
        return dict(active_by_id)
    eff_catalog = catalog if catalog is not None else load_festivals_catalog()
    return _select_active_raw_events_uncached(
        year,
        season_length,
        profile,
        strip_nsfw=strip_nsfw,
        catalog=eff_catalog,
    )


def resolve_year_festivals(
    year: int,
    season_length: int = DEFAULT_SEASON_LENGTH,
    scenario_key: str | Mapping[str, Any] | None = "fantasy",
    *,
    is_adult_ahs: bool = False,
    discovered_omens: Optional[Collection[str]] = None,
    discovered_villages: Optional[Collection[str]] = None,
    spirit_realm_discovered: bool = False,
    lang: str = "en",
    debug_reveal_all: bool = False,
    strip_nsfw: bool = False,
) -> Dict[str, Any]:
    """Resolve the full composed 4-season festival schedule for `(year, season_length, scenario_key)`."""
    safe_year = max(1, int(year or 1))
    slen = normalize_season_length(season_length)
    lang_code = _normalize_lang(lang)
    profile = resolve_scenario_festival_profile(scenario_key, is_adult_ahs=is_adult_ahs)

    omens_set = {str(x).strip() for x in (discovered_omens or ()) if str(x).strip()}
    villages_set = {str(x).strip().lower() for x in (discovered_villages or ()) if str(x).strip()}

    catalog = load_festivals_catalog()
    masked_copy = catalog.get("masked_omen_copy") or {}
    active_by_id = _select_active_raw_events(
        safe_year,
        slen,
        profile,
        strip_nsfw=bool(strip_nsfw),
        catalog=catalog,
    )

    by_season_day: Dict[str, List[Dict[str, Any]]] = {}
    landmarks_list: List[Dict[str, Any]] = []
    windows_list: List[Dict[str, Any]] = []
    all_events_list: List[Dict[str, Any]] = []

    for eid, (_prio, raw_ev, days) in active_by_id.items():
        mat = _materialize_event(
            raw_ev,
            days=days,
            profile=profile,
            lang=lang_code,
            masked_copy=masked_copy,
            discovered_omens=omens_set,
            discovered_villages=villages_set,
            spirit_realm_discovered=bool(spirit_realm_discovered),
            debug_reveal_all=bool(debug_reveal_all),
            strip_nsfw=bool(strip_nsfw),
        )
        all_events_list.append(mat)
        if mat["kind"] == "window":
            windows_list.append(mat)
        else:
            landmarks_list.append(mat)
        for dos in days:
            bucket_key = f"{mat['season']}:{dos}"
            by_season_day.setdefault(bucket_key, []).append(mat)

    _kind_rank = {"landmark": 0, "occult": 1, "window": 2}
    for key in by_season_day:
        by_season_day[key].sort(
            key=lambda item: (
                _kind_rank.get(item["kind"], 3),
                -_LAYER_PRIORITY.get(item["layer"], 0),
                item["id"],
            )
        )

    def _sort_key(item: Dict[str, Any]) -> Tuple[int, int, int, str]:
        s_idx = SEASONS.index(item["season"]) if item["season"] in SEASONS else 0
        return (s_idx, int(item.get("start_day") or 99), _kind_rank.get(item["kind"], 3), item["id"])

    landmarks_list.sort(key=_sort_key)
    windows_list.sort(key=_sort_key)
    all_events_list.sort(key=_sort_key)

    return {
        "year": safe_year,
        "season_length": slen,
        "scenario_key": profile["scenario_key"],
        "profile": profile,
        "has_occult_layer": bool(profile["has_occult_layer"]),
        "by_season_day": by_season_day,
        "landmarks_list": landmarks_list,
        "windows_list": windows_list,
        "all_events_list": all_events_list,
    }


def resolve_festivals_for_date(
    calendar_date: Mapping[str, Any],
    scenario_key: str | Mapping[str, Any] | None = "fantasy",
    *,
    is_adult_ahs: bool = False,
    discovered_omens: Optional[Collection[str]] = None,
    discovered_villages: Optional[Collection[str]] = None,
    spirit_realm_discovered: bool = False,
    lang: str = "en",
    debug_reveal_all: bool = False,
    strip_nsfw: bool = False,
    year_plan: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Resolve active festivals, schedule overrides, DC/arousal multipliers, and suppressions for one date."""
    year = max(1, int(calendar_date.get("year") or 1))
    season = normalize_season_key(calendar_date.get("season"))
    slen = normalize_season_length(calendar_date.get("season_length") or DEFAULT_SEASON_LENGTH)
    dos = max(1, min(slen, int(calendar_date.get("day_of_season") or 1)))

    eff_plan = (
        year_plan
        if year_plan is not None
        else resolve_year_festivals(
            year,
            slen,
            scenario_key,
            is_adult_ahs=is_adult_ahs,
            discovered_omens=discovered_omens,
            discovered_villages=discovered_villages,
            spirit_realm_discovered=spirit_realm_discovered,
            lang=lang,
            debug_reveal_all=debug_reveal_all,
            strip_nsfw=strip_nsfw,
        )
    )
    events = (eff_plan.get("by_season_day") or {}).get(f"{season}:{dos}") or []
    return build_date_festival_bundle(
        events,
        profile=eff_plan.get("profile") or {},
        has_occult_layer=bool(eff_plan.get("has_occult_layer")),
        strip_nsfw=strip_nsfw,
    )


def build_date_festival_bundle(
    events: Sequence[Mapping[str, Any]],
    *,
    profile: Mapping[str, Any],
    has_occult_layer: bool = False,
    strip_nsfw: bool = False,
) -> Dict[str, Any]:
    """Aggregate an already-resolved list of daily events into the canonical daily festival bundle."""
    landmarks: List[Dict[str, Any]] = []
    windows: List[Dict[str, Any]] = []
    occult_events: List[Dict[str, Any]] = []
    all_events: List[Dict[str, Any]] = []

    merged_overrides: Dict[str, Any] = {}
    arousal_multiplier = 1.0
    dc_modifiers: Dict[str, int] = {}
    hub_zone_hints: List[str] = []
    seen_zones: Set[str] = set()
    crowd_pull_pct = 0
    gift_bonus_holiday: Optional[Dict[str, Any]] = None
    suppress_subtypes: Set[str] = set()
    suppress_template_keys: Set[str] = set()

    for raw in events:
        ev = copy.deepcopy(dict(raw))
        all_events.append(ev)
        if ev.get("kind") == "window":
            windows.append(ev)
        elif ev.get("kind") == "occult":
            occult_events.append(ev)
        else:
            landmarks.append(ev)

        if ev.get("is_masked_omen"):
            continue

        ovr = ev.get("schedule_overrides") or {}
        if ovr.get("suspend_school_classes") and not profile.get("high_school_public_campus_only"):
            merged_overrides["suspend_school_classes"] = True
        if ovr.get("unlock_campus_weekend"):
            merged_overrides["unlock_campus_weekend"] = True
        if ev.get("public_visitor_campus"):
            merged_overrides["public_visitor_campus"] = True
        for num_key in ("commercial_close_minute", "curfew_minute"):
            if ovr.get(num_key) is not None:
                val = int(ovr[num_key])
                prev_v = merged_overrides.get(num_key)
                merged_overrides[num_key] = max(int(prev_v), val) if prev_v is not None else val
        if ovr.get("extended_hours_until_minute") is not None:
            val = int(ovr["extended_hours_until_minute"])
            prev_ext = merged_overrides.get("extended_hours_until_minute")
            merged_overrides["extended_hours_until_minute"] = max(int(prev_ext), val) if prev_ext is not None else val

        if not strip_nsfw and profile.get("is_nsfw"):
            ev_ar = float(ev.get("arousal_multiplier") or 1.0)
            arousal_multiplier *= ev_ar

        for stat_k, stat_delta in (ev.get("dc_modifiers") or {}).items():
            sk = str(stat_k).upper()
            dc_modifiers[sk] = _clamp_dc_mod(dc_modifiers.get(sk, 0) + int(stat_delta))

        for zh in ev.get("hub_zone_hints") or []:
            z_clean = str(zh).strip()
            if z_clean and z_clean not in seen_zones:
                seen_zones.add(z_clean)
                hub_zone_hints.append(z_clean)

        crowd_pull_pct = max(crowd_pull_pct, int(ev.get("crowd_pull_pct") or 0))

        g_bonus = int(ev.get("gift_bonus") or 0)
        if g_bonus > 0 and (gift_bonus_holiday is None or g_bonus > int(gift_bonus_holiday.get("bonus") or 0)):
            gift_bonus_holiday = {
                "id": ev["id"],
                "title": ev["title"],
                "bonus": g_bonus,
                "reason": str(ev.get("gift_bonus_reason") or ev["id"]),
            }

        supp = ev.get("suppress_random_world_events") or {}
        for sub in supp.get("subtypes") or []:
            if str(sub).strip():
                suppress_subtypes.add(str(sub).strip().lower())
        for tk in supp.get("template_keys") or []:
            if str(tk).strip():
                suppress_template_keys.add(str(tk).strip())

    return {
        "landmarks": landmarks,
        "windows": windows,
        "occult_events": occult_events,
        "all_events": all_events,
        "schedule_overrides": merged_overrides,
        "arousal_multiplier": 1.0 if strip_nsfw else _clamp_arousal(arousal_multiplier),
        "dc_modifiers": dc_modifiers,
        "hub_zone_hints": hub_zone_hints,
        "crowd_pull_pct": crowd_pull_pct,
        "gift_bonus_holiday": gift_bonus_holiday,
        "suppress_subtypes": sorted(suppress_subtypes),
        "suppress_template_keys": sorted(suppress_template_keys),
        "profile": dict(profile),
        "has_occult_layer": bool(has_occult_layer),
    }


def get_upcoming_festival_summary(
    calendar_date: Mapping[str, Any],
    scenario_key: str | Mapping[str, Any] | None = "fantasy",
    *,
    is_adult_ahs: bool = False,
    discovered_omens: Optional[Collection[str]] = None,
    discovered_villages: Optional[Collection[str]] = None,
    spirit_realm_discovered: bool = False,
    lang: str = "en",
    debug_reveal_all: bool = False,
    strip_nsfw: bool = False,
    year_plan: Optional[Mapping[str, Any]] = None,
    next_year_plan: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Return visible active festivals today plus the nearest upcoming landmark/occult festival."""
    year = max(1, int(calendar_date.get("year") or 1))
    season = normalize_season_key(calendar_date.get("season"))
    slen = normalize_season_length(calendar_date.get("season_length") or DEFAULT_SEASON_LENGTH)
    dos = max(1, min(slen, int(calendar_date.get("day_of_season") or 1)))
    s_idx = SEASONS.index(season) if season in SEASONS else 0
    curr_year_day = s_idx * slen + dos
    days_per_year = slen * len(SEASONS)

    plan_curr = (
        year_plan
        if year_plan is not None
        else resolve_year_festivals(
            year,
            slen,
            scenario_key,
            is_adult_ahs=is_adult_ahs,
            discovered_omens=discovered_omens,
            discovered_villages=discovered_villages,
            spirit_realm_discovered=spirit_realm_discovered,
            lang=lang,
            debug_reveal_all=debug_reveal_all,
            strip_nsfw=strip_nsfw,
        )
    )

    today_bucket = (plan_curr.get("by_season_day") or {}).get(f"{season}:{dos}") or []
    active_today = [
        copy.deepcopy(ev)
        for ev in today_bucket
        if ev["kind"] in ("landmark", "occult") and not ev.get("is_masked_omen")
    ]
    active_windows = [
        copy.deepcopy(ev)
        for ev in today_bucket
        if ev["kind"] == "window"
    ]

    today_active_ids = {str(ev["id"]) for ev in active_today}
    next_festival: Optional[Dict[str, Any]] = None
    best_delta: Optional[int] = None

    def _scan_plan_for_next(plan_year: int, plan_obj: Mapping[str, Any]) -> None:
        nonlocal next_festival, best_delta
        for ev in plan_obj.get("landmarks_list") or ():
            if ev.get("is_masked_omen"):
                continue
            if plan_year == year and str(ev["id"]) in today_active_ids:
                continue
            ev_days = ev.get("days") or []
            if not ev_days:
                continue
            start_day = int(ev.get("start_day") or min(ev_days))
            ev_s_idx = SEASONS.index(ev["season"]) if ev["season"] in SEASONS else 0
            abs_ev_day = (plan_year - year) * days_per_year + ev_s_idx * slen + start_day
            delta = abs_ev_day - curr_year_day
            if delta <= 0:
                continue
            if best_delta is None or delta < best_delta:
                best_delta = delta
                next_festival = {
                    "id": ev["id"],
                    "title": ev["title"],
                    "titles": dict(ev.get("titles") or {}),
                    "emoji": ev["emoji"],
                    "icon_key": ev["icon_key"],
                    "kind": ev["kind"],
                    "is_occult": ev["is_occult"],
                    "season": ev["season"],
                    "day_of_season": start_day,
                    "year": plan_year,
                    "days_until": delta,
                }

    _scan_plan_for_next(year, plan_curr)
    if next_festival is None:
        plan_next = (
            next_year_plan
            if next_year_plan is not None
            else resolve_year_festivals(
                year + 1,
                slen,
                scenario_key,
                is_adult_ahs=is_adult_ahs,
                discovered_omens=discovered_omens,
                discovered_villages=discovered_villages,
                spirit_realm_discovered=spirit_realm_discovered,
                lang=lang,
                debug_reveal_all=debug_reveal_all,
                strip_nsfw=strip_nsfw,
            )
        )
        _scan_plan_for_next(year + 1, plan_next)

    return {
        "active_today": active_today,
        "active_windows": active_windows,
        "next_festival": next_festival,
        "days_until": best_delta,
    }


def has_active_landmark_festival(
    year: int,
    season: str,
    day_of_season: int,
    season_length: int = DEFAULT_SEASON_LENGTH,
    scenario_key: str | Mapping[str, Any] | None = "fantasy",
) -> bool:
    """Return True if any non-masked active celebration on that date has `kind == 'landmark'`."""
    profile = resolve_scenario_festival_profile(scenario_key)
    safe_year = max(1, int(year or 1))
    s_key = normalize_season_key(season)
    slen = normalize_season_length(season_length)
    try:
        dos = int(day_of_season) if day_of_season is not None and not isinstance(day_of_season, bool) else 0
    except (TypeError, ValueError):
        return False
    if dos < 1 or dos > slen:
        return False
    if load_festivals_catalog is _canonical_load_festivals_catalog:
        _active_by_id, landmark_days, _wb = _select_active_raw_events_cached(
            safe_year, slen, _profile_cache_key(profile), False
        )
        return (s_key, dos) in landmark_days
    active_by_id = _select_active_raw_events(safe_year, slen, profile)
    for _eid, (_prio, ev, days) in active_by_id.items():
        if normalize_season_key(ev.get("season")) != s_key or dos not in days:
            continue
        if bool(ev.get("is_masked_omen")):
            continue
        if str(ev.get("kind") or "").strip().lower() == "landmark":
            return True
    return False


def get_festival_weather_bias(
    year: int,
    season: str,
    day_of_season: int,
    season_length: int = DEFAULT_SEASON_LENGTH,
    scenario_key: str | Mapping[str, Any] | None = "fantasy",
) -> Dict[str, Dict[str, Any]]:
    """Return period weather Markov biases ONLY for folklore-weather Anomalous events active on that date."""
    profile = resolve_scenario_festival_profile(scenario_key)
    if not profile["has_occult_layer"]:
        return {}

    safe_year = max(1, int(year or 1))
    s_key = normalize_season_key(season)
    slen = normalize_season_length(season_length)
    try:
        dos = int(day_of_season) if day_of_season is not None and not isinstance(day_of_season, bool) else 0
    except (TypeError, ValueError):
        return {}
    if dos < 1 or dos > slen:
        return {}

    if load_festivals_catalog is _canonical_load_festivals_catalog:
        _active_by_id, _landmark_days, weather_bias_by_day = _select_active_raw_events_cached(
            safe_year, slen, _profile_cache_key(profile), False
        )
        raw_day_bias = weather_bias_by_day.get((s_key, dos)) or {}
        return {p: copy.deepcopy(v) for p, v in raw_day_bias.items()}

    active_by_id = _select_active_raw_events(safe_year, slen, profile)
    combined: Dict[str, Dict[str, Any]] = {}
    for _eid, (_prio, ev, days) in active_by_id.items():
        if normalize_season_key(ev.get("season")) != s_key or dos not in days:
            continue
        wb = ev.get("weather_bias")
        if not isinstance(wb, Mapping) or not wb:
            continue
        for period_key, spec in wb.items():
            if not isinstance(spec, Mapping):
                continue
            combined[str(period_key)] = copy.deepcopy(dict(spec))
    return combined


def get_festival_weather_override(
    year: int,
    season: str,
    day_of_season: int,
    season_length: int = DEFAULT_SEASON_LENGTH,
    scenario_key: str | Mapping[str, Any] | None = "fantasy",
) -> Optional[Dict[str, Any]]:
    """Return active festival weather override (`preserve_extreme_weather`, `force_weather`) across all scenarios."""
    profile = resolve_scenario_festival_profile(scenario_key)
    safe_year = max(1, int(year or 1))
    s_key = normalize_season_key(season)
    slen = normalize_season_length(season_length)
    try:
        dos = int(day_of_season) if day_of_season is not None and not isinstance(day_of_season, bool) else 0
    except (TypeError, ValueError):
        return None
    if dos < 1 or dos > slen:
        return None

    active_by_id = _select_active_raw_events(safe_year, slen, profile)
    preserve_extreme = False
    forced_archetype: Optional[str] = None
    for _eid, (_prio, ev, days) in active_by_id.items():
        if normalize_season_key(ev.get("season")) != s_key or dos not in days:
            continue
        if bool(ev.get("is_masked_omen")):
            continue
        ovr = ev.get("schedule_overrides") if isinstance(ev.get("schedule_overrides"), Mapping) else {}
        if bool(ev.get("preserve_extreme_weather") or ovr.get("preserve_extreme_weather")):
            preserve_extreme = True
        fw = ev.get("force_weather") or ovr.get("force_weather")
        if isinstance(fw, str) and fw.strip().lower() in WEATHER_ARCHETYPES:
            forced_archetype = fw.strip().lower()
    if not preserve_extreme and forced_archetype is None:
        return None
    return {
        "preserve_extreme_weather": preserve_extreme,
        "force_weather": forced_archetype,
    }


def evaluate_holiday_or_birthday_gift_bonus(
    calendar_date: Mapping[str, Any],
    active_festivals_bundle: Mapping[str, Any] | None,
    active_birthdays: Sequence[Mapping[str, Any]] | None,
    npc_key: str,
    claimed_map: Mapping[str, Any] | None = None,
    *,
    is_disliked: bool = False,
) -> Dict[str, Any]:
    """Evaluate one-time-per-year birthday (`+5`) or gift-holiday (`+3`) bonus for gifting an NPC."""
    canon_npc = str(npc_key or "").strip().lower()
    npc_slug = re.sub(r"[\s_]+", "_", canon_npc) if canon_npc else ""
    year = max(1, int((calendar_date or {}).get("year") or 1))
    claimed = claimed_map if isinstance(claimed_map, Mapping) else {}

    if not canon_npc or is_disliked:
        return {"bonus": 0, "reason": None, "claim_key": None, "already_claimed": False}

    for bday in active_birthdays or ():
        if not isinstance(bday, Mapping):
            continue
        b_canon = str(bday.get("canon_npc_key") or bday.get("npc_key") or bday.get("name") or "").strip().lower()
        b_name_low = str(bday.get("name") or "").strip().lower()
        b_slug = re.sub(r"[\s_]+", "_", b_canon or b_name_low) if (b_canon or b_name_low) else ""
        if canon_npc in (b_canon, b_name_low) or (npc_slug and npc_slug == b_slug):
            key_npc = b_canon or b_name_low or npc_slug
            claim_key = f"bday:{year}:{key_npc}"
            alt_keys = (claim_key, f"bday:{year}:{canon_npc}", f"bday:{year}:{npc_slug}")
            if any(k in claimed for k in alt_keys if k):
                return {"bonus": 0, "reason": "birthday", "claim_key": claim_key, "already_claimed": True}
            return {"bonus": 5, "reason": "birthday", "claim_key": claim_key, "already_claimed": False}

    hol = (active_festivals_bundle or {}).get("gift_bonus_holiday") if isinstance(active_festivals_bundle, Mapping) else None
    if isinstance(hol, Mapping) and int(hol.get("bonus") or 0) > 0:
        hol_id = str(hol.get("id") or "")
        hol_reason = str(hol.get("reason") or hol_id)
        claim_key = f"hol:{year}:{hol_id}:{canon_npc}"
        alt_hol_key = f"hol:{year}:{hol_id}:{npc_slug}"
        if claim_key in claimed or alt_hol_key in claimed:
            return {"bonus": 0, "reason": hol_reason, "claim_key": claim_key, "already_claimed": True}
        return {"bonus": int(hol["bonus"]), "reason": hol_reason, "claim_key": claim_key, "already_claimed": False}

    return {"bonus": 0, "reason": None, "claim_key": None, "already_claimed": False}


__all__ = [
    "build_date_festival_bundle",
    "evaluate_holiday_or_birthday_gift_bonus",
    "get_festival_weather_bias",
    "get_festival_weather_override",
    "get_upcoming_festival_summary",
    "has_active_landmark_festival",
    "resolve_festivals_for_date",
    "resolve_scenario_festival_profile",
    "resolve_year_festivals",
]
