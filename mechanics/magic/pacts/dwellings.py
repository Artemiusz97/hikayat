"""Pure Layer-2 Patron dwelling specs, isolated containment chambers, and tithe venue gates.

Belongs here: canonical dwelling node IDs, containment chamber blueprints for all 6 faction
vaults plus Freelancer/Student intake wings, Crimson Auction weekly cage assignments, and
per-patron tithe venue eligibility evaluation.
Does not belong here: SQLite queries (`db/`), NPC staging (`game_engine/`), or routes (`api/`).
"""
from __future__ import annotations

import hashlib
import random
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

# Weekly rotating auction lots (filtered by scenario tags so NSFW patrons never enter SFW runs).
AUCTION_CAGE_IDS: Tuple[str, ...] = (
    "sub_auction_cage_1",
    "sub_auction_cage_2",
    "sub_auction_cage_3",
    "sub_auction_cage_4",
)

# Parent chamber containers -> isolated child chambers (privacy_level="private", no_ambient_npcs=True).
# Each entry uses atmospheric non-spoiler room names; Patron identity is revealed only upon visiting.
CONTAINMENT_CHAMBER_SPECS: Tuple[Dict[str, Any], ...] = (
    # Public Agency Containment Sector (`loc_hq_containment_sector`)
    {
        "node_id": "sub_hq_cell_ocular",
        "parent_node_id": "loc_hq_containment_sector",
        "name": "Containment Cell 01 — Ocular Ward",
        "patron_id": "patron_ocular_phenomenon",
        "faction_gate": "public_agency",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Lead-Glass Observation Window", "Optical Dimmer Switch", "Steel Interrogation Stool", "Warded Intercom"],
    },
    {
        "node_id": "sub_hq_cell_hound",
        "parent_node_id": "loc_hq_containment_sector",
        "name": "Containment Cell 02 — Shadow Kennel",
        "patron_id": "patron_guillotine_hound",
        "faction_gate": "public_agency",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Heavy Anchor Chain", "Reinforced Viewing Slit", "Chilled Meat Hatch", "Silver-Salt Line"],
    },
    {
        "node_id": "sub_hq_cell_iron_nail",
        "parent_node_id": "loc_hq_containment_sector",
        "name": "Containment Cell 03 — Iron Reliquary",
        "patron_id": "patron_iron_nail_curator",
        "faction_gate": "public_agency",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Pinned Evidence Wall", "Cold-Iron Barrier Glass", "Brass Label Drawer", "Silent Bell"],
    },
    {
        "node_id": "sub_hq_cell_dead_air",
        "parent_node_id": "loc_hq_containment_sector",
        "name": "Containment Cell 04 — Faraday Booth",
        "patron_id": "patron_dead_air_fiend",
        "faction_gate": "public_agency",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Dead Radio Console", "Acoustic Foam Walls", "Copper Mesh Door", "Static Oscilloscope"],
    },
    {
        "node_id": "sub_hq_cell_dullahan",
        "parent_node_id": "loc_hq_containment_sector",
        "name": "Containment Cell 05 — Iron Threshold",
        "patron_id": "folk_patron_dullahan",
        "faction_gate": "public_agency",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Cold-Iron Threshold Bar", "Tallied Ledger Stand", "Lantern Hook", "Reinforced Glass"],
    },
    # Monastic Order Reliquary Vault (`sub_et_sealed_reliquary_vault`)
    {
        "node_id": "sub_et_cell_white_incense",
        "parent_node_id": "sub_et_sealed_reliquary_vault",
        "name": "Reliquary Chamber I — White Ash Seal",
        "patron_id": "patron_white_incense_sovereign",
        "faction_gate": "monastic_order",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["White Incense Brazier", "Ofuda-Lined Lattice", "Cedar Kneeling Mat", "Bronze Offering Tray"],
    },
    {
        "node_id": "sub_et_cell_tengu",
        "parent_node_id": "sub_et_sealed_reliquary_vault",
        "name": "Reliquary Chamber II — Gale Loft",
        "patron_id": "patron_severed_gale_tengu",
        "faction_gate": "monastic_order",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Wind-Chiming Beam", "Cedar Sword Rack", "Red Cord Barrier", "Incense Burner"],
    },
    {
        "node_id": "sub_et_cell_bronze_bell",
        "parent_node_id": "sub_et_sealed_reliquary_vault",
        "name": "Reliquary Chamber III — Mute Belfry",
        "patron_id": "patron_weeping_bronze_bell",
        "faction_gate": "monastic_order",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Cracked Bronze Bell", "Rope Binding Seals", "Damp Stone Floor", "Low Candle Stand"],
    },
    {
        "node_id": "sub_et_cell_yuki_onna",
        "parent_node_id": "sub_et_sealed_reliquary_vault",
        "name": "Reliquary Chamber IV — Frost Screen",
        "patron_id": "folk_patron_yuki_onna",
        "faction_gate": "monastic_order",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Frosted Shoji Screen", "Hoarfrost Floor Stones", "Unlit Brazier", "Blue Talisman Strip"],
    },
    {
        "node_id": "sub_et_cell_huli_jing",
        "parent_node_id": "sub_et_sealed_reliquary_vault",
        "name": "Reliquary Chamber V — Ink Study",
        "patron_id": "folk_patron_huli_jing",
        "faction_gate": "monastic_order",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Lacquer Scroll Chest", "Seal-Marked Sliding Door", "Tea Bowl Alcove", "Calligraphy Desk"],
    },
    {
        "node_id": "sub_et_cell_leshy",
        "parent_node_id": "sub_et_sealed_reliquary_vault",
        "name": "Reliquary Chamber VI — Root Shrine",
        "patron_id": "folk_patron_leshy",
        "faction_gate": "monastic_order",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Mossy Boundary Stones", "Cedar Root Alcove", "Wooden Offering Dish", "Braided Straw Rope"],
    },
    {
        "node_id": "sub_et_cell_onsen_siren",
        "parent_node_id": "sub_et_sealed_reliquary_vault",
        "name": "Reliquary Chamber VII — Steam Cistern",
        "patron_id": "patron_midnight_onsen_siren",
        "faction_gate": "monastic_order",
        "is_containment_chamber": True,
        "required_tags": ["nsfw"],
        "props": ["Warm Mineral Basin", "Hinoki Lattice Screen", "Salt Dish", "Fogged Viewing Glass"],
    },
    # Private Agency #1 Vault (`sub_priv1_vault`)
    {
        "node_id": "sub_priv1_cell_mammon",
        "parent_node_id": "sub_priv1_vault",
        "name": "Cryo-Bay A — Ledger Vault",
        "patron_id": "patron_mammon_9",
        "faction_gate": "private_agency_1",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Biometric Terminal", "Brushed Gold Plaque", "Frosted Glass Cylinder", "Ticking Credit Meter"],
    },
    {
        "node_id": "sub_priv1_cell_sarcophagus",
        "parent_node_id": "sub_priv1_vault",
        "name": "Cryo-Bay B — Zero-Kelvin Vault",
        "patron_id": "patron_zero_kelvin_sarcophagus",
        "faction_gate": "private_agency_1",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Cryo-Stasis Casket", "Frost-Rimed Glass", "Thermal Sensor Array", "Emergency Release Lever"],
    },
    {
        "node_id": "sub_priv1_cell_djinn",
        "parent_node_id": "sub_priv1_vault",
        "name": "Cryo-Bay C — Brass Vessel Safe",
        "patron_id": "folk_patron_smokeless_djinn",
        "faction_gate": "private_agency_1",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Engraved Brass Vessel", "Heat-Shielded Pedestal", "Contract Scanner", "Pressure Gauge"],
    },
    # Private Agency #2 Vault (`sub_priv2_vault`)
    {
        "node_id": "sub_priv2_cell_recoil",
        "parent_node_id": "sub_priv2_vault",
        "name": "Evidence Cell A — Brass Locker",
        "patron_id": "patron_recoil_graft",
        "faction_gate": "private_agency_2",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Reinforced Munitions Crate", "Lead-Glass Partition", "Copper Grounding Strap", "Shell-Casing Tray"],
    },
    {
        "node_id": "sub_priv2_cell_hantu_raya",
        "parent_node_id": "sub_priv2_vault",
        "name": "Evidence Cell B — Heavy Ward",
        "patron_id": "folk_patron_hantu_raya",
        "faction_gate": "private_agency_2",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Warded Iron Ring", "Brass Offering Bowl", "Talisman Chalk Border", "Thick Glass Wall"],
    },
    {
        "node_id": "sub_priv2_cell_toyol",
        "parent_node_id": "sub_priv2_vault",
        "name": "Evidence Cell C — Sealed Jar Safe",
        "patron_id": "folk_patron_toyol",
        "faction_gate": "private_agency_2",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Wax-Sealed Glass Jar", "Tiny Brass Bell", "Small Tray of Marbles", "Salt Ring"],
    },
    # Cult Holding Cells (`sub_cult_cells`)
    {
        "node_id": "sub_cult_cell_choir",
        "parent_node_id": "sub_cult_cells",
        "name": "Holding Cell I — Whispering Grate",
        "patron_id": "patron_hollow_choir_worm",
        "faction_gate": "cult_faction",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Rune-Barred Cage", "Black Wax Candles", "Salt Circle", "Echoing Drain"],
    },
    {
        "node_id": "sub_cult_cell_pontianak",
        "parent_node_id": "sub_cult_cells",
        "name": "Holding Cell II — Iron-Nail Alcove",
        "patron_id": "folk_patron_pontianak",
        "faction_gate": "cult_faction",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Cold-Iron Spike Rack", "Withered Frangipani Dish", "Shackle Chain", "Low Lamp"],
    },
    {
        "node_id": "sub_cult_cell_leanan",
        "parent_node_id": "sub_cult_cells",
        "name": "Holding Cell III — Thorn Circle",
        "patron_id": "folk_patron_leanan_sidhe",
        "faction_gate": "cult_faction",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Dried Hawthorn Wreath", "Ink-Stained Parchment", "Tallow Candle", "Iron Threshold"],
    },
    {
        "node_id": "sub_cult_cell_fever_muse",
        "parent_node_id": "sub_cult_cells",
        "name": "Holding Cell IV — Velvet Censers",
        "patron_id": "patron_fever_dream_muse",
        "faction_gate": "cult_faction",
        "is_containment_chamber": True,
        "required_tags": ["nsfw"],
        "props": ["Perfumed Censer", "Crimson Silk Curtains", "Chalk Sigil", "Warm Brazier"],
    },
    # Syndicate Holding Pens (`sub_synd_pens`)
    {
        "node_id": "sub_synd_pen_lye_fog",
        "parent_node_id": "sub_synd_pens",
        "name": "Holding Pen A — Bleach Chamber",
        "patron_id": "patron_lye_fog_cleaner",
        "faction_gate": "clandestine_faction",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Stainless Wash Drain", "Frosted Observation Glass", "Ventilation Scrubber", "Steel Lockbox"],
    },
    {
        "node_id": "sub_synd_pen_silk_shackle",
        "parent_node_id": "sub_synd_pens",
        "name": "Holding Pen B — Crimson Cage",
        "patron_id": "patron_silk_shackle_sovereign",
        "faction_gate": "clandestine_faction",
        "is_containment_chamber": True,
        "required_tags": ["nsfw"],
        "props": ["Weighted Silk Cords", "Black Iron Bars", "Velvet Floor Runner", "Brass Bell"],
    },
    # Crimson Auction Weekly Rotating Cages (`sub_auction_holding`)
    {
        "node_id": "sub_auction_cage_1",
        "parent_node_id": "sub_auction_holding",
        "name": "Auction Cage I",
        "patron_id": "",
        "auction_cage_slot": 0,
        "faction_gate": "",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Gilded Containment Bars", "Lot Number Plaque", "Warding Glass", "Bid Intercom"],
    },
    {
        "node_id": "sub_auction_cage_2",
        "parent_node_id": "sub_auction_holding",
        "name": "Auction Cage II",
        "patron_id": "",
        "auction_cage_slot": 1,
        "faction_gate": "",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Gilded Containment Bars", "Lot Number Plaque", "Warding Glass", "Bid Intercom"],
    },
    {
        "node_id": "sub_auction_cage_3",
        "parent_node_id": "sub_auction_holding",
        "name": "Auction Cage III",
        "patron_id": "",
        "auction_cage_slot": 2,
        "faction_gate": "",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Gilded Containment Bars", "Lot Number Plaque", "Warding Glass", "Bid Intercom"],
    },
    {
        "node_id": "sub_auction_cage_4",
        "parent_node_id": "sub_auction_holding",
        "name": "Auction Cage IV",
        "patron_id": "",
        "auction_cage_slot": 3,
        "faction_gate": "",
        "is_containment_chamber": True,
        "required_tags": [],
        "props": ["Gilded Containment Bars", "Lot Number Plaque", "Warding Glass", "Bid Intercom"],
    },
)

