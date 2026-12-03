"""Spatial waypoint templates, quest-location matching, and movement choice extraction.

Belongs here: dynamic navigation waypoint generation and choice matching logic. Does not belong here: full map topology seeding (`mechanics/world/locations/`) or quest chapter trees (`mechanics/narrative/quests/`).
"""
from .templates import *
from .matching import *
from .choices import *
from .core import *
