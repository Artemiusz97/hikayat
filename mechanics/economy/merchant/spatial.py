"""Pure Layer-2 spatial authority resolver for physical storefronts, co-located vendors, and district directories.

Resolves which vendors physically operate at `session.current_node_id` without cross-facility bleed,
computes venue commerce tiers (`local` / `town` / `master`), and lists read-only nearby sibling shops
with strict hidden/veiled node filtering. Never imports `fastapi` or `api/`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal, Mapping, Sequence

import db
import localization
from mechanics.world.locations import (
    get_available_merchant_types_for_location,
    get_node_hierarchy_roles_in_memory,
    is_node_in_spirit_realm,
    is_node_or_realm_hidden_in_memory,
    location_has_merchant_shop,
)
from mechanics.world.locations.realms import format_tiered_location_in_memory
from mechanics.world.locations.room_tree import get_node_space_role
from mechanics.world.presence.anchor_schedule import (
    SHIFT_PROFILES,
    is_npc_on_active_shift,
    resolve_anchor_effective_node,
    resolve_counter_clerk_handoff,
)
from mechanics.world.presence.calendar_schedule_ctx import (
    build_calendar_schedule_context,
    is_winter_season,
)
from mechanics.world.venues.slot_resolver import resolve_node_slot_blueprint
from mechanics.world.venues.venue_seeder import (
    _check_hq_requisition_counter_access,
    _check_world_event_market_bypass,
    _collect_shared_hub_vendors,
    _evaluate_school_club_shop,
    _extract_vendor_archetypes,
    _resolve_hq_faction_for_slot,
    ensure_venue_staff_seeded,
    evaluate_shop_staff_availability,
)
from mechanics.world.venues.venue_templates import (
    FESTIVAL_EVENT_SUBTYPES,
    ROAMER_EXCLUDE_KEYWORDS,
    is_civic_or_multi_wing_hub_node,
    is_kiosk_location,
    is_node_staffable,
    parse_node_state,
)

from .catalog import (
    MERCHANT_ARCHETYPES,
    SPIRIT_COURT_MERCHANT_HOME_COURT,
    evaluate_festival_stall_availability,
    is_lantern_tide,
    is_private_merchant_location,
)

CommerceTier = Literal["local", "town", "master"]

MULTI_STALL_LEAF_KEYWORDS: tuple[str, ...] = (
    "grand bazaar",
    "central market",
    "night market",
    "shopping mall",
    "concourse",
    "neon arcade",
    "pasar malam",
    "harbor market",
    "starport concourse",
)

_SPIRIT_NIGHT_MARKET_NODE_IDS: frozenset[str] = frozenset({
    "loc_crossroads_night_market",
    "sub_crossroads_bazaar_walk",
    "sub_crossroads_kitsune_alley",
    "sub_crossroads_bunian_arcade",
    "sub_crossroads_curio_arcade",
})

_SPIRIT_SINGLE_SANCTUARY_NODE_IDS: frozenset[str] = frozenset({
    "sub_kitsune_curio_shop",
    "sub_bunian_artisan_hall",
    "sub_ghoul_curio_morgue",
})

_SPIRIT_ALL_SHOP_NODE_IDS: frozenset[str] = (
    _SPIRIT_NIGHT_MARKET_NODE_IDS | _SPIRIT_SINGLE_SANCTUARY_NODE_IDS
)

_MULTI_STALL_PROFILES: frozenset[str] = frozenset({
    "plaza_commons",
    "theme_park_midway",
})

_MASTER_COMMERCE_PROFILES: frozenset[str] = frozenset({
    "agency_armory",
    "agency_outfitter",
    "agency_medbay",
    "agency_canteen",
    "guild_hall",
    "spirit_market_stall",
    "spirit_craft_hall",
    "spirit_inn_onsen",
    "shrine_sanctuary",
    "upscale_lounge",
})

_LOCAL_COMMERCE_PROFILES: frozenset[str] = frozenset({
    "convenience_konbini",
    "school_cafeteria",
    "school_infirmary",
    "ranger_outpost",
    "laundromat",
    "general_shop",
})

_TOWN_COMMERCE_PROFILES: frozenset[str] = frozenset({
    "cafe",
    "bakery",
    "arcade",
    "gift_shop",
    "restaurant",
    "bar_nightlife",
    "tavern_inn",
    "apothecary_curio",
    "black_market",
    "clinic_hospital",
    "plaza_commons",
    "fashion_boutique",
    "onsen_teahouse",
    "theme_park_midway",
    "parlor_teahouse",
})

_MASTER_MERCHANT_TYPES: frozenset[str] = frozenset({
    "brand_clothes_merchant",
    "magic_merchant",
    "spellbook_merchant",
    "kitsune_spirit_merchant",
    "bunian_pusaka_merchant",
    "bazaar_empu_pusaka_stall",
    "bazaar_inari_ofuda_stall",
    "bazaar_songket_silk_stall",
    "bazaar_kagura_mask_stall",
})

_MASTER_LOCATION_RE = re.compile(
    r"\b(?:capital|guild\s+hq|headquarters|hq|master|royal|grand|atelier|"
    r"luxury\s+boutique|shrine|temple|sanctum|containment|r&d|ordnance|"
    r"syndicate|black-bag|vault|citadel|cathedral)\b",
    flags=re.IGNORECASE,
)

_TOWN_LOCATION_RE = re.compile(
    r"\b(?:district|urban|commercial|mall|plaza|downtown|uptown|city|"
    r"market|bazaar|avenue|arcade|boulevard|harbor|port)\b",
    flags=re.IGNORECASE,
)

_SHIFT_LABELS: dict[str, str] = {
    "day": "Day Shift",
    "evening": "Evening Shift",
    "night": "Night Shift",
    "rotating": "Split Shift",
    "student": "School Hours",
    "roaming_merchant": "Daytime Route",
    "street_vendor": "Street Stall",
}


@dataclass(frozen=True)
class VendorDescriptor:
    """Authoritative descriptor for a single physical vendor or co-located stall at `current_node_id`."""

    vendor_key: str
    vendor_kind: str
    merchant_types: tuple[str, ...]
    primary_merchant_type: str
    display_name: str
    subtitle: str
    emoji: str
    clerk_npc_id: str
    clerk_name: str
    clerk_role: str
    shift_label: str
    hours_summary: str
    is_open: bool
    closed_reason: str
    closed_message: str
    commerce_tier: CommerceTier
    in_person_only: bool
    is_multi_stall: bool
    home_spirit_court: str
    faction_id: str
    faction_archetype: str


def _fmt_minute(minute: int) -> str:
    m = int(minute) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def _format_shift_hours(shift_profile: str, *, is_24h: bool = False, nocturnal: bool = False) -> tuple[str, str]:
    if is_24h:
        return "24/7", "Open 24h"
    sp = str(shift_profile or "day").strip().lower()
    if nocturnal and sp in ("street_vendor", "roaming_merchant"):
        return "Night Vendor", "19:00–03:00"
    prof = SHIFT_PROFILES.get(sp) or SHIFT_PROFILES.get("day") or {}
    windows = prof.get("work_windows") or ()
    if not windows:
        return _SHIFT_LABELS.get(sp, "Day Shift"), "08:00–18:00"
    if len(windows) == 2 and windows[0][1] == 1440 and windows[1][0] == 0:
        return _SHIFT_LABELS.get(sp, "Night Shift"), f"{_fmt_minute(windows[0][0])}–{_fmt_minute(windows[1][1])}"
    parts = [f"{_fmt_minute(s)}–{_fmt_minute(e)}" for s, e in windows]
    return _SHIFT_LABELS.get(sp, sp.title()), " & ".join(parts)


def _summarize_staff_hours(staff_list: Sequence[Mapping[str, Any]]) -> tuple[str, str]:
    if not staff_list:
        return "Day Shift", "08:00–18:00"
    for row in staff_list:
        basic = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
        if bool(row.get("is_24h_station") or basic.get("is_24h_station")):
            return "24/7", "Open 24h"
    shifts = []
    for row in staff_list:
        basic = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
        sp = str(row.get("shift_profile") or basic.get("shift_profile") or "day").strip().lower()
        if sp not in shifts:
            shifts.append(sp)
    if set(shifts) >= {"day", "evening", "night"}:
        return "All-Day", "Open 24h"
    if set(shifts) == {"day", "evening"}:
        return "Day & Evening", "08:00–23:00"
    return _format_shift_hours(shifts[0])


def _extract_leaf_name(node: Mapping[str, Any] | None, location_str: str) -> str:
    if isinstance(node, Mapping):
        nm = str(node.get("name") or "").strip()
        if nm:
            return nm
    parts = [p.strip() for p in re.split(r"➔|->", str(location_str or "")) if p.strip()]
    return parts[-1] if parts else str(location_str or "").strip()


def _build_node_location_string(
    node: Mapping[str, Any] | None,
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    fallback_loc: str = "",
) -> str:
    if isinstance(node, Mapping):
        nid = str(node.get("node_id") or "").strip()
        if nid and nid in nodes_by_id:
            built = format_tiered_location_in_memory(nid, nodes_by_id)
            if built:
                return built
        nm = str(node.get("name") or "").strip()
        if nm and not fallback_loc:
            return nm
    return str(fallback_loc or "").strip()


def _is_multi_stall_node(
    node: Mapping[str, Any] | None,
    *,
    location_str: str,
    scen_key: str,
) -> bool:
    if not isinstance(node, Mapping):
        leaf_low = _extract_leaf_name(None, location_str).lower()
        return any(kw in leaf_low for kw in MULTI_STALL_LEAF_KEYWORDS)

    nid = str(node.get("node_id") or "").strip()
    state = parse_node_state(node)
    explicit = state.get("is_multi_stall_hub")
    if explicit is True:
        return True
    if explicit is False:
        return False
    if nid in _SPIRIT_NIGHT_MARKET_NODE_IDS:
        return True

    ntype = str(node.get("node_type") or "").strip().upper()
    if ntype == "ROOM":
        return False

    profile = str(state.get("venue_profile") or "").strip().lower()
    if profile in _MULTI_STALL_PROFILES:
        return True

    leaf_low = _extract_leaf_name(node, location_str).lower()
    return any(kw in leaf_low for kw in MULTI_STALL_LEAF_KEYWORDS)


def resolve_venue_commerce_tier(
    node: Mapping[str, Any] | None,
    *,
    location_str: str = "",
    scen_key: str = "fantasy",
    merchant_types: Sequence[str] = (),
    is_faction_hq: bool = False,
    is_spirit_enclave: bool = False,
) -> CommerceTier:
    """Resolve the 3-tier venue commerce breadth (`local`, `town`, `master`) for a shop node."""
    state = parse_node_state(node)
    explicit = str(state.get("commerce_tier") or "").strip().lower()
    if explicit in ("local", "town", "master"):
        return explicit  # type: ignore[return-value]

    if is_faction_hq or is_spirit_enclave:
        return "master"

    nid = str((node or {}).get("node_id") or "").strip()
    if nid in _SPIRIT_ALL_SHOP_NODE_IDS:
        return "master"

    mtypes_clean = [str(m or "").strip().lower() for m in merchant_types if str(m or "").strip()]
    leaf_low = _extract_leaf_name(node, location_str).lower()
    profile = str(state.get("venue_profile") or "").strip().lower()

    if profile == "fashion_boutique":
        if "brand_clothes_merchant" in mtypes_clean or any(k in leaf_low for k in ("luxury", "atelier", "haute", "designer", "brand")):
            return "master"
        return "town"
    if profile in _MASTER_COMMERCE_PROFILES:
        return "master"
    if profile in _LOCAL_COMMERCE_PROFILES:
        return "local"
    if profile in _TOWN_COMMERCE_PROFILES:
        return "town"

    loc_combo = f"{location_str} {leaf_low}".strip()
    if any(mt in _MASTER_MERCHANT_TYPES for mt in mtypes_clean) or _MASTER_LOCATION_RE.search(loc_combo):
        return "master"
    if _TOWN_LOCATION_RE.search(loc_combo):
        return "town"
    return "local"


def _resolve_effective_service_node(
    session_id: int,
    current_node: Mapping[str, Any],
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    roster_rows: Sequence[Mapping[str, Any]],
    loc_str: str,
    scen_key: str,
) -> tuple[Mapping[str, Any], bool]:
    """Resolve effective service node for staff lookup; returns (eff_node, is_blocked_private_or_alcove)."""
    curr_nid = str(current_node.get("node_id") or "").strip()
    curr_meta = parse_node_state(current_node)
    if curr_meta.get("is_player_residence"):
        return current_node, True

    ntype = str(current_node.get("node_type") or "").strip().upper()
    if ntype != "ROOM":
        return current_node, False

    space_role = get_node_space_role(current_node)
    if space_role == "alcove":
        if (
            curr_meta.get("allow_parent_service") is not True
            and not curr_meta.get("has_merchant_shop")
            and not curr_meta.get("is_minor_club_hq")
            and not curr_meta.get("is_faction_hq")
        ):
            return current_node, True
        pid = str(current_node.get("parent_id") or "").strip()
        parent = nodes_by_id.get(pid) or (db.get_world_node(session_id, pid) if session_id > 0 and pid else None)
        if isinstance(parent, Mapping):
            return parent, False
        return current_node, False

    is_priv_room = (
        bool(curr_meta.get("is_discreet"))
        or str(current_node.get("privacy_level") or "").strip().lower() in ("private", "discreet", "semi_private")
    )
    explicit_flag = bool(
        curr_meta.get("has_merchant_shop")
        or curr_meta.get("has_shop")
        or curr_meta.get("is_minor_club_hq")
        or curr_meta.get("is_faction_hq")
    )
    full_room_loc = _build_node_location_string(current_node, nodes_by_id, loc_str)
    has_room_shop_kw = bool(full_room_loc and location_has_merchant_shop(full_room_loc, scen_key=scen_key, node=dict(current_node)))
    if not explicit_flag and (is_priv_room or not has_room_shop_kw):
        has_room_staff = any(
            str(r.get("workplace_node_id") or "").strip() == curr_nid
            and bool(_extract_vendor_archetypes(r))
            for r in roster_rows
        )
        if not has_room_staff:
            return current_node, True

    has_own_staff = any(
        str(r.get("workplace_node_id") or "").strip() == curr_nid
        and str(r.get("origin") or "").strip().lower() != "roaming_merchant"
        for r in roster_rows
    )
    if not has_own_staff:
        pid = str(current_node.get("parent_id") or "").strip()
        parent = nodes_by_id.get(pid) or (db.get_world_node(session_id, pid) if session_id > 0 and pid else None)
        if (
            isinstance(parent, Mapping)
            and str(parent.get("node_type") or "").strip().upper() == "FACILITY"
            and not is_civic_or_multi_wing_hub_node(parent, scen_key)
            and is_node_staffable(parent, scen_key)
            and (
                str(parent.get("category") or "").strip().lower() == "commercial"
                or location_has_merchant_shop(str(parent.get("name") or ""), scen_key=scen_key)
            )
        ):
            return parent, False

    return current_node, False


def _is_active_roster_row(row: Mapping[str, Any]) -> bool:
    if str(row.get("staff_status") or "active").strip().lower() != "active":
        return False
    basic = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
    if row.get("is_deceased") or basic.get("is_deceased") or row.get("alive") is False or basic.get("alive") is False:
        return False
    return True


def _resolve_active_faction_for_node(
    session_id: int,
    node: Mapping[str, Any] | None,
    loc_str: str,
) -> tuple[dict[str, Any] | None, str]:
    if session_id <= 0 or not isinstance(node, Mapping):
        return None, ""
    from mechanics.social.factions.factions_access import infer_anomalous_faction_archetype

    nid = str(node.get("node_id") or "").strip()
    fac = db.get_faction_by_hq(session_id, nid) if nid else None
    if not isinstance(fac, dict) and loc_str:
        fac = db.get_faction_by_hq(session_id, loc_str)
    if not isinstance(fac, dict):
        fac = _resolve_hq_faction_for_slot(session_id, node, "@hq_faction")
    if not isinstance(fac, dict):
        return None, ""
    arch = infer_anomalous_faction_archetype(fac)
    return fac, arch


def _is_node_hq_quartermaster_anchor(
    node: Mapping[str, Any],
    hq_fac: Mapping[str, Any] | None,
    loc_str: str,
    scen_key: str,
) -> bool:
    if not isinstance(hq_fac, Mapping):
        return False
    nid = str(node.get("node_id") or "").strip()
    hq_nid = str(hq_fac.get("hq_node_id") or "").strip()
    state = parse_node_state(node)
    if nid and hq_nid and nid == hq_nid:
        if is_civic_or_multi_wing_hub_node(node, scen_key) and not state.get("has_merchant_shop") and not state.get("is_faction_hq"):
            # Multi-wing HQ buildings place quartermasters on dedicated wing rooms, unless single sanctuary/hq
            if nid not in ("loc_et_main_sanctuary", "loc_cult_sanctum_hq", "loc_clandestine_syndicate_hq", "loc_private_hq_1", "loc_private_hq_2"):
                return False
        return True
    if state.get("is_faction_hq") or state.get("has_quartermaster"):
        return True
    return bool(loc_str and location_has_merchant_shop(loc_str, scen_key=scen_key, node=dict(node)))


def _evaluate_staff_subset(
    session_id: int,
    node_id: str,
    node: Mapping[str, Any],
    staff_subset: Sequence[Mapping[str, Any]],
    *,
    session: Mapping[str, Any] | None,
    scen_key: str,
    current_day: int,
    current_minute: int,
    calendar_ctx: Any,
    student_overlays: Sequence[Mapping[str, Any]] = (),
    event_bypass: Mapping[str, Any] | None = None,
) -> tuple[bool, str, str, dict[str, Any] | None, str, str]:
    """Evaluate open/closed status, active clerk, shift_label, and hours_summary for a staff subset."""
    shift_label, hours_summary = _summarize_staff_hours(staff_subset)
    if event_bypass is not None:
        return (
            True,
            "world_event_bypass",
            str(event_bypass.get("reason_message") or "Open-air festival stalls remain open."),
            dict(staff_subset[0]) if staff_subset else None,
            "Festival",
            "Open 24h",
        )

    active = [dict(r) for r in staff_subset if _is_active_roster_row(r)]
    has_late = any(
        bool(s.get("is_24h_station") or (s.get("basic_info") or {}).get("is_24h_station"))
        or str(s.get("shift_profile") or (s.get("basic_info") or {}).get("shift_profile") or "").strip().lower()
        in ("evening", "night", "rotating")
        for s in active
    )
    on_shift: list[dict[str, Any]] = []
    for row in active:
        on_sh, sh_nid = is_npc_on_active_shift(
            row,
            current_minute,
            current_day=current_day,
            scen_key=scen_key,
            session_id=session_id if session_id > 0 else None,
            calendar_ctx=calendar_ctx,
            has_late_coworker=has_late,
        )
        if on_sh and (not sh_nid or sh_nid == node_id):
            on_shift.append(row)

    if on_shift or student_overlays:
        clerk, handoff_reason = resolve_counter_clerk_handoff(
            node_id,
            on_shift,
            list(student_overlays),
            current_day=current_day,
            current_minute=current_minute,
            scen_key=scen_key,
            session_id=session_id if session_id > 0 else None,
            calendar_ctx=calendar_ctx,
        )
        if clerk is not None and (on_shift or handoff_reason == "part_time_staff"):
            c_basic = clerk.get("basic_info") if isinstance(clerk.get("basic_info"), Mapping) else {}
            c_shift = str(clerk.get("shift_profile") or c_basic.get("shift_profile") or "day").strip().lower()
            c_24h = bool(clerk.get("is_24h_station") or c_basic.get("is_24h_station"))
            s_lbl, h_sum = _format_shift_hours(c_shift, is_24h=c_24h)
            return (
                True,
                handoff_reason,
                "",
                dict(clerk),
                s_lbl,
                hours_summary or h_sum,
            )

    casualties = [dict(r) for r in staff_subset if str(r.get("staff_status") or "active").strip().lower() != "active"]
    if casualties and not active:
        names = ", ".join(str(c.get("name") or "The proprietor") for c in casualties[:2])
        return (
            False,
            "casualty_shuttered",
            f"Shutters bar the counter following {names}'s absence.",
            casualties[0],
            shift_label,
            hours_summary,
        )

    rep_staff = active[0] if active else (dict(staff_subset[0]) if staff_subset else None)
    return (
        False,
        "off_shift",
        f"Closed outside operating hours ({hours_summary}).",
        rep_staff,
        shift_label,
        hours_summary,
    )


def _has_visible_festival_stall_signal(
    session_id: int,
    *,
    location_str: str,
    calendar_ctx: Any,
) -> bool:
    if is_private_merchant_location(location_str):
        return False
    if getattr(calendar_ctx, "is_temporal_stasis", False):
        return False
    if (
        getattr(calendar_ctx, "has_landmark_festival", False)
        or getattr(calendar_ctx, "festival_titles", ())
        or getattr(calendar_ctx, "hub_festivals", ())
        or getattr(calendar_ctx, "is_festival_eve", False)
        or getattr(calendar_ctx, "eve_festival_ids", ())
    ):
        return True
    if session_id > 0:
        for ev in (db.get_world_events(session_id, entity_type="macro_event", include_hidden=False, statuses=("active",)) or ()):
            if not isinstance(ev, Mapping):
                continue
            subtype = str(ev.get("event_subtype") or "").strip().lower()
            mods = ev.get("modifiers") if isinstance(ev.get("modifiers"), Mapping) else {}
            if subtype in FESTIVAL_EVENT_SUBTYPES or mods.get("open_market") or mods.get("festival"):
                return True
    return False


def _collect_student_overlays_for_node(
    roster_rows: Sequence[Mapping[str, Any]],
    eff_nid: str,
    scen_key: str,
    relevant_slot_keys: set[str],
) -> list[dict[str, Any]]:
    from mechanics.characters.rosters.town_roster import get_student_part_time_spec, remap_town_node_for_scenario

    overlays: list[dict[str, Any]] = []
    for cand in roster_rows:
        if str(cand.get("origin") or "").strip().lower() != "campus_seed":
            continue
        basic = cand.get("basic_info") if isinstance(cand.get("basic_info"), Mapping) else {}
        pt_skey = str(basic.get("part_time_slot_key") or cand.get("part_time_slot_key") or "").strip()
        if pt_skey and relevant_slot_keys and pt_skey not in relevant_slot_keys:
            continue
        pt_nid_raw = str(basic.get("part_time_node_id") or cand.get("part_time_node_id") or "").strip()
        if not pt_nid_raw:
            spec = get_student_part_time_spec(dict(cand))
            pt_nid_raw = str((spec or {}).get("venue_node_id") or "").strip()
        if pt_nid_raw and remap_town_node_for_scenario(pt_nid_raw, scen_key) == eff_nid:
            overlays.append(dict(cand))
    return overlays


def _make_vendor_descriptor(
    *,
    vendor_key: str,
    vendor_kind: str,
    merchant_types: Sequence[str],
    display_name: str,
    subtitle: str,
    emoji: str,
    clerk: Mapping[str, Any] | None,
    shift_label: str,
    hours_summary: str,
    is_open: bool,
    closed_reason: str,
    closed_message: str,
    commerce_tier: CommerceTier,
    in_person_only: bool,
    is_multi_stall: bool,
    faction_id: str = "",
    faction_archetype: str = "",
) -> VendorDescriptor:
    mtypes = tuple(dict.fromkeys(str(m).strip() for m in merchant_types if str(m or "").strip()))
    primary_mt = mtypes[0] if mtypes else "general_merchant"
    clerk_d = clerk if isinstance(clerk, Mapping) else {}
    home_court = ""
    for mt in mtypes:
        if mt in SPIRIT_COURT_MERCHANT_HOME_COURT:
            home_court = SPIRIT_COURT_MERCHANT_HOME_COURT[mt]
            break
    return VendorDescriptor(
        vendor_key=vendor_key,
        vendor_kind=vendor_kind,
        merchant_types=mtypes,
        primary_merchant_type=primary_mt,
        display_name=display_name,
        subtitle=subtitle,
        emoji=emoji,
        clerk_npc_id=str(clerk_d.get("npc_id") or ""),
        clerk_name=str(clerk_d.get("name") or ""),
        clerk_role=str(clerk_d.get("role") or ""),
        shift_label=shift_label,
        hours_summary=hours_summary,
        is_open=bool(is_open),
        closed_reason=str(closed_reason or ""),
        closed_message=str(closed_message or ""),
        commerce_tier=commerce_tier,
        in_person_only=bool(in_person_only),
        is_multi_stall=bool(is_multi_stall),
        home_spirit_court=home_court,
        faction_id=str(faction_id or ""),
        faction_archetype=str(faction_archetype or ""),
    )


def resolve_node_vendors(
    session_id: int,
    *,
    session: Mapping[str, Any] | None = None,
    current_node: Mapping[str, Any] | None = None,
    world_nodes: Sequence[Mapping[str, Any]] = (),
    roster_rows: Sequence[Mapping[str, Any]] = (),
    current_day: int = 1,
    current_minute: int = 600,
    turn_number: int = 0,
    scen_key: str = "fantasy",
    lang: str = "en",
    user_id: int | None = None,
) -> list[VendorDescriptor]:
    """Resolve all vendors physically anchored to `session.current_node_id` (including closed co-located stalls)."""
    sid = int(session_id or 0)
    eff_session = dict(session) if isinstance(session, Mapping) else (db.get_session(sid) if sid > 0 else {})
    eff_scen = str(scen_key or eff_session.get("scenario") or "fantasy").strip() or "fantasy"
    eff_day = max(1, int(current_day or eff_session.get("current_day") or 1))
    eff_min = int(600 if current_minute is None else current_minute) % 1440

    nodes_by_id: dict[str, dict[str, Any]] = {
        str(n.get("node_id") or ""): dict(n)
        for n in (world_nodes or ())
        if isinstance(n, Mapping) and n.get("node_id")
    }
    eff_current = dict(current_node) if isinstance(current_node, Mapping) else None
    if eff_current is None:
        curr_nid_hint = str(eff_session.get("current_node_id") or "").strip()
        if curr_nid_hint and curr_nid_hint in nodes_by_id:
            eff_current = nodes_by_id[curr_nid_hint]
        elif curr_nid_hint and sid > 0:
            fetched = db.get_world_node(sid, curr_nid_hint)
            if isinstance(fetched, Mapping):
                eff_current = dict(fetched)
    if eff_current is not None and eff_current.get("node_id"):
        nodes_by_id.setdefault(str(eff_current["node_id"]), eff_current)

    loc_str = str(eff_session.get("current_location") or "").strip()
    if not loc_str and eff_current is not None:
        loc_str = _build_node_location_string(eff_current, nodes_by_id)

    # Legacy session fallback with zero world graph
    if eff_current is None:
        if nodes_by_id or not loc_str or not location_has_merchant_shop(loc_str, scen_key=eff_scen):
            return []
        legacy_stores = get_available_merchant_types_for_location(loc_str, scen_key=eff_scen)
        legacy_mtypes = tuple(s["type"] for s in legacy_stores if s.get("type")) or ("general_merchant",)
        is_multi = _is_multi_stall_node(None, location_str=loc_str, scen_key=eff_scen)
        tier = resolve_venue_commerce_tier(None, location_str=loc_str, scen_key=eff_scen, merchant_types=legacy_mtypes)
        if is_multi:
            return [
                _make_vendor_descriptor(
                    vendor_key=f"stall:{mt}",
                    vendor_kind="stall",
                    merchant_types=(mt,),
                    display_name=str((MERCHANT_ARCHETYPES.get(mt) or {}).get("title") or mt),
                    subtitle=_extract_leaf_name(None, loc_str),
                    emoji=str((MERCHANT_ARCHETYPES.get(mt) or {}).get("emoji") or "🛍️"),
                    clerk=None,
                    shift_label="Day Shift",
                    hours_summary="08:00–18:00",
                    is_open=True,
                    closed_reason="",
                    closed_message="",
                    commerce_tier=tier,
                    in_person_only=bool((MERCHANT_ARCHETYPES.get(mt) or {}).get("in_person_only")),
                    is_multi_stall=True,
                )
                for mt in legacy_mtypes
            ]
        first_arch = MERCHANT_ARCHETYPES.get(legacy_mtypes[0]) or {}
        return [
            _make_vendor_descriptor(
                vendor_key="primary",
                vendor_kind="primary",
                merchant_types=legacy_mtypes,
                display_name=_extract_leaf_name(None, loc_str) or str(first_arch.get("title") or "Shop"),
                subtitle=str(first_arch.get("title") or "Merchant"),
                emoji=str(first_arch.get("emoji") or "🛍️"),
                clerk=None,
                shift_label="Day Shift",
                hours_summary="08:00–18:00",
                is_open=True,
                closed_reason="",
                closed_message="",
                commerce_tier=tier,
                in_person_only=any(bool((MERCHANT_ARCHETYPES.get(m) or {}).get("in_person_only")) for m in legacy_mtypes),
                is_multi_stall=False,
            )
        ]

    eff_roster = list(roster_rows or ())
    if not eff_roster and sid > 0:
        eff_roster = db.get_world_roster(sid, include_legacy_rosters=False) or []

    eff_node, is_blocked = _resolve_effective_service_node(
        sid, eff_current, nodes_by_id, eff_roster, loc_str, eff_scen
    )
    if is_blocked:
        return []

    eff_nid = str(eff_node.get("node_id") or "").strip()
    eff_loc = _build_node_location_string(eff_node, nodes_by_id, loc_str)
    eff_name = str(eff_node.get("name") or _extract_leaf_name(eff_node, eff_loc) or "").strip()
    eff_meta = parse_node_state(eff_node)
    cal_ctx = build_calendar_schedule_context(
        sid,
        eff_scen,
        eff_day,
        eff_min,
        session=eff_session,
        nodes_by_id=nodes_by_id,
        roster_rows=eff_roster,
        include_birthdays=False,
        lang=lang,
    )

    is_spirit = bool(
        eff_nid in _SPIRIT_ALL_SHOP_NODE_IDS
        or is_node_in_spirit_realm(sid, eff_nid, nodes_by_id=nodes_by_id)
    )
    hq_fac, fac_arch = _resolve_active_faction_for_node(sid, eff_node, eff_loc)
    is_hq_qm_node = _is_node_hq_quartermaster_anchor(eff_node, hq_fac, eff_loc, eff_scen)
    is_multi = _is_multi_stall_node(eff_node, location_str=eff_loc, scen_key=eff_scen)

    loc_stores = get_available_merchant_types_for_location(
        eff_loc or eff_name,
        scen_key=eff_scen,
        node=eff_node,
    )
    loc_mtypes = [str(s.get("type") or "").strip() for s in loc_stores if isinstance(s, Mapping) and s.get("type")]
    has_shop_kw = bool(
        (eff_name and location_has_merchant_shop(eff_name, scen_key=eff_scen, node=dict(eff_node)))
        or (eff_loc and location_has_merchant_shop(eff_loc, scen_key=eff_scen, node=dict(eff_node)))
        or eff_meta.get("has_shop")
        or eff_meta.get("has_merchant_shop")
    )

    vendors: list[VendorDescriptor] = []
    seen_clerk_keys: set[str] = set()

    def _mark_clerk(clerk_row: Mapping[str, Any] | None) -> None:
        if not isinstance(clerk_row, Mapping):
            return
        cid = str(clerk_row.get("npc_id") or "").strip().lower()
        cnm = str(clerk_row.get("name") or "").strip().lower()
        if cid:
            seen_clerk_keys.add(cid)
        if cnm:
            seen_clerk_keys.add(cnm)

    # 1. Spirit Sanctuary & 4-Wing Night Market nodes (open 24/7, in-person only)
    if eff_nid in _SPIRIT_ALL_SHOP_NODE_IDS:
        spirit_mtypes = loc_mtypes or ["crossroads_bazaar_merchant"]
        tier = resolve_venue_commerce_tier(
            eff_node,
            location_str=eff_loc,
            scen_key=eff_scen,
            merchant_types=spirit_mtypes,
            is_spirit_enclave=True,
        )
        lantern_note = "Enclave master-artisans open for Lantern-Tide." if is_lantern_tide(eff_min) else "Open 24h"
        if is_multi:
            for mt in spirit_mtypes:
                arch = MERCHANT_ARCHETYPES.get(mt) or {}
                vendors.append(
                    _make_vendor_descriptor(
                        vendor_key=f"stall:{mt}",
                        vendor_kind="stall",
                        merchant_types=(mt,),
                        display_name=str(arch.get("title") or mt),
                        subtitle=eff_name or lantern_note,
                        emoji=str(arch.get("emoji") or "🏮"),
                        clerk=None,
                        shift_label="Lantern-Tide" if is_lantern_tide(eff_min) else "24/7",
                        hours_summary="Open 24h",
                        is_open=True,
                        closed_reason="",
                        closed_message="",
                        commerce_tier=tier,
                        in_person_only=True,
                        is_multi_stall=True,
                    )
                )
        else:
            arch = MERCHANT_ARCHETYPES.get(spirit_mtypes[0]) or {}
            vendors.append(
                _make_vendor_descriptor(
                    vendor_key="primary",
                    vendor_kind="primary",
                    merchant_types=spirit_mtypes,
                    display_name=eff_name or str(arch.get("title") or "Spirit Sanctuary"),
                    subtitle=str(arch.get("title") or lantern_note),
                    emoji=str(arch.get("emoji") or "⛩️"),
                    clerk=None,
                    shift_label="Lantern-Tide" if is_lantern_tide(eff_min) else "24/7",
                    hours_summary="Open 24h",
                    is_open=True,
                    closed_reason="",
                    closed_message="",
                    commerce_tier=tier,
                    in_person_only=True,
                    is_multi_stall=False,
                )
            )
        return vendors

    # 2. Automated Self-Service Kiosk
    if is_kiosk_location(eff_loc, node=dict(eff_node)):
        kiosk_mtypes = loc_mtypes or ["convenience_merchant"]
        first_arch = MERCHANT_ARCHETYPES.get(kiosk_mtypes[0]) or {}
        vendors.append(
            _make_vendor_descriptor(
                vendor_key="primary",
                vendor_kind="primary",
                merchant_types=kiosk_mtypes,
                display_name=eff_name or "Automated Kiosk",
                subtitle=str(first_arch.get("title") or "Self-Service Terminal"),
                emoji=str(first_arch.get("emoji") or "🏧"),
                clerk=None,
                shift_label="24/7",
                hours_summary="Open 24h",
                is_open=True,
                closed_reason="",
                closed_message="",
                commerce_tier=resolve_venue_commerce_tier(
                    eff_node, location_str=eff_loc, scen_key=eff_scen, merchant_types=kiosk_mtypes
                ),
                in_person_only=False,
                is_multi_stall=False,
            )
        )
        return vendors

    # 3. School Club Quartermasters & Minor Club HQs
    club_decision = _evaluate_school_club_shop(
        sid=sid,
        eff_session=eff_session,
        eff_scen=eff_scen,
        eff_loc=eff_loc,
        eff_min=eff_min,
        resolved_node_id=eff_nid,
        node=dict(eff_node),
        has_shop_keyword=has_shop_kw,
        calendar_ctx=cal_ctx,
    )
    if club_decision is not None:
        club_mtypes = loc_mtypes or ["club_merchant"]
        first_arch = MERCHANT_ARCHETYPES.get(club_mtypes[0]) or {}
        is_club_open = bool(club_decision.get("available"))
        club_reason = str(club_decision.get("reason") or "")
        is_24h_club = "24" in str(club_decision.get("reason_message") or "") or eff_nid in (
            "loc_behind_gym_sheds",
            "loc_delinquent_boiler_den",
            "loc_nsfw_boutique",
        )
        vendors.append(
            _make_vendor_descriptor(
                vendor_key="primary",
                vendor_kind="primary",
                merchant_types=club_mtypes,
                display_name=eff_name or str(first_arch.get("title") or "Club Quartermaster"),
                subtitle=str(first_arch.get("title") or "Club Requisition"),
                emoji=str(first_arch.get("emoji") or "🎒"),
                clerk=club_decision.get("staff_npc"),
                shift_label="24/7" if is_24h_club else "Campus Hours",
                hours_summary="Open 24h" if is_24h_club else "07:00–20:00",
                is_open=is_club_open,
                closed_reason="" if is_club_open else club_reason,
                closed_message="" if is_club_open else str(club_decision.get("reason_message") or ""),
                commerce_tier=resolve_venue_commerce_tier(
                    eff_node, location_str=eff_loc, scen_key=eff_scen, merchant_types=club_mtypes, is_faction_hq=True
                ),
                in_person_only=True,
                is_multi_stall=False,
                faction_id=str((hq_fac or {}).get("faction_id") or ""),
                faction_archetype=fac_arch,
            )
        )
        return vendors

    # 4. Staffed Commercial Storefront (Primary Unified vs Multi-Stall Hub)
    workplace_staff = [
        dict(r)
        for r in eff_roster
        if str(r.get("workplace_node_id") or "").strip() == eff_nid
        and str(r.get("origin") or "").strip().lower() != "roaming_merchant"
    ]
    if not workplace_staff and sid > 0 and is_node_staffable(eff_node, scen_key=eff_scen) and not db.is_in_readonly_uow():
        ensure_venue_staff_seeded(sid, eff_nid, scen_key=eff_scen, current_day=eff_day, turn_number=turn_number, session=eff_session)
        eff_roster = db.get_world_roster(sid, include_legacy_rosters=False) or eff_roster
        workplace_staff = [
            dict(r)
            for r in eff_roster
            if str(r.get("workplace_node_id") or "").strip() == eff_nid
            and str(r.get("origin") or "").strip().lower() != "roaming_merchant"
        ]

    merchant_staff = [r for r in workplace_staff if _extract_vendor_archetypes(r)]
    event_bypass = _check_world_event_market_bypass(sid, eff_nid, dict(eff_node), eff_loc, has_shop_kw, eff_scen)

    if is_multi:
        stall_map: dict[str, list[dict[str, Any]]] = {}
        for staff_row in merchant_staff:
            for arch in _extract_vendor_archetypes(staff_row):
                stall_map.setdefault(arch, []).append(staff_row)
        if not stall_map and (has_shop_kw or event_bypass is not None):
            for arch in loc_mtypes:
                stall_map.setdefault(arch, [])

        for arch, arch_staff in stall_map.items():
            arch_meta = MERCHANT_ARCHETYPES.get(arch) or {}
            slot_keys = {
                str((s.get("basic_info") or {}).get("venue_slot_key") or "").split(":", 1)[-1].strip()
                for s in arch_staff
                if isinstance(s.get("basic_info"), Mapping) and (s.get("basic_info") or {}).get("venue_slot_key")
            }
            overlays = _collect_student_overlays_for_node(eff_roster, eff_nid, eff_scen, slot_keys)
            is_open, reason, msg, clerk, s_lbl, h_sum = _evaluate_staff_subset(
                sid,
                eff_nid,
                eff_node,
                arch_staff,
                session=eff_session,
                scen_key=eff_scen,
                current_day=eff_day,
                current_minute=eff_min,
                calendar_ctx=cal_ctx,
                student_overlays=overlays,
                event_bypass=event_bypass,
            )
            if not is_open and reason == "casualty_shuttered" and sid > 0:
                avail_res = evaluate_shop_staff_availability(
                    sid,
                    location_str=eff_loc,
                    facility_node_id=eff_nid,
                    merchant_type=arch,
                    scen_key=eff_scen,
                    current_day=eff_day,
                    current_minute=eff_min,
                    turn_number=turn_number,
                    session=eff_session,
                    lang=lang,
                    user_id=user_id,
                )
                if avail_res.get("available"):
                    is_open = True
                    reason = str(avail_res.get("reason") or "replacement_hired")
                    msg = ""
                    if isinstance(avail_res.get("staff_npc"), Mapping):
                        clerk = dict(avail_res["staff_npc"])
                elif avail_res.get("reason"):
                    reason = str(avail_res["reason"])
                    msg = str(avail_res.get("reason_message") or msg)

            if is_open and sid > 0 and hq_fac is not None:
                hq_block = _check_hq_requisition_counter_access(
                    session_id=sid,
                    node=eff_node,
                    eff_session=eff_session,
                    eff_scen=eff_scen,
                    merchant_type=arch,
                    result={"available": True, "reason": reason, "staff_npc": clerk, "facility_node_id": eff_nid, "open_merchant_archetypes": [arch]},
                    user_id=user_id,
                )
                if hq_block is not None:
                    is_open = False
                    reason = str(hq_block.get("reason") or "faction_access_denied")
                    msg = str(hq_block.get("reason_message") or "")
            _mark_clerk(clerk)
            vendors.append(
                _make_vendor_descriptor(
                    vendor_key=f"stall:{arch}",
                    vendor_kind="stall",
                    merchant_types=(arch,),
                    display_name=str(arch_meta.get("title") or arch),
                    subtitle=eff_name,
                    emoji=str(arch_meta.get("emoji") or "🛍️"),
                    clerk=clerk,
                    shift_label=s_lbl,
                    hours_summary=h_sum,
                    is_open=is_open,
                    closed_reason="" if is_open else reason,
                    closed_message="" if is_open else msg,
                    commerce_tier=resolve_venue_commerce_tier(
                        eff_node,
                        location_str=eff_loc,
                        scen_key=eff_scen,
                        merchant_types=(arch,),
                        is_faction_hq=bool(hq_fac is not None and is_hq_qm_node),
                        is_spirit_enclave=is_spirit,
                    ),
                    in_person_only=bool(arch_meta.get("in_person_only") or is_spirit),
                    is_multi_stall=True,
                    faction_id=str((hq_fac or {}).get("faction_id") or "") if is_hq_qm_node else "",
                    faction_archetype=fac_arch if is_hq_qm_node else "",
                )
            )
    elif merchant_staff or event_bypass is not None or (has_shop_kw and str(eff_node.get("category") or "").strip().lower() == "commercial" and sid <= 0):
        slot_keys = {
            str((s.get("basic_info") or {}).get("venue_slot_key") or "").split(":", 1)[-1].strip()
            for s in merchant_staff
            if isinstance(s.get("basic_info"), Mapping) and (s.get("basic_info") or {}).get("venue_slot_key")
        }
        overlays = _collect_student_overlays_for_node(eff_roster, eff_nid, eff_scen, slot_keys)
        is_open, reason, msg, clerk, s_lbl, h_sum = _evaluate_staff_subset(
            sid,
            eff_nid,
            eff_node,
            merchant_staff,
            session=eff_session,
            scen_key=eff_scen,
            current_day=eff_day,
            current_minute=eff_min,
            calendar_ctx=cal_ctx,
            student_overlays=overlays,
            event_bypass=event_bypass,
        )
        # Merge all archetypes served at this single facility storefront
        merged_mtypes: list[str] = []
        staff_pool = [s for s in merchant_staff if _is_active_roster_row(s)] or merchant_staff
        for s_row in staff_pool:
            for a in _extract_vendor_archetypes(s_row):
                if a not in merged_mtypes:
                    merged_mtypes.append(a)
        if not merged_mtypes:
            merged_mtypes = list(loc_mtypes or ["general_merchant"])

        if sid > 0 and is_open:
            # Verify venue_seeder winter/casualty/D+3 replacement & HQ access parity
            avail_res = evaluate_shop_staff_availability(
                sid,
                location_str=eff_loc,
                facility_node_id=eff_nid,
                merchant_type="",
                scen_key=eff_scen,
                current_day=eff_day,
                current_minute=eff_min,
                turn_number=turn_number,
                session=eff_session,
                lang=lang,
                user_id=user_id,
            )
            if not avail_res.get("available"):
                is_open = False
                reason = str(avail_res.get("reason") or "off_shift")
                msg = str(avail_res.get("reason_message") or msg)
            elif isinstance(avail_res.get("staff_npc"), Mapping):
                clerk = dict(avail_res["staff_npc"])

        if is_winter_season(cal_ctx) and eff_nid == "loc_seaside_cafe":
            is_open = False
            reason = "seasonal_closed"
            msg = "The Seaside Beach Shack is boarded up for the winter off-season."

        _mark_clerk(clerk)
        first_arch = MERCHANT_ARCHETYPES.get(merged_mtypes[0]) or {}
        subtitle_titles = [
            str((MERCHANT_ARCHETYPES.get(mt) or {}).get("title") or mt)
            for mt in merged_mtypes[:2]
        ]
        vendors.append(
            _make_vendor_descriptor(
                vendor_key="primary",
                vendor_kind="primary",
                merchant_types=merged_mtypes,
                display_name=eff_name or str(first_arch.get("title") or "Shop"),
                subtitle=" • ".join(subtitle_titles),
                emoji=str(first_arch.get("emoji") or "🛍️"),
                clerk=clerk,
                shift_label=s_lbl,
                hours_summary=h_sum,
                is_open=is_open,
                closed_reason="" if is_open else reason,
                closed_message="" if is_open else msg,
                commerce_tier=resolve_venue_commerce_tier(
                    eff_node,
                    location_str=eff_loc,
                    scen_key=eff_scen,
                    merchant_types=merged_mtypes,
                    is_faction_hq=bool(hq_fac is not None and is_hq_qm_node),
                    is_spirit_enclave=is_spirit,
                ),
                in_person_only=any(bool((MERCHANT_ARCHETYPES.get(mt) or {}).get("in_person_only")) for mt in merged_mtypes) or is_spirit,
                is_multi_stall=False,
                faction_id=str((hq_fac or {}).get("faction_id") or "") if is_hq_qm_node else "",
                faction_archetype=fac_arch if is_hq_qm_node else "",
            )
        )

    # 5. Co-located Roaming / Pivoted Vendors (`roamer:<npc_id>`)
    roamer_hits: list[tuple[dict[str, Any], str, list[str]]] = []
    if sid > 0:
        roamer_hits = _collect_shared_hub_vendors(
            sid,
            eff_nid,
            eff_loc,
            eff_scen,
            eff_day,
            eff_min,
            merchant_type="",
            node=eff_node,
            session=eff_session,
            calendar_ctx=cal_ctx,
            exclude_names=frozenset(seen_clerk_keys),
        )
    else:
        node_name_low = eff_name.lower()
        loc_low = eff_loc.lower()
        excluded_venue = any(bad in node_name_low or bad in loc_low for bad in ROAMER_EXCLUDE_KEYWORDS)
        for cand in eff_roster:
            if not _is_active_roster_row(cand):
                continue
            r_origin = str(cand.get("origin") or "").strip().lower()
            r_shift = str(cand.get("shift_profile") or "").strip().lower()
            if r_origin != "roaming_merchant" and r_shift != "street_vendor":
                continue
            _, shift_res, ov_reason, _ = resolve_anchor_effective_node(
                cand,
                current_day=eff_day,
                current_minute=eff_min,
                scen_key=eff_scen,
                session_id=None,
                calendar_ctx=cal_ctx,
            )
            if not shift_res[0] or str(shift_res[1] or "") != eff_nid:
                continue
            if excluded_venue and ov_reason not in ("storm_shelter", "winter_seasonal_pivot", "festival_hub"):
                continue
            roamer_hits.append((dict(cand), str(ov_reason or ""), _extract_vendor_archetypes(cand) or ["general_merchant"]))

    present_names: set[str] = set()
    for npc in (eff_session.get("current_npcs") or ()):
        if isinstance(npc, Mapping):
            nm = str(npc.get("name") or "").strip().lower()
            if nm:
                present_names.add(nm)
        elif isinstance(npc, str) and npc.strip():
            present_names.add(npc.strip().lower())

    for roamer_row, _ov_reason, r_archs in roamer_hits:
        r_nid = str(roamer_row.get("npc_id") or "").strip()
        r_name = str(roamer_row.get("name") or "Traveling Merchant").strip()
        if r_nid.lower() in seen_clerk_keys or r_name.lower() in seen_clerk_keys:
            continue
        if not vendors and present_names and r_name.lower() not in present_names:
            continue
        r_basic = roamer_row.get("basic_info") if isinstance(roamer_row.get("basic_info"), Mapping) else {}
        r_mtypes = list(r_archs or ["general_merchant"])
        first_arch = MERCHANT_ARCHETYPES.get(r_mtypes[0]) or {}
        r_shift = str(roamer_row.get("shift_profile") or "roaming_merchant").strip().lower()
        s_lbl, h_sum = _format_shift_hours(r_shift, nocturnal=bool(r_basic.get("nocturnal")))
        vendors.append(
            _make_vendor_descriptor(
                vendor_key=f"roamer:{r_nid or r_name.lower().replace(' ', '_')}",
                vendor_kind="roamer",
                merchant_types=r_mtypes,
                display_name=r_name,
                subtitle=str(first_arch.get("title") or "Traveling Merchant"),
                emoji=str(first_arch.get("emoji") or "🧳"),
                clerk=roamer_row,
                shift_label=s_lbl,
                hours_summary=h_sum,
                is_open=True,
                closed_reason="",
                closed_message="",
                commerce_tier=resolve_venue_commerce_tier(
                    eff_node, location_str=eff_loc, scen_key=eff_scen, merchant_types=r_mtypes
                ),
                in_person_only=True,
                is_multi_stall=False,
            )
        )

    # 6. Faction HQ Quartermaster (`faction:<id>` / `faction:<id>:monastic_daily`)
    if hq_fac is not None and is_hq_qm_node and sid > 0:
        from mechanics.social.factions.factions_access import validate_faction_hq_action_access

        hq_ok, _hq_err, _ = validate_faction_hq_action_access(
            sid, user_id, hq_fac, "quartermaster", session=eff_session
        )
        if hq_ok:
            fid = str(hq_fac.get("faction_id") or "").strip()
            fac_name = str(hq_fac.get("name") or "Faction HQ").strip()
            is_monastic = fac_arch == "monastic_order"
            v_key = f"faction:{fid}:monastic_daily" if is_monastic else f"faction:{fid}"
            if not any(v.vendor_key == v_key for v in vendors):
                qm_mtypes = ("potion_merchant", "weapon_merchant", "armor_merchant") if not is_monastic else ("potion_merchant", "gift_merchant")
                vendors.append(
                    _make_vendor_descriptor(
                        vendor_key=v_key,
                        vendor_kind="quartermaster",
                        merchant_types=qm_mtypes,
                        display_name=f"{fac_name} Sacred Grants" if is_monastic else f"{fac_name} Quartermaster",
                        subtitle=fac_name,
                        emoji="⛩️" if is_monastic else "🏛️",
                        clerk=None,
                        shift_label="Order Access",
                        hours_summary="Open 24h",
                        is_open=True,
                        closed_reason="",
                        closed_message="",
                        commerce_tier="master",
                        in_person_only=True,
                        is_multi_stall=False,
                        faction_id=fid,
                        faction_archetype=fac_arch,
                    )
                )

    # 7. Active Pop-Up Festival Stall (`festival_stall`)
    if _has_visible_festival_stall_signal(sid, location_str=eff_loc, calendar_ctx=cal_ctx):
        fs_avail = evaluate_festival_stall_availability(eff_loc, lang, facility_node_id=eff_nid)
        if fs_avail is not None:
            fs_arch = MERCHANT_ARCHETYPES.get("festival_stall") or {}
            vendors.append(
                _make_vendor_descriptor(
                    vendor_key="festival_stall",
                    vendor_kind="festival",
                    merchant_types=("festival_stall",),
                    display_name=str(fs_arch.get("title") or "Seasonal & Festival Stall"),
                    subtitle=localization.get_seasonal_ui_label("festival_stall", lang),
                    emoji=str(fs_arch.get("emoji") or "🏮"),
                    clerk=fs_avail.get("staff_npc"),
                    shift_label="Festival",
                    hours_summary="Open 24h",
                    is_open=True,
                    closed_reason="",
                    closed_message="",
                    commerce_tier=resolve_venue_commerce_tier(
                        eff_node, location_str=eff_loc, scen_key=eff_scen, merchant_types=("festival_stall",)
                    ),
                    in_person_only=True,
                    is_multi_stall=False,
                )
            )

    return vendors


def _is_hidden_or_undiscovered_node(
    session_id: int,
    node: Mapping[str, Any],
    nodes_by_id: Mapping[str, Mapping[str, Any]],
) -> bool:
    nid = str(node.get("node_id") or "").strip()
    if not nid:
        return True
    if is_node_or_realm_hidden_in_memory(nid, nodes_by_id):
        return True
    if node.get("is_discovered") in (0, False):
        return True
    state = parse_node_state(node)
    if state.get("discovered") is False:
        return True
    if state.get("veil_village_key") and not state.get("discovered") and not state.get("veil_attuned"):
        return True
    if is_node_in_spirit_realm(session_id, nid, nodes_by_id=nodes_by_id) and state.get("is_hidden") is True:
        return True
    return False


def _evaluate_candidate_shop_summary(
    session_id: int,
    cand_node: Mapping[str, Any],
    *,
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    roster_rows: Sequence[Mapping[str, Any]],
    current_day: int,
    current_minute: int,
    scen_key: str,
    calendar_ctx: Any,
) -> dict[str, Any] | None:
    """Read-only evaluation of whether `cand_node` is a shop and its open/closed guide summary."""
    cid = str(cand_node.get("node_id") or "").strip()
    cname = str(cand_node.get("name") or "").strip()
    if not cid or not cname:
        return None
    cmeta = parse_node_state(cand_node)
    if cmeta.get("is_player_residence"):
        return None
    cat = str(cand_node.get("category") or "").strip().lower()
    if cat == "residential" and not (cmeta.get("has_shop") or cmeta.get("has_merchant_shop")):
        return None
    if str(cand_node.get("privacy_level") or "").strip().lower() == "private" and not (
        cmeta.get("has_shop") or cmeta.get("has_merchant_shop") or cmeta.get("is_minor_club_hq")
    ):
        return None

    ntype = str(cand_node.get("node_type") or "").strip().upper()
    if ntype == "ROOM" and get_node_space_role(cand_node) == "alcove" and not (
        cmeta.get("has_merchant_shop") or cmeta.get("has_shop") or cmeta.get("is_minor_club_hq")
    ):
        return None

    full_loc = _build_node_location_string(cand_node, nodes_by_id, cname)
    cand_staff = [
        dict(r)
        for r in roster_rows
        if str(r.get("workplace_node_id") or "").strip() == cid
        and str(r.get("origin") or "").strip().lower() != "roaming_merchant"
        and _extract_vendor_archetypes(r)
    ]
    is_spirit = cid in _SPIRIT_ALL_SHOP_NODE_IDS or is_node_in_spirit_realm(session_id, cid, nodes_by_id=nodes_by_id)
    is_kiosk = is_kiosk_location(full_loc, node=dict(cand_node))
    has_kw = location_has_merchant_shop(full_loc, scen_key=scen_key, node=dict(cand_node))
    profile = str(cmeta.get("venue_profile") or "").strip().lower()
    if profile == "none" and not (cmeta.get("has_shop") or cmeta.get("has_merchant_shop") or cand_staff):
        return None

    parent_for_bp = nodes_by_id.get(str(cand_node.get("parent_id") or "").strip())
    bp = resolve_node_slot_blueprint(cand_node, scen_key=scen_key, parent_node=parent_for_bp)
    bp_slots = [s for s in (bp.get("staff_slots") or ()) if isinstance(s, Mapping) and s.get("merchant_archetypes")]
    bp_explicit_merchant = bool(bp_slots and bp.get("source") == "explicit")
    is_commercial_facility = bool(
        ntype == "FACILITY"
        and cat == "commercial"
        and is_node_staffable(cand_node, scen_key=scen_key)
    )

    is_shop = bool(
        cand_staff
        or is_spirit
        or is_kiosk
        or cmeta.get("has_shop")
        or cmeta.get("has_merchant_shop")
        or cmeta.get("is_minor_club_hq")
        or has_kw
        or bp_explicit_merchant
        or is_commercial_facility
    )
    if not is_shop:
        return None

    loc_stores = get_available_merchant_types_for_location(full_loc, scen_key=scen_key, node=cand_node)
    mtypes: list[str] = []
    for s in cand_staff:
        for a in _extract_vendor_archetypes(s):
            if a not in mtypes:
                mtypes.append(a)
    if not mtypes:
        for s in bp_slots:
            for a in (s.get("merchant_archetypes") or ()):
                sa = str(a or "").strip()
                if sa and sa not in mtypes:
                    mtypes.append(sa)
    if not mtypes:
        mtypes = [str(s.get("type") or "").strip() for s in loc_stores if isinstance(s, Mapping) and s.get("type")]
    if not mtypes:
        mtypes = ["general_merchant"]

    first_arch = MERCHANT_ARCHETYPES.get(mtypes[0]) or {}
    specialty_label = str(first_arch.get("title") or "General Shop")
    emoji = str(first_arch.get("emoji") or "🛍️")

    if is_spirit or is_kiosk:
        return {
            "node_id": cid,
            "name": cname,
            "specialty_label": specialty_label,
            "emoji": emoji,
            "is_open": True,
            "status_label": "Open",
            "hours_summary": "Open 24h",
        }

    if cand_staff:
        is_open, reason, _msg, _clerk, _slbl, h_sum = _evaluate_staff_subset(
            session_id,
            cid,
            cand_node,
            cand_staff,
            session=None,
            scen_key=scen_key,
            current_day=current_day,
            current_minute=current_minute,
            calendar_ctx=calendar_ctx,
        )
        status_label = "Open" if is_open else ("Shuttered" if reason == "casualty_shuttered" else "Closed")
        return {
            "node_id": cid,
            "name": cname,
            "specialty_label": specialty_label,
            "emoji": emoji,
            "is_open": is_open,
            "status_label": status_label,
            "hours_summary": h_sum,
        }

    # Unseeded sibling node: read shift blueprint purely without mutating DB
    if bp_slots:
        pseudo_staff = [
            {
                "shift_profile": str(s.get("shift_profile") or "day"),
                "is_24h_station": bool(s.get("is_24h_station")),
                "staff_status": "active",
            }
            for s in bp_slots
        ]
        _slbl, h_sum = _summarize_staff_hours(pseudo_staff)
        safe_min = int(current_minute) % 1440
        is_open = False
        for ps in pseudo_staff:
            if ps["is_24h_station"]:
                is_open = True
                break
            prof = SHIFT_PROFILES.get(ps["shift_profile"]) or SHIFT_PROFILES.get("day") or {}
            for w_start, w_end in (prof.get("work_windows") or ()):
                if int(w_start) <= safe_min < int(w_end):
                    is_open = True
                    break
            if is_open:
                break
        return {
            "node_id": cid,
            "name": cname,
            "specialty_label": specialty_label,
            "emoji": emoji,
            "is_open": is_open,
            "status_label": "Open" if is_open else "Closed",
            "hours_summary": h_sum,
        }

    return {
        "node_id": cid,
        "name": cname,
        "specialty_label": specialty_label,
        "emoji": emoji,
        "is_open": True,
        "status_label": "Open",
        "hours_summary": "08:00–18:00",
    }


def resolve_nearby_district_shops(
    session_id: int,
    *,
    current_node: Mapping[str, Any] | None,
    world_nodes: Sequence[Mapping[str, Any]],
    roster_rows: Sequence[Mapping[str, Any]],
    current_day: int = 1,
    current_minute: int = 600,
    scen_key: str = "fantasy",
    lang: str = "en",
) -> list[dict[str, Any]]:
    """Return read-only nearby shop directory entries (`building` rooms before `district` facilities), hiding hidden/veiled nodes."""
    if not isinstance(current_node, Mapping):
        return []
    curr_nid = str(current_node.get("node_id") or "").strip()
    if not curr_nid:
        return []

    sid = int(session_id or 0)
    eff_scen = str(scen_key or "fantasy").strip() or "fantasy"
    eff_day = max(1, int(current_day or 1))
    eff_min = int(600 if current_minute is None else current_minute) % 1440

    nodes_by_id: dict[str, dict[str, Any]] = {
        str(n.get("node_id") or ""): dict(n)
        for n in (world_nodes or ())
        if isinstance(n, Mapping) and n.get("node_id")
    }
    nodes_by_id.setdefault(curr_nid, dict(current_node))
    eff_roster = list(roster_rows or ())

    cal_ctx = build_calendar_schedule_context(
        sid,
        eff_scen,
        eff_day,
        eff_min,
        nodes_by_id=nodes_by_id,
        roster_rows=eff_roster,
        include_birthdays=False,
        lang=lang,
    )

    roles = get_node_hierarchy_roles_in_memory(curr_nid, nodes_by_id)
    curr_ntype = str(current_node.get("node_type") or "").strip().upper()
    facility_node = roles.get("facility")
    zone_node = roles.get("zone")
    facility_id = str((facility_node or {}).get("node_id") or "").strip()
    facility_name = str((facility_node or {}).get("name") or "").strip()
    zone_id = str((zone_node or {}).get("node_id") or "").strip()
    zone_name = str((zone_node or {}).get("name") or "").strip()

    entries: list[dict[str, Any]] = []
    seen_ids: set[str] = {curr_nid}

    # 1. Sibling shop ROOMs inside the same Facility (when standing inside a ROOM)
    if curr_ntype == "ROOM" and facility_id:
        group_lbl = f"Inside {facility_name}" if facility_name else "Inside Building"
        for cand in nodes_by_id.values():
            cid = str(cand.get("node_id") or "").strip()
            if not cid or cid in seen_ids or cid == facility_id:
                continue
            if str(cand.get("node_type") or "").strip().upper() != "ROOM":
                continue
            cand_roles = get_node_hierarchy_roles_in_memory(cid, nodes_by_id)
            cand_fac_id = str((cand_roles.get("facility") or {}).get("node_id") or cand.get("parent_id") or "").strip()
            if cand_fac_id != facility_id:
                continue
            if _is_hidden_or_undiscovered_node(sid, cand, nodes_by_id):
                continue
            summary = _evaluate_candidate_shop_summary(
                sid,
                cand,
                nodes_by_id=nodes_by_id,
                roster_rows=eff_roster,
                current_day=eff_day,
                current_minute=eff_min,
                scen_key=eff_scen,
                calendar_ctx=cal_ctx,
            )
            if summary is None:
                continue
            seen_ids.add(cid)
            entries.append(
                {
                    **summary,
                    "scope": "building",
                    "group_label": group_lbl,
                    "parent_name": facility_name,
                }
            )

    # 2. Sibling commercial Facilities in the current Zone
    if zone_id:
        if facility_id:
            seen_ids.add(facility_id)
        for cand in nodes_by_id.values():
            cid = str(cand.get("node_id") or "").strip()
            if not cid or cid in seen_ids:
                continue
            if str(cand.get("node_type") or "").strip().upper() != "FACILITY":
                continue
            cand_roles = get_node_hierarchy_roles_in_memory(cid, nodes_by_id)
            cand_zone_id = str((cand_roles.get("zone") or {}).get("node_id") or cand.get("parent_id") or "").strip()
            if cand_zone_id != zone_id:
                continue
            if _is_hidden_or_undiscovered_node(sid, cand, nodes_by_id):
                continue
            summary = _evaluate_candidate_shop_summary(
                sid,
                cand,
                nodes_by_id=nodes_by_id,
                roster_rows=eff_roster,
                current_day=eff_day,
                current_minute=eff_min,
                scen_key=eff_scen,
                calendar_ctx=cal_ctx,
            )
            if summary is None:
                continue
            seen_ids.add(cid)
            entries.append(
                {
                    **summary,
                    "scope": "district",
                    "group_label": zone_name or "District",
                    "parent_name": zone_name,
                }
            )

    entries.sort(
        key=lambda item: (
            0 if item["scope"] == "building" else 1,
            0 if item["is_open"] else 1,
            str(item["name"] or "").lower(),
        )
    )
    return entries


__all__ = [
    "CommerceTier",
    "MULTI_STALL_LEAF_KEYWORDS",
    "VendorDescriptor",
    "resolve_nearby_district_shops",
    "resolve_node_vendors",
    "resolve_venue_commerce_tier",
]
