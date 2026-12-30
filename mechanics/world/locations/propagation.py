"""1-hop acoustic and sightline propagation helpers across spatial graph edges."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping, Optional

import db

_SECURITY_ROLE_RE = re.compile(
    r"\b(?:guard|sentry|security|patrol|officer|watchman|warden|soldier|knight|"
    r"mercenary|enforcer|trooper|cultist|bandit|raider|thug|bouncer|prefect|"
    r"hall\s+monitor|captain|marshal|police|detective|assassin|militia|"
    r"acolyte|syndicate|operative|special\s+agent|stalker)\b",
    re.IGNORECASE,
)


def is_security_or_hostile_npc(npc: Mapping[str, Any] | None) -> bool:
    """Returns True when an NPC is security, patrol, law enforcement, or hostile combatant."""
    if not isinstance(npc, Mapping):
        return False
    if npc.get("is_security") or npc.get("is_hostile") or npc.get("is_enemy"):
        return True
    disp = str(npc.get("disposition") or "").strip().lower()
    if disp in ("hostile", "aggressive", "enemy", "suspicious"):
        return True
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    role_probe = " ".join(
        str(x or "")
        for x in (
            npc.get("role"),
            npc.get("occupation"),
            npc.get("archetype"),
            basic.get("role"),
            basic.get("occupation"),
        )
    )
    if _SECURITY_ROLE_RE.search(role_probe):
        return True
    f_arch = str(npc.get("faction_archetype_key") or basic.get("faction_archetype_key") or "").strip().lower()
    if f_arch in ("cult_faction", "clandestine_faction") and ("scout" in role_probe.lower() or "lookout" in role_probe.lower()):
        return True
    return False


def has_investigator_door_authority(
    npc: Mapping[str, Any] | None,
    target_node: Mapping[str, Any] | None,
    parent_node: Mapping[str, Any] | None = None,
    lock_key_item: str = "",
) -> bool:
    """Returns True if an adjacent investigator can bypass a locked edge into `target_node`."""
    if not isinstance(npc, Mapping):
        return False
    if npc.get("has_door_authority") or npc.get("has_key"):
        return True
    key_req = str(lock_key_item or "").strip().lower()
    if key_req:
        inv = npc.get("inventory")
        if isinstance(inv, (list, tuple, set)):
            key_re = re.compile(rf"(?<![a-z0-9]){re.escape(key_req)}(?![a-z0-9])")
            for item in inv:
                item_name = str(item.get("name") if isinstance(item, Mapping) else item or "").strip().lower()
                if item_name and (key_req == item_name or key_re.search(item_name)):
                    return True
    if isinstance(target_node, Mapping):
        from mechanics.world.locations.access_gate import has_npc_authority_for_node

        return bool(
            has_npc_authority_for_node(
                dict(npc),
                dict(target_node),
                dict(parent_node) if isinstance(parent_node, Mapping) else None,
            )
        )
    return False


def get_one_hop_neighbors(
    session_id: int,
    node_id: str,
    *,
    graph_view: Any = None,
) -> list[dict[str, Any]]:
    """
    Returns deduplicated direct 1-hop neighbor edge dicts from `node_id`, skipping
    inherited parent pathways, `REALM`/`ZONE` containers, and container `FACILITY` back-edges.
    """
    nid = str(node_id or "").strip()
    if not nid:
        return []
    if graph_view is not None and hasattr(graph_view, "get_one_hop_edges"):
        return list(graph_view.get_one_hop_edges(nid) or [])
    if not session_id:
        return []

    sid = int(session_id)
    nodes = db.get_session_world_nodes(sid) or []
    nodes_by_id = {str(n["node_id"]): n for n in nodes if isinstance(n, dict) and n.get("node_id")}
    curr_node = nodes_by_id.get(nid) or {}
    curr_parent = str(curr_node.get("parent_id") or "").strip()

    all_edges = db.get_session_world_edges(sid) or []
    by_neighbor: dict[str, tuple[bool, dict[str, Any]]] = {}
    for raw_e in all_edges:
        if not isinstance(raw_e, dict) or raw_e.get("_inherited_parent_edge"):
            continue
        u = str(raw_e.get("from_node_id") or "").strip()
        v = str(raw_e.get("to_node_id") or "").strip()
        is_explicit_forward = (u == nid)
        if u == nid and v and v != nid:
            nb_id = v
        elif v == nid and u and u != nid and int(raw_e.get("is_bidirectional", 1) or 0) != 0:
            nb_id = u
        else:
            continue

        nb_node = nodes_by_id.get(nb_id)
        if nb_node is not None:
            nb_type = str(nb_node.get("node_type") or "").upper()
            if nb_type in ("REALM", "ZONE"):
                continue
            if nb_id == curr_parent and nb_type == "FACILITY":
                continue

        eff_s, eff_v = db.normalize_edge_propagation(
            raw_e.get("edge_type"),
            raw_e.get("sound_transmission"),
            raw_e.get("has_sightline"),
        )
        ed_out = dict(raw_e)
        ed_out["from_node_id"] = nid
        ed_out["to_node_id"] = nb_id
        ed_out["sound_transmission"] = eff_s
        ed_out["has_sightline"] = eff_v
        if nb_node is not None and not ed_out.get("to_node_name"):
            ed_out["to_node_name"] = nb_node.get("name") or nb_id
            ed_out["to_node_type"] = nb_node.get("node_type") or "ROOM"

        prev = by_neighbor.get(nb_id)
        if prev is None or (is_explicit_forward and not prev[0]):
            by_neighbor[nb_id] = (is_explicit_forward, ed_out)

    out = [item[1] for item in by_neighbor.values()]
    out.sort(key=lambda x: (int(x.get("travel_minutes", 0) or 0), str(x.get("to_node_id") or "")))
    return out


def _normalize_npc_name(npc: Mapping[str, Any]) -> str:
    return str(npc.get("name") or npc.get("npc_name") or "").strip()


def _resolve_npc_scheduled_or_pinned_node(
    row: Mapping[str, Any],
    *,
    session_id: int,
    current_day: int,
    current_minute: int,
    scen_key: str,
) -> set[str]:
    nodes: set[str] = set()
    for fld in ("current_node_id", "node_id"):
        val = str(row.get(fld) or "").strip()
        if val:
            nodes.add(val)

    basic = row.get("basic_info")
    if isinstance(basic, str):
        try:
            basic = json.loads(basic)
        except Exception:
            basic = {}
    if isinstance(basic, Mapping):
        for fld in ("current_node_id", "node_id"):
            val = str(basic.get(fld) or "").strip()
            if val:
                nodes.add(val)

    if session_id and not nodes:
        try:
            from mechanics.world.presence.npc_schedule import get_npc_scheduled_node_id

            sched_nid = str(
                get_npc_scheduled_node_id(
                    dict(row),
                    current_minute=current_minute,
                    current_day=current_day,
                    scen_key=scen_key,
                    session_id=session_id,
                )
                or ""
            ).strip()
            if sched_nid:
                nodes.add(sched_nid)
        except Exception:
            pass

    def _safe_min(val: Any) -> int:
        if val is None or (isinstance(val, str) and not val.strip()):
            return 480
        try:
            return int(val)
        except (TypeError, ValueError):
            return 480

    if not nodes:
        safe_min = _safe_min(current_minute) % 1440
        if 480 <= safe_min < 1020 and row.get("workplace_node_id"):
            nodes.add(str(row["workplace_node_id"]).strip())
        elif 1020 <= safe_min < 1320 and row.get("hangout_node_id"):
            nodes.add(str(row["hangout_node_id"]).strip())
        elif row.get("home_node_id") and (safe_min >= 1200 or safe_min < 420):
            nodes.add(str(row["home_node_id"]).strip())
    return {n for n in nodes if n}


def collect_adjacent_room_npcs(
    session_id: int,
    neighbor_id: str,
    *,
    session: Mapping[str, Any] | None = None,
    graph_view: Any = None,
    current_day: int = 1,
    current_minute: int = 480,
    scen_key: str = "",
    exclude_names: set[str] | None = None,
    roster_rows: list[Mapping[str, Any]] | None = None,
    contacts: list[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Collects non-deceased, non-party NPCs currently staged or stationed in `neighbor_id`."""
    nid = str(neighbor_id or "").strip()
    if not nid:
        return []
    excluded = {str(x or "").strip().lower() for x in (exclude_names or ()) if str(x or "").strip()}
    collected: list[dict[str, Any]] = []
    seen_low: set[str] = set()

    def _try_add(raw_npc: Mapping[str, Any]) -> None:
        if not isinstance(raw_npc, Mapping):
            return
        st = str(raw_npc.get("staff_status") or "active").strip().lower()
        if st in ("deceased", "wiped", "removed", "in_party", "arrested"):
            return
        if raw_npc.get("is_deceased") or raw_npc.get("is_dead"):
            return
        nm = _normalize_npc_name(raw_npc)
        if not nm:
            return
        nm_low = nm.lower()
        if nm_low in excluded or nm_low in seen_low:
            return
        seen_low.add(nm_low)
        entry = dict(raw_npc)
        entry.setdefault("name", nm)
        collected.append(entry)

    # 1. Explicit runtime/test override map on session
    if isinstance(session, Mapping):
        adj_map = session.get("adjacent_room_npcs")
        if isinstance(adj_map, Mapping):
            for raw_n in (adj_map.get(nid) or ()):
                if isinstance(raw_n, Mapping):
                    _try_add(raw_n)

    if not session_id:
        return collected

    sid = int(session_id)
    eff_scen = str(scen_key or (session.get("scenario") if isinstance(session, Mapping) else "") or "high_school_drama")
    if current_minute is None or (isinstance(current_minute, str) and not current_minute.strip()):
        eff_min = 480
    else:
        try:
            eff_min = int(current_minute)
        except (TypeError, ValueError):
            eff_min = 480

    with db.ReadUnitOfWork():
        # 2. World roster entries matching `neighbor_id`
        if roster_rows is None:
            try:
                roster_rows = db.get_world_roster(sid) or []
            except Exception:
                roster_rows = []
        for rr in roster_rows:
            if not isinstance(rr, Mapping):
                continue
            r_nodes = _resolve_npc_scheduled_or_pinned_node(
                rr,
                session_id=sid,
                current_day=int(current_day or 1),
                current_minute=eff_min,
                scen_key=eff_scen,
            )
            if nid in r_nodes:
                _try_add(rr)

        # 3. Contacts whose basic_info places them at `neighbor_id`
        if contacts is None:
            try:
                contacts = db.get_contacts(sid, resolve_relations=False, ensure_scene=False) or []
            except Exception:
                contacts = []
        for ct in contacts:
            if not isinstance(ct, Mapping):
                continue
            c_nodes = _resolve_npc_scheduled_or_pinned_node(
                ct,
                session_id=sid,
                current_day=int(current_day or 1),
                current_minute=eff_min,
                scen_key=eff_scen,
            )
            if nid in c_nodes:
                _try_add(ct)

    return collected


