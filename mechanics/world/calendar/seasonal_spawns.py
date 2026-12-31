"""Pure deterministic seasonal spawn weights (folklore, enemies, bounties) and Seasonal Apex Contracts."""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from content import scenario_data
from content.data_paths import load_seasonal_mechanics_catalog
from mechanics.items.envelope import serialize_item

from .constants import (
    SEASONS,
    WEATHER_ARCHETYPES,
    normalize_season_key,
    normalize_season_length,
    parse_calendar_state,
)
from .seasonal_modifiers import normalize_lang_code, pick_localized_text


def _normalize_weather_key(weather_archetype: Any) -> str:
    clean = str(weather_archetype or "clear").strip().lower()
    return clean if clean in WEATHER_ARCHETYPES else "clear"


def _clamp_spawn_weight(value: float) -> float:
    return round(max(1.0, min(3.0, float(value))), 4)


def compute_folklore_seasonal_weight(
    entry: Mapping[str, Any] | str,
    *,
    season: str,
    weather_archetype: str = "clear",
    active_festival_ids: Sequence[str] | Iterable[str] = (),
) -> float:
    """Compute soft seasonal/weather/festival spawn weight (>= 1.0, peak 2.5-3.0) for a folklore entry."""
    canon_season = normalize_season_key(season)
    canon_weather = _normalize_weather_key(weather_archetype)

    if isinstance(entry, Mapping):
        codex_id = str(entry.get("codex_id") or entry.get("id") or "").strip().lower()
        primary_el = str(entry.get("primary_element") or entry.get("element") or "").strip().lower()
    else:
        codex_id = str(entry or "").strip().lower()
        primary_el = ""

    catalog = load_seasonal_mechanics_catalog()
    spawn_cfg = catalog.get("seasonal_spawn_weights") or {}
    codex_weights = spawn_cfg.get("folklore_codex_weights") or {}
    elem_weights = spawn_cfg.get("element_seasonal_weights") or {}

    weight = 1.0
    codex_spec = codex_weights.get(codex_id)
    if isinstance(codex_spec, Mapping):
        s_w = float((codex_spec.get("by_season") or {}).get(canon_season) or 1.0)
        w_w = float((codex_spec.get("by_weather") or {}).get(canon_weather) or 1.0)
        f_w = 1.0
        by_fest = codex_spec.get("by_festival") or {}
        for fid in active_festival_ids or ():
            f_val = float(by_fest.get(str(fid).strip()) or 1.0)
            if f_val > f_w:
                f_w = f_val
        weight = max(weight, s_w, w_w, f_w)

    if primary_el:
        el_s_w = float(((elem_weights.get("seasons") or {}).get(canon_season) or {}).get(primary_el) or 1.0)
        el_w_w = float(((elem_weights.get("weather") or {}).get(canon_weather) or {}).get(primary_el) or 1.0)
        weight = max(weight, el_s_w, el_w_w)

    return _clamp_spawn_weight(weight)


def weight_folklore_codex_candidates(
    entries: Sequence[Mapping[str, Any]] | Iterable[Mapping[str, Any]],
    *,
    season: str,
    weather_archetype: str = "clear",
    active_festival_ids: Sequence[str] | Iterable[str] = (),
) -> List[Tuple[Dict[str, Any], float]]:
    """Weight and rank folklore codex candidates without ever dropping any candidate below 1.0."""
    scored: List[Tuple[float, int, Dict[str, Any]]] = []
    for idx, entry in enumerate(entries or ()):
        if not isinstance(entry, Mapping):
            continue
        w = compute_folklore_seasonal_weight(
            entry,
            season=season,
            weather_archetype=weather_archetype,
            active_festival_ids=active_festival_ids,
        )
        scored.append((w, idx, dict(entry)))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [(entry, weight) for weight, _idx, entry in scored]


