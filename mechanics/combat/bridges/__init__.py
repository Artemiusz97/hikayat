from __future__ import annotations

"""Modular Milestone 4 Living World Combat Bridge plugins (Packs A, B, and C)."""

from .social_bridge import (
    AFFINITY_DEVOTED_THRESHOLD,
    AFFINITY_TRUSTED_THRESHOLD,
    CAMARADERIE_ELITE_BOSS_DELTA,
    CAMARADERIE_STANDARD_DELTA,
    GUARDIAN_INTERCEPT_DAMAGE_MULT,
    MORALE_PARLEY_HP_THRESHOLD,
    SYNERGY_FOLLOWUP_DAMAGE_MULT,
    TRAIT_AI_GROUPS,
    compute_morale_parley_bonus,
    handle_social_combat_ended,
    register_social_bridge,
    resolve_companion_affinity,
    resolve_companion_trait_ai_profile,
    social_context_provider,
)


def register_all_combat_bridges() -> None:
    """Idempotently register all available combat bridge plugin packs."""
    register_social_bridge()


register_all_combat_bridges()

__all__ = [
    "AFFINITY_DEVOTED_THRESHOLD",
    "AFFINITY_TRUSTED_THRESHOLD",
    "CAMARADERIE_ELITE_BOSS_DELTA",
    "CAMARADERIE_STANDARD_DELTA",
    "GUARDIAN_INTERCEPT_DAMAGE_MULT",
    "MORALE_PARLEY_HP_THRESHOLD",
    "SYNERGY_FOLLOWUP_DAMAGE_MULT",
    "TRAIT_AI_GROUPS",
    "compute_morale_parley_bonus",
    "handle_social_combat_ended",
    "register_all_combat_bridges",
    "register_social_bridge",
    "resolve_companion_affinity",
    "resolve_companion_trait_ai_profile",
    "social_context_provider",
]
