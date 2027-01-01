from __future__ import annotations

import json
import logging
import re

import db
from fastapi import (
    APIRouter,
    HTTPException,
    Request,
)
from db import adb
from ...deps import distributed_session_lock
from ...security import verify_session_participant

router = APIRouter()
log = logging.getLogger(__name__)


def _resolve_public_agency_hq_display_name(session_id: int, scen_key: str) -> str:
    """Resolve the full Public Agency HQ display name for World Map rendering only."""
    full_name = ""
    if session_id:
        factions = db.get_factions(session_id) or []
        fac = db.get_faction_by_hq(session_id, "loc_agency_hq", preloaded_factions=factions)
        if not isinstance(fac, dict) or not str(fac.get("name") or "").strip():
            fac = next(
                (
                    f
                    for f in factions
                    if isinstance(f, dict)
                    and (
                        str(f.get("archetype_key") or "").strip().lower() == "public_agency"
                        or str(f.get("category") or "").strip().lower() == "public_agency"
                    )
                ),
                None,
            )
        if isinstance(fac, dict):
            full_name = str(fac.get("name") or "").strip()
    if not full_name:
        from mechanics.world.locations import get_session_agency_name

        full_name = str(get_session_agency_name(session_id, scen_key) or "").strip()
    if not full_name:
        return ""
    if full_name.lower().endswith(("hq", "headquarters")):
        return full_name
    return f"{full_name} HQ"


def _inspect_location_seeding(
    session_id: int,
    scen_key: str,
    current_loc: str,
    char_name: str,
    *,
    check_missing_wp_table: bool = False,
) -> tuple[dict, list[dict], str, str, list[str], bool]:
    """Read-only collection of unseeded waypoint, commitment, and current-location targets."""
    from mechanics.system.commitments_engine import get_active_commitments
    from mechanics.world.locations import sanitize_location_target
    from mechanics.world.locations.realms import get_node_realm_id_in_memory

    needs_wp_seed = False
    if check_missing_wp_table:
        with db.get_conn() as conn:
            missing_wp_rows = conn.execute(
                """SELECT q.quest_id, q.sub_objectives_json,
                          EXISTS (
                              SELECT 1 FROM quest_dossiers qd
                              WHERE qd.session_id = q.session_id
                                AND qd.quest_id = q.quest_id
                                AND LOWER(COALESCE(qd.status_stage, '')) = 'compiled'
                          ) AS has_compiled_dossier
                   FROM quests q
                   WHERE q.session_id = ?
                     AND LOWER(COALESCE(q.status, '')) IN ('active', 'in progress')
                     AND LOWER(COALESCE(q.quest_id, '')) NOT LIKE 'acad_main_%'
                     AND LOWER(COALESCE(q.quest_type, '')) != 'academic main quest'
                     AND NOT EXISTS (
                         SELECT 1 FROM quest_waypoints qw
                         WHERE qw.session_id = q.session_id AND qw.quest_id = q.quest_id
                     )""",
                (session_id,),
            ).fetchall()
            for _mr in missing_wp_rows:
                try:
                    _sub_objs = json.loads(_mr["sub_objectives_json"] or "[]")
                except (json.JSONDecodeError, TypeError, ValueError):
                    _sub_objs = []
                if not isinstance(_sub_objs, list) or not _sub_objs:
                    continue
                if bool(_mr["has_compiled_dossier"]) or any(
                    isinstance(_so, dict) and not _so.get("completed")
                    for _so in _sub_objs
                ):
                    needs_wp_seed = True
                    break

    existing_loc_strs: set[str] = set()
    for _lr in (db.get_session_locations(session_id) or []):
        if not isinstance(_lr, dict):
            continue
        _rz = str(_lr.get("zone_name") or "").strip()
        _rp = str(_lr.get("primary_name") or "").strip()
        _rs = str(_lr.get("sub_name") or "").strip()
        if _rz and _rp:
            existing_loc_strs.add(f"{_rz} ➔ {_rp}".lower())
            if _rs:
                existing_loc_strs.add(f"{_rz} ➔ {_rp} ➔ {_rs}".lower())
    processed_loc_keys: set[str] = set()
    pending_seed_targets: list[str] = []

    def _is_already_seeded_raw(loc_candidate: str) -> bool:
        norm_cmp = str(loc_candidate or "").replace("->", "➔").strip().lower()
        return bool(norm_cmp) and (norm_cmp in processed_loc_keys or norm_cmp in existing_loc_strs)

    def _queue_loc_seed(loc_candidate: str) -> None:
        norm = str(loc_candidate or "").strip()
        if not norm:
            return
        norm_cmp = norm.replace("->", "➔").strip().lower()
        if norm_cmp in processed_loc_keys or norm_cmp in existing_loc_strs:
            return
        processed_loc_keys.add(norm_cmp)
        pending_seed_targets.append(norm)

    pre_sess = db.get_session(session_id) or {}
    pre_curr_nid = str(pre_sess.get("current_node_id") or "").strip()
    pre_nodes = db.get_session_world_nodes(session_id) or []
    pre_nodes_by_id = {str(n.get("node_id") or ""): n for n in pre_nodes if isinstance(n, dict) and n.get("node_id")}
    pre_node_ids = set(pre_nodes_by_id.keys())
    pre_curr_realm_id = get_node_realm_id_in_memory(pre_curr_nid, pre_nodes_by_id) if pre_curr_nid else ""

    resolved_loc_cache: dict[tuple[str, bool], str] = {}

    def _cached_resolve_nid(loc_str: str, *, prefer_facility: bool = True) -> str:
        key = (str(loc_str or "").strip(), bool(prefer_facility))
        if not key[0] or not pre_nodes:
            return ""
        if key not in resolved_loc_cache:
            resolved_loc_cache[key] = str(
                db.resolve_node_id_from_location(
                    session_id,
                    key[0],
                    prefer_facility=prefer_facility,
                    preferred_realm_id=pre_curr_realm_id or None,
                )
                or ""
            )
        return resolved_loc_cache[key]

    def _target_exists_in_graph(target_nid: str, target_loc: str) -> bool:
        if target_nid and str(target_nid) in pre_node_ids:
            return True
        if target_loc and pre_nodes and _cached_resolve_nid(target_loc, prefer_facility=True):
            return True
        return False

    def _is_off_realm_target(target_nid: str, target_loc: str) -> bool:
        if not pre_curr_realm_id:
            return False
        cand_nid = str(target_nid or "").strip() or (
            _cached_resolve_nid(target_loc, prefer_facility=False)
            if target_loc and pre_nodes
            else ""
        )
        if cand_nid and cand_nid in pre_nodes_by_id:
            t_realm = get_node_realm_id_in_memory(cand_nid, pre_nodes_by_id)
            if t_realm and t_realm != pre_curr_realm_id:
                return True
        return False

    for wp in (db.get_all_session_active_waypoints(session_id) or []):
        target_loc = (wp.get("target_location") or "").strip()
        target_nid = str(wp.get("target_node_id") or "").strip()
        if not target_loc or _is_already_seeded_raw(target_loc) or _is_off_realm_target(target_nid, target_loc) or _target_exists_in_graph(target_nid, target_loc):
            continue
        clean_target = sanitize_location_target(target_loc, session_id=session_id, scen_key=scen_key, char_name=char_name)
        _queue_loc_seed(clean_target)

    for appt in (get_active_commitments(session_id, commitment_type="rendezvous", limit=25) or []):
        appt_loc = (appt.get("target_location") or appt.get("rendezvous_location") or "").strip()
        appt_nid = str(appt.get("target_node_id") or "").strip()
        if not appt_loc or _is_already_seeded_raw(appt_loc) or _is_off_realm_target(appt_nid, appt_loc) or _target_exists_in_graph(appt_nid, appt_loc):
            continue
        clean_appt_loc = sanitize_location_target(appt_loc, session_id=session_id, scen_key=scen_key, char_name=char_name)
        _queue_loc_seed(clean_appt_loc)

    if current_loc and not _target_exists_in_graph("", current_loc):
        _queue_loc_seed(current_loc)

    return pre_sess, pre_nodes, pre_curr_nid, pre_curr_realm_id, pending_seed_targets, needs_wp_seed


