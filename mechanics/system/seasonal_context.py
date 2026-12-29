"""DB-aware seasonal mechanics, thermal comfort, duo umbrella, and outdoor wetness bridge."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

import db
from content import scenario_data
from content.data_paths import load_seasonal_mechanics_catalog
from mechanics.characters.physical_state import (
    canonical_actor_key,
    find_player_actor_key,
    match_actor_key,
)
from mechanics.characters.rosters.origin_mode import is_child_player_profile
from mechanics.characters.rosters.roster_tags import is_child_record
from mechanics.world.calendar import (
    DEFAULT_SEASONAL_INTENSITY,
    SPIRIT_REALM_ID,
    evaluate_actor_thermal_comfort,
    evaluate_duo_umbrella_sharing,
    inspect_actor_weather_readiness,
    is_scene_sheltered_or_indoor,
    normalize_season_length,
    normalize_seasonal_intensity,
    parse_calendar_state,
    resolve_active_condition_chips,
    resolve_calendar_date,
    resolve_combat_weather_modifiers,
    resolve_current_weather,
    resolve_outdoor_travel_weather_delay,
    resolve_overlay_profile,
    resolve_stealth_weather_modifiers,
)
from mechanics.world.calendar.seasonal_modifiers import sanitize_seasonal_prose


def _detect_stasis_flags(sess: Mapping[str, Any]) -> bool:
    rh = sess.get("realm_hud")
    if isinstance(rh, Mapping):
        ts = rh.get("time_scale", 1.0)
        try:
            if float(1.0 if ts is None else ts) <= 0.0:
                return True
        except (TypeError, ValueError):
            pass
        if str(rh.get("realm_id") or "") == SPIRIT_REALM_ID:
            return True
    cal = sess.get("calendar")
    if isinstance(cal, Mapping) and cal.get("is_temporal_stasis"):
        return True
    return str(sess.get("active_realm_id") or "") == SPIRIT_REALM_ID


def _resolve_session_intensity_value(
    sess: Mapping[str, Any],
    cal_state: Mapping[str, Any],
    *,
    user_id: Optional[int] = None,
) -> str:
    raw = cal_state.get("seasonal_mechanics_intensity")
    if raw is None or not str(raw).strip():
        raw = sess.get("seasonal_mechanics_intensity")
    if (raw is None or not str(raw).strip()) and (user_id or sess.get("host_user_id")):
        lookup_uid = int(sess.get("host_user_id") or user_id or 0)
        if lookup_uid > 0:
            try:
                u_cfg = db.get_settings(lookup_uid)
                raw = (u_cfg or {}).get("seasonal_mechanics_intensity")
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                raw = None
    return normalize_seasonal_intensity(raw or DEFAULT_SEASONAL_INTENSITY)


def _resolve_realm_and_stasis(
    sid: int,
    sess: Mapping[str, Any],
    *,
    nodes: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Tuple[str, Optional[Mapping[str, Any]], bool]:
    stasis = _detect_stasis_flags(sess)
    explicit_nid = str(sess.get("current_node_id") or "").strip()
    curr_node = sess.get("current_world_node") if isinstance(sess.get("current_world_node"), Mapping) else None
    realm_id = str(sess.get("active_realm_id") or "").strip()
    rh = sess.get("realm_hud")
    if isinstance(rh, Mapping):
        if not realm_id:
            realm_id = str(rh.get("realm_id") or "").strip()
        try:
            rh_ts = rh.get("time_scale", 1.0)
            if rh_ts is not None and float(rh_ts) <= 0.0:
                stasis = True
        except (TypeError, ValueError):
            pass
    if curr_node is not None and explicit_nid and str(curr_node.get("node_id") or "").strip() != explicit_nid:
        # Discard pre-travel world node / realm when outcome already moved current_node_id.
        curr_node = None
        realm_id = ""
        if not explicit_nid.startswith("node_realm"):
            # Re-derive realm when traveling across nodes without relying on stale realm_hud
            realm_id = str(sess.get("active_realm_id") or "").strip()
    nid = explicit_nid or str((curr_node or {}).get("node_id") or "").strip()
    if sid and nid and (not realm_id or curr_node is None):
        try:
            from mechanics.world.locations.realms import (
                get_node_realm,
                get_node_realm_in_memory,
                get_realm_rules,
            )

            nodes_by_id: Optional[Dict[str, Mapping[str, Any]]] = None
            if nodes:
                nodes_by_id = {
                    str(n.get("node_id") or "").strip(): n
                    for n in nodes
                    if isinstance(n, Mapping) and str(n.get("node_id") or "").strip()
                }
            elif not realm_id:
                fetched_nodes = db.get_session_world_nodes(sid) or []
                nodes_by_id = {
                    str(n.get("node_id") or "").strip(): n
                    for n in fetched_nodes
                    if isinstance(n, Mapping) and str(n.get("node_id") or "").strip()
                }
            if curr_node is None and nodes_by_id:
                curr_node = nodes_by_id.get(nid)
            if curr_node is None:
                curr_node = db.get_world_node(sid, nid)
            if nodes_by_id is not None:
                r_node = get_node_realm_in_memory(nid, nodes_by_id) if nid in nodes_by_id else None
            else:
                r_node = get_node_realm(sid, nid)
            if not realm_id:
                realm_id = str(
                    (r_node or {}).get("realm_id")
                    or (r_node or {}).get("node_id")
                    or ""
                ).strip()
            if r_node is not None:
                _r_ts = get_realm_rules(r_node).get("time_scale", 1.0)
                if _r_ts is not None and float(_r_ts) <= 0.0:
                    stasis = True
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
    if realm_id == SPIRIT_REALM_ID:
        stasis = True
    return realm_id, curr_node, stasis


def _resolve_site_domain_amps_readonly(
    sid: int,
    sess: Mapping[str, Any],
    scen_key: str,
    curr_node: Optional[Mapping[str, Any]],
    nodes: Optional[Sequence[Mapping[str, Any]]],
    *,
    site_id: str = "",
    site_ambient_amps: Optional[Mapping[str, Any]] = None,
) -> Tuple[str, Dict[str, Any]]:
    eff_site_id = str(site_id or "").strip()
    eff_amps = dict(site_ambient_amps) if isinstance(site_ambient_amps, Mapping) else {}
    if eff_site_id and eff_amps:
        return eff_site_id, eff_amps

    dom_cached = sess.get("_active_anomalous_domain")
    if isinstance(dom_cached, Mapping) and dom_cached.get("active"):
        if not eff_site_id:
            eff_site_id = str(dom_cached.get("site_id") or "").strip()
        if not eff_amps:
            amb = dom_cached.get("ambient_modifiers")
            if isinstance(amb, Mapping) and isinstance(amb.get("elemental_amp"), Mapping):
                eff_amps = dict(amb["elemental_amp"])
        return eff_site_id, eff_amps

    if not (
        scenario_data.is_anomalous_incursions_scenario(scen_key)
        or scenario_data.is_anomalous_high_school_scenario(scen_key)
    ):
        return eff_site_id, eff_amps

    try:
        from mechanics.world.anomalies.sites.catalog import (
            get_hq_membership_mode,
            is_site_dormant_by_schedule,
            resolve_anomalous_site,
        )
        from mechanics.world.anomalies.sites.domain_rules import _apply_ambient_modifiers_dict

        curr_nid = str((curr_node or {}).get("node_id") or sess.get("current_node_id") or "")
        curr_pid = str((curr_node or {}).get("parent_id") or "")
        curr_loc = str(sess.get("current_location") or "")
        curr_min = int(sess.get("current_minute", 720) or 720)
        eff_nodes = list(nodes) if nodes is not None else (db.get_session_world_nodes(sid) if sid else None)
        spec = resolve_anomalous_site(
            node_id=curr_nid,
            parent_id=curr_pid,
            location_str=curr_loc,
            curr_node=curr_node,
            session_nodes=eff_nodes,
        )
        if not spec:
            return eff_site_id, eff_amps
        if is_site_dormant_by_schedule(spec, scen_key=scen_key, current_minute=curr_min, node_id=curr_nid):
            return eff_site_id, eff_amps
        if sid and get_hq_membership_mode(sid, node_id=curr_nid, location_str=curr_loc) == "open_threshold":
            return eff_site_id, eff_amps
        if not eff_site_id:
            eff_site_id = str(spec.get("site_id") or "").strip()
        if not eff_amps:
            amb = _apply_ambient_modifiers_dict(spec)
            if isinstance(amb.get("elemental_amp"), Mapping):
                eff_amps = dict(amb["elemental_amp"])
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    return eff_site_id, eff_amps


def _extract_primary_actor_and_inventory(
    sid: int,
    sess: Mapping[str, Any],
    *,
    user_id: Optional[int] = None,
    party: Optional[Sequence[Any]] = None,
    actor_char: Optional[Mapping[str, Any]] = None,
    equipped_items: Any = None,
    inventory_items: Optional[Sequence[Any]] = None,
) -> Tuple[Optional[Mapping[str, Any]], int, Any, List[Dict[str, Any]]]:
    eff_char = actor_char
    eff_inv: Optional[List[Dict[str, Any]]] = (
        [dict(x) for x in inventory_items if isinstance(x, Mapping)]
        if inventory_items is not None
        else None
    )
    if eff_char is None and party:
        for entry in party:
            if isinstance(entry, (tuple, list)) and entry and isinstance(entry[0], Mapping):
                c_cand = entry[0]
                if user_id is None or int(c_cand.get("user_id") or 0) == int(user_id):
                    eff_char = c_cand
                    if eff_inv is None and len(entry) >= 2 and isinstance(entry[1], Sequence):
                        eff_inv = [dict(x) for x in entry[1] if isinstance(x, Mapping)]
                    break
            elif isinstance(entry, Mapping):
                if user_id is None or int(entry.get("user_id") or 0) == int(user_id):
                    eff_char = entry
                    break
        if eff_char is None:
            first = party[0]
            if isinstance(first, (tuple, list)) and first and isinstance(first[0], Mapping):
                eff_char = first[0]
                if eff_inv is None and len(first) >= 2 and isinstance(first[1], Sequence):
                    eff_inv = [dict(x) for x in first[1] if isinstance(x, Mapping)]
            elif isinstance(first, Mapping):
                eff_char = first

    eff_uid = int(user_id or (eff_char or {}).get("user_id") or sess.get("host_user_id") or 0)
    if eff_char is None and eff_uid > 0:
        eff_char = db.call_with_supported_kwargs(db.get_character, eff_uid, session_id=sid or None)

    if eff_inv is None and eff_uid > 0:
        char_arg = dict(eff_char) if isinstance(eff_char, Mapping) else None
        eff_inv = list(db.call_with_supported_kwargs(db.get_inventory, eff_uid, char=char_arg, session_id=sid or None) or [])
    eff_inv = eff_inv or []

    eff_eq = equipped_items
    if eff_eq is None:
        preloaded_eq = sess.get("_preloaded_equipment_by_uid")
        if isinstance(preloaded_eq, Mapping) and eff_uid in preloaded_eq:
            eff_eq = preloaded_eq[eff_uid]
        elif (
            isinstance(eff_char, Mapping)
            and isinstance(eff_char.get("equipped"), (Mapping, Sequence))
            and not isinstance(eff_char.get("equipped"), (str, bytes))
        ):
            eff_eq = eff_char.get("equipped")
        elif eff_inv and any(bool(i.get("equipped")) for i in eff_inv if isinstance(i, Mapping)):
            eff_eq = [i for i in eff_inv if isinstance(i, Mapping) and bool(i.get("equipped"))]
        elif eff_uid > 0:
            char_arg = dict(eff_char) if isinstance(eff_char, Mapping) else None
            eff_eq = db.call_with_supported_kwargs(db.get_equipment, eff_uid, char=char_arg, session_id=sid or None)
        else:
            eff_eq = []

    return eff_char, eff_uid, eff_eq, eff_inv


def _extract_visible_and_crowd_festivals(
    festival_bundle: Mapping[str, Any] | None,
) -> Tuple[List[str], List[str]]:
    if not isinstance(festival_bundle, Mapping):
        return [], []
    all_events = festival_bundle.get("all_events")
    if not isinstance(all_events, Sequence):
        combined: List[Mapping[str, Any]] = []
        for key in ("landmarks", "occult_events", "windows"):
            for item in festival_bundle.get(key) or ():
                if isinstance(item, Mapping):
                    combined.append(item)
        all_events = combined
    visible_ids: List[str] = []
    crowd_ids: List[str] = []
    seen_vis: Set[str] = set()
    for ev in all_events:
        if not isinstance(ev, Mapping) or bool(ev.get("is_masked_omen")):
            continue
        eid = str(ev.get("id") or "").strip()
        if not eid:
            continue
        if eid not in seen_vis:
            seen_vis.add(eid)
            visible_ids.append(eid)
        if str(ev.get("kind") or "landmark") != "occult" or int(ev.get("crowd_pull_pct") or 0) > 0:
            crowd_ids.append(eid)
    return visible_ids, crowd_ids


def _has_child_in_entries(
    present_npcs: Sequence[Any] | None,
    *,
    contacts: Optional[Sequence[Mapping[str, Any]]] = None,
    session_id: int = 0,
    scen_key: str = "",
) -> bool:
    from .calendar_context import has_child_npc_in_scene

    if has_child_npc_in_scene(
        present_npcs,
        contacts=contacts,
        session_id=session_id,
        scen_key=scen_key,
    ):
        return True
    for item in present_npcs or ():
        if isinstance(item, Mapping) and is_child_record(item, scen_key=scen_key):
            return True
    return False


def _collect_colocated_companions_for_umbrella(
    sess: Mapping[str, Any],
    *,
    present_npcs: Optional[Sequence[Any]] = None,
    phys_actors: Optional[Mapping[str, Any]] = None,
    active_festival_ids: Sequence[str] = (),
    season: str = "spring",
) -> List[Dict[str, Any]]:
    raw_pool: List[Any] = []
    if present_npcs is not None:
        raw_pool.extend(present_npcs)
    else:
        raw_pool.extend(sess.get("current_npcs") or ())
        if not raw_pool:
            raw_pool.extend(sess.get("party_npcs") or ())
            raw_pool.extend(sess.get("temporary_companions") or ())

    actors_map = phys_actors if isinstance(phys_actors, Mapping) else {}
    out: List[Dict[str, Any]] = []
    seen_keys: Set[str] = set()
    for entry in raw_pool:
        if isinstance(entry, Mapping):
            name = str(entry.get("name") or entry.get("npc_name") or entry.get("npc_key") or "").strip()
            npc_key = str(entry.get("canon_npc_key") or entry.get("npc_key") or name).strip()
            entry_dict = dict(entry)
        elif isinstance(entry, str) and entry.strip():
            name = entry.strip()
            npc_key = name
            entry_dict = {"name": name}
        else:
            continue
        if not name:
            continue
        ckey = canonical_actor_key(npc_key or name)
        if ckey in seen_keys or ckey == "player":
            continue
        seen_keys.add(ckey)

        m_key = match_actor_key(name, dict(actors_map)) if actors_map else name
        a_key = m_key if m_key in actors_map else (name if name in actors_map else ckey)
        matched_phys = actors_map.get(a_key) if isinstance(actors_map.get(a_key), Mapping) else None
        eq_items = entry_dict.get("equipped") or entry_dict.get("equipment") or ()
        inv_items = entry_dict.get("inventory") or entry_dict.get("inventory_items") or ()
        rd = inspect_actor_weather_readiness(
            eq_items,
            inv_items,
            matched_phys
            or (entry_dict.get("physical_state") if isinstance(entry_dict.get("physical_state"), Mapping) else None),
            active_festival_ids=active_festival_ids,
            season=season,
        )
        out.append({
            "actor_key": a_key,
            "name": name,
            "npc_key": npc_key or ckey,
            "species": str(entry_dict.get("race") or entry_dict.get("species") or ""),
            "is_furry": bool(entry_dict.get("is_furry")),
            "status_effects": list(entry_dict.get("status_effects") or ()),
            "readiness": rd,
            "physical_state": dict(matched_phys) if matched_phys else {},
        })
    return out


def resolve_session_seasonal_mechanics_context(
    session_id: int,
    session: Optional[Mapping[str, Any]] = None,
    *,
    user_id: Optional[int] = None,
    present_npcs: Optional[Sequence[Any]] = None,
    party: Optional[Sequence[Any]] = None,
    is_indoor: Optional[bool] = None,
    site_id: str = "",
    site_ambient_amps: Optional[Mapping[str, Any]] = None,
    in_combat: bool = False,
    in_stealth: bool = False,
    ambush_triggered: bool = False,
    lang: str = "en",
    current_day: Optional[int] = None,
    current_minute: Optional[int] = None,
    equipped_items: Any = None,
    inventory_items: Optional[Sequence[Any]] = None,
    physical_state: Optional[Mapping[str, Any]] = None,
    weather_payload: Optional[Mapping[str, Any]] = None,
    festival_ctx: Optional[Mapping[str, Any]] = None,
    contacts: Optional[Sequence[Mapping[str, Any]]] = None,
    nodes: Optional[Sequence[Mapping[str, Any]]] = None,
    actor_char: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Resolve full read-only Phase 3 seasonal mechanics state using optional preloaded inputs."""
    from .calendar_context import resolve_session_festival_context

    sid = int(session_id or 0)
    sess: Dict[str, Any] = dict(session) if isinstance(session, Mapping) else {}
    if sid and (not sess or not sess.get("scenario") or "season_length" not in sess):
        db_meta = db.get_session_meta(sid) or {}
        if db_meta:
            merged = dict(db_meta)
            merged.update(sess)
            sess = merged

    scen_key = str(sess.get("scenario") or "fantasy")
    slen = normalize_season_length(sess.get("season_length"))
    eff_day = max(1, int(current_day if current_day is not None else (sess.get("current_day") or 1)))
    eff_min = int(
        current_minute
        if current_minute is not None
        else (480 if sess.get("current_minute") is None else sess.get("current_minute"))
    )
    eff_lang = str(lang or sess.get("narration_language") or sess.get("language") or "en")

    raw_cal_state = (
        sess.get("calendar_state")
        if isinstance(sess.get("calendar_state"), Mapping)
        else sess.get("calendar_state_json")
    )
    cal_state = parse_calendar_state(raw_cal_state)
    intensity = _resolve_session_intensity_value(sess, cal_state, user_id=user_id)
    realm_id, curr_node, stasis = _resolve_realm_and_stasis(sid, sess, nodes=nodes)
    if isinstance(weather_payload, Mapping) and weather_payload.get("is_temporal_stasis"):
        stasis = True

    if is_indoor is not None:
        eff_indoor = bool(is_indoor)
    elif isinstance(weather_payload, Mapping) and "is_indoor" in weather_payload:
        eff_indoor = bool(weather_payload.get("is_indoor"))
    else:
        eff_indoor = is_scene_sheltered_or_indoor(
            sess,
            current_node=curr_node,
            location=str(sess.get("current_location") or ""),
            realm_id=realm_id,
        )

    eff_scene_npcs = list(present_npcs) if present_npcs is not None else list(sess.get("current_npcs") or ())
    child_in_scene = (
        _has_child_in_entries(
            eff_scene_npcs,
            contacts=contacts,
            session_id=sid if contacts is None else 0,
            scen_key=scen_key,
        )
        if scenario_data.is_nsfw_scenario(scen_key) and eff_scene_npcs
        else False
    )
    strip_nsfw_ctx = bool(
        sess.get("_has_child_romance_block")
        or child_in_scene
        or is_child_player_profile(sess, actor_char)
    )

    if isinstance(festival_ctx, Mapping):
        eff_fest_ctx = dict(festival_ctx)
    else:
        eff_fest_ctx = resolve_session_festival_context(
            sid,
            sess,
            current_day=eff_day,
            lang=eff_lang,
            nodes=nodes,
            contacts=contacts,
            strip_nsfw=strip_nsfw_ctx,
            include_birthdays=False,
            is_temporal_stasis=stasis,
            calendar_state=cal_state,
        )

    cal_date = eff_fest_ctx.get("calendar_date") or resolve_calendar_date(
        eff_day, season_length=slen, calendar_state=cal_state
    )
    season = str(cal_date.get("season") or "spring")
    fest_bundle = eff_fest_ctx.get("festival_bundle") or {}

    if isinstance(weather_payload, Mapping):
        eff_weather = dict(weather_payload)
    else:
        eff_weather = resolve_current_weather(
            sid,
            eff_day,
            eff_min,
            season_length=slen,
            calendar_state=cal_state,
            scenario_key=scen_key,
            realm_id=realm_id,
            is_temporal_stasis=stasis,
            is_indoor=eff_indoor,
            lang=eff_lang,
        )

    active_w = dict(eff_weather.get("active") or eff_weather)
    weather_arch = str(active_w.get("archetype") or "clear").strip().lower()
    feel_band = str(active_w.get("feel_band") or "mild").strip().lower()
    overlay_profile = str(
        eff_weather.get("overlay_profile")
        or active_w.get("overlay_profile")
        or resolve_overlay_profile(scen_key, realm_id=realm_id)
    ).strip().lower()

    visible_festival_ids, crowd_festival_ids = _extract_visible_and_crowd_festivals(fest_bundle)
    eff_site_id, eff_site_amps = _resolve_site_domain_amps_readonly(
        sid,
        sess,
        scen_key,
        curr_node,
        nodes,
        site_id=site_id,
        site_ambient_amps=site_ambient_amps,
    )
    is_combat_scen = bool(scenario_data.is_combat_enabled(scen_key))
    is_furry = bool(scenario_data.has_tag(scen_key, "furry"))
    is_nsfw = bool(scenario_data.is_nsfw_scenario(scen_key)) and not child_in_scene

    combat_mods = resolve_combat_weather_modifiers(
        weather_archetype=weather_arch,
        season=season,
        overlay_profile=overlay_profile,
        intensity=intensity,
        is_indoor=eff_indoor,
        is_temporal_stasis=stasis,
        is_combat_enabled=is_combat_scen,
        active_festival_ids=visible_festival_ids,
        site_id=eff_site_id,
        site_ambient_amps=eff_site_amps,
        target_is_wet=False,
    )
    if combat_mods.get("is_active"):
        profiles_cfg = load_seasonal_mechanics_catalog().get("intensity_profiles") or {}
        int_prof = profiles_cfg.get(intensity) or profiles_cfg.get("balanced") or {}
        combat_mods["wet_electric_damage_mult_if_wet"] = round(
            1.0 + float(int_prof.get("wet_electric_damage_delta") or 0.0), 4
        )
        combat_mods["wet_electric_shred_mult_if_wet"] = round(
            1.0 + float(int_prof.get("wet_electric_shred_delta") or 0.0), 4
        )
    else:
        combat_mods["wet_electric_damage_mult_if_wet"] = 1.0
        combat_mods["wet_electric_shred_mult_if_wet"] = 1.0
    combat_mods["absorbs_site_ambient_amps"] = (
        bool(eff_site_amps)
        and str(combat_mods.get("suppressed_reason") or "") not in ("non_combat", "stasis")
    )

    stealth_mods = resolve_stealth_weather_modifiers(
        weather_archetype=weather_arch,
        intensity=intensity,
        is_indoor=eff_indoor,
        is_temporal_stasis=stasis,
        active_festival_ids=crowd_festival_ids,
    )
    cond_raw = resolve_active_condition_chips(
        weather_payload=eff_weather,
        festival_bundle=fest_bundle,
        scenario_key=scen_key,
        intensity=intensity,
        is_indoor=eff_indoor,
        is_temporal_stasis=stasis,
        is_combat_enabled=is_combat_scen,
        site_id=eff_site_id,
        lang=eff_lang,
        in_stealth=in_stealth,
        in_combat=in_combat,
        ambush_triggered=ambush_triggered,
    )
    suppressed_reason = ""
    if stasis:
        suppressed_reason = "stasis"
    elif eff_indoor:
        suppressed_reason = "indoor"
    elif intensity == "cozy":
        suppressed_reason = "cozy"
    active_conditions = {
        "intensity": intensity,
        "chips": list(cond_raw.get("chips") or ()),
        "llm_atmosphere_cues": list(cond_raw.get("llm_atmosphere_cues") or ()),
        "is_indoor": eff_indoor,
        "is_temporal_stasis": stasis,
        "suppressed_reason": suppressed_reason,
    }

    eff_phys = (
        dict(physical_state)
        if isinstance(physical_state, Mapping)
        else (
            dict(sess["physical_state"])
            if isinstance(sess.get("physical_state"), Mapping) and "actors" in sess["physical_state"]
            else (db.get_session_physical_state(sid) if sid else {})
        )
    )
    phys_actors = eff_phys.get("actors") if isinstance(eff_phys.get("actors"), Mapping) else {}
    eff_char, _, eff_eq, eff_inv = _extract_primary_actor_and_inventory(
        sid,
        sess,
        user_id=user_id,
        party=party,
        actor_char=actor_char,
        equipped_items=equipped_items,
        inventory_items=inventory_items,
    )
    p_key: Optional[str] = None
    if phys_actors:
        phys_map = dict(phys_actors)
        eff_name = str((eff_char or {}).get("name") or "").strip()
        if eff_name:
            matched_eff = match_actor_key(eff_name, phys_map)
            if matched_eff in phys_map:
                p_key = matched_eff
        is_coop_multi = int(sess.get("capacity") or 1) > 1 or len(party or ()) > 1
        if not p_key:
            if not is_coop_multi or not eff_name:
                p_key = find_player_actor_key(
                    phys_map,
                    party=[eff_char] if eff_char else list(party or ()),
                    session_id=sid if not is_coop_multi else 0,
                )
            else:
                host_uid = int(sess.get("host_user_id") or 0)
                eff_char_uid = int(user_id or (eff_char or {}).get("user_id") or 0)
                if host_uid and eff_char_uid == host_uid:
                    for generic_k in ("player", "you", "user"):
                        matched_gen = match_actor_key(generic_k, phys_map)
                        if matched_gen in phys_map:
                            p_key = matched_gen
                            break
    player_phys = dict(phys_actors.get(p_key) or {}) if p_key and isinstance(phys_actors.get(p_key), Mapping) else {}
    player_readiness = inspect_actor_weather_readiness(
        eff_eq,
        eff_inv,
        player_phys,
        active_festival_ids=visible_festival_ids,
        season=season,
    )

    duo_companions = _collect_colocated_companions_for_umbrella(
        sess,
        present_npcs=present_npcs,
        phys_actors=phys_actors,
        active_festival_ids=visible_festival_ids,
        season=season,
    )
    duo_umbrella = evaluate_duo_umbrella_sharing(
        weather_archetype=weather_arch,
        is_indoor=eff_indoor or stasis,
        in_combat=in_combat,
        player_readiness=player_readiness,
        colocated_companions=duo_companions,
    )

    actor_species = str((eff_char or {}).get("race") or "")
    actor_status = list((eff_char or {}).get("status_effects") or ())
    _wx_discomfort_mult = 1.0
    _wx_exposure_immune = False
    if isinstance(eff_char, Mapping) and eff_char:
        try:
            from mechanics.attributes import evaluate_attribute_passives
            from mechanics.combat.attributes import compute_effective_special_modifiers

            _wx_spec = compute_effective_special_modifiers(eff_char, eff_eq)
            _wx_eff = _wx_spec.get("effective") or {}
            _wx_base = (
                eff_char.get("_base_stats")
                if isinstance(eff_char.get("_base_stats"), Mapping)
                else (_wx_spec.get("base") or {})
            )
            _wx_nc = evaluate_attribute_passives(
                _wx_eff,
                _wx_base,
                actor_role="player",
                is_non_combat=True,
            )["non_combat_mods"]
            _wx_discomfort_mult = float(_wx_nc.get("weather_discomfort_mult", 1.0) or 1.0)
            _wx_exposure_immune = bool(_wx_nc.get("weather_exposure_immune"))
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            _wx_discomfort_mult = 1.0
            _wx_exposure_immune = False
    player_comfort = evaluate_actor_thermal_comfort(
        weather_archetype=weather_arch,
        feel_band=feel_band,
        overlay_profile=overlay_profile,
        intensity=intensity,
        is_indoor=eff_indoor,
        is_temporal_stasis=stasis,
        readiness=player_readiness,
        active_status_effects=actor_status,
        location_text=str(sess.get("current_location") or ""),
        is_furry=is_furry,
        species=actor_species,
        active_festival_ids=visible_festival_ids,
        weather_discomfort_mult=_wx_discomfort_mult,
        weather_exposure_immune=_wx_exposure_immune,
    )
    player_comfort["is_wet_db"] = bool(player_phys.get("is_wet"))
    player_comfort["is_wet"] = False if stasis else bool(player_phys.get("is_wet") or player_comfort.get("should_be_wet"))

    companion_comforts: List[Dict[str, Any]] = []
    companion_cue_added = False
    for comp_entry in duo_companions:
        c_phys = comp_entry.get("physical_state") if isinstance(comp_entry.get("physical_state"), Mapping) else {}
        c_comfort = evaluate_actor_thermal_comfort(
            weather_archetype=weather_arch,
            feel_band=feel_band,
            overlay_profile=overlay_profile,
            intensity="cozy",
            is_indoor=eff_indoor,
            is_temporal_stasis=stasis,
            readiness=comp_entry.get("readiness") if isinstance(comp_entry.get("readiness"), Mapping) else {},
            active_status_effects=comp_entry.get("status_effects") or (),
            location_text=str(sess.get("current_location") or ""),
            is_furry=bool(is_furry or comp_entry.get("is_furry")),
            species=str(comp_entry.get("species") or ""),
            active_festival_ids=visible_festival_ids,
        )
        c_wet_flag = False if stasis else bool(c_phys.get("is_wet") or c_comfort.get("should_be_wet"))
        if duo_umbrella.get("shared") and duo_umbrella.get("sheltered_npc_key") in (
            comp_entry.get("npc_key"),
            comp_entry.get("actor_key"),
            comp_entry.get("name"),
        ):
            if not c_phys.get("is_wet"):
                c_wet_flag = False
                if c_comfort.get("comfort_state") == "soaked":
                    c_comfort["comfort_state"] = "sheltered"
        c_comfort["is_wet_db"] = bool(c_phys.get("is_wet"))
        c_comfort["is_wet"] = c_wet_flag
        c_state = str(c_comfort.get("comfort_state") or "mild")
        c_name = str(comp_entry.get("name") or "Companion")
        companion_comforts.append({
            "actor_key": comp_entry.get("actor_key"),
            "npc_key": comp_entry.get("npc_key"),
            "name": c_name,
            **c_comfort,
        })
        duo_extra_cues: List[str] = []
        if (
            not companion_cue_added
            and not stasis
            and c_state in ("soaked", "chilled", "overheated", "exposed")
            and c_state != str(player_comfort.get("comfort_state") or "")
        ):
            _state_phrases = {
                "soaked": f"{c_name} looks damp and chilled in the weather without dry cover.",
                "chilled": f"{c_name} shivers slightly in the cold air without insulated layers.",
                "overheated": f"{c_name} wipes a bead of sweat under the oppressive outdoor heat.",
                "exposed": f"{c_name} braces against the harsh elements without protective gear.",
            }
            c_cue = _state_phrases.get(c_state)
            if c_cue:
                companion_cue_added = True
                _clean_cc = sanitize_seasonal_prose(c_cue)
                if _clean_cc:
                    duo_extra_cues.append(_clean_cc)
        if duo_extra_cues:
            player_comfort.setdefault("_companion_cues", []).extend(duo_extra_cues)

    p_comfort_state = str(player_comfort.get("comfort_state") or "mild").strip().lower()
    pc_prose_cues = (
        list(player_comfort.get("prose_cues") or ())
        if p_comfort_state not in ("mild", "sheltered")
        else []
    )
    prose_cues: List[str] = []
    seen_cues: Set[str] = set()
    for raw_cue in (
        list(active_conditions.get("llm_atmosphere_cues") or ())
        + pc_prose_cues
        + ([duo_umbrella.get("prose_cue")] if duo_umbrella.get("prose_cue") else [])
        + list(player_comfort.pop("_companion_cues", ()))
    ):
        clean_cue = sanitize_seasonal_prose(str(raw_cue or ""))
        if clean_cue and clean_cue.lower() not in seen_cues:
            seen_cues.add(clean_cue.lower())
            prose_cues.append(clean_cue)

    return {
        "session_id": sid,
        "scenario_key": scen_key,
        "intensity": intensity,
        "season": season,
        "calendar_date": cal_date,
        "weather_archetype": weather_arch,
        "overlay_profile": overlay_profile,
        "is_indoor": eff_indoor,
        "is_temporal_stasis": stasis,
        "is_combat_enabled": is_combat_scen,
        "is_furry": is_furry,
        "is_nsfw": is_nsfw,
        "has_child_in_scene": child_in_scene,
        "site_id": eff_site_id,
        "active_festival_ids": visible_festival_ids,
        "crowd_festival_ids": crowd_festival_ids,
        "weather_payload": eff_weather,
        "festival_bundle": fest_bundle,
        "combat_modifiers": combat_mods,
        "stealth_modifiers": stealth_mods,
        "active_conditions": active_conditions,
        "player_readiness": player_readiness,
        "player_comfort": player_comfort,
        "companion_comforts": companion_comforts,
        "duo_umbrella": duo_umbrella,
        "prose_cues": prose_cues,
        "physical_state": eff_phys,
    }


