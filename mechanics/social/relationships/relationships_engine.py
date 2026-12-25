from __future__ import annotations
"""
Modular Relationship Engine for Hikayat.

Handles -100 to +100 relationship score calculations, tier lookup across genres,
platonic vs romantic track branching, progressive trait disclosure, and skill check modifiers.
"""
import inspect
import json
import math
import re
from typing import Dict, Any, List, Mapping, Optional, Set

from mechanics.characters.rosters.roster_tags import (
    AGE_GROUP_ADULT,
    AGE_GROUP_TEEN,
    AGE_GROUP_YOUNG_ADULT,
    _STUDENT_GRADES,
    _STUDENT_ROLE_EXCEPTIONS,
    _is_agent_tier_grade,
    age_group_from_numeric_age,
    derive_age_group,
    is_adult_age_group,
    is_anomalous_high_school_contact_eligible,
    is_child_age_group,
    normalize_age_group,
    to_demographic_tier,
)

MIN_RELATIONSHIP = -100
MAX_RELATIONSHIP = 300

NON_PEER_HIGH_SCHOOL_ROLE_PATTERNS = [
    # Faculty / Administration / Honorifics
    r"\b(mr|mrs|ms|miss|dr|prof|madame)\.?\s+[a-z]+",
    r"\b(teacher|professor|instructor|sensei|educator|faculty|tutor)\b",
    r"\b(principal|vice\s+principal|headmaster|headmistress|dean|curator|trustee|school\s+board|inspector|superintendent|administrator)\b",
    # School Support & Facility Staff
    r"\b(nurse|school\s+nurse|counselor|guidance\s+counselor|advisor|librarian)\b",
    r"\b(janitor|custodian|groundskeeper|caretaker|security\s+guard|security\s+officer|campus\s+guard|school\s+guard|hall\s+monitor)\b",
    r"\b(lunch\s+lady|cafeteria\s+staff|cafeteria\s+worker|cook|chef)\b",
    r"\b(coach|athletic\s+director|warden|dorm\s+warden|dorm\s+mother)\b",
    # Family / Adult Elders
    r"\b(parent|mother|father|mom|dad|stepmother|stepfather|step-mom|step-dad|guardian|uncle|aunt|grandmother|grandfather|grandparent|elder|adult)\b",
    # Service / Commercial / Town Workers
    r"\b(clerk|cashier|store\s+clerk|convenience\s+store\s+clerk|shopkeeper|storekeeper|shop\s+assistant)\b",
    r"\b(barista|waiter|waitress|bartender|barkeep|vendor|peddler|merchant)\b",
    r"\b(driver|bus\s+driver|conductor|transit\s+worker|train\s+operator|chauffeur)\b",
    r"\b(police|police\s+officer|cop|detective|sheriff|officer|landlord|landlady|manager|boss)\b",
]

PEER_HIGH_SCHOOL_PATTERNS = [
    r"\b(student|classmate|schoolmate|underclassman|upperclassman|peer|youth\s+peer|roommate|dorm\s+mate)\b",
    r"\b(freshman|sophomore|junior|senior|1st-year|2nd-year|3rd-year|first-year|second-year|third-year)\b",
    r"\b(grade\s+9|grade\s+10|grade\s+11|grade\s+12|class\s+\d-[a-z])\b",
    r"\b(student\s+council|class\s+rep|class\s+representative|club\s+president|club\s+vice\s+president|club\s+member|club\s+leader)\b",
    r"\b(delinquent|cheerleader|valedictorian|salutatorian|transfer\s+student|exchange\s+student)\b",
]

_NON_PEER_HIGH_SCHOOL_RE = [re.compile(p, re.IGNORECASE) for p in NON_PEER_HIGH_SCHOOL_ROLE_PATTERNS]
_PEER_HIGH_SCHOOL_RE = [re.compile(p, re.IGNORECASE) for p in PEER_HIGH_SCHOOL_PATTERNS]


def is_contact_eligible(
    name: str | dict = "",
    role: str = "",
    description: str = "",
    scenario: str = "fantasy",
    disposition: str = "",
    session_id: int = 0,
    social_role_type: str = "",
    grade: str = "",
    age_group: str = "",
    is_adult_family: bool = False,
    preloaded_session: Optional[Dict[str, Any]] = None,
    skip_session_lookup: bool = False,
) -> bool:
    """
    Determines whether an NPC is eligible to be registered in the player's Contacts / Directory
    and accumulate relationship affinity.

    In High School / Non-Combat genres:
    - Fellow students, classmates, student council members, club members, delinquents,
      athletes, transfer students, and peer rivals (teens) ARE eligible.
    - Teachers, faculty, principals, convenience store clerks, janitors, and
      adult authority / service workers are STORY-ONLY figures (stored in Lorebook/narrative,
      but never registered as Phone contacts or given affinity meters).
    - Exception: Household parents / guardians ARE permitted for family SMS curfew mechanics.
    """
    raw_entity_dict = name if isinstance(name, dict) else None
    if isinstance(name, dict):
        d = name
        if (
            d.get("is_anomalous_entity")
            or str(d.get("npc_type") or "").strip().lower() == "anomaly"
            or str(d.get("anomalous_npc_tag") or "").strip().lower() == "anomaly_entity"
            or (d.get("basic_info") or {}).get("is_anomalous_entity")
            or str((d.get("basic_info") or {}).get("anomalous_npc_tag") or "").strip().lower() == "anomaly_entity"
        ):
            return False
        name = str(d.get("name", ""))
        role = role or str(d.get("role", "") or (d.get("basic_info") or {}).get("role", "") or (d.get("basic_info") or {}).get("occupation", ""))
        grade = grade or str(d.get("grade", "") or (d.get("basic_info") or {}).get("grade", ""))
        description = description or str(d.get("description", "") or d.get("notes", "") or d.get("background", "") or (d.get("basic_info") or {}).get("description", ""))
        raw_d_scen = d.get("scenario")
        if scenario == "fantasy" and raw_d_scen and str(raw_d_scen).strip().lower() not in ("", "none", "null", "undefined"):
            scenario = str(raw_d_scen).strip()
        disposition = disposition or str(d.get("disposition", ""))
        social_role_type = social_role_type or str(d.get("social_role_type", "") or (d.get("basic_info") or {}).get("social_role_type", ""))
        age_group = age_group or str(d.get("age_group", "") or (d.get("basic_info") or {}).get("age_group", ""))
        is_adult_family = is_adult_family or bool(d.get("is_adult_family") or (d.get("basic_info") or {}).get("is_adult_family") or d.get("household_role") in ("father", "mother", "guardian"))
        if d.get("is_desire_room_partner") or (d.get("basic_info") or {}).get("is_desire_room_partner"):
            return True

    if str(social_role_type or "").strip().lower() == "anomaly":
        return False
    role_low_chk = str(role or "").strip().lower()
    if any(k in role_low_chk for k in ("non-hostile entity", "non-hostile object", "non-hostile phenomenon")):
        return False
    from content import scenario_data
    _loaded_sess = preloaded_session
    _sess_loaded = preloaded_session is not None
    if (session_id or preloaded_session) and name:
        try:
            sess_chk = _loaded_sess
            if not _sess_loaded and not skip_session_lookup and session_id:
                import db as _db_rel
                _loaded_sess = _db_rel.get_session_meta(int(session_id))
                _sess_loaded = True
                sess_chk = _loaded_sess
            if isinstance(sess_chk, dict):
                eff_scen = str(sess_chk.get("scenario") or scenario or "fantasy")
                if scenario_data.is_anomalous_incursions_scenario(eff_scen):
                    from mechanics.world.events.anomalous import (
                        is_anomalous_scene_entity,
                        is_quest_or_disguised_anomaly_name,
                        _resolve_active_non_hostile_anomaly_context,
                    )
                    if is_anomalous_scene_entity(raw_entity_dict or name, session=sess_chk):
                        return False
                    if not skip_session_lookup and session_id:
                        if is_quest_or_disguised_anomaly_name(int(session_id), str(name), session=sess_chk):
                            return False
                        if _resolve_active_non_hostile_anomaly_context(int(session_id), session=sess_chk, entity_name=str(name)):
                            return False
        except Exception:
            pass

    from content import namegen
    if namegen.is_collective_entity_name(name) or namegen.is_generic_role_name(name):
        return False

    if scenario_data.is_anomalous_high_school_scenario(scenario):
        from mechanics.characters.rosters.origin_mode import is_student_operative
        from mechanics.characters.rosters.anomalous_npc_tags import classify_anomalous_npc_tag, TAG_SPECIAL_AGENT

        player_age_grp = AGE_GROUP_TEEN
        if isinstance(raw_entity_dict, dict) and raw_entity_dict.get("player_age_group"):
            player_age_grp = to_demographic_tier(raw_entity_dict.get("player_age_group"), default=AGE_GROUP_TEEN)
        elif _sess_loaded or (session_id and not skip_session_lookup):
            try:
                if _sess_loaded:
                    sess_ahs = _loaded_sess or {}
                else:
                    import db as _db_ahs
                    _loaded_sess = _db_ahs.get_session_meta(int(session_id))
                    _sess_loaded = True
                    sess_ahs = _loaded_sess or {}
                player_age_grp = AGE_GROUP_TEEN if is_student_operative(sess_ahs) else AGE_GROUP_ADULT
            except Exception:
                player_age_grp = AGE_GROUP_TEEN

        probe_ent = dict(raw_entity_dict) if isinstance(raw_entity_dict, dict) else {
            "name": name,
            "role": role,
            "description": description,
            "grade": grade,
            "social_role_type": social_role_type,
            "age_group": age_group,
        }
        if session_id and name and not skip_session_lookup and (not role or not grade):
            try:
                import db as _db_ahs2
                for r_entry in (_db_ahs2.get_school_roster(int(session_id)) or []):
                    if str(r_entry.get("name", "")).strip().lower() == str(name).strip().lower():
                        role = role or str(r_entry.get("role") or "")
                        grade = grade or str(r_entry.get("grade") or "")
                        age_group = age_group or str(r_entry.get("age_group") or "")
                        social_role_type = social_role_type or str(r_entry.get("social_role_type") or "")
                        probe_ent = {**r_entry, **probe_ent, "role": role, "grade": grade}
                        break
                if not role and not grade:
                    wr_ahs = _db_ahs2.get_world_roster_npc(int(session_id), name, include_legacy_rosters=False)
                    if wr_ahs:
                        wb = wr_ahs.get("basic_info") or {}
                        role = role or str(wr_ahs.get("role") or wb.get("role") or "")
                        grade = grade or str(wb.get("grade") or "")
                        age_group = age_group or str(wb.get("age_group") or "")
                        social_role_type = social_role_type or str(wb.get("social_role_type") or "")
                        probe_ent = {**wr_ahs, **wb, **probe_ent, "role": role, "grade": grade}
            except Exception:
                pass

        _ar_pre = None
        if isinstance(preloaded_session, dict):
            _raw_ar = preloaded_session.get("anomalous_agent_roster") or (
                preloaded_session.get("extra", {}).get("anomalous_agent_roster")
                if isinstance(preloaded_session.get("extra"), dict)
                else None
            )
            if isinstance(_raw_ar, list):
                _ar_pre = [a for a in _raw_ar if isinstance(a, dict)]
        npc_is_agent = bool(
            probe_ent.get("is_special_agent")
            or (probe_ent.get("basic_info") or {}).get("is_special_agent")
            or classify_anomalous_npc_tag(
                probe_ent,
                session_id=int(session_id or 0),
                scen_key=scenario,
                read_only=skip_session_lookup,
                preloaded_agent_roster=_ar_pre,
                preloaded_session=preloaded_session,
            ) == TAG_SPECIAL_AGENT
        )
        npc_age_grp = normalize_age_group(age_group)
        if not npc_age_grp:
            npc_age_grp = derive_age_group(
                grade=grade,
                role=role,
                social_role_type=social_role_type,
                scen_key=scenario,
                is_family=is_adult_family,
            )
            g_low_ahs = str(grade or "").lower().strip()
            is_hs_stu_grade_ahs = (
                not _is_agent_tier_grade(g_low_ahs)
                and (
                    any(k in g_low_ahs for k in _STUDENT_GRADES)
                    or g_low_ahs in ("youth peer", "student")
                )
            )
            if npc_is_agent and not is_hs_stu_grade_ahs and not probe_ent.get("is_student_agent"):
                if not is_adult_age_group(npc_age_grp):
                    npc_age_grp = AGE_GROUP_YOUNG_ADULT

        srt_clean_ahs = str(social_role_type or "").lower().strip()
        is_fam_ahs = bool(is_adult_family or srt_clean_ahs in ("family_relative", "parent"))
        from mechanics.characters.rosters.folklore_roster import npc_is_folklore_villager
        is_folklore_ahs = bool(
            npc_is_folklore_villager(probe_ent)
            or srt_clean_ahs in ("folklore_villager", "spirit_crossroads_resident")
            or bool(probe_ent.get("is_crossroads_npc"))
        )
        return is_anomalous_high_school_contact_eligible(
            player_age_group=player_age_grp,
            npc_age_group=npc_age_grp,
            npc_is_special_agent=npc_is_agent,
            is_household_family=is_fam_ahs,
            npc_is_folklore_villager=is_folklore_ahs,
        )

    is_hs = scenario_data.has_tag(scenario, "high_school")
    
    if is_hs:
        # Kinship exception: household family members (is_adult_family=True) are allowed for family SMS/curfew mechanics
        if is_adult_family:
            return True

        srt_clean = str(social_role_type or "").lower().strip()
        if srt_clean in ("faculty_staff", "adult_service", "family_relative", "parent"):
            return False
        if srt_clean in ("student_peer", "peer", "contemporary", "classmate"):
            return True

        # Adult title/honorific fast-path on NPC name (e.g. "Dr. Vance", "Prof. Mori", "Mr. Sato")
        if name and _NON_PEER_HIGH_SCHOOL_RE[0].search(str(name)):
            return False

        # Fast-path: Check explicit age_group if present on entity (heal legacy HS campus student 'young_adult' -> 'teen')
        g_low_hs = str(grade or "").lower().strip()
        is_legacy_hs_stu_ya = (
            normalize_age_group(age_group) == AGE_GROUP_YOUNG_ADULT
            and (
                (
                    not _is_agent_tier_grade(g_low_hs)
                    and (any(k in g_low_hs for k in _STUDENT_GRADES) or g_low_hs in ("youth peer", "student"))
                )
                or srt_clean in ("student_peer", "peer", "contemporary", "classmate")
                or bool(
                    isinstance(raw_entity_dict, dict)
                    and (
                        raw_entity_dict.get("is_student")
                        or (raw_entity_dict.get("basic_info") or {}).get("is_student")
                        or (
                            str(raw_entity_dict.get("origin") or "").lower() == "campus_seed"
                            and g_low_hs not in ("faculty", "staff", "citizen")
                            and srt_clean not in ("faculty_staff", "adult_service", "family_relative", "parent")
                        )
                    )
                )
            )
        )
        norm_explicit_age = AGE_GROUP_TEEN if is_legacy_hs_stu_ya else normalize_age_group(age_group)
        if is_adult_age_group(norm_explicit_age) or is_child_age_group(norm_explicit_age):
            return False
        if norm_explicit_age == AGE_GROUP_TEEN:
            return True

        # Fast-path: In-memory derivation before querying SQLite
        if grade or social_role_type:
            derived_age = derive_age_group(grade=grade, role=role, social_role_type=social_role_type, scen_key=scenario, is_family=is_adult_family)
            if is_adult_age_group(derived_age) or is_child_age_group(derived_age):
                return False
            if derived_age == AGE_GROUP_TEEN:
                return True
        elif not session_id and role:
            derived_age = derive_age_group(grade="", role=role, social_role_type=social_role_type, scen_key=scenario, is_family=is_adult_family)
            if is_adult_age_group(derived_age) or is_child_age_group(derived_age):
                return False
            r_low = str(role or "").strip().lower()
            if any(k in r_low for k in _STUDENT_ROLE_EXCEPTIONS):
                return True

        # Look up grade/role/social_role_type from session, contacts, or school_directory if empty
        club = ""
        is_existing_contact = False
        if _sess_loaded or (session_id and not skip_session_lookup):
            try:
                if _sess_loaded:
                    sess = _loaded_sess
                else:
                    import db
                    _loaded_sess = db.get_session_meta(session_id)
                    _sess_loaded = True
                    sess = _loaded_sess
                if sess:
                    for n in (sess.get("current_npcs") or []):
                        if isinstance(n, dict) and str(n.get("name", "")).strip().lower() == str(name).strip().lower():
                            role = role or n.get("role", "")
                            description = description or n.get("description", "")
                            grade = grade or n.get("grade", "")
                            club = club or n.get("club", "")
                            srt = n.get("social_role_type")
                            if srt:
                                srt_low = str(srt).lower().strip()
                                if srt_low in ("faculty_staff", "adult_service"):
                                    return False
                                if srt_low in ("student_peer", "peer", "contemporary"):
                                    return True
                            break
                if session_id and not skip_session_lookup:
                    import db
                    c = db.get_contact(session_id, name)
                    if c:
                        is_existing_contact = True
                        b_inf = c.get("basic_info", {}) or {}
                        role = role or b_inf.get("role", "")
                        description = description or b_inf.get("description", "")
                        grade = grade or b_inf.get("grade", "")
                        club = club or b_inf.get("club", "")
                        srt = b_inf.get("social_role_type")
                        if srt:
                            srt_low = str(srt).lower().strip()
                            if srt_low in ("faculty_staff", "adult_service"):
                                return False
                            if srt_low in ("student_peer", "peer", "contemporary"):
                                return True
                    if not grade or (not role and not description):
                        roster = db.get_school_roster(session_id)
                        for r_entry in (roster or []):
                            if str(r_entry.get("name", "")).strip().lower() == str(name).strip().lower():
                                role = role or r_entry.get("role", "")
                                description = description or r_entry.get("personality_summary", "")
                                grade = grade or r_entry.get("grade", "")
                                club = club or r_entry.get("club", "")
                                break
                    if not grade or (not role and not social_role_type):
                        wr_hs = db.get_world_roster_npc(int(session_id), name, include_legacy_rosters=False)
                        if wr_hs:
                            wb_hs = wr_hs.get("basic_info") or {}
                            role = role or str(wr_hs.get("role") or wb_hs.get("role") or "")
                            description = description or str(wb_hs.get("description") or role)
                            grade = grade or str(wb_hs.get("grade") or "")
                            club = club or str(wb_hs.get("club") or "")
                            age_group = age_group or str(wb_hs.get("age_group") or "")
                            srt_hs = wb_hs.get("social_role_type")
                            if srt_hs:
                                srt_hs_low = str(srt_hs).lower().strip()
                                if srt_hs_low in ("faculty_staff", "adult_service", "civilian_resident"):
                                    return False
                                if srt_hs_low in ("student_peer", "peer", "contemporary"):
                                    return True
                    if not role and not description:
                        lore = db.get_lorebook_entity(session_id, name)
                        if lore:
                            description = lore.get("description", "")
            except Exception:
                pass

        if not grade and not any(rx.search(f"{role} {description}") for rx in _PEER_HIGH_SCHOOL_RE):
            if any(rx.search(f"{name} {role}") for rx in _NON_PEER_HIGH_SCHOOL_RE):
                return False

        if age_group and (is_adult_age_group(age_group) or is_child_age_group(age_group)):
            if is_child_age_group(age_group):
                return False
            g_low_fin = str(grade or "").lower().strip()
            is_hs_stu_grade_fin = (
                not _is_agent_tier_grade(g_low_fin)
                and (any(k in g_low_fin for k in _STUDENT_GRADES) or g_low_fin in ("youth peer", "student"))
            )
            if not (normalize_age_group(age_group) == AGE_GROUP_YOUNG_ADULT and is_hs_stu_grade_fin):
                return False

        derived_age = derive_age_group(grade=grade, role=role, social_role_type=social_role_type, scen_key=scenario, is_family=is_adult_family)
        if is_adult_age_group(derived_age) or is_child_age_group(derived_age):
            return False
        return True

    return True

