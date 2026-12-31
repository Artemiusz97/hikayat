from __future__ import annotations
"""
mechanics/world/locations/graph_seeder.py
Spatial Graph Seeder & Migration Pipeline:
Populates `world_nodes` and `world_edges` from scenario seeds and procedural session data,
and migrates existing sessions to the Relational Spatial Graph model.
"""
import json
import logging
import re
from typing import Any

import db
from .seeds import (
    get_scenario_seed_data,
    _slugify,
    get_facility_contextual_sublocations,
    is_entrance_sublocation,
    is_urban_anomalous_scenario,
    get_session_urban_zone_name,
    get_session_urban_facility_name,
    inject_anomalous_faction_hq_facilities,
)
from .seeding import (
    is_school_scenario,
    get_session_school_name,
    get_session_classroom_name,
    get_session_player_desk_name,
    get_session_player_house_name,
    get_session_park_name,
    get_session_cafe_name,
    get_session_arcade_name,
    get_session_commercial_district_name,
    get_session_residential_neighborhood_name,
    get_session_ripperdoc_name,
    get_session_kingdom_name,
    get_session_forest_name,
    get_session_ancient_forest_name,
    get_session_mountain_name,
    get_session_desert_name,
    get_session_swamp_name,
    get_session_plains_name,
    get_session_harbor_name,
    get_session_tundra_name,
    get_session_volcano_name,
    get_session_shadowlands_name,
    get_session_caves_name,
    get_session_chasm_name,
    get_session_dungeon_name,
    get_session_cyber_city_name,
    get_session_airship_name,
    get_session_station_name,
    get_session_seaside_name,
    get_session_recreation_park_name,
    get_session_athletics_complex_name,
    get_session_student_commons_name,
    get_session_cultural_arts_name,
    get_session_abandoned_campus_name,
    get_session_agency_hq_name,
    get_session_agency_residence_name,
)
from .hierarchy import resolve_session_location_tokens

log = logging.getLogger("hikayat.world.graph_seeder")


COMPOUND_HOUSE_EXCLUSIONS: tuple[str, ...] = (
    "glasshouse", "greenhouse", "boathouse", "treehouse", "powerhouse",
    "lighthouse", "clubhouse", "courthouse", "homeroom", "coffeehouse",
    "teahouse", "bakehouse", "steakhouse",
    "warehouse", "warehouses", "opera house", "auction house",
    "penthouse", "switchhouse", "roundhouse", "bathhouse",
    "wheelhouse", "gatehouse", "shophouse", "townhouse", "killhouse",
)


def infer_node_category(z_id: str, p_id: str, name: str, parent_category: str = "") -> str:
    """Classifies a location node into an immutable semantic domain."""
    low = f"{z_id} {p_id} {name}".lower()
    from .realty_catalog import ALL_STATIC_RESIDENTIAL_FACILITY_IDS
    p_low = str(p_id or "").strip().lower()
    if p_low in ("fac_kitsune_guest_villa", "fac_bunian_guest_house", "fac_ghoul_guest_manor"):
        return "residential"
    if p_low in ALL_STATIC_RESIDENTIAL_FACILITY_IDS or p_low.startswith((
        "fac_npc_res_", "sub_npc_", "sub_walkup_", "sub_agency_res_",
        "sub_temple_res_", "sub_agency_unit_", "sub_temple_cell_",
        "sub_tenement_", "sub_container_", "sub_vault_", "sub_shophouse_",
        "sub_townhouse_", "sub_condo_", "sub_bungalow_", "sub_villa_", "sub_mansion_",
    )):
        return "residential"
    if p_low.startswith(("loc_crossroads_", "sub_crossroads_")) or p_low in (
        "loc_kitsune_foxfire_onsen", "sub_kitsune_tea_veranda",
        "sub_ghoul_curio_morgue", "loc_ghoul_carrion_tavern", "sub_ghoul_wake_lounge",
    ):
        return "commercial"
    if z_id in ("zone_spirit_wilds", "zone_spirit_peaks", "zone_spirit_mire", "zone_spirit_boneyard") or p_low.startswith((
        "loc_wilds_", "sub_wilds_", "loc_peaks_", "sub_peaks_", "loc_mire_", "sub_mire_", "loc_boneyard_", "sub_boneyard_",
    )):
        return "wilderness"
    if p_low in ("loc_private_hq_1", "loc_private_hq_2", "loc_agency_hq", "loc_cult_sanctum_hq", "loc_clandestine_syndicate_hq"):
        return "civic"
    if "student council" in low:
        return "academic"
    if z_id in ("zone_commercial", "zone_downtown") or p_id.lower() in (
        "loc_cafe", "loc_arcade", "loc_karaoke", "loc_convenience_store",
        "loc_restaurant", "loc_clothing_store", "loc_brand_clothing_store",
        "loc_accessories_store", "loc_gift_store", "loc_night_market",
        "loc_nightclub", "loc_adult_store", "loc_love_hotel",
        "loc_suburb_laundry", "loc_crimson_auction_house", "loc_sky_vip_lounge",
    ):
        return "commercial"
    is_school_zone = z_id in ("zone_school", "zone_school_main", "zone_school_campus", "zone_campus") or any(w in low for w in ("school", "academy", "classroom", "homeroom", "campus"))
    if is_school_zone and any(k in low for k in (
        "school", "academy", "classroom", "homeroom", "library", "lab", "gym", "field",
        "arts", "commons", "greenhouse", "glasshouse", "auditorium", "dojo", "campus",
        "council", "faculty", "dorm", "infirmary", "restroom", "shower"
    )):
        return "academic"
    if any(k in low for k in ("commercial", "downtown", "cafe", "arcade", "store", "shop", "boutique", "emporium", "bazaar", "nightclub", "hotel", "karaoke", "shopping", "bakery", "restaurant", "diner", "tavern", "laundry", "laundromat")) or bool(re.search(r"\bbar\b", low)):
        return "commercial"
    if (re.search(r"\b(residential|house|apartment|neighborhood|home)\b", low) or "apartment" in low or "neighborhood" in low) and not any(k in low for k in COMPOUND_HOUSE_EXCLUSIONS):
        return "residential"
    if any(k in low for k in ("theme_park", "theme park", "amusement", "carnival", "midway", "boardwalk", "pier", "civic", "park", "beach", "sakura", "picnic", "footbath", "pilgrimage")) and not any(k in low for k in ("dungeon", "tundra", "swamp", "desert", "cave", "ruins", "wilds", "frontier")):
        return "civic"
    if any(k in low for k in ("tea street", "onsen")) and z_id == "zone_eastern_sanctuary":
        return "commercial"
    if any(k in low for k in ("seaside", "coast", "mountain", "recreational_park", "hilltop", "lookout", "forest", "woods", "lake", "swamp", "desert", "cave", "dungeon", "summit", "ruins", "tundra", "campsite")):
        return "wilderness"
    return parent_category or "civic"


def infer_node_privacy(node_type: str, p_id: str, name: str, explicit_meta: dict | None = None) -> str:
    """Infers default privacy level: 'public', 'semi_private', or 'private'."""
    meta = explicit_meta or {}
    if meta.get("privacy_level") in ("public", "semi_private", "private", "restricted"):
        return meta["privacy_level"]
    if meta.get("is_private_intimate"):
        return "private"
    if meta.get("is_discreet"):
        return "semi_private"
    ntype_up = str(node_type or "").strip().upper()
    low = f"{p_id} {name}".lower()
    if any(k in low for k in ("player_house", "bedroom", "archive", "staff room", "teachers' staff", "private", "secret", "boarded", "love_hotel_mirrored", "love_hotel_jacuzzi", "nsfw_faction_hq", "velvet basement", "fitting_room")) or (re.search(r"\bsafe\b", low) and "safety" not in low):
        return "private"
    if any(k in low for k in ("empty_class", "behind", "storage", "rooftop", "stairwell", "greenhouse", "glasshouse", "music room", "studio", "council", "shed", "restroom", "shower_room", "infirmary", "underpass")):
        return "semi_private"
    if ntype_up == "ROOM" and any(k in low for k in ("alcove", "aisle", "aisles", "stacks", "corner", "balcony", "booth", "booths", "veranda", "terrace", "patio")):
        return "semi_private"
    return "public"


def infer_is_enclosed(node_type: str, node_id: str, name: str, explicit_meta: dict | None = None) -> int:
    """Infers whether a node is an indoor/enclosed structure (1) or outdoor/open-air (0)."""
    meta = explicit_meta or {}
    if "is_enclosed" in meta and meta["is_enclosed"] is not None:
        return int(bool(meta["is_enclosed"]))
    low = f"{node_id} {name}".lower()
    if any(k in low for k in ("cabin interior", "boathouse", "storage shed", "changing cabanas", "underpass")):
        return 1
    outdoor_keywords = (
        "courtyard", "fountain", "gate", "park", "field", "track", "rooftop", "street",
        "grounds", "garden", "terrace", "patio", "plaza", "city square", "night market",
        "sakura grove", "hilltop", "lookout", "campsite", "picnic", "avenue", "pier",
        "boardwalk", "trail", "path", "beach", "forest", "woods", "mountain", "lake", "dunes",
        "balcony", "veranda", "porch", "deck"
    )
    if any(k in low for k in outdoor_keywords):
        return 0
    return 1


_SPIRIT_ROOM_PREFIXES: tuple[str, ...] = (
    "sub_kitsune_", "sub_bunian_", "sub_ghoul_",
    "loc_kitsune_", "loc_bunian_", "loc_ghoul_",
    "sub_peaks_", "sub_mire_", "sub_boneyard_", "sub_wilds_", "sub_crossroads_",
)


def infer_is_transit_hub(
    node_type: str,
    z_id: str,
    p_id: str,
    name: str,
    is_zone_hub: bool = False,
    explicit_meta: dict[str, Any] | None = None,
) -> int:
    """Flags nodes that permit World Map Fast Travel (Zones, Transit Facilities, and Arrival/Gate Rooms)."""
    p_low = str(p_id or "").strip().lower()
    z_low = str(z_id or "").strip().lower()
    name_low = str(name or "").strip().lower()
    meta = explicit_meta if isinstance(explicit_meta, dict) else {}

    if node_type == "ZONE":
        return 1 if is_zone_hub else 0

    if node_type == "ROOM":
        # Spirit Realm rooms are transit hubs ONLY when explicitly marked (e.g. Crossroads Tea Hall)
        # or dynamically unlocked by Spirit Court attunement — never via generic is_entrance fallback.
        if (
            meta.get("veil_village_key")
            or z_low.startswith("zone_spirit_")
            or p_low.startswith(_SPIRIT_ROOM_PREFIXES)
        ):
            if "is_transit_hub" in meta and meta["is_transit_hub"] is not None:
                return 1 if meta["is_transit_hub"] else 0
            return 0
        if "is_transit_hub" in meta and meta["is_transit_hub"] is not None:
            return 1 if meta["is_transit_hub"] else 0
        if meta.get("is_entrance") and not meta.get("is_hidden"):
            return 1
        if p_low in (
            "sub_school_gates", "sub_bus_stop", "sub_courtyard_fountain",
            "sub_main_foyer", "loc_school_gates", "loc_bus_stop",
        ):
            return 1
        room_transit_keywords = (
            "transit", "bus stop", "station platform", "ticket concourse",
            "shuttle", "ferry", "docking bay", "school gates", "front gates",
            "entrance foyer", "main foyer", "reception foyer", "box-office & velvet foyer",
            "gymnasium foyer", "security lobby", "main lobby", "courtyard & fountain",
            "central courtyard", "city square", "town square", "grand marble steps", "arrival",
        )
        if any(k in name_low for k in room_transit_keywords):
            return 1
        return 0

    if node_type == "FACILITY":
        if "is_transit_hub" in meta and meta["is_transit_hub"] is not None:
            return 1 if meta["is_transit_hub"] else 0
        if p_low in (
            "fac_agency_residence", "fac_downtown_walkup", "fac_temple_residence",
            "fac_cult_residence", "fac_syndicate_residence",
            "loc_player_house", "fac_suburbs_townhouse", "fac_tenement_flat",
            "fac_container_loft", "fac_vault_safehouse", "fac_shophouse_loft",
            "fac_highrise_condo", "fac_ocean_bungalow", "fac_onsen_villa",
            "fac_sovereign_mansion",
        ) or p_low.startswith("fac_npc_res_"):
            return 0
        if p_low in (
            "loc_school_gates", "bld_school_gates", "loc_bus_stop", "loc_city_square",
            "loc_station", "loc_train_station", "loc_metro_station", "loc_subway_station",
            "loc_spaceport", "loc_starport", "loc_airship_dock", "loc_ferry_terminal",
            "loc_harbor_pier", "loc_airport", "bld_school_commons", "loc_school_courtyard",
        ):
            return 1
        fac_transit_keywords = (
            "transit hub", "bus stop", "bus terminal", "train station",
            "metro station", "subway station", "monorail", "shuttle bay",
            "ferry terminal", "harbor pier", "spaceport", "starport",
            "airship dock", "teleporter", "portal nexus", "waypoint",
            "school gates", "main gates", "front gates", "city square",
            "central plaza", "town square", "courtyard & fountain",
            "central courtyard",
        )
        if any(k in name_low for k in fac_transit_keywords):
            return 1
    return 0


