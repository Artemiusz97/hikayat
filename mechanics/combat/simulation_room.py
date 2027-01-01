"""Debug Combat Simulation Room domain state, console choices, enemy spawning, and rollback lifecycle.

Belongs here: simulation room constants, isolated realm/room creation, raw pre-entry snapshot/restore
orchestration, deterministic 9-choice console builder, and level-scaled enemy generation.
Does not belong here: FastAPI routes (`api/`) or direct SQL schema DDL (`db/core/`).
"""
from __future__ import annotations

import copy
import json
import random
from typing import Any

import db
from localization import get_combat_sim_text

from mechanics.enemies.packs import generate_coordinated_pack, generate_enemy

from .enemies import disambiguate_enemy_list
from .loadouts import reset_combatant_cooldowns

COMBAT_SIM_REALM_ID = "realm_debug_combat_sim"
COMBAT_SIM_ROOM_ID = "room_debug_combat_sim"
COMBAT_SIM_ROOM_NAME = "Combat Simulation Room"
COMBAT_SIM_INTENT = "debug_combat_sim"

COMBAT_SIM_SPAWN_SUB_INTENTS: dict[str, tuple[str, int, int, int | None]] = {
    "combat_sim_spawn_random_1": ("random_1", 1, 1, None),
    "combat_sim_spawn_weak_1": ("weak_1", 1, 1, 1),
    "combat_sim_spawn_elite_1": ("elite_1", 1, 1, 3),
    "combat_sim_spawn_boss_1": ("boss_1", 1, 1, 5),
    "combat_sim_spawn_random_multi": ("random_multi", 3, 4, None),
    "combat_sim_spawn_weak_multi": ("weak_multi", 3, 4, 1),
    "combat_sim_spawn_elite_multi": ("elite_multi", 2, 3, 3),
}

COMBAT_SIM_SUB_INTENTS: frozenset[str] = frozenset(
    {
        "combat_sim_enter",
        "combat_sim_exit",
        "combat_sim_restore",
        *COMBAT_SIM_SPAWN_SUB_INTENTS.keys(),
    }
)

COMBAT_SIM_PROPS: tuple[str, ...] = (
    "Tactical Control Console",
    "Reinforced Cover Barricades",
    "Reinforced Weapon Rack",
    "Scarred Sparring Automaton",
    "Vitals Reset Pod",
    "Tactical Calibration Grid",
)

COMBAT_SIM_ATMOSPHERE = (
    "A sterile white-and-slate holodeck simulation floor marked by crisp glowing calibration gridlines. "
    "Seamless reinforced walls enclose the chamber with no physical doors or windows, and a muted ventilation hum "
    "hangs beneath the faint ozone shimmer of overhead projection emitters."
)

_CONSOLE_CHOICE_SPECS: tuple[tuple[str, str, str], ...] = (
    ("combat_sim_spawn_random_1", "🎯", "spawn_random_1"),
    ("combat_sim_spawn_weak_1", "🪶", "spawn_weak_1"),
    ("combat_sim_spawn_elite_1", "🛡️", "spawn_elite_1"),
    ("combat_sim_spawn_boss_1", "👑", "spawn_boss_1"),
    ("combat_sim_spawn_random_multi", "🎲", "spawn_random_multi"),
    ("combat_sim_spawn_weak_multi", "👥", "spawn_weak_multi"),
    ("combat_sim_spawn_elite_multi", "⚔️", "spawn_elite_multi"),
    ("combat_sim_restore", "💚", "restore_label"),
    ("combat_sim_exit", "🚪", "exit_label"),
)


def is_combat_sim_node_id(node_id: Any) -> bool:
    """Return True if `node_id` refers to the debug Combat Simulation realm or room."""
    return str(node_id or "").strip() in (COMBAT_SIM_ROOM_ID, COMBAT_SIM_REALM_ID)


