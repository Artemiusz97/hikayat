from __future__ import annotations

import re
import db
from content import namegen
from content import scenario_data
from content.scenario_data import is_nsfw_scenario
from .constants import *
from mechanics.world.locations import *
from mechanics.characters.persona import *
from mechanics.characters.persona.actor_card import *
from mechanics.intimacy import *
from mechanics.social.relationships.relationships_engine import safe_get_contacts
import game_engine

def _compute_dialogue_intent(session: dict, actions: list) -> tuple[list[str], bool]:
    """Extracted Phase 2A Builder for Dialogue Partner Intents."""
    from mechanics.world.venues.mobility import get_session_dialogue_partners
    from mechanics.world.locations import extract_movement_destination, get_primary_location_name, get_zone_location_name

    current_partners = get_session_dialogue_partners(session)

    new_partners = list(current_partners)

    has_exited_convo = False



    from mechanics.narrative.scene.intent import classify_action_intent, IntentCategory, IntentContext

    for a in actions:

        if isinstance(a, dict):
            label = (a.get("label") or "").strip()
            stat = a.get("stat")
        else:
            label = str(a).strip()
            stat = "NONE"

        label_low = game_engine._norm_dialogue_name(label)



        cur_pres_npcs = [game_engine._get_npc_name(n) for n in (session.get("current_npcs") or []) if n]

        ctx_action = IntentContext(

            dialogue_partner=session.get("dialogue_partner") or (current_partners[0] if current_partners else ""),

            dialogue_partners=current_partners,

            current_zone=get_zone_location_name(session.get("current_location", "")),

            present_npcs=cur_pres_npcs,

            scenario=session.get("scenario", "default")

        )

        parsed_action = classify_action_intent(label, ctx_action)



        is_departing_venue = False
        is_acc = bool(parsed_action.metadata.get("is_accompanied")) if parsed_action and parsed_action.metadata else False
        from mechanics.world.venues.mobility import ACCOMPANIED_TRAVEL_PHRASES, is_solo_travel_intent
        if not is_acc:
            if any(term in label_low for term in ACCOMPANIED_TRAVEL_PHRASES) or any(k in label_low for k in ("propose moving", "suggest moving", "quieter spot", "secluded spot", "private meeting", "speak in private", "talk in private")):
                is_acc = True
            elif current_partners and not is_solo_travel_intent(actions):
                if re.search(r"\b(?:carry|walk|escort|guide|lead|take|bring|help|accompany|follow)\b.*\b(?:her|him|them|together|with)\b", label_low):
                    is_acc = True
                elif isinstance(a, dict) and any(dp.lower() == str(a.get("target_npc") or "").strip().lower() for dp in current_partners):
                    is_acc = True
            for dp in current_partners:
                if dp.lower() in label_low or (len(dp.split()[0]) >= 3 and re.search(rf"\b{re.escape(dp.split()[0].lower())}\b", label_low)):
                    is_acc = True
                    break

        departure_dest_loc = ""
        if parsed_action.category == IntentCategory.MOVEMENT:
            curr_loc = session.get("current_location", "")
            curr_zone = get_zone_location_name(curr_loc)
            scen_k = session.get("scenario", "default")
            action_dest = extract_movement_destination(label, session.get("id"), current_zone=curr_zone, scen_key=scen_k)
            if action_dest:
                dest_z, dest_p = action_dest
                departure_dest_loc = f"{dest_z} ➔ {dest_p}" if dest_z and dest_p else (dest_p or dest_z or "")
                curr_p = get_primary_location_name(curr_loc)
                curr_s = get_clean_leaf_location(curr_loc)
                is_diff_room = (
                    (curr_p and dest_p and curr_p.lower() != dest_p.lower())
                    or (curr_s and dest_p and curr_s.lower() != dest_p.lower())
                )
                if is_diff_room and not is_acc:
                    is_departing_venue = True
            elif parsed_action.metadata.get("is_room_exit"):
                if not is_acc:
                    is_departing_venue = True
            elif isinstance(a, dict) and (a.get("target_node_id") or a.get("target_location")):
                departure_dest_loc = str(a.get("target_location") or a.get("target_node_id") or "").strip()
                if not is_acc:
                    is_departing_venue = True
            elif session.get("id") and label_low:
                try:
                    w_nodes = db.get_session_world_nodes(session["id"]) or []
                    curr_nid = str(session.get("current_node_id") or "").strip()
                    for wn in sorted(
                        (n for n in w_nodes if isinstance(n, dict) and len(str(n.get("name") or "").strip()) >= 3),
                        key=lambda n: len(str(n.get("name") or "")),
                        reverse=True,
                    ):
                        wn_name = str(wn.get("name") or "").strip()
                        wn_nid = str(wn.get("node_id") or "").strip()
                        if re.search(rf"(?<!\w){re.escape(wn_name.lower())}(?!\w)", label_low):
                            departure_dest_loc = wn_nid or wn_name
                            if wn_nid != curr_nid and not is_acc:
                                is_departing_venue = True
                            break
                except Exception:
                    pass

        # Check for conversational exit: unified intent engine + explicit server-stamped flags
        is_let_single_depart = isinstance(a, dict) and a.get("departure_action") == "let_npc_depart"
        is_explicit_exit = (
            not is_let_single_depart
            and (
                parsed_action.category == IntentCategory.DIALOGUE_EXIT
                or (
                    isinstance(a, dict)
                    and (
                        a.get("intent") == "dialogue_exit"
                        or a.get("ends_dialogue") is True
                        or a.get("_pinned_dialogue_exit") is True
                    )
                )
            )
        )
        is_departure_exit = (parsed_action.category == IntentCategory.MOVEMENT and is_departing_venue and not is_acc)
        is_rendezvous_proposal = (parsed_action.category == IntentCategory.SOCIAL_INVITE and bool(parsed_action.metadata.get("is_rendezvous")))
        is_accompany_proposal = (parsed_action.category == IntentCategory.SOCIAL_INVITE and bool(parsed_action.metadata.get("is_accompany")))
        is_part_ways = (parsed_action.category == IntentCategory.SOCIAL_INVITE and parsed_action.metadata.get("invite_type") == "part_ways")

        if is_explicit_exit or is_part_ways:
            has_exited_convo = True
            new_partners = []
            if session.get("id"):
                target_npc = parsed_action.target_entity
                if not target_npc:
                    tcs = db.get_temporary_companions(session["id"])
                    matched_tcs = [
                        tc.get("name", "") for tc in tcs
                        if tc.get("name", "").lower() in label_low
                        or (len(tc.get("name", "").split()[0]) >= 3 and tc.get("name", "").split()[0].lower() in label_low)
                    ]
                    is_general = any(k in label_low for k in (
                        "everyone", "all", "both", "room", "excuse", "leave", "goodbye",
                        "farewell", "walk away", "step away", "part ways", "alone", "dismiss",
                        "wrap up", "head back"
                    ))
                    if matched_tcs and len(matched_tcs) < len(tcs) and not is_general:
                        for m_name in matched_tcs:
                            db.remove_temporary_companion(session["id"], m_name)
                    else:
                        db.clear_temporary_companions(session["id"])
                else:
                    db.remove_temporary_companion(session["id"], target_npc)
        elif is_rendezvous_proposal:
            # Player proposed an in-person rendezvous / private meeting at another venue.
            action_succeeded = bool(a.get("success", True)) if isinstance(a, dict) else True
            cand_target = parsed_action.target_entity
            if cand_target and any(p.lower() == cand_target.lower() for p in current_partners):
                target_npc = next(p for p in current_partners if p.lower() == cand_target.lower())
            elif session.get("dialogue_partner") and any(p.lower() == str(session.get("dialogue_partner")).lower() for p in current_partners):
                target_npc = session.get("dialogue_partner")
            elif current_partners:
                target_npc = current_partners[0]
            else:
                target_npc = cand_target or session.get("dialogue_partner") or ""

            if not action_succeeded:
                # Failed skill check: NPC declines the rendezvous; they do NOT leave and no appointment is booked
                has_exited_convo = False
                new_partners = current_partners
            else:
                curr_loc = session.get("current_location", "")
                curr_zone = get_zone_location_name(curr_loc)
                scen_k = session.get("scenario", "default")
                action_dest = extract_movement_destination(label, session.get("id"), current_zone=curr_zone, scen_key=scen_k, allow_proposal=True)
                dest_loc = f"{action_dest[0]} ➔ {action_dest[1]}" if action_dest else (parsed_action.metadata.get("target_location") or "")
                sess_id = session.get("id")
                if not action_dest and dest_loc and "➔" not in dest_loc and sess_id:
                    try:
                        all_locs = db.get_session_locations(sess_id)
                        d_low = dest_loc.lower().strip()
                        for r in all_locs:
                            pn = r.get("primary_name", "")
                            zn = r.get("zone_name", "")
                            if pn and (d_low in pn.lower() or pn.lower() in d_low):
                                dest_loc = f"{zn} ➔ {pn}"
                                break
                    except Exception:
                        pass
                if sess_id and target_npc and dest_loc:
                    cur_day = int(session.get("current_day") or 1)
                    cur_min = int(session.get("current_minute") or 480)
                    abs_min = max(0, cur_day - 1) * 1440 + cur_min
                    db.save_rendezvous_appointment(
                        session_id=sess_id,
                        npc_id=target_npc,
                        npc_name=target_npc,
                        rendezvous_location=dest_loc,
                        topic=parsed_action.metadata.get("topic", ""),
                        is_confidential=bool(parsed_action.metadata.get("is_confidential", True)),
                        created_minute=abs_min,
                        expiry_minute=abs_min + 45
                    )
                    db.clear_temporary_companions(sess_id)

                # The agreeing NPC excuses themselves to head to the destination first
                has_exited_convo = True
                new_partners = [p for p in current_partners if p.lower() != (target_npc or "").lower()]
        elif is_accompany_proposal:
            action_succeeded = bool(a.get("success", True)) if isinstance(a, dict) else True
            target_npc = parsed_action.target_entity or session.get("dialogue_partner") or (current_partners[0] if current_partners else "")
            sess_id = session.get("id")
            if action_succeeded:
                if sess_id and target_npc:
                    db.add_temporary_companion(sess_id, target_npc, activity=parsed_action.metadata.get("invite_type", "walking_together"))
                has_exited_convo = False
                new_partners = [target_npc] if target_npc else current_partners
            else:
                has_exited_convo = False
                new_partners = current_partners
        elif is_departure_exit:
            # Player departed from the venue without an accompanied partner; old partners are left behind
            new_partners = []
            has_exited_convo = bool(current_partners)
            if session.get("id"):
                db.clear_temporary_companions(session["id"])
            # Check if this departure action was taken specifically to meet a new NPC at the destination
            # e.g. "Travel to the Gym & Fieldhouse to meet Sofia Anderson"
            from mechanics.world.venues.mobility import is_rendezvous_target
            if session.get("id") and not departure_dest_loc and label_low:
                try:
                    w_nodes = db.get_session_world_nodes(session["id"]) or []
                    for wn in sorted(
                        (n for n in w_nodes if isinstance(n, dict) and len(str(n.get("name") or "").strip()) >= 3),
                        key=lambda n: len(str(n.get("name") or "")),
                        reverse=True,
                    ):
                        wn_name = str(wn.get("name") or "").strip()
                        if re.search(rf"(?<!\w){re.escape(wn_name.lower())}(?!\w)", label_low):
                            departure_dest_loc = str(wn.get("node_id") or wn_name)
                            break
                except Exception:
                    pass

            if session.get("id") and departure_dest_loc:
                try:
                    roster = db.get_school_roster(session["id"]) or []
                    contacts = safe_get_contacts(session["id"], ensure_scene=False)
                    w_roster = db.get_world_roster(session["id"], include_legacy_rosters=False) or []
                    cand_names: list[str] = []
                    seen_cands: set[str] = set()
                    for rec in (list(w_roster) + list(contacts) + list(roster)):
                        cn = str(rec.get("name") or "").strip() if isinstance(rec, dict) else ""
                        if cn and cn.lower() not in seen_cands:
                            seen_cands.add(cn.lower())
                            cand_names.append(cn)
                    for cn in cand_names:
                        if is_rendezvous_target(
                            cn, actions=actions, session_id=session.get("id"), new_loc=departure_dest_loc
                        ):
                            new_partners = [cn]
                            break
                except Exception:
                    pass

            if not new_partners and departure_dest_loc:
                for m in re.finditer(r"\bmeet\s+(?:with\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b", label):
                    cand_target = m.group(1).strip()
                    if is_rendezvous_target(
                        cand_target, actions=actions, session_id=session.get("id"), new_loc=departure_dest_loc
                    ):
                        new_partners = [cand_target]
                        break
        else:

            # Check if action initiates or continues dialogue with one or more NPCs

            detected = []

            if parsed_action.target_entity and parsed_action.category in (

                IntentCategory.DIALOGUE_INIT,

                IntentCategory.SOCIAL_INVITE,

                IntentCategory.ROMANTIC_CONFESSION,

                IntentCategory.INTIMATE_ACT,

                IntentCategory.AFFECTION_TOUCH,

                IntentCategory.GIFT_OFFER,

            ):

                for npc in (session.get("current_npcs") or []):

                    n_name = game_engine._get_npc_name(npc)

                    if n_name and n_name.lower() != "none" and (n_name.lower() == parsed_action.target_entity.lower() or parsed_action.target_entity.lower() in n_name.lower()):

                        detected.append(n_name)

                        break

                if not detected and session.get("id"):
                    try:
                        roster = db.get_school_roster(session["id"])
                        tgt_low = parsed_action.target_entity.lower().strip()
                        for member in roster:
                            m_name = member.get("name", "")
                            m_low = m_name.lower().strip()
                            m_first = m_low.split()[0] if m_low else ""
                            m_given = namegen.extract_first_and_last_name(m_name)[0].lower().strip()
                            if m_name and (tgt_low == m_low or tgt_low in (m_first, m_given) or f" {tgt_low} " in f" {m_low} " or m_low.startswith(tgt_low)):
                                detected.append(m_name)
                                break
                    except Exception:
                        pass

                if not detected and parsed_action.target_entity:
                    tgt = parsed_action.target_entity.strip()
                    if (
                        tgt not in ("Merchant", "Scene", "Shadows", "Surroundings", "Contact", "Phone")
                        and namegen.is_valid_entity_name(tgt)
                        and not namegen.is_collective_entity_name(tgt)
                        and not namegen.is_generic_role_name(tgt)
                    ):
                        detected.append(tgt)



            if not detected:

                title_words = {

                    "the", "elder", "lord", "lady", "sir", "madam", "captain", "dr", "mr", "ms", "mrs",

                    "druid", "scholar", "guardian", "student", "council", "president", "vice", "secretary",

                    "representative", "officer", "member", "guildmaster", "archivist", "warden", "guard",

                    "patron", "shopkeeper", "innkeeper", "headmaster", "dean", "professor", "teacher",

                    "bin", "binti", "ibn", "bint", "van", "von", "der", "den", "het", "ten", "ter", "del", "della", "degli", "das", "dos"

                }

                for npc in (session.get("current_npcs") or []):

                    n_name = game_engine._get_npc_name(npc)

                    if not n_name or n_name.lower() == "none":

                        continue

                    n_low = game_engine._norm_dialogue_name(n_name)

                    n_tokens = [t for t in n_low.split() if len(t) > 2 and t not in title_words]

                    if not n_tokens and len(n_low) > 2:

                        n_tokens = [n_low]

                    if n_low in label_low or any(t in label_low for t in n_tokens):

                        detected.append(n_name)

                    elif any(verb in label_low for verb in ["talk", "speak", "question", "ask", "inquire", "consult", "greet", "approach", "show", "address", "join", "converse", "tell", "explain", "appeal", "whisper", "confer", "discuss"]):

                        if n_low in label_low or any(t in label_low for t in n_tokens):

                            detected.append(n_name)

                

                # If addressing a collective group (e.g. "council", "committee", "board")

                if not detected and any(group_kw in label_low for group_kw in ["council", "committee", "board", "faculty", "guild", "elders", "everyone", "all of them", "both of them"]):

                    for npc in (session.get("current_npcs") or []):

                        n_role = str(npc.get("role", "") if isinstance(npc, dict) else "").lower()

                        if any(group_kw in n_role for group_kw in ["council", "committee", "board", "faculty", "guild", "elder"]):

                            n_name = game_engine._get_npc_name(npc)

                            if n_name and n_name.lower() != "none" and n_name not in detected:
                                detected.append(n_name)

            if not detected and session.get("id"):
                try:
                    roster = db.get_school_roster(session["id"])
                    for member in roster:
                        m_name = member.get("name", "")
                        if not m_name:
                            continue
                        m_low = m_name.lower().strip()
                        m_first = m_low.split()[0] if m_low else ""
                        m_given = namegen.extract_first_and_last_name(m_name)[0].lower().strip()
                        first_cands = {fc for fc in (m_first, m_given) if len(fc) >= 3 and fc not in namegen.NAME_PARTICLES_AND_HONORIFICS}
                        if m_low in label_low or any(f" {fc} " in f" {label_low} " for fc in first_cands):
                            detected.append(m_name)
                            break
                except Exception:
                    pass

            label_low = label.lower()
            is_priv = any(k in label_low for k in (
                "private", "privately", "in private", "quieter spot", "quiet spot", "secluded spot",
                "aside", "step aside", "pull aside", "pull her aside", "pull him aside", "separate",
                "alone", "just the two of us", "between us", "whisper", "confidentially", "secretly"
            ))
            from mechanics.intimacy.intimate_excitement import is_intimate_action_label
            is_intim = is_intimate_action_label(label) or any(k in label_low for k in (
                "lean into", "leans into", "kiss", "caress", "touch", "hold hands", "embrace", "cuddle"
            ))
            is_mv = is_departing_venue or (parsed_action and parsed_action.category == IntentCategory.MOVEMENT)
            is_single_direct = len(detected) == 1 and not any(g_kw in label_low for g_kw in (
                "both", "all", "everyone", "council", "group", "committee", "each other", "them all", "together"
            ))

            if detected:
                if len(current_partners) >= 2:
                    def _is_in_current_group(det_name: str) -> bool:
                        d_low = game_engine._norm_dialogue_name(det_name)
                        d_first = d_low.split()[0] if d_low else ""
                        for cp in current_partners:
                            cp_low = game_engine._norm_dialogue_name(cp)
                            cp_first = cp_low.split()[0] if cp_low else ""
                            if d_low and cp_low and (
                                d_low == cp_low
                                or d_low in cp_low
                                or cp_low in d_low
                                or (len(d_first) >= 3 and d_first == cp_first)
                            ):
                                return True
                        return False

                    if (is_priv or is_mv) and detected:
                        new_partners = list(detected)
                    elif all(_is_in_current_group(d) for d in detected):
                        new_partners = list(current_partners)
                    else:
                        new_partners = detected
                else:
                    new_partners = detected
            elif (is_priv or is_intim) and current_partners:
                resolved_target = None
                has_female_pronoun = bool(re.search(r'\b(?:her|she)\b', label_low))
                has_male_pronoun = bool(re.search(r'\b(?:him|he)\b', label_low))
                if has_female_pronoun or has_male_pronoun:
                    try:
                        roster = db.get_school_roster(session.get("id")) if session.get("id") else []
                        for cp in current_partners:
                            cp_low = cp.lower()
                            for m in roster:
                                if m.get("name", "").lower() == cp_low:
                                    g = (m.get("gender") or "").lower()
                                    if has_female_pronoun and g == "female":
                                        resolved_target = cp
                                        break
                                    elif has_male_pronoun and g == "male":
                                        resolved_target = cp
                                        break
                            if resolved_target:
                                break
                    except Exception:
                        pass

                if not resolved_target:
                    main_dp = str(session.get("dialogue_partner") or "").strip()
                    if main_dp and any(main_dp.lower() == cp.lower() for cp in current_partners):
                        resolved_target = main_dp
                    else:
                        resolved_target = current_partners[0]

                new_partners = [resolved_target]

    return new_partners, has_exited_convo

