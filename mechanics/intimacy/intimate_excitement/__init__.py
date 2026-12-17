"""Intimate Excitement Meter, Scunthorpe Sanitization, and Choice Blueprint Package.

Belongs here: lossless re-export barrel and proxy binding across `constants`, `classifier`, `modifiers`, `refractory_display`, `engine`, `choice_guards`, `blueprints`, and `pre_turn`.
Does not belong here: REST routes (`api/`) or direct persistence (`db/`).
"""
from __future__ import annotations

import db

from . import (
    blueprints as _blueprints_mod,
    choice_guards as _choice_guards_mod,
    classifier as _classifier_mod,
    constants as _constants_mod,
    engine as _engine_mod,
    modifiers as _modifiers_mod,
    pre_turn as _pre_turn_mod,
    refractory_display as _refractory_display_mod,
)
from .blueprints import build_intimate_choice_blueprints
from .choice_guards import (
    INTIMATE_CHOICE_KEYWORDS,
    INTIMATE_EXIT_KEYWORDS,
    UNAMBIGUOUS_INTIMATE_LABEL_KEYWORDS,
    _clean_spot_phrase,
    has_state_contradiction_in_choice,
    infer_last_act_from_state,
    is_intimate_action_label,
)
from .classifier import (
    _actor_has_aroused,
    _normalize_partner_pronouns,
    classify_intimate_act,
    get_actor_endurance,
    is_actively_targeted_in_action,
    is_name_in_turn,
    scope_text_to_partner,
)
from .constants import (
    ALL_GENITAL_KEYWORDS,
    ANAL_DETECTION_KEYWORDS,
    ANAL_PENETRATIVE_KEYWORDS,
    ANAL_RECEIVE_INDICATORS,
    AROUSED_DECAY_PER_TURN,
    AROUSED_STATUS_NAME,
    BASE_DECAY_PER_TURN,
    DEMAND_BASE_RATES,
    EXPLICIT_GENITAL_WORDS,
    EXPLICIT_ORAL_TRIGGERS,
    INTIMATE_DECAY_GRACE_TURNS,
    INTIMATE_DISENGAGEMENT_KEYWORDS,
    INTIMATE_INTENT_KEYWORDS,
    LEGACY_DEMAND_BASE_RATES,
    MANUAL_GIVE_INDICATORS,
    MANUAL_KEYWORDS,
    MANUAL_RECEIVE_INDICATORS,
    MOUTH_KISS_KEYWORDS,
    NON_GENITAL_BODY_PARTS,
    NON_GENITAL_VERBS,
    OPENNESS_MODIFIERS,
    ORAL_GIVE_INDICATORS,
    ORAL_KEYWORDS,
    ORAL_RECEIVE_INDICATORS,
    PENETRATIVE_EXCLUSIVE_VERBS,
    PENETRATIVE_KEYWORDS,
    SCUNTHORPE_EXCLUSION_PATTERNS,
    SENSUAL_MAINTENANCE_KEYWORDS,
    get_boundary_pattern,
    log,
    matches_boundary,
    sanitize_scunthorpe_text,
)
from .engine import (
    calculate_refractory_duration,
    compute_excitement_step,
    compute_stage_warmup_delta,
    default_intimacy_flow,
    derive_excitement_status_key,
    infer_stage_from_action,
    roll_partner_demand,
    transition_intimacy_stage,
)
from .modifiers import (
    _clean_anatomy_raw,
    _coerce_app_dict,
    _size_tier_to_pref_bucket,
    calculate_excitement_delta,
    detect_targeted_anatomy_parts,
    evaluate_anatomy_excitement_modifiers,
    evaluate_preference_excitement_modifiers,
)
from .pre_turn import resolve_pre_turn_intimacy_and_clothing
from .refractory_display import (
    check_and_resolve_refractory_clock,
    format_partner_recovery_status_tag,
    format_refractory_status_tag,
    is_in_refractory_cooldown,
)

