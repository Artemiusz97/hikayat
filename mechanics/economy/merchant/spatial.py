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
    get_available_merchant_types_for_location, get_node_hierarchy_roles_in_memory,
    is_node_in_spirit_realm, is_node_or_realm_hidden_in_memory, location_has_merchant_shop,
)
from mechanics.world.locations.realms import format_tiered_location_in_memory
from mechanics.world.locations.room_tree import get_node_space_role
from mechanics.world.presence.anchor_schedule import (
    SHIFT_PROFILES, is_npc_on_active_shift, resolve_anchor_effective_node, resolve_counter_clerk_handoff,
)
from mechanics.world.presence.calendar_schedule_ctx import build_calendar_schedule_context, is_winter_season
from mechanics.world.venues.slot_resolver import resolve_node_slot_blueprint
from mechanics.world.venues.venue_seeder import (
    _check_hq_requisition_counter_access, _check_world_event_market_bypass, _collect_shared_hub_vendors,
    _evaluate_school_club_shop, _extract_vendor_archetypes, _resolve_hq_faction_for_slot,
    ensure_venue_staff_seeded, evaluate_shop_staff_availability,
)
from mechanics.world.venues.venue_templates import (
    FESTIVAL_EVENT_SUBTYPES, ROAMER_EXCLUDE_KEYWORDS, is_civic_or_multi_wing_hub_node,
    is_kiosk_location, is_node_staffable, parse_node_state,
)

from .catalog import (
    MERCHANT_ARCHETYPES, SPIRIT_COURT_MERCHANT_HOME_COURT, evaluate_festival_stall_availability,
    is_lantern_tide, is_private_merchant_location,
)

CommerceTier = Literal["local", "town", "master"]

MULTI_STALL_LEAF_KEYWORDS: tuple[str, ...] = (
    "grand bazaar", "central market", "night market", "shopping mall",
    "concourse", "neon arcade", "pasar malam", "harbor market", "starport concourse",
)

