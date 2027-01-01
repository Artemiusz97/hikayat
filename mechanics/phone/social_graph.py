from __future__ import annotations
"""
Social graph connections, profile lookup, friend request resolution, and peer discovery for Hikayat.
"""
import json
import random
import re
import sqlite3
import db
from mechanics.system import skill_check


def _safe_get_contacts(session_id: int, character_id: int = 0, resolve_relations: bool = False) -> list[dict]:
    """Retrieves contacts, falling back gracefully if db.get_contacts is mocked without resolve_relations."""
    try:
        return db.get_contacts(session_id, character_id=character_id, resolve_relations=resolve_relations) or []
    except TypeError:
        return db.get_contacts(session_id, character_id=character_id) or []


def _parse_contact_binfo(contact: dict | None) -> dict:
    if not isinstance(contact, dict):
        return {}
    raw = contact.get("basic_info")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


def _collect_unmet_zone_pool_keys(rows: list[dict] | None) -> set[str]:
    """Collect normalized names, npc_ids, and person keys for unmet `zone_pool` rows."""
    hidden: set[str] = set()
    for wr in (rows or []):
        if not _is_hidden_unmet_zone_pool(wr):
            continue
        w_name = str(wr.get("name") or "").strip()
        w_id = str(wr.get("npc_id") or "").strip().lower()
        w_pk = str(wr.get("person_key") or "").strip().lower()
        if w_name:
            hidden.add(w_name.lower())
            hidden.add(re.sub(r"[^a-z0-9]+", "_", w_name.lower()).strip("_"))
        if w_id:
            hidden.add(w_id)
        if w_pk:
            hidden.add(w_pk)
    return hidden


def _is_hidden_unmet_zone_pool(row: dict | None) -> bool:
    """True for `zone_pool` residents who have not yet been met in person."""
    if not isinstance(row, dict):
        return False
    return (
        str(row.get("origin") or "").strip().lower() == "zone_pool"
        and not bool(row.get("met_in_person"))
    )


def _is_blocked_or_deceased_contact(contact: dict | None) -> bool:
    if not isinstance(contact, dict):
        return False
    from mechanics.social.relationships.relationships_engine import is_contact_blocked
    b_info = _parse_contact_binfo(contact)
    return bool(is_contact_blocked(contact) or contact.get("deceased") or b_info.get("deceased"))


def _is_peerpulse_or_dm_connected(
    contact: dict | None,
    party_names: set[str] | None = None,
    *,
    scenario: str = "",
) -> bool:
    """
    True when a contact is connected for Step-3 DMs/PeerPulse (can_player_dm_contact)
    or holds explicit DM/PeerPulse provenance. Step-2 promoted contacts without
    contact info remain False so PeerPulse stays available.
    """
    if not isinstance(contact, dict) or _is_blocked_or_deceased_contact(contact):
        return False
    from mechanics.social.relationships.relationships_engine import can_player_dm_contact
    b_info = _parse_contact_binfo(contact)
    eff_scen = str(scenario or contact.get("scenario") or b_info.get("scenario") or "")
    if can_player_dm_contact(contact, party_names, scenario=eff_scen):
        return True
    return bool(
        int(contact.get("relationship_score", 0) or 0) >= 100
        or b_info.get("added_via_peerpulse")
        or b_info.get("exchanged_contact")
        or b_info.get("unlocked_via_friendship")
        or b_info.get("has_contact_info") is True
    )


def get_mutual_friends_and_ties(session_id: int, user_id: int, target_dict: dict) -> dict:
    """Calculates mutual contacts, shared clubs, and sibling connections with a target NPC."""
    char = (db.get_character(user_id, session_id=session_id) if session_id else None) or db.get_character(user_id)
    contacts = _safe_get_contacts(session_id, character_id=char.get("id", 0), resolve_relations=False) if char else []
    contact_names = {c.get("name", "").strip().lower(): c for c in contacts}

    sib_name = str(target_dict.get("sibling_name", "")).strip()
    is_sibling_friend = bool(sib_name and sib_name.lower() in contact_names)

    target_club = str(target_dict.get("club", "")).strip()
    shared_club_friends = []
    if target_club and target_club.lower() != "none":
        for c in contacts:
            b = c.get("basic_info", {})
            c_club = str(b.get("club", "")).strip()
            c_desc = str(b.get("description", ""))
            if (c_club and c_club.lower() == target_club.lower()) or (target_club.lower() in c_desc.lower()):
                shared_club_friends.append(c["name"])

    mutuals = []
    if is_sibling_friend:
        mutuals.append(sib_name)
    for cf in shared_club_friends:
        if cf not in mutuals:
            mutuals.append(cf)

    # Query normalized social graph for true mutual friends
    try:
        import mechanics.social.relationships.relationship_graph as rg
        if char:
            p_key = rg.player_person_key(char.get("id", 0))
            t_key = rg.canonical_person_key(target_dict.get("name", ""))
            graph_mutuals = rg.get_mutual_friends(session_id, p_key, t_key)
            hidden_zone_pool_keys: set[str] = set()
            skip_graph_mutuals = False
            if graph_mutuals:
                try:
                    wr_rows = db.get_world_roster(session_id, include_legacy_rosters=False) or []
                    hidden_zone_pool_keys = _collect_unmet_zone_pool_keys(wr_rows)
                    for wr in wr_rows:
                        if not _is_hidden_unmet_zone_pool(wr):
                            continue
                        w_name = str(wr.get("name") or "").strip()
                        if w_name:
                            hidden_zone_pool_keys.add(rg.canonical_person_key(w_name))
                except (sqlite3.Error, RuntimeError, ValueError, TypeError, LookupError, AttributeError):
                    # Fail closed so transient DB errors never leak unmet zone_pool NPCs.
                    skip_graph_mutuals = True
            if not skip_graph_mutuals:
                for gm in graph_mutuals:
                    gm_name = gm.get("name")
                    gm_pk = str(gm.get("person_key") or "").strip().lower()
                    gm_nid = str(gm.get("npc_id") or "").strip().lower()
                    if hidden_zone_pool_keys and (
                        gm_pk in hidden_zone_pool_keys
                        or gm_nid in hidden_zone_pool_keys
                        or (gm_name and str(gm_name).strip().lower() in hidden_zone_pool_keys)
                        or (gm_name and rg.canonical_person_key(str(gm_name)) in hidden_zone_pool_keys)
                    ):
                        continue
                    if gm_name and gm_name not in mutuals:
                        mutuals.append(gm_name)
    except (sqlite3.Error, RuntimeError, ValueError, TypeError, LookupError, AttributeError):
        pass

    return {
        "is_sibling_friend": is_sibling_friend,
        "sibling_name": sib_name,
        "shared_club": target_club if target_club.lower() != "none" else "",
        "shared_club_friends": shared_club_friends,
        "mutual_friends": mutuals
    }


def _is_adult_world_row(row: dict, scen_key: str) -> bool:
    """Return True if a roster row represents an adult (not a teen/student or campus_seed student)."""
    if not isinstance(row, dict):
        return False
    from mechanics.characters.rosters.roster_tags import (
        derive_age_group,
        is_adult_age_group,
        is_child_age_group,
        is_student_age_group,
        normalize_age_group,
    )

    bi = row.get("basic_info") if isinstance(row.get("basic_info"), dict) else {}
    grade_val = str(row.get("grade") or bi.get("grade") or "").strip()
    role_val = str(row.get("role") or bi.get("role") or "").strip()
    srt_val = str(row.get("social_role_type") or bi.get("social_role_type") or "").strip()
    grade_low = grade_val.lower()
    role_low = role_val.lower()

    if grade_low in ("freshman", "sophomore", "junior", "senior", "youth peer", "student", "class 2-b", "class 1-a"):
        return False
    if any(tok in grade_low for tok in ("grade 9", "grade 10", "grade 11", "grade 12", "class ")):
        return False
    if "student" in role_low and "former student" not in role_low:
        return False
    explicit_age = normalize_age_group(row.get("age_group") or bi.get("age_group"))
    if explicit_age:
        if is_student_age_group(explicit_age) or is_child_age_group(explicit_age):
            return False
        if is_adult_age_group(explicit_age) and str(row.get("origin") or "").lower() != "campus_seed":
            return True
    derived_age = derive_age_group(grade=grade_val, role=role_val, social_role_type=srt_val, scen_key=scen_key)
    if is_student_age_group(derived_age) or is_child_age_group(derived_age):
        # Unknown/neutral adult citizens in anomalous scenarios sometimes lack explicit grade; check role/origin carefully
        if str(row.get("origin") or "").lower() == "campus_seed" or derived_age == "child":
            return False
        if not grade_low and role_low and not any(tok in role_low for tok in ("teen", "student", "high school", "pupil", "delinquent")):
            return True
        return False
    return is_adult_age_group(derived_age)


def _is_adult_profile(profile: dict | None, scen_key: str) -> bool:
    """Return True when a looked-up social profile belongs to an adult contact candidate."""
    if not isinstance(profile, dict):
        return False
    raw = profile.get("raw_record") if isinstance(profile.get("raw_record"), dict) else profile
    return _is_adult_world_row(raw, scen_key)