# Standalone intake wings for captured procedural sapient anomalies belonging to Freelancers or Students.
INTAKE_WING_SPECS: Tuple[Dict[str, Any], ...] = (
    {
        "node_id": "loc_hq_freelancer_intake",
        "parent_node_id": "loc_agency_hq",
        "name": "Freelancer Intake Vault Wing",
        "category": "restricted_facility",
        "space_role": "wing",
        "privacy_level": "private",
        "scenarios": "incursions",
        "props": ["Bonded Intake Terminal", "Temporary Glass Cells", "Independent Permit Reader", "Salt Barrier Strip"],
    },
    {
        "node_id": "sub_occult_warded_alcove",
        "parent_node_id": "loc_old_storage_3b",
        "name": "Warded Vessel Alcove",
        "category": "clubroom",
        "space_role": "wing",
        "privacy_level": "private",
        "scenarios": "high_school",
        "props": ["Talisman-Sealed Cabinet", "Chalk Circle Floor", "Incense Dish", "Padlocked Curtain"],
    },
)

# Wild, campus-mystery, and spirit-realm isolated Patron dwellings (existing rooms tagged as dwellings).
WILD_DWELLING_ASSIGNMENTS: Dict[str, Dict[str, Any]] = {
    "sub_mirror_washroom": {
        "patron_id": "patron_13th_step_mirror_double",
        "is_patron_dwelling": True,
        "no_ambient_npcs": True,
        "is_containment_chamber": False,
    },
    "sub_clock_tower_gears": {
        "patron_id": "patron_1540_clocktower_fiend",
        "is_patron_dwelling": True,
        "no_ambient_npcs": True,
        "is_containment_chamber": False,
    },
    "sub_old_storage_3b": {
        "patron_id": "patron_arterial_stitch_nurse",
        "is_patron_dwelling": True,
        "no_ambient_npcs": True,
        "is_containment_chamber": False,
    },
    "sub_hosp_isolation_cell_1309": {
        "patron_id": "patron_arterial_stitch_nurse",
        "is_patron_dwelling": True,
        "no_ambient_npcs": True,
        "is_containment_chamber": True,
    },
    "sub_uc_black_font": {
        "patron_id": "patron_hollow_choir_worm",
        "is_patron_dwelling": True,
        "no_ambient_npcs": True,
        "is_containment_chamber": False,
    },
    "sub_silo_cooling_pool": {
        "patron_id": "patron_zero_kelvin_sarcophagus",
        "is_patron_dwelling": True,
        "no_ambient_npcs": True,
        "is_containment_chamber": False,
    },
    "sub_kitsune_leyline_shrine": {
        "patron_id": "folk_patron_kitsune",
        "is_patron_dwelling": True,
        "no_ambient_npcs": True,
        "is_containment_chamber": False,
    },
}

