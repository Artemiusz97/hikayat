"""Pure Layer-2 evaluator for venue slot modifiers from world events, calendar context, and WorldScars.

Zero DB calls, zero FastAPI/api imports, zero side effects.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from mechanics.world.venues.slot_resolver import resolve_node_slot_blueprint
from mechanics.world.venues.venue_templates import FESTIVAL_EVENT_SUBTYPES, parse_node_state


_LOCKDOWN_SUBTYPES: frozenset[str] = frozenset({
    "lockdown",
    "quarantine",
    "incursion",
    "siege",
    "ambush",
    "cordon",
})

_EXTREME_STORM_ARCHETYPES: frozenset[str] = frozenset({
    "blizzard",
    "thunderstorm",
    "typhoon",
    "hurricane",
    "extreme_storm",
    "supercell",
})

_OUTDOOR_NAME_TOKENS: tuple[str, ...] = (
    "plaza",
    "park",
    "pier",
    "harbor",
    "midway",
    "courtyard",
    "rooftop",
    "alley",
    "street",
    "square",
    "bazaar",
    "night market",
    "fairground",
    "beach",
    "road",
    "trail",
)

_INDOOR_NAME_TOKENS: tuple[str, ...] = (
    "cafe",
    "café",
    "coffee",
    "tavern",
    "inn",
    "pub",
    "bar",
    "club",
    "restaurant",
    "bistro",
    "diner",
    "ramen",
    "bakery",
    "shop",
    "store",
    "konbini",
    "clinic",
    "hospital",
    "infirmary",
    "library",
    "archive",
    "guild",
    "hq",
    "lobby",
    "armory",
    "onsen",
    "bathhouse",
    "teahouse",
    "arcade",
)

_CONDEMNED_MARKERS: tuple[str, ...] = (
    "hs_scar_condemned_wing",
    "hs_scar_heritage_closure",
    "condemned_wing",
    "heritage_closure",
    "condemned",
)


def _parse_dict(val: Any) -> dict[str, Any]:
    if isinstance(val, Mapping):
        return dict(val)
    if isinstance(val, str) and val.strip():
        try:
            parsed = json.loads(val)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, TypeError):
            return {}
    return {}


def _ctx_get(ctx: Any, key: str, default: Any = None) -> Any:
    if ctx is None:
        return default
    if isinstance(ctx, Mapping):
        return ctx.get(key, default)
    return getattr(ctx, key, default)


def _collect_node_candidates(node: Mapping[str, Any]) -> tuple[set[str], str]:
    node_id = str(node.get("node_id") or node.get("id") or "").strip().lower()
    parent_id = str(node.get("parent_id") or "").strip().lower()
    zone_id = str(node.get("zone_id") or "").strip().lower()
    node_name = str(node.get("name") or "").strip().lower()
    return {x for x in (node_id, parent_id, zone_id) if x}, node_name


def _is_node_indoor(node: Mapping[str, Any], state: Mapping[str, Any]) -> bool:
    if "is_indoor" in state and state["is_indoor"] is not None:
        return bool(state["is_indoor"])
    if "is_outdoor" in state and state["is_outdoor"] is not None:
        return not bool(state["is_outdoor"])
    raw_enc = node.get("is_enclosed")
    if raw_enc is not None:
        if isinstance(raw_enc, bool):
            return raw_enc
        try:
            return bool(int(raw_enc))
        except (TypeError, ValueError):
            return bool(raw_enc)

    name_low = str(node.get("name") or "").strip().lower()
    if any(tok in name_low for tok in _OUTDOOR_NAME_TOKENS):
        return False
    if any(tok in name_low for tok in _INDOOR_NAME_TOKENS):
        return True
    ntype = str(node.get("node_type") or "").strip().upper()
    if ntype == "ZONE":
        return False
    return True


def _is_condemned_scar(
    item: Mapping[str, Any],
    mods: Mapping[str, Any],
    meta: Mapping[str, Any],
) -> bool:
    if bool(item.get("condemned") or mods.get("suppress_venue")):
        return True
    haystack = " ".join(
        str(val or "").strip().lower()
        for val in (
            item.get("scar_key"),
            item.get("scar_type"),
            item.get("event_key"),
            item.get("template_key"),
            item.get("event_subtype"),
            meta.get("scar_key"),
            meta.get("scar_type"),
            mods.get("scar_key"),
            mods.get("scar_type"),
        )
        if val
    )
    return any(marker in haystack for marker in _CONDEMNED_MARKERS)


def _target_matches_node(
    item: Mapping[str, Any],
    mods: Mapping[str, Any],
    meta: Mapping[str, Any],
    candidates: set[str],
    node_name: str,
    *,
    is_scar: bool = False,
    allow_global: bool = True,
) -> bool:
    single_targets = [
        str(val or "").strip().lower()
        for val in (
            item.get("location_node_id"),
            item.get("target_node_id"),
            meta.get("target_node_id"),
            meta.get("condemned_node_id"),
            *((item.get("node_id"), item.get("condemned_node_id")) if is_scar else ()),
        )
        if str(val or "").strip()
    ]
    list_targets: set[str] = set()
    for raw_list in (
        mods.get("lockdown_nodes"),
        meta.get("lockdown_nodes"),
        item.get("target_nodes"),
        meta.get("target_nodes"),
        item.get("affected_node_ids"),
        meta.get("affected_node_ids"),
    ):
        if isinstance(raw_list, (list, tuple, set)):
            for entry in raw_list:
                cleaned = str(entry or "").strip().lower()
                if cleaned:
                    list_targets.add(cleaned)
    ev_loc = str(item.get("location_name") or "").strip().lower()

    has_targeting = bool(single_targets or list_targets or ev_loc)
    if not has_targeting:
        return bool(allow_global and not is_scar)

    if single_targets and any(t in candidates for t in single_targets):
        return True
    if list_targets and bool(list_targets & candidates):
        return True
    if ev_loc and node_name and (ev_loc in node_name or node_name in ev_loc):
        return True
    return False


def _build_cordon_slots(count: int) -> list[dict[str, Any]]:
    eff_count = max(1, min(2, int(count)))
    slots: list[dict[str, Any]] = []
    for idx in range(1, eff_count + 1):
        slots.append(
            {
                "slot_key": f"cordon_officer_{idx}",
                "role": "Cordon Containment Officer",
                "occupation": "Guard",
                "public_role": "Cordon Officer",
                "shift_profile": "day",
                "turnover_policy": "institutional",
                "age_policy": "adult_only",
                "allow_student_part_time": False,
                "anomalous_npc_tag": "civilian",
                "faction_scope": "public_agency",
                "is_24h_station": True,
                "merchant_archetypes": [],
                "injected_by_event": True,
            }
        )
    return slots


def _resolve_storm_bonus(
    node: Mapping[str, Any],
    state: Mapping[str, Any],
    calendar_ctx: Any,
    blueprint: Mapping[str, Any] | None = None,
) -> int:
    raw_explicit = state.get("weather_storm_bonus")
    if raw_explicit is not None:
        try:
            return max(0, int(raw_explicit))
        except (TypeError, ValueError):
            return 0
    if isinstance(blueprint, Mapping):
        eff_blueprint: Mapping[str, Any] = blueprint
    else:
        scen_key = str(_ctx_get(calendar_ctx, "scen_key", "fantasy") or "fantasy")
        eff_blueprint = resolve_node_slot_blueprint(node, scen_key=scen_key)
    patron_slots = eff_blueprint.get("patron_slots") if isinstance(eff_blueprint.get("patron_slots"), Mapping) else {}
    raw_bonus = patron_slots.get("weather_storm_bonus")
    if raw_bonus is None:
        return 0
    try:
        return max(0, int(raw_bonus))
    except (TypeError, ValueError):
        return 0


_SPIRIT_REALM_ID = "realm_veiled_spirit_world"
_SPIRIT_FACTION_SCOPES: frozenset[str] = frozenset({"spirit_court", "spirit", "veiled", "fae", "yokai"})
_SPIRIT_NPC_TAGS: frozenset[str] = frozenset({"spirit", "anomaly", "yokai"})


def _build_heat_lookout_slots(overlay: Mapping[str, Any], count: int) -> list[dict[str, Any]]:
    eff_count = max(1, min(2, int(count)))
    faction_scope = str(overlay.get("faction_scope") or "opposition").strip().lower() or "opposition"
    faction_id = str(overlay.get("faction_id") or "").strip()
    role = str(overlay.get("lookout_role") or overlay.get("role") or "Opposition Lookout").strip()
    occupation = str(overlay.get("lookout_occupation") or overlay.get("occupation") or "Lookout").strip()
    public_role = str(overlay.get("lookout_public_role") or overlay.get("public_role") or "Watchful Lookout").strip()
    anomalous_tag = str(overlay.get("anomalous_npc_tag") or ("spirit" if faction_scope in _SPIRIT_FACTION_SCOPES else "civilian")).strip()
    quest_id = str(overlay.get("quest_id") or "").strip()
    slots: list[dict[str, Any]] = []
    for idx in range(1, eff_count + 1):
        slots.append(
            {
                "slot_key": f"heat_lookout_{idx}",
                "role": role,
                "occupation": occupation,
                "public_role": public_role,
                "shift_profile": "day",
                "turnover_policy": "institutional",
                "age_policy": "adult_only",
                "allow_student_part_time": False,
                "anomalous_npc_tag": anomalous_tag,
                "faction_scope": faction_scope,
                "faction_id": faction_id,
                "is_24h_station": True,
                "merchant_archetypes": [],
                "injected_by_event": True,
                "injected_by_heat": True,
                "ephemeral": True,
                "quest_id": quest_id,
            }
        )
    return slots


def evaluate_venue_slot_modifiers(
    node: Mapping[str, Any],
    *,
    world_events: list[dict[str, Any]] | None = None,
    calendar_ctx: Mapping[str, Any] | Any | None = None,
    world_scars: list[dict[str, Any]] | None = None,
    quest_heat_overlays: list[dict[str, Any]] | None = None,
    blueprint: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute effective patron multiplier/bonus, suppression, festival stalls, and injected staff slots."""
    result: dict[str, Any] = {
        "patron_multiplier": 1.0,
        "patron_bonus": 0,
        "suppressed": False,
        "injected_staff_slots": [],
        "activate_festival_stalls": False,
    }
    if not isinstance(node, Mapping):
        return result

    state = parse_node_state(node)
    candidates, node_name = _collect_node_candidates(node)

    # 1. Explicit WorldScars (condemned-wing / heritage closure) suppress the venue completely.
    for scar in world_scars or ():
        if not isinstance(scar, Mapping):
            continue
        status = str(scar.get("status") or "active").strip().lower()
        if status != "active":
            continue
        mods = _parse_dict(scar.get("modifiers") if scar.get("modifiers") is not None else scar.get("modifiers_json"))
        meta = _parse_dict(scar.get("metadata") if scar.get("metadata") is not None else scar.get("metadata_json"))
        if _is_condemned_scar(scar, mods, meta) and _target_matches_node(
            scar, mods, meta, candidates, node_name, is_scar=True
        ):
            result["suppressed"] = True
            result["patron_multiplier"] = 0.0
            result["patron_bonus"] = 0
            result["activate_festival_stalls"] = False
            result["injected_staff_slots"] = []
            return result

    # 2. World events: check embedded condemned scars, lockdowns, and festival events.
    locked_down = False
    cordon_count = 0
    festival_event_active = False

    for ev in world_events or ():
        if not isinstance(ev, Mapping):
            continue
        status = str(ev.get("status") or "active").strip().lower()
        if status != "active":
            continue
        mods = _parse_dict(ev.get("modifiers") if ev.get("modifiers") is not None else ev.get("modifiers_json"))
        meta = _parse_dict(ev.get("metadata") if ev.get("metadata") is not None else ev.get("metadata_json"))

        if _is_condemned_scar(ev, mods, meta) and _target_matches_node(
            ev, mods, meta, candidates, node_name, is_scar=True
        ):
            result["suppressed"] = True
            result["patron_multiplier"] = 0.0
            result["patron_bonus"] = 0
            result["activate_festival_stalls"] = False
            result["injected_staff_slots"] = []
            return result

        is_global_lockdown = bool(mods.get("martial_law_lockdown"))
        explicit_node_match = _target_matches_node(
            ev, mods, meta, candidates, node_name, is_scar=False, allow_global=False
        )
        if not explicit_node_match and not _target_matches_node(
            ev, mods, meta, candidates, node_name, is_scar=False, allow_global=True
        ):
            continue

        subtype = str(ev.get("event_subtype") or "").strip().lower()
        ev_type = str(ev.get("event_type") or "").strip().lower()
        tkey = str(ev.get("template_key") or ev.get("event_key") or "").strip().lower()
        lockdown_nodes = {
            str(x).strip().lower()
            for x in (mods.get("lockdown_nodes") or meta.get("lockdown_nodes") or ())
            if str(x or "").strip()
        }

        is_lockdown = bool(
            subtype in _LOCKDOWN_SUBTYPES
            or ev_type in ("lockdown", "quarantine")
            or mods.get("is_locked")
            or is_global_lockdown
            or (lockdown_nodes & candidates)
            or "lockdown" in tkey
            or "quarantine" in tkey
        )
        if is_lockdown:
            if not explicit_node_match and not is_global_lockdown:
                continue
            locked_down = True
            severity = str(ev.get("severity") or mods.get("severity") or "").strip().lower()
            raw_cc = mods.get("cordon_count")
            parsed_cc = 0
            if raw_cc is not None:
                try:
                    parsed_cc = int(raw_cc)
                except (TypeError, ValueError):
                    parsed_cc = 0
            ev_count = 2 if (is_global_lockdown or severity in ("high", "critical", "severe") or parsed_cc >= 2) else 1
            cordon_count = max(cordon_count, ev_count)
            continue

        if subtype in FESTIVAL_EVENT_SUBTYPES or mods.get("open_market") or mods.get("bypass_shop_closure") or mods.get("festival"):
            festival_event_active = True

    if locked_down:
        result["patron_multiplier"] = 0.0
        result["patron_bonus"] = 0
        result["activate_festival_stalls"] = False
        result["injected_staff_slots"] = _build_cordon_slots(cordon_count or 1)
        return result

    # 3. Calendar context: festival boost & extreme storm indoor/outdoor modifiers.
    in_stasis = bool(_ctx_get(calendar_ctx, "is_temporal_stasis", False))
    has_calendar_festival = False
    is_extreme_storm = False

    if calendar_ctx is not None and not in_stasis:
        has_calendar_festival = bool(
            _ctx_get(calendar_ctx, "has_landmark_festival", False)
            or _ctx_get(calendar_ctx, "active_festival", None)
            or _ctx_get(calendar_ctx, "hub_festivals", None)
            or _ctx_get(calendar_ctx, "festival_titles", None)
        )
        w_arch = str(_ctx_get(calendar_ctx, "weather_archetype", "") or "").strip().lower()
        is_extreme_storm = bool(
            _ctx_get(calendar_ctx, "is_extreme_storm", False) or w_arch in _EXTREME_STORM_ARCHETYPES
        )

    if festival_event_active or has_calendar_festival:
        result["patron_multiplier"] = max(float(result["patron_multiplier"]), 1.5)
        result["activate_festival_stalls"] = True

    if is_extreme_storm:
        if not _is_node_indoor(node, state):
            result["patron_multiplier"] = 0.0
            result["patron_bonus"] = 0
        else:
            storm_bonus = _resolve_storm_bonus(node, state, calendar_ctx, blueprint=blueprint)
            if storm_bonus > 0:
                result["patron_bonus"] = max(int(result["patron_bonus"]), storm_bonus)

    # 4. Pure read-time Quest Heat overlays (never overrides suppressed/locked_down or leaks humans into Spirit Realm).
    if quest_heat_overlays:
        node_realm_id = str(
            node.get("realm_id")
            or state.get("realm_id")
            or _ctx_get(calendar_ctx, "realm_id", "")
            or ""
        ).strip()
        is_spirit_node = bool(
            node_realm_id == _SPIRIT_REALM_ID
            or _ctx_get(calendar_ctx, "is_spirit_realm", False)
        )
        best_overlay: Mapping[str, Any] | None = None
        best_heat = 0
        for ov in quest_heat_overlays:
            if not isinstance(ov, Mapping):
                continue
            try:
                ov_heat = int(ov.get("heat_filled") if ov.get("heat_filled") is not None else (ov.get("filled") or 0))
            except (TypeError, ValueError):
                ov_heat = 0
            if ov_heat < 2:
                continue
            ov_targets: set[str] = set()
            for raw_k in ("node_id", "zone_id"):
                val = str(ov.get(raw_k) or "").strip().lower()
                if val:
                    ov_targets.add(val)
            for raw_lk in ("node_ids", "zone_ids"):
                raw_seq = ov.get(raw_lk)
                if isinstance(raw_seq, (list, tuple, set)):
                    for item in raw_seq:
                        val = str(item or "").strip().lower()
                        if val:
                            ov_targets.add(val)
            if ov_targets and not (ov_targets & candidates):
                continue
            if is_spirit_node:
                ov_scope = str(ov.get("faction_scope") or "").strip().lower()
                ov_tag = str(ov.get("anomalous_npc_tag") or "").strip().lower()
                if not (
                    ov.get("is_spirit_realm_overlay")
                    or ov_scope in _SPIRIT_FACTION_SCOPES
                    or ov_tag in _SPIRIT_NPC_TAGS
                ):
                    continue
            if ov_heat > best_heat:
                best_heat = ov_heat
                best_overlay = ov

        if best_overlay is not None:
            if best_heat >= 4:
                result["patron_multiplier"] = min(float(result["patron_multiplier"]), 0.5)
                result["injected_staff_slots"] = list(result["injected_staff_slots"]) + _build_heat_lookout_slots(best_overlay, 2)
            else:
                result["patron_multiplier"] = min(float(result["patron_multiplier"]), 0.75)
                result["injected_staff_slots"] = list(result["injected_staff_slots"]) + _build_heat_lookout_slots(best_overlay, 1)

    return result
