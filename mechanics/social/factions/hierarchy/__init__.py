"""Universal social hierarchy templates, deference protocols, and rank display formatting.

Belongs here: rank catalogs, deference evaluators, and hierarchy card formatters. Does not belong here: faction HQ mutations or API/Discord handlers (`api/`, `cogs/`).
"""
from __future__ import annotations
from .catalog import (
    FACTION_TEMPLATE_HIERARCHY_MAP,
    FORMAL_DECK_TEMPLATES,
    FORMAL_SPOKEN_PRONOUN_RULES,
    HIERARCHY_DOMAINS,
    HONORIFIC_TABLE,
    PROTOCOL_MODES,
    SUPPORTED_HIERARCHY_LANGUAGES,
    DeferenceProtocol,
    SocialStanding,
)
from .resolver import (
    classify_player_etiquette_intent,
    clear_npc_etiquette_strikes,
    is_location_inner_enclave,
    prune_stale_etiquette_strikes,
    protocol_npc_name,
    select_protocol_for_partner,
    resolve_deference_protocol,
    resolve_room_hierarchy,
    resolve_social_standing,
)
from .formatting import (
    audit_and_guard_hierarchy_quotes,
    build_actor_speech_register_line,
    build_dialogue_hierarchy_directive,
    build_dm_hierarchy_directive,
    build_formal_dm_fallback_reply,
    build_formal_player_dm_fallback,
    build_formal_exit_label,
    build_gossip_hierarchy_directive,
    build_room_hierarchy_block,
)

__all__ = [
    "DeferenceProtocol",
    "SocialStanding",
    "SUPPORTED_HIERARCHY_LANGUAGES",
    "HIERARCHY_DOMAINS",
    "PROTOCOL_MODES",
    "FACTION_TEMPLATE_HIERARCHY_MAP",
    "FORMAL_DECK_TEMPLATES",
    "FORMAL_SPOKEN_PRONOUN_RULES",
    "HONORIFIC_TABLE",
    "is_location_inner_enclave",
    "resolve_social_standing",
    "resolve_deference_protocol",
    "resolve_room_hierarchy",
    "classify_player_etiquette_intent",
    "prune_stale_etiquette_strikes",
    "clear_npc_etiquette_strikes",
    "protocol_npc_name",
    "select_protocol_for_partner",
    "build_room_hierarchy_block",
    "build_actor_speech_register_line",
    "build_dialogue_hierarchy_directive",
    "build_formal_exit_label",
    "build_dm_hierarchy_directive",
    "build_formal_dm_fallback_reply",
    "build_formal_player_dm_fallback",
    "build_gossip_hierarchy_directive",
    "audit_and_guard_hierarchy_quotes",
]
