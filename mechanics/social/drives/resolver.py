"""Layer-2 NPC in-scene drive eligibility, deterministic seeding, mid-scene promotion, and decline handling."""
from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
import sqlite3
from typing import Any

import db
from mechanics.characters.physical_state.venues_barriers import is_discreet_venue, is_private_venue
from mechanics.characters.races import is_folklore_beast_race
from mechanics.characters.rosters.origin_mode import is_child_player_profile
from mechanics.characters.rosters.roster_tags import is_child_record
from mechanics.intimacy import (
    compute_with_you_comfort,
    normalize_demeanor_id,
    normalize_dynamic_id,
    normalize_openness_tier,
    resolve_openness_contrast,
)
from mechanics.social.relationships import relationship_graph as rg
from mechanics.social.relationships.relationships_engine import is_contact_eligible
from mechanics.world.events.anomalous import is_anomalous_scene_entity

from .constants import (
    COMPANION_HAZARD_CAMP_RE,
    COMPANION_HAZARD_RE,
    COMPANION_ROAD_RE,
    COMPANION_SAFE_HAVEN_RE,
    COMPANION_URGENT_RE,
    CONFESSION_BID_MIN_AFFINITY,
    CONFESSION_DECLINE_COMPOSURE_DIP,
    CONFESSION_DECLINE_COOLDOWN_DAYS,
    DRIVE_AFFINITY_THRESHOLDS,
    DRIVE_HEAT_MAX,
    DRIVE_LUSTFUL_HEAT_THRESHOLD_DEFAULT,
    DRIVE_LUSTFUL_HEAT_THRESHOLD_EAGER,
    DRIVE_STATES,
    DRIVE_WANTS_ROMANCE_HEAT_THRESHOLD,
    DYNAMIC_DRIVE_WEIGHTS,
    EAGER_LUSTFUL_DYNAMIC_IDS,
    EAGER_LUSTFUL_OPENNESS_TIERS,
    HOUSEHOLD_KIN_ROLES,
    KIN_TABOO_ROLE_RE,
    KIN_TABOO_TIE_TYPES,
    NON_FLIRT_ROLE_RE,
    OPENNESS_ARRIVAL_BASE,
    PHONE_PRIME_ARRIVAL_BONUS,
    ROMANTIC_TRACK_ALIASES,
    S0_SOCIAL_DRIVES,
    SUPPRESSING_COMPOSURE_STATES,
    VISIBLE_DRIVE_STATES,
    is_combat_or_live_enemies as _is_combat_or_live_enemies,
    parse_json_mapping as _parse_json_mapping,
    safe_int as _safe_int,
)
from .initiative import resolve_npc_initiative, select_spotlight_partner


def _resolve_player_identity(
    player_char: Mapping[str, Any] | None,
    session: Mapping[str, Any] | None,
) -> tuple[str, bool]:
    p_char = dict(player_char) if isinstance(player_char, Mapping) else {}
    sess = dict(session) if isinstance(session, Mapping) else {}
    player_name = str(p_char.get("name") or sess.get("player_name") or "").strip()
    is_child = is_child_player_profile(sess, p_char)
    if not is_child and p_char.get("age") not in (None, "", "None", "Unknown"):
        raw_age = _safe_int(p_char.get("age"), default=99)
        if 0 < raw_age < 18:
            is_child = True
    return player_name, is_child


def _is_anomalous_or_nonsapient(
    contact: Mapping[str, Any],
    basic: Mapping[str, Any],
    app: Mapping[str, Any],
    session: Mapping[str, Any],
) -> bool:
    if is_anomalous_scene_entity(dict(contact), session=dict(session) if session else None):
        return True
    if bool(
        contact.get("is_patron_entity")
        or contact.get("is_astral_communion")
        or basic.get("is_patron_entity")
    ):
        return True
    for raw_tag in (contact.get("anomalous_npc_tag"), basic.get("anomalous_npc_tag")):
        if str(raw_tag or "").strip().lower() in ("anomaly", "anomaly_entity"):
            return True
    if bool(contact.get("is_non_sapient") or basic.get("is_non_sapient")):
        return True
    sap = str(contact.get("sapience") or basic.get("sapience") or "").strip().lower()
    if sap in ("non_sapient", "non-sapient", "instinctual"):
        return True
    race = str(
        contact.get("race")
        or basic.get("race")
        or app.get("kitsune_form")
        or app.get("ghoul_form")
        or ""
    ).strip()
    if race and is_folklore_beast_race(race):
        return True
    return False


def _is_same_as_player(partner_name: str, player_name: str) -> bool:
    clean = str(partner_name or "").strip().lower()
    if not clean:
        return False
    if rg.is_player_person_key(clean):
        return True
    if player_name and clean == player_name.strip().lower():
        return True
    return False


