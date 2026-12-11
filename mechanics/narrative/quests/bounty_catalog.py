"""Bounty archetype taxonomies, quest-type icon mappings, prompt schemas, and client seeding.

Belongs here: scenario archetypes, quest icon tables, prompt schema builders, and client resolvers.
Does not belong here: board generation (`bounty_board.py`) or faction/commission rules (`bounty_factions.py`).
"""
from __future__ import annotations

import logging
import re
from typing import Optional

import db
from content import scenario_data


log = logging.getLogger("hikayat.bounty")


def _resolve_session_location(session_id: int, session: dict = None, scen_key: str = "fantasy") -> str:
    loc = (session.get("current_location") if isinstance(session, dict) else "") or ""
    if not loc and session_id:
        try:
            from mechanics.world.locations.formatting import get_discovered_primary_locations
            d_locs = get_discovered_primary_locations(session_id, scen_key)
            if d_locs:
                first_z = list(d_locs.keys())[0]
                loc = f"{first_z} ➔ {d_locs[first_z][0]}" if d_locs[first_z] else first_z
            if not loc:
                from mechanics.world.locations.seeding import get_default_tiered_location
                dz, dp, _ = get_default_tiered_location(scen_key, session_id=session_id)
                loc = f"{dz} ➔ {dp}"
        except Exception:
            pass
    if not loc and (scenario_data.is_school_scenario(scen_key) or scenario_data.has_school_campus_mechanics(scen_key)):
        try:
            from mechanics.world.locations.seeds import get_session_school_name
            loc = get_session_school_name(session_id, scen_key)
        except Exception:
            loc = ""
    return loc or ("Main Academy Campus" if ("school" in scen_key.lower() or scenario_data.has_school_campus_mechanics(scen_key)) else "the Frontier")


# --------------------------------------------------------------------- Taxonomy of Quest Archetypes
ARCHETYPES_BY_SCENARIO = {
    "general": [
        "Infiltration", "Heist", "Sabotage", "Disruption", "Espionage", "Blackmail",
        "Rescue", "Escort", "Find Person", "Siege Defense", "Survival", "Resource Run",
        "Alchemy", "Crafting", "Gathering", "Arbitration", "Tribunal", "Arcane Ritual",
        "Sealing", "Cleansing", "Exorcism", "Assassination", "Honor Duel", "Monster Hunting",
        "Extermination", "Bounty Hunting"
    ],
    "modern": [
        "Gossip Control", "Election Campaigning", "Matchmaking", "Secret Admirer",
        "Club Showdown", "Campus Infiltration", "Exam Heist", "Academic Rescue",
        "Off-Campus Errand", "Urban Legend Dare", "Arcade Rivalry"
    ],
    "fantasy": [
        "Beast Taming", "Familiar Binding", "Rune Archaeology", "Dungeon Mapping",
        "Relic Discovery", "Rift Cleansing", "Holy Exorcism", "Honor Duel"
    ],
    "cyberpunk": [
        "Netrunning", "Data Extraction", "Tech Extraction", "Cyberware Heist",
        "Rogue AI Containment", "Derelict Salvage", "Void Recovery", "Override"
    ],
    "apocalypse": [
        "Signal Recovery", "Radio Tower Repair", "Toxic Zone Scavenge",
        "Radiation Run", "Convoy Pursuit", "Highway Interception"
    ],
    "nsfw": [
        "Seduction", "Allure", "Domination", "Subjugation", "Underground Brothel",
        "Courtesan Guild", "Aphrodisiac Run", "Lust Alchemy", "Paramour Courtship",
        "Harem Bond", "Bondage Escape", "Captive Rescue", "Masquerade Revelry", "Hedonist Intrigue"
    ],
    "anomalous_incursions": [
        "Eliminate Hostile Anomalous Entity",
        "Secure Non-Hostile Anomalous Entity",
        "Contain Anomalous Phenomenon",
        "Investigate Anomalous Phenomenon",
        "Find Missing Person (Spirited Away)",
        "Retrieve Altered Item / Cursed Relic",
        "Disrupt Cult Ritual / Clandestine Auction",
        "Spatial Distortion Mapping",
        "Cognitohazard & Urban Legend Suppression",
        "Quarantine Perimeter Defense",
        "Rogue Operative / Rival Hunter Interception",
        "High-Sensitivity Esper / Witness Escort",
        "Consecrate Ley-Fracture Node",
        "Shepherd Hunted Entity Beyond Cordon",
        "Harvest Unblemished Resonance Core",
        "Invert Suppression Seal",
        "Hijack Containment Shipment",
        "Poach Live Specimen for Midnight Auction",
        "Scrub Compromised Telemetry",
        "Splice Anomaly Doppler Wiretap",
    ],
}

