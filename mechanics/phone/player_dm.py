from __future__ import annotations
import logging
import random
import re
import db
from content import scenario_data
import mechanics.phone
from game_engine.prompts.narration_contract import resolve_protagonist_voice
from game_engine.prompts.prompt_layout import build_side_channel_language_directive
from typing import Any, Dict, List, Optional
from mechanics.characters.rosters.roster_tags import is_child_record
from .dm_grounding import (
    format_dm_history_for_prompt,
    is_child_dm_intent_blocked,
    is_child_dm_text_blocked,
)
from .media_captions import (
    generate_player_casual_photo,
    generate_player_spicy_photo
)

log = logging.getLogger("hikayat.phone")


def _resolve_dm_protocol_for_targets(
    session: Dict[str, Any],
    player_char: Dict[str, Any],
    contact: Dict[str, Any],
    *,
    group_participants: Optional[List[Dict[str, Any]]] = None,
    factions: Optional[List[Dict[str, Any]]] = None,
    is_player_sender: bool = True,
) -> Any:
    """Resolves DeferenceProtocol for 1-on-1 or multi-participant group DM threads."""
    from mechanics.social.factions.hierarchy import resolve_deference_protocol, resolve_social_standing

    scen_key = str(session.get("scenario") or "fantasy")
    lang = str(session.get("narration_language") or session.get("language") or "en")
    candidates: List[Dict[str, Any]] = [contact]
    for gp in (group_participants or []):
        if isinstance(gp, dict) and gp.get("name"):
            gp_low = str(gp["name"]).strip().lower()
            if gp_low != str(contact.get("name") or "").strip().lower():
                candidates.append(gp)

    best_target = contact
    best_key = (-1, -1)
    _loc = str(session.get("current_location") or "")
    _cur_min = session.get("current_minute")
    for cand in candidates:
        st = resolve_social_standing(
            cand, factions=factions, scenario=scen_key, location=_loc, current_minute=_cur_min
        )
        # Visible (non-incognito) authorities outrank undercover ones so a disguised sovereign
        # never masks the formal protocol owed to a visible Director/Noble in the same thread.
        cand_key = (0 if st.is_incognito else 1, st.authority_tier)
        if cand_key > best_key:
            best_key = cand_key
            best_target = cand

    is_group = len(candidates) > 1
    bystanders = [c for c in candidates if c is not best_target]
    if is_player_sender:
        proto = resolve_deference_protocol(
            player_char,
            best_target,
            session=session,
            factions=factions,
            relationship=best_target,
            bystanders=bystanders,
            is_private=not is_group,
            language=lang,
            narrative_style=str(session.get("narrative_style") or ""),
            is_speaker_player=True,
            is_target_player=False,
        )
        if proto.mode == "peer_casual":
            rev = resolve_deference_protocol(
                best_target,
                player_char,
                session=session,
                factions=factions,
                relationship=best_target,
                bystanders=bystanders,
                is_private=not is_group,
                language=lang,
                narrative_style=str(session.get("narrative_style") or ""),
                is_speaker_player=False,
                is_target_player=True,
            )
            if rev.is_reverse:
                return rev
        return proto

    rev_first = resolve_deference_protocol(
        best_target,
        player_char,
        session=session,
        factions=factions,
        relationship=best_target,
        bystanders=bystanders,
        is_private=not is_group,
        language=lang,
        narrative_style=str(session.get("narrative_style") or ""),
        is_speaker_player=False,
        is_target_player=True,
    )
    if rev_first.is_reverse:
        return rev_first
    return resolve_deference_protocol(
        player_char,
        best_target,
        session=session,
        factions=factions,
        relationship=best_target,
        bystanders=bystanders,
        is_private=not is_group,
        language=lang,
        narrative_style=str(session.get("narrative_style") or ""),
        is_speaker_player=True,
        is_target_player=False,
    )


