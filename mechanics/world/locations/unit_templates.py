from __future__ import annotations

"""Deterministic residential unit interior templates and idempotent materializer."""

import json
import time
from typing import Any, Mapping

import db

from .room_tree import (
    MAX_ROOM_TREE_DEPTH,
    _filter_portal_props,
    _parse_state_json,
    get_node_space_role,
    get_room_depth_below_facility_in_memory,
    resolve_landing_node_id,
)
from .seeds import get_room_contextual_props

UNIT_TEMPLATES: dict[str, list[dict[str, Any]]] = {
    "studio_unit": [
        {
            "slug": "living_room",
            "name": "Main Living & Sleeping Area",
            "space_role": "room",
            "is_enclosed": 1,
            "is_entrance": True,
            "privacy_level": "semi_private",
            "atmosphere": "Compact single-room living quarters combining a neat sleeping corner with modest seating.",
        },
        {
            "slug": "kitchenette",
            "name": "Kitchenette",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "semi_private",
            "atmosphere": "Narrow counter fitted with a two-burner stove, kettle, and compact refrigerator.",
        },
        {
            "slug": "bathroom",
            "name": "Bathroom",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Clean tiled washroom with a glass shower stall and mirrored basin.",
        },
    ],
    "one_bedroom_apt": [
        {
            "slug": "living_room",
            "name": "Living Room",
            "space_role": "room",
            "is_enclosed": 1,
            "is_entrance": True,
            "privacy_level": "semi_private",
            "atmosphere": "Warm everyday sitting area with a low sofa, side table, and soft lamp lighting.",
        },
        {
            "slug": "kitchen",
            "name": "Kitchen & Dining Bar",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "semi_private",
            "atmosphere": "Practical kitchen galley opening onto a tidy two-seat dining bar.",
        },
        {
            "slug": "bedroom",
            "name": "Bedroom",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Quiet enclosed bedroom with curtained windows, dressed bed, and personal wardrobe.",
        },
        {
            "slug": "bathroom",
            "name": "Bathroom & Shower",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Private tiled bathroom fitted with a warm rainfall shower and vanity shelf.",
        },
    ],
    "agent_billet_suite": [
        {
            "slug": "living_room",
            "name": "Living Area & Desk",
            "space_role": "room",
            "is_enclosed": 1,
            "is_entrance": True,
            "privacy_level": "semi_private",
            "atmosphere": "Disciplined service quarters arranged with a briefing desk, sofa, and muted wall lamps.",
        },
        {
            "slug": "kitchenette",
            "name": "Compact Kitchenette",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "semi_private",
            "atmosphere": "Efficient steel-trimmed kitchenette stocked with mugs, rations, and a drip brewer.",
        },
        {
            "slug": "bedroom",
            "name": "Bedroom",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Restful private sleeping room shielded by blackout blinds and a heavy linen duvet.",
        },
        {
            "slug": "bathroom",
            "name": "En-Suite Bathroom",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Crisp en-suite washroom with recessed lighting and dry towel racks.",
        },
        {
            "slug": "balcony",
            "name": "Shaded Balcony Alcove",
            "space_role": "alcove",
            "is_enclosed": 0,
            "privacy_level": "semi_private",
            "sound_transmission": "open",
            "atmosphere": "Narrow recessed balcony under deep eaves, shaded from street view above the courtyard.",
        },
    ],
    "cloister_suite": [
        {
            "slug": "living_room",
            "name": "Tatami Sitting Room",
            "space_role": "room",
            "is_enclosed": 1,
            "is_entrance": True,
            "privacy_level": "semi_private",
            "atmosphere": "Hushed tatami sitting room scented faintly with cedar and incense around a low tea table.",
        },
        {
            "slug": "bedroom",
            "name": "Sleeping Alcove",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Private tucked sleeping chamber lined with folded futon bedding and soft shoji screens.",
        },
        {
            "slug": "washroom",
            "name": "Cedar Washroom",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Warm cedar-paneled washroom with a wooden soaking tub and stone floor drain.",
        },
        {
            "slug": "veranda",
            "name": "Garden Veranda",
            "space_role": "alcove",
            "is_enclosed": 0,
            "privacy_level": "semi_private",
            "sound_transmission": "open",
            "atmosphere": "Open timber veranda sheltered by overhanging eaves facing a quiet walled garden.",
        },
    ],
    "luxury_condo_unit": [
        {
            "slug": "living_room",
            "name": "Foyer & Living Lounge",
            "space_role": "room",
            "is_enclosed": 1,
            "is_entrance": True,
            "privacy_level": "semi_private",
            "atmosphere": "Airy high-floor lounge with floor-to-ceiling glass, stone accents, and plush seating.",
        },
        {
            "slug": "kitchen",
            "name": "Open Kitchen",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "semi_private",
            "atmosphere": "Sleek marble-island kitchen with recessed appliances and pendant bar lighting.",
        },
        {
            "slug": "bedroom",
            "name": "Master Bedroom",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Expansive private master suite framed by heavy drapes, plush rug, and city glow.",
        },
        {
            "slug": "bathroom",
            "name": "En-Suite Bath & Shower",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Spa-like stone bathroom featuring a deep soaking tub and frameless glass shower.",
        },
        {
            "slug": "balcony",
            "name": "Private Skyline Balcony",
            "space_role": "alcove",
            "is_enclosed": 0,
            "privacy_level": "semi_private",
            "sound_transmission": "open",
            "atmosphere": "Sheltered high-rise balcony alcove tucked behind frosted glass overlooking the skyline.",
        },
    ],
    "family_home_unit": [
        {
            "slug": "living_room",
            "name": "Living Room",
            "space_role": "room",
            "is_enclosed": 1,
            "is_entrance": True,
            "privacy_level": "semi_private",
            "atmosphere": "Lived-in family sitting room with a low coffee table, cushioned sofa, and framed photographs.",
        },
        {
            "slug": "kitchen",
            "name": "Family Kitchen",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "semi_private",
            "atmosphere": "Bright household kitchen with warm cabinetry, ceramic bowls, and a tidy breakfast counter.",
        },
        {
            "slug": "bedroom",
            "name": "Private Bedroom",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Quiet personal bedroom lined with a study desk, neat bedding, and drawn fabric curtains.",
        },
        {
            "slug": "bathroom",
            "name": "Bathroom",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Clean residential washroom fitted with a tiled soaking tub, shower wand, and fogged mirror.",
        },
        {
            "slug": "patio",
            "name": "Back Garden Patio",
            "space_role": "alcove",
            "is_enclosed": 0,
            "privacy_level": "semi_private",
            "sound_transmission": "open",
            "attach_under_slug": "living_room",
            "atmosphere": "Sheltered stone garden patio framed by potted shrubs, laundry poles, and soft evening eaves.",
        },
    ],
    "love_hotel_mirrored_suite": [
        {
            "slug": "bedroom",
            "name": "Mirrored Bed & Lounge",
            "space_role": "room",
            "is_enclosed": 1,
            "is_entrance": True,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Dimly lit velvet suite featuring a plush king bed, ambient neon trim, and mirrored wall panels.",
        },
        {
            "slug": "bath",
            "name": "Private Mirrored Shower & Soaking Bath",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Steamy tiled bath suite with recessed colored lights, rainfall shower, and a deep soaking tub.",
        },
    ],
    "love_hotel_jacuzzi_suite": [
        {
            "slug": "bedroom",
            "name": "Penthouse Bed & Champagne Lounge",
            "space_role": "room",
            "is_enclosed": 1,
            "is_entrance": True,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Plush top-floor suite styled with an oversized canopy bed, velvet seating, and chilled glassware.",
        },
        {
            "slug": "bath",
            "name": "Private Rooftop Jacuzzi Bath",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Warm stone bathchamber anchored by a bubbling jetted tub, towel warmer, and soft mood lamps.",
        },
        {
            "slug": "terrace",
            "name": "Secluded Rooftop Sky Terrace",
            "space_role": "alcove",
            "is_enclosed": 0,
            "privacy_level": "private",
            "is_private_intimate": True,
            "sound_transmission": "muffled",
            "attach_under_slug": "bedroom",
            "atmosphere": "High-walled rooftop alcove shielded by frosted screens, padded loungers, and distant city lights.",
        },
    ],
    "mountain_cabin_unit": [
        {
            "slug": "hearth_room",
            "name": "Timber Hearth & Sitting Room",
            "space_role": "room",
            "is_enclosed": 1,
            "is_entrance": True,
            "privacy_level": "semi_private",
            "atmosphere": "Rustic log sitting room warmed by a cast-iron wood stove, woven rugs, and lantern light.",
        },
        {
            "slug": "bunk_bedroom",
            "name": "Loft Bunk Bedroom",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Snug timber-beamed sleeping loft stocked with wool blankets, cedar bunks, and quiet privacy.",
        },
        {
            "slug": "washroom",
            "name": "Cedar Washroom",
            "space_role": "room",
            "is_enclosed": 1,
            "privacy_level": "private",
            "is_private_intimate": True,
            "atmosphere": "Simple cedar-lined washroom with a porcelain basin, warm shower stall, and dry cotton towels.",
        },
        {
            "slug": "porch",
            "name": "Pine-Screened Cabin Porch",
            "space_role": "alcove",
            "is_enclosed": 0,
            "privacy_level": "semi_private",
            "sound_transmission": "open",
            "attach_under_slug": "hearth_room",
            "atmosphere": "Covered timber porch sheltered by pine boughs, wooden benches, and mountain air.",
        },
    ],
}