def _is_kin_to_player(
    contact: Mapping[str, Any],
    basic: Mapping[str, Any],
    relations: Mapping[str, Any],
    *,
    session_id: int = 0,
    person_key: str = "",
    conn: Any = None,
) -> bool:
    for flag_src in (contact, basic):
        if any(
            bool(flag_src.get(k))
            for k in ("is_player_kin", "is_household_member", "is_adult_family", "is_family")
        ):
            return True

    for hh_src in (contact, basic):
        hh_role = str(hh_src.get("household_role") or "").strip().lower()
        if hh_role in HOUSEHOLD_KIN_ROLES:
            return True

    kin_texts = (
        contact.get("relationship_to_player"),
        basic.get("relationship_to_player"),
        contact.get("kinship"),
        basic.get("kinship"),
        contact.get("family_role"),
        basic.get("family_role"),
        relations.get("player_kinship"),
        relations.get("kinship_to_player"),
    )
    for raw_k in kin_texts:
        txt = str(raw_k or "").strip().lower()
        if not txt or txt in ("spouse", "husband", "wife"):
            continue
        if KIN_TABOO_ROLE_RE.search(txt):
            return True

    if session_id and person_key:
        try:
            ties = rg.get_ties(session_id, person_key, active_only=True, conn=conn) or []
            for t in ties:
                other_k = str(t.get("other_person_key") or "").strip().lower()
                if not rg.is_player_person_key(other_k):
                    continue
                ttype = str(t.get("tie_type") or "").strip().lower()
                if ttype in KIN_TABOO_TIE_TYPES:
                    return True
            if rg.is_incestuous(session_id, "player", person_key, conn=conn):
                return True
        except sqlite3.Error:
            pass
    return False


def _is_party_companion(contact: Mapping[str, Any], session: Mapping[str, Any]) -> bool:
    if bool(contact.get("is_party_member") or contact.get("in_party")):
        return True
    if str(contact.get("stage_role") or "").strip().lower() == "party_companion":
        return True

    c_names: set[str] = set()
    for raw_id in (contact.get("name"), contact.get("npc_id"), contact.get("npc_key")):
        s = str(raw_id or "").strip().lower()
        if s:
            c_names.add(s)
            c_names.add(db.canon_social_npc_id(s))
    if not c_names:
        return False

    for entry in (session.get("party_npcs") or []):
        if isinstance(entry, Mapping):
            e_vals = (entry.get("name"), entry.get("npc_id"), entry.get("npc_key"))
        else:
            e_vals = (entry,)
        for ev in e_vals:
            es = str(ev or "").strip().lower()
            if es and (es in c_names or db.canon_social_npc_id(es) in c_names):
                return True
    return False


def _is_companion_suppressed_by_context(
    session: Mapping[str, Any],
    composure_state: str,
    *,
    is_private_venue_now: bool = False,
) -> bool:
    if _is_combat_or_live_enemies(session):
        return True
    if any(
        bool(session.get(k))
        for k in ("urgent_travel", "in_urgent_travel", "is_urgent_road_travel", "travel_urgency")
    ):
        return True
    if composure_state == "focus_on_road":
        return True

    loc_str = str(session.get("current_location") or session.get("location") or "").strip()
    node_id = str(session.get("current_node_id") or session.get("node_id") or "").strip()
    loc_low = f"{loc_str} {node_id}".lower().strip()
    if not loc_low:
        return False
    if COMPANION_URGENT_RE.search(loc_low):
        return True
    if COMPANION_HAZARD_CAMP_RE.search(loc_low):
        return True
    if COMPANION_HAZARD_RE.search(loc_low):
        return True
    if (
        is_private_venue_now
        or is_private_venue(loc_str)
        or (node_id and is_discreet_venue(loc_str, node_id))
        or COMPANION_SAFE_HAVEN_RE.search(loc_low)
    ):
        return False
    if COMPANION_ROAD_RE.search(loc_low):
        return True
    return False


def _extract_existing_partner_and_affair(
    contact: Mapping[str, Any],
    relations: Mapping[str, Any],
    *,
    player_name: str,
    existing_partner_name: str,
    has_affair_with_player: bool,
    session_id: int = 0,
    person_key: str = "",
    conn: Any = None,
) -> tuple[str, bool]:
    partner_name = str(existing_partner_name or "").strip()
    affair = bool(has_affair_with_player)

    rom = relations.get("romance") if isinstance(relations.get("romance"), Mapping) else {}
    if not partner_name:
        curr_p = rom.get("current_partner") or relations.get("current_partner")
        if isinstance(curr_p, Mapping):
            partner_name = str(curr_p.get("name") or curr_p.get("person_key") or "").strip()
        elif isinstance(curr_p, str):
            partner_name = curr_p.strip()

    if not affair:
        sec_p = rom.get("secret_partner") or relations.get("secret_partner")
        if isinstance(sec_p, Mapping):
            sec_name = str(sec_p.get("person_key") or sec_p.get("name") or "").strip()
            if _is_same_as_player(sec_name, player_name):
                affair = True

    if session_id and person_key:
        try:
            if not partner_name:
                db_partner = rg.get_current_partner(session_id, person_key, conn=conn)
                if isinstance(db_partner, Mapping):
                    p_cand = str(db_partner.get("person_key") or db_partner.get("name") or "").strip()
                    if p_cand and not _is_same_as_player(p_cand, player_name):
                        partner_name = str(db_partner.get("name") or p_cand).strip()
            if not affair:
                for aff_row in (rg.get_secret_affairs(session_id, person_key, conn=conn) or []):
                    a_cand = str(aff_row.get("person_key") or aff_row.get("name") or "").strip()
                    if _is_same_as_player(a_cand, player_name):
                        affair = True
                        break
        except sqlite3.Error:
            pass

    if _is_same_as_player(partner_name, player_name):
        partner_name = ""

    return partner_name, affair