# Tier definitions for generic vs high school drama vs dark fantasy/sci-fi
TIER_LABELS: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
    "default": {
        "positive_platonic": [
            {"min": 250, "max": 300, "name": "Sworn Lifelong Ally", "tier_level": 5},
            {"min": 200, "max": 249, "name": "Confidant", "tier_level": 4},
            {"min": 150, "max": 199, "name": "Close Friend", "tier_level": 3},
            {"min": 100, "max": 149, "name": "Friend", "tier_level": 2},
            {"min": 50, "max": 99, "name": "Acquaintance", "tier_level": 1},
            {"min": 0, "max": 49, "name": "Stranger", "tier_level": 0},
        ],
        "positive_romantic": [
            {"min": 250, "max": 300, "name": "Soulmate / Eternal Bond", "tier_level": 5},
            {"min": 200, "max": 249, "name": "Devoted Lovers", "tier_level": 4},
            {"min": 150, "max": 199, "name": "Dating / Confessed Partners", "tier_level": 3},
            {"min": 100, "max": 149, "name": "Mutual Attraction / Crush", "tier_level": 2},
            {"min": 50, "max": 99, "name": "Acquaintance", "tier_level": 1},
            {"min": 0, "max": 49, "name": "Stranger", "tier_level": 0},
        ],
        "negative": [
            {"min": -10, "max": -1, "name": "Unfriendly", "tier_level": -1},
            {"min": -30, "max": -11, "name": "Distrusted", "tier_level": -2},
            {"min": -50, "max": -31, "name": "Adversary", "tier_level": -3},
            {"min": -70, "max": -51, "name": "Hostile", "tier_level": -4},
            {"min": -90, "max": -71, "name": "Bitter Nemesis", "tier_level": -5},
            {"min": -100, "max": -91, "name": "Mortal Foe", "tier_level": -6},
        ]
    },
    "high_school_drama": {
        "positive_platonic": [
            {"min": 250, "max": 300, "name": "Sworn Bestie", "tier_level": 5},
            {"min": 200, "max": 249, "name": "Inner Circle", "tier_level": 4},
            {"min": 150, "max": 199, "name": "Best Friend", "tier_level": 3},
            {"min": 100, "max": 149, "name": "Lunch Friend", "tier_level": 2},
            {"min": 50, "max": 99, "name": "Hallway Buddy", "tier_level": 1},
            {"min": 0, "max": 49, "name": "Stranger", "tier_level": 0},
        ],
        "positive_romantic": [
            {"min": 250, "max": 300, "name": "High School Sweethearts / Soulmate", "tier_level": 5},
            {"min": 200, "max": 249, "name": "Exclusive Romance", "tier_level": 4},
            {"min": 150, "max": 199, "name": "Dating / Partner", "tier_level": 3},
            {"min": 100, "max": 149, "name": "Big Crush", "tier_level": 2},
            {"min": 50, "max": 99, "name": "Hallway Buddy", "tier_level": 1},
            {"min": 0, "max": 49, "name": "Stranger", "tier_level": 0},
        ],
        "negative": [
            {"min": -10, "max": -1, "name": "Annoyance", "tier_level": -1},
            {"min": -30, "max": -11, "name": "Class Rival", "tier_level": -2},
            {"min": -50, "max": -31, "name": "Disliked", "tier_level": -3},
            {"min": -70, "max": -51, "name": "Bully / Hater", "tier_level": -4},
            {"min": -90, "max": -71, "name": "Bitter Nemesis", "tier_level": -5},
            {"min": -100, "max": -91, "name": "Arch-Enemy", "tier_level": -6},
        ]
    }
}


def clamp_score(score: int) -> int:
    """Ensure score stays strictly within [-100, 300]."""
    return max(MIN_RELATIONSHIP, min(MAX_RELATIONSHIP, int(score)))


def get_relationship_tier(score: int, track: str = "platonic", scenario: str = "default") -> Dict[str, Any]:
    """
    Get the tier object (name, level, range) for a given relationship score, track, and scenario.
    """
    score = clamp_score(score)
    labels = TIER_LABELS.get(scenario, TIER_LABELS["default"])
    
    if score >= 0:
        tier_list = labels["positive_romantic"] if track.lower() == "romantic" else labels["positive_platonic"]
        for tier in tier_list:
            if tier["min"] <= score <= tier["max"]:
                return tier
        return tier_list[-1]
    else:
        tier_list = labels["negative"]
        for tier in tier_list:
            if tier["min"] <= score <= tier["max"]:
                return tier
        return tier_list[-1]


def get_relationship_modifier(score: int) -> int:
    """
    Calculate skill check modifier based on relationship score.
    Formula: floor(score / 10), clamped between -10 and +10.
    e.g. +45 -> +4, +85 -> +8, +150 -> +10, -35 -> -4, -75 -> -8
    """
    score = clamp_score(score)
    raw = math.floor(score / 10)
    return max(-10, min(10, raw))


def get_unlocked_info_level(score: int) -> int:
    """
    Returns disclosure level (1 to 3) based on score magnitude.
    Level 1 (Score < 100 or -30..30): Surface details & visible anatomy (Stranger / Acquaintance)
    Level 2 (Score 100-199 or -31 to -70): Mannerisms & personality traits (Friend / Rival)
    Level 3 (Score 200+ or -71-): Preferences, deep secrets & full intimate profile (Confidant / Lover / Nemesis)
    """
    abs_score = abs(clamp_score(score))
    if score >= 0:
        if abs_score >= 200:
            return 3
        elif abs_score >= 100:
            return 2
        return 1
    else:
        if abs_score >= 71:
            return 3
        elif abs_score >= 31:
            return 2
        return 1


def get_information_disclosure_penalty(current_score: int, target_info_level: int) -> int:
    """
    Returns the skill check penalty (negative integer or 0) when attempting to pry or inquire
    about information above the current relationship standing.
    - Level 1 Info (Surface & Appearance): 0 penalty (Accessible to all)
    - Level 2 Info (Mannerisms / Traits, req score 100+):
        Stranger (< 50): -4 penalty
        Acquaintance (50-99): -2 penalty
        Friend+ (>= 100): 0 penalty
    - Level 3 Info (Preferences / Intimate Profile / Deep Secrets, req score 200+):
        Stranger (< 50): -8 penalty (Heavily guarded against strangers)
        Acquaintance (50-99): -5 penalty
        Friendly / Close Friend (100-199): -3 penalty
        Confidant / Soulmate (200+): 0 penalty
    """
    abs_score = abs(clamp_score(current_score))
    if target_info_level <= 1:
        return 0
    elif target_info_level == 2:
        if abs_score < 50:
            return -4
        elif abs_score < 100:
            return -2
        return 0
    elif target_info_level >= 3:
        if abs_score < 50:
            return -8
        elif abs_score < 100:
            return -5
        elif abs_score < 200:
            return -3
        return 0
    return 0


def get_disclosure_check_requirement(base_req: int, current_score: int, target_info_level: int) -> int:
    """
    Calculates the modified requirement for an information-seeking skill check.
    Increases requirement if the player's relationship standing is insufficient.
    """
    penalty = get_information_disclosure_penalty(current_score, target_info_level)
    return max(2, min(15, base_req + abs(penalty)))


def format_progress_bar(score: int, width: int = 10) -> str:
    """
    Generate a text progress bar representing score from -100 to +300.
    Center is 0.
    e.g. [-100 [███████░░░] +300]
    """
    score = clamp_score(score)
    # Map -100..300 -> 0..width
    normalized = int(((score + 100) / 400) * width)
    normalized = max(0, min(width, normalized))
    bar = "█" * normalized + "░" * (width - normalized)
    sign = "+" if score > 0 else ""
    return f"[{bar}] {sign}{score}"


MARTIAL_ROLE_PATTERNS = [
    # Fantasy / Isekai
    r"\b(guard|town guard|city guard|gate guard|watchman|sentry|patrol|guard captain|soldier|knight|paladin|warrior|mercenary|sellsword|ranger|archer|scout|mage|wizard|sorcerer|sorceress|warlock|assassin|rogue|monk|berserker|templar|slayer|spellsword|duelist|commander|brawler)\b",
    # Sci-Fi / Space
    r"\b(marine|shock trooper|trooper|bounty hunter|security officer|enforcer|commando|gunslinger|pilot|fleet officer)\b",
    # Cyberpunk
    r"\b(street samurai|solo|netrunner|corporate enforcer|hitman|bodyguard|cyber-thug|bouncer|syndicate gunner|security drone)\b",
    # Steampunk
    r"\b(airship gunner|sky pirate|clockwork automaton guard|rifleman|brass sentinel|mechanical enforcer)\b",
    # Post-Apocalypse
    r"\b(raider|scavenger|wasteland warrior|gunner|mutant hunter|militia|survivalist)\b",
    # Explicit combat descriptions
    r"\b(combatant|fighter|veteran|swordsman|blademaster|sharpshooter|martial artist|armed with|weapons? drawn|battle-hardened|war hero)\b"
]

CIVILIAN_ROLE_PATTERNS = [
    # Commercial / Service
    r"\b(merchant|vendor|shopkeeper|innkeeper|barkeep|bartender|peddler|grocer|trader|blacksmith|armorer|apothecary|baker|butcher|tailor|jeweler)\b",
    # Domestic / Civic
    r"\b(villager|farmer|peasant|fisherman|dockworker|laborer|waiter|waitress|maid|butler|servant|cook|chef|clerk|cashier|accountant|librarian|desk scholar|scholar|researcher|scientist|doctor|nurse|janitor|custodian)\b",
    # Vulnerable / Non-combatant
    r"\b(child|boy|girl|elder|elderly|invalid|civilian|bystander|onlooker|citizen|customer|patron|passerby|pedestrian)\b",
]

_MARTIAL_RE = [re.compile(p, re.IGNORECASE) for p in MARTIAL_ROLE_PATTERNS]
_CIVILIAN_RE = [re.compile(p, re.IGNORECASE) for p in CIVILIAN_ROLE_PATTERNS]


def is_martial_npc(entity: dict | str, scenario: str = "fantasy") -> bool:
    """
    Determines deterministically whether an NPC is a martial combatant or a civilian bystander.
    Evaluates role, occupation, and description against genre combat archetypes.
    """
    from content import scenario_data
    if scenario_data.has_tag(scenario, "non_combat") or scenario.lower() in ("high_school", "high_school_drama"):
        return False

    if isinstance(entity, str):
        combined = entity.lower()
    elif isinstance(entity, dict):
        role = str(entity.get("role") or entity.get("occupation") or "")
        desc = str(entity.get("description") or "")
        name = str(entity.get("name") or "")
        combined = f"{name} {role} {desc}".lower()
    else:
        return False

    # 1. Hard Civilian Blacklist
    if any(rx.search(combined) for rx in _CIVILIAN_RE):
        # Exception: explicit veteran / combatant overrides civilian trade (e.g. "retired vanguard soldier")
        if any(w in combined for w in ("veteran", "retired soldier", "retired knight", "former mercenary", "battle-hardened", "armed with")):
            return True
        return False

    # 2. Martial Archetype Match
    if any(rx.search(combined) for rx in _MARTIAL_RE):
        return True

    return False


def safe_clamp_delta(val: Any, min_val: int = -10, max_val: int = 10) -> int:
    """Safely converts input value to int and clamps it within [min_val, max_val]."""
    try:
        val_int = int(val)
    except (ValueError, TypeError):
        val_int = 0
    return max(min_val, min(max_val, val_int))


def format_llm_relationship_context(contacts: List[Dict[str, Any]], scenario: str = "default",
                                     scene_npcs: List[Dict[str, Any]] = None, history_text: str = "",
                                     max_items: int = 4, only_present_or_mentioned: bool = False) -> str:
    """
    Format active session contacts into a clear, compact context prompt block for LLMs
    using a 3-tier priority filter (Scene NPCs > Mentioned NPCs > Top Standings).
    If only_present_or_mentioned is True, Tier 3 (unrelated absent contacts) is skipped.
    """
    if not contacts:
        return ""

    scene_npc_names = set()
    if scene_npcs:
        for npc in scene_npcs:
            if isinstance(npc, dict) and npc.get("name"):
                scene_npc_names.add(npc["name"].lower().strip())

    history_lower = (history_text or "").lower()

    prioritized = []
    seen = set()

    # Tier 1: NPCs present in the scene
    for c in contacts:
        c_name = c.get("name", "").lower().strip()
        if c_name and c_name in scene_npc_names and c_name not in seen:
            prioritized.append(c)
            seen.add(c_name)

    # Tier 2: Mentioned in recent history/action
    for c in contacts:
        c_name = c.get("name", "").lower().strip()
        if c_name and c_name in history_lower and c_name not in seen:
            prioritized.append(c)
            seen.add(c_name)

    # Tier 3: Top highest/lowest relationship standings (only if not restricted to present/mentioned)
    if not only_present_or_mentioned:
        sorted_contacts = sorted(contacts, key=lambda x: abs(x.get("relationship_score", 0)), reverse=True)
        for c in sorted_contacts:
            c_name = c.get("name", "").lower().strip()
            if c_name and c_name not in seen and len(prioritized) < max_items:
                prioritized.append(c)
                seen.add(c_name)

    if not prioritized:
        return ""

    entries = []
    for c in prioritized[:max_items]:
        score = c.get("relationship_score", 0)
        track = c.get("track", "platonic")
        tier = get_relationship_tier(score, track, scenario)
        name = c.get("name", "Unknown NPC")
        sign = "+" if score > 0 else ""
        entries.append(f"{name} [{tier['name']}|{sign}{score}]")

    return "NPC STANDINGS: " + "; ".join(entries)


# ==============================================================================
# 3-LAYER ROMANTIC INTENT ENGINE & CONFESSION ELIGIBILITY
# ==============================================================================

from mechanics.narrative.scene.intent import (
    is_romantic_confession_intent as _is_romantic_confession_intent,
)


def is_romantic_confession_intent(text: str) -> bool:
    """
    Evaluates whether an action text or narrative represents a romantic confession / relationship agreement.
    Delegates to the centralized mechanics.narrative.scene.intent engine.
    """
    return _is_romantic_confession_intent(text)


def is_gender_and_orientation_compatible(char_gender: str, npc_gender: str, npc_preferences: list = None) -> bool:
    """
    Evaluates basic romantic compatibility between character gender and NPC gender/preferences.
    Supports hetero, same-sex (lesbian/gay), bi/pan, and open configurations.
    """
    c_gen = str(char_gender or "").lower().strip()
    n_gen = str(npc_gender or "").lower().strip()
    prefs = [str(p).lower() for p in (npc_preferences or [])]

    # If preferences explicitly specify orientation
    if any("straight" in p or "hetero" in p for p in prefs):
        if c_gen and n_gen and c_gen == n_gen:
            return False
    if any("lesbian" in p for p in prefs):
        if c_gen != "female":
            return False
    if any("gay" in p for p in prefs):
        if c_gen != "male":
            return False

    # Default: open/compatible
    return True


