from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Optional, Set

import db
from mechanics.narrative.scene.intent import classify_action_intent


@dataclass
class SpatialGraphView:
    """
    Per-turn cached snapshot of session spatial topology (`world_nodes`, `world_edges`),
    parsed node states, prebuilt directed/undirected adjacency maps, realm index, and props index.
    Hydrated inside `ReadUnitOfWork` on `TurnExecutionContext` and invalidated on mid-turn mutations.
    """

    session_id: int
    scenario_key: str = ""
    char_name: str = ""
    nodes: list[dict[str, Any]] = field(default_factory=list)
    nodes_by_id: dict[str, dict[str, Any]] = field(default_factory=dict)
    state_by_id: dict[str, dict[str, Any]] = field(default_factory=dict)
    edges: list[dict[str, Any]] = field(default_factory=list)
    directed_adj: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    undirected_adj: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    edge_lookup: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    explicit_directed_edges: set[tuple[str, str]] = field(default_factory=set)
    discovered_nodes: set[str] = field(default_factory=set)
    realm_id_by_node: dict[str, str] = field(default_factory=dict)
    room_depth_by_id: dict[str, int] = field(default_factory=dict)
    children_by_parent: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    props_ctx: dict[str, Any] = field(default_factory=dict)
    _path_adj_cache: dict[tuple[bool, bool, frozenset[str]], dict[str, list[tuple[str, int]]]] = field(
        default_factory=dict, repr=False
    )
    _access_eval_ctx: Optional[dict[str, Any]] = field(default=None, repr=False)
    _access_eval_ctx_has_session: bool = field(default=False, init=False, repr=False)

    @classmethod
    def build(
        cls,
        session_id: int,
        scenario_key: str = "",
        char_name: str = "",
        *,
        nodes: Optional[list[dict[str, Any]]] = None,
        edges: Optional[list[dict[str, Any]]] = None,
    ) -> "SpatialGraphView":
        """Builds an immutable-snapshot view of a session's spatial graph inside the active connection/UoW."""
        from mechanics.world.locations.realms import (
            get_node_realm_id_in_memory,
            parse_node_state_json,
        )
        from mechanics.world.locations.room_tree import get_room_depth_below_facility_in_memory
        from mechanics.world.locations.seeds import build_node_props_index

        eff_scen = str(scenario_key or "high_school_drama").strip() or "high_school_drama"
        eff_char = str(char_name or "").strip()
        if session_id and not scenario_key:
            try:
                s_row = db.get_session(session_id) or {}
                eff_scen = str(s_row.get("scenario") or eff_scen)
            except Exception:
                pass

        nodes_list = list(nodes) if nodes is not None else (db.get_session_world_nodes(session_id) or [] if session_id else [])
        raw_edges_list = list(edges) if edges is not None else (db.get_session_world_edges(session_id) or [] if session_id else [])
        edges_list: list[dict[str, Any]] = []
        for raw_e in raw_edges_list:
            if not isinstance(raw_e, dict):
                continue
            ecopy = dict(raw_e)
            eff_s, eff_v = db.normalize_edge_propagation(
                ecopy.get("edge_type"),
                ecopy.get("sound_transmission"),
                ecopy.get("has_sightline"),
            )
            ecopy["sound_transmission"] = eff_s
            ecopy["has_sightline"] = eff_v
            edges_list.append(ecopy)

        nodes_by_id: dict[str, dict[str, Any]] = {}
        state_by_id: dict[str, dict[str, Any]] = {}
        discovered_nodes: set[str] = set()
        for n in nodes_list:
            if not isinstance(n, dict):
                continue
            nid = str(n.get("node_id") or "")
            if not nid:
                continue
            nodes_by_id[nid] = n
            parsed_st = parse_node_state_json(n)
            state_by_id[nid] = parsed_st
            if int(n.get("is_dynamic") or 0) == 1 or (
                parsed_st.get("discovered") is True and not parsed_st.get("is_hidden")
            ):
                discovered_nodes.add(nid)

        realm_id_by_node: dict[str, str] = {
            nid: get_node_realm_id_in_memory(nid, nodes_by_id)
            for nid in nodes_by_id
        }
        children_by_parent: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for n in nodes_by_id.values():
            pid = str(n.get("parent_id") or "").strip()
            if pid:
                children_by_parent[pid].append(n)
        room_depth_by_id: dict[str, int] = {
            nid: get_room_depth_below_facility_in_memory(nid, nodes_by_id)
            for nid in nodes_by_id
        }

        explicit_directed_edges: set[tuple[str, str]] = {
            (str(e.get("from_node_id") or ""), str(e.get("to_node_id") or ""))
            for e in edges_list
            if isinstance(e, dict) and e.get("from_node_id") and e.get("to_node_id")
        }
        directed_adj: dict[str, list[dict[str, Any]]] = defaultdict(list)
        undirected_adj: dict[str, list[dict[str, Any]]] = defaultdict(list)
        edge_lookup: dict[tuple[str, str], dict[str, Any]] = {}

        for e in edges_list:
            if not isinstance(e, dict):
                continue
            u = str(e.get("from_node_id") or "")
            v = str(e.get("to_node_id") or "")
            if not u or not v:
                continue
            directed_adj[u].append(e)
            edge_lookup[(u, v)] = e
            undirected_adj[u].append(e)
            if u != v:
                undirected_adj[v].append(e)
            if int(e.get("is_bidirectional", 1) or 0) != 0 and (v, u) not in explicit_directed_edges:
                directed_adj[v].append(e)
                edge_lookup.setdefault((v, u), e)

        props_ctx = build_node_props_index(
            session_id,
            scenario_key=eff_scen,
            char_name=eff_char,
            all_nodes=nodes_list,
            node_by_id=nodes_by_id,
            state_by_id=state_by_id,
        )

        return cls(
            session_id=session_id,
            scenario_key=eff_scen,
            char_name=eff_char,
            nodes=nodes_list,
            nodes_by_id=nodes_by_id,
            state_by_id=state_by_id,
            edges=edges_list,
            directed_adj=dict(directed_adj),
            undirected_adj=dict(undirected_adj),
            edge_lookup=edge_lookup,
            explicit_directed_edges=explicit_directed_edges,
            discovered_nodes=discovered_nodes,
            realm_id_by_node=realm_id_by_node,
            room_depth_by_id=room_depth_by_id,
            children_by_parent=dict(children_by_parent),
            props_ctx=props_ctx,
        )

    def _resolve_node_key(self, node_id: str) -> str:
        nid = str(node_id or "").strip()
        if not nid:
            return ""
        if nid in self.nodes_by_id:
            return nid
        from db.world import _LEGACY_NODE_ID_ALIASES, _SCHOOL_CLUB_NODE_ID_FALLBACKS

        alias = _LEGACY_NODE_ID_ALIASES.get(nid)
        if alias and alias in self.nodes_by_id:
            return alias
        for cand in _SCHOOL_CLUB_NODE_ID_FALLBACKS.get(nid.lower(), ()):
            if cand in self.nodes_by_id:
                return cand
        return ""

    def get_node(self, node_id: str) -> Optional[dict[str, Any]]:
        """Returns cached node dict matching `db.get_world_node` alias and fallback rules."""
        resolved = self._resolve_node_key(node_id)
        return dict(self.nodes_by_id[resolved]) if resolved else None

    def get_node_state(self, node_id: str) -> dict[str, Any]:
        """Returns parsed `state_json` dict for `node_id` from snapshot cache."""
        resolved = self._resolve_node_key(node_id)
        if not resolved:
            return {}
        return dict(self.state_by_id.get(resolved) or {})

    def get_edge(self, from_node_id: str, to_node_id: str) -> dict[str, Any]:
        """Returns cached edge dict matching `pathfinding.get_edge_between` semantics."""
        if not self.session_id or not from_node_id or not to_node_id:
            return {
                "from_node_id": from_node_id,
                "to_node_id": to_node_id,
                "travel_minutes": 2,
                "is_locked": 0,
                "edge_type": "hallway",
                "is_bidirectional": 1,
                "sound_transmission": "open",
                "has_sightline": 0,
            }
        src = self._resolve_node_key(from_node_id) or str(from_node_id)
        dst = self._resolve_node_key(to_node_id) or str(to_node_id)
        direct = self.edge_lookup.get((src, dst))
        if direct is None and (src != from_node_id or dst != to_node_id):
            direct = self.edge_lookup.get((from_node_id, to_node_id))
        if direct is not None:
            return dict(direct)
        from_node = self.nodes_by_id.get(src)
        to_node = self.nodes_by_id.get(dst)
        if from_node and to_node:
            if from_node.get("parent_id") == dst or to_node.get("parent_id") == src:
                return {
                    "from_node_id": from_node_id,
                    "to_node_id": to_node_id,
                    "travel_minutes": 1,
                    "is_locked": 0,
                    "edge_type": "internal",
                    "is_bidirectional": 1,
                    "sound_transmission": "open",
                    "has_sightline": 0,
                }
        return {
            "from_node_id": from_node_id,
            "to_node_id": to_node_id,
            "travel_minutes": 2,
            "is_locked": 0,
            "edge_type": "hallway",
            "is_bidirectional": 1,
            "sound_transmission": "open",
            "has_sightline": 0,
        }

    def get_one_hop_edges(self, node_id: str) -> list[dict[str, Any]]:
        """
        Returns deduplicated direct 1-hop neighbor edges for `node_id`, skipping self-loops,
        `REALM`/`ZONE` containers, and container `FACILITY` parent back-edges.
        """
        resolved = self._resolve_node_key(node_id) or str(node_id or "").strip()
        if not resolved:
            return []
        curr_node = self.nodes_by_id.get(resolved) or {}
        curr_parent = str(curr_node.get("parent_id") or "").strip()

        by_neighbor: dict[str, tuple[bool, dict[str, Any]]] = {}
        for raw_e in (self.directed_adj.get(resolved) or ()):
            if not isinstance(raw_e, dict):
                continue
            u = str(raw_e.get("from_node_id") or "")
            v = str(raw_e.get("to_node_id") or "")
            is_explicit_forward = (u == resolved)
            if u == resolved and v and v != resolved:
                nb_id = v
            elif v == resolved and u and u != resolved and int(raw_e.get("is_bidirectional", 1) or 0) != 0:
                nb_id = u
            else:
                continue

            nb_node = self.nodes_by_id.get(nb_id)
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
            ed_out["from_node_id"] = resolved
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

    def is_descendant_of(self, node_id: str, ancestor_id: str) -> bool:
        """In-memory descendant check matching `db.is_descendant_of` semantics."""
        if not node_id or not ancestor_id:
            return False
        if node_id == ancestor_id:
            return True
        from db.world import _LEGACY_NODE_ID_ALIASES

        if _LEGACY_NODE_ID_ALIASES.get(node_id) == ancestor_id or node_id == _LEGACY_NODE_ID_ALIASES.get(ancestor_id):
            return True
        anc_target = _LEGACY_NODE_ID_ALIASES.get(ancestor_id, ancestor_id)
        curr = self.get_node(node_id)
        visited: set[str] = set()
        while curr and curr.get("parent_id"):
            pid = str(curr["parent_id"])
            if pid in visited:
                break
            visited.add(pid)
            p_node = self.get_node(pid)
            if not p_node:
                break
            if str(p_node.get("node_id") or "") in (ancestor_id, anc_target):
                return True
            curr = p_node
        return False

    def get_path_adjacency(
        self,
        *,
        include_hidden: bool = False,
        allow_cross_realm: bool = False,
        extra_discovered: Optional[Set[str]] = None,
    ) -> dict[str, list[tuple[str, int]]]:
        """Returns cached weighted Dijkstra adjacency lists for pathfinding."""
        extra = frozenset(extra_discovered or ())
        key = (bool(include_hidden), bool(allow_cross_realm), extra)
        if key not in self._path_adj_cache:
            from mechanics.world.locations.pathfinding import _build_path_adjacency

            disc = self.discovered_nodes | set(extra)
            self._path_adj_cache[key] = _build_path_adjacency(
                self.nodes,
                self.nodes_by_id,
                self.edges,
                disc,
                include_hidden=include_hidden,
                allow_cross_realm=allow_cross_realm,
                realm_id_by_node=self.realm_id_by_node,
                room_depth_by_id=self.room_depth_by_id,
            )
        return self._path_adj_cache[key]

    def get_access_eval_context(self, *, session: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Lazily builds and caches `build_access_eval_context` using the already-loaded `nodes`."""
        if self._access_eval_ctx is None or (session is not None and not self._access_eval_ctx_has_session):
            from mechanics.world.locations.access_gate import build_access_eval_context

            self._access_eval_ctx = build_access_eval_context(
                self.session_id,
                scen_key=self.scenario_key,
                session=session,
                all_nodes=self.nodes,
            )
            self._access_eval_ctx_has_session = session is not None
        return self._access_eval_ctx

    def clear_volatile_caches(self) -> None:
        """Clears derived path/access caches when mid-turn DB state may have changed."""
        self._path_adj_cache.clear()
        self._access_eval_ctx = None
        self._access_eval_ctx_has_session = False

    def refresh_from_db(self) -> None:
        """Rebuilds topology and clears volatile caches after mid-turn node/edge mutations."""
        if not self.session_id:
            self.clear_volatile_caches()
            return
        rebuilt = type(self).build(self.session_id, self.scenario_key, self.char_name)
        self.nodes = rebuilt.nodes
        self.nodes_by_id = rebuilt.nodes_by_id
        self.state_by_id = rebuilt.state_by_id
        self.edges = rebuilt.edges
        self.directed_adj = rebuilt.directed_adj
        self.undirected_adj = rebuilt.undirected_adj
        self.edge_lookup = rebuilt.edge_lookup
        self.explicit_directed_edges = rebuilt.explicit_directed_edges
        self.discovered_nodes = rebuilt.discovered_nodes
        self.realm_id_by_node = rebuilt.realm_id_by_node
        self.room_depth_by_id = rebuilt.room_depth_by_id
        self.children_by_parent = rebuilt.children_by_parent
        self.props_ctx = rebuilt.props_ctx
        self.clear_volatile_caches()


def _derive_story_quest(all_quests: list[dict] | None) -> dict | None:
    """Derive the active Story Quest from already-hydrated quest dicts matching SQL ordering."""
    candidates = [
        q for q in (all_quests or [])
        if isinstance(q, dict)
        and (
            bool(q.get("is_story_quest"))
            or str(q.get("quest_type") or "").strip().lower() in ("story quest", "main quest")
        )
        and str(q.get("status") or "").strip().lower() == "active"
    ]
    if not candidates:
        return None
    candidates.sort(
        key=lambda q: (
            1 if (q.get("sub_objectives") or (q.get("sub_objectives_json") not in (None, "", "[]"))) else 0,
            float(q.get("updated_at") or 0.0),
        ),
        reverse=True,
    )
    return candidates[0]


@dataclass
class TurnClockStage:
    """Typed temporal and turn-counter state for a single turn execution."""

    target_turn: Optional[int] = None
    prev_turn_day: Optional[int] = None
    prev_turn_minute: Optional[int] = None
    staged_day: Optional[int] = None
    staged_minute: Optional[int] = None
    staged_time_slot: Optional[str] = None
    staged_time_op: Optional[dict[str, Any]] = None
    time_info: dict[str, Any] = field(default_factory=dict)
    sleep_info: Optional[dict[str, Any]] = None


@dataclass
class CombatStageState:
    """Typed combat pacing and preloaded equipment state for a turn."""

    last_combat_turn: Optional[int] = None
    last_combat_location: str = ""
    active_quest_encounter: Optional[dict[str, Any]] = None
    preloaded_equipment_by_uid: dict[int, dict[str, Any]] = field(default_factory=dict)
    combat_resolved: bool = False


@dataclass
class EpistemicAndWorldStage:
    """Typed world-events, quest progression, physical, and social staging state."""

    world_events_snapshot: dict[str, Any] = field(default_factory=dict)
    pre_turn_quest_res: Optional[dict[str, Any]] = None
    just_advanced_quest_ids: list[str] = field(default_factory=list)
    dealt_social_seeds: list[Any] = field(default_factory=list)
    joined_activity_node_id: str = ""
    physical_state: Optional[dict[str, Any]] = None
    active_commitments: list[dict[str, Any]] = field(default_factory=list)
    pre_turn_social_res: Optional[dict[str, Any]] = None
    last_prewarmed_chapter: Optional[int] = None
    staged_spatial_mutations: Optional[dict[str, Any]] = None
    staged_cast_state: Optional[dict[str, Any]] = None
    staged_folklore_ops: Optional[dict[str, Any]] = None
    staged_roster_ops: Optional[dict[str, Any]] = None
    staged_scene_residue: Optional[dict[str, Any]] = None
    completed_appointment_npc_ids: list[Any] = field(default_factory=list)


_NOTICE_LIST_FIELDS: tuple[tuple[str, str], ...] = (
    ("combat_log", "_combat_log"),
    ("completed_sub_quests", "_completed_sub_quests"),
    ("newly_discovered_factions", "_newly_discovered_factions"),
    ("quest_reward_notices", "_quest_reward_notices"),
    ("waypoint_notices", "_waypoint_notices"),
)

_NOTICE_SCALAR_FIELDS: tuple[tuple[str, str], ...] = (
    ("combat_resolved_notice", "_combat_resolved_notice"),
    ("enemy_attack_notice", "_enemy_attack_notice"),
    ("newly_discovered_clue", "_newly_discovered_clue"),
    ("party_defeated_notice", "_party_defeated_notice"),
    ("refractory_recovered_notice", "_refractory_recovered_notice"),
)


@dataclass
class TurnNotices:
    """Typed outward player/UI notices projected onto ``outcome`` for delivery adapters and tests."""

    combat_log: list[Any] = field(default_factory=list)
    combat_resolved_notice: Optional[str] = None
    completed_sub_quests: list[Any] = field(default_factory=list)
    enemy_attack_notice: Optional[str] = None
    newly_discovered_clue: Optional[Any] = None
    newly_discovered_factions: list[Any] = field(default_factory=list)
    party_defeated_notice: Optional[str] = None
    quest_reward_notices: list[Any] = field(default_factory=list)
    refractory_recovered_notice: Optional[str] = None
    waypoint_notices: list[Any] = field(default_factory=list)

    def sync_from_outcome(self, outcome: Optional[dict[str, Any]]) -> None:
        """Capture populated notice keys from ``outcome`` without erasing prior ctx notices."""
        if not isinstance(outcome, dict):
            return
        for attr, key in _NOTICE_LIST_FIELDS:
            val = outcome.get(key)
            if isinstance(val, list) and val:
                merged = list(getattr(self, attr) or [])
                for item in val:
                    if item not in merged:
                        merged.append(item)
                setattr(self, attr, merged)
        for attr, key in _NOTICE_SCALAR_FIELDS:
            val = outcome.get(key)
            if val is not None and val != "":
                setattr(self, attr, val)

    def apply_to_outcome(self, outcome: Optional[dict[str, Any]]) -> None:
        """Project non-empty notices onto ``outcome`` while merging reducer-set keys."""
        if not isinstance(outcome, dict):
            return
        self.sync_from_outcome(outcome)
        for attr, key in _NOTICE_LIST_FIELDS:
            val = getattr(self, attr)
            if val:
                outcome[key] = list(val)
        for attr, key in _NOTICE_SCALAR_FIELDS:
            val = getattr(self, attr)
            if val is not None and val != "":
                outcome[key] = val


def resolve_target_turn(
    ctx: Optional["TurnExecutionContext"],
    session: Optional[dict[str, Any]],
    outcome: Optional[dict[str, Any]] = None,
) -> int:
    """Resolve 1-based target turn from ``ctx`` first, falling back to outcome/session dicts."""
    if ctx is not None and ctx.clock.target_turn:
        return max(1, int(ctx.clock.target_turn))
    if isinstance(outcome, dict) and outcome.get("_target_turn"):
        return max(1, int(outcome["_target_turn"]))
    if isinstance(session, dict):
        bound_ctx = session.get("_ctx")
        if isinstance(bound_ctx, TurnExecutionContext) and bound_ctx.clock.target_turn:
            return max(1, int(bound_ctx.clock.target_turn))
        if session.get("_target_turn"):
            return max(1, int(session["_target_turn"]))
        tc = int(session.get("turn_count") or 0)
        hist_actions = sum(
            1 for item in (session.get("history") or [])
            if not (isinstance(item, dict) and item.get("type") == "scene")
        )
        return max(tc, hist_actions) + 1
    return 1


def resolve_pre_turn_quest_res(
    ctx: Optional["TurnExecutionContext"],
    session: Optional[dict[str, Any]],
    outcome: Optional[dict[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    """Resolve staged pre-turn quest results from ``ctx`` first, with outcome/session fallbacks."""
    if ctx is not None and isinstance(ctx.world_stage.pre_turn_quest_res, dict):
        return ctx.world_stage.pre_turn_quest_res
    if isinstance(outcome, dict):
        res = outcome.get("_pre_turn_quests") or outcome.get("_pre_turn_quest_res")
        if isinstance(res, dict):
            return res
    if isinstance(session, dict):
        bound_ctx = session.get("_ctx")
        if isinstance(bound_ctx, TurnExecutionContext) and isinstance(bound_ctx.world_stage.pre_turn_quest_res, dict):
            return bound_ctx.world_stage.pre_turn_quest_res
        res = session.get("_pre_turn_quest_res")
        if isinstance(res, dict):
            return res
    return None


class TurnExecutionContext:
    """
    Per-turn typed execution context, Unit-of-Work snapshot, and cache layer.
    Replaces ad-hoc ``session["_..."]`` / ``outcome["_..."]`` transient handoffs
    while keeping dictionary fallbacks for standalone unit-test callers.
    """

    def __init__(
        self,
        session_id: int,
        session: dict,
        party: list = None,
        actions: list = None,
        mp_already_spent: dict = None,
        *,
        clock: Optional[TurnClockStage] = None,
        combat: Optional[CombatStageState] = None,
        world_stage: Optional[EpistemicAndWorldStage] = None,
        notices: Optional[TurnNotices] = None,
    ):
        self.session_id = session_id
        self.session = session
        self.party = party or []
        self.actions = actions or []
        self.mp_already_spent = mp_already_spent or {}
        self._cache: dict[str, Any] = {}

        sess = session if isinstance(session, dict) else {}
        if clock is not None:
            self.clock = clock
        else:
            raw_tt = sess.get("_target_turn")
            self.clock = TurnClockStage(
                target_turn=int(raw_tt) if raw_tt else None,
                prev_turn_day=sess.get("_prev_turn_day"),
                prev_turn_minute=sess.get("_prev_turn_minute"),
                staged_day=None,
                staged_minute=None,
                staged_time_slot=None,
                staged_time_op=sess.get("_staged_time_op") if isinstance(sess.get("_staged_time_op"), dict) else None,
            )

        if combat is not None:
            self.combat = combat
        else:
            self.combat = CombatStageState(
                last_combat_turn=sess.get("_last_combat_turn"),
                last_combat_location=str(sess.get("_last_combat_location") or ""),
                active_quest_encounter=None,
                preloaded_equipment_by_uid=dict(sess.get("_preloaded_equipment_by_uid") or {}) if isinstance(sess.get("_preloaded_equipment_by_uid"), dict) else {},
            )

        if world_stage is not None:
            self.world_stage = world_stage
        else:
            self.world_stage = EpistemicAndWorldStage(
                world_events_snapshot=dict(sess.get("_world_events_snapshot") or {}) if isinstance(sess.get("_world_events_snapshot"), dict) else {},
                pre_turn_quest_res=sess.get("_pre_turn_quest_res") if isinstance(sess.get("_pre_turn_quest_res"), dict) else None,
                just_advanced_quest_ids=[],
                dealt_social_seeds=list(sess.get("_dealt_social_seeds") or []),
                joined_activity_node_id=str(sess.get("_joined_activity_node_id") or ""),
                physical_state=sess.get("_physical_state") if isinstance(sess.get("_physical_state"), dict) else None,
                pre_turn_social_res=sess.get("_pre_turn_social_res") if isinstance(sess.get("_pre_turn_social_res"), dict) else None,
                last_prewarmed_chapter=sess.get("_last_prewarmed_chapter"),
            )

        self.notices = notices or TurnNotices()
        self.phase_timings: dict[str, float] = {}

    def invalidate(self, key: str):
        """Invalidates a specific cached key if a mid-turn DB write occurs, cascading coupled keys."""
        self._cache.pop(key, None)
        if key in ("story_quest", "all_quests", "quests", "active_waypoints", "waypoints"):
            self._cache.pop("story_quest", None)
            self._cache.pop("all_quests", None)
            self._cache.pop("active_waypoints", None)
            sg = self._cache.get("spatial_graph")
            if isinstance(sg, SpatialGraphView):
                sg.clear_volatile_caches()
        elif key in ("spatial_graph", "world_nodes", "world_edges", "props_state", "realms"):
            self._cache.pop("spatial_graph", None)

    def hydrate_snapshot(self) -> "TurnExecutionContext":
        """Hydrate TurnExecutionContext DB caches in-place inside a single ReadUnitOfWork snapshot."""
        if not self.session_id:
            return self

        import game_engine
        from content import scenario_data

        scen_key_pre = str((self.session or {}).get("scenario") or "")
        lead_char_name = ""
        if self.party and isinstance(self.party[0], (tuple, list)) and self.party[0] and isinstance(self.party[0][0], dict):
            lead_char_name = str(self.party[0][0].get("name") or "")
        elif self.party and isinstance(self.party[0], dict):
            lead_char_name = str(self.party[0].get("name") or "")
        else:
            lead_char_name = str((self.session or {}).get("character_name") or "")

        def _hydrate_in_ro() -> bool:
            nonlocal scen_key_pre
            with db.ReadUnitOfWork():
                if not scen_key_pre:
                    s_pre = db.get_session_meta(self.session_id)
                    scen_key_pre = str((s_pre or {}).get("scenario") or "fantasy")
                if scenario_data.is_mechanic_enabled(scen_key_pre, "faction_reputation") and not db.get_factions(self.session_id):
                    return False
                _ctx_sess = self.session if isinstance(self.session, dict) and self.session.get("id") else None
                world_bundle = game_engine._load_known_world(
                    self.session_id,
                    seed_factions=False,
                    session=_ctx_sess,
                )
                self._cache["world_bundle"] = world_bundle
                self._cache["contacts"] = world_bundle.get("contacts") or []
                self._cache["factions"] = world_bundle.get("factions") or []
                self._cache["party_npcs"] = world_bundle.get("party_npcs") or []
                shared_sched_ctx: dict[str, Any] = {}
                all_quests = db.get_session_quests(self.session_id, preloaded_sched_ctx=shared_sched_ctx)
                self._cache["all_quests"] = all_quests
                self._cache["story_quest"] = _derive_story_quest(all_quests)
                self._cache["campaign_spine"] = db.get_campaign_spine(self.session_id)
                active_appts = db.get_active_rendezvous_appointments(self.session_id)
                self._cache["pending_appointments"] = [
                    a for a in active_appts
                    if str(a.get("status") or "pending").strip().lower() in ("pending", "approaching")
                ]
                self._cache["arrived_appointments"] = [
                    a for a in active_appts
                    if str(a.get("status") or "").strip().lower() in ("arrived", "in_progress")
                ]
                self._cache["active_waypoints"] = db.get_all_session_active_waypoints(
                    self.session_id, preloaded_sched_ctx=shared_sched_ctx
                )
                self._cache["school_directory_map"] = db.get_school_directory_batch(self.session_id)
                self._cache["epistemic_matrix"] = db.preload_epistemic_matrix(self.session_id) or {}
                self._cache["spatial_graph"] = SpatialGraphView.build(
                    self.session_id,
                    scenario_key=scen_key_pre,
                    char_name=lead_char_name,
                )

                present_names = [
                    n.get("name", "") if isinstance(n, dict) else str(n)
                    for n in ((self.session or {}).get("current_npcs") or [])
                    if n
                ]
                self.npc_memories_by_name(present_names, per_npc_limit=5)
                return True

        if not _hydrate_in_ro():
            from mechanics.social.factions.factions_engine import ensure_session_factions_seeded
            ensure_session_factions_seeded(self.session_id, scen_key_pre)
            _hydrate_in_ro()
        return self

    @property
    def spatial_graph(self) -> SpatialGraphView:
        if "spatial_graph" not in self._cache:
            scen_key = str((self.session or {}).get("scenario") or "")
            lead_char_name = ""
            if self.party and isinstance(self.party[0], (tuple, list)) and self.party[0] and isinstance(self.party[0][0], dict):
                lead_char_name = str(self.party[0][0].get("name") or "")
            elif self.party and isinstance(self.party[0], dict):
                lead_char_name = str(self.party[0].get("name") or "")
            else:
                lead_char_name = str((self.session or {}).get("character_name") or "")
            self._cache["spatial_graph"] = SpatialGraphView.build(
                self.session_id,
                scenario_key=scen_key,
                char_name=lead_char_name,
            )
        return self._cache["spatial_graph"]

    @classmethod
    def load_snapshot(
        cls,
        session_id: int,
        session: dict,
        party: list | None = None,
        actions: list | None = None,
        mp_already_spent: dict | None = None,
        *,
        clock: Optional[TurnClockStage] = None,
        combat: Optional[CombatStageState] = None,
        world_stage: Optional[EpistemicAndWorldStage] = None,
        notices: Optional[TurnNotices] = None,
    ) -> "TurnExecutionContext":
        """Instantiate and hydrate TurnExecutionContext inside a single ReadUnitOfWork snapshot (designed for `await db.adb(...)`)."""
        ctx = cls(
            session_id,
            session,
            party=party,
            actions=actions,
            mp_already_spent=mp_already_spent,
            clock=clock,
            combat=combat,
            world_stage=world_stage,
            notices=notices,
        )
        return ctx.hydrate_snapshot()

    @property
    def world_bundle(self) -> dict:
        if "world_bundle" not in self._cache:
            import game_engine
            self._cache["world_bundle"] = game_engine._load_known_world(self.session_id)
        return self._cache["world_bundle"]

    @property
    def school_directory_map(self) -> dict[str, dict]:
        if "school_directory_map" not in self._cache:
            self._cache["school_directory_map"] = db.get_school_directory_batch(self.session_id)
        return self._cache["school_directory_map"]

    def npc_memories_by_name(self, npc_names: list[str] | None = None, per_npc_limit: int = 5) -> dict[str, list[dict]]:
        mem_map: dict[str, list[dict]] = self._cache.setdefault("npc_memories_map", {})
        fetched: set[str] = self._cache.setdefault("npc_memories_fetched", set())
        clean_missing = [
            str(n).strip()
            for n in (npc_names or [])
            if n and str(n).strip() and str(n).strip().lower() not in fetched
        ]
        if clean_missing and self.session_id:
            batch = db.get_npc_memories_batch(self.session_id, clean_missing, per_npc_limit=per_npc_limit)
            for nm in clean_missing:
                key = nm.lower()
                fetched.add(key)
                mem_map[key] = batch.get(key, [])
        return mem_map

    # --- DB Caches ---

    @property
    def contacts(self) -> list[dict]:
        if "contacts" not in self._cache:
            self._cache["contacts"] = db.get_contacts(self.session_id)
        return self._cache["contacts"]

    @property
    def party_npcs(self) -> list[dict]:
        if "party_npcs" not in self._cache:
            self._cache["party_npcs"] = db.get_session_party_npcs(self.session_id)
        return self._cache["party_npcs"]

    @property
    def all_quests(self) -> list[dict]:
        if "all_quests" not in self._cache:
            self._cache["all_quests"] = db.get_session_quests(self.session_id)
        return self._cache["all_quests"]

    @property
    def active_quests(self) -> list[dict]:
        return [q for q in self.all_quests if str(q.get("status", "")).lower() == "active" and str(q.get("quest_type", "")).lower() != "bounty"]

    @property
    def active_bounties(self) -> list[dict]:
        return [q for q in self.all_quests if str(q.get("status", "")).lower() == "active" and str(q.get("quest_type", "")).lower() == "bounty"]

    @property
    def story_quest(self) -> dict | None:
        if "story_quest" not in self._cache:
            if "all_quests" in self._cache:
                self._cache["story_quest"] = _derive_story_quest(self._cache["all_quests"])
            else:
                self._cache["story_quest"] = db.get_active_story_quest(self.session_id)
        return self._cache["story_quest"]

    @property
    def epistemic_matrix(self) -> dict:
        if "epistemic_matrix" not in self._cache:
            self._cache["epistemic_matrix"] = db.preload_epistemic_matrix(self.session_id) or {}
        return self._cache["epistemic_matrix"]

    @property
    def all_appointments(self) -> list[dict]:
        return self.pending_appointments + self.arrived_appointments

    @property
    def pending_appointments(self) -> list[dict]:
        if "pending_appointments" not in self._cache:
            self._cache["pending_appointments"] = db.get_phone_appointments(self.session_id, status="pending")
        return self._cache["pending_appointments"]

    @property
    def arrived_appointments(self) -> list[dict]:
        if "arrived_appointments" not in self._cache:
            self._cache["arrived_appointments"] = db.get_phone_appointments(self.session_id, status="arrived")
        return self._cache["arrived_appointments"]

    @property
    def active_waypoints(self) -> list[dict]:
        if "active_waypoints" not in self._cache:
            self._cache["active_waypoints"] = db.get_all_session_active_waypoints(self.session_id)
        return self._cache["active_waypoints"]

    @property
    def factions(self) -> list[dict]:
        if "factions" not in self._cache:
            self._cache["factions"] = db.get_factions(self.session_id)
        return self._cache["factions"]

    # --- Intent Caching ---

    def get_parsed_intent(self, action_text: str):
        """Parses the action intent once and caches the result."""
        cache_key = f"intent_{action_text}"
        if cache_key not in self._cache:
            self._cache[cache_key] = classify_action_intent(action_text)
        return self._cache[cache_key]

    # --- Canonical Mutators ---

    def set_dialogue_partners(self, names: list[str]):
        """
        Safely sets the dialogue partners, ensuring both the string fallback
        and the list keys are perfectly synchronized.
        """
        if not names:
            self.session["dialogue_partners"] = []
            self.session["dialogue_partner"] = ""
        else:
            # Deduplicate while preserving order
            seen = set()
            deduped = [n for n in names if not (n in seen or seen.add(n))]
            self.session["dialogue_partners"] = deduped
            self.session["dialogue_partner"] = deduped[0]

    def add_active_enemy(self, enemy_dict: dict):
        """Adds an enemy to the nearby_enemies list safely."""
        enemies = self.session.get("nearby_enemies")
        if enemies is None:
            enemies = []
        elif isinstance(enemies, str):
            try:
                enemies = json.loads(enemies)
            except Exception:
                enemies = []
        
        # Ensure we're working with a list
        if not isinstance(enemies, list):
            enemies = []
            
        enemies.append(enemy_dict)
        self.session["nearby_enemies"] = enemies

    def clear_active_enemies(self):
        """Clears all active enemies."""
        self.session["nearby_enemies"] = []


TurnContext = TurnExecutionContext
