"""Genre-tagged hobbies, core + Veil-aware conversation topics, and deterministic seasonal tastes.

Belongs here: static hobby/topic/weather-group catalogs, deterministic NPC preference derivation,
and word-boundary keyword matching. Does not belong here: SQLite queries (`db/`), turn orchestration
(`game_engine/`), or delivery adapters (`api/`).
"""
from __future__ import annotations

import hashlib
import json
import random
from typing import Any, Mapping, Sequence

from mechanics.characters.rosters.anomalous_npc_tags import (
    TAG_CIVILIAN,
    TAG_FOLKLORE_VILLAGER,
    TAG_SPECIAL_AGENT,
    classify_anomalous_npc_tag,
)
from mechanics.world.calendar.constants import (
    DEFAULT_SEASON_LENGTH,
    SEASONS,
    WEATHER_ARCHETYPES,
)
from mechanics.world.calendar.festival_engine import resolve_year_festivals

# Canonical 14 genre-tagged hobbies (Spec §6.1 / Ruling 1).
HOBBY_CATALOG: dict[str, dict[str, Any]] = {
    "reading": {
        "id": "reading",
        "label": "Reading",
        "activity_keys": ("reading",),
        "venues": ("library", "cafeteria", "residence", "shrine"),
        "related_topic": "books_lore",
        "common_ground_stats": ("INT",),
        "genres": ("campus", "fantasy", "cyberpunk", "sci_fi", "anomalous", "folklore"),
        "keywords": ("reading", "read", "novel", "novels", "book", "books", "literature", "manga", "scroll", "scrolls"),
        "trait_affinities": ("scholarly", "reserved", "methodical", "perceptive", "gentle"),
        "seed_cue": "Ask about what they have been reading lately or trade favorite books",
    },
    "sketching_art": {
        "id": "sketching_art",
        "label": "Sketching & Art",
        "activity_keys": ("sketching",),
        "venues": ("club_room", "rooftop", "market", "residence"),
        "related_topic": "art_music",
        "common_ground_stats": ("PER",),
        "genres": ("campus", "fantasy", "cyberpunk", "sci_fi", "anomalous", "folklore"),
        "keywords": ("sketch", "sketching", "drawing", "draw", "painting", "paint", "illustration", "art", "sketchbook", "canvas"),
        "trait_affinities": ("perceptive", "eccentric", "idealistic", "reserved", "gentle"),
        "seed_cue": "Notice their artistic eye and ask what subjects they love to sketch or paint",
    },
    "music_performance": {
        "id": "music_performance",
        "label": "Music & Performance",
        "activity_keys": ("rehearsing",),
        "venues": ("club_room", "tavern", "rooftop"),
        "related_topic": "art_music",
        "common_ground_stats": ("CHA",),
        "genres": ("campus", "fantasy", "cyberpunk", "sci_fi", "anomalous", "folklore"),
        "keywords": ("music", "singing", "sing", "song", "songs", "guitar", "piano", "instrument", "rehearse", "rehearsing", "perform", "band"),
        "trait_affinities": ("outgoing", "playful", "warm", "flirtatious", "earnest"),
        "seed_cue": "Chat about favorite songs, instruments, or performing in front of a crowd",
    },
    "athletics_sparring": {
        "id": "athletics_sparring",
        "label": "Athletics & Sparring",
        "activity_keys": ("sparring", "stretching"),
        "venues": ("gym", "barracks", "guildhall", "hangar"),
        "related_topic": "sports_training",
        "common_ground_stats": ("STR", "AGI"),
        "genres": ("campus", "fantasy", "cyberpunk", "sci_fi", "anomalous", "folklore"),
        "keywords": ("sparring", "spar", "training", "workout", "athletics", "running", "sports", "martial arts", "duel", "stretching", "gym"),
        "trait_affinities": ("competitive", "outgoing", "proud", "honorable", "protective", "delinquent"),
        "seed_cue": "Swap training routines or offer a friendly challenge to test their form",
    },
    "cooking_baking": {
        "id": "cooking_baking",
        "label": "Cooking & Baking",
        "activity_keys": ("cooking",),
        "venues": ("residence", "cafeteria", "tavern", "mess_deck"),
        "related_topic": "food_drink",
        "common_ground_stats": ("END",),
        "genres": ("campus", "fantasy", "cyberpunk", "sci_fi", "anomalous", "folklore"),
        "keywords": ("cooking", "cook", "baking", "bake", "recipe", "recipes", "kitchen", "pastry", "pastries", "dish", "meal"),
        "trait_affinities": ("warm", "gentle", "easygoing", "devoted", "appreciative", "earnest"),
        "seed_cue": "Ask about signature dishes, comfort recipes, or what they like baking",
    },
    "tinkering_crafts": {
        "id": "tinkering_crafts",
        "label": "Tinkering & Crafts",
        "activity_keys": ("tinkering",),
        "venues": ("club_room", "barracks", "hangar", "clinic", "containment"),
        "related_topic": "craft_tech_magic",
        "common_ground_stats": ("INT", "END"),
        "genres": ("campus", "fantasy", "cyberpunk", "sci_fi", "anomalous", "folklore"),
        "keywords": ("tinkering", "tinker", "crafting", "craft", "repair", "gadget", "gadgets", "mechanism", "workshop", "forge", "building"),
        "trait_affinities": ("methodical", "diligent", "perfectionist", "strategic", "eccentric"),
        "seed_cue": "Ask what project or stubborn mechanism they are currently taking apart",
    },
    "gaming_arcades": {
        "id": "gaming_arcades",
        "label": "Gaming & Arcades",
        "activity_keys": ("browsing_phone", "hanging_out"),
        "venues": ("club_room", "nightclub", "cafeteria", "residence"),
        "related_topic": "games_hobbies",
        "common_ground_stats": ("AGI", "LUK"),
        "genres": ("campus", "cyberpunk", "anomalous"),
        "keywords": ("gaming", "arcade", "arcades", "video game", "video games", "esports", "high score", "console", "controller", "coop"),
        "trait_affinities": ("playful", "competitive", "mischievous", "easygoing", "outgoing"),
        "seed_cue": "Bring up arcade high scores, favorite games, or a friendly rematch",
    },
    "stargazing_outdoors": {
        "id": "stargazing_outdoors",
        "label": "Stargazing & Outdoors",
        "activity_keys": ("gazing_out",),
        "venues": ("rooftop", "shrine", "street"),
        "related_topic": "nature_travel",
        "common_ground_stats": ("PER",),
        "genres": ("campus", "fantasy", "cyberpunk", "sci_fi", "anomalous", "folklore"),
        "keywords": ("stargazing", "stars", "constellation", "constellations", "night sky", "outdoors", "hiking", "scenic", "horizon", "breeze"),
        "trait_affinities": ("idealistic", "reserved", "gentle", "perceptive", "easygoing"),
        "seed_cue": "Talk about clear night skies, quiet overlooks, or places worth wandering to",
    },
    "alchemy_brewing": {
        "id": "alchemy_brewing",
        "label": "Alchemy & Brewing",
        "activity_keys": ("brewing",),
        "venues": ("alchemy_lab", "infirmary", "shrine"),
        "related_topic": "craft_tech_magic",
        "common_ground_stats": ("INT",),
        "genres": ("fantasy", "anomalous", "folklore"),
        "keywords": ("alchemy", "brewing", "brew", "potion", "potions", "elixir", "elixirs", "tincture", "herbs", "reagent", "apothecary"),
        "trait_affinities": ("scholarly", "methodical", "eccentric", "perfectionist", "guarded"),
        "seed_cue": "Ask about herbal infusions, volatile reagents, or their latest brew",
    },
    "coding_netrunning": {
        "id": "coding_netrunning",
        "label": "Coding & Netrunning",
        "activity_keys": ("hacking",),
        "venues": ("net_den", "lab", "investigation_hub", "residence"),
        "related_topic": "craft_tech_magic",
        "common_ground_stats": ("INT",),
        "genres": ("campus", "cyberpunk", "sci_fi", "anomalous"),
        "keywords": ("coding", "code", "programming", "hacking", "hacker", "netrunning", "netrunner", "terminal", "script", "scripts", "cyberdeck"),
        "trait_affinities": ("strategic", "methodical", "scholarly", "cynical", "reserved", "anxious"),
        "seed_cue": "Talk about clever scripts, stubborn bugs, or late-night terminal diving",
    },
    "research_mysteries": {
        "id": "research_mysteries",
        "label": "Researching Mysteries",
        "activity_keys": ("researching",),
        "venues": ("library", "bureau", "guildhall", "investigation_hub"),
        "related_topic": "mysteries_rumors",
        "common_ground_stats": ("INT", "PER"),
        "genres": ("campus", "fantasy", "cyberpunk", "sci_fi", "anomalous", "folklore"),
        "keywords": ("mystery", "mysteries", "investigating", "investigation", "archives", "clues", "clue", "cold case", "secret", "research"),
        "trait_affinities": ("perceptive", "scholarly", "strategic", "cynical", "diligent"),
        "seed_cue": "Bring up an unsolved riddle, odd archive note, or local mystery to unpack",
    },
    "cafe_hopping": {
        "id": "cafe_hopping",
        "label": "Cafe Hopping",
        "activity_keys": ("coffee_break",),
        "venues": ("cafeteria", "tavern", "market"),
        "related_topic": "food_drink",
        "common_ground_stats": ("CHA",),
        "genres": ("campus", "cyberpunk", "anomalous"),
        "keywords": ("cafe", "cafes", "coffee", "espresso", "latte", "tea shop", "roastery", "boba", "matcha", "coffee break"),
        "trait_affinities": ("easygoing", "outgoing", "warm", "flirtatious", "diplomatic"),
        "seed_cue": "Compare favorite corner cafes, seasonal drinks, or cozy spots to unwind",
    },
    "meditation_shrine": {
        "id": "meditation_shrine",
        "label": "Meditation & Shrine Visits",
        "activity_keys": ("praying", "resting"),
        "venues": ("shrine", "rooftop"),
        "related_topic": "philosophy_duty",
        "common_ground_stats": ("END", "PER"),
        "genres": ("fantasy", "folklore", "campus", "anomalous"),
        "keywords": ("meditation", "meditate", "shrine", "praying", "prayer", "incense", "mindfulness", "quiet", "sanctuary", "reflection"),
        "trait_affinities": ("stoic", "gentle", "honorable", "reserved", "devoted"),
        "seed_cue": "Ask about quiet moments at the shrine or how they keep their mind steady",
    },
    "street_exploration": {
        "id": "street_exploration",
        "label": "Street Exploration",
        "activity_keys": ("patrolling", "hanging_out"),
        "venues": ("market", "street", "nightclub"),
        "related_topic": "local_gossip",
        "common_ground_stats": ("PER", "AGI"),
        "genres": ("campus", "fantasy", "cyberpunk", "sci_fi", "anomalous", "folklore"),
        "keywords": ("exploring", "backstreets", "alleyways", "wandering", "night market", "street food", "hidden spot", "neighborhood", "district"),
        "trait_affinities": ("outgoing", "delinquent", "mischievous", "playful", "perceptive", "easygoing"),
        "seed_cue": "Trade tips on hidden alleys, lively districts, or places only locals know",
    },
}