def _dm_thread_has_incognito_member(
    session: Dict[str, Any],
    contact: Dict[str, Any],
    *,
    group_participants: Optional[List[Dict[str, Any]]] = None,
    factions: Optional[List[Dict[str, Any]]] = None,
) -> bool:
    """True when any DM/group-DM participant is currently undercover (disguise or glamour wanderer)."""
    from mechanics.social.factions.hierarchy import resolve_social_standing

    scen_key = str(session.get("scenario") or "fantasy")
    loc = str(session.get("current_location") or "")
    cur_min = session.get("current_minute")
    for cand in [contact, *(group_participants or [])]:
        if isinstance(cand, dict) and cand.get("name"):
            st = resolve_social_standing(cand, factions=factions, scenario=scen_key, location=loc, current_minute=cur_min)
            if st.is_incognito:
                return True
    return False


def _emit_phone_dm_situation_signal(session_id: int, npc_id: str, text: str) -> None:
    if not session_id:
        return
    try:
        from mechanics.narrative.quests.situation_evaluator import apply_situation_external_signal

        apply_situation_external_signal(
            int(session_id),
            signal_kind="phone_dm",
            npc_id=str(npc_id or ""),
            text=str(text or ""),
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as exc:
        log.warning("[phone] phone_dm situation signal failed: %s", exc)


async def generate_player_chat_message(
    session: dict,
    contact: dict,
    player_char: dict,
    intent: str = "chat",
    *,
    group_participants: Optional[List[dict]] = None,
    factions: Optional[List[dict]] = None,
) -> str:
    """Generates a dynamic, in-character text message from the player to the NPC contact based on history and context."""
    session_id = session["id"]
    contact_name = contact.get("name", "Contact")
    npc_id = contact.get("npc_id") or contact_name.lower().replace(" ", "_")
    score = contact.get("relationship_score", 0)
    track = contact.get("track", "platonic")
    is_romantic = str(track).lower() == "romantic"
    scen_key = session.get("scenario", "fantasy")
    is_child_contact = is_child_record(contact, scen_key=scen_key)
    from mechanics.social.relationships import relationship_graph as _pd_rg
    _c_person_key = _pd_rg.canonical_person_key(npc_id or contact_name)
    _kin_rel_dm = _pd_rg.get_kinship_relation(session_id, "player", _c_person_key) if session_id else ""
    _is_parent_blocked_dm = _kin_rel_dm in ("parent_child", "extended")
    _is_platonic_sibling_dm = (
        _kin_rel_dm == "sibling"
        and str(track).lower() != "romantic"
    )
    if is_child_contact or _is_parent_blocked_dm or _is_platonic_sibling_dm:
        track = "platonic"
        is_romantic = False
        if is_child_dm_intent_blocked(intent):
            intent = "chat"
    char_name = player_char.get("name", "Hero")

    basic = contact.get("basic_info", {})
    role = basic.get("role") or basic.get("occupation") or "Contact"
    current_loc = session.get("current_location", "Local Area")

    # Fetch recent message history (up to 8 messages, tail-capped by character budget)
    history_rows = await db.adb(db.get_phone_messages, session_id, npc_id, limit=8)
    history_text = format_dm_history_for_prompt(
        history_rows,
        contact_name,
        fence_player=False,
    )

    # Active quest / situation context
    active_sq = await db.adb(db.get_active_story_quest, session_id)
    sq_hint = ""
    if active_sq:
        sq_title = active_sq.get("title", "")
        sq_hint = f"- Active Quest Context: '{sq_title}'\n"

    # Pending appointment hint
    clean_npc_id = npc_id.strip().lower().replace(" ", "_")
    pending_appts = [a for a in await db.adb(db.get_phone_appointments, session_id, status="pending") if a.get("npc_id") == clean_npc_id]
    appt_hint = ""
    if pending_appts:
        appt_loc = pending_appts[0].get("rendezvous_location", "")
        appt_hint = f"- Scheduled Meetup: You already have a confirmed plan to meet {contact_name} at: {appt_loc}.\n"

    is_ongoing = bool(history_rows)

    _dm_factions = factions if factions is not None else session.get("_cached_factions")
    if _dm_factions is None and session_id:
        try:
            _dm_factions = await db.adb(db.get_factions, session_id)
        except Exception:
            _dm_factions = []
    _dm_lang = str(session.get("narration_language") or session.get("language") or "en")
    _dm_proto = _resolve_dm_protocol_for_targets(
        session,
        player_char,
        contact,
        group_participants=group_participants,
        factions=_dm_factions,
        is_player_sender=True,
    )
    from mechanics.social.factions.hierarchy import build_dm_hierarchy_directive, build_formal_player_dm_fallback
    _dm_hier_dir = build_dm_hierarchy_directive(
        _dm_proto,
        sender_is_player=True,
        is_group=bool(group_participants),
        language=_dm_lang,
        has_incognito_member=bool(group_participants)
        and _dm_thread_has_incognito_member(session, contact, group_participants=group_participants, factions=_dm_factions),
    )
    _dm_hier_block = f"\n{_dm_hier_dir}\n" if _dm_hier_dir else ""
    _child_safety_block = (
        "\nSTRICT SAFETY RULE: This contact is a child. Keep the message strictly friendly, "
        "wholesome, and platonic — NEVER romantic, flirtatious, suggestive, or intimate.\n"
        if is_child_contact
        else ""
    )
    _emoji_rule_ongoing = (
        "3. KEEP IT BRIEF & RESPECTFUL: 1-2 short sentences maximum. Honor `[HIERARCHY OVERRIDE]` strictly — NO casual slang or playful emojis.\n"
        if _dm_hier_dir
        else "3. KEEP IT BRIEF & REALISTIC: 1-2 short sentences maximum. Use natural texting tone with 1-2 casual emojis (e.g. 😊, 😉, ✨, 👍, 💬).\n"
    )
    _emoji_rule_open = (
        "- Respectful, dignified phrasing suited to rank and `[HIERARCHY OVERRIDE]` (NO casual emojis or buddy slang).\n"
        if _dm_hier_dir
        else "- Casual texting style with fitting emojis (e.g. 💬, 😊, 👋, ✨).\n"
    )

    if is_ongoing:
        last_m = history_rows[-1]
        last_sender = "Player" if last_m.get("sender") == "player" else contact_name
        last_content = last_m.get("message", "")

        intent_directive = "Keep the casual conversation moving forward naturally. React to or answer what they just said."
        if intent == "flirt":
            intent_directive = "Maintain polite warmth while honoring `[HIERARCHY OVERRIDE]`." if _dm_hier_dir else "Tease, flirt playfully, or banter warmly in response to their previous message."
        elif intent == "meetup":
            if pending_appts:
                intent_directive = (
                    f"Ask politely to reschedule or relocate your upcoming meetup from {pending_appts[0].get('rendezvous_location')} to somewhere else instead. "
                    "You MUST explicitly propose moving or changing the meeting spot."
                )
            else:
                intent_directive = (
                    f"Propose meeting up or hanging out in person today with {contact_name}"
                    + (" on a romantic date" if is_romantic else "")
                    + ". React briefly to their previous message if applicable, but your primary action MUST be asking to meet up!"
                )
        elif intent in ("rumor", "intel", "intel_rumor"):
            intent_directive = f"Ask {contact_name} if they have heard any interesting rumors, gossip, or intel today."
        elif intent in ("photo_ask", "ask_photo", "photo"):
            intent_directive = f"Ask {contact_name} to send you a quick photo of what they are up to right now."
        elif (not is_child_contact) and intent in ("spicy_ask", "ask_spicy", "nsfw_photo", "nsfw_video"):
            intent_directive = f"Request a dignified portrait of {contact_name} while strictly honoring `[HIERARCHY OVERRIDE]`." if _dm_hier_dir else f"Flirtatiously ask {contact_name} to send you a spicy photo."

        special_meetup_rule = ""
        if intent == "meetup":
            if pending_appts:
                special_meetup_rule = (
                    f"- SPECIAL MEETUP DIRECTIVE: You MUST explicitly ask to reschedule or change your meetup location "
                    f"from '{pending_appts[0].get('rendezvous_location')}' to somewhere else instead. "
                    "Do NOT just chat passively without asking to move the spot!\n"
                )
            else:
                special_meetup_rule = (
                    f"- SPECIAL MEETUP DIRECTIVE: You MUST explicitly ask {contact_name} to meet up or hang out in person "
                    + ("on a romantic date" if is_romantic else "somewhere quiet or fun")
                    + ". Do NOT just chat passively without proposing the meetup!\n"
                )

        system_prompt = (
            f"You are generating {char_name}'s next text message in an ongoing mobile instant-messaging thread (like WhatsApp, iMessage, or SMS) with {contact_name} in a {scen_key} story.\n"
            f"Contact: {contact_name} (Role: {role}). Relationship: {track.capitalize()} track (Affinity: {score}).\n"
            f"Current Location: {current_loc}.\n"
            + sq_hint
            + appt_hint
            + f"Directive: {intent_directive}\n"
            + special_meetup_rule +
            "STRICT MESSENGER CONVERSATION RULES:\n"
            f"1. NO GREETINGS OR SALUTATIONS: NEVER begin with 'Hey', 'Hi', 'Hello', 'Yo', or '{contact_name}!'. In an ongoing chat, real people reply directly without re-greeting each other.\n"
            f"2. DIRECT REPLY & FLOW: Directly respond to {contact_name}'s last message: \"{last_content}\".\n"
            "   - If they asked a question (e.g. 'How about you?', 'What are you up to?'), you MUST answer the question directly from your perspective.\n"
            "   - If they confirmed or proposed meeting up, acknowledge it enthusiastically or say you're on your way.\n"
            "   - If they teased or bantered, tease or banter back in kind.\n"
            + _emoji_rule_ongoing
            + _dm_hier_block
            + _child_safety_block +
            "4. NO DUPLICATION: Never repeat previous messages from the history.\n"
            "Respond with ONLY a single valid JSON object matching:\n"
            '{"message": "string"}'
        )
        user_prompt = (
            f"Conversation History:\n{history_text}\n"
            f"{contact_name}'s last text: \"{last_content}\"\n"
            f"Generate {char_name}'s direct reply (NO greeting):"
        )
    else:
        if intent == "meetup":
            intent_directive = (
                f"Invite {contact_name} to meet up or hang out in person today"
                + (" on a romantic date" if is_romantic else "")
                + "."
            )
        elif intent == "flirt":
            intent_directive = f"Send a courteous, warmly respectful opening message to {contact_name} honoring `[HIERARCHY OVERRIDE]`." if _dm_hier_dir else f"Send a charming, playful opening text to flirt with {contact_name}."
        elif intent in ("rumor", "intel", "intel_rumor"):
            intent_directive = f"Ask {contact_name} if they have heard any interesting rumors, gossip, or intel today."
        else:
            intent_directive = "Write a single short, natural opening text message (1-2 sentences) from the player's perspective."

        system_prompt = (
            f"You are generating {char_name}'s opening text message to {contact_name} in a {scen_key} story.\n"
            f"Contact: {contact_name} (Role: {role}). Relationship: {track.capitalize()} track (Affinity: {score}).\n"
            f"Current Location: {current_loc}.\n"
            + sq_hint
            + appt_hint +
            f"Directive: {intent_directive}\n"
            "Guidelines:\n"
            "- Write a single short, natural opening text message (1-2 sentences) from the player's perspective.\n"
            "- Friendly, in-character greeting suited to their role and relationship.\n"
            + _emoji_rule_open
            + _dm_hier_block
            + _child_safety_block +
            "Respond with ONLY a single valid JSON object matching:\n"
            '{"message": "string"}'
        )
        user_prompt = f"Generate {char_name}'s opening message to {contact_name}:"

    _pc_voice = resolve_protagonist_voice(session)
    if _pc_voice == "silent":
        _voice_dir = "- PROTAGONIST VOICE (Silent): Keep the message terse, minimal, and understated — one brief line, zero chatty filler.\n"
    elif _pc_voice == "voiced":
        _voice_dir = "- PROTAGONIST VOICE (Voiced): Give the message distinctive, expressive personality fitting the protagonist and relationship.\n"
    else:
        _voice_dir = "- PROTAGONIST VOICE (Balanced): Keep the message natural, clear, and concise (1-2 sentences).\n"

    llm_player_msg: Optional[str] = None
    try:
        _out_dir = build_side_channel_language_directive(
            session,
            text_fields=("message",),
            style="sms",
            speaker_gender=str(player_char.get("gender") or session.get("lead_character_gender") or ""),
            recipient_gender=str(contact.get("gender") or basic.get("gender") or ""),
        )
        _full_sys_prompt = f"{system_prompt}\n{_voice_dir}"
        result = await mechanics.phone.call_llm_json(
            f"{_full_sys_prompt}\n\n{_out_dir}" if _out_dir else _full_sys_prompt,

            user_prompt,
            temperature=0.85,
            is_nsfw=(False if is_child_contact else scenario_data.uses_nsfw_model(scen_key)),
            use_utility=True
        )
        player_msg = (result.get("message") or "").strip()
        if player_msg:
            if is_ongoing:
                # Strip leading greeting if the model inadvertently included one
                from content import namegen
                first_name = namegen.get_given_name(contact_name) or (contact_name.split()[0] if contact_name.split() else contact_name)
                name_alt = rf"(?:{re.escape(contact_name)}|{re.escape(first_name)})"
                clean_msg = re.sub(
                    rf"^(?:hey(?:a)?|hi|hello|yo|cześć|hej|siema|hai|helo|halo)\s*(?:{name_alt}|there)?\s*[,!.:-]*\s*",
                    "",
                    player_msg,
                    flags=re.IGNORECASE
                ).strip()
                clean_msg = re.sub(
                    rf"^{name_alt}\s*[,!.:-]+\s*",
                    "",
                    clean_msg,
                    flags=re.IGNORECASE
                ).strip()
                if len(clean_msg) >= 4:
                    player_msg = clean_msg[0].upper() + clean_msg[1:]
            if is_child_contact and is_child_dm_text_blocked(player_msg):
                log.warning(
                    "[phone] Filtered blocked romantic/intimate phrasing in auto-generated player DM to child contact %r.",
                    contact_name,
                )
            else:
                llm_player_msg = player_msg
    except Exception as e:
        log.warning(f"[phone] Failed to generate dynamic player chat message: {e}")

    if llm_player_msg:
        if intent in ("rumor", "intel", "intel_rumor"):
            await db.adb(_emit_phone_dm_situation_signal, session_id, npc_id, llm_player_msg)
        return llm_player_msg

    # Contextual intelligent fallbacks
    # 0. Formal hierarchy guard: never fall back to casual emoji texts toward/among superiors.
    if _dm_hier_dir and intent not in ("photo_send", "send_photo", "spicy_send", "send_spicy", "nsfw_send"):
        _formal_fb = build_formal_player_dm_fallback(_dm_proto, contact_name, intent=intent, language=_dm_lang)
        if _formal_fb:
            if intent in ("rumor", "intel", "intel_rumor"):
                await db.adb(_emit_phone_dm_situation_signal, session_id, npc_id, _formal_fb)
            return _formal_fb
    # 1. Media Send / Ask
    if intent in ("photo_send", "send_photo"):
        photo_obj = generate_player_casual_photo(current_loc)
        return f"Here's what I'm up to right now! {photo_obj['display_text']}"
    elif (not is_child_contact) and intent in ("spicy_send", "send_spicy", "nsfw_send"):
        photo_obj = generate_player_spicy_photo(player_char)
        return f"Thinking of you... {photo_obj['display_text']}"
    elif intent in ("photo_ask", "ask_photo", "photo"):
        return f"Hey {contact_name}! What are you up to right now? Send me a quick photo! 😊"
    elif (not is_child_contact) and intent in ("spicy_ask", "ask_spicy", "nsfw_photo", "nsfw_video"):
        return "Thinking of you... can you send me a spicy photo? 😉"

    # 2. Rumor / Intel
    elif intent in ("rumor", "intel_rumor", "intel"):
        msg = f"Hey {contact_name}, heard any interesting rumors or gossip going around today? 🕵️"
        await db.adb(_emit_phone_dm_situation_signal, session_id, npc_id, msg)
        return msg

    # 3. Meetup / Relocate
    elif intent == "meetup":
        if pending_appts:
            old_loc = pending_appts[0].get("rendezvous_location", "our meetup spot")
            if is_ongoing and history_rows[-1].get("sender") == "npc":
                return random.choice([
                    f"Hey, would you mind if we changed where we're meeting up? Could we meet somewhere else instead of {old_loc}? 📍",
                    f"Actually, what if we meet somewhere else instead? Can we switch our spot from {old_loc}? 📍",
                    "Would it be alright if we moved our meetup to somewhere else instead? 📍",
                    f"Hey, could we switch our meetup spot to somewhere else instead of {old_loc}? 📍",
                ])
            else:
                return random.choice([
                    f"Hey {contact_name}, what if we meet somewhere else instead? Can we change our spot from {old_loc}? 📍",
                    "Would you mind if we moved where we're meeting up? Can we meet somewhere else instead? 📍",
                    "Hey, could we switch our meetup spot to somewhere else instead? 📍",
                ])
        else:
            if is_ongoing and history_rows[-1].get("sender") == "npc":
                if is_romantic:
                    return random.choice([
                        "Doing pretty well! Hey, are you free later today? I'd love to take you out on a date! 🌹",
                        "Not bad at all! Actually, I'd really love to see you outside of class today. Are you free to meet up? 🌹",
                        "Pretty good! Are you free after this? Let's go somewhere together, just the two of us 😊",
                        "Just taking a quick breath! Would you like to go out on a date with me later? 🌹",
                    ])
                else:
                    return random.choice([
                        "Doing well! Hey, are you free right now? Want to meet up somewhere to catch up? 📍",
                        "Pretty good on my end! Have some free time today? Let's meet up and hang out! 😊",
                        "Just wrapping up a few things! Want to meet up somewhere nearby in a bit? 📍",
                        "Not too bad! Are you free later today? Let's grab a bite or hang out! 😊",
                    ])
            else:
                if is_romantic:
                    return random.choice([
                        f"Hey {contact_name}! Are you free later today? I'd love to take you out on a date! 🌹",
                        f"Hey {contact_name}, would love to see you today. Are you free to go out on a date with me? 🌹",
                        "Are you free later? Would you like to go out on a date with me? 🌹",
                        f"Hey {contact_name}, want to hang out together later today, just the two of us? 😊",
                    ])
                else:
                    return random.choice([
                        f"Hey {contact_name}! Are you free right now? Want to meet up somewhere to catch up? 📍",
                        f"Hey, have some free time today? Want to meet up somewhere nearby? 📍",
                        "Are you free later today? Let's grab a bite or hang out! 😊",
                        f"Got some time to spare, {contact_name}? Let's meet up and take a quick break! 📍",
                    ])

    # 4. Flirt
    elif intent == "flirt":
        current_day, _, _ = await db.adb(db.get_session_time, session_id)
        d_limits = await db.adb(db.get_phone_daily_limits, session_id, npc_id, current_day)
        flirt_used = d_limits.get("flirt", {}).get("used", 0)
        last_out = d_limits.get("flirt", {}).get("last_outcome", "")
        if flirt_used == 1:
            if last_out in ("success", "crit_success"):
                return random.choice([
                    "You're dangerously charming today, you know that? 😉",
                    "I couldn't help smiling at your last text... you really know how to get my attention 💕",
                    "Is it just me, or does chatting with you make my day ten times better? 😉"
                ])
            else:
                return random.choice([
                    "Haha, my bad! Let me try again with a real compliment without being clumsy 😊",
                    "Okay, that came out a little cheesy, but I genuinely wanted to say you look wonderful today ✨",
                    "Can't blame me for trying when you look that good 😉"
                ])
        elif flirt_used == 2:
            if last_out in ("success", "crit_success"):
                return random.choice([
                    "Honestly, you might be my favorite person to talk to right now ❤️",
                    "You really have a way with words... you've got me completely captivated 💕",
                    "I think you might be my favorite distraction today 😉"
                ])
            else:
                return random.choice([
                    "Alright, last try for today! Promise I'm on my best behavior now 😊",
                    "Just wanted to bring a smile to your face before the day ends ✨"
                ])
        return "Thinking of you... hope you're having a good day 😉"

    # 5. Casual Chat (only reached if intent is 'chat' or generic)
    if is_ongoing:
        last_m = history_rows[-1]
        last_text = last_m.get("message", "")
        last_sender = last_m.get("sender", "npc")

        if last_sender == "npc":
            last_lower = last_text.lower()
            if any(q in last_lower for q in ["how about you", "what about you", "how are you", "how's your", "how is your", "and you?"]):
                return random.choice([
                    "Just wrapping up a few things myself! Glad you're catching a breath 😊",
                    "Pretty good on my end, just taking it easy right now! ✨",
                    "Not too bad at all! Just wanted to see what you were up to 😊",
                    "Doing well! Was just hoping to hear from you ✨",
                ])
            if any(w in last_lower for w in ["meet at", "see you soon", "see you there", "why don't we meet", "office", "head over", "looking forward to seeing you"]):
                return random.choice([
                    "Sounds like a plan! I'll head over in a few minutes 😊",
                    "Awesome, see you there in a bit! ✨",
                    "Looking forward to it! On my way 👍",
                    "Perfect! See you shortly 😊",
                ])
            if (not is_child_contact) and any(w in last_lower for w in ["sweet", "flatter", "tease", "distract", "hard to focus", "blushing", "flirt", "😉", "😘", "❤️"]):
                return random.choice([
                    "Haha, my bad! Guess I'll have to come distract you in person then 😉",
                    "Just speaking the truth! You deserve a good distraction 😉",
                    "Can't help it when it comes to you 😊",
                    "Guilty as charged! Can't let you work too hard 😉",
                ])
            if "?" in last_text:
                return random.choice([
                    "Haha, good question! A bit of everything honestly, but I'm doing well 😊",
                    "Just taking things one step at a time today, but staying busy! ✨",
                    "Honestly, just thinking about what's coming up next 😊",
                ])
            return random.choice([
                "Glad to hear that! Keep me posted on how it goes 😊",
                "Haha, totally! Always fun chatting with you ✨",
                "That makes a lot of sense. Hope the rest of your day goes smoothly!",
                "Sounds like quite a day! Take it easy when you can 😊",
            ])
        else:
            return random.choice([
                "No rush on replying by the way, just wanted to check in! 😊",
                "Take your time with whatever you're working on! ✨",
                "Hope everything's going smoothly on your end 👍",
            ])

    fallbacks = [
        f"Hey {contact_name}! How are things going with you? 😊",
        f"Hey, got a quick second to chat? 👋",
        f"Hope you're having a good day, {contact_name}! ✨",
        f"What are you up to right now? 💬",
    ]
    return random.choice(fallbacks)
