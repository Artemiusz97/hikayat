"""Faction reputation ladders, hierarchy templates, and anomalous faction specs.

Belongs here: tier lookups, rank hierarchies, HQ template inference, and static anomalous specs.
Does not belong here: HQ action gating (`factions_access.py`) or DB state persistence (`factions_anomalous.py`).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping

from catalogs import scenario_data


MIN_REPUTATION = -100
MAX_REPUTATION = 100

# ---------------------------------------------------------------- Reputation Tier Ladder
FACTION_TIERS: List[Dict[str, Any]] = [
    {"min": 81,  "max": 100, "name": "Exalted",      "tier_level":  5, "modifier":  2, "discount_pct": 15},
    {"min": 51,  "max":  80, "name": "Honored",      "tier_level":  4, "modifier":  2, "discount_pct": 10},
    {"min": 21,  "max":  50, "name": "Friendly",     "tier_level":  3, "modifier":  1, "discount_pct":  5},
    {"min":  1,  "max":  20, "name": "Liked",        "tier_level":  2, "modifier":  1, "discount_pct":  0},
    {"min": -10, "max":   0, "name": "Neutral",      "tier_level":  0, "modifier":  0, "discount_pct":  0},
    {"min": -30, "max": -11, "name": "Distrusted",   "tier_level": -1, "modifier": -1, "discount_pct":  0},
    {"min": -60, "max": -31, "name": "Adversary",    "tier_level": -2, "modifier": -1, "discount_pct":  0},
    {"min": -85, "max": -61, "name": "Hostile",      "tier_level": -3, "modifier": -2, "discount_pct":  0},
    {"min": -100,"max": -86, "name": "Hated Enemy",  "tier_level": -4, "modifier": -3, "discount_pct":  0},
]


def get_faction_tier(score: int) -> Dict[str, Any]:
    score = max(MIN_REPUTATION, min(MAX_REPUTATION, score))
    for t in FACTION_TIERS:
        if t["min"] <= score <= t["max"]:
            return t
    return FACTION_TIERS[4]  # Neutral fallback


def get_faction_modifier(score: int) -> int:
    return get_faction_tier(score)["modifier"]


def get_faction_discount(score: int) -> int:
    return get_faction_tier(score)["discount_pct"]


def is_spirit_court_faction(faction: Mapping[str, Any] | None) -> bool:
    """Returns True when a faction row represents an autonomous Veiled Spirit Court."""
    if not isinstance(faction, Mapping):
        return False
    cat = str(faction.get("category") or "").strip().lower()
    tmpl = str(faction.get("hierarchy_template") or "").strip().lower()
    fid = str(faction.get("faction_id") or "").strip().lower()
    if (
        cat == "spirit_court"
        or tmpl == "spirit_court"
        or fid in ("faction_spirit_kitsune", "faction_spirit_bunian", "faction_spirit_ghoul")
    ):
        return True
    try:
        from mechanics.magic.spells.spirit_court_perks import resolve_village_key_for_spirit_faction

        return bool(resolve_village_key_for_spirit_faction(faction))
    except Exception:
        return False


# ---------------------------------------------------------------- Rank Hierarchy Templates
FACTION_HIERARCHIES: Dict[str, List[Dict[str, Any]]] = {
    "council": [
        {"rank": 1, "title": "Council Representative",        "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Council Secretary",             "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Student Council Vice President", "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Student Council President",      "required_rep": 85, "is_leader": True},
    ],
    "discipline": [
        {"rank": 1, "title": "Disciplinary Liaison",          "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Discipline Officer",            "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Committee Captain",             "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Disciplinary Committee Head",   "required_rep": 85, "is_leader": True},
    ],
    "club": [
        {"rank": 1, "title": "Club Treasurer",                "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Club Secretary",                "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Vice President",                "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Club President",                "required_rep": 85, "is_leader": True},
    ],
    "delinquents": [
        {"rank": 1, "title": "Vanguard Captain",              "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Lead Enforcer",                 "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Lieutenant",                    "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Gang Boss",                     "required_rep": 85, "is_leader": True},
    ],
    "guild": [
        {"rank": 1, "title": "Field Captain",                 "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Guild Overseer",                "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Senior Council Veteran",        "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Guildmaster",                   "required_rep": 85, "is_leader": True},
    ],
    "order": [
        {"rank": 1, "title": "Knight Captain",                "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Knight Commander",              "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "High Paladin",                  "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Grand Master",                  "required_rep": 85, "is_leader": True},
    ],
    "bureau": [
        {"rank": 1, "title": "Field Coordinator",               "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Section Chief",                   "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Deputy Director",                 "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Bureau Director",                 "required_rep": 85, "is_leader": True},
    ],
    "corpo": [
        {"rank": 1, "title": "Portfolio Lead",                  "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Operations Director",             "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Vice President of Containment",   "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Chief Executive",                 "required_rep": 85, "is_leader": True},
    ],
    "small_agency": [
        {"rank": 1, "title": "Associate Investigator",          "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Senior Field Specialist",         "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Managing Partner",                "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Principal & Founder",             "required_rep": 85, "is_leader": True},
    ],
    "syndicate": [
        {"rank": 1, "title": "Field Coordinator",             "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Lead Operative",                "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Handler",                       "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Syndicate Boss",                "required_rep": 85, "is_leader": True},
    ],
    "settlement": [
        {"rank": 1, "title": "Defense Warden",                "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Watch Captain",                 "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Quartermaster",                 "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Council Leader",                "required_rep": 85, "is_leader": True},
    ],
    "alchemy": [
        {"rank": 1, "title": "Apprentice Alchemist",          "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Journeyman Brewer",             "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Master Alchemist",              "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Grand Alchemical Magister",     "required_rep": 85, "is_leader": True},
    ],
    "academy": [
        {"rank": 1, "title": "Apprentice Scholar",            "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Journeyman Researcher",         "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Senior Fellow",                 "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Grand Rector",                  "required_rep": 85, "is_leader": True},
    ],
    "union": [
        {"rank": 1, "title": "Apprentice Machinist",          "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Shop Steward",                  "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Chief Engineer",                "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Union President",               "required_rep": 85, "is_leader": True},
    ],
    "fleet": [
        {"rank": 1, "title": "Flight Ensign",                 "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Lieutenant Commander",          "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Airship Captain",               "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Lord Admiral",                  "required_rep": 85, "is_leader": True},
    ],
    "merchant": [
        {"rank": 1, "title": "Caravan Agent",                 "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Trade Factor",                  "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "High Burgher",                  "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Merchant Prince",               "required_rep": 85, "is_leader": True},
    ],
    "inquisition": [
        {"rank": 1, "title": "Initiate Inquisitor",           "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Witch Hunter",                  "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "High Inquisitor",               "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Grand Inquisitor",              "required_rep": 85, "is_leader": True},
    ],
    "cult": [
        {"rank": 1, "title": "Acolyte",                       "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Adept",                         "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Hierophant",                    "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Cult Archon",                   "required_rep": 85, "is_leader": True},
    ],
    "scavenger": [
        {"rank": 1, "title": "Scrap Runner",                  "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Salvage Specialist",            "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Wreckmaster",                   "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Scrap Baron",                   "required_rep": 85, "is_leader": True},
    ],
    "spirit_court": [
        {"rank": 1, "title": "Threshold Guest",               "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Court Confidant",               "required_rep": 25, "is_leader": False},
        {"rank": 3, "title": "Cottage Honoree",               "required_rep": 70, "is_leader": False},
        {"rank": 4, "title": "Sovereign's Sworn Ally",        "required_rep": 90, "is_leader": True},
    ],
    "default": [
        {"rank": 1, "title": "Chief Coordinator",             "required_rep": 1,  "is_leader": False},
        {"rank": 2, "title": "Executive Officer",             "required_rep": 30, "is_leader": False},
        {"rank": 3, "title": "Vice Director",                 "required_rep": 60, "is_leader": False},
        {"rank": 4, "title": "Director",                      "required_rep": 85, "is_leader": True},
    ],
}


def get_hierarchy(template: str) -> List[Dict[str, Any]]:
    """Return hierarchy tiers for the given template key, falling back to 'default'."""
    return FACTION_HIERARCHIES.get(template or "default", FACTION_HIERARCHIES["default"])


def get_rank_title(template: str, rank: int) -> str:
    """Return the title string for a given rank number in a hierarchy template."""
    for tier in get_hierarchy(template):
        if tier["rank"] == rank:
            return tier["title"]
    return "Chief Coordinator"


def get_eligible_rank(template: str, reputation_score: int) -> int:
    """Return the highest rank the player is eligible for based on reputation (ignoring membership)."""
    eligible = 0
    for tier in get_hierarchy(template):
        if reputation_score >= tier["required_rep"]:
            eligible = tier["rank"]
    return eligible


def guess_hierarchy_template(faction_name: str, scen_key: str = "") -> str:
    """Heuristically infer the best hierarchy template from faction name and scenario."""
    name_lower = (faction_name or "").lower()
    from catalogs.scenario_data import has_tag
    from mechanics.world.locations.seeds import is_school_scenario

    # 1. School scenarios prioritize school club / student council structures
    if is_school_scenario(scen_key):
        if any(k in name_lower for k in ("council", "student council", "stuco", "student gov", "senate", "presidency")):
            return "council"
        if any(k in name_lower for k in ("disciplin", "disciplinary", "prefect", "monitor", "morals", "public safety")):
            return "discipline"
        delinquent_keywords = ("gang", "delinquent", "rebel", "rough", "biker", "street", "crew", "yanki", "hoodlum", "thug", "stormborn", "skulls", "brawler", "viper", "wolves")
        if any(k in name_lower for k in delinquent_keywords):
            return "delinquents"
        return "club"

    # 2. Specialized archetype keyword routing across all scenarios
    # Dedicated Alchemy / Apothecary
    alchemy_keywords = ("alchem", "apothecary", "distill", "potion", "transmutation", "philosopher", "elixir", "brewery", "herbalist", "crucible")
    if any(k in name_lower for k in alchemy_keywords):
        return "alchemy"

    # Dedicated Academy / Research Society
    academy_keywords = ("academy", "institute", "university", "research", "scholars", "conservatory", "faculty")
    if any(k in name_lower for k in academy_keywords):
        return "academy"

    # Inquisition / Witch Hunters
    inquisition_keywords = ("inquisit", "witch hunter", "witch-hunter", "purifier", "heretic hunter", "witch hunters", "witch-hunters", "purifiers")
    if any(k in name_lower for k in inquisition_keywords):
        return "inquisition"

    # Occult Cults / Eldritch Covens (check whole-word 'cult' to avoid substring matches in 'occult')
    cult_keywords = ("coven", "blood pact", "necroman", "eldritch", "harbinger", "dark ritual", "defilers", "blasphem", "occult pact")
    if re.search(r'\bcults?\b', name_lower) or any(k in name_lower for k in cult_keywords):
        return "cult"

    # Fleets / Aeronauts / Navies (airships, starships, naval flotillas)
    fleet_keywords = ("fleet", "navy", "aeronaut", "dirigible", "airship", "starship", "flotilla", "armada", "sky fleet", "orbital fleet", "corsair fleet", "navigators guild")
    if any(k in name_lower for k in fleet_keywords):
        return "fleet"

    # Merchant & Trade Consortiums
    merchant_keywords = ("merchant", "trading post", "caravan", "trade company", "trade league", "consortium", "bourse", "banking house", "commercial league", "trade guild", "coin league")
    if any(k in name_lower for k in merchant_keywords):
        return "merchant"

    # Industrial Labor Unions / Boilermakers / Machinists
    union_keywords = ("labor union", "trade union", "smelters", "steamfitter", "boilermaker", "machinist", "foundry worker", "metalworker", "miners union", "workers union", "industrial league", "locomotive union")
    if any(k in name_lower for k in union_keywords) or (("union" in name_lower or "league" in name_lower) and has_tag(scen_key, "steampunk")):
        return "union"

    # Scavengers & Wasteland Salvage
    scavenger_keywords = ("scavenger", "salvage", "scrapper", "junkers", "scrap crew", "waste reclaimers", "prospector", "rig miners")
    if any(k in name_lower for k in scavenger_keywords) or (any(k in name_lower for k in ("scrap", "junk", "salvage")) and has_tag(scen_key, "post_apocalypse")):
        return "scavenger"

    # 3. Scenario-specific archetype detection
    if has_tag(scen_key, "cyberpunk") or has_tag(scen_key, "space") or has_tag(scen_key, "sci_fi") or "cyber" in (scen_key or "").lower() or "sci_fi" in (scen_key or "").lower() or "space" in (scen_key or "").lower():
        corpo_keywords = ("corp", "corporation", "megacorp", "company", "industries", "security", "agency", "board", "technolog", "dynamics", "systems", "biotech")
        if any(k in name_lower for k in corpo_keywords):
            return "corpo"
        gang_keywords = ("gang", "reapers", "claws", "punks", "skulls", "rats", "brawlers", "vipers")
        if any(k in name_lower for k in gang_keywords):
            return "delinquents"

    if has_tag(scen_key, "post_apocalypse") or "apocalypse" in (scen_key or "").lower():
        if any(k in name_lower for k in ("raider", "gang", "marauder", "vulture", "hound", "warband")):
            return "delinquents"
        if any(k in name_lower for k in ("settlement", "haven", "bastion", "sanctuary", "vault", "council", "refuge", "colony")):
            return "settlement"

    # 4. General keyword checks
    if any(k in name_lower for k in ("student council", "stuco", "school council", "council")):
        return "council"
    if any(k in name_lower for k in ("discipline committee", "prefect committee", "disciplinary")):
        return "discipline"
    if any(k in name_lower for k in ("club", "student club", "society", "pact", "circle", "lovers")):
        return "club"
    if any(k in name_lower for k in ("corpo", "corporation", "megacorp")):
        return "corpo"
    if any(k in name_lower for k in ("syndicate", "mafia", "yakuza", "triad", "cartel", "union", "league")):
        return "syndicate"
    if any(k in name_lower for k in ("gang", "delinquent", "marauder", "brawlers", "ruffians")):
        return "delinquents"
    order_keywords = ("order", "brotherhood", "sisterhood", "temple", "church", "covenant", "inquisition", "knights", "paladin", "conclave", "archmages")
    if any(k in name_lower for k in order_keywords):
        return "order"

    # 5. Scenario fallbacks
    if has_tag(scen_key, "cyberpunk") or has_tag(scen_key, "space") or has_tag(scen_key, "sci_fi") or "cyber" in (scen_key or "").lower() or "sci_fi" in (scen_key or "").lower() or "space" in (scen_key or "").lower():
        return "syndicate"
    if has_tag(scen_key, "post_apocalypse") or "apocalypse" in (scen_key or "").lower():
        return "settlement"

    return "guild"


def infer_default_hq_location(faction_name: str, scen_key: str = "") -> str:
    """Infers an evocative default Headquarters location for a newly discovered faction."""
    from catalogs.scenario_data import has_tag
    from mechanics.world.locations.seeds import is_school_scenario
    name_l = (faction_name or "").lower()

    # 1. First, inspect scenario seed data for matching primary locations (e.g. Alchemists' Guild -> Alchemists' Guild Hall)
    try:
        from mechanics.world.locations.seeds import get_scenario_seed_data
        seed_data = get_scenario_seed_data(scen_key)
        tokens = [w for w in re.split(r"\W+", name_l) if len(w) >= 4 and w not in ("guild", "hall", "order", "club", "association", "fellowship", "society")]
        for zone in seed_data.get("zones", []):
            for prim in zone.get("primary_locations", []):
                prim_name = prim.get("name", "")
                prim_low = prim_name.lower()
                if name_l in prim_low or prim_low in name_l:
                    return prim_name
                if tokens and all(t in prim_low for t in tokens):
                    return prim_name
    except Exception:
        pass
    
    is_urban_anom_org = bool(
        scenario_data.is_anomalous_high_school_scenario(scen_key)
        and not is_school_scenario(scen_key)
        and (
            any(
                k in name_l
                for k in (
                    "commission", "agency", "bureau", "ministry", "corp", "holdings",
                    "llc", "security", "monastic", "shrine", "wardens", "cathedral",
                    "disciples", "congregation", "network", "headquarters",
                )
            )
            or bool(re.search(r"\bcults?\b", name_l))
            or ("directorate" in name_l and "athletic" not in name_l)
            or (
                "syndicate" in name_l
                and not any(dk in name_l for dk in ("delinquent", "gang", "brawler", "viper", "wolves", "skulls"))
            )
        )
    )
    if (is_school_scenario(scen_key) or scenario_data.is_anomalous_high_school_scenario(scen_key)) and not is_urban_anom_org:
        if any(k in name_l for k in ("esport", "gaming", "game", "video game")): return "Esports & Gaming Clubroom"
        if any(k in name_l for k in ("science", "robotics", "tech", "computer", "biology", "chemistry")): return "Science & Robotics Lab 2-A"
        if any(k in name_l for k in ("kendo", "martial", "judo", "karate", "budo", "boxing", "fencing", "wrestling")): return "Traditional Martial Arts Dojo"
        if re.search(r'\b(art|arts|manga|anime|drawing|painting|sculpture)\b', name_l): return "Art & Design Studio"
        if any(k in name_l for k in ("journalism", "newspaper", "press", "media")): return "Newspaper & Media Room"
        if any(k in name_l for k in ("music", "band", "orchestra", "choir", "vocal")): return "Music Wing Rehearsal Hall"
        if any(k in name_l for k in ("cooking", "culinary", "baking", "food")): return "Home Economics & Culinary Kitchen"
        if any(k in name_l for k in ("astronomy", "stargazing", "space")): return "Rooftop Astronomy Dome"
        if any(k in name_l for k in ("literature", "book", "reading", "poetry", "library")): return "Library Annex Reading Room"
        if any(k in name_l for k in ("swim", "aquatic", "water polo")): return "Indoor Aquatics Center"
        if any(k in name_l for k in ("varsity", "athletic directorate", "sports")): return "Varsity Athletic Directorate & Gymnasium"
        if any(k in name_l for k in ("track", "athletic", "field", "runner")): return "Varsity Athletic Directorate & Gymnasium"
        if any(k in name_l for k in ("council", "stuco")): return "Student Council Office"
        if any(k in name_l for k in ("drama", "theater", "acting")): return "Campus Auditorium & Drama Theater"
        if any(k in name_l for k in ("occult", "mystery", "paranormal")): return "Old Storage Room 3-B"
        if any(k in name_l for k in ("salon", "velvet", "hedonist", "boudoir", "lust", "desire")): return "Velvet Basement Salon"
        if any(k in name_l for k in ("boiler", "stray", "abandoned")): return "Abandoned Wing Boiler-Room Den"
        if any(k in name_l for k in ("gang", "delinquent", "rebel", "brawler", "skulls", "wolves")): return "Behind Gym Storage Sheds"
        return f"{faction_name.strip()} Clubroom"

    if has_tag(scen_key, "cyberpunk"):
        if any(k in name_l for k in ("corp", "industries", "systems", "biotech")): return f"{faction_name.strip()} Corporate Plaza Tower"
        if any(k in name_l for k in ("netrunner", "hacker", "cipher")): return f"{faction_name.strip()} Subnet Haven"
        return f"{faction_name.strip()} Neon Hideout"

    if any(k in name_l for k in ("fleet", "navy", "aeronaut", "dirigible", "airship", "starship", "flotilla", "armada")):
        if has_tag(scen_key, "steampunk"):
            return f"{faction_name.strip()} Aerodrome Gantry"
        return f"{faction_name.strip()} Command Bridge"

    if has_tag(scen_key, "space") or has_tag(scen_key, "sci_fi"):
        return f"{faction_name.strip()} Orbital Command Station"

    if any(k in name_l for k in ("inquisit", "witch hunter", "witch-hunter", "purifier", "heretic hunter")):
        return f"{faction_name.strip()} Iron Sanctum & Citadel"

    if re.search(r'\bcults?\b', name_l) or any(k in name_l for k in ("coven", "necroman", "eldritch", "harbinger", "blood pact")):
        return f"{faction_name.strip()} Hidden Catacomb & Altar"

    if any(k in name_l for k in ("union", "boilermaker", "steamfitter", "smelter", "foundry", "machinist")):
        return f"{faction_name.strip()} Foundry & Labor Hall"

    if any(k in name_l for k in ("merchant", "caravan", "trade", "consortium", "bourse", "banking")):
        return f"{faction_name.strip()} Grand Exchange & Trading Post"

    if any(k in name_l for k in ("scavenger", "salvage", "scrapper", "junk", "waste reclaimer")):
        return f"{faction_name.strip()} Scrapyard Depot & Workshop"

    if has_tag(scen_key, "post_apocalypse"):
        return f"{faction_name.strip()} Fortified Outpost"

    if any(k in name_l for k in ("alchem", "apothecary", "potion", "distill", "elixir", "crucible", "transmutation")):
        if has_tag(scen_key, "steampunk"):
            return f"{faction_name.strip()} Laboratory & Workshop"
        return f"{faction_name.strip()} Alchemical Sanctuary"

    if any(k in name_l for k in ("academy", "institute", "university", "research", "conservatory")):
        return f"{faction_name.strip()} Grand Hall"

    return f"{faction_name.strip()} Guildhall"


# ---------------------------------------------------------------- Anomalous Incursions 5-Tier Promotion Meter
ANOMALOUS_PROMOTION_TIERS: List[Dict[str, Any]] = [
    {"tier": 1, "title": "Probationary Agent",   "min_rep": 0,  "max_rep": 19,  "daily_salary": 50,  "next_tier_rep": 20},
    {"tier": 2, "title": "Junior Operative",     "min_rep": 20, "max_rep": 44,  "daily_salary": 90,  "next_tier_rep": 45},
    {"tier": 3, "title": "Senior Operative",     "min_rep": 45, "max_rep": 69,  "daily_salary": 140, "next_tier_rep": 70},
    {"tier": 4, "title": "Special Investigator", "min_rep": 70, "max_rep": 89,  "daily_salary": 200, "next_tier_rep": 90},
    {"tier": 5, "title": "Elite Agent",          "min_rep": 90, "max_rep": 100, "daily_salary": 300, "next_tier_rep": 100},
]

ANOMALOUS_JOINABLE_ARCHETYPES = {
    "public_agency",
    "private_agency_1",
    "private_agency_2",
    "monastic_order",
    "cult_faction",
    "clandestine_faction",
}
ANOMALOUS_OUTLAW_ARCHETYPES = {"cult_faction", "clandestine_faction"}
ANOMALOUS_DISTRUSTED_ARCHETYPES: set[str] = set()
SCHOOL_CLUB_CATEGORIES = {"council", "club", "delinquents", "sports", "nsfw_club", "school_club", "discipline"}

_DEFAULT_FACTION_SPEC: Dict[str, Any] = {
    "joinable_adult": True,
    "outlaw": False,
    "daily_salary_enabled": False,
    "rank_titles": tuple(t["title"] for t in ANOMALOUS_PROMOTION_TIERS),
    "rivals": (),
    "allowed_boards": {"public_agency", "freelance_app", "story_quest"},
    "blocked_shop_factions": set(),
    "shop_price_mult": 1.0,
    "shop_element_bias": (),
    "shop_bias_bonus": 0.0,
    "hq_id": "",
    "entrance_id": "",
    "vault_nodes": set(),
    "extraction": {"node_id": "loc_hosp_emergency_triage", "fee_pct": 0.10, "fee_cap": 100},
    "pact_tithe_mult": 1.0,
    "allow_low_tier_unregulated_scrub": False,
    "live_capture": {"rep": 0, "mp_restore_pct": 0.0, "gold": 0},
    "bonus_resonator_charges": 0,
    "overdraw_remnant_chance": 0.40,
    "harvest_gold_mult": 1.0,
    "bounty_gold_mult": 1.0,
    "fence_resale_mult": 1.0,
    "wiretap_boards": set(),
}

ANOMALOUS_FACTION_SPECS: Dict[str, Dict[str, Any]] = {
    "public_agency": {
        **_DEFAULT_FACTION_SPEC,
        "daily_salary_enabled": True,
        "rivals": ("cult_faction", "clandestine_faction"),
        "allowed_boards": {"public_agency", "freelance_app", "story_quest"},
        "shop_price_mult": 0.50,
        "hq_id": "loc_agency_hq",
        "entrance_id": "loc_hq_main_lobby",
        "vault_nodes": {"loc_hq_containment_sector"},
        "extraction": {"node_id": "loc_hq_medical_bay", "fee_pct": 0.0, "fee_cap": 0},
    },
    "private_agency_1": {
        **_DEFAULT_FACTION_SPEC,
        "rivals": ("private_agency_2", "cult_faction", "clandestine_faction"),
        "allowed_boards": {"private_agency_1", "public_agency", "freelance_app", "story_quest"},
        "shop_price_mult": 1.35,
        "hq_id": "loc_private_hq_1",
        "entrance_id": "sub_priv1_entrance",
        "vault_nodes": {"sub_priv1_vault"},
    },
    "private_agency_2": {
        **_DEFAULT_FACTION_SPEC,
        "rivals": ("private_agency_1", "cult_faction", "clandestine_faction"),
        "allowed_boards": {"private_agency_2", "public_agency", "freelance_app", "story_quest"},
        "shop_price_mult": 1.35,
        "hq_id": "loc_private_hq_2",
        "entrance_id": "sub_priv2_entrance",
        "vault_nodes": {"sub_priv2_vault"},
    },
    "monastic_order": {
        **_DEFAULT_FACTION_SPEC,
        "rivals": ("cult_faction", "clandestine_faction"),
        "allowed_boards": {"monastic_order", "public_agency", "freelance_app", "story_quest"},
        "shop_price_mult": 0.0,
        "hq_id": "loc_eastern_temple",
        "entrance_id": "loc_et_main_sanctuary",
        "vault_nodes": {"loc_et_five_story_pagoda"},
        "extraction": {"node_id": "loc_et_main_sanctuary", "fee_pct": 0.0, "fee_cap": 0},
    },
    "cult_faction": {
        **_DEFAULT_FACTION_SPEC,
        "outlaw": True,
        "rank_titles": (
            "Veiled Initiate",
            "Rift Acolyte",
            "Resonant Conduit",
            "Cantor of Fractures",
            "Sanctum Hierophant",
        ),
        "rivals": ("public_agency", "private_agency_1", "private_agency_2", "monastic_order", "clandestine_faction"),
        "allowed_boards": {"cult_faction", "freelance_app", "story_quest"},
        "blocked_shop_factions": {"public_agency"},
        "shop_price_mult": 0.85,
        "shop_element_bias": ("aether", "bio"),
        "shop_bias_bonus": 0.25,
        "hq_id": "loc_cult_sanctum_hq",
        "entrance_id": "sub_cult_entrance",
        "vault_nodes": {"sub_cult_cells", "sub_cult_altar"},
        "extraction": {"node_id": "sub_cult_apotheca", "fee_pct": 0.0, "fee_cap": 0},
        "pact_tithe_mult": 0.50,
        "allow_low_tier_unregulated_scrub": True,
        "live_capture": {"rep": 5, "mp_restore_pct": 0.25, "gold": 0},
        "bonus_resonator_charges": 1,
        "overdraw_remnant_chance": 0.20,
    },
    "clandestine_faction": {
        **_DEFAULT_FACTION_SPEC,
        "outlaw": True,
        "rank_titles": (
            "Street Cutout",
            "Relic Runner",
            "Black-Bag Fixer",
            "Senior Cleaner",
            "Directorate Broker",
        ),
        "rivals": ("public_agency", "private_agency_1", "private_agency_2", "monastic_order", "cult_faction"),
        "allowed_boards": {"clandestine_faction", "freelance_app", "story_quest"},
        "blocked_shop_factions": {"public_agency"},
        "shop_price_mult": 1.15,
        "shop_element_bias": ("electric", "physical"),
        "shop_bias_bonus": 0.25,
        "hq_id": "loc_clandestine_syndicate_hq",
        "entrance_id": "sub_synd_entrance",
        "vault_nodes": {"sub_synd_pens"},
        "extraction": {"node_id": "sub_synd_lab", "fee_pct": 0.10, "fee_cap": 100},
        "live_capture": {"rep": 0, "mp_restore_pct": 0.0, "gold": 50},
        "harvest_gold_mult": 1.25,
        "bounty_gold_mult": 1.35,
        "fence_resale_mult": 1.40,
        "wiretap_boards": {"clandestine_faction", "freelance_app"},
    },
}


def get_anomalous_faction_spec(archetype_key: str = "") -> Dict[str, Any]:
    """Return the declarative specification dict for an Anomalous Incursions faction archetype."""
    arch = str(archetype_key or "").strip().lower()
    return dict(ANOMALOUS_FACTION_SPECS.get(arch, _DEFAULT_FACTION_SPEC))


def faction_bonus_active(archetype_key: str, f_state: Mapping[str, Any] | None) -> bool:
    """Return True when the player actively belongs to `archetype_key` without a 0-Rep suspension hold."""
    if not isinstance(f_state, Mapping):
        return False
    arch = str(archetype_key or "").strip().lower()
    cur_arch = str(f_state.get("faction_archetype_key") or "").strip().lower()
    return bool(arch and cur_arch == arch and not bool(f_state.get("salary_ration_suspended", False)))


def get_anomalous_promotion_tiers_for_archetype(archetype_key: str = "") -> List[Dict[str, Any]]:
    """Return the 5-tier Promotion ladder customized with bespoke rank titles and daily_salary for `archetype_key`."""
    spec = get_anomalous_faction_spec(archetype_key)
    titles = spec.get("rank_titles") or tuple(t["title"] for t in ANOMALOUS_PROMOTION_TIERS)
    sal_on = bool(spec.get("daily_salary_enabled"))
    tiers: List[Dict[str, Any]] = []
    for idx, base in enumerate(ANOMALOUS_PROMOTION_TIERS):
        row = dict(base)
        if idx < len(titles):
            row["title"] = str(titles[idx])
        if not sal_on:
            row["daily_salary"] = 0
        tiers.append(row)
    return tiers