def lookup_social_profile(session_id: int, user_id: int, query_name: str) -> dict | None:
    """Looks up a character's faux social media profile across world roster, directory, contacts, and lorebook."""
    if not query_name or not session_id:
        return None
    session = db.get_session(session_id)
    scen_key = session.get("scenario", "fantasy") if session else "fantasy"
    char = db.get_character(user_id, session_id=session_id) or db.get_character(user_id)
    q = str(query_name).strip().lower().replace("@", "")

    from mechanics.characters.rosters.origin_mode import resolve_player_age_profile
    is_student = bool(resolve_player_age_profile(session, char).get("is_student"))

    target_rec = None
    # 1a. World roster lookup (for adult/city NPCs across scenarios)
    raw_world_roster = db.get_world_roster(session_id, include_legacy_rosters=False) or []
    hidden_zp_keys = _collect_unmet_zone_pool_keys(raw_world_roster)
    if hidden_zp_keys and q in hidden_zp_keys:
        return None
    world_roster = [
        wr
        for wr in raw_world_roster
        if not _is_hidden_unmet_zone_pool(wr)
    ]
    for wr in world_roster:
        r_name = str(wr.get("name", "")).lower()
        r_id = str(wr.get("npc_id") or wr.get("person_key") or "").lower()
        if q == r_name or (r_id and q == r_id):
            target_rec = {
                "session_id": session_id,
                "name": wr.get("name"),
                "npc_id": wr.get("npc_id") or str(wr.get("name", "")).lower().replace(" ", "_"),
                "role": wr.get("role") or "Local Resident",
                "grade": wr.get("grade") or "Adult",
                "age_group": wr.get("age_group") or (wr.get("basic_info") or {}).get("age_group") or "",
                "club": wr.get("club") or "",
                "clique": wr.get("clique") or "",
                "primary_facility": wr.get("workplace_node_id") or wr.get("hangout_node_id") or wr.get("home_node_id") or "",
                "sibling_name": "",
                "social_role_type": wr.get("social_role_type") or "",
                "origin": wr.get("origin") or "",
                "personality_summary": wr.get("personality_summary") or wr.get("description") or "",
                "is_hydrated": 1,
            }
            break
    if not target_rec:
        for wr in world_roster:
            r_name = str(wr.get("name", "")).lower()
            r_id = str(wr.get("npc_id") or wr.get("person_key") or "").lower()
            if q in r_name or (r_id and q in r_id):
                target_rec = {
                    "session_id": session_id,
                    "name": wr.get("name"),
                    "npc_id": wr.get("npc_id") or str(wr.get("name", "")).lower().replace(" ", "_"),
                    "role": wr.get("role") or "Local Resident",
                    "grade": wr.get("grade") or "Adult",
                    "age_group": wr.get("age_group") or (wr.get("basic_info") or {}).get("age_group") or "",
                    "club": wr.get("club") or "",
                    "clique": wr.get("clique") or "",
                    "primary_facility": wr.get("workplace_node_id") or wr.get("hangout_node_id") or wr.get("home_node_id") or "",
                    "sibling_name": "",
                    "social_role_type": wr.get("social_role_type") or "",
                    "origin": wr.get("origin") or "",
                    "personality_summary": wr.get("personality_summary") or wr.get("description") or "",
                    "is_hydrated": 1,
                }
                break

    # 1b. School directory lookup (full match for all if met by exact name; substring for students)
    if not target_rec:
        roster = db.get_school_roster(session_id) or []
        for r in roster:
            r_name = str(r.get("name", "")).lower()
            r_id = str(r.get("npc_id", "")).lower()
            if q == r_name or q == r_id:
                target_rec = dict(r)
                break
        if not target_rec and is_student:
            for r in roster:
                r_name = str(r.get("name", "")).lower()
                r_id = str(r.get("npc_id", "")).lower()
                if q in r_name or q in r_id:
                    target_rec = dict(r)
                    break

    # 2. Existing contacts lookup
    if not target_rec:
        contacts = _safe_get_contacts(session_id, character_id=char.get("id", 0), resolve_relations=False) if char else []
        for c in contacts:
            c_name = str(c.get("name", "")).lower()
            c_id = str(c.get("npc_id", "")).lower()
            if q == c_name or q in c_name or q == c_id:
                b = c.get("basic_info", {})
                target_rec = {
                    "session_id": session_id,
                    "name": c["name"],
                    "npc_id": c["npc_id"],
                    "role": b.get("role", "Contact"),
                    "grade": b.get("grade", "Student"),
                    "club": b.get("club", ""),
                    "clique": b.get("clique", ""),
                    "primary_facility": b.get("location", ""),
                    "sibling_name": b.get("sibling_name", ""),
                    "personality_summary": b.get("description", ""),
                    "is_hydrated": 1
                }
                break

    # 3. Current NPCs lookup
    if not target_rec and session:
        for n in (session.get("current_npcs") or []):
            if isinstance(n, dict):
                n_name = str(n.get("name", "")).lower()
                if q == n_name or q in n_name:
                    target_rec = {
                        "session_id": session_id,
                        "name": n.get("name"),
                        "npc_id": str(n.get("name", "")).lower().replace(" ", "_"),
                        "role": n.get("role", "Local Resident"),
                        "grade": "Contemporary",
                        "club": "",
                        "clique": "",
                        "primary_facility": session.get("current_location", ""),
                        "sibling_name": "",
                        "personality_summary": n.get("description", ""),
                        "is_hydrated": 0
                    }
                    break

    # 4. Lorebook lookup
    if not target_rec:
        lore = db.get_lorebook_entity(session_id, query_name)
        if lore:
            target_rec = {
                "session_id": session_id,
                "name": lore["name"],
                "npc_id": lore["name"].lower().replace(" ", "_"),
                "role": lore.get("motivation") or "Resident",
                "grade": "Contemporary",
                "club": "",
                "clique": "",
                "primary_facility": "",
                "sibling_name": "",
                "personality_summary": lore.get("description", ""),
                "is_hydrated": 0
            }

    # 5. Sibling Web & Family Tree lookup from existing contacts
    if not target_rec:
        from mechanics.characters.rosters.school_roster import generate_sibling_student_peer
        all_contacts = db.get_contacts(session_id)
        for c in all_contacts:
            c_name = c.get("name", "")
            b = c.get("basic_info", {})
            sib_name = b.get("sibling_name") or ""
            # Check basic_info sibling_name
            if sib_name:
                sib_clean = sib_name.strip()
                if q == sib_clean.lower() or q in sib_clean.lower() or sib_clean.lower() in q:
                    target_rec = generate_sibling_student_peer(session_id, sib_clean, known_contact=c, scen_key=scen_key)
                    db.save_school_roster(session_id, [target_rec])
                    break

            # Check family relations tree
            relations = c.get("relations") or {}
            family = relations.get("family", [])
            for fam in family:
                fam_name = fam.get("name") or f"{fam.get('first_name', '')} {fam.get('surname', '')}".strip()
                fam_first = fam.get("first_name", "")
                relation_type = fam.get("relation", "")
                if not fam_name:
                    continue
                if q == fam_name.lower() or q in fam_name.lower() or fam_name.lower() in q or (fam_first and q == fam_first.lower()):
                    is_student_relative = any(k in relation_type.lower() for k in ("sister", "brother", "sibling", "twin", "cousin")) or fam.get("occupation", "").lower() in ("student", "high school student", "")
                    if is_student_relative:
                        target_rec = generate_sibling_student_peer(session_id, fam_name, known_contact=c, scen_key=scen_key)
                        db.save_school_roster(session_id, [target_rec])
                        break
            if target_rec:
                break

    if not target_rec:
        return None

    # Block unmet zone_pool patrons even when matched via current_npcs / history / lorebook fallthroughs.
    if hidden_zp_keys:
        rec_name_low = str(target_rec.get("name") or "").strip().lower()
        rec_name_slug = re.sub(r"[^a-z0-9]+", "_", rec_name_low).strip("_")
        rec_id_low = str(target_rec.get("npc_id") or "").strip().lower()
        if rec_name_low in hidden_zp_keys or rec_name_slug in hidden_zp_keys or rec_id_low in hidden_zp_keys:
            return None

    name = target_rec["name"]
    role = target_rec.get("role", "Student")
    desc = target_rec.get("personality_summary", "")

    # Check eligibility (all named sapient NPCs are eligible as Contacts; anomalies & generic roles stay excluded)
    from mechanics.social.relationships import relationships_engine as relationships
    grade_val = target_rec.get("grade", "")
    is_eligible = relationships.is_contact_eligible(
        target_rec,
        role=role,
        description=desc,
        scenario=scen_key,
        session_id=session_id,
        grade=grade_val,
    )

    contact_npc_id = str(target_rec.get("npc_id") or name).strip().lower().replace(" ", "_").replace(".", "")
    existing_contact = (
        (
            db.get_contact(session_id, contact_npc_id, character_id=char.get("id", 0))
            or db.get_contact(session_id, name, character_id=char.get("id", 0))
        )
        if char
        else None
    )

    # Gate PeerPulse "already connected" on Step-3 DM/PeerPulse readiness, never Step-2 affinity promotion alone.
    party_npcs = db.get_session_party_npcs(session_id)
    party_names = {str(p.get("name", "")).strip().lower() for p in (party_npcs or []) if isinstance(p, dict)}
    is_blocked_or_dead = _is_blocked_or_deceased_contact(existing_contact)
    is_connected = bool(
        existing_contact
        and not is_blocked_or_dead
        and _is_peerpulse_or_dm_connected(existing_contact, party_names, scenario=scen_key)
    )

    # Check cooldown (keyed strictly by npc_id or exact canonical full name to prevent shared-surname / honorific collisions)
    state = db.get_phone_social_state(session_id) or {}
    cds = state.get("friend_request_cooldowns", {})
    clean_full = name.lower().strip()
    entry = cds.get(contact_npc_id) or cds.get(clean_full)

    s_row = db.get_session(session_id) if session_id else None
    curr_day = int((session.get("current_day") if session else None) or (s_row.get("current_day") if s_row else 1) or 1)
    turn_count = max(
        int((session or {}).get("turn_count") or 0),
        int((s_row or {}).get("turn_count") or 0),
        len((session or {}).get("history") or []),
    )

    on_cooldown = False
    turns_left = 0
    if entry:
        if isinstance(entry, dict):
            until_day = entry.get("until_day")
            if until_day is not None:
                on_cooldown = curr_day < int(until_day)
            else:
                on_cooldown = turn_count < entry.get("expire_turn", 0)
            turns_left = 5 if on_cooldown else 0
        elif isinstance(entry, (int, float)):
            turns_left = max(0, int(entry) - turn_count)
            on_cooldown = turns_left > 0

    ties = get_mutual_friends_and_ties(session_id, user_id, target_rec)

    from content import namegen
    first_h, last_h = namegen.extract_first_and_last_name(name)
    raw_handle_core = f"{first_h}_{last_h}" if (first_h and last_h) else (first_h or last_h or name)
    slug_core = re.sub(r"[^a-z0-9_]", "", raw_handle_core.lower().replace(" ", "_").replace("-", "_"))
    slug_core = re.sub(r"_+", "_", slug_core).strip("_")[:16]
    clean_handle = "@" + (slug_core or "student")
    if "president" in role.lower():
        clean_handle += "_sc"
    elif "captain" in role.lower():
        clean_handle += "_lead"
    elif "delinquent" in role.lower() or "rebel" in role.lower():
        clean_handle += "_x"

    return {
        "raw_record": target_rec,
        "name": name,
        "handle": clean_handle,
        "role": role,
        "grade": target_rec.get("grade", "Student"),
        "club": target_rec.get("club") or "None",
        "clique": target_rec.get("clique") or "General",
        "facility": target_rec.get("primary_facility") or "Campus Area",
        "personality": desc,
        "is_eligible": is_eligible,
        "is_faculty": not is_eligible,
        "is_already_contact": bool(is_connected),
        "can_dm": bool(is_connected),
        "is_blocked_or_deceased": bool(is_blocked_or_dead),
        "cooldown_turns_left": turns_left,
        "on_cooldown": on_cooldown,
        "npc_id": contact_npc_id,
        "mutual_friends": ties["mutual_friends"],
        "is_sibling_friend": ties["is_sibling_friend"],
        "sibling_name": ties["sibling_name"],
        "shared_club": ties["shared_club"]
    }


