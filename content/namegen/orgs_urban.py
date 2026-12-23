"""Anomalous agencies, cults, regional urban zone/facility pools, and deep LLM token resolution.

Belongs here: agency/syndicate/entity generators, regional urban city profiles, and `resolve_tokens_deep`. Does not belong here: starter faction roster definitions or person-name pool compilation.
"""
from __future__ import annotations

import hashlib
import random
import re
from typing import Any


def _domain_hash_int(hash_val: int, domain: str) -> int:
    """Domain-separated SHA-256 hash so city profile, city name, zone, and facility draws are decorrelated."""
    digest = hashlib.sha256(f"{int(hash_val)}:{domain}".encode("utf-8")).hexdigest()
    return int(digest[:16], 16)

from .person_generator import (
    _get_scenario_data,
    generate_person_name,
    generate_role,
)
from .person_names import is_generic_role_name
from .places_biomes import (
    generate_classroom_name,
    generate_park_name,
    generate_school_name,
)


_TOKEN_RE = re.compile(r"\{{1,2}(PERSON|PLACE|ROLE|SCHOOL|CLASSROOM|PARK)(?:_\w+)?\}{1,2}", re.IGNORECASE)


def format_org_acronym(name: str) -> str:
    """Extracts uppercase initials from an organization name into a punctuated acronym (e.g. 'C.W.C.A.')."""
    words = [w for w in str(name or "").replace("-", " ").split() if w and w.lower() not in ("of", "the", "and", "for", "&")]
    initials = [w[0].upper() for w in words if w[0].isalnum()]
    return ".".join(initials) + ("." if initials else "")


def generate_agency_name(scenario: str = "urban_anomalies", hash_val: int = None) -> str:
    """Generates a procedural paranormal investigation / containment organization name (inspired by SCP, Control, Chainsaw Man)."""
    scopes = [
        "Metropolitan", "Municipal", "Civic", "Central", "Federal",
        "National", "Regional", "State", "City", "Sovereign"
    ]
    domains = [
        "Ward Control", "Breach Defense", "Anomaly Mitigation", "Occult Affairs",
        "Crisis Containment", "Aberration Response", "Threat Suppression",
        "Reality Stabilization", "Special Containment", "Cryptid Oversight"
    ]
    bodies = [
        "Bureau", "Agency", "Directorate", "Commission",
        "Division", "Authority", "Initiative"
    ]
    if hash_val is not None:
        sc = scopes[(hash_val * 31 + 7) % len(scopes)]
        dm = domains[(hash_val * 19 + 13) % len(domains)]
        bd = bodies[(hash_val * 23 + 17) % len(bodies)]
    else:
        sc = random.choice(scopes)
        dm = random.choice(domains)
        bd = random.choice(bodies)

    return f"{sc} {dm} {bd}"


def generate_agency_hq_name(scenario: str = "urban_anomalies", hash_val: int = None) -> str:
    """Generates the headquarters facility name that reflects the procedural agency name in crisp acronym format."""
    agency = generate_agency_name(scenario, hash_val)
    acronym = format_org_acronym(agency)
    return f"{acronym} HQ" if acronym else f"{agency} HQ"


def generate_exorcist_order_name(scenario: str = "anomalous_incursions", hash_val: int = None) -> str:
    """Generates a procedural Eastern Exorcist Clan / Monastic Shrine Order name."""
    prefixes = [
        "Vermilion Lotus", "Mount Ryujin", "Eightfold Pagoda", "Tenryu-ji",
        "Crimson Talisman", "Byakko Shrine", "Celestial Bell", "Kiyomizu",
        "Amaterasu Seal", "Silent Sutra", "Jade Dragon", "Twilight Torii"
    ]
    suffixes = [
        "Exorcist Order", "Onmyoji Clan", "Monastic Sealing Order",
        "Shrine Wardens", "Spirit-Pacification Conclave", "Ascetic Brotherhood"
    ]
    if hash_val is not None:
        p = prefixes[(hash_val * 29 + 11) % len(prefixes)]
        s = suffixes[(hash_val * 19 + 7) % len(suffixes)]
        return f"The {p} {s}"
    return f"The {random.choice(prefixes)} {random.choice(suffixes)}"


def generate_private_agency_name(scenario: str = "anomalous_incursions", hash_val: int = None, agency_index: int = 1) -> str:
    """Generates a procedural Private Anomaly Hunting Agency name.
    - agency_index == 1: Big Corporate Conglomerate (3 words max).
    - agency_index >= 2: Humble Local Small-Business Agency (3 words max).
    """
    idx = int(agency_index or 1)
    if idx >= 2:
        prefixes = [
            "Crossroad", "Harborview", "Northside", "Ironwood", "Kestrel", "Bayside",
            "Redbrick", "Cornerstone", "Eastgate", "Daybreak", "Westside", "Pinecrest"
        ]
        domains = [
            "Investigations", "Containment", "Consultants", "Security",
            "Wardcraft", "Associates", "Mitigation", "Fieldwork"
        ]
        suffixes = [
            "LLC", "Co.", "Agency", "Partners", "Associates", "Group"
        ]
    else:
        prefixes = [
            "Hyperion", "Vespera", "Apex", "Monolith", "Aegis", "Ouroboros",
            "Helios", "Sovereign", "Omniguard", "Kronos", "Valiance", "Vanguard"
        ]
        domains = [
            "Bio-Defense", "Dynamics", "Containment", "Tactical",
            "Applied-Tech", "Security", "Risk-Control", "Defense"
        ]
        suffixes = [
            "Corp", "Conglomerate", "Holdings", "Group", "Incorporated"
        ]
    idx_salt = idx * 43
    if hash_val is not None:
        h = int(hash_val) + idx_salt
        p = prefixes[(h * 31 + 5) % len(prefixes)]
        d = domains[(h * 17 + 11) % len(domains)]
        s = suffixes[(h * 23 + 3) % len(suffixes)]
        return f"{p} {d} {s}"
    p = random.choice(prefixes)
    d = random.choice(domains)
    s = random.choice(suffixes)
    return f"{p} {d} {s}"


