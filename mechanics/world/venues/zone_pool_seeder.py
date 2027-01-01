"""Compact deterministic zone citizen pools, Favorite Haunts, and pair cohabitation.

Stores skinny `world_roster` skeletons (`origin="zone_pool"`, `tier_status="seeded"`,
`visual_hydrated=False`) with zero new tables or DDL. Never bypasses fog-of-war on
undiscovered hidden enclaves unless `allow_hidden=True`.
"""
from __future__ import annotations

import hashlib
import random
import re
from typing import Any, Mapping

import db
from content import namegen, scenario_data
from db.social.roster_adapters import slugify_npc_id
from mechanics.social.relationships import relationship_graph as rg
from mechanics.world.locations.residence_fog import SHARED_ABSTRACT_RESIDENCE_NODE
from mechanics.world.venues.slot_resolver import resolve_zone_demographic_policy
from mechanics.world.venues.venue_templates import PRIVATE_RESIDENCE_KEYWORDS, parse_node_state

_SPIRIT_REALM_ID = "realm_veiled_spirit_world"
_SPIRIT_ZONE_IDS: frozenset[str] = frozenset({
    "zone_spirit_kitsune",
    "zone_spirit_bunian",
    "zone_spirit_ghoul",
    "zone_spirit_crossroads",
    "zone_spirit_wilds",
    "zone_spirit_peaks",
    "zone_spirit_mire",
    "zone_spirit_boneyard",
})

_PUBLIC_HANGOUT_CATEGORIES: frozenset[str] = frozenset({
    "commercial",
    "civic",
    "social",
    "entertainment",
    "academic",
    "public",
    "market",
    "sanctuary",
    "shrine",
    "hospitality",
    "supernatural",
})

_COHABITING_TIE_TYPES: tuple[str, ...] = ("married", "sibling", "roommate")
_SOLO_TIE_TYPES: tuple[str, ...] = ("friend", "dating")
_ALL_PAIR_TIE_TYPES: tuple[str, ...] = _COHABITING_TIE_TYPES + _SOLO_TIE_TYPES
_SURNAME_SHARED_TIE_TYPES: frozenset[str] = frozenset({"married", "sibling"})
_INELIGIBLE_STAFF_STATUSES: frozenset[str] = frozenset({
    "dead",
    "deceased",
    "arrested",
    "in_party",
    "removed",
    "wiped",
})

_FOLKLORE_SPECIES_DEFAULTS: dict[str, tuple[str, ...]] = {
    "kitsune": ("kitsune", "fox spirit", "inari messenger"),
    "bunian": ("orang bunian", "forest spirit", "mist kin"),
    "ghoul": ("ghoul", "ossuary shade", "crypt kin"),
    "default": ("folklore spirit", "veiled kin"),
}

_FOLKLORE_CULTURE_DEFAULTS: dict[str, str] = {
    "kitsune": "japanese",
    "bunian": "malay",
    "ghoul": "arabic",
}

_DEFAULT_CIVILIAN_ROLES: tuple[str, ...] = (
    "Local Regular",
    "Commuter",
    "Neighborhood Shopper",
    "Freelance Illustrator",
    "Bookish Regular",
    "Night-Walk Resident",
    "Office Worker",
    "Cafe Patron",
)

_DEFAULT_FOLKLORE_ROLES: tuple[str, ...] = (
    "Shrine Attendant",
    "Lantern Maker",
    "Tea Vendor",
    "Courtyard Keeper",
    "Silk Weaver",
    "Ink Scribe",
    "Incense Peddler",
    "Local Resident",
)


def _derive_seed_int(seed_material: str) -> int:
    return int(hashlib.sha256(seed_material.encode("utf-8")).hexdigest()[:16], 16)


def _get_session_seed(session: Mapping[str, Any] | None, session_id: int) -> str:
    sess = session if isinstance(session, Mapping) else (db.get_session_meta(session_id) if session_id > 0 else None)
    return str((sess or {}).get("world_seed") or (sess or {}).get("rng_seed") or session_id)


def _slugify_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text or "").strip().lower()).strip("_")


