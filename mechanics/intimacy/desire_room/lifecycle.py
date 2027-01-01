"""Lifecycle, snapshot/restore, phase jumps, stamina reset, and full rollback for Room of Desires."""
from __future__ import annotations

import copy
import json
from typing import Any

import db
from mechanics.characters.physical_state import (
    SLOT_BOTTOM,
    SLOT_FOOTWEAR,
    SLOT_OUTERWEAR,
    SLOT_TOP,
    SLOT_UNDER_BOTTOM,
    SLOT_UNDER_TOP,
    STATE_DISHEVELED,
    STATE_DISPLACED,
    STATE_NONE,
    STATE_REMOVED,
    STATE_WORN,
    _infer_initial_undergarments_state,
    canonical_actor_key,
    materialize_session_physical_state,
    resolve_canonical_wardrobe,
    sync_state_dict_to_db,
)
from mechanics.intimacy.intimate_excitement.engine import default_intimacy_flow

from .constants import (
    DESIRE_ROOM_DEFAULT_NAME,
    DESIRE_ROOM_ENTRY_ATMOSPHERE,
    DESIRE_ROOM_LOUNGE_NODE_ID,
    DESIRE_ROOM_NODE_ID,
    DESIRE_ROOM_NODE_IDS,
    DESIRE_ROOM_REALM_ID,
    DESIRE_ROOM_THEME_ENTRY_STAGE,
    DESIRE_ROOM_THEMES,
    resolve_desire_room_display_name,
)
from .partners import _all_disclosure_flags, list_eligible_desire_summon_contacts, spawn_desire_room_partners
from .venues import setup_velvet_lounge_nodes, sync_lounge_bystanders_in_npcs, teardown_velvet_lounge_nodes


def is_desire_room_node_id(node_id: Any) -> bool:
    """Return True if `node_id` refers to any Debug Room of Desires realm or node."""
    return str(node_id or "").strip() in DESIRE_ROOM_NODE_IDS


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


