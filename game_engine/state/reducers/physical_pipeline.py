"""Top-level physical state, dynamic wardrobe, commitment, and NPC memory reduction pipeline.

Belongs here: `_reduce_physical_state_and_memories` orchestrator plus context initialization, Step 11.5 wardrobe/discovery commit, and post-turn commitment/memory persistence.
Does not belong here: Step 6 intimacy/excitement mechanics (`physical_intimacy.py`) or detailed location/redress/choice steps (`physical_transitions.py`).
"""
from __future__ import annotations

from typing import Any, Optional

import db
from game_engine.prompts.turn_context import TurnExecutionContext
from mechanics.characters.physical_state import is_erotic_intimate_contact, match_actor_key
from mechanics.characters.wardrobe import (
    ACTIVITY_KITS,
    CORE_WARDROBE_PRESETS,
    evaluate_turn_wardrobe_transitions,
    prepare_witnessed_wardrobe_entries,
    sync_player_cosmetic_slice_of_life_attire,
)
from mechanics.narrative.scene.events import NPCStatusChangedEvent, bus
from mechanics.system.commitments_engine import (
    flake_commitment,
    fulfill_commitment,
    get_commitment,
)
from mechanics.world.venues.mobility import get_session_dialogue_partners

from .milestones_quests import _resolve_current_turn_1based
from .physical_intimacy import reduce_physical_intimacy_step
from .physical_transitions import (
    _PhysicalReductionContext,
    _extract_char_uid,
    apply_combat_focus_exclusion,
    apply_location_and_wardrobe_setup,
    merge_and_ground_scene_actors,
    reconcile_post_turn_choices,
    sync_downed_deceased_loot_redress_restraints,
)