def _resolve_propagation_weather_modifiers(
    session: Any,
    explicit: Optional[Mapping[str, Any]] = None,
) -> Optional[Mapping[str, Any]]:
    if isinstance(explicit, Mapping):
        return explicit
    if not isinstance(session, Mapping):
        return None
    direct = session.get("seasonal_stealth_modifiers")
    if isinstance(direct, Mapping):
        return direct
    sctx = session.get("seasonal_mechanics_context")
    if isinstance(sctx, Mapping) and isinstance(sctx.get("stealth_modifiers"), Mapping):
        return sctx["stealth_modifiers"]
    w_raw = session.get("weather")
    if isinstance(w_raw, Mapping):
        active = w_raw.get("active") if isinstance(w_raw.get("active"), Mapping) else w_raw
        arch = str(active.get("archetype") or "").strip().lower()
        if arch:
            from mechanics.world.calendar import parse_calendar_state, resolve_stealth_weather_modifiers

            raw_cal = (
                session.get("calendar_state")
                if isinstance(session.get("calendar_state"), Mapping)
                else session.get("calendar_state_json")
            )
            cal_state = parse_calendar_state(raw_cal) if raw_cal else {}
            intensity = str(
                session.get("seasonal_mechanics_intensity")
                or cal_state.get("seasonal_mechanics_intensity")
                or "balanced"
            )
            is_stasis = bool(w_raw.get("is_temporal_stasis") or active.get("is_temporal_stasis"))
            fest_ids: list[str] = []
            raw_fids = session.get("active_festival_ids")
            if isinstance(raw_fids, (list, tuple, set)):
                fest_ids = [str(f).strip() for f in raw_fids if str(f).strip()]
            elif isinstance(sctx, Mapping) and isinstance(sctx.get("crowd_festival_ids"), (list, tuple, set)):
                fest_ids = [str(f).strip() for f in sctx["crowd_festival_ids"] if str(f).strip()]
            elif isinstance(session.get("calendar"), Mapping):
                for fev in session["calendar"].get("active_festivals") or ():
                    if isinstance(fev, Mapping) and fev.get("id") and not fev.get("is_masked_omen"):
                        fest_ids.append(str(fev["id"]).strip())
            return resolve_stealth_weather_modifiers(
                weather_archetype=arch,
                intensity=intensity,
                is_indoor=bool(active.get("is_indoor") or session.get("is_indoor")),
                is_temporal_stasis=is_stasis,
                active_festival_ids=fest_ids,
            )
    return None


