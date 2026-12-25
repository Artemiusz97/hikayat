"""Blueprint schema, dataclasses, normalization, and UI feature badges for Living Starting Hooks."""
from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from mechanics.world.calendar.constants import WEATHER_ARCHETYPES, WEATHER_PERIODS

HOOK_BADGE_KEYS: tuple[str, ...] = (
    "live_skirmish",
    "standoff",
    "roster_cast",
    "phone_alert",
    "quick_belt",
    "appointment",
    "mature",
)

SPOILER_HOOK_KEYS: frozenset[str] = frozenset(
    {
        "hook",
        "suggested_location",
        "location_node_id",
        "directive",
        "focal_point",
        "scheduled_roles",
        "cast_slots",
        "initial_physical_state",
        "starting_prop",
        "social_seeds",
        "tactical_setup",
        "codex_seed",
        "visual_cues",
        "weather_bias",
        "weather_policy",
        "holding_policy",
        "prologue_spec",
    }
)

_VALID_WEATHER_POLICIES: frozenset[str] = frozenset({"live", "indoor_sheltered"})
_VALID_HOLDING_POLICIES: frozenset[str] = frozenset({"weapon_or_prop", "scene_prop", "empty_hands"})
_VALID_TACTICAL_MODES: frozenset[str] = frozenset({"none", "tension_standoff", "active_skirmish"})
_VALID_PROP_KINDS: frozenset[str] = frozenset({"key_item", "quick_belt", "portable_prop"})
_MAX_NON_MATURE_BADGES: int = 3
_DEFAULT_STARTING_MINUTE: int = 480


@dataclass
class HookCastBinding:
    """Resolved canon roster or fallback NPC bound to a starting hook slot."""

    slot_index: int = 0
    source: str = "role_fallback"
    npc_name: str = ""
    role: str = ""
    stage_role: str = ""
    memory_fact: str = ""
    spawned_fallback: bool = False
    is_child: bool = False
    micro_blocking: dict[str, Any] = field(default_factory=dict)


@dataclass
class HookPropResult:
    """Outcome of granting a hook starting prop to a player or co-op member."""

    name: str = ""
    kind: str = "portable_prop"
    item_type: str = "tool"
    user_id: int | None = None
    character_id: int | None = None
    granted: bool = False
    envelope_prefix: str = "[ITEM_JSON]"
    qty: int = 1


@dataclass
class HookTacticalResult:
    """Deterministic Turn-0 tactical setup applied from a hook blueprint."""

    mode: str = "none"
    downgraded_from_skirmish: bool = False
    non_lethal_default: bool = False
    cover_prop: str = ""
    cover_tier: str = ""
    round1_intel_clue_id: int | None = None
    round1_intel_topic: str = ""
    threat_clock_delta_pending: int = 0
    enemies: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class HydratedOpeningHook:
    """Full result of hydrating a starting hook blueprint into Turn-0 session state."""

    hook_id: str
    origin_hook_meta: dict[str, Any] = field(default_factory=dict)
    cast_bindings: list[HookCastBinding] = field(default_factory=list)
    prop_results: list[HookPropResult] = field(default_factory=list)
    tactical: HookTacticalResult = field(default_factory=HookTacticalResult)
    social_summary: dict[str, Any] = field(default_factory=dict)
    live_threads: dict[str, Any] = field(default_factory=dict)
    initial_physical_state: dict[str, Any] = field(default_factory=dict)
    build_angle: str = "social"
    sanitized_visual_cues: str = ""
    from_idempotency_cache: bool = False


def _coerce_starting_minute(raw_value: Any) -> int:
    if isinstance(raw_value, bool) or raw_value is None:
        return _DEFAULT_STARTING_MINUTE
    try:
        minute = int(raw_value)
    except (TypeError, ValueError):
        return _DEFAULT_STARTING_MINUTE
    return max(0, min(1439, minute))


def _normalize_weather_bias(raw_bias: Any) -> dict[str, str] | None:
    if not isinstance(raw_bias, Mapping):
        return None
    archetype = str(raw_bias.get("archetype") or raw_bias.get("type") or "").strip().lower()
    if archetype not in WEATHER_ARCHETYPES:
        return None
    normalized: dict[str, str] = {"archetype": archetype}
    period = str(raw_bias.get("period") or "").strip().lower()
    if period in WEATHER_PERIODS:
        normalized["period"] = period
    return normalized


def _has_canon_roster_slot(raw_slots: Any) -> bool:
    if not isinstance(raw_slots, Sequence) or isinstance(raw_slots, (str, bytes)):
        return False
    for slot in raw_slots:
        if not isinstance(slot, Mapping):
            continue
        source = str(slot.get("source") or "").strip().lower()
        if source and source != "role_fallback":
            return True
    return False


