from __future__ import annotations
from .constants import *
import functools
import hashlib
import json
import pickle
import re
from typing import Dict, Any, List, Mapping, Optional, Tuple
from content.data_paths import (
    LOCATIONS_SEED_DIR as _SEED_PATH,
    load_locations_seed_catalog,
    register_catalog_cache_clear_hook,
)
import db


_LOCATION_SEEDS_CACHE: Dict[str, Any] = {}
_SEED_PROP_SLUG_CACHE: Dict[str, Dict[str, str]] = {}
_NORMALIZED_SEED_CACHE: Dict[Tuple[str, bool, bool, bool], bytes] = {}


def _clear_location_seeds_caches() -> None:
    _LOCATION_SEEDS_CACHE.clear()
    _SEED_PROP_SLUG_CACHE.clear()
    _NORMALIZED_SEED_CACHE.clear()


register_catalog_cache_clear_hook(_clear_location_seeds_caches)

def _load_seeds() -> Dict[str, Any]:
    global _LOCATION_SEEDS_CACHE
    if not _LOCATION_SEEDS_CACHE and _SEED_PATH.is_dir():
        try:
            _LOCATION_SEEDS_CACHE = load_locations_seed_catalog()
        except Exception:
            _LOCATION_SEEDS_CACHE = {}
    return _LOCATION_SEEDS_CACHE

_SLUG_STRIP_RE = re.compile(r"[^\w\s-]")
_SLUG_SPACE_RE = re.compile(r"[-\s]+")
_PROP_SPLIT_RE = re.compile(r"[\s_-]+")
_CTRL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]+")
_WS_COLLAPSE_RE = re.compile(r"\s+")


@functools.lru_cache(maxsize=8192)
def _slugify_location_cached(low_text: str) -> str:
    cleaned = _SLUG_STRIP_RE.sub("", low_text).strip()
    return _SLUG_SPACE_RE.sub("_", cleaned) or "loc"


def slugify_location(text: str) -> str:
    if not text:
        return "loc"
    return _slugify_location_cached(str(text).lower())

_slugify = slugify_location

_MIXED_SLUG_RE = re.compile(r"^[^\W_']+(?:'[^\W_']+)?(?:[_-][^\W_']+(?:'[^\W_']+)?)+$", re.UNICODE)
_KEBAB_SLUG_RE = re.compile(r"^[^\W_']+(?:'[^\W_']+)?(?:-[^\W_']+(?:'[^\W_']+)?)+$", re.UNICODE)


def _looks_like_prop_slug(text: str) -> bool:
    """Return True when `text` looks like a raw machine slug (e.g. 'central_reception_rotunda_directory')."""
    s = str(text or "").strip()
    if not s or " " in s:
        return False
    if "_" in s:
        return bool(_MIXED_SLUG_RE.match(s))
    if "-" in s and s == s.lower():
        return bool(_KEBAB_SLUG_RE.match(s))
    return False


def _format_prop_slug_display(fp_clean: str) -> str:
    all_upper = fp_clean.isupper()
    words = [w for w in _PROP_SPLIT_RE.split(fp_clean.strip()) if w]
    out: list[str] = []
    for w in words:
        stem, sep, tail = w.partition("'")
        if (
            not all_upper
            and 2 <= len(stem) <= 5
            and stem.isupper()
            and any(ch.isalpha() for ch in stem)
        ):
            out.append(stem + (sep + tail.lower() if sep else ""))
        else:
            out.append(w[:1].upper() + w[1:].lower())
    return " ".join(out)


def _collect_props_from_seed_obj(obj: Any, out: Dict[str, str]) -> None:
    if isinstance(obj, Mapping):
        raw_props = obj.get("props")
        if isinstance(raw_props, list):
            for pr in raw_props:
                if isinstance(pr, str) and pr.strip():
                    out.setdefault(_slugify(pr), pr.strip())
        for val in obj.values():
            if isinstance(val, (dict, list)):
                _collect_props_from_seed_obj(val, out)
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                _collect_props_from_seed_obj(item, out)


def _get_seed_prop_slug_map(scenario_key: str = "") -> Dict[str, str]:
    """Return cached {prop_slug: human_prop_label} map built from static seed data."""
    cache_key = str(scenario_key or "__all__").strip().lower() or "__all__"
    if cache_key in _SEED_PROP_SLUG_CACHE:
        return _SEED_PROP_SLUG_CACHE[cache_key]
    seeds = _load_seeds()
    slug_map: Dict[str, str] = {}
    if scenario_key:
        scen_data = get_scenario_seed_data(scenario_key)
        _collect_props_from_seed_obj(scen_data, slug_map)
    if not slug_map:
        all_cached = _SEED_PROP_SLUG_CACHE.get("__all__")
        if all_cached is None:
            all_cached = {}
            _collect_props_from_seed_obj(seeds, all_cached)
            _SEED_PROP_SLUG_CACHE["__all__"] = all_cached
        slug_map = all_cached
    _SEED_PROP_SLUG_CACHE[cache_key] = slug_map
    return slug_map


def humanize_focal_point(
    raw_value: Any,
    *,
    detailed_props: Optional[List[dict]] = None,
    session_id: int = 0,
    node_id: str = "",
    scenario_key: str = "",
    char_name: str = "",
) -> str:
    """Resolve raw prop slugs to their canonical display labels while preserving prose focal points."""
    raw_clean = _CTRL_CHAR_RE.sub(" ", str(raw_value or ""))
    raw_clean = _WS_COLLAPSE_RE.sub(" ", raw_clean).strip()[:100].strip()
    if not raw_clean:
        return ""

    has_outer_brackets = raw_clean.startswith("[") and raw_clean.endswith("]")
    fp_clean = raw_clean[1:-1].strip() if has_outer_brackets else raw_clean
    if not fp_clean:
        return ""

    fp_low = fp_clean.lower()
    fp_slug = _slugify(fp_clean)
    fp_poss = fp_low.replace("_s_", "s_")
    _is_slug_shape = _looks_like_prop_slug(fp_clean)
    _single_token_lower = bool(" " not in fp_clean and (fp_clean == fp_low or _is_slug_shape))

    props_list = [dict(p) for p in (detailed_props or []) if isinstance(p, dict) and p.get("name")]
    if not props_list and session_id and node_id and (_is_slug_shape or _single_token_lower):
        try:
            props_list = get_detailed_node_props(
                int(session_id or 0),
                str(node_id),
                scenario_key=scenario_key,
                char_name=char_name,
            ) or []
        except Exception:
            props_list = []

    for p in props_list:
        p_name = str(p.get("name") or "").strip()
        p_slug = str(p.get("slug") or _slugify(p_name)).strip().lower()
        if p_name and (fp_low == p_slug or fp_slug == p_slug or fp_poss == p_slug or fp_low == p_name.lower()):
            if p_name == "Player's Desk" and char_name and is_school_scenario(scenario_key):
                return get_session_player_desk_name(session_id, char_name=char_name)
            return p_name

    if _is_slug_shape or _single_token_lower:
        seed_map = _get_seed_prop_slug_map(scenario_key)
        matched_seed = seed_map.get(fp_low) or seed_map.get(fp_slug) or seed_map.get(fp_poss)
        if not matched_seed and scenario_key:
            fallback_map = _get_seed_prop_slug_map("")
            matched_seed = fallback_map.get(fp_low) or fallback_map.get(fp_slug) or fallback_map.get(fp_poss)
        if matched_seed:
            if matched_seed == "Player's Desk" and char_name and is_school_scenario(scenario_key):
                return get_session_player_desk_name(session_id, char_name=char_name)
            return matched_seed

    if _is_slug_shape:
        return _format_prop_slug_display(fp_clean)

    return raw_clean

def _filter_seed_subs_for_nsfw(subs: list[dict], allow_nsfw: bool) -> list[dict]:
    if not subs:
        return []
    if allow_nsfw:
        return [dict(s) for s in subs]
    return [dict(s) for s in subs if not s.get("nsfw_only")]


def _filter_seed_primaries_for_nsfw(primaries: list[dict], allow_nsfw: bool) -> list[dict]:
    if not primaries:
        return []
    out: list[dict] = []
    for p in primaries:
        if not allow_nsfw and p.get("nsfw_only"):
            continue
        p_copy = dict(p)
        p_copy["sub_locations"] = _filter_seed_subs_for_nsfw(p.get("sub_locations") or [], allow_nsfw)
        out.append(p_copy)
    return out


def _filter_seed_zones_for_nsfw(zones: list[dict], allow_nsfw: bool) -> list[dict]:
    """Filters out `nsfw_only: True` primary facilities and sub-locations when `allow_nsfw` is False."""
    if not zones:
        return []
    filtered_zones: list[dict] = []
    for z in zones:
        if not allow_nsfw and z.get("nsfw_only"):
            continue
        z_copy = dict(z)
        z_copy["primary_locations"] = _filter_seed_primaries_for_nsfw(z.get("primary_locations") or [], allow_nsfw)
        filtered_zones.append(z_copy)
    return filtered_zones


def _default_primary_realm_meta_for_seed(base_key: str) -> tuple[str, str]:
    bk = str(base_key or "world").strip().lower()
    if "anomalous" in bk or "urban" in bk:
        return (f"realm_{slugify_location(bk)}_city", "Metropolitan District")
    if "sci_fi" in bk or "space" in bk:
        return ("realm_scifi_station", "{session_station}")
    if "high_school" in bk or "slice_of_life" in bk:
        return (f"realm_{slugify_location(bk)}_primary", "Local World")
    return (f"realm_{slugify_location(bk)}_primary", "Mortal World")


def _normalize_scenario_realms_payload(raw_scen: Mapping[str, Any], base_key: str, allow_nsfw: bool) -> dict:
    """Normalizes both legacy 'zones' and modern 'realms' scenario payloads into a unified dict."""
    out = dict(raw_scen)
    raw_realms = out.get("realms")
    if isinstance(raw_realms, list) and raw_realms:
        norm_realms: list[dict] = []
        primary_zones: list[dict] = []
        secondary_zones: list[dict] = []
        for r in raw_realms:
            if not isinstance(r, Mapping):
                continue
            if not allow_nsfw and r.get("nsfw_only"):
                continue
            r_copy = dict(r)
            # Rule 3 enforcement at seed normalization: REALM never carries atmosphere/theme/features/sensory
            for atm_k in ("theme", "features", "sensory", "atmosphere"):
                r_copy.pop(atm_k, None)
            if r_copy.get("zones"):
                r_copy["zones"] = _filter_seed_zones_for_nsfw(r_copy.get("zones") or [], allow_nsfw)
            if r_copy.get("primary_locations"):
                r_copy["primary_locations"] = _filter_seed_primaries_for_nsfw(r_copy.get("primary_locations") or [], allow_nsfw)
            if r_copy.get("sub_locations"):
                r_copy["sub_locations"] = _filter_seed_subs_for_nsfw(r_copy.get("sub_locations") or [], allow_nsfw)
            norm_realms.append(r_copy)
            target_bucket = primary_zones if r_copy.get("is_primary_realm") else secondary_zones
            for z in (r_copy.get("zones") or []):
                target_bucket.append(z)
        out["realms"] = norm_realms
        out["zones"] = primary_zones
        out["realm_portals"] = [dict(p) for p in (out.get("realm_portals") or []) if isinstance(p, Mapping)]
        out["dynamic_realm_templates"] = [dict(t) for t in (out.get("dynamic_realm_templates") or []) if isinstance(t, Mapping)]
        return out

    filtered_zones = _filter_seed_zones_for_nsfw(out.get("zones") or [], allow_nsfw)
    r_id, r_name = _default_primary_realm_meta_for_seed(base_key)
    out["zones"] = filtered_zones
    out["realms"] = [{
        "id": r_id,
        "name": r_name,
        "realm_kind": "world",
        "is_primary_realm": True,
        "is_hidden": False,
        "comms_isolated": False,
        "npc_spillover": False,
        "time_scale": 1.0,
        "has_local_safe_hub": True,
        "exit_mode": "open",
        "zones": filtered_zones,
    }]
    out["realm_portals"] = [dict(p) for p in (out.get("realm_portals") or []) if isinstance(p, Mapping)]
    out["dynamic_realm_templates"] = [dict(t) for t in (out.get("dynamic_realm_templates") or []) if isinstance(t, Mapping)]
    return out


def _merge_realm_lists_by_id(realm_lists: list[list[dict]]) -> list[dict]:
    """Merges multi-tag scenario realm lists cleanly by realm id."""
    merged_by_id: dict[str, dict] = {}
    ordered_ids: list[str] = []
    has_primary = False
    for r_list in realm_lists:
        for r in r_list:
            rid = str(r.get("id") or "")
            if not rid:
                continue
            if rid not in merged_by_id:
                rc = dict(r)
                if rc.get("is_primary_realm"):
                    if has_primary:
                        rc["is_primary_realm"] = False
                    else:
                        has_primary = True
                merged_by_id[rid] = rc
                ordered_ids.append(rid)
                continue
            existing = merged_by_id[rid]
            if r.get("zones"):
                ex_z = list(existing.get("zones") or [])
                ex_z_ids = {str(z.get("id") or "") for z in ex_z}
                for z in r["zones"]:
                    if str(z.get("id") or "") not in ex_z_ids:
                        ex_z.append(dict(z))
                        ex_z_ids.add(str(z.get("id") or ""))
                existing["zones"] = ex_z
            if r.get("primary_locations"):
                ex_p = list(existing.get("primary_locations") or [])
                ex_p_ids = {str(p.get("id") or "") for p in ex_p}
                for p in r["primary_locations"]:
                    if str(p.get("id") or "") not in ex_p_ids:
                        ex_p.append(dict(p))
                        ex_p_ids.add(str(p.get("id") or ""))
                existing["primary_locations"] = ex_p
            if r.get("sub_locations"):
                ex_s = list(existing.get("sub_locations") or [])
                ex_s_ids = {str(s.get("id") or "") for s in ex_s}
                for s in r["sub_locations"]:
                    if str(s.get("id") or "") not in ex_s_ids:
                        ex_s.append(dict(s))
                        ex_s_ids.add(str(s.get("id") or ""))
                existing["sub_locations"] = ex_s
    return [merged_by_id[rid] for rid in ordered_ids]


def get_scenario_seed_data(scenario_key: str) -> dict:
    """Helper to get seed data for scenario or combine realms/zones across all active tags for multi-genre custom scenarios."""
    data = _load_seeds()
    allow_nsfw = False
    try:
        from content import scenario_data
        allow_nsfw = bool(scenario_data.is_nsfw_scenario(scenario_key or ""))
    except Exception:
        allow_nsfw = "nsfw" in str(scenario_key or "").lower()

    if not scenario_key:
        raw = data.get("fantasy") or data.get("high_school_drama") or {}
        return _normalize_scenario_realms_payload(raw, "fantasy", allow_nsfw)

    resolved_key = scenario_key if scenario_key in data else TAG_TO_LOCATION_SEED_KEY.get(scenario_key, "")
    scen_data = data.get(resolved_key) if resolved_key else None
    if not scen_data:
        try:
            from content.scenario_data import get_scenario
            scen = get_scenario(scenario_key)
            base = scen.get("base_scenario")
            if base and base in data:
                resolved_key = base
                scen_data = data.get(base)
            elif base and TAG_TO_LOCATION_SEED_KEY.get(base) in data:
                resolved_key = TAG_TO_LOCATION_SEED_KEY[base]
                scen_data = data.get(resolved_key)
            if not scen_data:
                tags = scen.get("tags") or []
                tag_realms: list[list[dict]] = []
                tag_portals: list[dict] = []
                tag_templates: list[dict] = []
                seen_portals: set[tuple[str, str, str]] = set()
                seen_tmpls: set[str] = set()
                for tag in tags:
                    k = tag if tag in data else TAG_TO_LOCATION_SEED_KEY.get(tag, "")
                    if k in data:
                        norm_tag = _normalize_scenario_realms_payload(data[k], k, allow_nsfw)
                        tag_realms.append(norm_tag["realms"])
                        for p in norm_tag.get("realm_portals") or []:
                            pk = (str(p.get("from_node_id") or ""), str(p.get("to_node_id") or ""), str(p.get("edge_type") or ""))
                            if pk not in seen_portals:
                                seen_portals.add(pk)
                                tag_portals.append(p)
                        for tmpl in norm_tag.get("dynamic_realm_templates") or []:
                            tk = str(tmpl.get("template_id") or tmpl.get("id") or "")
                            if tk and tk not in seen_tmpls:
                                seen_tmpls.add(tk)
                                tag_templates.append(tmpl)
                if tag_realms:
                    merged_realms = _merge_realm_lists_by_id(tag_realms)
                    merged_zones = [
                        z for r in merged_realms for z in (r.get("zones") or [])
                    ]
                    scen_data = {
                        "realms": merged_realms,
                        "zones": merged_zones,
                        "realm_portals": tag_portals,
                        "dynamic_realm_templates": tag_templates,
                    }
                    resolved_key = scenario_key
        except Exception:
            pass
    if not scen_data:
        resolved_key = "fantasy" if "fantasy" in data else "high_school_drama"
        scen_data = data.get(resolved_key) or {}

    can_cache = (
        bool(_LOCATION_SEEDS_CACHE)
        and (data is _LOCATION_SEEDS_CACHE)
        and bool(resolved_key)
        and (scen_data is data.get(resolved_key))
    )
    norm_cache_key: Optional[Tuple[str, bool, bool, bool]] = None
    if can_cache:
        scen_str = str(scenario_key or "")
        try:
            from content import scenario_data as _sd_cache
            is_anom_hs_flag = bool(_sd_cache.is_anomalous_high_school_scenario(scen_str))
            is_school_flag = bool(is_school_scenario(scen_str) or is_anom_hs_flag)
        except Exception:
            low_s = scen_str.lower()
            is_anom_hs_flag = "anomalous_high_school" in low_s
            is_school_flag = bool(is_school_scenario(scen_str) or is_anom_hs_flag)
        norm_cache_key = (str(resolved_key), is_school_flag, is_anom_hs_flag, bool(allow_nsfw))
        cached_blob = _NORMALIZED_SEED_CACHE.get(norm_cache_key)
        if cached_blob is not None:
            return pickle.loads(cached_blob)

    out = _normalize_scenario_realms_payload(scen_data, resolved_key or scenario_key, allow_nsfw)
    if "zones" in out:
        out["zones"] = ensure_school_club_topology_in_zones(
            out.get("zones") or [],
            scenario_key=scenario_key or "",
            allow_nsfw=allow_nsfw,
        )
        for r in out.get("realms") or []:
            if r.get("zones"):
                r["zones"] = ensure_school_club_topology_in_zones(
                    r.get("zones") or [],
                    scenario_key=scenario_key or "",
                    allow_nsfw=allow_nsfw,
                )
    if can_cache and norm_cache_key is not None:
        _NORMALIZED_SEED_CACHE[norm_cache_key] = pickle.dumps(out, protocol=5)
    return out


