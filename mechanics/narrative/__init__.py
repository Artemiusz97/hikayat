"""Structured narrative mechanics namespace covering quest engines and scene/intent helpers.

Belongs here: `quests/` and `scene/` simulation subpackages. Does not belong here: loose root modules, LLM prompt assembly (`game_engine/prompts/`), or delivery adapters (`api/`).
"""

from __future__ import annotations

from .scene import BeatTier, TurnBeatProfile, classify_turn_beat

__all__ = [
    "BeatTier",
    "TurnBeatProfile",
    "classify_turn_beat",
]