def _extract_action_noise(
    actions: list[Any] | None,
    *,
    weather_modifiers: Optional[Mapping[str, Any]] = None,
) -> int:
    from mechanics.stealth import calculate_action_noise

    ac_mult = 1.0
    if isinstance(weather_modifiers, Mapping):
        try:
            ac_mult = min(1.0, max(0.5, float(weather_modifiers.get("acoustic_noise_mult", 1.0) or 1.0)))
        except (TypeError, ValueError):
            ac_mult = 1.0

    max_noise = 0
    for act in (actions or ()):
        if isinstance(act, Mapping):
            if act.get("noise_level") is not None:
                try:
                    raw_nl = max(0, int(act["noise_level"]))
                    if raw_nl > 0 and isinstance(weather_modifiers, Mapping):
                        raw_nl = int(round(raw_nl * ac_mult))
                    max_noise = max(max_noise, raw_nl)
                except (TypeError, ValueError):
                    pass
            act_type = str(act.get("action_type") or act.get("sub_intent") or act.get("intent") or "")
            label = str(act.get("label") or act.get("custom_action_text") or act.get("action") or "")
        else:
            act_type = ""
            label = str(act or "")
        max_noise = max(
            max_noise,
            int(calculate_action_noise(act_type, label, weather_modifiers=weather_modifiers) or 0),
        )
    return max_noise