def _init_physical_reduction_context(
    session_id: int,
    session: dict[str, Any],
    outcome: dict[str, Any],
    party: list[Any],
    scen_key: str,
    actions: list[Any],
    ctx: Optional[TurnExecutionContext],
) -> _PhysicalReductionContext:
    """Initialize typed physical reduction context and filter raw actor poses."""
    pctx = _PhysicalReductionContext(
        session_id=session_id,
        session=session,
        outcome=outcome,
        party=party,
        scen_key=scen_key,
        actions=actions,
        ctx=ctx,
    )
    pctx.first_char_id = 0
    if pctx.party and isinstance(pctx.party, list) and pctx.party[0]:
        pctx.first_char_id = _extract_char_uid(pctx.party[0], pctx.session) or 0
    if not pctx.first_char_id and pctx.session:
        pctx.first_char_id = (pctx.session.get("turn_order") or [0])[0]
    _lead_char_obj = (pctx.party[0][0] if isinstance(pctx.party[0], (tuple, list)) else pctx.party[0]) if (pctx.party and isinstance(pctx.party, list) and pctx.party[0]) else {}
    pctx.lead_char_pk = int(
        (_lead_char_obj.get("id") if isinstance(_lead_char_obj, dict) else 0)
        or (pctx.session.get("character_id") if isinstance(pctx.session, dict) else 0)
        or 0
    )

    pctx.pre_intimate_dict = pctx.outcome.get("_pre_turn_intimacy") if isinstance(pctx.outcome, dict) and isinstance(pctx.outcome.get("_pre_turn_intimacy"), dict) else {}
    pctx.current_phys = (
        (pctx.outcome.get("_physical_state") if isinstance(pctx.outcome, dict) and isinstance(pctx.outcome.get("_physical_state"), dict) and pctx.outcome.get("_physical_state") else None)
        or (pctx.pre_intimate_dict.get("physical_state") if isinstance(pctx.pre_intimate_dict.get("physical_state"), dict) and pctx.pre_intimate_dict.get("physical_state") else None)
        or (pctx.ctx.world_stage.physical_state if pctx.ctx is not None and isinstance(pctx.ctx.world_stage.physical_state, dict) and pctx.ctx.world_stage.physical_state else None)
        or (pctx.session.get("_physical_state") if isinstance(pctx.session, dict) and isinstance(pctx.session.get("_physical_state"), dict) and pctx.session.get("_physical_state") else None)
        or db.get_session_physical_state(pctx.session_id)
    )
    cosmetic_actors = {}
    raw_actor_poses = pctx.outcome.get("actor_poses") or {}
    if isinstance(raw_actor_poses, dict):
        from game_engine.npcs.cast_planner import is_closed_world_session, resolve_present_pose_actor

        _is_cw_pose = is_closed_world_session(pctx.session, pctx.session_id)
        _filter_poses = bool(_is_cw_pose or pctx.outcome.get("_cast_rejections") or isinstance(pctx.outcome.get("npcs_present"), list))
        _party_names_pose = {"player", "you"}
        for _pm_entry in (pctx.party or []):
            _pmc = _pm_entry[0] if isinstance(_pm_entry, (tuple, list)) and _pm_entry else _pm_entry
            if isinstance(_pmc, dict) and _pmc.get("name"):
                _party_names_pose.add(str(_pmc["name"]).strip().lower())
        if isinstance(pctx.session, dict) and pctx.session.get("character_name"):
            _party_names_pose.add(str(pctx.session["character_name"]).strip().lower())
        _raw_pres_npcs = (
            pctx.outcome.get("npcs_present")
            if isinstance(pctx.outcome.get("npcs_present"), list)
            else ((pctx.session.get("current_npcs") if isinstance(pctx.session, dict) else None) or [])
        )
        _present_plus_enemies = list(_raw_pres_npcs or []) + list(pctx.outcome.get("nearby_enemies") or [])
        for a_name, pose_val in raw_actor_poses.items():
            if not a_name or not str(a_name).strip():
                continue
            _a_clean_p = str(a_name).strip()
            _a_low_p = _a_clean_p.lower()
            _canon_pose_key = _a_clean_p
            if _filter_poses and _a_low_p not in _party_names_pose:
                _matched_npc_p = resolve_present_pose_actor(
                    _a_clean_p,
                    _present_plus_enemies,
                    party_names=_party_names_pose,
                )
                if not _matched_npc_p:
                    continue
                _canon_pose_key = _matched_npc_p
            if hasattr(pose_val, "model_dump"):
                pose_val = pose_val.model_dump()
            if isinstance(pose_val, dict):
                entry_pose = {}
                if pose_val.get("posture") is not None and str(pose_val.get("posture")).strip():
                    entry_pose["posture"] = str(pose_val["posture"]).strip()[:100]
                if pose_val.get("holding") is not None and str(pose_val.get("holding")).strip():
                    entry_pose["holding"] = str(pose_val["holding"]).strip()[:100]
                if entry_pose:
                    cosmetic_actors[_canon_pose_key] = entry_pose
            elif isinstance(pose_val, str) and pose_val.strip():
                cosmetic_actors[_canon_pose_key] = {"posture": pose_val.strip()[:100]}

    # Fallback to legacy keys if provided by test or legacy callers
    legacy_updates = (
        pctx.outcome.get("physical_updates")
        or pctx.outcome.get("scene_state_updates")
        or pctx.outcome.get("physical_state_updates")
        or {}
    )
    pctx.phys_updates = dict(legacy_updates) if isinstance(legacy_updates, dict) else {}
    if cosmetic_actors:
        existing_actors = dict(pctx.phys_updates.get("actors") or {})
        for c_k, c_v in cosmetic_actors.items():
            if c_k not in existing_actors:
                existing_actors[c_k] = c_v
            elif isinstance(existing_actors[c_k], dict):
                existing_actors[c_k].update(c_v)
        pctx.phys_updates["actors"] = existing_actors
    return pctx