def _role_allows_romantic_confession(
    contact: Mapping[str, Any],
    basic: Mapping[str, Any],
    *,
    scen_key: str,
    session: Mapping[str, Any],
    session_id: int,
) -> bool:
    role_parts = [
        str(contact.get("role") or ""),
        str(contact.get("occupation") or ""),
        str(contact.get("grade") or ""),
        str(basic.get("role") or ""),
        str(basic.get("occupation") or ""),
        str(basic.get("grade") or ""),
    ]
    joined_role = " ".join(p for p in role_parts if p).strip().lower()
    if NON_FLIRT_ROLE_RE.search(joined_role):
        return False
    target_ref: str | dict[str, Any] = dict(contact) if contact.get("name") else str(contact.get("npc_id") or "")
    return bool(
        is_contact_eligible(
            target_ref,
            role=joined_role,
            scenario=scen_key,
            session_id=session_id,
            preloaded_session=dict(session) if session else None,
            skip_session_lookup=not bool(session_id),
        )
    )


def _evaluate_eligibility_core(
    contact: Mapping[str, Any],
    *,
    player_char: Mapping[str, Any] | None,
    session: Mapping[str, Any] | None,
    composure_row: Mapping[str, Any] | None = None,
    existing_partner_name: str = "",
    has_affair_with_player: bool = False,
    is_private_venue_now: bool = False,
    desire_room_mode: bool = False,
    session_id: int = 0,
    conn: Any = None,
) -> dict[str, Any]:
    c_dict = dict(contact) if isinstance(contact, Mapping) else {}
    sess = dict(session) if isinstance(session, Mapping) else {}
    p_char = dict(player_char) if isinstance(player_char, Mapping) else {}
    comp = dict(composure_row) if isinstance(composure_row, Mapping) else {}

    basic = _parse_json_mapping(c_dict.get("basic_info") or c_dict.get("basic_info_json"))
    app = _parse_json_mapping(c_dict.get("appearance") or c_dict.get("appearance_json"))
    relations = _parse_json_mapping(c_dict.get("relations") or c_dict.get("relations_json"))

    scen_key = str(sess.get("scenario") or c_dict.get("scenario") or "fantasy").strip()
    npc_name = str(c_dict.get("name") or "").strip()
    raw_npc_id = str(c_dict.get("npc_id") or c_dict.get("npc_key") or npc_name).strip()
    person_key = rg.canonical_person_key(npc_name or raw_npc_id) if (npc_name or raw_npc_id) else ""
    player_name, is_child_player = _resolve_player_identity(p_char, sess)

    score = _safe_int(
        c_dict.get("relationship_score")
        if c_dict.get("relationship_score") is not None
        else (
            c_dict.get("affinity_score")
            if c_dict.get("affinity_score") is not None
            else c_dict.get("score")
        ),
        default=0,
    )
    raw_track = str(c_dict.get("relationship_track") or c_dict.get("track") or "platonic").strip().lower()
    is_romantic_track = raw_track in ROMANTIC_TRACK_ALIASES

    openness_raw = app.get("erotic_openness") or app.get("openness") or c_dict.get("openness") or "moderate"
    openness = normalize_openness_tier(openness_raw)
    demeanor = normalize_demeanor_id(app.get("intimate_demeanor") or app.get("demeanor") or "", default="tender")
    dynamic = normalize_dynamic_id(app.get("intimate_dynamic") or app.get("dynamic") or "", default="reciprocal")

    shared_count = max(
        0,
        _safe_int(
            (c_dict.get("shared_intimacy_stats") or {}).get("shared_encounters")
            if isinstance(c_dict.get("shared_intimacy_stats"), Mapping)
            else None,
            default=len(c_dict.get("gameplay_intimate_events") or []),
        ),
    )
    if app.get("had_first_time_with_player"):
        shared_count = max(shared_count, 1)

    disposition = str(c_dict.get("disposition") or basic.get("disposition") or "").strip().lower()
    clear_the_air = bool(
        _safe_int(comp.get("clear_the_air_required") if "clear_the_air_required" in comp else c_dict.get("clear_the_air_required"), 0) == 1
    )
    comp_state = str(comp.get("composure_state") or c_dict.get("composure_state") or "composed").strip().lower()

    ic_exp = str(app.get("intercourse_experience") or app.get("predetermined_intercourse") or "").strip().lower()
    is_hostile = disposition == "hostile" or score < 0

    partner_other, affair_with_player = _extract_existing_partner_and_affair(
        c_dict,
        relations,
        player_name=player_name,
        existing_partner_name=existing_partner_name,
        has_affair_with_player=has_affair_with_player,
        session_id=session_id,
        person_key=person_key,
        conn=conn,
    )
    effective_romantic = is_romantic_track or affair_with_player

    comfort = compute_with_you_comfort(
        openness,
        relationship_score=score,
        relationship_track="romantic" if effective_romantic else "platonic",
        shared_intimate_count=shared_count,
        is_hostile=is_hostile,
    )
    contrast = resolve_openness_contrast(
        openness,
        demeanor,
        dynamic,
        intercourse_experience=ic_exp,
        shared_intimate_count=shared_count,
        comfort_stage=comfort["stage"],
    )

    # Hard exclusions (Spec §4.3 & §1.4)
    exclusion_reason = ""
    if is_child_record(c_dict, scen_key=scen_key):
        exclusion_reason = "child_npc"
    elif is_child_player:
        exclusion_reason = "child_player"
    elif _is_anomalous_or_nonsapient(c_dict, basic, app, sess):
        exclusion_reason = "anomaly_or_nonsapient"
    elif is_hostile:
        exclusion_reason = "hostile"
    elif clear_the_air or comp_state in SUPPRESSING_COMPOSURE_STATES or comp_state == "focus_on_road":
        exclusion_reason = "composure_gated"
    elif _is_kin_to_player(c_dict, basic, relations, session_id=session_id, person_key=person_key, conn=conn):
        exclusion_reason = "kin_taboo"

    hard_excluded = bool(exclusion_reason)

    # Fidelity gate (Spec §4.3; bypassed inside Room of Desires dream sandbox)
    fidelity_blocked = (
        False
        if desire_room_mode
        else bool(partner_other and openness != "shameless" and not affair_with_player)
    )

    # Companion & combat context gate (Spec §4.3)
    is_companion = _is_party_companion(c_dict, sess)
    combat_suppressed = _is_combat_or_live_enemies(sess)
    companion_suppressed = (
        _is_companion_suppressed_by_context(sess, comp_state, is_private_venue_now=is_private_venue_now)
        if is_companion
        else False
    )

    # Openness-tiered platonic vs romantic thresholds
    allow_wants_romance = False
    allow_lustful = False
    if not hard_excluded and not fidelity_blocked and not companion_suppressed and not combat_suppressed:
        thresholds = DRIVE_AFFINITY_THRESHOLDS[openness]
        if effective_romantic:
            wants_req = _safe_int(thresholds["wants_romance_romantic"], 0)
            allow_wants_romance = score >= wants_req
            if openness == "prude":
                allow_lustful = comfort["stage"] in ("warming_up", "trusting_private") or (
                    shared_count >= 1 and score >= 25
                )
            else:
                lust_req = _safe_int(thresholds["lustful_romantic"], 60)
                allow_lustful = (
                    score >= lust_req
                    or shared_count >= 1
                    or comfort["stage"] in ("warming_up", "trusting_private")
                )
        else:
            wants_req = _safe_int(thresholds["wants_romance_platonic"], 75)
            allow_wants_romance = score >= wants_req
            if openness == "prude":
                allow_lustful = False
            elif openness == "moderate":
                allow_lustful = shared_count >= 1 and score >= 25
            else:
                lust_plat = _safe_int(thresholds["lustful_platonic"], 85)
                allow_lustful = score >= lust_plat or (shared_count >= 1 and score >= 25)

    allow_afterglow = bool(not hard_excluded and not companion_suppressed and not combat_suppressed)
    allow_confession_bid = bool(
        allow_wants_romance
        and not is_romantic_track
        and not partner_other
        and not affair_with_player
        and score >= CONFESSION_BID_MIN_AFFINITY
        and _role_allows_romantic_confession(
            c_dict, basic, scen_key=scen_key, session=sess, session_id=session_id
        )
    )

    return {
        "allow_wants_romance": allow_wants_romance,
        "allow_lustful": allow_lustful,
        "allow_afterglow": allow_afterglow,
        "allow_confession_bid": allow_confession_bid,
        "allow_s0_romantic_spark": bool(
            not hard_excluded
            and not fidelity_blocked
            and not companion_suppressed
            and not combat_suppressed
            and (
                allow_wants_romance
                or (
                    not partner_other
                    and score >= 35
                    and _role_allows_romantic_confession(
                        c_dict, basic, scen_key=scen_key, session=sess, session_id=session_id
                    )
                )
            )
        ),
        "hard_excluded": hard_excluded,
        "exclusion_reason": exclusion_reason or ("fidelity_partnered" if fidelity_blocked else ""),
        "fidelity_blocked": fidelity_blocked,
        "is_companion": is_companion,
        "companion_suppressed": companion_suppressed,
        "combat_suppressed": combat_suppressed,
        "openness": openness,
        "demeanor": demeanor,
        "dynamic": dynamic,
        "comfort_stage": comfort["stage"],
        "contrast": contrast,
        "is_romantic_track": is_romantic_track,
        "shared_intimate_count": shared_count,
        "affinity": score,
        "existing_partner_name": partner_other,
        "has_affair_with_player": affair_with_player,
    }


