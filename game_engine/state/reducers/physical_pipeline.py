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
        pctx.first_char_id = int(pctx.session.get("host_user_id") or 0)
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
        from mechanics.characters.physical_state import resolve_canonical_actor_key

        _cur_actors_pose = (
            pctx.current_phys.get("actors")
            if isinstance(pctx.current_phys, dict) and isinstance(pctx.current_phys.get("actors"), dict)
            else {}
        )
        _is_cw_pose = is_closed_world_session(pctx.session, pctx.session_id)
        _filter_poses = bool(_is_cw_pose or pctx.outcome.get("_cast_rejections") or isinstance(pctx.outcome.get("npcs_present"), list))
        _party_names_pose = {"player", "you", "user", "protagonist", "pc", "me"}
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
            if _a_low_p in ("player", "you", "user", "protagonist", "pc", "me"):
                _canon_pose_key = resolve_canonical_actor_key(
                    _a_clean_p, _cur_actors_pose, party=pctx.party, session_id=pctx.session_id
                )
            else:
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
                if pose_val.get("action") is not None and str(pose_val.get("action")).strip():
                    entry_pose["action"] = str(pose_val["action"]).strip()[:80]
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
                nodes_by_id=dict(pctx.nodes_by_id) if pctx.nodes_by_id else {},
                contacts=list(pctx.all_session_contacts or ()),
                include_birthdays=bool(
                    pctx.all_session_contacts
                    and 1260 <= (int(480 if pctx.w_new_min is None else pctx.w_new_min) % 1440) < 1410
                ),
            )
        pctx.w_cal_ctx = _w_cal_ctx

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


def _apply_guarded_meta_clothing_updates(pctx: _PhysicalReductionContext) -> set[tuple[str, str]]:
    """Apply validated `@@META cloth:` updates.

    Accessories/outerwear (`outerwear`, `footwear`, `head`, `face`, `gloves`) are allowed in ALL
    modes & scenarios (child-safe). Core torso/lower/undergarment layers remain strictly gated to
    adult NSFW active intimate scenes, respecting Commando/Bra-less.
    """
    applied_pairs: set[tuple[str, str]] = set()
    raw_updates = pctx.outcome.get("actor_clothing_updates") if isinstance(pctx.outcome, dict) else None
    if not isinstance(raw_updates, dict) or not raw_updates:
        return applied_pairs
    try:
        from content import scenario_data
        from mechanics.characters.physical_state import (
            _canonical_clothing_slot,
            resolve_canonical_actor_key,
        )
        from mechanics.characters.rosters.origin_mode import is_child_player_profile
        from mechanics.intimacy.intimate_excitement import extract_blocking_garment_label
    except (NameError, UnboundLocalError, ImportError):
        raise

    phys = pctx.updated_phys if isinstance(pctx.updated_phys, dict) else {}
    actors = phys.get("actors") if isinstance(phys.get("actors"), dict) else None
    if not actors:
        return applied_pairs

    always_safe_slots = {"outerwear", "footwear", "head", "face", "gloves"}
    intimate_only_slots = {"top", "bottom", "under_top", "under_bottom"}
    state_map = {"disheveled": "Disheveled", "displaced": "Displaced", "removed": "Removed"}

    lead_char = (
        (pctx.party[0][0] if isinstance(pctx.party[0], (tuple, list)) and pctx.party[0] else pctx.party[0])
        if (pctx.party and isinstance(pctx.party, list) and pctx.party[0])
        else {}
    )
    is_nsfw_scen = bool(scenario_data.is_nsfw_scenario(str(pctx.scen_key or "")))
    is_child_pc = bool(is_child_player_profile(pctx.session if isinstance(pctx.session, dict) else {}, lead_char))
    flow = phys.get("intimacy_flow") if isinstance(phys.get("intimacy_flow"), dict) else {}
    flow_stage = str(flow.get("stage") or "").strip().upper()
    allow_intimate_slots = bool(
        is_nsfw_scen
        and not is_child_pc
        and (flow_stage in ("S3", "S4", "S5", "S6") or is_erotic_intimate_contact(phys.get("intimate_contact", "")))
    )

    for actor_raw, patch in raw_updates.items():
        if not isinstance(patch, dict) or not str(actor_raw or "").strip():
            continue
        matched_k = resolve_canonical_actor_key(
            str(actor_raw).strip(),
            actors,
            party=getattr(pctx, "party", None),
            session_id=int(
                getattr(pctx, "session_id", 0)
                or (pctx.session.get("id") if isinstance(getattr(pctx, "session", None), dict) else 0)
                or 0
            ),
        )
        if not matched_k or matched_k not in actors or not isinstance(actors[matched_k], dict):
            continue
        a_entry = actors[matched_k]
        is_child_actor = str(a_entry.get("age_group") or "").strip().lower() == "child"
        cloth = a_entry.get("clothing")
        if not isinstance(cloth, dict):
            continue
        canon = a_entry.get("canonical_outfit") if isinstance(a_entry.get("canonical_outfit"), dict) else {}
        for raw_slot, raw_st in patch.items():
            slot_k = _canonical_clothing_slot(str(raw_slot or "").strip().lower())
            st_k = str(raw_st or "").strip().lower()
            if slot_k in intimate_only_slots:
                if not allow_intimate_slots or is_child_actor:
                    continue
            elif slot_k not in always_safe_slots:
                continue
            cur_val = cloth.get(slot_k)
            cur_low = (
                str(cur_val.get("state") or "").strip().lower()
                if isinstance(cur_val, dict)
                else str(cur_val or "").strip().lower()
            )
            if slot_k in intimate_only_slots and any(tok in cur_low for tok in ("none", "n/a", "commando", "bra-less", "braless")):
                continue
            if st_k in state_map:
                if slot_k in intimate_only_slots and extract_blocking_garment_label(cur_val, slot_k, canon) is None and st_k == "disheveled":
                    continue
                target_lbl = state_map[st_k]
                if isinstance(cur_val, dict):
                    cloth[slot_k] = {**cur_val, "state": st_k}
                else:
                    cloth[slot_k] = target_lbl
                applied_pairs.add((matched_k, slot_k))
            elif st_k == "worn":
                canon_val = canon.get(slot_k)
                if isinstance(canon_val, str) and canon_val.strip() and not any(
                    tok in canon_val.lower() for tok in ("none", "n/a", "commando", "bra-less", "braless")
                ):
                    cloth[slot_k] = canon_val.strip()
                    applied_pairs.add((matched_k, slot_k))
                elif slot_k in always_safe_slots:
                    cloth[slot_k] = "Worn"
                    applied_pairs.add((matched_k, slot_k))
    return applied_pairs