def _apply_wardrobe_transitions_and_discoveries(
    pctx: _PhysicalReductionContext,
    deferred_tail_writes: Optional[list] = None,
) -> None:
    """Run Step 11.5 dynamic wardrobe transitions, pending request commits, cosmetic sync, and preset discoveries."""
    # 11.5 Dynamic Wardrobe State Transitions, Pending Request Commits, Player Cosmetic Sync & Dossier Discovery
    try:

        _w_turn = int(
            (pctx.ctx.clock.target_turn if pctx.ctx is not None and pctx.ctx.clock.target_turn else None)
            or pctx.outcome.get("_target_turn")
            or (pctx.session.get("turn_count") if pctx.session else 0)
            or 0
        )
        _pre_soc = pctx.outcome.get("_pre_turn_social") if isinstance(pctx.outcome, dict) and isinstance(pctx.outcome.get("_pre_turn_social"), dict) else {}
        _por_list = _pre_soc.get("pending_outfit_requests") or []
        _newly_deferred_this_turn: set[str] = set()
        for _por in _por_list:
            if not isinstance(_por, dict) or not _por.get("npc_name"):
                continue
            _por_name = str(_por["npc_name"]).strip()
            _por_low = _por_name.lower()
            _c_row = pctx.contacts_by_name.get(_por_low)
            _pr_payload = _por.get("pending_request")
            if isinstance(_c_row, dict) and pctx.session_id and isinstance(_pr_payload, dict):
                _pr_st = str(_pr_payload.get("status") or "").strip().lower()
                _c_cid = int(_c_row.get("character_id") if _c_row.get("character_id") is not None else (pctx.lead_char_pk or pctx.first_char_id))
                _b_up = dict(_c_row.get("basic_info") or {})
                if _pr_st == "deferred_to_venue_or_date":
                    _b_up["pending_outfit_request"] = _pr_payload
                    _newly_deferred_this_turn.add(_por_low)
                    _c_row["basic_info"] = _b_up
                    db.upsert_contact(
                        session_id=pctx.session_id,
                        character_id=_c_cid,
                        npc_id=str(_c_row.get("npc_id") or _por_low.replace(" ", "_")),
                        name=str(_c_row.get("name") or _por_name),
                        basic_info=_b_up,
                    )
                elif _pr_st in ("complied_immediate", "complied_violation") and isinstance(_b_up.get("pending_outfit_request"), dict):
                    _old_pr = dict(_b_up["pending_outfit_request"])
                    if str(_old_pr.get("status") or "").strip().lower() == "deferred_to_venue_or_date":
                        _old_pr["status"] = "fulfilled"
                        _old_pr["turn_fulfilled"] = _w_turn
                        _b_up["pending_outfit_request"] = _old_pr
                        _c_row["basic_info"] = _b_up
                        db.upsert_contact(
                            session_id=pctx.session_id,
                            character_id=_c_cid,
                            npc_id=str(_c_row.get("npc_id") or _por_low.replace(" ", "_")),
                            name=str(_c_row.get("name") or _por_name),
                            basic_info=_b_up,
                        )

        _w_cal_ctx = None
        if pctx.session_id or isinstance(pctx.wardrobe_session, dict):
            from mechanics.world.presence.calendar_schedule_ctx import build_calendar_schedule_context

            _w_cal_ctx = build_calendar_schedule_context(
                int(pctx.session_id or 0),
                str(pctx.scen_key or "fantasy"),
                int(pctx.w_new_day or 1),
                int(480 if pctx.w_new_min is None else pctx.w_new_min),
                session=pctx.wardrobe_session,
                nodes_by_id={},
                contacts=list(pctx.all_session_contacts or ()),
                include_birthdays=bool(
                    pctx.all_session_contacts
                    and 1260 <= (int(480 if pctx.w_new_min is None else pctx.w_new_min) % 1440) < 1410
                ),
            )

        _ic_now = str(pctx.updated_phys.get("intimate_contact") or "none")
        if not is_erotic_intimate_contact(_ic_now) or bool(pctx.w_sleep_mode):
            pctx.updated_phys = evaluate_turn_wardrobe_transitions(
                pctx.updated_phys,
                session=pctx.wardrobe_session,
                party=pctx.party,
                npcs_by_name=pctx.wardrobe_npcs_by_name or pctx.contacts_by_name,
                old_loc=pctx.old_loc,
                new_loc=pctx.new_loc,
                old_node_id=pctx.w_old_nid,
                new_node_id=pctx.w_new_nid,
                old_day=pctx.w_old_day,
                old_min=pctx.w_old_min,
                new_day=pctx.w_new_day,
                new_min=pctx.w_new_min,
                skip_minutes=pctx.w_skip_mins,
                sleep_mode=pctx.w_sleep_mode,
                active_incursion=pctx.wardrobe_session.get("active_incursion"),
                location_changed=(pctx.new_loc != pctx.old_loc),
                relationships_by_name=pctx.contacts_by_name,
                newly_soiled_actors=pctx.newly_soiled_names,
                calendar_ctx=_w_cal_ctx,
            )

        for _por in _por_list:
            if not isinstance(_por, dict) or not _por.get("npc_name"):
                continue
            if isinstance(_por.get("clothing_override"), dict) and isinstance(pctx.updated_phys.get("actors"), dict):
                _mk = match_actor_key(str(_por["npc_name"]).strip(), pctx.updated_phys["actors"])
                if _mk in pctx.updated_phys["actors"] and isinstance(pctx.updated_phys["actors"][_mk], dict):
                    pctx.updated_phys["actors"][_mk]["clothing"] = dict(_por["clothing_override"])
                    pctx.updated_phys["actors"][_mk]["canonical_outfit"] = dict(_por["clothing_override"])
                    _rp = str(_por.get("requested_preset") or "").strip().lower()
                    if _rp in CORE_WARDROBE_PRESETS or _rp in ACTIVITY_KITS:
                        pctx.updated_phys["actors"][_mk]["active_outfit_preset"] = _rp

        # Q1 One-shot fulfillment cleanup: mark deferred pending_outfit_request as fulfilled once adopted
        if pctx.session_id and isinstance(pctx.updated_phys.get("actors"), dict):
            for _act_k, _act_v in pctx.updated_phys["actors"].items():
                if not isinstance(_act_v, dict):
                    continue
                _act_wmeta = _act_v.get("wardrobe_meta")
                if not (isinstance(_act_wmeta, dict) and _act_wmeta.pop("fulfilled_pending_request", False)):
                    continue
                _act_low = str(_act_v.get("actor_name") or _act_k).strip().lower()
                if not _act_low or _act_low in _newly_deferred_this_turn:
                    continue
                _c_row = pctx.contacts_by_name.get(_act_low)
                if not isinstance(_c_row, dict):
                    continue
                _b_fin = dict(_c_row.get("basic_info") or {})
                _pend_fin = _b_fin.get("pending_outfit_request")
                if isinstance(_pend_fin, dict) and str(_pend_fin.get("status") or "").strip().lower() == "deferred_to_venue_or_date":
                    _pend_done = dict(_pend_fin)
                    _pend_done["status"] = "fulfilled"
                    _pend_done["turn_fulfilled"] = _w_turn
                    _b_fin["pending_outfit_request"] = _pend_done
                    _c_row["basic_info"] = _b_fin
                    _c_cid = int(_c_row.get("character_id") if _c_row.get("character_id") is not None else (pctx.lead_char_pk or pctx.first_char_id))
                    db.upsert_contact(
                        session_id=pctx.session_id,
                        character_id=_c_cid,
                        npc_id=str(_c_row.get("npc_id") or _act_low.replace(" ", "_")),
                        name=str(_c_row.get("name") or _act_k),
                        basic_info=_b_fin,
                    )

        pctx.updated_phys = sync_player_cosmetic_slice_of_life_attire(
            pctx.updated_phys,
            session=pctx.wardrobe_session,
            party=pctx.party,
            scen_key=pctx.scen_key,
            location_str=pctx.new_loc,
            node_id=pctx.w_new_nid,
            current_day=pctx.w_new_day,
            current_minute=pctx.w_new_min,
            sleep_mode=pctx.w_sleep_mode,
            calendar_ctx=_w_cal_ctx,
        )

        _w_cands = pctx.wardrobe_witness_candidates or pctx.all_session_contacts
        if pctx.session_id and isinstance(pctx.updated_phys.get("actors"), dict) and _w_cands:
            _w_entries = prepare_witnessed_wardrobe_entries(_w_cands, pctx.updated_phys["actors"])
            if _w_entries:
                if deferred_tail_writes is not None:
                    deferred_tail_writes.append((
                        "callable",
                        lambda _sid=pctx.session_id,
                        _cid=(pctx.lead_char_pk or pctx.first_char_id),
                        _ent=list(_w_entries),
                        _tn=_w_turn: db.upsert_wardrobe_preset_discoveries_batch(
                            _sid,
                            _cid,
                            _ent,
                            turn_number=_tn,
                        ),
                    ))
                else:
                    db.upsert_wardrobe_preset_discoveries_batch(
                        pctx.session_id,
                        pctx.lead_char_pk or pctx.first_char_id,
                        _w_entries,
                        turn_number=_w_turn,
                    )
    except Exception:
        pass