def generate_occult_cult_name(scenario: str = "anomalous_incursions", hash_val: int = None) -> str:
    """Generates a procedural Occult Anomaly Cult faction name."""
    adjectives = [
        "Hollow", "Pale", "Weeping", "Inverted", "Sunken", "Crimson",
        "Unblinking", "Seventh", "Silent", "Gilded", "Static", "Spiral"
    ]
    nouns = [
        "Aperture", "Broadcast", "Eclipse", "Choir", "Threshold", "Meridian",
        "Witnesses", "Cathedral", "Covenant", "Spiral", "Litany", "Chrysalis"
    ]
    titles = [
        "Children of the", "Order of the", "Congregation of the",
        "Disciples of the", "Church of the", "Heralds of the"
    ]
    if hash_val is not None:
        h = int(hash_val)
        t = titles[(h * 19 + 7) % len(titles)]
        a = adjectives[(h * 29 + 13) % len(adjectives)]
        n = nouns[(h * 37 + 5) % len(nouns)]
        if a == n:
            n = nouns[(h * 37 + 6) % len(nouns)]
        return f"{t} {a} {n}"
    t = random.choice(titles)
    a = random.choice(adjectives)
    n = random.choice([x for x in nouns if x != a] or nouns)
    return f"{t} {a} {n}"


def generate_clandestine_syndicate_name(scenario: str = "anomalous_incursions", hash_val: int = None) -> str:
    """Generates a procedural Clandestine / 'Sus' Syndicate faction name."""
    prefixes = [
        "Sub-Level Zero", "Black-Ribbon", "Cipher-Nine", "Mirror-Shard",
        "Null-Protocol", "Nightshade", "Dead-Drop", "Glass-Key",
        "Phantom-Ledger", "Onyx-Brokerage", "Redacted-Hand", "Grey-Market"
    ]
    bodies = [
        "Directorate", "Consortium", "Exchange", "Syndicate",
        "Cabal", "Network", "Cartel", "Collective"
    ]
    if hash_val is not None:
        h = int(hash_val)
        p = prefixes[(h * 41 + 9) % len(prefixes)]
        b = bodies[(h * 23 + 15) % len(bodies)]
        return f"The {p} {b}"
    return f"The {random.choice(prefixes)} {random.choice(bodies)}"


def generate_anomalous_entity_name(archetype_or_tag: str = "", hash_val: int = None, category_tag: str = "") -> str:
    """
    Generates a procedural anomalous entity name fitting Anomalous Incursions
    (no numeric threat grades).
    """
    descriptors = [
        "Static-Stitched", "Non-Euclidean", "Mirrored", "Porcelain-Faced",
        "Fluorescent", "Hollow-Eyed", "Whispering", "Subway-Born", "Inverted",
        "Vein-Woven", "Clockwork-Spined", "Ash-Draped", "Cathode-Ray",
        "Geometry-Warped", "Rain-Soaked", "Headless-Mannequin", "Signal-Lost"
    ]
    forms = [
        "Mannequin Amalgam", "Commuter Phantom", "Broadcast Doppelganger",
        "Corridor Stalker", "Censor-Hound", "Concrete Weaver", "Echo-Parasite",
        "Warden-Automaton", "Flesh-Choir Vessel", "Threshold Harbinger",
        "Mirror-Wraith", "Turnstile Mimic", "Neon Specter", "Reliquary Fiend"
    ]
    tag_l = str(category_tag or archetype_or_tag or "").lower()
    if "cognitohazard" in tag_l:
        forms = ["Broadcast Doppelganger", "Echo-Parasite", "Signal-Choir Phantasm", "Memetic Stalker"]
    elif "spatial_warp" in tag_l:
        forms = ["Corridor Weaver", "Turnstile Mimic", "Folding-Stairwell Entity", "Tesseract Hound"]
    elif "bio_aberration" in tag_l:
        forms = ["Flesh-Choir Vessel", "Vein-Stitched Amalgam", "Subway Chimera", "Carapace Husker"]
    elif "cursed_relic" in tag_l:
        forms = ["Mannequin Amalgam", "Porcelain Automaton", "Reliquary Idol", "Clockwork Effigy"]
    elif "spectral_echo" in tag_l:
        forms = ["Commuter Phantom", "Mirror-Wraith", "Midnight Platform Apparition", "Weeping Poltergeist"]

    if hash_val is not None:
        h = int(hash_val)
        desc = descriptors[(h * 31 + 11) % len(descriptors)]
        form = forms[(h * 19 + 7) % len(forms)]
        return f"The {desc} {form}"
    return f"The {random.choice(descriptors)} {random.choice(forms)}"


def generate_world_ending_anomaly_profile(hash_val: int = None) -> dict:
    """
    Deterministically rolls a procedural World-Ending Anomaly Antagonist profile
    for the 11-Chapter Anomalous Incursions story campaign.
    """
    profiles = [
        {
            "id": "cataclysm_non_euclidean_convergence",
            "name": "The Non-Euclidean Convergence",
            "title": "Architect of the Inverted Metropolis",
            "classification_tags": ["aberration", "spatial_warp", "cognitohazard"],
            "element": "dark",
            "foreshadow_sign": "impossible 13th-floor corridors and backwards-running transit clocks",
            "cult_goal": "collapse the city's spatial boundaries into an eternal labyrinth",
            "syndicate_goal": "harvest dimensional fold-cores from the collapsing transit grid",
            "harbinger_name": "The Prime Tesseract Apostle",
        },
        {
            "id": "cataclysm_pale_broadcast",
            "name": "The Pale Broadcast Singularity",
            "title": "The Dead-Channel Sovereign",
            "classification_tags": ["incorporeal", "cognitohazard", "spectral_echo"],
            "element": "shock",
            "foreshadow_sign": "unplugged televisions and smartphones whispering on dead frequencies at 03:33",
            "cult_goal": "overwrite human consciousness across the metropolitan broadcast towers",
            "syndicate_goal": "monopolize cognitive-override frequencies as a black-market weapon",
            "harbinger_name": "The Dead-Frequency Conductor",
        },
        {
            "id": "cataclysm_hollow_eclipse",
            "name": "The Hollow Eclipse Sovereign",
            "title": "Devourer of the Penumbral Veil",
            "classification_tags": ["demon", "dark", "cursed_relic"],
            "element": "dark",
            "foreshadow_sign": "second shadows detaching from pedestrians beneath streetlamps",
            "cult_goal": "extinguish the Grand Temple's ancient barrier seals to summon a permanent black sun",
            "syndicate_goal": "smuggle unsealed eclipse relics to high-bidding shadow conglomerates",
            "harbinger_name": "The Penumbral Herald",
        },
        {
            "id": "cataclysm_flesh_signal_choir",
            "name": "The Flesh-Signal Choir",
            "title": "The Resonant Hive-Cathedral",
            "classification_tags": ["aberration", "bio_aberration", "swarm"],
            "element": "poison",
            "foreshadow_sign": "crimson root-like veins pulsing inside the Under-City drainage tunnels",
            "cult_goal": "merge the city's population into a single immortal biological chorus",
            "syndicate_goal": "synthesize illicit regenerative serums from anomalous hive tissue",
            "harbinger_name": "The Crimson Cantor",
        },
        {
            "id": "cataclysm_ouroboros_meridian",
            "name": "The Ouroboros Meridian",
            "title": "Engine of the Fractured Hour",
            "classification_tags": ["construct", "spatial_warp", "cursed_relic"],
            "element": "ice",
            "foreshadow_sign": "localized time-loops freezing entire city blocks in repeating 60-second echoes",
            "cult_goal": "shatter linear time and trap the metropolis in an endless midnight",
            "syndicate_goal": "exploit temporal stasis vaults to execute untraceable heists",
            "harbinger_name": "The Chronos-Broken Warden",
        },
    ]
    if hash_val is not None:
        return dict(profiles[int(hash_val) % len(profiles)])
    return dict(random.choice(profiles))


