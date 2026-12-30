"""Discreet vs. Private Relocation Engine (Layer 2).

Belongs here: 3-tier relocation destination search (Discreet alcove/booth/room vs. Private
dwelling/suite), 3-axis deterministic weighted private selection, heating-up detection,
on-shift DC modifiers, campus lockdown filtering, and Phase2Choice builders.
Does not belong here: FastAPI routes (`api/`), LLM prompt formatting (`game_engine/prompts/`),
or persistence schema changes (`db/`).
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
import hashlib
import heapq
import json
import re
from typing import Any, Optional

import db
from content import scenario_data
from mechanics.characters.physical_state.venues_barriers import classify_venue_privacy_tier
from mechanics.intimacy import (
    compute_with_you_comfort,
    normalize_demeanor_id,
    normalize_dynamic_id,
    normalize_openness_tier,
)

from .constants import (
    SECLUDED_LOCATION_KEYWORDS,
    SECLUDED_PROP_KEYWORDS,
    SECLUDED_SIBLING_NAME_KEYWORDS,
    SECRET_CONTEXT_ACTION_KEYWORDS,
)
from .hierarchy import format_tiered_location_string, parse_tiered_location
from .realms import get_node_realm_id_in_memory, parse_node_state_json
from .realty_catalog import resolve_realty_entry, resolve_starter_quarters_spec
from .room_tree import (
    CONTAINER_SPACE_ROLES,
    get_dynamic_alcove_eligibility,
    get_node_space_role,
    get_owning_unit_in_memory,
    is_suite_paid_grace_valid,
    is_unit_interior_hidden,
    synthesize_alcove_fallback_name,
)
from .residences import (
    SHARED_ABSTRACT_RESIDENCE_NODE,
    get_player_owned_or_starter_property_for_node,
    is_unpurchased_realty_node,
    resolve_agent_residence_blueprint,
)
from .seeds import is_school_scenario

_ROMANTIC_ACTION_INTENTS = frozenset({"affection_touch", "intimate_act", "romantic_confession"})
_ROMANTIC_ACTION_SUB_INTENTS = frozenset({
    "flirt", "flirt_chemistry", "romantic_warm", "kiss", "foreplay",
    "cuddle", "embrace", "hold_hands", "affection", "make_out",
})
_WARM_STAGES = frozenset({"S1", "S2", "S3", "S4", "S5"})
_PRIVATE_SULTRY_DEMEANORS = frozenset({"sultry", "ardent", "candid"})
_PRIVATE_GENTLE_DEMEANORS = frozenset({"bashful", "tender", "composed"})
_PRIVATE_ASSERTIVE_DYNAMICS = frozenset({"voracious", "commanding", "provocateur"})
_PRIVATE_SOFT_DYNAMICS = frozenset({"unhurried", "surrendering", "devoted"})


def _safe_partner_key(partner_name: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(partner_name or "").lower().strip())


def _safe_parse_json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip().startswith("{"):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, Mapping):
                return dict(parsed)
        except Exception:
            return {}
    return {}


def _is_deflected_recently(
    sess_dict: Mapping[str, Any],
    partner_name: str,
    *,
    tier: str,
) -> bool:
    """Check 180-minute deflection cooldown separately for discreet vs private tiers."""
    extra = sess_dict.get("extra") if isinstance(sess_dict.get("extra"), Mapping) else {}
    p_key = _safe_partner_key(partner_name)
    if not p_key:
        return False
    c_day = int(sess_dict.get("current_day") or 1)
    c_min = int(sess_dict.get("current_minute") or 480)
    keys = (
        (f"discreet_deflected_{p_key}", f"privacy_deflected_{p_key}")
        if tier == "discreet"
        else (f"private_deflected_{p_key}",)
    )
    for k in keys:
        defl = extra.get(k)
        if defl and isinstance(defl, (list, tuple)) and len(defl) == 2:
            d_day, d_min = int(defl[0] or 0), int(defl[1] or 0)
            if d_day == c_day and (c_min - d_min) < 180:
                return True
    return False


def _load_nodes_and_realm(
    session_id: int,
    curr_node_id: str,
    *,
    graph_view: Any = None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], str]:
    all_nodes: list[dict[str, Any]] = []
    if graph_view is not None and getattr(graph_view, "nodes_by_id", None):
        all_nodes = [dict(v) for v in graph_view.nodes_by_id.values() if isinstance(v, Mapping)]
    elif session_id:
        try:
            all_nodes = [dict(n) for n in (db.get_session_world_nodes(int(session_id)) or []) if isinstance(n, Mapping)]
        except Exception:
            all_nodes = []
    node_map = {str(n.get("node_id") or "").strip(): n for n in all_nodes if n.get("node_id")}
    curr_realm_id = (
        str(get_node_realm_id_in_memory(curr_node_id, node_map) or "").strip()
        if (curr_node_id and curr_node_id in node_map)
        else ""
    )
    return all_nodes, node_map, curr_realm_id


def _resolve_ancestor_of_type(
    node_id: str,
    node_map: Mapping[str, Mapping[str, Any]],
    target_type: str,
) -> Optional[dict[str, Any]]:
    cur_id = str(node_id or "").strip()
    seen: set[str] = set()
    target_up = str(target_type or "").upper()
    while cur_id and cur_id not in seen:
        seen.add(cur_id)
        node = node_map.get(cur_id)
        if not isinstance(node, Mapping):
            break
        if str(node.get("node_type") or "").upper() == target_up:
            return dict(node)
        cur_id = str(node.get("parent_id") or "").strip()
    return None


def _is_danger_zone(
    location_name: str,
    node_id: str,
    session_id: int,
    sess_dict: Mapping[str, Any],
) -> bool:
    try:
        from mechanics.combat.enemy_profiles import is_anomalous_danger_zone

        return bool(
            is_anomalous_danger_zone(
                location_name=location_name,
                location_id=node_id,
                current_minute=int(sess_dict.get("current_minute") or 720),
                session_id=int(session_id),
                scen_key=str(sess_dict.get("scenario") or "high_school_drama"),
                turn_count=None,
            )
        )
    except Exception:
        return False


def _is_node_hidden_unrevealed(node: Mapping[str, Any], state_meta: Mapping[str, Any]) -> bool:
    if bool(node.get("is_hidden")) and not bool(state_meta.get("discovered", False)):
        return True
    if bool(state_meta.get("is_hidden")) and not bool(state_meta.get("discovered", False)):
        return True
    return False


def _is_node_open_now(
    session_id: int,
    node_id: str,
    *,
    curr_day: int,
    curr_min: int,
    scen_key: str,
    sess_dict: Mapping[str, Any],
    eval_ctx: Any = None,
) -> tuple[bool, dict[str, Any]]:
    from .access_gate import get_node_effective_access_info

    try:
        acc = get_node_effective_access_info(
            int(session_id),
            str(node_id),
            current_day=curr_day,
            current_minute=curr_min,
            scen_key=scen_key,
            session=dict(sess_dict) if isinstance(sess_dict, Mapping) else None,
            eval_ctx=eval_ctx,
        )
    except Exception:
        return True, {"is_unlocked": False, "access_tier": "open"}
    if acc.get("is_unlocked"):
        return True, acc
    if str(acc.get("access_tier") or "open").lower() == "open" and not acc.get("curfew_active") and not acc.get("schedule_locked"):
        return True, acc
    return False, acc


def _is_partner_on_active_shift(
    session_id: int,
    partner_name: str,
    contact: Optional[Mapping[str, Any]],
    sess_dict: Mapping[str, Any],
) -> tuple[bool, str]:
    """Return (on_shift, work_node_id) using the anchor schedule engine."""
    if not session_id or not partner_name:
        return False, ""
    try:
        from mechanics.world.presence.anchor_schedule import is_npc_on_active_shift

        roster_row = db.get_world_roster_npc(int(session_id), partner_name, include_legacy_rosters=False)
        eff_npc: dict[str, Any] = {}
        if isinstance(contact, Mapping):
            eff_npc.update(contact)
        if isinstance(roster_row, Mapping):
            for k, v in roster_row.items():
                if v is not None and v != "":
                    eff_npc[k] = v
        if not eff_npc:
            return False, ""
        curr_day = int(sess_dict.get("current_day") or 1)
        curr_min = int(sess_dict.get("current_minute") or 480)
        scen_key = str(sess_dict.get("scenario") or "fantasy")
        on_sh, work_nid = is_npc_on_active_shift(
            eff_npc,
            current_minute=curr_min,
            current_day=curr_day,
            scen_key=scen_key,
            session_id=int(session_id),
        )
        return bool(on_sh), str(work_nid or "")
    except Exception:
        return False, ""


def _is_campus_lockdown_active(
    session_id: int,
    curr_node: Optional[Mapping[str, Any]],
    node_map: Mapping[str, Mapping[str, Any]],
    sess_dict: Mapping[str, Any],
    scen_key: str,
) -> bool:
    """True when a Student player is currently on campus during weekday class hours without a pass."""
    if not (is_school_scenario(scen_key) or scenario_data.is_anomalous_high_school_scenario(scen_key)):
        return False
    try:
        from mechanics.characters.rosters.origin_mode import is_adult_ahs_operative_fail_closed
        from mechanics.world.locations.access_gate import can_exit_campus_during_school
        from mechanics.world.presence.world_schedule import is_campus_node_or_location

        if is_adult_ahs_operative_fail_closed(dict(sess_dict), session_id=session_id, scen_key=scen_key):
            return False
        curr_day = int(sess_dict.get("current_day") or 1)
        safe_min = int(sess_dict.get("current_minute") or 480) % 1440
        curr_parent = (
            dict(node_map[str(curr_node["parent_id"])])
            if (isinstance(curr_node, Mapping) and curr_node.get("parent_id") and str(curr_node["parent_id"]) in node_map)
            else None
        )
        curr_loc_str = str(sess_dict.get("current_location") or (curr_node.get("name") if curr_node else "") or "")
        if not is_campus_node_or_location(
            dict(curr_node) if isinstance(curr_node, Mapping) else None,
            curr_parent,
            location_str=curr_loc_str,
            session_id=session_id,
            scen_key=scen_key,
        ):
            return False
        has_pass = (
            int(sess_dict.get("infirmary_pass_day") or 0) >= curr_day
            or int(sess_dict.get("excused_pass_day") or 0) >= curr_day
            or bool(sess_dict.get("has_excused_pass"))
        )
        if not has_pass and session_id:
            try:
                gate_st = db.get_world_node_state(int(session_id), "loc_school_gate") or {}
                if int(gate_st.get("truancy_unlocked_day") or 0) >= curr_day:
                    has_pass = True
            except Exception:
                pass
        exit_eval = can_exit_campus_during_school(safe_min, has_excused_pass=has_pass, stealth_mode=False)
        return not bool(exit_eval.get("allowed", True))
    except Exception:
        return False


def _node_is_on_campus(
    session_id: int,
    node: Mapping[str, Any],
    node_map: Mapping[str, Mapping[str, Any]],
    scen_key: str,
    location_str: str = "",
) -> bool:
    try:
        from mechanics.world.presence.world_schedule import is_campus_node_or_location

        parent = (
            dict(node_map[str(node["parent_id"])])
            if (node.get("parent_id") and str(node["parent_id"]) in node_map)
            else None
        )
        return bool(
            is_campus_node_or_location(
                dict(node),
                parent,
                location_str=location_str or str(node.get("name") or ""),
                session_id=session_id,
                scen_key=scen_key,
            )
        )
    except Exception:
        return False


def _format_node_tiered_loc(
    session_id: int,
    node: Mapping[str, Any],
    node_map: Mapping[str, Mapping[str, Any]],
    *,
    fallback_zone: str = "",
    fallback_fac: str = "",
) -> str:
    nid = str(node.get("node_id") or "").strip()
    if session_id and nid:
        try:
            fmt = str(db.format_node_tiered_location(int(session_id), nid) or "").strip()
            if fmt:
                return fmt
        except Exception:
            pass
    fac = _resolve_ancestor_of_type(nid, node_map, "FACILITY")
    zn = _resolve_ancestor_of_type(nid, node_map, "ZONE")
    return format_tiered_location_string(
        str((zn or {}).get("name") or fallback_zone or ""),
        str((fac or {}).get("name") or fallback_fac or ""),
        str(node.get("name") or ""),
    )


def _lookup_partner_contact(session_id: int, partner_name: str) -> Optional[dict[str, Any]]:
    if not session_id or not partner_name:
        return None
    p_low = partner_name.strip().lower()
    try:
        contacts = db.get_contacts(int(session_id), resolve_relations=False, ensure_scene=False) or []
        return next(
            (dict(c) for c in contacts if isinstance(c, Mapping) and str(c.get("name") or "").strip().lower() == p_low),
            None,
        )
    except Exception:
        return None


def _is_action_check_failed(action: Mapping[str, Any]) -> bool:
    if action.get("success") is False:
        return True
    chk = action.get("check")
    if chk is None:
        return False
    if isinstance(chk, Mapping):
        if chk.get("succeeded") is False:
            return True
        tier = str(chk.get("tier") or "").strip().lower()
    else:
        if getattr(chk, "succeeded", True) is False:
            return True
        tier = str(getattr(chk, "tier", "") or "").strip().lower()
    return tier in ("fail", "failure", "crit_fail", "critical_failure")


def is_conversation_heating_up(
    session: Mapping[str, Any] | None,
    contact: Optional[Mapping[str, Any]] = None,
    *,
    actions: list | None = None,
    drive_state: Optional[Mapping[str, Any]] = None,
    stage_code: Optional[str] = None,
) -> bool:
    """Return True when SFW or NSFW conversation carries active romantic/intimate tension."""
    sess = session if isinstance(session, Mapping) else {}
    c_dict = contact if isinstance(contact, Mapping) else {}

    # Hard exclusions (hostile, clear-the-air, youth/kin)
    if str(c_dict.get("disposition") or "").strip().lower() == "hostile":
        return False
    if int(c_dict.get("clear_the_air_required") or 0) == 1:
        return False
    age_grp = str(c_dict.get("age_group") or (c_dict.get("basic_info") or {}).get("age_group") or "").strip().lower()
    if age_grp in ("child", "kid", "toddler", "infant"):
        return False

    phys = sess.get("physical_state") if isinstance(sess.get("physical_state"), Mapping) else {}
    flow = phys.get("intimacy_flow") if isinstance(phys.get("intimacy_flow"), Mapping) else {}
    eff_stage = str(stage_code or flow.get("stage") or "").strip().upper()
    if eff_stage in _WARM_STAGES:
        return True

    p_name = str(c_dict.get("name") or sess.get("dialogue_partner") or "").strip()
    eff_drive = drive_state if isinstance(drive_state, Mapping) else None
    if eff_drive is None and p_name:
        drives_map = sess.get("npc_drives") if isinstance(sess.get("npc_drives"), Mapping) else {}
        cand = drives_map.get(p_name) or drives_map.get(p_name.lower())
        if isinstance(cand, Mapping):
            eff_drive = cand
    if isinstance(eff_drive, Mapping):
        if str(eff_drive.get("state") or "").strip().lower() in ("wants_romance", "lustful"):
            return True
        if int(eff_drive.get("heat") or 0) >= 25:
            return True

    extra = sess.get("extra") if isinstance(sess.get("extra"), Mapping) else {}
    rom_heat = int(sess.get("romantic_heat") or extra.get("romantic_heat") or 0)
    if rom_heat >= 25:
        return True

    exc = sess.get("excitement") if isinstance(sess.get("excitement"), Mapping) else phys.get("excitement")
    if isinstance(exc, Mapping):
        actors = exc.get("actors") if isinstance(exc.get("actors"), Mapping) else {}
        for act_val in actors.values():
            if isinstance(act_val, Mapping) and int(act_val.get("meter") or 0) > 0:
                return True

    for a in (actions or []):
        if not isinstance(a, Mapping) or _is_action_check_failed(a):
            continue
        ri = a.get("resolved_intent") if isinstance(a.get("resolved_intent"), Mapping) else {}
        a_int = str(ri.get("intent") or a.get("intent") or "").strip().lower()
        a_sub = str(ri.get("sub_intent") or a.get("sub_intent") or "").strip().lower()
        if a_int in _ROMANTIC_ACTION_INTENTS or a_sub in _ROMANTIC_ACTION_SUB_INTENTS:
            return True

    return False


def _dijkstra_distances(
    start_node_id: str,
    session_id: int,
    node_map: Mapping[str, Mapping[str, Any]],
    *,
    curr_realm_id: str,
    graph_view: Any = None,
    max_minutes: int = 10,
) -> dict[str, int]:
    """Single-source Dijkstra over unlocked same-realm edges + room/facility links."""
    edges: list[dict[str, Any]] = []
    if graph_view is not None and getattr(graph_view, "edges", None):
        edges = list(graph_view.edges)
    elif session_id:
        try:
            edges = list(db.get_session_world_edges(int(session_id)) or [])
        except Exception:
            edges = []

    adj: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for ed in edges:
        if not isinstance(ed, Mapping) or ed.get("is_locked"):
            continue
        u = str(ed.get("from_node_id") or "").strip()
        v = str(ed.get("to_node_id") or "").strip()
        if not u or not v:
            continue
        if curr_realm_id:
            if get_node_realm_id_in_memory(u, node_map) != curr_realm_id:
                continue
            if get_node_realm_id_in_memory(v, node_map) != curr_realm_id:
                continue
        w = max(1, int(ed.get("travel_minutes") or 2))
        adj[u].append((v, w))
        if int(ed.get("is_bidirectional", ed.get("bidirectional", 1)) or 0) != 0:
            adj[v].append((u, w))

    for nid, n in node_map.items():
        pid = str(n.get("parent_id") or "").strip()
        if pid and nid and str(n.get("node_type") or "").upper() == "ROOM":
            if not curr_realm_id or (
                get_node_realm_id_in_memory(nid, node_map) == curr_realm_id
                and get_node_realm_id_in_memory(pid, node_map) == curr_realm_id
            ):
                adj[pid].append((nid, 1))
                adj[nid].append((pid, 1))

    dist: dict[str, int] = {start_node_id: 0}
    pq: list[tuple[int, str]] = [(0, start_node_id)]
    while pq:
        d_u, u = heapq.heappop(pq)
        if d_u > dist.get(u, 10**9) or d_u > max_minutes:
            continue
        for v, w in adj.get(u, ()):
            nd = d_u + w
            if nd <= max_minutes and nd < dist.get(v, 10**9):
                dist[v] = nd
                heapq.heappush(pq, (nd, v))
    return dist


def find_nearby_discreet_node(
    session_id: int,
    current_node_id: str,
    session: Mapping[str, Any] | None,
    *,
    graph_view: Any = None,
    max_walk_minutes: int = 10,
) -> dict[str, Any] | None:
    """Find the nearest open, non-danger-zone Discreet ROOM (same facility -> same zone <= 10m).

    Never returns a prop-only fallback. Returns None when already discreet/private or none exists.
    """
    if not session_id:
        return None
    from mechanics.intimacy.desire_room import DESIRE_ROOM_NODE_IDS

    sess_dict = dict(session) if isinstance(session, Mapping) else {}
    curr_loc_str = str(sess_dict.get("current_location") or "").strip()
    eff_nid = str(current_node_id or sess_dict.get("current_node_id") or "").strip()
    if not eff_nid and curr_loc_str:
        eff_nid = str(db.resolve_node_id_from_location(int(session_id), curr_loc_str) or "").strip()
    if not eff_nid or eff_nid in DESIRE_ROOM_NODE_IDS:
        return None

    all_nodes, node_map, curr_realm_id = _load_nodes_and_realm(int(session_id), eff_nid, graph_view=graph_view)
    curr_node = node_map.get(eff_nid)
    if not curr_node:
        resolved_id = db.resolve_node_id_from_location(int(session_id), eff_nid)
        if resolved_id and str(resolved_id) in node_map:
            eff_nid = str(resolved_id)
            curr_node = node_map[eff_nid]
            curr_realm_id = str(get_node_realm_id_in_memory(eff_nid, node_map) or "").strip()
    if not curr_node:
        return None

    if _is_danger_zone(curr_loc_str or str(curr_node.get("name") or ""), eff_nid, int(session_id), sess_dict):
        return None

    curr_meta = parse_node_state_json(curr_node)
    curr_tier = classify_venue_privacy_tier(
        location_str=curr_loc_str or str(curr_node.get("name") or ""),
        node_id=eff_nid,
        node=curr_node,
        state_meta=curr_meta,
    )
    if curr_tier != "public":
        return None

    curr_parent = str(curr_node.get("parent_id") or "").strip()
    curr_zone = _resolve_ancestor_of_type(eff_nid, node_map, "ZONE")
    curr_zone_id = str((curr_zone or {}).get("node_id") or "").strip()
    curr_day = int(sess_dict.get("current_day") or 1)
    curr_min = int(sess_dict.get("current_minute") or 480)
    scen_key = str(sess_dict.get("scenario") or "high_school_drama")
    campus_locked = _is_campus_lockdown_active(int(session_id), curr_node, node_map, sess_dict, scen_key)
    pz, pp, _ = parse_tiered_location(curr_loc_str, scen_key, session_id=int(session_id)) if curr_loc_str else ("", "", "")
    eval_ctx = graph_view.get_access_eval_context(session=sess_dict) if (graph_view is not None and hasattr(graph_view, "get_access_eval_context")) else None
    curr_owning_unit = get_owning_unit_in_memory(eff_nid, node_map)
    curr_owning_unit_id = str((curr_owning_unit or {}).get("node_id") or "").strip()

    alcove_edge_targets: set[str] = set()
    try:
        cand_edges = (
            list(graph_view.edges)
            if (graph_view is not None and getattr(graph_view, "edges", None))
            else list(db.get_outgoing_edges(int(session_id), eff_nid, include_parent_pathways=False) or [])
        )
        for ed in cand_edges:
            if not isinstance(ed, Mapping) or ed.get("is_locked"):
                continue
            if str(ed.get("edge_type") or "").strip().lower() != "alcove_threshold":
                continue
            u = str(ed.get("from_node_id") or "").strip()
            v = str(ed.get("to_node_id") or "").strip()
            if u == eff_nid and v and v != eff_nid:
                alcove_edge_targets.add(v)
            elif v == eff_nid and u and u != eff_nid and int(ed.get("is_bidirectional", ed.get("bidirectional", 1)) or 0) != 0:
                alcove_edge_targets.add(u)
    except Exception:
        alcove_edge_targets = set()

    affiliated: list[tuple[tuple[int, int, int, int], dict[str, Any]]] = []
    other_siblings: list[tuple[tuple[int, int, int], dict[str, Any]]] = []
    same_zone_candidates: list[tuple[int, dict[str, Any]]] = []

    for idx, n in enumerate(all_nodes):
        nid = str(n.get("node_id") or "").strip()
        if not nid or nid == eff_nid or str(n.get("node_type") or "").upper() != "ROOM":
            continue
        if curr_realm_id and get_node_realm_id_in_memory(nid, node_map) != curr_realm_id:
            continue
        n_role = get_node_space_role(n)
        if n_role in CONTAINER_SPACE_ROLES:
            continue
        st = parse_node_state_json(n)
        if _is_node_hidden_unrevealed(n, st):
            continue
        n_unit = get_owning_unit_in_memory(nid, node_map)
        n_unit_id = str((n_unit or {}).get("node_id") or "").strip()
        if n_unit and n_unit_id != curr_owning_unit_id and is_unit_interior_hidden(n_unit, node_map, eval_ctx=eval_ctx):
            continue
        n_name = str(n.get("name") or "").strip()
        if classify_venue_privacy_tier(location_str=n_name, node_id=nid, node=n, state_meta=st) != "discreet":
            continue
        if _is_danger_zone(n_name, nid, int(session_id), sess_dict):
            continue
        if campus_locked and not _node_is_on_campus(int(session_id), n, node_map, scen_key, n_name):
            continue
        is_open, _ = _is_node_open_now(
            int(session_id), nid, curr_day=curr_day, curr_min=curr_min,
            scen_key=scen_key, sess_dict=sess_dict, eval_ctx=eval_ctx,
        )
        if not is_open:
            continue

        n_parent = str(n.get("parent_id") or "").strip()
        is_meta_disc = bool(n.get("is_discreet") or st.get("is_discreet"))
        has_sec_name = any(k in n_name.lower() for k in SECLUDED_SIBLING_NAME_KEYWORDS)
        sort_key = (0 if is_meta_disc else 1, 0 if has_sec_name else 1, idx)

        is_direct_child_alcove = (n_parent == eff_nid and n_role == "alcove")
        is_edge_linked_alcove = (nid in alcove_edge_targets and n_role == "alcove")
        is_direct_child = (n_parent == eff_nid) or nid.startswith(eff_nid + "__")
        is_legacy_prefixed_sibling = bool(
            curr_parent and n_parent == curr_parent and nid.startswith(eff_nid + "_")
        )
        if is_direct_child_alcove or is_edge_linked_alcove or is_direct_child or is_legacy_prefixed_sibling:
            pri = (
                0 if is_direct_child_alcove
                else 1 if is_edge_linked_alcove
                else 2 if is_direct_child
                else 3
            )
            affiliated.append(((pri, *sort_key), n))
        elif curr_parent and n_parent == curr_parent:
            other_siblings.append((sort_key, n))
        elif curr_zone_id:
            n_zone = _resolve_ancestor_of_type(nid, node_map, "ZONE")
            if n_zone and str(n_zone.get("node_id") or "").strip() == curr_zone_id:
                same_zone_candidates.append((idx, n))

    chosen: Optional[dict[str, Any]] = None
    same_facility = False
    travel_mins = 1

    if affiliated:
        affiliated.sort(key=lambda item: item[0])
        chosen = affiliated[0][1]
        same_facility = True
    elif other_siblings:
        other_siblings.sort(key=lambda item: item[0])
        chosen = other_siblings[0][1]
        same_facility = True
    elif same_zone_candidates:
        dist_map = _dijkstra_distances(
            eff_nid,
            int(session_id),
            node_map,
            curr_realm_id=curr_realm_id,
            graph_view=graph_view,
            max_minutes=max(1, int(max_walk_minutes)),
        )
        reachable: list[tuple[int, int, dict[str, Any]]] = []
        for idx, n in same_zone_candidates:
            nid = str(n.get("node_id") or "").strip()
            if nid in dist_map and dist_map[nid] <= max_walk_minutes:
                reachable.append((dist_map[nid], idx, n))
        if reachable:
            reachable.sort(key=lambda item: (item[0], item[1]))
            travel_mins, _, chosen = reachable[0]
            same_facility = False

    if not chosen:
        return None
    chosen_nid = str(chosen.get("node_id") or "").strip()
    chosen_name = str(chosen.get("name") or "").strip()
    chosen_parent = str(chosen.get("parent_id") or "").strip()
    chosen_parent_node = node_map.get(chosen_parent)
    if same_facility and pz and pp and not (chosen_parent_node and str(chosen_parent_node.get("node_type") or "").upper() == "ROOM"):
        loc_str = format_tiered_location_string(pz, pp, chosen_name)
    else:
        loc_str = _format_node_tiered_loc(int(session_id), chosen, node_map, fallback_zone=pz, fallback_fac=pp)
    return {
        "node_id": chosen_nid,
        "name": chosen_name,
        "location": loc_str,
        "same_facility": same_facility,
        "travel_minutes": travel_mins,
        "tier": "discreet",
    }


def _extract_player_gold(session_id: int, sess_dict: Mapping[str, Any], party: list | None) -> int:
    for member in (party or []):
        cand = member[0] if isinstance(member, (tuple, list)) and member else member
        if isinstance(cand, Mapping) and cand.get("gold") is not None:
            return max(0, int(cand.get("gold") or 0))
    host_id = int(sess_dict.get("host_user_id") or sess_dict.get("host_id") or 0)
    if host_id:
        try:
            db_char = db.get_character(host_id)
            if isinstance(db_char, Mapping) and db_char.get("gold") is not None:
                return max(0, int(db_char.get("gold") or 0))
        except Exception:
            pass
    return 0


def _compute_bucket_multipliers(
    *,
    initiator: str,
    openness: str,
    demeanor: str,
    dynamic: str,
    num_partners: int,
) -> dict[str, float]:
    if initiator == "npc":
        w = {"player_home": 0.80, "npc_home": 1.35, "hotel_suite": 1.25}
    else:
        w = {"player_home": 1.35, "npc_home": 1.00, "hotel_suite": 0.90}

    if openness == "shameless":
        w["hotel_suite"] *= 1.90
        w["npc_home"] *= 1.15
        w["player_home"] *= 0.85
    elif openness == "bold":
        w["hotel_suite"] *= 1.45
        w["npc_home"] *= 1.15
    elif openness == "moderate":
        w["hotel_suite"] *= 0.85
        w["npc_home"] *= 1.15
        w["player_home"] *= 1.20
    elif openness == "prude":
        w["hotel_suite"] *= 0.35
        w["npc_home"] *= 1.35
        w["player_home"] *= 1.35

    if demeanor in _PRIVATE_SULTRY_DEMEANORS:
        w["hotel_suite"] *= 1.30
        w["npc_home"] *= 1.10
    elif demeanor in _PRIVATE_GENTLE_DEMEANORS:
        w["player_home"] *= 1.25
        w["npc_home"] *= 1.25
        w["hotel_suite"] *= 0.70
    elif demeanor == "witty":
        w["hotel_suite"] *= 1.10
        w["player_home"] *= 1.05

    if dynamic in _PRIVATE_ASSERTIVE_DYNAMICS:
        w["hotel_suite"] *= 1.35
        w["npc_home"] *= 1.20
    elif dynamic in _PRIVATE_SOFT_DYNAMICS:
        w["player_home"] *= 1.30
        w["npc_home"] *= 1.20
        w["hotel_suite"] *= 0.75

    if num_partners >= 2:
        w["player_home"] *= 1.50
        w["hotel_suite"] *= 1.60
        w["npc_home"] *= 0.35

    return w


def find_private_relocation_destination(
    session_id: int,
    current_node_id: str,
    partner_name: str,
    session: Mapping[str, Any] | None,
    *,
    contact: Optional[Mapping[str, Any]] = None,
    initiator: str = "player",
    partner_names: Optional[list[str]] = None,
    party: list | None = None,
    graph_view: Any = None,
) -> dict[str, Any] | None:
    """Deterministically select a true Private dwelling or suite weighted by the partner's 3 intimate axes.

    Pure read-only: fogged NPC residences are resolved via blueprint with ZERO DB writes.
    """
    if not session_id:
        return None
    from mechanics.intimacy.desire_room import (
        DESIRE_ROOM_ALCOVE_NODE_ID,
        DESIRE_ROOM_LOUNGE_NODE_ID,
        DESIRE_ROOM_NODE_ID,
    )

    sess_dict = dict(session) if isinstance(session, Mapping) else {}
    curr_loc_str = str(sess_dict.get("current_location") or "").strip()
    eff_nid = str(current_node_id or sess_dict.get("current_node_id") or "").strip()
    if not eff_nid and curr_loc_str:
        eff_nid = str(db.resolve_node_id_from_location(int(session_id), curr_loc_str) or "").strip()

    # Desire Room fast-path
    if eff_nid == DESIRE_ROOM_LOUNGE_NODE_ID:
        return {
            "node_id": DESIRE_ROOM_ALCOVE_NODE_ID,
            "name": "Private Velvet Alcove",
            "location": "Room of Desires ➔ Private Velvet Alcove",
            "bucket": "desire_alcove",
            "suite_fee": 0,
            "partner_treating_love_hotel": False,
            "requires_residence_unlock": False,
            "fogged_residence_npc": "",
            "tier": "private",
        }
    if eff_nid in (DESIRE_ROOM_ALCOVE_NODE_ID, DESIRE_ROOM_NODE_ID):
        return None

    all_nodes, node_map, curr_realm_id = _load_nodes_and_realm(int(session_id), eff_nid, graph_view=graph_view)
    curr_node = node_map.get(eff_nid)
    if curr_node:
        if _is_danger_zone(curr_loc_str or str(curr_node.get("name") or ""), eff_nid, int(session_id), sess_dict):
            return None
        curr_meta = parse_node_state_json(curr_node)
        if classify_venue_privacy_tier(
            location_str=curr_loc_str or str(curr_node.get("name") or ""),
            node_id=eff_nid,
            node=curr_node,
            state_meta=curr_meta,
        ) == "private":
            return None

    curr_day = int(sess_dict.get("current_day") or 1)
    curr_min = int(sess_dict.get("current_minute") or 480)
    from mechanics.world.presence.npc_schedule import get_time_block_key

    block_key = str(sess_dict.get("block_key") or get_time_block_key(curr_min % 1440) or "day")
    scen_key = str(sess_dict.get("scenario") or "high_school_drama")
    campus_locked = _is_campus_lockdown_active(int(session_id), curr_node, node_map, sess_dict, scen_key)
    eval_ctx = graph_view.get_access_eval_context(session=sess_dict) if (graph_view is not None and hasattr(graph_view, "get_access_eval_context")) else None

    eff_contact = dict(contact) if isinstance(contact, Mapping) else (_lookup_partner_contact(int(session_id), partner_name) or {})
    app = _safe_parse_json_dict(eff_contact.get("appearance") or eff_contact.get("appearance_json"))
    openness = normalize_openness_tier(app.get("erotic_openness") or app.get("openness") or "moderate")
    demeanor = normalize_demeanor_id(app.get("intimate_demeanor") or app.get("demeanor") or "tender", default="tender")
    dynamic = normalize_dynamic_id(app.get("intimate_dynamic") or app.get("dynamic") or "reciprocal", default="reciprocal")

    avail_gold = _extract_player_gold(int(session_id), sess_dict, party)
    eff_init = "npc" if str(initiator or "").strip().lower() == "npc" else "player"
    active_p_list = [str(p).strip() for p in (partner_names or ([partner_name] if partner_name else [])) if str(p or "").strip()]
    num_partners = max(1, len(set(p.lower() for p in active_p_list)))

    # Load player properties once
    player_props: list[dict[str, Any]] = []
    try:
        player_props = list(db.get_player_properties(int(session_id)) or [])
    except Exception:
        player_props = []

    candidates: list[dict[str, Any]] = []
    seen_nids: set[str] = set()

    # ── Bucket 1: player_home ──────────────────────────────────────────────
    prim_prop = None
    try:
        prim_prop = db.get_primary_property(int(session_id))
    except Exception:
        prim_prop = None

    player_home_cands: list[tuple[str, bool]] = []
    if isinstance(prim_prop, Mapping) and prim_prop.get("property_id"):
        p_cat = resolve_realty_entry(str(prim_prop["property_id"]), session_or_id=sess_dict)
        if p_cat and p_cat.get("bedroom_node_id"):
            is_fam = bool(
                "parents" in str(p_cat.get("name") or "").lower()
                or "parents" in str(prim_prop.get("property_id") or "").lower()
                or (prim_prop.get("is_starter") and is_school_scenario(scen_key))
            )
            player_home_cands.append((str(p_cat["bedroom_node_id"]), is_fam))
    if not player_home_cands:
        try:
            starter = resolve_starter_quarters_spec(scen_key, session_or_id=sess_dict)
            if isinstance(starter, Mapping) and starter.get("bedroom_node_id"):
                is_fam = bool("parents" in str(starter.get("name") or "").lower() or is_school_scenario(scen_key))
                player_home_cands.append((str(starter["bedroom_node_id"]), is_fam))
        except Exception:
            pass
    for fallback_nid in ("sub_player_bedroom", "sub_agency_res_unit", "loc_crew_quarters", "loc_airship_quarters"):
        if fallback_nid in node_map and all(x[0] != fallback_nid for x in player_home_cands):
            fb_fac = _resolve_ancestor_of_type(fallback_nid, node_map, "FACILITY")
            fb_fam = "parents" in str((fb_fac or {}).get("name") or "").lower()
            player_home_cands.append((fallback_nid, fb_fam))

    for ph_nid, is_fam in player_home_cands:
        ph_node = node_map.get(ph_nid)
        if not ph_node or ph_nid == eff_nid or ph_nid in seen_nids:
            continue
        if curr_realm_id and get_node_realm_id_in_memory(ph_nid, node_map) != curr_realm_id:
            continue
        if campus_locked and not _node_is_on_campus(int(session_id), ph_node, node_map, scen_key):
            continue
        candidates.append({
            "node_id": ph_nid,
            "name": str(ph_node.get("name") or "Your Bedroom").strip(),
            "location": _format_node_tiered_loc(int(session_id), ph_node, node_map),
            "bucket": "player_home",
            "is_family_home": is_fam,
            "suite_fee": 0,
            "partner_treating_love_hotel": False,
            "requires_residence_unlock": False,
            "fogged_residence_npc": "",
        })
        seen_nids.add(ph_nid)

    # ── Bucket 2: npc_home (read-only; fogged blueprint without DB writes) ─
    if partner_name:
        roster_row = None
        try:
            roster_row = db.get_world_roster_npc(int(session_id), partner_name, include_legacy_rosters=False)
        except Exception:
            roster_row = None
        npc_payload: dict[str, Any] = {}
        npc_payload.update(eff_contact)
        if isinstance(roster_row, Mapping):
            for k, v in roster_row.items():
                if v is not None and v != "":
                    npc_payload[k] = v
        npc_basic = _safe_parse_json_dict(npc_payload.get("basic_info"))
        npc_rel = _safe_parse_json_dict(npc_payload.get("relationships"))
        npc_fam = bool(
            npc_payload.get("cohabiting_family") is True
            or npc_basic.get("cohabiting_family") is True
            or npc_rel.get("cohabiting_family") is True
        )
        home_nid = str(npc_payload.get("home_node_id") or "").strip()
        home_node = node_map.get(home_nid) if (home_nid and home_nid != SHARED_ABSTRACT_RESIDENCE_NODE) else None
        if home_node and home_nid != eff_nid and home_nid not in seen_nids:
            if (not curr_realm_id or get_node_realm_id_in_memory(home_nid, node_map) == curr_realm_id) and (
                not campus_locked or _node_is_on_campus(int(session_id), home_node, node_map, scen_key)
            ):
                candidates.append({
                    "node_id": home_nid,
                    "name": str(home_node.get("name") or f"{partner_name}'s Bedroom").strip(),
                    "location": _format_node_tiered_loc(int(session_id), home_node, node_map),
                    "bucket": "npc_home",
                    "is_family_home": npc_fam,
                    "suite_fee": 0,
                    "partner_treating_love_hotel": False,
                    "requires_residence_unlock": False,
                    "fogged_residence_npc": "",
                })
                seen_nids.add(home_nid)
        elif str(eff_contact.get("disposition") or "").strip().lower() != "hostile":
            try:
                bp = resolve_agent_residence_blueprint(int(session_id), npc_payload, scen_key=scen_key)
                bp_bed = str(bp.get("bedroom_node_id") or "").strip()
                bp_zone = str(bp.get("zone_id") or "").strip()
                zone_in_realm = (not curr_realm_id) or (bp_zone in node_map and get_node_realm_id_in_memory(bp_zone, node_map) == curr_realm_id)
                if bp_bed and bp_bed != eff_nid and bp_bed not in seen_nids and zone_in_realm and not campus_locked:
                    candidates.append({
                        "node_id": bp_bed,
                        "name": str(bp.get("bedroom_name") or f"{partner_name}'s Bedroom").strip(),
                        "location": str(bp.get("residence_display") or bp.get("bedroom_name") or "").strip(),
                        "bucket": "npc_home",
                        "is_family_home": bool(bp.get("cohabiting_family") or npc_fam),
                        "suite_fee": 0,
                        "partner_treating_love_hotel": False,
                        "requires_residence_unlock": bp_bed not in node_map,
                        "fogged_residence_npc": partner_name if bp_bed not in node_map else "",
                    })
                    seen_nids.add(bp_bed)
            except Exception:
                pass

    # ── Bucket 3: hotel_suite (paid suites, inns, cabins, unlocked suites) ─
    p_score = int(eff_contact.get("relationship_score") or eff_contact.get("score") or 0)
    npc_agent_tier = int(eff_contact.get("agent_tier") or _safe_parse_json_dict(eff_contact.get("basic_info")).get("agent_tier") or 1)
    can_partner_treat = bool(
        eff_init == "npc"
        and (dynamic in ("commanding", "devoted") or npc_agent_tier >= 3 or p_score >= 90)
    )
    has_nsfw_salon_access = False
    try:
        from .seeding import has_player_nsfw_salon_membership_or_standing

        has_nsfw_salon_access = bool(
            has_player_nsfw_salon_membership_or_standing(
                int(session_id), session=sess_dict, current_day=curr_day, for_atlas_visibility=False
            )
        )
    except Exception:
        has_nsfw_salon_access = False

    curr_unit = get_owning_unit_in_memory(eff_nid, node_map)
    curr_unit_id = str((curr_unit or {}).get("node_id") or "").strip()

    for n in all_nodes:
        nid = str(n.get("node_id") or "").strip()
        if not nid or nid == eff_nid or nid in seen_nids:
            continue
        if str(n.get("node_type") or "").upper() != "ROOM":
            continue
        if curr_realm_id and get_node_realm_id_in_memory(nid, node_map) != curr_realm_id:
            continue
        st = parse_node_state_json(n)
        if _is_node_hidden_unrevealed(n, st):
            continue
        n_unit = get_owning_unit_in_memory(nid, node_map)
        if n_unit and is_unit_interior_hidden(n_unit, node_map, eval_ctx=eval_ctx):
            continue
        n_name = str(n.get("name") or "").strip()
        if classify_venue_privacy_tier(location_str=n_name, node_id=nid, node=n, state_meta=st) != "private":
            continue
        if _is_danger_zone(n_name, nid, int(session_id), sess_dict):
            continue
        low_nid = nid.lower()
        n_unit_id = str((n_unit or {}).get("node_id") or "").strip()
        n_unit_low = n_unit_id.lower()
        n_unit_st = parse_node_state_json(n_unit) if n_unit else {}
        unit_is_lh_suite = bool(
            n_unit
            and (
                n_unit_low in ("sub_love_hotel_mirrored", "sub_love_hotel_jacuzzi")
                or bool(n_unit_st.get("suite_fee"))
            )
        )
        # Exclude unowned/other residential bedrooms from hotel_suite bucket
        if low_nid.startswith(("sub_npc_bed_", "sub_npc_res_", "sub_agency_unit_", "sub_temple_cell_", "sub_player_bedroom")):
            continue
        if (
            low_nid.endswith("_bedroom")
            and low_nid not in ("sub_love_hotel_mirrored", "sub_love_hotel_jacuzzi")
            and not unit_is_lh_suite
        ):
            continue
        if is_unpurchased_realty_node(int(session_id), nid, session=sess_dict, player_properties=player_props) is not None:
            continue
        if low_nid == "loc_nsfw_faction_hq" and not has_nsfw_salon_access:
            continue
        if campus_locked and not _node_is_on_campus(int(session_id), n, node_map, scen_key, n_name):
            continue

        is_love_hotel_suite = (
            low_nid in ("sub_love_hotel_mirrored", "sub_love_hotel_jacuzzi")
            or bool(st.get("suite_fee"))
            or unit_is_lh_suite
        )
        eff_st = n_unit_st if unit_is_lh_suite else st
        eff_low = n_unit_low if unit_is_lh_suite else low_nid
        eff_fee = 0
        treating = False
        same_suite_hop = bool(
            unit_is_lh_suite and curr_unit_id and curr_unit_id == n_unit_id
        )
        if is_love_hotel_suite:
            already_paid = (
                same_suite_hop
                or is_suite_paid_grace_valid(eff_st, curr_day, curr_min)
                or int(eff_st.get("unlocked_until_day") or 0) >= curr_day
                or bool(eff_st.get("unlocked_permanent"))
            )
            if not already_paid:
                raw_fee = int(eff_st.get("suite_fee") or (80 if "jacuzzi" in eff_low else 40))
                if avail_gold >= raw_fee:
                    eff_fee = raw_fee
                elif can_partner_treat:
                    eff_fee = 0
                    treating = True
                else:
                    continue
        else:
            is_open, _ = _is_node_open_now(
                int(session_id), nid, curr_day=curr_day, curr_min=curr_min,
                scen_key=scen_key, sess_dict=sess_dict, eval_ctx=eval_ctx,
            )
            if not is_open:
                continue

        candidates.append({
            "node_id": nid,
            "name": n_name,
            "location": _format_node_tiered_loc(int(session_id), n, node_map),
            "bucket": "hotel_suite",
            "is_family_home": False,
            "suite_fee": eff_fee,
            "partner_treating_love_hotel": treating,
            "requires_residence_unlock": False,
            "fogged_residence_npc": "",
        })
        seen_nids.add(nid)

    if not candidates:
        return None

    bucket_weights = _compute_bucket_multipliers(
        initiator=eff_init,
        openness=openness,
        demeanor=demeanor,
        dynamic=dynamic,
        num_partners=num_partners,
    )
    candidates.sort(key=lambda c: (c["bucket"], c["node_id"]))
    weighted: list[tuple[float, dict[str, Any]]] = []
    total_w = 0.0
    for c in candidates:
        cw = float(bucket_weights.get(c["bucket"], 1.0))
        if c.get("is_family_home"):
            cw *= 0.20
        if cw <= 0.0:
            continue
        total_w += cw
        weighted.append((cw, c))

    if not weighted or total_w <= 0.0:
        return None

    npc_key = _safe_partner_key(partner_name) or "partner"
    digest = hashlib.md5(
        f"priv_reloc:{int(session_id)}:{curr_day}:{block_key}:{npc_key}:{eff_nid}:{eff_init}".encode("utf-8")
    ).hexdigest()
    pick_val = ((int(digest[:8], 16) % 100000) / 100000.0) * total_w
    acc_w = 0.0
    chosen = weighted[-1][1]
    for cw, cand in weighted:
        acc_w += cw
        if pick_val < acc_w:
            chosen = cand
            break

    return {
        "node_id": chosen["node_id"],
        "name": chosen["name"],
        "location": chosen["location"],
        "bucket": chosen["bucket"],
        "suite_fee": int(chosen.get("suite_fee") or 0),
        "partner_treating_love_hotel": bool(chosen.get("partner_treating_love_hotel")),
        "requires_residence_unlock": bool(chosen.get("requires_residence_unlock")),
        "fogged_residence_npc": str(chosen.get("fogged_residence_npc") or ""),
        "tier": "private",
    }


def compute_relocation_dc(
    session_id: int,
    current_node_id: str,
    partner_name: str,
    session: Mapping[str, Any] | None,
    *,
    contact: Optional[Mapping[str, Any]] = None,
    target_tier: str = "discreet",
    same_facility: bool = True,
) -> tuple[int, bool]:
    """Compute relocation CHA DC preserving legacy formula plus on-shift +2/+3 modifiers."""
    sess_dict = dict(session) if isinstance(session, Mapping) else {}
    eff_contact = dict(contact) if isinstance(contact, Mapping) else (_lookup_partner_contact(int(session_id), partner_name) or {})
    score = int(eff_contact.get("relationship_score", 0) or 0)
    track = str(eff_contact.get("track", "")).lower()

    score_discount = max(0, min(6, score // 25))
    track_bonus = 2 if track == "romantic" else (1 if score >= 60 else 0)

    home_dc_mod = 0
    try:
        curr_node = db.get_world_node(int(session_id), current_node_id) if (session_id and current_node_id) else None
        parent_id = str((curr_node or {}).get("parent_id") or "")
        owned_here = get_player_owned_or_starter_property_for_node(
            int(session_id),
            parent_id or str(current_node_id or ""),
            session=sess_dict,
        )
        if owned_here and owned_here.get("catalog_entry"):
            home_dc_mod = int(owned_here["catalog_entry"].get("cha_invite_dc_mod") or 0)
        else:
            prim_prop = db.get_primary_property(int(session_id))
            if prim_prop and not prim_prop.get("is_starter"):
                p_cat = resolve_realty_entry(str(prim_prop.get("property_id") or ""), session_or_id=sess_dict)
                if p_cat:
                    home_dc_mod = int(p_cat.get("cha_invite_dc_mod") or 0)
    except Exception:
        home_dc_mod = 0

    openness_nudge_mod = 0
    c_app = _safe_parse_json_dict(eff_contact.get("appearance") or eff_contact.get("appearance_json"))
    raw_op = c_app.get("erotic_openness") or c_app.get("openness")
    if raw_op not in (None, ""):
        op_t = normalize_openness_tier(raw_op)
        sh_cnt = len(eff_contact.get("gameplay_intimate_events") or [])
        host = str(eff_contact.get("disposition") or "").strip().lower() == "hostile"
        comf = compute_with_you_comfort(
            op_t,
            relationship_score=score,
            relationship_track=track or "platonic",
            shared_intimate_count=sh_cnt,
            is_hostile=host,
        )
        if op_t == "shameless":
            openness_nudge_mod = -2
        elif op_t == "bold":
            openness_nudge_mod = -1
        elif op_t == "prude":
            openness_nudge_mod = 2 if comf["stage"] == "guarded" else (1 if comf["stage"] == "warming_up" else 0)

    on_shift, _ = _is_partner_on_active_shift(int(session_id), partner_name, eff_contact, sess_dict)
    shift_dc_mod = (2 if (target_tier == "discreet" and same_facility) else 3) if on_shift else 0

    base_dc = max(5, min(14, 12 - score_discount - track_bonus))
    upper_cap = 16 if shift_dc_mod > 0 else 14
    req_dc = max(3, min(upper_cap, base_dc + home_dc_mod + openness_nudge_mod + shift_dc_mod))
    return req_dc, on_shift


def build_discreet_relocation_choice(
    session_id: int,
    current_node_id: str,
    partner_name: str,
    session: Mapping[str, Any] | None,
    *,
    actions: list | None = None,
    sub_intent: str = "relocate_discreet",
    graph_view: Any = None,
):
    """Build a Phase2Choice to slip into the nearest real Discreet room with the partner."""
    from .access_gate import Phase2Choice

    if not session_id or not partner_name:
        return None
    sess_dict = session if isinstance(session, dict) else (getattr(session, "__dict__", {}) if session else {})

    curr_focal = str(sess_dict.get("focal_point") or "").strip().lower()
    curr_loc_str = str(sess_dict.get("current_location") or "").strip()
    curr_loc_lower = curr_loc_str.lower()
    if curr_focal and any(k in curr_focal for k in SECLUDED_PROP_KEYWORDS):
        return None
    if any(k in curr_loc_lower for k in SECLUDED_LOCATION_KEYWORDS):
        return None

    eff_nid = str(current_node_id or sess_dict.get("current_node_id") or "").strip()
    if not eff_nid and curr_loc_str:
        eff_nid = str(db.resolve_node_id_from_location(int(session_id), curr_loc_str) or "").strip()

    if _is_deflected_recently(sess_dict, partner_name, tier="discreet"):
        return None

    contact = _lookup_partner_contact(int(session_id), partner_name)
    score = int((contact or {}).get("relationship_score", 0) or 0)
    track = str((contact or {}).get("track", "")).lower()
    is_romantic = (score >= 30) or (track == "romantic")
    action_text = " ".join(str(a.get("label", "") if isinstance(a, dict) else a) for a in (actions or [])).lower()
    is_secret_context = any(w in action_text for w in SECRET_CONTEXT_ACTION_KEYWORDS)
    heating_up = is_conversation_heating_up(sess_dict, contact, actions=actions)

    if not (is_romantic or is_secret_context or heating_up):
        return None

    target = find_nearby_discreet_node(int(session_id), eff_nid, sess_dict, graph_view=graph_view)
    create_alcove_spec: dict[str, Any] | None = None
    if not target:
        _, node_map, _ = _load_nodes_and_realm(int(session_id), eff_nid, graph_view=graph_view)
        curr_node = node_map.get(eff_nid)
        if not curr_node:
            return None
        curr_meta = parse_node_state_json(curr_node)
        curr_name = str(curr_node.get("name") or "").strip()
        if _is_danger_zone(curr_loc_str or curr_name, eff_nid, int(session_id), sess_dict):
            return None
        if classify_venue_privacy_tier(location_str=curr_loc_str or curr_name, node_id=eff_nid, node=curr_node, state_meta=curr_meta) != "public":
            return None
        eligible, _ = get_dynamic_alcove_eligibility(int(session_id), eff_nid, nodes_by_id=node_map, parent_node=curr_node)
        if not eligible:
            return None
        alc_name = synthesize_alcove_fallback_name(curr_name)
        alc_low = alc_name.lower()
        eff_sound = "muffled" if any(k in alc_low for k in ("curtain", "booth", "screen", "stacks", "alcove", "nook")) else "open"
        create_alcove_spec = {
            "parent_room_id": eff_nid,
            "name": alc_name,
            "sound_transmission": eff_sound,
        }
        target = {
            "node_id": "",
            "name": alc_name,
            "location": "",
            "same_facility": True,
            "travel_minutes": 1,
            "tier": "discreet",
        }

    req_dc, on_shift = compute_relocation_dc(
        int(session_id),
        eff_nid,
        partner_name,
        sess_dict,
        contact=contact,
        target_tier="discreet",
        same_facility=bool(target.get("same_facility", True)),
    )
    extra_kw: dict[str, Any] = {}
    if create_alcove_spec is not None:
        extra_kw["create_alcove_spec"] = create_alcove_spec
        extra_kw["_server_stamped"] = True
    if is_secret_context:
        extra_kw["_secret_privacy_context"] = True
        extra_kw["_server_stamped"] = True
    return Phase2Choice(
        f'Step into {target["name"]} with {partner_name} for privacy',
        stat="CHA",
        requirement=req_dc,
        mp_cost=0,
        intent="social_invite",
        sub_intent=sub_intent,
        target_npc=partner_name,
        target_node_id=target["node_id"],
        target_location=target["location"],
        _privacy_nudge=True,
        is_privacy_nudge=True,
        _relocation_tier="discreet",
        _partner_on_shift=on_shift,
        _band=2,
        **extra_kw,
    )


def build_private_relocation_choice(
    session_id: int,
    current_node_id: str,
    partner_name: str,
    session: Mapping[str, Any] | None,
    *,
    actions: list | None = None,
    partner_names: Optional[list[str]] = None,
    party: list | None = None,
    has_nearby_discreet: Optional[bool] = None,
    graph_view: Any = None,
):
    """Build a Phase2Choice to relocate to a true Private dwelling or suite."""
    from .access_gate import Phase2Choice

    if not session_id or not partner_name:
        return None
    sess_dict = session if isinstance(session, dict) else (getattr(session, "__dict__", {}) if session else {})

    eff_nid = str(current_node_id or sess_dict.get("current_node_id") or "").strip()
    curr_loc_str = str(sess_dict.get("current_location") or "").strip()
    if not eff_nid and curr_loc_str:
        eff_nid = str(db.resolve_node_id_from_location(int(session_id), curr_loc_str) or "").strip()
    if not eff_nid:
        return None

    _, node_map, _ = _load_nodes_and_realm(int(session_id), eff_nid, graph_view=graph_view)
    curr_node = node_map.get(eff_nid)
    if not curr_node:
        return None
    if _is_danger_zone(curr_loc_str or str(curr_node.get("name") or ""), eff_nid, int(session_id), sess_dict):
        return None

    curr_tier = classify_venue_privacy_tier(
        location_str=curr_loc_str or str(curr_node.get("name") or ""),
        node_id=eff_nid,
        node=curr_node,
        state_meta=parse_node_state_json(curr_node),
    )
    if curr_tier == "private":
        return None

    if _is_deflected_recently(sess_dict, partner_name, tier="private"):
        return None

    contact = _lookup_partner_contact(int(session_id), partner_name)
    score = int((contact or {}).get("relationship_score", 0) or 0)
    track = str((contact or {}).get("track", "")).lower()
    heating_up = is_conversation_heating_up(sess_dict, contact, actions=actions)

    phys = sess_dict.get("physical_state") if isinstance(sess_dict.get("physical_state"), Mapping) else {}
    flow = phys.get("intimacy_flow") if isinstance(phys.get("intimacy_flow"), Mapping) else {}
    stage_code = str(flow.get("stage") or "").strip().upper()
    extra = sess_dict.get("extra") if isinstance(sess_dict.get("extra"), Mapping) else {}
    rom_heat = int(sess_dict.get("romantic_heat") or extra.get("romantic_heat") or 0)

    if curr_tier == "discreet":
        allowed = bool(heating_up or (track == "romantic" and score >= 30))
    else:
        if has_nearby_discreet is None:
            has_nearby_discreet = bool(
                find_nearby_discreet_node(int(session_id), eff_nid, sess_dict, graph_view=graph_view)
            )
        no_discreet_avail = not bool(has_nearby_discreet)
        allowed = bool(
            (no_discreet_avail and heating_up)
            or (stage_code in ("S1", "S2") or (track == "romantic" and score >= 45) or rom_heat >= 35)
        )

    if not allowed:
        return None

    dest = find_private_relocation_destination(
        int(session_id),
        eff_nid,
        partner_name,
        sess_dict,
        contact=contact,
        initiator="player",
        partner_names=partner_names,
        party=party,
        graph_view=graph_view,
    )
    if not dest:
        return None

    req_dc, on_shift = compute_relocation_dc(
        int(session_id),
        eff_nid,
        partner_name,
        sess_dict,
        contact=contact,
        target_tier="private",
        same_facility=False,
    )
    fee_val = int(dest.get("suite_fee") or 0)
    fee_suffix = f" (${fee_val})" if fee_val > 0 else ""
    label = f"Head somewhere private — {dest['name']}{fee_suffix} with {partner_name}"
    return Phase2Choice(
        label,
        stat="CHA",
        requirement=req_dc,
        mp_cost=0,
        intent="social_invite",
        sub_intent="relocate_private",
        target_npc=partner_name,
        target_node_id=dest["node_id"],
        target_location=dest["location"],
        suite_fee=fee_val,
        _privacy_nudge=True,
        is_privacy_nudge=True,
        _relocation_tier="private",
        _requires_residence_unlock=bool(dest.get("requires_residence_unlock")),
        _fogged_residence_npc=str(dest.get("fogged_residence_npc") or ""),
        _partner_treating_love_hotel=bool(dest.get("partner_treating_love_hotel")),
        _partner_on_shift=on_shift,
        _band=2,
    )