def _commit_post_physical_commitments_and_memories(pctx: _PhysicalReductionContext) -> None:
    """Resolve commitment fulfillment/flaking, deceased NPC events, and episodic memories."""
    # ── Resolve Commitments from Arbiter (Hybrid A3: verify gold/items before Arbiter auto-fulfill) ──
    fulfilled_ids = pctx.outcome.get("fulfilled_commitments")
    broken_ids = pctx.outcome.get("broken_commitments")
    if fulfilled_ids or broken_ids:
        arb_turn = _resolve_current_turn_1based(pctx.session, pctx.outcome, ctx=pctx.ctx)
        for cid in (fulfilled_ids or []):
            if isinstance(cid, int) and cid > 0:
                cm_row = get_commitment(pctx.session_id, cid)
                if cm_row and cm_row.get("status") not in ("fulfilled", "completed"):
                    cm_meta = cm_row.get("metadata") or {}
                    req_gold = int(cm_meta.get("gold_amount") or 0)
                    req_item = str(cm_meta.get("item_name") or "").strip().lower()
                    # Guard against Arbiter hallucinating repayment without player possessing required gold/item
                    if req_gold > 0:
                        p_ch = (pctx.party[0][0] if isinstance(pctx.party[0], (tuple, list)) else pctx.party[0]) if pctx.party else {}
                        p_uid = int((p_ch or {}).get("user_id") or (pctx.session or {}).get("host_user_id") or 0)
                        p_gold = int((p_ch or {}).get("gold") or 0)
                        if p_gold < req_gold:
                            continue
                        if p_uid:
                            db.apply_hp_mp_delta(
                                p_uid,
                                gold_delta=-req_gold,
                                character_id=(p_ch or {}).get("id") if isinstance(p_ch, dict) else None,
                                session_id=pctx.session_id,
                            )
                            if isinstance(p_ch, dict):
                                p_ch["gold"] = p_gold - req_gold
                    elif req_item:
                        p_ch = (pctx.party[0][0] if isinstance(pctx.party[0], (tuple, list)) else pctx.party[0]) if pctx.party else {}
                        p_uid = int((p_ch or {}).get("user_id") or (pctx.session or {}).get("host_user_id") or 0)
                        inv_rows = (
                            db.get_inventory(
                                p_uid,
                                char=p_ch if isinstance(p_ch, dict) else None,
                                session_id=pctx.session_id,
                            )
                            if p_uid
                            else []
                        )
                        inv_names = {str(it.get("item_name") or it.get("name") or "").strip().lower() for it in (inv_rows or [])}
                        if not any(req_item in iname or iname in req_item for iname in inv_names if iname):
                            continue
                    fulfill_commitment(pctx.session_id, cid, current_turn=arb_turn)
        for cid in (broken_ids or []):
            if isinstance(cid, int) and cid > 0:
                flake_commitment(pctx.session_id, cid, reason="broken promise", current_turn=arb_turn)

    # ── Resolve Entity Deaths from Arbiter ───────────────────────────────────
    deceased = pctx.outcome.get("deceased_characters")
    if deceased and isinstance(deceased, list):
        for name in deceased:
            if name and isinstance(name, str):
                bus.publish(NPCStatusChangedEvent(session_id=pctx.session_id, name=name.strip(), status="deceased"))

    # ── Resolve NPC Episodic Memory from Slim Narrator Schema ────────────────
    episodic_mem = pctx.outcome.get("episodic_memory")
    if episodic_mem and isinstance(episodic_mem, str) and episodic_mem.strip():
        current_turn = _resolve_current_turn_1based(pctx.session, pctx.outcome, ctx=pctx.ctx)
        mem_targets = list(pctx.outcome.get("dialogue_partners") or (get_session_dialogue_partners(pctx.session) if isinstance(pctx.session, dict) else []) or [])
        if not mem_targets and pctx.outcome.get("dialogue_partner"):
            mem_targets = [str(pctx.outcome["dialogue_partner"]).strip()]
        if not mem_targets:
            for npc_item in (pctx.outcome.get("npcs_present") or (pctx.session.get("current_npcs") if isinstance(pctx.session, dict) else []) or []):
                n_nm = npc_item.get("name") if isinstance(npc_item, dict) else str(npc_item)
                if n_nm and str(n_nm).strip() and str(n_nm).strip().lower() != "none":
                    mem_targets.append(str(n_nm).strip())
                    break
        for n_name in mem_targets[:2]:
            if n_name and str(n_name).strip():
                db.add_npc_memory(
                    session_id=pctx.session_id,
                    npc_name=str(n_name).strip(),
                    turn_index=current_turn,
                    memory_fact=episodic_mem.strip()[:300],
                    sentiment_delta=0,
                    importance=1,
                    is_secret=False,
                    emotional_tone="",
                    open_thread="",
                )

    # ── Resolve NPC Episodic Memories ────────────────────────────────────────
    npc_memories = pctx.outcome.get("npc_memories")
    if npc_memories and isinstance(npc_memories, list):
        current_turn = _resolve_current_turn_1based(pctx.session, pctx.outcome, ctx=pctx.ctx)
        for m in npc_memories:
            if isinstance(m, dict) and m.get("npc_name") and m.get("memory_fact"):
                n_name = m["npc_name"].strip()
                emo = str(m.get("emotional_tone") or "").strip()
                thrd = str(m.get("open_thread") or "").strip()
                db.add_npc_memory(
                    session_id=pctx.session_id,
                    npc_name=n_name,
                    turn_index=current_turn,
                    memory_fact=m["memory_fact"].strip(),
                    sentiment_delta=m.get("sentiment_delta", 0),
                    importance=m.get("importance", 1),
                    is_secret=m.get("is_secret", False),
                    emotional_tone=emo,
                    open_thread=thrd,
                )
                if thrd or emo:
                    db.update_contact_open_thread(session_id=pctx.session_id, npc_id=n_name, open_thread=thrd, emotional_tone=emo)


