"""4-tier spatial geography, Dijkstra pathfinding, access gates, realty, realms, and Spirit Realm.

Belongs here: hierarchy formatting, movement/curfew validation, graph seeding, residences, `realms/`, and `spirit_realm/`. Does not belong here: NPC daily schedule lookup (`mechanics/world/presence/`) or raw SQLite node CRUD (`db/world/`).
"""
from .constants import (LOCATION_SCENARIOS, TAG_TO_LOCATION_SEED_KEY, _SEED_PATH, ENCLOSED_ROOM_KEYWORDS, INCONGRUOUS_EXTERIOR_SUB_KEYWORDS, CAMPUS_FACILITY_KEYWORDS, RESIDENTIAL_PLACE_KEYWORDS, COMMERCIAL_PLACE_KEYWORDS)
from .seeds import (_LOCATION_SEEDS_CACHE, _load_seeds, _slugify, slugify_location, humanize_focal_point, get_scenario_seed_data, get_seed_node_metadata, get_discreet_locations_for_scenario, is_school_scenario, get_session_school_name, get_session_classroom_name, get_session_park_name, get_session_cafe_name, get_session_arcade_name, get_session_ripperdoc_name, get_session_kingdom_name, get_session_forest_name, get_session_ancient_forest_name, get_session_plains_name, get_session_harbor_name, get_session_tundra_name, get_session_volcano_name, get_session_shadowlands_name, get_session_caves_name, get_session_chasm_name, get_session_dungeon_name, get_session_mountain_name, get_session_desert_name, get_session_swamp_name, get_session_cyber_city_name, get_session_planet_name, get_session_station_name, get_session_seaside_name, get_session_recreation_park_name, get_session_commercial_district_name, get_session_residential_neighborhood_name, get_session_agency_name, get_session_agency_hq_name, get_session_agency_residence_name, get_session_private_agency_name, get_session_private_agency_hq_name, is_urban_anomalous_scenario, get_session_urban_zone_name, get_session_urban_facility_name, get_session_city_name, get_session_athletics_complex_name, get_session_student_commons_name, get_session_cultural_arts_name, get_session_abandoned_campus_name, get_session_airship_name, get_session_player_house_name, get_session_zone_by_tag, resolve_npc_residence, get_npc_residence_name, get_session_player_desk_name, provision_faction_hq_tier2_location, is_major_school_club, ensure_school_club_topology_in_zones, get_room_contextual_props, get_node_props, cover_tier_from_bonus, classify_node_prop, compute_node_active_quest_signature, get_detailed_node_props, resolve_actor_anchor_prop, RESERVED_STAGE_STATE_KEYS, STEP_OUT_COVER_KEYWORDS, TAKE_COVER_KEYWORDS, resolve_player_actor_key, get_player_anchor_record, inject_anomalous_faction_hq_facilities, build_node_props_index)
from .attributes import (is_hub_location, is_location_engine_enabled, get_zone_emoji, get_regional_guild_name, get_location_archetype, location_has_bounty_board, get_available_merchant_types_for_location, location_has_merchant_shop, location_has_faction_hq, get_location_emoji, get_notice_board_label)
from .seeding import (get_default_tiered_location, get_archetype_starting_location, _reconcile_faction_hq_locations, ensure_session_locations_seeded, resolve_companion_origin_location, reveal_hidden_club_facility, has_player_nsfw_salon_membership_or_standing, rollback_hidden_club_discoveries_after_turn, _heal_agency_residence_and_entrances)
from .hierarchy import (get_clean_leaf_location, get_zone_location_name, get_primary_location_name, get_clean_zone_short_name, dedupe_location_stutter, format_clean_location_prose, format_clean_location_badge, format_venue_display, format_short_venue_display, clean_narrative_location_arrows, resolve_session_location_tokens, resolve_default_sublocation, _build_session_zone_index, _build_session_spatial_index, _resolve_reverse_hierarchy, parse_location_chain, parse_tiered_location, format_tiered_location_string, parse_zone_environment_data, infer_zone_theme_fallback)
from .movement import (ATMOSPHERE_ADJECTIVE_BLACKLIST, is_invalid_location_string, sanitize_location_target, process_llm_location_update, discover_poi_chamber, is_poetic_drift_title, is_incongruous_container, auto_heal_incongruous_location, is_movement_action, extract_movement_destination, reconcile_movement_location, is_transit_location, format_transit_location_string, is_interzone_travel, classify_freeform_sublocation, resolve_hybrid_sublocation_or_focal_point)
from .formatting import (format_llm_location_context, get_discovered_location_tree, get_discovered_primary_locations, get_zone_summary_tree, format_travel_eta_tag, build_location_occupancy_index)
from .access_gate import (
    is_curfew_active, get_node_effective_access_info, record_node_unlock,
    has_npc_authority_for_node, evaluate_node_access_gate, persist_turn_prop_deltas, record_turn_scene_residue,
    get_privacy_nudge_choice, can_npc_stage_at_facility, get_designated_hub_sanctuary_node_id, is_safe_sanctuary_node,
    build_active_quest_gate_snapshot, build_access_eval_context,
)
from .relocation import (
    is_conversation_heating_up,
    find_nearby_discreet_node,
    find_private_relocation_destination,
    compute_relocation_dc,
    build_discreet_relocation_choice,
    build_private_relocation_choice,
)
from .pathfinding import (
    find_spatial_path, evaluate_spatial_route, resolve_flee_destination,
    resolve_safe_open_eviction_destination,
    match_freeform_spatial_destination, format_node_hierarchy, get_edge_between,
    build_barrier_obstacle_choices
)
from .propagation import (
    is_security_or_hostile_npc,
    has_investigator_door_authority,
    get_one_hop_neighbors,
    collect_adjacent_room_npcs,
    resolve_pending_acoustic_arrivals,
    evaluate_one_hop_acoustic_propagation,
    build_adjacent_acoustic_bleed_line,
)
from .realty_catalog import (
    STARTER_QUARTERS_MAP, REALTY_CATALOG, ALL_STATIC_RESIDENTIAL_FACILITY_IDS,
    is_anomalous_realty_scenario, resolve_starter_quarters_spec,
    resolve_realty_entry, iter_session_realty_catalog, find_realty_by_node_id,
    compute_property_slot_bonus,
)
from .room_tree import (
    MAX_ROOM_TREE_DEPTH,
    MAX_DYNAMIC_ALCOVES_PER_ROOM,
    VALID_SPACE_ROLES,
    CONTAINER_SPACE_ROLES,
    get_node_space_role,
    get_room_chain_in_memory,
    get_owning_facility_in_memory,
    get_owning_unit_in_memory,
    get_room_depth_below_facility_in_memory,
    get_children_in_memory,
    get_descendants_in_memory,
    resolve_landing_node_id,
    is_unit_interior_hidden,
    create_dynamic_discreet_alcove,
)
from .unit_templates import (
    UNIT_TEMPLATES,
    ensure_unit_interior_materialized,
)
from .residences import (
    is_adult_special_agent_contact, get_player_owned_or_starter_property_for_node,
    is_residential_safe_zone, is_excluded_from_random_incursions,
    is_unpurchased_realty_node, resolve_agent_residence_blueprint,
    ensure_npc_residence_materialized, is_npc_active_spare_key_holder,
    resolve_spare_key_evening_visit_node,
    build_realty_payload,
    SHARED_ABSTRACT_RESIDENCE_NODE, can_materialize_npc_residence,
    unlock_npc_residence_node,
)
from .spirit_realm.folklore_veil import (
    evaluate_folklore_veil_gate, attune_folklore_village, get_village_veil_status,
    is_leyline_spirit_passage_unlocked, unlock_leyline_spirit_passage,
    preview_sanctuary_treaty_violation, apply_sanctuary_treaty_violation, get_folklore_sanctuary_rest_multiplier,
    rollback_folklore_veil_state_after_turn, backfill_zone_split_and_hidden_villages_v49,
)
from .realms import (
    PORTAL_EDGE_TYPES, DEFAULT_REALM_RULES, DYNAMIC_REALM_TEMPLATES,
    parse_node_state_json, get_realm_rules, get_node_ancestors_in_memory,
    get_node_hierarchy_roles_in_memory, get_node_realm_in_memory, get_node_realm_id_in_memory,
    is_node_or_realm_hidden_in_memory, is_at_access_point_in_memory,
    get_primary_realm_in_memory, get_portal_edges_in_memory,
    get_node_realm, get_node_realm_id, get_session_realms, get_realm_rules_for_node,
    get_realm_time_scale, check_realm_comms_available, ensure_default_realm_wrapper,
    discover_realm, find_nearest_access_point_for_realm, get_portal_choices_at_node,
    execute_starship_jump, execute_recall_starship, spawn_dynamic_realm,
    pacify_dynamic_realm, collapse_dynamic_realm, build_session_realm_summary,
    rollback_realm_state_after_turn,
)
from .spirit_realm.folklore_spirit_naming import (
    PROCEDURAL_SPIRIT_COURT_POOLS,
    ensure_session_spirit_procedural_names,
    generate_procedural_spirit_names,
    get_spirit_court_procedural_name,
    get_spirit_enclave_zone_title,
)
from .spirit_realm.folklore_spirit_realm import (
    SPIRIT_REALM_ID,
    SPIRIT_ZONE_BY_VILLAGE,
    SPIRIT_VILLAGE_BY_ZONE,
    SPIRIT_CROSSROADS_ZONE_ID,
    SPIRIT_WILDS_ZONE_ID,
    SPIRIT_PEAKS_ZONE_ID,
    SPIRIT_MIRE_ZONE_ID,
    SPIRIT_BONEYARD_ZONE_ID,
    SPIRIT_FRONTIER_ZONE_IDS,
    SPIRIT_VILLAGE_KEYS,
    SPIRIT_VILLAGE_PUBLIC_FACILITIES,
    SPIRIT_GUEST_COTTAGE_SPEC,
    SPIRIT_COURT_FACTIONS,
    SPIRIT_SPARRING_ROOMS,
    WILDS_SAFE_RESCUE_NODE_ID,
    CROSSROADS_TEA_FALLBACK_NODE_ID,
    CHINATOWN_SHORTCUT_SPIRIT_NODE,
    CHINATOWN_SHORTCUT_HUMAN_NODE,
    ALL_SPIRIT_GUEST_FACILITY_IDS,
    ALL_SPIRIT_GUEST_PROPERTY_IDS,
    get_spirit_realm_state,
    is_node_in_spirit_realm,
    infer_spirit_village_for_node,
    is_node_in_sanctuary_pact_zone,
    is_node_in_crossroads_truce,
    reveal_spirit_zone,
    reveal_portal_pair,
    on_enter_village_from_human_threshold,
    on_visit_spirit_crossroads,
    on_enter_village_overland_from_spirit_realm,
    on_exit_village_to_human_threshold,
    is_chinatown_shortcut_unlocked,
    can_unseal_chinatown_shortcut,
    unseal_chinatown_shortcut,
    compute_spirit_court_starting_rep,
    ensure_spirit_court_faction_discovered,
    build_spirit_court_leadership_roster,
    build_spirit_court_diplomacy,
    sync_spirit_court_leadership_and_diplomacy,
    adjust_spirit_court_reputation,
    get_effective_village_standing,
    is_ghoul_council_distrusted,
    get_spirit_court_discount_multiplier,
    maybe_grant_spirit_guest_cottage,
    resolve_spirit_sparring_drill,
    resolve_crossroads_neutral_truce_ejection,
    backfill_folklore_spirit_realm_v52,
    backfill_folklore_spirit_realm_v64,
    rollback_spirit_realm_state_after_turn,
)

