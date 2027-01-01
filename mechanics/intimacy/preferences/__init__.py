"""Unified ID-based intimate preferences catalog, trait weights, salted generator, and runtime matcher.

Belongs here: canonical 78-item preference catalog, 33-trait weighting, deterministic generation, and structured-first matching.
Does not belong here: SQLite persistence (`db/`), FastAPI routes (`api/`), or UI formatting (`mechanics/intimacy/formatting.py`).
"""
from __future__ import annotations

from .catalog import (
    INTIMATE_PREFERENCE_CATALOG,
    LEGACY_PREFERENCE_ALIAS_MAP,
    PREFERENCE_DOMAINS,
    PreferenceSpec,
    derive_legacy_act_preference_registry,
    derive_legacy_conflict_maps,
    derive_legacy_desire_and_kink_registry,
    derive_legacy_turn_off_items,
    derive_legacy_turn_off_registry,
    get_preference_label,
    get_preference_spec,
    resolve_preference_id,
)
from .weights import (
    DEMEANOR_PREF_TAG_WEIGHTS,
    DYNAMIC_PREF_TAG_WEIGHTS,
    OPENNESS_PREF_TAG_WEIGHTS,
    PREFERENCE_TAGS,
    RACE_PREF_ID_BONUSES,
    TRAIT_PREF_TAG_WEIGHTS,
    compute_preference_tag_weights,
    score_preference_candidates,
)
from .generator import (
    heal_unified_preferences,
    normalize_intimate_preferences,
    project_preferences_to_legacy_fields,
    roll_unified_intimate_preferences,
    salted_pref_hash,
)
from .matcher import (
    evaluate_turn_preferences,
    ids_to_names,
)

__all__ = [
    "INTIMATE_PREFERENCE_CATALOG",
    "LEGACY_PREFERENCE_ALIAS_MAP",
    "PREFERENCE_DOMAINS",
    "PreferenceSpec",
    "derive_legacy_act_preference_registry",
    "derive_legacy_conflict_maps",
    "derive_legacy_desire_and_kink_registry",
    "derive_legacy_turn_off_items",
    "derive_legacy_turn_off_registry",
    "get_preference_label",
    "get_preference_spec",
    "resolve_preference_id",
    "DEMEANOR_PREF_TAG_WEIGHTS",
    "DYNAMIC_PREF_TAG_WEIGHTS",
    "OPENNESS_PREF_TAG_WEIGHTS",
    "PREFERENCE_TAGS",
    "RACE_PREF_ID_BONUSES",
    "TRAIT_PREF_TAG_WEIGHTS",
    "compute_preference_tag_weights",
    "score_preference_candidates",
    "heal_unified_preferences",
    "normalize_intimate_preferences",
    "project_preferences_to_legacy_fields",
    "roll_unified_intimate_preferences",
    "salted_pref_hash",
    "evaluate_turn_preferences",
    "ids_to_names",
]