def _is_water_activity_protected(actor_entry: Mapping[str, Any] | None, location_str: str) -> bool:
    if isinstance(actor_entry, Mapping):
        preset = str(actor_entry.get("active_outfit_preset") or "").strip().lower()
        if preset in ("bath", "swim", "activity:bath", "activity:swim"):
            return True
    loc_low = str(location_str or "").lower()
    return any(tok in loc_low for tok in ("bathhouse", "onsen", "hot spring", "shower", "swimming pool"))


def sync_scene_outdoor_wetness(
    session_id: int,
    session: Optional[Mapping[str, Any]] = None,
    *,
    party: Optional[Sequence[Any]] = None,
    present_npcs: Optional[Sequence[Any]] = None,
    weather_payload: Optional[Mapping[str, Any]] = None,
    is_indoor: Optional[bool] = None,
    in_combat: bool = False,
    persist_db: bool = True,
    physical_state: Optional[Dict[str, Any]] = None,
    nodes: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """Synchronize PC, companion, and co-located NPC `is_wet` flags for outdoor rain/shelter without DB churn."""
    sid = int(session_id or 0)
    sess: Dict[str, Any] = dict(session) if isinstance(session, Mapping) else {}
    if sid and (not sess or not sess.get("scenario") or "season_length" not in sess):
        db_meta = db.get_session_meta(sid) or {}
        if db_meta:
            merged = dict(db_meta)
            merged.update(sess)
            sess = merged

    scen_key = str(sess.get("scenario") or "fantasy")
    slen = normalize_season_length(sess.get("season_length"))
    eff_day = max(1, int(sess.get("current_day") or 1))
    eff_min = int(480 if sess.get("current_minute") is None else sess.get("current_minute"))
    raw_cal_state = (
        sess.get("calendar_state")
        if isinstance(sess.get("calendar_state"), Mapping)
        else sess.get("calendar_state_json")
    )
    cal_state = parse_calendar_state(raw_cal_state)
    cal_date = resolve_calendar_date(eff_day, season_length=slen, calendar_state=cal_state)
    season = str(cal_date.get("season") or "spring")
    realm_id, curr_node, stasis = _resolve_realm_and_stasis(sid, sess, nodes=nodes)

    if is_indoor is not None:
        eff_indoor = bool(is_indoor)
    elif isinstance(weather_payload, Mapping) and "is_indoor" in weather_payload:
        eff_indoor = bool(weather_payload.get("is_indoor"))
    else:
        eff_indoor = is_scene_sheltered_or_indoor(
            sess,
            current_node=curr_node,
            location=str(sess.get("current_location") or ""),
            realm_id=realm_id,
        )

    eff_weather = (
        dict(weather_payload)
        if isinstance(weather_payload, Mapping)
        else resolve_current_weather(
            sid,
            eff_day,
            eff_min,
            season_length=slen,
            calendar_state=cal_state,
            scenario_key=scen_key,
            realm_id=realm_id,
            is_temporal_stasis=stasis,
            is_indoor=eff_indoor,
        )
    )
    active_w = dict(eff_weather.get("active") or eff_weather)
    if eff_weather.get("is_temporal_stasis"):
        stasis = True
    weather_arch = str(active_w.get("archetype") or "clear").strip().lower()
    is_rain = weather_arch in ("light_rain", "heavy_rain", "thunderstorm")
    is_dry_weather = weather_arch in ("clear", "partly_cloudy", "overcast", "breeze", "heatwave")
    dom_res = sess.get("_active_anomalous_domain")
    dom_wet_forced = bool(isinstance(dom_res, Mapping) and dom_res.get("active") and dom_res.get("wet_flag"))

    phys_state: Dict[str, Any] = (
        dict(physical_state)
        if isinstance(physical_state, dict)
        else (dict(db.get_session_physical_state(sid) or {}) if sid else {"actors": {}})
    )
    actors = phys_state.setdefault("actors", {})
    if not isinstance(actors, dict):
        actors = {}
        phys_state["actors"] = actors

    location_str = str(sess.get("current_location") or "")
    changed_actors: List[str] = []
    wet_actors: List[str] = []
    dry_actors: List[str] = []

    def _set_actor_wet(actor_key: str, display_name: str, actor_type: str, target_wet: bool) -> None:
        existing = actors.get(actor_key)
        if isinstance(existing, dict):
            if _is_water_activity_protected(existing, location_str) and not target_wet:
                if existing.get("is_wet"):
                    wet_actors.append(actor_key)
                return
            cur_val = bool(existing.get("is_wet"))
            if cur_val != target_wet:
                existing["is_wet"] = 1 if target_wet else 0
                changed_actors.append(actor_key)
            if target_wet:
                wet_actors.append(actor_key)
            else:
                dry_actors.append(actor_key)
        elif target_wet:
            actors[actor_key] = {
                "name": display_name,
                "actor_type": actor_type,
                "is_wet": 1,
            }
            changed_actors.append(actor_key)
            wet_actors.append(actor_key)

    party_entries = list(party or ())
    if not party_entries:
        p_char, p_uid, p_eq, p_inv = _extract_primary_actor_and_inventory(sid, sess)
        if p_char is not None or p_uid:
            party_entries = [(p_char or {"name": "Player", "user_id": p_uid}, p_inv, p_eq)]

    eq_cache_by_uid: Dict[int, Any] = (
        dict(sess["_preloaded_equipment_by_uid"])
        if isinstance(sess.get("_preloaded_equipment_by_uid"), Mapping)
        else {}
    )
    sess_eq_view = dict(sess)
    sess_eq_view["_preloaded_equipment_by_uid"] = eq_cache_by_uid

    primary_readiness: Dict[str, Any] = {}
    for idx, entry in enumerate(party_entries):
        if isinstance(entry, (tuple, list)) and entry and isinstance(entry[0], Mapping):
            c_obj = entry[0]
            c_inv = list(entry[1] or ()) if len(entry) >= 2 and isinstance(entry[1], Sequence) else None
            c_eq = entry[2] if len(entry) >= 3 else None
        elif isinstance(entry, Mapping):
            c_obj = entry
            c_inv = None
            c_eq = None
        else:
            continue
        uid_val = int(c_obj.get("user_id") or sess.get("host_user_id") or 0)
        _, eff_uid_res, eff_eq, eff_inv = _extract_primary_actor_and_inventory(
            sid,
            sess_eq_view,
            user_id=uid_val or None,
            actor_char=c_obj,
            equipped_items=c_eq,
            inventory_items=c_inv,
        )
        if eff_uid_res > 0 and eff_uid_res not in eq_cache_by_uid and eff_eq is not None:
            eq_cache_by_uid[eff_uid_res] = eff_eq
        pc_name = str(c_obj.get("name") or "Player").strip() or "Player"
        pc_key = find_player_actor_key(actors, party=[c_obj], session_id=sid) or canonical_actor_key(pc_name)
        pc_phys = actors.get(pc_key) if isinstance(actors.get(pc_key), Mapping) else None
        rd = inspect_actor_weather_readiness(eff_eq, eff_inv, pc_phys, season=season)
        if idx == 0:
            primary_readiness = rd
        has_rain_cover = bool(rd.get("rainproof") or rd.get("has_umbrella") or rd.get("rad_sealed"))
        if eff_indoor or stasis:
            _set_actor_wet(pc_key, pc_name, "player", False)
        elif is_rain:
            _set_actor_wet(pc_key, pc_name, "player", not has_rain_cover)
        elif is_dry_weather and not dom_wet_forced:
            _set_actor_wet(pc_key, pc_name, "player", False)

    colocated_specs = _collect_colocated_companions_for_umbrella(
        sess,
        present_npcs=present_npcs,
        phys_actors=actors,
        season=season,
    )
    duo_res = evaluate_duo_umbrella_sharing(
        weather_archetype=weather_arch,
        is_indoor=eff_indoor or stasis,
        in_combat=in_combat,
        player_readiness=primary_readiness,
        colocated_companions=colocated_specs,
    )
    sheltered_canon = (
        canonical_actor_key(str(duo_res.get("sheltered_npc_key") or duo_res.get("sheltered_npc_name") or ""))
        if duo_res.get("shared")
        else ""
    )

    for spec in colocated_specs:
        a_key = spec["actor_key"]
        n_name = spec["name"]
        n_rd = spec["readiness"]
        has_cover = bool(
            n_rd.get("rainproof")
            or n_rd.get("has_umbrella")
            or n_rd.get("rad_sealed")
            or (
                sheltered_canon
                and sheltered_canon in (canonical_actor_key(n_name), canonical_actor_key(spec["npc_key"]))
            )
        )
        if eff_indoor or stasis:
            _set_actor_wet(a_key, n_name, "npc", False)
        elif is_rain:
            _set_actor_wet(a_key, n_name, "npc", not has_cover)
        elif is_dry_weather and not dom_wet_forced:
            _set_actor_wet(a_key, n_name, "npc", False)

    if persist_db and sid and changed_actors:
        with db.UnitOfWork():
            db.update_session_physical_state(sid, phys_state)

    return {
        "changed": bool(changed_actors),
        "changed_actors": changed_actors,
        "wet_actors": wet_actors,
        "dry_actors": dry_actors,
        "is_indoor": eff_indoor,
        "is_temporal_stasis": stasis,
        "weather_archetype": weather_arch,
        "duo_umbrella": duo_res,
        "physical_state": phys_state,
    }


_PROTECTED_COMFORT_OR_TACTICAL_MARKERS = (
    "umbrella",
    "parasol",
    "clings",
    "shiver",
    "sweat",
    "warm",
    "cozy",
    "cloak",
    "scarf",
    "coat",
    "gifted",
    "footstep",
    "tracks",
    "crowd",
    "radiation",
    "acid",
    "solar",
    "blood mist",
    "sheltered",
    "damp and chilled",
    "protective gear",
)

_STORM_STEM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("rain", re.compile(r"\b(?:rain(?:water|fall|drops|ing)?|drizzle|downpour)\b", re.IGNORECASE)),
    ("sheet", re.compile(r"\bsheets?\b", re.IGNORECASE)),
    ("drum", re.compile(r"\bdrumm?(?:ing|s)?\b", re.IGNORECASE)),
    ("thunder", re.compile(r"\bthunder(?:storm|ing|ous)?\b", re.IGNORECASE)),
    ("lightning", re.compile(r"\blightning\b", re.IGNORECASE)),
    ("wind", re.compile(r"\b(?:wind(?:s|y|-whipped|-lashed)?|gales?|gusts?|lash(?:ed|ing)?|whip(?:ped|ping)?)\b", re.IGNORECASE)),
    ("snow", re.compile(r"\b(?:snow(?:fall|flakes|ing)?|blizzard|flurries|sleet|drifts?)\b", re.IGNORECASE)),
    ("mist", re.compile(r"\b(?:fog(?:gy)?|mist(?:y)?|haze|hazy)\b", re.IGNORECASE)),
    ("storm", re.compile(r"\b(?:storm(?:s|y|ing)?|tempest|squall)\b", re.IGNORECASE)),
    ("heat", re.compile(r"\b(?:heat(?:wave)?|glare|shimmer(?:ing)?|sweltering)\b", re.IGNORECASE)),
    ("frost", re.compile(r"\b(?:frost(?:ed)?|freezing|ice|icy)\b", re.IGNORECASE)),
)