REGIONAL_CITY_PROFILES: list[dict[str, Any]] = [
    {
        "id": "kanto_bay",
        "region": "East Asia Harbor",
        "city_names": ["Shin-Kanto Metropolis", "Tōkyō-Wan Harbor", "Musashi Metro", "Kanto Bay City"],
    },
    {
        "id": "pacific_bayside",
        "region": "Pacific Coast",
        "city_names": ["Cascadia Bay", "Bayhaven Metro", "New Astoria", "Pacific Harbor City"],
    },
    {
        "id": "vespera_atlantic",
        "region": "Atlantic Coast",
        "city_names": ["Vespera Metropolis", "New Meridian", "Port Halcyon", "Gramercy Metro"],
    },
    {
        "id": "haneul_songdo",
        "region": "Korean-Pacific Seaboard",
        "city_names": ["Haneul-Songdo City", "Yeouido Metro", "Busan-Wan Harbor", "Songdo Bay"],
    },
]

LINKED_EPITHET_PARENTS: dict[str, str] = {
    "loc_whispering_paleontology": "loc_uptown_museum",
    "loc_weeping_crypt": "loc_historic_cathedral",
}


def get_urban_city_profile(scenario: str = "anomalous_incursions", hash_val: int | None = None) -> dict[str, Any]:
    """Deterministically selects a single coherent regional city profile per session."""
    _ = scenario
    if hash_val is not None:
        return dict(REGIONAL_CITY_PROFILES[_domain_hash_int(hash_val, "city_profile") % len(REGIONAL_CITY_PROFILES)])
    return dict(random.choice(REGIONAL_CITY_PROFILES))


def generate_urban_city_name(scenario: str = "anomalous_incursions", hash_val: int | None = None) -> str:
    """Generates a deterministic metropolis city name aligned with the session's regional profile."""
    profile = get_urban_city_profile(scenario=scenario, hash_val=hash_val)
    names = profile.get("city_names") or ["Metro City"]
    if hash_val is not None:
        return str(names[_domain_hash_int(hash_val, "city_name") % len(names)])
    return str(random.choice(names))