# Explicit tithe venue groups & human-readable allowed-location labels.
TITHE_VENUE_GROUPS: Dict[str, Dict[str, Any]] = {
    "shrine_altar": {
        "label": "a Shrine, Pagoda, Altar, Quarters, or the Patron's dwelling",
        "tokens": (
            "shrine", "temple", "pagoda", "sanctuary", "altar", "chapel", "cloister",
            "sanctum", "home", "bedroom", "dorm", "apartment", "residence", "quarters",
            "safehouse", "villa", "leyline", "inari", "meditation", "occult_clubroom",
            "warded_alcove",
        ),
    },
    "bathhouse_private": {
        "label": "an Onsen, Bathhouse, Private Quarters, or the Patron's dwelling",
        "tokens": (
            "onsen", "bath", "spa", "rotenburo", "shower", "washroom", "bedroom",
            "home", "dorm", "apartment", "residence", "quarters", "suite", "villa",
            "safehouse", "cistern",
        ),
    },
    "sanctuary_vault": {
        "label": "a Sanctuary, Containment Vault, Quarters, or the Patron's dwelling",
        "tokens": (
            "home", "bedroom", "dorm", "apartment", "residence", "house", "quarters",
            "safehouse", "shrine", "temple", "pagoda", "sanctuary", "chapel", "altar",
            "meditation", "hq", "headquarters", "lounge", "infirmary", "clinic",
            "medical", "vault", "clubroom", "apotheca", "cloister", "sanctum",
            "containment", "cell", "pen", "cage", "intake", "alcove",
        ),
    },
    "sanctuary_only": {
        "label": "a Sanctuary, Shrine, Quarters, or the Patron's dwelling",
        "tokens": (
            "home", "bedroom", "dorm", "apartment", "residence", "house", "quarters",
            "safehouse", "shrine", "temple", "pagoda", "sanctuary", "chapel", "altar",
            "meditation", "hq", "headquarters", "lounge", "infirmary", "clinic",
            "medical", "vault", "clubroom", "apotheca", "cloister", "sanctum",
            "containment", "cell", "pen", "cage", "intake", "alcove",
        ),
    },
    "anywhere_non_combat": {
        "label": "anywhere outside active combat",
        "tokens": (),
    },
}