def is_romance_blocked_for_npc(
    npc_or_age: Any,
    *,
    role: str = "",
    grade: str = "",
    social_role_type: str = "",
    scenario: str = "",
) -> bool:
    """True when an NPC resolves to 'child' and must be hard-blocked from romance/intimacy."""
    if isinstance(npc_or_age, str):
        if is_child_age_group(npc_or_age):
            return True
        if normalize_age_group(npc_or_age):
            return False
        if role or grade or social_role_type:
            return is_child_age_group(
                derive_age_group(
                    grade=grade,
                    role=role,
                    social_role_type=social_role_type,
                    scen_key=scenario or "fantasy",
                )
            )
        return False

    if not isinstance(npc_or_age, Mapping):
        if role or grade or social_role_type:
            return is_child_age_group(
                derive_age_group(
                    grade=grade,
                    role=role,
                    social_role_type=social_role_type,
                    scen_key=scenario or "fantasy",
                )
            )
        return False

    raw_bi = npc_or_age.get("basic_info")
    if isinstance(raw_bi, str) and raw_bi.strip():
        try:
            parsed_bi = json.loads(raw_bi)
            bi = parsed_bi if isinstance(parsed_bi, Mapping) else {}
        except (TypeError, ValueError):
            bi = {}
    elif isinstance(raw_bi, Mapping):
        bi = raw_bi
    else:
        bi = {}

    raw_app = npc_or_age.get("appearance")
    if isinstance(raw_app, str) and raw_app.strip():
        try:
            parsed_app = json.loads(raw_app)
            app = parsed_app if isinstance(parsed_app, Mapping) else {}
        except (TypeError, ValueError):
            app = {}
    elif isinstance(raw_app, Mapping):
        app = raw_app
    else:
        app = {}

    explicit_age = normalize_age_group(
        npc_or_age.get("age_group") or bi.get("age_group") or app.get("age_group")
    )
    if explicit_age:
        return is_child_age_group(explicit_age)

    raw_age = npc_or_age.get("age")
    if raw_age is None or raw_age == "":
        raw_age = bi.get("age") if bi.get("age") not in (None, "") else app.get("age")
    if raw_age not in (None, ""):
        race_val = str(npc_or_age.get("race") or bi.get("race") or app.get("race") or "").strip()
        num_group = age_group_from_numeric_age(raw_age, race=race_val)
        if num_group:
            return is_child_age_group(num_group)

    eff_role = str(role or npc_or_age.get("role") or bi.get("role") or npc_or_age.get("occupation") or bi.get("occupation") or "").strip()
    eff_grade = str(grade or npc_or_age.get("grade") or bi.get("grade") or "").strip()
    eff_srt = str(social_role_type or npc_or_age.get("social_role_type") or bi.get("social_role_type") or "").strip()
    eff_scen = str(scenario or npc_or_age.get("scenario") or bi.get("scenario") or "fantasy").strip()
    eff_fam = bool(
        npc_or_age.get("is_adult_family")
        or bi.get("is_adult_family")
        or npc_or_age.get("household_role") in ("father", "mother", "guardian")
    )
    derived = derive_age_group(
        grade=eff_grade,
        role=eff_role,
        social_role_type=eff_srt,
        scen_key=eff_scen,
        is_family=eff_fam,
    )
    return is_child_age_group(derived)


def can_trigger_romantic_confession(
    session_id: int,
    character_id: int,
    npc_name: str,
    scenario: str = "high_school_drama"
) -> bool:
    """
    Evaluates whether the dedicated Romance Confession Milestone Choice should appear for an NPC:
    1. High Affinity Threshold: Score >= 100 (Tier 3 Friend/Crush - Romance Route Unlocks)
    2. Social Track: Currently 'platonic'
    3. Peer Eligibility: Student contemporary / peer (not teacher, store clerk, parent)
    4. Gender & Orientation Compatibility: True
    5. Cooldown: Confession cooldown == 0
    """
    if not session_id or not npc_name:
        return False

    import db
    # 1. Cooldown check
    if db.get_confession_cooldown(session_id, npc_name) > 0:
        return False

    # 2. Peer eligibility check
    if not is_contact_eligible(npc_name, scenario=scenario, session_id=session_id):
        return False

    # 3. Contact lookup
    contact = db.get_contact(session_id, npc_name, character_id)
    if not contact:
        return False

    if is_romance_blocked_for_npc(contact, scenario=scenario):
        return False

    # 4. Affinity threshold check (>= 100: Friend / Crush tier unlocks romance route)
    score = contact.get("relationship_score", 0)
    if score < 100:
        return False

    # 5. Track & Romance Status Check: Must currently be platonic and not already romantically involved
    track = str(contact.get("track", "platonic")).lower().strip()
    if track == "romantic":
        return False

    graph_session_id = contact.get("session_id") or session_id
    if graph_session_id:
        try:
            import mechanics.social.relationships.relationship_graph as rg
            c_key = rg.canonical_person_key(contact.get("name", ""))
            partner = rg.get_current_partner(graph_session_id, c_key)
            if partner:
                return False
        except Exception:
            pass

    relations = contact.get("relations") or {}
    romance = relations.get("romance") or {}
    rom_status = str(romance.get("status") or "").lower().strip()
    if rom_status in ("in a relationship", "dating", "married", "engaged", "lovers", "partnered"):
        return False

    current_partner = romance.get("current_partner")
    if current_partner and isinstance(current_partner, dict) and current_partner.get("name"):
        return False

    mems = contact.get("intimate_memories", [])
    if any("start a relationship" in str(m).lower() or "confessed feelings" in str(m).lower() or "agreed to date" in str(m).lower() for m in mems):
        return False

    # 6. Gender & Orientation compatibility
    char = (db.get_character_by_id(character_id) or db.get_character(character_id)) if character_id else None
    char_gen = char.get("gender", "") if char else ""
    npc_gen = contact.get("gender", "")
    npc_prefs = contact.get("preferences", [])
    if not is_gender_and_orientation_compatible(char_gen, npc_gen, npc_prefs):
        return False

    return True


def get_recruitment_cost(affinity: int, level: int = 1) -> int:
    """
    Calculates the gold cost to recruit an NPC into the party in combat scenarios.
    - Affinity >= 100 (Friend+): 0 gold (joins out of loyalty).
    - Affinity = 50 (Acquaintance): 50% of base mercenary contract cost.
    - Affinity <= 0 (Stranger): Full base mercenary contract cost.
    Formula: Base Cost * max(0, 1 - Affinity / 100)
    Base cost scales moderately with party level: 200 + max(1, level) * 50
    """
    if affinity >= 100:
        return 0
    base_cost = 200 + max(1, level) * 50
    affinity_factor = max(0.0, 1.0 - (max(0, affinity) / 100.0))
    return int(base_cost * affinity_factor)


def get_scenario_recruitment_phrasing(
    scenario: str = "fantasy",
    npc_name: str = "them",
    player_name: str = "",
) -> Dict[str, str]:
    """
    Returns genre-appropriate, natural companion recruitment phrasing for choice labels
    and narrative/dialogue directives so NPCs never use immersion-breaking RPG meta-terms
    like 'as a permanent companion' or misinterpret 'party' as a social mixer.
    """
    scen_low = str(scenario or "fantasy").strip().lower()
    npc = str(npc_name or "them").strip() or "them"
    p_poss = f"{player_name}'s" if player_name and player_name.lower() != "you" else "your"

    if scen_low in ("dark_fantasy", "grimdark") or "dark_fantasy" in scen_low:
        group_noun = "retinue"
        alt_nouns = "retinue, warband, or sworn band"
        choice_label = f"Ask {npc} to join forces and travel with your retinue"
    elif "post_apoc" in scen_low or "nuclear" in scen_low or "wasteland" in scen_low:
        group_noun = "group"
        alt_nouns = "survivor group or wasteland crew"
        choice_label = f"Ask {npc} to team up and travel with your group"
    elif "cyberpunk" in scen_low:
        group_noun = "team"
        alt_nouns = "crew or runner team"
        choice_label = f"Ask {npc} to partner up and run with your team"
    elif "anomalous" in scen_low or "urban_fantasy" in scen_low or "paranormal" in scen_low:
        group_noun = "field team"
        alt_nouns = "field team, unit, or group"
        choice_label = f"Ask {npc} to partner up and join your field team"
    elif "sci_fi" in scen_low or "space" in scen_low:
        group_noun = "crew"
        alt_nouns = "crew or tactical squad"
        choice_label = f"Ask {npc} to team up and join your crew"
    elif "steampunk" in scen_low:
        group_noun = "expedition crew"
        alt_nouns = "expedition crew or company"
        choice_label = f"Invite {npc} to partner up and join your expedition crew"
    else:
        group_noun = "party"
        alt_nouns = "adventuring party, band, or retinue"
        choice_label = f"Invite {npc} to join your party and travel together"

    narration_guidance = (
        f"Use natural, in-world phrasing for teaming up (such as 'team up', 'partner up', "
        f"'watch each other's backs', or 'join {p_poss} {alt_nouns}'). "
        f"NEVER use immersion-breaking meta-game phrases like 'permanent companion' or 'party slot', "
        f"and NEVER interpret '{group_noun}' or 'party' as a social celebration, club, or mixer."
    )
    return {
        "group_noun": group_noun,
        "alt_nouns": alt_nouns,
        "choice_label": choice_label,
        "narration_guidance": narration_guidance,
    }


def normalize_recruitment_choice_label(
    label: str,
    scenario: str = "fantasy",
    target_npc: str = "",
) -> str:
    """
    Rewrites rigid/meta recruitment choice labels (e.g. 'Invite X to join your party as a permanent companion'
    or generic 'join your party' in modern/sci-fi/apocalyptic genres) into natural genre-fitting phrasing.
    Preserves paid hire/requisition labels that specify gold cost '(150G)'.
    """
    raw = str(label or "").strip()
    if not raw:
        return raw
    low = raw.lower()
    # Preserve explicit gold-cost contract/requisition buttons
    if re.search(r"\(\d+\s*g\)", low):
        return re.sub(r"\bas\s+a\s+permanent\s+companion\b", "", raw, flags=re.IGNORECASE).strip()

    npc = str(target_npc or "").strip()
    if not npc:
        m = re.search(
            r"(?:invite|ask|recruit|convince|persuade)\s+([A-Z][A-Za-z0-9_\-'\s]{1,40}?)\s+to\s+(?:join|team\s+up|partner\s+up|travel|run\s+with)",
            raw,
        )
        if m:
            npc = m.group(1).strip()
            npc = re.sub(r"^(?:special\s+agent|agent|officer|detective|captain|sir|lady|lord)\s+", "", npc, flags=re.IGNORECASE).strip() or m.group(1).strip()

    scen_low = str(scenario or "fantasy").strip().lower()
    has_meta_suffix = "permanent companion" in low or "party member" in low
    has_generic_party_in_non_fantasy = (
        ("join your party" in low or "join our party" in low or "join the party" in low)
        and scen_low not in ("fantasy", "isekai", "default", "")
    )
    if (has_meta_suffix or has_generic_party_in_non_fantasy) and npc:
        return get_scenario_recruitment_phrasing(scenario=scenario, npc_name=npc)["choice_label"]
    if has_meta_suffix:
        cleaned = re.sub(r"\s+as\s+a\s+permanent\s+companion\b", " and travel together", raw, flags=re.IGNORECASE).strip()
        return cleaned
    return raw


_STUDENT_META_TROPE_ROLES = frozenset({
    "class clown & slacker",
    "class clown",
    "slacker",
    "rebellious delinquent",
    "delinquent",
    "introverted bookworm",
    "bookworm",
    "multi-club volunteer",
    "gamer & tech tinkerer",
    "social media trendsetter",
    "quiet sketch artist",
    "daydreaming indie musician",
    "courtyard gossip informant",
    "cafeteria gamer",
    "honor student & tutor",
    "coffee connoisseur",
    "amateur astronomer",
    "acoustic guitarist",
    "manga illustrator",
    "robotics programmer",
    "transfer athlete & skateboarder",
    "freshman fine arts prodigy",
    "freshman tennis & badminton rookie",
})


def format_public_character_role(
    role: str,
    grade: str = "",
    club: str = "",
    scen_key: str = "",
) -> str:
    """
    Normalizes meta-trope student archetype labels (e.g. 'Class Clown & Slacker',
    'Rebellious Delinquent', 'Introverted Bookworm') and meta personality prefixes
    (e.g. 'Strict Math Teacher') into grounded in-world standings ('Homeroom Classmate',
    'Literature & Book Circle Member', 'Student', 'Math Teacher') for UI cards and dialogue.
    """
    raw = str(role or "").strip()
    if not raw:
        return "Student" if str(grade or "").strip().lower() in ("freshman", "sophomore", "junior", "senior", "student") else ""

    low = raw.lower()
    clean_club = str(club or "").strip()
    has_real_club = clean_club.lower() not in ("", "none", "unaffiliated", "general", "faculty", "town")
    clean_grade = str(grade or "").strip()

    # Strip leading personality/meta adjectives from adult/faculty roles ("Strict Math Teacher" -> "Math Teacher")
    stripped = re.sub(
        r"^(?:strict|grumpy|aloof|eccentric|shy|booming|cynical|gentle|flamboyant|rebellious|introverted|quiet|daydreaming|lazy|cheerful|nerdy)\s+",
        "",
        raw,
        flags=re.IGNORECASE,
    ).strip()

    if low in _STUDENT_META_TROPE_ROLES or any(
        t in low
        for t in (
            "class clown",
            "slacker",
            "delinquent",
            "bookworm",
            "gossip informant",
            "cafeteria gamer",
            "trendsetter",
            "tech tinkerer",
            "coffee connoisseur",
            "indie musician",
            "sketch artist",
        )
    ):
        if has_real_club:
            return f"{clean_club} Member"
        if clean_grade and clean_grade.lower() in ("freshman", "sophomore", "junior", "senior"):
            return f"{clean_grade} Student"
        return "Homeroom Classmate" if "high_school" in str(scen_key or "").lower() else "Student"

    return stripped or raw


def _parse_contact_basic_info(contact: Optional[dict]) -> dict:
    if not contact or not isinstance(contact, dict):
        return {}
    b_info = contact.get("basic_info") or {}
    if isinstance(b_info, str):
        try:
            b_info = json.loads(b_info)
        except Exception:
            b_info = {}
    return b_info if isinstance(b_info, dict) else {}


def collect_met_npc_names(
    session: Optional[dict],
    party_npcs: Optional[list] = None,
    player_char_name: str = "",
) -> Set[str]:
    """
    Canonical set of lowercased NPC names physically encountered by the player
    across active party companions, current scene, persistent scene history, and turn history.
    """
    met_names: Set[str] = set()
    for p in (party_npcs or []):
        if isinstance(p, dict) and p.get("name"):
            met_names.add(str(p["name"]).strip().lower())
        elif isinstance(p, str) and p.strip():
            met_names.add(p.strip().lower())

    if not session or not isinstance(session, dict):
        met_names.discard("")
        met_names.discard("none")
        if player_char_name:
            met_names.discard(player_char_name.strip().lower())
        return met_names

    for n in (session.get("current_npcs") or []):
        if isinstance(n, dict) and n.get("name"):
            met_names.add(str(n["name"]).strip().lower())
        elif isinstance(n, str) and n.strip():
            met_names.add(n.strip().lower())

    dp = session.get("dialogue_partner")
    if isinstance(dp, str) and dp.strip():
        met_names.add(dp.strip().lower())
    elif isinstance(dp, list):
        for item in dp:
            if item and str(item).strip():
                met_names.add(str(item).strip().lower())

    for dp_item in (session.get("dialogue_partners") or []):
        if dp_item and str(dp_item).strip():
            met_names.add(str(dp_item).strip().lower())

    for n in (session.get("met_npc_names") or []):
        if isinstance(n, str) and n.strip():
            met_names.add(n.strip().lower())

    extra = session.get("extra")
    if not isinstance(extra, dict) and isinstance(session.get("extra_json"), str):
        try:
            extra = json.loads(session["extra_json"])
        except Exception:
            extra = {}
    if isinstance(extra, dict):
        for n in (extra.get("met_npc_names") or []):
            if isinstance(n, str) and n.strip():
                met_names.add(n.strip().lower())

    for h in (session.get("history") or []):
        if not isinstance(h, dict):
            continue
        for w in (h.get("witnessed_by") or []):
            if isinstance(w, str) and w.strip():
                met_names.add(w.strip().lower())
        hist_dp = h.get("dialogue_partner")
        if isinstance(hist_dp, str) and hist_dp.strip():
            met_names.add(hist_dp.strip().lower())
        elif isinstance(hist_dp, list):
            for item in hist_dp:
                if item and str(item).strip():
                    met_names.add(str(item).strip().lower())
        for ru in (h.get("relationship_updates") or []):
            if isinstance(ru, dict) and ru.get("npc_name"):
                met_names.add(str(ru["npc_name"]).strip().lower())
        for n in (h.get("current_npcs") or h.get("present_npcs") or []):
            if isinstance(n, dict) and n.get("name"):
                met_names.add(str(n["name"]).strip().lower())
            elif isinstance(n, str) and n.strip():
                met_names.add(n.strip().lower())

    met_names.discard("")
    met_names.discard("none")
    if player_char_name:
        met_names.discard(player_char_name.strip().lower())
    # Anomalous entities (and their disguise aliases) are Folklore Codex subjects, never human Known Characters
    for anom_nm in _collect_session_anomaly_names(session):
        met_names.discard(anom_nm)
    return met_names


def _collect_session_anomaly_names(session: dict) -> set:
    names: set = set()
    if not isinstance(session, dict):
        return names
    for n in (session.get("current_npcs") or []):
        if isinstance(n, dict) and (n.get("is_anomalous_entity") or n.get("non_hostile_anomaly")) and n.get("name"):
            names.add(str(n["name"]).strip().lower())
    for inc in (session.get("daily_incursions") or session.get("daily_breaches") or []):
        if not isinstance(inc, dict):
            continue
        bp = inc.get("anomaly_blueprint") if isinstance(inc.get("anomaly_blueprint"), dict) else {}
        for cand in (
            inc.get("entity_name"),
            bp.get("name"),
            bp.get("canonical_name"),
            (bp.get("disguise_state") or {}).get("disguise_alias") if isinstance(bp.get("disguise_state"), dict) else None,
        ):
            if cand and str(cand).strip():
                names.add(str(cand).strip().lower())
    return names
def _has_real_player_memories(mem_val: Any) -> bool:
    """Returns True ONLY if a memory field contains actual shared player memories (ignoring auto-seeded Past History lore)."""
    if not mem_val:
        return False
    parsed = mem_val
    if isinstance(mem_val, str):
        raw_s = mem_val.strip()
        if raw_s in ("", "[]", "{}"):
            return False
        try:
            import json as _json_mem
            parsed = _json_mem.loads(raw_s)
        except Exception:
            return not raw_s.startswith("Past History:")
    if isinstance(parsed, list):
        for item in parsed:
            s_item = str(item or "").strip()
            if s_item and not s_item.startswith("Past History:"):
                return True
        return False
    if isinstance(parsed, dict):
        return len(parsed) > 0
    return False


def is_contact_blocked(contact: Optional[dict]) -> bool:
    """Returns True if a personal Contact has reached Hostile affinity (<= -50) and blocked player DMs."""
    if not contact or not isinstance(contact, dict):
        return False
    score = int(contact.get("relationship_score", 0) or 0)
    return score <= -50


