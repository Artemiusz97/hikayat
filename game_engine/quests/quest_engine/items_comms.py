"""Quest stage item acquisition, delivery consumption, and mid-quest comms messaging.

Belongs here: deterministic stage item grants/consumption and NPC comms dispatch for quest milestones.
Does not belong here: pre-turn orchestration (`pre_turn.py`) or SQLite schema definitions (`db/quests/`).
"""
from __future__ import annotations

import db


def grant_stage_acquisition_item_if_needed(
    session_id: int,
    quest: dict,
    completed_stage_index: int,
    total_stages: int,
    party_user_ids: list[int] = None,
    sub_obj: dict = None,
) -> str | None:
    """
    When a non-final stage of an ACQUISITION quest/sub-objective completes, guarantees
    that the required item is in the player's inventory so the final delivery stage
    can consume it. Eliminates ghost item bugs.
    """
    if completed_stage_index >= total_stages:
        return None

    from mechanics.narrative.quests.blueprints import (
        get_blueprint_for_archetype,
        infer_required_item_and_count_from_text,
        find_matching_inventory_items_for_quest,
    )

    bp = (sub_obj.get("blueprint_id") if sub_obj else (quest.get("blueprint_id") if quest else None)) or ""
    if not bp:
        bp = get_blueprint_for_archetype(
            (sub_obj.get("archetype") if sub_obj else (quest.get("quest_type") if quest else "")) or "",
            (sub_obj.get("text") if sub_obj else (quest.get("objective") if quest else "")) or ""
        )
    if bp != "ACQUISITION":
        return None

    req_item = (sub_obj.get("required_item") if sub_obj else (quest.get("required_item") if quest else "")) or ""
    req_cnt = int((sub_obj.get("required_item_count") if sub_obj else (quest.get("required_item_count") if quest else 1)) or 1)
    if not req_item:
        req_item, req_cnt = infer_required_item_and_count_from_text(
            (sub_obj.get("text") if sub_obj else (quest.get("objective") if quest else "")) or "",
            (quest.get("title") if quest else "") or ""
        )
    if not req_item:
        return None

    party_uids = list(party_user_ids or [])
    if not party_uids and session_id:
        sess = db.get_session(session_id)
        if sess:
            if sess.get("host_user_id"):
                party_uids.append(sess["host_user_id"])
            elif sess.get("user_id"):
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

    matching = []
    for uid in party_uids:
        inv = db.get_inventory(uid, session_id=session_id)
        matching.extend(find_matching_inventory_items_for_quest(req_item, inv, exclude_equipped=True))
    held_cnt = len(matching)

    if held_cnt < req_cnt:
        needed = req_cnt - held_cnt
        target_uid = party_uids[0]
        label = sub_obj.get("text") if sub_obj else quest.get("title", "Quest")
        desc = f"Acquired for {label}"
        for _ in range(needed):
            db.add_item(target_uid, req_item, "Quest Item", desc, slot_cost=0, force=True, session_id=session_id)
        return req_item
    return None


def consume_quest_delivery_item_if_needed(
    session_id: int,
    quest: dict,
    party_user_ids: list[int] = None,
    sub_obj: dict = None,
) -> str | None:
    """
    When an ACQUISITION quest or sub-objective completes, removes the required number
    of unequipped matching items from player inventory. Strictly preserves equipped items.
    """
    if sub_obj and sub_obj.get("delivery_consumed"):
        return None

    qid = quest.get("quest_id") if quest else None
    q_full = db.get_quest_by_id(session_id, qid) if (session_id and qid) else quest
    if not sub_obj and q_full and q_full.get("delivery_consumed"):
        return None

    from mechanics.narrative.quests.blueprints import (
        get_blueprint_for_archetype,
        infer_required_item_and_count_from_text,
        find_matching_inventory_items_for_quest,
    )

    bp = (sub_obj.get("blueprint_id") if sub_obj else (q_full.get("blueprint_id") if q_full else None)) or ""
    if not bp:
        bp = get_blueprint_for_archetype(
            (sub_obj.get("archetype") if sub_obj else (q_full.get("quest_type") if q_full else "")) or "",
            (sub_obj.get("text") if sub_obj else (q_full.get("objective") if q_full else "")) or ""
        )
    if bp != "ACQUISITION":
        return None

    req_item = (sub_obj.get("required_item") if sub_obj else (q_full.get("required_item") if q_full else "")) or ""
    req_cnt = int((sub_obj.get("required_item_count") if sub_obj else (q_full.get("required_item_count") if q_full else 1)) or 1)
    if not req_item:
        req_item, req_cnt = infer_required_item_and_count_from_text(
            (sub_obj.get("text") if sub_obj else (q_full.get("objective") if q_full else "")) or "",
            (q_full.get("title") if q_full else "") or ""
        )
    if not req_item:
        return None

    party_uids = list(party_user_ids or [])
    if not party_uids and session_id:
        sess = db.get_session(session_id)
        if sess:
            if sess.get("host_user_id"):
                party_uids.append(sess["host_user_id"])
            elif sess.get("user_id"):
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

    consumed = 0
    for uid in party_uids:
        if consumed >= req_cnt:
            break
        inv = db.get_inventory(uid, session_id=session_id)
        matching = find_matching_inventory_items_for_quest(req_item, inv, exclude_equipped=True)
        for item in matching:
            if consumed >= req_cnt:
                break
            if db.remove_item(uid, item["id"], force=True, session_id=session_id):
                consumed += 1

    if sub_obj:
        sub_obj["delivery_consumed"] = 1
    elif q_full:
        q_full["delivery_consumed"] = 1

    if consumed > 0:
        return f"Consumed {consumed}x {req_item}"
    return None


