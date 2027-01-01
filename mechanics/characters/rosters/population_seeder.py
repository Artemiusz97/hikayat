"""
Procedural World Population Seeder & Stage-1 Hydration Engine.

Implements:
- Stage 0 (`ensure_world_population_seeded`): Zero-LLM venue-slot cutover seeder for
  new campaigns across `anomalous_incursions`, `anomalous_high_school`, and
  `high_school_drama`, eagerly populating non-hidden `agency_*` support wings and
  `school_staff_room` faculty/admin slots via `ensure_venue_staff_seeded()` without
  inserting legacy `population_catalog.py` / `town_roster.py` rows.
- Stage 1 (`hydrate_roster_npc_on_scene`): Lazy zero-LLM procedural generation of
  full appearance, traits, likes/dislikes, quirks, and drives the first time a
  `seeded` NPC shares a scene with the player.

Legacy hardcoded `population_catalog.py` helpers remain importable strictly for
read-only inspection and backwards compatibility with pre-cutover saves.
"""
from __future__ import annotations

import hashlib
import random
import sqlite3
from typing import Any, Mapping, Sequence

import db
from db.social.roster_adapters import parse_json_dict, slugify_npc_id
from content import namegen
from content import scenario_data
from mechanics.characters.rosters.population_catalog import (
    ANOMALOUS_CIVIC_STAFF,
    ANOMALOUS_COHABITING_AND_TIE_SPECS,
    ANOMALOUS_DISTRICT_MERCHANTS,
    ANOMALOUS_HIDDEN_SECRETS,
    ANOMALOUS_PEDESTRIAN_ARCHETYPES,
    ANOMALOUS_STREET_VENDORS,
    HS_COHABITING_AND_TIE_SPECS,
    HS_EXTRA_CAMPUS_TEMPLATES,
    HS_EXTRA_TOWN_MERCHANTS_AND_VENDORS,
    HS_HIDDEN_SECRETS,
    HS_TOWN_PEDESTRIAN_ARCHETYPES,
    ROLE_DRIVE_POOLS,
    ROLE_QUIRK_POOLS,
)
from mechanics.attributes import generate_npc_intrinsic_profile
from mechanics.characters.rosters.roster_tags import (
    LONG_LIVED_RACE_TOKENS,
    derive_age_group,
    normalize_age_group,
)
from mechanics.characters.rosters.town_roster import remap_town_node_for_scenario

_AHS_CAMPUS_LEAF_REMAP: dict[str, str] = {
    "loc_homeroom": "loc_school_academic",
    "loc_freshman_class": "loc_school_academic",
    "loc_sophomore_class": "loc_school_academic",
    "loc_junior_class": "loc_school_academic",
    "loc_senior_class": "loc_school_academic",
    "loc_library": "loc_school_academic",
    "loc_science_lab": "loc_school_academic",
    "loc_staff_room": "loc_school_academic",
    "loc_entrance_foyer": "loc_school_academic",
    "loc_school_hallway": "loc_school_academic",
    "loc_school_rooftop": "loc_school_academic",
    "loc_sports_field": "loc_school_athletics",
    "loc_gymnasium": "loc_school_athletics",
    "loc_pool": "loc_school_athletics",
    "loc_martial_arts_dojo": "loc_school_athletics",
    "loc_behind_gym_sheds": "loc_school_athletics",
    "loc_vending_pavilion": "loc_school_athletics",
    "loc_courtyard": "loc_school_courtyard",
    "loc_greenhouse": "loc_school_courtyard",
    "loc_student_council": "loc_student_council_facility",
    "loc_auditorium_stage": "loc_drama_club_facility",
    "loc_drama_club": "loc_drama_club_facility",
    "loc_clubroom_corridor": "loc_school_clubs",
    "loc_gaming_clubroom": "loc_school_clubs",
    "loc_broadcasting_room": "loc_school_clubs",
    "loc_fine_arts_studio": "loc_school_clubs",
    "loc_old_east_music_room": "loc_school_clubs",
    "loc_delinquent_boiler_den": "loc_school_clubs",
    "loc_cafeteria": "sub_school_cafeteria",
    "loc_school_gate": "sub_school_gate",
}

_CULTURE_WEIGHTS_BY_HINT: dict[str, dict[str, float]] = {
    "east_asian": {"east_asian": 1.0},
}


def is_population_seeding_supported(scen_key: str) -> bool:
    """Returns True strictly for Anomalous Incursions, High School Drama, and AHS scenarios."""
    clean = str(scen_key or "").strip().lower()
    if not clean:
        return False
    return bool(
        scenario_data.is_anomalous_incursions_scenario(clean)
        or scenario_data.is_high_school_scenario(clean)
        or scenario_data.is_anomalous_high_school_scenario(clean)
    )


