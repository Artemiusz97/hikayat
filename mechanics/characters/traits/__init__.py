"""Innate and acquired character trait definitions and deterministic DC/effect modifiers.

Belongs here: trait catalogs (`data.py`) and trait evaluation primitives (`core.py`). Does not belong here: temporary combat status effects (`mechanics/combat/status_effects.py`) or UI formatting (`api/`).
"""
from .data import *
from .core import *
from .data import (
    SOCIAL_TEMPERAMENT_TRAITS as SOCIAL_TEMPERAMENT_TRAITS,
    DRIVE_QUIRK_TRAITS as DRIVE_QUIRK_TRAITS,
    DEPRIORITIZED_ROLL_TRAITS as DEPRIORITIZED_ROLL_TRAITS,
)
from .hobbies_topics import (
    CORE_TOPIC_CATALOG as CORE_TOPIC_CATALOG,
    GENRE_SUPERNATURAL_TOPICS as GENRE_SUPERNATURAL_TOPICS,
    HOBBY_CATALOG as HOBBY_CATALOG,
    SEVERE_WEATHER_ARCHETYPES as SEVERE_WEATHER_ARCHETYPES,
    TOPIC_ALIASES as TOPIC_ALIASES,
    WEATHER_GROUPS as WEATHER_GROUPS,
    WEATHER_GROUP_MAP as WEATHER_GROUP_MAP,
    derive_npc_hobbies_and_topics as derive_npc_hobbies_and_topics,
    extract_persisted_hobbies as extract_persisted_hobbies,
    get_eligible_hobbies as get_eligible_hobbies,
    get_eligible_topics as get_eligible_topics,
    get_hobby_display_label as get_hobby_display_label,
    get_season_display_label as get_season_display_label,
    get_topic_display_label as get_topic_display_label,
    get_weather_group_display_label as get_weather_group_display_label,
    is_severe_weather as is_severe_weather,
    map_weather_to_group as map_weather_to_group,
    match_hobbies_and_topics_in_text as match_hobbies_and_topics_in_text,
    resolve_hobby_genre_family as resolve_hobby_genre_family,
    resolve_topic_id as resolve_topic_id,
)
