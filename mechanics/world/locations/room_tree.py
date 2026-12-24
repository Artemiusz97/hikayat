from __future__ import annotations

"""Recursive room-tree helpers and bounded discreet-alcove creation (depth <= 3 below FACILITY)."""

from collections import defaultdict, deque
import json
import re
from typing import Any, Mapping, Optional, Sequence

import db

from .seeds import _slugify, get_room_contextual_props

MAX_ROOM_TREE_DEPTH: int = 3
MAX_DYNAMIC_ALCOVES_PER_ROOM: int = 2
VALID_SPACE_ROLES: frozenset[str] = frozenset({"room", "unit", "wing", "alcove"})
CONTAINER_SPACE_ROLES: frozenset[str] = frozenset({"unit", "wing"})

_PORTAL_OR_STAIR_RE = re.compile(
    r"\b(door|doors|doorway|gate|gates|entrance|entryway|exit|portal|threshold|archway|turnstile|turnstiles|stair|stairs|stairwell|staircase)\b",
    re.IGNORECASE,
)

_OPERATING_THEATER_RE = re.compile(
    r"\b(operating theat(?:er|re)|operating room|surgery|surgical suite|or-\d+)\b",
    re.IGNORECASE,
)
_COMBAT_ARENA_RE = re.compile(
    r"\b(combat arena|arena|duel pit|fighting pit|sparring ring|colosseum|battlefield)\b",
    re.IGNORECASE,
)
_CLASSROOM_RE = re.compile(r"\b(classroom|homeroom|lecture hall)\b", re.IGNORECASE)
_SHRINE_RE = re.compile(r"\b(shrine|sanctuary|temple|altar|chapel)\b", re.IGNORECASE)
_RITE_WORD_RE = re.compile(r"\b(rite|rites|ritual|ceremony|service|worship)\b", re.IGNORECASE)

_SPATIAL_NOUNS: frozenset[str] = frozenset({
    "booth", "booths", "nook", "alcove", "corner", "stacks", "patio", "balcony",
    "landing", "gallery", "thicket", "clearing", "recess", "terrace", "veranda",
    "arbor", "grove", "hollow", "cubby", "mezzanine", "cloister", "bay",
    "grotto", "glade", "partition", "bower", "solarium",
})
_FURNITURE_NOUNS: frozenset[str] = frozenset({
    "desk", "desks", "chair", "chairs", "stool", "stools", "table", "tables",
    "bed", "beds", "counter", "counters", "locker", "lockers", "bench", "benches",
    "sofa", "couch", "dresser", "cabinet", "wardrobe", "bookshelf", "bedframe",
    "nightstand", "footstool", "mattress", "barstool", "podium", "lectern",
    "whiteboard", "chalkboard",
})
_FILLER_TOKENS: frozenset[str] = frozenset({
    "a", "an", "the", "of", "in", "on", "at", "by", "to", "for", "near", "under",
    "beside", "behind", "old", "new", "small", "big", "empty", "quiet", "wood",
    "wooden", "metal", "iron", "steel", "plastic", "front", "back", "side", "rear",
})
_FALLBACK_NON_PORTAL_PROPS: tuple[str, ...] = (
    "Shadowed Wall",
    "Low Seating",
    "Ambient Fixtures",
    "Tucked Side Partition",
)
_UNIT_REVEAL_BOOL_FLAGS: tuple[str, ...] = (
    "discovered",
    "visited",
    "is_player_owned",
    "player_owned",
    "owned_by_player",
    "player_has_spare_key",
    "spare_key_granted",
    "has_spare_key",
    "unlocked_permanent",
    "is_unlocked",
    "unlocked",
    "invited",
    "npc_invited",
    "player_invited",
)


def _parse_state_json(node: Mapping[str, Any] | None) -> dict[str, Any]:
    """Safely decodes world_nodes.state_json into a plain dict."""
    if not isinstance(node, Mapping):
        return {}
    raw = node.get("state_json")
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            return dict(parsed) if isinstance(parsed, Mapping) else {}
        except (TypeError, ValueError):
            return {}
    return {}


