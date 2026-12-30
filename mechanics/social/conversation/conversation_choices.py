from __future__ import annotations

"""Deterministic 4-Band Conversation Choice Engine & Departure Facade.

Enforces the 4-Band Conversation Choice Architecture (<= 8 options total):
  1. Band 1 — Quest / Investigation (0-2 slots): ONLY when an active quest, bounty,
     discovered world rumor ([Break the News] / clue press), or claimed minor event applies.
  2. Band 2 — Dynamic Social Suite (3-4 slots, elastic +1 on active bid or multi-partner, flexing down when utilities stack):
     7-SPECIAL, fixed DC 3-12 dynamic social topics, milestones (Ask on Date / Confess), and ambient gossip.
  3. Band 3 — Pre-Exit Structural Utilities (pinned immediately above Exit):
     Recruit to Party, Move to Quieter Spot / Walk Together, Ask for Contact Info, Convince to Stay.
  4. Band 4 — Pinned Exit (1 final slot): Standardized FREE 'Leave conversation...'.
"""

from contextlib import nullcontext
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import db
from content import namegen
from content import scenario_data
from mechanics.narrative import (
    cap_dialogue_utilities,
    should_surface_dialogue_utility,
)
from mechanics.social.conversation import deck, pacing
from mechanics.social.conversation.band_fallbacks import (
    _is_similar_to_recent,
    build_s0_s2_romantic_ladder_choices,
    is_romantic_ladder_active,
    generate_band1_quest_and_rumor_fallbacks as _gen_b1_impl,
    generate_band2_social_choices as _gen_b2_impl,
    resolve_partner_pronouns,
    sanitize_contextual_dialogue_label,
    synthesize_choice_from_seed,
)
from mechanics.social.relationships.departure import (
    _apply_stage1_hurry_gate,
    _canon_npc_key,
    _locations_match,
    get_npc_departure_states,
    is_convince_stay_action,
    relocate_departed_npcs_impl,
    run_departure_turn_evaluation,
    save_npc_departure_states,  # static-check: ignore[unused-import]
)
from mechanics.social.relationships.relationships_engine import (
    clamp_score,
    get_disclosure_check_requirement,
    get_relationship_tier,
)

log = logging.getLogger(__name__)

SPECIAL_STATS_SET = frozenset({"STR", "PER", "END", "CHA", "INT", "AGI", "LUK"})

# Extra small-talk exchanges granted (once per partner per day) when a walk-along offer succeeds.
WALK_ALONG_BONUS_TURNS = 2

_WALK_WITH_RE = re.compile(
    r"^\s*(?:walk\s+with|stroll\s+with|accompany|go\s+with|head\s+(?:out\s+|over\s+)?with|tag\s+along\s+with|escort)\s+(.+)$",
    re.IGNORECASE,
)

_ROMANTIC_ADVANCE_RE = re.compile(
    r"\b(?:flirt\s+with|wink\s+at|seductive|whisper\s+flirtatiously|"
    r"brush\s+(?:her|his|their)\s+(?:her|his|their|hand|cheek|hair|lips)|"
    r"hold\s+(?:her|his|their)\s+hand|pull\s+(?:her|him|them)\s+close)\b",
    re.IGNORECASE,
)

_OPENING_GREETING_RE = re.compile(
    r"^\s*(?:[^\w\s]\s*)*(?:speak\s+with|talk\s+to|talk\s+with|greet|approach|hail|"
    r"check\s+in\s+with|strike\s+up\s+a\s+conversation\s+with|wave\s+(?:over\s+)?to)\s+[^,.;!?]+[.!]?\s*$",
    re.IGNORECASE,
)

_BOLD_SOCIAL_CHECK_RE = re.compile(
    r"\b(?:phone\s+number|contact\s+info|line\s+id|confess\s+(?:your\s+)?feelings|"
    r"pursue\s+a\s+romantic|ask\s+(?:her|him|them|[A-Z][a-z]+)\s+out\s+on\s+a\s+date|"
    r"pry\s+into|press\s+(?:her|him|them)\s+(?:for|about)\s+(?:her|his|their)\s+secret|"
    r"deepest\s+secret|intimate\s+preference|turn-on|fetish|sensitive\s+spot|"
    r"flirt\s+with|kiss\s+|arm-wrestle|friendly\s+wager|challenge\s+)\b",
    re.IGNORECASE,
)