from content.module_proxy import install_submodule_proxy as _install_submodule_proxy

_SUBMODULES = (
    _constants_mod,
    _classifier_mod,
    _modifiers_mod,
    _refractory_display_mod,
    _engine_mod,
    _choice_guards_mod,
    _blueprints_mod,
    _pre_turn_mod,
)
_SUBMODULE_NAMES = frozenset(
    {
        "constants",
        "classifier",
        "modifiers",
        "refractory_display",
        "engine",
        "choice_guards",
        "blueprints",
        "pre_turn",
    }
)

_install_submodule_proxy(
    __name__,
    _SUBMODULES,
    _SUBMODULE_NAMES,
    cls_name="_IntimateExcitementPackageModule",
)

__all__ = [
    "ALL_GENITAL_KEYWORDS",
    "ANAL_DETECTION_KEYWORDS",
    "ANAL_PENETRATIVE_KEYWORDS",
    "ANAL_RECEIVE_INDICATORS",
    "AROUSED_DECAY_PER_TURN",
    "AROUSED_STATUS_NAME",
    "BASE_DECAY_PER_TURN",
    "DEMAND_BASE_RATES",
    "EXPLICIT_GENITAL_WORDS",
    "EXPLICIT_ORAL_TRIGGERS",
    "INTIMATE_CHOICE_KEYWORDS",
    "INTIMATE_DECAY_GRACE_TURNS",
    "INTIMATE_DISENGAGEMENT_KEYWORDS",
    "INTIMATE_EXIT_KEYWORDS",
    "INTIMATE_INTENT_KEYWORDS",
    "LEGACY_DEMAND_BASE_RATES",
    "MANUAL_GIVE_INDICATORS",
    "MANUAL_KEYWORDS",
    "MANUAL_RECEIVE_INDICATORS",
    "MOUTH_KISS_KEYWORDS",
    "NON_GENITAL_BODY_PARTS",
    "NON_GENITAL_VERBS",
    "OPENNESS_MODIFIERS",
    "ORAL_GIVE_INDICATORS",
    "ORAL_KEYWORDS",
    "ORAL_RECEIVE_INDICATORS",
    "PENETRATIVE_EXCLUSIVE_VERBS",
    "PENETRATIVE_KEYWORDS",
    "SCUNTHORPE_EXCLUSION_PATTERNS",
    "SENSUAL_MAINTENANCE_KEYWORDS",
    "UNAMBIGUOUS_INTIMATE_LABEL_KEYWORDS",
    "_actor_has_aroused",
    "_clean_anatomy_raw",
    "_clean_spot_phrase",
    "_coerce_app_dict",
    "_normalize_partner_pronouns",
    "_size_tier_to_pref_bucket",
    "build_intimate_choice_blueprints",
    "calculate_excitement_delta",
    "calculate_refractory_duration",
    "check_and_resolve_refractory_clock",
    "classify_intimate_act",
    "compute_excitement_step",
    "compute_stage_warmup_delta",
    "db",
    "default_intimacy_flow",
    "derive_excitement_status_key",
    "detect_targeted_anatomy_parts",
    "evaluate_anatomy_excitement_modifiers",
    "evaluate_preference_excitement_modifiers",
    "format_partner_recovery_status_tag",
    "format_refractory_status_tag",
    "get_actor_endurance",
    "get_boundary_pattern",
    "has_state_contradiction_in_choice",
    "infer_last_act_from_state",
    "infer_stage_from_action",
    "is_actively_targeted_in_action",
    "is_in_refractory_cooldown",
    "is_intimate_action_label",
    "is_name_in_turn",
    "log",
    "matches_boundary",
    "resolve_pre_turn_intimacy_and_clothing",
    "roll_partner_demand",
    "sanitize_scunthorpe_text",
    "scope_text_to_partner",
    "transition_intimacy_stage",
]
