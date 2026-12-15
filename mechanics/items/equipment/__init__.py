"""Dual-tier equipment metadata, affix pools, quality scaling, and slot compatibility tables.

Belongs here: `[GEAR_JSON]` metadata builders and rarity/affix lookup tables. Does not belong here: consumable usage (`mechanics/items/consumables/`) or merchant shop generation (`mechanics/economy/`).
"""
from .tables import *
from .metadata import *
from .core import *
from .slots import (
    COMBAT_STANCE_LABELS,
    SLOT_GROUPS,
    classify_item_valid_slots,
    compute_slot_states,
    compute_visible_slots,
    derive_armor_coverage,
    is_enclosed_headwear,
    is_full_body_garment,
    is_full_undergarment_set,
    is_undergarment_slots_enabled,
    migrate_legacy_slot_for_item,
    migrate_legacy_slot_name,
    normalize_slot_alias,
    resolve_equip_conflicts,
    validate_accessory_uniqueness,
)