def _filter_portal_props(
    props: Sequence[str],
    *,
    fallbacks: Sequence[str] = _FALLBACK_NON_PORTAL_PROPS,
    minimum: int = 2,
) -> list[str]:
    """Removes portal/door/gate/stair nouns from generated room props and pads cleanly."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in props:
        text = str(raw or "").strip()
        if not text or _PORTAL_OR_STAIR_RE.search(text):
            continue
        low = text.lower()
        if low in seen:
            continue
        seen.add(low)
        cleaned.append(text)
    if len(cleaned) < minimum:
        for fb in fallbacks:
            if _PORTAL_OR_STAIR_RE.search(fb):
                continue
            low = fb.lower()
            if low in seen:
                continue
            seen.add(low)
            cleaned.append(fb)
            if len(cleaned) >= max(minimum, 3):
                break
    return cleaned


def _get_node_type(node: Mapping[str, Any] | None) -> str:
    if not isinstance(node, Mapping):
        return ""
    return str(node.get("node_type") or "").strip().upper()


def _is_entrance_flag(node: Mapping[str, Any]) -> bool:
    if node.get("is_entrance"):
        return True
    state = _parse_state_json(node)
    return bool(state.get("is_entrance"))


def get_node_space_role(node: Mapping[str, Any] | None) -> str:
    """Returns canonical ROOM space_role ('room'|'unit'|'wing'|'alcove'); non-ROOM nodes yield 'room'."""
    if not isinstance(node, Mapping):
        return "room"
    n_type = _get_node_type(node)
    if n_type and n_type != "ROOM":
        return "room"
    raw_role = str(node.get("space_role") or "").strip().lower()
    if raw_role in VALID_SPACE_ROLES:
        return raw_role
    state_role = str(_parse_state_json(node).get("space_role") or "").strip().lower()
    if state_role in VALID_SPACE_ROLES:
        return state_role
    return "room"


def get_room_chain_in_memory(
    node_id: str,
    nodes_by_id: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Returns top-down list of ROOM dicts from depth-1 ROOM down to node_id (cycle-safe)."""
    nid = str(node_id or "").strip()
    if not nid or not isinstance(nodes_by_id, Mapping):
        return []
    curr = nodes_by_id.get(nid)
    if not isinstance(curr, Mapping) or _get_node_type(curr) != "ROOM":
        return []
    chain: list[dict[str, Any]] = [dict(curr)]
    visited: set[str] = {nid}
    while curr:
        pid = str(curr.get("parent_id") or "").strip()
        if not pid or pid in visited:
            break
        p_node = nodes_by_id.get(pid)
        if not isinstance(p_node, Mapping) or _get_node_type(p_node) != "ROOM":
            break
        visited.add(pid)
        chain.append(dict(p_node))
        curr = p_node
    chain.reverse()
    return chain


