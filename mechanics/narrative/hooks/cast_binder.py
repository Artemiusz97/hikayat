"""Canon roster cast binder and Turn-0 NPC memory seeder for Living Starting Hooks."""
from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any

import db
from mechanics.characters.persona.actor_card import derive_initial_micro_blocking
from mechanics.characters.rosters.roster_tags import is_child_record
from mechanics.narrative.hooks.personalizer import strip_stat_and_tag_leaks
from mechanics.narrative.hooks.schema import HookCastBinding

_ROSTER_CASCADE_ORDER: tuple[str, ...] = (
    "household_family",
    "school_roster",
    "agent_roster",
    "world_roster",
)
_STOP_TOKENS: frozenset[str] = frozenset({"the", "a", "an", "of", "for", "and", "in", "at", "local"})
_TEACHER_TOKENS: frozenset[str] = frozenset({"teacher", "homeroom", "faculty", "professor", "instructor", "principal", "counselor", "staff"})
_STUDENT_TOKENS: frozenset[str] = frozenset({"student", "classmate", "peer", "upperclassman", "senpai", "underclassman", "freshman", "sophomore", "junior", "senior"})
_AGENT_GENERIC_TOKENS: frozenset[str] = frozenset({"agent", "partner", "field", "operative", "handler", "specialist", "investigator", "envoy"})
_KIN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "sibling": ("sibling", "brother", "sister", "twin"),
    "brother": ("brother", "sibling", "twin"),
    "sister": ("sister", "sibling", "twin"),
    "parent": ("parent", "mother", "father", "mom", "dad", "guardian"),
    "mother": ("mother", "mom", "parent"),
    "father": ("father", "dad", "parent"),
    "spouse": ("spouse", "wife", "husband", "partner"),
    "family": ("sibling", "brother", "sister", "parent", "mother", "father", "spouse", "child", "guardian", "family"),
}


def _coerce_positive_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return None
    return val if val > 0 else None


def _coerce_int(raw: Any, default: int = 0) -> int:
    if isinstance(raw, bool) or raw is None:
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _parse_json_mapping(raw: Any) -> dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            loaded = json.loads(raw)
        except (TypeError, ValueError):
            return {}
        if isinstance(loaded, Mapping):
            return dict(loaded)
    return {}


