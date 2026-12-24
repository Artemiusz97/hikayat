"""mechanics/combat/report.py

Unified combat report schema (Spec §3.4), terminal outcome constants,
auto-non-lethal mundane guard, companion stabilization helper, and
scenario-aware defeat extraction matrix resolver.
"""
from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import db
from content import scenario_data

from .bridge import CombatContext, CombatScenarioAdapter
from .status_effects import clear_combat_statuses

TERMINAL_OUTCOMES: tuple[str, ...] = (
    "ongoing",
    "victory",
    "defeat_extracted",
    "retreat",
    "parley_resolved",
    "spar_end",
    "sim_end",
)

_GROUNDED_NON_LETHAL_SCENARIOS: frozenset[str] = frozenset({
    "high_school_drama",
    "highschool",
    "slice_of_life",
})

_SPIRIT_FRONTIER_NODE_PREFIXES: tuple[str, ...] = (
    "zone_spirit_",
    "sub_wilds_",
    "loc_wilds_",
    "sub_peaks_",
    "loc_peaks_",
    "sub_mire_",
    "loc_mire_",
    "sub_boneyard_",
    "loc_boneyard_",
)

_MEDICAL_NODE_CATEGORIES: frozenset[str] = frozenset({
    "medical",
    "hospital",
    "clinic",
    "infirmary",
    "sanctuary",
    "triage",
})

_MEDICAL_NODE_KEYWORDS: tuple[str, ...] = (
    "hospital",
    "clinic",
    "infirmary",
    "triage",
    "sanctuary",
    "medical",
    "healing",
    "apothecary",
    "dispensary",
)