# 12 Canonical Scenario Bounty Archetypes (mapping both snake_case keys and display labels)
ANOMALOUS_BOUNTY_ARCHETYPES: list[dict] = [
    {
        "key": "rogue_entity_termination",
        "label": "Eliminate Hostile Anomalous Entity",
        "icon": "👹",
        "blueprint_id": "NEUTRALIZATION",
        "title_prefix": "Termination Order",
        "default_objective": "Track down and eliminate the hostile anomalous entity threatening civilian infrastructure.",
        "req_item": "",
    },
    {
        "key": "non_hostile_entity_pacification",
        "label": "Secure Non-Hostile Anomalous Entity",
        "icon": "🛡️",
        "blueprint_id": "ESCORT_RESCUE",
        "title_prefix": "Live Containment",
        "default_objective": "Locate, pacify, and safely seal the non-hostile anomalous entity into a containment unit without lethal force.",
        "req_item": "",
    },
    {
        "key": "spatial_rift_sealing",
        "label": "Contain Anomalous Phenomenon",
        "icon": "🔮",
        "blueprint_id": "SITE_DEFENSE_RITUAL",
        "title_prefix": "Rift Stabilization",
        "default_objective": "Deploy resonance anchors and channel stabilization seals to collapse the active spatial phenomenon.",
        "req_item": "",
    },
    {
        "key": "temporal_loop_anchor",
        "label": "Investigate Anomalous Phenomenon",
        "icon": "🔍",
        "blueprint_id": "INVESTIGATION",
        "title_prefix": "Field Recon",
        "default_objective": "Investigate the localized temporal/sensory anomaly, collect resonance readings, and identify its origin.",
        "req_item": "",
    },
    {
        "key": "missing_agent_rescue",
        "label": "Find Missing Person (Spirited Away)",
        "icon": "🕵️",
        "blueprint_id": "ESCORT_RESCUE",
        "title_prefix": "Extraction Alert",
        "default_objective": "Breach the pocket threshold to locate and extract the missing person spirited away by an anomaly.",
        "req_item": "",
    },
    {
        "key": "cursed_relic_retrieval",
        "label": "Retrieve Altered Item / Cursed Relic",
        "icon": "💎",
        "blueprint_id": "ACQUISITION",
        "title_prefix": "Relic Recovery",
        "default_objective": "Secure the volatile Altered Item / Cursed Relic in a lead-lined case and deliver it to the vault.",
        "req_item": "Sealed Altered Relic",
    },
    {
        "key": "cult_ritual_disruption",
        "label": "Disrupt Cult Ritual / Clandestine Auction",
        "icon": "💥",
        "blueprint_id": "HEIST_INFILTRATION",
        "title_prefix": "Covert Raid",
        "default_objective": "Infiltrate the clandestine gathering, sabotage the occult ritual catalyst or black-market auction, and exfiltrate.",
        "req_item": "",
    },
    {
        "key": "sensory_anomaly_purge",
        "label": "Spatial Distortion Mapping",
        "icon": "🧭",
        "blueprint_id": "EXPLORATION_HAZARD",
        "title_prefix": "Cartography Sweep",
        "default_objective": "Navigate the non-Euclidean corridor hazards, deploy telemetry beacons, and map the shifting zone geometry.",
        "req_item": "",
    },
    {
        "key": "urban_legend_debunking",
        "label": "Cognitohazard & Urban Legend Suppression",
        "icon": "📻",
        "blueprint_id": "SOCIAL_MANIPULATION",
        "title_prefix": "Memetic Suppression",
        "default_objective": "Contain the spreading cognitohazard rumor, administer Class-A amnestics or counter-memes to witnesses, and scrub feeds.",
        "req_item": "",
    },
    {
        "key": "cognitohazard_quarantine",
        "label": "Quarantine Perimeter Defense",
        "icon": "🏰",
        "blueprint_id": "SITE_DEFENSE_RITUAL",
        "title_prefix": "Cordon Defense",
        "default_objective": "Fortify the municipal quarantine barricade and repel waves of manifesting entities until containment holds.",
        "req_item": "",
    },
    {
        "key": "syndicate_black_market_interception",
        "label": "Rogue Operative / Rival Hunter Interception",
        "icon": "⚔️",
        "blueprint_id": "CONTEST_RIVALRY",
        "title_prefix": "Hunter Interception",
        "default_objective": "Intercept the rogue operative or rival bounty hunter before they abscond with the anomalous target.",
        "req_item": "",
    },
    {
        "key": "anomalous_autopsy_escort",
        "label": "High-Sensitivity Esper / Witness Escort",
        "icon": "🛡️",
        "blueprint_id": "ESCORT_RESCUE",
        "title_prefix": "VIP Esper Escort",
        "default_objective": "Protect and escort the high-sensitivity Esper / forensic witness safely through hazardous sectors.",
        "req_item": "",
    },
    # Occult Cult Bespoke Archetypes
    {
        "key": "consecrate_ley_fracture",
        "label": "Consecrate Ley-Fracture Node",
        "icon": "🕯️",
        "blueprint_id": "SITE_DEFENSE_RITUAL",
        "title_prefix": "Ley Consecration",
        "default_objective": "Channel a resonance vigil at the fracture node, pacify intruding scavengers, and sanctify the rift anchor.",
        "req_item": "",
    },
    {
        "key": "shepherd_hunted_entity",
        "label": "Shepherd Hunted Entity Beyond Cordon",
        "icon": "👁️",
        "blueprint_id": "ESCORT_RESCUE",
        "title_prefix": "Sanctum Shepherding",
        "default_objective": "Locate the hunted non-hostile entity ahead of sweepers, calm its aura, and guide it past the cordon without lethal force.",
        "req_item": "",
    },
    {
        "key": "harvest_resonance_core",
        "label": "Harvest Unblemished Resonance Core",
        "icon": "🩸",
        "blueprint_id": "ACQUISITION",
        "title_prefix": "Core Harvest",
        "default_objective": "Extract an unblemished anomalous resonance core or relic intact from the active rift pocket for Sanctum communion.",
        "req_item": "Unblemished Resonance Core",
    },
    {
        "key": "invert_suppression_seal",
        "label": "Invert Suppression Seal",
        "icon": "🔮",
        "blueprint_id": "HEIST_INFILTRATION",
        "title_prefix": "Seal Inversion",
        "default_objective": "Infiltrate a rival containment cordon or Syndicate auction staging post and invert their suppressors away from Cult sanctums.",
        "req_item": "",
    },
    # Clandestine Syndicate Bespoke Archetypes
    {
        "key": "hijack_containment_shipment",
        "label": "Hijack Containment Shipment",
        "icon": "💼",
        "blueprint_id": "HEIST_INFILTRATION",
        "title_prefix": "Cargo Hijack",
        "default_objective": "Intercept the armored containment courier convoy outside Syndicate districts and extract the sealed relic manifest.",
        "req_item": "",
    },
    {
        "key": "poach_live_specimen",
        "label": "Poach Live Specimen for Midnight Auction",
        "icon": "🕸️",
        "blueprint_id": "ESCORT_RESCUE",
        "title_prefix": "Live Poach",
        "default_objective": "Calm or subdue the non-hostile specimen alive before licensed agencies arrive so the auction house secures intact bidding.",
        "req_item": "",
    },
    {
        "key": "scrub_compromised_telemetry",
        "label": "Scrub Compromised Telemetry",
        "icon": "🧹",
        "blueprint_id": "SOCIAL_MANIPULATION",
        "title_prefix": "Signal Scrub",
        "default_objective": "Purge incriminating Doppler logs, misdirect agency investigators, and erase forensic links back to Syndicate shell brokers.",
        "req_item": "",
    },
    {
        "key": "splice_doppler_wiretap",
        "label": "Splice Anomaly Doppler Wiretap",
        "icon": "📡",
        "blueprint_id": "INVESTIGATION",
        "title_prefix": "Wiretap Splice",
        "default_objective": "Tap rival agency relay arrays or raid a Cult reliquary transit drop to siphon raw anomaly trajectory coordinates.",
        "req_item": "",
    },
]

