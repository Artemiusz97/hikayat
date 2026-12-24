from __future__ import annotations
"""
mechanics/world/locations/pathfinding.py
Deterministic Graph Pathfinding & Spatial Movement Engine (Phase 4).

Implements:
- Multi-edge shortest path graph routing (BFS/Dijkstra) across SQLite world_edges
- Access gating, key checks, lockpicking, curfew stealth verification & threshold halting (Q3, A1)
- Fog of War: hidden node exclusion until discovered (A6)
- Combat flee & eviction displacement with one-way edge fallback (A7, A12)
- Companion privacy filtering & auto-reunion (A2, A9)
- Freeform text fuzzy graph destination resolution (A10)
- Intermediate node ambush interruption (A11)
- Transit hub fare gating (A13)
"""

import heapq
import json
import logging
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

import db

logger = logging.getLogger(__name__)


def format_node_hierarchy(
    session_id: int,
    node_id: str,
    *,
    graph_view: Any = None,
    fallback_zone: str = "World Region",
) -> str:
    """
    Deterministically formats a node_id into a canonical 3-tier location string:
    'Zone ➔ Facility ➔ Room' (or 'Realm ➔ Facility ➔ Room' / 'Realm ➔ Realm ➔ Room' for compact/pocket realms).
    """
    if not session_id or not node_id:
        return ""
    if graph_view is not None and getattr(graph_view, "nodes_by_id", None):
        from .realms import format_tiered_location_in_memory

        formatted = format_tiered_location_in_memory(
            node_id,
            graph_view.nodes_by_id,
            fallback_zone=fallback_zone,
            session_id=session_id,
        )
        return formatted or str(node_id)
    formatted = db.format_node_tiered_location(session_id, node_id, fallback_zone=fallback_zone)
    return formatted or str(node_id)


def get_edge_between(
    session_id: int,
    from_node_id: str,
    to_node_id: str,
    *,
    graph_view: Any = None,
) -> dict:
    """
    Retrieves the edge definition between two adjacent nodes in world_edges.
    Falls back to implicit parent-child transitions (1 minute, unlocked).
    """
    if not session_id or not from_node_id or not to_node_id:
        return {"from_node_id": from_node_id, "to_node_id": to_node_id, "travel_minutes": 2, "is_locked": 0, "edge_type": "hallway", "is_bidirectional": 1}

    if graph_view is not None:
        return graph_view.get_edge(from_node_id, to_node_id)

    with db.get_conn() as conn:
        # Check direct edge
        row = conn.execute(
            "SELECT * FROM world_edges WHERE session_id = ? AND from_node_id = ? AND to_node_id = ?",
            (session_id, from_node_id, to_node_id)
        ).fetchone()
        if row:
            return dict(row)

        # Check bidirectional edge
        row = conn.execute(
            "SELECT * FROM world_edges WHERE session_id = ? AND from_node_id = ? AND to_node_id = ? AND is_bidirectional = 1",
            (session_id, to_node_id, from_node_id)
        ).fetchone()
        if row:
            return dict(row)

    # Check parent-child hierarchy
    from_node = db.get_world_node(session_id, from_node_id)
    to_node = db.get_world_node(session_id, to_node_id)
    if from_node and to_node:
        if from_node.get("parent_id") == to_node_id or to_node.get("parent_id") == from_node_id:
            return {
                "from_node_id": from_node_id,
                "to_node_id": to_node_id,
                "travel_minutes": 1,
                "is_locked": 0,
                "edge_type": "internal",
                "is_bidirectional": 1,
            }

    return {
        "from_node_id": from_node_id,
        "to_node_id": to_node_id,
        "travel_minutes": 2,
        "is_locked": 0,
        "edge_type": "hallway",
        "is_bidirectional": 1,
    }


def is_node_hidden(node: Optional[dict]) -> bool:
    """Returns True if a node is marked as hidden/secret either directly or via state_json (A6)."""
    if not node:
        return False
    if node.get("is_hidden") == 1:
        return True
    s_json = node.get("state_json")
    if s_json:
        try:
            parsed = json.loads(s_json) if isinstance(s_json, str) else s_json
            return bool(parsed.get("is_hidden"))
        except Exception:
            pass
    return False


def _collect_discovered_nodes_from_list(
    nodes: list[dict[str, Any]],
    discovered_nodes: Optional[Set[str]] = None,
) -> Set[str]:
    discovered = set(discovered_nodes or [])
    for n in nodes:
        if not isinstance(n, dict) or not n.get("node_id"):
            continue
        nid = str(n["node_id"])
        if int(n.get("is_dynamic") or 0) == 1:
            discovered.add(nid)
            continue
        raw_st = n.get("state_json")
        if raw_st and "discovered" in str(raw_st):
            try:
                _st = json.loads(raw_st) if isinstance(raw_st, str) else raw_st
            except Exception:
                _st = {}
            if isinstance(_st, dict) and _st.get("discovered") is True and not _st.get("is_hidden"):
                discovered.add(nid)
    return discovered


def _build_path_adjacency(
    nodes: list[dict[str, Any]],
    node_map: Dict[str, dict[str, Any]],
    edges: list[dict[str, Any]],
    discovered: Set[str],
    *,
    include_hidden: bool = False,
    allow_cross_realm: bool = False,
    realm_id_by_node: Optional[Dict[str, str]] = None,
    room_depth_by_id: Optional[Dict[str, int]] = None,
) -> Dict[str, List[Tuple[str, int]]]:
    """Builds Dijkstra adjacency lists over `edges` plus depth-1 FACILITY<->ROOM and orphan child ROOM fallbacks."""
    from .realms import (
        PORTAL_EDGE_TYPES,
        get_node_realm_id_in_memory,
        is_node_or_realm_hidden_in_memory,
    )
    from .room_tree import get_room_depth_below_facility_in_memory
    from mechanics.world.locations.seeds import is_entrance_sublocation

    def _realm_id(nid: str) -> str:
        if realm_id_by_node is not None:
            return realm_id_by_node.get(nid, "")
        return get_node_realm_id_in_memory(nid, node_map)

    explicit_directed_edges = {
        (e.get("from_node_id"), e.get("to_node_id"))
        for e in edges
        if e.get("from_node_id") and e.get("to_node_id")
    }
    adj: Dict[str, List[Tuple[str, int]]] = defaultdict(list)
    existing_pairs = set()
    nodes_with_edges = set()

    for e in edges:
        u = e.get("from_node_id")
        v = e.get("to_node_id")
        if not u or not v:
            continue
        existing_pairs.add((u, v))
        nodes_with_edges.add(u)
        nodes_with_edges.add(v)
        if e.get("is_bidirectional", 1):
            existing_pairs.add((v, u))

        w = max(1, int(e.get("travel_minutes") or 2))
        etype = str(e.get("edge_type") or "")
        if etype == "leyline_spirit_passage" and int(e.get("is_locked") or 0) == 1 and not include_hidden:
            continue
        # Skip hard-sealed lockdown portal edges (no key/skill bypass)
        if (
            etype in PORTAL_EDGE_TYPES
            and int(e.get("is_locked") or 0) == 1
            and not e.get("lock_key_item")
            and not e.get("skill_check_type")
            and not include_hidden
        ):
            continue

        u_realm = _realm_id(u)
        v_realm = _realm_id(v)
        if u_realm and v_realm and u_realm != v_realm:
            if not allow_cross_realm or etype not in PORTAL_EDGE_TYPES:
                continue

        from mechanics.intimacy.desire_room import DESIRE_ROOM_REALM_ID

        in_same_desire_realm = bool(u_realm == DESIRE_ROOM_REALM_ID and v_realm == DESIRE_ROOM_REALM_ID)
        v_node = node_map.get(v)
        v_hidden = (
            False
            if in_same_desire_realm
            else bool(
                (is_node_hidden(v_node) or is_node_or_realm_hidden_in_memory(v, node_map, discovered))
                and v not in discovered
                and not include_hidden
            )
        )
        if not v_hidden:
            adj[u].append((v, w))

        if e.get("is_bidirectional", 1) and (v, u) not in explicit_directed_edges:
            u_node = node_map.get(u)
            u_hidden = (
                False
                if in_same_desire_realm
                else bool(
                    (is_node_hidden(u_node) or is_node_or_realm_hidden_in_memory(u, node_map, discovered))
                    and u not in discovered
                    and not include_hidden
                )
            )
            if not u_hidden:
                adj[v].append((u, w))

    # Add implicit parent-child transitions:
    # - Depth-1 ROOM <-> owning FACILITY (entrance or isolated room with no edges)
    # - Disconnected orphan nested ROOM <-> parent ROOM (only when child has zero explicit edges)
    for n in nodes:
        pid = n.get("parent_id")
        nid = n.get("node_id")
        if not pid or not nid:
            continue
        p_node = node_map.get(pid)
        if not p_node or n.get("node_type") != "ROOM":
            continue
        p_type = p_node.get("node_type")
        if p_type == "FACILITY":
            r_depth = (
                room_depth_by_id.get(nid)
                if room_depth_by_id is not None and nid in room_depth_by_id
                else get_room_depth_below_facility_in_memory(nid, node_map)
            )
            if r_depth != 1:
                continue
            if (pid, nid) not in existing_pairs:
                s_json = n.get("state_json")
                s_parsed = (json.loads(s_json) if isinstance(s_json, str) and s_json else s_json) if s_json else {}
                is_ent = bool(
                    n.get("is_entrance") == 1
                    or (isinstance(s_parsed, dict) and s_parsed.get("is_entrance") == 1)
                    or is_entrance_sublocation(n.get("name") or "")
                    or is_entrance_sublocation(nid or "")
                )
                has_any_edge = nid in nodes_with_edges
                if is_ent or not has_any_edge:
                    n_hidden = bool(
                        (is_node_hidden(n) or is_node_or_realm_hidden_in_memory(nid, node_map, discovered))
                        and nid not in discovered
                        and not include_hidden
                    )
                    if not n_hidden:
                        adj[pid].append((nid, 1))
                        adj[nid].append((pid, 1))
        elif p_type == "ROOM":
            if (pid, nid) not in existing_pairs and (nid, pid) not in existing_pairs and nid not in nodes_with_edges:
                n_hidden = bool(
                    (is_node_hidden(n) or is_node_or_realm_hidden_in_memory(nid, node_map, discovered))
                    and nid not in discovered
                    and not include_hidden
                )
                p_hidden = bool(
                    (is_node_hidden(p_node) or is_node_or_realm_hidden_in_memory(pid, node_map, discovered))
                    and pid not in discovered
                    and not include_hidden
                )
                if not n_hidden and not p_hidden:
                    adj[pid].append((nid, 1))
                    adj[nid].append((pid, 1))

    return adj


