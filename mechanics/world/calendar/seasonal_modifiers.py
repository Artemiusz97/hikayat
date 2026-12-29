"""Deterministic seasonal combat, stealth, and HUD condition-chip modifiers."""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

from content import scenario_data
from content.data_paths import load_seasonal_mechanics_catalog
from mechanics.system.elements import (
    map_element_to_anomalous_domain,
    resolve_canonical_element,
)

from .constants import (
    DEFAULT_SEASONAL_INTENSITY,
    WEATHER_ARCHETYPES,
    normalize_season_key,
    normalize_seasonal_intensity,
)

_SUPPORTED_LOCALES: Tuple[str, ...] = ("en", "pl", "ms", "de", "zh")
WEATHER_TRAVEL_DELAY_MAX_MINUTES: int = 15
_LEAK_TOKEN_RE = re.compile(
    r"\[[A-Z0-9_]+(?:_JSON|:[^\]]*)\]|\[(?:ITEM|GEAR|CONSUMABLE|SPELLBOOK)_JSON\]"
    r"|\b(?:DC|HP|MP)\s*:?\s*\d+(?:\s*/\s*\d+)?|\b\d+(?:\s*/\s*\d+)?\s*(?:HP|MP|DC|%)\b"
    r"|(?:±|[+-])\s*\d+(?:\.\d+)?%?",
    re.IGNORECASE,
)


def normalize_lang_code(lang: str | None) -> str:
    """Normalize a locale code into Hikayat's 5 supported languages (`en`, `pl`, `ms`, `de`, `zh`)."""
    code = scenario_data.normalize_locale_code(lang or "en")
    return code if code in _SUPPORTED_LOCALES else "en"


def pick_localized_text(mapping: Mapping[str, Any] | None, lang: str, fallback: str = "") -> str:
    """Resolve a localized text string from a 5-locale mapping with English fallback."""
    if not isinstance(mapping, Mapping):
        return str(fallback or "")
    code = normalize_lang_code(lang)
    val = mapping.get(code)
    if val is None or not str(val).strip():
        val = mapping.get("en")
    if val is None or not str(val).strip():
        return str(fallback or "")
    return str(val).strip()