def is_session_in_combat_sim(session: Any, *, session_id: int | None = None) -> bool:
    """Return True if the given session dict (or session_id) is currently inside the Combat Simulation Room."""
    if isinstance(session, dict):
        if is_combat_sim_node_id(session.get("current_node_id")):
            return True
        if session.get("in_combat_sim"):
            return True
        extra = session.get("extra")
        if isinstance(extra, dict) and extra.get("in_combat_sim"):
            return True
        raw_extra = session.get("extra_json")
        if isinstance(raw_extra, str) and "in_combat_sim" in raw_extra:
            try:
                parsed = json.loads(raw_extra)
                if isinstance(parsed, dict) and parsed.get("in_combat_sim"):
                    return True
            except (json.JSONDecodeError, TypeError, ValueError):
                pass
        return False
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return False
    meta = db.get_session_meta(eff_sid)
    return is_session_in_combat_sim(meta) if isinstance(meta, dict) else False


def get_combat_sim_snapshot(session_id: int, *, conn: Any = None) -> dict[str, Any] | None:
    """Load the persisted pre-entry rollback snapshot from the simulation realm node."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return None
    from mechanics.world.locations.realms import parse_node_state_json

    if conn is not None:
        node = db.get_world_node_tx(eff_sid, COMBAT_SIM_REALM_ID, conn=conn)
    else:
        node = db.get_world_node(eff_sid, COMBAT_SIM_REALM_ID)
    if not isinstance(node, dict):
        return None
    st = parse_node_state_json(node)
    snap = st.get("combat_sim_snapshot")
    return copy.deepcopy(snap) if isinstance(snap, dict) else None


def build_combat_sim_console_choices(language: str = "en") -> list[dict[str, Any]]:
    """Build the exact 9 deterministic localized Combat Simulation Room console choices."""
    choices: list[dict[str, Any]] = []
    for sub_intent, icon, text_key in _CONSOLE_CHOICE_SPECS:
        label = f"{icon} {get_combat_sim_text(text_key, language)}"
        choices.append(
            {
                "id": f"sim_{sub_intent}",
                "label": label,
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": COMBAT_SIM_INTENT,
                "sub_intent": sub_intent,
                "is_phase2_choice": True,
                "_priority_slot": True,
                "is_combat_sim_choice": True,
                "action_lens": "room",
            }
        )
    return choices


def _extract_party_char_dicts(party: list | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for entry in party or []:
        if isinstance(entry, (tuple, list)) and entry and isinstance(entry[0], dict):
            out.append(entry[0])
        elif isinstance(entry, dict):
            out.append(entry)
    return out


def generate_combat_sim_enemies(
    sub_intent: str,
    party: list | None,
    scenario: str,
    chapter: int = 1,
    *,
    language: str = "en",
    session_id: int | None = None,
    current_minute: int = 720,
) -> list[dict[str, Any]]:
    """Generate scenario-appropriate enemies scaled to party average level (±1) for the simulation room."""
    spec = COMBAT_SIM_SPAWN_SUB_INTENTS.get(str(sub_intent or "").strip())
    if spec is None:
        raise ValueError(f"Unknown combat simulation spawn sub_intent: {sub_intent}")
    _spawn_kind, min_c, max_c, tier_spec = spec

    party_dicts = _extract_party_char_dicts(party)
    if party_dicts:
        avg_level = max(1, round(sum(max(1, int(c.get("level") or 1)) for c in party_dicts) / len(party_dicts)))
    else:
        avg_level = max(1, int(chapter or 1))

    count = random.randint(min_c, max_c)
    enemies: list[dict[str, Any]] = []
    if count >= 2 and tier_spec is None:
        pack = generate_coordinated_pack(
            scenario or "fantasy",
            biome=COMBAT_SIM_ROOM_NAME,
            party_level=avg_level,
            party_size=max(1, len(party_dicts)),
            chapter=max(1, int(chapter or 1)),
            language=language or "en",
            current_minute=int(720 if current_minute is None else current_minute),
        )
        for e_obj in pack[:max_c]:
            e_obj["is_combat_sim_enemy"] = True
            enemies.append(e_obj)

    while len(enemies) < count:
        enemy_level = max(1, avg_level + random.randint(-1, 1))
        eff_tier = tier_spec if tier_spec is not None else random.randint(1, 4)
        e_obj = generate_enemy(
            scenario=scenario or "fantasy",
            location=COMBAT_SIM_ROOM_NAME,
            biome=COMBAT_SIM_ROOM_NAME,
            chapter=max(1, int(chapter or 1)),
            exact_level=enemy_level,
            exact_tier=eff_tier,
            language=language or "en",
            player_level=avg_level,
            current_minute=int(720 if current_minute is None else current_minute),
        )
        e_obj["is_combat_sim_enemy"] = True
        enemies.append(e_obj)

    if count >= 2 and tier_spec is not None:
        pack_hp_mult = 0.88 if count == 2 else 0.75
        for e_obj in enemies:
            scaled_hp = max(25, int(round(int(e_obj.get("max_hp") or 50) * pack_hp_mult)))
            e_obj["max_hp"] = scaled_hp
            e_obj["hp"] = scaled_hp

    disambiguated = disambiguate_enemy_list(enemies)
    # Guarantee unique display names even if a unique-looking name rolled twice
    seen_names: dict[str, int] = {}
    final_list: list[dict[str, Any]] = []
    for e_obj in disambiguated:
        nm = str(e_obj.get("name") or "Adversary").strip()
        low = nm.lower()
        seen_names[low] = seen_names.get(low, 0) + 1
        if seen_names[low] > 1:
            e_obj["name"] = f"{nm} #{seen_names[low]}"
        final_list.append(e_obj)
    return final_list


def _collect_party_char_ids(session_id: int, sess: dict[str, Any], conn: Any = None) -> list[int]:
    ids: list[int] = []
    seen: set[int] = set()

    lead_cid = int(sess.get("character_id") or 0)
    if lead_cid > 0 and lead_cid not in seen:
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


def enter_combat_sim_room(
    session_id: int,
    turn_number: int = 1,
    *,
    conn: Any = None,
) -> dict[str, Any]:
    """Snapshot party state, spawn the isolated hidden simulation realm/room, and teleport the session inside.

    Idempotent: if a simulation realm snapshot already exists for `session_id`, returns it unchanged.
    """
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        raise ValueError("Valid session_id is required to enter the Combat Simulation Room.")
    from mechanics.characters.physical_state import materialize_session_physical_state
    from mechanics.world.locations.realms import DEFAULT_REALM_RULES, get_node_realm_id_in_memory

    def _run(c: Any) -> dict[str, Any]:
        existing = get_combat_sim_snapshot(eff_sid, conn=c)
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
        for cid in char_ids:
            cs = db.snapshot_character_sim_state(cid, conn=c)
            if cs is not None:
                char_snapshots.append(cs)

        phys_state = materialize_session_physical_state(eff_sid, conn=c)
        origin_extra_combat = {
            k: copy.deepcopy(origin_extra[k])
            for k in ("player_resonance_pips", "_active_constructs")
            if k in origin_extra
        }
        raw_origin_dps = origin_extra.get("dialogue_partners")
        if isinstance(raw_origin_dps, list) and raw_origin_dps:
            origin_dialogue_partners = [str(p).strip() for p in raw_origin_dps if str(p or "").strip()]
        elif isinstance(sess.get("dialogue_partner"), str) and sess["dialogue_partner"].strip():
            _raw_dp_s = sess["dialogue_partner"].strip()
            if _raw_dp_s.startswith("["):
                _decoded_dp = _parse_json_field(_raw_dp_s, [])
                origin_dialogue_partners = [str(p).strip() for p in _decoded_dp if str(p or "").strip()] if isinstance(_decoded_dp, list) else [_raw_dp_s]
            else:
                origin_dialogue_partners = [_raw_dp_s]
        else:
            origin_dialogue_partners = []
        raw_origin_rep = origin_extra.get("latest_combat_report")
        origin_latest_combat_report = (
            copy.deepcopy(raw_origin_rep) if isinstance(raw_origin_rep, dict) else None
        )

        snapshot: dict[str, Any] = {
            "entered_turn": int(turn_number or 1),
            "origin_node_id": origin_node_id,
            "origin_location": str(sess.get("current_location") or ""),
            "origin_focal_point": str(sess.get("focal_point") or ""),
            "origin_realm_id": origin_realm_id,
            "origin_current_npcs": origin_current_npcs,
            "origin_choices": _parse_json_field(sess.get("choices_json"), []),
            "origin_dialogue_partner": sess.get("dialogue_partner"),
            "origin_dialogue_partners": origin_dialogue_partners,
            "origin_current_day": int(sess.get("current_day") or 1),
            "origin_current_minute": int(480 if sess.get("current_minute") is None else sess.get("current_minute")),
            "origin_awake_minutes": int(sess.get("consecutive_days_awake") or 0),
            "origin_party_npcs": origin_party_npcs,
            "origin_temporary_companions": origin_temp_comps,
            "origin_merchant": origin_merchant,
            "origin_scene_image_url": sess.get("scene_image_url"),
            "origin_latest_combat_report": origin_latest_combat_report,
            "origin_extra_combat": origin_extra_combat,
            "characters": char_snapshots,
            "physical_state": copy.deepcopy(phys_state) if isinstance(phys_state, dict) else {},
        }

        realm_rules = dict(DEFAULT_REALM_RULES)
        realm_rules.update(
            {
                "realm_kind": "combat_sim",
                "is_primary_realm": False,
                "is_hidden": True,
                "discovered": False,
                "comms_isolated": True,
                "npc_spillover": False,
                "time_scale": 0.0,
                "has_local_safe_hub": False,
                "exit_mode": "sim_only",
                "is_ephemeral": True,
                "restrict_companions": False,
                "ephemeral_origin_node_id": origin_node_id,
                "ephemeral_origin_realm_id": origin_realm_id,
                "created_turn": int(turn_number or 1),
                "is_combat_sim": True,
                "combat_sim_snapshot": snapshot,
            }
        )

        db.upsert_world_node_tx(
            eff_sid,
            COMBAT_SIM_REALM_ID,
            None,
            COMBAT_SIM_ROOM_NAME,
            "REALM",
            category="combat_sim",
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
            COMBAT_SIM_ROOM_ID,
            COMBAT_SIM_REALM_ID,
            COMBAT_SIM_ROOM_NAME,
            "ROOM",
            category="combat_sim",
            privacy_level="private",
            is_enclosed=1,
            is_transit_hub=0,
            access_tier="open",
            atmosphere=COMBAT_SIM_ATMOSPHERE,
            is_dynamic=1,
            state_json={
                "props": list(COMBAT_SIM_PROPS),
                "is_combat_sim": True,
                "is_hidden": True,
            },
            overwrite_on_conflict=True,
            conn=c,
        )

        db.update_session(
            eff_sid,
            current_node_id=COMBAT_SIM_ROOM_ID,
            current_location=COMBAT_SIM_ROOM_NAME,
            focal_point="",
            dialogue_partner=None,
            nearby_enemies=[],
            current_npcs=copy.deepcopy(origin_party_npcs),
            merchant={},
            combat_threat_ledger={},
            combat_boss_telegraph={},
            extra={
                "in_combat_sim": True,
                "combat_sim_entered_turn": int(turn_number or 1),
                "latest_combat_report": None,
            },
        )
        return snapshot

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_conn:
        return _run(uow_conn)


def restore_combat_sim_vitals(
    session_id: int,
    *,
    conn: Any = None,
) -> dict[str, Any]:
    """Deterministically restore full HP, MP, status effects, and cooldowns for the party inside the sim room."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return {"restored_characters": 0, "restored_companions": 0}

    def _run(c: Any) -> dict[str, Any]:
        row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        if not row:
            return {"restored_characters": 0, "restored_companions": 0}
        sess = dict(row)

        char_ids = _collect_party_char_ids(eff_sid, sess, conn=c)
        restored_chars = 0
        for cid in char_ids:
            if db.restore_character_vitals_full(cid, conn=c):
                restored_chars += 1

        def _heal_npc_list(raw_list: list[Any], *, party_only: bool = False) -> tuple[list[Any], int]:
            healed = 0
            out: list[Any] = []
            for npc in raw_list:
                if not isinstance(npc, dict):
                    out.append(npc)
                    continue
                n_copy = copy.deepcopy(npc)
                if party_only and not (n_copy.get("is_party_npc") or n_copy.get("is_companion") or n_copy.get("in_party")):
                    out.append(n_copy)
                    continue
                max_hp = max(1, int(n_copy.get("max_hp") or n_copy.get("hp") or 50))
                max_mp = max(0, int(n_copy.get("max_mp") or n_copy.get("mp") or 0))
                n_copy["hp"] = max_hp
                n_copy["max_hp"] = max_hp
                n_copy["mp"] = max_mp
                n_copy["max_mp"] = max_mp
                n_copy["status_effects"] = []
                reset_combatant_cooldowns(n_copy)
                healed += 1
                out.append(n_copy)
            return out, healed

        party_npcs = _parse_json_field(sess.get("party_npcs_json"), [])
        healed_party, cnt_party = _heal_npc_list(party_npcs, party_only=False)
        party_names_low = {str(n.get("name") or "").strip().lower() for n in healed_party if isinstance(n, dict)}

        current_npcs = _parse_json_field(sess.get("current_npcs_json"), [])
        healed_curr: list[Any] = []
        for npc in current_npcs:
            if isinstance(npc, dict) and str(npc.get("name") or "").strip().lower() in party_names_low:
                nc = copy.deepcopy(npc)
                max_hp = max(1, int(nc.get("max_hp") or nc.get("hp") or 50))
                max_mp = max(0, int(nc.get("max_mp") or nc.get("mp") or 0))
                nc["hp"] = max_hp
                nc["max_hp"] = max_hp
                nc["mp"] = max_mp
                nc["max_mp"] = max_mp
                nc["status_effects"] = []
                reset_combatant_cooldowns(nc)
                healed_curr.append(nc)
            else:
                healed_curr.append(npc)

        db.update_session(
            eff_sid,
            party_npcs=healed_party,
            current_npcs=healed_curr,
            combat_threat_ledger={},
            combat_boss_telegraph={},
            extra={
                "player_resonance_pips": {},
                "_active_constructs": [],
            },
        )
        return {"restored_characters": restored_chars, "restored_companions": cnt_party}

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_conn:
        return _run(uow_conn)