def get_seed_node_metadata(node_id_or_name: str, scenario_key: str = "high_school_drama") -> Dict[str, Any]:
    """
    Returns static metadata flags (`is_discreet`, `is_private_intimate`, `gender_restriction`,
    `grade_exclusive`, `suite_fee`, `nsfw_only`) for a facility or sub-location from `content/json/locations/seeds/`.
    """
    target = str(node_id_or_name or "").strip().lower()
    if not target:
        return {}
    if "➔" in target:
        parts = [p.strip() for p in target.split("➔") if p.strip()]
        leaf_target = parts[-1] if parts else target
    else:
        leaf_target = target

    scen_data = get_scenario_seed_data(scenario_key)
    zones = list(scen_data.get("zones") or [])
    for r in scen_data.get("realms") or []:
        if r.get("primary_locations"):
            zones.append({"id": r.get("id", ""), "name": r.get("name", ""), "primary_locations": r.get("primary_locations") or []})
        if r.get("sub_locations"):
            zones.append({"id": r.get("id", ""), "name": r.get("name", ""), "primary_locations": [{"id": r.get("id", ""), "name": r.get("name", ""), "sub_locations": r.get("sub_locations") or []}]})
    for z in zones:
        for p in z.get("primary_locations") or []:
            p_id = str(p.get("id") or "").lower()
            p_name = str(p.get("name") or "").lower()
            if leaf_target in (p_id, p_name):
                return {
                    "id": p.get("id", ""),
                    "name": p.get("name", ""),
                    "zone_id": z.get("id", ""),
                    "is_discreet": bool(p.get("is_discreet")),
                    "is_private_intimate": bool(p.get("is_private_intimate")),
                    "gender_restriction": str(p.get("gender_restriction") or "").lower(),
                    "grade_exclusive": str(p.get("grade_exclusive") or ""),
                    "suite_fee": int(p.get("suite_fee") or 0),
                    "nsfw_only": bool(p.get("nsfw_only")),
                }
            for s in p.get("sub_locations") or []:
                s_id = str(s.get("id") or "").lower()
                s_name = str(s.get("name") or "").lower()
                if leaf_target in (s_id, s_name) or target in (s_id, s_name):
                    return {
                        "id": s.get("id", ""),
                        "name": s.get("name", ""),
                        "parent_id": p.get("id", ""),
                        "parent_name": p.get("name", ""),
                        "zone_id": z.get("id", ""),
                        "is_discreet": bool(s.get("is_discreet")),
                        "is_private_intimate": bool(s.get("is_private_intimate") or p.get("is_private_intimate")),
                        "gender_restriction": str(s.get("gender_restriction") or p.get("gender_restriction") or "").lower(),
                        "grade_exclusive": str(s.get("grade_exclusive") or ""),
                        "suite_fee": int(s.get("suite_fee") or 0),
                        "nsfw_only": bool(s.get("nsfw_only") or p.get("nsfw_only")),
                    }
    return {}


def get_discreet_locations_for_scenario(scenario_key: str = "high_school_drama", session_id: int = 0) -> List[Dict[str, Any]]:
    """Returns all seeded `is_discreet: True` rooms (with session-resolved 3-tier paths if `session_id` is given)."""
    scen_data = get_scenario_seed_data(scenario_key)
    results: List[Dict[str, Any]] = []
    node_path_by_id: Dict[str, str] = {}
    if session_id:
        try:
            for r in db.get_session_locations(session_id) or []:
                lid = str(r.get("location_id") or "")
                if lid:
                    node_path_by_id[lid] = f"{r.get('zone_name', '')} ➔ {r.get('primary_name', '')} ➔ {r.get('sub_name', '')}"
        except Exception:
            pass
    for z in scen_data.get("zones") or []:
        z_id = z.get("id", "")
        z_name = z.get("name", "")
        for p in z.get("primary_locations") or []:
            p_id = p.get("id", "")
            p_name = p.get("name", "")
            for s in p.get("sub_locations") or []:
                if s.get("is_discreet"):
                    s_id = s.get("id", "")
                    s_name = s.get("name", "")
                    full_path = node_path_by_id.get(s_id) or f"{z_name} ➔ {p_name} ➔ {s_name}"
                    results.append({
                        "node_id": s_id,
                        "name": s_name,
                        "facility_id": p_id,
                        "facility_name": p_name,
                        "zone_id": z_id,
                        "zone_name": z_name,
                        "path": full_path,
                    })
    for r in scen_data.get("realms") or []:
        r_id = r.get("id", "")
        r_name = r.get("name", "")
        for p in r.get("primary_locations") or []:
            p_id = p.get("id", "")
            p_name = p.get("name", "")
            for s in p.get("sub_locations") or []:
                if s.get("is_discreet"):
                    s_id = s.get("id", "")
                    s_name = s.get("name", "")
                    full_path = node_path_by_id.get(s_id) or f"{r_name} ➔ {p_name} ➔ {s_name}"
                    results.append({
                        "node_id": s_id,
                        "name": s_name,
                        "facility_id": p_id,
                        "facility_name": p_name,
                        "zone_id": r_id,
                        "zone_name": r_name,
                        "path": full_path,
                    })
        for rz in r.get("zones") or []:
            rz_id = rz.get("id", "")
            rz_name = rz.get("name", "")
            for p in rz.get("primary_locations") or []:
                p_id = p.get("id", "")
                p_name = p.get("name", "")
                for s in p.get("sub_locations") or []:
                    if s.get("is_discreet"):
                        s_id = s.get("id", "")
                        s_name = s.get("name", "")
                        full_path = node_path_by_id.get(s_id) or f"{rz_name} ➔ {p_name} ➔ {s_name}"
                        results.append({
                            "node_id": s_id,
                            "name": s_name,
                            "facility_id": p_id,
                            "facility_name": p_name,
                            "zone_id": rz_id,
                            "zone_name": rz_name,
                            "path": full_path,
                        })
    return results

def is_school_scenario(scenario_key: str) -> bool:
    """Checks if scenario is an academic/school setting.

    The Anomalous High hybrid is deliberately excluded: it runs on the Anomalous Incursions
    city topology and opts into campus systems via `scenario_data.has_school_campus_mechanics()`.
    """
    scen = str(scenario_key or "").lower().strip()
    if "anomalous_high_school" in scen:
        return False
    if any(k in scen for k in ("high_school", "school", "furry_high_school", "academy")):
        return True
    try:
        from content.scenario_data import has_tag
        return bool(
            has_tag(scen, "high_school")
            or has_tag(scen, "high_school_drama")
        )
    except Exception:
        return False

def get_session_school_name(session_id: int = 0, scenario_key: str = "high_school_drama") -> str:
    """Retrieves or deterministically generates the unique dynamic school name for a session."""
    if session_id:
        try:
            wnodes = db.get_session_world_nodes(session_id) or []
            for n in wnodes:
                if (
                    n.get("node_type") == "ZONE"
                    and n.get("node_id") in ("zone_school_campus", "zone_school_main", "zone_school", "zone_campus")
                ):
                    z_node_name = str(n.get("name") or "").strip()
                    if z_node_name and "{" not in z_node_name and z_node_name not in (
                        "Main Academy Campus", "Main Academy Building", "World Region"
                    ):
                        return z_node_name
        except Exception:
            pass

        existing = db.get_session_locations(session_id)
        for r in existing:
            z = r.get("zone_name") or ""
            if z and "{session_school}" not in z and z not in ("Main Academy Campus", "Main Academy Building") and z not in (
                "Commercial District", "Downtown", "City Center", "Residential District", "Residential Neighborhood",
                "School Grounds & Athletics", "Local Park & Waterfront", "World Region",
                "Starting Zone", "Main Area", "Seaside & Coastal Bay", "Recreational Mountain Park", "Recreational Park"
            ):
                loc_id = r.get("location_id") or ""
                p_name = r.get("primary_name") or ""
                s_name = r.get("sub_name") or ""
                if (
                    loc_id in ("sub_school_gate", "sub_homeroom", "sub_student_council", "loc_student_council", "loc_homeroom")
                    or "Main Academic Building" in p_name
                    or "Student Council & Clubroom Wing" in p_name
                    or "Student Council Executive Office" in s_name
                    or p_name in (
                        "Main Campus Building", "Homeroom Classroom", "Empty Classroom", "School Hallways", "2F Hallway",
                        "Teachers' Staff Room", "School Library", "Chemistry & Science Lab",
                        "School Rooftop", "Gymnasium", "Main Gymnasium", "School Main Gates"
                    )
                    or s_name in (
                        "Homeroom Classroom", "Empty Classroom", "School Hallways", "2F Hallway",
                        "Teachers' Staff Room", "School Library", "Chemistry & Science Lab",
                        "School Rooftop", "Gymnasium", "Main Gymnasium", "School Main Gates"
                    )
                    or "Homeroom" in s_name
                ):
                    return z

    from content.namegen import generate_school_name
    h_val = _world_seed(session_id)
    return generate_school_name(scenario=scenario_key, hash_val=h_val)

def _world_seed(session_id: int = 0) -> int | None:
    """Resolve the session's stable procedural `world_seed` (or None when no session_id)."""
    return db.get_session_world_seed(int(session_id)) if session_id else None


def _world_seed_or_1(session_id: int = 0) -> int:
    """Resolve the session's stable procedural `world_seed` (defaulting to 1)."""
    return db.get_session_world_seed(int(session_id)) if session_id else 1


def get_session_classroom_name(session_id: int = 0, scenario_key: str = "high_school_drama") -> str:
    """Retrieves or deterministically generates the unique dynamic classroom name for a session."""
    if session_id:
        existing = db.get_session_locations(session_id)
        for r in existing:
            for val in (r.get("sub_name") or "", r.get("primary_name") or ""):
                if val and val != "Homeroom Classroom" and "Homeroom" in val and "Desk" not in val:
                    return val

    from content.namegen import generate_classroom_name
    h_val = _world_seed(session_id)
    return generate_classroom_name(scenario=scenario_key, hash_val=h_val)

def get_session_park_name(session_id: int = 0, scenario_key: str = "high_school_drama") -> str:
    """Retrieves or deterministically generates the unique dynamic park name for a session."""
    if session_id:
        existing = db.get_session_locations(session_id)
        for r in existing:
            p = r.get("primary_name") or ""
            if p and p not in ("Neighborhood Park", "Local Park", "loc_local_park") and "university" not in p.lower() and ("Park" in p or "Gardens" in p or "Grove" in p or ("Commons" in p and "campus" not in p.lower())):
                return p

    from content.namegen import generate_park_name
    h_val = _world_seed(session_id)
    return generate_park_name(scenario=scenario_key, hash_val=h_val)

def get_session_cafe_name(session_id: int = 0, scenario_key: str = "high_school_drama") -> str:
    """Retrieves or deterministically generates the unique dynamic café name for a session."""
    if session_id:
        existing = db.get_session_locations(session_id)
        for r in existing:
            p = r.get("primary_name") or ""
            if p and p not in ("Local Café", "Sunny Days Café", "loc_cafe") and "cafeteria" not in p.lower() and re.search(r"\b(?:caf[eé]|bakery|tea)\b", p, re.IGNORECASE):
                return p

    from content.namegen import generate_cafe_name
    h_val = _world_seed(session_id)
    return generate_cafe_name(scenario=scenario_key, hash_val=h_val)

def get_session_arcade_name(session_id: int = 0, scenario_key: str = "high_school_drama") -> str:
    """Retrieves or deterministically generates the unique dynamic arcade center name for a session."""
    if session_id:
        existing = db.get_session_locations(session_id)
        for r in existing:
            p = r.get("primary_name") or ""
            if p and p not in ("Game Arcade", "Pixel Paradise Arcade", "loc_arcade") and ("Arcade" in p or "Game Center" in p or "Lounge" in p):
                return p

    from content.namegen import generate_arcade_name
    h_val = _world_seed(session_id)
    return generate_arcade_name(scenario=scenario_key, hash_val=h_val)

def get_session_ripperdoc_name(session_id: int = 0, scenario_key: str = "cyberpunk") -> str:
    """Retrieves or deterministically generates the unique dynamic ripperdoc clinic name for a session."""
    if session_id:
        existing = db.get_session_locations(session_id)
        for r in existing:
            p = r.get("primary_name") or ""
            if p and p not in ("Ripperdoc Clinic", "loc_ripperdoc_clinic") and ("Ripperdoc" in p or "Clinic" in p or "Augmentation" in p or "Surgery" in p):
                return p

    from content.namegen import generate_ripperdoc_name
    h_val = _world_seed(session_id)
    return generate_ripperdoc_name(scenario=scenario_key, hash_val=h_val)

def get_session_kingdom_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic kingdom name."""
    from content.namegen import generate_kingdom_name
    h_val = _world_seed(session_id)
    return generate_kingdom_name(scenario=scenario_key, hash_val=h_val)

def get_session_forest_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic regular forest / woods name."""
    from content.namegen import generate_forest_name
    h_val = _world_seed(session_id)
    return generate_forest_name(scenario=scenario_key, hash_val=h_val)

def get_session_ancient_forest_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic primeval ancient forest name."""
    from content.namegen import generate_ancient_forest_name
    h_val = _world_seed(session_id)
    return generate_ancient_forest_name(scenario=scenario_key, hash_val=h_val)

def get_session_plains_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic farmlands / plains biome name."""
    from content.namegen import generate_plains_name
    h_val = _world_seed(session_id)
    return generate_plains_name(scenario=scenario_key, hash_val=h_val)

def get_session_harbor_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic coastal harbor town name."""
    from content.namegen import generate_harbor_name
    h_val = _world_seed(session_id)
    return generate_harbor_name(scenario=scenario_key, hash_val=h_val)

def get_session_tundra_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic frozen snow / tundra biome name."""
    from content.namegen import generate_tundra_name
    h_val = _world_seed(session_id)
    return generate_tundra_name(scenario=scenario_key, hash_val=h_val)

def get_session_volcano_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic volcanic ashlands biome name."""
    from content.namegen import generate_volcano_name
    h_val = _world_seed(session_id)
    return generate_volcano_name(scenario=scenario_key, hash_val=h_val)

def get_session_shadowlands_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic cursed shadowlands biome name."""
    from content.namegen import generate_shadowlands_name
    h_val = _world_seed(session_id)
    return generate_shadowlands_name(scenario=scenario_key, hash_val=h_val)

def get_session_caves_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic deep cave network biome name."""
    from content.namegen import generate_caves_name
    h_val = _world_seed(session_id)
    return generate_caves_name(scenario=scenario_key, hash_val=h_val)

def get_session_chasm_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic underworld chasm biome name."""
    from content.namegen import generate_chasm_name
    h_val = _world_seed(session_id)
    return generate_chasm_name(scenario=scenario_key, hash_val=h_val)

def get_session_dungeon_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic ancient dungeon complex biome name."""
    from content.namegen import generate_dungeon_name
    h_val = _world_seed(session_id)
    return generate_dungeon_name(scenario=scenario_key, hash_val=h_val)

def get_session_mountain_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic mountain range name."""
    from content.namegen import generate_mountain_name
    h_val = _world_seed(session_id)
    return generate_mountain_name(scenario=scenario_key, hash_val=h_val)

