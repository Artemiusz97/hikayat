"""2-node Velvet Lounge & Private Alcove venue management and ambient bystanders for Room of Desires."""
from __future__ import annotations

import copy
import json
from typing import Any

import db
from mechanics.characters.physical_state import materialize_session_physical_state

from .constants import (
    DESIRE_ROOM_ALCOVE_NODE_ID,
    DESIRE_ROOM_LOUNGE_NODE_ID,
    DESIRE_ROOM_REALM_ID,
    DESIRE_ROOM_THEMES,
    resolve_desire_room_display_name,
)


def is_desire_room_bystander(npc: Any) -> bool:
    """Return True if `npc` represents a non-participating ambient Velvet Lounge bystander."""
    if not isinstance(npc, dict):
        return False
    if npc.get("is_desire_room_bystander"):
        return True
    npc_id = str(npc.get("npc_id") or "").strip().lower()
    return npc_id.startswith("desire_bystander_")


def build_lounge_bystanders(language: str = "en") -> list[dict[str, Any]]:
    """Build the two static ambient non-participating patrons for the Velvet Lounge."""
    _ = language
    return [
        {
            "name": "Velvet Lounge Patron",
            "npc_id": "desire_bystander_patron",
            "role": "Ambient Bystander",
            "disposition": "neutral",
            "description": "A quiet patron nursing a glass at the far candlelit corner of the Velvet Lounge.",
            "is_desire_room_partner": False,
            "is_desire_room_bystander": True,
            "is_ambient": True,
            "stage_role": "room_bystander",
        },
        {
            "name": "Quiet Sommelier",
            "npc_id": "desire_bystander_sommelier",
            "role": "Ambient Bystander",
            "disposition": "neutral",
            "description": "A discreet sommelier tending bottles behind the frosted glass bar partition.",
            "is_desire_room_partner": False,
            "is_desire_room_bystander": True,
            "is_ambient": True,
            "stage_role": "room_bystander",
        },
    ]


def sync_lounge_bystanders_in_npcs(
    current_npcs: list[Any] | None,
    *,
    current_node_id: str,
    bystanders_enabled: bool,
    language: str = "en",
) -> list[dict[str, Any]]:
    """Strip stale ambient bystanders and re-attach them only inside the Velvet Lounge when enabled."""
    kept: list[dict[str, Any]] = []
    for item in (current_npcs or []):
        if isinstance(item, dict) and not is_desire_room_bystander(item):
            kept.append(copy.deepcopy(item))
    if str(current_node_id or "").strip() == DESIRE_ROOM_LOUNGE_NODE_ID and bystanders_enabled:
        kept.extend(build_lounge_bystanders(language=language))
    return kept


def setup_velvet_lounge_nodes(
    session_id: int,
    *,
    language: str = "en",
    conn: Any = None,
) -> dict[str, Any]:
    """Upsert the 2-node Velvet Lounge (discreet) <-> Private Alcove (private) suite and bidirectional edge."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        raise ValueError("Valid session_id required to setup Velvet Lounge nodes.")

    spec = DESIRE_ROOM_THEMES["lounge"]
    lounge_name = resolve_desire_room_display_name("lounge", language=language, node_id=DESIRE_ROOM_LOUNGE_NODE_ID)
    alcove_name = resolve_desire_room_display_name("lounge", language=language, node_id=DESIRE_ROOM_ALCOVE_NODE_ID)
    lounge_props = list(spec.get("props") or ())
    alcove_props = list(spec.get("alcove_props") or ())

    def _run(c: Any) -> dict[str, Any]:
        db.upsert_world_node_tx(
            eff_sid,
            DESIRE_ROOM_LOUNGE_NODE_ID,
            DESIRE_ROOM_REALM_ID,
            lounge_name,
            "ROOM",
            category="desire_room",
            privacy_level="discreet",
            is_enclosed=1,
            is_transit_hub=0,
            access_tier="open",
            atmosphere=str(spec.get("atmosphere") or ""),
            is_dynamic=1,
            state_json={
                "props": lounge_props,
                "is_discreet": True,
                "is_private_intimate": False,
                "is_desire_room": True,
                "is_hidden": True,
                "desire_room_theme": "lounge",
            },
            overwrite_on_conflict=True,
            conn=c,
        )
        db.upsert_world_node_tx(
            eff_sid,
            DESIRE_ROOM_ALCOVE_NODE_ID,
            DESIRE_ROOM_REALM_ID,
            alcove_name,
            "ROOM",
            category="desire_room",
            privacy_level="private",
            is_enclosed=1,
            is_transit_hub=0,
            access_tier="open",
            atmosphere=str(spec.get("alcove_atmosphere") or ""),
            is_dynamic=1,
            state_json={
                "props": alcove_props,
                "is_private_intimate": True,
                "is_discreet": False,
                "is_desire_room": True,
                "is_hidden": True,
                "desire_room_theme": "lounge",
            },
            overwrite_on_conflict=True,
            conn=c,
        )
        c.execute(
            "UPDATE world_nodes SET privacy_level = 'discreet' WHERE session_id = ? AND node_id = ?",
            (eff_sid, DESIRE_ROOM_LOUNGE_NODE_ID),
        )
        c.execute(
            "UPDATE world_nodes SET privacy_level = 'private' WHERE session_id = ? AND node_id = ?",
            (eff_sid, DESIRE_ROOM_ALCOVE_NODE_ID),
        )
        db.upsert_world_edge_tx(
            eff_sid,
            DESIRE_ROOM_LOUNGE_NODE_ID,
            DESIRE_ROOM_ALCOVE_NODE_ID,
            travel_minutes=1,
            edge_type="hallway",
            is_bidirectional=1,
            is_locked=0,
            update_on_conflict=True,
            conn=c,
        )
        return {
            "lounge_node_id": DESIRE_ROOM_LOUNGE_NODE_ID,
            "alcove_node_id": DESIRE_ROOM_ALCOVE_NODE_ID,
            "lounge_name": lounge_name,
            "alcove_name": alcove_name,
        }

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_c:
        return _run(uow_c)


def teardown_velvet_lounge_nodes(session_id: int, *, conn: Any = None) -> None:
    """Delete Velvet Lounge & Private Alcove nodes and incident edges for a session."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return

    def _run(c: Any) -> None:
        nids = (DESIRE_ROOM_LOUNGE_NODE_ID, DESIRE_ROOM_ALCOVE_NODE_ID)
        c.execute(
            "DELETE FROM world_edges WHERE session_id = ? AND (from_node_id IN (?, ?) OR to_node_id IN (?, ?))",
            (eff_sid, *nids, *nids),
        )
        c.execute(
            "DELETE FROM world_nodes WHERE session_id = ? AND node_id IN (?, ?)",
            (eff_sid, *nids),
        )

    if conn is not None:
        _run(conn)
        return
    with db.UnitOfWork() as uow_c:
        _run(uow_c)