def _extract_enemy_tags(enemy_or_tags: Any) -> set[str]:
    tags: set[str] = set()
    if isinstance(enemy_or_tags, Mapping):
        for key in ("category", "categories", "tags"):
            val = enemy_or_tags.get(key)
            if isinstance(val, (list, tuple, set)):
                tags.update(str(v).strip().lower() for v in val if str(v).strip())
            elif isinstance(val, str) and val.strip():
                tags.add(val.strip().lower())
        for key in ("essence", "form", "archetype", "element", "primary_element"):
            val = enemy_or_tags.get(key)
            if isinstance(val, str) and val.strip():
                tags.add(val.strip().lower())
    elif isinstance(enemy_or_tags, (list, tuple, set)):
        tags.update(str(v).strip().lower() for v in enemy_or_tags if str(v).strip())
    elif isinstance(enemy_or_tags, str) and enemy_or_tags.strip():
        tags.add(enemy_or_tags.strip().lower())
    return tags


def _resolve_enemy_family(scenario_family: str) -> str:
    sf = str(scenario_family or "fantasy").strip().lower()
    if sf in ("postapoc", "post_apoc", "post_apocalypse", "nuclear_post_apocalypse"):
        return "post_apoc"
    if sf in ("scifi", "sci_fi", "space"):
        return "sci_fi"
    if sf in ("highschool", "high_school", "high_school_drama", "slice_of_life", "modern"):
        return "modern"
    if sf in ("isekai_fantasy", "isekai"):
        return "isekai"
    if sf in ("anomalous_incursions", "anomalous_high_school", "urban_anomalies"):
        return "anomalous_incursions"
    if sf in ("dark_fantasy", "cyberpunk", "steampunk", "fantasy"):
        return sf
    return "universal"


def compute_enemy_seasonal_weight(
    enemy_or_tags: Mapping[str, Any] | Sequence[str] | str,
    *,
    season: str,
    weather_archetype: str = "clear",
    scenario_family: str = "fantasy",
) -> float:
    """Compute soft seasonal/weather multiplier (>= 1.0) for enemy archetype tags across genres."""
    canon_season = normalize_season_key(season)
    canon_weather = _normalize_weather_key(weather_archetype)
    tags = _extract_enemy_tags(enemy_or_tags)
    if not tags:
        return 1.0

    catalog = load_seasonal_mechanics_catalog()
    spawn_cfg = catalog.get("seasonal_spawn_weights") or {}
    enemy_cfg = spawn_cfg.get("enemy_archetype_weights") or {}
    elem_cfg = spawn_cfg.get("element_seasonal_weights") or {}

    fam_key = _resolve_enemy_family(scenario_family)
    univ_season = (enemy_cfg.get("universal") or {}).get(canon_season) or {}
    fam_season = (enemy_cfg.get(fam_key) or {}).get(canon_season) or {}
    el_season = (elem_cfg.get("seasons") or {}).get(canon_season) or {}
    el_weather = (elem_cfg.get("weather") or {}).get(canon_weather) or {}

    weight = 1.0
    for tag in tags:
        weight = max(
            weight,
            float(univ_season.get(tag) or 1.0),
            float(fam_season.get(tag) or 1.0),
            float(el_season.get(tag) or 1.0),
            float(el_weather.get(tag) or 1.0),
        )
    return _clamp_spawn_weight(weight)


def compute_bounty_seasonal_weight(
    archetype_key: str,
    *,
    season: str,
    weather_archetype: str = "clear",
) -> float:
    """Compute soft seasonal/weather spawn multiplier (>= 1.0) for a bounty archetype key."""
    canon_season = normalize_season_key(season)
    canon_weather = _normalize_weather_key(weather_archetype)
    canon_key = re.sub(r"[\s\-/]+", "_", str(archetype_key or "").strip().lower()).strip("_")
    if not canon_key:
        return 1.0

    catalog = load_seasonal_mechanics_catalog()
    bounty_cfg = (catalog.get("seasonal_spawn_weights") or {}).get("bounty_archetype_weights") or {}
    spec = bounty_cfg.get(canon_key)
    if not isinstance(spec, Mapping):
        return 1.0

    s_w = float((spec.get("by_season") or {}).get(canon_season) or 1.0)
    w_w = float((spec.get("by_weather") or {}).get(canon_weather) or 1.0)
    return _clamp_spawn_weight(max(1.0, s_w, w_w))