def resolve_social_friend_request(session: dict, user_id: int, profile: dict) -> dict:
    """Resolves sending a friend request with dynamic skill check modifiers."""
    session_id = session["id"]
    char = (db.get_character(user_id, session_id=session_id) if session_id else None) or db.get_character(user_id)
    npc_id = profile["npc_id"]
    name = profile["name"]

    if profile.get("is_faculty") or not profile.get("is_eligible"):
        return {
            "accepted": False,
            "error": "restricted",
            "message": "🔒 **Account Restricted:** Faculty, staff, and adult town accounts cannot be added to student friend circles under Academy digital policy."
        }

    existing_live = (
        (
            db.get_contact(session_id, npc_id, character_id=char.get("id", 0))
            or db.get_contact(session_id, name, character_id=char.get("id", 0))
        )
        if char
        else None
    )
    if profile.get("is_blocked_or_deceased") or (existing_live and _is_blocked_or_deceased_contact(existing_live)):
        return {
            "accepted": False,
            "error": "blocked_or_deceased",
            "message": f"🔒 **Unavailable:** {name} cannot receive friend requests right now.",
        }

    party_npcs = db.get_session_party_npcs(session_id) or []
    party_names = {str(p.get("name", "")).strip().lower() for p in party_npcs if isinstance(p, dict)}
    scen_k = str((session or {}).get("scenario") or "")
    live_connected = bool(
        existing_live
        and _is_peerpulse_or_dm_connected(existing_live, party_names, scenario=scen_k)
    )
    prof_connected = bool(profile.get("is_already_contact") and profile.get("can_dm", True))
    if live_connected or prof_connected:
        return {
            "accepted": True,
            "already_friend": True,
            "message": f"👥 **{name}** is already in your Contacts!"
        }

    # Check cooldown (keyed strictly by npc_id or exact canonical full name)
    state = db.get_phone_social_state(session_id) or {}
    cds = state.setdefault("friend_request_cooldowns", {})
    entry = cds.get(npc_id) or cds.get(name.lower().strip())

    s_row = db.get_session(session_id) if session_id else None
    curr_day = int((session.get("current_day") if session else None) or (s_row.get("current_day") if s_row else 1) or 1)
    turn_count = max(
        int((session or {}).get("turn_count") or 0),
        int((s_row or {}).get("turn_count") or 0),
        len((session or {}).get("history") or []),
    )

    on_cooldown = False
    if entry:
        if isinstance(entry, dict):
            until_day = entry.get("until_day")
            if until_day is not None:
                on_cooldown = curr_day < int(until_day)
            else:
                on_cooldown = turn_count < entry.get("expire_turn", 0)
        elif isinstance(entry, (int, float)):
            on_cooldown = turn_count < int(entry)

    if on_cooldown or profile.get("cooldown_turns_left", 0) > 0:
        return {
            "accepted": False,
            "on_cooldown": True,
            "turns_left": profile.get("cooldown_turns_left", 5),
            "message": f"⏳ **Recent Request Pending/Declined:** {name} hasn't responded. You can try sending another request tomorrow."
        }

    # Dynamic Modifier Calculation (effective CHA/LUK + social check edges)
    from mechanics.attributes import evaluate_attribute_passives
    from mechanics.combat.attributes import compute_effective_special_modifiers

    _fr_eq_map = db.get_equipment(user_id, char=char, session_id=session_id) or {} if char else {}
    _fr_eq_items = [dict(v) for v in _fr_eq_map.values() if isinstance(v, dict)]
    _fr_spec = compute_effective_special_modifiers(char or {}, _fr_eq_items)
    _fr_eff = _fr_spec.get("effective") or {}
    _fr_base = (char or {}).get("_base_stats") if isinstance((char or {}).get("_base_stats"), dict) else (_fr_spec.get("base") or {})
    _fr_passives = evaluate_attribute_passives(_fr_eff, _fr_base, actor_role="player", is_non_combat=True)
    _fr_edges = _fr_passives.get("check_edges") or {}
    _fr_nc = _fr_passives.get("non_combat_mods") or {}
    cha_val = max(1, int(_fr_eff.get("CHA", (char or {}).get("cha", 1)) or 1)) + max(
        int(_fr_edges.get("social", 0) or 0),
        int(_fr_edges.get("charm", 0) or 0),
    )
    bonus = 0
    mod_reasons = []

    if profile.get("is_sibling_friend"):
        bonus += 4
        mod_reasons.append(f"+4 (Friend of Sibling {profile.get('sibling_name')})")

    if profile.get("shared_club") and profile.get("shared_club") != "None":
        bonus += 2
        mod_reasons.append(f"+2 (Shared Club: {profile['shared_club']})")

    mutual_count = len(profile.get("mutual_friends", []))
    if mutual_count > 0:
        mut_bonus = min(4, mutual_count * 2)
        bonus += mut_bonus
        mod_reasons.append(f"+{mut_bonus} ({mutual_count} Mutual Friend{'s' if mutual_count > 1 else ''})")

    if bonus == 0:
        bonus -= 2
        mod_reasons.append("-2 (Total Stranger)")

    # Opposed NPC defending stat baseline (recalibrated from legacy DC 11 -> opposed defending stat, fallback 6)
    from mechanics.attributes import compute_opposed_edge_hint, compute_opposed_social_target

    opp_stats: dict = {"CHA": 6, "PER": 6}
    if session_id:
        try:
            tgt_rec = profile.get("raw_record") or profile
            intr_prof = db.resolve_npc_intrinsic_profile(
                session_id,
                tgt_rec if isinstance(tgt_rec, dict) else name,
                scenario=str((session or {}).get("scenario") or "fantasy"),
                persist=False,
            )
            if isinstance(intr_prof, dict) and isinstance(intr_prof.get("stats"), dict) and intr_prof["stats"]:
                opp_stats = dict(intr_prof["stats"])
        except Exception:
            opp_stats = {"CHA": 6, "PER": 6}

    opp_res = compute_opposed_social_target(
        "friendly",
        opp_stats,
        approach_stat="CHA",
        raw_social_mod=-bonus,
    )
    effective_dc = int(opp_res["effective_target"])
    luk_val = max(1, int(_fr_eff.get("LUK", (char or {}).get("luk", 1)) or 1))
    check_res = skill_check.resolve_check(
        cha_val,
        effective_dc,
        luck=luk_val,
        zero_crit_fail_at_50=bool(_fr_nc.get("zero_crit_fail_at_50_pct_odds")),
        crit_fail_soften_chance=float(_fr_nc.get("non_combat_crit_fail_soften", 0.0) or 0.0),
    )
    check = {
        "stat": "CHA",
        "requirement": effective_dc,
        "chance": check_res.chance,
        "tier": check_res.tier,
        "tier_label": check_res.tier_label,
        "succeeded": check_res.succeeded,
        "edge_hint": compute_opposed_edge_hint(cha_val, effective_dc),
    }

    state = db.get_phone_social_state(session_id) or {}
    cds = state.setdefault("friend_request_cooldowns", {})

    if check["succeeded"]:
        # Hydrate contact and unlock in smartphone
        scen_key = session.get("scenario", "fantasy")
        eff_char_id = char.get("id", 0) if char else 0
        eff_turn_1b = max(1, int(turn_count or 0) + 1)
        wr_row = (
            db.get_world_roster_npc(session_id, npc_id, include_legacy_rosters=True)
            or db.get_world_roster_npc(session_id, name, include_legacy_rosters=True)
        )
        if "school" in scen_key or "high_school" in scen_key:
            from mechanics.characters.rosters.school_roster import hydrate_school_character
            hydrate_school_character(session_id, profile.get("raw_record") or profile)
            if wr_row:
                db.promote_world_roster_to_contact(
                    session_id,
                    eff_char_id,
                    wr_row.get("name") or name or npc_id,
                    reason="peerpulse",
                    has_contact_info=True,
                    turn_number=eff_turn_1b,
                )
            c = db.get_contact(session_id, npc_id, character_id=eff_char_id) or db.get_contact(session_id, name, character_id=eff_char_id)
            if c:
                b_info = c.get("basic_info") or {}
                if isinstance(b_info, str):
                    try:
                        b_info = json.loads(b_info)
                    except Exception:
                        b_info = {}
                b_info["contact_added"] = True
                b_info["is_contact"] = True
                b_info["added_via_peerpulse"] = True
                b_info["has_contact_info"] = True
                db.upsert_contact(
                    session_id=session_id,
                    npc_id=c.get("npc_id") or npc_id,
                    name=c.get("name") or name,
                    character_id=eff_char_id,
                    basic_info=b_info,
                )
        else:
            if wr_row:
                db.record_world_roster_interaction(
                    session_id,
                    wr_row.get("npc_id") or name or npc_id,
                    delta_score=5,
                    met_in_person=bool(wr_row.get("met_in_person")),
                    turn_number=eff_turn_1b,
                )
                promoted = db.promote_world_roster_to_contact(
                    session_id,
                    eff_char_id,
                    wr_row.get("name") or name or npc_id,
                    reason="peerpulse",
                    has_contact_info=True,
                    turn_number=eff_turn_1b,
                )
                if promoted:
                    p_info = dict(promoted.get("basic_info") or {})
                    p_info.update({
                        "contact_added": True,
                        "is_contact": True,
                        "added_via_peerpulse": True,
                        "has_contact_info": True,
                    })
                    db.upsert_contact(
                        session_id=session_id,
                        npc_id=promoted.get("npc_id") or npc_id,
                        name=promoted.get("name") or name,
                        character_id=eff_char_id,
                        basic_info=p_info,
                    )
            else:
                db.upsert_contact(
                    session_id=session_id,
                    npc_id=npc_id,
                    name=name,
                    character_id=eff_char_id,
                    delta_score=5,
                    basic_info={
                        "role": profile.get("role", "Contact"),
                        "description": profile.get("personality", ""),
                        "contact_added": True,
                        "is_contact": True,
                        "added_via_peerpulse": True,
                        "has_contact_info": True,
                    },
                    track="platonic"
                )
        profile["is_already_contact"] = True
        profile["can_dm"] = True
        return {
            "accepted": True,
            "check": check,
            "bonus": bonus,
            "mod_reasons": mod_reasons,
            "message": f"✅ **Friend Request Accepted!**\n**{name}** added you back! You can now message them via Direct Messages."
        }
    else:
        # Day-based cooldown: strictly once per day per character, cannot add again until the next day
        until_day = curr_day + 1
        cd_data = {
            "failed_day": curr_day,
            "until_day": until_day,
            "expire_turn": turn_count + 5,
        }
        cds[npc_id] = cd_data
        clean_name = name.lower().strip()
        if clean_name and clean_name != npc_id:
            cds[clean_name] = cd_data

        db.update_phone_social_state(session_id, state)
        profile["cooldown_turns_left"] = 5
        profile["on_cooldown"] = True
        return {
            "accepted": False,
            "check": check,
            "bonus": bonus,
            "mod_reasons": mod_reasons,
            "turns_cooldown": 5,
            "cooldown_until_day": until_day,
            "on_cooldown": True,
            "message": f"❌ **Request Left on Delivered:**\n**{name}** didn't accept your friend request. You can send another request tomorrow."
        }