def find_spatial_path(
    session_id: int,
    from_node_id: str,
    to_node_id: str,
    include_hidden: bool = False,
    discovered_nodes: Optional[Set[str]] = None,
    allow_cross_realm: bool = False,
    *,
    graph_view: Any = None,
) -> List[str]:
    """
    Finds the shortest path of node IDs from from_node_id to to_node_id
    using Dijkstra's algorithm across world_edges plus implicit parent-child transitions.
    Excludes hidden nodes (or nodes inside hidden REALMs) unless discovered (A6).
    Blocks cross-realm paths unless `allow_cross_realm=True`, and even then traverses
    cross-realm links strictly via `PORTAL_EDGE_TYPES`.
    Returns an ordered list of node IDs: [from_node_id, ..., to_node_id].
    """
    if not session_id or not from_node_id or not to_node_id:
        return []
    if from_node_id == to_node_id:
        return [from_node_id]

    from .realms import (
        get_node_realm_id_in_memory,
        is_node_or_realm_hidden_in_memory,
    )

    if graph_view is not None:
        node_map = graph_view.nodes_by_id
        discovered = set(graph_view.discovered_nodes) | set(discovered_nodes or [])
        from_realm = graph_view.realm_id_by_node.get(from_node_id, "")
        to_realm = graph_view.realm_id_by_node.get(to_node_id, "")
        if not allow_cross_realm and from_realm and to_realm and from_realm != to_realm:
            return []
        to_node_obj = node_map.get(to_node_id)
        if (is_node_hidden(to_node_obj) or is_node_or_realm_hidden_in_memory(to_node_id, node_map, discovered)) and not include_hidden:
            if to_node_id not in discovered:
                return []
        adj = graph_view.get_path_adjacency(
            include_hidden=include_hidden,
            allow_cross_realm=allow_cross_realm,
            extra_discovered=discovered_nodes,
        )
    else:
        discovered = set(discovered_nodes or [])
        with db.get_conn() as conn:
            disc_rows = conn.execute(
                "SELECT node_id, is_dynamic, state_json FROM world_nodes WHERE session_id = ? AND (is_dynamic = 1 OR state_json LIKE '%discovered%')",
                (session_id,)
            ).fetchall()
            for dr in disc_rows:
                if int(dr["is_dynamic"] or 0) == 1:
                    discovered.add(dr["node_id"])
                else:
                    try:
                        _st = json.loads(dr["state_json"] or "{}") if isinstance(dr["state_json"], str) else (dr["state_json"] or {})
                    except Exception:
                        _st = {}
                    if isinstance(_st, dict) and _st.get("discovered") is True and not _st.get("is_hidden"):
                        discovered.add(dr["node_id"])

        edges = db.get_session_world_edges(session_id)
        nodes = db.get_session_world_nodes(session_id)
        node_map = {n["node_id"]: n for n in nodes if n.get("node_id")}

        from_realm = get_node_realm_id_in_memory(from_node_id, node_map)
        to_realm = get_node_realm_id_in_memory(to_node_id, node_map)
        if not allow_cross_realm and from_realm and to_realm and from_realm != to_realm:
            return []

        to_node_obj = node_map.get(to_node_id)
        if (is_node_hidden(to_node_obj) or is_node_or_realm_hidden_in_memory(to_node_id, node_map, discovered)) and not include_hidden:
            if to_node_id not in discovered:
                return []

        adj = _build_path_adjacency(
            nodes,
            node_map,
            edges,
            discovered,
            include_hidden=include_hidden,
            allow_cross_realm=allow_cross_realm,
        )

    dist = {from_node_id: 0}
    parent: Dict[str, Optional[str]] = {from_node_id: None}
    pq = [(0, from_node_id)]

    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, float("inf")):
            continue
        if u == to_node_id:
            break
        for v, w in adj.get(u, []):
            if d + w < dist.get(v, float("inf")):
                dist[v] = d + w
                parent[v] = u
                heapq.heappush(pq, (d + w, v))

    if to_node_id not in parent:
        return []

    path = []
    curr: Optional[str] = to_node_id
    while curr is not None:
        path.append(curr)
        curr = parent.get(curr)
    path.reverse()
    return path


def build_barrier_obstacle_choices(
    session_id: int,
    current_node_id: str,
    barrier_node_id: str,
    edge: dict = None,
    session: dict = None,
    party: list = None,
    *,
    graph_view: Any = None,
) -> list[dict]:
    """
    Constructs deterministic barrier breach/turnback choices when movement is halted at an obstacle:
      1. Unlock with Key (if party holds matching key)
      2. Attempt Lockpicking / Force Passage (skill check)
      3. Turn Back / Explore Current Room
    Returns clean dictionaries adhering to JSON serialization contracts (zero dataclass objects).
    """
    edge = edge or {}
    session = session or {}
    if graph_view is not None:
        barrier_node = graph_view.get_node(barrier_node_id) if barrier_node_id else None
        curr_node = graph_view.get_node(current_node_id) if current_node_id else None
    else:
        barrier_node = db.get_world_node(session_id, barrier_node_id) if session_id and barrier_node_id else None
        curr_node = db.get_world_node(session_id, current_node_id) if session_id and current_node_id else None
    b_name = (barrier_node.get("name") if barrier_node else barrier_node_id) or "Area"
    c_name = (curr_node.get("name") if curr_node else current_node_id) or "Current Area"

    choices: list[dict] = []

    # 1. Key Check
    key_name = edge.get("lock_key_item") or ""
    has_key = False
    if key_name and party:
        k_low = key_name.strip().lower()
        for member in party:
            inv = member[1] if isinstance(member, (tuple, list)) and len(member) > 1 else (member.get("inventory", []) if isinstance(member, dict) else [])
            for it in inv:
                it_nm = str(it.get("name") if isinstance(it, dict) else it).strip().lower()
                if k_low in it_nm or it_nm in k_low:
                    has_key = True
                    break
            if has_key:
                break

    if has_key:
        choices.append({
            "label": f"Use {key_name} to unlock pathway to {b_name}",
            "stat": "NONE",
            "requirement": 0,
            "target_node_id": barrier_node_id,
            "sub_intent": "use_key",
            "is_barrier_breach": True,
        })

    # 2. Skill Check choice (Lockpick or Force Door)
    check_stat = str(edge.get("skill_check_type") or "AGI").upper()
    if check_stat not in ("AGI", "STR", "INT", "PER", "CHA", "END"):
        check_stat = "AGI"
    dc = int(edge.get("skill_check_dc") or 12)
    action_verb = "Pick the lock leading to" if check_stat == "AGI" else "Force passage into"
    choices.append({
        "label": f"{action_verb} {b_name}",
        "stat": check_stat,
        "requirement": dc,
        "target_node_id": barrier_node_id,
        "sub_intent": "lockpick" if check_stat == "AGI" else "force_barrier",
        "is_barrier_breach": True,
    })

    # 3. Turn Back / Alternative
    choices.append({
        "label": f"Turn back and remain in {c_name}",
        "stat": "NONE",
        "requirement": 0,
        "target_node_id": current_node_id,
        "sub_intent": "turn_back",
    })

    return choices


