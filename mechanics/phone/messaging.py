from __future__ import annotations
from typing import Any, List, Optional
import mechanics.phone
import json
import logging
import re
import time
import db
from content import scenario_data
log = logging.getLogger("hikayat.phone")
from game_engine.prompts.prompt_layout import build_side_channel_language_directive
from mechanics.system.skill_check import resolve_check, CheckResult
from mechanics.social.relationships.relationships_engine import clamp_score, is_contact_eligible
from mechanics.characters.rosters.origin_mode import is_child_player_profile
from mechanics.characters.rosters.roster_tags import is_child_record
from mechanics.system.input_sanitizer import fence_player_message
from mechanics.system.text_bounds import PLAYER_DM_MAX

from .branding import *

from .gossip_feed import *
from .social_graph import *

DM_REPLY_SCHEMA = """{
  "reply_text": "string, 1-3 sentences in natural texting style with casual tone/emojis",
  "affinity_delta": integer -5 to 6,
  "rendezvous_location": "string, optional meeting location name or empty string"
}"""

_CHILD_DM_INTIMATE_TAG_RE = re.compile(
    r"\[Attached\s+(?:Bonus\s+)?Intimate\s+(?:Photo|Video)\s*:[^\]]*\]",
    re.IGNORECASE,
)


from .dm_grounding import (
    get_dm_requirement,
    detect_custom_message_intent,
    is_child_dm_intent_blocked,
    is_meetup_reschedule_request,
    resolve_rendezvous_location,
    evaluate_dm_in_person_gate,
    build_meetup_candidates_and_hint,
    format_dm_history_for_prompt,
)
from .player_dm import generate_player_chat_message  # static-check: ignore[unused-import]
from .dm_outcomes import (
    handle_dm_composure_gate,
    handle_dm_over_limit,
    persist_dm_media_items_and_milestone,
    record_successful_dm_drive_prime,
)

from .media_captions import (
    generate_npc_photo_caption,
)

def build_dm_epistemic_context(
    session_id: int,
    actor_keys: list[str],
    *,
    sibling_key: str = "",
) -> dict[str, Any]:
    """
    B12 / D-5: Computes holder-filtered epistemic context for 1-on-1 or group DMs.
    - 1-on-1 DM: returns facts held by that NPC (confidence, containment_state, summary).
    - Group DM (2+ actor_keys): returns ONLY facts held by EVERY participant in the group.
    - Sibling romance gate: returns `sibling_romance_known=True` ONLY if a public non-secret
      romantic `social_tie` exists with the sibling OR the recipient holds an `epistemic_knowledge`
      row revealing it (never inferred raw from `contacts.track`).
    """
    sid = int(session_id or 0)
    norm_actors = [
        str(a or "").strip().lower().replace(" ", "_")
        for a in (actor_keys or [])
        if str(a or "").strip()
    ]
    sib_k = str(sibling_key or "").strip().lower().replace(" ", "_")
    if not sid or not norm_actors:
        return {"known_facts": [], "sibling_romance_known": False, "prompt_block": ""}

    matrix = db.preload_epistemic_matrix(sid, actor_keys=norm_actors)
    facts_by_key = matrix.get("facts_by_key") or {}
    by_holder = matrix.get("by_holder") or {}
    holder_maps: dict[str, dict[str, dict[str, Any]]] = {
        ak: {
            str(kr.get("fact_key") or ""): kr
            for kr in (by_holder.get(ak) or [])
            if isinstance(kr, dict) and kr.get("fact_key")
        }
        for ak in norm_actors
    }

    shared_keys: set[str] | None = None
    for ak in norm_actors:
        held = set(holder_maps.get(ak, {}).keys())
        shared_keys = held if shared_keys is None else (shared_keys & held)
    shared_keys = shared_keys or set()

    known_facts: list[dict[str, Any]] = []
    for fkey in sorted(shared_keys):
        fact = facts_by_key.get(fkey) or {}
        if str(fact.get("status") or "active").lower() in ("wiped", "decayed"):
            continue
        # For group DMs use lowest common knowledge confidence; for solo DM use the NPC row
        holder_rows = [holder_maps.get(ak, {}).get(fkey) or {} for ak in norm_actors]
        if any(str(hr.get("containment_state") or "") in ("wiped", "incapacitated") for hr in holder_rows):
            continue
        known_facts.append({
            "fact_key": fkey,
            "category": fact.get("category") or "",
            "summary": fact.get("summary") or fkey,
            "confidence": holder_rows[0].get("confidence") or "rumor",
            "containment_state": holder_rows[0].get("containment_state") or "active",
            "subject_actor_key": fact.get("subject_actor_key") or "",
            "culprit_actor_key": fact.get("culprit_actor_key") or "",
        })

    sibling_romance_known = False
    if sib_k:
        try:
            from mechanics.social.relationships import relationship_graph as rg
            sib_ties = rg.get_ties(sid, sib_k) or []
            for t in sib_ties:
                if str(t.get("status") or "active").lower() != "active":
                    continue
                if int(t.get("is_secret") or 0) == 1:
                    continue
                ttype = str(t.get("tie_type") or "").strip().lower()
                if ttype not in (
                    rg.TIETYPE_DATING,
                    rg.TIETYPE_ENGAGED,
                    rg.TIETYPE_MARRIED,
                    "dating",
                    "engaged",
                    "married",
                ):
                    continue
                pa = str(t.get("person_a_key") or "").strip().lower()
                pb = str(t.get("person_b_key") or "").strip().lower()
                if rg.is_player_person_key(pa) or rg.is_player_person_key(pb):
                    sibling_romance_known = True
                    break
        except Exception:
            pass

        if not sibling_romance_known:
            for kf in known_facts:
                blob = f"{kf.get('fact_key')} {kf.get('category')} {kf.get('summary')}".lower()
                subj = str(kf.get("subject_actor_key") or "").lower()
                culp = str(kf.get("culprit_actor_key") or "").lower()
                if (sib_k in (subj, culp) or sib_k in blob) and any(
                    tok in blob for tok in ("romanc", "dat", "affair", "lover", "kiss", "confess", "crush", "couple")
                ):
                    sibling_romance_known = True
                    break

    prompt_lines: list[str] = []
    if known_facts:
        prompt_lines.append("- EPISTEMIC KNOWLEDGE (Things YOU personally know / heard):")
        for kf in known_facts[:4]:
            c_state = str(kf.get("containment_state") or "active")
            state_note = " (you promised to stay quiet)" if c_state in ("hushed", "co_conspirator") else ""
            prompt_lines.append(f"  * [{kf['confidence']}] {kf['summary']}{state_note}")
    prompt_lines.append("- EPISTEMIC BOUNDARY: Never mention, confront, or hint at off-screen events or romances that are NOT listed in your knowledge above or in conversation history.")
    return {
        "known_facts": known_facts,
        "sibling_romance_known": sibling_romance_known,
        "prompt_block": "\n".join(prompt_lines) + "\n",
    }


def send_hospital_checkin_dm(
    session_id: int,
    companion_name: str,
    *,
    scenario_key: str,
    location: str,
    npc_id: str = "",
    language: str = "en",
    persist_db: bool = True,
) -> dict[str, Any]:
    """Queue a deterministic, zero-LLM hospital check-in DM in phone-enabled scenarios only."""
    if not scenario_has_smartphone(scenario_key):
        return {"sent": False, "reason": "no_phone_scenario"}
    clean_name = str(companion_name or "").strip()
    if not clean_name:
        return {"sent": False, "reason": "missing_companion"}
    clean_id = str(npc_id or clean_name).strip().lower().replace(" ", "_")
    clean_loc = str(location or "triage").strip() or "triage"
    from localization import get_combat_bridge_label

    body = get_combat_bridge_label("dm.hospital_checkin", language, location=clean_loc)
    if not persist_db or int(session_id or 0) <= 0:
        return {
            "sent": False,
            "dry_run": True,
            "sender_npc_id": clean_id,
            "sender_name": clean_name,
            "message": body,
        }
    sid = int(session_id)
    recent = db.get_phone_messages(sid, clean_id, limit=4) or []
    if recent and str(recent[-1].get("message") or "").strip() == body:
        return {
            "sent": False,
            "duplicate": True,
            "sender_npc_id": clean_id,
            "sender_name": clean_name,
            "message": body,
        }
    msg_id = db.save_phone_message(sid, clean_id, sender="npc", message=body, intent="check_in")
    return {
        "sent": True,
        "message_id": msg_id,
        "sender_npc_id": clean_id,
        "sender_name": clean_name,
        "message": body,
    }


def enqueue_autonomy_hangout_ping(session_id: int, ping: dict) -> bool:
    """
    D10: Queues an autonomous DM hangout invite or local gossip text when the scenario supports smartphones,
    enforcing at most 1 autonomous invite DM queued per NPC session streak without spam.
    """
    sid = int(session_id or 0)
    if not sid or not isinstance(ping, dict):
        return False
    sess = db.get_session(sid) or {}
    scen_key = str(sess.get("scenario") or "fantasy").strip().lower()
    if not scenario_has_smartphone(scen_key):
        return False
    sender_id = str(ping.get("sender_key") or "").strip().lower().replace(" ", "_")
    summary = str(ping.get("summary") or "").strip()
    if not sender_id or not summary:
        return False
    recent = db.get_phone_messages(sid, sender_id, limit=4) or []
    if recent and str(recent[-1].get("message") or "").strip() == summary:
        return False
    db.save_phone_message(sid, sender_id, sender="npc", message=summary, intent="meetup" if ping.get("kind") == "hangout_invite" else "chat")
    return True