# Explicit Patron -> tithe_venue_group overrides (otherwise derived from category/tithe/pool).
PATRON_TITHE_VENUE_OVERRIDE: Dict[str, str] = {
    "patron_mammon_9": "anywhere_non_combat",
    "patron_white_incense_sovereign": "shrine_altar",
    "patron_severed_gale_tengu": "shrine_altar",
    "patron_weeping_bronze_bell": "shrine_altar",
    "patron_midnight_onsen_siren": "bathhouse_private",
    "patron_fever_dream_muse": "bathhouse_private",
    "patron_guillotine_hound": "sanctuary_vault",
    "patron_hollow_choir_worm": "sanctuary_vault",
    "folk_patron_kitsune": "shrine_altar",
    "folk_patron_hantu_raya": "shrine_altar",
    "folk_patron_toyol": "sanctuary_vault",
    "folk_patron_pontianak": "shrine_altar",
    "folk_patron_leshy": "shrine_altar",
    "folk_patron_leanan_sidhe": "shrine_altar",
}

# Parent container node IDs whose direct patron chambers inherit faction access locks.
VAULT_PARENT_NODE_IDS: Tuple[str, ...] = (
    "loc_hq_containment_sector",
    "sub_et_sealed_reliquary_vault",
    "sub_priv1_vault",
    "sub_priv2_vault",
    "sub_cult_cells",
    "sub_synd_pens",
    "sub_auction_holding",
)