def evaluate_spatial_route(
    session_id: int,
    route_node_ids: List[str],
    session: dict,
    party: list = None,
    actions: list = None,
    traveling_companions: list = None,
    persist_db: bool = True,
    *,
    graph_view: Any = None,
) -> dict[str, Any]:
    """
    Evaluates a planned multi-node route:
    - Verifies locks, keys, and skill check DC on each edge (Q3, A3)
    - Checks curfew and access gates (A4)
    - Halts immediately at the pre-barrier node on failure (A1)
    - Detects mid-route ambush interruptions (A11)
    - Checks transit hub fare gating (A13)
    - Applies companion privacy gating and auto-reunion (A2, A9)
    """
    if not route_node_ids:
        curr_nid = session.get("current_node_id") or ""
        curr_loc = session.get("current_location") or ""
        return {
            "success": True,
            "effective_node_id": curr_nid,
            "effective_location": curr_loc,
            "focal_point": None,
            "traversed_nodes": [curr_nid] if curr_nid else [],
            "travel_minutes": 0,
            "gated": False,
            "barrier_node_id": None,
            "stage_directives": [],
            "waiting_outside_companions": [],
            "traveling_companions": traveling_companions or [],
            "unlocked_edges": [],
            "unlocked_nodes": [],
            "consumed_key_items": [],
            "staged_folklore_ops": {},
        }

    effective_node_id = route_node_ids[0]
    traversed_nodes = [effective_node_id]
    accumulated_minutes = 0
    gated = False
    barrier_node_id = None
    halt_focal_point: Optional[str] = None
    stage_directives: List[str] = []
    unlocked_edges: List[Tuple[str, str]] = []
    unlocked_nodes: List[str] = []
    materialized_units: List[str] = []
    consumed_key_items: List[dict] = []
    staged_folklore_ops: Dict[str, Any] = {}
    last_gate_res: Optional[dict] = None

    # Gather party inventory
    inventory_items: List[str] = []
    inv_objs: List[Any] = []
    for member in (party or []):
        c_obj = member[0] if isinstance(member, (tuple, list)) else member
        inv_list = []
        if isinstance(member, (tuple, list)) and len(member) > 1 and isinstance(member[1], list):
            inv_list = member[1]
        elif isinstance(c_obj, dict) and c_obj.get("inventory"):
            inv_list = c_obj["inventory"]
        elif isinstance(c_obj, dict) and c_obj.get("user_id"):
            inv_list = db.get_inventory(c_obj["user_id"]) or []

        for it in (inv_list or []):
            it_name = str(it.get("name") if isinstance(it, dict) else it).strip().lower()
            inventory_items.append(it_name)
            inv_objs.append((c_obj, it, inv_list))

    # Evaluate action check tier if player attempted breach across any party action
    action_check_tier = None
    for act_cand in (actions or []):
        if isinstance(act_cand, dict) and act_cand.get("check"):
            chk = act_cand["check"]
            cand_tier = str(chk.get("tier", "success") if isinstance(chk, dict) else getattr(chk, "tier", "success")).lower()
            action_check_tier = cand_tier
            if cand_tier in ("critical_success", "crit_success", "success", "partial_success"):
                break

    active_gv = graph_view

    def _get_node_rt(nid: str) -> Optional[dict]:
        if active_gv is not None:
            return active_gv.get_node(nid)
        return db.get_world_node(session_id, nid)

    def _get_state_rt(nid: str) -> dict:
        if active_gv is not None:
            return active_gv.get_node_state(nid)
        return db.get_world_node_state(session_id, nid)

    # Step through each hop
    for i in range(len(route_node_ids) - 1):
        u = route_node_ids[i]
        v = route_node_ids[i + 1]
        edge = get_edge_between(session_id, u, v, graph_view=active_gv)
        travel_cost = max(1, int(edge.get("travel_minutes") or 2))

        # 1. Edge Lock Check (A3)
        if edge.get("is_locked"):
            key_req = str(edge.get("lock_key_item") or "").strip().lower()
            has_key = False
            matching_it_obj = None

            if key_req:
                for c_obj, it, inv_list in inv_objs:
                    it_nm = str(it.get("name") if isinstance(it, dict) else it).strip().lower()
                    if key_req in it_nm or it_nm in key_req:
                        has_key = True
                        matching_it_obj = (c_obj, it, inv_list)
                        break

            # Check if unlocked by key
            if has_key and matching_it_obj:
                c_obj, it, inv_list = matching_it_obj
                unlocked_nodes.append(v)
                unlocked_edges.append((u, v))
                if persist_db:
                    try:
                        from mechanics.world.locations.access_gate import record_node_unlock
                        record_node_unlock(session_id, v)
                    except Exception:
                        pass
                    with db.get_conn() as conn:
                        conn.execute(
                            "UPDATE world_edges SET is_locked = 0 WHERE session_id = ? AND ((from_node_id = ? AND to_node_id = ?) OR (from_node_id = ? AND to_node_id = ? AND is_bidirectional = 1))",
                            (session_id, u, v, v, u)
                        )
                    if active_gv is not None:
                        active_gv.clear_volatile_caches()
                        active_gv = None

                # Standard keys remain in inventory; single-use keys are consumed (A3)
                is_single_use = (
                    isinstance(it, dict)
                    and (
                        it.get("is_single_use")
                        or it.get("consumable")
                        or str(it.get("item_type", "")).lower() in ("consumable", "single_use")
                    )
                )
                if is_single_use:
                    try:
                        inv_list.remove(it)
                    except Exception:
                        pass
                    if isinstance(c_obj, dict) and c_obj.get("user_id"):
                        consumed_key_items.append({
                            "user_id": c_obj["user_id"],
                            "item_id": it.get("id"),
                            "name": it.get("name", ""),
                        })
                        if persist_db:
                            try:
                                if it.get("id"):
                                    db.remove_item(c_obj["user_id"], it["id"])
                                else:
                                    db.remove_item_by_name(c_obj["user_id"], it.get("name", ""))
                            except Exception:
                                pass
            else:
                # Check skill check lockpick/force (A4)
                skill_req = str(edge.get("skill_check_type") or "").strip().upper()
                is_skill_success = bool(action_check_tier) and action_check_tier in ("critical_success", "crit_success", "success", "partial_success")
                if skill_req and is_skill_success:
                    unlocked_edges.append((u, v))
                    if persist_db:
                        with db.get_conn() as conn:
                            conn.execute(
                                "UPDATE world_edges SET is_locked = 0 WHERE session_id = ? AND ((from_node_id = ? AND to_node_id = ?) OR (from_node_id = ? AND to_node_id = ? AND is_bidirectional = 1))",
                                (session_id, u, v, v, u)
                            )
                        if active_gv is not None:
                            active_gv.clear_volatile_caches()
                            active_gv = None
                else:
                    # Halt at preceding accessible node u (Q3, A1)
                    gated = True
                    barrier_node_id = v
                    last_gate_res = {"gated": True, "node_id": v, "reason_code": "locked_edge"}
                    v_node = _get_node_rt(v)
                    v_name = (v_node.get("name") if v_node else v) or v
                    stage_directives.append(
                        f"[STAGE DIRECTION — ACCESS BLOCKED]: The pathway to {v_name} is locked. "
                        f"Requires key '{edge.get('lock_key_item') or 'Key'}' or lockpicking check."
                    )
                    break

        # 2. Transit Hub Fare Gating (A13)
        if edge.get("edge_type") == "transit_hub" or edge.get("is_transit_hub") == 1:
            fare_key = str(edge.get("lock_key_item") or "").strip().lower()
            if fare_key and not any(fare_key in item for item in inventory_items):
                gated = True
                barrier_node_id = v
                last_gate_res = {"gated": True, "node_id": v, "reason_code": "transit_fare"}
                v_node = _get_node_rt(v)
                v_name = (v_node.get("name") if v_node else v) or v
                stage_directives.append(
                    f"[STAGE DIRECTION — ACCESS BLOCKED]: Transit requires {edge.get('lock_key_item')} to travel to {v_name}."
                )
                break

        # 3. Node Access Gate / Curfew Verification (A4)
        from mechanics.world.locations.access_gate import evaluate_node_access_gate
        gate_res = evaluate_node_access_gate(
            session_id, v, session,
            actions=actions, party=party, companions=traveling_companions,
            persist_db=persist_db,
            graph_view=active_gv,
        )
        if isinstance(gate_res.get("staged_folklore_ops"), dict) and gate_res["staged_folklore_ops"]:
            staged_folklore_ops.update(gate_res["staged_folklore_ops"])
        if (
            persist_db
            and not gate_res.get("gated")
            and gate_res.get("unlocked_by") in ("love_hotel_suite_payment", "partner_treated_suite")
            and active_gv is not None
            and not hasattr(active_gv, "refresh_from_db")
        ):
            active_gv.clear_volatile_caches()
            active_gv = None
        if gate_res.get("gated"):
            gated = True
            barrier_node_id = v
            last_gate_res = gate_res
            v_node = _get_node_rt(v)
            v_name = (v_node.get("name") if v_node else v) or v
            reason = gate_res.get("reason") or gate_res.get("reason_label") or "Access restricted"
            stage_directives.append(
                f"[STAGE DIRECTION — ACCESS BLOCKED]: Access to {v_name} halted. Reason: {reason}."
            )
            if gate_res.get("prompt_directive") and gate_res["prompt_directive"] not in stage_directives:
                stage_directives.append(gate_res["prompt_directive"])
            break
        elif gate_res.get("prompt_directive") and gate_res["prompt_directive"] not in stage_directives:
            stage_directives.append(gate_res["prompt_directive"])

        # 4. Mid-Route Ambush / Encounter Interruption (A11)
        if v != route_node_ids[-1]:
            # Intermediate node check
            v_state = _get_state_rt(v)
            if v_state.get("active_ambush") or v_state.get("hostile_patrol"):
                accumulated_minutes += travel_cost
                effective_node_id = v
                traversed_nodes.append(v)
                v_node = _get_node_rt(v)
                v_name = (v_node.get("name") if v_node else v) or v
                stage_directives.append(
                    f"[STAGE DIRECTION — AMBUSH INTERRUPTION]: Journey interrupted at {v_name}! Hostile forces block the route."
                )
                break

            # Covert threshold halting (Blueprint 9B)
            from mechanics.stealth import any_actor_hidden, get_session_stealth_state
            st_state = get_session_stealth_state(session)
            if any_actor_hidden(session) and (v_state.get("has_sentries") or v_state.get("hostile_patrol") or v_state.get("alert_level") in ("suspicious", "searching")):
                alert_stage = st_state.get("alert_level", "unaware")
                if alert_stage in ("suspicious", "searching", "detected"):
                    accumulated_minutes += travel_cost
                    effective_node_id = v
                    traversed_nodes.append(v)
                    v_node = _get_node_rt(v)
                    v_name = (v_node.get("name") if v_node else v) or v
                    stage_directives.append(
                        f"[STAGE DIRECTION — STEALTH CHECKPOINT HALT]: Covert movement halted at {v_name}. "
                        f"Sentries are alert ({alert_stage.upper()} {st_state.get('detection_meter', 0)}%) — pausing for player tactical command "
                        f"(do NOT print raw percentages or stage names in narrative prose)."
                    )
                    break

        # Successfully traversed hop
        accumulated_minutes += travel_cost
        effective_node_id = v
        traversed_nodes.append(v)

    from .room_tree import (
        CONTAINER_SPACE_ROLES,
        get_node_space_role,
        get_owning_unit_in_memory,
        is_unit_interior_hidden,
        resolve_landing_node_id,
    )
    from .unit_templates import ensure_unit_interior_materialized

    if not gated and len(traversed_nodes) >= 2 and effective_node_id:
        land_node = _get_node_rt(effective_node_id)
        if land_node and get_node_space_role(land_node) in CONTAINER_SPACE_ROLES:
            prev_hop = traversed_nodes[-2]
            nodes_for_land = (
                dict(active_gv.nodes_by_id)
                if active_gv is not None
                else {
                    str(n.get("node_id") or ""): n
                    for n in (db.get_session_world_nodes(session_id) or [])
                    if n.get("node_id")
                }
            )
            prev_unit = get_owning_unit_in_memory(prev_hop, nodes_for_land)
            came_from_inside = bool(prev_unit and str(prev_unit.get("node_id") or "") == str(effective_node_id))
            if not came_from_inside:
                if persist_db:
                    land_state = _get_state_rt(effective_node_id)
                    if land_state.get("unit_template_id") and not land_state.get("unit_materialized"):
                        mat_turn = int(session.get("target_turn") or (int(session.get("turn_count") or 0) + 1))
                        mat_res = ensure_unit_interior_materialized(session_id, effective_node_id, turn_number=mat_turn)
                        if mat_res.get("materialized"):
                            materialized_units.append(str(effective_node_id))
                            if active_gv is not None:
                                if hasattr(active_gv, "refresh_from_db"):
                                    active_gv.refresh_from_db()
                                    nodes_for_land = dict(active_gv.nodes_by_id)
                                else:
                                    active_gv.clear_volatile_caches()
                                    active_gv = None
                                    nodes_for_land = {
                                        str(n.get("node_id") or ""): n
                                        for n in (db.get_session_world_nodes(session_id) or [])
                                        if n.get("node_id")
                                    }
                            else:
                                nodes_for_land = {
                                    str(n.get("node_id") or ""): n
                                    for n in (db.get_session_world_nodes(session_id) or [])
                                    if n.get("node_id")
                                }
                landing_id = resolve_landing_node_id(effective_node_id, nodes_for_land)
                if landing_id and landing_id != effective_node_id:
                    traversed_nodes.append(landing_id)
                    already_at_unit_door = (
                        str(session.get("current_node_id") or "") == str(effective_node_id)
                        or str(prev_hop) == str(landing_id)
                    )
                    effective_node_id = landing_id
                    if not already_at_unit_door:
                        accumulated_minutes += 1

    if gated and barrier_node_id:
        b_node = _get_node_rt(barrier_node_id)
        v_name = (b_node.get("name") if b_node else barrier_node_id) or barrier_node_id
        if last_gate_res and last_gate_res.get("halt_location_override"):
            effective_location = last_gate_res["halt_location_override"]
            override_nid = str(last_gate_res.get("node_id") or "").strip()
            if override_nid and _get_node_rt(override_nid):
                effective_node_id = override_nid
            halt_focal_point = last_gate_res.get("focal_point") or f"Outside the Locked Entrance ({v_name})"
        else:
            u_node = _get_node_rt(effective_node_id)
            u_loc = format_node_hierarchy(session_id, effective_node_id, graph_view=active_gv)
            gate_reason = str((last_gate_res or {}).get("reason_code") or "")
            if gate_reason in ("locked_edge", "transit_fare") or (u_node and u_node.get("node_type") == "ROOM"):
                effective_location = u_loc
                halt_focal_point = (last_gate_res or {}).get("focal_point") or f"Outside the Locked Entrance ({v_name})"
            else:
                sep = "➔" if "➔" in u_loc else "->"
                parts = [p.strip() for p in u_loc.split(sep) if p.strip()]
                if len(parts) >= 2:
                    effective_location = f"{parts[0]} ➔ {parts[1]} ➔ Outside the Locked Entrance ({v_name})"
                else:
                    effective_location = f"{u_loc} ➔ Outside the Locked Entrance ({v_name})"
                halt_focal_point = (last_gate_res or {}).get("focal_point") or f"Outside the Locked Entrance ({v_name})"
    else:
        effective_location = format_node_hierarchy(session_id, effective_node_id, graph_view=active_gv)

    # 5. Companion Privacy Filter (A2, A9 — parks uninvolved companions across public -> discreet -> private)
    from mechanics.characters.physical_state.venues_barriers import classify_venue_privacy_tier

    dest_node = _get_node_rt(effective_node_id)
    dest_tier = classify_venue_privacy_tier(
        location_str=effective_location,
        node_id=effective_node_id,
        session_id=session_id,
        node=dest_node,
    )
    is_reloc_act = any(
        isinstance(a, dict)
        and (
            a.get("_privacy_nudge")
            or a.get("is_privacy_nudge")
            or str(a.get("sub_intent") or "").lower() in ("privacy_nudge", "relocate_discreet", "relocate_private")
        )
        for a in (actions or [])
    )
    dialogue_partners = {str(dp).strip().lower() for dp in (session.get("dialogue_partners") or []) if str(dp or "").strip()}
    if session.get("dialogue_partner"):
        dialogue_partners.add(str(session["dialogue_partner"]).strip().lower())

    active_companions = list(traveling_companions or [])
    waiting_outside: List[dict] = []
    following_inside: List[dict] = []

    should_park_uninvolved = (dest_tier == "private") or (
        dest_tier == "discreet" and (bool(dialogue_partners) or is_reloc_act)
    )
    if should_park_uninvolved:
        intimacy_state = session.get("intimacy_state") or {}

        for comp in active_companions:
            c_name = str(comp.get("name") or "").strip()
            c_low = c_name.lower()
            is_intimate = (
                c_low in intimacy_state
                or comp.get("affinity", 0) >= 80
                or c_low in dialogue_partners
                or bool(comp.get("is_romantic") or comp.get("active_rendezvous"))
            )
            if is_intimate:
                following_inside.append(comp)
            else:
                waiting_outside.append(comp)

        if waiting_outside:
            park_node_id = ""
            park_room_name = ""
            park_location = ""
            if dest_tier == "private" and session_id and effective_node_id:
                nodes_for_park = (
                    dict(active_gv.nodes_by_id)
                    if active_gv is not None
                    else {
                        str(n.get("node_id") or ""): n
                        for n in (db.get_session_world_nodes(session_id) or [])
                        if n.get("node_id")
                    }
                )
                if active_gv is not None and hasattr(active_gv, "get_access_eval_context"):
                    park_eval_ctx = dict(active_gv.get_access_eval_context(session=session) or {})
                else:
                    from .access_gate import build_access_eval_context
                    park_eval_ctx = dict(
                        build_access_eval_context(
                            session_id,
                            session=session,
                            all_nodes=list(nodes_for_park.values()),
                        ) or {}
                    )
                park_eval_ctx.setdefault("session", session)
                if not park_eval_ctx.get("spare_key_units") and session.get("spare_key_units"):
                    park_eval_ctx["spare_key_units"] = set(session["spare_key_units"])
                if not park_eval_ctx.get("visited_nodes") and session.get("visited_nodes"):
                    park_eval_ctx["visited_nodes"] = set(session["visited_nodes"])
                park_props = (
                    park_eval_ctx.get("player_properties")
                    if "player_properties" in park_eval_ctx
                    else db.get_player_properties(session_id)
                )
                owning_unit = get_owning_unit_in_memory(effective_node_id, nodes_for_park)
                if owning_unit:
                    owning_unit_id = str(owning_unit.get("node_id") or "")
                    unit_unlocked = (owning_unit_id in unlocked_nodes) or not is_unit_interior_hidden(
                        owning_unit,
                        nodes_for_park,
                        eval_ctx=park_eval_ctx,
                        player_properties=park_props,
                        unlocked_nodes=set(unlocked_nodes),
                    )
                    if unit_unlocked:
                        cand_park_id = resolve_landing_node_id(owning_unit_id, nodes_for_park)
                        cand_park_node = nodes_for_park.get(cand_park_id)
                        if cand_park_id and cand_park_id != effective_node_id and cand_park_node:
                            park_node_id = cand_park_id
                            park_room_name = str(cand_park_node.get("name") or cand_park_id)
                            park_location = format_node_hierarchy(session_id, cand_park_id, graph_view=active_gv)
                else:
                    from .residences import get_player_owned_or_starter_property_for_node
                    from .room_tree import get_descendants_in_memory, get_owning_facility_in_memory

                    owning_fac = get_owning_facility_in_memory(effective_node_id, nodes_for_park)
                    owning_fac_id = str((owning_fac or {}).get("node_id") or "").strip()
                    owned_home = (
                        get_player_owned_or_starter_property_for_node(
                            session_id,
                            owning_fac_id,
                            session=session,
                            player_properties=park_props,
                        )
                        if owning_fac_id
                        else None
                    )
                    if owned_home and owning_fac_id:
                        _PARK_LIVING_TOKENS = (
                            "living_room", "living room", "salon", "tea_room", "tea room",
                            "tea_parlor", "tea parlor", "sitting_hall", "sitting hall",
                            "hearth_hall", "hearth hall", "lounge", "parlor", "sunroom",
                        )
                        _PARK_SECONDARY_EXCL = (
                            "kitchen", "galley", "pantry", "deck", "veranda", "engawa",
                            "foyer", "vestibule", "porch", "portico", "gatehouse",
                        )
                        park_cands: list[tuple[int, str, dict[str, Any]]] = []
                        for desc_n in get_descendants_in_memory(owning_fac_id, nodes_for_park):
                            d_id = str(desc_n.get("node_id") or "").strip()
                            if not d_id or d_id == effective_node_id:
                                continue
                            if str(desc_n.get("node_type") or "").upper() != "ROOM":
                                continue
                            if get_node_space_role(desc_n) in CONTAINER_SPACE_ROLES or get_node_space_role(desc_n) == "alcove":
                                continue
                            d_priv = str(desc_n.get("privacy_level") or "").strip().lower()
                            if d_priv != "semi_private":
                                continue
                            d_probe = f"{d_id} {desc_n.get('name') or ''}".lower()
                            if any(tok in d_probe for tok in _PARK_LIVING_TOKENS):
                                pri = 0
                            elif not any(tok in d_probe for tok in _PARK_SECONDARY_EXCL):
                                pri = 1
                            else:
                                pri = 2
                            park_cands.append((pri, d_id, desc_n))
                        if park_cands:
                            park_cands.sort(key=lambda item: (item[0], item[1]))
                            cand_park_id = park_cands[0][1]
                            cand_park_node = park_cands[0][2]
                            park_node_id = cand_park_id
                            park_room_name = str(cand_park_node.get("name") or cand_park_id)
                            park_location = format_node_hierarchy(session_id, cand_park_id, graph_view=active_gv)

            parked_waiting: List[dict] = []
            for c_entry in waiting_outside:
                if isinstance(c_entry, dict) and park_node_id:
                    c_park = dict(c_entry)
                    c_park["waiting_node_id"] = park_node_id
                    c_park["waiting_location"] = park_location
                    c_park["waiting_room_name"] = park_room_name
                    parked_waiting.append(c_park)
                else:
                    parked_waiting.append(c_entry)
            waiting_outside = parked_waiting

            existing_wait = list(session.get("waiting_outside_companions") or [])
            merged_wait: list[dict] = []
            seen_wait: set[str] = set()
            for c_entry in existing_wait + waiting_outside:
                if not isinstance(c_entry, dict):
                    continue
                c_key = str(c_entry.get("name") or c_entry.get("npc_id") or "").strip().lower()
                if c_key and c_key in seen_wait:
                    continue
                if c_key:
                    seen_wait.add(c_key)
                merged_wait.append(c_entry)
            names = ", ".join(c.get("name", "Companion") for c in waiting_outside)
            room_name = (dest_node.get("name") if dest_node else "Private Room") or "Private Room"
            if park_room_name:
                stage_directives.append(
                    f"[STAGE DIRECTION — PRIVACY GATE]: {names} wait in {park_room_name} while the player enters {room_name}."
                )
            else:
                stage_directives.append(
                    f"[STAGE DIRECTION — PRIVACY GATE]: {names} wait outside in the hallway while the player enters {room_name}."
                )
            session["waiting_outside_companions"] = merged_wait
            traveling_companions = following_inside
    elif dest_tier == "discreet":
        # Stay parked while remaining in a discreet venue (public -> discreet -> private continuity)
        pass
    else:
        # Returning to public space: Auto-rejoin waiting companions (A9),
        # unless destination realm itself enforces restrict_companions.
        from mechanics.world.locations.realms import get_realm_rules, get_realm_rules_for_node

        if active_gv is not None and effective_node_id:
            _r_id_pf = active_gv.realm_id_by_node.get(str(effective_node_id), "")
            _dest_r_rules_pf = get_realm_rules(active_gv.get_node(_r_id_pf)) if _r_id_pf else {}
        else:
            _dest_r_rules_pf = (
                get_realm_rules_for_node(session_id, effective_node_id)
                if (session_id and effective_node_id)
                else {}
            )
        previously_waiting = session.get("waiting_outside_companions") or []
        if previously_waiting and not _dest_r_rules_pf.get("restrict_companions"):
            active_companions.extend(previously_waiting)
            traveling_companions = active_companions
            session["waiting_outside_companions"] = []
            names = ", ".join(c.get("name", "Companion") for c in previously_waiting)
            stage_directives.append(
                f"[STAGE DIRECTION — COMPANION REUNION]: {names} re-join the party upon exiting into public space."
            )

    barrier_choices = []
    if gated and barrier_node_id:
        if isinstance(last_gate_res, dict) and last_gate_res.get("barrier_choices"):
            barrier_choices = list(last_gate_res["barrier_choices"])
        else:
            barrier_edge = get_edge_between(session_id, effective_node_id, barrier_node_id, graph_view=active_gv)
            barrier_choices = build_barrier_obstacle_choices(
                session_id=session_id,
                current_node_id=effective_node_id,
                barrier_node_id=barrier_node_id,
                edge=barrier_edge,
                session=session,
                party=party,
                graph_view=active_gv,
            )
        last_gate_res = dict(last_gate_res) if isinstance(last_gate_res, dict) else {"gated": True}
        last_gate_res.update({"barrier_node_id": barrier_node_id, "barrier_choices": barrier_choices})

    active_threshold_barrier = None
    if gated and barrier_node_id:
        b_node_tb = _get_node_rt(barrier_node_id)
        b_name_tb = (b_node_tb.get("name") if b_node_tb else barrier_node_id) or barrier_node_id
        if isinstance(last_gate_res, dict) and isinstance(last_gate_res.get("threshold_barrier"), dict):
            active_threshold_barrier = dict(last_gate_res["threshold_barrier"])
        else:
            active_threshold_barrier = {
                "barrier_node_id": str(barrier_node_id),
                "label": str(halt_focal_point or f"Outside the Locked Entrance ({b_name_tb})"),
                "reason_code": str((last_gate_res or {}).get("reason_code") or "locked"),
                "node_name": str(b_name_tb),
            }

    return {
        "success": not gated,
        "effective_node_id": effective_node_id,
        "effective_location": effective_location,
        "focal_point": halt_focal_point,
        "active_threshold_barrier": active_threshold_barrier,
        "traversed_nodes": traversed_nodes,
        "travel_minutes": accumulated_minutes,
        "gated": gated,
        "barrier_node_id": barrier_node_id,
        "access_gate": last_gate_res if (gated and last_gate_res) else {"gated": False},
        "barrier_choices": barrier_choices,
        "stage_directives": stage_directives,
        "waiting_outside_companions": waiting_outside,
        "traveling_companions": traveling_companions or [],
        "unlocked_edges": unlocked_edges,
        "unlocked_nodes": unlocked_nodes,
        "materialized_units": materialized_units,
        "graph_dirty": bool(materialized_units or unlocked_edges or unlocked_nodes),
        "consumed_key_items": consumed_key_items,
        "staged_folklore_ops": staged_folklore_ops,
    }


