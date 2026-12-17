"""Lifecycle, snapshot/restore, phase jumps, stamina reset, and full rollback for Room of Desires."""
from __future__ import annotations

import copy
import json
from typing import Any

import db
from mechanics.characters.physical_state import (
    STATE_DISHEVELED,
    STATE_DISPLACED,
    STATE_NONE,
    STATE_REMOVED,
    canonical_actor_key,
    match_actor_key,
    materialize_session_physical_state,
    sync_state_dict_to_db,
)
from mechanics.intimacy.intimate_excitement.engine import (
    calculate_refractory_duration,
    default_intimacy_flow,
)
from mechanics.intimacy.intimate_excitement.refractory_display import (
    format_partner_recovery_status_tag,
    format_refractory_status_tag,
)
from mechanics.characters.persona.core import is_female_gender
from mechanics.world.presence.schedule_blocks import get_time_block_key

from .constants import (
    DESIRE_ROOM_DEFAULT_NAME,
    DESIRE_ROOM_ENTRY_ATMOSPHERE,
    DESIRE_ROOM_NODE_ID,
    DESIRE_ROOM_REALM_ID,
    DESIRE_ROOM_THEMES,
    resolve_desire_room_display_name,
)
from .partners import spawn_desire_room_partners


def is_desire_room_node_id(node_id: Any) -> bool:
    """Return True if `node_id` refers to the debug Room of Desires realm or node."""
    return str(node_id or "").strip() in (DESIRE_ROOM_NODE_ID, DESIRE_ROOM_REALM_ID)


def is_session_in_desire_room(session: Any, *, session_id: int | None = None) -> bool:
    """Return True if the given session dict or session_id is currently inside Room of Desires."""
    if isinstance(session, dict):
        if is_desire_room_node_id(session.get("current_node_id")):
            return True
        if session.get("in_desire_room"):
            return True
        extra = session.get("extra")
        if isinstance(extra, dict) and extra.get("in_desire_room"):
            return True
        raw_extra = session.get("extra_json")
        if isinstance(raw_extra, str) and "in_desire_room" in raw_extra:
            try:
                parsed = json.loads(raw_extra)
                if isinstance(parsed, dict) and parsed.get("in_desire_room"):
                    return True
            except (json.JSONDecodeError, TypeError, ValueError):
                pass
        return False
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return False
    meta = db.get_session_meta(eff_sid)
    return is_session_in_desire_room(meta) if isinstance(meta, dict) else False


def _parse_json_field(raw_val: Any, default: Any) -> Any:
    if raw_val is None:
        return copy.deepcopy(default)
    if isinstance(raw_val, (list, dict)):
        return copy.deepcopy(raw_val)
    if isinstance(raw_val, str) and raw_val.strip():
        try:
            parsed = json.loads(raw_val)
            if isinstance(parsed, type(default)):
                return parsed
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
    return copy.deepcopy(default)