# Canonical faction vault parent for captured procedural sapient anomalies.
FACTION_CAPTURE_PARENT_MAP: Dict[str, str] = {
    "public_agency": "loc_hq_containment_sector",
    "monastic_order": "sub_et_sealed_reliquary_vault",
    "private_agency_1": "sub_priv1_vault",
    "private_agency_2": "sub_priv2_vault",
    "cult_faction": "sub_cult_cells",
    "clandestine_faction": "sub_synd_pens",
}


def get_chamber_specs_for_scenario(
    scenario_or_key: Any = None,
    *,
    is_nsfw: Optional[bool] = None,
) -> List[Dict[str, Any]]:
    """Return isolated containment chamber blueprints allowed under the active scenario tags."""
    from content.scenario_data import has_tag

    allow_nsfw = bool(is_nsfw) if is_nsfw is not None else bool(scenario_or_key and has_tag(scenario_or_key, "nsfw"))
    out: List[Dict[str, Any]] = []
    for spec in CONTAINMENT_CHAMBER_SPECS:
        reqs = [str(t).strip().lower() for t in (spec.get("required_tags") or []) if t]
        if "nsfw" in reqs and not allow_nsfw:
            continue
        out.append(dict(spec))
    return out


def get_chamber_spec_by_node_id(node_id: str) -> Optional[Dict[str, Any]]:
    """Look up a static containment chamber spec by `node_id`."""
    nid = str(node_id or "").strip()
    if not nid:
        return None
    for spec in CONTAINMENT_CHAMBER_SPECS:
        if spec["node_id"] == nid:
            return dict(spec)
    return None


