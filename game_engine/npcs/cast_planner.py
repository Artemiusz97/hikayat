from __future__ import annotations
"""
Deterministic Cast & Dialogue Planner for Hikayat.

Authoritative pre-turn cast management and post-narration cast event arbitration.
Guarantees that:
1. Python deterministically owns scene attendance, active dialogue partners, and departures.
2. Narrative prose quotation scraping never pollutes or resurrects conversation state.
3. Narrator cast suggestions (arrive, depart, engage) are validated against strict contracts.
"""

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional, Tuple

import db
import game_engine
from content import namegen
from content import scenario_data
from mechanics.narrative.scene.intent import (
    is_dialogue_exit_action,
    is_movement_intent,
    get_resolved_intent,
)
from mechanics.world.venues.mobility import (
    get_session_dialogue_partners,
)
from mechanics.social.relationships.relationships_engine import safe_get_contacts
from game_engine.npcs.dialogue_tracking import is_npc_invited_in_action

logger = logging.getLogger("hikayat.game_engine.npcs.cast_planner")

_AMBIENT_ROLE_KEYWORDS = {
    "student", "patron", "barista", "guard", "clerk", "bystander", "customer",
    "vendor", "traveler", "courier", "waiter", "waitress", "librarian", "scholar",
    "monk", "priest", "merchant", "nurse", "trainer", "guest", "maid", "butler",
    "officer", "recruit", "apprentice", "alchemist", "innkeeper", "shopkeeper"
}

_NON_DIALOGUE_GENERAL_VERBS_RE = re.compile(
    r"\b(?:watch|watching|observe|observing|study|studying|inspect|inspecting|"
    r"examine|examining|search|searching|avoid|avoiding|ignore|ignoring|"
    r"evade|evading|dodge|dodging|hide|hiding|sneak|sneaking|eavesdrop|eavesdropping|"
    r"spy|spying|tail|tailing|shadow|shadowing|steal|stealing|pickpocket|"
    r"loot|looting|attack|attacking|strike|striking|ambush|shoot|shooting|stab|stabbing)\b",
    re.IGNORECASE,
)

_TARGETED_CONVERSATIONAL_RE = re.compile(
    r"\b(?:ask|asking|inquire|inquiring|question|questioning|speak|speaking|"
    r"talk|talking|tell|telling|say|saying|reply|replying|respond|responding|"
    r"answer|answering|explain|explaining|apologize|apologizing|apologise|apologising|"
    r"reassure|reassuring|comfort|comforting|thank|thanking|confront|confronting|"
    r"challenge|challenging|persuade|persuading|convince|convincing|negotiate|negotiating|"
    r"bargain|bargaining|plead|pleading|defend|defending|justify|justifying|"
    r"suggest|suggesting|propose|proposing|tease|teasing|flirt|flirting|"
    r"compliment|complimenting|praise|praising|joke|joking|banter|greet|greeting|"
    r"address|addressing|consult|consulting|confide|confiding|whisper|whispering|"
    r"warn|warning|demand|demanding|interrogate|interrogating|argue|arguing|"
    r"reason|reasoning|calm|calming|soothe|soothing|appeal|appealing|"
    r"listen\s+to|wait\s+for\b[^.!?]*\bto\s+speak|let\b[^.!?]*\bspeak)\b",
    re.IGNORECASE,
)

_DIRECT_SPEECH_ACT_RE = re.compile(
    r"\b(?:apologize|apologizing|apologise|apologising|reply|replying|"
    r"respond|responding|answer|answering|reassure|reassuring|comfort|comforting|"
    r"persuade|persuading|convince|convincing|negotiate|negotiating|bargain|bargaining|"
    r"plead|pleading|confide|confiding|interject|clarify|defend\s+yourself|"
    r"offer\s+an?\s+apology|offer\s+an?\s+explanation)\b",
    re.IGNORECASE,
)

_CHA_UNAMBIGUOUS_DIALOGUE_RE = re.compile(
    r"\b(?:ask|explain|suggest|propose|thank|tease|flirt|compliment|praise|"
    r"joke|banter|confront|promise|admit|confess|reason|calm|soothe|reassure|"
    r"apologize|apologise|reply|respond|answer)\b",
    re.IGNORECASE,
)


def sync_npc_stage_roles_with_partners(
    present_npcs: list,
    active_partners: list[str],
    party_companion_lowers: Optional[set[str]] = None,
) -> None:
    """Keep `stage_role`, `attention_ring`, and `micro_blocking` synchronized with active dialogue partners."""
    if not isinstance(present_npcs, list):
        return
    partner_lowers = {
        str(p).strip().lower()
        for p in (active_partners or [])
        if str(p or "").strip()
    }
    comp_lowers = {str(c).strip().lower() for c in (party_companion_lowers or set()) if str(c or "").strip()}
    for n in present_npcs:
        if not isinstance(n, dict):
            continue
        nm_low = game_engine._get_npc_name(n).strip().lower()
        if nm_low and nm_low in partner_lowers:
            n["stage_role"] = "active_partner"
            n["attention_ring"] = "ring_1_primary"
            mb = n.get("micro_blocking")
            if isinstance(mb, dict):
                if mb.get("proximity") == "across_room":
                    mb["proximity"] = "conversational_distance"
                if mb.get("prop_focus") == "absorbed":
                    mb["prop_focus"] = "paused_attentive"
        else:
            if n.get("stage_role") == "active_partner":
                n["stage_role"] = "party_companion" if nm_low in comp_lowers else "room_bystander"
            if n.get("attention_ring") in ("ring_1_primary", "ring_1_partner"):
                n["attention_ring"] = "ring_2_attentive_peer" if n.get("stage_role") == "party_companion" else "ring_3_bystander"


def _matches_name_boundary(needle: str, text: str) -> bool:
    """Case-insensitive whole-word boundary check so short names like 'Ken' never match 'token'."""
    n_clean = (needle or "").strip()
    t_clean = (text or "").strip()
    if not n_clean or not t_clean:
        return False
    return bool(re.search(r"(?<!\w)" + re.escape(n_clean) + r"(?!\w)", t_clean, re.IGNORECASE))


@dataclass
class CastPlan:
    present_npcs: List[Dict[str, Any]] = field(default_factory=list)
    dialogue_partners: List[str] = field(default_factory=list)
    bystander_npcs: List[str] = field(default_factory=list)
    departing_npcs: List[str] = field(default_factory=list)
    rejections: List[Dict[str, Any]] = field(default_factory=list)
    has_exited_convo: bool = False
    stealth_active: bool = False
    closed_world: bool = False


def get_cast_state(session: dict) -> dict:
    """Retrieve or initialize persistent cast tracking state."""
    # 1. Directly on session dictionary (e.g. hydrated from db.get_session via extra_dict flattening)
    if isinstance(session.get("cast_state"), dict):
        return session["cast_state"]

    # 2. Inside extra_json or extra
    extra = session.get("extra_json") or session.get("extra") or {}
    if isinstance(extra, str):
        try:
            extra = json.loads(extra)
        except Exception:
            extra = {}
    if isinstance(extra, dict) and isinstance(extra.get("cast_state"), dict):
        state = extra["cast_state"]
        session["cast_state"] = state
        return state

    # 3. Fallback: query DB if session has an id
    session_id = session.get("id")
    if session_id:
        try:
            db_sess = db.get_session(session_id)
            if db_sess and isinstance(db_sess.get("cast_state"), dict):
                session["cast_state"] = db_sess["cast_state"]
                return session["cast_state"]
        except Exception as e:
            logger.debug("[CastPlanner] Could not load cast_state from DB: %s", e)

    state = {
        "disengaged_at_turn": {},
        "idle_turns": {},
    }
    session["cast_state"] = state
    if isinstance(session.get("extra_json"), dict):
        session["extra_json"]["cast_state"] = state
    return state


def save_cast_state(session: dict, state: dict, persist_db: bool = True) -> None:
    """Persist cast tracking state back into session and optionally SQLite DB."""
    session["cast_state"] = state
    extra = session.get("extra_json") or session.get("extra") or {}
    if isinstance(extra, str):
        try:
            extra = json.loads(extra)
        except Exception:
            extra = {}
    if not isinstance(extra, dict):
        extra = {}
    extra["cast_state"] = state
    session["extra_json"] = extra

    session_id = session.get("id")
    if persist_db and session_id:
        try:
            db.update_session(session_id, extra={"cast_state": state})
        except Exception as e:
            logger.warning("[CastPlanner] Failed to persist cast_state to db for session %s: %s", session_id, e)