def _apply_player_action_and_prose_continuity(
    pctx: _PhysicalReductionContext,
    meta_cloth_pairs: set[tuple[str, str]],
) -> None:
    """Apply deterministic posture/gear/accessory updates from succeeded player actions and prose fallbacks."""
    from mechanics.characters.physical_state import (
        extract_base_posture,
        find_player_actor_key,
        infer_prose_self_physical_transitions,
        resolve_gear_and_garment_action,
        resolve_posture_shift_from_action,
    )
    from ..helpers import is_check_success

    actors = pctx.updated_phys.get("actors") if isinstance(pctx.updated_phys, dict) else None
    if not isinstance(actors, dict) or not actors:
        return
    p_key = find_player_actor_key(actors, party=pctx.party, session_id=pctx.session_id)
    if not p_key or not isinstance(actors.get(p_key), dict):
        return
    player_act = actors[p_key]
    cloth = player_act.setdefault("clothing", {})
    canon = player_act.get("canonical_outfit") if isinstance(player_act.get("canonical_outfit"), dict) else {}

    # Determine equipped weapon label from party inventory
    eq_weapon: Optional[str] = None
    if pctx.party and isinstance(pctx.party, list) and pctx.party[0]:
        inv_list = pctx.party[0][1] if isinstance(pctx.party[0], (tuple, list)) and len(pctx.party[0]) > 1 else []
        if isinstance(inv_list, list):
            w_parts = [
                str(it.get("name")).strip()
                for it in inv_list
                if isinstance(it, dict)
                and ("equipped" not in it or bool(it.get("equipped")))
                and it.get("slot") in ("Main Weapon", "Weapon", "Mainhand", "Main Hand", "Off-Hand Weapon", "Shield", "Offhand", "Off-hand", "Off Hand")
                and it.get("name")
            ]
            if w_parts:
                eq_weapon = " & ".join(w_parts)

    raw_poses = pctx.phys_updates.get("actors") if isinstance(pctx.phys_updates.get("actors"), dict) else {}
    p_pose_update = raw_poses.get(p_key) if isinstance(raw_poses.get(p_key), dict) else {}
    meta_set_posture = bool(p_pose_update.get("posture"))
    meta_set_holding = p_pose_update.get("holding") is not None
    meta_cloth_slots = {sl for ak, sl in meta_cloth_pairs if ak == p_key}

    # Check player action text(s)
    stealth_st = pctx.session.get("stealth_state") if isinstance(pctx.session, dict) and isinstance(pctx.session.get("stealth_state"), dict) else {}
    stage_st = pctx.session.get("scene_stage_state") if isinstance(pctx.session, dict) and isinstance(pctx.session.get("scene_stage_state"), dict) else {}
    pa_map = stage_st.get("player_anchors") if isinstance(stage_st.get("player_anchors"), dict) else {}
    anchor_label = ""
    has_cover = False
    for pa_rec in pa_map.values():
        if isinstance(pa_rec, dict) and pa_rec.get("cover_active"):
            has_cover = True
            anchor_label = str(pa_rec.get("focal_point") or "").strip()
            break

    # Leaving location clears stale cover_active from player anchors and stale non-intimate current_action
    _room_changed_pp = bool((pctx.new_loc != pctx.old_loc) or (pctx.w_old_nid and pctx.w_new_nid and pctx.w_old_nid != pctx.w_new_nid))
    if _room_changed_pp:
        for pa_rec in pa_map.values():
            if isinstance(pa_rec, dict) and pa_rec.get("cover_active"):
                pa_rec["cover_active"] = False
                pctx.stage_cover_dirty = True
                has_cover = False
        _flow_rc = pctx.updated_phys.get("intimacy_flow") if isinstance(pctx.updated_phys.get("intimacy_flow"), dict) else {}
        if str(_flow_rc.get("stage") or "").upper() not in ("S3", "S4", "S5", "S6"):
            for _a_rc in actors.values():
                if isinstance(_a_rc, dict):
                    _a_rc.pop("current_action", None)

    # Propagate dynamic LLM @@META pose action= overrides onto actors
    _meta_action_actors = pctx.meta_action_actors if hasattr(pctx, "meta_action_actors") else set()
    for _mp_k, _mp_v in raw_poses.items():
        if isinstance(_mp_v, dict) and str(_mp_v.get("action") or "").strip():
            _target_mp = _mp_k if _mp_k in actors else None
            if not _target_mp:
                for _ak_cand in actors:
                    if str(_ak_cand).strip().lower() == str(_mp_k).strip().lower():
                        _target_mp = _ak_cand
                        break
            if _target_mp and isinstance(actors.get(_target_mp), dict):
                actors[_target_mp]["current_action"] = str(_mp_v["action"]).strip()[:100]
                _meta_action_actors.add(str(_target_mp).strip().lower())

    for act in (pctx.actions or []):
        if not isinstance(act, dict):
            continue
        if act.get("success") is False or not is_check_success(act.get("check"), default_if_none=True):
            continue
        act_text = str(act.get("custom_action_text") or act.get("label") or act.get("action") or act.get("text") or "").strip()
        is_stealth_act = bool(act.get("is_stealth") or str(act.get("stance") or "").lower() == "stealth")
        ps = resolve_posture_shift_from_action(
            act_text,
            is_stealth=is_stealth_act or str(stealth_st.get("stance") or "").lower() == "stealth",
            anchor_label=anchor_label,
        )
        if ps is not None:
            canon_pos, fmt_pos = ps
            player_act["posture"] = fmt_pos
            meta_set_posture = True
            if canon_pos == "standing":
                # Sync stage cover off when explicitly standing up
                for pa_rec in pa_map.values():
                    if isinstance(pa_rec, dict) and pa_rec.get("cover_active"):
                        pa_rec["cover_active"] = False
                        pctx.stage_cover_dirty = True
                has_cover = False
                # Sync intimacy scene_position & clear stale oral kneeling act
                flow_d = pctx.updated_phys.get("intimacy_flow")
                if isinstance(flow_d, dict) and str(flow_d.get("stage") or "") in ("S1", "S2", "S3", "S4", "S5"):
                    cur_sp = str(pctx.updated_phys.get("scene_position") or flow_d.get("scene_position") or "")
                    if cur_sp in ("oral_give_kneeling", "oral_receive_kneeling", "reclining_foreplay", "seated_lap", ""):
                        pctx.updated_phys["scene_position"] = "embrace_standing"
                        flow_d["scene_position"] = "embrace_standing"
                    exc_d = pctx.updated_phys.get("excitement")
                    if isinstance(exc_d, dict) and exc_d.get("last_act") in ("oral_give", "oral_receive"):
                        exc_d["last_act"] = "foreplay_nongenital"
        gg = resolve_gear_and_garment_action(
            act_text,
            current_holding=str(player_act.get("holding") or ""),
            clothing=cloth,
            canonical_outfit=canon,
            equipped_weapon=eq_weapon,
        )
        for sl_k, sl_v in gg["clothing_updates"].items():
            cloth[sl_k] = sl_v
            meta_cloth_slots.add(sl_k)
        if gg["holding"] is not None:
            player_act["holding"] = gg["holding"]
            meta_set_holding = True

    # Stage-manager cover -> crouching sync if posture is still generic standing
    if has_cover and not meta_set_posture and extract_base_posture(player_act.get("posture")) == "standing":
        player_act["posture"] = f"Crouching behind {anchor_label}" if anchor_label else "Crouching"
        meta_set_posture = True

    # Conservative 2nd-person non-quoted prose fallback safety net
    prose_fb = infer_prose_self_physical_transitions(
        str(pctx.outcome.get("outcome_narrative") or ""),
        str(pctx.outcome.get("next_narrative") or ""),
        player_act,
        equipped_weapon=eq_weapon,
        meta_set_posture=meta_set_posture,
        meta_set_holding=meta_set_holding,
        meta_cloth_slots=meta_cloth_slots,
    )
    for sl_k, sl_v in prose_fb["clothing_updates"].items():
        cloth[sl_k] = sl_v
    if prose_fb["holding"] is not None:
        player_act["holding"] = prose_fb["holding"]
    if prose_fb["posture"] is not None:
        player_act["posture"] = prose_fb["posture"]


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
    _raw_meta_actors = pctx.phys_updates.get("actors") if isinstance(pctx.phys_updates, dict) else None
    if isinstance(_raw_meta_actors, dict):
        for _mk, _mv in _raw_meta_actors.items():
            if isinstance(_mv, dict) and str(_mv.get("posture") or "").strip():
                pctx.meta_pose_actors.add(str(_mk).strip().lower())
    _meta_cloth_pairs = _apply_guarded_meta_clothing_updates(pctx)
    _apply_player_action_and_prose_continuity(pctx, _meta_cloth_pairs)
    apply_combat_focus_exclusion(pctx)
    pctx.defer_in_person_ts = True
    reduce_physical_intimacy_step(pctx)

    # Sync downed/deceased stances before Phase 3 so incapacitated/dead actors are excluded from action/choreography fills
    sync_downed_deceased_loot_redress_restraints(pctx)

    # Phase 3: Hybrid Choreography & Coherence reconciliation + non-intimate player action fallback
    from mechanics.intimacy.intimate_excitement import (
        reconcile_choreography_coherence,
        resolve_non_intimate_player_action,
    )
    from mechanics.characters.physical_state import find_player_actor_key

    _actors_ch = pctx.updated_phys.get("actors") if isinstance(pctx.updated_phys.get("actors"), dict) else {}
    if _actors_ch:
        _incap_stances = {"incapacitated", "dead"}
        _pk_ch = find_player_actor_key(_actors_ch, party=pctx.party, session_id=pctx.session_id) or ""
        _pk_incap = bool(
            _pk_ch
            and isinstance(_actors_ch.get(_pk_ch), dict)
            and str(_actors_ch[_pk_ch].get("stance") or "").strip().lower() in _incap_stances
        )
        _flow_ch = pctx.updated_phys.get("intimacy_flow") if isinstance(pctx.updated_phys.get("intimacy_flow"), dict) else {}
        _exc_ch = pctx.updated_phys.get("excitement") if isinstance(pctx.updated_phys.get("excitement"), dict) else {}
        _st_ch = str(_flow_ch.get("stage") or _exc_ch.get("stage") or "").strip().upper()
        _ic_ch = str(pctx.updated_phys.get("intimate_contact") or "")
        _in_int_ch = bool(_st_ch in ("S3", "S4", "S5", "S6") or is_erotic_intimate_contact(_ic_ch))
        _p_stages_ch = {
            str(k or "").strip().lower(): str(v or "").strip().upper()
            for k, v in ((_flow_ch.get("partner_stages") if isinstance(_flow_ch.get("partner_stages"), dict) else {})).items()
            if str(k or "").strip()
        }
        if _in_int_ch and not pctx.is_combat:
            _solo_ch = bool(_exc_ch.get("solo_mode"))
            _p_keys_ch = []
            if not _solo_ch:
                _p_names_ch = list(_exc_ch.get("current_partners") or []) or ([_exc_ch["current_partner"]] if _exc_ch.get("current_partner") else [])
                if not _p_names_ch and getattr(pctx, "dps", None):
                    _p_names_ch = list(pctx.dps)
                for _pn_ch in _p_names_ch:
                    _mk_ch = match_actor_key(str(_pn_ch), _actors_ch)
                    if _mk_ch in _actors_ch and _mk_ch != _pk_ch and _mk_ch not in _p_keys_ch:
                        _mk_stance = str((_actors_ch.get(_mk_ch) or {}).get("stance") or "").strip().lower()
                        if _mk_stance not in _incap_stances:
                            _p_keys_ch.append(_mk_ch)
                _tgt_name_ch = ""
                for _a_tgt in (pctx.actions or []):
                    if isinstance(_a_tgt, dict):
                        _ri_tgt = _a_tgt.get("resolved_intent") if isinstance(_a_tgt.get("resolved_intent"), dict) else {}
                        _cand_tgt = str(_ri_tgt.get("target_npc") or _a_tgt.get("target_npc") or "").strip()
                        if _cand_tgt:
                            _tgt_name_ch = _cand_tgt.split(",")[0].strip()
                            break
                if not _tgt_name_ch:
                    _tgt_name_ch = str(_exc_ch.get("current_partner") or "").strip()
                if _tgt_name_ch and len(_p_keys_ch) > 1:
                    _tgt_mk_ch = match_actor_key(_tgt_name_ch, _actors_ch)
                    if _tgt_mk_ch in _p_keys_ch:
                        _p_keys_ch.remove(_tgt_mk_ch)
                        _p_keys_ch.insert(0, _tgt_mk_ch)
            _act_ch = (
                "aftercare"
                if (_st_ch == "S6" or "aftercare" in _ic_ch.lower())
                else str(_exc_ch.get("last_act") or "")
            )
            if _act_ch != "aftercare" and len(_p_keys_ch) > 1:
                _p_keys_ch = (
                    [k for k in _p_keys_ch if _p_stages_ch.get(str(k).strip().lower(), "") != "S6"]
                    + [k for k in _p_keys_ch if _p_stages_ch.get(str(k).strip().lower(), "") == "S6"]
                )
            if not _act_ch or _act_ch == "none":
                if _solo_ch:
                    _act_ch = "self_pleasure_player"
                elif _st_ch == "S5":
                    _act_ch = "penetrative"
                elif _st_ch in ("S3", "S4"):
                    _act_ch = "foreplay_nongenital"
            _act_str_ch = ""
            for _a_ch in (pctx.actions or []):
                if isinstance(_a_ch, dict):
                    _act_str_ch = str(_a_ch.get("custom_action_text") or _a_ch.get("label") or "").strip()
                    if _act_str_ch:
                        break
            if _act_ch and _act_ch != "none" and not _pk_incap:
                reconcile_choreography_coherence(
                    pctx.updated_phys,
                    player_key=_pk_ch,
                    partner_keys=_p_keys_ch,
                    act_type=_act_ch,
                    scene_position=str(pctx.updated_phys.get("scene_position") or _flow_ch.get("scene_position") or ""),
                    contact_surface=str(pctx.updated_phys.get("contact_surface") or _flow_ch.get("contact_surface") or ""),
                    action_str=_act_str_ch,
                    meta_pose_actors=pctx.meta_pose_actors,
                )
        else:
            for _ak_clr, _a_clr in _actors_ch.items():
                if _ak_clr == _pk_ch or not isinstance(_a_clr, dict):
                    continue
                if str(_ak_clr).strip().lower() not in pctx.meta_action_actors:
                    _a_clr.pop("current_action", None)
            if _pk_ch and not _pk_incap and isinstance(_actors_ch.get(_pk_ch), dict):
                _raw_llm_act = ""
                _raw_poses_ch = pctx.phys_updates.get("actors") if isinstance(pctx.phys_updates.get("actors"), dict) else {}
                if isinstance(_raw_poses_ch.get(_pk_ch), dict):
                    _raw_llm_act = str(_raw_poses_ch[_pk_ch].get("action") or "").strip()
                _st_mgr = pctx.session.get("scene_stage_state") if isinstance(pctx.session, dict) and isinstance(pctx.session.get("scene_stage_state"), dict) else {}
                _pa_ch = _st_mgr.get("player_anchors") if isinstance(_st_mgr.get("player_anchors"), dict) else {}
                _cov_ch = any(isinstance(v, dict) and v.get("cover_active") for v in _pa_ch.values())
                _stl_ch = pctx.session.get("stealth_state") if isinstance(pctx.session, dict) and isinstance(pctx.session.get("stealth_state"), dict) else {}
                _is_stl_ch = str(_stl_ch.get("stance") or "").strip().lower() == "stealth"
                _cbt_tgt_ch = str(pctx.updated_phys.get("combat_focus") or "")
                if _cbt_tgt_ch.lower() == "none":
                    _cbt_tgt_ch = ""
                _actors_ch[_pk_ch]["current_action"] = resolve_non_intimate_player_action(
                    pctx.actions,
                    is_combat=bool(pctx.is_combat),
                    combat_target=_cbt_tgt_ch,
                    is_stealth=_is_stl_ch,
                    cover_active=_cov_ch,
                    dialogue_partners=list(getattr(pctx, "dps", None) or []),
                    llm_action=_raw_llm_act,
                )

    _apply_wardrobe_transitions_and_discoveries(pctx, deferred_tail_writes=deferred_tail_writes)

    # Unified deterministic environmental wetness, drying & wash/sleep bloodied reconciliation (zero extra SQL when ctx preloaded)
    from mechanics.characters.physical_state import reconcile_actor_conditions

    pctx.updated_phys = reconcile_actor_conditions(
        pctx.updated_phys,
        session=pctx.session,
        party=pctx.party,
        actions=pctx.actions,
        is_combat=pctx.is_combat,
        location_str=pctx.new_loc,
        node_id=pctx.w_new_nid,
        old_day=pctx.w_old_day,
        old_min=pctx.w_old_min,
        new_day=pctx.w_new_day,
        new_min=pctx.w_new_min,
        skip_minutes=pctx.w_skip_mins,
        sleep_mode=pctx.w_sleep_mode,
        calendar_ctx=pctx.w_cal_ctx,
        nodes_by_id=pctx.nodes_by_id,
    )

    if isinstance(pctx.session, dict):
        pctx.session["physical_state"] = pctx.updated_phys
        if "_physical_state" in pctx.session:
            pctx.session["_physical_state"] = pctx.updated_phys
    if deferred_tail_writes is not None:
        deferred_tail_writes.append(("physical_state", (pctx.session_id, pctx.updated_phys)))
        if pctx.stage_cover_dirty and pctx.session_id and isinstance(pctx.session, dict):
            _st_copy = pctx.session.get("scene_stage_state")
            if isinstance(_st_copy, dict):
                deferred_tail_writes.append((
                    "callable",
                    lambda _sid=pctx.session_id, _st=dict(_st_copy): db.update_session(_sid, extra={"scene_stage_state": _st}),
                ))
        if pctx.pending_in_person_ts_npcs:
            deferred_tail_writes.append(("in_person_ts", (pctx.session_id, list(pctx.pending_in_person_ts_npcs))))
    else:
        db.update_session_physical_state(pctx.session_id, pctx.updated_phys)
        if pctx.stage_cover_dirty and pctx.session_id and isinstance(pctx.session, dict):
            _st_copy = pctx.session.get("scene_stage_state")
            if isinstance(_st_copy, dict):
                db.update_session(pctx.session_id, extra={"scene_stage_state": _st_copy})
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
        if pctx.session_id and int(pctx.w_new_day or 1) > int(pctx.w_old_day or 1):
            from mechanics.social.factions.factions_engine import process_faction_succession_on_day_rollover
            _succ_turn = _resolve_current_turn_1based(pctx.session, pctx.outcome, ctx=pctx.ctx)
            process_faction_succession_on_day_rollover(
                int(pctx.session_id),
                new_day=int(pctx.w_new_day),
                turn_number=_succ_turn,
            )