def discover_suggested_peer(session_id: int, user_id: int) -> dict | None:
    """Discovers an un-contacted contact candidate matching the player's origin (student peer vs adult contact)."""
    char = db.get_character(user_id, session_id=session_id) or db.get_character(user_id)
    contacts = _safe_get_contacts(session_id, character_id=char.get("id", 0), resolve_relations=False) if char else []
    session = db.get_session(session_id)
    scen_key = session.get("scenario", "high_school_drama") if session else "high_school_drama"
    from mechanics.characters.rosters.origin_mode import resolve_player_age_profile

    is_student = bool(resolve_player_age_profile(session, char).get("is_student"))
    party_npcs = db.get_session_party_npcs(session_id)
    party_names = {str(p.get("name", "")).strip().lower() for p in (party_npcs or []) if isinstance(p, dict)}
    contact_ids = {
        str(c.get("npc_id") or "").lower()
        for c in contacts
        if _is_peerpulse_or_dm_connected(c, party_names, scenario=scen_key) or _is_blocked_or_deceased_contact(c)
    }
    contact_names_low = {
        str(c.get("name") or "").strip().lower()
        for c in contacts
        if _is_peerpulse_or_dm_connected(c, party_names, scenario=scen_key) or _is_blocked_or_deceased_contact(c)
    }

    if not is_student:
        from content import namegen
        wr = db.get_world_roster(session_id, include_legacy_rosters=False) or []
        eligible_adults = [
            r for r in wr
            if _is_adult_world_row(r, scen_key)
            and not _is_hidden_unmet_zone_pool(r)
            and str(r.get("staff_status") or "active").strip().lower() not in ("deceased", "wiped", "removed")
            and str(r.get("npc_id") or "").lower() not in contact_ids
            and str(r.get("name") or "").strip().lower() not in contact_names_low
        ]
        chosen = None
        if eligible_adults:
            cur_loc = str((session or {}).get("current_location") or "").lower()
            local_adults = [
                r for r in eligible_adults
                if str(r.get("workplace_node_id") or "").lower() in cur_loc
                or str(r.get("hangout_node_id") or "").lower() in cur_loc
            ]
            chosen = random.choice(local_adults or eligible_adults)
        if chosen and chosen.get("name"):
            prof = lookup_social_profile(session_id, user_id, chosen["name"])
            if prof and _is_adult_profile(prof, scen_key):
                return prof

        # Fallback: discover an adult local NPC without ever touching school_roster or student generators
        cand_name = namegen.generate_person_name(scen_key)
        npc_id = cand_name.lower().replace(" ", "_")
        return {
            "name": cand_name,
            "handle": f"@{npc_id[:16]}",
            "role": "Field Liaison",
            "grade": "Adult",
            "club": "None",
            "clique": "Civic Network",
            "facility": str((session or {}).get("current_location") or "Metropolitan Grid"),
            "personality": "Composed local specialist open to reliable field contacts.",
            "is_eligible": True,
            "is_faculty": False,
            "is_already_contact": False,
            "can_dm": False,
            "is_blocked_or_deceased": False,
            "cooldown_turns_left": 0,
            "on_cooldown": False,
            "npc_id": npc_id,
            "mutual_friends": [],
            "is_sibling_friend": False,
            "sibling_name": "",
            "shared_club": "",
        }

    roster = db.get_school_roster(session_id)
    from mechanics.social.relationships import relationships_engine as relationships
    eligible_uncontacted = [
        r for r in roster
        if r["npc_id"].lower() not in contact_ids
        and relationships.is_contact_eligible(r, scenario=scen_key, session_id=session_id)
    ]

    chosen = None
    if eligible_uncontacted:
        session = db.get_session(session_id)
        cur_loc = session.get("current_location", "") if session else ""
        local_peers = [p for p in eligible_uncontacted if p.get("primary_facility", "") in cur_loc or cur_loc in p.get("primary_facility", "")]
        if local_peers:
            chosen = random.choice(local_peers)
        else:
            chosen = random.choice(eligible_uncontacted)
    else:
        from mechanics.characters.rosters.school_roster import generate_dynamic_student_peer
        session = db.get_session(session_id)
        scen_key = session.get("scenario", "high_school_drama") if session else "high_school_drama"
        chosen = generate_dynamic_student_peer(session_id, scen_key=scen_key)

    return lookup_social_profile(session_id, user_id, chosen["name"])


