"""Non-intimate physical state transitions, location resets, wardrobe grounding, and choice reconciliation.

Belongs here: `_PhysicalReductionContext`, `_extract_char_uid`, `_is_actor_soiled_snapshot`, location transition setup, scene actor grounding, combat mutual exclusion, downed/deceased/loot/redress/restraint sync, and post-turn choice reconciliation.
Does not belong here: excitement meter calculations or climax/refractory handling (`physical_intimacy.py`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any, Mapping, Optional

import db
import game_engine

log = logging.getLogger(__name__)
from content import scenario_data
from game_engine.prompts.turn_context import TurnExecutionContext
from mechanics.characters.physical_state import (
    _infer_initial_undergarments_state,
    find_player_actor_key,
    handle_location_transition,
    is_erotic_intimate_contact,
    match_actor_key,
    merge_physical_state_updates,
    restore_equipped_outfit,
)
from mechanics.characters.wardrobe.resolver import resolve_actor_wardrobe_state
from mechanics.intimacy.intimate_excitement import (
    build_intimate_choice_blueprints,
    has_state_contradiction_in_choice,
    is_in_dialogue_movement,
    is_in_refractory_cooldown,
    merge_intimate_substantive_with_blueprints,
    reconcile_flow_on_redress_or_move,
    resolve_live_intimate_ladder_flags,
    target_intimate_slots,
)
from mechanics.narrative.scene.events import LocationChangedEvent, bus
from mechanics.world.venues.mobility import get_session_dialogue_partners

from ..helpers import is_check_success


@dataclass
class _PhysicalReductionContext:
    """Typed cross-stage state carried across physical reduction steps."""

    session_id: int
    session: dict[str, Any]
    outcome: dict[str, Any]
    party: list[Any]
    scen_key: str
    actions: list[Any]
    ctx: Optional[TurnExecutionContext] = None
    first_char_id: int = 0
    lead_char_pk: int = 0
    pre_intimate_dict: dict[str, Any] = field(default_factory=dict)
    current_phys: dict[str, Any] = field(default_factory=dict)
    phys_updates: dict[str, Any] = field(default_factory=dict)
    old_loc: str = ""
    new_loc: str = ""
    w_new_day: int = 1
    w_new_min: int = 480
    w_old_day: int = 1
    w_old_min: int = 480
    w_skip_mins: int = 0
    w_sleep_mode: str = ""
    w_old_nid: str = ""
    w_new_nid: str = ""
    contacts_by_name: dict[str, dict[str, Any]] = field(default_factory=dict)
    all_session_contacts: list[dict[str, Any]] = field(default_factory=list)
    wardrobe_npcs_by_name: dict[str, dict[str, Any]] = field(default_factory=dict)
    wardrobe_witness_candidates: list[dict[str, Any]] = field(default_factory=list)
    wardrobe_session: dict[str, Any] = field(default_factory=dict)
    pre_soiled_names: set[str] = field(default_factory=set)
    updated_phys: dict[str, Any] = field(default_factory=dict)
    newly_soiled_names: set[str] = field(default_factory=set)
    is_combat: bool = False
    dps: list[str] = field(default_factory=list)
    partner: str = ""
    player_name: str = "Hero"
    lead_char: Optional[dict[str, Any]] = None
    defer_in_person_ts: bool = False
    pending_in_person_ts_npcs: list[str] = field(default_factory=list)
    w_cal_ctx: Any = None
    nodes_by_id: Optional[Mapping[str, Any]] = None
    stage_cover_dirty: bool = False
    meta_pose_actors: set[str] = field(default_factory=set)
    meta_action_actors: set[str] = field(default_factory=set)


def _extract_char_uid(entry, fallback_sess=None):
    if not entry:
        return None
    char = entry[0] if isinstance(entry, (tuple, list)) else entry
    if isinstance(char, dict):
        uid = char.get("user_id") or char.get("id")
        if uid:
            return uid
    if isinstance(entry, (tuple, list)) and len(entry) > 1 and isinstance(entry[1], int):
        return entry[1]
    if fallback_sess and isinstance(fallback_sess, dict):
        host_uid = fallback_sess.get("host_user_id")
        if host_uid:
            return host_uid
    return None


def _is_actor_soiled_snapshot(a_entry: Any) -> bool:
    if not isinstance(a_entry, dict):
        return False
    if a_entry.get("is_wet") or a_entry.get("is_bloodied"):
        return True
    c_map = a_entry.get("clothing")
    if isinstance(c_map, dict):
        probe = " ".join(str(v) for v in c_map.values()).lower()
        return any(tok in probe for tok in ("disheveled", "pulled_aside", "torn", "soaked", "stained"))
    return False


def apply_location_and_wardrobe_setup(pctx: _PhysicalReductionContext) -> None:
    """Resolve turn time/location metadata, wardrobe rosters, and location transitions."""
    # 1. Location Transition: if location changed, transition the state FIRST
    # (purges old location-bound room props and resets travel postures before merging new scene state)
    pctx.old_loc = str(pctx.outcome.get("_old_location") or (pctx.session.get("current_location", "") if pctx.session else ""))
    pctx.new_loc = pctx.outcome.get("location") or pctx.old_loc
    _w_time_info = pctx.outcome.get("_time_info") if isinstance(pctx.outcome, dict) and isinstance(pctx.outcome.get("_time_info"), dict) else {}
    _w_sleep_info = pctx.outcome.get("_sleep_info") if isinstance(pctx.outcome, dict) and isinstance(pctx.outcome.get("_sleep_info"), dict) else {}
    pctx.w_new_day = int((pctx.session.get("current_day") if pctx.session else 1) or 1)
    pctx.w_new_min = int((pctx.session.get("current_minute") if pctx.session and pctx.session.get("current_minute") is not None else 480))
    pctx.w_old_day = int(_w_time_info.get("old_day") or _w_sleep_info.get("old_day") or pctx.w_new_day)
    pctx.w_old_min = int(
        _w_time_info["old_minute"]
        if _w_time_info.get("old_minute") is not None
        else (_w_sleep_info["old_minute"] if _w_sleep_info.get("old_minute") is not None else pctx.w_new_min)
    )
    pctx.w_skip_mins = max(
        [int((a.get("skip_minutes") or 0) if isinstance(a, dict) else 0) for a in (pctx.actions or [])] + [0]
    )
    pctx.w_sleep_mode = ""
    for _wa in (pctx.actions or []):
        if isinstance(_wa, dict) and _wa.get("sleep_mode"):
            pctx.w_sleep_mode = str(_wa["sleep_mode"]).strip().lower()
            break
    if not pctx.w_sleep_mode and _w_sleep_info:
        pctx.w_sleep_mode = "nap" if "nap_minutes" in _w_sleep_info else "sleep"

    pctx.w_old_nid = str(pctx.outcome.get("_old_node_id") or (pctx.session.get("current_node_id") if pctx.session else "") or "")
    pctx.w_new_nid = str(pctx.outcome.get("current_node_id") or pctx.outcome.get("node_id") or pctx.outcome.get("new_node_id") or "")
    if not pctx.w_new_nid and pctx.session_id and pctx.new_loc and pctx.new_loc != pctx.old_loc:
        try:
            pctx.w_new_nid = str(db.resolve_node_id_from_location(pctx.session_id, pctx.new_loc) or "")
        except Exception:
            pctx.w_new_nid = ""
    if not pctx.w_new_nid:
        pctx.w_new_nid = pctx.w_old_nid

    pctx.contacts_by_name = {}
    pctx.all_session_contacts = []
    _roster_rows: list = []
    pctx.wardrobe_npcs_by_name = {}
    pctx.wardrobe_witness_candidates = []
    _active_commitments: list = []
    if pctx.session_id:
        try:
            _c_primary = db.get_contacts(pctx.session_id, pctx.first_char_id, resolve_relations=False, ensure_scene=False) or []
            _c_extra = (
                db.get_contacts(pctx.session_id, pctx.lead_char_pk, resolve_relations=False, ensure_scene=False) or []
                if (pctx.lead_char_pk and pctx.lead_char_pk != pctx.first_char_id)
                else []
            )
            _seen_c_keys: set[str] = set()
            for _sc in list(_c_primary) + list(_c_extra):
                if not isinstance(_sc, dict):
                    continue
                _ckey = str(_sc.get("npc_id") or _sc.get("name") or _sc.get("id") or "").strip().lower()
                if _ckey and _ckey in _seen_c_keys:
                    continue
                if _ckey:
                    _seen_c_keys.add(_ckey)
                pctx.all_session_contacts.append(_sc)
                if _sc.get("name"):
                    pctx.contacts_by_name[str(_sc["name"]).strip().lower()] = _sc
        except Exception:
            pctx.all_session_contacts = []
        try:
            _roster_rows = db.get_world_roster(pctx.session_id, include_legacy_rosters=False) or []
            for _rr in _roster_rows:
                if isinstance(_rr, dict) and _rr.get("name"):
                    pctx.wardrobe_npcs_by_name[str(_rr["name"]).strip().lower()] = _rr
        except Exception:
            _roster_rows = []
        pctx.wardrobe_npcs_by_name.update(pctx.contacts_by_name)
        pctx.wardrobe_witness_candidates = list(pctx.all_session_contacts) + [
            r
            for r in _roster_rows
            if isinstance(r, dict) and str(r.get("name") or "").strip().lower() not in pctx.contacts_by_name
        ]
        try:
            _active_commitments = db.get_active_commitments(pctx.session_id) or []
        except Exception:
            _active_commitments = []

    pctx.wardrobe_session = dict(pctx.session or {})
    if pctx.session_id:
        pctx.wardrobe_session["id"] = pctx.session_id
    pctx.wardrobe_session["scenario_key"] = pctx.scen_key
    pctx.wardrobe_session["_active_commitments"] = _active_commitments
    if pctx.wardrobe_session.get("active_incursion") is None and pctx.session_id and scenario_data.is_anomalous_incursions_scenario(pctx.scen_key):
        try:
            from mechanics.world.events.anomalous import get_active_incursion_at_location
            pctx.wardrobe_session["active_incursion"] = get_active_incursion_at_location(
                pctx.session_id,
                location_str=pctx.new_loc,
                node_id=pctx.w_new_nid,
                current_minute=pctx.w_new_min,
            )
        except Exception:
            pctx.wardrobe_session["active_incursion"] = None

    _gv = getattr(pctx.ctx, "graph_view", None) or getattr(pctx.ctx, "spatial_graph", None)
    _gv_nodes = getattr(_gv, "nodes_by_id", None) if _gv is not None else None
    if isinstance(_gv_nodes, Mapping):
        pctx.nodes_by_id = _gv_nodes

    _phys_loc_changed = bool(
        (pctx.new_loc != pctx.old_loc)
        or (pctx.w_old_nid and pctx.w_new_nid and pctx.w_old_nid != pctx.w_new_nid)
    )
    if _phys_loc_changed:
        retained = set(get_session_dialogue_partners(pctx.session))
        for p_npc in ((pctx.session.get("party_npcs") or []) if pctx.session else []):
            if isinstance(p_npc, dict) and p_npc.get("name"):
                retained.add(p_npc["name"])
        for npc in (pctx.outcome.get("npcs_present") or []):
            if isinstance(npc, dict) and npc.get("name"):
                retained.add(npc["name"])
            elif isinstance(npc, str) and npc.strip():
                retained.add(npc.strip())
        pctx.current_phys = handle_location_transition(
            pctx.current_phys,
            party=pctx.party,
            retained_names=retained,
            session_id=pctx.session_id,
            session=pctx.session,
            old_loc=pctx.old_loc,
            new_loc=pctx.new_loc,
            old_node_id=pctx.w_old_nid,
            new_node_id=pctx.w_new_nid,
            nodes_by_id=pctx.nodes_by_id,
            actions=pctx.actions,
        )
        party_uids = [
            (char["user_id"] if isinstance(char, dict) else char[0]["user_id"])
            for char in pctx.party if char and (isinstance(char, dict) or (isinstance(char, (tuple, list)) and len(char) > 0 and isinstance(char[0], dict)))
        ]
        bus.publish(LocationChangedEvent(
            session_id=pctx.session_id,
            old_location=pctx.old_loc,
            new_location=pctx.new_loc,
            party_uids=party_uids,
            actions=pctx.actions or []
        ))

    pctx.pre_soiled_names = {
        str(k).strip().lower()
        for k, v in ((pctx.current_phys.get("actors") if isinstance(pctx.current_phys, dict) else {}) or {}).items()
        if _is_actor_soiled_snapshot(v)
    }


def merge_and_ground_scene_actors(pctx: _PhysicalReductionContext) -> None:
    """Merge physical updates, remove departing NPCs, and ground new scene arrivals."""
    # 2. Merge delta updates from this turn (postures, clothing, props in the new room, intimate stage)
    _allowed_node_props = None
    if pctx.session_id and pctx.w_new_nid:
        try:
            from mechanics.characters.physical_state.defaults import resolve_node_canonical_props
            _resolved_np = resolve_node_canonical_props(pctx.session_id, pctx.w_new_nid, pctx.scen_key)
            if _resolved_np:
                _allowed_node_props = _resolved_np
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            _allowed_node_props = None
    pctx.updated_phys = merge_physical_state_updates(
        pctx.current_phys,
        pctx.phys_updates,
        party=pctx.party,
        scen_key=pctx.scen_key,
        allowed_room_props=_allowed_node_props,
    )

    pctx.newly_soiled_names = {
        str(k).strip().lower()
        for k, v in ((pctx.updated_phys.get("actors") if isinstance(pctx.updated_phys, dict) else {}) or {}).items()
        if _is_actor_soiled_snapshot(v) and str(k).strip().lower() not in pctx.pre_soiled_names
    }

    # 3. Handle NPC departures: remove departed characters from active scene actors (never inside Room of Desires)
    departures = pctx.outcome.get("npc_departures") or []
    from mechanics.intimacy.desire_room import is_session_in_desire_room
    if departures and isinstance(departures, list) and isinstance(pctx.updated_phys.get("actors"), dict) and not is_session_in_desire_room(pctx.session):
        dep_names_lower = {str(d).strip().lower() for d in departures if d}
        pctx.updated_phys["actors"] = {
            k: v for k, v in pctx.updated_phys["actors"].items()
            if k.strip().lower() not in dep_names_lower
        }

    # 4. Ensure any new NPCs present have baseline physical grounding & resolved schedule wardrobe
    present_npcs = pctx.outcome.get("npcs_present") or []
    if isinstance(present_npcs, list) and isinstance(pctx.updated_phys.get("actors"), dict):

        for npc in present_npcs:
            if isinstance(npc, dict) and (
                npc.get("is_anomalous_entity")
                or str(npc.get("npc_type") or "").lower() == "anomaly"
                or str(npc.get("social_role_type") or "").lower() == "anomaly"
                or str(npc.get("anomalous_npc_tag") or "").lower() == "anomaly_entity"
            ):
                continue
            n_name = None
            if isinstance(npc, dict) and npc.get("name"):
                n_name = npc["name"]
            elif isinstance(npc, str) and npc.strip():
                n_name = npc.strip()
            if n_name:
                matched_k = match_actor_key(n_name, pctx.updated_phys["actors"])
                if matched_k not in pctx.updated_phys["actors"]:
                    base_c = pctx.wardrobe_npcs_by_name.get(n_name.strip().lower()) or pctx.contacts_by_name.get(n_name.strip().lower())
                    npc_obj = dict(base_c) if isinstance(base_c, dict) else {"name": n_name}
                    if isinstance(npc, dict):
                        npc_obj.update(npc)
                    try:
                        rw = resolve_actor_wardrobe_state(
                            npc_obj,
                            session=pctx.wardrobe_session,
                            scen_key=pctx.scen_key,
                            location_str=pctx.new_loc,
                            node_id=pctx.w_new_nid,
                            current_day=pctx.w_new_day,
                            current_minute=pctx.w_new_min,
                            is_colocated_with_player=True,
                            viewer_relationship=base_c,
                            active_incursion=pctx.wardrobe_session.get("active_incursion"),
                        )
                        pctx.updated_phys["actors"][n_name] = {
                            "posture": "Standing nearby",
                            "holding": "Empty hands",
                            "clothing": dict(rw["clothing"]),
                            "canonical_outfit": dict(rw["canonical_outfit"]),
                            "active_outfit_preset": rw["active_outfit_preset"],
                            "wardrobe_meta": dict(rw["wardrobe_meta"]),
                            "stance": "Neutral",
                        }
                    except Exception:
                        u_top, u_bot = _infer_initial_undergarments_state(
                            npc if isinstance(npc, dict) else {"name": n_name},
                            scen_key=pctx.scen_key,
                            session_id=pctx.session_id
                        )
                        pctx.updated_phys["actors"][n_name] = {
                            "posture": "Standing nearby",
                            "holding": "Empty hands",
                            "clothing": {
                                "top": "Clothed",
                                "bottom": "Clothed",
                                "under_top": u_top,
                                "under_bottom": u_bot,
                            },
                            "stance": "Neutral",
                        }


def apply_combat_focus_exclusion(pctx: _PhysicalReductionContext) -> None:
    """Enforce mutual exclusion between active combat focus and intimate contact, plus auto-holster/re-gear."""
    # 5. Combat vs Intimate mutual exclusion & Vitals synchronization
    prev_combat_focus = str(
        (pctx.current_phys.get("combat_focus") if isinstance(pctx.current_phys, dict) else "")
        or "none"
    ).strip().lower()
    was_in_combat = bool(prev_combat_focus and prev_combat_focus != "none")
    active_combat_enemies = game_engine.get_active_enemies(pctx.outcome) or game_engine.get_active_enemies(pctx.session)
    pctx.is_combat = bool(pctx.outcome and (pctx.outcome.get("_combat_log") or pctx.outcome.get("_enemy_attack_notice") or active_combat_enemies))
    actors = pctx.updated_phys.get("actors") if isinstance(pctx.updated_phys, dict) and isinstance(pctx.updated_phys.get("actors"), dict) else {}
    if pctx.is_combat:
        pctx.updated_phys["intimate_contact"] = "none"
        pctx.updated_phys["climax_state"] = {"partner_climaxed": False, "player_climaxed": False}
        if active_combat_enemies and isinstance(active_combat_enemies[0], dict) and active_combat_enemies[0].get("name"):
            pctx.updated_phys["combat_focus"] = f"Engaged with {active_combat_enemies[0]['name']}"
        elif not pctx.updated_phys.get("combat_focus") or pctx.updated_phys.get("combat_focus") == "none":
            pctx.updated_phys["combat_focus"] = "Active combat engagement"
        # Entering combat restores removed tactical/outdoor accessories from canonical outfit (party + companions/allies)
        if not was_in_combat and actors:
            enemy_names_low = {
                str(en.get("name") or "").strip().lower()
                for en in (active_combat_enemies or ())
                if isinstance(en, dict) and en.get("name")
            }
            for mk, act_obj in actors.items():
                if not isinstance(act_obj, dict) or mk.strip().lower() in enemy_names_low:
                    continue
                cloth_c = act_obj.get("clothing")
                canon_c = act_obj.get("canonical_outfit")
                if isinstance(cloth_c, dict) and isinstance(canon_c, dict):
                    for acc_sl in ("gloves", "head", "face", "footwear"):
                        cur_v = str(cloth_c.get(acc_sl) or "").strip().lower()
                        can_v = str(canon_c.get(acc_sl) or "").strip()
                        if cur_v.startswith("removed") and can_v and can_v.lower() not in ("none", "n/a", "removed"):
                            cloth_c[acc_sl] = can_v
    else:
        pctx.updated_phys["combat_focus"] = "none"
        # Exiting combat auto-holsters weapons to Empty hands for party & non-hostile NPCs (keeps portable/room props)
        if was_in_combat and actors:
            from mechanics.characters.physical_state import classify_holding_kind

            props_now = {str(k).strip().lower() for k in (pctx.updated_phys.get("props") or {}).keys()}
            enemy_names_low = {
                str(en.get("name") or "").strip().lower()
                for en in (active_combat_enemies or ())
                if isinstance(en, dict) and en.get("name")
            }
            for mk, act_obj in actors.items():
                if not isinstance(act_obj, dict) or mk.strip().lower() in enemy_names_low:
                    continue
                stance_c = str(act_obj.get("stance") or "").lower()
                if stance_c in ("dead", "incapacitated"):
                    continue
                h_val = str(act_obj.get("holding") or "").strip()
                if h_val and "empty hand" not in h_val.lower():
                    h_kind = classify_holding_kind(h_val, room_props=props_now)
                    if h_kind == "weapon":
                        act_obj["holding"] = "Empty hands"


def sync_downed_deceased_loot_redress_restraints(pctx: _PhysicalReductionContext) -> None:
    """Synchronize downed/deceased postures, floor loot drops, redress, and restraints."""
    # 7. Downed / 0 HP character posture synchronization
    if pctx.party and isinstance(pctx.party, list):
        for entry in pctx.party:
            char = entry[0] if isinstance(entry, (tuple, list)) else entry
            if not isinstance(char, dict) or not char.get("name"):
                continue
            c_name = char["name"]
            matched_actor = match_actor_key(c_name, pctx.updated_phys.get("actors", {}))
            if matched_actor in pctx.updated_phys.get("actors", {}):
                fresh_char = (
                    (db.get_character_by_id(char["id"], include_overrides=False) if char.get("id") else None)
                    or db.get_character(char.get("user_id", 0), session_id=pctx.session_id)
                )
                if fresh_char:
                    cur_hp = int(fresh_char.get("hp", 1) if fresh_char.get("hp") is not None else 1)
                    max_hp = int(fresh_char.get("max_hp") or max(1, cur_hp))
                    if cur_hp <= 0:
                        pctx.updated_phys["actors"][matched_actor]["posture"] = "Prone / Downed (Unconscious)"
                        pctx.updated_phys["actors"][matched_actor]["holding"] = "Dropped / Empty hands"
                        pctx.updated_phys["actors"][matched_actor]["stance"] = "Incapacitated"
                        pctx.updated_phys["actors"][matched_actor].pop("current_action", None)
                    if pctx.is_combat and cur_hp > 0 and max_hp > 0 and cur_hp * 2 <= max_hp:
                        pctx.updated_phys["actors"][matched_actor]["is_bloodied"] = 1
                    elif max_hp > 0 and cur_hp >= max_hp:
                        pctx.updated_phys["actors"][matched_actor]["is_bloodied"] = 0

    # Also synchronize recruited party companions (downed & bloodied <= 50% HP in combat)
    for p_npc in ((pctx.session.get("party_npcs") or []) if pctx.session else []):
        if isinstance(p_npc, dict) and p_npc.get("name"):
            matched_p = match_actor_key(p_npc["name"], pctx.updated_phys.get("actors", {}))
            if matched_p in pctx.updated_phys.get("actors", {}):
                raw_hp = p_npc.get("current_hp") if p_npc.get("current_hp") is not None else p_npc.get("hp", 1)
                c_hp = int(raw_hp if raw_hp is not None else 1)
                c_max_hp = int(p_npc.get("max_hp") or max(1, c_hp))
                if c_hp <= 0:
                    pctx.updated_phys["actors"][matched_p]["posture"] = "Prone / Downed (Unconscious)"
                    pctx.updated_phys["actors"][matched_p]["holding"] = "Dropped / Empty hands"
                    pctx.updated_phys["actors"][matched_p]["stance"] = "Incapacitated"
                    pctx.updated_phys["actors"][matched_p].pop("current_action", None)
                if pctx.is_combat and c_hp > 0 and c_max_hp > 0 and c_hp * 2 <= c_max_hp:
                    pctx.updated_phys["actors"][matched_p]["is_bloodied"] = 1
                elif c_max_hp > 0 and c_hp >= c_max_hp:
                    pctx.updated_phys["actors"][matched_p]["is_bloodied"] = 0

    # 8. Deceased character & fallen combatant posture synchronization
    deceased_raw = pctx.outcome.get("deceased_characters") or []
    dead_monsters_raw = pctx.outcome.get("dead_enemies") or pctx.outcome.get("dead_monsters") or []
    all_deceased = list(deceased_raw) + list(dead_monsters_raw)

    if "dropped_items" not in pctx.updated_phys:
        pctx.updated_phys["dropped_items"] = []

    for d_name in all_deceased:
        if d_name and isinstance(d_name, str):
            matched_dead = match_actor_key(d_name.strip(), pctx.updated_phys.get("actors", {}))
            if matched_dead in pctx.updated_phys.get("actors", {}):
                held = pctx.updated_phys["actors"][matched_dead].get("holding", "")
                if held and held not in ("Empty hands", "Dropped / Empty hands", "Equipped weapon"):
                    if held not in pctx.updated_phys["dropped_items"]:
                        pctx.updated_phys["dropped_items"].append(held)
                pctx.updated_phys["actors"][matched_dead]["posture"] = "Deceased / Motionless"
                pctx.updated_phys["actors"][matched_dead]["holding"] = "Dropped / Empty hands"
                pctx.updated_phys["actors"][matched_dead]["stance"] = "Dead"
                pctx.updated_phys["actors"][matched_dead].pop("current_action", None)

    # 9. Handle explicit search/loot action
    is_looting = False
    for a in pctx.actions:
        if isinstance(a, dict):
            act_text = str(a.get("label") or a.get("action") or a.get("text") or "").lower()
            if any(w in act_text for w in ("loot", "search", "gather spoils", "scavenge")):
                is_looting = True
                break
    if is_looting and pctx.updated_phys.get("dropped_items"):
        props_dict = pctx.updated_phys.setdefault("props", {})
        for item in pctx.updated_phys["dropped_items"]:
            target_k = item
            for existing_k in list(props_dict.keys()):
                if existing_k.lower() == item.lower():
                    target_k = existing_k
                    break
            props_dict[target_k] = "Dropped on the floor"
        pctx.updated_phys["dropped_items"] = []

    # 10. Handle explicit Redress / dialogue-end vs in-dialogue movement (Decision A2 & EC1)
    explicit_redress_or_end = False
    is_movement = False
    for a in pctx.actions:
        if isinstance(a, dict):
            r_intent = a.get("resolved_intent") if isinstance(a.get("resolved_intent"), dict) else {}
            if (
                a.get("sub_intent") == "redress"
                or r_intent.get("sub_intent") == "redress"
                or a.get("intent") == "redress"
                or r_intent.get("intent") == "redress"
                or a.get("ends_dialogue")
                or r_intent.get("ends_dialogue")
            ):
                explicit_redress_or_end = True
            if (
                a.get("intent") in ("movement", "travel")
                or r_intent.get("intent") in ("movement", "travel")
            ):
                is_movement = True
            act_text = f"{a.get('label', '')} {a.get('action', '')} {a.get('text', '')}".lower()
            if any(w in act_text for w in ("redress", "get dressed", "put on clothes", "don clothes")):
                explicit_redress_or_end = True
            if explicit_redress_or_end:
                break
    is_redressing = explicit_redress_or_end or is_movement
    if is_redressing:
        pctx.updated_phys = restore_equipped_outfit(pctx.updated_phys, pctx.party, scen_key=pctx.scen_key, session_id=pctx.session_id)
        pctx.updated_phys["intimate_contact"] = "none"
        has_active_dlg_pt = bool(get_session_dialogue_partners(pctx.session))
        is_relocate_move = any(
            isinstance(a, dict)
            and (
                a.get("_privacy_nudge")
                or a.get("is_privacy_nudge")
                or str((a.get("resolved_intent") or {}).get("sub_intent") or a.get("sub_intent") or "").strip().lower()
                in ("relocate_private", "relocate_discreet", "privacy_nudge")
            )
            for a in (pctx.actions or [])
        )
        in_dialogue_movement = (not explicit_redress_or_end) and (
            is_in_dialogue_movement(pctx.actions, has_active_dlg_pt) or (has_active_dlg_pt and is_relocate_move)
        )
        reconcile_flow_on_redress_or_move(pctx.updated_phys, preserve_warm_stage=in_dialogue_movement)

    # 11. Handle putting down carried burden or breaking free from physical restraint
    pctx.lead_char = pctx.party[0][0] if pctx.party and isinstance(pctx.party[0], (tuple, list)) else (pctx.party[0] if pctx.party and isinstance(pctx.party[0], dict) else None)
    if pctx.lead_char and pctx.lead_char.get("name") and pctx.updated_phys.get("actors"):
        lead_key = find_player_actor_key(pctx.updated_phys["actors"], party=pctx.party, session_id=pctx.session_id) or match_actor_key(pctx.lead_char["name"], pctx.updated_phys["actors"])
        if lead_key in pctx.updated_phys["actors"]:
            for a in pctx.actions:
                if isinstance(a, dict):
                    act_text = f"{a.get('label', '')} {a.get('action', '')} {a.get('text', '')}".lower()
                    # A. Putting down burden
                    if "put down" in act_text and any(w in act_text for w in ("carrying", "holding", "burden")):
                        old_tether = pctx.updated_phys["actors"][lead_key].pop("tether", None)
                        pctx.updated_phys["actors"][lead_key]["tether_type"] = "none"
                        pctx.updated_phys["actors"][lead_key]["tether_partner"] = ""
                        if old_tether:
                            carried_name = old_tether.replace("Carrying ", "").replace("carrying ", "").replace("holding ", "").strip()
                            if carried_name:
                                matched_c = match_actor_key(carried_name, pctx.updated_phys["actors"])
                                if matched_c in pctx.updated_phys["actors"]:
                                    pctx.updated_phys["actors"][matched_c]["posture"] = "Resting safely on the ground"
                                    pctx.updated_phys["actors"][matched_c].pop("tether", None)
                                    pctx.updated_phys["actors"][matched_c]["tether_type"] = "none"
                                    pctx.updated_phys["actors"][matched_c]["tether_partner"] = ""
                    # B. Breaking free / slipping out of restraint on check success, or companion cutting bonds
                    elif any(w in act_text for w in ("break free", "slip out", "struggle", "cut", "untie", "free bonds", "companion_free")):
                        a_check = a.get("check")
                        if any(w in act_text for w in ("companion", "cut", "untie", "help")) or is_check_success(a_check, default_if_none=True):
                            pctx.updated_phys["actors"][lead_key].pop("tether", None)
                            pctx.updated_phys["actors"][lead_key]["tether_type"] = "none"
                            pctx.updated_phys["actors"][lead_key]["tether_partner"] = ""


def _reconcile_intimacy_and_aftercare_choices(pctx: _PhysicalReductionContext) -> None:
    """Reconcile post-turn player choices and aftercare memories against updated physical state."""
    # 12. Post-turn choice reconciliation against updated_phys
    try:
        _upd_ic_str = str(pctx.updated_phys.get("intimate_contact", ""))
        _post_erotic = is_erotic_intimate_contact(_upd_ic_str)
        _pre_erotic = is_erotic_intimate_contact(str(pctx.current_phys.get("intimate_contact", "") if isinstance(pctx.current_phys, dict) else ""))
        _is_aftercare_now = "aftercare" in _upd_ic_str.lower()

        _ac_partners_list = []
        _ac_partner = ""
        if _is_aftercare_now:
            _ac_partner = pctx.partner or ""
            if not _ac_partner and " with " in _upd_ic_str:
                _ac_partner = _upd_ic_str.split(" with ", 1)[1].split("(")[0].strip()

            _raw_ac_list = list(pctx.dps) if pctx.dps else ([_ac_partner] if _ac_partner else [])
            if len(_raw_ac_list) < 2 and " with " in _upd_ic_str:
                _ic_part_raw = _upd_ic_str.split(" with ", 1)[1].split("(")[0].strip()
                _ic_split = [
                    sp.strip()
                    for chunk in _ic_part_raw.split(",")
                    for sp in chunk.split(" and ")
                    if sp.strip() and sp.strip().lower() != "partner"
                ]
                if len(_ic_split) >= 2:
                    _raw_ac_list = _ic_split
                    _ac_partner = _ic_split[0]

            for _dp_item in _raw_ac_list:
                for _chunk in str(_dp_item).split(","):
                    for _sp in _chunk.split(" and "):
                        _clean_sp = _sp.strip()
                        if _clean_sp and _clean_sp not in _ac_partners_list:
                            _ac_partners_list.append(_clean_sp)
            if _ac_partners_list and (" and " in _ac_partner or "," in _ac_partner):
                _ac_partner = _ac_partners_list[0]

            # Multi-partner episodic memory and participatory affinity distribution
            if len(_ac_partners_list) >= 2:
                if "npc_memories" not in pctx.outcome or not isinstance(pctx.outcome["npc_memories"], list):
                    pctx.outcome["npc_memories"] = []
                existing_mem_npcs = {
                    str(m.get("npc_name", "")).lower()
                    for m in pctx.outcome["npc_memories"]
                    if isinstance(m, dict)
                }
                existing_ru_npcs = {
                    str(ru.get("npc_name") or ru.get("name") or "").lower().strip()
                    for ru in (pctx.outcome.get("relationship_updates") or [])
                    if isinstance(ru, dict)
                }
                for _p_name in _ac_partners_list:
                    if _p_name.lower() not in existing_mem_npcs:
                        _other = [x for x in _ac_partners_list if x != _p_name]
                        _other_str = " and ".join(_other)
                        _fact = (
                            f"Shared intimate encounter and sweet aftercare with {pctx.player_name} and {_other_str}."
                            if _other
                            else f"Shared intimate encounter and sweet aftercare with {pctx.player_name}."
                        )
                        pctx.outcome["npc_memories"].append({
                            "npc_name": _p_name,
                            "memory_fact": _fact,
                            "sentiment_delta": 3,
                            "importance": 2,
                            "is_secret": False,
                        })
                        existing_mem_npcs.add(_p_name.lower())
                    if _p_name.lower() not in existing_ru_npcs:
                        if "relationship_updates" not in pctx.outcome or not isinstance(pctx.outcome["relationship_updates"], list):
                            pctx.outcome["relationship_updates"] = []
                        pctx.outcome["relationship_updates"].append({
                            "npc_name": _p_name,
                            "delta_score": 2,
                            "track": "platonic",
                            "reasons": ["Participated in intimate group encounter."],
                        })
                        existing_ru_npcs.add(_p_name.lower())

        _existing_choices = pctx.outcome.get("choices") if pctx.outcome.get("choices") is not None else pctx.outcome.get("next_choices")
        if isinstance(_existing_choices, list) and _existing_choices:
            if _post_erotic:
                from game_engine.choices_cleaner import clean_choices_impl
                _dlg_p = (
                    pctx.outcome.get("dialogue_partners")
                    or pctx.outcome.get("dialogue_partner")
                    or (pctx.session.get("dialogue_partners") if isinstance(pctx.session, dict) else None)
                    or (pctx.session.get("dialogue_partner") if isinstance(pctx.session, dict) else None)
                    or pctx.partner
                )
                _loc_now = (
                    pctx.outcome.get("location")
                    or pctx.outcome.get("location_update")
                    or (pctx.session.get("current_location") if isinstance(pctx.session, dict) else "")
                    or (pctx.session.get("location") if isinstance(pctx.session, dict) else "")
                    or ""
                )
                if pctx.outcome.get("_hybrid_choices_built"):
                    _reconciled = game_engine.build_hybrid_turn_choices(
                        [dict(c) if isinstance(c, dict) else c for c in _existing_choices],
                        session=pctx.session,
                        party=pctx.party,
                        result=pctx.outcome,
                        actions=pctx.actions,
                    )
                else:
                    _reconciled = clean_choices_impl(
                        None,
                        choices=[dict(c) if isinstance(c, dict) else c for c in _existing_choices],
                        scenario=pctx.scen_key,
                        location=_loc_now,
                        char=pctx.lead_char,
                        dialogue_partner=_dlg_p,
                        session_id=pctx.session_id,
                        session=pctx.session,
                    )
                if _reconciled:
                    if "choices" in pctx.outcome:
                        pctx.outcome["choices"] = _reconciled
                    if "next_choices" in pctx.outcome:
                        pctx.outcome["next_choices"] = _reconciled
            elif (_pre_erotic and not _post_erotic) or _is_aftercare_now:
                # Transitioned out of active intimacy (e.g. mutual climax -> aftercare, or disengagement):
                # Prune any leftover active climax/thrust/genital choices and offer aftercare + Redress if undressed.
                _stale_cues = (
                    "thrust", "drive deeper", "push over the edge", "push her over the edge",
                    "push him over the edge", "push them over the edge",
                    "through her tremors", "through his tremors", "through their tremors",
                    "spilling deep", "finish inside", "cum inside", "guide him inside", "pull him deep",
                    "quicken your pace", "relentless pace", "maintain a steady, deep rhythm",
                    "slide inside", "penetrat", "oral pace", "pleasures you with her mouth",
                    "pleasures you with his mouth", "pleasures you with their mouths",
                    "use your tongue", "rhythm of your tongue", "use your fingers to stroke",
                    "curl your fingers", "strokes you", "rhythm of her hand", "rhythm of his hand",
                    "rhythm of their hands", "gently withdraw", "pull back to catch your breath",
                    "push through exhaustion", "apologize breathlessly",
                )
                _climax_st_now = pctx.updated_phys.get("climax_state", {}) or {}
                _partner_climaxes_now = _climax_st_now.get("partner_climaxes") if isinstance(_climax_st_now, dict) else None
                _filtered = [
                    c for c in _existing_choices
                    if not (
                        isinstance(c, dict)
                        and (
                            any(k in str(c.get("label", "")).lower() for k in _stale_cues)
                            or has_state_contradiction_in_choice(
                                str(c.get("label", "")),
                                last_act="none",
                                partner_climaxed=True,
                                player_spent=True,
                                partner_climaxes=_partner_climaxes_now,
                                player_climaxed=True,
                            )
                        )
                    )
                ]
                if _is_aftercare_now:
                    _ac_partner_actors = []
                    _contacts_pool = []
                    if pctx.session_id:
                        try:
                            _contacts_pool = db.get_contacts(pctx.session_id, resolve_relations=False) or []
                        except Exception:
                            _contacts_pool = []
                    if len(_ac_partners_list) >= 2:
                        _exc_act_map = (pctx.updated_phys.get("excitement", {}) or {}).get("actors", {}) or {}
                        _phys_act_map = pctx.updated_phys.get("actors", {}) or {}
                        for _p_name in _ac_partners_list:
                            _p_low = _p_name.lower().strip()
                            _p_first = (_p_low.split() or [""])[0]
                            _c_match = next(
                                (c for c in _contacts_pool if c.get("name", "").lower() == _p_low or (_p_first and len(_p_first) >= 3 and c.get("name", "").lower().startswith(_p_first))),
                                None
                            )
                            _c_spots = None
                            _c_gender = "Female"
                            if _c_match:
                                _c_gender = _c_match.get("gender") or (_c_match.get("appearance") or {}).get("gender") or "Female"
                                _c_appr = _c_match.get("appearance") or {}
                                if isinstance(_c_appr, dict) and (_c_appr.get("sensitive_spots_revealed") or _c_appr.get("turn_ons_revealed")):
                                    _c_spots = _c_appr.get("sensitive_spots")
                            _exc_k = match_actor_key(_p_name, _exc_act_map) if _exc_act_map else ""
                            _phys_k = match_actor_key(_p_name, _phys_act_map) if _phys_act_map else ""
                            _p_meter = int((_exc_act_map.get(_exc_k, {}) if _exc_k else {}).get("meter", 0) or 0)
                            _p_posture = str((_phys_act_map.get(_phys_k, {}) if _phys_k else {}).get("posture", ""))
                            _pc_k = match_actor_key(_p_name, _partner_climaxes_now) if _partner_climaxes_now else ""
                            _ac_partner_actors.append({
                                "name": _p_name,
                                "meter": _p_meter,
                                "climaxed": bool(_partner_climaxes_now.get(_pc_k or _p_name, True)) if _partner_climaxes_now else True,
                                "posture": _p_posture,
                                "sensitive_spots": _c_spots,
                                "gender": _c_gender,
                            })

                    _single_p_gender = "Female"
                    if _ac_partner and _contacts_pool:
                        _ac_low = _ac_partner.lower().strip()
                        _ac_first = (_ac_low.split() or [""])[0]
                        _cm = next(
                            (c for c in _contacts_pool if c.get("name", "").lower() == _ac_low or (_ac_first and len(_ac_first) >= 3 and c.get("name", "").lower().startswith(_ac_first))),
                            None
                        )
                        if _cm:
                            _single_p_gender = _cm.get("gender") or (_cm.get("appearance") or {}).get("gender") or "Female"

                    _flow_now = (
                        pctx.updated_phys.get("intimacy_flow")
                        if isinstance(pctx.updated_phys.get("intimacy_flow"), dict)
                        else {}
                    )
                    _stage_now = str(_flow_now.get("stage") or ("S6" if _is_aftercare_now else "S3")).strip().upper()
                    _exc_st_now = pctx.updated_phys.get("excitement", {}) or {}
                    _in_refr_now, _ = is_in_refractory_cooldown(pctx.session, pctx.updated_phys)
                    _player_in_refr_now = bool(
                        _exc_st_now.get("player_in_refractory")
                        if _exc_st_now.get("player_in_refractory") is not None
                        else _in_refr_now
                    )
                    _eff_cid = int(
                        (pctx.lead_char or {}).get("id")
                        or pctx.first_char_id
                        or pctx.lead_char_pk
                        or (pctx.session.get("character_id") if isinstance(pctx.session, dict) else 0)
                        or 0
                    )
                    _allow_r2, _unlk_vars, _var_count_hint, _disc_payload = resolve_live_intimate_ladder_flags(
                        phys_st=pctx.updated_phys,
                        climax_st=_climax_st_now if isinstance(_climax_st_now, dict) else {},
                        flow_st=_flow_now,
                        active_bid=_flow_now.get("active_bid") if isinstance(_flow_now.get("active_bid"), dict) else None,
                        partners_list=list(pctx.dps or ([_ac_partner] if _ac_partner else [])),
                        contacts_list=_contacts_pool,
                        session_id=int(pctx.session_id or 0),
                        character_id=_eff_cid,
                        player_in_refractory=_player_in_refr_now,
                    )
                    _eff_vars = _unlk_vars if _unlk_vars else _var_count_hint
                    _target_ac_slots = target_intimate_slots(
                        _stage_now if _stage_now in ("S3", "S4", "S5", "S6") else "S6",
                        partner_count=max(1, len(_ac_partner_actors) if len(_ac_partner_actors) >= 2 else len(pctx.dps)),
                        has_round_two=_allow_r2,
                        unlocked_variations=_eff_vars,
                    )
                    _ac_bp = build_intimate_choice_blueprints(
                        partner_name=_ac_partner or "Partner",
                        player_climaxed=True,
                        premature_finish=False,
                        partner_actors=_ac_partner_actors if len(_ac_partner_actors) >= 2 else None,
                        partner_gender=_single_p_gender,
                        discovered_intimate=_disc_payload or None,
                        stage=_stage_now if _stage_now in ("S3", "S4", "S5", "S6") else "S6",
                        active_bid=_flow_now.get("active_bid") if isinstance(_flow_now.get("active_bid"), dict) else None,
                        allow_round_two=_allow_r2,
                        unlocked_variations=_eff_vars,
                    )
                    _bp_all = [dict(x) for x in (_ac_bp.get("choices") or []) if isinstance(x, dict)]
                    _bp_exits = [
                        x
                        for x in _bp_all
                        if x.get("ends_dialogue") or str(x.get("intent") or "").lower() == "dialogue_exit"
                    ]
                    _bp_non_exits = [
                        x
                        for x in _bp_all
                        if not (x.get("ends_dialogue") or str(x.get("intent") or "").lower() == "dialogue_exit")
                    ]
                    _existing_exits = [
                        c
                        for c in _filtered
                        if isinstance(c, dict)
                        and (c.get("ends_dialogue") or str(c.get("intent") or "").lower() == "dialogue_exit")
                    ]
                    _existing_sub = [
                        c
                        for c in _filtered
                        if isinstance(c, dict)
                        and not (c.get("ends_dialogue") or str(c.get("intent") or "").lower() == "dialogue_exit")
                    ]
                    _target_sub_slots = max(3, _target_ac_slots - max(1, len(_existing_exits)))
                    _merged_sub = merge_intimate_substantive_with_blueprints(
                        _existing_sub, _bp_non_exits, _target_sub_slots
                    )
                    _filtered = _merged_sub + (_existing_exits[:1] if _existing_exits else _bp_exits[:1])

                _undressed_kws = ("removed", "none", "naked", "nude", "stripped", "disheveled", "undone", "unbuttoned", "pulled aside")
                _actors_now = pctx.updated_phys.get("actors", {}) or {}
                for _entry in (pctx.party or []):
                    _ch = _entry[0] if isinstance(_entry, (tuple, list)) else _entry
                    if not isinstance(_ch, dict) or not _ch.get("name"):
                        continue
                    _cn = _ch["name"]
                    _mk = match_actor_key(_cn, _actors_now)
                    if _mk in _actors_now:
                        _cl = _actors_now[_mk].get("clothing") or {}
                        if isinstance(_cl, dict):
                            _top_s = str(_cl.get("top", "")).lower()
                            _bot_s = str(_cl.get("bottom", "")).lower()
                            if any(u in _top_s or u in _bot_s for u in _undressed_kws):
                                if not any(isinstance(c, dict) and ("redress" in str(c.get("label", "")).lower() or "get dressed" in str(c.get("label", "")).lower()) for c in _filtered):
                                    _filtered.append({
                                        "label": f"Redress / Get dressed ({_cn})",
                                        "stat": "FREE",
                                        "requirement": 0,
                                        "category": "action",
                                        "action_category": "general_action",
                                        "_server_stamped": True,
                                    })
                                break
                if _filtered:
                    if "choices" in pctx.outcome:
                        pctx.outcome["choices"] = _filtered
                    if "next_choices" in pctx.outcome:
                        pctx.outcome["next_choices"] = _filtered
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as _rec_err:
        log.warning("Failed reconciling post-turn intimacy/aftercare choices: %s", _rec_err)


def reconcile_post_turn_choices(pctx: _PhysicalReductionContext) -> None:
    """Reconcile post-turn player choices and aftercare memories, always running the universal physical guard."""
    _is_sandbox_exit = False
    for _exit_a in (pctx.actions or ()):
        if not isinstance(_exit_a, dict):
            continue
        _exit_ri = _exit_a.get("resolved_intent") if isinstance(_exit_a.get("resolved_intent"), dict) else {}
        _exit_sub = str(_exit_a.get("sub_intent") or _exit_ri.get("sub_intent") or "").strip().lower()
        if _exit_sub in ("desire_room_exit", "combat_sim_exit"):
            _is_sandbox_exit = True
            break
    if not _is_sandbox_exit:
        _reconcile_intimacy_and_aftercare_choices(pctx)

    # Universal post-turn physical continuity guard (runs across ALL stages S0-S6, including sandbox exits)
    try:
        from game_engine.choices_cleaner.physical_guard import filter_and_sanitize_physical_choices

        _live_choices = (
            pctx.outcome.get("choices")
            if isinstance(pctx.outcome.get("choices"), list)
            else pctx.outcome.get("next_choices")
        )
        if isinstance(_live_choices, list) and _live_choices:
            _phys_guarded = filter_and_sanitize_physical_choices(
                _live_choices,
                pctx.updated_phys,
                party=pctx.party,
                session_id=pctx.session_id,
                dialogue_partners=pctx.dps,
            )
            if "choices" in pctx.outcome:
                pctx.outcome["choices"] = _phys_guarded
            if "next_choices" in pctx.outcome:
                pctx.outcome["next_choices"] = _phys_guarded
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as _guard_err:
        log.warning("Failed running universal physical choice guard: %s", _guard_err)