# Faction Board Flavor Bias for Anomalous Incursions
ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS: dict[str, list[str]] = {
    "public_agency": [
        "Quarantine Perimeter Defense",
        "Contain Anomalous Phenomenon",
        "Retrieve Altered Item / Cursed Relic",
        "Investigate Anomalous Phenomenon",
        "Eliminate Hostile Anomalous Entity",
        "Cognitohazard & Urban Legend Suppression",
    ],
    "private_agency_1": [
        "Eliminate Hostile Anomalous Entity",
        "Secure Non-Hostile Anomalous Entity",
        "Rogue Operative / Rival Hunter Interception",
        "Disrupt Cult Ritual / Clandestine Auction",
        "High-Sensitivity Esper / Witness Escort",
        "Retrieve Altered Item / Cursed Relic",
    ],
    "private_agency_2": [
        "Rogue Operative / Rival Hunter Interception",
        "Eliminate Hostile Anomalous Entity",
        "Disrupt Cult Ritual / Clandestine Auction",
        "Secure Non-Hostile Anomalous Entity",
        "High-Sensitivity Esper / Witness Escort",
        "Spatial Distortion Mapping",
    ],
    "monastic_order": [
        "Contain Anomalous Phenomenon",
        "Retrieve Altered Item / Cursed Relic",
        "Find Missing Person (Spirited Away)",
        "Eliminate Hostile Anomalous Entity",
        "Disrupt Cult Ritual / Clandestine Auction",
        "Secure Non-Hostile Anomalous Entity",
    ],
    "cult_faction": [
        "Consecrate Ley-Fracture Node",
        "Shepherd Hunted Entity Beyond Cordon",
        "Harvest Unblemished Resonance Core",
        "Invert Suppression Seal",
        "Contain Anomalous Phenomenon",
        "Secure Non-Hostile Anomalous Entity",
    ],
    "clandestine_faction": [
        "Hijack Containment Shipment",
        "Poach Live Specimen for Midnight Auction",
        "Scrub Compromised Telemetry",
        "Splice Anomaly Doppler Wiretap",
        "Retrieve Altered Item / Cursed Relic",
        "Investigate Anomalous Phenomenon",
    ],
    "freelance_app": [
        "Find Missing Person (Spirited Away)",
        "Investigate Anomalous Phenomenon",
        "Cognitohazard & Urban Legend Suppression",
        "Spatial Distortion Mapping",
        "Secure Non-Hostile Anomalous Entity",
        "High-Sensitivity Esper / Witness Escort",
    ],
}