def _seed_missing_locations_and_waypoints(
    session_id: int,
    scen_key: str,
    current_loc: str,
    char_name: str,
) -> tuple[dict | None, list[dict] | None, bool]:
    """Seed missing quest waypoints and unseeded waypoint/commitment/current locations."""
    from mechanics.world.locations import process_llm_location_update
    from mechanics.world.waypoints import ensure_quest_waypoints_exist

    seeded_any = False
    try:
        ensure_quest_waypoints_exist(session_id)
    except Exception:
        pass

    pre_sess, pre_nodes, pre_curr_nid, pre_curr_realm_id, pending_seed_targets, _ = _inspect_location_seeding(
        session_id, scen_key, current_loc, char_name, check_missing_wp_table=False
    )

    if pending_seed_targets:
        with db.UnitOfWork():
            cur_sess_uow = db.get_session(session_id) or {}
            cur_nid_uow = str(cur_sess_uow.get("current_node_id") or "").strip()
            realm_alive = (
                (not pre_curr_realm_id)
                or (db.get_world_node(session_id, pre_curr_realm_id) is not None)
            )
            if cur_nid_uow == pre_curr_nid and realm_alive:
                seeded_any = True
                for _seed_loc in pending_seed_targets:
                    process_llm_location_update(
                        session_id,
                        _seed_loc,
                        scen_key,
                        char_name=char_name,
                        preferred_realm_id=pre_curr_realm_id,
                    )
    return pre_sess, pre_nodes, seeded_any