def infer_access_tier(
    node_type: str,
    z_id: str,
    node_id: str,
    name: str,
    category: str,
    explicit_tier: str = "",
    explicit_meta: dict | None = None,
) -> str:
    """Infers access restriction tier: 'open', 'restricted', or 'private'."""
    if explicit_tier:
        return explicit_tier
    if str(node_type or "").strip().upper() == "ZONE":
        return "open"
    meta = explicit_meta if isinstance(explicit_meta, dict) else {}
    low = f"{z_id} {node_id} {name}".lower()
    if "nsfw_faction_hq" in low or "loc_nsfw_" in low or "velvet basement" in low:
        return "restricted"
    if meta.get("is_anomalous"):
        return "open"
    if node_id in (
        "loc_sky_vip_lounge", "loc_drydock_shipyard", "loc_ap_skyline_lounge",
        "loc_suburb_laundry", "sub_laundry_lounge", "sub_laundry_machines",
        "sub_crisis_press_room",
    ):
        return "open"
    # Special Condition: Abandoned School Building zone is always accessible 24/7
    # (nobody bothers to lock the doors or check the area for anyone)
    from mechanics.world.presence.world_schedule import is_abandoned_school_node
    _is_ahs_occult_clubroom = (node_id == "loc_old_storage_3b" and z_id == "zone_school_campus")
    if not _is_ahs_occult_clubroom and is_abandoned_school_node(node_id=node_id, location_str=f"{z_id} {name}"):
        return "open"
    if category == "commercial" or z_id in ("zone_commercial", "zone_downtown"):
        return "open"
    # Private homes/residences/bedrooms (skip compound non-residential nouns)
    is_compound_nonres = any(k in low for k in COMPOUND_HOUSE_EXCLUSIONS)
    if not is_compound_nonres and (
        any(k in low for k in ("player_house", "player_bedroom", "friend_house", "guest quarters"))
        or re.search(r"\b(residence|bedroom|apartment|home)\b", low)
    ):
        return "private"
    if category == "residential" and not any(k in low for k in ("park", "street", "sidewalk", "avenue", "laundry")):
        return "private"
    # Restricted spaces
    if any(k in low for k in (
        "loc_staff_room", "staff room", "teachers' staff", "teacher's desk", "print room",
        "council_archives", "archive files", "chemical_closet", "chemical storage",
        "soundproof_closet", "loc_rooftop", "school rooftop", "barracks",
        "arcane archives", "fume hood"
    )) or (re.search(r"\bsafe\b", low) and "safety" not in low):
        return "restricted"
    return "open"


def infer_curfew_window(node_type: str, z_id: str, node_id: str, name: str, category: str, explicit_start: int | None = None, explicit_end: int | None = None) -> tuple[int | None, int | None]:
    """Infers curfew minutes window (start, end) where access is locked/restricted."""
    if explicit_start is not None and explicit_end is not None:
        return explicit_start, explicit_end
    low = f"{z_id} {node_id} {name}".lower()
    # Special Condition: Abandoned School Building zone has no curfew or lock checks
    from mechanics.world.presence.world_schedule import is_abandoned_school_node
    _is_ahs_occult_clubroom = (node_id == "loc_old_storage_3b" and z_id == "zone_school_campus")
    if not _is_ahs_occult_clubroom and is_abandoned_school_node(node_id=node_id, location_str=low):
        return None, None
    # Academic facilities (High School campus) have after-hours lockdown/curfew 20:00 (1200) to 07:00 (420),
    # except exterior main gates and open University campuses in urban anomalous scenarios.
    if category == "academic" and not any(k in low for k in ("school_gate", "front gate", "entrance path", "notice board", "bike racks", "zone_university", "university")):
        return 1200, 420
    return None, None


_FACILITY_CATEGORY_ATMOSPHERE_FALLBACKS: dict[str, dict[str, str]] = {
    "agency_hq": {
        "theme": "Fortified Civil Containment & Operations Headquarters",
        "features": "Ballistic glass revolving doors, wall-mounted crisis monitors, biometric turnstiles, armed security details.",
        "sensory": "Hiss of pneumatic doors, distant radio chatter from dispatch, sharp aroma of espresso, humming server banks."
    },
    "hospital": {
        "theme": "High-Volume Municipal Trauma & Triage Center",
        "features": "Fluorescent-lit corridors, rolling crash carts, psychic decontamination showers, sterile observation rooms.",
        "sensory": "Smell of antiseptic and rubbing alcohol, rhythmic chime of vital monitors, squeak of rubber soles on linoleum."
    },
    "transit": {
        "theme": "Bustling Multi-Level Metropolitan Transit Terminal",
        "features": "High vaulted steel ceilings, digital departure timetables, turnstile banks, sweeping concourses.",
        "sensory": "Echoing commuter footsteps, automated chime of arriving trains, smell of warm pretzels and diesel exhaust."
    },
    "airport": {
        "theme": "Trans-Continental International Aviation Hub & Concourse",
        "features": "Panoramic terminal glass overlooking runways, flight departure boards, jet-bridge corridors, customs gates.",
        "sensory": "Distant thrum of jet turbines, rhythmic gate announcements in multiple languages, chime of passenger boarding bells."
    },
    "temple": {
        "theme": "Serene Mountain Shrine & Spiritual Ward Sanctuary",
        "features": "Ancient cypress timber beams, bronze incense cauldrons, weathered stone lanterns, woven talisman cords.",
        "sensory": "Drifting cedar incense smoke, gentle rustle of bamboo leaves, deep resonance of bronze temple bells."
    },
    "cathedral": {
        "theme": "Historic Sacred Cathedral & Consecrated Sanctuary",
        "features": "Soaring vaulted stone ribs, stained-glass clerestory windows, rows of oak pews, ornate baptismal font.",
        "sensory": "Cool sacred stillness, scent of beeswax candles and damp stone, echoing organ notes in high vaults."
    },
    "theme_park": {
        "theme": "Vibrant Coastal Amusement Resort & Carnival Midway",
        "features": "Twinkling neon midway lights, towering rollercoaster trestles, candy stalls, prize game booths.",
        "sensory": "Upbeat calliope music, sweet aroma of popcorn and funnel cakes, echoing laughter and whir of coaster machinery."
    },
    "galleria": {
        "theme": "Multi-Tier Glass-Domed Commercial Shopping Plaza",
        "features": "Tiered escalators, indoor decorative fountains, boutique window displays, polished terrazzo floors.",
        "sensory": "Gentle splash of fountain water, ambient pop music from retail boutiques, murmur of daytime shoppers."
    },
    "residential": {
        "theme": "Quiet Tree-Lined Suburban Residential Neighborhood",
        "features": "Single-family houses with manicured lawns, asphalt driveways, neighborhood mailboxes, park benches.",
        "sensory": "Morning birdsong, distant hum of a lawnmower, rustle of maple trees in the breeze, smell of fresh laundry."
    },
    "industrial": {
        "theme": "Heavy Manufacturing & Automated Logistics Grid",
        "features": "Corrugated iron warehouses, overhead crane gantries, steam exhaust stacks, chain-link security gates.",
        "sensory": "Low thrum of heavy machinery, hiss of high-pressure steam, smell of motor oil and hot metal."
    },
    "docks": {
        "theme": "Saltwater Commercial Cargo Port & Harbor Quays",
        "features": "Towering shipping container cranes, weathered timber pilings, tidal seawalls, cargo freighters.",
        "sensory": "Crying seagulls overhead, salt spray on the breeze, clanking of container cables, smell of brine and creosote."
    },
    "undercity": {
        "theme": "Subterranean Utility Labyrinth & Civil Defense Drainage",
        "features": "Reinforced concrete drainage vaults, damp brick masonry, high-pressure steam pipes, rusted steel catwalks.",
        "sensory": "Echoing water drips, cool subterranean air drafts, faint metallic scent of rust and damp earth."
    },
    "academic": {
        "theme": "Academic Campus Lecture & Research Facility",
        "features": "Lecture amphitheatres, seminar rooms, reference libraries, faculty office suites.",
        "sensory": "Echoing footsteps in linoleum corridors, chalk dust, rustle of notebook pages, quiet intellectual focus."
    },
    "nightlife": {
        "theme": "Atmospheric Urban Nightlife & Social Venue",
        "features": "Dim amber filament lighting, velvet banquette booths, polished mahogany bar counter, neon signage.",
        "sensory": "Clink of cocktail glasses, low murmur of conversation, mellow jazz or retro synth chords, aroma of spiced rum and tobacco."
    },
    "museum": {
        "theme": "Grand Archival Exhibition & Curatorial Repository",
        "features": "Marble columns, glass exhibition display vitrines, velvet stanchion ropes, cataloged archival placards.",
        "sensory": "Hushed echoes of footsteps on marble, cool climate-controlled air, faint scent of old parchment and beeswax."
    },
    "curio_occult": {
        "theme": "Esoteric Antiquities & Warded Curio Apothecary",
        "features": "Dark hardwood apothecary drawers, brass magnifying lenses, velvet-lined display cases, hanging dried sage bundles.",
        "sensory": "Aroma of frankincense and dried bitter herbs, ticking brass pendulum clocks, faint psychic hum from ward seals."
    },
    "anomaly_site": {
        "theme": "Quarantined Reality Breach & Hazardous Spatial Rupture",
        "features": "Hazardous cordon tape, pulsating localized distortion fractures, deployed lead-alloy barricades, biometric warning strobes.",
        "sensory": "Ozone tang in the air, high-frequency static whining in the ears, eerie warping of shadows and ambient lighting."
    }
}


def infer_facility_atmosphere(fac_id: str, fac_name: str, zone_id: str, raw_fac: dict, session_id: int = 0, scenario_key: str = "", char_name: str = "") -> str:
    """Returns a serialized JSON atmosphere for any facility, prioritizing explicit seed fields with functional fallback."""
    if "theme" in raw_fac or "sensory" in raw_fac:
        return json.dumps({
            "theme": resolve_session_location_tokens(session_id, raw_fac.get("theme", ""), scenario_key, char_name),
            "features": resolve_session_location_tokens(session_id, raw_fac.get("features", ""), scenario_key, char_name),
            "sensory": resolve_session_location_tokens(session_id, raw_fac.get("sensory", raw_fac.get("atmosphere", "")), scenario_key, char_name)
        })

    name_lower = fac_name.lower()
    id_lower = fac_id.lower()
    cat_key = "galleria"

    if any(k in id_lower or k in name_lower for k in ("anomaly", "breach", "rupture", "silo_7", "monolith", "ghost", "quarantined", "inverted", "whispering", "weeping", "escher", "crooked", "liminal")):
        cat_key = "anomaly_site"
    elif any(k in id_lower or k in name_lower for k in ("agency", "hq", "bureau", "command", "precinct", "dispatch")):
        cat_key = "agency_hq"
    elif any(k in id_lower or k in name_lower for k in ("hospital", "clinic", "medical", "infirmary", "triage", "dispensary")):
        cat_key = "hospital"
    elif any(k in id_lower or k in name_lower for k in ("airport", "hangar", "flight", "airfield", "runway", "air-freight")):
        cat_key = "airport"
    elif any(k in id_lower or k in name_lower for k in ("metro", "transit", "station", "terminal", "rail")):
        cat_key = "transit"
    elif any(k in id_lower or k in name_lower for k in ("temple", "shrine", "sanctuary", "monastery", "dojo")):
        cat_key = "temple"
    elif any(k in id_lower or k in name_lower for k in ("cathedral", "church", "crypt", "chapel")):
        cat_key = "cathedral"
    elif any(k in id_lower or k in name_lower for k in ("museum", "gallery", "exhibit", "history", "stacks", "archives", "observatory")):
        cat_key = "museum"
    elif any(k in id_lower or k in name_lower for k in ("bar", "club", "pub", "lounge", "ramen", "izakaya", "jazz", "billiards", "diner", "night_market")):
        cat_key = "nightlife"
    elif any(k in id_lower or k in name_lower for k in ("curio", "antiquities", "apothecary", "herbal", "occult", "wards", "pawn")):
        cat_key = "curio_occult"
    elif any(k in id_lower or k in name_lower for k in ("theme_park", "amusement", "carnival", "arcade")):
        cat_key = "theme_park"
    elif any(k in id_lower or k in name_lower for k in ("plaza", "galleria", "mall", "market", "boutique", "shop", "salon", "couture", "konbini", "laundry")):
        cat_key = "galleria"
    elif any(k in id_lower or k in name_lower for k in ("house", "residence", "apartment", "suburb", "living", "tenement", "penthouse", "estate", "dormitor")):
        cat_key = "residential"
    elif any(k in id_lower or k in name_lower for k in ("factory", "plant", "works", "industrial", "warehouse", "foundry", "substation", "bunker")):
        cat_key = "industrial"
    elif any(k in id_lower or k in name_lower for k in ("dock", "pier", "harbor", "quay", "wharf", "shipyard", "seawall")):
        cat_key = "docks"
    elif any(k in id_lower or k in name_lower for k in ("under", "drain", "sewer", "tunnel", "vault", "chasm", "catacomb", "cistern", "conduit")):
        cat_key = "undercity"
    elif any(k in id_lower or k in name_lower for k in ("school", "academy", "university", "campus", "library", "lab", "gymnasium", "quad")):
        cat_key = "academic"

    fb = _FACILITY_CATEGORY_ATMOSPHERE_FALLBACKS.get(cat_key, _FACILITY_CATEGORY_ATMOSPHERE_FALLBACKS["galleria"])
    return json.dumps({
        "theme": resolve_session_location_tokens(session_id, fb["theme"], scenario_key, char_name),
        "features": resolve_session_location_tokens(session_id, fb["features"], scenario_key, char_name),
        "sensory": resolve_session_location_tokens(session_id, fb["sensory"], scenario_key, char_name),
    })


