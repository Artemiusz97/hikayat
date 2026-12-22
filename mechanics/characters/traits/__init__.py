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
