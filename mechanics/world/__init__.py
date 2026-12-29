"""World simulation facade aggregating locations, venues, waypoints, presence, events, anomalies, folklore.

Belongs here: re-exports from world subpackages (`locations/`, `presence/`, `events/`, `anomalies/`, `folklore/`, `venues/`, `waypoints/`). Does not belong here: loose root domain `.py` files, SQLite graph CRUD (`db/world/`), or delivery routes (`api/`).
"""
from .presence.calendar_schedule_ctx import (
    CalendarScheduleContext,
    build_calendar_schedule_context,
    build_day_operational_flags,
    build_year_operational_flags,
    resolve_today_and_tomorrow_operational_flags,
)
from .presence.world_schedule import (
    SCENARIO_WORLD_SCHEDULES,
    is_weekend,
    get_day_type,
    is_high_school_setting,
    resolve_genre_schedule_key,
    get_scenario_schedule_profile,
    get_scenario_wake_minute,
    get_scenario_sleep_minute,
    is_abandoned_school_node,
    is_campus_node_or_location,
    get_world_schedule_state,
    evaluate_world_schedule_node_access,
)
from .presence.npc_schedule import (
    SHIFT_PROFILES,
    resolve_anchor_schedule_nodes,
    is_npc_on_active_shift,
    get_npc_schedule,
    get_npc_scheduled_location,
    get_npc_schedule_node_ids,
    get_npc_scheduled_node_id,
    is_schedule_transition_imminent,
    get_time_block_key,
    get_detailed_npc_time_phase,
)
from .venues.venue_seeder import (
    assign_or_resolve_student_part_time_overlay,
    ensure_venue_staff_seeded,
    ensure_roaming_merchants_seeded,
    slot_fill_custom_action_role,
    evaluate_shop_staff_availability,
    heal_stale_civic_hq_staff,
    resolve_scene_merchant_ui_state,
    format_venue_crowd_flavor,
)
from .venues.zone_pool_seeder import (
    ensure_zone_citizen_pool_seeded,
)
from .presence.presence_resolver import (
    resolve_node_presence,
    check_doorbell_etiquette,
)
from .presence.routine_disclosure import (
    build_known_routine_payload,
    format_known_routine_summary,
    get_residential_fog_label,
)

__all__ = [
    "CalendarScheduleContext",
    "build_calendar_schedule_context",
    "build_day_operational_flags",
    "build_year_operational_flags",
    "resolve_today_and_tomorrow_operational_flags",
    "SCENARIO_WORLD_SCHEDULES",
    "is_weekend",
    "get_day_type",
    "is_high_school_setting",
    "resolve_genre_schedule_key",
    "get_scenario_schedule_profile",
    "get_scenario_wake_minute",
    "get_scenario_sleep_minute",
    "is_abandoned_school_node",
    "is_campus_node_or_location",
    "get_world_schedule_state",
    "evaluate_world_schedule_node_access",
    "SHIFT_PROFILES",
    "resolve_anchor_schedule_nodes",
    "is_npc_on_active_shift",
    "get_npc_schedule",
    "get_npc_scheduled_location",
    "get_npc_schedule_node_ids",
    "get_npc_scheduled_node_id",
    "is_schedule_transition_imminent",
    "get_time_block_key",
    "get_detailed_npc_time_phase",
    "assign_or_resolve_student_part_time_overlay",
    "ensure_venue_staff_seeded",
    "ensure_roaming_merchants_seeded",
    "slot_fill_custom_action_role",
    "evaluate_shop_staff_availability",
    "heal_stale_civic_hq_staff",
    "resolve_scene_merchant_ui_state",
    "format_venue_crowd_flavor",
    "ensure_zone_citizen_pool_seeded",
    "resolve_node_presence",
    "check_doorbell_etiquette",
    "build_known_routine_payload",
    "format_known_routine_summary",
    "get_residential_fog_label",
]