_PROFILE_ZONE_PREFIX_POOLS: dict[str, dict[str, list[str]]] = {
    "kanto_bay": {
        "zone_city_center": ["Marunouchi", "Otemachi", "Chuo", "Nihonbashi", "Toranomon", "Yaesu"],
        "zone_downtown": ["Shinjuku", "Shibuya", "Ikebukuro", "Akihabara", "Ginza", "Ueno"],
        "zone_uptown": ["Aoyama", "Daikanyama", "Azabu", "Shirokane", "Yotsuya", "Ginkgo Hill"],
        "zone_ultra_rich": ["Roppongi Hills", "Den-en-chofu", "Shoto", "Yoyogi-Uehara", "Hiroo Crest", "Akasaka Terrace"],
        "zone_low_cost_wards": ["Sanya", "Kamagasaki", "Yanaka", "Kameari", "Sumida South", "Oshiage"],
        "zone_industrial": ["Keihin", "Kawasaki", "Tsurumi", "Ota Heavy", "Koto Canal", "Shin-Kiba"],
        "zone_city_docks": ["Takeshiba Pier", "Yokohama Pier", "Odaiba Basin", "Harumi Wharf", "Ariake Quay", "Toyosu Channel"],
        "zone_suburbs": ["Setagaya", "Kichijoji", "Suginami", "Nerima", "Musashino", "Mitaka"],
        "zone_seaside_beach": ["Enoshima", "Shonan", "Kamakura Bay", "Zushi Coast", "Inage Shore", "Oiso Bay"],
        "zone_woods_reserve": ["Mount Takao", "Mount Mitake", "Okutama", "Miyagase", "Chichibu", "Tanzawa Ridge"],
        "zone_theme_park": ["Odaiba Joypolis", "Makuhari Bay", "Urayasu Cove", "Kanto Wonderland", "Enoshima Funland", "Kasai Marina"],
        "zone_eastern_temple": ["Mount Ryujin", "Zojoji", "Meiji Shrine", "Tenryu Woods", "Asakusa Historic", "Jindaiji"],
        "zone_eastern_sanctuary": ["Mount Kurama", "Arashiyama", "Kifune", "Fushimi-Inari", "Hakone-Yumoto", "Mount Koya"],
        "zone_airport": ["Haneda Bay", "Narita West", "Tokyo Bay Air", "Chofu Airfield", "Ota International", "Kanto Gateway"],
        "zone_hospital": ["Saiseikai", "Toranomon", "Juntendo", "Kanto Regional", "Musashi", "Sumida"],
        "zone_university": ["Teito Metropolitan", "Waseda Central", "Kurokawa State", "Gakushuin", "Meiji Valley", "Bunkyo Collegiate"],
        "zone_chinatown": ["Yokohama Gate", "Motomachi", "Nankinmachi", "Lantern Quarter", "Peony Street", "Jade Market"],
        "zone_undercity": ["G-Cans Drainage", "Kanda Storm Vault", "Shuto Sub-Channel", "Nihonbashi Conduit", "Otemachi Sump", "Deep Floodway"],
        "zone_botanical_zoo": ["Shinjuku Gyoen", "Ueno Reserve", "Kasai", "Koishikawa", "Tama Canopy", "Shinagawa Marine"],
    },
    "pacific_bayside": {
        "zone_city_center": ["Market Street", "Embarcadero", "Union Square", "Civic Center", "Financial", "Bayfront"],
        "zone_downtown": ["Geary Street", "Fillmore", "Capitol Hill", "Belltown", "Pearl District", "SOMA Row"],
        "zone_uptown": ["Pacific Heights", "Nob Hill", "Laurelhurst", "Russian Hill", "Telegraph Hill", "Queen Anne"],
        "zone_ultra_rich": ["Presidio Crest", "Sea Cliff", "Cascadia Terrace", "Summit Hill", "Skyline Crest", "Olympic Vista"],
        "zone_low_cost_wards": ["Mission Flats", "Tenderloin", "Potrero Yard", "Dockside South", "East Crossing", "Old Harbor"],
        "zone_industrial": ["Portside Heavy", "Bayside Industrial", "Terminal Island", "Oakland Rail", "Columbia Works", "Astoria Freight"],
        "zone_city_docks": ["Fisherman's Wharf", "Port of Bayside", "South Quay", "Bayfront Pier", "Alameda Mooring", "Maritime Quay"],
        "zone_suburbs": ["Oakridge", "Greenwood", "Maple Valley", "Montclair", "Sunnyvale", "Willow Creek"],
        "zone_seaside_beach": ["Ocean Beach", "Laguna Shore", "Bayside Point", "Sunset Beach", "Surfside", "Marina Bay"],
        "zone_woods_reserve": ["Redwood Ridge", "Pinecrest Reserve", "Cedar Mountain", "Silver Lake", "Cascade Woods", "Misty Peak"],
        "zone_theme_park": ["Pacific Wave", "Silver Comet", "Crystal Cove", "Astoria Bay", "Bayside Funfair", "Boardwalk Pier"],
        "zone_eastern_temple": ["Cascade Shrine", "Cedar Torii", "Mount Tam Sanctuary", "Jindai Sister-Grove", "Misty Bamboo", "Zen Ridge"],
        "zone_eastern_sanctuary": ["Cascade Onsen", "Kifune Creek", "Hakone Sister-Valley", "Cedar Spring", "Cloud-Pine", "Shrine Ridge"],
        "zone_airport": ["Cascadia Gateway", "Sky Harbor", "Bay Area Regional", "Century Field", "Columbia Jetport", "West Coast Air"],
        "zone_hospital": ["Cascade", "Bayview", "Bayside Care", "Olympic", "Cedar Crest", "Harborview"],
        "zone_university": ["Cascadia University", "West Coast College", "Northwestern Collegiate", "Bayside Institute", "Puget University", "Redwood State"],
        "zone_chinatown": ["Grant Avenue", "Dragon Gate", "Waverly Place", "Peony Alley", "Chaozhou Way", "Golden Dragon"],
        "zone_undercity": ["Bay Storm Vault", "Sub-Surface Drainage", "Central Interceptor", "Redwood Aqueduct", "Columbia Bypass", "Deep Utility Trench"],
        "zone_botanical_zoo": ["Golden Gate Conservatory", "Cascadia Arboretum", "Bayside Marine", "Redwood Canopy", "Oceanic Research", "Coastline Habitat"],
    },
    "vespera_atlantic": {
        "zone_city_center": ["Lexington", "Vanderbilt", "Federal", "West End", "Meridian", "Downtown Central"],
        "zone_downtown": ["Broadway", "Fifth Avenue", "Crossroads", "Fulton Square", "Chelsea Row", "Hudson Yard"],
        "zone_uptown": ["Beacon Hill", "Back Bay", "Gramercy", "Belvedere", "Kensington", "Alderwood"],
        "zone_ultra_rich": ["Sovereign Crest", "Diamond Crest", "Upper Terrace", "Riverdale", "Grand Regency", "Windsor"],
        "zone_low_cost_wards": ["Southside", "East End", "Riverside", "Old Town", "Red Hook Basin", "Third Ward"],
        "zone_industrial": ["East River", "Atlas Heavy", "Continental", "Lehigh Freight", "Harbor Gate", "Ironworks"],
        "zone_city_docks": ["South Wharf", "Tidewater", "Seaport", "Atlantic Quay", "Chelsea Wharf", "Slip Seven"],
        "zone_suburbs": ["Maplewood", "Westchester", "Brookside", "Oakwood", "Cherry Hill", "Sunnybrook"],
        "zone_seaside_beach": ["Atlantic Cove", "Brighton Point", "Tidal Reach", "Bay Breeze", "Cape Shore", "Lighthouse Point"],
        "zone_woods_reserve": ["Blue Ridge", "Catskill Woods", "Timber Ridge", "Eagle Rock", "Silver Creek", "Pine Valley"],
        "zone_theme_park": ["Starlight Park", "Coney Classic", "Crystal Bay", "Grand Atlantic", "Brighton Land", "Silver Star"],
        "zone_eastern_temple": ["Harriman Shrine", "Blue Ridge Torii", "White-Pine Sanctuary", "Lantern Hollow", "Zen Valley", "Cypress Ridge"],
        "zone_eastern_sanctuary": ["Catskill Onsen", "Harriman Springs", "Kiyomizu Hollow", "Autumn Maple", "Moon-Bridge", "Cedar Sanctuary"],
        "zone_airport": ["Capital International", "Atlantic Gateway", "Trans-Oceanic", "Vespera Jetport", "Terminal Central", "Skyline Air"],
        "zone_hospital": ["Providence", "Mercy", "Belvedere", "Metropolitan", "St. Luke", "Lexington Clinical"],
        "zone_university": ["Vespera Institute", "Gramercy College", "Commonwealth Univ", "Meridian Tech", "Vespera University", "North Annex"],
        "zone_chinatown": ["Mott Street", "Pell Street", "East Market", "Dragon Pavilion", "Silk Road", "Red Lantern"],
        "zone_undercity": ["Pre-War Aqueduct", "Central Storm Vault", "Deep Tunnel System", "Sub-Level Utility", "Croton Bypass", "Lower Conduit"],
        "zone_botanical_zoo": ["Metropolitan Conservatory", "Civic Arboretum", "Atlantic Marine", "Highland Canopy", "Conservatory Wing", "Tropical Dome"],
    },
    "haneul_songdo": {
        "zone_city_center": ["Yeouido", "Gwanghwamun", "Jongno", "Euljiro", "Songdo Central", "Sinsa"],
        "zone_downtown": ["Hongdae", "Myeongdong", "Itaewon", "Garosugil", "Sinchon", "Gangnam West"],
        "zone_uptown": ["Hannam", "Samcheong", "Pyeongchang", "Banpo", "Ichon", "Seorae"],
        "zone_ultra_rich": ["Seongbuk", "Hannam Hills", "Cheongdam Crest", "Gahoe Terrace", "Dogok", "Haneul Crest"],
        "zone_low_cost_wards": ["Guro", "Mullae", "Eulji South", "Yongsan Basin", "Sindorim", "Westside Canal"],
        "zone_industrial": ["Ulsan Heavy", "Incheon Steel", "Namdong", "Sihwa Canal", "Ansan Works", "Pyeongtaek Port"],
        "zone_city_docks": ["Busan Pier", "Incheon Quay", "Songdo Wharf", "Yeongjong Basin", "Gamman Docks", "Suyoung Bay"],
        "zone_suburbs": ["Pangyo", "Bundang", "Ilsan", "Wirye", "Gwangmyeong", "Suji"],
        "zone_seaside_beach": ["Haeundae", "Gwangalli", "Songjung Shore", "Eurwangni Bay", "Wolmido Coast", "Marina Point"],
        "zone_woods_reserve": ["Bukhansan", "Namsan Ridge", "Gwanaksan", "Dobong", "Suraksan", "Inwangsan"],
        "zone_theme_park": ["Lotte Bay", "Songdo Starlight", "Haeundae Cove", "Moonlight World", "Silla World", "Crystal Tide"],
        "zone_eastern_temple": ["Jogyesa", "Bongwonsa", "Bongeunsa Ridge", "Silsangsa Woods", "Samgaksan", "Lantern Sanctuary"],
        "zone_eastern_sanctuary": ["Sorak Sanctuary", "Odaesan Torii", "Baekdamsa Onsen", "Kifune Sister-Peak", "Cedar Hot-Springs", "Moon-Stream"],
        "zone_airport": ["Incheon Air", "Gimpo Gateway", "Songdo Skyport", "Yeongjong Air", "Seongnam Field", "East Sea Air"],
        "zone_hospital": ["Severance", "Asan", "Sinchon", "Gangnam Regional", "Yonsei Clinical", "Haneul"],
        "zone_university": ["Yonsei", "Korea Central", "Songdo Institute", "Sogang", "Haneul Tech", "Namsan Collegiate"],
        "zone_chinatown": ["Incheon Chinatown", "Donganmen", "Seollindong Gate", "Chaozhou Way", "Red Lantern", "Canton Arcade"],
        "zone_undercity": ["Han River Vault", "Cheonggyecheon Conduit", "Deep Storm Basin", "Songdo Utility Trench", "Sub-Surface Bypass", "Central Sump"],
        "zone_botanical_zoo": ["Namsan Conservatory", "Grand Forest", "Lotte Marine", "Bukhansan Reserve", "Songdo Tropical", "Seoul Grand Canopy"],
    },
}