def _deterministic_idx(seed_text: str, pool_len: int) -> int:
    if pool_len <= 0:
        return 0
    digest = hashlib.md5(seed_text.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % pool_len


def _evenly_sampled_slice(items: tuple[dict[str, Any], ...], target_count: int) -> tuple[dict[str, Any], ...]:
    total = len(items)
    if target_count >= total or target_count <= 0:
        return items if target_count > 0 else ()
    return tuple(
        items[i]
        for i in range(total)
        if ((i + 1) * target_count) // total > (i * target_count) // total
    )


_SFW_NODE_REMAP: dict[str, str] = {
    "loc_nightclub": "loc_city_square",
    "loc_adult_store": "loc_clothing_store",
    "loc_love_hotel": "loc_local_park",
}

_SFW_ROLE_REMAP: dict[str, str] = {
    "Adult Boutique Window Shopper": "Fashion Boutique Window Shopper",
    "Nightclub Sound Mixer": "Livehouse Sound Mixer",
}


def _remap_node_for_scenario(node_id: str, scen_key: str) -> str:
    nid = str(node_id or "").strip()
    if not nid:
        return ""
    if not scenario_data.is_nsfw_scenario(scen_key) and nid in _SFW_NODE_REMAP:
        nid = _SFW_NODE_REMAP[nid]
    if scenario_data.is_anomalous_high_school_scenario(scen_key):
        if nid in _AHS_CAMPUS_LEAF_REMAP:
            return _AHS_CAMPUS_LEAF_REMAP[nid]
        return remap_town_node_for_scenario(nid, scen_key)
    return nid


def _select_catalog_and_ties(
    scen_key: str,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], list[tuple[str, str, str, str]]]:
    """Selects deterministic skeleton catalog, hidden secrets map, and tie specs for `scen_key`."""
    is_ahs = scenario_data.is_anomalous_high_school_scenario(scen_key)
    is_anom = scenario_data.is_anomalous_incursions_scenario(scen_key)
    is_hs = scenario_data.is_high_school_scenario(scen_key)

    if is_ahs:
        # 52 + 32 + 6 + 26 + 14 + 44 = 174 world_roster additions (+ ~136 school_directory = ~310 total)
        youth_peers = [p for p in HS_TOWN_PEDESTRIAN_ARCHETYPES if p.get("grade") == "Youth Peer"]
        metro_peds = list(_evenly_sampled_slice(ANOMALOUS_PEDESTRIAN_ARCHETYPES, 44))
        templates = (
            list(ANOMALOUS_DISTRICT_MERCHANTS)
            + list(ANOMALOUS_CIVIC_STAFF)
            + list(ANOMALOUS_STREET_VENDORS)
            + list(HS_EXTRA_CAMPUS_TEMPLATES)
            + youth_peers
            + metro_peds
        )
        secrets = {**ANOMALOUS_HIDDEN_SECRETS, **HS_HIDDEN_SECRETS}
        ties = list(ANOMALOUS_COHABITING_AND_TIE_SPECS) + list(HS_COHABITING_AND_TIE_SPECS)
        return templates, secrets, ties

    if is_anom:
        # 52 + 32 + 6 + 102 = 192 world_roster (+ 48 Special Agents = 240 total)
        templates = (
            list(ANOMALOUS_DISTRICT_MERCHANTS)
            + list(ANOMALOUS_CIVIC_STAFF)
            + list(ANOMALOUS_STREET_VENDORS)
            + list(ANOMALOUS_PEDESTRIAN_ARCHETYPES)
        )
        return templates, dict(ANOMALOUS_HIDDEN_SECRETS), list(ANOMALOUS_COHABITING_AND_TIE_SPECS)

    if is_hs:
        # 26 + 15 + 46 = 87 world_roster (+ ~94 school_directory = ~181 total)
        templates = (
            list(HS_EXTRA_CAMPUS_TEMPLATES)
            + list(HS_EXTRA_TOWN_MERCHANTS_AND_VENDORS)
            + list(HS_TOWN_PEDESTRIAN_ARCHETYPES)
        )
        return templates, dict(HS_HIDDEN_SECRETS), list(HS_COHABITING_AND_TIE_SPECS)

    return [], {}, []


def _resolve_player_gender(conn: sqlite3.Connection, session: Mapping[str, Any] | None, sid: int) -> str:
    if isinstance(session, Mapping) and session.get("player_gender"):
        return str(session.get("player_gender") or "")
    try:
        sess_row = conn.execute("SELECT user_id FROM sessions WHERE id = ? LIMIT 1", (sid,)).fetchone()
        if sess_row and sess_row["user_id"]:
            ch_row = conn.execute(
                "SELECT gender FROM characters WHERE user_id = ? LIMIT 1",
                (int(sess_row["user_id"]),),
            ).fetchone()
            if ch_row and ch_row["gender"]:
                return str(ch_row["gender"] or "")
    except sqlite3.OperationalError:
        pass
    return ""