def _extract_storm_stems(text: str) -> set[str]:
    if not text:
        return set()
    return {stem for stem, pat in _STORM_STEM_PATTERNS if pat.search(text)}


def _deduplicate_storm_overlap(cue: str, sensory_cue: str) -> str:
    if not cue or not sensory_cue:
        return cue
    low_cue = cue.lower()
    if any(tok in low_cue for tok in _PROTECTED_COMFORT_OR_TACTICAL_MARKERS):
        return cue
    sensory_stems = _extract_storm_stems(sensory_cue)
    if len(sensory_stems) < 2:
        return cue
    cue_stems = _extract_storm_stems(cue)
    if len(cue_stems & sensory_stems) < 2:
        return cue
    clauses = [c.strip(" ,;") for c in re.split(r"(?:,\s+|\s+while\s+|;\s+)", cue) if c.strip(" ,;")]
    kept: list[str] = []
    for cl in clauses:
        if len(cl.split()) < 3:
            continue
        if len(_extract_storm_stems(cl) & sensory_stems) >= 2:
            continue
        kept.append(cl)
    if not kept:
        return ""
    joined = ", ".join(kept)
    joined = joined[0].upper() + joined[1:]
    if not joined.endswith((".", "!", "?")):
        joined += "."
    return joined


def build_seasonal_turn_prose_cue(
    seasonal_ctx: Mapping[str, Any] | None,
    *,
    scene_npcs: Sequence[Any] = (),
    physical_state: Mapping[str, Any] | None = None,
    sensory_cue: str = "",
) -> str:
    """Single shared seasonal prose cue builder used by fresh turns and manual narration retries.

    Merges atmosphere/comfort ``prose_cues``, the player comfort ``prose_summary``, and gifted
    seasonal wardrobe cues for present NPCs; deduplicated case-insensitively, stripped of overlapping
    ``Sensory Cue`` storm wording, and stat-sanitized.
    """
    parts: List[str] = []
    seen: Set[str] = set()

    def _add(raw: Any) -> None:
        clean = sanitize_seasonal_prose(str(raw or ""))
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            parts.append(clean)

    ctx = seasonal_ctx if isinstance(seasonal_ctx, Mapping) else {}
    eff_sensory = str(sensory_cue or "").strip()
    if not eff_sensory:
        wp = ctx.get("weather_payload")
        if isinstance(wp, Mapping):
            w_active = wp.get("active")
            w_src = w_active if isinstance(w_active, Mapping) else wp
            is_ind = bool(ctx.get("is_indoor") or wp.get("is_indoor") or w_src.get("is_indoor"))
            eff_sensory = str(
                (w_src.get("llm_indoor_cue") if is_ind else w_src.get("llm_outdoor_cue")) or ""
            ).strip()

    for raw_c in ctx.get("prose_cues") or ():
        clean_c = sanitize_seasonal_prose(str(raw_c or ""))
        if clean_c:
            deduped_c = _deduplicate_storm_overlap(clean_c, eff_sensory)
            if deduped_c:
                _add(deduped_c)
    p_comf = ctx.get("player_comfort")
    if isinstance(p_comf, Mapping) and p_comf.get("prose_summary"):
        _add(p_comf.get("prose_summary"))

    phys_src = physical_state if isinstance(physical_state, Mapping) else ctx.get("physical_state")
    actors = phys_src.get("actors") if isinstance(phys_src, Mapping) else None
    if isinstance(actors, Mapping):
        for raw_n in scene_npcs or ():
            nm = str(raw_n.get("name") if isinstance(raw_n, Mapping) else raw_n).strip()
            if not nm:
                continue
            entry = actors.get(nm) or actors.get(nm.lower())
            w_meta = entry.get("wardrobe_meta") if isinstance(entry, Mapping) else None
            if isinstance(w_meta, Mapping) and w_meta.get("wearing_gifted_seasonal_item") and w_meta.get("seasonal_prose_cue"):
                _add(w_meta.get("seasonal_prose_cue"))
    return sanitize_seasonal_prose(" ".join(parts)) if parts else ""