# Canonical 12 cross-genre conversation topics (Spec §6.2).
CORE_TOPIC_CATALOG: dict[str, dict[str, Any]] = {
    "books_lore": {
        "id": "books_lore",
        "label": "Books, History & Lore",
        "common_ground_stats": ("INT",),
        "keywords": ("book", "books", "novel", "history", "lore", "archive", "chronicle", "library", "story", "legend", "literature"),
        "liked_traits": ("scholarly", "reserved", "methodical", "perceptive"),
        "disliked_traits": ("delinquent",),
        "seed_cue": "Discuss favorite books, historical quirks, or half-forgotten local lore",
    },
    "food_drink": {
        "id": "food_drink",
        "label": "Food, Cooking & Drinks",
        "common_ground_stats": ("END", "CHA"),
        "keywords": ("food", "drink", "drinks", "cooking", "baking", "recipe", "coffee", "tea", "ramen", "dessert", "sweet", "snack", "cafe"),
        "liked_traits": ("warm", "easygoing", "appreciative", "gentle"),
        "disliked_traits": (),
        "seed_cue": "Bond over favorite meals, comfort foods, or hidden spots for a good drink",
    },
    "art_music": {
        "id": "art_music",
        "label": "Art, Music & Performance",
        "common_ground_stats": ("CHA", "PER"),
        "keywords": ("art", "music", "song", "songs", "melody", "painting", "sketch", "gallery", "theater", "concert", "band", "performance"),
        "liked_traits": ("idealistic", "playful", "warm", "eccentric", "flirtatious"),
        "disliked_traits": ("cynical", "blunt"),
        "seed_cue": "Chat about music tastes, creative projects, or memorable performances",
    },
    "sports_training": {
        "id": "sports_training",
        "label": "Sports, Fitness & Sparring",
        "common_ground_stats": ("STR", "AGI"),
        "keywords": ("sport", "sports", "fitness", "training", "sparring", "exercise", "match", "tournament", "track", "gym", "running", "duel"),
        "liked_traits": ("competitive", "proud", "outgoing", "protective", "honorable"),
        "disliked_traits": ("reserved", "anxious", "hesitant"),
        "seed_cue": "Talk about athletics, conditioning drills, or favorite competitive matches",
    },
    "craft_tech_magic": {
        "id": "craft_tech_magic",
        "label": "Crafts, Tech & Arcane Theory",
        "common_ground_stats": ("INT", "END"),
        "keywords": ("craft", "crafts", "crafting", "tech", "technology", "arcane", "magic", "alchemy", "gadget", "engineering", "coding", "tinkering", "gear"),
        "liked_traits": ("methodical", "scholarly", "perfectionist", "diligent", "strategic"),
        "disliked_traits": (),
        "seed_cue": "Geek out over craftsmanship, clever tools, technical systems, or arcane theory",
    },
    "games_hobbies": {
        "id": "games_hobbies",
        "label": "Games, Puzzles & Pastimes",
        "common_ground_stats": ("AGI", "LUK"),
        "keywords": ("game", "games", "puzzle", "puzzles", "chess", "cards", "dice", "arcade", "hobby", "hobbies", "pastime", "trivia"),
        "liked_traits": ("playful", "mischievous", "competitive", "easygoing", "strategic"),
        "disliked_traits": ("stoic", "perfectionist"),
        "seed_cue": "Bring up puzzles, tabletop matches, arcade challenges, or relaxing pastimes",
    },
    "local_gossip": {
        "id": "local_gossip",
        "label": "Local Gossip & Social Buzz",
        "common_ground_stats": ("CHA", "PER"),
        "keywords": ("gossip", "buzz", "drama", "scandal", "heard about", "who is dating", "social scene", "latest talk", "chatter", "rumors about"),
        "liked_traits": ("outgoing", "playful", "mischievous", "flirtatious", "diplomatic"),
        "disliked_traits": ("diligent", "stoic", "blunt", "reserved", "honorable", "anxious"),
        "seed_cue": "Trade harmless chatter about who is doing what around town lately",
    },
    "mysteries_rumors": {
        "id": "mysteries_rumors",
        "label": "Mysteries, Secrets & Strange Rumors",
        "common_ground_stats": ("PER", "INT"),
        "keywords": ("mystery", "mysteries", "secret", "secrets", "rumor", "rumors", "unsolved", "strange", "whisper", "conspiracy", "clue", "riddle"),
        "liked_traits": ("perceptive", "eccentric", "strategic", "cynical", "mischievous"),
        "disliked_traits": ("earnest", "methodical"),
        "seed_cue": "Lean in with an intriguing riddle, odd coincidence, or whispered local rumor",
    },
    "nature_travel": {
        "id": "nature_travel",
        "label": "Nature, Skies & Travel",
        "common_ground_stats": ("PER", "END"),
        "keywords": ("nature", "weather", "sky", "skies", "stars", "travel", "journey", "trip", "coast", "mountain", "forest", "garden", "season", "seasons"),
        "liked_traits": ("easygoing", "gentle", "idealistic", "reserved", "warm"),
        "disliked_traits": (),
        "seed_cue": "Share thoughts on the changing skies, scenic spots, or dream trips away",
    },
    "philosophy_duty": {
        "id": "philosophy_duty",
        "label": "Ambitions, Duty & Ideals",
        "common_ground_stats": ("INT", "CHA"),
        "keywords": ("ambition", "ambitions", "duty", "ideal", "ideals", "purpose", "dream", "dreams", "future", "belief", "philosophy", "responsibility", "vow"),
        "liked_traits": ("diligent", "honorable", "ambitious", "earnest", "idealistic", "devoted", "stoic", "protective"),
        "disliked_traits": ("playful", "mischievous", "delinquent"),
        "seed_cue": "Ask what drives them forward, what duty matters most, or their hopes ahead",
    },
    "romance_relationships": {
        "id": "romance_relationships",
        "label": "Romance, Crushes & Relationships",
        "common_ground_stats": ("CHA",),
        "keywords": ("romance", "crush", "crushes", "dating", "love", "relationship", "relationships", "heart", "confession", "partner", "date"),
        "liked_traits": ("flirtatious", "warm", "devoted", "playful", "earnest"),
        "disliked_traits": ("cynical", "stoic", "guarded", "blunt"),
        "seed_cue": "Steer into lighthearted talk about crushes, chemistry, and what makes a good match",
    },
    "rules_politics": {
        "id": "rules_politics",
        "label": "Rules, Authority & Local Politics",
        "common_ground_stats": ("INT", "CHA"),
        "keywords": ("rules", "rule", "authority", "politics", "council", "policy", "regulation", "order", "law", "laws", "committee", "leadership"),
        "liked_traits": ("commanding", "ambitious", "diplomatic", "strategic", "honorable", "perfectionist"),
        "disliked_traits": ("delinquent", "eccentric", "mischievous", "easygoing"),
        "seed_cue": "Debate how things are run around here, strict rules, or local leadership",
    },
}

