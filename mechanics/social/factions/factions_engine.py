from __future__ import annotations
"""
Modular Factions & Reputation Engine for Hikayat.

Handles -100 to +100 faction reputation tracking, tier lookups, social skill check modifiers,
symbiotic contact score integration, LLM prompt context formatting, procedural leadership
roster generation, promotion trial directives, and NPC affiliation probability by scenario.
"""
import random
import re
from typing import Dict, Any, List, Optional, Mapping
from catalogs import scenario_data
from mechanics.world.locations.seeds import is_school_scenario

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


# ---------------------------------------------------------------- Procedural Leadership Roster Generator
def _random_npc_name(used: set, scen_key: str = "") -> str:
    """Generate a unique scenario-accurate NPC name not already in `used`."""
    from catalogs import namegen
    for _ in range(50):
        name = namegen.generate_person_name(scen_key or "fantasy")
        if name not in used:
            return name
    return namegen.generate_person_name(scen_key or "fantasy")


def generate_procedural_leadership_roster(arg1: str, arg2: str = "",
                                          arg3: str = "") -> List[Dict[str, Any]]:
    """
    Lazily generate a full leadership roster with unique random NPC names for each rank tier.
    Accepts (template, scen_key), (faction_name, template, scen_key), or keyword arguments.
    Returns list ordered rank 4 (leader) down to rank 1 (entry).
    Each entry: {rank, title, name, is_player, is_vacant}
    """

    # Disambiguate arguments
    template = ""
    scen_key = ""
    faction_name = ""

    known_templates = set(FACTION_HIERARCHIES.keys())
    known_scenarios = set(scenario_data.load_scenarios().keys())
    args = [a for a in (arg1, arg2, arg3) if a]

    for a in args:
        if a in known_templates and not template:
            template = a
        elif a in known_scenarios:
            scen_key = a
        elif not faction_name:
            faction_name = a

    if not template:
        if faction_name:
            template = guess_hierarchy_template(faction_name, scen_key)
        else:
            template = "default"

    tiers = get_hierarchy(template)
    used_names: set = set()
    roster = []
    for tier in reversed(tiers):  # Build from highest rank first
        name = _random_npc_name(used_names, scen_key)
        used_names.add(name)
        roster.append({
            "rank": tier["rank"],
            "title": tier["title"],
            "name": name,
            "is_player": False,
            "is_vacant": False,
        })
    roster.sort(key=lambda x: x["rank"], reverse=True)
    return roster


def promote_player_in_roster(roster: List[Dict[str, Any]], player_name: str,
                              new_rank: int, template: str) -> List[Dict[str, Any]]:
    """
    Usurp the NPC at new_rank, place the player there, and shift the displaced NPC down.
    Returns the updated roster.
    """
    new_title = get_rank_title(template, new_rank)
    displaced_npc = None

    updated = []
    for entry in roster:
        if entry["rank"] == new_rank:
            displaced_npc = entry.get("name") if not entry.get("is_player") else None
            updated.append({
                "rank": new_rank,
                "title": new_title,
                "name": player_name,
                "is_player": True,
                "is_vacant": False,
            })
        else:
            updated.append(dict(entry))

    # Shift displaced NPC to rank - 1 if a slot exists and is held by an NPC
    if displaced_npc:
        lower_rank = new_rank - 1
        if lower_rank >= 1:
            for entry in updated:
                if entry["rank"] == lower_rank and not entry.get("is_player"):
                    entry["name"] = displaced_npc
                    break

    updated.sort(key=lambda x: x["rank"], reverse=True)
    return updated


def remove_player_from_roster(roster: List[Dict[str, Any]], player_name: str,
                               template: str, scen_key: str = "") -> List[Dict[str, Any]]:
    """Remove the player from the roster and replace their slot with a new procedural NPC."""
    used = {e["name"] for e in roster if not e.get("is_player")}
    updated = []
    for entry in roster:
        if entry.get("is_player") and entry.get("name") == player_name:
            new_name = _random_npc_name(used, scen_key)
            used.add(new_name)
            updated.append({
                "rank": entry["rank"],
                "title": entry["title"],
                "name": new_name,
                "is_player": False,
                "is_vacant": False,
            })
        else:
            updated.append(dict(entry))
    updated.sort(key=lambda x: x["rank"], reverse=True)
    return updated


def get_incumbent_at_rank(roster: List[Dict[str, Any]], target_rank: int) -> Optional[str]:
    """Return the name of whoever currently holds target_rank, or None if vacant/player."""
    for entry in roster:
        if entry["rank"] == target_rank:
            return entry.get("name") if not entry.get("is_player") else None
    return None


# ---------------------------------------------------------------- Promotion Trial Directives
def get_promotion_trial_directive(current_rank: int, target_rank: int,
                                  incumbent_name: str, faction_name: str,
                                  template: str, scen_key: str) -> str:
    """Build the LLM system directive string for a promotion trial scene."""
    from catalogs.scenario_data import has_tag
    target_title = get_rank_title(template, target_rank)
    is_top = any(t.get("is_leader") and t["rank"] == target_rank for t in get_hierarchy(template))
    inc = incumbent_name or "the current holder"

    if template in ("alchemy", "academy"):
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a Masterwork Symposium Defense. The player must synthesize "
                f"or defend an unprecedented alchemical formula or academic magnum opus before the senior council."
            )
            choices_note = (
                "Generate 3 choices: (1) precision distillation or formula proof [INT 9], "
                "(2) experimental catalyst discovery [PER 8], (3) symposium defense rhetoric [CHA 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to formulate a complex experimental elixir or solve an advanced scholarly treatise."
            )
            choices_note = (
                "Generate 3 choices: (1) rigorous analytical synthesis [INT 7], "
                "(2) rare reagent extraction [PER 7], (3) hazardous distillation endurance [END 6]."
            )
    elif template == "union":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a Master Machining & Pressure Overhaul before the union delegates. "
                f"The player must repair a catastrophic steam boiler failure and win the assembly vote."
            )
            choices_note = (
                "Generate 3 choices: (1) thermodynamic schematic redesign [INT 9], "
                "(2) high-pressure manual valve overhaul [STR 8], (3) union floor rally speech [CHA 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) demands the player "
                f"forge an intricate precision mechanism or resolve an industrial plant bottleneck."
            )
            choices_note = (
                "Generate 3 choices: (1) precision lathe machining [INT 7], "
                "(2) furnace heat endurance [END 7], (3) mechanical repair [STR 6]."
            )
    elif template == "fleet":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a Flagship Tactical Simulation Drill. The player must navigate "
                f"a catastrophic fleet ambush and out-maneuver the incumbent's battle formation."
            )
            choices_note = (
                "Generate 3 choices: (1) tactical spatial navigation [INT 9], "
                "(2) precision evasive helm maneuvers [PER 8], (3) fleet-wide command presence [CHA 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to pilot a high-risk reconnaissance run through dangerous turbulence or hostile patrol grids."
            )
            choices_note = (
                "Generate 3 choices: (1) high-speed evasive piloting [AGI 7], "
                "(2) long-range sensor analysis [PER 7], (3) engine power rerouting [INT 6]."
            )
    elif template == "merchant":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a High-Stakes Bourse Auction & Trade Monopoly Play. "
                f"The player must corner the market and negotiate dominant commercial terms before the merchant council."
            )
            choices_note = (
                "Generate 3 choices: (1) ruthless market rhetoric & bluff [CHA 9], "
                "(2) speculative arbitrage calculations [INT 8], (3) appraisal of hidden counterfeit assets [PER 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) demands the player "
                f"secure a lucrative new trade contract or resolve an escalating tariff dispute."
            )
            choices_note = (
                "Generate 3 choices: (1) commercial persuasion [CHA 7], "
                "(2) ledger audit & fiscal analysis [INT 7], (3) cargo inspection [PER 6]."
            )
    elif template == "inquisition":
        if is_top:
            trial_desc = (
                f"{inc} convenes a High Inquisitorial Tribunal & Trial of Purity. The player must root out "
                f"a hidden heresy within the chapterhouse and withstand the sacred rite of unyielding conviction."
            )
            choices_note = (
                "Generate 3 choices: (1) canonical theological interrogation [INT 9], "
                "(2) uncovering hidden unholy marks [PER 8], (3) endurance against demonic psychic taint [END 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to track down a fugitive rogue occultist or cleanse an active defiled site."
            )
            choices_note = (
                "Generate 3 choices: (1) tracking occult residue [PER 7], "
                "(2) rite of banishment [INT 7], (3) combat purge of monstrosities [STR 7]."
            )
    elif template == "cult":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a Forbidden Rite of Ascension before the dark entity. "
                f"The player must commune directly with the abyss and assert psychic dominance over the covenant."
            )
            choices_note = (
                "Generate 3 choices: (1) forbidden eldritch incantations [INT 9], "
                "(2) psychic will against eldritch madness [END 8], (3) commanding the lesser acolytes [CHA 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) demands the player "
                f"harvest a sacred blood essence or decipher an ancient cursed tablet."
            )
            choices_note = (
                "Generate 3 choices: (1) occult cipher translation [INT 7], "
                "(2) shadow stealth infiltration [AGI 7], (3) relic attunement [PER 6]."
            )
    elif template == "scavenger":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a High-Danger Salvage Run in a collapsing pre-war ruin or derelict core. "
                f"The player must extract a legendary intact power reactor before rival scavengers or lethal hazards."
            )
            choices_note = (
                "Generate 3 choices: (1) structural hazard appraisal [PER 9], "
                "(2) navigating lethal radiation debris [AGI 8], (3) prying loose heavy bulkhead salvage [STR 8]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to recover, diagnose, and field-repair a severely damaged piece of advanced machinery."
            )
            choices_note = (
                "Generate 3 choices: (1) scrap jury-rigging [INT 7], "
                "(2) component scavenging [PER 7], (3) heavy scrap hauling [STR 6]."
            )
    elif is_school_scenario(scen_key):
        if is_top:
            trial_desc = (
                f"{inc} refuses to step down without a fight. They challenge the player to a full "
                f"student-body election or public showcase debate in front of the entire school."
            )
            choices_note = (
                "Generate 3 choices: (1) rhetoric speech [CHA 9], "
                "(2) logic argument [INT 8], (3) improvised performance [PER 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to prove their competence by managing a campus emergency or event crisis."
            )
            choices_note = (
                "Generate 3 choices: (1) organizational task [INT 7], "
                "(2) social diplomacy [CHA 8], (3) creative solution [PER 6]."
            )
    elif has_tag(scen_key, "fantasy") or has_tag(scen_key, "grimdark") or has_tag(scen_key, "dark_fantasy") or has_tag(scen_key, "steampunk"):
        if is_top:
            trial_desc = (
                f"{inc} steps into the sacred arena for a formal honor sparring duel — non-lethal, "
                f"the loser yields at 0 HP. Set `sparring: true` in the combat entity."
            )
            choices_note = (
                "Generate 3 combat choices: (1) strength assault [STR 9], "
                "(2) agility counter [AGI 8], (3) tactical feint [INT 7]."
            )
        else:
            trial_desc = (
                f"{inc} demands the player complete a dangerous field test that previously stumped them."
            )
            choices_note = (
                "Generate 3 choices: (1) endurance [END 7], (2) perception [PER 7], (3) strength [STR 8]."
            )
    elif has_tag(scen_key, "cyberpunk") or has_tag(scen_key, "space") or has_tag(scen_key, "sci_fi"):
        if is_top:
            trial_desc = (
                f"{inc} refuses to relinquish authority. The player must outmaneuver them in a boardroom "
                f"power play using leverage, data, or allies to force a resignation."
            )
            choices_note = (
                "Generate 3 choices: (1) present data leverage [INT 9], "
                "(2) persuade stakeholders [CHA 8], (3) hack private files [AGI 8]."
            )
        else:
            trial_desc = (
                f"{inc} sets up a live field contract — the player must complete it faster and cleaner."
            )
            choices_note = (
                "Generate 3 choices: (1) netrunning [INT 7], (2) stealth [AGI 7], (3) social engineering [CHA 7]."
            )
    else:
        trial_desc = (
            f"{inc} issues a formal challenge to prove the player's merit for "
            f"the position of {target_title} in {faction_name}."
        )
        choices_note = (
            "Generate 3 distinct skill check choices across STR, CHA, and INT. "
            "All represent different approaches to prove worthiness for this promotion."
        )

    return (
        f"FACTION PROMOTION TRIAL DIRECTIVE:\n"
        f"- Player challenges for rank [{target_title}] in [{faction_name}].\n"
        f"- Incumbent: {inc} (current holder of rank {target_rank}).\n"
        f"- Trial: {trial_desc}\n"
        f"- {choices_note}\n"
        f"- On success: narrate {inc} conceding defeat and the promotion being formally granted. "
        f"Set `faction_promotion_result` to 'success' in JSON outcome.\n"
        f"- On failure: {inc} retains rank. Tell the player to train harder and return. "
        f"Set `faction_promotion_result` to 'failure'. No permanent rep penalty on failure."
    )


# ---------------------------------------------------------------- NPC Affiliation
def get_npc_affiliation_chance(scen_key: str) -> float:
    """Return probability (0.0-1.0) that a newly generated NPC belongs to a faction."""
    if is_school_scenario(scen_key) or scenario_data.is_anomalous_high_school_scenario(scen_key):
        return 0.75
    return 0.40


def should_npc_have_faction(scen_key: str) -> bool:
    """Roll against faction affiliation probability for a newly generated NPC."""
    return random.random() < get_npc_affiliation_chance(scen_key)


# ---------------------------------------------------------------- Social Modifiers
def get_player_faction_social_modifier(player_faction_id: str, npc_faction_id: str,
                                       player_rep_score: int, is_rival: bool = False) -> int:
    """
    Return the social check modifier when interacting with an NPC based on faction alignment.
    Same faction: +2 | Rival faction: -2 to -3 | Unrelated: 0
    """
    if not player_faction_id or not npc_faction_id:
        return 0
    pid = (player_faction_id or "").strip().lower()
    nid = (npc_faction_id or "").strip().lower()
    if pid == nid:
        return 2
    if is_rival:
        tier_level = get_faction_tier(player_rep_score)["tier_level"]
        return -3 if tier_level <= -3 else -2
    return 0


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


def is_school_club_faction(faction: Dict[str, Any] | None) -> bool:
    """Returns True if `faction` is a High School Club / Student Council / Delinquent Gang rather than an Anomalous Agency."""
    if not isinstance(faction, dict):
        return False
    if str(faction.get("faction_domain") or "").strip().lower() == "school_club":
        return True
    cat = str(faction.get("category") or "").strip().lower()
    if cat in SCHOOL_CLUB_CATEGORIES:
        return True
    arch = infer_anomalous_faction_archetype(faction)
    if arch in ("public_agency", "private_agency_1", "private_agency_2", "monastic_order", "cult_faction", "clandestine_faction"):
        return False
    tmpl = str(faction.get("hierarchy_template") or "").strip().lower()
    if tmpl in ("council", "club", "delinquents", "discipline"):
        return True
    return False


_MAJOR_CLUB_FACILITY_SPECS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("student council office", ("loc_student_council_facility",)),
    ("campus auditorium & drama theater", ("loc_drama_club_facility",)),
    ("varsity athletic directorate & gymnasium", ("bld_school_athletics", "loc_school_athletics")),
    ("velvet basement salon", ("loc_nsfw_club_facility",)),
)