def plan_pre_turn(
    session: dict,
    party: list,
    actions: list,
    stage_info: Optional[dict] = None,
    is_combat: bool = False,
    new_loc: Optional[str] = None,
    persist_db: bool = True,
) -> CastPlan:
    """
    Computes authoritative cast plan BEFORE narration begins.
    
    Evaluates:
    1. Combat break & Stealth Presence Shield (D16)
    2. Movement & spatial isolation
    3. Schedule departures
    4. Explicit dialogue exits (ends_dialogue / dialogue_exit intent)
    5. Action dismissals
    6. Social intent targeting (whole-word boundary matched)
    7. Idle turn timeouts (3-turn non-involving rule)
    """
    history = session.get("history") or []
    current_turn_index = len(history) if history else int(session.get("current_turn_index") or 0)
    cast_state = get_cast_state(session)
    disengaged_at_turn = cast_state.setdefault("disengaged_at_turn", {})
    idle_turns = cast_state.setdefault("idle_turns", {})

    raw_npcs = list(session.get("current_npcs") or [])
    current_npcs = [n if isinstance(n, dict) else {"name": str(n)} for n in raw_npcs if n]
    current_partners = list(get_session_dialogue_partners(session))
    departing_npcs: List[str] = []
    has_exited_convo = False

    # D16: Stealth Presence Shield & Graduated Alert Harmony
    # Below 100% detection (UNAWARE / SUSPICIOUS / SEARCHING), failed covert rolls raise
    # sentry alertness without blowing cover; cover only breaks at 100% (ALERT_DETECTED) or loud actions.
    from mechanics.stealth import any_actor_hidden, break_stealth, get_session_stealth_state
    st_dict = get_session_stealth_state(session)
    meter_now = int(st_dict.get("detection_meter", 0) or 0)
    stage_now = str(st_dict.get("alert_level") or "unaware").lower()
    any_action_stealth = any(
        isinstance(a, dict) and (a.get("is_stealth") or a.get("stance") == "stealth")
        for a in (actions or [])
    )
    if meter_now >= 100 or stage_now == "detected":
        break_stealth(session, reason="detected_at_100_percent", break_all=True)
        stealth_active = False
    else:
        stealth_active = bool(any_actor_hidden(session) or any_action_stealth)

    party_names = set()
    for p_ent in (party or []):
        char_obj = p_ent[0] if isinstance(p_ent, (tuple, list)) else p_ent
        if isinstance(char_obj, dict) and char_obj.get("name"):
            party_names.add(char_obj["name"].strip().lower())
    for comp_list_key in ("party_npcs", "temporary_companions"):
        for comp in (session.get(comp_list_key) or []):
            c_nm = (comp.get("name") if isinstance(comp, dict) else str(comp)).strip().lower()
            if c_nm:
                party_names.add(c_nm)
    if session.get("id"):
        try:
            for comp in (db.get_session_party_npcs(session["id"]) or []) + (db.get_temporary_companions(session["id"]) or []):
                c_nm = (comp.get("name") if isinstance(comp, dict) else str(comp)).strip().lower()
                if c_nm:
                    party_names.add(c_nm)
        except Exception:
            pass

    # 1. Combat break or active stealth: peaceful 1-on-1 dialogue locks do not hold
    from mechanics.combat import is_in_combat as _check_combat
    if is_combat or _check_combat(session) or stealth_active:
        current_partners = []
        session["joined_activity_npc"] = None
        session["joined_activity_partners"] = []
        session.pop("_joined_activity_node_id", None)

    # 2. Movement / Location transition
    old_loc = session.get("current_location", "")
    curr_node_now = str((stage_info.get("effective_node_id") if stage_info else None) or session.get("current_node_id") or "")
    joined_node_prev = str(session.get("_joined_activity_node_id") or "")
    moved_via_action = any(
        isinstance(a, dict)
        and is_movement_intent(a.get("intent"))
        and (
            (a.get("target_location") and str(a["target_location"]).strip() != str(old_loc or "").strip())
            or (a.get("target_node_id") and str(a["target_node_id"]).strip() != curr_node_now)
        )
        for a in (actions or ())
    )
    if (new_loc and new_loc != old_loc) or moved_via_action or (joined_node_prev and curr_node_now and joined_node_prev != curr_node_now):
        session["joined_activity_npc"] = None
        session["joined_activity_partners"] = []
        session.pop("_joined_activity_node_id", None)
    if new_loc and new_loc != old_loc:
        retained_partners = []
        if not stealth_active:
            for p in current_partners:
                p_low = p.strip().lower()
                if p_low in party_names:
                    retained_partners.append(p)
                elif is_npc_invited_in_action(p, actions):
                    retained_partners.append(p)
                else:
                    logger.info("[CastPlanner] Dropping partner '%s' due to uninvited zone movement", p)
        current_partners = retained_partners

        accompanying_names = party_names | {p.strip().lower() for p in retained_partners}
        staged_dest_npcs = [
            n if isinstance(n, dict) else {"name": str(n)}
            for n in ((stage_info.get("stage_npcs") if stage_info else None) or []) if n
        ]
        accompanying_npcs = [
            n for n in current_npcs
            if game_engine._get_npc_name(n).strip().lower() in accompanying_names
        ]
        seen_names = set()
        new_current_npcs = []
        for n in accompanying_npcs + staged_dest_npcs:
            name_val = game_engine._get_npc_name(n).strip().lower()
            if name_val and name_val not in seen_names:
                seen_names.add(name_val)
                new_current_npcs.append(n)
        current_npcs = new_current_npcs
    elif stage_info and stage_info.get("stage_npcs"):
        departed_stage_low = {
            game_engine._get_npc_name(sn).strip().lower()
            for sn in (stage_info.get("schedule_departed_npcs") or [])
            if game_engine._get_npc_name(sn)
        }
        existing_low = {
            game_engine._get_npc_name(n).strip().lower()
            for n in current_npcs
            if game_engine._get_npc_name(n)
        }
        for sn in (stage_info.get("stage_npcs") or []):
            sn_obj = dict(sn) if isinstance(sn, dict) else {"name": str(sn)}
            sn_low = game_engine._get_npc_name(sn_obj).strip().lower()
            if sn_low and sn_low not in existing_low and sn_low not in departed_stage_low:
                current_npcs.append(sn_obj)
                existing_low.add(sn_low)

    # Private Room Shield & Crowd Suppression (Decision 4)
    # When entering or situated in a private/restricted/discreet room, filter out non-eligible ambient bystanders.
    effective_node_id = (stage_info.get("effective_node_id") if stage_info else None) or session.get("current_node_id")
    if effective_node_id:
        sess_id = session.get("id") or session.get("session_id")
        if sess_id:
            try:
                node_obj = db.get_world_node(sess_id, effective_node_id)
                if node_obj and str(node_obj.get("privacy_level") or "").lower() in ("private", "restricted", "discreet"):
                    from mechanics.world.presence.npc_schedule import is_npc_eligible_for_private_room
                    shielded_npcs = []
                    for n in current_npcs:
                        n_nm = game_engine._get_npc_name(n)
                        is_bystander = isinstance(n, dict) and str(n.get("stage_role") or "") == "room_bystander"
                        if (
                            not is_bystander
                            or n_nm.strip().lower() in party_names
                            or n_nm.strip().lower() in [p.strip().lower() for p in current_partners]
                            or is_npc_eligible_for_private_room(n_nm, session, node_id=effective_node_id)
                        ):
                            shielded_npcs.append(n)
                        else:
                            logger.info("[CastPlanner] Suppressing ambient bystander '%s' in private room '%s'", n_nm, effective_node_id)
                    current_npcs = shielded_npcs
            except Exception:
                pass

    # 2b. Sync active Non-Hostile Anomaly presence into current_npcs in Anomalous Incursions
    try:
        if scenario_data.is_anomalous_incursions_scenario(str(session.get("scenario") or "")):
            from mechanics.world.events.anomalous import sync_non_hostile_anomaly_scene_presence
            temp_sess_for_anom = dict(session, current_npcs=current_npcs)
            current_npcs = sync_non_hostile_anomaly_scene_presence(
                session.get("id") or session.get("session_id"),
                session=temp_sess_for_anom,
                location_str=str(new_loc or old_loc or ""),
                node_id=str(effective_node_id or ""),
                persist_db=False,
            )
            current_partners = [
                p for p in current_partners
                if not any(
                    isinstance(n, dict)
                    and n.get("is_anomalous_entity")
                    and n.get("talkable") is False
                    and game_engine._get_npc_name(n).strip().lower() == p.strip().lower()
                    for n in current_npcs
                )
            ]
    except Exception:
        pass

    # 3. Schedule departures from Stage Manager
    if stage_info and stage_info.get("schedule_departed_npcs"):
        for sn in stage_info["schedule_departed_npcs"]:
            s_name = game_engine._get_npc_name(sn).strip()
            if s_name and s_name not in departing_npcs:
                departing_npcs.append(s_name)
                s_low = s_name.lower()
                current_npcs = [n for n in current_npcs if game_engine._get_npc_name(n).strip().lower() != s_low]
                current_partners = [p for p in current_partners if p.strip().lower() != s_low]
                disengaged_at_turn[s_low] = current_turn_index
                idle_turns[s_low] = 0

    # 3b. Individual partner exit when a partner hit `walked_away` at 0 Social Energy (Spec §7.4)
    if current_partners:
        _comp_batch: dict[str, dict[str, Any]] = {}
        if isinstance(session.get("_npc_social_composure_batch"), dict):
            _comp_batch = dict(session["_npc_social_composure_batch"])
        elif session.get("id"):
            try:
                _comp_batch = db.get_npc_social_composure_batch(int(session["id"]), current_partners) or {}
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                _comp_batch = {}
        if _comp_batch:
            from mechanics.social.conversation import pacing as _cp_pacing

            _cur_d_cp = int(session.get("current_day") or 1)
            _cur_m_cp = int(session.get("current_minute") if session.get("current_minute") is not None else 480)
            _staying_partners: list[str] = []
            for p_name in current_partners:
                p_low = p_name.strip().lower()
                p_canon = db.canon_social_npc_id(p_name)
                c_row = _comp_batch.get(p_canon) or _comp_batch.get(p_low)
                if (
                    isinstance(c_row, dict)
                    and str(c_row.get("composure_state") or "").strip().lower() == "walked_away"
                    and int(c_row.get("current_composure") if c_row.get("current_composure") is not None else 100) <= 0
                    and _cp_pacing.is_composure_locked_out(c_row, _cur_d_cp, _cur_m_cp)
                    and p_low not in party_names
                ):
                    if p_name not in departing_npcs:
                        departing_npcs.append(p_name)
                    current_npcs = [n for n in current_npcs if game_engine._get_npc_name(n).strip().lower() != p_low]
                    disengaged_at_turn[p_low] = current_turn_index
                    idle_turns[p_low] = 0
                    continue
                _staying_partners.append(p_name)
            current_partners = _staying_partners

    # 4. Explicit dialogue exits (ends_dialogue flag or dialogue_exit intent)
    has_exit_action = any(
        (isinstance(a, dict) and a.get("departure_action") != "let_npc_depart" and (a.get("_pinned_dialogue_exit") is True or is_dialogue_exit_action(a)))
        or (not isinstance(a, dict) and is_dialogue_exit_action(a))
        for a in actions
    )
    if has_exit_action:
        has_exited_convo = True
        session["joined_activity_npc"] = None
        session["joined_activity_partners"] = []
        session.pop("_joined_activity_node_id", None)
        for p in current_partners:
            p_clean = p.strip()
            p_low = p_clean.lower()
            disengaged_at_turn[p_low] = current_turn_index
            idle_turns[p_low] = 0
            logger.info("[CastPlanner] Dialogue ended with '%s' at turn %d. Cooldown set.", p_clean, current_turn_index)
        current_partners = []
        for n in current_npcs:
            if isinstance(n, dict):
                if n.get("stage_role") == "active_partner":
                    n["stage_role"] = "room_bystander"
                if n.get("attention_ring") in ("ring_1_primary", "ring_1_partner"):
                    n["attention_ring"] = "ring_3_bystander"
                if isinstance(n.get("micro_blocking"), dict) and n["micro_blocking"].get("proximity") == "conversational_distance":
                    n["micro_blocking"]["proximity"] = "across_room"

    # 5. Dismissal actions (e.g. asking a visiting NPC to leave the room)
    for a in actions:
        if isinstance(a, dict):
            r_intent = a.get("resolved_intent") or get_resolved_intent(a)
            raw_dismiss_val = a.get("dismisses_npc") or r_intent.get("dismisses_npc")
            t_name = str(
                (raw_dismiss_val if isinstance(raw_dismiss_val, str) and raw_dismiss_val.lower() not in ("true", "false", "1", "0") else "")
                or a.get("target_npc")
                or r_intent.get("target_npc")
                or ""
            ).strip()
            a_label = str(a.get("label") or "")
            a_lbl_low = a_label.strip().lower()
            is_player_leaving_convo = bool(
                a.get("_pinned_dialogue_exit")
                or a_lbl_low.startswith("leave conversation")
                or a_lbl_low.startswith("end conversation")
                or a_lbl_low.startswith("step back from observing")
            )
            is_dismiss = bool(
                raw_dismiss_val
                or (
                    not is_player_leaving_convo
                    and r_intent.get("intent") == "dialogue_exit"
                    and any(_matches_name_boundary(w, a_label) for w in ("leave", "go home", "send away", "dismiss", "head out", "depart"))
                )
            )
            if is_dismiss and t_name:
                matched_dismissed = []
                for n in current_npcs:
                    nm = game_engine._get_npc_name(n).strip()
                    n_toks = namegen.get_unique_person_tokens(nm, peer_names=current_npcs) if nm else set()
                    if (
                        nm.lower() == t_name.lower()
                        or _matches_name_boundary(nm, t_name)
                        or any(_matches_name_boundary(tok, t_name) for tok in n_toks if len(tok) >= 2)
                    ):
                        matched_dismissed.append(nm)
                if not matched_dismissed:
                    matched_dismissed.append(t_name)
                for md in matched_dismissed:
                    if md not in departing_npcs:
                        departing_npcs.append(md)
                    md_low = md.lower()
                    current_npcs = [n for n in current_npcs if game_engine._get_npc_name(n).strip().lower() != md_low]
                    current_partners = [p for p in current_partners if p.strip().lower() != md_low]

    # 6. Social intent + target NPC -> Dialogue Initiation (word-boundary matched; blocked while stealth_active)
    if not has_exited_convo and not stealth_active:
        social_intents = {
            "dialogue_init", "social_invite", "join_activity", "romantic_confession",
            "gift_offer", "disclosure_inquiry", "affection_touch", "party_recruit",
            "epistemic_containment",
        }
        is_private_pull = any(
            isinstance(a, dict) and (
                a.get("is_confidential")
                or any(tok in str(a.get("label") or a.get("text") or "").lower() for tok in ("alone", "in private", "pull aside", "whisper"))
            )
            for a in actions
        )
        npcs_by_low = {
            game_engine._get_npc_name(n).strip().lower(): n
            for n in current_npcs
            if game_engine._get_npc_name(n).strip()
        }
        for a in actions:
            if isinstance(a, dict):
                r_intent = a.get("resolved_intent") or get_resolved_intent(a)
                intent_cat = r_intent.get("intent")
                target_npc = str(a.get("target_npc") or r_intent.get("target_npc") or "").strip()
                a_label = str(a.get("label") or a.get("text") or "")
                a_stat = str(a.get("stat") or "").strip().upper()
                is_exit_or_dismiss = bool(
                    a.get("ends_dialogue")
                    or a.get("dismisses_npc")
                    or r_intent.get("ends_dialogue")
                )
                is_explicit_social = bool(
                    intent_cat in social_intents
                    or a.get("is_anomaly_inquiry")
                    or str(a.get("approach") or "").startswith(("anomaly_inquiry", "anomaly_pattern"))
                )
                is_targeted_conv = bool(
                    not is_explicit_social
                    and not is_exit_or_dismiss
                    and intent_cat in ("", "general_action")
                    and (
                        a.get("_npc_speak_choice") is True
                        or a.get("_companion_speak_choice") is True
                        or _TARGETED_CONVERSATIONAL_RE.search(a_label)
                        or (a_stat == "CHA" and not _NON_DIALOGUE_GENERAL_VERBS_RE.search(a_label))
                    )
                )
                matched_any_for_action = False
                if is_explicit_social or is_targeted_conv:
                    for n in current_npcs:
                        if isinstance(n, dict) and n.get("is_anomalous_entity") and (n.get("talkable") is False and not n.get("pattern_observable")):
                            continue
                        n_name = game_engine._get_npc_name(n).strip()
                        n_low = n_name.lower()
                        n_toks = namegen.get_unique_person_tokens(n_name, peer_names=current_npcs) if n_name else set()
                        matches_target = bool(
                            target_npc and (
                                n_low == target_npc.lower()
                                or _matches_name_boundary(n_name, target_npc)
                                or _matches_name_boundary(target_npc, n_name)
                                or any(_matches_name_boundary(tok, target_npc) for tok in n_toks if len(tok) >= 2)
                            )
                        )
                        appears_in_label = bool(
                            _matches_name_boundary(n_name, a_label)
                            or any(_matches_name_boundary(tok, a_label) for tok in n_toks if len(tok) >= 2)
                        )
                        if matches_target or appears_in_label:
                            matched_any_for_action = True
                            if n_name not in current_partners:
                                current_partners.append(n_name)
                            idle_turns[n_low] = 0
                            disengaged_at_turn.pop(n_low, None)
                            logger.info("[CastPlanner] Player initiated dialogue with '%s'", n_name)
                            if intent_cat == "join_activity":
                                a_chk = a.get("check")
                                join_ok = True if a_chk is None else bool(
                                    a_chk.succeeded if hasattr(a_chk, "succeeded") and a_chk.succeeded is not None
                                    else (a_chk.get("succeeded", True) if isinstance(a_chk, dict) else True)
                                )
                                if join_ok:
                                    session["joined_activity_npc"] = n_name
                                    existing_joined = list(session.get("joined_activity_partners") or [])
                                    if n_name not in existing_joined:
                                        existing_joined.append(n_name)
                                    session["joined_activity_partners"] = existing_joined
                                    session["_joined_activity_node_id"] = str(effective_node_id or session.get("current_node_id") or "")
                            # D4: 3-way group conversation auto-join when engaging a paired NPC openly
                            paired_raw = str(n.get("paired_with") or "").strip() if isinstance(n, dict) else ""
                            if paired_raw and not is_private_pull:
                                p_low = paired_raw.lower()
                                p_obj = npcs_by_low.get(p_low)
                                if p_obj is not None:
                                    p_canon = game_engine._get_npc_name(p_obj).strip()
                                    if p_canon and p_canon not in current_partners:
                                        current_partners.append(p_canon)
                                    idle_turns[p_canon.lower()] = 0
                                    disengaged_at_turn.pop(p_canon.lower(), None)

                    if not matched_any_for_action and isinstance(session, dict):
                        raw_wait_cp = (
                            session.get("waiting_outside_companions")
                            if "waiting_outside_companions" in session
                            else (session.get("extra") or {}).get("waiting_outside_companions")
                        )
                        wait_cp_low = {
                            str(w.get(k) if isinstance(w, dict) else w).strip().lower()
                            for w in (raw_wait_cp or ())
                            for k in (("name", "npc_id") if isinstance(w, dict) else ("_",))
                            if (w.get(k) if isinstance(w, dict) else w)
                        }
                        cp_realm_restricted = bool(
                            isinstance(stage_info, dict)
                            and isinstance(stage_info.get("dest_r_rules"), dict)
                            and stage_info["dest_r_rules"].get("restrict_companions")
                        )
                        if not cp_realm_restricted and session.get("id") and (effective_node_id or session.get("current_node_id")):
                            try:
                                from mechanics.world.locations.realms import get_realm_rules_for_node

                                _cp_nid = str(effective_node_id or session.get("current_node_id") or "").strip()
                                if (get_realm_rules_for_node(session["id"], _cp_nid) or {}).get("restrict_companions"):
                                    cp_realm_restricted = True
                            except Exception:
                                pass
                        if not cp_realm_restricted:
                            cand_companions = list(session.get("party_npcs") or [])
                            if not cand_companions and session.get("id"):
                                try:
                                    cand_companions = list(db.get_session_party_npcs(session["id"]) or [])
                                except Exception:
                                    cand_companions = []
                            for comp in cand_companions:
                                comp_dict = dict(comp) if isinstance(comp, dict) else {"name": str(comp)}
                                c_name = game_engine._get_npc_name(comp_dict).strip()
                                c_low = c_name.lower()
                                cid_low = str(comp_dict.get("npc_id") or "").strip().lower()
                                if (
                                    not c_name
                                    or c_low in wait_cp_low
                                    or (cid_low and cid_low in wait_cp_low)
                                    or comp_dict.get("deceased")
                                    or comp_dict.get("is_deceased")
                                    or comp_dict.get("is_anomalous_entity")
                                    or comp_dict.get("non_hostile_anomaly")
                                ):
                                    continue
                                matches_comp_target = bool(
                                    target_npc and (
                                        c_low == target_npc.lower()
                                        or _matches_name_boundary(c_name, target_npc)
                                        or _matches_name_boundary(target_npc, c_name)
                                    )
                                )
                                appears_in_comp_lbl = bool(_matches_name_boundary(c_name, a_label))
                                if matches_comp_target or appears_in_comp_lbl:
                                    matched_any_for_action = True
                                    if c_low not in npcs_by_low:
                                        current_npcs.append(comp_dict)
                                        npcs_by_low[c_low] = comp_dict
                                    if c_name not in current_partners:
                                        current_partners.append(c_name)
                                    idle_turns[c_low] = 0
                                    disengaged_at_turn.pop(c_low, None)
                                    logger.info("[CastPlanner] Player initiated dialogue with party companion '%s'", c_name)
                                    break

                # Rule B: 1-on-1 untargeted direct speech act engages the sole talkable non-hostile NPC if off cooldown
                if (
                    not matched_any_for_action
                    and not current_partners
                    and not is_exit_or_dismiss
                    and intent_cat in ("", "general_action")
                ):
                    talkable_npcs = [
                        n for n in current_npcs
                        if not (isinstance(n, dict) and n.get("is_anomalous_entity") and n.get("talkable") is False and not n.get("pattern_observable"))
                        and not (isinstance(n, dict) and str(n.get("disposition") or "").lower() == "hostile")
                        and game_engine._get_npc_name(n).strip()
                    ]
                    if len(talkable_npcs) == 1:
                        solo_npc = talkable_npcs[0]
                        s_name = game_engine._get_npc_name(solo_npc).strip()
                        s_low = s_name.lower()
                        last_dis = disengaged_at_turn.get(s_low)
                        on_cooldown = last_dis is not None and (current_turn_index - int(last_dis)) < 2
                        has_direct_speech = bool(_DIRECT_SPEECH_ACT_RE.search(a_label)) or bool(
                            a_stat == "CHA"
                            and _CHA_UNAMBIGUOUS_DIALOGUE_RE.search(a_label)
                            and not _NON_DIALOGUE_GENERAL_VERBS_RE.search(a_label)
                        )
                        if not on_cooldown and has_direct_speech:
                            current_partners.append(s_name)
                            idle_turns[s_low] = 0
                            logger.info("[CastPlanner] Direct 1-on-1 speech act engaged '%s'", s_name)

    # 7. Idle Turn Counter (3 non-involving turns -> automatic disengagement)
    if not has_exited_convo and current_partners:
        action_labels = " ".join(str(a.get("label") or "") for a in actions if isinstance(a, dict))
        action_targets = [str(a.get("target_npc") or "").strip() for a in actions if isinstance(a, dict) and a.get("target_npc")]
        surviving_partners = []
        partner_peer_pool = list(current_partners) + [game_engine._get_npc_name(n) for n in current_npcs if game_engine._get_npc_name(n)]
        for p in current_partners:
            p_clean = p.strip()
            p_low = p_clean.lower()
            p_toks = namegen.get_unique_person_tokens(p_clean, peer_names=partner_peer_pool) if p_clean else set()
            is_involved = (
                any(
                    p_low == t.lower()
                    or _matches_name_boundary(p_clean, t)
                    or any(_matches_name_boundary(tok, t) for tok in p_toks if len(tok) >= 2)
                    for t in action_targets
                )
                or _matches_name_boundary(p_clean, action_labels)
                or any(_matches_name_boundary(tok, action_labels) for tok in p_toks if len(tok) >= 2)
            )
            if is_involved:
                idle_turns[p_low] = 0
                surviving_partners.append(p_clean)
            else:
                curr_idle = idle_turns.get(p_low, 0) + 1
                idle_turns[p_low] = curr_idle
                if curr_idle >= 3:
                    logger.info("[CastPlanner] Partner '%s' timed out after 3 idle turns. Downgrading to bystander.", p_clean)
                    disengaged_at_turn[p_low] = current_turn_index
                else:
                    surviving_partners.append(p_clean)
        current_partners = surviving_partners

    sync_npc_stage_roles_with_partners(
        current_npcs,
        current_partners,
        party_companion_lowers=party_names,
    )

    # Calculate bystanders (all present NPCs not actively conversing or departing)
    partner_lowers = {p.strip().lower() for p in current_partners}
    departing_lowers = {d.strip().lower() for d in departing_npcs}
    bystanders = []
    for n in current_npcs:
        nm = game_engine._get_npc_name(n).strip()
        if nm and nm.lower() not in partner_lowers and nm.lower() not in departing_lowers:
            bystanders.append(nm)

    save_cast_state(session, cast_state, persist_db=persist_db)

    _sess_id_cp = session.get("id") if isinstance(session, dict) else None
    _cw_active = is_closed_world_session(session, _sess_id_cp, stage_info=stage_info)

    return CastPlan(
        present_npcs=current_npcs,
        dialogue_partners=current_partners,
        bystander_npcs=bystanders,
        departing_npcs=departing_npcs,
        has_exited_convo=has_exited_convo,
        stealth_active=stealth_active,
        closed_world=_cw_active,
    )