def get_npc_conversation_ledgers(session: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Returns per-day, per-NPC conversation ledger map from session."""
    if not isinstance(session, dict):
        return {}
    raw = session.get("npc_conversation_ledgers")
    if not isinstance(raw, dict):
        extra = session.get("extra")
        if isinstance(extra, dict) and isinstance(extra.get("npc_conversation_ledgers"), dict):
            raw = extra["npc_conversation_ledgers"]
    if not isinstance(raw, dict):
        return {}
    return {str(k): dict(v) for k, v in raw.items() if k and isinstance(v, dict)}


def save_npc_conversation_ledgers(
    session: Optional[Dict[str, Any]],
    ledgers: Dict[str, Dict[str, Any]],
    persist_db: bool = True,
) -> None:
    """Synchronizes npc_conversation_ledgers onto session and persists to SQLite extra_json."""
    clean = {str(k): dict(v) for k, v in (ledgers or {}).items() if k and isinstance(v, dict)}
    if isinstance(session, dict):
        session["npc_conversation_ledgers"] = clean
        if not isinstance(session.get("extra"), dict):
            session["extra"] = {}
        session["extra"]["npc_conversation_ledgers"] = clean
        sess_id = session.get("id")
        if persist_db and sess_id:
            try:
                db.update_session(int(sess_id), extra={"npc_conversation_ledgers": clean})
            except Exception as e:
                log.warning("Failed persisting npc_conversation_ledgers: %s", e)


def compute_base_conversation_budget(profile: Dict[str, Any]) -> int:
    """Deprecated compatibility shim — daily small-talk turn cap is retired in favor of Social Energy."""
    del profile
    return 99


def _extract_topic_signature(label: str, choice: Optional[Dict[str, Any]] = None) -> str:
    if isinstance(choice, dict) and choice.get("topic_id"):
        return str(choice["topic_id"]).strip()
    lbl_low = str(label or "").strip().lower()
    if not lbl_low:
        return ""
    if any(k in lbl_low for k in ("phone number", "contact info", "line id")):
        return "contact_exchange"
    if any(k in lbl_low for k in ("work as ", "role in ", "role as ", "duty as ", "current assignment", "career path")):
        return "work_role"
    if any(k in lbl_low for k in ("off duty", "off-duty", "free time", "outside of work", "hobby", "hobbies", "enjoy doing")):
        return "hobbies_offduty"
    if any(k in lbl_low for k in ("favorite spot", "favourite spot", "grab a bite", "unwind around", "favorite food")):
        return "favorite_spot_food"
    if any(k in lbl_low for k in ("proudest", "personal story", "what inspired", "what got", "hometown", "childhood")):
        return "personal_story"
    if any(k in lbl_low for k in ("holding up", "day is going", "on their mind")):
        return "day_checkin"
    if any(k in lbl_low for k in ("walk with ", "stroll with ", "accompany ")):
        return "walk_together"
    if "clear the air" in lbl_low:
        return "clear_air"
    return ""


def get_partner_conversation_budget_state(
    session: Optional[Dict[str, Any]],
    profile: Dict[str, Any],
) -> Dict[str, Any]:
    """Deprecated non-blocking compatibility shim; Social Energy & composure govern gating."""
    sess = session if isinstance(session, dict) else {}
    curr_day = int(sess.get("current_day") or 1)
    curr_min = int(sess.get("current_minute") if sess.get("current_minute") is not None else 480)
    from mechanics.world.presence.schedules import get_time_block_key

    curr_blk = get_time_block_key(curr_min)
    partner_name = str(profile.get("name") or "").strip()
    l_key = f"{curr_day}:{_canon_npc_key(partner_name)}"
    ledgers = get_npc_conversation_ledgers(sess)
    entry = dict(ledgers.get(l_key) or {})
    is_meetup = bool(profile.get("is_private_meetup"))
    meetup_loc = str(profile.get("meetup_location") or sess.get("current_location") or "meetup").strip().lower()
    meetup_key = f"{curr_day}:meetup:{meetup_loc}"

    return {
        "ledger_key": l_key,
        "base_budget": 99,
        "bonus_turns": int(entry.get("bonus_turns") or 0),
        "turns_used": int(entry.get("turns_used") or 0),
        "remaining_budget": 99,
        "is_exhausted": False,
        "asked_labels": [str(x).strip().lower() for x in (entry.get("asked_labels") or []) if str(x).strip()],
        "asked_topic_signatures": [str(x).strip() for x in (entry.get("asked_topic_signatures") or []) if str(x).strip()],
        "walk_along_bonus_granted": bool(entry.get("walk_along_bonus_granted")),
        "current_block": curr_blk,
        "meetup_key": meetup_key if is_meetup else "",
    }


def is_non_quest_social_turn_action(
    action_dict: Dict[str, Any],
    was_already_partner: bool = True,
) -> bool:
    if not isinstance(action_dict, dict):
        return False
    lbl = str(action_dict.get("label") or action_dict.get("text") or action_dict.get("action") or "").strip()
    if not lbl:
        return False
    lbl_low = lbl.lower()
    intent = str(action_dict.get("intent") or "").lower()
    if (
        action_dict.get("_pinned_dialogue_exit")
        or action_dict.get("is_anomaly_inquiry")
        or str(action_dict.get("approach") or "").startswith("anomaly_inquiry")
        or intent in ("dialogue_exit", "movement", "rest_sleep", "gift_offer", "anomalous_incursion_action")
        or action_dict.get("ends_dialogue")
        or action_dict.get("dismisses_npc")
        or action_dict.get("_convince_stay")
        or action_dict.get("item_name")
    ):
        return False
    # Band 3 structural utilities (contact exchange, recruit, join activity, epistemic
    # containment, walk-along, privacy nudges) are not small talk and never spend budget.
    if _is_pre_exit_utility_choice(action_dict):
        return False
    from mechanics.narrative.scene.intent import is_contact_exchange_action, is_conversational_exit

    if is_conversational_exit(lbl) or is_contact_exchange_action(lbl):
        return False
    if (
        action_dict.get("is_quest_action")
        or action_dict.get("quest_id")
        or action_dict.get("clue_pair_ids")
        or action_dict.get("is_climax_action")
        or action_dict.get("is_story_quest")
        or action_dict.get("_active_quest_inquiry")
        or action_dict.get("_is_world_rumor_inquiry")
        or action_dict.get("_is_break_the_news")
        or str(action_dict.get("linked_quest_id") or "").upper().startswith("MNR-")
        or str(action_dict.get("quest_id") or "").upper().startswith("MNR-")
    ):
        return False
    if not was_already_partner and _OPENING_GREETING_RE.match(lbl) and " about " not in lbl_low:
        return False
    return True


def _action_check_succeeded(action_dict: Dict[str, Any]) -> bool:
    """True when a resolved action's skill check passed (CheckResult, dict check, or bare success flag)."""
    chk = action_dict.get("check")
    tier = getattr(chk, "tier", None) or (chk.get("tier") if isinstance(chk, dict) else None)
    if tier:
        return str(tier) not in ("fail", "crit_fail")
    return bool(action_dict.get("success", False))


def _is_successful_walk_along_action(action_dict: Any) -> bool:
    """Detects a passed 'Walk with <partner>' accompany offer (server-stamped or typed)."""
    if not isinstance(action_dict, dict):
        return False
    if str(action_dict.get("intent") or "").lower() == "party_recruit":
        return False
    lbl = str(action_dict.get("label") or action_dict.get("text") or action_dict.get("action") or "").strip()
    if not (action_dict.get("_walk_along_offer") or _WALK_WITH_RE.match(lbl)):
        return False
    return _action_check_succeeded(action_dict)


def build_walk_along_offer_choice(profile: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Builds the once-per-day CHA 'Walk with <partner> for a bit' offer shown when small talk runs dry."""
    name = str(profile.get("name") or "").strip()
    if not name or profile.get("is_companion"):
        return None
    dc = max(4, min(12, int(profile.get("convince_stay_dc") or 12) - 3))
    return {
        "label": f"Walk with {name} for a bit",
        "stat": "CHA",
        "requirement": dc,
        "mp_cost": 0,
        "intent": "social_invite",
        "sub_intent": "accompany",
        "target_npc": name,
        "action_category": "social",
        "_walk_along_offer": True,
        "_priority_slot": True,
        "_server_stamped": True,
    }


def record_partner_conversation_turn(
    session: Optional[Dict[str, Any]],
    partner_name: str,
    actions: Optional[List[Any]],
    party: Optional[List[Any]] = None,
    current_npcs: Optional[List[Any]] = None,
    was_already_partner: bool = True,
    persist_db: bool = True,
) -> Dict[str, Any]:
    if not isinstance(session, dict) or not partner_name:
        return {}
    try:
        from mechanics.world.events.anomalous import is_anomalous_scene_entity
        if is_anomalous_scene_entity(partner_name, session=session, current_npcs=current_npcs):
            return {}
    except Exception:
        pass
    with (db.ReadUnitOfWork() if session.get("id") else nullcontext()):
        profile = resolve_partner_conversation_profile(session, partner_name, party=party, current_npcs=current_npcs)
    curr_day = int(session.get("current_day") or 1)
    curr_min = int(session.get("current_minute") if session.get("current_minute") is not None else 480)
    from mechanics.world.presence.schedules import get_time_block_key

    curr_blk = get_time_block_key(curr_min)
    l_key = f"{curr_day}:{_canon_npc_key(partner_name)}"
    ledgers = get_npc_conversation_ledgers(session)
    entry = dict(ledgers.get(l_key) or {
        "turns_used": 0,
        "bonus_turns": 0,
        "last_time_block": "",
        "rechecked_blocks": [],
        "active_meetup_key": "",
        "asked_labels": [],
        "asked_topic_signatures": [],
    })

    is_meetup = bool(profile.get("is_private_meetup"))
    meetup_loc = str(profile.get("meetup_location") or session.get("current_location") or "meetup").strip().lower()
    meetup_key = f"{curr_day}:meetup:{meetup_loc}"
    if is_meetup and entry.get("active_meetup_key") != meetup_key:
        entry["turns_used"] = 0
        entry["bonus_turns"] = 0
        entry["active_meetup_key"] = meetup_key
    else:
        last_blk = str(entry.get("last_time_block") or "")
        rechecked = list(entry.get("rechecked_blocks") or [])
        if last_blk and last_blk != curr_blk and curr_blk not in rechecked:
            entry["bonus_turns"] = int(entry.get("bonus_turns") or 0) + 2
            rechecked.append(curr_blk)
            entry["rechecked_blocks"] = rechecked

    asked_labels = [str(x).strip().lower() for x in (entry.get("asked_labels") or []) if str(x).strip()]
    asked_sigs = [str(x).strip() for x in (entry.get("asked_topic_signatures") or []) if str(x).strip()]
    pre_base = compute_base_conversation_budget(profile)
    pre_rem = pre_base + int(entry.get("bonus_turns") or 0) - int(entry.get("turns_used") or 0)

    consumed_budget = False
    for a in (actions or []):
        if not isinstance(a, dict):
            continue
        lbl = str(a.get("label") or a.get("text") or a.get("action") or "").strip()
        lbl_low = lbl.lower()
        if not lbl_low:
            continue
        if not _OPENING_GREETING_RE.match(lbl) or " about " in lbl_low:
            if lbl_low not in asked_labels:
                asked_labels.append(lbl_low)
            sig = str(a.get("_topic_sig") or _extract_topic_signature(lbl, a) or "").strip()
            if sig and sig != "contact_exchange" and sig not in asked_sigs:
                asked_sigs.append(sig)
        if is_non_quest_social_turn_action(a, was_already_partner=was_already_partner):
            if pre_rem <= 0:
                a["_post_budget_zero_affinity"] = True
            else:
                a["_within_social_budget"] = True
            if not consumed_budget:
                entry["turns_used"] = int(entry.get("turns_used") or 0) + 1
                consumed_budget = True
        if not entry.get("walk_along_bonus_granted") and _is_successful_walk_along_action(a):
            entry["bonus_turns"] = int(entry.get("bonus_turns") or 0) + WALK_ALONG_BONUS_TURNS
            entry["walk_along_bonus_granted"] = True

    entry["last_time_block"] = curr_blk
    entry["asked_labels"] = asked_labels[-40:]
    entry["asked_topic_signatures"] = asked_sigs[-30:]
    ledgers[l_key] = entry
    save_npc_conversation_ledgers(session, ledgers, persist_db=persist_db)
    return get_partner_conversation_budget_state(session, profile)


def _find_contact_and_lore(
    session_id: Optional[int],
    partner_name: str,
    char_id: int = 0,
) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    contact: Optional[Dict[str, Any]] = None
    lore_ent: Dict[str, Any] = {}
    if not session_id or not partner_name:
        return None, {}
    p_clean = str(partner_name).strip()
    p_low = p_clean.lower()
    p_slug = p_low.replace(" ", "_")
    try:
        contact = db.get_contact(session_id, p_clean, char_id, resolve_relations=False) or db.get_contact(session_id, p_slug, char_id, resolve_relations=False)
        if not contact:
            for c_row in (db.get_contacts(session_id, char_id, resolve_relations=False, ensure_scene=False) or db.get_contacts(session_id, resolve_relations=False, ensure_scene=False) or []):
                if str(c_row.get("name") or "").strip().lower() == p_low or str(c_row.get("npc_id") or "").strip().lower() in (p_low, p_slug):
                    contact = c_row
                    break
    except Exception:
        contact = None

    try:
        l_row = db.get_lorebook_entity(session_id, p_clean)
        if isinstance(l_row, dict):
            lore_ent = l_row
        else:
            lb = db.get_lorebook(session_id) or {}
            for p_ent in (lb.get("person") or []):
                if isinstance(p_ent, dict) and str(p_ent.get("name") or "").strip().lower() == p_low:
                    lore_ent = p_ent
                    break
    except Exception:
        lore_ent = {}
    return contact, lore_ent


def resolve_partner_conversation_profile(
    session: Optional[Dict[str, Any]],
    partner_name: str,
    party: Optional[List[Any]] = None,
    current_npcs: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """Computes relationship tier, scene meetup/companion flags, home/office check, and quest hooks."""
    sess = session if isinstance(session, dict) else {}
    session_id = sess.get("id")
    scen_key = str(sess.get("scenario") or "fantasy")
    curr_loc = str(sess.get("current_location") or "")
    curr_nid = str(sess.get("current_node_id") or "")
    curr_day = int(sess.get("current_day") or 1)
    curr_min = int(sess.get("current_minute") if sess.get("current_minute") is not None else 480)

    char_id = 0
    if party and isinstance(party, list) and party[0]:
        lead = party[0][0] if isinstance(party[0], (tuple, list)) else party[0]
        if isinstance(lead, dict):
            char_id = int(lead.get("id") or 0)

    contact, lore_ent = _find_contact_and_lore(session_id, partner_name, char_id=char_id)
    npc_scene_obj: Dict[str, Any] = {}
    for n in (current_npcs or sess.get("current_npcs") or []):
        if isinstance(n, dict) and str(n.get("name") or "").strip().lower() == str(partner_name or "").strip().lower():
            npc_scene_obj = n
            break

    score = clamp_score(int((contact or {}).get("relationship_score") or 0))
    track = str((contact or {}).get("track") or "platonic").strip().lower()
    tier_obj = get_relationship_tier(score, track=track, scenario=scen_key)
    tier_level = int(tier_obj.get("tier_level", 0))
    tier_name = str(tier_obj.get("name") or "Stranger")

    b_info = ((contact or {}).get("basic_info") or {}) if isinstance((contact or {}).get("basic_info"), dict) else {}
    role = str(
        npc_scene_obj.get("role")
        or b_info.get("role")
        or b_info.get("occupation")
        or (contact or {}).get("role")
        or lore_ent.get("role")
        or lore_ent.get("occupation")
        or ""
    ).strip()
    faction = str(
        npc_scene_obj.get("faction")
        or b_info.get("faction")
        or b_info.get("club")
        or lore_ent.get("faction")
        or ""
    ).strip()

    p_low = str(partner_name or "").strip().lower()
    p_first = namegen.extract_first_and_last_name(partner_name)[0].strip().lower() if partner_name else ""
    p_last = namegen.extract_first_and_last_name(partner_name)[1].strip().lower() if partner_name else ""

    is_party_member = False
    is_temp_companion = False
    for pm in (sess.get("party_npcs") or []):
        if isinstance(pm, dict) and str(pm.get("name") or "").strip().lower() == p_low:
            is_party_member = True
            break
    if not is_party_member and session_id:
        try:
            for pm in (db.get_session_party_npcs(session_id) or []):
                if isinstance(pm, dict) and str(pm.get("name") or "").strip().lower() == p_low:
                    is_party_member = True
                    break
        except Exception:
            pass

    for tc in (sess.get("temporary_companions") or []):
        if isinstance(tc, dict) and str(tc.get("name") or "").strip().lower() == p_low:
            is_temp_companion = True
            break
    if not is_temp_companion and session_id:
        try:
            for tc in (db.get_temporary_companions(session_id) or []):
                if isinstance(tc, dict) and str(tc.get("name") or "").strip().lower() == p_low:
                    is_temp_companion = True
                    break
        except Exception:
            pass
    is_companion = bool(is_party_member or is_temp_companion)

    is_private_meetup = False
    meetup_location = ""
    has_other_commitment_loc = ""
    if session_id:
        try:
            for st_k in ("pending", "arrived", "in_progress"):
                for appt in (db.get_phone_appointments(session_id, status=st_k) or []):
                    an = str(appt.get("npc_name") or appt.get("npc_id") or "").strip().lower()
                    if an and (an == p_low or an == p_low.replace(" ", "_")):
                        r_loc = str(appt.get("rendezvous_location") or appt.get("location") or "").strip()
                        if not r_loc or _locations_match(curr_loc, r_loc, session_id=session_id):
                            is_private_meetup = True
                            meetup_location = r_loc or curr_loc
                        elif r_loc:
                            has_other_commitment_loc = r_loc
        except Exception:
            pass

        try:
            from mechanics.system.commitments_engine import get_active_commitments
            for cm in (get_active_commitments(session_id, entity_name=partner_name) or []):
                if str(cm.get("commitment_type") or "") == "rendezvous":
                    cm_loc = str(cm.get("location") or cm.get("target_location") or "").strip()
                    cm_nid = str(cm.get("node_id") or cm.get("target_node_id") or "").strip()
                    participants = [str(x).lower() for x in (cm.get("participants") or [])]
                    involves_player = "player" in participants or not participants
                    if involves_player and (
                        (cm_nid and curr_nid and _locations_match("", "", session_id=session_id, node_a=curr_nid, node_b=cm_nid))
                        or (cm_loc and _locations_match(curr_loc, cm_loc, session_id=session_id))
                    ):
                        is_private_meetup = True
                        meetup_location = cm_loc or curr_loc
                    elif not involves_player and cm_loc and not _locations_match(curr_loc, cm_loc, session_id=session_id):
                        has_other_commitment_loc = cm_loc
        except Exception:
            pass

    is_npc_home_or_office = False
    loc_low = curr_loc.lower()
    home_loc = str(b_info.get("residence") or b_info.get("home_location") or b_info.get("residence_location") or "").strip()
    if home_loc and _locations_match(curr_loc, home_loc, session_id=session_id):
        is_npc_home_or_office = True
    if not is_npc_home_or_office:
        for tok in (p_low, p_first, p_last):
            if tok and len(tok) >= 3 and re.search(
                rf"\b{re.escape(tok)}(?:'s|s')\s+(?:room|bedroom|apartment|home|house|dorm|suite|quarters|office|study|residence)\b",
                loc_low,
            ):
                is_npc_home_or_office = True
                break
    if not is_npc_home_or_office and session_id:
        try:
            from mechanics.world.presence.npc_schedule import get_npc_schedule
            npc_ref = contact or npc_scene_obj or {"name": partner_name, "role": role}
            sched_map = get_npc_schedule(npc_ref, scen_key=scen_key, session_id=session_id, current_day=curr_day, current_minute=curr_min)
            night_home = str((sched_map or {}).get("night") or "").strip()
            if night_home and any(
                w in loc_low for w in ("bedroom", "apartment", "residence", "dorm", "house", "quarters", "suite")
            ) and _locations_match(curr_loc, night_home, session_id=session_id):
                is_npc_home_or_office = True
        except Exception:
            pass

    is_quest_stationed_here = False
    relevant_quests: List[Dict[str, Any]] = []
    if session_id:
        try:
            for wp in (db.get_all_session_active_waypoints(session_id) or []):
                wp_npc = str(wp.get("target_npc") or "").strip().lower()
                wp_loc = str(wp.get("target_location") or wp.get("location") or "").strip()
                if wp_npc and (wp_npc == p_low or (p_first and len(p_first) >= 3 and p_first in wp_npc)):
                    relevant_quests.append(wp)
                    if not wp_loc or _locations_match(curr_loc, wp_loc, session_id=session_id):
                        is_quest_stationed_here = True
                elif wp_loc and _locations_match(curr_loc, wp_loc, session_id=session_id):
                    relevant_quests.append(wp)
        except Exception:
            pass

    can_walk_together = bool(is_private_meetup or is_companion or score >= 100 or track == "romantic")
    convince_stay_dc = 6 if (score >= 100 or track == "romantic") else (9 if score >= 50 else 12)
    c_app_cc = (contact or {}).get("appearance") if isinstance((contact or {}).get("appearance"), dict) else {}
    raw_op_cc = c_app_cc.get("erotic_openness") or c_app_cc.get("openness")
    if raw_op_cc not in (None, ""):
        from mechanics.intimacy import compute_with_you_comfort, normalize_openness_tier

        op_t_cc = normalize_openness_tier(raw_op_cc)
        sh_cc = len((contact or {}).get("gameplay_intimate_events") or [])
        host_cc = str((contact or {}).get("disposition") or "").strip().lower() == "hostile"
        comf_cc = compute_with_you_comfort(
            op_t_cc,
            relationship_score=score,
            relationship_track=track or "platonic",
            shared_intimate_count=sh_cc,
            is_hostile=host_cc,
        )
        if op_t_cc == "shameless":
            convince_stay_dc -= 2
        elif op_t_cc == "bold":
            convince_stay_dc -= 1
        elif op_t_cc == "prude":
            if comf_cc["stage"] == "guarded":
                convince_stay_dc += 2
            elif comf_cc["stage"] == "warming_up":
                convince_stay_dc += 1
        convince_stay_dc = max(4, min(14, convince_stay_dc))

    traits_list: List[str] = []
    for t_cand in ((contact or {}).get("traits") or b_info.get("traits") or lore_ent.get("traits") or []):
        t_str = str(t_cand or "").strip()
        if t_str and len(t_str) <= 36 and "???" not in t_str and t_str not in traits_list:
            traits_list.append(t_str)

    prefs_obj = ((contact or {}).get("preferences") or {}) if isinstance((contact or {}).get("preferences"), dict) else {}
    likes_list: List[str] = []
    for raw_lk in (prefs_obj.get("likes") or prefs_obj.get("hobbies") or b_info.get("hobbies") or b_info.get("likes") or []):
        lk_str = str(raw_lk or "").strip()
        if lk_str and len(lk_str) <= 44 and "???" not in lk_str and lk_str not in likes_list:
            likes_list.append(lk_str)

    pron = resolve_partner_pronouns(
        profile={
            "name": partner_name,
            "role": role,
            "contact": contact,
            "lore_entity": lore_ent,
            "scene_npc": npc_scene_obj,
            "gender": (
                (contact or {}).get("gender")
                or (contact or {}).get("sex")
                or b_info.get("gender")
                or b_info.get("sex")
                or (npc_scene_obj or {}).get("gender")
                or (npc_scene_obj or {}).get("sex")
                or ""
            ),
        },
        partner_name=partner_name,
    )
    res_gender = "female" if pron["subj"] == "she" else ("male" if pron["subj"] == "he" else "they")

    return {
        "name": partner_name,
        "score": score,
        "track": track,
        "tier_level": tier_level,
        "tier_name": tier_name,
        "role": role,
        "faction": faction,
        "gender": res_gender,
        "pronouns": pron,
        "traits": traits_list[:4],
        "likes": likes_list[:4],
        "is_party_member": is_party_member,
        "is_temp_companion": is_temp_companion,
        "is_companion": is_companion,
        "is_private_meetup": is_private_meetup,
        "meetup_location": meetup_location,
        "has_other_commitment_loc": has_other_commitment_loc,
        "is_npc_home_or_office": is_npc_home_or_office,
        "is_quest_stationed_here": is_quest_stationed_here,
        "relevant_quests": relevant_quests,
        "can_walk_together": can_walk_together,
        "convince_stay_dc": convince_stay_dc,
        "contact": contact,
        "lore_entity": lore_ent,
        "scene_npc": npc_scene_obj,
    }


def _collect_valid_walk_destinations(
    session: Optional[Dict[str, Any]],
    profile: Dict[str, Any],
) -> Set[str]:
    valid: Set[str] = set()
    if not isinstance(session, dict):
        return valid
    sess_id = session.get("id")
    curr_loc = str(session.get("current_location") or "")
    curr_zone = curr_loc.split("➔")[0].strip().lower() if curr_loc else ""

    if profile.get("meetup_location"):
        for part in str(profile["meetup_location"]).split("➔"):
            if part.strip():
                valid.add(part.strip().lower())
    for wp in (profile.get("relevant_quests") or []):
        for part in str(wp.get("target_location") or wp.get("location") or "").split("➔"):
            if part.strip():
                valid.add(part.strip().lower())
    if sess_id:
        try:
            for q in (db.get_session_quests(int(sess_id), status="Active") or []):
                for part in str(q.get("location") or "").split("➔"):
                    if part.strip():
                        valid.add(part.strip().lower())
        except Exception:
            pass
        if curr_zone:
            try:
                for loc_row in (db.get_session_locations(int(sess_id)) or []):
                    if str(loc_row.get("zone_name") or "").strip().lower() == curr_zone:
                        for k in ("primary_name", "sub_name"):
                            v = str(loc_row.get(k) or "").strip().lower()
                            if v:
                                valid.add(v)
            except Exception:
                pass
            try:
                curr_nid = session.get("current_node_id")
                if curr_nid:
                    for edge in (db.get_outgoing_edges(int(sess_id), str(curr_nid)) or []):
                        to_nid = edge.get("to_node_id") or edge.get("target_node_id")
                        if to_nid:
                            wn = db.get_world_node(int(sess_id), str(to_nid))
                            if isinstance(wn, dict) and wn.get("name"):
                                valid.add(str(wn["name"]).strip().lower())
            except Exception:
                pass

    for generic_spot in (
        "quieter corner", "quiet corner", "quieter spot", "hallway", "corridor",
        "courtyard", "balcony", "terrace", "nearby bench", "lounge", "foyer",
    ):
        valid.add(generic_spot)
    return valid


def is_choice_allowed_for_partner_profile(
    choice: Dict[str, Any] | str,
    profile: Dict[str, Any],
    session: Optional[Dict[str, Any]] = None,
    allow_convince_stay: bool = False,
    *,
    player_char: Optional[Dict[str, Any]] = None,
    composure_row: Optional[Dict[str, Any]] = None,
) -> bool:
    """Validates structural gates (Convince Stay, Walk-Along destinations, Merchant/Faculty flirt block)."""
    c_dict = choice if isinstance(choice, dict) else {"label": str(choice or "")}
    lbl = str(c_dict.get("label") or c_dict.get("text") or "").strip()
    if not lbl:
        return False
    lbl_low = lbl.lower()

    if c_dict.get("_pinned_dialogue_exit") or c_dict.get("intent") == "dialogue_exit" or c_dict.get("ends_dialogue"):
        return True

    sub_l = str(c_dict.get("sub_intent") or "").strip().lower()
    if sub_l in ("ask_partner_desire", "ask_desire", "partner_desire") or (
        "what " in lbl_low and " wants next" in lbl_low
    ):
        _p_score_chk = int(profile.get("score") or 0)
        _p_track_chk = str(profile.get("track") or "").strip().lower()
        _pace_chk = deck.extract_romantic_pacing_context(session, str(profile.get("name") or ""), contact_obj=profile.get("contact"))
        _in_desire_chk = bool((session or {}).get("in_desire_room")) if isinstance(session, dict) else False
        if (
            not _in_desire_chk
            and _pace_chk["stage"] == "S0"
            and not _pace_chk["romantic_engaged"]
            and _p_track_chk != "romantic"
            and _p_score_chk < 25
        ):
            return False
        return True
    if (
        c_dict.get("_accept_active_bid")
        or c_dict.get("accept_active_bid")
        or c_dict.get("_free_bid")
        or c_dict.get("free_bid")
        or c_dict.get("_is_bid_decline")
        or sub_l
        in (
            "slow_down",
            "player_yielded",
            "let_partner_lead",
            "partner_lead",
            "yield_lead",
            "keep_friendly",
            "decline_bid",
            "decline_relocate",
        )
    ):
        return True

    if is_convince_stay_action(c_dict):
        return bool(allow_convince_stay and c_dict.get("_convince_stay"))

    if "quieter" in lbl_low and ("propose moving" in lbl_low or "suggest moving" in lbl_low or "speak in private" in lbl_low):
        if int(profile.get("score", 0)) < 50 and not profile.get("is_private_meetup") and profile.get("track") != "romantic":
            return False

    m_walk = _WALK_WITH_RE.match(lbl)
    if c_dict.get("intent") != "party_recruit" and (m_walk or any(p in lbl_low for p in ("walk with ", "stroll with ", "accompany ", "tag along with "))):
        if c_dict.get("_priority_slot"):
            return True
        if not profile.get("can_walk_together"):
            return False
        dest_match = re.search(r"\b(?:to|toward|towards|into)\s+(.+)$", lbl, re.IGNORECASE)
        if dest_match:
            dest_raw = re.sub(r"^(?:the|a|an)\s+", "", dest_match.group(1).strip(" .,!?)(").lower()).strip()
            valid_dests = _collect_valid_walk_destinations(session, profile)
            if dest_raw and valid_dests:
                if not any(vd in dest_raw or dest_raw in vd for vd in valid_dests if len(vd) >= 4):
                    return False

    # Block flirt_chemistry / romantic advances on Faculty, Merchants, Clerks, and non-contact roles.
    # Phone contact exchange is gated strictly on contact eligibility (not flirt eligibility) with session context.
    scen_key = str((session or {}).get("scenario") or "fantasy")
    c_intent = str(c_dict.get("intent") or "").lower()
    if c_intent == "party_recruit":
        scen_low = scen_key.lower()
        if int(profile.get("score", 0)) < 0 or "slice_of_life" in scen_low or ("high_school" in scen_low and "anomalous" not in scen_low):
            return False
    if c_intent == "phone_contact_exchange":
        from mechanics.social.relationships.relationships_engine import is_contact_eligible
        sess_id_chk = int((session or {}).get("id") or 0) if isinstance(session, dict) else 0
        target_ent = (
            profile.get("contact")
            or profile.get("scene_npc")
            or profile.get("lore_entity")
            or str(profile.get("name") or "")
        )
        return bool(
            is_contact_eligible(
                target_ent,
                role=str(profile.get("role") or ""),
                scenario=scen_key,
                session_id=sess_id_chk,
                preloaded_session=session if isinstance(session, dict) else None,
                skip_session_lookup=not bool(sess_id_chk),
            )
        )
    eff_player_char: Optional[Dict[str, Any]] = player_char if isinstance(player_char, dict) else None
    if eff_player_char is None and isinstance(session, dict) and session.get("character_id"):
        try:
            c_row = db.get_character_by_id(int(session["character_id"]))
            if isinstance(c_row, dict):
                eff_player_char = c_row
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            eff_player_char = None

    allows_flirt = deck._npc_allows_flirt(
        str(profile.get("name") or ""),
        profile.get("scene_npc"),
        profile.get("contact"),
        scen_key,
        session=session if isinstance(session, dict) else None,
        session_id=int((session or {}).get("id") or 0) if isinstance(session, dict) else 0,
        player_char=eff_player_char,
    )
    raw_cat_chk = str(c_dict.get("category") or "").strip().lower()
    raw_soc_cat_chk = str(c_dict.get("social_category") or "").strip().lower()
    _known_legacy_cats = (
        "get_to_know",
        "friendly_situational",
        "humor_banter",
        "flirt_chemistry",
        "lewd_explicit",
        "friction_rivalry",
        "callbacks_history",
        "clear_the_air",
    )
    _known_social_cats = (
        "friendly",
        "funny",
        "deep",
        "flirty",
        "lewd",
        "bold",
        "quest",
        "utility",
        "exit",
    )
    _is_canon_cat = raw_cat_chk in _known_legacy_cats
    _is_canon_soc = raw_soc_cat_chk in _known_social_cats
    inferred_cat_chk = (
        ""
        if (
            (_is_canon_cat and (not raw_soc_cat_chk or _is_canon_soc))
            or (not raw_cat_chk and _is_canon_soc)
        )
        else _infer_social_category_from_choice(c_dict)
    )
    if (
        raw_cat_chk == "lewd_explicit"
        or raw_soc_cat_chk == "lewd"
        or inferred_cat_chk == "lewd_explicit"
    ):
        if not deck._npc_allows_lewd(
            str(profile.get("name") or ""),
            profile.get("scene_npc"),
            profile.get("contact"),
            scen_key,
            session=session if isinstance(session, dict) else None,
            session_id=int((session or {}).get("id") or 0) if isinstance(session, dict) else 0,
            player_char=eff_player_char,
            composure_row=composure_row,
        ):
            return False
    if not allows_flirt:
        if (
            raw_cat_chk in ("flirt_chemistry", "lewd_explicit")
            or raw_soc_cat_chk in ("flirty", "lewd")
            or inferred_cat_chk in ("flirt_chemistry", "lewd_explicit")
            or c_intent == "romantic_confession"
            or _ROMANTIC_ADVANCE_RE.search(lbl)
        ):
            return False

    return True


def build_pinned_leave_choice(
    partners: List[str],
    protocol: Any = None,
    *,
    language: str = "en",
) -> Dict[str, Any]:
    """Builds the standardized, pinned Band 4 Leave Conversation choice."""
    clean_partners = [str(p).strip() for p in (partners or []) if str(p).strip()]
    if protocol is not None:
        from mechanics.social.factions.hierarchy import build_formal_exit_label
        label = build_formal_exit_label(clean_partners, protocol=protocol, language=language)
    else:
        label = f"Leave conversation with {clean_partners[0]}" if len(clean_partners) == 1 else "Leave conversation"
    return {
        "label": label,
        "stat": "NONE",
        "requirement": 0,
        "mp_cost": 0,
        "is_fallback": False,
        "intent": "dialogue_exit",
        "ends_dialogue": True,
        "_pinned_dialogue_exit": True,
        "_server_stamped": True,
    }


def generate_band1_quest_and_rumor_fallbacks(
    profile: Dict[str, Any],
    session: Optional[Dict[str, Any]],
    char: Optional[Dict[str, Any]] = None,
    actions: Optional[List[Any]] = None,
    active_quests: Optional[List[Any]] = None,
    require_partner_relevance: bool = False,
    **kwargs: Any,
) -> List[Dict[str, Any]]:
    return _gen_b1_impl(
        profile=profile,
        session=session,
        char=char,
        actions=actions,
        active_quests=active_quests,
        ledgers_getter=get_npc_conversation_ledgers,
        require_partner_relevance=require_partner_relevance,
        **kwargs,
    )


def generate_band2_social_choices(
    profile: Dict[str, Any],
    session: Optional[Dict[str, Any]],
    actions: Optional[List[Any]] = None,
    party: Optional[List[Any]] = None,
) -> List[Dict[str, Any]]:
    return _gen_b2_impl(
        profile=profile,
        session=session,
        actions=actions,
        party=party,
        ledgers_getter=get_npc_conversation_ledgers,
    )


def _is_verified_quest_choice(c: Dict[str, Any]) -> bool:
    return bool(
        c.get("is_climax_action")
        or c.get("is_story_quest")
        or c.get("is_quest_action")
        or c.get("quest_id")
        or c.get("clue_pair_ids")
        or c.get("_active_quest_inquiry")
        or c.get("_is_world_rumor_inquiry")
        or c.get("_is_break_the_news")
    )


def _is_pre_exit_utility_choice(c: Dict[str, Any]) -> bool:
    if c.get("_convince_stay") or c.get("departure_action") == "convince_stay":
        return True
    intent = str(c.get("intent") or "").strip().lower()
    sub_intent = str(c.get("sub_intent") or "").strip().lower()
    _util_intents = ("phone_contact_exchange", "party_recruit", "join_activity", "epistemic_containment")
    if intent in _util_intents or sub_intent in _util_intents:
        return True
    lbl_low = str(c.get("label") or "").lower()
    if not c.get("_accept_active_bid") and (
        c.get("_privacy_nudge")
        or sub_intent in ("privacy_nudge", "relocate_discreet", "relocate_private")
        or "for privacy" in lbl_low
    ):
        return True
    if _WALK_WITH_RE.match(str(c.get("label") or "")) or "walk with " in lbl_low:
        return True
    if intent == "movement" and "quieter" in lbl_low:
        return True
    return False


def _utility_sort_rank(c: Dict[str, Any]) -> int:
    """Orders Band 3 Pre-Exit Utilities: Recruit (0) -> Quiet Spot/Walk (1) -> Contact Info (2) -> Convince Stay (3)."""
    intent = str(c.get("intent") or "").strip().lower()
    sub_intent = str(c.get("sub_intent") or "").strip().lower()
    dep_action = str(c.get("departure_action") or "").strip().lower()
    if intent == "party_recruit" or sub_intent == "party_recruit":
        return 0
    if c.get("_convince_stay") or dep_action == "convince_stay":
        return 3
    if intent == "phone_contact_exchange" or sub_intent == "phone_contact_exchange":
        return 2
    return 1


def _is_urgent_dialogue_utility(c: Dict[str, Any]) -> bool:
    intent = str(c.get("intent") or "").strip().lower()
    sub_intent = str(c.get("sub_intent") or "").strip().lower()
    dep_action = str(c.get("departure_action") or "").strip().lower()
    return bool(
        c.get("_convince_stay")
        or dep_action == "convince_stay"
        or intent == "epistemic_containment"
        or sub_intent == "epistemic_containment"
    )


def _utility_drop_order(c: Dict[str, Any]) -> int:
    """Lower rank is dropped first when protected body + utilities exceed max_total."""
    intent = str(c.get("intent") or "").strip().lower()
    sub_intent = str(c.get("sub_intent") or "").strip().lower()
    if intent == "phone_contact_exchange" or sub_intent == "phone_contact_exchange":
        return 0
    if c.get("_walk_along_offer") or intent in ("walk_along", "party_recruit") or sub_intent in ("walk_along", "party_recruit"):
        return 2
    return 1


def _classify_choice_band(c: Dict[str, Any]) -> int:
    """Classifies a dialogue choice into Band 1 (Quest/Rumor), Band 2 (Social), Band 3 (Utility), or Band 4 (Exit)."""
    if c.get("_quest_dialogue_handoff") and _is_verified_quest_choice(c):
        return 1
    if c.get("_pinned_dialogue_exit") or c.get("intent") == "dialogue_exit" or c.get("ends_dialogue"):
        return 4
    sub_l = str(c.get("sub_intent") or "").strip().lower()
    if (
        c.get("_accept_active_bid")
        or c.get("accept_active_bid")
        or c.get("_free_bid")
        or c.get("free_bid")
        or c.get("_is_bid_decline")
        or sub_l
        in (
            "ask_partner_desire",
            "ask_desire",
            "partner_desire",
            "slow_down",
            "player_yielded",
            "keep_friendly",
            "decline_bid",
            "decline_relocate",
        )
    ):
        return 2
    if _is_pre_exit_utility_choice(c):
        return 3
    if _is_verified_quest_choice(c):
        return 1
    if c.get("topic_id") or c.get("category") or c.get("_band") == 2:
        return 2
    if c.get("_band") == 1:
        return 1
    return 2


def _normalize_band2_stat_and_dc(
    c: Dict[str, Any],
    profile: Dict[str, Any],
    char: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Ensures every Band 2 / Band 3 social or utility button has a valid 7-SPECIAL stat and fixed DC 3-12."""
    out = dict(c)
    out.pop("_free_social", None)
    lbl = str(out.get("label") or "")
    st_u = str(out.get("stat") or "NONE").upper()
    req_u = int(out.get("requirement") or 0)
    sub_l = str(out.get("sub_intent") or "").strip().lower()

    is_social_s0_bid = str(out.get("bid_type") or "").strip().lower() == "social_s0"
    is_exempt_bid = (not is_social_s0_bid) and bool(
        out.get("_free_bid")
        or out.get("free_bid")
        or out.get("_is_bid_decline")
        or (
            (out.get("_accept_active_bid") or out.get("accept_active_bid"))
            and st_u in ("NONE", "FREE")
            and req_u <= 0
        )
        or sub_l
        in (
            "ask_partner_desire",
            "ask_desire",
            "partner_desire",
            "slow_down",
            "player_yielded",
            "let_partner_lead",
            "partner_lead",
            "yield_lead",
            "keep_friendly",
            "decline_bid",
            "decline_relocate",
        )
    )
    if not is_exempt_bid and not out.get("is_quest_action") and st_u in ("NONE", "FREE") and req_u <= 0:
        from mechanics.social.drives import detect_ask_partner_desire

        lbl_low = lbl.lower()
        if detect_ask_partner_desire(lbl, sub_l) or any(
            k in lbl_low
            for k in (
                "slow down",
                "keep the pace gentle",
                "ease the pace",
                "pull back the pace",
                "keep things friendly",
            )
        ):
            is_exempt_bid = True

    if is_exempt_bid:
        out["stat"] = "FREE" if st_u == "FREE" else "NONE"
        out["requirement"] = 0
        out["mp_cost"] = 0
        return out

    if out.get("_server_stamped") and str(out.get("intent") or "").lower() == "party_recruit" and st_u == "NONE":
        out["stat"] = "NONE"
        out["requirement"] = 0
        return out

    if (_WALK_WITH_RE.match(lbl) or "walk with " in lbl.lower()) and st_u == "NONE" and (profile.get("can_walk_together") or out.get("_priority_slot")):
        out["stat"] = "NONE"
        out["requirement"] = 0
        out.setdefault("intent", "movement")
        return out

    if out.get("_privacy_nudge") or str(out.get("sub_intent") or "").lower() in ("privacy_nudge", "relocate_discreet", "relocate_private") or "for privacy" in lbl.lower():
        if st_u not in SPECIAL_STATS_SET:
            out["stat"] = "CHA"
        out["requirement"] = max(3, min(16, req_u if req_u > 0 else 8))
        return out

    intent = str(out.get("intent") or "").lower()
    is_bold_stranger = (
        int(profile.get("score", 0)) < 50
        and profile.get("track") != "romantic"
        and (
            _infer_social_category_from_choice(out) == "flirt_chemistry"
            or _ROMANTIC_ADVANCE_RE.search(lbl)
        )
    )
    if st_u not in SPECIAL_STATS_SET and st_u != "ITEM":
        from game_engine.choices_cleaner import infer_choice_stat_and_dc
        new_st, new_dc = infer_choice_stat_and_dc(lbl, default_stat="CHA", default_dc=5, char=char)
        out["stat"] = new_st if new_st in SPECIAL_STATS_SET else "CHA"
        req_u = req_u if req_u > 0 else int(new_dc)

    if req_u <= 0:
        if intent in ("phone_contact_exchange", "romantic_confession") or _BOLD_SOCIAL_CHECK_RE.search(lbl):
            req_u = get_disclosure_check_requirement(7, int(profile.get("score", 0)), 2)
        else:
            req_u = 5

    if is_bold_stranger and not out.get("_seed_reconciled"):
        req_u = max(9, req_u)

    if out.get("stat") != "ITEM":
        is_lewd_dc = (
            str(out.get("category") or "").strip().lower() == "lewd_explicit"
            or str(out.get("social_category") or "").strip().lower() == "lewd"
        )
        out["requirement"] = max(3, min(14 if is_lewd_dc else 12, req_u))
    return out


def _infer_social_category_from_choice(c: Dict[str, Any]) -> str:
    raw_cat = str(c.get("category") or "").strip().lower()
    if raw_cat in (
        "get_to_know", "friendly_situational", "humor_banter",
        "flirt_chemistry", "lewd_explicit", "friction_rivalry", "callbacks_history", "clear_the_air",
    ):
        return raw_cat
    raw_soc = str(c.get("social_category") or "").strip().lower()
    if raw_soc == "lewd":
        return "lewd_explicit"
    if raw_soc == "flirty":
        return "flirt_chemistry"
    if raw_soc == "funny":
        return "humor_banter"
    if raw_soc == "bold":
        return "friction_rivalry"
    if raw_soc == "deep":
        return "get_to_know"
    raw_text = str(c.get("label") or c.get("text") or c.get("action") or "").strip()
    if raw_text:
        from mechanics.social.conversation.social_profile import classify_custom_social_action

        if classify_custom_social_action(raw_text, is_nsfw=True, allows_flirt=True).get("social_category") == "lewd":
            return "lewd_explicit"
    lbl = raw_text.lower()
    if any(w in lbl for w in ("apologize", "make amends", "clear the air", "own up", "explain why")):
        return "clear_the_air"
    if any(w in lbl for w in ("flirt", "tease", "wink", "compliment", "gaze", "brush", "charm", "chemistry", "blush")):
        return "flirt_chemistry"
    if any(w in lbl for w in ("challenge", "call out", "confront", "push back", "rival", "insult", "bluff", "stand firm")):
        return "friction_rivalry"
    if any(w in lbl for w in ("joke", "laugh", "banter", "quip", "wit", "crack a", "dry humor")):
        return "humor_banter"
    if any(w in lbl for w in ("remember", "promise", "last time", "shared", "earlier", "mutual")):
        return "callbacks_history"
    if any(w in lbl for w in ("rumor", "heard", "lately", "weather", "atmosphere", "drink", "snack", "lend a hand")):
        return "friendly_situational"
    return "get_to_know"


def _stamp_choice_from_seed(
    choice: Dict[str, Any],
    seed: Dict[str, Any],
    default_partner: str,
) -> Dict[str, Any]:
    out = dict(choice)
    out["topic_id"] = str(seed.get("topic_id") or out.get("topic_id") or "")
    out["category"] = str(seed.get("category") or out.get("category") or "")
    if seed.get("social_category"):
        out["social_category"] = str(seed["social_category"])
    if seed.get("social_topic_id"):
        out["social_topic_id"] = str(seed["social_topic_id"])
    if "discovered_resonance" in seed:
        out["discovered_resonance"] = seed.get("discovered_resonance")
    if seed.get("_steered_reply"):
        out["_steered_reply"] = True
    for extra_k in ("_hobby_id", "_stance_id", "_turn_on_id", "steered_hook_type", "steered_hook_key"):
        if seed.get(extra_k):
            out[extra_k] = seed[extra_k]
    st = str(seed.get("stat") or out.get("stat") or "CHA").upper()
    out["stat"] = st if st in SPECIAL_STATS_SET else "CHA"
    max_dc = 14 if out["category"] == "lewd_explicit" else 12
    out["requirement"] = max(3, min(max_dc, int(seed.get("dc") or out.get("requirement") or 6)))
    out["mp_cost"] = max(0, int(seed.get("mp_cost") or 0))
    out["target_npc"] = str(seed.get("target_npc") or out.get("target_npc") or default_partner)
    out["is_covert_ability"] = bool(seed.get("is_covert_ability"))
    out["is_direct_reply"] = bool(seed.get("is_direct_reply"))
    if seed.get("is_cruel"):
        out["is_cruel"] = True
    if seed.get("event_key"):
        out["event_key"] = str(seed["event_key"])
    out["_seed_reconciled"] = True
    out["_band"] = 2
    return out


def _stamp_choice_social_metadata(
    choices: List[Dict[str, Any]],
    *,
    npc_profile: Any = None,
) -> List[Dict[str, Any]]:
    """Stamp canonical `social_category`, `social_topic_id`, Fog-of-War `discovered_resonance`, and `_steered_reply` on every choice."""
    from mechanics.social.conversation.social_profile import canonicalize_social_category

    stamped: List[Dict[str, Any]] = []
    for raw in choices:
        if not isinstance(raw, dict):
            continue
        out = dict(raw)
        if out.get("_pinned_dialogue_exit") or out.get("intent") == "dialogue_exit" or out.get("ends_dialogue"):
            soc_cat = "exit"
        elif _is_verified_quest_choice(out) or out.get("_band") == 1:
            soc_cat = "quest"
        elif (
            _is_pre_exit_utility_choice(out)
            or out.get("_convince_stay")
            or str(out.get("category") or "").strip().lower() == "clear_the_air"
            or str(out.get("topic_id") or "").strip().lower().startswith("clear_the_air:")
        ):
            soc_cat = "utility"
        else:
            raw_cat = str(out.get("social_category") or out.get("category") or _infer_social_category_from_choice(out))
            soc_cat = canonicalize_social_category(raw_cat)
        out["social_category"] = soc_cat

        s_tid = str(out.get("social_topic_id") or "").strip()
        if not s_tid and soc_cat not in ("quest", "utility", "exit"):
            full_tid = str(out.get("topic_id") or "").strip()
            if ":" in full_tid:
                suffix = full_tid.split(":", 1)[1].strip()
                if suffix.startswith("topic_"):
                    s_tid = suffix[6:]
                elif suffix.startswith("hobby_"):
                    s_tid = suffix[6:]
                elif suffix.startswith("calendar_"):
                    s_tid = suffix
        out["social_topic_id"] = s_tid

        if soc_cat in ("quest", "utility", "exit") or npc_profile is None:
            out["discovered_resonance"] = None
        else:
            out["discovered_resonance"] = deck.compute_discovered_resonance(out, npc_profile)
        out["_steered_reply"] = bool(out.get("_steered_reply"))
        stamped.append(out)
    return stamped


def _reconcile_band2_with_dealt_seeds(
    band2_raw: List[Dict[str, Any]],
    dealt_seeds: List[Dict[str, Any]],
    lead_profile: Dict[str, Any],
    sess: Dict[str, Any],
    clean_partners: List[str],
    party: Optional[List[Any]],
    current_npcs: Optional[List[Any]],
    desired_min_b2: int,
    desired_max_b2: int,
    seen_lbls: Set[str],
    clear_the_air_required: bool = False,
    lead_char: Optional[Dict[str, Any]] = None,
    composure_row: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """3-pass seed reconciliation: Pass 1 exact topic_id -> Pass 2 category slot -> Pass 3 deterministic fallback."""
    lead_partner = clean_partners[0]
    seeds = [dict(s) for s in (dealt_seeds or []) if isinstance(s, dict) and s.get("topic_id")]
    if not seeds:
        return band2_raw

    claimed_seed_idx: Set[int] = set()
    milestones: List[Dict[str, Any]] = []
    pass1_matched: List[Dict[str, Any]] = []
    unmatched_after_p1: List[Dict[str, Any]] = []

    for c in band2_raw:
        c_int = str(c.get("intent") or "").lower()
        c_sub = str(c.get("sub_intent") or "").lower()
        if c_int == "romantic_confession" or c_sub in ("confession", "date", "relocate_discreet", "relocate_private", "privacy_nudge") or c.get("_privacy_nudge"):
            if not clear_the_air_required:
                milestones.append(_normalize_band2_stat_and_dc(c, lead_profile, char=lead_char))
            continue

        c_tid = str(c.get("topic_id") or "").strip()
        matched_i: Optional[int] = None
        if c_tid:
            for idx, s in enumerate(seeds):
                if idx not in claimed_seed_idx and str(s.get("topic_id") or "").strip() == c_tid:
                    matched_i = idx
                    break
        if matched_i is not None:
            claimed_seed_idx.add(matched_i)
            pass1_matched.append(_stamp_choice_from_seed(c, seeds[matched_i], lead_partner))
        else:
            unmatched_after_p1.append(c)

    # Pass 2: Category / Semantic Slot Match
    pass2_matched: List[Dict[str, Any]] = []
    leftover_llm: List[Dict[str, Any]] = []
    for c in unmatched_after_p1:
        inferred_cat = _infer_social_category_from_choice(c)
        matched_i = None
        for idx, s in enumerate(seeds):
            if idx not in claimed_seed_idx and str(s.get("category") or "").strip().lower() == inferred_cat:
                matched_i = idx
                break
        if matched_i is not None:
            claimed_seed_idx.add(matched_i)
            pass2_matched.append(_stamp_choice_from_seed(c, seeds[matched_i], lead_partner))
        elif not clear_the_air_required:
            leftover_llm.append(_normalize_band2_stat_and_dc(c, lead_profile, char=lead_char))

    reconciled: List[Dict[str, Any]] = list(milestones) + pass1_matched + pass2_matched

    # Pass 3: Ensure top non-CHA wildcard stat from dealt seeds is present, then fill up to desired_min_b2
    wildcard_non_cha_seeds = [
        (idx, s) for idx, s in enumerate(seeds)
        if idx not in claimed_seed_idx and str(s.get("stat") or "CHA").upper() != "CHA"
    ]
    present_stats = {str(ch.get("stat") or "").upper() for ch in reconciled}
    if wildcard_non_cha_seeds:
        w_idx, w_seed = wildcard_non_cha_seeds[0]
        w_stat = str(w_seed.get("stat") or "").upper()
        if w_stat and w_stat not in present_stats and len(reconciled) < desired_max_b2:
            prof_for_w = (
                lead_profile
                if str(w_seed.get("target_npc") or lead_partner).strip().lower() == lead_partner.lower()
                else resolve_partner_conversation_profile(sess, str(w_seed.get("target_npc")), party=party, current_npcs=current_npcs)
            )
            syn_w = synthesize_choice_from_seed(w_seed, prof_for_w, session=sess)
            wk = syn_w["label"].strip().lower()
            if wk not in seen_lbls and is_choice_allowed_for_partner_profile(
                syn_w, prof_for_w, session=sess, player_char=lead_char, composure_row=composure_row
            ):
                claimed_seed_idx.add(w_idx)
                seen_lbls.add(wk)
                reconciled.append(_normalize_band2_stat_and_dc(syn_w, prof_for_w, char=lead_char))
                present_stats.add(w_stat)

    for lf in leftover_llm:
        if len(reconciled) >= desired_max_b2:
            break
        reconciled.append(lf)

    for idx, s in enumerate(seeds):
        if len(reconciled) >= desired_min_b2:
            break
        if idx in claimed_seed_idx:
            continue
        t_p = str(s.get("target_npc") or lead_partner).strip() or lead_partner
        prof_s = (
            lead_profile
            if t_p.lower() == lead_partner.lower()
            else resolve_partner_conversation_profile(sess, t_p, party=party, current_npcs=current_npcs)
        )
        syn = synthesize_choice_from_seed(s, prof_s, session=sess)
        sk = syn["label"].strip().lower()
        if sk not in seen_lbls and is_choice_allowed_for_partner_profile(
            syn, prof_s, session=sess, player_char=lead_char, composure_row=composure_row
        ):
            claimed_seed_idx.add(idx)
            seen_lbls.add(sk)
            reconciled.append(_normalize_band2_stat_and_dc(syn, prof_s, char=lead_char))

    return reconciled[:desired_max_b2]


def enforce_conversation_choice_bands(
    cleaned_choices: List[Dict[str, Any]],
    session: Optional[Dict[str, Any]],
    partners: List[str],
    party: Optional[List[Any]] = None,
    current_npcs: Optional[List[Any]] = None,
    priority_buttons: Optional[List[Dict[str, Any]]] = None,
    actions: Optional[List[Any]] = None,
    max_total: int = 8,
) -> List[Dict[str, Any]]:
    """Enforces [Band 1: Quest (0-2)] -> [Band 2: Social (3-4, elastic +1)] -> [Band 3: Pre-Exit Utilities] -> [Band 4: Leave] (<= 8)."""
    clean_partners = [str(p).strip() for p in (partners or []) if str(p).strip()]
    if not clean_partners:
        return list(cleaned_choices or [])

    sess = session if isinstance(session, dict) else {}
    sess_id = sess.get("id")
    lead_partner = clean_partners[0]
    lead_char = None
    if party and isinstance(party, list) and party[0]:
        lead_char = party[0][0] if isinstance(party[0], (tuple, list)) else party[0]

    if scenario_data.is_anomalous_incursions_scenario(str(sess.get("scenario") or "")):
        from mechanics.world.events.anomalous import (
            build_sapient_anomaly_dialogue_choices,
            is_anomalous_scene_entity,
        )
        if is_anomalous_scene_entity(lead_partner, session=sess, current_npcs=current_npcs):
            return build_sapient_anomaly_dialogue_choices(
                lead_partner,
                session_id=int(sess_id) if sess_id else None,
                session=sess,
                char=lead_char if isinstance(lead_char, dict) else None,
            )

    dep_states = get_npc_departure_states(sess)
    urg_partner = ""
    urg_state: Dict[str, Any] = {}
    for p_nm in clean_partners:
        st_cand = dep_states.get(_canon_npc_key(p_nm))
        if st_cand and st_cand.get("stage") in ("stage_2_ultimatum", "stage_1_warning"):
            urg_partner = p_nm
            urg_state = st_cand
            if st_cand.get("stage") == "stage_2_ultimatum":
                break

    urg_profile = (
        resolve_partner_conversation_profile(sess, urg_partner, party=party, current_npcs=current_npcs)
        if urg_partner
        else None
    )
    lead_profile = resolve_partner_conversation_profile(sess, lead_partner, party=party, current_npcs=current_npcs)
    budget_state = get_partner_conversation_budget_state(sess, lead_profile)
    asked_sigs = set(budget_state.get("asked_topic_signatures") or [])

    # Build Fog-of-War-aware NpcSocialProfile once for metadata stamping
    from content.scenario_data import is_nsfw_scenario as _is_nsfw_cc
    from mechanics.social.conversation.social_profile import (
        canonicalize_social_category as _canon_soc_cat_cc,
        resolve_npc_social_profile as _resolve_soc_profile_cc,
    )

    lead_char_id = int(lead_char.get("id") or 0) if isinstance(lead_char, dict) else 0
    lead_disc_rows: List[Dict[str, Any]] = []
    if sess_id:
        try:
            lead_disc_rows = db.get_contact_dossier_discoveries(int(sess_id), lead_char_id, lead_partner) or []
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            lead_disc_rows = []
    merged_lead_ent: Dict[str, Any] = {}
    if isinstance(lead_profile.get("scene_npc"), dict):
        merged_lead_ent.update(lead_profile["scene_npc"])
    if isinstance(lead_profile.get("contact"), dict):
        m_basic = dict(merged_lead_ent.get("basic_info") or {}) if isinstance(merged_lead_ent.get("basic_info"), dict) else {}
        if isinstance(lead_profile["contact"].get("basic_info"), dict):
            m_basic.update(lead_profile["contact"]["basic_info"])
        merged_lead_ent.update(lead_profile["contact"])
        if m_basic:
            merged_lead_ent["basic_info"] = m_basic
    merged_lead_ent.setdefault("name", lead_partner)
    merged_lead_ent.setdefault("scenario", str(sess.get("scenario") or "fantasy"))
    lead_scen_key = str(sess.get("scenario") or "fantasy")
    lead_allows_flirt_pre = deck._npc_allows_flirt(
        lead_partner,
        lead_profile.get("scene_npc"),
        lead_profile.get("contact"),
        lead_scen_key,
        session=sess,
        session_id=int(sess_id or 0),
        player_char=lead_char if isinstance(lead_char, dict) else None,
    )
    lead_social_profile = _resolve_soc_profile_cc(
        merged_lead_ent,
        session=sess,
        discoveries=lead_disc_rows,
        is_nsfw=bool(_is_nsfw_cc(lead_scen_key)),
        allows_flirt=lead_allows_flirt_pre,
        is_private_meetup=bool(lead_profile.get("is_private_meetup")),
        current_minute=int(sess.get("current_minute") if sess.get("current_minute") is not None else 480),
        is_hurried=bool(urg_partner and urg_state.get("stage") in ("stage_1_warning", "stage_2_ultimatum")),
    )
    is_hostile_le_51 = int(lead_profile.get("score") or 0) <= -51
    from mechanics.social.conversation.band_fallbacks import _recent_action_labels_lower
    recent_labels = _recent_action_labels_lower(
        sess, actions=actions, partner_name=lead_partner, ledgers_getter=get_npc_conversation_ledgers
    )

    curr_day = int(sess.get("current_day") or 1)
    curr_min = int(sess.get("current_minute") if sess.get("current_minute") is not None else 480)
    from mechanics.world.presence.schedules import get_time_block_key
    curr_blk = get_time_block_key(curr_min)

    # ── STAGE 2 ULTIMATUM OVERRIDE: Strictly 2 Choices ──────────────────────
    if urg_partner and urg_state.get("stage") == "stage_2_ultimatum" and urg_profile:
        ultimatum_choices: List[Dict[str, Any]] = []
        if urg_state.get("extended_block") != curr_blk:
            ultimatum_choices.append({
                "label": f"Convince {urg_partner} to stay a little longer",
                "stat": "CHA",
                "requirement": int(urg_profile["convince_stay_dc"]),
                "mp_cost": 0,
                "intent": "social_invite",
                "target_npc": urg_partner,
                "_convince_stay": True,
                "departure_action": "convince_stay",
                "_priority_slot": True,
                "_server_stamped": True,
                "_stage_2_ultimatum_locked": True,
            })
        if len(clean_partners) >= 2:
            exit_opt = {
                "label": f"Let {urg_partner} head out",
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "is_fallback": False,
                "intent": "general_action",
                "dismisses_npc": urg_partner,
                "target_npc": urg_partner,
                "departure_action": "let_npc_depart",
                "_pinned_dialogue_exit": True,
                "_server_stamped": True,
                "_stage_2_ultimatum_locked": True,
            }
        else:
            exit_opt = build_pinned_leave_choice(clean_partners)
            exit_opt["_stage_2_ultimatum_locked"] = True
        ultimatum_choices.append(exit_opt)
        return _stamp_choice_social_metadata(ultimatum_choices, npc_profile=lead_social_profile)

    in_stage_1 = bool(urg_partner and urg_state.get("stage") == "stage_1_warning" and urg_profile)
    pinned_exit = build_pinned_leave_choice(clean_partners)

    # Check Composure Cold-Shoulder / Focus-on-Road lockouts
    comp_row = None
    if sess_id:
        try:
            comp_row = pacing.sync_and_get_composure(
                int(sess_id),
                lead_partner,
                current_day=curr_day,
                current_minute=curr_min,
                scenario=str(sess.get("scenario") or "fantasy"),
            )
        except Exception:
            comp_row = None

    comp_locked = bool(
        comp_row
        and int(comp_row.get("current_composure") if comp_row.get("current_composure") is not None else 100) <= 0
        and pacing.is_composure_locked_out(comp_row, curr_day, curr_min)
    )
    comp_state = str((comp_row or {}).get("composure_state") or "")
    pace_ctx = deck.extract_romantic_pacing_context(
        sess,
        lead_partner,
        composure_row=comp_row,
        contact_obj=lead_profile.get("contact"),
    )
    allows_flirt = deck._npc_allows_flirt(
        lead_partner,
        lead_profile.get("scene_npc"),
        lead_profile.get("contact"),
        str(sess.get("scenario") or "fantasy"),
        session=sess,
        session_id=int(sess_id or 0),
        player_char=lead_char if isinstance(lead_char, dict) else None,
    )
    cur_comp_val = int(
        comp_row.get("current_composure")
        if (isinstance(comp_row, dict) and comp_row.get("current_composure") is not None)
        else lead_social_profile.max_social_energy
    )
    max_comp_val = int((comp_row or {}).get("max_composure") or lead_social_profile.max_social_energy)
    comp_clear_req = bool(int((comp_row or {}).get("clear_the_air_required") or 0) == 1)
    vibe_info = pacing.derive_energy_band_and_vibe(
        cur_comp_val,
        max_comp_val,
        int((comp_row or {}).get("vibe_score") or 0),
        comp_state,
        clear_the_air_required=comp_clear_req,
    )
    vibe_tier = str(vibe_info["vibe_tier"])
    is_warm_wrapup = bool(
        isinstance(comp_row, dict)
        and cur_comp_val <= 0
        and not (comp_locked and comp_state in ("cold_shoulder", "focus_on_road", "walked_away"))
        and (
            comp_state == "warm_wrapup"
            or (
                comp_state not in ("cold_shoulder", "focus_on_road", "walked_away")
                and vibe_tier in ("casual", "warm", "clicking")
            )
        )
    )

    combined_raw: List[Dict[str, Any]] = []
    seen_lbls: Set[str] = set()
    from mechanics.narrative.scene.intent import is_conversational_exit
    for src in list(priority_buttons or []) + list(cleaned_choices or []):
        if not isinstance(src, dict):
            continue
        lbl = sanitize_contextual_dialogue_label(str(src.get("label") or "").strip(), lead_profile, session=sess)
        src = dict(src, label=lbl)
        lbl_k = lbl.lower()
        if not lbl_k or lbl_k in seen_lbls:
            continue
        is_q_handoff = bool(src.get("_quest_dialogue_handoff") and _is_verified_quest_choice(src))
        if not is_q_handoff:
            if src.get("_pinned_dialogue_exit") or src.get("intent") == "dialogue_exit" or src.get("ends_dialogue"):
                continue
            if is_conversational_exit(lbl):
                continue
            if not is_choice_allowed_for_partner_profile(
                src,
                lead_profile,
                session=sess,
                allow_convince_stay=in_stage_1,
                player_char=lead_char if isinstance(lead_char, dict) else None,
                composure_row=comp_row,
            ):
                continue

        is_quest_c = _is_verified_quest_choice(src)
        is_util_c = _is_pre_exit_utility_choice(src)
        is_pinned_bid_or_pacing = bool(
            src.get("_accept_active_bid")
            or src.get("accept_active_bid")
            or src.get("_free_bid")
            or src.get("free_bid")
            or src.get("_is_bid_decline")
            or str(src.get("sub_intent") or "").strip().lower()
            in (
                "ask_partner_desire",
                "ask_desire",
                "partner_desire",
                "slow_down",
                "player_yielded",
                "let_partner_lead",
                "partner_lead",
                "yield_lead",
                "keep_friendly",
                "decline_bid",
                "decline_relocate",
            )
        )
        if not is_quest_c and not is_util_c and not is_pinned_bid_or_pacing:
            if is_hostile_le_51:
                src_soc_cat = _canon_soc_cat_cc(str(src.get("social_category") or src.get("category") or _infer_social_category_from_choice(src)))
                is_cta_src = (
                    str(src.get("category") or "").strip().lower() == "clear_the_air"
                    or str(src.get("topic_id") or "").strip().lower().startswith("clear_the_air:")
                )
                if not is_cta_src and src_soc_cat in ("friendly", "funny", "deep", "flirty", "lewd"):
                    continue
            if _is_similar_to_recent(lbl, recent_labels):
                continue
            sig_c = str(src.get("_topic_sig") or _extract_topic_signature(lbl, src) or "")
            if sig_c and sig_c in asked_sigs:
                continue

        seen_lbls.add(lbl_k)
        combined_raw.append(src)

    try:
        from game_engine.choices_cleaner import deduplicate_redundant_choices
        combined_raw = deduplicate_redundant_choices(combined_raw, ignore_names=clean_partners)
    except Exception:
        pass

    band1: List[Dict[str, Any]] = []
    band2: List[Dict[str, Any]] = []
    band3_utils: List[Dict[str, Any]] = []

    for c in combined_raw:
        if c.get("_convince_stay"):
            continue
        b_idx = _classify_choice_band(c)
        if b_idx == 1:
            band1.append(c)
        elif b_idx == 3:
            band3_utils.append(_normalize_band2_stat_and_dc(c, lead_profile, char=lead_char))
        elif b_idx == 2:
            band2.append(_normalize_band2_stat_and_dc(c, lead_profile, char=lead_char))

    # Backfill verified Band 1 quest / discovered rumor / claimed MNR hooks (0-2 slots ONLY when genuinely applicable!)
    if len(band1) < 2:
        seen_b1_active_qids = {str(b.get("quest_id") or "").strip() for b in band1 if b.get("quest_id")}
        for fb1 in generate_band1_quest_and_rumor_fallbacks(
            lead_profile,
            sess,
            char=lead_char,
            actions=actions,
            require_partner_relevance=True,
        ):
            if not _is_verified_quest_choice(fb1):
                continue
            fb_qid = str(fb1.get("quest_id") or "").strip()
            if fb1.get("_active_quest_inquiry") and fb_qid:
                if fb_qid in seen_b1_active_qids:
                    continue
                seen_b1_active_qids.add(fb_qid)
            fb_k = fb1["label"].strip().lower()
            if fb_k not in seen_lbls:
                seen_lbls.add(fb_k)
                band1.append(fb1)
            if len(band1) >= 2:
                break

    def _band1_priority_key(x: Dict[str, Any]) -> Tuple[int, int, int]:
        qid_u = str(x.get("quest_id") or "").strip().upper()
        is_climax = bool(x.get("is_climax_action") and not x.get("is_premature_climax"))
        is_story = bool(x.get("is_story_quest") or qid_u.startswith("SQ-"))
        is_q = bool(x.get("is_quest_action") or x.get("_python_verified_quest") or qid_u)
        tier = 0 if is_climax else (1 if is_story else (2 if is_q else 3))
        return (
            tier,
            0 if x.get("_quest_dialogue_handoff") else 1,
            0 if x.get("clue_pair_ids") else 1,
        )

    band1.sort(key=_band1_priority_key)
    from game_engine.choices_cleaner import infer_choice_stat_and_dc
    for b1 in band1:
        if b1.get("_quest_dialogue_handoff") or b1.get("contract_type") == "travel":
            continue
        st_u = str(b1.get("stat") or "NONE").upper()
        req_u = int(b1.get("requirement") or 0)
        if st_u not in SPECIAL_STATS_SET or req_u <= 0:
            new_st, new_dc = infer_choice_stat_and_dc(b1.get("label", ""), default_stat="INT", default_dc=6, char=lead_char)
            b1["stat"] = new_st if new_st in SPECIAL_STATS_SET else "INT"
            b1["requirement"] = max(4, min(12, new_dc))
    band1 = band1[:2]

    # Attach Stage 1 Convince to Stay to Band 3 Pre-Exit Utilities (pinned right before Leave Conversation!)
    if in_stage_1 and urg_profile and urg_state.get("extended_block") != curr_blk:
        band3_utils.append({
            "label": f"Convince {urg_partner} to stay a little longer",
            "stat": "CHA",
            "requirement": int(urg_profile["convince_stay_dc"]),
            "mp_cost": 0,
            "intent": "social_invite",
            "target_npc": urg_partner,
            "_convince_stay": True,
            "departure_action": "convince_stay",
            "_priority_slot": True,
            "_server_stamped": True,
        })
    eff_max_total = max(2, int(8 if max_total is None else max_total))
    has_active_bid_live = isinstance(pace_ctx.get("active_bid"), dict)
    partner_turns_used = int(budget_state.get("turns_used") or 0)
    lead_vibe_score = int((comp_row or {}).get("vibe_score") or 0)
    lead_score_val = int(lead_profile.get("score") or 0)
    lead_track_str = str(lead_profile.get("track") or "")
    lead_private_meetup = bool(lead_profile.get("is_private_meetup"))
    has_quest_hook = bool(band1)

    def _band3_utility_allowed(u: Dict[str, Any]) -> bool:
        if not should_surface_dialogue_utility(
            u,
            score=lead_score_val,
            track=lead_track_str,
            vibe_tier=vibe_tier,
            vibe_score=lead_vibe_score,
            composure_state=comp_state,
            dialogue_turns_with_partner=partner_turns_used,
            in_stage_1=in_stage_1,
            is_warm_wrapup=is_warm_wrapup,
            is_hostile=is_hostile_le_51,
            has_active_bid=has_active_bid_live,
            has_quest_hook=has_quest_hook,
            is_private_meetup=lead_private_meetup,
        ):
            return False
        if sess_id and not u.get("_server_stamped") and not u.get("_anomalous_approved_recruit"):
            u_intent = str(u.get("intent") or "").strip().lower()
            u_sub = str(u.get("sub_intent") or "").strip().lower()
            u_target = str(u.get("target_npc") or lead_partner).strip() or lead_partner
            if u_intent == "party_recruit" or u_sub == "party_recruit":
                if db.get_recruitment_cooldown(int(sess_id), u_target) > 0:
                    return False
            if u_intent == "phone_contact_exchange" or u_sub == "phone_contact_exchange":
                if db.get_contact_request_cooldown(int(sess_id), u_target) > 0:
                    return False
        return True

    band3_utils = [u for u in band3_utils if _band3_utility_allowed(u)]

    # ── COLD SHOULDER / FOCUS ON ROAD / WARM WRAP-UP GATES ─────────────
    if comp_locked and comp_state == "cold_shoulder":
        cold_b1 = []
        for b1 in band1:
            cb = dict(b1)
            cb["requirement"] = min(12, int(cb.get("requirement") or 6) + 3)
            cold_b1.append(cb)
        return _stamp_choice_social_metadata(cold_b1 + [pinned_exit], npc_profile=lead_social_profile)

    if comp_locked and comp_state in ("focus_on_road", "walked_away"):
        return _stamp_choice_social_metadata(band1 + [pinned_exit], npc_profile=lead_social_profile)

    if is_warm_wrapup:
        out_b1 = [c if c.get("_quest_dialogue_handoff") else _apply_stage1_hurry_gate(c) for c in band1] if (in_stage_1 and urg_profile) else band1
        # Keep _accept_active_bid choices and (when vibe is warm/clicking) S1/S2 romantic ladder choices.
        kept_b2: List[Dict[str, Any]] = [
            c for c in band2 if c.get("_accept_active_bid") or c.get("accept_active_bid")
        ]
        warm_max_b2 = 5 if has_active_bid_live else 4
        if not is_hostile_le_51 and vibe_tier in ("warm", "clicking") and is_romantic_ladder_active(pace_ctx, allows_flirt=allows_flirt):
            ladder_b2 = build_s0_s2_romantic_ladder_choices(
                profile=lead_profile,
                session=sess,
                pace_ctx=pace_ctx,
                existing_band2=kept_b2,
                desired_min_b2=2,
                desired_max_b2=warm_max_b2,
                lead_char=lead_char,
                allows_flirt=allows_flirt,
            )
            kept_b2 = [_normalize_band2_stat_and_dc(b2, lead_profile, char=lead_char) for b2 in ladder_b2]
        elif not is_hostile_le_51 and not kept_b2 and has_active_bid_live:
            # Synthesize slot-1 _accept_active_bid when active bid exists even at casual vibe.
            bid_only = build_s0_s2_romantic_ladder_choices(
                profile=lead_profile,
                session=sess,
                pace_ctx=pace_ctx,
                existing_band2=[],
                desired_min_b2=1,
                desired_max_b2=1,
                lead_char=lead_char,
                allows_flirt=allows_flirt,
            )
            kept_b2 = [
                _normalize_band2_stat_and_dc(b2, lead_profile, char=lead_char)
                for b2 in bid_only
                if b2.get("_accept_active_bid") or b2.get("accept_active_bid")
            ]
        kept_b2 = kept_b2[:warm_max_b2]

        kept_utils = [
            u for u in band3_utils
            if u.get("_accept_active_bid") or not (
                u.get("_privacy_nudge")
                or str(u.get("sub_intent") or "").lower() in ("privacy_nudge", "relocate_discreet", "relocate_private")
                or "for privacy" in str(u.get("label") or "").lower()
                or (str(u.get("intent") or "").lower() == "movement" and "quieter" in str(u.get("label") or "").lower())
            )
        ]
        has_walk_util = any(
            u.get("_walk_along_offer") or _WALK_WITH_RE.match(str(u.get("label") or ""))
            for u in kept_utils
        )
        second_wind_used_today = int((comp_row or {}).get("second_wind_used_day") or 0) == curr_day
        walk_offer = (
            None
            if (
                comp_state in ("cold_shoulder", "focus_on_road", "walked_away")
                or has_walk_util
                or second_wind_used_today
                or budget_state.get("walk_along_bonus_granted")
            )
            else build_walk_along_offer_choice(lead_profile)
        )
        walk_offer_added = False
        if walk_offer and walk_offer["label"].lower() not in set(budget_state.get("asked_labels") or []):
            kept_utils.append(walk_offer)
            walk_offer_added = True
        has_urgent_warm = any(_is_urgent_dialogue_utility(u) for u in kept_utils)
        kept_utils = cap_dialogue_utilities(
            kept_utils,
            has_urgent=bool(has_urgent_warm or walk_offer_added),
            base_cap=2,
            urgent_cap=3,
        )
        kept_utils.sort(key=_utility_sort_rank)
        if in_stage_1 and urg_profile:
            kept_b2 = [_apply_stage1_hurry_gate(c) for c in kept_b2]
            kept_utils = [u if u.get("_convince_stay") else _apply_stage1_hurry_gate(u) for u in kept_utils]
        while len(out_b1) + len(kept_b2) + len(kept_utils) + 1 > eff_max_total and len(kept_b2) > 1:
            kept_b2.pop()
        paused_exit = dict(pinned_exit)
        paused_exit["_conversation_paused"] = True
        paused_exit["pause_partner"] = lead_partner
        from mechanics.social.conversation.locales import get_conversation_pause_notice
        paused_exit["pause_notice"] = get_conversation_pause_notice(
            lead_partner, lang=str(sess.get("language") or "en")
        )
        return _stamp_choice_social_metadata(out_b1 + kept_b2 + kept_utils + [paused_exit], npc_profile=lead_social_profile)

    # ── MAIN BAND 3 CAP & ORDERING ──────────────────────────────────────────
    has_urgent_u = any(_is_urgent_dialogue_utility(u) for u in band3_utils)
    band3_utils = cap_dialogue_utilities(
        band3_utils,
        has_urgent=has_urgent_u,
        base_cap=2,
        urgent_cap=3,
    )
    band3_utils.sort(key=_utility_sort_rank)

    # ── ELASTIC BAND 2 DYNAMIC SOCIAL SUITE (3-4 slots, elastic +1 on active_bid/multi-partner, <= eff_max_total total) ──
    avail_for_b2 = max(1, eff_max_total - 1 - len(band1) - len(band3_utils))
    elastic_b2 = 5 if (has_active_bid_live or len(clean_partners) >= 2) else 4
    desired_min_b2 = min(avail_for_b2, 3)
    desired_max_b2 = min(avail_for_b2, elastic_b2)

    clear_the_air_req = comp_clear_req
    dealt_seeds = sess.get("_dealt_social_seeds")
    if (clear_the_air_req or is_hostile_le_51) and isinstance(dealt_seeds, list):
        dealt_seeds = [
            s
            for s in dealt_seeds
            if isinstance(s, dict)
            and (
                str(s.get("category") or "").strip().lower() in ("clear_the_air", "friction_rivalry")
                or str(s.get("social_category") or "").strip().lower() in ("bold", "quest", "utility", "exit")
                or str(s.get("topic_id") or "").strip().lower().startswith("clear_the_air:")
            )
        ]
        if is_hostile_le_51:
            dealt_seeds = [
                s
                for s in dealt_seeds
                if str(s.get("social_category") or "").strip().lower() not in ("friendly", "funny", "deep", "flirty", "lewd")
                and str(s.get("category") or "").strip().lower()
                not in ("friendly_situational", "humor_banter", "get_to_know", "callbacks_history", "flirt_chemistry", "lewd_explicit")
            ]
    has_cta_seed = bool(
        isinstance(dealt_seeds, list)
        and any(
            str(s.get("category") or "").strip().lower() == "clear_the_air"
            or str(s.get("topic_id") or "").strip().lower().startswith("clear_the_air:")
            for s in dealt_seeds
            if isinstance(s, dict)
        )
    )
    if (clear_the_air_req or is_hostile_le_51) and not has_cta_seed:
        dealt_seeds = deck.deal_social_deck_seeds(
            session=sess,
            partners=clean_partners,
            party=party,
            current_npcs=current_npcs,
            desired_count=min(4, max(3, desired_max_b2)),
        )

    if isinstance(dealt_seeds, list) and dealt_seeds:
        band2 = _reconcile_band2_with_dealt_seeds(
            band2_raw=band2,
            dealt_seeds=dealt_seeds,
            lead_profile=lead_profile,
            sess=sess,
            clean_partners=clean_partners,
            party=party,
            current_npcs=current_npcs,
            desired_min_b2=desired_min_b2,
            desired_max_b2=desired_max_b2,
            seen_lbls=seen_lbls,
            clear_the_air_required=bool(clear_the_air_req or is_hostile_le_51),
            lead_char=lead_char,
            composure_row=comp_row,
        )

    if len(band2) < desired_min_b2:
        seen_topic_ids = {str(b.get("topic_id") or "").strip() for b in band2 if b.get("topic_id")}
        for fb2 in generate_band2_social_choices(lead_profile, sess, actions=actions, party=party):
            if is_hostile_le_51:
                fb_soc = _canon_soc_cat_cc(str(fb2.get("social_category") or fb2.get("category") or _infer_social_category_from_choice(fb2)))
                is_cta_fb = (
                    str(fb2.get("category") or "").strip().lower() == "clear_the_air"
                    or str(fb2.get("topic_id") or "").strip().lower().startswith("clear_the_air:")
                )
                if not is_cta_fb and fb_soc in ("friendly", "funny", "deep", "flirty", "lewd"):
                    continue
            fb_tid = str(fb2.get("topic_id") or "").strip()
            fb_k = fb2["label"].strip().lower()
            if (
                (not fb_tid or fb_tid not in seen_topic_ids)
                and fb_k not in seen_lbls
                and is_choice_allowed_for_partner_profile(
                    fb2,
                    lead_profile,
                    session=sess,
                    player_char=lead_char if isinstance(lead_char, dict) else None,
                    composure_row=comp_row,
                )
            ):
                if fb_tid:
                    seen_topic_ids.add(fb_tid)
                seen_lbls.add(fb_k)
                band2.append(_normalize_band2_stat_and_dc(fb2, lead_profile, char=lead_char))
            if len(band2) >= desired_max_b2:
                break

    if not is_hostile_le_51 and is_romantic_ladder_active(pace_ctx, allows_flirt=allows_flirt):
        band2 = build_s0_s2_romantic_ladder_choices(
            profile=lead_profile,
            session=sess,
            pace_ctx=pace_ctx,
            existing_band2=band2,
            desired_min_b2=desired_min_b2,
            desired_max_b2=desired_max_b2,
            lead_char=lead_char,
            allows_flirt=allows_flirt,
        )
        band2 = [_normalize_band2_stat_and_dc(b2, lead_profile, char=lead_char) for b2 in band2]

    band2 = band2[:desired_max_b2]

    if in_stage_1 and urg_profile:
        band1 = [c if c.get("_quest_dialogue_handoff") else _apply_stage1_hurry_gate(c) for c in band1]
        band2 = [_apply_stage1_hurry_gate(c) for c in band2]
        band3_utils = [
            u if u.get("_convince_stay") else _apply_stage1_hurry_gate(u)
            for u in band3_utils
        ]

    # Final hard <= eff_max_total ceiling: trim social slots first so Band 1 quests, Band 3 pre-exit utilities, and Band 4 exit never drop
    while len(band1) + len(band2) + len(band3_utils) + 1 > eff_max_total and len(band2) > 1:
        band2.pop()

    return _stamp_choice_social_metadata(band1 + band2 + band3_utils + [pinned_exit], npc_profile=lead_social_profile)


def pin_dialogue_exit_last(
    choices: List[Dict[str, Any]],
    partners: Optional[List[str]],
    max_total: int = 8,
    protocol: Any = None,
    language: str = "en",
) -> List[Dict[str, Any]]:
    """Keeps Stage 2 locks intact, pins Pre-Exit Utilities right above Leave Conversation, and caps at max_total."""
    clean_partners = [str(p).strip() for p in (partners or []) if str(p).strip()]
    if not clean_partners:
        return list(choices or [])

    if any(isinstance(c, dict) and c.get("_stage_2_ultimatum_locked") for c in (choices or [])):
        return [c for c in (choices or []) if isinstance(c, dict) and c.get("_stage_2_ultimatum_locked")]

    body: List[Dict[str, Any]] = []
    utilities: List[Dict[str, Any]] = []
    exit_choice: Optional[Dict[str, Any]] = None
    from mechanics.narrative.scene.intent import is_conversational_exit

    for c in (choices or []):
        if not isinstance(c, dict):
            continue
        lbl = str(c.get("label") or "").strip()
        if (
            not c.get("_quest_dialogue_handoff")
            and (
                c.get("_pinned_dialogue_exit")
                or c.get("intent") == "dialogue_exit"
                or c.get("ends_dialogue")
                or is_conversational_exit(lbl)
            )
        ):
            if exit_choice is None:
                exit_choice = (
                    c
                    if c.get("_pinned_dialogue_exit")
                    else build_pinned_leave_choice(clean_partners, protocol=protocol, language=language)
                )
            continue
        if bool(c.get("_accept_active_bid") or c.get("accept_active_bid")):
            body.append(c)
            continue
        if _is_pre_exit_utility_choice(c):
            utilities.append(c)
        else:
            body.append(c)

    if exit_choice is None:
        exit_choice = build_pinned_leave_choice(clean_partners, protocol=protocol, language=language)

    eff_max_total = max(1, int(8 if max_total is None else max_total))
    protected_indices: List[int] = []
    social_indices: List[int] = []
    for idx, item in enumerate(body):
        if (
            _is_verified_quest_choice(item)
            or bool(item.get("_accept_active_bid") or item.get("accept_active_bid"))
        ):
            protected_indices.append(idx)
        else:
            social_indices.append(idx)

    while len(protected_indices) + len(social_indices) + len(utilities) + 1 > eff_max_total and social_indices:
        social_indices.pop()

    kept_utilities = list(utilities)
    if len(protected_indices) + len(social_indices) + len(kept_utilities) + 1 > eff_max_total:
        urgent_idx = {i for i, u in enumerate(kept_utilities) if _is_urgent_dialogue_utility(u)}
        drop_candidates = sorted(
            (i for i in range(len(kept_utilities)) if i not in urgent_idx),
            key=lambda i: (_utility_drop_order(kept_utilities[i]), -i),
        )
        dropped_u: Set[int] = set()
        for d_idx in drop_candidates:
            if len(protected_indices) + len(social_indices) + (len(kept_utilities) - len(dropped_u)) + 1 <= eff_max_total:
                break
            dropped_u.add(d_idx)
        kept_utilities = [u for i, u in enumerate(kept_utilities) if i not in dropped_u]

    kept_body_idx = sorted(protected_indices + social_indices)
    kept_body = [body[i] for i in kept_body_idx]
    kept_utilities.sort(key=_utility_sort_rank)
    return kept_body + kept_utilities + [exit_choice]


def has_dialogue_exit_choice(choices: Optional[List[Any]]) -> bool:
    """Returns True if any dict choice in `choices` represents an active-dialogue exit option."""
    if not choices:
        return False
    from mechanics.narrative.scene.intent import is_conversational_exit

    for c in choices:
        if not isinstance(c, dict) or c.get("_quest_dialogue_handoff"):
            continue
        lbl = str(c.get("label") or "").strip()
        if (
            c.get("_pinned_dialogue_exit")
            or c.get("intent") == "dialogue_exit"
            or c.get("ends_dialogue")
            or is_conversational_exit(lbl)
        ):
            return True
    return False


def ensure_active_dialogue_exit_choice(
    choices: Optional[List[Any]],
    *,
    session: Optional[Dict[str, Any]] = None,
    partners: Any = ...,
    outcome: Optional[Dict[str, Any]] = None,
    max_total: int = 8,
    protocol: Any = None,
) -> List[Any]:
    """Ensures active non-combat, non-intimate, non-barrier dialogue menus retain a pinned Leave option."""
    if not choices or any(not isinstance(c, dict) for c in choices):
        return list(choices or [])
    if isinstance(outcome, dict) and outcome.get("has_exited_convo"):
        return list(choices)

    if partners is not ...:
        if isinstance(partners, list):
            clean_partners = [str(p).strip() for p in partners if str(p).strip()]
        elif isinstance(partners, str) and partners.strip():
            clean_partners = [partners.strip()]
        else:
            clean_partners = []
    elif isinstance(outcome, dict) and (outcome.get("dialogue_partners") is not None or "dialogue_partner" in outcome):
        raw_dp = outcome.get("dialogue_partners") if outcome.get("dialogue_partners") is not None else outcome.get("dialogue_partner")
        if isinstance(raw_dp, list):
            clean_partners = [str(p).strip() for p in raw_dp if str(p).strip()]
        elif isinstance(raw_dp, str) and raw_dp.strip():
            clean_partners = [raw_dp.strip()]
        else:
            clean_partners = []
    elif isinstance(session, dict):
        from mechanics.world.venues.mobility import get_session_dialogue_partners
        clean_partners = [str(p).strip() for p in (get_session_dialogue_partners(session) or []) if str(p).strip()]
    else:
        clean_partners = []

    if not clean_partners:
        return list(choices)

    from mechanics.combat import is_in_combat
    if (isinstance(session, dict) and is_in_combat(session)) or (
        isinstance(outcome, dict)
        and any(
            (isinstance(e, dict) and int(e.get("hp", 1) or 0) > 0) or (isinstance(e, str) and e.strip())
            for e in (outcome.get("nearby_enemies") or [])
        )
    ):
        return list(choices)

    from mechanics.characters.physical_state import is_erotic_intimate_contact
    phys = (
        (outcome.get("_physical_state") if isinstance(outcome, dict) else None)
        or (session.get("_physical_state") if isinstance(session, dict) else None)
        or (session.get("physical_state") if isinstance(session, dict) else None)
    )
    if not phys and isinstance(session, dict) and session.get("id"):
        try:
            phys = db.get_session_physical_state(int(session["id"]))
        except Exception:
            phys = None
    ic_str = str(phys.get("intimate_contact", "") if isinstance(phys, dict) else "")
    if is_erotic_intimate_contact(ic_str) or "aftercare" in ic_str.lower():
        return list(choices)

    if any(c.get("_access_barrier") for c in choices):
        return list(choices)
    if all(
        "break free from:" in str(c.get("label") or "").lower()
        or "slip out of:" in str(c.get("label") or "").lower()
        for c in choices
    ):
        return list(choices)

    return pin_dialogue_exit_last(list(choices), clean_partners, max_total=max_total)


def evaluate_conversation_departure_turn(
    session: Dict[str, Any],
    actions: Optional[List[Any]],
    new_partners: List[str],
    has_exited_convo: bool,
    party: Optional[List[Any]] = None,
    stage_info: Optional[Dict[str, Any]] = None,
    pre_turn_partners: Optional[List[str]] = None,
) -> Dict[str, Any]:
    return run_departure_turn_evaluation(
        session=session,
        actions=actions,
        new_partners=new_partners,
        has_exited_convo=has_exited_convo,
        profile_resolver=resolve_partner_conversation_profile,
        party=party,
        stage_info=stage_info,
        pre_turn_partners=pre_turn_partners,
    )


def relocate_departed_schedule_npcs(
    session: Dict[str, Any],
    result: Dict[str, Any],
    departing_records: List[Dict[str, str]],
    stage_info: Optional[Dict[str, Any]] = None,
    deferred_writes: Optional[List[Callable[[], None]]] = None,
) -> None:
    relocate_departed_npcs_impl(
        session=session,
        result=result,
        departing_records=departing_records,
        find_contact_and_lore_fn=_find_contact_and_lore,
        stage_info=stage_info,
        deferred_writes=deferred_writes,
    )


def build_conversation_prompt_directive(
    session: Optional[Dict[str, Any]],
    partners: List[str],
    party: Optional[List[Any]] = None,
    *,
    preloaded_profile: Optional[Dict[str, Any]] = None,
) -> str:
    """Builds the Z3 LLM prompt block instructing 4-Band choice generation & contextual seed authoring."""
    clean_partners = [str(p).strip() for p in (partners or []) if str(p).strip()]
    if not clean_partners:
        return ""
    sid = session.get("id") if isinstance(session, dict) else None
    with (db.ReadUnitOfWork() if sid else nullcontext()):
        prof = (
            preloaded_profile
            if preloaded_profile is not None
            else resolve_partner_conversation_profile(session, clean_partners[0], party=party)
        )
        pace_ctx = deck.extract_romantic_pacing_context(
            session,
            clean_partners[0],
            contact_obj=prof.get("contact"),
        )
        if isinstance(session, dict) and scenario_data.is_anomalous_incursions_scenario(str(session.get("scenario") or "")):
            from mechanics.world.events.anomalous import is_anomalous_scene_entity
            if is_anomalous_scene_entity(clean_partners[0], session=session):
                return (
                    f"\n[SAPIENT ANOMALY DIALOGUE DIRECTIVE — {clean_partners[0]}]:\n"
                    f"- Active Anomalous Entity Partner: {clean_partners[0]}\n"
                    f"- Voice {clean_partners[0]} strictly as an eerie, otherworldly sapient anomalous manifestation answering about its origins, taboo/nature, or bargain terms—NEVER as a mundane human peer making small talk.\n"
                )

    partner = clean_partners[0]
    tier_name = prof["tier_name"]
    score = prof["score"]
    seeds = (session or {}).get("_dealt_social_seeds") if isinstance(session, dict) else None
    if seeds is None and isinstance(session, dict) and not session.get("_in_active_erotic_dlg"):
        try:
            _hist_list = session.get("history") or []
            _last_narr = ""
            if _hist_list and isinstance(_hist_list[-1], dict):
                _last_narr = str(_hist_list[-1].get("next_narrative") or _hist_list[-1].get("narrative") or "")
            seeds = deck.deal_social_deck_seeds(
                session=session,
                partners=clean_partners,
                party=party,
                current_npcs=session.get("pre_turn_stage_npcs") or session.get("current_npcs") or [],
                desired_count=4,
                last_narrative=_last_narr,
            )
            session["_dealt_social_seeds"] = seeds
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            seeds = []
    seed_lines = ""
    if isinstance(seeds, list) and seeds:
        formatted = []
        for s in seeds:
            if not isinstance(s, dict):
                continue
            reply_tag = " [DIRECT REPLY TO QUESTION]" if s.get("is_direct_reply") else ""
            ability_tag = " [Class/Covert Ability]" if s.get("is_covert_ability") else ""
            formatted.append(
                f"    * topic_id='{s.get('topic_id')}' | category='{s.get('category')}' | stat='{s.get('stat')}' | target='{s.get('target_npc')}'{reply_tag}{ability_tag}: {s.get('prompt_cue')}"
            )
        if formatted:
            seed_lines = (
                "  - [PRE-TURN SOCIAL SEEDS — AUTHOR BESPOKE CONTEXTUAL LABELS]:\n"
                "    Write natural, scene-grounded dialogue choice `label` strings for each seed below (never formulaic templates; never mention raw DC numbers), "
                "and include its exact `topic_id=<id> | category=<cat>` pipe metadata on its `@@CHOICES` line:\n"
                + "\n".join(formatted)
                + "\n"
            )

    lead_p_char: Optional[Dict[str, Any]] = None
    if party:
        _p0 = party[0]
        if isinstance(_p0, (list, tuple)) and _p0 and isinstance(_p0[0], dict):
            lead_p_char = _p0[0]
        elif isinstance(_p0, dict):
            lead_p_char = _p0
    stage_hint = ""
    if is_romantic_ladder_active(
        pace_ctx,
        allows_flirt=deck._npc_allows_flirt(
            partner,
            prof.get("scene_npc"),
            prof.get("contact"),
            str((session or {}).get("scenario") or "fantasy"),
            session=session if isinstance(session, dict) else None,
            player_char=lead_p_char,
        ),
    ):
        bid_note = ""
        if isinstance(pace_ctx["active_bid"], dict) and pace_ctx["active_bid"].get("want_label"):
            bid_note = f" (Slot 1 reflects {partner}'s current bid: '{pace_ctx['active_bid']['want_label']}')"
        stage_hint = (
            f"  - [STAGED ROMANTIC CADENCE — {pace_ctx['stage']}]: Keep Band 2 focused on warm chemistry, gentle escalation, "
            f"or asking {partner} what they want{bid_note}, alongside Band 1 quests and Band 4 exit.\n"
        )
    elif score < 25 and str(prof.get("track") or "").lower() != "romantic":
        stage_hint = (
            f"  - [AFFINITY GROUNDING — {tier_name.upper()}]: Keep Band 2 polite, grounded in the current stationary spot "
            f"(no flirting, teasing, or invented 'for the walk over' premises), with concrete SPECIAL checks.\n"
        )

    return (
        "\n[CONVERSATION CHOICE ARCHITECTURE — 4-BAND PYTHON-ENFORCED]:\n"
        f"- Active Dialogue Partner(s): {', '.join(clean_partners)} ({partner}: '{tier_name}', score={score})\n"
        "- Structure `@@CHOICES` cleanly (total <= 8):\n"
        "  1. QUEST / INVESTIGATION (0-2 slots ONLY if an active quest, bounty, or discovered rumor genuinely applies).\n"
        "  2. DYNAMIC SOCIAL SUITE (3-4 slots across `STR, PER, END, CHA, INT, AGI, LUK`): Contextual get-to-know, situational props, banter, early/warm flirt gambles, rivalry pushback, callbacks, or casual local event gossip. Never treat student/personality tropes ('Class Clown', 'Delinquent') as paid jobs.\n"
        f"{seed_lines}"
        f"{stage_hint}"
        "  3. PRE-EXIT UTILITIES & LEAVE: Do NOT generate 'Convince ... to stay' unless instructed by [URGENT SCHEDULE DEPARTURE]. Python pins structural utilities and 'Leave conversation...' last.\n"
    )
