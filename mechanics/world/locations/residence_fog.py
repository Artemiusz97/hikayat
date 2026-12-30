"""
Residential fog-of-war abstraction and atomic concrete home-node unlocking.
Unknown NPC homes route to `SHARED_ABSTRACT_RESIDENCE_NODE` until unlocked via
invitation, Friend-tier affinity (>= 100), quest lead, tailing, household cohabitation,
or active spare-key access.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Tuple

import db

SHARED_ABSTRACT_RESIDENCE_NODE = "zone_residential_abstract"
RESIDENCE_UNLOCK_REASONS: FrozenSet[str] = frozenset({
    "invite",
    "friend_tier",
    "quest_lead",
    "tailed",
    "cohabitant",
    "family",
})

_FRIEND_TIER_MIN_SCORE = 100
_UNLOCK_REL_TIERS: FrozenSet[str] = frozenset({
    "friend",
    "lunch_friend",
    "mutual_attraction",
    "close_friend",
    "best_friend",
    "confidant",
    "lover",
    "partner",
    "spouse",
    "family",
})


def _slugify_res(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text or "").strip().lower()).strip("_")


_UNSET = object()


def _resolve_residence_lookup_records(
    session_id: Optional[int],
    npc: Optional[Mapping[str, Any] | str],
    *,
    roster_row: Any = _UNSET,
    contact_row: Any = _UNSET,
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Resolves caller NPC dict alongside world_roster and contact DB rows."""
    npc_dict: Dict[str, Any] = dict(npc) if isinstance(npc, Mapping) else {}
    basic = npc_dict.get("basic_info") if isinstance(npc_dict.get("basic_info"), Mapping) else {}
    lookup_key = (
        str(npc).strip()
        if isinstance(npc, str)
        else str(
            npc_dict.get("npc_key")
            or npc_dict.get("npc_id")
            or npc_dict.get("name")
            or basic.get("name")
            or ""
        ).strip()
    )

    db_row: Optional[Dict[str, Any]] = None if roster_row is _UNSET else (dict(roster_row) if isinstance(roster_row, Mapping) else None)
    eff_contact_row: Optional[Dict[str, Any]] = None if contact_row is _UNSET else (dict(contact_row) if isinstance(contact_row, Mapping) else None)
    premerged = bool(npc_dict.get("_roster_premerged"))
    if session_id is not None and lookup_key:
        if roster_row is _UNSET and not premerged:
            try:
                db_row = db.get_world_roster_npc(int(session_id), lookup_key, include_legacy_rosters=False)
            except Exception:
                db_row = None
        if contact_row is _UNSET and not premerged:
            try:
                eff_contact_row = db.get_contact(int(session_id), lookup_key, resolve_relations=False)
            except Exception:
                eff_contact_row = None
    if not npc_dict:
        if isinstance(db_row, dict):
            npc_dict = dict(db_row)
        elif isinstance(eff_contact_row, dict):
            npc_dict = dict(eff_contact_row)
    return npc_dict, db_row, eff_contact_row


def _parse_int_score(raw: Any) -> Optional[int]:
    if raw is None or raw == "" or isinstance(raw, bool):
        return None
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return None


