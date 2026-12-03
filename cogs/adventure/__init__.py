"""Discord `AdventureCog` package composing gameplay loop, merchant, faction, and World Pulse mixins.

Belongs here: cog entrypoint (`cog.py`), domain mixins, and re-exports from `embeds/` and `views/`. Does not belong here: core turn resolution (`services/turn_service.py`), choice cleaning (`game_engine/choices_cleaner/`), or Web routes (`api/`).
"""
from .cog import AdventureCog, setup
from .embeds import *
from .embeds import (
    _RESULT_COLORS,
    _RESULT_TITLES,
    _build_bounties_embed,
    _build_bounty_board_embed,
    _build_campaign_goals_embed,
    _build_caseboard_embed,
    _build_history_embed,
    _build_main_quest_embed,
    _build_quest_log_embed,
    _choice_button_label,
    _format_items_gained,
    _format_items_gained_multi,
    _format_tracker_entity,
    _get_choice_emoji,
    _get_choice_quest_icon,
    _get_choice_skill_emoji,
    _get_quest_scenario_labels,
    _is_dialogue_partner,
    _location_text,
    _norm_name,
    _parse_status_effects,
    _party_vitals_text,
    _safe_add_field,
    _safe_int,
    _scenario_command_choices,
    _strip_leading_emojis,
    _tracker_group_text,
    _tracker_header,
    _truncate_embed_text,
    _truncate_field_name,
    _truncate_field_value,
)
from .views import *