def get_suggested_peers(session_id: int, user_id: int, limit: int = 12) -> list[dict]:
    """
    Returns prioritized connection suggestions tailored to the player's origin mode:
    - Student PC: classmate/peer suggestions from scene, history, contacts, and school_roster (excludes faculty).
    - Adult PC: adult city/agency/world contacts from scene, history, contacts, and world_roster (never school_roster or teen/student NPCs).
    """
    session = db.get_session(session_id) or {}
    scen_key = str(session.get("scenario") or "")
    char = db.get_character(user_id, session_id=session_id) or db.get_character(user_id)
    char_name = str(char.get("name", "")).strip().lower() if char else ""
    from mechanics.characters.rosters.origin_mode import resolve_player_age_profile

    is_student = bool(resolve_player_age_profile(session, char).get("is_student"))
    party_npcs = db.get_session_party_npcs(session_id)
    party_names = {str(p.get("name", "")).strip().lower() for p in (party_npcs or []) if isinstance(p, dict)}

    contacts = _safe_get_contacts(session_id, character_id=char.get("id", 0), resolve_relations=False) if char else []
    unlocked_contact_names = {
        str(c.get("name") or "").lower().strip()
        for c in contacts
        if _is_peerpulse_or_dm_connected(c, party_names, scenario=scen_key)
        or _is_blocked_or_deceased_contact(c)
    }

    seen_names = set(unlocked_contact_names)
    if char_name:
        seen_names.add(char_name)

    raw_world_roster: list[dict] = []
    if not is_student:
        raw_world_roster = db.get_world_roster(session_id, include_legacy_rosters=False) or []
        seen_names.update(_collect_unmet_zone_pool_keys(raw_world_roster))

    suggested_names = []

    # 1. Known NPCs in current scene
    for n in (session.get("current_npcs") or []):
        name = n.get("name") if isinstance(n, dict) else str(n)
        clean_n = str(name or "").strip()
        if clean_n and clean_n.lower() not in seen_names:
            suggested_names.append(clean_n)
            seen_names.add(clean_n.lower())

    # 2. Known NPCs in turn history (witnesses, dialogue partners)
    for h in reversed(session.get("history") or []):
        if not isinstance(h, dict):
            continue
        for w in (h.get("witnessed_by") or []):
            if w and isinstance(w, str):
                cw = w.strip()
                if cw and cw.lower() not in seen_names:
                    suggested_names.append(cw)
                    seen_names.add(cw.lower())
        dp = h.get("dialogue_partner")
        if dp and isinstance(dp, str):
            cdp = dp.strip()
            if cdp and cdp.lower() not in seen_names:
                suggested_names.append(cdp)
                seen_names.add(cdp.lower())

    # 3. Known NPCs in contacts table who are not yet unlocked
    for c in contacts:
        name = str(c.get("name") or "").strip()
        if name and name.lower() not in seen_names:
            suggested_names.append(name)
            seen_names.add(name.lower())

    # 4. Origin-gated roster fill: students -> school_roster, adults -> world_roster ONLY
    if is_student:
        roster = db.get_school_roster(session_id) or []
        for r in roster:
            if len(suggested_names) >= limit:
                break
            r_name = str(r.get("name") or "").strip()
            grade = str(r.get("grade", "")).strip().lower()
            if r_name and r_name.lower() not in seen_names and grade not in ("faculty", "citizen"):
                suggested_names.append(r_name)
                seen_names.add(r_name.lower())
    else:
        for r in raw_world_roster:
            if len(suggested_names) >= limit:
                break
            r_name = str(r.get("name") or "").strip()
            if not r_name or r_name.lower() in seen_names:
                continue
            if _is_hidden_unmet_zone_pool(r):
                continue
            if not _is_adult_world_row(r, scen_key):
                continue
            suggested_names.append(r_name)
            seen_names.add(r_name.lower())

    profiles = []
    for name in suggested_names:
        prof = lookup_social_profile(session_id, user_id, name)
        if not prof or prof.get("is_blocked_or_deceased") or prof.get("is_already_contact"):
            continue
        if is_student:
            if prof.get("is_eligible") and not prof.get("is_faculty"):
                profiles.append(prof)
        else:
            if _is_adult_profile(prof, scen_key) and prof.get("is_eligible"):
                profiles.append(prof)
        if len(profiles) >= limit:
            break

    return profiles


def _collect_nearby_roster_witness_candidates(
    session_id: int,
    curr_node_id: str,
    exclude_lowers: set[str],
) -> list[dict]:
    """
    Collects 0-1 real nearby roster/contact NPCs (never synthetic 'Passerby Student')
    for discreet 0.08 vs public 0.35 witness rolls when the stage candidate pool is empty.
    """
    if not session_id:
        return []
    sid = int(session_id)
    node_norm = str(curr_node_id or "").strip().lower()
    matched: list[dict] = []
    fallback_peers: list[dict] = []
    fallback_staff: list[dict] = []

    def _is_valid_cand(row: dict) -> bool:
        if not isinstance(row, dict):
            return False
        if _is_blocked_or_deceased_contact(row):
            return False
        st = str(row.get("staff_status") or "active").strip().lower()
        if st in ("deceased", "wiped", "removed"):
            return False
        nm = str(row.get("name") or "").strip()
        if not nm:
            return False
        aliases = {
            nm.lower(),
            str(row.get("person_key") or "").strip().lower(),
            str(row.get("npc_id") or "").strip().lower(),
        }
        return not bool(aliases & exclude_lowers)

    def _is_staff_cand(row: dict) -> bool:
        bi = row.get("basic_info") if isinstance(row.get("basic_info"), dict) else {}
        grade_low = str(row.get("grade") or bi.get("grade") or "").strip().lower()
        role_low = str(row.get("role") or bi.get("role") or "").strip().lower()
        if "faculty" in grade_low:
            return True
        return any(tok in role_low for tok in ("teacher", "principal", "nurse", "dean", "counselor"))

    try:
        wr = db.get_world_roster(sid) or []
    except Exception:
        wr = []
    for r in wr:
        if not _is_valid_cand(r):
            continue
        r_nodes = {
            str(r.get("home_node_id") or "").strip().lower(),
            str(r.get("workplace_node_id") or "").strip().lower(),
            str(r.get("hangout_node_id") or "").strip().lower(),
        }
        if node_norm and node_norm in r_nodes:
            matched.append(r)
        elif _is_staff_cand(r):
            fallback_staff.append(r)
        else:
            fallback_peers.append(r)

    if not matched and not fallback_peers and not fallback_staff:
        try:
            sr = db.get_school_roster(sid) or []
        except Exception:
            sr = []
        for r in sr:
            if not _is_valid_cand(r):
                continue
            if _is_staff_cand(r):
                fallback_staff.append(r)
            else:
                fallback_peers.append(r)

    if not matched and not fallback_peers and not fallback_staff:
        for c in _safe_get_contacts(sid):
            if not _is_valid_cand(c):
                continue
            if _is_staff_cand(c):
                fallback_staff.append(c)
            else:
                fallback_peers.append(c)

    return matched[:1] or fallback_peers[:1] or fallback_staff[:1]