# --------------------------------------------------------------------- Quest Log Icon Mappings
QUEST_TYPE_ICONS = {
    # Anomalous Incursions Archetypes
    "eliminate hostile anomalous entity": "👹",
    "rogue_entity_termination": "👹",
    "secure non-hostile anomalous entity": "🛡️",
    "non_hostile_entity_pacification": "🛡️",
    "contain anomalous phenomenon": "🔮",
    "spatial_rift_sealing": "🔮",
    "investigate anomalous phenomenon": "🔍",
    "temporal_loop_anchor": "🔍",
    "find missing person (spirited away)": "🕵️",
    "spirited away": "🕵️",
    "missing_agent_rescue": "🕵️",
    "retrieve altered item / cursed relic": "💎",
    "retrieve altered item": "💎",
    "cursed_relic_retrieval": "💎",
    "disrupt cult ritual / clandestine auction": "💥",
    "cult_ritual_disruption": "💥",
    "spatial distortion mapping": "🧭",
    "sensory_anomaly_purge": "🧭",
    "cognitohazard & urban legend suppression": "📻",
    "urban_legend_debunking": "📻",
    "quarantine perimeter defense": "🏰",
    "cognitohazard_quarantine": "🏰",
    "rogue operative / rival hunter interception": "⚔️",
    "syndicate_black_market_interception": "⚔️",
    "high-sensitivity esper / witness escort": "🛡️",
    "anomalous_autopsy_escort": "🛡️",
    "consecrate ley-fracture node": "🕯️",
    "consecrate_ley_fracture": "🕯️",
    "shepherd hunted entity beyond cordon": "👁️",
    "shepherd_hunted_entity": "👁️",
    "harvest unblemished resonance core": "🩸",
    "harvest_resonance_core": "🩸",
    "invert suppression seal": "🔮",
    "invert_suppression_seal": "🔮",
    "hijack containment shipment": "💼",
    "hijack_containment_shipment": "💼",
    "poach live specimen for midnight auction": "🕸️",
    "poach_live_specimen": "🕸️",
    "scrub compromised telemetry": "🧹",
    "scrub_compromised_telemetry": "🧹",
    "splice anomaly doppler wiretap": "📡",
    "splice_doppler_wiretap": "📡",
    # General Archetypes
    "monster hunting": "👹",
    "extermination": "👹",
    "bounty hunting": "🎯",
    "gathering": "💎",
    "relic": "💎",
    "resource run": "🧪",
    "alchemy": "🧪",
    "crafting": "🧪",
    "rescue": "🛡️",
    "escort": "🛡️",
    "find person": "🛡️",
    "investigation": "🔍",
    "mystery": "🔍",
    "espionage": "📜",
    "blackmail": "📜",
    "infiltration": "🕵️",
    "heist": "🕵️",
    "theft": "🕵️",
    "diplomacy": "🤝",
    "faction": "🤝",
    "tribunal": "⚖️",
    "arbitration": "⚖️",
    "survival": "🏰",
    "defense": "🏰",
    "siege": "🏰",
    "ritual": "🔮",
    "sealing": "🔮",
    "cleansing": "🔮",
    "exorcism": "🛡️",
    "override": "⚡",
    "sabotage": "💥",
    "disruption": "💥",
    "assassination": "🗡️",
    "duel": "🗡️",
    "rumor investigation": "👂",
    "Rumor Investigation": "👂",
    "damage control": "🔥",
    "Damage Control": "🔥",
    "loyalty quest": "🛡️",
    "Loyalty Quest": "🛡️",
    
    # Modern / High School Drama Archetypes
    "gossip": "💬",
    "rumor": "💬",
    "campaigning": "🗳️",
    "election": "🗳️",
    "matchmaking": "💌",
    "secret admirer": "💌",
    "romance": "💌",
    "club": "🏆",
    "showdown": "🏆",
    "curfew": "🌙",
    "campus infiltration": "🌙",
    "exam": "📚",
    "academic": "📚",
    "off-campus": "🏙️",
    "errand": "📦",
    "urban legend": "👻",
    "dare": "⚡",
    "arcade": "🕹️",
    
    # Fantasy Archetypes
    "beast taming": "🐉",
    "familiar": "🐉",
    "archaeology": "🏛️",
    "dungeon": "🏛️",
    
    # Cyberpunk / Sci-Fi Archetypes
    "netrunning": "💻",
    "cyberware": "🔧",
    "tech extraction": "🔧",
    "rogue ai": "🤖",
    "derelict": "🛸",
    "salvage": "🛸",
    
    # Post-Apocalyptic Archetypes
    "signal": "📻",
    "radio": "📻",
    "toxic": "☣️",
    "radiation": "☣️",
    "convoy": "🏎️",
    
    # NSFW & Adult Archetypes
    "seduction": "💋",
    "allure": "💋",
    "domination": "⛓️",
    "subjugation": "⛓️",
    "brothel": "🈲",
    "courtesan": "🈲",
    "aphrodisiac": "🧪",
    "lust": "🧪",
    "courtship": "💘",
    "paramour": "💘",
    "harem": "💘",
    "bondage": "⛓️‍💥",
    "revelry": "🎭",
    "masquerade": "🎭",
}


