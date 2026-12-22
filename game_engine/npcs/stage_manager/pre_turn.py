"""Pre-turn stage orchestration composing destination resolution, presence, micro-blocking, and role spawning.

Belongs here: `_empty_stage_result`, context initialization, contact/attention-ring hydration,
micro-blocking/acoustic propagation sync, and `compute_pre_turn_stage`.
Does not belong here: movement pathfinding details (`destination_resolver.py`), presence tiers (`presence_staging.py`),
or post-turn delta reconciliation (`post_turn.py`).
"""
from __future__ import annotations

from contextlib import nullcontext
from typing import Any, Optional
import copy
import logging

import db
from game_engine.core import _get_npc_name
from mechanics.characters.persona.actor_card import derive_initial_micro_blocking
from mechanics.world.locations import (
    RESERVED_STAGE_STATE_KEYS,
    get_primary_location_name,
    get_zone_location_name,
    humanize_focal_point,
    is_location_engine_enabled,
    resolve_player_actor_key,
)
from mechanics.world.presence.schedules import get_time_block_key

from .destination_resolver import resolve_pre_turn_destination_and_movement
from .helpers import _PreTurnStageContext, _resolve_active_turn_1based, _resolve_anchor_char_name
from .presence_staging import apply_scene_tension_timer_and_isolation, stage_pre_turn_presence
from .role_spawning import resolve_pre_turn_role_spawning_and_crowd_promotion

log = logging.getLogger(__name__)


def _empty_stage_result() -> dict:
    """Return the default empty stage dictionary when no valid session dict is provided."""
    return {
        "is_movement": False,
        "effective_location": "",
        "movement_dest_str": "",
        "old_location": "",
        "old_node_id": "",
        "traveling_companions": [],
        "left_behind_patrons": [],
        "stage_npcs": [],
        "new_partners": [],
        "has_exited_convo": False,
        "target_resident_name": None,
        "target_station_sub": None,
        "access_gate": {"gated": False},
        "schedule_departed_npcs": [],
        "spawned_role_npcs": [],
        "stage_directives": [],
        "unlocked_edges": [],
        "unlocked_nodes": [],
        "consumed_key_items": [],
        "blocked_invalid_exit": False,
        "party_cohesion_deferred": False,
        "pending_folklore_ops": {},
        "pending_realm_ops": {},
        "pending_roster_ops": {},
        "crossed_realm": False,
        "waiting_outside_companions": [],
        "waiting_outside_companions_dirty": False,
        "doorbell_events": [],
        "crowd_flavor": "",
        "epistemic_matrix": {},
        "effective_node_id": None,
        "focal_point": None,
    }