def _collect_existing_collision_sets(
    conn: sqlite3.Connection,
    sid: int,
) -> tuple[set[str], set[str], dict[str, dict[str, str]]]:
    """Collects already-present npc_ids, names, and `slot_id -> {name, npc_id}` mappings."""
    seen_ids: set[str] = set()
    seen_names: set[str] = set()
    slot_to_info: dict[str, dict[str, str]] = {}

    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='world_roster' LIMIT 1").fetchone():
        for sql in db.WORLD_ROSTER_V54_DDL:
            conn.execute(sql)
    for row in conn.execute(
        "SELECT npc_id, name, basic_info_json FROM world_roster WHERE session_id = ?",
        (sid,),
    ).fetchall():
        nid = str(row["npc_id"] or "").strip()
        nm = str(row["name"] or "").strip()
        if nid:
            seen_ids.add(nid.lower())
        if nm:
            seen_names.add(nm.lower())
        b_info = parse_json_dict(row["basic_info_json"])
        slot_key = str(b_info.get("population_slot_id") or "").strip()
        if slot_key and nm:
            slot_to_info[slot_key] = {"name": nm, "npc_id": nid}

    for sql in (
        "SELECT name FROM school_directory WHERE session_id = ?",
        "SELECT name FROM contacts WHERE session_id = ?",
        "SELECT name FROM lorebook WHERE session_id = ? AND entity_type = 'person'",
    ):
        try:
            for row in conn.execute(sql, (sid,)).fetchall():
                nm = str(row["name"] or "").strip()
                if nm:
                    seen_names.add(nm.lower())
        except sqlite3.OperationalError:
            pass

    return seen_ids, seen_names, slot_to_info


def _build_family_metadata(
    tie_specs: list[tuple[str, str, str, str]],
) -> tuple[dict[str, str], dict[str, str]]:
    """Maps `slot_id -> family_group_key` (surname sharing) and `slot_id -> shared_residence_group`."""
    family_group_by_slot: dict[str, str] = {}
    residence_group_by_slot: dict[str, str] = {}

    for slot_a, slot_b, tie_type, res_group in tie_specs:
        if res_group:
            residence_group_by_slot[slot_a] = res_group
            residence_group_by_slot[slot_b] = res_group
        if tie_type in ("married", "sibling"):
            grp_a = family_group_by_slot.get(slot_a)
            grp_b = family_group_by_slot.get(slot_b)
            fam_grp = grp_a or grp_b or f"fam_{slot_a}"
            family_group_by_slot[slot_a] = fam_grp
            family_group_by_slot[slot_b] = fam_grp

    return family_group_by_slot, residence_group_by_slot


def _generate_unique_identity(
    *,
    slot_id: str,
    scen_key: str,
    gender_hint: str,
    culture_hint: str,
    player_gender: str,
    rng: random.Random,
    seen_ids: set[str],
    seen_names: set[str],
    shared_surname: str = "",
) -> tuple[str, str]:
    resolved_gender = str(gender_hint or "").strip()
    if not resolved_gender:
        resolved_gender = scenario_data.resolve_scenario_npc_gender(
            scen_key,
            player_gender_or_char=player_gender,
            rng=rng,
        )
    c_weights = _CULTURE_WEIGHTS_BY_HINT.get(culture_hint) if culture_hint else None

    for attempt in range(20):
        seed_val = f"{scen_key}:{slot_id}:{attempt}"
        if shared_surname:
            candidate = namegen.generate_person_name_with_surname(
                shared_surname,
                scenario=scen_key,
                gender=resolved_gender,
                culture_weights=c_weights,
                player_gender=player_gender,
                seed=seed_val,
            )
        else:
            prof = namegen.generate_npc_profile(
                scenario=scen_key,
                gender=resolved_gender,
                player_gender=player_gender,
                culture_weights=c_weights,
                rng=rng,
            )
            candidate = str(prof.get("name") or "").strip()
            resolved_gender = str(prof.get("gender") or resolved_gender)

        clean_name = " ".join(candidate.split()).strip()
        slug = slugify_npc_id(clean_name)
        if clean_name and slug and clean_name.lower() not in seen_names and slug.lower() not in seen_ids:
            seen_names.add(clean_name.lower())
            seen_ids.add(slug.lower())
            return clean_name, resolved_gender

    # Guaranteed deterministic suffix-free or numeric-free fallback via middle initial
    base_name = namegen.generate_person_name(scenario=scen_key, gender=resolved_gender, rng=rng)
    for letter in "ABCDEFGHJKLMNPQRSTUVWXYZ":
        cand = f"{base_name} {letter}."
        slug = slugify_npc_id(cand)
        if cand.lower() not in seen_names and slug.lower() not in seen_ids:
            seen_names.add(cand.lower())
            seen_ids.add(slug.lower())
            return cand, resolved_gender
    return f"{base_name} {slot_id[-4:]}", resolved_gender