def resolve_flee_destination(
    session_id: int,
    current_node_id: str,
    previous_node_id: Optional[str] = None,
) -> Tuple[str, str]:
    """
    Deterministically computes the retreat destination when fleeing combat or evicted (A7, A12).
    Stays strictly inside the current realm unless retreating directly across an unlocked
    bidirectional entry portal edge while not in lockdown_until_cleared.
    Returns (retreat_node_id, retreat_location_str).
    """
    if not session_id or not current_node_id:
        return ("", "")

    from .realms import PORTAL_EDGE_TYPES, get_node_realm_id_in_memory, get_realm_rules

    nodes = db.get_session_world_nodes(session_id) or []
    node_map = {n["node_id"]: n for n in nodes if n.get("node_id")}
    curr_realm_id = get_node_realm_id_in_memory(current_node_id, node_map)
    curr_realm_node = node_map.get(curr_realm_id)
    curr_realm_rules = get_realm_rules(curr_realm_node)
    in_lockdown = bool(curr_realm_rules.get("exit_mode") == "lockdown_until_cleared" and not curr_realm_rules.get("pacified"))

    # 1. Check reverse edge to previous_node_id (A7)
    if previous_node_id and previous_node_id != current_node_id:
        prev_node = db.get_world_node(session_id, previous_node_id)
        if prev_node:
            prev_realm_id = get_node_realm_id_in_memory(previous_node_id, node_map)
            edge = get_edge_between(session_id, previous_node_id, current_node_id)
            same_realm = (not curr_realm_id or not prev_realm_id or curr_realm_id == prev_realm_id)
            portal_escape_ok = (
                not same_realm
                and not in_lockdown
                and str(edge.get("edge_type") or "") in PORTAL_EDGE_TYPES
                and not int(edge.get("is_locked") or 0)
            )
            if edge.get("is_bidirectional", 1) != 0 and (same_realm or portal_escape_ok):
                loc_str = format_node_hierarchy(session_id, previous_node_id)
                return (previous_node_id, loc_str)

    # 2. One-way entry edge or missing history: Cascade within the same realm (A12)
    curr_node = db.get_world_node(session_id, current_node_id)
    if curr_node:
        parent_id = curr_node.get("parent_id")
        p_node = node_map.get(parent_id) if parent_id else None
        if parent_id and p_node and str(p_node.get("node_type") or "").upper() != "REALM":
            for n in nodes:
                if n.get("parent_id") == parent_id and n.get("node_type") == "ROOM" and n.get("node_id") != current_node_id:
                    nm = n.get("name", "").lower()
                    if any(ent in nm for ent in ("entrance", "lobby", "foyer", "main hall", "courtyard", "landing", "airlock")):
                        return (n["node_id"], format_node_hierarchy(session_id, n["node_id"]))
            return (parent_id, format_node_hierarchy(session_id, parent_id))

        # Pocket realm or node directly under REALM: retreat to adjacent intra-realm room or entrance
        edges = db.get_session_world_edges(session_id) or []
        for e in edges:
            u, v = e.get("from_node_id"), e.get("to_node_id")
            nb = v if u == current_node_id else (u if v == current_node_id and e.get("is_bidirectional", 1) != 0 else None)
            if nb and nb != current_node_id and get_node_realm_id_in_memory(nb, node_map) == curr_realm_id:
                nb_obj = node_map.get(nb)
                if nb_obj and str(nb_obj.get("node_type") or "").upper() != "REALM":
                    return (nb, format_node_hierarchy(session_id, nb))
        for n in nodes:
            nid = n.get("node_id")
            if nid and nid != current_node_id and str(n.get("node_type") or "").upper() == "ROOM":
                if not curr_realm_id or get_node_realm_id_in_memory(nid, node_map) == curr_realm_id:
                    return (nid, format_node_hierarchy(session_id, nid))

    return (current_node_id, format_node_hierarchy(session_id, current_node_id))


