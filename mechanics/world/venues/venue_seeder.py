"""
Lazy Seed-Deterministic Venue Seeder, Roaming Merchants & Staff-Bound Shop Availability.

Pure closed-world authority backed by SQLite `world_nodes`, `world_roster`, and `world_events`.
Enforces Ruling 5 (canonical enums in `db/social/roster_adapters.py`) and Ruling 6 (`include_legacy_rosters=False`).
"""
from __future__ import annotations

import hashlib
import random
import re
import sqlite3
from typing import Any, Mapping

import db
from content import load_venue_profiles_catalog, namegen, scenario_data
from db.social.roster_adapters import ALLOWED_SHIFT_PROFILES, slugify_npc_id
from mechanics.world.presence.anchor_schedule import (
    SHIFT_PROFILES,
    is_npc_on_active_shift,
    resolve_anchor_effective_node,
    resolve_counter_clerk_handoff,
)
from mechanics.world.presence.calendar_schedule_ctx import (
    build_calendar_schedule_context,
    is_node_festival_hub_zone,
    is_node_indoor,
    is_winter_season,
)
from mechanics.social.relationships.relationships_engine import safe_get_contacts
from mechanics.world.locations import (
    get_available_merchant_types_for_location,
    is_school_scenario,
    location_has_merchant_shop,
)
from mechanics.world.locations.residence_fog import SHARED_ABSTRACT_RESIDENCE_NODE
from mechanics.world.presence.schedule_blocks import get_time_block_key
from mechanics.world.venues.slot_modifiers import evaluate_venue_slot_modifiers
from mechanics.world.venues.slot_resolver import (
    find_slot_secret,
    resolve_node_slot_blueprint,
    resolve_zone_demographic_policy,
)
from mechanics.world.venues.venue_templates import (
    FESTIVAL_EVENT_SUBTYPES,
    PRIVATE_RESIDENCE_KEYWORDS,
    ROAMER_EXCLUDE_KEYWORDS,
    ROAMER_HUB_KEYWORDS,
    get_crowd_flavor_text,
    is_civic_or_multi_wing_hub_node,
    is_kiosk_location,
    is_node_staffable,
    parse_node_state,
    resolve_slot_fill_role_spec,
    select_venue_template,
)


_SHIFT_REPRESENTATIVE_MINUTE: dict[str, int] = {
    "day": 600,
    "evening": 960,
    "night": 1320,
    "student": 600,
    "rotating": 600,
    "roaming_merchant": 600,
}


def _availability_result(
    *,
    available: bool,
    reason: str,
    reason_message: str,
    staff_npc: dict[str, Any] | None = None,
    facility_node_id: str = "",
    open_merchant_archetypes: list[str] | None = None,
    shared_vendors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    res: dict[str, Any] = {
        "available": bool(available),
        "reason": str(reason),
        "reason_message": str(reason_message),
        "staff_npc": dict(staff_npc) if isinstance(staff_npc, dict) else None,
        "facility_node_id": str(facility_node_id or ""),
    }
    if open_merchant_archetypes is not None:
        res["open_merchant_archetypes"] = list(open_merchant_archetypes)
    elif isinstance(staff_npc, Mapping):
        b = staff_npc.get("basic_info") if isinstance(staff_npc.get("basic_info"), Mapping) else {}
        res["open_merchant_archetypes"] = [
            str(a).strip() for a in (b.get("merchant_archetypes") or ()) if str(a or "").strip()
        ]
    if shared_vendors:
        res["shared_vendors"] = [dict(v) for v in shared_vendors if isinstance(v, Mapping)]
    return res


def _derive_seed_int(seed_material: str) -> int:
    return int(hashlib.sha256(seed_material.encode("utf-8")).hexdigest()[:16], 16)


def _get_session_seed(session: Mapping[str, Any] | None, session_id: int) -> str:
    sess = session if isinstance(session, Mapping) else (db.get_session_meta(session_id) if session_id > 0 else None)
    return str((sess or {}).get("world_seed") or (sess or {}).get("rng_seed") or session_id)


def _collect_taken_names_and_ids(session_id: int) -> tuple[set[str], set[str]]:
    taken_names: set[str] = set()
    taken_ids: set[str] = set()
    if int(session_id or 0) <= 0:
        return taken_names, taken_ids
    for row in safe_get_contacts(session_id, ensure_scene=False, resolve_relations=False) + (db.get_world_roster(session_id, include_legacy_rosters=False) or []):
        rname = str(row.get("name") or "").strip().lower()
        rid = str(row.get("npc_id") or "").strip().lower()
        if rname:
            taken_names.add(rname)
        if rid:
            taken_ids.add(rid)
    return taken_names, taken_ids


def _generate_unique_seeded_profile(
    *,
    seed_base: str,
    scen_key: str,
    taken_names: set[str],
    taken_ids: set[str],
    shift_profile: str,
    is_24h: bool,
    is_unique: bool,
    facility_node_id: str,
    roaming_route: list[str] | None = None,
    check_open_day: int | None = None,
) -> tuple[str, str, str]:
    chosen_id, chosen_name, chosen_gender = "", "", "female"
    fallback_candidate: tuple[str, str, str] | None = None
    for attempt in range(32):
        material = seed_base if attempt == 0 else f"{seed_base}:salt:{attempt}"
        profile = namegen.generate_npc_profile(scenario=scen_key, rng=random.Random(_derive_seed_int(material))) or {}
        name = str(profile.get("name") or f"Merchant {attempt + 1}").strip()
        gender = str(profile.get("gender") or "female").strip()
        if name.lower() in taken_names:
            continue

        base_slug = slugify_npc_id(name) or f"npc_{attempt + 1}"
        cand_id = base_slug
        if cand_id.lower() in taken_ids:
            cand_id = next((f"{base_slug}_{i}" for i in range(2, 40) if f"{base_slug}_{i}".lower() not in taken_ids), f"{base_slug}_{attempt}")
        if fallback_candidate is None:
            fallback_candidate = (cand_id, name, gender)

        # Avoid deterministic weekly rest day landing right on Day 1 or on a replacement hire's onboarding day.
        # _canonical_seed_key hashes "name" first, so stepping to a new deterministic name on collision is required.
        if check_open_day is not None and not is_24h and shift_profile not in ("student", "roaming_merchant"):
            rep_min = _SHIFT_REPRESENTATIVE_MINUTE.get(shift_profile, 600)
            probe_npc = {
                "npc_id": cand_id, "name": name, "origin": "venue_seed", "shift_profile": shift_profile,
                "staff_status": "active", "workplace_node_id": facility_node_id,
                "roaming_route": list(roaming_route or []), "is_unique_proprietor": is_unique,
                "basic_info": {"name": name, "is_24h_station": is_24h},
            }
            on_shift, _ = is_npc_on_active_shift(probe_npc, rep_min, current_day=check_open_day, scen_key=scen_key, session_id=None)
            if not on_shift:
                continue

        chosen_id, chosen_name, chosen_gender = cand_id, name, gender
        break

    if not chosen_id:
        for fb_idx in range(32):
            fallback_seed = _derive_seed_int(f"{seed_base}:fallback:{fb_idx}")
            fb_name = f"Merchant {fallback_seed % 9000 + 1000}"
            fb_id = slugify_npc_id(fb_name)
            if fb_name.lower() in taken_names or fb_id.lower() in taken_ids:
                continue
            if check_open_day is not None and not is_24h and shift_profile not in ("student", "roaming_merchant"):
                rep_min = _SHIFT_REPRESENTATIVE_MINUTE.get(shift_profile, 600)
                probe_fb = {
                    "npc_id": fb_id, "name": fb_name, "origin": "venue_seed", "shift_profile": shift_profile,
                    "staff_status": "active", "workplace_node_id": facility_node_id,
                    "roaming_route": list(roaming_route or []), "is_unique_proprietor": is_unique,
                    "basic_info": {"name": fb_name, "is_24h_station": is_24h},
                }
                if not is_npc_on_active_shift(probe_fb, rep_min, current_day=check_open_day, scen_key=scen_key, session_id=None)[0]:
                    continue
            chosen_id, chosen_name = fb_id, fb_name
            break
        if not chosen_id and fallback_candidate is not None:
            chosen_id, chosen_name, chosen_gender = fallback_candidate
        elif not chosen_id:
            fallback_seed = _derive_seed_int(f"{seed_base}:fallback")
            chosen_id = f"seeded_npc_{fallback_seed % 1000000}"
            chosen_name = f"Merchant {fallback_seed % 900 + 100}"

    taken_names.add(chosen_name.lower())
    taken_ids.add(chosen_id.lower())
    return chosen_id, chosen_name, chosen_gender


def _build_roster_payload(
    *,
    npc_id: str,
    name: str,
    gender: str,
    role: str,
    occupation: str,
    origin: str,
    workplace_node_id: str,
    shift_profile: str,
    merchant_archetypes: list[str] | tuple[str, ...],
    venue_name: str = "",
    staff_status_day: int = 0,
    is_unique_proprietor: bool = False,
    is_24h_station: bool = False,
    roaming_route: list[str] | None = None,
    extra_basic_info: dict[str, Any] | None = None,
    scen_key: str = "",
    age_group: str = "",
    race: str = "",
) -> dict[str, Any]:
    from mechanics.characters.races import roll_scenario_npc_race
    from mechanics.characters.rosters.roster_tags import (
        AGE_GROUP_ADULT,
        AGE_GROUP_YOUNG_ADULT,
        derive_age_group,
        is_adult_age_group,
        normalize_age_group,
    )

    eff_age = normalize_age_group(
        age_group or ((extra_basic_info or {}).get("age_group") if isinstance(extra_basic_info, dict) else "")
    )
    if not eff_age:
        eff_age = derive_age_group(
            role=role or occupation,
            social_role_type="adult_service",
            scen_key=scen_key or "fantasy",
        )
        if is_unique_proprietor and eff_age == AGE_GROUP_YOUNG_ADULT:
            eff_age = AGE_GROUP_ADULT
        if not is_adult_age_group(eff_age):
            eff_age = AGE_GROUP_YOUNG_ADULT

    eff_scen = scen_key or "fantasy"
    eff_race = str(
        race
        or ((extra_basic_info or {}).get("race") if isinstance(extra_basic_info, dict) else "")
        or ""
    ).strip() or roll_scenario_npc_race(eff_scen, seed=f"{npc_id}:{name}")

    basic: dict[str, Any] = {
        "role": role,
        "occupation": occupation,
        "race": eff_race,
        "age_group": eff_age,
        "merchant_archetypes": list(merchant_archetypes or ()),
        "is_24h_station": bool(is_24h_station),
        "is_unique_proprietor": bool(is_unique_proprietor),
        "is_contact_eligible": True,
    }
    if venue_name:
        basic["venue_name"] = venue_name
        basic["work_location_label"] = venue_name
    if extra_basic_info:
        basic.update(extra_basic_info)

    payload: dict[str, Any] = {
        "npc_id": npc_id,
        "name": name,
        "gender": gender,
        "race": eff_race,
        "role": role,
        "origin": origin,
        "tier_status": "seeded",
        "workplace_node_id": workplace_node_id,
        "home_node_id": SHARED_ABSTRACT_RESIDENCE_NODE,
        "shift_profile": shift_profile,
        "staff_status": "active",
        "staff_status_day": int(staff_status_day),
        "is_unique_proprietor": bool(is_unique_proprietor),
        "basic_info": basic,
    }
    if roaming_route is not None:
        payload["roaming_route"] = list(roaming_route)
    return payload


_MERCHANT_ROLE_TOKENS: tuple[str, ...] = (
    "merchant",
    "shopkeeper",
    "stallkeeper",
    "innkeeper",
    "vendor",
    "apothecary",
    "artisan",
    "peddler",
    "trader",
    "broker",
    "proprietor",
)

_EXISTING_VENUE_ORIGINS: frozenset[str] = frozenset({
    "venue_seed",
    "replacement_hire",
    "district_merchant",
    "civic_staff",
    "campus_seed",
    "faction_officer",
})

_CUSTOM_ROLE_DEFAULTS: dict[str, dict[str, Any]] = {
    "apothecary": {"role": "Apothecary", "occupation": "Apothecary", "shift": "day", "merchant_archetypes": ("potion_merchant", "magic_merchant"), "allow_24h": False},
    "archivist": {"role": "Archivist", "occupation": "Archivist", "shift": "day", "merchant_archetypes": (), "allow_24h": False},
    "attendant": {"role": "Floor Attendant", "occupation": "Attendant", "shift": "day", "merchant_archetypes": (), "allow_24h": False},
    "barista": {"role": "Barista", "occupation": "Barista", "shift": "day", "merchant_archetypes": ("cafe_merchant", "food_merchant"), "allow_24h": True},
    "bartender": {"role": "Bartender", "occupation": "Bartender", "shift": "evening", "merchant_archetypes": ("food_merchant", "nightclub_merchant"), "allow_24h": True},
    "blacksmith": {"role": "Blacksmith", "occupation": "Blacksmith", "shift": "day", "merchant_archetypes": ("weapon_merchant", "armor_merchant"), "allow_24h": False},
    "cashier": {"role": "Shop Clerk", "occupation": "Cashier", "shift": "day", "merchant_archetypes": ("general_merchant", "food_merchant"), "allow_24h": True},
    "chef": {"role": "Line Chef", "occupation": "Chef", "shift": "day", "merchant_archetypes": ("food_merchant", "restaurant_merchant"), "allow_24h": True},
    "clerk": {"role": "Front Desk Clerk", "occupation": "Clerk", "shift": "day", "merchant_archetypes": (), "allow_24h": False},
    "guard": {"role": "Security Guard", "occupation": "Guard", "shift": "day", "merchant_archetypes": (), "allow_24h": True},
    "manager": {"role": "Floor Manager", "occupation": "Manager", "shift": "day", "merchant_archetypes": (), "allow_24h": False},
    "nurse": {"role": "Clinic Nurse", "occupation": "Nurse", "shift": "day", "merchant_archetypes": ("potion_merchant",), "allow_24h": True},
    "receptionist": {"role": "Receptionist", "occupation": "Receptionist", "shift": "day", "merchant_archetypes": (), "allow_24h": True},
    "server": {"role": "Server", "occupation": "Server", "shift": "day", "merchant_archetypes": ("cafe_merchant", "food_merchant", "restaurant_merchant"), "allow_24h": True},
    "shopkeeper": {"role": "Shopkeeper", "occupation": "Shopkeeper", "shift": "day", "merchant_archetypes": ("general_merchant", "food_merchant"), "allow_24h": False},
    "waitress": {"role": "Server", "occupation": "Server", "shift": "day", "merchant_archetypes": ("cafe_merchant", "food_merchant", "restaurant_merchant"), "allow_24h": True},
}

_NAME_STOP_TAGS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("pier", ("pier", "wharf", "dock")),
    ("harbor", ("harbor", "harbour", "port", "marina", "coastal")),
    ("night_market", ("night market", "lantern market", "night bazaar")),
    ("park", ("park", "garden", "botanical")),
    ("sanctuary_street", ("sanctuary", "shrine", "temple")),
    ("university_quad", ("university", "campus quad", "student union", "college")),
    ("transit_hub", ("transit", "terminal", "station", "metro")),
    ("industrial_yard", ("industrial", "warehouse", "freight", "yard")),
    ("undercity", ("undercity", "backstreet", "subterranean")),
    ("commercial_hub", ("plaza", "bazaar", "market", "crossroads", "commercial", "square", "arcade", "mall")),
)

_TURNOVER_DELAY_DAYS: dict[str, int | None] = {
    "unique": None,
    "commercial": 3,
    "institutional": 1,
}


def _normalize_scenario_key(scen_key: str) -> str:
    sk = str(scen_key or "").strip().lower()
    if not sk:
        return "fantasy"
    return str(scenario_data.COMMON_SCENARIO_ALIASES.get(sk, sk)).strip().lower()