def is_closed_world_session(
    session: Any,
    session_id: Any = None,
    *,
    stage_info: Any = None,
) -> bool:
    """Return True when the session operates under deterministic spatial/roster closed-world rules."""
    if isinstance(stage_info, dict) and stage_info.get("effective_node_id"):
        return True
    if isinstance(session, dict) and session.get("current_node_id"):
        return True
    sid = session_id if session_id is not None else (session.get("id") if isinstance(session, dict) else None)
    if not sid:
        return False
    try:
        sid_int = int(sid)
    except (TypeError, ValueError):
        return False
    try:
        if db.get_session_world_nodes(sid_int):
            return True
    except Exception:
        pass
    try:
        if db.get_world_roster(sid_int, include_legacy_rosters=False):
            return True
    except Exception:
        pass
    return False


def render_stage_plan(plan: CastPlan) -> str:
    """Renders the authoritative STAGE PLAN directive injected into narrator prompt."""
    present_names = [game_engine._get_npc_name(n).strip() for n in plan.present_npcs if game_engine._get_npc_name(n)]
    present_str = ", ".join(present_names) if present_names else "None (Room is empty)"
    departing_str = ", ".join(plan.departing_npcs) if plan.departing_npcs else "None"
    partners_str = ", ".join(plan.dialogue_partners) if plan.dialogue_partners else "None (Open exploration / not in dialogue)"
    bystanders_str = ", ".join(plan.bystander_npcs) if plan.bystander_npcs else "None"

    lines = [
        "[STAGE PLAN - DETERMINISTIC CAST CONTRACT]:",
        f"- PRESENT CHARACTERS IN IMMEDIATE SCENE: {present_str}",
        f"- DEPARTING CHARACTERS THIS TURN: {departing_str}",
        f"- ACTIVE DIALOGUE PARTNERS (Speaking directly with player): {partners_str}",
        f"- SILENT ROOM BYSTANDERS (Present in room, but NOT in conversation with player): {bystanders_str}",
        "CRITICAL CAST DIRECTIVES:",
        "- SILENT ROOM BYSTANDERS MUST NOT initiate conversation, interrogate, or speak aloud with the player this turn.",
        "- If Active Dialogue Partners is 'None', EVERY character present in the scene MUST STOP talking with the player.",
    ]
    from game_engine.text.keywords import format_species_anatomy_guardrail
    species_canon_bits: list[str] = []
    for pn_sp in (plan.present_npcs or []):
        if not isinstance(pn_sp, dict):
            continue
        p_nm_sp = game_engine._get_npc_name(pn_sp).strip()
        p_bi_sp = pn_sp.get("basic_info") if isinstance(pn_sp.get("basic_info"), dict) else {}
        p_race_sp = str(pn_sp.get("race") or p_bi_sp.get("race") or "").strip()
        if p_nm_sp and p_race_sp:
            p_app_sp = pn_sp.get("appearance") if isinstance(pn_sp.get("appearance"), dict) else {}
            g_sp = format_species_anatomy_guardrail(p_race_sp, desc=str(p_app_sp.get("distinctive_features") or pn_sp.get("description") or ""))
            species_canon_bits.append(f"{p_nm_sp}={p_race_sp} ({g_sp})" if g_sp else f"{p_nm_sp}={p_race_sp}")
    if species_canon_bits:
        lines.append(f"- CANONICAL SPECIES & ANATOMY: {'; '.join(species_canon_bits)}")
    npc_lock_bits: list[str] = []
    for pn_lk in (plan.present_npcs or []):
        if not isinstance(pn_lk, dict):
            continue
        lk_nm = game_engine._get_npc_name(pn_lk).strip()
        if not lk_nm:
            continue
        lk_bi = pn_lk.get("basic_info") if isinstance(pn_lk.get("basic_info"), dict) else {}
        lk_gen_raw = str(pn_lk.get("gender") or lk_bi.get("gender") or (pn_lk.get("appearance") or {}).get("gender") or "").strip().lower()
        lk_parts: list[str] = []
        if lk_gen_raw:
            if any(kw in lk_gen_raw for kw in ("male", "man", "boy")) and "female" not in lk_gen_raw:
                lk_parts.append("he/him")
            elif any(kw in lk_gen_raw for kw in ("female", "woman", "girl")):
                lk_parts.append("she/her")
            elif any(kw in lk_gen_raw for kw in ("non-binary", "enby", "neutral")):
                lk_parts.append("they/them")
        lk_mb = pn_lk.get("micro_blocking") if isinstance(pn_lk.get("micro_blocking"), dict) else {}
        lk_anchor = str(lk_mb.get("anchor_prop_name") or "").strip()
        if lk_anchor:
            lk_parts.append(f"At: {lk_anchor}")
        lk_act = str(pn_lk.get("activity_tag") or "").strip()
        if lk_act:
            lk_parts.append(f"Doing: {lk_act}")
        if lk_parts:
            npc_lock_bits.append(f"{lk_nm} ({' | '.join(lk_parts)})")
    if npc_lock_bits:
        lines.append(f"- PRESENT NPC LOCKS (Pronouns / Anchor Prop / Current Activity): {'; '.join(npc_lock_bits)}")
        lines.append(
            "- ACTIVITY, PROP & PRONOUN LOCK: Strictly match each character's listed pronouns, anchor prop, and current activity (Doing: ...). "
            "Do NOT invent conflicting tools/actions (e.g., using a wrench when listed as Checking Phone) or furniture absent from Room Props."
        )
    if getattr(plan, "closed_world", False):
        lines.extend([
            "- CLOSED-WORLD CAST LOCK: ONLY characters explicitly listed under PRESENT CHARACTERS IN IMMEDIATE SCENE are physically in this room right now.",
            "- NEVER invent new named strangers or pull off-screen characters (from RECENT HISTORY, facility rosters, or quest leads) into the room as speaking/acting participants unless a lawful known contact or companion arrives via an `@@META` `cast: arrive | Exact Name | ...` line. Assign active scene roles strictly to the named characters listed in PRESENT CHARACTERS IN IMMEDIATE SCENE.",
            "- If a present character organically confronts or begins speaking directly with the player (or leaves the room), emit an `@@META` `cast: engage | Exact Name | brief reason` (or `cast: depart | Exact Name | brief reason`) line so conversation state stays synchronized.",
        ])
    else:
        lines.extend([
            "- You may suggest dynamic scene entries, exits, or conversation initiations via `@@META` `cast: arrive|depart|engage | Exact Name | ...` lines.",
            "- CAST CONTINUITY: Characters from RECENT HISTORY who are NOT listed in PRESENT CHARACTERS IN IMMEDIATE SCENE are NOT in the scene. "
            "Do NOT narrate them acting or speaking. If a person must (re)enter or is newly on-screen, emit an `@@META` `cast: arrive | Exact Name | ...` line "
            "(with a personal name — invent one for an unnamed person — plus gender and descriptor), and use that name in the prose.",
        ])
    if plan.stealth_active:
        lines.append(
            "[STAGE PLAN — STEALTH ACTIVE]: The protagonist is hidden in active stealth. "
            "Present characters are UNAWARE of the protagonist's presence and MUST NOT initiate conversation, greet, or address the protagonist."
        )
    return "\n".join(lines)


