"""Canonical pre-turn role NPC spawning and crowd overflow promotion helpers.

Belongs here: `_spawn_canonical_role_npc_pre_turn`, role keyword tables, and Step 5
crowd-overflow / canonical-role spawning orchestration.
Does not belong here: movement routing (`destination_resolver.py`) or 6-tier presence (`presence_staging.py`).
"""
from __future__ import annotations

from contextlib import nullcontext
from typing import Optional
import logging
import random
import re

import db
from game_engine.core import _get_npc_name
from mechanics.social.relationships.relationships_engine import safe_get_contacts

from .helpers import (
    _PreTurnStageContext,
    _resolve_active_turn_1based,
    _resolve_facility_node_for_stage,
    _session_has_world_nodes,
)

log = logging.getLogger(__name__)

_CANONICAL_ROLE_KEYWORDS = (
    "guard", "watchman", "sentry", "soldier", "knight", "patrol",
    "bartender", "barkeep", "innkeeper", "barista", "waiter", "waitress", "server", "maid", "butler",
    "merchant", "shopkeeper", "vendor", "trader", "clerk", "cashier", "receptionist",
    "blacksmith", "armorer", "alchemist", "apothecary",
    "healer", "nurse", "doctor", "librarian", "archivist", "scholar",
    "teacher", "professor", "instructor", "student", "classmate", "upperclassman", "senpai",
    "janitor", "caretaker", "priest", "monk", "nun", "guildmaster", "captain", "officer", "detective",
    "rep", "representative", "club rep", "member", "director", "lead", "president", "aide", "editor",
    "monitor", "runner", "painter", "council", "organizer", "host", "usher", "actor", "actress",
)

_CROWD_APPROACH_RE = re.compile(
    r"\b(passerby|bystander|pedestrian|shopper|commuter|stranger|someone\s+in\s+the\s+crowd|random\s+citizen|local)\b",
    re.IGNORECASE,
)