def _build_dialogue_prompt_block(session: dict, ctx, new_partners: list, party: list, actions: list) -> str:
    """Extracted Phase 2A Builder for Dialogue Partner Prompts."""
    from mechanics.world.locations import extract_movement_destination, get_zone_location_name, get_primary_location_name
    from mechanics.combat import is_in_combat
    scen_key = session.get('scenario', 'fantasy')
    dialogue_prompt_block = ""
    partner_protocols: list = []
    partner_register_contexts: list[dict] = []
    lead_protocol = None
    session_lang = str(session.get("narration_language") or session.get("language") or "en")

    lead_char = party[0][0] if party and isinstance(party[0], (tuple, list)) else (party[0] if party and isinstance(party[0], dict) else {})
    if not lead_char and actions and isinstance(actions[0], dict) and isinstance(actions[0].get("char"), dict):
        lead_char = actions[0]["char"]
    if not lead_char and session.get("host_user_id"):
        try:
            lead_char = db.get_character(session.get("host_user_id"), session_id=session.get("id")) or {}
        except Exception:
            pass
    pl_name = str(lead_char.get("name") or "you").strip()
    pl_gender = str(lead_char.get("gender", "male")).strip().lower()
    is_pl_male = any(kw in pl_gender for kw in ("male", "man", "boy")) and "female" not in pl_gender
    pl_pronoun = "he/him" if is_pl_male else "she/her"
    pl_target_attraction = "a GIRL / WOMAN / FEMALE PARTNER" if is_pl_male else "a GUY / MAN / MALE PARTNER"

    # 0a. Check active rendezvous agreement and departure in player actions
    from mechanics.narrative.scene.intent import RENDEZVOUS_PROPOSAL_RE
    for a in (actions or []):
        lbl = (a.get("label", "") if isinstance(a, dict) else str(a)).lower()
        if RENDEZVOUS_PROPOSAL_RE.search(lbl):
            dialogue_prompt_block += (
                "RENDEZVOUS AGREEMENT & DEPARTURE:\n"
                "- The character agrees to the proposed meeting venue and excuses themselves to head there first.\n"
                "- Narrate them agreeing and exiting the room (e.g. 'I will go ahead so we do not draw attention. Meet me there.').\n"
                "- The player remains at the current location for this turn.\n\n"
            )
            break

    # 0b. Check active confidential topic embargoes
    if session.get("id"):
        try:
            from mechanics.world.waypoints import check_location_matches_waypoint
            curr_l = session.get("current_location", "")
            active_appts = db.get_active_rendezvous_appointments(session["id"])
            for appt in active_appts:
                if appt.get("is_confidential") and appt.get("topic"):
                    appt_loc = appt.get("rendezvous_location", "")
                    if not (check_location_matches_waypoint(curr_l, appt_loc) or check_location_matches_waypoint(appt_loc, curr_l)):
                        dialogue_prompt_block += (
                            f"CONFIDENTIAL TOPIC EMBARGO ({appt.get('npc_name')}):\n"
                            f"- {appt.get('npc_name')} and the player agreed to discuss \"{appt.get('topic')}\" strictly in private at {appt_loc}.\n"
                            f"- Under NO circumstances should \"{appt.get('topic')}\" be discussed in this current public setting.\n"
                            f"- If the player attempts to discuss it here, {appt.get('npc_name')} must refuse: 'Keep your voice down. We agreed to talk at {appt_loc}.'\n\n"
                        )
        except Exception:
            pass

    # 0c. Check active temporary walking companions
    if session.get("id"):
        try:
            tcs = db.get_temporary_companions(session["id"])
            if tcs:
                tc_names = ", ".join(tc.get("name", "") for tc in tcs if tc.get("name"))
                if tc_names:
                    dialogue_prompt_block += (
                        f"ACCOMPANYING HANGOUT COMPANION(S) ({tc_names}):\n"
                        f"- {tc_names} is currently walking and hanging out alongside the player.\n"
                        f"- They should participate naturally in conversations and ambient observations.\n\n"
                    )
        except Exception:
            pass

    if is_in_combat(session):
        pres_npcs = [
            game_engine._get_npc_name(n)
            for n in (session.get("current_npcs") or [])
            if n and game_engine._get_npc_name(n) and game_engine._get_npc_name(n).lower() != "none"
        ]
        if pres_npcs:
            npc_str = ", ".join(pres_npcs)
            verb = "are" if len(pres_npcs) > 1 else "is"
            return (
                f"PRESENT CHARACTERS IN COMBAT SCENE ({npc_str}):\n"
                f"- {npc_str} {verb} physically present in the scene during this enemy encounter.\n"
                f"- You MUST include {npc_str} in `npcs_present` and `present_named_characters`, and narrate how {npc_str} and the player react to the hostile enemies.\n\n"
            )
        return ""

    if new_partners:

        partner_str = ", ".join(new_partners)

        party_npcs = ctx.party_npcs if session.get("id") else []

        human_count = len(session.get("turn_order", [])) if session else 1

        _outer_scen_k = session.get("scenario", "fantasy") if session else "fantasy"
        is_nsfw = is_nsfw_scenario(_outer_scen_k)
        _outer_phys = (db.get_session_physical_state(session.get("id", 0)) if session and session.get("id") else None) or (session.get("physical_state", {}) if session else {})
        _outer_ic = str(_outer_phys.get("intimate_contact", "")).lower() if isinstance(_outer_phys, dict) else ""
        from mechanics.characters.physical_state import (
            is_erotic_intimate_contact as _is_erotic_ic_outer,
            detect_intimate_disengagement as _detect_disengage_outer,
        )
        from mechanics.intimacy.intimate_excitement import classify_intimate_act as _classify_dlg_act
        _is_disengaging_dlg = _detect_disengage_outer(actions) if actions else False
        _dlg_act_text = " ".join(
            str(a.get("label", "") if isinstance(a, dict) else a)
            for a in (actions or [])
        )
        _dlg_act_succeeded = True
        for _da in (actions or []):
            if isinstance(_da, dict):
                _dchk = _da.get("check")
                _dtier = getattr(_dchk, "tier", None) or (_dchk.get("tier") if isinstance(_dchk, dict) else None)
                if _da.get("success") is False or _dtier in ("fail", "crit_fail"):
                    _dlg_act_succeeded = False
                    break
        _in_active_erotic_dlg = bool(
            is_nsfw
            and not _is_disengaging_dlg
            and (
                _is_erotic_ic_outer(_outer_ic)
                or (
                    _dlg_act_succeeded
                    and _dlg_act_text
                    and any(
                        _classify_dlg_act(_dlg_act_text, intimate_contact_str=_outer_ic, partner_name=_dp_cand).get("act_type", "none") not in ("none", "foreplay_nongenital")
                        for _dp_cand in (new_partners or ["Partner"])
                    )
                )
            )
        )

        _scen_name = session.get("scenario", "fantasy")
        _is_combat_scen = (
            scenario_data.is_mechanic_enabled(_scen_name, "tactical_combat")
            and not scenario_data.is_non_combat_scenario(_scen_name)
            and not scenario_data.has_tag(_scen_name, "non_combat")
            and not scenario_data.has_tag(_scen_name, "high_school")
        )

        recruitment_prompt = ""
        if not _is_combat_scen:
            recruitment_prompt = "  * PARTY RECRUITMENT DISABLED: This is a non-combat / civilian scenario. NEVER generate party recruitment, mercenary hire, or companion joining choices.\n"
        elif not _in_active_erotic_dlg and (human_count + len(party_npcs) < 4):
            from mechanics.social.relationships.relationships_engine import get_scenario_recruitment_phrasing
            enemy_list = game_engine.get_active_enemies(session) or []
            enemy_names = {game_engine._get_npc_name(e).lower() for e in enemy_list if e}
            lore_people = db.get_lorebook(session["id"]).get("person", []) if session.get("id") else []
            is_anom_dlg = scenario_data.is_anomalous_incursions_scenario(_scen_name)
            for partner in new_partners:
                if not partner or partner.lower() in enemy_names:
                    continue
                lore_ent = next((p for p in lore_people if p.get("name", "").lower() == partner.lower()), {})
                t_role = str(lore_ent.get("role") or lore_ent.get("occupation") or lore_ent.get("description") or "").lower()
                if any(m in t_role for m in ("merchant", "shopkeeper", "vendor", "apothecary", "peddler", "trader")):
                    continue
                if is_anom_dlg and session.get("id"):
                    try:
                        from mechanics.characters.rosters.anomalous_npc_tags import classify_anomalous_npc_tag, TAG_SPECIAL_AGENT
                        if classify_anomalous_npc_tag(lore_ent or partner, session_id=session["id"], scen_key=_scen_name) != TAG_SPECIAL_AGENT:
                            continue
                    except Exception:
                        pass
                cd = db.get_recruitment_cooldown(session["id"], partner) if session.get("id") else 0
                if cd == 0 and not any(p.get("name", "").lower() == partner.lower() for p in party_npcs):
                    rec_phrasing = get_scenario_recruitment_phrasing(_scen_name, partner)
                    recruitment_prompt += (
                        f"  * 🤝 [CHA] Companion Team-Up / Recruitment check: '{rec_phrasing['choice_label']}' "
                        f"(Offer this skill check choice when talking to friendly/allied NPCs to invite them onto your {rec_phrasing['group_noun']}. "
                        f"{rec_phrasing['narration_guidance']}).\n"
                    )
                elif cd > 0:
                    recruitment_prompt += f"  * Note: {partner} declined a team-up / recruitment invitation earlier and cannot be invited again today (on cooldown until next day/tomorrow). NEVER offer a recruitment choice for {partner}.\n"

        contact_exchange_prompt = ""
        from localization import format_contact_exchange_label
        from mechanics.phone import resolve_contact_exchange_mode, scenario_supports_contact_exchange
        if scenario_supports_contact_exchange(_scen_name) and not _in_active_erotic_dlg:
            from mechanics.social.relationships.relationships_engine import can_player_dm_contact, is_contact_eligible, calculate_contact_exchange_dc
            from mechanics.characters.rosters.roster_tags import resolve_record_age_group as _dlg_resolve_rec_ag
            party_names_lower = {str(p.get("name", "")).strip().lower() for p in party_npcs}
            lore_people = db.get_lorebook(session["id"]).get("person", []) if session.get("id") else []
            stage_npcs_dlg = session.get("pre_turn_stage_npcs") or session.get("current_npcs") or []
            for partner in new_partners:
                if not partner:
                    continue
                p_low_ce = partner.lower().strip()
                lore_ent = next((p for p in lore_people if p.get("name", "").lower() == p_low_ce), {})
                stage_ent = next((n for n in stage_npcs_dlg if isinstance(n, dict) and str(n.get("name") or "").strip().lower() == p_low_ce), {})
                t_role = str(lore_ent.get("role") or lore_ent.get("occupation") or stage_ent.get("role") or "").lower()
                t_desc = str(lore_ent.get("description") or stage_ent.get("description") or "").lower()
                t_grade = str(lore_ent.get("grade") or (lore_ent.get("basic_info") or {}).get("grade") or stage_ent.get("grade") or "")
                t_srt = str(lore_ent.get("social_role_type") or (lore_ent.get("basic_info") or {}).get("social_role_type") or stage_ent.get("social_role_type") or "")
                t_age = (
                    _dlg_resolve_rec_ag(lore_ent, scen_key=_scen_name, default_derive=False)
                    or _dlg_resolve_rec_ag(stage_ent, scen_key=_scen_name, default_derive=False)
                )
                if not is_contact_eligible(
                    name=partner,
                    role=t_role,
                    grade=t_grade,
                    description=t_desc,
                    scenario=_scen_name,
                    social_role_type=t_srt,
                    age_group=t_age,
                    session_id=session.get("id"),
                    preloaded_session=session,
                ):
                    continue
                existing_c = db.get_contact(session["id"], partner) if session.get("id") else None
                if can_player_dm_contact(existing_c, party_names_lower, scenario=_scen_name, preloaded_session=session):
                    continue
                cd = db.get_contact_request_cooldown(session["id"], partner) if session.get("id") else 0
                if cd == 0:
                    wr_ent = (
                        db.get_world_roster_npc(session["id"], partner, include_legacy_rosters=False)
                        if (not existing_c and session.get("id"))
                        else None
                    )
                    partner_rec = existing_c or wr_ent or lore_ent or stage_ent
                    dc = calculate_contact_exchange_dc(existing_c or wr_ent or lore_ent, scenario=_scen_name)
                    ce_mode = resolve_contact_exchange_mode(_scen_name, partner_record=partner_rec, session=session)
                    ce_label = format_contact_exchange_label(partner, mode=ce_mode, language=session_lang)
                    ce_kind = (
                        "Spirit Relay Contact Request"
                        if ce_mode == "spirit_relay"
                        else ("Correspondence Contact Request" if ce_mode == "correspondence" else "Smartphone Contact Request")
                    )
                    contact_exchange_prompt += (
                        f"  * [CHA] {ce_kind} check (DC {dc}): '{ce_label}' "
                        f"(Social check to exchange contact details and add {partner} to your Contacts).\n"
                    )
                elif cd > 0:
                    contact_exchange_prompt += f"  * Note: {partner} declined to share their contact info earlier and cannot be asked again today (on cooldown until tomorrow). NEVER offer a contact request choice for {partner}.\n"

        multi_partner_note = ""

        if len(new_partners) > 1:

            multi_partner_note = (

                f"- MULTI-CHARACTER GROUP CONVERSATION DIRECTIVE ({partner_str}):\n"

                f"  * The conversation actively involves multiple participants simultaneously.\n"

                f"  * Provide diverse choices in `next_choices`:\n"

                f"    (a) Choices addressing specific individual participants directly (e.g. addressing {new_partners[0]}'s argument vs {new_partners[1]}'s stance).\n"

                f"    (b) Choices addressing the entire group/council together.\n"

                f"    (c) Stances that mediate, compromise, or find a strategic angle between differing viewpoints.\n"

            )



        # Use canonical compute_scene_beat_linger_turns helper from npcs
        from game_engine.npcs import (
            compute_scene_beat_linger_turns as _compute_linger,
            format_organic_npc_initiative_directive as _fmt_initiative,
            format_ring2_attentive_peer_cues as _fmt_ring2,
        )
        _stall_count = _compute_linger(session.get("history") or [], session=session, active_partners=new_partners)

        # Determine if any partner is a specific quest investigation target, bounty contact, or hostile confrontation
        is_quest_interrogation = False
        active_bounty_contact = None  # tuple: (partner_name, bounty_dict, active_waypoint_dict)
        has_phone_meetup = False
        contact_context_lines = []
        contacts = ctx.contacts if hasattr(ctx, "contacts") else []
        if session.get("id"):
            session_id_val = session["id"]
            partner_names_lower = [p.lower().strip() for p in new_partners]

            # Single DB round-trip for appointments (reused across bounty & quest checks below)
            appts = ctx.pending_appointments + ctx.arrived_appointments
            for appt in appts:
                a_name = appt.get("npc_name", "").lower().strip()
                if any(pn in a_name or a_name in pn for pn in partner_names_lower):
                    has_phone_meetup = True
                    break

            if not has_phone_meetup and not _in_active_erotic_dlg:
                # 1. Check for Active Bounty Contact

                active_bounties_list = [
                    q for q in db.get_session_quests(session_id_val, status="Active")
                    if not q.get("is_story_quest") and q.get("quest_type") not in ("Story Quest", "Main Quest")
                ]
                for bnt in active_bounties_list:
                    qid = bnt.get("quest_id", "")
                    bnt_wps = db.get_quest_waypoints(session_id_val, qid, sub_obj_id=None) if qid else []
                    act_wp = db.get_active_waypoint(session_id_val, qid, sub_obj_id=None) if qid else None
                    bnt_text = f"{bnt.get('title', '')} {bnt.get('objective', '')}".lower()
                    for pn in partner_names_lower:
                        pn_matched = False
                        for w in bnt_wps:
                            t_npc = str(w.get("target_npc", "")).lower().strip()
                            if t_npc and (pn in t_npc or t_npc in pn):
                                pn_matched = True
                                break
                        if pn in bnt_text:
                            pn_matched = True
                        if pn_matched:
                            active_bounty_contact = (pn, bnt, act_wp)
                            break
                    if active_bounty_contact:
                        break

                # 2. Check for Story Quest Interrogation / Investigation
                # Single DB round-trip for active waypoints
                if not active_bounty_contact:
                    active_wps = ctx.active_waypoints
                    for wp in active_wps:
                        t_npc = str(wp.get("target_npc", "")).lower().strip()
                        if t_npc and any(pn in t_npc or t_npc in pn for pn in partner_names_lower):
                            is_quest_interrogation = True
                            break
                        wp_text = f"{wp.get('title', '')} {wp.get('objective', '')} {wp.get('notes', '')}".lower()
                        for pn in partner_names_lower:
                            if pn in wp_text:
                                is_quest_interrogation = True
                                break
                        if is_quest_interrogation:
                            break

            contact_peer_pool = [c.get("name", "") for c in contacts if isinstance(c, dict) and c.get("name")]
            stg_npcs_all = (session.get("pre_turn_stage_npcs") or []) + (session.get("current_npcs") or [])
            stg_peer_pool = [game_engine._get_npc_name(n) for n in stg_npcs_all if isinstance(n, dict) and game_engine._get_npc_name(n)]
            for p in new_partners:

                p_low = p.lower().strip()
                p_toks = namegen.get_unique_person_tokens(p, peer_names=new_partners, min_len=2)
                p_given = namegen.get_given_name(p).lower().strip()

                matched_c = next((
                    c for c in contacts
                    if c.get("name", "").lower().strip() == p_low or
                    c.get("npc_id", "").lower().strip() == p_low.replace(" ", "_")
                ), None)
                if not matched_c and p_toks:
                    c_cands = [
                        c for c in contacts
                        if p_toks & namegen.get_unique_person_tokens(c.get("name", ""), peer_names=contact_peer_pool, min_len=2)
                    ]
                    if len(c_cands) == 1:
                        matched_c = c_cands[0]
                if not matched_c:
                    matched_c = next((
                        n for n in stg_npcs_all
                        if isinstance(n, dict) and n.get("name", "").lower().strip() == p_low
                    ), None)
                    if not matched_c and p_toks:
                        s_cands = [
                            n for n in stg_npcs_all
                            if isinstance(n, dict) and (p_toks & namegen.get_unique_person_tokens(n.get("name", ""), peer_names=stg_peer_pool, min_len=2))
                        ]
                        if len(s_cands) == 1:
                            matched_c = s_cands[0]

                if matched_c:
                    from mechanics.characters.persona.actor_card import build_actor_direction_card
                    from mechanics.characters.genealogy import build_topic_aware_npc_context

                    # Merge contact with lorebook entity if available
                    merged_npc = dict(matched_c)
                    if session.get("id"):
                        try:
                            lore_ent = db.get_lorebook_entity(session["id"], p)
                            if lore_ent:
                                for lk, lv in lore_ent.items():
                                    if lv and not merged_npc.get(lk):
                                        merged_npc[lk] = lv
                        except Exception:
                            pass

                    # Overlay living scene stage state (micro_blocking, composure_state, attention_ring, stage_role)
                    stage_source = None
                    pre_stage_list = session.get("pre_turn_stage_npcs") or []
                    for stg in pre_stage_list:
                        if isinstance(stg, dict):
                            s_nm = game_engine._get_npc_name(stg).lower().strip()
                            s_toks = namegen.get_unique_person_tokens(s_nm, peer_names=pre_stage_list, min_len=2)
                            if s_nm == p_low or bool(p_toks & s_toks):
                                stage_source = stg
                                break
                    if not stage_source and isinstance(session.get("scene_stage_state"), dict):
                        st_dict = session["scene_stage_state"].get(p_low) or (session["scene_stage_state"].get(p_given) if len(p_given) >= 2 else None)
                        if isinstance(st_dict, dict):
                            stage_source = st_dict
                    if stage_source:
                        for sk in ("micro_blocking", "composure_state", "composure_ttl", "stage_role", "attention_ring"):
                            if stage_source.get(sk) is not None:
                                merged_npc[sk] = stage_source[sk]

                    lead_char = party[0][0] if party and isinstance(party[0], (tuple, list)) else (party[0] if party and isinstance(party[0], dict) else {})
                    if not lead_char and actions and isinstance(actions[0], dict) and isinstance(actions[0].get("char"), dict):
                        lead_char = actions[0]["char"]

                    npcs_present_now = session.get("pre_turn_stage_npcs") or session.get("current_npcs") or []
                    dps_lower = {str(dp).lower().strip() for dp in (new_partners or [])}
                    bystanders = [
                        n_name for n in npcs_present_now
                        if (n_name := game_engine._get_npc_name(n))
                        and n_name.lower().strip() not in dps_lower
                        and not game_engine.is_dialogue_partner(n_name, new_partners)
                    ]

                    card_text = build_actor_direction_card(
                        session=session,
                        npc=merged_npc,
                        context=ctx,
                        active_partners=new_partners,
                        actions=actions,
                        in_active_erotic=_in_active_erotic_dlg,
                        player_char=lead_char,
                        bystander_names=bystanders,
                    )

                    topic_context = build_topic_aware_npc_context(
                        matched_c,
                        actions=actions,
                        session_history=session.get("history", []),
                        scenario=session.get("scenario", "fantasy")
                    )

                    if topic_context:
                        card_text += "\n" + topic_context

                    contact_context_lines.append(card_text)



        contact_info_block = ""

        if contact_context_lines:

            contact_info_block = "- KNOWN CHARACTER CONTEXT & RELATIONSHIP:\n" + "\n".join(contact_context_lines) + "\n"

        recent_phone_blocks = []
        if session.get("id"):
            session_id_val = session["id"]
            contacts = ctx.contacts
            for p in new_partners:
                p_low = p.lower().strip()
                matched_c = next((
                    c for c in contacts
                    if c.get("name", "").lower().strip() == p_low or
                    c.get("npc_id", "").lower().strip() == p_low.replace(" ", "_")
                ), None)
                if matched_c:
                    c_npc_id = matched_c.get("npc_id", p_low.replace(" ", "_"))
                    c_basic = matched_c.get("basic_info") if isinstance(matched_c.get("basic_info"), dict) else {}
                    try:
                        last_in_person_ts = float(c_basic.get("last_in_person_ts") or 0)
                    except (ValueError, TypeError):
                        last_in_person_ts = 0.0

                    # Fetch recent phone messages (up to 4)
                    raw_phone_msgs = db.get_phone_messages(session_id_val, c_npc_id, limit=4)
                    if raw_phone_msgs:
                        def _get_ts(msg_item):
                            try:
                                return float(msg_item.get("timestamp") or 0)
                            except (ValueError, TypeError):
                                return 0.0

                        # Determine fresh messages: sent after the last in-person interaction
                        fresh_msgs = [m for m in raw_phone_msgs if _get_ts(m) > last_in_person_ts]
                        # If appointment is active or fresh messages exist, present them
                        msgs_to_show = fresh_msgs if fresh_msgs else (raw_phone_msgs[-2:] if has_phone_meetup else [])

                        if msgs_to_show:
                            msg_lines = []
                            has_media_exchange = False
                            has_rendezvous_plan = False
                            for m in msgs_to_show:
                                snd = "Player" if m.get("sender") == "player" else p
                                txt = m.get("message", "")
                                if any(k in txt for k in ("[Attached Intimate", "[Attached Photo", "[Attached Video", "Video:", "Photo:")):
                                    has_media_exchange = True
                                if any(k in txt.lower() for k in ("meet", "meetup", "music room", "rendezvous", "gate", "see you")):
                                    has_rendezvous_plan = True
                                msg_lines.append(f"    • {snd}: \"{txt}\"")

                            callback_hints = []
                            if has_media_exchange:
                                callback_hints.append(
                                    f"  * EXCHANGED MEDIA CALLBACK (PROACTIVE): You and the player recently exchanged photos or videos over text. "
                                    f"Naturally react to this in your initial dialogue, greeting, or body language (e.g. blushing, playful teasing, coy smirk, or asking what they thought of it)!"
                                )
                            if has_rendezvous_plan:
                                callback_hints.append(
                                    f"  * AGREED MEETUP CONTINUITY: You two planned this meetup over text. Seamlessly connect your greeting to the plans you made in Direct Messages."
                                )

                            hint_text = "\n".join(callback_hints) + "\n" if callback_hints else ""
                            recent_phone_blocks.append(
                                f"  [RECENT MOBILE TEXTS & EXCHANGES WITH {p}]:\n"
                                + "\n".join(msg_lines) + "\n"
                                f"  * DIRECTIVE: These messages were exchanged over the phone just prior to meeting face-to-face. "
                                f"Maintain continuous conversational thread! The character naturally remembers what was discussed and should react accordingly.\n"
                                + hint_text
                            )

        recent_phone_section = "\n".join(recent_phone_blocks) + "\n" if recent_phone_blocks else ""

        trait_behavioral_blocks = []
        trait_behavioral_section = ""



        intimate_dynamic_openness_blocks = []

        if is_nsfw and session.get("id"):

            session_id_val = session["id"]

            contacts = ctx.contacts

            curr_phys = (db.get_session_physical_state(session.get("id", 0)) if session.get("id") else None) or session.get("physical_state", {})
            from mechanics.characters.physical_state import is_erotic_intimate_contact, match_actor_key
            from mechanics.intimacy.intimate_excitement import is_in_refractory_cooldown, infer_last_act_from_state

            contact_peer_pool_2 = [c.get("name", "") for c in contacts if isinstance(c, dict) and c.get("name")]
            curr_npcs_list = session.get("current_npcs") or []
            curr_peer_pool_2 = [game_engine._get_npc_name(n) for n in curr_npcs_list if isinstance(n, dict) and game_engine._get_npc_name(n)]
            for p in new_partners:

                p_low = p.lower().strip()
                p_toks = namegen.get_unique_person_tokens(p, peer_names=new_partners, min_len=2)
                p_given = namegen.get_given_name(p).lower().strip()

                matched_c = next((
                    c for c in contacts
                    if c.get("name", "").lower().strip() == p_low or
                    c.get("npc_id", "").lower().strip() == p_low.replace(" ", "_")
                ), None)
                if not matched_c and p_toks:
                    c_cands = [
                        c for c in contacts
                        if p_toks & namegen.get_unique_person_tokens(c.get("name", ""), peer_names=contact_peer_pool_2, min_len=2)
                    ]
                    if len(c_cands) == 1:
                        matched_c = c_cands[0]
                if not matched_c:
                    matched_c = next((
                        n for n in curr_npcs_list
                        if isinstance(n, dict) and n.get("name", "").lower().strip() == p_low
                    ), None)
                if not matched_c and p_toks:
                    n_cands = [
                        n for n in curr_npcs_list
                        if isinstance(n, dict) and (p_toks & namegen.get_unique_person_tokens(n.get("name", ""), peer_names=curr_peer_pool_2, min_len=2))
                    ]
                    if len(n_cands) == 1:
                        matched_c = n_cands[0]

                curr_ic = str(curr_phys.get("intimate_contact", "")).lower() if curr_phys else ""
                if is_nsfw and not _is_disengaging_dlg and (is_erotic_intimate_contact(curr_ic) or _in_active_erotic_dlg) and (p_low in curr_ic or (len(p_given) >= 2 and p_given in curr_ic) or any(t in curr_ic for t in p_toks if len(t) >= 3) or " with " not in curr_ic or _in_active_erotic_dlg):
                    climax_info = curr_phys.get("climax_state", {}) if curr_phys else {}
                    excitement_data = curr_phys.get("excitement", {}) if curr_phys else {}
                    actors_exc = excitement_data.get("actors", {}) if isinstance(excitement_data, dict) else {}
                    partner_climaxes_map = climax_info.get("partner_climaxes", {}) if isinstance(climax_info, dict) else {}
                    partner_peaked = climax_info.get("partner_climaxed", False) or "partner reached climax" in curr_ic or "partner peaked" in curr_ic
                    player_peaked = climax_info.get("player_climaxed", False) and "hypersensitive ongoing" not in curr_ic
                    premature_finish = excitement_data.get("premature_finish", False) or "player reached climax spent, partner unsatisfied" in curr_ic
                    curr_act = infer_last_act_from_state(curr_phys, action_str=_dlg_act_text)
                    is_penetrative_act = curr_act in ("penetrative", "anal_give", "anal_receive")
                    act_display = "foreplay" if curr_act == "foreplay_nongenital" else curr_act.replace("_", " ")

                    p_gender = str(matched_c.get("gender") or (matched_c.get("appearance") or {}).get("gender") or "Female").lower() if matched_c else "female"
                    is_male_npc = "male" in p_gender and "female" not in p_gender
                    lead_char = party[0][0] if party and isinstance(party[0], (tuple, list)) else (party[0] if party and isinstance(party[0], dict) else {})
                    if not lead_char and actions and isinstance(actions[0], dict) and isinstance(actions[0].get("char"), dict):
                        lead_char = actions[0]["char"]
                    player_gender = str(lead_char.get("gender", "Male")).lower()
                    is_female_player = "female" in player_gender or "woman" in player_gender

                    # Include excitement gauge status in directive if active
                    lead_name = lead_char.get("name") or "Player"
                    p_val = 0
                    if excitement_data.get("active") and actors_exc:
                        p_exc_key = match_actor_key(p, actors_exc)
                        pl_exc_key = match_actor_key(lead_name, actors_exc)
                        p_val = actors_exc.get(p_exc_key, {}).get("meter", 0)
                        pl_val = actors_exc.get(pl_exc_key, {}).get("meter", 0)
                        gauge_str = f" [Current Excitement Gauges: {lead_name}: {pl_val}% | {p}: {p_val}%]"
                    else:
                        gauge_str = ""

                    p_clim_k = match_actor_key(p, partner_climaxes_map) if partner_climaxes_map else ""
                    this_p_clim = bool(partner_climaxes_map.get(p_clim_k or p, False)) if partner_climaxes_map else (partner_peaked or p_val >= 100)

                    if premature_finish and not this_p_clim and p_val < 100:
                        partner_demanded = bool(excitement_data.get("partner_demanded", True))
                        if partner_demanded:
                            intimate_dynamic_openness_blocks.append(
                                f"  * [PREMATURE PLAYER FINISH & UNSATISFIED PARTNER DEMAND ({p})]: The player character has finished, but {p} is STILL UNSATISFIED!{gauge_str} "
                                f"Penetrative intercourse ceases due to physical depletion. {p} MUST express frustration or unfulfilled desire according to their dynamic, "
                                f"assertively or teasingly demanding that the player use their fingers or tongue to bring {p} to climax before sleeping!"
                            )
                        else:
                            intimate_dynamic_openness_blocks.append(
                                f"  * [PREMATURE PLAYER FINISH & QUIET LONGING ({p})]: The player character has finished, leaving {p} unsatisfied.{gauge_str} "
                                f"Penetrative intercourse ceases. While unfulfilled, {p} does NOT forcefully demand stimulation; they show gentle flushed longing, a soft sigh, "
                                f"or tenderly kiss the player's shoulder and reassure them to rest in aftercare."
                            )
                    elif premature_finish and (this_p_clim or p_val >= 100):
                        intimate_dynamic_openness_blocks.append(
                            f"  * [SATISFIED PARTNER IN AFTERSHOCKS ({p})]: {p} has already reached climax and is resting warmly in post-orgasmic aftershocks,{gauge_str} "
                            f"watching affectionately or lending soft kisses while the player attends to any still-unsatisfied partner(s)."
                        )
                    elif this_p_clim and not player_peaked:
                        if is_male_npc:
                            act_cont_note = (
                                f"{p} has reached climax and catches his breath through aftershocks while the player continues toward her own release (using hands, mouth, or sensual friction). "
                            )
                        elif is_female_player and is_penetrative_act:
                            act_cont_note = (
                                f"Intercourse continues with the player maintaining rhythm toward her own release while {p} trembles from aftershocks. "
                            )
                        elif is_penetrative_act:
                            act_cont_note = (
                                f"Intercourse continues actively inside {p}. Narration MUST portray {p} trembling from aftershocks/contractions while the player continues their rhythm toward their own release. "
                            )
                        else:
                            act_cont_note = (
                                f"The current intimate act ({curr_act}) continues with {p} trembling from aftershocks while the player has not yet reached their own release (do NOT assume penetration unless the player explicitly transitions to it). "
                            )
                        intimate_dynamic_openness_blocks.append(
                            f"  * [INTIMATE PACING & PLAYER CLIMAX PRIMACY ({p})]: {p} reached climax in the previous beat, but the player character is STILL GOING and has not finished!{gauge_str} "
                            f"{act_cont_note}"
                            f"STRICTLY FORBIDDEN: NEVER narrate falling asleep, cuddling, or ending the session! "
                            f"STRICTLY FORBIDDEN: NEVER offer aftercare options or aftercare choices in `next_choices` until the player reaches their own climax! "
                            f"`next_choices` MUST provide active choices grounded in the current act/posture to continue, transition, or push toward the player's own climax!"
                        )
                    elif not player_peaked:
                        act_pace_note = (
                            "Intercourse continues with active rhythm and intimate contact. "
                            if is_penetrative_act
                            else f"Maintain the current intimate act ({act_display}) and postures without assuming penetrative intercourse unless the player explicitly transitions to it. "
                        )
                        intimate_dynamic_openness_blocks.append(
                            f"  * [INTIMATE ENCOUNTER PACING & PLAYER PRIMACY ({p})]: You and {p} are engaged in intimate contact ({curr_ic}).{gauge_str} "
                            f"If {p} reaches climax during this turn, their orgasm is a mid-act milestone—IT DOES NOT END THE SESSION! "
                            f"{act_pace_note}NEVER narrate premature collapse or aftercare sleep until the player reaches their own climax or chooses to stop! "
                            f"NEVER offer aftercare choices in `next_choices` until the player reaches their own climax!"
                        )

            # Check if in refractory cooldown on normal dialogue (injected once per turn)
            in_refr, refr_mins = is_in_refractory_cooldown(session, curr_phys)
            if in_refr and refr_mins > 0:
                curr_ic_dlg = str(curr_phys.get("intimate_contact", "")).lower() if curr_phys else ""
                exc_dlg = (curr_phys.get("excitement") or {}) if curr_phys else {}
                pl_climaxed_dlg = bool((curr_phys.get("climax_state") or {}).get("player_climaxed")) if curr_phys else False
                pl_in_refr_dlg = bool(exc_dlg.get("player_in_refractory")) if exc_dlg.get("player_in_refractory") is not None else ("ongoing for player" not in curr_ic_dlg or pl_climaxed_dlg)
                if pl_in_refr_dlg:
                    lead_c_dlg = party[0][0] if party and isinstance(party[0], (tuple, list)) else (party[0] if party and isinstance(party[0], dict) else {})
                    if not lead_c_dlg and actions and isinstance(actions[0], dict) and isinstance(actions[0].get("char"), dict):
                        lead_c_dlg = actions[0]["char"]
                    pl_gen_dlg = str(lead_c_dlg.get("gender", "Male")).lower() if isinstance(lead_c_dlg, dict) else "male"
                    if "female" in pl_gen_dlg or "woman" in pl_gen_dlg:
                        intimate_dynamic_openness_blocks.append(
                            f"  * [POST-CLIMAX RECOVERY / AFTERCARE ACTIVE]: Both partners are resting in post-climax recovery (~{refr_mins} in-game minutes remaining). "
                            f"Full penetrative intercourse cannot be sustained yet. Direct any physical intimacy toward tender aftercare (kissing, gentle caressing, pillow talk, or cuddling)."
                        )
                    else:
                        intimate_dynamic_openness_blocks.append(
                            f"  * [REFRACTORY COOLDOWN ACTIVE]: The male player character is currently catching their breath and physically spent (~{refr_mins} in-game minutes remaining). "
                            f"Full penetrative intercourse cannot be sustained yet. Direct any physical intimacy toward non-penetrative affection (kissing, gentle caressing, manual/oral attention, pillow talk, or cuddling)."
                        )
                elif not _in_active_erotic_dlg:
                    refr_partners_dlg = exc_dlg.get("refractory_partners") if isinstance(exc_dlg.get("refractory_partners"), dict) else {}
                    for p in (new_partners or []):
                        matched_rp = match_actor_key(p, refr_partners_dlg) if refr_partners_dlg else ""
                        if matched_rp and refr_partners_dlg.get(matched_rp):
                            intimate_dynamic_openness_blocks.append(
                                f"  * [PARTNER POST-CLIMAX RECOVERY ({p})]: {p} recently reached climax and is resting in post-climax recovery (~{refr_mins} in-game minutes remaining). "
                                f"Acknowledge their satisfied, recovering state naturally in dialogue or gentle affection."
                            )

        intimate_dynamic_openness_section = "\n".join(intimate_dynamic_openness_blocks) + "\n" if intimate_dynamic_openness_blocks else ""



        # Use canonical format_organic_npc_initiative_directive — single prompt-level initiative note injected
        # exactly once in dialogue_prompt_block (NOT in directive_note, preventing duplication).
        if active_bounty_contact and not has_phone_meetup:
            _stall_dialogue_type = "bounty"
            _stall_bounty_title = active_bounty_contact[1].get("title", "") if active_bounty_contact else ""
        elif is_quest_interrogation and not has_phone_meetup:
            _stall_dialogue_type = "quest"
            _stall_bounty_title = ""
        else:
            _stall_dialogue_type = "social"
            _stall_bounty_title = ""

        _partner_stage_npc = None
        _all_stage = (session.get("pre_turn_stage_npcs") or []) + (session.get("current_npcs") or [])
        if new_partners:
            _p_first_low = new_partners[0].lower().strip()
            _p_toks = namegen.get_unique_person_tokens(new_partners[0], peer_names=new_partners, min_len=2)
            _partner_stage_npc = next((
                n for n in _all_stage
                if isinstance(n, dict) and (
                    n.get("name", "").lower().strip() == _p_first_low
                    or bool(_p_toks & namegen.get_unique_person_tokens(n.get("name", ""), peer_names=_all_stage, min_len=2))
                )
            ), None)
        if not _partner_stage_npc:
            _partner_stage_npc = {"name": partner_str}

        from mechanics.world.presence.schedules import get_time_block_key
        _dlg_cur_loc = session.get("current_location", "")
        _dlg_cur_min = int(session.get("current_minute", 480) or 480)
        _dlg_scen_key = session.get("scenario", "fantasy")
        _dlg_time_slot = session.get("time_slot") or get_time_block_key(_dlg_cur_min)
        _stall_note = "" if _in_active_erotic_dlg else _fmt_initiative(
            linger_turns=_stall_count,
            npc=_partner_stage_npc,
            current_location=_dlg_cur_loc,
            time_slot=_dlg_time_slot,
            dialogue_type=_stall_dialogue_type,
            bounty_title=_stall_bounty_title,
            current_minute=_dlg_cur_min,
            scen_key=_dlg_scen_key,
        )

        ring2_peer_section = _fmt_ring2(session.get("pre_turn_stage_npcs") or session.get("current_npcs") or [], active_partners=new_partners)

        _dynamic_ledger_section = ""
        if not _in_active_erotic_dlg and new_partners and new_partners[0]:
            try:
                from mechanics.social.conversation.conversation_choices import (
                    resolve_partner_conversation_profile,
                    get_partner_conversation_budget_state,
                )
                from mechanics.social.conversation.band_fallbacks import _recent_action_labels_lower
                _lead_prof = resolve_partner_conversation_profile(session, new_partners[0], party=party)
                _b_state = get_partner_conversation_budget_state(session, _lead_prof)
                _asked = _recent_action_labels_lower(session, limit=12, actions=actions, partner_name=new_partners[0])
                _rem_b = int(_b_state.get("remaining_budget", 3))
                _ledger_lines = []
                if _asked:
                    _asked_fmt = "; ".join(f"'{x}'" for x in _asked[:8])
                    _ledger_lines.append(
                        f"  * ALREADY ASKED / DISCUSSED (DO NOT REPEAT OR PARAPHRASE IN `next_choices`): {_asked_fmt}"
                    )
                if _lead_prof.get("is_private_meetup"):
                    _ledger_lines.append(
                        f"  * PRIVATE MEETUP / DATE FOCUS: Prioritize personal getting-to-know-you questions, venue small talk, warm compliments, lighthearted jokes, and natural chemistry over generic work/agency rumors."
                    )
                if _rem_b <= 1:
                    _ledger_lines.append(
                        f"  * [NATURAL CONVERSATION PAUSE]: Small-talk budget is nearly exhausted ({_rem_b} exchange left). Have {new_partners[0]} answer warmly/naturally while subtly signaling a natural pause (glancing at their duties, watch, or surroundings) so the player feels comfortable wrapping up the conversation."
                    )
                if _ledger_lines:
                    _dynamic_ledger_section = "- [DYNAMIC CONVERSATION LEDGER & PACING]:\n" + "\n".join(_ledger_lines) + "\n"
            except Exception:
                _dynamic_ledger_section = ""

        _dlg_phys_early = (db.get_session_physical_state(session.get("id", 0)) if session.get("id") else None) or session.get("physical_state", {})
        _dlg_ic_early = str(_dlg_phys_early.get("intimate_contact", "")).lower() if _dlg_phys_early else ""
        from mechanics.characters.physical_state import is_erotic_intimate_contact as _is_erotic_ic_early
        _in_active_erotic_dlg = bool(_in_active_erotic_dlg or (is_nsfw and not _is_disengaging_dlg and _is_erotic_ic_early(_dlg_ic_early)))

        try:
            from mechanics.social.factions.hierarchy import resolve_deference_protocol as _dlg_resolve_proto
            _h_factions = session.get("_cached_factions")
            if _h_factions is None and isinstance(getattr(ctx, "world_bundle", None), dict):
                _h_factions = ctx.world_bundle.get("factions")
            if _h_factions is None and session.get("id"):
                _h_factions = db.get_factions(session["id"]) or []
            _h_contacts = getattr(ctx, "contacts", None) or []
            _h_lore_ppl: list = []
            if isinstance(getattr(ctx, "world_bundle", None), dict):
                _h_lore_ppl = ((ctx.world_bundle.get("lore") or {}).get("person")) or []
            elif session.get("id"):
                _h_lore_ppl = (db.get_lorebook(session["id"]).get("person") or [])
            _h_stage = session.get("pre_turn_stage_npcs") or session.get("current_npcs") or []
            _dp_low_set = {str(p).strip().lower() for p in new_partners if p}
            _h_bystanders = [
                n for n in _h_stage
                if isinstance(n, dict) and n.get("name") and str(n.get("name")).strip().lower() not in _dp_low_set
            ]
            _h_is_priv = not bool(_h_bystanders) and len(new_partners) <= 1
            for _dp_nm in new_partners:
                if not _dp_nm:
                    continue
                _dp_low = str(_dp_nm).strip().lower()
                _st_ent = next((n for n in _h_stage if isinstance(n, dict) and str(n.get("name", "")).strip().lower() == _dp_low), {})
                _lr_ent = next((l for l in _h_lore_ppl if isinstance(l, dict) and str(l.get("name", "")).strip().lower() == _dp_low), {})
                _ct_ent = next((c for c in _h_contacts if isinstance(c, dict) and str(c.get("name", "")).strip().lower() == _dp_low), {})
                _merged_tgt = dict(_lr_ent)
                _merged_tgt.update(_st_ent)
                if not _merged_tgt.get("name"):
                    _merged_tgt["name"] = _dp_nm
                if _ct_ent:
                    for _ck in ("relationship_score", "track", "gender", "unlocked_traits", "age_group", "traits", "is_special_agent", "anomalous_npc_tag", "grade", "role"):
                        if _ct_ent.get(_ck) is not None and not _merged_tgt.get(_ck):
                            _merged_tgt[_ck] = _ct_ent[_ck]
                    if isinstance(_ct_ent.get("basic_info"), dict):
                        _m_bi = dict(_merged_tgt.get("basic_info") or {}) if isinstance(_merged_tgt.get("basic_info"), dict) else {}
                        for _bk, _bv in _ct_ent["basic_info"].items():
                            if _bv not in (None, "", "None", "Unknown", [], {}) and not _m_bi.get(_bk):
                                _m_bi[_bk] = _bv
                        _merged_tgt["basic_info"] = _m_bi
                _p_proto = _dlg_resolve_proto(
                    lead_char,
                    _merged_tgt,
                    session=session,
                    factions=_h_factions,
                    relationship=_ct_ent or _merged_tgt,
                    bystanders=_h_bystanders,
                    location=_dlg_cur_loc,
                    is_private=_h_is_priv,
                    language=session_lang,
                    narrative_style=str(session.get("narrative_style") or ""),
                    is_speaker_player=True,
                    is_target_player=False,
                )
                if _p_proto.mode == "peer_casual":
                    _rev_p = _dlg_resolve_proto(
                        _merged_tgt,
                        lead_char,
                        session=session,
                        factions=_h_factions,
                        relationship=_ct_ent or _merged_tgt,
                        bystanders=_h_bystanders,
                        location=_dlg_cur_loc,
                        is_private=_h_is_priv,
                        language=session_lang,
                        narrative_style=str(session.get("narrative_style") or ""),
                        is_speaker_player=False,
                        is_target_player=True,
                    )
                    if _rev_p.is_reverse:
                        _p_proto = _rev_p
                partner_protocols.append(_p_proto)
                partner_register_contexts.append({
                    "partner_name": _dp_nm,
                    "merged": _merged_tgt,
                    "contact": _ct_ent,
                    "protocol": _p_proto,
                })
            if partner_protocols:
                lead_protocol = partner_protocols[0]
                session["_active_dialogue_protocols"] = partner_protocols
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            partner_protocols = []
            lead_protocol = None

        _dealt_social_seeds_section = ""
        if _in_active_erotic_dlg or not new_partners:
            session.pop("_dealt_social_seeds", None)
        else:
            try:
                from mechanics.social.conversation import deck as _social_deck, pacing as _social_pacing
                _hist_list = session.get("history") or []
                _last_narr_txt = ""
                if _hist_list and isinstance(_hist_list[-1], dict):
                    _last_narr_txt = str(_hist_list[-1].get("next_narrative") or _hist_list[-1].get("narrative") or "")
                _seed_count = 3 if (active_bounty_contact or is_quest_interrogation) and not has_phone_meetup else 5
                _dealt = _social_deck.deal_social_deck_seeds(
                    session=session,
                    partners=new_partners,
                    party=party,
                    current_npcs=session.get("pre_turn_stage_npcs") or session.get("current_npcs") or [],
                    desired_count=_seed_count,
                    last_narrative=_last_narr_txt,
                    protocol=lead_protocol,
                )
                session["_dealt_social_seeds"] = _dealt
                _mood_note = ""
                if session.get("id"):
                    _mood_parts = []
                    for _mp_nm in [p for p in new_partners[:3] if p]:
                        _c_row = _social_pacing.sync_and_get_composure(
                            int(session["id"]),
                            _mp_nm,
                            current_day=int(session.get("current_day", 1) or 1),
                            current_minute=_dlg_cur_min,
                            scenario=_dlg_scen_key,
                        )
                        _m_mood, _ = _social_pacing.derive_mood_and_dc_mod(
                            int(_c_row.get("current_composure", 100)),
                            int(_c_row.get("max_composure", 100)),
                            str(_c_row.get("composure_state") or "composed"),
                            clear_the_air_required=bool(int(_c_row.get("clear_the_air_required") or 0) == 1),
                        )
                        _mood_parts.append(f"{_mp_nm}={_m_mood}")
                    if _mood_parts:
                        _mood_note = f"  * Active Partner Moods: {', '.join(_mood_parts)}.\n"
                if _dealt:
                    _seed_lines = []
                    for _idx_s, _sd in enumerate(_dealt, start=1):
                        _rep_tag = " [Direct Reply]" if _sd.get("is_direct_reply") else ""
                        _ab_tag = " [Class/Covert Ability]" if _sd.get("is_covert_ability") else ""
                        _seed_lines.append(
                            f"  {_idx_s}. topic_id=\"{_sd['topic_id']}\" | category=\"{_sd['category']}\" | stat=\"{_sd['stat']}\" | target=\"{_sd['target_npc']}\"{_rep_tag}{_ab_tag} -> Cue: {_sd['prompt_cue']}"
                        )
                    _dealt_social_seeds_section = (
                        "- [PRE-TURN SOCIAL SEEDS & MOOD]:\n"
                        + _mood_note
                        + "  * Author bespoke, natural, scene-grounded `next_choices` labels from these server-dealt topic seeds and copy each seed's exact `topic_id` and `category` onto its JSON choice object (NEVER leak stat names, numbers, or spoiler hints into `label` or narrative prose):\n"
                        + "\n".join(_seed_lines)
                        + "\n"
                    )
            except Exception:
                _dealt_social_seeds_section = ""

        from game_engine.prompts.system_prompts import resolve_style_and_pacing
        _, _, _eff_dlg_mode = resolve_style_and_pacing(session)
        if _eff_dlg_mode == "off":
            _two_way_conv_directive = (
                f"- 🔇 DIALOGUE MODE = OFF (MANDATORY): Do NOT include any spoken dialogue or quotation marks "
                f"for the player character or {partner_str}. Convey their entire interaction, questions, and reactions "
                f"strictly through third-person narrative prose.\n"
            )
        elif _eff_dlg_mode == "minimal":
            _two_way_conv_directive = (
                f"- 💬 DIALOGUE MODE = MINIMAL (MANDATORY): Include at most 1-2 short, impactful spoken quotes total "
                f"across the turn. STRICTLY FORBIDDEN: Do NOT write extended multi-turn back-and-forth exchanges.\n"
            )
        elif _eff_dlg_mode == "script":
            _two_way_conv_directive = (
                f"- 🎬 STAGE SCRIPT DIALOGUE DIRECTIVE (MANDATORY): Drive the scene primarily through direct two-way spoken dialogue "
                f"between the player character and {partner_str} formatted on distinct lines as **Name** *(physical action or vocal tone)*: \"Quote\" "
                f"(at least 3-5 back-and-forth exchanges).\n"
            )
        elif _eff_dlg_mode == "rich":
            _two_way_conv_directive = (
                f"- 🎭 RICH NOVEL DIALOGUE DIRECTIVE (MANDATORY): Drive the scene primarily through expressive two-way spoken banter "
                f"between BOTH the player character and {partner_str} (at least 3-5 back-and-forth quoted exchanges woven naturally into novel prose; "
                f"do NOT use stage-play `**Name**:` prefixes).\n"
            )
        else:
            _two_way_conv_directive = (
                f"- ⚡ TWO-WAY CONVERSATION DIRECTIVE (MANDATORY): "
                f"You MUST write BOTH the player character AND {partner_str} speaking aloud in direct quoted lines. "
                f"The player character's words MUST appear as a spoken quote, followed by {partner_str}'s reply. "
                f"Generate at least 2-3 back-and-forth spoken turns. "
                f"STRICTLY FORBIDDEN: Do NOT summarize the player character's words in third-person while only voicing {partner_str}.\n"
            )

        if active_bounty_contact and not has_phone_meetup:

            pn_name, bnt_q, bnt_wp = active_bounty_contact

            bnt_title = bnt_q.get("title", "Bounty Task")

            bnt_arch = bnt_q.get("quest_type", "Side Bounty")

            bnt_obj = bnt_q.get("objective", "")

            st_idx = bnt_wp.get("stage_index", 1) if bnt_wp else 1

            st_lbl = bnt_wp.get("stage_label", "Advance bounty task") if bnt_wp else "Advance bounty task"

            st_loc = bnt_wp.get("target_location", "") if bnt_wp else ""



            dialogue_prompt_block = (

                f"ACTIVE 1-ON-1 DIALOGUE MODE: BOUNTY & COMMISSION COOPERATION (Talking to: {partner_str}):\n"

                f"- Context: {partner_str} is directly tied to the active bounty '{bnt_title}' [{bnt_arch}].\n"

                f"- Overall Bounty Goal: {bnt_obj}\n"

                f"- Immediate Task (Stage {st_idx}): {st_lbl}" + (f" (Target Destination: {st_loc})\n" if st_loc else "\n") +

                f"{_two_way_conv_directive}"

                f"- CHARACTER GROUNDING & MOTIVATION:\n"

                f"  * Maintain {partner_str}'s authentic personality, social standing, and emotional tone matching this archetype. (e.g. For Secret Admirer, Justin is bashful, nervous, and earnestly seeking discretion; NEVER make him a cold informant trading council records or classified intelligence!).\n"

                f"- 🎯 BOUNTY FOCUS & CONVERSATIONAL STEERING DIRECTIVE (CRITICAL):\n"

                f"  * {partner_str}'s primary focus, concern, and urgency right now is having this bounty completed.\n"

                f"  * ANTI-DISTRACTION GUARDRAIL: If the player brings up unrelated topics (such as video games, homework, unrelated campus gossip, casual banter, or stalls), {partner_str} may react briefly/in-character (e.g. 'Wait, gaming? We can talk about games later! Right now I really need your help with...', 'Look, I appreciate the chat, but if we don't deliver these notes soon someone will see us!'), but {partner_str} MUST FIRMLY STEER the conversation back to the bounty task!\n"

                f"  * NEVER let the narration get derailed into irrelevant topics or hallucinated deals that contradict the bounty objective.\n"

                f"{contact_info_block}"
                f"{recent_phone_section}"
                f"{trait_behavioral_section}"

                f"{intimate_dynamic_openness_section}"

                f"- `next_choices`: Generate 4 to 6 conversational choices reacting directly to what {partner_str} just said. Include 1-2 choices that directly advance, accept, clarify, or commit to the bounty task, plus dynamic social seeds from `[PRE-TURN SOCIAL SEEDS & MOOD]` (echoing `topic_id` & `category`). Every substantive choice MUST require a skill check across all 7 SPECIAL stats (STR, PER, END, CHA, INT, AGI, or LUK, requirement: 3 to 12). Only the 1 dedicated conversational exit has stat: NONE and requirement: 0.\n"
                f"- CHOICE LABEL PROSE INTEGRITY (STRICT): The 'label' field must contain ONLY in-world narrative action text (e.g. 'Ask {partner_str} about the task details'). NEVER include raw JSON field names, LaTeX math formatting (\\text, \\mathbf), stat badges, or requirement numbers inside the label prose.\n"
                f"{ring2_peer_section}"
                f"{_dynamic_ledger_section}"
                f"{_dealt_social_seeds_section}"
                f"{_stall_note}"
                f"{multi_partner_note}"
                f"{recruitment_prompt}"
                f"{contact_exchange_prompt}"
                f"- `relationship_updates`: For eligible peer characters ({partner_str}), report affinity reactions (`delta_score`: +1 to +3 for good chat/banter/appealing to likes, +4 to +6 for great insight/support/flirtation targeting likes or turn-ons, +7 to +10 for major milestones; -1 to -4 for triggering dislikes/aversions/offending values/rudeness) and any newly revealed traits or preferences.\n"
                f"- ALWAYS include 1 dedicated conversational exit (stat: NONE, requirement: 0, e.g. 'Thank {partner_str} and excuse yourself to step away').\n"
                f"- STRICTLY FORBIDDEN WHILE IN DIALOGUE: Do NOT generate greeting choices ('Greet {partner_str}') or travel choices to leave the room.\n\n"

            )

        elif is_quest_interrogation and not has_phone_meetup:

            # QUEST INVESTIGATION DIALOGUE MODE

            dialogue_prompt_block = (

                f"ACTIVE 1-ON-1 OR GROUP DIALOGUE MODE: QUEST INVESTIGATION & NEGOTIATION (Talking to: {partner_str}):\n"

                f"- The party is in direct, focused dialogue regarding an active quest or investigation with {partner_str}.\n"

                f"- The player is focused on this objective until they choose to step away.\n"

                f"{_two_way_conv_directive}"

                f"{contact_info_block}"
                f"{recent_phone_section}"
                f"{trait_behavioral_section}"

                f"{intimate_dynamic_openness_section}"

                f"- `next_choices`: Generate 4 to 6 organic, distinct conversational choices reacting directly to what {partner_str} just said or proposed, combining active investigation stances with `[PRE-TURN SOCIAL SEEDS & MOOD]` (echoing `topic_id` & `category`). Every substantive choice MUST require a skill check across all 7 SPECIAL stats (STR, PER, END, CHA, INT, AGI, or LUK, requirement: 3 to 12). Only the 1 dedicated conversational exit has stat: NONE and requirement: 0.\n"
                f"- CHOICE LABEL PROSE INTEGRITY (STRICT): The 'label' field must contain ONLY in-world narrative action text (e.g. 'Press {partner_str} for details'). NEVER include raw JSON field names, LaTeX math formatting (\\text, \\mathbf), stat badges, or requirement numbers inside the label prose.\n"
                f"- Give distinct tactical stances (e.g. pressing for evidence/clues, negotiating terms/compromise, challenging motives, or offering strategic cooperation).\n"
                f"{ring2_peer_section}"
                f"{_dynamic_ledger_section}"
                f"{_dealt_social_seeds_section}"
                f"{_stall_note}"

                f"{multi_partner_note}"
                f"{recruitment_prompt}"
                f"{contact_exchange_prompt}"
                f"- `relationship_updates`: For eligible peer characters ({partner_str}), report affinity reactions and newly revealed traits/preferences. Base affinity is +1 on check success (+2 crit), -1 on check failure (-2 crit), 0 on neutral ambient talk. Add +1 to +3 for actions resonating with their traits, preferences, or turn-ons; favorite gifts scale by rarity (+3 common to +7 relic); deduct -1 to -4 for triggering dislikes, turn-offs, prying into boundaries, or failed intimate advances (disliked gifts -3 to -5).\n"

                f"- ALWAYS include 1 dedicated conversational exit (stat: NONE, requirement: 0, e.g. 'Thank {partner_str} and excuse yourself to step away').\n"

                f"- STRICTLY FORBIDDEN WHILE IN DIALOGUE: Do NOT generate greeting or conversation-initiation choices (e.g. 'Greet {partner_str}', 'Speak with {partner_str}', 'Approach {partner_str}', 'Talk to {partner_str}'). You are ALREADY talking face-to-face in active dialogue! Every choice must be a specific reply, stance, or inquiry reacting to what {partner_str} just said.\n"

                f"- STRICTLY FORBIDDEN WHILE IN DIALOGUE: Do NOT generate travel/movement choices to leave the room or interactions with unrelated NPCs outside this conversation.\n\n"

            )

        else:

            # SOCIAL & CASUAL HANGOUT DIALOGUE MODE (Default for friends, phone meetups, companions, neutral peers)
            _dlg_phys = (db.get_session_physical_state(session.get("id", 0)) if session.get("id") else None) or session.get("physical_state", {})
            _dlg_ic = str(_dlg_phys.get("intimate_contact", "")).lower() if _dlg_phys else ""
            from mechanics.characters.physical_state import is_erotic_intimate_contact as _is_erotic_ic
            _in_active_erotic_dlg = bool(_in_active_erotic_dlg or (is_nsfw and not _is_disengaging_dlg and _is_erotic_ic(_dlg_ic)))
            _is_formal_audience = bool(lead_protocol is not None and lead_protocol.suppress_casual_banter and not _in_active_erotic_dlg)
            if _in_active_erotic_dlg:

                _social_next_choices_block = (
                    f"- `next_choices`: Generate 4 context-aware intimate choices strictly grounded in the current act, postures, sensitive spots, and excitement meters in `[ACTIVE PHYSICAL & INTIMATE STATE CONTINUITY]` above (use the HYBRID CHOICE BLUEPRINTS as your situational guide). Every substantive choice MUST require a skill check (stat: END, AGI, STR, CHA, or PER, requirement: 5 to 8). Include 1 dedicated pause/exit choice with stat: NONE and requirement: 0. NEVER splice quest objectives, bounties, clues, or investigation props into intimate choices, and NEVER prefix intimate choices with ⭐, 🎯, or ⚡.\n"
                    f"- CHOICE LABEL PROSE INTEGRITY (STRICT): The 'label' field must contain ONLY in-world narrative action text. NEVER include raw JSON field names, LaTeX math formatting (\\text, \\mathbf), stat badges, or requirement numbers inside the label prose.\n"
                )
            else:
                _social_next_choices_block = (
                    f"{_dealt_social_seeds_section}"
                    f"- `next_choices`: Generate 4 to 6 diverse, contextual, Sims-style conversational choices reacting naturally to what {partner_str} just said, grounded in `[PRE-TURN SOCIAL SEEDS & MOOD]` (copy each seed's `topic_id` and `category` onto its JSON choice). Every conversational choice MUST require a skill check across all 7 SPECIAL stats (STR, PER, END, CHA, INT, AGI, or LUK, requirement: 3 to 12) EXCEPT the 1 dedicated conversational exit (`stat: NONE`, `requirement: 0`, e.g. 'Thank {partner_str} and excuse yourself to step away'):\n"
                    f"  1. 💬 [Getting to Know / Friendly Situational]: Ask about passions, work, personal boundaries, ambient world events/rumors, or immediate surroundings.\n"
                    f"  2. 🎭 [Banter / Humor / Callbacks]: Crack situational jokes, playful teasing, or callbacks to shared history and promises.\n"
                    f"  3. 💖 [Chemistry / Bold Gambles / Friction]: Express warmth, bold flirtation, or confident pushback/rivalry challenges matched to the moment (or for Shameless/Bold partners, [Bold / Provocative Flirtation / Suggestive Teasing]).\n"
                    f"  4. 🚪 [Dedicated Exit]: The ONLY action with stat: NONE and requirement: 0 is the 1 dedicated conversational exit.\n"
                    f"  - CHOICE LABEL PROSE INTEGRITY (STRICT): The 'label' field must contain ONLY in-world narrative action text (e.g. 'Ask {partner_str} how their day has been'). NEVER include raw JSON field names, LaTeX math formatting (\\text, \\mathbf), stat badges, spoiler icons, or requirement numbers inside the label prose.\n"
                )

            _dlg_mode_header = (
                f"ACTIVE DIALOGUE MODE: FORMAL AUDIENCE & HIERARCHICAL PROTOCOL (Addressing: {partner_str}):\n"
                f"- The party is conducting a structured audience/exchange with {partner_str} governed by active social hierarchy protocol.\n"
                if _is_formal_audience
                else f"ACTIVE 1-ON-1 OR GROUP DIALOGUE MODE: SOCIAL HANGOUT & INTERACTION (Talking to: {partner_str}):\n- The party is hanging out in face-to-face dialogue with {partner_str}.\n"
            )
            _dlg_tone_block = (
                f"- TONE & ATMOSPHERE: Maintain dignified formal posture, ceremonial or institutional weight, and strict deference protocol (do NOT invent casual hangout teasing or buddy banter).\n"
                if _is_formal_audience
                else f"- TONE & ATMOSPHERE: This is a lively, character-driven social/personal hangout (NOT a high-stakes investigation, council conspiracy, or melodramatic soliloquy).\n\n- DO NOT DEFAULT TO SCHEMING, CONSPIRACIES, OR COUNCIL/LOGISTICS POLITICS unless the player explicitly chooses to steer the conversation there.\n"
            )

            dialogue_prompt_block = (

                f"{_dlg_mode_header}"

                f"{_two_way_conv_directive}"

                f"{_dlg_tone_block}"

                f"- CHARACTER VOICE & ANTI-CLICHÉ RULES:\n"

                f"  * Write {partner_str}'s dialogue strictly in their unique character voice, speech mannerisms, and personality traits.\n"

                f"  * CANON INTIMACY, DATING & VIRGINITY INTEGRITY: When an NPC is asked about their romantic history, dating experience, sexual experience, past suitors, virginity, turn-ons, or turn-offs, their dialogue must strictly reflect their canon profile! A virgin character with no past relationship history (empty ex_partners) must NEVER claim to have had past boyfriends, past suitors, foreplay encounters, or 'plenty of practice balancing partners on their schedule'. When asked about turn-ons and turn-offs, they must truthfully state their canon preferences rather than inventing unlisted desires or aversions.\n"
                f"  * PROTAGONIST GENDER & ATTRACTION ALIGNMENT (CRITICAL): The player character ({pl_name}) is canonically {pl_gender.upper()} ({pl_pronoun}). When female NPCs banter or flirt with a male player ({pl_name}), they MUST address him as a man and ask what he is looking for in a girl/woman/partner. NEVER invert attraction or mistakenly ask a male player 'what are you looking for in a guy?'!\n"
                f"  * INFORMATION GATING & NARRATOR BOUNDARIES: Third-person narration must NEVER describe unrevealed intimate anatomy, underwear, or hidden erogenous spots before they have been revealed through player action or intimacy progression. NPCs who are modest or guarded must refuse or deflect intrusive intimate probing unless the player succeeds on a difficult check.\n"

                f"  * DIRECT CONVERSATION & ZERO COMPARISONS: Speak directly to the player about what is happening right now in front of you. NEVER compare the player to third parties, hypothetical people, or generic baselines (e.g. NEVER say 'Most guys would be too nervous...', 'You're not like other men...', 'Anyone else would have...'). Focus strictly on your immediate thoughts, personal reactions, playful humor, and physical presence.\n"

                f"  * STRICTLY BANNED: Do NOT write generic protagonist-flattery tropes (e.g. 'You're different from the others', 'Most people just see the title/rules', 'You have a way of saying what people need to hear', 'It's... refreshing', 'You're an interesting one').\n"

                f"  * CONCRETE CONVERSATION: Have {partner_str} react with concrete, relatable anecdotes, everyday humor, physical quirks, playful teasing, and genuine conversational flow rather than psychoanalyzing the protagonist.\n"

                f"  * PACED INTIMACY: PACED INTIMACY & SPOKEN LEWDNESS EXCEPTION: Early/mid-tier conversations (Affinity < 40) stay grounded in fun banter, shared activities, club/school stories, and lighthearted opinions. Deep vulnerable emotional confessions are reserved strictly for high-affinity milestones (50+). EXCEPTION FOR SHAMELESS & BOLD CHARACTERS: Characters with Shameless, Lewd, or Provocative dispositions have NO verbal filter—they freely use dirty humor, cheeky sexual innuendos, and double entendres even at low affinity and in casual conversation.\n"

                f"  * ROMANTIC & INTIMATE BEHAVIORAL DIVERSITY: In romantic, flirtatious, or intimate encounters, {partner_str} MUST express their defined Intimate Demeanor and authentic personality. STRICTLY BANNED: Do NOT default to generic anime stuttering ('I-I...', 'w-what...'), helpless bashfulness, or timid fidgeting. Confident, athletic, or teasing characters remain proactive, bold, physical, and vocal.\n"

                f"  * INTIMATE PACING & PLAYER CLIMAX PRIMACY: During intimate encounters, {partner_str} reaching climax/orgasm NEVER ends the session while the player is still unspent. Maintain the current physical act and postures (do NOT hallucinate penetration if engaged in oral, manual, or foreplay) while {partner_str} shivers from aftershocks. NEVER narrate collapsing together or aftercare sleep until the player reaches their own climax or chooses to stop. NEVER offer aftercare choices in next_choices until the player reaches climax. Next choices MUST include active options grounded in the current act/posture to continue, transition, or reach the player's release!\n"

                f"  * ROMANTIC INVOLVEMENT & CONFESSION DISABLER: If {partner_str} is ALREADY romantically involved / in a relationship with the player (e.g. In a Relationship, Dating, Lover, or Romantic Track), NEVER generate confession choices or relationship proposals (e.g. NEVER generate 'Confess your feelings...', 'Ask to be your girlfriend/boyfriend', or 'Ask to pursue a relationship'). They are already together! Generate romantic, affectionate, playful, or intimate choices fitting their established bond.\n"

                f"  * ANATOMICAL & SPECIES ACCURACY: When generating physical actions, touch, or intimate choices, strictly respect the character's biological species anatomy and known turn-ons. For beastfolk / furry characters (cats, wolves, foxes, rabbits, etc.), they possess animal ears at the crown of their head, a tail, and fur — NEVER mention human earlobes! Focus strictly on their canonical species traits as listed on their Actor Direction Card (e.g. their exact species ear base, sensitive tail, neck fur, or defined turn-ons) and NEVER substitute another animal species' ears or tail.\n"

                f"{contact_info_block}"
                f"{recent_phone_section}"
                f"{trait_behavioral_section}"

                f"{intimate_dynamic_openness_section}"

                f"{_social_next_choices_block}"

                f"- CONVERSATIONAL TONE & ANTI-CONFRONTATION GUARD (CRITICAL):\n"

                f"  * Keep tone natural, relaxed, and authentic. Do NOT turn casual hangouts or dates into a debate club, battle of words, or psychological trial of composure!\n"

                f"  * In social dialogues, `INT` choices represent witty perspectives, insightful opinions, or shared interests (NOT 'analyzing motives/patterns for weaknesses').\n"

                f"  * In social dialogues, `PER` choices represent attentive listening, empathy, or noticing their comfort/smile (NOT 'reading micro-expressions for tells or deceit').\n"

                f"  * In social dialogues, `CHA` choices represent warmth, charm, humor, or genuine personal sharing (NOT 'negotiating contractual terms').\n"
                f"{ring2_peer_section}"
                f"{_dynamic_ledger_section}"
                f"{_stall_note}"

                f"{multi_partner_note}"
                f"{recruitment_prompt}"
                f"{contact_exchange_prompt}"
                f"- `relationship_updates`: For eligible peer characters ({partner_str}), report affinity reactions and newly revealed traits/preferences. Base affinity is +1 on check success (+2 crit), -1 on check failure (-2 crit), 0 on neutral ambient talk. Add +1 to +3 for actions resonating with their traits, preferences, or turn-ons; favorite gifts scale by rarity (+3 common to +7 relic); deduct -1 to -4 for triggering dislikes, turn-offs, prying into boundaries, or failed intimate advances (disliked gifts -3 to -5). (In high school scenarios, faculty, parents, and store clerks do not receive relationship updates).\n"

                f"- STRICTLY FORBIDDEN WHILE IN DIALOGUE: Do NOT generate greeting or conversation-initiation choices (e.g. 'Greet {partner_str}', 'Speak with {partner_str}', 'Approach {partner_str}', 'Talk to {partner_str}'). You are ALREADY talking face-to-face in active dialogue! Every choice must be a specific reply, stance, or inquiry reacting to what {partner_str} just said.\n"

                f"- STRICTLY FORBIDDEN WHILE IN DIALOGUE: Do NOT generate travel/movement choices to leave the room or interactions with unrelated NPCs outside this conversation.\n\n"

            )

    else:

        # Check if the player is traveling away from the current primary location / zone

        is_traveling_away = False

        traveling_comp_names = set()

        left_behind_patron_names = set()

        if not is_in_combat(session):

            for a in actions:

                a_dest = extract_movement_destination(a.get("label", ""), session["id"], current_zone=get_zone_location_name(session.get("current_location", "")), scen_key=scen_key)

                if a_dest:

                    d_z, d_p = a_dest

                    c_loc = session.get("current_location", "")

                    o_p = get_primary_location_name(c_loc)

                    o_z = get_zone_location_name(c_loc)

                    if (d_p and o_p and d_p.lower() != o_p.lower()) or (d_z and o_z and d_z.lower() != o_z.lower()):

                        is_traveling_away = True

                        t_comps, l_patrons = game_engine.classify_scene_npcs(session, actions, old_primary=o_p, dest_primary=d_p)

                        for tc in t_comps:

                            if tc.get("name"):

                                traveling_comp_names.add(str(tc["name"]).strip().lower())

                        for lp in l_patrons:

                            if lp.get("name"):

                                left_behind_patron_names.add(str(lp["name"]).strip().lower())

                        break



        active_room_npcs = []

        for n in (session.get("pre_turn_stage_npcs") or session.get("current_npcs") or []):

            if not n:

                continue

            if isinstance(n, dict) and any(s in str(n.get("status_effects", "")).lower() for s in ["unconscious", "fallen", "dead", "defeated"]):

                continue

            n_name = game_engine._get_npc_name(n)

            if not n_name or n_name.lower() == "none":

                continue

            n_low = n_name.lower()

            if is_traveling_away:

                # When moving away, patrons stay behind; only companions travel with the party

                if n_low in left_behind_patron_names or (traveling_comp_names and n_low not in traveling_comp_names) or not traveling_comp_names:

                    continue

            active_room_npcs.append(n_name)



        if active_room_npcs:

            npc_str = ", ".join(active_room_npcs)

            dialogue_prompt_block = (

                f"OPEN ROOM / HUB EXPLORATION MODE (Active Characters Present: {npc_str}):\n"

                f"- The party is exploring the open room / hub (NOT locked in a conversation).\n"

                f"- `next_choices` MUST include balanced options to interact with or speak to the distinct characters present ({npc_str}), alongside room investigation, resting, or travel.\n"

                f"- Basic dialogue initiation choices with present NPCs MUST be Free Actions (stat: NONE, requirement: 0, e.g. 'Speak with {active_room_npcs[0]}').\n"

                f"- Do NOT generate multiple redundant travel choices to the same destination; keep travel to 1-2 distinct options so NPC interactions remain accessible.\n\n"

            )



    if new_partners and partner_protocols:
        from mechanics.social.factions.hierarchy import build_dialogue_hierarchy_directive
        _hier_dir = build_dialogue_hierarchy_directive(
            partner_protocols,
            language=session_lang,
            narrative_style=str(session.get("narrative_style") or ""),
        )
        if _hier_dir:
            dialogue_prompt_block += f"\n{_hier_dir}\n"

    if new_partners:
        from mechanics.characters.rosters.origin_mode import resolve_player_age_profile as _dlg_resolve_pl_age
        from mechanics.characters.rosters.roster_tags import (
            _extract_agent_tier_int as _dlg_extract_tier,
            _is_anomalous_high_scenario as _dlg_is_ahs,
            derive_age_group as _dlg_derive_age,
            format_dialogue_register_directive as _dlg_fmt_reg,
            get_dialogue_register as _dlg_get_reg,
            is_school_scenario as _dlg_is_school,
            normalize_age_group as _dlg_norm_age,
        )

        if _dlg_is_school(scen_key):
            try:
                _pl_age_group = str(_dlg_resolve_pl_age(session, lead_char).get("age_group") or "")
                _pl_traits = (
                    (lead_char.get("traits") or lead_char.get("personality_traits") or [])
                    if isinstance(lead_char, dict)
                    else []
                )
                _is_ahs = _dlg_is_ahs(scen_key)
                _reg_targets = list(partner_register_contexts)
                if not _reg_targets:
                    _sess_curr_npcs = session.get("current_npcs") or [] if isinstance(session, dict) else []
                    _reg_targets = [
                        {
                            "partner_name": _dp_x,
                            "merged": next(
                                (
                                    dict(n)
                                    for n in _sess_curr_npcs
                                    if isinstance(n, dict) and str(n.get("name") or "").strip().lower() == str(_dp_x or "").strip().lower()
                                ),
                                {"name": _dp_x},
                            ),
                            "contact": {},
                            "protocol": None,
                        }
                        for _dp_x in new_partners
                        if _dp_x
                    ]
                _reg_dirs_seen: set[str] = set()
                for _rc in _reg_targets:
                    try:
                        _p_name = str(_rc.get("partner_name") or "").strip()
                        if not _p_name:
                            continue
                        _proto_r = _rc.get("protocol")
                        _proto_mode = str(getattr(_proto_r, "mode", "") or "")
                        if _proto_mode in ("hostile_none", "incognito_suppressed"):
                            continue
                        _m_ent = _rc.get("merged") if isinstance(_rc.get("merged"), dict) else {}
                        _c_ent = _rc.get("contact") if isinstance(_rc.get("contact"), dict) else {}
                        _m_bi = _m_ent.get("basic_info") if isinstance(_m_ent.get("basic_info"), dict) else {}
                        _c_bi = _c_ent.get("basic_info") if isinstance(_c_ent.get("basic_info"), dict) else {}

                        _npc_role = str(_m_ent.get("role") or _m_bi.get("role") or _c_bi.get("role") or "").strip()
                        _npc_grade = str(_m_ent.get("grade") or _m_bi.get("grade") or _c_bi.get("grade") or "").strip()
                        _npc_age = (
                            _dlg_norm_age(_m_ent.get("age_group") or _m_bi.get("age_group") or _c_bi.get("age_group"))
                            or _dlg_derive_age(
                                grade=_npc_grade,
                                role=_npc_role,
                                social_role_type=str(_m_ent.get("social_role_type") or _m_bi.get("social_role_type") or _c_bi.get("social_role_type") or ""),
                                scen_key=scen_key,
                                is_family=bool(_m_ent.get("is_adult_family") or _c_ent.get("household_role") in ("father", "mother", "guardian")),
                            )
                        )
                        _npc_traits = _c_ent.get("unlocked_traits") or _m_ent.get("traits") or _m_ent.get("unlocked_traits") or []
                        _raw_aff = _c_ent.get("relationship_score") if _c_ent.get("relationship_score") is not None else _m_ent.get("relationship_score")
                        try:
                            _npc_aff = int(float(_raw_aff)) if _raw_aff not in (None, "") else 0
                        except (TypeError, ValueError):
                            _npc_aff = 0
                        _npc_track = str(_c_ent.get("track") or _m_ent.get("track") or "platonic").strip().lower()
                        _npc_tier_val = _m_ent.get("agent_tier") or _m_bi.get("agent_tier") or _c_bi.get("agent_tier")
                        _npc_is_agent = bool(
                            _m_ent.get("is_special_agent")
                            or _m_bi.get("is_special_agent")
                            or _c_bi.get("is_special_agent")
                            or _m_ent.get("anomalous_npc_tag") == "special_agent"
                            or _m_bi.get("anomalous_npc_tag") == "special_agent"
                            or _c_bi.get("anomalous_npc_tag") == "special_agent"
                            or str(_m_ent.get("social_role_type") or _m_bi.get("social_role_type") or _c_bi.get("social_role_type") or "").strip().lower() == "special_agent"
                            or _dlg_extract_tier(_npc_tier_val, _npc_grade.lower()) > 0
                        )
                        _is_sa_pair = bool(_is_ahs and _npc_is_agent)
                        _reg = _dlg_get_reg(
                            _pl_age_group,
                            _npc_age,
                            scen_key=scen_key,
                            is_special_agent_pair=_is_sa_pair,
                            affinity=_npc_aff,
                            track=_npc_track,
                            speaker_traits=_pl_traits,
                            listener_traits=_npc_traits,
                        )
                        if _proto_mode in ("relaxed_private", "family_exempt") and _reg in ("formal", "instructive"):
                            continue
                        if bool(getattr(_proto_r, "suppress_casual_banter", False)) and _reg == "casual" and not _is_sa_pair:
                            continue
                        _reg_dir = _dlg_fmt_reg(
                            speaker_name=pl_name,
                            listener_name=_p_name,
                            register=_reg,
                            listener_role=_npc_role,
                            language=session_lang,
                            speaker_traits=_pl_traits,
                            listener_traits=_npc_traits,
                            scen_key=scen_key,
                            is_special_agent_pair=_is_sa_pair,
                            affinity=_npc_aff,
                            track=_npc_track,
                        )
                        if _reg_dir and _reg_dir not in _reg_dirs_seen:
                            _reg_dirs_seen.add(_reg_dir)
                            dialogue_prompt_block += f"\n{_reg_dir}\n"
                    except (NameError, UnboundLocalError, ImportError):
                        raise
                    except Exception:
                        continue
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                pass

    return dialogue_prompt_block