def resolve_pending_acoustic_arrivals(
    session: dict[str, Any],
    *,
    effective_node_id: str,
    stage_npcs: list[dict[str, Any]],
    scene_stage_state: dict[str, Any],
    lead_act_key: str = "",
    graph_view: Any = None,
    curr_turn: int = 1,
) -> dict[str, Any]:
    """
    Resolves scheduled 1-hop acoustic investigators whose arrival turn is due.
    Respects player relocation, locked doors (unless NPC has authority), and active prop cover.
    """
    raw_pending = list(scene_stage_state.get("pending_acoustic_investigators") or [])
    if not raw_pending:
        return {"arrived_npcs": [], "directives": []}

    sid = int(session.get("id") or 0) if isinstance(session, dict) else 0
    curr_nid = str(effective_node_id or "").strip()
    due_entries: list[dict[str, Any]] = []
    future_entries: list[dict[str, Any]] = []
    for entry in raw_pending:
        if not isinstance(entry, dict):
            continue
        arrive_turn = int(entry.get("arrive_turn") or 0)
        if curr_turn >= arrive_turn:
            due_entries.append(entry)
        else:
            future_entries.append(entry)

    scene_stage_state["pending_acoustic_investigators"] = future_entries
    if not due_entries:
        return {"arrived_npcs": [], "directives": []}

    from mechanics.stealth import is_actor_hidden
    from mechanics.world.locations.seeds import get_player_anchor_record

    anchor_rec = get_player_anchor_record(session, actor_key=lead_act_key or None)
    lead_uid: Optional[int] = None
    if isinstance(lead_act_key, str) and lead_act_key.startswith("user_"):
        try:
            lead_uid = int(lead_act_key[5:])
        except (TypeError, ValueError):
            lead_uid = None
    player_in_cover = bool(anchor_rec.get("cover_active") or is_actor_hidden(session, user_id=lead_uid))
    cover_label = str(anchor_rec.get("focal_point") or "cover").strip() or "cover"

    present_low = {
        _normalize_npc_name(n).lower()
        for n in (stage_npcs or ())
        if isinstance(n, Mapping) and _normalize_npc_name(n)
    }
    arrived_npcs: list[dict[str, Any]] = []
    directives: list[str] = []

    target_node = (
        graph_view.get_node(curr_nid)
        if (graph_view is not None and curr_nid)
        else (db.get_world_node(sid, curr_nid) if (sid and curr_nid) else None)
    )
    parent_nid = str((target_node or {}).get("parent_id") or "").strip()
    parent_node = (
        graph_view.get_node(parent_nid)
        if (graph_view is not None and parent_nid)
        else (db.get_world_node(sid, parent_nid) if (sid and parent_nid) else None)
    )
    outs_by_origin: dict[str, list[dict[str, Any]]] = {}
    rev_outs_cache: Optional[list[dict[str, Any]]] = None

    for inv in due_entries:
        npc_dict = dict(inv.get("npc") or {}) if isinstance(inv.get("npc"), Mapping) else {}
        inv_name = str(inv.get("name") or _normalize_npc_name(npc_dict) or "Security Patrol").strip()
        inv_role = str(inv.get("role") or npc_dict.get("role") or "Security").strip()
        origin_nid = str(inv.get("origin_node_id") or "").strip()
        origin_name = str(inv.get("origin_name") or "the adjacent corridor").strip()
        target_nid = str(inv.get("target_node_id") or "").strip()

        if target_nid and curr_nid != target_nid:
            directives.append(
                f"[STAGE DIRECTION — INVESTIGATOR EVADED]: {inv_name} ({inv_role}) checks the empty room "
                f"from {origin_name} after the commotion, finding the party already gone."
            )
            continue

        # Re-check edge lock live in case the player or environment locked/unlocked the threshold
        is_locked_now = bool(inv.get("edge_is_locked"))
        lock_key = str(inv.get("lock_key_item") or "")
        edge_now: Optional[dict[str, Any]] = None
        if origin_nid and curr_nid:
            if graph_view is not None and isinstance(getattr(graph_view, "edge_lookup", None), Mapping):
                _res_fn = getattr(graph_view, "_resolve_node_key", None)
                _orig_k = (_res_fn(origin_nid) or origin_nid) if callable(_res_fn) else origin_nid
                _curr_k = (_res_fn(curr_nid) or curr_nid) if callable(_res_fn) else curr_nid
                edge_now = graph_view.edge_lookup.get((_orig_k, _curr_k))
                if edge_now is None and (_orig_k != origin_nid or _curr_k != curr_nid):
                    edge_now = graph_view.edge_lookup.get((origin_nid, curr_nid))
            elif sid:
                if origin_nid not in outs_by_origin:
                    outs_by_origin[origin_nid] = db.get_outgoing_edges(
                        sid, origin_nid, include_parent_pathways=False
                    ) or []
                outs = outs_by_origin[origin_nid]
                edge_now = next((e for e in outs if e.get("to_node_id") == curr_nid), None)
                if edge_now is None:
                    if rev_outs_cache is None:
                        rev_outs_cache = db.get_outgoing_edges(
                            sid, curr_nid, include_parent_pathways=False
                        ) or []
                    edge_now = next(
                        (
                            e for e in rev_outs_cache
                            if e.get("to_node_id") == origin_nid and int(e.get("is_bidirectional") or 0) != 0
                        ),
                        None,
                    )
        if isinstance(edge_now, Mapping):
            is_locked_now = bool(int(edge_now.get("is_locked") or 0))
            lock_key = str(edge_now.get("lock_key_item") or lock_key)

        has_auth = bool(inv.get("has_door_authority")) or has_investigator_door_authority(
            npc_dict, target_node, parent_node=parent_node, lock_key_item=lock_key
        )
        if is_locked_now and not has_auth:
            directives.append(
                f"[STAGE DIRECTION — LOCKED THRESHOLD HOLDS]: {inv_name} ({inv_role}) reaches the locked doorway "
                f"from {origin_name} and rattles the handle, unable to breach without clearance or a key."
            )
            continue

        npc_entry = dict(npc_dict)
        npc_entry["name"] = inv_name
        npc_entry.setdefault("role", inv_role)
        existing_fx = [str(x) for x in (npc_entry.get("status_effects") or []) if str(x or "").strip()]
        if not any(x.lower() == "alerted" for x in existing_fx):
            existing_fx.append("Alerted")
        npc_entry["status_effects"] = existing_fx
        npc_entry["stage_role"] = "room_bystander"
        npc_entry["attention_ring"] = "ring_2_attentive_peer"
        if inv_name.lower() not in present_low:
            arrived_npcs.append(npc_entry)
            present_low.add(inv_name.lower())

        if player_in_cover:
            directives.append(
                f"[STAGE DIRECTION — ACOUSTIC INVESTIGATOR SEARCHING]: {inv_name} ({inv_role}) steps through "
                f"from {origin_name} scanning the room with heightened suspicion, while you stay concealed at {cover_label}."
            )
        else:
            directives.append(
                f"[STAGE DIRECTION — ACOUSTIC INVESTIGATOR ARRIVAL]: Drawn by the earlier commotion, {inv_name} ({inv_role}) "
                f"enters from {origin_name} and demands to know what happened."
            )

    return {"arrived_npcs": arrived_npcs, "directives": directives}