def evaluate_pre_turn_witness_detection(
    session: dict,
    actions: list,
    player_name: str = "Player",
    target_npc: str = "",
    location_str: str = "",
) -> dict:
    """
    Deterministic pre-turn witness detection & procedural gossip propagation.
    Checks if a romantic, intimate, or illicit action occurs in a semi-public/public node,
    identifies witnesses or rolls public passerby chance, and queues a 0ms gossip post.
    """
    from mechanics.intimacy.desire_room import is_session_in_desire_room
    from mechanics.phone.gossip_feed import queue_witness_gossip_post

    if is_session_in_desire_room(session):
        return {"witness_spotted": False, "private": True}

    action_str = ""
    if actions:
        fa = actions[0]
        action_str = str(fa.get("label") or fa.get("action") or "") if isinstance(fa, dict) else str(fa or "")
    act_low = action_str.lower()

    fa_intent = str(actions[0].get("intent") or "").strip().lower() if (actions and isinstance(actions[0], dict)) else ""
    fa_sub = str(actions[0].get("sub_intent") or "").strip().lower() if (actions and isinstance(actions[0], dict)) else ""
    fa_cat = str(actions[0].get("category") or actions[0].get("action_category") or "").strip().lower() if (actions and isinstance(actions[0], dict)) else ""
    is_illicit = (
        any(kw in act_low for kw in ("steal", "pick lock", "pickpocket", "sabotage", "trespass", "break in", "pry open", "sneak into", "plant evidence"))
        or fa_sub in ("lockpick", "pickpocket", "sabotage", "tamper", "steal")
    )
    is_monster_or_breach_combat = bool(
        session.get("nearby_enemies")
        or fa_sub in ("attack", "spell", "flee", "combat_flee")
        or any(tok in act_low for tok in ("anomaly", "anomalous", "breach", "monster", "entity", "hostile", "ferryman", "churel", "phantom", "ghoul"))
    )
    is_overt_crime = is_illicit or (
        not is_monster_or_breach_combat
        and (
            fa_intent in ("combat_hostile", "combat_attack", "hostile_action", "sabotage")
            or any(kw in act_low for kw in ("attack ", "shoot ", "firearm", "gunshot", "rob ", "assault ", "vandalize", "mug ", "smash ", "open fire"))
        )
    )
    _intimate_act_re = re.compile(
        r"\b(?:kiss|kissing|caress|caressing|undress|undressing|embrace|cuddle|grope|groping|"
        r"intimate|thrust|penetrat\w*|oral|handjob|blowjob|sex|make out|"
        r"strip\s+(?:off|naked|down)|fingering|fondle|fondling)\b",
        re.IGNORECASE,
    )
    is_romantic_or_intimate = bool(
        _intimate_act_re.search(act_low)
        or (
            bool(target_npc)
            and (
                fa_intent in ("affection_touch", "romantic_confession", "date_invite", "intimate_act")
                or fa_sub in ("flirt", "confess", "kiss", "date", "intimate", "lewd", "affection")
                or any(tok in fa_cat for tok in ("flirt", "lewd", "romance", "intimate", "affection"))
            )
        )
    )

    session_id = session.get("id") or 0
    loc_display = str(location_str or session.get("current_location", "")).strip()
    curr_node_id = str(session.get("current_node_id") or "").strip()

    p_gender = str(session.get("lead_character_gender") or "").strip()
    if not p_gender and session.get("host_user_id") and hasattr(db, "get_character"):
        try:
            c_host = (
                db.get_character(session["host_user_id"], session_id=session_id)
                if session_id
                else None
            ) or db.get_character(session["host_user_id"])
            if c_host and c_host.get("gender"):
                p_gender = str(c_host["gender"])
        except Exception:
            pass

    # Check for Public Indecency / Exposure (Invariant 4)
    from mechanics.characters.physical_state import (
        check_venue_indecency_exposure,
        find_player_actor_key,
        is_private_intimate_venue,
        is_discreet_venue,
    )
    is_undressing_or_showering_only = (
        not is_illicit
        and (not is_romantic_or_intimate or any(w in act_low for w in ("undress", "strip", "shower", "wash", "change")))
        and not target_npc
    )
    if is_private_intimate_venue(
        loc_display,
        curr_node_id,
        session_id=session_id,
        player_gender=p_gender,
        is_undressing_or_showering_only=is_undressing_or_showering_only,
    ):
        return {"witness_spotted": False, "private": True}

    phys_st = session.get("physical_state") or (db.get_session_physical_state(session_id) if session_id else {})
    is_public_exposure = False
    exposure_type = "none"
    if phys_st and isinstance(phys_st, dict):
        actors_map = phys_st.get("actors") or {}
        p_key = find_player_actor_key(actors_map, session_id=session_id)
        if p_key and p_key in actors_map:
            p_cloth = actors_map[p_key].get("clothing") or {}
            exp_info = check_venue_indecency_exposure(p_cloth, loc_display, gender=p_gender or "female")
            if exp_info.get("requires_reaction"):
                is_public_exposure = True
                exposure_type = exp_info.get("exposure_type", "exposed")

    curr_turn_val = max(len(session.get("history") or []), int(session.get("turn_count") or 0)) + 1 if isinstance(session, dict) else 1
    stage_st_w = session.setdefault("scene_stage_state", {}) if isinstance(session, dict) else {}

    if not is_overt_crime and not is_romantic_or_intimate and not is_public_exposure:
        if isinstance(stage_st_w, dict):
            stage_st_w.pop("sightline_warning_turn", None)
            stage_st_w.pop("sightline_warning_meta", None)
        return {"witness_spotted": False}

    # Structured Prop Occlusion & Anchor Co-Location check
    from mechanics.world.locations.seeds import get_player_anchor_record, resolve_actor_anchor_prop

    act_uid = actions[0].get("user_id") if (actions and isinstance(actions[0], dict)) else None
    anchor_rec = get_player_anchor_record(session, user_id=act_uid, char_name=player_name)
    fp_raw = str(anchor_rec.get("focal_point") or "").strip()
    anchor_info = resolve_actor_anchor_prop(
        fp_raw,
        session_id=int(session_id or 0),
        node_id=curr_node_id,
        scenario_key=str(session.get("scenario") or "high_school_drama"),
        char_name=player_name,
    )
    prop_info = anchor_info.get("prop_info") or {}
    player_slug = str(anchor_info.get("anchor_prop_slug") or anchor_rec.get("anchor_prop_slug") or "").strip()
    is_occluding = bool(
        prop_info
        and (
            prop_info.get("is_hiding_spot")
            or ((anchor_rec.get("cover_active") or prop_info.get("cover_active")) and int(prop_info.get("cover_bonus") or 0) >= 2)
        )
    )

    loc_low = loc_display.lower()
    if any(k in loc_low for k in ("bedroom", "private bath", "dorm room", "personal quarters", "safehouse")):
        return {"witness_spotted": False, "private": True}

    # Candidate witness extraction (real world_roster / scene NPCs ONLY — B3/B13/B14 zero phantom bystanders)
    stage_npcs = session.get("pre_turn_stage_npcs") or session.get("current_stage_npcs") or session.get("current_npcs") or []
    candidate_pool = []
    for n in stage_npcs:
        if not isinstance(n, dict):
            continue
        n_name = str(n.get("name") or "").strip()
        is_partner_in_act = (n_name.lower() == target_npc.lower()) and not is_public_exposure
        if n_name and not is_partner_in_act and n_name.lower() != player_name.lower():
            candidate_pool.append(n)

    occluded_colocated_only = False
    if is_occluding:
        stage_state_map = session.get("scene_stage_state") if isinstance(session.get("scene_stage_state"), dict) else {}
        colocated_witnesses = []
        if player_slug:
            for cand_n in candidate_pool:
                cn_low = str(cand_n.get("name") or "").strip().lower()
                mb = cand_n.get("micro_blocking")
                if not isinstance(mb, dict) and cn_low and isinstance(stage_state_map.get(cn_low), dict):
                    mb = stage_state_map[cn_low].get("micro_blocking")
                if not isinstance(mb, dict):
                    continue
                npc_slug = str(mb.get("anchor_prop_slug") or "").strip()
                is_absorbed_far = (
                    str(mb.get("prop_focus") or "") == "absorbed"
                    and str(mb.get("proximity") or "") == "across_room"
                )
                if npc_slug and npc_slug == player_slug and not is_absorbed_far:
                    colocated_witnesses.append(cand_n)
        if not colocated_witnesses:
            if isinstance(stage_st_w, dict):
                stage_st_w.pop("sightline_warning_turn", None)
                stage_st_w.pop("sightline_warning_meta", None)
            return {"witness_spotted": False, "covered": True}
        candidate_pool = colocated_witnesses
        occluded_colocated_only = True

    # 1-Hop Sightline Propagation when no same-room witness is staged & actor is NOT occluded
    via_sightline = False
    sightline_origin_node_id = ""
    pending_sightline_warning: dict | None = None
    pending_sightline_meta: dict | None = None
    if not candidate_pool and session_id and curr_node_id:
        from mechanics.world.locations.propagation import collect_adjacent_room_npcs, get_one_hop_neighbors

        sight_exclude = {"player"}
        if player_name:
            sight_exclude.add(player_name.strip().lower())
        if target_npc and not is_public_exposure:
            sight_exclude.add(target_npc.strip().lower())
        for n_item in stage_npcs:
            if isinstance(n_item, dict):
                for nf in ("name", "person_key", "npc_id"):
                    nv = str(n_item.get(nf) or "").strip().lower()
                    if nv:
                        sight_exclude.add(nv)

        curr_day_w = int(session.get("current_day", 1) or 1) if isinstance(session, dict) else 1
        curr_min_w = (
            int(480 if session.get("current_minute") is None else session.get("current_minute"))
            if isinstance(session, dict)
            else 480
        )
        scen_w = str((session.get("scenario") if isinstance(session, dict) else "") or "high_school_drama")

        sight_edges = [
            nb for nb in get_one_hop_neighbors(int(session_id), curr_node_id)
            if int(nb.get("has_sightline") or 0) == 1
        ]
        sightline_pool: list[dict] = []
        sight_origin_map: dict[str, tuple[str, str]] = {}
        for se in sight_edges:
            nb_id = str(se.get("to_node_id") or "").strip()
            if not nb_id:
                continue
            nb_name = str(se.get("to_node_name") or nb_id).strip()
            adj_hits = collect_adjacent_room_npcs(
                int(session_id),
                nb_id,
                session=session,
                current_day=curr_day_w,
                current_minute=curr_min_w,
                scen_key=scen_w,
                exclude_names=sight_exclude,
            )
            for hit in adj_hits:
                hnm = str(hit.get("name") or "").strip().lower()
                if hnm and hnm not in sight_origin_map:
                    sight_origin_map[hnm] = (nb_id, nb_name)
                    sightline_pool.append(hit)

        if sightline_pool:
            lead_w = sightline_pool[0]
            lead_w_name = str(lead_w.get("name") or "Someone").strip()
            orig_nid, orig_name = sight_origin_map.get(lead_w_name.lower(), ("", "adjacent area"))
            if is_overt_crime:
                if isinstance(stage_st_w, dict):
                    stage_st_w.pop("sightline_warning_turn", None)
                    stage_st_w.pop("sightline_warning_meta", None)
                candidate_pool = sightline_pool
                via_sightline = True
                sightline_origin_node_id = orig_nid
            else:
                prev_warn_turn = stage_st_w.get("sightline_warning_turn") if isinstance(stage_st_w, dict) else None
                prev_warn_meta = stage_st_w.get("sightline_warning_meta") if isinstance(stage_st_w, dict) else None
                same_room_prev = not isinstance(prev_warn_meta, dict) or not prev_warn_meta.get("node_id") or prev_warn_meta.get("node_id") == curr_node_id
                already_warned = (
                    prev_warn_turn is not None
                    and same_room_prev
                    and int(prev_warn_turn) == int(curr_turn_val) - 1
                )
                if not already_warned:
                    pending_sightline_meta = {
                        "node_id": curr_node_id,
                        "origin_node_id": orig_nid,
                        "origin_name": orig_name,
                        "witness_name": lead_w_name,
                        "turn": int(curr_turn_val),
                    }
                    warn_dir = (
                        f"[STAGE DIRECTION — 1-HOP SIGHTLINE CLOSE-CALL WARNING]: From {orig_name}, "
                        f"footsteps shift near the open line of sight ({lead_w_name} could look in on the next moment). "
                        "Give a tense close-call cue so the actor can duck behind cover or desist before being seen."
                    )
                    pending_sightline_warning = {
                        "witness_spotted": False,
                        "sightline_warning": True,
                        "warning_turn": int(curr_turn_val),
                        "witness_name": lead_w_name,
                        "via_sightline": True,
                        "sightline_origin_node_id": orig_nid,
                        "directive": warn_dir,
                    }
                else:
                    if isinstance(stage_st_w, dict):
                        stage_st_w.pop("sightline_warning_turn", None)
                        stage_st_w.pop("sightline_warning_meta", None)
                    candidate_pool = sightline_pool
                    via_sightline = True
                    sightline_origin_node_id = orig_nid

    if is_overt_crime and not candidate_pool:
        if not (is_illicit or is_romantic_or_intimate or is_public_exposure):
            return {"witness_spotted": False}

    if is_public_exposure:
        event_kind = "scandal" if exposure_type in ("fully_naked", "bottomless") else "indecency"
    elif is_romantic_or_intimate:
        event_kind = "intimate"
        if session_id and target_npc:
            try:
                import mechanics.social.relationships.relationship_graph as rg
                prim_partner = rg.get_current_partner(session_id, "player")
                tgt_canon = rg.canonical_person_key(target_npc)
                if prim_partner and prim_partner.get("person_key") and prim_partner.get("person_key") != tgt_canon:
                    event_kind = "secret_affair"
            except Exception:
                pass
    else:
        event_kind = "illicit"

    is_discreet_spot = is_discreet_venue(loc_display, curr_node_id, session_id=session_id)
    witness_name = None
    culprit_unknown = False
    detected_events: list[dict] = []
    active_spots: list[dict] = []

    exclude_lowers = {"player"}
    if player_name:
        exclude_lowers.add(player_name.strip().lower())
    if target_npc and not is_public_exposure:
        exclude_lowers.add(target_npc.strip().lower())
    for _cand in candidate_pool:
        for _cf in ("name", "person_key", "npc_id"):
            _cv = str(_cand.get(_cf) or "").strip().lower()
            if _cv:
                exclude_lowers.add(_cv)

    nearby_pool = _collect_nearby_roster_witness_candidates(
        int(session_id or 0),
        curr_node_id,
        exclude_lowers,
    ) if (session_id and not candidate_pool and not occluded_colocated_only and (is_illicit or is_romantic_or_intimate or is_public_exposure)) else []

    eyewitness_memory: dict | None = None
    if (candidate_pool or nearby_pool):
        from mechanics.social.epistemic.epistemic_propagation import _is_face_concealed, extract_player_concealment_garments
        from mechanics.stealth.alert_tracker import ALERT_DETECTED, get_alert_stage

        stealth_val = session.get("stealth_alert_level")
        stealth_undetected = (
            is_overt_crime
            and stealth_val is not None
            and get_alert_stage(int(stealth_val)) != ALERT_DETECTED
            and not via_sightline
        )
        act_ctx = {
            "location_node_id": curr_node_id or loc_display,
            "summary": action_str or f"Observed {event_kind} scene at {loc_display}",
            "actor_garments": session.get("actor_garments") or extract_player_concealment_garments(
                session,
                session_id=int(session_id or 0),
                phys_state=phys_st if isinstance(phys_st, dict) else None,
            ),
        }
        culprit_unknown = _is_face_concealed(session, act_ctx)
        if not stealth_undetected:
            all_witness_cands = [(npc, True) for npc in (candidate_pool or ())] + [(npc, False) for npc in (nearby_pool or ())]
            for w_npc, is_pres in all_witness_cands:
                if not isinstance(w_npc, dict) or not w_npc.get("name"):
                    continue
                if bool(w_npc.get("in_party")) or str(w_npc.get("stage_role") or "").strip().lower() == "party_companion":
                    continue
                focus_mod = max(0, int(w_npc.get("focus_dc_mod") or 0))
                base_prob = 0.85 if is_pres else (0.08 if is_discreet_spot else 0.35)
                spot_prob = max(0.05, min(0.98, base_prob - 0.28 * focus_mod))
                if is_public_exposure or via_sightline or (is_pres and not is_discreet_spot) or random.random() < spot_prob:
                    witness_name = str(w_npc["name"]).strip()
                    break
        if witness_name and not culprit_unknown and session_id:
            turn_idx_mem = len(session.get("history") or []) + 1
            mem_fact = (
                f"Saw {player_name} visibly {exposure_type} in public at {loc_display or 'the scene'}."
                if is_public_exposure
                else (
                    f"Spotted {player_name} and {target_npc or 'someone'} in a secret affair at {loc_display or 'the scene'}."
                    if event_kind == "secret_affair"
                    else f"Witnessed {player_name} during {action_str or event_kind} at {loc_display or 'the scene'}."
                )
            )
            eyewitness_memory = {
                "npc_name": witness_name,
                "turn_index": turn_idx_mem,
                "memory_fact": mem_fact[:240],
                "importance": 4 if (is_public_exposure or event_kind == "secret_affair") else 3,
                "emotional_tone": "shocked",
                "open_thread": f"{event_kind}_witnessed",
            }

    if not witness_name:
        if pending_sightline_warning is not None:
            if isinstance(stage_st_w, dict):
                stage_st_w["sightline_warning_turn"] = int(curr_turn_val)
                if pending_sightline_meta is not None:
                    stage_st_w["sightline_warning_meta"] = pending_sightline_meta
            return pending_sightline_warning
        return {"witness_spotted": False}
    if pending_sightline_warning is not None and isinstance(stage_st_w, dict):
        stage_st_w.pop("sightline_warning_turn", None)
        stage_st_w.pop("sightline_warning_meta", None)

    post = None
    uncontained_exists = bool(witness_name)
    scandal_exposure_info: dict | None = None
    scandal_reaction_info: dict | None = None
    scandal_directive = ""
    if uncontained_exists and not culprit_unknown and is_romantic_or_intimate and session_id and target_npc:
        try:
            import mechanics.social.relationships.relationship_graph as rg
            from mechanics.phone.gossip_feed import queue_scandal_gossip_post
            from mechanics.social.relationships.scandal import (
                classify_pair_scandal,
                evaluate_scandal_exposure,
                evaluate_witness_scandal_reaction,
            )

            tgt_canon = rg.canonical_person_key(target_npc)
            sc_factions = db.get_factions(int(session_id)) or []
            sc_ties = [dict(r) for r in (db.get_session_active_social_ties(int(session_id)) or [])]
            sc_kin = rg.get_kinship_relation(int(session_id), "player", tgt_canon)
            player_char_sc = (
                db.get_character(int(session["host_user_id"]), session_id=int(session_id))
                if session.get("host_user_id")
                else None
            ) or {"name": player_name, "gender": p_gender}
            tgt_contact_sc = db.get_contact(int(session_id), tgt_canon) or db.get_contact(int(session_id), target_npc) or {"name": target_npc}

            active_sc_tie = None
            active_sc_meta: dict = {}
            for _tr in sc_ties:
                _pa = str(_tr.get("person_a_key") or "").strip().lower()
                _pb = str(_tr.get("person_b_key") or "").strip().lower()
                if not ((_pa == "player" and _pb == tgt_canon) or (_pb == "player" and _pa == tgt_canon)):
                    continue
                if str(_tr.get("tie_type") or "").lower() not in ("dating", "engaged", "married", "affair"):
                    continue
                _rm = _tr.get("metadata_json")
                _pm = json.loads(_rm) if isinstance(_rm, str) and _rm.strip() else (_rm if isinstance(_rm, dict) else {})
                if str(_pm.get("scandal_type") or "").strip():
                    active_sc_tie = _tr
                    active_sc_meta = dict(_pm)
                    break

            sc_class = (
                {"scandal_type": str(active_sc_meta["scandal_type"])}
                if active_sc_meta.get("scandal_type")
                else classify_pair_scandal(
                    session,
                    player_char_sc,
                    tgt_contact_sc,
                    factions=sc_factions,
                    social_ties=sc_ties,
                    kinship_relation=sc_kin,
                )
            )
            if sc_class and sc_class.get("scandal_type"):
                sc_type = str(sc_class["scandal_type"])
                active_sc_meta.setdefault("scandal_type", sc_type)
                cur_vis_sc = str((active_sc_tie or {}).get("visibility") or "secret").strip().lower()
                curr_day_sc = max(1, int(session.get("current_day") or 1))
                sess_lang_sc = str(session.get("language") or "en").strip().lower().split("-")[0][:2] or "en"

                spotted_objs: list[dict] = []
                if candidate_pool:
                    for _wn in candidate_pool:
                        if not isinstance(_wn, dict) or not _wn.get("name"):
                            continue
                        if bool(_wn.get("in_party")) or str(_wn.get("stage_role") or "").strip().lower() == "party_companion":
                            continue
                        spotted_objs.append(_wn)
                if not spotted_objs:
                    spotted_objs = [{"name": witness_name}]
                w_disp_sc = str(spotted_objs[0].get("name") or witness_name).strip()
                witness_name = w_disp_sc

                exp_res = evaluate_scandal_exposure(
                    active_sc_meta,
                    spotted_objs,
                    venue_privacy="discreet" if is_discreet_spot else "public",
                    current_day=curr_day_sc,
                    current_turn=int(curr_turn_val),
                    current_visibility=cur_vis_sc,
                )
                scandal_exposure_info = {
                    "scandal_type": sc_type,
                    "visibility": exp_res["visibility"],
                    "newly_exposed": bool(exp_res["newly_exposed"]),
                    "newly_witnessed_by": list(exp_res["newly_witnessed_by"]),
                    "unhushed_witnesses": list(exp_res["unhushed_witnesses"]),
                }
                if active_sc_tie is not None:
                    rg.update_tie_scandal_state(
                        int(session_id),
                        "player",
                        tgt_canon,
                        visibility=exp_res["visibility"],
                        metadata=exp_res["metadata"],
                        turn=int(curr_turn_val),
                    )
                scandal_reaction_info = evaluate_witness_scandal_reaction(
                    spotted_objs[0],
                    sc_type,
                    exp_res["visibility"],
                    is_hot=True,
                )
                if exp_res["visibility"] == "witnessed":
                    # Lone discreet witness: NO public gossip post yet (gives player hush counterplay window)
                    scandal_directive = (
                        f"[STAGE DIRECTION — WITNESSED SECRET]: {w_disp_sc} discreetly caught {player_name} "
                        f"and {target_npc} ({sc_type.replace('_', ' ')}) at {loc_display or 'the scene'}! "
                        "They have NOT told anyone yet — play the tense, quiet confrontation so the player can try to hush them."
                    )
                elif exp_res["visibility"] == "exposed":
                    post = queue_scandal_gossip_post(
                        int(session_id),
                        sc_type,
                        player_name,
                        target_npc,
                        w_disp_sc,
                        loc_display,
                        language=sess_lang_sc,
                    )
                    if exp_res["newly_exposed"]:
                        _aff_d = int(scandal_reaction_info.get("affinity_delta") or 0)
                        if _aff_d != 0:
                            db.update_relationship_score(int(session_id), w_disp_sc, _aff_d)
                        _frep_d = int(scandal_reaction_info.get("faction_rep_delta") or 0)
                        if _frep_d != 0 and sc_factions:
                            _pc_fid = str(player_char_sc.get("faction_id") or "").strip().lower()
                            _target_f = next(
                                (
                                    fr for fr in sc_factions
                                    if str(fr.get("id") or fr.get("faction_id") or "").strip().lower() == _pc_fid
                                    or str(fr.get("name") or "").strip().lower() == _pc_fid
                                ),
                                sc_factions[0] if sc_type in ("authority_taboo", "rival_faction_taboo") else None,
                            )
                            if isinstance(_target_f, dict) and _target_f.get("name"):
                                db.upsert_faction(int(session_id), name=str(_target_f["name"]), delta_score=_frep_d)
                    scandal_directive = (
                        f"[STAGE DIRECTION — EXPOSED SCANDAL]: {scandal_reaction_info['prompt_cue']} "
                        f"Word of the {sc_type.replace('_', ' ')} between {player_name} and {target_npc} is now out in the open."
                    )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            scandal_exposure_info = None

    if uncontained_exists and not culprit_unknown and scandal_exposure_info is None:
        post = queue_witness_gossip_post(
            session_id=session_id,
            witness_name=witness_name,
            player_name=player_name,
            partner_name=target_npc or "Someone",
            location_display=loc_display,
            event_kind=event_kind,
        )

    affair_confrontation_triggered = False
    if event_kind == "secret_affair" and session_id and uncontained_exists and not culprit_unknown:
        try:
            import mechanics.social.relationships.relationship_graph as rg
            prim_partner = rg.get_current_partner(session_id, "player")
            if prim_partner and prim_partner.get("person_key"):
                prim_key = str(prim_partner["person_key"])
                prim_disp = str(prim_partner.get("display_name") or prim_key.replace("_", " ").title()).strip()
                prim_npc_id = rg.resolve_npc_id_for_person(session_id, prim_key) or prim_key
                soc_state = db.get_phone_social_state(session_id) or {}
                leak_counts = dict(soc_state.get("affair_leak_counts") or {})
                new_leaks = int(leak_counts.get(prim_key, 0)) + 1
                leak_counts[prim_key] = new_leaks
                soc_state["affair_leak_counts"] = leak_counts
                db.update_phone_social_state(session_id, soc_state)
                if new_leaks >= 2 and not (soc_state.get("affair_confronted") or {}).get(prim_key):
                    confronted_map = dict(soc_state.get("affair_confronted") or {})
                    confronted_map[prim_key] = True
                    soc_state["affair_confronted"] = confronted_map
                    db.update_phone_social_state(session_id, soc_state)
                    affair_confrontation_triggered = True
                    db.update_relationship_score(session_id, prim_npc_id, -25)
                    rg.adjust_closeness(session_id, "player", prim_key, delta=-25)
                    if hasattr(db, "save_phone_message"):
                        db.save_phone_message(
                            session_id=session_id,
                            contact_npc_id=prim_npc_id,
                            sender="npc",
                            message=f"People keep sending me posts about you and {target_npc or 'someone else'}. What is going on between you two?! We need to talk.",
                            intent="confrontation",
                        )
                    if hasattr(db, "add_npc_memory"):
                        db.add_npc_memory(
                            session_id=session_id,
                            npc_name=prim_disp,
                            turn_index=len(session.get("history") or []) + 1,
                            memory_fact=f"Saw multiple #SecretAffair rumors linking {player_name} and {target_npc} and sent an angry confrontation message.",
                            importance=5,
                            emotional_tone="angry",
                            open_thread="affair_suspicion_confrontation",
                        )
        except Exception:
            pass

    directive = scandal_directive or (
        f"[STAGE DIRECTION: PUBLIC INDECENCY]: {player_name} is visibly {exposure_type} at {loc_display or 'the scene'}! {witness_name} and nearby bystanders are startled and scandalized."
        if is_public_exposure
        else f"[STAGE DIRECTION — WITNESS REACTION]: {witness_name} spotted the interaction at {loc_display or 'the scene'}! Briefly note their startled glance or reaction."
    )

    return {
        "witness_spotted": True,
        "witness_name": witness_name,
        "event_kind": event_kind,
        "via_sightline": via_sightline,
        "sightline_origin_node_id": sightline_origin_node_id,
        "affair_confrontation_triggered": affair_confrontation_triggered,
        "eyewitness_memory": eyewitness_memory,
        "scandal_exposure": scandal_exposure_info,
        "scandal_reaction": scandal_reaction_info,
        "post": post,
        "directive": directive,
    }

