"""Dual-tier equipment metadata, affix pools, quality scaling, and slot compatibility tables.

Belongs here: `[GEAR_JSON]` metadata builders and rarity/affix lookup tables. Does not belong here: consumable usage (`mechanics/items/consumables/`) or merchant shop generation (`mechanics/economy/`).
"""
from .tables import *
from .metadata import *
from .core import *