def _init_pre_turn_stage_context(
    session: dict,
    actions: list,
    party: Any,
    ctx: Any,
    persist_db: bool,
) -> _PreTurnStageContext:
    """Initialize mutable `_PreTurnStageContext` from pre-turn session, party, and action inputs."""
    sess_id = session.get("id")
    scen_key = session.get("scenario", "fantasy")
    raw_curr = session.get("current_location", "")
    if sess_id and not session.get("current_node_id") and is_location_engine_enabled(scen_key):
        resolved_nid = db.resolve_node_id_from_location(sess_id, raw_curr) if raw_curr else None
        if resolved_nid:
            session["current_node_id"] = resolved_nid
        elif not raw_curr:
            try:
                from mechanics.world.locations.graph_seeder import migrate_session_to_spatial_graph
                mig_res = migrate_session_to_spatial_graph(sess_id)
                if mig_res and mig_res.get("current_node_id"):
                    session["current_node_id"] = mig_res["current_node_id"]
                if ctx is not None:
                    ctx.invalidate("spatial_graph")
            except Exception:
                pass
    old_primary = get_primary_location_name(raw_curr)
    parsed_z = get_zone_location_name(raw_curr) if raw_curr else ""

    session["travel_minutes_elapsed"] = 0
    is_movement = False
    movement_dest_str = ""
    effective_location = raw_curr
    _entry_fp_cname = _resolve_anchor_char_name(
        actions[0] if actions else None,
        party=party,
        fallback=str(session.get("character_name") or ""),
    )
    focal_point: Optional[str] = (
        humanize_focal_point(
            session.get("focal_point"),
            session_id=int(sess_id or 0),
            node_id=str(session.get("current_node_id") or ""),
            scenario_key=scen_key,
            char_name=_entry_fp_cname,
        )
        or None
    )
    old_focal_point: Optional[str] = focal_point
    route_traversed_nodes: list[str] = []
    prev_node_id: str = str(session.get("current_node_id") or "").strip()
    _existing_stage_st = session.get("scene_stage_state") if isinstance(session.get("scene_stage_state"), dict) else {}
    player_anchors: dict[str, dict[str, Any]] = (
        copy.deepcopy(_existing_stage_st.get("player_anchors"))
        if isinstance(_existing_stage_st.get("player_anchors"), dict)
        else {}
    )
    active_barrier: Optional[dict[str, Any]] = (
        copy.deepcopy(_existing_stage_st.get("active_threshold_barrier"))
        if isinstance(_existing_stage_st.get("active_threshold_barrier"), dict)
        else None
    )
    lead_act_key = resolve_player_actor_key(actions[0] if actions else None, session=session, party=party)
    lead_anchor_shifted = False
    lead_action_stealth_or_retreat = False
    player_took_prop_anchor_this_turn = False
    anchored_actor_keys: set[str] = set()
    stage_directives: list[str] = []
    schedule_departed_npcs: list[str] = []
    effective_node_id: Optional[str] = None
    access_gate_info: dict = {"gated": False}
    pending_folklore_ops: dict = {}
    pending_realm_ops: dict = {}
    pending_roster_ops: dict = {}
    crossed_realm: bool = False
    _dest_r_rules: dict[str, Any] = {}
    waiting_outside_companions_dirty: bool = False
    doorbell_events: list[dict] = []
    crowd_flavor: str = ""
    _prev_cs = session.get("crowd_state") if isinstance(session.get("crowd_state"), dict) else None
    crowd_state: dict = {
        "density": str((_prev_cs or {}).get("density") or "empty"),
        "flavor": str((_prev_cs or {}).get("flavor") or ""),
        "overflow_count": int((_prev_cs or {}).get("overflow_count") or 0),
        "overflow_candidates": list((_prev_cs or {}).get("overflow_candidates") or []),
    }
    epistemic_matrix: dict = {}
    return _PreTurnStageContext(
        session=session,
        actions=actions,
        party=party,
        ctx=ctx,
        persist_db=persist_db,
        sess_id=sess_id,
        scen_key=scen_key,
        raw_curr=raw_curr,
        old_primary=old_primary,
        parsed_z=parsed_z,
        prev_node_id=prev_node_id,
        old_focal_point=old_focal_point,
        lead_act_key=lead_act_key,
        is_movement=is_movement,
        movement_dest_str=movement_dest_str,
        effective_location=effective_location,
        effective_node_id=effective_node_id,
        focal_point=focal_point,
        route_traversed_nodes=route_traversed_nodes,
        player_anchors=player_anchors,
        active_barrier=active_barrier,
        lead_anchor_shifted=lead_anchor_shifted,
        lead_action_stealth_or_retreat=lead_action_stealth_or_retreat,
        player_took_prop_anchor_this_turn=player_took_prop_anchor_this_turn,
        anchored_actor_keys=anchored_actor_keys,
        stage_directives=stage_directives,
        schedule_departed_npcs=schedule_departed_npcs,
        access_gate_info=access_gate_info,
        pending_folklore_ops=pending_folklore_ops,
        pending_realm_ops=pending_realm_ops,
        pending_roster_ops=pending_roster_ops,
        crossed_realm=crossed_realm,
        dest_r_rules=_dest_r_rules,
        waiting_outside_companions_dirty=waiting_outside_companions_dirty,
        doorbell_events=doorbell_events,
        crowd_flavor=crowd_flavor,
        crowd_state=crowd_state,
        epistemic_matrix=epistemic_matrix,
    )


