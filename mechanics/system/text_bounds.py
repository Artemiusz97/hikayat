"""Canonical text length bounds, roster/party limits, and word-boundary truncation."""
from __future__ import annotations

from typing import Final

# Choice & display bounds
MAX_CHOICE_LABEL_LEN: Final[int] = 320
DISPLAY_TITLE_MAX_LEN: Final[int] = 120
DISPLAY_DESC_MAX_LEN: Final[int] = 400

# Input bounds constants
HERO_NAME_MAX: Final[int] = 60
CUSTOM_GENDER_MAX: Final[int] = 50
CUSTOM_RACE_MAX: Final[int] = 60
WEAPON_DESC_MAX: Final[int] = 500
CLASS_DESC_MAX: Final[int] = 2000
RACE_DESC_MAX: Final[int] = 2000
PLAYER_ACTION_MAX: Final[int] = 1000
PLAYER_DM_MAX: Final[int] = 1000
PARTY_CHAT_MAX: Final[int] = 500

# Roster/party constants
MAX_CHARACTERS_PER_USER: Final[int] = 6
MAX_ACTIVE_SESSION_SLOTS: Final[int] = 6
MAX_PARTY_SIZE: Final[int] = 4
MAX_TEMP_COMPANIONS: Final[int] = 3

# Calendar personal pins bounds
CALENDAR_PIN_TEXT_MAX: Final[int] = 80
CALENDAR_MAX_PINS_PER_USER: Final[int] = 30


def truncate_on_word_boundary(text: str, max_len: int) -> str:
    """Truncate text on a word boundary with an ellipsis, never chopping mid-word."""
    raw = "" if text is None else str(text).strip()
    if max_len <= 0 or not raw:
        return ""
    if len(raw) <= max_len:
        return raw
    if max_len == 1:
        return "…"

    budget = max_len - 1
    if raw[budget].isspace():
        clipped = raw[:budget].rstrip()
    else:
        prefix = raw[:budget]
        last_space = -1
        for idx in range(len(prefix) - 1, -1, -1):
            if prefix[idx].isspace():
                last_space = idx
                break
        if last_space >= max(1, int(budget * 0.4)):
            clipped = prefix[:last_space].rstrip()
        else:
            clipped = prefix.rstrip()

    trimmed = clipped.rstrip(" ,;:-—–")
    if not trimmed:
        trimmed = clipped
    return f"{trimmed}…"


truncate_display_text = truncate_on_word_boundary

__all__ = [
    "CALENDAR_MAX_PINS_PER_USER",
    "CALENDAR_PIN_TEXT_MAX",
    "CLASS_DESC_MAX",
    "CUSTOM_GENDER_MAX",
    "CUSTOM_RACE_MAX",
    "DISPLAY_DESC_MAX_LEN",
    "DISPLAY_TITLE_MAX_LEN",
    "HERO_NAME_MAX",
    "MAX_ACTIVE_SESSION_SLOTS",
    "MAX_CHARACTERS_PER_USER",
    "MAX_CHOICE_LABEL_LEN",
    "MAX_PARTY_SIZE",
    "MAX_TEMP_COMPANIONS",
    "PARTY_CHAT_MAX",
    "PLAYER_ACTION_MAX",
    "PLAYER_DM_MAX",
    "RACE_DESC_MAX",
    "WEAPON_DESC_MAX",
    "truncate_display_text",
    "truncate_on_word_boundary",
]