def _is_player_household_cohabitant(
    sess_id: Optional[int],
    contact_row: Optional[Dict[str, Any]],
    db_row: Optional[Dict[str, Any]],
    *,
    household_cache: Optional[dict[int, Optional[Dict[str, Any]]]] = None,
    player_last_name: Optional[str] = None,
) -> bool:
    """Checks contact/household cohabitation safely without trusting raw SQL household_role defaults."""
    c_rel = contact_row.get("relations") if isinstance(contact_row, Mapping) and isinstance(contact_row.get("relations"), Mapping) else {}
    if c_rel.get("cohabiting_family") is True:
        return True
    db_rel = db_row.get("relations") if isinstance(db_row, Mapping) and isinstance(db_row.get("relations"), Mapping) else {}
    if db_rel.get("cohabiting_family") is True:
        return True

    if sess_id is None or not isinstance(contact_row, Mapping):
        return False
    hh_id = contact_row.get("household_id")
    if not hh_id:
        return False
    try:
        hh_int = int(hh_id)
        if household_cache is not None and hh_int in household_cache:
            hh = household_cache[hh_int]
        else:
            hh = db.get_household_by_id(hh_int)
            if household_cache is not None:
                household_cache[hh_int] = hh if isinstance(hh, dict) else (dict(hh) if isinstance(hh, Mapping) else None)
        if not isinstance(hh, Mapping):
            return False
        hh_key = str(hh.get("household_key") or "").strip().lower()
        if hh_key.startswith("player"):
            return True
        hh_surname = str(hh.get("surname") or "").strip().lower()
        if not hh_surname:
            return False
        if player_last_name is not None:
            return bool(player_last_name and player_last_name.lower() == hh_surname)
        session_row = (
            db.get_session_meta(int(sess_id))
            if hasattr(db, "get_session_meta")
            else (db.get_session(int(sess_id)) if hasattr(db, "get_session") else None)
        )
        char_id = int((session_row or {}).get("character_id") or 0)
        if char_id and hasattr(db, "get_character_by_id"):
            p_char = db.get_character_by_id(char_id, include_overrides=False)
            p_name = str((p_char or {}).get("name") or "").strip()
            p_parts = p_name.split()
            if p_parts and p_parts[-1].lower() == hh_surname:
                return True
    except Exception:
        pass
    return False


def can_materialize_npc_residence(
    session_id: Optional[int] | Mapping[str, Any],
    npc: Optional[Mapping[str, Any] | str | int] = None,
    reason: str = "",
    *,
    roster_row: Any = _UNSET,
    contact_row: Any = _UNSET,
    primary_property: Any = _UNSET,
    contacts: Optional[list[dict[str, Any]]] = None,
    person_ties: Optional[list[Mapping[str, Any]]] = None,
    household_cache: Optional[dict[int, Optional[Dict[str, Any]]]] = None,
    player_last_name: Optional[str] = None,
) -> bool:
    """
    Returns True if an NPC's private residence is unlocked or eligible for concrete
    world-node materialization rather than collapsing to the abstract residential district.
    """
    if isinstance(session_id, Mapping):
        npc_obj: Optional[Mapping[str, Any] | str] = session_id
        sess_id: Optional[int] = int(npc) if isinstance(npc, int) else None
    else:
        sess_id = int(session_id) if session_id is not None else None
        npc_obj = npc if isinstance(npc, (Mapping, str)) else None

    clean_reason = str(reason or "").strip().lower()
    if clean_reason in RESIDENCE_UNLOCK_REASONS:
        return True

    npc_dict, db_row, eff_contact_row = _resolve_residence_lookup_records(
        sess_id, npc_obj, roster_row=roster_row, contact_row=contact_row
    )
    if not npc_dict and not db_row and not eff_contact_row:
        return False

    basic = npc_dict.get("basic_info") if isinstance(npc_dict.get("basic_info"), Mapping) else {}
    db_basic = db_row.get("basic_info") if isinstance(db_row, Mapping) and isinstance(db_row.get("basic_info"), Mapping) else {}
    c_basic = eff_contact_row.get("basic_info") if isinstance(eff_contact_row, Mapping) and isinstance(eff_contact_row.get("basic_info"), Mapping) else {}
    has_db_record = (db_row is not None) or (eff_contact_row is not None)

    # 1. Explicit persisted unlock flag: DB truth is strictly authoritative over stale caller dicts
    if db_row is not None:
        if bool(db_row.get("residence_unlocked")):
            return True
    elif eff_contact_row is not None:
        if bool(c_basic.get("residence_unlocked")):
            return True
    else:
        if bool(npc_dict.get("residence_unlocked") or basic.get("residence_unlocked")):
            return True

    # 2. Explicit cohabitation or verified player-household membership (never trust bare SQL household_role)
    for src in (npc_dict, basic, db_row or {}, db_basic, c_basic):
        if isinstance(src, Mapping) and (src.get("cohabiting") or src.get("cohabiting_family")):
            return True
    if _is_player_household_cohabitant(
        sess_id, eff_contact_row, db_row,
        household_cache=household_cache,
        player_last_name=player_last_name,
    ):
        return True

    # 3. Romantic partner / Friend-tier relationship (>= 100): DB truth authoritative when present
    tier_sources = (db_row or {}, db_basic, eff_contact_row or {}, c_basic) if has_db_record else (npc_dict, basic)
    for src in tier_sources:
        if isinstance(src, Mapping) and (src.get("is_romantic") or src.get("romantic_partner")):
            return True
        if isinstance(src, Mapping):
            tier_norm = str(src.get("relationship_tier") or "").strip().lower().replace(" ", "_")
            if tier_norm in _UNLOCK_REL_TIERS or tier_norm.startswith("mutual_attraction"):
                return True

    raw_score_candidates = (
        ((db_row or {}).get("affinity_score"), (eff_contact_row or {}).get("relationship_score"))
        if has_db_record
        else (npc_dict.get("affinity_score"), npc_dict.get("relationship_score"), basic.get("affinity_score"))
    )
    all_scores: List[int] = []
    for raw_score in raw_score_candidates:
        parsed = _parse_int_score(raw_score)
        if parsed is not None:
            all_scores.append(parsed)
    if all_scores and max(all_scores) >= _FRIEND_TIER_MIN_SCORE:
        return True

    # 4. Active spare-key holder against the player's primary property
    if sess_id is not None and npc_dict:
        try:
            from .residences import is_npc_active_spare_key_holder

            eff_prop = db.get_primary_property(sess_id) if primary_property is _UNSET else primary_property
            spare_keys = eff_prop.get("spare_keys") if isinstance(eff_prop, Mapping) else None
            if spare_keys and is_npc_active_spare_key_holder(
                sess_id, npc_dict, spare_keys, contacts=contacts, person_ties=person_ties
            ):
                return True
        except Exception:
            pass

    return False