def get_session_desert_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic desert biome name."""
    from content.namegen import generate_desert_name
    h_val = _world_seed(session_id)
    return generate_desert_name(scenario=scenario_key, hash_val=h_val)

def get_session_swamp_name(session_id: int = 0, scenario_key: str = "fantasy") -> str:
    """Generates a dynamic swamp biome name."""
    from content.namegen import generate_swamp_name
    h_val = _world_seed(session_id)
    return generate_swamp_name(scenario=scenario_key, hash_val=h_val)


def get_session_agency_name(session_id: int = 0, scenario_key: str = "urban_anomalies") -> str:
    """Generates a dynamic agency organization name."""
    from content.namegen import generate_agency_name
    h_val = _world_seed(session_id)
    return generate_agency_name(scenario=scenario_key, hash_val=h_val)

def get_session_agency_hq_name(session_id: int = 0, scenario_key: str = "urban_anomalies") -> str:
    """Generates a dynamic agency headquarters facility name."""
    from content.namegen import generate_agency_hq_name
    h_val = _world_seed(session_id)
    return generate_agency_hq_name(scenario=scenario_key, hash_val=h_val)

def get_session_agency_residence_name(session_id: int = 0, scenario_key: str = "anomalous_incursions") -> str:
    """Generates a dynamic agency residential hall facility name matching the agency acronym."""
    from content.namegen import generate_agency_name, format_org_acronym
    h_val = _world_seed(session_id)
    agency = generate_agency_name(scenario=scenario_key, hash_val=h_val)
    acronym = format_org_acronym(agency)
    return f"{acronym} Residential Hall" if acronym else f"{agency} Residential Hall"


def get_session_private_agency_name(session_id: int = 0, scenario_key: str = "anomalous_incursions", agency_index: int = 1) -> str:
    """Deterministically resolves the private agency organization name for a session."""
    from content.namegen import generate_private_agency_name
    h_val = _world_seed_or_1(session_id)
    if agency_index == 2:
        priv_1_name = generate_private_agency_name(scenario_key, hash_val=h_val, agency_index=1)
        priv_2_name = generate_private_agency_name(scenario_key, hash_val=h_val, agency_index=2)
        if priv_2_name == priv_1_name:
            priv_2_name = generate_private_agency_name(scenario_key, hash_val=h_val + 99, agency_index=3)
        return priv_2_name
    return generate_private_agency_name(scenario_key, hash_val=h_val, agency_index=1)


def get_session_private_agency_hq_name(session_id: int = 0, scenario_key: str = "anomalous_incursions", agency_index: int = 1) -> str:
    """Deterministically resolves the private agency Tier-2 HQ facility name for a session."""
    target_nid = f"loc_private_hq_{agency_index}"
    if session_id:
        try:
            node = db.get_world_node(session_id, target_nid)
            if node and node.get("name"):
                return str(node["name"])
        except Exception:
            pass
    from content.namegen import format_org_acronym
    p_name = get_session_private_agency_name(session_id, scenario_key, agency_index=agency_index)
    p_acr = format_org_acronym(p_name)
    if agency_index == 2:
        return f"{p_acr} Field Office HQ" if p_acr else f"{p_name} Office HQ"
    return f"{p_acr} Tower HQ" if p_acr else f"{p_name} Tower HQ"


def is_urban_anomalous_scenario(scenario_key: str = "") -> bool:
    """Checks if the scenario uses the Anomalous Incursions / Urban Fantasy procedural city topology."""
    s = str(scenario_key or "").lower().strip()
    if any(k in s for k in ("anomalous", "incursion", "urban_anomalies", "urban_fantasy", "scp", "control")):
        return True
    try:
        from content.scenario_data import has_tag
        return bool(has_tag(s, "urban_fantasy") or has_tag(s, "anomalous_incursions"))
    except Exception:
        return False


def get_session_city_name(session_id: int = 0, scenario_key: str = "anomalous_incursions") -> str:
    """Deterministically resolves the cohesive regional metropolis city name for a session."""
    from content.namegen import generate_urban_city_name
    h_val = _world_seed_or_1(session_id)
    return generate_urban_city_name(scenario=scenario_key, hash_val=h_val)


def get_session_urban_zone_name(session_id: int, z_id: str, raw_zone_name: str, scenario_key: str = "anomalous_incursions") -> str:
    """Deterministically generates a procedural Tier-1 Zone name for a session."""
    from content.namegen import generate_urban_zone_name
    h_val = _world_seed_or_1(session_id)
    return generate_urban_zone_name(z_id=z_id, raw_zone_name=raw_zone_name, hash_val=h_val, scenario=scenario_key)


def get_session_urban_facility_name(
    session_id: int,
    z_id: str,
    p_id: str,
    raw_primary_name: str,
    scenario_key: str = "anomalous_incursions",
    char_name: str = "",
) -> str:
    """Deterministically generates a procedural Tier-2 Primary Facility name for a session."""
    from content.namegen import generate_urban_facility_name
    h_val = _world_seed_or_1(session_id)
    return generate_urban_facility_name(
        z_id=z_id,
        p_id=p_id,
        raw_primary_name=raw_primary_name,
        hash_val=h_val,
        char_name=char_name,
        scenario=scenario_key,
    )


OUTLAW_HQ_EXTRA_WINGS: Dict[str, List[Dict[str, Any]]] = {
    "loc_cult_sanctum_hq": [
        {
            "id": "sub_cult_armory",
            "name": "Ritual Athame & Ossuary Armory",
            "access_tier": "restricted",
            "venue_profile": "none",
            "props": ["Obsidian Athame Racks", "Bone-Chiseled Glaives", "Consecrated Censer Flails", "Silvered Ritual Sharpening Stone"],
        },
        {
            "id": "sub_cult_vestments",
            "name": "Covenant Vestment & Warded Silk Loom",
            "access_tier": "restricted",
            "venue_profile": "none",
            "props": ["Sigil-Embroidered Robe Rails", "Spider-Silk Threading Loom", "Silver-Thread Mask Displays", "Anointed Cloak Steamer"],
        },
        {
            "id": "sub_cult_apotheca",
            "name": "Ichor Distillation & Blood-Letting Apotheca",
            "access_tier": "restricted",
            "venue_profile": "none",
            "props": ["Glass Alembic Stills", "Sanguine Triage Cots", "Black-Salt Crucible Bench", "Hermetic Phial Cabinets"],
        },
        {
            "id": "sub_cult_quarters",
            "name": "Initiate Refectory & Cloister Dormitories",
            "access_tier": "restricted",
            "venue_profile": "none",
            "props": ["Long Refectory Trestle", "Steaming Herbal Cauldron", "Straw-Ticking Bunk Alcoves", "Oil-Lamp Study Niche"],
        },
    ],
    "loc_clandestine_syndicate_hq": [
        {
            "id": "sub_synd_armory",
            "name": "Black-Bag Ballistics & Suppressed Ordnance Cage",
            "access_tier": "restricted",
            "venue_profile": "none",
            "props": ["Serial-Scrubbed Carbine Racks", "Suppressor Baffle Lathe", "EMP Grenade Lockers", "Ballistic Test Tank"],
        },
        {
            "id": "sub_synd_outfitter",
            "name": "Faraday-Weave & Counter-Surveillance Tailor",
            "access_tier": "restricted",
            "venue_profile": "none",
            "props": ["Faraday Trench Coat Racks", "Kevlar-Lined Suiting Forms", "IR-Baffled Mask Shelf", "Industrial Seam Welders"],
        },
        {
            "id": "sub_synd_canteen",
            "name": "Dead-Drop Espresso Lounge & Broker Commissary",
            "access_tier": "restricted",
            "venue_profile": "none",
            "props": ["Espresso & Stim Dispensers", "Vacuum-Sealed Ration Cases", "Acoustic-Masked Booths", "Burner-Phone Charging Tray"],
        },
        {
            "id": "sub_synd_quarters",
            "name": "Soundproof Standby Safehouse Bunks",
            "access_tier": "restricted",
            "venue_profile": "none",
            "props": ["Steel Capsule Bunk Stacks", "Faraday Locker Banks", "Emergency Drop Bag Pegs", "White-Noise Vent Grilles"],
        },
    ],
}


def get_outlaw_starter_residence_seeds(scenario_key: str = "anomalous_incursions") -> List[Tuple[str, str, Dict[str, Any]]]:
    """Return `(zone_id, zone_name, facility_dict)` entries for `fac_cult_residence` & `fac_syndicate_residence`."""
    scen_data = get_scenario_seed_data(scenario_key or "anomalous_incursions")
    out: List[Tuple[str, str, Dict[str, Any]]] = []
    targets = {"fac_cult_residence", "fac_syndicate_residence"}
    for z in scen_data.get("zones") or []:
        zid = str(z.get("id") or "")
        zname = str(z.get("name") or "")
        for p in z.get("primary_locations") or []:
            pid = str(p.get("id") or "")
            if pid in targets:
                out.append((zid, zname, dict(p)))
    return out


def inject_anomalous_faction_hq_facilities(zones: list[dict], session_id: int = 0, scenario_key: str = "anomalous_incursions") -> list[dict]:
    """
    When seeding an Anomalous Incursions session, deterministically injects the
    Tier-2 HQ facilities (and Tier-3 sub-locations) for Private Agency #1, Private Agency #2,
    the Occult Cult, and the Clandestine Syndicate into their assigned city zones.
    """
    try:
        from content.scenario_data import is_anomalous_incursions_scenario
        if not is_anomalous_incursions_scenario(scenario_key):
            return zones
    except Exception:
        return zones

    from content.namegen import (
        format_org_acronym,
        generate_private_agency_name,
        generate_occult_cult_name,
        generate_clandestine_syndicate_name,
    )
    import copy

    h_val = _world_seed_or_1(session_id)
    priv_1_name = generate_private_agency_name(scenario_key, hash_val=h_val, agency_index=1)
    priv_2_name = generate_private_agency_name(scenario_key, hash_val=h_val, agency_index=2)
    if priv_2_name == priv_1_name:
        priv_2_name = generate_private_agency_name(scenario_key, hash_val=h_val + 99, agency_index=3)
    cult_name = generate_occult_cult_name(scenario_key, hash_val=h_val)
    synd_name = generate_clandestine_syndicate_name(scenario_key, hash_val=h_val)

    priv_1_acronym = format_org_acronym(priv_1_name)
    priv_1_hq = f"{priv_1_acronym} Tower HQ" if priv_1_acronym else f"{priv_1_name} Tower HQ"
    priv_2_acronym = format_org_acronym(priv_2_name)
    priv_2_hq = f"{priv_2_acronym} Field Office HQ" if priv_2_acronym else f"{priv_2_name} Office HQ"

    urban_core_zones = ["zone_city_center", "zone_downtown", "zone_uptown"]
    p1_zone = urban_core_zones[h_val % 3]
    p2_zone = urban_core_zones[(h_val + 1) % 3]
    cult_zone = "zone_undercity"
    synd_zone = "zone_industrial"

    injected_by_zone = {
        p1_zone: {
            "id": "loc_private_hq_1",
            "name": priv_1_hq,
            "is_anomalous": False,
            "venue_profile": "none",
            "topology": "floorplan",
            "corridor_hub": "sub_priv1_dispatch",
            "room_edges": [
                {"from": "sub_priv1_entrance", "to": "sub_priv1_dispatch", "edge_type": "glass_partition", "sound_transmission": "muffled", "has_sightline": 1, "travel_minutes": 1},
                {"from": "sub_priv1_dispatch", "to": "sub_priv1_canteen", "edge_type": "archway", "travel_minutes": 1},
                {"from": "sub_priv1_dispatch", "to": "sub_priv1_medbay", "edge_type": "door", "travel_minutes": 2},
                {"from": "sub_priv1_dispatch", "to": "sub_priv1_quarters", "edge_type": "hallway", "travel_minutes": 2},
                {"from": "sub_priv1_dispatch", "to": "sub_priv1_armory", "edge_type": "door", "travel_minutes": 2},
                {"from": "sub_priv1_dispatch", "to": "sub_priv1_research", "edge_type": "door", "travel_minutes": 2},
                {"from": "sub_priv1_armory", "to": "sub_priv1_outfitter", "edge_type": "door", "travel_minutes": 1},
                {"from": "sub_priv1_armory", "to": "sub_priv1_training", "edge_type": "soundproof", "sound_transmission": "blocked", "has_sightline": 0, "travel_minutes": 2},
                {"from": "sub_priv1_research", "to": "sub_priv1_vault", "edge_type": "soundproof", "sound_transmission": "blocked", "has_sightline": 0, "travel_minutes": 2},
            ],
            "sub_locations": [
                {
                    "id": "sub_priv1_entrance",
                    "name": "Atrium Concierge & Biometric Turnstiles",
                    "is_entrance": 1,
                    "venue_profile": "agency_lobby",
                    "props": ["Biometric Glass Reader Pillars", "Granite Concierge Desk", "Tower Floor Directory", "Sculpted Atrium Waterwall"],
                },
                {
                    "id": "sub_priv1_dispatch",
                    "name": "Global Contracts & Telemetry Floor",
                    "venue_profile": "none",
                    "props": ["Holographic Portfolio Wall", "Slate Briefing Table", "Encrypted Telemetry Console", "Global Breach Ticker"],
                },
                {
                    "id": "sub_priv1_armory",
                    "name": "Special Ordnance & Requisition Vault",
                    "access_tier": "restricted",
                    "venue_profile": "agency_armory",
                    "props": ["Armory Requisition Console", "Serialized Smart-Weapon Racks", "Caseless Munitions Lockers", "Laser Ballistics Calibration Bench"],
                },
                {
                    "id": "sub_priv1_outfitter",
                    "name": "Ballistic Tailoring & Exo-Weave Atelier",
                    "access_tier": "restricted",
                    "venue_profile": "agency_outfitter",
                    "props": ["Exo-Weave Mannequin Row", "Custom Aramid Tailoring Pod", "Obsidian Duster Racks", "3D Body-Scan Fitting Booth"],
                },
                {
                    "id": "sub_priv1_medbay",
                    "name": "Occupational Trauma & Neural Recovery Suite",
                    "access_tier": "restricted",
                    "venue_profile": "agency_medbay",
                    "props": ["Automated Trauma Pod", "Neural Recovery Recliner", "VitaSeal Injector Cabinet", "Biometric Vitals Array"],
                },
                {
                    "id": "sub_priv1_canteen",
                    "name": "Skyline Lounge & Executive Espresso Bar",
                    "access_tier": "restricted",
                    "venue_profile": "agency_canteen",
                    "props": ["Italian Marble Espresso Bar", "Skyline Observation Booths", "Chef's Tasting Counter", "Chilled Mineral Water Tap"],
                },
                {
                    "id": "sub_priv1_research",
                    "name": "Applied Anomalous Sciences & Cleanroom Lab",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Cleanroom Manipulator Arm", "Resonance Mass Spectrometer", "Cryo-Core Containment Hood", "Lead Researcher's Terminal"],
                },
                {
                    "id": "sub_priv1_training",
                    "name": "Simulated Breach & Ballistics Calibration Deck",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Acoustic-Damped Gauss Lanes", "Modular Holographic Breach House", "Telemetry Recoil Rig", "OptiLink Diagnostics Rack"],
                },
                {
                    "id": "sub_priv1_quarters",
                    "name": "Retained Operative Penthouse Suites",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Low-Profile Platform Bed", "Full-Grain Leather Lounge", "Climate-Controlled Gear Closet", "Floor-to-Ceiling Skyline Glass"],
                },
                {
                    "id": "sub_priv1_vault",
                    "name": "Sub-Level Cryogenic Asset Vault",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Biometric Blast Airlock", "Cryo-Stasis Suppression Pods", "Serialized Specimen Safes", "Automated Overwatch Turret"],
                },
            ],
        },
        p2_zone: {
            "id": "loc_private_hq_2",
            "name": priv_2_hq,
            "is_anomalous": False,
            "venue_profile": "none",
            "topology": "floorplan",
            "corridor_hub": "sub_priv2_dispatch",
            "room_edges": [
                {"from": "sub_priv2_entrance", "to": "sub_priv2_dispatch", "edge_type": "archway", "travel_minutes": 1},
                {"from": "sub_priv2_dispatch", "to": "sub_priv2_canteen", "edge_type": "archway", "travel_minutes": 1},
                {"from": "sub_priv2_dispatch", "to": "sub_priv2_medbay", "edge_type": "door", "travel_minutes": 1},
                {"from": "sub_priv2_dispatch", "to": "sub_priv2_quarters", "edge_type": "hallway", "travel_minutes": 2},
                {"from": "sub_priv2_dispatch", "to": "sub_priv2_armory", "edge_type": "door", "travel_minutes": 2},
                {"from": "sub_priv2_dispatch", "to": "sub_priv2_research", "edge_type": "door", "travel_minutes": 2},
                {"from": "sub_priv2_armory", "to": "sub_priv2_outfitter", "edge_type": "door", "travel_minutes": 1},
                {"from": "sub_priv2_armory", "to": "sub_priv2_training", "edge_type": "soundproof", "sound_transmission": "blocked", "has_sightline": 0, "travel_minutes": 2},
                {"from": "sub_priv2_research", "to": "sub_priv2_vault", "edge_type": "soundproof", "sound_transmission": "blocked", "has_sightline": 0, "travel_minutes": 2},
            ],
            "sub_locations": [
                {
                    "id": "sub_priv2_entrance",
                    "name": "Brick-Front Vestibule & Security Reception",
                    "is_entrance": 1,
                    "venue_profile": "agency_lobby",
                    "props": ["Etched Brass Suite Plaque", "Encrypted Video Intercom", "Walnut Reception Desk", "Leather Client Waiting Chairs"],
                },
                {
                    "id": "sub_priv2_dispatch",
                    "name": "Partner Case Room & Dispatch Bullpen",
                    "venue_profile": "none",
                    "props": ["Magnetic Incident Pinboard", "Oak Partner Desks", "Encrypted Municipal Band Scanner", "Framed Containment Licenses"],
                },
                {
                    "id": "sub_priv2_armory",
                    "name": "Vaulted Armory & Gunsmithing Bench",
                    "access_tier": "restricted",
                    "venue_profile": "agency_armory",
                    "props": ["Reinforced Vault Partition", "Custom-Tuned Rifle Racks", "Precision Reloading & Lathe Bench", "Ultrasonic Parts Cleaner"],
                },
                {
                    "id": "sub_priv2_outfitter",
                    "name": "Tactical Rigging & Fitted Armor Room",
                    "access_tier": "restricted",
                    "venue_profile": "agency_outfitter",
                    "props": ["Fitted Ceramic Plate Racks", "Waxed-Canvas & Wool Coat Rail", "Industrial Harness Stitcher", "Beveled Fitting Mirror"],
                },
                {
                    "id": "sub_priv2_medbay",
                    "name": "Compact Field Infirmary & Triage Room",
                    "access_tier": "restricted",
                    "venue_profile": "agency_medbay",
                    "props": ["Stainless Examination Table", "Locked Trauma Supply Cabinet", "Portable Ultrasound & Defibrillator", "Sterile Suture Tray"],
                },
                {
                    "id": "sub_priv2_canteen",
                    "name": "Timber-Beam Lounge & Pour-Over Kitchenette",
                    "access_tier": "restricted",
                    "venue_profile": "agency_canteen",
                    "props": ["Gooseneck Pour-Over Coffee Bar", "Exposed-Brick Booth Table", "Stocked Cold-Brew & Meal Fridge", "Brass Banker's Reading Lamps"],
                },
                {
                    "id": "sub_priv2_research",
                    "name": "Anomalous Forensics & Ward Calibration Lab",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Copper-Grounded Calibration Bench", "Benchtop Hume & Spectrum Analyzer", "Silver-Halide Darkroom Enlarger", "Indexed Case Reference Library"],
                },
                {
                    "id": "sub_priv2_training",
                    "name": "Sound-Baffled Basement Firing Lane",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Acoustic Baffle Wall Panels", "Motorized Target Carrier", "Angled Steel Bullet Trap", "Electronic Ear-Pro Charging Rack"],
                },
                {
                    "id": "sub_priv2_quarters",
                    "name": "Quiet Standby Bunk & Cedar Locker Room",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Built-In Timber Standby Bunks", "Ventilated Cedar Gear Lockers", "Tiled Rain-Shower Alcove", "Warm Brass Wall Sconces"],
                },
                {
                    "id": "sub_priv2_vault",
                    "name": "Lead-Lined Sub-Cellar Evidence Vault",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Dial-Locked Titanium Strongbox", "Warded Cold-Iron Floor Chests", "Copper Grounding Busbar", "Hume-Shielded Specimen Lockers"],
                },
            ],
        },
        cult_zone: {
            "id": "loc_cult_sanctum_hq",
            "name": f"{cult_name} Hidden Sanctum",
            "is_anomalous": True,
            "venue_profile": "none",
            "topology": "floorplan",
            "corridor_hub": "sub_cult_cloister",
            "room_edges": [
                {"from": "sub_cult_entrance", "to": "sub_cult_cloister", "edge_type": "archway", "travel_minutes": 1},
                {"from": "sub_cult_cloister", "to": "sub_cult_altar", "edge_type": "archway", "travel_minutes": 1},
                {"from": "sub_cult_cloister", "to": "sub_cult_quarters", "edge_type": "hallway", "travel_minutes": 2},
                {"from": "sub_cult_cloister", "to": "sub_cult_vestments", "edge_type": "door", "travel_minutes": 2},
                {"from": "sub_cult_cloister", "to": "sub_cult_apotheca", "edge_type": "door", "travel_minutes": 2},
                {"from": "sub_cult_cloister", "to": "sub_cult_armory", "edge_type": "door", "travel_minutes": 2},
                {"from": "sub_cult_altar", "to": "sub_cult_cells", "edge_type": "door", "travel_minutes": 2},
                {"from": "sub_cult_altar", "to": "sub_cult_reliquary", "edge_type": "door", "travel_minutes": 2},
                {"from": "sub_cult_altar", "to": "sub_cult_sanctum", "edge_type": "soundproof", "sound_transmission": "blocked", "has_sightline": 0, "travel_minutes": 2},
            ],
            "sub_locations": [
                {
                    "id": "sub_cult_entrance",
                    "name": "Ward-Sealed Threshold Entrance",
                    "is_entrance": 1,
                    "venue_profile": "none",
                    "props": ["Blood-Warded Basalt Stele", "Occult Braziers", "Lookout Spy-Slit", "Carved Warning Stele"],
                },
                {
                    "id": "sub_cult_cloister",
                    "name": "Acolyte Cloister & Chant Hall",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Robed Pew Benches", "Incense Thurible Stands", "Whispering Fresco Wall", "Ritual Vestment Rack"],
                },
                {
                    "id": "sub_cult_altar",
                    "name": "Resonant Fracture Altar",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Obsidian Fracture Altar", "Shimmering Reality Tear", "Ceremonial Dagger Pedestal", "Candelabra Ring"],
                },
                {
                    "id": "sub_cult_cells",
                    "name": "Sacrificial Entity Holding Cells",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Rusted Rune-Barred Cages", "Warding Salt Lines", "Shackle Wall", "Warden's Key Hook"],
                },
                {
                    "id": "sub_cult_reliquary",
                    "name": "Forbidden Apocrypha Reliquary",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Chained Grimoire Lecterns", "Cursed Relic Display Cases", "Wax-Sealed Scroll Racks", "Cipher Translation Desk"],
                },
                *[dict(w, props=list(w["props"])) for w in OUTLAW_HQ_EXTRA_WINGS["loc_cult_sanctum_hq"]],
                {
                    "id": "sub_cult_sanctum",
                    "name": "Abyssal Conduit Inner Sanctum",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Hierophant's Dais", "Pulsing Rift Monolith", "Ritual Conduit Pylons", "Sealed Offering Chest"],
                },
            ],
        },
        synd_zone: {
            "id": "loc_clandestine_syndicate_hq",
            "name": f"{synd_name} Shadow Exchange HQ",
            "is_anomalous": True,
            "venue_profile": "none",
            "topology": "floorplan",
            "corridor_hub": "sub_synd_guardroom",
            "room_edges": [
                {"from": "sub_synd_entrance", "to": "sub_synd_guardroom", "edge_type": "door", "travel_minutes": 1},
                {"from": "sub_synd_guardroom", "to": "sub_synd_floor", "edge_type": "glass_partition", "sound_transmission": "muffled", "has_sightline": 1, "travel_minutes": 1},
                {"from": "sub_synd_guardroom", "to": "sub_synd_armory", "edge_type": "door", "travel_minutes": 2},
                {"from": "sub_synd_guardroom", "to": "sub_synd_quarters", "edge_type": "soundproof", "sound_transmission": "blocked", "has_sightline": 0, "travel_minutes": 2},
                {"from": "sub_synd_floor", "to": "sub_synd_canteen", "edge_type": "archway", "travel_minutes": 1},
                {"from": "sub_synd_floor", "to": "sub_synd_outfitter", "edge_type": "door", "travel_minutes": 2},
                {"from": "sub_synd_floor", "to": "sub_synd_pens", "edge_type": "door", "travel_minutes": 2},
                {"from": "sub_synd_pens", "to": "sub_synd_lab", "edge_type": "glass_partition", "sound_transmission": "muffled", "has_sightline": 1, "travel_minutes": 2},
                {"from": "sub_synd_lab", "to": "sub_synd_vault", "edge_type": "soundproof", "sound_transmission": "blocked", "has_sightline": 0, "travel_minutes": 2},
            ],
            "sub_locations": [
                {
                    "id": "sub_synd_entrance",
                    "name": "Biometric Vault Door Entrance",
                    "is_entrance": 1,
                    "venue_profile": "none",
                    "props": ["Retinal Scan Airlock", "Armored Blast Shutter", "Concealed Turret Mount", "Decoy Freight Elevator"],
                },
                {
                    "id": "sub_synd_guardroom",
                    "name": "Mercenary Security Guardroom",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["CCTV Monitor Wall", "Riot Gear Racks", "Security Armory Locker", "Duty Roster Desk"],
                },
                {
                    "id": "sub_synd_floor",
                    "name": "Black-Budget Brokerage Floor",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Encrypted Bidding Terminals", "Private VIP Negotiation Booths", "Escrow Vault Chute", "Ticker Display Ring"],
                },
                {
                    "id": "sub_synd_pens",
                    "name": "Contraband Entity Auction Pens",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Shock-Shielded Containment Pens", "Reinforced Viewing Glass", "Sedative Injector Console", "Cargo Winch"],
                },
                {
                    "id": "sub_synd_lab",
                    "name": "Weaponized Cognitohazard Lab",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Memetic Isolation Chamber", "Centrifuge & Vial Racks", "Hazmat Airlock", "Research Server Array"],
                },
                *[dict(w, props=list(w["props"])) for w in OUTLAW_HQ_EXTRA_WINGS["loc_clandestine_syndicate_hq"]],
                {
                    "id": "sub_synd_vault",
                    "name": "Directorate Black-Ledger Vault",
                    "access_tier": "restricted",
                    "venue_profile": "none",
                    "props": ["Time-Locked Titanium Safe", "Cold-Storage Crypto Drives", "Bearer-Bond Cabinets", "Executive Shredder Console"],
                },
            ],
        },
    }

    out_zones = []
    for z in zones:
        z_copy = copy.deepcopy(z)
        z_id = z_copy.get("id", "")
        if z_id in injected_by_zone:
            fac = injected_by_zone[z_id]
            existing_ids = {p.get("id") for p in (z_copy.get("primary_locations") or [])}
            if fac["id"] not in existing_ids:
                z_copy.setdefault("primary_locations", []).append(fac)
        out_zones.append(z_copy)
    return out_zones

def get_session_cyber_city_name(session_id: int = 0, scenario_key: str = "cyberpunk") -> str:
    """Generates a dynamic cyberpunk city name."""
    from content.namegen import generate_cyber_city_name
    h_val = _world_seed(session_id)
    return generate_cyber_city_name(scenario=scenario_key, hash_val=h_val)

def get_session_planet_name(session_id: int = 0, biome_type: str = "") -> str:
    """Generates a dynamic planet name."""
    from content.namegen import generate_planet_name
    h_val = _world_seed(session_id)
    return generate_planet_name(biome_type=biome_type, hash_val=h_val)

def get_session_station_name(session_id: int = 0) -> str:
    """Generates a dynamic space station name."""
    from content.namegen import generate_space_station_name
    h_val = _world_seed(session_id)
    return generate_space_station_name(hash_val=h_val)

def get_session_seaside_name(session_id: int = 0, scenario_key: str = "high_school_drama") -> str:
    """Generates a dynamic seaside / coastal bay name."""
    from content.namegen import generate_seaside_name
    h_val = _world_seed(session_id)
    return generate_seaside_name(scenario=scenario_key, hash_val=h_val)

def get_session_recreation_park_name(session_id: int = 0, scenario_key: str = "high_school_drama") -> str:
    """Generates a dynamic recreational park name."""
    from content.namegen import generate_recreation_park_name
    h_val = _world_seed(session_id)
    return generate_recreation_park_name(scenario=scenario_key, hash_val=h_val)

def get_session_commercial_district_name(session_id: int = 0, scenario_key: str = "high_school_drama") -> str:
    """Retrieves or dynamically generates the unique downtown / commercial district name for a session."""
    if session_id:
        existing = db.get_session_locations(session_id)
        for r in existing:
            z = r.get("zone_name") or ""
            if z and z not in ("Commercial District", "Downtown", "City Center"):
                if any(sk in z for sk in ("School", "Academy", "Campus", "Commons", "Athletics", "Arts", "Abandoned", "Recreational", "Residential", "Seaside", "Coastal")):
                    continue
                if any(k in z for k in ("Downtown", "Commercial", "Shopping", "Promenade", "Arcade", "Avenue", "Strip", "Market", "Square")):
                    return z

    from content.namegen import generate_commercial_district_name
    h_val = _world_seed(session_id)
    return generate_commercial_district_name(scenario=scenario_key, hash_val=h_val)

def get_session_residential_neighborhood_name(session_id: int = 0, scenario_key: str = "high_school_drama") -> str:
    """Retrieves or dynamically generates the unique residential neighborhood name for a session."""
    if session_id:
        existing = db.get_session_locations(session_id)
        for r in existing:
            z = r.get("zone_name") or ""
            if z and z != "Residential Neighborhood" and "Recreational" not in z and any(k in z for k in ("Residential", "Suburban", "Quarter", "Heights", "Miyamae", "Sakura Hill", "Midori-cho")):
                return z

    from content.namegen import generate_residential_neighborhood_name
    h_val = _world_seed(session_id)
    return generate_residential_neighborhood_name(scenario=scenario_key, hash_val=h_val)

def get_session_athletics_complex_name(session_id: int = 0, scenario_key: str = "high_school_drama") -> str:
    """Retrieves or dynamically generates the athletics complex building/wing name for a session."""
    if session_id:
        existing = db.get_session_locations(session_id)
        for r in existing:
            for val in (r.get("primary_name") or "", r.get("zone_name") or ""):
                if val and any(k in val.lower() for k in ("athletics", "grounds", "sports complex", "stadium")):
                    return val

    from content.namegen import generate_school_athletics_name
    h_val = _world_seed(session_id)
    return generate_school_athletics_name(scenario=scenario_key, hash_val=h_val)

def get_session_student_commons_name(session_id: int = 0, scenario_key: str = "high_school_drama") -> str:
    """Retrieves or dynamically generates the student commons & central plaza building/wing name for a session."""
    if session_id:
        existing = db.get_session_locations(session_id)
        for r in existing:
            if str(r.get("location_id") or "").startswith(("loc_uni_", "sub_uni_")):
                continue
            for val in (r.get("primary_name") or "", r.get("zone_name") or ""):
                if val and "university" not in val.lower() and "metropolitan" not in val.lower() and any(k in val.lower() for k in ("student commons", "central plaza", "courtyard & dining", "promenade & commons")):
                    return val

    from content.namegen import generate_school_commons_name
    h_val = _world_seed(session_id)
    return generate_school_commons_name(scenario=scenario_key, hash_val=h_val)

def get_session_cultural_arts_name(session_id: int = 0, scenario_key: str = "high_school_drama") -> str:
    """Retrieves or dynamically generates the cultural arts & student union building/wing name for a session."""
    if session_id:
        existing = db.get_session_locations(session_id)
        for r in existing:
            for val in (r.get("primary_name") or "", r.get("zone_name") or ""):
                if val and any(k in val.lower() for k in ("cultural arts", "student union", "creative arts", "activities center", "arts & union")):
                    return val

    from content.namegen import generate_school_arts_wing_name
    h_val = _world_seed(session_id)
    return generate_school_arts_wing_name(scenario=scenario_key, hash_val=h_val)

def get_session_abandoned_campus_name(session_id: int = 0, scenario_key: str = "high_school_drama") -> str:
    """Retrieves or dynamically generates the abandoned old campus building/wing name for a session."""
    if session_id:
        existing = db.get_session_locations(session_id)
        for r in existing:
            for val in (r.get("primary_name") or "", r.get("zone_name") or ""):
                if val and any(k in val.lower() for k in ("abandoned old campus", "decaying clock tower", "old showa campus", "derelict old campus")):
                    return val

    from content.namegen import generate_school_abandoned_wing_name
    h_val = _world_seed(session_id)
    return generate_school_abandoned_wing_name(scenario=scenario_key, hash_val=h_val)

def get_session_airship_name(session_id: int = 0, scenario_key: str = "steampunk") -> str:
    """Generates a dynamic steampunk airship name."""
    from content.namegen import generate_airship_name
    h_val = _world_seed(session_id)
    return generate_airship_name(scenario=scenario_key, hash_val=h_val)

def get_session_player_house_name(session_id: int = 0, char_name: str = "", scenario_key: str = "high_school_drama") -> str:
    """Retrieves or dynamically generates the player residence name based on character's name."""
    clean_name = str(char_name or "").strip()
    if not clean_name and session_id:
        try:
            members = db.get_session_members(session_id)
            if members:
                char = db.get_character(members[0], include_overrides=False)
                if char and char.get("name"):
                    clean_name = char["name"].strip()
            if not clean_name:
                sess = db.get_session_meta(session_id)
                if sess and sess.get("host_user_id"):
                    char = db.get_character(sess["host_user_id"], include_overrides=False)
                    if char and char.get("name"):
                        clean_name = char["name"].strip()
        except Exception:
            pass

    if session_id:
        existing = db.get_session_locations(session_id)
        for r in existing:
            p = r.get("primary_name") or ""
            if p and p not in ("Player's House", "Player House", "loc_player_house") and (
                "Residence" in p or "House" in p or "Apartment" in p or "Cottage" in p or "Living Quarters" in p
            ) and "Friend" not in p and "Aoi" not in p:
                if clean_name and (clean_name.split()[0].lower() in p.lower() or clean_name.split()[-1].lower() in p.lower()):
                    return p

    from content.namegen import generate_player_residence_name
    h_val = _world_seed(session_id)
    return generate_player_residence_name(char_name=clean_name, scenario=scenario_key, hash_val=h_val)

