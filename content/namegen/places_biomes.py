"""Procedural school, residence, biome, and district/venue name generators.

Belongs here: school/campus wings, player/NPC residences, fantasy biomes, and sci-fi/cyberpunk venue names. Does not belong here: urban anomalous profile pools or LLM token resolution.
"""
from __future__ import annotations

import random

from .person_names import (
    extract_first_and_last_name,
    normalize_base_surname,
)


SCHOOL_NAME_PREFIXES = [
    # Anime / Japanese-inspired
    "Sakuragaoka", "Kiyosumi", "Hanamizuki", "Shiranui", "Fujimi", "Hakurei", "Kamome",
    "Aobajohsai", "Kurogane", "Mizuho", "Tachibana", "Shinonome", "Kasumigaoka", "Suimei",
    "Tsukimori", "Kirisaki", "Hoshizora", "Asahi", "Suzuran", "Seiryo", "Hanazono", "Ouka",
    # Western / Classical / Prestige
    "Oakhaven", "St. Jude", "Maplewood", "Crestview", "Willow Creek", "Rosewood", "Silverthorne",
    "Sunnyvale", "Northwood", "Everglade", "Ashford", "Briarcliff", "St. Michael", "Brookridge",
    "Westlake", "St. Valeria", "Oakridge", "Riverdale", "Sunnyside", "Pinewood", "Greenwood",
    "Highridge", "Kingsley", "Riverwood", "St. Claire", "Fairview", "Meadowbrook", "Ravenwood"
]

SCHOOL_NAME_SUFFIXES = [
    "Academy",
    "High School",
    "Preparatory Academy",
    "Senior High",
    "Private Academy",
    "Institute"
]