def _locations_overlap(loc_a: str, loc_b: str) -> bool:
    a = (loc_a or "").strip().lower()
    b = (loc_b or "").strip().lower()
    if not a or not b:
        return False
    if a == b or a in b or b in a:
        return True
    a_leaf = a.split("➔")[-1].strip()
    b_leaf = b.split("➔")[-1].strip()
    return bool(a_leaf and b_leaf and (a_leaf == b_leaf or a_leaf in b_leaf or b_leaf in a_leaf))


def resolve_present_pose_actor(
    raw_name: str,
    present_list: list,
    party_names: Optional[set[str]] = None,
) -> Optional[str]:
    """Resolve an `actor_poses` key cleanly to a canonical NPC name in `present_list`.

    Matches exact full names first (case-insensitive), then unique disambiguated
    personal tokens (`namegen.get_unique_person_tokens(..., min_len=2)`),
    rejecting standalone honorifics/particles and ambiguous multi-NPC collisions.
    """
    q = (raw_name or "").strip()
    if not q:
        return None
    q_low = q.lower()
    p_set = {str(p).strip().lower() for p in (party_names or ()) if str(p or "").strip()}
    if q_low in p_set:
        return None
    for n in (present_list or []):
        nm = game_engine._get_npc_name(n).strip()
        if nm and nm.lower() == q_low:
            return nm
    matches: list[str] = []
    for n in (present_list or []):
        nm = game_engine._get_npc_name(n).strip()
        if not nm:
            continue
        toks = namegen.get_unique_person_tokens(nm, peer_names=present_list, min_len=2)
        if q_low in toks:
            matches.append(nm)
    if len(matches) == 1:
        return matches[0]
    return None


