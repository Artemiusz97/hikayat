from __future__ import annotations
from .constants import *
import json
import re
from typing import Any, Collection, Mapping, Optional, Tuple
import db
from .seeds import *

def get_clean_leaf_location(location_str: str, default: str = "Local Area") -> str:
    """Returns the concise 3rd tier sub-location name from a tiered location string."""
    if not location_str:
        return default
    loc = str(location_str).strip()
    if not loc:
        return default
    if loc.startswith("{"):
        _, _, s = parse_tiered_location(loc)
        return s or default
    for sep in ("➔", "->", "✖"):
        if sep in loc:
            parts = [p.strip() for p in loc.split(sep) if p.strip()]
            return parts[-1] if parts else default
    return loc

def get_zone_location_name(location_str: str) -> str:
    """Returns the Tier 1 Zone name from a tiered location string."""
    if not location_str:
        return "Local Area"
    loc = str(location_str).strip()
    if loc.startswith("{"):
        z, _, _ = parse_tiered_location(loc)
        return z
    for sep in ("➔", "->", "✖"):
        if sep in loc:
            parts = [p.strip() for p in loc.split(sep) if p.strip()]
            return parts[0] if parts else loc
    return loc

def get_primary_location_name(location_str: str) -> str:
    """Returns the Tier 2 Primary Place name from a tiered location string."""
    if not location_str:
        return "Local Area"
    loc = str(location_str).strip()
    if loc.startswith("{"):
        _, p, _ = parse_tiered_location(loc)
        return p
    for sep in ("➔", "->", "✖"):
        if sep in loc:
            parts = [p.strip() for p in loc.split(sep) if p.strip()]
            return parts[1] if len(parts) >= 2 else (parts[0] if parts else loc)
    return loc

def get_clean_zone_short_name(zone_name: str) -> str:

    """Extracts a short, punchy region name (e.g. 'Forest of Sunlit Vale' -> 'Sunlit Vale')."""

    if not zone_name:

        return "Regional"

    z = str(zone_name).strip()

    if " & " in z:

        z = z.split(" & ")[0].strip()

    for pfx in ("Forest of ", "Woods of ", "Kingdom of ", "Empire of ", "Plains of ", "Mountains of ", "Hills of ", "Valley of ", "City of ", "Royal Capital of ", "Imperial Capital of ", "Central "):

        if z.startswith(pfx):

            z = z[len(pfx):].strip()

            break

    for sfx in (" Forest", " Woodlands", " Mountain", " Mountains", " Plains", " Farmlands", " Harbor", " Capital", " Range", " High School", " Academy", " University", " School", " Campus", " Institute"):

        if z.endswith(sfx) and len(z) > len(sfx):

            z = z[:-len(sfx)].strip()

            break

    return z or zone_name


_STUTTER_RE_1 = re.compile(r"\b([A-Za-z]{3,})(-[A-Za-z0-9]+)\s+\1\b", re.IGNORECASE)
_STUTTER_RE_2 = re.compile(r"\b([A-Za-z0-9]+-([A-Za-z]{3,}))\s+\2\b", re.IGNORECASE)
_STUTTER_RE_3 = re.compile(r"\b([A-Za-z]{3,})\s+\1\b", re.IGNORECASE)


def dedupe_location_stutter(text: str) -> str:
    """Removes adjacent stuttered words caused by prefix/epithet overlap (e.g. 'Neon-Mirage Neon Shopping Arcade' -> 'Neon-Mirage Shopping Arcade')."""
    if not text:
        return ""
    res = str(text)
    res = _STUTTER_RE_1.sub(r"\1\2", res)
    res = _STUTTER_RE_2.sub(r"\1", res)
    res = _STUTTER_RE_3.sub(r"\1", res)
    return res


def _normalize_realm_names_set(realm_names: Collection[str] | None) -> set[str]:
    if not realm_names:
        return set()
    if isinstance(realm_names, (str, bytes)):
        single = dedupe_location_stutter(str(realm_names).strip()).lower()
        return {single} if single else set()
    out: set[str] = set()
    for item in realm_names:
        cleaned = dedupe_location_stutter(str(item or "").strip()).lower()
        if cleaned:
            out.add(cleaned)
    return out


def format_clean_location_prose(
    location_str: str,
    include_zone: bool = False,
    preposition: str = "in",
    *,
    realm_names: Collection[str] | None = None,
    room_depth: int | None = None,
) -> str:
    """Formats a tiered location string ('Zone ➔ Facility ➔ [Unit ➔ ...] Room') into natural prose or concise badge display."""
    if not location_str:
        return "the local area"
    loc = dedupe_location_stutter(str(location_str).strip())
    if loc.startswith("{"):
        try:
            z, p, s = parse_tiered_location(loc)
            parts = [dedupe_location_stutter(x.strip()) for x in (z, p, s) if x and x.strip()]
        except Exception:
            parts = [loc]
    else:
        parts = [dedupe_location_stutter(p.strip()) for p in re.split(r"\s*(?:➔|->|✖)\s*", loc) if p and p.strip()]

    while len(parts) > 1 and parts[-1].lower() == "main area":
        parts.pop()

    if not parts:
        return loc

    if len(parts) == 1:
        return parts[0]

    realm_set = _normalize_realm_names_set(realm_names)
    while len(parts) >= 4 and parts[0].lower() in realm_set:
        parts = parts[1:]

    eff_depth: Optional[int] = None
    if room_depth is not None and not isinstance(room_depth, bool):
        try:
            eff_depth = int(room_depth)
        except (TypeError, ValueError):
            eff_depth = None

    if eff_depth is not None and eff_depth < 2:
        max_len = 2 + max(eff_depth, 1)
        while len(parts) > max_len:
            parts = parts[1:]

    is_deep_room = (eff_depth is not None and eff_depth >= 2 and len(parts) >= 3) or (
        eff_depth is None and len(parts) >= 4
    )

    if is_deep_room:
        room = parts[-1]
        immediate_parent = parts[-2]
        context_label = (
            immediate_parent
            if immediate_parent and room.lower() != immediate_parent.lower()
            else (
                parts[0]
                if parts[0] and room.lower() != parts[0].lower() and parts[0].lower() not in room.lower()
                else ""
            )
        )
    else:
        zone = parts[0]
        facility = parts[1]
        if len(parts) == 2:
            room = facility
        else:
            sub_room = parts[-1]
            room = facility if sub_room.lower() == facility.lower() else sub_room

        context_label = (
            zone
            if zone and room.lower() != zone.lower() and zone.lower() not in room.lower()
            else ""
        )

    if not include_zone or not context_label:
        return room

    if preposition == "paren":
        return f"{room} · {context_label}"

    lead_room = room if room.lower().startswith("the ") else f"the {room}"
    eff_prep = preposition or "in"
    return f"{lead_room} {eff_prep} {context_label}"


def format_clean_location_badge(
    location_str: str,
    include_zone: bool = True,
    *,
    realm_names: Collection[str] | None = None,
    room_depth: int | None = None,
) -> str:
    """Formats a tiered location string into 'Room · Zone' (or 'Leaf · ImmediateParent' for depth >= 2)."""
    if not location_str:
        return ""
    return format_clean_location_prose(
        location_str,
        include_zone=include_zone,
        preposition="paren",
        realm_names=realm_names,
        room_depth=room_depth,
    )


def format_venue_display(loc_path: str, style: str = "badge") -> str:
    """Formats 'A -> B -> C' into 'Room (Zone)' (badge), 'Room' (short), or 'the Room in Zone' (prose)."""
    if not loc_path:
        return ""
    if style == "short":
        return format_clean_location_prose(loc_path, include_zone=False)
    if style == "prose":
        return format_clean_location_prose(loc_path, include_zone=True, preposition="in")
    return format_clean_location_badge(loc_path, include_zone=True)


def format_short_venue_display(loc_path: str) -> str:
    """Formats 'A ➔ B ➔ C' into 'the Room in Zone' (or 'Room' if standalone leaf) for natural non-leaking prose."""
    return format_venue_display(loc_path, style="prose")


_PROSE_LOC_SEG_RE = r"[A-Z0-9\u00C0-\u024F\u1E00-\u1EFF\u4E00-\u9FFF][A-Za-z0-9\u00C0-\u024F\u1E00-\u1EFF\u4E00-\u9FFF.\-'’:]*(?:\s+(?:(?:of|the|&|in|der|die|das|des|dem|den|und|im|am|zur|zum|w|z|ze|we|na|do|od|di|ke|dari)\s+)?[A-Z0-9\u00C0-\u024F\u1E00-\u1EFF\u4E00-\u9FFF][A-Za-z0-9\u00C0-\u024F\u1E00-\u1EFF\u4E00-\u9FFF.\-'’:]*){0,7}"
_PROSE_TIERED_ARROW_RE = re.compile(
    rf"({_PROSE_LOC_SEG_RE})"
    rf"\s*(?:➔|->|✖)\s*({_PROSE_LOC_SEG_RE})"
    rf"(?:\s*(?:➔|->|✖)\s*({_PROSE_LOC_SEG_RE}))?"
    rf"(?:\s*(?:➔|->|✖)\s*({_PROSE_LOC_SEG_RE}))?"
    rf"(?:\s*(?:➔|->|✖)\s*({_PROSE_LOC_SEG_RE}))?"
)


def clean_narrative_location_arrows(text: str, include_zone: bool = True, preposition: str = "in") -> str:
    """Replaces raw 2- to 5-segment 'Zone ➔ Facility [➔ ...]' arrows inside narrative sentences with natural grammar and deduplicates stuttered words."""
    if not text:
        return ""
    res = dedupe_location_stutter(str(text))
    if "➔" not in res and "->" not in res and "✖" not in res:
        return res

    def _repl(m: re.Match) -> str:
        segs = [(g or "").strip() for g in m.groups() if g and g.strip()]
        if not segs:
            return m.group(0)

        trailing_punct = ""
        # Preserve trailing sentence period unless it's a dotted acronym like 'S.O.A.I.'
        if segs[-1].endswith(".") and not re.search(r"\b[A-Z]\.[A-Z]\.$", segs[-1]):
            trailing_punct = "."
            segs[-1] = segs[-1][:-1].rstrip()

        combined = " ➔ ".join(x for x in segs if x)
        formatted = format_clean_location_prose(combined, include_zone=include_zone, preposition=preposition)
        return f"{formatted}{trailing_punct}"

    return _PROSE_TIERED_ARROW_RE.sub(_repl, res)