# Canonical 3 Veil-aware supernatural/folklore topics (Spec §6.4 / Ruling 2).
GENRE_SUPERNATURAL_TOPICS: dict[str, dict[str, Any]] = {
    "urban_legends_folklore": {
        "id": "urban_legends_folklore",
        "label": "Urban Legends & Folklore",
        "genres": ("anomalous", "folklore"),
        "allowed_tags": (TAG_CIVILIAN, TAG_SPECIAL_AGENT, TAG_FOLKLORE_VILLAGER),
        "common_ground_stats": ("PER", "INT"),
        "privacy_sensitive": False,
        "liked_traits": ("eccentric", "perceptive", "mischievous", "playful"),
        "disliked_traits": ("cynical", "diligent", "methodical"),
        "keywords": (
            "urban legend",
            "urban legends",
            "ghost story",
            "ghost stories",
            "folklore",
            "haunted",
            "haunting",
            "eerie sighting",
            "local myth",
            "superstition",
            "seven wonders",
            "creepypasta",
            "curse tale",
        ),
        "seed_cue": "Trade local ghost stories, eerie campus myths, or harmless urban legends",
    },
    "anomalies_occult": {
        "id": "anomalies_occult",
        "label": "Anomalies & Occult",
        "context_labels": {"fantasy": "Arcane Creatures & Pact Lore"},
        "aliases": ("arcane_creatures",),
        "genres": ("anomalous", "fantasy"),
        "allowed_tags": (TAG_SPECIAL_AGENT,),
        "common_ground_stats": ("INT", "PER"),
        "privacy_sensitive": True,
        "liked_traits": ("perceptive", "strategic", "scholarly", "eccentric", "stoic"),
        "disliked_traits": ("anxious", "hesitant"),
        "keywords": (
            "anomaly",
            "anomalies",
            "occult",
            "containment",
            "incursion",
            "arcane creature",
            "arcane creatures",
            "pact lore",
            "blood pact",
            "eldritch",
            "rift",
            "awakened",
            "exorcism",
            "ward chalk",
            "ritual circle",
        ),
        "seed_cue": "Discuss anomalies, containment, occult pacts, or arcane creatures discreetly",
    },
    "spirit_folklore_creatures": {
        "id": "spirit_folklore_creatures",
        "label": "Spirit Courts & Folklore Creatures",
        "genres": ("folklore", "fantasy", "anomalous"),
        "allowed_tags": (TAG_FOLKLORE_VILLAGER,),
        "common_ground_stats": ("PER", "CHA"),
        "privacy_sensitive": True,
        "liked_traits": ("gentle", "perceptive", "devoted", "honorable", "eccentric"),
        "disliked_traits": ("cynical",),
        "keywords": (
            "spirit court",
            "spirit realm",
            "yokai",
            "kitsune",
            "bunian",
            "mythical beast",
            "mythical beasts",
            "fox spirit",
            "shrine spirit",
            "tengu",
            "oni",
            "omen",
            "omens",
            "fae",
            "faerie",
        ),
        "seed_cue": "Talk about spirit courts, yokai or bunian customs, mythical beasts, and omens",
    },
}