def validate_major_club_subroom_action(
    session_id: int,
    faction: Mapping[str, Any] | None,
    action: str,
    current_loc: str,
    scen_key: str = "",
) -> str | None:
    """
    Enforces strict sub-room specialization (D1) when the player is inside one of the
    4 Major School Club Tier 2 facilities on a 3-tier path (Zone -> Facility -> Room).
    Minor clubs and 2-tier paths remain unrestricted.
    """
    if not session_id or not isinstance(faction, Mapping) or not current_loc:
        return None
    curr_parts = [p.strip() for p in str(current_loc).replace("->", "➔").split("➔") if p.strip()]
    if len(curr_parts) < 3:
        return None

    target_hq_low = str(faction.get("hq_location_id") or "").strip().lower()
    target_hq_nid = str(faction.get("hq_node_id") or "").strip().lower()
    curr_fac_low = curr_parts[1].lower()
    matched_major_fac = ""
    for fac_nm, node_ids in _MAJOR_CLUB_FACILITY_SPECS:
        target_owns_fac = (fac_nm in target_hq_low) or (target_hq_nid in node_ids)
        player_in_fac = (fac_nm in curr_fac_low) or (curr_fac_low == fac_nm)
        if target_owns_fac and player_in_fac:
            matched_major_fac = fac_nm
            break
    if not matched_major_fac:
        return None

    act_low = str(action or "").strip().lower()
    if act_low in ("join", "transfer", "rest", "promote", "challenge_leader"):
        import db
        here_fac = db.get_faction_by_hq(session_id, current_loc)
        target_fid = str(faction.get("faction_id") or "").strip().lower()
        if not here_fac or str(here_fac.get("faction_id") or "").strip().lower() != target_fid:
            return f"Move to {faction.get('name', 'this club')}'s core HQ chamber before performing HQ operations."
        return None
    if act_low == "quartermaster":
        from mechanics.world.locations import location_has_merchant_shop
        if not location_has_merchant_shop(current_loc, scen_key=scen_key):
            return f"Move to {faction.get('name', 'this club')}'s Quartermaster / Supply Counter room to access requisition gear."
        return None
    if act_low == "bounty":
        from mechanics.world.locations import location_has_bounty_board
        if not location_has_bounty_board(current_loc, scen_key=scen_key):
            return f"Move to {faction.get('name', 'this club')}'s Notice Board / Ledger room to browse club assignments."
        return None
    return None


def check_rival_or_hostile_turf_block(
    session_id: int,
    faction: Mapping[str, Any] | None,
    user_id: int | None = None,
    session: Mapping[str, Any] | None = None,
) -> str | None:
    """
    Returns an explanatory block message when a rival group member or negatively-viewed
    character attempts to use a faction's safehouse rest or quartermaster stash.
    """
    if not session_id or not isinstance(faction, Mapping):
        return None
    import db

    target_fid = str(faction.get("faction_id") or "").strip().lower()
    target_name = str(faction.get("name") or "this group")
    cat = str(faction.get("category") or "").strip().lower()
    tmpl = str(faction.get("hierarchy_template") or "").strip().lower()
    is_gang = cat == "delinquents" or tmpl == "delinquents"
    rep = int(faction.get("reputation_score") or 0)
    if (is_gang and rep < 0) or (not is_gang and rep <= -31):
        return f"Hostile standing ({rep:+d} Rep) with {target_name} bars you from using their safehouse rest or supply stash."

    eff_sess = dict(session) if isinstance(session, Mapping) else (db.get_session(session_id) or {})
    lookup_uid = user_id or eff_sess.get("host_user_id")
    player_fids: set[str] = set()
    if lookup_uid:
        char = db.get_character(int(lookup_uid), session_id=session_id)
        jf = str((char or {}).get("joined_faction_id") or "").strip().lower()
        if jf:
            player_fids.add(jf)
    anom_state = eff_sess.get("anomalous_faction_state") if isinstance(eff_sess.get("anomalous_faction_state"), Mapping) else {}
    joined_club = str(anom_state.get("joined_club_name") or "").strip().lower().replace(" ", "_")
    if joined_club:
        player_fids.add(joined_club)

    target_rivals = {str(r).strip().lower() for r in (faction.get("rival_faction_ids") or []) if r}
    for pfid in player_fids:
        if not pfid or pfid == target_fid:
            continue
        if pfid in target_rivals:
            return f"Rival crew affiliation bars you from using {target_name}'s safehouse rest or supply stash."
        pf = db.get_faction(session_id, pfid)
        if pf:
            peer_rivals = {str(r).strip().lower() for r in (pf.get("rival_faction_ids") or []) if r}
            if target_fid in peer_rivals:
                return f"Rival crew affiliation with {pf.get('name', pfid)} bars you from using {target_name}'s safehouse rest or supply stash."
    return None


def validate_faction_hq_action_access(
    session_id: int,
    user_id: int | None,
    faction: Mapping[str, Any] | None,
    action: str,
    session: Mapping[str, Any] | None = None,
) -> tuple[bool, str, int]:
    """
    Headless single source of truth validating HQ actions (`rest`, `quartermaster`, `bounty`)
    across FastAPI and Discord adapters. Returns `(allowed, reason, http_status)`.
    """
    if not isinstance(faction, Mapping):
        return False, "Faction not found.", 404
    import db as _db
    from catalogs import scenario_data as _sd

    eff_sess = dict(session) if isinstance(session, Mapping) else (_db.get_session(session_id) or {})
    scen_key = str(eff_sess.get("scenario") or "fantasy")
    act = str(action or "").strip().lower()
    fac_name = str(faction.get("name") or "this faction")
    rep = int(faction.get("reputation_score") or 0)
    tier = get_faction_tier(rep)

    if act in ("rest", "quartermaster"):
        turf_block = check_rival_or_hostile_turf_block(session_id, faction, user_id, eff_sess)
        if turf_block:
            return False, turf_block, 403

    is_anom = _sd.is_anomalous_incursions_scenario(scen_key)
    is_club = is_school_club_faction(dict(faction))
    is_spirit_court = (
        str(faction.get("category") or "").strip().lower() == "spirit_court"
        or str(faction.get("hierarchy_template") or "").strip().lower() == "spirit_court"
        or str(faction.get("faction_id") or "").strip().lower()
        in ("faction_spirit_kitsune", "faction_spirit_bunian", "faction_spirit_ghoul")
    )

    if is_spirit_court:
        from mechanics.magic.spells.spirit_court_perks import resolve_village_key_for_spirit_faction
        from mechanics.narrative.quests.spirit_court_bounties import is_spirit_court_bounty_board_eligible

        sc_vk = resolve_village_key_for_spirit_faction(faction)
        if act == "bounty":
            if not sc_vk or not is_spirit_court_bounty_board_eligible(session_id, sc_vk, rep):
                return (
                    False,
                    f"{fac_name} has sealed its commission board until exile atonement is completed (Standing > -61 required).",
                    403,
                )
            return True, "", 200
        if act == "rest":
            if rep < 1 or (sc_vk and not is_spirit_court_bounty_board_eligible(session_id, sc_vk, rep)):
                return (
                    False,
                    f"Threshold Guest standing (1+) with {fac_name} is required for complimentary safe rest.",
                    403,
                )
            return True, "", 200
        if act == "quartermaster":
            return (
                False,
                f"{fac_name} trades directly through enclave apothecary stalls and Night Market wing artisans.",
                400,
            )
        if act in ("join", "transfer", "leave", "promote", "challenge_leader"):
            return (
                False,
                f"{fac_name} is an autonomous Spirit Court; formal enlistment is not used.",
                400,
            )
        return True, "", 200

    if is_anom and is_club:
        if act == "quartermaster":
            a_st = get_anomalous_faction_state(session_id, user_id=user_id)
            joined_club = str(a_st.get("joined_club_name") or "")
            if joined_club.lower() != fac_name.lower():
                return False, f"Club quartermaster equipment is reserved for active members of {fac_name}.", 403
        return True, "", 200

    if is_anom and not is_club:
        fac_arch = infer_anomalous_faction_archetype(dict(faction))
        a_st = get_anomalous_faction_state(session_id, user_id=user_id)
        player_arch = str(a_st.get("faction_archetype_key") or "freelancer").strip().lower()
        if act == "rest":
            if player_arch != fac_arch:
                return False, f"Safehouse recovery quarters at {fac_name} are restricted to enlisted operatives.", 403
            return True, "", 200
        if act == "quartermaster":
            if fac_arch == "public_agency" and player_arch in ANOMALOUS_OUTLAW_ARCHETYPES:
                return False, "Public Bureau HQ requisition stores blacklist unlicensed Cult and Syndicate operatives.", 403
            if fac_arch in (
                "private_agency_1", "private_agency_2", "monastic_order", "cult_faction", "clandestine_faction"
            ) and player_arch != fac_arch:
                return False, f"{fac_name} Quartermaster access is restricted exclusively to contracted operatives of this organization.", 403
            return True, "", 200
        if act == "bounty":
            if fac_arch == "public_agency" and player_arch in ANOMALOUS_OUTLAW_ARCHETYPES:
                return False, "Public Agency contract boards blacklist unlicensed Cult and Syndicate operatives.", 403
            if fac_arch != "public_agency" and player_arch != fac_arch:
                return False, f"Internal dispatch contracts for {fac_name} are restricted to its enlisted operatives.", 403
            return True, "", 200
        return True, "", 200

    if act == "rest" and tier["tier_level"] < 2:
        return False, "You need Liked standing or higher (+1 Rep) to use the faction safehouse rest.", 400
    return True, "", 200


def is_nsfw_salon_faction(faction: Mapping[str, Any] | None) -> bool:
    """Returns True if `faction` represents the hidden Velvet Basement Salon NSFW club."""
    if not isinstance(faction, Mapping):
        return False
    f_id = str(faction.get("faction_id") or "").strip().lower()
    f_cat = str(faction.get("category") or "").strip().lower()
    f_hq = str(faction.get("hq_location_id") or "").strip().lower()
    f_hq_nid = str(faction.get("hq_node_id") or "").strip().lower()
    return (
        f_cat == "nsfw_club"
        or f_hq_nid in ("loc_nsfw_club_facility", "loc_nsfw_faction_hq")
        or "velvet basement" in f_hq
        or "loc_nsfw_" in f_hq
        or f_id == "velvet_basement_salon"
    )


def validate_club_quartermaster_hours(faction: Mapping[str, Any] | None, current_minute: int | None) -> str | None:
    """
    Enforces D2 operating hours for school club quartermaster access:
    official school clubs operate 07:00–20:00 daily; Delinquent Gangs & Velvet Basement Salon operate 24/7.
    """
    if not isinstance(faction, Mapping) or not is_school_club_faction(dict(faction)):
        return None
    cat = str(faction.get("category") or "").strip().lower()
    tmpl = str(faction.get("hierarchy_template") or "").strip().lower()
    if cat == "delinquents" or tmpl == "delinquents" or is_nsfw_salon_faction(faction):
        return None
    safe_min = int(current_minute if current_minute is not None else 600) % 1440
    if 420 <= safe_min < 1200:
        return None
    return f"{faction.get('name', 'Club')} Quartermaster requisition counter is closed outside campus hours (07:00–20:00)."


def resolve_board_club_faction_for_location(
    session_id: int,
    location_str: str,
    scen_key: str = "",
) -> dict[str, Any] | None:
    """
    When the player is at a Major Club Notice Board sub-room or a Minor Club
    all-in-one Tier 3 HQ room, returns that owning club faction so notice board
    generation auto-scopes to club-specific contracts (+ Reputation rewards).
    Returns None for general campus boards and urban Agency HQs.
    """
    if not session_id or not location_str:
        return None
    import json as _json
    import db
    from mechanics.world.locations.seeds import is_major_school_club

    parts = [p.strip() for p in str(location_str).replace("->", "➔").split("➔") if p.strip()]
    leaf_low = (parts[-1] if parts else str(location_str)).lower()
    if any(
        g in leaf_low
        for g in (
            "school gate", "main gate", "front gate",
            "entrance foyer", "shoe lockers",
            "central courtyard", "main courtyard",
        )
    ):
        return None

    nid = db.resolve_node_id_from_location(session_id, location_str, prefer_facility=False)
    node = db.get_world_node(session_id, nid) if nid else None
    node_meta: dict[str, Any] = {}
    if node and node.get("state_json"):
        try:
            raw_st = node["state_json"]
            node_meta = _json.loads(raw_st) if isinstance(raw_st, str) else dict(raw_st)
        except Exception:
            node_meta = {}

    if node_meta.get("faction_name") and (node_meta.get("has_bounty_board") or node_meta.get("is_minor_club_hq")):
        f = db.get_faction(session_id, str(node_meta["faction_name"]))
        if f and is_school_club_faction(f):
            return f

    if (
        nid == "loc_nsfw_request_board"
        or (node and node.get("parent_id") == "loc_nsfw_club_facility" and node_meta.get("has_bounty_board"))
        or any(k in leaf_low for k in ("whispered favors", "secret ledger", "velvet request"))
    ):
        for f in (db.get_factions(session_id) or []):
            if is_nsfw_salon_faction(f):
                return f

    parent_id = str((node or {}).get("parent_id") or "").strip()
    major_fac_ids = {
        "loc_student_council_facility",
        "loc_drama_club_facility",
        "bld_school_athletics",
        "loc_school_athletics",
    }
    if parent_id in major_fac_ids and node_meta.get("has_bounty_board"):
        f = db.get_faction_by_hq(session_id, parent_id)
        if f and is_school_club_faction(f):
            return f

    board_leaf_to_fac = (
        (("campus directive", "petition board"), "loc_student_council_facility", "Student Council"),
        (("production callboard", "backstage casting"), "loc_drama_club_facility", "Drama Club"),
        (("tournament roster", "challenge board"), "bld_school_athletics", "Varsity Athletic Directorate"),
    )
    for kws, hq_nid, fallback_name in board_leaf_to_fac:
        if any(k in leaf_low for k in kws):
            f = db.get_faction_by_hq(session_id, hq_nid) or db.get_faction(session_id, fallback_name)
            if f and is_school_club_faction(f):
                return f

    # Minor school clubs (all-in-one Tier 3 HQ rooms)
    if len(parts) >= 3 or (nid and (nid.startswith("sub_club_") or nid in ("loc_old_storage_3b", "loc_gaming_clubroom", "loc_behind_gym_sheds", "loc_delinquent_boiler_den"))):
        cand = (db.get_faction_by_hq(session_id, nid) if nid else None) or db.get_faction_by_hq(session_id, location_str)
        if cand and is_school_club_faction(cand) and not is_major_school_club(cand.get("name", ""), cand.get("hq_location_id", "")):
            return cand
    return None