def _build_skeleton_payload(
    tmpl: dict[str, Any],
    *,
    scen_key: str,
    full_name: str,
    gender: str,
    race: str,
    secrets_map: dict[str, dict[str, Any]],
    res_group: str,
    cohabitant_home_nodes: dict[str, str],
    world_seed: int | None = None,
) -> dict[str, Any]:
    slot_id = str(tmpl["slot_id"])
    origin = str(tmpl.get("origin") or "roaming_citizen")
    workplace = _remap_node_for_scenario(str(tmpl.get("workplace_node_id") or ""), scen_key)
    hangout = _remap_node_for_scenario(str(tmpl.get("hangout_node_id") or ""), scen_key)
    raw_home = _remap_node_for_scenario(str(tmpl.get("home_node_id") or ""), scen_key)
    if res_group:
        if not raw_home:
            raw_home = cohabitant_home_nodes.setdefault(res_group, f"sub_npc_res_hh_{res_group}")
        else:
            cohabitant_home_nodes.setdefault(res_group, raw_home)
    home_node = raw_home or workplace

    roaming_route = list(dict.fromkeys(
        n for n in (_remap_node_for_scenario(s, scen_key) for s in (tmpl.get("roaming_route") or ())) if n
    ))
    weekend_route = list(dict.fromkeys(
        n for n in (_remap_node_for_scenario(s, scen_key) for s in (tmpl.get("weekend_route") or ())) if n
    ))
    raw_role = str(tmpl.get("role") or "")
    eff_role = raw_role if scenario_data.is_nsfw_scenario(scen_key) else _SFW_ROLE_REMAP.get(raw_role, raw_role)

    part_time_shift = tmpl.get("part_time_shift")
    if isinstance(part_time_shift, dict):
        part_time_shift = {
            **part_time_shift,
            "venue_node_id": _remap_node_for_scenario(str(part_time_shift.get("venue_node_id") or ""), scen_key),
        }

    grade = str(tmpl.get("grade") or "")
    if origin == "campus_seed" and grade != "Staff":
        social_role_type = "student_peer"
    elif grade == "Youth Peer":
        social_role_type = "contemporary"
    elif grade == "Staff":
        social_role_type = "faculty_staff"
    else:
        social_role_type = "civilian_resident"
    age_group = normalize_age_group(tmpl.get("age_group")) or derive_age_group(
        grade=grade,
        role=eff_role,
        social_role_type=social_role_type,
        scen_key=scen_key,
    )

    m_arch = str(tmpl.get("merchant_archetype") or "").strip()
    m_arches = [m_arch] if m_arch else []
    is_anom_family = (
        scenario_data.is_anomalous_incursions_scenario(scen_key)
        or scenario_data.is_anomalous_high_school_scenario(scen_key)
    )

    basic_info: dict[str, Any] = {
        "population_slot_id": slot_id,
        "zone_id": str(tmpl.get("zone_id") or ""),
        "role": eff_role,
        "occupation": eff_role,
        "age_group": age_group,
        "grade": grade,
        "club": str(tmpl.get("club") or ""),
        "social_role_type": social_role_type,
        "merchant_archetype": m_arch,
        "merchant_archetypes": m_arches,
        "folklore_pool": str(tmpl.get("folklore_pool") or ""),
        "nocturnal": bool(tmpl.get("nocturnal")),
        "closes_at_22": bool(tmpl.get("closes_at_22")),
        "closes_at_20": bool(tmpl.get("closes_at_20")),
        "is_24h_station": bool(tmpl.get("is_24h_station")),
        "is_truant_peer": bool(tmpl.get("is_truant_peer")),
        "is_contraband_peddler": bool(tmpl.get("is_contraband_peddler")),
        "nsfw_venue": bool(tmpl.get("nsfw_venue")),
        "weekend_route": weekend_route,
        "part_time_shift": part_time_shift,
        "shared_residence_group": res_group,
        "visual_hydrated": False,
    }
    if is_anom_family:
        basic_info["anomalous_npc_tag"] = "civilian"

    secret_spec = secrets_map.get(slot_id)
    if isinstance(secret_spec, dict):
        basic_info["hidden_secret"] = str(secret_spec.get("hidden_secret") or "")
        basic_info["hidden_secret_telltale"] = str(secret_spec.get("telltale_key") or "micro_telltale")
        basic_info["hidden_awakened"] = bool(secret_spec.get("hidden_awakened", False))
        basic_info["secret_faction"] = str(secret_spec.get("secret_faction") or "")
        basic_info["hidden_secret_revealed"] = False

    if world_seed is not None:
        basic_info["intrinsic_profile"] = generate_npc_intrinsic_profile(
            slugify_npc_id(full_name),
            world_seed=int(world_seed),
            role=eff_role,
            grade=grade,
            age_group=age_group,
            race=race,
            is_unique_proprietor=bool(tmpl.get("is_unique_proprietor")),
            has_hidden_secret=bool(basic_info.get("hidden_secret")),
            is_hidden_awakened=bool(basic_info.get("hidden_awakened")),
            entity_type="civilian",
            scenario=scen_key,
            long_lived_race_tokens=LONG_LIVED_RACE_TOKENS,
        )

    return {
        "npc_id": slugify_npc_id(full_name),
        "name": full_name,
        "gender": gender,
        "race": race,
        "role": eff_role,
        "origin": origin,
        "tier_status": "seeded",
        "affinity_score": 0,
        "met_in_person": 0,
        "workplace_node_id": workplace,
        "home_node_id": home_node,
        "hangout_node_id": hangout,
        "roaming_route": roaming_route,
        "shift_profile": str(tmpl.get("shift_profile") or "day"),
        "staff_status": "active",
        "is_unique_proprietor": bool(tmpl.get("is_unique_proprietor")),
        "residence_unlocked": False,
        "basic_info": basic_info,
        "appearance": {},
        "traits": [],
    }