TOPIC_ALIASES: dict[str, str] = {
    "arcane_creatures": "anomalies_occult",
}

WEATHER_GROUPS: tuple[str, ...] = (
    "sunny_clear",
    "breeze_mild",
    "fog_overcast",
    "rain_storms",
    "snow_cold",
)

WEATHER_GROUP_MAP: dict[str, str] = {
    "clear": "sunny_clear",
    "partly_cloudy": "sunny_clear",
    "heatwave": "sunny_clear",
    "breeze": "breeze_mild",
    "fog": "fog_overcast",
    "overcast": "fog_overcast",
    "light_rain": "rain_storms",
    "heavy_rain": "rain_storms",
    "thunderstorm": "rain_storms",
    "light_snow": "snow_cold",
    "heavy_snow": "snow_cold",
    "blizzard": "snow_cold",
}

SEVERE_WEATHER_ARCHETYPES: frozenset[str] = frozenset({
    "heavy_rain",
    "thunderstorm",
    "blizzard",
    "heavy_snow",
    "heatwave",
})

_WEATHER_GROUP_LABELS: dict[str, str] = {
    "sunny_clear": "Sunny & Clear Skies",
    "breeze_mild": "Mild Breezy Days",
    "fog_overcast": "Fog & Overcast Skies",
    "rain_storms": "Rain & Storms",
    "snow_cold": "Snow & Crisp Cold",
}

_SEASON_LABELS: dict[str, str] = {
    "spring": "Spring",
    "summer": "Summer",
    "autumn": "Autumn",
    "winter": "Winter",
}

_WEATHER_OPPOSITES: dict[str, tuple[str, ...]] = {
    "sunny_clear": ("rain_storms", "snow_cold", "fog_overcast"),
    "breeze_mild": ("snow_cold", "rain_storms"),
    "fog_overcast": ("sunny_clear", "snow_cold"),
    "rain_storms": ("sunny_clear", "snow_cold"),
    "snow_cold": ("sunny_clear", "rain_storms"),
}