_PROFILE_FACILITY_EPITHET_POOLS: dict[str, dict[str, list[str]]] = {
    "kanto_bay": {
        "zone_city_center": ["Marunouchi", "Otemachi", "Chuo", "Nihonbashi", "Meridian", "Civic Central"],
        "zone_downtown": ["Shinjuku", "Midnight-Sun", "Neon-Mirage", "Lantern Row", "Akihabara", "Ginza"],
        "zone_uptown": ["Aoyama", "Daikanyama", "Azabu", "Shirokane", "Ginkgo Terrace", "Kensington"],
        "zone_ultra_rich": ["Roppongi Crest", "Shoto", "Imperial Gate", "Grand Regency", "Summit", "Crown Terrace"],
        "zone_low_cost_wards": ["Sanya", "Yanaka", "Canal Side", "Old Quarter", "Sumida", "Block 4"],
        "zone_industrial": ["Keihin", "Kawasaki", "Tsurumi", "Pacific Steel", "General Heavy", "Harbor View"],
        "zone_city_docks": ["Takeshiba", "Yokohama Quay", "Harbor Terminal", "Breakwater", "Tidewater", "South Wharf"],
        "zone_suburbs": ["Setagaya", "Kichijoji", "Cherry Hill", "Maple Lane", "Oakwood", "Willow Creek"],
        "zone_school_campus": ["East Wing", "West Hall", "North Quad", "South Pavilion", "Old Brick", "Cedar Walk"],
        "zone_seaside_beach": ["Enoshima", "Shonan", "Coastline", "Bay Breeze", "Seagull Cove", "Tidal Reach"],
        "zone_woods_reserve": ["Mount Takao", "Okutama", "Cedar Crest", "Misty Trail", "Pine Valley", "Forest Glen"],
        "zone_theme_park": ["Starlight", "Cosmo Bay", "Silver Comet", "Pacific Wave", "Aurora", "Crystal Harbor"],
        "zone_eastern_temple": ["Zojoji", "Tenryu", "Stone Garden", "Cypress Gate", "Lantern Hall", "Bell Tower"],
        "zone_eastern_sanctuary": ["Kurama", "Kifune", "Kiyomizu", "Hinoki", "Vermilion", "Moon-Bridge"],
        "zone_airport": ["Terminal 1", "Concourse A", "Skyline", "Haneda Bay", "Runway West", "Departure Hall"],
        "zone_hospital": ["Saiseikai", "Toranomon", "Juntendo", "Musashi", "Kanto", "Central Triage"],
        "zone_university": ["Science Wing", "Arts Quad", "North Annex", "Faculty Hall", "Research", "Lecture Hall A"],
        "zone_chinatown": ["Yokohama Gate", "Jade Garden", "Dragon Pavilion", "Silk Road", "Red Lantern", "Pearl Market"],
        "zone_undercity": ["Drainage Vault 4", "Sub-Level 2", "Runoff Canal", "Pumping Station", "Utility Sump", "Service Tunnel"],
        "zone_botanical_zoo": ["Palm Pavilion", "Greenhouse A", "Tropical Dome", "Marine Exhibit", "Aviary", "Water Lily Pond"],
    },
    "pacific_bayside": {
        "zone_city_center": ["Market Street", "Embarcadero", "Federal", "Union Square", "Meridian", "Civic Central"],
        "zone_downtown": ["Geary", "Belltown", "Crossroads", "Neon Row", "Midtown", "Capitol"],
        "zone_uptown": ["Pacific Heights", "Nob Hill", "Laurelhurst", "Alderwood", "Heritage", "Rosewood"],
        "zone_ultra_rich": ["Presidio Crest", "Sea Cliff", "Summit Hill", "Skyline", "Grand Vista", "Crown Terrace"],
        "zone_low_cost_wards": ["Mission", "Canal Side", "Depot", "Riverside", "Dockside", "Third Street"],
        "zone_industrial": ["Portside", "Bayside", "Pacific Steel", "Interstate", "General Heavy", "Atlas"],
        "zone_city_docks": ["Bayfront", "Port Basin", "South Wharf", "Harbor Terminal", "Tidewater", "Breakwater"],
        "zone_suburbs": ["Oakridge", "Greenfield", "Sunnybrook", "Meadow View", "Cedar Ridge", "Brookside"],
        "zone_school_campus": ["East Wing", "West Hall", "North Quad", "South Pavilion", "Old Brick", "Ivy Courtyard"],
        "zone_seaside_beach": ["Ocean View", "Pacific Point", "Laguna", "Surfside", "Sunset Pier", "Harbor Point"],
        "zone_woods_reserve": ["Redwood", "Timber Ridge", "Bear Creek", "Silver Creek", "Eagle Rock", "Highland Pass"],
        "zone_theme_park": ["Pacific Wave", "Starlight", "Cosmo Bay", "Crystal Cove", "Silver Comet", "Aurora"],
        "zone_eastern_temple": ["Cascade Shrine", "Cedar Gate", "Lantern Hall", "Stone Garden", "Pagoda", "Bell Tower"],
        "zone_eastern_sanctuary": ["Mist-Cedar", "Kifune Creek", "Hinoki", "Vermilion", "Stone-Lantern", "Maple Terrace"],
        "zone_airport": ["Terminal 1", "Concourse A", "Pacific Bay", "Runway West", "Skyline", "Air Cargo"],
        "zone_hospital": ["Cascade", "Bayview", "Providence", "Pacific", "Cedar Crest", "Harborview"],
        "zone_university": ["Science Wing", "Arts Quad", "Engineering Hall", "Faculty Hall", "Central Quad", "West Pavilion"],
        "zone_chinatown": ["Grant Avenue", "Golden Gate", "Dragon Pavilion", "Jade Garden", "Red Lantern", "Canton"],
        "zone_undercity": ["Storm Vault 4", "Sub-Level 2", "Runoff Canal", "Pumping Station", "Utility Sump", "Service Tunnel"],
        "zone_botanical_zoo": ["Palm Pavilion", "Greenhouse A", "Redwood Dome", "Marine Exhibit", "Terrarium", "Water Lily Pond"],
    },
    "vespera_atlantic": {
        "zone_city_center": ["Lexington", "Grand Metro", "Federal", "Meridian", "Continental", "State Street"],
        "zone_downtown": ["Broadway", "Fifth Avenue", "Crossroads", "Starlight", "Grand Central", "Center City"],
        "zone_uptown": ["Belvedere", "Gramercy", "Beacon Hill", "Wellington", "Park Avenue", "Westminster"],
        "zone_ultra_rich": ["Sovereign Crest", "Windsor", "Grand Regency", "Diamond Crest", "Highland", "Riverdale"],
        "zone_low_cost_wards": ["East Ward", "Southside", "Old Quarter", "Station Road", "Lower Basin", "North Alley"],
        "zone_industrial": ["East River", "Continental", "Interstate", "General Heavy", "Harbor View", "Atlas"],
        "zone_city_docks": ["South Wharf", "Tidewater", "Seaport", "Maritime", "Port Basin", "Dockside"],
        "zone_suburbs": ["Maplewood", "Fairview", "Pinecrest", "Highland Park", "Oakwood", "Cherry Hill"],
        "zone_school_campus": ["East Wing", "West Hall", "North Quad", "South Pavilion", "Old Brick", "Founder's Row"],
        "zone_seaside_beach": ["Atlantic Cove", "Tidal Reach", "Coastline", "Marina", "Seagull Cove", "Bay Breeze"],
        "zone_woods_reserve": ["Blue Ridge", "Pine Valley", "Lookout Point", "Whispering Pines", "Highland Pass", "Cedar Crest"],
        "zone_theme_park": ["Starlight", "Atlantic", "Aurora", "Silver Star", "Crystal Bay", "Grand Bay"],
        "zone_eastern_temple": ["Harriman Shrine", "Stone Garden", "Cypress Gate", "Lantern Hall", "Sanctuary", "Bell Tower"],
        "zone_eastern_sanctuary": ["Catskill", "Harriman", "Hinoki", "Vermilion", "Moon-Bridge", "Maple Terrace"],
        "zone_airport": ["Terminal 1", "Concourse A", "Trans-Air", "Departure Hall", "Hangar 4", "Flight Deck"],
        "zone_hospital": ["Providence", "Mercy", "Belvedere", "Metropolitan", "St. Luke", "North Clinic"],
        "zone_university": ["Science Wing", "Arts Quad", "North Annex", "Memorial Hall", "Research Lab", "Campus Center"],
        "zone_chinatown": ["Mott Street", "Pell Street", "Silk Road", "East River", "Grand Bazaar", "Fukien"],
        "zone_undercity": ["Drainage Vault 4", "Sub-Level 2", "Maintenance Trench", "Flood Gate", "Ventilation Shaft", "Storage Basin"],
        "zone_botanical_zoo": ["Orchid Wing", "Aviary", "Tropical Dome", "Marine Exhibit", "Rose Garden", "Forest Canopy"],
    },
    "haneul_songdo": {
        "zone_city_center": ["Yeouido", "Gwanghwamun", "Jongno", "Euljiro", "Songdo Central", "Meridian"],
        "zone_downtown": ["Hongdae", "Myeongdong", "Itaewon", "Neon Row", "Sinchon", "Starlight"],
        "zone_uptown": ["Hannam", "Samcheong", "Pyeongchang", "Banpo", "Ichon", "Seorae"],
        "zone_ultra_rich": ["Seongbuk", "Hannam Hills", "Cheongdam", "Gahoe Terrace", "Summit", "Skyline Crest"],
        "zone_low_cost_wards": ["Guro", "Mullae", "Yongsan Basin", "Sindorim", "Canal Side", "Old Quarter"],
        "zone_industrial": ["Ulsan Heavy", "Incheon Steel", "Namdong", "Sihwa Canal", "Bayside", "Atlas"],
        "zone_city_docks": ["Busan Quay", "Incheon Pier", "Songdo Wharf", "Maritime", "Port Basin", "Breakwater"],
        "zone_suburbs": ["Pangyo", "Bundang", "Ilsan", "Wirye", "Maple Lane", "Oakwood"],
        "zone_school_campus": ["East Wing", "West Hall", "North Quad", "South Pavilion", "Bell-Side", "Cedar Walk"],
        "zone_seaside_beach": ["Haeundae", "Gwangalli", "Songjung Shore", "Marina", "Bay Breeze", "Tidal Reach"],
        "zone_woods_reserve": ["Bukhansan", "Namsan", "Gwanaksan", "Dobong", "Misty Trail", "Cedar Crest"],
        "zone_theme_park": ["Lotte Bay", "Songdo Starlight", "Aurora", "Cosmo Bay", "Crystal Tide", "Silver Comet"],
        "zone_eastern_temple": ["Jogyesa", "Bongwonsa", "Cypress Gate", "Lantern Hall", "Stone Garden", "Bell Tower"],
        "zone_eastern_sanctuary": ["Sorak", "Odaesan", "Hinoki", "Vermilion", "Moon-Bridge", "Cedar Spring"],
        "zone_airport": ["Incheon Terminal 1", "Concourse A", "Songdo Skyport", "Departure Hall", "Hangar 4", "Skyline"],
        "zone_hospital": ["Severance", "Asan", "Sinchon", "Yonsei", "Haneul", "Central Triage"],
        "zone_university": ["Yonsei Wing", "Songdo Quad", "Sogang Hall", "Engineering Hall", "Faculty Hall", "Lecture Hall A"],
        "zone_chinatown": ["Incheon Gate", "Donganmen", "Seollindong", "Jade Garden", "Red Lantern", "Canton"],
        "zone_undercity": ["Han River Vault", "Sub-Level 2", "Runoff Canal", "Utility Sump", "Service Tunnel", "Storage Basin"],
        "zone_botanical_zoo": ["Namsan Canopy", "Greenhouse A", "Tropical Dome", "Marine Exhibit", "Terrarium", "Aviary"],
    },
}

