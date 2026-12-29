"""Student-only Valentine's Day chocolate approach encounter and resolution helpers.

Belongs here: deterministic Valentine's Day classmate approach gating, candidate weighting
(70% existing school romantic partner / 30% rival drama; ~25% unintroduced secret admirer),
rollback-safe chocolate item granting, 4 special interaction choices, and elevated affinity boost.
Does not belong here: NSFW discreet couple encounters (`discreet_encounters.py`) or generic
calendar scheduling (`mechanics/world/calendar/`).
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import db
from mechanics.characters.physical_state import is_session_in_erotic_dialogue
from mechanics.characters.rosters.origin_mode import resolve_player_age_profile
from mechanics.characters.rosters.roster_tags import is_child_record
from mechanics.items.envelope import extract_item_envelope, serialize_item
from mechanics.social.relationships import relationship_graph as rg
from mechanics.world.calendar import parse_calendar_state
from mechanics.world.locations.seeds import is_school_scenario
from mechanics.world.presence.world_schedule import is_campus_node_or_location

log = logging.getLogger("hikayat.intimacy.valentine_events")

VALENTINE_EVENT_ID = "modern_valentines_day"
VALENTINE_WINDOW_START_MIN = 450   # 07:30
VALENTINE_WINDOW_END_MIN = 1080    # 18:00
VALENTINE_AFFINITY_MULTIPLIER = 1.85
VALENTINE_BASE_CHANCE = 0.15
VALENTINE_MAX_CHANCE = 0.25

_RECIPROCATE_GIFT_KEYWORDS = (
    "chocolate",
    "truffle",
    "cocoa",
    "candy",
    "pastry",
    "bouquet",
    "flower",
    "rose",
    "corsage",
    "sweet",
    "gift",
)


def _det_float(seed_str: str) -> float:
    digest = hashlib.md5(seed_str.encode("utf-8")).hexdigest()
    return (int(digest[:8], 16) % 10000) / 10000.0


def _det_int(seed_str: str, mod: int) -> int:
    if mod <= 0:
        return 0
    digest = hashlib.md5(seed_str.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % mod


def _get_social_state(session: Dict[str, Any]) -> Dict[str, Any]:
    raw = session.get("phone_social_state")
    if not isinstance(raw, dict):
        extra = session.get("extra")
        if isinstance(extra, dict) and isinstance(extra.get("phone_social_state"), dict):
            raw = dict(extra["phone_social_state"])
        else:
            raw = {}
    session["phone_social_state"] = raw
    return raw


def _persist_social_state(session: Dict[str, Any]) -> None:
    sess_id = int(session.get("id") or 0)
    if not sess_id:
        return
    st = _get_social_state(session)
    db.update_session(sess_id, extra={"phone_social_state": st})


def _extract_lead_player_full(
    session: Dict[str, Any],
    party: Optional[Sequence[Any]],
) -> Tuple[int, int, str, str, int, Optional[int], List[Any]]:
    """Return `(user_id, char_id, player_name, gender_low, cha, household_id, inventory)`."""
    char_obj: Dict[str, Any] = {}
    inv: List[Any] = []
    if party:
        first = party[0]
        if isinstance(first, (tuple, list)):
            if first and isinstance(first[0], dict):
                char_obj = first[0]
            if len(first) > 1 and isinstance(first[1], list):
                inv = list(first[1])
        elif isinstance(first, dict):
            char_obj = first
    if not char_obj and isinstance(session.get("player_character"), dict):
        char_obj = session["player_character"]

    char_id = int(char_obj.get("id") or session.get("character_id") or 0)
    user_id = int(char_obj.get("user_id") or session.get("host_user_id") or 0)
    if not char_obj and char_id:
        c_rec = db.get_character_by_id(char_id)
        if isinstance(c_rec, dict):
            char_obj = c_rec
            user_id = user_id or int(c_rec.get("user_id") or 0)

    p_name = str(char_obj.get("name") or "Player").strip()
    p_gender = str(char_obj.get("gender") or "").strip().lower()
    stats = char_obj.get("stats") if isinstance(char_obj.get("stats"), Mapping) else {}
    raw_cha = char_obj.get("cha")
    if raw_cha is None:
        raw_cha = stats.get("cha", stats.get("CHA", 5))
    try:
        p_cha = int(raw_cha if raw_cha is not None else 5)
    except (TypeError, ValueError):
        p_cha = 5
    raw_hid = char_obj.get("household_id")
    p_hid = int(raw_hid) if raw_hid not in (None, "", 0) else None
    if not inv and user_id:
        try:
            sess_id = int(session.get("id") or 0) or None
            inv = list(db.get_inventory(user_id, char=char_obj or None, session_id=sess_id) or [])
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            inv = []
    return user_id, char_id, p_name, p_gender, p_cha, p_hid, inv


def _contact_score(contact: Mapping[str, Any] | None) -> int:
    if not isinstance(contact, Mapping):
        return 0
    raw = contact.get("relationship_score")
    if raw is None:
        raw = contact.get("score", 0)
    try:
        return int(raw or 0)
    except (TypeError, ValueError):
        return 0


def _is_hostile_or_family_student(
    session_id: int,
    student: Mapping[str, Any],
    contact: Optional[Mapping[str, Any]],
    *,
    player_name: str,
    player_key: str,
    player_household_id: Optional[int],
    dead_low: set[str],
    scen_key: str,
) -> bool:
    name = str(student.get("name") or "").strip()
    if not name:
        return True
    name_low = name.lower()
    if name_low == player_name.lower() or name_low in dead_low:
        return True
    if str(student.get("grade") or "").strip().lower() == "faculty":
        return True
    if str(student.get("staff_status") or "active").strip().lower() not in ("", "active"):
        return True
    if student.get("is_deceased") or student.get("deceased"):
        return True
    is_already_rom = isinstance(contact, Mapping) and str(contact.get("track") or contact.get("relationship_track") or "").strip().lower() == "romantic"
    if isinstance(contact, Mapping):
        if contact.get("is_deceased") or contact.get("deceased"):
            return True
        if is_child_record(dict(contact), scen_key=scen_key):
            return True
        if player_household_id and contact.get("household_id") and int(contact["household_id"]) == int(player_household_id):
            if not (is_already_rom and rg.is_player_adult_sibling(session_id, rg.canonical_person_key(name), contact=contact, scen_key=scen_key)):
                return True
        if _contact_score(contact) < 0:
            return True
    if str(student.get("sibling_name") or "").strip().lower() == player_name.lower():
        if not (is_already_rom and rg.is_player_adult_sibling(session_id, rg.canonical_person_key(name), contact=contact, scen_key=scen_key)):
            return True
    if is_child_record(dict(student), scen_key=scen_key):
        return True

    cand_key = rg.canonical_person_key(name)
    if cand_key == player_key or rg.is_player_person_key(cand_key):
        return True
    if session_id and rg.is_incestuous(session_id, player_key, cand_key):
        if not (is_already_rom and rg.is_player_adult_sibling(session_id, cand_key, contact=contact, scen_key=scen_key)):
            return True
    return False


def _weighted_pick(items: Sequence[Tuple[Dict[str, Any], int]], seed_str: str) -> Dict[str, Any]:
    total = sum(max(1, w) for _, w in items)
    ticket = _det_int(seed_str, total)
    running = 0
    for obj, weight in items:
        running += max(1, weight)
        if ticket < running:
            return obj
    return items[-1][0]


def _find_reciprocate_gift_item(
    inv: Sequence[Any],
    *,
    exclude_name: str,
) -> Optional[Dict[str, Any]]:
    excl_low = exclude_name.strip().lower()
    for it in inv:
        if not isinstance(it, Mapping):
            continue
        nm = str(it.get("name") or "").strip()
        if not nm or nm.lower() == excl_low:
            continue
        env = extract_item_envelope(str(it.get("effect") or ""))
        tags = {str(t).strip().lower() for t in (env.get("tags") or ())}
        purpose = {str(t).strip().lower() for t in (env.get("purpose_tags") or ())}
        nm_low = nm.lower()
        itype_low = str(it.get("item_type") or "").strip().lower()
        if (
            "valentine_gift" in tags
            or "festival_gift" in tags
            or env.get("festival_gift")
            or "gift" in purpose
            or itype_low == "gift"
            or any(kw in nm_low for kw in _RECIPROCATE_GIFT_KEYWORDS)
        ):
            return dict(it)
    return None


def _is_valentine_day_active(
    session_id: int,
    session: Dict[str, Any],
    current_day: int,
) -> Tuple[bool, int, Dict[str, Any]]:
    """Return `(is_active, year, cal_date)` for `modern_valentines_day`."""
    from mechanics.system.calendar_context import resolve_session_festival_context

    fctx = resolve_session_festival_context(
        session_id,
        session,
        current_day=int(current_day or 1),
        include_birthdays=False,
    )
    if not isinstance(fctx, Mapping) or fctx.get("is_temporal_stasis"):
        return False, 1, {}
    cal_date = dict(fctx.get("calendar_date") or {})
    curr_year = max(1, int(cal_date.get("year") or 1))
    bundle = fctx.get("festival_bundle") or {}
    events = bundle.get("all_events") or ()
    active = any(
        isinstance(ev, Mapping)
        and not ev.get("is_masked_omen")
        and str(ev.get("id") or "") == VALENTINE_EVENT_ID
        for ev in events
    )
    return active, curr_year, cal_date


def _matches_gender_preference(player_gender: str, cand_gender: str) -> bool:
    cg = str(cand_gender or "").strip().lower()
    if player_gender == "male":
        return cg == "female"
    if player_gender == "female":
        return cg == "male"
    # Non-Binary / Other / unspecified PC: allow any eligible fellow student
    return True


def _is_partner_to_player(
    session_id: int,
    cand_name: str,
    contact: Optional[Mapping[str, Any]],
    player_key: str,
) -> bool:
    if isinstance(contact, Mapping) and str(contact.get("track") or "").strip().lower() == "romantic":
        if _contact_score(contact) >= 0:
            return True
    if session_id:
        cand_key = rg.canonical_person_key(cand_name)
        partner = rg.get_current_partner(session_id, cand_key)
        if partner and (
            rg.is_player_person_key(partner.get("person_key"))
            or str(partner.get("person_key") or "") == player_key
        ):
            return True
    return False


def evaluate_valentine_chocolate_approach(
    session: Dict[str, Any],
    party: Optional[Sequence[Any]],
    *,
    effective_location: str = "",
    effective_node_id: str = "",
    current_day: int = 1,
    current_minute: int = 480,
    rng_roll_override: Optional[float] = None,
    partner_roll_override: Optional[float] = None,
    admirer_roll_override: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """Evaluate and execute the student-only Valentine's Day chocolate approach encounter."""
    if not isinstance(session, dict) or not session.get("id"):
        return None
    sess_id = int(session["id"])
    scen_key = str(session.get("scenario") or "")
    if not is_school_scenario(scen_key):
        return None

    # Strictly student players (excludes adult AHS operatives and non-student origins)
    age_prof = resolve_player_age_profile(session)
    if not bool(age_prof.get("is_student")):
        return None

    # Time window: 07:30–18:00
    safe_min = int(current_minute or 0) % 1440
    if not (VALENTINE_WINDOW_START_MIN <= safe_min <= VALENTINE_WINDOW_END_MIN):
        return None

    # Suppress during combat, stealth/alert, active erotic scene, or active dialogue
    if session.get("nearby_enemies") or session.get("enemies") or session.get("active_combat"):
        return None
    st_state = session.get("stealth_state") or {}
    if isinstance(st_state, Mapping) and (
        st_state.get("active")
        or str(st_state.get("alert_level") or st_state.get("status") or "").strip().lower()
        in ("suspicious", "searching", "detected", "alerted")
    ):
        return None
    if is_session_in_erotic_dialogue(session):
        return None
    if session.get("dialogue_partners") or session.get("dialogue_partner"):
        return None

    # Campus location gate
    loc_str = str(effective_location or session.get("current_location") or "")
    nid_str = str(effective_node_id or session.get("current_node_id") or "")
    node_obj = db.get_world_node(sess_id, nid_str) if nid_str else None
    parent_obj = (
        db.get_world_node(sess_id, node_obj["parent_id"])
        if (node_obj and node_obj.get("parent_id"))
        else None
    )
    if not is_campus_node_or_location(
        node_obj, parent_obj, location_str=loc_str, session_id=sess_id, scen_key=scen_key
    ):
        return None

    # Active Valentine's Day (and not Temporal Stasis)
    is_val, curr_year, _cal_date = _is_valentine_day_active(sess_id, session, current_day)
    if not is_val:
        return None

    # Rollback-safe year-keyed cap: max 1 approach per Valentine's Day
    cal_state = parse_calendar_state(session.get("calendar_state") or session.get("calendar_state_json"))
    recorded_years = cal_state.get("valentine_chocolate_approaches")
    if isinstance(recorded_years, Mapping) and str(curr_year) in recorded_years:
        return None

    user_id, char_id, player_name, player_gender, player_cha, player_hid, player_inv = _extract_lead_player_full(
        session, party
    )
    player_key = rg.player_person_key(char_id if char_id else None)
    roster = list(db.get_school_roster(sess_id) or [])
    if not roster:
        return None

    contacts = list(db.get_contacts(sess_id) or [])
    contacts_by_low: Dict[str, Dict[str, Any]] = {}
    for c in contacts:
        if isinstance(c, dict) and c.get("name"):
            contacts_by_low[str(c["name"]).strip().lower()] = c
        if isinstance(c, dict) and c.get("npc_id"):
            contacts_by_low.setdefault(str(c["npc_id"]).strip().lower(), c)

    dead_low = {
        str(d).strip().lower()
        for d in (session.get("dead_characters") or ())
        if str(d or "").strip()
    }

    partner_pool: List[Tuple[Dict[str, Any], int]] = []
    known_pool: List[Tuple[Dict[str, Any], int]] = []
    admirer_pool: List[Tuple[Dict[str, Any], int]] = []
    has_high_affinity_crush = False

    for student in roster:
        if not isinstance(student, dict):
            continue
        s_name = str(student.get("name") or "").strip()
        if not s_name:
            continue
        s_nid = str(student.get("npc_id") or s_name.lower().replace(" ", "_")).strip()
        contact = contacts_by_low.get(s_name.lower()) or contacts_by_low.get(s_nid.lower())
        if _is_hostile_or_family_student(
            sess_id,
            student,
            contact,
            player_name=player_name,
            player_key=player_key,
            player_household_id=player_hid,
            dead_low=dead_low,
            scen_key=scen_key,
        ):
            continue
        if not _matches_gender_preference(player_gender, str(student.get("gender") or "")):
            continue

        score = _contact_score(contact)
        entry = {
            "student": student,
            "contact": contact,
            "name": s_name,
            "npc_id": str((contact or {}).get("npc_id") or s_nid),
            "gender": str(student.get("gender") or ""),
            "role": str(student.get("role") or "Student"),
            "club": str(student.get("club") or ""),
            "score": score,
        }

        if _is_partner_to_player(sess_id, s_name, contact, player_key):
            has_high_affinity_crush = True
            partner_pool.append((entry, max(10, score + 20)))
        elif contact is not None:
            if score >= 45:
                has_high_affinity_crush = True
            known_pool.append((entry, max(5, score + 10)))
        else:
            admirer_pool.append((entry, 10))

    if not partner_pool and not known_pool and not admirer_pool:
        return None

    # Probability: 15% base + slight CHA/crush nudge (max 25%)
    cha_bonus = min(0.05, 0.01 * max(0, player_cha - 5))
    crush_bonus = 0.04 if has_high_affinity_crush else 0.0
    chance = min(VALENTINE_MAX_CHANCE, VALENTINE_BASE_CHANCE + cha_bonus + crush_bonus)

    turn_cnt = int(session.get("turn_count") or 0)
    seed_base = f"valentine_choco_approach:{sess_id}:{curr_year}:{current_day}:{turn_cnt}:{nid_str}"
    roll = rng_roll_override if rng_roll_override is not None else _det_float(seed_base)
    if roll >= chance:
        return None

    # Candidate selection: 70% existing school romantic partner / 30% rival drama;
    # otherwise 75% known positive-affinity classmate / 25% unintroduced secret admirer.
    is_partner_approach = False
    is_rival_admirer = False
    is_secret_admirer = False
    chosen: Dict[str, Any]

    if partner_pool:
        p_roll = partner_roll_override if partner_roll_override is not None else _det_float(f"{seed_base}:partner")
        if p_roll < 0.70 or (not known_pool and not admirer_pool):
            chosen = _weighted_pick(partner_pool, f"{seed_base}:pick_partner")
            is_partner_approach = True
        else:
            is_rival_admirer = True
            a_roll = admirer_roll_override if admirer_roll_override is not None else _det_float(f"{seed_base}:admirer")
            if known_pool and (not admirer_pool or a_roll >= 0.25):
                chosen = _weighted_pick(known_pool, f"{seed_base}:pick_rival_known")
            else:
                chosen = _weighted_pick(admirer_pool, f"{seed_base}:pick_rival_new")
                is_secret_admirer = True
    else:
        a_roll = admirer_roll_override if admirer_roll_override is not None else _det_float(f"{seed_base}:admirer")
        if known_pool and (not admirer_pool or a_roll >= 0.25):
            chosen = _weighted_pick(known_pool, f"{seed_base}:pick_known")
        elif admirer_pool:
            chosen = _weighted_pick(admirer_pool, f"{seed_base}:pick_new")
            is_secret_admirer = True
        else:
            chosen = _weighted_pick(known_pool, f"{seed_base}:pick_fallback")

    giver_name = chosen["name"]
    giver_npc_id = chosen["npc_id"]
    giver_score = int(chosen["score"])
    is_handmade = bool(is_partner_approach or giver_score >= 35)
    choc_name = "Handmade Valentine's Chocolate" if is_handmade else "Ribboned Valentine's Chocolate"

    # Auto-register unintroduced admirer in Contacts
    if chosen["contact"] is None:
        db.upsert_contact(
            sess_id,
            giver_npc_id,
            giver_name,
            character_id=char_id,
            gender=chosen["gender"],
            basic_info={"role": chosen["role"], "club": chosen["club"]},
            delta_score=2,
            scenario=scen_key,
        )

    # Grant real rollback-safe chocolate item
    choc_desc = (
        f"Warmly wrapped homemade truffles tied with ribbon—made especially for you by {giver_name} on Valentine's Day."
        if is_handmade
        else f"A crisp box of Valentine's chocolates tied with satin ribbon, gifted to you by {giver_name}."
    )
    choc_payload = serialize_item(
        {
            "name": choc_name,
            "description": choc_desc,
            "item_type": "Food",
            "tier": 2 if is_handmade else 3,
            "tags": ["festival_treat", "valentine_gift"],
            "taste_tags": ["sweet"],
            "purpose_tags": ["gift", "morale"],
            "effect_tags": ["morale_boost", "healing"],
            "hp_restore": 25 if is_handmade else 15,
            "mp_restore": 20 if is_handmade else 12,
            "social_affinity_bonus": 4 if is_handmade else 3,
            "from_npc": giver_name,
            "valentine_year": curr_year,
        }
    )
    if user_id:
        db.add_item(
            user_id,
            choc_name,
            "Food",
            choc_payload,
            force=True,
            character_id=char_id or None,
            session_id=sess_id,
        )

    # Mark year-keyed approach cap inside calendar_state (rollback-safe via turn snapshot)
    new_approaches = dict(recorded_years) if isinstance(recorded_years, Mapping) else {}
    new_approaches[str(curr_year)] = {
        "day": int(current_day),
        "giver": giver_name,
        "npc_id": giver_npc_id,
        "chocolate": choc_name,
    }
    cal_state["valentine_chocolate_approaches"] = new_approaches
    db.update_session(sess_id, calendar_state=cal_state)
    session["calendar_state"] = dict(cal_state)

    # Store pending interaction state for elevated affinity modifier & choice resolution
    st = _get_social_state(session)
    st["pending_valentine_approach"] = {
        "giver_name": giver_name,
        "giver_npc_id": giver_npc_id,
        "day": int(current_day),
        "year": curr_year,
        "is_handmade": is_handmade,
        "is_partner": is_partner_approach,
        "is_rival_admirer": is_rival_admirer,
        "is_secret_admirer": is_secret_admirer,
        "chocolate_name": choc_name,
        "affinity_multiplier": VALENTINE_AFFINITY_MULTIPLIER,
    }
    _persist_social_state(session)

    # Check if player already carries a gift/chocolate to reciprocate (excluding the one just granted)
    owned_gift = _find_reciprocate_gift_item(player_inv, exclude_name=choc_name)
    owned_gift_name = str(owned_gift.get("name") or "").strip() if owned_gift else ""

    if is_partner_approach:
        flirt_label = f"[CHA] Pull {giver_name} closer and tease them about how sweet they're being today"
        tone_desc = (
            f"{giver_name} (the player's romantic partner) catches up with a warm, flustered smile and presses a box of "
            f"{choc_name} into {player_name}'s hands, confessing they stayed up carefully preparing it just for today."
        )
    elif is_secret_admirer:
        flirt_label = f"[CHA] Smile close and tease {giver_name}—ask if they stayed up making it for you"
        tone_desc = (
            f"A shy classmate, {giver_name}, steps forward with rosy cheeks and holds out {choc_name} with both hands, "
            f"admitting softly they had been hoping to catch {player_name} alone for Valentine's Day."
        )
    elif is_rival_admirer:
        flirt_label = f"[CHA] Smile close and tease {giver_name}—ask if they stayed up making it for you"
        tone_desc = (
            f"{giver_name} boldly intercepts {player_name} in a quiet moment despite knowing {player_name} is already spoken for, "
            f"offering {choc_name} with a hopeful, slightly nervous grin and saying they just couldn't let Valentine's pass without giving it."
        )
    else:
        flirt_label = f"[CHA] Smile close and tease {giver_name}—ask if they stayed up making it for you"
        tone_desc = (
            f"{giver_name} catches up with {player_name} and holds out {choc_name}, smiling warmly as they ask if "
            f"{player_name} has a minute to accept a Valentine's gift."
        )

    recip_label = (
        f"[CHA] Return the favor by handing {giver_name} your own {owned_gift_name}"
        if owned_gift_name
        else f"[CHA] Express heartfelt thanks and ask {giver_name} to walk home or grab cocoa after school"
    )

    choices: List[Dict[str, Any]] = [
        {
            "label": f"Accept the chocolate warmly, thank {giver_name}, and share a piece together",
            "stat": "NONE",
            "requirement": 0,
            "intent": "hs_campus_event_action",
            "hs_event_action": "valentine_share_warm",
            "giver_name": giver_name,
            "giver_npc_id": giver_npc_id,
        },
        {
            "label": flirt_label,
            "stat": "CHA",
            "requirement": 7,
            "intent": "hs_campus_event_action",
            "hs_event_action": "valentine_flirt_homemade",
            "giver_name": giver_name,
            "giver_npc_id": giver_npc_id,
        },
        {
            "label": recip_label,
            "stat": "CHA",
            "requirement": 6,
            "intent": "hs_campus_event_action",
            "hs_event_action": "valentine_reciprocate_invite",
            "giver_name": giver_name,
            "giver_npc_id": giver_npc_id,
            "reciprocate_item_name": owned_gift_name,
        },
        {
            "label": f"Thank {giver_name} kindly and accept the chocolate with warm, friendly gratitude",
            "stat": "NONE",
            "requirement": 0,
            "intent": "hs_campus_event_action",
            "hs_event_action": "valentine_polite_platonic",
            "giver_name": giver_name,
            "giver_npc_id": giver_npc_id,
        },
    ]

    directive = (
        f"[VALENTINE'S DAY CHOCOLATE APPROACH]:\n"
        f"- {tone_desc}\n"
        f"- {player_name} has already received '{choc_name}' in their inventory.\n"
        f"- End the narration right in the middle of the conversation as {giver_name} awaits {player_name}'s reaction!"
    )
    callout = f"Received {choc_name} from {giver_name}!"
    return {
        "event_type": "valentine_chocolate_approach",
        "giver_name": giver_name,
        "giver_npc_id": giver_npc_id,
        "chocolate_name": choc_name,
        "is_handmade": is_handmade,
        "is_partner": is_partner_approach,
        "is_rival_admirer": is_rival_admirer,
        "is_secret_admirer": is_secret_admirer,
        "dialogue_partners": [giver_name],
        "directive": directive,
        "callout": callout,
        "choices": choices,
    }


