"""Quest stage item acquisition, delivery consumption, and mid-quest comms messaging.

Belongs here: deterministic stage item grants/consumption and NPC comms dispatch for quest milestones.
Does not belong here: pre-turn orchestration (`pre_turn.py`) or SQLite schema definitions (`db/quests/`).
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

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

_MINOR_ERRAND_PREFIXES: tuple[str, ...] = ("RMR-", "MNR-", "MAND-")
_COVERT_RESOLUTION_APPROACHES: frozenset[str] = frozenset(
    {"blackmail_client", "spare_fake_death", "pyrrhic_covert"}
)
_CLOCK_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}\b")


def _extract_present_npc_names(
    present_npcs: Sequence[Any] | None = None,
    session: Mapping[str, Any] | None = None,
) -> list[str]:
    """Extract normalized display names from explicit `present_npcs` (or fallback session fields)."""
    raw_items: list[Any] = []
    if present_npcs is not None:
        raw_items.extend(present_npcs)
    elif isinstance(session, Mapping):
        for key in ("current_npcs", "npcs_present", "dialogue_partners"):
            val = session.get(key)
            if isinstance(val, (list, tuple)):
                raw_items.extend(val)
    names: list[str] = []
    seen_low: set[str] = set()
    for item in raw_items:
        if isinstance(item, Mapping):
            nm = str(item.get("name") or item.get("npc_name") or item.get("contact_name") or "").strip()
        else:
            nm = str(item or "").strip()
        low = nm.lower()
        if nm and low not in ("none", "unknown") and low not in seen_low:
            seen_low.add(low)
            names.append(nm)
    return names


def _is_npc_in_present_list(npc_name: str, present_names: Sequence[str]) -> bool:
    target_low = str(npc_name or "").strip().lower()
    if not target_low:
        return False
    pat = re.compile(rf"(?<!\w){re.escape(target_low)}(?!\w)", re.IGNORECASE)
    for cand in present_names:
        cand_low = str(cand or "").strip().lower()
        if cand_low == target_low or (len(target_low) >= 3 and pat.search(cand_low)):
            return True
    return False


def _resolve_quest_client_name(
    quest: Mapping[str, Any] | None,
    dossier: Mapping[str, Any] | None = None,
) -> str:
    if isinstance(quest, Mapping):
        direct = str(quest.get("client_npc") or "").strip()
        if direct and direct.lower() not in ("none", "unknown"):
            return direct
    if isinstance(dossier, Mapping):
        cast_b = dossier.get("cast_bindings")
        if isinstance(cast_b, Mapping):
            client_b = cast_b.get("client")
            if isinstance(client_b, Mapping):
                bound = str(client_b.get("name") or "").strip()
                if bound and bound.lower() not in ("none", "unknown"):
                    return bound
    return ""


def _scrub_ripple_text(raw: Any) -> str:
    from game_engine.quests.story_director import _scrub_story_prose

    cleaned = _scrub_story_prose(raw)
    cleaned = _CLOCK_TIME_RE.sub("", cleaned)
    cleaned = re.sub(r"\b(?:at|from)\s*(?=[.,;]|$)", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip(" \t\r\n.,;-—")


def _build_one_sentence_ripple(clean_title: str, clean_fallout: str) -> str:
    title_part = clean_title or "the contract"
    if clean_fallout:
        first_sent = re.split(r"(?<=[.!?])\s+", clean_fallout, maxsplit=1)[0].strip(" .!?")
        if first_sent:
            return f"Resolved '{title_part}': {first_sent}."
    return f"Resolved '{title_part}'."


def send_quest_comms_message(
    session_id: int,
    sender_npc_id: str,
    msg_type: str,
    quest_title: str,
    target_npc: str = "",
    target_loc: str = "",
    scen_key: str = "fantasy",
    lang: str = "en",
    outcome_summary: str = "",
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
            lang=lang,
            outcome_summary=outcome_summary,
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
    except (NameError, UnboundLocalError, ImportError):
        raise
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


def trigger_bounty_complete_debrief_if_eligible(
    session_id: int,
    quest: Mapping[str, Any],
    *,
    session: Mapping[str, Any] | None = None,
    present_npcs: Sequence[Any] | None = None,
    outcome_summary: str = "",
) -> str | None:
    """Send a walk-back-free `bounty_complete_debrief` DM/courier once when closing an `in_field` bounty remotely."""
    from mechanics.narrative.quests.blueprints import has_quest_note_flag
    from mechanics.narrative.quests.prologue_compiler import is_prologue_quest

    if not session_id or not isinstance(quest, Mapping):
        return None
    qid = str(quest.get("quest_id") or "").strip()
    if not qid:
        return None
    q_fresh = db.get_quest_by_id(session_id, qid) or dict(quest)
    if bool(q_fresh.get("is_story_quest") or quest.get("is_story_quest")) or str(
        q_fresh.get("quest_type") or quest.get("quest_type") or ""
    ) in ("Story Quest", "Main Quest"):
        return None
    if is_prologue_quest(q_fresh) or is_prologue_quest(quest):
        return None

    dos = db.get_quest_dossier(session_id, qid)
    if isinstance(dos, Mapping):
        if is_prologue_quest(dos):
            return None
        t_rules = dos.get("turn_in_rules")
        if isinstance(t_rules, Mapping) and str(t_rules.get("mode") or "") == "direct_client":
            return None

    if has_quest_note_flag(str(q_fresh.get("quest_notes") or ""), "debrief_dm_sent") or has_quest_note_flag(
        str(quest.get("quest_notes") or ""), "debrief_dm_sent"
    ):
        return None

    sess_meta: Mapping[str, Any] = session if isinstance(session, Mapping) else (db.get_session_meta(session_id) or {})
    present_names = _extract_present_npc_names(present_npcs, sess_meta)
    client_name = _resolve_quest_client_name(q_fresh, dos) or _resolve_quest_client_name(quest, dos)
    if client_name and _is_npc_in_present_list(client_name, present_names):
        return None

    sender_npc_id = client_name or "Guild Handler"
    scen_key = str(sess_meta.get("scenario") or "fantasy")
    lang = str(sess_meta.get("narration_language") or sess_meta.get("language") or "en")
    title = str(q_fresh.get("title") or quest.get("title") or "Bounty")

    directive = send_quest_comms_message(
        session_id=session_id,
        sender_npc_id=sender_npc_id,
        msg_type="bounty_complete_debrief",
        quest_title=title,
        scen_key=scen_key,
        lang=lang,
        outcome_summary=outcome_summary,
    )
    if not directive:
        return None
    db.append_quest_note_flag_in_db(session_id, qid, "debrief_dm_sent", "1")
    return directive


def record_quest_completion_living_world_ripple(
    session_id: int,
    quest: Mapping[str, Any],
    *,
    turn_number: int,
    fallout_summary: str = "",
    present_npcs: Sequence[Any] | None = None,
    is_secret_twist: bool = False,
    scenario_key: str = "fantasy",
) -> dict[str, int]:
    """Persist idempotent NPC memories, chronicle entries, and phone/rumor buzz for quest completion."""
    from mechanics.narrative.quests.blueprints import has_quest_note_flag
    from mechanics.narrative.quests.prologue_compiler import is_prologue_quest
    from mechanics.phone.branding import get_phone_branding, scenario_has_smartphone

    empty = {"memories": 0, "chronicles": 0, "gossip": 0}
    if not session_id or not isinstance(quest, Mapping):
        return empty
    qid = str(quest.get("quest_id") or "").strip()
    if not qid:
        return empty

    q_fresh = db.get_quest_by_id(session_id, qid) or dict(quest)
    if has_quest_note_flag(str(q_fresh.get("quest_notes") or ""), "debrief_ripple_recorded") or has_quest_note_flag(
        str(quest.get("quest_notes") or ""), "debrief_ripple_recorded"
    ):
        return empty

    dos = db.get_quest_dossier(session_id, qid)
    dos_climax = dos.get("climax_spec") if isinstance(dos, Mapping) and isinstance(dos.get("climax_spec"), Mapping) else {}
    dos_twist = dos.get("twist_spec") if isinstance(dos, Mapping) and isinstance(dos.get("twist_spec"), Mapping) else {}

    is_pro = is_prologue_quest(q_fresh) or is_prologue_quest(quest) or is_prologue_quest(dos)
    is_story = bool(q_fresh.get("is_story_quest") or quest.get("is_story_quest")) or str(
        q_fresh.get("quest_type") or quest.get("quest_type") or ""
    ) in ("Story Quest", "Main Quest")
    is_chapter = is_story and not is_pro
    is_minor_errand = qid.upper().startswith(_MINOR_ERRAND_PREFIXES)
    res_approach = str(q_fresh.get("resolution_approach") or quest.get("resolution_approach") or "").strip().lower()
    eff_secret = bool(
        is_secret_twist
        or (dos_twist.get("has_twist") and dos_twist.get("is_discovered"))
        or dos_climax.get("is_secret_twist")
        or res_approach in _COVERT_RESOLUTION_APPROACHES
    )

    safe_turn = max(0, int(turn_number or 0))
    clean_title = _scrub_ripple_text(q_fresh.get("title") or quest.get("title") or "Contract")
    raw_fallout = str(fallout_summary or "").strip() or str(dos_climax.get("climax_fallout_hook") or "").strip() or str(
        q_fresh.get("objective") or quest.get("objective") or ""
    ).strip()
    clean_fallout = _scrub_ripple_text(raw_fallout)
    memory_fact = _build_one_sentence_ripple(clean_title, clean_fallout)

    mem_count = 0
    chron_count = 0
    gossip_count = 0

    # 1. NPC memories: named client + up to 3 distinct present allies/witnesses.
    importance = 3 if is_chapter else 2
    sentiment_delta = 1 if is_chapter else 0
    client_name = _resolve_quest_client_name(q_fresh, dos) or _resolve_quest_client_name(quest, dos)
    memory_targets: list[str] = []
    seen_targets: set[str] = set()
    if client_name:
        memory_targets.append(client_name)
        seen_targets.add(client_name.lower())
    present_names = _extract_present_npc_names(present_npcs, None)
    allies_added = 0
    for npc_nm in present_names:
        low = npc_nm.lower()
        if low in seen_targets:
            continue
        memory_targets.append(npc_nm)
        seen_targets.add(low)
        allies_added += 1
        if allies_added >= 3:
            break

    for target_nm in memory_targets:
        try:
            db.add_npc_memory(
                session_id=session_id,
                npc_name=target_nm,
                turn_index=safe_turn,
                memory_fact=memory_fact,
                sentiment_delta=sentiment_delta,
                importance=importance,
                is_secret=eff_secret,
                emotional_tone="resolved",
            )
            mem_count += 1
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    sess_meta: Mapping[str, Any] = db.get_session_meta(session_id) or {}
    eff_scen = str(scenario_key or sess_meta.get("scenario") or "fantasy")

    # 2. Session chronicle on Prologue / Chapter conclusions.
    if is_pro or is_chapter:
        chap_num = int(
            dos_climax.get("chapter")
            or q_fresh.get("chapter")
            or sess_meta.get("current_chapter")
            or 1
        )
        act_title = f"Prologue: {clean_title}" if is_pro else f"Chapter {chap_num}: {clean_title}"
        try:
            db.add_session_chronicle(
                session_id=session_id,
                chapter_number=chap_num,
                act_title=act_title,
                summary_narrative=memory_fact,
                consequences=[clean_fallout] if clean_fallout else [],
                turn_start=safe_turn,
                turn_end=safe_turn,
                created_turn=safe_turn,
            )
            chron_count = 1
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    # 3. Gossip / PeerPulse buzz on major chapter or high-profile completions (skip covert twists & trivial errands).
    is_high_profile = bool(
        is_chapter
        or q_fresh.get("is_high_profile")
        or str(q_fresh.get("quest_type") or "").strip().lower() in ("major bounty", "faction bounty", "boss bounty", "guild contract")
        or dos_climax.get("boss_defeated")
        or int(q_fresh.get("reward_xp") or quest.get("reward_xp") or 0) >= 200
    )
    if is_high_profile and not eff_secret and not is_minor_errand:
        if scenario_has_smartphone(eff_scen):
            branding = get_phone_branding(eff_scen, session=dict(sess_meta) if sess_meta else None)
            feed_app = str(branding.get("feed_app_name") or "PeerPulse").strip() or "PeerPulse"
            feed_handle = re.sub(r"[^a-z0-9_]+", "", feed_app.lower()) or "peerpulse"
            post = {
                "author_name": f"{feed_app} Buzz",
                "author_handle": f"@{feed_handle}",
                "content": (
                    f"Word is already trending about {clean_title}: {clean_fallout}"
                    if clean_fallout
                    else f"Word is already trending after {clean_title}."
                ),
                "tag": feed_app,
                "clue_hook": "",
                "time_ago": "Just now",
            }
        else:
            post = {
                "author_name": "Tavern Rumor",
                "author_handle": "@rumor",
                "content": (
                    f"Whispers travel fast after {clean_title} — {clean_fallout}"
                    if clean_fallout
                    else f"Whispers travel fast after {clean_title}."
                ),
                "tag": "Rumor",
                "clue_hook": "",
                "time_ago": "Just now",
            }
        try:
            inserted_ids = db.save_gossip_feed(session_id, [post]) or []
            if inserted_ids:
                gossip_count = len(inserted_ids)
                cur_extra = sess_meta.get("extra") if isinstance(sess_meta.get("extra"), Mapping) else {}
                fp_rows = [
                    dict(r)
                    for r in (cur_extra.get("_festival_phone_turn_rows") or ())
                    if isinstance(r, Mapping)
                ]
                fp_rows.append(
                    {
                        "turn": safe_turn,
                        "gossip_ids": [int(gid) for gid in inserted_ids if int(gid or 0) > 0],
                        "message_ids": [],
                    }
                )
                db.update_session(session_id, extra={"_festival_phone_turn_rows": fp_rows[-30:]})
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    db.append_quest_note_flag_in_db(session_id, qid, "debrief_ripple_recorded", "1")
    return {"memories": mem_count, "chronicles": chron_count, "gossip": gossip_count}