def get_desire_room_snapshot(session_id: int, *, conn: Any = None) -> dict[str, Any] | None:
    """Load persisted pre-entry rollback snapshot from the Room of Desires realm node."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return None
    from mechanics.world.locations.realms import parse_node_state_json

    node = (
        db.get_world_node_tx(eff_sid, DESIRE_ROOM_REALM_ID, conn=conn)
        if conn is not None
        else db.get_world_node(eff_sid, DESIRE_ROOM_REALM_ID)
    )
    if not isinstance(node, dict):
        return None
    st = parse_node_state_json(node)
    snap = st.get("desire_room_snapshot")
    return copy.deepcopy(snap) if isinstance(snap, dict) else None


def get_desire_room_state(
    session_id: int,
    *,
    session: dict[str, Any] | None = None,
    conn: Any = None,
) -> dict[str, Any]:
    """Read Room of Desires state machine dict from realm node or session extra."""
    if isinstance(session, dict):
        if isinstance(session.get("desire_room_state"), dict) and session["desire_room_state"]:
            return copy.deepcopy(session["desire_room_state"])
        extra = session.get("extra")
        if isinstance(extra, dict) and isinstance(extra.get("desire_room_state"), dict):
            return copy.deepcopy(extra["desire_room_state"])
        raw_extra = session.get("extra_json")
        if isinstance(raw_extra, str) and "desire_room_state" in raw_extra:
            try:
                parsed = json.loads(raw_extra)
                if isinstance(parsed, dict) and isinstance(parsed.get("desire_room_state"), dict):
                    return copy.deepcopy(parsed["desire_room_state"])
            except (json.JSONDecodeError, TypeError, ValueError):
                pass
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return {}
    from mechanics.world.locations.realms import parse_node_state_json

    node = (
        db.get_world_node_tx(eff_sid, DESIRE_ROOM_REALM_ID, conn=conn)
        if conn is not None
        else db.get_world_node(eff_sid, DESIRE_ROOM_REALM_ID)
    )
    if isinstance(node, dict):
        st = parse_node_state_json(node)
        ds = st.get("desire_room_state")
        if isinstance(ds, dict):
            return copy.deepcopy(ds)
    return {}


def save_desire_room_state(
    session_id: int,
    state: dict[str, Any],
    *,
    conn: Any = None,
) -> dict[str, Any]:
    """Persist Room of Desires state machine dict to both realm node state_json and session extra."""
    eff_sid = int(session_id or 0)
    clean_state = copy.deepcopy(state if isinstance(state, dict) else {})
    if eff_sid <= 0:
        return clean_state
    from mechanics.world.locations.realms import parse_node_state_json

    def _run(c: Any) -> dict[str, Any]:
        node = db.get_world_node_tx(eff_sid, DESIRE_ROOM_REALM_ID, conn=c)
        if isinstance(node, dict):
            st = parse_node_state_json(node)
            st["desire_room_state"] = copy.deepcopy(clean_state)
            db.upsert_world_node_tx(
                eff_sid,
                DESIRE_ROOM_REALM_ID,
                None,
                str(node.get("name") or DESIRE_ROOM_DEFAULT_NAME),
                "REALM",
                category="desire_room",
                privacy_level="private",
                is_enclosed=1,
                is_transit_hub=0,
                access_tier="closed",
                atmosphere="",
                is_dynamic=1,
                state_json=st,
                overwrite_on_conflict=True,
                conn=c,
            )
        db.update_session(eff_sid, extra={"desire_room_state": clean_state})
        return clean_state

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_c:
        return _run(uow_c)


def _collect_party_char_ids(session_id: int, sess: dict[str, Any], conn: Any = None) -> list[int]:
    ids: list[int] = []
    seen: set[int] = set()
    lead_cid = int(sess.get("character_id") or 0)
    if lead_cid > 0:
        seen.add(lead_cid)
        ids.append(lead_cid)
    if conn is not None:
        m_rows = conn.execute(
            """SELECT c.id FROM session_members sm
               JOIN characters c ON c.user_id = sm.user_id
               WHERE sm.session_id = ?
                 AND (c.active_session_id = ? OR c.is_active = 1)
               ORDER BY CASE WHEN c.active_session_id = ? THEN 0 ELSE 1 END, c.id DESC""",
            (int(session_id), int(session_id), int(session_id)),
        ).fetchall()
        for r in m_rows:
            cid = int(r["id"] or 0)
            if cid > 0 and cid not in seen:
                seen.add(cid)
                ids.append(cid)
    else:
        for ch in db.get_session_characters(session_id) or []:
            if isinstance(ch, dict):
                cid = int(ch.get("id") or 0)
                if cid > 0 and cid not in seen:
                    seen.add(cid)
                    ids.append(cid)
    return ids


def _sync_desire_partner_drives(
    session_id: int,
    partner_npc_ids: list[str],
    partner_names: list[str],
    *,
    target_state: str,
    heat: int,
    sess: dict[str, Any],
    turn_updated: int = 0,
    conn: Any,
) -> None:
    curr_day = int((sess or {}).get("current_day") or 1)
    curr_min = int(480 if (sess or {}).get("current_minute") is None else (sess or {}).get("current_minute"))
    block_key = get_time_block_key(curr_min)
    targets = [str(x).strip() for x in (partner_npc_ids or []) if str(x).strip()]
    if not targets:
        targets = [f"desire_{canonical_actor_key(n)}" for n in (partner_names or []) if str(n).strip()]
    for nid in targets:
        cur_ds = db.get_npc_drive_state(session_id, nid, conn=conn) or {}
        cur_ds["state"] = target_state
        cur_ds["s0_drive"] = "none"
        cur_ds["day"] = curr_day
        cur_ds["block_key"] = block_key
        cur_ds["heat"] = heat
        db.upsert_npc_drive_state(session_id, nid, cur_ds, turn_updated=turn_updated, conn=conn)


def _persist_phys_state_full(
    session_id: int,
    phys_state: dict[str, Any],
    *,
    conn: Any,
) -> None:
    """Persist normalized actor/garment rows AND room metadata JSON, keeping UoW cache synchronized."""
    clean = copy.deepcopy(phys_state if isinstance(phys_state, dict) else {})
    sync_state_dict_to_db(session_id, clean, conn=conn)
    scene_meta = {k: v for k, v in clean.items() if k != "actors"}
    scene_json = json.dumps(scene_meta, default=str)
    conn.execute(
        "UPDATE sessions SET physical_state_json=? WHERE id=?",
        (scene_json, int(session_id)),
    )
    db.uow_cache_set(("session_physical_state_json", int(session_id)), scene_json, conn=conn)
    db.uow_cache_set(("phys_state", int(session_id)), copy.deepcopy(clean), conn=conn)


def enter_desire_room(
    session_id: int,
    turn_number: int = 1,
    *,
    player_char: dict[str, Any] | None = None,
    conn: Any = None,
) -> dict[str, Any]:
    """Snapshot full campaign/clock/player/party/physical state and teleport session into Room of Desires."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        raise ValueError("Valid session_id is required to enter Room of Desires.")
    from mechanics.world.locations.realms import DEFAULT_REALM_RULES, get_node_realm_id_in_memory

    def _run(c: Any) -> dict[str, Any]:
        existing = get_desire_room_snapshot(eff_sid, conn=c)
        if isinstance(existing, dict) and existing:
            return existing

        row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        if not row:
            raise LookupError(f"Session {eff_sid} not found.")
        sess = dict(row)

        all_nodes = db.get_session_world_nodes_tx(eff_sid, conn=c) or []
        nodes_by_id = {str(n["node_id"]): dict(n) for n in all_nodes if n.get("node_id")}
        origin_node_id = str(sess.get("current_node_id") or "").strip()
        origin_realm_id = (
            get_node_realm_id_in_memory(origin_node_id, nodes_by_id)
            if origin_node_id and origin_node_id in nodes_by_id
            else ""
        )
        origin_extra = _parse_json_field(sess.get("extra_json"), {})
        origin_party_npcs = _parse_json_field(sess.get("party_npcs_json"), [])
        origin_current_npcs = _parse_json_field(sess.get("current_npcs_json"), [])
        origin_temp_comps = _parse_json_field(sess.get("temporary_companions_json"), [])
        origin_merchant = _parse_json_field(sess.get("merchant_json"), {})

        char_ids = _collect_party_char_ids(eff_sid, sess, conn=c)
        char_snapshots: list[dict[str, Any]] = []
        p_gender = str((player_char or {}).get("gender") or (player_char or {}).get("sex") or "").strip()
        for cid in char_ids:
            cs = db.snapshot_character_sim_state(cid, conn=c)
            if cs is not None:
                char_snapshots.append(cs)
                if not p_gender:
                    ch_r = c.execute("SELECT gender FROM characters WHERE id = ?", (cid,)).fetchone()
                    if ch_r and ch_r["gender"]:
                        p_gender = str(ch_r["gender"]).strip()

        phys_state = materialize_session_physical_state(eff_sid, conn=c)
        origin_extra_keys = {
            k: copy.deepcopy(origin_extra[k])
            for k in ("dialogue_partners", "npc_conversation_ledgers")
            if k in origin_extra
        }

        snapshot: dict[str, Any] = {
            "entered_turn": int(turn_number or 1),
            "origin_node_id": origin_node_id,
            "origin_location": str(sess.get("current_location") or ""),
            "origin_focal_point": str(sess.get("focal_point") or ""),
            "origin_realm_id": origin_realm_id,
            "origin_day": int(sess.get("current_day") or 1),
            "origin_minute": int(sess.get("current_minute") if sess.get("current_minute") is not None else 480),
            "origin_awake_minutes": int(sess.get("consecutive_days_awake") or 0),
            "origin_calendar_state_json": sess.get("calendar_state_json"),
            "origin_current_npcs": origin_current_npcs,
            "origin_dialogue_partner": sess.get("dialogue_partner"),
            "origin_party_npcs": origin_party_npcs,
            "origin_temporary_companions": origin_temp_comps,
            "origin_merchant": origin_merchant,
            "origin_scene_image_url": sess.get("scene_image_url"),
            "origin_extra_keys": origin_extra_keys,
            "characters": char_snapshots,
            "physical_state": copy.deepcopy(phys_state) if isinstance(phys_state, dict) else {},
        }

        init_state: dict[str, Any] = {
            "phase": "choose_room",
            "theme": "",
            "count_key": "",
            "species_key": "",
            "partner_names": [],
            "partner_npc_ids": [],
            "player_gender": p_gender or "male",
            "entered_turn": int(turn_number or 1),
        }

        realm_rules = dict(DEFAULT_REALM_RULES)
        realm_rules.update(
            {
                "realm_kind": "desire_room",
                "is_primary_realm": False,
                "is_hidden": True,
                "discovered": False,
                "comms_isolated": True,
                "npc_spillover": False,
                "time_scale": 1.0,
                "has_local_safe_hub": False,
                "exit_mode": "desire_room_only",
                "is_ephemeral": True,
                "restrict_companions": True,
                "ephemeral_origin_node_id": origin_node_id,
                "ephemeral_origin_realm_id": origin_realm_id,
                "created_turn": int(turn_number or 1),
                "is_desire_room": True,
                "desire_room_snapshot": snapshot,
                "desire_room_state": init_state,
            }
        )

        db.upsert_world_node_tx(
            eff_sid,
            DESIRE_ROOM_REALM_ID,
            None,
            DESIRE_ROOM_DEFAULT_NAME,
            "REALM",
            category="desire_room",
            privacy_level="private",
            is_enclosed=1,
            is_transit_hub=0,
            access_tier="closed",
            atmosphere="",
            is_dynamic=1,
            state_json=realm_rules,
            overwrite_on_conflict=True,
            conn=c,
        )
        db.upsert_world_node_tx(
            eff_sid,
            DESIRE_ROOM_NODE_ID,
            DESIRE_ROOM_REALM_ID,
            DESIRE_ROOM_DEFAULT_NAME,
            "ROOM",
            category="desire_room",
            privacy_level="private",
            is_enclosed=1,
            is_transit_hub=0,
            access_tier="open",
            atmosphere=DESIRE_ROOM_ENTRY_ATMOSPHERE,
            is_dynamic=1,
            state_json={
                "props": ["Plush Bed"],
                "is_desire_room": True,
                "is_hidden": True,
            },
            overwrite_on_conflict=True,
            conn=c,
        )

        # Keep player's existing outfit while placing player flat on bed and isolating party/room state
        next_phys = copy.deepcopy(phys_state) if isinstance(phys_state, dict) else {}
        actors = dict(next_phys.get("actors") or {})
        p_name = str((player_char or {}).get("name") or "").strip()
        if not p_name and char_snapshots:
            p_name = str((char_snapshots[0].get("character") or {}).get("name") or "").strip()
        kept_actors: dict[str, Any] = {}
        if p_name:
            for a_k, a_v in actors.items():
                if str(a_k).strip().lower() == p_name.lower() and isinstance(a_v, dict):
                    a_copy = copy.deepcopy(a_v)
                    a_copy["posture"] = "lying flat on bed"
                    kept_actors[a_k] = a_copy
                    break
            if not kept_actors:
                kept_actors[p_name] = {
                    "actor_type": "pc",
                    "posture": "lying flat on bed",
                    "holding": "Empty hands",
                    "stance": "Neutral",
                    "composure": "composed",
                }
        next_phys["actors"] = kept_actors
        next_phys["props"] = {"Plush Bed": "intact"}
        next_phys["intimate_contact"] = "none"
        next_phys["intimacy_flow"] = default_intimacy_flow()
        next_phys["excitement"] = {"bar_visible": False, "active": False, "stage": "S0", "stage_key": "social", "actors": {}}
        next_phys["climax_state"] = {"player_climaxed": False, "partner_climaxed": False, "partner_climaxes": {}}
        _persist_phys_state_full(eff_sid, next_phys, conn=c)

        db.update_session(
            eff_sid,
            current_node_id=DESIRE_ROOM_NODE_ID,
            current_location=DESIRE_ROOM_DEFAULT_NAME,
            focal_point="",
            dialogue_partner=None,
            nearby_enemies=[],
            party_npcs=[],
            temporary_companions_json="[]",
            current_npcs=[],
            merchant={},
            combat_threat_ledger={},
            combat_boss_telegraph={},
            extra={
                "in_desire_room": True,
                "desire_room_entered_turn": int(turn_number or 1),
                "desire_room_state": init_state,
                "dialogue_partners": [],
            },
        )
        return snapshot

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_c:
        return _run(uow_c)


