"""Thin compatibility re-export shim forwarding legacy generator imports to ``synthesizer.py``."""
from __future__ import annotations

from .synthesizer import (
    classify_and_enrich_ad_hoc_item,
    generate_drink_name,
    generate_food_name,
    generate_potion_name,
    generate_procedural_drink,
    generate_procedural_food,
    generate_procedural_potion,
    generate_random_consumable,
    synthesize_consumable,
)

__all__ = [
    "synthesize_consumable",
    "generate_random_consumable",
    "generate_potion_name",
    "generate_food_name",
    "generate_drink_name",
    "generate_procedural_potion",
    "generate_procedural_food",
    "generate_procedural_drink",
    "classify_and_enrich_ad_hoc_item",
]