def is_auto_non_lethal_scenario(scenario_key: str) -> bool:
    """Return True for grounded mundane scenarios that auto-enforce Non-Lethal KO."""
    norm = str(scenario_key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not norm:
        return False
    if scenario_data.is_anomalous_incursions_scenario(norm):
        return False
    if norm in _GROUNDED_NON_LETHAL_SCENARIOS:
        return True
    if "slice_of_life" in norm:
        return True
    if norm in ("high_school", "high_school_romance", "highschool_drama"):
        return True
    return bool(scenario_data.is_non_combat_scenario(norm))


def _coerce_non_neg_int(value: Any, default: int = 0) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return max(0, int(default))


def _coerce_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return int(default)


def _extract_lead_char(party: Sequence[Any]) -> Optional[Dict[str, Any]]:
    for entry in party or ():
        char_obj = entry[0] if isinstance(entry, (tuple, list)) and entry else entry
        if isinstance(char_obj, dict):
            return char_obj
    return None


def _get_lead_gold(session: Mapping[str, Any], party: Sequence[Any]) -> int:
    lead = _extract_lead_char(party)
    if isinstance(lead, Mapping) and lead.get("gold") is not None:
        return _coerce_non_neg_int(lead.get("gold"), 0)
    return _coerce_non_neg_int(session.get("gold"), 0)


def _format_node_chain_from_map(node_id: str, node_map: Mapping[str, Mapping[str, Any]]) -> str:
    if not node_id or node_id not in node_map:
        return ""
    names: List[str] = []
    curr_id: Optional[str] = node_id
    visited: set[str] = set()
    while curr_id and curr_id in node_map and curr_id not in visited:
        visited.add(curr_id)
        node = node_map[curr_id]
        n_type = str(node.get("node_type") or "").upper()
        if n_type != "REALM":
            n_name = str(node.get("name") or "").strip()
            if n_name:
                names.append(n_name)
        raw_parent = node.get("parent_id")
        curr_id = str(raw_parent).strip() if raw_parent else None
    names.reverse()
    return " ➔ ".join(names)


def _load_world_graph_for_extraction(
    session: Mapping[str, Any],
) -> tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    session_id = _coerce_non_neg_int(session.get("id") or session.get("session_id"), 0)
    raw_nodes = session.get("_world_nodes")
    nodes: List[Dict[str, Any]] = []
    if isinstance(raw_nodes, list) and raw_nodes:
        nodes = [dict(n) for n in raw_nodes if isinstance(n, Mapping)]
    elif session_id > 0:
        nodes = [dict(n) for n in (db.get_session_world_nodes(session_id) or ()) if isinstance(n, Mapping)]

    node_map: Dict[str, Dict[str, Any]] = {
        str(n["node_id"]): n for n in nodes if n.get("node_id")
    }

    raw_edges = session.get("_world_edges")
    edges: List[Dict[str, Any]] = []
    if isinstance(raw_edges, list) and raw_edges:
        edges = [dict(e) for e in raw_edges if isinstance(e, Mapping)]
    elif session_id > 0 and nodes:
        edges = [dict(e) for e in (db.get_session_world_edges(session_id) or ()) if isinstance(e, Mapping)]

    return nodes, node_map, edges


def _is_medical_or_sanctuary_node(node: Mapping[str, Any], parse_state_fn: Any) -> bool:
    if str(node.get("node_type") or "").upper() in ("REALM", "ZONE"):
        return False
    cat = str(node.get("category") or "").strip().lower()
    if cat in _MEDICAL_NODE_CATEGORIES:
        return True
    st = parse_state_fn(node) if callable(parse_state_fn) else {}
    if isinstance(st, Mapping) and st.get("safe_sanctuary_exempt"):
        return True
    name_low = str(node.get("name") or "").strip().lower()
    nid_low = str(node.get("node_id") or "").strip().lower()
    return any(tok in name_low or tok in nid_low for tok in _MEDICAL_NODE_KEYWORDS)


def _find_nearest_medical_node(
    start_node_id: str,
    nodes: Sequence[Mapping[str, Any]],
    node_map: Mapping[str, Mapping[str, Any]],
    edges: Sequence[Mapping[str, Any]],
    *,
    realm_id: str,
    get_node_realm_fn: Any,
    is_hidden_fn: Any,
    parse_state_fn: Any,
) -> str:
    candidates: List[str] = []
    for node in nodes:
        nid = str(node.get("node_id") or "").strip()
        if not nid:
            continue
        if callable(is_hidden_fn) and is_hidden_fn(nid, node_map):
            continue
        if realm_id and callable(get_node_realm_fn):
            n_rid = get_node_realm_fn(nid, node_map)
            if n_rid and n_rid != realm_id:
                continue
        if _is_medical_or_sanctuary_node(node, parse_state_fn):
            candidates.append(nid)

    if not candidates:
        return ""

    cand_set = set(candidates)
    if start_node_id in cand_set:
        return start_node_id

    if start_node_id and edges:
        adj: Dict[str, List[str]] = {}
        for edge in edges:
            u = str(edge.get("from_node_id") or "").strip()
            v = str(edge.get("to_node_id") or "").strip()
            if not u or not v:
                continue
            adj.setdefault(u, []).append(v)
            if edge.get("is_bidirectional", 1) != 0:
                adj.setdefault(v, []).append(u)

        queue: deque[str] = deque([start_node_id])
        visited: set[str] = {start_node_id}
        while queue:
            cur = queue.popleft()
            for nxt in adj.get(cur, ()):
                if nxt in visited:
                    continue
                if nxt in cand_set:
                    return nxt
                visited.add(nxt)
                queue.append(nxt)

    # Fallback: prefer ROOM nodes over FACILITY containers when graph edges are absent
    room_cands = [
        nid for nid in candidates
        if str(node_map.get(nid, {}).get("node_type") or "").upper() == "ROOM"
    ]
    return room_cands[0] if room_cands else candidates[0]


def _pick_primary_realm_fallback_node(
    node_map_post: Mapping[str, Dict[str, Any]],
    *,
    get_primary_realm_fn: Any,
    get_node_realm_fn: Any,
    is_hidden_fn: Any,
    parse_state_fn: Any,
) -> str:
    prim_r = get_primary_realm_fn(node_map_post) if callable(get_primary_realm_fn) else None
    prim_rid = str((prim_r or {}).get("node_id") or "")
    desig_fac = next(
        (
            (nid, nd)
            for nid, nd in node_map_post.items()
            if (not prim_rid or get_node_realm_fn(nid, node_map_post) == prim_rid)
            and parse_state_fn(nd).get("safe_sanctuary_exempt")
            and not is_hidden_fn(nid, node_map_post)
        ),
        None,
    )
    if desig_fac:
        desig_id, desig_node = desig_fac
        if str(desig_node.get("node_type") or "").upper() == "FACILITY":
            desig_room = next(
                (
                    nid for nid, nd in node_map_post.items()
                    if str(nd.get("parent_id") or "") == desig_id
                    and str(nd.get("node_type") or "").upper() == "ROOM"
                    and not is_hidden_fn(nid, node_map_post)
                ),
                "",
            )
            return desig_room or desig_id
        return desig_id

    safe_cats = {"sanctuary", "residential", "medical", "hub", "inn", "tavern"}
    prim_rooms = [
        (nid, nd)
        for nid, nd in node_map_post.items()
        if str(nd.get("node_type") or "").upper() == "ROOM"
        and (not prim_rid or get_node_realm_fn(nid, node_map_post) == prim_rid)
        and not is_hidden_fn(nid, node_map_post)
    ]
    return next(
        (
            nid for nid, nd in prim_rooms
            if int(nd.get("is_transit_hub") or 0) == 1
            or str(nd.get("category") or "").lower() in safe_cats
            or int((node_map_post.get(str(nd.get("parent_id") or "")) or {}).get("is_transit_hub") or 0) == 1
            or str((node_map_post.get(str(nd.get("parent_id") or "")) or {}).get("category") or "").lower() in safe_cats
        ),
        prim_rooms[0][0] if prim_rooms else "",
    )


def _is_student_operative_extraction(session: Mapping[str, Any], scen_key: str) -> bool:
    if str(session.get("origin_mode") or "").strip().lower() == "student_operative":
        return True
    try:
        from mechanics.characters.rosters.origin_mode import is_student_operative
        return bool(is_student_operative(dict(session)))
    except Exception:
        return False


def _is_on_campus_for_extraction(
    session: Mapping[str, Any],
    session_id: int,
    scen_key: str,
    from_node_id: str,
    from_location: str,
    node_map: Mapping[str, Dict[str, Any]],
) -> bool:
    if session.get("on_campus") is not None:
        return bool(session.get("on_campus"))
    cur_node = node_map.get(from_node_id) if from_node_id else None
    p_node = (
        node_map.get(str(cur_node.get("parent_id") or ""))
        if isinstance(cur_node, Mapping) and cur_node.get("parent_id")
        else None
    )
    if session_id > 0 and cur_node is None and from_node_id:
        cur_node = db.get_world_node(session_id, from_node_id)
        if isinstance(cur_node, Mapping) and cur_node.get("parent_id"):
            p_node = db.get_world_node(session_id, str(cur_node["parent_id"]))
    try:
        from mechanics.world.presence.world_schedule import is_campus_node_or_location
        return bool(
            is_campus_node_or_location(
                cur_node,
                p_node,
                location_str=from_location,
                session_id=session_id,
                scen_key=scen_key,
            )
        )
    except Exception:
        corpus = f"{from_node_id} {from_location}".lower()
        return any(tok in corpus for tok in ("school", "campus", "academy", "infirmary", "classroom"))


def stabilize_downed_companions(
    party_npcs: Sequence[Any],
    *,
    clear_statuses: bool = True,
) -> List[Dict[str, Any]]:
    """Stabilize KO'd companions (hp <= 0) to max(1, round(25% max_hp)) and clear combat statuses.

    Surviving companions keep their exact remaining HP untouched.
    """
    updated: List[Dict[str, Any]] = []
    for raw_npc in party_npcs or ():
        if not isinstance(raw_npc, dict):
            continue
        npc = dict(raw_npc)
        if clear_statuses:
            clear_combat_statuses(npc)
        max_hp = max(1, _coerce_non_neg_int(npc.get("max_hp") or npc.get("hp") or 20, 20))
        cur_hp = _coerce_int(npc.get("hp"), max_hp)
        if cur_hp <= 0:
            npc["hp"] = max(1, int(round(max_hp * 0.25)))
            npc["_stabilized_after_combat"] = True
        updated.append(npc)
    return updated


def _normalize_enemy_entry(entry: Mapping[str, Any]) -> Dict[str, Any]:
    raw_status = str(entry.get("status") or "active").strip().lower()
    if raw_status not in ("defeated", "fled", "yielded", "active"):
        raw_status = "active"
    return {
        "name": str(entry.get("name") or "Enemy"),
        "status": raw_status,
        "tier": str(entry.get("tier") or "standard"),
        "damage_taken": _coerce_non_neg_int(entry.get("damage_taken"), 0),
    }


def _normalize_party_entry(entry: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "name": str(entry.get("name") or "Hero"),
        "start_hp": _coerce_non_neg_int(entry.get("start_hp"), 0),
        "end_hp": _coerce_non_neg_int(entry.get("end_hp"), 0),
        "max_hp": max(1, _coerce_non_neg_int(entry.get("max_hp"), 1)),
        "damage_dealt": _coerce_non_neg_int(entry.get("damage_dealt"), 0),
        "damage_taken": _coerce_non_neg_int(entry.get("damage_taken"), 0),
        "healing_done": _coerce_non_neg_int(entry.get("healing_done"), 0),
        "downed": bool(entry.get("downed")),
    }


def _normalize_rewards(rewards: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    src = rewards if isinstance(rewards, Mapping) else {}
    items_out: List[Dict[str, Any]] = []
    for raw_it in src.get("items") or ():
        if isinstance(raw_it, Mapping):
            items_out.append({
                "name": str(raw_it.get("name") or ""),
                "qty": max(1, _coerce_non_neg_int(raw_it.get("qty"), 1)),
            })
        elif isinstance(raw_it, str) and raw_it.strip():
            items_out.append({"name": raw_it.strip(), "qty": 1})

    clues_out: List[Dict[str, Any]] = []
    for raw_cl in src.get("clues_recovered") or ():
        if isinstance(raw_cl, Mapping):
            clues_out.append({"title": str(raw_cl.get("title") or "")})
        elif isinstance(raw_cl, str) and raw_cl.strip():
            clues_out.append({"title": raw_cl.strip()})

    bounties_out: List[Dict[str, Any]] = []
    for raw_b in src.get("bounties_progressed") or ():
        if isinstance(raw_b, Mapping):
            bounties_out.append({
                "quest_id": str(raw_b.get("quest_id") or ""),
                "title": str(raw_b.get("title") or ""),
            })

    return {
        "xp": _coerce_non_neg_int(src.get("xp"), 0),
        "gold": _coerce_non_neg_int(src.get("gold"), 0),
        "items": items_out,
        "clues_recovered": clues_out,
        "bounties_progressed": bounties_out,
    }


def _normalize_round_log_entry(entry: Mapping[str, Any], default_order: int) -> Dict[str, Any]:
    return {
        "round": max(1, _coerce_non_neg_int(entry.get("round"), 1)),
        "order": max(1, _coerce_non_neg_int(entry.get("order"), default_order)),
        "actor": str(entry.get("actor") or ""),
        "action": str(entry.get("action") or ""),
        "target": str(entry.get("target") or ""),
        "result": str(entry.get("result") or ""),
        "text": str(entry.get("text") or ""),
    }


def build_combat_report(
    *,
    session_id: int,
    turn: int,
    outcome: str,
    rounds_elapsed: int,
    enemies: list[dict],
    party_summary: list[dict],
    rewards: dict,
    extraction: dict | None,
    retreat: dict | None,
    world_impacts: list[dict],
    modifiers_applied: list[dict],
    round_log: list[dict],
) -> dict[str, Any]:
    """Build a JSON-serializable combat_report conforming verbatim to Spec §3.4."""
    clean_outcome = str(outcome or "ongoing").strip()
    if clean_outcome not in TERMINAL_OUTCOMES:
        raise ValueError(f"Invalid combat terminal outcome: {outcome!r}")

    sid = _coerce_non_neg_int(session_id, 0)
    turn_num = _coerce_non_neg_int(turn, 0)

    ext_block: Optional[Dict[str, Any]] = None
    if clean_outcome == "defeat_extracted" and isinstance(extraction, Mapping):
        ext_block = {
            "from_location": str(extraction.get("from_location") or ""),
            "to_location": str(extraction.get("to_location") or ""),
            "rescuer": str(extraction.get("rescuer") or ""),
            "time_skip_minutes": _coerce_non_neg_int(extraction.get("time_skip_minutes"), 0),
            "fee_gold": _coerce_non_neg_int(extraction.get("fee_gold"), 0),
            "recovery_pct": _coerce_non_neg_int(extraction.get("recovery_pct"), 50),
            "medical_excuse_filed": bool(extraction.get("medical_excuse_filed")),
            "threat_clock_delta": _coerce_int(extraction.get("threat_clock_delta"), 0),
            "site_collapsed": bool(extraction.get("site_collapsed")),
        }

    ret_block: Optional[Dict[str, Any]] = None
    if clean_outcome == "retreat" and isinstance(retreat, Mapping):
        ret_block = {
            "from_location": str(retreat.get("from_location") or ""),
            "to_location": str(retreat.get("to_location") or ""),
            "lockdown_blocked": bool(retreat.get("lockdown_blocked")),
        }

    return {
        "report_id": f"cbt_s{sid}_t{turn_num}",
        "outcome": clean_outcome,
        "turn": turn_num,
        "rounds_elapsed": max(1, _coerce_non_neg_int(rounds_elapsed, 1)),
        "summary_key": f"combat.report.{clean_outcome}_title",
        "enemies": [_normalize_enemy_entry(e) for e in (enemies or ()) if isinstance(e, Mapping)],
        "party_summary": [_normalize_party_entry(p) for p in (party_summary or ()) if isinstance(p, Mapping)],
        "rewards": _normalize_rewards(rewards),
        "extraction": ext_block,
        "retreat": ret_block,
        "world_impacts": [dict(w) for w in (world_impacts or ()) if isinstance(w, Mapping)],
        "modifiers_applied": [dict(m) for m in (modifiers_applied or ()) if isinstance(m, Mapping)],
        "round_log": [
            _normalize_round_log_entry(r, idx + 1)
            for idx, r in enumerate(round_log or ())
            if isinstance(r, Mapping)
        ],
    }


def resolve_scenario_extraction(
    session: dict,
    party: list,
    *,
    adapter: CombatScenarioAdapter,
    rescuing_companion_name: str = "",
    combat_ctx: CombatContext | None = None,
    persist_db: bool = False,
) -> dict[str, Any]:
    """Resolve scenario-aware emergency extraction metadata for `defeat_extracted`.

    Handles:
    - Spirit Frontier (`sub_wilds_ward_camp`, `50%`, `+30m * time_scale`, `0G`)
    - Ephemeral / non-primary realms without safe hubs (origin node, `0m`, `0G`, `site_collapsed=True`)
    - Anomalous Incursions (delegates to `adapter.on_defeat_extraction()`)
    - `student_operative` / campus (on-campus `loc_school_infirmary` `0G`; off-campus `5%` cap `50G`)
    - Standard non-anomalous genres (nearest hospital/clinic/sanctuary node `50%`, `+120m`, `10%` cap `100G`;
      falls back in-place with `0G` if no medical/sanctuary node exists)
    - Solo downed player with living companion overrides `rescuer = rescuing_companion_name`
    """
    sess = session if isinstance(session, dict) else {}
    session_id = _coerce_non_neg_int(sess.get("id") or sess.get("session_id"), 0)
    scen_key = str(sess.get("scenario") or "fantasy").strip() or "fantasy"
    current_gold = _get_lead_gold(sess, party)
    from_node_id = str(sess.get("current_node_id") or "").strip()
    from_location = str(sess.get("current_location") or "").strip()

    nodes, node_map, edges = _load_world_graph_for_extraction(sess)
    if not from_node_id and from_location and session_id > 0:
        from_node_id = str(db.resolve_node_id_from_location(session_id, from_location) or "").strip()
    if not from_location and from_node_id:
        from_location = _format_node_chain_from_map(from_node_id, node_map) or from_node_id
    if not from_location:
        from_location = "the battlefield"

    from mechanics.world.locations.realms import (
        get_node_realm_id_in_memory,
        get_primary_realm_in_memory,
        get_realm_rules,
        is_node_or_realm_hidden_in_memory,
        parse_node_state_json,
    )

    curr_rid = get_node_realm_id_in_memory(from_node_id, node_map) if (from_node_id and node_map) else ""
    curr_rnode = node_map.get(curr_rid) if curr_rid else None
    curr_rrules = get_realm_rules(curr_rnode) if curr_rnode else {}
    tscale = float(curr_rrules.get("time_scale", 1.0) if curr_rrules.get("time_scale") is not None else 1.0)

    is_spirit_frontier = bool(
        curr_rid == "realm_veiled_spirit_world"
        or (
            curr_rid
            and curr_rrules
            and not curr_rrules.get("is_ephemeral")
            and not curr_rrules.get("is_primary_realm")
            and curr_rrules.get("has_local_safe_hub")
        )
        or from_node_id.startswith(_SPIRIT_FRONTIER_NODE_PREFIXES)
    )
    is_ephemeral_realm = bool(
        not is_spirit_frontier
        and curr_rid
        and not curr_rrules.get("is_primary_realm")
        and (curr_rrules.get("is_ephemeral") or not curr_rrules.get("has_local_safe_hub", True))
    )
    is_anom = bool(scenario_data.is_anomalous_incursions_scenario(scen_key))
    is_student_op = _is_student_operative_extraction(sess, scen_key)

    branch = "standard"
    to_node_id = from_node_id
    to_location = from_location
    rescuer = "Emergency Recovery Team"
    time_skip_minutes = 120
    fee_gold = 0
    medical_excuse_filed = False
    site_collapsed = False
    collapse_realm_id = ""
    staged_adapter_result: Optional[Dict[str, Any]] = None
    recovery_status = "Extracted / Recovering"

    def _build_student_op_fields() -> Tuple[str, str, str, int, int, bool]:
        on_campus = _is_on_campus_for_extraction(sess, session_id, scen_key, from_node_id, from_location, node_map)
        if on_campus:
            dest_nid = "loc_school_infirmary"
            dest_loc = (
                _format_node_chain_from_map(dest_nid, node_map)
                or (db.format_node_tiered_location(session_id, dest_nid) if session_id > 0 and dest_nid in node_map else "")
                or "Main Academy Campus ➔ Main Academic Building ➔ School Nurse's Infirmary"
            )
            return (
                dest_nid,
                dest_loc,
                "Campus Nurse & Student Council First-Aid Detail",
                120,
                0,
                True,
            )
        nearest_hosp = _find_nearest_medical_node(
            from_node_id,
            nodes,
            node_map,
            edges,
            realm_id=curr_rid,
            get_node_realm_fn=get_node_realm_id_in_memory,
            is_hidden_fn=is_node_or_realm_hidden_in_memory,
            parse_state_fn=parse_node_state_json,
        )
        dest_nid = nearest_hosp or "loc_hosp_emergency_triage"
        dest_loc = (
            _format_node_chain_from_map(dest_nid, node_map)
            or "City Center ➔ Metropolitan General Hospital ➔ Emergency Trauma & Ambulance Triage"
        )
        return (
            dest_nid,
            dest_loc,
            "Metropolitan Paramedic Evacuation Unit (Student Subsidy)",
            120,
            min(50, int(current_gold * 0.05)),
            False,
        )

    if is_spirit_frontier:
        branch = "spirit_frontier"
        dest_nid = "sub_wilds_ward_camp"
        if session_id > 0 and dest_nid not in node_map and not db.get_world_node(session_id, dest_nid):
            dest_nid = "sub_crossroads_tea_hall"
        to_node_id = dest_nid
        to_location = (
            _format_node_chain_from_map(dest_nid, node_map)
            or (db.format_node_tiered_location(session_id, dest_nid) if session_id > 0 else "")
            or "The Weeping Bleedwood — Untamed Spirit Wilds ➔ Joint Ward-Stone Perimeter Camp ➔ Joint Frontier Ward-Stone Triage Camp"
        )
        rescuer = "Joint Frontier Spirit Wardens"
        time_skip_minutes = (
            0
            if tscale <= 0.0
            else (max(1, int(round(30 * tscale))) if tscale != 1.0 else 30)
        )
        fee_gold = 0
        recovery_status = "Recovering / Warden-Tended"
    elif is_ephemeral_realm:
        branch = "ephemeral_realm"
        if curr_rrules.get("is_ephemeral") and not curr_rrules.get("pacified"):
            collapse_realm_id = curr_rid
            site_collapsed = True
        node_map_post = {
            nid: nd for nid, nd in node_map.items()
            if not collapse_realm_id or (nid != collapse_realm_id and get_node_realm_id_in_memory(nid, node_map) != collapse_realm_id)
        }
        dest_nid = str(curr_rrules.get("ephemeral_origin_node_id") or "").strip()
        if not dest_nid or dest_nid not in node_map_post:
            dest_nid = _pick_primary_realm_fallback_node(
                node_map_post,
                get_primary_realm_fn=get_primary_realm_in_memory,
                get_node_realm_fn=get_node_realm_id_in_memory,
                is_hidden_fn=is_node_or_realm_hidden_in_memory,
                parse_state_fn=parse_node_state_json,
            )
        to_node_id = dest_nid or from_node_id
        to_location = (
            _format_node_chain_from_map(dest_nid, node_map_post)
            if dest_nid
            else (from_location or "Primary Safe Haven")
        )
        rescuer = "Threshold Expulsion"
        time_skip_minutes = 0
        fee_gold = 0
        recovery_status = "Extracted / Recovering"
    elif is_anom:
        branch = "anomalous"
        eff_ctx = combat_ctx if isinstance(combat_ctx, CombatContext) else CombatContext(
            session=sess,
            combatants=[_extract_lead_char(party)] if _extract_lead_char(party) else [],
            enemies=[],
            scenario_key=scen_key,
        )
        eff_ctx.extra["persist_db"] = bool(persist_db)
        adapter_res = adapter.on_defeat_extraction(eff_ctx, sess, list(party or ()))
        if isinstance(adapter_res, Mapping):
            staged_adapter_result = dict(adapter_res)
            ext_dest_nid = str(adapter_res.get("destination_node_id") or adapter_res.get("to_node_id") or "").strip()
            ext_dest_loc = str(adapter_res.get("destination_location") or adapter_res.get("to_location") or "").strip()
            if ext_dest_nid or ext_dest_loc:
                to_node_id = ext_dest_nid or to_node_id
                to_location = ext_dest_loc or _format_node_chain_from_map(to_node_id, node_map) or from_location
                rescuer = str(adapter_res.get("provider_label") or adapter_res.get("rescuer") or "Bureau Emergency Extraction Team")
                fee_gold = _coerce_non_neg_int(adapter_res.get("fee_paid", adapter_res.get("fee_gold", 0)), 0)
                time_skip_minutes = _coerce_non_neg_int(adapter_res.get("minutes_elapsed", adapter_res.get("time_skip_minutes", 120)), 120)
                site_collapsed = bool(adapter_res.get("collapsed_site") or adapter_res.get("site_collapsed"))
                medical_excuse_filed = bool(adapter_res.get("medical_excuse_filed"))
            elif is_student_op:
                to_node_id, to_location, rescuer, time_skip_minutes, fee_gold, medical_excuse_filed = _build_student_op_fields()
                site_collapsed = bool(adapter_res.get("collapsed_site"))
            else:
                nearest_nid = _find_nearest_medical_node(
                    from_node_id,
                    nodes,
                    node_map,
                    edges,
                    realm_id=curr_rid,
                    get_node_realm_fn=get_node_realm_id_in_memory,
                    is_hidden_fn=is_node_or_realm_hidden_in_memory,
                    parse_state_fn=parse_node_state_json,
                )
                if nearest_nid:
                    to_node_id = nearest_nid
                    to_location = _format_node_chain_from_map(nearest_nid, node_map) or from_location
                    fee_gold = min(100, int(current_gold * 0.10))
                else:
                    to_node_id = "loc_hosp_emergency_triage"
                    to_location = "City Center ➔ Metropolitan General Hospital ➔ Emergency Trauma & Ambulance Triage"
                    fee_gold = min(100, int(current_gold * 0.10))
                rescuer = "Bureau Emergency Extraction Team"
                time_skip_minutes = 120
                site_collapsed = bool(adapter_res.get("collapsed_site"))
        elif is_student_op:
            to_node_id, to_location, rescuer, time_skip_minutes, fee_gold, medical_excuse_filed = _build_student_op_fields()
        else:
            nearest_nid = _find_nearest_medical_node(
                from_node_id,
                nodes,
                node_map,
                edges,
                realm_id=curr_rid,
                get_node_realm_fn=get_node_realm_id_in_memory,
                is_hidden_fn=is_node_or_realm_hidden_in_memory,
                parse_state_fn=parse_node_state_json,
            )
            if nearest_nid:
                to_node_id = nearest_nid
                to_location = _format_node_chain_from_map(nearest_nid, node_map) or from_location
                fee_gold = min(100, int(current_gold * 0.10))
            else:
                to_node_id = "loc_hosp_emergency_triage"
                to_location = "City Center ➔ Metropolitan General Hospital ➔ Emergency Trauma & Ambulance Triage"
                fee_gold = min(100, int(current_gold * 0.10))
            rescuer = "Bureau Emergency Extraction Team"
            time_skip_minutes = 120
        recovery_status = "Stabilized / Triage Recovery"
    elif is_student_op:
        branch = "student_operative"
        to_node_id, to_location, rescuer, time_skip_minutes, fee_gold, medical_excuse_filed = _build_student_op_fields()
        recovery_status = "Stabilized / Triage Recovery"
    else:
        branch = "standard"
        nearest_nid = _find_nearest_medical_node(
            from_node_id,
            nodes,
            node_map,
            edges,
            realm_id=curr_rid,
            get_node_realm_fn=get_node_realm_id_in_memory,
            is_hidden_fn=is_node_or_realm_hidden_in_memory,
            parse_state_fn=parse_node_state_json,
        )
        if nearest_nid:
            to_node_id = nearest_nid
            to_location = _format_node_chain_from_map(nearest_nid, node_map) or str(node_map.get(nearest_nid, {}).get("name") or from_location)
            fee_gold = min(100, int(current_gold * 0.10))
            rescuer = "Emergency Recovery Team"
        else:
            to_node_id = from_node_id
            to_location = from_location
            fee_gold = 0
            rescuer = "Bystanders & Field First Aid"
        time_skip_minutes = 120
        recovery_status = "Extracted / Recovering"

    clean_companion = str(rescuing_companion_name or "").strip()
    if clean_companion:
        rescuer = clean_companion

    out: Dict[str, Any] = {
        "from_location": from_location,
        "from_node_id": from_node_id,
        "to_location": to_location,
        "to_node_id": to_node_id,
        "rescuer": rescuer,
        "time_skip_minutes": time_skip_minutes,
        "fee_gold": fee_gold,
        "recovery_pct": 50,
        "medical_excuse_filed": medical_excuse_filed,
        "threat_clock_delta": 0,
        "site_collapsed": site_collapsed,
        "branch": branch,
        "recovery_status": recovery_status,
    }
    if collapse_realm_id:
        out["collapse_realm_id"] = collapse_realm_id
    if staged_adapter_result is not None:
        out["staged_adapter_result"] = staged_adapter_result
    return out


__all__ = [
    "TERMINAL_OUTCOMES",
    "build_combat_report",
    "is_auto_non_lethal_scenario",
    "resolve_scenario_extraction",
    "stabilize_downed_companions",
]