def _spawn_canonical_role_npc_pre_turn(
    session: dict,
    role_title: str,
    effective_location: str,
    *,
    persist_db: bool = True,
    strict_facility: bool = False,
    facility_node_id: Optional[str] = None,
    staged_ops: Optional[dict] = None,
) -> dict:
    """
    Resolves or slot-fills a canonical named NPC for a role interaction
    (e.g. ActionCommand.spawns_npc_role == 'barista'), registering them ONLY in
    `world_roster` (`origin='role_slot_fill'`, `tier_status='acquaintance'`) and
    Lorebook (`lorebook_entities`), never prematurely in `contacts`.
    """
    from content import namegen
    from mechanics.characters.persona import (
        infer_contact_gender,
        is_beast_race,
        is_half_beast_race,
        split_traits_and_preferences,
    )
    from mechanics.intimacy import normalize_appearance
    from mechanics.characters.rosters.population_seeder import collect_session_species_coat_counts
    from mechanics.characters.rosters.roster_tags import (
        AGE_GROUP_YOUNG_ADULT,
        derive_age_group,
        is_adult_age_group,
        is_school_scenario,
        normalize_age_group,
        normalize_standing,
    )

    scen_key = session.get("scenario", "fantasy") if isinstance(session, dict) else "fantasy"
    sess_id = session.get("id") if isinstance(session, dict) else None
    clean_role = str(role_title or "Local Resident").strip().title()
    eff_day = max(1, int(session.get("current_day", 1) or 1)) if isinstance(session, dict) else 1
    eff_min = (
        int(session.get("current_minute"))
        if isinstance(session, dict) and session.get("current_minute") is not None
        else 480
    )
    eff_turn = _resolve_active_turn_1based(session, default=1)
    role_slug_key = re.sub(r"[^a-z0-9]+", "_", clean_role.lower()).strip("_")

    def _build_npc_dict_from_roster(row: dict) -> dict:
        r_name = str(row.get("name") or "").strip()
        r_basic = dict(row.get("basic_info") or {})
        r_role = str(row.get("role") or r_basic.get("role") or clean_role).strip()
        r_gender = str(row.get("gender") or r_basic.get("gender") or "female").strip().lower()
        r_race = str(row.get("race") or "human").strip() or "human"
        r_traits = list(row.get("traits") or [])
        r_prefs = list(row.get("preferences") or [])
        if not r_traits:
            r_traits, gen_prefs = split_traits_and_preferences(
                [], [], role=r_role, race=r_race, seed_str=f"{r_name}_{r_role}_{effective_location}", gender=r_gender
            )
            if not r_prefs:
                r_prefs = gen_prefs
        r_grade = str(row.get("grade") or r_basic.get("grade") or "").strip()
        if not r_grade and is_school_scenario(scen_key):
            derived_st = normalize_standing(r_role, "", scen_key=scen_key)
            r_grade = derived_st if derived_st in ("Faculty", "Staff", "Citizen") else "Citizen"
        r_age = (
            normalize_age_group(row.get("age_group") or r_basic.get("age_group"))
            or derive_age_group(grade=r_grade, role=r_role, scen_key=scen_key)
        )
        r_app = dict(row.get("appearance") or {})
        if not r_app:
            _coat_counts_r = (
                collect_session_species_coat_counts(int(sess_id))
                if sess_id and is_beast_race(r_race) and not is_half_beast_race(r_race)
                else {}
            )
            r_app = normalize_appearance(
                {}, gender=r_gender, race=r_race, desc=f"{r_name} ({r_role})",
                scen_key=scen_key, traits=r_traits, role=r_role, name=r_name, age_group=r_age,
                used_coat_counts=_coat_counts_r,
            )
        r_basic.setdefault("role", r_role)
        r_basic.setdefault("grade", r_grade)
        r_basic.setdefault("age_group", r_age)
        r_basic.setdefault("gender", r_gender)
        r_basic.setdefault("location", effective_location)
        r_basic["met_in_person"] = True
        return {
            "npc_id": str(row.get("npc_id") or re.sub(r"[^a-z0-9]+", "_", r_name.lower()).strip("_")),
            "name": r_name,
            "role": r_role,
            "grade": r_grade,
            "age_group": r_age,
            "gender": r_gender,
            "race": r_race,
            "origin": str(row.get("origin") or "role_slot_fill"),
            "tier_status": str(row.get("tier_status") or "acquaintance"),
            "workplace_node_id": str(row.get("workplace_node_id") or ""),
            "demeanor": str(r_app.get("intimate_demeanor") or "attentive"),
            "traits": r_traits,
            "unlocked_traits": list(row.get("unlocked_traits") or r_traits[:2]),
            "preferences": r_prefs,
            "appearance": r_app,
            "location": effective_location,
            "status_effects": ["Present"],
            "stage_role": "active_partner",
            "attention_ring": "ring_1_primary",
            "basic_info": r_basic,
        }

    has_spatial_graph = _session_has_world_nodes(sess_id)
    fac_nid = str(facility_node_id or "").strip()
    fac_node = db.get_world_node(int(sess_id), fac_nid) if (sess_id and fac_nid) else None
    if sess_id and not fac_nid and has_spatial_graph:
        sess_nid = session.get("current_node_id") if isinstance(session, dict) else None
        fac_nid, fac_node, _ = _resolve_facility_node_for_stage(sess_id, sess_nid, effective_location)

    from mechanics.world.venues.venue_templates import (
        PRIVATE_RESIDENCE_KEYWORDS,
        is_node_staffable,
        parse_node_state,
    )
    _fac_state = parse_node_state(fac_node) if isinstance(fac_node, dict) else {}
    _fac_name_low = str((fac_node or {}).get("name") or "").strip().lower()
    _eff_loc_low = str(effective_location or "").strip().lower()
    _is_private_residence = bool(
        _fac_state.get("is_player_residence")
        or str((fac_node or {}).get("category") or "").strip().lower() == "residential"
        or any(kw in _fac_name_low for kw in PRIVATE_RESIDENCE_KEYWORDS)
        or any(kw in _eff_loc_low for kw in PRIVATE_RESIDENCE_KEYWORDS)
    )
    _family_role_tokens = (
        "family", "parent", "mother", "father", "mom", "dad",
        "sister", "brother", "sibling", "twin", "spouse", "wife", "husband",
        "housemate", "roommate",
    )
    _is_household_role = any(ftok in clean_role.lower() for ftok in _family_role_tokens)
    if _is_private_residence and not _is_household_role:
        return {}

    if sess_id and fac_nid:
        try:
            from mechanics.world import ensure_venue_staff_seeded, slot_fill_custom_action_role

            ctx_mgr = db.UnitOfWork() if not persist_db else nullcontext(None)
            with ctx_mgr as uow_conn:
                sp_ctx = (
                    db.savepoint(uow_conn, "sp_preturn_role_fill", rollback_always=True)
                    if (not persist_db and uow_conn is not None)
                    else nullcontext()
                )
                with sp_ctx:
                    if isinstance(fac_node, dict) and is_node_staffable(fac_node, scen_key=scen_key):
                        ensure_venue_staff_seeded(
                            int(sess_id), fac_nid, scen_key=scen_key, current_day=eff_day, turn_number=eff_turn
                        )
                    slot_row = slot_fill_custom_action_role(
                        int(sess_id),
                        fac_nid,
                        clean_role,
                        scen_key=scen_key,
                        current_day=eff_day,
                        current_minute=eff_min,
                        turn_number=eff_turn,
                    )
                    if not isinstance(slot_row, dict) or not slot_row.get("name"):
                        if strict_facility:
                            return {}
                    else:
                        npc_dict = _build_npc_dict_from_roster(slot_row)
                        lore_desc = f"{npc_dict['name']} ({npc_dict['role']}) encountered at {effective_location}."
                        db.upsert_lorebook_entity(
                            session_id=int(sess_id),
                            entity_type="person",
                            name=npc_dict["name"],
                            description=lore_desc,
                            disposition="neutral",
                            gender=npc_dict["gender"],
                            appearance=npc_dict["appearance"],
                            traits=npc_dict["unlocked_traits"],
                        )
                        if not persist_db and uow_conn is not None and isinstance(staged_ops, dict):
                            staged_ops.setdefault("role_slot_fills", []).append({
                                "facility_node_id": fac_nid,
                                "role_title": clean_role,
                                "scen_key": scen_key,
                                "current_day": eff_day,
                                "current_minute": eff_min,
                                "turn_number": eff_turn,
                                "name": npc_dict["name"],
                                "lorebook_description": lore_desc,
                                "gender": npc_dict["gender"],
                                "appearance": npc_dict["appearance"],
                                "traits": npc_dict["unlocked_traits"],
                            })
                        return npc_dict
        except Exception as _sf_err:
            log.debug("Closed-world slot-fill skipped (%s): %s", clean_role, _sf_err)
            if strict_facility:
                return {}

    if strict_facility:
        return {}

    # Unseeded/legacy session fallback (no spatial graph nodes): check existing world_roster first so role repeats reuse cleanly
    matched_seed_char = None
    if sess_id:
        try:
            existing_wr = db.get_world_roster(sess_id, include_legacy_rosters=False) or []
            for wr in existing_wr:
                if not isinstance(wr, dict) or not wr.get("name"):
                    continue
                wr_basic = wr.get("basic_info") if isinstance(wr.get("basic_info"), dict) else {}
                wr_role = str(wr.get("role") or wr_basic.get("role") or "").lower()
                if (
                    str(wr.get("origin") or "").lower() == "role_slot_fill"
                    and str(wr_basic.get("slot_fill_role_key") or "").lower() == role_slug_key
                ) or (clean_role.lower() in wr_role or (wr_role and wr_role in clean_role.lower())):
                    return _build_npc_dict_from_roster(wr)

            fac_chars = db.get_school_characters_by_facility(sess_id, effective_location, limit=10) if hasattr(db, "get_school_characters_by_facility") else []
            roster_chars = db.get_school_roster(sess_id) if hasattr(db, "get_school_roster") else []
            all_contacts = safe_get_contacts(sess_id, ensure_scene=False, resolve_relations=False)
            eff_low = str(effective_location or "").lower()
            local_contacts = [
                c for c in all_contacts
                if isinstance(c, dict) and eff_low and str((c.get("basic_info") or {}).get("location") or c.get("location") or "").lower() in eff_low
            ]
            for c in local_contacts + (fac_chars or []) + all_contacts + (roster_chars or []):
                if not isinstance(c, dict) or not c.get("name"):
                    continue
                c_role = str(c.get("role") or (c.get("basic_info") or {}).get("role") or "").lower()
                c_club = str(c.get("club") or (c.get("basic_info") or {}).get("club") or "").lower()
                role_toks = set(re.findall(r'[a-z]{3,}', clean_role.lower())) - {"the", "and", "for"}
                is_match = clean_role.lower() in c_role or (c_role and c_role in clean_role.lower())
                if not is_match and role_toks:
                    if any(
                        re.search(rf"\b{re.escape(t)}\b", c_role) or re.search(rf"\b{re.escape(t)}\b", c_club)
                        for t in role_toks
                        if t not in (
                            "rep", "club", "student", "member", "representative",
                            "commuter", "resident", "local", "worker", "person", "citizen", "guest", "visitor",
                        )
                    ):
                        is_match = True
                if is_match:
                    from mechanics.characters.rosters.employment_policy import is_prohibited_teen_civilian_assignment
                    from mechanics.world.locations.access_gate import can_npc_stage_at_facility

                    if is_prohibited_teen_civilian_assignment(
                        c,
                        role=clean_role,
                        workplace_node_id=fac_nid or "",
                        workplace_name=effective_location,
                        scen_key=scen_key,
                    ):
                        continue
                    c_club_fac = str(
                        c.get("club") or c.get("faction") or (c.get("basic_info") or {}).get("club") or (c.get("basic_info") or {}).get("faction") or ""
                    ).strip().lower()
                    loc_fac_low = f"{fac_nid or ''} {effective_location}".lower()
                    if ("loc_agency_hq" in loc_fac_low or "m.c.o.a" in loc_fac_low) and c_club_fac and not any(
                        tok in c_club_fac for tok in ("m.c.o.a", "oversight", "public_agency")
                    ):
                        continue
                    if not can_npc_stage_at_facility(c, effective_location, session=session, current_minute=eff_min, scen_key=scen_key):
                        continue
                    if c.get("appearance") and isinstance(c.get("appearance"), dict):
                        matched_grade = str(c.get("grade") or (c.get("basic_info") or {}).get("grade") or "").strip()
                        if not matched_grade:
                            matched_grade = normalize_standing(c.get("role") or clean_role, "", scen_key=scen_key)
                        matched_age = c.get("age_group") or (c.get("basic_info") or {}).get("age_group") or derive_age_group(grade=matched_grade, role=c.get("role") or clean_role, scen_key=scen_key)
                        b_info = dict(c.get("basic_info") or {})
                        b_info.setdefault("role", c.get("role") or clean_role)
                        b_info.setdefault("grade", matched_grade)
                        b_info.setdefault("age_group", matched_age)
                        b_info.setdefault("location", effective_location)
                        return {
                            "name": c["name"],
                            "role": c.get("role") or (c.get("basic_info") or {}).get("role") or clean_role,
                            "grade": matched_grade,
                            "age_group": matched_age,
                            "gender": c.get("gender") or (c.get("basic_info") or {}).get("gender") or "female",
                            "appearance": c.get("appearance") or {},
                            "traits": c.get("traits") or [],
                            "unlocked_traits": c.get("unlocked_traits") or (c.get("traits") or [])[:2],
                            "basic_info": b_info,
                            "status_effects": ["Present"],
                            "stage_role": "active_partner",
                            "attention_ring": "ring_1_primary",
                        }
                    matched_seed_char = c
                    break
        except Exception:
            pass

    if matched_seed_char:
        npc_name = str(matched_seed_char.get("name") or "").strip() or namegen.generate_person_name(scenario=scen_key)
        clean_role = str(matched_seed_char.get("role") or (matched_seed_char.get("basic_info") or {}).get("role") or clean_role).strip()
        gender = str(matched_seed_char.get("gender") or "").strip().lower() or infer_contact_gender({"name": npc_name, "basic_info": {"role": clean_role}}) or "female"
        race_val = str(matched_seed_char.get("race") or "human").strip() or "human"
    else:
        role_words = set(re.findall(r"[a-z]+", clean_role.lower()))
        role_gender_hint = ""
        if role_words & {
            "waitress", "actress", "hostess", "priestess", "headmistress", "mistress",
            "barmaid", "maid", "queen", "princess", "lady", "madam", "madame",
            "sister", "mother", "matron", "girl", "woman", "heroine",
        }:
            role_gender_hint = "female"
        elif role_words & {
            "waiter", "host", "priest", "headmaster", "master", "barman",
            "king", "prince", "lord", "sir", "father", "brother", "boy", "man", "gentleman",
        }:
            role_gender_hint = "male"
        else:
            player_gen = db.get_session_player_gender(sess_id) if sess_id else ""
            from content.scenario_data import resolve_scenario_npc_gender
            role_gender_hint = resolve_scenario_npc_gender(scen_key, player_gen, rng=random)
        demo_policy: dict = {}
        if sess_id:
            try:
                from mechanics.world.locations.realms import get_node_hierarchy_roles_in_memory
                from mechanics.world.venues.slot_resolver import resolve_zone_demographic_policy

                _sp_nodes = db.get_session_world_nodes(int(sess_id)) or []
                _sp_nodes_by_id = {
                    str(n.get("node_id") or "").strip(): n
                    for n in _sp_nodes
                    if isinstance(n, dict) and n.get("node_id")
                }
                _sp_nid = str(fac_nid or (session.get("current_node_id") if isinstance(session, dict) else "") or "").strip()
                if _sp_nid and _sp_nid in _sp_nodes_by_id:
                    _sp_hier = get_node_hierarchy_roles_in_memory(_sp_nid, _sp_nodes_by_id)
                    demo_policy = resolve_zone_demographic_policy(
                        _sp_hier.get("zone"),
                        realm_node=_sp_hier.get("realm"),
                        scen_key=scen_key,
                    )
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                demo_policy = {}
        _policy_name_pool = str(demo_policy.get("name_pool") or "").strip() or None
        npc_name = namegen.generate_person_name(
            scenario=scen_key,
            gender=role_gender_hint,
            culture=_policy_name_pool,
        )
        gender = role_gender_hint or infer_contact_gender({"name": npc_name, "basic_info": {"role": clean_role}}) or "female"
        _policy_species = [
            str(s).strip()
            for s in (demo_policy.get("species_pool") or ())
            if str(s or "").strip()
        ]
        if _policy_species:
            import hashlib
            _sp_seed = f"{sess_id or 0}:{npc_name.lower()}".encode("utf-8")
            _sp_idx = int(hashlib.sha256(_sp_seed).hexdigest()[:16], 16) % len(_policy_species)
            race_val = _policy_species[_sp_idx]
        else:
            from mechanics.characters.races import normalize_race
            race_val = normalize_race("", scen_key, seed=f"{sess_id or 0}:{npc_name.lower()}") or "human"

    traits, prefs = split_traits_and_preferences(
        [],
        [],
        role=clean_role,
        race=race_val,
        seed_str=f"{npc_name}_{clean_role}_{effective_location}",
        gender=gender,
    )
    char_grade = str((matched_seed_char or {}).get("grade") or ((matched_seed_char or {}).get("basic_info") or {}).get("grade") or "").strip()
    from mechanics.characters.rosters.employment_policy import (
        is_prohibited_teen_civilian_role,
        is_prohibited_teen_civilian_workplace,
    )

    is_prohibited_for_teen = is_prohibited_teen_civilian_role(clean_role) or is_prohibited_teen_civilian_workplace(
        fac_nid or "", effective_location
    )
    if is_prohibited_for_teen and char_grade.lower() in ("freshman", "sophomore", "junior", "senior", "student", "youth peer", ""):
        derived_st = normalize_standing(clean_role, "", scen_key=scen_key)
        char_grade = "Staff" if derived_st == "Staff" else "Citizen"
    elif is_school_scenario(scen_key) and not char_grade:
        derived_standing = normalize_standing(clean_role, "", scen_key=scen_key)
        if derived_standing in ("Faculty", "Staff", "Citizen"):
            char_grade = derived_standing
        else:
            if is_adult_age_group(derive_age_group(grade="", role=clean_role, scen_key=scen_key)):
                char_grade = "Citizen"
            elif any(k in effective_location.lower() for k in ("school", "academy", "classroom", "campus", "courtyard", "cafeteria", "gate", "field", "gym", "hall")):
                char_grade = "Sophomore"
            else:
                char_grade = "Citizen"
    derived_role_age = derive_age_group(grade=char_grade, role=clean_role, scen_key=scen_key)
    if is_prohibited_for_teen and not is_adult_age_group(derived_role_age):
        role_only_age = derive_age_group(grade="", role=clean_role, scen_key=scen_key)
        char_age_group = role_only_age if is_adult_age_group(role_only_age) else AGE_GROUP_YOUNG_ADULT
    else:
        char_age_group = derived_role_age

    _coat_counts_sp = (
        collect_session_species_coat_counts(int(sess_id))
        if sess_id and is_beast_race(race_val) and not is_half_beast_race(race_val)
        else {}
    )
    app_dict = normalize_appearance(
        {},
        gender=gender,
        race=race_val,
        desc=f"{npc_name} ({clean_role})",
        scen_key=scen_key,
        traits=traits,
        role=clean_role,
        name=npc_name,
        age_group=char_age_group,
        used_coat_counts=_coat_counts_sp,
    )
    demeanor = str(app_dict.get("intimate_demeanor") or "attentive")
    slug_id = re.sub(r"[^a-z0-9]+", "_", npc_name.lower()).strip("_")

    npc_dict = {
        "npc_id": slug_id,
        "name": npc_name,
        "role": clean_role,
        "grade": char_grade,
        "age_group": char_age_group,
        "gender": gender,
        "race": race_val,
        "origin": "household" if (_is_private_residence and _is_household_role) else "role_slot_fill",
        "tier_status": "acquaintance",
        "demeanor": demeanor,
        "traits": traits,
        "unlocked_traits": traits[:2],
        "preferences": prefs,
        "appearance": app_dict,
        "location": effective_location,
        "status_effects": ["Present"],
        "stage_role": "active_partner",
        "attention_ring": "ring_1_primary",
        "basic_info": {
            "role": clean_role,
            "grade": char_grade,
            "age_group": char_age_group,
            "gender": gender,
            "location": effective_location,
            "slot_fill_role_key": role_slug_key,
            "met_in_person": True,
        },
    }

    if sess_id:
        roster_payload = {
            "npc_id": slug_id,
            "name": npc_name,
            "gender": gender,
            "race": race_val,
            "role": clean_role,
            "origin": "household" if (_is_private_residence and _is_household_role) else "role_slot_fill",
            "tier_status": "acquaintance",
            "met_in_person": True,
            "workplace_node_id": "" if _is_private_residence else (fac_nid or ""),
            "home_node_id": (fac_nid or "") if (_is_private_residence and _is_household_role) else "",
            "shift_profile": "day",
            "staff_status": "active",
            "traits": traits,
            "appearance": app_dict,
            "basic_info": npc_dict["basic_info"],
        }
        lore_desc = f"{npc_name} ({clean_role}) encountered at {effective_location}."
        if persist_db:
            try:
                db.upsert_world_roster_npc(int(sess_id), roster_payload, turn_number=eff_turn)
                db.upsert_lorebook_entity(
                    session_id=int(sess_id),
                    entity_type="person",
                    name=npc_name,
                    description=lore_desc,
                    disposition="neutral",
                    gender=gender,
                    appearance=app_dict,
                    traits=npc_dict["unlocked_traits"],
                )
            except Exception:
                pass
        elif isinstance(staged_ops, dict):
            staged_ops.setdefault("roster_upserts", []).append({
                "roster_payload": roster_payload,
                "turn_number": eff_turn,
                "name": npc_name,
                "lorebook_description": lore_desc,
                "gender": gender,
                "appearance": app_dict,
                "traits": npc_dict["unlocked_traits"],
            })

    return npc_dict