def _build_locations_payload(
    session_id: int,
    scen_key: str,
    current_loc: str,
    char_name: str,
    *,
    user_id: int | None = None,
    actor_char: dict | None = None,
) -> dict:
    from mechanics.system.seasonal_context import (
        build_session_travel_weather_context,
        evaluate_travel_weather_delay_from_context,
    )
    from mechanics.world.calendar import SPIRIT_REALM_ID, is_scene_sheltered_or_indoor
    from mechanics.world.locations import (
        build_access_eval_context,
        build_location_occupancy_index,
        format_travel_eta_tag,
        get_node_effective_access_info,
        get_zone_summary_tree,
        parse_tiered_location,
    )

    pre_sess: dict | None = None
    pre_nodes: list[dict] | None = None
    seeded_any = False
    if session_id and not db.is_in_readonly_uow():
        pre_sess, pre_nodes, seeded_any = _seed_missing_locations_and_waypoints(
            session_id, scen_key, current_loc, char_name
        )

    from mechanics.world.locations.realms import (
        _format_tiered_location_in_memory,
        build_session_realm_summary,
        find_nearest_access_point_for_realm,
        get_node_hierarchy_roles_in_memory,
        get_node_realm_id_in_memory,
        get_realm_rules,
    )
    session = pre_sess if (not seeded_any and pre_sess is not None) else db.get_session(session_id)
    curr_node_id = session.get("current_node_id") if session else None
    from mechanics.combat.simulation_room import is_combat_sim_node_id
    from mechanics.intimacy.desire_room import is_desire_room_node_id
    all_nodes = [
        n
        for n in (
            pre_nodes
            if (not seeded_any and pre_nodes is not None)
            else (db.get_session_world_nodes(session_id) if session_id else [])
        )
        if not (
            isinstance(n, dict)
            and (
                is_combat_sim_node_id(n.get("node_id"))
                or is_combat_sim_node_id(n.get("parent_id"))
                or is_desire_room_node_id(n.get("node_id"))
                or is_desire_room_node_id(n.get("parent_id"))
            )
        )
    ]
    nodes_by_id = {str(n["node_id"]): n for n in all_nodes if isinstance(n, dict) and n.get("node_id")}
    all_edges = db.get_session_world_edges(session_id) if session_id else []

    curr_nid_str = str(curr_node_id or "").strip()
    curr_nid_valid = bool(curr_nid_str and curr_nid_str in nodes_by_id)
    curr_realm_hint = get_node_realm_id_in_memory(curr_nid_str, nodes_by_id) if curr_nid_valid else ""
    resolved_loc_nid = (
        db.resolve_node_id_from_location(
            session_id,
            current_loc,
            prefer_facility=False,
            preferred_realm_id=curr_realm_hint or None,
        )
        if (session_id and current_loc)
        else None
    )

    def _is_ancestor_node(ancestor_id: str, descendant_id: str) -> bool:
        cur = str(descendant_id or "")
        seen: set[str] = set()
        while cur and cur not in seen:
            seen.add(cur)
            node_d = nodes_by_id.get(cur)
            if not node_d:
                return False
            parent_d = str(node_d.get("parent_id") or "")
            if parent_d == ancestor_id:
                return True
            cur = parent_d
        return False

    all_node_names = {
        re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u2793\u2795-\u27BF\uFE0F\u200D]+", "", str(n.get("name") or "")).strip().lower()
        for n in nodes_by_id.values()
        if str(n.get("name") or "").strip()
    }

    def _node_matches_location_str(node_id: str, loc_str: str) -> bool:
        node_d = nodes_by_id.get(node_id)
        if not node_d or not loc_str:
            return False
        loc_clean = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u2793\u2795-\u27BF\uFE0F\u200D]+", "", str(loc_str or ""))
        loc_clean = re.sub(r"\s{2,}", " ", loc_clean).strip()
        parts = [p.strip().lower() for p in re.split(r"\s*(?:➔|->|>|/)\s*", loc_clean) if p.strip()]
        if not parts:
            return False
        node_name = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u2793\u2795-\u27BF\uFE0F\u200D]+", "", str(node_d.get("name") or "")).strip().lower()
        if not node_name or node_name != parts[-1]:
            return False
        if len(parts) == 1:
            return True
        ancestor_names: set[str] = set()
        cur = str(node_d.get("parent_id") or "")
        seen: set[str] = set()
        while cur and cur not in seen:
            seen.add(cur)
            anc = nodes_by_id.get(cur)
            if not anc:
                break
            anc_nm = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u2793\u2795-\u27BF\uFE0F\u200D]+", "", str(anc.get("name") or "")).strip().lower()
            if anc_nm:
                ancestor_names.add(anc_nm)
            cur = str(anc.get("parent_id") or "")
        for pref in parts[:-1]:
            if pref not in ancestor_names and pref in all_node_names:
                return False
        return True

    eff_curr_node_id = curr_nid_str
    if resolved_loc_nid:
        res_nid_str = str(resolved_loc_nid).strip()
        if not curr_nid_valid:
            eff_curr_node_id = res_nid_str
        elif res_nid_str != curr_nid_str:
            if not _node_matches_location_str(curr_nid_str, current_loc) and not _is_ancestor_node(res_nid_str, curr_nid_str):
                eff_curr_node_id = res_nid_str
    realm_summary = build_session_realm_summary(
        session_id, eff_curr_node_id, nodes=all_nodes, edges=all_edges
    )
    curr_realm_info = realm_summary.get("current_realm")
    curr_realm_id = str((curr_realm_info or {}).get("realm_id") or "").strip()

    zones_summary = get_zone_summary_tree(
        session_id,
        scen_key,
        current_loc=current_loc,
        char_name=char_name,
        ensure_waypoints=False,
        realm_id=curr_realm_id or None,
    )
    curr_z, curr_p, curr_sub = (
        parse_tiered_location(current_loc, scen_key, session_id=session_id, char_name=char_name)
        if current_loc else ("", "", "")
    )
    fac_zone_id_by_name_lower: dict[str, str] = {}
    for _wn in all_nodes:
        if not isinstance(_wn, dict):
            continue
        _wn_id = _wn.get("node_id")
        if curr_realm_id and _wn_id and get_node_realm_id_in_memory(str(_wn_id), nodes_by_id) != curr_realm_id:
            continue
        if _wn_id and _wn.get("node_type") in ("FACILITY", "ZONE"):
            _wn_nl = str(_wn.get("name") or "").strip().lower()
            if _wn_nl:
                fac_zone_id_by_name_lower.setdefault(_wn_nl, str(_wn_id))
    curr_node = (
        nodes_by_id.get(str(eff_curr_node_id))
        or (db.get_world_node(session_id, eff_curr_node_id) if (session_id and eff_curr_node_id) else None)
    )

    def _is_transit_hub_in_mem(nid: str | None) -> bool:
        if not nid:
            return False
        node_obj = nodes_by_id.get(str(nid))
        if not node_obj:
            return False
        if node_obj.get("is_transit_hub"):
            return True
        p_id = node_obj.get("parent_id")
        if p_id and str(p_id) in nodes_by_id:
            return bool(nodes_by_id[str(p_id)].get("is_transit_hub"))
        return False

    outgoing_edges = db.get_outgoing_edges(session_id, eff_curr_node_id) if (session_id and eff_curr_node_id) else []
    adjacent_node_ids = {e["to_node_id"] for e in outgoing_edges}
    adjacent_parent_ids = {
        str(nodes_by_id[str(nid)]["parent_id"])
        for nid in adjacent_node_ids
        if str(nid) in nodes_by_id and nodes_by_id[str(nid)].get("parent_id")
    }
    player_at_transit_hub = _is_transit_hub_in_mem(eff_curr_node_id) if (session_id and eff_curr_node_id) else False

    fallback_eval_ctx: dict | None = None
    fallback_occ_by_node: dict[str, dict] | None = None
    curr_day: int | None = None
    curr_min: int | None = None

    player_restrained = False
    phys_map: dict | None = None
    if session_id:
        try:
            from mechanics.characters.physical_state import find_player_actor_key, is_actor_restrained
            phys_map = db.get_session_physical_state(session_id)
            if phys_map and isinstance(phys_map.get("actors"), dict):
                pk_m = find_player_actor_key(phys_map["actors"], session_id=session_id)
                if pk_m and is_actor_restrained(phys_map["actors"].get(pk_m) or {}):
                    player_restrained = True
        except Exception:
            pass

    _ts_raw_map = (curr_realm_info or {}).get("time_scale", 1.0) if isinstance(curr_realm_info, dict) else 1.0
    try:
        is_stasis_map = (
            float(1.0 if _ts_raw_map is None else _ts_raw_map) <= 0.0
            or curr_realm_id == SPIRIT_REALM_ID
        )
    except (TypeError, ValueError):
        is_stasis_map = curr_realm_id == SPIRIT_REALM_ID

    travel_weather_ctx: dict | None = None
    if session_id:
        try:
            travel_weather_ctx = build_session_travel_weather_context(
                session_id,
                session if isinstance(session, dict) else None,
                user_id=user_id,
                actor_char=actor_char,
                physical_state=phys_map,
                nodes=all_nodes,
                current_node=curr_node,
                realm_id=curr_realm_id,
                is_temporal_stasis=is_stasis_map,
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            travel_weather_ctx = None

    origin_enclosed_map = is_scene_sheltered_or_indoor(
        session if isinstance(session, dict) else {},
        current_node=curr_node,
        location=current_loc,
        realm_id=curr_realm_id,
    )
    max_weather_delay_seen = 0

    from mechanics.world.waypoints.core import _classify_waypoint_marker
    seen_dest_keys: set[tuple[str, str]] = set()
    public_agency_hq_display: str | None = None

    def _get_agency_hq_display() -> str:
        nonlocal public_agency_hq_display
        if public_agency_hq_display is None:
            public_agency_hq_display = _resolve_public_agency_hq_display_name(session_id, scen_key)
        return public_agency_hq_display

    def _apply_location_weather_eta(
        target_dict: dict,
        *,
        base_minutes: int,
        dest_label: str,
        dest_node_id: str,
        is_same_zone_loc: bool,
        dest_is_transit: bool,
        apply_transit_prefix: bool,
        only_refresh_tag_on_delay: bool,
    ) -> None:
        nonlocal max_weather_delay_seen
        w_delay = 0
        if travel_weather_ctx is not None and not is_same_zone_loc and base_minutes > 0:
            w_eval = evaluate_travel_weather_delay_from_context(
                travel_weather_ctx,
                old_loc=current_loc,
                new_loc=dest_label,
                origin_node_id=eff_curr_node_id or "",
                dest_node_id=dest_node_id,
                is_inter_zone=True,
                is_same_building=False,
                is_origin_enclosed=origin_enclosed_map,
                origin_is_transit_hub=player_at_transit_hub,
                dest_is_transit_hub=dest_is_transit,
            )
            w_delay = int(w_eval.get("delay_minutes") or 0)
        max_weather_delay_seen = max(max_weather_delay_seen, w_delay)
        eff_mins = base_minutes + w_delay
        target_dict["base_travel_minutes"] = base_minutes
        target_dict["travel_minutes"] = eff_mins
        target_dict["weather_delay_minutes"] = w_delay
        target_dict["weather_delayed"] = bool(w_delay > 0)
        eta_tag = target_dict.get("travel_tag")
        if only_refresh_tag_on_delay:
            if w_delay > 0:
                eta_tag = format_travel_eta_tag(eff_mins, is_same_zone=is_same_zone_loc, scen_key=scen_key, is_here=False)
                if apply_transit_prefix and player_at_transit_hub and dest_is_transit and not is_same_zone_loc and "transit" not in eta_tag.lower():
                    target_dict["travel_tag"] = f"Transit • {eta_tag}"
                else:
                    target_dict["travel_tag"] = eta_tag
            return
        if w_delay > 0 or not eta_tag or eta_tag in ("Travel", "Instant Local", "Inter-Zone Travel"):
            eta_tag = format_travel_eta_tag(eff_mins, is_same_zone=is_same_zone_loc, scen_key=scen_key, is_here=False)
        if apply_transit_prefix and player_at_transit_hub and dest_is_transit and not is_same_zone_loc and "transit" not in eta_tag.lower():
            target_dict["travel_tag"] = f"Transit • {eta_tag}"
        else:
            target_dict["travel_tag"] = eta_tag

    enriched_zones = []
    active_quest_destinations = []
    for z in zones_summary:
        z_copy = dict(z)
        z_name = z_copy.get("zone_name", "")
        z_node_id = str(z_copy.get("zone_id") or fac_zone_id_by_name_lower.get(z_name.strip().lower(), ""))
        if z_node_id == "zone_agency_hq":
            hq_disp = _get_agency_hq_display()
            if hq_disp:
                z_copy["display_name"] = hq_disp
        is_same_zone = bool(curr_z and curr_z.lower() == z_name.lower())
        primaries = []
        for p in z_copy.get("primary_locations", []):
            p_copy = dict(p)
            p_copy["is_current_place"] = bool(
                is_same_zone and curr_p and curr_p.lower() == (p_copy.get("name") or "").lower()
            )

            p_node_id = p_copy.get("node_id") or ""
            if not p_node_id:
                p_nm_raw = str(p_copy.get("name") or "")
                if p_nm_raw and not any(sep in p_nm_raw for sep in ("->", "➔", ">", "/")):
                    p_node_id = fac_zone_id_by_name_lower.get(p_nm_raw.strip().lower(), "")
                if not p_node_id:
                    p_node_id = db.resolve_node_id_from_location(
                        session_id,
                        f"{z_name} ➔ {p_nm_raw}",
                        prefer_facility=True,
                        preferred_realm_id=curr_realm_id,
                    )
            node = nodes_by_id.get(p_node_id) if p_node_id else None
            is_transit_hub = bool(node and node.get("is_transit_hub"))
            can_transit_travel = _is_transit_hub_in_mem(p_node_id) if p_node_id else False
            is_adjacent = bool(
                p_node_id and (
                    p_node_id in adjacent_node_ids or
                    p_node_id in adjacent_parent_ids
                )
            )
            can_travel = bool(
                p_copy["is_current_place"]
                or (not player_restrained and (bool(p_node_id) or is_adjacent or (player_at_transit_hub and can_transit_travel) or not all_nodes))
            )

            if p_copy["is_current_place"]:
                p_copy["travel_tag"] = "Here"
                p_copy["base_travel_minutes"] = 0
                p_copy["travel_minutes"] = 0
                p_copy["weather_delay_minutes"] = 0
                p_copy["weather_delayed"] = False
            else:
                base_t_mins = int(p_copy.get("travel_minutes") or (4 if is_same_zone else 15))
                _apply_location_weather_eta(
                    p_copy,
                    base_minutes=base_t_mins,
                    dest_label=str(p_copy.get("value") or f"{z_name} ➔ {p_copy.get('name', '')}"),
                    dest_node_id=str(p_node_id or ""),
                    is_same_zone_loc=is_same_zone,
                    dest_is_transit=can_transit_travel,
                    apply_transit_prefix=True,
                    only_refresh_tag_on_delay=False,
                )

            has_precomputed_access = (
                isinstance(p_copy.get("access_badge"), str)
                and "access_tier" in p_copy
                and bool(p_node_id)
                and str(p_copy.get("node_id") or "") == str(p_node_id)
            )
            if has_precomputed_access:
                access_info = {
                    "access_tier": p_copy.get("access_tier", "open"),
                    "status_badge": p_copy.get("access_badge", "Open"),
                    "curfew_active": p_copy.get("is_curfew_active", False),
                    "schedule_locked": p_copy.get("schedule_locked", False),
                    "is_trespassing": p_copy.get("is_trespassing", False),
                    "is_unlocked": p_copy.get("is_unlocked", False),
                    "scene_residue": p_copy.get("scene_residue") or "",
                }
            elif p_node_id:
                if curr_day is None or curr_min is None:
                    curr_day, curr_min, _ = db.get_session_time(session_id)
                if fallback_eval_ctx is None:
                    fallback_eval_ctx = build_access_eval_context(
                        session_id,
                        scen_key=scen_key,
                        session=session if isinstance(session, dict) else None,
                        all_nodes=all_nodes,
                    )
                access_info = get_node_effective_access_info(
                    session_id,
                    p_node_id,
                    current_day=curr_day,
                    current_minute=curr_min,
                    scen_key=scen_key,
                    session=session if isinstance(session, dict) else None,
                    quest_gate_snapshot=fallback_eval_ctx.get("quest_gate_snapshot"),
                    eval_ctx=fallback_eval_ctx,
                )
            else:
                access_info = {}

            has_precomputed_occ = (
                isinstance(p_copy.get("known_npcs_here"), list)
                and "unmet_activity_count" in p_copy
                and bool(p_node_id)
                and str(p_copy.get("node_id") or "") == str(p_node_id)
            )
            if has_precomputed_occ:
                known_npcs_here = list(p_copy["known_npcs_here"])
                unmet_activity_count = p_copy["unmet_activity_count"]
            elif p_node_id:
                if fallback_occ_by_node is None:
                    if curr_day is None or curr_min is None:
                        curr_day, curr_min, _ = db.get_session_time(session_id)
                    fallback_occ_by_node = build_location_occupancy_index(
                        session_id,
                        scen_key=scen_key,
                        curr_day=curr_day,
                        curr_min=curr_min,
                        node_by_id=nodes_by_id,
                        rendezvous_commitments=None,
                        session=session if isinstance(session, dict) else None,
                        curr_node_id=str(eff_curr_node_id or ""),
                    )
                occ_data = fallback_occ_by_node.get(p_node_id, {"known_npcs": [], "unmet_count": 0})
                known_npcs_here = list(occ_data["known_npcs"])
                unmet_activity_count = occ_data["unmet_count"]
            else:
                known_npcs_here = []
                unmet_activity_count = 0

            p_copy["node_id"] = p_node_id or ""
            if str(p_node_id or "") == "loc_agency_hq":
                hq_disp = _get_agency_hq_display()
                if hq_disp:
                    p_copy["display_name"] = hq_disp
            p_copy["is_transit_hub"] = is_transit_hub
            p_copy["is_adjacent"] = is_adjacent
            p_copy["can_travel"] = can_travel
            p_copy["access_tier"] = access_info.get("access_tier", "open")
            p_copy["access_badge"] = access_info.get("status_badge", "Open")
            p_copy["is_curfew_active"] = access_info.get("curfew_active", False)
            p_copy["schedule_locked"] = access_info.get("schedule_locked", False)
            p_copy["is_trespassing"] = access_info.get("is_trespassing", False)
            p_copy["is_unlocked"] = access_info.get("is_unlocked", False)
            p_copy["scene_residue"] = access_info.get("scene_residue") or p_copy.get("scene_residue") or ""
            p_copy["known_npcs_here"] = known_npcs_here
            p_copy["known_npcs_total"] = len(known_npcs_here)
            p_copy["unmet_activity_count"] = unmet_activity_count
            p_copy.setdefault("room_tree", [])
            p_copy.setdefault("total_room_count", 0)
            p_copy.setdefault("feature_icons", [])
            p_copy.setdefault("known_npcs_by_room", [])
            if p_copy.get("is_unpurchased_realty") or str(p_copy.get("access_badge") or "").startswith("For Sale"):
                p_copy["is_unpurchased_realty"] = True
                p_copy["sub_locations"] = []
                p_copy["sub_location_details"] = []
                p_copy["room_tree"] = []
                p_copy["total_room_count"] = 0
                p_copy["known_npcs_by_room"] = []
                p_copy["direct_quest_markers"] = list(p_copy.get("quest_markers") or [])
                p_copy["direct_quest_tag"] = p_copy.get("quest_tag", "")
                p_copy["sub_quest_count"] = 0
                p_copy["sub_quest_tags"] = []

            primaries.append(p_copy)

            enriched_by_nid: dict[str, dict] = {}
            _eta_sync_keys = (
                "base_travel_minutes",
                "travel_minutes",
                "weather_delay_minutes",
                "weather_delayed",
                "travel_tag",
            )

            def _record_quest_dest_for_room(room_dict: dict) -> None:
                sub_name = room_dict.get("name", "")
                sub_val = room_dict.get("value") or f"{z_name} ➔ {p_copy.get('name', '')} ➔ {sub_name}"
                for qm in (room_dict.get("quest_markers") or []):
                    m_kind, m_tag = _classify_waypoint_marker(qm)
                    dest_key = (sub_val, qm)
                    if dest_key in seen_dest_keys:
                        continue
                    seen_dest_keys.add(dest_key)
                    active_quest_destinations.append({
                        "zone_name": z_name,
                        "place_name": p_copy.get("name", ""),
                        "place_display_name": p_copy.get("display_name") or p_copy.get("name", ""),
                        "sub_name": sub_name,
                        "node_id": str(room_dict.get("node_id") or ""),
                        "space_role": str(room_dict.get("space_role") or "room"),
                        "value": sub_val,
                        "marker": qm,
                        "quest_tag": m_tag or room_dict.get("quest_tag") or p_copy.get("quest_tag", ""),
                        "quest_kind": m_kind or room_dict.get("quest_kind") or "",
                        "is_current_place": bool(room_dict.get("is_current_room")),
                        "is_current_room": bool(room_dict.get("is_current_room")),
                        "is_transit_hub": bool(room_dict.get("is_transit_hub") or is_transit_hub),
                        "can_travel": can_travel,
                        "travel_tag": room_dict.get("travel_tag") or p_copy.get("travel_tag", ""),
                        "travel_minutes": room_dict.get("travel_minutes", p_copy.get("travel_minutes", 0)),
                        "base_travel_minutes": room_dict.get("base_travel_minutes", p_copy.get("base_travel_minutes", 0)),
                        "weather_delay_minutes": room_dict.get("weather_delay_minutes", p_copy.get("weather_delay_minutes", 0)),
                        "weather_delayed": bool(room_dict.get("weather_delayed", p_copy.get("weather_delayed", False))),
                    })

            def _enrich_room_node(raw_node: dict) -> dict:
                node_copy = dict(raw_node)
                sub_is_here = bool(node_copy.get("is_current_room"))
                sub_base = 0 if sub_is_here else int(node_copy.get("travel_minutes", p_copy.get("base_travel_minutes", 0)) or 0)
                sub_nid = str(node_copy.get("node_id") or p_node_id or "")
                sub_is_transit = bool(
                    node_copy.get("is_transit_hub")
                    or (_is_transit_hub_in_mem(sub_nid) if sub_nid else False)
                    or can_transit_travel
                )
                if sub_is_here:
                    node_copy["base_travel_minutes"] = 0
                    node_copy["weather_delay_minutes"] = 0
                    node_copy["weather_delayed"] = False
                    node_copy["travel_minutes"] = 0
                    node_copy["travel_tag"] = "Here"
                else:
                    _apply_location_weather_eta(
                        node_copy,
                        base_minutes=sub_base,
                        dest_label=str(node_copy.get("value") or f"{z_name} ➔ {p_copy.get('name', '')} ➔ {node_copy.get('name', '')}"),
                        dest_node_id=sub_nid,
                        is_same_zone_loc=is_same_zone,
                        dest_is_transit=sub_is_transit,
                        apply_transit_prefix=True,
                        only_refresh_tag_on_delay=True,
                    )
                if node_copy.get("known_npcs_total") is None:
                    node_copy["known_npcs_total"] = len(node_copy.get("known_npcs_here") or [])
                raw_children = node_copy.get("children") or []
                if node_copy.get("unit_interior_hidden"):
                    node_copy["children"] = []
                else:
                    node_copy["children"] = [
                        _enrich_room_node(ch) if isinstance(ch, dict) else ch
                        for ch in raw_children
                    ]
                if sub_nid:
                    enriched_by_nid[sub_nid] = node_copy
                _record_quest_dest_for_room(node_copy)
                return node_copy

            if p_copy.get("room_tree"):
                p_copy["room_tree"] = [
                    _enrich_room_node(rn) if isinstance(rn, dict) else rn
                    for rn in (p_copy.get("room_tree") or [])
                ]

            sub_details_updated: list[dict] = []
            for raw_sub in (p_copy.get("sub_location_details") or []):
                if not isinstance(raw_sub, dict):
                    sub_details_updated.append(raw_sub)
                    continue
                sub = dict(raw_sub)
                sub_nid_key = str(sub.get("node_id") or "")
                if sub_nid_key and sub_nid_key in enriched_by_nid:
                    enr = enriched_by_nid[sub_nid_key]
                    for _ek in _eta_sync_keys:
                        if _ek in enr:
                            sub[_ek] = enr[_ek]
                    if "known_npcs_total" in enr:
                        sub["known_npcs_total"] = enr["known_npcs_total"]
                else:
                    if sub.get("known_npcs_total") is None:
                        sub["known_npcs_total"] = len(sub.get("known_npcs_here") or [])
                    sub_is_here = bool(sub.get("is_current_room"))
                    sub_base = 0 if sub_is_here else int(sub.get("travel_minutes", p_copy.get("base_travel_minutes", 0)) or 0)
                    sub_nid = sub_nid_key or str(p_node_id or "")
                    sub_is_transit = bool(
                        sub.get("is_transit_hub")
                        or (_is_transit_hub_in_mem(sub_nid) if sub_nid else False)
                        or can_transit_travel
                    )
                    if sub_is_here:
                        sub["base_travel_minutes"] = 0
                        sub["weather_delay_minutes"] = 0
                        sub["weather_delayed"] = False
                        sub["travel_minutes"] = 0
                        sub["travel_tag"] = "Here"
                    else:
                        _apply_location_weather_eta(
                            sub,
                            base_minutes=sub_base,
                            dest_label=str(sub.get("value") or f"{z_name} ➔ {p_copy.get('name', '')} ➔ {sub.get('name', '')}"),
                            dest_node_id=sub_nid,
                            is_same_zone_loc=is_same_zone,
                            dest_is_transit=sub_is_transit,
                            apply_transit_prefix=True,
                            only_refresh_tag_on_delay=True,
                        )
                    _record_quest_dest_for_room(sub)
                sub_details_updated.append(sub)
            if p_copy.get("sub_location_details"):
                p_copy["sub_location_details"] = sub_details_updated

            direct_qms = (
                p_copy["direct_quest_markers"]
                if "direct_quest_markers" in p_copy
                else (p_copy.get("quest_markers") or [])
            )
            place_val = p_copy.get("value") or f"{z_name} ➔ {p_copy.get('name', '')}"
            for qm in direct_qms:
                m_kind, m_tag = _classify_waypoint_marker(qm)
                dest_key = (place_val, qm)
                if dest_key in seen_dest_keys:
                    continue
                seen_dest_keys.add(dest_key)
                active_quest_destinations.append({
                    "zone_name": z_name,
                    "place_name": p_copy.get("name", ""),
                    "place_display_name": p_copy.get("display_name") or p_copy.get("name", ""),
                    "sub_name": "",
                    "value": place_val,
                    "marker": qm,
                    "quest_tag": m_tag or p_copy.get("direct_quest_tag") or p_copy.get("quest_tag", ""),
                    "quest_kind": m_kind or "",
                    "is_current_place": p_copy["is_current_place"],
                    "is_current_room": False,
                    "is_transit_hub": is_transit_hub,
                    "can_travel": can_travel,
                    "travel_tag": p_copy.get("travel_tag", ""),
                    "travel_minutes": p_copy.get("travel_minutes", 0),
                    "base_travel_minutes": p_copy.get("base_travel_minutes", 0),
                    "weather_delay_minutes": p_copy.get("weather_delay_minutes", 0),
                    "weather_delayed": bool(p_copy.get("weather_delayed", False)),
                })
        primaries.sort(
            key=lambda item: (
                0 if item.get("is_current_place") else 1,
                0 if (item.get("quest_markers") or item.get("quest_tag")) else 1,
                (item.get("name") or "").lower(),
            )
        )
        z_copy["primary_locations"] = primaries
        if is_same_zone:
            z_copy["base_travel_minutes"] = 0
            z_copy["travel_minutes"] = 0
            z_copy["weather_delay_minutes"] = 0
            z_copy["weather_delayed"] = False
        else:
            non_here_primaries = [item for item in primaries if not item.get("is_current_place")]
            if non_here_primaries:
                fastest_p = min(non_here_primaries, key=lambda item: int(item.get("travel_minutes") or 0))
                z_base = int(fastest_p.get("base_travel_minutes") or fastest_p.get("travel_minutes") or 15)
                z_delay = int(fastest_p.get("weather_delay_minutes") or 0)
                z_eff = int(fastest_p.get("travel_minutes") or (z_base + z_delay))
                z_copy["base_travel_minutes"] = z_base
                z_copy["weather_delay_minutes"] = z_delay
                z_copy["weather_delayed"] = bool(z_delay > 0)
                z_copy["travel_minutes"] = z_eff
                if z_delay > 0:
                    z_copy["travel_tag"] = format_travel_eta_tag(z_eff, is_same_zone=False, scen_key=scen_key, is_here=False)
            else:
                z_base = int(z_copy.get("travel_minutes") or 15)
                z_transit = _is_transit_hub_in_mem(z_node_id) if z_node_id else False
                _apply_location_weather_eta(
                    z_copy,
                    base_minutes=z_base,
                    dest_label=z_name,
                    dest_node_id=z_node_id,
                    is_same_zone_loc=False,
                    dest_is_transit=z_transit,
                    apply_transit_prefix=False,
                    only_refresh_tag_on_delay=True,
                )
        enriched_zones.append(z_copy)

    enriched_zones.sort(
        key=lambda item: (
            0 if item.get("is_current") else 1,
            0 if (item.get("quest_count", 0) > 0 or any("Quest" in t or "Climax" in t or "Bounty" in t or "Meetup" in t for t in (item.get("active_tags") or []))) else 1,
            (item.get("zone_name") or "").lower(),
        )
    )

    realm_gateways = list(realm_summary.get("realm_gateways") or [])
    off_realm_quest_destinations: list[dict] = []
    if curr_realm_id and session_id:
        try:
            raw_wps = db.get_all_session_active_waypoints(session_id) or []
        except Exception:
            raw_wps = []
        off_by_ap: dict[tuple[str, str], dict] = {}
        ap_counts: dict[tuple[str, str], int] = {}
        ap_unique_counts: dict[str, int] = {}
        nearest_ap_cache: dict[str, dict | None] = {}
        for wp in raw_wps:
            wp_nid = str(wp.get("target_node_id") or "").strip()
            wp_loc = str(wp.get("target_location") or "").strip()
            if not wp_nid and wp_loc:
                wp_nid = str(db.resolve_node_id_from_location(session_id, wp_loc, prefer_facility=False) or "")
            if not wp_nid or wp_nid not in nodes_by_id:
                continue
            wp_realm_id = get_node_realm_id_in_memory(wp_nid, nodes_by_id)
            if not wp_realm_id or wp_realm_id == curr_realm_id:
                continue
            wp_r_node = nodes_by_id.get(wp_realm_id)
            wp_r_rules = get_realm_rules(wp_r_node)
            if wp_r_rules.get("is_hidden"):
                continue
            ap_match = next(
                (gw for gw in realm_gateways if gw.get("target_realm_id") == wp_realm_id),
                None,
            )
            if not ap_match and eff_curr_node_id:
                if wp_realm_id not in nearest_ap_cache:
                    nearest_ap_cache[wp_realm_id] = find_nearest_access_point_for_realm(
                        session_id, str(eff_curr_node_id), wp_realm_id
                    )
                near_ap = nearest_ap_cache[wp_realm_id]
                if near_ap:
                    ap_nid_n = str(near_ap.get("access_point_node_id") or near_ap.get("node_id") or "")
                    ap_match = {
                        "access_point_node_id": ap_nid_n,
                        "access_point_name": str(near_ap.get("access_point_name") or ap_nid_n),
                        "access_point_location": _format_tiered_location_in_memory(ap_nid_n, nodes_by_id) if ap_nid_n else "",
                        "target_realm_id": wp_realm_id,
                        "target_realm_name": str((wp_r_node or {}).get("name") or wp_realm_id),
                        "icon": str(near_ap.get("icon") or "🌀"),
                    }
            ap_nid_raw = str((ap_match or {}).get("access_point_node_id") or "")
            ap_nid_key = ap_nid_raw or f"unknown:{wp_realm_id}"
            pair_key = (ap_nid_key, wp_realm_id)
            if ap_nid_raw:
                ap_counts[(ap_nid_raw, wp_realm_id)] = ap_counts.get((ap_nid_raw, wp_realm_id), 0) + 1
                ap_unique_counts[ap_nid_raw] = ap_unique_counts.get(ap_nid_raw, 0) + 1
            group = off_by_ap.setdefault(
                pair_key,
                {
                    "access_point_node_id": ap_nid_raw,
                    "access_point_name": (ap_match or {}).get("access_point_name") or "Access Point",
                    "access_point_location": (ap_match or {}).get("access_point_location") or "",
                    "target_realm_id": wp_realm_id,
                    "target_realm_name": str((wp_r_node or {}).get("name") or wp_realm_id),
                    "icon": (ap_match or {}).get("icon") or "🌀",
                    "objective_count": 0,
                    "markers": [],
                },
            )
            group["objective_count"] += 1
            lbl = str(wp.get("stage_label") or wp.get("quest_title") or "Off-realm objective")
            if lbl not in group["markers"]:
                group["markers"].append(lbl)
        for gw in realm_gateways:
            ap_id = str(gw.get("access_point_node_id") or "")
            t_rid = str(gw.get("target_realm_id") or "")
            if gw.get("action_kind") == "recall_starship":
                gw["off_realm_objective_count"] = 0
            elif ap_id and t_rid and (ap_id, t_rid) in ap_counts:
                gw["off_realm_objective_count"] = ap_counts[(ap_id, t_rid)]
        off_realm_quest_destinations = list(off_by_ap.values())

        # Attach gateway metadata directly onto matching Access Point facilities/rooms in current realm
        gw_by_node: dict[str, list[dict]] = {}
        for gw in realm_gateways:
            ap_id = str(gw.get("access_point_node_id") or "")
            if ap_id:
                gw_by_node.setdefault(ap_id, []).append(gw)
        for z_it in enriched_zones:
            for p_it in (z_it.get("primary_locations") or []):
                p_nid_g = str(p_it.get("node_id") or "")
                p_gws = list(gw_by_node.get(p_nid_g, []))
                seen_gw_nids: set[str] = {p_nid_g} if p_nid_g in gw_by_node else set()
                node_obj_cnt = ap_unique_counts.get(p_nid_g, 0)

                def _attach_gateways_recursive(tree_nodes: list[dict]) -> None:
                    nonlocal node_obj_cnt
                    for t_it in tree_nodes:
                        if not isinstance(t_it, dict):
                            continue
                        t_nid_g = str(t_it.get("node_id") or "")
                        if t_nid_g and t_nid_g in gw_by_node:
                            t_it["gateways"] = gw_by_node[t_nid_g]
                            if t_nid_g not in seen_gw_nids:
                                seen_gw_nids.add(t_nid_g)
                                p_gws.extend(gw_by_node[t_nid_g])
                                node_obj_cnt += ap_unique_counts.get(t_nid_g, 0)
                        _attach_gateways_recursive(t_it.get("children") or [])

                _attach_gateways_recursive(p_it.get("room_tree") or [])
                for s_it in (p_it.get("sub_location_details") or []):
                    s_nid_g = str(s_it.get("node_id") or "")
                    if s_nid_g in gw_by_node:
                        s_it["gateways"] = gw_by_node[s_nid_g]
                        if s_nid_g not in seen_gw_nids:
                            seen_gw_nids.add(s_nid_g)
                            p_gws.extend(gw_by_node[s_nid_g])
                            node_obj_cnt += ap_unique_counts.get(s_nid_g, 0)
                if p_gws:
                    p_it["gateways"] = p_gws
                    p_it["off_realm_objective_count"] = node_obj_cnt

    _tw_front = (travel_weather_ctx or {}).get("active_front") if isinstance(travel_weather_ctx, dict) else None
    weather_travel_summary = {
        "intensity": str((travel_weather_ctx or {}).get("intensity") or "balanced"),
        "weather_archetype": str((travel_weather_ctx or {}).get("weather_archetype") or "clear"),
        "active_front_id": str((_tw_front or {}).get("id") or "") if isinstance(_tw_front, dict) else "",
        "active_front_name": str((_tw_front or {}).get("name") or "") if isinstance(_tw_front, dict) else "",
        "max_delay_minutes": int(max_weather_delay_seen),
        "has_weather_delays": bool(max_weather_delay_seen > 0),
    }

    curr_roles = get_node_hierarchy_roles_in_memory(eff_curr_node_id, nodes_by_id) if eff_curr_node_id else {}
    current_drill_path = {
        "zone_name": str((curr_roles.get("zone") or curr_roles.get("realm") or {}).get("name") or curr_z or ""),
        "facility_node_id": str((curr_roles.get("facility") or {}).get("node_id") or ""),
        "unit_node_id": str((curr_roles.get("unit") or {}).get("node_id") or ""),
        "room_node_id": str((curr_roles.get("room") or {}).get("node_id") or ""),
    }

    return {
        "session_id": session_id,
        "scenario": scen_key,
        "current_location": current_loc,
        "current_node_id": eff_curr_node_id or "",
        "current_node": curr_node,
        "current_drill_path": current_drill_path,
        "player_at_transit_hub": player_at_transit_hub,
        "outgoing_edges": outgoing_edges,
        "current_zone": curr_z,
        "current_primary": curr_p,
        "current_sub": curr_sub,
        "can_travel": not player_restrained,
        "travel_blocked_reason": "You are currently restrained and cannot fast travel." if player_restrained else "",
        "zones": enriched_zones,
        "active_quest_destinations": active_quest_destinations,
        "weather_travel_summary": weather_travel_summary,
        "current_realm": curr_realm_info,
        "show_realm_badge": bool(realm_summary.get("show_realm_badge")),
        "visible_realm_count": int(realm_summary.get("visible_realm_count") or 0),
        "realm_gateways": realm_gateways,
        "off_realm_quest_destinations": off_realm_quest_destinations,
    }


def _locations_seed_needed(session_id: int, scen_key: str, current_loc: str, char_name: str = "") -> bool:
    """Read-only check whether GET /api/locations needs to acquire the session lock to seed missing nodes/waypoints."""
    if not session_id:
        return False
    with db.ReadUnitOfWork():
        _, _, _, _, pending_seeds, needs_wp = _inspect_location_seeding(
            session_id,
            scen_key,
            current_loc,
            char_name,
            check_missing_wp_table=True,
        )
        return bool(needs_wp or pending_seeds)


def _build_locations_payload_readonly(
    session_id: int,
    scen_key: str,
    current_loc: str,
    char_name: str,
    *,
    user_id: int | None = None,
    actor_char: dict | None = None,
) -> dict:
    with db.ReadUnitOfWork():
        return _build_locations_payload(
            session_id,
            scen_key,
            current_loc,
            char_name,
            user_id=user_id,
            actor_char=actor_char,
        )


@router.get("/api/locations/{session_id}")
async def get_world_map_locations(session_id: int, user_id: int | None = None, request: Request = None):
    """Returns the 3-tiered discovered World Map hierarchy (Zones -> Primary Locations -> Sub-Areas) with travel tags and quest badges."""
    user_id = user_id if isinstance(user_id, (int, str)) and not isinstance(user_id, bool) else None
    valid_uid = int(user_id) if isinstance(user_id, int) or (isinstance(user_id, str) and user_id.isdigit()) else None
    session, eff_uid = await verify_session_participant(request, session_id, valid_uid)

    scen_key = session.get("scenario", "fantasy")
    current_loc = session.get("current_location") or ""
    lookup_uid = valid_uid or eff_uid or session.get("host_user_id")
    char_row = (
        (
            await adb(db.get_character, lookup_uid, session_id=session_id)
            or await adb(db.get_character, lookup_uid)
        )
        if lookup_uid
        else None
    )
    char_name = char_row.get("name", "") if char_row else ""

    if await adb(_locations_seed_needed, session_id, scen_key, current_loc, char_name):
        try:
            async with distributed_session_lock(session_id):
                fresh_sess = await adb(db.get_session, session_id)
                if isinstance(fresh_sess, dict):
                    scen_key = fresh_sess.get("scenario", scen_key)
                    current_loc = fresh_sess.get("current_location") or ""
                await adb(
                    _seed_missing_locations_and_waypoints,
                    session_id,
                    scen_key,
                    current_loc,
                    char_name,
                )
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            log.debug("Skipping Atlas opportunistic seed while session %s lock is busy: %s", session_id, exc.detail)
    return await adb(
        _build_locations_payload_readonly,
        session_id,
        scen_key,
        current_loc,
        char_name,
        user_id=lookup_uid,
        actor_char=char_row,
    )