def switch_desire_room_venue(
    session_id: int,
    *,
    target_venue: str | None = None,
    bystanders_enabled: bool | None = None,
    language: str = "en",
    conn: Any = None,
) -> dict[str, Any]:
    """Switch between Velvet Lounge (discreet) and Private Alcove (private) or toggle ambient bystanders."""
    from .lifecycle import _persist_phys_state_full, get_desire_room_state, save_desire_room_state

    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        raise ValueError("Valid session_id required to switch Desire Room venue.")

    def _run(c: Any) -> dict[str, Any]:
        row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        if not row:
            raise LookupError(f"Session {eff_sid} not found.")
        sess = dict(row)
        d_state = get_desire_room_state(eff_sid, session=sess, conn=c)
        if str(d_state.get("theme") or "").strip().lower() != "lounge":
            raise ValueError("Lounge/Alcove venue switching is only available in Velvet Lounge & Private Alcove.")

        curr_nid = str(sess.get("current_node_id") or DESIRE_ROOM_LOUNGE_NODE_ID).strip()
        tgt = str(target_venue or "").strip().lower()
        if tgt == "alcove":
            next_nid = DESIRE_ROOM_ALCOVE_NODE_ID
        elif tgt == "lounge":
            next_nid = DESIRE_ROOM_LOUNGE_NODE_ID
        else:
            next_nid = (
                curr_nid
                if curr_nid in (DESIRE_ROOM_LOUNGE_NODE_ID, DESIRE_ROOM_ALCOVE_NODE_ID)
                else DESIRE_ROOM_LOUNGE_NODE_ID
            )

        next_bystanders = (
            bool(bystanders_enabled)
            if bystanders_enabled is not None
            else bool(d_state.get("bystanders_enabled", True))
        )
        eff_lang = str(language or sess.get("narration_language") or sess.get("language") or "en")
        next_loc = resolve_desire_room_display_name("lounge", language=eff_lang, node_id=next_nid)

        raw_npcs = sess.get("current_npcs_json")
        if isinstance(raw_npcs, str) and raw_npcs.strip():
            try:
                parsed_npcs = json.loads(raw_npcs)
            except (json.JSONDecodeError, TypeError, ValueError):
                parsed_npcs = []
        else:
            parsed_npcs = []
        next_npcs = sync_lounge_bystanders_in_npcs(
            parsed_npcs if isinstance(parsed_npcs, list) else [],
            current_node_id=next_nid,
            bystanders_enabled=next_bystanders,
            language=eff_lang,
        )

        spec = DESIRE_ROOM_THEMES["lounge"]
        props_list = spec["alcove_props"] if next_nid == DESIRE_ROOM_ALCOVE_NODE_ID else spec["props"]
        phys = materialize_session_physical_state(eff_sid, conn=c)
        if not isinstance(phys, dict):
            phys = {}
        phys["props"] = {str(p): "intact" for p in props_list}
        _persist_phys_state_full(eff_sid, phys, conn=c)

        d_state["active_venue"] = "alcove" if next_nid == DESIRE_ROOM_ALCOVE_NODE_ID else "lounge"
        d_state["bystanders_enabled"] = next_bystanders
        save_desire_room_state(eff_sid, d_state, conn=c)

        db.update_session(
            eff_sid,
            current_node_id=next_nid,
            current_location=next_loc,
            current_npcs=next_npcs,
        )
        return {
            "node_id": next_nid,
            "location": next_loc,
            "active_venue": d_state["active_venue"],
            "bystanders_enabled": next_bystanders,
            "desire_room_state": d_state,
            "current_npcs": next_npcs,
            "physical_state": phys,
        }

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_c:
        return _run(uow_c)