def sanitize_seasonal_prose(text: str) -> str:
    """Strip numeric stats, percentages, DC/HP/MP tokens, and internal JSON tags from prose cues."""
    cleaned = _LEAK_TOKEN_RE.sub("", str(text or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.strip(" ,;:-") + ("." if cleaned and cleaned[-1] not in ".!?" else "") if cleaned else ""


def _normalize_weather_archetype(archetype: Any) -> str:
    clean = str(archetype or "clear").strip().lower()
    return clean if clean in WEATHER_ARCHETYPES else "clear"


def _clamp_mult(value: float, lo: float, hi: float) -> float:
    return round(max(lo, min(hi, float(value))), 4)


def _normalize_seasonal_element(raw_el: Any) -> str:
    clean = str(raw_el or "").strip().lower()
    if not clean:
        return ""
    return map_element_to_anomalous_domain(resolve_canonical_element(clean))


def _apply_site_ambient_deltas(
    element_damage_mults: Dict[str, float],
    site_ambient_amps: Mapping[str, Any] | None,
    canonical_elements: Tuple[str, ...],
) -> None:
    if not isinstance(site_ambient_amps, Mapping):
        return
    for raw_el, raw_delta in site_ambient_amps.items():
        el = _normalize_seasonal_element(raw_el)
        if el not in canonical_elements or isinstance(raw_delta, bool):
            continue
        try:
            delta = float(raw_delta or 0.0)
        except (TypeError, ValueError):
            continue
        element_damage_mults[el] = element_damage_mults.get(el, 1.0) + delta


def resolve_combat_weather_modifiers(
    *,
    weather_archetype: str,
    season: str = "spring",
    overlay_profile: str = "standard",
    intensity: str = DEFAULT_SEASONAL_INTENSITY,
    is_indoor: bool = False,
    is_temporal_stasis: bool = False,
    is_combat_enabled: bool = True,
    active_festival_ids: Sequence[str] | Iterable[str] = (),
    site_id: str = "",
    site_ambient_amps: Mapping[str, Any] | None = None,
    target_is_wet: bool = False,
) -> Dict[str, Any]:
    """Compute pure deterministic elemental damage, stability shred, wet-electric, and hazard modifiers."""
    canon_arch = _normalize_weather_archetype(weather_archetype)
    canon_season = normalize_season_key(season)
    canon_intensity = normalize_seasonal_intensity(intensity)
    canon_overlay = str(overlay_profile or "standard").strip().lower() or "standard"
    canon_site = str(site_id or "").strip().lower()

    catalog = load_seasonal_mechanics_catalog()
    profiles = catalog.get("intensity_profiles") or {}
    profile = profiles.get(canon_intensity) or profiles.get("balanced") or {}
    combat_cfg = catalog.get("combat_weather_modifiers") or {}
    canonical_elements = tuple(
        _normalize_seasonal_element(el)
        for el in (
            combat_cfg.get("canonical_elements")
            or ("fire", "water", "ice", "electric", "wind", "earth", "bio", "aether")
        )
        if _normalize_seasonal_element(el)
    )
    domain_rules = combat_cfg.get("site_domain_rules") or {}
    amp_min = float(domain_rules.get("elemental_amp_min") or 0.70)
    amp_max = float(domain_rules.get("elemental_amp_max") or 1.30)
    sealed_sites = {str(s).strip().lower() for s in (domain_rules.get("sealed_pocket_site_ids") or ()) if str(s).strip()}
    is_sealed_domain = bool(canon_site and canon_site in sealed_sites)

    element_damage_mults: Dict[str, float] = {el: 1.0 for el in canonical_elements}
    stability_shred_mults: Dict[str, float] = {el: 1.0 for el in canonical_elements}
    arch_spec = (combat_cfg.get("archetypes") or {}).get(canon_arch) or {}
    weather_applies_wet = bool(arch_spec.get("wet_applies"))

    suppressed_reason = ""
    if not is_combat_enabled:
        suppressed_reason = "non_combat"
    elif is_temporal_stasis:
        suppressed_reason = "stasis"
    elif is_sealed_domain:
        suppressed_reason = "sealed_domain"
    elif is_indoor:
        suppressed_reason = "indoor"
    elif canon_intensity == "cozy":
        suppressed_reason = "cozy"

    if suppressed_reason in ("non_combat", "stasis"):
        return {
            "intensity": canon_intensity,
            "weather_archetype": canon_arch,
            "season": canon_season,
            "overlay_profile": canon_overlay,
            "site_id": canon_site,
            "is_sealed_domain": is_sealed_domain,
            "is_active": False,
            "suppressed_reason": suppressed_reason,
            "element_damage_mults": element_damage_mults,
            "stability_shred_mults": stability_shred_mults,
            "wet_electric_damage_mult": 1.0,
            "wet_electric_shred_mult": 1.0,
            "weather_applies_wet": False,
            "genre_hazard": None,
            "ranged_per_delta": 0,
            "active_festival_convergences": [],
        }

    if suppressed_reason in ("sealed_domain", "indoor", "cozy"):
        _apply_site_ambient_deltas(element_damage_mults, site_ambient_amps, canonical_elements)
        clamped_dmg = {el: _clamp_mult(val, amp_min, amp_max) for el, val in element_damage_mults.items()}
        return {
            "intensity": canon_intensity,
            "weather_archetype": canon_arch,
            "season": canon_season,
            "overlay_profile": canon_overlay,
            "site_id": canon_site,
            "is_sealed_domain": is_sealed_domain,
            "is_active": False,
            "suppressed_reason": suppressed_reason,
            "element_damage_mults": clamped_dmg,
            "stability_shred_mults": stability_shred_mults,
            "wet_electric_damage_mult": 1.0,
            "wet_electric_shred_mult": 1.0,
            "weather_applies_wet": False,
            "genre_hazard": None,
            "ranged_per_delta": 0,
            "active_festival_convergences": [],
        }

    dmg_delta = float(profile.get("elemental_damage_delta") or 0.15)
    shred_boost = float(profile.get("stability_shred_boost") or 0.10)
    shred_dampen = float(profile.get("stability_shred_dampen") or -0.10)

    for el, sign in (arch_spec.get("element_signs") or {}).items():
        el_low = _normalize_seasonal_element(el)
        if el_low in element_damage_mults:
            element_damage_mults[el_low] += dmg_delta if int(sign) > 0 else (-dmg_delta if int(sign) < 0 else 0.0)

    for el, sign in (arch_spec.get("shred_signs") or {}).items():
        el_low = _normalize_seasonal_element(el)
        if el_low in stability_shred_mults:
            stability_shred_mults[el_low] += shred_boost if int(sign) > 0 else (shred_dampen if int(sign) < 0 else 0.0)

    fest_convs = combat_cfg.get("festival_convergence_modifiers") or {}
    active_convergences: List[str] = []
    seen_fids: set[str] = set()
    for raw_fid in active_festival_ids or ():
        fid = str(raw_fid or "").strip()
        if not fid or fid in seen_fids or fid not in fest_convs:
            continue
        seen_fids.add(fid)
        active_convergences.append(fid)
        conv_spec = fest_convs[fid] or {}
        for el, delta in (conv_spec.get("element_deltas") or {}).items():
            el_low = _normalize_seasonal_element(el)
            if el_low in element_damage_mults:
                element_damage_mults[el_low] += float(delta or 0.0)
        for el, delta in (conv_spec.get("shred_deltas") or {}).items():
            el_low = _normalize_seasonal_element(el)
            if el_low in stability_shred_mults:
                stability_shred_mults[el_low] += float(delta or 0.0)

    _apply_site_ambient_deltas(element_damage_mults, site_ambient_amps, canonical_elements)

    clamped_dmg = {el: _clamp_mult(val, amp_min, amp_max) for el, val in element_damage_mults.items()}
    clamped_shred = {el: _clamp_mult(val, amp_min, amp_max) for el, val in stability_shred_mults.items()}

    wet_dmg_mult = 1.0
    wet_shred_mult = 1.0
    if target_is_wet:
        wet_dmg_mult = round(1.0 + float(profile.get("wet_electric_damage_delta") or 0.0), 4)
        wet_shred_mult = round(1.0 + float(profile.get("wet_electric_shred_delta") or 0.0), 4)

    genre_hazard: Dict[str, Any] | None = None
    if bool(profile.get("genre_hazard_enabled", True)):
        raw_hz = ((combat_cfg.get("genre_overlay_hazards") or {}).get(canon_overlay) or {}).get(canon_arch)
        if isinstance(raw_hz, Mapping):
            genre_hazard = dict(raw_hz)

    ranged_per_delta = (
        int(arch_spec.get("ranged_per_delta") or 0)
        if bool(profile.get("ranged_per_penalty_enabled", True))
        else 0
    )

    return {
        "intensity": canon_intensity,
        "weather_archetype": canon_arch,
        "season": canon_season,
        "overlay_profile": canon_overlay,
        "site_id": canon_site,
        "is_sealed_domain": is_sealed_domain,
        "is_active": True,
        "suppressed_reason": "",
        "element_damage_mults": clamped_dmg,
        "stability_shred_mults": clamped_shred,
        "wet_electric_damage_mult": wet_dmg_mult,
        "wet_electric_shred_mult": wet_shred_mult,
        "weather_applies_wet": weather_applies_wet,
        "genre_hazard": genre_hazard,
        "ranged_per_delta": ranged_per_delta,
        "active_festival_convergences": active_convergences,
    }


def resolve_stealth_weather_modifiers(
    *,
    weather_archetype: str,
    intensity: str = DEFAULT_SEASONAL_INTENSITY,
    is_indoor: bool = False,
    is_temporal_stasis: bool = False,
    active_festival_ids: Sequence[str] | Iterable[str] = (),
) -> Dict[str, Any]:
    """Compute 0-100 opposed stealth concealment, acoustic dampening, snow tracks, and festival crowd blend."""
    canon_arch = _normalize_weather_archetype(weather_archetype)
    canon_intensity = normalize_seasonal_intensity(intensity)

    if is_indoor or is_temporal_stasis:
        return {
            "intensity": canon_intensity,
            "weather_archetype": canon_arch,
            "visibility_stealth_delta": 0,
            "acoustic_noise_mult": 1.0,
            "crowd_blend_bonus": 0,
            "snow_tracks_active": False,
            "tracking_dc_delta": 0,
            "active_reasons": [],
            "suppressed_reason": "stasis" if is_temporal_stasis else "indoor",
        }

    catalog = load_seasonal_mechanics_catalog()
    profiles = catalog.get("intensity_profiles") or {}
    profile = profiles.get(canon_intensity) or profiles.get("balanced") or {}
    stealth_cfg = catalog.get("stealth_weather_rules") or {}

    raw_scale = profile.get("stealth_scale")
    stealth_scale = float(1.0 if raw_scale is None else raw_scale)
    penalties_enabled = bool(profile.get("stealth_penalties_enabled", True))

    vis_base = int((stealth_cfg.get("visibility_concealment_deltas") or {}).get(canon_arch) or 0)
    visibility_delta = int(round(vis_base * stealth_scale)) if vis_base > 0 else 0

    acoustic_raw = float((stealth_cfg.get("acoustic_noise_multipliers") or {}).get(canon_arch) or 1.0)
    acoustic_mult = min(1.0, max(0.5, round(acoustic_raw, 4)))

    snow_arches = {str(a).strip().lower() for a in (stealth_cfg.get("snow_footprint_archetypes") or ())}
    snow_tracks_active = bool(penalties_enabled and canon_arch in snow_arches)
    snow_deltas = stealth_cfg.get("snow_tracking_dc_deltas") or {}
    tracking_dc_delta = int(snow_deltas.get(canon_intensity) or 0) if snow_tracks_active else 0

    isolated_fests = {str(f).strip() for f in (stealth_cfg.get("isolated_festival_ids") or ()) if str(f).strip()}
    has_crowd_festival = any(
        str(fid).strip() and str(fid).strip() not in isolated_fests
        for fid in (active_festival_ids or ())
    )
    crowd_blend_bonus = int(stealth_cfg.get("festival_crowd_blend_bonus") or 8) if has_crowd_festival else 0

    active_reasons: List[str] = []
    if visibility_delta > 0:
        active_reasons.append("visibility_concealment")
    if acoustic_mult < 1.0:
        active_reasons.append("acoustic_masking")
    if snow_tracks_active:
        active_reasons.append("snow_tracks")
    if crowd_blend_bonus > 0:
        active_reasons.append("festival_crowd_blend")

    return {
        "intensity": canon_intensity,
        "weather_archetype": canon_arch,
        "visibility_stealth_delta": visibility_delta,
        "acoustic_noise_mult": acoustic_mult,
        "crowd_blend_bonus": crowd_blend_bonus,
        "snow_tracks_active": snow_tracks_active,
        "tracking_dc_delta": tracking_dc_delta,
        "active_reasons": active_reasons,
        "suppressed_reason": "",
    }


def _extract_visible_festival_ids(festival_bundle: Mapping[str, Any] | None) -> Tuple[List[str], List[str]]:
    if not isinstance(festival_bundle, Mapping):
        return [], []
    all_events = festival_bundle.get("all_events")
    if not isinstance(all_events, Sequence):
        combined: List[Mapping[str, Any]] = []
        for k in ("landmarks", "occult_events", "windows"):
            for item in festival_bundle.get(k) or ():
                if isinstance(item, Mapping):
                    combined.append(item)
        all_events = combined

    convergence_ids: List[str] = []
    crowd_ids: List[str] = []
    for ev in all_events:
        if not isinstance(ev, Mapping) or bool(ev.get("is_masked_omen")):
            continue
        eid = str(ev.get("id") or "").strip()
        if not eid:
            continue
        convergence_ids.append(eid)
        if str(ev.get("kind") or "landmark") != "occult" or int(ev.get("crowd_pull_pct") or 0) > 0:
            crowd_ids.append(eid)
    return convergence_ids, crowd_ids


def resolve_active_condition_chips(
    *,
    weather_payload: Mapping[str, Any] | None,
    festival_bundle: Mapping[str, Any] | None = None,
    scenario_key: str = "",
    intensity: str = DEFAULT_SEASONAL_INTENSITY,
    is_indoor: bool = False,
    is_temporal_stasis: bool = False,
    is_combat_enabled: bool = True,
    site_id: str = "",
    lang: str = "en",
    in_stealth: bool = False,
    in_combat: bool = False,
    ambush_triggered: bool = False,
) -> Dict[str, Any]:
    """Return scenario-filtered, indoor-aware HUD condition chips and zero-stat-leak atmosphere cues."""
    eff_weather = dict(weather_payload or {})
    active_w = dict(eff_weather.get("active") or eff_weather)
    canon_arch = _normalize_weather_archetype(active_w.get("archetype"))
    canon_season = normalize_season_key(eff_weather.get("season") or active_w.get("season") or "spring")
    overlay_profile = str(
        eff_weather.get("overlay_profile") or active_w.get("overlay_profile") or "standard"
    ).strip().lower()
    canon_intensity = normalize_seasonal_intensity(intensity)
    lang_code = normalize_lang_code(lang)

    eff_indoor = bool(is_indoor or eff_weather.get("is_indoor") or active_w.get("is_indoor"))
    eff_stasis = bool(
        is_temporal_stasis or eff_weather.get("is_temporal_stasis") or active_w.get("is_temporal_stasis")
    )
    if eff_stasis:
        return {"chips": [], "llm_atmosphere_cues": []}

    eff_combat = bool(is_combat_enabled)
    if scenario_key:
        eff_combat = eff_combat and bool(scenario_data.is_combat_enabled(scenario_key))

    catalog = load_seasonal_mechanics_catalog()
    combat_cfg = catalog.get("combat_weather_modifiers") or {}
    stealth_cfg = catalog.get("stealth_weather_rules") or {}
    comfort_cfg = catalog.get("comfort_and_wardrobe_rules") or {}
    chip_specs = stealth_cfg.get("chip_specs") or {}

    chips: List[Dict[str, str]] = []
    cues: List[str] = []
    seen_cues: set[str] = set()

    def _add_cue(raw_cue: str) -> None:
        clean = sanitize_seasonal_prose(raw_cue)
        if clean and clean.lower() not in seen_cues:
            seen_cues.add(clean.lower())
            cues.append(clean)

    if eff_indoor:
        cozy_arches = {
            str(a).strip().lower() for a in (comfort_cfg.get("cozy_indoor_weather_archetypes") or ())
        }
        if canon_arch in cozy_arches and "sheltered_indoor" in chip_specs:
            sh = chip_specs["sheltered_indoor"]
            chips.append({
                "id": "sheltered_indoor",
                "category": "comfort",
                "icon_key": str(sh.get("icon_key") or "home"),
                "tone": str(sh.get("tone") or "emerald"),
                "label": pick_localized_text(sh.get("labels"), lang_code, "Dry Indoor Shelter"),
                "detail": pick_localized_text(sh.get("details"), lang_code, ""),
            })
        return {"chips": chips, "llm_atmosphere_cues": cues}

    conv_fest_ids, crowd_fest_ids = _extract_visible_festival_ids(festival_bundle)

    combat_mods = resolve_combat_weather_modifiers(
        weather_archetype=canon_arch,
        season=canon_season,
        overlay_profile=overlay_profile,
        intensity=canon_intensity,
        is_indoor=eff_indoor,
        is_temporal_stasis=eff_stasis,
        is_combat_enabled=eff_combat,
        active_festival_ids=conv_fest_ids,
        site_id=site_id,
    )

    if eff_combat and combat_mods["is_active"]:
        arch_spec = (combat_cfg.get("archetypes") or {}).get(canon_arch) or {}
        if (
            arch_spec.get("element_signs")
            or arch_spec.get("shred_signs")
            or int(arch_spec.get("ranged_per_delta") or 0) != 0
        ):
            chips.append({
                "id": f"weather_combat_{canon_arch}",
                "category": "combat",
                "icon_key": str(arch_spec.get("chip_icon") or "sparkles"),
                "tone": str(arch_spec.get("chip_tone") or "sky"),
                "label": pick_localized_text(arch_spec.get("chip_labels"), lang_code, canon_arch.title()),
                "detail": pick_localized_text(arch_spec.get("chip_details"), lang_code, ""),
            })
            if in_combat or ambush_triggered:
                _add_cue(str(arch_spec.get("atmosphere_cue") or ""))

        hz = combat_mods.get("genre_hazard")
        if isinstance(hz, Mapping):
            chips.append({
                "id": f"hazard_{hz.get('id', canon_arch)}",
                "category": "hazard",
                "icon_key": str(hz.get("icon_key") or "alert_triangle"),
                "tone": str(hz.get("tone") or "amber"),
                "label": pick_localized_text(hz.get("labels"), lang_code, str(hz.get("name") or "Weather Hazard")),
                "detail": pick_localized_text(hz.get("details"), lang_code, ""),
            })
            _add_cue(str(hz.get("atmosphere_cue") or ""))

        conv_map = combat_cfg.get("festival_convergence_modifiers") or {}
        for fid in combat_mods.get("active_festival_convergences") or ():
            c_spec = conv_map.get(fid) or {}
            chips.append({
                "id": f"convergence_{fid}",
                "category": "festival",
                "icon_key": str(c_spec.get("icon_key") or "sparkles"),
                "tone": str(c_spec.get("tone") or "violet"),
                "label": pick_localized_text(c_spec.get("labels"), lang_code, fid),
                "detail": pick_localized_text(c_spec.get("details"), lang_code, ""),
            })
            if in_combat or ambush_triggered:
                _add_cue(str(c_spec.get("atmosphere_cue") or ""))

    stealth_mods = resolve_stealth_weather_modifiers(
        weather_archetype=canon_arch,
        intensity=canon_intensity,
        is_indoor=eff_indoor,
        is_temporal_stasis=eff_stasis,
        active_festival_ids=crowd_fest_ids,
    )
    for reason_key in stealth_mods.get("active_reasons") or ():
        spec = chip_specs.get(reason_key)
        if not isinstance(spec, Mapping):
            continue
        chips.append({
            "id": reason_key,
            "category": "festival" if reason_key == "festival_crowd_blend" else "stealth",
            "icon_key": str(spec.get("icon_key") or "eye_off"),
            "tone": str(spec.get("tone") or "indigo"),
            "label": pick_localized_text(spec.get("labels"), lang_code, reason_key),
            "detail": pick_localized_text(spec.get("details"), lang_code, ""),
        })
        if in_stealth or in_combat or ambush_triggered:
            _add_cue(str(spec.get("atmosphere_cue") or ""))

    return {"chips": chips, "llm_atmosphere_cues": cues}


def resolve_outdoor_travel_weather_delay(
    weather_archetype: str = "clear",
    *,
    active_front: Mapping[str, Any] | None = None,
    intensity: str = DEFAULT_SEASONAL_INTENSITY,
    is_inter_zone: bool = True,
    is_same_building: bool = False,
    is_indoor_move: bool = False,
    is_origin_enclosed: bool = False,
    is_dest_enclosed: bool = False,
    is_temporal_stasis: bool = False,
    origin_is_transit_hub: bool = False,
    dest_is_transit_hub: bool = False,
    readiness: Mapping[str, Any] | None = None,
    equipped_items: Any = None,
    inventory_items: Sequence[Any] = (),
    physical_state: Mapping[str, Any] | None = None,
    overlay_profile: str = "standard",
    season: str = "spring",
) -> Dict[str, Any]:
    """Compute outdoor inter-zone weather travel delay (0..15 min) with bypasses, gear mitigation, and non-numeric cue."""
    canon_arch = _normalize_weather_archetype(weather_archetype)
    canon_intensity = normalize_seasonal_intensity(intensity)
    canon_season = normalize_season_key(season)
    _ = str(overlay_profile or "standard").strip().lower() or "standard"
    front_map = dict(active_front) if isinstance(active_front, Mapping) else None
    front_id = str((front_map or {}).get("id") or "").strip()
    front_name = str((front_map or {}).get("name") or "").strip()
    front_severity = str((front_map or {}).get("severity") or "").strip().lower()
    front_category = str((front_map or {}).get("category") or "").strip().lower()

    def _result(
        *,
        delay_minutes: int = 0,
        raw_delay_minutes: int = 0,
        severity_tier: str = "none",
        hazard_bucket: str = "none",
        gear_mitigated: bool = False,
        gear_waived: bool = False,
        bypass_reason: str = "",
        llm_travel_cue: str = "",
    ) -> Dict[str, Any]:
        safe_delay = max(0, min(WEATHER_TRAVEL_DELAY_MAX_MINUTES, int(delay_minutes)))
        return {
            "delay_minutes": safe_delay,
            "raw_delay_minutes": max(0, min(WEATHER_TRAVEL_DELAY_MAX_MINUTES, int(raw_delay_minutes))),
            "weather_delayed": bool(safe_delay > 0),
            "severity_tier": severity_tier,
            "hazard_bucket": hazard_bucket,
            "gear_mitigated": bool(gear_mitigated),
            "gear_waived": bool(gear_waived),
            "bypass_reason": bypass_reason,
            "active_front_id": front_id,
            "active_front_name": front_name,
            "llm_travel_cue": llm_travel_cue if safe_delay > 0 else "",
        }

    if is_temporal_stasis:
        return _result(bypass_reason="temporal_stasis")
    if canon_intensity == "cozy":
        return _result(bypass_reason="cozy")
    if is_same_building or is_indoor_move:
        return _result(bypass_reason="same_building")
    if not is_inter_zone:
        reason = "same_zone_enclosed" if (is_origin_enclosed and is_dest_enclosed) else "same_zone"
        return _result(bypass_reason=reason)
    if origin_is_transit_hub and dest_is_transit_hub:
        return _result(bypass_reason="transit_hub")

    if canon_arch in ("blizzard", "thunderstorm") or front_severity == "severe":
        severity_tier = "severe"
    elif canon_arch in ("heavy_rain", "heavy_snow", "heatwave") or front_severity == "moderate":
        severity_tier = "moderate"
    else:
        return _result(bypass_reason="benign_weather")

    if canon_intensity == "harsh":
        raw_delay = 15 if severity_tier == "severe" else 10
    else:
        raw_delay = 10 if severity_tier == "severe" else 5

    if canon_arch in ("light_snow", "heavy_snow", "blizzard"):
        hazard_bucket = "cold"
    elif canon_arch in ("light_rain", "heavy_rain", "thunderstorm"):
        hazard_bucket = "rain"
    elif canon_arch == "heatwave":
        hazard_bucket = "heat"
    elif front_category in ("rain", "cold", "heat", "wind_mist"):
        hazard_bucket = front_category
    else:
        hazard_bucket = "wind_mist"

    if isinstance(readiness, Mapping):
        rd = dict(readiness)
    elif equipped_items is not None or inventory_items or physical_state is not None:
        from .comfort_engine import inspect_actor_weather_readiness

        rd = inspect_actor_weather_readiness(
            equipped_items,
            inventory_items or (),
            physical_state if isinstance(physical_state, Mapping) else None,
            season=canon_season,
        )
    else:
        rd = {}

    has_rain = bool(rd.get("rainproof") or rd.get("has_umbrella") or rd.get("rad_sealed") or rd.get("has_climate_sealed"))
    has_cold = bool(
        rd.get("winter_insulated") or rd.get("has_hand_warmer") or rd.get("rad_sealed") or rd.get("has_climate_sealed")
    )
    has_heat = bool(rd.get("breathable") or rd.get("has_cooling_parasol") or rd.get("has_climate_sealed"))
    has_wind_mist = bool(
        rd.get("rad_sealed") or rd.get("has_climate_sealed") or rd.get("rainproof") or rd.get("winter_insulated")
    )

    matched_gear = (
        has_rain
        if hazard_bucket == "rain"
        else has_cold
        if hazard_bucket == "cold"
        else has_heat
        if hazard_bucket == "heat"
        else has_wind_mist
    )

    if matched_gear:
        if raw_delay <= 5:
            return _result(
                delay_minutes=0,
                raw_delay_minutes=raw_delay,
                severity_tier=severity_tier,
                hazard_bucket=hazard_bucket,
                gear_mitigated=True,
                gear_waived=True,
                bypass_reason="gear_waived",
            )
        delay_minutes = min(WEATHER_TRAVEL_DELAY_MAX_MINUTES, raw_delay // 2)
        gear_mitigated = True
    else:
        delay_minutes = min(WEATHER_TRAVEL_DELAY_MAX_MINUTES, raw_delay)
        gear_mitigated = False

    _cue_templates = {
        ("rain", False): "Driving rain and wind-whipped puddles slow your pace along the exposed route.",
        ("rain", True): "Protective rain gear shields you along the storm-slicked route, though flooded crossings still slow the journey.",
        ("cold", False): "Deep drifts and freezing gusts force careful, slower footing across the exposed stretch.",
        ("cold", True): "Warm insulated layers hold off the biting chill, though deep snowdrifts still lengthen the trek.",
        ("heat", False): "Blistering glare and stagnant heat force a slower, measured pace across open ground.",
        ("heat", True): "Breathable shade gear eases the worst of the glare, though heavy heat still slows the march.",
        ("wind_mist", False): "Heavy gusts and poor visibility slow your progress across the exposed route.",
        ("wind_mist", True): "Protective gear cuts through the thick mist and gusts, though low visibility still slows travel.",
    }
    base_cue = _cue_templates[(hazard_bucket, gear_mitigated)]
    clean_front = re.sub(r"\d+", "", front_name).strip()
    if clean_front:
        raw_cue = f"Moving outdoors under the {clean_front}, {base_cue[0].lower()}{base_cue[1:]}"
    else:
        raw_cue = base_cue
    llm_travel_cue = sanitize_seasonal_prose(raw_cue)

    return _result(
        delay_minutes=delay_minutes,
        raw_delay_minutes=raw_delay,
        severity_tier=severity_tier,
        hazard_bucket=hazard_bucket,
        gear_mitigated=gear_mitigated,
        gear_waived=False,
        bypass_reason="",
        llm_travel_cue=llm_travel_cue,
    )


__all__ = [
    "WEATHER_TRAVEL_DELAY_MAX_MINUTES",
    "normalize_lang_code",
    "pick_localized_text",
    "resolve_active_condition_chips",
    "resolve_combat_weather_modifiers",
    "resolve_outdoor_travel_weather_delay",
    "resolve_stealth_weather_modifiers",
    "sanitize_seasonal_prose",
]