def _humanize_role(raw_key: str) -> str:
    cleaned = re.sub(r"[_\-]+", " ", str(raw_key or "").strip())
    if not cleaned:
        return "Local Resident"
    return " ".join(w.capitalize() for w in cleaned.split())


def _find_realm_ancestor(
    node: Mapping[str, Any],
    nodes_by_id: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any] | None:
    seen: set[str] = set()
    pid = str(node.get("parent_id") or "").strip()
    while pid and pid not in seen:
        seen.add(pid)
        parent = nodes_by_id.get(pid)
        if not isinstance(parent, Mapping):
            break
        if str(parent.get("node_type") or "").strip().upper() == "REALM":
            return dict(parent)
        pid = str(parent.get("parent_id") or "").strip()
    return None


def _is_spirit_realm_zone(
    zone_node: Mapping[str, Any],
    realm_node: Mapping[str, Any] | None,
) -> bool:
    zid = str(zone_node.get("node_id") or zone_node.get("id") or "").strip().lower()
    rid = str((realm_node or {}).get("node_id") or (realm_node or {}).get("id") or "").strip().lower()
    z_state = parse_node_state(zone_node)
    return bool(
        rid == _SPIRIT_REALM_ID
        or zid in _SPIRIT_ZONE_IDS
        or z_state.get("veil_village_key")
    )


def _infer_village_key(
    zone_node: Mapping[str, Any],
    demo_policy: Mapping[str, Any],
) -> str:
    z_state = parse_node_state(zone_node)
    for raw in (z_state.get("veil_village_key"), demo_policy.get("pool_key")):
        tok = str(raw or "").strip().lower()
        if tok in _FOLKLORE_SPECIES_DEFAULTS:
            return tok
    zid = str(zone_node.get("node_id") or zone_node.get("id") or "").strip().lower()
    for key in ("kitsune", "bunian", "ghoul"):
        if key in zid:
            return key
    return "default"


def _is_zone_hidden_and_undiscovered(
    zone_node: Mapping[str, Any],
    realm_node: Mapping[str, Any] | None,
    demo_policy: Mapping[str, Any],
    *,
    is_spirit: bool,
) -> bool:
    z_state = parse_node_state(zone_node)
    r_state = parse_node_state(realm_node)
    is_hidden_enclave = bool(
        demo_policy.get("is_hidden_enclave")
        or z_state.get("is_hidden")
        or is_spirit
    )
    z_discovered = z_state.get("discovered") is True
    if is_hidden_enclave and not z_discovered:
        return True
    if realm_node is not None and r_state.get("is_hidden") is True and r_state.get("discovered") is not True and not z_discovered:
        return True
    return False


def _is_public_hangout_node(node: Mapping[str, Any]) -> bool:
    priv = str(node.get("privacy_level") or "public").strip().lower()
    access = str(node.get("access_tier") or "open").strip().lower()
    cat = str(node.get("category") or "").strip().lower()
    if priv == "private" or access == "private" or cat == "residential":
        return False
    state = parse_node_state(node)
    if state.get("is_private_intimate") or state.get("is_minor_club_hq") or state.get("is_patron_dwelling") or state.get("no_ambient_npcs"):
        return False
    name_low = str(node.get("name") or "").strip().lower()
    if any(kw in name_low for kw in PRIVATE_RESIDENCE_KEYWORDS):
        return False
    if cat and cat not in _PUBLIC_HANGOUT_CATEGORIES:
        return False
    return True


def _collect_zone_public_hangouts(
    zone_id: str,
    all_nodes: list[dict[str, Any]],
) -> list[str]:
    children_by_parent: dict[str, list[dict[str, Any]]] = {}
    for node in all_nodes:
        if not isinstance(node, Mapping):
            continue
        pid = str(node.get("parent_id") or "").strip()
        if pid:
            children_by_parent.setdefault(pid, []).append(dict(node))

    descendants: list[dict[str, Any]] = []
    stack = [zone_id]
    seen: set[str] = {zone_id}
    while stack:
        cur = stack.pop()
        for child in children_by_parent.get(cur, ()):
            cid = str(child.get("node_id") or "").strip()
            if not cid or cid in seen:
                continue
            seen.add(cid)
            descendants.append(child)
            stack.append(cid)

    fac_ids = sorted(
        str(n["node_id"])
        for n in descendants
        if str(n.get("node_type") or "").strip().upper() == "FACILITY"
        and _is_public_hangout_node(n)
    )
    if fac_ids:
        return fac_ids

    room_ids = sorted(
        str(n["node_id"])
        for n in descendants
        if str(n.get("node_type") or "").strip().upper() in ("ROOM", "POI", "BUILDING")
        and _is_public_hangout_node(n)
    )
    return room_ids or [zone_id]