_SPIRIT_NIGHT_MARKET_IDS: frozenset[str] = frozenset({
    "loc_crossroads_night_market", "sub_crossroads_bazaar_walk", "sub_crossroads_kitsune_alley",
    "sub_crossroads_bunian_arcade", "sub_crossroads_curio_arcade",
})
_SPIRIT_SHOP_IDS: frozenset[str] = _SPIRIT_NIGHT_MARKET_IDS | frozenset({
    "sub_kitsune_curio_shop", "sub_bunian_artisan_hall", "sub_ghoul_curio_morgue",
})
_MULTI_STALL_PROFILES: frozenset[str] = frozenset({"plaza_commons", "theme_park_midway"})
_MASTER_PROFILES: frozenset[str] = frozenset({
    "agency_armory", "agency_outfitter", "agency_medbay", "agency_canteen", "guild_hall",
    "spirit_market_stall", "spirit_craft_hall", "spirit_inn_onsen", "shrine_sanctuary", "upscale_lounge",
})
_LOCAL_PROFILES: frozenset[str] = frozenset({
    "convenience_konbini", "school_cafeteria", "school_infirmary", "ranger_outpost", "laundromat", "general_shop",
})
_TOWN_PROFILES: frozenset[str] = frozenset({
    "cafe", "bakery", "arcade", "gift_shop", "restaurant", "bar_nightlife", "tavern_inn",
    "apothecary_curio", "black_market", "clinic_hospital", "plaza_commons", "fashion_boutique",
    "onsen_teahouse", "theme_park_midway", "parlor_teahouse",
})
_MASTER_MERCHANTS: frozenset[str] = frozenset({
    "brand_clothes_merchant", "magic_merchant", "spellbook_merchant",
    "kitsune_spirit_merchant", "bunian_pusaka_merchant", "bazaar_empu_pusaka_stall",
    "bazaar_inari_ofuda_stall", "bazaar_songket_silk_stall", "bazaar_kagura_mask_stall",
})
_DEDICATED_HQ_IDS: frozenset[str] = frozenset({
    "loc_et_main_sanctuary", "loc_cult_sanctum_hq", "loc_clandestine_syndicate_hq",
    "loc_private_hq_1", "loc_private_hq_2",
})
_MASTER_LOC_RE = re.compile(
    r"\b(?:capital|guild\s+hq|headquarters|hq|master|royal|grand|atelier|luxury\s+boutique|"
    r"shrine|temple|sanctum|containment|r&d|ordnance|syndicate|black-bag|vault|citadel|cathedral)\b",
    flags=re.IGNORECASE,
)
_TOWN_LOC_RE = re.compile(
    r"\b(?:district|urban|commercial|mall|plaza|downtown|uptown|city|market|bazaar|avenue|arcade|boulevard|harbor|port)\b",
    flags=re.IGNORECASE,
)
_SHIFT_LABELS: dict[str, str] = {
    "day": "Day Shift", "evening": "Evening Shift", "night": "Night Shift",
    "rotating": "Split Shift", "student": "School Hours",
    "roaming_merchant": "Daytime Route", "street_vendor": "Street Stall",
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


@dataclass(frozen=True)
class _NodeCtx:
    sid: int
    eff_node: Mapping[str, Any]
    eff_nid: str
    eff_loc: str
    eff_name: str
    eff_day: int
    eff_min: int
    turn_number: int
    eff_scen: str
    lang: str
    eff_user_id: int | None
    eff_session: Mapping[str, Any]
    eff_roster: Sequence[Mapping[str, Any]]
    cal_ctx: Any
    is_spirit: bool
    hq_fac: Mapping[str, Any] | None
    fac_arch: str
    is_hq_qm_node: bool
    hq_access_ok: bool


def _fmt_min(minute: int) -> str:
    m = int(minute) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def _format_shift_hours(shift_profile: str, *, is_24h: bool = False, nocturnal: bool = False) -> tuple[str, str]:
    if is_24h:
        return "24/7", "Open 24h"
    sp = str(shift_profile or "day").strip().lower()
    if nocturnal and sp in ("street_vendor", "roaming_merchant"):
        return "Night Vendor", "19:00–03:00"
    windows = (SHIFT_PROFILES.get(sp) or SHIFT_PROFILES.get("day") or {}).get("work_windows") or ()
    if not windows:
        return _SHIFT_LABELS.get(sp, "Day Shift"), "08:00–18:00"
    if len(windows) == 2 and windows[0][1] == 1440 and windows[1][0] == 0:
        return _SHIFT_LABELS.get(sp, "Night Shift"), f"{_fmt_min(windows[0][0])}–{_fmt_min(windows[1][1])}"
    return _SHIFT_LABELS.get(sp, sp.title()), " & ".join(f"{_fmt_min(s)}–{_fmt_min(e)}" for s, e in windows)


def _summarize_staff_hours(staff_list: Sequence[Mapping[str, Any]]) -> tuple[str, str]:
    if not staff_list:
        return "Day Shift", "08:00–18:00"
    for row in staff_list:
        if bool(row.get("is_24h_station") or (row.get("basic_info") or {}).get("is_24h_station")):
            return "24/7", "Open 24h"
    shifts = list(dict.fromkeys(str(r.get("shift_profile") or (r.get("basic_info") or {}).get("shift_profile") or "day").strip().lower() for r in staff_list))
    if set(shifts) >= {"day", "evening", "night"}:
        return "All-Day", "Open 24h"
    if set(shifts) == {"day", "evening"}:
        return "Day & Evening", "08:00–23:00"
    return _format_shift_hours(shifts[0])


def _extract_leaf(node: Mapping[str, Any] | None, location_str: str) -> str:
    if isinstance(node, Mapping) and str(node.get("name") or "").strip():
        return str(node["name"]).strip()
    parts = [p.strip() for p in re.split(r"➔|->", str(location_str or "")) if p.strip()]
    return parts[-1] if parts else str(location_str or "").strip()


def _node_loc_str(node: Mapping[str, Any] | None, nodes_by_id: Mapping[str, Mapping[str, Any]], fallback: str = "") -> str:
    if isinstance(node, Mapping):
        nid = str(node.get("node_id") or "").strip()
        if nid and nid in nodes_by_id:
            built = format_tiered_location_in_memory(nid, nodes_by_id)
            if built:
                return built
        if str(node.get("name") or "").strip() and not fallback:
            return str(node["name"]).strip()
    return str(fallback or "").strip()

def _is_multi_stall(node: Mapping[str, Any] | None, *, location_str: str) -> bool:
    if not isinstance(node, Mapping):
        return any(kw in _extract_leaf(None, location_str).lower() for kw in MULTI_STALL_LEAF_KEYWORDS)
    nid, state = str(node.get("node_id") or "").strip(), parse_node_state(node)
    if state.get("is_multi_stall_hub") is not None:
        return bool(state["is_multi_stall_hub"])
    if nid in _SPIRIT_NIGHT_MARKET_IDS:
        return True
    if str(node.get("node_type") or "").strip().upper() == "ROOM":
        return False
    if str(state.get("venue_profile") or "").strip().lower() in _MULTI_STALL_PROFILES:
        return True
    return any(kw in _extract_leaf(node, location_str).lower() for kw in MULTI_STALL_LEAF_KEYWORDS)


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
    del scen_key
    state = parse_node_state(node)
    explicit = str(state.get("commerce_tier") or "").strip().lower()
    if explicit in ("local", "town", "master"):
        return explicit  # type: ignore[return-value]
    if is_faction_hq or is_spirit_enclave or str((node or {}).get("node_id") or "").strip() in _SPIRIT_SHOP_IDS:
        return "master"
    mtypes = [str(m or "").strip().lower() for m in merchant_types if str(m or "").strip()]
    leaf_low, profile = _extract_leaf(node, location_str).lower(), str(state.get("venue_profile") or "").strip().lower()
    if profile == "fashion_boutique":
        return "master" if ("brand_clothes_merchant" in mtypes or any(k in leaf_low for k in ("luxury", "atelier", "haute", "designer", "brand"))) else "town"
    if profile in _MASTER_PROFILES:
        return "master"
    if profile in _LOCAL_PROFILES:
        return "local"
    if profile in _TOWN_PROFILES:
        return "town"
    loc_combo = f"{location_str} {leaf_low}".strip()
    if any(mt in _MASTER_MERCHANTS for mt in mtypes) or _MASTER_LOC_RE.search(loc_combo):
        return "master"
    return "town" if _TOWN_LOC_RE.search(loc_combo) else "local"


def _is_active_row(row: Mapping[str, Any]) -> bool:
    if str(row.get("staff_status") or "active").strip().lower() != "active":
        return False
    b = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
    return not (row.get("is_deceased") or b.get("is_deceased") or row.get("alive") is False or b.get("alive") is False)


def _make_vendor(
    *, vendor_key: str, vendor_kind: str, merchant_types: Sequence[str], display_name: str,
    subtitle: str = "", emoji: str = "🛍️", clerk: Mapping[str, Any] | None = None,
    shift_label: str = "Day Shift", hours_summary: str = "08:00–18:00", is_open: bool = True,
    closed_reason: str = "", closed_message: str = "", commerce_tier: CommerceTier = "local",
    in_person_only: bool = False, is_multi_stall: bool = False, faction_id: str = "", faction_archetype: str = "",
) -> VendorDescriptor:
    mtypes = tuple(dict.fromkeys(str(m).strip() for m in merchant_types if str(m or "").strip())) or ("general_merchant",)
    cd = clerk if isinstance(clerk, Mapping) else {}
    court = next((SPIRIT_COURT_MERCHANT_HOME_COURT[m] for m in mtypes if m in SPIRIT_COURT_MERCHANT_HOME_COURT), "")
    return VendorDescriptor(
        vendor_key=vendor_key, vendor_kind=vendor_kind, merchant_types=mtypes, primary_merchant_type=mtypes[0],
        display_name=display_name, subtitle=subtitle, emoji=emoji,
        clerk_npc_id=str(cd.get("npc_id") or ""), clerk_name=str(cd.get("name") or ""), clerk_role=str(cd.get("role") or ""),
        shift_label=shift_label, hours_summary=hours_summary, is_open=bool(is_open),
        closed_reason="" if is_open else str(closed_reason or ""), closed_message="" if is_open else str(closed_message or ""),
        commerce_tier=commerce_tier, in_person_only=bool(in_person_only), is_multi_stall=bool(is_multi_stall),
        home_spirit_court=court, faction_id=str(faction_id or ""), faction_archetype=str(faction_archetype or ""),
    )


def _resolve_service_node(
    sid: int, current_node: Mapping[str, Any], nodes_by_id: Mapping[str, Mapping[str, Any]],
    roster_rows: Sequence[Mapping[str, Any]], loc_str: str, scen_key: str,
) -> tuple[Mapping[str, Any], bool]:
    curr_nid, curr_meta = str(current_node.get("node_id") or "").strip(), parse_node_state(current_node)
    if curr_meta.get("is_player_residence"):
        return current_node, True
    if str(current_node.get("node_type") or "").strip().upper() != "ROOM":
        return current_node, False
    pid = str(current_node.get("parent_id") or "").strip()
    parent = nodes_by_id.get(pid) or (db.get_world_node(session_id=sid, node_id=pid) if sid > 0 and pid else None)
    if get_node_space_role(current_node) == "alcove":
        if curr_meta.get("allow_parent_service") is not True and not any(curr_meta.get(k) for k in ("has_merchant_shop", "is_minor_club_hq", "is_faction_hq")):
            return current_node, True
        return (parent, False) if isinstance(parent, Mapping) else (current_node, False)
    is_priv = bool(curr_meta.get("is_discreet")) or str(current_node.get("privacy_level") or "").strip().lower() in ("private", "discreet", "semi_private")
    explicit = any(curr_meta.get(k) for k in ("has_merchant_shop", "has_shop", "is_minor_club_hq", "is_faction_hq"))
    full_loc = _node_loc_str(current_node, nodes_by_id, loc_str)
    has_kw = bool(full_loc and location_has_merchant_shop(full_loc, scen_key=scen_key, node=dict(current_node)))
    has_own = any(str(r.get("workplace_node_id") or "").strip() == curr_nid and str(r.get("origin") or "").strip().lower() != "roaming_merchant" for r in roster_rows)
    if not explicit and (is_priv or not has_kw) and not has_own:
        return current_node, True
    if (
        not has_own and isinstance(parent, Mapping) and str(parent.get("node_type") or "").strip().upper() == "FACILITY"
        and not is_civic_or_multi_wing_hub_node(parent, scen_key) and is_node_staffable(parent, scen_key)
        and (str(parent.get("category") or "").strip().lower() == "commercial" or location_has_merchant_shop(str(parent.get("name") or ""), scen_key=scen_key))
    ):
        return parent, False
    return current_node, False


def _shift_covers_minute(row: Mapping[str, Any], minute: int, day: int, scen_key: str, cal_ctx: Any, has_late: bool) -> bool:
    b = row.get("basic_info") if isinstance(row.get("basic_info"), Mapping) else {}
    if bool(row.get("is_24h_station") or b.get("is_24h_station")):
        return True
    if is_npc_on_active_shift({**row, "staff_status": "active"}, minute, current_day=day, scen_key=scen_key, session_id=None, calendar_ctx=cal_ctx, has_late_coworker=has_late)[0]:
        return True
    sp_key = str(row.get("shift_profile") or b.get("shift_profile") or "day").strip().lower()
    safe_min = int(minute) % 1440
    return any(int(s) <= safe_min < int(e) for s, e in ((SHIFT_PROFILES.get(sp_key) or SHIFT_PROFILES.get("day") or {}).get("work_windows") or ()))


def _eval_staff_subset(
    sid: int, node_id: str, staff: Sequence[Mapping[str, Any]], *, scen_key: str,
    day: int, minute: int, cal_ctx: Any, overlays: Sequence[Mapping[str, Any]] = (), event_bypass: Mapping[str, Any] | None = None,
) -> tuple[bool, str, str, dict[str, Any] | None, str, str]:
    s_lbl, h_sum = _summarize_staff_hours(staff)
    if event_bypass is not None:
        return True, "world_event_bypass", str(event_bypass.get("reason_message") or "Open-air festival stalls remain open."), dict(staff[0]) if staff else None, "Festival", "Open 24h"
    active = [dict(r) for r in staff if _is_active_row(r)]
    has_late = any(bool(s.get("is_24h_station") or (s.get("basic_info") or {}).get("is_24h_station")) or str(s.get("shift_profile") or (s.get("basic_info") or {}).get("shift_profile") or "").lower() in ("evening", "night", "rotating") for s in active)
    on_shift = [r for r in active for ok, sh_nid in (is_npc_on_active_shift(r, minute, current_day=day, scen_key=scen_key, session_id=sid if sid > 0 else None, calendar_ctx=cal_ctx, has_late_coworker=has_late),) if ok and (not sh_nid or sh_nid == node_id)]
    if on_shift or overlays:
        clerk, reason = resolve_counter_clerk_handoff(node_id, on_shift, list(overlays), current_day=day, current_minute=minute, scen_key=scen_key, session_id=sid if sid > 0 else None, calendar_ctx=cal_ctx)
        if clerk is not None and (on_shift or reason == "part_time_staff"):
            cb = clerk.get("basic_info") if isinstance(clerk.get("basic_info"), Mapping) else {}
            cs_lbl, ch_sum = _format_shift_hours(str(clerk.get("shift_profile") or cb.get("shift_profile") or "day"), is_24h=bool(clerk.get("is_24h_station") or cb.get("is_24h_station")))
            return True, reason, "", dict(clerk), cs_lbl, h_sum or ch_sum
    casualties = [dict(r) for r in staff if str(r.get("staff_status") or "active").strip().lower() != "active"]
    if casualties and (not active or any(_shift_covers_minute(c, minute, day, scen_key, cal_ctx, has_late) for c in casualties)):
        names = ", ".join(str(c.get("name") or "The proprietor") for c in casualties[:2])
        return False, "casualty_shuttered", f"Shutters bar the counter following {names}'s absence.", casualties[0], s_lbl, h_sum
    rep = active[0] if active else (dict(staff[0]) if staff else None)
    return False, "off_shift", f"Closed outside operating hours ({h_sum}).", rep, s_lbl, h_sum


def _eval_blueprint_hours(bp_slots: Sequence[Mapping[str, Any]], minute: int, *, event_bypass: Mapping[str, Any] | None = None) -> tuple[bool, str, str, str]:
    if event_bypass is not None:
        return True, "world_event_bypass", "Festival", "Open 24h"
    pseudo = [{"shift_profile": str(s.get("shift_profile") or "day"), "is_24h_station": bool(s.get("is_24h_station")), "staff_status": "active"} for s in bp_slots]
    s_lbl, h_sum = _summarize_staff_hours(pseudo)
    if not pseudo:
        return True, "active_staff", s_lbl, h_sum
    safe_min = int(minute) % 1440
    for ps in pseudo:
        if ps["is_24h_station"] or any(int(s) <= safe_min < int(e) for s, e in ((SHIFT_PROFILES.get(ps["shift_profile"]) or SHIFT_PROFILES.get("day") or {}).get("work_windows") or ())):
            return True, "active_staff", s_lbl, h_sum
    return False, "off_shift", s_lbl, h_sum


def _collect_overlays(roster: Sequence[Mapping[str, Any]], eff_nid: str, scen_key: str, slot_keys: set[str]) -> list[dict[str, Any]]:
    from mechanics.characters.rosters.town_roster import get_student_part_time_spec, remap_town_node_for_scenario

    out: list[dict[str, Any]] = []
    for cand in roster:
        if str(cand.get("origin") or "").strip().lower() != "campus_seed":
            continue
        b = cand.get("basic_info") if isinstance(cand.get("basic_info"), Mapping) else {}
        pt_skey = str(b.get("part_time_slot_key") or cand.get("part_time_slot_key") or "").strip()
        if pt_skey and slot_keys and pt_skey not in slot_keys:
            continue
        pt_nid = str(b.get("part_time_node_id") or cand.get("part_time_node_id") or "").strip() or str((get_student_part_time_spec(dict(cand)) or {}).get("venue_node_id") or "").strip()
        if pt_nid and remap_town_node_for_scenario(pt_nid, scen_key) == eff_nid:
            out.append(dict(cand))
    return out


def _resolve_special_vendors(ctx: _NodeCtx, loc_mtypes: list[str], has_shop_kw: bool, is_multi: bool) -> list[VendorDescriptor] | None:
    if ctx.eff_nid in _SPIRIT_SHOP_IDS:
        mtypes = loc_mtypes or ["crossroads_bazaar_merchant"]
        tier = resolve_venue_commerce_tier(ctx.eff_node, location_str=ctx.eff_loc, scen_key=ctx.eff_scen, merchant_types=mtypes, is_spirit_enclave=True)
        s_lbl = "Lantern-Tide" if is_lantern_tide(ctx.eff_min) else "24/7"
        if is_multi:
            return [_make_vendor(vendor_key=f"stall:{mt}", vendor_kind="stall", merchant_types=(mt,), display_name=str((MERCHANT_ARCHETYPES.get(mt) or {}).get("title") or mt), subtitle=ctx.eff_name or "Open 24h", emoji=str((MERCHANT_ARCHETYPES.get(mt) or {}).get("emoji") or "🏮"), shift_label=s_lbl, hours_summary="Open 24h", commerce_tier=tier, in_person_only=True, is_multi_stall=True) for mt in mtypes]
        first = MERCHANT_ARCHETYPES.get(mtypes[0]) or {}
        return [_make_vendor(vendor_key="primary", vendor_kind="primary", merchant_types=mtypes, display_name=ctx.eff_name or str(first.get("title") or "Spirit Sanctuary"), subtitle=str(first.get("title") or "Open 24h"), emoji=str(first.get("emoji") or "⛩️"), shift_label=s_lbl, hours_summary="Open 24h", commerce_tier=tier, in_person_only=True)]
    if is_kiosk_location(ctx.eff_loc, node=dict(ctx.eff_node)):
        mtypes = loc_mtypes or ["convenience_merchant"]
        first = MERCHANT_ARCHETYPES.get(mtypes[0]) or {}
        return [_make_vendor(vendor_key="primary", vendor_kind="primary", merchant_types=mtypes, display_name=ctx.eff_name or "Automated Kiosk", subtitle=str(first.get("title") or "Self-Service Terminal"), emoji=str(first.get("emoji") or "🏧"), shift_label="24/7", hours_summary="Open 24h", commerce_tier=resolve_venue_commerce_tier(ctx.eff_node, location_str=ctx.eff_loc, scen_key=ctx.eff_scen, merchant_types=mtypes))]
    club_dec = _evaluate_school_club_shop(sid=ctx.sid, eff_session=dict(ctx.eff_session), eff_scen=ctx.eff_scen, eff_loc=ctx.eff_loc, eff_min=ctx.eff_min, resolved_node_id=ctx.eff_nid, node=dict(ctx.eff_node), has_shop_keyword=has_shop_kw, calendar_ctx=ctx.cal_ctx)
    if club_dec is not None:
        mtypes = loc_mtypes or ["club_merchant"]
        first = MERCHANT_ARCHETYPES.get(mtypes[0]) or {}
        is_24h = "24" in str(club_dec.get("reason_message") or "") or ctx.eff_nid in ("loc_behind_gym_sheds", "loc_delinquent_boiler_den", "loc_nsfw_boutique")
        return [_make_vendor(
            vendor_key="primary", vendor_kind="primary", merchant_types=mtypes, display_name=ctx.eff_name or str(first.get("title") or "Club Quartermaster"),
            subtitle=str(first.get("title") or "Club Requisition"), emoji=str(first.get("emoji") or "🎒"), clerk=club_dec.get("staff_npc"),
            shift_label="24/7" if is_24h else "Campus Hours", hours_summary="Open 24h" if is_24h else "07:00–20:00",
            is_open=bool(club_dec.get("available")), closed_reason=str(club_dec.get("reason") or ""), closed_message=str(club_dec.get("reason_message") or ""),
            commerce_tier=resolve_venue_commerce_tier(ctx.eff_node, location_str=ctx.eff_loc, scen_key=ctx.eff_scen, merchant_types=mtypes, is_faction_hq=True),
            in_person_only=True, faction_id=str((ctx.hq_fac or {}).get("faction_id") or ""), faction_archetype=ctx.fac_arch,
        )]
    return None


def _resolve_multi_stalls(
    ctx: _NodeCtx, merchant_staff: Sequence[Mapping[str, Any]], bp_slots: Sequence[Mapping[str, Any]],
    loc_mtypes: list[str], is_comm: bool, event_bypass: Mapping[str, Any] | None,
) -> tuple[list[VendorDescriptor], set[str]]:
    stall_map: dict[str, list[dict[str, Any]]] = {}
    for s in merchant_staff:
        for arch in _extract_vendor_archetypes(s):
            stall_map.setdefault(arch, []).append(dict(s))
    if not stall_map and (is_comm or event_bypass is not None):
        bp_archs = [str(a).strip() for s in bp_slots for a in (s.get("merchant_archetypes") or ()) if str(a or "").strip()]
        for arch in (bp_archs or loc_mtypes or ["general_merchant"]):
            stall_map.setdefault(arch, [])

    out, seen_clerks = [], set()
    for arch, arch_staff in stall_map.items():
        arch_meta, clerk = MERCHANT_ARCHETYPES.get(arch) or {}, None
        if arch_staff:
            slot_keys = {str((s.get("basic_info") or {}).get("venue_slot_key") or "").split(":", 1)[-1].strip() for s in arch_staff if isinstance(s.get("basic_info"), Mapping) and (s.get("basic_info") or {}).get("venue_slot_key")}
            is_open, reason, msg, clerk, s_lbl, h_sum = _eval_staff_subset(ctx.sid, ctx.eff_nid, arch_staff, scen_key=ctx.eff_scen, day=ctx.eff_day, minute=ctx.eff_min, cal_ctx=ctx.cal_ctx, overlays=_collect_overlays(ctx.eff_roster, ctx.eff_nid, ctx.eff_scen, slot_keys), event_bypass=event_bypass)
            if not is_open and reason == "casualty_shuttered" and ctx.sid > 0:
                av = evaluate_shop_staff_availability(ctx.sid, location_str=ctx.eff_loc, facility_node_id=ctx.eff_nid, merchant_type=arch, scen_key=ctx.eff_scen, current_day=ctx.eff_day, current_minute=ctx.eff_min, turn_number=ctx.turn_number, session=ctx.eff_session, lang=ctx.lang, user_id=ctx.eff_user_id)
                if av.get("available"):
                    is_open, reason, msg = True, str(av.get("reason") or "replacement_hired"), ""
                    clerk = dict(av["staff_npc"]) if isinstance(av.get("staff_npc"), Mapping) else clerk
                elif av.get("reason"):
                    reason, msg = str(av["reason"]), str(av.get("reason_message") or msg)
        else:
            matching_bp = [s for s in bp_slots if arch in (s.get("merchant_archetypes") or ())] or list(bp_slots)
            is_open, reason, s_lbl, h_sum = _eval_blueprint_hours(matching_bp, ctx.eff_min, event_bypass=event_bypass)
            msg = "" if is_open else f"Closed outside operating hours ({h_sum})."
        if is_open and ctx.sid > 0 and ctx.hq_fac is not None:
            blk = _check_hq_requisition_counter_access(session_id=ctx.sid, node=ctx.eff_node, eff_session=ctx.eff_session, eff_scen=ctx.eff_scen, merchant_type=arch, result={"available": True, "reason": reason, "staff_npc": clerk, "facility_node_id": ctx.eff_nid, "open_merchant_archetypes": [arch]}, user_id=ctx.eff_user_id)
            if blk is not None:
                is_open, reason, msg = False, str(blk.get("reason") or "faction_access_denied"), str(blk.get("reason_message") or "")
        if isinstance(clerk, Mapping):
            seen_clerks.update(str(k).strip().lower() for k in (clerk.get("npc_id"), clerk.get("name")) if str(k or "").strip())
        out.append(_make_vendor(
            vendor_key=f"stall:{arch}", vendor_kind="stall", merchant_types=(arch,), display_name=str(arch_meta.get("title") or arch),
            subtitle=ctx.eff_name, emoji=str(arch_meta.get("emoji") or "🛍️"), clerk=clerk, shift_label=s_lbl, hours_summary=h_sum,
            is_open=is_open, closed_reason=reason, closed_message=msg,
            commerce_tier=resolve_venue_commerce_tier(ctx.eff_node, location_str=ctx.eff_loc, scen_key=ctx.eff_scen, merchant_types=(arch,), is_faction_hq=bool(ctx.hq_fac is not None and ctx.is_hq_qm_node), is_spirit_enclave=ctx.is_spirit),
            in_person_only=bool(arch_meta.get("in_person_only") or ctx.is_spirit), is_multi_stall=True,
            faction_id=str((ctx.hq_fac or {}).get("faction_id") or "") if ctx.is_hq_qm_node else "", faction_archetype=ctx.fac_arch if ctx.is_hq_qm_node else "",
        ))
    return out, seen_clerks


def _resolve_single_vendor(
    ctx: _NodeCtx, merchant_staff: Sequence[Mapping[str, Any]], bp_slots: Sequence[Mapping[str, Any]],
    loc_mtypes: list[str], event_bypass: Mapping[str, Any] | None,
) -> tuple[VendorDescriptor | None, set[str]]:
    seen_clerks: set[str] = set()
    if ctx.is_hq_qm_node and ctx.hq_fac is not None and not ctx.hq_access_ok:
        return None, seen_clerks

    clerk: dict[str, Any] | None = None
    if merchant_staff:
        slot_keys = {str((s.get("basic_info") or {}).get("venue_slot_key") or "").split(":", 1)[-1].strip() for s in merchant_staff if isinstance(s.get("basic_info"), Mapping) and (s.get("basic_info") or {}).get("venue_slot_key")}
        is_open, reason, msg, clerk, s_lbl, h_sum = _eval_staff_subset(ctx.sid, ctx.eff_nid, merchant_staff, scen_key=ctx.eff_scen, day=ctx.eff_day, minute=ctx.eff_min, cal_ctx=ctx.cal_ctx, overlays=_collect_overlays(ctx.eff_roster, ctx.eff_nid, ctx.eff_scen, slot_keys), event_bypass=event_bypass)
        if ctx.sid > 0:
            av = evaluate_shop_staff_availability(ctx.sid, location_str=ctx.eff_loc, facility_node_id=ctx.eff_nid, merchant_type="", scen_key=ctx.eff_scen, current_day=ctx.eff_day, current_minute=ctx.eff_min, turn_number=ctx.turn_number, session=ctx.eff_session, lang=ctx.lang, user_id=ctx.eff_user_id)
            av_reason = str(av.get("reason") or "")
            if av_reason != "no_merchant":
                is_open, reason = bool(av.get("available")), av_reason or reason
                msg = "" if is_open else str(av.get("reason_message") or msg)
                if isinstance(av.get("staff_npc"), Mapping):
                    clerk = dict(av["staff_npc"])
                elif is_open and av_reason == "world_event_bypass" and clerk is None:
                    clerk = dict(merchant_staff[0])
                if isinstance(clerk, Mapping) and is_open:
                    cb = clerk.get("basic_info") if isinstance(clerk.get("basic_info"), Mapping) else {}
                    s_lbl, h_sum = _format_shift_hours(str(clerk.get("shift_profile") or cb.get("shift_profile") or "day"), is_24h=bool(clerk.get("is_24h_station") or cb.get("is_24h_station")))
        pool = [s for s in merchant_staff if _is_active_row(s)] or list(merchant_staff)
        if isinstance(clerk, Mapping) and _extract_vendor_archetypes(clerk):
            pool = [clerk, *[s for s in pool if str(s.get("npc_id") or "") != str(clerk.get("npc_id") or "")]]
        merged_mtypes = list(dict.fromkeys(a for s in pool for a in _extract_vendor_archetypes(s))) or list(loc_mtypes or ["general_merchant"])
    else:
        is_open, reason, s_lbl, h_sum = _eval_blueprint_hours(bp_slots, ctx.eff_min, event_bypass=event_bypass)
        msg = "" if is_open else f"Closed outside operating hours ({h_sum})."
        bp_archs = [str(a).strip() for s in bp_slots for a in (s.get("merchant_archetypes") or ()) if str(a or "").strip()]
        merged_mtypes = list(dict.fromkeys(bp_archs)) or list(loc_mtypes or ["general_merchant"])

    if is_winter_season(ctx.cal_ctx) and ctx.eff_nid == "loc_seaside_cafe":
        is_open, reason, msg = False, "seasonal_closed", "The Seaside Beach Shack is boarded up for the winter off-season."
    if isinstance(clerk, Mapping):
        seen_clerks.update(str(k).strip().lower() for k in (clerk.get("npc_id"), clerk.get("name")) if str(k or "").strip())

    first_arch = MERCHANT_ARCHETYPES.get(merged_mtypes[0]) or {}
    is_qm = bool(ctx.is_hq_qm_node and ctx.hq_fac is not None)
    fid, fac_name = (str(ctx.hq_fac.get("faction_id") or ""), str(ctx.hq_fac.get("name") or "Faction HQ").strip()) if is_qm and ctx.hq_fac else ("", "")
    is_mon = bool(is_qm and ctx.fac_arch == "monastic_order")
    return _make_vendor(
        vendor_key=(f"faction:{fid}:monastic_daily" if is_mon else f"faction:{fid}") if is_qm else "primary",
        vendor_kind="quartermaster" if is_qm else "primary",
        merchant_types=merged_mtypes,
        display_name=(f"{fac_name} Sacred Grants" if is_mon else f"{fac_name} Quartermaster") if is_qm else (ctx.eff_name or str(first_arch.get("title") or "Shop")),
        subtitle=fac_name if is_qm else " • ".join(str((MERCHANT_ARCHETYPES.get(mt) or {}).get("title") or mt) for mt in merged_mtypes[:2]),
        emoji=("⛩️" if is_mon else "🏛️") if is_qm else str(first_arch.get("emoji") or "🛍️"),
        clerk=clerk, shift_label=s_lbl, hours_summary=h_sum, is_open=is_open, closed_reason=reason, closed_message=msg,
        commerce_tier="master" if is_qm else resolve_venue_commerce_tier(ctx.eff_node, location_str=ctx.eff_loc, scen_key=ctx.eff_scen, merchant_types=merged_mtypes, is_spirit_enclave=ctx.is_spirit),
        in_person_only=bool(is_qm or ctx.is_spirit or any(bool((MERCHANT_ARCHETYPES.get(mt) or {}).get("in_person_only")) for mt in merged_mtypes)),
        faction_id=fid, faction_archetype=ctx.fac_arch if is_qm else "",
    ), seen_clerks


def _resolve_roamers(ctx: _NodeCtx, seen_clerks: set[str], has_resident: bool) -> list[VendorDescriptor]:
    if ctx.sid > 0:
        hits = _collect_shared_hub_vendors(ctx.sid, ctx.eff_nid, ctx.eff_loc, ctx.eff_scen, ctx.eff_day, ctx.eff_min, merchant_type="", node=ctx.eff_node, session=ctx.eff_session, calendar_ctx=ctx.cal_ctx, exclude_names=frozenset(seen_clerks))
    else:
        hits, excluded = [], any(b in ctx.eff_name.lower() or b in ctx.eff_loc.lower() for b in ROAMER_EXCLUDE_KEYWORDS)
        for cand in ctx.eff_roster:
            if not _is_active_row(cand) or (str(cand.get("origin") or "").lower() != "roaming_merchant" and str(cand.get("shift_profile") or "").lower() != "street_vendor"):
                continue
            _, shift_res, ov_reason, _ = resolve_anchor_effective_node(cand, current_day=ctx.eff_day, current_minute=ctx.eff_min, scen_key=ctx.eff_scen, session_id=None, calendar_ctx=ctx.cal_ctx)
            if shift_res[0] and str(shift_res[1] or "") == ctx.eff_nid and (not excluded or ov_reason in ("storm_shelter", "winter_seasonal_pivot", "festival_hub")):
                hits.append((dict(cand), str(ov_reason or ""), _extract_vendor_archetypes(cand) or ["general_merchant"]))
    present = {str(n.get("name") if isinstance(n, Mapping) else n).strip().lower() for n in (ctx.eff_session.get("current_npcs") or ()) if (isinstance(n, Mapping) and n.get("name")) or (isinstance(n, str) and n.strip())}
    out: list[VendorDescriptor] = []
    for r_row, _ov, r_archs in hits:
        r_nid, r_name = str(r_row.get("npc_id") or "").strip(), str(r_row.get("name") or "Traveling Merchant").strip()
        if r_nid.lower() in seen_clerks or r_name.lower() in seen_clerks or (not has_resident and present and r_name.lower() not in present):
            continue
        r_mtypes = list(r_archs or ["general_merchant"])
        first = MERCHANT_ARCHETYPES.get(r_mtypes[0]) or {}
        s_lbl, h_sum = _format_shift_hours(str(r_row.get("shift_profile") or "roaming_merchant"), nocturnal=bool((r_row.get("basic_info") or {}).get("nocturnal")))
        out.append(_make_vendor(
            vendor_key=f"roamer:{r_nid or r_name.lower().replace(' ', '_')}", vendor_kind="roamer", merchant_types=r_mtypes,
            display_name=r_name, subtitle=str(first.get("title") or "Traveling Merchant"), emoji=str(first.get("emoji") or "🧳"),
            clerk=r_row, shift_label=s_lbl, hours_summary=h_sum, in_person_only=True,
            commerce_tier=resolve_venue_commerce_tier(ctx.eff_node, location_str=ctx.eff_loc, scen_key=ctx.eff_scen, merchant_types=r_mtypes),
        ))
    return out


def _has_festival_signal(sid: int, loc: str, cal_ctx: Any) -> bool:
    if is_private_merchant_location(loc) or getattr(cal_ctx, "is_temporal_stasis", False):
        return False
    if any(getattr(cal_ctx, k, False) for k in ("has_landmark_festival", "festival_titles", "hub_festivals", "is_festival_eve", "eve_festival_ids")):
        return True
    if sid > 0:
        for ev in (db.get_world_events(sid, entity_type="macro_event", include_hidden=False, statuses=("active",)) or ()):
            if isinstance(ev, Mapping):
                mods = ev.get("modifiers") if isinstance(ev.get("modifiers"), Mapping) else {}
                if str(ev.get("event_subtype") or "").strip().lower() in FESTIVAL_EVENT_SUBTYPES or mods.get("open_market") or mods.get("festival"):
                    return True
    return False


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
    eff_day, eff_min = max(1, int(current_day or eff_session.get("current_day") or 1)), int(600 if current_minute is None else current_minute) % 1440
    eff_user_id = user_id if user_id is not None else eff_session.get("host_user_id")

    nodes_by_id = {str(n["node_id"]): dict(n) for n in (world_nodes or ()) if isinstance(n, Mapping) and n.get("node_id")}
    eff_current = dict(current_node) if isinstance(current_node, Mapping) else None
    if eff_current is None:
        hint = str(eff_session.get("current_node_id") or "").strip()
        eff_current = nodes_by_id.get(hint) or (dict(db.get_world_node(sid, hint)) if hint and sid > 0 and isinstance(db.get_world_node(sid, hint), Mapping) else None)
    if eff_current is not None and eff_current.get("node_id"):
        nodes_by_id.setdefault(str(eff_current["node_id"]), eff_current)

    loc_str = str(eff_session.get("current_location") or "").strip() or _node_loc_str(eff_current, nodes_by_id)
    if eff_current is None:
        if nodes_by_id or not loc_str or not location_has_merchant_shop(loc_str, scen_key=eff_scen):
            return []
        stores = get_available_merchant_types_for_location(loc_str, scen_key=eff_scen)
        mtypes = tuple(s["type"] for s in stores if s.get("type")) or ("general_merchant",)
        tier = resolve_venue_commerce_tier(None, location_str=loc_str, scen_key=eff_scen, merchant_types=mtypes)
        if _is_multi_stall(None, location_str=loc_str):
            return [_make_vendor(vendor_key=f"stall:{mt}", vendor_kind="stall", merchant_types=(mt,), display_name=str((MERCHANT_ARCHETYPES.get(mt) or {}).get("title") or mt), subtitle=_extract_leaf(None, loc_str), emoji=str((MERCHANT_ARCHETYPES.get(mt) or {}).get("emoji") or "🛍️"), commerce_tier=tier, in_person_only=bool((MERCHANT_ARCHETYPES.get(mt) or {}).get("in_person_only")), is_multi_stall=True) for mt in mtypes]
        first = MERCHANT_ARCHETYPES.get(mtypes[0]) or {}
        return [_make_vendor(vendor_key="primary", vendor_kind="primary", merchant_types=mtypes, display_name=_extract_leaf(None, loc_str) or str(first.get("title") or "Shop"), subtitle=str(first.get("title") or "Merchant"), emoji=str(first.get("emoji") or "🛍️"), commerce_tier=tier, in_person_only=any(bool((MERCHANT_ARCHETYPES.get(m) or {}).get("in_person_only")) for m in mtypes))]

    eff_roster = list(roster_rows or ()) or (db.get_world_roster(sid, include_legacy_rosters=False) or [] if sid > 0 else [])
    eff_node, is_blocked = _resolve_service_node(sid, eff_current, nodes_by_id, eff_roster, loc_str, eff_scen)
    if is_blocked:
        return []

    eff_nid = str(eff_node.get("node_id") or "").strip()
    eff_loc = _node_loc_str(eff_node, nodes_by_id, loc_str)
    eff_name, eff_meta = str(eff_node.get("name") or _extract_leaf(eff_node, eff_loc) or "").strip(), parse_node_state(eff_node)
    cal_ctx = build_calendar_schedule_context(sid, eff_scen, eff_day, eff_min, session=eff_session, nodes_by_id=nodes_by_id, roster_rows=eff_roster, include_birthdays=False, lang=lang)
    is_spirit = bool(eff_nid in _SPIRIT_SHOP_IDS or is_node_in_spirit_realm(sid, eff_nid, nodes_by_id=nodes_by_id))

    hq_fac, fac_arch = (None, "")
    from mechanics.social.factions.factions_access import (
        infer_anomalous_faction_archetype,
        validate_faction_hq_action_access,
    )
    if sid > 0:
        hq_fac = db.get_faction_by_hq(sid, eff_nid) or (db.get_faction_by_hq(sid, eff_loc) if eff_loc else None) or _resolve_hq_faction_for_slot(sid, eff_node, "@hq_faction")
        fac_arch = infer_anomalous_faction_archetype(hq_fac) if isinstance(hq_fac, dict) else ""

    workplace_staff = [dict(r) for r in eff_roster if str(r.get("workplace_node_id") or "").strip() == eff_nid and str(r.get("origin") or "").strip().lower() != "roaming_merchant"]
    if not workplace_staff and sid > 0 and is_node_staffable(eff_node, scen_key=eff_scen) and not db.is_in_readonly_uow():
        ensure_venue_staff_seeded(sid, eff_nid, scen_key=eff_scen, current_day=eff_day, turn_number=turn_number, session=eff_session)
        eff_roster = db.get_world_roster(sid, include_legacy_rosters=False) or eff_roster
        workplace_staff = [dict(r) for r in eff_roster if str(r.get("workplace_node_id") or "").strip() == eff_nid and str(r.get("origin") or "").strip().lower() != "roaming_merchant"]

    merchant_staff = [r for r in workplace_staff if _extract_vendor_archetypes(r)]
    bp = resolve_node_slot_blueprint(eff_node, scen_key=eff_scen, parent_node=nodes_by_id.get(str(eff_node.get("parent_id") or "").strip()))
    bp_slots = [s for s in (bp.get("staff_slots") or ()) if isinstance(s, Mapping) and s.get("merchant_archetypes")]
    has_fac_scope = any(str((s.get("basic_info") or {}).get("faction_scope") or "").strip() for s in merchant_staff) or any(str(s.get("faction_scope") or "").strip() for s in bp_slots)
    hq_nid = str((hq_fac or {}).get("hq_node_id") or "").strip()
    is_hq_qm = bool(
        isinstance(hq_fac, Mapping) and (
            (eff_nid and hq_nid and eff_nid == hq_nid and (not is_civic_or_multi_wing_hub_node(eff_node, eff_scen) or eff_nid in _DEDICATED_HQ_IDS or eff_meta.get("has_merchant_shop") or eff_meta.get("is_faction_hq")))
            or eff_meta.get("is_faction_hq") or eff_meta.get("has_quartermaster") or has_fac_scope
        )
    )
    hq_ok = validate_faction_hq_action_access(sid, eff_user_id, hq_fac, "quartermaster", session=eff_session)[0] if (hq_fac and is_hq_qm and sid > 0) else False

    ctx = _NodeCtx(
        sid=sid, eff_node=eff_node, eff_nid=eff_nid, eff_loc=eff_loc, eff_name=eff_name,
        eff_day=eff_day, eff_min=eff_min, turn_number=turn_number, eff_scen=eff_scen, lang=lang,
        eff_user_id=eff_user_id, eff_session=eff_session, eff_roster=eff_roster, cal_ctx=cal_ctx,
        is_spirit=is_spirit, hq_fac=hq_fac, fac_arch=fac_arch, is_hq_qm_node=is_hq_qm, hq_access_ok=hq_ok,
    )
    loc_mtypes = [str(s["type"]).strip() for s in get_available_merchant_types_for_location(eff_loc or eff_name, scen_key=eff_scen, node=eff_node) if isinstance(s, Mapping) and s.get("type")]
    has_shop_kw = bool((eff_name and location_has_merchant_shop(eff_name, scen_key=eff_scen, node=dict(eff_node))) or (eff_loc and location_has_merchant_shop(eff_loc, scen_key=eff_scen, node=dict(eff_node))) or eff_meta.get("has_shop") or eff_meta.get("has_merchant_shop"))
    is_multi = _is_multi_stall(eff_node, location_str=eff_loc)

    special = _resolve_special_vendors(ctx, loc_mtypes, has_shop_kw, is_multi)
    if special is not None:
        return special

    event_bypass = _check_world_event_market_bypass(sid, eff_nid, dict(eff_node), eff_loc, has_shop_kw, eff_scen)
    is_comm = bool(is_node_staffable(eff_node, scen_key=eff_scen) and (has_shop_kw or str(eff_node.get("category") or "").strip().lower() == "commercial" or eff_meta.get("has_shop") or eff_meta.get("has_merchant_shop") or (bp_slots and (bp.get("source") == "explicit" or bp.get("inherited_from")))))

    vendors, seen_clerks = ([], set())
    if is_multi:
        vendors, seen_clerks = _resolve_multi_stalls(ctx, merchant_staff, bp_slots, loc_mtypes, is_comm, event_bypass)
    elif merchant_staff or event_bypass is not None or is_comm:
        pv, seen_clerks = _resolve_single_vendor(ctx, merchant_staff, bp_slots, loc_mtypes, event_bypass)
        if pv is not None:
            vendors.append(pv)

    vendors.extend(_resolve_roamers(ctx, seen_clerks, has_resident=bool(vendors)))

    if hq_fac is not None and is_hq_qm and sid > 0 and hq_ok:
        fid, fac_name, is_mon = str(hq_fac.get("faction_id") or "").strip(), str(hq_fac.get("name") or "Faction HQ").strip(), fac_arch == "monastic_order"
        v_key = f"faction:{fid}:monastic_daily" if is_mon else f"faction:{fid}"
        if not any(v.vendor_key == v_key or v.vendor_kind == "quartermaster" for v in vendors):
            vendors.append(_make_vendor(
                vendor_key=v_key, vendor_kind="quartermaster",
                merchant_types=("potion_merchant", "gift_merchant") if is_mon else ("potion_merchant", "weapon_merchant", "armor_merchant"),
                display_name=f"{fac_name} Sacred Grants" if is_mon else f"{fac_name} Quartermaster",
                subtitle=fac_name, emoji="⛩️" if is_mon else "🏛️", shift_label="Order Access",
                hours_summary="Open 24h", commerce_tier="master", in_person_only=True, faction_id=fid, faction_archetype=fac_arch,
            ))

    if _has_festival_signal(sid, eff_loc, cal_ctx):
        fs_avail = evaluate_festival_stall_availability(eff_loc, lang, facility_node_id=eff_nid)
        if fs_avail is not None:
            fs_arch = MERCHANT_ARCHETYPES.get("festival_stall") or {}
            vendors.append(_make_vendor(
                vendor_key="festival_stall", vendor_kind="festival", merchant_types=("festival_stall",),
                display_name=str(fs_arch.get("title") or "Seasonal & Festival Stall"),
                subtitle=localization.get_seasonal_ui_label("festival_stall", lang),
                emoji=str(fs_arch.get("emoji") or "🏮"), clerk=fs_avail.get("staff_npc"),
                shift_label="Festival", hours_summary="Open 24h", in_person_only=True,
                commerce_tier=resolve_venue_commerce_tier(eff_node, location_str=eff_loc, scen_key=eff_scen, merchant_types=("festival_stall",)),
            ))
    return vendors


def _is_hidden_or_undiscovered(sid: int, node: Mapping[str, Any], nodes_by_id: Mapping[str, Mapping[str, Any]]) -> bool:
    nid = str(node.get("node_id") or "").strip()
    if not nid or is_node_or_realm_hidden_in_memory(nid, nodes_by_id) or node.get("is_discovered") in (0, False):
        return True
    state = parse_node_state(node)
    if state.get("discovered") is False or (state.get("veil_village_key") and not state.get("discovered") and not state.get("veil_attuned")):
        return True
    return bool(is_node_in_spirit_realm(sid, nid, nodes_by_id=nodes_by_id) and state.get("is_hidden") is True)


def _eval_nearby_shop_summary(
    sid: int, cand: Mapping[str, Any], *, nodes_by_id: Mapping[str, Mapping[str, Any]],
    roster: Sequence[Mapping[str, Any]], day: int, minute: int, scen_key: str, cal_ctx: Any,
) -> dict[str, Any] | None:
    cid, cname = str(cand.get("node_id") or "").strip(), str(cand.get("name") or "").strip()
    if not cid or not cname:
        return None
    cmeta, cat, ntype = parse_node_state(cand), str(cand.get("category") or "").strip().lower(), str(cand.get("node_type") or "").strip().upper()
    explicit = bool(cmeta.get("has_shop") or cmeta.get("has_merchant_shop") or cmeta.get("is_minor_club_hq"))
    if cmeta.get("is_player_residence") or (cat == "residential" and not explicit):
        return None
    if str(cand.get("privacy_level") or "").strip().lower() == "private" and not explicit:
        return None
    if ntype == "ROOM" and get_node_space_role(cand) == "alcove" and not explicit:
        return None

    full_loc = _node_loc_str(cand, nodes_by_id, cname)
    cand_staff = [dict(r) for r in roster if str(r.get("workplace_node_id") or "").strip() == cid and str(r.get("origin") or "").strip().lower() != "roaming_merchant" and _extract_vendor_archetypes(r)]
    if str(cmeta.get("venue_profile") or "").strip().lower() == "none" and not (cmeta.get("has_shop") or cmeta.get("has_merchant_shop") or cand_staff):
        return None

    is_spirit = cid in _SPIRIT_SHOP_IDS or is_node_in_spirit_realm(sid, cid, nodes_by_id=nodes_by_id)
    is_kiosk, has_kw = is_kiosk_location(full_loc, node=dict(cand)), location_has_merchant_shop(full_loc, scen_key=scen_key, node=dict(cand))
    bp = resolve_node_slot_blueprint(cand, scen_key=scen_key, parent_node=nodes_by_id.get(str(cand.get("parent_id") or "").strip()))
    bp_slots = [s for s in (bp.get("staff_slots") or ()) if isinstance(s, Mapping) and s.get("merchant_archetypes")]
    is_comm_fac = bool(ntype == "FACILITY" and cat == "commercial" and is_node_staffable(cand, scen_key=scen_key))
    if not (cand_staff or is_spirit or is_kiosk or explicit or has_kw or (bp_slots and bp.get("source") == "explicit") or is_comm_fac):
        return None

    mtypes = list(dict.fromkeys(a for s in cand_staff for a in _extract_vendor_archetypes(s))) or [str(a).strip() for s in bp_slots for a in (s.get("merchant_archetypes") or ()) if str(a or "").strip()]
    if not mtypes:
        mtypes = [str(s["type"]).strip() for s in get_available_merchant_types_for_location(full_loc, scen_key=scen_key, node=cand) if isinstance(s, Mapping) and s.get("type")]
    first = MERCHANT_ARCHETYPES.get(mtypes[0] if mtypes else "general_merchant") or {}
    base = {
        "node_id": cid, "name": cname, "specialty_label": str(first.get("title") or "General Shop"),
        "emoji": str(first.get("emoji") or "🛍️"), "merchant_types": list(mtypes),
    }
    if is_spirit or is_kiosk:
        return {**base, "is_open": True, "status_label": "Open", "hours_summary": "Open 24h"}
    if cand_staff:
        is_open, reason, _msg, _clerk, _slbl, h_sum = _eval_staff_subset(sid, cid, cand_staff, scen_key=scen_key, day=day, minute=minute, cal_ctx=cal_ctx)
        return {**base, "is_open": is_open, "status_label": "Open" if is_open else ("Shuttered" if reason == "casualty_shuttered" else "Closed"), "hours_summary": h_sum}
    if bp_slots:
        is_open, _reason, _slbl, h_sum = _eval_blueprint_hours(bp_slots, minute)
        return {**base, "is_open": is_open, "status_label": "Open" if is_open else "Closed", "hours_summary": h_sum}
    return {**base, "is_open": True, "status_label": "Open", "hours_summary": "08:00–18:00"}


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
    if not isinstance(current_node, Mapping) or not str(current_node.get("node_id") or "").strip():
        return []
    sid, eff_scen = int(session_id or 0), str(scen_key or "fantasy").strip() or "fantasy"
    eff_day, eff_min = max(1, int(current_day or 1)), int(600 if current_minute is None else current_minute) % 1440
    curr_nid = str(current_node["node_id"]).strip()

    nodes_by_id = {str(n["node_id"]): dict(n) for n in (world_nodes or ()) if isinstance(n, Mapping) and n.get("node_id")}
    nodes_by_id.setdefault(curr_nid, dict(current_node))
    eff_roster = list(roster_rows or ())
    cal_ctx = build_calendar_schedule_context(sid, eff_scen, eff_day, eff_min, nodes_by_id=nodes_by_id, roster_rows=eff_roster, include_birthdays=False, lang=lang)

    roles = get_node_hierarchy_roles_in_memory(curr_nid, nodes_by_id)
    fac_id, fac_name = str((roles.get("facility") or {}).get("node_id") or "").strip(), str((roles.get("facility") or {}).get("name") or "").strip()
    zone_id, zone_name = str((roles.get("zone") or {}).get("node_id") or "").strip(), str((roles.get("zone") or {}).get("name") or "").strip()
    entries: list[dict[str, Any]] = []
    seen_ids: set[str] = {curr_nid}

    def _collect(target_ntype: str, parent_role_key: str, target_parent_id: str, scope: str, group_lbl: str, parent_nm: str) -> None:
        if not target_parent_id:
            return
        for cand in nodes_by_id.values():
            cid = str(cand.get("node_id") or "").strip()
            if not cid or cid in seen_ids or str(cand.get("node_type") or "").strip().upper() != target_ntype:
                continue
            c_roles = get_node_hierarchy_roles_in_memory(cid, nodes_by_id)
            if str((c_roles.get(parent_role_key) or {}).get("node_id") or cand.get("parent_id") or "").strip() != target_parent_id or _is_hidden_or_undiscovered(sid, cand, nodes_by_id):
                continue
            summary = _eval_nearby_shop_summary(sid, cand, nodes_by_id=nodes_by_id, roster=eff_roster, day=eff_day, minute=eff_min, scen_key=eff_scen, cal_ctx=cal_ctx)
            if summary is not None:
                seen_ids.add(cid)
                entries.append({**summary, "scope": scope, "group_label": group_lbl, "parent_name": parent_nm})

    if str(current_node.get("node_type") or "").strip().upper() == "ROOM" and fac_id:
        _collect("ROOM", "facility", fac_id, "building", f"Inside {fac_name}" if fac_name else "Inside Building", fac_name)
        seen_ids.add(fac_id)
    _collect("FACILITY", "zone", zone_id, "district", zone_name or "District", zone_name)
    entries.sort(key=lambda item: (0 if item["scope"] == "building" else 1, 0 if item["is_open"] else 1, str(item["name"] or "").lower()))
    return entries


__all__ = ["CommerceTier", "MULTI_STALL_LEAF_KEYWORDS", "VendorDescriptor", "resolve_nearby_district_shops", "resolve_node_vendors", "resolve_venue_commerce_tier"]