# -----------------------------------------------------------------------------
# Phase 4 Comms Engine & Cross-System Messaging
# -----------------------------------------------------------------------------

def send_quest_comms_message(
    session_id: int,
    sender_npc_id: str,
    msg_type: str,
    quest_title: str,
    target_npc: str = "",
    target_loc: str = "",
    scen_key: str = "fantasy",
) -> str | None:
    """
    Sends a scenario-appropriate Phone DM / Guild Courier message, persists it to phone_messages,
    and returns the narrator directive string (truthy on success, None on failure).
    """
    from mechanics.narrative.quests.blueprints import format_quest_comms_message
    if not session_id or not sender_npc_id:
        return None
    try:
        channel_prefix, body = format_quest_comms_message(
            scen_key=scen_key,
            sender_name=sender_npc_id,
            msg_type=msg_type,
            quest_title=quest_title,
            target_npc=target_npc,
            target_loc=target_loc,
        )
        full_msg = f"{channel_prefix} {body}"
        db.save_phone_message(
            session_id=session_id,
            contact_npc_id=sender_npc_id,
            sender="npc",
            message=full_msg,
            intent="quest_comms",
        )
        return f"[INCOMING QUEST COMMS - {channel_prefix}]: {body}"
    except Exception:
        return None


def trigger_stage2_midquest_comms_if_eligible(
    session_id: int, quest: dict, session: dict = None
) -> str | None:
    """
    Checks if a quest has advanced to Stage >= 2 and dispatches the mid-quest tactical intel or plea DM.
    Returns the narrator directive string when sent (truthy), or None if not eligible.
    """
    from mechanics.narrative.quests.blueprints import has_quest_note_flag
    from db.quests import append_quest_note_flag_in_db
    qid = quest.get("quest_id", "")
    if not qid:
        return None
    q_fresh = db.get_quest_by_id(session_id, qid) or quest
    q_notes = str(q_fresh.get("quest_notes") or "")
    if has_quest_note_flag(q_notes, "midquest_dm_sent"):
        return None
    cur_active_wp = db.get_active_waypoint(session_id, qid, None)
    if not cur_active_wp or int(cur_active_wp.get("stage_index") or 1) < 2:
        return None

    append_quest_note_flag_in_db(session_id, qid, "midquest_dm_sent", "1")
    scen = (session.get("scenario") if session else "") or "fantasy"
    bp = str(quest.get("blueprint_id") or "")
    client = quest.get("client_npc") or "Guild Handler"
    tgt_npc = cur_active_wp.get("target_npc") or quest.get("target_npc") or ""
    tgt_loc = cur_active_wp.get("target_location") or ""
    if bp in ("NEUTRALIZATION", "SOCIAL_MANIPULATION") and tgt_npc and tgt_npc.strip().lower() != client.strip().lower():
        return send_quest_comms_message(
            session_id=session_id,
            sender_npc_id=tgt_npc,
            msg_type="stage2_target_plea",
            quest_title=quest.get("title", "Quest"),
            target_npc=tgt_npc,
            target_loc=tgt_loc,
            scen_key=scen,
        )
    else:
        return send_quest_comms_message(
            session_id=session_id,
            sender_npc_id=client,
            msg_type="stage2_client_intel",
            quest_title=quest.get("title", "Quest"),
            target_npc=tgt_npc,
            target_loc=tgt_loc,
            scen_key=scen,
        )