_ALL_TOPICS: dict[str, dict[str, Any]] = {**CORE_TOPIC_CATALOG, **GENRE_SUPERNATURAL_TOPICS}


def resolve_topic_id(topic_id: str) -> str:
    """Resolve canonical topic ID, mapping Fantasy aliases like `arcane_creatures` -> `anomalies_occult`."""
    key = str(topic_id or "").strip().lower()
    return TOPIC_ALIASES.get(key, key)


def resolve_hobby_genre_family(scenario: str = "fantasy") -> str:
    """Map a scenario key into one of the 6 canonical hobby/topic genre families."""
    sk = str(scenario or "").strip().lower()
    if any(tok in sk for tok in ("anomalous", "urban_anomalies", "bureau", "scp")):
        return "anomalous"
    if "folklore" in sk:
        return "folklore"
    if "cyberpunk" in sk:
        return "cyberpunk"
    if any(tok in sk for tok in ("sci_fi", "space", "post_apoc")):
        return "sci_fi"
    if any(tok in sk for tok in ("high_school", "academy", "campus", "slice_of_life")):
        return "campus"
    return "fantasy"


def map_weather_to_group(archetype: str) -> str:
    """Map any of the 12 `WEATHER_ARCHETYPES` (including `heatwave`) into the 5 canonical weather buckets."""
    key = str(archetype or "").strip().lower()
    return WEATHER_GROUP_MAP.get(key, "")


def is_severe_weather(archetype: str) -> bool:
    """Return True for severe storm, blizzard, heavy snow, or heatwave archetypes."""
    return str(archetype or "").strip().lower() in SEVERE_WEATHER_ARCHETYPES


def get_hobby_display_label(hobby_id: str) -> str:
    """Return the canonical English display label for a hobby ID."""
    key = str(hobby_id or "").strip().lower()
    spec = HOBBY_CATALOG.get(key)
    if spec:
        return str(spec["label"])
    return key.replace("_", " ").title() if key else ""


def get_topic_display_label(topic_id: str, *, scenario: str = "fantasy") -> str:
    """Return the contextual display label for a topic ID (`anomalies_occult` adapts in Fantasy)."""
    canon = resolve_topic_id(topic_id)
    spec = _ALL_TOPICS.get(canon)
    if not spec:
        return canon.replace("_", " ").title() if canon else ""
    genre = resolve_hobby_genre_family(scenario)
    ctx_labels = spec.get("context_labels")
    if isinstance(ctx_labels, Mapping) and genre in ctx_labels:
        return str(ctx_labels[genre])
    return str(spec["label"])


def get_weather_group_display_label(group_id: str) -> str:
    """Return the canonical display label for a weather group ID."""
    key = str(group_id or "").strip().lower()
    return _WEATHER_GROUP_LABELS.get(key, key.replace("_", " ").title() if key else "")


def get_season_display_label(season_id: str) -> str:
    """Return the canonical display label for a season ID."""
    key = str(season_id or "").strip().lower()
    return _SEASON_LABELS.get(key, key.replace("_", " ").title() if key else "")


def get_eligible_hobbies(scenario: str = "fantasy") -> list[str]:
    """Return hobby IDs allowed for the scenario's genre family."""
    genre = resolve_hobby_genre_family(scenario)
    return [hid for hid, spec in HOBBY_CATALOG.items() if genre in spec["genres"]]


def get_eligible_topics(scenario: str = "fantasy", *, anomalous_tag: str = "") -> list[str]:
    """Return core + genre/Veil-gated supernatural topic IDs eligible for an NPC."""
    genre = resolve_hobby_genre_family(scenario)
    tag = str(anomalous_tag or "").strip().lower()
    out = list(CORE_TOPIC_CATALOG.keys())
    for tid, spec in GENRE_SUPERNATURAL_TOPICS.items():
        if genre not in spec["genres"]:
            continue
        if genre == "anomalous" or (genre == "folklore" and tid == "spirit_folklore_creatures"):
            allowed = spec.get("allowed_tags") or ()
            if tag not in allowed:
                continue
        out.append(tid)
    return out


def _extract_basic_info(entity: Mapping[str, Any]) -> dict[str, Any]:
    raw_b = entity.get("basic_info")
    if isinstance(raw_b, Mapping):
        return dict(raw_b)
    if isinstance(raw_b, str) and raw_b.strip().startswith("{"):
        try:
            parsed = json.loads(raw_b)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, TypeError):
            return {}
    return {}


def _extract_trait_ids(entity: Mapping[str, Any], basic: Mapping[str, Any]) -> list[str]:
    raw_traits = entity.get("unlocked_traits") or entity.get("traits") or basic.get("traits") or ()
    if isinstance(raw_traits, str):
        raw_iter: Sequence[Any] = [p.strip() for p in raw_traits.split(",") if p.strip()]
    elif isinstance(raw_traits, Sequence):
        raw_iter = raw_traits
    else:
        raw_iter = ()
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_iter:
        if isinstance(item, Mapping):
            raw_s = str(item.get("id") or item.get("name") or item.get("label") or "")
        else:
            raw_s = str(item or "")
        tid = raw_s.strip().lower().replace(" ", "_")
        if tid and tid not in seen:
            seen.add(tid)
            out.append(tid)
    return out


def extract_persisted_hobbies(npc_or_contact: Mapping[str, Any]) -> list[str]:
    """Extract valid canonical hobby IDs explicitly persisted on an NPC/contact dict."""
    if not isinstance(npc_or_contact, Mapping):
        return []
    basic = _extract_basic_info(npc_or_contact)
    raw = basic.get("hobbies") if basic.get("hobbies") is not None else npc_or_contact.get("hobbies")
    if isinstance(raw, str):
        parts: Sequence[Any] = [p.strip() for p in raw.split(",") if p.strip()]
    elif isinstance(raw, Sequence):
        parts = raw
    else:
        parts = ()
    out: list[str] = []
    seen: set[str] = set()
    for item in parts:
        clean = str(item or "").strip().lower().replace(" ", "_")
        if clean in HOBBY_CATALOG and clean not in seen:
            seen.add(clean)
            out.append(clean)
        if len(out) >= 2:
            break
    return out