def clear_combat_sim_bout(
    session_id: int,
    *,
    conn: Any = None,
) -> dict[str, Any]:
    """Clear active simulated enemies, restore party vitals/cooldowns, and reset the 9 console choices."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        raise ValueError("Valid session_id is required.")

    def _run(c: Any) -> dict[str, Any]:
        row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        if not row:
            raise LookupError(f"Session {eff_sid} not found.")
        sess = dict(row)
        if not is_session_in_combat_sim(sess):
            raise ValueError("Not currently inside the Combat Simulation Room.")
        prev_enemies = _parse_json_field(sess.get("nearby_enemies_json"), [])
        prev_count = sum(1 for e in prev_enemies if isinstance(e, dict))
        rst_res = restore_combat_sim_vitals(eff_sid, conn=c)
        lang = str(sess.get("narration_language") or sess.get("language") or "en")
        room_nm = str(sess.get("scene_title") or get_combat_sim_text("room_name", lang))
        hist = _parse_json_field(sess.get("history_json"), [])
        hist.append(
            {
                "type": "action",
                "label": get_combat_sim_text("clear_bout_label", lang),
                "stat": "FREE",
                "tier": "free",
                "tier_label": "FREE",
                "outcome_narrative": get_combat_sim_text("clear_bout_notice", lang),
                "next_narrative": "",
                "scene_title": room_nm,
                "location": COMBAT_SIM_ROOM_NAME,
                "is_combat_sim": True,
            }
        )
        console_choices = build_combat_sim_console_choices(lang)
        db.save_session_scene(
            eff_sid,
            room_nm,
            str(sess.get("narrative") or ""),
            console_choices,
            hist,
            nearby_enemies=[],
            combat_threat_ledger={},
            combat_boss_telegraph={},
        )
        db.update_session(eff_sid, extra={"latest_combat_report": None, "combat_round": None})
        return {
            "cleared_enemies": prev_count,
            "restored": rst_res,
            "choices": console_choices,
        }

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_conn:
        return _run(uow_conn)


def spawn_combat_sim_bout_instant(
    session_id: int,
    sub_intent: str,
    *,
    conn: Any = None,
) -> dict[str, Any]:
    """Generate and stage simulated enemies immediately with zero LLM calls."""
    eff_sid = int(session_id or 0)
    clean_sub = str(sub_intent or "").strip()
    if eff_sid <= 0:
        raise ValueError("Valid session_id is required.")
    if clean_sub not in COMBAT_SIM_SPAWN_SUB_INTENTS:
        raise ValueError(f"Unknown combat simulation spawn sub_intent: {sub_intent}")

    def _run(c: Any) -> dict[str, Any]:
        row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        if not row:
            raise LookupError(f"Session {eff_sid} not found.")
        sess = dict(row)
        if not is_session_in_combat_sim(sess):
            raise ValueError("Not currently inside the Combat Simulation Room.")
        lang = str(sess.get("narration_language") or sess.get("language") or "en")
        scenario = str(sess.get("scenario") or "fantasy")
        chapter = int(sess.get("current_chapter") or 1)
        curr_min = int(720 if sess.get("current_minute") is None else sess.get("current_minute"))

        party_dicts: list[dict[str, Any]] = []
        for cid in _collect_party_char_ids(eff_sid, sess, conn=c):
            ch_row = c.execute("SELECT * FROM characters WHERE id = ?", (cid,)).fetchone()
            if ch_row:
                party_dicts.append(dict(ch_row))
        for p_npc in _parse_json_field(sess.get("party_npcs_json"), []):
            if isinstance(p_npc, dict):
                party_dicts.append(p_npc)

        enemies = generate_combat_sim_enemies(
            clean_sub,
            party_dicts,
            scenario,
            chapter,
            language=lang,
            session_id=eff_sid,
            current_minute=curr_min,
        )
        enemy_names_str = ", ".join(str(e.get("name") or "Adversary") for e in enemies)
        notice = get_combat_sim_text("instant_spawn_notice", lang).format(enemies=enemy_names_str)
        room_nm = str(sess.get("scene_title") or get_combat_sim_text("room_name", lang))
        hist = _parse_json_field(sess.get("history_json"), [])
        hist.append(
            {
                "type": "action",
                "label": get_combat_sim_text(clean_sub.replace("combat_sim_", ""), lang),
                "stat": "FREE",
                "tier": "free",
                "tier_label": "FREE",
                "outcome_narrative": notice,
                "next_narrative": "",
                "scene_title": room_nm,
                "location": COMBAT_SIM_ROOM_NAME,
                "is_combat_sim": True,
            }
        )
        db.update_session(
            eff_sid,
            nearby_enemies=enemies,
            combat_threat_ledger={},
            combat_boss_telegraph={},
            dialogue_partner=None,
            history_json=json.dumps(hist, default=str),
            extra={"latest_combat_report": None, "combat_round": None},
        )
        return {
            "enemies": enemies,
            "notice": notice,
            "language": lang,
        }

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_conn:
        return _run(uow_conn)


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


def exit_combat_sim_room(
    session_id: int,
    *,
    conn: Any = None,
) -> dict[str, Any]:
    """Roll back full pre-entry character/inventory/physical/party state, remove sim realm, and return to origin."""
    eff_sid = int(session_id or 0)
    if eff_sid <= 0:
        return {"exited": False, "origin_location": "", "origin_node_id": ""}
    from mechanics.characters.physical_state import sync_state_dict_to_db
    from mechanics.world.locations.realms import collapse_dynamic_realm

    def _run(c: Any) -> dict[str, Any]:
        snapshot = get_combat_sim_snapshot(eff_sid, conn=c)
        row = c.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        sess = dict(row) if row else {}

        if not isinstance(snapshot, dict) or not snapshot:
            db.update_session(
                eff_sid,
                nearby_enemies=[],
                combat_threat_ledger={},
                combat_boss_telegraph={},
                extra={"in_combat_sim": False, "combat_sim_entered_turn": None, "latest_combat_report": None},
            )
            collapse_dynamic_realm(eff_sid, COMBAT_SIM_REALM_ID, conn=c)
            return {
                "exited": True,
                "origin_location": str(sess.get("current_location") or ""),
                "origin_node_id": str(sess.get("current_node_id") or ""),
                "origin_choices": [],
                "origin_latest_combat_report": None,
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

        phys_snap = snapshot.get("physical_state")
        if isinstance(phys_snap, dict) and isinstance(phys_snap.get("actors"), dict):
            sync_state_dict_to_db(eff_sid, phys_snap, conn=c)

        origin_node_id = str(snapshot.get("origin_node_id") or "")
        origin_location = str(snapshot.get("origin_location") or "")
        origin_focal = str(snapshot.get("origin_focal_point") or "")
        origin_party_npcs = copy.deepcopy(snapshot.get("origin_party_npcs") or [])
        origin_temp_comps = copy.deepcopy(snapshot.get("origin_temporary_companions") or [])
        origin_curr_npcs = copy.deepcopy(snapshot.get("origin_current_npcs") or [])
        origin_partner = snapshot.get("origin_dialogue_partner")
        origin_merchant = copy.deepcopy(snapshot.get("origin_merchant") or {})
        origin_img = snapshot.get("origin_scene_image_url")
        origin_extra_combat = snapshot.get("origin_extra_combat")
        if not isinstance(origin_extra_combat, dict):
            origin_extra_combat = {}
        origin_dps = snapshot.get("origin_dialogue_partners")
        if isinstance(origin_dps, list):
            restored_dps = [str(p).strip() for p in origin_dps if str(p or "").strip()]
        elif isinstance(origin_partner, str) and origin_partner.strip():
            restored_dps = [origin_partner.strip()]
        else:
            restored_dps = []
        raw_origin_report = snapshot.get("origin_latest_combat_report")
        origin_latest_report = (
            copy.deepcopy(raw_origin_report) if isinstance(raw_origin_report, dict) else None
        )
        has_origin_choices = "origin_choices" in snapshot and isinstance(snapshot.get("origin_choices"), list)
        origin_choices = copy.deepcopy(snapshot.get("origin_choices") or []) if has_origin_choices else []

        extra_patch: dict[str, Any] = {
            "in_combat_sim": False,
            "combat_sim_entered_turn": None,
            "player_resonance_pips": origin_extra_combat.get("player_resonance_pips"),
            "_active_constructs": origin_extra_combat.get("_active_constructs"),
            "dialogue_partners": restored_dps if restored_dps else None,
            "latest_combat_report": origin_latest_report,
        }

        sess_kwargs: dict[str, Any] = {
            "current_node_id": origin_node_id,
            "current_location": origin_location,
            "focal_point": origin_focal,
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
        if has_origin_choices:
            sess_kwargs["choices"] = copy.deepcopy(origin_choices)

        db.update_session(eff_sid, **sess_kwargs)
        if "origin_current_day" in snapshot and "origin_current_minute" in snapshot:
            db.update_session_time(
                eff_sid,
                int(snapshot.get("origin_current_day") or 1),
                int(480 if snapshot.get("origin_current_minute") is None else snapshot.get("origin_current_minute")),
                int(snapshot.get("origin_awake_minutes") or 0),
            )

        collapse_dynamic_realm(eff_sid, COMBAT_SIM_REALM_ID, conn=c)
        return {
            "exited": True,
            "origin_location": origin_location,
            "origin_node_id": origin_node_id,
            "origin_choices": origin_choices,
            "origin_latest_combat_report": origin_latest_report,
        }

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_conn:
        return _run(uow_conn)