_STUDIO_OCCUPATION_RE = re.compile(
    r"\b(?:intern|part[_\-\s]?time|drifter|freelancer|barista|clerk|cashier|waiter)\b",
    re.IGNORECASE,
)
_STUDENT_WORD_RE = re.compile(r"\bstudent\b", re.IGNORECASE)
_STUDENT_GRADES: FrozenSet[str] = frozenset({"freshman", "sophomore", "junior", "senior"})


def _as_dict(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip().startswith("{"):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, Mapping):
                return dict(parsed)
        except Exception:
            return {}
    return {}


def select_npc_residence_unit_template(
    npc_row: Mapping[str, Any] | None,
    contact_row: Mapping[str, Any] | None,
    scen_key: str,
) -> str:
    """Deterministically selects a residential unit template for an unlocked NPC home."""
    from mechanics.characters.rosters.roster_tags import is_child_age_group, is_student_age_group

    npc_d = _as_dict(npc_row)
    npc_basic = _as_dict(npc_d.get("basic_info")) or _as_dict(npc_d.get("basic_info_json"))
    npc_rel = _as_dict(npc_d.get("relations"))
    c_d = _as_dict(contact_row)
    c_basic = _as_dict(c_d.get("basic_info")) or _as_dict(c_d.get("basic_info_json"))
    c_rel = _as_dict(c_d.get("relations"))
    sources = (npc_d, npc_basic, npc_rel, c_d, c_basic, c_rel)

    # 1. Multi-member shared household or cohabiting family
    for src in sources:
        if str(src.get("shared_residence_group") or "").strip():
            return "family_home_unit"
        if src.get("cohabiting_family") is True:
            return "family_home_unit"

    # 2. Student / youth peer
    scen_low = str(scen_key or "").strip().lower()
    is_school_ctx = any(k in scen_low for k in ("anomalous_high_school", "high_school", "school", "academy"))
    if not is_school_ctx and scen_low:
        try:
            from .seeds import is_school_scenario

            is_school_ctx = bool(is_school_scenario(scen_low))
        except Exception:
            is_school_ctx = False

    is_faculty = any(
        str(src.get("social_role_type") or "").strip().lower() == "faculty_staff"
        for src in sources
    )
    for src in sources:
        age_val = src.get("age_group")
        if age_val and (is_student_age_group(age_val) or is_child_age_group(age_val)):
            return "family_home_unit"
        if str(src.get("social_role_type") or "").strip().lower() == "student_peer":
            return "family_home_unit"
        if bool(src.get("is_student_agent")):
            return "family_home_unit"
        if is_school_ctx and not is_faculty:
            grade_low = str(src.get("grade") or "").strip().lower()
            role_txt = str(src.get("role") or src.get("occupation") or src.get("job") or "")
            if grade_low in _STUDENT_GRADES or bool(src.get("is_student")) or _STUDENT_WORD_RE.search(role_txt):
                return "family_home_unit"

    # 3. Young-adult / budget / transient occupations
    for src in sources:
        for field in ("role", "occupation", "job"):
            txt = str(src.get(field) or "").strip()
            if txt and _STUDIO_OCCUPATION_RE.search(txt):
                return "studio_unit"

    return "one_bedroom_apt"