_URBAN_ZONE_PREFIX_POOLS: dict[str, list[str]] = {
    k: v for k, v in _PROFILE_ZONE_PREFIX_POOLS["kanto_bay"].items()
}

_URBAN_FACILITY_EPITHET_POOLS: dict[str, list[str]] = {
    k: v for k, v in _PROFILE_FACILITY_EPITHET_POOLS["kanto_bay"].items()
}


def _dedupe_stuttered_location_words(name: str) -> str:
    """Removes adjacent stuttered words caused by prefix/epithet overlap (e.g. 'Neon-Mirage Neon Shopping Arcade' -> 'Neon-Mirage Shopping Arcade')."""
    if not name:
        return ""
    res = str(name)
    # 1. 'WordA-WordB WordA ...' -> 'WordA-WordB ...'
    res = re.sub(r"\b([A-Za-z]{3,})(-[A-Za-z0-9]+)\s+\1\b", r"\1\2", res, flags=re.IGNORECASE)
    # 2. 'WordA-WordB WordB ...' -> 'WordA-WordB ...'
    res = re.sub(r"\b([A-Za-z0-9]+-([A-Za-z]{3,}))\s+\2\b", r"\1", res, flags=re.IGNORECASE)
    # 3. 'WordA WordA ...' -> 'WordA ...'
    res = re.sub(r"\b([A-Za-z]{3,})\s+\1\b", r"\1", res, flags=re.IGNORECASE)
    return res