def resolve_session_location_tokens(session_id: int = 0, template: str = "", scenario_key: str = "fantasy", char_name: str = "") -> str:

    """Replaces procedural tokens like {session_kingdom}, {session_school}, etc. with unique session-seeded names."""

    if not template or "{" not in template:

        return template or ""

    

    res = str(template)

    if "{session_kingdom}" in res:

        k_name = get_session_kingdom_name(session_id, scenario_key)

        if "fantasy" in scenario_key or "isekai" in scenario_key or "grimdark" in scenario_key:

            res = res.replace("{session_kingdom}", f"Royal Capital of {k_name}")

        else:

            res = res.replace("{session_kingdom}", k_name)

    if "{session_capital}" in res:

        k_name = get_session_kingdom_name(session_id, scenario_key)

        res = res.replace("{session_capital}", f"Royal Capital of {k_name}")

    if "{session_forest}" in res:

        res = res.replace("{session_forest}", get_session_forest_name(session_id, scenario_key))

    if "{session_ancient_forest}" in res:

        res = res.replace("{session_ancient_forest}", get_session_ancient_forest_name(session_id, scenario_key))

    if "{session_mountain}" in res:

        res = res.replace("{session_mountain}", get_session_mountain_name(session_id, scenario_key))

    if "{session_desert}" in res:

        res = res.replace("{session_desert}", get_session_desert_name(session_id, scenario_key))

    if "{session_caves}" in res:

        res = res.replace("{session_caves}", get_session_caves_name(session_id, scenario_key))

    if "{session_swamp}" in res:

        res = res.replace("{session_swamp}", get_session_swamp_name(session_id, scenario_key))

    if "{session_school}" in res:

        res = res.replace("{session_school}", get_session_school_name(session_id, scenario_key))

    if "{session_athletics_complex}" in res:

        res = res.replace("{session_athletics_complex}", get_session_athletics_complex_name(session_id, scenario_key))

    if "{session_student_commons}" in res:

        res = res.replace("{session_student_commons}", get_session_student_commons_name(session_id, scenario_key))

    if "{session_cultural_arts}" in res:

        res = res.replace("{session_cultural_arts}", get_session_cultural_arts_name(session_id, scenario_key))

    if "{session_abandoned_campus}" in res:

        res = res.replace("{session_abandoned_campus}", get_session_abandoned_campus_name(session_id, scenario_key))

    if "{session_classroom}" in res:

        res = res.replace("{session_classroom}", get_session_classroom_name(session_id, scenario_key))

    if "{session_park}" in res:

        res = res.replace("{session_park}", get_session_park_name(session_id, scenario_key))

    if "{session_cafe}" in res:

        res = res.replace("{session_cafe}", get_session_cafe_name(session_id, scenario_key))

    if "{session_arcade}" in res:

        res = res.replace("{session_arcade}", get_session_arcade_name(session_id, scenario_key))

    if "{session_cyber_city}" in res:

        res = res.replace("{session_cyber_city}", get_session_cyber_city_name(session_id, scenario_key))

    if "{session_ripperdoc}" in res:

        res = res.replace("{session_ripperdoc}", get_session_ripperdoc_name(session_id, scenario_key))

    if "{session_station}" in res:

        res = res.replace("{session_station}", get_session_station_name(session_id))

    if "{session_planet}" in res:

        res = res.replace("{session_planet}", get_session_planet_name(session_id))

    if "{session_airship}" in res:

        res = res.replace("{session_airship}", get_session_airship_name(session_id, scenario_key))

    if "{session_seaside}" in res:

        res = res.replace("{session_seaside}", get_session_seaside_name(session_id, scenario_key))

    if "{session_recreation_park}" in res:

        res = res.replace("{session_recreation_park}", get_session_recreation_park_name(session_id, scenario_key))

    if "{session_commercial}" in res:

        res = res.replace("{session_commercial}", get_session_commercial_district_name(session_id, scenario_key))


    if "{starting_zone}" in res:
        h_val = int(session_id) if session_id else 1
        urban_core_zones = [
            ("zone_city_center", "City Center"),
            ("zone_downtown", "Downtown Commercial Core"),
            ("zone_uptown", "Uptown Financial District"),
        ]
        if "{session_private_hq_1}" in res or "{session_private_agency_1}" in res:
            target_zid, target_raw = urban_core_zones[h_val % 3]
            target_fac_id = "loc_private_hq_1"
        elif "{session_private_hq_2}" in res or "{session_private_agency_2}" in res:
            target_zid, target_raw = urban_core_zones[(h_val + 1) % 3]
            target_fac_id = "loc_private_hq_2"
        else:
            target_zid, target_raw = ("zone_city_center", "City Center")
            target_fac_id = "loc_agency_hq"
        resolved_z = ""
        if session_id:
            try:
                fac_node = db.get_world_node(session_id, target_fac_id)
                parent_zid = (fac_node.get("parent_id") if isinstance(fac_node, dict) else None) or target_zid
                z_node = db.get_world_node(session_id, parent_zid)
                if isinstance(z_node, dict) and z_node.get("name"):
                    resolved_z = str(z_node["name"])
            except Exception:
                resolved_z = ""
        if not resolved_z:
            resolved_z = get_session_urban_zone_name(session_id, target_zid, target_raw, scenario_key)
        res = res.replace("{starting_zone}", resolved_z)

    if "{session_agency_hq}" in res:
        res = res.replace("{session_agency_hq}", get_session_agency_hq_name(session_id, scenario_key))

    if "{session_city}" in res:
        from .seeds import get_session_city_name
        res = res.replace("{session_city}", get_session_city_name(session_id, scenario_key))

    if "{session_agency}" in res:
        res = res.replace("{session_agency}", get_session_agency_name(session_id, scenario_key))

    if "{session_private_hq_1}" in res:
        res = res.replace("{session_private_hq_1}", get_session_private_agency_hq_name(session_id, scenario_key, agency_index=1))

    if "{session_private_hq_2}" in res:
        res = res.replace("{session_private_hq_2}", get_session_private_agency_hq_name(session_id, scenario_key, agency_index=2))

    if "{session_private_agency_1}" in res:
        res = res.replace("{session_private_agency_1}", get_session_private_agency_name(session_id, scenario_key, agency_index=1))

    if "{session_private_agency_2}" in res:
        res = res.replace("{session_private_agency_2}", get_session_private_agency_name(session_id, scenario_key, agency_index=2))

    if "{session_residential}" in res:

        res = res.replace("{session_residential}", get_session_residential_neighborhood_name(session_id, scenario_key))

    if "{session_player_house}" in res:

        res = res.replace("{session_player_house}", get_session_player_house_name(session_id, char_name, scenario_key))

    if "{session_player_desk}" in res:

        res = res.replace("{session_player_desk}", get_session_player_desk_name(session_id, char_name))

    return dedupe_location_stutter(res)


