from __future__ import annotations

import db
import hashlib
import json
import logging
import sqlite3
import threading
import time
from typing import Any, Mapping, Sequence
from ..core import (UnitOfWork, get_conn, is_in_readonly_uow, is_in_rollback_savepoint, uow_cache_get, uow_cache_set, uow_fast_copy)
from .contacts_enrichment import _enrich_contact_basic_info, _is_empty_info_val, _merge_basic_info_safely
from .households_factions import _parse_contact_member_row, _parse_household_row, get_factions, get_household_by_id

log = logging.getLogger(__name__)


def _resolve_contact_age_group(
    info: dict[str, Any] | None,
    *,
    role: str = "",
    race: str = "",
    raw_race: str = "",
    scen_key: str = "",
    raw_existing_info: dict[str, Any] | None = None,
    incoming_basic_info: dict[str, Any] | None = None,
) -> str:
    """Resolve canonical 6-tier age_group while respecting existing immutability."""
    import mechanics.characters.rosters.roster_tags as _rt

    data = info if isinstance(info, dict) else {}
    inc_map = incoming_basic_info if isinstance(incoming_basic_info, dict) else {}
    explicit = _rt.normalize_age_group(inc_map.get("age_group")) or _rt.normalize_age_group(data.get("age_group"))
    if explicit:
        resolved = explicit
    else:
        numeric_age = data.get("age")
        inferred = ""
        if numeric_age not in (None, "", "None", "Unknown"):
            inferred = _rt.age_group_from_numeric_age(
                numeric_age,
                race=str(race or data.get("race") or ""),
                raw_race=str(raw_race or data.get("raw_race") or ""),
            )
        if inferred:
            resolved = inferred
        else:
            hh_low = str(data.get("household_role") or "").strip().lower()
            resolved = _rt.derive_age_group(
                grade=str(data.get("grade") or ""),
                role=str(role or data.get("role") or data.get("occupation") or ""),
                social_role_type=str(data.get("social_role_type") or ""),
                scen_key=str(scen_key or ""),
                is_family=bool(data.get("is_adult_family") or hh_low in ("father", "mother", "guardian")),
                agent_tier=data.get("agent_tier") or 0,
                is_sovereign=bool(data.get("is_sovereign")),
                is_royal_heir=bool(data.get("is_royal_heir")),
            )
    if isinstance(raw_existing_info, dict) and raw_existing_info:
        existing_probe = dict(raw_existing_info)
        for _hk in ("grade", "origin", "social_role_type", "is_student", "is_student_agent", "is_student_operative"):
            if not existing_probe.get(_hk) and data.get(_hk) and not inc_map.get(_hk):
                existing_probe[_hk] = data[_hk]
        return _rt.resolve_immutable_age_group(
            existing_probe,
            {"age_group": resolved},
            existing_origin=str(existing_probe.get("origin") or data.get("origin") or ""),
        )
    return resolved


def _is_child_contact_age(age_group: Any) -> bool:
    import mechanics.characters.rosters.roster_tags as _rt

    return _rt.is_child_age_group(age_group)


def _is_child_contact_record(
    info: dict[str, Any] | None,
    *,
    role: str = "",
    race: str = "",
    scen_key: str = "",
) -> bool:
    return _is_child_contact_age(
        _resolve_contact_age_group(info, role=role, race=race, scen_key=scen_key)
    )


def _has_valid_intrinsic_profile(info: Any) -> bool:
    return (
        isinstance(info, dict)
        and isinstance(info.get("intrinsic_profile"), dict)
        and isinstance(info["intrinsic_profile"].get("stats"), dict)
        and bool(info["intrinsic_profile"].get("intrinsic_level"))
    )


def _compute_intrinsic_profile_for_record(
    npc_id: str,
    name: str,
    info: Mapping[str, Any] | None,
    *,
    race: str = "",
    traits: Sequence[str] = (),
    world_seed: int = 0,
    scenario: str = "fantasy",
    top_record: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    from mechanics.attributes import generate_npc_intrinsic_profile
    import mechanics.characters.rosters.roster_tags as _rt

    binfo = info if isinstance(info, Mapping) else {}
    rec = top_record if isinstance(top_record, Mapping) else {}
    eff_nid = str(npc_id or rec.get("npc_id") or name or "npc").strip().lower().replace(" ", "_")
    role = str(
        rec.get("role")
        or rec.get("occupation")
        or binfo.get("role")
        or binfo.get("occupation")
        or ""
    ).strip()
    grade = str(rec.get("grade") or binfo.get("grade") or "").strip()
    faction_rank = int(rec.get("faction_rank") or binfo.get("faction_rank") or 0)
    agent_tier = int(rec.get("agent_tier") or binfo.get("agent_tier") or 0)
    eff_race = str(race or rec.get("race") or binfo.get("race") or "human").strip() or "human"
    srt = str(rec.get("social_role_type") or binfo.get("social_role_type") or "").strip()
    is_fam = bool(rec.get("is_adult_family") or binfo.get("is_adult_family"))
    age_group = _rt.normalize_age_group(rec.get("age_group") or binfo.get("age_group")) or _rt.derive_age_group(
        grade=grade,
        role=role,
        social_role_type=srt,
        scen_key=scenario,
        is_family=is_fam,
        agent_tier=agent_tier,
    )
    tag_low = str(rec.get("anomalous_npc_tag") or binfo.get("anomalous_npc_tag") or "").strip().lower()
    is_sa = bool(
        agent_tier > 0
        or rec.get("is_special_agent")
        or binfo.get("is_special_agent")
        or tag_low == "special_agent"
    )
    is_anom_ent = bool(
        rec.get("is_anomalous_entity")
        or binfo.get("is_anomalous_entity")
        or tag_low == "anomaly_entity"
    )
    is_folk_loc = bool(
        rec.get("is_folklore_local")
        or binfo.get("is_folklore_local")
        or tag_low == "folklore_local"
    )
    entity_type = str(
        rec.get("entity_type")
        or binfo.get("entity_type")
        or ("special_agent" if is_sa else "civilian")
    ).strip().lower()
    if entity_type not in ("civilian", "special_agent", "minion", "standard", "elite", "miniboss", "boss"):
        entity_type = "special_agent" if is_sa else "civilian"
    raw_override = rec.get("override_level") or binfo.get("override_level")
    override_level = int(raw_override) if raw_override is not None else None
    clean_traits = tuple(str(t).strip() for t in (traits or ()) if str(t or "").strip())

    return generate_npc_intrinsic_profile(
        eff_nid,
        world_seed=int(world_seed or 0),
        role=role,
        grade=grade,
        faction_rank=faction_rank,
        agent_tier=agent_tier,
        age_group=age_group,
        race=eff_race,
        traits=clean_traits,
        is_unique_proprietor=bool(rec.get("is_unique_proprietor") or binfo.get("is_unique_proprietor")),
        has_hidden_secret=bool(rec.get("has_hidden_secret") or binfo.get("hidden_secret") or binfo.get("has_hidden_secret")),
        is_hidden_awakened=bool(rec.get("is_hidden_awakened") or binfo.get("hidden_awakened") or binfo.get("is_hidden_awakened")),
        is_anomalous_entity=is_anom_ent,
        is_folklore_local=is_folk_loc,
        entity_type=entity_type,
        scenario=scenario,
        override_level=override_level,
        long_lived_race_tokens=_rt.LONG_LIVED_RACE_TOKENS,
    )


def _ensure_info_intrinsic_profile(
    info: dict[str, Any],
    *,
    npc_id: str,
    name: str,
    race: str = "",
    traits: Sequence[str] = (),
    world_seed: int = 0,
    scenario: str = "fantasy",
    top_record: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], bool]:
    if _has_valid_intrinsic_profile(info):
        return dict(info["intrinsic_profile"]), False
    prof = _compute_intrinsic_profile_for_record(
        npc_id,
        name,
        info,
        race=race,
        traits=traits,
        world_seed=world_seed,
        scenario=scenario,
        top_record=top_record,
    )
    info["intrinsic_profile"] = prof
    return prof, True


def _apply_child_contact_read_guard(d: dict[str, Any], scen_key: str) -> None:
    """Enforce strictly platonic readback state for child contacts."""
    binfo = d.get("basic_info") if isinstance(d.get("basic_info"), dict) else {}
    if not _is_child_contact_record(
        binfo,
        role=str(binfo.get("role") or binfo.get("occupation") or ""),
        race=str(d.get("race") or binfo.get("race") or ""),
        scen_key=scen_key,
    ):
        return
    d["track"] = "platonic"
    d["intimate_memories"] = []
    d["shared_romantic_milestones"] = []
    d["intimate_profile"] = {}
    d["past_intimate_events"] = []
    d["gameplay_intimate_events"] = []
    d["past_intimate_entries"] = []
    d["past_intimate_history"] = ""
    d.pop("intercourse_experience", None)
    d.pop("oral_experience", None)
    d.pop("manual_experience", None)
    d.pop("anal_experience", None)
    app = d.get("appearance")
    if isinstance(app, dict):
        from mechanics.intimacy.appearance import _CHILD_STRIPPED_INTIMATE_KEYS

        for k in _CHILD_STRIPPED_INTIMATE_KEYS:
            app.pop(k, None)
        app.pop("intimate_memories", None)
        app.pop("shared_romantic_milestones", None)
        app.pop("openness", None)