def _wire_population_social_ties(
    conn: sqlite3.Connection,
    sid: int,
    tie_specs: list[tuple[str, str, str, str]],
    slot_to_info: dict[str, dict[str, str]],
    seen_slots_newly_added: set[str],
) -> int:
    if not tie_specs:
        return 0
    import mechanics.social.relationships.relationship_graph as rg

    ties_written = 0
    for slot_a, slot_b, tie_type, res_group in tie_specs:
        if slot_a not in seen_slots_newly_added and slot_b not in seen_slots_newly_added:
            continue
        info_a = slot_to_info.get(slot_a)
        info_b = slot_to_info.get(slot_b)
        if not info_a or not info_b:
            continue
        closeness = 78 if tie_type in ("married", "sibling") else (64 if tie_type == "roommate" else 56)
        try:
            rg.form_tie(
                sid,
                info_a["name"],
                info_b["name"],
                tie_type=tie_type,
                closeness=closeness,
                visibility="public",
                origin="population_seed",
                turn=0,
                metadata={"shared_residence_group": res_group} if res_group else None,
                materialize=False,
                conn=conn,
            )
            ties_written += 1
        except Exception:
            pass
    return ties_written


def _is_anomalous_cutover_scenario(scen_key: str) -> bool:
    """True for pure `anomalous_incursions` (cut over to venue slots + lazy zone pools)."""
    clean = str(scen_key or "").strip().lower()
    return bool(
        clean
        and scenario_data.is_anomalous_incursions_scenario(clean)
        and not scenario_data.is_anomalous_high_school_scenario(clean)
    )