def evaluate_drive_eligibility(
    contact: dict[str, Any],
    *,
    player_char: dict[str, Any],
    session: dict[str, Any],
    composure_row: dict[str, Any] | None = None,
    existing_partner_name: str = "",
    has_affair_with_player: bool = False,
    is_private_venue_now: bool = False,
    desire_room_mode: bool = False,
    conn: Any = None,
) -> dict[str, Any]:
    """Evaluate hard safety, fidelity, track-affinity, and companion context gates for an NPC's drives."""
    sid = _safe_int(session.get("id") if isinstance(session, Mapping) else 0, 0)
    return _evaluate_eligibility_core(
        contact,
        player_char=player_char,
        session=session,
        composure_row=composure_row,
        existing_partner_name=existing_partner_name,
        has_affair_with_player=has_affair_with_player,
        is_private_venue_now=is_private_venue_now,
        desire_room_mode=desire_room_mode,
        session_id=sid,
        conn=conn,
    )


def _roll_s0_drive(
    session_id: int,
    current_day: int,
    block_key: str,
    npc_id: str,
    *,
    affinity: int,
    allow_romantic_spark: bool,
    exclusion_reason: str,
) -> str:
    if exclusion_reason in ("hostile", "anomaly_or_nonsapient", "composure_gated"):
        return "none"
    pool: list[str] = ["curiosity", "companionship", "restless_activity"]
    if affinity >= 45:
        pool.append("confiding")
    if allow_romantic_spark:
        pool.append("romantic_spark")
    if not pool:
        return S0_SOCIAL_DRIVES[0]
    digest = hashlib.md5(f"s0_drive:{session_id}:{current_day}:{block_key}:{npc_id}".encode("utf-8")).hexdigest()
    return pool[int(digest[:8], 16) % len(pool)]