def get_session_zone_by_tag(session_id: int = 0, tag: str = "residential", scenario_key: str = "high_school_drama") -> str:
    """
    Returns the canonical zone name matching a semantic tag (e.g. 'residential', 'commercial', 'campus').
    """
    tag_clean = str(tag or "").lower().strip()
    if tag_clean == "residential":
        return get_session_residential_neighborhood_name(session_id, scenario_key)
    elif tag_clean == "commercial":
        return get_session_commercial_district_name(session_id, scenario_key)
    elif tag_clean in ("campus", "school"):
        from content import scenario_data
        return get_session_school_name(session_id, scenario_key) if (is_school_scenario(scenario_key) or scenario_data.has_school_campus_mechanics(scenario_key)) else ""
    return ""

def resolve_npc_residence(session_id: int, npc_name: str, scenario_key: str = "high_school_drama") -> tuple[str, str]:
    """
    Resolves the canonical household residence for an NPC.
    - Surnamed NPCs generate '[Surname] Residence' (e.g. 'Anderson Residence').
    - Family members (siblings/shared surname) automatically reuse the same existing household.
    - Strictly anchored to the session's Residential Neighborhood zone.
    Returns (zone_name, primary_residence_name).
    """
    clean_name = str(npc_name or "").strip()
    if session_id and clean_name:
        try:
            from .realty_catalog import is_anomalous_realty_scenario
            if is_anomalous_realty_scenario(scenario_key):
                from mechanics.characters.rosters.agent_roster import find_special_agent_by_name
                from .residences import ensure_npc_residence_materialized
                ag = find_special_agent_by_name(int(session_id), clean_name, scen_key=scenario_key)
                if ag:
                    _, disp = ensure_npc_residence_materialized(int(session_id), ag, scen_key=scenario_key)
                    if "➔" in disp:
                        parts_d = [p.strip() for p in disp.split("➔") if p.strip()]
                        if len(parts_d) >= 2:
                            return (parts_d[0], parts_d[1])
        except Exception:
            pass
    res_zone = get_session_residential_neighborhood_name(session_id, scenario_key)

    if not clean_name:
        return (res_zone, "Friend's House")

    parts = clean_name.split()
    first_name = parts[0] if parts else clean_name
    surname = parts[-1] if len(parts) >= 2 else ""

    # If only first name was provided, attempt to resolve full name and surname from contacts / directory
    if len(parts) == 1 and session_id:
        try:
            contacts = db.get_contacts(session_id)
            for c in contacts:
                c_name = c.get("name", "")
                if c_name.lower().startswith(clean_name.lower()) and len(c_name.split()) >= 2:
                    clean_name = c_name
                    parts = clean_name.split()
                    first_name = parts[0]
                    surname = parts[-1]
                    break
        except Exception:
            pass

    # Check if NPC has known siblings or family relations from contacts / school directory
    sibling_names = []
    if session_id:
        try:
            contacts = db.get_contacts(session_id)
            for c in contacts:
                c_name = c.get("name", "")
                b_info = c.get("basic_info") or {}
                if isinstance(b_info, str):
                    try:
                        b_info = json.loads(b_info)
                    except Exception:
                        b_info = {}
                # If this is the target NPC, check their sibling_name
                c_low_parts = c_name.lower().split()
                if c_name.lower() == clean_name.lower() or (c_low_parts and first_name.lower() == c_low_parts[0] and len(first_name) >= 3):
                    sib = b_info.get("sibling_name")
                    if sib:
                        sibling_names.append(sib)
                # If another contact shares the same surname (and surname >= 3 chars)
                elif surname and len(surname) >= 3 and c_name.lower().endswith(surname.lower()):
                    sibling_names.append(c_name)
        except Exception:
            pass

    # Search existing session_locations for an already registered family household
    if session_id:
        existing = db.get_session_locations(session_id)
        # 1. Match by exact surname residence (e.g. "Anderson Residence")
        if surname and len(surname) >= 3:
            surname_match = next((
                r.get("primary_name") for r in existing
                if surname.lower() in (r.get("primary_name") or "").lower() and any(k in (r.get("primary_name") or "").lower() for k in ("residence", "house", "apartment", "manor", "cottage"))
            ), None)
            if surname_match:
                return (res_zone, surname_match)

        # 2. Match by sibling's name (e.g. if "Sofia's House" or "Maya's House" exists)
        for sib in sibling_names:
            sib_parts = sib.split()
            sib_first = sib_parts[0] if sib_parts else sib
            sib_match = next((
                r.get("primary_name") for r in existing
                if sib_first.lower() in (r.get("primary_name") or "").lower() and any(k in (r.get("primary_name") or "").lower() for k in ("residence", "house", "apartment", "manor", "cottage"))
            ), None)
            if sib_match:
                return (res_zone, sib_match)

        # 3. Match by target NPC's first name
        first_match = next((
            r.get("primary_name") for r in existing
            if first_name.lower() in (r.get("primary_name") or "").lower() and any(k in (r.get("primary_name") or "").lower() for k in ("residence", "house", "apartment", "manor", "cottage"))
        ), None)
        if first_match:
            return (res_zone, first_match)

    # If not already registered, generate standard name (preferring surname e.g. "Anderson Residence")
    canonical_residence = get_npc_residence_name(clean_name, scenario_key=scenario_key)

    # Save the new household (with full 4-room interior layout) to session_locations & world_nodes
    if session_id and res_zone:
        bedroom_label = f"{first_name}'s Bedroom" if first_name else "Bedroom"
        residence_rooms = ["Front Porch", "Living Room", "Kitchen", bedroom_label]
        try:
            existing_nodes = db.get_session_world_nodes(session_id)
            if existing_nodes:
                z_node_id = next(
                    (
                        n["node_id"]
                        for n in existing_nodes
                        if n["node_type"] == "ZONE"
                        and (n["name"].lower() == res_zone.lower() or n["node_id"] in ("zone_residential", "zone_suburbs", "zone_sol_residential"))
                    ),
                    None,
                )
                fac_exists = any(
                    n["node_type"] == "FACILITY" and n["name"].lower() == canonical_residence.lower()
                    for n in existing_nodes
                )
                if z_node_id and not fac_exists:
                    house_node_id = f"loc_{_slugify(clean_name)}_house"
                    db.save_world_node(
                        session_id=session_id,
                        node_id=house_node_id,
                        parent_id=z_node_id,
                        name=canonical_residence,
                        node_type="FACILITY",
                        category="residential",
                        privacy_level="private",
                        is_enclosed=1,
                        is_transit_hub=0,
                        access_tier="private",
                        is_dynamic=1,
                    )
                    sibling_facs = [
                        n["node_id"]
                        for n in existing_nodes
                        if n["node_type"] == "FACILITY" and n.get("parent_id") == z_node_id and n["node_id"] != house_node_id
                    ]
                    for sf_id in sibling_facs[:3]:
                        db.save_world_edge(session_id, house_node_id, sf_id, travel_minutes=5, edge_type="pathway", is_bidirectional=1)
        except Exception:
            pass

        for idx, sub_room in enumerate(residence_rooms):
            loc_id = f"sub_{_slugify(canonical_residence)}_{_slugify(sub_room)}"
            db.save_session_location(
                session_id=session_id,
                location_id=loc_id,
                zone_name=res_zone,
                primary_name=canonical_residence,
                sub_name=sub_room,
                is_dynamic=1,
            )

    return (res_zone, canonical_residence)

def get_npc_residence_name(npc_name: str, scenario_key: str = "high_school_drama") -> str:
    """Retrieves a formatted dynamic residence name for an NPC."""
    from content.namegen import generate_npc_residence_name
    return generate_npc_residence_name(npc_name=npc_name, scenario=scenario_key)

def get_session_player_desk_name(session_id: int = 0, char_name: str = "") -> str:
    """Retrieves or dynamically generates the player desk name based on character's name."""
    clean_name = str(char_name or "").strip()
    if not clean_name and session_id:
        try:
            members = db.get_session_members(session_id)
            if members:
                char = db.get_character(members[0], include_overrides=False)
                if char and char.get("name"):
                    clean_name = char["name"].strip()
            if not clean_name:
                sess = db.get_session_meta(session_id)
                if sess and sess.get("host_user_id"):
                    char = db.get_character(sess["host_user_id"], include_overrides=False)
                    if char and char.get("name"):
                        clean_name = char["name"].strip()
        except Exception:
            pass

    if clean_name:
        if clean_name.lower().endswith(" desk"):
            return clean_name
        if clean_name.endswith("'s") or clean_name.endswith("’s"):
            return f"{clean_name} Desk"
        return f"{clean_name}'s Desk"
    return "Player's Desk"

_SCHOOL_CAMPUS_HQ_KEYWORDS = (
    "student council", "stuco", "school council", "council office", "student union",
    "clubroom", "school auditorium", "campus auditorium", "drama theater", "auditorium stage",
    "homeroom", "classroom", "school library", "library annex", "science & robotics lab",
    "martial arts dojo", "music wing", "culinary kitchen", "rooftop astronomy", "school rooftop",
    "behind gym", "main gymnasium", "varsity athletic", "athletic directorate", "athletics pavilion",
    "old storage room 3-b", "esports", "gaming club", "boiler-room den", "boiler room",
    "velvet basement salon", "abandoned old campus",
    "drama club", "occult & mystery club", "disciplinary committee", "prefect",
)