def get_faction_category_tag(faction: Dict[str, Any] | None, scenario_key: str = "") -> Dict[str, Any]:
    """
    Returns visual badge and classification metadata to cleanly differentiate
    School Clubs, Student Councils, and Campus Circles from external Anomalous Agencies,
    Syndicates, Guilds, and regular factions.
    """
    if not isinstance(faction, dict):
        return {
            "key": "faction",
            "domain": "regular",
            "is_school_club": False,
            "label": "Faction",
            "icon": "🚩",
            "color": "gray",
        }

    cat = str(faction.get("category") or "").strip().lower()
    tmpl = str(faction.get("hierarchy_template") or "").strip().lower()
    name_l = str(faction.get("name") or "").strip().lower()
    if cat == "spirit_court" or tmpl == "spirit_court":
        return {
            "key": "spirit_court",
            "domain": "spirit_world",
            "is_school_club": False,
            "is_joinable": False,
            "label": "Spirit Court",
            "icon": "⛩️",
            "color": "cyan",
        }
    arch = infer_anomalous_faction_archetype(faction)

    # 1. School & Campus Categories (High School Drama, Anomalous High School)
    if cat == "council" or tmpl == "council" or "student council" in name_l:
        if "athletic" in name_l or "varsity" in name_l or cat == "sports":
            return {
                "key": "athletics",
                "domain": "school",
                "is_school_club": True,
                "label": "Varsity Athletics",
                "icon": "🏆",
                "color": "amber",
            }
        return {
            "key": "student_council",
            "domain": "school",
            "is_school_club": True,
            "label": "Student Council",
            "icon": "🏛️",
            "color": "purple",
        }

    if cat == "discipline" or tmpl == "discipline" or "disciplinary" in name_l:
        return {
            "key": "discipline",
            "domain": "school",
            "is_school_club": True,
            "label": "Disciplinary Committee",
            "icon": "⚖️",
            "color": "blue",
        }

    if cat == "sports" or "athletic" in name_l or "varsity" in name_l:
        return {
            "key": "athletics",
            "domain": "school",
            "is_school_club": True,
            "label": "Varsity Athletics",
            "icon": "🏆",
            "color": "amber",
        }

    if cat in ("delinquents",) or tmpl == "delinquents" or "outcasts" in name_l or "gang" in name_l:
        return {
            "key": "delinquents",
            "domain": "school",
            "is_school_club": True,
            "label": "Campus Rebels",
            "icon": "🔥",
            "color": "red",
        }

    if cat in ("nsfw_club",) or "rendezvous" in name_l or "salon" in name_l or "circle" in name_l:
        return {
            "key": "campus_circle",
            "domain": "school",
            "is_school_club": True,
            "label": "Campus Circle",
            "icon": "✨",
            "color": "pink",
        }

    if cat in ("club", "school_club") or tmpl == "club" or "club" in name_l or is_school_club_faction(faction):
        return {
            "key": "school_club",
            "domain": "school",
            "is_school_club": True,
            "label": "School Club",
            "icon": "🎓",
            "color": "cyan",
        }

    # 2. Anomalous Incursions & External Agencies
    if arch == "public_agency" or cat == "public_agency":
        return {
            "key": "public_agency",
            "domain": "regular",
            "is_school_club": False,
            "label": "Public Agency",
            "icon": "🏢",
            "color": "blue",
        }

    if arch in ("private_agency_1", "private_agency_2", "private_agency") or cat in ("private_agency_1", "private_agency_2", "private_agency") or tmpl in ("corpo", "small_agency"):
        return {
            "key": "private_agency",
            "domain": "regular",
            "is_school_club": False,
            "label": "Private Agency",
            "icon": "🛡️",
            "color": "indigo",
        }

    if arch == "monastic_order" or cat == "monastic_order" or tmpl in ("monastic", "shrine") or ("order" in cat and "exorcist" in name_l):
        return {
            "key": "monastic_order",
            "domain": "regular",
            "is_school_club": False,
            "label": "Monastic Order",
            "icon": "⛩️",
            "color": "yellow",
        }

    if arch == "cult_faction" or cat in ("cult_faction", "cult") or tmpl == "cult":
        return {
            "key": "cult",
            "domain": "regular",
            "is_school_club": False,
            "label": "Occult Cult",
            "icon": "👁️",
            "color": "purple",
        }

    if arch == "clandestine_faction" or cat in ("clandestine_faction", "syndicate") or tmpl == "syndicate" or "syndicate" in name_l:
        return {
            "key": "syndicate",
            "domain": "regular",
            "is_school_club": False,
            "label": "Syndicate",
            "icon": "🗡️",
            "color": "slate",
        }

    # 3. Traditional RPG & General Factions
    if tmpl == "guild" or cat == "guild" or "guild" in name_l:
        return {
            "key": "guild",
            "domain": "regular",
            "is_school_club": False,
            "label": "Guild",
            "icon": "⚔️",
            "color": "emerald",
        }

    if tmpl == "order" or cat == "order" or "order" in name_l:
        return {
            "key": "order",
            "domain": "regular",
            "is_school_club": False,
            "label": "Order",
            "icon": "🛡️",
            "color": "blue",
        }

    return {
        "key": "faction",
        "domain": "regular",
        "is_school_club": False,
        "label": "Faction",
        "icon": "🚩",
        "color": "gray",
    }


def get_anomalous_promotion_tier_info(rep_score: int, faction_archetype_key: str = "") -> Dict[str, Any]:
    """Returns the 1-5 Promotion Tier dictionary for a 0-100 Anomalous Incursions reputation score."""
    clamped = max(0, min(100, int(rep_score or 0)))
    tiers = get_anomalous_promotion_tiers_for_archetype(faction_archetype_key)
    for t in tiers:
        if t["min_rep"] <= clamped <= t["max_rep"]:
            return dict(t)
    return dict(tiers[0])


def infer_anomalous_faction_archetype(faction: Dict[str, Any]) -> str:
    """Infers which of the 6 fixed Anomalous Incursions archetypes a faction belongs to."""
    if not isinstance(faction, dict):
        return ""
    cat = str(faction.get("category") or "").strip().lower()
    hier_check = str(faction.get("hierarchy_template") or "").strip().lower()
    if cat == "spirit_court" or hier_check == "spirit_court":
        return ""
    arch = str(faction.get("archetype_key") or "").strip().lower()
    if arch in ("public_agency", "private_agency_1", "private_agency_2", "monastic_order", "cult_faction", "clandestine_faction"):
        return arch
    if cat in ("public_agency", "private_agency_1", "private_agency_2", "monastic_order", "cult_faction", "clandestine_faction"):
        return cat
    hq = str(faction.get("hq_location_id") or "").lower()
    hq_node = str(faction.get("hq_node_id") or "").strip().lower()
    hier = str(faction.get("hierarchy_template") or "").strip().lower()
    notes = str(faction.get("notes") or "").lower()
    name_l = str(faction.get("name") or "").lower()
    if hq_node == "loc_agency_hq":
        return "public_agency"
    if hq_node == "loc_private_hq_1":
        return "private_agency_1"
    if hq_node == "loc_private_hq_2":
        return "private_agency_2"
    if hq_node in ("loc_eastern_temple", "zone_eastern_temple"):
        return "monastic_order"
    if hq_node == "loc_cult_sanctum_hq":
        return "cult_faction"
    if hq_node == "loc_clandestine_syndicate_hq":
        return "clandestine_faction"
    if (
        "loc_hq_executive_dispatch" in hq
        or "executive & tactical dispatch" in hq
        or "state-sanctioned" in notes
        or "taxpayer" in notes
    ):
        return "public_agency"
    if "loc_et_main_sanctuary" in hq or "monastic" in notes or "exorcist" in name_l or "shrine" in name_l:
        return "monastic_order"
    if (
        "regional tower hq" in hq
        or "corporate tower hq" in hq
        or "tower hq" in hq
        or "loc_private_hq_1" in hq
        or "in-house by corporate r&d" in notes
        or "defense and containment conglomerate" in notes
    ):
        return "private_agency_1"
    if (
        "field office hq" in hq
        or "office hq" in hq
        or "operations spire hq" in hq
        or "operations hq" in hq
        or "loc_private_hq_2" in hq
        or "rival private" in notes
        or "tight-budget local private" in notes
        or "ordinary commercial office" in notes
        or "partner-owned private investigation" in notes
        or "brick commercial suite" in notes
    ):
        return "private_agency_2"
    if "hidden sanctum" in hq or "loc_cult_sanctum_hq" in hq or "congregation" in notes or "worship" in notes:
        return "cult_faction"
    if "shadow exchange" in hq or "loc_clandestine_syndicate_hq" in hq or "black-budget" in notes:
        return "clandestine_faction"
    if hier == "bureau":
        return "public_agency"
    if hier == "small_agency":
        return "private_agency_2"
    if hier == "corpo":
        return "private_agency_1"
    if cat == "private_agency":
        return "private_agency_1"
    return cat


def get_anomalous_faction_perks_list(archetype_key: str, promotion_tier: int = 1, salary_suspended: bool = False) -> List[str]:
    """Returns the faction-specific perks & restrictions list for Anomalous Incursions."""
    arch = str(archetype_key or "").strip().lower()
    tiers = get_anomalous_promotion_tiers_for_archetype(arch)
    t_info = next((t for t in tiers if t["tier"] == max(1, min(5, int(promotion_tier or 1)))), tiers[0])
    if arch == "public_agency":
        sal_str = f"Daily Salary: {t_info['daily_salary']}G/day (Tier {t_info['tier']} {t_info['title']})"
        if salary_suspended:
            sal_str += " [SUSPENDED - Complete Mandatory Bounty to restore]"
        return [
            sal_str,
            "Bureau Requisition Discount: Permanent 50% OFF at all Public Agency HQ stores",
            "Taxpayer Mandate: 0G & 0 Loot from Official Bureau Bounties & Main Story Quests (confiscated by Bureau)",
            "Freelance Exception: Keep 100% Gold & Loot from Smartphone Freelance App, Daily Incursions & Random Encounters",
            "Daily Mandatory Dispatch: Must complete within the day or suffer -15 Rep & potential demotion",
            "Jurisdiction Lock: Cannot accept Private Agency or Monastic Order bounties",
        ]
    elif arch in ("private_agency", "private_agency_1"):
        return [
            "Commission Operative: 0G Daily Salary — earn full contract payouts and keep 100% of anomaly loot",
            "Special Ordnance Vault: Smart-linked & experimental gear (+20% Anomalous Tag chance & +1 Tier Bias) at 1.35x specialty markup",
            "Public Agency Shops: Permitted to purchase at 1.0x standard price (no discount)",
            "Cross-Contracting: May accept own Corporate Conglomerate, Public Agency (paid contract), & Smartphone Freelance bounties",
            "Daily Mandatory Dispatch: Must complete within the day or suffer -15 Rep with the conglomerate",
            "Non-Compete Clause: Barred from Independent Private Agency & Monastic Order bounties",
        ]
    elif arch == "private_agency_2":
        return [
            "Retained Specialist: 0G Daily Salary — earn full contract payouts and keep 100% of anomaly loot",
            "Custom Gunsmith & Specialty Broker Armory: Custom-tuned & ward-fitted gear (+20% Anomalous Tag chance & +1 Tier Bias) at 1.35x broker rate",
            "Public Agency Shops: Permitted to purchase at 1.0x standard price (no discount)",
            "Cross-Contracting: May accept own Independent Agency, Public Agency (paid contract), & Smartphone Freelance bounties",
            "Daily Mandatory Dispatch: Must complete within the day or suffer -15 Rep with your firm",
            "Non-Compete Clause: Barred from Corporate Conglomerate & Monastic Order bounties",
        ]
    elif arch == "monastic_order":
        ration_str = "Sacred Shrine Ration: 100% FREE (0G) items at Shrine Shop (limited to 3 sacred items/day; 0G resale)"
        if salary_suspended:
            ration_str += " [SUSPENDED - Complete Mandatory Bounty to restore]"
        return [
            "Ascetic Vow: 0G Daily Salary & 0G Order Bounty Fee — but keep 100% of combat gold & loot drops from anomalies",
            ration_str,
            "Public Agency Shops: Permitted to purchase at 1.0x standard price (no discount)",
            "Cross-Contracting: May accept Monastic Order, Public Agency (paid contract), & Smartphone Freelance bounties",
            "Daily Mandatory Rite: Must complete within the day or suffer -15 Rep with the Order",
        ]
    elif arch == "cult_faction":
        tithe_str = "Forbidden Apocrypha Reliquary: 0.85x Tithe Discount (+25% Aether/Bio & cursed stock, 24/7 HQ access)"
        pact_str = "Sanctum Pact Altar: -50% Pact Tithe/Offering credit cost & peaceful Tier I–II unregulated pact severance"
        capture_str = "Vessel Consecration: +5 Promotion Rep & +25% Max MP restore on live entity containment (keep Object Relics)"
        site_str = "Site & Extraction Mastery: +1 daily Field Resonator Charge (halved 20% Overdraw Remnant risk), 0G Apotheca extraction & Sanctum Rift-Bleed immunity"
        if salary_suspended:
            tithe_str += " [SUSPENDED - Complete Mandatory Liturgy to restore]"
            capture_str += " [SUSPENDED]"
            site_str = "Site & Extraction Mastery: 0G Apotheca extraction & Sanctum Rift-Bleed immunity (+1 Resonator Charge & 20% Overdraw Remnant [SUSPENDED])"
        return [
            f"Covenant Initiate: 0G Daily Salary (Tier {t_info['tier']} {t_info['title']}) — keep 100% bounty cash & anomaly loot",
            tithe_str,
            pact_str,
            capture_str,
            site_str,
            "Outlaw Blacklist: Barred from all 4 licensed agency boards & Public Bureau HQ stores (Own Board, Freelance App & Story Quests open)",
            "Daily Mandatory Liturgy: Must complete within the day or suffer -15 Rep with the Cult",
        ]
    elif arch == "clandestine_faction":
        bounty_str = "Hazard Cut & Fence Network: +35% Gold on Syndicate bounties & +40% Fence Sell Bonus on non-purchased loot"
        harvest_str = "Black-Vault Salvage: +50G Specimen Commission on live containment & +25% Harvest Gold from stabilized sites"
        if salary_suspended:
            bounty_str += " [SUSPENDED - Complete Mandatory Directive to restore]"
            harvest_str += " [SUSPENDED]"
        return [
            f"Shadow Broker Asset: 0G Daily Salary (Tier {t_info['tier']} {t_info['title']}) — keep 100% combat spoils & Object Relics",
            bounty_str,
            "Black-Budget Brokerage Armory: 1.15x Contraband Armory (+25% Electric/Physical, stealth & Faraday stock, 24/7 HQ access)",
            "Signal Wiretap: Auto-reveals disguised anomaly dossiers on Syndicate & Freelance bounties + Overwatch Jamming immunity",
            harvest_str,
            "Outlaw Blacklist: Barred from all 4 licensed agency boards & Public Bureau HQ stores (Own Board, Freelance App & Story Quests open)",
            "Daily Mandatory Directive: Must complete within the day or suffer -15 Rep with the Syndicate",
        ]
    else:
        return [
            "Independent Freelancer: No daily salary & no mandatory daily bounty quota",
            "Contract Freedom: May accept Public Agency contract bounties & Smartphone Freelance App bounties (keep all loot)",
            "Merchant Access: Standard 1.0x pricing at Public Agency & City shops (Private & Shrine member perks locked)",
            "Open Recruitment: Visit any joinable Faction HQ at any time to enlist as a Tier 1 Probationary Agent",
        ]


# ---------------------------------------------------------------- Perks Evaluation
def get_active_perks(
    faction: Dict[str, Any],
    player_rank: int,
    reputation_score: int,
    salary_suspended: bool = False,
) -> List[str]:
    """Return list of active perk strings based on the player's rank and reputation score."""
    is_spirit_court = (
        str(faction.get("category") or "").strip().lower() == "spirit_court"
        or str(faction.get("hierarchy_template") or "").strip().lower() == "spirit_court"
        or str(faction.get("faction_id") or "").strip().lower()
        in ("faction_spirit_kitsune", "faction_spirit_bunian", "faction_spirit_ghoul")
    )
    if is_spirit_court:
        from mechanics.magic.spells.spirit_court_perks import get_spirit_court_active_perks
        return get_spirit_court_active_perks(faction, reputation_score)

    arch = infer_anomalous_faction_archetype(faction)
    if arch in ("public_agency", "private_agency_1", "private_agency_2", "monastic_order", "cult_faction", "clandestine_faction"):
        return get_anomalous_faction_perks_list(arch, max(1, int(player_rank or 1)), salary_suspended=bool(salary_suspended))

    if player_rank == 0:
        return []
    perks = []
    tier = get_faction_tier(reputation_score)
    tier_level = tier["tier_level"]
    discount = tier["discount_pct"]
    if discount > 0:
        perks.append(f"Quartermaster Discount: {discount}% off faction shop")
    if tier_level >= 2:
        perks.append("Safehouse Rest: Free HP/MP recovery at HQ (0 ambush risk)")
    if tier_level >= 3:
        perks.append("Social Advantage: +2 to skill checks with fellow members")
    return perks


# ---------------------------------------------------------------- Discord UI Views
import discord

