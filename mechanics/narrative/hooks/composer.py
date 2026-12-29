"""Top-level Living Starting Hooks composer orchestrating Turn-0 hydration inside one UnitOfWork."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict
from typing import Any

import db
from content import scenario_data
from content.module_proxy import call_with_supported_kwargs
from mechanics.characters.rosters.origin_mode import is_child_player_profile
from mechanics.narrative.hooks.cast_binder import bind_hook_cast
from mechanics.narrative.hooks.personalizer import (
    classify_build_angle,
    collect_live_world_threads,
    sanitize_opening_visual_cues,
    sync_initial_holding,
)
from mechanics.narrative.hooks.prop_builder import grant_hook_starting_prop
from mechanics.narrative.hooks.schema import (
    SPOILER_HOOK_KEYS,
    HookCastBinding,
    HookPropResult,
    HookTacticalResult,
    HydratedOpeningHook,
    extract_hook_feature_badges,
    normalize_hook_blueprint,
)
from mechanics.narrative.hooks.social_seeder import seed_hook_social_state
from mechanics.narrative.hooks.tactical_seeder import seed_hook_tactical_state
from mechanics.world.calendar.constants import (
    get_weather_period_for_minute,
    normalize_season_length,
    parse_calendar_state,
)
from mechanics.world.calendar.weather_engine import resolve_current_weather
from mechanics.world.locations import (
    ensure_session_locations_seeded,
    format_node_hierarchy,
    is_hub_location,
    parse_location_chain,
)

_HYDRATION_MARKER_KEY = "opening_hook_hydration_v1"
_ORIGIN_META_KEY = "origin_hook_meta"


def _coerce_positive_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return None
    return val if val > 0 else None


def _coerce_int(raw: Any, default: int = 0) -> int:
    if isinstance(raw, bool) or raw is None:
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _extract_party_lead(party: Sequence[Any]) -> tuple[dict[str, Any] | None, int | None]:
    if not party:
        return None, None
    first = party[0]
    if isinstance(first, (tuple, list)):
        if len(first) >= 1 and isinstance(first[0], Mapping):
            lead = dict(first[0])
            uid = _coerce_positive_int(lead.get("user_id"))
            if uid is None and len(first) >= 2:
                uid = _coerce_positive_int(first[1])
            return lead, uid
        if len(first) >= 2 and isinstance(first[1], Mapping):
            return dict(first[1]), _coerce_positive_int(first[0])
        return None, None
    if isinstance(first, Mapping):
        lead = dict(first)
        return lead, _coerce_positive_int(lead.get("user_id"))
    return None, None


def _resolve_is_child_authoritative(
    session: Mapping[str, Any],
    party_lead: Mapping[str, Any] | None,
    *,
    is_child: bool,
    session_id: int | None,
) -> bool:
    if is_child:
        return True
    if is_child_player_profile(session, party_lead):
        return True
    if session_id is not None:
        char_row: dict[str, Any] | None = None
        char_id = _coerce_positive_int(session.get("character_id"))
        if char_id is not None:
            raw_char = db.get_character_by_id(char_id)
            if isinstance(raw_char, Mapping):
                char_row = dict(raw_char)
        else:
            host_uid = _coerce_positive_int(session.get("host_user_id"))
            if host_uid is not None:
                raw_char = db.get_character(host_uid, session_id=session_id)
                if isinstance(raw_char, Mapping):
                    char_row = dict(raw_char)
        if char_row is not None and is_child_player_profile(session, char_row):
            return True
    return False


def _sync_hook_text_fields(hook_dict: dict[str, Any]) -> None:
    hook_val = str(hook_dict.get("hook") or "").strip()
    hook_text_val = str(hook_dict.get("hook_text") or "").strip()
    if hook_val and not hook_text_val:
        hook_dict["hook_text"] = hook_val
    elif hook_text_val and not hook_val:
        hook_dict["hook"] = hook_text_val
    hid = str(hook_dict.get("id") or hook_dict.get("hook_id") or "").strip()
    hook_dict["id"] = hid
    hook_dict["hook_id"] = hid


def _build_origin_hook_meta(hook_ctx: Mapping[str, Any], *, scenario_key: str, start_min: int) -> dict[str, Any]:
    hook_id = str(hook_ctx.get("id") or hook_ctx.get("hook_id") or "").strip()
    is_non_combat = bool(scenario_key) and bool(scenario_data.is_non_combat_scenario(scenario_key))
    meta: dict[str, Any] = {
        "hook_id": hook_id,
        "title": str(hook_ctx.get("title") or "").strip(),
        "teaser": str(hook_ctx.get("teaser") or "").strip(),
        "archetype": str(hook_ctx.get("archetype") or "hub_launchpad").strip().lower(),
        "preview_location": str(hook_ctx.get("preview_location") or "").strip(),
        "starting_minute": start_min,
        "mature_only": bool(hook_ctx.get("mature_only")),
        "badges": extract_hook_feature_badges(
            hook_ctx,
            scenario_key=scenario_key,
            is_non_combat=is_non_combat,
        ),
        "is_explicit_hook": bool(hook_ctx.get("is_explicit_hook")),
    }
    return {k: v for k, v in meta.items() if k not in SPOILER_HOOK_KEYS}


def is_hook_node_hidden_or_off_primary_realm(session_id: int, node_id: Any) -> bool:
    """Return True when `node_id` sits inside a hidden node or hidden/non-primary realm."""
    sid = int(session_id or 0)
    nid = str(node_id or "").strip()
    if sid <= 0 or not nid:
        return False
    try:
        from mechanics.world.locations.realms import (
            get_node_realm_id_in_memory,
            get_primary_realm_in_memory,
            is_node_or_realm_hidden_in_memory,
        )

        nodes = db.get_session_world_nodes(sid) or []
        if not nodes:
            return False
        nodes_by_id = {
            str(n.get("node_id") or "").strip(): n
            for n in nodes
            if isinstance(n, Mapping) and n.get("node_id")
        }
        if nid not in nodes_by_id:
            return False
        if is_node_or_realm_hidden_in_memory(nid, nodes_by_id):
            return True
        prim = get_primary_realm_in_memory(nodes_by_id)
        if prim and prim.get("node_id"):
            prim_id = str(prim["node_id"]).strip()
            node_realm_id = get_node_realm_id_in_memory(nid, nodes_by_id)
            if node_realm_id and node_realm_id != prim_id:
                return True
        return False
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return False


def resolve_hook_location_node_tuple(
    session_id: int,
    location_node_id: str,
) -> tuple[str, str, str, str] | None:
    """Resolve an exact `location_node_id` in `world_nodes` into `(zone, primary, sub, full_hierarchy)`."""
    sid = _coerce_positive_int(session_id)
    nid = str(location_node_id or "").strip()
    if sid is None or not nid:
        return None
    nodes = db.get_session_world_nodes(sid) or []
    if not any(isinstance(n, Mapping) and str(n.get("node_id") or "").strip() == nid for n in nodes):
        return None
    full_hierarchy = str(format_node_hierarchy(sid, nid) or "").strip()
    if not full_hierarchy:
        return None
    parts = parse_location_chain(full_hierarchy)
    if not parts:
        return None
    if len(parts) >= 3:
        zone, primary, sub = parts[0], parts[1], parts[-1]
    elif len(parts) == 2:
        zone, primary, sub = parts[0], parts[1], parts[1]
    else:
        zone = primary = sub = parts[0]
    return (zone, primary, sub, full_hierarchy)


def _pick_fallback_world_node(
    nodes: Sequence[Mapping[str, Any]],
    *,
    archetype: str,
    suggested_location: str,
) -> str:
    valid_nodes = [
        n for n in nodes if isinstance(n, Mapping) and str(n.get("node_id") or "").strip()
    ]
    if not valid_nodes:
        return ""

    hint_parts = [p.lower() for p in parse_location_chain(suggested_location) if p]
    leaf_hint = hint_parts[-1] if hint_parts else ""
    if leaf_hint:
        for node in valid_nodes:
            if int(node.get("is_hidden") or 0) == 1 or int(node.get("is_dynamic") or 0) == 1:
                continue
            n_name = str(node.get("name") or "").strip().lower()
            if n_name == leaf_hint:
                return str(node["node_id"]).strip()

    visible = [
        n for n in valid_nodes
        if int(n.get("is_hidden") or 0) == 0 and int(n.get("is_dynamic") or 0) == 0
    ]
    pool = visible or valid_nodes
    rooms = [n for n in pool if str(n.get("node_type") or "").upper() == "ROOM"]
    if rooms:
        if archetype == "hub_launchpad":
            for r in rooms:
                if is_hub_location(str(r.get("name") or "")):
                    return str(r["node_id"]).strip()
        return str(rooms[0]["node_id"]).strip()
    return str(pool[0]["node_id"]).strip()


def _resolve_valid_hook_location(
    session_id: int | None,
    hook_ctx: Mapping[str, Any],
    *,
    scenario_key: str,
    char_name: str = "",
    ensure_seeded: bool = True,
) -> tuple[str, str, str]:
    """Return `(resolved_node_id, resolved_location_str, space_role)` guaranteed valid when nodes exist."""
    suggested = str(hook_ctx.get("suggested_location") or "").strip()
    cand_node_id = str(hook_ctx.get("location_node_id") or "").strip()
    if session_id is None:
        return cand_node_id, suggested, ""

    nodes = db.get_session_world_nodes(session_id) or []
    if not nodes and ensure_seeded:
        ensure_session_locations_seeded(session_id, scenario_key, char_name=char_name)
        nodes = db.get_session_world_nodes(session_id) or []

    resolved_nid = ""
    resolved_loc = suggested
    if cand_node_id:
        loc_tuple = resolve_hook_location_node_tuple(session_id, cand_node_id)
        if loc_tuple is not None:
            resolved_nid = cand_node_id
            resolved_loc = loc_tuple[3]

    if not resolved_nid and nodes:
        fallback_nid = _pick_fallback_world_node(
            nodes,
            archetype=str(hook_ctx.get("archetype") or "hub_launchpad").strip().lower(),
            suggested_location=suggested,
        )
        if fallback_nid:
            loc_tuple = resolve_hook_location_node_tuple(session_id, fallback_nid)
            if loc_tuple is not None:
                resolved_nid = fallback_nid
                resolved_loc = loc_tuple[3]

    space_role = ""
    if resolved_nid:
        for node in nodes:
            if isinstance(node, Mapping) and str(node.get("node_id") or "").strip() == resolved_nid:
                space_role = str(node.get("space_role") or "").strip().lower()
                break
    return resolved_nid, resolved_loc, space_role


def _apply_weather_bias_to_calendar_state(
    session: Mapping[str, Any],
    hook_ctx: Mapping[str, Any],
    *,
    start_min: int,
) -> dict[str, Any] | None:
    raw_bias = hook_ctx.get("weather_bias")
    if not isinstance(raw_bias, Mapping):
        return None
    arch = str(raw_bias.get("archetype") or raw_bias.get("type") or "").strip().lower()
    if not arch:
        return None

    cal_state = parse_calendar_state(session.get("calendar_state") or session.get("calendar_state_json"))
    cal_state["weather_override"] = {
        "archetype": arch,
        "expires_day": 1,
        "expires_period": get_weather_period_for_minute(start_min),
        "source": "starting_hook",
    }
    return cal_state


def _get_existing_hydration_marker(
    session: Mapping[str, Any],
    *,
    session_id: int | None,
    persist_db: bool,
) -> dict[str, Any] | None:
    extra = session.get("extra") if isinstance(session.get("extra"), Mapping) else {}
    for candidate in (extra.get(_HYDRATION_MARKER_KEY), session.get(_HYDRATION_MARKER_KEY)):
        if isinstance(candidate, Mapping):
            return dict(candidate)
    if persist_db and session_id is not None:
        meta = db.get_session_meta(session_id)
        if isinstance(meta, Mapping) and isinstance(meta.get(_HYDRATION_MARKER_KEY), Mapping):
            return dict(meta[_HYDRATION_MARKER_KEY])
    return None


def _rehydrate_from_marker(hook_id: str, marker: Mapping[str, Any]) -> HydratedOpeningHook:
    raw_bindings = marker.get("cast_bindings") or ()
    cast_bindings = [
        HookCastBinding(**dict(b)) for b in raw_bindings if isinstance(b, Mapping)
    ]
    raw_props = marker.get("prop_results") or ()
    prop_results = [
        HookPropResult(**dict(p)) for p in raw_props if isinstance(p, Mapping)
    ]
    raw_tac = marker.get("tactical")
    tactical = HookTacticalResult(**dict(raw_tac)) if isinstance(raw_tac, Mapping) else HookTacticalResult()
    return HydratedOpeningHook(
        hook_id=hook_id,
        origin_hook_meta=dict(marker.get(_ORIGIN_META_KEY) or {}),
        cast_bindings=cast_bindings,
        prop_results=prop_results,
        tactical=tactical,
        social_summary=dict(marker.get("social_summary") or {}),
        live_threads=dict(marker.get("live_threads") or {}),
        initial_physical_state=dict(marker.get("initial_physical_state") or {}),
        build_angle=str(marker.get("build_angle") or "social"),
        sanitized_visual_cues=str(marker.get("sanitized_visual_cues") or ""),
        from_idempotency_cache=True,
    )


def _mirror_session_extra(session: dict[str, Any], patch: Mapping[str, Any]) -> None:
    extra_dict = session.get("extra")
    if not isinstance(extra_dict, dict):
        extra_dict = {}
        session["extra"] = extra_dict
    for k, v in patch.items():
        extra_dict[k] = v
        session[k] = v


def resolve_and_lock_opening_hook(
    session: dict[str, Any],
    *,
    scenario_key: str,
    char_name: str = "",
    faction_key: str | None = None,
    hook_id: str | None = None,
    is_child: bool = False,
    persist_db: bool = True,
) -> dict[str, Any]:
    """Select, normalize, validate map node/weather override, and persist non-spoiler hook metadata."""
    session_id = _coerce_positive_int(session.get("id")) if isinstance(session, Mapping) else None
    eff_scen = str(scenario_key or session.get("scenario") or "fantasy").strip()
    eff_is_child = _resolve_is_child_authoritative(session, None, is_child=is_child, session_id=session_id)

    raw_hook = call_with_supported_kwargs(
        scenario_data.get_dynamic_starting_hook,
        eff_scen,
        session_id=session_id or 0,
        char_name=char_name,
        faction_key=faction_key,
        preferred_location=session.get("current_location") if isinstance(session, Mapping) else None,
        hook_id=hook_id,
        is_child=eff_is_child,
    )
    hook_ctx = normalize_hook_blueprint(raw_hook if isinstance(raw_hook, Mapping) else {})
    _sync_hook_text_fields(hook_ctx)

    if session_id is not None and not hook_ctx.get("is_explicit_hook"):
        cand_nid_guard = str(hook_ctx.get("location_node_id") or "").strip()
        if cand_nid_guard and is_hook_node_hidden_or_off_primary_realm(session_id, cand_nid_guard):
            rejected_hid = hook_ctx["id"]
            for alt_h in (scenario_data.list_starting_hooks(eff_scen, faction_key=faction_key, is_child=eff_is_child) or []):
                alt_id = str((alt_h or {}).get("id") or "").strip()
                if not alt_id or alt_id == rejected_hid:
                    continue
                alt_raw = call_with_supported_kwargs(
                    scenario_data.get_dynamic_starting_hook,
                    eff_scen,
                    session_id=session_id,
                    char_name=char_name,
                    faction_key=faction_key,
                    hook_id=alt_id,
                    is_child=eff_is_child,
                )
                alt_ctx = normalize_hook_blueprint(alt_raw if isinstance(alt_raw, Mapping) else {})
                _sync_hook_text_fields(alt_ctx)
                alt_nid = str(alt_ctx.get("location_node_id") or "").strip()
                if not alt_nid or not is_hook_node_hidden_or_off_primary_realm(session_id, alt_nid):
                    alt_ctx["is_explicit_hook"] = False
                    hook_ctx = alt_ctx
                    break

    if eff_is_child and hook_ctx.get("mature_only"):
        rejected_id = hook_ctx["id"]
        tried_ids: set[str] = {rejected_id} if rejected_id else set()
        candidates = [
            h
            for h in (scenario_data.list_starting_hooks(eff_scen, faction_key=faction_key) or [])
            if isinstance(h, Mapping)
            and not h.get("mature_only")
            and "mature" not in [str(b).strip().lower() for b in (h.get("feature_badges") or ())]
        ]
        safe_fallback: dict[str, Any] | None = None
        for cand in candidates:
            cand_id = str(cand.get("id") or "").strip()
            if not cand_id or cand_id in tried_ids:
                continue
            tried_ids.add(cand_id)
            raw_cand = call_with_supported_kwargs(
                scenario_data.get_dynamic_starting_hook,
                eff_scen,
                session_id=session_id or 0,
                char_name=char_name,
                faction_key=faction_key,
                hook_id=cand_id,
                is_child=eff_is_child,
            )
            cand_ctx = normalize_hook_blueprint(raw_cand if isinstance(raw_cand, Mapping) else {})
            _sync_hook_text_fields(cand_ctx)
            if not cand_ctx.get("mature_only"):
                safe_fallback = cand_ctx
                break
        if safe_fallback is not None:
            hook_ctx = safe_fallback
        else:
            hook_ctx = normalize_hook_blueprint(
                {
                    "id": "",
                    "hook_id": "",
                    "title": "",
                    "teaser": "",
                    "archetype": "hub_launchpad",
                    "hook": "",
                    "hook_text": "",
                    "suggested_location": "",
                    "preview_location": "",
                    "directive": "Open Hub Exploration: Keep the opening scene age-appropriate and grounded in the current surroundings.",
                    "starting_minute": 480,
                    "mature_only": False,
                    "is_explicit_hook": False,
                    "social_seeds": None,
                    "tactical_setup": None,
                    "starting_prop": None,
                    "cast_slots": [],
                    "scheduled_roles": [],
                    "codex_seed": None,
                    "visual_cues": "",
                }
            )
            _sync_hook_text_fields(hook_ctx)

    start_min = _coerce_int(hook_ctx.get("starting_minute"), 480) % 1440
    hook_ctx["starting_minute"] = start_min

    resolved_nid, resolved_loc, _ = _resolve_valid_hook_location(
        session_id,
        hook_ctx,
        scenario_key=eff_scen,
        char_name=char_name,
        ensure_seeded=persist_db,
    )
    if resolved_nid:
        hook_ctx["location_node_id"] = resolved_nid
    if resolved_loc:
        hook_ctx["suggested_location"] = resolved_loc

    updated_cal = _apply_weather_bias_to_calendar_state(session, hook_ctx, start_min=start_min)
    origin_meta = _build_origin_hook_meta(hook_ctx, scenario_key=eff_scen, start_min=start_min)
    hook_ctx[_ORIGIN_META_KEY] = origin_meta

    if isinstance(session, dict):
        session["current_minute"] = start_min
        if resolved_nid:
            session["current_node_id"] = resolved_nid
        if resolved_loc:
            session["current_location"] = resolved_loc
        if updated_cal is not None:
            session["calendar_state"] = updated_cal
        extra_patch: dict[str, Any] = {_ORIGIN_META_KEY: origin_meta}
        if hook_ctx["id"]:
            extra_patch["selected_starting_hook_id"] = hook_ctx["id"]
        _mirror_session_extra(session, extra_patch)

        if persist_db and session_id is not None:
            update_kwargs: dict[str, Any] = {
                "current_minute": start_min,
                "extra": extra_patch,
            }
            if resolved_nid:
                update_kwargs["current_node_id"] = resolved_nid
            if resolved_loc:
                update_kwargs["current_location"] = resolved_loc
            if updated_cal is not None:
                update_kwargs["calendar_state"] = updated_cal
            with db.UnitOfWork():
                db.update_session(session_id, **update_kwargs)

    return hook_ctx


def hydrate_opening_hook(
    session: dict[str, Any],
    party: Sequence[Any],
    hook_ctx: Mapping[str, Any],
    *,
    is_child: bool = False,
    persist_db: bool = True,
) -> HydratedOpeningHook:
    """Hydrate a resolved starting hook blueprint into Turn-0 session state in one `UnitOfWork`."""
    eff_hook = normalize_hook_blueprint(hook_ctx if isinstance(hook_ctx, Mapping) else {})
    _sync_hook_text_fields(eff_hook)
    hook_id = eff_hook["id"]
    session_id = _coerce_positive_int(session.get("id")) if isinstance(session, Mapping) else None
    eff_scen = str(session.get("scenario") or eff_hook.get("scenario") or "fantasy").strip()

    existing_marker = _get_existing_hydration_marker(session, session_id=session_id, persist_db=persist_db)
    if existing_marker is not None and hook_id and str(existing_marker.get("hook_id") or "").strip() == hook_id:
        return _rehydrate_from_marker(hook_id, existing_marker)

    party_lead, _ = _extract_party_lead(party)
    char_name = str((party_lead or {}).get("name") or "").strip()
    eff_is_child = _resolve_is_child_authoritative(session, party_lead, is_child=is_child, session_id=session_id)
    current_day = max(1, _coerce_int(session.get("current_day"), 1))
    start_min = _coerce_int(eff_hook.get("starting_minute"), _coerce_int(session.get("current_minute"), 480)) % 1440

    def _run_hydration() -> HydratedOpeningHook:
        resolved_nid, resolved_loc, space_role = _resolve_valid_hook_location(
            session_id,
            eff_hook,
            scenario_key=eff_scen,
            char_name=char_name,
            ensure_seeded=persist_db,
        )
        if resolved_nid:
            eff_hook["location_node_id"] = resolved_nid
            session["current_node_id"] = resolved_nid
        if resolved_loc:
            eff_hook["suggested_location"] = resolved_loc
            session["current_location"] = resolved_loc
        session["current_minute"] = start_min

        updated_cal = _apply_weather_bias_to_calendar_state(session, eff_hook, start_min=start_min)
        if updated_cal is not None:
            session["calendar_state"] = updated_cal

        cal_for_weather = parse_calendar_state(session.get("calendar_state") or session.get("calendar_state_json"))
        weather_ctx = resolve_current_weather(
            session_id or 0,
            current_day,
            start_min,
            season_length=normalize_season_length(session.get("season_length")),
            calendar_state=cal_for_weather,
            scenario_key=eff_scen,
            is_indoor=bool(session.get("is_indoor")),
            include_forecast=False,
        )
        time_phase = get_weather_period_for_minute(start_min)
        build_angle = classify_build_angle(party_lead)
        synced_phys = sync_initial_holding(eff_hook.get("initial_physical_state") or {}, party_lead, eff_hook)
        sanitized_cues = sanitize_opening_visual_cues(
            eff_hook.get("visual_cues") or "",
            weather_ctx=weather_ctx,
            time_phase=time_phase,
            space_role=space_role,
            party_lead=party_lead,
        )
        live_threads = collect_live_world_threads(
            session,
            party_lead,
            current_day=current_day,
            current_minute=start_min,
            scen_key=eff_scen,
        )

        prop_results: list[HookPropResult] = []
        cast_bindings: list[HookCastBinding] = []
        social_summary: dict[str, Any] = {}
        tactical = HookTacticalResult(mode="none")
        if persist_db:
            prop_results = grant_hook_starting_prop(session, party, eff_hook, scen_key=eff_scen)
            cast_bindings = bind_hook_cast(session, eff_hook, location=resolved_loc or str(session.get("current_location") or ""), scen_key=eff_scen)
            social_summary = seed_hook_social_state(
                session,
                eff_hook,
                cast_bindings,
                is_child=eff_is_child,
                scen_key=eff_scen,
                current_day=current_day,
                current_minute=start_min,
                live_threads=live_threads,
            )
            tactical = seed_hook_tactical_state(session, party, eff_hook, scen_key=eff_scen)

        origin_meta = _build_origin_hook_meta(eff_hook, scenario_key=eff_scen, start_min=start_min)
        if persist_db:
            marker: dict[str, Any] = {
                "version": 1,
                "hook_id": hook_id,
                _ORIGIN_META_KEY: origin_meta,
                "cast_bindings": [asdict(b) for b in cast_bindings],
                "prop_results": [asdict(p) for p in prop_results],
                "tactical": asdict(tactical),
                "social_summary": dict(social_summary),
                "live_threads": dict(live_threads),
                "initial_physical_state": dict(synced_phys),
                "build_angle": build_angle,
                "sanitized_visual_cues": sanitized_cues,
                "threat_clock_delta_pending": int(tactical.threat_clock_delta_pending or 0),
            }
            extra_patch: dict[str, Any] = {
                _ORIGIN_META_KEY: origin_meta,
                _HYDRATION_MARKER_KEY: marker,
                "threat_clock_delta_pending": int(tactical.threat_clock_delta_pending or 0),
            }
            if hook_id:
                extra_patch["selected_starting_hook_id"] = hook_id
            _mirror_session_extra(session, extra_patch)

            if session_id is not None:
                update_kwargs: dict[str, Any] = {
                    "current_minute": start_min,
                    "extra": extra_patch,
                }
                if resolved_nid:
                    update_kwargs["current_node_id"] = resolved_nid
                if resolved_loc:
                    update_kwargs["current_location"] = resolved_loc
                if updated_cal is not None:
                    update_kwargs["calendar_state"] = updated_cal
                db.update_session(session_id, **update_kwargs)

        return HydratedOpeningHook(
            hook_id=hook_id,
            origin_hook_meta=origin_meta,
            cast_bindings=cast_bindings,
            prop_results=prop_results,
            tactical=tactical,
            social_summary=social_summary,
            live_threads=live_threads,
            initial_physical_state=synced_phys,
            build_angle=build_angle,
            sanitized_visual_cues=sanitized_cues,
            from_idempotency_cache=False,
        )

    if persist_db and session_id is not None:
        with db.UnitOfWork():
            return _run_hydration()
    return _run_hydration()


__all__ = [
    "hydrate_opening_hook",
    "is_hook_node_hidden_or_off_primary_realm",
    "resolve_and_lock_opening_hook",
    "resolve_hook_location_node_tuple",
]