_MAJOR_SCHOOL_CLUB_FACILITY_MAP = [
    {
        'id': 'loc_student_council_facility',
        'name': 'Student Council Office',
        'is_faction_hq': True,
        'club_tier': 'major',
        'faction_name': 'Student Council',
        'theme': 'Executive Student Governance Suite & Council Chambers',
        'features': 'Glass notice cases, polished oak council desks, petition boxes, requisition window',
        'sensory': 'Quiet scratch of fountain pens, muffled printer hum, faint scent of cedar polish',
        'topology': 'floorplan',
        'corridor_hub': 'loc_stuco_foyer',
        'sub_locations': [
            {
                'id': 'loc_stuco_foyer',
                'name': 'Council Office Reception Foyer',
                'is_entrance': 1,
                'props': ['Polished Bulletin Glass Case', 'Receptionist Counter Desk', 'Framed Charter of Student Governance', 'Velvet Rope Waiting Bench'],
                'sensory': 'Quiet executive carpet, crisp stationery paper, and faint cedar wax.',
            },
            {
                'id': 'loc_student_council',
                'name': 'Executive Council Chamber',
                'is_faction_hq': True,
                'club_tier': 'major',
                'faction_name': 'Student Council',
                'props': ['Presidential Oak Desk', 'Council Conference Table', 'Campus Budget Ledger Cabinet', 'Crest-Carved Dais'],
                'sensory': 'Polished oak desk shine, quiet fountain-pen scratches, and crisp cedar stationery.',
            },
            {
                'id': 'loc_stuco_notice_board',
                'name': 'Campus Directive & Petition Board',
                'has_bounty_board': True,
                'club_tier': 'major',
                'faction_name': 'Student Council',
                'props': ['Cork Directive Board', 'Club Charter Petition Box', 'Disciplinary Docket Clipboard', 'Brass Stamp Carousel'],
                'sensory': 'Fresh mimeograph toner, crisp corkboard notes, and soft brass bell chime.',
            },
            {
                'id': 'loc_stuco_quartermaster',
                'name': 'Council Requisition & Supply Counter',
                'has_merchant_shop': True,
                'club_tier': 'major',
                'faction_name': 'Student Council',
                'props': ['Locked Supply Cage', 'Stationery & Permit Ledger', 'Campus Event Permit Terminal', 'Requisition Stamp Press'],
                'sensory': 'Neat cardboard boxes, fresh fountain ink, and steady pneumatic stamp clunk.',
            },
            {
                'id': 'loc_stuco_archive_vault',
                'name': 'Soundproof Presidential Archive Vault',
                'is_discreet': True,
                'privacy_level': 'private',
                'is_enclosed': 1,
                'props': ['Steel Combination Filing Vault', 'Confidential Student Dossiers', 'Leather Corner Settee', 'Heavy Acoustic Oak Partition'],
                'sensory': 'Thick acoustic oak silence smelling faintly of bound leather ledgers.',
            },
        ],
        'room_edges': [
            {'from': 'loc_stuco_foyer', 'to': 'loc_student_council', 'edge_type': 'door', 'travel_minutes': 1},
            {'from': 'loc_stuco_foyer', 'to': 'loc_stuco_notice_board', 'edge_type': 'archway', 'travel_minutes': 1},
            {'from': 'loc_stuco_foyer', 'to': 'loc_stuco_quartermaster', 'edge_type': 'archway', 'travel_minutes': 1},
            {'from': 'loc_student_council', 'to': 'loc_stuco_archive_vault', 'edge_type': 'soundproof', 'sound_transmission': 'blocked', 'has_sightline': 0, 'travel_minutes': 1},
        ],
    },
    {
        'id': 'loc_drama_club_facility',
        'name': 'Campus Auditorium & Drama Theater',
        'is_faction_hq': True,
        'club_tier': 'major',
        'faction_name': 'Drama Club',
        'theme': 'Grand Collegiate Proscenium Theater & Backstage Wing',
        'features': 'Crimson stage curtains, footlight troughs, backstage callboards, costume racks',
        'sensory': 'Warm dust in spotlight beams, faint greasepaint and cedarwood scent, hushed stage echoes',
        'topology': 'floorplan',
        'corridor_hub': 'loc_auditorium_stage',
        'sub_locations': [
            {
                'id': 'loc_drama_foyer',
                'name': 'Theater Box-Office & Velvet Foyer',
                'is_entrance': 1,
                'props': ['Brass Box-Office Window', 'Framed Premiere Playbills', 'Crimson Velvet Rope Barrier', 'Ornate Lobby Chandelier'],
                'sensory': 'Warm brass sconce glow, sweet popcorn hint, and hushed crimson velvet carpet.',
            },
            {
                'id': 'loc_auditorium_stage',
                'name': 'Main Auditorium Stage & Orchestra Pit',
                'is_faction_hq': True,
                'club_tier': 'major',
                'faction_name': 'Drama Club',
                'props': ['Stage Footlight Troughs', 'Heavy Velvet Proscenium Curtains', "Director's Blocking Chair", 'Tiered Velvet Seating'],
                'sensory': 'Hot spotlight beam dust hanging over wide resonant empty pine boards.',
                'sub_locations': [
                    {
                        'id': 'loc_drama_dressing_room',
                        'name': 'Starlet Private Dressing Suite',
                        'space_role': 'room',
                        'is_discreet': True,
                        'privacy_level': 'private',
                        'is_enclosed': 1,
                        'props': ['Bulb-Lit Vanity Mirror', 'Velvet Chaise Lounge', 'Full-Length Tri-Fold Screen', 'Lockable Brass Dressing Latch'],
                        'sensory': 'Hot vanity bulb glow, soft talcum rice-powder, and velvet chaise quiet.',
                    },
                    {
                        'id': 'loc_backstage_loft',
                        'name': 'Auditorium Backstage Prop Loft',
                        'space_role': 'room',
                        'is_discreet': True,
                        'privacy_level': 'semi_private',
                        'is_enclosed': 1,
                        'props': ['Catwalk Ladder Access', 'Velvet Stage Curtain Folds', 'Antique Sofa Prop', 'Spotlight Rigging Railing'],
                        'sensory': 'Dry theatrical hemp ropes, dusty crimson velvet drapes, and faint warm stage bulbs.',
                    },
                ],
            },
            {
                'id': 'loc_drama_callboard',
                'name': 'Backstage Casting & Production Callboard',
                'has_bounty_board': True,
                'club_tier': 'major',
                'faction_name': 'Drama Club',
                'props': ['Cork Callboard with Audition Slips', 'Rehearsal Call-Sheet Clipboard', 'Stage Crew Task Schedule', 'Script Revision Shelf'],
                'sensory': 'Crisp greasepaint tubes, rustling audition slips, and distant backstage clangs.',
            },
            {
                'id': 'loc_drama_wardrobe',
                'name': 'Costume Wardrobe & Prop Quartermaster',
                'has_merchant_shop': True,
                'club_tier': 'major',
                'faction_name': 'Drama Club',
                'props': ['Rolling Period Costume Racks', 'Theatrical Makeup & Wig Counter', 'Stage-Prop Workbench', 'Tailoring Mannequins'],
                'sensory': 'Moth-balled velvet brocade, warm steam iron mist, and cedar hanger clinks.',
            },
        ],
        'room_edges': [
            {'from': 'loc_drama_foyer', 'to': 'loc_auditorium_stage', 'edge_type': 'archway', 'travel_minutes': 1},
            {'from': 'loc_auditorium_stage', 'to': 'loc_drama_callboard', 'edge_type': 'archway', 'travel_minutes': 1},
            {'from': 'loc_auditorium_stage', 'to': 'loc_drama_wardrobe', 'edge_type': 'door', 'travel_minutes': 1},
            {'from': 'loc_auditorium_stage', 'to': 'loc_drama_dressing_room', 'edge_type': 'door', 'travel_minutes': 1},
            {'from': 'loc_auditorium_stage', 'to': 'loc_backstage_loft', 'edge_type': 'stairs', 'travel_minutes': 1},
        ],
    },
    {
        'id': 'loc_nsfw_club_facility',
        'name': 'Velvet Basement Salon',
        'is_faction_hq': True,
        'club_tier': 'major',
        'nsfw_only': True,
        'is_hidden': True,
        'discovered': False,
        'access_tier': 'restricted',
        'theme': 'Hidden Underground Velvet Salon & After-Hours Boudoir',
        'features': 'Soundproof iron cellar doors, brass sconces, chandelier lounge, curtained alcoves',
        'sensory': 'Velvet-muffled music, amber perfume and spiced tea, warm candlelit haze',
        'topology': 'floorplan',
        'corridor_hub': 'loc_nsfw_faction_hq',
        'sub_locations': [
            {
                'id': 'loc_nsfw_boiler_stair',
                'name': 'Locked Cellar Door & Velvet Stairwell',
                'is_entrance': 1,
                'nsfw_only': True,
                'access_tier': 'restricted',
                'props': ['Concealed Riveted Iron Partition', 'Crimson Velvet Runner Carpet', 'Brass Keyhole Escutcheon', 'Dim Amber Wall Sconce'],
                'sensory': 'Cool iron cellar dampness descending swiftly into amber candlelight stillness.',
            },
            {
                'id': 'loc_nsfw_faction_hq',
                'name': 'Main Velvet Salon & Chandelier Lounge',
                'is_faction_hq': True,
                'club_tier': 'major',
                'nsfw_only': True,
                'access_tier': 'restricted',
                'is_private_intimate': True,
                'privacy_level': 'private',
                'props': ['Concealed Rotating Bookcase', 'Plush Crimson Velvet Loungers', 'Candelabra Refreshment Bar', 'Low Smoked-Glass Table'],
                'sensory': 'Spiced bergamot incense, velvet-damped cello notes, and warm candle glow.',
                'sub_locations': [
                    {
                        'id': 'loc_nsfw_alcoves',
                        'name': 'Soundproof Curtain Boudoir Alcoves',
                        'space_role': 'alcove',
                        'is_discreet': True,
                        'is_private_intimate': True,
                        'privacy_level': 'private',
                        'is_enclosed': 0,
                        'sound_transmission': 'muffled',
                        'has_sightline': 0,
                        'nsfw_only': True,
                        'access_tier': 'restricted',
                        'props': ['Floor-to-Ceiling Velvet Drapes', 'Tufted Satin Daybeds', 'Warm Indirect Candlelight', 'Acoustic-Padded Alcove Walls'],
                        'sensory': 'Hushed satin stillness cushioned inside thick candlelit soundproof drapery.',
                    },
                ],
            },
            {
                'id': 'loc_nsfw_request_board',
                'name': 'Whispered Favors & Secret Ledger',
                'has_bounty_board': True,
                'nsfw_only': True,
                'is_discreet': True,
                'access_tier': 'restricted',
                'props': ['Wax-Sealed Velvet Request Board', 'Leatherbound Pledge Ledger', 'Scented Invitation Parchments', 'Privacy Bell Chime'],
                'sensory': 'Sealed beeswax parchment beside hushed burgundy drapery and brass bell chime.',
            },
            {
                'id': 'loc_nsfw_boutique',
                'name': 'Silk & Curio Apothecary Counter',
                'has_merchant_shop': True,
                'nsfw_only': True,
                'access_tier': 'restricted',
                'props': ['Display Cabinet of Silk Goods', 'Amber Apothecary Phials', 'Perfume & Massage Oil Tray', 'Discrete Counter Screen'],
                'sensory': 'Warm sandalwood oil, delicate shimmering silk, and low amber glass gleam.',
            },
        ],
        'room_edges': [
            {'from': 'loc_nsfw_boiler_stair', 'to': 'loc_nsfw_faction_hq', 'edge_type': 'door', 'travel_minutes': 1},
            {'from': 'loc_nsfw_faction_hq', 'to': 'loc_nsfw_request_board', 'edge_type': 'archway', 'travel_minutes': 1},
            {'from': 'loc_nsfw_faction_hq', 'to': 'loc_nsfw_boutique', 'edge_type': 'archway', 'travel_minutes': 1},
            {'from': 'loc_nsfw_faction_hq', 'to': 'loc_nsfw_alcoves', 'edge_type': 'alcove_threshold', 'sound_transmission': 'muffled', 'has_sightline': 0, 'travel_minutes': 1},
        ],
    },
]

_SCHOOL_ATHLETICS_REQUIRED_ROOMS = [
    {
        'id': 'loc_athletics_foyer',
        'name': 'Trophy Hall & Gymnasium Foyer',
        'is_entrance': 1,
        'props': ['Illuminated Silver Trophy Case', 'Varsity Championship Banners', 'Equipment Check-Out Counter', 'Rubber-Matted Athletics Foyer'],
        'sensory': 'Fresh varnish gleam over silver trophy cases and crisp gym hallway breeze.',
    },
    {
        'id': 'loc_gymnasium',
        'name': 'Main Gymnasium & Varsity Court',
        'is_faction_hq': True,
        'club_tier': 'major',
        'faction_name': 'Varsity Athletic Directorate',
        'props': ['Polished Hardwood Basketball Court', 'Scoreboard Control Table', 'Equipment & Gym Storeroom', 'Upper Concourse Bleachers'],
        'sensory': 'Vast echoing hardwood floor, chalk rosin dust, and warm high-rafter light.',
    },
    {
        'id': 'loc_athletics_board',
        'name': 'Tournament Roster & Challenge Board',
        'has_bounty_board': True,
        'club_tier': 'major',
        'faction_name': 'Varsity Athletic Directorate',
        'props': ['Inter-School Match Bracket Board', 'Varsity Time-Trial Leaderboard', "Coach's Conditioning Noticeboard", 'Sign-Up Clipboard Bench'],
        'sensory': 'Dry corkboard paper rustle mixed with clean cotton sweatbands and floor wax.',
    },
    {
        'id': 'loc_athletics_equipment',
        'name': 'Varsity Gear & Training Quartermaster',
        'has_merchant_shop': True,
        'club_tier': 'major',
        'faction_name': 'Varsity Athletic Directorate',
        'props': ['Varsity Apparel & Gear Rack', 'Sports Electrolyte Chiller', 'Protective Tape & Brace Shelf', 'Quartermaster Issue Window'],
        'sensory': 'Heavy leather pads, cool electrolyte chillers, and rubber medicine-ball musk.',
    },
    {
        'id': 'loc_athletics_hydro_room',
        'name': 'Locked Physio & Hydrotherapy Suite',
        'is_discreet': True,
        'privacy_level': 'private',
        'is_enclosed': 1,
        'props': ['Stainless Hydrotherapy Tub', 'Padded Sports Massage Table', 'Frosted Medical Glass Partition', 'Towel & Ice-Pack Warmer'],
        'sensory': 'Cool stainless water mist, menthol liniment balm, and quiet tiled walls.',
    },
]

_SCHOOL_MINOR_ROOM_SPECS = {
    "behind_gym": {
        'id': 'loc_behind_gym_sheds',
        'name': 'Behind Gym Storage Sheds',
        'space_role': 'alcove',
        'is_enclosed': 0,
        'sound_transmission': 'open',
        'has_sightline': 0,
        'is_discreet': True,
        'privacy_level': 'semi_private',
        'is_faction_hq': True,
        'is_minor_club_hq': True,
        'has_bounty_board': True,
        'has_merchant_shop': True,
        'club_tier': 'minor',
        'props': ['Exterior Concrete Buttress', 'Brawler Hangout Benches', 'Behind Equipment Shed', 'Graffiti Brick Wall'],
        'sensory': 'Sun-warmed quiet brick wall, crushed dry weeds, and sheltered back-yard breeze.',
    },
    "occult": {
        'id': 'loc_old_storage_3b',
        'name': 'Old Storage Room 3-B',
        'is_discreet': True,
        'privacy_level': 'semi_private',
        'is_faction_hq': True,
        'is_minor_club_hq': True,
        'has_bounty_board': True,
        'has_merchant_shop': True,
        'club_tier': 'minor',
        'faction_name': 'Occult & Mystery Club',
        'props': ['Chalk-Traced Ritual Worktable', 'Cork Board of Urban Legends', 'Locked Curio & Talisman Trunk', 'Cardboard Stacks of Old Yearbooks'],
        'sensory': 'Dry cardboard archives, faint beeswax candle trace, and quiet shaded shelving.',
    },
    "gaming": {
        'id': 'loc_gaming_clubroom',
        'name': 'Esports & Gaming Clubroom',
        'privacy_level': 'public',
        'is_faction_hq': True,
        'is_minor_club_hq': True,
        'has_bounty_board': True,
        'has_merchant_shop': True,
        'club_tier': 'minor',
        'faction_name': 'Esports & Gaming Club',
        'props': ['Glow-Lit LAN Rig Desks', 'Retro Arcade & Console Corner', 'Tournament Bracket Whiteboard', 'Snack Fridge & Hardware Counter'],
        'sensory': 'Warm RGB fan hum, energy-drink citrus, and brisk mechanical keyboard clacks.',
    },
    "boiler": {
        'id': 'loc_delinquent_boiler_den',
        'name': 'Abandoned Wing Boiler-Room Den',
        'is_entrance': 1,
        'is_discreet': True,
        'privacy_level': 'semi_private',
        'is_faction_hq': True,
        'is_minor_club_hq': True,
        'has_bounty_board': True,
        'has_merchant_shop': True,
        'club_tier': 'minor',
        'props': ['Idle Cast-Iron Boiler Tank', 'Crate & Carpet Hangout Sofas', 'Chalk-Marked Turf & Favor Board', 'Hidden Contraband Locker'],
        'sensory': 'Warm cast-iron pipe radiance blended with worn wool rugs and cheap clove smoke.',
    },
}


def _collect_sub_ids_recursive(subs: list[dict]) -> set[str]:
    ids: set[str] = set()
    for sub in subs or []:
        if not isinstance(sub, dict):
            continue
        sid = str(sub.get("id") or "").strip()
        if sid:
            ids.add(sid)
        nested = sub.get("sub_locations")
        if isinstance(nested, list) and nested:
            ids.update(_collect_sub_ids_recursive(nested))
    return ids


def _find_sub_node_recursive(subs: list[dict], target_id: str) -> Optional[dict]:
    for sub in subs or []:
        if not isinstance(sub, dict):
            continue
        if str(sub.get("id") or "").strip() == target_id:
            return sub
        nested = sub.get("sub_locations")
        if isinstance(nested, list) and nested:
            found = _find_sub_node_recursive(nested, target_id)
            if found is not None:
                return found
    return None


def _prune_sub_ids_recursive(subs: list[dict], drop_ids: set[str], dropped: set[str]) -> list[dict]:
    kept: list[dict] = []
    for sub in subs or []:
        if not isinstance(sub, dict):
            continue
        sid = str(sub.get("id") or "").strip()
        if sid and sid in drop_ids:
            dropped.add(sid)
            nested = sub.get("sub_locations")
            if isinstance(nested, list) and nested:
                dropped.update(_collect_sub_ids_recursive(nested))
            continue
        nested = sub.get("sub_locations")
        if isinstance(nested, list):
            sub["sub_locations"] = _prune_sub_ids_recursive(nested, drop_ids, dropped)
        kept.append(sub)
    return kept


def _prune_dropped_room_edges(facility: dict, dropped_ids: set[str]) -> None:
    if not dropped_ids:
        return
    edges = facility.get("room_edges")
    if not isinstance(edges, list):
        return
    facility["room_edges"] = [
        edge
        for edge in edges
        if not isinstance(edge, dict)
        or (
            str(edge.get("from") or "").strip() not in dropped_ids
            and str(edge.get("to") or "").strip() not in dropped_ids
        )
    ]


def _has_nested_sub_locations(subs: list[dict]) -> bool:
    for sub in subs or []:
        if isinstance(sub, dict) and sub.get("sub_locations"):
            return True
    return False


def is_major_school_club(faction_name: str, hq_name: str = "") -> bool:
    """Returns True only for the 4 designated Major School Clubs (dedicated Tier 2 facilities)."""
    combined = f"{faction_name or ''} {hq_name or ''}".lower().strip()
    if not combined:
        return False
    if any(k in combined for k in ("esport", "e-sport", "gaming club", "video game")):
        return False
    return any(
        kw in combined
        for kw in (
            "student council",
            "executive council chamber",
            "loc_student_council",
            "stuco",
            "drama club",
            "drama theater",
            "campus auditorium",
            "auditorium stage",
            "loc_drama_club",
            "loc_auditorium",
            "varsity athletic",
            "athletic directorate",
            "sports club",
            "main gymnasium",
            "loc_sports_club",
            "velvet basement",
            "nsfw_club",
            "loc_nsfw_club",
            "loc_nsfw_faction_hq",
            "hedonist",
        )
    )