def is_unmet_preseeded_special_agent(
    contact: Optional[dict],
    met_in_story_names: Optional[Set[str]] = None,
    party_names: Optional[Set[str]] = None,
) -> bool:
    """
    Detects legacy pre-seeded Anomalous Incursions faction colleague records that were
    never actually met in-scene, messaged, or added by player action.
    """
    if not contact or not isinstance(contact, dict):
        return False
    b_info = _parse_contact_basic_info(contact)
    is_agent = bool(
        b_info.get("is_special_agent")
        or contact.get("is_special_agent")
        or b_info.get("anomalous_npc_tag") == "special_agent"
    )
    if not is_agent:
        return False
    score = int(contact.get("relationship_score", 0) or 0)
    if score != 0:
        return False
    c_name = str(contact.get("name") or "").strip().lower()
    if party_names and c_name in party_names:
        return False
    if met_in_story_names and c_name in met_in_story_names:
        return False
    if (
        b_info.get("met_in_person")
        or b_info.get("added_via_peerpulse")
        or b_info.get("exchanged_contact")
        or b_info.get("unlocked_via_friendship")
        or contact.get("last_in_person_ts")
        or b_info.get("last_in_person_ts")
    ):
        return False
    for mem_key in ("recent_memories", "intimate_memories", "rel_history"):
        if _has_real_player_memories(contact.get(mem_key)):
            return False
    return True


def _parse_contact_relations(contact: dict) -> dict:
    raw = contact.get("relations")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return {}


def is_promoted_family_or_cohabitant(contact: dict, b_info: dict | None = None) -> bool:
    """Public check for promoted family / household cohabitant exemptions."""
    if not isinstance(contact, dict):
        return False
    eff_b_info = b_info if isinstance(b_info, dict) else _parse_contact_basic_info(contact)
    return _is_promoted_family_or_cohabitant(contact, eff_b_info)


def _is_promoted_family_or_cohabitant(contact: dict, b_info: dict) -> bool:
    promo_reason = str(contact.get("promotion_reason") or b_info.get("promotion_reason") or "").strip().lower()
    if promo_reason == "family":
        return True
    # Note: contacts.household_role defaults to 'child' in SQLite, so never treat bare 'child' as promoted family,
    # and check basic_info.household_role even when the DB column defaulted to 'child'.
    _promoted_hh_roles = ("father", "mother", "parent", "brother", "sister", "sibling", "twin", "spouse", "husband", "wife")
    hh_roles = {
        str(contact.get("household_role") or "").strip().lower(),
        str(b_info.get("household_role") or "").strip().lower(),
    }
    if hh_roles & set(_promoted_hh_roles):
        return True
    if b_info.get("is_adult_family") or b_info.get("cohabiting_family") is True:
        return True
    rels = _parse_contact_relations(contact)
    if rels.get("cohabiting_family") is True:
        return True
    return False


def _is_non_personal_contact_entity(contact: dict, b_info: dict) -> bool:
    if contact.get("is_dispatch_channel") or b_info.get("is_dispatch_channel"):
        return True
    if (
        contact.get("is_anomalous_entity")
        or b_info.get("is_anomalous_entity")
        or contact.get("anomalous_npc_tag") == "anomaly_entity"
        or b_info.get("anomalous_npc_tag") == "anomaly_entity"
        or str(contact.get("npc_type") or b_info.get("npc_type") or "").lower() == "anomaly"
        or str(contact.get("social_role_type") or b_info.get("social_role_type") or "").lower() == "anomaly"
    ):
        return True
    return False


def should_promote_roster_npc_to_contact(
    npc: dict | None = None,
    *,
    affinity: int | None = None,
    affinity_score: int | None = None,
    exchanged_contact: bool | None = None,
    added_via_peerpulse: bool | None = None,
    has_quest_link: bool = False,
    in_party: bool = False,
    is_family: bool = False,
    scenario: str = "fantasy",
    session_id: int | None = None,
) -> tuple[bool, str]:
    """
    Deterministic Step 1 -> Step 2 promotion threshold from `world_roster` into `contacts`.
    Returns `(should_promote, reason)`.
    """
    npc_dict = npc if isinstance(npc, dict) else {}
    b_info = _parse_contact_basic_info(npc_dict)
    if npc_dict and _is_non_personal_contact_entity(npc_dict, b_info):
        return (False, "")

    eff_scen = str(scenario or npc_dict.get("scenario") or b_info.get("scenario") or "fantasy")
    eff_sess = int(session_id if session_id is not None else (npc_dict.get("session_id") or 0))
    if npc_dict:
        from content import scenario_data
        if scenario_data.is_anomalous_incursions_scenario(eff_scen):
            from mechanics.world.events.anomalous import (
                is_anomalous_scene_entity,
                is_quest_or_disguised_anomaly_name,
            )
            if is_anomalous_scene_entity(npc_dict):
                return (False, "")
            if eff_sess > 0 and is_quest_or_disguised_anomaly_name(eff_sess, str(npc_dict.get("name") or "")):
                return (False, "")

    eff_family = bool(
        is_family
        or _is_promoted_family_or_cohabitant(npc_dict, b_info)
        or npc_dict.get("is_promoted_parent")
        or b_info.get("is_promoted_parent")
    )
    if eff_family:
        return (True, "family")

    if not is_contact_eligible(
        npc_dict if npc_dict.get("name") else str(npc_dict.get("name") or ""),
        role=str(npc_dict.get("role") or b_info.get("role") or ""),
        description=str(npc_dict.get("description") or b_info.get("description") or ""),
        scenario=eff_scen,
        session_id=eff_sess,
        social_role_type=str(npc_dict.get("social_role_type") or b_info.get("social_role_type") or ""),
        grade=str(npc_dict.get("grade") or b_info.get("grade") or ""),
        age_group=str(npc_dict.get("age_group") or b_info.get("age_group") or ""),
    ):
        return (False, "")

    if in_party:
        return (True, "party")

    eff_exchanged = (
        bool(exchanged_contact)
        if exchanged_contact is not None
        else bool(npc_dict.get("exchanged_contact") or b_info.get("exchanged_contact") or npc_dict.get("has_contact_info") is True or b_info.get("has_contact_info") is True)
    )
    if eff_exchanged:
        return (True, "exchanged_contact")

    eff_peerpulse = (
        bool(added_via_peerpulse)
        if added_via_peerpulse is not None
        else bool(npc_dict.get("added_via_peerpulse") or b_info.get("added_via_peerpulse"))
    )
    if eff_peerpulse:
        return (True, "peerpulse")

    if has_quest_link or bool(npc_dict.get("has_quest_link") or b_info.get("has_quest_link")):
        return (True, "quest_link")

    explicit_aff = affinity_score if affinity_score is not None else affinity
    if explicit_aff is not None:
        eff_aff = int(explicit_aff or 0)
    else:
        raw_aff = npc_dict.get("affinity_score")
        if raw_aff is None:
            raw_aff = npc_dict.get("relationship_score", 0)
        eff_aff = int(raw_aff or 0)

    if eff_aff >= 15:
        return (True, "affinity_positive_15")
    if eff_aff <= -10:
        return (True, "affinity_hostile_10")
    return (False, "")


def is_unlocked_contact(
    contact: dict,
    party_names: set[str] = None,
    met_in_story_names: Optional[Set[str]] = None,
    include_party: bool = False,
    *,
    preloaded_session: Optional[Dict[str, Any]] = None,
    skip_session_lookup: bool = False,
) -> bool:
    """
    Determines whether a contact record is eligible to be displayed in the player's
    personal Contacts List (Sidebar Contacts tab and World Codex Contacts).

    Visible only when:
      1. `include_party=True` opt-in for internal resolvers (`archive_search`, etc.), OR
      2. Starting household immediate family / household cohabitant (`_is_promoted_family_or_cohabitant`), OR
      3. Player explicitly exchanged contact info or connected via PeerPulse (`exchanged_contact` / `added_via_peerpulse`).
    """
    if not contact or not isinstance(contact, dict):
        return False
    b_info = _parse_contact_basic_info(contact)
    if _is_non_personal_contact_entity(contact, b_info):
        return False
    if b_info.get("is_desire_room_partner"):
        return True
    if b_info.get("offscreen_ripple_only") and not b_info.get("met_in_person"):
        return False
    if is_unmet_preseeded_special_agent(contact, met_in_story_names=met_in_story_names, party_names=party_names):
        return False
    if include_party and party_names:
        c_nm = str(contact.get("name") or "").strip().lower()
        if c_nm in {str(p).strip().lower() for p in party_names}:
            return True
    if _is_promoted_family_or_cohabitant(contact, b_info):
        return True
    if b_info.get("exchanged_contact") or b_info.get("added_via_peerpulse"):
        return True
    return False


def can_player_dm_contact(
    contact: dict | None,
    party_names: set[str] | None = None,
    *,
    scenario: str = "fantasy",
    preloaded_session: Optional[Dict[str, Any]] = None,
    skip_session_lookup: bool = False,
) -> bool:
    """
    Step 3 Messaging Gate: determines whether the player has unlocked two-way remote
    messaging with an NPC (`exchanged_contact`, PeerPulse connection, or verified
    immediate family / household cohabitant).
    Requires an eligible, non-deceased, non-dispatch, non-blocked contact.
    """
    if not contact or not isinstance(contact, dict):
        return False
    b_info = _parse_contact_basic_info(contact)
    if _is_non_personal_contact_entity(contact, b_info):
        return False
    if contact.get("deceased") or b_info.get("deceased"):
        return False
    if is_contact_blocked(contact):
        return False

    is_family = _is_promoted_family_or_cohabitant(contact, b_info)
    eff_scen = str(scenario or contact.get("scenario") or b_info.get("scenario") or "fantasy")
    sess_val = int(contact.get("session_id") or 0)
    if not is_family:
        if not is_contact_eligible(
            contact,
            scenario=eff_scen,
            session_id=(0 if skip_session_lookup else sess_val),
            preloaded_session=preloaded_session,
            skip_session_lookup=skip_session_lookup,
        ):
            return False

    if (
        is_family
        or bool(b_info.get("exchanged_contact"))
        or bool(b_info.get("added_via_peerpulse"))
    ):
        if b_info.get("offscreen_ripple_only") and not b_info.get("met_in_person"):
            return False
        return True

    return False


def is_npc_discovered_by_player(
    name: str,
    contact: Optional[dict],
    met_in_story_names: Set[str],
    party_names: Optional[Set[str]] = None,
    score_override: Optional[int] = None,
) -> bool:
    """
    Canonical gate for `Known Characters` / World Codex discovery:
    Returns True ONLY if the player has met the character in the story, recruited them,
    explicitly exchanged/accepted contacts, or built direct relationship affinity with them.
    """
    p_name = str(name or "").strip().lower()
    if not p_name or p_name == "none":
        return False
    if p_name in met_in_story_names:
        return True
    if party_names and p_name in party_names:
        return True

    b_info = _parse_contact_basic_info(contact)
    if contact is not None:
        if b_info.get("offscreen_ripple_only") and not (
            b_info.get("met_in_person")
            or contact.get("last_in_person_ts")
            or b_info.get("last_in_person_ts")
            or is_unlocked_contact(contact, party_names, met_in_story_names=met_in_story_names)
        ):
            return False
        if is_unmet_preseeded_special_agent(contact, met_in_story_names=met_in_story_names, party_names=party_names):
            return False

    score = int(contact.get("relationship_score", 0) or 0) if contact is not None else int(score_override or 0)
    if score != 0:
        return True
    if contact is not None and (
        b_info.get("met_in_person")
        or contact.get("last_in_person_ts")
        or b_info.get("last_in_person_ts")
        or is_unlocked_contact(contact, party_names, met_in_story_names=met_in_story_names)
    ):
        return True
    return False


def get_discovered_world_codex_persons(
    session_id: int,
    scenario_key: str,
    char_name: str = "",
) -> tuple[List[dict], Dict[str, tuple]]:
    """
    Returns (unique_persons, contact_scores) for World Codex displays, strictly filtering
    out unencountered background faction/school/special-agent seeds and off-screen ripple placeholders.
    """
    import db
    from content import scenario_data as _sd

    if _sd.is_anomalous_incursions_scenario(scenario_key):
        try:
            from mechanics.characters.rosters.agent_roster import prune_unmet_preseeded_special_agents
            prune_unmet_preseeded_special_agents(session_id)
        except Exception:
            pass

    session = db.get_session(session_id) or {}
    party_npcs = db.get_session_party_npcs(session_id) or []
    party_names = {
        str(p.get("name") or "").strip().lower()
        for p in party_npcs
        if isinstance(p, dict) and p.get("name")
    }
    met_in_story_names = collect_met_npc_names(session, party_npcs=party_npcs, player_char_name=char_name)

    background_seeded_names: Set[str] = set()
    try:
        for sr in (db.get_school_roster(session_id) or []):
            if isinstance(sr, dict) and sr.get("name"):
                background_seeded_names.add(str(sr["name"]).strip().lower())
    except Exception:
        pass
    try:
        extra_roster = session.get("anomalous_agent_roster") or (
            session.get("extra", {}).get("anomalous_agent_roster") if isinstance(session.get("extra"), dict) else []
        )
        for ag in (extra_roster or []):
            if isinstance(ag, dict) and ag.get("name"):
                background_seeded_names.add(str(ag["name"]).strip().lower())
    except Exception:
        pass
    seeded_faction_names: Set[str] = set()
    try:
        for fac in (db.get_factions(session_id) or []):
            if not isinstance(fac, dict):
                continue
            if fac.get("name"):
                seeded_faction_names.add(str(fac["name"]).strip().lower())
            if fac.get("leader"):
                background_seeded_names.add(str(fac["leader"]).strip().lower())
            for mem in (fac.get("members") or []):
                if mem:
                    background_seeded_names.add(str(mem).strip().lower())
            for lr in (fac.get("leadership_roster") or []):
                if isinstance(lr, dict) and lr.get("name"):
                    background_seeded_names.add(str(lr["name"]).strip().lower())
    except Exception:
        pass

    lore = db.get_lorebook(session_id) or {}
    raw_persons = list(lore.get("person", []) or [])

    contact_scores: Dict[str, tuple] = {}
    contact_by_name: Dict[str, dict] = {}
    raw_c: List[dict] = []
    try:
        raw_c = db.get_contacts(session_id) or []
        for c in raw_c:
            c_n = str(c.get("name") or "").strip().lower()
            if c_n:
                contact_by_name[c_n] = c
                contact_scores[c_n] = (c.get("relationship_score", 0), c.get("track", "platonic"))
    except Exception:
        pass

    player_low = str(char_name or "").strip().lower()
    persons: List[dict] = []
    for p in raw_persons:
        p_n = str(p.get("name") or "").strip()
        p_low = p_n.lower()
        if not p_n or p_low in ("", "none", player_low):
            continue
        matched_c = contact_by_name.get(p_low)
        p_fac_low = str(p.get("faction") or "").strip().lower()
        if p_low in background_seeded_names or (p_fac_low and p_fac_low in seeded_faction_names) or matched_c is not None:
            if not is_npc_discovered_by_player(
                p_low,
                matched_c,
                met_in_story_names,
                party_names=party_names,
                score_override=int(p.get("relationship_score", 0) or 0),
            ):
                continue
        persons.append(p)

    seen = {
        str(p.get("name") or "").strip().lower()
        for p in persons
        if str(p.get("name") or "").strip().lower() not in ("", "none")
    }
    for c in raw_c:
        c_n = str(c.get("name") or "").strip()
        c_low = c_n.lower()
        if c_n and c_low not in seen and c_low not in ("none", player_low):
            if not is_npc_discovered_by_player(c_low, c, met_in_story_names, party_names=party_names):
                continue
            b_info = _parse_contact_basic_info(c)
            persons.append({
                "name": c_n,
                "role": b_info.get("role") or b_info.get("occupation") or "Contact",
                "race": c.get("race") or b_info.get("race") or "Unknown",
                "gender": c.get("gender") or b_info.get("gender") or "Unknown",
                "description": b_info.get("description") or "",
                "entity_type": "person",
            })
            seen.add(c_low)

    # Also synthesize any NPCs in met_in_story_names / current_npcs not yet in lorebook or contacts
    school_dir_map: Dict[str, dict] = {}
    try:
        for sr in (db.get_school_roster(session_id) or []):
            if isinstance(sr, dict) and sr.get("name"):
                school_dir_map[str(sr["name"]).strip().lower()] = sr
    except Exception:
        pass
    curr_npcs_list = session.get("current_npcs") or []
    for met_low in met_in_story_names:
        if met_low in seen or met_low in ("", "none", player_low):
            continue
        sr_entry = school_dir_map.get(met_low)
        curr_entry = next(
            (n for n in curr_npcs_list if isinstance(n, dict) and str(n.get("name") or "").strip().lower() == met_low),
            None,
        )
        disp_name = (sr_entry.get("name") if sr_entry else None) or (curr_entry.get("name") if curr_entry else met_low.title())
        persons.append({
            "name": disp_name,
            "role": (sr_entry.get("role") if sr_entry else None) or (curr_entry.get("role") if curr_entry else "Acquaintance"),
            "race": (sr_entry.get("race") if sr_entry else None) or (curr_entry.get("race") if curr_entry else "human"),
            "gender": (sr_entry.get("gender") if sr_entry else None) or (curr_entry.get("gender") if curr_entry else "female"),
            "description": (sr_entry.get("personality_summary") if sr_entry else None) or (curr_entry.get("description") if curr_entry else ""),
            "entity_type": "person",
        })
        seen.add(met_low)

    unique_persons: List[dict] = []
    unique_seen: Set[str] = set()
    from content import scenario_data as _sd_wcp
    is_anom_wcp = _sd_wcp.is_anomalous_incursions_scenario(scenario_key)
    for p in persons:
        n = str(p.get("name") or "").strip()
        if n and n.lower() not in unique_seen and n.lower() != "none":
            unique_seen.add(n.lower())
            p_copy = dict(p)
            if is_anom_wcp:
                try:
                    from mechanics.characters.rosters.anomalous_npc_tags import (
                        classify_anomalous_npc_tag,
                        format_anomalous_tag_label,
                    )
                    t_val = classify_anomalous_npc_tag(p_copy, session_id=session_id, scen_key=scenario_key)
                    p_copy["anomalous_npc_tag"] = t_val
                    p_copy["anomalous_tag_label"] = format_anomalous_tag_label(t_val)
                    matched_c_wcp = contact_by_name.get(n.lower())
                    if isinstance(matched_c_wcp, dict):
                        cb_wcp = _parse_contact_basic_info(matched_c_wcp)
                        if cb_wcp.get("deceased"):
                            p_copy["deceased"] = True
                except Exception:
                    pass
            unique_persons.append(p_copy)

    return unique_persons, contact_scores