def _apply_guarded_meta_clothing_updates(pctx: _PhysicalReductionContext) -> None:
    """Apply validated `@@META cloth:` updates only in NSFW active intimate scenes, respecting Commando/Bra-less."""
    raw_updates = pctx.outcome.get("actor_clothing_updates") if isinstance(pctx.outcome, dict) else None
    if not isinstance(raw_updates, dict) or not raw_updates:
        return
    try:
        from content import scenario_data
        from mechanics.characters.rosters.origin_mode import is_child_player_profile
        from mechanics.intimacy.intimate_excitement import extract_blocking_garment_label
    except (NameError, UnboundLocalError, ImportError):
        raise
    if not scenario_data.is_nsfw_scenario(str(pctx.scen_key or "")):
        return
    lead_char = (
        (pctx.party[0][0] if isinstance(pctx.party[0], (tuple, list)) and pctx.party[0] else pctx.party[0])
        if (pctx.party and isinstance(pctx.party, list) and pctx.party[0])
        else {}
    )
    if is_child_player_profile(pctx.session if isinstance(pctx.session, dict) else {}, lead_char):
        return
    phys = pctx.updated_phys if isinstance(pctx.updated_phys, dict) else {}
    flow = phys.get("intimacy_flow") if isinstance(phys.get("intimacy_flow"), dict) else {}
    flow_stage = str(flow.get("stage") or "").strip().upper()
    if flow_stage not in ("S3", "S4", "S5", "S6") and not is_erotic_intimate_contact(phys.get("intimate_contact", "")):
        return
    actors = phys.get("actors") if isinstance(phys.get("actors"), dict) else None
    if not actors:
        return

    valid_slots = {"outerwear", "top", "bottom", "under_top", "under_bottom"}
    state_map = {"disheveled": "Disheveled", "displaced": "Displaced", "removed": "Removed"}
    for actor_raw, patch in raw_updates.items():
        if not isinstance(patch, dict) or not str(actor_raw or "").strip():
            continue
        matched_k = match_actor_key(str(actor_raw).strip(), actors)
        if not matched_k or matched_k not in actors or not isinstance(actors[matched_k], dict):
            continue
        a_entry = actors[matched_k]
        if str(a_entry.get("age_group") or "").strip().lower() == "child":
            continue
        cloth = a_entry.get("clothing")
        if not isinstance(cloth, dict):
            continue
        canon = a_entry.get("canonical_outfit") if isinstance(a_entry.get("canonical_outfit"), dict) else {}
        for raw_slot, raw_st in patch.items():
            slot_k = str(raw_slot or "").strip().lower()
            st_k = str(raw_st or "").strip().lower()
            if slot_k not in valid_slots:
                continue
            cur_val = cloth.get(slot_k)
            cur_low = (
                str(cur_val.get("state") or "").strip().lower()
                if isinstance(cur_val, dict)
                else str(cur_val or "").strip().lower()
            )
            if any(tok in cur_low for tok in ("none", "n/a", "commando", "bra-less", "braless")):
                continue
            if st_k in state_map:
                if extract_blocking_garment_label(cur_val, slot_k, canon) is None and st_k == "disheveled":
                    continue
                target_lbl = state_map[st_k]
                if isinstance(cur_val, dict):
                    cloth[slot_k] = {**cur_val, "state": st_k}
                else:
                    cloth[slot_k] = target_lbl
            elif st_k == "worn":
                canon_val = canon.get(slot_k)
                if isinstance(canon_val, str) and canon_val.strip() and not any(
                    tok in canon_val.lower() for tok in ("none", "n/a", "commando", "bra-less", "braless")
                ):
                    cloth[slot_k] = canon_val.strip()