def generate_urban_zone_name(z_id: str, raw_zone_name: str, hash_val: int = None, scenario: str = "anomalous_incursions") -> str:
    """
    Generates a deterministic procedural `[Proper Name] [Functional Role]` for any Tier-1 urban zone,
    staying strictly inside one coherent regional city profile per session while preserving the base role.
    """
    if z_id == "zone_agency_hq" or "{session_agency_hq}" in str(raw_zone_name):
        return generate_agency_hq_name(scenario, hash_val=hash_val)
    if z_id == "zone_school_campus" or "{session_school}" in str(raw_zone_name):
        return generate_school_name(scenario, hash_val=hash_val)

    profile = get_urban_city_profile(scenario=scenario, hash_val=hash_val)
    p_key = str(profile.get("id") or "kanto_bay")
    zone_pools = _PROFILE_ZONE_PREFIX_POOLS.get(p_key) or _PROFILE_ZONE_PREFIX_POOLS["kanto_bay"]
    pool = zone_pools.get(z_id) or zone_pools.get("zone_city_center") or _URBAN_ZONE_PREFIX_POOLS["zone_city_center"]

    if hash_val is not None:
        prefix = pool[_domain_hash_int(hash_val, f"zone:{z_id}") % len(pool)]
    else:
        prefix = random.choice(pool)

    base = str(raw_zone_name or "").strip()
    if base.lower().startswith("the "):
        base_clean = base[4:].strip()
        return _dedupe_stuttered_location_words(f"The {prefix} {base_clean}")
    if prefix.lower() in base.lower():
        return _dedupe_stuttered_location_words(base)
    return _dedupe_stuttered_location_words(f"{prefix} {base}")