def _resolve_zone_culture_weights(
    scen_key: str,
    demo_policy: Mapping[str, Any],
    *,
    is_spirit: bool,
    village_key: str,
) -> dict[str, float] | None:
    available = set(namegen.get_scenario_cultures(scen_key))
    raw_pool = str(demo_policy.get("name_pool") or "").strip().lower()
    if raw_pool and raw_pool in available:
        return {raw_pool: 1.0}
    if is_spirit:
        cult = _FOLKLORE_CULTURE_DEFAULTS.get(village_key, "")
        if cult and cult in available:
            return {cult: 1.0}
    return None


def _pick_role_pool(demo_policy: Mapping[str, Any], *, is_spirit: bool) -> list[str]:
    weights = demo_policy.get("archetype_weights")
    if isinstance(weights, Mapping) and weights:
        expanded: list[str] = []
        for raw_k, raw_w in sorted(weights.items()):
            w = max(1, int(raw_w or 1)) if str(raw_w or "").replace(".", "", 1).isdigit() else 1
            label = _humanize_role(str(raw_k))
            expanded.extend([label] * min(w, 6))
        if expanded:
            return expanded
    return list(_DEFAULT_FOLKLORE_ROLES if is_spirit else _DEFAULT_CIVILIAN_ROLES)


def _pick_species(
    demo_policy: Mapping[str, Any],
    scen_key: str,
    seed_material: str,
    *,
    is_spirit: bool,
    village_key: str,
) -> str:
    raw_pool = demo_policy.get("species_pool")
    clean_pool = [str(s).strip() for s in raw_pool if str(s or "").strip()] if isinstance(raw_pool, list) else []
    if is_spirit:
        clean_pool = [s for s in clean_pool if s.lower() != "human"]
        if not clean_pool:
            clean_pool = list(_FOLKLORE_SPECIES_DEFAULTS.get(village_key, _FOLKLORE_SPECIES_DEFAULTS["default"]))
    if clean_pool:
        return clean_pool[_derive_seed_int(seed_material) % len(clean_pool)]

    from mechanics.characters.races import roll_scenario_npc_race

    rolled = str(roll_scenario_npc_race(scen_key, seed=seed_material) or "human").strip()
    if is_spirit and rolled.lower() in ("", "human"):
        return _FOLKLORE_SPECIES_DEFAULTS["default"][0]
    return rolled or "human"


def _choose_pair_tie_type(pair_idx: int, rng: random.Random) -> str:
    if pair_idx == 0:
        return rng.choice(_COHABITING_TIE_TYPES)
    if pair_idx == 1:
        return rng.choice(_SOLO_TIE_TYPES)
    return rng.choice(_ALL_PAIR_TIE_TYPES)


def _generate_unique_name_and_gender(
    *,
    scen_key: str,
    seed_base: str,
    culture_weights: dict[str, float] | None,
    seen_names: set[str],
    shared_surname: str = "",
) -> tuple[str, str]:
    rng = random.Random(_derive_seed_int(seed_base))
    gender = scenario_data.resolve_scenario_npc_gender(scen_key, rng=rng)
    for attempt in range(24):
        attempt_seed = f"{seed_base}:name:{attempt}"
        if shared_surname:
            raw_name = namegen.generate_person_name_with_surname(
                shared_surname,
                scenario=scen_key,
                gender=gender,
                cross_culture_chance=0.0,
                culture_weights=culture_weights,
                seed=attempt_seed,
            )
        else:
            prof = namegen.generate_npc_profile(
                scenario=scen_key,
                gender=gender,
                culture_weights=culture_weights,
                rng=random.Random(_derive_seed_int(attempt_seed)),
            )
            raw_name = str(prof.get("name") or "")
            gender = str(prof.get("gender") or gender)
        clean = " ".join(raw_name.split()).strip()
        if clean and clean.lower() not in seen_names:
            seen_names.add(clean.lower())
            return clean, gender

    fb_seed = _derive_seed_int(f"{seed_base}:fallback")
    fallback_name = f"Resident {fb_seed % 9000 + 1000}"
    if shared_surname:
        fallback_name = f"Alex {shared_surname}"
        idx = 2
        while fallback_name.lower() in seen_names:
            fallback_name = f"Alex {shared_surname} {idx}"
            idx += 1
    seen_names.add(fallback_name.lower())
    return fallback_name, gender