def _compute_arrival_probabilities(
    elig: Mapping[str, Any],
    *,
    phone_prime: str,
    is_private_venue_now: bool,
    is_on_date: bool,
    days_since_last_intimacy: int | None,
) -> tuple[float, float]:
    openness = str(elig.get("openness") or "moderate")
    dynamic = str(elig.get("dynamic") or "reciprocal")
    affinity = _safe_int(elig.get("affinity"), 0)
    is_rom = bool(elig.get("is_romantic_track") or elig.get("has_affair_with_player"))
    contrast = elig.get("contrast") if isinstance(elig.get("contrast"), Mapping) else {}

    base_op = OPENNESS_ARRIVAL_BASE.get(openness, OPENNESS_ARRIVAL_BASE["moderate"])
    dyn_w = DYNAMIC_DRIVE_WEIGHTS.get(dynamic, DYNAMIC_DRIVE_WEIGHTS["reciprocal"])

    p_wants = base_op["wants_romance"] + dyn_w["wants_romance"]
    p_lust = base_op["lustful"] + dyn_w["lustful"]

    if affinity >= 150:
        p_wants += 0.12
        p_lust += 0.14
    elif affinity >= 100:
        p_wants += 0.08
        p_lust += 0.10
    elif affinity >= 60:
        p_wants += 0.04
        p_lust += 0.04

    if is_rom:
        p_wants += 0.14
        p_lust += 0.10
    if is_on_date:
        p_wants += 0.25
        p_lust += 0.18
    if is_private_venue_now:
        p_lust += 0.12
        if contrast.get("archetype") == "hidden_fire" and contrast.get("mechanical_active"):
            p_lust += 0.12
    if days_since_last_intimacy is not None and _safe_int(days_since_last_intimacy, 0) >= 3:
        p_lust += min(0.15, _safe_int(days_since_last_intimacy, 0) * 0.03)

    prime_bonus = PHONE_PRIME_ARRIVAL_BONUS.get(phone_prime, PHONE_PRIME_ARRIVAL_BONUS["none"])
    p_wants += prime_bonus["wants_romance"]
    p_lust += prime_bonus["lustful"]
    if phone_prime == "flirt":
        p_lust = max(0.0, p_lust - 0.10)

    if not elig.get("allow_lustful"):
        p_lust = 0.0
    if not elig.get("allow_wants_romance"):
        p_wants = 0.0

    if phone_prime == "flirt" and elig.get("allow_wants_romance"):
        p_wants = min(0.90, max(0.0, p_wants))
        p_lust = min(max(0.0, 0.92 - p_wants), max(0.0, p_lust))
    else:
        p_lust = min(0.90, max(0.0, p_lust))
        p_wants = min(max(0.0, 0.92 - p_lust), max(0.0, p_wants))
    return p_wants, p_lust