def _load_venue_roster_index(
    conn: sqlite3.Connection | None,
    session_id: int,
    venue_origins: frozenset[str],
) -> tuple[set[str], dict[str, set[str]]]:
    """Single upfront query returning `(staffed_node_ids, existing_ids_by_node)`."""
    staffed_node_ids: set[str] = set()
    existing_ids_by_node: dict[str, set[str]] = {}
    if conn is None:
        return staffed_node_ids, existing_ids_by_node
    try:
        rows = conn.execute(
            "SELECT workplace_node_id, npc_id, origin FROM world_roster WHERE session_id = ? AND workplace_node_id != ''",
            (session_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        return staffed_node_ids, existing_ids_by_node
    for row in rows:
        wp_id = str(row["workplace_node_id"] or "").strip()
        if not wp_id:
            continue
        nid_low = str(row["npc_id"] or "").strip().lower()
        if nid_low:
            existing_ids_by_node.setdefault(wp_id, set()).add(nid_low)
        origin = str(row["origin"] or "").strip().lower()
        if origin in venue_origins and origin != "faction_officer":
            staffed_node_ids.add(wp_id)
    return staffed_node_ids, existing_ids_by_node


def _seed_eager_venue_slots(
    session_id: int,
    scen_key: str,
    *,
    session: Mapping[str, Any] | None = None,
    turn_number: int = 0,
    conn: sqlite3.Connection | None = None,
    world_nodes: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[int, bool]:
    """Eagerly seed non-hidden `agency_*`, `school_staff_room`, and `seed_mode == "eager"` venue slots at Turn 0.

    Returns `(seeded_total, all_already_seeded)` and short-circuits in O(1) SQL queries
    when every eager support-wing / staff-room node already holds non-faction venue staff.
    """
    if db.is_in_readonly_uow():
        return 0, False
    nodes = list(world_nodes) if world_nodes is not None else (db.get_session_world_nodes(session_id) or [])
    if not nodes:
        return 0, False

    from mechanics.world.venues.slot_resolver import (
        resolve_node_slot_blueprint,
        resolve_zone_demographic_policy,
    )
    from mechanics.world.venues.venue_seeder import (
        _EXISTING_VENUE_ORIGINS,
        ensure_venue_staff_seeded,
    )
    from mechanics.world.venues.venue_templates import parse_node_state

    staffed_node_ids, existing_ids_by_node = _load_venue_roster_index(conn, session_id, _EXISTING_VENUE_ORIGINS)

    nodes_by_id = {
        str(n.get("node_id") or "").strip(): n
        for n in nodes
        if isinstance(n, Mapping) and str(n.get("node_id") or "").strip()
    }

    def _find_zone_and_realm(node: Mapping[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        z_node: dict[str, Any] | None = None
        r_node: dict[str, Any] | None = None
        seen_p: set[str] = set()
        pid = str(node.get("parent_id") or "").strip()
        while pid and pid not in seen_p:
            seen_p.add(pid)
            parent = nodes_by_id.get(pid)
            if not isinstance(parent, Mapping):
                break
            ptype = str(parent.get("node_type") or "").strip().upper()
            if ptype == "ZONE" and z_node is None:
                z_node = dict(parent)
            elif ptype == "REALM" and r_node is None:
                r_node = dict(parent)
                break
            pid = str(parent.get("parent_id") or "").strip()
        return z_node, r_node

    saw_eager_node = False
    missing_eager_ids: list[str] = []
    for node in nodes:
        if not isinstance(node, Mapping):
            continue
        nid = str(node.get("node_id") or "").strip()
        if not nid:
            continue
        state = parse_node_state(node)
        profile_key = str(state.get("venue_profile") or "").strip().lower()
        if not profile_key or profile_key == "none":
            continue
        if bool(state.get("is_hidden")) and state.get("discovered") is not True:
            continue

        is_known_eager_profile = profile_key.startswith("agency_") or profile_key == "school_staff_room"
        if nid in staffed_node_ids:
            if is_known_eager_profile:
                saw_eager_node = True
            continue

        z_node, r_node = _find_zone_and_realm(node)
        if r_node is not None and str(r_node.get("node_id") or "").strip().lower() == "realm_veiled_spirit_world":
            continue
        demo_policy = resolve_zone_demographic_policy(z_node, realm_node=r_node, scen_key=scen_key)
        if demo_policy.get("is_hidden_enclave") or not demo_policy.get("npc_spillover", True):
            continue

        if is_known_eager_profile:
            is_eager = True
        else:
            blueprint = resolve_node_slot_blueprint(node, scen_key=scen_key, zone_node=z_node, realm_node=r_node)
            staff_slots = blueprint.get("staff_slots") or ()
            is_eager = any(
                isinstance(s, Mapping) and str(s.get("seed_mode") or "").strip().lower() == "eager"
                for s in staff_slots
            )
        if not is_eager:
            continue

        saw_eager_node = True
        missing_eager_ids.append(nid)

    if saw_eager_node and not missing_eager_ids:
        return 0, True

    seeded_total = 0
    for nid in missing_eager_ids:
        existing_ids = existing_ids_by_node.get(nid, set())
        rows = ensure_venue_staff_seeded(
            session_id,
            nid,
            scen_key=scen_key,
            current_day=1,
            turn_number=int(turn_number or 0),
            session=session,
        )
        seeded_total += sum(
            1
            for r in (rows or ())
            if isinstance(r, Mapping) and str(r.get("npc_id") or "").strip().lower() not in existing_ids
        )
    return seeded_total, False


def ensure_world_population_seeded(
    session_id: int,
    scen_key: str = "",
    *,
    session: Mapping[str, Any] | None = None,
    turn_number: int = 0,
    conn: sqlite3.Connection | None = None,
    world_nodes: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Stage-0 deterministic bulk seeder (Turn 0 or mid-campaign backfill).
    Inserts skinny `world_roster` skeletons in one transaction with zero LLM tokens
    and wires baseline `social_ties` without mutating `contacts` or `lorebook`.
    """
    if not session_id:
        return {"seeded": 0, "ties": 0, "skipped": True}
    sid = int(session_id)

    def _run(c: sqlite3.Connection) -> dict[str, Any]:
        eff_scen = str(scen_key or "").strip()
        if not eff_scen and isinstance(session, Mapping):
            eff_scen = str(session.get("scenario") or "").strip()
        if not eff_scen:
            row_s = c.execute("SELECT scenario FROM sessions WHERE id = ? LIMIT 1", (sid,)).fetchone()
            if row_s and row_s["scenario"]:
                eff_scen = str(row_s["scenario"]).strip()
        if not is_population_seeding_supported(eff_scen):
            return {"seeded": 0, "ties": 0, "skipped": True}

        # All supported new campaigns cut over to dynamic venue slots + lazy zone pools;
        # never insert hardcoded population_catalog.py / town_roster.py pedestrian/merchant/civic rows.
        eager_count, already_seeded = _seed_eager_venue_slots(
            sid,
            eff_scen,
            session=session,
            turn_number=int(turn_number or 0),
            conn=c,
            world_nodes=world_nodes,
        )
        if already_seeded:
            return {"seeded": 0, "ties": 0, "already_seeded": True, "mode": "venue_slots"}
        return {"seeded": eager_count, "ties": 0, "skipped": False, "mode": "venue_slots"}

    if conn is not None:
        return _run(conn)
    with db.get_conn() as c:
        return _run(c)


def _outfit_hint_for_npc(npc: Mapping[str, Any], basic: Mapping[str, Any], scen_key: str) -> str:
    origin = str(npc.get("origin") or "").strip().lower()
    role = str(npc.get("role") or basic.get("role") or "").strip()
    role_low = role.lower()
    grade = str(basic.get("grade") or "").strip()
    if origin == "campus_seed" and grade != "Staff":
        return "Crisp academy uniform blazer with subtle club accents"
    if origin == "district_merchant" or "clerk" in role_low or "barista" in role_low:
        return f"Practical shop apron or neat storefront uniform suited to a {role or 'shopkeeper'}"
    if origin == "civic_staff":
        return f"Clean civic/institutional uniform with badge for a {role or 'staff member'}"
    if origin == "roaming_merchant":
        return f"Weatherproof vendor apron and sturdy utility pouch fit for a {role or 'street vendor'}"
    if "nocturnal" in role_low or basic.get("nocturnal"):
        return "Dark hooded urban trenchcoat with brass-buttoned satchel"
    return f"Everyday urban clothing suited to a {role or 'local resident'} in {scen_key.replace('_', ' ')}"


def collect_session_species_coat_counts(
    session_id: int = 0,
    *,
    extra_records: list[Mapping[str, Any]] | None = None,
    include_rosters: bool = True,
) -> dict[str, dict[str, int]]:
    """
    Aggregate existing `(species -> coat_color -> family_count)` usage across a session's
    hydrated NPCs (deduplicating siblings/household pairs so relatives share 1 slot).
    """
    from mechanics.intimacy import record_coat_usage

    counts: dict[str, dict[str, int]] = {}
    records: list[Mapping[str, Any]] = []
    if extra_records:
        records.extend(r for r in extra_records if isinstance(r, Mapping))

    sid = int(session_id or 0)
    if sid > 0:
        for fn_name in (
            "get_world_roster",
            "get_anomalous_agent_roster",
            "get_school_roster",
            "get_lorebook",
        ):
            fn = getattr(db, fn_name, None)
            if not callable(fn):
                continue
            try:
                rows = fn(sid) or []
                if isinstance(rows, list):
                    records.extend(r for r in rows if isinstance(r, Mapping))
            except Exception:
                pass
        if include_rosters and callable(getattr(db, "get_contacts", None)):
            try:
                c_rows = db.get_contacts(sid, ensure_scene=False) or []
                if isinstance(c_rows, list):
                    records.extend(r for r in c_rows if isinstance(r, Mapping))
            except Exception:
                pass

    seen_keys: set[str] = set()
    seen_sibling_pairs: set[frozenset[str]] = set()
    for rec in records:
        if str(rec.get("entity_type") or "person").strip().lower() not in ("person", ""):
            continue
        nm = str(rec.get("name") or "").strip().lower()
        nid = str(rec.get("npc_id") or "").strip().lower()
        dedup_k = nm or nid
        if not dedup_k or dedup_k in seen_keys:
            continue
        seen_keys.add(dedup_k)

        app = rec.get("appearance")
        if not isinstance(app, Mapping):
            raw_app = rec.get("appearance_json")
            app = parse_json_dict(raw_app) if raw_app else {}
        if not isinstance(app, Mapping) or not app:
            continue

        basic = rec.get("basic_info")
        if not isinstance(basic, Mapping):
            basic = parse_json_dict(rec.get("basic_info_json")) if rec.get("basic_info_json") else {}
        sib = str(rec.get("sibling_name") or (basic.get("sibling_name") if isinstance(basic, Mapping) else "") or "").strip().lower()
        if sib and nm:
            pair = frozenset((nm, sib))
            if pair in seen_sibling_pairs:
                continue
            seen_sibling_pairs.add(pair)

        race = str(rec.get("race") or (basic.get("race") if isinstance(basic, Mapping) else "") or "").strip()
        if race:
            record_coat_usage(counts, race, app)

    return counts


def build_npc_intrinsic_profile(
    npc: Mapping[str, Any],
    *,
    world_seed: int = 0,
    scenario: str = "fantasy",
) -> dict[str, Any]:
    """Compute a deterministic intrinsic profile from any roster, contact, or directory record."""
    raw_basic = npc.get("basic_info")
    basic: Mapping[str, Any] = (
        raw_basic
        if isinstance(raw_basic, Mapping)
        else parse_json_dict(npc.get("basic_info_json"))
    )
    existing_ip = basic.get("intrinsic_profile")
    if (
        isinstance(existing_ip, Mapping)
        and isinstance(existing_ip.get("stats"), Mapping)
        and existing_ip.get("intrinsic_level")
    ):
        return dict(existing_ip)

    name = str(npc.get("name") or "").strip()
    npc_id = str(npc.get("npc_id") or slugify_npc_id(name) or "npc").strip().lower()
    role = str(
        npc.get("role")
        or npc.get("occupation")
        or basic.get("role")
        or basic.get("occupation")
        or ""
    ).strip()
    grade = str(npc.get("grade") or basic.get("grade") or "").strip()
    faction_rank = int(npc.get("faction_rank") or basic.get("faction_rank") or 0)
    agent_tier = int(npc.get("agent_tier") or basic.get("agent_tier") or 0)
    race = str(npc.get("race") or basic.get("race") or "human").strip() or "human"
    social_role_type = str(npc.get("social_role_type") or basic.get("social_role_type") or "").strip()
    is_family = bool(npc.get("is_adult_family") or basic.get("is_adult_family"))
    age_group = normalize_age_group(npc.get("age_group") or basic.get("age_group")) or derive_age_group(
        grade=grade,
        role=role,
        social_role_type=social_role_type,
        scen_key=scenario,
        is_family=is_family,
        agent_tier=agent_tier,
    )
    raw_traits = npc.get("traits") or npc.get("unlocked_traits") or basic.get("traits") or ()
    traits = tuple(str(t).strip() for t in raw_traits if str(t or "").strip()) if isinstance(raw_traits, Sequence) and not isinstance(raw_traits, (str, bytes)) else ()

    tag_low = str(npc.get("anomalous_npc_tag") or basic.get("anomalous_npc_tag") or "").strip().lower()
    is_sa = bool(
        agent_tier > 0
        or npc.get("is_special_agent")
        or basic.get("is_special_agent")
        or tag_low == "special_agent"
    )
    is_anom_ent = bool(
        npc.get("is_anomalous_entity")
        or basic.get("is_anomalous_entity")
        or tag_low == "anomaly_entity"
    )
    is_folk_loc = bool(
        npc.get("is_folklore_local")
        or basic.get("is_folklore_local")
        or tag_low == "folklore_local"
    )
    entity_type = str(
        npc.get("entity_type")
        or basic.get("entity_type")
        or ("special_agent" if is_sa else "civilian")
    ).strip().lower()
    if entity_type not in ("civilian", "special_agent", "minion", "standard", "elite", "miniboss", "boss"):
        entity_type = "special_agent" if is_sa else "civilian"

    raw_override = npc.get("override_level") or basic.get("override_level")
    override_level = int(raw_override) if raw_override is not None else None

    return generate_npc_intrinsic_profile(
        npc_id,
        world_seed=int(world_seed or 0),
        role=role,
        grade=grade,
        faction_rank=faction_rank,
        agent_tier=agent_tier,
        age_group=age_group,
        race=race,
        traits=traits,
        is_unique_proprietor=bool(npc.get("is_unique_proprietor") or basic.get("is_unique_proprietor")),
        has_hidden_secret=bool(npc.get("has_hidden_secret") or basic.get("hidden_secret") or basic.get("has_hidden_secret")),
        is_hidden_awakened=bool(npc.get("is_hidden_awakened") or basic.get("hidden_awakened") or basic.get("is_hidden_awakened")),
        is_anomalous_entity=is_anom_ent,
        is_folklore_local=is_folk_loc,
        entity_type=entity_type,
        scenario=scenario,
        override_level=override_level,
        long_lived_race_tokens=LONG_LIVED_RACE_TOKENS,
    )


def hydrate_roster_npc_on_scene(
    npc: Mapping[str, Any],
    scen_key: str,
    used_coat_counts: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """
    Stage-1 zero-LLM visual & trait hydration invoked the first time a `seeded`
    `world_roster` NPC shares a location with the player.
    """
    if not isinstance(npc, Mapping):
        return None
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    existing_app = npc.get("appearance") if isinstance(npc.get("appearance"), Mapping) else {}
    existing_traits = npc.get("traits") if isinstance(npc.get("traits"), list) else []
    if basic.get("visual_hydrated") and existing_app and existing_traits:
        return None

    from mechanics.characters.persona import (
        categorize_likes_and_dislikes,
        split_traits_and_preferences,
    )
    from mechanics.intimacy import normalize_appearance

    name = str(npc.get("name") or "").strip()
    npc_id = str(npc.get("npc_id") or slugify_npc_id(name)).strip()
    if not name or not npc_id:
        return None
    role = str(npc.get("role") or basic.get("role") or "Resident").strip()
    race = str(npc.get("race") or basic.get("race") or "human").strip()
    gender = str(npc.get("gender") or basic.get("gender") or "").strip()
    slot_seed = str(basic.get("population_slot_id") or npc_id or name)

    traits, _prefs = split_traits_and_preferences(
        list(existing_traits),
        [],
        role=role,
        race=race,
        seed_str=f"{slot_seed}:{role}",
        gender=gender,
    )
    likes, dislikes = categorize_likes_and_dislikes(
        [],
        traits=traits,
        role=role,
        race=race,
        desc=f"{role} ({slot_seed})",
        gender=gender,
    )
    outfit_hint = _outfit_hint_for_npc(npc, basic, scen_key)
    npc_age_group = str(basic.get("age_group") or npc.get("age_group") or "").strip()
    appearance = normalize_appearance(
        dict(existing_app) or {"outfit_style": outfit_hint},
        gender=gender,
        race=race,
        scen_key=scen_key,
        desc=outfit_hint,
        traits=traits,
        role=role,
        name=name,
        age_group=npc_age_group,
        used_coat_counts=used_coat_counts,
    )
    quirk = ROLE_QUIRK_POOLS[_deterministic_idx(f"quirk:{slot_seed}", len(ROLE_QUIRK_POOLS))]
    drive = ROLE_DRIVE_POOLS[_deterministic_idx(f"drive:{slot_seed}", len(ROLE_DRIVE_POOLS))]

    basic_updates: dict[str, Any] = {
        "visual_hydrated": True,
        "likes": likes,
        "dislikes": dislikes,
        "quirk": quirk,
        "drive": drive,
    }
    existing_ip = basic.get("intrinsic_profile")
    if not (isinstance(existing_ip, Mapping) and isinstance(existing_ip.get("stats"), Mapping) and existing_ip.get("intrinsic_level")):
        sid_val = int(npc.get("session_id") or 0)
        w_seed = db.get_session_world_seed(sid_val) if sid_val else 0
        basic_updates["intrinsic_profile"] = build_npc_intrinsic_profile(
            {**dict(npc), "traits": traits},
            world_seed=w_seed,
            scenario=scen_key,
        )
    return {
        "npc_id": npc_id,
        "name": name,
        "appearance": appearance,
        "traits": traits,
        "basic_info_updates": basic_updates,
    }