def _weighted_pick_unique(
    rng: random.Random,
    candidates: Sequence[str],
    weights: Mapping[str, float],
    count: int,
) -> list[str]:
    pool = list(candidates)
    chosen: list[str] = []
    while pool and len(chosen) < count:
        w_list = [max(0.05, float(weights.get(cid, 1.0))) for cid in pool]
        picked = rng.choices(pool, weights=w_list, k=1)[0]
        chosen.append(picked)
        pool.remove(picked)
    return chosen


def _filter_eligible_festivals(
    year_festivals: Sequence[Mapping[str, Any]],
    *,
    anomalous_tag: str,
) -> list[dict[str, Any]]:
    is_folklore = anomalous_tag == TAG_FOLKLORE_VILLAGER
    eligible: list[dict[str, Any]] = []
    for ev in year_festivals:
        if not isinstance(ev, Mapping):
            continue
        eid = str(ev.get("id") or "").strip()
        title = str(ev.get("title") or "").strip()
        if not eid or not title:
            continue
        is_masked = bool(ev.get("is_masked_omen")) or title.startswith("???")
        if is_masked:
            continue
        occ_vis = str(ev.get("occult_visibility") or "").strip().lower()
        kind = str(ev.get("kind") or "").strip().lower()
        is_occult = bool(ev.get("is_occult")) or kind == "occult"
        reveal_vk = str(ev.get("reveal_village_key") or "").strip().lower()
        is_spirit_hidden = (
            occ_vis == "secret_enclave"
            or reveal_vk in ("spirit_realm", "kitsune", "bunian", "ghoul")
            or ("spirit" in eid.lower() and is_occult)
        )
        if not is_folklore and (is_spirit_hidden or is_occult):
            continue
        eligible.append(dict(ev))
    return eligible


def _build_seasonal_weights(
    trait_set: set[str],
    hobbies: Sequence[str],
    *,
    race_family: str = "human_standard",
    gender_bucket: str = "neutral",
) -> tuple[dict[str, float], dict[str, float]]:
    season_w: dict[str, float] = {s: 1.0 for s in SEASONS}
    weather_w: dict[str, float] = {wg: 1.0 for wg in WEATHER_GROUPS}

    cozy_traits = {"reserved", "stoic", "scholarly", "methodical", "anxious", "hesitant"}
    active_traits = {"outgoing", "playful", "competitive", "flirtatious", "delinquent"}
    warm_traits = {"warm", "easygoing", "gentle", "diplomatic", "earnest"}

    if trait_set & cozy_traits:
        season_w["autumn"] += 1.6
        season_w["winter"] += 1.1
        weather_w["rain_storms"] += 1.6
        weather_w["fog_overcast"] += 1.3
    if trait_set & active_traits:
        season_w["summer"] += 1.6
        season_w["spring"] += 1.1
        weather_w["sunny_clear"] += 1.7
        weather_w["breeze_mild"] += 1.2
    if trait_set & warm_traits:
        season_w["spring"] += 1.4
        season_w["autumn"] += 1.2
        weather_w["breeze_mild"] += 1.5
        weather_w["sunny_clear"] += 0.9

    if race_family == "stout_strong":
        season_w["winter"] += 1.2
        season_w["autumn"] += 0.8
        weather_w["snow_cold"] += 1.4
        weather_w["rain_storms"] += 0.6
    elif race_family == "feline_vulpine":
        season_w["spring"] += 1.0
        season_w["autumn"] += 0.9
        weather_w["sunny_clear"] += 1.2
        weather_w["breeze_mild"] += 0.9
    elif race_family == "elven_celestial":
        season_w["spring"] += 1.1
        season_w["autumn"] += 1.1
        weather_w["breeze_mild"] += 1.2
        weather_w["fog_overcast"] += 0.8
    elif race_family == "aquatic_avian":
        season_w["summer"] += 1.0
        season_w["spring"] += 0.7
        weather_w["rain_storms"] += 1.3
        weather_w["breeze_mild"] += 0.8
    elif race_family == "small_folk":
        season_w["spring"] += 1.2
        season_w["summer"] += 0.9
        weather_w["sunny_clear"] += 1.0
        weather_w["breeze_mild"] += 1.1

    if gender_bucket == "female":
        season_w["spring"] += 0.35
        weather_w["breeze_mild"] += 0.35
    elif gender_bucket == "male":
        season_w["winter"] += 0.35
        weather_w["snow_cold"] += 0.35

    for hid in hobbies:
        if hid in ("reading", "research_mysteries", "meditation_shrine", "alchemy_brewing"):
            season_w["autumn"] += 1.5
            weather_w["rain_storms"] += 1.5
            weather_w["fog_overcast"] += 1.0
        elif hid in ("athletics_sparring", "stargazing_outdoors", "street_exploration"):
            season_w["summer"] += 1.3
            season_w["spring"] += 1.0
            weather_w["sunny_clear"] += 1.5
            weather_w["breeze_mild"] += 1.0
        elif hid in ("cooking_baking", "cafe_hopping"):
            season_w["autumn"] += 1.2
            season_w["winter"] += 0.8
            weather_w["breeze_mild"] += 1.0
            weather_w["rain_storms"] += 1.1
        elif hid in ("tinkering_crafts", "coding_netrunning", "gaming_arcades"):
            season_w["winter"] += 1.2
            weather_w["rain_storms"] += 1.2
            weather_w["fog_overcast"] += 0.9
    return season_w, weather_w