def resolve_safe_open_eviction_destination(
    session_id: int,
    current_node_id: Optional[str] = None,
    current_day: int = 1,
    current_minute: int = 480,
    scen_key: str = "high_school_drama",
    current_location: str = "",
    previous_node_id: Optional[str] = None,
) -> Tuple[str, str]:
    """
    Deterministically resolves the nearest currently-open, non-curfewed public node
    when a player is evicted from a restricted, private, or curfew-locked area.
    - Daytime campus trespass (07:00–20:00) evicts to the nearest open school hallway/foyer/courtyard.
    - Night campus curfew (20:00–07:00) evicts outside to the School Main Gates exterior / public street
      rather than leaving the player inside a curfewed hallway.
    """
    if not session_id:
        return ("", "")

    start_nid = str(current_node_id or "").strip()
    if not start_nid and current_location:
        try:
            start_nid = db.resolve_node_id_from_location(session_id, current_location) or ""
        except Exception:
            start_nid = ""

    safe_min = int(current_minute or 480) % 1440
    from mechanics.world.presence.world_schedule import (
        is_abandoned_school_node,
        is_campus_node_or_location,
        is_high_school_setting,
    )
    from .access_gate import get_node_effective_access_info

    from .realms import get_node_realm_id_in_memory, is_node_or_realm_hidden_in_memory
    from .room_tree import (
        CONTAINER_SPACE_ROLES,
        get_descendants_in_memory,
        get_node_space_role,
        get_owning_facility_in_memory,
        get_owning_unit_in_memory,
    )

    all_nodes_for_realm = db.get_session_world_nodes(session_id) or []
    realm_node_map = {n["node_id"]: n for n in all_nodes_for_realm if n.get("node_id")}
    start_node = realm_node_map.get(start_nid) or (db.get_world_node(session_id, start_nid) if start_nid else None)
    start_parent = (
        realm_node_map.get(start_node["parent_id"]) or db.get_world_node(session_id, start_node["parent_id"])
        if (start_node and start_node.get("parent_id"))
        else None
    )
    owning_fac = get_owning_facility_in_memory(start_nid, realm_node_map) if start_nid else None
    campus_ref_parent = owning_fac or start_parent

    # 1. High School Night Curfew (20:00–07:00): Campus buildings are all under curfew lockdown,
    # so security escorts the player outside to the School Main Gates exterior or public street.
    if is_high_school_setting(scen_key) and (safe_min >= 1200 or safe_min < 420):
        on_campus = is_campus_node_or_location(
            start_node, campus_ref_parent, location_str=current_location, session_id=session_id, scen_key=scen_key
        )
        if on_campus and not is_abandoned_school_node(start_node, campus_ref_parent, location_str=current_location):
            from .seeds import get_session_school_name
            school_zone = get_session_school_name(session_id, scen_key) or "Main Academy Campus"
            for gate_nid in ("loc_school_gate", "sub_school_gate"):
                if start_nid != gate_nid and db.get_world_node(session_id, gate_nid):
                    return (gate_nid, f"{school_zone} ➔ School Main Gates ➔ Outside the Locked Entrance")
            for street_nid in ("loc_city_square", "loc_local_park", "loc_convenience_store"):
                if db.get_world_node(session_id, street_nid):
                    return (street_nid, format_node_hierarchy(session_id, street_nid))
            return ("loc_school_gate", f"{school_zone} ➔ School Main Gates ➔ Outside the Locked Entrance")

    start_realm_id = get_node_realm_id_in_memory(start_nid, realm_node_map) if start_nid else ""

    def _is_safe_open_public(nid: str) -> bool:
        if not nid or nid == start_nid:
            return False
        n_obj = db.get_world_node(session_id, nid)
        if not n_obj or n_obj.get("is_hidden") or is_node_or_realm_hidden_in_memory(nid, realm_node_map):
            return False
        if str(n_obj.get("node_type") or "").upper() in ("ZONE", "REALM"):
            return False
        if start_realm_id and get_node_realm_id_in_memory(nid, realm_node_map) != start_realm_id:
            return False
        if str(n_obj.get("privacy_level") or "public").lower() == "private":
            return False
        info = get_node_effective_access_info(
            session_id, nid, current_day=current_day, current_minute=current_minute, scen_key=scen_key
        )
        return bool(
            info.get("access_tier") == "open"
            and not info.get("curfew_active")
            and not info.get("is_trespassing")
            and not info.get("schedule_locked")
        )

    def _is_hallway_or_lobby(nid: str) -> bool:
        n_obj = db.get_world_node(session_id, nid) or {}
        nm = f"{nid} {n_obj.get('name', '')}".lower()
        return any(
            k in nm
            for k in ("foyer", "hallway", "corridor", "lobby", "entrance", "courtyard", "commons", "gate", "plaza", "square", "street")
        )

    all_nodes = all_nodes_for_realm

    # 1b. Alcove eviction: step straight out to parent ROOM if safe and open
    if start_node and get_node_space_role(start_node) == "alcove":
        alc_parent_id = str(start_node.get("parent_id") or "").strip()
        alc_parent = realm_node_map.get(alc_parent_id)
        if alc_parent and str(alc_parent.get("node_type") or "").upper() == "ROOM" and _is_safe_open_public(alc_parent_id):
            return (alc_parent_id, format_node_hierarchy(session_id, alc_parent_id))

    # 1c. Inside residential unit/wing: step cleanly past the container to the building corridor / FACILITY entrance
    owning_unit = get_owning_unit_in_memory(start_nid, realm_node_map) if start_nid else None
    unit_interior_ids: Set[str] = set()
    if owning_unit:
        unit_id_ev = str(owning_unit.get("node_id") or "")
        unit_interior_ids.add(unit_id_ev)
        unit_interior_ids.update(
            str(d.get("node_id") or "")
            for d in get_descendants_in_memory(unit_id_ev, realm_node_map)
            if d.get("node_id")
        )
        if previous_node_id and previous_node_id not in unit_interior_ids and _is_safe_open_public(previous_node_id):
            return (previous_node_id, format_node_hierarchy(session_id, previous_node_id))
        unit_fac = get_owning_facility_in_memory(unit_id_ev, realm_node_map)
        if unit_fac:
            unit_fac_id = str(unit_fac.get("node_id") or "")
            fac_siblings = [
                n for n in all_nodes
                if n.get("parent_id") == unit_fac_id
                and str(n.get("node_id") or "") != unit_id_ev
                and str(n.get("node_id") or "") not in unit_interior_ids
                and get_node_space_role(n) not in CONTAINER_SPACE_ROLES
            ]
            for sib in fac_siblings:
                sib_id = str(sib.get("node_id") or "")
                if _is_hallway_or_lobby(sib_id) and _is_safe_open_public(sib_id):
                    return (sib_id, format_node_hierarchy(session_id, sib_id))
            for sib in fac_siblings:
                sib_id = str(sib.get("node_id") or "")
                st_raw = sib.get("state_json")
                try:
                    st_d = json.loads(st_raw) if isinstance(st_raw, str) and st_raw else (st_raw if isinstance(st_raw, dict) else {})
                except Exception:
                    st_d = {}
                if (sib.get("is_entrance") == 1 or st_d.get("is_entrance") == 1) and _is_safe_open_public(sib_id):
                    return (sib_id, format_node_hierarchy(session_id, sib_id))
            for sib in fac_siblings:
                sib_id = str(sib.get("node_id") or "")
                if _is_safe_open_public(sib_id):
                    return (sib_id, format_node_hierarchy(session_id, sib_id))
            if _is_safe_open_public(unit_fac_id):
                return (unit_fac_id, format_node_hierarchy(session_id, unit_fac_id))

    # 2. Check previous_node_id if it is currently safe and open
    if previous_node_id and previous_node_id not in unit_interior_ids and _is_safe_open_public(previous_node_id):
        return (previous_node_id, format_node_hierarchy(session_id, previous_node_id))

    # 3. Check sibling open hallway/foyer/entrance/courtyard rooms under the same parent facility
    if start_node and start_node.get("parent_id"):
        pid = start_node["parent_id"]
        siblings = [n["node_id"] for n in all_nodes if n.get("parent_id") == pid and n.get("node_id") != start_nid]
        for sib_id in siblings:
            if _is_hallway_or_lobby(sib_id) and _is_safe_open_public(sib_id):
                return (sib_id, format_node_hierarchy(session_id, sib_id))
        for sib_id in siblings:
            if _is_safe_open_public(sib_id):
                return (sib_id, format_node_hierarchy(session_id, sib_id))
        if _is_safe_open_public(pid):
            return (pid, format_node_hierarchy(session_id, pid))

    # 4. Walk outward via BFS over world_edges and parent/child relationships
    if start_nid:
        adj: Dict[str, List[str]] = {}
        try:
            with db.get_conn() as conn:
                edges = conn.execute(
                    "SELECT from_node_id, to_node_id, is_bidirectional FROM world_edges WHERE session_id=?",
                    (session_id,),
                ).fetchall()
            for r in edges:
                u, v = r["from_node_id"], r["to_node_id"]
                adj.setdefault(u, []).append(v)
                if r["is_bidirectional"] != 0:
                    adj.setdefault(v, []).append(u)
        except Exception:
            pass
        for n in all_nodes:
            nid = n.get("node_id")
            pid = n.get("parent_id")
            p_obj = realm_node_map.get(pid) if pid else None
            if nid and pid and str((p_obj or {}).get("node_type") or "").upper() != "REALM" and str(n.get("node_type") or "").upper() != "REALM":
                adj.setdefault(nid, []).append(pid)
                adj.setdefault(pid, []).append(nid)

        visited = {start_nid}
        frontier = [start_nid]
        for _ in range(6):
            if not frontier:
                break
            next_frontier: List[str] = []
            for curr in frontier:
                for nb in adj.get(curr, []):
                    if nb not in visited:
                        visited.add(nb)
                        next_frontier.append(nb)
            for cand in next_frontier:
                if _is_hallway_or_lobby(cand) and _is_safe_open_public(cand):
                    return (cand, format_node_hierarchy(session_id, cand))
            for cand in next_frontier:
                if _is_safe_open_public(cand):
                    return (cand, format_node_hierarchy(session_id, cand))
            frontier = next_frontier

    # 5. Deterministic canonical public fallbacks
    for fallback_nid in (
        "loc_entrance_foyer",
        "loc_courtyard",
        "loc_school_gate",
        "loc_hq_main_lobby",
        "loc_city_square",
        "loc_local_park",
        "loc_convenience_store",
    ):
        if _is_safe_open_public(fallback_nid):
            return (fallback_nid, format_node_hierarchy(session_id, fallback_nid))

    for n in all_nodes:
        nid = n.get("node_id") or ""
        if _is_safe_open_public(nid):
            return (nid, format_node_hierarchy(session_id, nid))

    if start_nid:
        return (start_nid, format_node_hierarchy(session_id, start_nid))
    return ("", current_location)