def generate_school_name(scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates a dynamic scenario-appropriate school/academy name."""
    scen = str(scenario or "high_school_drama").lower().strip()

    if "fantasy" in scen or "isekai" in scen:
        fantasy_prefixes = ["Royal Magic", "Silverleaf Arcane", "Grand Spire", "Aethelgard", "St. Celestia", "Solaria", "Astral", "Highspire", "Valerius"]
        fantasy_suffixes = ["Academy", "Scholomance", "Arcane Institute", "College of Magic", "Academy of Sorcery"]
        if hash_val is not None:
            p = fantasy_prefixes[(hash_val * 19 + 7) % len(fantasy_prefixes)]
            s = fantasy_suffixes[(hash_val * 31 + 13) % len(fantasy_suffixes)]
            return f"{p} {s}"
        return f"{random.choice(fantasy_prefixes)} {random.choice(fantasy_suffixes)}"

    if "cyberpunk" in scen or "sci_fi" in scen or "space" in scen:
        scifi_prefixes = ["Neo-Kyoto", "Aegis Orbital", "Apex Cybernetics", "Nova Horizon", "Nexus Technical", "Helios Advanced", "Vanguard"]
        scifi_suffixes = ["Institute", "Collegiate", "Academy", "Technical High", "Polytechnic"]
        if hash_val is not None:
            p = scifi_prefixes[(hash_val * 19 + 7) % len(scifi_prefixes)]
            s = scifi_suffixes[(hash_val * 31 + 13) % len(scifi_suffixes)]
            return f"{p} {s}"
        return f"{random.choice(scifi_prefixes)} {random.choice(scifi_suffixes)}"

    # Default High School Drama / Furry High School / Modern
    if hash_val is not None:
        p = SCHOOL_NAME_PREFIXES[(hash_val * 23 + 11) % len(SCHOOL_NAME_PREFIXES)]
        s = SCHOOL_NAME_SUFFIXES[(hash_val * 37 + 17) % len(SCHOOL_NAME_SUFFIXES)]
        return f"{p} {s}"
    return f"{random.choice(SCHOOL_NAME_PREFIXES)} {random.choice(SCHOOL_NAME_SUFFIXES)}"


CLASSROOM_NAMES = [
    "Class 2-B (Homeroom)",
    "Class 2-A (Homeroom)",
    "Class 2-C (Homeroom)",
    "Classroom 2-B (Homeroom)",
    "Classroom 2-A (Homeroom)",
    "Class 3-A (Homeroom)",
    "Class 3-B (Homeroom)",
    "Class 1-A (Homeroom)",
    "Class 1-B (Homeroom)",
    "Room 204 (Homeroom)",
    "Room 201 (Homeroom)",
    "Room 302 (Homeroom)",
    "Class 2-1 (Homeroom)",
    "Class 2-2 (Homeroom)",
    "Class 2-D (Homeroom)",
]


def generate_classroom_name(scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates a dynamic scenario-appropriate classroom/homeroom name."""
    scen = str(scenario or "high_school_drama").lower().strip()

    if "fantasy" in scen or "isekai" in scen:
        fantasy_classes = [
            "Novice Mage Lecture Hall (Homeroom)",
            "Arcane Theory Room 3 (Homeroom)",
            "Class 1-A Arcane Studies (Homeroom)",
            "Spire Lecture Hall B (Homeroom)",
            "Elementalist Class 2-A (Homeroom)",
            "Enchanters' Study Hall (Homeroom)"
        ]
        if hash_val is not None:
            return fantasy_classes[(hash_val * 17 + 5) % len(fantasy_classes)]
        return random.choice(fantasy_classes)

    if "cyberpunk" in scen or "sci_fi" in scen or "space" in scen:
        scifi_classes = [
            "Sector 4 Tech Lab (Homeroom)",
            "Sim-Deck Classroom 2B (Homeroom)",
            "Cyber-Theory Room 201 (Homeroom)",
            "Tactical Analytics Lab (Homeroom)",
            "Neural Interface Room 3A (Homeroom)"
        ]
        if hash_val is not None:
            return scifi_classes[(hash_val * 17 + 5) % len(scifi_classes)]
        return random.choice(scifi_classes)

    # High School Drama / Modern
    if hash_val is not None:
        return CLASSROOM_NAMES[(hash_val * 29 + 13) % len(CLASSROOM_NAMES)]
    return random.choice(CLASSROOM_NAMES)


PARK_NAME_PREFIXES = [
    # Japanese / Anime inspired
    "Sakuragaoka", "Komorebi", "Hanamizuki", "Mizuho", "Shiranui", "Tachibana", "Kasumigaoka",
    "Shinonome", "Asahi", "Suzuran", "Hanazono", "Hoshizora", "Fujimi", "Tsukimori",
    # Western / Classical / Picturesque
    "Greenwood", "Maple Grove", "Willow Creek", "Riverside", "Sunnyside", "Oakridge",
    "Peace Memorial", "Springwater", "Meadowbrook", "Central City", "Fairview", "Briarwood",
    "Silver Lake", "Crestview", "Pinewood", "Briarcliff", "Rosewood", "Brookside"
]

PARK_NAME_SUFFIXES = [
    "Park",
    "Riverside Park",
    "Memorial Park",
    "Community Park",
    "Gardens",
    "Greenway",
    "Public Park"
]


def generate_park_name(scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates a dynamic, scenario-appropriate park or garden name."""
    scen = str(scenario or "high_school_drama").lower().strip()

    if "fantasy" in scen or "isekai" in scen:
        fantasy_prefixes = ["Moonlight", "Elderwood", "Starlight", "Silverleaf", "Sunlit Meadow", "Crystal Spring", "Grand Botanical", "Celestia", "Sylvan"]
        fantasy_suffixes = ["Gardens", "Grove Commons", "Sanctuary Park", "Botanical Grounds", "Memorial Plaza", "Public Park"]
        if hash_val is not None:
            p = fantasy_prefixes[(hash_val * 23 + 7) % len(fantasy_prefixes)]
            s = fantasy_suffixes[(hash_val * 37 + 13) % len(fantasy_suffixes)]
            return f"{p} {s}"
        return f"{random.choice(fantasy_prefixes)} {random.choice(fantasy_suffixes)}"

    if "cyberpunk" in scen:
        cp_names = [
            "Sector 4 Sky Garden", "Neon Hologram Plaza Park", "Cyber-Arboretum",
            "Nexus Bio-Dome Park", "Monolith Promenade Park", "Vanguard Bio-Sphere Park",
            "Neo-Kyoto Sky Park", "Apex Central Park"
        ]
        if hash_val is not None:
            return cp_names[(hash_val * 19 + 11) % len(cp_names)]
        return random.choice(cp_names)

    if "sci_fi" in scen or "space" in scen:
        scifi_names = [
            "Station Hydroponic Arboretum", "Orbital Bio-Sphere Park", "Promenade Commons",
            "Centrifuge Botanical Park", "Colony Dome Park", "Orion Plaza Gardens"
        ]
        if hash_val is not None:
            return scifi_names[(hash_val * 19 + 11) % len(scifi_names)]
        return random.choice(scifi_names)

    if "post_apocalypse" in scen or "apocalypse" in scen:
        apoc_names = [
            "Overgrown Crater Grove", "Rust-Valley Oasis", "Wasteland Botanical Ruins",
            "Survivor's Memorial Park", "Sunken Valley Greenery"
        ]
        if hash_val is not None:
            return apoc_names[(hash_val * 19 + 11) % len(apoc_names)]
        return random.choice(apoc_names)

    if "dark_fantasy" in scen or "grimdark" in scen:
        df_names = [
            "Weeping Willow Grove", "Blackwood Memorial Grounds", "Forgotten Abbey Gardens",
            "Gallows Hill Commons", "Mourning Cloak Park"
        ]
        if hash_val is not None:
            return df_names[(hash_val * 19 + 11) % len(df_names)]
        return random.choice(df_names)

    # High School Drama / Slice of life / Modern
    if hash_val is not None:
        p = PARK_NAME_PREFIXES[(hash_val * 23 + 7) % len(PARK_NAME_PREFIXES)]
        s = PARK_NAME_SUFFIXES[(hash_val * 37 + 13) % len(PARK_NAME_SUFFIXES)]
        return f"{p} {s}"
    return f"{random.choice(PARK_NAME_PREFIXES)} {random.choice(PARK_NAME_SUFFIXES)}"


SCHOOL_ATHLETICS_NAMES = [
    "School Grounds & Athletics",
    "Varsity Athletics Complex & Stadium",
    "Campus Athletic Pavilion & Fieldhouse",
    "Sports Grounds & Stadium Complex",
    "Varsity Training Grounds & Pavilion",
    "Olympic Athletic Complex",
]

SCHOOL_COMMONS_NAMES = [
    "Student Commons & Central Plaza",
    "Central Courtyard & Dining Plaza",
    "Campus Promenade & Student Commons",
    "Sunlit Commons & Central Plaza",
    "Student Plaza & Dining Pavilion",
]

SCHOOL_ARTS_WING_NAMES = [
    "Cultural Arts & Student Union",
    "Creative Arts & Student Union Wing",
    "Student Activities Center & Arts Wing",
    "Cultural Union & Performing Arts Annex",
    "Fine Arts & Student Union Hall",
]

SCHOOL_ABANDONED_WING_NAMES = [
    "Abandoned Old Campus Building",
    "Decaying Clock Tower & Heritage Wing",
    "Old Showa Campus Annex",
    "Forgotten Clock Tower Wing",
    "Derelict Old Campus Wing",
]


def generate_school_athletics_name(scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates a dynamic scenario-appropriate school athletics zone name."""
    if hash_val is not None:
        return SCHOOL_ATHLETICS_NAMES[(hash_val * 23 + 5) % len(SCHOOL_ATHLETICS_NAMES)]
    return random.choice(SCHOOL_ATHLETICS_NAMES)


def generate_school_commons_name(scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates a dynamic scenario-appropriate student commons & central plaza zone name."""
    if hash_val is not None:
        return SCHOOL_COMMONS_NAMES[(hash_val * 17 + 7) % len(SCHOOL_COMMONS_NAMES)]
    return random.choice(SCHOOL_COMMONS_NAMES)


def generate_school_arts_wing_name(scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates a dynamic scenario-appropriate cultural arts & student union zone name."""
    if hash_val is not None:
        return SCHOOL_ARTS_WING_NAMES[(hash_val * 19 + 11) % len(SCHOOL_ARTS_WING_NAMES)]
    return random.choice(SCHOOL_ARTS_WING_NAMES)


def generate_school_abandoned_wing_name(scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates a dynamic scenario-appropriate abandoned old campus zone name."""
    if hash_val is not None:
        return SCHOOL_ABANDONED_WING_NAMES[(hash_val * 29 + 13) % len(SCHOOL_ABANDONED_WING_NAMES)]
    return random.choice(SCHOOL_ABANDONED_WING_NAMES)



def generate_player_residence_name(char_name: str = "", scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates a dynamic, scenario-tailored residence name for the player."""
    clean = str(char_name or "").strip()
    scen = str(scenario or "high_school_drama").lower().strip()

    if clean:
        # Strip trailing possessive or words if already formatted
        if clean.lower().endswith(" residence") or clean.lower().endswith(" house") or clean.lower().endswith(" apartment"):
            return clean
        if clean.endswith("'s") or clean.endswith("’s"):
            clean = clean[:-2].strip()

        parts = clean.split()
        if len(parts) >= 2:
            first_name, surname = extract_first_and_last_name(clean)
            if not surname:
                first_name, surname = parts[0], parts[-1]
            surname = normalize_base_surname(surname) or surname
            if "cyberpunk" in scen:
                return f"{surname} Residence" if hash_val and hash_val % 2 == 0 else f"{first_name}'s Apartment"
            if "sci_fi" in scen or "space" in scen:
                return f"{first_name}'s Living Quarters"
            if "fantasy" in scen or "isekai" in scen:
                return f"{surname} Residence" if hash_val and hash_val % 2 == 0 else f"{first_name}'s Cottage"
            # High School / Modern: alternate between "[Surname] Residence" and "[First]'s House"
            if hash_val is not None:
                return f"{surname} Residence" if (hash_val % 2 == 0) else f"{first_name}'s House"
            return f"{surname} Residence"
        else:
            if "cyberpunk" in scen:
                return f"{clean}'s Apartment"
            if "sci_fi" in scen or "space" in scen:
                return f"{clean}'s Living Quarters"
            if "fantasy" in scen or "isekai" in scen:
                return f"{clean}'s Cottage"
            return f"{clean}'s House"

    if "cyberpunk" in scen:
        return "Megabuilding Apartment"
    if "sci_fi" in scen or "space" in scen:
        return "Crew Living Quarters"
    if "fantasy" in scen or "isekai" in scen:
        return "Your Cottage"
    return "Player's House"


def generate_npc_residence_name(npc_name: str, scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates an authentic NPC residence name (e.g. 'Kana's House' or 'Watanabe Residence')."""
    clean = str(npc_name or "").strip()
    scen = str(scenario or "high_school_drama").lower().strip()
    if not clean:
        return "Friend's House"

    if clean.lower().endswith(" residence") or clean.lower().endswith(" house") or clean.lower().endswith(" apartment") or clean.lower().endswith(" manor") or clean.lower().endswith(" cottage"):
        return clean
    if clean.endswith("'s") or clean.endswith("’s"):
        clean = clean[:-2].strip()

    parts = clean.split()
    if len(parts) >= 2:
        first_name, surname = extract_first_and_last_name(clean)
        if not surname:
            first_name, surname = parts[0], parts[-1]
        surname = normalize_base_surname(surname) or surname
        if "fantasy" in scen or "isekai" in scen:
            return f"{surname} Manor" if hash_val and hash_val % 2 == 0 else f"{first_name}'s Cottage"
        if "cyberpunk" in scen:
            return f"{surname} Residence" if hash_val and hash_val % 2 == 0 else f"{first_name}'s Apartment"
        if hash_val is not None:
            return f"{surname} Residence" if (hash_val % 2 == 0) else f"{first_name}'s House"
        return f"{surname} Residence"
    else:
        if "fantasy" in scen or "isekai" in scen:
            return f"{clean}'s Cottage"
        if "cyberpunk" in scen:
            return f"{clean}'s Apartment"
        return f"{clean}'s House"


def generate_kingdom_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates a majestic fantasy kingdom / realm name."""
    prefixes = [
        "Aeloria", "Valerius", "Elyria", "Astrid", "Aldoria", "Highspire", "Solaria",
        "Vaeloria", "Drakensberg", "Eldoria", "Lunaria", "Aethelgard", "Gondoril", "Kaelen"
    ]
    if hash_val is not None:
        return prefixes[(hash_val * 31 + 7) % len(prefixes)]
    return random.choice(prefixes)


def generate_forest_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates an evocative regular forest / woods name with varied naming structures."""
    adjectives = [
        "Whispering", "Greenvale", "Emerald", "Pinecrest", "Sylvan", "Silverwood",
        "Sunlit", "Twilight", "Riverwood", "Briarwood", "Oakridge", "Timberveil", "Mosswood"
    ]
    nouns = ["Silverleaf", "Greenwood", "Twilight Whispers", "The Sylvan Glade", "Pinecrest", "Emerald Mist", "Sunlit Vale"]
    suffixes = ["Woods", "Forest", "Thicket", "Grove", "Wilds", "Timberlands", "Copse"]
    
    if hash_val is not None:
        pattern_mode = (hash_val * 7 + 3) % 3
        a = adjectives[(hash_val * 17 + 11) % len(adjectives)]
        s = suffixes[(hash_val * 29 + 5) % len(suffixes)]
        n = nouns[(hash_val * 13 + 7) % len(nouns)]
        clean_a = a[4:] if a.startswith("The ") else a
        if pattern_mode == 0:
            return f"{a} {s}"
        elif pattern_mode == 1:
            return f"Forest of {n}"
        else:
            return f"The {clean_a} {s}"
    
    pattern_mode = random.choice([0, 1, 2])
    if pattern_mode == 0:
        return f"{random.choice(adjectives)} {random.choice(suffixes)}"
    elif pattern_mode == 1:
        return f"Forest of {random.choice(nouns)}"
    a = random.choice(adjectives)
    clean_a = a[4:] if a.startswith("The ") else a
    return f"The {clean_a} {random.choice(suffixes)}"


def generate_ancient_forest_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates a deep, mythic primeval ancient forest name with varied structures."""
    adjectives = [
        "Elderwood", "Primeval", "Ancient", "Forgotten", "Timeless", "Mistveil",
        "Ironwood", "Ethereal", "Starfall", "Primordial", "Gloomwood", "Arcane"
    ]
    lore_places = ["Eldoria", "Mistveil", "Starfall", "The Moonwell", "Primordial Roots", "The First Grove", "Ironwood Giants"]
    suffixes = ["Deep Woods", "Ancient Forest", "Old-Growth Wilds", "Primeval Grove", "Great Canopy", "Sanctuary Woods"]
    
    if hash_val is not None:
        pattern_mode = (hash_val * 11 + 5) % 3
        a = adjectives[(hash_val * 23 + 17) % len(adjectives)]
        s = suffixes[(hash_val * 41 + 13) % len(suffixes)]
        l = lore_places[(hash_val * 19 + 7) % len(lore_places)]
        clean_a = a[4:] if a.startswith("The ") else a
        if pattern_mode == 0:
            return f"{a} {s}"
        elif pattern_mode == 1:
            return f"Great Canopy of {l}"
        else:
            return f"The {clean_a} {s}"
            
    pattern_mode = random.choice([0, 1, 2])
    if pattern_mode == 0:
        return f"{random.choice(adjectives)} {random.choice(suffixes)}"
    elif pattern_mode == 1:
        return f"Great Canopy of {random.choice(lore_places)}"
    a = random.choice(adjectives)
    clean_a = a[4:] if a.startswith("The ") else a
    return f"The {clean_a} {random.choice(suffixes)}"


def generate_mountain_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates a majestic mountain range name with varied structures."""
    prefixes = [
        "Frostpeak", "Dragonspine", "Thunderhead", "Ironhorn", "Stormwatch",
        "Cloudspire", "Skyreach", "Bloodcrag", "Shadowpeak", "Mistfall"
    ]
    suffixes = ["Mountains", "Range", "Peaks", "Crags", "Heights", "Ridge"]
    lore_peaks = ["Dragon's Spine", "Stormwatch", "The Cloudspire", "Thunderhead", "Mistfall", "The Skyreach", "Ironhorn"]
    
    if hash_val is not None:
        pattern_mode = (hash_val * 13 + 7) % 3
        p = prefixes[(hash_val * 23 + 13) % len(prefixes)]
        s = suffixes[(hash_val * 19 + 7) % len(suffixes)]
        lp = lore_peaks[(hash_val * 31 + 11) % len(lore_peaks)]
        clean_p = p[4:] if p.startswith("The ") else p
        if pattern_mode == 0:
            return f"{p} {s}"
        elif pattern_mode == 1:
            return f"Mountains of {lp}"
        else:
            return f"The {clean_p} {s}"
            
    pattern_mode = random.choice([0, 1, 2])
    if pattern_mode == 0:
        return f"{random.choice(prefixes)} {random.choice(suffixes)}"
    elif pattern_mode == 1:
        return f"Mountains of {random.choice(lore_peaks)}"
    p = random.choice(prefixes)
    clean_p = p[4:] if p.startswith("The ") else p
    return f"The {clean_p} {random.choice(suffixes)}"


def generate_desert_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates a desert / arid biome name with varied structures."""
    prefixes = [
        "Sunscorched", "Golden", "Shifting", "Crimson", "Glass", "Ashen", "Mirage", "Endless", "Sunfire"
    ]
    suffixes = ["Sands", "Wastes", "Expanse", "Dunes", "Desert", "Dune Sea"]
    lore_deserts = ["Shifting Sands", "The Golden Mirage", "Sunscorched Glass", "The Ashen Dunes", "Crimson Mirage", "The Endless Sun"]
    
    if hash_val is not None:
        pattern_mode = (hash_val * 17 + 3) % 3
        p = prefixes[(hash_val * 37 + 19) % len(prefixes)]
        s = suffixes[(hash_val * 13 + 3) % len(suffixes)]
        ld = lore_deserts[(hash_val * 29 + 17) % len(lore_deserts)]
        clean_p = p[4:] if p.startswith("The ") else p
        if pattern_mode == 0:
            return f"{p} {s}"
        elif pattern_mode == 1:
            return f"Desert of {ld}"
        else:
            return f"The {clean_p} {s}"
            
    pattern_mode = random.choice([0, 1, 2])
    if pattern_mode == 0:
        return f"{random.choice(prefixes)} {random.choice(suffixes)}"
    elif pattern_mode == 1:
        return f"Desert of {random.choice(lore_deserts)}"
    p = random.choice(prefixes)
    clean_p = p[4:] if p.startswith("The ") else p
    return f"The {clean_p} {random.choice(suffixes)}"


def generate_swamp_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates a swamp / marsh biome name with varied structures."""
    prefixes = [
        "Plague-Blighted", "Black Mire", "Witch-Mist", "Murkwater", "Sunken",
        "Rotwood", "Serpent's Tongue", "Gloom-Bog", "Vapor", "Venom-Root"
    ]
    suffixes = ["Marshes", "Swamp", "Fens", "Mire", "Bogs"]
    lore_swamps = ["Murkwater", "The Serpent's Coil", "The Witch's Hollow", "Sunken Rotwood", "The Black Mire", "Gloom-Bog"]
    
    if hash_val is not None:
        pattern_mode = (hash_val * 19 + 11) % 3
        p = prefixes[(hash_val * 29 + 17) % len(prefixes)]
        s = suffixes[(hash_val * 31 + 11) % len(suffixes)]
        ls = lore_swamps[(hash_val * 23 + 5) % len(lore_swamps)]
        clean_p = p[4:] if p.startswith("The ") else p
        if pattern_mode == 0:
            return f"{p} {s}"
        elif pattern_mode == 1:
            return f"Marshes of {ls}"
        else:
            return f"The {clean_p} {s}"
            
    pattern_mode = random.choice([0, 1, 2])
    if pattern_mode == 0:
        return f"{random.choice(prefixes)} {random.choice(suffixes)}"
    elif pattern_mode == 1:
        return f"Marshes of {random.choice(lore_swamps)}"
    p = random.choice(prefixes)
    clean_p = p[4:] if p.startswith("The ") else p
    return f"The {clean_p} {random.choice(suffixes)}"


def generate_plains_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates an idyllic farmlands / plains biome name with varied structures."""
    prefixes = [
        "Amberfield", "Golden Valley", "Sunreach", "Greenmeadow", "Harvest-Vale",
        "Windward", "Briar-Plain", "Highland Vale", "Riverbend", "Oatgrass", "Sweetmeadow"
    ]
    suffixes = ["Farmlands & Plains", "Pastures & Fields", "Agrarian Valley", "Wheatfields & Plains", "Country Plains"]
    lore_valleys = ["Sunreach", "Amberfield", "The Golden Vale", "Harvest-Vale", "Greenmeadow", "Riverbend", "The High Plains"]
    
    if hash_val is not None:
        pattern_mode = (hash_val * 23 + 13) % 4
        p = prefixes[(hash_val * 19 + 7) % len(prefixes)]
        s = suffixes[(hash_val * 23 + 13) % len(suffixes)]
        lv = lore_valleys[(hash_val * 31 + 17) % len(lore_valleys)]
        clean_p = p[4:] if p.startswith("The ") else p
        if pattern_mode == 0:
            return f"{p} {s}"
        elif pattern_mode == 1:
            return f"Plains of {lv}"
        elif pattern_mode == 2:
            return f"Fields of {lv}"
        else:
            return f"The {clean_p} {s}"
            
    pattern_mode = random.choice([0, 1, 2, 3])
    if pattern_mode == 0:
        return f"{random.choice(prefixes)} {random.choice(suffixes)}"
    elif pattern_mode == 1:
        return f"Plains of {random.choice(lore_valleys)}"
    elif pattern_mode == 2:
        return f"Fields of {random.choice(lore_valleys)}"
    p = random.choice(prefixes)
    clean_p = p[4:] if p.startswith("The ") else p
    return f"The {clean_p} {random.choice(suffixes)}"


def generate_harbor_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates a bustling coastal harbor / port town name with varied structures."""
    prefixes = [
        "Port Silverwind", "Blackanchor", "Tidehaven", "Seagull Cove", "Saltbreeze",
        "Mermaid's Quay", "Stormbay", "Azure Coast", "Pelican Pier", "Dredgeport", "Coralreach"
    ]
    suffixes = ["Harbor Town", "Trading Port", "Seaport & Docks", "Maritime Bay", "Coastal Haven"]
    lore_ports = ["Silverwind", "Blackanchor", "Tidehaven", "The Azure Coast", "Mermaid's Quay", "Stormbay"]
    
    if hash_val is not None:
        pattern_mode = (hash_val * 29 + 17) % 3
        p = prefixes[(hash_val * 31 + 17) % len(prefixes)]
        s = suffixes[(hash_val * 17 + 5) % len(suffixes)]
        lp = lore_ports[(hash_val * 19 + 11) % len(lore_ports)]
        clean_p = p[4:] if p.startswith("The ") else p
        if pattern_mode == 0:
            return f"{p} {s}"
        elif pattern_mode == 1:
            return f"Port of {lp}"
        else:
            return f"The {clean_p} {s}"
            
    pattern_mode = random.choice([0, 1, 2])
    if pattern_mode == 0:
        return f"{random.choice(prefixes)} {random.choice(suffixes)}"
    elif pattern_mode == 1:
        return f"Port of {random.choice(lore_ports)}"
    p = random.choice(prefixes)
    clean_p = p[4:] if p.startswith("The ") else p
    return f"The {clean_p} {random.choice(suffixes)}"


def generate_tundra_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates a freezing snow / glacial tundra biome name with varied structures."""
    prefixes = [
        "Frostfell", "Glacial Drift", "Everwinter", "Blizzard-Reach", "Rimewind",
        "Icepeak", "Frostbite", "Aurora-Glow", "Shiverstone", "Winterveil"
    ]
    suffixes = ["Tundra & Snow", "Glacial Expanse", "Frozen Wastes", "Ice Plains", "Permafrost Wilderness"]
    lore_tundras = ["Frostfell", "Everwinter", "The Rimewind", "The Glacial Drift", "Winterveil", "The Shiverstone"]
    
    if hash_val is not None:
        pattern_mode = (hash_val * 31 + 19) % 3
        p = prefixes[(hash_val * 37 + 11) % len(prefixes)]
        s = suffixes[(hash_val * 29 + 19) % len(suffixes)]
        lt = lore_tundras[(hash_val * 23 + 7) % len(lore_tundras)]
        clean_p = p[4:] if p.startswith("The ") else p
        if pattern_mode == 0:
            return f"{p} {s}"
        elif pattern_mode == 1:
            return f"Wastes of {lt}"
        else:
            return f"The {clean_p} {s}"
            
    pattern_mode = random.choice([0, 1, 2])
    if pattern_mode == 0:
        return f"{random.choice(prefixes)} {random.choice(suffixes)}"
    elif pattern_mode == 1:
        return f"Wastes of {random.choice(lore_tundras)}"
    p = random.choice(prefixes)
    clean_p = p[4:] if p.startswith("The ") else p
    return f"The {clean_p} {random.choice(suffixes)}"


def generate_volcano_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates a volcanic / molten ashlands biome name with varied structures."""
    prefixes = [
        "Cinder-Reach", "Ashen Waste", "Infernal Caldera", "Brimstone", "Black-Fire",
        "Magma-Vein", "Obsidian-Crag", "Hellfire", "Charcoal", "Pyre-Peak"
    ]
    suffixes = ["Ashlands & Caldera", "Volcanic Wastes", "Lava Fields", "Magma Ashlands", "Molten Craters"]
    lore_volcanoes = ["Infernal Flames", "Brimstone", "The Black Pyre", "Obsidian-Crag", "Cinder-Reach", "The Molten Core"]
    
    if hash_val is not None:
        pattern_mode = (hash_val * 37 + 23) % 3
        p = prefixes[(hash_val * 41 + 23) % len(prefixes)]
        s = suffixes[(hash_val * 13 + 7) % len(suffixes)]
        lv = lore_volcanoes[(hash_val * 17 + 13) % len(lore_volcanoes)]
        clean_p = p[4:] if p.startswith("The ") else p
        if pattern_mode == 0:
            return f"{p} {s}"
        elif pattern_mode == 1:
            return f"Caldera of {lv}"
        else:
            return f"The {clean_p} {s}"
            
    pattern_mode = random.choice([0, 1, 2])
    if pattern_mode == 0:
        return f"{random.choice(prefixes)} {random.choice(suffixes)}"
    elif pattern_mode == 1:
        return f"Caldera of {random.choice(lore_volcanoes)}"
    p = random.choice(prefixes)
    clean_p = p[4:] if p.startswith("The ") else p
    return f"The {clean_p} {random.choice(suffixes)}"


def generate_shadowlands_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates a cursed / necrotic shadowlands biome name with varied structures."""
    prefixes = [
        "Shadowveil", "Necrotic Blight", "Dreadfall", "Mourning-Reach", "Gloomspire",
        "Barrow-Downs", "Soul-Grave", "Blighted Moors", "Corrupted Waste", "Nightfall"
    ]
    suffixes = ["Shadowlands & Ruins", "Blighted Waste", "Necropolis Grounds", "Cursed Moors", "Shadow Fens"]
    lore_shadows = ["Dreadfall", "Necrotic Blight", "Shadowveil", "The Barrow-Downs", "Soul-Grave", "Mourning-Reach"]
    
    if hash_val is not None:
        pattern_mode = (hash_val * 41 + 29) % 3
        p = prefixes[(hash_val * 29 + 13) % len(prefixes)]
        s = suffixes[(hash_val * 31 + 7) % len(suffixes)]
        ls = lore_shadows[(hash_val * 19 + 5) % len(lore_shadows)]
        clean_p = p[4:] if p.startswith("The ") else p
        if pattern_mode == 0:
            return f"{p} {s}"
        elif pattern_mode == 1:
            return f"Shadowlands of {ls}"
        else:
            return f"The {clean_p} {s}"
            
    pattern_mode = random.choice([0, 1, 2])
    if pattern_mode == 0:
        return f"{random.choice(prefixes)} {random.choice(suffixes)}"
    elif pattern_mode == 1:
        return f"Shadowlands of {random.choice(lore_shadows)}"
    p = random.choice(prefixes)
    clean_p = p[4:] if p.startswith("The ") else p
    return f"The {clean_p} {random.choice(suffixes)}"


def generate_caves_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates a subterranean crystal cave network biome name with varied structures."""
    prefixes = [
        "Glow-Crystal", "Subterranean Echo", "Abyssal Stone", "Dark-Grotto", "Stalactite-Hollow",
        "Blind-Chasm", "Glimmer-Depths", "Riven-Rock", "Shadow-Cavern", "Luminescent"
    ]
    suffixes = ["Cave Network", "Crystal Caverns", "Subterranean Tunnels", "Deep Grottos", "Stone Depths"]
    lore_caves = ["Glow-Crystal", "The Glimmer-Depths", "Riven-Rock", "The Abyssal Depths", "Stalactite-Hollow", "The Blind Caverns"]
    
    if hash_val is not None:
        pattern_mode = (hash_val * 43 + 31) % 3
        p = prefixes[(hash_val * 23 + 19) % len(prefixes)]
        s = suffixes[(hash_val * 37 + 11) % len(suffixes)]
        lc = lore_caves[(hash_val * 29 + 13) % len(lore_caves)]
        clean_p = p[4:] if p.startswith("The ") else p
        if pattern_mode == 0:
            return f"{p} {s}"
        elif pattern_mode == 1:
            return f"Caverns of {lc}"
        else:
            return f"The {clean_p} {s}"
            
    pattern_mode = random.choice([0, 1, 2])
    if pattern_mode == 0:
        return f"{random.choice(prefixes)} {random.choice(suffixes)}"
    elif pattern_mode == 1:
        return f"Caverns of {random.choice(lore_caves)}"
    p = random.choice(prefixes)
    clean_p = p[4:] if p.startswith("The ") else p
    return f"The {clean_p} {random.choice(suffixes)}"


def generate_chasm_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates a deep underworld abyss / chasm biome name with varied structures."""
    prefixes = [
        "Abyssal Rift", "The Great Void", "Black-Fissure", "Bioluminescent Trench",
        "Deep-Hollow", "Nether-Chasm", "Obsidian Trench", "Eldritch Fault", "Null-Chasm"
    ]
    suffixes = ["Underworld Chasm", "Abyssal Rift", "Subterranean Abyss", "Nether Trench", "Deep Fissure"]
    lore_chasms = ["The Great Void", "The Nether-Chasm", "The Obsidian Trench", "The Eldritch Rift", "The Black Fissure"]
    
    if hash_val is not None:
        pattern_mode = (hash_val * 47 + 37) % 3
        p = prefixes[(hash_val * 19 + 29) % len(prefixes)]
        s = suffixes[(hash_val * 41 + 17) % len(suffixes)]
        lch = lore_chasms[(hash_val * 31 + 7) % len(lore_chasms)]
        clean_p = p[4:] if p.startswith("The ") else p
        if pattern_mode == 0:
            return f"{p} {s}"
        elif pattern_mode == 1:
            return f"Chasm of {lch}"
        else:
            return f"The {clean_p} {s}"
            
    pattern_mode = random.choice([0, 1, 2])
    if pattern_mode == 0:
        return f"{random.choice(prefixes)} {random.choice(suffixes)}"
    elif pattern_mode == 1:
        return f"Chasm of {random.choice(lore_chasms)}"
    p = random.choice(prefixes)
    clean_p = p[4:] if p.startswith("The ") else p
    return f"The {clean_p} {random.choice(suffixes)}"


def generate_dungeon_name(scenario: str = "fantasy", hash_val: int = None) -> str:
    """Generates an ancient multi-level dungeon labyrinth biome name with varied structures."""
    prefixes = [
        "Forgotten Crypt", "Iron-Labyrinth", "Dread-Catacombs", "Sunken Vaults",
        "Titan's Tomb", "Runed-Gauntlet", "Cursed Labyrinth", "Obsidian Gauntlet", "Ancient Citadel"
    ]
    suffixes = ["Dungeon Complex", "Stone Labyrinth", "Ancient Catacombs", "Underground Vaults", "Trap Chambers"]
    lore_dungeons = ["The Forgotten Crypt", "The Titan's Tomb", "The Iron-Labyrinth", "The Sunken Vaults", "The Obsidian Gauntlet"]
    
    if hash_val is not None:
        pattern_mode = (hash_val * 53 + 41) % 3
        p = prefixes[(hash_val * 31 + 23) % len(prefixes)]
        s = suffixes[(hash_val * 29 + 5) % len(suffixes)]
        ld = lore_dungeons[(hash_val * 17 + 19) % len(lore_dungeons)]
        clean_p = p[4:] if p.startswith("The ") else p
        if pattern_mode == 0:
            return f"{p} {s}"
        elif pattern_mode == 1:
            return f"Labyrinth of {ld}"
        else:
            return f"The {clean_p} {s}"
            
    pattern_mode = random.choice([0, 1, 2])
    if pattern_mode == 0:
        return f"{random.choice(prefixes)} {random.choice(suffixes)}"
    elif pattern_mode == 1:
        return f"Labyrinth of {random.choice(lore_dungeons)}"
    p = random.choice(prefixes)
    clean_p = p[4:] if p.startswith("The ") else p
    return f"The {clean_p} {random.choice(suffixes)}"


def generate_cyber_city_name(scenario: str = "cyberpunk", hash_val: int = None) -> str:
    """Generates a high-tech cyberpunk city name."""
    prefixes = [
        "Neo-Veridia", "Night City", "New Kyoto", "Aegis Prime", "Apex Megacity",
        "Nova Kowloon", "Cyber-Vanguard", "Delta-9 Sprawl", "Chrono-Metropolis"
    ]
    if hash_val is not None:
        return prefixes[(hash_val * 41 + 13) % len(prefixes)]
    return random.choice(prefixes)


def generate_planet_name(biome_type: str = "", hash_val: int = None) -> str:
    """Generates an evocative sci-fi planet name."""
    roots = [
        "Zephyrus", "Aethelgard", "Vanguard", "Orion", "Xyron", "Chronos", "Aegis", "Solaria",
        "Tartarus", "Hyperion", "Glaciem", "Ignis", "Verdantia", "Nautilus", "Kryos", "Vesper"
    ]
    designations = ["Prime", "Secundus", "Major", "Minor", "IX", "IV", "VII", "Alpha", "Omega"]
    if hash_val is not None:
        b_offset = sum(ord(c) for c in biome_type) if biome_type else 0
        r = roots[(hash_val * 37 + b_offset * 13 + 11) % len(roots)]
        d = designations[(hash_val * 19 + b_offset * 7 + 7) % len(designations)]
        return f"Planet {r} {d}"
    return f"Planet {random.choice(roots)} {random.choice(designations)}"


def generate_space_station_name(hash_val: int = None) -> str:
    """Generates a sci-fi space station name."""
    prefixes = ["Orion Nebula", "Aegis Orbital", "Vanguard Gateway", "Nova Horizon", "Apex Centrifuge", "Chronos Citadel", "Starlight Nexus"]
    suffixes = ["Station Alpha", "Outpost 9", "Spire One", "Gateway", "Array Beta", "Command Hub"]
    if hash_val is not None:
        p = prefixes[(hash_val * 23 + 17) % len(prefixes)]
        s = suffixes[(hash_val * 31 + 5) % len(suffixes)]
        return f"{p} {s}"
    return f"{random.choice(prefixes)} {random.choice(suffixes)}"


def generate_airship_name(scenario: str = "steampunk", hash_val: int = None) -> str:
    """Generates a magnificent steampunk airship / zeppelin name."""
    prefixes = [
        "HMS Leviathan", "The Brass Sovereign", "The Zephyr Queen", "Gargantuan Ironclad",
        "The Celestial Kraken", "The Aether Dreadnought", "The Clockwork Titan", "The Storm Swallow"
    ]
    if hash_val is not None:
        return prefixes[(hash_val * 29 + 13) % len(prefixes)]
    return random.choice(prefixes)


def generate_seaside_name(scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates a scenic seaside / bay name."""
    prefixes = ["Minami", "Seaside", "Sunrise", "Shiranui", "Oceanview", "Coral", "Azure", "Kamome", "Shiokaze"]
    suffixes = ["Bay & Coastline", "Beach & Waterfront", "Coastal Pier & Bay", "Harbor Bay"]
    if hash_val is not None:
        p = prefixes[(hash_val * 17 + 7) % len(prefixes)]
        s = suffixes[(hash_val * 23 + 11) % len(suffixes)]
        return f"{p} {s}"
    return f"{random.choice(prefixes)} {random.choice(suffixes)}"


def generate_recreation_park_name(scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates a recreational woodland / lake park name without mountain references."""
    prefixes = ["Sakura Blossom", "Greenwood", "Pinecrest", "Asahi Grove", "Misty Lake", "Cedar Woodland", "Komorebi"]
    suffixes = ["Recreational Park", "Park & Nature Trails", "Woodland & Campsite Park", "Hilltop Recreational Park"]
    if hash_val is not None:
        p = prefixes[(hash_val * 31 + 17) % len(prefixes)]
        s = suffixes[(hash_val * 19 + 5) % len(suffixes)]
        return f"{p} {s}"
    return f"{random.choice(prefixes)} {random.choice(suffixes)}"


def generate_cafe_name(scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates a charming café name."""
    names = [
        "Sunny Days Café", "Blue Velvet Café", "Café Monolith", "Sweet Romance Bakery & Café",
        "Starlight Coffee & Tea", "Komorebi Tea Lounge", "Manga & Brew Café", "Cat & Clover Café"
    ]
    if hash_val is not None:
        return names[(hash_val * 23 + 19) % len(names)]
    return random.choice(names)


def generate_arcade_name(scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates an energetic arcade center name."""
    names = [
        "Pixel Paradise Arcade", "CyberZone Game Center", "Neon Knights Arcade",
        "Supernova Game Lounge", "Chrono-Quest Arcade", "Retro Rumble Game Bar"
    ]
    if hash_val is not None:
        return names[(hash_val * 29 + 11) % len(names)]
    return random.choice(names)


def generate_ripperdoc_name(scenario: str = "cyberpunk", hash_val: int = None) -> str:
    """Generates a gritty ripperdoc clinic name."""
    names = [
        "Dr. Vance's Ripperdoc Clinic", "Chrome Spine Augmentations", "Neon Needle Clinic",
        "Apex Bio-Hardware Lab", "Dr. Kusanagi's Cyber-Ward", "Overclock Surgery Den"
    ]
    if hash_val is not None:
        return names[(hash_val * 31 + 7) % len(names)]
    return random.choice(names)


def generate_commercial_district_name(scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates an evocative downtown / city center shopping promenade name."""
    prefixes = [
        "Sakuragaoka", "Ouka", "Minami", "Chuo", "Hanamizuki", "Tsukimi",
        "Komorebi", "Aoba", "Asahi", "Shin-Komiya", "Suzuran", "Midori"
    ]
    suffixes = [
        "Downtown", "Downtown Promenade", "Downtown Core",
        "Downtown Shopping District", "Avenue Downtown", "Downtown & City Square"
    ]
    if hash_val is not None:
        p = prefixes[(hash_val * 17 + 13) % len(prefixes)]
        s = suffixes[(hash_val * 23 + 7) % len(suffixes)]
        return f"{p} {s}"
    return f"{random.choice(prefixes)} {random.choice(suffixes)}"


def generate_residential_neighborhood_name(scenario: str = "high_school_drama", hash_val: int = None) -> str:
    """Generates a cozy suburban residential neighborhood name."""
    prefixes = [
        "Miyamae", "Sakura Hill", "Midori-cho", "Komorebi Heights", "Asahigaoka",
        "Hanamizuki", "Tsukimigaoka", "Kaede", "Wakaba", "Aobadai", "Hinata"
    ]
    suffixes = [
        "Residential Neighborhood", "Residential Suburban District", "Residential Quarter",
        "Residential Town", "Hillside Residential District"
    ]
    if hash_val is not None:
        p = prefixes[(hash_val * 29 + 11) % len(prefixes)]
        s = suffixes[(hash_val * 19 + 3) % len(suffixes)]
        return f"{p} {s}"
    return f"{random.choice(prefixes)} {random.choice(suffixes)}"
