from __future__ import annotations

import logging
import re
from typing import Any, Optional, Tuple

import db
import mechanics.phone
from content import scenario_data
from game_engine.prompts.prompt_layout import build_side_channel_language_directive
from mechanics.characters.physical_state.venues_barriers import is_discreet_venue, is_private_venue
from mechanics.characters.rosters.origin_mode import is_child_player_profile
from mechanics.characters.rosters.roster_tags import is_child_record
from mechanics.social.drives import PHONE_PRIME_PRIORITY, evaluate_drive_eligibility
from mechanics.social.relationships.relationships_engine import clamp_score, is_contact_eligible

log = logging.getLogger("hikayat.phone")


async def handle_dm_over_limit(
    *,
    session_id: int,
    npc_id: str,
    contact_name: str,
    role: str,
    traits: str,
    score: int,
    track: str,
    is_romantic: bool,
    scen_key: str,
    intent: str,
    intent_category: str,
    daily_limits: dict[str, Any],
    existing_appointment: Optional[dict[str, Any]],
    player_char: dict[str, Any],
    user_message: str,
    current_day: int,
    session: Optional[dict[str, Any]] = None,
    speaker_gender: str = "",
    is_child_contact: bool = False,
) -> dict[str, Any]:
    """Handles over-limit phone DM attempts with escalating badgering penalties."""
    over_count = daily_limits.get(intent_category, {}).get("over_limit_count", 0) + 1
    if intent_category == "chat":
        affinity_delta = 0
    elif over_count == 1:
        affinity_delta = -1 if intent in ("spicy_send", "send_spicy", "nsfw_send") else 0
    elif over_count == 2:
        affinity_delta = -2
    elif over_count == 3:
        affinity_delta = -4
    else:
        affinity_delta = -6

    system_prompt = (
        f"You are {contact_name}, an NPC contact in a {scen_key} story.\n"
        f"Role: {role}. Traits: {traits}. Relationship Affinity: {score} ({track.capitalize()} track).\n"
        f"SITUATION: The player is repeatedly attempting an action ({intent_category}) that has exceeded today's daily limit.\n"
        f"This is over-limit attempt #{over_count} from the player today.\n"
        f"Guidelines for Attempt #{over_count}:\n"
    )
    if over_count == 1:
        system_prompt += (
            "- ATTEMPT #1 (Boundary / Friendly Refusal): Respond in-character by politely or casually declining for today.\n"
            "- Mention you've shared enough for today, have errands/classes to get to, or let's pick it up tomorrow.\n"
        )
    elif over_count == 2:
        system_prompt += (
            "- ATTEMPT #2 (Irritated / Annoyed): Express clear annoyance that they are asking or sending again after being declined.\n"
            "- Remind them firmly to stop pushing it.\n"
        )
    else:
        system_prompt += (
            f"- ATTEMPT #{over_count} (Severe Badgering / Harassment): Express strong irritation, disgust, or cold disapproval.\n"
            "- Call them out for relentlessly badgering you and crossing boundaries.\n"
        )
    _sess_for_lang = session if isinstance(session, dict) else ((await db.adb(db.get_session, session_id)) or {})
    system_prompt += (
        "Write a short, realistic mobile text reply (1-2 sentences) in natural messaging style.\n"
        + (
            (_ref_dir + "\n")  # pylint: disable=used-before-assignment
            if (_ref_dir := build_side_channel_language_directive(
                _sess_for_lang,
                text_fields=("reply_text",),
                style="sms",
                speaker_gender=speaker_gender,
                recipient_gender=str(player_char.get("gender") or ""),
            ))
            else ""
        )
        + "Respond with ONLY a single valid JSON object matching:\n"
        '{"reply_text": "string"}'
    )
    user_prompt = f"Player ({player_char.get('name', 'Hero')}): {user_message}\nGenerate {contact_name}'s refusal text reply:"

    reply_text = None
    try:
        res_json = await mechanics.phone.call_llm_json(
            system_prompt,
            user_prompt,
            temperature=0.7,
            is_nsfw=(False if is_child_contact else scenario_data.uses_nsfw_model(scen_key)),
            use_utility=True,
        )
        reply_text = (res_json.get("reply_text") or "").strip()
    except Exception as e:
        log.warning(f"[phone] Failed to generate LLM over-limit refusal: {e}")

    if not reply_text:
        if intent_category == "flirt":
            if over_count == 1:
                reply_text = "Haha, you're sweet, but let's give the charm a break for today! Let's talk about something else 😊"
            elif over_count == 2:
                reply_text = "Okay, I told you to take it easy on the flirting. It's getting a bit much right now."
            else:
                reply_text = "Are you listening to me at all? Stop trying to flirt with me, I'm seriously getting annoyed."
        elif intent_category == "meetup":
            if over_count == 1:
                if existing_appointment:
                    reply_text = f"We already settled our plans for today at {existing_appointment.get('rendezvous_location')}! Let's stick with that for now."
                else:
                    reply_text = "I already told you I can't meet up today! Let's catch up another time."
            elif over_count == 2:
                reply_text = "I told you, I can't keep rearranging or meeting up again today. Stop bugging me about it."
            else:
                reply_text = "Enough already. I'm not changing plans or meeting with you today, drop it."
        elif intent_category == "photo":
            if over_count == 1:
                reply_text = "That's enough photos for today! My camera is going away before my battery dies haha 📸"
            elif over_count == 2:
                reply_text = "I already told you no more photos today. Please stop asking."
            else:
                reply_text = "Seriously? Stop badgering me for photos. It's really obnoxious."
        elif intent_category == "spicy":
            if over_count == 1:
                reply_text = "Definitely not sending anything like that anymore today. Let's change the subject."
            elif over_count == 2:
                reply_text = "I said no more spicy stuff today. Stop pushing it, seriously."
            else:
                reply_text = "What is wrong with you? Stop sending or asking for that. You're being genuinely creepy now."
        elif intent_category == "rumor":
            if over_count == 1:
                reply_text = "That's all the gossip I've got for today! I'm not a 24/7 bulletin board haha 🤫"
            elif over_count == 2:
                reply_text = "I told you I don't have any more rumors. Stop digging."
            else:
                reply_text = "I'm not helping you spread or dig up any more gossip today. Drop it."
        elif intent_category == "chat":
            if over_count == 1:
                reply_text = "Hey, I've got my hands full right now—let's catch up in person or text more tomorrow! 😊"
            else:
                reply_text = "Still tied up with things on my end today! Let's pick this up tomorrow 😊"
        else:
            reply_text = "Let's take a break for today."

    def _persist_over_limit_dm():
        with db.UnitOfWork():
            db.save_phone_message(session_id, npc_id, sender="player", message=user_message, intent=intent)
            db.save_phone_message(session_id, npc_id, sender="npc", message=reply_text, intent=intent)

            if affinity_delta != 0:
                if is_contact_eligible(name=contact_name, role=role, scenario=scen_key):
                    new_score = clamp_score(score + affinity_delta)
                    db.update_contact_score(session_id, npc_id, new_score, character_id=player_char.get("id", 0))

            return db.record_phone_daily_interaction(
                session_id=session_id,
                npc_id=npc_id,
                current_day=current_day,
                intent=intent_category,
                outcome="over_limit",
                is_over_limit=True,
            )

    updated_limits = await db.adb(_persist_over_limit_dm)

    return {
        "reply_text": reply_text,
        "affinity_delta": affinity_delta,
        "rendezvous_location": "",
        "is_romantic": is_romantic,
        "intent": intent,
        "new_score": clamp_score(score + affinity_delta),
        "digital_item_id": None,
        "media_type_created": None,
        "daily_limits": updated_limits,
        "check_result": {
            "stat": "CHA",
            "chance": 0,
            "tier": "fail",
            "tier_label": "Over Limit",
            "succeeded": False,
        },
    }