def build_session_travel_weather_context(
    session_id: int,
    session: Optional[Mapping[str, Any]] = None,
    *,
    user_id: Optional[int] = None,
    party: Optional[Sequence[Any]] = None,
    actor_char: Optional[Mapping[str, Any]] = None,
    equipped_items: Any = None,
    inventory_items: Optional[Sequence[Any]] = None,
    physical_state: Optional[Mapping[str, Any]] = None,
    nodes: Optional[Sequence[Mapping[str, Any]]] = None,
    current_node: Optional[Mapping[str, Any]] = None,
    realm_id: str = "",
    is_temporal_stasis: Optional[bool] = None,
    weather_state: Optional[Mapping[str, Any]] = None,
    current_day: Optional[int] = None,
    current_minute: Optional[int] = None,
    lang: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a single-pass session weather, front, readiness, and node-map bundle for travel ETA evaluation."""
    sid = int(session_id or 0)
    sess: Dict[str, Any] = dict(session) if isinstance(session, Mapping) else {}
    if sid and (not sess or not sess.get("scenario") or "season_length" not in sess):
        db_meta = db.get_session_meta(sid) or {}
        if db_meta:
            merged = dict(db_meta)
            merged.update(sess)
            sess = merged

    scen_key = str(sess.get("scenario") or "fantasy")
    eff_lang = str(lang or sess.get("narration_language") or sess.get("language") or "en")
    slen = normalize_season_length(sess.get("season_length"))
    eff_day = max(1, int(current_day if current_day is not None else (sess.get("current_day") or 1)))
    eff_min = int(
        current_minute
        if current_minute is not None
        else (480 if sess.get("current_minute") is None else sess.get("current_minute"))
    )
    raw_cal_state = (
        sess.get("calendar_state")
        if isinstance(sess.get("calendar_state"), Mapping)
        else sess.get("calendar_state_json")
    )
    cal_state = parse_calendar_state(raw_cal_state)
    cal_date = resolve_calendar_date(eff_day, season_length=slen, calendar_state=cal_state)
    season = str(cal_date.get("season") or "spring")
    intensity = _resolve_session_intensity_value(sess, cal_state, user_id=user_id)

    eff_nodes_list: Optional[List[Mapping[str, Any]]] = list(nodes) if nodes is not None else None
    if realm_id and is_temporal_stasis is not None:
        eff_realm = str(realm_id).strip()
        stasis = bool(is_temporal_stasis) or eff_realm == SPIRIT_REALM_ID
        curr_node = current_node
    else:
        if eff_nodes_list is None and sid and (not realm_id or current_node is None):
            eff_nodes_list = list(db.get_session_world_nodes(sid) or [])
        det_realm, det_node, det_stasis = _resolve_realm_and_stasis(sid, sess, nodes=eff_nodes_list)
        eff_realm = str(realm_id or det_realm or "").strip()
        curr_node = current_node if current_node is not None else det_node
        stasis = bool(is_temporal_stasis) if is_temporal_stasis is not None else bool(det_stasis)
        if eff_realm == SPIRIT_REALM_ID:
            stasis = True

    if isinstance(weather_state, Mapping) and isinstance(weather_state.get("active"), Mapping):
        eff_weather = dict(weather_state)
    else:
        eff_weather = resolve_current_weather(
            sid,
            eff_day,
            eff_min,
            season_length=slen,
            calendar_state=cal_state,
            scenario_key=scen_key,
            realm_id=eff_realm,
            is_temporal_stasis=stasis,
            include_forecast=False,
            lang=eff_lang,
        )
    if eff_weather.get("is_temporal_stasis"):
        stasis = True

    active_w = dict(eff_weather.get("active") or eff_weather)
    weather_arch = str(active_w.get("archetype") or "clear").strip().lower()
    overlay_profile = str(
        eff_weather.get("overlay_profile")
        or active_w.get("overlay_profile")
        or resolve_overlay_profile(scen_key, realm_id=eff_realm)
    ).strip().lower()

    active_front = None if stasis else (
        dict(eff_weather["active_front"]) if isinstance(eff_weather.get("active_front"), Mapping) else None
    )
    if eff_weather.get("is_override") and active_front is not None:
        pref_arches = {str(a).strip().lower() for a in (active_front.get("preferred_archetypes") or ())}
        if weather_arch not in pref_arches:
            active_front = None

    nodes_by_id: Dict[str, Mapping[str, Any]] = {}
    if eff_nodes_list is None and sid and not stasis and intensity != "cozy":
        eff_nodes_list = list(db.get_session_world_nodes(sid) or [])
    for n in eff_nodes_list or ():
        if isinstance(n, Mapping) and n.get("node_id"):
            nodes_by_id[str(n["node_id"])] = n

    player_readiness: Dict[str, Any] = {}
    if not stasis and intensity != "cozy":
        eff_phys = (
            dict(physical_state)
            if isinstance(physical_state, Mapping)
            else (
                dict(sess["physical_state"])
                if isinstance(sess.get("physical_state"), Mapping) and "actors" in sess["physical_state"]
                else (db.get_session_physical_state(sid) if sid else {})
            )
        )
        phys_actors = eff_phys.get("actors") if isinstance(eff_phys.get("actors"), Mapping) else {}
        eff_char, _, eff_eq, eff_inv = _extract_primary_actor_and_inventory(
            sid,
            sess,
            user_id=user_id,
            party=party,
            actor_char=actor_char,
            equipped_items=equipped_items,
            inventory_items=inventory_items,
        )
        p_key: Optional[str] = None
        if phys_actors:
            phys_map = dict(phys_actors)
            eff_name = str((eff_char or {}).get("name") or "").strip()
            if eff_name:
                matched_eff = match_actor_key(eff_name, phys_map)
                if matched_eff in phys_map:
                    p_key = matched_eff
            is_coop_multi = int(sess.get("capacity") or 1) > 1 or len(party or ()) > 1
            if not p_key and (not is_coop_multi or not eff_name):
                p_key = find_player_actor_key(
                    phys_map,
                    party=[eff_char] if eff_char else list(party or ()),
                    session_id=sid if not is_coop_multi else 0,
                )
        player_phys = dict(phys_actors.get(p_key) or {}) if p_key and isinstance(phys_actors.get(p_key), Mapping) else {}
        player_readiness = inspect_actor_weather_readiness(
            eff_eq,
            eff_inv,
            player_phys,
            season=season,
        )

    origin_node_id = str((curr_node or {}).get("node_id") or sess.get("current_node_id") or "").strip()
    return {
        "session_id": sid,
        "scen_key": scen_key,
        "season": season,
        "intensity": intensity,
        "overlay_profile": overlay_profile,
        "is_temporal_stasis": bool(stasis),
        "weather_archetype": weather_arch,
        "active_front": active_front,
        "readiness": player_readiness,
        "nodes_by_id": nodes_by_id,
        "origin_node_id": origin_node_id,
        "origin_location": str(sess.get("current_location") or ""),
    }


def evaluate_travel_weather_delay_from_context(
    travel_ctx: Mapping[str, Any] | None,
    *,
    old_loc: str = "",
    new_loc: str = "",
    origin_node_id: str = "",
    dest_node_id: str = "",
    is_inter_zone: Optional[bool] = None,
    is_same_building: Optional[bool] = None,
    is_indoor_move: bool = False,
    is_origin_enclosed: Optional[bool] = None,
    is_dest_enclosed: Optional[bool] = None,
    origin_is_transit_hub: Optional[bool] = None,
    dest_is_transit_hub: Optional[bool] = None,
) -> Dict[str, Any]:
    """Evaluate weather travel delay for one leg using a pre-built `build_session_travel_weather_context`."""
    ctx = dict(travel_ctx or {})
    stasis = bool(ctx.get("is_temporal_stasis"))
    intensity = str(ctx.get("intensity") or DEFAULT_SEASONAL_INTENSITY)
    weather_arch = str(ctx.get("weather_archetype") or "clear")
    active_front = ctx.get("active_front") if isinstance(ctx.get("active_front"), Mapping) else None
    overlay_profile = str(ctx.get("overlay_profile") or "standard")
    season = str(ctx.get("season") or "spring")
    readiness = ctx.get("readiness") if isinstance(ctx.get("readiness"), Mapping) else {}

    if stasis or intensity == "cozy":
        return resolve_outdoor_travel_weather_delay(
            weather_archetype=weather_arch,
            active_front=active_front,
            intensity=intensity,
            is_temporal_stasis=stasis,
            readiness=readiness,
            overlay_profile=overlay_profile,
            season=season,
        )

    eff_old = str(old_loc or ctx.get("origin_location") or "")
    eff_new = str(new_loc or "")
    eff_orig_nid = str(origin_node_id or ctx.get("origin_node_id") or "")
    need_leg = any(
        val is None
        for val in (
            is_inter_zone,
            is_same_building,
            is_origin_enclosed,
            is_dest_enclosed,
            origin_is_transit_hub,
            dest_is_transit_hub,
        )
    )
    if need_leg:
        from mechanics.world.venues.mobility import classify_travel_leg_exposure

        nodes_map = ctx.get("nodes_by_id") if isinstance(ctx.get("nodes_by_id"), Mapping) else None
        leg = classify_travel_leg_exposure(
            eff_old,
            eff_new,
            origin_node_id=eff_orig_nid,
            dest_node_id=str(dest_node_id or ""),
            nodes_by_id=nodes_map if nodes_map else None,
            session_id=0 if nodes_map else int(ctx.get("session_id") or 0),
            scen_key=str(ctx.get("scen_key") or "fantasy"),
        )
    else:
        leg = {}

    return resolve_outdoor_travel_weather_delay(
        weather_archetype=weather_arch,
        active_front=active_front,
        intensity=intensity,
        is_inter_zone=bool(leg.get("is_inter_zone", True) if is_inter_zone is None else is_inter_zone),
        is_same_building=bool(leg.get("is_same_building", False) if is_same_building is None else is_same_building),
        is_indoor_move=bool(is_indoor_move),
        is_origin_enclosed=bool(leg.get("is_origin_enclosed", False) if is_origin_enclosed is None else is_origin_enclosed),
        is_dest_enclosed=bool(leg.get("is_dest_enclosed", False) if is_dest_enclosed is None else is_dest_enclosed),
        is_temporal_stasis=stasis,
        origin_is_transit_hub=bool(
            leg.get("origin_is_transit_hub", False) if origin_is_transit_hub is None else origin_is_transit_hub
        ),
        dest_is_transit_hub=bool(
            leg.get("dest_is_transit_hub", False) if dest_is_transit_hub is None else dest_is_transit_hub
        ),
        readiness=readiness,
        overlay_profile=overlay_profile,
        season=season,
    )


def resolve_session_outdoor_travel_weather_delay(
    session_id: int,
    session: Optional[Mapping[str, Any]] = None,
    *,
    old_loc: str = "",
    new_loc: str = "",
    origin_node_id: str = "",
    dest_node_id: str = "",
    user_id: Optional[int] = None,
    party: Optional[Sequence[Any]] = None,
    actor_char: Optional[Mapping[str, Any]] = None,
    equipped_items: Any = None,
    inventory_items: Optional[Sequence[Any]] = None,
    physical_state: Optional[Mapping[str, Any]] = None,
    nodes: Optional[Sequence[Mapping[str, Any]]] = None,
    is_inter_zone: Optional[bool] = None,
    is_same_building: Optional[bool] = None,
    is_indoor_move: bool = False,
    is_origin_enclosed: Optional[bool] = None,
    is_dest_enclosed: Optional[bool] = None,
    origin_is_transit_hub: Optional[bool] = None,
    dest_is_transit_hub: Optional[bool] = None,
) -> Dict[str, Any]:
    """Resolve outdoor travel weather delay directly from a session and travel leg endpoints."""
    ctx = build_session_travel_weather_context(
        session_id,
        session,
        user_id=user_id,
        party=party,
        actor_char=actor_char,
        equipped_items=equipped_items,
        inventory_items=inventory_items,
        physical_state=physical_state,
        nodes=nodes,
    )
    return evaluate_travel_weather_delay_from_context(
        ctx,
        old_loc=old_loc,
        new_loc=new_loc,
        origin_node_id=origin_node_id,
        dest_node_id=dest_node_id,
        is_inter_zone=is_inter_zone,
        is_same_building=is_same_building,
        is_indoor_move=is_indoor_move,
        is_origin_enclosed=is_origin_enclosed,
        is_dest_enclosed=is_dest_enclosed,
        origin_is_transit_hub=origin_is_transit_hub,
        dest_is_transit_hub=dest_is_transit_hub,
    )


__all__ = [
    "build_seasonal_turn_prose_cue",
    "build_session_travel_weather_context",
    "evaluate_travel_weather_delay_from_context",
    "resolve_session_outdoor_travel_weather_delay",
    "resolve_session_seasonal_mechanics_context",
    "sync_scene_outdoor_wetness",
]
