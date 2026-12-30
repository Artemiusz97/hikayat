"""Merchant economy facade: shop archetypes, faction pricing, stock generation, and rumors.

Belongs here: package-root re-exports and lossless submodule proxy forwarding for all merchant callers and tests. Does not belong here: HTTP delivery handlers (`api/`).
"""
from __future__ import annotations

import db
from content import namegen, scenario_data
from content.module_proxy import install_submodule_proxy as _install_submodule_proxy
from llm_client import call_llm_json

from . import (
    catalog as _mod_catalog,
    folklore_stock as _mod_folklore_stock,
    gift_catalog as _mod_gift_catalog,
    patronage as _mod_patronage,
    pricing_factions as _mod_pricing_factions,
    rumors_encounters as _mod_rumors_encounters,
    shelves as _mod_shelves,
    shop_generator as _mod_shop_generator,
    social_hints as _mod_social_hints,
    spatial as _mod_spatial,
    stock_builder as _mod_stock_builder,
)
from .catalog import (
    FOLKLORE_CATALOG_MERCHANT_TYPES,
    MERCHANT_ARCHETYPES,
    MERCHANT_ENCOUNTER_FIELD,
    MERCHANT_SHOP_SCHEMA,
    MERCHANT_STOCK_ITEM_FIELD,
    PRIVATE_MERCHANT_LOCATION_KEYWORDS,
    SPIRIT_COURT_MERCHANT_HOME_COURT,
    build_festival_stall_store_entry,
    evaluate_festival_stall_availability,
    get_or_create_merchant_catalogue,
    get_store_key,
    is_lantern_tide,
    is_private_merchant_location,
    merchant_prompt_note,
    should_restock_merchant,
    update_merchant_catalogue,
)
from .folklore_stock import (
    _apply_world_event_shop_multiplier,
    _build_folklore_catalog_shop_stock,
    _get_village_merchant_max_trust,
    _inject_folklore_permission_tokens_into_shop_stock,
)
from .gift_catalog import get_themed_gifts
from .shelves import VENUE_TIER_BUDGETS, build_venue_shelf_stock
from .stock_builder import annotate_shop_stock, compute_item_uid
from .patronage import (
    BUYBACK_CAP_PER_CHARACTER,
    CLERK_AFFINITY_MULTIPLIER,
    PATRONAGE_BUY_GOLD_PER_PT,
    PATRONAGE_DAILY_CAP,
    PATRONAGE_MIN_TRADE_GOLD,
    PATRONAGE_SELL_GOLD_PER_PT,
    PATRONAGE_TIERS,
    apply_casualty_replacement_patronage_decay,
    award_patronage_points,
    compute_patronage_state,
    compute_trade_patronage_delta,
    get_vendor_capabilities,
    prune_buyback_entries,
)
from .pricing_factions import (
    CURSED_RELIC_FENCE_ARCHETYPES,
    SELL_EVALUATION_SCHEMA,
    SELL_EVALUATION_SYSTEM_PROMPT,
    _extract_purchase_price_and_grant,
    calculate_balanced_price,
    compute_anomalous_resale_price,
    compute_charisma_discount,
    compute_combined_shop_multiplier,
    compute_effective_shop_item_price,
    compute_item_resale_payout,
    compute_shop_item_pricing_detail,
    discounted_price,
    evaluate_items_for_sale,
    get_anomalous_shop_faction_context,
    get_total_buy_discount,
    is_cursed_relic_fence,
    is_specialist_buyer,
    mark_vault_requisition_claimed,
    resolve_best_buyer_hint,
    resolve_pyrrhic_haggle,
    sell_bonus_price,
    stamp_discounted_purchase_metadata,
    validate_or_clear_faction_quartermaster,
)
from .rumors_encounters import (
    apply_merchant_encounter_result,
    generate_grounded_merchant_rumors,
    reveal_hidden_node_from_rumor,
)
from .shop_generator import (
    FACTION_QUARTERMASTER_SCHEMA,
    FACTION_QUARTERMASTER_SYSTEM_PROMPT,
    _apply_anomalous_shop_overlays,
    _generate_biased_equipment,
    generate_faction_quartermaster_shop,
    generate_merchant_shop,
)
from .spatial import (
    MULTI_STALL_LEAF_KEYWORDS,
    VendorDescriptor,
    resolve_nearby_district_shops,
    resolve_node_vendors,
    resolve_venue_commerce_tier,
)
from .social_hints import (
    attach_bestiary_prep_hints,
    attach_social_hints,
    compose_clerk_greeting,
)