def _safe_bounty_int(raw: object, default: int) -> int:
    """Coerces LLM bounty numbers ("150", 150.0, "", "[integer]", "120 XP") to int, falling back to `default`."""
    if isinstance(raw, bool):
        return default
    if isinstance(raw, (int, float)):
        return int(raw)
    m = re.search(r"-?\d+", str(raw or ""))
    return int(m.group(0)) if m else default


def get_quest_type_icon(quest_type: str) -> str:
    """Returns the thematic emoji for a given quest archetype."""
    q_lower = (quest_type or "").lower()
    # Sort keys by length descending to match specific archetypes before generic sub-tokens (e.g. 'academic rescue' / 'academic' before 'rescue')
    for key in sorted(QUEST_TYPE_ICONS.keys(), key=len, reverse=True):
        if key in q_lower:
            return QUEST_TYPE_ICONS[key]
    return "📜"


_EXTRA_BOUNTY_KEY_ALIASES: dict[str, str] = {
    "resource scavenge": "gathering",
    "resource run": "resource_run",
    "perimeter patrol": "sealing",
    "bounty hunting": "monster_hunting",
    "off-campus errand": "escort",
    "toxic zone scavenge": "toxic_zone_scavenge",
    "radiation run": "radiation_run",
    "rogue ai containment": "rogue_ai_containment",
    "urban legend dare": "urban_legend_dare",
    "gossip control": "gossip_control",
    "club showdown": "club_showdown",
    "arcane ritual": "arcane_ritual",
    "monster hunting": "monster_hunting",
    "beast taming": "beast_taming",
}