def unlock_npc_residence_node(
    session_id: int,
    npc_key_or_name: str,
    unlock_reason: str = "",
    turn_number: int = 1,
    scen_key: str = "",
    reason: Optional[str] = None,
) -> str:
    """
    Atomically materializes a canonical private FACILITY + ROOM node for an NPC
    and records residence_unlocked=True in world_roster + matching contacts with
    full turn-snapshot rollback parity. Returns the concrete home ROOM node ID.
    """
    from .residences import ensure_npc_residence_materialized, is_adult_special_agent_contact
    from .room_tree import _parse_state_json, get_node_space_role
    from .unit_templates import ensure_unit_interior_materialized

    sess_id = int(session_id)
    key_str = str(npc_key_or_name or "").strip()
    if not key_str:
        return ""
    eff_reason = str(unlock_reason or reason or "invite").strip().lower() or "invite"
    eff_scen = str(scen_key or "fantasy").strip() or "fantasy"
    t_num = max(1, int(turn_number or 1))

    db_row = db.get_world_roster_npc(sess_id, key_str, include_legacy_rosters=False)
    any_row = db_row or db.get_world_roster_npc(sess_id, key_str, include_legacy_rosters=True)
    contact_row = db.get_contact(sess_id, key_str)

    npc_name = str(
        (any_row or {}).get("name")
        or (contact_row or {}).get("name")
        or key_str.replace("_", " ").title()
    ).strip()
    slug = _slugify_res(npc_name or key_str) or _slugify_res(key_str) or "resident"

    npc_payload: Dict[str, Any] = {}
    if isinstance(any_row, dict):
        npc_payload.update(any_row)
    elif isinstance(contact_row, dict):
        npc_payload.update(contact_row)
    else:
        npc_payload["name"] = npc_name
        npc_payload["npc_id"] = key_str

    def _extract_shared_residence_group(*records: Mapping[str, Any] | None) -> str:
        for rec in records:
            if not isinstance(rec, Mapping):
                continue
            b_rec = rec.get("basic_info")
            if isinstance(b_rec, Mapping):
                grp = str(b_rec.get("shared_residence_group") or "").strip()
                if grp:
                    return grp
            grp_top = str(rec.get("shared_residence_group") or "").strip()
            if grp_top:
                return grp_top
        return ""

    with db.UnitOfWork() as conn:
        existing_nodes = {n["node_id"]: n for n in db.get_session_world_nodes(sess_id, conn=conn)}
        res_group_hint = _extract_shared_residence_group(db_row, any_row, contact_row)
        roster_rows: list[dict[str, Any]] | None = None
        candidate_home = str((db_row or {}).get("home_node_id") or "").strip()
        existing_home_node = existing_nodes.get(candidate_home) if candidate_home else None
        if (
            res_group_hint
            and (
                not candidate_home
                or candidate_home == SHARED_ABSTRACT_RESIDENCE_NODE
                or existing_home_node is None
                or str(existing_home_node.get("node_type") or "").upper() != "ROOM"
            )
        ):
            roster_rows = list(db.get_world_roster(sess_id, include_legacy_rosters=False, conn=conn) or [])
            for rr in roster_rows:
                if _extract_shared_residence_group(rr) != res_group_hint:
                    continue
                co_home = str(rr.get("home_node_id") or "").strip()
                co_node = existing_nodes.get(co_home) if co_home else None
                if (
                    co_home
                    and co_home != SHARED_ABSTRACT_RESIDENCE_NODE
                    and co_node is not None
                    and str(co_node.get("node_type") or "").upper() == "ROOM"
                ):
                    candidate_home = co_home
                    existing_home_node = co_node
                    break
        if (
            candidate_home
            and candidate_home != SHARED_ABSTRACT_RESIDENCE_NODE
            and existing_home_node is not None
            and str(existing_home_node.get("node_type") or "").upper() == "ROOM"
        ):
            home_nid = candidate_home
            if home_nid.startswith("sub_npc_res_") and get_node_space_role(existing_home_node) == "unit":
                ensure_unit_interior_materialized(sess_id, home_nid, turn_number=t_num, conn=conn)
        else:
            home_nid = ""
            if is_adult_special_agent_contact(npc_payload) or bool(npc_payload.get("is_student_agent")):
                try:
                    sa_sub_id, _ = ensure_npc_residence_materialized(sess_id, npc_payload, scen_key=eff_scen)
                    if sa_sub_id and sa_sub_id != SHARED_ABSTRACT_RESIDENCE_NODE:
                        home_nid = sa_sub_id
                except Exception:
                    home_nid = ""

            if not home_nid:
                res_zone = next(
                    (
                        n
                        for n in existing_nodes.values()
                        if str(n.get("node_type") or "").upper() == "ZONE"
                        and str(n.get("category") or "").lower() == "residential"
                        and n.get("node_id") != SHARED_ABSTRACT_RESIDENCE_NODE
                    ),
                    None,
                ) or next(
                    (
                        n
                        for n in existing_nodes.values()
                        if str(n.get("node_type") or "").upper() == "ZONE"
                        and n.get("node_id") != SHARED_ABSTRACT_RESIDENCE_NODE
                    ),
                    None,
                )

                zone_id: Optional[str] = str(res_zone["node_id"]) if res_zone else None
                zone_name = str(res_zone.get("name") or "Residential District") if res_zone else "Residential District"

                res_group = res_group_hint
                cohab_names: list[str] = []
                if res_group:
                    if roster_rows is None:
                        roster_rows = list(db.get_world_roster(sess_id, include_legacy_rosters=False, conn=conn) or [])
                    for rr in roster_rows:
                        if _extract_shared_residence_group(rr) == res_group and rr.get("name"):
                            cohab_names.append(str(rr["name"]).strip())
                hh_slug = _slugify_res(res_group) if res_group else ""
                if hh_slug:
                    fac_id = f"fac_npc_res_hh_{hh_slug}"
                    home_nid = f"sub_npc_res_hh_{hh_slug}"
                    display_owners = " & ".join(cohab_names[:2]) if len(cohab_names) >= 2 else npc_name
                    fac_name = f"{display_owners}'s Residence"
                    sub_name = "Shared Residence"
                else:
                    fac_id = f"fac_npc_res_{slug}"
                    fac_name = f"{npc_name}'s Residence"
                    home_nid = f"sub_npc_res_{slug}"
                    sub_name = f"{npc_name}'s Home"

                if fac_id not in existing_nodes:
                    db.save_world_node(
                        session_id=sess_id,
                        node_id=fac_id,
                        parent_id=zone_id,
                        name=fac_name,
                        node_type="FACILITY",
                        category="residential",
                        privacy_level="private",
                        is_enclosed=1,
                        is_transit_hub=0,
                        access_tier="private",
                        is_dynamic=1,
                        state_json={
                            "privacy_level": "private",
                            "owner_npc_id": key_str,
                            "owner_npc_name": npc_name,
                        },
                        created_turn=t_num,
                    )
                    if zone_id:
                        db.save_world_edge(
                            session_id=sess_id,
                            from_node_id=zone_id,
                            to_node_id=fac_id,
                            travel_minutes=2,
                            edge_type="door",
                            is_bidirectional=1,
                        )
                        sibling_facs = [
                            n["node_id"]
                            for n in existing_nodes.values()
                            if n.get("node_type") == "FACILITY"
                            and n.get("parent_id") == zone_id
                            and n["node_id"] != fac_id
                        ]
                        for sf_id in sibling_facs[:2]:
                            db.save_world_edge(
                                session_id=sess_id,
                                from_node_id=fac_id,
                                to_node_id=sf_id,
                                travel_minutes=5,
                                edge_type="pathway",
                                is_bidirectional=1,
                            )

                existing_sub = existing_nodes.get(home_nid)
                existing_sub_state = _parse_state_json(existing_sub) if existing_sub else {}
                has_existing_children = any(
                    str(n.get("parent_id") or "").strip() == home_nid
                    and str(n.get("node_type") or "").strip().upper() == "ROOM"
                    for n in existing_nodes.values()
                )
                already_materialized_unit = bool(
                    existing_sub
                    and (existing_sub_state.get("unit_materialized") is True or has_existing_children)
                )
                if not already_materialized_unit:
                    tpl_id = str(existing_sub_state.get("unit_template_id") or "").strip() or select_npc_residence_unit_template(
                        any_row, contact_row, eff_scen
                    )
                    unit_state = dict(existing_sub_state)
                    unit_state.update({
                        "privacy_level": "private",
                        "is_private_intimate": True,
                        "owner_npc_id": key_str,
                        "owner_npc_name": npc_name,
                        "space_role": "unit",
                        "unit_template_id": tpl_id,
                    })
                    db.save_world_node(
                        session_id=sess_id,
                        node_id=home_nid,
                        parent_id=fac_id,
                        name=sub_name,
                        node_type="ROOM",
                        category="residential",
                        privacy_level="private",
                        is_enclosed=1,
                        is_transit_hub=0,
                        access_tier="private",
                        is_dynamic=1,
                        state_json=unit_state,
                        space_role="unit",
                        created_turn=t_num if existing_sub is None else None,
                    )
                    db.save_world_edge(
                        session_id=sess_id,
                        from_node_id=fac_id,
                        to_node_id=home_nid,
                        travel_minutes=1,
                        edge_type="door",
                        is_bidirectional=1,
                    )
                    ensure_unit_interior_materialized(sess_id, home_nid, turn_number=t_num, conn=conn)
                    db.save_session_location(
                        sess_id,
                        home_nid,
                        zone_name,
                        fac_name,
                        sub_name,
                        atmosphere="quiet private quarters",
                        is_dynamic=1,
                    )

        updated = db.set_world_roster_residence_unlocked(
            sess_id,
            key_str,
            eff_reason,
            home_node_id=home_nid,
            turn_number=t_num,
            conn=conn,
        )
        if updated is None:
            seed_data: Dict[str, Any] = {
                "npc_key": str((contact_row or {}).get("npc_id") or key_str),
                "name": npc_name,
                "origin": "legacy_adapter",
                "tier_status": "promoted",
                "affinity_score": int((contact_row or {}).get("relationship_score") or 0),
                "residence_unlocked": False,
                "home_node_id": "",
            }
            if isinstance(contact_row, dict):
                c_basic = contact_row.get("basic_info")
                if isinstance(c_basic, Mapping):
                    seed_data["basic_info"] = dict(c_basic)
                if contact_row.get("role"):
                    seed_data["role"] = str(contact_row["role"])
            db.upsert_world_roster_npc(sess_id, seed_data, turn_number=0, conn=conn)
            db.set_world_roster_residence_unlocked(
                sess_id,
                key_str,
                eff_reason,
                home_node_id=home_nid,
                turn_number=t_num,
                conn=conn,
            )

        res_group_sync = res_group_hint
        if res_group_sync and home_nid:
            if roster_rows is None:
                roster_rows = list(db.get_world_roster(sess_id, include_legacy_rosters=False, conn=conn) or [])
            for co_row in roster_rows:
                co_id = str(co_row.get("npc_id") or "").strip()
                if not co_id or co_id.lower() == key_str.lower():
                    continue
                if _extract_shared_residence_group(co_row) == res_group_sync:
                    db.upsert_world_roster_npc(
                        sess_id,
                        {"npc_id": co_id, "name": co_row.get("name"), "home_node_id": home_nid},
                        turn_number=0,
                        conn=conn,
                    )

    return home_nid