def _save_desire_room_snapshot_tx(session_id: int, snapshot: dict[str, Any], *, conn: Any) -> None:
    """Persist an updated `desire_room_snapshot` dict onto `DESIRE_ROOM_REALM_ID`."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return
    from mechanics.world.locations.realms import parse_node_state_json

    node = db.get_world_node_tx(eff_sid, DESIRE_ROOM_REALM_ID, conn=conn)
    if not isinstance(node, dict):
        return
    st = parse_node_state_json(node)
    st["desire_room_snapshot"] = copy.deepcopy(snapshot)
    conn.execute(
        "UPDATE world_nodes SET state_json = ? WHERE session_id = ? AND node_id = ?",
        (json.dumps(st, default=str), eff_sid, DESIRE_ROOM_REALM_ID),
    )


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
            """SELECT c.id FROM sessions s
               JOIN characters c ON (
                   s.character_id = c.id
                   OR c.active_session_id = s.id
                   OR (s.host_user_id = c.user_id AND c.is_active = 1)
               )
               WHERE s.id = ?
               ORDER BY CASE WHEN s.character_id = c.id THEN 0 WHEN c.active_session_id = s.id THEN 1 ELSE 2 END, c.id DESC
               LIMIT 1""",
            (int(session_id),),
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


def _load_primary_player_char(session_id: int, sess: dict[str, Any], *, conn: Any = None) -> dict[str, Any]:
    """Load the primary player character dict for `session_id` without assuming `characters.session_id`."""
    cids = _collect_party_char_ids(session_id, sess, conn=conn)
    if cids and conn is not None:
        row = conn.execute("SELECT * FROM characters WHERE id = ?", (cids[0],)).fetchone()
        if row:
            return dict(row)
    return dict(db.get_session_player_character(sess or session_id) or {})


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
    from mechanics.world.presence.schedule_blocks import get_time_block_key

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
            for k in ("dialogue_partners", "npc_conversation_ledgers", "met_npc_names")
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
            "origin_choices": _parse_json_field(sess.get("choices_json"), []),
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
            "summoned_contact_ids": [],
            "bystanders_enabled": True,
            "active_venue": "room",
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
                "is_private_intimate": True,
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
                    from mechanics.characters.physical_state import is_tactical_or_outdoor_accessory

                    a_copy = copy.deepcopy(a_v)
                    a_copy["posture"] = "lying flat on bed"
                    a_copy["posture_qualifier"] = ""
                    a_copy["holding"] = "Empty hands"
                    if not a_copy.get("canonical_outfit") and isinstance(a_copy.get("clothing"), dict):
                        a_copy["canonical_outfit"] = copy.deepcopy(a_copy["clothing"])
                    if isinstance(a_copy.get("clothing"), dict):
                        c_copy = a_copy["clothing"]
                        for acc_slot in ("gloves", "footwear", "head", "face"):
                            raw_acc = str(c_copy.get(acc_slot) or "").strip()
                            if (
                                raw_acc
                                and raw_acc.lower() not in ("none", "n/a", "removed")
                                and not raw_acc.lower().startswith("removed")
                                and is_tactical_or_outdoor_accessory(acc_slot, raw_acc)
                            ):
                                c_copy[acc_slot] = "Removed"
                    kept_actors[a_k] = a_copy
                    break
            if not kept_actors:
                kept_actors[p_name] = {
                    "actor_type": "pc",
                    "posture": "lying flat on bed",
                    "posture_qualifier": "",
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
    target_nid = DESIRE_ROOM_LOUNGE_NODE_ID if t_norm == "lounge" else DESIRE_ROOM_NODE_ID
    display_name = resolve_desire_room_display_name(
        t_norm,
        player_gender=player_gender,
        language=language,
        node_id=target_nid,
    )
    props = list(spec.get("props") or ())
    atmo = str(spec.get("atmosphere") or DESIRE_ROOM_ENTRY_ATMOSPHERE)

    def _run(c: Any) -> dict[str, Any]:
        if t_norm == "lounge":
            setup_velvet_lounge_nodes(eff_sid, language=language, conn=c)
        else:
            teardown_velvet_lounge_nodes(eff_sid, conn=c)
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
                    "is_private_intimate": True,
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
        d_state["active_venue"] = "lounge" if t_norm == "lounge" else "room"
        d_state["bystanders_enabled"] = True
        if not d_state.get("player_gender"):
            d_state["player_gender"] = player_gender
        save_desire_room_state(eff_sid, d_state, conn=c)

        db.update_session(
            eff_sid,
            current_node_id=target_nid,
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
    """Spawn room partners and lock active Romantic Prelude / Soft Romance dialogue state."""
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
        d_state["summoned_contact_ids"] = []
        save_desire_room_state(eff_sid, d_state, conn=c)

        entry_stage = DESIRE_ROOM_THEME_ENTRY_STAGE.get(theme, "S1")
        entry_key = "soft_romance" if entry_stage == "S1" else "charged"
        entry_heat = 35 if entry_stage == "S1" else 65
        entry_meter = 0 if entry_stage == "S1" else 25
        entry_status = "Warming Up" if entry_stage == "S1" else "Sensual Warmth"

        phys_after = materialize_session_physical_state(eff_sid, conn=c)
        if not isinstance(phys_after, dict):
            phys_after = {}
        phys_after["intimate_contact"] = "none"
        phys_after["intimacy_flow"] = {
            "stage": entry_stage,
            "stage_key": entry_key,
            "romantic_heat": entry_heat,
            "round_number": 1,
            "last_spotlight_npc": "",
            "last_s0_bid_turn": 0,
            "active_bid": None,
            "partner_stages": {pn.strip().lower(): entry_stage for pn in p_names},
        }
        exc_after = dict(phys_after.get("excitement") or {})
        exc_after["bar_visible"] = True
        exc_after["active"] = False
        exc_after["stage"] = entry_stage
        exc_after["stage_key"] = entry_key
        exc_after["current_partners"] = list(p_names)
        exc_actors: dict[str, dict[str, Any]] = {}
        p_pc_name = str((player_char or {}).get("name") or "").strip()
        if not p_pc_name:
            for ak, av in (phys_after.get("actors") or {}).items():
                if isinstance(av, dict) and str(av.get("actor_type") or "") in ("pc", "player"):
                    p_pc_name = ak
                    break
        actor_actions_after = dict(phys_after.get("actor_actions") or {}) if isinstance(phys_after.get("actor_actions"), dict) else {}
        if p_pc_name:
            exc_actors[p_pc_name] = {"meter": entry_meter, "delta": 0, "status": entry_status}
            actor_actions_after[canonical_actor_key(p_pc_name)] = "Flirting closely"
        for pn in p_names:
            exc_actors[pn] = {"meter": entry_meter, "delta": 0, "status": entry_status}
            actor_actions_after[canonical_actor_key(pn)] = "Flirting closely"
        phys_after["actor_actions"] = actor_actions_after
        exc_after["actors"] = exc_actors
        phys_after["excitement"] = exc_after
        _persist_phys_state_full(eff_sid, phys_after, conn=c)

        eff_npcs = list(spawned)
        if theme == "lounge":
            s_row = c.execute(
                "SELECT current_node_id, language, narration_language FROM sessions WHERE id = ?",
                (eff_sid,),
            ).fetchone()
            curr_nid = str((s_row["current_node_id"] if s_row else "") or DESIRE_ROOM_LOUNGE_NODE_ID)
            curr_lang = str((s_row["narration_language"] if s_row else "") or (s_row["language"] if s_row else "") or "en")
            eff_npcs = sync_lounge_bystanders_in_npcs(
                spawned,
                current_node_id=curr_nid,
                bystanders_enabled=bool(d_state.get("bystanders_enabled", True)),
                language=curr_lang,
            )

        db.update_session(
            eff_sid,
            current_npcs=eff_npcs,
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
    """Deterministically transition Room of Desires excitement, garments, and timers to a target stage."""
    from .sandbox import apply_desire_room_stage_switch

    res = apply_desire_room_stage_switch(
        session_id,
        jump_kind,
        player_char=player_char,
        session=session,
        conn=conn,
    )
    return dict(res.get("physical_state") or {})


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
    from .sandbox import reset_desire_room_stamina_sandbox

    res = reset_desire_room_stamina_sandbox(session_id, conn=conn)
    return dict(res.get("physical_state") or {})


def _reinsert_table_rows_tx(table_name: str, rows: list[dict[str, Any]], *, conn: Any) -> None:
    """Re-insert exact backed-up row dicts into `table_name`."""
    for row_d in rows or []:
        if not isinstance(row_d, dict) or not row_d:
            continue
        cols = list(row_d.keys())
        ph = ",".join("?" for _ in cols)
        col_sql = ",".join(cols)
        conn.execute(
            f"INSERT OR REPLACE INTO {table_name} ({col_sql}) VALUES ({ph})",
            [row_d[c] for c in cols],
        )


def _backup_summoned_contact_tx(
    session_id: int,
    orig_npc_id: str,
    *,
    conn: Any,
) -> dict[str, Any]:
    """Snapshot real campaign contact rows byte-for-byte before dream boosting."""
    eff_sid = int(session_id or 0)
    nid_raw = str(orig_npc_id or "").strip()
    nid_low = nid_raw.lower()
    if eff_sid <= 0 or not nid_low or nid_low.startswith("desire_"):
        return {}

    snapshot = get_desire_room_snapshot(eff_sid, conn=conn)
    if not isinstance(snapshot, dict):
        snapshot = {}
    backups = snapshot.setdefault("summoned_contacts_backup", {})
    if not isinstance(backups, dict):
        backups = {}
        snapshot["summoned_contacts_backup"] = backups

    if nid_low in backups and isinstance(backups[nid_low], dict):
        return backups[nid_low]

    canon_nid = str(db.canon_social_npc_id(nid_raw) or nid_raw).strip().lower()
    nid_pair = list(dict.fromkeys([nid_low, canon_nid]))
    ph_pair = ",".join("?" for _ in nid_pair)

    contact_rows = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM contacts WHERE session_id = ? AND lower(npc_id) = ? ORDER BY character_id DESC",
            (eff_sid, nid_low),
        ).fetchall()
    ]
    if not contact_rows:
        contact_rows = [
            dict(r)
            for r in conn.execute(
                f"SELECT * FROM contacts WHERE session_id = ? AND lower(npc_id) IN ({ph_pair}) ORDER BY character_id DESC",
                [eff_sid] + nid_pair,
            ).fetchall()
        ]
    actual_nid = str((contact_rows[0] if contact_rows else {}).get("npc_id") or nid_raw)
    c_name = str((contact_rows[0] if contact_rows else {}).get("name") or "")

    composure_rows = [
        dict(r)
        for r in conn.execute(
            f"SELECT * FROM npc_social_composure WHERE session_id = ? AND lower(npc_id) IN ({ph_pair})",
            [eff_sid] + nid_pair,
        ).fetchall()
    ]
    social_daily_rows = [
        dict(r)
        for r in conn.execute(
            f"SELECT * FROM character_social_daily WHERE session_id = ? AND lower(npc_id) IN ({ph_pair})",
            [eff_sid] + nid_pair,
        ).fetchall()
    ]
    topic_state_rows = [
        dict(r)
        for r in conn.execute(
            f"SELECT * FROM social_topic_states WHERE session_id = ? AND lower(npc_id) IN ({ph_pair})",
            [eff_sid] + nid_pair,
        ).fetchall()
    ]

    entry = {
        "npc_id": actual_nid,
        "contact_name": c_name,
        "contact_rows": contact_rows,
        "composure_rows": composure_rows,
        "social_daily_rows": social_daily_rows,
        "topic_state_rows": topic_state_rows,
    }
    backups[nid_low] = entry
    _save_desire_room_snapshot_tx(eff_sid, snapshot, conn=conn)
    return entry


def _restore_summoned_contacts_backup_tx(
    session_id: int,
    entered_turn: int,
    *,
    conn: Any,
    only_npc_ids: list[str] | None = None,
) -> list[str]:
    """Restore backed-up campaign contacts byte-for-byte and strip ONLY dream-turn rows (`>= entered_turn`)."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return []
    snapshot = get_desire_room_snapshot(eff_sid, conn=conn)
    if not isinstance(snapshot, dict):
        return []
    backups = snapshot.get("summoned_contacts_backup")
    if not isinstance(backups, dict) or not backups:
        return []

    only_low = {str(x).strip().lower() for x in (only_npc_ids or []) if str(x).strip()} if only_npc_ids is not None else None
    target_keys = [k for k in list(backups.keys()) if only_low is None or k.lower() in only_low]
    if not target_keys:
        return []

    min_turn = max(1, int(entered_turn or 1))
    all_nids_low: list[str] = []
    all_names_low: list[str] = []
    for bk_k in target_keys:
        ent = backups.get(bk_k)
        if not isinstance(ent, dict):
            continue
        raw_nid = str(ent.get("npc_id") or bk_k).strip().lower()
        canon_nid = str(db.canon_social_npc_id(raw_nid) or raw_nid).strip().lower()
        all_nids_low.extend([raw_nid, canon_nid])
        c_nm = str(ent.get("contact_name") or "").strip().lower()
        if c_nm:
            all_names_low.extend([c_nm, canonical_actor_key(c_nm)])

    scope_keys = list(dict.fromkeys([k for k in (all_nids_low + all_names_low) if k]))
    if scope_keys:
        ph_s = ",".join("?" for _ in scope_keys)
        conn.execute(
            f"DELETE FROM intimate_events WHERE session_id = ? AND turn_number >= ? "
            f"AND (lower(character_id) IN ({ph_s}) OR lower(partner_id) IN ({ph_s}) OR lower(partner_name) IN ({ph_s}))",
            [eff_sid, min_turn] + scope_keys + scope_keys + scope_keys,
        )
        conn.execute(
            f"DELETE FROM contact_dossier_discoveries WHERE session_id = ? AND discovered_turn >= ? AND lower(npc_id) IN ({ph_s})",
            [eff_sid, min_turn] + scope_keys,
        )
        conn.execute(
            f"DELETE FROM npc_memories WHERE session_id = ? AND turn_index >= ? AND lower(npc_name) IN ({ph_s})",
            [eff_sid, min_turn] + scope_keys,
        )
        conn.execute(
            f"DELETE FROM social_ties WHERE session_id = ? AND started_turn >= ? "
            f"AND (lower(person_a_key) IN ({ph_s}) OR lower(person_b_key) IN ({ph_s}))",
            [eff_sid, min_turn] + scope_keys + scope_keys,
        )

    restored_ids: list[str] = []
    for bk_k in target_keys:
        ent = backups.get(bk_k)
        if not isinstance(ent, dict):
            continue
        raw_nid = str(ent.get("npc_id") or bk_k).strip().lower()
        canon_nid = str(db.canon_social_npc_id(raw_nid) or raw_nid).strip().lower()
        nid_pair = list(dict.fromkeys([raw_nid, canon_nid]))
        ph_p = ",".join("?" for _ in nid_pair)

        conn.execute("DELETE FROM contacts WHERE session_id = ? AND lower(npc_id) = ?", (eff_sid, raw_nid))
        _reinsert_table_rows_tx("contacts", list(ent.get("contact_rows") or []), conn=conn)

        for tbl, r_key in (
            ("npc_social_composure", "composure_rows"),
            ("character_social_daily", "social_daily_rows"),
            ("social_topic_states", "topic_state_rows"),
        ):
            conn.execute(f"DELETE FROM {tbl} WHERE session_id = ? AND lower(npc_id) IN ({ph_p})", [eff_sid] + nid_pair)
            _reinsert_table_rows_tx(tbl, list(ent.get(r_key) or []), conn=conn)

        restored_ids.append(str(ent.get("npc_id") or bk_k))
        if only_low is not None:
            backups.pop(bk_k, None)

    if only_low is not None:
        _save_desire_room_snapshot_tx(eff_sid, snapshot, conn=conn)
    db.invalidate_uow_cache()
    return restored_ids