_SUBMODULES = (
    _mod_catalog,
    _mod_folklore_stock,
    _mod_gift_catalog,
    _mod_patronage,
    _mod_pricing_factions,
    _mod_rumors_encounters,
    _mod_shelves,
    _mod_shop_generator,
    _mod_social_hints,
    _mod_spatial,
    _mod_stock_builder,
)
_SUBMODULE_NAMES = frozenset(
    {
        "catalog",
        "folklore_stock",
        "gift_catalog",
        "patronage",
        "pricing_factions",
        "rumors_encounters",
        "shelves",
        "shop_generator",
        "social_hints",
        "spatial",
        "stock_builder",
    }
)

_install_submodule_proxy(
    __name__, _SUBMODULES, _SUBMODULE_NAMES, cls_name="_MerchantPackageModule"
)

__all__ = [
    "BUYBACK_CAP_PER_CHARACTER",
    "CLERK_AFFINITY_MULTIPLIER",
    "CURSED_RELIC_FENCE_ARCHETYPES",
    "FACTION_QUARTERMASTER_SCHEMA",
    "FACTION_QUARTERMASTER_SYSTEM_PROMPT",
    "FOLKLORE_CATALOG_MERCHANT_TYPES",
    "MERCHANT_ARCHETYPES",
    "MERCHANT_ENCOUNTER_FIELD",
    "MERCHANT_SHOP_SCHEMA",
    "MERCHANT_STOCK_ITEM_FIELD",
    "MULTI_STALL_LEAF_KEYWORDS",
    "PATRONAGE_BUY_GOLD_PER_PT",
    "PATRONAGE_DAILY_CAP",
    "PATRONAGE_MIN_TRADE_GOLD",
    "PATRONAGE_SELL_GOLD_PER_PT",
    "PATRONAGE_TIERS",
    "PRIVATE_MERCHANT_LOCATION_KEYWORDS",
    "SELL_EVALUATION_SCHEMA",
    "SELL_EVALUATION_SYSTEM_PROMPT",
    "SPIRIT_COURT_MERCHANT_HOME_COURT",
    "VENUE_TIER_BUDGETS",
    "VendorDescriptor",
    "_apply_anomalous_shop_overlays",
    "_apply_world_event_shop_multiplier",
    "_build_folklore_catalog_shop_stock",
    "_extract_purchase_price_and_grant",
    "_generate_biased_equipment",
    "_get_village_merchant_max_trust",
    "_inject_folklore_permission_tokens_into_shop_stock",
    "annotate_shop_stock",
    "apply_casualty_replacement_patronage_decay",
    "apply_merchant_encounter_result",
    "attach_bestiary_prep_hints",
    "attach_social_hints",
    "award_patronage_points",
    "build_festival_stall_store_entry",
    "build_venue_shelf_stock",
    "calculate_balanced_price",
    "call_llm_json",
    "compose_clerk_greeting",
    "compute_anomalous_resale_price",
    "compute_charisma_discount",
    "compute_combined_shop_multiplier",
    "compute_effective_shop_item_price",
    "compute_item_resale_payout",
    "compute_item_uid",
    "compute_patronage_state",
    "compute_shop_item_pricing_detail",
    "compute_trade_patronage_delta",
    "db",
    "discounted_price",
    "evaluate_festival_stall_availability",
    "evaluate_items_for_sale",
    "generate_faction_quartermaster_shop",
    "generate_grounded_merchant_rumors",
    "generate_merchant_shop",
    "get_anomalous_shop_faction_context",
    "get_or_create_merchant_catalogue",
    "get_store_key",
    "get_themed_gifts",
    "get_total_buy_discount",
    "get_vendor_capabilities",
    "is_cursed_relic_fence",
    "is_lantern_tide",
    "is_private_merchant_location",
    "is_specialist_buyer",
    "mark_vault_requisition_claimed",
    "merchant_prompt_note",
    "namegen",
    "prune_buyback_entries",
    "resolve_best_buyer_hint",
    "resolve_nearby_district_shops",
    "resolve_node_vendors",
    "resolve_pyrrhic_haggle",
    "resolve_venue_commerce_tier",
    "reveal_hidden_node_from_rumor",
    "scenario_data",
    "sell_bonus_price",
    "should_restock_merchant",
    "stamp_discounted_purchase_metadata",
    "update_merchant_catalogue",
    "validate_or_clear_faction_quartermaster",
]