def calculate_contact_exchange_dc(target_npc_data: dict, scenario: str = "default") -> int:
    """
    Calculates the skill check difficulty (DC) for asking a non-friend character for their
    phone number / contact info in modern scenarios with smartphone mechanics.

    Affinity-Scaled Base DC:
    - Negative (< 0): base 18 (clamped 14..20)
    - Cold Stranger (0..24): base 16 (clamped 11..20)
    - Warm Stranger (25..49): base 15 (clamped 11..19)
    - Early Acquaintance (50..74): base 10 (clamped 7..13)
    - Close Acquaintance (75..99): base 9 (clamped 7..12)
    - Friend+ (>= 100): base 6 (clamped 5..10)

    Modified by character traits and intimate openness:
    - Shameless / Flirty / Outgoing / Bold characters are more open (-2 to -4 DC).
    - Shy / Reserved / Cautious / Tsundere / Guarded characters are more reluctant (+2 to +4 DC).
    """
    base_dc = 16
    if not target_npc_data or not isinstance(target_npc_data, dict):
        return base_dc

    score = int(target_npc_data.get("relationship_score", target_npc_data.get("score", 0)) or 0)
    if score < 0:
        base_dc, min_dc, max_dc = 18, 14, 20
    elif score < 25:
        base_dc, min_dc, max_dc = 16, 11, 20
    elif score < 50:
        base_dc, min_dc, max_dc = 15, 11, 19
    elif score < 75:
        base_dc, min_dc, max_dc = 10, 7, 13
    elif score < 100:
        base_dc, min_dc, max_dc = 9, 7, 12
    else:
        base_dc, min_dc, max_dc = 6, 5, 10

    traits = [str(t).lower() for t in (target_npc_data.get("traits") or target_npc_data.get("unlocked_traits") or [])]
    b_inf = target_npc_data.get("basic_info") or {}
    if isinstance(b_inf, str):
        try:
            b_inf = json.loads(b_inf)
        except Exception:
            b_inf = {}
    desc = str(target_npc_data.get("description") or b_inf.get("description", "")).lower()
    mannerisms = str(target_npc_data.get("mannerisms") or b_inf.get("mannerisms", "")).lower()
    app = target_npc_data.get("appearance") or {}
    if isinstance(app, str):
        try:
            app = json.loads(app)
        except Exception:
            app = {}

    all_text = " ".join(traits) + " " + desc + " " + mannerisms

    # Positive modifiers (open, shameless, extrovert, flirty, popular)
    open_keywords = ("shameless", "flirty", "outgoing", "extrovert", "popular", "bold", "daring", "charismatic", "playful", "teasing", "free-spirited")
    if any(k in all_text for k in open_keywords):
        base_dc -= 2
        if any(k in all_text for k in ("shameless", "very flirty", "promiscuous", "wild")):
            base_dc -= 2

    # Negative modifiers (shy, guarded, reserved, tsundere, cautious)
    guarded_keywords = ("shy", "reserved", "cautious", "tsundere", "guarded", "introvert", "conservative", "strict", "disciplined", "aloof", "prickly", "distrustful")
    if any(k in all_text for k in guarded_keywords):
        base_dc += 2
        if any(k in all_text for k in ("tsundere", "deeply distrustful", "extremely shy", "paranoid")):
            base_dc += 2

    # Intimate openness modifier (canonical tier + With-You Comfort)
    from mechanics.intimacy import compute_with_you_comfort, normalize_demeanor_id, normalize_openness_tier

    raw_open = app.get("erotic_openness") or app.get("openness") or ""
    if raw_open not in ("", None):
        op_tier = normalize_openness_tier(raw_open)
        rel_track = str(
            target_npc_data.get("relationship_track")
            or target_npc_data.get("track")
            or ("romantic" if score >= 100 else "platonic")
        )
        shared_cnt = int(
            (target_npc_data.get("shared_intimacy_stats") or {}).get("shared_encounters")
            or len(target_npc_data.get("gameplay_intimate_events") or [])
            or 0
        )
        comfort = compute_with_you_comfort(
            op_tier,
            relationship_score=score,
            relationship_track=rel_track,
            shared_intimate_count=shared_cnt,
            is_hostile=(str(target_npc_data.get("disposition") or "").lower() == "hostile"),
        )
        if op_tier == "shameless":
            base_dc -= 3
        elif op_tier == "bold":
            base_dc -= 2
        elif op_tier == "prude":
            if comfort["stage"] == "trusting_private":
                base_dc += 0
            elif comfort["stage"] == "warming_up":
                base_dc += 1
            else:
                base_dc += 3

    raw_dem = app.get("intimate_demeanor") or app.get("demeanor") or ""
    dem_id = normalize_demeanor_id(raw_dem, default="")
    demeanor = str(raw_dem).lower()
    if dem_id in ("witty", "candid", "ardent", "sultry") or (
        not dem_id
        and any(k in demeanor for k in ("forward", "bold", "shameless", "playful", "bantering", "blunt", "teasing", "passionate", "vocal"))
    ):
        base_dc -= 1
    elif dem_id in ("bashful", "composed") or (
        not dem_id
        and any(k in demeanor for k in ("tsundere", "haughty", "guarded", "defensive", "cold", "hesitant", "flustered", "poised", "articulate"))
    ):
        base_dc += 1

    return max(min_dc, min(max_dc, base_dc))