def ensure_session_spatial_graph_seeded(session_id: int, scenario_key: str = "high_school_drama", char_name: str = "") -> None:
    """
    Populates `world_nodes` and `world_edges` from scenario seeds with personalized names,
    semantic categories, and navigation edges inside a single atomic `UnitOfWork`. Idempotent.
    """
    # Guard with schema_epoch: legacy sessions (epoch 1) remain on their legacy macro graph.
    epoch = db.get_session_schema_epoch(session_id)
    if epoch < 2:
        return

    existing_nodes = db.get_session_world_nodes(session_id)
    if existing_nodes:
        if not db.is_in_readonly_uow():
            from .realms import ensure_default_realm_wrapper
            ensure_default_realm_wrapper(session_id, scenario_key)
        return

    with db.UnitOfWork():
        _seed_session_spatial_graph_tx(session_id, scenario_key=scenario_key, char_name=char_name)


def _seed_facility_and_rooms_tx(
    *,
    session_id: int,
    parent_node_id: str,
    zone_id_for_infer: str,
    parent_category: str,
    primary: dict,
    scenario_key: str,
    char_name: str,
    names_ctx: dict[str, str],
    transit_hubs: list[str],
    facility_entrance_map: dict[str, str],
    container_facility_nodes: list[str],
    seeded_node_realm: dict[str, str],
    realm_id: str,
) -> None:
    """Seeds one FACILITY node, its child ROOM nodes, and internal doors/hallways."""
    p_id = primary.get("id") or f"fac_{_slugify(primary.get('name', 'facility'))}"
    if p_id == "fac_suburbs_townhouse":
        from mechanics.characters.rosters.origin_mode import is_student_operative
        if not is_student_operative(session_id):
            return
    raw_primary_name = str(primary.get("name") or "Main Area")
    primary_name = raw_primary_name

    classroom_name = names_ctx["classroom_name"]
    athletics_name = names_ctx["athletics_name"]
    commons_name = names_ctx["commons_name"]
    arts_name = names_ctx["arts_name"]
    abandoned_name = names_ctx["abandoned_name"]
    agency_hq_name = names_ctx["agency_hq_name"]
    agency_res_name = names_ctx["agency_res_name"]
    player_house = names_ctx["player_house"]
    park_name = names_ctx["park_name"]
    cafe_name = names_ctx["cafe_name"]
    arcade_name = names_ctx["arcade_name"]
    ripperdoc_name = names_ctx["ripperdoc_name"]
    player_desk = names_ctx["player_desk"]

    if classroom_name and (primary_name == "Homeroom Classroom" or p_id == "loc_homeroom"):
        primary_name = classroom_name
    elif primary_name == "School Grounds & Athletics":
        primary_name = athletics_name or "Varsity Athletic Directorate & Gymnasium"
    elif p_id == "bld_school_commons" or primary_name == "Student Commons & Central Plaza":
        primary_name = commons_name or "Student Commons & Central Plaza"
    elif primary_name == "Cultural Arts & Student Union":
        primary_name = arts_name or "Cultural & Student Clubroom Wing"
    elif p_id == "bld_abandoned_school" or primary_name == "Abandoned Old Campus Building":
        primary_name = abandoned_name or "Abandoned Old Campus Building"
    elif p_id == "loc_agency_hq" or "{session_agency_hq}" in primary_name:
        primary_name = agency_hq_name
    elif p_id == "fac_agency_residence" or primary_name == "Public Agency Residential Hall" or "{session_agency_residence}" in primary_name:
        primary_name = agency_res_name
    elif primary_name == "Player's House" or p_id == "loc_player_house":
        from .realty_catalog import is_anomalous_realty_scenario
        from mechanics.characters.rosters.origin_mode import is_student_operative
        primary_name = "Tree-Lined Suburban House" if (is_anomalous_realty_scenario(scenario_key) and not is_student_operative(session_id)) else player_house
    elif park_name and (primary_name == "Neighborhood Park" or p_id == "loc_local_park"):
        primary_name = park_name
    elif primary_name in ("Local Café", "Sunny Days Café") or p_id == "loc_cafe":
        primary_name = cafe_name
    elif primary_name in ("Game Arcade", "Pixel Paradise Arcade") or p_id == "loc_arcade":
        primary_name = arcade_name
    elif primary_name == "Ripperdoc Clinic" or p_id == "loc_ripperdoc_clinic":
        primary_name = ripperdoc_name
    elif primary_name == "Friend's House" or p_id == "loc_friend_house":
        return

    from .realty_catalog import ALL_STATIC_RESIDENTIAL_FACILITY_IDS
    if is_urban_anomalous_scenario(scenario_key) and not (
        str(zone_id_for_infer or "").startswith("zone_spirit_")
        or str(parent_node_id or "").startswith("zone_spirit_")
        or p_id.startswith(("loc_hidden_", "loc_kitsune_", "loc_bunian_", "loc_ghoul_", "loc_crossroads_", "loc_wilds_", "loc_peaks_", "loc_mire_", "loc_boneyard_", "fac_kitsune_", "fac_bunian_", "fac_ghoul_"))
    ) and p_id not in ALL_STATIC_RESIDENTIAL_FACILITY_IDS:
        primary_name = get_session_urban_facility_name(session_id, zone_id_for_infer, p_id, primary_name, scenario_key, char_name)
    true_primary_name = resolve_session_location_tokens(session_id, primary_name, scenario_key, char_name)
    if primary.get("is_hidden") and primary.get("mundane_name"):
        primary_name = resolve_session_location_tokens(session_id, str(primary["mundane_name"]), scenario_key, char_name)
    else:
        primary_name = true_primary_name

    p_seed_meta = {
        k: primary[k]
        for k in (
            "privacy_level", "is_discreet", "is_private_intimate", "is_enclosed",
            "gender_restriction", "grade_exclusive", "suite_fee", "nsfw_only",
            "is_hidden", "discovered", "veil_village_key", "veil_token_item",
            "is_anomalous", "mundane_name", "is_faction_hq", "is_minor_club_hq",
            "has_bounty_board", "has_merchant_shop", "is_transit_hub",
            "club_tier", "faction_name", "topology", "corridor_hub",
            "venue_profile", "npc_slots", "demographic_policy",
            "venue_tags", "profile_tags", "zone_tags",
            "is_patron_dwelling", "no_ambient_npcs", "patron_id",
            "is_containment_chamber", "auction_cage_slot", "faction_gate", "required_tags",
        )
        if k in primary
    }
    if primary.get("is_hidden"):
        p_seed_meta["true_name"] = true_primary_name
        p_seed_meta["started_hidden"] = True
    p_category = infer_node_category(zone_id_for_infer, p_id, raw_primary_name, parent_category=parent_category)
    p_privacy = infer_node_privacy("FACILITY", p_id, raw_primary_name, explicit_meta=p_seed_meta)
    p_enclosed = infer_is_enclosed("FACILITY", p_id, raw_primary_name)
    p_transit = infer_is_transit_hub("FACILITY", zone_id_for_infer, p_id, raw_primary_name, explicit_meta=p_seed_meta)
    p_access = infer_access_tier("FACILITY", zone_id_for_infer, p_id, raw_primary_name, p_category, primary.get("access_tier", ""), explicit_meta=p_seed_meta)
    p_curfew_start, p_curfew_end = infer_curfew_window("FACILITY", zone_id_for_infer, p_id, raw_primary_name, p_category, primary.get("curfew_start_min"), primary.get("curfew_end_min"))
    if p_transit:
        transit_hubs.append(p_id)

    fac_atmosphere = infer_facility_atmosphere(
        p_id, primary_name, zone_id_for_infer, primary,
        session_id=session_id, scenario_key=scenario_key, char_name=char_name
    )

    db.save_world_node(
        session_id=session_id,
        node_id=p_id,
        parent_id=parent_node_id,
        name=primary_name,
        node_type="FACILITY",
        category=p_category,
        privacy_level=p_privacy,
        is_enclosed=p_enclosed,
        is_transit_hub=p_transit,
        access_tier=p_access,
        curfew_start_min=p_curfew_start,
        curfew_end_min=p_curfew_end,
        atmosphere=fac_atmosphere,
        is_dynamic=0,
        state_json=p_seed_meta if p_seed_meta else None
    )
    container_facility_nodes.append(p_id)
    seeded_node_realm[p_id] = realm_id

    raw_subs = primary.get("sub_locations") or []
    subs = get_facility_contextual_sublocations(primary_name, raw_subs)

    from .realty_catalog import EXCLUDED_MULTI_ROOM_UNIT_IDS, resolve_single_room_unit_template_id
    from .room_tree import MAX_ROOM_TREE_DEPTH, VALID_SPACE_ROLES

    flat_entries: list[tuple[str, dict[str, Any], str | None]] = []

    def _flatten_subs(items: list[dict[str, Any]], parent_sub_id: str | None) -> None:
        for item in items:
            if not isinstance(item, dict):
                continue
            item_copy = {k: v for k, v in item.items() if k != "sub_locations"}
            item_id = str(
                item_copy.get("id")
                or f"sub_{_slugify(raw_primary_name)}_{_slugify(item_copy.get('name', 'room'))}"
            )
            item_copy["id"] = item_id
            nested_parent = parent_sub_id or (str(item_copy.get("parent_sub_id") or "").strip() or None)
            flat_entries.append((item_id, item_copy, nested_parent))
            nested_children = item.get("sub_locations")
            if isinstance(nested_children, list) and nested_children:
                _flatten_subs(nested_children, item_id)

    _flatten_subs(subs, None)

    known_sub_ids = {s_id for s_id, _, _ in flat_entries}
    resolved_parent_sub: dict[str, str | None] = {}
    entry_order: dict[str, int] = {}
    for idx, (s_id, _, raw_p_sub) in enumerate(flat_entries):
        entry_order.setdefault(s_id, idx)
        if raw_p_sub and (raw_p_sub not in known_sub_ids or raw_p_sub == s_id):
            log.warning(
                "Invalid parent_sub_id '%s' for room '%s' in facility '%s'; falling back to facility parent.",
                raw_p_sub,
                s_id,
                p_id,
            )
            resolved_parent_sub[s_id] = None
        else:
            resolved_parent_sub[s_id] = raw_p_sub

    room_depth_map: dict[str, int] = {}

    def _compute_room_depth(target_id: str) -> int:
        if target_id in room_depth_map:
            return room_depth_map[target_id]
        visiting: set[str] = set()
        chain: list[str] = []
        cur = target_id
        while cur:
            if cur in room_depth_map:
                break
            if cur in visiting:
                raise ValueError(
                    f"Cycle detected in room tree for room '{cur}' in facility '{p_id}'."
                )
            visiting.add(cur)
            chain.append(cur)
            cur = resolved_parent_sub.get(cur) or ""
        base_depth = room_depth_map.get(cur, 0) if cur else 0
        for step_id in reversed(chain):
            base_depth += 1
            if base_depth > MAX_ROOM_TREE_DEPTH:
                raise ValueError(
                    f"Room '{step_id}' in facility '{p_id}' exceeds MAX_ROOM_TREE_DEPTH "
                    f"({base_depth} > {MAX_ROOM_TREE_DEPTH})."
                )
            room_depth_map[step_id] = base_depth
        return room_depth_map[target_id]

    for s_id, _, _ in flat_entries:
        _compute_room_depth(s_id)

    ordered_entries = sorted(
        flat_entries,
        key=lambda item: (room_depth_map[item[0]], entry_order[item[0]]),
    )

    room_nodes: list[str] = []
    entrance_node_id = None
    room_access_map: dict[str, str] = {}
    room_curfew_map: dict[str, tuple[int | None, int | None]] = {}
    room_locked_map: dict[str, bool] = {}
    room_parent_sub_map: dict[str, str | None] = {}
    room_space_role_map: dict[str, str] = {}
    room_sound_map: dict[str, str | None] = {}
    room_sight_map: dict[str, int | None] = {}

    for s_id, sub, _ in ordered_entries:
        p_sub_parent = resolved_parent_sub.get(s_id)
        raw_sub_name = str(sub.get("name") or "Main Area")
        sub_name = raw_sub_name

        if classroom_name and (sub_name == "Homeroom Classroom" or s_id == "loc_homeroom"):
            sub_name = classroom_name
        elif (sub_name == "Player's Desk" or s_id == "sub_player_desk") and (p_id == "loc_homeroom" or "homeroom" in raw_primary_name.lower()):
            sub_name = player_desk
        elif is_urban_anomalous_scenario(scenario_key) and s_id.startswith(("loc_hq_", "sub_priv1_", "sub_priv2_")):
            sub_z_id = "zone_agency_hq" if s_id.startswith("loc_hq_") else zone_id_for_infer
            sub_name = get_session_urban_facility_name(session_id, sub_z_id, s_id, sub_name, scenario_key, char_name)
        sub_name = resolve_session_location_tokens(session_id, sub_name, scenario_key, char_name)

        explicit_role = str(sub.get("space_role") or "").strip().lower()
        inferred_unit_tpl = (
            ""
            if s_id in EXCLUDED_MULTI_ROOM_UNIT_IDS
            else str(sub.get("unit_template_id") or resolve_single_room_unit_template_id(s_id) or "").strip()
        )
        if explicit_role in VALID_SPACE_ROLES:
            s_space_role = explicit_role
        elif inferred_unit_tpl:
            s_space_role = "unit"
        else:
            s_space_role = "room"

        is_child_or_discreet = (
            bool(p_sub_parent)
            or s_space_role == "alcove"
            or sub.get("privacy_level") in ("private", "semi_private")
        )
        if (sub.get("is_entrance") or is_entrance_sublocation(raw_sub_name)) and not entrance_node_id and not is_child_or_discreet:
            entrance_node_id = s_id

        s_seed_meta = {
            k: sub[k]
            for k in (
                "privacy_level", "is_discreet", "is_private_intimate", "is_enclosed",
                "is_entrance", "gender_restriction", "grade_exclusive",
                "suite_fee", "nsfw_only", "is_hidden", "discovered", "veil_village_key",
                "veil_token_item", "is_anomalous", "is_faction_hq", "is_minor_club_hq",
                "has_bounty_board", "has_merchant_shop", "is_transit_hub",
                "club_tier", "faction_name", "sound_transmission", "has_sightline",
                "allow_parent_service",
                "venue_profile", "npc_slots", "demographic_policy",
                "venue_tags", "profile_tags", "zone_tags",
                "is_patron_dwelling", "no_ambient_npcs", "patron_id",
                "is_containment_chamber", "auction_cage_slot", "faction_gate", "required_tags",
            )
            if k in sub
        }
        if s_space_role != "room" or "space_role" in sub:
            s_seed_meta["space_role"] = s_space_role
        if inferred_unit_tpl:
            s_seed_meta["unit_template_id"] = inferred_unit_tpl

        raw_sound = str(sub.get("sound_transmission") or "").strip().lower()
        s_sound: str | None = raw_sound if raw_sound in ("open", "muffled", "blocked") else None
        s_sight: int | None = None
        if "has_sightline" in sub and sub["has_sightline"] is not None:
            s_sight = int(bool(sub["has_sightline"]))

        if s_space_role == "alcove":
            s_seed_meta.setdefault("is_discreet", True)
            s_seed_meta.setdefault("privacy_level", "semi_private")
            if s_sound is None:
                name_low = raw_sub_name.lower()
                s_sound = "muffled" if any(k in name_low for k in ("curtain", "booth", "screen")) else "open"
            s_seed_meta["sound_transmission"] = s_sound
            if s_sight is None:
                s_sight = 0
            if isinstance(sub.get("props"), list) and sub["props"]:
                s_seed_meta["props"] = [str(pr) for pr in sub["props"] if pr]
        elif p_sub_parent and isinstance(sub.get("props"), list) and sub["props"]:
            s_seed_meta["props"] = [str(pr) for pr in sub["props"] if pr]

        if "is_enclosed" in sub and sub["is_enclosed"] is not None:
            s_seed_meta["is_enclosed"] = sub["is_enclosed"]
        if sub.get("is_hidden"):
            s_seed_meta["started_hidden"] = True
        s_effective_meta = {
            **s_seed_meta,
            "is_anomalous": bool(s_seed_meta.get("is_anomalous") or p_seed_meta.get("is_anomalous")),
        }
        s_privacy = infer_node_privacy("ROOM", s_id, raw_sub_name, explicit_meta=s_seed_meta) or p_privacy
        s_access = infer_access_tier("ROOM", zone_id_for_infer, s_id, raw_sub_name, p_category, sub.get("access_tier", ""), explicit_meta=s_effective_meta)
        if s_access == "open" and not s_effective_meta["is_anomalous"]:
            parent_sub_access = room_access_map.get(p_sub_parent) if p_sub_parent else None
            if parent_sub_access in ("restricted", "private"):
                s_access = parent_sub_access
            elif p_access in ("restricted", "private"):
                s_access = p_access
        s_curfew_start, s_curfew_end = infer_curfew_window("ROOM", zone_id_for_infer, s_id, raw_sub_name, p_category, sub.get("curfew_start_min"), sub.get("curfew_end_min"))
        if s_curfew_start is None and p_sub_parent and p_sub_parent in room_curfew_map:
            s_curfew_start, s_curfew_end = room_curfew_map[p_sub_parent]
        if s_curfew_start is None and p_curfew_start is not None and not p_id.startswith("bld_school_") and p_id not in (
            "loc_agency_hq", "loc_private_hq_1", "loc_private_hq_2",
            "loc_cult_sanctum_hq", "loc_clandestine_syndicate_hq",
        ):
            s_curfew_start, s_curfew_end = p_curfew_start, p_curfew_end

        mega_complex_ids = {
            "loc_agency_hq", "loc_private_hq_1", "loc_private_hq_2",
            "loc_cult_sanctum_hq", "loc_clandestine_syndicate_hq",
            "loc_general_hospital", "loc_theme_park", "loc_eastern_temple", "loc_botanical_zoo",
        }
        if "is_enclosed" in s_seed_meta and s_seed_meta["is_enclosed"] is not None:
            s_enclosed = int(bool(s_seed_meta["is_enclosed"]))
        elif s_space_role == "alcove":
            s_enclosed = 0
            s_seed_meta["is_enclosed"] = 0
        elif p_id.startswith("bld_school_") or p_id in mega_complex_ids:
            s_enclosed = infer_is_enclosed("ROOM", s_id, raw_sub_name, explicit_meta=s_seed_meta)
        else:
            r_enc = infer_is_enclosed("ROOM", s_id, raw_sub_name, explicit_meta=s_seed_meta)
            if r_enc == 0:
                s_enclosed = 0
            elif any(k in f"{s_id} {raw_sub_name}".lower() for k in ("cabin interior", "boathouse", "storage shed", "changing cabanas", "underpass")):
                s_enclosed = 1
            else:
                s_enclosed = p_enclosed

        room_access_map[s_id] = s_access
        room_curfew_map[s_id] = (s_curfew_start, s_curfew_end)
        room_locked_map[s_id] = bool(sub.get("is_locked", False))
        room_parent_sub_map[s_id] = p_sub_parent
        room_space_role_map[s_id] = s_space_role
        room_sound_map[s_id] = s_sound
        room_sight_map[s_id] = s_sight

        s_transit = infer_is_transit_hub("ROOM", zone_id_for_infer, s_id, raw_sub_name, explicit_meta=s_seed_meta)
        if s_transit:
            transit_hubs.append(s_id)

        room_sensory = resolve_session_location_tokens(
            session_id,
            str(sub.get("sensory") or sub.get("atmosphere") or "").strip(),
            scenario_key,
            char_name,
        )

        db.save_world_node(
            session_id=session_id,
            node_id=s_id,
            parent_id=p_sub_parent if p_sub_parent else p_id,
            name=sub_name,
            node_type="ROOM",
            category=p_category,
            privacy_level=s_privacy,
            is_enclosed=s_enclosed,
            is_transit_hub=s_transit,
            access_tier=s_access,
            curfew_start_min=s_curfew_start,
            curfew_end_min=s_curfew_end,
            atmosphere=room_sensory,
            is_dynamic=0,
            state_json=s_seed_meta if s_seed_meta else None,
            space_role=s_space_role,
            created_turn=0,
        )
        room_nodes.append(s_id)
        seeded_node_realm[s_id] = realm_id

    if not entrance_node_id and room_nodes:
        non_child_candidates = [
            r for r in room_nodes
            if not room_parent_sub_map.get(r) and room_space_role_map.get(r) != "alcove"
        ]
        entrance_node_id = non_child_candidates[0] if non_child_candidates else room_nodes[0]
    if entrance_node_id:
        facility_entrance_map[p_id] = entrance_node_id
        db.save_world_edge(session_id, p_id, entrance_node_id, travel_minutes=1, edge_type="door")

    is_mega_complex = p_id in {
        "loc_agency_hq", "loc_private_hq_1", "loc_private_hq_2",
        "loc_cult_sanctum_hq", "loc_clandestine_syndicate_hq",
        "loc_general_hospital", "loc_theme_park", "loc_eastern_temple", "loc_botanical_zoo",
    }
    ent_to_room_mins = 3 if is_mega_complex else 1
    room_to_room_mins = 3 if is_mega_complex else 2
    room_edge_type = "hallway" if is_mega_complex else "door"

    def _child_edge_kwargs(child_id: str) -> dict[str, Any]:
        if room_space_role_map.get(child_id) == "alcove":
            return {
                "travel_minutes": 1,
                "edge_type": "alcove_threshold",
                "sound_transmission": room_sound_map.get(child_id) or "open",
                "has_sightline": 0 if room_sight_map.get(child_id) is None else room_sight_map[child_id],
            }
        return {
            "travel_minutes": 1,
            "edge_type": "door",
            "sound_transmission": room_sound_map.get(child_id),
            "has_sightline": room_sight_map.get(child_id),
        }

    raw_room_edges = primary.get("room_edges") or []
    topology_mode = str(primary.get("topology") or "").strip().lower()
    is_floorplan = (topology_mode == "floorplan") or bool(raw_room_edges)

    if not is_floorplan:
        for r_id in room_nodes:
            if r_id != entrance_node_id:
                p_sub = room_parent_sub_map.get(r_id)
                is_edge_locked = 1 if room_locked_map.get(r_id) else 0
                check_type = "AGI" if is_edge_locked else ""
                check_dc = 12 if is_edge_locked else 0
                if p_sub and p_sub in room_nodes and p_sub != r_id:
                    ekw = _child_edge_kwargs(r_id)
                    db.save_world_edge(
                        session_id,
                        p_sub,
                        r_id,
                        travel_minutes=ekw["travel_minutes"],
                        edge_type=ekw["edge_type"],
                        is_locked=is_edge_locked,
                        skill_check_type=check_type,
                        skill_check_dc=check_dc,
                        sound_transmission=ekw["sound_transmission"],
                        has_sightline=ekw["has_sightline"],
                    )
                elif room_space_role_map.get(r_id) == "alcove":
                    ekw = _child_edge_kwargs(r_id)
                    db.save_world_edge(
                        session_id,
                        entrance_node_id,
                        r_id,
                        travel_minutes=ekw["travel_minutes"],
                        edge_type=ekw["edge_type"],
                        is_locked=is_edge_locked,
                        skill_check_type=check_type,
                        skill_check_dc=check_dc,
                        sound_transmission=ekw["sound_transmission"],
                        has_sightline=ekw["has_sightline"],
                    )
                else:
                    db.save_world_edge(
                        session_id,
                        entrance_node_id,
                        r_id,
                        travel_minutes=ent_to_room_mins,
                        edge_type=room_edge_type,
                        is_locked=is_edge_locked,
                        skill_check_type=check_type,
                        skill_check_dc=check_dc,
                    )

        interior_rooms = [
            r for r in room_nodes
            if r != entrance_node_id
            and not room_parent_sub_map.get(r)
            and room_space_role_map.get(r) != "alcove"
        ]
        for i in range(len(interior_rooms)):
            for j in range(i + 1, len(interior_rooms)):
                db.save_world_edge(session_id, interior_rooms[i], interior_rooms[j], travel_minutes=room_to_room_mins, edge_type=room_edge_type)
        return

    # Opt-in flagship corridor/chokepoint floorplan wiring (skips O(k^2) interior cliques).
    room_set = set(room_nodes)
    wired_pairs: set[tuple[str, str]] = set()
    conn_adj: dict[str, set[str]] = {r: set() for r in room_nodes}

    def _wire_floorplan_edge(
        u: str,
        v: str,
        *,
        travel_minutes: int = 2,
        edge_type: str = "door",
        is_bidirectional: int = 1,
        is_locked: int | None = None,
        lock_key_item: str = "",
        skill_check_type: str = "",
        skill_check_dc: int = 0,
        sound_transmission: str | None = None,
        has_sightline: int | bool | None = None,
    ) -> None:
        if u not in room_set or v not in room_set or u == v:
            return
        if is_locked is None:
            is_locked_val = 1 if room_locked_map.get(v) else 0
        else:
            is_locked_val = 1 if int(is_locked) else 0
        chk_type = skill_check_type or ("AGI" if is_locked_val else "")
        chk_dc = int(skill_check_dc) if skill_check_dc else (12 if is_locked_val else 0)
        db.save_world_edge(
            session_id,
            u,
            v,
            travel_minutes=max(1, int(travel_minutes or 1)),
            edge_type=str(edge_type or "door"),
            is_bidirectional=1 if int(is_bidirectional) else 0,
            is_locked=is_locked_val,
            lock_key_item=str(lock_key_item or ""),
            skill_check_type=chk_type,
            skill_check_dc=chk_dc,
            sound_transmission=sound_transmission,
            has_sightline=has_sightline,
        )
        wired_pairs.add((u, v))
        conn_adj.setdefault(u, set()).add(v)
        if int(is_bidirectional):
            wired_pairs.add((v, u))
            conn_adj.setdefault(v, set()).add(u)

    for re_spec in raw_room_edges:
        if not isinstance(re_spec, dict):
            continue
        u = str(re_spec.get("from") or "").strip()
        v = str(re_spec.get("to") or "").strip()
        if u in room_set and v in room_set and u != v:
            _wire_floorplan_edge(
                u,
                v,
                travel_minutes=int(re_spec.get("travel_minutes", 2) or 2),
                edge_type=str(re_spec.get("edge_type") or "door"),
                is_bidirectional=int(re_spec.get("is_bidirectional", 1)),
                is_locked=re_spec.get("is_locked"),
                lock_key_item=str(re_spec.get("lock_key_item") or ""),
                skill_check_type=str(re_spec.get("skill_check_type") or ""),
                skill_check_dc=int(re_spec.get("skill_check_dc") or 0),
                sound_transmission=re_spec.get("sound_transmission"),
                has_sightline=re_spec.get("has_sightline"),
            )

    for r_id in room_nodes:
        if r_id == entrance_node_id:
            continue
        p_sub = room_parent_sub_map.get(r_id)
        if p_sub and p_sub in room_set and p_sub != r_id and (p_sub, r_id) not in wired_pairs:
            ekw = _child_edge_kwargs(r_id)
            _wire_floorplan_edge(
                p_sub,
                r_id,
                travel_minutes=ekw["travel_minutes"],
                edge_type=ekw["edge_type"],
                sound_transmission=ekw["sound_transmission"],
                has_sightline=ekw["has_sightline"],
            )

    corridor_hub = str(primary.get("corridor_hub") or "").strip()
    if corridor_hub in room_set:
        if entrance_node_id and corridor_hub != entrance_node_id and (entrance_node_id, corridor_hub) not in wired_pairs:
            _wire_floorplan_edge(entrance_node_id, corridor_hub, travel_minutes=1, edge_type="hallway")
        for r_id in room_nodes:
            if (
                r_id in (entrance_node_id, corridor_hub)
                or room_parent_sub_map.get(r_id)
                or room_space_role_map.get(r_id) == "alcove"
            ):
                continue
            if not conn_adj.get(r_id):
                _wire_floorplan_edge(corridor_hub, r_id, travel_minutes=2, edge_type="door")

    # Guarantee 100% interior BFS connectivity from entrance_node_id
    if entrance_node_id and entrance_node_id in room_set:
        from collections import deque

        def _bfs_reachable(start: str) -> set[str]:
            seen_r: set[str] = {start}
            q: deque[str] = deque([start])
            while q:
                cur_r = q.popleft()
                for nb_r in conn_adj.get(cur_r, ()):
                    if nb_r not in seen_r:
                        seen_r.add(nb_r)
                        q.append(nb_r)
            return seen_r

        reached = _bfs_reachable(entrance_node_id)
        fallback_hub = corridor_hub if (corridor_hub in reached and corridor_hub in room_set) else entrance_node_id
        for r_id in room_nodes:
            if r_id not in reached:
                p_sub = room_parent_sub_map.get(r_id)
                if p_sub and p_sub in reached and p_sub in room_set:
                    ekw = _child_edge_kwargs(r_id)
                    _wire_floorplan_edge(
                        p_sub,
                        r_id,
                        travel_minutes=ekw["travel_minutes"],
                        edge_type=ekw["edge_type"],
                        sound_transmission=ekw["sound_transmission"],
                        has_sightline=ekw["has_sightline"],
                    )
                elif room_space_role_map.get(r_id) == "alcove":
                    ekw = _child_edge_kwargs(r_id)
                    _wire_floorplan_edge(
                        fallback_hub,
                        r_id,
                        travel_minutes=ekw["travel_minutes"],
                        edge_type=ekw["edge_type"],
                        sound_transmission=ekw["sound_transmission"],
                        has_sightline=ekw["has_sightline"],
                    )
                else:
                    _wire_floorplan_edge(fallback_hub, r_id, travel_minutes=2, edge_type="door")
                reached = _bfs_reachable(entrance_node_id)
                if corridor_hub in reached and corridor_hub in room_set:
                    fallback_hub = corridor_hub