class FactionHQView(discord.ui.View):
    def __init__(self, cog, session_id: int, member_ids: list, faction: dict, *, session: dict | None = None):
        super().__init__(timeout=1800)
        self.cog = cog
        self.session_id = session_id
        self.member_ids = [int(m) for m in (member_ids or []) if m is not None]
        self.faction = faction
        self._initial_session = session
        self.build_buttons(None)

    def _in_party(self, user_id: int) -> bool:
        return int(user_id) in self.member_ids

    async def _resolve_allowed_party_ids(self) -> set[int]:
        if self.member_ids:
            return set(self.member_ids)
        if not self.session_id:
            return set()
        import db

        def _fetch_party_ids(sid: int) -> set[int]:
            ids: set[int] = set()
            for m in (db.get_session_members(sid) or []):
                if m is not None:
                    ids.add(int(m))
            sess = db.get_session(sid)
            if sess:
                if sess.get("host_user_id") is not None:
                    ids.add(int(sess["host_user_id"]))
                for u in (sess.get("turn_order") or []):
                    if u is not None:
                        ids.add(int(u))
            return ids

        resolved = await db.adb(_fetch_party_ids, int(self.session_id))
        if resolved:
            self.member_ids = sorted(resolved)
        return resolved

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        uid = int(interaction.user.id)
        allowed = await self._resolve_allowed_party_ids()
        if not allowed or uid not in allowed:
            if interaction.response.is_done() is not True:
                await interaction.response.send_message("You're not in this session.", ephemeral=True)
            return False
        return True

    def build_buttons(self, user_id: int = None):
        self.clear_items()
        is_spirit_court = (
            str(self.faction.get("category") or "").strip().lower() == "spirit_court"
            or self.faction.get("is_joinable") == 0
            or self.faction.get("joinable") is False
        )
        if not is_spirit_court:
            btn = discord.ui.Button(label="Apply to Join", style=discord.ButtonStyle.success, emoji="📝")
            btn.callback = self._on_apply
            self.add_item(btn)

        btn = discord.ui.Button(label="Rest at HQ", style=discord.ButtonStyle.primary, emoji="🏕️")
        btn.callback = self._on_rest
        self.add_item(btn)

        if not is_spirit_court:
            btn = discord.ui.Button(label="Quartermaster", style=discord.ButtonStyle.success, emoji="🛍️")
            btn.callback = self._on_quartermaster
            self.add_item(btn)

        btn = discord.ui.Button(label="Bounty Board", style=discord.ButtonStyle.secondary, emoji="📋")
        btn.callback = self._on_bounty
        self.add_item(btn)

        if not is_spirit_court:
            btn = discord.ui.Button(label="Promotion Trial", style=discord.ButtonStyle.danger, emoji="⚔️")
            btn.callback = self._on_promotion
            self.add_item(btn)

        try:
            import db
            from catalogs import scenario_data as _sd_fhq
            sess_fhq = self._initial_session or (db.get_session(self.session_id) if self.session_id else None)
            if not is_spirit_court and sess_fhq and _sd_fhq.is_anomalous_incursions_scenario(sess_fhq.get("scenario", "")):
                cal_btn = discord.ui.Button(label="Telemetry Calibration", style=discord.ButtonStyle.primary, emoji="🧬")
                cal_btn.callback = self._on_calibrate
                self.add_item(cal_btn)
        except Exception:
            pass

        if not is_spirit_court:
            leave = discord.ui.Button(label="Leave HQ", style=discord.ButtonStyle.secondary, emoji="🚪")
            leave.callback = self._on_leave
            self.add_item(leave)

    async def _on_apply(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        await self.cog.faction_apply(interaction, self.session_id, interaction.user.id, self.faction)

    async def _on_rest(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        await self.cog.faction_rest(interaction, self.session_id, interaction.user.id, self.faction)

    async def _on_quartermaster(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        await self.cog.faction_quartermaster(interaction, self.session_id, interaction.user.id, self.faction)

    async def _on_bounty(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        await self.cog.faction_bounty(interaction, self.session_id, interaction.user.id, self.faction)

    async def _on_promotion(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        await self.cog.faction_promotion(interaction, self.session_id, interaction.user.id, self.faction)

    async def _on_calibrate(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        import db
        from cogs.adventure.views.loadout import TelemetryCalibrationView
        cur_3axis = (await db.adb(db.get_character_3axis, interaction.user.id)) or {}
        view = TelemetryCalibrationView(
            self.cog,
            interaction.user.id,
            self.session_id,
            str(self.faction.get("faction_id") or ""),
            current_3axis=cur_3axis,
        )
        await interaction.response.send_message(
            "🧬 **HQ Telemetry Calibration** (Requires **Tier 4+ Senior Rank**, **500G**, **1x Hume Core**, max **1 per chapter/arc**):\n"
            "Select your recalibrated **Attribute**, **Combat Archetype**, and **Ability Medium** below:",
            view=view,
            ephemeral=True,
        )

    async def _on_leave(self, interaction: discord.Interaction):
        if not await self.interaction_check(interaction):
            return
        await self.cog.faction_leave(interaction, self.session_id, interaction.user.id)


def __getattr__(name: str):
    if name == "TelemetryCalibrationView":
        from cogs.adventure.views.loadout import TelemetryCalibrationView
        return TelemetryCalibrationView
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# ---------------------------------------------------------------- LLM Context Formatting
def format_llm_faction_context(factions: List[Dict[str, Any]], max_items: int = 6,
                                player_faction_id: str = "", player_rank: int = 0,
                                player_title: str = "", include_standing: bool = True) -> str:
    """Compact FACTIONS block.

    include_standing=False drops the reputation tier/score and membership tag so the
    result is a stable roster (leaders / officers / rivals) suitable for the cached
    WORLD CANON prompt zone; pair it with `format_llm_faction_standings` in the
    volatile scene zone.
    """
    if not factions:
        return ""

    # Build a name lookup for compact rival display
    fac_name_map = {f.get("faction_id", ""): f.get("name", "") for f in factions}

    entries = []
    for f in factions[:max_items]:
        score = f.get("reputation_score", 0)
        tier = get_faction_tier(score)
        fname = f.get("name", "Unknown Faction")
        fid = f.get("faction_id", "")

        membership_str = ""
        if include_standing and player_faction_id and fid == player_faction_id and player_rank > 0:
            title = player_title or get_rank_title(f.get("hierarchy_template", "default"), player_rank)
            membership_str = f"|MEMBER:{title}"

        # Embed Rank-4 (top leader) and key officers globally — prevents LLM hallucination of leaders
        leader_str = ""
        officers_str = ""
        from mechanics.characters.races import format_race_display
        roster = f.get("leadership_roster") or []
        rank4_members = [r for r in roster if r.get("rank") == 4 and r.get("name") and not r.get("is_player")]
        if rank4_members:
            l_mem = rank4_members[0]
            l_race = f" ({format_race_display(l_mem['race'])})" if l_mem.get("race") else ""
            leader_str = f"|Leader:{l_mem['name']}{l_race}"
        sub_officers = []
        # Sort roster entries deterministically by rank desc, then name asc
        sorted_roster = sorted(
            [r for r in roster if r.get("rank") in (3, 2) and r.get("name") and not r.get("is_player") and not r.get("is_vacant")],
            key=lambda x: (-int(x.get("rank", 0)), str(x.get("name", "")).lower())
        )
        for r in sorted_roster:
            r_race = f", {format_race_display(r['race'])}" if r.get("race") else ""
            sub_officers.append(f"{r['name']} ({r.get('title', 'Officer')}{r_race})")
        if sub_officers:
            officers_str = "|Officers:" + ", ".join(sub_officers[:2])

        # Embed rival faction names compactly (up to 2) for diplomatic grounding
        rival_ids = f.get("rival_faction_ids") or []
        rival_names = [fac_name_map[r] for r in rival_ids[:2] if r in fac_name_map and fac_name_map[r]]
        rival_str = ("|Rivals:" + ",".join(rival_names)) if rival_names else ""

        if include_standing:
            entries.append(f"{fname} [{tier['name']}|{score:+d}{membership_str}{leader_str}{officers_str}{rival_str}]")
        else:
            details = f"{leader_str}{officers_str}{rival_str}".lstrip("|")
            entries.append(f"{fname} [{details}]" if details else fname)

    return "FACTIONS: " + "; ".join(entries)


def format_llm_faction_standings(factions: List[Dict[str, Any]], max_items: int = 10,
                                 player_faction_id: str = "", player_rank: int = 0,
                                 player_title: str = "") -> str:
    """Live reputation standings only (tier|score|membership) for the volatile scene zone."""
    if not factions:
        return ""
    entries = []
    for f in factions[:max_items]:
        score = f.get("reputation_score", 0)
        tier = get_faction_tier(score)
        membership_str = ""
        if player_faction_id and f.get("faction_id", "") == player_faction_id and player_rank > 0:
            title = player_title or get_rank_title(f.get("hierarchy_template", "default"), player_rank)
            membership_str = f"|MEMBER:{title}"
        entries.append(f"{f.get('name', 'Unknown Faction')} [{tier['name']}|{score:+d}{membership_str}]")
    return "FACTION STANDINGS: " + "; ".join(entries)


def format_llm_player_faction_block(faction: Dict[str, Any], player_rank: int,
                                    player_title: str) -> str:
    """Format a compact block about the player's pledged faction for injection into GM prompt."""
    if not faction or player_rank == 0:
        return ""
    fname = faction.get("name", "Unknown")
    score = faction.get("reputation_score", 0)
    tier = get_faction_tier(score)
    hq = faction.get("hq_location_id", "")
    hq_str = f" | HQ: {hq}" if hq else ""
    arch = infer_anomalous_faction_archetype(faction)
    tone_line = ""
    if arch == "cult_faction":
        tone_line = (
            "\nOUTLAW FACTION TONE DIRECTIVE (OCCULT CULT): Municipal officials, police, and licensed containment agents "
            "treat the player with guarded suspicion or outright hostility; keep Bureau doors shut unless masked by pretext. "
            "Among Cult initiates, adopt an esoteric liturgical and vessel-communion register, and treat Syndicate relic traffickers as profane rivals."
        )
    elif arch == "clandestine_faction":
        tone_line = (
            "\nOUTLAW FACTION TONE DIRECTIVE (CLANDESTINE SYNDICATE): Municipal officials, police, and licensed containment agents "
            "treat the player as an unlicensed black-market operator; keep Bureau channels hostile unless handled off-the-books. "
            "Among Syndicate personnel, use a clipped, transactional noir register focused on leverage, cutouts, and custody, treating Cult zealots as dangerous liabilities."
        )
    return (
        f"PLAYER FACTION MEMBERSHIP: {fname} [{tier['name']}|{score:+d}] "
        f"Rank {player_rank}: {player_title}{hq_str}{tone_line}"
    )


# ---------------------------------------------------------------- Session Seeding
def _role_leadership_rank_weight(role_str: str) -> int:
    """Returns a leadership priority weight (0-4) based on a character's role title."""
    r_low = str(role_str or "").lower().replace("-", " ").strip()
    if not r_low:
        return 0
    if "vice president" in r_low or r_low.endswith(" vp") or "deputy" in r_low:
        return 3
    if any(w in r_low for w in ("president", "director", "chief editor", "captain", "senior lead", "boss", "founder")):
        return 4
    if any(w in r_low for w in ("lead", "treasurer", "secretary", "investigator", "enforcer")):
        return 2
    if any(w in r_low for w in ("representative", "columnist", "painter", "assistant", "guard", "sprinter", "runner", "sketch artist", "clarinetist")):
        return 1
    return 0


def _match_school_roster_to_faction(
    faction_name: str,
    school_roster: list[dict],
    template: str,
    category: str = "",
    exclude_names: set[str] | None = None,
    hq_location: str = "",
) -> list[dict]:
    tiers = get_hierarchy(template)
    fac_lower = faction_name.lower()
    excl_low = {str(x).strip().lower() for x in (exclude_names or set()) if x}

    # Exclude Faculty from student clubs, councils, and gangs unless explicitly a faculty faction
    is_faculty_faction = any(k in fac_lower for k in ("faculty", "staff", "teacher", "administration", "board"))
    pool = [
        c for c in school_roster
        if (str(c.get("grade", "")).strip().lower() == "faculty") == is_faculty_faction
        and str(c.get("grade", "")).strip().lower() not in ("citizen", "youth peer")
        and str(c.get("name", "")).strip().lower() not in excl_low
    ]
    if not pool and not excl_low:
        pool = [
            c for c in school_roster
            if str(c.get("grade", "")).strip().lower() not in ("faculty", "citizen", "youth peer")
        ]

    is_nsfw_club_faction = (
        str(category or "").strip().lower() == "nsfw_club"
        or any(
            str(c.get("club", "")).strip().lower() == fac_lower
            and (str(c.get("clique", "")).strip().lower() == "hedonists" or c.get("faction_category") == "nsfw_club")
            for c in pool
        )
    )

    primary_matched = []
    secondary_matched = []

    if is_nsfw_club_faction:
        for c in pool:
            club_low = str(c.get("club", "")).strip().lower()
            clique_low = str(c.get("clique", "")).strip().lower()
            if club_low == fac_lower or clique_low == "hedonists" or c.get("faction_category") == "nsfw_club":
                primary_matched.append(c)
    else:
        pool = [
            c for c in pool
            if str(c.get("clique", "")).strip().lower() != "hedonists" and c.get("faction_category") != "nsfw_club"
        ]
        if "council" in fac_lower or "student" in fac_lower:
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club = str(c.get("club", ""))
                if club == "Student Council" or re.search(r"\bcouncil\b|\bclass representative\b|\bhallway monitor\b", r_low):
                    primary_matched.append(c)
        elif "drama" in fac_lower or "theater" in fac_lower or "theatre" in fac_lower or re.search(r"\barts?\b", fac_lower):
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club = str(c.get("club", ""))
                # Strictly exclude Martial Arts / Athletic Directorate from Drama & Arts clubs
                if club == "Athletic Directorate" or "martial art" in r_low:
                    continue
                if club in ("Arts & Drama Society", "Drama Club") or re.search(r"\b(drama|theater|theatre|stage|acting)\b", r_low):
                    primary_matched.append(c)
                elif club in ("Fine Arts Guild", "Arts & Music Wing") or re.search(r"\b(sketch artist|clarinetist|musician|choir)\b", r_low):
                    secondary_matched.append(c)
        elif "occult" in fac_lower or "mystery" in fac_lower or "paranormal" in fac_lower:
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club = str(c.get("club", ""))
                if club == "Occult & Mystery Club" or re.search(r"\b(occult|mystery|tarot|paranormal)\b", r_low):
                    primary_matched.append(c)
                elif club in ("Literature & Book Circle", "Library Archives", "Astronomy & Physics Circle") or re.search(r"\b(bookworm|library|astronomer)\b", r_low):
                    secondary_matched.append(c)
        elif template == "delinquents" or any(w in fac_lower for w in ("delinquent", "rebel", "wildcat", "brawler", "gang", "blazer")):
            hq_low = f"{fac_lower} {hq_location or ''}".lower()
            is_boiler_turf = any(k in hq_low for k in ("boiler", "abandoned", "rust"))
            is_shed_turf = any(k in hq_low for k in ("behind gym", "shed"))
            turf_primary = []
            general_rebel_primary = []
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                clique = str(c.get("clique", ""))
                fac_str = str(c.get("primary_facility", "")).lower()
                club_str = str(c.get("club", "")).lower()
                comb_turf = f"{fac_str} {club_str} {r_low}"
                if clique in ("Rebels", "Slackers") or re.search(r"\b(delinquent|rebel|slacker)\b", r_low):
                    if (is_boiler_turf and ("boiler" in comb_turf or "abandoned" in comb_turf)) or (
                        is_shed_turf and ("behind gym" in comb_turf or "shed" in comb_turf)
                    ):
                        turf_primary.append(c)
                    else:
                        general_rebel_primary.append(c)
                elif "brawler" in fac_str or "rooftop" in fac_str:
                    secondary_matched.append(c)
            primary_matched.extend(turf_primary + general_rebel_primary)
        elif any(w in fac_lower for w in ("esport", "gaming", "video game", "arcade")):
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club_low = str(c.get("club", "")).lower()
                clique_low = str(c.get("clique", "")).lower()
                if (
                    "gaming" in club_low or "esport" in club_low or "arcade" in club_low
                    or re.search(r"\b(esports?|gamer|gaming|arcade|speedrunner|streamer|console)\b", r_low)
                    or clique_low == "gamers"
                ):
                    primary_matched.append(c)
                elif "computer" in club_low or "tech" in club_low or clique_low == "nerds":
                    secondary_matched.append(c)
        elif ("athletic" in fac_lower or "varsity" in fac_lower or "sports" in fac_lower) and "esport" not in fac_lower:
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club = str(c.get("club", ""))
                if club == "Athletic Directorate" or re.search(r"\b(varsity|captain|sprinter|swim|basketball|runner|track|martial arts)\b", r_low):
                    primary_matched.append(c)
        elif "journalism" in fac_lower or "newspaper" in fac_lower or "media" in fac_lower:
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club = str(c.get("club", ""))
                if club == "Journalism & Media" or re.search(r"\b(editor|columnist|reporter|broadcast)\b", r_low):
                    primary_matched.append(c)
        elif "science" in fac_lower or "robotics" in fac_lower:
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club = str(c.get("club", ""))
                if club == "Science & Robotics Club" or re.search(r"\b(robotics|science|chemistry|lab assistant)\b", r_low):
                    primary_matched.append(c)

    if not primary_matched and not secondary_matched:
        return []

    grade_weight = {"Faculty": 5, "Senior": 4, "Junior": 3, "Sophomore": 2, "Freshman": 1}
    primary_sorted = sorted(
        primary_matched,
        key=lambda x: (_role_leadership_rank_weight(x.get("role", "")), grade_weight.get(x.get("grade"), 0)),
        reverse=True,
    )
    secondary_sorted = sorted(
        secondary_matched,
        key=lambda x: (_role_leadership_rank_weight(x.get("role", "")), grade_weight.get(x.get("grade"), 0)),
        reverse=True,
    )
    matched_sorted = primary_sorted + [c for c in secondary_sorted if c not in primary_sorted]

    roster = []
    used_indices = 0
    used_names = {str(c.get("name", "")).strip() for c in school_roster if c.get("name")}
    if exclude_names:
        used_names.update(str(x).strip() for x in exclude_names if x)
    for tier in reversed(tiers):
        if used_indices < len(matched_sorted):
            char = matched_sorted[used_indices]
            roster.append({
                "rank": tier["rank"],
                "title": tier["title"],
                "name": char["name"],
                "race": char.get("race", ""),
                "is_player": False,
                "is_vacant": False
            })
            used_indices += 1
        else:
            gen_name = _random_npc_name(used_names, "high_school_drama")
            used_names.add(gen_name)
            roster.append({
                "rank": tier["rank"],
                "title": tier["title"],
                "name": gen_name,
                "race": "",
                "is_player": False,
                "is_vacant": False
            })
    roster.sort(key=lambda x: x["rank"], reverse=True)
    return roster


def sync_faction_rosters_with_contacts(session_id: int) -> list[dict]:
    """
    Synchronizes faction leadership rosters with established character contacts and school_directory.
    1. Self-heals student faction rosters that mistakenly contain Faculty or mismatched clubs.
    2. Places established contacts with matching faction/club titles into their canonical rank,
       cascading displaced non-contact officers down by one rank instead of deleting them.
    3. Preserves rich narrative descriptions and dispositions in lorebook while keeping
       generic officer descriptions up to date.
    4. Bidirectionally syncs faction officers into school_directory in school scenarios.
    """
    import db

    factions = db.get_factions(session_id)
    if not factions:
        return []

    sess = db.get_session(session_id)
    scen_key = sess.get("scenario", "fantasy") if sess else "fantasy"
    from catalogs import scenario_data as _sd_sync
    is_school = is_school_scenario(scen_key) or _sd_sync.is_anomalous_high_school_scenario(scen_key)

    contacts = db.get_contacts(session_id) or []
    school_roster = db.get_school_roster(session_id) if is_school else []
    dir_by_name = {str(r.get("name", "")).strip().lower(): r for r in (school_roster or []) if r.get("name")}

    existing_lore_persons = {}
    try:
        lb = db.get_lorebook(session_id) or {}
        for p in lb.get("person", []):
            if p.get("name"):
                existing_lore_persons[str(p["name"]).strip().lower()] = p
    except Exception:
        pass

    generic_desc_re = re.compile(r"^[A-Za-z0-9 &'\-]{2,40} of [A-Za-z0-9 &'\-]{2,45}\.$", re.IGNORECASE)

    def _normalize_title(t: str) -> str:
        t_clean = str(t or "").lower().replace("-", " ")
        for prefix in ("student council", "council", "club", "disciplinary", "salon"):
            t_clean = t_clean.replace(prefix, "")
        t_clean = t_clean.replace("&", " ").strip()
        return " ".join(t_clean.split())

    def _clubs_match(fac_low: str, club_low: str) -> bool:
        if not fac_low or not club_low:
            return False
        if fac_low in club_low or club_low in fac_low:
            return True
        if "drama" in fac_low and any(w in club_low for w in ("drama", "theater", "theatre")):
            return True
        if "council" in fac_low and "council" in club_low:
            return True
        if "occult" in fac_low and ("occult" in club_low or "mystery" in club_low):
            return True
        if ("esport" in fac_low or "gaming" in fac_low) and any(w in club_low for w in ("esport", "gaming", "arcade")):
            return True
        if ("esport" not in fac_low and "esport" not in club_low) and (
            "athletic" in fac_low or "varsity" in fac_low or "sports" in fac_low
        ) and any(w in club_low for w in ("athletic", "varsity", "sports")):
            return True
        return False

    updated_any = False
    new_dir_entries = []

    for f in factions:
        roster = list(f.get("leadership_roster") or [])
        if not roster:
            continue

        fac_name_orig = f.get("name", "")
        fac_name = fac_name_orig.lower()
        roster_modified = False
        displaced_off_roster = set()

        # 1. Self-heal student faction rosters if they contain Faculty or wrong-club entries (e.g. Martial Arts in Drama Club)
        if is_school and school_roster and is_school_club_faction(f):
            is_fac_faction = any(k in fac_name for k in ("faculty", "staff", "teacher", "administration", "board"))
            if not is_fac_faction:
                has_invalid_member = False
                for r_entry in roster:
                    m_name_low = str(r_entry.get("name", "")).strip().lower()
                    dir_entry = dir_by_name.get(m_name_low)
                    if dir_entry:
                        if str(dir_entry.get("grade", "")).strip().lower() == "faculty":
                            has_invalid_member = True
                            displaced_off_roster.add(m_name_low)
                        elif ("drama" in fac_name or "theater" in fac_name) and (
                            dir_entry.get("club") == "Athletic Directorate" or "martial art" in str(dir_entry.get("role", "")).lower()
                        ):
                            has_invalid_member = True
                            displaced_off_roster.add(m_name_low)
                        elif ("occult" in fac_name or "mystery" in fac_name) and (
                            dir_entry.get("clique") == "Rebels" or "delinquent" in str(dir_entry.get("role", "")).lower()
                        ):
                            has_invalid_member = True
                            displaced_off_roster.add(m_name_low)
                        elif ("esport" in fac_name or "gaming" in fac_name) and (
                            dir_entry.get("club") == "Athletic Directorate" or "varsity" in str(dir_entry.get("role", "")).lower()
                        ):
                            has_invalid_member = True
                            displaced_off_roster.add(m_name_low)
                if has_invalid_member:
                    rebuilt = _match_school_roster_to_faction(fac_name_orig, school_roster, f.get("hierarchy_template", "club"), category=f.get("category", ""), hq_location=f.get("hq_location_id", ""))
                    if rebuilt and len(rebuilt) == len(roster):
                        roster = rebuilt
                        roster_modified = True

        # 2. Match contacts to ranks in this faction
        contact_by_rank: dict[int, dict] = {}
        for r_entry in roster:
            r_title = r_entry.get("title", "").strip().lower()
            r_rank = r_entry.get("rank", 1)
            if not r_title or r_entry.get("is_player"):
                continue

            for c in contacts:
                c_name = c.get("name", "").strip()
                if not c_name:
                    continue
                b = c.get("basic_info") or {}
                c_role = str(b.get("role") or c.get("role") or "").strip().lower()
                c_club_role = str(b.get("club_role") or "").strip().lower()
                c_club = str(b.get("club") or b.get("faction") or b.get("faction_affiliation") or c.get("faction") or "").strip().lower()

                if (not c_role or c_role in ("student", "companion", "resident", "contact", "none")) and not c_club_role:
                    continue

                # Ensure contact's club/faction actually belongs to this faction before matching titles
                faction_matches = _clubs_match(fac_name, c_club) or (fac_name in c_role)
                if not faction_matches and any(w in fac_name for w in ("council", "disciplinary")):
                    faction_matches = any(w in c_role for w in ("council", "disciplinary")) or any(w in c_club for w in ("council", "disciplinary"))
                if not faction_matches:
                    continue

                is_match = False
                role_candidates = [c_role] if c_role else []
                if c_club_role and (not c_role or ("vice" in c_role) == ("vice" in c_club_role)):
                    role_candidates.append(c_club_role)

                for cand_role in role_candidates:
                    if not cand_role:
                        continue
                    if cand_role.replace("-", " ") == r_title.replace("-", " "):
                        is_match = True
                        break
                    norm_cand = _normalize_title(cand_role)
                    norm_r = _normalize_title(r_title)
                    if norm_cand and norm_cand == norm_r:
                        is_match = True
                        break

                if is_match:
                    contact_by_rank[r_rank] = c
                    break

        # 3. Apply contact assignments and cascade displaced officers down by one rank
        if contact_by_rank:
            roster.sort(key=lambda x: x.get("rank", 0), reverse=True)
            contact_names_low = {c["name"].strip().lower() for c in contact_by_rank.values() if c.get("name")}
            assigned_names_low = set()
            carry_over_name = None

            for r_entry in roster:
                if r_entry.get("is_player"):
                    if r_entry.get("name"):
                        assigned_names_low.add(r_entry["name"].strip().lower())
                    continue

                r_rank = r_entry.get("rank", 1)
                old_name = str(r_entry.get("name") or "").strip()
                old_low = old_name.lower()

                if r_rank in contact_by_rank:
                    new_name = contact_by_rank[r_rank]["name"].strip()
                    new_low = new_name.lower()
                    if old_name and old_low != new_low and old_low not in contact_names_low and old_low not in assigned_names_low and carry_over_name is None:
                        carry_over_name = old_name
                    if old_name != new_name:
                        r_entry["name"] = new_name
                        r_entry["is_vacant"] = False
                        roster_modified = True
                    assigned_names_low.add(new_low)
                else:
                    if carry_over_name and carry_over_name.lower() not in assigned_names_low and carry_over_name.lower() not in contact_names_low:
                        next_carry = old_name if (old_name and old_low not in assigned_names_low and old_low not in contact_names_low) else None
                        if r_entry.get("name") != carry_over_name:
                            r_entry["name"] = carry_over_name
                            r_entry["is_vacant"] = False
                            roster_modified = True
                        assigned_names_low.add(carry_over_name.lower())
                        carry_over_name = next_carry
                    else:
                        if old_low:
                            assigned_names_low.add(old_low)

            if carry_over_name and carry_over_name.lower() not in assigned_names_low:
                displaced_off_roster.add(carry_over_name.lower())

        if roster_modified:
            f["leadership_roster"] = roster
            db.update_faction_leadership_roster(session_id, f["faction_id"], roster)
            updated_any = True

        # 4. Sync roster members with lorebook (preserving rich narrative descriptions) and school_directory
        for r_entry in roster:
            m_name = str(r_entry.get("name") or "").strip()
            if not m_name or r_entry.get("is_vacant") or r_entry.get("is_player"):
                continue
            m_low = m_name.lower()
            if not r_entry.get("race"):
                if m_low in dir_by_name and dir_by_name[m_low].get("race"):
                    r_entry["race"] = dir_by_name[m_low]["race"]
                else:
                    c_match = next((c for c in contacts if c.get("name", "").strip().lower() == m_low), None)
                    if c_match and c_match.get("race"):
                        r_entry["race"] = c_match["race"]
                    else:
                        from mechanics.characters.races import normalize_race
                        r_entry["race"] = normalize_race("", scen_key=scen_key, seed=f"{session_id}:officer:{m_low}")
                roster_modified = True
            r_title = r_entry.get("title", "Member")
            generic_desc = f"{r_title} of {fac_name_orig}."

            existing_lb = existing_lore_persons.get(m_low)
            should_update_lb = False
            desc_to_write = ""
            disp_to_write = "neutral"

            if not existing_lb:
                should_update_lb = True
                desc_to_write = generic_desc
            else:
                cur_lb_desc = str(existing_lb.get("description") or "").strip()
                cur_lb_disp = str(existing_lb.get("disposition") or "neutral").strip() or "neutral"
                cur_lb_fac = str(existing_lb.get("faction") or "").strip()
                disp_to_write = cur_lb_disp
                if not cur_lb_desc or generic_desc_re.match(cur_lb_desc):
                    if cur_lb_desc != generic_desc or cur_lb_fac != fac_name_orig:
                        should_update_lb = True
                        desc_to_write = generic_desc
                elif cur_lb_fac != fac_name_orig:
                    should_update_lb = True
                    desc_to_write = ""  # Preserves existing rich description via COALESCE(NULLIF(?, ''), description)

            matched_c = contact_by_rank.get(r_entry.get("rank", 0))
            if roster_modified or should_update_lb:
                try:
                    from mechanics.characters.persona import infer_contact_gender
                    m_gender = r_entry.get("gender") or (matched_c.get("gender") if matched_c else None) or infer_contact_gender({"name": m_name}) or "female"
                    db.upsert_lorebook_entity(
                        session_id=session_id,
                        entity_type="person",
                        name=m_name,
                        description=desc_to_write,
                        disposition=disp_to_write,
                        faction=fac_name_orig,
                        gender=m_gender
                    )
                except Exception:
                    pass

            # Bidirectional sync to school_directory ONLY for school club/student factions
            if is_school and is_school_club_faction(f) and m_low not in dir_by_name:
                b_info = (matched_c.get("basic_info") or {}) if matched_c else {}
                c_grade = str(b_info.get("grade") or ("Senior" if r_entry.get("rank", 1) >= 3 else "Junior")).strip()
                c_role_str = str(b_info.get("role") or r_title).strip()
                c_fac_loc = str(b_info.get("location") or f.get("hq_location_id") or "").strip()
                c_desc_str = str(b_info.get("description") or generic_desc).strip()
                from mechanics.characters.persona import infer_contact_gender
                from mechanics.characters.races import normalize_race
                m_gender = r_entry.get("gender") or (matched_c.get("gender") if matched_c else None) or (b_info.get("gender") if b_info else None) or infer_contact_gender({"name": m_name}) or "female"
                m_race = r_entry.get("race") or (matched_c.get("race") if matched_c else None) or (b_info.get("race") if b_info else None)
                if not m_race:
                    m_race = normalize_race("", scen_key=scen_key, seed=f"{session_id}:officer:{m_low}")
                else:
                    m_race = normalize_race(m_race, scen_key=scen_key, seed=f"{session_id}:officer:{m_low}")
                new_rec = {
                    "session_id": session_id,
                    "npc_id": m_low.replace(" ", "_"),
                    "name": m_name,
                    "gender": m_gender,
                    "race": m_race,
                    "role": c_role_str,
                    "grade": c_grade,
                    "club": fac_name_orig,
                    "clique": str(b_info.get("clique") or fac_name_orig),
                    "primary_facility": c_fac_loc,
                    "secondary_facility": "",
                    "sibling_name": str(b_info.get("sibling_name") or ""),
                    "personality_summary": c_desc_str,
                    "is_hydrated": 1,
                }
                new_dir_entries.append(new_rec)
                dir_by_name[m_low] = new_rec

        # Clean up stale generic lorebook descriptions for anyone displaced off the 4-tier roster
        for disp_low in displaced_off_roster:
            existing_lb = existing_lore_persons.get(disp_low)
            if existing_lb:
                cur_lb_desc = str(existing_lb.get("description") or "").strip()
                if generic_desc_re.match(cur_lb_desc):
                    dir_entry = dir_by_name.get(disp_low)
                    if dir_entry:
                        new_d = f"{dir_entry.get('role', 'Student')} ({dir_entry.get('grade', 'Student')})."
                        new_fac = dir_entry.get("club", "")
                        try:
                            with db.get_conn() as conn:
                                conn.execute(
                                    "UPDATE lorebook SET description=?, faction=? WHERE session_id=? AND LOWER(name)=?",
                                    (new_d, new_fac, session_id, disp_low)
                                )
                        except Exception:
                            pass

    if new_dir_entries:
        try:
            db.save_school_roster(session_id, new_dir_entries)
        except Exception:
            pass

    if is_school:
        try:
            from mechanics.characters.rosters.employment_policy import heal_invalid_teen_civilian_employment

            heal_invalid_teen_civilian_employment(session_id, scen_key=scen_key, factions=factions)
        except Exception:
            pass

    if updated_any:
        return db.get_factions(session_id)
    return factions


def _seed_faction_roster_lorebook(session_id: int, faction_name: str, roster: list[dict], scen_key: str) -> None:
    """Seeds named faction roster members into the lorebook for canonical grounding."""
    import db
    from mechanics.characters.races import normalize_race
    from mechanics.characters.persona import infer_contact_gender
    from mechanics.intimacy.appearance import normalize_appearance

    for member in roster:
        if member.get("is_vacant") or not member.get("name"):
            continue
        member_name = member["name"]
        member_title = member.get("title", "")
        description = f"{member_title} of {faction_name}." if member_title else f"Member of {faction_name}."

        if member.get("race"):
            member_race = normalize_race(member["race"], scen_key=scen_key, seed=member_name)
        else:
            fallback_race = normalize_race("", scen_key=scen_key, seed=member_name)
            member_race = fallback_race if fallback_race != "human" else ""

        member_gender = member.get("gender") or infer_contact_gender({"name": member_name}) or "female"
        member_app = normalize_appearance({}, gender=member_gender, race=member_race, scen_key=scen_key, desc=description)

        try:
            db.upsert_lorebook_entity(
                session_id=session_id,
                entity_type="person",
                name=member_name,
                description=description,
                disposition="neutral",
                faction=faction_name,
                traits=[],
                motivation="",
                mannerisms="",
                race=member_race,
                gender=member_gender,
                appearance=member_app,
            )
        except Exception:
            pass


def _build_school_faction_roster(
    faction_name: str,
    school_roster: list[dict],
    template: str,
    category: str,
    scen_key: str,
    session_id: int,
    exclude_names: set[str] | None = None,
    hq_location: str = "",
) -> list[dict]:
    """Builds a school faction leadership roster from school_directory or procedural fallback."""
    roster: list[dict] = []
    if school_roster:
        roster = _match_school_roster_to_faction(
            faction_name,
            school_roster,
            template,
            category=category,
            exclude_names=exclude_names,
            hq_location=hq_location,
        )
    if not roster:
        roster = generate_procedural_leadership_roster(template, scen_key)
        from mechanics.characters.races import normalize_race
        for r in roster:
            if not r.get("race") and r.get("name"):
                r["race"] = normalize_race("", scen_key=scen_key, seed=f"{session_id}:officer:{r['name'].lower()}")
    return roster


def _reconcile_school_starter_factions_and_rivals(session_id: int, scen_key: str, existing: list[dict]) -> None:
    """
    Backfills missing pregenerated school clubs (Esports & Gaming Club, second
    delinquent gang), updates legacy HQ mappings to dedicated Major/Minor club
    nodes, and ensures delinquent gangs always list each other as rivals.
    Runs atomically inside a single `db.UnitOfWork()`.
    """
    import db

    if db.is_in_readonly_uow():
        return

    is_school = is_school_scenario(scen_key) or scenario_data.is_anomalous_high_school_scenario(scen_key)
    if not is_school or not existing:
        return

    with db.UnitOfWork():
        _reconcile_school_starter_factions_and_rivals_tx(session_id, scen_key, existing)


def _reconcile_school_starter_factions_and_rivals_tx(session_id: int, scen_key: str, existing: list[dict]) -> None:
    import db
    from catalogs import namegen

    is_anom_hs = scenario_data.is_anomalous_high_school_scenario(scen_key)
    athletics_node = "loc_school_athletics" if is_anom_hs else "bld_school_athletics"

    school_roster: list[dict] = []
    def _get_school_roster() -> list[dict]:
        if not school_roster:
            from mechanics.characters.rosters.school_roster import ensure_school_directory_exists
            school_roster.extend(ensure_school_directory_exists({"id": session_id, "scenario": scen_key}) or [])
        return school_roster

    is_seeded_starter_set = len(existing) >= 3
    has_gaming = any(any(k in (f.get("name") or "").lower() for k in ("esport", "gaming")) for f in existing)
    if is_seeded_starter_set and not has_gaming:
        sr = _get_school_roster()
        gaming_roster = _build_school_faction_roster(
            "Esports & Gaming Club", sr, "club", "club", scen_key, session_id
        )
        db.upsert_faction(
            session_id=session_id,
            name="Esports & Gaming Club",
            delta_score=0,
            category="club",
            hq_location_id="Esports & Gaming Clubroom",
            hq_node_id="loc_gaming_clubroom",
            notes="A competitive student club hosting LAN tournaments, retro arcade nights, and strategy scrimmages inside the General Student Clubroom Wing.",
            hierarchy_template="club",
            leadership_roster=gaming_roster,
        )
        _seed_faction_roster_lorebook(session_id, "Esports & Gaming Club", gaming_roster, scen_key)
        existing = db.get_factions(session_id)

    delinq_facs = [
        f for f in existing
        if f.get("category") == "delinquents" or f.get("hierarchy_template") == "delinquents"
    ]
    if (is_seeded_starter_set or len(delinq_facs) >= 1) and len(delinq_facs) < 2:
        sr = _get_school_roster()
        used_fac_names = {str(f.get("name", "")).strip() for f in existing if f.get("name")}
        used_member_names: set[str] = set()
        for df in delinq_facs:
            for r in (df.get("leadership_roster") or []):
                rn = str(r.get("name", "")).strip().lower()
                if rn:
                    used_member_names.add(rn)

        slots_to_add = [
            ("Behind Gym Storage Sheds", "loc_behind_gym_sheds",
             "A streetwise group of rebellious students and brawlers claiming the sheds behind the athletics complex."),
            ("Abandoned Wing Boiler-Room Den", "loc_delinquent_boiler_den",
             "A rival gang of outcasts and street brawlers entrenched in the Abandoned Old Campus Wing boiler room, locked in constant turf rivalry with the gym-shed crew."),
        ]
        if len(delinq_facs) == 1:
            first_hq = (delinq_facs[0].get("hq_location_id") or "").strip()
            if first_hq == "Abandoned Wing Boiler-Room Den":
                slots_to_add = [slots_to_add[0]]
            else:
                slots_to_add = [slots_to_add[1]]

        for hq_name, hq_node, notes in slots_to_add:
            new_gang_name = ""
            for _ in range(20):
                cand = namegen.generate_faction_name("high_school_drama", "delinquents")
                if cand not in used_fac_names:
                    new_gang_name = cand
                    break
            if not new_gang_name or new_gang_name in used_fac_names:
                new_gang_name = "Boiler Room Strays" if "Boiler" in hq_name else "Gym Shed Wildcats"
                if new_gang_name in used_fac_names:
                    new_gang_name = f"{new_gang_name} Crew"
            used_fac_names.add(new_gang_name)

            gang_roster = _build_school_faction_roster(
                new_gang_name, sr, "delinquents", "delinquents", scen_key, session_id, exclude_names=used_member_names, hq_location=hq_name
            )
            for r in gang_roster:
                rn = str(r.get("name", "")).strip().lower()
                if rn:
                    used_member_names.add(rn)
            db.upsert_faction(
                session_id=session_id,
                name=new_gang_name,
                delta_score=0,
                category="delinquents",
                hq_location_id=hq_name,
                hq_node_id=hq_node,
                notes=notes,
                hierarchy_template="delinquents",
                leadership_roster=gang_roster,
            )
            _seed_faction_roster_lorebook(session_id, new_gang_name, gang_roster, scen_key)
        existing = db.get_factions(session_id)

    # Reconcile institutional HQ node/location IDs for existing sessions
    delinq_idx = 0
    for f in existing:
        if not is_school_club_faction(f):
            continue
        fname = f.get("name", "")
        flow = fname.lower()
        cat = str(f.get("category") or "").lower()
        tmpl = str(f.get("hierarchy_template") or "").lower()
        hq_loc = str(f.get("hq_location_id") or "")
        hq_node = str(f.get("hq_node_id") or "")

        target_loc = ""
        target_node = ""
        if "student council" in flow:
            if hq_node in ("", "loc_student_council", "sub_student_council") or not hq_loc:
                target_loc, target_node = "Student Council Office", "loc_student_council_facility"
        elif flow == "drama club" or "drama club" in flow:
            if hq_loc in ("", "School Auditorium Stage") or hq_node in ("", "loc_auditorium", "loc_auditorium_stage"):
                target_loc, target_node = "Campus Auditorium & Drama Theater", "loc_drama_club_facility"
        elif "varsity athletic" in flow or "athletic directorate" in flow:
            if (
                hq_loc in ("", "Main Gymnasium")
                or hq_node in ("", "loc_gym", "loc_sports_club_facility")
                or (not is_anom_hs and hq_node == "loc_school_athletics")
            ):
                target_loc, target_node = "Varsity Athletic Directorate & Gymnasium", athletics_node
        elif "occult" in flow:
            if not hq_loc or hq_node in ("", "sub_old_storage_3b", "sub_occult_clubroom"):
                target_loc, target_node = "Old Storage Room 3-B", "loc_old_storage_3b"
        elif "esport" in flow or "gaming" in flow:
            if hq_loc in ("", "Esports Clubroom & Media Lab") or not hq_node:
                target_loc, target_node = "Esports & Gaming Clubroom", "loc_gaming_clubroom"
        elif cat == "nsfw_club" or "velvet" in hq_loc.lower():
            if not hq_loc or hq_node in ("", "loc_abandoned_school_wing", "loc_nsfw_faction_hq"):
                target_loc, target_node = "Velvet Basement Salon", "loc_nsfw_club_facility"
        elif cat == "delinquents" or tmpl == "delinquents":
            if hq_loc == "Abandoned Wing Boiler-Room Den" or hq_node == "loc_delinquent_boiler_den":
                if not hq_loc or not hq_node:
                    target_loc, target_node = "Abandoned Wing Boiler-Room Den", "loc_delinquent_boiler_den"
            elif hq_loc == "Behind Gym Storage Sheds" or hq_node in ("", "sub_custodian_boiler_locker"):
                if delinq_idx == 0 or hq_loc == "Behind Gym Storage Sheds" or hq_node == "sub_custodian_boiler_locker":
                    target_loc, target_node = "Behind Gym Storage Sheds", "loc_behind_gym_sheds"
                else:
                    target_loc, target_node = "Abandoned Wing Boiler-Room Den", "loc_delinquent_boiler_den"
            elif not hq_loc or not hq_node:
                if delinq_idx == 0:
                    target_loc, target_node = "Behind Gym Storage Sheds", "loc_behind_gym_sheds"
                else:
                    target_loc, target_node = "Abandoned Wing Boiler-Room Den", "loc_delinquent_boiler_den"
            delinq_idx += 1

        if target_loc and target_node and (hq_loc != target_loc or hq_node != target_node):
            db.upsert_faction(
                session_id=session_id,
                name=fname,
                delta_score=0,
                hq_location_id=target_loc,
                hq_node_id=target_node,
            )

    # Always make delinquent gangs mutual rivals
    refreshed = db.get_factions(session_id)
    delinq_fids = [
        f["faction_id"]
        for f in refreshed
        if (f.get("category") == "delinquents" or f.get("hierarchy_template") == "delinquents")
        and f.get("faction_id")
    ]
    if len(delinq_fids) >= 2:
        for df in refreshed:
            if not (df.get("category") == "delinquents" or df.get("hierarchy_template") == "delinquents"):
                continue
            df_fid = df.get("faction_id", "")
            existing_rivals = list(df.get("rival_faction_ids") or [])
            merged = list(existing_rivals)
            for peer_fid in delinq_fids:
                if peer_fid and peer_fid != df_fid and peer_fid not in merged:
                    merged.append(peer_fid)
            if merged != existing_rivals:
                db.upsert_faction(
                    session_id=session_id,
                    name=df["name"],
                    delta_score=0,
                    rival_faction_ids=merged,
                )


def ensure_starter_factions(session_id: int, scenario_key: str = "fantasy") -> list[dict]:
    """
    Ensures pre-discovered starter factions exist in SQLite for the session.
    If no factions are recorded yet for this session, populates the scenario's
    starter factions, generates 4-tier procedural NPC leadership rosters with
    proper personal names, and saves them into SQLite.
    Also seeds named roster members into the lorebook so the LLM knows their
    canonical full names before the player meets them in-game.
    """
    import db
    from catalogs import namegen

    scen_key = scenario_key or "fantasy"
    existing = db.get_factions(session_id)
    if db.is_in_readonly_uow():
        return existing
    if existing:
        _reconcile_school_starter_factions_and_rivals(session_id, scen_key, existing)
        return sync_faction_rosters_with_contacts(session_id)

    is_nsfw = scenario_data.is_nsfw_scenario(scen_key)
    is_anom = scenario_data.is_anomalous_incursions_scenario(scen_key)
    starters = namegen.get_scenario_starter_factions(scen_key, is_nsfw=is_nsfw, hash_val=int(session_id or 1))

    school_roster = []
    if is_school_scenario(scen_key) or scenario_data.is_anomalous_high_school_scenario(scen_key):
        from mechanics.characters.rosters.school_roster import ensure_school_directory_exists
        school_roster = ensure_school_directory_exists({"id": session_id, "scenario": scen_key})

    # Pre-calculate faction IDs for diplomacy matrix in Anomalous Incursions
    arch_to_fid = {}
    for fac in starters:
        arch = fac.get("archetype_key", "")
        if arch:
            arch_to_fid[arch] = fac["name"].strip().lower().replace(" ", "_")

    delinquent_fids = [
        fac["name"].strip().lower().replace(" ", "_")
        for fac in starters
        if fac.get("category") == "delinquents" or fac.get("hierarchy_template") == "delinquents"
    ]
    used_delinquent_names: set[str] = set()

    for fac in starters:
        name = fac["name"]
        template = fac.get("hierarchy_template", "guild")
        arch_key = fac.get("archetype_key", "")
        category = arch_key if (is_anom and arch_key) else fac.get("category", "guild")
        hq = fac.get("hq_location_id", "")
        notes = fac.get("notes", "")
        is_delinq_fac = (template == "delinquents" or category == "delinquents")

        roster = []
        if school_roster and not arch_key:
            roster = _match_school_roster_to_faction(
                name,
                school_roster,
                template,
                category=category,
                exclude_names=used_delinquent_names if is_delinq_fac else None,
                hq_location=hq,
            )

        if not roster:
            roster = generate_procedural_leadership_roster(template, scen_key)
            from mechanics.characters.races import normalize_race
            for r in roster:
                if not r.get("race") and r.get("name"):
                    r["race"] = normalize_race("", scen_key=scen_key, seed=f"{session_id}:officer:{r['name'].lower()}")

        if is_delinq_fac:
            for r in roster:
                rn = str(r.get("name", "")).strip().lower()
                if rn:
                    used_delinquent_names.add(rn)

        initial_delta = 0
        allied_ids = []
        rival_ids = []
        if is_anom and arch_key:
            sess_seed = db.get_session(session_id) or {}
            player_start_arch = str(
                sess_seed.get("anomalous_starting_faction") or sess_seed.get("starting_faction_id") or ""
            ).strip().lower()
            friendly_archs = ["public_agency", "private_agency_1", "private_agency_2", "monastic_order"]
            outlaw_archs = ["cult_faction", "clandestine_faction"]
            if player_start_arch in ANOMALOUS_OUTLAW_ARCHETYPES:
                if arch_key == player_start_arch:
                    initial_delta = 25
                    rival_ids = [arch_to_fid[a] for a in friendly_archs + outlaw_archs if a != arch_key and a in arch_to_fid]
                else:
                    initial_delta = -25
                    if arch_key in friendly_archs:
                        allied_ids = [arch_to_fid[a] for a in friendly_archs if a != arch_key and a in arch_to_fid]
                        rival_ids = [arch_to_fid[a] for a in outlaw_archs if a in arch_to_fid]
                        if arch_key == "private_agency_1" and "private_agency_2" in arch_to_fid:
                            rival_ids.insert(0, arch_to_fid["private_agency_2"])
                        elif arch_key == "private_agency_2" and "private_agency_1" in arch_to_fid:
                            rival_ids.insert(0, arch_to_fid["private_agency_1"])
                    else:
                        rival_ids = [arch_to_fid[a] for a in friendly_archs + outlaw_archs if a != arch_key and a in arch_to_fid]
            elif arch_key in friendly_archs:
                initial_delta = 25
                allied_ids = [arch_to_fid[a] for a in friendly_archs if a != arch_key and a in arch_to_fid]
                rival_ids = [arch_to_fid[a] for a in outlaw_archs if a in arch_to_fid]
                if arch_key == "private_agency_1" and "private_agency_2" in arch_to_fid:
                    rival_ids.insert(0, arch_to_fid["private_agency_2"])
                elif arch_key == "private_agency_2" and "private_agency_1" in arch_to_fid:
                    rival_ids.insert(0, arch_to_fid["private_agency_1"])
            else:
                initial_delta = -25
                rival_ids = [arch_to_fid[a] for a in friendly_archs + outlaw_archs if a != arch_key and a in arch_to_fid]
        elif is_delinq_fac and len(delinquent_fids) >= 2:
            cur_fid = name.strip().lower().replace(" ", "_")
            rival_ids = [fid for fid in delinquent_fids if fid != cur_fid]

        db.upsert_faction(
            session_id=session_id,
            name=name,
            delta_score=initial_delta,
            category=category,
            hq_location_id=hq,
            hq_node_id=fac.get("hq_node_id", ""),
            notes=notes,
            hierarchy_template=template,
            leadership_roster=roster,
            rival_faction_ids=rival_ids,
            allied_faction_ids=allied_ids,
        )

        # Seed named roster members into the lorebook so the LLM knows their
        # canonical full names before the player physically meets them.
        # In Anomalous scenarios, ensure_anomalous_agent_roster below replaces
        # generic placeholder officers with the canonical Special Agents roster.
        if not is_anom:
            _seed_faction_roster_lorebook(session_id, name, roster, scen_key)

    if is_anom:
        try:
            from mechanics.characters.rosters.agent_roster import ensure_anomalous_agent_roster
            ensure_anomalous_agent_roster(session_id, scen_key)
        except Exception:
            pass

    return sync_faction_rosters_with_contacts(session_id)


def get_anomalous_faction_state(
    session_id: int,
    user_id: int | None = None,
    *,
    persist_db: bool = True,
) -> Dict[str, Any]:
    """
    Retrieves or initializes the player's Anomalous Incursions Faction & 5-Tier Promotion Meter state.
    """
    import db
    from mechanics.characters.rosters.origin_mode import is_student_operative

    can_write = bool(persist_db) and not db.is_in_readonly_uow()
    session = db.get_session(session_id) or {}
    scen_key = str(session.get("scenario") or "fantasy")
    if not scenario_data.is_anomalous_incursions_scenario(scen_key):
        return {}

    factions = (
        ensure_starter_factions(session_id, scen_key)
        if can_write
        else (db.get_factions(session_id) or [])
    )
    lookup_uid = user_id or session.get("host_user_id")
    char = db.get_character(lookup_uid, session_id=session_id) if lookup_uid else None
    is_student = is_student_operative(session)
    default_free_title = "Independent Student Operative" if is_student else "Independent Freelancer"

    state = dict(session.get("anomalous_faction_state") or {})
    if not state.get("faction_archetype_key"):
        joined_fid = str((char or {}).get("joined_faction_id") or session.get("starting_faction_id") or "").strip().lower()
        matched_fac = next((f for f in factions if (f.get("faction_id") or "").lower() == joined_fid or infer_anomalous_faction_archetype(f) == joined_fid), None)
        if matched_fac and not is_school_club_faction(matched_fac) and not is_student:
            arch = infer_anomalous_faction_archetype(matched_fac)
            fid = matched_fac["faction_id"]
            fname = matched_fac["name"]
            club_id = ""
            club_name = ""
        elif matched_fac and is_school_club_faction(matched_fac):
            arch = "student_freelancer" if is_student else "freelancer"
            fid = matched_fac["faction_id"]
            fname = matched_fac["name"]
            club_id = matched_fac["faction_id"]
            club_name = matched_fac["name"]
        else:
            if joined_fid in ("freelancer", "student_freelancer", "independent_freelancer") or is_student:
                arch = "student_freelancer" if (is_student or joined_fid == "student_freelancer") else "freelancer"
                fid = ""
                fname = default_free_title
                club_id = ""
                club_name = ""
            else:
                pub_fac = next((f for f in factions if infer_anomalous_faction_archetype(f) == "public_agency"), factions[0] if factions else {})
                arch = "public_agency"
                fid = pub_fac.get("faction_id", "")
                fname = pub_fac.get("name", "Public Containment Bureau")
                club_id = ""
                club_name = ""

        rep = max(0, min(100, int(state.get("promotion_rep", 0) or 0)))
        t_info = get_anomalous_promotion_tier_info(rep, arch)
        state = {
            "faction_archetype_key": arch,
            "joined_faction_id": fid,
            "joined_faction_name": fname,
            "joined_club_id": club_id,
            "joined_club_name": club_name,
            "origin_mode": "student" if is_student else "adult",
            "promotion_rep": rep,
            "promotion_tier": t_info["tier"] if arch not in ("freelancer", "student_freelancer") else 0,
            "promotion_title": t_info["title"] if arch not in ("freelancer", "student_freelancer") else default_free_title,
            "salary_ration_suspended": bool(state.get("salary_ration_suspended", False)),
            "shrine_free_claims_today": int(state.get("shrine_free_claims_today", 0) or 0),
            "shrine_free_max_daily": 3,
            "mandatory_bounty_completed_today": bool(state.get("mandatory_bounty_completed_today", False)),
            "mandatory_bounty_id": str(state.get("mandatory_bounty_id") or ""),
            "last_rollover_day": int(state.get("last_rollover_day", 1) or 1),
        }
        if can_write:
            save_anomalous_faction_state(session_id, state, user_id=lookup_uid)
    else:
        arch = state.get("faction_archetype_key", "public_agency")
        rep = max(0, min(100, int(state.get("promotion_rep", 0) or 0)))
        t_info = get_anomalous_promotion_tier_info(rep, arch)
        state["promotion_rep"] = rep
        state["origin_mode"] = "student" if is_student else "adult"
        state["promotion_tier"] = t_info["tier"] if arch not in ("freelancer", "student_freelancer") else 0
        state["promotion_title"] = t_info["title"] if arch not in ("freelancer", "student_freelancer") else default_free_title
        state.setdefault("shrine_free_max_daily", 3)
        state.setdefault("shrine_free_claims_today", 0)
        state.setdefault("salary_ration_suspended", False)
        state.setdefault("mandatory_bounty_completed_today", False)
    return state


def save_anomalous_faction_state(session_id: int, state: Dict[str, Any], user_id: int | None = None) -> Dict[str, Any]:
    """Persists `anomalous_faction_state` to session extra_json and syncs character membership fields."""
    import db
    from mechanics.characters.rosters.origin_mode import is_student_operative

    session = db.get_session(session_id) or {}
    lookup_uid = user_id or session.get("host_user_id")
    char = db.get_character(lookup_uid, session_id=session_id) if lookup_uid else None
    is_student = is_student_operative(session) or str(state.get("origin_mode") or "").lower() == "student"
    default_free_title = "Independent Student Operative" if is_student else "Independent Freelancer"

    arch = str(state.get("faction_archetype_key") or "public_agency").strip().lower()
    rep = max(0, min(100, int(state.get("promotion_rep", 0) or 0)))
    t_info = get_anomalous_promotion_tier_info(rep, arch)
    state["promotion_rep"] = rep
    if arch in ("freelancer", "student_freelancer"):
        state["promotion_tier"] = 0
        state["promotion_title"] = default_free_title
        club_id = str(state.get("joined_club_id") or "").strip()
        club_name = str(state.get("joined_club_name") or "").strip()
        if club_id:
            state["joined_faction_id"] = club_id
            state["joined_faction_name"] = club_name or default_free_title
        else:
            state["joined_faction_id"] = ""
            state["joined_faction_name"] = default_free_title
    else:
        state["promotion_tier"] = t_info["tier"]
        state["promotion_title"] = t_info["title"]

    db.update_session(session_id, extra={"anomalous_faction_state": state})
    if session_id:
        try:
            db.grant_or_relocate_starter_quarters(int(session_id), "student_freelancer" if is_student else arch)
        except Exception:
            pass
    if char and char.get("id"):
        if arch in ("freelancer", "student_freelancer") and state.get("joined_club_id"):
            c_rank = int(state.get("club_rank") or char.get("faction_rank") or 1)
            c_title = str(state.get("club_title") or char.get("faction_title") or "Member")
            db.set_character_faction_membership(
                char["id"],
                str(state["joined_club_id"]),
                c_rank,
                c_title,
            )
        else:
            db.set_character_faction_membership(
                char["id"],
                state.get("joined_faction_id", ""),
                int(state.get("promotion_tier", 0) or 0),
                state.get("promotion_title", ""),
            )
    return state


def update_agent_promotion_reputation(
    session_id: int,
    delta_rep: int,
    reason: str = "",
    is_mandatory_completion: bool = False,
    is_missed_mandatory: bool = False,
    user_id: int | None = None,
) -> Dict[str, Any]:
    """
    Adjusts the player's 0-100 Agent Promotion Meter in Anomalous Incursions.
    Automatically promotes or demotes across Tiers 1-5, enforces the 0 Rep floor without expulsion,
    and manages the salary/ration suspension flag when missing a mandatory bounty at 0 Rep.
    """
    state = get_anomalous_faction_state(session_id, user_id=user_id)
    if not state or state.get("faction_archetype_key") in ("freelancer", "student_freelancer"):
        return {"changed": False, "state": state, "message": ""}

    old_rep = int(state.get("promotion_rep", 0) or 0)
    old_tier = int(state.get("promotion_tier", 1) or 1)
    old_title = state.get("promotion_title", "Probationary Agent")

    if is_missed_mandatory and old_rep == 0:
        state["salary_ration_suspended"] = True

    arch = str(state.get("faction_archetype_key") or "")
    new_rep = max(0, min(100, old_rep + int(delta_rep or 0)))
    t_info = get_anomalous_promotion_tier_info(new_rep, arch)
    new_tier = t_info["tier"]
    new_title = t_info["title"]

    if is_mandatory_completion or (delta_rep > 0 and is_mandatory_completion):
        state["salary_ration_suspended"] = False
        state["mandatory_bounty_completed_today"] = True

    import db as _db_fac
    sess_row = _db_fac.get_session(session_id) or {}
    turn_now = int(sess_row.get("turn_count", 0) or 0)
    rep_hist = list(state.get("rep_history") or [])
    rep_hist.append({
        "turn": turn_now,
        "delta": int(delta_rep or 0),
        "old_rep": old_rep,
        "new_rep": new_rep,
        "reason": reason,
    })
    state["rep_history"] = rep_hist
    state["promotion_rep"] = new_rep
    state["promotion_tier"] = new_tier
    state["promotion_title"] = new_title
    save_anomalous_faction_state(session_id, state, user_id=user_id)

    promoted = new_tier > old_tier
    demoted = new_tier < old_tier
    msg_parts = [f"Agent Reputation {'+' if delta_rep >= 0 else ''}{delta_rep} ({old_rep} -> {new_rep}/100)"]
    if reason:
        msg_parts.append(f"[{reason}]")
    if promoted:
        msg_parts.append(f"🎖️ PROMOTED to Tier {new_tier}: {new_title}!")
    elif demoted:
        msg_parts.append(f"⚠️ DEMOTED to Tier {new_tier}: {new_title}!")
    elif is_missed_mandatory and old_rep == 0:
        msg_parts.append("⚠️ Probationary Floor (0 Rep) violation: Daily Salary / Shrine Ration privileges suspended until a Mandatory Bounty is completed!")

    return {
        "changed": True,
        "old_rep": old_rep,
        "new_rep": new_rep,
        "old_tier": old_tier,
        "new_tier": new_tier,
        "old_title": old_title,
        "new_title": new_title,
        "promoted": promoted,
        "demoted": demoted,
        "salary_ration_suspended": state.get("salary_ration_suspended", False),
        "state": state,
        "message": " ".join(msg_parts),
    }


def join_or_transfer_anomalous_faction(
    session_id: int,
    target_faction_or_archetype: str,
    user_id: int | None = None,
) -> Dict[str, Any]:
    """
    Enlists a Freelancer or transfers an existing Agent into one of the 6 joinable adult factions
    (or resigns to Independent Freelancer), resetting Promotion Tier to Tier 1 (0 Rep).
    In `anomalous_high_school`, enforces asymmetric membership:
    - Student Operatives may join High School Clubs, but cannot join adult Anomalous Agencies/Factions.
    - Adult Operatives may join all 6 adult Anomalous Factions, but cannot join High School Clubs.
    """
    import db
    from mechanics.characters.rosters.origin_mode import (
        is_student_operative,
        is_adult_operative,
        get_session_origin_mode,
    )

    sess = db.get_session(session_id) or {}
    scen_key = str(sess.get("scenario") or "anomalous_incursions")
    factions = ensure_starter_factions(session_id, scen_key)
    target_clean = str(target_faction_or_archetype or "").strip().lower()
    is_anom_hs = scenario_data.is_anomalous_high_school_scenario(scen_key)

    is_student = is_student_operative(sess) or (get_session_origin_mode(sess) == "student")
    is_adult = is_adult_operative(sess) or (get_session_origin_mode(sess) == "adult")

    if target_clean in ("student_freelancer", "student"):
        if not is_anom_hs:
            return {
                "success": False,
                "error": "Student Freelancer is only available in Anomalous High scenarios.",
            }
        if is_adult:
            return {
                "success": False,
                "error": "Adult Special Agents cannot operate as High School Student Freelancers or adopt student origin.",
            }

    default_free_title = "Independent Student Operative" if is_student else "Independent Freelancer"

    def _abandon_old_bounties(target_arch: str) -> None:
        try:
            from mechanics.narrative.quests.bounty import parse_anomalous_quest_board_source
            active_qs = db.get_session_quests(session_id, status="Active") or []
            allowed_keep = {"freelance_app", "story_quest", "spirit_court"}
            if target_arch and target_arch not in ("freelancer", "student_freelancer"):
                allowed_keep.add(target_arch)
            for aq in active_qs:
                qid = str(aq.get("quest_id") or "")
                qnotes = str(aq.get("quest_notes") or "")
                is_mand = qid.upper().startswith("MAND-") or "mandatory_daily:1" in qnotes
                b_src = parse_anomalous_quest_board_source(aq, session_id=session_id)
                if is_mand or (b_src not in allowed_keep):
                    db.update_quest_status(session_id, qid, "Abandoned")
        except Exception:
            pass

    def _cleanup_post_transfer(target_arch: str) -> list[str]:
        notices: list[str] = []
        # 1. Sync faction standings (+25 own, -25 rivals) & lorebook dispositions
        try:
            is_target_outlaw = target_arch in ANOMALOUS_OUTLAW_ARCHETYPES
            spec_tgt = get_anomalous_faction_spec(target_arch)
            tgt_rivals = set(spec_tgt.get("rivals") or ())
            for f_row in factions:
                f_a = infer_anomalous_faction_archetype(f_row)
                cur_rep = int(f_row.get("reputation_score") or 0)
                if f_a == target_arch and target_arch not in ("freelancer", "student_freelancer"):
                    if cur_rep < 25:
                        db.upsert_faction(session_id, name=f_row["name"], delta_score=25 - cur_rep)
                elif f_a in ANOMALOUS_OUTLAW_ARCHETYPES or (is_target_outlaw and f_a in tgt_rivals):
                    if cur_rep > -25:
                        db.upsert_faction(session_id, name=f_row["name"], delta_score=-25 - cur_rep)
        except Exception:
            pass
        try:
            from mechanics.characters.rosters.agent_roster import sync_agent_lorebook_dispositions
            sync_agent_lorebook_dispositions(session_id, target_arch, scen_key=scen_key)
        except Exception:
            pass

        # 2. Escort player out of restricted inner HQ wings they no longer own
        try:
            sess_now = db.get_session(session_id) or sess
            cur_nid = str(sess_now.get("current_node_id") or "").strip().lower()
            cur_loc_low = str(sess_now.get("current_location") or "").lower()
            inner_hq_map = (
                ("sub_cult_", "sub_cult_entrance", "cult_faction", ("sub_cult_entrance",)),
                ("sub_synd_", "sub_synd_entrance", "clandestine_faction", ("sub_synd_entrance",)),
                ("sub_priv1_", "sub_priv1_entrance", "private_agency_1", ("sub_priv1_entrance", "sub_priv1_dispatch")),
                ("sub_priv2_", "sub_priv2_entrance", "private_agency_2", ("sub_priv2_entrance", "sub_priv2_dispatch")),
                ("loc_et_five_story_pagoda", "loc_et_main_sanctuary", "monastic_order", ()),
                ("loc_et_reliquary_pagoda", "loc_et_main_sanctuary", "monastic_order", ()),
                ("loc_et_exorcist_dojo", "loc_et_main_sanctuary", "monastic_order", ()),
            )
            escort_nid = ""
            is_outlaw_starter_res = (
                cur_nid.startswith(("sub_cult_res_", "sub_synd_res_"))
                or "sub_cult_res_" in cur_loc_low
                or "sub_synd_res_" in cur_loc_low
            )
            if not is_outlaw_starter_res:
                for pfx, ent_nid, owner_arch, safe_set in inner_hq_map:
                    if (cur_nid.startswith(pfx) or pfx in cur_loc_low) and cur_nid not in safe_set and target_arch != owner_arch:
                        escort_nid = ent_nid
                        break
            if not escort_nid and cur_nid.startswith("loc_hq_") and cur_nid not in (
                "loc_hq_main_lobby", "loc_hq_tactical_armory", "loc_hq_field_outfitter", "loc_hq_medical_bay", "loc_hq_canteen_cafe"
            ) and target_arch != "public_agency":
                escort_nid = "loc_hq_main_lobby"
            if escort_nid:
                escort_loc = db.format_node_tiered_location(session_id, escort_nid) or escort_nid
                db.update_session(session_id, current_node_id=escort_nid, current_location=escort_loc)
                notices.append(f"Escorted out of restricted quarters to {escort_loc}.")
        except Exception:
            pass

        # 3. Evict incompatible party companions (prevents free rank-requisition carryover exploit)
        try:
            party_npcs = db.get_session_party_npcs(session_id) or []
            if party_npcs:
                from mechanics.characters.rosters.agent_roster import evaluate_anomalous_companion_recruitment
                sess_post = db.get_session(session_id) or sess
                eff_uid = int(user_id or sess_post.get("host_user_id") or 0)
                contacts = db.get_contacts(session_id, resolve_relations=False, ensure_scene=False) or []
                c_by_name = {str(c.get("name") or "").strip().lower(): c for c in contacts if isinstance(c, dict) and c.get("name")}
                kept_party = []
                evicted_names = []
                for p_comp in party_npcs:
                    if not isinstance(p_comp, dict):
                        continue
                    p_nm = str(p_comp.get("name") or "").strip()
                    p_low = p_nm.lower()
                    matched_c = c_by_name.get(p_low) or dict(p_comp)
                    aff = int(matched_c.get("relationship_score") or matched_c.get("affinity") or 0)
                    binfo = matched_c.get("basic_info") if isinstance(matched_c.get("basic_info"), dict) else {}
                    is_anom_comp = bool(
                        binfo.get("is_special_agent")
                        or p_comp.get("is_special_agent")
                        or p_comp.get("anomalous_npc_tag") in ("special_agent", "folklore_villager")
                        or binfo.get("anomalous_npc_tag") in ("special_agent", "folklore_villager")
                        or p_comp.get("faction_id")
                    )
                    if is_anom_comp and eff_uid:
                        rec_chk = evaluate_anomalous_companion_recruitment(sess_post, eff_uid, matched_c, affinity_score=aff)
                        if not rec_chk.get("allowed"):
                            evicted_names.append(p_nm)
                            continue
                    kept_party.append(p_comp)
                if evicted_names:
                    db.set_session_party_npcs(session_id, kept_party)
                    notices.append(f"Removed ineligible squadmate(s) after transfer: {', '.join(evicted_names)}.")
        except Exception:
            pass
        return notices

    if target_clean in ("freelancer", "student_freelancer", "independent_freelancer", "leave", "independent", "none", ""):
        chosen_key = "student_freelancer" if (is_student or target_clean == "student_freelancer") else "freelancer"
        with db.UnitOfWork():
            _abandon_old_bounties(chosen_key)
            state = get_anomalous_faction_state(session_id, user_id=user_id)
            state.update({
                "faction_archetype_key": chosen_key,
                "joined_faction_id": "",
                "joined_faction_name": default_free_title,
                "joined_club_id": "",
                "joined_club_name": "",
                "club_rank": 0,
                "club_title": "",
                "origin_mode": "student" if is_student else "adult",
                "promotion_rep": 0,
                "promotion_tier": 0,
                "promotion_title": default_free_title,
                "salary_ration_suspended": False,
                "mandatory_bounty_completed_today": False,
                "mandatory_bounty_id": "",
            })
            save_anomalous_faction_state(session_id, state, user_id=user_id)
            extra_notes = _cleanup_post_transfer(chosen_key)
        msg = f"You are now operating as an {default_free_title}."
        if extra_notes:
            msg += " " + " ".join(extra_notes)
        return {
            "success": True,
            "state": state,
            "message": msg,
        }

    matched_fac = None
    for f in factions:
        arch = infer_anomalous_faction_archetype(f)
        if target_clean in (
            (f.get("faction_id") or "").lower(),
            (f.get("name") or "").lower(),
            arch,
        ):
            matched_fac = f
            break
    if not matched_fac and target_clean == "private_agency":
        matched_fac = next((f for f in factions if infer_anomalous_faction_archetype(f) == "private_agency_1"), None)

    if not matched_fac:
        return {"success": False, "error": f"Faction '{target_faction_or_archetype}' not found."}

    if str(matched_fac.get("category") or "").strip().lower() == "spirit_court":
        return {
            "success": False,
            "error": (
                f"{matched_fac.get('name', 'Spirit Court')} is an autonomous Spirit Realm Court; "
                "you earn standing and hospitality there without leaving your human Agency or Club."
            ),
        }

    if is_school_club_faction(matched_fac):
        if not is_student:
            return {
                "success": False,
                "error": "Adult Special Agents cannot join High School student clubs.",
            }
        template = matched_fac.get("hierarchy_template") or matched_fac.get("category") or "club"
        rank_1_title = get_rank_title(template, 1)
        state = get_anomalous_faction_state(session_id, user_id=user_id)
        chosen_key = "student_freelancer" if (is_student or target_clean == "student_freelancer") else "freelancer"
        state.update({
            "faction_archetype_key": chosen_key,
            "joined_faction_id": matched_fac["faction_id"],
            "joined_faction_name": matched_fac["name"],
            "joined_club_id": matched_fac["faction_id"],
            "joined_club_name": matched_fac["name"],
            "club_rank": 1,
            "club_title": rank_1_title,
            "origin_mode": "student",
            "promotion_rep": 0,
            "promotion_tier": 0,
            "promotion_title": default_free_title,
            "salary_ration_suspended": False,
            "mandatory_bounty_completed_today": False,
            "mandatory_bounty_id": "",
        })
        save_anomalous_faction_state(session_id, state, user_id=user_id)
        return {
            "success": True,
            "faction": matched_fac,
            "state": state,
            "message": f"Joined {matched_fac['name']} as a Rank 1 {rank_1_title}!",
        }

    arch = infer_anomalous_faction_archetype(matched_fac)
    if is_student:
        return {
            "success": False,
            "error": (
                "Student Special Agents cannot formally enlist in adult Anomalous Agencies. "
                "You may join High School Clubs on campus and accept freelance contracts from the Public Agency."
            ),
        }

    t1 = get_anomalous_promotion_tier_info(0, arch)
    with db.UnitOfWork():
        _abandon_old_bounties(arch)
        state = get_anomalous_faction_state(session_id, user_id=user_id)
        state.update({
            "faction_archetype_key": arch,
            "joined_faction_id": matched_fac["faction_id"],
            "joined_faction_name": matched_fac["name"],
            "joined_club_id": "",
            "joined_club_name": "",
            "origin_mode": "adult",
            "promotion_rep": 0,
            "promotion_tier": 1,
            "promotion_title": t1["title"],
            "salary_ration_suspended": False,
            "mandatory_bounty_completed_today": False,
            "mandatory_bounty_id": "",
        })
        save_anomalous_faction_state(session_id, state, user_id=user_id)
        extra_notes = _cleanup_post_transfer(arch)
        try:
            cur_day = int(sess.get("current_day", 1) or 1)
            if sess.get("id"):
                from mechanics.narrative.quests.bounty import dispatch_anomalous_mandatory_daily_bounty
                mand_q = dispatch_anomalous_mandatory_daily_bounty(
                    session_id=session_id,
                    current_day=cur_day,
                    faction_archetype_key=arch,
                    faction_name=matched_fac["name"],
                    scen_key=scen_key,
                )
                if mand_q and mand_q.get("quest_id"):
                    state = get_anomalous_faction_state(session_id, user_id=user_id)
                    state["mandatory_bounty_id"] = mand_q["quest_id"]
                    save_anomalous_faction_state(session_id, state, user_id=user_id)
        except Exception:
            pass
        try:
            from mechanics.characters.rosters.agent_roster import hydrate_faction_colleagues_to_contacts
            hydrate_faction_colleagues_to_contacts(session_id, arch, scen_key=scen_key)
        except Exception:
            pass
    msg = f"Enlisted with {matched_fac['name']} as a Tier 1 {t1['title']} (0/100 Rep)!"
    if extra_notes:
        msg += " " + " ".join(extra_notes)
    return {
        "success": True,
        "faction": matched_fac,
        "state": state,
        "message": msg,
    }


def get_agent_dossier_summary(
    session_id: int,
    user_id: int | None = None,
    *,
    persist_db: bool = True,
) -> Dict[str, Any]:
    """
    Returns the complete Agent Dossier & 5-Tier Promotion Meter summary for Dual UI display
    in both the Factions/Codex Modal and the Smartphone Bounty/Dispatch App.
    """
    import db
    from catalogs import namegen
    can_write = bool(persist_db) and not db.is_in_readonly_uow()
    session = db.get_session(session_id) or {}
    scen_key = str(session.get("scenario") or "fantasy")
    if not scenario_data.is_anomalous_incursions_scenario(scen_key):
        return {"is_anomalous_incursions": False}
    state = get_anomalous_faction_state(session_id, user_id=user_id, persist_db=can_write)
    arch = state.get("faction_archetype_key", "public_agency")
    rep = int(state.get("promotion_rep", 0) or 0)
    tier_info = get_anomalous_promotion_tier_info(rep, arch)
    tiers_list = get_anomalous_promotion_tiers_for_archetype(arch)
    suspended = bool(state.get("salary_ration_suspended", False))
    daily_salary = tier_info["daily_salary"] if (arch == "public_agency" and not suspended) else 0
    cataclysm = session.get("world_ending_anomaly")
    if not cataclysm:
        cataclysm = namegen.generate_world_ending_anomaly_profile(hash_val=int(session_id or 1))
        if can_write:
            try:
                db.update_session(session_id, extra={"world_ending_anomaly": cataclysm})
                session["world_ending_anomaly"] = cataclysm
            except Exception:
                pass
    contained_log = session.get("contained_anomalies_log") or []
    daily_incursions = session.get("daily_incursions") or session.get("daily_breaches") or []
    return {
        "is_anomalous_incursions": True,
        "faction_archetype_key": arch,
        "joined_faction_id": state.get("joined_faction_id", ""),
        "joined_faction_name": state.get("joined_faction_name", "Independent Freelancer"),
        "promotion_rep": rep,
        "promotion_tier": int(state.get("promotion_tier", 0) or 0),
        "promotion_title": state.get("promotion_title", "Independent Freelancer"),
        "tier_min_rep": tier_info["min_rep"],
        "tier_max_rep": tier_info["max_rep"],
        "next_tier_rep": tier_info["next_tier_rep"],
        "promotion_tiers": tiers_list,
        "daily_salary": daily_salary,
        "base_tier_salary": tier_info["daily_salary"] if arch == "public_agency" else 0,
        "salary_ration_suspended": suspended,
        "shrine_free_claims_today": int(state.get("shrine_free_claims_today", 0) or 0),
        "shrine_free_max_daily": int(state.get("shrine_free_max_daily", 3) or 3),
        "mandatory_bounty_completed_today": bool(state.get("mandatory_bounty_completed_today", False)),
        "mandatory_bounty_id": state.get("mandatory_bounty_id", ""),
        "active_perks": get_anomalous_faction_perks_list(arch, state.get("promotion_tier", 1), suspended),
        "contained_anomalies_log": contained_log,
        "contained_anomalies_count": len(contained_log),
        "active_daily_incursions": [inc for inc in daily_incursions if not inc.get("resolved")],
        "active_daily_breaches": [inc for inc in daily_incursions if not inc.get("resolved")],
        "world_ending_anomaly": cataclysm,
        "endless_mode_unlocked": bool(session.get("endless_mode_unlocked", False)),
    }

ensure_session_factions_seeded = ensure_starter_factions