def _resolve_node_hierarchy_context(
    session_id: int,
    node: Mapping[str, Any] | None,
    nodes_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
    if not isinstance(node, Mapping):
        return None, None, None, None
    zone_node: dict[str, Any] | None = None
    realm_node: dict[str, Any] | None = None
    facility_node: dict[str, Any] | None = None
    parent_node: dict[str, Any] | None = None
    cur_type = str(node.get("node_type") or "").strip().upper()
    if cur_type == "ZONE":
        zone_node = dict(node)
    elif cur_type == "REALM":
        realm_node = dict(node)
    elif cur_type == "FACILITY":
        facility_node = dict(node)

    ancestors: list[Mapping[str, Any]] = []
    if nodes_by_id is not None:
        seen: set[str] = set()
        pid = str(node.get("parent_id") or "").strip()
        while pid and pid not in seen:
            seen.add(pid)
            parent = nodes_by_id.get(pid)
            if not isinstance(parent, Mapping):
                break
            ancestors.append(parent)
            pid = str(parent.get("parent_id") or "").strip()
    elif int(session_id or 0) > 0:
        nid = str(node.get("node_id") or node.get("id") or "").strip()
        if nid:
            ancestors = list(db.get_node_ancestors(int(session_id), nid) or [])

    if ancestors:
        parent_node = dict(ancestors[0])
    for anc in ancestors:
        if not isinstance(anc, Mapping):
            continue
        atype = str(anc.get("node_type") or "").strip().upper()
        if facility_node is None and atype == "FACILITY":
            facility_node = dict(anc)
        if zone_node is None and atype == "ZONE":
            zone_node = dict(anc)
        if realm_node is None and atype == "REALM":
            realm_node = dict(anc)
    return zone_node, realm_node, facility_node, parent_node


def _resolve_node_zone_and_realm(
    session_id: int,
    node: Mapping[str, Any] | None,
    nodes_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    zone_node, realm_node, _, _ = _resolve_node_hierarchy_context(session_id, node, nodes_by_id=nodes_by_id)
    return zone_node, realm_node


def _pick_species_from_policy(demo_policy: Mapping[str, Any] | None, seed_material: str) -> str:
    if not isinstance(demo_policy, Mapping):
        return ""
    raw_pool = demo_policy.get("species_pool")
    if not isinstance(raw_pool, (list, tuple)):
        return ""
    pool = [str(s).strip() for s in raw_pool if str(s or "").strip()]
    if not pool:
        return ""
    idx = _derive_seed_int(seed_material) % len(pool)
    return pool[idx]


def _resolve_slot_turnover_policy(spec: Mapping[str, Any], *, is_unique: bool = False) -> str:
    raw = str(spec.get("turnover_policy") or "").strip().lower()
    if is_unique or raw == "unique" or bool(spec.get("is_unique_proprietor")):
        return "unique"
    if raw == "institutional":
        return "institutional"
    return "commercial"


def _resolve_casualty_turnover_policy(
    row: Mapping[str, Any],
    node: Mapping[str, Any] | None,
    scen_key: str,
) -> str:
    basic = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
    raw = str(basic.get("turnover_policy") or row.get("turnover_policy") or "").strip().lower()
    if bool(row.get("is_unique_proprietor") or basic.get("is_unique_proprietor")) or raw == "unique":
        return "unique"
    if raw in ("institutional", "commercial"):
        return raw

    if isinstance(node, Mapping):
        vsk = str(basic.get("venue_slot_key") or "").strip()
        target_skey = vsk.split(":", 1)[1].strip().lower() if ":" in vsk else ""
        row_role = str(row.get("role") or basic.get("role") or "").strip().lower()
        _cas_z, _cas_r, _cas_f, _cas_p = _resolve_node_hierarchy_context(int(row.get("session_id") or 0), node)
        bp = resolve_node_slot_blueprint(
            node,
            scen_key=scen_key,
            zone_node=_cas_z,
            realm_node=_cas_r,
            facility_node=_cas_f,
            parent_node=_cas_p,
        )
        for slot in bp.get("staff_slots") or ():
            if not isinstance(slot, Mapping):
                continue
            skey = str(slot.get("slot_key") or "").strip().lower()
            srole = str(slot.get("role") or "").strip().lower()
            if (target_skey and skey == target_skey) or (row_role and srole == row_role):
                return _resolve_slot_turnover_policy(slot)
    return "commercial"


def _is_merchant_like_entry(entry: Mapping[str, Any], *, check_role_tokens: bool = True) -> bool:
    basic = entry.get("basic_info") if isinstance(entry.get("basic_info"), Mapping) else {}
    if bool(entry.get("is_merchant") or basic.get("is_merchant")):
        return True
    archs = basic.get("merchant_archetypes") or entry.get("merchant_archetypes")
    if isinstance(archs, (list, tuple)) and any(str(a or "").strip() for a in archs):
        return True
    if str(basic.get("merchant_type") or entry.get("merchant_type") or "").strip():
        return True
    if check_role_tokens:
        role_low = f"{entry.get('role') or ''} {basic.get('role') or ''} {basic.get('occupation') or ''}".lower()
        return any(tok in role_low for tok in _MERCHANT_ROLE_TOKENS)
    return False


def _has_anchored_named_merchant(
    session_id: int,
    facility_node_id: str,
    session: Mapping[str, Any] | None,
    existing_all: list[dict[str, Any]],
) -> bool:
    nid_low = str(facility_node_id or "").strip().lower()
    if not nid_low:
        return False

    for row in existing_all:
        if not isinstance(row, Mapping):
            continue
        origin = str(row.get("origin") or "").strip().lower()
        basic = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
        is_named_source = (
            bool(row.get("is_folklore_villager") or basic.get("is_folklore_villager"))
            or str(row.get("anomalous_npc_tag") or basic.get("anomalous_npc_tag") or "").strip().lower()
            in ("folklore_villager", "folklore_local")
            or origin in ("quest_seed", "legacy_adapter", "zone_pool", "district_merchant")
        )
        if is_named_source and _is_merchant_like_entry(row):
            return True

    folklore_list: Any = None
    if isinstance(session, Mapping) and isinstance(session.get("folklore_villager_roster"), list):
        folklore_list = session.get("folklore_villager_roster")
    elif isinstance(session, Mapping) and session.get("extra_json"):
        raw_ex = parse_node_state({"state_json": session.get("extra_json")})
        if isinstance(raw_ex.get("folklore_villager_roster"), list):
            folklore_list = raw_ex.get("folklore_villager_roster")
    if folklore_list is None and int(session_id or 0) > 0:
        full_sess = db.get_session(int(session_id)) or {}
        raw_fk = full_sess.get("folklore_villager_roster")
        if isinstance(raw_fk, list):
            folklore_list = raw_fk
        elif full_sess.get("extra_json"):
            raw_ex2 = parse_node_state({"state_json": full_sess.get("extra_json")})
            if isinstance(raw_ex2.get("folklore_villager_roster"), list):
                folklore_list = raw_ex2.get("folklore_villager_roster")

    if isinstance(folklore_list, list):
        for entry in folklore_list:
            if not isinstance(entry, Mapping):
                continue
            wp_targets = {
                str(entry.get(k) or "").strip().lower()
                for k in ("workplace_node_id", "home_node_id", "home_node")
                if str(entry.get(k) or "").strip()
            }
            if nid_low in wp_targets and _is_merchant_like_entry(entry):
                return True
    return False


def _try_resolve_faction_bound_slot_holder(
    session_id: int,
    node: Mapping[str, Any],
    slot_spec: Mapping[str, Any],
    *,
    scen_key: str,
    turn_number: int,
) -> dict[str, Any] | None:
    """Resolve `bind_faction_rank` via canonical `resolve_faction_bound_slot_holder()` without minting duplicates."""
    _ = (scen_key, turn_number)
    bind_spec = slot_spec.get("bind_faction_rank")
    if not isinstance(bind_spec, Mapping):
        return None
    from mechanics.social.factions.factions_engine import resolve_faction_bound_slot_holder

    facility_nid = str(node.get("node_id") or "").strip()
    resolved = resolve_faction_bound_slot_holder(session_id, bind_spec, facility_node_id=facility_nid)
    if not isinstance(resolved, Mapping) or resolved.get("state") != "npc":
        return None
    npc_id = str(resolved.get("npc_id") or "").strip()
    if not npc_id:
        return None
    row = db.get_world_roster_npc(session_id, npc_id, include_legacy_rosters=False)
    return dict(row) if isinstance(row, Mapping) else None


def _build_slot_extra_basic_info(
    node_id: str,
    slot_key: str,
    spec: Mapping[str, Any],
    *,
    scen_key: str,
    turnover_policy: str,
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    basic: dict[str, Any] = {
        "venue_slot_key": f"{node_id}:{slot_key}",
        "turnover_policy": turnover_policy,
    }
    if spec.get("public_role"):
        basic["public_role"] = str(spec["public_role"])
    if spec.get("age_policy"):
        basic["age_policy"] = str(spec["age_policy"])
    if spec.get("faction_scope"):
        basic["faction_scope"] = str(spec["faction_scope"])
    if spec.get("secondary_station_node_id"):
        basic["secondary_station_node_id"] = str(spec["secondary_station_node_id"])
    if spec.get("secondary_station_schedule"):
        basic["secondary_station_schedule"] = str(spec["secondary_station_schedule"])
    npc_tag = str(spec.get("anomalous_npc_tag") or "").strip()
    if npc_tag:
        basic["anomalous_npc_tag"] = npc_tag
        if npc_tag == "folklore_local":
            basic["can_recruit_companion"] = False

    secret = find_slot_secret(scen_key, node_id, slot_key)
    if isinstance(secret, Mapping):
        if secret.get("hidden_secret"):
            basic["hidden_secret"] = str(secret["hidden_secret"])
        if secret.get("hidden_secret_telltale"):
            basic["hidden_secret_telltale"] = str(secret["hidden_secret_telltale"])
        if "hidden_awakened" in secret:
            basic["hidden_awakened"] = bool(secret["hidden_awakened"])
        if secret.get("secret_faction"):
            basic["secret_faction"] = str(secret["secret_faction"])

    if extra_fields:
        basic.update(extra_fields)
    return basic


def _load_active_macro_events_safe(session_id: int) -> list[dict[str, Any]]:
    if int(session_id or 0) <= 0:
        return []
    try:
        rows = db.get_world_events(int(session_id), entity_type="macro_event", include_hidden=False, statuses=("active",)) or []
        return [r for r in rows if isinstance(r, dict)]
    except (sqlite3.Error, ValueError, TypeError):
        return []


def ensure_venue_staff_seeded(
    session_id: int,
    facility_node_id: str,
    scen_key: str = "fantasy",
    current_day: int = 1,
    turn_number: int = 0,
    session: Mapping[str, Any] | None = None,
    *,
    world_events: list[dict[str, Any]] | None = None,
    calendar_ctx: Mapping[str, Any] | Any | None = None,
    world_scars: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """
    Lazily and deterministically seed blueprint-driven venue staff for a staffable world node.

    Honors explicit slot blueprints, slot modifiers (lockdown cordon injection & WorldScar suppression),
    named folklore merchant non-duplication, optional `bind_faction_rank` hook, and `slot_secrets.json`.
    """
    _ = current_day
    sid = int(session_id or 0)
    nid = str(facility_node_id or "").strip()
    if sid <= 0 or not nid:
        return []

    node = db.get_world_node(sid, nid)
    if not isinstance(node, dict):
        return []
    session = dict(session) if isinstance(session, Mapping) else (db.get_session_meta(sid) or {})
    eff_scen = str(scen_key or session.get("scenario") or "fantasy").strip() or "fantasy"

    eff_events = world_events if world_events is not None else _load_active_macro_events_safe(sid)
    slot_mods = evaluate_venue_slot_modifiers(
        node,
        world_events=eff_events,
        calendar_ctx=calendar_ctx,
        world_scars=world_scars,
    )
    if slot_mods.get("suppressed"):
        return []

    injected_slots = [dict(s) for s in (slot_mods.get("injected_staff_slots") or ()) if isinstance(s, Mapping)]
    is_staffable = is_node_staffable(node, scen_key=eff_scen)
    if not is_staffable and not injected_slots:
        return []

    if not db.is_in_readonly_uow() and str(node.get("node_type") or "").strip().upper() == "ROOM":
        for child_r in (db.get_session_world_nodes(sid) or []):
            child_id = str(child_r.get("node_id") or "").strip()
            if not child_id or child_id == nid or str(child_r.get("parent_id") or "").strip() != nid:
                continue
            if str(child_r.get("node_type") or "").strip().upper() != "ROOM":
                continue
            s_meta = parse_node_state(child_r)
            if s_meta.get("is_minor_club_hq") or s_meta.get("has_merchant_shop"):
                continue
            s_priv = str(child_r.get("privacy_level") or "").strip().lower()
            s_role = str(child_r.get("space_role") or s_meta.get("space_role") or "").strip().lower()
            if not (s_role == "alcove" or s_meta.get("is_discreet") or s_priv in ("private", "discreet", "semi_private")):
                continue
            for sr in (db.get_world_roster(sid, workplace_node_id=child_id, include_legacy_rosters=False) or []):
                if str(sr.get("origin") or "").strip().lower() == "venue_seed":
                    b_sr = dict(sr.get("basic_info") or {}) if isinstance(sr.get("basic_info"), Mapping) else {}
                    b_sr["workplace_node_id"] = nid
                    db.upsert_world_roster_npc(
                        sid,
                        {**sr, "workplace_node_id": nid, "basic_info": b_sr},
                        turn_number=int(turn_number or 0),
                    )

    existing_all = db.get_world_roster(sid, workplace_node_id=nid, include_legacy_rosters=False) or []
    existing = [
        r for r in existing_all
        if str(r.get("origin") or "").strip().lower() in _EXISTING_VENUE_ORIGINS
    ]
    def _apply_student_part_time_overlays(
        specs: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...],
    ) -> None:
        if db.is_in_readonly_uow() or not (
            is_school_scenario(eff_scen) or scenario_data.has_school_campus_mechanics(eff_scen)
        ):
            return
        for spec in specs:
            if not isinstance(spec, Mapping) or not bool(spec.get("allow_student_part_time")):
                continue
            pt_slot_key = str(spec.get("slot_key") or "").strip()
            if pt_slot_key:
                assign_or_resolve_student_part_time_overlay(
                    sid, nid, pt_slot_key, scen_key=eff_scen
                )

    has_non_faction_staff = any(
        str(r.get("origin") or "").strip().lower() != "faction_officer"
        for r in existing
    )
    if has_non_faction_staff and not injected_slots:
        if not db.is_in_readonly_uow() and (
            is_school_scenario(eff_scen) or scenario_data.has_school_campus_mechanics(eff_scen)
        ):
            zone_node, realm_node, facility_node, parent_node = _resolve_node_hierarchy_context(sid, node)
            blueprint = resolve_node_slot_blueprint(
                node,
                scen_key=eff_scen,
                zone_node=zone_node,
                realm_node=realm_node,
                facility_node=facility_node,
                parent_node=parent_node,
            )
            _apply_student_part_time_overlays(blueprint.get("staff_slots") or ())
        return existing

    existing_slot_keys = {
        str((r.get("basic_info") or {}).get("venue_slot_key") or "").strip()
        for r in existing_all
        if isinstance(r.get("basic_info"), Mapping)
    }

    zone_node, realm_node, facility_node, parent_node = _resolve_node_hierarchy_context(sid, node)
    blueprint = resolve_node_slot_blueprint(
        node,
        scen_key=eff_scen,
        zone_node=zone_node,
        realm_node=realm_node,
        facility_node=facility_node,
        parent_node=parent_node,
    )
    demo_policy = resolve_zone_demographic_policy(zone_node, realm_node=realm_node, scen_key=eff_scen)

    base_slots: list[dict[str, Any]] = []
    if not has_non_faction_staff and is_staffable:
        all_bp_slots = [dict(s) for s in (blueprint.get("staff_slots") or ()) if isinstance(s, Mapping)]
        base_slots = [
            s for idx_s, s in enumerate(all_bp_slots)
            if idx_s < 4 or str(s.get("seed_mode") or "").strip().lower() == "eager"
        ]
    role_specs = base_slots + [
        s for s in injected_slots if f"{nid}:{str(s.get('slot_key') or '').strip()}" not in existing_slot_keys
    ]
    if not role_specs:
        return existing

    has_named_merchant = _has_anchored_named_merchant(sid, nid, session, existing_all)
    session_seed = _get_session_seed(session, sid)
    node_name = str(node.get("name") or nid).strip()
    node_meta = parse_node_state(node)

    taken_names, taken_ids = _collect_taken_names_and_ids(sid)
    seeded_rows: list[dict[str, Any]] = list(existing)
    seeded_ids_low = {str(r.get("npc_id") or "").strip().lower() for r in seeded_rows if r.get("npc_id")}
    for slot_idx, spec in enumerate(role_specs):
        slot_key = str(spec.get("slot_key") or slugify_npc_id(spec.get("role") or f"slot_{slot_idx}")).strip()
        if spec.get("bind_faction_rank"):
            bound_row = _try_resolve_faction_bound_slot_holder(
                sid, node, spec, scen_key=eff_scen, turn_number=int(turn_number or 0)
            )
            if isinstance(bound_row, dict):
                b_nid_low = str(bound_row.get("npc_id") or "").strip().lower()
                if b_nid_low and b_nid_low not in seeded_ids_low:
                    seeded_rows.append(bound_row)
                    seeded_ids_low.add(b_nid_low)
            continue

        is_merchant_slot = _is_merchant_like_entry(spec, check_role_tokens=False) or any(
            tok in str(spec.get("occupation") or spec.get("role") or "").lower()
            for tok in ("shopkeeper", "stallkeeper", "innkeeper", "proprietor", "merchant")
        )
        if has_named_merchant and is_merchant_slot and not spec.get("injected_by_event"):
            continue

        is_unique = bool(
            spec.get("is_unique_proprietor")
            or str(spec.get("turnover_policy") or "").strip().lower() == "unique"
            or (slot_idx == 0 and not existing and node_meta.get("is_unique_proprietor"))
        )
        turnover_policy = _resolve_slot_turnover_policy(spec, is_unique=is_unique)
        is_24h = bool(spec.get("is_24h_station"))
        shift_profile = str(spec.get("shift_profile") or "day").strip()
        if shift_profile not in ALLOWED_SHIFT_PROFILES:
            shift_profile = "day"

        npc_id, name, gender = _generate_unique_seeded_profile(
            seed_base=f"{session_seed}:{nid}:{slot_idx}",
            scen_key=eff_scen,
            taken_names=taken_names,
            taken_ids=taken_ids,
            shift_profile=shift_profile,
            is_24h=is_24h,
            is_unique=is_unique,
            facility_node_id=nid,
            check_open_day=1 if (slot_idx == 0 and not existing) else None,
        )
        extra_basic = _build_slot_extra_basic_info(
            nid,
            slot_key,
            spec,
            scen_key=eff_scen,
            turnover_policy=turnover_policy,
        )
        policy_race = _pick_species_from_policy(demo_policy, f"{session_seed}:{nid}:{slot_key}:species")
        payload = _build_roster_payload(
            npc_id=npc_id,
            name=name,
            gender=gender,
            role=str(spec.get("role") or spec.get("public_role") or "Staff"),
            occupation=str(spec.get("occupation") or spec.get("role") or "Staff"),
            origin="venue_seed",
            workplace_node_id=nid,
            shift_profile=shift_profile,
            merchant_archetypes=spec.get("merchant_archetypes") or (),
            venue_name=node_name,
            is_unique_proprietor=is_unique,
            is_24h_station=is_24h,
            extra_basic_info=extra_basic,
            scen_key=eff_scen,
            race=policy_race,
        )
        row = db.upsert_world_roster_npc(sid, payload, turn_number=int(turn_number or 0))
        if isinstance(row, dict):
            seeded_rows.append(row)

    if seeded_rows:
        _apply_student_part_time_overlays(role_specs)

    return seeded_rows


def _collect_roamer_stop_tags(
    node: Mapping[str, Any],
    zone_node: Mapping[str, Any] | None,
    blueprint: Mapping[str, Any],
    eff_scen: str,
) -> tuple[set[str], set[str]]:
    """Return `(explicit_tags, fallback_tags)` for declarative roaming-vendor matching (zero hardcoded node IDs)."""
    _ = eff_scen
    explicit_tags: set[str] = set()
    fallback_tags: set[str] = set()
    state = parse_node_state(node)
    z_state = parse_node_state(zone_node)

    raw_profile = str(state.get("venue_profile") or "").strip().lower()
    if raw_profile and raw_profile != "none":
        explicit_tags.add(raw_profile)

    for src in (state, z_state):
        for key in ("profile_tags", "venue_tags", "zone_tags"):
            raw_list = src.get(key)
            if isinstance(raw_list, (list, tuple, set)):
                for tok in raw_list:
                    clean = str(tok or "").strip().lower()
                    if clean:
                        explicit_tags.add(clean)

    if isinstance(z_state.get("demographic_policy"), Mapping):
        pool_key = str(z_state["demographic_policy"].get("pool_key") or "").strip().lower()
        if pool_key and pool_key != "default":
            fallback_tags.add(pool_key)

    bp_profile = str(blueprint.get("profile_key") or "").strip().lower()
    if bp_profile and bp_profile != "none":
        fallback_tags.add(bp_profile)

    has_explicit_venue_tags = bool(
        isinstance(state.get("venue_tags"), (list, tuple, set)) and state.get("venue_tags")
        or isinstance(state.get("profile_tags"), (list, tuple, set)) and state.get("profile_tags")
    )
    if not has_explicit_venue_tags and raw_profile != "industrial_site":
        name_low = str(node.get("name") or "").strip().lower()
        for tag, keywords in _NAME_STOP_TAGS:
            if any(kw in name_low for kw in keywords):
                fallback_tags.add(tag)
        if str(node.get("category") or "").strip().lower() == "commercial" and any(kw in name_low for kw in ROAMER_HUB_KEYWORDS):
            fallback_tags.add("commercial_hub")

    return explicit_tags, fallback_tags


def _select_roamer_candidate_records(
    world_nodes: list[dict[str, Any]],
    scen_key: str,
) -> list[dict[str, Any]]:
    from mechanics.world.anomalies.sites.catalog import (
        AHS_PROTECTED_SUB_IDS,
        THEME_PARK_EPICENTER_IDS,
        resolve_anomalous_site,
    )

    nodes_by_id = {
        str(n.get("node_id") or "").strip(): n
        for n in world_nodes
        if isinstance(n, Mapping) and str(n.get("node_id") or "").strip()
    }
    records: list[dict[str, Any]] = []
    for n in world_nodes:
        nid = str(n.get("node_id") or "").strip()
        pid = str(n.get("parent_id") or "").strip()
        name = str(n.get("name") or "").strip().lower()
        cat = str(n.get("category") or "").strip().lower()
        ntype = str(n.get("node_type") or "").strip().upper()
        state_json = parse_node_state(n)
        if not nid or nid == SHARED_ABSTRACT_RESIDENCE_NODE:
            continue
        if ntype != "FACILITY" or is_civic_or_multi_wing_hub_node(n, scen_key=scen_key):
            continue
        if str(state_json.get("venue_profile") or "").strip().lower() == "none":
            continue
        if bool(state_json.get("is_unique_proprietor")) and not bool(state_json.get("allow_roaming_vendors")):
            continue
        if bool(state_json.get("is_player_residence") or state_json.get("unstaffed")) or any(b in name for b in PRIVATE_RESIDENCE_KEYWORDS):
            continue
        if nid.lower() not in AHS_PROTECTED_SUB_IDS and not state_json.get("is_minor_club_hq"):
            if bool(state_json.get("is_anomalous")) or nid.lower() in THEME_PARK_EPICENTER_IDS:
                continue
            spec = resolve_anomalous_site(node_id=nid, parent_id=pid, location_str=name, curr_node=n, session_nodes=world_nodes)
            if spec is not None and spec.get("site_type") != "theme_park_night":
                continue
        if cat == "residential":
            continue

        zone_node, realm_node = _resolve_node_zone_and_realm(0, n, nodes_by_id=nodes_by_id)
        demo_policy = resolve_zone_demographic_policy(zone_node, realm_node=realm_node, scen_key=scen_key)
        if demo_policy.get("is_hidden_enclave") or not demo_policy.get("npc_spillover", True):
            continue

        allow_roamers = bool(state_json.get("allow_roaming_vendors"))
        has_explicit_profile = bool(str(state_json.get("venue_profile") or "").strip())
        if not allow_roamers and any(bad in name for bad in ROAMER_EXCLUDE_KEYWORDS):
            continue
        if not has_explicit_profile and cat == "wilderness" and not any(
            k in name for k in ("outpost", "crossroads", "caravan", "trading post", "camp")
        ):
            continue

        blueprint = resolve_node_slot_blueprint(n, scen_key=scen_key, zone_node=zone_node, realm_node=realm_node)
        explicit_tags, fallback_tags = _collect_roamer_stop_tags(n, zone_node, blueprint, scen_key)
        if not has_explicit_profile and not any(kw in name for kw in ROAMER_HUB_KEYWORDS):
            fallback_tags.discard("general_shop")
        if not (explicit_tags or fallback_tags):
            continue
        records.append({
            "node_id": nid,
            "ntype_rank": 0 if ntype == "FACILITY" else 1,
            "explicit_tags": explicit_tags,
            "fallback_tags": fallback_tags,
            "all_tags": explicit_tags | fallback_tags,
        })
    return records


def ensure_roaming_merchants_seeded(
    session_id: int,
    scen_key: str = "fantasy",
    turn_number: int = 0,
    session: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """
    Deterministically seed declarative `roaming_vendors` from `venue_profiles.json`
    matched by `stop_profile_tags` against seeded nodes' venue_profile and zone tags.

    Returns `[]` in school scenarios, scenarios without `merchant_encounters`, or graphs lacking matching stops.
    """
    sid = int(session_id or 0)
    if sid <= 0:
        return []

    session = dict(session) if isinstance(session, Mapping) else (db.get_session_meta(sid) or {})
    eff_scen = str(scen_key or session.get("scenario") or "fantasy").strip() or "fantasy"
    roster = db.get_world_roster(sid, include_legacy_rosters=False) or []
    existing_roamers = [r for r in roster if str(r.get("origin") or "").strip().lower() == "roaming_merchant"]
    if existing_roamers:
        return existing_roamers

    if is_school_scenario(eff_scen) or not scenario_data.is_mechanic_enabled(eff_scen, "merchant_encounters"):
        return []

    world_nodes = db.get_session_world_nodes(sid) or []
    if not world_nodes:
        return []

    candidates = _select_roamer_candidate_records(world_nodes, eff_scen)
    if not candidates:
        return []

    catalog = load_venue_profiles_catalog()
    raw_vendors = catalog.get("roaming_vendors") if isinstance(catalog.get("roaming_vendors"), list) else []
    raw_sk = eff_scen.strip().lower()
    norm_sk = _normalize_scenario_key(eff_scen)
    matching_vendors = [
        v for v in raw_vendors
        if isinstance(v, Mapping)
        and any(str(tag or "").strip().lower() in (raw_sk, norm_sk) for tag in (v.get("scenario_tags") or ()))
    ]
    if not matching_vendors:
        return []

    session_seed = _get_session_seed(session, sid)
    taken_names, taken_ids = _collect_taken_names_and_ids(sid)
    seeded: list[dict[str, Any]] = []

    for idx, vendor in enumerate(matching_vendors):
        stop_tags = {str(t or "").strip().lower() for t in (vendor.get("stop_profile_tags") or ()) if str(t or "").strip()}
        if not stop_tags:
            continue

        scored: list[tuple[int, int, int, str]] = []
        for rec in candidates:
            explicit_hits = len(rec["explicit_tags"] & stop_tags)
            total_hits = len(rec["all_tags"] & stop_tags)
            if total_hits > 0:
                scored.append((-explicit_hits, -total_hits, rec["ntype_rank"], rec["node_id"]))
        if not scored:
            continue
        scored.sort()
        route = [nid for _, _, _, nid in scored[:4]]

        vendor_key = str(vendor.get("vendor_key") or f"vendor_{idx}").strip()
        shift_profile = str(vendor.get("shift_profile") or "roaming_merchant").strip()
        if shift_profile not in ALLOWED_SHIFT_PROFILES:
            shift_profile = "roaming_merchant"
        archetypes = [str(a).strip() for a in (vendor.get("merchant_archetypes") or ()) if str(a or "").strip()]
        extra_basic: dict[str, Any] = {
            "is_roaming_merchant": True,
            "vendor_key": vendor_key,
            "nocturnal": bool(vendor.get("nocturnal", False)),
            "is_contraband_peddler": bool(vendor.get("is_contraband_peddler", False)),
            "anomalous_npc_tag": str(vendor.get("anomalous_npc_tag") or "civilian"),
        }
        if vendor.get("folklore_pool"):
            extra_basic["folklore_pool"] = str(vendor["folklore_pool"])
        if vendor.get("culture_hint"):
            extra_basic["culture_hint"] = str(vendor["culture_hint"])

        npc_id, name, gender = _generate_unique_seeded_profile(
            seed_base=f"{session_seed}:roamer:{vendor_key}:{idx}",
            scen_key=eff_scen,
            taken_names=taken_names,
            taken_ids=taken_ids,
            shift_profile=shift_profile,
            is_24h=False,
            is_unique=False,
            facility_node_id=route[0],
            roaming_route=route,
        )
        payload = _build_roster_payload(
            npc_id=npc_id,
            name=name,
            gender=gender,
            role=str(vendor.get("role") or "Traveling Merchant"),
            occupation=str(vendor.get("occupation") or "Traveling Merchant"),
            origin="roaming_merchant",
            workplace_node_id=route[0],
            shift_profile=shift_profile,
            merchant_archetypes=archetypes,
            roaming_route=route,
            extra_basic_info=extra_basic,
            scen_key=eff_scen,
        )
        row = db.upsert_world_roster_npc(sid, payload, turn_number=int(turn_number or 0))
        if isinstance(row, dict):
            seeded.append(row)
    return seeded


def _format_concrete_role_title(requested_role: str, matched_key: str) -> str:
    cleaned = re.sub(r"^(?:the|a|an)\s+", "", str(requested_role or "").strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    words = cleaned.split()
    if len(words) >= 2 and len(words) <= 4 and matched_key.lower() in cleaned.lower():
        return " ".join(w.capitalize() for w in words)
    default_entry = _CUSTOM_ROLE_DEFAULTS.get(matched_key)
    if isinstance(default_entry, Mapping):
        return str(default_entry["role"])
    return cleaned.title() if cleaned else matched_key.replace("_", " ").title()


_CUSTOM_ROLE_SYNONYMS: dict[str, tuple[str, ...]] = {
    "apothecary": ("apothecary", "alchemist", "herbalist", "potion maker"),
    "archivist": ("archivist", "librarian", "bookkeeper", "curator"),
    "attendant": ("attendant",),
    "barista": ("barista",),
    "bartender": ("bartender", "barkeep", "barman", "barmaid", "mixologist"),
    "blacksmith": ("blacksmith", "weaponsmith", "armorer", "forgemaster", "gunsmith", "smith"),
    "cashier": ("cashier", "teller"),
    "chef": ("chef", "cook"),
    "clerk": ("clerk",),
    "guard": ("guard", "watchman", "security", "bouncer", "warden", "sentinel"),
    "manager": ("manager", "supervisor"),
    "nurse": ("nurse", "healer", "doctor", "medic", "physician", "pharmacist"),
    "receptionist": ("receptionist", "concierge", "front desk"),
    "server": ("server", "waiter", "waitress"),
    "shopkeeper": ("shopkeeper", "merchant", "vendor"),
    "waitress": ("waitress", "waiter", "server"),
}


def _match_allowed_custom_role(requested_role: str, allowed_roles: list[str]) -> str:
    req_low = re.sub(r"\s+", " ", str(requested_role or "").strip().lower())
    if not req_low or not allowed_roles:
        return ""
    req_words = set(re.findall(r"[a-z0-9]+", req_low))
    allowed_norm = [str(r or "").strip().lower() for r in allowed_roles if str(r or "").strip()]
    allowed_set = set(allowed_norm)

    if req_low in allowed_set:
        return req_low
    for allowed in allowed_norm:
        if allowed in req_words or re.search(rf"\b{re.escape(allowed)}\b", req_low):
            return allowed
    for allowed in allowed_norm:
        synonyms = _CUSTOM_ROLE_SYNONYMS.get(allowed, ())
        if any(re.search(rf"\b{re.escape(syn)}\b", req_low) for syn in synonyms):
            return allowed
    return ""


def _resolve_policy_safe_role_spec(
    requested_role: str,
    node: Mapping[str, Any],
    blueprint: Mapping[str, Any],
    eff_scen: str,
) -> dict[str, Any] | None:
    bp_source = str(blueprint.get("source") or "fallback")
    if bp_source == "none":
        return None

    allowed_roles = [str(r).strip().lower() for r in (blueprint.get("allowed_custom_roles") or ()) if str(r or "").strip()]
    node_name = str(node.get("name") or "").strip()
    if bp_source == "explicit" or allowed_roles:
        matched_key = _match_allowed_custom_role(requested_role, allowed_roles)
        if not matched_key:
            return None
        base_def = _CUSTOM_ROLE_DEFAULTS.get(matched_key, {})
        role_title = _format_concrete_role_title(requested_role, matched_key)
        occupation = str(base_def.get("occupation") or matched_key.replace("_", " ").title())
        shift_profile = str(base_def.get("shift") or "day")
        allow_24h = bool(base_def.get("allow_24h", False))
        raw_archs = tuple(base_def.get("merchant_archetypes") or ())
        from mechanics.world.venues.venue_templates import _adapt_archetypes_for_scenario, is_24h_venue_for_slot_fill

        return {
            "role_key": matched_key,
            "role": role_title,
            "occupation": occupation,
            "merchant_archetypes": _adapt_archetypes_for_scenario(raw_archs, eff_scen, node_name),
            "shift_profile": shift_profile,
            "is_24h_station": allow_24h and is_24h_venue_for_slot_fill(node_name, node=dict(node)),
        }

    return resolve_slot_fill_role_spec(
        requested_role,
        node_name,
        category=str(node.get("category") or ""),
        scen_key=eff_scen,
        node=dict(node),
    )


def _resolve_custom_fill_npc_tag(
    blueprint: Mapping[str, Any],
    demo_policy: Mapping[str, Any],
    zone_node: Mapping[str, Any] | None,
    realm_node: Mapping[str, Any] | None,
) -> tuple[str, str]:
    """Return `(anomalous_npc_tag, faction_scope)` for a custom-action `role_slot_fill` NPC."""
    z_state = parse_node_state(zone_node)
    realm_id = str((realm_node or {}).get("node_id") or (realm_node or {}).get("id") or "").strip().lower()
    slots = [s for s in (blueprint.get("staff_slots") or ()) if isinstance(s, Mapping)]
    slot_tags = {str(s.get("anomalous_npc_tag") or "").strip().lower() for s in slots if s.get("anomalous_npc_tag")}
    faction_scopes = {str(s.get("faction_scope") or "").strip() for s in slots if s.get("faction_scope")}
    shared_scope = next(iter(faction_scopes)) if len(faction_scopes) == 1 else ""

    if (
        demo_policy.get("is_hidden_enclave")
        or bool(z_state.get("veil_village_key"))
        or realm_id == "realm_veiled_spirit_world"
        or "folklore_local" in slot_tags
    ):
        return "folklore_local", shared_scope
    if len(slot_tags) == 1:
        return next(iter(slot_tags)), shared_scope
    return "civilian", shared_scope


def _staff_matches_requested_role(staff: dict[str, Any], role_spec: dict[str, Any], requested_role: str) -> bool:
    basic = staff.get("basic_info") if isinstance(staff.get("basic_info"), dict) else {}
    haystack = " ".join([
        str(staff.get("role") or ""), str(basic.get("role") or ""),
        str(basic.get("occupation") or ""), str(basic.get("slot_fill_role_key") or ""),
    ]).strip().lower()
    if not haystack:
        return False
    req_low = str(requested_role or "").strip().lower()
    role_key = str(role_spec.get("role_key") or "").strip().lower()
    return bool(
        (req_low and req_low in haystack)
        or (role_key and role_key in haystack)
        or str(role_spec.get("role") or "").strip().lower() in haystack
        or str(role_spec.get("occupation") or "").strip().lower() in haystack
    )


def slot_fill_custom_action_role(
    session_id: int,
    facility_node_id: str,
    requested_role: str,
    scen_key: str = "fantasy",
    current_day: int = 1,
    current_minute: int = 480,
    turn_number: int = 1,
) -> dict[str, Any] | None:
    """
    Conditionally slot-fill one plausible staffed role on an explicit custom action at a valid facility.

    Enforces `allowed_custom_roles`, WorldScar suppression, operating-hours gating, zone
    `demographic_policy` / `age_policy` / `anomalous_npc_tag`, existing-staff reuse, and a hard cap of 1
    `origin="role_slot_fill"` per `(session_id, facility_node_id, role_slug)`.
    """
    sid = int(session_id or 0)
    nid = str(facility_node_id or "").strip()
    req = str(requested_role or "").strip()
    if sid <= 0 or not nid or not req:
        return None

    node = db.get_world_node(sid, nid)
    session = db.get_session(sid) or {}
    eff_scen = str(scen_key or session.get("scenario") or "fantasy").strip() or "fantasy"
    if not node or not is_node_staffable(node, scen_key=eff_scen):
        return None

    eff_events = _load_active_macro_events_safe(sid)
    if evaluate_venue_slot_modifiers(node, world_events=eff_events).get("suppressed"):
        return None

    zone_node, realm_node, facility_node, parent_node = _resolve_node_hierarchy_context(sid, node)
    blueprint = resolve_node_slot_blueprint(
        node,
        scen_key=eff_scen,
        zone_node=zone_node,
        realm_node=realm_node,
        facility_node=facility_node,
        parent_node=parent_node,
    )
    demo_policy = resolve_zone_demographic_policy(zone_node, realm_node=realm_node, scen_key=eff_scen)

    node_name = str(node.get("name") or "").strip()
    role_spec = _resolve_policy_safe_role_spec(req, node, blueprint, eff_scen)
    if role_spec is None:
        return None

    eff_day = int(current_day or 1)
    eff_min = int(current_minute if current_minute is not None else 480)
    probe = {
        "origin": "role_slot_fill", "shift_profile": role_spec["shift_profile"],
        "staff_status": "active", "workplace_node_id": nid,
        "basic_info": {"is_24h_station": bool(role_spec["is_24h_station"])},
    }
    if not is_npc_on_active_shift(probe, eff_min, current_day=eff_day, scen_key=eff_scen, session_id=None)[0]:
        return None

    workplace_staff = db.get_world_roster(sid, workplace_node_id=nid, include_legacy_rosters=False) or []
    role_key = str(role_spec["role_key"])
    role_slug = slugify_npc_id(role_key) or "staff"
    slot_key_tag = f"{nid}:role_{role_slug}"

    for existing in workplace_staff:
        ex_basic = existing.get("basic_info") if isinstance(existing.get("basic_info"), dict) else {}
        if str(existing.get("origin") or "").lower() == "role_slot_fill" and (
            str(ex_basic.get("slot_fill_role_key") or "").lower() == role_key.lower()
            or str(ex_basic.get("venue_slot_key") or "").lower() == slot_key_tag.lower()
        ):
            if str(existing.get("staff_status") or "active").lower() != "active":
                return None
            on_shift, _ = is_npc_on_active_shift(existing, eff_min, current_day=eff_day, scen_key=eff_scen, session_id=sid)
            return existing if on_shift else None

    for existing in workplace_staff:
        if str(existing.get("staff_status") or "active").lower() == "active" and _staff_matches_requested_role(existing, role_spec, req):
            if is_npc_on_active_shift(existing, eff_min, current_day=eff_day, scen_key=eff_scen, session_id=sid)[0]:
                return existing

    npc_tag, faction_scope = _resolve_custom_fill_npc_tag(blueprint, demo_policy, zone_node, realm_node)
    session_seed = _get_session_seed(session, sid)
    taken_names, taken_ids = _collect_taken_names_and_ids(sid)
    npc_id, name, gender = _generate_unique_seeded_profile(
        seed_base=f"{session_seed}:{nid}:role:{role_slug}",
        scen_key=eff_scen, taken_names=taken_names, taken_ids=taken_ids,
        shift_profile=role_spec["shift_profile"], is_24h=bool(role_spec["is_24h_station"]),
        is_unique=False, facility_node_id=nid, check_open_day=eff_day,
    )
    extra_basic: dict[str, Any] = {
        "slot_fill_role_key": role_key,
        "venue_slot_key": slot_key_tag,
        "anomalous_npc_tag": npc_tag,
        "age_policy": "adult_only",
        "turnover_policy": "institutional" if faction_scope else "commercial",
    }
    if npc_tag == "folklore_local":
        extra_basic["can_recruit_companion"] = False
    if faction_scope:
        extra_basic["faction_scope"] = faction_scope

    policy_race = _pick_species_from_policy(demo_policy, f"{session_seed}:{nid}:role:{role_slug}:species")
    payload = _build_roster_payload(
        npc_id=npc_id, name=name, gender=gender,
        role=role_spec["role"], occupation=role_spec["occupation"], origin="role_slot_fill",
        workplace_node_id=nid, shift_profile=role_spec["shift_profile"],
        merchant_archetypes=role_spec.get("merchant_archetypes") or (),
        venue_name=node_name, is_24h_station=bool(role_spec["is_24h_station"]),
        extra_basic_info=extra_basic,
        scen_key=eff_scen,
        race=policy_race,
    )
    return db.upsert_world_roster_npc(sid, payload, turn_number=int(turn_number or 0))


def _check_world_event_market_bypass(
    session_id: int,
    resolved_node_id: str,
    node: dict[str, Any] | None,
    location_str: str,
    has_shop_keyword: bool,
    scen_key: str,
) -> dict[str, Any] | None:
    if session_id <= 0:
        return None
    try:
        events = db.get_world_events(session_id, entity_type="macro_event", include_hidden=False, statuses=("active",)) or []
    except (sqlite3.Error, ValueError, TypeError):
        return None

    parent_id = str((node or {}).get("parent_id") or "").strip()
    loc_low = str(location_str or "").strip().lower()
    node_name_low = str((node or {}).get("name") or "").strip().lower()
    valid_node_ids = {x for x in (resolved_node_id, parent_id) if x}

    for ev in events:
        if not isinstance(ev, dict):
            continue
        subtype = str(ev.get("event_subtype") or "").strip().lower()
        mods = ev.get("modifiers") if isinstance(ev.get("modifiers"), dict) else {}
        if subtype not in FESTIVAL_EVENT_SUBTYPES and not (mods.get("open_market") or mods.get("bypass_shop_closure")):
            continue

        ev_node = str(ev.get("location_node_id") or ev.get("target_node_id") or "").strip()
        ev_loc = str(ev.get("location_name") or "").strip().lower()
        matches_here = (
            (ev_node in valid_node_ids) if ev_node
            else ((ev_loc in loc_low or (loc_low and loc_low in ev_loc) or (node_name_low and (ev_loc in node_name_low or node_name_low in ev_loc)))
                  if ev_loc else (has_shop_keyword or is_node_staffable(node, scen_key=scen_key)))
        )
        if matches_here:
            title = str(ev.get("title") or "the local market festival").strip()
            return _availability_result(
                available=True, reason="world_event_bypass", facility_node_id=resolved_node_id,
                reason_message=f"Open-air stalls remain bustling throughout {title}, keeping wares available for trade.",
            )
    return None


def _spawn_replacement_hire(
    *,
    session_id: int,
    facility_node_id: str,
    node: dict[str, Any],
    casualties: list[dict[str, Any]],
    status_day: int,
    scen_key: str,
    session: dict[str, Any] | None,
    turn_number: int,
    reopen_delay: int = 3,
    turnover_policy: str = "commercial",
) -> dict[str, Any] | None:
    existing_all = db.get_world_roster(session_id, workplace_node_id=facility_node_id, include_legacy_rosters=False) or []
    for row in existing_all:
        r_basic = row.get("basic_info") if isinstance(row.get("basic_info"), dict) else {}
        if str(row.get("origin") or "").lower() == "replacement_hire" and str(row.get("staff_status") or "active").lower() == "active" and int(r_basic.get("replacement_for_day") or 0) == int(status_day):
            return row

    primary = casualties[0] if casualties else {}
    p_basic = primary.get("basic_info") if isinstance(primary.get("basic_info"), dict) else {}
    shift_profile = str(primary.get("shift_profile") or "day")
    if shift_profile not in ("day", "evening", "night", "student", "rotating"):
        shift_profile = "day"
    is_24h = bool(p_basic.get("is_24h_station"))
    node_name = str(node.get("name") or facility_node_id).strip()
    reopen_day = int(status_day) + max(1, int(reopen_delay))

    zone_node, realm_node = _resolve_node_zone_and_realm(session_id, node)
    demo_policy = resolve_zone_demographic_policy(zone_node, realm_node=realm_node, scen_key=scen_key)
    seed_base = f"{_get_session_seed(session, session_id)}:{facility_node_id}:replacement:{status_day}"
    policy_race = _pick_species_from_policy(demo_policy, f"{seed_base}:species")
    if not policy_race and str(p_basic.get("anomalous_npc_tag") or "").strip().lower() == "folklore_local":
        policy_race = str(primary.get("race") or p_basic.get("race") or "").strip()

    taken_names, taken_ids = _collect_taken_names_and_ids(session_id)
    npc_id, name, gender = _generate_unique_seeded_profile(
        seed_base=seed_base,
        scen_key=scen_key, taken_names=taken_names, taken_ids=taken_ids,
        shift_profile=shift_profile, is_24h=is_24h, is_unique=False,
        facility_node_id=facility_node_id, check_open_day=reopen_day,
    )
    extra_basic: dict[str, Any] = {
        "replacement_for_day": int(status_day),
        "replaces_npc_id": str(primary.get("npc_id") or ""),
        "turnover_policy": str(turnover_policy or "commercial"),
    }
    for copy_key in ("venue_slot_key", "anomalous_npc_tag", "faction_scope", "secondary_station_node_id", "age_policy"):
        if p_basic.get(copy_key):
            extra_basic[copy_key] = p_basic[copy_key]
    if p_basic.get("can_recruit_companion") is False:
        extra_basic["can_recruit_companion"] = False

    payload = _build_roster_payload(
        npc_id=npc_id, name=name, gender=gender,
        role=str(primary.get("role") or p_basic.get("role") or "Shopkeeper"),
        occupation=str(p_basic.get("occupation") or "Shopkeeper"),
        origin="replacement_hire", workplace_node_id=facility_node_id,
        shift_profile=shift_profile,
        merchant_archetypes=list(p_basic.get("merchant_archetypes") or ("general_merchant", "food_merchant")),
        venue_name=node_name, staff_status_day=reopen_day, is_24h_station=is_24h,
        scen_key=scen_key,
        extra_basic_info=extra_basic,
        race=policy_race,
    )
    return db.upsert_world_roster_npc(session_id, payload, turn_number=int(turn_number or 0))


def heal_stale_civic_hq_staff(
    session_id: int,
    scen_key: str = "fantasy",
    *,
    roster: list[dict[str, Any]] | None = None,
    nodes_by_id: Mapping[str, dict[str, Any]] | None = None,
    contacts: list[dict[str, Any]] | None = None,
) -> int:
    """
    Strip stale `merchant_archetypes` from `origin="venue_seed"` roster rows anchored on
    civic or multi-wing HQ parent `FACILITY` nodes while preserving already-met contacts.
    """
    sid = int(session_id or 0)
    if sid <= 0:
        return 0
    eff_roster = roster if roster is not None else (db.get_world_roster(sid, include_legacy_rosters=False) or [])
    candidates = [
        r for r in eff_roster
        if isinstance(r, Mapping)
        and str(r.get("origin") or "").strip().lower() == "venue_seed"
        and str(r.get("workplace_node_id") or "").strip()
        and bool((r.get("basic_info") or {}).get("merchant_archetypes"))
    ]
    if not candidates:
        return 0

    eff_nodes = nodes_by_id
    if eff_nodes is None:
        eff_nodes = {
            str(n["node_id"]): n
            for n in (db.get_session_world_nodes(sid) or [])
            if isinstance(n, Mapping) and n.get("node_id")
        }

    hub_candidates: list[dict[str, Any]] = []
    for cand in candidates:
        w_nid = str(cand.get("workplace_node_id") or "").strip()
        w_node = eff_nodes.get(w_nid)
        if w_node and is_civic_or_multi_wing_hub_node(w_node, scen_key=scen_key):
            hub_candidates.append(dict(cand))
    if not hub_candidates:
        return 0

    eff_contacts = contacts if contacts is not None else (safe_get_contacts(sid, ensure_scene=False, resolve_relations=False) or [])
    met_keys: set[str] = set()
    for c in eff_contacts:
        if not isinstance(c, Mapping):
            continue
        for key_field in ("npc_id", "person_key", "name"):
            val = str(c.get(key_field) or "").strip().lower()
            if val:
                met_keys.add(val)

    healed = 0
    for row in hub_candidates:
        npc_id = str(row.get("npc_id") or "").strip()
        if not npc_id:
            continue
        npc_name = str(row.get("name") or "").strip().lower()
        is_met = bool(row.get("met_in_person")) or npc_id.lower() in met_keys or (npc_name and npc_name in met_keys)
        role_cur = str(row.get("role") or "").strip()
        if not is_met and role_cur in ("Quartermaster", "Guildmaster"):
            new_role, new_occ = "Duty Officer", "Duty Officer"
        else:
            new_role, new_occ = None, None
        if db.clear_roster_npc_merchant_archetypes(sid, npc_id, new_role=new_role, new_occupation=new_occ):
            healed += 1
    return healed


def _build_room_shop_probe_location(session_id: int, node: Mapping[str, Any], eff_loc: str = "") -> str:
    """Return a >=3-tier location string for strict leaf-room `location_has_merchant_shop` evaluation."""
    node_name = str(node.get("name") or "").strip()
    if eff_loc and ("➔" in eff_loc or "->" in eff_loc):
        parts = [p.strip() for p in re.split(r"➔|->", eff_loc) if p.strip()]
        if parts and (not node_name or parts[-1].lower() == node_name.lower()):
            return f"Zone ➔ {' ➔ '.join(parts)}" if len(parts) == 2 else eff_loc
    nid = str(node.get("node_id") or "").strip()
    if session_id > 0 and nid:
        ancestors = db.get_node_ancestors(session_id, nid) or []
        chain = [str(a.get("name") or "").strip() for a in reversed(ancestors) if a.get("name")]
        if node_name:
            chain.append(node_name)
        if len(chain) >= 3:
            return " ➔ ".join(chain)
        if len(chain) == 2:
            return f"Zone ➔ {chain[0]} ➔ {chain[1]}"
        if chain:
            return f"Zone ➔ Hub ➔ {chain[0]}"
    return f"Zone ➔ Hub ➔ {node_name}" if node_name else eff_loc


def _resolve_shop_context(
    session_id: int,
    location_str: str,
    facility_node_id: str,
    scen_key: str,
    current_day: int | None,
    current_minute: int | None,
    session: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, str, str, int, int, str, dict[str, Any] | None]:
    eff_session: dict[str, Any] | None = (
        dict(session)
        if isinstance(session, Mapping)
        else (db.get_session(session_id) if session_id > 0 else None)
    )
    eff_scen = str(scen_key or (eff_session or {}).get("scenario") or "fantasy").strip() or "fantasy"
    eff_loc = str(location_str or (eff_session or {}).get("current_location") or "").strip()

    if current_day is None or current_minute is None:
        db_day, db_min, _ = db.get_session_time(session_id) if session_id > 0 else (1, 480, 0)
        eff_day = int(db_day if current_day is None else current_day)
        eff_min = int(db_min if current_minute is None else current_minute)
    else:
        eff_day, eff_min = int(current_day), int(current_minute)

    resolved_node_id = str(facility_node_id or "").strip()
    node = db.get_world_node(session_id, resolved_node_id) if (session_id > 0 and resolved_node_id) else None
    if not resolved_node_id and session_id > 0:
        if eff_loc:
            resolved_node_id = str(db.resolve_node_id_from_location(session_id, eff_loc, prefer_facility=False) or "").strip()
        if not resolved_node_id and eff_session and (not location_str or eff_loc == str(eff_session.get("current_location") or "").strip()):
            resolved_node_id = str(eff_session.get("current_node_id") or "").strip()
        if not resolved_node_id and eff_loc:
            resolved_node_id = str(db.resolve_node_id_from_location(session_id, eff_loc, prefer_facility=True) or "").strip()
        if resolved_node_id:
            node = db.get_world_node(session_id, resolved_node_id)

    if resolved_node_id and session_id > 0 and node and str(node.get("node_type") or "").upper() == "ROOM":
        room_meta = parse_node_state(node)
        room_role = str(node.get("space_role") or room_meta.get("space_role") or "").strip().lower()
        if room_role == "alcove":
            if room_meta.get("allow_parent_service") is True and node.get("parent_id"):
                parent_srv = db.get_world_node(session_id, str(node["parent_id"]))
                if parent_srv:
                    node, resolved_node_id = parent_srv, str(parent_srv["node_id"])
                    room_meta = parse_node_state(node)
            else:
                return eff_session, eff_scen, eff_loc, eff_day, eff_min, resolved_node_id, node
        if str(node.get("node_type") or "").upper() == "ROOM":
            room_probe_loc = _build_room_shop_probe_location(session_id, node, eff_loc)
            is_priv_room = (
                bool(room_meta.get("is_player_residence"))
                or bool(room_meta.get("is_discreet"))
                or str(node.get("privacy_level") or "").strip().lower() in ("private", "discreet", "semi_private")
            )
            explicit_room_flag = bool(room_meta.get("has_merchant_shop") or room_meta.get("has_shop") or room_meta.get("is_minor_club_hq"))
            room_is_shop = False if room_meta.get("is_player_residence") else bool(
                explicit_room_flag
                or (not is_priv_room and bool(room_probe_loc) and location_has_merchant_shop(room_probe_loc, scen_key=eff_scen))
            )
            if room_is_shop and node.get("parent_id"):
                parent = db.get_world_node(session_id, str(node["parent_id"]))
                if (
                    parent
                    and str(parent.get("node_type") or "").upper() == "FACILITY"
                    and not is_civic_or_multi_wing_hub_node(parent, eff_scen)
                    and is_node_staffable(parent, eff_scen)
                    and (
                        str(parent.get("category") or "").strip().lower() == "commercial"
                        or location_has_merchant_shop(str(parent.get("name") or ""), scen_key=eff_scen)
                    )
                    and not db.get_world_roster(session_id, workplace_node_id=resolved_node_id, include_legacy_rosters=False)
                ):
                    node, resolved_node_id = parent, str(parent["node_id"])

    return eff_session, eff_scen, eff_loc, eff_day, eff_min, resolved_node_id, node


def _extract_vendor_archetypes(npc: Mapping[str, Any]) -> list[str]:
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    raw_archs = list(basic.get("merchant_archetypes") or npc.get("merchant_archetypes") or ())
    single = str(basic.get("merchant_archetype") or npc.get("merchant_archetype") or "").strip()
    if single and single not in raw_archs:
        raw_archs.append(single)
    out = [str(a).strip() for a in raw_archs if str(a or "").strip()]
    if not out:
        wp = str(npc.get("workplace_node_id") or basic.get("workplace_node_id") or "").strip().lower()
        arch_low = str(npc.get("schedule_archetype") or basic.get("schedule_archetype") or "").strip().lower()
        if wp == "loc_seaside_cafe" or arch_low == "seaside_merchant":
            return ["cafe_merchant", "food_merchant"]
    return out


def _collect_shared_hub_vendors(
    session_id: int,
    resolved_node_id: str,
    eff_loc: str,
    eff_scen: str,
    eff_day: int,
    eff_min: int,
    merchant_type: str = "",
    *,
    node: Mapping[str, Any] | None = None,
    session: Mapping[str, Any] | None = None,
    calendar_ctx: Any = None,
    exclude_names: frozenset[str] = frozenset(),
) -> list[tuple[dict[str, Any], str, list[str]]]:
    """
    Collect active mobile vendors, storm-sheltered merchants, and seasonally pivoted
    vendors currently operating at `resolved_node_id`.
    """
    if isinstance(node, Mapping):
        if str(node.get("node_type") or "").strip().upper() == "ROOM":
            return []
        if is_civic_or_multi_wing_hub_node(node, eff_scen):
            return []
    node_name_low = str((node or {}).get("name") or "").strip().lower()
    eff_loc_low = str(eff_loc or "").strip().lower()
    is_default_excluded_venue = any(
        bad in node_name_low or bad in eff_loc_low for bad in ROAMER_EXCLUDE_KEYWORDS
    )

    all_roster = db.get_world_roster(session_id, include_legacy_rosters=False) or []
    in_winter = is_winter_season(calendar_ctx)
    hits: list[tuple[dict[str, Any], str, list[str]]] = []
    seen_names: set[str] = set(exclude_names)

    for roamer in all_roster:
        if not isinstance(roamer, Mapping):
            continue
        if str(roamer.get("staff_status") or "active").lower() != "active":
            continue
        if roamer.get("is_deceased") or ((roamer.get("basic_info") or {}).get("is_deceased")) or roamer.get("alive") is False:
            continue
        r_name_low = str(roamer.get("name") or "").strip().lower()
        if r_name_low and r_name_low in seen_names:
            continue

        roam_origin = str(roamer.get("origin") or "").lower()
        roam_shift = str(roamer.get("shift_profile") or "").lower()
        wp_nid = str(roamer.get("workplace_node_id") or "").strip().lower()
        is_roamer_role = (roam_origin == "roaming_merchant" or roam_shift == "street_vendor")
        is_winter_coastal_vendor = bool(in_winter and wp_nid == "loc_seaside_cafe")
        if not is_roamer_role and not is_winter_coastal_vendor:
            continue

        _, shift_res, ov_reason, _ = resolve_anchor_effective_node(
            roamer,
            current_day=eff_day,
            current_minute=eff_min,
            scen_key=eff_scen,
            session_id=session_id,
            calendar_ctx=calendar_ctx,
        )
        on_shift, active_node_id = bool(shift_res[0]), str(shift_res[1] or "")
        if not on_shift or not active_node_id:
            continue
        # Ordinary roamers respect ROAMER_EXCLUDE_KEYWORDS; explicitly sheltered/pivoted vendors can share indoor hubs
        if is_default_excluded_venue and ov_reason not in ("storm_shelter", "winter_seasonal_pivot", "festival_hub"):
            continue

        r_archs = _extract_vendor_archetypes(roamer)
        if merchant_type and r_archs and merchant_type not in r_archs:
            continue

        matched = bool(resolved_node_id and active_node_id == resolved_node_id)
        if not matched and not resolved_node_id and eff_loc:
            r_node = (
                calendar_ctx.nodes_by_id.get(active_node_id)
                if calendar_ctx is not None and isinstance(calendar_ctx.nodes_by_id, Mapping)
                else None
            ) or db.get_world_node(session_id, active_node_id)
            r_name = str((r_node or {}).get("name") or "").strip().lower()
            matched = bool(r_name and r_name in eff_loc.lower())
        if matched:
            if r_name_low:
                seen_names.add(r_name_low)
            hits.append((dict(roamer), str(ov_reason or ""), r_archs))

    # Also surface HS Winter seaside_merchant (`seaside_shack_boss`) from school_directory at City Square
    if in_winter and session_id > 0 and (
        is_school_scenario(eff_scen) or scenario_data.has_school_campus_mechanics(eff_scen)
    ):
        from mechanics.characters.rosters.school_roster import ensure_school_directory_exists
        from mechanics.characters.rosters.town_roster import (
            get_town_citizen_schedule_nodes,
            infer_town_schedule_archetype,
            remap_town_node_for_scenario,
        )

        winter_hub = remap_town_node_for_scenario("loc_city_square", eff_scen)
        safe_min_hs = int(eff_min) % 1440
        is_ext_comm_hs = bool(
            calendar_ctx is not None and getattr(calendar_ctx, "extended_commercial_open_now", False)
        )
        in_open_hours = (480 <= safe_min_hs < 1320) or is_ext_comm_hs
        if in_open_hours and resolved_node_id == winter_hub:
            dir_rows = ensure_school_directory_exists(session or (db.get_session(session_id) or {})) or []
            for entry in dir_rows:
                if not isinstance(entry, Mapping):
                    continue
                if infer_town_schedule_archetype(dict(entry)) != "seaside_merchant":
                    continue
                e_name_low = str(entry.get("name") or "").strip().lower()
                if e_name_low and e_name_low in seen_names:
                    continue
                tc_sched = get_town_citizen_schedule_nodes(
                    dict(entry),
                    current_day=eff_day,
                    current_minute=safe_min_hs,
                    scen_key=eff_scen,
                    calendar_ctx=calendar_ctx,
                )
                now_blk = get_time_block_key(safe_min_hs)
                if tc_sched.get(now_blk) != winter_hub:
                    continue
                v_archs = ["cafe_merchant", "food_merchant"]
                if merchant_type and merchant_type not in v_archs:
                    continue
                norm_entry = {
                    "npc_id": str(entry.get("npc_id") or slugify_npc_id(str(entry.get("name") or "seaside_boss"))),
                    "name": str(entry.get("name") or "Seaside Vendor"),
                    "role": str(entry.get("role") or "Winter Stall Keeper"),
                    "origin": "town_roster",
                    "shift_profile": "day",
                    "staff_status": "active",
                    "schedule_archetype": "seaside_merchant",
                    "basic_info": {
                        "schedule_archetype": "seaside_merchant",
                        "town_slot": "seaside_shack_boss",
                        "merchant_archetypes": list(v_archs),
                    },
                }
                if e_name_low:
                    seen_names.add(e_name_low)
                hits.append((norm_entry, "winter_seasonal_pivot", v_archs))

    return hits


def _find_matching_active_roamer(
    session_id: int,
    resolved_node_id: str,
    eff_loc: str,
    eff_scen: str,
    eff_day: int,
    eff_min: int,
    merchant_type: str,
    node: Mapping[str, Any] | None = None,
    session: Mapping[str, Any] | None = None,
    *,
    calendar_ctx: Any = None,
) -> dict[str, Any] | None:
    present_names: set[str] = set()
    for npc in ((session or {}).get("current_npcs") or []):
        if isinstance(npc, Mapping):
            nm = str(npc.get("name") or "").strip().lower()
            if nm:
                present_names.add(nm)
        elif isinstance(npc, str) and npc.strip():
            present_names.add(npc.strip().lower())

    hits = _collect_shared_hub_vendors(
        session_id,
        resolved_node_id,
        eff_loc,
        eff_scen,
        eff_day,
        eff_min,
        merchant_type=merchant_type,
        node=node,
        session=session,
        calendar_ctx=calendar_ctx,
    )
    fallback_hit: dict[str, Any] | None = None
    for roamer, ov_reason, r_archs in hits:
        r_basic = roamer.get("basic_info") if isinstance(roamer.get("basic_info"), dict) else {}
        roam_shift = str(roamer.get("shift_profile") or "").lower()
        r_name = roamer.get("name") or "A traveling merchant"
        if ov_reason == "winter_seasonal_pivot":
            roam_msg = f"{r_name} runs a steaming winter stall awning tucked into the hub while Seaside is off-season."
        elif ov_reason == "storm_shelter":
            roam_msg = f"{r_name} has set up a sheltered counter inside away from the storm."
        elif r_basic.get("nocturnal"):
            roam_msg = f"{r_name} slips open a wax-sealed satchel from a shadowy alcove."
        elif roam_shift == "street_vendor":
            roam_msg = f"{r_name} tends a bustling curb stall nearby."
        else:
            roam_msg = f"{r_name} has set up a caravan display here for today's route."
        hit = _availability_result(
            available=True,
            reason="roaming_merchant",
            staff_npc=roamer,
            facility_node_id=resolved_node_id,
            reason_message=roam_msg,
            open_merchant_archetypes=r_archs,
        )
        r_disp = str(roamer.get("name") or "").strip().lower()
        if present_names and r_disp in present_names:
            return hit
        if fallback_hit is None:
            fallback_hit = hit
    return fallback_hit


_STUDENT_PART_TIME_CAP = 6
_REGULAR_STUDENT_GRADES: frozenset[str] = frozenset({"freshman", "sophomore", "junior", "senior"})


def _collect_excluded_student_agent_keys(
    session_id: int,
    session: Mapping[str, Any] | None,
) -> tuple[set[str], set[str]]:
    """Collect lowercase IDs, slugs, and names of all Special Agents (incl. AHS's 20 Student Special Agents)."""
    from mechanics.characters.rosters.employment_policy import collect_excluded_special_agent_keys

    return collect_excluded_special_agent_keys(session_id, session)


def _build_student_overlay_dict(
    row: Mapping[str, Any],
    *,
    facility_node_id: str,
    slot_key: str,
    pattern: str,
    job_title: str,
    pt_shift: Mapping[str, Any],
) -> dict[str, Any]:
    basic = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
    return {
        "npc_id": str(row.get("npc_id") or ""),
        "name": str(row.get("name") or ""),
        "grade": str(basic.get("grade") or row.get("grade") or ""),
        "part_time_node_id": str(facility_node_id),
        "part_time_slot_key": str(slot_key),
        "part_time_pattern": str(pattern),
        "part_time_job": str(job_title),
        "part_time_shift": dict(pt_shift),
        "staff_npc": dict(row),
    }


def assign_or_resolve_student_part_time_overlay(
    session_id: int,
    facility_node_id: str,
    slot_key: str,
    *,
    scen_key: str,
) -> dict[str, Any] | None:
    """Assign or resolve a regular student part-time overlay on top of an adult clerk slot.

    Enforces `allow_student_part_time`, `employment_policy` guardrails, a strict cap of 6
    regular students per session, read-only purity, and exclusion of all AHS Special Agents
    by cross-referencing `anomalous_agent_roster`. Leaves adult base clerk rows untouched.
    """
    from mechanics.characters.rosters.employment_policy import (
        is_allowed_teen_part_time_venue,
        is_prohibited_teen_civilian_role,
        is_prohibited_teen_civilian_workplace,
        is_special_agent_npc,
    )
    from mechanics.characters.rosters.roster_tags import AGE_GROUP_TEEN
    from mechanics.characters.rosters.town_roster import (
        get_student_part_time_spec,
        remap_town_node_for_scenario,
    )

    sid = int(session_id or 0)
    nid = str(facility_node_id or "").strip()
    skey = str(slot_key or "").strip()
    if sid <= 0 or not nid or not skey:
        return None

    session = db.get_session(sid) or {}
    eff_scen = str(scen_key or session.get("scenario") or "").strip()
    if not (is_school_scenario(eff_scen) or scenario_data.has_school_campus_mechanics(eff_scen)):
        return None

    node = db.get_world_node(sid, nid)
    if not isinstance(node, dict):
        return None
    node_meta = parse_node_state(node)
    if bool(node_meta.get("nsfw_only")):
        return None

    zone_node, realm_node, facility_node, parent_node = _resolve_node_hierarchy_context(sid, node)
    bp = resolve_node_slot_blueprint(
        node,
        scen_key=eff_scen,
        zone_node=zone_node,
        realm_node=realm_node,
        facility_node=facility_node,
        parent_node=parent_node,
    )
    target_slot = next(
        (s for s in (bp.get("staff_slots") or ()) if isinstance(s, Mapping) and str(s.get("slot_key") or "").strip() == skey),
        None,
    )
    if not isinstance(target_slot, Mapping) or not bool(target_slot.get("allow_student_part_time")):
        return None
    if str(target_slot.get("age_policy") or "").strip().lower() == "adult_only":
        return None

    node_name = str(node.get("name") or "").strip()
    slot_role = str(target_slot.get("role") or target_slot.get("public_role") or "Clerk").strip()
    slot_occ = str(target_slot.get("occupation") or "").strip()
    if (
        is_prohibited_teen_civilian_workplace(nid, node_name)
        or not is_allowed_teen_part_time_venue(nid, node_name, slot_role, allow_from_blueprint=True)
        or is_prohibited_teen_civilian_role(slot_role, slot_occ)
    ):
        return None

    excl_ids, excl_names = _collect_excluded_student_agent_keys(sid, session)
    all_roster = db.get_world_roster(sid, include_legacy_rosters=False) or []
    roster_by_id: dict[str, dict[str, Any]] = {}
    assigned_overlay_ids: set[str] = set()

    for row in all_roster:
        if not isinstance(row, Mapping):
            continue
        r_id = str(row.get("npc_id") or "").strip().lower()
        r_slug = slugify_npc_id(r_id or row.get("name"))
        r_name = str(row.get("name") or "").strip().lower()
        if r_slug:
            roster_by_id[r_slug] = dict(row)
        if r_id:
            roster_by_id[r_id] = dict(row)
        if r_id in excl_ids or r_slug in excl_ids or r_name in excl_names or is_special_agent_npc(row):
            continue
        r_basic = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
        pt_nid = str(r_basic.get("part_time_node_id") or row.get("part_time_node_id") or "").strip()
        pt_skey = str(r_basic.get("part_time_slot_key") or row.get("part_time_slot_key") or "").strip()
        if pt_nid and pt_skey:
            assigned_overlay_ids.add(r_slug or r_id)
            if pt_nid == nid and pt_skey == skey:
                pt_shift = r_basic.get("part_time_shift") if isinstance(r_basic.get("part_time_shift"), Mapping) else {}
                pattern = str(r_basic.get("part_time_pattern") or pt_shift.get("pattern") or "MWF")
                job_title = str(r_basic.get("part_time_job") or pt_shift.get("job_title") or f"Part-Time {slot_role}")
                return _build_student_overlay_dict(
                    row,
                    facility_node_id=nid,
                    slot_key=skey,
                    pattern=pattern,
                    job_title=job_title,
                    pt_shift=pt_shift,
                )

    if len(assigned_overlay_ids) >= _STUDENT_PART_TIME_CAP or db.is_in_readonly_uow():
        return None

    school_dir = db.get_school_roster(sid) or []
    session_seed = _get_session_seed(session, sid)
    candidates: list[tuple[int, int, str, dict[str, Any], dict[str, Any] | None]] = []
    for entry in school_dir:
        if not isinstance(entry, Mapping):
            continue
        grade_low = str(entry.get("grade") or "").strip().lower()
        if grade_low not in _REGULAR_STUDENT_GRADES:
            continue
        if (
            entry.get("is_student_agent")
            or entry.get("is_special_agent")
            or is_special_agent_npc(entry)
        ):
            continue
        raw_id = str(entry.get("npc_id") or "").strip().lower()
        slug_id = slugify_npc_id(raw_id or entry.get("name"))
        raw_name = str(entry.get("name") or "").strip().lower()
        name_slug = slugify_npc_id(raw_name)
        if (
            not slug_id
            or raw_id in excl_ids
            or slug_id in excl_ids
            or name_slug in excl_ids
            or raw_name in excl_names
            or slug_id in assigned_overlay_ids
            or raw_id in assigned_overlay_ids
        ):
            continue
        existing_row = roster_by_id.get(slug_id) or roster_by_id.get(raw_id)
        if isinstance(existing_row, Mapping):
            if str(existing_row.get("origin") or "").strip().lower() != "campus_seed":
                continue
            if str(existing_row.get("staff_status") or "active").strip().lower() != "active":
                continue
        pt_spec = get_student_part_time_spec(dict(entry))
        spec_matches_venue = bool(
            isinstance(pt_spec, Mapping)
            and remap_town_node_for_scenario(str(pt_spec.get("venue_node_id") or ""), eff_scen) == nid
        )
        rank = 0 if spec_matches_venue else 1
        tie = _derive_seed_int(f"{session_seed}:{nid}:{skey}:{slug_id}")
        candidates.append((rank, tie, slug_id, dict(entry), dict(pt_spec) if spec_matches_venue and isinstance(pt_spec, Mapping) else None))

    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    _rank, _tie, chosen_id, chosen, matched_spec = candidates[0]

    if matched_spec and isinstance(matched_spec.get("weekday_mods"), (list, tuple)):
        pattern = "MWF" if 1 in matched_spec["weekday_mods"] else "TTh"
    else:
        pattern = "MWF" if (len(assigned_overlay_ids) % 2 == 0) else "TTh"

    weekday_mods = [1, 3, 5] if pattern == "MWF" else [2, 4]
    weekend_mods = [6] if pattern == "MWF" else [0]
    raw_job = str((matched_spec or {}).get("job_title") or slot_role).strip()
    job_title = raw_job if raw_job.lower().startswith("part-time") else f"Part-Time {raw_job}"
    shift_activity = str(
        (matched_spec or {}).get("shift_activity")
        or f"Working a part-time shift as {job_title} behind the counter at {node_name or nid}"
    )

    pt_shift: dict[str, Any] = {
        "venue_node_id": nid,
        "slot_key": skey,
        "pattern": pattern,
        "job_title": job_title,
        "weekday_mods": weekday_mods,
        "weekend_mods": weekend_mods,
        "weekday_start": 1020,
        "weekday_end": 1290,
        "weekend_start": 720,
        "weekend_end": 1020,
        "shift_activity": shift_activity,
    }

    existing_chosen = roster_by_id.get(chosen_id) or {}
    existing_basic = dict(existing_chosen.get("basic_info") or {}) if isinstance(existing_chosen.get("basic_info"), Mapping) else {}
    merged_basic: dict[str, Any] = {
        **existing_basic,
        "grade": str(chosen.get("grade") or existing_basic.get("grade") or ""),
        "club": str(chosen.get("club") or existing_basic.get("club") or ""),
        "clique": str(chosen.get("clique") or existing_basic.get("clique") or ""),
        "age_group": AGE_GROUP_TEEN,
        "is_student": True,
        "is_contact_eligible": True,
        "part_time_node_id": nid,
        "part_time_slot_key": skey,
        "part_time_pattern": pattern,
        "part_time_job": job_title,
        "part_time_shift": pt_shift,
    }

    payload: dict[str, Any] = {
        "npc_id": str(existing_chosen.get("npc_id") or chosen_id),
        "name": str(chosen.get("name") or existing_chosen.get("name") or chosen_id),
        "gender": str(chosen.get("gender") or existing_chosen.get("gender") or ""),
        "race": str(chosen.get("race") or existing_chosen.get("race") or "human"),
        "role": str(chosen.get("role") or existing_chosen.get("role") or "Student"),
        "origin": "campus_seed",
        "tier_status": str(existing_chosen.get("tier_status") or "seeded"),
        "workplace_node_id": str(existing_chosen.get("workplace_node_id") or ""),
        "home_node_id": str(existing_chosen.get("home_node_id") or SHARED_ABSTRACT_RESIDENCE_NODE),
        "shift_profile": "student",
        "staff_status": str(existing_chosen.get("staff_status") or "active"),
        "staff_status_day": int(existing_chosen.get("staff_status_day") or 0),
        "is_unique_proprietor": False,
        "basic_info": merged_basic,
    }
    saved = db.upsert_world_roster_npc(sid, payload, turn_number=int(session.get("turn_count") or 0))
    final_row = dict(saved) if isinstance(saved, Mapping) else payload
    return _build_student_overlay_dict(
        final_row,
        facility_node_id=nid,
        slot_key=skey,
        pattern=pattern,
        job_title=job_title,
        pt_shift=pt_shift,
    )


def _evaluate_facility_staff(
    *,
    sid: int,
    resolved_node_id: str,
    node: dict[str, Any],
    session: dict[str, Any] | None,
    has_shop_keyword: bool,
    m_type: str,
    eff_scen: str,
    eff_day: int,
    eff_min: int,
    turn_number: int,
    calendar_ctx: Any = None,
) -> tuple[dict[str, Any] | None, bool]:
    """Evaluate venue-seeded staff, casualties, and D+3 replacements; returns (decision_or_None, has_relevant_staff)."""
    if not db.is_in_readonly_uow():
        ensure_venue_staff_seeded(sid, resolved_node_id, scen_key=eff_scen, current_day=eff_day, turn_number=turn_number, session=session)
    workplace_staff = [
        r
        for r in (db.get_world_roster(sid, workplace_node_id=resolved_node_id, include_legacy_rosters=False) or [])
        if str(r.get("origin") or "").strip().lower() != "roaming_merchant"
    ]

    node_meta = parse_node_state(node)
    has_merchant_staff = any(bool((r.get("basic_info") or {}).get("merchant_archetypes")) for r in workplace_staff)
    if not (has_shop_keyword or str(node.get("category") or "").strip().lower() == "commercial" or node_meta.get("has_shop") or has_merchant_staff):
        return _availability_result(available=False, reason="no_merchant", reason_message="No shop counter or merchant stall operates at this venue.", facility_node_id=resolved_node_id), False

    relevant_staff = (
        [r for r in workplace_staff if bool((r.get("basic_info") or {}).get("merchant_archetypes"))]
        if has_merchant_staff
        else list(workplace_staff)
    )
    if m_type:
        matched = [
            r
            for r in relevant_staff
            if m_type in _extract_vendor_archetypes(r)
        ]
        if has_merchant_staff:
            relevant_staff = matched
            if not relevant_staff:
                return _availability_result(
                    available=False,
                    reason="merchant_not_here",
                    reason_message=f"No {m_type.replace('_', ' ')} operates at this location.",
                    facility_node_id=resolved_node_id,
                ), False
        elif matched:
            relevant_staff = matched

    active_staff = [
        r
        for r in relevant_staff
        if str(r.get("staff_status") or "active").lower() == "active"
        and not r.get("is_deceased")
        and not ((r.get("basic_info") or {}).get("is_deceased"))
        and r.get("alive") is not False
    ]
    has_late_coworker = any(
        bool(s.get("is_24h_station") or (s.get("basic_info") or {}).get("is_24h_station"))
        or str(s.get("shift_profile") or (s.get("basic_info") or {}).get("shift_profile") or "").strip().lower()
        in ("evening", "night", "rotating")
        for s in active_staff
    )
    on_shift_staff: list[dict[str, Any]] = []
    for s in active_staff:
        on_sh, sh_nid = is_npc_on_active_shift(
            s,
            eff_min,
            current_day=eff_day,
            scen_key=eff_scen,
            session_id=sid,
            calendar_ctx=calendar_ctx,
            has_late_coworker=has_late_coworker,
        )
        if on_sh and (not sh_nid or sh_nid == resolved_node_id):
            on_shift_staff.append(s)
    from mechanics.characters.rosters.town_roster import get_student_part_time_spec, remap_town_node_for_scenario

    all_roster_pt = db.get_world_roster(sid, include_legacy_rosters=False) or []
    relevant_slot_keys = {
        str((r.get("basic_info") or {}).get("venue_slot_key") or "").split(":", 1)[-1].strip()
        for r in relevant_staff
        if isinstance(r.get("basic_info"), Mapping) and (r.get("basic_info") or {}).get("venue_slot_key")
    }
    student_overlay_cands: list[dict[str, Any]] = []
    for pt_cand in all_roster_pt:
        if str(pt_cand.get("origin") or "").strip().lower() != "campus_seed":
            continue
        pt_basic = pt_cand.get("basic_info") if isinstance(pt_cand.get("basic_info"), Mapping) else {}
        pt_skey = str(pt_basic.get("part_time_slot_key") or pt_cand.get("part_time_slot_key") or "").strip()
        if m_type and pt_skey and relevant_slot_keys and pt_skey not in relevant_slot_keys:
            continue
        pt_nid_raw = str(pt_basic.get("part_time_node_id") or pt_cand.get("part_time_node_id") or "").strip()
        if not pt_nid_raw:
            pt_spec_meta = get_student_part_time_spec(dict(pt_cand))
            pt_nid_raw = str((pt_spec_meta or {}).get("venue_node_id") or "").strip()
        if pt_nid_raw and remap_town_node_for_scenario(pt_nid_raw, eff_scen) == resolved_node_id:
            student_overlay_cands.append(pt_cand)

    if on_shift_staff or student_overlay_cands:
        active_clerk, handoff_reason = resolve_counter_clerk_handoff(
            resolved_node_id,
            on_shift_staff,
            student_overlay_cands,
            current_day=eff_day,
            current_minute=eff_min,
            scen_key=eff_scen,
            session_id=sid,
            calendar_ctx=calendar_ctx,
        )
        if active_clerk is not None and (on_shift_staff or handoff_reason == "part_time_staff"):
            resident_names = frozenset(
                str(s.get("name") or "").strip().lower() for s in on_shift_staff if s.get("name")
            )
            guest_hits = _collect_shared_hub_vendors(
                sid,
                resolved_node_id,
                str(node.get("name") or ""),
                eff_scen,
                eff_day,
                eff_min,
                merchant_type="",
                node=node,
                session=session,
                calendar_ctx=calendar_ctx,
                exclude_names=resident_names,
            )
            chosen_out = dict(active_clerk)
            chosen_basic = dict(chosen_out.get("basic_info") or {}) if isinstance(chosen_out.get("basic_info"), Mapping) else {}
            merged_archs: list[str] = []
            for base_src in ([chosen_out] + list(on_shift_staff)) if handoff_reason == "part_time_staff" else [chosen_out]:
                base_bi = base_src.get("basic_info") if isinstance(base_src.get("basic_info"), Mapping) else {}
                for a in (base_bi.get("merchant_archetypes") or ()):
                    sa = str(a or "").strip()
                    if sa and sa not in merged_archs:
                        merged_archs.append(sa)
            shared_vendors: list[dict[str, Any]] = []
            for gv, _ov, gv_archs in guest_hits:
                shared_vendors.append(gv)
                for a in gv_archs:
                    sa = str(a or "").strip()
                    if sa and sa not in merged_archs:
                        merged_archs.append(sa)
            chosen_basic["merchant_archetypes"] = merged_archs
            chosen_out["basic_info"] = chosen_basic
            clerk_msg = (
                f"{chosen_out.get('name') or 'A student part-timer'} waves from behind the counter."
                if handoff_reason == "part_time_staff"
                else f"{chosen_out.get('name') or 'The shopkeeper'} greets you from behind the counter."
            )
            if handoff_reason != "part_time_staff" or on_shift_staff:
                return _availability_result(
                    available=True,
                    reason=handoff_reason,
                    reason_message=clerk_msg,
                    staff_npc=chosen_out,
                    facility_node_id=resolved_node_id,
                    open_merchant_archetypes=merged_archs,
                    shared_vendors=shared_vendors,
                ), True

    if is_winter_season(calendar_ctx) and resolved_node_id == "loc_seaside_cafe":
        return _availability_result(
            available=False,
            reason="seasonal_closed",
            reason_message="The Seaside Beach Shack is boarded up for the winter off-season.",
            facility_node_id=resolved_node_id,
        ), True

    casualties = [r for r in relevant_staff if str(r.get("staff_status") or "active").lower() != "active"]
    safe_min_chk = int(eff_min) % 1440

    def _casualty_covers_minute(c_row: Mapping[str, Any]) -> bool:
        c_basic = c_row.get("basic_info") if isinstance(c_row.get("basic_info"), Mapping) else {}
        if bool(c_row.get("is_24h_station") or c_basic.get("is_24h_station")):
            return True
        if is_npc_on_active_shift(
            {**c_row, "staff_status": "active"},
            eff_min,
            current_day=eff_day,
            scen_key=eff_scen,
            session_id=None,
            calendar_ctx=calendar_ctx,
            has_late_coworker=has_late_coworker,
        )[0]:
            return True
        sp_key = str(c_row.get("shift_profile") or c_basic.get("shift_profile") or "day").strip().lower()
        sp_def = SHIFT_PROFILES.get(sp_key) or SHIFT_PROFILES.get("day") or {}
        return any(int(start) <= safe_min_chk < int(end) for start, end in (sp_def.get("work_windows") or ()))

    casualty_blocks = bool(casualties) and (
        not active_staff or any(_casualty_covers_minute(c) for c in casualties)
    )
    if casualties and casualty_blocks:
        policies = [_resolve_casualty_turnover_policy(c, node, eff_scen) for c in casualties]
        is_unique = "unique" in policies
        eff_policy = (
            "unique"
            if is_unique
            else ("institutional" if all(p == "institutional" for p in policies) else "commercial")
        )
        reopen_delay = _TURNOVER_DELAY_DAYS.get(eff_policy)
        latest_sd = max(int(c["staff_status_day"]) if (c.get("staff_status_day") is not None and int(c.get("staff_status_day") or 0) > 0) else eff_day for c in casualties)
        if reopen_delay is None or (eff_day - latest_sd) < reopen_delay:
            names = ", ".join(str(c.get("name") or "The proprietor") for c in casualties[:2])
            msg = (
                f"The shutters are drawn tightly and a solemn notice hangs outside — {names}'s establishment is permanently closed."
                if is_unique else f"Heavy wooden shutters bar the counter following {names}'s absence; the stall remains temporarily closed."
            )
            return _availability_result(available=False, reason="casualty_shuttered", reason_message=msg, facility_node_id=resolved_node_id), True

        replacement = (
            _spawn_replacement_hire(
                session_id=sid, facility_node_id=resolved_node_id, node=node, casualties=casualties,
                status_day=latest_sd, scen_key=eff_scen, session=session, turn_number=turn_number,
                reopen_delay=reopen_delay, turnover_policy=eff_policy,
            )
            if not db.is_in_readonly_uow()
            else None
        )
        if replacement is not None:
            rep_open = is_npc_on_active_shift(
                replacement,
                eff_min,
                current_day=eff_day,
                scen_key=eff_scen,
                session_id=sid,
                calendar_ctx=calendar_ctx,
                has_late_coworker=has_late_coworker,
            )[0]
            if rep_open:
                return _availability_result(
                    available=True, reason="replacement_hired", staff_npc=replacement, facility_node_id=resolved_node_id,
                    reason_message=f"{replacement.get('name') or 'A new keeper'} has taken over the counter and gestures toward the open shelves.",
                ), True
            return _availability_result(
                available=False, reason="off_shift", staff_npc=replacement, facility_node_id=resolved_node_id,
                reason_message="The newly hired shopkeeper has closed for the night; the shutters are locked outside operating hours.",
            ), True

    if student_overlay_cands:
        pt_only, pt_reason = resolve_counter_clerk_handoff(
            resolved_node_id,
            [],
            student_overlay_cands,
            current_day=eff_day,
            current_minute=eff_min,
            scen_key=eff_scen,
            session_id=sid,
            calendar_ctx=calendar_ctx,
        )
        if pt_only is not None and pt_reason == "part_time_staff":
            return _availability_result(
                available=True,
                reason="part_time_staff",
                reason_message=f"{pt_only.get('name') or 'A student part-timer'} waves from behind the counter.",
                staff_npc=pt_only,
                facility_node_id=resolved_node_id,
            ), True

    return None, bool(relevant_staff)


_SCHOOL_CLUB_SHOP_NODE_IDS: frozenset[str] = frozenset({
    "loc_stuco_quartermaster",
    "loc_drama_wardrobe",
    "loc_athletics_equipment",
    "loc_nsfw_boutique",
    "loc_old_storage_3b",
    "loc_gaming_clubroom",
    "loc_behind_gym_sheds",
    "loc_delinquent_boiler_den",
})


def _evaluate_school_club_shop(
    *,
    sid: int,
    eff_session: dict[str, Any] | None,
    eff_scen: str,
    eff_loc: str,
    eff_min: int,
    resolved_node_id: str,
    node: dict[str, Any] | None,
    has_shop_keyword: bool,
    calendar_ctx: Any = None,
) -> dict[str, Any] | None:
    """
    Evaluates access, rival turf locks, and campus hours for Major Club
    quartermasters and Minor Club all-in-one HQs without requiring commercial staff.
    """
    if not (is_school_scenario(eff_scen) or scenario_data.has_school_campus_mechanics(eff_scen)):
        return None

    room_nid = ""
    room_node = None
    if sid > 0 and eff_loc:
        room_nid = str(db.resolve_node_id_from_location(sid, eff_loc, prefer_facility=False) or "").strip()
        if room_nid:
            room_node = db.get_world_node(sid, room_nid)
    active_nid = room_nid or resolved_node_id
    active_node = room_node or node
    active_meta = parse_node_state(active_node) if active_node else {}
    loc_low = str(eff_loc or "").lower()
    leaf_low = str((active_node or {}).get("name") or "").strip().lower()
    if not leaf_low and "➔" in loc_low:
        leaf_low = loc_low.split("➔")[-1].strip()

    from mechanics.world.locations.attributes import DYNAMIC_MINOR_CLUB_ROOM_KEYWORDS

    is_club_shop = bool(
        active_nid in _SCHOOL_CLUB_SHOP_NODE_IDS
        or active_nid.startswith("sub_club_")
        or active_meta.get("is_minor_club_hq")
        or (active_meta.get("club_tier") == "major" and active_meta.get("has_merchant_shop"))
        or (
            has_shop_keyword
            and (
                any(
                    k in (leaf_low or loc_low)
                    for k in (
                        "council requisition", "requisition & supply",
                        "costume wardrobe & prop quartermaster", "prop quartermaster",
                        "varsity gear & training quartermaster", "training quartermaster",
                        "silk & curio apothecary", "velvet boutique",
                        "old storage room 3-b", "esports & gaming clubroom",
                        "behind gym storage sheds", "abandoned wing boiler-room den",
                        *DYNAMIC_MINOR_CLUB_ROOM_KEYWORDS,
                    )
                )
                or ("clubroom" in (leaf_low or loc_low) and "clubroom wing" not in (leaf_low or loc_low))
            )
        )
    )
    if not is_club_shop:
        return None

    club_fac = None
    if sid > 0:
        f_name_meta = str(active_meta.get("faction_name") or "").strip()
        if f_name_meta:
            club_fac = db.get_faction(sid, f_name_meta)
        if not club_fac and active_nid:
            club_fac = db.get_faction_by_hq(sid, active_nid)
        if not club_fac and eff_loc:
            club_fac = db.get_faction_by_hq(sid, eff_loc)
        if not club_fac and active_node and active_node.get("parent_id"):
            club_fac = db.get_faction_by_hq(sid, str(active_node["parent_id"]))

    if sid > 0 and club_fac:
        from mechanics.social.factions.factions_engine import check_rival_or_hostile_turf_block
        block_msg = check_rival_or_hostile_turf_block(
            sid,
            club_fac,
            user_id=(eff_session or {}).get("host_user_id"),
            session=eff_session,
        )
        if block_msg:
            return _availability_result(
                available=False,
                reason="rival_turf_barred",
                reason_message=block_msg,
                facility_node_id=active_nid or resolved_node_id,
            )

    fac_cat = str((club_fac or {}).get("category") or "").strip().lower()
    fac_tmpl = str((club_fac or {}).get("hierarchy_template") or "").strip().lower()
    is_unregulated = bool(
        active_nid in ("loc_behind_gym_sheds", "loc_delinquent_boiler_den", "loc_nsfw_boutique")
        or (active_node or {}).get("parent_id") == "loc_nsfw_club_facility"
        or fac_cat in ("delinquents", "nsfw_club")
        or fac_tmpl == "delinquents"
        or any(k in (leaf_low or loc_low) for k in ("behind gym", "boiler-room den", "silk & curio", "velvet basement", "apothecary counter"))
    )
    if is_unregulated:
        return _availability_result(
            available=True,
            reason="club_quartermaster",
            reason_message="The secret stash and barter counter are accessible.",
            facility_node_id=active_nid or resolved_node_id,
        )

    safe_min = int(eff_min if eff_min is not None else 600) % 1440
    if 420 <= safe_min < 1200 or bool(calendar_ctx and getattr(calendar_ctx, "extended_curfew_lifted_now", False)):
        return _availability_result(
            available=True,
            reason="club_quartermaster",
            reason_message="The club quartermaster counter is open during campus hours.",
            facility_node_id=active_nid or resolved_node_id,
        )
    return _availability_result(
        available=False,
        reason="off_shift",
        reason_message="The club requisition counter is closed outside campus hours (07:00–20:00).",
        facility_node_id=active_nid or resolved_node_id,
    )


_HQ_REQUISITION_ARCHETYPES: frozenset[str] = frozenset({
    "weapon_merchant",
    "armor_merchant",
    "clothes_merchant",
    "potion_merchant",
})

_HQ_PREFIX_TO_ARCHETYPE: tuple[tuple[tuple[str, ...], str], ...] = (
    (("loc_hq_", "loc_agency_hq", "zone_agency_hq"), "public_agency"),
    (("loc_private_hq_1", "sub_priv1_"), "private_agency_1"),
    (("loc_private_hq_2", "sub_priv2_"), "private_agency_2"),
    (("loc_et_", "loc_eastern_temple", "zone_eastern_temple"), "monastic_order"),
    (("loc_cult_", "sub_cult_"), "cult_faction"),
    (("loc_clandestine_", "sub_synd_"), "clandestine_faction"),
)


def _resolve_hq_faction_for_slot(
    session_id: int,
    node: Mapping[str, Any] | None,
    faction_scope: str,
) -> dict[str, Any] | None:
    sid = int(session_id or 0)
    scope = str(faction_scope or "").strip()
    if sid <= 0 or not scope:
        return None

    from mechanics.social.factions.factions_access import infer_anomalous_faction_archetype

    scope_low = scope.lower()
    if scope_low != "@hq_faction":
        direct = db.get_faction(sid, scope)
        if isinstance(direct, dict):
            return direct
        for fac in (db.get_factions(sid) or []):
            if not isinstance(fac, dict):
                continue
            if (
                str(fac.get("faction_id") or "").strip().lower() == scope_low
                or infer_anomalous_faction_archetype(fac) == scope_low
            ):
                return fac
        return None

    candidates: list[Mapping[str, Any]] = []
    seen_ids: set[str] = set()
    if isinstance(node, Mapping):
        nid = str(node.get("node_id") or "").strip()
        candidates.append(node)
        if nid:
            seen_ids.add(nid)
            for anc in (db.get_node_ancestors(sid, nid) or []):
                if isinstance(anc, Mapping):
                    aid = str(anc.get("node_id") or "").strip()
                    if aid and aid not in seen_ids:
                        seen_ids.add(aid)
                        candidates.append(anc)
        pid = str(node.get("parent_id") or "").strip()
        if pid and pid not in seen_ids:
            parent_node = db.get_world_node(sid, pid)
            if isinstance(parent_node, Mapping):
                seen_ids.add(pid)
                candidates.append(parent_node)

    for cand in candidates:
        cid = str(cand.get("node_id") or "").strip()
        if cid:
            fac = db.get_faction_by_hq(sid, cid)
            if isinstance(fac, dict):
                return fac
        c_meta = parse_node_state(cand)
        meta_ref = str(c_meta.get("faction_id") or c_meta.get("faction_name") or "").strip()
        if meta_ref:
            fac = db.get_faction(sid, meta_ref)
            if isinstance(fac, dict):
                return fac

    for cand in candidates:
        cid_low = str(cand.get("node_id") or "").strip().lower()
        for prefixes, arch in _HQ_PREFIX_TO_ARCHETYPE:
            if any(cid_low.startswith(p) for p in prefixes):
                for fac in (db.get_factions(sid) or []):
                    if isinstance(fac, dict) and infer_anomalous_faction_archetype(fac) == arch:
                        return fac
    return None


def _check_hq_requisition_counter_access(
    *,
    session_id: int,
    node: Mapping[str, Any] | None,
    eff_session: Mapping[str, Any] | None,
    eff_scen: str,
    merchant_type: str,
    result: Mapping[str, Any],
    user_id: int | None = None,
) -> dict[str, Any] | None:
    if not result.get("available") or str(result.get("reason") or "") == "phone_shop":
        return None
    m_type_clean = str(merchant_type or "").strip()
    if m_type_clean and m_type_clean not in _HQ_REQUISITION_ARCHETYPES:
        return None

    eff_node = node
    if eff_node is None and int(session_id or 0) > 0:
        res_nid = str(result.get("facility_node_id") or "").strip()
        if not res_nid and isinstance(eff_session, Mapping):
            res_nid = str(eff_session.get("current_node_id") or "").strip()
        if res_nid:
            eff_node = db.get_world_node(int(session_id), res_nid)

    staff_npc = result.get("staff_npc") if isinstance(result.get("staff_npc"), Mapping) else None
    s_basic = staff_npc.get("basic_info") if (staff_npc and isinstance(staff_npc.get("basic_info"), Mapping)) else {}
    faction_scope = str(s_basic.get("faction_scope") or (staff_npc.get("faction_scope") if staff_npc else "") or "").strip()
    archs = {
        str(a).strip()
        for a in (
            result.get("open_merchant_archetypes")
            or s_basic.get("merchant_archetypes")
            or ()
        )
        if str(a or "").strip()
    }

    if (not faction_scope or not (archs & _HQ_REQUISITION_ARCHETYPES)) and isinstance(eff_node, Mapping):
        _hq_z, _hq_r, _hq_f, _hq_p = _resolve_node_hierarchy_context(int(session_id or 0), eff_node)
        bp = resolve_node_slot_blueprint(
            eff_node,
            scen_key=eff_scen,
            zone_node=_hq_z,
            realm_node=_hq_r,
            facility_node=_hq_f,
            parent_node=_hq_p,
        )
        for slot in (bp.get("staff_slots") or ()):
            if not isinstance(slot, Mapping):
                continue
            slot_scope = str(slot.get("faction_scope") or "").strip()
            slot_archs = {str(a).strip() for a in (slot.get("merchant_archetypes") or ()) if str(a or "").strip()}
            if slot_scope and (slot_archs & _HQ_REQUISITION_ARCHETYPES):
                faction_scope = slot_scope
                archs = slot_archs
                break

    if not faction_scope or not (archs & _HQ_REQUISITION_ARCHETYPES):
        return None

    out_nid = str(
        result.get("facility_node_id")
        or (eff_node.get("node_id") if isinstance(eff_node, Mapping) else "")
        or ""
    )
    hq_fac = _resolve_hq_faction_for_slot(session_id, eff_node, faction_scope)
    if not isinstance(hq_fac, dict):
        return _availability_result(
            available=False,
            reason="faction_access_denied",
            reason_message="Unable to verify faction clearance for this requisition counter.",
            staff_npc=dict(staff_npc) if isinstance(staff_npc, Mapping) else None,
            facility_node_id=out_nid,
        )

    from mechanics.social.factions.factions_access import validate_faction_hq_action_access

    eff_user_id = user_id if user_id is not None else (eff_session or {}).get("host_user_id")
    allowed, reason_msg, _ = validate_faction_hq_action_access(
        int(session_id or 0),
        eff_user_id,
        hq_fac,
        action="quartermaster",
        session=eff_session,
    )
    if not allowed:
        return _availability_result(
            available=False,
            reason="faction_access_denied",
            reason_message=str(reason_msg or "Requisition counter access is restricted."),
            staff_npc=dict(staff_npc) if isinstance(staff_npc, Mapping) else None,
            facility_node_id=out_nid,
        )
    return None


def evaluate_shop_staff_availability(
    session_id: int,
    location_str: str = "",
    facility_node_id: str = "",
    merchant_type: str = "",
    is_phone_shop: bool = False,
    scen_key: str = "fantasy",
    current_day: int | None = None,
    current_minute: int | None = None,
    turn_number: int = 0,
    session: Mapping[str, Any] | None = None,
    *,
    lang: str | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """
    Evaluate closed-world shop availability using staff shift schedules, casualties, roamers,
    automated kiosks, phone delivery, festival stalls, and active festival world events.
    """
    sid = int(session_id or 0)
    if is_phone_shop:
        return _availability_result(available=True, reason="phone_shop", reason_message="Express E-Shop delivery is available around the clock.", facility_node_id=str(facility_node_id or ""))

    eff_session, eff_scen, eff_loc, eff_day, eff_min, resolved_node_id, node = _resolve_shop_context(
        sid, location_str, facility_node_id, scen_key, current_day, current_minute, session=session
    )
    result = _evaluate_shop_staff_availability_core(
        sid=sid,
        eff_session=eff_session,
        eff_scen=eff_scen,
        eff_loc=eff_loc,
        eff_day=eff_day,
        eff_min=eff_min,
        resolved_node_id=resolved_node_id,
        node=node,
        merchant_type=merchant_type,
        turn_number=turn_number,
    )
    _is_non_service_alcove = bool(
        isinstance(node, Mapping)
        and str(node.get("node_type") or "").strip().upper() == "ROOM"
        and str(node.get("space_role") or parse_node_state(node).get("space_role") or "").strip().lower() == "alcove"
        and parse_node_state(node).get("allow_parent_service") is not True
    )
    if str(merchant_type or "").strip() == "festival_stall" and not result.get("available") and not _is_non_service_alcove:
        from mechanics.economy.merchant import evaluate_festival_stall_availability

        eff_lang = str(lang or (eff_session or {}).get("ui_language") or (eff_session or {}).get("language") or "en")
        eff_loc_check = eff_loc or str((node or {}).get("name") or "")
        fs = evaluate_festival_stall_availability(
            eff_loc_check,
            eff_lang,
            facility_node_id=str(result.get("facility_node_id") or resolved_node_id or ""),
        )
        if fs is not None:
            result = _availability_result(
                available=True,
                reason=fs["reason"],
                reason_message=fs["reason_message"],
                staff_npc=fs["staff_npc"],
                facility_node_id=fs["facility_node_id"],
            )
    hq_gate_block = _check_hq_requisition_counter_access(
        session_id=sid,
        node=node,
        eff_session=eff_session,
        eff_scen=eff_scen,
        merchant_type=merchant_type,
        result=result,
        user_id=user_id,
    )
    if hq_gate_block is not None:
        return hq_gate_block
    return result


def _evaluate_shop_staff_availability_core(
    *,
    sid: int,
    eff_session: dict[str, Any] | None,
    eff_scen: str,
    eff_loc: str,
    eff_day: int,
    eff_min: int,
    resolved_node_id: str,
    node: dict[str, Any] | None,
    merchant_type: str = "",
    turn_number: int = 0,
) -> dict[str, Any]:
    """Evaluate closed-world venue, club, and roamer staff availability before optional festival-stall fallback."""
    if sid > 0:
        heal_stale_civic_hq_staff(sid, scen_key=eff_scen)
    is_room_node = isinstance(node, Mapping) and str(node.get("node_type") or "").strip().upper() == "ROOM"
    if is_room_node:
        alc_meta_chk = parse_node_state(node)
        alc_role_chk = str(node.get("space_role") or alc_meta_chk.get("space_role") or "").strip().lower()
        if (
            alc_role_chk == "alcove"
            and alc_meta_chk.get("allow_parent_service") is not True
            and not bool(alc_meta_chk.get("has_merchant_shop"))
            and not bool(alc_meta_chk.get("is_minor_club_hq"))
            and not bool(alc_meta_chk.get("is_faction_hq"))
        ):
            return _availability_result(
                available=False,
                reason="no_merchant",
                reason_message="No open shopkeeper or traveling merchant is stationed inside this discreet alcove.",
                facility_node_id=resolved_node_id,
            )

    eff_loc_name = str((node or {}).get("name") or eff_loc or "").strip()
    if is_room_node:
        room_probe_loc = _build_room_shop_probe_location(sid, node, eff_loc)
        has_shop_keyword = bool(
            room_probe_loc
            and location_has_merchant_shop(room_probe_loc, scen_key=eff_scen, node=node, session_id=sid)
        )
    else:
        has_shop_keyword = bool(
            (eff_loc_name and location_has_merchant_shop(eff_loc_name, scen_key=eff_scen))
            or (eff_loc and location_has_merchant_shop(eff_loc, scen_key=eff_scen))
        )

    event_bypass = _check_world_event_market_bypass(sid, resolved_node_id, node, eff_loc, has_shop_keyword, eff_scen)
    if event_bypass is not None:
        return event_bypass

    if is_kiosk_location(eff_loc, node=node):
        return _availability_result(available=True, reason="kiosk_bypass", reason_message="An automated self-service kiosk hums softly, ready to dispense stock.", facility_node_id=resolved_node_id)

    from mechanics.economy.merchant import FOLKLORE_CATALOG_MERCHANT_TYPES, is_lantern_tide

    _spirit_shop_node_ids = {
        "loc_crossroads_night_market",
        "sub_crossroads_bazaar_walk",
        "sub_crossroads_kitsune_alley",
        "sub_crossroads_bunian_arcade",
        "sub_crossroads_curio_arcade",
        "sub_kitsune_curio_shop",
        "sub_bunian_artisan_hall",
        "sub_ghoul_curio_morgue",
    }
    _m_type_clean = str(merchant_type or "").strip()
    if resolved_node_id in _spirit_shop_node_ids or (
        not resolved_node_id
        and _m_type_clean in FOLKLORE_CATALOG_MERCHANT_TYPES
        and _m_type_clean != "ranger_station_outfitter"
    ):
        lantern_note = (
            " Enclave master-artisans have commuted in for Lantern-Tide with bonus rare stock."
            if is_lantern_tide(eff_min)
            else " Permanent stallholders tend the counters day and night."
        )
        return _availability_result(
            available=True,
            reason="active_staff",
            reason_message=f"Lantern-lit spirit bazaar counters are open around the clock.{lantern_note}",
            facility_node_id=resolved_node_id,
        )

    world_nodes = db.get_session_world_nodes(sid) if sid > 0 else []
    nodes_map = {
        str(n["node_id"]): n
        for n in (world_nodes or ())
        if isinstance(n, Mapping) and n.get("node_id")
    }
    cal_ctx = build_calendar_schedule_context(
        sid,
        eff_scen,
        eff_day,
        eff_min,
        session=eff_session,
        nodes_by_id=nodes_map,
        include_birthdays=False,
    )

    club_shop_decision = _evaluate_school_club_shop(
        sid=sid,
        eff_session=eff_session,
        eff_scen=eff_scen,
        eff_loc=eff_loc,
        eff_min=eff_min,
        resolved_node_id=resolved_node_id,
        node=node,
        has_shop_keyword=has_shop_keyword,
        calendar_ctx=cal_ctx,
    )
    if club_shop_decision is not None:
        return club_shop_decision

    merch_state = (eff_session or {}).get("merchant") if isinstance((eff_session or {}).get("merchant"), dict) else {}
    if not world_nodes:
        if has_shop_keyword or merch_state.get("is_faction_quartermaster") or (not eff_loc.strip() and bool(merch_state.get("available"))):
            return _availability_result(available=True, reason="legacy_no_graph", reason_message="A shop counter is open for trade.", facility_node_id=resolved_node_id)
        return _availability_result(available=False, reason="no_merchant", reason_message="No open shopkeeper or traveling merchant is stationed here.", facility_node_id=resolved_node_id)
    if not eff_loc.strip() and not resolved_node_id and bool(merch_state.get("available")):
        return _availability_result(available=True, reason="legacy_no_graph", reason_message="A shop counter is open for trade.", facility_node_id="")

    if is_room_node:
        room_meta = parse_node_state(node)
        is_priv_room = (
            bool(room_meta.get("is_player_residence"))
            or bool(room_meta.get("is_discreet"))
            or str(node.get("privacy_level") or "").strip().lower() in ("private", "discreet", "semi_private")
        )
        is_hard_priv_room = (
            bool(room_meta.get("is_player_residence"))
            or str(node.get("space_role") or room_meta.get("space_role") or "").strip().lower() == "alcove"
            or str(node.get("privacy_level") or "").strip().lower() == "private"
        )
        room_has_explicit_flag = bool(room_meta.get("has_merchant_shop") or room_meta.get("has_shop"))
        room_has_bp_merchant = False
        if not room_has_explicit_flag and not is_hard_priv_room and (room_meta.get("venue_profile") or not is_priv_room):
            _rm_z, _rm_r, _rm_f, _rm_p = _resolve_node_hierarchy_context(sid, node, nodes_by_id=nodes_map)
            bp_room = resolve_node_slot_blueprint(
                node,
                scen_key=eff_scen,
                zone_node=_rm_z,
                realm_node=_rm_r,
                facility_node=_rm_f,
                parent_node=_rm_p,
            )
            room_has_bp_merchant = bool(
                (bp_room.get("source") == "explicit" or bp_room.get("inherited_from") or has_shop_keyword)
                and any(
                    bool(s.get("merchant_archetypes"))
                    for s in (bp_room.get("staff_slots") or ())
                    if isinstance(s, Mapping)
                )
            )
        room_is_shop = False if room_meta.get("is_player_residence") else bool(
            room_has_explicit_flag
            or room_has_bp_merchant
            or (not is_priv_room and (has_shop_keyword or room_meta.get("is_minor_club_hq")))
        )
        if not room_is_shop:
            return _availability_result(
                available=False,
                reason="no_merchant",
                reason_message="No open shopkeeper or traveling merchant is stationed here.",
                facility_node_id=resolved_node_id,
            )

    if not db.is_in_readonly_uow():
        ensure_roaming_merchants_seeded(sid, scen_key=eff_scen, turn_number=turn_number, session=eff_session)
    m_type = str(merchant_type or "").strip()
    has_relevant_staff = False

    if resolved_node_id and node and is_node_staffable(node, scen_key=eff_scen):
        decision, has_relevant_staff = _evaluate_facility_staff(
            sid=sid, resolved_node_id=resolved_node_id, node=node, session=eff_session,
            has_shop_keyword=has_shop_keyword, m_type=m_type, eff_scen=eff_scen,
            eff_day=eff_day, eff_min=eff_min, turn_number=turn_number, calendar_ctx=cal_ctx,
        )
        if decision is not None:
            if decision["reason"] in ("no_merchant", "merchant_not_here"):
                roamer_hit = _find_matching_active_roamer(
                    sid, resolved_node_id, eff_loc, eff_scen, eff_day, eff_min, m_type,
                    node=node, session=eff_session, calendar_ctx=cal_ctx,
                )
                if roamer_hit is not None:
                    return roamer_hit
            return decision

    roamer_hit = _find_matching_active_roamer(
        sid, resolved_node_id, eff_loc, eff_scen, eff_day, eff_min, m_type,
        node=node, session=eff_session, calendar_ctx=cal_ctx,
    )
    if roamer_hit is not None:
        return roamer_hit

    if has_relevant_staff:
        return _availability_result(available=False, reason="off_shift", reason_message="The shutters are down and the counter is quiet — this shop is closed outside operating hours.", facility_node_id=resolved_node_id)

    return _availability_result(available=False, reason="no_merchant", reason_message="No open shopkeeper or traveling merchant is stationed here.", facility_node_id=resolved_node_id)


_CLOSED_SHOP_REASONS: frozenset[str] = frozenset({
    "off_shift",
    "casualty_shuttered",
    "turf_locked",
    "campus_curfew",
    "seasonal_closed",
    "faction_access_denied",
})

_OPEN_STAFF_OR_BYPASS_REASONS: frozenset[str] = frozenset({
    "club_quartermaster",
    "roaming_merchant",
    "world_event_bypass",
    "kiosk_bypass",
    "active_staff",
    "part_time_staff",
    "replacement_hired",
})


def resolve_scene_merchant_ui_state(
    session: Mapping[str, Any] | None,
    *,
    session_id: int | None = None,
    in_combat: bool = False,
    preloaded_shop_availability: Mapping[str, Any] | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """
    Canonical resolver for scene-level merchant/shop UI state across
    Web API enrichment and closed-shop indicators.
    """
    sess = session if isinstance(session, Mapping) else {}
    sid = int(session_id if session_id is not None else (sess.get("id") or 0))
    current_loc = str(sess.get("current_location") or "").strip()
    scen_key = str(sess.get("scenario") or "fantasy").strip() or "fantasy"
    is_school = is_school_scenario(scen_key)

    if in_combat or not sess:
        return {
            "is_shop_venue": False,
            "available": False,
            "action_label": "Talk to Merchant",
            "shop_closed_visible": False,
            "shop_closed_reason": "",
            "shop_closed_message": "",
            "staff_npc": None,
            "shop_availability": None,
        }

    has_shop_loc = bool(current_loc and location_has_merchant_shop(current_loc, scen_key=scen_key))
    if preloaded_shop_availability is not None:
        shop_avail = dict(preloaded_shop_availability)
        hq_gate_block = _check_hq_requisition_counter_access(
            session_id=sid,
            node=None,
            eff_session=sess,
            eff_scen=scen_key,
            merchant_type="",
            result=shop_avail,
            user_id=user_id,
        )
        if hq_gate_block is not None:
            shop_avail = hq_gate_block
    else:
        shop_avail = evaluate_shop_staff_availability(
            sid,
            location_str=current_loc,
            merchant_type="",
            is_phone_shop=False,
            scen_key=scen_key,
            current_day=sess.get("current_day"),
            current_minute=sess.get("current_minute"),
            turn_number=int(sess.get("turn_count") or 0),
            session=sess,
            user_id=user_id,
        )

    reason = str(shop_avail.get("reason") or "")
    staff_npc = shop_avail.get("staff_npc") if isinstance(shop_avail.get("staff_npc"), Mapping) else None
    staff_name = str((staff_npc or {}).get("name") or "").strip()

    present_names: set[str] = set()
    for npc in (sess.get("current_npcs") or []):
        if isinstance(npc, Mapping):
            nm = str(npc.get("name") or "").strip().lower()
            if nm:
                present_names.add(nm)
        elif isinstance(npc, str) and npc.strip():
            present_names.add(npc.strip().lower())

    # Roaming merchants in populated outdoor scenes require actual presence in current_npcs.
    if reason == "roaming_merchant" and present_names and (not staff_name or staff_name.lower() not in present_names):
        shop_avail = _availability_result(
            available=False,
            reason="no_merchant",
            reason_message="No open shopkeeper or traveling merchant is stationed here.",
            facility_node_id=str(shop_avail.get("facility_node_id") or ""),
        )
        reason = "no_merchant"
        staff_npc = None
        staff_name = ""

    is_shop_venue = bool(
        has_shop_loc
        or reason in (
            "club_quartermaster",
            "kiosk_bypass",
            "world_event_bypass",
            "active_staff",
            "part_time_staff",
            "replacement_hired",
            *_CLOSED_SHOP_REASONS,
        )
    )

    is_open = bool(shop_avail.get("available"))
    roamer_or_staff_open = is_open and reason in _OPEN_STAFF_OR_BYPASS_REASONS

    show_merchant = False
    merchant_label = "Talk to Merchant"
    shop_closed_visible = False
    shop_closed_reason = ""
    shop_closed_message = ""

    if not is_open:
        show_merchant = False
        if reason in _CLOSED_SHOP_REASONS and is_shop_venue:
            shop_closed_visible = True
            shop_closed_reason = reason
            shop_closed_message = str(shop_avail.get("reason_message") or "")
    elif reason == "club_quartermaster":
        show_merchant = True
        merchant_label = "Visit Club Quartermaster"
    elif has_shop_loc or roamer_or_staff_open:
        show_merchant = True
        tpl_key, _ = select_venue_template(current_loc, scen_key=scen_key)
        loc_stores = get_available_merchant_types_for_location(current_loc, scen_key=scen_key) if current_loc else []
        is_multi_stall = (
            tpl_key in ("bazaar_hub", "bazaar_hub_school")
            or (isinstance(loc_stores, list) and len(loc_stores) > 2)
        )
        can_name_clerk = (
            bool(staff_name)
            and staff_name.lower() in present_names
            and reason not in ("kiosk_bypass", "world_event_bypass")
            and not is_multi_stall
        )
        if can_name_clerk:
            merchant_label = f"Trade with {staff_name}"
        elif is_school:
            merchant_label = "Visit Shop / Café"
        elif has_shop_loc or is_shop_venue:
            merchant_label = "Visit Market / Shop"
        else:
            merchant_label = "Talk to Merchant"

    return {
        "is_shop_venue": is_shop_venue,
        "available": show_merchant,
        "action_label": merchant_label,
        "shop_closed_visible": shop_closed_visible,
        "shop_closed_reason": shop_closed_reason,
        "shop_closed_message": shop_closed_message,
        "staff_npc": dict(staff_npc) if staff_npc is not None else None,
        "shop_availability": shop_avail,
    }


def format_venue_crowd_flavor(
    facility_node_id: str,
    location_str: str,
    scen_key: str,
    current_minute: int,
    *,
    season: str | None = None,
    weather_archetype: str | None = None,
    active_festival: str | None = None,
    is_festival_eve: bool | None = None,
    is_indoor: bool | None = None,
    calendar_ctx: Any = None,
    category: str = "",
) -> str:
    """Pure atmospheric crowd flavor formatter (ZERO DB writes, ZERO roster/contact side effects)."""
    loc_label = str(location_str or facility_node_id or "").strip()
    block_key = get_time_block_key(int(current_minute if current_minute is not None else 600))
    eff_season = season
    eff_weather = weather_archetype
    eff_festival = active_festival
    eff_eve = is_festival_eve
    eff_indoor = is_indoor

    if calendar_ctx is not None and not getattr(calendar_ctx, "is_temporal_stasis", False):
        if eff_season is None:
            eff_season = str(getattr(calendar_ctx, "season", "") or "").strip() or None
        if eff_weather is None:
            eff_weather = str(getattr(calendar_ctx, "weather_archetype", "") or "").strip() or None
        if eff_eve is None:
            eff_eve = bool(getattr(calendar_ctx, "is_festival_eve", False))
        if eff_indoor is None:
            eff_indoor = bool(is_node_indoor(calendar_ctx, facility_node_id, loc_label))
        if eff_festival is None and getattr(calendar_ctx, "has_landmark_festival", False):
            if is_node_festival_hub_zone(calendar_ctx, facility_node_id, loc_label):
                hub_fests = getattr(calendar_ctx, "hub_festivals", ()) or ()
                if hub_fests and isinstance(hub_fests[0], Mapping) and hub_fests[0].get("title"):
                    eff_festival = str(hub_fests[0]["title"]).strip()
            if not eff_festival:
                titles = getattr(calendar_ctx, "festival_titles", ()) or ()
                if titles:
                    eff_festival = str(titles[0]).strip() or None

    return get_crowd_flavor_text(
        loc_label,
        scen_key or "fantasy",
        block_key,
        category=category,
        season=eff_season,
        weather_archetype=eff_weather,
        active_festival=eff_festival,
        is_festival_eve=bool(eff_eve) if eff_eve is not None else False,
        is_indoor=eff_indoor,
    )