def _resolve_summoned_wardrobe(
    contact_row: dict[str, Any],
    *,
    scenario: str,
    session_id: int,
) -> dict[str, str]:
    """Build clean canonical wardrobe string map for a summoned campaign contact."""
    wardrobe = resolve_canonical_wardrobe(contact_row, scen_key=scenario or "fantasy", session_id=session_id)
    u_top_def, u_bot_def = _infer_initial_undergarments_state(contact_row, scenario or "fantasy", session_id=session_id)
    out: dict[str, str] = {}
    for slot in (SLOT_OUTERWEAR, SLOT_TOP, SLOT_BOTTOM, SLOT_UNDER_TOP, SLOT_UNDER_BOTTOM, SLOT_FOOTWEAR):
        info = wardrobe.get(slot) if isinstance(wardrobe.get(slot), dict) else {}
        st = str(info.get("state") or STATE_NONE).strip().lower()
        nm = str(info.get("item_name") or "").strip()
        if st == STATE_NONE:
            if slot == SLOT_UNDER_TOP and u_top_def and not nm:
                out[slot] = u_top_def
            elif slot == SLOT_UNDER_BOTTOM and u_bot_def and not nm:
                out[slot] = u_bot_def
            else:
                out[slot] = nm or STATE_NONE
        elif nm and st != STATE_WORN:
            out[slot] = f"{st} ({nm})"
        else:
            out[slot] = nm or STATE_WORN
    return out