_NODE_UPSERT_SQL = """
INSERT INTO world_nodes
(session_id, node_id, parent_id, name, node_type, category, privacy_level,
 is_enclosed, is_transit_hub, access_tier, curfew_start_min, curfew_end_min,
 atmosphere, is_dynamic, state_json, created_at, space_role, created_turn)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(session_id, node_id) DO UPDATE SET
parent_id=excluded.parent_id,
name=excluded.name,
node_type=excluded.node_type,
category=excluded.category,
privacy_level=excluded.privacy_level,
is_enclosed=excluded.is_enclosed,
is_transit_hub=excluded.is_transit_hub,
access_tier=excluded.access_tier,
curfew_start_min=excluded.curfew_start_min,
curfew_end_min=excluded.curfew_end_min,
atmosphere=excluded.atmosphere,
is_dynamic=excluded.is_dynamic,
state_json=excluded.state_json,
space_role=excluded.space_role,
created_turn=excluded.created_turn
"""

_EDGE_UPSERT_SQL = """
INSERT INTO world_edges
(session_id, from_node_id, to_node_id, travel_minutes, edge_type,
 is_bidirectional, is_locked, lock_key_item, skill_check_type, skill_check_dc,
 created_at, sound_transmission, has_sightline)
VALUES (?, ?, ?, ?, ?, ?, 0, '', '', 0, ?, ?, ?)
ON CONFLICT(session_id, from_node_id, to_node_id) DO UPDATE SET
travel_minutes=excluded.travel_minutes,
edge_type=excluded.edge_type,
is_bidirectional=excluded.is_bidirectional,
sound_transmission=excluded.sound_transmission,
has_sightline=excluded.has_sightline
"""