def resolve_pre_turn_role_spawning_and_crowd_promotion(sctx: _PreTurnStageContext) -> Optional[str]:
    """Compute effective stage node ID and run Step 5 crowd promotion or canonical role spawning (max 1/turn)."""
    sctx.resolved_node_id = (
        sctx.effective_node_id
        if (sctx.is_movement and sctx.effective_node_id)
        else (
            sctx.effective_node_id
            or sctx.session.get("current_node_id")
            or (db.resolve_node_id_from_location(sctx.sess_id, sctx.effective_location) if sctx.sess_id else None)
        )
    )
    resolved_node_id = sctx.resolved_node_id
    from game_engine.turn.generation import _SPAWN_ROLE_RE
    from mechanics.characters.rosters.population_seeder import (
        collect_session_species_coat_counts,
        hydrate_roster_npc_on_scene,
    )
    _CROWD_APPROACH_RE = re.compile(
        r"\b(passerby|bystander|pedestrian|shopper|commuter|stranger|someone\s+in\s+the\s+crowd|random\s+citizen|local)\b",
        re.IGNORECASE,
    )
    role_slot_fills_done = 0
    for a in (sctx.actions or []):
        if role_slot_fills_done >= 1:
            break
        lbl_str_c = str(a.get("label", "") if isinstance(a, dict) else a).strip()
        overflow_cands = sctx.crowd_state.get("overflow_candidates") if isinstance(sctx.crowd_state, dict) else None
        if overflow_cands and _CROWD_APPROACH_RE.search(lbl_str_c):
            promoted_cand = dict(overflow_cands.pop(0))
            p_nm = str(promoted_cand.get("name") or "").strip()
            if p_nm and p_nm.lower() not in sctx.seen_stage_names:
                _ov_coats = collect_session_species_coat_counts(int(sctx.sess_id)) if sctx.sess_id else {}
                patch = hydrate_roster_npc_on_scene(promoted_cand, sctx.scen_key, used_coat_counts=_ov_coats)
                if isinstance(patch, dict):
                    promoted_cand["appearance"] = dict(patch["appearance"])
                    promoted_cand["traits"] = list(patch["traits"])
                    b_upd = dict(promoted_cand.get("basic_info") or {})
                    b_upd.update(patch["basic_info_updates"])
                    promoted_cand["basic_info"] = b_upd
                    if sctx.persist_db and sctx.sess_id:
                        db.hydrate_world_roster_visuals(int(sctx.sess_id), [patch])
                    else:
                        sctx.pending_roster_ops.setdefault("visual_hydrations", []).append(patch)
                promoted_cand["presence_tier"] = 5
                promoted_cand["presence_reason"] = "crowd_overflow_promotion"
                promoted_cand["stage_role"] = "active_partner"
                sctx.add_stage_npc(promoted_cand)
                if p_nm not in sctx.new_partners:
                    sctx.new_partners.append(p_nm)
                sctx.crowd_state["overflow_count"] = max(0, int(sctx.crowd_state.get("overflow_count") or 0) - 1)
                role_slot_fills_done += 1
                sctx.stage_directives.append(
                    f"[STAGE DIRECTION — CROWD OVERFLOW PROMOTION]: The bystander approached by the player is "
                    f"{p_nm} ({promoted_cand.get('role') or 'Local'}). Use their canonical name '{p_nm}' instead of inventing a new NPC."
                )
                break
        role_req = str(a.get("spawns_npc_role") or "").strip() if isinstance(a, dict) else ""
        if not role_req:
            lbl_str = str(a.get("label", "") if isinstance(a, dict) else a).strip()
            m_role = _SPAWN_ROLE_RE.search(lbl_str)
            if m_role:
                cand_r = m_role.group(1).strip()
                if any(rk in cand_r.lower() for rk in _CANONICAL_ROLE_KEYWORDS):
                    role_req = cand_r
        if role_req:
            already_has_role = any(
                role_req.lower() in str(n.get("role", "")).lower()
                or role_req.lower() in _get_npc_name(n).lower()
                for n in sctx.stage_npcs
            )
            if not already_has_role:
                sp_npc = _spawn_canonical_role_npc_pre_turn(
                    sctx.session,
                    role_req,
                    sctx.effective_location,
                    persist_db=sctx.persist_db,
                    facility_node_id=sctx.resolved_node_id if _session_has_world_nodes(sctx.sess_id) else None,
                    staged_ops=sctx.pending_roster_ops,
                )
                if isinstance(sp_npc, dict) and sp_npc.get("name"):
                    role_slot_fills_done += 1
                    sctx.add_stage_npc(sp_npc)
                    if sp_npc["name"] not in sctx.new_partners:
                        sctx.new_partners.append(sp_npc["name"])
                    sctx.spawned_role_npcs.append(sp_npc)
                    sctx.stage_directives.append(
                        f"[STAGE DIRECTION — CANONICAL ROLE ENCOUNTER]: The {sp_npc['role']} approached by the player is {sp_npc['name']}. "
                        f"Use their exact canonical name '{sp_npc['name']}' in narrative."
                    )
    return sctx.resolved_node_id