def _escape_sql_like(val: str) -> str:
    """Escapes SQLite LIKE metacharacters (`\\`, `%`, `_`) for literal prefix matching."""
    return val.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def upsert_contact(session_id: int, npc_id: str, name: str, character_id: int = 0,
                   basic_info: dict = None, delta_score: int = 0, track: str = None,
                   new_traits: list = None, new_preferences: list = None, race: str = "", gender: str = "", appearance: dict = None,
                   new_memory: str = None, new_general_memory: str = None, narrative_text: str = "",
                   open_thread: str = "", emotional_tone: str = "", intimate_profile: dict = None,
                   household_role: str | None = None, scenario: str | None = None) -> dict:
    import mechanics.characters.persona as persona
    import mechanics.intimacy as intimacy
    from content import namegen
    from mechanics.intimacy.logic import (
        merge_intercourse_states,
        merge_oral_states,
        merge_manual_states,
        merge_anal_states,
    )
    from mechanics.intimacy.ledger import (
        normalize_gender,
        get_intimate_events,
        compute_intimate_tracks_from_ledger,
    )

    if isinstance(npc_id, (int, float)) and isinstance(character_id, str):
        character_id, npc_id, name = int(npc_id), str(name or ""), character_id
    elif isinstance(npc_id, (int, float)):
        npc_id = str(npc_id)

    # Reject invalid / corrupted entity names from LLM reasoning leaks or collective groups
    if not namegen.is_valid_entity_name(name) and not namegen.is_valid_entity_name(npc_id) and \
       not namegen.is_generic_role_name(name) and not namegen.is_generic_role_name(npc_id):
        return {}
    if namegen.is_collective_entity_name(name) or namegen.is_collective_entity_name(npc_id):
        return {}
    # Hard lock: Entity Patrons can never be registered as Contacts or gain friendship/romance affinity.
    b_chk = basic_info if isinstance(basic_info, dict) else {}
    if (
        str(npc_id or "").strip().lower().startswith("patron_npc_")
        or bool(b_chk.get("is_patron_entity") or b_chk.get("is_astral_communion"))
        or str(b_chk.get("role") or "").strip().lower() in (
            "entity patron", "contained entity patron", "astral patron presence",
        )
    ):
        return {}

    # Code-level guarantee: named characters/contacts must have a proper personal name
    raw_identifier = name or npc_id or ""
    if namegen.is_generic_role_name(name) or namegen.is_generic_role_name(npc_id) or \
       not namegen.is_valid_entity_name(name) or not namegen.is_valid_entity_name(npc_id):
        role_title = str(name if (namegen.is_generic_role_name(name) or not namegen.is_valid_entity_name(name)) else npc_id)
        matched_name = None
        with get_conn() as conn:
            fac_rows = conn.execute("SELECT leadership_roster_json FROM factions WHERE session_id=?", (session_id,)).fetchall()
            for fr in fac_rows:
                try:
                    r_list = json.loads(fr["leadership_roster_json"] or "[]")
                    for r in r_list:
                        if r.get("title", "").lower() == role_title.lower() or role_title.lower() in r.get("title", "").lower():
                            matched_name = r.get("name")
                            break
                except Exception:
                    pass
                if matched_name:
                    break

        if not matched_name:
            # Ambient generic roles (e.g. "Town Guard", "Merchant", "Villager") without explicit faction leadership cannot be contacts
            return {}

        clean_name = matched_name
        if basic_info is None or not isinstance(basic_info, dict):
            basic_info = {}
        basic_info["role"] = role_title
        if role_title.lower() not in basic_info.get("description", "").lower():
            basic_info["description"] = f"{role_title} — {basic_info.get('description', '')}".strip(" —")

        name = clean_name
        npc_id = clean_name.lower().replace(" ", "_")
    else:
        npc_id = (npc_id or name or "").strip().lower().replace(" ", "_")
        name = (name or "").strip()

    if not npc_id or not name:
        return {}

    sess = None
    if scenario and str(scenario).strip():
        scen = str(scenario).strip()
    else:
        sess = db.get_session_meta(session_id)
        scen = sess.get("scenario", "fantasy") if sess else "fantasy"
    import mechanics.social.relationships.relationships_engine as relationships
    from content import scenario_data
    n_role = (basic_info.get("role") if isinstance(basic_info, dict) else "") or ""
    n_desc = (basic_info.get("description") if isinstance(basic_info, dict) else "") or ""
    n_grade = (basic_info.get("grade") if isinstance(basic_info, dict) else "") or ""
    n_srt = (basic_info.get("social_role_type") if isinstance(basic_info, dict) else "") or ""
    n_age_group = (basic_info.get("age_group") if isinstance(basic_info, dict) else "") or ""
    is_promoted_adult_family = (
        str(household_role or "").strip().lower() in ("father", "mother")
        or bool(isinstance(basic_info, dict) and basic_info.get("is_adult_family"))
    )
    is_desire_partner = bool(
        (isinstance(basic_info, dict) and basic_info.get("is_desire_room_partner"))
        or str(npc_id or "").strip().lower().startswith("desire_")
    )
    skip_sess_lookup = bool(
        scenario
        and str(scenario).strip()
        and not scenario_data.is_anomalous_incursions_scenario(scen)
        and not scenario_data.is_anomalous_high_school_scenario(scen)
    )
    if not is_promoted_adult_family and not is_desire_partner and not relationships.is_contact_eligible(
        name=name,
        role=n_role,
        description=n_desc,
        scenario=scen,
        session_id=session_id,
        grade=n_grade,
        social_role_type=n_srt,
        age_group=n_age_group,
        is_adult_family=is_promoted_adult_family,
        preloaded_session=sess,
        skip_session_lookup=skip_sess_lookup,
    ):
        return {}

    now = time.time()
    if hasattr(appearance, "model_dump"):
        appearance = appearance.model_dump(exclude_none=True)
    app_json = json.dumps(appearance) if isinstance(appearance, dict) else (appearance or "{}")

    # Clean basic info description if present
    if basic_info and isinstance(basic_info, dict):
        basic_info = dict(basic_info)
        if basic_info.get("description"):
            basic_info["description"] = persona.sanitize_npc_description(basic_info["description"], appearance if isinstance(appearance, dict) else None)

    with get_conn() as conn:
        _fuzzy_matched = False
        _esc_nid = _escape_sql_like(npc_id)
        _esc_name = _escape_sql_like(name.lower())
        if character_id:
            existing = conn.execute(
                "SELECT * FROM contacts WHERE session_id=? AND (character_id=? OR character_id=0) AND (npc_id=? OR lower(name)=?)",
                (session_id, character_id, npc_id, name.lower())).fetchone()
            if not existing:
                _fuzzy_matched = True
                existing = conn.execute(
                    """SELECT * FROM contacts WHERE session_id=? AND (character_id=? OR character_id=0)
                       AND (npc_id LIKE ? ESCAPE '\\' OR lower(name) LIKE ? ESCAPE '\\' OR ? LIKE (lower(name) || ' %'))
                       ORDER BY id ASC LIMIT 1""",
                    (session_id, character_id, f"{_esc_nid}\\_%", f"{_esc_name} %", name.lower())).fetchone()
        else:
            existing = conn.execute(
                "SELECT * FROM contacts WHERE session_id=? AND (npc_id=? OR lower(name)=?)",
                (session_id, npc_id, name.lower())).fetchone()
            if not existing:
                _fuzzy_matched = True
                existing = conn.execute(
                    """SELECT * FROM contacts WHERE session_id=?
                       AND (npc_id LIKE ? ESCAPE '\\' OR lower(name) LIKE ? ESCAPE '\\' OR ? LIKE (lower(name) || ' %'))
                       ORDER BY id ASC LIMIT 1""",
                    (session_id, f"{_esc_nid}\\_%", f"{_esc_name} %", name.lower())).fetchone()

        if existing and _fuzzy_matched:
            _in_g_chk = str(gender or "").strip().lower()
            _ex_g_chk = str(dict(existing).get("gender") or "").strip().lower()
            if (
                _in_g_chk in ("female", "male")
                and _ex_g_chk in ("female", "male")
                and _in_g_chk != _ex_g_chk
            ):
                existing = None

        if existing:
            _ex_name_str = str(existing["name"] or "")
            _ex_low = _ex_name_str.strip().lower()
            _in_low = name.strip().lower()
            if _ex_low == _in_low:
                final_name = _ex_name_str
            elif (
                len(_ex_low.split()) > len(_in_low.split())
                and (_ex_low.startswith(f"{_in_low} ") or _ex_low.endswith(f" {_in_low}"))
            ):
                final_name = _ex_name_str
            elif len(_ex_low.split()) >= 2 and not (
                _in_low.startswith(f"{_ex_low} ") or _in_low.endswith(f" {_ex_low}")
            ):
                # Never overwrite an established multi-word contact name via fuzzy collision
                final_name = _ex_name_str
            else:
                final_name = name
            final_npc_id = existing["npc_id"]
            existing_dict = dict(existing)
            existing_gender = existing_dict.get("gender")
            if existing_gender and str(existing_gender).strip().lower() not in ("", "unknown"):
                cur_gender = existing_gender
            else:
                cur_gender = gender if gender else ""
            current_score = relationships.clamp_score(existing["relationship_score"] + delta_score)

            raw_cur_info = json.loads(existing["basic_info_json"] or "{}")
            cur_info = _merge_basic_info_safely(raw_cur_info, basic_info)
            if race and not _is_empty_info_val(race):
                cur_info["race"] = race
            cur_info = _enrich_contact_basic_info(
                conn, session_id, final_name, cur_info,
                scenario=scen, narrative_text=narrative_text
            )
            canonical_gender = cur_info.pop("_canonical_gender", "")
            canonical_race = cur_info.pop("_canonical_race", "")
            if canonical_gender:
                cur_gender = canonical_gender
                cur_info["gender"] = canonical_gender

            existing_dict = dict(existing)
            existing_race = canonical_race or existing_dict.get("race")
            from mechanics.characters.races import extract_race_from_text, normalize_race
            inferred_race = canonical_race or race or cur_info.get("race") or extract_race_from_text(narrative_text, scen_key=scen, name=final_name)
            
            # 1. Prefer canonical roster race or explicitly known non-empty, non-human existing race
            if canonical_race:
                cur_race = normalize_race(canonical_race, scen_key=scen, seed=final_name)
            elif existing_race and str(existing_race).strip().lower() not in ("", "unknown", "human"):
                cur_race = existing_race
            # 2. Next, prefer inferred/passed specific non-human race (upgrading if existing was placeholder human)
            elif inferred_race and str(inferred_race).strip().lower() not in ("", "unknown", "human"):
                cur_race = normalize_race(inferred_race, scen_key=scen, seed=final_name)
            # 3. If existing is confirmed human, keep it
            elif existing_race and str(existing_race).strip().lower() not in ("", "unknown"):
                cur_race = existing_race
            # 4. If inferred is explicitly human
            elif inferred_race and str(inferred_race).strip().lower() not in ("", "unknown"):
                cur_race = normalize_race(inferred_race, scen_key=scen, seed=final_name)
            # 5. Otherwise, fallback to empty to avoid locking default "human" (unless random beastfolk was assigned)
            else:
                fallback_race = normalize_race("", scen_key=scen, seed=final_name)
                cur_race = fallback_race if fallback_race != "human" else ""
            if cur_race:
                cur_info["race"] = cur_race

            resolved_age_group = _resolve_contact_age_group(
                cur_info,
                role=str(cur_info.get("role") or ""),
                race=cur_race,
                raw_race=str(inferred_race or race or ""),
                scen_key=scen,
                raw_existing_info=raw_cur_info,
                incoming_basic_info=basic_info,
            )
            if resolved_age_group:
                cur_info["age_group"] = resolved_age_group
            is_child_contact = _is_child_contact_age(resolved_age_group)

            cur_raw_traits = json.loads(existing_dict.get("unlocked_traits_json") or "[]")
            cur_raw_prefs = json.loads(existing_dict.get("preferences_json") or "[]")
            cur_memories = json.loads(existing_dict.get("intimate_memories_json") or "[]")
            if not isinstance(cur_memories, list):
                cur_memories = []
            cur_recent_memories = json.loads(existing_dict.get("rel_history_json") or "[]")
            if not isinstance(cur_recent_memories, list):
                cur_recent_memories = []

            if existing_dict.get("appearance_json"):
                try:
                    old_app = json.loads(existing_dict.get("appearance_json") or "{}")
                    if isinstance(old_app.get("intimate_memories"), list):
                        for m in old_app["intimate_memories"]:
                            m_str = str(m).strip() if m else ""
                            if m_str and m_str not in cur_memories:
                                cur_memories.append(m_str)
                    if isinstance(old_app.get("recent_memories"), list):
                        for rm in old_app["recent_memories"]:
                            rm_str = str(rm).strip() if rm else ""
                            if rm_str and rm_str not in cur_recent_memories:
                                cur_recent_memories.append(rm_str)
                except Exception:
                    pass

            if appearance and isinstance(appearance, dict):
                if isinstance(appearance.get("intimate_memories"), list):
                    for m in appearance["intimate_memories"]:
                        m_str = str(m).strip() if m else ""
                        if m_str and m_str not in cur_memories:
                            cur_memories.append(m_str)
                if isinstance(appearance.get("recent_memories"), list):
                    for rm in appearance["recent_memories"]:
                        rm_str = str(rm).strip() if rm else ""
                        if rm_str and rm_str not in cur_recent_memories:
                            cur_recent_memories.append(rm_str)

            # Ensure any non-romantic memories are also present in cur_recent_memories
            from mechanics.intimacy import is_romantic_milestone_str
            for m in cur_memories:
                m_str = str(m).strip() if m else ""
                if not m_str or m_str.startswith("Past History:") or is_romantic_milestone_str(m_str):
                    continue
                if m_str not in cur_recent_memories:
                    cur_recent_memories.append(m_str)

            merged_traits_in = cur_raw_traits + (new_traits or [])
            merged_prefs_in = cur_raw_prefs + (new_preferences or [])
            clean_traits, clean_prefs = persona.split_traits_and_preferences(
                merged_traits_in,
                merged_prefs_in,
                role=cur_info.get("role", ""),
                race=cur_race,
                seed_str=f"{final_name}_{cur_info.get('description', '')}",
                gender=str(cur_gender or cur_info.get("gender") or ""),
            )
            
            pending_past_history_str = None
            if new_memory and isinstance(new_memory, str) and new_memory.strip():
                m_str = new_memory.strip()
                if m_str.startswith("Past History:") or is_romantic_milestone_str(m_str):
                    if m_str not in cur_memories:
                        cur_memories.append(m_str)
                        if len(cur_memories) > 100:
                            cur_memories = cur_memories[-100:]
                    if m_str.startswith("Past History:"):
                        pending_past_history_str = m_str
                else:
                    if m_str not in cur_recent_memories:
                        cur_recent_memories.append(m_str)
                        if len(cur_recent_memories) > 50:
                            cur_recent_memories = cur_recent_memories[-50:]

            if new_general_memory and isinstance(new_general_memory, str) and new_general_memory.strip():
                gm_str = new_general_memory.strip()
                if gm_str not in cur_recent_memories:
                    cur_recent_memories.append(gm_str)
                    if len(cur_recent_memories) > 50:
                        cur_recent_memories = cur_recent_memories[-50:]

            if is_child_contact:
                cur_memories = []
                pending_past_history_str = None

            existing_track = existing_dict.get("track") or "platonic"
            if track is not None and str(track).strip():
                cur_track = str(track).strip().lower()
            else:
                cur_track = existing_track
            if is_child_contact or (str(cur_race or "").strip().lower() in ("kitsune:myobu_fox", "ghoul:canid") and cur_track == "romantic"):
                cur_track = "platonic"

            existing_gender = existing_dict.get("gender")
            if existing_gender and str(existing_gender).strip().lower() not in ("", "unknown"):
                cur_gender = existing_gender
            else:
                cur_gender = gender if gender else ""

            cur_app = json.loads(existing_dict.get("appearance_json") or "{}")
            if not is_child_contact:
                try:
                    _prev_prof = json.loads(existing_dict.get("intimate_profile_json") or "{}")
                    if isinstance(_prev_prof, dict):
                        if _prev_prof.get("predetermined_intercourse") and not cur_app.get("predetermined_intercourse"):
                            cur_app["predetermined_intercourse"] = _prev_prof["predetermined_intercourse"]
                        if _prev_prof.get("had_first_time_with_player") and not cur_app.get("had_first_time_with_player"):
                            cur_app["had_first_time_with_player"] = _prev_prof["had_first_time_with_player"]
                        tracks = _prev_prof.get("tracks") or {}
                        for trk_name in ("intercourse", "oral", "manual", "anal"):
                            exp_key = f"{trk_name}_experience"
                            if tracks.get(trk_name) and not cur_app.get(exp_key):
                                cur_app[exp_key] = tracks[trk_name]
                except Exception:
                    pass
            from mechanics.intimacy.appearance import extract_appearance_from_text
            extracted_app = extract_appearance_from_text(f"{cur_info.get('description', '')} {narrative_text}", name=final_name)
            if extracted_app:
                cur_app = intimacy.merge_appearance_safely(cur_app, extracted_app)

            if is_child_contact:
                if appearance and isinstance(appearance, dict):
                    cur_app = intimacy.merge_appearance_safely(cur_app, appearance)
                cur_app = intimacy.normalize_appearance(
                    cur_app,
                    gender=cur_gender,
                    race=cur_race or "human",
                    desc=f"{final_name} ({cur_info.get('role', '')})",
                    scen_key=scen,
                    age_group="child",
                )
                cur_app.pop("intimate_memories", None)
                cur_app["recent_memories"] = list(cur_recent_memories)
                cur_app["rel_history"] = list(cur_recent_memories)
            else:
                cur_app["intimate_memories"] = list(cur_memories)
                cur_app["recent_memories"] = list(cur_recent_memories)
                cur_app["rel_history"] = list(cur_recent_memories)
                if appearance and isinstance(appearance, dict):
                    cur_app = intimacy.merge_appearance_safely(cur_app, appearance)
                cur_app["intimate_memories"] = list(cur_memories)
                cur_app["recent_memories"] = list(cur_recent_memories)
                cur_app["rel_history"] = list(cur_recent_memories)
                cur_app = intimacy.enforce_intimacy_safeguard_invariants(cur_app)

            if not cur_gender:
                try:
                    cur_gender = persona.infer_contact_gender({"name": final_name, "basic_info": cur_info, "appearance": cur_app}) or ""
                except Exception:
                    pass

            if pending_past_history_str and not is_child_contact:
                try:
                    from mechanics.intimacy.ledger import parse_past_history_entry_to_events, record_intimate_event
                    for pev in parse_past_history_entry_to_events(pending_past_history_str, char_gender=cur_gender):
                        record_intimate_event(
                            session_id=session_id,
                            character_id=final_npc_id,
                            partner_name=pev.get("partner_name", "Past Partner"),
                            act_type=pev.get("act_type", "intercourse"),
                            direction=pev.get("direction", "mutual"),
                            partner_id=None,
                            partner_role=pev.get("partner_role", "Former Classmate"),
                            turn_number=0,
                            event_origin="past_history",
                            is_physical=bool(pev.get("is_physical", True)),
                            count=pev.get("count", 1),
                            climax_count=0,
                            is_secret_affair=bool(pev.get("is_secret_affair", False)),
                            narrative_summary=pending_past_history_str,
                            character_gender=cur_gender,
                            conn=conn
                        )
                except Exception:
                    pass

            cur_open_thread = open_thread or existing_dict.get("open_thread", "")
            cur_emotional_tone = emotional_tone or existing_dict.get("emotional_tone", "")
            cur_hh_id = existing_dict.get("household_id")
            cur_hh_role = str(household_role or existing_dict.get("household_role") or "child").strip().lower()

            if is_child_contact:
                cur_prof = {}
                for k in ("intercourse_experience", "oral_experience", "manual_experience", "anal_experience",
                          "past_intimate_history", "past_intimate_entries", "intimate_preferences"):
                    cur_app.pop(k, None)
                ret_app = dict(cur_app)
            else:
                fresh_prof_row = conn.execute("SELECT intimate_profile_json FROM contacts WHERE id=?", (existing["id"],)).fetchone()
                try:
                    cur_prof = json.loads((fresh_prof_row["intimate_profile_json"] if fresh_prof_row else existing_dict.get("intimate_profile_json")) or "{}")
                except Exception:
                    cur_prof = {}
                if intimate_profile and isinstance(intimate_profile, dict):
                    for ip_k, ip_v in intimate_profile.items():
                        if ip_k == "disclosure_flags" and isinstance(ip_v, dict):
                            cur_prof.setdefault("disclosure_flags", {}).update(ip_v)
                        elif ip_k == "tracks" and isinstance(ip_v, dict):
                            cur_prof.setdefault("tracks", {}).update(ip_v)
                        else:
                            cur_prof[ip_k] = ip_v

                # Move any intimate keys that arrived in cur_app into cur_prof
                _intimate_keys = (
                    "sensitive_spots", "turn_ons", "turn_offs", "fetishes", "desires_and_kinks",
                    "act_likes", "act_dislikes", "intimate_preferences", "intimate_demeanor", "intimate_dynamic", "erotic_openness",
                    "undergarments", "bra", "underwear", "predetermined_intercourse", "had_first_time_with_player"
                )
                for k in _intimate_keys:
                    if k == "intimate_preferences":
                        incoming_ip = cur_app.get(k)
                        if isinstance(incoming_ip, dict) and incoming_ip and not cur_prof.get(k):
                            cur_prof[k] = dict(incoming_ip)
                    elif k in cur_app and k not in cur_prof:
                        cur_prof[k] = cur_app[k]
                    elif k == "had_first_time_with_player" and cur_app.get(k):
                        cur_prof[k] = cur_app[k]
                    cur_app.pop(k, None)
                if cur_app.get("openness") not in (None, "") and not cur_prof.get("erotic_openness"):
                    cur_prof["erotic_openness"] = cur_app["openness"]
                cur_app.pop("openness", None)

                if "tracks" not in cur_prof or not isinstance(cur_prof["tracks"], dict):
                    cur_prof["tracks"] = {}

                in_intercourse = cur_app.get("intercourse_experience") or (intimate_profile.get("tracks", {}).get("intercourse") if intimate_profile and isinstance(intimate_profile, dict) else None)
                if in_intercourse and in_intercourse not in ("", "unknown"):
                    cur_prof["tracks"]["intercourse"] = merge_intercourse_states(cur_prof["tracks"].get("intercourse", "virgin"), in_intercourse)

                in_oral = cur_app.get("oral_experience") or (intimate_profile.get("tracks", {}).get("oral") if intimate_profile and isinstance(intimate_profile, dict) else None)
                if in_oral and in_oral not in ("", "unknown"):
                    cur_prof["tracks"]["oral"] = merge_oral_states(cur_prof["tracks"].get("oral", "inexperienced"), in_oral)

                in_manual = cur_app.get("manual_experience") or (intimate_profile.get("tracks", {}).get("manual") if intimate_profile and isinstance(intimate_profile, dict) else None)
                if in_manual and in_manual not in ("", "unknown"):
                    cur_prof["tracks"]["manual"] = merge_manual_states(cur_prof["tracks"].get("manual", "inexperienced"), in_manual)

                in_anal = cur_app.get("anal_experience") or (intimate_profile.get("tracks", {}).get("anal") if intimate_profile and isinstance(intimate_profile, dict) else None)
                if in_anal and in_anal not in ("", "unknown"):
                    merged_a = merge_anal_states(cur_prof["tracks"].get("anal", "inexperienced"), in_anal)
                    if normalize_gender(cur_gender) == "female" and merged_a in ("has_done_anal", "has_done_and_received_anal"):
                        merged_a = "has_received_anal"
                    cur_prof["tracks"]["anal"] = merged_a

                cur_prof["tracks"].setdefault("intercourse", "virgin")
                cur_prof["tracks"].setdefault("oral", "inexperienced")
                cur_prof["tracks"].setdefault("manual", "inexperienced")
                cur_prof["tracks"].setdefault("anal", "inexperienced")

                # Deterministically seed named backstory partners once if non-baseline tracks exist with empty past_history
                existing_evs = get_intimate_events(session_id, final_npc_id, origin="past_history", conn=conn)
                has_non_baseline = any(
                    cur_prof["tracks"].get(act) not in ("virgin", "inexperienced", "unknown", "", None)
                    for act in ("intercourse", "oral", "manual", "anal")
                )
                if has_non_baseline and not existing_evs and not cur_prof.get("had_first_time_with_player"):
                    from mechanics.intimacy.generation import (
                        generate_past_intimate_history,
                        persist_generated_past_history,
                        resolve_non_player_existing_partner,
                    )
                    try:
                        _ex_rels = json.loads(existing_dict.get("relations_json") or "{}")
                        if not isinstance(_ex_rels, dict):
                            _ex_rels = {}
                    except (ValueError, TypeError):
                        _ex_rels = {}
                    _pl_names_u: list[str] = []
                    if session_id and character_id:
                        try:
                            _pc_r = conn.execute("SELECT name FROM characters WHERE id=?", (character_id,)).fetchone()
                            if _pc_r and _pc_r[0]:
                                _pl_names_u.append(str(_pc_r[0]))
                        except Exception:
                            pass
                    _has_ep, _ep_name, _ep_role = resolve_non_player_existing_partner(
                        _ex_rels,
                        basic_info=cur_info if isinstance(cur_info, dict) else {},
                        npc_id=final_npc_id,
                        player_names=_pl_names_u,
                    )
                    h_seed = int(hashlib.md5(f"{final_name}_{cur_race or 'human'}_{session_id}".encode("utf-8")).hexdigest(), 16)
                    past_hist = generate_past_intimate_history(
                        hash_val=h_seed,
                        race=cur_race or "human",
                        gender=cur_gender or "female",
                        scenario=scen,
                        openness=str(cur_prof.get("erotic_openness") or cur_prof.get("openness") or "moderate"),
                        intercourse=cur_prof["tracks"].get("intercourse", "virgin"),
                        oral=cur_prof["tracks"].get("oral", "inexperienced"),
                        manual=cur_prof["tracks"].get("manual", "inexperienced"),
                        anal=cur_prof["tracks"].get("anal", "inexperienced"),
                        has_existing_partner=_has_ep,
                        existing_partner_name=_ep_name,
                        existing_partner_role=_ep_role,
                    )
                    if past_hist:
                        persist_generated_past_history(
                            session_id=session_id,
                            character_id=final_npc_id,
                            history_dict=past_hist,
                            character_gender=cur_gender,
                            conn=conn
                        )
                        for ph_entry in (past_hist.get("entries") or []):
                            if ph_entry and ph_entry not in cur_memories:
                                cur_memories.append(ph_entry)

                # Deterministically synchronize from intimate_events ledger
                char_events = get_intimate_events(session_id, final_npc_id, physical_only=True, conn=conn)
                if char_events:
                    ledger_tracks = compute_intimate_tracks_from_ledger(char_events)
                    cur_prof["tracks"]["intercourse"] = merge_intercourse_states(
                        cur_prof["tracks"].get("intercourse", "virgin"),
                        ledger_tracks.get("intercourse", "virgin"),
                    )
                    cur_prof["tracks"]["oral"] = merge_oral_states(
                        cur_prof["tracks"].get("oral", "inexperienced"),
                        ledger_tracks.get("oral", "inexperienced"),
                    )
                    cur_prof["tracks"]["manual"] = merge_manual_states(
                        cur_prof["tracks"].get("manual", "inexperienced"),
                        ledger_tracks.get("manual", "inexperienced"),
                    )
                    merged_ledger_anal = merge_anal_states(
                        cur_prof["tracks"].get("anal", "inexperienced"),
                        ledger_tracks.get("anal", "inexperienced"),
                    )
                    if normalize_gender(cur_gender) == "female" and merged_ledger_anal in ("has_done_anal", "has_done_and_received_anal"):
                        merged_ledger_anal = "has_received_anal"
                    cur_prof["tracks"]["anal"] = merged_ledger_anal

                # Pop experience tracks from cur_app so appearance_json stays purely physical
                for k in ("intercourse_experience", "oral_experience", "manual_experience", "anal_experience",
                          "past_intimate_history", "past_intimate_entries", "intimate_preferences"):
                    cur_app.pop(k, None)

                # Build backward-compatible appearance dictionary for return
                ret_app = dict(cur_app)
                ret_app["intercourse_experience"] = cur_prof["tracks"]["intercourse"]
                ret_app["oral_experience"] = cur_prof["tracks"]["oral"]
                ret_app["manual_experience"] = cur_prof["tracks"]["manual"]
                ret_app["anal_experience"] = cur_prof["tracks"]["anal"]
                ret_app["predetermined_intercourse"] = cur_prof.get("predetermined_intercourse") or cur_prof["tracks"]["intercourse"]
                disc = cur_prof.get("disclosure_flags", {})
                for dfk, dfv in disc.items():
                    ret_app[dfk] = dfv
                for dfk in ("intimate_revealed", "intercourse_revealed", "oral_revealed", "manual_revealed", "anal_revealed"):
                    if cur_prof.get(dfk):
                        ret_app[dfk] = cur_prof[dfk]
                if cur_prof.get("had_first_time_with_player"):
                    ret_app["had_first_time_with_player"] = cur_prof["had_first_time_with_player"]

            _w_seed_upd = db.get_session_world_seed(session_id, session=sess) if session_id else 0
            _ensure_info_intrinsic_profile(
                cur_info,
                npc_id=final_npc_id,
                name=final_name,
                race=cur_race,
                traits=clean_traits,
                world_seed=_w_seed_upd,
                scenario=scen,
            )
            _cur_info_json = json.dumps(cur_info)
            _clean_traits_json = json.dumps(clean_traits)
            _clean_prefs_json = json.dumps(clean_prefs)
            _cur_app_json = json.dumps(cur_app)
            _cur_mem_json = json.dumps(cur_memories)
            _cur_rec_mem_json = json.dumps(cur_recent_memories)
            _cur_prof_json = json.dumps(cur_prof)
            _contacts_unchanged = (
                existing_dict.get("name") == final_name
                and existing_dict.get("basic_info_json") == _cur_info_json
                and existing_dict.get("relationship_score") == current_score
                and existing_track == cur_track
                and existing_dict.get("unlocked_traits_json") == _clean_traits_json
                and existing_dict.get("preferences_json") == _clean_prefs_json
                and existing_dict.get("race") == cur_race
                and existing_dict.get("gender") == cur_gender
                and existing_dict.get("appearance_json") == _cur_app_json
                and existing_dict.get("intimate_memories_json") == _cur_mem_json
                and existing_dict.get("rel_history_json") == _cur_rec_mem_json
                and existing_dict.get("emotional_tone") == cur_emotional_tone
                and existing_dict.get("open_thread") == cur_open_thread
                and existing_dict.get("intimate_profile_json") == _cur_prof_json
                and existing_dict.get("household_role") == cur_hh_role
            )
            if not _contacts_unchanged:
                conn.execute(
                    """UPDATE contacts SET name=?, basic_info_json=?, relationship_score=?,
                                           track=?, unlocked_traits_json=?, preferences_json=?, race=?, gender=?, appearance_json=?, intimate_memories_json=?, rel_history_json=?,
                                           emotional_tone=?, open_thread=?, intimate_profile_json=?, household_role=?, updated_at=?
                        WHERE id=?""",
                    (final_name, _cur_info_json, current_score, cur_track, _clean_traits_json, _clean_prefs_json, cur_race, cur_gender, _cur_app_json, _cur_mem_json, _cur_rec_mem_json, cur_emotional_tone, cur_open_thread, _cur_prof_json, cur_hh_role, now, existing["id"])
                )
                if session_id and (cur_track == "romantic" or (cur_track == "platonic" and existing_track == "romantic")):
                    _sync_contact_track_to_social_graph(
                        conn, session_id, final_npc_id, final_name, cur_track,
                        score=current_score, gender=cur_gender, character_id=character_id,
                    )
            return {
                "id": existing["id"],
                "session_id": session_id,
                "character_id": character_id,
                "npc_id": final_npc_id,
                "name": final_name,
                "basic_info": cur_info,
                "relationship_score": current_score,
                "track": cur_track,
                "unlocked_traits": clean_traits,
                "preferences": clean_prefs,
                "race": cur_race,
                "gender": cur_gender,
                "appearance": ret_app,
                "intimate_memories": cur_memories,
                "recent_memories": cur_recent_memories,
                "rel_history": cur_recent_memories,
                "intimate_profile": cur_prof,
                "emotional_tone": cur_emotional_tone,
                "open_thread": cur_open_thread,
                "household_id": cur_hh_id,
                "household_role": cur_hh_role,
                "updated_at": existing_dict.get("updated_at") or now if _contacts_unchanged else now
            }
        else:
            final_npc_id = str(npc_id or name.lower().replace(" ", "_")).strip()
            initial_score = relationships.clamp_score(delta_score)
            info = _merge_basic_info_safely({}, basic_info)
            if race and not _is_empty_info_val(race):
                info["race"] = race
            info = _enrich_contact_basic_info(
                conn, session_id, name, info,
                scenario=scen, narrative_text=narrative_text
            )
            canonical_gender = info.pop("_canonical_gender", "")
            canonical_race = info.pop("_canonical_race", "")
            from mechanics.characters.races import extract_race_from_text, normalize_race
            inferred_race = canonical_race or race or info.get("race") or extract_race_from_text(narrative_text, scen_key=scen, name=name)
            
            if inferred_race and str(inferred_race).strip().lower() not in ("", "unknown"):
                cur_race = normalize_race(inferred_race, scen_key=scen, seed=name)
            else:
                fallback_race = normalize_race("", scen_key=scen, seed=name)
                cur_race = fallback_race if fallback_race != "human" else ""
            if cur_race:
                info["race"] = cur_race
            cur_gender = canonical_gender or info.get("gender") or gender or ""
            if cur_gender:
                info["gender"] = cur_gender
            clean_traits, clean_prefs = persona.split_traits_and_preferences(
                new_traits or [],
                new_preferences or [],
                role=info.get("role", ""),
                race=cur_race,
                seed_str=f"{name}_{info.get('description', '')}",
                gender=str(cur_gender),
            )
            resolved_age_group = _resolve_contact_age_group(
                info,
                role=str(info.get("role") or ""),
                race=cur_race,
                raw_race=str(inferred_race or race or ""),
                scen_key=scen,
            )
            if resolved_age_group:
                info["age_group"] = resolved_age_group
            is_child_contact = _is_child_contact_age(resolved_age_group)
            cur_track = track if (track and str(track).strip()) else "platonic"
            if is_child_contact or (str(cur_race or "").strip().lower() in ("kitsune:myobu_fox", "ghoul:canid") and str(cur_track).strip().lower() == "romantic"):
                cur_track = "platonic"
            app_dict = dict(appearance) if isinstance(appearance, dict) else {}
            cur_memories = []
            cur_recent_memories = []
            if isinstance(app_dict.get("intimate_memories"), list):
                for m in app_dict["intimate_memories"]:
                    m_str = str(m).strip() if m else ""
                    if m_str and m_str not in cur_memories:
                        cur_memories.append(m_str)
            if isinstance(app_dict.get("recent_memories"), list):
                for rm in app_dict["recent_memories"]:
                    rm_str = str(rm).strip() if rm else ""
                    if rm_str and rm_str not in cur_recent_memories:
                        cur_recent_memories.append(rm_str)

            from mechanics.intimacy import is_romantic_milestone_str
            for m in cur_memories:
                m_str = str(m).strip() if m else ""
                if not m_str or m_str.startswith("Past History:") or is_romantic_milestone_str(m_str):
                    continue
                if m_str not in cur_recent_memories:
                    cur_recent_memories.append(m_str)

            pending_past_history_str = None
            if new_memory and isinstance(new_memory, str) and new_memory.strip():
                m_str = new_memory.strip()
                if m_str.startswith("Past History:") or is_romantic_milestone_str(m_str):
                    if m_str not in cur_memories:
                        cur_memories.append(m_str)
                        if len(cur_memories) > 100:
                            cur_memories = cur_memories[-100:]
                    if m_str.startswith("Past History:"):
                        pending_past_history_str = m_str
                else:
                    if m_str not in cur_recent_memories:
                        cur_recent_memories.append(m_str)
                        if len(cur_recent_memories) > 50:
                            cur_recent_memories = cur_recent_memories[-50:]

            if new_general_memory and isinstance(new_general_memory, str) and new_general_memory.strip():
                gm_str = new_general_memory.strip()
                if gm_str not in cur_recent_memories:
                    cur_recent_memories.append(gm_str)
                    if len(cur_recent_memories) > 50:
                        cur_recent_memories = cur_recent_memories[-50:]

            if is_child_contact:
                cur_memories = []
                pending_past_history_str = None

            from mechanics.intimacy.appearance import extract_appearance_from_text
            extracted_app = extract_appearance_from_text(f"{info.get('description', '')} {narrative_text}", name=name)
            if extracted_app:
                app_dict = intimacy.merge_appearance_safely(app_dict, extracted_app)
            if is_child_contact:
                app_dict = intimacy.normalize_appearance(
                    app_dict,
                    gender=cur_gender,
                    race=cur_race or "human",
                    desc=f"{name} ({info.get('role', '')})",
                    scen_key=scen,
                    age_group="child",
                )
                app_dict.pop("intimate_memories", None)
                app_dict["recent_memories"] = list(cur_recent_memories)
                app_dict["rel_history"] = list(cur_recent_memories)
            else:
                app_dict["intimate_memories"] = list(cur_memories)
                app_dict["recent_memories"] = list(cur_recent_memories)
                app_dict["rel_history"] = list(cur_recent_memories)
                app_dict = intimacy.enforce_intimacy_safeguard_invariants(app_dict)
            if not cur_gender:
                try:
                    cur_gender = persona.infer_contact_gender({"name": name, "basic_info": info, "appearance": app_dict}) or ""
                except Exception:
                    pass

            cur_open_thread = open_thread or ""
            cur_emotional_tone = emotional_tone or ""
            cur_hh_role = str(household_role or "child").strip().lower()

            if is_child_contact:
                prof_dict = {}
                for k in ("intercourse_experience", "oral_experience", "manual_experience", "anal_experience",
                          "past_intimate_history", "past_intimate_entries", "openness", "intimate_preferences"):
                    app_dict.pop(k, None)
            else:
                prof_dict = dict(intimate_profile or {})
                _intimate_keys = (
                    "sensitive_spots", "turn_ons", "turn_offs", "fetishes", "desires_and_kinks",
                    "act_likes", "act_dislikes", "intimate_preferences", "intimate_demeanor", "intimate_dynamic", "erotic_openness",
                    "undergarments", "bra", "underwear", "predetermined_intercourse", "had_first_time_with_player"
                )
                for k in _intimate_keys:
                    if k in app_dict and k not in prof_dict:
                        prof_dict[k] = app_dict[k]
                    elif k == "had_first_time_with_player" and app_dict.get(k):
                        prof_dict[k] = app_dict[k]
                    app_dict.pop(k, None)
                if app_dict.get("openness") not in (None, "") and not prof_dict.get("erotic_openness"):
                    prof_dict["erotic_openness"] = app_dict["openness"]
                app_dict.pop("openness", None)

                if "tracks" not in prof_dict or not isinstance(prof_dict["tracks"], dict):
                    prof_dict["tracks"] = {}

                in_intercourse = app_dict.get("intercourse_experience") or (intimate_profile.get("tracks", {}).get("intercourse") if intimate_profile and isinstance(intimate_profile, dict) else None)
                if in_intercourse and in_intercourse not in ("", "unknown"):
                    prof_dict["tracks"]["intercourse"] = merge_intercourse_states(prof_dict["tracks"].get("intercourse", "virgin"), in_intercourse)

                in_oral = app_dict.get("oral_experience") or (intimate_profile.get("tracks", {}).get("oral") if intimate_profile and isinstance(intimate_profile, dict) else None)
                if in_oral and in_oral not in ("", "unknown"):
                    prof_dict["tracks"]["oral"] = merge_oral_states(prof_dict["tracks"].get("oral", "inexperienced"), in_oral)

                in_manual = app_dict.get("manual_experience") or (intimate_profile.get("tracks", {}).get("manual") if intimate_profile and isinstance(intimate_profile, dict) else None)
                if in_manual and in_manual not in ("", "unknown"):
                    prof_dict["tracks"]["manual"] = merge_manual_states(prof_dict["tracks"].get("manual", "inexperienced"), in_manual)

                in_anal = app_dict.get("anal_experience") or (intimate_profile.get("tracks", {}).get("anal") if intimate_profile and isinstance(intimate_profile, dict) else None)
                if in_anal and in_anal not in ("", "unknown"):
                    merged_a = merge_anal_states(prof_dict["tracks"].get("anal", "inexperienced"), in_anal)
                    if normalize_gender(cur_gender) == "female" and merged_a in ("has_done_anal", "has_done_and_received_anal"):
                        merged_a = "has_received_anal"
                    prof_dict["tracks"]["anal"] = merged_a

                prof_dict["tracks"].setdefault("intercourse", "virgin")
                prof_dict["tracks"].setdefault("oral", "inexperienced")
                prof_dict["tracks"].setdefault("manual", "inexperienced")
                prof_dict["tracks"].setdefault("anal", "inexperienced")

                # Pop experience tracks from app_dict so appearance_json stays purely physical
                for k in ("intercourse_experience", "oral_experience", "manual_experience", "anal_experience",
                          "past_intimate_history", "past_intimate_entries"):
                    app_dict.pop(k, None)

            _w_seed_ins = db.get_session_world_seed(session_id, session=sess) if session_id else 0
            _ensure_info_intrinsic_profile(
                info,
                npc_id=final_npc_id,
                name=name,
                race=cur_race,
                traits=clean_traits,
                world_seed=_w_seed_ins,
                scenario=scen,
            )
            cursor = conn.execute(
                """INSERT INTO contacts (session_id, character_id, npc_id, name, basic_info_json,
                                          relationship_score, track, unlocked_traits_json, preferences_json, race, gender, appearance_json, intimate_memories_json, rel_history_json, emotional_tone, open_thread, intimate_profile_json, household_role, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (session_id, character_id, final_npc_id, name, json.dumps(info), initial_score,
                 cur_track, json.dumps(clean_traits), json.dumps(clean_prefs), cur_race, cur_gender, json.dumps(app_dict), json.dumps(cur_memories), json.dumps(cur_recent_memories), cur_emotional_tone, cur_open_thread, json.dumps(prof_dict), cur_hh_role, now, now)
            )
            new_row_id = cursor.lastrowid
            if session_id and cur_track == "romantic":
                _sync_contact_track_to_social_graph(
                    conn, session_id, final_npc_id, name, cur_track,
                    score=initial_score, gender=cur_gender, character_id=character_id,
                )

            if is_child_contact:
                ret_app = dict(app_dict)
            else:
                if pending_past_history_str:
                    try:
                        from mechanics.intimacy.ledger import parse_past_history_entry_to_events, record_intimate_event
                        for pev in parse_past_history_entry_to_events(pending_past_history_str, char_gender=cur_gender):
                            record_intimate_event(
                                session_id=session_id,
                                character_id=final_npc_id,
                                partner_name=pev.get("partner_name", "Past Partner"),
                                act_type=pev.get("act_type", "intercourse"),
                                direction=pev.get("direction", "mutual"),
                                partner_id=None,
                                partner_role=pev.get("partner_role", "Former Classmate"),
                                turn_number=0,
                                event_origin="past_history",
                                is_physical=bool(pev.get("is_physical", True)),
                                count=pev.get("count", 1),
                                climax_count=0,
                                is_secret_affair=bool(pev.get("is_secret_affair", False)),
                                narrative_summary=pending_past_history_str,
                                character_gender=cur_gender,
                                conn=conn
                            )
                    except Exception:
                        pass

                # Deterministically seed named backstory partners once if non-baseline tracks exist with empty past_history
                existing_evs = get_intimate_events(session_id, final_npc_id, origin="past_history", conn=conn)
                has_non_baseline = any(
                    prof_dict["tracks"].get(act) not in ("virgin", "inexperienced", "unknown", "", None)
                    for act in ("intercourse", "oral", "manual", "anal")
                )
                if has_non_baseline and not existing_evs and not prof_dict.get("had_first_time_with_player"):
                    from mechanics.intimacy.generation import (
                        generate_past_intimate_history,
                        persist_generated_past_history,
                        resolve_non_player_existing_partner,
                    )
                    _has_ep_ins, _ep_name_ins, _ep_role_ins = resolve_non_player_existing_partner(
                        {},
                        basic_info=info if isinstance(info, dict) else {},
                        npc_id=final_npc_id,
                    )
                    h_seed = int(hashlib.md5(f"{name}_{cur_race or 'human'}_{session_id}".encode("utf-8")).hexdigest(), 16)
                    past_hist = generate_past_intimate_history(
                        hash_val=h_seed,
                        race=cur_race or "human",
                        gender=cur_gender or "female",
                        scenario=scen,
                        openness=str(prof_dict.get("erotic_openness") or prof_dict.get("openness") or "moderate"),
                        intercourse=prof_dict["tracks"].get("intercourse", "virgin"),
                        oral=prof_dict["tracks"].get("oral", "inexperienced"),
                        manual=prof_dict["tracks"].get("manual", "inexperienced"),
                        anal=prof_dict["tracks"].get("anal", "inexperienced"),
                        has_existing_partner=_has_ep_ins,
                        existing_partner_name=_ep_name_ins,
                        existing_partner_role=_ep_role_ins,
                    )
                    if past_hist:
                        persist_generated_past_history(
                            session_id=session_id,
                            character_id=final_npc_id,
                            history_dict=past_hist,
                            character_gender=cur_gender,
                            conn=conn
                        )
                        for ph_entry in (past_hist.get("entries") or []):
                            if ph_entry and ph_entry not in cur_memories:
                                cur_memories.append(ph_entry)

                # Deterministically synchronize from intimate_events ledger
                char_events = get_intimate_events(session_id, final_npc_id, physical_only=True, conn=conn)
                if char_events:
                    ledger_tracks = compute_intimate_tracks_from_ledger(char_events)
                    prof_dict["tracks"]["intercourse"] = merge_intercourse_states(
                        prof_dict["tracks"].get("intercourse", "virgin"),
                        ledger_tracks.get("intercourse", "virgin"),
                    )
                    prof_dict["tracks"]["oral"] = merge_oral_states(
                        prof_dict["tracks"].get("oral", "inexperienced"),
                        ledger_tracks.get("oral", "inexperienced"),
                    )
                    prof_dict["tracks"]["manual"] = merge_manual_states(
                        prof_dict["tracks"].get("manual", "inexperienced"),
                        ledger_tracks.get("manual", "inexperienced"),
                    )
                    merged_ledger_anal = merge_anal_states(
                        prof_dict["tracks"].get("anal", "inexperienced"),
                        ledger_tracks.get("anal", "inexperienced"),
                    )
                    if normalize_gender(cur_gender) == "female" and merged_ledger_anal in ("has_done_anal", "has_done_and_received_anal"):
                        merged_ledger_anal = "has_received_anal"
                    prof_dict["tracks"]["anal"] = merged_ledger_anal
                    app_dict["intimate_memories"] = list(cur_memories)
                    conn.execute(
                        "UPDATE contacts SET appearance_json=?, intimate_memories_json=?, intimate_profile_json=? WHERE id=?",
                        (json.dumps(app_dict), json.dumps(cur_memories), json.dumps(prof_dict), new_row_id)
                    )

                # Build backward-compatible appearance dictionary for return
                ret_app = dict(app_dict)
                ret_app["intercourse_experience"] = prof_dict["tracks"]["intercourse"]
                ret_app["oral_experience"] = prof_dict["tracks"]["oral"]
                ret_app["manual_experience"] = prof_dict["tracks"]["manual"]
                ret_app["anal_experience"] = prof_dict["tracks"]["anal"]
                ret_app["predetermined_intercourse"] = prof_dict.get("predetermined_intercourse") or prof_dict["tracks"]["intercourse"]
                disc = prof_dict.get("disclosure_flags", {})
                for dfk, dfv in disc.items():
                    ret_app[dfk] = dfv
                for dfk in ("intimate_revealed", "intercourse_revealed", "oral_revealed", "manual_revealed", "anal_revealed"):
                    if prof_dict.get(dfk):
                        ret_app[dfk] = prof_dict[dfk]
                if prof_dict.get("had_first_time_with_player"):
                    ret_app["had_first_time_with_player"] = prof_dict["had_first_time_with_player"]

            return {
                "id": new_row_id,
                "session_id": session_id,
                "character_id": character_id,
                "npc_id": final_npc_id,
                "name": name,
                "basic_info": info,
                "relationship_score": initial_score,
                "track": cur_track,
                "unlocked_traits": clean_traits,
                "preferences": clean_prefs,
                "race": cur_race,
                "gender": cur_gender,
                "appearance": ret_app,
                "intimate_memories": cur_memories,
                "recent_memories": cur_recent_memories,
                "rel_history": cur_recent_memories,
                "intimate_profile": prof_dict,
                "emotional_tone": cur_emotional_tone,
                "open_thread": cur_open_thread,
                "household_id": None,
                "household_role": cur_hh_role,
                "created_at": now,
                "updated_at": now
            }

def ensure_scene_npcs_in_contacts(session_id: int, character_id: int = 0):
    """Ensure all non-hostile present scene NPCs are registered as contacts in this session."""
    if is_in_readonly_uow() or is_in_rollback_savepoint():
        return
    ensuring_set = _get_ensuring_scene_set()
    if session_id in ensuring_set:
        return
    cache_key = ("scene_npcs_ensured", int(session_id or 0), int(character_id or 0))
    if session_id:
        hit, _ = uow_cache_get(cache_key)
        if hit:
            return
    ensuring_set.add(session_id)
    completed = False
    try:
        sess = db.get_session_meta(session_id)
        if not sess:
            completed = True
            return
        current_npcs = sess.get("current_npcs") or []
        if not current_npcs:
            completed = True
            return

        scen_key = sess.get("scenario", "fantasy")
        from content import scenario_data
        if not (scenario_data.is_mechanic_enabled(scen_key, "contact_list") or scenario_data.is_mechanic_enabled(scen_key, "relationship_meter")):
            completed = True
            return

        import game_engine
        present_lower_names = {
            game_engine._get_npc_name(npc).lower()
            for npc in current_npcs
            if game_engine._get_npc_name(npc)
        }
        with get_conn() as conn:
            slim_key = ("contacts_slim", int(session_id))
            hit_slim, cached_slim = uow_cache_get(slim_key, conn=conn)
            if hit_slim and isinstance(cached_slim, list):
                existing_rows = cached_slim
            else:
                hit_full_c, cached_full_c = uow_cache_get(("contacts_complete_list", int(session_id), 0), conn=conn)
                hit_c_list, cached_c_list = (
                    uow_cache_get(("contacts", int(session_id), 0, True), conn=conn)
                    if hit_full_c
                    else (False, None)
                )
                if hit_c_list and isinstance(cached_c_list, list):
                    existing_rows = [
                        {
                            "id": c.get("id"),
                            "npc_id": c.get("npc_id"),
                            "name": c.get("name"),
                            "basic_info_dict": c.get("basic_info") if isinstance(c.get("basic_info"), dict) else {},
                        }
                        for c in cached_c_list
                        if isinstance(c, dict)
                    ]
                    uow_cache_set(slim_key, existing_rows, conn=conn, copy_value=True)
                else:
                    raw_existing = conn.execute(
                        "SELECT id, npc_id, name, basic_info_json FROM contacts WHERE session_id=?",
                        (session_id,),
                    ).fetchall()
                    existing_rows = []
                    for rr in raw_existing:
                        try:
                            b_parsed = json.loads(rr["basic_info_json"] or "{}")
                        except Exception:
                            b_parsed = {}
                        existing_rows.append({
                            "id": rr["id"],
                            "npc_id": rr["npc_id"],
                            "name": rr["name"],
                            "basic_info_dict": b_parsed if isinstance(b_parsed, dict) else {},
                        })
                    uow_cache_set(slim_key, existing_rows, conn=conn, copy_value=True)
            existing_names = {str(r["name"]).strip().lower() for r in existing_rows if r["name"]}
            existing_ids = {str(r["npc_id"]).strip().lower() for r in existing_rows if r["npc_id"]}
            for r in existing_rows:
                r_name = str(r["name"] or "").strip().lower()
                r_id = str(r["npc_id"] or "").strip().lower()
                if r_name in present_lower_names or r_id in present_lower_names:
                    try:
                        b_existing = dict(r.get("basic_info_dict") or {})
                        if not b_existing.get("met_in_person") or b_existing.get("offscreen_ripple_only"):
                            b_existing["met_in_person"] = True
                            b_existing.pop("offscreen_ripple_only", None)
                            conn.execute(
                                "UPDATE contacts SET basic_info_json=? WHERE id=?",
                                (json.dumps(b_existing), r["id"]),
                            )
                    except Exception:
                        pass

        unadded = []
        for npc in current_npcs:
            n_name = game_engine._get_npc_name(npc)
            if n_name and (n_name.lower() not in existing_names and n_name.lower() not in existing_ids):
                unadded.append(npc)

        if not unadded:
            completed = True
            return

        enemies = sess.get("nearby_enemies", [])
        enemy_names = {game_engine._get_npc_name(e).lower() for e in enemies if e}

        party_char_names = set()
        if character_id:
            c = db.get_character_by_id(character_id) or db.get_character(character_id)
            if c and c.get("name"):
                party_char_names.add(str(c["name"]).strip().lower())
        host_uid = sess.get("host_user_id")
        if host_uid:
            tc = db.get_character(host_uid)
            if tc and tc.get("name"):
                party_char_names.add(str(tc["name"]).strip().lower())

        for npc in unadded:
            n_name = game_engine._get_npc_name(npc)
            if not n_name or n_name.lower() in enemy_names or n_name.lower() in party_char_names:
                continue

            # A1: If an NPC parent from an existing household appears in-scene, promote them to a Contact
            try:
                import mechanics.characters.genealogy as genealogy
                genealogy.maybe_promote_scene_parent(session_id, n_name)
            except Exception:
                pass
        completed = True
    finally:
        ensuring_set.discard(session_id)
        if completed and session_id:
            uow_cache_set(cache_key, True)

def _apply_contact_household_residence(session_id: int, d: dict, hh: dict, scen_key: str) -> None:
    rel = d.get("relations") if isinstance(d.get("relations"), dict) else {}
    if rel.get("cohabiting_family") is False and rel.get("residence_location"):
        return
    try:
        from mechanics.world.locations.realty_catalog import is_anomalous_realty_scenario
        if is_anomalous_realty_scenario(scen_key):
            from mechanics.world.locations.residences import (
                is_adult_special_agent_contact,
                resolve_agent_residence_blueprint,
            )
            if is_adult_special_agent_contact(d):
                bp = resolve_agent_residence_blueprint(int(session_id or 0), d, scen_key=scen_key)
                if bp.get("residence_display"):
                    rel["residence_location"] = bp["residence_display"]
                    rel["residence_node_id"] = bp.get("bedroom_node_id", "")
                    rel["cohabiting_family"] = False
                    d["relations"] = rel
                    return
    except Exception:
        pass
    if hh.get("residence_location"):
        rel["residence_location"] = hh["residence_location"]
        d["relations"] = rel

def _load_contact_enrichment_bundle(
    conn: sqlite3.Connection,
    session_id: int,
) -> tuple[str, str, dict[str, Any]]:
    """Preloads scenario, narrative, school_directory, factions, and lorebook once per UoW for contact enrichment."""
    if session_id:
        hit, cached = uow_cache_get(("contact_enrichment_bundle", int(session_id)), conn=conn)
        if hit:
            return uow_fast_copy(cached)
    scen_key = "fantasy"
    scene_narrative = ""
    world_seed_val = int(session_id or 0)
    anomalous_roster_by_key: dict[str, dict] = {}
    try:
        hit_cm, cached_cm = uow_cache_get(("session_contact_enrich_meta", int(session_id)), conn=conn)
        extra_raw_val = None
        if hit_cm and isinstance(cached_cm, tuple) and len(cached_cm) == 4:
            scen_val, narr_val, extra_raw_val, ws_val = cached_cm
            scen_key = scen_val or "fantasy"
            scene_narrative = narr_val or ""
            world_seed_val = int(ws_val if ws_val is not None else (session_id or 0))
        elif hit_cm and isinstance(cached_cm, tuple) and len(cached_cm) == 3:
            scen_val, narr_val, extra_raw_val = cached_cm
            scen_key = scen_val or "fantasy"
            scene_narrative = narr_val or ""
        else:
            s_row = conn.execute(
                "SELECT scenario, narrative, extra_json, world_seed FROM sessions WHERE id=?",
                (session_id,),
            ).fetchone()
            if s_row:
                scen_key = s_row["scenario"] or "fantasy"
                scene_narrative = s_row["narrative"] or ""
                extra_raw_val = s_row["extra_json"]
                raw_ws = s_row["world_seed"] if "world_seed" in s_row.keys() else None
                world_seed_val = int(raw_ws) if raw_ws is not None else int(session_id or 0)
                if session_id:
                    uow_cache_set(
                        ("session_contact_enrich_meta", int(session_id)),
                        (scen_key, scene_narrative, extra_raw_val or "{}", world_seed_val),
                        conn=conn,
                    )
        if extra_raw_val:
            try:
                extra_data = json.loads(extra_raw_val) or {}
            except Exception:
                extra_data = {}
            raw_ar = (
                extra_data.get("anomalous_agent_roster")
                if isinstance(extra_data, dict)
                else None
            )
            if isinstance(raw_ar, list):
                for ar in raw_ar:
                    if not isinstance(ar, dict):
                        continue
                    ar_name = str(ar.get("name") or "").strip().lower()
                    ar_nid = str(ar.get("npc_id") or "").strip().lower()
                    if ar_name and ar_name not in anomalous_roster_by_key:
                        anomalous_roster_by_key[ar_name] = ar
                    if ar_nid and ar_nid not in anomalous_roster_by_key:
                        anomalous_roster_by_key[ar_nid] = ar
    except Exception:
        pass

    school_rows_cache: list[dict[str, Any]] = []
    school_by_name: dict[str, dict[str, Any]] = {}
    school_by_id: dict[str, dict[str, Any]] = {}
    factions_cache: list[tuple[str, list]] = []
    faction_names_cache: list[str] = []
    lorebook_by_name: dict[str, dict[str, Any]] = {}
    try:
        from .rosters_snapshots import get_school_roster
        school_rows_cache = [dict(sr) for sr in (get_school_roster(session_id) or [])]
        for sr in school_rows_cache:
            s_name = str(sr.get("name") or "").strip().lower()
            s_nid = str(sr.get("npc_id") or "").strip().lower()
            if s_name and s_name not in school_by_name:
                school_by_name[s_name] = sr
            if s_nid and s_nid not in school_by_id:
                school_by_id[s_nid] = sr
    except Exception:
        school_rows_cache = []
    try:
        for fac in (get_factions(session_id) or []):
            fac_name = str(fac.get("name") or "").strip()
            if fac_name:
                faction_names_cache.append(fac_name)
            parsed_roster = fac.get("leadership_roster")
            if parsed_roster is None:
                try:
                    parsed_roster = json.loads(fac.get("leadership_roster_json") or "[]")
                except Exception:
                    parsed_roster = []
            if not isinstance(parsed_roster, list):
                parsed_roster = []
            factions_cache.append((fac_name, parsed_roster))
    except Exception:
        factions_cache = []
        faction_names_cache = []
    try:
        from ..world.world_repo import _load_raw_lorebook
        for lbr in (_load_raw_lorebook(session_id, conn=conn) or []):
            if str(lbr.get("entity_type") or "").strip().lower() not in ("person", "npc", "character"):
                continue
            lb_name = str(lbr.get("name") or "").strip().lower()
            if lb_name and lb_name not in lorebook_by_name:
                lorebook_by_name[lb_name] = {
                    "id": lbr.get("id"),
                    "name": lbr.get("name"),
                    "description": lbr.get("description"),
                    "faction": lbr.get("faction"),
                    "motivation": lbr.get("motivation"),
                    "mannerisms": lbr.get("mannerisms"),
                    "race": lbr.get("race"),
                }
    except Exception:
        lorebook_by_name = {}

    enrichment_ctx: dict[str, Any] = {
        "school_rows": school_rows_cache,
        "school_by_name": school_by_name,
        "school_by_id": school_by_id,
        "anomalous_roster_by_key": anomalous_roster_by_key,
        "factions": factions_cache,
        "faction_names": faction_names_cache,
        "lorebook_by_name": lorebook_by_name,
        "world_seed": world_seed_val,
        "narrative_loaded": True,
    }
    bundle = (scen_key, scene_narrative, enrichment_ctx)
    if session_id:
        uow_cache_set(("contact_enrichment_bundle", int(session_id)), bundle, conn=conn, copy_value=True)
    return bundle


def get_contacts(session_id: int, character_id: int = 0, resolve_relations: bool = True, ensure_scene: bool = True) -> list[dict]:
    import mechanics.characters.persona as persona
    import mechanics.intimacy as intimacy
    from content import namegen

    # Guard against recursive relation / scene-contact resolution
    if session_id in _get_resolving_contacts_set() or session_id in _get_ensuring_scene_set():
        resolve_relations = False
        ensure_scene = False

    if ensure_scene:
        ensure_scene_npcs_in_contacts(session_id, character_id)

    cache_key = ("contacts", int(session_id or 0), int(character_id or 0), bool(resolve_relations))
    if session_id:
        hit, cached = uow_cache_get(cache_key)
        if hit:
            return uow_fast_copy(cached)
        if not resolve_relations:
            hit_rel, cached_rel = uow_cache_get(("contacts", int(session_id or 0), int(character_id or 0), True))
            if hit_rel:
                return uow_fast_copy(cached_rel)
            hit_rb, cached_rb = uow_cache_get(("contacts", int(session_id or 0), int(character_id or 0), "rb"))
            if hit_rb:
                return uow_fast_copy(cached_rb)
        elif is_in_rollback_savepoint():
            hit_rb, cached_rb = uow_cache_get(("contacts", int(session_id or 0), int(character_id or 0), "rb"))
            if hit_rb:
                return uow_fast_copy(cached_rb)
        if character_id:
            hit_comp, _ = uow_cache_get(("contacts_complete_list", int(session_id), 0))
            if hit_comp:
                hit_all_rel, cached_all_rel = uow_cache_get(("contacts", int(session_id), 0, True))
                if hit_all_rel:
                    filtered = [
                        c for c in cached_all_rel
                        if int(c.get("character_id") or 0) in (0, int(character_id))
                    ]
                    return uow_fast_copy(filtered)
            if not resolve_relations:
                hit_all_f, cached_all_f = uow_cache_get(("contacts", int(session_id), 0, False))
                if hit_all_f:
                    filtered = [
                        c for c in cached_all_f
                        if int(c.get("character_id") or 0) in (0, int(character_id))
                    ]
                    return uow_fast_copy(filtered)
                hit_all_rb, cached_all_rb = uow_cache_get(("contacts", int(session_id), 0, "rb"))
                if hit_all_rb:
                    filtered = [
                        c for c in cached_all_rb
                        if int(c.get("character_id") or 0) in (0, int(character_id))
                    ]
                    return uow_fast_copy(filtered)

    with get_conn() as conn:
        if character_id:
            rows = conn.execute(
                "SELECT * FROM contacts WHERE session_id=? AND (character_id=? OR character_id=0) ORDER BY relationship_score DESC, updated_at DESC",
                (session_id, character_id)).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM contacts WHERE session_id=? ORDER BY relationship_score DESC, updated_at DESC",
                (session_id,)).fetchall()

        if rows:
            scen_key, scene_narrative, enrichment_ctx = _load_contact_enrichment_bundle(conn, session_id)
        else:
            scen_key = "fantasy"
            scene_narrative = ""
            enrichment_ctx = {
                "school_rows": [],
                "school_by_name": {},
                "school_by_id": {},
                "anomalous_roster_by_key": {},
                "factions": [],
                "faction_names": [],
                "lorebook_by_name": {},
                "narrative_loaded": True,
            }

        # Batch-load all intimate_events and households for this session (sharing session_intimate_events_bundle with ledger)
        events_by_char: dict[str, list[dict]] = {}
        try:
            hit_ce, cached_ce = uow_cache_get(("contacts_intimate_events_by_char", int(session_id)), conn=conn)
            if hit_ce and isinstance(cached_ce, dict):
                events_by_char = cached_ce
            else:
                hit_lb, lb_bundle = uow_cache_get(("session_intimate_events_bundle", int(session_id)), conn=conn)
                if hit_lb and isinstance(lb_bundle, tuple) and len(lb_bundle) == 3:
                    _, _, raw_ev_map = lb_bundle
                    indexed_evs: dict[int, dict[str, Any]] = {}
                    for ev_list in raw_ev_map.values():
                        for ev_idx, raw_ed in ev_list:
                            if ev_idx not in indexed_evs:
                                indexed_evs[ev_idx] = raw_ed
                    for ev_idx in sorted(indexed_evs):
                        ed = dict(indexed_evs[ev_idx])
                        ed["is_physical"] = bool(ed.get("is_physical", 1))
                        ed["is_secret_affair"] = bool(ed.get("is_secret_affair", 0))
                        ck = str(ed.get("character_id") or "").strip().lower()
                        if ck:
                            events_by_char.setdefault(ck, []).append(ed)
                else:
                    hit_re, raw_ev_list = uow_cache_get(("raw_session_intimate_events", int(session_id)), conn=conn)
                    if not (hit_re and isinstance(raw_ev_list, list)):
                        ev_rows = conn.execute(
                            "SELECT * FROM intimate_events WHERE session_id = ? ORDER BY turn_number ASC, id ASC",
                            (session_id,),
                        ).fetchall()
                        raw_ev_list = [dict(er) for er in ev_rows]
                        if session_id:
                            uow_cache_set(("raw_session_intimate_events", int(session_id)), raw_ev_list, conn=conn)
                    raw_ev_by_char: dict[str, list[tuple[int, dict[str, Any]]]] = {}
                    for ev_idx, raw_ed in enumerate(raw_ev_list):
                        raw_ck = str(raw_ed.get("character_id") or "")
                        raw_ev_by_char.setdefault(raw_ck, []).append((ev_idx, raw_ed))
                        ed = dict(raw_ed)
                        ed["is_physical"] = bool(ed.get("is_physical", 1))
                        ed["is_secret_affair"] = bool(ed.get("is_secret_affair", 0))
                        ck = raw_ck.strip().lower()
                        if ck:
                            events_by_char.setdefault(ck, []).append(ed)
                    if not character_id and session_id:
                        aliases_by_exact: dict[str, set[str]] = {}
                        aliases_by_name_low: dict[str, set[str]] = {}
                        for cr in rows:
                            aset: set[str] = set()
                            c_id_s = str(cr["id"]) if cr["id"] else ""
                            c_nid_s = str(cr["npc_id"] or "")
                            c_nm_low = str(cr["name"] or "").lower()
                            if c_id_s:
                                aset.add(c_id_s)
                            if c_nid_s:
                                aset.add(c_nid_s)
                            if not aset:
                                continue
                            if c_id_s:
                                aliases_by_exact.setdefault(c_id_s, set()).update(aset)
                            if c_nid_s:
                                aliases_by_exact.setdefault(c_nid_s, set()).update(aset)
                            if c_nm_low:
                                aliases_by_name_low.setdefault(c_nm_low, set()).update(aset)
                        uow_cache_set(
                            ("session_intimate_events_bundle", int(session_id)),
                            (aliases_by_exact, aliases_by_name_low, raw_ev_by_char),
                            conn=conn,
                        )
                if session_id:
                    uow_cache_set(
                        ("contacts_intimate_events_by_char", int(session_id)),
                        events_by_char,
                        conn=conn,
                        copy_value=True,
                    )
        except Exception:
            events_by_char = {}

        households_by_id: dict[int, dict] = {}
        if resolve_relations:
            hit_hh, cached_hh = uow_cache_get(("session_households_by_id", int(session_id)), conn=conn)
            if hit_hh and isinstance(cached_hh, dict):
                households_by_id = {hk: uow_fast_copy(hv) for hk, hv in cached_hh.items()}
            else:
                try:
                    hh_rows = conn.execute("SELECT * FROM households WHERE session_id = ?", (session_id,)).fetchall()
                    hh_snap: dict[int, dict] = {}
                    for hr in hh_rows:
                        parsed_hh = _parse_household_row(hr)
                        hh_pk = int(parsed_hh["id"])
                        households_by_id[hh_pk] = parsed_hh
                        hh_copy = uow_fast_copy(parsed_hh)
                        hh_snap[hh_pk] = hh_copy
                        uow_cache_set(("household_by_id", hh_pk), hh_copy, conn=conn)
                    uow_cache_set(
                        ("session_households_by_id", int(session_id)),
                        hh_snap,
                        conn=conn,
                    )
                except Exception:
                    households_by_id = {}

        contacts = []
        seen_keys = set()
        for r in rows:
            d = dict(r)
            c_name = str(d.get("name") or "").strip()
            c_nid = str(d.get("npc_id") or "").strip()
            if not c_name or len(c_name) > 80 or len(c_nid) > 80:
                continue
            if not namegen.is_valid_entity_name(c_name):
                continue
            c_key = c_name.lower()
            if c_key in seen_keys:
                continue
            seen_keys.add(c_key)
            try:
                raw_info = json.loads(d.get("basic_info_json") or "{}")
            except Exception:
                raw_info = {}
            enriched_info = _enrich_contact_basic_info(
                conn, session_id, c_name, raw_info,
                scenario=scen_key, narrative_text=scene_narrative,
                preloaded_enrichment=enrichment_ctx,
            )
            try:
                raw_traits = json.loads(d.get("unlocked_traits_json") or "[]")
            except Exception:
                raw_traits = []
            c_ws = int((enrichment_ctx or {}).get("world_seed") or session_id or 0)
            _ensure_info_intrinsic_profile(
                enriched_info,
                npc_id=c_nid or c_name,
                name=c_name,
                race=str(d.get("race") or enriched_info.get("race") or ""),
                traits=raw_traits if isinstance(raw_traits, list) else (),
                world_seed=c_ws,
                scenario=scen_key,
            )
            # Keep get_contacts() read-only; do not persist enriched_info or cache writes on read.
            d["basic_info"] = enriched_info
            try:
                raw_prefs = json.loads(d.get("preferences_json") or "[]")
            except Exception:
                raw_prefs = []
            try:
                col_mem = json.loads(d.get("intimate_memories_json") or "[]")
                if not isinstance(col_mem, list):
                    col_mem = []
            except Exception:
                col_mem = []

            clean_traits, clean_prefs = persona.split_traits_and_preferences(
                raw_traits,
                raw_prefs,
                role=enriched_info.get("role", ""),
                race=d.get("race") or enriched_info.get("race") or "",
                seed_str=f"{c_name}_{enriched_info.get('description', '')}",
                gender=str(d.get("gender") or enriched_info.get("gender") or ""),
            )
            d["unlocked_traits"] = clean_traits
            d["preferences"] = clean_prefs

            try:
                d["appearance"] = json.loads(d.get("appearance_json") or "{}")
            except Exception:
                d["appearance"] = {}

            app_mem = d["appearance"].get("intimate_memories") if isinstance(d.get("appearance"), dict) else []
            if not isinstance(app_mem, list):
                app_mem = []

            combined_mem = list(col_mem)
            for m in app_mem:
                m_clean = str(m).strip() if m else ""
                if m_clean and m_clean not in combined_mem:
                    combined_mem.append(m_clean)

            try:
                rel_hist = json.loads(d.get("rel_history_json") or "[]")
                if not isinstance(rel_hist, list):
                    rel_hist = []
            except Exception:
                rel_hist = []

            # Auto-partition combined_mem into genuine romantic vs general interaction memories
            clean_intimate = []
            for m in combined_mem:
                m_clean = str(m).strip() if m else ""
                if not m_clean:
                    continue
                if m_clean.startswith("Past History:") or intimacy.is_romantic_milestone_str(m_clean):
                    clean_intimate.append(m_clean)
                else:
                    if m_clean not in rel_hist:
                        rel_hist.append(m_clean)

            d["intimate_memories"] = combined_mem
            d["shared_romantic_milestones"] = clean_intimate
            d["recent_memories"] = rel_hist
            d["rel_history"] = rel_hist

            # Hydrate intimate_profile and intimate_events
            try:
                d["intimate_profile"] = json.loads(d.get("intimate_profile_json") or "{}")
            except Exception:
                d["intimate_profile"] = {}

            # Backward compatibility: populate appearance with intimate_profile fields and tracks
            if isinstance(d.get("intimate_profile"), dict):
                for ipk, ipv in d["intimate_profile"].items():
                    if ipk == "tracks" and isinstance(ipv, dict):
                        for trk_k, trk_v in ipv.items():
                            d["appearance"].setdefault(f"{trk_k}_experience", trk_v)
                    elif ipk == "disclosure_flags" and isinstance(ipv, dict):
                        for dfk, dfv in ipv.items():
                            d["appearance"].setdefault(dfk, dfv)
                    elif ipk not in d["appearance"]:
                        d["appearance"][ipk] = ipv
                if "tracks" in d["intimate_profile"] and "intercourse" in d["intimate_profile"]["tracks"]:
                    d["appearance"].setdefault("predetermined_intercourse", d["intimate_profile"]["tracks"]["intercourse"])

            char_nid_key = str(d.get("npc_id") or "").strip().lower()
            char_id_key = str(d.get("id") or "").strip().lower()
            evs = list(events_by_char.get(char_nid_key) or [])
            if char_id_key and char_id_key != char_nid_key:
                seen_ev_ids = {e.get("id") for e in evs if e.get("id")}
                for extra_ev in (events_by_char.get(char_id_key) or []):
                    if extra_ev.get("id") not in seen_ev_ids:
                        evs.append(extra_ev)
            past_evs = [e for e in evs if e.get("event_origin") == "past_history" or e.get("turn_number") == 0]
            game_evs = [e for e in evs if e.get("event_origin") == "gameplay" or e.get("turn_number", 0) > 0]
            d["past_intimate_events"] = past_evs
            d["gameplay_intimate_events"] = game_evs

            if past_evs:
                past_entries = []
                for pev in past_evs:
                    if pev.get("narrative_summary"):
                        if pev["narrative_summary"] not in past_entries:
                            past_entries.append(pev["narrative_summary"])
                    else:
                        p_name = pev.get("partner_name", "Past Partner")
                        p_role = pev.get("partner_role", "Former Acquaintance")
                        act = pev.get("act_type", "intimacy")
                        dir_val = pev.get("direction", "mutual")
                        cnt = pev.get("count", 1)
                        if act == "oral":
                            if dir_val == "give":
                                past_entries.append(f"Past History: performed oral on '{p_name}' ({p_role})")
                            elif dir_val == "receive":
                                past_entries.append(f"Past History: Received oral from '{p_name}' ({p_role})")
                            else:
                                past_entries.append(f"Past History: Mutual oral intimacy with '{p_name}' ({p_role})")
                        elif act == "manual":
                            if dir_val == "give":
                                past_entries.append(f"Past History: Manually stimulated '{p_name}' ({p_role})")
                            elif dir_val == "receive":
                                past_entries.append(f"Past History: Received manual stimulation from '{p_name}' ({p_role})")
                            else:
                                past_entries.append(f"Past History: Mutual manual petting & foreplay with '{p_name}' ({p_role})")
                        elif act == "anal":
                            if dir_val == "receive":
                                past_entries.append(f"Past History: Received anal intimacy from '{p_name}' ({p_role})")
                            else:
                                past_entries.append(f"Past History: Performed anal on '{p_name}' ({p_role})")
                        elif act == "intercourse":
                            past_entries.append(f"Past History: Prior intercourse encounter ({cnt} times) with '{p_name}' ({p_role})")
                        else:
                            past_entries.append(f"Past History: Prior {act} encounter ({cnt} times) with '{p_name}' ({p_role})")
                d["past_intimate_entries"] = past_entries
                d["past_intimate_history"] = "\n".join(past_entries)
            else:
                d["past_intimate_entries"] = []
                d["past_intimate_history"] = ""

            if game_evs:
                game_mems = []
                for ge in game_evs:
                    s = ge.get("narrative_summary")
                    if s and s not in game_mems:
                        game_mems.append(s)
                if game_mems:
                    d["shared_romantic_milestones"] = game_mems
                    for gm in game_mems:
                        if gm not in combined_mem:
                            combined_mem.append(gm)

            t = dict((d.get("intimate_profile") or {}).get("tracks") or {})
            if evs:
                from mechanics.intimacy.ledger import compute_intimate_tracks_from_ledger
                from mechanics.intimacy.logic import (
                    merge_intercourse_states,
                    merge_oral_states,
                    merge_manual_states,
                    merge_anal_states
                )
                ledger_tracks = compute_intimate_tracks_from_ledger(evs)
                t["intercourse"] = merge_intercourse_states(t.get("intercourse", "virgin"), ledger_tracks.get("intercourse", "virgin"))
                t["oral"] = merge_oral_states(t.get("oral", "inexperienced"), ledger_tracks.get("oral", "inexperienced"))
                t["manual"] = merge_manual_states(t.get("manual", "inexperienced"), ledger_tracks.get("manual", "inexperienced"))
                t["anal"] = merge_anal_states(t.get("anal", "inexperienced"), ledger_tracks.get("anal", "inexperienced"), gender=d.get("gender", ""))
                if isinstance(d.get("intimate_profile"), dict):
                    d["intimate_profile"]["tracks"] = t
            d["intercourse_experience"] = t.get("intercourse", "virgin")
            d["oral_experience"] = t.get("oral", "inexperienced")
            d["manual_experience"] = t.get("manual", "inexperienced")
            d["anal_experience"] = t.get("anal", "inexperienced")
            if isinstance(d.get("appearance"), dict):
                d["appearance"]["intercourse_experience"] = d["intercourse_experience"]
                d["appearance"]["oral_experience"] = d["oral_experience"]
                d["appearance"]["manual_experience"] = d["manual_experience"]
                d["appearance"]["anal_experience"] = d["anal_experience"]
                d["appearance"]["predetermined_intercourse"] = (d.get("intimate_profile") or {}).get("predetermined_intercourse") or d["intercourse_experience"]
                disc = (d.get("intimate_profile") or {}).get("disclosure_flags") or {}
                for dfk, dfv in disc.items():
                    if dfk not in d["appearance"]:
                        d["appearance"][dfk] = dfv
                for dfk in ("intimate_revealed", "intercourse_revealed", "oral_revealed", "manual_revealed", "anal_revealed"):
                    if (d.get("intimate_profile") or {}).get(dfk):
                        d["appearance"][dfk] = (d.get("intimate_profile") or {})[dfk]
            if isinstance(d.get("appearance"), dict):
                d["appearance"]["intimate_memories"] = combined_mem
                d["appearance"]["shared_romantic_milestones"] = clean_intimate
                d["appearance"]["recent_memories"] = rel_hist
                d["appearance"]["rel_history"] = rel_hist

            try:
                d["relations"] = json.loads(d.get("relations_json") or "{}")
            except Exception:
                d["relations"] = {}

            d["status_effects"] = (d.get("basic_info") or {}).get("status_effects") or []
            _apply_child_contact_read_guard(d, scen_key)

            contacts.append(d)

    _skipped_rel_ensure = False
    if resolve_relations:
        members_by_hh: dict[int, list[dict]] | None = None
        if not character_id and rows:
            grouped_rows: dict[int, list[sqlite3.Row | dict]] = {}
            for mr in rows:
                hh_val = mr["household_id"]
                if hh_val:
                    grouped_rows.setdefault(int(hh_val), []).append(mr)
            members_by_hh = {
                hh_k: [_parse_contact_member_row(mr) for mr in sorted(hh_rows, key=lambda x: int(x["id"] or 0))]
                for hh_k, hh_rows in grouped_rows.items()
            }
            for hh_k, hh_members in members_by_hh.items():
                uow_cache_set(("household_members", hh_k), hh_members, copy_value=True)
        elif session_id and any(d.get("household_id") for d in contacts):
            needed_hh = {int(d["household_id"]) for d in contacts if d.get("household_id")}
            members_by_hh = {}
            missing_hh = False
            for hh_k in needed_hh:
                hit_hm, cached_hm = uow_cache_get(("household_members", hh_k))
                if hit_hm and isinstance(cached_hm, list):
                    members_by_hh[hh_k] = uow_fast_copy(cached_hm)
                else:
                    missing_hh = True
            if missing_hh:
                try:
                    with get_conn() as conn_hh:
                        all_hh_rows = conn_hh.execute(
                            "SELECT * FROM contacts WHERE session_id=? AND household_id IS NOT NULL ORDER BY id ASC",
                            (session_id,),
                        ).fetchall()
                    grouped_all: dict[int, list[dict]] = {}
                    for mr in all_hh_rows:
                        hv = mr["household_id"]
                        if hv:
                            grouped_all.setdefault(int(hv), []).append(_parse_contact_member_row(mr))
                    for hh_k, hh_members in grouped_all.items():
                        uow_cache_set(("household_members", hh_k), hh_members, conn=conn_hh, copy_value=True)
                        members_by_hh[hh_k] = hh_members
                except Exception:
                    pass
        for d in contacts:
            _hh_family_pres = None
            if d.get("household_id"):
                import mechanics.characters.genealogy as genealogy
                hh_id_int = int(d["household_id"])
                hh = households_by_id.get(hh_id_int) or get_household_by_id(hh_id_int)
                if hh:
                    preloaded_m = members_by_hh.get(hh_id_int) if members_by_hh is not None else None
                    hydrated_hh = genealogy._hydrate_household_entity(
                        hh,
                        d,
                        scen_key,
                        preloaded_members=preloaded_m,
                    )
                    if not isinstance(d.get("relations"), dict):
                        d["relations"] = {}
                    _hh_family_pres = genealogy.build_family_tree_from_household(
                        hydrated_hh,
                        d.get("name", ""),
                        scenario=scen_key,
                        member_role=d.get("household_role"),
                    )
                    d["relations"]["family"] = _hh_family_pres
                    _apply_contact_household_residence(session_id, d, hh, scen_key)
                    d["household_id"] = hh["id"]
            if not d.get("relations") or not d["relations"].get("family") or not d["relations"].get("romance"):
                if not is_in_readonly_uow() and not is_in_rollback_savepoint():
                    resolving_set = _get_resolving_contacts_set()
                    resolving_set.add(session_id)
                    try:
                        import mechanics.characters.genealogy as genealogy
                        ensured_rels = genealogy.ensure_contact_relations(d, session_id=session_id, scenario=scen_key)
                        if isinstance(ensured_rels, dict):
                            if _hh_family_pres is not None:
                                ensured_rels["family"] = _hh_family_pres
                            d["relations"] = ensured_rels
                        if session_id and d.get("id") and not is_in_readonly_uow() and not is_in_rollback_savepoint():
                            try:
                                with get_conn() as conn:
                                    conn.execute("UPDATE contacts SET relations_json = ? WHERE id = ?", (json.dumps(d["relations"]), d["id"]))
                            except sqlite3.Error as exc:
                                log.debug("Relations cache write skipped in get_contacts: %s", exc)
                    finally:
                        resolving_set.discard(session_id)
                elif is_in_rollback_savepoint():
                    _skipped_rel_ensure = True

    if session_id:
        snap_contacts = uow_fast_copy(contacts)
        final_cache_key = ("contacts", int(session_id or 0), int(character_id or 0), "rb") if _skipped_rel_ensure else cache_key
        uow_cache_set(final_cache_key, snap_contacts)
        if resolve_relations:
            by_key: dict[str, dict] = {}
            for c_item in snap_contacts:
                nid_k = str(c_item.get("npc_id") or "").strip().lower()
                nm_k = str(c_item.get("name") or "").strip().lower()
                if nid_k and nid_k not in by_key:
                    by_key[nid_k] = c_item
                if nm_k and nm_k not in by_key:
                    by_key[nm_k] = c_item
            uow_cache_set(("contacts_by_key", int(session_id), int(character_id or 0)), by_key)
            uow_cache_set(
                ("contacts_complete_list", int(session_id), int(character_id or 0)),
                sorted(snap_contacts, key=lambda c: int(c.get("id") or 0), reverse=True),
            )
    return contacts

def update_contact_score(session_id: int, npc_id: str, new_score: int, character_id: int = 0):
    if isinstance(npc_id, int) and isinstance(character_id, str):
        npc_id, character_id = character_id, npc_id
    from mechanics.social.relationships.relationships_engine import clamp_score
    clamped_score = clamp_score(new_score)
    now = time.time()
    npc_clean_id = str(npc_id or "").strip().lower().replace(" ", "_")
    npc_raw_name = str(npc_id or "").strip().lower()
    character_id = int(character_id or 0)
    with get_conn() as conn:
        conn.execute(
            """UPDATE contacts SET relationship_score=?, updated_at=?
               WHERE session_id=? AND (? = 0 OR character_id=? OR character_id=0)
               AND (npc_id=? OR lower(npc_id)=? OR lower(name)=? OR lower(name)=?)""",
            (clamped_score, now, session_id, character_id, character_id, npc_clean_id, npc_raw_name, npc_raw_name, npc_clean_id)
        )

def _sync_contact_track_to_social_graph(
    conn,
    session_id: int,
    contact_npc_id: str,
    contact_name: str,
    norm_track: str,
    score: int = 60,
    gender: str = "",
    character_id: int = 0,
) -> None:
    """Write-time synchronization from contacts.track mutations into social_ties."""
    if not session_id:
        return
    try:
        import mechanics.social.relationships.relationship_graph as rg
        c_key = rg.canonical_person_key(contact_name or contact_npc_id)
        if not c_key:
            return
        rg.get_or_create_person(
            session_id,
            contact_name or contact_npc_id,
            person_key=c_key,
            gender=gender or "",
            origin="contact",
            contact_npc_id=contact_npc_id,
            conn=conn,
        )
        p_disp = "Player"
        if character_id:
            ch_r = conn.execute("SELECT name FROM characters WHERE id = ? LIMIT 1", (character_id,)).fetchone()
            if ch_r and ch_r["name"]:
                p_disp = str(ch_r["name"]).strip()
        if p_disp == "Player":
            p_disp = rg._resolve_player_display_name(session_id, conn)
        rg.get_or_create_person(session_id, p_disp, person_key="player", origin="player", conn=conn)

        if norm_track == "romantic":
            a_c, b_c = rg.canonical_pair(c_key, "player", is_directed=False)
            cur_player_p = rg.get_current_partner(session_id, "player", conn=conn)
            player_has_other_partner = bool(cur_player_p and cur_player_p.get("person_key") != c_key)
            has_rom = conn.execute(
                """SELECT 1 FROM social_ties
                   WHERE session_id = ? AND person_a_key = ? AND person_b_key = ?
                     AND tie_type IN ('dating', 'engaged', 'married')
                     AND status = 'active'
                   LIMIT 1""",
                (session_id, a_c, b_c),
            ).fetchone()
            if not has_rom:
                if not player_has_other_partner:
                    rg.end_tie(session_id, c_key, "player", rg.TIETYPE_AFFAIR, reason="promoted_to_dating", materialize=False, conn=conn)
                rg.form_tie(
                    session_id,
                    c_key,
                    "player",
                    rg.TIETYPE_DATING,
                    closeness=max(60, int(score or 60)),
                    origin="gameplay",
                    supersede=not player_has_other_partner,
                    conn=conn,
                )
        else:
            rg.end_all_romantic_ties(
                session_id,
                c_key,
                "player",
                reason="track_switched_platonic",
                conn=conn,
            )
    except Exception:
        pass

def update_contact_track(session_id: int, npc_id: str, new_track: str, character_id: int = 0) -> bool:
    """Updates the social track (platonic or romantic) for a contact."""
    if isinstance(npc_id, int) and isinstance(character_id, str):
        npc_id, character_id = character_id, npc_id
    clean_id = str(npc_id or "").strip().lower().replace(" ", "_")
    clean_name = str(npc_id or "").strip().lower()
    character_id = int(character_id or 0)
    norm_track = "romantic" if str(new_track).strip().lower() == "romantic" else "platonic"
    if norm_track == "romantic" and session_id:
        with get_conn() as _fox_conn:
            _scen_row = _fox_conn.execute("SELECT scenario FROM sessions WHERE id=?", (session_id,)).fetchone()
            _chk_scen = (_scen_row["scenario"] or "fantasy") if _scen_row else "fantasy"
            _fox_chk = _fox_conn.execute(
                """SELECT race, basic_info_json FROM contacts
                   WHERE session_id=? AND (? = 0 OR character_id=? OR character_id=0)
                   AND (npc_id=? OR lower(npc_id)=? OR lower(name)=? OR lower(name)=?)""",
                (session_id, character_id, character_id, clean_id, clean_name, clean_name, clean_id),
            ).fetchall()
            for r in _fox_chk:
                _race_val = str(r["race"] or "").strip().lower()
                if _race_val in ("kitsune:myobu_fox", "ghoul:canid"):
                    return False
                try:
                    _chk_info = json.loads(r["basic_info_json"] or "{}")
                except Exception:
                    _chk_info = {}
                if _is_child_contact_record(_chk_info, race=_race_val, scen_key=_chk_scen):
                    return False
    now = time.time()
    with get_conn() as conn:
        target_rows = conn.execute(
            """SELECT npc_id, name, relationship_score, gender FROM contacts
               WHERE session_id=? AND (? = 0 OR character_id=? OR character_id=0)
               AND (npc_id=? OR lower(npc_id)=? OR lower(name)=? OR lower(name)=?)""",
            (session_id, character_id, character_id, clean_id, clean_name, clean_name, clean_id),
        ).fetchall()
        cursor = conn.execute(
            """UPDATE contacts SET track=?, updated_at=?
               WHERE session_id=? AND (? = 0 OR character_id=? OR character_id=0)
               AND (npc_id=? OR lower(npc_id)=? OR lower(name)=? OR lower(name)=?)""",
            (norm_track, now, session_id, character_id, character_id, clean_id, clean_name, clean_name, clean_id)
        )
        updated = cursor.rowcount > 0
        if updated and session_id:
            for tr in target_rows:
                _sync_contact_track_to_social_graph(
                    conn,
                    session_id,
                    tr["npc_id"],
                    tr["name"],
                    norm_track,
                    score=tr["relationship_score"] or 60,
                    gender=tr["gender"] or "",
                    character_id=character_id,
                )
        return updated

def update_contact_open_thread(session_id: int, npc_id: str, open_thread: str, emotional_tone: str = "", character_id: int = 0) -> bool:
    """Updates the open thread and emotional tone for a contact."""
    if isinstance(npc_id, int) and isinstance(character_id, str):
        npc_id, character_id = character_id, npc_id
    clean_id = str(npc_id or "").strip().lower().replace(" ", "_")
    clean_name = str(npc_id or "").strip().lower()
    character_id = int(character_id or 0)
    now = time.time()
    with get_conn() as conn:
        cursor = conn.execute(
            """UPDATE contacts SET open_thread=?, emotional_tone=CASE WHEN ? != '' THEN ? ELSE emotional_tone END, updated_at=?
               WHERE session_id=? AND (? = 0 OR character_id=? OR character_id=0)
               AND (npc_id=? OR lower(npc_id)=? OR lower(name)=? OR lower(name)=?)""",
            (open_thread or "", emotional_tone or "", emotional_tone or "", now, session_id, character_id, character_id, clean_id, clean_name, clean_name, clean_id)
        )
        return cursor.rowcount > 0

def update_contact_relations(session_id: int, npc_id: str, relations: dict, character_id: int = 0) -> bool:
    """Updates the relations dict (family, romance, friends, rivals) for a contact."""
    if isinstance(npc_id, int) and isinstance(character_id, str):
        npc_id, character_id = character_id, npc_id
    clean_id = str(npc_id or "").strip().lower().replace(" ", "_")
    clean_name = str(npc_id or "").strip().lower()
    character_id = int(character_id or 0)
    rel_json = json.dumps(relations) if isinstance(relations, dict) else "{}"
    now = time.time()
    with get_conn() as conn:
        cursor = conn.execute(
            """UPDATE contacts SET relations_json=?, updated_at=?
               WHERE session_id=? AND (? = 0 OR character_id=? OR character_id=0)
               AND (npc_id=? OR lower(npc_id)=? OR lower(name)=? OR lower(name)=?)""",
            (rel_json, now, session_id, character_id, character_id, clean_id, clean_name, clean_name, clean_id)
        )
        updated = cursor.rowcount > 0

    if updated and session_id and isinstance(relations, dict) and "romance" in relations:
        try:
            import mechanics.social.relationships.relationship_graph as rg
            c_key = rg.canonical_person_key(clean_name or clean_id)
            rom = relations.get("romance") or {}
            cp = rom.get("current_partner")
            if isinstance(cp, dict) and cp.get("name"):
                p_name = cp["name"].strip()
                if p_name.lower() not in ("player", "you") and not p_name.lower().startswith("player:"):
                    p_key = rg.canonical_person_key(p_name)
                    rg.get_or_create_person(session_id, clean_name or clean_id, person_key=c_key)
                    rg.get_or_create_person(session_id, p_name, person_key=p_key, role=cp.get("role", "Partner"))
                    curr_p = rg.get_current_partner(session_id, c_key)
                    if not curr_p or curr_p.get("person_key") != p_key:
                        rg.form_tie(session_id, c_key, p_key, rg.TIETYPE_DATING, closeness=70, supersede=True)
            elif rom.get("status") == "Single" or cp is None:
                curr_p = rg.get_current_partner(session_id, c_key)
                if curr_p and not curr_p.get("person_key", "").startswith("player:"):
                    rg.end_tie(session_id, c_key, curr_p["person_key"], curr_p.get("tie_type", rg.TIETYPE_DATING), reason="broken_up")
        except Exception:
            pass

    return updated

def update_contact_status_effects(session_id: int, npc_id: str, character_id: int = 0, status_effects: list = None) -> bool:
    """Updates the status effects list inside basic_info_json for a contact."""
    if isinstance(character_id, list) and status_effects is None:
        status_effects = character_id
        character_id = 0
    if isinstance(npc_id, int) and isinstance(character_id, str):
        npc_id, character_id = character_id, npc_id
    clean_id = str(npc_id or "").strip().lower().replace(" ", "_")
    clean_name = str(npc_id or "").strip().lower()
    character_id = int(character_id or 0)
    effs_list = [str(s).strip() for s in (status_effects or []) if str(s).strip()]
    now = time.time()
    with get_conn() as conn:
        row = conn.execute(
            """SELECT id, basic_info_json FROM contacts
               WHERE session_id=? AND (? = 0 OR character_id=? OR character_id=0)
               AND (npc_id=? OR lower(npc_id)=? OR lower(name)=? OR lower(name)=?)
               ORDER BY id DESC LIMIT 1""",
            (session_id, character_id, character_id, clean_id, clean_name, clean_name, clean_id)
        ).fetchone()
        def _esc_like(val: str) -> str:
            return val.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

        if not row:
            row = conn.execute(
                r"""SELECT id, basic_info_json FROM contacts
                   WHERE session_id=? AND (? = 0 OR character_id=? OR character_id=0)
                   AND (
                       npc_id LIKE ? ESCAPE '\'
                       OR lower(name) LIKE ? ESCAPE '\'
                       OR ? LIKE (replace(replace(replace(lower(name), '\', '\\'), '%', '\%'), '_', '\_') || ' %') ESCAPE '\'
                   )
                   ORDER BY id DESC LIMIT 1""",
                (session_id, character_id, character_id, f"{_esc_like(clean_id)}_%", f"{_esc_like(clean_name)} %", clean_name)
            ).fetchone()
        if not row:
            return False
        c_id = row["id"]
        try:
            b_info = json.loads(row["basic_info_json"] or "{}")
        except Exception:
            b_info = {}
        b_info["status_effects"] = effs_list
        cursor = conn.execute(
            "UPDATE contacts SET basic_info_json=?, updated_at=? WHERE id=?",
            (json.dumps(b_info), now, c_id)
        )
        return cursor.rowcount > 0

def _contact_matches_like_fallback(
    c_item: dict,
    clean_id: str,
    clean_name: str,
    character_id: int,
) -> bool | None:
    """Evaluates SQLite LIKE fallback predicates on a cached contact (`None` defers to SQL)."""
    if "%" in clean_id or "%" in clean_name:
        return None
    if character_id and int(c_item.get("character_id") or 0) not in (0, character_id):
        return False
    c_nid = str(c_item.get("npc_id") or "").lower()
    c_nm = str(c_item.get("name") or "").lower()
    if "%" in c_nm or "_" in c_nm:
        return None
    if clean_id and c_nid.startswith(f"{clean_id}_"):
        return True
    if clean_name and c_nm.startswith(f"{clean_name} "):
        return True
    if c_nm and clean_name.startswith(f"{c_nm} "):
        return True
    return False


def get_contact(
    session_id: int,
    npc_id: str,
    character_id: int = 0,
    *,
    resolve_relations: bool = True,
) -> dict | None:
    # If caller passed (session_id, character_id: int, npc_id: str) in reverse order
    if isinstance(npc_id, int) and isinstance(character_id, str):
        npc_id, character_id = character_id, npc_id
    import mechanics.characters.persona as persona
    import mechanics.intimacy as intimacy
    clean_id = str(npc_id or "").strip().lower().replace(" ", "_")
    clean_name = str(npc_id or "").strip().lower()
    character_id = int(character_id or 0)
    cache_key = ("contact", int(session_id or 0), clean_id, character_id)
    store_cache_key = cache_key if resolve_relations else ("contact_slim", int(session_id or 0), clean_id, character_id)
    if session_id and clean_id:
        hit, cached = uow_cache_get(cache_key)
        if hit:
            return uow_fast_copy(cached)
        if not resolve_relations:
            hit_s, cached_s = uow_cache_get(store_cache_key)
            if hit_s:
                return uow_fast_copy(cached_s)
            hit_all_f, cached_all_f = uow_cache_get(("contacts", int(session_id), 0, False))
            if hit_all_f and isinstance(cached_all_f, list):
                best_match: dict | None = None
                best_id = -1
                for c_item in cached_all_f:
                    c_cid = int(c_item.get("character_id") or 0)
                    if character_id and c_cid not in (0, character_id):
                        continue
                    if str(c_item.get("npc_id") or "") == clean_id or str(c_item.get("name") or "").lower() == clean_name:
                        c_id_val = int(c_item.get("id") or 0)
                        if best_match is None or c_id_val > best_id:
                            best_match = c_item
                            best_id = c_id_val
                if best_match is not None:
                    return uow_fast_copy(best_match)
        hit_bk, bk_map = uow_cache_get(("contacts_by_key", int(session_id), character_id))
        if hit_bk and isinstance(bk_map, dict):
            c_match = bk_map.get(clean_id) or bk_map.get(clean_name)
            if c_match is not None and (
                not resolve_relations
                or c_match.get("household_id")
                or (c_match.get("relations") or {}).get("family")
                or is_in_readonly_uow()
                or is_in_rollback_savepoint()
            ):
                return uow_fast_copy(c_match)
        if character_id:
            hit_bk0, bk_map0 = uow_cache_get(("contacts_by_key", int(session_id), 0))
            if hit_bk0 and isinstance(bk_map0, dict):
                c_match0 = bk_map0.get(clean_id) or bk_map0.get(clean_name)
                if (
                    c_match0 is not None
                    and int(c_match0.get("character_id") or 0) in (0, character_id)
                    and (
                        not resolve_relations
                        or c_match0.get("household_id")
                        or (c_match0.get("relations") or {}).get("family")
                        or is_in_readonly_uow()
                        or is_in_rollback_savepoint()
                    )
                ):
                    return uow_fast_copy(c_match0)
        hit_cl, cl_list = uow_cache_get(("contacts_complete_list", int(session_id), character_id))
        if not hit_cl and character_id:
            hit_cl, cl_list = uow_cache_get(("contacts_complete_list", int(session_id), 0))
        if hit_cl and isinstance(cl_list, list):
            can_short_circuit = True
            matched_cl: dict | None = None
            for cl_item in cl_list:
                # Exact name/npc_id match respecting SQLite id DESC ordering when bk_map didn't return early
                cl_nid = str(cl_item.get("npc_id") or "")
                cl_nm = str(cl_item.get("name") or "").lower()
                cid_ok = (not character_id) or (int(cl_item.get("character_id") or 0) in (0, character_id))
                if cid_ok and (cl_nid == clean_id or cl_nm == clean_name):
                    matched_cl = cl_item
                    break
            if matched_cl is None:
                for cl_item in cl_list:
                    m_res = _contact_matches_like_fallback(cl_item, clean_id, clean_name, character_id)
                    if m_res is None:
                        can_short_circuit = False
                        break
                    if m_res:
                        matched_cl = cl_item
                        break
            if can_short_circuit:
                if matched_cl is None:
                    uow_cache_set(store_cache_key, None)
                    return None
                if (
                    not resolve_relations
                    or matched_cl.get("household_id")
                    or (matched_cl.get("relations") or {}).get("family")
                    or is_in_readonly_uow()
                    or is_in_rollback_savepoint()
                ):
                    return uow_fast_copy(matched_cl)
    r = None
    _resolved_from_raw_cache = False
    if session_id and clean_id:
        hit_rc, raw_rows = uow_cache_get(("raw_session_contacts", int(session_id)))
        if not hit_rc:
            with get_conn() as conn:
                fetched_rc = conn.execute(
                    "SELECT * FROM contacts WHERE session_id = ? ORDER BY id DESC",
                    (int(session_id),),
                ).fetchall()
                raw_rows = [dict(rr) for rr in fetched_rc]
                uow_cache_set(("raw_session_contacts", int(session_id)), raw_rows, conn=conn)
        if isinstance(raw_rows, list):
            can_short_circuit = True
            matched_raw: dict | None = None
            for rr in raw_rows:
                rr_cid = int(rr.get("character_id") or 0)
                if character_id and rr_cid not in (0, character_id):
                    continue
                if str(rr.get("npc_id") or "") == clean_id or str(rr.get("name") or "").lower() == clean_name:
                    matched_raw = rr
                    break
            if matched_raw is None:
                for rr in raw_rows:
                    m_res = _contact_matches_like_fallback(rr, clean_id, clean_name, character_id)
                    if m_res is None:
                        can_short_circuit = False
                        break
                    if m_res:
                        matched_raw = rr
                        break
            if can_short_circuit:
                if matched_raw is None:
                    uow_cache_set(store_cache_key, None)
                    return None
                r = matched_raw
                _resolved_from_raw_cache = True
    if not _resolved_from_raw_cache:
        with get_conn() as conn:
            _esc_cid = _escape_sql_like(clean_id)
            _esc_cname = _escape_sql_like(clean_name)
            if character_id:
                r = conn.execute(
                    "SELECT * FROM contacts WHERE session_id=? AND (character_id=? OR character_id=0) AND (npc_id=? OR lower(name)=?) ORDER BY id DESC",
                    (session_id, character_id, clean_id, clean_name)).fetchone()
                if not r:
                    r = conn.execute(
                        """SELECT * FROM contacts WHERE session_id=? AND (character_id=? OR character_id=0)
                           AND (npc_id LIKE ? ESCAPE '\\' OR lower(name) LIKE ? ESCAPE '\\' OR ? LIKE (lower(name) || ' %'))
                           ORDER BY id DESC LIMIT 1""",
                        (session_id, character_id, f"{_esc_cid}\\_%", f"{_esc_cname} %", clean_name)).fetchone()
            else:
                r = conn.execute(
                    "SELECT * FROM contacts WHERE session_id=? AND (npc_id=? OR lower(name)=?) ORDER BY id DESC",
                    (session_id, clean_id, clean_name)).fetchone()
                if not r:
                    r = conn.execute(
                        """SELECT * FROM contacts WHERE session_id=?
                           AND (npc_id LIKE ? ESCAPE '\\' OR lower(name) LIKE ? ESCAPE '\\' OR ? LIKE (lower(name) || ' %'))
                           ORDER BY id DESC LIMIT 1""",
                        (session_id, f"{_esc_cid}\\_%", f"{_esc_cname} %", clean_name)).fetchone()
    if not r:
        if session_id and clean_id:
            uow_cache_set(store_cache_key, None)
        return None
    d = dict(r)
    try:
        raw_info = json.loads(d.get("basic_info_json") or "{}")
    except Exception:
        raw_info = {}

    try:
        raw_traits = json.loads(d.get("unlocked_traits_json") or "[]")
    except Exception:
        raw_traits = []
    with get_conn() as conn:
        scen_key, scene_narrative, enrichment_ctx = _load_contact_enrichment_bundle(conn, session_id)
        enriched_info = _enrich_contact_basic_info(
            conn, session_id, d.get("name", ""), raw_info,
            scenario=scen_key, narrative_text=scene_narrative,
            preloaded_enrichment=enrichment_ctx,
        )
        c_ws = int((enrichment_ctx or {}).get("world_seed") or session_id or 0)
        _ensure_info_intrinsic_profile(
            enriched_info,
            npc_id=str(d.get("npc_id") or d.get("name") or ""),
            name=str(d.get("name") or ""),
            race=str(d.get("race") or enriched_info.get("race") or ""),
            traits=raw_traits if isinstance(raw_traits, list) else (),
            world_seed=c_ws,
            scenario=scen_key,
        )
    d["basic_info"] = enriched_info
    try:
        raw_prefs = json.loads(d.get("preferences_json") or "[]")
    except Exception:
        raw_prefs = []
    try:
        col_mem = json.loads(d.get("intimate_memories_json") or "[]")
        if not isinstance(col_mem, list):
            col_mem = []
    except Exception:
        col_mem = []

    clean_traits, clean_prefs = persona.split_traits_and_preferences(
        raw_traits,
        raw_prefs,
        role=enriched_info.get("role", ""),
        race=d.get("race") or enriched_info.get("race") or "",
        seed_str=f"{d.get('name', '')}_{enriched_info.get('description', '')}",
        gender=str(d.get("gender") or enriched_info.get("gender") or ""),
    )
    d["unlocked_traits"] = clean_traits
    d["preferences"] = clean_prefs

    try:
        d["appearance"] = json.loads(d.get("appearance_json") or "{}")
    except Exception:
        d["appearance"] = {}

    app_mem = d["appearance"].get("intimate_memories") if isinstance(d.get("appearance"), dict) else []
    if not isinstance(app_mem, list):
        app_mem = []

    combined_mem = list(col_mem)
    for m in app_mem:
        m_clean = str(m).strip() if m else ""
        if m_clean and m_clean not in combined_mem:
            combined_mem.append(m_clean)

    try:
        rel_hist = json.loads(d.get("rel_history_json") or "[]")
        if not isinstance(rel_hist, list):
            rel_hist = []
    except Exception:
        rel_hist = []

    clean_intimate = []
    for m in combined_mem:
        m_clean = str(m).strip() if m else ""
        if not m_clean:
            continue
        if m_clean.startswith("Past History:") or intimacy.is_romantic_milestone_str(m_clean):
            clean_intimate.append(m_clean)
        else:
            if m_clean not in rel_hist:
                rel_hist.append(m_clean)

    d["intimate_memories"] = combined_mem
    d["shared_romantic_milestones"] = clean_intimate
    d["recent_memories"] = rel_hist
    d["rel_history"] = rel_hist

    # Hydrate intimate_profile and intimate_events
    try:
        d["intimate_profile"] = json.loads(d.get("intimate_profile_json") or "{}")
    except Exception:
        d["intimate_profile"] = {}

    # Backward compatibility: populate appearance with intimate_profile fields and tracks
    if isinstance(d.get("intimate_profile"), dict):
        for ipk, ipv in d["intimate_profile"].items():
            if ipk == "tracks" and isinstance(ipv, dict):
                for trk_k, trk_v in ipv.items():
                    d["appearance"].setdefault(f"{trk_k}_experience", trk_v)
            elif ipk == "disclosure_flags" and isinstance(ipv, dict):
                for dfk, dfv in ipv.items():
                    d["appearance"].setdefault(dfk, dfv)
            elif ipk not in d["appearance"]:
                d["appearance"][ipk] = ipv
        if "tracks" in d["intimate_profile"] and "intercourse" in d["intimate_profile"]["tracks"]:
            d["appearance"].setdefault("predetermined_intercourse", d["intimate_profile"]["tracks"]["intercourse"])

    from mechanics.intimacy.ledger import get_intimate_events
    char_ref = str(d.get("npc_id") or d["id"])
    extra_refs = [str(d["id"])] if (d.get("id") and str(d["id"]) != char_ref) else None
    evs = get_intimate_events(session_id, char_ref, extra_ids=extra_refs)
    past_evs = [e for e in evs if e.get("event_origin") == "past_history" or e.get("turn_number") == 0]
    game_evs = [e for e in evs if e.get("event_origin") == "gameplay" or e.get("turn_number", 0) > 0]
    d["past_intimate_events"] = past_evs
    d["gameplay_intimate_events"] = game_evs

    if past_evs:
        past_entries = []
        for pev in past_evs:
            if pev.get("narrative_summary"):
                if pev["narrative_summary"] not in past_entries:
                    past_entries.append(pev["narrative_summary"])
            else:
                p_name = pev.get("partner_name", "Past Partner")
                p_role = pev.get("partner_role", "Former Acquaintance")
                act = pev.get("act_type", "intimacy")
                dir_val = pev.get("direction", "mutual")
                cnt = pev.get("count", 1)
                if act == "oral":
                    if dir_val == "give":
                        past_entries.append(f"Past History: performed oral on '{p_name}' ({p_role})")
                    elif dir_val == "receive":
                        past_entries.append(f"Past History: Received oral from '{p_name}' ({p_role})")
                    else:
                        past_entries.append(f"Past History: Mutual oral intimacy with '{p_name}' ({p_role})")
                elif act == "manual":
                    if dir_val == "give":
                        past_entries.append(f"Past History: Manually stimulated '{p_name}' ({p_role})")
                    elif dir_val == "receive":
                        past_entries.append(f"Past History: Received manual stimulation from '{p_name}' ({p_role})")
                    else:
                        past_entries.append(f"Past History: Mutual manual petting & foreplay with '{p_name}' ({p_role})")
                elif act == "anal":
                    if dir_val == "receive":
                        past_entries.append(f"Past History: Received anal intimacy from '{p_name}' ({p_role})")
                    else:
                        past_entries.append(f"Past History: Performed anal on '{p_name}' ({p_role})")
                elif act == "intercourse":
                    past_entries.append(f"Past History: Prior intercourse encounter ({cnt} times) with '{p_name}' ({p_role})")
                else:
                    past_entries.append(f"Past History: Prior {act} encounter ({cnt} times) with '{p_name}' ({p_role})")
        d["past_intimate_entries"] = past_entries
        d["past_intimate_history"] = "\n".join(past_entries)
    else:
        d["past_intimate_entries"] = []
        d["past_intimate_history"] = ""

    if game_evs:
        game_mems = []
        for ge in game_evs:
            s = ge.get("narrative_summary")
            if s and s not in game_mems:
                game_mems.append(s)
        if game_mems:
            d["shared_romantic_milestones"] = game_mems
            for gm in game_mems:
                if gm not in combined_mem:
                    combined_mem.append(gm)

    t = dict((d.get("intimate_profile") or {}).get("tracks") or {})
    if evs:
        from mechanics.intimacy.ledger import compute_intimate_tracks_from_ledger
        from mechanics.intimacy.logic import (
            merge_intercourse_states,
            merge_oral_states,
            merge_manual_states,
            merge_anal_states
        )
        ledger_tracks = compute_intimate_tracks_from_ledger(evs)
        t["intercourse"] = merge_intercourse_states(t.get("intercourse", "virgin"), ledger_tracks.get("intercourse", "virgin"))
        t["oral"] = merge_oral_states(t.get("oral", "inexperienced"), ledger_tracks.get("oral", "inexperienced"))
        t["manual"] = merge_manual_states(t.get("manual", "inexperienced"), ledger_tracks.get("manual", "inexperienced"))
        t["anal"] = merge_anal_states(t.get("anal", "inexperienced"), ledger_tracks.get("anal", "inexperienced"), gender=d.get("gender", ""))
        if isinstance(d.get("intimate_profile"), dict):
            d["intimate_profile"]["tracks"] = t
    d["intercourse_experience"] = t.get("intercourse", "virgin")
    d["oral_experience"] = t.get("oral", "inexperienced")
    d["manual_experience"] = t.get("manual", "inexperienced")
    d["anal_experience"] = t.get("anal", "inexperienced")
    if isinstance(d.get("appearance"), dict):
        d["appearance"]["intercourse_experience"] = d["intercourse_experience"]
        d["appearance"]["oral_experience"] = d["oral_experience"]
        d["appearance"]["manual_experience"] = d["manual_experience"]
        d["appearance"]["anal_experience"] = d["anal_experience"]
        d["appearance"]["predetermined_intercourse"] = (d.get("intimate_profile") or {}).get("predetermined_intercourse") or d["intercourse_experience"]
        disc = (d.get("intimate_profile") or {}).get("disclosure_flags") or {}
        for dfk, dfv in disc.items():
            if dfk not in d["appearance"]:
                d["appearance"][dfk] = dfv
        for dfk in ("intimate_revealed", "intercourse_revealed", "oral_revealed", "manual_revealed", "anal_revealed"):
            if (d.get("intimate_profile") or {}).get(dfk):
                d["appearance"][dfk] = (d.get("intimate_profile") or {})[dfk]
    if isinstance(d.get("appearance"), dict):
        d["appearance"]["intimate_memories"] = combined_mem
        d["appearance"]["shared_romantic_milestones"] = clean_intimate
        d["appearance"]["recent_memories"] = rel_hist
        d["appearance"]["rel_history"] = rel_hist

    if d.get("basic_info") and isinstance(d["basic_info"], dict) and d["basic_info"].get("description"):
        d["basic_info"]["description"] = persona.sanitize_npc_description(d["basic_info"]["description"], d.get("appearance"))

    try:
        d["relations"] = json.loads(d.get("relations_json") or "{}")
    except Exception:
        d["relations"] = {}

    _skipped_single_rel_ensure = False
    if resolve_relations:
        if d.get("household_id"):
            import mechanics.characters.genealogy as genealogy
            hh = get_household_by_id(d["household_id"])
            if hh:
                hydrated_hh = genealogy._hydrate_household_entity(hh, d, scen_key)
                d["relations"]["family"] = genealogy.build_family_tree_from_household(
                    hydrated_hh,
                    d.get("name", ""),
                    scenario=scen_key,
                    member_role=d.get("household_role"),
                )
                _apply_contact_household_residence(session_id, d, hh, scen_key)
                d["household_id"] = hh["id"]
        elif not d.get("relations") or not d["relations"].get("family"):
            if not is_in_readonly_uow() and not is_in_rollback_savepoint():
                import mechanics.characters.genealogy as genealogy
                d["relations"] = genealogy.ensure_contact_relations(d, session_id=session_id, scenario=scen_key)
            elif is_in_rollback_savepoint():
                _skipped_single_rel_ensure = True

    d["status_effects"] = (d.get("basic_info") or {}).get("status_effects") or []
    _apply_child_contact_read_guard(d, scen_key)
    if session_id and clean_id:
        final_store_key = ("contact_slim", int(session_id or 0), clean_id, character_id) if _skipped_single_rel_ensure else store_cache_key
        uow_cache_set(final_store_key, d, copy_value=True)
    return d

def update_relationship_score(session_id: int, npc_id: str, delta_score: int, character_id: int = 0) -> dict | None:
    return upsert_contact(session_id=session_id, npc_id=npc_id, name=npc_id, character_id=character_id, delta_score=delta_score)

def delete_contact(session_id: int, contact_id_or_npc_id: int | str) -> bool:
    """Deletes a contact safely while clearing any soft implicated_contact_id references in world_events."""
    with UnitOfWork() as conn:
        if isinstance(contact_id_or_npc_id, int) or str(contact_id_or_npc_id).isdigit():
            row = conn.execute(
                "SELECT id FROM contacts WHERE session_id = ? AND id = ?",
                (int(session_id), int(contact_id_or_npc_id)),
            ).fetchone()
        else:
            clean_key = str(contact_id_or_npc_id or "").strip().lower()
            row = conn.execute(
                "SELECT id FROM contacts WHERE session_id = ? AND (LOWER(npc_id) = ? OR LOWER(name) = ?)",
                (int(session_id), clean_key, clean_key),
            ).fetchone()
        if not row:
            return False
        cid = int(row["id"])
        conn.execute(
            "UPDATE world_events SET implicated_contact_id = NULL WHERE session_id = ? AND implicated_contact_id = ?",
            (int(session_id), cid),
        )
        cur = conn.execute("DELETE FROM contacts WHERE session_id = ? AND id = ?", (int(session_id), cid))
        return cur.rowcount > 0

_contact_reentrancy = threading.local()

def _get_resolving_contacts_set() -> set[int]:
    s = getattr(_contact_reentrancy, "resolving", None)
    if s is None:
        s = set()
        _contact_reentrancy.resolving = s
    return s

def _get_ensuring_scene_set() -> set[int]:
    s = getattr(_contact_reentrancy, "ensuring", None)
    if s is None:
        s = set()
        _contact_reentrancy.ensuring = s
    return s

def get_session_active_social_ties(session_id: int) -> list[dict[str, Any]]:
    """Fetch active social_ties rows for a session ordered newest-updated first."""
    if not session_id:
        return []
    sid = int(session_id)
    cache_key = ("session_active_social_ties", sid)
    hit, cached = uow_cache_get(cache_key)
    if hit:
        return uow_fast_copy(cached)
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM social_ties WHERE session_id = ? AND status = 'active' ORDER BY updated_at DESC",
            (sid,),
        ).fetchall()
        res = [dict(r) for r in rows]
    uow_cache_set(cache_key, res, copy_value=True)
    return res


def resolve_npc_intrinsic_profile(
    session_id: int,
    npc_or_key: str | Mapping[str, Any],
    *,
    scenario: str = "",
    persist: bool = True,
) -> dict[str, Any]:
    """Resolve an NPC's intrinsic profile, caching on `contacts` and `world_roster` only.

    For `school_directory` rows (which have no `basic_info_json` column) and inside
    `ReadUnitOfWork()`, computes the deterministic profile lazily without any SQL writes.
    """
    sid = int(session_id or 0)
    eff_scen = str(scenario or "").strip()
    if not eff_scen and sid:
        meta = db.get_session_meta(sid)
        if isinstance(meta, Mapping) and meta.get("scenario"):
            eff_scen = str(meta.get("scenario") or "").strip()
    if not eff_scen:
        eff_scen = "fantasy"

    world_seed = db.get_session_world_seed(sid) if sid else 0

    def _parse_json_obj(raw: Any) -> dict[str, Any]:
        if isinstance(raw, dict):
            return dict(raw)
        if isinstance(raw, Mapping):
            return dict(raw)
        if isinstance(raw, str) and raw.strip():
            try:
                parsed = json.loads(raw)
                return dict(parsed) if isinstance(parsed, dict) else {}
            except Exception:
                return {}
        return {}

    def _parse_json_arr(raw: Any) -> list[str]:
        if isinstance(raw, (list, tuple)):
            return [str(x).strip() for x in raw if str(x or "").strip()]
        if isinstance(raw, str) and raw.strip():
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(x).strip() for x in parsed if str(x or "").strip()]
            except Exception:
                return []
        return []

    def _cache_on_contacts_and_roster(
        conn: sqlite3.Connection,
        clean_id: str,
        clean_name: str,
        prof: dict[str, Any],
    ) -> None:
        if not persist or not sid or is_in_readonly_uow() or is_in_rollback_savepoint():
            return
        now = time.time()
        c_rows = conn.execute(
            "SELECT id, basic_info_json FROM contacts WHERE session_id = ? AND (LOWER(npc_id) = ? OR LOWER(name) = ?)",
            (sid, clean_id, clean_name),
        ).fetchall()
        for cr in c_rows:
            b_obj = _parse_json_obj(cr["basic_info_json"])
            if not _has_valid_intrinsic_profile(b_obj):
                b_obj["intrinsic_profile"] = prof
                conn.execute(
                    "UPDATE contacts SET basic_info_json = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(b_obj), now, cr["id"]),
                )
        try:
            wr_rows = conn.execute(
                "SELECT id, basic_info_json FROM world_roster WHERE session_id = ? AND (LOWER(npc_id) = ? OR LOWER(name) = ?)",
                (sid, clean_id, clean_name),
            ).fetchall()
            for wr in wr_rows:
                w_obj = _parse_json_obj(wr["basic_info_json"])
                if not _has_valid_intrinsic_profile(w_obj):
                    w_obj["intrinsic_profile"] = prof
                    conn.execute(
                        "UPDATE world_roster SET basic_info_json = ?, updated_at = ? WHERE id = ?",
                        (json.dumps(w_obj), now, wr["id"]),
                    )
        except sqlite3.OperationalError:
            pass

    if isinstance(npc_or_key, Mapping):
        rec = dict(npc_or_key)
        raw_basic = _parse_json_obj(rec.get("basic_info") if rec.get("basic_info") is not None else rec.get("basic_info_json"))
        if _has_valid_intrinsic_profile(raw_basic):
            return dict(raw_basic["intrinsic_profile"])

        nm = str(rec.get("name") or "").strip()
        nid = str(rec.get("npc_id") or nm).strip().lower().replace(" ", "_")
        clean_name = nm.lower() if nm else nid.replace("_", " ")
        traits_val = _parse_json_arr(rec.get("traits") or rec.get("unlocked_traits") or raw_basic.get("traits"))

        if sid and (nid or clean_name):
            with get_conn() as conn:
                c_row = conn.execute(
                    "SELECT id, basic_info_json FROM contacts WHERE session_id = ? AND (LOWER(npc_id) = ? OR LOWER(name) = ?) ORDER BY id DESC LIMIT 1",
                    (sid, nid, clean_name),
                ).fetchone()
                if c_row:
                    c_info = _parse_json_obj(c_row["basic_info_json"])
                    if _has_valid_intrinsic_profile(c_info):
                        return dict(c_info["intrinsic_profile"])
                try:
                    wr_row = conn.execute(
                        "SELECT id, basic_info_json FROM world_roster WHERE session_id = ? AND (LOWER(npc_id) = ? OR LOWER(name) = ?) ORDER BY id ASC LIMIT 1",
                        (sid, nid, clean_name),
                    ).fetchone()
                except sqlite3.OperationalError:
                    wr_row = None
                if wr_row:
                    w_info = _parse_json_obj(wr_row["basic_info_json"])
                    if _has_valid_intrinsic_profile(w_info):
                        return dict(w_info["intrinsic_profile"])

                prof = _compute_intrinsic_profile_for_record(
                    nid,
                    nm or nid,
                    raw_basic,
                    race=str(rec.get("race") or raw_basic.get("race") or ""),
                    traits=traits_val,
                    world_seed=world_seed,
                    scenario=eff_scen,
                    top_record=rec,
                )
                _cache_on_contacts_and_roster(conn, nid, clean_name, prof)
                return prof

        return _compute_intrinsic_profile_for_record(
            nid,
            nm or nid,
            raw_basic,
            race=str(rec.get("race") or raw_basic.get("race") or ""),
            traits=traits_val,
            world_seed=world_seed,
            scenario=eff_scen,
            top_record=rec,
        )

    needle = str(npc_or_key or "").strip()
    clean_id = needle.lower().replace(" ", "_")
    clean_name = needle.lower()

    if sid and needle:
        with get_conn() as conn:
            c_row = conn.execute(
                "SELECT id, npc_id, name, basic_info_json, unlocked_traits_json, race FROM contacts WHERE session_id = ? AND (LOWER(npc_id) = ? OR LOWER(name) = ?) ORDER BY id DESC LIMIT 1",
                (sid, clean_id, clean_name),
            ).fetchone()
            if c_row:
                c_info = _parse_json_obj(c_row["basic_info_json"])
                if _has_valid_intrinsic_profile(c_info):
                    return dict(c_info["intrinsic_profile"])
                prof = _compute_intrinsic_profile_for_record(
                    str(c_row["npc_id"] or clean_id),
                    str(c_row["name"] or needle),
                    c_info,
                    race=str(c_row["race"] or c_info.get("race") or ""),
                    traits=_parse_json_arr(c_row["unlocked_traits_json"]),
                    world_seed=world_seed,
                    scenario=eff_scen,
                )
                _cache_on_contacts_and_roster(conn, str(c_row["npc_id"] or clean_id).lower(), str(c_row["name"] or needle).lower(), prof)
                return prof

            try:
                wr_row = conn.execute(
                    "SELECT * FROM world_roster WHERE session_id = ? AND (LOWER(npc_id) = ? OR LOWER(name) = ?) ORDER BY id ASC LIMIT 1",
                    (sid, clean_id, clean_name),
                ).fetchone()
            except sqlite3.OperationalError:
                wr_row = None
            if wr_row:
                wr_dict = dict(wr_row)
                w_info = _parse_json_obj(wr_dict.get("basic_info_json"))
                if _has_valid_intrinsic_profile(w_info):
                    return dict(w_info["intrinsic_profile"])
                prof = _compute_intrinsic_profile_for_record(
                    str(wr_dict.get("npc_id") or clean_id),
                    str(wr_dict.get("name") or needle),
                    w_info,
                    race=str(wr_dict.get("race") or w_info.get("race") or ""),
                    traits=_parse_json_arr(wr_dict.get("traits_json")),
                    world_seed=world_seed,
                    scenario=eff_scen,
                    top_record=wr_dict,
                )
                _cache_on_contacts_and_roster(conn, str(wr_dict.get("npc_id") or clean_id).lower(), str(wr_dict.get("name") or needle).lower(), prof)
                return prof

            try:
                sd_row = conn.execute(
                    "SELECT * FROM school_directory WHERE session_id = ? AND (LOWER(npc_id) = ? OR LOWER(name) = ?) ORDER BY id ASC LIMIT 1",
                    (sid, clean_id, clean_name),
                ).fetchone()
            except sqlite3.OperationalError:
                sd_row = None
            if sd_row:
                sd_dict = dict(sd_row)
                return _compute_intrinsic_profile_for_record(
                    str(sd_dict.get("npc_id") or clean_id),
                    str(sd_dict.get("name") or needle),
                    {},
                    race=str(sd_dict.get("race") or ""),
                    traits=(),
                    world_seed=world_seed,
                    scenario=eff_scen,
                    top_record=sd_dict,
                )

    return _compute_intrinsic_profile_for_record(
        clean_id,
        needle or clean_id,
        {},
        world_seed=world_seed,
        scenario=eff_scen,
    )