def resolve_valentine_chocolate_action(
    session: Dict[str, Any],
    party: Optional[Sequence[Any]],
    action: Mapping[str, Any],
    succeeded: bool,
) -> Dict[str, Any]:
    """Resolve one of the 4 special Valentine's Day chocolate approach interaction options."""
    sess_id = int(session.get("id") or 0)
    st = _get_social_state(session)
    pending = st.pop("pending_valentine_approach", None) or {}
    _persist_social_state(session)

    user_id, char_id, player_name, _p_gen, _p_cha, _p_hid, _inv = _extract_lead_player_full(session, party)
    giver_name = str(action.get("giver_name") or pending.get("giver_name") or "your classmate").strip()
    giver_npc_id = str(action.get("giver_npc_id") or pending.get("giver_npc_id") or giver_name.lower().replace(" ", "_"))
    hs_act = str(action.get("hs_event_action") or "valentine_share_warm").strip()
    is_handmade = bool(pending.get("is_handmade"))
    is_partner = bool(pending.get("is_partner"))
    recip_item_name = str(action.get("reciprocate_item_name") or "").strip()

    delta = 6
    gift_bonus_applied = 0
    consumed_gift = False
    directive = ""

    if hs_act == "valentine_share_warm":
        delta = 7 if (is_partner or is_handmade) else 6
        directive = (
            f"[VALENTINE CHOCOLATE SHARED]: {player_name} accepts the chocolate warmly and shares a piece with "
            f"{giver_name}, turning the hallway pause into a genuinely sweet moment."
        )
    elif hs_act == "valentine_flirt_homemade":
        if succeeded:
            delta = 9
            directive = (
                f"[VALENTINE FLIRTATION LANDED]: {player_name}'s playful teasing makes {giver_name} blush bright crimson; "
                f"they laugh shyly and linger closer, clearly thrilled their effort landed."
            )
        else:
            delta = 2
            directive = (
                f"[VALENTINE TEASE — AMUSED RECOVERY]: {giver_name} flusters playfully and playfully waves off "
                f"{player_name}'s teasing line, still grinning fondly despite the awkward charm."
            )
    elif hs_act == "valentine_reciprocate_invite":
        if recip_item_name and user_id and sess_id:
            removed = db.remove_item_by_name(
                user_id,
                recip_item_name,
                character_id=char_id or None,
                session_id=sess_id,
            )
            if removed:
                consumed_gift = True
                try:
                    from mechanics.system.calendar_context import claim_calendar_gift_bonus_for_session

                    g_res = claim_calendar_gift_bonus_for_session(
                        sess_id,
                        session,
                        giver_name,
                        is_disliked=False,
                        persist_db=True,
                    )
                    gift_bonus_applied = int(g_res.get("bonus") or 3)
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    gift_bonus_applied = 3
        if consumed_gift:
            delta = min(18, 9 + gift_bonus_applied)
            directive = (
                f"[MUTUAL VALENTINE EXCHANGE]: {giver_name} gasps in delighted surprise as {player_name} hands over "
                f"'{recip_item_name}' right back—a heartfelt mutual Valentine's gift exchange!"
            )
        elif succeeded:
            delta = 8
            directive = (
                f"[VALENTINE INVITE ACCEPTED]: {giver_name}'s eyes light up as they happily agree to walk home or share "
                f"hot cocoa after school with {player_name}."
            )
        else:
            delta = 4
            directive = (
                f"[VALENTINE INVITE — RAIN CHECK]: {giver_name} smiles apologetically, saying their schedule is packed "
                f"right after the bell, though they warmly promise to make it up to {player_name} soon."
            )
    else:  # valentine_polite_platonic
        delta = 3
        directive = (
            f"[VALENTINE POLITE ACCEPTANCE]: {player_name} thanks {giver_name} genuinely while keeping the mood warm "
            f"and friendly; {giver_name} smiles warmly, clearly glad the gift was appreciated."
        )

    if sess_id and delta:
        db.upsert_contact(sess_id, giver_npc_id, giver_name, character_id=char_id, delta_score=delta)
        if char_id != 0:
            db.upsert_contact(sess_id, giver_npc_id, giver_name, character_id=0, delta_score=delta)

    return {
        "giver_name": giver_name,
        "affinity_delta": delta,
        "consumed_gift": consumed_gift,
        "gift_bonus": gift_bonus_applied,
        "dialogue_partners": [giver_name],
        "directive": directive,
    }