def evaluate_one_hop_acoustic_propagation(
    session: dict[str, Any],
    actions: list[Any] | None,
    *,
    effective_node_id: str,
    stage_npcs: list[dict[str, Any]] | None = None,
    scene_stage_state: dict[str, Any] | None = None,
    graph_view: Any = None,
    curr_turn: int = 1,
    current_day: int = 1,
    current_minute: int = 480,
    scen_key: str = "",
    weather_modifiers: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """
    Evaluates 1-hop sound propagation when action noise >= 25.
    - Blocked across portals and soundproof edges (`sound_transmission == 'blocked'`).
    - Security/patrols emit a 1-turn telegraph and schedule arrival for `curr_turn + 1`.
    - Civilians scatter/avoid danger rather than entering.
    """
    eff_weather_mods = _resolve_propagation_weather_modifiers(session, weather_modifiers)
    action_noise = _extract_action_noise(actions, weather_modifiers=eff_weather_mods)
    curr_nid = str(effective_node_id or "").strip()
    if action_noise < 25 or not curr_nid or not isinstance(session, dict):
        return {"triggered": False, "noise": action_noise, "directives": [], "scheduled": [], "scattered": []}

    sid = int(session.get("id") or 0)
    neighbors = get_one_hop_neighbors(sid, curr_nid, graph_view=graph_view)
    audible_edges = [
        nb for nb in neighbors
        if str(nb.get("sound_transmission") or "muffled").strip().lower() != "blocked"
    ]
    if not audible_edges:
        return {"triggered": False, "noise": action_noise, "directives": [], "scheduled": [], "scattered": []}

    st_map = scene_stage_state if isinstance(scene_stage_state, dict) else session.setdefault("scene_stage_state", {})
    exclude_names = {
        _normalize_npc_name(n).lower()
        for n in (stage_npcs or ())
        if isinstance(n, Mapping) and _normalize_npc_name(n)
    }
    if session.get("character_name"):
        exclude_names.add(str(session["character_name"]).strip().lower())

    pending_list: list[dict[str, Any]] = list(st_map.get("pending_acoustic_investigators") or [])
    existing_pending_names = {
        str(p.get("name") or "").strip().lower()
        for p in pending_list
        if isinstance(p, Mapping) and p.get("name")
    }
    scattered_records: list[dict[str, Any]] = list(st_map.get("acoustic_scattered_civilians") or [])

    scheduled_now: list[dict[str, Any]] = []
    scattered_now: list[dict[str, Any]] = []
    directives: list[str] = []
    best_tx = ""

    pre_roster: list[Mapping[str, Any]] = []
    pre_contacts: list[Mapping[str, Any]] = []
    if sid:
        try:
            pre_roster = db.get_world_roster(sid) or []
        except Exception:
            pre_roster = []
        try:
            pre_contacts = db.get_contacts(sid, resolve_relations=False, ensure_scene=False) or []
        except Exception:
            pre_contacts = []

    target_node = (
        graph_view.get_node(curr_nid)
        if (graph_view is not None and hasattr(graph_view, "get_node"))
        else (db.get_world_node(sid, curr_nid) if (sid and curr_nid) else None)
    )
    parent_nid = str((target_node or {}).get("parent_id") or "").strip()
    parent_node = (
        graph_view.get_node(parent_nid)
        if (graph_view is not None and parent_nid)
        else (db.get_world_node(sid, parent_nid) if (sid and parent_nid) else None)
    )

    for edge in audible_edges:
        nb_id = str(edge.get("to_node_id") or "").strip()
        if not nb_id:
            continue
        tx_mode = str(edge.get("sound_transmission") or "muffled").strip().lower()
        nb_node = (
            graph_view.get_node(nb_id)
            if (graph_view is not None and hasattr(graph_view, "get_node"))
            else (db.get_world_node(sid, nb_id) if sid else None)
        )
        nb_name = str(edge.get("to_node_name") or (nb_node or {}).get("name") or "the adjacent room").strip()
        adj_npcs = collect_adjacent_room_npcs(
            sid,
            nb_id,
            session=session,
            graph_view=graph_view,
            current_day=current_day,
            current_minute=current_minute,
            scen_key=scen_key,
            exclude_names=exclude_names,
            roster_rows=pre_roster,
            contacts=pre_contacts,
        )
        for npc in adj_npcs:
            npc_name = _normalize_npc_name(npc)
            if not npc_name:
                continue
            if is_security_or_hostile_npc(npc):
                if len(scheduled_now) >= 2 or npc_name.lower() in existing_pending_names:
                    continue
                has_auth = has_investigator_door_authority(
                    npc,
                    target_node,
                    parent_node=parent_node,
                    lock_key_item=str(edge.get("lock_key_item") or ""),
                )
                sched_entry = {
                    "name": npc_name,
                    "role": str(
                        npc.get("role")
                        or (npc["basic_info"].get("role") if isinstance(npc.get("basic_info"), Mapping) else "")
                        or "Security"
                    ).strip(),
                    "origin_node_id": nb_id,
                    "origin_name": nb_name,
                    "target_node_id": curr_nid,
                    "arrive_turn": int(curr_turn) + 1,
                    "sound_transmission": tx_mode,
                    "edge_is_locked": bool(int(edge.get("is_locked") or 0)),
                    "lock_key_item": str(edge.get("lock_key_item") or ""),
                    "has_door_authority": has_auth,
                    "npc": dict(npc),
                }
                pending_list.append(sched_entry)
                scheduled_now.append(sched_entry)
                existing_pending_names.add(npc_name.lower())
                if tx_mode == "open" or not best_tx:
                    best_tx = tx_mode
            else:
                scat_entry = {
                    "name": npc_name,
                    "role": str(
                        npc.get("role")
                        or (npc["basic_info"].get("role") if isinstance(npc.get("basic_info"), Mapping) else "")
                        or "Bystander"
                    ).strip(),
                    "node_id": nb_id,
                    "node_name": nb_name,
                    "turn": int(curr_turn),
                    "status": "scattered",
                }
                scattered_now.append(scat_entry)
                scattered_records.append(scat_entry)

    if scheduled_now:
        st_map["pending_acoustic_investigators"] = pending_list
        st_map["acoustic_warning_turn"] = int(curr_turn)
        from mechanics.stealth import apply_acoustic_alert_bump

        apply_acoustic_alert_bump(
            session,
            sound_transmission=best_tx or "muffled",
            action_noise=action_noise,
        )
        inv_names = ", ".join(s["name"] for s in scheduled_now)
        origin_desc = scheduled_now[0]["origin_name"]
        directives.append(
            f"[STAGE DIRECTION — 1-HOP ACOUSTIC TELEGRAPH]: Sharp echoes carry into {origin_desc}—heavy footsteps pause "
            f"and {inv_names} turns toward your doorway, preparing to investigate on the next turn. "
            "Never mention numeric noise or alert values in prose."
        )

    if scattered_now:
        st_map["acoustic_scattered_civilians"] = scattered_records[-10:]
        civ_names = ", ".join(s["name"] for s in scattered_now[:3])
        directives.append(
            f"[STAGE DIRECTION — CIVILIAN SCATTER]: Startled by the sudden noise, {civ_names} "
            "backs away from the adjacent threshold to seek safety rather than approaching."
        )

    return {
        "triggered": bool(scheduled_now or scattered_now),
        "noise": action_noise,
        "directives": directives,
        "scheduled": scheduled_now,
        "scattered": scattered_now,
    }


def build_adjacent_acoustic_bleed_line(
    session_id: int,
    curr_node_id: str,
    *,
    current_day: int = 1,
    current_minute: int = 480,
    scen_key: str = "",
    session: Mapping[str, Any] | None = None,
    graph_view: Any = None,
) -> str:
    """
    Synthesizes at most 1 concise ambient sensory line from adjacent `'open'` or `'muffled'`
    rooms when those rooms hold occupants or active commotion. Blocked across `'blocked'` edges.
    """
    nid = str(curr_node_id or "").strip()
    if not nid:
        return ""
    neighbors = get_one_hop_neighbors(int(session_id or 0), nid, graph_view=graph_view)
    if not neighbors:
        return ""

    st_map = (session or {}).get("scene_stage_state") if isinstance(session, Mapping) else {}
    pending_origins = {
        str(p.get("origin_node_id") or "")
        for p in ((st_map or {}).get("pending_acoustic_investigators") or ())
        if isinstance(p, Mapping)
    }

    sid_b = int(session_id or 0)
    pre_roster_b: list[Mapping[str, Any]] = []
    pre_contacts_b: list[Mapping[str, Any]] = []
    from contextlib import nullcontext

    with (db.ReadUnitOfWork() if sid_b else nullcontext()):
        if sid_b:
            try:
                pre_roster_b = db.get_world_roster(sid_b) or []
            except Exception:
                pre_roster_b = []
            try:
                pre_contacts_b = db.get_contacts(sid_b, resolve_relations=False, ensure_scene=False) or []
            except Exception:
                pre_contacts_b = []

        for nb in neighbors:
            tx = str(nb.get("sound_transmission") or "muffled").strip().lower()
            if tx not in ("open", "muffled"):
                continue
            nb_id = str(nb.get("to_node_id") or "").strip()
            if not nb_id:
                continue
            nb_node = (
                graph_view.get_node(nb_id)
                if (graph_view is not None and hasattr(graph_view, "get_node"))
                else (db.get_world_node(sid_b, nb_id) if sid_b else None)
            )
            nb_name = str(nb.get("to_node_name") or (nb_node or {}).get("name") or "").strip()
            if not nb_name:
                continue
            occ = collect_adjacent_room_npcs(
                sid_b,
                nb_id,
                session=session,
                graph_view=graph_view,
                current_day=int(current_day or 1),
                current_minute=current_minute,
                scen_key=scen_key,
                roster_rows=pre_roster_b,
                contacts=pre_contacts_b,
            )
            has_bleed = bool(occ) or (nb_id in pending_origins)
            if not has_bleed and isinstance(nb_node, Mapping):
                atm_low = str(nb_node.get("atmosphere") or "").lower()
                if any(k in atm_low for k in ("bustling", "chatter", "echo", "crowd", "buzz", "static", "machinery")):
                    has_bleed = True
            if not has_bleed:
                continue

            if nb_id in pending_origins:
                cue = f"alert footsteps and murmured radio checks approaching from {nb_name}"
            elif occ:
                cue = f"faint voices and subtle movement in {nb_name}"
            else:
                cue = f"ambient stirrings from {nb_name}"

            if tx == "open":
                return f"Clear sound carries across the open threshold: {cue}."
            return f"Muffled sound filters through the closed door: {cue}."

    return ""