class _LocalMatchGraphView:
    """Lightweight single-call cache built lazily when match_freeform_spatial_destination runs without SpatialGraphView."""

    def __init__(self, session_id: int, nodes: list[dict[str, Any]], node_map: dict[str, dict[str, Any]]) -> None:
        from .realms import get_node_realm_id_in_memory

        self.session_id = session_id
        self.nodes = nodes
        self.nodes_by_id = node_map
        self.edges = db.get_session_world_edges(session_id) or []
        self.discovered_nodes = _collect_discovered_nodes_from_list(nodes)
        self.realm_id_by_node = {
            nid: get_node_realm_id_in_memory(nid, node_map)
            for nid in node_map
        }
        self._adj_cache: dict[tuple[bool, bool, frozenset[str]], dict[str, list[tuple[str, int]]]] = {}

    def get_path_adjacency(
        self,
        *,
        include_hidden: bool = False,
        allow_cross_realm: bool = False,
        extra_discovered: Optional[Set[str]] = None,
    ) -> dict[str, list[tuple[str, int]]]:
        extra = frozenset(extra_discovered or ())
        key = (bool(include_hidden), bool(allow_cross_realm), extra)
        if key not in self._adj_cache:
            disc = self.discovered_nodes | set(extra)
            self._adj_cache[key] = _build_path_adjacency(
                self.nodes,
                self.nodes_by_id,
                self.edges,
                disc,
                include_hidden=include_hidden,
                allow_cross_realm=allow_cross_realm,
                realm_id_by_node=self.realm_id_by_node,
            )
        return self._adj_cache[key]