def get_primary_dwelling_node_ids_for_patron(patron_id: str, *, scenario_or_key: Any = None) -> List[str]:
    """Return canonical isolated dwelling / chamber node IDs housing `patron_id`."""
    pid = str(patron_id or "").strip()
    if not pid:
        return []
    found: List[str] = []
    for spec in get_chamber_specs_for_scenario(scenario_or_key):
        if spec.get("patron_id") == pid and spec["node_id"] not in found:
            found.append(spec["node_id"])
    for nid, meta in WILD_DWELLING_ASSIGNMENTS.items():
        if meta.get("patron_id") == pid and nid not in found:
            found.append(nid)
    return found


def resolve_weekly_auction_cage_patron_id(
    session_id: int,
    current_day: int,
    cage_slot: int,
    rotation_pool: Sequence[str],
) -> str:
    """Deterministically assign at most one rotating Patron ID to a Crimson Auction holding cage."""
    pool = [str(pid).strip() for pid in (rotation_pool or ()) if str(pid).strip()]
    if not pool or cage_slot < 0 or cage_slot >= len(AUCTION_CAGE_IDS):
        return ""
    week_idx = max(1, int(current_day or 1)) // 7
    digest = hashlib.sha256(f"bm_cage:{int(session_id or 0)}:{week_idx}".encode("utf-8", errors="ignore")).hexdigest()
    rng = random.Random(int(digest[:12], 16))
    picks = rng.sample(pool, min(len(pool), len(AUCTION_CAGE_IDS)))
    return picks[cage_slot] if cage_slot < len(picks) else ""


