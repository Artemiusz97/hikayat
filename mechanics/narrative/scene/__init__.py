"""Action intent classification, internal scene event bus, examination, and dossier compilation.

Belongs here: NLU intent parsing, scene event dispatchers, zero-turn examine builders, and fallback choice generators. Does not belong here: LLM transport calls (`llm_client/`) or choice post-cleaning (`game_engine/choices_cleaner/`).
"""

from __future__ import annotations

from .beat_director import BeatTier, TurnBeatProfile, classify_turn_beat

__all__ = [
    "BeatTier",
    "TurnBeatProfile",
    "classify_turn_beat",
]