def match_freeform_spatial_destination(
    session_id: int,
    current_node_id: str,
    action_text: str,
    intent: Optional[str] = None,
    *,
    graph_view: Any = None,
) -> Optional[str]:
    """
    Fuzzy matches freeform player movement text against reachable nodes in SQLite world_nodes (A10).
    Strictly requires movement intent (either structured intent or movement phrasing) and whole-word
    boundaries so local actions like 'Look at the library book' never teleport the party.
    Ignores tactical micro-features (bleachers, desk, altar) per rule A8.
    Returns candidate target_node_id if matched, else None.
    """
    if not session_id or not action_text:
        return None

    clean = str(action_text).strip().lower()

    # Rule A8: Tactical micro-features are NOT node transitions
    micro_patterns = [
        r"\b(?:behind|under|beneath|beside|against|by)\s+(?:the\s+|a\s+)?"
        r"(?:bleachers|desk|curtain|bookshelf|stacks|locker|pillar|tree|bush|table|couch|altar|statue|window|railing)\b",
        r"\b(?:crouch|hide|duck|lean|slip\s+behind|crawl\s+under)\b",
    ]
    for pat in micro_patterns:
        if re.search(pat, clean):
            return None

    norm_intent = str(intent or "").strip().lower()
    if norm_intent and norm_intent not in (
        "movement", "travel", "fast_travel", "move", "general_action",
        "social_invite", "accompanied_travel", "dialogue_init",
    ):
        return None
    from mechanics.world.locations.movement import is_movement_action
    if not is_movement_action(action_text):
        return None

    nodes = list(graph_view.nodes) if graph_view is not None else db.get_session_world_nodes(session_id)
    if not nodes:
        return None

    node_map = dict(graph_view.nodes_by_id) if graph_view is not None else {n["node_id"]: n for n in nodes}
    local_gv: Any = graph_view

    def _get_root_zone_id(nid: str) -> str:
        curr = nid
        seen: Set[str] = set()
        while curr and curr in node_map and curr not in seen:
            seen.add(curr)
            pid = node_map[curr].get("parent_id")
            if not pid:
                return curr
            curr = pid
        return curr

    curr_root_zone = _get_root_zone_id(current_node_id) if current_node_id else ""

    best_match: Optional[str] = None
    longest_match_len = 0
    best_path_len = 999

    _generic_loc_words = {
        "the", "and", "for", "main", "area", "room", "hall", "hallway", "hallways",
        "building", "first", "second", "third", "floor", "north", "south", "east",
        "west", "central", "upper", "lower", "outer", "inner", "wing", "district",
        "street", "avenue", "school", "academy", "campus", "grounds",
        "corridor", "spot", "path", "bench", "benches", "desk", "desks",
        "running", "outdoor", "indoor", "quiet",
        "student", "service", "security",
        "store", "center", "centre", "place", "site", "front", "back",
        "side", "zone", "academic", "athletic", "commercial", "residential",
        "founder", "founders", "founder's", "varsity", "crown",
        "study", "case", "old", "new", "high", "private", "public",
    }
    token_to_nids: Dict[str, List[str]] = {}
    local_token_to_nids: Dict[str, List[str]] = {}
    for _n in nodes:
        _nid = _n["node_id"]
        _nm = str(_n.get("name") or "").strip().lower()
        _same_zone = bool(curr_root_zone and _get_root_zone_id(_nid) == curr_root_zone)
        for _w in set(re.findall(r"[a-z0-9']+", _nm)):
            if len(_w) >= 5 and _w not in _generic_loc_words:
                token_to_nids.setdefault(_w, []).append(_nid)
                if _same_zone:
                    local_token_to_nids.setdefault(_w, []).append(_nid)

    _stop_words = {"the", "and", "for", "of", "in", "at", "to", "a", "an", "main", "area", "room", "hall", "building", "first", "second", "third", "floor"}

    for n in nodes:
        nid = n["node_id"]
        if nid == current_node_id or str(n.get("node_type") or "").upper() == "REALM":
            continue
        n_name = str(n.get("name") or "").strip().lower()
        if not n_name or len(n_name) < 3:
            continue

        same_root_zone = bool(curr_root_zone and _get_root_zone_id(nid) == curr_root_zone)

        # Enforce whole-word boundaries so substrings inside other words never false-trigger
        matched_len = 0
        is_exact_full_name = False
        if re.search(r"(?<!\w)" + re.escape(n_name) + r"(?!\w)", clean):
            matched_len = len(n_name)
            is_exact_full_name = True
        else:
            name_words = [w for w in re.findall(r"[a-z0-9']+", n_name) if w not in _stop_words]
            if len(name_words) == 1 and len(name_words[0]) >= 5:
                stem = name_words[0]
                if re.search(r"(?<!\w)" + re.escape(stem) + r"(?!\w)", clean):
                    matched_len = len(stem)
            if matched_len == 0:
                # Multi-word phrase match from node name (e.g. 'running track', 'basketball court', 'library stacks')
                tokens_in_clean = [
                    w for w in set(name_words)
                    if len(w) >= 4 and re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", clean)
                ]
                if len(tokens_in_clean) >= 2 and any(w not in _generic_loc_words or w in ("track", "court", "stacks", "gate", "foyer") for w in tokens_in_clean):
                    matched_len = sum(len(w) for w in tokens_in_clean)
            if matched_len == 0:
                # Single distinctive facility noun match (e.g. 'cafeteria', 'library', 'gymnasium', 'rooftop', 'homeroom')
                for w in name_words:
                    if len(w) >= 5 and w not in _generic_loc_words:
                        is_unique_locally = same_root_zone and 1 <= len(local_token_to_nids.get(w, [])) <= 2
                        is_unique_globally = len(token_to_nids.get(w, [])) == 1
                        if (is_unique_locally or is_unique_globally) and re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", clean):
                            matched_len = max(matched_len, len(w))

        if matched_len > 0 and (matched_len > longest_match_len or (matched_len == longest_match_len and best_match is not None)):
            if local_gv is None:
                local_gv = _LocalMatchGraphView(session_id, nodes, node_map)
            path = find_spatial_path(session_id, current_node_id, nid, graph_view=local_gv)
            if not path:
                continue
            # Partial/token matches must stay within a reasonable multi-hop path
            if not is_exact_full_name:
                if not same_root_zone and len(path) > 10:
                    continue
                if len(path) > 12:
                    continue
            elif len(path) > 18:
                continue
            if matched_len > longest_match_len or len(path) < best_path_len:
                best_match = nid
                longest_match_len = matched_len
                best_path_len = len(path)

    return best_match