def resolve_bounty_archetype_key(label_or_key: str) -> str:
    """Map display labels or raw archetype names to canonical snake_case seasonal_mechanics keys."""
    raw = str(label_or_key or "").strip()
    if not raw:
        return ""
    low = raw.lower()
    for entry in ANOMALOUS_BOUNTY_ARCHETYPES:
        lbl = str(entry.get("label") or "").strip().lower()
        key = str(entry.get("key") or "").strip().lower()
        if low == lbl or low == key:
            return key
    if low in _EXTRA_BOUNTY_KEY_ALIASES:
        return _EXTRA_BOUNTY_KEY_ALIASES[low]
    return re.sub(r"[\s\-/]+", "_", low).strip("_")


def get_archetypes_for_scenario(
    scenario: str = None,
    *,
    season: Optional[str] = None,
    weather_archetype: Optional[str] = None,
) -> list[str]:
    """Returns ONLY the relevant archetypes for the active session scenario, prioritized."""
    from content.scenario_data import has_tag, is_anomalous_incursions_scenario
    from mechanics.world.locations.seeds import is_school_scenario
    archetypes = []

    # 1. Primary Scenario Archetypes (highest priority)
    if is_anomalous_incursions_scenario(scenario):
        archetypes.extend(ARCHETYPES_BY_SCENARIO.get("anomalous_incursions", []))
    if is_school_scenario(scenario) or scenario_data.has_school_campus_mechanics(scenario):
        archetypes.extend(ARCHETYPES_BY_SCENARIO.get("modern", []))
    if has_tag(scenario, "fantasy") or has_tag(scenario, "isekai") or has_tag(scenario, "isekai_fantasy") or has_tag(scenario, "grimdark") or has_tag(scenario, "dark_fantasy"):
        archetypes.extend(ARCHETYPES_BY_SCENARIO.get("fantasy", []))
    if has_tag(scenario, "cyberpunk") or has_tag(scenario, "space") or has_tag(scenario, "sci_fi") or has_tag(scenario, "steampunk"):
        archetypes.extend(ARCHETYPES_BY_SCENARIO.get("cyberpunk", []))
    if has_tag(scenario, "post_apocalypse"):
        archetypes.extend(ARCHETYPES_BY_SCENARIO.get("apocalypse", []))

    # 2. NSFW Archetypes if applicable
    if has_tag(scenario, "nsfw"):
        archetypes.extend(ARCHETYPES_BY_SCENARIO.get("nsfw", []))

    # 3. Compatible General Archetypes
    general_pool = ARCHETYPES_BY_SCENARIO.get("general", [])
    is_modern_school = (is_school_scenario(scenario) or has_tag(scenario, "non_combat")) and not scenario_data.is_anomalous_incursions_scenario(scenario)
    if is_modern_school:
        excluded = {
            "Arcane Ritual", "Sealing", "Cleansing", "Exorcism", "Assassination",
            "Monster Hunting", "Extermination", "Siege Defense", "Alchemy", "Honor Duel",
            "Bounty Hunting"
        }
        compatible = [a for a in general_pool if a not in excluded]
        archetypes.extend(compatible)
    else:
        archetypes.extend(general_pool)

    # Deduplicate while strictly preserving priority order
    seen = set()
    result = []
    for a in archetypes:
        if a not in seen:
            seen.add(a)
            result.append(a)
    if season:
        from mechanics.world.calendar import compute_bounty_seasonal_weight

        w_arch = str(weather_archetype or "clear").strip().lower() or "clear"
        result.sort(
            key=lambda a: compute_bounty_seasonal_weight(
                resolve_bounty_archetype_key(a),
                season=str(season),
                weather_archetype=w_arch,
            ),
            reverse=True,
        )
    return result