def resolve_or_seed_npc_drive(
    session_id: int,
    contact: dict[str, Any],
    *,
    player_char: dict[str, Any],
    session: dict[str, Any],
    current_day: int,
    block_key: str,
    composure_row: dict[str, Any] | None = None,
    existing_partner_name: str = "",
    has_affair_with_player: bool = False,
    is_private_venue_now: bool = False,
    is_on_date: bool = False,
    days_since_last_intimacy: int | None = None,
    desire_room_mode: bool = False,
    eligibility: Mapping[str, Any] | None = None,
    conn: Any = None,
    persist: bool = True,
) -> dict[str, Any]:
    """Resolve existing same-block drive state or deterministically seed a fresh per-(day, block_key) drive."""
    sid = _safe_int(session_id, 0)
    cur_day = max(1, _safe_int(current_day, 1))
    cur_block = str(block_key or "afternoon").strip() or "afternoon"
    c_dict = dict(contact) if isinstance(contact, Mapping) else {}
    npc_key_raw = str(c_dict.get("npc_id") or c_dict.get("npc_key") or c_dict.get("name") or "").strip()
    npc_id = db.canon_social_npc_id(npc_key_raw)

    existing: dict[str, Any] = {}
    eff_comp = composure_row
    if isinstance(composure_row, Mapping):
        raw_ds = composure_row.get("drive_state_json")
        if isinstance(raw_ds, dict):
            existing = dict(raw_ds)
        elif isinstance(raw_ds, str) and raw_ds.strip():
            try:
                parsed_ds = json.loads(raw_ds)
                if isinstance(parsed_ds, dict):
                    existing = parsed_ds
            except Exception:
                existing = {}
    elif sid > 0 and npc_id:
        existing = db.get_npc_drive_state(sid, npc_id, conn=conn) or {}
        eff_comp = db.get_npc_social_composure(sid, npc_id, conn=conn)

    if isinstance(eligibility, Mapping) and eligibility:
        elig = dict(eligibility)
    else:
        elig = _evaluate_eligibility_core(
            c_dict,
            player_char=player_char,
            session=session,
            composure_row=eff_comp,
            existing_partner_name=existing_partner_name,
            has_affair_with_player=has_affair_with_player,
            is_private_venue_now=is_private_venue_now,
            desire_room_mode=desire_room_mode,
            session_id=sid,
            conn=conn,
        )

    prime_kind = str(existing.get("phone_prime") or "none").strip().lower()
    if prime_kind not in ("flirt", "spicy", "meetup"):
        prime_kind = "none"
    prime_day = _safe_int(existing.get("phone_prime_day"), 0)
    prime_active = bool(
        prime_kind != "none"
        and prime_day > 0
        and (
            prime_day == cur_day
            or (prime_kind == "meetup" and 0 <= (cur_day - prime_day) <= 1)
        )
    )
    eff_prime = prime_kind if prime_active else "none"
    prime_token = f"{prime_day}:{prime_kind}" if prime_active else ""

    prev_day = _safe_int(existing.get("day"), 0)
    prev_block = str(existing.get("block_key") or "").strip()
    prev_state = str(existing.get("state") or "").strip().lower()
    conf_cool_day = _safe_int(existing.get("confession_cooldown_until_day"), 0)
    last_bid_turn = _safe_int(existing.get("last_bid_turn"), 0)

    same_block_seeded = prev_day == cur_day and prev_block == cur_block and prev_state in DRIVE_STATES
    fresh_prime_unapplied = bool(
        prime_active
        and str(existing.get("phone_prime_consumed") or "") != prime_token
        and str(existing.get("cooldown_until_block") or "") != cur_block
    )

    if same_block_seeded and not (fresh_prime_unapplied and prev_state == "neutral"):
        state = prev_state
        heat = max(0, min(DRIVE_HEAT_MAX, _safe_int(existing.get("heat"), 0)))
        cool_block = str(existing.get("cooldown_until_block") or "")
        s0_drive = str(existing.get("s0_drive") or "none")
        if s0_drive == "romantic_spark" and not elig["allow_s0_romantic_spark"]:
            s0_drive = _roll_s0_drive(
                sid, cur_day, cur_block, npc_id,
                affinity=elig["affinity"],
                allow_romantic_spark=False,
                exclusion_reason=elig["exclusion_reason"],
            )
        if state == "lustful" and not elig["allow_lustful"]:
            state = "wants_romance" if elig["allow_wants_romance"] else "neutral"
        if state == "wants_romance" and not elig["allow_wants_romance"]:
            state = "neutral"
        if state == "afterglow" and not elig["allow_afterglow"]:
            state = "neutral"

        if state == "neutral":
            resolved_heat = (
                min(heat, 30)
                if state != prev_state
                else min(heat, DRIVE_WANTS_ROMANCE_HEAT_THRESHOLD - 1)
            )
        else:
            resolved_heat = heat

        resolved = {
            "state": state,
            "s0_drive": s0_drive,
            "day": cur_day,
            "block_key": cur_block,
            "heat": resolved_heat,
            "cooldown_until_block": cool_block,
            "confession_cooldown_until_day": conf_cool_day,
            "phone_prime": prime_kind if prime_day else "none",
            "phone_prime_day": prime_day,
            "phone_prime_consumed": str(existing.get("phone_prime_consumed") or ""),
            "last_bid_turn": last_bid_turn,
        }
        prev_hook = _normalize_active_steered_hook(existing.get("active_steered_hook"))
        if prev_hook is not None:
            resolved["active_steered_hook"] = prev_hook
        prev_recent_hooks = existing.get("recent_steered_hooks")
        if isinstance(prev_recent_hooks, list) and prev_recent_hooks:
            resolved["recent_steered_hooks"] = [str(k) for k in prev_recent_hooks[-6:] if str(k or "").strip()]
        changed = (
            resolved["state"] != prev_state
            or resolved["s0_drive"] != str(existing.get("s0_drive") or "none")
            or resolved["heat"] != heat
        )
        if changed and persist and sid > 0 and npc_id and not db.is_in_readonly_uow():
            db.upsert_npc_drive_state(
                sid, npc_id, resolved, turn_updated=_safe_int(session.get("turn_count"), 0), conn=conn
            )
        return resolved

    # Fresh per-(day, block_key) deterministic arrival seed (or unconsumed same-block phone prime)
    s0_drive = _roll_s0_drive(
        sid, cur_day, cur_block, npc_id,
        affinity=elig["affinity"],
        allow_romantic_spark=bool(elig["allow_s0_romantic_spark"]),
        exclusion_reason=elig["exclusion_reason"],
    )
    cool_block = str(existing.get("cooldown_until_block") or "") if same_block_seeded else ""

    arrival_roll_ran = False
    if elig["hard_excluded"] or elig["fidelity_blocked"] or elig["companion_suppressed"] or elig["combat_suppressed"]:
        seeded_state = "neutral"
        seeded_heat = 0
    elif cool_block and cool_block == cur_block:
        seeded_state = "neutral"
        seeded_heat = 10
    else:
        arrival_roll_ran = True
        p_wants, p_lust = _compute_arrival_probabilities(
            elig,
            phone_prime=eff_prime,
            is_private_venue_now=is_private_venue_now,
            is_on_date=is_on_date,
            days_since_last_intimacy=days_since_last_intimacy,
        )
        salt = f":prime:{prime_token}" if (same_block_seeded and fresh_prime_unapplied) else ""
        seed_text = f"drive_arrival:{sid}:{cur_day}:{cur_block}:{npc_id}{salt}"
        digest = hashlib.md5(seed_text.encode("utf-8")).hexdigest()
        roll_val = (int(digest[:8], 16) % 10000) / 10000.0

        if elig["allow_lustful"] and roll_val < p_lust:
            seeded_state = "lustful"
            seeded_heat = 70
        elif elig["allow_wants_romance"] and roll_val < (p_lust + p_wants):
            seeded_state = "wants_romance"
            seeded_heat = 42
        else:
            seeded_state = "neutral"
            seeded_heat = 15 if (is_on_date or eff_prime != "none") else 0

    resolved = {
        "state": seeded_state,
        "s0_drive": s0_drive,
        "day": cur_day,
        "block_key": cur_block,
        "heat": seeded_heat,
        "cooldown_until_block": cool_block,
        "confession_cooldown_until_day": conf_cool_day,
        "phone_prime": prime_kind if prime_day else "none",
        "phone_prime_day": prime_day,
        "phone_prime_consumed": (
            prime_token if (prime_active and arrival_roll_ran) else str(existing.get("phone_prime_consumed") or "")
        ),
        "last_bid_turn": last_bid_turn,
    }
    if persist and sid > 0 and npc_id and not db.is_in_readonly_uow():
        db.upsert_npc_drive_state(
            sid, npc_id, resolved, turn_updated=_safe_int(session.get("turn_count"), 0), conn=conn
        )
    return resolved