def _reduce_physical_state_and_memories(
    session_id: int,
    session: dict,
    outcome: dict,
    party: list,
    scen_key: str,
    actions: list,
    ctx: Optional[TurnExecutionContext] = None,
    deferred_tail_writes: Optional[list] = None,
):
    """Extracted Phase 2B Reducer for Physical State, Commitments, and NPC Memories."""
    pctx = _init_physical_reduction_context(
        session_id=session_id,
        session=session,
        outcome=outcome,
        party=party,
        scen_key=scen_key,
        actions=actions,
        ctx=ctx,
    )
    apply_location_and_wardrobe_setup(pctx)
    merge_and_ground_scene_actors(pctx)
    _apply_guarded_meta_clothing_updates(pctx)
    apply_combat_focus_exclusion(pctx)
    pctx.defer_in_person_ts = True
    reduce_physical_intimacy_step(pctx)
    sync_downed_deceased_loot_redress_restraints(pctx)
    _apply_wardrobe_transitions_and_discoveries(pctx, deferred_tail_writes=deferred_tail_writes)

    if deferred_tail_writes is not None:
        if isinstance(pctx.session, dict):
            pctx.session["physical_state"] = pctx.updated_phys
        deferred_tail_writes.append(("physical_state", (pctx.session_id, pctx.updated_phys)))
        if pctx.pending_in_person_ts_npcs:
            deferred_tail_writes.append(("in_person_ts", (pctx.session_id, list(pctx.pending_in_person_ts_npcs))))
    else:
        db.update_session_physical_state(pctx.session_id, pctx.updated_phys)
        for _ts_npc in pctx.pending_in_person_ts_npcs:
            db.update_contact_in_person_timestamp(pctx.session_id, _ts_npc)
    pctx.outcome["_physical_state"] = pctx.updated_phys
    if pctx.ctx is not None:
        pctx.ctx.world_stage.physical_state = pctx.updated_phys

    reconcile_post_turn_choices(pctx)
    from mechanics.combat.simulation_room import is_session_in_combat_sim
    from mechanics.intimacy.desire_room import is_session_in_desire_room
    if not is_session_in_combat_sim(pctx.session) and not is_session_in_desire_room(pctx.session):
        _commit_post_physical_commitments_and_memories(pctx)