def resolve_zone_id_for_location(
    raw_location: str,
    all_nodes: list[Mapping[str, Any]],
    *,
    nodes_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> str:
    """Resolve a tiered location string or node ID/name to its owning ZONE node_id."""
    parts = [p.strip().lower() for p in str(raw_location or "").replace("->", "➔").split("➔") if p.strip()]
    if not parts or not all_nodes:
        return ""
    head_low = parts[0]
    leaf_low = parts[-1]
    lookup = (
        nodes_by_id
        if nodes_by_id is not None
        else {str(n.get("node_id") or ""): n for n in all_nodes if isinstance(n, Mapping) and n.get("node_id")}
    )

    def _ancestor_zone_id(node: Mapping[str, Any]) -> str:
        cur_pid = str(node.get("parent_id") or "").strip()
        seen_p: set[str] = set()
        while cur_pid and cur_pid not in seen_p:
            seen_p.add(cur_pid)
            par = lookup.get(cur_pid)
            if not isinstance(par, Mapping):
                break
            if str(par.get("node_type") or "").strip().upper() == "ZONE":
                return str(par.get("node_id") or "").strip()
            cur_pid = str(par.get("parent_id") or "").strip()
        return ""

    # 1. Explicit head ZONE match takes precedence over ambiguous leaf facility names.
    for node in all_nodes:
        if not isinstance(node, Mapping):
            continue
        if str(node.get("node_type") or "").strip().upper() != "ZONE":
            continue
        nid = str(node.get("node_id") or "").strip()
        nm_low = str(node.get("name") or "").strip().lower()
        if nid and (nid.lower() == head_low or nm_low == head_low):
            return nid

    # 2. Match FACILITY/ROOM by leaf name or ID and walk up to its owning ZONE.
    for node in all_nodes:
        if not isinstance(node, Mapping):
            continue
        ntype = str(node.get("node_type") or "").strip().upper()
        if ntype not in ("FACILITY", "ROOM"):
            continue
        nid = str(node.get("node_id") or "").strip()
        nm_low = str(node.get("name") or "").strip().lower()
        if nid and (nid.lower() == leaf_low or nm_low == leaf_low):
            zid = _ancestor_zone_id(node)
            if zid:
                return zid

    # 3. Fallback single-segment ZONE match against leaf_low.
    if leaf_low != head_low:
        for node in all_nodes:
            if not isinstance(node, Mapping):
                continue
            if str(node.get("node_type") or "").strip().upper() != "ZONE":
                continue
            nid = str(node.get("node_id") or "").strip()
            nm_low = str(node.get("name") or "").strip().lower()
            if nid and (nid.lower() == leaf_low or nm_low == leaf_low):
                return nid
    return ""


def _existing_zone_pool_rows(
    roster: list[dict[str, Any]],
    zone_id: str,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in roster:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("origin") or "").strip().lower() != "zone_pool":
            continue
        bi = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
        if str(bi.get("zone_id") or bi.get("home_zone_id") or "").strip() == zone_id:
            out.append(dict(row))
    return out


def ensure_zone_citizen_pool_seeded(
    session_id: int,
    zone_node_id: str,
    *,
    scen_key: str,
    turn_number: int = 0,
    allow_hidden: bool = False,
    world_nodes: list[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Idempotently seed a compact, deterministic `zone_pool` cast for a zone.

    Refuses hidden undiscovered zones (including `realm_veiled_spirit_world` enclaves)
    unless `allow_hidden=True` because the player entered or discovered them.
    """
    sid = int(session_id or 0)
    zid = str(zone_node_id or "").strip()
    if sid <= 0 or not zid or zid == SHARED_ABSTRACT_RESIDENCE_NODE:
        return []

    all_nodes = (
        [dict(n) for n in world_nodes if isinstance(n, Mapping)]
        if world_nodes is not None
        else [dict(n) for n in (db.get_session_world_nodes(sid) or []) if isinstance(n, Mapping)]
    )
    nodes_by_id = {str(n.get("node_id") or ""): n for n in all_nodes if n.get("node_id")}
    zone_node = nodes_by_id.get(zid)
    if zone_node is None:
        raw_z = db.get_world_node(sid, zid)
        if not isinstance(raw_z, Mapping):
            return []
        zone_node = dict(raw_z)
        nodes_by_id[zid] = zone_node

    realm_node = _find_realm_ancestor(zone_node, nodes_by_id)
    eff_scen = str(scen_key or "fantasy").strip() or "fantasy"
    demo_policy = resolve_zone_demographic_policy(zone_node, realm_node=realm_node, scen_key=eff_scen)
    is_spirit = _is_spirit_realm_zone(zone_node, realm_node)
    if not allow_hidden and _is_zone_hidden_and_undiscovered(zone_node, realm_node, demo_policy, is_spirit=is_spirit):
        return []

    existing_roster = db.get_world_roster(sid, include_legacy_rosters=False) or []
    existing_pool = _existing_zone_pool_rows(existing_roster, zid)
    if existing_pool:
        return existing_pool
    if db.is_in_readonly_uow():
        return []

    session_meta = db.get_session_meta(sid) or {}
    session_seed = _get_session_seed(session_meta, sid)
    village_key = _infer_village_key(zone_node, demo_policy) if is_spirit else ""
    hangouts = _collect_zone_public_hangouts(zid, all_nodes)
    culture_weights = _resolve_zone_culture_weights(
        eff_scen,
        demo_policy,
        is_spirit=is_spirit,
        village_key=village_key,
    )
    role_pool = _pick_role_pool(demo_policy, is_spirit=is_spirit)

    raw_pool_size = int(demo_policy.get("pool_size") or 0)
    if raw_pool_size > 0:
        pool_size = max(4, min(24, raw_pool_size))
    elif is_spirit:
        pool_size = 8
    else:
        pool_size = 12

    raw_tie_ratio = float(demo_policy.get("pair_tie_ratio") or 0.0)
    eff_tie_ratio = max(0.0, min(0.6, raw_tie_ratio)) if raw_tie_ratio > 0 else 0.18
    num_pairs = min(pool_size // 2, round(pool_size * eff_tie_ratio / 2)) if eff_tie_ratio > 0 else 0
    if eff_tie_ratio > 0 and num_pairs == 0 and pool_size >= 4:
        num_pairs = 1

    seen_names: set[str] = {
        str(r.get("name") or "").strip().lower()
        for r in existing_roster
        if str(r.get("name") or "").strip()
    }
    zone_slug = _slugify_key(zid) or "zone"
    rng = random.Random(_derive_seed_int(f"{session_seed}:{zid}:zone_pool"))

    pair_assignments: dict[int, tuple[int, str, str]] = {}
    pair_specs: list[tuple[int, int, str, str]] = []
    for p_idx in range(num_pairs):
        idx_a = p_idx * 2
        idx_b = idx_a + 1
        tie_type = _choose_pair_tie_type(p_idx, rng)
        res_group = f"zp_{zone_slug}_{p_idx}" if tie_type in _COHABITING_TIE_TYPES else ""
        pair_assignments[idx_a] = (p_idx, tie_type, res_group)
        pair_assignments[idx_b] = (p_idx, tie_type, res_group)
        pair_specs.append((idx_a, idx_b, tie_type, res_group))

    shared_surnames: dict[int, str] = {}
    payloads: list[dict[str, Any]] = []
    for idx in range(pool_size):
        npc_id = slugify_npc_id(f"zp_{zone_slug}_{idx:02d}")
        seed_base = f"{session_seed}:{zid}:citizen:{idx:02d}"
        pair_info = pair_assignments.get(idx)
        surname_to_share = ""
        res_group = ""
        if pair_info is not None:
            p_idx, tie_type, res_group = pair_info
            if tie_type in _SURNAME_SHARED_TIE_TYPES and p_idx in shared_surnames:
                surname_to_share = shared_surnames[p_idx]

        name, gender = _generate_unique_name_and_gender(
            scen_key=eff_scen,
            seed_base=seed_base,
            culture_weights=culture_weights,
            seen_names=seen_names,
            shared_surname=surname_to_share,
        )
        if pair_info is not None:
            p_idx, tie_type, _ = pair_info
            if tie_type in _SURNAME_SHARED_TIE_TYPES and p_idx not in shared_surnames:
                _, extracted_sur = namegen.extract_first_and_last_name(name)
                if extracted_sur:
                    shared_surnames[p_idx] = extracted_sur

        species = _pick_species(
            demo_policy,
            eff_scen,
            f"{seed_base}:species",
            is_spirit=is_spirit,
            village_key=village_key,
        )
        role_label = role_pool[_derive_seed_int(f"{seed_base}:role") % len(role_pool)]
        hangout_node_id = hangouts[idx % len(hangouts)]

        basic_info: dict[str, Any] = {
            "zone_id": zid,
            "home_zone_id": zid,
            "pool_key": str(demo_policy.get("pool_key") or "default"),
            "role": role_label,
            "occupation": role_label,
            "age_group": "adult",
            "hangout_node_id": hangout_node_id,
            "visual_hydrated": False,
        }
        if res_group:
            basic_info["shared_residence_group"] = res_group
        if pair_info is not None:
            basic_info["zone_pool_pair_key"] = f"{zone_slug}:pair:{pair_info[0]}"

        if is_spirit:
            basic_info["anomalous_npc_tag"] = "folklore_local"
            basic_info["is_folklore_local"] = True
            basic_info["can_recruit_companion"] = False
            basic_info["combat_role"] = "non_combatant"
            basic_info["level"] = 1
            basic_info["max_hp"] = 18
            basic_info["hp"] = 18

        payloads.append({
            "npc_id": npc_id,
            "name": name,
            "gender": gender,
            "race": species,
            "role": role_label,
            "origin": "zone_pool",
            "tier_status": "seeded",
            "affinity_score": 0,
            "met_in_person": 0,
            "workplace_node_id": "",
            "home_node_id": SHARED_ABSTRACT_RESIDENCE_NODE,
            "hangout_node_id": hangout_node_id,
            "shift_profile": "pedestrian",
            "staff_status": "active",
            "residence_unlocked": False,
            "basic_info": basic_info,
            "appearance": {},
            "traits": [],
        })

    t_num = int(turn_number or 0)
    with db.UnitOfWork() as conn:
        inserted = db.bulk_upsert_world_roster(sid, payloads, turn_number=t_num, conn=conn)
        for idx_a, idx_b, tie_type, res_group in pair_specs:
            if idx_a >= len(payloads) or idx_b >= len(payloads):
                continue
            row_a = payloads[idx_a]
            row_b = payloads[idx_b]
            name_a = row_a["name"]
            name_b = row_b["name"]
            # Pre-register both persons so relationship_graph.form_tie cannot swap display names
            # when canonical_pair reorders (a_norm, b_norm) alphabetically.
            for r_item in (row_a, row_b):
                rg.get_or_create_person(
                    sid,
                    r_item["name"],
                    person_key=rg.canonical_person_key(r_item["name"]),
                    gender=str(r_item.get("gender") or ""),
                    role=str(r_item.get("role") or ""),
                    origin="zone_pool_seed",
                    conn=conn,
                )
            closeness = 78 if tie_type in ("married", "sibling") else (64 if tie_type == "roommate" else 56)
            rg.form_tie(
                sid,
                name_a,
                name_b,
                tie_type=tie_type,
                closeness=closeness,
                visibility="public",
                origin="zone_pool_seed",
                turn=t_num,
                metadata={"shared_residence_group": res_group} if res_group else None,
                materialize=False,
                conn=conn,
            )

    if inserted:
        return inserted
    return _existing_zone_pool_rows(db.get_world_roster(sid, include_legacy_rosters=False) or [], zid)


def _is_patron_eligible(row: Mapping[str, Any], exclude_ids: set[str]) -> bool:
    nid = str(row.get("npc_id") or "").strip().lower()
    name = str(row.get("name") or "").strip().lower()
    if (nid and nid in exclude_ids) or (name and name in exclude_ids):
        return False
    status = str(row.get("staff_status") or "active").strip().lower()
    if status in _INELIGIBLE_STAFF_STATUSES:
        return False
    basic = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
    for flag in ("deceased", "is_deceased", "arrested", "in_party"):
        if row.get(flag) or basic.get(flag):
            return False
    return True


def _build_zone_pool_partner_map(
    session_id: int,
    eligible_rows: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    by_person_key: dict[str, dict[str, Any]] = {}
    for row in eligible_rows:
        nm = str(row.get("name") or "").strip()
        if nm:
            by_person_key[rg.canonical_person_key(nm)] = row

    partner_by_npc_id: dict[str, dict[str, Any]] = {}
    for tie in db.get_session_active_social_ties(session_id) or []:
        if not isinstance(tie, Mapping):
            continue
        if str(tie.get("tie_type") or "").strip().lower() not in _ALL_PAIR_TIE_TYPES:
            continue
        row_a = by_person_key.get(str(tie.get("person_a_key") or ""))
        row_b = by_person_key.get(str(tie.get("person_b_key") or ""))
        if not row_a or not row_b:
            continue
        id_a = str(row_a.get("npc_id") or "")
        id_b = str(row_b.get("npc_id") or "")
        if not id_a or not id_b or id_a == id_b:
            continue
        if id_a not in partner_by_npc_id and id_b not in partner_by_npc_id:
            partner_by_npc_id[id_a] = row_b
            partner_by_npc_id[id_b] = row_a
    return partner_by_npc_id


def _patron_archetype_weight(
    row: Mapping[str, Any],
    archetype_weights: Mapping[str, Any],
) -> float:
    if not archetype_weights:
        return 1.0
    basic = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
    raw_arch = str(
        basic.get("zone_pool_archetype")
        or basic.get("archetype")
        or row.get("archetype")
        or row.get("role")
        or ""
    ).strip().lower().replace(" ", "_")
    if not raw_arch:
        return 1.0
    if raw_arch in archetype_weights:
        try:
            return max(0.05, float(archetype_weights[raw_arch]))
        except (TypeError, ValueError):
            return 1.0
    for k, v in archetype_weights.items():
        k_low = str(k or "").strip().lower().replace(" ", "_")
        if k_low and (k_low in raw_arch or raw_arch in k_low):
            try:
                return max(0.05, float(v))
            except (TypeError, ValueError):
                return 1.0
    return 1.0


def _weighted_shuffle_pool(
    pool: list[dict[str, Any]],
    archetype_weights: Mapping[str, Any],
    rng: random.Random,
) -> list[dict[str, Any]]:
    pool.sort(key=lambda r: str(r.get("npc_id") or ""))
    if not archetype_weights or len(pool) <= 1:
        rng.shuffle(pool)
        return pool
    scored: list[tuple[float, str, dict[str, Any]]] = []
    for row in pool:
        w = _patron_archetype_weight(row, archetype_weights)
        u = max(1e-9, rng.random())
        # Efraimidis-Spirakis weighted random ordering (descending key).
        scored.append((u ** (1.0 / w), str(row.get("npc_id") or ""), row))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in scored]


def select_zone_pool_patrons_for_node(
    session_id: int,
    node: Mapping[str, Any],
    *,
    zone_node: Mapping[str, Any],
    realm_node: Mapping[str, Any] | None = None,
    scen_key: str,
    day: int,
    block_key: str,
    desired_count: int,
    existing_ids: set[str] | None = None,
    facility_node_id: str | None = None,
    blueprint: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Deterministically select `zone_pool` patrons for a venue node.

    Applies ~50% Favorite Haunt preference for citizens whose `hangout_node_id` matches
    the room or its owning `FACILITY`, weights selection by `blueprint.patron_slots.archetype_weights`,
    and claims active `social_ties` pairs atomically when at least 2 seats remain.
    """
    _ = (realm_node, scen_key)
    sid = int(session_id or 0)
    cap = int(desired_count or 0)
    if sid <= 0 or cap <= 0 or not isinstance(node, Mapping) or not isinstance(zone_node, Mapping):
        return []

    nid = str(node.get("node_id") or node.get("id") or "").strip()
    zid = str(zone_node.get("node_id") or zone_node.get("id") or "").strip()
    if not nid or not zid:
        return []

    eff_fac_id = str(facility_node_id or "").strip()
    if not eff_fac_id and str(node.get("node_type") or "").strip().upper() == "ROOM":
        parent_id = str(node.get("parent_id") or "").strip()
        if parent_id and parent_id != zid:
            eff_fac_id = parent_id
    haunt_targets = {t for t in (nid, eff_fac_id) if t}

    raw_weights: Mapping[str, Any] = {}
    if isinstance(blueprint, Mapping):
        p_slots = blueprint.get("patron_slots")
        if isinstance(p_slots, Mapping) and isinstance(p_slots.get("archetype_weights"), Mapping):
            raw_weights = {
                str(k).strip().lower().replace(" ", "_"): v
                for k, v in p_slots["archetype_weights"].items()
                if str(k or "").strip()
            }

    exclude = {str(x).strip().lower() for x in (existing_ids or set()) if str(x or "").strip()}
    zone_rows = _existing_zone_pool_rows(db.get_world_roster(sid, include_legacy_rosters=False) or [], zid)
    eligible = [r for r in zone_rows if _is_patron_eligible(r, exclude)]
    if not eligible:
        return []

    partner_map = _build_zone_pool_partner_map(sid, eligible)
    session_seed = _get_session_seed(db.get_session_meta(sid), sid)
    rng = random.Random(
        _derive_seed_int(f"{session_seed}:{sid}:{int(day)}:{str(block_key).strip().lower()}:{nid}:zone_pool_patrons")
    )

    haunt_pool = [r for r in eligible if str(r.get("hangout_node_id") or "").strip() in haunt_targets]
    other_pool = [r for r in eligible if str(r.get("hangout_node_id") or "").strip() not in haunt_targets]
    haunt_pool = _weighted_shuffle_pool(haunt_pool, raw_weights, rng)
    other_pool = _weighted_shuffle_pool(other_pool, raw_weights, rng)

    selected: list[dict[str, Any]] = []
    claimed_ids: set[str] = set()

    def _pop_next(pool: list[dict[str, Any]], remaining: int) -> dict[str, Any] | None:
        if remaining == 1:
            for idx, cand in enumerate(pool):
                cid = str(cand.get("npc_id") or "")
                if cid in claimed_ids:
                    continue
                partner = partner_map.get(cid)
                if partner is None or str(partner.get("npc_id") or "") in claimed_ids:
                    return pool.pop(idx)
            # Never split an unclaimed active pair just to fill a trailing single seat.
            if selected:
                return None
        while pool:
            cand = pool.pop(0)
            cid = str(cand.get("npc_id") or "")
            if cid and cid not in claimed_ids:
                return cand
        return None

    while len(selected) < cap and (haunt_pool or other_pool):
        remaining = cap - len(selected)
        pick_haunt = bool(haunt_pool) and (not other_pool or rng.random() < 0.5)
        primary = _pop_next(haunt_pool if pick_haunt else other_pool, remaining)
        if primary is None:
            primary = _pop_next(other_pool if pick_haunt else haunt_pool, remaining)
        if primary is None:
            break

        prim_id = str(primary.get("npc_id") or "")
        selected.append(primary)
        claimed_ids.add(prim_id)

        partner = partner_map.get(prim_id)
        if partner is not None and len(selected) < cap:
            part_id = str(partner.get("npc_id") or "")
            if part_id and part_id not in claimed_ids:
                selected.append(partner)
                claimed_ids.add(part_id)

    return selected[:cap]