def resolve_default_sublocation(
    primary_name: str,
    zone_name: str = "",
    session_id: int = 0,
    scenario_key: str = "fantasy",
    char_name: str = "",
    *,
    nodes_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> str:
    """
    Deterministically resolves a grounded, context-appropriate Tier-3 sub-location
    for a Tier-2 facility/primary place so generic 'Main Area' never appears.
    """
    p_clean = str(primary_name or "").strip()
    z_clean = str(zone_name or "").strip()
    p_low = p_clean.lower()
    z_low = z_clean.lower()

    # 1. Check seeded world_nodes (in-memory first if provided, else SQLite)
    if p_clean and (nodes_by_id is not None or session_id):
        try:
            nodes = (
                list(nodes_by_id.values())
                if isinstance(nodes_by_id, Mapping)
                else db.get_session_world_nodes(session_id)
            )
            if nodes:
                fac_node = next(
                    (
                        n for n in nodes
                        if n.get("node_type") == "FACILITY"
                        and str(n.get("name") or "").strip().lower() == p_low
                    ),
                    None,
                )
                if fac_node:
                    child_rooms = [
                        n for n in nodes
                        if n.get("node_type") == "ROOM"
                        and n.get("parent_id") == fac_node.get("node_id")
                        and str(n.get("name") or "").strip().lower() not in ("", "main area")
                    ]
                    if child_rooms:
                        seeded_rooms = [r for r in child_rooms if not r.get("is_dynamic")] or child_rooms
                        ent_room = next(
                            (
                                r for r in seeded_rooms
                                if any(
                                    k in str(r.get("name") or "").lower()
                                    for k in ("entrance", "foyer", "lobby", "gate", "courtyard", "living room", "counter", "floor", "hall")
                                )
                            ),
                            seeded_rooms[0],
                        )
                        return str(ent_room.get("name") or "").strip()
        except Exception:
            pass

    # 2. Check scenario seed data for this primary place
    try:
        scen_data = get_scenario_seed_data(scenario_key)
        for z in scen_data.get("zones", []):
            for p in z.get("primary_locations", []):
                cand_p = str(p.get("name") or "").strip()
                cand_id = str(p.get("id") or "").strip()
                resolved_cand_p = resolve_session_location_tokens(session_id, cand_p, scenario_key, char_name) if session_id else cand_p
                if p_low and (p_low == cand_p.lower() or p_low == resolved_cand_p.lower() or p_low == cand_id.lower()):
                    subs_list = p.get("sub_locations") or []
                    for s_item in subs_list:
                        s_nm = str(s_item.get("name") or "").strip()
                        if s_nm and s_nm.lower() != "main area":
                            if s_nm in ("Homeroom Classroom", "loc_homeroom"):
                                return get_session_classroom_name(session_id, scenario_key)
                            if s_nm in ("Player's Desk", "sub_player_desk") and ("homeroom" in p_low or cand_id == "loc_homeroom"):
                                return get_session_player_desk_name(session_id, char_name)
                            return resolve_session_location_tokens(session_id, s_nm, scenario_key, char_name)
    except Exception:
        pass

    # 3. Contextual semantic inference by facility/building type
    if any(k in p_low for k in ("homeroom", "classroom", "class ", "lecture")):
        if "homeroom" in p_low:
            return get_session_player_desk_name(session_id, char_name) if session_id or char_name else "Classroom Desks"
        return "Lecture Desks & Podium"
    if any(k in p_low for k in ("library", "archive", "bookstore")):
        return "Reading Tables & Book Aisles"
    if any(k in p_low for k in ("infirmary", "clinic", "hospital", "medical", "triage", "nurse", "pharmacy", "apothecary")):
        return "Consultation Desk & Triage"
    if any(k in p_low for k in ("staff room", "teachers' staff", "faculty", "principal", "administration")):
        return "Faculty Workstations"
    if "council" in p_low:
        return "Council Conference Table"
    if any(k in p_low for k in ("gymnasium", "gym")):
        return "Main Bleachers & Court"
    if any(k in p_low for k in ("swimming pool", "pool", "aquatic")):
        return "Lap Lanes & Poolside Deck"
    if any(k in p_low for k in ("dojo", "martial arts")):
        return "Tatami Training Mat"
    if any(k in p_low for k in ("athletic field", "sports field", "running track", "track", "stadium", "athletics")):
        return "Running Track & Sidelines"
    if "shed" in p_low:
        return "Shaded Corner Behind Sheds"
    if any(k in p_low for k in ("storage", "vault", "equipment", "armory", "depot", "warehouse")):
        return "Equipment Racks & Shelving"
    if any(k in p_low for k in ("cafeteria", "dining", "canteen", "mess hall", "food court")):
        return "Main Dining Tables"
    if any(k in p_low for k in ("courtyard", "commons", "promenade", "plaza", "square", "quad")):
        return "Courtyard Fountain & Walkways" if "courtyard" in p_low or "commons" in p_low else "Central Plaza Walkway"
    if any(k in p_low for k in ("rooftop", "roof", "lookout", "overlook", "terrace", "balcony")):
        return "Railing Overlook"
    if any(k in p_low for k in ("hallway", "corridor", "walkway", "passage", "skywalk")):
        return "Main Corridor"
    if any(k in p_low for k in ("foyer", "shoe lockers", "front gate", "school gate", "gate", "entrance", "lobby", "atrium", "rotunda")):
        return "Entrance Doors & Foyer"
    if any(k in p_low for k in ("auditorium", "theater", "theatre", "stage", "concert")):
        return "Auditorium Stage & Seating"
    if any(k in p_low for k in ("music room", "orchestra", "choir", "band")):
        return "Practice Instruments & Alcove"
    if any(k in p_low for k in ("art studio", "fine arts", "studio", "clubroom", "club room", "student union", "arts")):
        return "Club Activity Table"
    if any(k in p_low for k in ("lab", "laboratory", "chemistry", "science", "robotics", "research")):
        return "Lab Workbenches"
    if any(k in p_low for k in ("glasshouse", "greenhouse", "botanical", "garden")):
        return "Interior Greenery Path"
    if any(k in p_low for k in ("clock tower", "abandoned", "derelict", "ruin", "crypt", "catacomb", "bunker", "dungeon", "cavern", "cave")):
        return "Inner Chamber"
    if any(k in p_low for k in ("residence", "house", "apartment", "penthouse", "home", "dorm", "quarters", "villa", "manor", "cottage", "safehouse")) or (
        "residential" in z_low and not any(k in p_low for k in ("park", "street", "station", "gate"))
    ):
        return "Living Room"
    if any(k in p_low for k in ("café", "cafe", "coffee", "roastery", "tea", "bakery", "diner", "restaurant", "ramen", "izakaya", "bistro", "boba")):
        return "Counter & Window Booths"
    if any(k in p_low for k in ("arcade", "game center", "karaoke", "bowling", "carnival", "midway", "theme park", "amusement")):
        return "Main Arcade & Concourse"
    if any(k in p_low for k in ("shop", "store", "boutique", "market", "bazaar", "mall", "shopping", "emporium", "outfitter", "konbini", "convenience")):
        return "Main Shop Floor"
    if any(k in p_low for k in ("tavern", "inn", "pub", "bar", "saloon", "lounge", "nightclub", "club", "parlor")):
        return "Main Lounge & Bar"
    if any(k in p_low for k in ("station", "terminal", "airport", "platform", "harbor", "port", "pier", "dock", "hangar", "rail", "yard")):
        return "Main Concourse & Platform"
    if any(k in p_low for k in ("shrine", "temple", "sanctuary", "cathedral", "chapel", "pagoda")):
        return "Main Sanctuary Courtyard"
    if any(k in p_low for k in ("agency", "headquarters", "tower hq", "operations", "precinct", "command", "guild", "office", "bureau", "garrison", "fort", "stronghold", "citadel")):
        return "Main Operations Hall"
    if any(k in p_low for k in ("park", "beach", "coast", "bay", "forest", "woods", "grove", "mountain", "trail", "lake", "camp")):
        return "Scenic Footpath"
    return "Central Concourse"


def _build_session_zone_index(session_id: int = 0, scenario_key: str = "fantasy") -> dict:

    zones = {}

    school_name = get_session_school_name(session_id, scenario_key) if is_school_scenario(scenario_key) else ""

    residential_name = get_session_residential_neighborhood_name(session_id, scenario_key) if is_school_scenario(scenario_key) else ""

    commercial_name = get_session_commercial_district_name(session_id, scenario_key) if is_school_scenario(scenario_key) else ""

    

    scen_data = get_scenario_seed_data(scenario_key)
    seed_zones_list = list(scen_data.get("zones", []))
    for _r in scen_data.get("realms") or []:
        if _r.get("primary_locations"):
            seed_zones_list.append({
                "id": _r.get("id", ""),
                "name": resolve_session_location_tokens(session_id, str(_r.get("name") or ""), scenario_key, ""),
                "primary_locations": _r.get("primary_locations") or [],
            })
        if _r.get("sub_locations"):
            _r_nm = resolve_session_location_tokens(session_id, str(_r.get("name") or ""), scenario_key, "")
            seed_zones_list.append({
                "id": _r.get("id", ""),
                "name": _r_nm,
                "primary_locations": [{"id": _r.get("id", ""), "name": _r_nm, "sub_locations": _r.get("sub_locations") or []}],
            })

    for z in seed_zones_list:

        z_name = z.get("name", "")
        orig_z_name = z_name

        if school_name and z_name in ("Main Academy Campus", "Main Academy Building"):

            z_name = school_name

        elif residential_name and z_name in ("Residential Neighborhood", "Residential Area"):

            z_name = residential_name

        elif commercial_name and z_name in ("Commercial District", "Shopping District", "Downtown"):
            z_name = commercial_name
        elif is_school_scenario(scenario_key) and z_name in ("Recreational Mountain Park", "Recreational Park"):
            z_name = get_session_recreation_park_name(session_id, scenario_key)
        elif is_urban_anomalous_scenario(scenario_key):
            z_name = get_session_urban_zone_name(session_id, z.get("id", ""), z_name, scenario_key)

            

        primaries = z.get("primary_locations", [])

        gateway_p = "Central Plaza"
        gateway_s = "Central Concourse"

        if primaries:

            foyer = next((p for p in primaries if "gate" in p.get("name", "").lower() or "entrance" in p.get("name", "").lower() or "foyer" in p.get("name", "").lower()), None)
            chosen_p = foyer if foyer else primaries[0]
            gateway_p = chosen_p.get("name") or "Central Plaza"
            subs_list = chosen_p.get("sub_locations", [])
            if subs_list:
                ent_sub = next((s for s in subs_list if s.get("is_entrance") or "gate" in s.get("name", "").lower() or "entrance" in s.get("name", "").lower() or "foyer" in s.get("name", "").lower()), subs_list[0])
                if ent_sub and ent_sub.get("name"):
                    gateway_s = ent_sub.get("name")
                else:
                    gateway_s = resolve_default_sublocation(gateway_p, z_name, session_id=session_id, scenario_key=scenario_key)
            else:
                gateway_s = resolve_default_sublocation(gateway_p, z_name, session_id=session_id, scenario_key=scenario_key)

        if gateway_p in ("Homeroom Classroom", "loc_homeroom"):

            gateway_p = get_session_classroom_name(session_id, scenario_key)
        if gateway_s in ("Homeroom Classroom", "loc_homeroom"):
            gateway_s = get_session_classroom_name(session_id, scenario_key)

        

        if z_name:
            zones[z_name.strip().lower()] = (z_name, gateway_p, gateway_s)
            short = get_clean_zone_short_name(z_name).lower()
            if short and short != z_name.strip().lower():
                zones[short] = (z_name, gateway_p, gateway_s)
            if orig_z_name and orig_z_name.strip().lower() not in zones:
                zones[orig_z_name.strip().lower()] = (z_name, gateway_p, gateway_s)

            if is_school_scenario(scenario_key) and (any(k in z_name.lower() for k in ("high school", "academy", "university")) or (school_name and z_name.lower() == school_name.lower())):
                for alias in ("school", "the school", "campus", "the campus", "academy", "the academy", "high school"):
                    if alias not in zones:
                        zones[alias] = (z_name, gateway_p, gateway_s)

            if is_school_scenario(scenario_key) and (any(k in z_name.lower() for k in ("residential", "quarter", "neighborhood")) or (residential_name and z_name.lower() == residential_name.lower())):
                for alias in ("residential", "the residential area", "residential area", "residential neighborhood", "residential quarter", "neighborhood"):
                    if alias not in zones:
                        zones[alias] = (z_name, gateway_p, gateway_s)
                from content.namegen import generate_residential_neighborhood_name
                for h in range(15):
                    gen_res = generate_residential_neighborhood_name(scenario_key, hash_val=h).strip().lower()
                    if gen_res not in zones:
                        zones[gen_res] = (z_name, gateway_p, gateway_s)

    # Also incorporate registered zones from SQLite session_locations
    if session_id:
        try:
            wnodes_z = db.get_session_world_nodes(session_id) or []
            non_zone_w_names = {
                str(wn.get("name") or "").strip().lower()
                for wn in wnodes_z
                if isinstance(wn, dict)
                and str(wn.get("node_type") or "").upper() in ("FACILITY", "ROOM")
                and wn.get("name")
            }
            existing = db.get_session_locations(session_id)
            for r in existing:
                z = r.get("zone_name", "").strip()
                p = r.get("primary_name", "").strip()
                s = r.get("sub_name", "").strip()
                if z:
                    z_low = z.lower()
                    if z_low in non_zone_w_names:
                        continue
                    if any(k in z_low for k in ("board", "desk", "table", "chair", "bed", "closet", "shelf", "counter")):
                        continue
                    if z_low not in zones:
                        eff_p = p if p and p.lower() != "main area" else "Central Plaza"
                        eff_s = s if s and s.lower() != "main area" else resolve_default_sublocation(eff_p, z, session_id=session_id, scenario_key=scenario_key)
                        zones[z_low] = (z, eff_p, eff_s)
                        short = get_clean_zone_short_name(z).lower()
                        if short and short not in zones:
                            zones[short] = (z, eff_p, eff_s)
        except Exception:
            pass

    return zones

def _build_session_spatial_index(session_id: int = 0, scenario_key: str = "fantasy") -> tuple[dict, dict]:

    """

    Builds maps of lower_name -> (zone_name, primary_name) and lower_name -> (zone_name, primary_name, sub_name)

    from session_locations (ignoring corrupted entries) and seed data.

    """

    primaries = {}

    subs = {}



    school_name = get_session_school_name(session_id, scenario_key) if is_school_scenario(scenario_key) else ""

    residential_name = get_session_residential_neighborhood_name(session_id, scenario_key) if is_school_scenario(scenario_key) else ""

    commercial_name = get_session_commercial_district_name(session_id, scenario_key) if is_school_scenario(scenario_key) else ""



    # 1. From Seed Data

    scen_data = get_scenario_seed_data(scenario_key)
    seed_zones_list = list(scen_data.get("zones", []))
    for _r in scen_data.get("realms") or []:
        if _r.get("primary_locations"):
            seed_zones_list.append({
                "id": _r.get("id", ""),
                "name": resolve_session_location_tokens(session_id, str(_r.get("name") or ""), scenario_key, ""),
                "primary_locations": _r.get("primary_locations") or [],
            })
        if _r.get("sub_locations"):
            _r_nm = resolve_session_location_tokens(session_id, str(_r.get("name") or ""), scenario_key, "")
            seed_zones_list.append({
                "id": _r.get("id", ""),
                "name": _r_nm,
                "primary_locations": [{"id": _r.get("id", ""), "name": _r_nm, "sub_locations": _r.get("sub_locations") or []}],
            })

    for z in seed_zones_list:

        z_name = z.get("name", "")

        if school_name and z_name in ("Main Academy Campus", "Main Academy Building"):

            z_name = school_name

        elif residential_name and z_name in ("Residential Neighborhood", "Residential Area"):

            z_name = residential_name

        elif commercial_name and z_name in ("Commercial District", "Shopping District", "Downtown"):
            z_name = commercial_name
        elif is_school_scenario(scenario_key) and z_name in ("Recreational Mountain Park", "Recreational Park"):
            z_name = get_session_recreation_park_name(session_id, scenario_key)
        elif is_urban_anomalous_scenario(scenario_key):
            z_name = get_session_urban_zone_name(session_id, z.get("id", ""), z_name, scenario_key)



        for p in z.get("primary_locations", []):
            raw_p_name = p.get("name", "")
            p_name = raw_p_name
            p_id = p.get("id", "")
            if is_school_scenario(scenario_key):
                if p_id == "bld_school_athletics" or p_name == "School Athletics Complex":
                    p_name = get_session_athletics_complex_name(session_id, scenario_key)
                elif p_id == "bld_school_commons" or p_name == "Campus Promenade & Student Commons":
                    p_name = get_session_student_commons_name(session_id, scenario_key)
                elif p_id == "bld_school_arts" or p_name == "Creative Arts & Student Union Wing":
                    p_name = get_session_cultural_arts_name(session_id, scenario_key)
                elif p_id == "bld_abandoned_school" or p_name == "Old Abandoned East Wing":
                    p_name = get_session_abandoned_campus_name(session_id, scenario_key)
            if p_id == "loc_agency_hq" or "{session_agency_hq}" in p_name:
                p_name = get_session_agency_hq_name(session_id, scenario_key)
            elif p_id == "fac_agency_residence" or p_name == "Public Agency Residential Hall" or "{session_agency_residence}" in p_name:
                p_name = get_session_agency_residence_name(session_id, scenario_key)
            elif raw_p_name and is_urban_anomalous_scenario(scenario_key):
                p_name = get_session_urban_facility_name(session_id, z.get("id", ""), p_id, raw_p_name, scenario_key)
            if p_name:
                primaries[p_name.strip().lower()] = (z_name, p_name)
                if raw_p_name and raw_p_name.strip().lower() not in primaries and "{" not in raw_p_name:
                    primaries[raw_p_name.strip().lower()] = (z_name, p_name)
                for s in p.get("sub_locations", []):
                    raw_s_name = s.get("name", "")
                    s_name = raw_s_name
                    s_id = s.get("id", "")
                    if is_school_scenario(scenario_key) and (s_id == "loc_homeroom" or s_name == "Homeroom Classroom"):
                        s_name = get_session_classroom_name(session_id, scenario_key)
                    elif is_urban_anomalous_scenario(scenario_key) and s_id.startswith("loc_"):
                        s_name = get_session_urban_facility_name(session_id, z.get("id", ""), s_id, raw_s_name, scenario_key)
                    if s_name:
                        subs[s_name.strip().lower()] = (z_name, p_name, s_name)
                        if raw_s_name and raw_s_name.strip().lower() not in subs:
                            subs[raw_s_name.strip().lower()] = (z_name, p_name, s_name)



    zones_index = _build_session_zone_index(session_id, scenario_key)

    # 2. From SQLite session_locations

    if session_id:

        try:

            existing = db.get_session_locations(session_id)

            for r in existing:

                z_name = r.get("zone_name", "")

                p_name = r.get("primary_name", "")

                s_name = r.get("sub_name", "")

                s_lower = s_name.strip().lower()

                # Skip known corrupted school entries

                if z_name in ("Westlake Academy", "Main Academy Building", "Main Academy Campus") and p_name.strip().lower() in ("bedroom", "maya's room", "living room", "kitchen", "front porch", "your bedroom", "bathroom"):

                    continue

                # Skip known corrupted residential entries (school facilities under residential or commercial zone)
                if (
                    ("residential" in z_name.lower() or "commercial" in z_name.lower())
                    and any(k in p_name.lower() for k in ("classroom", "homeroom", "science lab", "library", "staff room", "student council", "gymnasium", "glasshouse", "greenhouse", "botanical", "promenade", "commons"))
                ) or (
                    any(zk in z_name.lower() for zk in ("residential", "commercial", "downtown", "city center"))
                    and any(k in p_name.lower() for k in ("student council", "homeroom", "classroom"))
                ):
                    continue

                # Skip incongruous containers or tier demotions in dynamic entries
                if r.get("is_dynamic"):
                    if p_name.strip().lower() in primaries:
                        continue
                    if p_name.strip().lower() in subs:
                        continue
                    if s_lower in zones_index or s_lower in primaries:
                        continue
                    if is_incongruous_container(p_name, s_name, session_id=0, scenario_key=scenario_key):
                        continue



                if z_name and p_name:

                    primaries[p_name.strip().lower()] = (z_name, p_name)

                    if s_name and s_lower != "main area":

                        subs[s_lower] = (z_name, p_name, s_name)

        except Exception:

            pass

    # 3. Incorporate authoritative world_nodes (e.g., procedural transit hubs, annexes, dynamic realms)
    if session_id:
        try:
            wnodes = db.get_session_world_nodes(session_id) or []
            if wnodes:
                from .realms import get_node_hierarchy_roles_in_memory
                wmap = {str(n["node_id"]): n for n in wnodes if isinstance(n, dict) and n.get("node_id")}
                for wn in wnodes:
                    if not isinstance(wn, dict) or not wn.get("node_id"):
                        continue
                    ntype = str(wn.get("node_type") or "").upper()
                    wname = str(wn.get("name") or "").strip()
                    wlow = wname.lower()
                    if not wname or wlow == "main area":
                        continue
                    roles = get_node_hierarchy_roles_in_memory(str(wn["node_id"]), wmap)
                    z_node = roles.get("zone") or roles.get("realm")
                    f_node = roles.get("facility") or roles.get("realm")
                    if ntype == "FACILITY" and z_node and z_node.get("name"):
                        primaries.setdefault(wlow, (str(z_node["name"]).strip(), wname))
                    elif ntype == "ROOM" and z_node and z_node.get("name") and f_node and f_node.get("name"):
                        subs.setdefault(wlow, (str(z_node["name"]).strip(), str(f_node["name"]).strip(), wname))
        except Exception:
            pass

    return primaries, subs

def _resolve_reverse_hierarchy(parts: list[str], scenario_key: str = "fantasy", session_id: int = 0, char_name: str = "") -> Optional[Tuple[str, str, str]]:

    if not parts:

        return None



    school_name = get_session_school_name(session_id, scenario_key) if is_school_scenario(scenario_key) else "Westlake Academy"

    residential_name = get_session_residential_neighborhood_name(session_id, scenario_key) if is_school_scenario(scenario_key) else "Sakura Hill Residential Town"

    commercial_name = get_session_commercial_district_name(session_id, scenario_key) if is_school_scenario(scenario_key) else "Chuo Commercial Shopping Arcade"

    player_house = get_session_player_house_name(session_id, char_name, scenario_key)



    DOMESTIC_ROOMS = {

        "bedroom", "your bedroom", "my bedroom", "player bedroom", "player's bedroom",

        "maya's room", "maya's bedroom", "sofia's bedroom",

        "living room", "kitchen", "front porch", "bathroom"

    }



    primaries, subs = _build_session_spatial_index(session_id, scenario_key)



    # Case 1: 1-part string (e.g. "Bedroom", "Maya's Room", "Student Council Office")

    if len(parts) == 1:

        raw_token = parts[0].strip()

        raw_low = raw_token.lower()



        # Check domestic rooms first - they belong strictly to residential zone

        if raw_low in DOMESTIC_ROOMS or any(raw_low == k or raw_low.endswith(" " + k) for k in DOMESTIC_ROOMS):

            if "maya" in raw_low:

                return (residential_name, "Anderson Residence", "Maya's Room")

            if "sofia" in raw_low:

                return (residential_name, "Anderson Residence", "Sofia's Bedroom")

            sub_lbl = "Your Bedroom" if "bedroom" in raw_low else raw_token.title()

            return (residential_name, player_house, sub_lbl)



        # Check if it matches a known Primary Place (e.g. "Student Council Office")

        if raw_low in primaries:

            z_found, p_found = primaries[raw_low]

            return (z_found, p_found, resolve_default_sublocation(p_found, z_found, session_id=session_id, scenario_key=scenario_key, char_name=char_name))



        # Check if it matches a known Sub-location

        if raw_low in subs:

            z_found, p_found, s_found = subs[raw_low]

            return (z_found, p_found, s_found)



        return None



    # Case 2: 2-part string (e.g. "Artemiusz's House ➔ Bedroom", "Student Council Office ➔ Meeting Table")

    if len(parts) == 2:

        p0 = parts[0].strip()

        p1 = parts[1].strip()

        p0_low = p0.lower()

        p1_low = p1.lower()



        # Check if domestic room in Part 1

        if p1_low in DOMESTIC_ROOMS:

            if "anderson" in p0_low or "maya" in p0_low:

                return (residential_name, "Anderson Residence", "Maya's Room" if "maya" in p1_low else p1)

            return (residential_name, player_house, "Your Bedroom" if "bedroom" in p1_low else p1)



        zones_index = _build_session_zone_index(session_id, scenario_key)

        

        # Tier 1 Zone Demotion Guard (e.g. Artem's House -> St. Michael Academy)

        if p1_low in zones_index:

            return zones_index[p1_low]

            

        # Tier 2 Primary Demotion Guard

        if p0_low in primaries and p1_low in primaries:

            z_p1, p_p1 = primaries[p1_low][0], primaries[p1_low][1]
            return (z_p1, p_p1, resolve_default_sublocation(p_p1, z_p1, session_id=session_id, scenario_key=scenario_key, char_name=char_name))



        # If Part 0 is actually a Primary Location (not a Zone):

        # e.g. "Student Council Office ➔ Meeting Table" or "Artemiusz's House ➔ Living Room"

        if p0_low in primaries:

            z_found, p_found = primaries[p0_low]

            return (z_found, p_found, p1 if p1.strip().lower() != "main area" else resolve_default_sublocation(p_found, z_found, session_id=session_id, scenario_key=scenario_key, char_name=char_name))



        # If Part 1 is a known Primary Place inside Zone Part 0:
        # e.g. "Westlake Academy ➔ Student Council Office" or "Wakaba Residential Town ➔ Class 2-2"
        if is_school_scenario(scenario_key):
            p1_is_academic_room = any(k in p1_low for k in ("homeroom", "classroom", "class "))
            if p1_low in primaries or p1_is_academic_room:
                if p1_low in primaries:
                    z_found, p_found = primaries[p1_low]
                else:
                    z_found, p_found = school_name, p1

                from .constants import CAMPUS_FACILITY_KEYWORDS, RESIDENTIAL_PLACE_KEYWORDS, COMMERCIAL_PLACE_KEYWORDS

                p1_is_campus = any(k in p1_low for k in CAMPUS_FACILITY_KEYWORDS) or p1_is_academic_room
                p1_is_residence = (
                    any(k in p1_low for k in RESIDENTIAL_PLACE_KEYWORDS) or
                    bool(re.search(r"\bhome\b", p1_low)) or
                    any(k in z_found.lower() for k in ("residential", "suburban", "quarter", "neighborhood", "heights"))
                )
                p1_is_commercial = (
                    any(k in p1_low for k in COMMERCIAL_PLACE_KEYWORDS) or
                    any(k in z_found.lower() for k in ("commercial", "shopping", "arcade", "market", "promenade", "strip", "avenue"))
                )

                p0_is_school = any(k in p0_low for k in ("academy", "school", "campus", "high school", "university", "institute", "college")) or p0_low == school_name.lower()
                p0_is_non_campus = (
                    (residential_name and residential_name.lower() in p0_low) or
                    (commercial_name and commercial_name.lower() in p0_low) or
                    any(k in p0_low for k in ("residential", "commercial", "town", "quarter", "neighborhood", "suburban", "campsite", "forest", "harbor", "bay", "arcade", "shopping"))
                )

                if p1_is_campus:
                    chosen_z = z_found if p0_is_non_campus else (p0 if p0 else z_found)
                elif p1_is_residence:
                    if p0_is_school or (commercial_name and commercial_name.lower() in p0_low) or any(k in p0_low for k in ("commercial", "shopping", "arcade", "market")):
                        chosen_z = residential_name if residential_name else z_found
                    else:
                        chosen_z = p0 if p0 else (residential_name or z_found)
                elif p1_is_commercial:
                    if p0_is_school or (residential_name and residential_name.lower() in p0_low) or any(k in p0_low for k in ("residential", "suburban", "town", "neighborhood")):
                        chosen_z = commercial_name if commercial_name else z_found
                    else:
                        chosen_z = p0 if p0 else (commercial_name or z_found)
                else:
                    chosen_z = p0 if p0 else z_found

                return (chosen_z, p_found, resolve_default_sublocation(p_found, chosen_z, session_id=session_id, scenario_key=scenario_key, char_name=char_name))
        else:
            if p1_low in primaries:
                z_found, p_found = primaries[p1_low]
                chosen_z = p0 if p0 else z_found
                return (chosen_z, p_found, resolve_default_sublocation(p_found, chosen_z, session_id=session_id, scenario_key=scenario_key, char_name=char_name))

        # If Part 1 is in subs:
        if p1_low in subs:
            z_found, p_found, s_found = subs[p1_low]
            if is_school_scenario(scenario_key):
                p0_is_non_campus = (
                    (residential_name and residential_name.lower() in p0_low) or
                    (commercial_name and commercial_name.lower() in p0_low) or
                    any(k in p0_low for k in ("residential", "commercial", "town", "quarter", "neighborhood", "suburban", "campsite", "forest", "harbor", "bay", "arcade", "shopping"))
                )
                chosen_z = z_found if (p0_is_non_campus or p0_low == p_found.lower()) else (p0 if p0 else z_found)
            else:
                chosen_z = p0 if p0 else z_found
            return (chosen_z, p_found, s_found)

        return None

    # Case 3: 3-part or more string (e.g. "Westlake Academy ➔ Academic Wing ➔ Class 2-2")
    if len(parts) >= 3:
        p0 = parts[0].strip()
        p1 = parts[1].strip()
        p2 = parts[-1].strip()
        p0_low = p0.lower()
        p1_low = p1.lower()
        p2_low = p2.lower()

        zones_index = _build_session_zone_index(session_id, scenario_key)
        
        # 4+ Part String Normalization and Tier Demotion Guards
        if p1_low in zones_index:
            return zones_index[p1_low]
        if p2_low in zones_index:
            z_name = zones_index[p2_low][0]
            if p1_low in primaries:
                p_val = primaries[p1_low][1]
                s_val = p0 if (p0 and p0.lower() != "main area") else resolve_default_sublocation(p_val, z_name, session_id=session_id, scenario_key=scenario_key, char_name=char_name)
                return (z_name, p_val, s_val)
            elif p0_low in primaries:
                p_val = primaries[p0_low][1]
                s_val = p1 if (p1 and p1.lower() != "main area") else resolve_default_sublocation(p_val, z_name, session_id=session_id, scenario_key=scenario_key, char_name=char_name)
                return (z_name, p_val, s_val)
            return zones_index[p2_low]
        if p0_low not in zones_index and p1_low in primaries and p2_low in primaries:
            z_p2, p_p2 = primaries[p2_low][0], primaries[p2_low][1]
            return (z_p2, p_p2, resolve_default_sublocation(p_p2, z_p2, session_id=session_id, scenario_key=scenario_key, char_name=char_name))

        # Direct Zone + Canonical Primary match: if Part 0 is a known Zone and Part 1 is a known Primary in Part 0
        if p0_low in zones_index and p1_low in primaries:
            z_canonical, p_canonical = primaries[p1_low]
            if z_canonical.strip().lower() == p0_low or p0_low in z_canonical.strip().lower() or z_canonical.strip().lower() in p0_low:
                default_s = resolve_default_sublocation(p_canonical, p0, session_id=session_id, scenario_key=scenario_key, char_name=char_name)
                s_clean = p2 if (p2_low in subs and p2_low != "main area") else (default_s if (p2_low == "main area" or any(w in p2_low for w in ("wing", "administration", "faculty", "science", "academic", "media center"))) else p2)
                return (p0, p_canonical, s_clean)

        # Check if Part 0 is actually a Primary Residence / Establishment (e.g. "Anderson Residence ➔ Maya's Room ➔ Main Area" or "Artemiusz's House ➔ Bedroom ➔ Desk")
        if (p0_low in primaries and "residence" in p0_low) or (
            any(k in p0_low for k in ("residence", "house", "apartment"))
            and not any(k in p0_low for k in ("town", "district", "neighborhood", "campus", "school", "grounds", "park", "pier", "bay", "strip", "promenade", "quarter"))
        ):
            z_found = primaries.get(p0_low, (residential_name, p0))[0] if p0_low in primaries else residential_name
            p_found = primaries.get(p0_low, (residential_name, p0))[1] if p0_low in primaries else p0
            sub_lbl = p1 if p2_low in ("main area", "") else (p2 if p1_low in ("main area", "") else p1)
            if not sub_lbl or sub_lbl.strip().lower() == "main area":
                sub_lbl = resolve_default_sublocation(p_found, z_found, session_id=session_id, scenario_key=scenario_key, char_name=char_name)
            return (z_found, p_found, sub_lbl)

        # Domestic room check for 3-part string (e.g. "Westlake Academy -> Artemiusz's House -> Bedroom")
        if p2_low in DOMESTIC_ROOMS and p0_low in (school_name.lower(), "westlake academy", "main academy campus"):
            return (residential_name, player_house, "Your Bedroom" if "bedroom" in p2_low else p2)

        # If Part 1 is a known Primary Place (or academic room) inside Zone Part 0:
        if is_school_scenario(scenario_key):
            from .constants import CAMPUS_FACILITY_KEYWORDS, RESIDENTIAL_PLACE_KEYWORDS, COMMERCIAL_PLACE_KEYWORDS
            p1_is_academic_room = (
                any(k in p1_low for k in ("homeroom", "classroom", "class "))
                or any(k in p1_low for k in CAMPUS_FACILITY_KEYWORDS)
                or (p1_low in subs and any(sk in subs[p1_low][0].lower() for sk in ("academy", "school", "campus")))
            )
            if p1_low in primaries or p1_is_academic_room:
                if p1_low in primaries:
                    z_found, p_found = primaries[p1_low]
                elif p1_low in subs:
                    z_found, p_found = subs[p1_low][0], subs[p1_low][2]
                else:
                    z_found, p_found = school_name, p1

                default_s = resolve_default_sublocation(p_found, z_found, session_id=session_id, scenario_key=scenario_key, char_name=char_name)
                s_clean = p2 if (p2_low in subs and p2_low != "main area") else (default_s if (p2_low == "main area" or any(w in p2_low for w in ("wing", "administration", "faculty", "science", "academic", "media center"))) else p2)

                p1_is_campus = any(k in p1_low for k in CAMPUS_FACILITY_KEYWORDS) or p1_is_academic_room or (
                    any(k in z_found.lower() for k in ("academy", "school", "campus", "athletics", "commons", "student commons"))
                    and not any(ck in z_found.lower() for ck in ("commercial", "shopping", "arcade", "market", "residential", "suburban", "town", "quarter", "neighborhood"))
                )
                p1_is_residence = not p1_is_campus and not any(k in p1_low for k in ("glasshouse", "greenhouse", "botanical", "promenade", "commons", "plaza")) and (
                    any(re.search(r'\b' + re.escape(k) + r'\b', p1_low) for k in RESIDENTIAL_PLACE_KEYWORDS) or
                    bool(re.search(r"\bhome\b", p1_low)) or
                    any(k in z_found.lower() for k in ("residential", "suburban", "quarter", "neighborhood", "heights"))
                )
                p1_is_commercial = not p1_is_campus and not any(k in p1_low for k in ("glasshouse", "greenhouse", "botanical")) and (
                    any(re.search(r'\b' + re.escape(k) + r'\b', p1_low) for k in COMMERCIAL_PLACE_KEYWORDS) or
                    any(k in z_found.lower() for k in ("commercial", "shopping", "arcade", "market", "promenade", "strip", "avenue"))
                )

                p0_is_school = any(k in p0_low for k in ("academy", "school", "campus", "high school", "university", "institute", "college")) or p0_low == school_name.lower()
                p0_is_non_campus = (
                    (residential_name and residential_name.lower() in p0_low) or
                    (commercial_name and commercial_name.lower() in p0_low) or
                    any(k in p0_low for k in ("residential", "commercial", "town", "quarter", "neighborhood", "suburban", "campsite", "forest", "harbor", "bay", "arcade", "shopping"))
                )

                if p1_is_campus:
                    chosen_z = z_found if p0_is_non_campus else (p0 if p0 else z_found)
                elif p1_is_residence:
                    if p0_is_school or (commercial_name and commercial_name.lower() in p0_low) or any(k in p0_low for k in ("commercial", "shopping", "arcade", "market")):
                        chosen_z = residential_name if residential_name else z_found
                    else:
                        chosen_z = p0 if p0 else (residential_name or z_found)
                elif p1_is_commercial:
                    if p0_is_school or (residential_name and residential_name.lower() in p0_low) or any(k in p0_low for k in ("residential", "suburban", "town", "neighborhood")):
                        chosen_z = commercial_name if commercial_name else z_found
                    else:
                        chosen_z = p0 if p0 else (commercial_name or z_found)
                else:
                    chosen_z = p0 if p0 else z_found

                return (chosen_z, p_found, s_clean)
        else:
            matched_p1 = None
            if p1_low in primaries:
                matched_p1 = primaries[p1_low]
            else:
                for pk, (pz, pp) in primaries.items():
                    if len(pk) > 8 and (pk in p1_low or p1_low in pk or (pp and len(pp) > 8 and pp.lower() in p1_low)):
                        matched_p1 = (pz, pp)
                        break
            if matched_p1:
                z_found, p_found = matched_p1
                chosen_z = p0 if p0 else z_found
                s_clean = p2 if (p2 and p2.strip().lower() != "main area") else resolve_default_sublocation(p_found, chosen_z, session_id=session_id, scenario_key=scenario_key, char_name=char_name)
                return (chosen_z, p_found, s_clean)

        # Inversion check: if Part 2 is a known Primary Place (or matches a canonical primary place), but Part 1 is an intermediate wing/container:
        # (e.g. "Westlake Academy ➔ Administration Wing ➔ Student Council Office")
        if p2_low not in ("main area", "", "none") and not p2_low.endswith("desk"):
            is_intermediate_wing = any(w in p1_low for w in ("wing", "media center", "administration", "faculty", "academic"))
            if is_intermediate_wing and p2_low in subs:
                z_sub, p_sub, s_sub = subs[p2_low]
                return (z_sub, p_sub, s_sub)

            matched_primary = None
            if p2_low in primaries:
                matched_primary = primaries[p2_low]
            else:
                tokens2 = set(p2_low.replace("&", " ").replace("'", "").split())
                for pk, (pz, pp) in primaries.items():
                    if pk in ("main area", "hallways"):
                        continue
                    if pk in p2_low or p2_low in pk:
                        matched_primary = (pz, pp)
                        break
                    pk_tokens = set(pk.replace("&", " ").replace("'", "").split())
                    overlap = tokens2 & pk_tokens
                    if overlap - {"main", "area", "desk", "room", "hall", "spot", "office", "lab", "the", "and", "center", "entrance", "foyer", "residential", "street", "platform", "station", "hub", "annex", (char_name.lower() if char_name else "")}:
                        matched_primary = (pz, pp)
                        break

            if matched_primary and (p1_low not in primaries or is_intermediate_wing):
                z_found, p_found = matched_primary
                sub_lbl = p1 if (not is_intermediate_wing and p1.strip().lower() != "main area") else resolve_default_sublocation(p_found, z_found, session_id=session_id, scenario_key=scenario_key, char_name=char_name)
                if is_school_scenario(scenario_key):
                    from .constants import CAMPUS_FACILITY_KEYWORDS, RESIDENTIAL_PLACE_KEYWORDS, COMMERCIAL_PLACE_KEYWORDS
                    p_found_low = p_found.lower()
                    p_is_campus = any(k in p_found_low for k in CAMPUS_FACILITY_KEYWORDS) or any(k in p_found_low for k in ("homeroom", "classroom", "class "))
                    p_is_residence = (
                        any(k in p_found_low for k in RESIDENTIAL_PLACE_KEYWORDS) or
                        bool(re.search(r"\bhome\b", p_found_low)) or
                        any(k in z_found.lower() for k in ("residential", "suburban", "quarter", "neighborhood", "heights"))
                    )
                    p_is_commercial = (
                        any(k in p_found_low for k in COMMERCIAL_PLACE_KEYWORDS) or
                        any(k in z_found.lower() for k in ("commercial", "shopping", "arcade", "market", "promenade", "strip", "avenue"))
                    )

                    p0_is_school = any(k in p0_low for k in ("academy", "school", "campus", "high school", "university", "institute", "college")) or p0_low == school_name.lower()
                    p0_is_non_campus = (
                        (residential_name and residential_name.lower() in p0_low) or
                        (commercial_name and commercial_name.lower() in p0_low) or
                        any(k in p0_low for k in ("residential", "commercial", "town", "quarter", "neighborhood", "suburban", "campsite", "forest", "harbor", "bay", "arcade", "shopping"))
                    )

                    if p_is_campus:
                        chosen_z = z_found if p0_is_non_campus else (p0 if p0 else z_found)
                    elif p_is_residence:
                        if p0_is_school or (commercial_name and commercial_name.lower() in p0_low) or any(k in p0_low for k in ("commercial", "shopping", "arcade", "market")):
                            chosen_z = residential_name if residential_name else z_found
                        else:
                            chosen_z = p0 if p0 else (residential_name or z_found)
                    elif p_is_commercial:
                        if p0_is_school or (residential_name and residential_name.lower() in p0_low) or any(k in p0_low for k in ("residential", "suburban", "town", "neighborhood")):
                            chosen_z = commercial_name if commercial_name else z_found
                        else:
                            chosen_z = p0 if p0 else (commercial_name or z_found)
                    else:
                        chosen_z = p0 if p0 else z_found
                else:
                    chosen_z = p0 if p0 else z_found

                return (chosen_z, p_found, sub_lbl)

            if is_intermediate_wing and p0_low in (school_name.lower(), "westlake academy", "main academy campus"):
                return (p0, p2, resolve_default_sublocation(p2, p0, session_id=session_id, scenario_key=scenario_key, char_name=char_name))

def parse_structured_location_dict(data: dict, session_id: int = 0, scenario_key: str = "fantasy", char_name: str = "") -> Optional[Tuple[str, str, str]]:
    """Extracts (zone, primary, sub) from a structured dictionary or LLM tiered location json."""
    if not isinstance(data, dict):
        return None

    def _unwrap_val(v):
        if isinstance(v, (list, tuple)) and v:
            return _unwrap_val(v[0])
        if isinstance(v, str):
            return v.strip()
        return str(v).strip() if v is not None else ""

    zone, primary, sub = "", "", ""
    for k, v in data.items():
        k_low = str(k).lower()
        if "tier1" in k_low or k_low in ("zone", "zone_name", "biome"):
            zone = _unwrap_val(v)
        elif "tier2" in k_low or k_low in ("primary", "primary_name", "place", "structure", "building"):
            primary = _unwrap_val(v)
        elif "tier3" in k_low or k_low in ("sub", "sub_name", "sub_location", "room", "area"):
            sub = _unwrap_val(v)

    if zone or primary:
        z_out = zone or "Unknown Zone"
        p_out = primary if (primary and primary.strip().lower() != "main area") else (z_out if z_out != "Unknown Zone" else "Central Hub")
        s_out = sub if (sub and sub.strip().lower() != "main area") else resolve_default_sublocation(p_out, z_out, session_id=session_id, scenario_key=scenario_key, char_name=char_name)
        return (z_out, p_out, s_out)
    return None

def parse_location_chain(raw_location: Any) -> list[str]:
    """Parses a tiered location string or structured dict into all ordered segments."""
    if raw_location is None:
        return []
    if isinstance(raw_location, Mapping):
        chain: list[str] = []
        for keys in (
            ("zone", "zone_name", "tier1", "biome"),
            ("primary", "primary_name", "tier2", "place", "structure", "building"),
        ):
            for k in keys:
                val = raw_location.get(k)
                if isinstance(val, (list, tuple)) and val:
                    val = val[0]
                text = str(val or "").strip()
                if text:
                    chain.append(text)
                    break
        raw_rc = raw_location.get("room_chain")
        if isinstance(raw_rc, (list, tuple)) and raw_rc:
            for item in raw_rc:
                text = str(item.get("name") if isinstance(item, Mapping) else (item or "")).strip()
                if text:
                    chain.append(text)
            return chain
        for key in ("unit", "unit_name", "wing", "wing_name"):
            text = str(raw_location.get(key) or "").strip()
            if text:
                chain.append(text)
                break
        for key in ("sub", "sub_name", "sub_location", "tier3", "room", "area"):
            val = raw_location.get(key)
            if isinstance(val, (list, tuple)) and val:
                val = val[0]
            text = str(val or "").strip()
            if text:
                chain.append(text)
                break
        return chain

    raw_str = str(raw_location).strip()
    if not raw_str:
        return []
    if raw_str.startswith("{"):
        try:
            parsed = json.loads(raw_str)
            if isinstance(parsed, Mapping):
                return parse_location_chain(parsed)
        except Exception:
            pass
    return [p.strip() for p in re.split(r"\s*(?:➔|->|✖|>|\|)\s*", raw_str) if p and p.strip()]


def parse_tiered_location(raw_location: Any, scenario_key: str = "fantasy", session_id: int = 0, char_name: str = "") -> Tuple[str, str, str]:
    """
    Parses a location string into (Zone, Primary Place, Sub-Location).
    Accepts formats separated by '➔', '>', '->', or '|', or structured JSON/dicts.
    """
    if isinstance(raw_location, dict):
        struct = parse_structured_location_dict(raw_location, session_id=session_id, scenario_key=scenario_key, char_name=char_name)
        if struct:
            return struct

    raw_str = str(raw_location or "").strip()
    if raw_str.startswith("{") and ("tier" in raw_str.lower() or "zone" in raw_str.lower()):
        try:
            d = json.loads(raw_str)
            if isinstance(d, dict):
                struct = parse_structured_location_dict(d, session_id=session_id, scenario_key=scenario_key, char_name=char_name)
                if struct:
                    return struct
        except Exception:
            pass

    school_name = (
        get_session_school_name(session_id, scenario_key)
        if (
            is_school_scenario(scenario_key)
            or "anomalous_high_school" in str(scenario_key or "").lower()
            or "student council" in str(raw_location or "").lower()
            or "Main Academy Building" in str(raw_location or "")
        )
        else None
    )
    classroom_name = get_session_classroom_name(session_id, scenario_key) if (is_school_scenario(scenario_key) or "Homeroom" in str(raw_location or "")) else None
    player_desk = get_session_player_desk_name(session_id, char_name)
    player_house = get_session_player_house_name(session_id, char_name, scenario_key)
    park_name = get_session_park_name(session_id, scenario_key)

    commercial_name = get_session_commercial_district_name(session_id, scenario_key) if is_school_scenario(scenario_key) else None
    residential_name = get_session_residential_neighborhood_name(session_id, scenario_key) if is_school_scenario(scenario_key) else None

    if not raw_location or not str(raw_location).strip():
        return get_default_tiered_location(scenario_key, session_id=session_id, char_name=char_name)

    delimiters = ["➔", "->", ">", "|"]
    parts = [raw_str]

    for d in delimiters:

        if d in raw_location:

            parts = [p.strip() for p in raw_location.split(d) if p.strip()]

            break



    # Reverse spatial hierarchy resolution: check session_locations / seed data before blind fallback

    rev = _resolve_reverse_hierarchy(parts, scenario_key=scenario_key, session_id=session_id, char_name=char_name)

    if rev:

        z, p, s = rev

    elif len(parts) >= 3:

        z, p, s = parts[0], parts[1], parts[-1]
        if s.strip().lower() == "main area":
            s = resolve_default_sublocation(p, z, session_id=session_id, scenario_key=scenario_key, char_name=char_name)

    elif len(parts) == 2:

        # In a 2-part string (e.g., Zone ➔ Primary Location), part 0 is Zone, part 1 is Primary.

        z, p = parts[0], parts[1]
        s = resolve_default_sublocation(p, z, session_id=session_id, scenario_key=scenario_key, char_name=char_name)

    else:

        # 1 part provided: treat as Primary Location within scenario's default Zone

        z_default, _, _ = get_default_tiered_location(scenario_key, session_id=session_id, char_name=char_name)

        z, p = z_default, parts[0]
        s = resolve_default_sublocation(p, z, session_id=session_id, scenario_key=scenario_key, char_name=char_name)



    if school_name and (z == "Main Academy Building" or z == "Academy" or z == "School"):

        z = school_name

    elif commercial_name and (z == "Commercial District" or z.lower() == "commercial district"):

        z = commercial_name

    elif residential_name and (z == "Residential Neighborhood" or z.lower() == "residential neighborhood"):

        z = residential_name



    # RESIDENTIAL ZONE GUARD:

    # Character residences (e.g. "Anderson Residence", "Vance Residence", "Maya's House") are Tier 2 physical places,

    # NEVER Tier 1 zones. If an LLM put a residence in the Tier 1 position:

    if is_school_scenario(scenario_key) and residential_name:

        z_low = str(z or "").lower().strip()

        if z_low in ("anderson residence", (player_house or "").lower()) or (

            any(k in z_low for k in ("residence", "house", "apartment"))

            and not any(k in z_low for k in ("town", "district", "neighborhood", "campus", "school", "grounds", "park", "pier", "bay", "strip", "promenade", "quarter"))

        ):

            correct_primary = z

            correct_sub = p if p and p not in ("Main Area", "") else (s if s not in ("Main Area", "") else "Living Room")

            z = residential_name

            p = correct_primary

            s = correct_sub



    if classroom_name and (p == "Homeroom Classroom" or p == "Homeroom" or p == "loc_homeroom"):

        p = classroom_name

    if classroom_name and (s == "Homeroom Classroom" or s == "Homeroom" or s == "loc_homeroom"):

        s = classroom_name

    if is_school_scenario(scenario_key):

        from .constants import CAMPUS_FACILITY_KEYWORDS
        p_low = str(p or "").lower().strip()
        z_low = str(z or "").lower().strip()

        primaries_idx, _ = _build_session_spatial_index(session_id, scenario_key)

        is_campus_fac = (
            any(k in p_low for k in CAMPUS_FACILITY_KEYWORDS)
            or (p_low in primaries_idx and any(sk in primaries_idx[p_low][0].lower() for sk in ("academy", "school", "campus", "athletics", "commons", "arts", "abandoned"))
                and not any(ck in primaries_idx[p_low][0].lower() for ck in ("commercial", "shopping", "arcade", "market", "residential", "suburban", "town", "quarter", "neighborhood")))
            or (
                any(k in z_low for k in ("academy", "school", "campus", "athletics", "student commons"))
                and not any(ck in z_low for ck in ("commercial", "shopping", "arcade", "market", "residential", "suburban", "town", "quarter", "neighborhood"))
                and not any(re.search(r"\b" + re.escape(ck) + r"\b", p_low) for ck in ("café", "cafe", "arcade", "store", "diner", "bakery", "restaurant", "bookstore", "boba", "mall", "shopping", "boutique", "market", "game center", "residence", "house", "apartment", "cottage", "manor"))
            )
        )
        is_residence_place = not is_campus_fac and not any(k in p_low for k in ("glasshouse", "greenhouse", "botanical", "promenade", "commons", "plaza")) and (
            any(re.search(r"\b" + re.escape(k) + r"\b", p_low) for k in ("residence", "house", "apartment", "cottage", "manor", "villa")) or bool(re.search(r"\bhome\b", p_low))
        )
        is_commercial_place = not is_campus_fac and not any(k in p_low for k in ("glasshouse", "greenhouse", "botanical")) and any(
            re.search(r"\b" + re.escape(k) + r"\b", p_low) for k in ("café", "cafe", "arcade", "store", "diner", "bakery", "restaurant", "bookstore", "boba", "mall", "shopping", "boutique", "market", "game center")
        )

        if is_campus_fac:
            is_non_campus_zone = (
                (residential_name and residential_name.lower() in z_low) or
                (commercial_name and commercial_name.lower() in z_low) or
                any(k in z_low for k in ("residential", "commercial", "town", "quarter", "neighborhood", "campsite", "forest", "harbor", "bay"))
            )
            if is_non_campus_zone:
                if p_low in primaries_idx:
                    z = primaries_idx[p_low][0]
                elif school_name:
                    z = school_name
        elif is_residence_place:
            is_non_res_zone = (
                (school_name and school_name.lower() in z_low) or
                (commercial_name and commercial_name.lower() in z_low) or
                any(k in z_low for k in ("academy", "school", "campus", "high school", "athletics", "gymnasium", "commercial", "arcade", "shopping"))
            )
            if is_non_res_zone:
                if p_low in primaries_idx and any(k in primaries_idx[p_low][0].lower() for k in ("residential", "suburban", "quarter", "neighborhood")):
                    z = primaries_idx[p_low][0]
                elif residential_name:
                    z = residential_name
        elif is_commercial_place:
            is_non_comm_zone = (
                (school_name and school_name.lower() in z_low) or
                (residential_name and residential_name.lower() in z_low) or
                any(k in z_low for k in ("academy", "school", "campus", "high school", "athletics", "gymnasium", "residential", "town", "quarter", "neighborhood"))
            )
            if is_non_comm_zone:
                if p_low in primaries_idx and any(k in primaries_idx[p_low][0].lower() for k in ("commercial", "shopping", "arcade", "market")):
                    z = primaries_idx[p_low][0]
                elif commercial_name:
                    z = commercial_name

    if school_name and "student council" in str(p or "").lower():
        z_low_sc = str(z or "").lower()
        if any(zk in z_low_sc for zk in ("downtown", "city center", "commercial", "residential", "world region", "starting zone")):
            z = school_name

    if p in ("Player's House", "Player House", "loc_player_house", "My House", "Your House"):

        p = player_house

    if p in ("Neighborhood Park", "Local Park", "loc_local_park", "Park"):

        p = park_name

    is_in_homeroom = bool(classroom_name and p == classroom_name) or ("homeroom" in str(p or "").lower())

    if is_in_homeroom:

        if s in ("Player's Desk", "sub_player_desk", "Player Desk", "My Desk", "Your Desk") or (char_name and s.endswith("'s Desk") and s != player_desk and not any(role in s for role in ("Friend", "Teacher", "President", "Principal", "Librarian"))):

            s = player_desk

    elif s == player_desk or (char_name and s.lower() == f"{char_name.lower()}'s desk"):

        if "council" in str(p or "").lower():

            s = "President's Desk"

        else:

            s = resolve_default_sublocation(p, z, session_id=session_id, scenario_key=scenario_key, char_name=char_name)



    if session_id:

        try:

            kingdom_name = get_session_kingdom_name(session_id, scenario_key)

            if kingdom_name and z.strip().lower() == kingdom_name.strip().lower():

                if "fantasy" in scenario_key or "isekai" in scenario_key or "grimdark" in scenario_key:

                    z = f"Royal Capital of {kingdom_name}"

        except Exception:

            pass



    # Auto-qualify generic Guild Hall names in non-capital zones

    p_clean = p.strip()

    if p_clean in ("Adventurers' Guild Hall", "Adventurers' Guild", "Guild Hall", "Adventurer Guild Hall", "Adventurers Guild Hall"):

        z_low = str(z or "").lower()

        if not any(k in z_low for k in ("capital", "imperial", "solaria", "highspire", "lunaria", "aethelgard", "metropolis", "grand city")):

            p = get_regional_guild_name(z, scenario_key)



    # Detect and auto-correct accidental Tier 2 / Tier 3 inversions by the LLM

    if session_id and len(parts) >= 3:

        try:

            existing = db.get_session_locations(session_id)

            known_primaries_in_z = {

                r["primary_name"].strip().lower(): r["primary_name"]

                for r in existing

                if r.get("zone_name", "").strip().lower() == z.strip().lower() and r.get("primary_name")

            }

            p_lower = p.strip().lower()

            s_lower = s.strip().lower()

            if s_lower in known_primaries_in_z and p_lower not in known_primaries_in_z:

                # LLM placed the known Primary place in the Sub-location slot and a new landmark in the Primary slot.

                # Auto-correct to preserve Tier 2 Primary stability:

                canonical_p = known_primaries_in_z[s_lower]

                s = p

                p = canonical_p

        except Exception:

            pass



    # PHYSICAL CONTAINER COMPATIBILITY GUARD:

    if is_incongruous_container(p, s, session_id=session_id, scenario_key=scenario_key):

        z, p, s = auto_heal_incongruous_location(z, p, s, session_id=session_id, scenario_key=scenario_key)



    # POST-PARSE TIER 1 ZONE INVARIANT:

    # A Tier 1 Zone name can NEVER reside in Tier 2 (primary) or Tier 3 (sub).

    # If it does, promote it to Tier 1 and resolve gateway defaults.

    if session_id:

        try:

            _zi = _build_session_zone_index(session_id, scenario_key)

            p_low_inv = p.strip().lower()

            s_low_inv = s.strip().lower()

            if p_low_inv in _zi and p_low_inv != z.strip().lower():

                # Primary is a Zone — promote it

                z, p, s = _zi[p_low_inv]

            elif s_low_inv in _zi and s_low_inv != z.strip().lower():

                # Sub is a Zone — promote it

                z, p, s = _zi[s_low_inv]

        except Exception:

            pass



    return (z, p, s)

def format_tiered_location_string(zone: str, primary: str, sub: str) -> str:
    """Returns a clean 3-tiered location string."""
    z = str(zone or "").strip()
    p = str(primary or "").strip()
    s = str(sub or "").strip()
    if p.startswith("{"):
        _, p, _ = parse_tiered_location(p)
    if z.startswith("{"):
        z, _, _ = parse_tiered_location(z)
    return f"{z} ➔ {p} ➔ {s}"

def parse_zone_environment_data(atm_data: Any) -> dict:

    """

    Normalizes zone environmental data into a structured dict with:

    'theme', 'features', 'sensory'.

    Handles dicts, JSON strings, and legacy plain-text strings seamlessly.

    """

    if not atm_data:

        return {"theme": "", "features": "", "sensory": ""}



    if isinstance(atm_data, dict):

        return {

            "theme": str(atm_data.get("theme") or "").strip(),

            "features": str(atm_data.get("features") or "").strip(),

            "sensory": str(atm_data.get("sensory") or atm_data.get("atmosphere") or "").strip()

        }



    if isinstance(atm_data, str):

        atm_data = atm_data.strip()

        if atm_data.startswith("{"):


            try:

                parsed = json.loads(atm_data)

                if isinstance(parsed, dict):

                    return {

                        "theme": str(parsed.get("theme") or "").strip(),

                        "features": str(parsed.get("features") or "").strip(),

                        "sensory": str(parsed.get("sensory") or parsed.get("atmosphere") or "").strip()

                    }

            except Exception:

                pass

        return {"theme": "", "features": "", "sensory": atm_data}



    return {"theme": "", "features": "", "sensory": ""}

def infer_zone_theme_fallback(zone_name: str, scen_key: str = "fantasy") -> str:

    """Infers an evocative environment Type/theme for dynamically created or unseeded zones."""

    if not zone_name:

        return "Discovered Region"

    z_lower = zone_name.lower()

    if any(k in z_lower for k in ("expanse", "verdant", "meadow", "grassland", "pasture", "prairie", "plains", "farmland")):

        return "Sprawling Wild Greens & Fertile Plains"

    if any(k in z_lower for k in ("chasm", "abyss", "rift", "underworld", "underdark", "trench")):

        return "Bioluminescent Subterranean Abyssal Realm"

    if any(k in z_lower for k in ("volcanic", "ashland", "caldera", "foundry", "magma", "lava")):

        return "Molten Caldera & Black Ash Wasteland"

    if any(k in z_lower for k in ("tundra", "frozen", "ice", "frost", "snow", "glacial", "cryo")):

        return "Frigid Permafrost & Glacial Expanse"

    if any(k in z_lower for k in ("ancient", "primeval", "elderwood", "deep wood", "great canopy")):

        return "Primeval Enchanted Old-Growth Forest"

    if any(k in z_lower for k in ("wood", "forest", "canopy", "grove", "timber", "thicket", "copse", "wilds")):

        return "Dense Temperate Woodlands & Forester Trails"

    if any(k in z_lower for k in ("mountain", "range", "peak", "crag", "cliff", "highland", "ridge")):

        return "Towering Alpine Peaks & Treacherous Crags"

    if any(k in z_lower for k in ("desert", "dune", "sand", "oasis", "badland", "wastes")):

        return "Arid Sand Ocean & Sun-Scorched Dunes"

    if any(k in z_lower for k in ("swamp", "marsh", "bog", "fen", "mire", "bayou")):

        return "Murky Wetland Swamps & Blighted Marshes"

    if any(k in z_lower for k in ("dungeon", "catacomb", "crypt", "labyrinth", "ruin", "tomb", "shadowland")):

        return "Multi-Level Stone Labyrinth & Trap Chambers"

    if any(k in z_lower for k in ("harbor", "port", "dock", "seaside", "coast", "bay", "beach", "shore")):

        return "Salty Maritime Trading Port & Coastal Bay"

    if any(k in z_lower for k in ("capital", "city", "citadel", "palace", "metropolis", "district", "core", "downtown")):

        return "Fortified Stone Citadel & Bustling Streets"

    if any(k in z_lower for k in ("cave", "cavern", "grotto", "subterranean")):

        return "Natural Crystal Caverns & Subterranean Tunnels"

    if any(k in z_lower for k in ("academy", "school", "campus", "institute")):

        return "Modern Multi-Wing Academic Campus"

    if any(k in z_lower for k in ("airship", "zeppelin", "leviathan", "sovereign", "ironclad", "kraken")):

        return "Majestic Sky Vessel & Aether Flight Decks"

    

    scen = str(scen_key or "").lower()

    if "sci_fi" in scen or "space" in scen or "cyberpunk" in scen:

        return "Unmapped Sector & Outer Rim Outpost"

    if is_school_scenario(scen):

        return "Township District & Scenic Grounds"

    return "Uncharted Wilderness & Frontier Realm"


from .movement import auto_heal_incongruous_location, is_incongruous_container
from .seeding import get_default_tiered_location
from .attributes import get_regional_guild_name

default_tier3_sublocation = resolve_default_sublocation
parse_location_string_to_tiers = parse_tiered_location