def _hydrate_stage_contacts_and_attention_rings(sctx: _PreTurnStageContext) -> None:
    """Hydrate staged NPCs with known contact attributes and assign `stage_role` / `attention_ring`."""
    known_contacts = sctx.get_stage_contacts()

    contacts_by_low = {
        str(c.get("name") or "").strip().lower(): c
        for c in (known_contacts or [])
        if isinstance(c, dict) and c.get("name")
    }

    from content import namegen
    contact_peer_names = list(contacts_by_low.keys())
    contact_tokens_map = {
        k: namegen.get_unique_person_tokens(k, peer_names=contact_peer_names)
        for k in contact_peer_names
    }
    for npc in sctx.stage_npcs:
        nm = _get_npc_name(npc)
        if not nm:
            continue
        nm_low = nm.strip().lower()
        c_match = contacts_by_low.get(nm_low)
        if not c_match:
            npc_toks = namegen.get_unique_person_tokens(nm, peer_names=sctx.stage_npcs) - {nm_low}
            if npc_toks:
                matches = [c for k, c in contacts_by_low.items() if npc_toks & contact_tokens_map.get(k, set())]
                if len(matches) == 1:
                    c_match = matches[0]
        if c_match:
            for fld in (
                "relationship_score", "track", "relations", "unlocked_traits",
                "preferences", "basic_info", "club", "emotional_tone",
                "open_thread", "traits", "demeanor"
            ):
                if npc.get(fld) is None and c_match.get(fld) is not None:
                    npc[fld] = c_match[fld]
            if not npc.get("role") and isinstance(c_match.get("basic_info"), dict) and c_match["basic_info"].get("role"):
                npc["role"] = c_match["basic_info"]["role"]

    # Ensure stage_role and attention_ring tag on all stage_npcs
    partner_set = {p.strip().lower() for p in sctx.new_partners}
    _waiting_out_role = sctx.get_waiting_outside_names_low()
    companion_set = {
        _get_npc_name(c).strip().lower()
        for c in (list(sctx.session.get("party_npcs") or []) + list(sctx.session.get("temporary_companions") or []))
        if _get_npc_name(c) and _get_npc_name(c).strip().lower() not in _waiting_out_role
    }
    for npc in sctx.stage_npcs:
        nm = _get_npc_name(npc).strip().lower()
        if nm in partner_set:
            npc["stage_role"] = "active_partner"
            npc["attention_ring"] = "ring_1_primary"
        else:
            prev_role = npc.get("stage_role", "room_bystander")
            s_role = "party_companion" if nm in companion_set else ("room_bystander" if prev_role == "active_partner" else prev_role)
            npc["stage_role"] = s_role
            if s_role == "party_companion":
                npc["attention_ring"] = "ring_2_attentive_peer"
            else:
                track = str(npc.get("track", "platonic")).lower()
                score = npc.get("relationship_score", 0)
                rom_info = npc.get("relations", {}).get("romance", {}) if isinstance(npc.get("relations"), dict) else {}
                has_romantic = (track == "romantic") or (score >= 50) or bool(rom_info.get("crush_on_player"))
                has_rivalry = bool(npc.get("relations", {}).get("rival") or npc.get("relations", {}).get("is_rival")) if isinstance(npc.get("relations"), dict) else False
                is_quest = bool(npc.get("is_quest_target") or npc.get("role") in ("Rendezvous Partner", "Quest Target"))
                traits_l = [str(t).lower() for t in (npc.get("traits") or npc.get("unlocked_traits") or [])]
                dem_l = str(npc.get("demeanor") or "").lower()
                has_attentive_trait = any(k in dem_l or any(k in t for t in traits_l) for k in ("bold", "shameless", "nosy", "curious", "flirtatious", "extrovert", "jealous", "protective"))

                if has_romantic or has_rivalry or is_quest or has_attentive_trait:
                    npc["attention_ring"] = "ring_2_attentive_peer"
                else:
                    npc["attention_ring"] = "ring_3_bystander"