def get_owning_facility_in_memory(
    node_id: str,
    nodes_by_id: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    """Walks parent_id upward (including self, cycle-safe) and returns the owning FACILITY node."""
    nid = str(node_id or "").strip()
    if not nid or not isinstance(nodes_by_id, Mapping):
        return None
    visited: set[str] = set()
    cur_id = nid
    while cur_id and cur_id not in visited:
        visited.add(cur_id)
        node = nodes_by_id.get(cur_id)
        if not isinstance(node, Mapping):
            break
        if _get_node_type(node) == "FACILITY":
            return dict(node)
        cur_id = str(node.get("parent_id") or "").strip()
    return None


def get_owning_unit_in_memory(
    node_id: str,
    nodes_by_id: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    """Returns the nearest ROOM ancestor (or self) whose space_role is in CONTAINER_SPACE_ROLES."""
    nid = str(node_id or "").strip()
    if not nid or not isinstance(nodes_by_id, Mapping):
        return None
    visited: set[str] = set()
    cur_id = nid
    while cur_id and cur_id not in visited:
        visited.add(cur_id)
        node = nodes_by_id.get(cur_id)
        if not isinstance(node, Mapping) or _get_node_type(node) != "ROOM":
            break
        if get_node_space_role(node) in CONTAINER_SPACE_ROLES:
            return dict(node)
        cur_id = str(node.get("parent_id") or "").strip()
    return None


def get_room_depth_below_facility_in_memory(
    node_id: str,
    nodes_by_id: Mapping[str, Any],
) -> int:
    """Returns 0 for FACILITY/above/missing, 1 for depth-1 ROOM, and 2-3 for nested rooms/alcoves."""
    return len(get_room_chain_in_memory(node_id, nodes_by_id))


def get_children_in_memory(
    parent_id: str,
    nodes_by_id: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Returns direct child nodes of parent_id from an in-memory nodes_by_id mapping."""
    pid = str(parent_id or "").strip()
    if not pid or not isinstance(nodes_by_id, Mapping):
        return []
    children: list[dict[str, Any]] = []
    for node in nodes_by_id.values():
        if not isinstance(node, Mapping):
            continue
        nid = str(node.get("node_id") or "").strip()
        if not nid or nid == pid:
            continue
        if str(node.get("parent_id") or "").strip() == pid:
            children.append(dict(node))
    return children


def get_descendants_in_memory(
    root_id: str,
    nodes_by_id: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """BFS returns all descendants of root_id in memory with cycle protection (excludes root_id)."""
    rid = str(root_id or "").strip()
    if not rid or not isinstance(nodes_by_id, Mapping) or rid not in nodes_by_id:
        return []
    children_by_parent: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for node in nodes_by_id.values():
        if not isinstance(node, Mapping):
            continue
        pid = str(node.get("parent_id") or "").strip()
        if pid:
            children_by_parent[pid].append(dict(node))
    result: list[dict[str, Any]] = []
    visited: set[str] = {rid}
    queue: deque[str] = deque([rid])
    while queue:
        cur_id = queue.popleft()
        for child in children_by_parent.get(cur_id, ()):
            c_id = str(child.get("node_id") or "").strip()
            if not c_id or c_id in visited:
                continue
            visited.add(c_id)
            result.append(child)
            queue.append(c_id)
    return result


def resolve_landing_node_id(
    node_id: str,
    nodes_by_id: Mapping[str, Any],
) -> str:
    """Resolves a container ('unit'|'wing') to its entrance child room; regular rooms return self."""
    nid = str(node_id or "").strip()
    if not nid or not isinstance(nodes_by_id, Mapping):
        return nid
    visited: set[str] = set()
    cur_id = nid
    while cur_id and cur_id not in visited:
        visited.add(cur_id)
        node = nodes_by_id.get(cur_id)
        if not isinstance(node, Mapping):
            return cur_id
        if get_node_space_role(node) not in CONTAINER_SPACE_ROLES:
            return cur_id
        room_children = [
            c for c in get_children_in_memory(cur_id, nodes_by_id)
            if _get_node_type(c) == "ROOM"
        ]
        if not room_children:
            return cur_id
        non_alcoves = [c for c in room_children if get_node_space_role(c) != "alcove"]
        ent_non_alcoves = [c for c in non_alcoves if _is_entrance_flag(c)]
        if ent_non_alcoves:
            next_id = str(ent_non_alcoves[0].get("node_id") or "").strip()
        elif non_alcoves:
            next_id = str(non_alcoves[0].get("node_id") or "").strip()
        else:
            return cur_id
        if not next_id or next_id == cur_id:
            return cur_id
        cur_id = next_id
    return cur_id


def _extract_owned_ids(raw_props: Any) -> set[str]:
    owned: set[str] = set()
    if not raw_props:
        return owned
    for item in raw_props:
        if isinstance(item, str) and item.strip():
            owned.add(item.strip())
        elif isinstance(item, Mapping):
            for key in ("facility_node_id", "node_id", "unit_node_id"):
                val = str(item.get(key) or "").strip()
                if val:
                    owned.add(val)
    return owned


def is_suite_paid_grace_valid(
    unit_state: Mapping[str, Any],
    current_day: int,
    current_minute: int | None,
) -> bool:
    """True when a Love Hotel suite payment covers current_day or morning checkout (< 12:00 PM on day + 1)."""
    if not isinstance(unit_state, Mapping):
        return False
    try:
        suite_paid_day = int(unit_state.get("suite_paid_day") or 0)
    except (TypeError, ValueError):
        suite_paid_day = 0
    if suite_paid_day <= 0:
        return False
    try:
        cur_d = max(1, int(current_day or 1))
    except (TypeError, ValueError):
        cur_d = 1
    if suite_paid_day >= cur_d:
        return True
    if current_minute is None:
        return False
    try:
        safe_min = int(current_minute) % 1440
    except (TypeError, ValueError):
        return False
    return suite_paid_day + 1 == cur_d and safe_min < 720


def is_unit_interior_hidden(
    unit_node: Mapping[str, Any],
    nodes_by_id: Mapping[str, Any],
    *,
    eval_ctx: Mapping[str, Any] | None = None,
    player_properties: Sequence[Any] | None = None,
    visited_nodes: set[str] | frozenset[str] | None = None,
    unlocked_nodes: set[str] | frozenset[str] | None = None,
    spare_key_units: set[str] | frozenset[str] | None = None,
) -> bool:
    """
    Returns True when a private 'unit'|'wing' container's interior remains behind fog-of-war.
    Checks access_tier, world_nodes.privacy_level, and state_json.privacy_level independently
    to match Task 1's db/world/world_repo.py:_is_unit_interior_hidden_local().
    """
    if not isinstance(unit_node, Mapping):
        return False
    if get_node_space_role(unit_node) not in CONTAINER_SPACE_ROLES:
        return False
    unit_state = _parse_state_json(unit_node)
    access_tier = str(unit_node.get("access_tier") or "").strip().lower()
    col_priv = str(unit_node.get("privacy_level") or "").strip().lower()
    state_priv = str(unit_state.get("privacy_level") or "").strip().lower()
    if access_tier != "private" and col_priv != "private" and state_priv != "private":
        return False

    unit_id = str(unit_node.get("node_id") or "").strip()
    if not unit_id:
        return False

    ctx = eval_ctx if isinstance(eval_ctx, Mapping) else {}
    ctx_sess = ctx.get("session") if isinstance(ctx.get("session"), Mapping) else {}

    eff_props = player_properties if player_properties is not None else ctx.get("player_properties")
    if unit_id in _extract_owned_ids(eff_props):
        return False

    eff_spare = spare_key_units if spare_key_units is not None else ctx.get("spare_key_units")
    if eff_spare and unit_id in eff_spare:
        return False

    eff_unlocked = unlocked_nodes if unlocked_nodes is not None else ctx.get("unlocked_nodes")
    if eff_unlocked and unit_id in eff_unlocked:
        return False

    desc_ids = {
        str(d.get("node_id") or "").strip()
        for d in get_descendants_in_memory(unit_id, nodes_by_id)
        if str(d.get("node_id") or "").strip()
    }

    is_rental_suite = (
        unit_id.lower() in ("sub_love_hotel_mirrored", "sub_love_hotel_jacuzzi")
        or bool(unit_state.get("suite_fee"))
    )
    eff_visited = visited_nodes if visited_nodes is not None else ctx.get("visited_nodes")
    if not is_rental_suite and eff_visited and (unit_id in eff_visited or bool(desc_ids & set(eff_visited))):
        return False

    current_node_id = str(
        ctx.get("current_node_id") or ctx_sess.get("current_node_id") or ""
    ).strip()
    if current_node_id and (current_node_id == unit_id or current_node_id in desc_ids):
        return False

    for flag in _UNIT_REVEAL_BOOL_FLAGS:
        if is_rental_suite and flag in ("discovered", "visited"):
            continue
        if unit_state.get(flag) is True:
            return False

    raw_day = ctx.get("current_day") if ctx.get("current_day") is not None else ctx_sess.get("current_day")
    raw_min = ctx.get("current_minute") if ctx.get("current_minute") is not None else ctx_sess.get("current_minute")
    try:
        current_day = max(1, int(raw_day or 1))
    except (TypeError, ValueError):
        current_day = 1
    try:
        unlocked_until = int(unit_state.get("unlocked_until_day") or 0)
    except (TypeError, ValueError):
        unlocked_until = 0
    if unlocked_until > 0 and unlocked_until >= current_day:
        return False
    if is_suite_paid_grace_valid(unit_state, current_day, raw_min):
        return False

    return True


def _is_parent_venue_denied_for_alcove(
    parent: Mapping[str, Any],
    parent_state: Mapping[str, Any],
    session_id: int,
) -> bool:
    if parent_state.get("is_discreet_denied") is True or parent_state.get("allow_alcoves") is False:
        return True
    col_priv = str(parent.get("privacy_level") or "").strip().lower()
    state_priv = str(parent_state.get("privacy_level") or "").strip().lower()
    access_tier = str(parent.get("access_tier") or "").strip().lower()
    if col_priv == "private" or state_priv == "private" or access_tier == "private":
        return True
    if bool(parent_state.get("is_private_intimate")):
        return True

    name_low = str(parent.get("name") or "").strip().lower()
    if _OPERATING_THEATER_RE.search(name_low) or _COMBAT_ARENA_RE.search(name_low):
        return True

    if (
        parent_state.get("rites_active") is True
        or parent_state.get("active_rite") is True
        or parent_state.get("ritual_active") is True
        or parent_state.get("ceremony_active") is True
        or parent_state.get("in_ritual") is True
    ):
        return True
    if _SHRINE_RE.search(name_low) and _RITE_WORD_RE.search(name_low):
        return True

    if (
        parent_state.get("class_active") is True
        or parent_state.get("class_in_session") is True
        or parent_state.get("active_class") is True
        or parent_state.get("is_active_classroom") is True
    ):
        return True
    if _CLASSROOM_RE.search(name_low):
        if "active classroom" in name_low:
            return True
        if (
            parent_state.get("class_active") is False
            or parent_state.get("class_in_session") is False
            or parent_state.get("after_hours") is True
        ):
            return False
        sess = db.get_session(session_id) if session_id else None
        if isinstance(sess, Mapping):
            try:
                cur_day = int(sess.get("current_day") or 1)
                cur_min = int(sess.get("current_minute") or 0)
            except (TypeError, ValueError):
                return False
            is_weekday = (cur_day % 7) not in (6, 0)
            if is_weekday and 480 <= cur_min < 930:
                return True
    return False


def synthesize_alcove_fallback_name(parent_name: str) -> str:
    low = str(parent_name or "").strip().lower()
    if any(k in low for k in ("library", "archive", "reading")):
        return "Quiet Rear Stacks"
    if any(k in low for k in ("cafe", "café", "coffee", "canteen", "dining", "tavern", "pub", "bar", "bakery", "tea")):
        return "Curtained Corner Booth"
    if any(k in low for k in ("park", "garden", "courtyard", "plaza")):
        return "Shaded Garden Nook"
    if any(k in low for k in ("hallway", "corridor", "lobby", "foyer")):
        return "Quiet Side Alcove"
    return "Screened Corner Nook"


_synthesize_alcove_fallback_name = synthesize_alcove_fallback_name


def get_dynamic_alcove_eligibility(
    session_id: int,
    parent_room_id: str,
    *,
    nodes_by_id: Mapping[str, Any] | None = None,
    parent_node: Mapping[str, Any] | None = None,
) -> tuple[bool, str]:
    """Validates whether parent_room_id can spawn a new bounded dynamic discreet alcove."""
    pid = str(parent_room_id or "").strip()
    if not session_id or not pid:
        return False, "missing_parent"
    if isinstance(nodes_by_id, Mapping) and nodes_by_id:
        lookup_by_id: Mapping[str, Any] = nodes_by_id
    else:
        all_nodes = db.get_session_world_nodes(session_id) or []
        lookup_by_id = {
            str(n.get("node_id") or ""): n
            for n in all_nodes
            if isinstance(n, Mapping) and str(n.get("node_id") or "")
        }
    parent = parent_node if isinstance(parent_node, Mapping) else lookup_by_id.get(pid)
    if not isinstance(parent, Mapping) or _get_node_type(parent) != "ROOM":
        return False, "not_a_room"
    parent_role = get_node_space_role(parent)
    if parent_role == "alcove":
        return False, "parent_is_alcove"
    if parent_role in CONTAINER_SPACE_ROLES:
        return False, "parent_is_container"
    if get_room_depth_below_facility_in_memory(pid, lookup_by_id) + 1 > MAX_ROOM_TREE_DEPTH:
        return False, "max_depth"
    parent_state = _parse_state_json(parent)
    if _is_parent_venue_denied_for_alcove(parent, parent_state, session_id):
        return False, "venue_denied"
    dyn_count = sum(
        1 for c in get_children_in_memory(pid, lookup_by_id)
        if _get_node_type(c) == "ROOM"
        and get_node_space_role(c) == "alcove"
        and int(c.get("is_dynamic") or 0) == 1
    )
    if dyn_count >= MAX_DYNAMIC_ALCOVES_PER_ROOM:
        return False, "alcove_cap_reached"
    return True, "eligible"


def _resolve_alcove_name(raw_name: str, parent_name: str) -> Optional[str]:
    """
    Validates requested alcove name against bare furniture nouns and spatial phrasing.
    Returns None for furniture-only names, clean spatial phrase if present, or a deterministic
    venue-archetype fallback name when generic non-furniture phrasing lacks a clean spatial name.
    """
    cleaned = re.sub(r"\s+", " ", str(raw_name or "").strip(" .,!?;:\"'"))
    if not cleaned:
        return _synthesize_alcove_fallback_name(parent_name)
    tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9']+", cleaned)]
    if not tokens:
        return _synthesize_alcove_fallback_name(parent_name)

    has_spatial = any(t in _SPATIAL_NOUNS for t in tokens)
    has_furniture = any(t in _FURNITURE_NOUNS for t in tokens)
    non_filler = [t for t in tokens if t not in _FILLER_TOKENS]

    # Reject furniture-only phrases (including "behind the desk", "wooden desk", "the locker")
    if has_furniture and not has_spatial:
        return None

    if has_spatial:
        return cleaned.title() if cleaned.islower() else cleaned

    if tokens[0] == "behind" and non_filler and not all(t in _FURNITURE_NOUNS for t in non_filler):
        return cleaned.title() if cleaned.islower() else cleaned

    return _synthesize_alcove_fallback_name(parent_name)


def create_dynamic_discreet_alcove(
    session_id: int,
    parent_room_id: str,
    name: str,
    *,
    turn_number: int,
    sound_transmission: str = "muffled",
    sensory: str = "",
    props: list[str] | None = None,
    graph_view: Any = None,
) -> Optional[dict[str, Any]]:
    """
    Creates a bounded unenclosed discreet alcove child under parent_room_id.
    Enforces MAX_ROOM_TREE_DEPTH, non-alcove/non-container parent rules, venue denylist,
    furniture-noun rejection, MAX_DYNAMIC_ALCOVES_PER_ROOM cap, portal-free generated props,
    and bidirectional 1m alcove_threshold edge with has_sightline=0.
    """
    pid = str(parent_room_id or "").strip()
    if not session_id or not pid:
        return None

    all_nodes = db.get_session_world_nodes(session_id) or []
    db_nodes_by_id = {
        str(n.get("node_id") or ""): n
        for n in all_nodes
        if isinstance(n, Mapping) and str(n.get("node_id") or "")
    }
    lookup_by_id: Mapping[str, Any] = db_nodes_by_id
    if not lookup_by_id and graph_view is not None:
        gv_map = getattr(graph_view, "nodes_by_id", None)
        if isinstance(gv_map, Mapping):
            lookup_by_id = gv_map

    parent = lookup_by_id.get(pid)
    if not isinstance(parent, Mapping) or _get_node_type(parent) != "ROOM":
        return None

    parent_role = get_node_space_role(parent)
    if parent_role == "alcove" or parent_role in CONTAINER_SPACE_ROLES:
        return None

    if get_room_depth_below_facility_in_memory(pid, lookup_by_id) + 1 > MAX_ROOM_TREE_DEPTH:
        return None

    parent_state = _parse_state_json(parent)
    if _is_parent_venue_denied_for_alcove(parent, parent_state, session_id):
        return None

    parent_name = str(parent.get("name") or "")
    clean_name = _resolve_alcove_name(name, parent_name)
    if clean_name is None:
        return None

    slug = (_slugify(clean_name) or "alcove")[:32].strip("_") or "alcove"
    alcove_id = f"{pid}__alc_{slug}"

    existing_dynamic_alcoves = sorted(
        (
            c for c in get_children_in_memory(pid, db_nodes_by_id)
            if _get_node_type(c) == "ROOM"
            and get_node_space_role(c) == "alcove"
            and int(c.get("is_dynamic") or 0) == 1
        ),
        key=lambda c: (int(c.get("created_turn") or 0), str(c.get("node_id") or "")),
    )
    for ex in existing_dynamic_alcoves:
        if str(ex.get("node_id") or "") == alcove_id or str(ex.get("name") or "").strip().lower() == clean_name.lower():
            return dict(ex)
    if len(existing_dynamic_alcoves) >= MAX_DYNAMIC_ALCOVES_PER_ROOM:
        return dict(existing_dynamic_alcoves[0])

    eff_sound = "open" if str(sound_transmission or "").strip().lower() == "open" else "muffled"
    if props:
        resolved_props = [str(p).strip() for p in props if str(p or "").strip()]
    else:
        resolved_props = _filter_portal_props(get_room_contextual_props(clean_name, parent_name))

    eff_turn = int(turn_number or 0)
    atmosphere = str(sensory or "").strip() or (
        f"A discreet, tucked-away corner off {parent_name or 'the main space'}."
    )
    state_payload: dict[str, Any] = {
        "is_discreet": True,
        "privacy_level": "semi_private",
        "sound_transmission": eff_sound,
        "props": resolved_props,
        "sensory": str(sensory or "").strip(),
        "space_role": "alcove",
    }

    with db.UnitOfWork():
        db.save_world_node(
            session_id=session_id,
            node_id=alcove_id,
            parent_id=pid,
            name=clean_name,
            node_type="ROOM",
            category=str(parent.get("category") or "public"),
            privacy_level="semi_private",
            is_enclosed=0,
            is_transit_hub=0,
            access_tier=str(parent.get("access_tier") or "open"),
            curfew_start_min=parent.get("curfew_start_min"),
            curfew_end_min=parent.get("curfew_end_min"),
            atmosphere=atmosphere,
            is_dynamic=1,
            state_json=state_payload,
            space_role="alcove",
            created_turn=eff_turn,
        )
        db.save_world_edge(
            session_id=session_id,
            from_node_id=pid,
            to_node_id=alcove_id,
            travel_minutes=1,
            edge_type="alcove_threshold",
            is_bidirectional=1,
            sound_transmission=eff_sound,
            has_sightline=0,
        )
        db.invalidate_uow_cache()

    saved = db.get_world_node(session_id, alcove_id)
    if saved:
        return dict(saved)
    return {
        "session_id": session_id,
        "node_id": alcove_id,
        "parent_id": pid,
        "name": clean_name,
        "node_type": "ROOM",
        "category": str(parent.get("category") or "public"),
        "privacy_level": "semi_private",
        "is_enclosed": 0,
        "access_tier": str(parent.get("access_tier") or "open"),
        "atmosphere": atmosphere,
        "is_dynamic": 1,
        "space_role": "alcove",
        "created_turn": eff_turn,
        "state_json": json.dumps(state_payload),
    }


__all__ = [
    "MAX_ROOM_TREE_DEPTH",
    "MAX_DYNAMIC_ALCOVES_PER_ROOM",
    "VALID_SPACE_ROLES",
    "CONTAINER_SPACE_ROLES",
    "get_node_space_role",
    "get_room_chain_in_memory",
    "get_owning_facility_in_memory",
    "get_owning_unit_in_memory",
    "get_room_depth_below_facility_in_memory",
    "get_children_in_memory",
    "get_descendants_in_memory",
    "resolve_landing_node_id",
    "is_suite_paid_grace_valid",
    "is_unit_interior_hidden",
    "synthesize_alcove_fallback_name",
    "get_dynamic_alcove_eligibility",
    "create_dynamic_discreet_alcove",
]