def generate_urban_facility_name(
    z_id: str,
    p_id: str,
    raw_primary_name: str,
    hash_val: int = None,
    char_name: str = "",
    scenario: str = "anomalous_incursions",
) -> str:
    """
    Generates a deterministic per-session procedural name for any Tier-2 Primary Facility in
    urban anomalous scenarios while staying inside the session's Regional City Profile and linking
    sibling wing epithets (`loc_whispering_paleontology` / `loc_weeping_crypt`).
    """
    _ = char_name
    base = str(raw_primary_name or "").strip()
    if not base or p_id in (
        "loc_player_house",
        "loc_homeroom",
        "loc_private_hq_1",
        "loc_private_hq_2",
        "loc_cult_sanctum_hq",
        "loc_clandestine_syndicate_hq",
        "loc_hidden_kitsune_village",
        "loc_hidden_bunian_village",
    ):
        return base
    if p_id == "loc_agency_hq" or "{session_agency_hq}" in base:
        if "{session_agency_hq}" in base or base.lower() == "organization headquarters":
            return generate_agency_hq_name(scenario, hash_val=hash_val)
        return base
    if p_id == "loc_theme_park":
        return generate_urban_zone_name("zone_theme_park", base, hash_val=hash_val, scenario=scenario)
    if p_id == "loc_eastern_temple":
        return generate_urban_zone_name("zone_eastern_temple", base, hash_val=hash_val, scenario=scenario)
    if p_id == "loc_general_hospital":
        return generate_urban_zone_name("zone_hospital", base, hash_val=hash_val, scenario=scenario)
    if p_id == "loc_botanical_zoo":
        return generate_urban_zone_name("zone_botanical_zoo", base, hash_val=hash_val, scenario=scenario)

    seed_pid = LINKED_EPITHET_PARENTS.get(p_id, p_id)
    h = _domain_hash_int(hash_val, f"fac:{seed_pid}") if hash_val is not None else 1
    p_offset = 0

    # 0. Private Agency rooms get corporate/boutique floor designations BEFORE Organization HQ wing prefixes
    if p_id.startswith("sub_priv1_"):
        if ":" in base:
            return base
        if p_id.endswith("_entrance"):
            desig = "Ground Concourse"
        elif p_id.endswith("_vault"):
            b_lvl = ((h * 19 + p_offset) % 5) + 2
            desig = f"Sub-Level B{b_lvl}"
        else:
            flr = ((h * 11 + p_offset) % 38) + 12
            desig = f"Floor {flr}"
        return f"{desig}: {base}"

    if p_id.startswith("sub_priv2_"):
        if ":" in base:
            return base
        if p_id.endswith("_entrance"):
            desig = "Ground Suite"
        elif p_id.endswith("_vault"):
            desig = "Sub-Cellar"
        elif p_id.endswith("_training"):
            desig = "Basement Level"
        else:
            desig = "1st Floor" if ((h * 7 + p_offset) % 2 == 0) else "2nd Floor"
        return f"{desig}: {base}"

    # 1. Organization HQ Wings: Procedural Sector / Wing / Sub-Level Designation
    if z_id == "zone_agency_hq" or p_id.startswith("loc_hq_"):
        wing_letters = ["A", "B", "C", "D", "E", "F", "G", "H"]
        w_let = wing_letters[(h * 17 + p_offset) % len(wing_letters)]
        w_num = ((h * 23 + p_offset) % 9) + 1
        if p_id == "loc_hq_main_lobby":
            lobby_prefixes = [f"Concourse {w_let}-1", f"Central Atrium 0{w_num}", f"Gatehouse Sector {w_let}", f"Rotunda Tier {w_num}"]
            desig = lobby_prefixes[(h * 13 + p_offset) % len(lobby_prefixes)]
        elif p_id == "loc_hq_containment_sector":
            sub_num = ((h * 31 + p_offset) % 12) + 4
            vault_prefixes = [f"Sub-Level {sub_num}", f"Deep Vault {w_let}-{sub_num}", f"Quarantine Trench 0{w_num}", f"Abyssal Deck {sub_num}"]
            desig = vault_prefixes[(h * 19 + p_offset) % len(vault_prefixes)]
        else:
            wing_types = [f"Wing {w_let}-{w_num}", f"Sector {w_let}-{w_num}", f"Operations Deck {w_num}", f"Division Bay {w_let}-{w_num}"]
            desig = wing_types[(h * 29 + p_offset) % len(wing_types)]
        if ":" in base:
            return base
        return f"{desig}: {base}"

    # 2. City & Outskirts Facilities: Prepend cohesive regional proper epithet
    profile = get_urban_city_profile(scenario=scenario, hash_val=hash_val)
    p_key = str(profile.get("id") or "kanto_bay")
    ep_pools = _PROFILE_FACILITY_EPITHET_POOLS.get(p_key) or _PROFILE_FACILITY_EPITHET_POOLS["kanto_bay"]
    pool = ep_pools.get(z_id) or ep_pools.get("zone_city_center") or _URBAN_FACILITY_EPITHET_POOLS["zone_city_center"]
    epithet = pool[(h * 41 + p_offset) % len(pool)].strip()

    if epithet.lower() in base.lower():
        return _dedupe_stuttered_location_words(base)
    if base.lower().startswith("the "):
        return _dedupe_stuttered_location_words(f"The {epithet} {base[4:].strip()}")
    return _dedupe_stuttered_location_words(f"{epithet} {base}")


def generate_place_name(scenario: str = "fantasy") -> str:
    d = _get_scenario_data(scenario, "place")
    if not isinstance(d, dict):
        d = {}
    patterns = d.get("patterns") or ["{prefix}{suffix}"]
    pattern = random.choice(patterns)
    return pattern.format(
        prefix=random.choice(d.get("prefixes") or ["Ash"]),
        suffix=random.choice(d.get("suffixes") or ["wood"]),
        adjective=random.choice(d.get("adjectives") or ["Silent"]),
        noun=random.choice(d.get("nouns") or ["Keep"]),
    )


def _collect_tokens(value, found: set):
    if isinstance(value, str):
        for match in _TOKEN_RE.finditer(value):
            found.add(match.group(0))
    elif isinstance(value, list):
        for item in value:
            _collect_tokens(item, found)
    elif isinstance(value, dict):
        for item in value.values():
            _collect_tokens(item, found)


def _apply_mapping(value, mapping: dict):
    if isinstance(value, str):
        for token, name in mapping.items():
            if token in value:
                value = value.replace(token, name)
        return value
    if isinstance(value, list):
        return [_apply_mapping(v, mapping) for v in value]
    if isinstance(value, dict):
        return {k: _apply_mapping(v, mapping) for k, v in value.items()}
    return value


def _extract_gender_from_token(token: str) -> str:
    t = token.upper()
    if "_FEMALE" in t or "_WOMAN" in t or "_GIRL" in t or "_F_" in t or t.endswith("_F}}") or t.endswith("_F}"):
        return "female"
    if "_MALE" in t or "_MAN" in t or "_BOY" in t or "_M_" in t or t.endswith("_M}}") or t.endswith("_M}"):
        return "male"
    return ""


def resolve_tokens_deep(value, scenario: str = "fantasy", player_gender: str = ""):
    """Find every distinct {{PERSON_n}}/{{PLACE_n}}/{{ROLE_n}}/{{SCHOOL_n}}/{{CLASSROOM_n}} (or single-brace {PERSON_n})
    token anywhere in a dict/list/str structure, roll one consistent name per distinct token
    matching the scenario's name pools, and substitute it everywhere. Safe
    to call on a full parsed LLM JSON response."""
    tokens = set()
    _collect_tokens(value, tokens)
    if not tokens:
        return value

    mapping = {}
    for token in tokens:
        t_clean = token.lstrip("{").rstrip("}").upper()
        if t_clean.startswith("PERSON"):
            gender = _extract_gender_from_token(token)
            mapping[token] = generate_person_name(scenario, gender=gender, player_gender=player_gender)
        elif t_clean.startswith("ROLE"):
            mapping[token] = generate_role(scenario)
        elif t_clean.startswith("SCHOOL"):
            mapping[token] = generate_school_name(scenario)
        elif t_clean.startswith("CLASSROOM"):
            mapping[token] = generate_classroom_name(scenario)
        elif t_clean.startswith("PARK"):
            mapping[token] = generate_park_name(scenario)
        else:
            mapping[token] = generate_place_name(scenario)
    res = _apply_mapping(value, mapping)
    if isinstance(res, dict):
        for ent in res.get("new_entities", []) or []:
            if isinstance(ent, dict) and str(ent.get("type", "person")).lower() == "person":
                if is_generic_role_name(ent.get("name")):
                    r_title = ent["name"]
                    p_name = generate_person_name(scenario, gender=ent.get("gender", ""))
                    ent["name"] = p_name
                    if r_title.lower() not in str(ent.get("description", "")).lower():
                        ent["description"] = f"{r_title} — {ent.get('description', '')}".strip(" —")
    return res