def _resolve_present_npc_name(npc_name: str, present_list: list, party_names: set) -> Optional[str]:
    """Resolves exact or unambiguous cultural/title partial NPC name against present_list (rejecting particles & player collisions)."""
    q = (npc_name or "").strip()
    if not q:
        return None
    q_low = q.lower()
    for n in present_list:
        nm = game_engine._get_npc_name(n).strip()
        if nm and nm.lower() == q_low:
            return nm
    if q_low in party_names:
        return None
    matches = []
    for n in present_list:
        nm = game_engine._get_npc_name(n).strip()
        if nm and game_engine.is_dialogue_partner(nm, [q]):
            matches.append(nm)
    if len(matches) == 1:
        return matches[0]
    return None


def _is_closed_world_record_scheduled_here(
    rec: dict,
    *,
    curr_node: str,
    curr_loc: str,
    curr_block: str,
    eff_day: int,
    eff_min: int,
    eff_slot: str,
    scen_key: str,
    sess_id: Any,
    resolve_anchor_fn: Any,
    on_shift_fn: Any,
    sched_loc_fn: Any,
) -> bool:
    """Return True when a closed-world NPC record is scheduled or anchored at the active location."""
    if not isinstance(rec, dict):
        return False
    origin_low = str(rec.get("origin") or "").lower()
    staff_low = str(rec.get("staff_status") or "active").lower()
    if origin_low not in ("", "legacy_adapter") and staff_low == "active":
        try:
            from mechanics.world.presence.schedule_blocks import get_time_block_key
            a_map = resolve_anchor_fn(
                rec,
                current_day=eff_day,
                scen_key=scen_key,
                session_id=sess_id,
                current_minute=eff_min,
            )
            on_shift, work_nid = on_shift_fn(
                rec, eff_min, current_day=eff_day, scen_key=scen_key, session_id=sess_id
            )
            sched_nid = str(
                (a_map or {}).get(curr_block)
                or (a_map or {}).get(get_time_block_key(eff_min))
                or ""
            ).strip()
            for cand_nid in (work_nid if on_shift else "", sched_nid):
                if cand_nid and curr_node and (
                    cand_nid == curr_node
                    or (
                        sess_id
                        and (
                            db.is_descendant_of(sess_id, curr_node, cand_nid)
                            or db.is_descendant_of(sess_id, cand_nid, curr_node)
                        )
                    )
                ):
                    return True
        except Exception:
            pass
    try:
        sched_loc = sched_loc_fn(
            rec,
            current_minute=eff_min,
            scen_key=scen_key,
            time_slot=eff_slot,
            session_id=sess_id,
            current_day=eff_day,
        )
    except Exception:
        sched_loc = ""
    if not sched_loc:
        sched_loc = str(
            rec.get("location")
            or (rec.get("basic_info") or {}).get("location")
            or ""
        )
    return bool(sched_loc and _locations_overlap(sched_loc, curr_loc))