__all__ = ['LOCATION_SCENARIOS', 'TAG_TO_LOCATION_SEED_KEY', '_SEED_PATH', 'ENCLOSED_ROOM_KEYWORDS', 'INCONGRUOUS_EXTERIOR_SUB_KEYWORDS', 'CAMPUS_FACILITY_KEYWORDS', 'RESIDENTIAL_PLACE_KEYWORDS', 'COMMERCIAL_PLACE_KEYWORDS', '_LOCATION_SEEDS_CACHE', '_load_seeds', '_slugify', 'humanize_focal_point', 'get_scenario_seed_data', 'get_seed_node_metadata', 'get_discreet_locations_for_scenario', 'is_school_scenario', 'get_session_school_name', 'get_session_classroom_name', 'get_session_park_name', 'get_session_cafe_name', 'get_session_arcade_name', 'get_session_ripperdoc_name', 'get_session_kingdom_name', 'get_session_forest_name', 'get_session_ancient_forest_name', 'get_session_plains_name', 'get_session_harbor_name', 'get_session_tundra_name', 'get_session_volcano_name', 'get_session_shadowlands_name', 'get_session_caves_name', 'get_session_chasm_name', 'get_session_dungeon_name', 'get_session_mountain_name', 'get_session_desert_name', 'get_session_swamp_name', 'get_session_cyber_city_name', 'get_session_planet_name', 'get_session_station_name', 'get_session_seaside_name', 'get_session_recreation_park_name', 'get_session_commercial_district_name', 'get_session_residential_neighborhood_name', 'get_session_agency_name', 'get_session_agency_hq_name', 'get_session_agency_residence_name', 'get_session_private_agency_name', 'get_session_private_agency_hq_name', 'get_session_athletics_complex_name', 'get_session_student_commons_name', 'get_session_cultural_arts_name', 'get_session_abandoned_campus_name', 'get_session_airship_name', 'get_session_player_house_name', 'get_session_zone_by_tag', 'resolve_npc_residence', 'get_npc_residence_name', 'get_session_player_desk_name', 'provision_faction_hq_tier2_location', 'is_major_school_club', 'ensure_school_club_topology_in_zones', 'is_urban_anomalous_scenario', 'get_session_urban_zone_name', 'get_session_urban_facility_name', 'slugify_location', 'get_room_contextual_props', 'get_node_props', 'get_session_city_name', 'reveal_hidden_club_facility', 'has_player_nsfw_salon_membership_or_standing', 'rollback_hidden_club_discoveries_after_turn', '_heal_agency_residence_and_entrances', 'is_hub_location', 'is_location_engine_enabled', 'get_zone_emoji', 'get_regional_guild_name', 'get_location_archetype', 'location_has_bounty_board', 'get_available_merchant_types_for_location', 'location_has_merchant_shop', 'location_has_faction_hq', 'get_location_emoji', 'get_notice_board_label', 'get_default_tiered_location', 'get_archetype_starting_location', '_reconcile_faction_hq_locations', 'ensure_session_locations_seeded', 'resolve_companion_origin_location', 'get_clean_leaf_location', 'get_zone_location_name', 'get_primary_location_name', 'get_clean_zone_short_name', 'dedupe_location_stutter', 'format_clean_location_prose', 'format_clean_location_badge', 'format_venue_display', 'format_short_venue_display', 'resolve_default_sublocation', 'clean_narrative_location_arrows', 'resolve_session_location_tokens', '_build_session_zone_index', '_build_session_spatial_index', '_resolve_reverse_hierarchy', 'parse_location_chain', 'parse_tiered_location', 'format_tiered_location_string', 'parse_zone_environment_data', 'infer_zone_theme_fallback', 'is_invalid_location_string', 'sanitize_location_target', 'process_llm_location_update', 'discover_poi_chamber', 'is_poetic_drift_title', 'is_incongruous_container', 'auto_heal_incongruous_location', 'is_movement_action', 'extract_movement_destination', 'reconcile_movement_location', 'is_transit_location', 'format_transit_location_string', 'is_interzone_travel', 'classify_freeform_sublocation', 'resolve_hybrid_sublocation_or_focal_point', 'format_llm_location_context', 'get_discovered_location_tree', 'get_discovered_primary_locations', 'get_zone_summary_tree', 'format_travel_eta_tag', 'build_location_occupancy_index', 'is_curfew_active', 'get_node_effective_access_info', 'record_node_unlock', 'has_npc_authority_for_node', 'evaluate_node_access_gate', 'persist_turn_prop_deltas', 'record_turn_scene_residue', 'get_privacy_nudge_choice', 'is_conversation_heating_up', 'find_nearby_discreet_node', 'find_private_relocation_destination', 'compute_relocation_dc', 'build_discreet_relocation_choice', 'build_private_relocation_choice', 'can_npc_stage_at_facility', 'get_designated_hub_sanctuary_node_id', 'is_safe_sanctuary_node', 'build_active_quest_gate_snapshot', 'build_access_eval_context', 'ATMOSPHERE_ADJECTIVE_BLACKLIST', 'find_spatial_path', 'evaluate_spatial_route', 'resolve_flee_destination', 'resolve_safe_open_eviction_destination', 'match_freeform_spatial_destination', 'format_node_hierarchy', 'get_edge_between', 'is_security_or_hostile_npc', 'has_investigator_door_authority', 'get_one_hop_neighbors', 'collect_adjacent_room_npcs', 'resolve_pending_acoustic_arrivals', 'evaluate_one_hop_acoustic_propagation', 'build_adjacent_acoustic_bleed_line', 'RESERVED_STAGE_STATE_KEYS', 'STEP_OUT_COVER_KEYWORDS', 'TAKE_COVER_KEYWORDS', 'resolve_player_actor_key', 'get_player_anchor_record', 'inject_anomalous_faction_hq_facilities', 'build_node_props_index', 'compute_node_active_quest_signature', 'get_detailed_node_props', 'resolve_actor_anchor_prop', 'build_barrier_obstacle_choices', 'STARTER_QUARTERS_MAP', 'REALTY_CATALOG', 'ALL_STATIC_RESIDENTIAL_FACILITY_IDS', 'is_anomalous_realty_scenario', 'resolve_starter_quarters_spec', 'resolve_realty_entry', 'iter_session_realty_catalog', 'find_realty_by_node_id', 'compute_property_slot_bonus', 'MAX_ROOM_TREE_DEPTH', 'MAX_DYNAMIC_ALCOVES_PER_ROOM', 'VALID_SPACE_ROLES', 'CONTAINER_SPACE_ROLES', 'get_node_space_role', 'get_room_chain_in_memory', 'get_owning_facility_in_memory', 'get_owning_unit_in_memory', 'get_room_depth_below_facility_in_memory', 'get_children_in_memory', 'get_descendants_in_memory', 'resolve_landing_node_id', 'is_unit_interior_hidden', 'create_dynamic_discreet_alcove', 'UNIT_TEMPLATES', 'ensure_unit_interior_materialized', 'is_adult_special_agent_contact', 'get_player_owned_or_starter_property_for_node', 'is_residential_safe_zone', 'is_excluded_from_random_incursions', 'is_unpurchased_realty_node', 'resolve_agent_residence_blueprint', 'ensure_npc_residence_materialized', 'is_npc_active_spare_key_holder', 'resolve_spare_key_evening_visit_node', 'build_realty_payload', 'SHARED_ABSTRACT_RESIDENCE_NODE', 'can_materialize_npc_residence', 'unlock_npc_residence_node', 'evaluate_folklore_veil_gate', 'attune_folklore_village', 'get_village_veil_status', 'is_leyline_spirit_passage_unlocked', 'unlock_leyline_spirit_passage', 'preview_sanctuary_treaty_violation', 'apply_sanctuary_treaty_violation', 'get_folklore_sanctuary_rest_multiplier', 'rollback_folklore_veil_state_after_turn', 'backfill_zone_split_and_hidden_villages_v49', 'PORTAL_EDGE_TYPES', 'DEFAULT_REALM_RULES', 'DYNAMIC_REALM_TEMPLATES', 'parse_node_state_json', 'get_realm_rules', 'get_node_ancestors_in_memory', 'get_node_hierarchy_roles_in_memory', 'get_node_realm_in_memory', 'get_node_realm_id_in_memory', 'is_node_or_realm_hidden_in_memory', 'is_at_access_point_in_memory', 'get_primary_realm_in_memory', 'get_portal_edges_in_memory', 'get_node_realm', 'get_node_realm_id', 'get_session_realms', 'get_realm_rules_for_node', 'get_realm_time_scale', 'check_realm_comms_available', 'ensure_default_realm_wrapper', 'discover_realm', 'find_nearest_access_point_for_realm', 'get_portal_choices_at_node', 'execute_starship_jump', 'execute_recall_starship', 'spawn_dynamic_realm', 'pacify_dynamic_realm', 'collapse_dynamic_realm', 'build_session_realm_summary', 'rollback_realm_state_after_turn', 'SPIRIT_REALM_ID', 'PROCEDURAL_SPIRIT_COURT_POOLS', 'ensure_session_spirit_procedural_names', 'generate_procedural_spirit_names', 'get_spirit_court_procedural_name', 'get_spirit_enclave_zone_title', 'SPIRIT_ZONE_BY_VILLAGE', 'SPIRIT_VILLAGE_BY_ZONE', 'SPIRIT_CROSSROADS_ZONE_ID', 'SPIRIT_WILDS_ZONE_ID', 'SPIRIT_PEAKS_ZONE_ID', 'SPIRIT_MIRE_ZONE_ID', 'SPIRIT_BONEYARD_ZONE_ID', 'SPIRIT_FRONTIER_ZONE_IDS', 'SPIRIT_VILLAGE_KEYS', 'SPIRIT_VILLAGE_PUBLIC_FACILITIES', 'SPIRIT_GUEST_COTTAGE_SPEC', 'SPIRIT_COURT_FACTIONS', 'SPIRIT_SPARRING_ROOMS', 'WILDS_SAFE_RESCUE_NODE_ID', 'CROSSROADS_TEA_FALLBACK_NODE_ID', 'CHINATOWN_SHORTCUT_SPIRIT_NODE', 'CHINATOWN_SHORTCUT_HUMAN_NODE', 'ALL_SPIRIT_GUEST_FACILITY_IDS', 'ALL_SPIRIT_GUEST_PROPERTY_IDS', 'get_spirit_realm_state', 'is_node_in_spirit_realm', 'infer_spirit_village_for_node', 'is_node_in_sanctuary_pact_zone', 'is_node_in_crossroads_truce', 'reveal_spirit_zone', 'reveal_portal_pair', 'on_enter_village_from_human_threshold', 'on_visit_spirit_crossroads', 'on_enter_village_overland_from_spirit_realm', 'on_exit_village_to_human_threshold', 'is_chinatown_shortcut_unlocked', 'can_unseal_chinatown_shortcut', 'unseal_chinatown_shortcut', 'compute_spirit_court_starting_rep', 'ensure_spirit_court_faction_discovered', 'build_spirit_court_leadership_roster', 'build_spirit_court_diplomacy', 'sync_spirit_court_leadership_and_diplomacy', 'adjust_spirit_court_reputation', 'get_effective_village_standing', 'is_ghoul_council_distrusted', 'get_spirit_court_discount_multiplier', 'maybe_grant_spirit_guest_cottage', 'resolve_spirit_sparring_drill', 'resolve_crossroads_neutral_truce_ejection', 'backfill_folklore_spirit_realm_v52', 'backfill_folklore_spirit_realm_v64', 'rollback_spirit_realm_state_after_turn']