def extract_hook_feature_badges(
    hook_dict: Mapping[str, Any],
    *,
    scenario_key: str = "",
    is_non_combat: bool = False,
) -> list[str]:
    """Extract bounded, priority-ordered UI feature badges for a starting hook card.

    Priority order for non-mature badges (capped at 3):
    `live_skirmish` / `standoff` -> `appointment` -> `quick_belt` -> `phone_alert` -> `roster_cast`.
    When `mature_only` is True, `mature` is always appended (up to 4 total badges).
    """
    candidates: list[str] = []

    tactical_raw = hook_dict.get("tactical_setup")
    if isinstance(tactical_raw, Mapping):
        mode = str(tactical_raw.get("mode") or "").strip().lower()
        if mode == "active_skirmish":
            candidates.append("standoff" if is_non_combat else "live_skirmish")
        elif mode == "tension_standoff":
            candidates.append("standoff")

    social_raw = hook_dict.get("social_seeds")
    if isinstance(social_raw, Mapping):
        commitment_raw = social_raw.get("commitment")
        if isinstance(commitment_raw, Mapping) and commitment_raw:
            candidates.append("appointment")

    prop_raw = hook_dict.get("starting_prop")
    if isinstance(prop_raw, Mapping):
        prop_kind = str(prop_raw.get("kind") or "").strip().lower()
        if prop_kind == "quick_belt":
            candidates.append("quick_belt")

    if isinstance(social_raw, Mapping) and (
        bool(social_raw.get("phone_sms")) or bool(social_raw.get("peer_pulse"))
    ):
        scen_clean = str(scenario_key or "").strip()
        phone_allowed = True
        if scen_clean:
            from mechanics.phone.branding import scenario_has_smartphone

            phone_allowed = scenario_has_smartphone(scen_clean)
        if phone_allowed:
            candidates.append("phone_alert")

    if _has_canon_roster_slot(hook_dict.get("cast_slots")):
        candidates.append("roster_cast")

    badges = candidates[:_MAX_NON_MATURE_BADGES]
    if bool(hook_dict.get("mature_only")):
        badges.append("mature")
    return badges


def normalize_hook_blueprint(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Return a non-mutating normalized copy of a starting hook blueprint dict."""
    out: dict[str, Any] = copy.deepcopy(dict(raw))

    out["id"] = str(raw.get("id") or "").strip()
    out["title"] = str(raw.get("title") or "").strip()
    out["teaser"] = str(raw.get("teaser") or "").strip()
    out["hook"] = str(raw.get("hook") or "").strip()
    out["suggested_location"] = str(raw.get("suggested_location") or "").strip()
    out["directive"] = str(raw.get("directive") or "").strip()
    out["focal_point"] = str(raw.get("focal_point") or "").strip()
    out["preview_location"] = str(raw.get("preview_location") or "").strip()
    out["visual_cues"] = str(raw.get("visual_cues") or "").strip()

    archetype = str(raw.get("archetype") or "").strip().lower() or "hub_launchpad"
    out["archetype"] = archetype
    out["starting_minute"] = _coerce_starting_minute(raw.get("starting_minute"))
    out["mature_only"] = bool(raw.get("mature_only"))

    loc_node_id = str(raw.get("location_node_id") or "").strip()
    out["location_node_id"] = loc_node_id or None

    faction = str(raw.get("faction") or "").strip()
    out["faction"] = faction or None

    weather_policy = str(raw.get("weather_policy") or "").strip().lower()
    out["weather_policy"] = weather_policy if weather_policy in _VALID_WEATHER_POLICIES else "live"
    out["weather_bias"] = _normalize_weather_bias(raw.get("weather_bias"))

    holding_policy = str(raw.get("holding_policy") or "").strip().lower()
    if holding_policy in _VALID_HOLDING_POLICIES:
        out["holding_policy"] = holding_policy
    elif archetype == "hub_launchpad":
        out["holding_policy"] = "scene_prop"
    else:
        out["holding_policy"] = "weapon_or_prop"

    raw_roles = raw.get("scheduled_roles")
    if isinstance(raw_roles, Sequence) and not isinstance(raw_roles, (str, bytes)):
        out["scheduled_roles"] = [str(r).strip() for r in raw_roles if str(r).strip()]
    else:
        out["scheduled_roles"] = []

    raw_slots = raw.get("cast_slots")
    if isinstance(raw_slots, Sequence) and not isinstance(raw_slots, (str, bytes)):
        out["cast_slots"] = [copy.deepcopy(dict(s)) for s in raw_slots if isinstance(s, Mapping)]
    else:
        out["cast_slots"] = []

    raw_phys = raw.get("initial_physical_state")
    phys: dict[str, Any] = copy.deepcopy(dict(raw_phys)) if isinstance(raw_phys, Mapping) else {}
    if phys.get("is_wet") is None:
        phys["is_wet"] = 0
    out["initial_physical_state"] = phys

    raw_prop = raw.get("starting_prop")
    if isinstance(raw_prop, Mapping):
        prop: dict[str, Any] = copy.deepcopy(dict(raw_prop))
        prop_kind = str(prop.get("kind") or "").strip().lower()
        prop["kind"] = prop_kind if prop_kind in _VALID_PROP_KINDS else "portable_prop"
        out["starting_prop"] = prop
    else:
        out["starting_prop"] = None

    raw_social = raw.get("social_seeds")
    out["social_seeds"] = copy.deepcopy(dict(raw_social)) if isinstance(raw_social, Mapping) else None

    raw_tactical = raw.get("tactical_setup")
    if isinstance(raw_tactical, Mapping):
        tactical: dict[str, Any] = copy.deepcopy(dict(raw_tactical))
        mode = str(tactical.get("mode") or "").strip().lower()
        tactical["mode"] = mode if mode in _VALID_TACTICAL_MODES else "none"
        out["tactical_setup"] = tactical
    else:
        out["tactical_setup"] = None

    raw_codex = raw.get("codex_seed")
    out["codex_seed"] = copy.deepcopy(dict(raw_codex)) if isinstance(raw_codex, Mapping) else None

    raw_locales = raw.get("locales")
    if isinstance(raw_locales, Mapping):
        out["locales"] = {
            str(lang): copy.deepcopy(dict(entry))
            for lang, entry in raw_locales.items()
            if isinstance(entry, Mapping)
        }
    else:
        out["locales"] = {}

    return out


__all__ = [
    "HOOK_BADGE_KEYS",
    "SPOILER_HOOK_KEYS",
    "HookCastBinding",
    "HookPropResult",
    "HookTacticalResult",
    "HydratedOpeningHook",
    "extract_hook_feature_badges",
    "normalize_hook_blueprint",
]