def ensure_school_club_topology_in_zones(
    zones: list[dict],
    session_id: int = 0,
    scenario_key: str = "",
    allow_nsfw: bool | None = None,
) -> list[dict]:
    """
    Normalizes school-campus zones in memory so Major School Clubs always own
    dedicated Tier 2 facilities (preserving recursive wing/room/alcove trees and
    metadata such as space_role/allow_parent_service/is_enclosed) and Minor School
    Clubs inhabit single all-in-one Tier 3 rooms inside parent wings.
    No-op for non-school scenarios (including Anomalous Incursions).
    """
    if not zones:
        return []
    scen = str(scenario_key or "")
    try:
        from content import scenario_data
        is_school = is_school_scenario(scen) or scenario_data.is_anomalous_high_school_scenario(scen)
        is_anom_hs = scenario_data.is_anomalous_high_school_scenario(scen)
        if allow_nsfw is None:
            allow_nsfw = bool(scenario_data.is_nsfw_scenario(scen))
    except Exception:
        low_s = scen.lower()
        is_anom_hs = "anomalous_high_school" in low_s
        is_school = is_school_scenario(scen) or is_anom_hs
        if allow_nsfw is None:
            allow_nsfw = "nsfw" in low_s
    if not is_school:
        return [dict(z) for z in zones]

    import copy as _copy
    canonical_majors = {mf["id"]: mf for mf in _MAJOR_SCHOOL_CLUB_FACILITY_MAP}
    major_order = [mf["id"] for mf in _MAJOR_SCHOOL_CLUB_FACILITY_MAP]
    major_ids = set(major_order)

    out_zones: list[dict] = []
    for z in zones:
        z_copy = _copy.deepcopy(z)
        z_id = z_copy.get("id", "")
        if z_id not in ("zone_school_main", "zone_school_campus"):
            out_zones.append(z_copy)
            continue

        is_anom_zone = is_anom_hs or z_id == "zone_school_campus"
        athletics_id = "loc_school_athletics" if is_anom_zone else "bld_school_athletics"
        clubs_id = "loc_school_clubs" if is_anom_zone else "bld_school_arts"
        abandoned_id = "loc_abandoned_school_wing" if is_anom_zone else "bld_abandoned_school"

        raw_prims = z_copy.get("primary_locations") or []
        existing_majors: dict[str, dict] = {}
        prims: list[dict] = []
        for p in raw_prims:
            pid = str(p.get("id") or "")
            if pid in major_ids:
                existing_majors[pid] = p
            else:
                prims.append(p)

        new_prims: list[dict] = []
        inserted_majors = False

        def _append_majors() -> None:
            for mid in major_order:
                mf = canonical_majors[mid]
                if mf.get("nsfw_only") and not allow_nsfw:
                    continue
                existing = existing_majors.get(mid)
                if existing is not None:
                    ex_subs = existing.get("sub_locations") or []
                    req_ids = _collect_sub_ids_recursive(mf.get("sub_locations") or [])
                    ex_ids = _collect_sub_ids_recursive(ex_subs)
                    if req_ids.issubset(ex_ids) or _has_nested_sub_locations(ex_subs):
                        if not allow_nsfw:
                            dropped_nsfw: set[str] = set()
                            nsfw_ids = {
                                str(s.get("id") or "")
                                for s in (ex_subs or [])
                                if isinstance(s, dict) and s.get("nsfw_only")
                            }
                            if nsfw_ids:
                                existing["sub_locations"] = _prune_sub_ids_recursive(ex_subs, nsfw_ids, dropped_nsfw)
                                _prune_dropped_room_edges(existing, dropped_nsfw)
                        new_prims.append(existing)
                        continue
                new_prims.append(_copy.deepcopy(mf))

        for p in prims:
            pid = p.get("id", "")
            if pid == athletics_id:
                p["name"] = "Varsity Athletic Directorate & Gymnasium"
                p["is_faction_hq"] = True
                p["club_tier"] = "major"
                p["faction_name"] = "Varsity Athletic Directorate"
                subs = list(p.get("sub_locations") or [])
                dropped: set[str] = set()
                subs = _prune_sub_ids_recursive(subs, {"sub_gym_foyer", "sub_gym_court"}, dropped)
                existing_ids = _collect_sub_ids_recursive(subs)
                missing_req = [
                    _copy.deepcopy(r)
                    for r in _SCHOOL_ATHLETICS_REQUIRED_ROOMS
                    if r["id"] not in existing_ids
                ]
                subs = missing_req + subs
                if "loc_behind_gym_sheds" not in existing_ids:
                    track_parent = (
                        _find_sub_node_recursive(subs, "sub_athletic_track")
                        or _find_sub_node_recursive(subs, "loc_sports_field")
                    )
                    if track_parent is not None:
                        track_subs = list(track_parent.get("sub_locations") or [])
                        track_subs.append(_copy.deepcopy(_SCHOOL_MINOR_ROOM_SPECS["behind_gym"]))
                        track_parent["sub_locations"] = track_subs
                    else:
                        subs.append(_copy.deepcopy(_SCHOOL_MINOR_ROOM_SPECS["behind_gym"]))
                p["sub_locations"] = subs
                _prune_dropped_room_edges(p, dropped)
                new_prims.append(p)
            elif pid == clubs_id:
                p["name"] = "General Student Clubroom Wing" if is_anom_zone else "Cultural & Student Clubroom Wing"
                subs = list(p.get("sub_locations") or [])
                dropped = set()
                drop_ids = {"loc_student_council", "sub_student_council", "loc_auditorium_stage", "sub_occult_clubroom"}
                subs = _prune_sub_ids_recursive(subs, drop_ids, dropped)
                existing_ids = _collect_sub_ids_recursive(subs)
                if "loc_old_storage_3b" not in existing_ids:
                    subs.append(_copy.deepcopy(_SCHOOL_MINOR_ROOM_SPECS["occult"]))
                if "loc_gaming_clubroom" not in existing_ids:
                    subs.append(_copy.deepcopy(_SCHOOL_MINOR_ROOM_SPECS["gaming"]))
                p["sub_locations"] = subs
                _prune_dropped_room_edges(p, dropped)
                new_prims.append(p)
                _append_majors()
                inserted_majors = True
            elif pid == abandoned_id:
                subs = list(p.get("sub_locations") or [])
                dropped = set()
                subs = _prune_sub_ids_recursive(subs, {"loc_nsfw_faction_hq", "loc_old_storage_3b"}, dropped)
                existing_ids = _collect_sub_ids_recursive(subs)
                if "loc_delinquent_boiler_den" not in existing_ids:
                    boiler_wing = _find_sub_node_recursive(subs, "wing_abandoned_boiler")
                    if boiler_wing is not None:
                        b_subs = list(boiler_wing.get("sub_locations") or [])
                        b_subs.append(_copy.deepcopy(_SCHOOL_MINOR_ROOM_SPECS["boiler"]))
                        boiler_wing["sub_locations"] = b_subs
                    else:
                        subs.append(_copy.deepcopy(_SCHOOL_MINOR_ROOM_SPECS["boiler"]))
                p["sub_locations"] = subs
                _prune_dropped_room_edges(p, dropped)
                new_prims.append(p)
            else:
                new_prims.append(p)

        if not inserted_majors:
            _append_majors()

        z_copy["primary_locations"] = new_prims
        out_zones.append(z_copy)
    return out_zones
_SCHOOL_CLUB_CATEGORIES = frozenset({
    "council", "club", "delinquents", "sports", "nsfw_club", "school_club", "discipline"
})


def _is_school_campus_hq(faction_name: str, primary_hq: str, scen_key: str = "", session_id: int = 0) -> bool:
    """Returns True when a faction HQ belongs inside the school campus zone."""
    if is_school_scenario(scen_key):
        return True
    combined = f"{faction_name or ''} {primary_hq or ''}".lower()
    if any(k in combined for k in _SCHOOL_CAMPUS_HQ_KEYWORDS):
        return True
    if session_id and faction_name:
        try:
            fac_row = db.get_faction(session_id, faction_name)
            if fac_row and str(fac_row.get("category") or "").strip().lower() in _SCHOOL_CLUB_CATEGORIES:
                return True
        except Exception:
            pass
    return False


def provision_faction_hq_tier2_location(session_id: int, faction_name: str, scen_key: str = "high_school_drama", hq_name: str = "") -> str:
    """
    Provisions a distinct, sensible Tier 2 Primary Location (and rich Tier 3 Sub-Areas)
    in SQLite for a newly discovered or created faction HQ.
    Returns the clean Tier 2 Primary Location name.
    """
    from content.scenario_data import has_tag
    from mechanics.social.factions.factions_engine import infer_default_hq_location
    
    primary_hq = (hq_name or "").strip() or infer_default_hq_location(faction_name, scen_key)
    hq_low = primary_hq.lower()
    
    # 1. Determine Tier 1 Zone (prefer an already-seeded real zone in the session so no synthetic 'World Region' is added)
    seeded_zones = []
    if session_id:
        try:
            seeded_zones = list(dict.fromkeys(
                r["zone_name"]
                for r in (db.get_session_locations(session_id) or [])
                if r.get("zone_name") and r["zone_name"] != "World Region"
            ))
        except Exception:
            seeded_zones = []

    is_school_hq = _is_school_campus_hq(faction_name, primary_hq, scen_key, session_id=session_id)
    if is_school_hq:
        target_zone = get_session_school_name(session_id, scen_key)
        if seeded_zones and target_zone not in seeded_zones:
            school_seeded = next(
                (
                    z for z in seeded_zones
                    if any(k in z.lower() for k in ("academy", "high school", "school campus", "institute"))
                    and "university" not in z.lower()
                ),
                None,
            )
            if school_seeded:
                target_zone = school_seeded
        if not target_zone:
            target_zone = seeded_zones[0] if seeded_zones else "Westlake Academy"

        existing_locs_check = db.get_session_locations(session_id) or [] if session_id else []
        if not is_major_school_club(faction_name, primary_hq):
            # Minor school clubs live as single all-in-one Tier 3 rooms inside an existing campus wing
            try:
                wnodes_check = db.get_session_world_nodes(session_id) or []
            except Exception:
                wnodes_check = []
            for wn in wnodes_check:
                if wn.get("node_type") == "ROOM" and (wn.get("name") or "").strip().lower() == hq_low:
                    if session_id and faction_name:
                        with db.get_conn() as conn:
                            conn.execute(
                                "UPDATE factions SET hq_location_id = ?, hq_node_id = COALESCE(NULLIF(?, ''), hq_node_id) WHERE session_id = ? AND lower(name) = lower(?)",
                                (primary_hq, wn.get("node_id") or "", session_id, faction_name),
                            )
                    return primary_hq
            for loc_row in existing_locs_check:
                if (loc_row.get("sub_name") or "").strip().lower() == hq_low:
                    if session_id and faction_name:
                        matched_nid = db.resolve_node_id_from_location(session_id, primary_hq, prefer_facility=False) or ""
                        with db.get_conn() as conn:
                            conn.execute(
                                "UPDATE factions SET hq_location_id = ?, hq_node_id = COALESCE(NULLIF(?, ''), hq_node_id) WHERE session_id = ? AND lower(name) = lower(?)",
                                (primary_hq, matched_nid, session_id, faction_name),
                            )
                    return primary_hq

            # Resolve parent wing facility (General Student Clubroom Wing / Cultural & Student Clubroom Wing)
            wing_node = next(
                (
                    wn for wn in wnodes_check
                    if wn.get("node_type") == "FACILITY"
                    and wn.get("node_id") in ("loc_school_clubs", "bld_school_arts")
                ),
                None,
            )
            wing_name = (
                wing_node["name"]
                if wing_node
                else next(
                    (
                        r.get("primary_name")
                        for r in existing_locs_check
                        if any(k in (r.get("primary_name") or "").lower() for k in ("clubroom wing", "student union", "cultural"))
                    ),
                    "General Student Clubroom Wing",
                )
            )
            wing_loc_zone = (
                next((r.get("zone_name") for r in existing_locs_check if r.get("primary_name") == wing_name), None)
                or target_zone
            )
            room_id = f"loc_{_slugify(wing_loc_zone)}_{_slugify(primary_hq)}"
            skip_legacy_save_loc = bool(
                wing_node and wnodes_check and db.get_session_schema_epoch(session_id) >= 2
            )
            if (not skip_legacy_save_loc) and not any(
                (r.get("location_id") == room_id) or ((r.get("sub_name") or "").strip().lower() == hq_low)
                for r in existing_locs_check
            ):
                db.save_session_location(
                    session_id=session_id,
                    location_id=room_id,
                    zone_name=wing_loc_zone,
                    primary_name=wing_name,
                    sub_name=primary_hq,
                    atmosphere=f"The dedicated minor clubroom of {faction_name}.",
                    is_dynamic=0,
                )
            created_room_nid = ""
            if wing_node:
                room_node_id = f"sub_club_{_slugify(primary_hq)}"
                created_room_nid = room_node_id
                if not any(wn.get("node_id") == room_node_id for wn in wnodes_check):
                    db.save_world_node(
                        session_id=session_id,
                        node_id=room_node_id,
                        parent_id=wing_node["node_id"],
                        name=primary_hq,
                        node_type="ROOM",
                        category=wing_node.get("category") or "academic",
                        privacy_level="public",
                        is_enclosed=1,
                        is_transit_hub=0,
                        access_tier="open",
                        curfew_start_min=wing_node.get("curfew_start_min"),
                        curfew_end_min=wing_node.get("curfew_end_min"),
                        atmosphere=wing_node.get("atmosphere") or f"Clubroom of {faction_name}.",
                        is_dynamic=0,
                        state_json={
                            "is_faction_hq": True,
                            "is_minor_club_hq": True,
                            "has_bounty_board": True,
                            "has_merchant_shop": True,
                            "club_tier": "minor",
                            "faction_name": faction_name,
                            "is_discreet": False,
                        },
                    )
                    db.save_world_edge(
                        session_id,
                        wing_node["node_id"],
                        room_node_id,
                        travel_minutes=1,
                        edge_type="pathway",
                        is_bidirectional=1,
                    )
            if session_id and faction_name:
                matched_nid = created_room_nid or (db.resolve_node_id_from_location(session_id, primary_hq, prefer_facility=False) or "")
                with db.get_conn() as conn:
                    conn.execute(
                        "UPDATE factions SET hq_location_id = ?, hq_node_id = COALESCE(NULLIF(?, ''), hq_node_id) WHERE session_id = ? AND lower(name) = lower(?)",
                        (primary_hq, matched_nid, session_id, faction_name),
                    )
            return primary_hq

        # Major School Club: if already seeded cleanly with sub-locations, do not append duplicate rooms
        if any((r.get("primary_name") or "").strip().lower() == hq_low for r in existing_locs_check):
            return primary_hq
    elif seeded_zones:
        hub_match = next(
            (z for z in seeded_zones if any(k in z.lower() for k in ("city center", "capital", "downtown", "settlement", "station", "clocktower", "scavenger", "arcade"))),
            seeded_zones[0],
        )
        target_zone = hub_match
    elif has_tag(scen_key, "cyberpunk"):
        target_zone = "Night District"
    elif has_tag(scen_key, "fantasy") or has_tag(scen_key, "dark_fantasy"):
        target_zone = "Capital Citadel"
    elif has_tag(scen_key, "space") or has_tag(scen_key, "sci_fi"):
        target_zone = "Orbital Station Sector"
    elif has_tag(scen_key, "steampunk"):
        target_zone = "Clocktower City Center"
    elif has_tag(scen_key, "post_apocalypse") or "apocalypse" in str(scen_key).lower():
        target_zone = "Scavenger Market Settlement"
    else:
        target_zone = "Central District"

    # 2. Determine rich, sensible Tier 3 Rooms / Sub-Areas (each beginning with an entrance threshold)
    if any(k in hq_low for k in ("esport", "gaming", "game")):
        sub_list = ["Clubroom Entrance & Check-In", "Competitive PC Arena", "Strategy & Console Lounge"]
    elif any(k in hq_low for k in ("science", "robotics", "laboratory")) or re.search(r'\blabs?\b', hq_low):
        sub_list = ["Lab Entrance & Safety Station", "Robotics Assembly Bay", "Chemical Synthesis Chamber"]
    elif re.search(r'\b(art|arts|manga|anime|design)\b', hq_low):
        sub_list = ["Studio Entrance & Gallery Hall", "Drafting & Illustration Studio", "Supply & Print Archive Room"]
    elif any(k in hq_low for k in ("journalism", "newspaper", "media", "press")):
        sub_list = ["Newsroom Entrance & Copy Hall", "Editorial & Layout Office", "Soundproof Recording Booth"]
    elif any(k in hq_low for k in ("kendo", "martial", "dojo", "budo", "boxing")):
        sub_list = ["Dojo Sliding Doors Entrance", "Central Sparring Hall", "Armory & Meditation Alcove"]
    elif any(k in hq_low for k in ("music", "band", "orchestra", "rehearsal")):
        sub_list = ["Music Hall Sound-Lock Entrance", "Ensemble Rehearsal Room", "Soundproof Recording Booth"]
    elif any(k in hq_low for k in ("cooking", "culinary", "kitchen")):
        sub_list = ["Kitchen Pantry Entrance", "Main Culinary Prep Floor", "Tasting & Dining Room"]
    elif any(k in hq_low for k in ("astronomy", "dome", "stargazing")):
        sub_list = ["Observatory Stairwell Entrance", "Telescope Dome Rotunda", "Star Chart Archive Study"]
    elif any(k in hq_low for k in ("library", "literature", "reading", "book")):
        sub_list = ["Library Entrance Turnstiles", "Archive Book Stacks", "Quiet Reading Lounge"]
    elif any(k in hq_low for k in ("council", "stuco")):
        sub_list = ["Council Office Entrance Foyer", "Executive Conference Room", "Council Archive Vault"]
    elif any(k in hq_low for k in ("drama", "theater", "auditorium")):
        sub_list = ["Auditorium Double Doors Entrance", "Main Theater Stage", "Backstage Dressing Rooms"]
    elif any(k in hq_low for k in ("occult", "mystery", "storage")):
        sub_list = ["Warded Doorway Entrance", "Ritual Study Chamber", "Relic & Archive Vault"]
    elif any(k in hq_low for k in ("shed", "gym", "delinquent", "gang", "hideout")):
        sub_list = ["Alleyway Hideout Entrance", "Back-Lot Hangout Lounge", "Stash & Lookout Alcove"]
    elif any(k in hq_low for k in ("corp", "tower", "plaza")):
        sub_list = ["Security Lobby Entrance", "Executive Boardroom", "Skyline Operations Suite"]
    elif any(k in hq_low for k in ("subnet", "netrunner", "hacker")):
        sub_list = ["Airlocked Safehouse Entrance", "Deep Net Dive Bay", "Encrypted Server Vault"]
    elif any(k in hq_low for k in ("alchem", "apothecary", "potion", "distill", "brewing")):
        sub_list = ["Apothecary Front Entrance", "Distillation Laboratory", "Classified Reagent Vault"]
    elif any(k in hq_low for k in ("academy", "institute", "university", "research", "scholars", "conservatory")):
        sub_list = ["Institute Atrium Entrance", "Grand Lecture Amphitheater", "Faculty Research Vault"]
    elif any(k in hq_low for k in ("fleet", "navy", "aeronaut", "dirigible", "airship", "starship", "bridge", "gantry")):
        sub_list = ["Boarding Gangway Entrance", "Command Bridge & Helm", "Officers' Briefing Wardroom"]
    elif any(k in hq_low for k in ("union", "foundry", "boiler", "smelter", "labor hall", "machinist")):
        sub_list = ["Foundry Gatehouse Entrance", "Piston Forge Floor", "Union Steward's Office"]
    elif any(k in hq_low for k in ("merchant", "exchange", "bourse", "caravan", "trading post", "bank")):
        sub_list = ["Exchange Portico Entrance", "Ledger & Counting Hall", "Secured Bullion Vault"]
    elif any(k in hq_low for k in ("inquisit", "witch hunter", "purifier", "sanctum")):
        sub_list = ["Sanctum Gatehouse Entrance", "Sanctified Interrogation Hall", "Relic & Purging Armory"]
    elif any(k in hq_low for k in ("cult", "coven", "catacomb", "altar", "necroman", "eldritch")):
        sub_list = ["Ward-Sealed Threshold Entrance", "Chanting Catacomb Hall", "Forbidden Reliquary Vault"]
    elif any(k in hq_low for k in ("scavenger", "salvage", "scrapper", "scrapyard", "scrap", "prospector")):
        sub_list = ["Scrapyard Gate Checkpoint", "Salvage Sifting Bay", "Smelting & Trade Hall"]
    elif any(k in hq_low for k in ("guild", "hall", "order", "citadel")):
        sub_list = ["Guildhall Great Doors Entrance", "Main Mission & Banquet Hall", "Quartermaster Armory"]
    else:
        sub_list = [f"{primary_hq} Entrance", f"{primary_hq} Main Chamber", f"{primary_hq} Inner Office"]

    # 3. Save Tier 2 and Tier 3 entries into SQLite
    for sub in sub_list:
        loc_id = f"loc_{_slugify(target_zone)}_{_slugify(primary_hq)}_{_slugify(sub)}"
        db.save_session_location(
            session_id=session_id,
            location_id=loc_id,
            zone_name=target_zone,
            primary_name=primary_hq,
            sub_name=sub,
            atmosphere=f"The dedicated headquarters of {faction_name}.",
            is_dynamic=0
        )

    return primary_hq


ENTRANCE_KEYWORDS = (
    "entrance", "door", "foyer", "gate", "archway", "porch", "turnstile",
    "vestibule", "threshold", "portal", "entryway", "airlock", "hatch", "checkpoint",
    "lobby", "reception", "concourse", "plaza", "courtyard", "stairwell"
)


def is_entrance_sublocation(name: str) -> bool:
    """Checks if a sublocation name represents a dedicated entrance/threshold."""
    low = str(name or "").lower()
    return any(k in low for k in ENTRANCE_KEYWORDS)


