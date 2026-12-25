"""Deterministic Living Starting Hooks composer package (Layer 2)."""
from __future__ import annotations

from mechanics.narrative.hooks.schema import (
    HOOK_BADGE_KEYS,
    SPOILER_HOOK_KEYS,
    HookCastBinding,
    HookPropResult,
    HookTacticalResult,
    HydratedOpeningHook,
    extract_hook_feature_badges,
    normalize_hook_blueprint,
)

__all__ = [
    "HOOK_BADGE_KEYS",
    "SPOILER_HOOK_KEYS",
    "HookCastBinding",
    "HookPropResult",
    "HookTacticalResult",
    "HydratedOpeningHook",
    "extract_hook_feature_badges",
    "normalize_hook_blueprint",
]