def _resolve_closed_world_role_alias(
    alias_name: str,
    *,
    ev_gender: str,
    candidates: List[Any],
    known_npcs_by_low: Dict[str, dict],
    staged_allowed_low: set,
    active_appt_npcs: set,
    party_names: set,
    doorbell_blocked_lows: set,
    is_private_room: bool,
    curr_node: str,
    curr_loc: str,
    curr_block: str,
    eff_day: int,
    eff_min: int,
    eff_slot: str,
    scen_key: str,
    sess_id: Any,
    resolve_anchor_fn: Any,
    on_shift_fn: Any,
    sched_loc_fn: Any,
) -> Optional[Tuple[str, Optional[dict]]]:
    """Match a generic role alias (e.g. 'Field Agent', 'a friendly barista') onto a closed-world NPC."""
    alias_low = (alias_name or "").strip().lower()
    if not alias_low:
        return None
    alias_clean = re.sub(r"^(?:a|an|the)\s+", "", alias_low).strip()
    if not alias_clean:
        return None
    had_article = alias_clean != alias_low
    ev_g = (ev_gender or "").strip().lower()

    seen_low: set = set()
    first_fallback: Optional[Tuple[str, Optional[dict]]] = None
    for cand in candidates:
        cand_name = game_engine._get_npc_name(cand).strip()
        if not cand_name:
            continue
        cand_low = cand_name.lower()
        if cand_low in seen_low:
            continue
        seen_low.add(cand_low)

        rec = cand if isinstance(cand, dict) else known_npcs_by_low.get(cand_low)
        merged_rec = dict(known_npcs_by_low.get(cand_low) or {})
        if isinstance(rec, dict):
            merged_rec.update({k: v for k, v in rec.items() if v is not None and v != ""})

        cand_role = str(
            merged_rec.get("role")
            or (merged_rec.get("basic_info") or {}).get("role")
            or merged_rec.get("occupation")
            or ""
        ).strip().lower()
        if not cand_role:
            continue
        if alias_clean != cand_role and not (
            had_article and len(cand_role) >= 3 and _matches_name_boundary(cand_role, alias_clean)
        ):
            continue

        cand_gender = str(
            merged_rec.get("gender")
            or (merged_rec.get("basic_info") or {}).get("gender")
            or ""
        ).strip().lower()
        if ev_g in ("male", "female") and cand_gender in ("male", "female") and cand_gender != ev_g:
            continue

        eligible_here = (
            cand_low in staged_allowed_low
            or cand_low in active_appt_npcs
            or cand_low in party_names
            or (
                not is_private_room
                and _is_closed_world_record_scheduled_here(
                    merged_rec,
                    curr_node=curr_node,
                    curr_loc=curr_loc,
                    curr_block=curr_block,
                    eff_day=eff_day,
                    eff_min=eff_min,
                    eff_slot=eff_slot,
                    scen_key=scen_key,
                    sess_id=sess_id,
                    resolve_anchor_fn=resolve_anchor_fn,
                    on_shift_fn=on_shift_fn,
                    sched_loc_fn=sched_loc_fn,
                )
            )
        )
        blocked = (
            cand_low in doorbell_blocked_lows
            and cand_low not in active_appt_npcs
            and cand_low not in party_names
        )
        if eligible_here and not blocked:
            return cand_name, merged_rec or None
        if first_fallback is None:
            first_fallback = (cand_name, merged_rec or None)

    return first_fallback