def derive_npc_hobbies_and_topics(
    npc_or_contact: Mapping[str, Any],
    *,
    scenario: str = "fantasy",
    anomalous_tag: str = "",
    year_festivals: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Deterministically derive an NPC's hobbies, asymmetric 1-2 topics/seasons/weather tastes, and favorite festival."""
    from .core import (
        _normalize_gender_bucket,
        classify_race_preference_family,
        compute_trait_pickiness_bias,
        roll_asymmetric_like_dislike_counts,
    )

    ent = npc_or_contact if isinstance(npc_or_contact, Mapping) else {}
    basic = _extract_basic_info(ent)
    genre = resolve_hobby_genre_family(scenario)

    if anomalous_tag:
        eff_tag = str(anomalous_tag).strip().lower()
    else:
        eff_tag = classify_anomalous_npc_tag(
            dict(ent),
            session_id=0,
            scen_key=scenario,
            read_only=True,
        )

    ident = str(
        ent.get("npc_id")
        or ent.get("person_key")
        or ent.get("canon_npc_key")
        or ent.get("name")
        or basic.get("name")
        or "npc"
    ).strip().lower()
    role = str(ent.get("role") or ent.get("occupation") or basic.get("role") or basic.get("occupation") or "").strip().lower()
    _app_ht = ent.get("appearance") if isinstance(ent.get("appearance"), Mapping) else {}
    race = str(ent.get("race") or basic.get("race") or _app_ht.get("race") or "").strip()
    gender = str(ent.get("gender") or basic.get("gender") or _app_ht.get("gender") or "").strip()
    race_family = classify_race_preference_family(race)
    gender_bucket = _normalize_gender_bucket(gender)
    trait_ids = _extract_trait_ids(ent, basic)
    trait_set = set(trait_ids)
    picky_bias = compute_trait_pickiness_bias(trait_ids)

    seed_hex = hashlib.md5(
        f"social_ht:{ident}:{role}:{genre}".encode("utf-8", errors="ignore")
    ).hexdigest()
    rng = random.Random(int(seed_hex[:16], 16))

    # 1. Hobbies (respect persisted basic_info["hobbies"] when present)
    persisted_hobbies = extract_persisted_hobbies(ent)
    if persisted_hobbies:
        hobbies = persisted_hobbies
    else:
        eligible_hobbies = get_eligible_hobbies(scenario)
        hobby_w: dict[str, float] = {}
        for hid in eligible_hobbies:
            affs = set(HOBBY_CATALOG[hid].get("trait_affinities") or ())
            hobby_w[hid] = 1.0 + 2.0 * len(trait_set & affs)
        hobby_count = 2 if rng.random() < 0.65 else 1
        hobbies = _weighted_pick_unique(rng, eligible_hobbies, hobby_w, hobby_count)

    # 2. Liked & Disliked Topics (asymmetric 1-2 total across like + dislike, never overlapping)
    eligible_topics = get_eligible_topics(scenario, anomalous_tag=eff_tag)
    eligible_topic_set = set(eligible_topics)

    liked_w: dict[str, float] = {}
    disliked_w: dict[str, float] = {}
    for tid in eligible_topics:
        spec = _ALL_TOPICS[tid]
        lt = set(spec.get("liked_traits") or ())
        dt = set(spec.get("disliked_traits") or ())
        lw = 1.0 + 2.2 * len(trait_set & lt)
        dw = 1.0 + 2.6 * len(trait_set & dt)
        if race_family == "stout_strong" and tid in ("sports_training", "craft_tech_magic"):
            lw += 1.2
        elif race_family == "elven_celestial" and tid in ("art_music", "nature_travel", "books_lore"):
            lw += 1.2
        elif race_family == "feline_vulpine" and tid in ("mysteries_rumors", "local_gossip", "food_drink"):
            lw += 1.0
        elif race_family == "small_folk" and tid in ("food_drink", "games_hobbies", "nature_travel"):
            lw += 1.1
        elif race_family == "aquatic_avian" and tid in ("nature_travel", "food_drink", "mysteries_rumors"):
            lw += 1.0

        if gender_bucket == "female" and tid in ("romance_relationships", "art_music", "food_drink"):
            lw += 0.45
        elif gender_bucket == "male" and tid in ("sports_training", "craft_tech_magic", "games_hobbies"):
            lw += 0.45

        if tid in GENRE_SUPERNATURAL_TOPICS:
            if tid == "urban_legends_folklore" and eff_tag == TAG_CIVILIAN:
                lw += 1.4 if (trait_set & lt) else 0.3
                dw += 1.2 if (trait_set & dt) else 0.0
            elif tid == "anomalies_occult" and eff_tag == TAG_SPECIAL_AGENT:
                lw += 2.2
            elif tid == "spirit_folklore_creatures" and eff_tag == TAG_FOLKLORE_VILLAGER:
                lw += 2.5
        liked_w[tid] = lw
        disliked_w[tid] = dw

    n_liked_topics, n_disliked_topics = roll_asymmetric_like_dislike_counts(
        rng, max_total=2, picky_bias=picky_bias
    )
    liked_topics: list[str] = []
    if n_liked_topics > 0 and hobbies:
        primary_topic = resolve_topic_id(str(HOBBY_CATALOG[hobbies[0]].get("related_topic") or ""))
        if primary_topic in eligible_topic_set:
            liked_topics.append(primary_topic)
    if len(liked_topics) < n_liked_topics:
        rem_for_like = [t for t in eligible_topics if t not in liked_topics]
        liked_topics.extend(_weighted_pick_unique(rng, rem_for_like, liked_w, n_liked_topics - len(liked_topics)))

    liked_set = set(liked_topics)
    rem_for_dislike = [t for t in eligible_topics if t not in liked_set]
    disliked_topics = _weighted_pick_unique(rng, rem_for_dislike, disliked_w, n_disliked_topics)

    # 3. Seasonal & Weather Tastes (asymmetric 1-2 total each, strictly disjoint)
    season_w, weather_w = _build_seasonal_weights(
        trait_set,
        hobbies,
        race_family=race_family,
        gender_bucket=gender_bucket,
    )
    n_liked_seasons, n_disliked_seasons = roll_asymmetric_like_dislike_counts(
        rng, max_total=2, picky_bias=picky_bias
    )
    liked_seasons = _weighted_pick_unique(rng, list(SEASONS), season_w, n_liked_seasons)
    rem_seasons = [s for s in SEASONS if s not in liked_seasons]
    dislike_season_w = {s: max(0.5, 3.0 - season_w.get(s, 1.0)) for s in rem_seasons}
    disliked_seasons = _weighted_pick_unique(rng, rem_seasons, dislike_season_w, n_disliked_seasons)

    n_liked_weathers, n_disliked_weathers = roll_asymmetric_like_dislike_counts(
        rng, max_total=2, picky_bias=picky_bias
    )
    liked_weathers = _weighted_pick_unique(rng, list(WEATHER_GROUPS), weather_w, n_liked_weathers)
    rem_weather = [wg for wg in WEATHER_GROUPS if wg not in liked_weathers]
    opposites: set[str] = set()
    for lw_id in liked_weathers:
        opposites.update(_WEATHER_OPPOSITES.get(lw_id, ()))
    dislike_weather_w = {
        wg: max(0.5, (2.2 if wg in opposites else 1.0) + max(0.0, 2.0 - weather_w.get(wg, 1.0)))
        for wg in rem_weather
    }
    disliked_weathers = _weighted_pick_unique(rng, rem_weather, dislike_weather_w, n_disliked_weathers)

    # 4. Favorite Festival (excluding masked omens & hidden spirit festivals unless folklore_villager)
    if year_festivals is None:
        try:
            plan = resolve_year_festivals(1, DEFAULT_SEASON_LENGTH, scenario)
            raw_festivals: Sequence[Mapping[str, Any]] = plan.get("all_events_list") or ()
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            raw_festivals = ()
    else:
        raw_festivals = year_festivals

    eligible_fests = _filter_eligible_festivals(raw_festivals, anomalous_tag=eff_tag)
    landmark_fests = [f for f in eligible_fests if str(f.get("kind") or "").lower() == "landmark"]
    fest_pool = landmark_fests if landmark_fests else eligible_fests
    fav_fest_id = ""
    fav_fest_title = ""
    if fest_pool:
        liked_season_set = set(liked_seasons)
        fest_w = {
            str(f["id"]): (2.2 if str(f.get("season") or "").lower() in liked_season_set else 1.0)
            for f in fest_pool
        }
        fest_by_id = {str(f["id"]): f for f in fest_pool}
        picked_fid = _weighted_pick_unique(rng, list(fest_by_id.keys()), fest_w, 1)[0]
        fav_fest_id = picked_fid
        fav_fest_title = str(fest_by_id[picked_fid].get("title") or picked_fid)

    return {
        "hobbies": hobbies,
        "liked_topics": liked_topics,
        "disliked_topics": disliked_topics,
        "liked_seasons": liked_seasons,
        "disliked_seasons": disliked_seasons,
        "liked_weathers": liked_weathers,
        "disliked_weathers": disliked_weathers,
        "liked_season": liked_seasons[0] if liked_seasons else "",
        "disliked_season": disliked_seasons[0] if disliked_seasons else "",
        "liked_weather": liked_weathers[0] if liked_weathers else "",
        "disliked_weather": disliked_weathers[0] if disliked_weathers else "",
        "favorite_festival": fav_fest_id,
        "favorite_festival_title": fav_fest_title,
    }


def match_hobbies_and_topics_in_text(text: str, *, scenario: str = "fantasy") -> dict[str, list[str]]:
    """Match hobbies and topics in player/narrative text using strict word boundaries."""
    from game_engine.text.matching import matches_keyword_boundary

    raw = str(text or "").strip()
    if not raw:
        return {"hobbies": [], "topics": []}

    genre = resolve_hobby_genre_family(scenario)
    matched_hobbies: list[str] = []
    for hid, spec in HOBBY_CATALOG.items():
        if genre not in spec["genres"]:
            continue
        if matches_keyword_boundary(raw, spec["keywords"], allow_negated=True):
            matched_hobbies.append(hid)

    matched_topics: list[str] = []
    for tid, spec in CORE_TOPIC_CATALOG.items():
        if matches_keyword_boundary(raw, spec["keywords"], allow_negated=True):
            matched_topics.append(tid)
    for tid, spec in GENRE_SUPERNATURAL_TOPICS.items():
        if genre not in spec["genres"]:
            continue
        if matches_keyword_boundary(raw, spec["keywords"], allow_negated=True):
            canon = resolve_topic_id(tid)
            if canon not in matched_topics:
                matched_topics.append(canon)

    return {"hobbies": matched_hobbies, "topics": matched_topics}


__all__ = [
    "CORE_TOPIC_CATALOG",
    "GENRE_SUPERNATURAL_TOPICS",
    "HOBBY_CATALOG",
    "SEVERE_WEATHER_ARCHETYPES",
    "TOPIC_ALIASES",
    "WEATHER_ARCHETYPES",
    "WEATHER_GROUPS",
    "WEATHER_GROUP_MAP",
    "derive_npc_hobbies_and_topics",
    "extract_persisted_hobbies",
    "get_eligible_hobbies",
    "get_eligible_topics",
    "get_hobby_display_label",
    "get_season_display_label",
    "get_topic_display_label",
    "get_weather_group_display_label",
    "is_severe_weather",
    "map_weather_to_group",
    "match_hobbies_and_topics_in_text",
    "resolve_hobby_genre_family",
    "resolve_topic_id",
]