def _is_apex_already_completed(
    calendar_state: Mapping[str, Any] | str | None,
    year: int,
    season: str,
) -> bool:
    state = parse_calendar_state(calendar_state)
    target_key = f"{year}:{season}"
    for field_name in ("seasonal_apex_completed_years", "completed_apex_contracts"):
        completed = state.get(field_name)
        if isinstance(completed, Mapping):
            if completed.get(target_key):
                return True
            yr_entry = completed.get(str(year)) or completed.get(year)
            if isinstance(yr_entry, (list, tuple, set)) and season in yr_entry:
                return True
            if isinstance(yr_entry, Mapping) and yr_entry.get(season):
                return True
        elif isinstance(completed, (list, tuple, set)):
            if target_key in completed:
                return True
    return False


def resolve_seasonal_apex_contract(
    *,
    season: str,
    day_of_season: int,
    season_length: int,
    year: int,
    scenario_key: str,
    is_combat_enabled: bool = True,
    party_level: int = 1,
    calendar_state: Mapping[str, Any] | str | None = None,
    lang: str = "en",
) -> Optional[Dict[str, Any]]:
    """Resolve the mid-to-late-season Apex Contract or slice-of-life milestone, scaled to party level."""
    canon_season = normalize_season_key(season)
    slen = normalize_season_length(season_length)
    safe_dos = max(1, int(day_of_season or 1))
    safe_year = max(1, int(year or 1))
    unlock_day = max(4, slen // 2)

    if safe_dos < unlock_day:
        return None
    if _is_apex_already_completed(calendar_state, safe_year, canon_season):
        return None

    eff_combat = bool(is_combat_enabled)
    if scenario_key:
        eff_combat = eff_combat and bool(scenario_data.is_combat_enabled(scenario_key))
    variant_key = "combat_anomalous" if eff_combat else "non_combat"

    catalog = load_seasonal_mechanics_catalog()
    apex_cfg = (catalog.get("seasonal_spawn_weights") or {}).get("seasonal_apex_contracts") or {}
    grace_days = int(apex_cfg.get("accepted_grace_days") or 3)
    season_spec = (apex_cfg.get("seasons") or {}).get(canon_season) or {}
    variant_spec = season_spec.get(variant_key)
    if not isinstance(variant_spec, Mapping):
        return None

    lang_code = normalize_lang_code(lang)
    lvl = max(1, int(party_level or 1))
    base_xp = int(variant_spec.get("base_xp") or 220)
    base_gold = int(variant_spec.get("base_gold") or 180)
    reward_xp = int(round(base_xp * (1.0 + 0.20 * (lvl - 1))))
    reward_gold = int(round(base_gold * (1.0 + 0.18 * (lvl - 1))))

    trophy_spec = variant_spec.get("trophy_item") or {}
    trophy_tier = 1 if lvl >= 7 else 2
    stat_bonus = 1 if lvl < 5 else (2 if lvl < 9 else 3)
    raw_stat_key = str(trophy_spec.get("stat_key") or "cha").lower()
    _trophy_stat_map = {
        "str": ("atk", stat_bonus * 4),
        "per": ("acc", stat_bonus * 3),
        "end": ("max_hp", stat_bonus * 15),
        "cha": ("eva", stat_bonus * 2),
        "int": ("matk", stat_bonus * 4),
        "agi": ("init_mod", stat_bonus * 2),
        "luk": ("crit", stat_bonus * 3),
        "luck": ("crit", stat_bonus * 3),
    }
    mapped_stat_key, mapped_stat_val = _trophy_stat_map.get(raw_stat_key, ("eva", stat_bonus * 2))
    t_aff_bonus = stat_bonus + (1 if raw_stat_key == "cha" else 0)
    t_name = pick_localized_text(trophy_spec.get("names"), lang_code, "Seasonal Keepsake")
    t_desc = pick_localized_text(trophy_spec.get("descriptions"), lang_code, "")
    t_type = str(trophy_spec.get("item_type") or "Accessory")
    t_slot = str(trophy_spec.get("slot") or "Accessory 1")

    t_meta: Dict[str, Any] = {
        "name": t_name,
        "item_type": t_type,
        "slot": t_slot,
        "tier": trophy_tier,
        "party_level_scaled": lvl,
        "seasonal_tag": f"apex_{canon_season}_{safe_year}",
        "element": str(trophy_spec.get("element") or "aether"),
        "stat_modifiers": {mapped_stat_key: mapped_stat_val},
        "social_affinity_bonus": t_aff_bonus,
        "social_profile": {
            "style": "formal",
            "visibility": "concealable",
            "impression_bonus": t_aff_bonus,
        },
        "tags": ["seasonal_apex_trophy", f"season_{canon_season}"],
        "is_narrative": not eff_combat,
    }
    trophy_item = {
        "name": t_name,
        "item_type": t_type,
        "slot": t_slot,
        "tier": trophy_tier,
        "description": t_desc,
        "metadata": t_meta,
        "effect": serialize_item(t_meta),
    }

    return {
        "contract_id": str(variant_spec.get("contract_id") or f"apex_{canon_season}_{variant_key}"),
        "variant": variant_key,
        "season": canon_season,
        "year": safe_year,
        "unlock_day": unlock_day,
        "accepted_grace_days": grace_days,
        "title": pick_localized_text(variant_spec.get("titles"), lang_code, f"{canon_season.title()} Apex Contract"),
        "summary": pick_localized_text(variant_spec.get("summaries"), lang_code, ""),
        "objective": pick_localized_text(variant_spec.get("objectives"), lang_code, ""),
        "codex_hint_id": str(variant_spec.get("codex_hint_id") or ""),
        "element": str(variant_spec.get("element") or "aether"),
        "threat_grade": str(variant_spec.get("threat_grade") or "A"),
        "reward_xp": reward_xp,
        "reward_gold": reward_gold,
        "trophy_item": trophy_item,
    }


def is_apex_contract_expired(
    *,
    contract_season: str,
    contract_year: int,
    current_season: str,
    current_year: int,
    current_day_of_season: int,
    is_accepted: bool,
) -> bool:
    """Return True if a seasonal Apex contract has expired (unaccepted expires immediately; accepted gets 3d grace)."""
    c_season = normalize_season_key(contract_season)
    cur_season = normalize_season_key(current_season)
    c_idx = (max(1, int(contract_year or 1)) - 1) * len(SEASONS) + SEASONS.index(c_season)
    cur_idx = (max(1, int(current_year or 1)) - 1) * len(SEASONS) + SEASONS.index(cur_season)

    season_diff = cur_idx - c_idx
    if season_diff <= 0:
        return False
    if season_diff >= 2:
        return True

    if not is_accepted:
        return True

    catalog = load_seasonal_mechanics_catalog()
    apex_cfg = (catalog.get("seasonal_spawn_weights") or {}).get("seasonal_apex_contracts") or {}
    grace_days = int(apex_cfg.get("accepted_grace_days") or 3)
    return max(1, int(current_day_of_season or 1)) > grace_days


__all__ = [
    "compute_bounty_seasonal_weight",
    "compute_enemy_seasonal_weight",
    "compute_folklore_seasonal_weight",
    "is_apex_contract_expired",
    "resolve_seasonal_apex_contract",
    "weight_folklore_codex_candidates",
]
