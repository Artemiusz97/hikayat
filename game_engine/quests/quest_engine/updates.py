"""Quest state updates and deterministic inventory/world predicate evaluation.

Belongs here: applying structured quest updates and pre-evaluating quest state predicates against player inventory/world state.
Does not belong here: quest expiration/retaliation (`consequences.py`) or pre-turn waypoint orchestration (`pre_turn.py`).
"""
from __future__ import annotations

import time

import db
import game_engine
from mechanics.system.text_bounds import DISPLAY_TITLE_MAX_LEN, truncate_display_text
from .items_comms import consume_quest_delivery_item_if_needed
from .story_generation import sync_deterministic_campaign_goals


def apply_quest_update(session_id: int, quest_update: dict, party_user_ids: list[int] = None, outcome: dict = None, actions: list[dict] = None, from_llm: bool = False) -> dict | None:
    """Process a single quest update dict OR an outcome/scene dict containing quest_updates / _quest_update.
    Returns a reward notice dict if a quest was completed, otherwise None.
    """
    if not quest_update or not isinstance(quest_update, dict):
        return None

    # Handle outer outcome/scene dict containing quest_updates array
    if "quest_updates" in quest_update and isinstance(quest_update["quest_updates"], list):
        notices = []
        for qu in quest_update["quest_updates"]:
            if isinstance(qu, dict):
                n = game_engine.apply_quest_update(session_id, qu, party_user_ids=party_user_ids, outcome=outcome or quest_update, actions=actions, from_llm=from_llm)
                if n and n.get("claimed"):
                    notices.append(n)
        return notices[0] if notices else None

    title = quest_update.get("title")
    quest_type = quest_update.get("quest_type") or "Main Quest"
    objective = quest_update.get("objective")
    progress = quest_update.get("progress") or ""
    current_clues = quest_update.get("current_clues") or ""
    status = quest_update.get("status") or "Active"
    try:
        reward_xp = int(quest_update.get("reward_xp") if quest_update.get("reward_xp") is not None else 120)
    except (ValueError, TypeError):
        reward_xp = 120
    try:
        reward_gold = int(quest_update.get("reward_gold") if quest_update.get("reward_gold") is not None else 35)
    except (ValueError, TypeError):
        reward_gold = 35
    reward_item = str(quest_update.get("reward_item", "") or "").strip()[:DISPLAY_TITLE_MAX_LEN].rstrip()

    session = db.get_session(session_id)
    quest_id = quest_update.get("quest_id")

    # Try matching by quest_id first (most reliable), then by title
    matched_quest = None
    if quest_id:
        matched_quest = db.get_quest_by_id(session_id, quest_id)
        # If the quest_id didn't match (e.g. LLM invented an ID), fall through to title match
        if matched_quest and matched_quest.get("status") not in ("Active", "Available"):
            matched_quest = None  # Don't update already-completed quests

    if not matched_quest and title:
        active_quests = db.get_session_quests(session_id, status="Active", resolve_schedule=False)
        for q in active_quests:
            if q["title"].lower() == title.lower():
                matched_quest = q
                break

    # Phase 5 Guard: Zero LLM Objective Authority (D1, D11)
    if from_llm and not quest_update.get("_server_authoritative"):
        if not matched_quest:
            return None
        status = matched_quest.get("status") or "Active"
        reward_xp = matched_quest.get("reward_xp", reward_xp)
        reward_gold = matched_quest.get("reward_gold", reward_gold)
        reward_item = matched_quest.get("reward_item", reward_item)

    if matched_quest:
        quest_id = matched_quest["quest_id"]
        if not title:
            title = matched_quest.get("title")
        if not objective:
            objective = matched_quest.get("objective")
        if not quest_type or quest_type == "Main Quest":
            quest_type = matched_quest.get("quest_type") or "Main Quest"
    elif not quest_id:
        import uuid
        prefix = "BNT" if "bounty" in str(quest_type).lower() else "QST"
        quest_id = f"{prefix}-{uuid.uuid4().hex[:8].upper()}"

    quest_notes = quest_update.get("quest_notes") or (session.get("quest_notes") if session else None)
    if quest_notes:
        quest_notes = game_engine.format_concise_bullets(quest_notes, max_bullets=5)

    is_sq = 1 if (str(quest_type).lower() in ("story quest", "main quest") or "chapter" in str(title or "").lower()) else 0
    if matched_quest and matched_quest.get("is_story_quest"):
        is_sq = 1

    # Pre-Flight Ruling 3: Protect Prologue quests & veiled state from non-authoritative opening/turn overwrites.
    from mechanics.narrative.quests.prologue_compiler import is_prologue_quest
    _sess_extra_u = (session or {}).get("extra") if isinstance((session or {}).get("extra"), dict) else {}
    _sess_phase_u = str((session or {}).get("campaign_phase") or _sess_extra_u.get("campaign_phase") or "").strip().lower()
    if not quest_update.get("_server_authoritative"):
        if is_prologue_quest(matched_quest) or (is_sq and _sess_phase_u == "prologue"):
            return None

    # If this looks like a Story Quest update but has no specific title, update the active story quest instead
    if is_sq and not matched_quest:
        active_sq = db.get_active_story_quest(session_id)
        if active_sq:
            matched_quest = active_sq
            quest_id = active_sq["quest_id"]
            if not title or title in ("Active Objective", "Complete objective.", ""):
                title = active_sq["title"]
            if not objective or objective in ("Complete objective.", ""):
                objective = active_sq["objective"]

    # Update Goal Progress % deterministically from chapter & Story Quest completion (D11)
    cur_ch = db.get_session_chapter(session_id) or 1
    sync_deterministic_campaign_goals(session_id)

    # Abort if still no real title — don't create garbage placeholder rows
    if not title or title in ("Active Objective", "Complete objective.", ""):
        return None

    # Preserve existing reward values for Story Quests and bounties (prevent turn LLMs from downgrading rewards)
    if matched_quest:
        if is_sq and matched_quest.get("reward_xp", 0) > 0:
            reward_xp = matched_quest["reward_xp"]
            reward_gold = matched_quest.get("reward_gold", reward_gold)
        else:
            if reward_xp <= 35 and matched_quest.get("reward_xp", 0) > 35:
                reward_xp = matched_quest["reward_xp"]
            if reward_gold <= 10 and matched_quest.get("reward_gold", 0) > 10:
                reward_gold = matched_quest["reward_gold"]
        if not reward_item and matched_quest.get("reward_item"):
            reward_item = matched_quest["reward_item"]

    # Merge existing clues with newly received clues. Cap new clues at 1 per turn. Keep up to 20 unique notes total.
    # DISABLE clues entirely during active combat sequence!
    session_enemies = game_engine.get_active_enemies(session)
    outcome_enemies = game_engine.get_active_enemies(outcome)
    is_combat = bool(session_enemies or outcome_enemies or (outcome and (outcome.get("_combat_log") or outcome.get("_enemy_attack_notice"))))

    existing_clues = game_engine.parse_clue_list(matched_quest.get("current_clues")) if matched_quest else []
    incoming_clues = [] if is_combat else game_engine.parse_clue_list(current_clues)
    merged_clues = list(existing_clues)
    new_added = 0
    newly_discovered_clue = None
    if not is_combat:
        for c in incoming_clues:
            if c and game_engine._is_valid_investigation_note(c) and not game_engine._is_similar_clue(c, merged_clues):
                merged_clues.append(c)
                new_added += 1
                if new_added >= 1:
                    newly_discovered_clue = c
                    try:
                        from mechanics.narrative.quests.clues import categorize_clue
                        cur_loc = session.get("current_location", "") if session else ""
                        db.add_session_clue(
                            session_id=session_id,
                            title=truncate_display_text(c, DISPLAY_TITLE_MAX_LEN),
                            lead_text=c,
                            category=categorize_clue(c),
                            source_location=cur_loc,
                            quest_id=quest_id or "",
                            chapter=cur_ch
                        )
                    except Exception:
                        pass
                    break
    if merged_clues:
        current_clues = "\n".join(f"• {c}" for c in merged_clues[:20])
    else:
        current_clues = ""

    # Sub-quest checkmarks logic: preserve completed status and merge updates
    existing_sub_objs = matched_quest.get("sub_objectives", []) if matched_quest else []
    already_completed_ids = set()
    already_completed_texts = set()
    for so in existing_sub_objs:
        if isinstance(so, dict) and so.get("completed"):
            already_completed_ids.add(str(so.get("id", "")))
            if so.get("text"): already_completed_texts.add(so.get("text", "").strip().lower())
            if so.get("archetype"): already_completed_texts.add(so.get("archetype", "").strip().lower())

    sub_objs = [dict(so) for so in existing_sub_objs if isinstance(so, dict)] if existing_sub_objs else []

    new_sub_objs = quest_update.get("sub_quests") or quest_update.get("sub_objectives")
    if new_sub_objs and isinstance(new_sub_objs, list):
        if not sub_objs:
            for idx, item in enumerate(new_sub_objs, 1):
                if isinstance(item, str):
                    sub_objs.append({"id": idx, "archetype": "Objective", "text": item.strip(), "completed": False})
                elif isinstance(item, dict):
                    sub_objs.append({
                        "id": item.get("id", idx),
                        "archetype": item.get("archetype", "Objective"),
                        "text": (item.get("text") or item.get("objective") or "").strip(),
                        "completed": bool(item.get("completed"))
                    })
        else:
            for idx, item in enumerate(new_sub_objs, 1):
                if idx <= len(sub_objs):
                    if isinstance(item, dict):
                        if item.get("text"): sub_objs[idx-1]["text"] = item["text"].strip()
                        if item.get("archetype"): sub_objs[idx-1]["archetype"] = item["archetype"].strip()
                        if item.get("completed"): sub_objs[idx-1]["completed"] = True
                else:
                    if isinstance(item, dict):
                        sub_objs.append({
                            "id": item.get("id", idx),
                            "archetype": item.get("archetype", "Objective"),
                            "text": (item.get("text") or item.get("objective") or "").strip(),
                            "completed": bool(item.get("completed"))
                        })

    # Restore completed status for any sub-objective that was ALREADY completed in DB
    for so in sub_objs:
        so_id_str = str(so.get("id", ""))
        so_text_lower = (so.get("text") or "").strip().lower()
        so_arch_lower = (so.get("archetype") or "").strip().lower()
        if so_id_str in already_completed_ids or so_text_lower in already_completed_texts or so_arch_lower in already_completed_texts:
            so["completed"] = True

    # Process explicit completion IDs sent by LLM in JSON
    completed_ids = quest_update.get("completed_sub_quest_ids") or quest_update.get("completed_sub_objective_ids") or []
    newly_completed = []
    if completed_ids and isinstance(completed_ids, list):
        active_enemies = (game_engine.get_active_enemies(outcome) or game_engine.get_active_enemies(session)) if outcome else []
        has_active_hostiles = bool(active_enemies and not outcome.get("_combat_resolved"))
        turn_count = len(session.get("history", [])) if session else 0

        for so in sub_objs:
            so_id_str = str(so.get("id", ""))
            so_text_lower = (so.get("text") or "").lower()
            so_arch_lower = (so.get("archetype") or "").lower()
            for cid in completed_ids:
                cid_str = str(cid).strip().lower()
                if cid_str == so_id_str or (cid_str and (cid_str in so_text_lower or cid_str in so_arch_lower or so_arch_lower in cid_str)):
                    # GUARDRAIL 1: Combat / delve / recovery sub-quests cannot complete while hostile enemies are active
                    requires_combat_or_delve = any(kw in so_text_lower for kw in ("survive", "defeat", "slay", "kill", "recover", "retrieve", "escape", "delve", "combat", "fight", "confront", "infiltrate"))
                    if has_active_hostiles and requires_combat_or_delve:
                        continue
                    # GUARDRAIL 2: Multi-step delve/recovery sub-quests cannot complete on Turn 1 / opening scene
                    if turn_count <= 1 and any(kw in so_text_lower for kw in ("survive", "recover the", "retrieve the", "slay the", "defeat the", "delve through")):
                        continue
                    # GUARDRAIL 3: WAYPOINT PROGRESSION GUARDRAIL: If this sub-objective has active/pending waypoint stages in DB, it CANNOT complete until all stages are finished
                    if quest_id and so.get("id") is not None:
                        active_wp = db.get_active_waypoint(session_id, quest_id, so["id"])
                        if active_wp is not None:
                            continue

                    if not so.get("completed"):
                        so["completed"] = True
                        newly_completed.append(so)
                        consume_quest_delivery_item_if_needed(session_id, matched_quest or quest_update, party_user_ids, sub_obj=so)
                    break

    # Deterministic Clue Grounding: If an investigation/clue sub-objective completed, append a structured clue note
    for nco in newly_completed:
        n_text = (nco.get("text") or "").strip()
        if any(k in n_text.lower() for k in ("investigate", "discover", "uncover", "search", "interview", "interrogate", "examine", "clue", "evidence", "find")):
            clue_cand = f"Discovered lead: {n_text}"
            if not game_engine._is_similar_clue(clue_cand, merged_clues):
                merged_clues.append(clue_cand)
                if not newly_discovered_clue:
                    newly_discovered_clue = clue_cand
                try:
                    from mechanics.narrative.quests.clues import categorize_clue
                    cur_loc = session.get("current_location", "") if session else ""
                    db.add_session_clue(
                        session_id=session_id,
                        title=truncate_display_text(n_text, DISPLAY_TITLE_MAX_LEN),
                        lead_text=n_text,
                        category=categorize_clue(n_text),
                        source_location=cur_loc,
                        linked_npc=str(nco.get("target_npc") or ""),
                        quest_id=quest_id or "",
                        chapter=cur_ch
                    )
                except Exception:
                    pass

    if merged_clues:
        current_clues = "\n".join(f"• {c}" for c in merged_clues[:20])

    # Two-Phase Climax State Machine:
    # 1. Story Quest CANNOT complete if any sub-objectives are pending.
    # 2. Phase 1 (Sub-Objective 3/3 Done on Turn N): Quest MUST stay 'Active' so the LLM stages the Climax Encounter!
    # 3. Phase 2 (Climax Overcome on Turn N+1): Only when all sub-objectives were ALREADY complete before this turn started
    #    AND the player successfully overcomes the Climax Encounter (LLM returns status='Completed') does it mark Completed.
    if is_sq and sub_objs:
        raw_req_status = str(quest_update.get("status", "")).strip().lower()
        allow_authoritative = (not from_llm) or bool(quest_update.get("_server_authoritative"))
        if allow_authoritative and raw_req_status == "failed":
            status = "Failed"
        else:
            all_done = db.is_quest_main_objectives_complete(sub_objs)
            existing_all_done = bool(
                existing_sub_objs
                and len(existing_sub_objs) == len(sub_objs)
                and db.is_quest_main_objectives_complete(existing_sub_objs)
            )

            if not all_done:
                status = "Active"
            elif all_done:
                if not existing_all_done:
                    # Phase 1: 3/3 sub-objectives just completed this turn!
                    # Force status to Active so the Climax Encounter / Boss is fought and resolved.
                    status = "Active"
                else:
                    # Phase 2: All sub-objectives were already complete when the turn started.
                    # If the player overcame the climax (successful climax check) or authoritative caller requested completion, mark Completed!
                    llm_requested_complete = allow_authoritative and (raw_req_status == "completed")
                    from mechanics.intimacy.intimate_excitement import is_intimate_action_label as _q_is_intimate_lbl
                    action_is_climax = any(
                        not _q_is_intimate_lbl(str(a.get("label", ""))) and (
                            bool(a.get("is_climax_action")) or
                            str(a.get("contract_type", "")).lower() == "climax" or
                            "[story climax]" in str(a.get("label", "")).lower() or
                            "⚡" in str(a.get("label", "")) or
                            "climax" in str(a.get("label", "")).lower()
                        )
                        for a in (actions or [])
                    )
                    action_succeeded = any(
                        (hasattr(a.get("check"), "succeeded") and a["check"].succeeded) or
                        (isinstance(a.get("check"), dict) and a["check"].get("succeeded")) or
                        (a.get("stat") in ("NONE", "FREE") or a.get("requirement", 0) <= 0)
                        for a in (actions or [])
                    )
                    if action_is_climax and action_succeeded:
                        status = "Completed"
                    else:
                        status = "Completed" if llm_requested_complete else "Active"
    elif not is_sq:
        raw_status = str(quest_update.get("status", "")).strip().lower()
        if raw_status == "completed":
            status = "Completed"
        elif raw_status == "failed":
            status = "Failed"
        elif matched_quest and matched_quest.get("status") in ("Completed", "Failed"):
            status = matched_quest["status"]
        else:
            status = "Active"
    
    main_only_sos = [so for so in sub_objs if isinstance(so, dict) and not bool(so.get("is_optional"))]
    clues_req = len(main_only_sos) if main_only_sos else (len(sub_objs) if sub_objs else 1)

    if is_sq and sub_objs:
        has_structured = any(isinstance(so, dict) and ("is_optional" in so or so.get("id") == 0) for so in sub_objs)
        if has_structured and main_only_sos:
            m0 = main_only_sos[0]
            done_st = int(m0.get("completed_stages") or (1 if m0.get("completed") else 0))
            tot_st = max(1, int(m0.get("total_stages") or 1))
            progress = "1/1 Main Objective" if m0.get("completed") else f"{done_st}/{tot_st} Main Stages"
        else:
            done_count = sum(1 for so in sub_objs if isinstance(so, dict) and so.get("completed"))
            total_count = len(sub_objs)
            progress = f"{done_count}/{total_count} Cleared"

    db.upsert_quest(
        session_id=session_id,
        quest_id=quest_id,
        quest_type=quest_type,
        title=title,
        objective=objective or "Complete objective.",
        progress=progress,
        current_clues=current_clues,
        status=status,
        reward_xp=reward_xp,
        reward_gold=reward_gold,
        reward_stat_points=0,
        reward_item=reward_item,
        is_story_quest=is_sq,
        clues_required=clues_req,
        quest_notes=quest_notes,
        sub_objectives=sub_objs
    )

    # Sync quest_waypoints status (never overwrite uncompleted Optional `sub_obj_id > 0` rows on Main completion)
    has_structured_wps = any(isinstance(so, dict) and ("is_optional" in so or so.get("id") == 0) for so in sub_objs)
    with db.get_conn() as conn:
        if sub_objs:
            for so in sub_objs:
                if isinstance(so, dict) and so.get("completed"):
                    so_id = so.get("id")
                    if so_id is not None:
                        conn.execute(
                            "UPDATE quest_waypoints SET status='completed', updated_at=? WHERE session_id=? AND quest_id=? AND sub_obj_id=?",
                            (time.time(), session_id, quest_id, so_id)
                        )
        if status == "Completed":
            if has_structured_wps:
                conn.execute(
                    "UPDATE quest_waypoints SET status='completed', updated_at=? WHERE session_id=? AND quest_id=? AND (sub_obj_id IS NULL OR sub_obj_id = 0)",
                    (time.time(), session_id, quest_id)
                )
            else:
                conn.execute(
                    "UPDATE quest_waypoints SET status='completed', updated_at=? WHERE session_id=? AND quest_id=?",
                    (time.time(), session_id, quest_id)
                )
        elif status == "Failed":
            conn.execute(
                "UPDATE quest_waypoints SET status='failed', updated_at=? WHERE session_id=? AND quest_id=?",
                (time.time(), session_id, quest_id)
            )

    if status == "Completed" and party_user_ids:
        try:
            from game_engine.quests.quest_lifecycle import complete_remediation_bounty_if_linked
            complete_remediation_bounty_if_linked(session_id, quest_id)
        except Exception:
            pass
        notice = db.claim_quest_reward(session_id, quest_id, party_user_ids)
        if notice and notice.get("claimed") and (notice.get("is_story_quest") or is_sq):
            from game_engine.quests.quest_lifecycle import resolve_chapter_transition
            ch_res = resolve_chapter_transition(
                session_id=session_id,
                quest=matched_quest or {"quest_id": quest_id, "title": title, "is_story_quest": 1},
                status="Completed",
                party_user_ids=party_user_ids,
                outcome=outcome,
            )
            if ch_res.get("epilogue_ready"):
                notice["epilogue_ready"] = True
                notice["epilogue_choices"] = ch_res.get("epilogue_choices") or []
                notice["chronicle_tapestry"] = ch_res.get("chronicle_tapestry") or {}
            if newly_discovered_clue:
                notice["newly_discovered_clue"] = newly_discovered_clue
            return notice

        if newly_discovered_clue:
            notice["newly_discovered_clue"] = newly_discovered_clue
        return notice

    if status == "Failed" and is_sq and session_id:
        from game_engine.quests.quest_lifecycle import resolve_chapter_transition
        ch_fail_res = resolve_chapter_transition(
            session_id=session_id,
            quest=matched_quest or {"quest_id": quest_id, "title": title, "is_story_quest": 1},
            status="Failed",
            reason=str(quest_update.get("reason") or ""),
            party_user_ids=party_user_ids,
            outcome=outcome,
        )
        return {
            "title": title,
            "quest_type": quest_type,
            "claimed": False,
            "failed": True,
            "hard_game_over": bool(ch_fail_res.get("hard_game_over")),
            "fallen_world": bool(ch_fail_res.get("fallen_world")),
            "fail_forward": bool(ch_fail_res.get("fail_forward")),
            "next_quest_id": ch_fail_res.get("next_quest_id"),
            "world_scar": ch_fail_res.get("world_scar"),
        }

    previously_claimed = bool(matched_quest and matched_quest.get("reward_claimed"))

    # If just claimed, return the notice, plus any newly completed sub-quests or clues
    if status == "Completed" and not previously_claimed:
        return {
            "title": title,
            "quest_type": quest_type,
            "claimed": True,
            "xp": reward_xp,
            "gold": reward_gold,
            "item": reward_item,
            "newly_completed_sub_quests": newly_completed,
            "newly_discovered_clue": newly_discovered_clue
        }
    
    if newly_completed or newly_discovered_clue:
        return {
            "title": title,
            "quest_type": quest_type,
            "claimed": False,
            "newly_completed_sub_quests": newly_completed,
            "newly_discovered_clue": newly_discovered_clue
        }
        
    return None