_DM_MEDIA_TAG_RE = re.compile(
    r"\[Attached\s+(?:Bonus\s+)?(Intimate\s+)?(Photo|Video)\s*:\s*([^\]]+)\]",
    re.IGNORECASE,
)

_MEDIA_CAPTION_PREFIXES = (
    "Attached Bonus Intimate Video:",
    "Attached Bonus Video:",
    "Attached Bonus Intimate Photo:",
    "Attached Bonus Photo:",
    "Bonus Intimate Video:",
    "Bonus Video:",
    "Bonus Intimate Photo:",
    "Bonus Photo:",
    "Attached Intimate Video:",
    "Attached Video:",
    "Attached Intimate Photo:",
    "Attached Photo:",
    "Intimate Video:",
    "Video:",
    "Intimate Photo:",
    "Photo:",
)


def persist_dm_media_items_and_milestone(
    *,
    session: dict[str, Any],
    session_id: int,
    npc_id: str,
    contact: dict[str, Any],
    contact_name: str,
    track: str,
    player_char: dict[str, Any],
    reply_text: str,
    intent: str,
    current_day: int,
) -> dict[str, Any]:
    """Creates Digital Media Item(s) for all DM photo/video tags and records milestone memories."""
    from mechanics.items import create_digital_media_item

    scen_key = str((session or {}).get("scenario") or "")
    is_child_contact = is_child_record(contact, scen_key=scen_key)
    if is_child_contact:
        track = "platonic"

    parsed_attachments: list[Tuple[str, str]] = []
    for intimate_kw, kind_kw, raw_cap in _DM_MEDIA_TAG_RE.findall(reply_text or ""):
        m_type = f"{'nsfw_' if intimate_kw else ''}{'video' if kind_kw.lower() == 'video' else 'photo'}"
        if is_child_contact and ("nsfw" in m_type or "intimate" in m_type):
            continue
        cap = raw_cap.strip()
        if cap:
            parsed_attachments.append((m_type, cap))

    if not parsed_attachments:
        if (not is_child_contact) and intent in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy") and reply_text:
            fallback_type = "nsfw_video" if "video" in intent else "nsfw_photo"
            parsed_attachments.append((fallback_type, reply_text))
        elif intent in ("photo", "video", "photo_ask", "ask_photo") and reply_text:
            fallback_type = "video" if "video" in intent else "photo"
            parsed_attachments.append((fallback_type, reply_text))

    digital_item_ids: list[int] = []
    media_types_created: list[str] = []
    has_nsfw_media = False
    p_uid = player_char.get("user_id") or session.get("user_id") or session.get("owner_id")
    turn_dm = max(1, len((session or {}).get("history") or []))

    for media_type, media_caption in parsed_attachments:
        if is_child_contact and ("nsfw" in media_type.lower() or "intimate" in media_type.lower()):
            continue
        if media_type in ("nsfw_video", "intimate_video", "nsfw_photo", "intimate_photo"):
            has_nsfw_media = True
        if p_uid:
            created_id = create_digital_media_item(
                user_id=p_uid,
                contact_name=contact_name,
                media_type=media_type,
                caption=media_caption,
                tags=["misc", "digital"],
                contact_npc_id=npc_id,
                session_id=session_id,
                character_id=player_char.get("id"),
            )
            if created_id:
                digital_item_ids.append(int(created_id))
                media_types_created.append(media_type)

        clean_cap = media_caption.strip().lstrip("[").rstrip("]").strip()
        lower_cap = clean_cap.lower()
        for prefix in _MEDIA_CAPTION_PREFIXES:
            if lower_cap.startswith(prefix.lower()):
                clean_cap = clean_cap[len(prefix):].strip()
                break

        if media_type in ("nsfw_video", "intimate_video"):
            media_mem = f"Exchanged intimate video via DM: {contact_name} ({clean_cap})"
        elif media_type in ("nsfw_photo", "intimate_photo"):
            media_mem = f"Exchanged intimate photo via DM: {contact_name} ({clean_cap})"
        elif media_type == "video":
            media_mem = f"Exchanged video clip via DM: {contact_name} ({clean_cap})"
        else:
            media_mem = f"Exchanged casual photo via DM: {contact_name} ({clean_cap})"

        db.upsert_contact(
            session_id=session_id,
            character_id=player_char.get("id", 0),
            npc_id=npc_id,
            name=contact_name,
            track=track,
            new_memory=media_mem,
        )
        if not is_child_contact:
            try:
                from mechanics.intimacy.ledger import record_intimate_turn_encounter

                dm_ev_tag = f"dm_{media_type}"
                record_intimate_turn_encounter(
                    session_id=session_id,
                    character_id=npc_id,
                    character_name=contact_name,
                    character_gender=str(contact.get("gender") or ""),
                    partner_id="player",
                    partner_name=str(player_char.get("name") or "Player"),
                    milestone_event=dm_ev_tag,
                    turn_number=turn_dm,
                    day_number=current_day,
                    location="Phone DM",
                    custom_summary=media_mem,
                    is_physical_override=False,
                )
            except Exception as _dm_med_err:
                log.warning(f"[phone] Failed to record DM media milestone: {_dm_med_err}")

    if has_nsfw_media and not is_child_contact:
        record_successful_dm_drive_prime(
            session=session,
            session_id=session_id,
            npc_id=npc_id,
            contact=contact,
            player_char=player_char,
            intent="nsfw_photo",
            current_day=current_day,
            turn_updated=turn_dm,
        )

    return {
        "digital_item_id": digital_item_ids[0] if digital_item_ids else None,
        "digital_item_ids": digital_item_ids,
        "media_type_created": media_types_created[0] if media_types_created else (parsed_attachments[0][0] if parsed_attachments else None),
        "media_types_created": media_types_created,
    }