def _parse_json_list(raw: Any) -> list[Any]:
    if isinstance(raw, list):
        return list(raw)
    if isinstance(raw, tuple):
        return list(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            loaded = json.loads(raw)
        except (TypeError, ValueError):
            return []
        if isinstance(loaded, list):
            return loaded
    return []


def _extract_npc_name(entry: Any) -> str:
    if isinstance(entry, Mapping):
        return str(entry.get("name") or "").strip()
    if isinstance(entry, str):
        return entry.strip()
    return ""


def _slugify(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(raw or "").strip().lower()).strip("_")


def _tokenize_hint(raw: str) -> list[str]:
    text = re.sub(r"[^a-z0-9]+", " ", str(raw or "").strip().lower()).strip()
    if not text:
        return []
    tokens = [tok for tok in text.split() if tok and tok not in _STOP_TOKENS]
    return tokens or text.split()


def _extract_player_faction(session: Mapping[str, Any]) -> str:
    extra = session.get("extra") if isinstance(session.get("extra"), Mapping) else {}
    for candidate in (
        session.get("starting_faction"),
        session.get("faction_key"),
        session.get("faction"),
        extra.get("starting_faction"),
        extra.get("faction_key"),
        extra.get("faction"),
    ):
        clean = str(candidate or "").strip().lower()
        if clean:
            return clean
    return ""


def _extract_household_keys(session: Mapping[str, Any], slot: Mapping[str, Any]) -> list[str]:
    extra = session.get("extra") if isinstance(session.get("extra"), Mapping) else {}
    keys: list[str] = []
    for candidate in (
        slot.get("household_key"),
        session.get("household_key"),
        session.get("player_household_key"),
        extra.get("household_key"),
        extra.get("player_household_key"),
        "player_household",
    ):
        clean = str(candidate or "").strip()
        if clean and clean not in keys:
            keys.append(clean)
    return keys


def _matches_faction(record: Mapping[str, Any], required_faction: str) -> bool:
    if not required_faction:
        return True
    basic = _parse_json_mapping(record.get("basic_info") or record.get("basic_info_json"))
    raw_fac = str(record.get("faction") or record.get("faction_key") or basic.get("faction") or "").strip().lower()
    if not raw_fac:
        return False
    req_norm = _slugify(required_faction)
    fac_norm = _slugify(raw_fac)
    return req_norm == fac_norm or req_norm in fac_norm or fac_norm in req_norm


def _score_candidate_for_source(
    record: Mapping[str, Any],
    *,
    source: str,
    role_hint: str,
    required_faction: str,
) -> int:
    """Score a canon roster row against slot constraints; return `0` when ineligible."""
    name = _extract_npc_name(record)
    if not name:
        return 0
    if not _matches_faction(record, required_faction):
        return 0

    basic = _parse_json_mapping(record.get("basic_info") or record.get("basic_info_json"))
    role_text = str(record.get("role") or basic.get("role") or record.get("occupation") or record.get("title") or "").strip().lower()
    hh_role_text = str(record.get("household_role") or basic.get("household_role") or "").strip().lower()
    grade_text = str(record.get("grade") or basic.get("grade") or "").strip().lower()
    club_text = str(record.get("club") or basic.get("club") or "").strip().lower()
    clique_text = str(record.get("clique") or basic.get("clique") or "").strip().lower()
    rank_text = str(record.get("rank") or record.get("division") or record.get("specialty") or "").strip().lower()
    pub_role_text = str(record.get("public_role") or "").strip().lower()

    hint_tokens = _tokenize_hint(role_hint)
    if not hint_tokens:
        return 10

    hint_phrase = " ".join(hint_tokens)
    haystack = " ".join(
        p for p in (role_text, hh_role_text, grade_text, club_text, clique_text, rank_text, pub_role_text) if p
    )
    hay_tokens = set(_tokenize_hint(haystack))

    if source == "household_family":
        expanded: set[str] = set()
        for tok in hint_tokens:
            expanded.add(tok)
            expanded.update(_KIN_SYNONYMS.get(tok, ()))
        if hint_phrase and hint_phrase in f"{hh_role_text} {role_text}":
            return 100
        overlap = len(expanded & hay_tokens)
        return 60 + overlap if overlap > 0 else 0

    if source == "school_roster":
        want_teacher = any(tok in _TEACHER_TOKENS for tok in hint_tokens)
        want_student = any(tok in _STUDENT_TOKENS for tok in hint_tokens)
        is_faculty_row = bool(hay_tokens & _TEACHER_TOKENS) or "faculty" in grade_text or "staff" in grade_text
        is_student_row = (
            "student" in role_text
            or "classmate" in role_text
            or any(grade_text.startswith(p) for p in ("year", "grade", "freshman", "sophomore", "junior", "senior"))
            or any(ch.isdigit() for ch in grade_text)
        )
        if want_teacher and not is_faculty_row:
            return 0
        if want_student and (is_faculty_row and not is_student_row):
            return 0
        if hint_phrase and hint_phrase in haystack:
            return 100
        if want_student and is_student_row:
            return 75
        if want_teacher and is_faculty_row:
            return 75
        overlap = len(set(hint_tokens) & hay_tokens)
        return 50 + overlap if overlap > 0 else 0

    if source == "agent_roster":
        if hint_phrase and hint_phrase in haystack:
            return 100
        overlap = len(set(hint_tokens) & hay_tokens)
        if overlap > 0:
            return 65 + overlap
        if any(tok in _AGENT_GENERIC_TOKENS for tok in hint_tokens):
            return 40
        return 0

    # world_roster / faction_roster
    if hint_phrase and hint_phrase in haystack:
        return 100
    overlap = len(set(hint_tokens) & hay_tokens)
    if overlap > 0:
        return 55 + overlap
    if source == "faction_roster" and required_faction:
        return 35
    return 0


def _build_npc_dict(
    record: Mapping[str, Any],
    *,
    location: str,
    stage_role: str,
    source: str,
) -> dict[str, Any]:
    name = _extract_npc_name(record)
    basic = _parse_json_mapping(record.get("basic_info") or record.get("basic_info_json"))
    appearance = _parse_json_mapping(record.get("appearance") or record.get("appearance_json"))
    traits = _parse_json_list(record.get("traits")) or _parse_json_list(basic.get("traits"))
    unlocked_traits = _parse_json_list(record.get("unlocked_traits") or record.get("unlocked_traits_json"))
    preferences = _parse_json_list(record.get("preferences") or record.get("preferences_json"))

    role = str(record.get("role") or basic.get("role") or record.get("occupation") or record.get("title") or "").strip()
    gender = str(record.get("gender") or basic.get("gender") or "").strip().lower()
    race = str(record.get("race") or basic.get("race") or "human").strip() or "human"
    grade = str(record.get("grade") or basic.get("grade") or "").strip()
    age_group = str(record.get("age_group") or basic.get("age_group") or "").strip()
    raw_age = record.get("age") if record.get("age") is not None else basic.get("age")
    has_raw_age = raw_age is not None and str(raw_age).strip() != ""
    if not age_group:
        from mechanics.characters.rosters.roster_tags import AGE_GROUP_CHILD, is_legacy_underage_numeric
        for _cand_age in (record.get("age"), basic.get("age")):
            if is_legacy_underage_numeric(_cand_age):
                age_group = AGE_GROUP_CHILD
                break
    club = str(record.get("club") or basic.get("club") or "").strip()
    clique = str(record.get("clique") or basic.get("clique") or "").strip()
    faction = str(record.get("faction") or record.get("faction_key") or basic.get("faction") or "").strip()
    npc_id = str(record.get("npc_id") or _slugify(name)).strip()
    disposition = str(record.get("disposition") or basic.get("disposition") or "").strip()
    hh_role = str(record.get("household_role") or basic.get("household_role") or "").strip()

    if role and "role" not in basic:
        basic["role"] = role
    if age_group and "age_group" not in basic:
        basic["age_group"] = age_group
    if has_raw_age:
        basic.setdefault("age", raw_age)
    if grade and "grade" not in basic:
        basic["grade"] = grade
    if gender and "gender" not in basic:
        basic["gender"] = gender
    if location:
        basic.setdefault("location", location)
    basic["met_in_person"] = True

    entry: dict[str, Any] = {
        "npc_id": npc_id,
        "name": name,
        "role": role,
        "gender": gender,
        "race": race,
        "grade": grade,
        "age_group": age_group,
        "club": club,
        "clique": clique,
        "faction": faction,
        "traits": traits,
        "unlocked_traits": unlocked_traits,
        "preferences": preferences,
        "appearance": appearance,
        "basic_info": basic,
        "disposition": disposition,
        "origin": str(record.get("origin") or source),
        "tier_status": str(record.get("tier_status") or "acquaintance"),
        "location": location,
        "status_effects": list(record.get("status_effects") or ["Present"]),
        "stage_role": stage_role,
        "attention_ring": "ring_1_primary" if stage_role in ("active_partner", "party_companion") else "ring_2_attentive",
    }
    if has_raw_age:
        entry["age"] = raw_age
    if hh_role:
        entry["household_role"] = hh_role
    return entry


def _normalize_stage_role(raw_stage_role: Any) -> str:
    sr = str(raw_stage_role or "").strip().lower()
    if sr in ("dialogue_partner", "active_partner"):
        return "active_partner"
    if sr == "party_companion":
        return "party_companion"
    return "room_bystander"


def _has_turn_zero_memory(session_id: int, npc_name: str, memory_fact: str) -> bool:
    target_norm = memory_fact.strip().lower()
    if not target_norm:
        return True
    try:
        rows = db.get_npc_memories(session_id, npc_name)
    except sqlite3.Error:
        return False
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if _coerce_int(row.get("turn_index"), -1) != 0:
            continue
        if str(row.get("memory_fact") or "").strip().lower() == target_norm:
            return True
    return False


def _record_opening_memory(
    session_id: int | None,
    npc_name: str,
    slot: Mapping[str, Any],
) -> str:
    raw_fact = str(slot.get("memory_fact") or "").strip()
    if not raw_fact:
        return ""
    clean_fact = strip_stat_and_tag_leaks(raw_fact)
    if not clean_fact:
        return ""
    if session_id is None or not npc_name:
        return clean_fact
    if _has_turn_zero_memory(session_id, npc_name, clean_fact):
        return clean_fact
    db.add_npc_memory(
        session_id,
        npc_name,
        0,
        clean_fact,
        sentiment_delta=_coerce_int(slot.get("sentiment_delta"), 0),
        importance=max(1, _coerce_int(slot.get("importance"), 2)),
        is_secret=bool(slot.get("is_secret", False)),
        emotional_tone=str(slot.get("emotional_tone") or "").strip(),
        open_thread=strip_stat_and_tag_leaks(str(slot.get("open_thread") or "").strip()),
    )
    return clean_fact


def _spawn_fallback_npc(
    session: dict[str, Any],
    role_title: str,
    location: str,
    *,
    session_id: int | None,
) -> dict[str, Any] | None:
    clean_role = str(role_title or "").replace("_", " ").strip()
    if not clean_role:
        return None
    # Lazy import avoids circular dependency between Layer-2 hooks and Layer-3 stage_manager.
    from game_engine.npcs.stage_manager import _spawn_canonical_role_npc_pre_turn

    spawned = _spawn_canonical_role_npc_pre_turn(
        session,
        clean_role,
        location or "",
        persist_db=session_id is not None,
    )
    return dict(spawned) if isinstance(spawned, Mapping) and _extract_npc_name(spawned) else None


def _is_student_record(record: Mapping[str, Any]) -> bool:
    """Return True for school-roster or active high-school student records."""
    origin = str(record.get("origin") or "").strip().lower()
    if origin == "school_roster":
        return True
    basic = _parse_json_mapping(record.get("basic_info") or record.get("basic_info_json"))
    shift_profile = str(record.get("shift_profile") or basic.get("shift_profile") or "").strip().lower()
    if shift_profile == "student":
        return True
    role_low = str(record.get("role") or basic.get("role") or record.get("occupation") or "").strip().lower()
    grade_low = str(record.get("grade") or basic.get("grade") or "").strip().lower()
    if grade_low in ("freshman", "sophomore", "junior", "senior", "student"):
        return True
    if any(tok in role_low for tok in ("student", "classmate", "class representative")):
        return True
    age_low = str(record.get("age_group") or basic.get("age_group") or "").strip().lower()
    if age_low == "teen" and (record.get("club") or basic.get("club")):
        if not any(tok in role_low for tok in ("teacher", "professor", "faculty", "principal", "counselor", "agent", "operative")):
            return True
    return False


def _matches_enclave_species(record: Mapping[str, Any], allowed_species: set[str]) -> bool:
    """Return True when a candidate's race matches at least one allowed enclave species entry."""
    if not allowed_species:
        return True
    basic = _parse_json_mapping(record.get("basic_info") or record.get("basic_info_json"))
    raw_race = str(record.get("race") or basic.get("race") or "").strip().lower()
    if not raw_race:
        return False
    race_base = raw_race.split(":", 1)[0].strip()
    race_norm = raw_race.replace("_", " ").replace(":", " ")
    for sp in allowed_species:
        sp_clean = sp.strip().lower()
        if not sp_clean:
            continue
        if raw_race == sp_clean or race_base == sp_clean or sp_clean in race_norm:
            return True
        if sp_clean.replace("_", " ") in race_norm:
            return True
    return False


def _is_eligible_for_isolated_enclave(
    record: Mapping[str, Any],
    *,
    enclave_village_key: str,
    enclave_species: set[str],
    realm_id: str,
    nodes_by_id: Mapping[str, Mapping[str, Any]],
) -> bool:
    """Reject cross-realm, student, agency, or off-species candidates for isolated/hidden enclaves."""
    basic = _parse_json_mapping(record.get("basic_info") or record.get("basic_info_json"))
    origin = str(record.get("origin") or "").strip().lower()
    rec_village = str(record.get("folklore_village") or basic.get("folklore_village") or basic.get("veil_village_key") or "").strip().lower()
    is_folklore_tagged = bool(
        record.get("is_folklore_villager")
        or basic.get("is_folklore_villager")
        or str(record.get("anomalous_npc_tag") or basic.get("anomalous_npc_tag") or "").strip().lower() in ("folklore_villager", "folklore_local")
        or rec_village
    )
    if enclave_village_key and rec_village and rec_village != enclave_village_key and enclave_village_key not in ("crossroads",):
        return False
    if origin in ("school_roster", "town_roster", "agent_roster", "campus_seed") and not is_folklore_tagged:
        return False
    if _is_student_record(record) and not is_folklore_tagged:
        return False
    if realm_id and nodes_by_id:
        from mechanics.world.locations.realms import get_node_realm_id_in_memory

        for loc_key in ("workplace_node_id", "home_node_id"):
            loc_val = str(record.get(loc_key) or basic.get(loc_key) or "").strip()
            if loc_val and loc_val in nodes_by_id:
                cand_realm = get_node_realm_id_in_memory(loc_val, nodes_by_id)
                if cand_realm and cand_realm != realm_id:
                    return False
            elif loc_val and not is_folklore_tagged and any(tok in loc_val.lower() for tok in ("campus", "academy", "school", "city center", "downtown")):
                return False
    if enclave_species and not _matches_enclave_species(record, enclave_species):
        return False
    return True


def _resolve_hook_node_demographic_context(
    session_id: int | None,
    hook_ctx: Mapping[str, Any],
    location: str,
    scen_key: str,
) -> dict[str, Any]:
    """Compute enclave isolation and campus flags for the hook's target location."""
    from mechanics.world.locations.realms import get_node_hierarchy_roles_in_memory
    from mechanics.world.presence.world_schedule import is_campus_node_or_location
    from mechanics.world.venues.slot_resolver import resolve_zone_demographic_policy
    from mechanics.world.venues.venue_templates import parse_node_state

    nodes_by_id: dict[str, dict[str, Any]] = {}
    target_node: dict[str, Any] | None = None
    zone_node: dict[str, Any] | None = None
    realm_node: dict[str, Any] | None = None
    if session_id is not None:
        raw_nodes = db.get_session_world_nodes(session_id) or []
        nodes_by_id = {
            str(n.get("node_id") or "").strip(): dict(n)
            for n in raw_nodes
            if isinstance(n, Mapping) and n.get("node_id")
        }
        cand_nid = str(hook_ctx.get("location_node_id") or "").strip()
        if not cand_nid and location:
            cand_nid = str(db.resolve_node_id_from_location(session_id, location) or "").strip()
        if cand_nid and cand_nid in nodes_by_id:
            target_node = nodes_by_id[cand_nid]
            hier = get_node_hierarchy_roles_in_memory(cand_nid, nodes_by_id)
            zone_node = hier.get("zone")
            realm_node = hier.get("realm")
    demo_policy = resolve_zone_demographic_policy(zone_node, realm_node=realm_node, scen_key=scen_key)
    z_state = parse_node_state(zone_node) if isinstance(zone_node, Mapping) else {}
    is_isolated_enclave = not bool(demo_policy.get("npc_spillover", True))
    enclave_species = {str(s).strip().lower() for s in (demo_policy.get("species_pool") or ()) if str(s or "").strip()}
    enclave_village_key = str(z_state.get("veil_village_key") or demo_policy.get("pool_key") or "").strip().lower()
    if enclave_village_key == "default":
        enclave_village_key = ""
    realm_id = str((realm_node or {}).get("node_id") or "").strip()
    is_campus_location = is_campus_node_or_location(
        target_node,
        nodes_by_id.get(str((target_node or {}).get("parent_id") or "").strip()) if target_node else None,
        location_str=location,
        session_id=session_id,
        scen_key=scen_key,
    )
    return {
        "nodes_by_id": nodes_by_id,
        "target_node": target_node,
        "zone_node": zone_node,
        "realm_node": realm_node,
        "realm_id": realm_id,
        "is_isolated_enclave": is_isolated_enclave,
        "enclave_species": enclave_species,
        "enclave_village_key": enclave_village_key,
        "is_campus_location": is_campus_location,
    }


def bind_hook_cast(
    session: dict[str, Any],
    hook_ctx: Mapping[str, Any],
    *,
    location: str,
    scen_key: str,
) -> list[HookCastBinding]:
    """Bind canon roster NPCs (with lazy role fallback) and Turn-0 NPC memories for a hook.

    Cascade order when resolving each `cast_slots` entry:
    requested `source` first, then `household_family` -> `school_roster` -> `agent_roster`
    -> `world_roster` -> lazy `_spawn_canonical_role_npc_pre_turn` fallback.
    """
    if not isinstance(hook_ctx, Mapping):
        return []

    session_id = _coerce_positive_int(session.get("id")) if isinstance(session, Mapping) else None
    eff_scen = str(scen_key or session.get("scenario") or "").strip()
    time_slot = str(session.get("time_slot") or "morning").strip() or "morning"
    player_faction = _extract_player_faction(session)

    curr_npcs: list[Any] = list(session.get("current_npcs") or [])
    existing_by_name: dict[str, dict[str, Any]] = {}
    existing_index_by_name: dict[str, int] = {}
    existing_names: set[str] = set()
    occupied_slugs: set[str] = set()

    for pos, npc in enumerate(curr_npcs):
        nm = _extract_npc_name(npc)
        if not nm:
            continue
        low = nm.lower()
        existing_names.add(low)
        if isinstance(npc, Mapping):
            existing_by_name[low] = npc if isinstance(npc, dict) else dict(npc)
            existing_index_by_name[low] = pos
            mb = npc.get("micro_blocking")
            if isinstance(mb, Mapping) and mb.get("anchor_prop_slug"):
                occupied_slugs.add(str(mb["anchor_prop_slug"]))

    raw_slots = hook_ctx.get("cast_slots")
    slots: list[dict[str, Any]] = []
    if isinstance(raw_slots, Sequence) and not isinstance(raw_slots, (str, bytes)):
        slots = [dict(s) for s in raw_slots if isinstance(s, Mapping)]

    if not slots:
        raw_roles = hook_ctx.get("scheduled_roles")
        if isinstance(raw_roles, Sequence) and not isinstance(raw_roles, (str, bytes)):
            for role_title in raw_roles:
                clean_role = str(role_title or "").strip()
                if clean_role:
                    slots.append(
                        {
                            "source": "role_fallback",
                            "fallback_role": clean_role,
                            "stage_role": "room_bystander",
                        }
                    )

    if not slots:
        return []

    roster_cache: dict[str, list[dict[str, Any]]] = {}
    demo_ctx = _resolve_hook_node_demographic_context(session_id, hook_ctx, location, eff_scen)
    is_isolated_enclave = bool(demo_ctx["is_isolated_enclave"])
    enclave_species = demo_ctx["enclave_species"]
    enclave_village_key = demo_ctx["enclave_village_key"]
    target_realm_id = demo_ctx["realm_id"]
    nodes_by_id = demo_ctx["nodes_by_id"]
    is_campus_location = bool(demo_ctx["is_campus_location"])

    def _load_roster(source_key: str, slot: Mapping[str, Any]) -> list[dict[str, Any]]:
        if session_id is None:
            return []
        if source_key == "folklore_roster":
            if "folklore_roster" not in roster_cache:
                raw_fk = session.get("folklore_villager_roster") if isinstance(session, Mapping) else None
                if raw_fk is None:
                    sess_meta = db.get_session_meta(session_id) or {}
                    raw_fk = sess_meta.get("folklore_villager_roster")
                members = [dict(r) for r in (raw_fk or []) if isinstance(r, Mapping)]
                roster_cache["folklore_roster"] = members
            return roster_cache["folklore_roster"]
        if source_key == "household_family":
            hh_keys = _extract_household_keys(session, slot)
            cache_k = "household_family:" + "|".join(hh_keys)
            if cache_k not in roster_cache:
                members: list[dict[str, Any]] = []
                for hh_key in hh_keys:
                    hh = db.get_household_by_key(session_id, hh_key)
                    if isinstance(hh, Mapping) and hh.get("id"):
                        members.extend(
                            dict(m) for m in (db.get_household_members(int(hh["id"])) or []) if isinstance(m, Mapping)
                        )
                roster_cache[cache_k] = members
            return roster_cache[cache_k]
        if source_key == "school_roster":
            if source_key not in roster_cache:
                roster_cache[source_key] = [
                    dict(r) for r in (db.get_school_roster(session_id) or []) if isinstance(r, Mapping)
                ]
            return roster_cache[source_key]
        if source_key == "agent_roster":
            if source_key not in roster_cache:
                roster_cache[source_key] = [
                    dict(r) for r in (db.get_anomalous_agent_roster(session_id) or []) if isinstance(r, Mapping)
                ]
            return roster_cache[source_key]
        if source_key in ("world_roster", "faction_roster"):
            if "world_roster" not in roster_cache:
                roster_cache["world_roster"] = [
                    dict(r)
                    for r in (db.get_world_roster(session_id, include_legacy_rosters=True) or [])
                    if isinstance(r, Mapping)
                ]
            return roster_cache["world_roster"]
        return []

    bindings: list[HookCastBinding] = []
    bound_names: set[str] = set()
    mutated_npcs = False

    def _hydrate_existing_micro_blocking(low_name: str, npc_entry: dict[str, Any], stage_role: str) -> dict[str, Any]:
        nonlocal mutated_npcs
        raw_mb = npc_entry.get("micro_blocking")
        micro = dict(raw_mb) if isinstance(raw_mb, Mapping) and raw_mb else {}
        changed = False
        if not micro:
            micro = derive_initial_micro_blocking(
                npc_entry,
                current_location=location,
                time_slot=time_slot,
                stage_role=stage_role,
                occupied_slugs=occupied_slugs,
            )
            npc_entry["micro_blocking"] = dict(micro)
            changed = True
        spot_val = str(micro.get("spot_and_posture") or "")
        prop_val = str(micro.get("active_prop") or "")
        if not npc_entry.get("spot_and_posture") and spot_val:
            npc_entry["spot_and_posture"] = spot_val
            changed = True
        if not npc_entry.get("active_prop") and prop_val:
            npc_entry["active_prop"] = prop_val
            changed = True
        if micro.get("anchor_prop_slug"):
            occupied_slugs.add(str(micro["anchor_prop_slug"]))
        if changed:
            idx_pos = existing_index_by_name.get(low_name)
            if idx_pos is not None:
                curr_npcs[idx_pos] = npc_entry
            existing_by_name[low_name] = npc_entry
            mutated_npcs = True
        return micro

    for idx, slot in enumerate(slots):
        requested_source = str(slot.get("source") or "role_fallback").strip().lower()
        role_hint = str(slot.get("role_hint") or "").strip()
        fallback_role = str(slot.get("fallback_role") or role_hint or "").strip()
        eff_stage_role = _normalize_stage_role(slot.get("stage_role"))
        raw_fac_match = str(slot.get("faction_match") or "").strip().lower()
        if raw_fac_match == "same_as_player":
            required_faction = player_faction
        elif raw_fac_match:
            required_faction = raw_fac_match
        else:
            required_faction = ""

        matched_row: dict[str, Any] | None = None
        matched_source = "role_fallback"
        spawned_fallback = False

        if requested_source != "role_fallback":
            hint_toks_low = set(_tokenize_hint(role_hint))
            wants_school_role = bool(hint_toks_low & (_STUDENT_TOKENS | _TEACHER_TOKENS))
            cascade: list[str] = []
            if is_isolated_enclave:
                cascade.extend(["folklore_roster", "world_roster"])
            else:
                if requested_source == "faction_roster":
                    cascade.extend(["faction_roster", "agent_roster"])
                elif requested_source in _ROSTER_CASCADE_ORDER:
                    cascade.append(requested_source)
                for src in _ROSTER_CASCADE_ORDER:
                    if src not in cascade:
                        if not is_campus_location and not wants_school_role and src == "school_roster":
                            continue
                        cascade.append(src)

            for src in cascade:
                candidates = _load_roster(src, slot)
                if not candidates:
                    continue
                best_score = 0
                best_row: dict[str, Any] | None = None
                req_fac = required_faction if src in ("agent_roster", "faction_roster") or (src == "world_roster" and required_faction) else ""
                for cand in candidates:
                    cand_name = _extract_npc_name(cand)
                    if not cand_name or cand_name.lower() in bound_names:
                        continue
                    if is_isolated_enclave and not _is_eligible_for_isolated_enclave(
                        cand,
                        enclave_village_key=enclave_village_key,
                        enclave_species=enclave_species,
                        realm_id=target_realm_id,
                        nodes_by_id=nodes_by_id,
                    ):
                        continue
                    if (
                        not is_isolated_enclave
                        and not is_campus_location
                        and src == "world_roster"
                        and not wants_school_role
                        and _is_student_record(cand)
                    ):
                        continue
                    score = _score_candidate_for_source(
                        cand,
                        source=src,
                        role_hint=role_hint,
                        required_faction=req_fac,
                    )
                    if score > best_score:
                        best_score = score
                        best_row = cand
                if best_row is not None:
                    matched_row = best_row
                    matched_source = src
                    break

        if matched_row is not None:
            npc_name = _extract_npc_name(matched_row)
            low_name = npc_name.lower()
            if low_name in existing_by_name:
                npc_entry = existing_by_name[low_name]
                micro = _hydrate_existing_micro_blocking(low_name, npc_entry, eff_stage_role)
            else:
                npc_entry = _build_npc_dict(
                    matched_row,
                    location=location,
                    stage_role=eff_stage_role,
                    source=matched_source,
                )
                micro = derive_initial_micro_blocking(
                    npc_entry,
                    current_location=location,
                    time_slot=time_slot,
                    stage_role=eff_stage_role,
                    occupied_slugs=occupied_slugs,
                )
                npc_entry["micro_blocking"] = dict(micro)
                npc_entry["spot_and_posture"] = str(micro.get("spot_and_posture") or "")
                npc_entry["active_prop"] = str(micro.get("active_prop") or "")
                if micro.get("anchor_prop_slug"):
                    occupied_slugs.add(str(micro["anchor_prop_slug"]))
                existing_index_by_name[low_name] = len(curr_npcs)
                curr_npcs.append(npc_entry)
                existing_names.add(low_name)
                existing_by_name[low_name] = npc_entry
                mutated_npcs = True
        else:
            spawned = _spawn_fallback_npc(session, fallback_role, location, session_id=session_id)
            if spawned is None:
                continue
            npc_name = _extract_npc_name(spawned)
            low_name = npc_name.lower()
            if low_name in bound_names:
                continue
            spawned_fallback = True
            matched_source = "role_fallback"
            if low_name in existing_by_name:
                npc_entry = existing_by_name[low_name]
                micro = _hydrate_existing_micro_blocking(low_name, npc_entry, eff_stage_role)
            else:
                npc_entry = spawned
                npc_entry["stage_role"] = eff_stage_role
                npc_entry["attention_ring"] = (
                    "ring_1_primary" if eff_stage_role in ("active_partner", "party_companion") else "ring_2_attentive"
                )
                micro = derive_initial_micro_blocking(
                    npc_entry,
                    current_location=location,
                    time_slot=time_slot,
                    stage_role=eff_stage_role,
                    occupied_slugs=occupied_slugs,
                )
                npc_entry["micro_blocking"] = dict(micro)
                npc_entry["spot_and_posture"] = str(micro.get("spot_and_posture") or "")
                npc_entry["active_prop"] = str(micro.get("active_prop") or "")
                if micro.get("anchor_prop_slug"):
                    occupied_slugs.add(str(micro["anchor_prop_slug"]))
                existing_index_by_name[low_name] = len(curr_npcs)
                curr_npcs.append(npc_entry)
                existing_names.add(low_name)
                existing_by_name[low_name] = npc_entry
                mutated_npcs = True

        bound_names.add(npc_name.lower())
        mem_fact = _record_opening_memory(session_id, npc_name, slot)
        npc_role = str(npc_entry.get("role") or fallback_role or "").strip()
        is_child_npc = bool(is_child_record(npc_entry, scen_key=eff_scen))

        bindings.append(
            HookCastBinding(
                slot_index=idx,
                source=matched_source,
                npc_name=npc_name,
                role=npc_role,
                stage_role=eff_stage_role,
                memory_fact=mem_fact,
                spawned_fallback=spawned_fallback,
                is_child=is_child_npc,
                micro_blocking=dict(micro),
            )
        )

    if mutated_npcs and isinstance(session, dict):
        session["current_npcs"] = curr_npcs
        if session_id is not None:
            db.update_session_npcs(session_id, curr_npcs)

    return bindings


__all__ = ["bind_hook_cast"]