def evaluate_quest_state_predicates(
    session_id: int,
    user_id: int = None,
    event_info: dict = None
) -> list[dict]:
    """
    Dual-layer predicate evaluator for active quests and sub-objectives.
    Runs pre-turn and on reactive event triggers (e.g. ItemGained, NPCStatusChanged).
    - ACQUISITION quests: checks player unequipped inventory against required_item & required_item_count.
      - If held >= required: auto-advances pre-final waypoints to completed, activates final delivery waypoint,
        and sets quest progress to 'Ready to deliver <item> (<held>/<req>)'.
      - If 0 < held < required: updates quest progress to '<held>/<req> <item> Collected'.
    - Also evaluates Story Quest sub-objectives with blueprint_id == 'ACQUISITION'.
    - NEUTRALIZATION / ESCORT quests: handles NPCStatusChangedEvent to advance waypoints if target NPC status changed.
    Returns list of notification/update dicts.
    """
    from mechanics.narrative.quests.blueprints import (
        get_blueprint_for_archetype,
        infer_required_item_and_count_from_text,
        find_matching_inventory_items_for_quest,
    )

    if not session_id:
        return []

    party_uids = []
    if user_id:
        party_uids.append(user_id)
    sess = db.get_session_meta(session_id)
    if sess:
        if sess.get("host_user_id") and sess["host_user_id"] not in party_uids:
            party_uids.append(sess["host_user_id"])
        if sess.get("user_id") and sess["user_id"] not in party_uids:
            party_uids.append(sess["user_id"])
    if not party_uids:
        try:
            with db.get_conn() as conn:
                row = conn.execute("SELECT user_id FROM characters LIMIT 1").fetchone()
                if row and row["user_id"]:
                    party_uids.append(row["user_id"])
        except Exception:
            pass
    if not party_uids:
        party_uids = [1]

    # Pool unequipped inventory items across party
    all_inventory = []
    for uid in party_uids:
        all_inventory.extend(db.get_inventory(uid, session_id=session_id))

    active_quests = db.get_session_quests(session_id, status="Active", resolve_schedule=False)
    results = []

    for q in active_quests:
        qid = q.get("quest_id")
        if not qid:
            continue
        bp = q.get("blueprint_id") or get_blueprint_for_archetype(q.get("quest_type", ""), q.get("objective", ""))

        # 1. Top-level ACQUISITION quest
        if bp == "ACQUISITION":
            req_item = (q.get("required_item") or "").strip()
            req_cnt = int(q.get("required_item_count") or 1)
            if not req_item:
                req_item, req_cnt = infer_required_item_and_count_from_text(q.get("objective", ""), q.get("title", ""))

            if req_item:
                matching = find_matching_inventory_items_for_quest(req_item, all_inventory, exclude_equipped=True)
                held_cnt = len(matching)

                wps = db.get_quest_waypoints(session_id, qid, None)
                if wps and len(wps) > 1:
                    max_stage = max(int(w.get("stage_index", 1)) for w in wps)
                    if held_cnt >= req_cnt:
                        with db.get_conn() as conn:
                            conn.execute(
                                "UPDATE quest_waypoints SET status='completed', updated_at=? WHERE session_id=? AND quest_id=? AND sub_obj_id IS NULL AND stage_index < ?",
                                (time.time(), session_id, qid, max_stage)
                            )
                            conn.execute(
                                "UPDATE quest_waypoints SET status='active', updated_at=? WHERE session_id=? AND quest_id=? AND sub_obj_id IS NULL AND stage_index = ?",
                                (time.time(), session_id, qid, max_stage)
                            )
                        new_prog = f"Ready to deliver {req_item} ({held_cnt}/{req_cnt})"
                        if q.get("progress") != new_prog:
                            with db.get_conn() as conn:
                                conn.execute(
                                    "UPDATE quests SET progress=?, required_item=?, required_item_count=?, updated_at=? WHERE session_id=? AND quest_id=?",
                                    (new_prog, req_item, req_cnt, time.time(), session_id, qid)
                                )
                            results.append({"quest_id": qid, "type": "inventory_ready", "progress": new_prog, "required_item": req_item, "held_count": held_cnt})
                    elif held_cnt > 0:
                        new_prog = f"{held_cnt}/{req_cnt} {req_item} Collected"
                        if q.get("progress") != new_prog:
                            with db.get_conn() as conn:
                                conn.execute(
                                    "UPDATE quests SET progress=?, required_item=?, required_item_count=?, updated_at=? WHERE session_id=? AND quest_id=?",
                                    (new_prog, req_item, req_cnt, time.time(), session_id, qid)
                                )
                            results.append({"quest_id": qid, "type": "partial_progress", "progress": new_prog, "required_item": req_item, "held_count": held_cnt})
                elif not wps and held_cnt >= req_cnt:
                    new_prog = f"Ready to deliver {req_item} ({held_cnt}/{req_cnt})"
                    if q.get("progress") != new_prog:
                        with db.get_conn() as conn:
                            conn.execute(
                                "UPDATE quests SET progress=?, required_item=?, required_item_count=?, updated_at=? WHERE session_id=? AND quest_id=?",
                                (new_prog, req_item, req_cnt, time.time(), session_id, qid)
                            )
                        results.append({"quest_id": qid, "type": "inventory_ready", "progress": new_prog, "required_item": req_item, "held_count": held_cnt})

        # 2. Sub-objectives (Story Quests & Multi-branch quests)
        sub_objs = q.get("sub_objectives") or []
        if isinstance(sub_objs, list) and sub_objs:
            sub_dirty = False
            for so in sub_objs:
                if not isinstance(so, dict) or so.get("completed"):
                    continue
                so_id = so.get("id")
                if so_id is None:
                    continue
                so_bp = so.get("blueprint_id") or get_blueprint_for_archetype(so.get("archetype", ""), so.get("text", ""))
                if so_bp == "ACQUISITION":
                    so_req_item = (so.get("required_item") or "").strip()
                    so_req_cnt = int(so.get("required_item_count") or 1)
                    if not so_req_item:
                        so_req_item, so_req_cnt = infer_required_item_and_count_from_text(so.get("text", ""))
                        if so_req_item:
                            so["required_item"] = so_req_item
                            so["required_item_count"] = so_req_cnt
                            sub_dirty = True
                    
                    if so_req_item:
                        so_matching = find_matching_inventory_items_for_quest(so_req_item, all_inventory, exclude_equipped=True)
                        so_held = len(so_matching)

                        so_wps = db.get_quest_waypoints(session_id, qid, so_id)
                        if so_wps and len(so_wps) > 1:
                            so_max_stage = max(int(w.get("stage_index", 1)) for w in so_wps)
                            if so_held >= so_req_cnt:
                                with db.get_conn() as conn:
                                    conn.execute(
                                        "UPDATE quest_waypoints SET status='completed', updated_at=? WHERE session_id=? AND quest_id=? AND sub_obj_id=? AND stage_index < ?",
                                        (time.time(), session_id, qid, so_id, so_max_stage)
                                    )
                                    conn.execute(
                                        "UPDATE quest_waypoints SET status='active', updated_at=? WHERE session_id=? AND quest_id=? AND sub_obj_id=? AND stage_index = ?",
                                        (time.time(), session_id, qid, so_id, so_max_stage)
                                    )
                                new_so_prog = f"Ready to deliver {so_req_item} ({so_held}/{so_req_cnt})"
                                if so.get("progress") != new_so_prog:
                                    so["progress"] = new_so_prog
                                    sub_dirty = True
                                    results.append({"quest_id": qid, "sub_obj_id": so_id, "type": "inventory_ready", "progress": new_so_prog})
                            elif so_held > 0:
                                new_so_prog = f"{so_held}/{so_req_cnt} {so_req_item} Collected"
                                if so.get("progress") != new_so_prog:
                                    so["progress"] = new_so_prog
                                    sub_dirty = True
                                    results.append({"quest_id": qid, "sub_obj_id": so_id, "type": "partial_progress", "progress": new_so_prog})
            if sub_dirty:
                sub_objs_json = db._clean_sub_objectives_for_storage(sub_objs)
                with db.get_conn() as conn:
                    conn.execute(
                        "UPDATE quests SET sub_objectives_json=?, updated_at=? WHERE session_id=? AND quest_id=?",
                        (sub_objs_json, time.time(), session_id, qid)
                    )

        # 3. Reactive NPCStatusChanged check
        if event_info and event_info.get("type") in ("NPCStatusChanged", "NPCStatusChangedEvent"):
            target_status = str(event_info.get("status") or "").strip().lower()
            changed_npc = str(event_info.get("name") or "").strip().lower()
            if target_status in ("deceased", "captured", "disappeared", "spared"):
                def advance_waypoint_stage(_sid: int, _qid: str, _so_id):
                    _wp = db.get_active_waypoint(_sid, _qid, _so_id)
                    if not _wp:
                        return None
                    _st_idx = int(_wp["stage_index"]) if _wp.get("stage_index") is not None else 0
                    return db.advance_waypoint(_sid, _qid, _st_idx, _so_id)
                top_active_wp = db.get_active_waypoint(session_id, qid, None)
                if top_active_wp:
                    wp_npc = str(top_active_wp.get("target_npc") or "").strip().lower()
                    if wp_npc and (wp_npc in changed_npc or changed_npc in wp_npc):
                        adv_res = advance_waypoint_stage(session_id, qid, None)
                        results.append({"quest_id": qid, "type": "npc_status_advanced", "npc": changed_npc, "status": target_status, "adv_res": adv_res})

                if isinstance(sub_objs, list) and sub_objs:
                    for so in sub_objs:
                        if not isinstance(so, dict) or so.get("completed"):
                            continue
                        so_id = so.get("id")
                        if so_id is None:
                            continue
                        so_active_wp = db.get_active_waypoint(session_id, qid, so_id)
                        if so_active_wp:
                            so_wp_npc = str(so_active_wp.get("target_npc") or "").strip().lower()
                            if so_wp_npc and (so_wp_npc in changed_npc or changed_npc in so_wp_npc):
                                adv_res = advance_waypoint_stage(session_id, qid, so_id)
                                results.append({"quest_id": qid, "sub_obj_id": so_id, "type": "npc_status_advanced", "npc": changed_npc, "status": target_status, "adv_res": adv_res})

    return results