def advance_npc_drive_mid_scene(
    drive_state: dict[str, Any],
    *,
    heat_delta: int,
    eligibility: dict[str, Any],
    openness_tier: str,
    dynamic_id: str,
    reinitiated_by_player: bool = False,
) -> dict[str, Any]:
    """Advance internal romantic heat mid-scene and promote neutral -> wants_romance -> lustful when eligible."""
    out = dict(drive_state or {})
    elig = dict(eligibility or {})
    tier = normalize_openness_tier(openness_tier or elig.get("openness") or "moderate")
    dyn = normalize_dynamic_id(dynamic_id or elig.get("dynamic") or "reciprocal")

    blocked_by_gate = bool(elig.get("hard_excluded") or elig.get("companion_suppressed") or elig.get("combat_suppressed"))
    allow_wants = bool(elig.get("allow_wants_romance")) and not blocked_by_gate
    allow_lust = bool(elig.get("allow_lustful")) and not blocked_by_gate

    cur_state = str(out.get("state") or "neutral").strip().lower()
    if cur_state not in DRIVE_STATES:
        cur_state = "neutral"

    if not allow_wants and not allow_lust:
        if cur_state in ("wants_romance", "lustful"):
            out["state"] = "neutral"
        elif cur_state == "afterglow" and blocked_by_gate:
            out["state"] = "neutral"
        else:
            out["state"] = cur_state
        return out

    cur_block = str(out.get("block_key") or "").strip()
    cool_block = str(out.get("cooldown_until_block") or "").strip()
    if reinitiated_by_player:
        out["cooldown_until_block"] = ""
        cool_block = ""
    in_block_cooldown = bool(cur_block and cool_block and cur_block == cool_block)

    prev_heat = max(0, min(DRIVE_HEAT_MAX, _safe_int(out.get("heat"), 0)))
    delta = _safe_int(heat_delta, 0)
    new_heat = max(0, min(DRIVE_HEAT_MAX, prev_heat + delta))
    out["heat"] = new_heat

    lust_threshold = (
        DRIVE_LUSTFUL_HEAT_THRESHOLD_EAGER
        if (tier in EAGER_LUSTFUL_OPENNESS_TIERS or dyn in EAGER_LUSTFUL_DYNAMIC_IDS)
        else DRIVE_LUSTFUL_HEAT_THRESHOLD_DEFAULT
    )

    if cur_state == "afterglow":
        if reinitiated_by_player and delta > 0 and new_heat >= lust_threshold and allow_lust:
            out["state"] = "lustful"
        else:
            out["state"] = "afterglow"
        return out

    if in_block_cooldown and not reinitiated_by_player:
        if cur_state == "lustful" and not allow_lust:
            out["state"] = "wants_romance" if allow_wants else "neutral"
        elif cur_state == "wants_romance" and not allow_wants:
            out["state"] = "neutral"
        else:
            out["state"] = cur_state
        return out

    if new_heat >= lust_threshold and allow_lust:
        out["state"] = "lustful"
    elif new_heat >= DRIVE_WANTS_ROMANCE_HEAT_THRESHOLD and allow_wants:
        if cur_state == "lustful" and allow_lust and delta >= 0:
            out["state"] = "lustful"
        else:
            out["state"] = "wants_romance"
    elif delta < 0:
        out["state"] = "neutral"
    else:
        if cur_state == "lustful" and not allow_lust:
            out["state"] = "wants_romance" if allow_wants else "neutral"
        elif cur_state == "wants_romance" and not allow_wants:
            out["state"] = "neutral"
        else:
            out["state"] = cur_state

    return out