async def generate_contact_dm_reply(
    session: dict,
    contact: dict,
    player_char: dict,
    user_message: str,
    intent: str = "chat",
    *,
    group_participants: Optional[List[dict]] = None,
) -> dict:
    """Generates an in-character text message reply from an NPC contact resolved via skill check and fast LLM."""
    session_id = session["id"]
    contact_name = contact.get("name", "Contact")
    npc_id = contact.get("npc_id") or contact_name.lower().replace(" ", "_")
    score = int(contact.get("relationship_score", 0) or 0)
    track = contact.get("track", "platonic")
    is_romantic = track.lower() == "romantic"
    scen_key = session.get("scenario", "fantasy")
    is_child_contact = is_child_record(contact, scen_key=scen_key)
    is_child_restricted = bool(is_child_contact or is_child_player_profile(session, player_char))
    from mechanics.social.relationships import relationship_graph as _msg_rg
    _msg_p_key = _msg_rg.canonical_person_key(npc_id or contact_name)
    _msg_kin_rel = _msg_rg.get_kinship_relation(session_id, "player", _msg_p_key) if session_id else ""
    _msg_parent_blocked = _msg_kin_rel in ("parent_child", "extended")
    _msg_platonic_sib = (
        _msg_kin_rel == "sibling"
        and str(track).lower() != "romantic"
    )
    if is_child_restricted or _msg_parent_blocked or _msg_platonic_sib:
        track = "platonic"
        is_romantic = False
        if is_child_dm_intent_blocked(intent):
            intent = "chat"
    branding = get_phone_branding(scen_key)

    basic = contact.get("basic_info", {})
    role = basic.get("role") or basic.get("occupation") or "Contact"
    traits_list = contact.get("unlocked_traits") or basic.get("traits") or ["Observant"]
    traits = ", ".join(traits_list)
    current_loc = session.get("current_location", "Local Area")

    msg_lower = (user_message or "").lower()
    is_intimate = False if is_child_restricted else any(k in msg_lower for k in ["intimate", "spicy", "nsfw", "nude", "nudes", "naked", "sexy", "lewd", "lingerie", "boudoir", "underwear", "undies"])
    is_video = any(k in msg_lower for k in ["video", "vid", "clip", "recording", "footage", "film"])
    is_photo = any(k in msg_lower for k in ["photo", "pic", "picture", "selfie", "snapshot", "image", "look like"])

    # Invariant 7: Apology mitigation recovery for missed appointments
    clean_npc_id = npc_id.strip().lower().replace(" ", "_")
    social_npc_key = contact_name if contact.get("name") else clean_npc_id
    apology_kws = ["sorry", "apologize", "forgive", "couldn't make it", "could not make it", "held up", "emergency", "didn't show", "flaked"]
    if any(k in msg_lower for k in apology_kws):
        try:
            from mechanics.system.commitments_engine import apply_apology_recovery
            apply_apology_recovery(session_id, clean_npc_id, excuse_text=user_message)
        except Exception:
            pass

    def _load_dm_limits_and_ping():
        with db.ReadUnitOfWork():
            p_appts = [a for a in db.get_phone_appointments(session_id, status="pending") if a.get("npc_id") == clean_npc_id]
            ex_appt = p_appts[0] if p_appts else None
            c_day, c_min, _ = db.get_session_time(session_id)
            d_limits = db.get_phone_daily_limits(session_id, npc_id, c_day)
            sess_row = db.get_session(session_id) or {}
            loaded_pchar: dict[str, Any] = {}
            _pchar_cid = int(sess_row.get("character_id") or (player_char or {}).get("id") or 0)
            if not is_child_restricted and _pchar_cid:
                _p_app = (player_char or {}).get("appearance")
                _has_p_age = bool(
                    (player_char or {}).get("age_group")
                    or (isinstance(_p_app, dict) and _p_app.get("age_group"))
                    or (isinstance((player_char or {}).get("appearance_json"), str) and "age_group" in (player_char or {})["appearance_json"])
                )
                if not _has_p_age:
                    _db_pc = db.get_character_by_id(_pchar_cid)
                    if isinstance(_db_pc, dict):
                        loaded_pchar = _db_pc
            eff_soc_key = social_npc_key
            comp_row = db.get_npc_social_composure(session_id, eff_soc_key)
            if comp_row is None and db.canon_social_npc_id(eff_soc_key) != db.canon_social_npc_id(clean_npc_id):
                alt_comp = db.get_npc_social_composure(session_id, clean_npc_id)
                if alt_comp is not None:
                    comp_row = alt_comp
                    eff_soc_key = clean_npc_id

            ping = basic.get("pending_hangout_ping") if isinstance(basic, dict) else None
            if not isinstance(ping, dict) or not ping:
                try:
                    _roster_ping_row = db.get_world_roster_npc(session_id, clean_npc_id or npc_id)
                    if isinstance(_roster_ping_row, dict):
                        _roster_bi = _roster_ping_row.get("basic_info") or {}
                        if isinstance(_roster_bi, dict) and isinstance(_roster_bi.get("pending_hangout_ping"), dict):
                            ping = _roster_bi.get("pending_hangout_ping")
                except Exception:
                    ping = None
            try:
                dm_facs = db.get_factions(session_id) or []
            except Exception:
                dm_facs = []
        return p_appts, ex_appt, c_day, c_min, d_limits, ping, dm_facs, sess_row, eff_soc_key, comp_row, loaded_pchar

    # Check if there is an active pending appointment, time/limits, composure, and hangout ping with this contact
    pending_appts, existing_appointment, current_day, current_minute, daily_limits, active_ping, _dm_factions, _dm_sess_row, social_npc_key, _dm_raw_comp, _loaded_pchar = await db.adb(_load_dm_limits_and_ping)
    _dm_merged_session = {**_dm_sess_row, **session}
    _eff_player_char = player_char if (isinstance(player_char, dict) and player_char) else _loaded_pchar
    is_child_restricted = bool(
        is_child_restricted
        or is_child_player_profile(_dm_merged_session, _eff_player_char)
        or (_loaded_pchar and is_child_player_profile(_dm_merged_session, _loaded_pchar))
    )
    if is_child_restricted:
        track = "platonic"
        is_romantic = False
        is_intimate = False
        if is_child_dm_intent_blocked(intent):
            intent = "chat"
    if isinstance(active_ping, dict) and active_ping.get("expires_day") is not None:
        try:
            if int(current_day) > int(active_ping["expires_day"]):
                active_ping = None
        except Exception:
            pass
    _norm_msg_words = "".join(ch if (ch.isalnum() or ch == "'") else " " for ch in msg_lower).split()
    _norm_msg_set = set(_norm_msg_words)
    _norm_msg_joined = " ".join(_norm_msg_words)
    _norm_msg_plain = _norm_msg_joined.replace("'", "")
    _is_ping_refusal = bool(
        (_norm_msg_set & {"no", "busy", "can't", "cant", "pass"})
        or any(ph in _norm_msg_plain for ph in ("not now", "rain check", "maybe later"))
    )
    _is_ping_affirm = bool(
        intent == "meetup"
        or (_norm_msg_set & {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "alright", "omw"})
        or any(
            ph in _norm_msg_plain
            for ph in (
                "sounds good", "on my way", "be right there", "lets hang",
                "hang out", "im in", "see you", "meet you", "count me in",
            )
        )
    )
    _has_active_ping = isinstance(active_ping, dict) and bool(active_ping)
    is_autonomy_ping_reply = bool(_has_active_ping and _is_ping_affirm and not _is_ping_refusal)
    is_autonomy_ping_decline = bool(_has_active_ping and _is_ping_refusal)
    if is_autonomy_ping_reply:
        intent = "meetup"

    # Auto-classify intent for custom or generic chat messages
    if intent in ("custom", "chat"):
        if is_meetup_reschedule_request(user_message):
            intent = "meetup"
        else:
            detected = detect_custom_message_intent(user_message)
            if detected != "custom":
                # If an appointment is ALREADY pending and detected intent is "meetup",
                # do not convert custom chat into a new meetup unless player explicitly asks to reschedule/change location!
                if detected == "meetup" and existing_appointment:
                    if not is_meetup_reschedule_request(user_message):
                        detected = "custom"
                if detected != "custom":
                    intent = detected

    if is_child_restricted and is_child_dm_intent_blocked(intent):
        intent = "chat"

    def _get_intent_category(intnt: str) -> str | None:
        if intnt == "flirt":
            return "flirt"
        if intnt == "meetup":
            return "meetup"
        if intnt in ("photo", "video", "photo_ask", "photo_send", "send_photo", "ask_photo"):
            return "photo"
        if intnt in ("nsfw_photo", "nsfw_video", "spicy_ask", "spicy_send", "send_spicy", "ask_spicy", "nsfw_send"):
            return "spicy"
        if intnt in ("intel_rumor", "intel", "rumor"):
            return "rumor"
        if intnt in ("chat", "custom"):
            return "chat"
        return None

    intent_category = _get_intent_category(intent)
    is_reschedule_request = is_meetup_reschedule_request(user_message)

    # Unified Social Energy profile, composure pre-check & custom-action parity (Spec §7.2)
    from content.scenario_data import is_nsfw_scenario as _is_nsfw_dm_gate
    from mechanics.social.conversation import pacing as _soc_pacing
    from mechanics.social.conversation.deck import extract_romantic_pacing_context as _extract_dm_pace_ctx
    from mechanics.social.conversation.social_profile import (
        classify_custom_social_action as _classify_dm_social,
        resolve_npc_social_profile as _resolve_dm_profile,
    )

    _dm_is_nsfw = False if is_child_restricted else bool(_is_nsfw_dm_gate(scen_key))
    dm_npc_profile = _resolve_dm_profile(
        contact,
        session=_dm_merged_session,
        is_nsfw=_dm_is_nsfw,
        allows_flirt=(not is_child_restricted),
        current_minute=current_minute,
    )
    from mechanics.attributes import evaluate_attribute_passives
    from mechanics.combat.attributes import compute_effective_special_modifiers

    _dm_p_eq = [
        dict(v) for v in (
            (await db.adb(db.get_equipment, int(player_char["user_id"]), char=player_char, session_id=session_id) or {})
            if player_char.get("user_id")
            else {}
        ).values()
        if isinstance(v, dict)
    ]
    _dm_p_spec = compute_effective_special_modifiers(player_char, _dm_p_eq)
    _dm_p_eff = _dm_p_spec.get("effective") or {}
    _dm_p_base = player_char.get("_base_stats") if isinstance(player_char.get("_base_stats"), dict) else (_dm_p_spec.get("base") or {})
    _dm_p_nc = evaluate_attribute_passives(_dm_p_eff, _dm_p_base, actor_role="player", is_non_combat=True).get("non_combat_mods") or {}
    dm_pre_comp = await db.adb(
        lambda: _soc_pacing.sync_and_get_composure(
            session_id,
            social_npc_key,
            current_day=current_day,
            current_minute=current_minute,
            scenario=scen_key,
            max_composure=dm_npc_profile.max_social_energy,
            social_energy_bonus=int(_dm_p_nc.get("social_energy_bonus", 0) or 0),
            relationship_score=score,
            persist_db=False,
        )
    )
    dm_pre_state = str(dm_pre_comp.get("composure_state") or "composed").strip().lower()
    dm_pre_clear_air = bool(int(dm_pre_comp.get("clear_the_air_required") or 0) == 1)
    dm_pre_energy = int(
        dm_pre_comp.get("current_composure")
        if dm_pre_comp.get("current_composure") is not None
        else dm_npc_profile.max_social_energy
    )
    dm_pre_vibe_tier = str(dm_pre_comp.get("vibe_tier") or "casual").strip().lower()
    dm_cls = _classify_dm_social(
        user_message,
        is_nsfw=_dm_is_nsfw,
        allows_flirt=(not is_child_restricted),
        npc_profile=dm_npc_profile,
        scenario=scen_key,
    )
    dm_pace_ctx = _extract_dm_pace_ctx(
        _dm_merged_session,
        contact_name,
        composure_row=dm_pre_comp,
        contact_obj=contact,
    )
    is_spicy_warm_continuity = bool(
        (not is_child_restricted)
        and intent_category == "spicy"
        and dm_pace_ctx.get("stage") in ("S1", "S2")
        and dm_pre_vibe_tier in ("warm", "clicking")
    )
    is_rude_or_unwanted_lewd = bool(
        dm_cls.get("is_hostile_or_pushy")
        or (
            (not is_child_restricted)
            and (intent_category == "spicy" or dm_cls.get("social_category") == "lewd")
            and not is_spicy_warm_continuity
            and dm_pre_vibe_tier not in ("warm", "clicking")
        )
    )
    _speaker_gender = str(contact.get("gender") or basic.get("gender") or "")

    # Lockout / Clear-the-Air check takes priority over daily caps and warm wrap-up
    if dm_pre_clear_air or dm_pre_state in ("walked_away", "cold_shoulder"):
        return await handle_dm_composure_gate(
            gate_reason="clear_the_air",
            session=_dm_merged_session,
            speaker_gender=_speaker_gender,
            session_id=session_id,
            npc_id=npc_id,
            contact_name=contact_name,
            role=role,
            traits=traits,
            score=score,
            track=track,
            is_romantic=is_romantic,
            scen_key=scen_key,
            intent=intent,
            daily_limits=daily_limits,
            player_char=_eff_player_char,
            user_message=user_message,
            comp_state=dm_pre_comp,
            is_child_contact=is_child_restricted,
        )
    if intent_category == "meetup" and score <= -50:
        return await handle_dm_composure_gate(
            gate_reason="hostile_meetup",
            session=_dm_merged_session,
            speaker_gender=_speaker_gender,
            session_id=session_id,
            npc_id=npc_id,
            contact_name=contact_name,
            role=role,
            traits=traits,
            score=score,
            track=track,
            is_romantic=is_romantic,
            scen_key=scen_key,
            intent=intent,
            daily_limits=daily_limits,
            player_char=_eff_player_char,
            user_message=user_message,
            comp_state=dm_pre_comp,
            is_child_contact=is_child_restricted,
        )

    # Check daily hard caps for spam-sensitive intents only (chat & flirt use unified Social Energy)
    is_over_limit = False
    if intent_category == "meetup":
        if is_autonomy_ping_reply:
            pass
        elif existing_appointment:
            if is_reschedule_request and daily_limits["meetup"].get("relocations_used", 0) >= 2:
                is_over_limit = True
        elif daily_limits["meetup"]["status"] == "failed":
            is_over_limit = True
        elif daily_limits["meetup"]["used"] >= 1:
            is_over_limit = True
    elif intent_category == "photo":
        if daily_limits["photo"]["used"] >= 3:
            is_over_limit = True
    elif intent_category == "spicy":
        if daily_limits["spicy"]["used"] >= 3:
            is_over_limit = True
    elif intent_category == "rumor":
        if daily_limits["rumor"]["used"] >= 1:
            is_over_limit = True

    # Handle Over-Limit Attempts: In-character refusal with escalating badgering penalty
    if is_over_limit:
        return await handle_dm_over_limit(
            session=_dm_merged_session,
            speaker_gender=_speaker_gender,
            session_id=session_id,
            npc_id=npc_id,
            contact_name=contact_name,
            role=role,
            traits=traits,
            score=score,
            track=track,
            is_romantic=is_romantic,
            scen_key=scen_key,
            intent=intent,
            intent_category=intent_category,
            daily_limits=daily_limits,
            existing_appointment=existing_appointment,
            player_char=_eff_player_char,
            user_message=user_message,
            current_day=current_day,
            is_child_contact=is_child_restricted,
        )

    # Warm Wrap-Up at 0 Social Energy: bypass for meetup and S1/S2 warm/clicking spicy continuity
    if dm_pre_state == "warm_wrapup" and dm_pre_energy <= 0 and intent_category != "meetup" and not is_spicy_warm_continuity:
        if is_rude_or_unwanted_lewd:
            return await handle_dm_over_limit(
                session=_dm_merged_session,
                speaker_gender=_speaker_gender,
                session_id=session_id,
                npc_id=npc_id,
                contact_name=contact_name,
                role=role,
                traits=traits,
                score=score,
                track=track,
                is_romantic=is_romantic,
                scen_key=scen_key,
                intent=intent,
                intent_category=(intent_category or "chat"),
                daily_limits=daily_limits,
                existing_appointment=existing_appointment,
                player_char=_eff_player_char,
                user_message=user_message,
                current_day=current_day,
                is_child_contact=is_child_restricted,
                force_penalty=True,
            )
        if is_autonomy_ping_decline:
            try:
                await db.adb(
                    db.apply_world_roster_autonomy_mutations,
                    session_id,
                    [{"npc_id": clean_npc_id or npc_id, "clear_pending_hangout_ping": True}],
                    turn_number=max(1, len((session or {}).get("history") or [])),
                )
            except Exception as _ping_clr_err:
                log.warning(f"[phone] Failed to clear pending_hangout_ping for {npc_id}: {_ping_clr_err}")
        return await handle_dm_composure_gate(
            gate_reason="warm_wrapup",
            session=_dm_merged_session,
            speaker_gender=_speaker_gender,
            session_id=session_id,
            npc_id=npc_id,
            contact_name=contact_name,
            role=role,
            traits=traits,
            score=score,
            track=track,
            is_romantic=is_romantic,
            scen_key=scen_key,
            intent=intent,
            daily_limits=daily_limits,
            player_char=_eff_player_char,
            user_message=user_message,
            comp_state=dm_pre_comp,
            is_child_contact=is_child_restricted,
        )

    # Determine stat to check using effective attributes (gear + status effects + breakpoints)
    from mechanics.attributes import evaluate_attribute_passives
    from mechanics.combat.attributes import compute_effective_special_modifiers

    _dm_eq_items: list[dict] = []
    if player_char.get("user_id"):
        try:
            _dm_eq_map = await db.adb(db.get_equipment, int(player_char["user_id"]), char=player_char, session_id=session_id) or {}
            _dm_eq_items = [dict(v) for v in _dm_eq_map.values() if isinstance(v, dict)]
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            _dm_eq_items = []
    _dm_spec = compute_effective_special_modifiers(player_char, _dm_eq_items)
    _dm_eff = _dm_spec.get("effective") or {}
    _dm_base = player_char.get("_base_stats") if isinstance(player_char.get("_base_stats"), dict) else (_dm_spec.get("base") or {})
    _dm_passives = evaluate_attribute_passives(_dm_eff, _dm_base, actor_role="player", is_non_combat=True)
    _dm_edges = _dm_passives.get("check_edges") or {}
    _dm_nc_mods = _dm_passives.get("non_combat_mods") or {}
    cha_val = max(1, int(_dm_eff.get("CHA", player_char.get("cha", 1)) or 1))
    per_val = max(1, int(_dm_eff.get("PER", player_char.get("per_", player_char.get("per", 1))) or 1))
    int_val = max(1, int(_dm_eff.get("INT", player_char.get("int_", player_char.get("int", 1))) or 1))
    dm_luk_val = max(1, int(_dm_eff.get("LUK", player_char.get("luk", 1)) or 1))

    if intent in ("intel_rumor", "intel", "rumor"):
        best_val = max(cha_val, per_val, int_val)
        if best_val == cha_val:
            stat_name = "CHA"
            stat_val = cha_val
        elif best_val == per_val:
            stat_name = "PER"
            stat_val = per_val
        else:
            stat_name = "INT"
            stat_val = int_val
    else:
        stat_name = "CHA"
        stat_val = cha_val

    app_data = contact.get("appearance", {})
    if not isinstance(app_data, dict):
        app_data = {}
    if is_child_restricted:
        erotic_open = ""
        bra_str = ""
        und_str = ""
        intimate_dem = ""
        intimate_dyn = ""
    else:
        erotic_open = app_data.get("erotic_openness") or app_data.get("openness") or "moderate"
        under_data = app_data.get("undergarments") or {}
        if isinstance(under_data, str):
            under_data = {"underwear": under_data}
        bra_str = str(under_data.get("bra") or app_data.get("bra") or "").strip()
        und_str = str(under_data.get("underwear") or app_data.get("underwear") or "").strip()
        intimate_dem = app_data.get("intimate_demeanor") or ""
        intimate_dyn = app_data.get("intimate_dynamic") or ""

    flirt_attempt_num = (daily_limits["flirt"]["used"] + 1) if intent_category == "flirt" else 1
    flirt_prev_succeeded = (daily_limits["flirt"].get("last_outcome") in ("success", "crit_success")) if intent_category == "flirt" else False
    relocation_num = (daily_limits["meetup"].get("relocations_used", 0) + 1) if (intent_category == "meetup" and is_reschedule_request) else 0
    is_player_sending = False if is_child_restricted else intent in ("photo_send", "send_photo", "spicy_send", "send_spicy", "nsfw_send")
    if intent in ("photo_send", "send_photo"):
        is_player_sending = True

    from mechanics.intimacy import (
        compute_with_you_comfort,
        format_openness_prompt_directive,
        get_erotic_openness_label,
        normalize_openness_tier,
        resolve_openness_contrast,
    )

    if is_child_restricted:
        op_tier = "prude"
        is_prude = True
        is_shameless = False
        is_bold = False
    else:
        op_tier = normalize_openness_tier(erotic_open or "moderate")
        is_prude = op_tier == "prude"
        is_shameless = op_tier == "shameless"
        is_bold = op_tier == "bold"
    dm_shared_cnt = 0 if is_child_restricted else len(contact.get("gameplay_intimate_events") or [])
    dm_is_hostile = str(contact.get("disposition") or "").strip().lower() == "hostile"
    dm_ic_exp = "" if is_child_restricted else str(app_data.get("intercourse_experience") or app_data.get("predetermined_intercourse") or "").strip().lower()
    _dm_pre_comfort = compute_with_you_comfort(
        op_tier,
        relationship_score=score,
        relationship_track=track,
        shared_intimate_count=dm_shared_cnt,
        is_hostile=dm_is_hostile,
        for_dm_or_inquiry=True,
    )
    dm_contrast = resolve_openness_contrast(
        op_tier,
        intimate_dem,
        intimate_dyn,
        intercourse_experience=dm_ic_exp,
        shared_intimate_count=dm_shared_cnt,
        comfort_stage=_dm_pre_comfort["stage"],
    )
    dm_comfort = compute_with_you_comfort(
        op_tier,
        relationship_score=score,
        relationship_track=track,
        shared_intimate_count=dm_shared_cnt,
        is_hostile=dm_is_hostile,
        for_dm_or_inquiry=True,
        contrast_archetype=dm_contrast["archetype"],
        bluff_crack_active=dm_contrast["bluff_crack_active"],
    )

    # NSFW DM Synergies: Praise kink, Dirty talk, Lingerie & Turn-Offs
    dm_pref_dc_mod = 0
    dm_pref_aff_mod = 0
    dm_pref_prompt_hints: list[str] = []
    dm_triggered_discoveries: list[dict[str, str]] = []
    if (not is_child_restricted) and scenario_has_smartphone(scen_key) and (app_data.get("intimate_preferences") or app_data.get("fetishes") or app_data.get("desires_and_kinks") or app_data.get("turn_offs")):
        from content.scenario_data import is_nsfw_scenario as _is_nsfw_dm
        if _is_nsfw_dm(scen_key):
            from mechanics.intimacy import is_turn_off_triggered, match_desires_and_kinks
            dm_desires_raw = app_data.get("desires_and_kinks") or app_data.get("turn_ons") or ""
            dm_fetish_raw = str(app_data.get("fetishes") or "")
            dm_to_raw = str(app_data.get("turn_offs") or "")
            dm_kink_l = dm_fetish_raw.lower()
            _dm_d_hits, _dm_k_hits = match_desires_and_kinks(user_message, dm_desires_raw, dm_fetish_raw)

            if "praise" in dm_kink_l and any(
                w in msg_lower for w in ("proud", "amazing", "perfect", "good girl", "good boy", "so well", "gorgeous", "wonderful", "beautiful", "handsome")
            ):
                dm_pref_dc_mod -= 1
                dm_pref_aff_mod += 1
                dm_pref_prompt_hints.append("- PREFERENCE SYNERGY (Praise Kink): Your partner's heartfelt praise flushes your cheeks cleanly; react with heightened warmth and validation.")
                dm_triggered_discoveries.append({"fact_category": "kink", "fact_key": f"kink:{dm_fetish_raw.lower()}", "fact_value": dm_fetish_raw})

            if ("dirty talk" in dm_kink_l or "audio" in dm_kink_l) and intent in ("flirt", "nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy", "spicy_send"):
                dm_pref_dc_mod -= 1
                dm_pref_aff_mod += 1
                dm_pref_prompt_hints.append("- PREFERENCE SYNERGY (Audio / Dirty Talk): Explicit, provocative phrasing excites you deeply; lean into verbal intensity.")
                dm_triggered_discoveries.append({"fact_category": "kink", "fact_key": f"kink:{dm_fetish_raw.lower()}", "fact_value": dm_fetish_raw})

            if ("lingerie" in dm_kink_l or "silk costume" in dm_kink_l) and (
                intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy")
                or any(w in msg_lower for w in ("lingerie", "silk", "lace", "bra", "panties", "underwear", "stockings"))
            ):
                dm_pref_dc_mod -= 1
                dm_pref_aff_mod += 1
                dm_pref_prompt_hints.append("- PREFERENCE SYNERGY (Lingerie & Silk): Mentioning lingerie or intimate attire excites your imagination noticeably.")
                dm_triggered_discoveries.append({"fact_category": "kink", "fact_key": f"kink:{dm_fetish_raw.lower()}", "fact_value": dm_fetish_raw})

            for _d_hit in _dm_d_hits[:1]:
                dm_triggered_discoveries.append({"fact_category": "desire", "fact_key": f"desire:{_d_hit.lower()}", "fact_value": _d_hit})
            for _k_hit in _dm_k_hits[:1]:
                dm_triggered_discoveries.append({"fact_category": "kink", "fact_key": f"kink:{_k_hit.lower()}", "fact_value": _k_hit})

            if dm_to_raw and dm_to_raw.lower() not in ("none", "unknown") and is_turn_off_triggered(user_message, dm_to_raw, str(app_data.get("act_likes") or "")):
                dm_pref_dc_mod += 3
                dm_pref_aff_mod -= 2
                dm_pref_prompt_hints.append(f"- TURN-OFF TRIGGERED ({dm_to_raw}): The player's message struck one of your strong aversions; recoil visibly and push back.")
                first_to = [x.strip() for x in dm_to_raw.split(",") if x.strip()][0]
                dm_triggered_discoveries.append({"fact_category": "turn_off", "fact_key": f"turn_off:{first_to.lower()}", "fact_value": first_to})

    from mechanics.attributes import compute_opposed_edge_hint, compute_opposed_social_target
    from mechanics.social.conversation.deck import compute_consumable_social_modifiers
    from mechanics.social.conversation.social_profile import (
        compute_vibe_leverage_shift,
        resolve_npc_intrinsic_profile_safe,
        resolve_npc_social_profile,
    )

    legacy_dm_req = get_dm_requirement(
        score,
        intent,
        track=track,
        openness=erotic_open,
        traits=traits_list,
        attempt_num=flirt_attempt_num,
        prev_succeeded=flirt_prev_succeeded,
        relocation_num=relocation_num,
        is_player_sending=is_player_sending,
        shared_intimate_count=dm_shared_cnt,
        is_hostile=dm_is_hostile,
    ) + dm_pref_dc_mod
    if intent == "flirt":
        dm_opp_cat = "flirty"
        dm_is_warm_flirt = bool(score >= 50 or str(track or "").strip().lower() == "romantic")
        dm_baseline = 5 if dm_is_warm_flirt else 7
    elif intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy", "spicy_send", "send_spicy", "nsfw_send"):
        dm_opp_cat = "lewd"
        dm_is_warm_flirt = bool(score >= 50 or str(track or "").strip().lower() == "romantic")
        dm_baseline = 8
    elif intent in ("intel_rumor", "intel", "rumor", "photo", "video", "photo_ask"):
        dm_opp_cat = "deep"
        dm_is_warm_flirt = False
        dm_baseline = 6
    elif intent == "meetup":
        dm_opp_cat = "friendly"
        dm_is_warm_flirt = False
        dm_baseline = 7
    else:
        dm_opp_cat = "friendly"
        dm_is_warm_flirt = False
        dm_baseline = 5

    def _load_dm_intrinsic() -> dict:
        if session_id:
            try:
                p = db.resolve_npc_intrinsic_profile(session_id, contact, scenario=scen_key, persist=False)
                if isinstance(p, dict) and isinstance(p.get("stats"), dict):
                    return p
            except Exception:
                pass
        return resolve_npc_intrinsic_profile_safe(contact, session=session, scenario=scen_key)

    dm_intr_prof = await db.adb(_load_dm_intrinsic)
    dm_cons_mods = compute_consumable_social_modifiers(
        player_char.get("status_effects"),
        contact.get("status_effects"),
        dm_opp_cat,
        is_guarded_prude=bool(is_prude and dm_comfort["stage"] == "guarded"),
    )
    dm_soc_prof = resolve_npc_social_profile(
        contact,
        session=session,
        is_nsfw=bool(scenario_data.is_nsfw_scenario(scen_key)),
        allows_flirt=not is_child_restricted,
        player_status_effects=player_char.get("status_effects"),
    )
    dm_vibe_lev = compute_vibe_leverage_shift(dm_soc_prof, consumable_dc_mod=int(dm_cons_mods["dc_mod"]))
    dm_raw_social_mod = (legacy_dm_req - dm_baseline) + int(dm_cons_mods["dc_mod"]) + dm_vibe_lev
    dm_opp = compute_opposed_social_target(
        dm_opp_cat,
        dm_intr_prof.get("stats") or {},
        approach_stat=stat_name,
        raw_social_mod=dm_raw_social_mod,
        is_warm_flirt=dm_is_warm_flirt,
    )
    req = int(dm_opp["effective_target"])
    if stat_name == "CHA":
        _dm_edge = max(int(_dm_edges.get("social", 0) or 0), int(_dm_edges.get("charm", 0) or 0))
        stat_val = max(1, int(stat_val) + int(dm_cons_mods["consumable_cha_bonus"]) + _dm_edge)
    elif stat_name == "PER":
        stat_val = max(1, int(stat_val) + max(int(_dm_edges.get("PER", 0) or 0), int(_dm_edges.get("detail", 0) or 0)))
    elif stat_name == "INT":
        stat_val = max(1, int(stat_val) + max(int(_dm_edges.get("clue", 0) or 0), int(_dm_edges.get("deduction", 0) or 0)))
    user_settings = await db.adb(db.get_settings, player_char.get("user_id", 0))
    check_mode = user_settings.get("debug_check_mode", "off") if user_settings else "off"
    check_result = resolve_check(
        stat_val,
        req,
        luck=dm_luk_val,
        check_mode=check_mode,
        zero_crit_fail_at_50=bool(_dm_nc_mods.get("zero_crit_fail_at_50_pct_odds")),
        crit_fail_soften_chance=float(_dm_nc_mods.get("non_combat_crit_fail_soften", 0.0) or 0.0),
    )
    dm_edge_hint = compute_opposed_edge_hint(stat_val, req)
    if is_autonomy_ping_reply:
        check_result = CheckResult(
            chance=100,
            roll=0.0,
            tier="success",
            tier_label="Success",
            succeeded=True,
        )
        dm_edge_hint = "overwhelming_edge"

    # Strict prude barrier on NSFW media requests: requires Comfort warming_up+ AND 70+ affinity (auditor score>=60 safe)
    if is_prude and intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy") and (
        dm_comfort["stage"] == "guarded" or score < 70
    ):
        check_result = CheckResult(
            chance=0,
            roll=1.0,
            tier="fail",
            tier_label="Failure",
            succeeded=False
        )
        dm_edge_hint = "formidable"

    # Fetch recent message history and in-game time cleanly off the event loop
    def _load_msg_history_and_time():
        from mechanics.system.time_engine import resolve_session_season_key
        from mechanics.world.presence.calendar_schedule_ctx import build_calendar_schedule_context

        with db.ReadUnitOfWork():
            rows = db.get_phone_messages(session_id, npc_id, limit=6)
            day_v, min_v, _ = db.get_session_time(session_id)
            sess_row = db.get_session(session_id) or {}
            season_v = resolve_session_season_key(sess_row, day_v)
            dm_ctx_v = build_calendar_schedule_context(
                session_id,
                scen_key,
                day_v,
                min_v,
                session=sess_row,
                contacts=[contact] if isinstance(contact, dict) else None,
                include_birthdays=True,
            )
        return rows, day_v, min_v, season_v, dm_ctx_v

    history_rows, curr_day_val, curr_min_val, curr_season_val, dm_cal_ctx = await db.adb(_load_msg_history_and_time)
    history_text = format_dm_history_for_prompt(
        history_rows,
        contact_name,
        fence_player=True,
    )

    # In-Game Time & World Schedule Context
    from mechanics.system.time_engine import format_time_header
    from mechanics.world.presence.world_schedule import get_world_schedule_state
    time_str = format_time_header(curr_day_val, curr_min_val, season=curr_season_val)
    world_sched = get_world_schedule_state(
        scen_key,
        current_day=curr_day_val,
        current_minute=curr_min_val,
        session=session,
        session_id=session_id,
    )
    time_schedule_hint = (
        f"- Current In-Game Time & Schedule: {time_str} [{world_sched.get('period_label', '')}]. "
        f"Reflect the current setting and time of day in your reply when natural (e.g. discreetly texting during class, mentioning club activities, chatting on weekends, or winding down for bed).\n"
    )
    npc_sched_nid = ""
    npc_sched_loc = ""
    try:
        from mechanics.characters.wardrobe.constants import is_sleepwear_window
        from mechanics.world.presence.anchor_schedule import is_npc_on_active_shift
        from mechanics.world.locations.residence_fog import SHARED_ABSTRACT_RESIDENCE_NODE
        from mechanics.world.presence.npc_schedule import get_npc_scheduled_location, get_npc_scheduled_node_id

        npc_sched_nid = get_npc_scheduled_node_id(
            contact,
            current_minute=curr_min_val,
            scen_key=scen_key,
            session_id=session_id,
            current_day=curr_day_val,
            calendar_ctx=dm_cal_ctx,
        ) or ""
        npc_sched_loc = get_npc_scheduled_location(
            contact,
            current_minute=curr_min_val,
            scen_key=scen_key,
            session_id=session_id,
            current_day=curr_day_val,
            calendar_ctx=dm_cal_ctx,
        ) or ""
        on_shift_now, _ = is_npc_on_active_shift(
            contact,
            curr_min_val,
            current_day=curr_day_val,
            scen_key=scen_key,
            session_id=session_id,
            calendar_ctx=dm_cal_ctx,
        )
        shift_prof_dm = str(contact.get("shift_profile") or basic.get("shift_profile") or "day").strip().lower()
        in_sleep_dm = is_sleepwear_window(
            curr_day_val,
            curr_min_val,
            shift_profile=shift_prof_dm,
            is_nocturnal=bool(contact.get("nocturnal") or basic.get("nocturnal")),
            closes_at_22=bool(contact.get("closes_at_22") or basic.get("closes_at_22")),
            closes_at_20=bool(contact.get("closes_at_20") or basic.get("closes_at_20")),
            calendar_ctx=dm_cal_ctx,
            npc=contact,
            is_player=False,
        )
        if npc_sched_nid == SHARED_ABSTRACT_RESIDENCE_NODE or "unknown address" in npc_sched_loc.lower():
            place_lbl = "home"
        elif npc_sched_loc:
            place_lbl = npc_sched_loc.split("➔")[-1].strip() or npc_sched_loc
        else:
            place_lbl = "nearby"
        if in_sleep_dm and place_lbl == "home":
            status_phrase = "winding down at home"
        elif on_shift_now:
            status_phrase = f"on active duty/shift at {place_lbl}"
        else:
            status_phrase = f"currently at {place_lbl}"
        time_schedule_hint += (
            f"- Your Current Situation: You are {status_phrase} right now; keep your response consistent with where you are.\n"
        )
    except Exception:
        pass
    try:
        from mechanics.characters.wardrobe import (
            format_wardrobe_summary,
            detect_outfit_request_intent,
            evaluate_outfit_request_compliance,
            resolve_actor_wardrobe_state,
        )

        offscreen_loc_str = npc_sched_loc or str(current_loc or "")
        offscreen_w = resolve_actor_wardrobe_state(
            contact,
            session=session,
            scen_key=scen_key,
            location_str=offscreen_loc_str,
            node_id=npc_sched_nid,
            current_day=curr_day_val,
            current_minute=curr_min_val,
            is_colocated_with_player=False,
            viewer_relationship={"track": track, "affinity": score},
            calendar_ctx=dm_cal_ctx,
        )
        off_preset = str(offscreen_w.get("active_outfit_preset") or "").strip()
        off_sum = format_wardrobe_summary(offscreen_w.get("clothing"))
        if off_sum and off_preset != "natural":
            time_schedule_hint += (
                f"- Current Off-Screen Attire ({off_preset}): {off_sum}. "
                f"When sending casual selfies or mentioning what you're currently wearing at this hour, stay consistent with this outfit.\n"
            )
        dm_req = detect_outfit_request_intent(user_message, target_npc_name=contact_name)
        if dm_req.get("detected"):
            dm_eval = evaluate_outfit_request_compliance(
                contact,
                dm_req,
                scen_key=scen_key,
                session=session,
                location_str=offscreen_loc_str,
                node_id=npc_sched_nid,
                current_day=curr_day_val,
                current_minute=curr_min_val,
                relationship={"track": track, "affinity": score},
                current_turn=int(session.get("turn_count") or 0),
                is_dm=True,
            )
            if dm_eval.get("directive_text"):
                time_schedule_hint += dm_eval["directive_text"] + "\n"
            if check_result.succeeded and dm_eval.get("pending_request_payload"):
                upd_basic = dict(basic)
                upd_basic["pending_outfit_request"] = dm_eval["pending_request_payload"]
                await db.adb(
                    db.upsert_contact,
                    session_id=session_id,
                    character_id=player_char.get("id", 0),
                    npc_id=str(contact.get("npc_id") or clean_npc_id),
                    name=contact_name,
                    basic_info=upd_basic,
                )
    except Exception:
        pass

    # Contextual knowledge hints (Read-only from active quest & gossip feed)
    active_sq = await db.adb(db.get_active_story_quest, session_id)
    sq_hint = ""
    if active_sq:
        sq_title = active_sq.get("title", "")
        sq_obj = active_sq.get("objective", "")
        sq_hint = f"- Active Situation Context: '{sq_title}' — {sq_obj[:120]} (Provide thematic flavor/perspective if asked, but DO NOT invent canon story reveals that alter official quest evidence).\n"

    feed_posts = await db.adb(db.get_gossip_feed, session_id, limit=3)
    feed_hint = ""
    if feed_posts:
        snippets = "; ".join(f"'{p.get('content', '')[:60]}'" for p in feed_posts if p.get("content"))
        feed_hint = f"- Recent Local Rumors on Feed: {snippets}\n"

    # Family & Grade dynamics
    family_and_grade_hint = ""
    grade = basic.get("grade")
    sibling_name = basic.get("sibling_name")
    epistemic_ctx = build_dm_epistemic_context(session_id, [clean_npc_id], sibling_key=str(sibling_name or ""))
    epistemic_hint = str(epistemic_ctx.get("prompt_block") or "")
    if grade or sibling_name:
        lines = []
        if grade:
            if grade == "Senior":
                lines.append("- Grade Dynamics: You are a Senior (Upperclassman). Speak with upperclassman maturity, confidence, or mention college prep/graduation/council duties.")
            elif grade in ("Freshman", "Sophomore"):
                lines.append(f"- Grade Dynamics: You are an Underclassman ({grade}). Speak with slight deference or casual junior energy, and feel free to ask about difficult classes or school advice.")
            elif grade == "Junior":
                lines.append("- Grade Dynamics: You are a Junior (same grade as player). Speak comfortably as an equal classmate.")
            elif grade == "Faculty":
                lines.append("- Role Dynamics: You are a Faculty teacher/staff member. Maintain a professional yet characterful educator tone.")

        if sibling_name:
            all_contacts = await db.adb(db.get_contacts, session_id)
            sibling_clean = sibling_name.lower().replace(" ", "_")
            sib_contact = next((c for c in all_contacts if c.get("npc_id") == sibling_clean or c.get("name", "").lower() == sibling_name.lower()), None)
            sib_score = sib_contact.get("relationship_score", 0) if sib_contact else 0
            sib_track = sib_contact.get("track", "platonic") if sib_contact else "platonic"

            lines.append(f"- Family / Sibling: You are the biological sibling of {sibling_name}.")
            if epistemic_ctx.get("sibling_romance_known"):
                lines.append(f"- SIBLING RELATIONSHIP NOTE: You are aware the player is very close to / romantically involved with your sibling ({sibling_name}). You may tease them or show protective/curious interest!")
            elif sib_score >= 30 and sib_track.lower() != "romantic":
                lines.append(f"- SIBLING RELATIONSHIP NOTE: You know the player gets along warmly with your sibling ({sibling_name}) as a friend.")
            elif sib_score < 0:
                lines.append(f"- SIBLING RELATIONSHIP NOTE: You know the player has bad blood or tension with your sibling ({sibling_name}).")

            if intent == "meetup" and grade in ("Freshman", "Sophomore"):
                lines.append("- Meetup Note: If you agree to meet up, you might playfully mention hoping your older sibling doesn't catch you.")

        if lines:
            family_and_grade_hint = "\nFAMILY & GRADE DYNAMICS:\n" + "\n".join(lines) + "\n"

    # --- Meetup location grounding: build a list of known public locations ---
    known_locations: list[dict] = []
    meetup_location_hint = ""
    is_reschedule_request = is_meetup_reschedule_request(user_message)
    if intent == "meetup":
        if existing_appointment and not is_reschedule_request:
            existing_loc = existing_appointment["rendezvous_location"]
            meetup_location_hint = (
                f"- IMPORTANT — EXISTING CONFIRMED MEETUP: You and the player ALREADY agreed to meet up at: '{existing_loc}'.\n"
                f"- Acknowledge your existing plan to meet at '{existing_loc}' (e.g. say you're looking forward to seeing them there, confirming you're on your way, or teasing them affectionately).\n"
                f"- Do NOT suggest a different or new meeting location.\n"
                f"- You MUST set rendezvous_location to EXACTLY: '{existing_loc}'.\n"
            )
        else:
            known_locations, meetup_location_hint = build_meetup_candidates_and_hint(
                session_id=session_id,
                session=session,
                scen_key=scen_key,
                curr_day_val=curr_day_val,
                curr_min_val=curr_min_val,
                contact=contact,
                openness=erotic_open,
                traits=traits_list,
                is_romantic=is_romantic,
                is_reschedule_request=is_reschedule_request,
                existing_appointment=existing_appointment,
            )

    p_gender = str(player_char.get("gender") or player_char.get("sex") or "male").strip().lower()
    n_gender = str(basic.get("gender") or basic.get("sex") or "female").strip().lower()
    is_player_male = any(w in p_gender for w in ("male", "man", "boy")) and not any(w in p_gender for w in ("female", "woman"))
    is_player_female = any(w in p_gender for w in ("female", "woman", "girl"))
    is_npc_male = any(w in n_gender for w in ("male", "man", "boy")) and not any(w in n_gender for w in ("female", "woman"))
    is_npc_female = any(w in n_gender for w in ("female", "woman", "girl"))

    # Dynamic Intent Specific Prompt Instructions
    if intent == "meetup":
        if existing_appointment and not is_reschedule_request:
            existing_loc = existing_appointment["rendezvous_location"]
            intent_guidelines = (
                f"- Intent: Player is talking about or confirming your upcoming meetup.\n"
                f"- If check Succeeded / Critical Success: Happy, warm confirmation that you'll see them at '{existing_loc}'.\n"
                f"- If check Failed / Critical Failure: Mention you might be a little delayed or ask for a rain check.\n"
            )
        elif existing_appointment and is_reschedule_request:
            intent_guidelines = (
                f"- Intent: Player is asking to reschedule or relocate the meetup to a different/more private location.\n"
                f"- If check Succeeded / Critical Success: Agree warmly, and suggest or confirm a new meeting spot from the known locations list.\n"
                f"- If check Failed / Critical Failure: Mention you're on a tight schedule or prefer the original location.\n"
            )
        elif is_romantic:
            intent_guidelines = (
                "- Intent: Player is asking you out on a Romantic Date.\n"
                "- If check Succeeded / Critical Success: You are thrilled/flattered, agree happily to the date, and suggest a charming meeting spot from the known locations.\n"
                "- If check Failed: You are flustered/busy, politely decline or ask for a rain check. Do not set a rendezvous.\n"
                "- If check Critical Failure: You turn down the romantic offer firmly.\n"
            )
        else:
            intent_guidelines = (
                "- Intent: Player is asking to meet up.\n"
                "- If check Succeeded / Critical Success: You agree and suggest a meeting spot from the known locations.\n"
                "- If check Failed / Critical Failure: You are busy or polite, declining the meetup.\n"
            )
    elif intent == "chat":
        intent_guidelines = (
            "- Intent: Casual friendly check-in.\n"
            "- If check Succeeded / Critical Success: Warm, engaging chat sharing something about your day or mood.\n"
            "- If check Failed / Critical Failure: Brief, distracted, or neutral reply.\n"
        )
    elif intent == "flirt":
        if flirt_attempt_num == 1:
            prog_note = "This is Flirt Attempt #1 today. Keep it light, charming, and responsive."
        elif flirt_attempt_num == 2:
            prog_note = f"This is Flirt Attempt #2 today (Previous attempt was: {'a hit' if flirt_prev_succeeded else 'clumsy'}). " + (
                "Escalate the banter with confident warmth or playful teasing." if flirt_prev_succeeded else "Let them recover playfully or tease them about their clumsy line."
            )
        else:
            prog_note = f"This is Flirt Attempt #3 today (Previous attempt was: {'a hit' if flirt_prev_succeeded else 'clumsy'}). " + (
                "Climax of today's flirting: share genuine sweet affection, blushing chemistry, or a memorable romantic spark." if flirt_prev_succeeded else "Set a firm but lighthearted boundary or tease them that they've reached their charm quota for today."
            )
        intent_guidelines = (
            f"- Intent: Flirting and teasing banter. {prog_note}\n"
            "- If check Succeeded / Critical Success: Playful, charmed, blushing, or teasing back.\n"
            "- If check Failed: Mildly awkward, deflects, or changes subject.\n"
            "- If check Critical Failure: Disapproving, annoyed, or cringing.\n"
        )
    elif intent in ("intel_rumor", "intel", "rumor"):
        intent_guidelines = (
            "- Intent: Inquiring about local intel, rumors, and what's going on.\n"
            "- If check Succeeded / Critical Success: Share helpful advice, perspective on active events, or validate/debunk local rumors.\n"
            "- If check Failed: You haven't heard much or keep details to yourself.\n"
            "- If check Critical Failure: Suspicious of prying or dismissive of gossip.\n"
        )
    elif intent in ("photo_send", "send_photo"):
        intent_guidelines = (
            "- Intent: Player sent you a casual photo/selfie/picture of their day.\n"
            "- If check Succeeded / Critical Success: React with warmth, humor, or compliments about what they sent (e.g. admiring the view, commenting on their expression or item).\n"
            "- If check Failed / Critical Failure: Neutral, brief acknowledgment or distracted response.\n"
            "- Do NOT attach a photo yourself in reply.\n"
        )
    elif intent in ("photo", "video", "photo_ask", "ask_photo"):
        intent_guidelines = (
            "- Intent: Exchanging everyday photos / selfies. Player asked you to send a photo.\n"
            "- CRITICAL CREATIVITY & VARIETY MANDATE:\n"
            "  * If check Succeeded / Critical Success: You MUST invent an entirely ORIGINAL, VIVID bracketed photo description: '[Attached Photo: ...]'.\n"
            "  * ANTI-REPETITION: Never repeat settings or activities from history. Vary the activity, outfit, lighting, and expressions (e.g. sipping a beverage at a sunlit cafe, holding up a cute find, sitting on bedroom floor with study notes, posing outdoors under trees, laughing candidly at something off-camera).\n"
            "  * If check Failed / Critical Failure: Say your camera is glitching, you look a mess, or politely decline.\n"
        )
    elif intent in ("spicy_send", "send_spicy", "nsfw_send"):
        gender_tone = ""
        if is_player_male and is_npc_female:
            gender_tone = (
                "- GENDER DYNAMIC (Male player sent intimate photo to Female contact):\n"
                "  * If check Succeeded / Critical Success: Flattered, turned on, or boldly teases back.\n"
                "  * If check Failed / Critical Failure: Deeply offended, creeped out, or angry at the unsolicited intimate picture! Scold them harshly."
            )
        elif is_player_female and is_npc_male:
            gender_tone = (
                "- GENDER DYNAMIC (Female player sent intimate photo to Male contact):\n"
                "  * If check Succeeded / Critical Success: Highly enthusiastic, captivated, praising her looks with flustered eagerness.\n"
                "  * If check Failed / Critical Failure: " + (
                    "Scold her for indecency (modest/prude demeanor)." if is_prude else "Flustered awkwardness and confusion ('Whoa... wasn't expecting that right now 😳'), but not hateful."
                )
            )
        intent_guidelines = (
            "- Intent: Player sent an unsolicited intimate/spicy photo of themselves.\n"
            f"{gender_tone}\n"
            "- Do NOT attach a photo yourself in reply.\n"
        )
    elif intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy"):
        npc_b_size = app_data.get("breast_size") if is_npc_female else app_data.get("penis_size")
        asset_photo_cue = ""
        if npc_b_size:
            from mechanics.intimacy import classify_asset_size_tier
            tier_npc = classify_asset_size_tier(npc_b_size, gender="male" if is_npc_male else "female")
            if tier_npc in ("flat", "small"):
                if is_prude:
                    asset_photo_cue = f"  * BODY ASSET FLAVOR (Small Assets: {npc_b_size} & Insecure): Cropped slightly higher or partially obscured by folded arms/blanket; includes a nervous, blushing text (*'I know there's not much to see... don't tease me, okay?'*).\n"
                elif is_bold or is_shameless:
                    asset_photo_cue = f"  * BODY ASSET FLAVOR (Small Assets: {npc_b_size} & Bold): Confident close-up showing cute perky contour or collarbones with a sassy caption (*'More than a handful is a waste anyway 😉'*).\n"
            elif tier_npc in ("large", "huge"):
                if is_prude:
                    asset_photo_cue = f"  * BODY ASSET FLAVOR (Large Assets: {npc_b_size} & Proud Hesitation): Bashful angle hiding face behind phone while prominent curves and cleavage spill softly across the sheets (*'I felt so embarrassed taking this... you better like it...'*).\n"
                elif is_bold or is_shameless:
                    asset_photo_cue = f"  * BODY ASSET FLAVOR (Large Assets: {npc_b_size} & Boastful): Sultry, audacious angle proudly showcasing cleavage and curves (*'Drooling yet? Take a good look'*).\n"

        npc_rear_size = str(app_data.get("rear_size") or "").strip()
        npc_rear_tex = str(app_data.get("rear_texture") or "").strip()
        from mechanics.intimacy.appearance import (
            classify_rear_size_tier,
            extract_rear_texture,
            heal_rear_texture_for_context,
            is_feral_rear_excluded,
        )
        from mechanics.intimacy.constants import REAR_TEXTURE_NARRATIVE_FLAIR
        if npc_rear_size and not is_feral_rear_excluded(str(contact.get("race") or app_data.get("race") or "")):
            r_tier_npc = classify_rear_size_tier(npc_rear_size)
            eff_r_tex = heal_rear_texture_for_context(
                npc_rear_tex or extract_rear_texture(npc_rear_size),
                size_tier=r_tier_npc,
            )
            r_flair = REAR_TEXTURE_NARRATIVE_FLAIR.get(eff_r_tex, "") if eff_r_tex else ""
            if r_tier_npc in ("large", "huge"):
                asset_photo_cue += f"  * REAR SILHOUETTE FLAVOR ({npc_rear_size}): Consider an over-the-shoulder mirror or arched-back framing highlighting soft hips and fullness. {r_flair}\n"
            elif r_tier_npc in ("flat", "small"):
                asset_photo_cue += f"  * REAR SILHOUETTE FLAVOR ({npc_rear_size}): Consider a sleek, taut side-profile pose emphasizing delicate hip lines and youthful proportions. {r_flair}\n"
            elif r_flair:
                asset_photo_cue += f"  * REAR SILHOUETTE FLAVOR ({npc_rear_size}): {r_flair}\n"

        intent_guidelines = (
            "- Intent: NSFW intimate photo swap. Player asked you to send an intimate photo.\n"
            "- CRITICAL CREATIVITY & VARIETY MANDATE FOR INTIMATE PHOTOS:\n"
            "  * If check Succeeded / Critical Success: You MUST write a 100% UNIQUE, CUSTOM, and IMAGINATIVE bracketed description: '[Attached Intimate Photo: ...]'.\n"
            "  * ANTI-REPETITION MANDATE: Do NOT repeat previous outfits, poses, or tropes (avoid repeating 'sheer lace slip', 'hand on hip', or 'confident smirk')! Review Conversation History and invent something completely distinct and fresh.\n"
            "  * VARY THE SETTING: tangled satin bedsheets, misted bathroom vanity glass after a hot shower, dimly lit velvet sofa, plush bedroom rug with scattered pillows, soft starlight/moonlight by window blinds, warm candlelit bedside table, or ambient neon mood lighting.\n"
            "  * VARY THE ATTIRE (OR LACK THEREOF):\n"
            "    - Provocative Everyday & Casual Clothing: an oversized dress shirt or flannel unbuttoned halfway down slipping off one shoulder, cropped tank top or baby tee pulled up teasingly, unzipped hoodie worn with nothing underneath teasing bare torso, unfastened low-rise jeans or cutoff shorts with waistband rolled down, slouchy oversized knit sweater falling off bare shoulders over thighs, form-fitting ribbed white tee clinging to skin, or relaxed sweatpants slung low on the hips.\n"
            "    - Bare Skin / Lack Thereof: completely nude lying back across tangled sheets with strategic shadows, freshly out of the shower with towel discarded nearby, nude silhouette against backlit glass, sheets draped tantalizingly low on hips, or hands/arms teasingly covering just enough.\n"
            "  * VARY THE POSE & ANGLE:\n"
            "    - Poses: kneeling upright on the mattress with arched back and hands woven into hair, laying face-down looking back over bare hips with an alluring smirk, leaning forward close to the lens teasing collarbones and chest, reclining casually with one leg pulled up, or playfully tugging down the waistband/fabric.\n"
            "    - Angles: high-angle top-down bed shot, steamy mirror reflection with wet hair, close-up focused shot with heavy-lidded bedroom eyes, or full-length candid silhouette.\n"
            "    - Mood: shy blushing glance, sultry confident grin, teasing lip-bite with a wink, drowsy late-night bedroom intimacy, or daring seductive stare.\n"
            f"{asset_photo_cue}"
            "  * PERSONALITY FIT: Make the outfit, pose, and attitude reflect your character's unique personality ({traits}) and relationship dynamic!\n"
            "  * If check Failed: You are flustered or embarrassed, telling them it's too fast or asking them to delete it. Do NOT send a photo.\n"
            "  * If check Critical Failure: You are deeply offended, disgusted, or furious at the unsolicited intimacy. Do NOT send a photo.\n"
        )
    else:
        custom_media_guidelines = ""
        if (is_photo or is_video) and is_intimate:
            tag_example = "[Attached Intimate Video: ...]" if is_video else "[Attached Intimate Photo: ...]"
            custom_media_guidelines = (
                f"- The player appears to be asking for or exchanging intimate/spicy media.\n"
                f"- If check Succeeded / Critical Success: Agree playfully or seductively and attach a vivid description formatted exactly as `{tag_example}`.\n"
                f"- If check Failed: You are flustered/embarrassed or decline politely. Do NOT attach media.\n"
                f"- If check Critical Failure: You are offended or reject the advance firmly. Do NOT attach media.\n"
            )
        elif is_video:
            custom_media_guidelines = (
                "- The player appears to be asking for or exchanging a video.\n"
                "- If check Succeeded / Critical Success: Agree happily and attach a vivid description formatted exactly as `[Attached Video: ...] `.\n"
                "- If check Failed / Critical Failure: Decline or say your camera/connection is acting up. Do NOT attach media.\n"
            )
        elif is_photo:
            custom_media_guidelines = (
                "- The player appears to be asking for or exchanging a photo/selfie.\n"
                "- If check Succeeded / Critical Success: Agree happily and attach a vivid description formatted exactly as `[Attached Photo: ...] `.\n"
                "- If check Failed / Critical Failure: Decline or say you look a mess. Do NOT attach media.\n"
            )

        intent_guidelines = (
            f"- Intent: Custom message from player. Respond in-character matching your personality and relationship standing.\n"
            + custom_media_guidelines
        )
        if existing_appointment:
            existing_loc = existing_appointment["rendezvous_location"]
            intent_guidelines += (
                f"- EXISTING APPOINTMENT NOTE: You and the player ALREADY have a confirmed plan to meet up at '{existing_loc}'. "
                f"You may reference seeing them there soon if relevant, but do NOT schedule a new or different rendezvous location.\n"
            )

    if is_prude and intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy"):
        if check_result.succeeded:
            intent_guidelines += (
                "- EROTIC OPENNESS (Modest — Shy Trusting Exception): "
                "You normally guard strict modesty, yet *'only because it's you'* you shyly grant this request! "
                "Write a bashful, vulnerable, and deeply flustered reply faithful to your Demeanor, and attach the vivid custom description as requested.\n"
            )
        else:
            intent_guidelines += (
                "- EROTIC OPENNESS (Modest): You uphold strong modesty and personal decorum. "
                "You decline the spicy photo/video request in a way matching your Demeanor and traits, without attaching media.\n"
            )
    elif is_shameless and intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy"):
        intent_guidelines += (
            "- EROTIC OPENNESS (Shameless): You have zero modesty barrier and love teasing the player with bold, spicy remarks! "
            "If check succeeded, enthusiastically send the photo/video with playful, sultry confidence.\n"
        )
    elif is_bold and intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy"):
        intent_guidelines += (
            "- EROTIC OPENNESS (Bold): You are sex-positive and confident without shameless crudeness. "
            "If check succeeded, respond with witty, flirtatious assurance and warmly share the photo/video.\n"
        )

    dm_openness_dir = (
        ""
        if is_child_restricted
        else format_openness_prompt_directive(
            contact_name,
            erotic_open,
            demeanor_val=intimate_dem,
            traits=traits_list,
            dynamic_val=intimate_dyn,
            comfort=dm_comfort,
            contrast=dm_contrast,
            is_nsfw=scenario_data.is_nsfw_scenario(scen_key),
        )
    )
    if dm_openness_dir:
        intent_guidelines += f"- OPENNESS VOICE & COMFORT: {dm_openness_dir.strip()}\n"

    if is_child_restricted:
        intent_guidelines += (
            "- CHILD SAFETY BOUNDARY: Keep this conversation strictly platonic, wholesome, and age-appropriate. "
            "If the player sends or requests anything romantic, flirtatious, suggestive, or intimate, politely deflect and remain strictly platonic.\n"
        )

    # Ground intimate media descriptions in canonical undergarments and intimate demeanor
    if (not is_child_restricted) and (intent in ("nsfw_photo", "nsfw_video") or "nsfw" in intent or is_intimate):
        under_lines = []
        if bra_str or und_str:
            under_lines.append(
                f"- CANONICAL UNDERGARMENTS: When depicting intimate photos/videos in undergarments, loungewear, or bedroom attire, "
                f"STRICTLY depict your canonical undergarments [Bra: {bra_str or 'None (Bra-less)'}, Underwear: {und_str or 'None (Commando)'}]. "
                f"Never depict garments you do not wear!"
            )
        if intimate_dem:
            under_lines.append(f"- INTIMATE DEMEANOR: Express your defined intimate demeanor ({intimate_dem}) in your camera gaze, body language, and text tone.")
        if intimate_dyn:
            under_lines.append(f"- INTIMATE DYNAMIC: Reflect your dynamic ({intimate_dyn}) in your pose confidence and proactivity.")
        for _ph in dm_pref_prompt_hints:
            under_lines.append(_ph)
        if under_lines:
            intent_guidelines += "\n" + "\n".join(under_lines) + "\n"
    elif dm_pref_prompt_hints:
        intent_guidelines += "\n" + "\n".join(dm_pref_prompt_hints) + "\n"

    if intent == "meetup":
        dm_schema = """{
  "reply_text": "string, 1-3 sentences in natural texting style with casual tone/emojis",
  "affinity_delta": integer -5 to 6,
  "rendezvous_location": "string, meeting location name from the provided list"
}"""
    else:
        dm_schema = """{
  "reply_text": "string, 1-3 sentences in natural texting style with casual tone/emojis",
  "affinity_delta": integer -5 to 6
}"""

    # In-person shared memories grounding (Bidirectional recall)
    in_person_hint = ""
    def _coerce_mem_list(raw_val):
        if not raw_val:
            return []
        if isinstance(raw_val, list):
            return list(raw_val)
        if isinstance(raw_val, str):
            try:
                parsed = json.loads(raw_val)
                if isinstance(parsed, list):
                    return parsed
            except Exception:
                pass
            return [raw_val.strip()]
        return []

    recent_in_person_mems = _coerce_mem_list(contact.get("recent_memories") or contact.get("rel_history"))
    intimate_in_person_mems = [] if is_child_restricted else [m for m in _coerce_mem_list(contact.get("intimate_memories")) if not str(m).startswith("Past History:")]
    in_person_snippets = []
    for m in (recent_in_person_mems + intimate_in_person_mems)[-8:]:
        m_str = str(m).strip()
        if m_str and not m_str.startswith("Exchanged ") and not m_str.startswith("Agreed via DM"):
            if m_str not in in_person_snippets:
                in_person_snippets.append(m_str)
    if in_person_snippets:
        in_person_hint = (
            "- RECENT IN-PERSON SHARED EXPERIENCES & MEMORIES:\n"
            + "\n".join(f"  • {s}" for s in in_person_snippets[-4:]) + "\n"
            + "- DIRECTIVE: You remember these real shared experiences from your time together in person with the player. If natural or relevant to the conversation topic, you may casually reminisce, reference, or tease them about these moments in your texts!\n"
        )

    dm_gate = evaluate_dm_in_person_gate(
        session_id=session_id,
        contact_name=contact_name,
        track=track,
        user_message=user_message,
        intent=intent,
    )
    if dm_gate.get("directive"):
        intent_guidelines += dm_gate["directive"]

    dm_lang_dir = build_side_channel_language_directive(
        session,
        text_fields=("reply_text",),
        preserve_fields=("rendezvous_location", "[Attached Photo:/Video: ...] bracket prefix"),
        style="sms",
        speaker_gender=str(contact.get("gender") or basic.get("gender") or ""),
        recipient_gender=str(player_char.get("gender") or session.get("lead_character_gender") or ""),
    )
    _dm_msg_lang = str(session.get("narration_language") or session.get("language") or "en")
    from mechanics.phone.player_dm import _dm_thread_has_incognito_member, _resolve_dm_protocol_for_targets
    from mechanics.social.factions.hierarchy import build_dm_hierarchy_directive, build_formal_dm_fallback_reply
    _dm_reply_proto = _resolve_dm_protocol_for_targets(
        session,
        player_char,
        contact,
        group_participants=group_participants,
        factions=_dm_factions,
        is_player_sender=False,
    )
    _dm_reply_hier_dir = build_dm_hierarchy_directive(
        _dm_reply_proto,
        sender_is_player=False,
        is_group=bool(group_participants),
        language=_dm_msg_lang,
        has_incognito_member=bool(group_participants)
        and _dm_thread_has_incognito_member(session, contact, group_participants=group_participants, factions=_dm_factions),
    )
    _emoji_line_dm = (
        "- Honor `[HIERARCHY OVERRIDE]` strictly: avoid casual slang or playful emojis when station protocol forbids them.\n"
        if _dm_reply_hier_dir
        else "- Use emojis, casual punctuation, and tone matching your personality.\n"
    )
    system_prompt = (
        f"You are roleplaying as {contact_name}, an NPC contact in a {scen_key} story.\n"
        f"Your Role: {role}. Personality Traits: {traits}. Relationship Affinity: {score} ({track.capitalize()} track).\n"
        f"Player's Skill Check Outcome: {check_result.tier_label} (Tier: {check_result.tier}).\n"
        f"Format: Mobile text message reply in {branding['dm_app_name']}.\n"
        f"Guidelines:\n"
        f"- Write a short, in-character text message reply (1-3 sentences).\n"
        f"{_emoji_line_dm}"
        f"- ANTI-REPETITION MANDATE: Do NOT reuse the same phrasing, adjectives, poses, or outfit descriptions that appear in recent messages in Conversation History. Always keep it fresh and varied!\n"
        f"- Tone & Reaction MUST match the skill check tier:\n"
        f"  * Critical Success: Deeply impressed, thrilled, or charmed. Set positive affinity_delta.\n"
        f"  * Success: Respond warmly, positively, or playfully. Set positive affinity_delta.\n"
        f"  * Failure: Distracted, awkward, or polite refusal.\n"
        f"  * Critical Failure: Cringe, annoyed, offended, or firm rejection.\n"
        + (f"{_dm_reply_hier_dir}\n" if _dm_reply_hier_dir else "")
        + time_schedule_hint
        + intent_guidelines
        + sq_hint
        + feed_hint
        + in_person_hint
        + family_and_grade_hint
        + epistemic_hint
        + meetup_location_hint
        + (f"{dm_lang_dir}\n" if dm_lang_dir else "")
        + f"Respond with ONLY a single valid JSON object matching the schema:\n{dm_schema}"
    )

    user_prompt = (
        f"Conversation History:\n{history_text}\n"
        f"Player ({player_char.get('name', 'Hero')}): {fence_player_message(user_message, max_len=PLAYER_DM_MAX)}\n"
        f"Intent: {intent}\n"
        f"Generate {contact_name}'s text reply JSON:"
    )

    call_temp = 0.9 if intent in ("photo", "nsfw_photo", "video", "nsfw_video", "flirt") else 0.8
    try:
        result = await mechanics.phone.call_llm_json(
            system_prompt,
            user_prompt,
            temperature=call_temp,
            is_nsfw=(False if is_child_restricted else scenario_data.uses_nsfw_model(scen_key)),
            use_utility=True,
        )
    except Exception as e:
        log.warning(f"[phone] Failed to generate dynamic contact reply: {e}")
        result = {}
    reply_text = result.get("reply_text")
    if not reply_text:
        if intent == "meetup":
            _is_formal_fb = bool(getattr(_dm_reply_proto, "suppress_casual_banter", False) or getattr(_dm_reply_proto, "is_reverse", False))
            if check_result.succeeded:
                rend_cand = result.get("rendezvous_location", "")
                if not rend_cand and known_locations:
                    loc_item = known_locations[0]
                    p_name = loc_item.get("primary_name", "")
                    s_name = loc_item.get("sub_name", "")
                    rend_cand = f"{p_name}" + (f" ({s_name})" if s_name else "")
                    result["rendezvous_location"] = rend_cand
                venue_str = rend_cand or "our appointed venue"
                if _is_formal_fb:
                    base_fb = build_formal_dm_fallback_reply(_dm_reply_proto, player_char.get("name", "there"), language=_dm_msg_lang)
                    reply_text = f"{base_fb} ({venue_str})"
                elif is_romantic:
                    reply_text = f"I'd love that! Why don't we meet at {venue_str} in a bit? 🌹"
                else:
                    reply_text = f"Sounds great! Let's meet at {venue_str} in a bit 👍"
            else:
                if _is_formal_fb:
                    reply_text = build_formal_dm_fallback_reply(_dm_reply_proto, player_char.get("name", "there"), language=_dm_msg_lang)
                else:
                    reply_text = "I'm a bit tied up right now, but let's definitely catch up another time! 😊"
        else:
            reply_text = build_formal_dm_fallback_reply(
                _dm_reply_proto,
                player_char.get("name", "there"),
                language=_dm_msg_lang,
            )

    if is_child_restricted and reply_text:
        cleaned_child_reply = _CHILD_DM_INTIMATE_TAG_RE.sub("", str(reply_text)).strip()
        reply_text = cleaned_child_reply or "Let's talk about something else!"

    # Safeguard: if check succeeded and intent is an ask for photo/video, ensure bracketed media description is attached
    if check_result.succeeded and (
        intent in ("photo", "video", "photo_ask", "ask_photo")
        or (not is_child_restricted and intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy"))
    ):
        has_attachment = any(tag in reply_text for tag in [
            "[Attached Intimate Video:", "[Attached Video:",
            "[Attached Intimate Photo:", "[Attached Photo:"
        ])
        if not has_attachment:
            def _load_cap_cal_ctx() -> tuple[str, str, list[str]]:
                from mechanics.system.calendar_context import resolve_session_festival_context
                from mechanics.world.calendar import normalize_season_length, resolve_current_weather

                _f_ctx_m = resolve_session_festival_context(
                    session_id,
                    session,
                    current_day=curr_day_val,
                    include_birthdays=False,
                )
                if _f_ctx_m.get("is_temporal_stasis"):
                    return "", "", []
                _c_date_m = _f_ctx_m.get("calendar_date") or {}
                _seas_m = str(_c_date_m.get("season") or "")
                _w_m = resolve_current_weather(
                    session_id,
                    curr_day_val,
                    curr_min_val,
                    season_length=normalize_season_length(session.get("season_length")),
                    calendar_state=session.get("calendar_state") or session.get("calendar_state_json"),
                    scenario_key=scen_key,
                )
                _arch_m = str(((_w_m.get("active") if isinstance(_w_m.get("active"), dict) else {}) or {}).get("archetype") or "")
                _fests_m = [
                    str(ev.get("title") or "").strip()
                    for ev in ((_f_ctx_m.get("festival_bundle") or {}).get("landmarks") or ())
                    if isinstance(ev, dict) and not ev.get("is_masked_omen") and str(ev.get("title") or "").strip()
                ]
                return _seas_m, _arch_m, _fests_m

            cap_season, cap_weather, cap_fests = await db.adb(_load_cap_cal_ctx)
            fallback_caption = generate_npc_photo_caption(
                contact,
                intent=intent,
                location=current_loc,
                season=cap_season,
                weather_archetype=cap_weather,
                active_festivals=cap_fests,
            )
            if intent in ("nsfw_video",):
                reply_text += f"\n[Attached Intimate Video: {fallback_caption}]"
            elif intent in ("video",):
                reply_text += f"\n[Attached Video: {fallback_caption}]"
            elif intent in ("nsfw_photo", "spicy_ask", "ask_spicy"):
                reply_text += f"\n[Attached Intimate Photo: {fallback_caption}]"
            else:
                reply_text += f"\n[Attached Photo: {fallback_caption}]"

    # Shameless / Lewd bonus media drop (chance for second media attachment unprompted)
    if (not is_child_restricted) and check_result.succeeded and is_shameless and intent in ("nsfw_photo", "spicy_ask", "ask_spicy"):
        if "[Attached Intimate Video:" not in reply_text and "[Attached Bonus Intimate Video:" not in reply_text:
            import hashlib
            seed_bonus = (contact_name + str(session_id) + str(int(time.time()))).encode("utf-8")
            if (int(hashlib.md5(seed_bonus).hexdigest(), 16) % 100) < 50:
                bonus_caption = generate_npc_photo_caption(
                    contact,
                    intent="nsfw_video",
                    location=current_loc,
                )
                reply_text += f"\n[Attached Bonus Intimate Video: {bonus_caption}]"

    # Enforce deterministic bounds based on check tier, intent, and gender dynamics (rebalanced +2..+4 positive)
    if intent in ("spicy_send", "send_spicy", "nsfw_send"):
        if check_result.succeeded:
            affinity_delta = 4 if check_result.tier == "crit_success" else 2
            if is_player_female and is_npc_male:
                affinity_delta = min(4, affinity_delta + 1)
        else:
            if is_player_male and is_npc_female:
                if is_shameless:
                    affinity_delta = 0
                elif check_result.tier == "crit_fail":
                    affinity_delta = -6
                else:
                    affinity_delta = -4
            elif is_player_female and is_npc_male:
                if is_prude:
                    affinity_delta = -3 if check_result.tier == "crit_fail" else -2
                else:
                    affinity_delta = -1 if check_result.tier == "crit_fail" else 0
            else:
                affinity_delta = -4 if check_result.tier == "crit_fail" else -2
        rendezvous = ""
    elif check_result.tier == "crit_success":
        if intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy"):
            affinity_delta = max(3, min(4, int(result.get("affinity_delta", 4))))
        elif intent == "flirt":
            affinity_delta = max(3, min(4, int(result.get("affinity_delta", 3))))
        elif intent in ("photo_send", "send_photo"):
            affinity_delta = 2
        elif intent in ("chat", "custom"):
            affinity_delta = 4 if score < 50 else 3
        else:
            affinity_delta = max(2, min(4, int(result.get("affinity_delta", 3))))
        rendezvous = result.get("rendezvous_location", "") if intent == "meetup" else ""
    elif check_result.tier == "success":
        if intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy"):
            affinity_delta = max(2, min(4, int(result.get("affinity_delta", 2))))
        elif intent == "flirt":
            affinity_delta = 2
        elif intent in ("photo_send", "send_photo"):
            affinity_delta = 1
        elif intent in ("chat", "custom"):
            affinity_delta = 3 if score < 50 else 2
        else:
            affinity_delta = max(1, min(3, int(result.get("affinity_delta", 2))))
        rendezvous = result.get("rendezvous_location", "") if intent == "meetup" else ""
    elif check_result.tier == "fail":
        if intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy"):
            raw_delta = int(result.get("affinity_delta", -1))
            affinity_delta = min(-1, max(-2, raw_delta if raw_delta < 0 else -1))
        elif intent == "flirt":
            affinity_delta = -1
        elif intent in ("photo_send", "send_photo"):
            affinity_delta = 0
        else:
            affinity_delta = 0
        rendezvous = ""
    else:  # crit_fail
        if intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy"):
            raw_delta = int(result.get("affinity_delta", -3))
            affinity_delta = min(-3, max(-5, raw_delta if raw_delta < 0 else -3))
        elif intent == "flirt":
            affinity_delta = -2
        elif intent in ("photo_send", "send_photo"):
            affinity_delta = -1
        else:
            raw_delta = int(result.get("affinity_delta", -2))
            affinity_delta = min(-1, max(-3, raw_delta if raw_delta < 0 else -2))
        rendezvous = ""

    if dm_gate.get("max_affinity_delta") is not None and affinity_delta > int(dm_gate["max_affinity_delta"]):
        affinity_delta = int(dm_gate["max_affinity_delta"])
    if is_autonomy_ping_decline:
        affinity_delta = max(0, affinity_delta)
    if dm_pref_aff_mod and check_result.succeeded and not is_autonomy_ping_decline:
        affinity_delta += dm_pref_aff_mod
    elif dm_pref_aff_mod < 0:
        affinity_delta += dm_pref_aff_mod

    _pre_resolve_intent = intent
    resolved_rendezvous, intent = resolve_rendezvous_location(
        session_id=session_id,
        contact_name=contact_name,
        current_loc=current_loc,
        rendezvous=rendezvous,
        reply_text=reply_text,
        known_locations=known_locations,
        existing_appointment=existing_appointment,
        is_reschedule_request=is_reschedule_request,
        intent=intent,
        check_succeeded=check_result.succeeded,
        user_message=user_message,
        history_rows=history_rows,
        scenario=scen_key,
    )
    if _pre_resolve_intent == "meetup" and intent == "chat" and not resolved_rendezvous:
        reply_text = (
            (reply_text.rstrip() + "\n\n" if reply_text.strip() else "")
            + "*(Quarantine Refusal: Civilian contacts decline meetups inside active anomalous quarantine zones.)*"
        )
    if scenario_data.is_anomalous_incursions_scenario(scen_key):
        try:
            from mechanics.world.anomalies.sites import compute_domain_skill_check_modifiers
            _dom_msg_mod = await db.adb(
                compute_domain_skill_check_modifiers,
                session_id,
                session,
                int((player_char or {}).get("user_id") or 0),
                player_char,
                "INT",
            )
            if _dom_msg_mod.get("jam_comms"):
                reply_text = (
                    (reply_text.rstrip() + "\n\n" if reply_text.strip() else "")
                    + "*(Numbers-Station Interference: Subterranean Faraday jamming distorts carrier signal with rhythmic static.)*"
                )
        except Exception:
            pass

    # Save messages to SQLite
    await db.adb(db.save_phone_message, session_id, npc_id, sender="player", message=user_message, intent=intent)
    await db.adb(db.save_phone_message, session_id, npc_id, sender="npc", message=reply_text, intent=intent)
    dm_turn_idx = max(1, len((session or {}).get("history") or []))
    proof_ref = f"dm:{clean_npc_id}:{dm_turn_idx}"
    _dm_trust_delta = 0

    # B12: Bitter rival screenshot/DM receipt (mints/upgrades hard_proof regardless of check outcome)
    is_bitter_rival = score <= -25
    if not is_bitter_rival:
        try:
            from mechanics.social.relationships import relationship_graph as _rg_dm
            _rival_ties = await db.adb(_rg_dm.get_ties, session_id, clean_npc_id or contact_name) or []
            for _rt in _rival_ties:
                if str(_rt.get("status") or "active").lower() != "active":
                    continue
                if str(_rt.get("tie_type") or "").strip().lower() not in ("rival", "enemy"):
                    continue
                _rpa = str(_rt.get("person_a_key") or "").strip().lower()
                _rpb = str(_rt.get("person_b_key") or "").strip().lower()
                if _rg_dm.is_player_person_key(_rpa) or _rg_dm.is_player_person_key(_rpb):
                    is_bitter_rival = True
                    break
        except Exception:
            pass

    _incrim_kws = (
        "secret", "stole", "steal", "affair", "cheating", "bribe",
        "confess", "killed", "broke in", "love you",
    )
    is_incriminating_dm = bool(
        is_intimate
        or intent in ("flirt", "nsfw_photo", "nsfw_video", "spicy_ask", "spicy_send", "send_spicy", "ask_spicy", "nsfw_send", "confess")
        or any(_kw in msg_lower for _kw in _incrim_kws)
    )
    if is_bitter_rival and is_incriminating_dm:
        _rival_fkey = ""
        for _kf in epistemic_ctx.get("known_facts") or []:
            if str(_kf.get("category") or "") in ("affair", "romance", "secret_romance", "intimate", "confession", "secret", "crime"):
                _rival_fkey = str(_kf.get("fact_key") or "")
                break
        if not _rival_fkey and (epistemic_ctx.get("known_facts") or []):
            _rival_fkey = str((epistemic_ctx.get("known_facts") or [])[0].get("fact_key") or "")
        if not _rival_fkey:
            _rival_fkey = f"dm_receipt:{clean_npc_id}:{dm_turn_idx}"
        await db.adb(
            db.upsert_epistemic_fact,
            session_id,
            _rival_fkey,
            category="affair" if (is_intimate or is_romantic or intent == "flirt") else "secret",
            culprit_actor_key="player",
            subject_actor_key=clean_npc_id,
            summary=f"Incriminating DM receipt kept by {contact_name}",
            proof_artifact_ref=proof_ref,
            severity=2,
            heat_score=65,
            decay_day_last_ticked=current_day,
            status="active",
            turn=dm_turn_idx,
        )
        await db.adb(
            db.upsert_epistemic_knowledge,
            session_id,
            _rival_fkey,
            clean_npc_id,
            confidence="hard_proof",
            containment_state="active",
            source_actor_key="player",
            acquisition_channel="dm",
            hop_count=0,
            player_aware=1,
            metadata={"screenshot_risk": True},
            turn=dm_turn_idx,
        )
    elif check_result.succeeded and (is_intimate or intent in ("flirt", "nsfw_photo", "spicy_ask", "spicy_send", "confess")):
        for kf in epistemic_ctx.get("known_facts") or []:
            if str(kf.get("category") or "") in ("affair", "romance", "secret_romance", "intimate", "confession"):
                await db.adb(db.upsert_epistemic_fact, session_id, kf["fact_key"], proof_artifact_ref=proof_ref, turn=dm_turn_idx)
                break

    # B12: Remote DM epistemic containment (hush / discretion / alibi / proof sharing)
    _contain_phrases = (
        "keep this quiet", "stay quiet", "don't tell", "dont tell", "do not tell",
        "alibi", "between us", "hush", "cover for me", "keep my secret", "swear not to tell",
    )
    is_dm_containment = bool(
        intent in ("epistemic_containment", "hush", "alibi")
        or any(_cph in msg_lower for _cph in _contain_phrases)
    )
    if is_dm_containment:
        if intent == "alibi" or "alibi" in msg_lower or "cover for me" in msg_lower:
            _dm_subtype = "deny"
        elif "bribe" in msg_lower or "pay you" in msg_lower:
            _dm_subtype = "hush_bribe"
        elif "proof" in msg_lower or "evidence" in msg_lower:
            _dm_subtype = "present_proof"
        else:
            _dm_subtype = "discretion_request"

        _dm_fact_key = ""
        for _kf in epistemic_ctx.get("known_facts") or []:
            if str(_kf.get("containment_state") or "active") in ("spotted_window", "active"):
                _dm_fact_key = str(_kf.get("fact_key") or "")
                break
        if not _dm_fact_key and (epistemic_ctx.get("known_facts") or []):
            _dm_fact_key = str((epistemic_ctx.get("known_facts") or [])[0].get("fact_key") or "")
        if not _dm_fact_key:
            try:
                _holder_rows = await db.adb(db.get_epistemic_knowledge_rows, session_id, holder_actor_key=clean_npc_id) or []
                for _hr in _holder_rows:
                    if str(_hr.get("containment_state") or "active") in ("spotted_window", "active"):
                        _dm_fact_key = str(_hr.get("fact_key") or "")
                        break
                if not _dm_fact_key:
                    for _hr in _holder_rows:
                        if str(_hr.get("containment_state") or "active") not in ("wiped", "incapacitated"):
                            _dm_fact_key = str(_hr.get("fact_key") or "")
                            break
            except Exception:
                _dm_fact_key = ""
        if _dm_fact_key:
            try:
                from mechanics.social.epistemic.epistemic_engine import resolve_containment_or_epistemic_action as _resolve_dm_ep
                _dm_ep_res = await db.adb(
                    _resolve_dm_ep,
                    session_id,
                    session,
                    _dm_subtype,
                    _dm_fact_key,
                    clean_npc_id,
                    check_result,
                    dm_turn_idx,
                    alibi_claim=user_message if _dm_subtype == "deny" else "",
                    proof_artifact_ref=proof_ref if _dm_subtype == "present_proof" else "",
                )
                if isinstance(_dm_ep_res, dict):
                    _dm_trust_delta = int(_dm_ep_res.get("trust_delta") or 0)
                    affinity_delta += _dm_trust_delta
            except Exception as _dm_ep_err:
                log.warning(f"[phone] Remote DM epistemic containment failed: {_dm_ep_err}")

    # D10: Fall back autonomy ping rendezvous to ping node/current location & clear ping after response
    if is_autonomy_ping_reply and intent == "meetup" and not resolved_rendezvous:
        _ping_node_id = str((active_ping or {}).get("node_id") or "").strip()
        if _ping_node_id:
            try:
                _ping_node = await db.adb(db.get_world_node, session_id, _ping_node_id)
            except Exception:
                _ping_node = None
            if isinstance(_ping_node, dict):
                _pn_primary = str(_ping_node.get("primary_name") or _ping_node.get("name") or "").strip()
                _pn_sub = str(_ping_node.get("sub_name") or "").strip()
                if _pn_primary:
                    resolved_rendezvous = f"{_pn_primary}" + (f" ({_pn_sub})" if _pn_sub else "")
        if not resolved_rendezvous:
            resolved_rendezvous = str(
                (active_ping or {}).get("location_name")
                or (active_ping or {}).get("node_name")
                or current_loc
                or ""
            ).strip()

    # Persist meetup appointment so the NPC appears at the rendezvous location
    if resolved_rendezvous and intent == "meetup":
        # Only save if there is no active appointment for this contact or the location has changed
        if not existing_appointment or existing_appointment.get("rendezvous_location") != resolved_rendezvous:
            await db.adb(db.save_phone_appointment, session_id, npc_id, contact_name, resolved_rendezvous, is_confidential=is_romantic)
            # Update contact known location so spatial queries and world tracker recognize where they are situated
            existing_basic = dict(contact.get("basic_info") or {})
            existing_basic["location"] = resolved_rendezvous
            meet_term = "a romantic date" if is_romantic else "a meetup"
            meet_mem = f"Agreed via DM to meet for {meet_term} at {resolved_rendezvous}"
            await db.adb(
                db.upsert_contact,
                session_id=session_id,
                character_id=player_char.get("id", 0),
                npc_id=npc_id,
                name=contact_name,
                basic_info=existing_basic,
                track=track,
                new_memory=meet_mem
            )
            log.info(f"[phone] Appointment saved: {contact_name} @ {resolved_rendezvous} for session {session_id}")
        if (not is_child_restricted) and check_result.succeeded and not is_autonomy_ping_decline:
            await db.adb(
                record_successful_dm_drive_prime,
                session=session,
                session_id=session_id,
                npc_id=npc_id,
                contact=contact,
                player_char=player_char,
                intent="meetup",
                current_day=current_day,
                resolved_rendezvous=resolved_rendezvous,
                is_romantic=is_romantic,
                turn_updated=dm_turn_idx,
            )

    if is_autonomy_ping_reply or is_autonomy_ping_decline:
        try:
            await db.adb(
                db.apply_world_roster_autonomy_mutations,
                session_id,
                [{"npc_id": clean_npc_id or npc_id, "clear_pending_hangout_ping": True}],
                turn_number=dm_turn_idx,
            )
        except Exception as _ping_clr_err:
            log.warning(f"[phone] Failed to clear pending_hangout_ping for {npc_id}: {_ping_clr_err}")

    # Record memorable flirtation milestone & one-way Phone -> Scene flirt prime
    if (not is_child_restricted) and intent == "flirt" and check_result.succeeded and not is_autonomy_ping_decline:
        await db.adb(
            record_successful_dm_drive_prime,
            session=session,
            session_id=session_id,
            npc_id=npc_id,
            contact=contact,
            player_char=player_char,
            intent="flirt",
            current_day=current_day,
            is_romantic=is_romantic,
            turn_updated=dm_turn_idx,
        )
    if (not is_child_restricted) and intent == "flirt" and check_result.succeeded and affinity_delta >= 2:
        flirt_mem = f"Shared playful, affectionate flirtation via DM with {contact_name}"
        await db.adb(
            db.upsert_contact,
            session_id=session_id,
            character_id=player_char.get("id", 0),
            npc_id=npc_id,
            name=contact_name,
            track=track,
            new_memory=flirt_mem
        )
        try:
            from mechanics.intimacy.ledger import record_intimate_turn_encounter
            turn_dm = max(1, len((session or {}).get("history") or []))
            record_intimate_turn_encounter(
                session_id=session_id,
                character_id=npc_id,
                character_name=contact_name,
                character_gender=str(contact.get("gender") or ""),
                partner_id="player",
                partner_name=str(player_char.get("name") or "Player"),
                milestone_event="dm_flirt",
                turn_number=turn_dm,
                day_number=current_day,
                location="Phone DM",
                custom_summary=flirt_mem,
                is_physical_override=False,
            )
        except Exception as _dm_led_err:
            log.warning(f"[phone] Failed to record DM flirt milestone: {_dm_led_err}")

    # Unified Social Energy drain, gentle Vibe shift, soft daily taper, milestone gates & Tier 1 Dossier Unlock
    dm_digestion_capped = False
    dm_milestone_gate: Optional[str] = None
    dm_discovered_facts = []
    dm_energy_after = dm_pre_energy
    dm_max_energy_after = int(dm_pre_comp.get("max_composure") or dm_npc_profile.max_social_energy)
    dm_band_after = "Engaged"
    dm_vibe_after = int(dm_pre_comp.get("vibe_score") or 0)
    dm_vibe_tier_after = dm_pre_vibe_tier
    dm_energy_drain = 0
    dm_state_after = dm_pre_state
    dm_clear_air_after = dm_pre_clear_air
    if is_contact_eligible(name=contact_name, role=role, scenario=scen_key):
        from mechanics.social.relationships import consequences as _soc_conseq

        turn_dm_idx = max(1, len((session or {}).get("history") or []))
        char_id_val = int(player_char.get("id", 0) or 0)
        if intent_category == "flirt":
            dm_social_cat = "flirty"
        elif intent_category == "spicy":
            dm_social_cat = "lewd"
        elif intent_category == "meetup":
            dm_social_cat = "utility"
        elif intent_category == "photo":
            dm_social_cat = "flirty" if (is_intimate and not is_child_restricted) else "friendly"
        elif intent_category == "rumor":
            dm_social_cat = "friendly"
        elif intent_category is None:
            dm_social_cat = "deep"
        else:
            _cls_cat = str(dm_cls.get("social_category") or "friendly")
            dm_social_cat = _cls_cat if _cls_cat not in ("quest", "utility", "exit") else "friendly"

        dm_is_exempt_drain = bool(intent_category == "meetup" or is_spicy_warm_continuity)
        dm_drain_info = _soc_pacing.compute_social_energy_drain(
            outcome_tier=check_result.tier,
            category=dm_social_cat,
            profile=dm_npc_profile,
            vibe_tier=dm_pre_vibe_tier,
            social_drain_mult=float(_dm_p_nc.get("social_drain_mult", 1.0) or 1.0),
            banter_social_energy_mult=float(_dm_p_nc.get("banter_social_energy_mult", 1.0) or 1.0),
            is_dm=True,
            is_exempt=dm_is_exempt_drain,
            is_free_hostile=bool(dm_cls.get("is_hostile_or_pushy")),
        )
        dm_energy_drain = int(dm_drain_info["drain"])
        if intent_category == "meetup":
            dm_vibe_delta = 1 if (check_result.succeeded and not is_autonomy_ping_decline) else 0
        elif check_result.tier == "crit_success":
            dm_vibe_delta = 2
        elif check_result.tier == "success":
            dm_vibe_delta = 1
        elif check_result.tier == "crit_fail":
            dm_vibe_delta = -3
        else:
            dm_vibe_delta = -1
        if dm_pref_aff_mod < 0:
            dm_vibe_delta -= 1
        if dm_cls.get("is_hostile_or_pushy"):
            dm_vibe_delta -= 2

        dm_raw_aff = affinity_delta
        dm_keep_wrapup_for_meetup = bool(intent_category == "meetup" and dm_pre_state == "warm_wrapup" and dm_pre_energy <= 0)
        dm_milestone_ctx = {
            "track": track,
            "shared_intimate_count": dm_shared_cnt,
        }

        def _apply_dm_pacing_and_taper():
            with db.UnitOfWork():
                if dm_keep_wrapup_for_meetup:
                    _comp_res = dict(dm_pre_comp)
                    _band = _soc_pacing.derive_energy_band_and_vibe(
                        0,
                        max(1, int(_comp_res.get("max_composure") or dm_npc_profile.max_social_energy)),
                        int(_comp_res.get("vibe_score") or 0),
                        "warm_wrapup",
                        clear_the_air_required=bool(int(_comp_res.get("clear_the_air_required") or 0) == 1),
                    )
                    _comp_res["energy_band"] = _band["energy_band"]
                    _comp_res["vibe_score"] = _band["vibe_score"]
                    _comp_res["vibe_tier"] = _band["vibe_tier"]
                else:
                    _comp_res = _soc_pacing.apply_social_energy_and_vibe_turn(
                        session_id,
                        social_npc_key,
                        drain=dm_energy_drain,
                        vibe_delta=dm_vibe_delta,
                        category=dm_social_cat,
                        profile=dm_npc_profile,
                        current_day=current_day,
                        current_minute=current_minute,
                        scenario=scen_key,
                        outcome_tier=check_result.tier,
                        is_romantic_continuity=is_spicy_warm_continuity,
                        is_free_hostile=bool(dm_cls.get("is_hostile_or_pushy")),
                        is_on_date=bool(is_romantic and existing_appointment),
                        relationship_score=score,
                        turn_updated=turn_dm_idx,
                    )
                _dig_res = None
                if dm_raw_aff > 0:
                    _dig_res = _soc_pacing.apply_soft_daily_affinity_taper(
                        session_id,
                        char_id_val,
                        social_npc_key,
                        raw_delta=dm_raw_aff,
                        current_score=score,
                        current_day=current_day,
                        is_on_date=bool(is_romantic and existing_appointment),
                        is_gift=False,
                        is_confession=False,
                        milestone_ctx=dm_milestone_ctx,
                        turn_updated=turn_dm_idx,
                    )
                return _comp_res, _dig_res

        _dm_comp_after, digestion_res = await db.adb(_apply_dm_pacing_and_taper)
        dm_max_energy_after = int(_dm_comp_after.get("max_composure") or dm_npc_profile.max_social_energy)
        dm_energy_after = int(_dm_comp_after.get("current_composure") if _dm_comp_after.get("current_composure") is not None else dm_max_energy_after)
        dm_band_after = str(_dm_comp_after.get("energy_band") or dm_band_after)
        dm_vibe_after = int(_dm_comp_after.get("vibe_score") or 0)
        dm_vibe_tier_after = str(_dm_comp_after.get("vibe_tier") or dm_vibe_tier_after)
        dm_state_after = str(_dm_comp_after.get("composure_state") or dm_state_after)
        dm_clear_air_after = bool(int(_dm_comp_after.get("clear_the_air_required") or 0) == 1)
        if digestion_res is not None:
            affinity_delta = int(digestion_res.get("applied_delta", affinity_delta))
            dm_digestion_capped = bool(digestion_res.get("capped"))
            dm_milestone_gate = digestion_res.get("milestone_gate")
        if check_result.succeeded and str(intent_category or intent or "").lower() in ("chat", "friendly", "personal", "flirt"):
            dm_cat = "flirt_chemistry" if (not is_child_restricted and str(intent_category or intent or "").lower() == "flirt") else "get_to_know"
            dm_discovered_facts = await db.adb(
                _soc_conseq.select_and_record_dialogue_discoveries,
                session_id,
                char_id_val,
                contact_name,
                category=dm_cat,
                topic_id=f"dm_{intent or 'chat'}",
                action_text=str(user_message or ""),
                outcome_tier="success",
                contact_obj=contact,
                scenario=scen_key,
                turn_number=turn_dm_idx,
            )
            dm_natural_facts = await db.adb(
                _soc_conseq.extract_natural_dialogue_discoveries,
                session_id,
                char_id_val,
                contact_name,
                contact_obj=contact,
                narrative_text=str(reply_text or ""),
                action_text=str(user_message or ""),
                check_succeeded=True,
                scenario=scen_key,
                turn_number=turn_dm_idx,
            )
            if dm_natural_facts:
                dm_discovered_facts = list(dm_discovered_facts or []) + list(dm_natural_facts)

    # Update affinity score — guard against ineligible NPCs (teachers, parents, store clerks) slipping through
    # Note: _dm_trust_delta (remote epistemic containment) is already folded into affinity_delta before soft taper/milestone gating.
    if affinity_delta != 0:
        if is_contact_eligible(name=contact_name, role=role, scenario=scen_key):
            new_score = clamp_score(score + affinity_delta)
            await db.adb(db.update_contact_score, session_id, npc_id, new_score, character_id=player_char.get("id", 0))
        else:
            log.info(f"[phone] Skipping affinity update for ineligible contact '{contact_name}' (role: {role}).")


    # Automatically create Digital Media Item(s) in player inventory if photo/video received
    digital_item_id = None
    digital_item_ids: list[int] = []
    media_type_created = None
    if check_result.succeeded:
        media_persist_res = await db.adb(
            persist_dm_media_items_and_milestone,
            session=session,
            session_id=session_id,
            npc_id=npc_id,
            contact=contact,
            contact_name=contact_name,
            track=track,
            player_char=player_char,
            reply_text=reply_text,
            intent=intent,
            current_day=current_day,
        )
        digital_item_id = media_persist_res.get("digital_item_id")
        digital_item_ids = list(media_persist_res.get("digital_item_ids") or [])
        media_type_created = media_persist_res.get("media_type_created")
        if (
            (not is_child_restricted)
            and not is_autonomy_ping_decline
            and intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy", "spicy_send", "send_spicy", "nsfw_send")
        ):
            await db.adb(
                record_successful_dm_drive_prime,
                session=session,
                session_id=session_id,
                npc_id=npc_id,
                contact=contact,
                player_char=player_char,
                intent=intent,
                current_day=current_day,
                is_romantic=is_romantic,
                turn_updated=dm_turn_idx,
            )

    # Progressive NSFW DM Dossier Discoveries (spicy media undergarments + inquiry/kink unlocks)
    from content.scenario_data import is_nsfw_scenario as _is_nsfw_dm_rec
    if (not is_child_restricted) and _is_nsfw_dm_rec(scen_key) and is_contact_eligible(name=contact_name, role=role, scenario=scen_key):
        _dm_recs_to_save: list[dict[str, str]] = []
        if check_result.succeeded and intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy"):
            if bra_str:
                _dm_recs_to_save.append({"fact_category": "undergarment", "fact_key": "undergarment:bra", "fact_value": "bra"})
            if und_str:
                _dm_recs_to_save.append({"fact_category": "undergarment", "fact_key": "undergarment:underwear", "fact_value": "underwear"})
        if (
            check_result.succeeded
            and (app_data.get("erotic_openness") or app_data.get("openness"))
            and any(w in msg_lower for w in ("openness", "how bold", "how adventurous", "shy in bed", "prude", "boundaries"))
        ):
            _can_dm_op = (not is_prude) or (dm_comfort["stage"] in ("warming_up", "trusting_private") and score >= 40)
            if _can_dm_op:
                _dm_recs_to_save.append({
                    "fact_category": "openness",
                    "fact_key": f"openness:{op_tier}",
                    "fact_value": get_erotic_openness_label(op_tier).split("(")[0].strip(),
                })
        if check_result.succeeded and any(w in msg_lower for w in ("sensitive spot", "erogenous", "turn on", "turn-on", "kink", "fetish", "like in bed", "turn off", "turn-off")):
            _can_dm_inq = (not is_prude) or (dm_comfort["stage"] in ("warming_up", "trusting_private") and score >= 70)
            if _can_dm_inq:
                if "sensitive" in msg_lower or "erogenous" in msg_lower or "turn on" in msg_lower:
                    for _s_dm in [x.strip() for x in str(app_data.get("sensitive_spots") or "").split(",") if x.strip()][:1]:
                        _sc = re.sub(r'\([^)]*\)', '', _s_dm).strip()
                        if _sc and _sc.lower() not in ("none", "unknown"):
                            _dm_recs_to_save.append({"fact_category": "sensitive_spot", "fact_key": f"sensitive_spot:{_sc.lower()}", "fact_value": _sc})
                elif "kink" in msg_lower or "fetish" in msg_lower:
                    _fk = str(app_data.get("fetishes") or "").strip()
                    if _fk and _fk.lower() not in ("none", "unknown", "none (vanilla)"):
                        _dm_recs_to_save.append({"fact_category": "kink", "fact_key": f"kink:{_fk.lower()}", "fact_value": _fk})
                elif "turn off" in msg_lower or "turn-off" in msg_lower:
                    for _to_dm in [x.strip() for x in str(app_data.get("turn_offs") or "").split(",") if x.strip()][:1]:
                        if _to_dm and _to_dm.lower() not in ("none", "unknown"):
                            _dm_recs_to_save.append({"fact_category": "turn_off", "fact_key": f"turn_off:{_to_dm.lower()}", "fact_value": _to_dm})
        for _dt in dm_triggered_discoveries[:2]:
            _dm_recs_to_save.append(_dt)
        if _dm_recs_to_save:
            try:
                _dedup_dm: list[dict[str, str]] = []
                _seen_dm_k: set[str] = set()
                for _dr_dm in _dm_recs_to_save:
                    if _dr_dm["fact_key"] not in _seen_dm_k:
                        _seen_dm_k.add(_dr_dm["fact_key"])
                        _dedup_dm.append(_dr_dm)
                _prev_dm_rows = await db.adb(
                    db.get_contact_dossier_discoveries,
                    session_id,
                    int((player_char or {}).get("id") or 0),
                    contact_name,
                ) or []
                _prev_dm_keys = {str(r.get("fact_key") or "").lower() for r in _prev_dm_rows}
                _fresh_dm = [r for r in _dedup_dm[:3] if r["fact_key"] not in _prev_dm_keys]
                if _fresh_dm:
                    from mechanics.social.relationships.consequences import build_intimate_discovery_pills

                    await db.adb(
                        db.record_contact_dossier_discoveries,
                        session_id,
                        contact_name,
                        _fresh_dm,
                        discovered_turn=dm_turn_idx,
                        primary_character_id=int((player_char or {}).get("id") or 0),
                        discovery_source="dm",
                    )
                    _dm_pills = build_intimate_discovery_pills(
                        _fresh_dm,
                        lang=str((session or {}).get("language") or "en"),
                    )
                    if _dm_pills and isinstance(dm_discovered_facts, list):
                        for _fp_pill in _dm_pills:
                            dm_discovered_facts.append({"fact_category": "pill", "fact_value": _fp_pill})
            except Exception as _dm_disc_err:
                log.warning(f"[phone] Failed to record DM intimate discoveries: {_dm_disc_err}")

    if intent_category and not (is_autonomy_ping_reply and intent_category == "meetup"):
        meta = {}
        if intent_category == "flirt":
            existing_hist = list(daily_limits["flirt"].get("history", []))
            existing_hist.append({
                "attempt": flirt_attempt_num,
                "outcome": check_result.tier,
                "succeeded": check_result.succeeded,
            })
            meta["history"] = existing_hist
        elif intent_category == "meetup":
            if is_reschedule_request:
                meta["relocations_used"] = relocation_num
            else:
                meta["relocations_used"] = 0

        await db.adb(
            db.record_phone_daily_interaction,
            session_id=session_id,
            npc_id=npc_id,
            current_day=current_day,
            intent=intent_category,
            outcome=check_result.tier,
            metadata=meta,
            is_over_limit=False
        )

    if intent_category == "rumor" and check_result.succeeded and reply_text:
        from .player_dm import _emit_phone_dm_situation_signal

        await db.adb(_emit_phone_dm_situation_signal, session_id, npc_id, reply_text)

    updated_limits = await db.adb(db.get_phone_daily_limits, session_id, npc_id, current_day)

    media_dropped = None
    if digital_item_id:
        media_dropped = {
            "id": digital_item_id,
            "media_type": media_type_created or "photo",
            "contact_name": contact_name,
            "contact_npc_id": npc_id,
        }

    return {
        "reply_text": reply_text,
        "affinity_delta": affinity_delta,
        "rendezvous_location": resolved_rendezvous,
        "is_romantic": is_romantic,
        "intent": intent,
        "new_score": clamp_score(score + affinity_delta),
        "digital_item_id": digital_item_id,
        "digital_item_ids": digital_item_ids,
        "media_type_created": media_type_created,
        "media_dropped": media_dropped,
        "daily_limits": updated_limits,
        "daily_digestion_capped": dm_digestion_capped,
        "milestone_gate": dm_milestone_gate,
        "discovered_facts": dm_discovered_facts,
        "social_energy": dm_energy_after,
        "max_social_energy": dm_max_energy_after,
        "energy_band": dm_band_after,
        "vibe_score": dm_vibe_after,
        "vibe_tier": dm_vibe_tier_after,
        "social_energy_drain": dm_energy_drain,
        "composure_state": dm_state_after,
        "clear_the_air_required": dm_clear_air_after,
        "check_result": {
            "stat": stat_name,
            "requirement": req,
            "chance": check_result.chance,
            "tier": check_result.tier,
            "tier_label": check_result.tier_label,
            "succeeded": check_result.succeeded,
            "edge_hint": dm_edge_hint,
        }
    }