def select_desire_room_theme(
    session_id: int,
    theme: str,
    *,
    player_gender: str = "male",
    language: str = "en",
    conn: Any = None,
) -> dict[str, Any]:
    """Configure Room of Desires room theme, atmosphere, props, and advance to partner count selection."""
    eff_sid = int(session_id or 0)
    t_norm = str(theme or "normal").strip().lower()
    spec = DESIRE_ROOM_THEMES.get(t_norm, DESIRE_ROOM_THEMES["normal"])
    display_name = resolve_desire_room_display_name(t_norm, player_gender=player_gender, language=language)
    props = list(spec.get("props") or ())
    atmo = str(spec.get("atmosphere") or DESIRE_ROOM_ENTRY_ATMOSPHERE)

    def _run(c: Any) -> dict[str, Any]:
        db.upsert_world_node_tx(
            eff_sid,
            DESIRE_ROOM_NODE_ID,
            DESIRE_ROOM_REALM_ID,
            display_name,
            "ROOM",
            category="desire_room",
            privacy_level="private",
            is_enclosed=1,
            is_transit_hub=0,
            access_tier="open",
            atmosphere=atmo,
            is_dynamic=1,
            state_json={
                "props": props,
                "is_desire_room": True,
                "is_hidden": True,
                "desire_room_theme": t_norm,
            },
            overwrite_on_conflict=True,
            conn=c,
        )

        phys = materialize_session_physical_state(eff_sid, conn=c)
        if not isinstance(phys, dict):
            phys = {}
        phys["props"] = {str(p): "intact" for p in props}
        _persist_phys_state_full(eff_sid, phys, conn=c)

        d_state = get_desire_room_state(eff_sid, conn=c)
        d_state["theme"] = t_norm
        d_state["phase"] = "choose_count"
        if not d_state.get("player_gender"):
            d_state["player_gender"] = player_gender
        save_desire_room_state(eff_sid, d_state, conn=c)

        db.update_session(
            eff_sid,
            current_location=display_name,
            focal_point="",
        )
        return d_state

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_c:
        return _run(uow_c)