def _sync_stage_micro_blocking_and_acoustics(sctx: _PreTurnStageContext) -> None:
    """Synchronize `scene_stage_state` anchors, acoustic propagation, and NPC micro-blocking."""
    curr_min = int(480 if sctx.session.get("current_minute") is None else sctx.session.get("current_minute"))
    time_block = sctx.session.get("time_slot") or get_time_block_key(curr_min)
    sctx.scene_stage_state = sctx.session.setdefault("scene_stage_state", {})
    curr_turn_val = _resolve_active_turn_1based(sctx.session)
    saved_pending_inv = [
        dict(x) for x in (sctx.scene_stage_state.get("pending_acoustic_investigators") or ())
        if isinstance(x, dict)
    ]
    saved_ac_warn_turn = sctx.scene_stage_state.get("acoustic_warning_turn")
    saved_sc_civilians = [
        dict(x) for x in (sctx.scene_stage_state.get("acoustic_scattered_civilians") or ())
        if isinstance(x, dict)
    ]
    saved_sight_warn_turn = sctx.scene_stage_state.get("sightline_warning_turn")
    saved_sight_warn_meta = (
        dict(sctx.scene_stage_state["sightline_warning_meta"])
        if isinstance(sctx.scene_stage_state.get("sightline_warning_meta"), dict)
        else None
    )

    blocking_node_id = (
        sctx.effective_node_id
        or sctx.session.get("current_node_id")
        or (db.resolve_node_id_from_location(sctx.sess_id, sctx.effective_location) if sctx.sess_id else None)
    )
    from mechanics.world.locations.seeds import (
        classify_node_prop as _classify_node_prop_sm,
        get_detailed_node_props as _get_detailed_props_sm,
        get_room_contextual_props as _get_ctx_props_sm,
        slugify_location as _slugify_prop_sm,
    )
    room_detailed_props: list[dict[str, Any]] = []
    if sctx.sess_id and blocking_node_id:
        try:
            _gv_blk = sctx.get_gv()
            room_detailed_props = _get_detailed_props_sm(
                int(sctx.sess_id),
                str(blocking_node_id),
                scenario_key=sctx.scen_key,
                props_ctx=_gv_blk.props_ctx if _gv_blk is not None else None,
            )
        except Exception:
            room_detailed_props = []
    if not room_detailed_props:
        room_detailed_props = [
            {**_classify_node_prop_sm(p_lbl), "slug": _slugify_prop_sm(p_lbl)}
            for p_lbl in _get_ctx_props_sm(sctx.effective_location)
        ]
    room_prop_slugs = {str(rp.get("slug") or "") for rp in room_detailed_props if rp.get("slug")}

    if sctx.is_movement:
        traveling_names = {_get_npc_name(c).strip().lower() for c in sctx.traveling_companions if _get_npc_name(c)}
        pruned_state = {}
        for k_nm, v_state in sctx.scene_stage_state.items():
            if k_nm in RESERVED_STAGE_STATE_KEYS:
                continue
            if k_nm in traveling_names:
                if isinstance(v_state, dict) and "micro_blocking" in v_state:
                    v_state["micro_blocking"]["proximity"] = "side_by_side"
                    if v_state["micro_blocking"].get("anchor_prop_slug") not in room_prop_slugs:
                        v_state["micro_blocking"]["anchor_prop_slug"] = ""
                        v_state["micro_blocking"]["anchor_prop_name"] = ""
                pruned_state[k_nm] = v_state
        sctx.session["scene_stage_state"] = pruned_state
        sctx.scene_stage_state = pruned_state
    else:
        if saved_ac_warn_turn is not None and curr_turn_val > int(saved_ac_warn_turn):
            sctx.scene_stage_state.pop("acoustic_warning_turn", None)
            sctx.scene_stage_state.pop("acoustic_scattered_civilians", None)
        elif saved_sc_civilians:
            sctx.scene_stage_state["acoustic_scattered_civilians"] = saved_sc_civilians
        lead_cov_now = bool((sctx.player_anchors.get(sctx.lead_act_key) or {}).get("cover_active"))
        if saved_sight_warn_turn is not None and (
            curr_turn_val > int(saved_sight_warn_turn) + 1 or lead_cov_now
        ):
            sctx.scene_stage_state.pop("sightline_warning_turn", None)
            sctx.scene_stage_state.pop("sightline_warning_meta", None)
        elif saved_sight_warn_meta is not None:
            sctx.scene_stage_state["sightline_warning_meta"] = saved_sight_warn_meta

    sctx.scene_stage_state["player_anchors"] = sctx.player_anchors
    sctx.scene_stage_state["active_threshold_barrier"] = sctx.active_barrier

    if saved_pending_inv:
        sctx.scene_stage_state["pending_acoustic_investigators"] = saved_pending_inv
        try:
            from mechanics.world.locations.propagation import resolve_pending_acoustic_arrivals
            arr_res = resolve_pending_acoustic_arrivals(
                sctx.session,
                effective_node_id=str(blocking_node_id or sctx.effective_node_id or ""),
                stage_npcs=sctx.stage_npcs,
                scene_stage_state=sctx.scene_stage_state,
                lead_act_key=sctx.lead_act_key,
                graph_view=sctx.get_gv(),
                curr_turn=curr_turn_val,
            )
            for arr_npc in (arr_res.get("arrived_npcs") or []):
                sctx.add_stage_npc(arr_npc)
            for arr_dir in (arr_res.get("directives") or []):
                if arr_dir and arr_dir not in sctx.stage_directives:
                    sctx.stage_directives.append(arr_dir)
        except Exception as _arr_err:
            log.debug("resolve_pending_acoustic_arrivals skipped: %s", _arr_err)

    if blocking_node_id and sctx.actions and not sctx.blocked_invalid_exit:
        try:
            from mechanics.world.locations.propagation import evaluate_one_hop_acoustic_propagation
            ac_res = evaluate_one_hop_acoustic_propagation(
                sctx.session,
                sctx.actions,
                effective_node_id=str(blocking_node_id),
                stage_npcs=sctx.stage_npcs,
                scene_stage_state=sctx.scene_stage_state,
                graph_view=sctx.get_gv(),
                curr_turn=curr_turn_val,
                current_day=int(sctx.session.get("current_day", 1) or 1),
                current_minute=curr_min,
                scen_key=sctx.scen_key,
                weather_modifiers=(
                    sctx.session.get("seasonal_stealth_modifiers")
                    if isinstance(sctx.session, dict)
                    else None
                ),
            )
            for ac_dir in (ac_res.get("directives") or []):
                if ac_dir and ac_dir not in sctx.stage_directives:
                    sctx.stage_directives.append(ac_dir)
        except Exception as _ac_err:
            log.debug("evaluate_one_hop_acoustic_propagation skipped: %s", _ac_err)

    if sctx.is_movement and sctx.sess_id and sctx.persist_db:
        try:
            db.update_session(sctx.sess_id, extra={"scene_stage_state": sctx.scene_stage_state})
        except Exception:
            pass

    occupied_prop_slugs: set[str] = {
        str((v_st.get("micro_blocking") or {}).get("anchor_prop_slug") or "")
        for k_st, v_st in sctx.scene_stage_state.items()
        if k_st not in RESERVED_STAGE_STATE_KEYS
        and isinstance(v_st, dict)
        and isinstance(v_st.get("micro_blocking"), dict)
        and (v_st["micro_blocking"].get("anchor_prop_slug") in room_prop_slugs)
    } - {""}

    lead_anchor_rec = sctx.player_anchors.get(sctx.lead_act_key) or {}
    lead_anchor_slug = str(lead_anchor_rec.get("anchor_prop_slug") or "").strip()
    lead_anchor_name = str(lead_anchor_rec.get("focal_point") or sctx.focal_point or "").strip()

    for npc in sctx.stage_npcs:
        nm = _get_npc_name(npc)
        if not nm:
            continue
        nm_low = nm.strip().lower()
        s_role = npc.get("stage_role", "room_bystander")

        if nm_low not in sctx.scene_stage_state or not isinstance(sctx.scene_stage_state.get(nm_low), dict):
            initial_blocking = derive_initial_micro_blocking(
                npc,
                current_location=sctx.effective_location,
                time_slot=time_block,
                stage_role=s_role,
                node_props=room_detailed_props,
                node_id=str(blocking_node_id or ""),
                occupied_slugs=occupied_prop_slugs,
            )
            if initial_blocking.get("anchor_prop_slug"):
                occupied_prop_slugs.add(initial_blocking["anchor_prop_slug"])
            sctx.scene_stage_state[nm_low] = {
                "micro_blocking": initial_blocking,
                "composure_state": "composed",
                "composure_ttl": 0,
            }
        else:
            st = sctx.scene_stage_state[nm_low]
            mb = st.setdefault("micro_blocking", {})
            if not mb.get("anchor_prop_slug") and room_detailed_props:
                reanchored = derive_initial_micro_blocking(
                    npc,
                    current_location=sctx.effective_location,
                    time_slot=time_block,
                    stage_role=s_role,
                    node_props=room_detailed_props,
                    node_id=str(blocking_node_id or ""),
                    occupied_slugs=occupied_prop_slugs,
                )
                mb["anchor_prop_slug"] = reanchored.get("anchor_prop_slug", "")
                mb["anchor_prop_name"] = reanchored.get("anchor_prop_name", "")
                if not mb.get("spot_and_posture") or sctx.is_movement:
                    mb["spot_and_posture"] = reanchored.get("spot_and_posture", mb.get("spot_and_posture", ""))
                if mb["anchor_prop_slug"]:
                    occupied_prop_slugs.add(mb["anchor_prop_slug"])
            if npc.get("stage_role") == "active_partner":
                if mb.get("proximity") == "across_room":
                    mb["proximity"] = "conversational_distance"
                if mb.get("prop_focus") == "absorbed":
                    mb["prop_focus"] = "paused_attentive"

        st_entry = sctx.scene_stage_state[nm_low]
        mb_entry = st_entry.get("micro_blocking") if isinstance(st_entry, dict) else None
        if isinstance(mb_entry, dict) and not sctx.lead_action_stealth_or_retreat and str(npc.get("disposition") or "").lower() != "hostile":
            if sctx.lead_anchor_shifted and (lead_anchor_slug or lead_anchor_name) and s_role in ("party_companion", "active_partner"):
                mb_entry["anchor_prop_slug"] = lead_anchor_slug
                mb_entry["anchor_prop_name"] = lead_anchor_name
                mb_entry["proximity"] = "side_by_side" if s_role == "party_companion" else "conversational_distance"
                if mb_entry.get("prop_focus") == "absorbed":
                    mb_entry["prop_focus"] = "paused_attentive"
            elif lead_anchor_slug and mb_entry.get("anchor_prop_slug") == lead_anchor_slug:
                if mb_entry.get("proximity") == "across_room":
                    mb_entry["proximity"] = "side_by_side" if s_role == "party_companion" else "conversational_distance"
                if mb_entry.get("prop_focus") == "absorbed":
                    mb_entry["prop_focus"] = "paused_attentive"

        npc["micro_blocking"] = dict(sctx.scene_stage_state[nm_low].get("micro_blocking") or {})
        npc["composure_state"] = sctx.scene_stage_state[nm_low].get("composure_state", "composed")