def _materialize_starter_unit_if_applicable(session_id: int, scenario_key: str) -> None:
    """Eagerly materializes the player's eligible single-room starter quarters at session seed."""
    from .realty_catalog import (
        STARTER_QUARTERS_MAP,
        is_anomalous_realty_scenario,
        resolve_single_room_unit_template_id,
        resolve_starter_quarters_spec,
    )
    from .unit_templates import ensure_unit_interior_materialized

    if not is_anomalous_realty_scenario(scenario_key):
        return
    starter_unit_id = ""
    starter_props = [p for p in (db.get_player_properties(session_id) or []) if p.get("is_starter")]
    if starter_props:
        st_pid = str(starter_props[0].get("property_id") or "")
        matched = next((v for v in STARTER_QUARTERS_MAP.values() if v["property_id"] == st_pid), None)
        if matched:
            starter_unit_id = str(matched.get("bedroom_node_id") or "")
    if not starter_unit_id:
        spec = resolve_starter_quarters_spec(session_or_id=session_id)
        starter_unit_id = str(spec.get("bedroom_node_id") or "")
    if not starter_unit_id or not resolve_single_room_unit_template_id(starter_unit_id):
        return
    ensure_unit_interior_materialized(session_id, starter_unit_id, turn_number=0)


def _seed_session_spatial_graph_tx(session_id: int, scenario_key: str = "high_school_drama", char_name: str = "") -> None:
    if db.get_session_world_nodes(session_id):
        return

    from .realms import DEFAULT_REALM_RULES, PORTAL_EDGE_TYPES

    scen_data = get_scenario_seed_data(scenario_key)
    realms = list(scen_data.get("realms") or [])
    realm_portals = list(scen_data.get("realm_portals") or [])
    if not realms:
        raw_zones = list(scen_data.get("zones") or [])
        if not raw_zones:
            return
        realms = [{
            "id": f"realm_{_slugify(scenario_key or 'world')}_primary",
            "name": "World",
            "realm_kind": "world",
            "is_primary_realm": True,
            "zones": raw_zones,
        }]

    names_ctx = {
        "school_name": get_session_school_name(session_id, scenario_key) if is_school_scenario(scenario_key) else "",
        "classroom_name": get_session_classroom_name(session_id, scenario_key) if is_school_scenario(scenario_key) else "",
        "player_desk": get_session_player_desk_name(session_id, char_name=char_name) if is_school_scenario(scenario_key) else "",
        "player_house": get_session_player_house_name(session_id, char_name=char_name, scenario_key=scenario_key),
        "park_name": get_session_park_name(session_id, scenario_key) if is_school_scenario(scenario_key) else "",
        "cafe_name": get_session_cafe_name(session_id, scenario_key),
        "arcade_name": get_session_arcade_name(session_id, scenario_key),
        "commercial_name": get_session_commercial_district_name(session_id, scenario_key),
        "residential_name": get_session_residential_neighborhood_name(session_id, scenario_key),
        "ripperdoc_name": get_session_ripperdoc_name(session_id, scenario_key),
        "kingdom_name": get_session_kingdom_name(session_id, scenario_key),
        "forest_name": get_session_forest_name(session_id, scenario_key),
        "ancient_forest_name": get_session_ancient_forest_name(session_id, scenario_key),
        "mountain_name": get_session_mountain_name(session_id, scenario_key),
        "desert_name": get_session_desert_name(session_id, scenario_key),
        "swamp_name": get_session_swamp_name(session_id, scenario_key),
        "plains_name": get_session_plains_name(session_id, scenario_key),
        "harbor_name": get_session_harbor_name(session_id, scenario_key),
        "tundra_name": get_session_tundra_name(session_id, scenario_key),
        "volcano_name": get_session_volcano_name(session_id, scenario_key),
        "shadowlands_name": get_session_shadowlands_name(session_id, scenario_key),
        "caves_name": get_session_caves_name(session_id, scenario_key),
        "chasm_name": get_session_chasm_name(session_id, scenario_key),
        "dungeon_name": get_session_dungeon_name(session_id, scenario_key),
        "cyber_city": get_session_cyber_city_name(session_id, scenario_key),
        "airship_name": get_session_airship_name(session_id, scenario_key),
        "station_name": get_session_station_name(session_id),
        "seaside_name": get_session_seaside_name(session_id, scenario_key),
        "rec_park_name": get_session_recreation_park_name(session_id, scenario_key),
        "athletics_name": get_session_athletics_complex_name(session_id, scenario_key) if is_school_scenario(scenario_key) else "",
        "commons_name": get_session_student_commons_name(session_id, scenario_key) if is_school_scenario(scenario_key) else "",
        "arts_name": get_session_cultural_arts_name(session_id, scenario_key) if is_school_scenario(scenario_key) else "",
        "abandoned_name": get_session_abandoned_campus_name(session_id, scenario_key) if is_school_scenario(scenario_key) else "",
        "agency_hq_name": get_session_agency_hq_name(session_id, scenario_key),
        "agency_res_name": get_session_agency_residence_name(session_id, scenario_key),
    }

    school_name = names_ctx["school_name"]
    athletics_name = names_ctx["athletics_name"]
    commons_name = names_ctx["commons_name"]
    arts_name = names_ctx["arts_name"]
    abandoned_name = names_ctx["abandoned_name"]
    kingdom_name = names_ctx["kingdom_name"]
    ancient_forest_name = names_ctx["ancient_forest_name"]
    forest_name = names_ctx["forest_name"]
    mountain_name = names_ctx["mountain_name"]
    desert_name = names_ctx["desert_name"]
    swamp_name = names_ctx["swamp_name"]
    plains_name = names_ctx["plains_name"]
    harbor_name = names_ctx["harbor_name"]
    tundra_name = names_ctx["tundra_name"]
    volcano_name = names_ctx["volcano_name"]
    shadowlands_name = names_ctx["shadowlands_name"]
    caves_name = names_ctx["caves_name"]
    chasm_name = names_ctx["chasm_name"]
    dungeon_name = names_ctx["dungeon_name"]
    cyber_city = names_ctx["cyber_city"]
    airship_name = names_ctx["airship_name"]
    station_name = names_ctx["station_name"]
    seaside_name = names_ctx["seaside_name"]
    rec_park_name = names_ctx["rec_park_name"]
    commercial_name = names_ctx["commercial_name"]
    residential_name = names_ctx["residential_name"]

    transit_hubs: list[str] = []
    facility_entrance_map: dict[str, str] = {}
    zone_gateway_map: dict[str, str] = {}
    zone_to_realm: dict[str, str] = {}
    seeded_node_realm: dict[str, str] = {}
    seeded_realm_rules: list[tuple[str, str, dict[str, Any]]] = []

    for realm in realms:
        r_id = str(realm.get("id") or f"realm_{_slugify(realm.get('name', 'world'))}")
        r_raw_name = str(realm.get("name") or "World")
        r_name = resolve_session_location_tokens(session_id, r_raw_name, scenario_key, char_name)
        r_rules = dict(DEFAULT_REALM_RULES)
        for rk in DEFAULT_REALM_RULES:
            if rk in realm and realm[rk] is not None:
                r_rules[rk] = realm[rk]
        for extra_rk in ("npc_spillover", "demographic_policy"):
            if extra_rk in realm and realm[extra_rk] is not None:
                r_rules[extra_rk] = realm[extra_rk]
        is_hidden_r = bool(r_rules.get("is_hidden"))
        if "discovered" not in realm:
            r_rules["discovered"] = not is_hidden_r
        r_rules["started_hidden"] = is_hidden_r

        # Rule 3: REALM node strictly carries atmosphere=""
        db.save_world_node(
            session_id=session_id,
            node_id=r_id,
            parent_id=None,
            name=r_name,
            node_type="REALM",
            category="realm",
            privacy_level="public",
            is_enclosed=0,
            is_transit_hub=0,
            access_tier="open",
            curfew_start_min=None,
            curfew_end_min=None,
            atmosphere="",
            is_dynamic=0,
            state_json=r_rules,
        )
        seeded_node_realm[r_id] = r_id
        seeded_realm_rules.append((r_id, r_name, r_rules))

        r_zones = list(realm.get("zones") or [])
        if r_zones and r_rules.get("is_primary_realm", True):
            r_zones = inject_anomalous_faction_hq_facilities(r_zones, session_id=session_id, scenario_key=scenario_key)

        # Case A: Standard REALM -> ZONE -> FACILITY -> ROOM
        for zone in r_zones:
            z_id = zone.get("id") or f"zone_{_slugify(zone.get('name', 'region'))}"
            raw_zone_name = str(zone.get("name") or "World Region")
            zone_name = raw_zone_name

            if school_name and (zone_name in ("Main Academy Campus", "Main Academy Building") or z_id == "zone_school_main"):
                zone_name = school_name
            elif z_id == "zone_school_athletics" or zone_name == "School Grounds & Athletics":
                zone_name = athletics_name or "School Grounds & Athletics"
            elif z_id == "zone_school_commons" or zone_name == "Student Commons & Central Plaza":
                zone_name = commons_name or "Student Commons & Central Plaza"
            elif z_id == "zone_school_arts" or zone_name == "Cultural Arts & Student Union":
                zone_name = arts_name or "Cultural Arts & Student Union"
            elif z_id == "zone_abandoned_school" or zone_name == "Abandoned Old Campus Building":
                zone_name = abandoned_name or "Abandoned Old Campus Building"
            elif z_id in ("zone_capital_city", "zone_capital_city_isekai") or zone_name == "Capital City":
                zone_name = f"Royal Capital of {kingdom_name}"
            elif z_id in ("zone_ancient_woods", "zone_ancient_woods_isekai") or zone_name == "Ancient Woods":
                zone_name = ancient_forest_name
            elif z_id in ("zone_woodlands_forest", "zone_woodlands_forest_isekai") or zone_name == "Woodlands & Forest":
                zone_name = forest_name
            elif z_id in ("zone_mountain_range", "zone_mountain_range_isekai") or zone_name == "High Mountain Range":
                zone_name = mountain_name
            elif z_id in ("zone_desert_dunes", "zone_desert_dunes_isekai") or zone_name == "Desert Dunes & Oasis":
                zone_name = desert_name
            elif z_id in ("zone_swamp_marshes", "zone_swamp_marshes_isekai") or zone_name == "Swamp & Marshes":
                zone_name = swamp_name
            elif z_id in ("zone_central_plains", "zone_central_plains_isekai") or zone_name == "Central Farmlands & Plains":
                zone_name = plains_name
            elif z_id in ("zone_coastal_harbor", "zone_coastal_harbor_isekai") or zone_name == "Coastal Harbor Town":
                zone_name = harbor_name
            elif z_id in ("zone_frozen_tundra", "zone_frozen_tundra_isekai") or zone_name == "Frozen Snow & Tundra":
                zone_name = tundra_name
            elif z_id in ("zone_volcanic_ashlands", "zone_volcanic_ashlands_isekai") or zone_name == "Volcanic Ashlands":
                zone_name = volcano_name
            elif z_id in ("zone_cursed_shadowlands", "zone_cursed_shadowlands_isekai") or zone_name == "Cursed Shadowlands":
                zone_name = shadowlands_name
            elif z_id in ("zone_cave_network", "zone_deep_caves", "zone_deep_caves_isekai") or zone_name == "Deep Cave Network":
                zone_name = caves_name
            elif z_id in ("zone_underworld_chasm", "zone_underworld_chasm_isekai") or zone_name == "Underworld Chasm":
                zone_name = chasm_name
            elif z_id in ("zone_ancient_dungeon", "zone_ancient_dungeon_isekai") or zone_name == "Ancient Dungeon Complex":
                zone_name = dungeon_name
            elif zone_name == "City Center & Megacorp Plaza":
                zone_name = f"{cyber_city} - City Center"
            elif zone_name == "Downtown Commercial Core":
                zone_name = f"{cyber_city} - Downtown"
            elif z_id == "zone_slums_lower_wards" or zone_name == "Slums & Lower Wards":
                zone_name = f"{cyber_city} - Slums & Wards"
            elif z_id == "zone_airship_cruiser" or zone_name == "Grand Zeppelin Cruiser":
                zone_name = airship_name
            elif z_id == "zone_orbital_station" or zone_name == "Central Orbital Station":
                zone_name = station_name
            elif z_id == "zone_seaside_bay" or zone_name == "Seaside & Coastal Bay":
                zone_name = seaside_name
            elif z_id in ("zone_mountain_park", "zone_recreational_park") or zone_name in ("Recreational Mountain Park", "Recreational Park"):
                zone_name = rec_park_name
            elif z_id == "zone_commercial" or zone_name == "Commercial District" or ((z_id == "zone_downtown" or zone_name == "Downtown") and is_school_scenario(scenario_key)):
                zone_name = commercial_name
            elif z_id == "zone_residential" or zone_name == "Residential Neighborhood":
                zone_name = residential_name

            if r_id == "realm_veiled_spirit_world" and z_id in ("zone_spirit_kitsune", "zone_spirit_bunian", "zone_spirit_ghoul"):
                from .spirit_realm.folklore_spirit_naming import ensure_session_spirit_procedural_names
                _proc_names = ensure_session_spirit_procedural_names(session_id, persist_db=True, sync_world_nodes=False)
                _v_key_proc = {"zone_spirit_kitsune": "kitsune", "zone_spirit_bunian": "bunian", "zone_spirit_ghoul": "ghoul"}[z_id]
                zone_name = str((_proc_names.get(_v_key_proc) or {}).get("zone_title") or zone_name)
            elif is_urban_anomalous_scenario(scenario_key) and not z_id.startswith("zone_spirit_"):
                zone_name = get_session_urban_zone_name(session_id, z_id, zone_name, scenario_key)
            zone_name = resolve_session_location_tokens(session_id, zone_name, scenario_key, char_name)

            atmosphere = ""
            if "theme" in zone or "features" in zone:
                atmosphere = json.dumps({
                    "theme": resolve_session_location_tokens(session_id, zone.get("theme", ""), scenario_key, char_name),
                    "features": resolve_session_location_tokens(session_id, zone.get("features", ""), scenario_key, char_name),
                    "sensory": resolve_session_location_tokens(session_id, zone.get("sensory", zone.get("atmosphere", "")), scenario_key, char_name)
                })

            is_zone_hub = bool(zone.get("is_hub"))
            z_category = infer_node_category(z_id, "", raw_zone_name)
            z_access = infer_access_tier("ZONE", z_id, z_id, raw_zone_name, z_category, zone.get("access_tier", ""))
            z_curfew_start, z_curfew_end = infer_curfew_window("ZONE", z_id, z_id, raw_zone_name, z_category, zone.get("curfew_start_min"), zone.get("curfew_end_min"))
            z_state_meta = {
                k: zone[k]
                for k in (
                    "is_hidden", "discovered", "is_frontier", "is_hub",
                    "veil_village_key", "demographic_policy", "npc_spillover",
                    "venue_tags", "profile_tags", "zone_tags",
                )
                if k in zone
            }
            if z_state_meta.get("is_hidden"):
                z_state_meta.setdefault("discovered", False)
                z_state_meta["started_hidden"] = True

            db.save_world_node(
                session_id=session_id,
                node_id=z_id,
                parent_id=r_id,
                name=zone_name,
                node_type="ZONE",
                category=z_category,
                privacy_level="public",
                is_enclosed=0,
                is_transit_hub=infer_is_transit_hub("ZONE", z_id, "", raw_zone_name, is_zone_hub),
                access_tier=z_access,
                curfew_start_min=z_curfew_start,
                curfew_end_min=z_curfew_end,
                atmosphere=atmosphere,
                is_dynamic=0,
                state_json=z_state_meta if z_state_meta else None,
            )
            zone_to_realm[z_id] = r_id
            seeded_node_realm[z_id] = r_id

            zone_facility_nodes: list[str] = []
            for primary in zone.get("primary_locations") or []:
                _seed_facility_and_rooms_tx(
                    session_id=session_id,
                    parent_node_id=z_id,
                    zone_id_for_infer=z_id,
                    parent_category=z_category,
                    primary=primary,
                    scenario_key=scenario_key,
                    char_name=char_name,
                    names_ctx=names_ctx,
                    transit_hubs=transit_hubs,
                    facility_entrance_map=facility_entrance_map,
                    container_facility_nodes=zone_facility_nodes,
                    seeded_node_realm=seeded_node_realm,
                    realm_id=r_id,
                )

            is_vessel_zone = z_id in ("zone_airship_cruiser", "zone_starship_vanguard")
            if z_id == "zone_agency_hq":
                intra_fac_mins, intra_ent_mins, e_type = 3, 3, "hallway"
            elif is_vessel_zone:
                intra_fac_mins, intra_ent_mins, e_type = 3, 2, "hallway"
            else:
                intra_fac_mins, intra_ent_mins, e_type = 5, 4, "pathway"

            has_agency_hq_in_cc = (
                z_id == "zone_city_center"
                and len(zone_facility_nodes) >= 2
                and zone_facility_nodes[0] == "loc_agency_hq"
            )
            hub_fac_idx = 1 if has_agency_hq_in_cc else 0

            if has_agency_hq_in_cc:
                db.save_world_edge(session_id, zone_facility_nodes[0], zone_facility_nodes[1], travel_minutes=10, edge_type="transit")
                ent_hq = facility_entrance_map.get(zone_facility_nodes[0])
                ent_cc = facility_entrance_map.get(zone_facility_nodes[1])
                if ent_hq and ent_cc:
                    db.save_world_edge(session_id, ent_hq, ent_cc, travel_minutes=10, edge_type="transit")

            for i in range(hub_fac_idx, len(zone_facility_nodes)):
                for j in range(i + 1, len(zone_facility_nodes)):
                    if j == i + 1 or zone_facility_nodes[hub_fac_idx] in (zone_facility_nodes[i], zone_facility_nodes[j]):
                        db.save_world_edge(session_id, zone_facility_nodes[i], zone_facility_nodes[j], travel_minutes=intra_fac_mins, edge_type=e_type)
                        ent_i = facility_entrance_map.get(zone_facility_nodes[i])
                        ent_j = facility_entrance_map.get(zone_facility_nodes[j])
                        if ent_i and ent_j:
                            db.save_world_edge(session_id, ent_i, ent_j, travel_minutes=intra_ent_mins, edge_type=e_type)

            if zone_facility_nodes:
                gw_node = zone_facility_nodes[hub_fac_idx]
                zone_gateway_map[z_id] = gw_node
                if not any(f in transit_hubs for f in zone_facility_nodes):
                    transit_hubs.append(gw_node)

        # Case B: Compact REALM -> FACILITY -> ROOM (no Zone required)
        compact_facs: list[str] = []
        for primary in realm.get("primary_locations") or []:
            _seed_facility_and_rooms_tx(
                session_id=session_id,
                parent_node_id=r_id,
                zone_id_for_infer=r_id,
                parent_category="vessel" if r_rules.get("is_mobile_vessel") else "civic",
                primary=primary,
                scenario_key=scenario_key,
                char_name=char_name,
                names_ctx=names_ctx,
                transit_hubs=transit_hubs,
                facility_entrance_map=facility_entrance_map,
                container_facility_nodes=compact_facs,
                seeded_node_realm=seeded_node_realm,
                realm_id=r_id,
            )
        for i in range(len(compact_facs)):
            for j in range(i + 1, len(compact_facs)):
                if j == i + 1 or i == 0:
                    db.save_world_edge(session_id, compact_facs[i], compact_facs[j], travel_minutes=2, edge_type="hallway")
                    ent_i = facility_entrance_map.get(compact_facs[i])
                    ent_j = facility_entrance_map.get(compact_facs[j])
                    if ent_i and ent_j:
                        db.save_world_edge(session_id, ent_i, ent_j, travel_minutes=2, edge_type="hallway")

        # Case C: Pocket REALM -> ROOM (no Zone, no Facility)
        pocket_rooms: list[str] = []
        for idx, sub in enumerate(realm.get("sub_locations") or []):
            s_id = str(sub.get("id") or f"sub_{_slugify(r_id)}_{idx}")
            s_name = resolve_session_location_tokens(session_id, str(sub.get("name") or f"Chamber {idx + 1}"), scenario_key, char_name)
            s_atm = resolve_session_location_tokens(session_id, str(sub.get("sensory") or sub.get("atmosphere") or ""), scenario_key, char_name)
            s_state = {
                k: sub[k]
                for k in ("is_entrance", "is_anomalous", "props", "privacy_level", "is_enclosed", "is_hidden")
                if k in sub
            }
            if "is_entrance" not in s_state and idx == 0:
                s_state["is_entrance"] = 1
            db.save_world_node(
                session_id=session_id,
                node_id=s_id,
                parent_id=r_id,
                name=s_name,
                node_type="ROOM",
                category="anomaly",
                privacy_level=str(sub.get("privacy_level") or "public"),
                is_enclosed=int(bool(sub.get("is_enclosed", 1))),
                is_transit_hub=0,
                access_tier=str(sub.get("access_tier") or "open"),
                atmosphere=s_atm,
                is_dynamic=0,
                state_json=s_state or None,
            )
            pocket_rooms.append(s_id)
            seeded_node_realm[s_id] = r_id
        for i in range(len(pocket_rooms) - 1):
            db.save_world_edge(session_id, pocket_rooms[i], pocket_rooms[i + 1], travel_minutes=2, edge_type="hallway")

    # Connect Transit Hubs across zones using Genre-Weighted Transit Graphs
    scen_low = str(scenario_key or "").lower()
    is_urban_anomalous_graph = any(k in scen_low for k in ("anomalous", "incursion", "urban_anomalies", "urban_fantasy"))
    connected_zones: set[str] = set()

    if "zone_agency_hq" in zone_gateway_map or (is_urban_anomalous_graph and "zone_city_center" in zone_gateway_map):
        urban_district_edges = [
            # Core Hub & Inner Ring (8-16 mins)
            ("zone_agency_hq", "zone_city_center", 10),
            ("zone_agency_hq", "zone_downtown", 12),
            ("zone_agency_hq", "zone_uptown", 12),
            ("zone_city_center", "zone_downtown", 10),
            ("zone_city_center", "zone_uptown", 10),
            ("zone_city_center", "zone_low_cost_wards", 12),
            ("zone_city_center", "zone_suburbs", 15),
            ("zone_city_center", "zone_chinatown", 10),
            ("zone_city_center", "zone_seaside_beach", 16),
            # Mid-Ring Connections (10-18 mins)
            ("zone_downtown", "zone_chinatown", 8),
            ("zone_downtown", "zone_low_cost_wards", 10),
            ("zone_downtown", "zone_city_docks", 15),
            ("zone_downtown", "zone_industrial", 15),
            ("zone_downtown", "zone_seaside_beach", 14),
            ("zone_chinatown", "zone_low_cost_wards", 10),
            ("zone_low_cost_wards", "zone_industrial", 10),
            ("zone_low_cost_wards", "zone_city_docks", 15),
            ("zone_low_cost_wards", "zone_undercity", 10),
            ("zone_industrial", "zone_city_docks", 12),
            ("zone_industrial", "zone_undercity", 12),
            ("zone_industrial", "zone_airport", 15),
            ("zone_uptown", "zone_ultra_rich", 12),
            ("zone_uptown", "zone_suburbs", 12),
            ("zone_uptown", "zone_school_campus", 12),
            ("zone_uptown", "zone_university", 10),
            ("zone_university", "zone_school_campus", 10),
            ("zone_suburbs", "zone_school_campus", 10),
            # Outskirts & Nature Reserves (18-25 mins from mid-ring)
            ("zone_suburbs", "zone_seaside_beach", 18),
            ("zone_city_docks", "zone_seaside_beach", 18),
            ("zone_city_docks", "zone_airport", 15),
            ("zone_suburbs", "zone_woods_reserve", 22),
            ("zone_uptown", "zone_woods_reserve", 25),
            ("zone_chinatown", "zone_eastern_sanctuary", 12),
            ("zone_uptown", "zone_eastern_sanctuary", 15),
            ("zone_eastern_sanctuary", "zone_woods_reserve", 15),
        ]
        for z_a, z_b, mins in urban_district_edges:
            if zone_to_realm.get(z_a) != zone_to_realm.get(z_b):
                continue
            gw_a = zone_gateway_map.get(z_a) or ("loc_agency_hq" if z_a == "zone_agency_hq" else None)
            gw_b = zone_gateway_map.get(z_b) or ("loc_agency_hq" if z_b == "zone_agency_hq" else None)
            if gw_a and gw_b and gw_a != gw_b:
                db.save_world_edge(session_id, gw_a, gw_b, travel_minutes=mins, edge_type="transit")
                connected_zones.add(z_a)
                connected_zones.add(z_b)

        # Spirit Realm inter-zone topology: Dusk Confluence bridges all 3 enclaves (10m) and all 4 frontier biomes (8m),
        # plus the 4-biome frontier perimeter ring (10m) and enclave-adjacent trails (9m).
        spirit_zone_edges = [
            ("zone_spirit_kitsune", "zone_spirit_crossroads", 10, "pathway"),
            ("zone_spirit_bunian", "zone_spirit_crossroads", 10, "pathway"),
            ("zone_spirit_ghoul", "zone_spirit_crossroads", 10, "pathway"),
            ("zone_spirit_crossroads", "zone_spirit_wilds", 8, "pathway"),
            ("zone_spirit_crossroads", "zone_spirit_peaks", 8, "pathway"),
            ("zone_spirit_crossroads", "zone_spirit_mire", 8, "pathway"),
            ("zone_spirit_crossroads", "zone_spirit_boneyard", 8, "pathway"),
            ("zone_spirit_peaks", "zone_spirit_wilds", 10, "pathway"),
            ("zone_spirit_wilds", "zone_spirit_mire", 10, "pathway"),
            ("zone_spirit_mire", "zone_spirit_boneyard", 10, "pathway"),
            ("zone_spirit_boneyard", "zone_spirit_peaks", 10, "pathway"),
            ("zone_spirit_kitsune", "zone_spirit_peaks", 9, "pathway"),
            ("zone_spirit_bunian", "zone_spirit_mire", 9, "pathway"),
            ("zone_spirit_ghoul", "zone_spirit_boneyard", 9, "pathway"),
        ]
        for z_a, z_b, mins, edge_kind in spirit_zone_edges:
            if zone_to_realm.get(z_a) != "realm_veiled_spirit_world" or zone_to_realm.get(z_b) != "realm_veiled_spirit_world":
                continue
            gw_a = zone_gateway_map.get(z_a)
            gw_b = zone_gateway_map.get(z_b)
            if gw_a and gw_b and gw_a != gw_b:
                db.save_world_edge(session_id, gw_a, gw_b, travel_minutes=mins, edge_type=edge_kind)
                connected_zones.add(z_a)
                connected_zones.add(z_b)

        # Direct Mountain Shrine Funicular link from Uptown to Eastern Grand Temple inside Woods Reserve
        gw_uptown = zone_gateway_map.get("zone_uptown")
        if gw_uptown and "loc_eastern_temple" in facility_entrance_map:
            db.save_world_edge(session_id, gw_uptown, "loc_eastern_temple", travel_minutes=16, edge_type="transit")
        if "loc_hidden_kitsune_village" in facility_entrance_map and "loc_hidden_bunian_village" in facility_entrance_map:
            db.save_world_edge(
                session_id,
                "sub_kitsune_inner_plaza",
                "sub_bunian_inner_plaza",
                travel_minutes=2,
                is_locked=1,
                skill_check_type="PER",
                skill_check_dc=15,
                edge_type="leyline_spirit_passage",
            )
            db.save_world_edge(
                session_id,
                "sub_kitsune_leyline_shrine",
                "sub_bunian_orchid_spring",
                travel_minutes=2,
                is_locked=1,
                skill_check_type="PER",
                skill_check_dc=15,
                edge_type="leyline_spirit_passage",
            )
    else:
        genre_zone_edges_table: list[tuple[str, str, int, str]] = [
            # High School Drama (15-30m local & suburban rail/bus)
            ("zone_school_main", "zone_residential", 15, "transit"),
            ("zone_school_main", "zone_downtown", 15, "transit"),
            ("zone_residential", "zone_downtown", 15, "transit"),
            ("zone_downtown", "zone_seaside_bay", 25, "transit"),
            ("zone_residential", "zone_seaside_bay", 25, "transit"),
            ("zone_residential", "zone_recreational_park", 30, "transit"),
            ("zone_downtown", "zone_recreational_park", 30, "transit"),
            # Legacy High School Zone IDs (for older migrated sessions)
            ("zone_school_main", "zone_commercial", 15, "transit"),
            ("zone_residential", "zone_commercial", 15, "transit"),
            ("zone_commercial", "zone_seaside_bay", 25, "transit"),
            ("zone_residential", "zone_mountain_park", 30, "transit"),
            ("zone_commercial", "zone_mountain_park", 30, "transit"),
            # Slice of Life (15-25m urban tram/walk)
            ("zone_sol_residential", "zone_sol_shopping_arcade", 15, "transit"),
            ("zone_sol_shopping_arcade", "zone_sol_nightlife", 15, "transit"),
            ("zone_sol_shopping_arcade", "zone_sol_harbor_pier", 20, "transit"),
            ("zone_sol_nightlife", "zone_sol_harbor_pier", 15, "transit"),
            ("zone_sol_residential", "zone_sol_harbor_pier", 25, "transit"),
            # Cyberpunk (15-30m mag-lev & badlands highway)
            ("zone_city_center", "zone_downtown", 15, "transit"),
            ("zone_city_center", "zone_uptown_heights", 15, "transit"),
            ("zone_downtown", "zone_slums_lower_wards", 15, "transit"),
            ("zone_downtown", "zone_industrial_docks", 20, "transit"),
            ("zone_slums_lower_wards", "zone_industrial_docks", 15, "transit"),
            ("zone_uptown_heights", "zone_nature_reserve", 25, "transit"),
            ("zone_city_center", "zone_nature_reserve", 25, "transit"),
            ("zone_slums_lower_wards", "zone_city_outskirts", 25, "transit"),
            ("zone_industrial_docks", "zone_city_outskirts", 25, "transit"),
            ("zone_city_outskirts", "zone_rural_outpost", 30, "transit"),
            # Steampunk (10m docking mast, 15-20m steam tram, 30-40m moorland rail/cruiser)
            ("zone_airship_cruiser", "zone_clocktower_center", 10, "transit"),
            ("zone_airship_cruiser", "zone_upper_promenade", 12, "transit"),
            ("zone_airship_cruiser", "zone_rust_outskirts", 30, "transit"),
            ("zone_airship_cruiser", "zone_smog_moors", 35, "transit"),
            ("zone_clocktower_center", "zone_upper_promenade", 15, "transit"),
            ("zone_clocktower_center", "zone_boiler_foundries", 15, "transit"),
            ("zone_clocktower_center", "zone_subterranean_canals", 20, "transit"),
            ("zone_boiler_foundries", "zone_subterranean_canals", 15, "transit"),
            ("zone_boiler_foundries", "zone_rust_outskirts", 30, "transit"),
            ("zone_rust_outskirts", "zone_smog_moors", 40, "pathway"),
            # Sci-Fi (10m docking airlock, 25m orbital shuttle, 35-60m hyperspace jump)
            ("zone_starship_vanguard", "zone_orbital_station", 10, "transit"),
            ("zone_orbital_station", "zone_homeworld_capital", 25, "transit"),
            ("zone_starship_vanguard", "zone_homeworld_capital", 25, "transit"),
            ("zone_starship_vanguard", "zone_desert_planet", 35, "transit"),
            ("zone_starship_vanguard", "zone_jungle_planet", 40, "transit"),
            ("zone_starship_vanguard", "zone_ocean_planet", 40, "transit"),
            ("zone_starship_vanguard", "zone_asteroid_belt", 45, "transit"),
            ("zone_starship_vanguard", "zone_ice_planet", 50, "transit"),
            ("zone_starship_vanguard", "zone_volcanic_planet", 55, "transit"),
            ("zone_orbital_station", "zone_desert_planet", 40, "transit"),
            ("zone_orbital_station", "zone_jungle_planet", 45, "transit"),
            ("zone_orbital_station", "zone_ocean_planet", 45, "transit"),
            ("zone_orbital_station", "zone_asteroid_belt", 50, "transit"),
            ("zone_orbital_station", "zone_ice_planet", 55, "transit"),
            ("zone_orbital_station", "zone_volcanic_planet", 60, "transit"),
            # High Fantasy (60-150m overland roads & wilderness marches)
            ("zone_capital_city", "zone_central_plains", 60, "pathway"),
            ("zone_capital_city", "zone_coastal_harbor", 75, "pathway"),
            ("zone_capital_city", "zone_woodlands_forest", 75, "pathway"),
            ("zone_central_plains", "zone_woodlands_forest", 60, "pathway"),
            ("zone_central_plains", "zone_coastal_harbor", 75, "pathway"),
            ("zone_central_plains", "zone_mountain_range", 90, "pathway"),
            ("zone_woodlands_forest", "zone_ancient_woods", 90, "pathway"),
            ("zone_woodlands_forest", "zone_swamp_marshes", 90, "pathway"),
            ("zone_coastal_harbor", "zone_desert_dunes", 120, "pathway"),
            ("zone_mountain_range", "zone_cave_network", 75, "pathway"),
            ("zone_mountain_range", "zone_frozen_tundra", 120, "pathway"),
            ("zone_mountain_range", "zone_volcanic_ashlands", 120, "pathway"),
            ("zone_ancient_woods", "zone_ancient_dungeon", 90, "pathway"),
            ("zone_swamp_marshes", "zone_cursed_shadowlands", 120, "pathway"),
            ("zone_desert_dunes", "zone_volcanic_ashlands", 120, "pathway"),
            ("zone_cave_network", "zone_underworld_chasm", 120, "pathway"),
            ("zone_ancient_dungeon", "zone_cave_network", 60, "pathway"),
            ("zone_cursed_shadowlands", "zone_ancient_dungeon", 90, "pathway"),
            ("zone_cursed_shadowlands", "zone_underworld_chasm", 150, "pathway"),
            # Isekai Fantasy (60-120m guild roads & frontier marches)
            ("zone_capital_city_isekai", "zone_central_plains_isekai", 60, "pathway"),
            ("zone_capital_city_isekai", "zone_woodlands_forest_isekai", 75, "pathway"),
            ("zone_central_plains_isekai", "zone_woodlands_forest_isekai", 60, "pathway"),
            ("zone_central_plains_isekai", "zone_mountain_range_isekai", 90, "pathway"),
            ("zone_central_plains_isekai", "zone_desert_dunes_isekai", 120, "pathway"),
            ("zone_woodlands_forest_isekai", "zone_ancient_woods_isekai", 90, "pathway"),
            ("zone_ancient_woods_isekai", "zone_ancient_dungeon_isekai", 90, "pathway"),
            ("zone_mountain_range_isekai", "zone_cursed_shadowlands_isekai", 120, "pathway"),
            ("zone_cursed_shadowlands_isekai", "zone_ancient_dungeon_isekai", 90, "pathway"),
            # Dark Fantasy (60-120m cursed roads & blighted marches)
            ("zone_gallows_settlement", "zone_withered_woods", 60, "pathway"),
            ("zone_gallows_settlement", "zone_blighted_marshes", 75, "pathway"),
            ("zone_gallows_settlement", "zone_sunken_catacombs", 60, "pathway"),
            ("zone_gallows_settlement", "zone_black_citadel", 90, "pathway"),
            ("zone_withered_woods", "zone_blood_ash_crags", 120, "pathway"),
            ("zone_blighted_marshes", "zone_sunken_catacombs", 90, "pathway"),
            ("zone_black_citadel", "zone_blood_ash_crags", 120, "pathway"),
            ("zone_black_citadel", "zone_sunken_catacombs", 90, "pathway"),
            # Nuclear Post-Apocalypse (60-120m wasteland treks)
            ("zone_underground_vault", "zone_scavenger_market", 60, "pathway"),
            ("zone_underground_vault", "zone_highway_badlands", 75, "pathway"),
            ("zone_scavenger_market", "zone_highway_badlands", 60, "pathway"),
            ("zone_scavenger_market", "zone_megacity_ruins", 90, "pathway"),
            ("zone_scavenger_market", "zone_toxic_swamp", 90, "pathway"),
            ("zone_highway_badlands", "zone_raider_fortress", 90, "pathway"),
            ("zone_highway_badlands", "zone_megacity_ruins", 90, "pathway"),
            ("zone_megacity_ruins", "zone_irradiated_crater", 120, "pathway"),
            ("zone_toxic_swamp", "zone_irradiated_crater", 120, "pathway"),
        ]
        for z_a, z_b, mins, edge_kind in genre_zone_edges_table:
            if zone_to_realm.get(z_a) != zone_to_realm.get(z_b):
                continue
            gw_a = zone_gateway_map.get(z_a)
            gw_b = zone_gateway_map.get(z_b)
            if gw_a and gw_b and gw_a != gw_b:
                db.save_world_edge(session_id, gw_a, gw_b, travel_minutes=mins, edge_type=edge_kind)
                connected_zones.add(z_a)
                connected_zones.add(z_b)

    # Fallback connectivity guarantee ONLY within the same realm (never auto-wire across realms)
    is_modern_or_tech = any(
        k in scen_low
        for k in ("school", "slice_of_life", "cyberpunk", "steampunk", "sci_fi", "space", "anomalous", "urban")
    )
    fallback_mins = 25 if is_modern_or_tech else 90
    fallback_edge_type = "transit" if is_modern_or_tech else "pathway"
    zones_by_realm: dict[str, list[str]] = {}
    for z_id_item in zone_gateway_map:
        r_owner = zone_to_realm.get(z_id_item, "")
        zones_by_realm.setdefault(r_owner, []).append(z_id_item)
    for r_owner, realm_z_ids in zones_by_realm.items():
        if len(realm_z_ids) < 2:
            continue
        anchor_z = next((z for z in realm_z_ids if z in connected_zones), realm_z_ids[0])
        anchor_gw = zone_gateway_map[anchor_z]
        for z_other in realm_z_ids:
            if z_other != anchor_z and z_other not in connected_zones:
                other_gw = zone_gateway_map[z_other]
                if other_gw and other_gw != anchor_gw:
                    db.save_world_edge(session_id, anchor_gw, other_gw, travel_minutes=fallback_mins, edge_type=fallback_edge_type)

    # Explicit Cross-Realm Portal Edges
    for p_spec in realm_portals:
        u_nid = str(p_spec.get("from_node_id") or "").strip()
        v_nid = str(p_spec.get("to_node_id") or "").strip()
        p_etype = str(p_spec.get("edge_type") or "planar_portal").strip()
        if not u_nid or not v_nid or p_etype not in PORTAL_EDGE_TYPES:
            continue
        if u_nid not in seeded_node_realm or v_nid not in seeded_node_realm:
            continue
        is_bidir = int(p_spec.get("is_bidirectional", 1))
        is_locked = int(p_spec.get("is_locked", 0))
        t_mins = max(1, int(p_spec.get("travel_minutes") or 10))
        db.save_world_edge(
            session_id=session_id,
            from_node_id=u_nid,
            to_node_id=v_nid,
            travel_minutes=t_mins,
            edge_type=p_etype,
            is_bidirectional=is_bidir,
            is_locked=is_locked,
            lock_key_item=str(p_spec.get("lock_key_item") or ""),
            skill_check_type=str(p_spec.get("skill_check_type") or ""),
            skill_check_dc=int(p_spec.get("skill_check_dc") or 0),
        )
        u_realm = seeded_node_realm.get(u_nid, "")
        v_realm = seeded_node_realm.get(v_nid, "")
        is_hid_p = bool(p_spec.get("is_hidden_portal"))
        req_exp = bool(p_spec.get("require_explicit_portal_unlock"))
        v_key = str(p_spec.get("veil_village_key") or "").strip()
        sp_only = bool(p_spec.get("spirit_side_unlock_only"))
        default_icon = "⛩️" if p_etype == "leyline_spirit_passage" else ("🚀" if p_etype in ("ftl_jump", "shuttle_route") else "🌀")
        u_portal_entry = {
            "target_realm_id": v_realm,
            "label": str(p_spec.get("label") or ""),
            "icon": str(p_spec.get("icon") or default_icon),
            "is_hidden_portal": is_hid_p,
            "started_hidden_portal": is_hid_p,
            "visible_when_target_hidden": bool(p_spec.get("visible_when_target_hidden", not is_hid_p)),
            "is_locked": bool(is_locked),
        }
        if req_exp:
            u_portal_entry["require_explicit_portal_unlock"] = True
        if v_key:
            u_portal_entry["veil_village_key"] = v_key
        if sp_only:
            u_portal_entry["spirit_side_unlock_only"] = True
        u_st = db.get_world_node_state(session_id, u_nid)
        u_portals = dict(u_st.get("portals") or {})
        u_portals[v_nid] = u_portal_entry
        db.update_world_node_state(session_id, u_nid, {"portals": u_portals})
        if is_bidir:
            v_portal_entry = {
                "target_realm_id": u_realm,
                "label": str(p_spec.get("return_label") or ""),
                "icon": str(p_spec.get("icon") or default_icon),
                "is_hidden_portal": is_hid_p,
                "started_hidden_portal": is_hid_p,
                "visible_when_target_hidden": bool(p_spec.get("visible_when_target_hidden", not is_hid_p)),
                "is_locked": bool(is_locked),
            }
            if req_exp:
                v_portal_entry["require_explicit_portal_unlock"] = True
            if v_key:
                v_portal_entry["veil_village_key"] = v_key
            if sp_only:
                v_portal_entry["spirit_side_unlock_only"] = True
            v_st = db.get_world_node_state(session_id, v_nid)
            v_portals = dict(v_st.get("portals") or {})
            v_portals[u_nid] = v_portal_entry
            db.update_world_node_state(session_id, v_nid, {"portals": v_portals})

    # Mobile Vessel Initial Dock Edges
    realm_name_by_id = {r_id: r_name for r_id, r_name, _ in seeded_realm_rules}
    for r_id, r_name, r_rules in seeded_realm_rules:
        if not r_rules.get("is_mobile_vessel"):
            continue
        airlock_id = str(r_rules.get("airlock_node_id") or "").strip()
        docked_nid = str(r_rules.get("docked_node_id") or "").strip()
        docked_rid = str(r_rules.get("docked_realm_id") or "").strip()
        if not airlock_id or not docked_nid or airlock_id not in seeded_node_realm or docked_nid not in seeded_node_realm:
            continue
        db.save_world_edge(
            session_id=session_id,
            from_node_id=airlock_id,
            to_node_id=docked_nid,
            travel_minutes=5,
            edge_type="shuttle_route",
            is_bidirectional=1,
        )
        docked_r_name = realm_name_by_id.get(docked_rid, docked_rid)
        a_st = db.get_world_node_state(session_id, airlock_id)
        a_portals = dict(a_st.get("portals") or {})
        a_portals[docked_nid] = {
            "target_realm_id": docked_rid,
            "label": f"🚀 Disembark to {docked_r_name}",
            "icon": "🚀",
            "is_hidden_portal": False,
        }
        db.update_world_node_state(session_id, airlock_id, {"portals": a_portals})
        d_st = db.get_world_node_state(session_id, docked_nid)
        d_portals = dict(d_st.get("portals") or {})
        d_portals[airlock_id] = {
            "target_realm_id": r_id,
            "label": f"🚀 Board {r_name}",
            "icon": "🚀",
            "is_hidden_portal": False,
        }
        db.update_world_node_state(session_id, docked_nid, {"portals": d_portals})

    _materialize_starter_unit_if_applicable(session_id, scenario_key)
    try:
        db.ensure_session_patron_dwellings_seeded(session_id, scenario_key)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass


def migrate_session_to_spatial_graph(session_id: int) -> dict[str, Any]:
    """
    Migrates a single session's legacy string location, active quest waypoints,
    and phone appointments into the spatial graph model.
    """
    with db.get_conn() as conn:
        s_row = conn.execute("SELECT id, scenario, current_location, current_node_id FROM sessions WHERE id=?", (session_id,)).fetchone()
        if not s_row:
            return {"status": "not_found", "session_id": session_id}

    scenario_key = s_row["scenario"] or "high_school_drama"
    db.set_session_schema_epoch(session_id, 2)
    ensure_session_spatial_graph_seeded(session_id, scenario_key=scenario_key)
    from .realms import ensure_default_realm_wrapper
    ensure_default_realm_wrapper(session_id, scenario_key)

    nodes = db.get_session_world_nodes(session_id)
    if not nodes:
        return {"status": "no_nodes", "session_id": session_id}

    curr_loc_str = str(s_row["current_location"] or "").strip()
    target_node = None

    # Parse tiers from curr_loc_str
    parts = [p.strip() for p in re.split(r"\s*(?:➔|->|>)\s*", curr_loc_str) if p.strip()]
    leaf_name = parts[-1].lower() if parts else ""
    primary_name = parts[1].lower() if len(parts) >= 2 else (parts[0].lower() if parts else "")
    zone_name = parts[0].lower() if parts else ""

    # 1. Exact match on leaf name among ROOM nodes (skip generic "main area")
    room_nodes = [n for n in nodes if n["node_type"] == "ROOM"]
    if leaf_name and leaf_name not in ("main area", "area", "main"):
        for rn in room_nodes:
            if rn["name"].lower() == leaf_name:
                target_node = rn
                break

    # 1b. Legacy 3-part string where middle tier (primary_name) is now a ROOM node and leaf is a prop
    if not target_node and primary_name:
        for rn in room_nodes:
            if rn["name"].lower() == primary_name:
                target_node = rn
                break
        if not target_node and "homeroom" in primary_name:
            target_node = next((rn for rn in room_nodes if rn["node_id"] == "loc_homeroom"), None)

    # 2. Match on primary name among FACILITY nodes
    if not target_node and primary_name:
        fac_nodes = [n for n in nodes if n["node_type"] == "FACILITY"]
        for fn in fac_nodes:
            if fn["name"].lower() == primary_name:
                ent_room = next((rn for rn in room_nodes if rn["parent_id"] == fn["node_id"] and is_entrance_sublocation(rn["name"])), None)
                child_room = ent_room or next((rn for rn in room_nodes if rn["parent_id"] == fn["node_id"]), None)
                target_node = child_room or fn
                break

    # 3. Fallback: match any node by name containment
    if not target_node and leaf_name:
        for n in nodes:
            if leaf_name in n["name"].lower() or n["name"].lower() in leaf_name:
                target_node = n
                break

    # Default to first room node or starting node
    if not target_node:
        target_node = room_nodes[0] if room_nodes else nodes[0]

    current_node_id = target_node["node_id"]

    # Update session pointer
    with db.get_conn() as conn:
        conn.execute(
            "UPDATE sessions SET current_node_id=?, focal_point='', schema_epoch=2 WHERE id=?",
            (current_node_id, session_id)
        )

        # Migrate quest waypoints target_node_id
        wps = conn.execute("SELECT id, target_location FROM quest_waypoints WHERE session_id=?", (session_id,)).fetchall()
        for wp in wps:
            wp_target = str(wp["target_location"] or "").strip()
            wp_parts = [p.strip() for p in re.split(r"\s*(?:➔|->|>)\s*", wp_target) if p.strip()]
            wp_leaf = wp_parts[-1].lower() if wp_parts else ""
            wp_prim = wp_parts[1].lower() if len(wp_parts) >= 2 else (wp_parts[0].lower() if wp_parts else "")

            matched_wp_node = None
            for n in nodes:
                n_low = n["name"].lower()
                if wp_leaf and n_low == wp_leaf:
                    matched_wp_node = n["node_id"]
                    break
                if wp_prim and n_low == wp_prim:
                    matched_wp_node = n["node_id"]
                    break
            if not matched_wp_node and wp_prim:
                for n in nodes:
                    if wp_prim in n["name"].lower() or n["name"].lower() in wp_prim:
                        matched_wp_node = n["node_id"]
                        break
            if matched_wp_node:
                conn.execute("UPDATE quest_waypoints SET target_node_id=? WHERE id=?", (matched_wp_node, wp["id"]))

        # Migrate rendezvous commitments target_node_id
        appts = conn.execute(
            "SELECT id, target_location FROM commitments_ledger WHERE session_id=? AND commitment_type='rendezvous'",
            (session_id,),
        ).fetchall()
        for a in appts:
            a_loc = str(a["target_location"] or "").strip()
            a_parts = [p.strip() for p in re.split(r"\s*(?:➔|->|>)\s*", a_loc) if p.strip()]
            a_leaf = a_parts[-1].lower() if a_parts else ""
            a_prim = a_parts[1].lower() if len(a_parts) >= 2 else (a_parts[0].lower() if a_parts else "")

            matched_a_node = None
            for n in nodes:
                n_low = n["name"].lower()
                if a_leaf and n_low == a_leaf:
                    matched_a_node = n["node_id"]
                    break
                if a_prim and n_low == a_prim:
                    matched_a_node = n["node_id"]
                    break
            if matched_a_node:
                conn.execute("UPDATE commitments_ledger SET target_node_id=? WHERE id=?", (matched_a_node, a["id"]))

    return {
        "status": "migrated",
        "session_id": session_id,
        "current_node_id": current_node_id,
        "node_name": target_node["name"],
        "node_type": target_node["node_type"]
    }


def migrate_all_active_sessions_to_spatial_graph() -> list[dict[str, Any]]:
    """Migrates all active sessions in SQLite to the spatial graph model."""
    results = []
    with db.get_conn() as conn:
        sessions = conn.execute("SELECT id FROM sessions").fetchall()
    for s in sessions:
        res = migrate_session_to_spatial_graph(s["id"])
        results.append(res)
    return results


def resolve_hierarchy_to_node_id(
    session_id: int,
    zone_name: str = "",
    primary_name: str = "",
    sub_name: str = "",
    scen_key: str = "high_school_drama",
    char_name: str = ""
) -> str | None:
    """
    Resolves a tiered location hierarchy into its corresponding spatial graph node_id.
    Delegates to db.resolve_node_id_from_location.
    """
    loc_parts = [p for p in (zone_name, primary_name, sub_name) if p and p != "Main Area"]
    loc_str = " ➔ ".join(loc_parts) if loc_parts else (primary_name or zone_name)
    return db.resolve_node_id_from_location(session_id, loc_str)