def summon_campaign_contact_into_desire_room(
    session_id: int,
    contact_npc_id: str,
    *,
    player_char: dict[str, Any] | None = None,
    turn_number: int = 1,
    language: str = "en",
    conn: Any = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Safely dream-boost an eligible campaign contact to 300/romantic in-place with pre-summon backup."""
    eff_sid = int(session_id or 0)
    nid_req = str(contact_npc_id or "").strip()
    if eff_sid <= 0 or not nid_req:
        raise ValueError("Valid session_id and contact_npc_id required.")

    def _run(c: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        s_row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        if not s_row:
            raise LookupError(f"Session {eff_sid} not found.")
        sess = dict(s_row)
        d_state = get_desire_room_state(eff_sid, session=sess, conn=c)
        scenario = str(sess.get("scenario") or "fantasy")
        eff_lang = str(language or sess.get("narration_language") or sess.get("language") or "en")

        pc = dict(player_char) if isinstance(player_char, dict) else None
        if pc is None:
            pc = _load_primary_player_char(eff_sid, sess, conn=c)

        eligible = list_eligible_desire_summon_contacts(eff_sid, player_char=pc, session=sess, conn=c)
        matched_elig = next(
            (item for item in eligible if str(item.get("npc_id") or "").strip().lower() == nid_req.lower()),
            None,
        )
        if not matched_elig:
            raise ValueError(f"Contact {nid_req!r} is not eligible to be summoned into the Room of Desires.")

        orig_npc_id = str(matched_elig["npc_id"])
        entered_turn = int(d_state.get("entered_turn") or turn_number or 1)

        prior_summoned = [
            str(x).strip().lower()
            for x in (d_state.get("summoned_contact_ids") or [])
            if str(x).strip() and str(x).strip().lower() != orig_npc_id.lower()
        ]
        if prior_summoned:
            _restore_summoned_contacts_backup_tx(eff_sid, entered_turn, conn=c, only_npc_ids=prior_summoned)
        purge_desire_room_ephemeral_partners(
            eff_sid,
            [x for x in (d_state.get("partner_npc_ids") or []) if str(x).strip().lower().startswith("desire_")],
            [],
            entered_turn,
            conn=c,
            protected_npc_ids=[orig_npc_id],
        )

        _backup_summoned_contact_tx(eff_sid, orig_npc_id, conn=c)

        c_rows = c.execute(
            "SELECT * FROM contacts WHERE session_id = ? AND lower(npc_id) = ? ORDER BY character_id DESC",
            (eff_sid, orig_npc_id.lower()),
        ).fetchall()
        if not c_rows:
            raise LookupError(f"Contact {orig_npc_id!r} not found.")
        primary_c = dict(c_rows[0])
        c_name = str(primary_c.get("name") or orig_npc_id).strip()
        basic = _parse_json_field(primary_c.get("basic_info_json"), {})
        app = _parse_json_field(primary_c.get("appearance_json"), {})
        prof = _parse_json_field(primary_c.get("intimate_profile_json"), {})

        disc_flags = _all_disclosure_flags()
        prof.update(disc_flags)
        prof["disclosure_flags"] = {**dict(prof.get("disclosure_flags") or {}), **disc_flags}
        app.update(disc_flags)

        c.execute(
            "UPDATE contacts SET relationship_score = 300, track = 'romantic', "
            "intimate_profile_json = ?, appearance_json = ? "
            "WHERE session_id = ? AND lower(npc_id) = ?",
            (json.dumps(prof, default=str), json.dumps(app, default=str), eff_sid, orig_npc_id.lower()),
        )

        theme = str(d_state.get("theme") or "normal").strip().lower()
        entry_stage = DESIRE_ROOM_THEME_ENTRY_STAGE.get(theme, "S1")
        entry_key = "soft_romance" if entry_stage == "S1" else "charged"
        entry_heat = 35 if entry_stage == "S1" else 65
        entry_meter = 0 if entry_stage == "S1" else 25
        entry_status = "Warming Up" if entry_stage == "S1" else "Sensual Warmth"
        init_drive_state = "wants_romance" if entry_stage == "S1" else "lustful"
        init_drive_heat = 45 if theme == "moon" else (50 if entry_stage == "S1" else 75)

        from mechanics.world.presence.schedule_blocks import get_time_block_key

        curr_day = int(sess.get("current_day") or 1)
        curr_min_raw = sess.get("current_minute")
        curr_min = int(480 if curr_min_raw is None else curr_min_raw)
        block_key = get_time_block_key(curr_min)
        db.upsert_npc_drive_state(
            eff_sid,
            orig_npc_id,
            {
                "state": init_drive_state,
                "s0_drive": "none",
                "day": curr_day,
                "block_key": block_key,
                "heat": init_drive_heat,
                "cooldown_until_block": "",
                "confession_cooldown_until_day": 0,
                "phone_prime": "none",
                "phone_prime_day": 0,
                "last_bid_turn": 0,
            },
            turn_updated=int(turn_number or sess.get("turn_count") or 1),
            conn=c,
        )

        phys = materialize_session_physical_state(eff_sid, conn=c)
        if not isinstance(phys, dict):
            phys = {}
        actors = dict(phys.get("actors") or {})
        p_name = str(pc.get("name") or "").strip()
        kept_actors: dict[str, Any] = {}
        for ak, av in actors.items():
            if isinstance(av, dict) and (
                str(av.get("actor_type") or "").lower() in ("pc", "player")
                or (p_name and ak.strip().lower() == p_name.lower())
            ):
                kept_actors[ak] = copy.deepcopy(av)
        wardrobe_map = _resolve_summoned_wardrobe(
            {**primary_c, "basic_info": basic, "appearance": app},
            scenario=scenario,
            session_id=eff_sid,
        )
        posture = "sitting close on the velvet banquette" if theme == "lounge" else "kneeling close on the bed"
        kept_actors[c_name] = {
            "actor_type": "npc",
            "posture": posture,
            "posture_qualifier": "",
            "current_action": "Flirting closely",
            "holding": "Empty hands",
            "stance": "Warm & Affectionate",
            "composure": "composed",
            "is_wet": False,
            "is_bloodied": False,
            "climax_count": 0,
            "in_refractory": False,
            "tether_type": "none",
            "tether_partner": "",
            "clothing": copy.deepcopy(wardrobe_map),
            "canonical_outfit": wardrobe_map,
        }
        phys["actors"] = kept_actors
        phys["intimate_contact"] = "none"
        phys["climax_state"] = {"player_climaxed": False, "partner_climaxed": False, "partner_climaxes": {c_name: False}}
        phys["refractory_until_minute"] = None
        phys["refractory_until_turn"] = 0
        phys["intimacy_flow"] = {
            "stage": entry_stage,
            "stage_key": entry_key,
            "romantic_heat": entry_heat,
            "round_number": 1,
            "last_spotlight_npc": "",
            "last_s0_bid_turn": 0,
            "active_bid": None,
            "partner_stages": {c_name.strip().lower(): entry_stage},
        }
        actor_actions_sum = dict(phys.get("actor_actions") or {}) if isinstance(phys.get("actor_actions"), dict) else {}
        if p_name:
            actor_actions_sum[canonical_actor_key(p_name)] = "Flirting closely"
        actor_actions_sum[canonical_actor_key(c_name)] = "Flirting closely"
        phys["actor_actions"] = actor_actions_sum
        exc_actors: dict[str, dict[str, Any]] = {}
        if p_name:
            exc_actors[p_name] = {"meter": entry_meter, "delta": 0, "status": entry_status}
        exc_actors[c_name] = {"meter": entry_meter, "delta": 0, "status": entry_status}
        phys["excitement"] = {
            "bar_visible": True,
            "active": False,
            "stage": entry_stage,
            "stage_key": entry_key,
            "current_partners": [c_name],
            "actors": exc_actors,
        }
        _clear_refractory_badges_on_party(eff_sid, sess, pc, conn=c)
        _persist_phys_state_full(eff_sid, phys, conn=c)
        db.uow_cache_set(("phys_state", eff_sid), phys)

        npc_entry = {
            "name": c_name,
            "npc_id": orig_npc_id,
            "gender": str(primary_c.get("gender") or basic.get("gender") or "female"),
            "race": str(primary_c.get("race") or basic.get("race") or "Human"),
            "role": str(basic.get("role") or ""),
            "disposition": "friendly",
            "description": str(basic.get("description") or ""),
            "appearance": app,
            "is_desire_room_partner": True,
            "is_summoned_contact": True,
            "desire_room_theme": theme,
            "visible_drive_state": init_drive_state,
        }
        curr_nid = str(sess.get("current_node_id") or DESIRE_ROOM_NODE_ID)
        eff_npcs: list[dict[str, Any]] = [npc_entry]
        if theme == "lounge":
            eff_npcs = sync_lounge_bystanders_in_npcs(
                eff_npcs,
                current_node_id=curr_nid,
                bystanders_enabled=bool(d_state.get("bystanders_enabled", True)),
                language=eff_lang,
            )

        d_state["phase"] = "active"
        d_state["count_key"] = "summon_contact"
        d_state["partner_names"] = [c_name]
        d_state["partner_npc_ids"] = [orig_npc_id]
        d_state["summoned_contact_ids"] = [orig_npc_id]
        save_desire_room_state(eff_sid, d_state, conn=c)

        db.invalidate_uow_cache()
        db.update_session(
            eff_sid,
            current_npcs=eff_npcs,
            dialogue_partner=c_name,
            extra={"dialogue_partners": [c_name]},
        )
        return eff_npcs, d_state

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_c:
        return _run(uow_c)


def reroll_desire_room(
    session_id: int,
    *,
    player_char: dict[str, Any] | None = None,
    language: str = "en",
    conn: Any = None,
) -> dict[str, Any]:
    """Reset the active Desire Room back to room selection while preserving the outer waking snapshot."""
    from .sandbox import _restore_actor_canonical_clothing

    _ = language
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        raise ValueError("Valid session_id required to reroll Room of Desires.")

    def _run(c: Any) -> dict[str, Any]:
        s_row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        if not s_row:
            raise LookupError(f"Session {eff_sid} not found.")
        sess = dict(s_row)
        snapshot = get_desire_room_snapshot(eff_sid, conn=c) or {}
        d_state = get_desire_room_state(eff_sid, session=sess, conn=c)
        entered_turn = int(snapshot.get("entered_turn") or d_state.get("entered_turn") or 1)

        _restore_summoned_contacts_backup_tx(eff_sid, entered_turn, conn=c)
        purge_desire_room_ephemeral_partners(
            eff_sid,
            list(d_state.get("partner_npc_ids") or []),
            list(d_state.get("partner_names") or []),
            entered_turn,
            conn=c,
        )
        if isinstance(snapshot, dict) and snapshot:
            snapshot["summoned_contacts_backup"] = {}
            _save_desire_room_snapshot_tx(eff_sid, snapshot, conn=c)

        teardown_velvet_lounge_nodes(eff_sid, conn=c)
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
                "is_private_intimate": True,
                "is_desire_room": True,
                "is_hidden": True,
            },
            overwrite_on_conflict=True,
            conn=c,
        )

        pc = dict(player_char) if isinstance(player_char, dict) else None
        if pc is None:
            pc = _load_primary_player_char(eff_sid, sess, conn=c)
        p_name = str(pc.get("name") or "").strip()

        phys = materialize_session_physical_state(eff_sid, conn=c)
        if not isinstance(phys, dict):
            phys = {}
        actors = dict(phys.get("actors") or {})
        kept_actors: dict[str, Any] = {}
        for ak, av in actors.items():
            if isinstance(av, dict) and (
                str(av.get("actor_type") or "").lower() in ("pc", "player")
                or (p_name and ak.strip().lower() == p_name.lower())
            ):
                p_copy = copy.deepcopy(av)
                p_copy["clothing"] = _restore_actor_canonical_clothing(p_copy)
                p_copy["posture"] = "lying flat on bed"
                p_copy["posture_qualifier"] = ""
                p_copy["composure"] = "composed"
                p_copy["is_wet"] = False
                p_copy["climax_count"] = 0
                p_copy["in_refractory"] = False
                kept_actors[ak] = p_copy
                break
        phys["actors"] = kept_actors
        phys["props"] = {"Plush Bed": "intact"}
        phys["intimate_contact"] = "none"
        phys["intimacy_flow"] = default_intimacy_flow()
        phys["excitement"] = {"bar_visible": False, "active": False, "stage": "S0", "stage_key": "social", "actors": {}}
        phys["climax_state"] = {"player_climaxed": False, "partner_climaxed": False, "partner_climaxes": {}}
        phys["refractory_until_minute"] = None
        phys["refractory_until_turn"] = 0
        _clear_refractory_badges_on_party(eff_sid, sess, pc, conn=c)
        _persist_phys_state_full(eff_sid, phys, conn=c)
        db.uow_cache_set(("phys_state", eff_sid), phys)

        next_state = {
            "phase": "choose_room",
            "theme": "",
            "count_key": "",
            "species_key": "",
            "partner_names": [],
            "partner_npc_ids": [],
            "summoned_contact_ids": [],
            "bystanders_enabled": True,
            "active_venue": "room",
            "player_gender": str(d_state.get("player_gender") or pc.get("gender") or "male"),
            "entered_turn": entered_turn,
        }
        save_desire_room_state(eff_sid, next_state, conn=c)
        db.invalidate_uow_cache()
        db.update_session(
            eff_sid,
            current_node_id=DESIRE_ROOM_NODE_ID,
            current_location=DESIRE_ROOM_DEFAULT_NAME,
            focal_point="",
            current_npcs=[],
            dialogue_partner=None,
            extra={"dialogue_partners": []},
        )
        return next_state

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
    protected_npc_ids: list[str] | None = None,
    protected_names: list[str] | None = None,
) -> None:
    """Remove generated ephemeral (`desire_*`) social/intimacy/memory rows while never deleting real contacts."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return
    min_turn = max(1, int(entered_turn or 1))

    prot_ids_low = {str(x).strip().lower() for x in (protected_npc_ids or []) if str(x).strip()}
    prot_names_low = {str(x).strip().lower() for x in (protected_names or []) if str(x).strip()}
    snapshot = get_desire_room_snapshot(eff_sid, conn=conn) or {}
    for bk_k, bk_ent in (snapshot.get("summoned_contacts_backup") or {}).items():
        prot_ids_low.add(str(bk_k).strip().lower())
        if isinstance(bk_ent, dict):
            b_nid = str(bk_ent.get("npc_id") or "").strip().lower()
            b_nm = str(bk_ent.get("contact_name") or "").strip().lower()
            if b_nid:
                prot_ids_low.add(b_nid)
                prot_ids_low.add(str(db.canon_social_npc_id(b_nid) or b_nid).strip().lower())
            if b_nm:
                prot_names_low.add(b_nm)
                prot_names_low.add(canonical_actor_key(b_nm))

    real_rows = conn.execute(
        "SELECT lower(npc_id) AS nid, lower(name) AS nm FROM contacts "
        "WHERE session_id = ? AND lower(npc_id) NOT LIKE 'desire\\_%' ESCAPE '\\'",
        (eff_sid,),
    ).fetchall()
    for rr in real_rows:
        rnid = str(rr["nid"] or "").strip()
        rnm = str(rr["nm"] or "").strip()
        if rnid:
            prot_ids_low.add(rnid)
            prot_ids_low.add(str(db.canon_social_npc_id(rnid) or rnid).strip().lower())
        if rnm:
            prot_names_low.add(rnm)
            prot_names_low.add(canonical_actor_key(rnm))

    eph_ids_low = [
        str(x).strip().lower()
        for x in (partner_npc_ids or [])
        if str(x).strip().lower().startswith("desire_") and str(x).strip().lower() not in prot_ids_low
    ]
    safe_names_low = [
        str(x).strip().lower()
        for idx_p, x in enumerate(partner_names or [])
        if str(x).strip()
        and str(x).strip().lower() not in prot_names_low
        and canonical_actor_key(x) not in prot_names_low
        and (
            idx_p >= len(partner_npc_ids or [])
            or str((partner_npc_ids or [])[idx_p] or "").strip().lower().startswith("desire_")
        )
    ]
    safe_canon_ids = [
        canonical_actor_key(n)
        for n in safe_names_low
        if canonical_actor_key(n) and canonical_actor_key(n) not in prot_ids_low and canonical_actor_key(n) not in prot_names_low
    ]
    all_keys_low = list(dict.fromkeys([k for k in (eph_ids_low + safe_names_low + safe_canon_ids) if k]))

    if eph_ids_low:
        ph_e = ",".join("?" for _ in eph_ids_low)
        conn.execute(
            f"DELETE FROM contacts WHERE session_id = ? AND lower(npc_id) IN ({ph_e}) AND lower(npc_id) LIKE 'desire\\_%' ESCAPE '\\'",
            [eff_sid] + eph_ids_low,
        )
    if all_keys_low:
        ph_k = ",".join("?" for _ in all_keys_low)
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
    conn.execute("DELETE FROM households WHERE session_id = ? AND lower(household_key) LIKE '%\\_desire\\_%' ESCAPE '\\'", (eff_sid,))
    conn.execute("DELETE FROM school_directory WHERE session_id = ? AND lower(npc_id) LIKE 'desire\\_%' ESCAPE '\\'", (eff_sid,))
    if safe_names_low:
        ph_sn = ",".join("?" for _ in safe_names_low)
        sd_params: list[Any] = [eff_sid] + safe_names_low
        sd_sql = f"DELETE FROM school_directory WHERE session_id = ? AND lower(sibling_name) IN ({ph_sn})"
        if prot_ids_low:
            ph_pi = ",".join("?" for _ in prot_ids_low)
            sd_sql += f" AND lower(npc_id) NOT IN ({ph_pi})"
            sd_params.extend(sorted(prot_ids_low))
        if prot_names_low:
            ph_pn = ",".join("?" for _ in prot_names_low)
            sd_sql += f" AND lower(name) NOT IN ({ph_pn})"
            sd_params.extend(sorted(prot_names_low))
        conn.execute(sd_sql, sd_params)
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
        restored_summoned = _restore_summoned_contacts_backup_tx(eff_sid, entered_turn, conn=c)
        purge_desire_room_ephemeral_partners(
            eff_sid,
            list(d_state.get("partner_npc_ids") or []),
            list(d_state.get("partner_names") or []),
            entered_turn,
            conn=c,
            protected_npc_ids=restored_summoned,
        )

        if not isinstance(snapshot, dict) or not snapshot:
            fb_extra_patch: dict[str, Any] = {
                "in_desire_room": False,
                "desire_room_entered_turn": None,
                "desire_room_state": None,
            }
            fb_ex = _parse_json_field(sess.get("extra_json"), {})
            fb_met = fb_ex.get("met_npc_names")
            fb_drop = {
                str(n).strip().lower()
                for n in (d_state.get("partner_names") or [])
                if str(n or "").strip()
            }
            if isinstance(fb_met, list) and fb_drop:
                fb_extra_patch["met_npc_names"] = [
                    m for m in fb_met
                    if str(m or "").strip().lower() not in fb_drop
                ]
            db.update_session(
                eff_sid,
                nearby_enemies=[],
                extra=fb_extra_patch,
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
            "met_npc_names": origin_extra_keys.get("met_npc_names"),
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
        has_origin_choices = "origin_choices" in snapshot and isinstance(snapshot.get("origin_choices"), list)
        origin_choices = copy.deepcopy(snapshot.get("origin_choices") or []) if has_origin_choices else []
        if has_origin_choices:
            sess_kwargs["choices"] = copy.deepcopy(origin_choices)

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
            "origin_choices": origin_choices,
        }

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_c:
        return _run(uow_c)