def activate_desire_room_partners(
    session_id: int,
    *,
    player_char: dict[str, Any] | None,
    scenario: str,
    count_key: str,
    species_key: str = "",
    turn_number: int = 1,
    conn: Any = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Spawn room partners and lock active Romantic Prelude dialogue state."""
    eff_sid = int(session_id or 0)

    def _run(c: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        d_state = get_desire_room_state(eff_sid, conn=c)
        theme = str(d_state.get("theme") or "normal").strip().lower()
        eff_count = str(count_key or d_state.get("count_key") or "1").strip().lower()
        eff_sp = str(species_key or d_state.get("species_key") or "").strip().lower()

        spawned = spawn_desire_room_partners(
            eff_sid,
            theme=theme,
            count_key=eff_count,
            player_char=player_char,
            scenario=scenario,
            species_key=eff_sp,
            turn_number=turn_number,
            conn=c,
        )
        p_names = [str(p["name"]).strip() for p in spawned if p.get("name")]
        p_ids = [str(p["npc_id"]).strip() for p in spawned if p.get("npc_id")]

        d_state["phase"] = "active"
        d_state["count_key"] = eff_count
        if eff_sp:
            d_state["species_key"] = eff_sp
        d_state["partner_names"] = p_names
        d_state["partner_npc_ids"] = p_ids
        save_desire_room_state(eff_sid, d_state, conn=c)

        phys_after = materialize_session_physical_state(eff_sid, conn=c)
        if not isinstance(phys_after, dict):
            phys_after = {}
        phys_after["intimate_contact"] = "none"
        phys_after["intimacy_flow"] = {
            "stage": "S2",
            "stage_key": "charged",
            "romantic_heat": 65,
            "round_number": 1,
            "last_spotlight_npc": "",
            "last_s0_bid_turn": 0,
            "active_bid": None,
        }
        exc_after = dict(phys_after.get("excitement") or {})
        exc_after["bar_visible"] = True
        exc_after["active"] = False
        exc_after["stage"] = "S2"
        exc_after["stage_key"] = "charged"
        exc_after.setdefault("actors", {})
        phys_after["excitement"] = exc_after
        _persist_phys_state_full(eff_sid, phys_after, conn=c)

        db.update_session(
            eff_sid,
            current_npcs=spawned,
            dialogue_partner=p_names if len(p_names) > 1 else (p_names[0] if p_names else None),
            extra={"dialogue_partners": p_names},
        )
        return spawned, d_state

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_c:
        return _run(uow_c)


def _extract_item_from_clothing_str(raw: str) -> str:
    txt = str(raw or "").strip()
    low = txt.lower()
    for pfx in (STATE_DISHEVELED, STATE_DISPLACED, STATE_REMOVED, "worn", "clothed"):
        if low.startswith(f"{pfx} (") and txt.endswith(")"):
            return txt[len(pfx) + 2 : -1].strip()
    if low in (STATE_DISHEVELED, STATE_DISPLACED, STATE_REMOVED, STATE_NONE, "worn", "clothed", "none", "n/a"):
        return ""
    return txt


def _loosen_blocking_layers(clothing: dict[str, Any] | None) -> dict[str, Any]:
    c_map = copy.deepcopy(clothing) if isinstance(clothing, dict) else {}
    slot_targets: tuple[tuple[str, str], ...] = (
        ("outerwear", STATE_REMOVED),
        ("top", STATE_DISHEVELED),
        ("bottom", STATE_REMOVED),
        ("footwear", STATE_REMOVED),
        ("under_top", STATE_DISHEVELED),
        ("under_bottom", STATE_DISHEVELED),
    )
    for slot, target_state in slot_targets:
        entry = c_map.get(slot)
        if isinstance(entry, dict):
            cur = str(entry.get("state") or STATE_NONE).lower()
            if cur not in (STATE_NONE, STATE_REMOVED):
                entry["state"] = target_state
        elif isinstance(entry, str) and entry.strip():
            cur_low = entry.strip().lower()
            if not cur_low.startswith(("none", "removed", "stripped", "off")) and cur_low not in ("", "n/a"):
                c_map[slot] = {
                    "state": target_state,
                    "item_name": _extract_item_from_clothing_str(entry),
                }
    return c_map


def apply_desire_room_phase_jump(
    session_id: int,
    jump_kind: str,
    *,
    player_char: dict[str, Any] | None = None,
    session: dict[str, Any] | None = None,
    conn: Any = None,
) -> dict[str, Any]:
    """Deterministically transition Room of Desires excitement, garments, and timers to High Heat or Aftercare."""
    eff_sid = int(session_id or 0)
    kind = str(jump_kind or "").strip().lower()

    def _run(c: Any) -> dict[str, Any]:
        row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        sess = dict(row) if row else (dict(session) if isinstance(session, dict) else {})
        d_state = get_desire_room_state(eff_sid, session=sess, conn=c)
        partner_names = [str(n).strip() for n in (d_state.get("partner_names") or []) if str(n).strip()]
        pc = player_char if isinstance(player_char, dict) else {}
        p_name = str(pc.get("name") or "Player").strip()
        if not pc and sess.get("character_id"):
            ch_r = c.execute("SELECT * FROM characters WHERE id = ?", (int(sess["character_id"]),)).fetchone()
            if ch_r:
                pc = dict(ch_r)
                p_name = str(pc.get("name") or p_name).strip()

        phys = materialize_session_physical_state(eff_sid, conn=c)
        if not isinstance(phys, dict):
            phys = {}
        actors = dict(phys.get("actors") or {})
        exc = dict(phys.get("excitement") or {})
        exc_actors = dict(exc.get("actors") or {})
        climax = dict(phys.get("climax_state") or {})

        all_actor_names = [p_name] + [n for n in partner_names if n.lower() != p_name.lower()]
        for an in all_actor_names:
            matched_k = (
                match_actor_key(an, actors)
                or next((k for k in actors if canonical_actor_key(k) == canonical_actor_key(an)), None)
                or an
            )
            a_entry = dict(actors.get(matched_k) or {})
            a_entry["clothing"] = _loosen_blocking_layers(a_entry.get("clothing"))
            actors[matched_k] = a_entry

        if kind == "high_heat":
            phys["intimate_contact"] = (
                f"active intimacy with {', '.join(partner_names)}" if partner_names else "active intimacy"
            )
            flow_prev = dict(phys.get("intimacy_flow") or {})
            phys["intimacy_flow"] = {
                **flow_prev,
                "stage": "S5",
                "stage_key": "intercourse",
                "romantic_heat": 95,
                "round_number": int(flow_prev.get("round_number") or 1),
                "last_spotlight_npc": "",
                "last_s0_bid_turn": 0,
                "active_bid": None,
            }
            exc["bar_visible"] = True
            exc["active"] = True
            exc["stage"] = "S5"
            exc["stage_key"] = "intercourse"
            exc["grace_turns"] = 2
            exc["current_partners"] = list(partner_names)
            exc["premature_finish"] = False
            exc["partner_demanded"] = False
            exc["unsatisfied_partner"] = ""
            exc["unsatisfied_partners"] = []
            exc["player_in_refractory"] = False
            exc["refractory_until_minute"] = None
            exc["refractory_until_turn"] = 0
            exc["refractory_partners"] = {}
            exc["cooldown_notified"] = False
            climax = {
                "player_climaxed": False,
                "partner_climaxed": False,
                "partner_climaxes": {pn: False for pn in partner_names},
            }
            for an in all_actor_names:
                exc_actors[an] = {
                    "meter": 80,
                    "delta": 0,
                    "status": "On the Brink",
                }
            for ak, av in actors.items():
                if isinstance(av, dict):
                    av["posture"] = "entangled intimately on the bed"
                    av["in_refractory"] = False
                    av["is_wet"] = True
            _clear_refractory_badges_on_party(eff_sid, sess, pc, conn=c)
            _sync_desire_partner_drives(
                eff_sid,
                list(d_state.get("partner_npc_ids") or []),
                partner_names,
                target_state="lustful",
                heat=85,
                sess=sess,
                turn_updated=int(sess.get("turn_count") or 0),
                conn=c,
            )

        else:  # "aftercare" -> Mutually Satisfied Aftercare
            curr_day = int(sess.get("current_day") or 1)
            curr_min = int(sess.get("current_minute") if sess.get("current_minute") is not None else 480)
            curr_abs = (curr_day * 1440) + curr_min
            curr_turn = int(sess.get("turn_count") or 1)
            p_end = int(pc.get("end_") or pc.get("endurance") or 10)
            dur = calculate_refractory_duration(p_end)
            target_abs = curr_abs + dur
            target_turn = curr_turn + 3

            p_gender = str(pc.get("gender") or pc.get("sex") or d_state.get("player_gender") or "male")
            is_fem_player = is_female_gender(p_gender)

            phys["intimate_contact"] = (
                f"post-intimate aftercare with {', '.join(partner_names)}"
                if partner_names
                else "post-intimate aftercare"
            )
            flow_prev = dict(phys.get("intimacy_flow") or {})
            phys["intimacy_flow"] = {
                **flow_prev,
                "stage": "S6",
                "stage_key": "aftercare",
                "round_number": int(flow_prev.get("round_number") or 1),
                "last_spotlight_npc": "",
                "last_s0_bid_turn": 0,
                "active_bid": None,
            }
            exc["bar_visible"] = True
            exc["active"] = False
            exc["stage"] = "S6"
            exc["stage_key"] = "aftercare"
            exc["current_partners"] = list(partner_names)
            exc["premature_finish"] = False
            exc["partner_demanded"] = False
            exc["unsatisfied_partner"] = ""
            exc["unsatisfied_partners"] = []
            exc["cooldown_notified"] = False
            exc["refractory_until_minute"] = target_abs
            exc["refractory_until_turn"] = target_turn
            exc["player_in_refractory"] = not is_fem_player

            contacts_map: dict[str, dict[str, Any]] = {}
            for c_rec in db.get_contacts(eff_sid, resolve_relations=False, ensure_scene=False) or []:
                if isinstance(c_rec, dict) and c_rec.get("name"):
                    contacts_map[str(c_rec["name"]).strip().lower()] = c_rec

            refr_partners: dict[str, bool] = {}
            for pn in partner_names:
                p_rec = contacts_map.get(pn.lower(), {})
                p_gen = str(p_rec.get("gender") or (p_rec.get("appearance") or {}).get("gender") or "female")
                refr_partners[pn] = True
                exc_actors[pn] = {
                    "meter": 15,
                    "delta": 0,
                    "status": "Climaxed (Spent)" if not is_female_gender(p_gen) else "Aftershocks",
                }
            exc["refractory_partners"] = refr_partners
            exc_actors[p_name] = {
                "meter": 15,
                "delta": 0,
                "status": "Climaxed (Spent)" if not is_fem_player else "Aftershocks",
            }

            climax = {
                "player_climaxed": True,
                "partner_climaxed": True,
                "partner_climaxes": {pn: True for pn in partner_names},
            }
            for ak, av in actors.items():
                if isinstance(av, dict):
                    av["posture"] = "curled together in post-intimate afterglow"
                    av["climax_count"] = max(1, int(av.get("climax_count") or 0))
                    av["is_wet"] = True
                    is_p_actor = str(ak).strip().lower() == p_name.lower()
                    if is_p_actor:
                        av["in_refractory"] = not is_fem_player
                    else:
                        c_rec = contacts_map.get(str(ak).strip().lower(), {})
                        c_gen = str(c_rec.get("gender") or "female")
                        av["in_refractory"] = not is_female_gender(c_gen)

            # Apply live Refractory Recovery / Satisfied badges so timers display and tick down
            if not is_fem_player and pc.get("user_id"):
                _add_player_status_badge(pc, format_refractory_status_tag(dur), conn=c)
            updated_curr = []
            for npc in _parse_json_field(sess.get("current_npcs_json"), []):
                if isinstance(npc, dict):
                    nc = copy.deepcopy(npc)
                    n_gen = str(nc.get("gender") or (nc.get("appearance") or {}).get("gender") or "female")
                    tag = format_partner_recovery_status_tag(dur, n_gen)
                    effs = [
                        e for e in (nc.get("status_effects") or [])
                        if not str(e).lower().startswith(("refractory recovery", "satisfied"))
                    ]
                    effs.append(tag)
                    nc["status_effects"] = effs
                    updated_curr.append(nc)
                else:
                    updated_curr.append(npc)
            db.update_session(eff_sid, current_npcs=updated_curr)
            _sync_desire_partner_drives(
                eff_sid,
                list(d_state.get("partner_npc_ids") or []),
                partner_names,
                target_state="afterglow",
                heat=20,
                sess=sess,
                turn_updated=int(sess.get("turn_count") or 0),
                conn=c,
            )

        exc["actors"] = exc_actors
        phys["actors"] = actors
        phys["excitement"] = exc
        phys["climax_state"] = climax
        phys["refractory_until_minute"] = exc.get("refractory_until_minute")
        phys["refractory_until_turn"] = exc.get("refractory_until_turn", 0)
        _persist_phys_state_full(eff_sid, phys, conn=c)
        return phys

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_c:
        return _run(uow_c)


def _add_player_status_badge(pc: dict[str, Any], badge: str, *, conn: Any) -> None:
    uid = pc.get("user_id")
    cid = pc.get("id")
    if not cid and not uid:
        return
    row = (
        conn.execute("SELECT id, status_effects FROM characters WHERE id = ?", (int(cid),)).fetchone()
        if cid
        else conn.execute("SELECT id, status_effects FROM characters WHERE user_id = ? AND is_active = 1 ORDER BY id DESC LIMIT 1", (int(uid),)).fetchone()
    )
    if not row:
        return
    effs = _parse_json_field(row["status_effects"], [])
    effs = [e for e in effs if not str(e).lower().startswith(("refractory recovery", "satisfied"))]
    effs.append(badge)
    conn.execute("UPDATE characters SET status_effects = ? WHERE id = ?", (json.dumps(effs), int(row["id"])))


def _clear_refractory_badges_on_party(
    session_id: int,
    sess: dict[str, Any],
    pc: dict[str, Any] | None,
    *,
    conn: Any,
) -> None:
    for cid in _collect_party_char_ids(session_id, sess, conn=conn):
        row = conn.execute("SELECT status_effects FROM characters WHERE id = ?", (cid,)).fetchone()
        if row:
            effs = _parse_json_field(row["status_effects"], [])
            cleaned = [
                e for e in effs
                if not str(e).lower().startswith(("refractory recovery", "satisfied", "aroused"))
            ]
            if cleaned != effs:
                conn.execute("UPDATE characters SET status_effects = ? WHERE id = ?", (json.dumps(cleaned), cid))

    curr_npcs = _parse_json_field(sess.get("current_npcs_json"), [])
    changed_npcs = False
    out_npcs = []
    for npc in curr_npcs:
        if isinstance(npc, dict):
            nc = copy.deepcopy(npc)
            old_effs = list(nc.get("status_effects") or [])
            new_effs = [
                e for e in old_effs
                if not str(e).lower().startswith(("refractory recovery", "satisfied", "aroused"))
            ]
            if new_effs != old_effs:
                nc["status_effects"] = new_effs
                changed_npcs = True
            out_npcs.append(nc)
        else:
            out_npcs.append(npc)
    if changed_npcs:
        db.update_session(session_id, current_npcs=out_npcs)


def reset_desire_room_stamina(session_id: int, *, conn: Any = None) -> dict[str, Any]:
    """Instantly clear refractory cooldowns, climax flags, and excitement meters inside Room of Desires."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return {}

    def _run(c: Any) -> dict[str, Any]:
        row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        if not row:
            return {}
        sess = dict(row)
        phys = materialize_session_physical_state(eff_sid, conn=c)
        if not isinstance(phys, dict):
            phys = {}

        exc = dict(phys.get("excitement") or {})
        flow_prev = dict(phys.get("intimacy_flow") or {})
        phys["intimacy_flow"] = {
            **flow_prev,
            "stage": "S2",
            "stage_key": "charged",
            "romantic_heat": 65,
            "round_number": int(flow_prev.get("round_number") or 1),
            "last_spotlight_npc": "",
            "last_s0_bid_turn": 0,
            "active_bid": None,
        }
        exc["bar_visible"] = True
        exc["active"] = False
        exc["stage"] = "S2"
        exc["stage_key"] = "charged"
        exc["refractory_until_minute"] = None
        exc["refractory_until_turn"] = 0
        exc["player_in_refractory"] = False
        exc["refractory_partners"] = {}
        exc["cooldown_notified"] = False
        exc["premature_finish"] = False
        exc["partner_demanded"] = False
        exc["unsatisfied_partner"] = ""
        exc["unsatisfied_partners"] = []

        exc_actors = dict(exc.get("actors") or {})
        for ak in list(exc_actors.keys()):
            exc_actors[ak] = {"meter": 0, "delta": 0, "status": "Warming Up"}
        exc["actors"] = exc_actors

        phys["excitement"] = exc
        phys["climax_state"] = {"player_climaxed": False, "partner_climaxed": False, "partner_climaxes": {}}
        phys["intimate_contact"] = "none"
        phys["refractory_until_minute"] = None
        phys["refractory_until_turn"] = 0

        actors = dict(phys.get("actors") or {})
        for av in actors.values():
            if isinstance(av, dict):
                av["in_refractory"] = False
                av["is_wet"] = False
        phys["actors"] = actors

        _clear_refractory_badges_on_party(eff_sid, sess, None, conn=c)
        d_state = get_desire_room_state(eff_sid, session=sess, conn=c)
        _sync_desire_partner_drives(
            eff_sid,
            list(d_state.get("partner_npc_ids") or []),
            list(d_state.get("partner_names") or []),
            target_state="lustful",
            heat=75,
            sess=sess,
            turn_updated=int(sess.get("turn_count") or 0),
            conn=c,
        )
        _persist_phys_state_full(eff_sid, phys, conn=c)
        return phys

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_c:
        return _run(uow_c)


def purge_desire_room_ephemeral_partners(
    session_id: int,
    partner_npc_ids: list[str],
    partner_names: list[str],
    entered_turn: int,
    *,
    conn: Any,
) -> None:
    """Remove all normalized social, intimacy, memory, and discovery rows created by Room of Desires."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return
    min_turn = max(1, int(entered_turn or 1))
    npc_ids = [str(x).strip() for x in (partner_npc_ids or []) if str(x).strip()]
    npc_ids_low = [x.lower() for x in npc_ids]
    names_low = [str(x).strip().lower() for x in (partner_names or []) if str(x).strip()]
    canon_ids = [canonical_actor_key(x) for x in (partner_names or []) if str(x).strip()]
    all_keys_low = list(dict.fromkeys([k for k in (npc_ids_low + names_low + canon_ids) if k]))

    if all_keys_low:
        ph_k = ",".join("?" for _ in all_keys_low)
        conn.execute(
            f"DELETE FROM contacts WHERE session_id = ? AND (lower(npc_id) IN ({ph_k}) OR lower(name) IN ({ph_k}))",
            [eff_sid] + all_keys_low + all_keys_low,
        )
        conn.execute(
            f"DELETE FROM social_persons WHERE session_id = ? AND (lower(contact_npc_id) IN ({ph_k}) OR lower(person_key) IN ({ph_k}) OR lower(display_name) IN ({ph_k}))",
            [eff_sid] + all_keys_low + all_keys_low + all_keys_low,
        )
        conn.execute(
            f"DELETE FROM social_ties WHERE session_id = ? AND (started_turn >= ? OR lower(person_a_key) IN ({ph_k}) OR lower(person_b_key) IN ({ph_k}))",
            [eff_sid, min_turn] + all_keys_low + all_keys_low,
        )
        conn.execute(
            f"DELETE FROM intimate_events WHERE session_id = ? AND (turn_number >= ? OR lower(character_id) IN ({ph_k}) OR lower(partner_id) IN ({ph_k}) OR lower(partner_name) IN ({ph_k}))",
            [eff_sid, min_turn] + all_keys_low + all_keys_low + all_keys_low,
        )
        conn.execute(
            f"DELETE FROM contact_dossier_discoveries WHERE session_id = ? AND (discovered_turn >= ? OR lower(npc_id) IN ({ph_k}))",
            [eff_sid, min_turn] + all_keys_low,
        )
        for tbl in ("npc_social_composure", "character_social_daily", "social_topic_states"):
            conn.execute(
                f"DELETE FROM {tbl} WHERE session_id = ? AND lower(npc_id) IN ({ph_k})",
                [eff_sid] + all_keys_low,
            )
        conn.execute(
            f"DELETE FROM npc_memories WHERE session_id = ? AND (turn_index >= ? OR lower(npc_name) IN ({ph_k}))",
            [eff_sid, min_turn] + all_keys_low,
        )
        conn.execute(
            f"DELETE FROM lorebook WHERE session_id = ? AND entity_type = 'person' AND lower(name) IN ({ph_k})",
            [eff_sid] + all_keys_low,
        )
        conn.execute(
            f"DELETE FROM world_roster WHERE session_id = ? AND (lower(npc_id) IN ({ph_k}) OR lower(name) IN ({ph_k}))",
            [eff_sid] + all_keys_low + all_keys_low,
        )
    else:
        conn.execute("DELETE FROM social_ties WHERE session_id = ? AND started_turn >= ?", (eff_sid, min_turn))
        conn.execute("DELETE FROM intimate_events WHERE session_id = ? AND turn_number >= ?", (eff_sid, min_turn))
        conn.execute("DELETE FROM contact_dossier_discoveries WHERE session_id = ? AND discovered_turn >= ?", (eff_sid, min_turn))
        conn.execute("DELETE FROM npc_memories WHERE session_id = ? AND turn_index >= ?", (eff_sid, min_turn))

    conn.execute("DELETE FROM contacts WHERE session_id = ? AND lower(npc_id) LIKE 'desire\\_%' ESCAPE '\\'", (eff_sid,))
    conn.execute("DELETE FROM actor_physical_turn_snapshots WHERE session_id = ? AND turn_number >= ?", (eff_sid, min_turn))
    conn.execute("DELETE FROM social_turn_snapshots WHERE session_id = ? AND turn_number >= ?", (eff_sid, min_turn))


def _match_snapshot_char_id(
    c_snap: dict[str, Any],
    session_chars: list[dict[str, Any]],
    fallback_char_id: int,
    used_ids: set[int],
) -> int:
    c_meta = c_snap.get("character") if isinstance(c_snap.get("character"), dict) else {}
    snap_uid = int(c_meta.get("user_id") or 0)
    snap_name = str(c_meta.get("name") or "").strip().lower()

    if snap_uid > 0:
        for ch in session_chars:
            cid = int(ch.get("id") or 0)
            if cid > 0 and cid not in used_ids and int(ch.get("user_id") or 0) == snap_uid:
                return cid
    if snap_name:
        for ch in session_chars:
            cid = int(ch.get("id") or 0)
            if cid > 0 and cid not in used_ids and str(ch.get("name") or "").strip().lower() == snap_name:
                return cid
    if fallback_char_id > 0 and fallback_char_id not in used_ids:
        return fallback_char_id
    for ch in session_chars:
        cid = int(ch.get("id") or 0)
        if cid > 0 and cid not in used_ids:
            return cid
    return 0


def exit_desire_room(
    session_id: int,
    *,
    conn: Any = None,
) -> dict[str, Any]:
    """Delete ephemeral partners, restore full pre-entry player/clock/physical/party state, and collapse realm."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return {"exited": False, "origin_location": "", "origin_node_id": ""}
    from mechanics.world.locations.realms import collapse_dynamic_realm

    def _run(c: Any) -> dict[str, Any]:
        snapshot = get_desire_room_snapshot(eff_sid, conn=c)
        d_state = get_desire_room_state(eff_sid, conn=c)
        row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        sess = dict(row) if row else {}

        entered_turn = int((snapshot or {}).get("entered_turn") or d_state.get("entered_turn") or 1)
        purge_desire_room_ephemeral_partners(
            eff_sid,
            list(d_state.get("partner_npc_ids") or []),
            list(d_state.get("partner_names") or []),
            entered_turn,
            conn=c,
        )

        if not isinstance(snapshot, dict) or not snapshot:
            db.update_session(
                eff_sid,
                nearby_enemies=[],
                extra={"in_desire_room": False, "desire_room_entered_turn": None, "desire_room_state": None},
            )
            collapse_dynamic_realm(eff_sid, DESIRE_ROOM_REALM_ID, conn=c)
            return {
                "exited": True,
                "origin_location": str(sess.get("current_location") or ""),
                "origin_node_id": str(sess.get("current_node_id") or ""),
            }

        fallback_cid = int(sess.get("character_id") or 0)
        sess_chars: list[dict[str, Any]] = []
        for cid in _collect_party_char_ids(eff_sid, sess, conn=c):
            ch_row = c.execute("SELECT id, user_id, name FROM characters WHERE id = ?", (cid,)).fetchone()
            if ch_row:
                sess_chars.append(dict(ch_row))

        used_ids: set[int] = set()
        for c_snap in snapshot.get("characters") or []:
            if not isinstance(c_snap, dict):
                continue
            target_cid = _match_snapshot_char_id(c_snap, sess_chars, fallback_cid, used_ids)
            if target_cid > 0:
                used_ids.add(target_cid)
                db.restore_character_sim_state(target_cid, c_snap, conn=c)

        # Clear any ephemeral partner actor/garment rows cleanly before restoring exact snapshot
        c.execute("DELETE FROM actor_garments WHERE session_id = ?", (eff_sid,))
        c.execute("DELETE FROM actor_physical_states WHERE session_id = ?", (eff_sid,))
        phys_snap = copy.deepcopy(snapshot.get("physical_state") or {})
        if isinstance(phys_snap, dict):
            _persist_phys_state_full(eff_sid, phys_snap, conn=c)

        origin_node_id = str(snapshot.get("origin_node_id") or "")
        origin_location = str(snapshot.get("origin_location") or "")
        origin_focal = str(snapshot.get("origin_focal_point") or "")
        origin_day = int(snapshot.get("origin_day") or 1)
        origin_min = int(snapshot.get("origin_minute") if snapshot.get("origin_minute") is not None else 480)
        origin_awake = int(snapshot.get("origin_awake_minutes") or 0)
        origin_cal_json = snapshot.get("origin_calendar_state_json")
        origin_party_npcs = copy.deepcopy(snapshot.get("origin_party_npcs") or [])
        origin_temp_comps = copy.deepcopy(snapshot.get("origin_temporary_companions") or [])
        origin_curr_npcs = copy.deepcopy(snapshot.get("origin_current_npcs") or [])
        origin_partner = snapshot.get("origin_dialogue_partner")
        origin_merchant = copy.deepcopy(snapshot.get("origin_merchant") or {})
        origin_img = snapshot.get("origin_scene_image_url")
        origin_extra_keys = snapshot.get("origin_extra_keys")
        if not isinstance(origin_extra_keys, dict):
            origin_extra_keys = {}

        extra_patch: dict[str, Any] = {
            "in_desire_room": False,
            "desire_room_entered_turn": None,
            "desire_room_state": None,
            "dialogue_partners": origin_extra_keys.get("dialogue_partners"),
            "npc_conversation_ledgers": origin_extra_keys.get("npc_conversation_ledgers"),
        }

        sess_kwargs: dict[str, Any] = {
            "current_node_id": origin_node_id,
            "current_location": origin_location,
            "focal_point": origin_focal,
            "current_day": origin_day,
            "current_minute": origin_min,
            "consecutive_days_awake": origin_awake,
            "party_npcs": origin_party_npcs,
            "temporary_companions_json": json.dumps(origin_temp_comps, default=str),
            "current_npcs": origin_curr_npcs,
            "dialogue_partner": origin_partner,
            "merchant": origin_merchant,
            "nearby_enemies": [],
            "combat_threat_ledger": {},
            "combat_boss_telegraph": {},
            "scene_image_url": origin_img,
            "extra": extra_patch,
        }
        if origin_cal_json is not None:
            sess_kwargs["calendar_state_json"] = origin_cal_json

        db.update_session(eff_sid, **sess_kwargs)
        db.update_session_time(eff_sid, origin_day, origin_min, origin_awake)
        collapse_dynamic_realm(eff_sid, DESIRE_ROOM_REALM_ID, conn=c)
        return {
            "exited": True,
            "origin_location": origin_location,
            "origin_node_id": origin_node_id,
            "origin_day": origin_day,
            "origin_minute": origin_min,
            "origin_scene_image_url": origin_img,
        }

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_c:
        return _run(uow_c)