def get_scenario_archetype_prompt_note(scenario: str = None) -> str:
    """Generates a clean system prompt instruction listing scenario-appropriate archetypes."""
    archetypes = get_archetypes_for_scenario(scenario)
    return f"Suggested scenario archetypes to use: {', '.join(archetypes)}."


# --------------------------------------------------------------------- Bounty Board Prompt & Schemas
BOUNTY_BOARD_SCHEMA = """{
  "bounties": [
    {
      "quest_type": "string, creative scenario-appropriate archetype",
      "title": "string, evocative max 50 chars title",
      "objective": "string, rich 1-2 sentence objective describing the goal and stakes",
      "client_npc": "string, full name of the quest-giver/client NPC",
      "client_location": "string, starting location of the client (Zone -> Primary Place)",
      "required_item": "string, specific target item or supplies to gather/deliver if applicable, or empty string",
      "reward_xp": integer 100-300,
      "reward_gold": integer 20-150,
      "reward_item": "string, thematic item/equipment/weapon name or empty string",
      "waypoints": [
        {
          "stage_index": 1,
          "stage_label": "string, specific 1-sentence task for this stage",
          "target_location": "string, Zone -> Primary Place format (use existing world locations if possible)",
          "target_npc": "string, NPC name to meet/contact, or empty string",
          "completion_trigger": "action OR skill_check",
          "resource_target": 0
        }
      ]
    }
  ]
}"""


def build_bounty_system_prompt(
    scenario: str = None,
    *,
    season: Optional[str] = None,
    weather_archetype: Optional[str] = None,
) -> str:
    """Dynamically constructs a focused system prompt containing ONLY scenario-appropriate archetypes."""
    archetypes = get_archetypes_for_scenario(scenario, season=season, weather_archetype=weather_archetype)
    archetypes_str = ", ".join(archetypes)
    return (
        f"Generate 3 distinct bounty board postings tailored specifically to the given scenario and location.\n"
        f"Selected scenario archetypes to choose from: {archetypes_str}.\n"
        f"Keep objectives clear, engaging, and highly thematic.\n"
        f"CRITICAL DIVERSITY REQUIREMENT: Each bounty MUST have a DIFFERENT, UNIQUE quest_type chosen from the archetypes above. Do NOT repeat the same quest_type or archetype across the 3 postings!\n"
        f"CLIENT BINDING: Every bounty MUST specify a named `client_npc` (the quest-giver requesting the job) and their `client_location`.\n"
        f"REQUIRED ITEMS: For gathering, crafting, delivery, errand, or scavenging jobs, specify the exact item name in `required_item`.\n"
        f"Include reward_xp (100-300), reward_gold (20-150), and optional reward_item (equipment/weapons/consumables).\n"
        f"IMPORTANT: Each bounty MUST include a `waypoints` array (2-3 progressive stages) that tell the player WHERE to travel.\n"
        f"  - MULTI-LOCATION PROGRESSION: Bounties (except stationary siege/defense/ritual) MUST span 2 or 3 distinct locations across their stages!\n"
        f"  - Stage 1: Meet the quest-giver/client at Location A to receive details/item (`completion_trigger: 'talk_to_npc'`, specify `target_npc`).\n"
        f"  - Stage 2: Travel to target destination (Location B) to harvest/investigate/confront (`completion_trigger: 'skill_check'`).\n"
        f"  - Stage 3: Return to the client at Location A to turn in the item/report (`completion_trigger: 'skill_check'`).\n"
        f"  - target_location MUST use 'Zone -> Primary Place' format matching the session's world.\n"
        f"Respond with ONLY a single valid JSON object matching the schema exactly, no prose or code fences."
    )