def apply_valentine_pending_affinity_multiplier(
    session: Dict[str, Any],
    npc_name: str,
    delta: int,
    reasons: List[str],
    *,
    persist_db: bool = True,
) -> Tuple[int, bool]:
    """Boost positive freeform/custom replies matching an active Valentine chocolate approach.

    Returns `(updated_delta, consumed_pending)`.
    """
    if not isinstance(session, dict) or not npc_name:
        return delta, False
    st = _get_social_state(session)
    pending = st.get("pending_valentine_approach")
    if not isinstance(pending, Mapping):
        return delta, False
    curr_day = int(session.get("current_day") or 1)
    if int(pending.get("day") or 0) != curr_day:
        return delta, False
    giver_name = str(pending.get("giver_name") or "").strip().lower()
    if not giver_name or npc_name.strip().lower() != giver_name:
        return delta, False

    mult = float(pending.get("affinity_multiplier") or VALENTINE_AFFINITY_MULTIPLIER)
    new_delta = delta
    if delta > 0:
        new_delta = min(18, max(4, round(delta * mult)))
        reasons.append(f"Valentine's Day chocolate exchange boost ({mult:.2f}x)")
    st.pop("pending_valentine_approach", None)
    if persist_db:
        _persist_social_state(session)
    return new_delta, True


__all__ = [
    "VALENTINE_AFFINITY_MULTIPLIER",
    "VALENTINE_EVENT_ID",
    "apply_valentine_pending_affinity_multiplier",
    "evaluate_valentine_chocolate_approach",
    "resolve_valentine_chocolate_action",
]