def resolve_patron_tithe_venue_group(patron: Mapping[str, Any] | None) -> str:
    """Determine the tithe/commune venue group key for `patron`."""
    if not isinstance(patron, Mapping):
        return "sanctuary_only"
    pid = str(patron.get("patron_id") or "").strip()
    explicit = str(patron.get("tithe_venue_group") or "").strip().lower()
    if explicit in TITHE_VENUE_GROUPS:
        return explicit
    if pid in PATRON_TITHE_VENUE_OVERRIDE:
        return PATRON_TITHE_VENUE_OVERRIDE[pid]
    costs = patron.get("costs") if isinstance(patron.get("costs"), Mapping) else {}
    tithe = costs.get("tithe")
    if not isinstance(tithe, Mapping) or not tithe.get("interval_days"):
        return "sanctuary_only"
    if str(patron.get("source_pool") or "").strip().lower() == "folklore":
        return "shrine_altar"
    cat = str(patron.get("category") or "").strip().lower()
    if cat == "shrine_pagoda":
        return "shrine_altar"
    if cat == "nsfw_desire":
        return "bathhouse_private"
    return "sanctuary_vault"


def evaluate_patron_tithe_venue(
    patron: Mapping[str, Any] | None,
    session: Mapping[str, Any] | None,
    *,
    dwelling_node_ids: Sequence[str] = (),
) -> Dict[str, Any]:
    """Evaluate whether the player's current location can pay tithe or commune with `patron`."""
    group_key = resolve_patron_tithe_venue_group(patron)
    group_cfg = TITHE_VENUE_GROUPS.get(group_key) or TITHE_VENUE_GROUPS["sanctuary_only"]
    allowed_label = str(group_cfg["label"])

    if not isinstance(session, Mapping):
        return {
            "eligible": False,
            "venue_group": group_key,
            "allowed_places_label": allowed_label,
            "reason": f"Requires {allowed_label}.",
            "at_own_dwelling": False,
        }

    enemies = [
        e for e in (session.get("nearby_enemies") or ())
        if isinstance(e, Mapping) and int(e.get("hp", 0) or 0) > 0
    ]
    if enemies:
        return {
            "eligible": False,
            "venue_group": group_key,
            "allowed_places_label": allowed_label,
            "reason": "Cannot commune during active combat.",
            "at_own_dwelling": False,
        }

    curr_nid = str(session.get("current_node_id") or "").strip()
    pid = str((patron or {}).get("patron_id") or "").strip()
    own_nids = set(str(x).strip() for x in (dwelling_node_ids or ()) if x)
    if pid:
        own_nids.update(get_primary_dwelling_node_ids_for_patron(pid))
    at_own_dwelling = bool(curr_nid and curr_nid in own_nids)

    if at_own_dwelling or group_key == "anywhere_non_combat":
        return {
            "eligible": True,
            "venue_group": group_key,
            "allowed_places_label": allowed_label,
            "reason": "",
            "at_own_dwelling": at_own_dwelling,
        }

    loc_corpus = " ".join(
        str(session.get(k) or "")
        for k in ("current_node_id", "current_location", "location", "focal_point")
    ).strip().lower()
    if not loc_corpus:
        return {
            "eligible": True,
            "venue_group": group_key,
            "allowed_places_label": allowed_label,
            "reason": "",
            "at_own_dwelling": False,
        }

    tokens = group_cfg.get("tokens") or ()
    matched = any(
        bool(re.search(rf"(?<![a-z0-9]){re.escape(str(tok).lower())}(?![a-z0-9])", loc_corpus))
        for tok in tokens
        if tok
    )
    return {
        "eligible": matched,
        "venue_group": group_key,
        "allowed_places_label": allowed_label,
        "reason": "" if matched else f"Requires {allowed_label}.",
        "at_own_dwelling": False,
    }


def resolve_capture_vault_parent_id(
    faction_archetype_key: str,
    *,
    scenario_or_key: Any = None,
) -> str:
    """Return the isolated vault wing node ID for storing a newly captured procedural sapient anomaly."""
    from content.scenario_data import is_anomalous_high_school_scenario

    arch = str(faction_archetype_key or "").strip().lower()
    if arch in FACTION_CAPTURE_PARENT_MAP:
        return FACTION_CAPTURE_PARENT_MAP[arch]
    if is_anomalous_high_school_scenario(scenario_or_key):
        return "sub_occult_warded_alcove"
    return "loc_hq_freelancer_intake"