def resolve_or_seed_bounty_client(
    session_id: int,
    session: dict = None,
    raw_bounty: dict = None,
    default_loc: str = "",
    index: int = 0
) -> tuple[str, str]:
    """Deterministically identifies or seeds a named client NPC and starting location for a bounty."""
    if raw_bounty is None:
        raw_bounty = {}
    if isinstance(session, str):
        scen_key = session
        try:
            session = db.get_session(session_id) or {}
        except Exception:
            session = {}
    elif session is None and session_id:
        try:
            session = db.get_session(session_id) or {}
        except Exception:
            session = {}
        scen_key = session.get("scenario", "fantasy") if session else "fantasy"
    else:
        scen_key = session.get("scenario", "fantasy") if session else "fantasy"

    client_npc = str(raw_bounty.get("client_npc", "") or "").strip()
    if not client_npc:
        for wp in (raw_bounty.get("waypoints") or []):
            if isinstance(wp, dict) and wp.get("target_npc"):
                client_npc = str(wp["target_npc"]).strip()
                break

    if not default_loc:
        default_loc = _resolve_session_location(session_id, session, scen_key)
    client_loc = str(raw_bounty.get("client_location", "") or default_loc or "").strip()

    if client_npc:
        return client_npc, client_loc

    from mechanics.world.locations.seeds import is_school_scenario
    if (is_school_scenario(scen_key) or scenario_data.has_school_campus_mechanics(scen_key)) and session:
        try:
            from mechanics.characters.rosters.school_roster import ensure_school_directory_exists
            from mechanics.world.presence.schedules import is_campus_node_or_location
            roster = ensure_school_directory_exists(session)
            if roster:
                probe_loc = f"{client_loc} {raw_bounty.get('title', '')} {raw_bounty.get('description', '')}".lower()
                is_town_errand = (
                    any(k in probe_loc for k in (
                        "commercial", "convenience", "konbini", "cafe", "café", "arcade", "karaoke",
                        "commuter station", "transit", "koban", "kōban", "park", "seaside", "beach",
                        "pier", "lighthouse", "mountain", "delivery", "bus", "part-time", "shift"
                    ))
                    and not is_campus_node_or_location(location_str=client_loc, session_id=session_id, scen_key=scen_key)
                )
                if is_town_errand:
                    pool = [r for r in roster if r.get("grade") in ("Citizen", "Youth Peer")] or roster
                else:
                    pool = [r for r in roster if r.get("grade") not in ("Citizen", "Youth Peer")] or roster
                chosen = pool[(session_id + index) % len(pool)]
                return chosen.get("name", "Fellow Student"), chosen.get("primary_facility", default_loc)
        except Exception:
            pass

    if session_id:
        try:
            contacts = db.get_contacts(session_id)
            if contacts:
                cand = contacts[(session_id + index) % len(contacts)]
                name = cand.get("name") or cand.get("npc_name")
                if name:
                    return str(name), default_loc
        except Exception:
            pass

    try:
        from content import namegen
        gen_name = namegen.generate_person_name(scen_key)
        if gen_name:
            return gen_name, default_loc
    except Exception:
        pass

    return f"Client #{index + 1}", default_loc


def get_bounty_board_title_name(scen_key: str = None) -> tuple[str, str]:
    """Returns (title_name, emoji) for the Bounty Board panel based on scenario."""
    from mechanics.world.locations import is_school_scenario
    if scenario_data.is_anomalous_incursions_scenario(scen_key):
        return ("Anomalous Containment & Freelance Dispatch", "📡")
    scen = str(scen_key or "").lower()
    if is_school_scenario(scen):
        return ("Campus Requests & Commissions", "📋")
    if "cyberpunk" in scen:
        return ("Fixer Job Terminal", "💾")
    if "sci_fi" in scen or "space" in scen:
        return ("Mercenary Comm Terminal", "📡")
    if "steampunk" in scen:
        return ("Dispatch Board & Gigs", "📻")
    if "apocalypse" in scen:
        return ("Wasteland Radio Dispatch", "📻")
    return ("Guild Bounty Board", "📋")


BOUNTY_BOARD_SYSTEM_PROMPT = build_bounty_system_prompt()