def resolve_session_player_character(
    session_id: int = 0,
    character_id: int = 0,
    user_id: int = 0,
    session: Optional[dict[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    """Resolves the player character bound to a session/character_id before falling back to active user slot."""
    import db as _db_pc

    cid = int(character_id or 0)
    sid = int(session_id or 0)
    if cid > 0:
        row = _db_pc.get_character_by_id(cid)
        if isinstance(row, dict):
            return dict(row)
    sess_row = session if isinstance(session, dict) else (_db_pc.get_session(sid) if sid > 0 else None)
    sess_cid = int((sess_row or {}).get("character_id") or 0) if isinstance(sess_row, dict) else 0
    if sess_cid > 0 and not user_id:
        row = _db_pc.get_character_by_id(sess_cid)
        if isinstance(row, dict):
            return dict(row)
    lookup_uid = int(user_id or ((sess_row or {}).get("host_user_id") if isinstance(sess_row, dict) else 0) or 0)
    if lookup_uid > 0:
        row = _db_pc.get_character(lookup_uid, session_id=(sid if sid > 0 else None))
        if isinstance(row, dict):
            return dict(row)
    return None


def _apply_hobbies_topics_fow_projection(
    c: dict[str, Any],
    *,
    scen_key: str,
    disc_rows: list[dict[str, Any]],
    exempt_basic: bool,
    debug_reveal_all: bool,
    lang: str,
    derived_ht: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Project hobbies, topics, and seasonal tastes with Fog-of-War masking and Likes/Dislikes folding."""
    from mechanics.characters.traits.hobbies_topics import (
        derive_npc_hobbies_and_topics,
        get_hobby_display_label,
        get_season_display_label,
        get_topic_display_label,
        get_weather_group_display_label,
        resolve_topic_id,
    )
    from mechanics.social.conversation import locales as _conv_locales

    ht = dict(derived_ht) if isinstance(derived_ht, Mapping) else derive_npc_hobbies_and_topics(c, scenario=scen_key)
    slot_mask = _conv_locales.get_masked_placeholder("slot", lang=lang)

    cats = (
        "hobby",
        "liked_topic",
        "disliked_topic",
        "liked_weather",
        "disliked_weather",
        "liked_season",
        "disliked_season",
        "favorite_festival",
    )
    wildcards: set[str] = set()
    disc_vals: dict[str, set[str]] = {cat: set() for cat in cats}
    for row in disc_rows or ():
        if not isinstance(row, Mapping):
            continue
        fcat = str(row.get("fact_category") or "").strip().lower()
        fkey = str(row.get("fact_key") or "").strip().lower()
        fval = str(row.get("fact_value") or "").strip().lower()
        if fcat in cats and (fkey.endswith(":*") or fval == "*"):
            wildcards.add(fcat)
            continue
        if fcat not in disc_vals:
            continue
        if fval:
            disc_vals[fcat].add(fval)
            if fcat in ("liked_topic", "disliked_topic"):
                disc_vals[fcat].add(resolve_topic_id(fval))
        if ":" in fkey:
            suffix = fkey.split(":", 1)[1].strip()
            if suffix and suffix != "*":
                disc_vals[fcat].add(suffix)
                if fcat in ("liked_topic", "disliked_topic"):
                    disc_vals[fcat].add(resolve_topic_id(suffix))

    def _is_revealed(cat: str, item_id: str, label: str = "") -> bool:
        if debug_reveal_all or exempt_basic or (cat in wildcards):
            return True
        known = disc_vals.get(cat) or set()
        id_low = str(item_id or "").strip().lower()
        lbl_low = str(label or "").strip().lower()
        return bool((id_low and id_low in known) or (lbl_low and lbl_low in known))

    def _fold_unique(target_key: str, additions: list[str]) -> None:
        if not additions:
            return
        cur = [str(x) for x in (c.get(target_key) or []) if str(x).strip()]
        seen_low = {item.strip().lower() for item in cur}
        for add in additions:
            clean = str(add or "").strip()
            if clean and clean.lower() not in seen_low:
                seen_low.add(clean.lower())
                cur.append(clean)
        c[target_key] = cur

    raw_hobbies = list(ht.get("hobbies") or [])
    raw_liked_topics = list(ht.get("liked_topics") or [])
    raw_disliked_topics = list(ht.get("disliked_topics") or [])
    raw_liked_season = str(ht.get("liked_season") or "")
    raw_disliked_season = str(ht.get("disliked_season") or "")
    raw_liked_weather = str(ht.get("liked_weather") or "")
    raw_disliked_weather = str(ht.get("disliked_weather") or "")
    raw_fav_fest = str(ht.get("favorite_festival") or "")
    raw_fav_fest_title = str(ht.get("favorite_festival_title") or "")

    discovered_hobbies: list[str] = []
    masked_hobbies: list[str] = []
    for hid in raw_hobbies:
        lbl = get_hobby_display_label(hid)
        if _is_revealed("hobby", hid, lbl):
            discovered_hobbies.append(hid)
            masked_hobbies.append(lbl)
        else:
            masked_hobbies.append(slot_mask)

    fold_likes: list[str] = []
    fold_dislikes: list[str] = []

    discovered_liked_topics: list[str] = []
    masked_liked_topics: list[str] = []
    for tid in raw_liked_topics:
        lbl = get_topic_display_label(tid, scenario=scen_key)
        if _is_revealed("liked_topic", tid, lbl):
            discovered_liked_topics.append(tid)
            masked_liked_topics.append(lbl)
            fold_likes.append(
                _conv_locales.get_topic_label(tid, lang=lang, scenario=scen_key) if lang and lang != "en" else lbl
            )
        else:
            masked_liked_topics.append(slot_mask)

    discovered_disliked_topics: list[str] = []
    masked_disliked_topics: list[str] = []
    for tid in raw_disliked_topics:
        lbl = get_topic_display_label(tid, scenario=scen_key)
        if _is_revealed("disliked_topic", tid, lbl):
            discovered_disliked_topics.append(tid)
            masked_disliked_topics.append(lbl)
            fold_dislikes.append(
                _conv_locales.get_topic_label(tid, lang=lang, scenario=scen_key) if lang and lang != "en" else lbl
            )
        else:
            masked_disliked_topics.append(slot_mask)

    ls_lbl = get_season_display_label(raw_liked_season)
    if raw_liked_season and _is_revealed("liked_season", raw_liked_season, ls_lbl):
        c["liked_season"] = ls_lbl
        c["liked_season_key"] = raw_liked_season
        fold_likes.append(ls_lbl)
    else:
        c["liked_season"] = slot_mask if raw_liked_season else ""
        c["liked_season_key"] = slot_mask if raw_liked_season else ""

    ds_lbl = get_season_display_label(raw_disliked_season)
    if raw_disliked_season and _is_revealed("disliked_season", raw_disliked_season, ds_lbl):
        c["disliked_season"] = ds_lbl
        c["disliked_season_key"] = raw_disliked_season
        fold_dislikes.append(ds_lbl)
    else:
        c["disliked_season"] = slot_mask if raw_disliked_season else ""
        c["disliked_season_key"] = slot_mask if raw_disliked_season else ""

    lw_lbl = get_weather_group_display_label(raw_liked_weather)
    if raw_liked_weather and _is_revealed("liked_weather", raw_liked_weather, lw_lbl):
        c["liked_weather"] = lw_lbl
        c["liked_weather_key"] = raw_liked_weather
        fold_likes.append(
            _conv_locales.get_weather_group_label(raw_liked_weather, lang=lang) if lang and lang != "en" else lw_lbl
        )
    else:
        c["liked_weather"] = slot_mask if raw_liked_weather else ""
        c["liked_weather_key"] = slot_mask if raw_liked_weather else ""

    dw_lbl = get_weather_group_display_label(raw_disliked_weather)
    if raw_disliked_weather and _is_revealed("disliked_weather", raw_disliked_weather, dw_lbl):
        c["disliked_weather"] = dw_lbl
        c["disliked_weather_key"] = raw_disliked_weather
        fold_dislikes.append(
            _conv_locales.get_weather_group_label(raw_disliked_weather, lang=lang) if lang and lang != "en" else dw_lbl
        )
    else:
        c["disliked_weather"] = slot_mask if raw_disliked_weather else ""
        c["disliked_weather_key"] = slot_mask if raw_disliked_weather else ""

    if raw_fav_fest and _is_revealed("favorite_festival", raw_fav_fest, raw_fav_fest_title):
        c["favorite_festival"] = raw_fav_fest
        c["favorite_festival_title"] = raw_fav_fest_title or raw_fav_fest
        fold_likes.append(raw_fav_fest_title or raw_fav_fest)
    else:
        c["favorite_festival"] = slot_mask if raw_fav_fest else ""
        c["favorite_festival_title"] = slot_mask if raw_fav_fest else ""

    c["hobbies"] = masked_hobbies
    c["discovered_hobbies"] = discovered_hobbies
    c["liked_topics"] = masked_liked_topics
    c["disliked_topics"] = masked_disliked_topics
    c["discovered_liked_topics"] = discovered_liked_topics
    c["discovered_disliked_topics"] = discovered_disliked_topics

    if not debug_reveal_all and not exempt_basic:
        raw_bi = c.get("basic_info")
        if isinstance(raw_bi, dict) and "hobbies" in raw_bi:
            b_copy = dict(raw_bi)
            b_copy.pop("hobbies", None)
            c["basic_info"] = b_copy
        elif isinstance(raw_bi, str) and raw_bi.strip().startswith("{"):
            try:
                parsed_bi = json.loads(raw_bi)
                if isinstance(parsed_bi, dict) and "hobbies" in parsed_bi:
                    parsed_bi.pop("hobbies", None)
                    c["basic_info"] = json.dumps(parsed_bi)
            except (ValueError, TypeError):
                pass

    _fold_unique("preferences", fold_likes)
    _fold_unique("dislikes", fold_dislikes)
    return ht


def enrich_contact_dossier(
    c_raw: dict,
    session_id: int,
    scen_key: str,
    debug_reveal_all: bool = False,
    phys_st: dict | None = None,
    preloaded_discoveries: list[dict] | None = None,
    lang: str = "en",
    party_npc_keys: set[str] | None = None,
    kin_npc_keys: set[str] | None = None,
    romantic_npc_keys: set[str] | None = None,
    *,
    read_only: bool = False,
    preloaded_party_npcs: list[dict] | None = None,
    preloaded_faction_state: dict | None = None,
    preloaded_agent_roster: list[dict] | None = None,
    preloaded_session: dict | None = None,
    player_char: dict | None = None,
) -> dict:
    """Shared deterministic NPC Contact Dossier enrichment for the Web Codex/Phone API."""
    import mechanics.characters.persona
    import mechanics.characters.genealogy
    import mechanics.intimacy
    from mechanics.characters.persona import (
        infer_contact_gender,
        clean_attribute_list_string,
    )
    from mechanics.intimacy import (
        enforce_intimacy_safeguard_invariants,
        is_romantic_milestone_str,
    )
    from mechanics.intimacy.appearance import normalize_appearance
    from mechanics.intimacy.formatting import format_intimate_profile_sections
    from content.scenario_data import is_nsfw_scenario

    c = dict(c_raw)
    score = int(c.get("relationship_score", 0) or 0)
    if debug_reveal_all:
        info_level = 3
    elif hasattr(mechanics.characters.persona, "get_contact_info_level"):
        info_level = mechanics.characters.persona.get_contact_info_level(c)
    else:
        info_level = get_unlocked_info_level(score)

    c_basic = c.get("basic_info") or {}
    _stored_g = str(c.get("gender") or c_basic.get("gender") or "").strip().lower()
    if _stored_g and _stored_g not in ("unknown", "none", "n/a", "null", ""):
        c_gender = _stored_g
    else:
        c_gender = infer_contact_gender(c) or "female"
    c_race = str(c.get("race") or c_basic.get("race") or (c.get("appearance") or {}).get("race") or "")
    c_desc = c_basic.get("description", "")
    if isinstance(c_desc, dict):
        c_desc = " ".join(str(v) for v in c_desc.values() if v)
    c_traits = list(c.get("unlocked_traits", [])) or list(c.get("traits", []))
    c_role = str(c_basic.get("role") or c_basic.get("occupation") or c.get("role") or "")
    c_grade = str(c_basic.get("grade") or c.get("grade") or "")
    c_club = str(c_basic.get("club") or c_basic.get("faction") or c.get("club") or "")
    public_role = format_public_character_role(c_role, grade=c_grade, club=c_club, scen_key=scen_key)
    c["public_role"] = public_role or c_role
    if c_role and public_role and public_role != c_role:
        c["archetype_trope"] = c_role
        if isinstance(c_basic, dict):
            c_basic["archetype_trope"] = c_role
            c_basic["public_role"] = public_role

    raw_prefs = c.get("preferences") or []
    if not c_traits or not raw_prefs:
        try:
            gen_traits, gen_prefs = mechanics.characters.persona.split_traits_and_preferences(
                c_traits, raw_prefs,
                role=c_role, race=c_race or "human", seed_str=f"{c.get('name')}_{c_desc}"
            )
            if not c_traits:
                c_traits = gen_traits
                c["unlocked_traits"] = gen_traits
                c["traits"] = gen_traits
            if not raw_prefs:
                raw_prefs = gen_prefs
                c["preferences"] = gen_prefs
        except Exception:
            pass

    skill_modifier = get_relationship_modifier(score)
    dislikes = c.get("dislikes")
    clean_likes = None
    try:
        cat_likes, cat_dislikes = mechanics.characters.persona.categorize_likes_and_dislikes(
            raw_prefs, traits=c_traits
        )
        if not dislikes and cat_dislikes:
            dislikes = cat_dislikes
        if cat_likes:
            clean_likes = cat_likes
    except Exception:
        pass

    if dislikes:
        dislike_set = {str(d).lower().strip() for d in dislikes}
        if clean_likes:
            c["preferences"] = [l for l in clean_likes if str(l).lower().strip() not in dislike_set]
        else:
            c["preferences"] = [p for p in raw_prefs if str(p).lower().strip() not in dislike_set]
    elif clean_likes:
        c["preferences"] = clean_likes

    # 1. Synchronize & format Relations, Romantic Standing, and Family Tree
    try:
        existing_rels = c.get("relations")
        if (
            read_only
            and isinstance(existing_rels, dict)
            and (existing_rels.get("family") is not None or existing_rels.get("romance") is not None)
        ):
            relations = dict(existing_rels)
            # In-memory read-only sync of romantic ex_partners from intimate_events (excluding FWB / Casual Hookup / Secret Affair)
            _rom_cur = dict(relations.get("romance") or {}) if isinstance(relations.get("romance"), dict) else {}
            _ex_list = list(_rom_cur.get("ex_partners") or [])
            _seen_ex_n = {
                str(ep.get("name") if isinstance(ep, dict) else ep).strip().lower()
                for ep in _ex_list
                if ep
            }
            _p_evs = c.get("past_intimate_events") or []
            if isinstance(_p_evs, list) and _p_evs:
                from mechanics.intimacy.generation import extract_partner_context, strip_partner_context_from_role
                for _ev in _p_evs:
                    if not isinstance(_ev, dict):
                        continue
                    _p_nm = str(_ev.get("partner_name") or "").strip()
                    _p_rl = str(_ev.get("partner_role") or "").strip()
                    _p_ns = str(_ev.get("narrative_summary") or "").strip()
                    if not _p_nm or _p_nm.lower() in _seen_ex_n:
                        continue
                    if extract_partner_context(_p_rl, _p_ns, bool(_ev.get("is_secret_affair"))) == "ex_partner":
                        _seen_ex_n.add(_p_nm.lower())
                        _ex_list.append({
                            "name": _p_nm,
                            "role": strip_partner_context_from_role(_p_rl),
                            "notes": "Past Romantic / Intimate Partner",
                        })
                if _ex_list and _rom_cur.get("ex_partners") != _ex_list:
                    _rom_cur["ex_partners"] = _ex_list
                    relations["romance"] = _rom_cur
        else:
            # Preserve real session_id for deterministic seed derivation while passing read_only=True
            # so dossier reads never mutate SQLite or diverge from generate_past_intimate_history's seed.
            relations = mechanics.characters.genealogy.ensure_contact_relations(
                c,
                session_id=session_id,
                scenario=scen_key,
                read_only=read_only,
            )
    except Exception:
        relations = c.get("relations") if isinstance(c.get("relations"), dict) else {}

    try:
        disclosed_relations = mechanics.characters.genealogy.format_relations_for_disclosure(
            relations, info_level=info_level, debug_reveal=debug_reveal_all
        )
    except Exception:
        disclosed_relations = {}

    c["relations"] = relations
    c["disclosed_relations"] = disclosed_relations
    if relations.get("household_id"):
        c["household_id"] = relations["household_id"]
    if relations.get("residence_location"):
        c["residence_location"] = relations["residence_location"]
    family_tree = relations.get("family") or c.get("family_tree") or []
    c["family_tree"] = family_tree

    raw_app = dict(c.get("appearance") or {})
    raw_app["intimate_memories"] = list(c.get("intimate_memories", []))
    c_name = str(c.get("name") or c_basic.get("name") or "").strip()
    app = normalize_appearance(
        raw_app,
        gender=c_gender,
        race=c_race or "human",
        scen_key=scen_key,
        desc=c_desc,
        traits=c_traits,
        role=c_role,
        name=c_name
    )
    app["intimate_memories"] = list(c.get("intimate_memories", []))
    app = enforce_intimacy_safeguard_invariants(app, gender=c_gender)
    raw_unmasked_app = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in app.items()}

    _SFW_STRIPPED_APP_KEYS = (
        "anatomy", "experience", "undergarments", "bra", "underwear",
        "breast_size", "penis_size", "asset_texture", "rear_size", "rear_texture",
        "intercourse_experience", "oral_experience", "manual_experience", "anal_experience",
        "virginity_intercourse", "virginity_oral", "virginity_manual", "virginity_anal",
        "erotic_openness", "openness", "openness_revealed",
        "intimate_demeanor", "intimate_dynamic",
        "turn_ons", "turn_offs", "desires_and_kinks", "erogenous_zones", "sensitive_spots",
        "kinks", "fetishes", "favorite_acts", "disliked_acts", "act_likes", "act_dislikes",
        "past_intimate_history", "past_intimate_entries", "intimate_memories",
        "intimate_revealed", "intercourse_revealed", "oral_revealed", "manual_revealed",
        "anal_revealed", "demeanor_revealed", "dynamic_revealed",
        "sensitive_spots_revealed", "turn_ons_revealed", "turn_offs_revealed",
        "fetishes_revealed", "act_preferences_revealed", "underwear_revealed", "all_revealed",
    )
    is_nsfw_scen = bool(is_nsfw_scenario(scen_key))
    c["is_nsfw"] = is_nsfw_scen
    raw_mems_snapshot = list(c.get("intimate_memories") or app.get("intimate_memories") or [])

    if is_nsfw_scen:
        i_exp_val = str(app.get("intercourse_experience") or app.get("virginity_intercourse") or "virgin").strip().lower()
        o_exp_val = str(app.get("oral_experience") or app.get("virginity_oral") or "inexperienced").strip().lower()
        m_exp_val = str(app.get("manual_experience") or app.get("virginity_manual") or "inexperienced").strip().lower()
        a_exp_val = str(app.get("anal_experience") or app.get("virginity_anal") or "inexperienced").strip().lower()

        had_first_time = bool(app.get("had_first_time_with_player")) and (i_exp_val == "non_virgin")
        past_history = c.get("past_intimate_entries") or c.get("past_intimate_history") or app.get("past_intimate_entries") or app.get("past_intimate_history")
        if isinstance(past_history, list):
            past_history = [str(p).replace("Past History:", "").strip() for p in past_history if str(p).strip()]
        elif isinstance(past_history, str) and past_history.strip():
            past_history = [s.replace("Past History:", "").strip() for s in past_history.splitlines() if s.strip()]
        else:
            past_history = []

        if not past_history and c.get("intimate_memories"):
            past_mems = [str(m).replace("Past History:", "").strip() for m in c.get("intimate_memories") if str(m).startswith("Past History:")]
            if past_mems:
                past_history = past_mems

        is_virgin_shared = any("shared first time with you" in str(p) for p in past_history)

        from mechanics.intimacy.generation import (
            resolve_non_player_existing_partner as _resolve_np_partner,
            sanitize_past_history_against_player_partner as _sanitize_ph_player,
        )
        _player_names_for_dossier: list[str] = []
        if isinstance(player_char, dict) and player_char.get("name"):
            _player_names_for_dossier.append(str(player_char["name"]))
        if isinstance(preloaded_session, dict) and preloaded_session.get("character_name"):
            _player_names_for_dossier.append(str(preloaded_session["character_name"]))
        _has_ep_dos, _ep_name_dos, _ep_role_dos = _resolve_np_partner(
            relations,
            basic_info=c_basic,
            npc_id=str(c.get("npc_id") or ""),
            is_desire_room_partner=bool(c.get("is_desire_room_partner")),
            player_names=_player_names_for_dossier,
        )

        if had_first_time:
            past_history = ["Virgin (No prior intimate history before meeting you; shared first time with you)"]
        elif not past_history or (is_virgin_shared and not had_first_time):
            try:
                import hashlib
                name_str = str(c.get("name") or c.get("npc_id") or "npc").strip()
                c_race_val = str(c.get("race") or app.get("race") or "human")
                sess_seed = c.get("session_id") or session_id or 0
                seed_str = mechanics.intimacy.compute_past_history_seed(
                    name_str, race=c_race_val, session_seed=str(sess_seed)
                )
                hash_val = int(hashlib.md5(seed_str.encode("utf-8")).hexdigest(), 16)
                c_gender_val = str(c.get("gender") or app.get("gender") or "female")
                open_val = str(app.get("erotic_openness") or app.get("openness") or "moderate")
                pred_i = str(app.get("predetermined_intercourse") or "").strip().lower()

                if (i_exp_val in ("virgin", "inexperienced", "") or pred_i == "virgin") and o_exp_val in ("inexperienced", "unknown", "") and m_exp_val in ("inexperienced", "unknown", "") and a_exp_val in ("inexperienced", "unknown", ""):
                    past_history = ["Virgin (No prior intimate history before meeting you)"]
                else:
                    _pref_ex_list = []
                    _rom_pref = (relations.get("romance") or {}) if isinstance(relations, dict) else {}
                    for _ep in (_rom_pref.get("ex_partners") or []):
                        if isinstance(_ep, dict) and _ep.get("name"):
                            _pref_ex_list.append({
                                "partner_name": str(_ep["name"]).strip(),
                                "partner_role": str(_ep.get("role") or "Former Classmate").strip(),
                                "partner_context": "ex_partner",
                            })
                    past_data = mechanics.intimacy.generate_past_intimate_history(
                        hash_val=hash_val,
                        race=c_race_val,
                        gender=c_gender_val,
                        scenario=scen_key,
                        openness=open_val,
                        intercourse=i_exp_val,
                        oral=o_exp_val,
                        manual=m_exp_val,
                        anal=a_exp_val,
                        has_existing_partner=_has_ep_dos,
                        existing_partner_name=_ep_name_dos,
                        existing_partner_role=_ep_role_dos,
                        act_likes=app.get("act_likes"),
                        preferred_ex_partners=_pref_ex_list or None,
                    )
                    if past_data and past_data.get("entries"):
                        past_history = [str(e).replace("Past History:", "").strip() for e in past_data["entries"]]
                    elif past_data and past_data.get("entry"):
                        past_history = [str(past_data["entry"]).replace("Past History:", "").strip()]
                    else:
                        past_history = []
                    # Reconcile canonical romantic ex_partners in relations & disclosed_relations after past_history resolves
                    try:
                        from mechanics.intimacy.generation import extract_partner_context as _ep_ctx, strip_partner_context_from_role as _ep_strip
                        _resolved_exs: list[dict[str, str]] = []
                        _seen_r_ex: set[str] = set()
                        for _pd in ((past_data or {}).get("partners") or []):
                            if not isinstance(_pd, dict):
                                continue
                            _pn = str(_pd.get("partner_name") or "").strip()
                            _pr = str(_pd.get("partner_role") or "").strip()
                            _pc = str(_pd.get("partner_context") or _ep_ctx(_pr))
                            if _pn and _pc == "ex_partner" and _pn.lower() not in _seen_r_ex:
                                _seen_r_ex.add(_pn.lower())
                                _resolved_exs.append({
                                    "name": _pn,
                                    "role": _ep_strip(_pr),
                                    "notes": "Past Romantic / Intimate Partner",
                                })
                        if _resolved_exs and isinstance(relations, dict):
                            _rom_sync = dict(relations.get("romance") or {}) if isinstance(relations.get("romance"), dict) else {}
                            if _rom_sync.get("ex_partners") != _resolved_exs:
                                _rom_sync["ex_partners"] = _resolved_exs
                                relations["romance"] = _rom_sync
                                c["relations"] = relations
                                disclosed_relations = mechanics.characters.genealogy.format_relations_for_disclosure(
                                    relations, info_level=info_level, debug_reveal=debug_reveal_all
                                )
                                c["disclosed_relations"] = disclosed_relations
                    except Exception:
                        pass
            except Exception:
                past_history = []

        # Self-heal legacy saves where a player-partnered or Desire Room NPC had a fictional NPC 'Current Partner' / 'Secret Affair'
        if not _has_ep_dos:
            if past_history:
                past_history = _sanitize_ph_player(past_history)
            if isinstance(c.get("past_intimate_events"), list) and c["past_intimate_events"]:
                _healed_evs = []
                for _ev_h in c["past_intimate_events"]:
                    if isinstance(_ev_h, dict):
                        _ev_copy = dict(_ev_h)
                        if str(_ev_copy.get("partner_context") or "").strip().lower() in ("current_partner", "secret_affair"):
                            _ev_copy["partner_context"] = "ex_partner"
                        if _ev_copy.get("is_secret_affair"):
                            _ev_copy["is_secret_affair"] = False
                        for _fk in ("partner_role", "narrative_summary"):
                            if _ev_copy.get(_fk):
                                _ev_copy[_fk] = _sanitize_ph_player([str(_ev_copy[_fk])])[0]
                        _healed_evs.append(_ev_copy)
                    else:
                        _healed_evs.append(_ev_h)
                c["past_intimate_events"] = _healed_evs
            if isinstance(c.get("intimate_memories"), list) and c["intimate_memories"]:
                c["intimate_memories"] = [
                    _sanitize_ph_player([str(m)])[0] if str(m).startswith("Past History:") else m
                    for m in c["intimate_memories"]
                ]

        # Also reconcile existing persisted past_history lines / past_intimate_events against relations['romance']['ex_partners']
        if isinstance(relations, dict) and (past_history or c.get("past_intimate_events")):
            try:
                import re as _re_ex
                from mechanics.intimacy.generation import extract_partner_context as _ep_ctx2, strip_partner_context_from_role as _ep_strip2
                _canon_exs: list[dict[str, str]] = []
                _seen_c_ex: set[str] = set()
                for _ev_r in (c.get("past_intimate_events") or []):
                    if not isinstance(_ev_r, dict):
                        continue
                    _pnm = str(_ev_r.get("partner_name") or "").strip()
                    _prl = str(_ev_r.get("partner_role") or "").strip()
                    _pns = str(_ev_r.get("narrative_summary") or "").strip()
                    if _pnm and _pnm.lower() not in _seen_c_ex and _ep_ctx2(_prl, _pns, bool(_ev_r.get("is_secret_affair"))) == "ex_partner":
                        _seen_c_ex.add(_pnm.lower())
                        _canon_exs.append({"name": _pnm, "role": _ep_strip2(_prl), "notes": "Past Romantic / Intimate Partner"})
                for _ph_line in (past_history or []):
                    _ph_s = str(_ph_line or "")
                    _pm = _re_ex.search(r"['\"]([^'\"]+)['\"]\s*\(([^)]+)\)", _ph_s)
                    if _pm:
                        _pnm = _pm.group(1).strip()
                        _prl = _pm.group(2).strip()
                        if _pnm and _pnm.lower() not in _seen_c_ex and _ep_ctx2(_prl, _ph_s) == "ex_partner":
                            _seen_c_ex.add(_pnm.lower())
                            _canon_exs.append({"name": _pnm, "role": _ep_strip2(_prl), "notes": "Past Romantic / Intimate Partner"})
                if _canon_exs:
                    _rom_c = dict(relations.get("romance") or {}) if isinstance(relations.get("romance"), dict) else {}
                    if _rom_c.get("ex_partners") != _canon_exs:
                        _rom_c["ex_partners"] = _canon_exs
                        relations["romance"] = _rom_c
                        c["relations"] = relations
                        disclosed_relations = mechanics.characters.genealogy.format_relations_for_disclosure(
                            relations, info_level=info_level, debug_reveal=debug_reveal_all
                        )
                        c["disclosed_relations"] = disclosed_relations
            except Exception:
                pass

        if not read_only and c.get("id") and past_history and isinstance(c.get("intimate_memories"), list):
            existing_past = [
                str(m).replace("Past History:", "").strip()
                for m in c["intimate_memories"]
                if str(m).startswith("Past History:")
            ]
            if existing_past != past_history:
                try:
                    import db, json as _json
                    non_past = [m for m in c["intimate_memories"] if not str(m).startswith("Past History:")]
                    healed_mems = [f"Past History: {p}" for p in past_history] + non_past
                    c["intimate_memories"] = healed_mems
                    with db.get_conn() as _conn:
                        _conn.execute(
                            "UPDATE contacts SET intimate_memories_json = ? WHERE id = ?",
                            (_json.dumps(healed_mems), c["id"]),
                        )
                except Exception:
                    pass
    else:
        i_exp_val = "virgin"
        o_exp_val = "inexperienced"
        m_exp_val = "inexperienced"
        a_exp_val = "inexperienced"
        past_history = []
        c["past_intimate_history"] = ""
        c["past_intimate_entries"] = []
        c["intimate_memories"] = []
        c["intimate_profile"] = {}
        app.pop("intimate_memories", None)

    # 3. Enrich appearance & Intimate Dossier for Web Codex / Phone display
    from mechanics.social.relationships.consequences import (
        INTIMATE_DISCOVERY_CATEGORIES,
        extract_discovered_body_prefs,
        is_contact_exempt_from_fog_of_war,
    )
    _ex_basic, _ex_intim = is_contact_exempt_from_fog_of_war(
        c,
        session_id=session_id if (party_npc_keys is None and kin_npc_keys is None and romantic_npc_keys is None) else None,
        party_npc_keys=party_npc_keys,
        kin_npc_keys=kin_npc_keys,
        romantic_npc_keys=romantic_npc_keys,
    )
    _disc_intimate = False
    _disc_body_prefs: set[str] = set()
    _disc_source_rows: list[dict[str, Any]] = []
    if preloaded_discoveries is not None:
        _disc_source_rows = list(preloaded_discoveries or [])
    elif session_id:
        try:
            import db as _db_fow
            _disc_source_rows = _db_fow.get_contact_dossier_discoveries(
                int(session_id), int(c.get("character_id") or 0), c.get("npc_id") or c.get("name") or ""
            ) or []
        except Exception:
            _disc_source_rows = []
    _disc_intimate = (not debug_reveal_all) and any(d.get("fact_category") == "intimate" for d in _disc_source_rows)
    _disc_body_prefs = extract_discovered_body_prefs(_disc_source_rows)
    _disc_intimate_by_cat: dict[str, set[str]] = {cat: set() for cat in INTIMATE_DISCOVERY_CATEGORIES}
    for _dsr in _disc_source_rows:
        if not isinstance(_dsr, dict):
            continue
        _dcat = str(_dsr.get("fact_category") or "").strip().lower()
        _dval = str(_dsr.get("fact_value") or _dsr.get("fact_key") or "").strip()
        if _dcat in _disc_intimate_by_cat and _dval:
            _disc_intimate_by_cat[_dcat].add(_dval)
    intimate_unlocked = _ex_intim or _disc_intimate or debug_reveal_all or c.get("intimate_revealed", False) or c.get("all_revealed", False) or app.get("intimate_revealed", False)
    i_rev = intimate_unlocked or debug_reveal_all or c.get("intercourse_revealed", False) or app.get("intercourse_revealed", False)
    o_rev = intimate_unlocked or debug_reveal_all or c.get("oral_revealed", False) or app.get("oral_revealed", False)
    m_rev = intimate_unlocked or debug_reveal_all or c.get("manual_revealed", False) or app.get("manual_revealed", False)

    revealed_flags = {
        "intimate_revealed": intimate_unlocked,
        "all_revealed": intimate_unlocked or debug_reveal_all,
        "mannerisms_revealed": intimate_unlocked or (info_level >= 1) or debug_reveal_all,
        "intercourse_revealed": i_rev,
        "oral_revealed": o_rev,
        "manual_revealed": m_rev,
        "demeanor_revealed": intimate_unlocked or debug_reveal_all or c.get("demeanor_revealed", False) or app.get("demeanor_revealed", False),
        "dynamic_revealed": intimate_unlocked or debug_reveal_all or c.get("dynamic_revealed", False) or app.get("dynamic_revealed", False),
        "openness_revealed": intimate_unlocked or debug_reveal_all or bool(_disc_intimate_by_cat.get("openness")) or c.get("openness_revealed", False) or app.get("openness_revealed", False),
        "sensitive_spots_revealed": intimate_unlocked or debug_reveal_all or c.get("sensitive_spots_revealed", False) or app.get("sensitive_spots_revealed", False),
        "turn_ons_revealed": intimate_unlocked or debug_reveal_all or c.get("turn_ons_revealed", False) or app.get("turn_ons_revealed", False),
        "turn_offs_revealed": intimate_unlocked or debug_reveal_all or c.get("turn_offs_revealed", False) or app.get("turn_offs_revealed", False),
        "fetishes_revealed": intimate_unlocked or debug_reveal_all or c.get("fetishes_revealed", False) or app.get("fetishes_revealed", False),
        "underwear_revealed": intimate_unlocked or debug_reveal_all or c.get("underwear_revealed", False) or app.get("underwear_revealed", False),
        "act_preferences_revealed": intimate_unlocked or debug_reveal_all or c.get("act_preferences_revealed", False) or app.get("act_preferences_revealed", False),
    }

    prof = c.get("intimate_profile") if (is_nsfw_scen and isinstance(c.get("intimate_profile"), dict)) else {}
    prof_tracks = prof.get("tracks") if isinstance(prof.get("tracks"), dict) else {}
    _rel_track = str(c.get("relationship_track") or c.get("track") or ("romantic" if score >= 100 else "platonic")).strip().lower()
    _is_hostile = str(c.get("disposition") or "").strip().lower() == "hostile"
    _shared_cnt = len(c.get("gameplay_intimate_events") or [])
    if not _shared_cnt and is_nsfw_scen:
        try:
            _shared_cnt = int((mechanics.intimacy.compute_shared_intimacy_stats(c) or {}).get("shared_encounters") or 0)
        except Exception:
            _shared_cnt = 0

    if is_nsfw_scen:
        try:
            intimate_sections = format_intimate_profile_sections(
                app,
                gender=c_gender,
                race=c_race or "human",
                scen_key=scen_key,
                info_level=info_level,
                revealed_flags=revealed_flags,
                intimate_profile=prof,
                discovered_body_prefs=_disc_body_prefs,
                discovered_intimate=_disc_intimate_by_cat,
                relationship_score=score,
                relationship_track=_rel_track,
                shared_intimate_count=_shared_cnt,
                is_hostile=_is_hostile,
            )
        except Exception:
            intimate_sections = {}
    else:
        intimate_sections = {}
    c["intimate_sections"] = intimate_sections

    raw_g = str(c.get("gender") or app.get("gender") or "female").strip().lower()
    is_male = mechanics.characters.persona.is_male_gender(raw_g)
    i_state = str(prof_tracks.get("intercourse") or app.get("intercourse_experience") or "virgin").strip().lower()
    oral_state = str(prof_tracks.get("oral") or app.get("oral_experience") or "unknown").strip().lower()
    oral_map = {
        "inexperienced": "Inexperienced",
        "has_done_oral": "Has Performed",
        "has_received_oral": "Has Received",
        "has_done_and_received_oral": "Has Performed & Received"
    }
    manual_state = str(prof_tracks.get("manual") or app.get("manual_experience") or "unknown").strip().lower()
    man_map = {
        "inexperienced": "Inexperienced",
        "has_done_manual": "Has Given",
        "has_received_manual": "Has Received",
        "has_done_and_received_manual": "Has Given & Received"
    }
    anal_state = str(prof_tracks.get("anal") or app.get("anal_experience") or "unknown").strip().lower()
    anal_map = {
        "inexperienced": "Inexperienced",
        "has_done_anal": "Has Given",
        "has_received_anal": "Has Received",
        "has_done_and_received_anal": "Has Given & Received"
    }
    exp_disp = "Unknown"
    raw_rear_sz = ""
    raw_rear_tx = ""
    raw_penis_size = None

    from mechanics.intimacy.appearance import (
        fuse_rear_size_and_texture,
        is_feral_rear_excluded,
        strip_rear_texture_from_size,
    )

    if is_nsfw_scen:
        exp_disp = ("Virgin" if i_state == "virgin" else "Non-Virgin") if i_rev else "Unknown"
        app["experience"] = exp_disp if i_rev else ""

        oral_disp = "Unknown"
        if o_rev and oral_state != "unknown":
            oral_disp = oral_map.get(oral_state, "Inexperienced")

        man_disp = "Unknown"
        if m_rev and manual_state != "unknown":
            man_disp = man_map.get(manual_state, "Inexperienced")

        a_rev = intimate_unlocked or debug_reveal_all or c.get("anal_revealed", False) or app.get("anal_revealed", False)
        anal_disp = "Unknown"
        if a_rev and anal_state != "unknown":
            anal_disp = anal_map.get(anal_state, "Inexperienced")

        rear_disp = ""
        raw_rear_sz = str(app.get("rear_size") or "").strip()
        raw_rear_tx = str(app.get("rear_texture") or "").strip()
        if raw_rear_sz and not is_feral_rear_excluded(c_race or ""):
            if intimate_unlocked or debug_reveal_all:
                rear_disp = fuse_rear_size_and_texture(raw_rear_sz, raw_rear_tx) if raw_rear_tx else raw_rear_sz
            else:
                rear_disp = strip_rear_texture_from_size(raw_rear_sz) or raw_rear_sz
                app["rear_size"] = rear_disp
                app.pop("rear_texture", None)
        rear_part = f" • Rear: {rear_disp}" if rear_disp else ""

        raw_penis_size = app.get("penis_size")
        if is_male:
            p_size = str(raw_penis_size or "average").title()
            if intimate_unlocked or debug_reveal_all:
                p_size_disp = p_size
            else:
                p_size_disp = "Unknown"
                app.pop("penis_size", None)
            app["anatomy"] = f"Penis Size: {p_size_disp}{rear_part} • Intercourse: {exp_disp} • Oral: {oral_disp} • Manual: {man_disp} • Anal: {anal_disp}"
        else:
            b_size = str(app.get("breast_size") or "Modest B-Cup").title()
            b_size_disp = b_size
            app["anatomy"] = f"Breast Size: {b_size_disp}{rear_part} • Intercourse: {exp_disp} • Oral: {oral_disp} • Manual: {man_disp} • Anal: {anal_disp}"

        if isinstance(app.get("undergarments"), dict):
            under_d = app.get("undergarments")
            bra_str = under_d.get("bra", "")
            und_str = under_d.get("underwear", "")
            if bra_str and und_str:
                app["undergarments"] = f"Bra: {bra_str} • Underwear: {und_str}"
            elif bra_str:
                app["undergarments"] = f"Bra: {bra_str}"
            elif und_str:
                app["undergarments"] = f"Underwear: {und_str}"
        elif not app.get("undergarments") and (app.get("bra") or app.get("underwear")):
            bra_str = app.get("bra", "")
            und_str = app.get("underwear", "")
            if bra_str and und_str:
                app["undergarments"] = f"Bra: {bra_str} • Underwear: {und_str}"
            elif bra_str:
                app["undergarments"] = f"Bra: {bra_str}"
            elif und_str:
                app["undergarments"] = f"Underwear: {und_str}"

        t_rev = intimate_unlocked or debug_reveal_all or c.get("turn_ons_revealed", False) or app.get("turn_ons_revealed", False)
        if not t_rev:
            app["turn_ons"] = []
        else:
            t_cleaned = clean_attribute_list_string(app.get("turn_ons"))
            if t_cleaned:
                app["turn_ons"] = [t.strip() for t in t_cleaned.split(",") if t.strip() and t.strip().lower() not in ("none", "unknown")]

        s_rev = intimate_unlocked or debug_reveal_all or c.get("sensitive_spots_revealed", False) or app.get("sensitive_spots_revealed", False)
        if not s_rev:
            app["erogenous_zones"] = []
            app["sensitive_spots"] = ""
        else:
            s_cleaned = clean_attribute_list_string(app.get("sensitive_spots"))
            if s_cleaned:
                app["erogenous_zones"] = [s.strip() for s in s_cleaned.split(",") if s.strip() and s.strip().lower() not in ("none", "unknown")]
            elif not app.get("erogenous_zones") and app.get("sensitive_spots"):
                app["erogenous_zones"] = list(app.get("sensitive_spots"))

        f_rev = intimate_unlocked or debug_reveal_all or c.get("fetishes_revealed", False) or app.get("fetishes_revealed", False)
        if not f_rev:
            app["kinks"] = []
            app["fetishes"] = ""
        else:
            f_cleaned = clean_attribute_list_string(app.get("fetishes") or app.get("kinks"))
            if f_cleaned and f_cleaned.lower() not in ("none", "none (vanilla)", "unknown", ""):
                app["kinks"] = [f.strip() for f in f_cleaned.split(",") if f.strip() and f.strip().lower() not in ("none", "none (vanilla)", "unknown")]

        pref_rev = intimate_unlocked or debug_reveal_all or c.get("act_preferences_revealed", False) or app.get("act_preferences_revealed", False)
        if not pref_rev:
            app["favorite_acts"] = []
            app["act_likes"] = ""
            app["disliked_acts"] = []
            app["act_dislikes"] = ""
        else:
            likes_cleaned = clean_attribute_list_string(app.get("act_likes") or app.get("favorite_acts"))
            if likes_cleaned and likes_cleaned.lower() not in ("none", "unknown", ""):
                app["favorite_acts"] = [l.strip() for l in likes_cleaned.split(",") if l.strip() and l.strip().lower() not in ("none", "unknown")]

            dislikes_cleaned = clean_attribute_list_string(app.get("act_dislikes") or app.get("disliked_acts"))
            if dislikes_cleaned and dislikes_cleaned.lower() not in ("none", "unknown", ""):
                app["disliked_acts"] = [d.strip() for d in dislikes_cleaned.split(",") if d.strip() and d.strip().lower() not in ("none", "unknown")]
    else:
        for _sfw_k in _SFW_STRIPPED_APP_KEYS:
            app.pop(_sfw_k, None)

    from mechanics.intimacy.constants import HEIGHT_PREFERENCE_KEYS
    from mechanics.intimacy.generation import normalize_body_preferences
    raw_b_likes, raw_b_dislikes = normalize_body_preferences(
        app.get("body_likes"),
        app.get("body_dislikes"),
    )
    if not is_nsfw_scenario(scen_key):
        raw_b_likes = [k for k in raw_b_likes if k in HEIGHT_PREFERENCE_KEYS]
        raw_b_dislikes = [k for k in raw_b_dislikes if k in HEIGHT_PREFERENCE_KEYS]
    bp_rev = intimate_unlocked or debug_reveal_all or bool(c.get("body_preferences_revealed") or app.get("body_preferences_revealed"))
    height_pref_unlocked = bool(bp_rev or any(k in _disc_body_prefs for k in HEIGHT_PREFERENCE_KEYS))
    if bp_rev:
        app["body_likes"] = list(raw_b_likes)
        app["body_dislikes"] = list(raw_b_dislikes)
    elif _disc_body_prefs or height_pref_unlocked:
        app["body_likes"] = [
            k for k in raw_b_likes
            if (k in _disc_body_prefs) or (height_pref_unlocked and k in HEIGHT_PREFERENCE_KEYS)
        ]
        app["body_dislikes"] = [
            k for k in raw_b_dislikes
            if (k in _disc_body_prefs) or (height_pref_unlocked and k in HEIGHT_PREFERENCE_KEYS)
        ]
    else:
        app["body_likes"] = []
        app["body_dislikes"] = []

    c["appearance"] = app
    c["info_level"] = info_level
    c["skill_modifier"] = skill_modifier
    c["dislikes"] = dislikes or []
    if not c.get("known_schedule") and isinstance(c_basic, dict) and c_basic.get("known_schedule"):
        c["known_schedule"] = str(c_basic["known_schedule"])
    c["debug_revealed"] = debug_reveal_all
    history_unlocked = is_nsfw_scen and (intimate_unlocked or debug_reveal_all or c.get("history_revealed", False) or app.get("history_revealed", False))
    if history_unlocked:
        if isinstance(past_history, list):
            c["past_intimate_history"] = " • ".join(past_history)
            c["past_intimate_entries"] = past_history
        else:
            c["past_intimate_history"] = str(past_history or "")
            c["past_intimate_entries"] = [str(past_history)] if past_history else []
    else:
        c["past_intimate_history"] = ""
        c["past_intimate_entries"] = []

    raw_mems = raw_mems_snapshot
    if is_nsfw_scen:
        shared_milestones = [
            m for m in raw_mems if not str(m).startswith("Past History:") and is_romantic_milestone_str(str(m))
        ]
        for ge in (c.get("gameplay_intimate_events") or []):
            ge_sum = str((ge or {}).get("summary") or "").strip()
            if ge_sum and ge_sum not in shared_milestones:
                shared_milestones.append(ge_sum)
    else:
        shared_milestones = []
    c["shared_romantic_milestones"] = shared_milestones
    recent_mems = list(c.get("recent_memories") or c.get("rel_history") or app.get("recent_memories") or [])
    if not recent_mems:
        recent_mems = [
            m for m in raw_mems if not str(m).startswith("Past History:") and not is_romantic_milestone_str(str(m))
        ]
    c["is_nsfw"] = is_nsfw_scenario(scen_key)
    c["recent_memories"] = recent_mems
    c["intimate_structured"] = (intimate_sections.get("structured") or {}) if c["is_nsfw"] else {}
    c["shared_intimacy_stats"] = (
        mechanics.intimacy.compute_shared_intimacy_stats(c) if c["is_nsfw"] else {}
    )
    try:
        c["intimate_chemistry"] = (
            mechanics.intimacy.build_intimate_chemistry_summary(
                {**c, "info_level": info_level, "appearance": raw_unmasked_app},
                player_char=player_char,
                intimate_unlocked=intimate_unlocked,
                revealed_flags=revealed_flags,
                discovered_intimate=_disc_intimate_by_cat,
                discovered_body_prefs=_disc_body_prefs,
                is_nsfw=True,
                openness_unlocked=bool(revealed_flags.get("openness_revealed")),
            )
            if c["is_nsfw"]
            else {}
        )
    except Exception:
        c["intimate_chemistry"] = {}
    c["_enriched_chemistry_scoped"] = True

    debug_kw: dict[str, Any] = {}
    try:
        from mechanics.characters.physical_state import compute_clothing_summary_badge, _match_actor_key
        eff_sess_w = preloaded_session if isinstance(preloaded_session, dict) else {}
        eff_phys_w = phys_st if isinstance(phys_st, dict) else (
            eff_sess_w.get("physical_state") if isinstance(eff_sess_w.get("physical_state"), dict) else {}
        )
        phys_actors = (eff_phys_w.get("actors") or {}) if isinstance(eff_phys_w, dict) else {}
        c_name_str = str(c.get("name") or "").strip()
        m_act_key = _match_actor_key(c_name_str, phys_actors) if c_name_str else ""
        n_act_data = phys_actors.get(m_act_key) or {}
        c["clothing_status"] = compute_clothing_summary_badge(n_act_data.get("clothing"), gender=c_gender)

        is_coloc_w = bool(
            m_act_key
            and n_act_data
            and str(n_act_data.get("actor_type") or "").lower() != "player"
        )
        if not is_coloc_w and c_name_str and isinstance(eff_sess_w.get("current_npcs"), list):
            c_low_w = c_name_str.lower()
            for _cn_w in eff_sess_w["current_npcs"]:
                _nm_w = (_cn_w.get("name") if isinstance(_cn_w, dict) else str(_cn_w)).strip().lower()
                if _nm_w and _nm_w == c_low_w:
                    is_coloc_w = True
                    break

        from mechanics.characters.wardrobe.dossier import build_known_wardrobe_payload

        _w_day = int(eff_sess_w.get("current_day") or 1)
        _w_min = int(eff_sess_w.get("current_minute") if eff_sess_w.get("current_minute") is not None else 480)
        c["known_wardrobe"] = build_known_wardrobe_payload(
            c,
            phys_actor_state=n_act_data or None,
            discovered_facts=preloaded_discoveries or [],
            is_colocated=is_coloc_w,
            reveal_debug=bool(debug_reveal_all),
            session=eff_sess_w or None,
            scen_key=scen_key,
            current_day=_w_day,
            current_minute=_w_min,
        )
        debug_kw = build_known_wardrobe_payload(
            c,
            phys_actor_state=n_act_data or None,
            discovered_facts=preloaded_discoveries or [],
            is_colocated=is_coloc_w,
            reveal_debug=True,
            session=eff_sess_w or None,
            scen_key=scen_key,
            current_day=_w_day,
            current_minute=_w_min,
        )
    except Exception:
        c.setdefault("clothing_status", "Fully Clothed 👕")

    raw_effs = c.get("status_effects") or (c.get("basic_info") or {}).get("status_effects") or []
    if isinstance(raw_effs, list):
        c["status_effects"] = [
            str(s).strip()
            for s in raw_effs
            if str(s).strip() and str(s).strip().lower() not in ("[]", "{}", '""', "''", "none", "null")
        ]
    else:
        c["status_effects"] = []

    try:
        from content import scenario_data as _sd_enr
        if _sd_enr.is_anomalous_incursions_scenario(scen_key):
            from mechanics.characters.rosters.anomalous_npc_tags import hydrate_anomalous_npc_profile, TAG_SPECIAL_AGENT
            from mechanics.social.factions.factions_engine import get_anomalous_faction_state
            in_party_companion = False
            comp_level = 1
            c_name_low = str(c_name or "").strip().lower()
            if preloaded_party_npcs is not None:
                for p_npc in preloaded_party_npcs:
                    if str((p_npc or {}).get("name") or "").strip().lower() == c_name_low:
                        in_party_companion = True
                        comp_level = max(1, int((p_npc or {}).get("level") or 1))
                        break
            elif party_npc_keys is not None and c_name_low:
                canon_name_key = re.sub(r"[^a-z0-9]+", "_", c_name_low).strip("_")
                if canon_name_key in party_npc_keys or c_name_low in party_npc_keys:
                    in_party_companion = True
            elif session_id and not read_only:
                try:
                    import db as _db_party
                    for p_npc in (_db_party.get_session_party_npcs(session_id) or []):
                        if str(p_npc.get("name") or "").strip().lower() == c_name_low:
                            in_party_companion = True
                            comp_level = max(1, int(p_npc.get("level") or 1))
                            break
                except Exception:
                    pass
            anom_prof = hydrate_anomalous_npc_profile(
                c,
                session_id=session_id,
                scen_key=scen_key,
                player_level=comp_level,
                is_party_companion=in_party_companion,
                read_only=read_only,
                preloaded_agent_roster=preloaded_agent_roster,
                preloaded_session=preloaded_session,
            )
            c_binfo_mut = dict(c.get("basic_info") or {})
            c_binfo_mut["anomalous_npc_tag"] = anom_prof["anomalous_npc_tag"]
            c_binfo_mut["is_special_agent"] = anom_prof["is_special_agent"]
            is_deceased = bool(
                c_binfo_mut.get("deceased")
                or c.get("deceased")
                or str(c.get("disposition") or "").lower() == "dead"
                or "[DECEASED:" in str(c_desc or "")
            )
            if is_deceased:
                c["deceased"] = True
                c_binfo_mut["deceased"] = True
                if "Deceased" not in c["status_effects"]:
                    c["status_effects"].insert(0, "Deceased")

            c["anomalous_npc_tag"] = anom_prof["anomalous_npc_tag"]
            c["anomalous_tag_label"] = anom_prof["anomalous_tag_label"]
            c["is_special_agent"] = anom_prof["is_special_agent"]
            c["can_recruit_companion"] = bool(anom_prof["can_recruit_companion"] and not is_deceased)
            c["combat_hp"] = anom_prof["hp"]
            c["combat_max_hp"] = anom_prof["max_hp"]
            c["combat_mp"] = anom_prof["mp"]
            c["combat_max_mp"] = anom_prof["max_mp"]
            c["weapon_profile"] = anom_prof.get("weapon_profile", {})

            same_faction_colleague = False
            if anom_prof["anomalous_npc_tag"] == TAG_SPECIAL_AGENT:
                if preloaded_faction_state is not None or (session_id and not read_only):
                    try:
                        p_fstate = (
                            preloaded_faction_state
                            if preloaded_faction_state is not None
                            else get_anomalous_faction_state(session_id)
                        )
                        p_fid = str((p_fstate or {}).get("faction_archetype_key") or "").strip()
                        if p_fid and p_fid != "freelancer" and p_fid == anom_prof.get("faction_id"):
                            same_faction_colleague = True
                    except Exception:
                        pass
                c["same_faction_colleague"] = same_faction_colleague
                c["agent_tier"] = anom_prof["agent_tier"]
                c["rank_title"] = anom_prof["rank_title"]
                c["agent_class"] = anom_prof["agent_class"]
                c["faction_id"] = anom_prof["faction_id"]
                c["faction_name"] = anom_prof["faction_name"]
                c_binfo_mut.setdefault("agent_tier", anom_prof["agent_tier"])
                c_binfo_mut.setdefault("rank_title", anom_prof["rank_title"])
                c_binfo_mut.setdefault("agent_class", anom_prof["agent_class"])
                c_binfo_mut.setdefault("faction_id", anom_prof["faction_id"])
                if anom_prof["faction_name"]:
                    c_binfo_mut.setdefault("faction", anom_prof["faction_name"])
                c["attribute"] = anom_prof.get("attribute")
                c["combat_archetype"] = anom_prof.get("combat_archetype")
                c_binfo_mut.setdefault("attribute", anom_prof.get("attribute"))
                c_binfo_mut.setdefault("combat_archetype", anom_prof.get("combat_archetype"))
                has_intel = bool(
                    c_binfo_mut.get("dossier_intel_unlocked")
                    or c.get("dossier_intel_unlocked")
                )
                # 2-Stage Dossier: Stage 1 exposes Attribute + Archetype; Stage 2 (affinity >= 15, Intel, recruited, colleague, or debug) reveals Medium + 5-skill kit
                stage_2_unlocked = bool(
                    score >= 15
                    or in_party_companion
                    or debug_reveal_all
                    or same_faction_colleague
                    or has_intel
                )
                if stage_2_unlocked:
                    c["dossier_stage"] = 2
                    c["ability_medium"] = anom_prof.get("ability_medium")
                    c["ability_medium_masked"] = False
                    c["innate_abilities"] = anom_prof["innate_abilities"]
                    c["innate_ability_details"] = anom_prof["innate_ability_details"]
                    c_binfo_mut["ability_medium"] = anom_prof.get("ability_medium")
                else:
                    c["dossier_stage"] = 1
                    c["ability_medium"] = None
                    c["ability_medium_masked"] = True
                    c["innate_abilities"] = []
                    c["innate_ability_details"] = []
                c["debug_ability_medium"] = anom_prof.get("ability_medium")
                c["debug_innate_ability_details"] = anom_prof["innate_ability_details"]
            else:
                c["same_faction_colleague"] = False
                c["dossier_stage"] = 0
                c["attribute"] = None
                c["combat_archetype"] = None
                c["ability_medium"] = None
                c["innate_abilities"] = []
                c["innate_ability_details"] = []
            c["basic_info"] = c_binfo_mut
    except Exception:
        pass

    debug_rev_flags = {k: True for k in revealed_flags}
    debug_rev_flags["body_preferences_revealed"] = True
    try:
        debug_int_sections = format_intimate_profile_sections(
            raw_unmasked_app,
            gender=c_gender,
            race=c_race or "human",
            scen_key=scen_key,
            info_level=3,
            revealed_flags=debug_rev_flags,
            intimate_profile=prof,
            relationship_score=score,
            relationship_track=_rel_track,
            shared_intimate_count=_shared_cnt,
            is_hostile=_is_hostile,
        )
    except Exception:
        debug_int_sections = {}

    try:
        debug_disclosed_rel = mechanics.characters.genealogy.format_relations_for_disclosure(
            relations, info_level=3, debug_reveal=True
        )
    except Exception:
        debug_disclosed_rel = {}

    debug_app = dict(raw_unmasked_app)
    if is_nsfw_scen:
        if isinstance(debug_app.get("undergarments"), dict):
            _dbg_u = debug_app["undergarments"]
            _dbg_bra = str(_dbg_u.get("bra") or "").strip()
            _dbg_und = str(_dbg_u.get("underwear") or "").strip()
            if _dbg_bra:
                debug_app.setdefault("bra", _dbg_bra)
            if _dbg_und:
                debug_app.setdefault("underwear", _dbg_und)
            if _dbg_bra and _dbg_und:
                debug_app["undergarments"] = f"Bra: {_dbg_bra} • Underwear: {_dbg_und}"
            elif _dbg_bra:
                debug_app["undergarments"] = f"Bra: {_dbg_bra}"
            elif _dbg_und:
                debug_app["undergarments"] = f"Underwear: {_dbg_und}"
        _dbg_t = clean_attribute_list_string(debug_app.get("turn_ons"))
        if _dbg_t:
            debug_app["turn_ons"] = [t.strip() for t in _dbg_t.split(",") if t.strip() and t.strip().lower() not in ("none", "unknown")]
        _dbg_s = clean_attribute_list_string(debug_app.get("sensitive_spots"))
        if _dbg_s:
            debug_app["erogenous_zones"] = [s.strip() for s in _dbg_s.split(",") if s.strip() and s.strip().lower() not in ("none", "unknown")]
        _dbg_f = clean_attribute_list_string(debug_app.get("fetishes") or debug_app.get("kinks"))
        if _dbg_f and _dbg_f.lower() not in ("none", "none (vanilla)", "unknown", ""):
            debug_app["kinks"] = [f.strip() for f in _dbg_f.split(",") if f.strip() and f.strip().lower() not in ("none", "none (vanilla)", "unknown")]
        _dbg_al = clean_attribute_list_string(debug_app.get("act_likes") or debug_app.get("favorite_acts"))
        if _dbg_al and _dbg_al.lower() not in ("none", "unknown", ""):
            debug_app["favorite_acts"] = [l.strip() for l in _dbg_al.split(",") if l.strip() and l.strip().lower() not in ("none", "unknown")]
        _dbg_ad = clean_attribute_list_string(debug_app.get("act_dislikes") or debug_app.get("disliked_acts"))
        if _dbg_ad and _dbg_ad.lower() not in ("none", "unknown", ""):
            debug_app["disliked_acts"] = [d.strip() for d in _dbg_ad.split(",") if d.strip() and d.strip().lower() not in ("none", "unknown")]
        _dbg_rear_part = ""
        if raw_rear_sz and not is_feral_rear_excluded(c_race or ""):
            _dbg_r_fused = fuse_rear_size_and_texture(raw_rear_sz, raw_rear_tx) if raw_rear_tx else raw_rear_sz
            debug_app["rear_size"] = _dbg_r_fused
            if raw_rear_tx:
                debug_app["rear_texture"] = raw_rear_tx
            _dbg_rear_part = f" • Rear: {_dbg_r_fused}"
        debug_app["body_likes"] = list(raw_b_likes)
        debug_app["body_dislikes"] = list(raw_b_dislikes)

        if is_male:
            p_sz = str(raw_penis_size or "average").title()
            debug_app["penis_size"] = raw_penis_size or "average"
            debug_app["anatomy"] = f"Penis Size: {p_sz}{_dbg_rear_part} • Intercourse: {exp_disp if exp_disp != 'Unknown' else ('Virgin' if i_state == 'virgin' else 'Non-Virgin')} • Oral: {oral_map.get(oral_state, 'Inexperienced')} • Manual: {man_map.get(manual_state, 'Inexperienced')} • Anal: {anal_map.get(anal_state, 'Inexperienced')}"
        else:
            b_sz = str(app.get("breast_size") or "Modest B-Cup").title()
            debug_app["anatomy"] = f"Breast Size: {b_sz}{_dbg_rear_part} • Intercourse: {exp_disp if exp_disp != 'Unknown' else ('Virgin' if i_state == 'virgin' else 'Non-Virgin')} • Oral: {oral_map.get(oral_state, 'Inexperienced')} • Manual: {man_map.get(manual_state, 'Inexperienced')} • Anal: {anal_map.get(anal_state, 'Inexperienced')}"
    else:
        for _sfw_k in _SFW_STRIPPED_APP_KEYS:
            debug_app.pop(_sfw_k, None)
        debug_app["body_likes"] = [k for k in raw_b_likes if k in HEIGHT_PREFERENCE_KEYS]
        debug_app["body_dislikes"] = [k for k in raw_b_dislikes if k in HEIGHT_PREFERENCE_KEYS]

    try:
        _dbg_shared_stats = mechanics.intimacy.compute_shared_intimacy_stats(c) if c["is_nsfw"] else {}
    except Exception:
        _dbg_shared_stats = {}
    try:
        _dbg_chemistry = (
            mechanics.intimacy.build_intimate_chemistry_summary(
                {**c, "appearance": raw_unmasked_app},
                player_char=player_char,
                intimate_unlocked=True,
                revealed_flags=debug_rev_flags,
                is_nsfw=True,
            )
            if c["is_nsfw"]
            else {}
        )
    except Exception:
        _dbg_chemistry = {}

    if debug_reveal_all:
        c["debug_profile"] = {
            "unlocked_traits": c.get("unlocked_traits") or [],
            "preferences": clean_likes or raw_prefs or [],
            "dislikes": dislikes or [],
            "family_tree": family_tree or [],
            "relations": relations or {},
            "disclosed_relations": debug_disclosed_rel or {},
            "intimate_sections": debug_int_sections or {},
            "intimate_structured": (debug_int_sections.get("structured") or {}) if is_nsfw_scen else {},
            "intimate_chemistry": _dbg_chemistry,
            "shared_intimacy_stats": _dbg_shared_stats,
            "appearance": debug_app,
            "past_intimate_history": (" • ".join(past_history) if isinstance(past_history, list) else str(past_history or "")) if is_nsfw_scen else "",
            "past_intimate_entries": (past_history if isinstance(past_history, list) else ([str(past_history)] if past_history else [])) if is_nsfw_scen else [],
            "shared_romantic_milestones": c.get("shared_romantic_milestones") or [],
            "recent_memories": c.get("recent_memories") or [],
            "known_wardrobe": debug_kw or (c.get("known_wardrobe") or {}),
            "info_level": 3,
            "debug_revealed": True,
        }
    c["is_blocked_contact"] = is_contact_blocked(c)
    if not debug_reveal_all:
        from mechanics.characters.traits.hobbies_topics import derive_npc_hobbies_and_topics
        from mechanics.social.relationships.consequences import apply_fog_of_war_to_enriched_contact
        _ht_pre_fow = derive_npc_hobbies_and_topics(c, scenario=scen_key)
        c = apply_fog_of_war_to_enriched_contact(
            c,
            session_id=session_id,
            character_id=int(c.get("character_id") or 0),
            preloaded_discoveries=preloaded_discoveries,
            lang=lang,
            party_npc_keys=party_npc_keys,
            kin_npc_keys=kin_npc_keys,
            romantic_npc_keys=romantic_npc_keys,
            is_nsfw=is_nsfw_scen,
        )
        _apply_hobbies_topics_fow_projection(
            c,
            scen_key=scen_key,
            disc_rows=_disc_source_rows,
            exempt_basic=_ex_basic,
            debug_reveal_all=False,
            lang=lang,
            derived_ht=_ht_pre_fow,
        )
    else:
        c.pop("_enriched_chemistry_scoped", None)
        _ht_dbg = _apply_hobbies_topics_fow_projection(
            c,
            scen_key=scen_key,
            disc_rows=_disc_source_rows,
            exempt_basic=True,
            debug_reveal_all=True,
            lang=lang,
        )
        if isinstance(c.get("debug_profile"), dict):
            c["debug_profile"].update(_ht_dbg)
    return c


def safe_get_contacts(
    session_id: int,
    character_id: int | None = None,
    *,
    resolve_relations: bool | None = None,
    ensure_scene: bool | None = False,
) -> list[dict]:
    """Read contacts safely across full db.get_contacts and 1/2-arg test mocks."""
    import db

    sid = int(session_id or 0)
    if sid <= 0:
        return []
    fn = db.get_contacts
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        params = {}
    has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    has_varpos = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params.values())
    kwargs: dict[str, Any] = {}
    if ensure_scene is not None and (has_varkw or "ensure_scene" in params):
        kwargs["ensure_scene"] = ensure_scene
    if resolve_relations is not None and (has_varkw or "resolve_relations" in params):
        kwargs["resolve_relations"] = resolve_relations

    pos_params = [
        p for p in params.values()
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    supports_char_id = (
        character_id is not None
        and (has_varpos or len(pos_params) >= 2 or "character_id" in params)
    )
    try:
        if supports_char_id:
            if "character_id" in params or has_varkw:
                return fn(sid, character_id=character_id, **kwargs) or []
            return fn(sid, character_id, **kwargs) or []
        return fn(sid, **kwargs) or []
    except TypeError:
        try:
            if character_id is not None:
                return fn(sid, character_id) or []
        except TypeError:
            pass
        return fn(sid) or []