def get_adjacent_reachable_exits(session_id: int, current_node_id: str, limit: int = 6) -> List[str]:
    """Returns human-readable names of valid adjacent/reachable world_nodes from current_node_id."""
    if not session_id or not current_node_id:
        return []
    nodes = db.get_session_world_nodes(session_id)
    node_map = {n["node_id"]: n for n in nodes}
    edges = db.get_session_world_edges(session_id)
    cand_ids: List[str] = []
    seen: Set[str] = {current_node_id}

    for e in edges:
        u = e.get("from_node_id")
        v = e.get("to_node_id")
        if u == current_node_id and v and v not in seen:
            seen.add(v)
            cand_ids.append(v)
        elif v == current_node_id and e.get("is_bidirectional", 1) and u and u not in seen:
            seen.add(u)
            cand_ids.append(u)

    curr_node = node_map.get(current_node_id)
    if curr_node:
        pid = curr_node.get("parent_id")
        if pid and pid not in seen:
            seen.add(pid)
            cand_ids.append(pid)
        for n in nodes:
            nid = n["node_id"]
            if nid not in seen and (n.get("parent_id") == current_node_id or (pid and n.get("parent_id") == pid)):
                seen.add(nid)
                cand_ids.append(nid)

    names: List[str] = []
    for nid in cand_ids:
        n_obj = node_map.get(nid)
        if not n_obj or is_node_hidden(n_obj):
            continue
        nm = str(n_obj.get("name") or "").strip()
        if nm and nm not in names:
            names.append(nm)
        if len(names) >= limit:
            break
    return names


def resolve_unmatched_movement_destination(
    session_id: int,
    current_node_id: str,
    target_location_str: str = "",
    action_text: str = "",
    scen_key: str = "fantasy",
    *,
    turn_number: int = 0,
) -> dict[str, Any]:
    """
    Resolves freeform movement to a destination not yet matched in world_nodes (D10):
    - Campus / Slice-of-Life: blocks unseeded destinations (0m elapsed, stays at current_node_id,
      returns [STAGE DIRECTION — INVALID EXIT] with valid exits).
    - Open-World scenarios: deterministically spawns & stitches a 3-minute bidirectional child
      ROOM/FACILITY node in world_nodes + world_edges so Dijkstra routes into it cleanly.
    """
    raw_dest = str(target_location_str or "").strip()
    if not raw_dest and action_text:
        m = re.search(
            r"\b(?:travel|head|walk|go|move|journey|enter|visit|venture)\s+(?:over\s+|straight\s+|back\s+|out\s+)?(?:to|into|toward|towards)\s+(?:the\s+|a\s+|an\s+)?([a-zA-Z0-9' \-]{3,45})",
            str(action_text).strip(),
            re.IGNORECASE,
        )
        if m:
            raw_dest = re.split(r"\b(?:to\s+(?:ask|talk|speak|find|search|look|buy|check|meet|rest)|and\s+|where\s+|for\s+)\b", m.group(1), maxsplit=1, flags=re.IGNORECASE)[0].strip(" .,!?;:")

    if not raw_dest or raw_dest.lower() in ("here", "outside", "inside", "around", "away", "back"):
        return {"spawned_node_id": None, "blocked": False, "directive": ""}

    if "➔" in raw_dest or "->" in raw_dest:
        sep = "➔" if "➔" in raw_dest else "->"
        parts = [p.strip() for p in raw_dest.split(sep) if p.strip()]
        leaf_name = parts[-1] if parts else raw_dest
    else:
        leaf_name = raw_dest.strip()

    if len(leaf_name) < 3:
        return {"spawned_node_id": None, "blocked": False, "directive": ""}

    # Before blocking or spawning, check if raw_dest or leaf_name resolves to an existing node in world_nodes
    if session_id:
        resolved_existing = db.resolve_node_id_from_location(session_id, raw_dest) or db.resolve_node_id_from_location(session_id, leaf_name)
        if resolved_existing:
            return {"spawned_node_id": resolved_existing, "blocked": False, "directive": ""}

    from content import scenario_data
    from mechanics.world.venues.mobility import is_campus_scenario
    is_closed_campus = bool(is_campus_scenario(scen_key) or scenario_data.is_non_combat_scenario(scen_key))

    if is_closed_campus:
        valid_exits = get_adjacent_reachable_exits(session_id, current_node_id)
        exits_str = ", ".join(valid_exits) if valid_exits else "seeded campus facilities"
        curr_node = db.get_world_node(session_id, current_node_id) if (session_id and current_node_id) else None
        curr_nm = (curr_node.get("name") if curr_node else "current area") or "current area"
        return {
            "spawned_node_id": None,
            "blocked": True,
            "directive": (
                f"[STAGE DIRECTION — INVALID EXIT]: '{leaf_name}' is not a valid reachable destination from {curr_nm}. "
                f"Do NOT change location (0 minutes elapsed). Valid reachable exits: {exits_str}."
            ),
        }

    if not session_id or not current_node_id:
        return {"spawned_node_id": None, "blocked": False, "directive": ""}

    curr_node = db.get_world_node(session_id, current_node_id)
    if not curr_node:
        return {"spawned_node_id": None, "blocked": False, "directive": ""}

    display_name = leaf_name if leaf_name[0].isupper() else leaf_name.title()
    slug = re.sub(r"[^a-z0-9]+", "_", display_name.lower()).strip("_")[:36]
    if not slug:
        return {"spawned_node_id": None, "blocked": False, "directive": ""}
    new_node_id = f"dyn_{slug}"

    existing = db.get_world_node(session_id, new_node_id)
    if existing:
        return {"spawned_node_id": new_node_id, "blocked": False, "directive": ""}

    curr_type = str(curr_node.get("node_type") or "FACILITY").upper()
    if curr_type == "ZONE":
        parent_id = current_node_id
        new_type = "FACILITY"
    elif curr_type == "FACILITY":
        parent_id = current_node_id
        new_type = "ROOM"
    else:
        parent_id = curr_node.get("parent_id") or current_node_id
        new_type = "ROOM"

    db.save_world_node(
        session_id=session_id,
        node_id=new_node_id,
        parent_id=parent_id,
        name=display_name,
        node_type=new_type,
        category=str(curr_node.get("category") or "exploration"),
        privacy_level="public",
        is_enclosed=1,
        access_tier="open",
        is_dynamic=1,
        created_turn=int(turn_number or 0),
    )
    db.save_world_edge(
        session_id=session_id,
        from_node_id=current_node_id,
        to_node_id=new_node_id,
        travel_minutes=3,
        edge_type="pathway",
        is_bidirectional=1,
    )
    return {
        "spawned_node_id": new_node_id,
        "blocked": False,
        "directive": f"[STAGE DIRECTION — EXPLORATION DISCOVERY]: Discovered and entered '{display_name}' (3m travel).",
    }