def get_confession_decline_composure_dip(demeanor_id: str) -> int:
    """Return the temporary Demeanor-flavored composure dip (-8..-15) for a declined NPC confession."""
    dem = normalize_demeanor_id(demeanor_id or "tender", default="tender")
    return CONFESSION_DECLINE_COMPOSURE_DIP.get(dem, -10)


def apply_npc_drive_decline(
    drive_state: dict[str, Any],
    *,
    decline_kind: str,
    current_day: int,
    block_key: str,
) -> dict[str, Any]:
    """Step down drive state with zero affinity penalty and apply block / 4-day confession cooldowns."""
    out = dict(drive_state or {})
    kind = str(decline_kind or "intimacy_bid").strip().lower()
    cur_day = max(1, _safe_int(current_day, 1))
    cur_block = str(block_key or out.get("block_key") or "afternoon").strip() or "afternoon"
    cur_state = str(out.get("state") or "neutral").strip().lower()
    cur_heat = max(0, min(DRIVE_HEAT_MAX, _safe_int(out.get("heat"), 0)))

    out["day"] = cur_day
    out["block_key"] = cur_block
    out["cooldown_until_block"] = cur_block

    if kind in ("romantic_confession", "confession"):
        out["state"] = "neutral"
        out["heat"] = min(cur_heat, 25)
        out["confession_cooldown_until_day"] = cur_day + CONFESSION_DECLINE_COOLDOWN_DAYS
    elif kind == "date_invite":
        out["state"] = "neutral"
        out["heat"] = min(cur_heat, 25)
    elif cur_state == "lustful":
        out["state"] = "wants_romance"
        out["heat"] = min(cur_heat, 45)
    elif cur_state == "wants_romance":
        out["state"] = "neutral"
        out["heat"] = min(cur_heat, 20)
    elif cur_state == "afterglow":
        out["state"] = "afterglow"
    else:
        out["state"] = "neutral"
        out["heat"] = min(cur_heat, 20)

    return out


def _normalize_active_steered_hook(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    h_type = str(raw.get("hook_type") or "").strip().lower()
    if h_type not in ("hobby", "liked_topic", "disliked_topic", "mutual_tie", "provocative"):
        return None
    h_key = str(raw.get("key") or "").strip()
    h_label = str(raw.get("label") or "").strip()
    if not h_key or not h_label:
        return None
    return {
        "hook_type": h_type,
        "key": h_key,
        "label": h_label,
        "turn_set": max(1, _safe_int(raw.get("turn_set"), 1)),
    }


def get_visible_drive_tag(
    drive_state: dict[str, Any] | None,
    *,
    eligibility_ok: bool = True,
) -> str | None:
    """Return 'wants_romance' | 'lustful' | 'afterglow' when visible; strictly hide neutral and S0 drives."""
    if not eligibility_ok or not isinstance(drive_state, Mapping):
        return None
    st = str(drive_state.get("state") or "neutral").strip().lower()
    if st in VISIBLE_DRIVE_STATES:
        return st
    return None


__all__ = [
    "advance_npc_drive_mid_scene",
    "apply_npc_drive_decline",
    "evaluate_drive_eligibility",
    "get_confession_decline_composure_dip",
    "get_visible_drive_tag",
    "resolve_npc_initiative",
    "resolve_or_seed_npc_drive",
    "select_spotlight_partner",
]