def _upsert_edge_bidirectional(
    conn: Any,
    session_id: int,
    from_id: str,
    to_id: str,
    *,
    edge_type: str,
    travel_minutes: int = 1,
    sound_transmission: str | None = None,
    has_sightline: int | bool | None = None,
    now: float,
) -> None:
    eff_sound, eff_sight = db.normalize_edge_propagation(
        edge_type, sound_transmission, has_sightline,
    )
    conn.execute(
        _EDGE_UPSERT_SQL,
        (session_id, from_id, to_id, travel_minutes, edge_type, 1, now, eff_sound, eff_sight),
    )
    if from_id != to_id:
        conn.execute(
            _EDGE_UPSERT_SQL,
            (session_id, to_id, from_id, travel_minutes, edge_type, 1, now, eff_sound, eff_sight),
        )


def _materialize_on_conn(
    conn: Any,
    session_id: int,
    unit_node_id: str,
    turn_number: int,
) -> dict[str, Any]:
    cur = conn.execute(
        "SELECT * FROM world_nodes WHERE session_id = ?",
        (session_id,),
    )
    cols = [str(d[0]) for d in (cur.description or ())]
    rows = cur.fetchall()
    all_nodes = [
        dict(r) if isinstance(r, Mapping) else dict(zip(cols, r))
        for r in rows
    ]
    nodes_by_id = {
        str(n.get("node_id") or ""): n
        for n in all_nodes
        if str(n.get("node_id") or "")
    }
    unit_node = nodes_by_id.get(unit_node_id)
    if not unit_node:
        return {
            "materialized": False,
            "already_materialized": False,
            "reason": "missing_unit",
            "unit_node_id": unit_node_id,
            "created_node_ids": [],
        }

    unit_state = _parse_state_json(unit_node)
    template_id = str(unit_state.get("unit_template_id") or "").strip()

    if unit_state.get("unit_materialized") is True:
        return {
            "materialized": False,
            "already_materialized": True,
            "reason": "already_materialized",
            "unit_node_id": unit_node_id,
            "template_id": template_id,
            "entrance_node_id": resolve_landing_node_id(unit_node_id, nodes_by_id),
            "created_node_ids": [],
        }

    existing_children = [
        n for n in all_nodes
        if str(n.get("parent_id") or "").strip() == unit_node_id
        and str(n.get("node_type") or "").strip().upper() == "ROOM"
    ]
    if existing_children:
        return {
            "materialized": False,
            "already_materialized": True,
            "reason": "has_children",
            "unit_node_id": unit_node_id,
            "template_id": template_id,
            "entrance_node_id": resolve_landing_node_id(unit_node_id, nodes_by_id),
            "created_node_ids": [],
        }

    specs = UNIT_TEMPLATES.get(template_id)
    if not specs:
        return {
            "materialized": False,
            "already_materialized": False,
            "reason": "no_template",
            "unit_node_id": unit_node_id,
            "template_id": template_id,
            "created_node_ids": [],
        }

    non_alcove_slugs = {
        str(s["slug"]).strip()
        for s in specs
        if str(s.get("space_role") or "room").strip().lower() != "alcove"
    }
    has_nested_attach = False
    for spec in specs:
        attach_slug = str(spec.get("attach_under_slug") or "").strip()
        if not attach_slug:
            continue
        has_nested_attach = True
        if attach_slug not in non_alcove_slugs:
            raise ValueError(
                f"Unit template {template_id!r} spec {spec.get('slug')!r} references missing "
                f"or non-room attach_under_slug {attach_slug!r}"
            )

    required_depth = 2 if has_nested_attach else 1
    if get_room_depth_below_facility_in_memory(unit_node_id, nodes_by_id) + required_depth > MAX_ROOM_TREE_DEPTH:
        return {
            "materialized": False,
            "already_materialized": False,
            "reason": "max_depth",
            "unit_node_id": unit_node_id,
            "template_id": template_id,
            "created_node_ids": [],
        }

    eff_turn = int(turn_number or 0)
    now = time.time()
    unit_name = str(unit_node.get("name") or "")
    unit_category = str(unit_node.get("category") or "residential")
    unit_access_tier = str(unit_node.get("access_tier") or "private")
    curfew_start = unit_node.get("curfew_start_min")
    curfew_end = unit_node.get("curfew_end_min")
    inherited_owner_fields: dict[str, Any] = {}
    for key in ("owner_npc_id", "owner_npc_name"):
        if unit_state.get(key):
            inherited_owner_fields[key] = unit_state[key]

    created_ids: list[str] = []
    entrance_node_id = ""
    non_alcove_ids: list[str] = []
    alcove_specs: list[tuple[str, str, str, Mapping[str, Any]]] = []

    for spec in specs:
        slug = str(spec["slug"]).strip()
        child_id = f"{unit_node_id}__{slug}"
        attach_slug = str(spec.get("attach_under_slug") or "").strip()
        parent_id = f"{unit_node_id}__{attach_slug}" if attach_slug else unit_node_id
        name = str(spec["name"]).strip()
        role = str(spec.get("space_role") or "room").strip().lower()
        is_enclosed = int(spec.get("is_enclosed", 1))
        privacy_level = str(spec.get("privacy_level") or "semi_private").strip().lower()
        atmosphere = str(spec.get("atmosphere") or "").strip()
        props = _filter_portal_props(get_room_contextual_props(name, unit_name))

        child_state: dict[str, Any] = {
            **inherited_owner_fields,
            "privacy_level": privacy_level,
            "space_role": role,
            "props": props,
        }
        if spec.get("is_entrance"):
            child_state["is_entrance"] = 1
            entrance_node_id = child_id
        if spec.get("is_private_intimate"):
            child_state["is_private_intimate"] = True
        if role == "alcove":
            child_state["is_discreet"] = True
            child_state["sound_transmission"] = str(spec.get("sound_transmission") or "open")

        conn.execute(
            _NODE_UPSERT_SQL,
            (
                session_id,
                child_id,
                parent_id,
                name,
                "ROOM",
                unit_category,
                privacy_level,
                is_enclosed,
                0,
                unit_access_tier,
                curfew_start,
                curfew_end,
                atmosphere,
                1,
                json.dumps(child_state),
                now,
                role,
                eff_turn,
            ),
        )
        created_ids.append(child_id)
        if role == "alcove":
            alcove_specs.append((child_id, parent_id, attach_slug, spec))
        else:
            non_alcove_ids.append(child_id)

    if not entrance_node_id and non_alcove_ids:
        entrance_node_id = non_alcove_ids[0]

    if entrance_node_id:
        _upsert_edge_bidirectional(
            conn, session_id, unit_node_id, entrance_node_id,
            edge_type="door", travel_minutes=1, now=now,
        )
        for sib_id in non_alcove_ids:
            if sib_id == entrance_node_id:
                continue
            _upsert_edge_bidirectional(
                conn, session_id, entrance_node_id, sib_id,
                edge_type="door", travel_minutes=1, now=now,
            )
    for alc_id, alc_parent_id, attach_slug, alc_spec in alcove_specs:
        alc_target_id = alc_parent_id if attach_slug else entrance_node_id
        if not alc_target_id:
            continue
        _upsert_edge_bidirectional(
            conn, session_id, alc_target_id, alc_id,
            edge_type="alcove_threshold",
            travel_minutes=1,
            sound_transmission=str(alc_spec.get("sound_transmission") or "open"),
            has_sightline=0,
            now=now,
        )

    updated_unit_state = dict(unit_state)
    updated_unit_state["unit_materialized"] = True
    updated_unit_state["unit_materialized_turn"] = eff_turn
    updated_unit_state.setdefault("space_role", get_node_space_role(unit_node))
    conn.execute(
        "UPDATE world_nodes SET state_json = ? WHERE session_id = ? AND node_id = ?",
        (json.dumps(updated_unit_state), session_id, unit_node_id),
    )

    return {
        "materialized": True,
        "already_materialized": False,
        "unit_node_id": unit_node_id,
        "template_id": template_id,
        "entrance_node_id": entrance_node_id,
        "created_node_ids": created_ids,
        "turn_number": eff_turn,
    }


def ensure_unit_interior_materialized(
    session_id: int,
    unit_node_id: str,
    turn_number: int = 0,
    *,
    conn: Any = None,
) -> dict[str, Any]:
    """
    Idempotently materializes a templated residential unit's interior rooms using
    `<unit_node_id>__<slug>` IDs, hub-and-spoke door edges from the entrance room,
    and isolated `alcove_threshold` edges (has_sightline=0) for balconies/verandas.
    """
    uid = str(unit_node_id or "").strip()
    if not session_id or not uid:
        return {
            "materialized": False,
            "already_materialized": False,
            "reason": "missing_unit",
            "unit_node_id": uid,
            "created_node_ids": [],
        }

    if conn is not None:
        result = _materialize_on_conn(conn, int(session_id), uid, int(turn_number or 0))
        if result.get("materialized") and db.is_in_uow():
            db.invalidate_uow_cache()
        return result

    with db.UnitOfWork() as uow_conn:
        result = _materialize_on_conn(uow_conn, int(session_id), uid, int(turn_number or 0))
        if result.get("materialized"):
            db.invalidate_uow_cache()
        return result


__all__ = [
    "UNIT_TEMPLATES",
    "ensure_unit_interior_materialized",
]