def record_successful_dm_drive_prime(
    *,
    session: dict[str, Any] | None,
    session_id: int,
    npc_id: str,
    contact: dict[str, Any] | None,
    player_char: dict[str, Any] | None,
    intent: str,
    current_day: int,
    resolved_rendezvous: str = "",
    is_romantic: bool = False,
    turn_updated: int = 0,
    conn: Any = None,
) -> str:
    """Stamp one-way Phone -> Scene drive priming (`flirt` | `spicy` | `meetup`) on eligible non-child threads."""
    sid = int(session_id or 0)
    clean_nid = str(npc_id or "").strip()
    if not sid or not clean_nid:
        return ""

    sess = dict(session) if isinstance(session, dict) else {}
    scen_key = str(sess.get("scenario") or "")
    c_dict = dict(contact) if isinstance(contact, dict) else {"npc_id": clean_nid, "name": clean_nid}
    basic = c_dict.get("basic_info") if isinstance(c_dict.get("basic_info"), dict) else {}
    contact_name = str(c_dict.get("name") or clean_nid)
    role = str(basic.get("role") or basic.get("occupation") or c_dict.get("role") or "")

    if is_child_record(c_dict, scen_key=scen_key) or is_child_player_profile(sess, player_char):
        return ""
    if not is_contact_eligible(
        c_dict if c_dict.get("name") else contact_name,
        role=role,
        scenario=scen_key,
        session_id=sid,
        preloaded_session=sess,
        skip_session_lookup=True,
    ):
        return ""

    comp_row = db.get_npc_social_composure(sid, clean_nid, conn=conn)
    elig = evaluate_drive_eligibility(
        c_dict,
        player_char=player_char or {},
        session={**sess, "id": sid},
        composure_row=comp_row,
        conn=conn,
    )
    if elig.get("hard_excluded") or elig.get("fidelity_blocked"):
        return ""

    int_low = str(intent or "").strip().lower()
    if int_low in ("nsfw_photo", "nsfw_video", "spicy_ask", "ask_spicy", "spicy_send", "send_spicy", "nsfw_send"):
        prime_kind = "spicy"
    elif int_low == "meetup" and resolved_rendezvous:
        is_private_or_romantic = bool(
            is_romantic
            or is_private_venue(resolved_rendezvous)
            or is_discreet_venue(resolved_rendezvous, session_id=0 if conn is not None else sid)
        )
        if not is_private_or_romantic:
            return ""
        prime_kind = "meetup"
    elif int_low == "flirt":
        prime_kind = "flirt"
    else:
        return ""

    cur_day = max(1, int(current_day or 1))
    existing = db.get_npc_drive_state(sid, clean_nid, conn=conn) or {}
    ex_prime = str(existing.get("phone_prime") or "none").strip().lower()
    ex_day = int(existing.get("phone_prime_day") or 0)
    if ex_day == cur_day and PHONE_PRIME_PRIORITY.get(ex_prime, 0) > PHONE_PRIME_PRIORITY.get(prime_kind, 0):
        return ex_prime

    db.stamp_npc_phone_drive_prime(
        sid,
        clean_nid,
        prime_kind,
        cur_day,
        turn_updated=int(turn_updated or 0),
        conn=conn,
    )
    return prime_kind


def persist_dm_media_item_and_milestone(
    *,
    session: dict[str, Any],
    session_id: int,
    npc_id: str,
    contact: dict[str, Any],
    contact_name: str,
    track: str,
    player_char: dict[str, Any],
    reply_text: str,
    intent: str,
    current_day: int,
) -> Tuple[Optional[int], Optional[str]]:
    """Backwards-compatible single-item wrapper for DM media persistence."""
    res = persist_dm_media_items_and_milestone(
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
    return res["digital_item_id"], res["media_type_created"]