def get_facility_entrance_name(fac_name: str) -> str:
    """Deterministically derives a specific, relevant entrance sublocation name for a facility."""
    low = str(fac_name or "").lower().strip()
    if "homeroom" in low or "class" in low:
        return "Classroom Sliding Door Entrance" if "homeroom" in low else "Classroom Doorway Entrance"
    if "lab" in low or "chemistry" in low or "science" in low:
        return "Lab Entrance & Safety Station"
    if "library" in low or "archives" in low:
        return "Library Entrance Turnstiles"
    if "staff" in low or "faculty" in low:
        return "Staff Room Entrance Doorway"
    if "gym" in low:
        return "Gymnasium Double Doors Entrance"
    if "dojo" in low:
        return "Dojo Sliding Doors Entrance"
    if "pool" in low:
        return "Pool Facility Entrance & Footbath"
    if "roof" in low:
        return "Rooftop Heavy Access Door"
    if "dining" in low or "cafeteria" in low or "canteen" in low:
        return "Dining Hall Double Doors Entrance"
    if "auditorium" in low or "theater" in low or "stage" in low:
        return "Auditorium Double Doors Entrance"
    if "music" in low:
        return "Music Room Entrance Door"
    if "studio" in low or "arts" in low:
        return f"{fac_name} Entrance Doorway"
    if "broadcast" in low or "media" in low:
        return "Studio Sound-Lock Entrance"
    if "corridor" in low or "clubroom" in low:
        return "Club Corridor Entrance"
    if "office" in low or "council" in low:
        return "Council Office Entrance Doorway"
    if "courtyard" in low or "plaza" in low:
        return "Courtyard Archway Entrance"
    if "park" in low or "garden" in low:
        return "Park Entrance Arch"
    if "glasshouse" in low or "greenhouse" in low:
        return "Glasshouse Double Doors Entrance"
    if "pavilion" in low:
        return "Pavilion Entrance Walkway"
    if "café" in low or "cafe" in low:
        return "Café Front Glass Door"
    if "arcade" in low:
        return "Arcade Neon Entrance"
    if "karaoke" in low:
        return "Lounge Reception Entrance"
    if "convenience" in low or "store" in low or "shop" in low:
        return "Shop Front Entrance Door"
    if "residen" in low or "dorm" in low or "quarters" in low or "barracks" in low:
        return "Residential Security Lobby"
    if "house" in low or "home" in low or "villa" in low or "condo" in low or "bungalow" in low or "mansion" in low:
        return "Front Door & Genkan Entrance"
    if re.search(r"\b(tavern|inn|pub)\b", low):
        return "Tavern Heavy Oak Door"
    if "temple" in low or "shrine" in low or "chapel" in low or "church" in low or "sanctuary" in low:
        return "Sanctuary Grand Archway"
    if "dungeon" in low or "crypt" in low or "ruin" in low or "vault" in low:
        return "Stone Chamber Threshold"
    if "cave" in low or "cavern" in low or "mine" in low:
        return "Cavern Mouth Entrance"
    if "castle" in low or "keep" in low or "fort" in low or "palace" in low:
        return "Castle Great Gate"
    if "pier" in low or "dock" in low or "harbor" in low:
        return "Pier Entrance Ramp"
    if "beach" in low or "coast" in low:
        return "Beach Access Boardwalk"
    if "camp" in low or "cabin" in low:
        return "Campground Trailhead Entrance"
    if "shed" in low:
        return "Alleyway Storage Entrance"
    if "tower" in low or "clock" in low:
        return "Arched Tower Doorway"
    return f"{fac_name} Entrance"


def get_contextual_interior_name(fac_name: str) -> str:
    """Deterministically derives a descriptive, non-generic room/area name to replace 'Main Area'."""
    low = str(fac_name or "").lower().strip()
    if "homeroom" in low or "class" in low:
        return "Student Desks Cluster"
    if "lab" in low or "chemistry" in low or "science" in low:
        return "Lab Workbenches"
    if "library" in low or "archives" in low:
        return "Study Tables"
    if "staff" in low or "faculty" in low:
        return "Faculty Desks"
    if "gym" in low or "dojo" in low:
        return "Basketball Court" if "gym" in low else "Central Tatami Mat"
    if "pool" in low:
        return "Poolside Deck"
    if "roof" in low:
        return "Rooftop Benches"
    if "dining" in low or "cafeteria" in low or "canteen" in low:
        return "Central Dining Tables"
    if "auditorium" in low or "theater" in low or "stage" in low:
        return "Auditorium Stage"
    if "music" in low:
        return "Upright Piano Alcove"
    if "studio" in low or "arts" in low:
        return "Easel & Drafting Desks"
    if "broadcast" in low or "media" in low:
        return "Newspaper Layout Desk"
    if "corridor" in low or "clubroom" in low:
        return "Shared Club Noticeboard"
    if "office" in low or "council" in low:
        return "Meeting Table"
    if "courtyard" in low or "plaza" in low:
        return "Central Courtyard Plaza"
    if "park" in low or "garden" in low:
        return "Park Grounds"
    if "glasshouse" in low or "greenhouse" in low:
        return "Interior Greenery Path"
    if "pavilion" in low:
        return "Vending Machines Area"
    if "café" in low or "cafe" in low:
        return "Main Seating Lounge"
    if "arcade" in low:
        return "Fighting Game Cabinets"
    if "karaoke" in low:
        return "Private Karaoke Room"
    if "convenience" in low or "store" in low or "shop" in low:
        return "Cash Register & Aisles"
    if "house" in low or "residence" in low or "home" in low:
        return "Living Room"
    if re.search(r"\b(tavern|inn|pub)\b", low):
        return "Common Room & Hearth"
    if "temple" in low or "shrine" in low or "chapel" in low:
        return "Main Sanctuary"
    if "dungeon" in low or "crypt" in low or "vault" in low:
        return "Central Chamber"
    if "cave" in low or "cavern" in low:
        return "Central Cavern"
    if "castle" in low or "keep" in low:
        return "Great Hall"
    if "pier" in low or "dock" in low:
        return "Pier Railing Lookout"
    if "beach" in low or "coast" in low:
        return "Beach Towel Spot"
    return f"{fac_name} Central Area"


def get_facility_contextual_sublocations(primary_name: str, existing_subs: list[dict] = None) -> list[dict]:
    """
    Ensures a facility has an Entrance sublocation (index 0) and contextual, non-generic room names.
    Replaces any 'Main Area' sublocations with facility-appropriate names.
    """
    subs = list(existing_subs or [])
    new_subs = []
    has_entrance = False

    for s in subs:
        s_dict = dict(s)
        s_name = s_dict.get("name", "").strip()
        # Rename generic "Main Area"
        if s_name.lower() in ("main area", "area", "main"):
            s_dict["name"] = get_contextual_interior_name(primary_name)
            s_dict["id"] = f"sub_{_slugify(primary_name)}_{_slugify(s_dict['name'])}"
        if s_dict.get("is_entrance") or is_entrance_sublocation(s_dict["name"]):
            has_entrance = True
        new_subs.append(s_dict)

    if not has_entrance:
        ent_name = get_facility_entrance_name(primary_name)
        ent_sub = {
            "id": f"sub_{_slugify(primary_name)}_entrance",
            "name": ent_name,
            "is_entrance": 1
        }
        new_subs.insert(0, ent_sub)

    if len(new_subs) == 1 and (new_subs[0].get("is_entrance") or is_entrance_sublocation(new_subs[0]["name"])):
        int_name = get_contextual_interior_name(primary_name)
        int_sub = {
            "id": f"sub_{_slugify(primary_name)}_{_slugify(int_name)}",
            "name": int_name
        }
        new_subs.append(int_sub)

    return new_subs


def get_room_contextual_props(room_name: str, primary_name: str = "") -> list[str]:
    """
    Deterministically derives 3-4 appropriate interactive room props / focal anchors
    for a Tier 3 room or sub-location when explicit props are not authored in seed data.
    """
    low = f"{room_name or ''} {primary_name or ''}".lower().strip()

    if "homeroom" in low or "class" in low or "lecture" in low:
        return ["Front Chalkboard", "Student Desks", "Teacher's Podium", "Back Window"]
    if "library" in low or "archive" in low or "reading" in low:
        return ["Study Tables", "Book Aisles", "Librarian Counter", "Quiet Reading Alcove"]
    if "lab" in low or "chemistry" in low or "science" in low or "research" in low:
        return ["Lab Workbenches", "Chemical Storage Closet", "Fume Hood Station", "Safety Station"]
    if "staff" in low or "faculty" in low or "counselor" in low:
        return ["Faculty Desks", "Print & Copy Corner", "Filing Cabinets", "Guidance Alcove"]
    if "council" in low or "office" in low or "dispatch" in low or "executive" in low:
        return ["Executive Desk", "Central Meeting Table", "Filing Cabinets & Safe", "Window Ledge"]
    if "roof" in low:
        return ["Rooftop Benches", "Chain-Link Fence Line", "Behind Water Tank", "Ventilation Duct Housing"]
    if "gate" in low or "checkpoint" in low:
        return ["Main Academy Stone Walkway", "Campus Security Guard Post", "Notice Board & Banners", "Front Bicycle Racks"]
    if "foyer" in low or "lobby" in low or "shoe locker" in low:
        return ["Shoe Lockers", "Terrazzo Floor Plaque", "Announcement Board", "Reception Bench"]
    if "hallway" in low or "corridor" in low:
        return ["Behind the Stairwell", "Locker Row", "Noticeboard Wall", "Corridor Window"]
    if "gym" in low or "court" in low:
        return ["Basketball Court", "Upper Concourse Bleachers", "Equipment Storeroom", "Sideline Benches"]
    if "field" in low or "track" in low or "stadium" in low:
        return ["Running Track", "Field Bleachers", "Under the Bleachers", "Soccer Goal Posts"]
    if "pool" in low or "aquatic" in low:
        return ["Poolside Deck", "Starting Blocks", "Swim Club Locker Bench", "Footbath Water Basin"]
    if "dojo" in low or "martial" in low or "tatami" in low:
        return ["Central Tatami Mat", "Wooden Weapon Rack", "Meditation Altar", "Tatami Seating Area"]
    if "shed" in low or "alley" in low:
        return ["Hangout Benches", "Behind Equipment Shed", "Chain-Link Fence Corner", "Stacked Crates"]
    if "dining" in low or "cafeteria" in low or "canteen" in low:
        return ["Central Dining Tables", "Lunch Serving Line", "Corner Window Booth", "Beverage Counter"]
    if "vending" in low or "pavilion" in low:
        return ["Drinks Vending Row", "Hot Snack Machines", "Covered Benches", "Recycling Bins"]
    if "glasshouse" in low or "greenhouse" in low or "botanical" in low:
        return ["Interior Greenery Path", "Potting Workbench", "Secluded Fern Corner", "Glass Canopy Arch"]
    if "courtyard" in low or "plaza" in low or "park" in low or "garden" in low:
        return ["Central Fountain Bench", "Shaded Tree Path", "Stone Seating Ledge", "Walkway Lamp Post"]
    if "auditorium" in low or "stage" in low or "theater" in low:
        return ["Main Stage", "Backstage Curtain Wings", "Velvet Seating Rows", "Lighting Control Booth"]
    if "music" in low or "piano" in low or "band" in low:
        return ["Upright Piano", "Sheet Music Stands", "Soundproof Practice Booth", "Instrument Rack"]
    if "studio" in low or "art" in low:
        return ["Easel & Drafting Desks", "Supply Storage Cabinets", "Still-Life Platform", "Wash Sink"]
    if "broadcast" in low or "media" in low or "newspaper" in low:
        return ["Audio Mixing Console", "Recording Mic Booth", "Layout Worktable", "On-Air Signal Light"]
    if "storage" in low or "closet" in low or "vault" in low or "containment" in low:
        return ["Stacked Storage Shelving", "Locked Supply Cabinet", "Corner Workbench", "Heavy Security Door"]
    if "clock tower" in low or "belfry" in low:
        return ["Spiral Iron Staircase", "Frozen Clockwork Gears", "Belfry Observation Ledge", "Dusty Railing"]
    if "armory" in low or "outfitter" in low or "weapon" in low:
        return ["Quartermaster Counter", "Secured Weapon Racks", "Tactical Gear Lockers", "Ammunition Crate"]
    if "medical" in low or "infirmary" in low or "clinic" in low or "triage" in low:
        return ["Examination Bed", "Privacy Curtain", "Medicine Supply Cabinet", "Diagnostic Monitor"]
    if "dorm" in low or "bedroom" in low or "living" in low or "quarters" in low:
        return ["Study Desk", "Bed & Nightstand", "Window Ledge", "Wardrobe & Bookshelf"]
    if "café" in low or "cafe" in low or "bakery" in low or "tea" in low:
        return ["Window Booth", "Espresso & Pastry Counter", "Corner Table", "Menu Chalkboard"]
    if "arcade" in low or "game" in low:
        return ["Fighting Game Cabinets", "Rhythm Game Stage", "Prize Redemption Counter", "Token Change Machine"]
    if "shop" in low or "store" in low or "market" in low:
        return ["Checkout Counter", "Display Aisles", "Window Display", "Stockroom Partition"]
    if "tavern" in low or "inn" in low or "pub" in low or "bar" in low:
        return ["Bar Counter", "Hearthside Tables", "Secluded Corner Booth", "Bounty Notice Board"]
    return ["Center of the Room", "Near the Entryway", "Shadowed Corner", "Wall Fixtures"]


def _parse_seed_node_state_json(node: Mapping[str, Any] | None) -> dict[str, Any]:
    from mechanics.world.anomalies.sites.catalog import parse_node_state
    return parse_node_state(node)