def apply_cast_events(
    plan: CastPlan,
    cast_events: list,
    session: dict,
    party: list,
    stage_info: Optional[dict] = None,
    persist_db: bool = True,
    narrative_text: Optional[str] = None,
) -> Tuple[CastPlan, List[Dict[str, Any]]]:
    """
    Arbitrates narrative-suggested cast_events against closed-world deterministic rules (D4 & D16).

    Generic role aliases are matched onto closed-world staged/scheduled NPCs before cast closure,
    and when ``narrative_text`` is provided, arrivals not pre-confirmed by ``_contract_confirmed``
    must also be grounded in the narration (named outside dialogue or physically acting by descriptor).

    Returns (final_plan, rejected_events_list).
    """
    if not cast_events:
        return plan, []

    history = session.get("history") or []
    current_turn_index = len(history) if history else int(session.get("current_turn_index") or 0)
    cast_state = get_cast_state(session)
    disengaged_at_turn = cast_state.get("disengaged_at_turn", {})

    sess_id = session.get("id")
    scen_key = str(session.get("scenario") or "fantasy")
    curr_node = str((stage_info or {}).get("effective_node_id") or session.get("current_node_id") or "")
    curr_loc = str((stage_info or {}).get("effective_location") or session.get("current_location") or "")
    eff_day = int(session.get("_staged_day") or session.get("current_day") or 1)
    eff_min = int(
        session.get("_staged_minute")
        if session.get("_staged_minute") is not None
        else (session.get("current_minute") if session.get("current_minute") is not None else 480)
    )
    eff_slot = str(session.get("_staged_time_slot") or session.get("time_slot") or "")

    party_names = {
        (p[0].get("name", "").strip().lower() if isinstance(p, (tuple, list)) and isinstance(p[0], dict) else "")
        for p in (party or [])
    }

    # Fetch active appointments & commitments in-window at current node/location
    active_appt_npcs = set()
    if sess_id:
        try:
            from mechanics.system.commitments_engine import get_active_rendezvous_at_node
            probes = [p for p in (curr_node, curr_loc) if p]
            for loc_probe in probes:
                rdvs = get_active_rendezvous_at_node(sess_id, loc_probe, current_day=eff_day, current_minute=eff_min)
                for r in (rdvs or []):
                    for p in (r.get("participants") or []):
                        if isinstance(p, dict):
                            p_nm = str(p.get("name") or p.get("npc_name") or "").strip().lower()
                            p_id = str(p.get("npc_id") or p.get("person_key") or "").strip().lower()
                            if p_nm and p_nm != "player":
                                active_appt_npcs.add(p_nm)
                            if p_id and p_id != "player" and not p_id.startswith("player:"):
                                active_appt_npcs.add(p_id.replace("_", " "))
                    for k in ("npc_name", "target_npc", "target_entity"):
                        rn = str(r.get(k) or "").strip().lower()
                        if rn and rn not in ("player", "group"):
                            active_appt_npcs.add(rn.replace("_", " ") if "_" in rn else rn)
        except Exception:
            pass

    # Closed-world blocked residents from Tier 4 doorbell evaluation
    doorbell_blocked_lows = set()
    for dbell in ((stage_info or {}).get("doorbell_events") or []):
        if (
            isinstance(dbell, dict)
            and dbell.get("applicable")
            and not dbell.get("allowed")
            and dbell.get("doorbell_status") != "npc_ringing_player_door"
            and dbell.get("entry_mode") != "doorbell_ringing"
        ):
            for dk in (dbell.get("name"), dbell.get("npc_id")):
                if dk:
                    doorbell_blocked_lows.add(str(dk).strip().lower())

    staged_allowed_low = set()
    for st_n in ((stage_info or {}).get("stage_npcs") or []) + (plan.present_npcs or []):
        st_nm = game_engine._get_npc_name(st_n).strip().lower()
        if st_nm:
            staged_allowed_low.add(st_nm)

    # Build lookup of known contacts, closed-world roster, folklore roster & legacy rosters
    known_npcs_by_low: Dict[str, dict] = {}
    if sess_id:
        try:
            for c_rec in safe_get_contacts(sess_id, ensure_scene=False, resolve_relations=False):
                cn = str(c_rec.get("name") or "").strip()
                if cn:
                    known_npcs_by_low[cn.lower()] = c_rec
        except Exception:
            pass
        try:
            for wr in (db.get_world_roster(sess_id, include_legacy_rosters=False) or []):
                wn = str(wr.get("name") or "").strip()
                if wn and wn.lower() not in known_npcs_by_low:
                    known_npcs_by_low[wn.lower()] = wr
        except Exception:
            pass
        _fk_list = session.get("folklore_villager_roster")
        if _fk_list is None:
            _sess_fk = db.get_session(sess_id) or {}
            _fk_list = _sess_fk.get("folklore_villager_roster") or []
        for fv in (_fk_list or []):
            if isinstance(fv, dict):
                fn = str(fv.get("name") or "").strip()
                if fn and fn.lower() not in known_npcs_by_low:
                    known_npcs_by_low[fn.lower()] = fv
        try:
            for fac in (db.get_factions(sess_id) or []):
                for mem in (fac.get("leadership_roster") or []):
                    mn = str(mem.get("name") or "").strip()
                    if mn and not mem.get("is_player") and mn.lower() not in known_npcs_by_low:
                        known_npcs_by_low[mn.lower()] = mem
        except Exception:
            pass
        try:
            for sr in (db.get_school_roster(sess_id) or []):
                sn = str(sr.get("name") or "").strip()
                if sn and sn.lower() not in known_npcs_by_low:
                    known_npcs_by_low[sn.lower()] = sr
        except Exception:
            pass
        try:
            for ar in (db.get_anomalous_agent_roster(sess_id) or []):
                an = str(ar.get("name") or "").strip()
                if an and an.lower() not in known_npcs_by_low:
                    known_npcs_by_low[an.lower()] = ar
        except Exception:
            pass
    for st_n in ((stage_info or {}).get("stage_npcs") or []):
        if isinstance(st_n, dict) and st_n.get("name"):
            sn_low = str(st_n["name"]).strip().lower()
            if sn_low not in known_npcs_by_low:
                known_npcs_by_low[sn_low] = st_n

    # Determine room privacy for private-room gating
    is_private_room = False
    if sess_id and curr_node:
        try:
            wn = db.get_world_node(sess_id, curr_node)
            if wn and str(wn.get("privacy_level") or "").lower() == "private":
                is_private_room = True
        except Exception:
            pass
    if not is_private_room and curr_loc:
        try:
            from mechanics.characters.physical_state import is_private_intimate_venue
            if is_private_intimate_venue(curr_loc, node_id=str(curr_node or ""), session_id=int(sess_id or 0)):
                is_private_room = True
        except Exception:
            pass

    rejections: List[Dict[str, Any]] = []
    updated_present = list(plan.present_npcs)
    updated_partners = list(plan.dialogue_partners)
    updated_departures = list(plan.departing_npcs)

    from mechanics.world.presence.npc_schedule import get_npc_scheduled_location
    from mechanics.world import resolve_anchor_schedule_nodes, is_npc_on_active_shift
    from mechanics.world.presence.schedule_blocks import get_detailed_npc_time_phase

    curr_block = get_detailed_npc_time_phase(eff_min, current_day=eff_day, scen_key=scen_key)

    for ev in cast_events:
        if not isinstance(ev, dict):
            if hasattr(ev, "model_dump"):
                ev = ev.model_dump()
            else:
                continue

        ev_type = str(ev.get("type") or "").strip().lower()
        npc_name = str(ev.get("npc") or ev.get("name") or "").strip()
        reason = str(ev.get("reason") or "").strip()
        if not npc_name:
            continue
        npc_low = npc_name.lower()

        # ── EVENT: ARRIVE (Closed-World: Schedule / Appointment / Staged / Party only) ──
        if ev_type == "arrive":
            orig_npc_name = npc_name
            arrival_meta: Dict[str, Any] = {}
            for meta_key in ("gender", "descriptor", "role"):
                meta_val = ev.get(meta_key)
                if isinstance(meta_val, str) and meta_val.strip():
                    arrival_meta[meta_key] = meta_val.strip()

            known_rec = known_npcs_by_low.get(npc_low)
            if known_rec is None and sess_id:
                try:
                    known_rec = db.get_contact(sess_id, npc_low.replace(" ", "_"), 0)
                except Exception:
                    known_rec = None

            if (
                known_rec is None
                and npc_low not in staged_allowed_low
                and npc_low not in active_appt_npcs
                and npc_low not in party_names
            ):
                role_match = _resolve_closed_world_role_alias(
                    orig_npc_name,
                    ev_gender=str(ev.get("gender") or ""),
                    candidates=list((stage_info or {}).get("stage_npcs") or [])
                    + list(plan.present_npcs or [])
                    + list(known_npcs_by_low.values()),
                    known_npcs_by_low=known_npcs_by_low,
                    staged_allowed_low=staged_allowed_low,
                    active_appt_npcs=active_appt_npcs,
                    party_names=party_names,
                    doorbell_blocked_lows=doorbell_blocked_lows,
                    is_private_room=is_private_room,
                    curr_node=curr_node,
                    curr_loc=curr_loc,
                    curr_block=curr_block,
                    eff_day=eff_day,
                    eff_min=eff_min,
                    eff_slot=eff_slot,
                    scen_key=scen_key,
                    sess_id=sess_id,
                    resolve_anchor_fn=resolve_anchor_schedule_nodes,
                    on_shift_fn=is_npc_on_active_shift,
                    sched_loc_fn=get_npc_scheduled_location,
                )
                if role_match is not None:
                    npc_name, known_rec = role_match
                    npc_low = npc_name.lower()
                    arrival_meta.setdefault("descriptor", orig_npc_name)

            if npc_low in doorbell_blocked_lows and npc_low not in active_appt_npcs and npc_low not in party_names:
                rej = {
                    "type": "arrive",
                    "npc": npc_name,
                    "reason": f"Resident '{npc_name}' blocked by doorbell etiquette.",
                }
                rejections.append(rej)
                logger.warning("[CastPlanner] Rejected doorbell-blocked arrive: %s", rej)
                continue

            is_staged_here = npc_low in staged_allowed_low
            has_appt_here = npc_low in active_appt_npcs
            is_party_here = npc_low in party_names
            is_scheduled_here = False

            if not (has_appt_here or is_staged_here or is_party_here) and known_rec is not None:
                is_scheduled_here = _is_closed_world_record_scheduled_here(
                    known_rec,
                    curr_node=curr_node,
                    curr_loc=curr_loc,
                    curr_block=curr_block,
                    eff_day=eff_day,
                    eff_min=eff_min,
                    eff_slot=eff_slot,
                    scen_key=scen_key,
                    sess_id=sess_id,
                    resolve_anchor_fn=resolve_anchor_schedule_nodes,
                    on_shift_fn=is_npc_on_active_shift,
                    sched_loc_fn=get_npc_scheduled_location,
                )

            if is_private_room and not (is_staged_here or has_appt_here or is_party_here):
                is_scheduled_here = False

            if not (is_staged_here or has_appt_here or is_party_here or is_scheduled_here):
                rej = {
                    "type": "arrive",
                    "npc": npc_name,
                    "reason": (
                        f"Known NPC '{npc_name}' is scheduled elsewhere without an active appointment here."
                        if known_rec is not None
                        else f"Unscheduled/unseeded NPC '{npc_name}' arrival rejected under closed-world cast closure."
                    ),
                }
                rejections.append(rej)
                logger.warning("[CastPlanner] Rejected cast event arrive: %s", rej)
                continue

            already_present = any(
                game_engine._get_npc_name(n).strip().lower() == npc_low for n in updated_present
            )
            if not already_present and narrative_text is not None and not ev.get("_contract_confirmed"):
                from game_engine.npcs.descriptor_presence import (
                    has_descriptor_physical_presence,
                    protagonist_role_tokens,
                    strip_quoted_dialogue,
                )

                narr_only = strip_quoted_dialogue(narrative_text).lower()
                named_in_prose = bool(re.search(rf"\b{re.escape(npc_low)}\b", narr_only)) or any(
                    len(tok) >= 3 and re.search(rf"\b{re.escape(tok)}\b", narr_only)
                    for tok in npc_low.split()[:1]
                )
                probe_entity: Dict[str, Any] = {"name": npc_name, **arrival_meta}
                if isinstance(known_rec, dict):
                    if known_rec.get("role") and not probe_entity.get("role"):
                        probe_entity["role"] = known_rec.get("role")
                    if known_rec.get("gender") and not probe_entity.get("gender"):
                        probe_entity["gender"] = known_rec.get("gender")
                grounded = named_in_prose or has_descriptor_physical_presence(
                    probe_entity,
                    narrative_text,
                    exclude_tokens=protagonist_role_tokens(party, session),
                )
                if not grounded:
                    rej = {
                        "type": "arrive",
                        "npc": npc_name,
                        "reason": f"New NPC '{npc_name}' is not physically present in the narration.",
                    }
                    rejections.append(rej)
                    logger.warning("[CastPlanner] Rejected ungrounded cast event arrive: %s", rej)
                    continue

            if not already_present:
                updated_present.append({"name": npc_name, "stage_role": "room_bystander", **arrival_meta})
                logger.info("[CastPlanner] Approved cast event arrive: '%s' (%s)", npc_name, reason)

        # ── EVENT: DEPART ────────────────────────────────────────────────────
        elif ev_type == "depart":
            resolved_depart = _resolve_present_npc_name(npc_name, updated_present, party_names) or npc_name
            dep_low = resolved_depart.lower()
            active_plan_partners = {
                str(p or "").strip().lower() for p in (plan.dialogue_partners or []) if str(p or "").strip()
            }
            stage_departed_low = {
                str(d or "").strip().lower() for d in (plan.departing_npcs or []) if str(d or "").strip()
            }
            from mechanics.intimacy.desire_room import is_session_in_desire_room

            _in_desire_cast = bool(is_session_in_desire_room(session) or str(curr_node or "").strip() == "room_desires")
            _is_desire_partner_cast = any(
                (
                    isinstance(pn, dict)
                    and str(pn.get("name") or "").strip().lower() == dep_low
                    and (
                        pn.get("is_desire_room_partner")
                        or str(pn.get("npc_id") or "").startswith("desire_")
                    )
                )
                for pn in updated_present
            )
            if _in_desire_cast or _is_desire_partner_cast:
                rej = {
                    "type": "depart",
                    "npc": npc_name,
                    "reason": f"Desire Room companion '{npc_name}' cannot depart the sealed room.",
                }
                rejections.append(rej)
                logger.warning("[CastPlanner] Rejected cast event depart in Room of Desires: %s", rej)
            elif npc_low in party_names or dep_low in party_names:
                rej = {
                    "type": "depart",
                    "npc": npc_name,
                    "reason": f"Party member '{npc_name}' cannot depart via ambient cast event.",
                }
                rejections.append(rej)
                logger.warning("[CastPlanner] Rejected cast event depart: %s", rej)
            elif npc_low in active_appt_npcs or dep_low in active_appt_npcs:
                rej = {
                    "type": "depart",
                    "npc": npc_name,
                    "reason": f"Appointment target '{npc_name}' cannot depart while meetup is active.",
                }
                rejections.append(rej)
                logger.warning("[CastPlanner] Rejected cast event depart: %s", rej)
            elif (
                not plan.has_exited_convo
                and (npc_low in active_plan_partners or dep_low in active_plan_partners)
                and dep_low not in stage_departed_low
                and npc_low not in stage_departed_low
            ):
                rej = {
                    "type": "depart",
                    "npc": npc_name,
                    "reason": f"Active dialogue partner '{npc_name}' cannot depart mid-conversation without player exit or scheduled departure.",
                }
                rejections.append(rej)
                logger.warning("[CastPlanner] Rejected unprompted cast event depart for active partner: %s", rej)
            else:
                if resolved_depart not in updated_departures:
                    updated_departures.append(resolved_depart)
                disengaged_at_turn[dep_low] = current_turn_index
                updated_present = [n for n in updated_present if game_engine._get_npc_name(n).strip().lower() != dep_low]
                updated_partners = [p for p in updated_partners if p.strip().lower() != dep_low]
                logger.info("[CastPlanner] Approved cast event depart: '%s' (%s)", resolved_depart, reason)

        # ── EVENT: ENGAGE (D16 Stealth Shield + Explicit Exit Block + 2-Turn Re-engage Cooldown) ───
        elif ev_type == "engage":
            if plan.has_exited_convo:
                rej = {
                    "type": "engage",
                    "npc": npc_name,
                    "reason": f"Player explicitly exited conversation this turn; '{npc_name}' cannot re-engage.",
                }
                rejections.append(rej)
                logger.warning("[CastPlanner] Rejected cast event engage on explicit dialogue exit: %s", rej)
                continue
            if plan.stealth_active:
                rej = {
                    "type": "engage",
                    "npc": npc_name,
                    "reason": f"Player is hidden in active stealth; '{npc_name}' cannot initiate conversation.",
                }
                rejections.append(rej)
                logger.warning("[CastPlanner] Rejected cast event engage under stealth: %s", rej)
                continue

            matched_name = _resolve_present_npc_name(npc_name, updated_present, party_names)
            if not matched_name:
                rej = {
                    "type": "engage",
                    "npc": npc_name,
                    "reason": f"NPC '{npc_name}' is not physically present in the room.",
                }
                rejections.append(rej)
                logger.warning("[CastPlanner] Rejected cast event engage: %s", rej)
                continue

            matched_low = matched_name.lower()
            matched_ent = next(
                (n for n in updated_present if isinstance(n, dict) and game_engine._get_npc_name(n).strip().lower() == matched_low),
                None,
            )
            if isinstance(matched_ent, dict) and matched_ent.get("is_anomalous_entity") and matched_ent.get("talkable") is False:
                rej = {
                    "type": "engage",
                    "npc": matched_name,
                    "reason": f"Anomalous entity '{matched_name}' is non-sapient/instinctual and cannot engage in verbal dialogue.",
                }
                rejections.append(rej)
                continue
            last_disengage = disengaged_at_turn.get(matched_low, disengaged_at_turn.get(npc_low, -999))
            if (current_turn_index - last_disengage) < 2:
                rej = {
                    "type": "engage",
                    "npc": matched_name,
                    "reason": f"Re-engage cooldown active for '{matched_name}' (ended conversation {current_turn_index - last_disengage} turns ago; requires 2 turns).",
                }
                rejections.append(rej)
                logger.warning("[CastPlanner] Rejected cast event engage: %s", rej)
            else:
                if matched_name not in updated_partners:
                    updated_partners.append(matched_name)
                logger.info("[CastPlanner] Approved cast event engage: '%s' (%s)", matched_name, reason)

    comp_lowers = {
        game_engine._get_npc_name(c).strip().lower()
        for c in (list(session.get("party_npcs") or []) + list(session.get("temporary_companions") or []))
        if game_engine._get_npc_name(c)
    }
    sync_npc_stage_roles_with_partners(
        updated_present,
        updated_partners,
        party_companion_lowers=comp_lowers,
    )

    partner_lowers = {p.strip().lower() for p in updated_partners}
    departing_lowers = {d.strip().lower() for d in updated_departures}
    updated_bystanders = [
        game_engine._get_npc_name(n).strip()
        for n in updated_present
        if game_engine._get_npc_name(n).strip().lower() not in partner_lowers
        and game_engine._get_npc_name(n).strip().lower() not in departing_lowers
    ]

    cast_state["disengaged_at_turn"] = disengaged_at_turn
    save_cast_state(session, cast_state, persist_db=persist_db)

    final_plan = CastPlan(
        present_npcs=updated_present,
        dialogue_partners=updated_partners,
        bystander_npcs=updated_bystanders,
        departing_npcs=updated_departures,
        rejections=rejections,
        has_exited_convo=plan.has_exited_convo,
        stealth_active=plan.stealth_active,
    )
    return final_plan, rejections
