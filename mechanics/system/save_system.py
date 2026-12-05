"""Layer-2 save slot validation helper for campaign checkpoints.

Belongs here: pure save slot name sanitization/validation (`validate_slot_name`). Does not belong here: Discord embeds/views (`cogs/adventure/views/saves.py`) or SQLite persistence (`db/sessions/saves.py`).
"""
from __future__ import annotations

import re


def validate_slot_name(slot_name: str) -> str:
    """Validates and sanitizes a save slot name."""
    cleaned = (slot_name or "").strip()
    if not cleaned:
        raise ValueError("Save slot name cannot be empty.")
    if len(cleaned) > 32:
        raise ValueError("Save slot name cannot exceed 32 characters.")
    if not re.match(r"^[\w\s\-]+$", cleaned, re.UNICODE):
        raise ValueError("Save slot name contains invalid characters. Use letters, numbers, spaces, hyphens, or underscores.")
    return cleaned