def build_node_props_index(
    session_id: int,
    scenario_key: str = "high_school_drama",
    char_name: str = "",
    *,
    all_nodes: list[dict[str, Any]] | None = None,
    node_by_id: Mapping[str, dict[str, Any]] | None = None,
    state_by_id: Mapping[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Prebuild O(1) lookup tables for seed/runtime node props once per sweep."""
    resolved_nodes_by_id: dict[str, dict[str, Any]] = {}
    if isinstance(node_by_id, Mapping):
        resolved_nodes_by_id = dict(node_by_id)
    elif all_nodes is not None:
        for n in all_nodes:
            if isinstance(n, dict) and n.get("node_id"):
                resolved_nodes_by_id[str(n["node_id"])] = n
    elif session_id:
        try:
            for n in (db.get_session_world_nodes(session_id) or []):
                if isinstance(n, dict) and n.get("node_id"):
                    resolved_nodes_by_id[str(n["node_id"])] = n
        except Exception:
            resolved_nodes_by_id = {}

    resolved_state_by_id: dict[str, dict[str, Any]] = {}
    if isinstance(state_by_id, Mapping):
        resolved_state_by_id = dict(state_by_id)
    else:
        for nid, n in resolved_nodes_by_id.items():
            resolved_state_by_id[nid] = _parse_seed_node_state_json(n)

    seed_data = get_scenario_seed_data(scenario_key)
    seed_zones = list(seed_data.get("zones", []))
    if is_urban_anomalous_scenario(scenario_key):
        seed_zones = inject_anomalous_faction_hq_facilities(seed_zones, session_id=session_id, scenario_key=scenario_key)
    for r in seed_data.get("realms") or []:
        if r.get("primary_locations"):
            seed_zones.append({"id": r.get("id", ""), "name": r.get("name", ""), "primary_locations": r.get("primary_locations") or []})
        if r.get("sub_locations"):
            seed_zones.append({"id": r.get("id", ""), "name": r.get("name", ""), "primary_locations": [{"id": r.get("id", ""), "name": r.get("name", ""), "sub_locations": r.get("sub_locations") or []}]})
    desk_name = get_session_player_desk_name(session_id, char_name=char_name) if is_school_scenario(scenario_key) else "Player's Desk"

    props_by_id: dict[str, list[str]] = {}
    props_by_name_lower: dict[str, list[str]] = {}
    for z in seed_zones:
        for p in z.get("primary_locations", []):
            raw_p = p.get("props")
            if isinstance(raw_p, list) and raw_p:
                resolved_p = [desk_name if pr == "Player's Desk" else str(pr) for pr in raw_p]
                p_id = str(p.get("id") or "")
                p_name = str(p.get("name") or "").lower()
                if p_id:
                    props_by_id.setdefault(p_id, resolved_p)
                if p_name:
                    props_by_name_lower.setdefault(p_name, resolved_p)
            for s in p.get("sub_locations", []):
                if isinstance(s, dict):
                    raw_s = s.get("props")
                    if isinstance(raw_s, list) and raw_s:
                        resolved_s = [desk_name if pr == "Player's Desk" else str(pr) for pr in raw_s]
                        s_id = str(s.get("id") or "")
                        s_name = str(s.get("name") or "").lower()
                        if s_id:
                            props_by_id.setdefault(s_id, resolved_s)
                        if s_name:
                            props_by_name_lower.setdefault(s_name, resolved_s)

    return {
        "node_by_id": resolved_nodes_by_id,
        "state_by_id": resolved_state_by_id,
        "props_by_id": props_by_id,
        "props_by_name_lower": props_by_name_lower,
    }


def get_node_props(
    session_id: int,
    node_id: str,
    scenario_key: str = "high_school_drama",
    char_name: str = "",
    *,
    props_ctx: Mapping[str, Any] | None = None,
) -> list[str]:
    """
    Returns the list of interactive micro-location props for a given spatial node.
    Checks:
      1. Custom runtime state (`world_nodes.state_json["props"]`)
      2. Authored `"props"` in `content/json/locations/seeds/` (with session personalization)
      3. Deterministic archetype props via `get_room_contextual_props`
    """
    nid = str(node_id or "").strip()
    node_name = ""
    if isinstance(session_id, str) and not session_id.isdigit():
        nid = session_id.strip()
        node_name = str(node_id or "").strip()
        session_id = 0

    if isinstance(props_ctx, Mapping):
        ctx_states = props_ctx.get("state_by_id")
        if session_id and nid and isinstance(ctx_states, Mapping):
            st = ctx_states.get(nid)
            if isinstance(st, dict) and isinstance(st.get("props"), list) and st["props"]:
                return [str(p) for p in st["props"] if p]

        parent_name = ""
        ctx_nodes = props_ctx.get("node_by_id")
        if session_id and nid and isinstance(ctx_nodes, Mapping):
            n_row = ctx_nodes.get(nid)
            if n_row:
                node_name = n_row.get("name") or ""
                p_id = n_row.get("parent_id") or n_row.get("parent_node_id") or ""
                if p_id:
                    p_row = ctx_nodes.get(p_id)
                    if p_row:
                        parent_name = p_row.get("name") or ""

        props_by_id = props_ctx.get("props_by_id") or {}
        props_by_name_lower = props_ctx.get("props_by_name_lower") or {}
        if nid and nid in props_by_id:
            return list(props_by_id[nid])
        if node_name and node_name.lower() in props_by_name_lower:
            return list(props_by_name_lower[node_name.lower()])
        return get_room_contextual_props(node_name or nid, parent_name)

    if session_id and nid:
        try:
            st = db.get_world_node_state(session_id, nid)
            if isinstance(st, dict) and isinstance(st.get("props"), list) and st["props"]:
                return [str(p) for p in st["props"] if p]
        except Exception:
            pass

    parent_name = ""
    if session_id and nid:
        try:
            n_row = db.get_world_node(session_id, nid)
            if n_row:
                node_name = n_row.get("name") or ""
                p_id = n_row.get("parent_id") or n_row.get("parent_node_id") or ""
                if p_id:
                    p_row = db.get_world_node(session_id, p_id)
                    if p_row:
                        parent_name = p_row.get("name") or ""
        except Exception:
            pass

    seed_data = get_scenario_seed_data(scenario_key)
    seed_zones = list(seed_data.get("zones", []))
    if is_urban_anomalous_scenario(scenario_key):
        seed_zones = inject_anomalous_faction_hq_facilities(seed_zones, session_id=session_id, scenario_key=scenario_key)
    for r in seed_data.get("realms") or []:
        if r.get("primary_locations"):
            seed_zones.append({"id": r.get("id", ""), "name": r.get("name", ""), "primary_locations": r.get("primary_locations") or []})
        if r.get("sub_locations"):
            seed_zones.append({"id": r.get("id", ""), "name": r.get("name", ""), "primary_locations": [{"id": r.get("id", ""), "name": r.get("name", ""), "sub_locations": r.get("sub_locations") or []}]})
    desk_name = get_session_player_desk_name(session_id, char_name=char_name) if is_school_scenario(scenario_key) else "Player's Desk"

    for z in seed_zones:
        for p in z.get("primary_locations", []):
            p_id = p.get("id") or ""
            p_name = p.get("name") or ""
            if (nid and p_id == nid) or (node_name and p_name.lower() == node_name.lower()):
                if isinstance(p.get("props"), list) and p["props"]:
                    return [desk_name if pr == "Player's Desk" else str(pr) for pr in p["props"]]
            for s in p.get("sub_locations", []):
                if isinstance(s, dict):
                    s_id = s.get("id") or ""
                    s_name = s.get("name") or ""
                    if (nid and s_id == nid) or (node_name and s_name.lower() == node_name.lower()):
                        if isinstance(s.get("props"), list) and s["props"]:
                            return [desk_name if pr == "Player's Desk" else str(pr) for pr in s["props"]]

    return get_room_contextual_props(node_name or nid, parent_name)


_HIDING_KEYWORDS = (
    "locker", "wardrobe", "closet", "under bed", "bed frame", "curtain", "curtains",
    "crate", "crates", "trunk", "alcove", "vent", "ventilation", "shadow", "shadowed",
    "catwalk", "foliage", "bush", "bushes", "shrub", "shrubs", "tree", "dumpster",
    "screen", "sofa", "booth", "cabinet", "canopy", "rubble", "tapestry", "partition",
    "bleacher", "bleachers", "stairwell", "stall", "secluded", "water tank"
)

_CLUE_KEYWORDS = (
    "desk", "filing", "bookshelf", "bookshelves", "noticeboard", "blackboard", "chalkboard",
    "terminal", "computer", "diary", "journal", "safe", "document", "documents",
    "archive", "podium", "drawer", "drawers", "cubby", "cubbies", "shelf", "shelves",
    "whiteboard", "ledger", "logbook", "bulletin", "binder", "clipboard"
)

_SENSORY_KEYWORDS = (
    "window", "skylight", "balcony", "clockface", "clock", "fountain", "chime",
    "incense", "fireplace", "hearth", "radio", "speaker", "stream", "exhaust",
    "candelabra", "lantern", "candle", "chandelier", "stained glass", "waterfall",
    "bell", "organ", "piano"
)

_HEAVY_COVER_KEYWORDS = (
    "locker", "wardrobe", "crate", "crates", "trunk", "sofa", "dumpster", "rubble",
    "concrete", "boulder", "counter", "pillar", "barricade", "safe",
    "vending", "water tank"
)

_LIGHT_COVER_KEYWORDS = (
    "desk", "podium", "planter", "alcove", "partition", "booth", "screen", "bench",
    "table", "cabinet", "bookshelf", "bookshelves", "bleacher", "bleachers", "stairwell"
)


def cover_tier_from_bonus(cover_bonus: int) -> str:
    """Maps integer cover bonus to a qualitative UI-safe cover tier."""
    val = int(cover_bonus or 0)
    if val >= 4:
        return "heavy"
    if val >= 2:
        return "light"
    return "none"


def classify_node_prop(prop_name: str) -> dict:
    """Classifies a prop by archetype, stealth affordances, clue potential, and cover."""
    low = str(prop_name or "").lower().strip()
    is_hiding = any(k in low for k in _HIDING_KEYWORDS)
    is_clue = any(k in low for k in _CLUE_KEYWORDS)
    is_sensory = any(k in low for k in _SENSORY_KEYWORDS)

    if any(k in low for k in _HEAVY_COVER_KEYWORDS):
        cover_bonus = 4
    elif any(k in low for k in _LIGHT_COVER_KEYWORDS) or is_hiding:
        cover_bonus = 2
    else:
        cover_bonus = 0

    if is_hiding:
        archetype = "stealth_hiding"
    elif is_clue:
        archetype = "clue_source"
    elif is_sensory:
        archetype = "sensory"
    else:
        archetype = "interactive"

    return {
        "name": prop_name,
        "archetype": archetype,
        "is_hiding_spot": is_hiding,
        "is_clue_container": is_clue,
        "is_sensory": is_sensory,
        "cover_bonus": cover_bonus,
        "cover_tier": cover_tier_from_bonus(cover_bonus),
    }


def compute_node_active_quest_signature(
    session_id: int,
    node_id: str,
    location_str: str = "",
    *,
    node_row: Mapping[str, Any] | None = None,
) -> str:
    """Computes a read-only deterministic signature of active quests targeting `node_id`."""
    if not session_id or not node_id:
        return ""
    nid_str = str(node_id).strip()
    nid_low = nid_str.lower()
    node_name_low = ""
    try:
        n_row = node_row if isinstance(node_row, Mapping) else db.get_world_node(int(session_id), nid_str)
        if isinstance(n_row, Mapping) and n_row.get("name"):
            node_name_low = str(n_row["name"]).strip().lower()
    except Exception:
        node_name_low = ""
    loc_low = str(location_str or "").strip().lower()

    def _matches_target(raw_target: str) -> bool:
        tgt_low = str(raw_target or "").strip().lower()
        if not tgt_low:
            return False
        if tgt_low == nid_low or (nid_low and nid_low in tgt_low):
            return True
        if node_name_low and (node_name_low == tgt_low or node_name_low in tgt_low):
            return True
        if loc_low and (loc_low in tgt_low or tgt_low in loc_low):
            return True
        return False

    sig_tokens: list[str] = []
    try:
        waypoints = db.get_all_session_active_waypoints(int(session_id), resolve_schedule=False) or []
        for wp in waypoints:
            if not isinstance(wp, dict):
                continue
            wp_nid = str(wp.get("target_node_id") or "").strip().lower()
            wp_loc = str(wp.get("target_location") or "").strip().lower()
            if (wp_nid and wp_nid == nid_low) or _matches_target(wp_loc):
                sig_tokens.append(
                    f"wp:{wp.get('quest_id', '')}:{wp.get('sub_obj_id', '')}:{wp.get('stage_index', '')}:{wp_nid or wp_loc}"
                )
    except Exception:
        pass

    try:
        active_quests = db.get_session_quests(int(session_id), status="Active", resolve_schedule=False) or []
        for qr in active_quests:
            if not isinstance(qr, Mapping):
                continue
            qid = str(qr.get("quest_id") or "")
            raw_subs = qr.get("sub_objectives")
            if raw_subs is None:
                raw_subs = qr.get("sub_objectives_json") or "[]"
            try:
                subs = json.loads(raw_subs) if isinstance(raw_subs, str) else list(raw_subs or [])
            except Exception:
                subs = []
            for idx, so in enumerate(subs):
                if not isinstance(so, dict) or so.get("completed"):
                    continue
                so_nid = str(so.get("target_node_id") or "").strip().lower()
                so_loc = str(so.get("target_location") or "").strip().lower()
                if (so_nid and so_nid == nid_low) or _matches_target(so_loc):
                    sig_tokens.append(f"q:{qid}:{so.get('id', idx)}:{so_nid or so_loc}")
    except Exception:
        pass

    if not sig_tokens:
        return ""
    canonical = "|".join(sorted(set(sig_tokens)))
    return hashlib.sha1(canonical.encode("utf-8")).hexdigest()[:12]


def get_detailed_node_props(
    session_id: int,
    node_id: str,
    scenario_key: str = "high_school_drama",
    char_name: str = "",
    *,
    current_day: Optional[int] = None,
    active_quest_sig: Optional[str] = None,
    props_ctx: Mapping[str, Any] | None = None,
) -> list[dict]:
    """Merges static scenario seed props for node_id with runtime sparse delta from SQLite or `props_ctx`.
    Applies smart-reset rules for `is_searched` across new days or changed quest targets.
    """
    raw_props = get_node_props(
        session_id,
        node_id,
        scenario_key=scenario_key,
        char_name=char_name,
        props_ctx=props_ctx,
    )
    deltas: dict[str, Any] = {}
    if isinstance(props_ctx, Mapping) and isinstance(props_ctx.get("state_by_id"), Mapping):
        cached_state = props_ctx["state_by_id"].get(str(node_id or "")) or {}
        if isinstance(cached_state, Mapping) and isinstance(cached_state.get("props_state"), Mapping):
            deltas = dict(cached_state["props_state"])
    elif session_id:
        deltas = db.get_world_node_props_state(session_id, node_id)

    eff_day = current_day
    if session_id and eff_day is None:
        try:
            eff_day = int(db.get_session_time(int(session_id))[0] or 1)
        except Exception:
            eff_day = None

    eff_quest_sig = active_quest_sig
    if session_id and eff_quest_sig is None:
        cached_node_row = (
            props_ctx["node_by_id"].get(str(node_id or ""))
            if isinstance(props_ctx, Mapping) and isinstance(props_ctx.get("node_by_id"), Mapping)
            else None
        )
        eff_quest_sig = compute_node_active_quest_signature(
            int(session_id),
            str(node_id or ""),
            node_row=cached_node_row,
        )

    detailed: list[dict] = []
    for p_name in raw_props:
        info = classify_node_prop(p_name)
        slug = _slugify(p_name)
        delta = deltas.get(slug) or deltas.get(p_name) or {}
        if not isinstance(delta, dict):
            delta = {}
        merged = dict(info)
        merged["slug"] = slug
        merged["delta"] = dict(delta)

        is_searched = bool(delta.get("is_searched", False))
        if is_searched:
            searched_day = delta.get("searched_day")
            if searched_day is not None and eff_day is not None:
                try:
                    if int(eff_day) > int(searched_day):
                        is_searched = False
                except (TypeError, ValueError):
                    pass
            searched_qsig = delta.get("searched_quest_sig")
            if is_searched and searched_qsig is not None and eff_quest_sig is not None:
                if str(eff_quest_sig) != str(searched_qsig):
                    is_searched = False

        merged["is_searched"] = is_searched
        merged["is_looted"] = bool(delta.get("is_looted", False))
        merged["clues_found"] = list(delta.get("clues_found", []))
        merged["cover_active"] = bool(delta.get("cover_active", False))
        merged["disturbed"] = bool(delta.get("disturbed", False))
        for k, v in delta.items():
            if k not in merged:
                merged[k] = v
        detailed.append(merged)
    return detailed


_ANCHOR_PREP_RE = re.compile(
    r"^(?:behind|under|underneath|beneath|beside|by|near|at|on|against|inside|in|from|into)\s+(?:the\s+|a\s+|an\s+)?",
    re.IGNORECASE,
)


def resolve_actor_anchor_prop(
    focal_point: str,
    detailed_props: Optional[List[Dict[str, Any]]] = None,
    *,
    session_id: int = 0,
    node_id: str = "",
    scenario_key: str = "high_school_drama",
    char_name: str = "",
) -> Dict[str, Any]:
    """Resolves a human-readable `focal_point` or slug against room props, or classifies an ephemeral spot."""
    fp_clean = re.sub(r"[\x00-\x1f\x7f]+", " ", str(focal_point or ""))
    fp_clean = re.sub(r"\s+", " ", fp_clean.replace("[", " ").replace("]", " ")).strip()[:80].strip()
    if detailed_props is None and node_id:
        detailed_props = get_detailed_node_props(
            int(session_id or 0),
            str(node_id),
            scenario_key=scenario_key,
            char_name=char_name,
        )
    props_list = [dict(p) for p in (detailed_props or []) if isinstance(p, dict) and p.get("name")]

    if not fp_clean:
        return {
            "anchor_prop_slug": "",
            "anchor_prop_name": "",
            "matched_prop_name": "",
            "is_ephemeral": False,
            "prop_info": {},
        }

    fp_low = fp_clean.lower()
    fp_slug = _slugify(fp_clean)
    fp_stripped = _ANCHOR_PREP_RE.sub("", fp_low).strip()
    fp_stripped_slug = _slugify(fp_stripped) if fp_stripped else ""

    matched: Optional[Dict[str, Any]] = None
    for p in props_list:
        p_slug = str(p.get("slug") or _slugify(p["name"]))
        p_low = str(p["name"]).strip().lower()
        if fp_low == p_slug.lower() or fp_slug == p_slug or fp_low == p_low:
            matched = p
            break

    if matched is None and fp_stripped:
        for p in props_list:
            p_slug = str(p.get("slug") or _slugify(p["name"]))
            p_low = str(p["name"]).strip().lower()
            if fp_stripped == p_low or (fp_stripped_slug and fp_stripped_slug == p_slug):
                matched = p
                break

    if matched is None:
        best_len = 0
        for p in props_list:
            p_low = str(p["name"]).strip().lower()
            if len(p_low) >= 4 and (p_low in fp_low or (fp_stripped and fp_stripped in p_low)):
                if len(p_low) > best_len:
                    best_len = len(p_low)
                    matched = p

    if matched is not None:
        return {
            "anchor_prop_slug": str(matched.get("slug") or _slugify(matched["name"])),
            "anchor_prop_name": fp_clean,
            "matched_prop_name": str(matched["name"]),
            "is_ephemeral": False,
            "prop_info": dict(matched),
        }

    info = classify_node_prop(fp_clean)
    human_ephemeral = humanize_focal_point(
        fp_clean,
        detailed_props=props_list,
        session_id=session_id,
        node_id=node_id,
        scenario_key=scenario_key,
        char_name=char_name,
    )
    return {
        "anchor_prop_slug": "",
        "anchor_prop_name": human_ephemeral,
        "matched_prop_name": "",
        "is_ephemeral": True,
        "prop_info": info,
    }


RESERVED_STAGE_STATE_KEYS: frozenset[str] = frozenset({
    "player_anchors",
    "active_threshold_barrier",
    "pending_acoustic_investigators",
    "acoustic_warning_turn",
    "acoustic_scattered_civilians",
    "sightline_warning_turn",
    "sightline_warning_meta",
})


STEP_OUT_COVER_KEYWORDS: tuple[str, ...] = (
    "step out from",
    "step out of cover",
    "leave cover",
    "emerge from cover",
    "come out from",
    "wyjdź zza",
    "wyjdz zza",
    "keluar dari",
    "走出",
    "hervortreten von",
    "hervortreten aus",
)

TAKE_COVER_KEYWORDS: tuple[str, ...] = (
    "take cover",
    "ukryj się za",
    "ukryj sie za",
    "berlindung di sebalik",
    "躲到",
    "deckung suchen hinter",
)


def resolve_player_actor_key(
    action: Optional[dict] = None,
    *,
    session: Optional[dict] = None,
    party: Optional[list] = None,
    user_id: Any = None,
) -> str:
    """Returns a stable canonical key for a player actor inside `scene_stage_state['player_anchors']`."""
    uid = user_id
    if uid is None and isinstance(action, dict):
        uid = action.get("user_id")
        if uid is None and isinstance(action.get("char"), dict):
            uid = action["char"].get("user_id")
    if uid is None and party:
        first_p = party[0]
        p_char = first_p[0] if isinstance(first_p, (tuple, list)) and first_p else first_p
        if isinstance(p_char, dict):
            uid = p_char.get("user_id")
    if uid is None and isinstance(session, dict):
        uid = session.get("user_id") or session.get("host_user_id")
    if uid is not None:
        try:
            return f"user_{int(uid)}"
        except (TypeError, ValueError):
            pass
    char_name = ""
    if isinstance(action, dict) and isinstance(action.get("char"), dict):
        char_name = str(action["char"].get("name") or "").strip().lower()
    if not char_name and isinstance(session, dict):
        char_name = str(session.get("character_name") or "").strip().lower()
    if char_name:
        return f"char_{re.sub(r'[^a-z0-9]+', '_', char_name).strip('_') or 'player'}"
    return "player"


def get_player_anchor_record(
    session: Optional[dict],
    *,
    user_id: Any = None,
    actor_key: Optional[str] = None,
    char_name: str = "",
) -> dict[str, Any]:
    """Reads a player's normalized anchor record from `scene_stage_state['player_anchors']` with `focal_point` fallback."""
    if not isinstance(session, dict):
        return {"focal_point": "", "anchor_prop_slug": "", "cover_active": False}
    st_map = session.get("scene_stage_state") if isinstance(session.get("scene_stage_state"), dict) else {}
    p_anchors = st_map.get("player_anchors") if isinstance(st_map.get("player_anchors"), dict) else {}

    cand_keys: list[str] = []
    strong_keys: list[str] = []
    if actor_key:
        strong_keys.append(str(actor_key))
    if user_id is not None:
        try:
            strong_keys.append(f"user_{int(user_id)}")
            strong_keys.append(str(int(user_id)))
        except (TypeError, ValueError):
            strong_keys.append(str(user_id))
    cand_keys.extend(strong_keys)
    clean_char_name = str(char_name or "").strip()
    if clean_char_name:
        cand_keys.append(f"char_{re.sub(r'[^a-z0-9]+', '_', clean_char_name.lower()).strip('_')}")

    turn_order = session.get("turn_order")
    is_coop = (isinstance(turn_order, (list, tuple, set)) and len(turn_order) > 1) or len(p_anchors) > 1
    char_isolated = bool(clean_char_name) and is_coop and not strong_keys

    if not strong_keys and not char_isolated:
        # Only fall back to the session's own/host actor when the caller did not name a specific player,
        # so co-op players never inherit another player's anchor or cover state.
        for sess_uid in (session.get("user_id"), session.get("host_user_id")):
            if sess_uid is None:
                continue
            try:
                cand_keys.append(f"user_{int(sess_uid)}")
            except (TypeError, ValueError):
                pass
    if not (strong_keys or char_isolated) or not p_anchors:
        cand_keys.append("player")

    rec: Optional[dict] = None
    for ck in cand_keys:
        if ck in p_anchors and isinstance(p_anchors[ck], dict):
            rec = p_anchors[ck]
            break
    if rec is None and clean_char_name:
        char_low = clean_char_name.lower()
        for a_val in p_anchors.values():
            if isinstance(a_val, dict) and str(a_val.get("char_name") or "").strip().lower() == char_low:
                rec = a_val
                break
        if rec is None and char_isolated and p_anchors:
            if str(session.get("character_name") or "").strip().lower() == char_low:
                for sess_uid in (session.get("user_id"), session.get("host_user_id")):
                    if sess_uid is None:
                        continue
                    try:
                        cand_rec = p_anchors.get(f"user_{int(sess_uid)}")
                    except (TypeError, ValueError):
                        cand_rec = None
                    if isinstance(cand_rec, dict):
                        rec = cand_rec
                        break
            if rec is None and hasattr(db, "get_character"):
                sess_id_raw = session.get("id")
                sess_id = int(sess_id_raw) if str(sess_id_raw or "").strip().isdigit() else None
                for ak, a_val in p_anchors.items():
                    if not isinstance(a_val, dict) or not str(ak).startswith("user_"):
                        continue
                    try:
                        cand_uid = int(str(ak)[5:])
                        c_row = (
                            db.get_character(cand_uid, session_id=sess_id)
                            if sess_id is not None
                            else db.get_character(cand_uid)
                        )
                    except Exception:
                        c_row = None
                    if isinstance(c_row, dict) and str(c_row.get("name") or "").strip().lower() == char_low:
                        rec = a_val
                        break
    if rec is None and len(p_anchors) == 1:
        only_key, only_val = next(iter(p_anchors.items()))
        only_k_str = str(only_key)
        is_foreign_key = (bool(strong_keys) or char_isolated) and (
            (only_k_str.startswith("user_") and only_k_str not in strong_keys)
            or (only_k_str.startswith("char_") and only_k_str not in cand_keys)
            or (only_k_str == "player" and is_coop)
        )
        if isinstance(only_val, dict) and not is_foreign_key:
            rec = only_val

    _scen_anchor = str(session.get("scenario") or "")
    _nid_anchor = str(session.get("current_node_id") or "")
    _sid_anchor = int(session["id"]) if str(session.get("id") or "").strip().isdigit() else 0

    if isinstance(rec, dict):
        raw_fp_rec = str(rec.get("focal_point") or "") if "focal_point" in rec else str(session.get("focal_point") or "")
        return {
            "focal_point": humanize_focal_point(
                raw_fp_rec,
                session_id=_sid_anchor,
                node_id=_nid_anchor,
                scenario_key=_scen_anchor,
                char_name=clean_char_name or str(rec.get("char_name") or "").strip(),
            ),
            "anchor_prop_slug": str(rec.get("anchor_prop_slug") or ""),
            "cover_active": bool(rec.get("cover_active", False)),
        }
    if (strong_keys or char_isolated) and p_anchors:
        return {"focal_point": "", "anchor_prop_slug": "", "cover_active": False}
    return {
        "focal_point": humanize_focal_point(
            str(session.get("focal_point") or ""),
            session_id=_sid_anchor,
            node_id=_nid_anchor,
            scenario_key=_scen_anchor,
            char_name=clean_char_name,
        ),
        "anchor_prop_slug": "",
        "cover_active": False,
    }