def compute_pre_turn_stage(
    session: dict,
    actions: list,
    party: list = None,
    ctx: any = None,
    persist_db: bool = True,
    stage_clock_cb: Optional[Any] = None,
) -> dict:
    """
    Deterministically computes the active stage roster, effective location,
    and dialogue partner intents BEFORE Pass 1 / State Arbiter prompts are constructed.

    Returns a dict with:
      - is_movement (bool)
      - effective_location (str)
      - movement_dest_str (str)
      - old_location (str)
      - traveling_companions (list[dict])
      - left_behind_patrons (list[dict])
      - stage_npcs (list[dict])
      - new_partners (list[str])
      - has_exited_convo (bool)
      - target_resident_name (str | None)
      - target_station_sub (str | None)
    """
    if not isinstance(session, dict):
        return _empty_stage_result()

    sctx = _init_pre_turn_stage_context(session, actions, party, ctx, persist_db)
    resolve_pre_turn_destination_and_movement(sctx)

    # Advance staged clock AFTER Phase 4 Spatial/Dijkstra so schedule checks use post-travel clock (D3)
    if callable(stage_clock_cb):
        stage_clock_cb(
            is_movement=sctx.is_movement,
            effective_location=sctx.effective_location,
            effective_node_id=sctx.effective_node_id or sctx.prev_node_id,
            travel_minutes=session.get("travel_minutes_elapsed"),
            blocked_invalid_exit=sctx.blocked_invalid_exit,
        )

    # Compute dialogue intent
    from game_engine.turn.dialogue import _compute_dialogue_intent
    with (db.ReadUnitOfWork() if sctx.sess_id else nullcontext()):
        sctx.new_partners, sctx.has_exited_convo = _compute_dialogue_intent(session, actions)

    sctx.stage_npcs = []
    sctx.seen_stage_names = set()
    sctx.access_gate_info = sctx.access_gate_info if (sctx.access_gate_info and sctx.access_gate_info.get("gated")) else {"gated": False}

    stage_pre_turn_presence(sctx)
    with (db.ReadUnitOfWork() if sctx.sess_id else nullcontext()):
        _hydrate_stage_contacts_and_attention_rings(sctx)
        _sync_stage_micro_blocking_and_acoustics(sctx)
    resolved_node_id = resolve_pre_turn_role_spawning_and_crowd_promotion(sctx)
    apply_scene_tension_timer_and_isolation(sctx)

    _lead_char_fp = _resolve_anchor_char_name(
        sctx.actions[0] if sctx.actions else None,
        party=sctx.party,
        fallback=str(sctx.session.get("character_name") or ""),
    )
    if sctx.focal_point:
        sctx.focal_point = (
            humanize_focal_point(
                sctx.focal_point,
                session_id=int(sctx.sess_id or 0),
                node_id=str(resolved_node_id or ""),
                scenario_key=sctx.scen_key,
                char_name=_lead_char_fp,
            )
            or None
        )
        sctx.session["focal_point"] = sctx.focal_point

    ret_stage = {
        "is_movement": sctx.is_movement,
        "effective_location": sctx.effective_location,
        "effective_node_id": resolved_node_id,
        "departed_node_id": (
            sctx.prev_node_id
            if (resolved_node_id and sctx.prev_node_id and str(resolved_node_id) != str(sctx.prev_node_id))
            else ""
        ),
        "focal_point": sctx.focal_point,
        "old_focal_point": sctx.old_focal_point,
        "route_traversed_nodes": list(sctx.route_traversed_nodes),
        "travel_minutes_elapsed": int(sctx.session.get("travel_minutes_elapsed") or 0),
        "player_took_prop_anchor_this_turn": sctx.player_took_prop_anchor_this_turn,
        "anchored_actor_keys": sorted(sctx.anchored_actor_keys),
        "player_anchors": sctx.player_anchors,
        "active_threshold_barrier": sctx.active_barrier,
        "scene_stage_state": sctx.scene_stage_state,
        "movement_dest_str": sctx.movement_dest_str,
        "old_location": sctx.raw_curr,
        "old_node_id": sctx.prev_node_id,
        "traveling_companions": sctx.traveling_companions,
        "left_behind_patrons": sctx.left_behind_patrons,
        "stage_npcs": sctx.stage_npcs,
        "new_partners": sctx.new_partners,
        "has_exited_convo": sctx.has_exited_convo,
        "target_resident_name": sctx.target_resident_name,
        "target_station_sub": sctx.target_station_sub,
        "access_gate": sctx.access_gate_info,
        "schedule_departed_npcs": sctx.schedule_departed_npcs,
        "spawned_role_npcs": sctx.spawned_role_npcs,
        "stage_directives": sctx.stage_directives,
        "unlocked_edges": sctx.unlocked_edges,
        "unlocked_nodes": sctx.unlocked_nodes,
        "consumed_key_items": sctx.consumed_key_items,
        "blocked_invalid_exit": sctx.blocked_invalid_exit,
        "party_cohesion_deferred": sctx.party_cohesion_deferred,
        "pending_folklore_ops": sctx.pending_folklore_ops,
        "pending_realm_ops": sctx.pending_realm_ops,
        "crossed_realm": sctx.crossed_realm,
        "waiting_outside_companions": list(sctx.session.get("waiting_outside_companions") or []),
        "waiting_outside_companions_dirty": sctx.waiting_outside_companions_dirty,
        "relocation_extra_updates": dict(sctx.relocation_extra_updates),
        "pending_roster_ops": sctx.pending_roster_ops,
        "doorbell_events": sctx.doorbell_events,
        "crowd_flavor": sctx.crowd_flavor,
        "crowd_state": sctx.crowd_state,
        "epistemic_matrix": sctx.epistemic_matrix,
    }
    if isinstance(sctx.session, dict):
        sctx.session["pre_turn_stage_npcs"] = list(sctx.stage_npcs)
        sctx.session["crowd_state"] = dict(sctx.crowd_state)
    return ret_stage
