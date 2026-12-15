"""O(1) deterministic festival, winter off-season, festival-eve, morning-after, and storm shelter redirect helpers."""
from __future__ import annotations

import hashlib
import re
from typing import TYPE_CHECKING, Any, Mapping, Sequence

from mechanics.characters.rosters.roster_tags import npc_is_folklore_villager
from mechanics.world.calendar import compute_npc_birthday, is_scene_sheltered_or_indoor
from mechanics.world.events.modifiers import _is_essential_staff_role, is_node_locked_by_event
from mechanics.world.events.spirit_realm_events import infer_spirit_zone_for_node
from mechanics.world.locations.residence_fog import SHARED_ABSTRACT_RESIDENCE_NODE

if TYPE_CHECKING:
    from .calendar_schedule_ctx import CalendarScheduleContext

_HS_ZONE_ALIASES: dict[str, tuple[str, ...]] = {
    "zone_school_main": ("zone_school_main", "zone_school_campus", "bld_school_commons", "zone_school_commons", "zone_school_athletics", "zone_school_arts"),
    "zone_school_campus": ("zone_school_campus", "zone_school_main", "bld_school_commons", "zone_school_commons", "zone_school_athletics", "zone_school_arts"),
    "zone_seaside_beach": ("zone_seaside_beach", "zone_seaside_bay", "zone_sol_harbor_pier", "zone_downtown"),
    "zone_eastern_sanctuary": ("zone_eastern_sanctuary", "zone_recreational_park", "zone_downtown", "zone_sol_nightlife"),
    "zone_sol_harbor_pier": ("zone_sol_harbor_pier", "zone_seaside_bay", "zone_seaside_beach", "zone_downtown"),
    "zone_city_center": ("zone_city_center", "zone_downtown", "zone_sol_shopping_arcade"),
    "zone_sol_shopping_arcade": ("zone_sol_shopping_arcade", "zone_downtown", "zone_city_center"),
    "zone_sol_nightlife": ("zone_sol_nightlife", "zone_downtown"),
    "zone_downtown": ("zone_downtown", "zone_city_center", "zone_sol_shopping_arcade", "zone_sol_nightlife"),
    "zone_woods_reserve": ("zone_woods_reserve", "zone_recreational_park"),
    "zone_capital_city": ("zone_capital_city", "zone_capital_city_isekai", "zone_central_plains"),
    "zone_capital_city_isekai": ("zone_capital_city_isekai", "zone_capital_city"),
}

_RESIDENTIAL_PREFIXES: tuple[str, ...] = (
    "loc_player_house",
    "sub_player_bedroom",
    "fac_agency_residence",
    "fac_npc_res_",
    "sub_npc_res_",
    "sub_npc_ent_",
    "sub_npc_bed_",
    "loc_nsfw_",
    "loc_abandoned_",
)

_SHELTER_KW: tuple[str, ...] = (
    "cafe",
    "tavern",
    "inn",
    "lounge",
    "library",
    "common",
    "lobby",
    "sanctuary",
    "hall",
    "shop",
)

_PRIVATE_SHELTER_BASES: frozenset[str] = frozenset({
    SHARED_ABSTRACT_RESIDENCE_NODE,
    "loc_rival_academy_away",
    "loc_downtown_office_away",
})
_OUTDOOR_ATHLETICS_NODES: frozenset[str] = frozenset({
    "loc_sports_field",
    "loc_pool",
    "loc_behind_gym_sheds",
})
_ATHLETICS_STORM_TARGETS: tuple[str, ...] = (
    "loc_gymnasium",
    "loc_martial_arts_dojo",
    "loc_school_athletics",
)
_COMMERCIAL_STORM_HUBS: tuple[str, ...] = (
    "loc_downtown_shopping_arcade",
    "loc_cafe",
    "loc_city_square",
    "loc_sunken_plaza",
)
_COMMERCIAL_SHELTER_KW: tuple[str, ...] = (
    "arcade",
    "market",
    "bazaar",
    "cafe",
    "café",
    "shop",
    "store",
    "tavern",
    "inn",
    "saloon",
    "emporium",
    "roastery",
    "diner",
    "restaurant",
    "square",
)
_WINTER_MERCHANT_HUBS: tuple[str, ...] = (
    "loc_city_square",
    "loc_downtown_shopping_arcade",
    "loc_sunken_plaza",
    "loc_cafe",
    "loc_restaurant",
    "loc_harbor_fish_market",
)
_WINTER_LEISURE_HUBS: tuple[str, ...] = (
    "loc_cafe",
    "loc_restaurant",
    "loc_downtown_ramen_alley",
    "loc_city_square",
    "loc_uptown_roastery",
)
_WINTER_POOL_TARGETS: tuple[str, ...] = (
    "loc_gymnasium",
    "loc_school_athletics",
    "loc_martial_arts_dojo",
)
_AHS_EVE_TARGET_MAP: dict[str, tuple[str, ...]] = {
    "loc_sports_field": ("loc_sports_field", "loc_school_athletics", "loc_gymnasium"),
    "loc_gymnasium": ("loc_gymnasium", "loc_school_athletics"),
    "loc_courtyard": ("loc_courtyard", "loc_school_courtyard"),
    "loc_auditorium_stage": ("loc_auditorium_stage", "loc_drama_club_facility"),
}


def _canon_token(val: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(val or "").strip().lower()).strip("_")


def _npc_identity(npc: Mapping[str, Any]) -> str:
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    return str(
        npc.get("npc_key")
        or npc.get("npc_id")
        or npc.get("name")
        or basic.get("name")
        or ""
    ).strip().lower()


def _active_events_list(active_events: Any) -> list[dict[str, Any]]:
    if not active_events:
        return []
    if isinstance(active_events, Mapping):
        return [dict(e) for e in (active_events.get("active_macro_events") or ()) if isinstance(e, Mapping)]
    return [dict(e) for e in active_events if isinstance(e, Mapping)]


def _get_root_zone_id(ctx: CalendarScheduleContext, nid_str: str) -> str:
    clean_nid = str(nid_str or "").strip()
    if not clean_nid:
        return ""
    if clean_nid in ctx._root_zone_cache:
        return ctx._root_zone_cache[clean_nid]
    cur = clean_nid
    resolved = ""
    for _ in range(5):
        obj = ctx.nodes_by_id.get(cur)
        if not isinstance(obj, Mapping):
            break
        if str(obj.get("node_type") or "").upper() == "ZONE":
            resolved = str(obj.get("node_id") or "")
            break
        cur = str(obj.get("parent_id") or "")
        if not cur:
            break
    ctx._root_zone_cache[clean_nid] = resolved
    return resolved


def is_node_indoor(ctx: CalendarScheduleContext | None, node_id: str, location: str = "") -> bool:
    """Return True when ``node_id`` or ``location`` is sheltered/indoor."""
    nid = str(node_id or "").strip()
    loc = str(location or "").strip()
    if ctx is None:
        return bool(is_scene_sheltered_or_indoor(None, location=loc or nid))
    ckey = (nid, loc)
    if ckey in ctx._indoor_cache:
        return ctx._indoor_cache[ckey]
    node_obj = ctx.nodes_by_id.get(nid) if nid else None
    if isinstance(node_obj, Mapping):
        res = bool(
            is_scene_sheltered_or_indoor(
                None,
                current_node=node_obj,
                location=str(node_obj.get("name") or loc or nid),
            )
        )
    else:
        res = bool(is_scene_sheltered_or_indoor(None, location=loc or nid))
    ctx._indoor_cache[ckey] = res
    return res


def is_node_festival_hub_zone(ctx: CalendarScheduleContext | None, node_id: str, location: str = "") -> bool:
    """Return True when ``node_id`` belongs to an active festival's hub zone."""
    if ctx is None or ctx.is_temporal_stasis or not ctx.hub_festivals:
        return False
    nid = str(node_id or "").strip()
    low_nid = nid.lower()
    node_obj = ctx.nodes_by_id.get(nid) if nid else None
    p_id = str(node_obj.get("parent_id") or "").lower() if isinstance(node_obj, Mapping) else ""
    z_id = _get_root_zone_id(ctx, nid).lower() if nid else ""
    is_nid_spirit = bool(
        low_nid.startswith("zone_spirit_")
        or z_id.startswith("zone_spirit_")
        or (nid and infer_spirit_zone_for_node(nid))
    )

    for fest in ctx.hub_festivals:
        hints = [str(z).strip().lower() for z in (fest.get("hub_zone_hints") or ()) if str(z).strip()]
        rev_vk = str(fest.get("reveal_village_key") or "").strip().lower()
        is_spirit_fest = bool(
            rev_vk in ("kitsune", "bunian", "ghoul", "spirit_realm")
            or any(h.startswith("zone_spirit_") or "spirit_realm" in h for h in hints)
        )
        if is_nid_spirit != is_spirit_fest:
            continue
        for h in hints:
            for al in _HS_ZONE_ALIASES.get(h, (h,)):
                if nid and al in (z_id, p_id, low_nid):
                    return True
                if not nid and location:
                    loc_low = location.lower()
                    if any(tok in loc_low for tok in al.replace("zone_", "").split("_") if len(tok) >= 4):
                        return True
    return False


def is_npc_birthday_today(
    ctx: CalendarScheduleContext | None,
    npc: Mapping[str, Any],
    *,
    debug_reveal_all: bool = False,
) -> bool:
    """Return True if ``npc``'s birthday falls on ``ctx.calendar_date``."""
    if ctx is None or ctx.is_temporal_stasis or not isinstance(npc, Mapping):
        return False
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    for raw in (
        npc.get("npc_key"),
        npc.get("npc_id"),
        npc.get("name"),
        basic.get("name"),
    ):
        low = str(raw or "").strip().lower()
        if not low:
            continue
        if low in ctx.birthday_npc_keys or _canon_token(low) in ctx.birthday_npc_keys:
            return True
    if not debug_reveal_all:
        return False
    ident = str(npc.get("npc_key") or npc.get("npc_id") or npc.get("name") or basic.get("name") or "").strip()
    if not ident:
        return False
    bday = compute_npc_birthday(
        ctx.session_id,
        ident,
        season_length=ctx.season_length,
        birthday_seed=ctx.birthday_seed,
    )
    return (
        bday.get("season") == ctx.calendar_date.get("season")
        and int(bday.get("day_of_season") or 0) == int(ctx.calendar_date.get("day_of_season") or -1)
    )


def _get_festival_hub_candidates(
    ctx: CalendarScheduleContext,
    fest: Mapping[str, Any],
    *,
    is_spirit_npc: bool,
    events_list: Sequence[Mapping[str, Any]],
) -> list[str]:
    fest_id = str(fest.get("id") or "")
    cache_key = f"{fest_id}:{'spirit' if is_spirit_npc else 'mortal'}"
    if cache_key in ctx._hub_nodes_by_fest and not events_list:
        return ctx._hub_nodes_by_fest[cache_key]

    hints = [str(z).strip().lower() for z in (fest.get("hub_zone_hints") or ()) if str(z).strip()]
    expanded_hints: list[str] = []
    for h in hints:
        for al in _HS_ZONE_ALIASES.get(h, (h,)):
            if al not in expanded_hints:
                expanded_hints.append(al)

    cand_nodes: list[str] = []
    for h in expanded_hints:
        is_h_spirit = h.startswith("zone_spirit_") or bool(infer_spirit_zone_for_node(h))
        if is_spirit_npc != is_h_spirit:
            continue
        for nid, n_obj in ctx.nodes_by_id.items():
            if not isinstance(n_obj, Mapping):
                continue
            low_nid = nid.lower()
            ntype = str(n_obj.get("node_type") or "").upper()
            if not nid or ntype not in ("FACILITY", "ROOM"):
                continue
            if low_nid.startswith(_RESIDENTIAL_PREFIXES):
                continue
            if str(n_obj.get("access_tier") or "open").lower() != "open":
                continue
            if str(n_obj.get("privacy_level") or "").lower() == "private":
                continue
            z_id = _get_root_zone_id(ctx, nid).lower()
            p_id = str(n_obj.get("parent_id") or "").lower()
            if z_id == h or p_id == h or low_nid == h:
                if events_list and is_node_locked_by_event(
                    events_list,
                    nid,
                    safe_sanctuary_node_id=ctx.sanctuary_nid,
                ):
                    continue
                cand_nodes.append(nid)
        if cand_nodes:
            break

    if not events_list:
        ctx._hub_nodes_by_fest[cache_key] = cand_nodes
    return cand_nodes


def get_active_festival_hub_nodes(
    ctx: CalendarScheduleContext | None,
    *,
    indoor_only: bool = False,
    is_spirit_npc: bool = False,
    active_events: Any = None,
) -> list[str]:
    """Return deduplicated active festival hub nodes in priority order (optionally indoor-only)."""
    if ctx is None or ctx.is_temporal_stasis or not ctx.hub_festivals or not ctx.nodes_by_id:
        return []
    events_list = _active_events_list(active_events) or list(getattr(ctx, "active_events", ()) or ())
    out: list[str] = []
    seen: set[str] = set()
    for fest in ctx.hub_festivals:
        hints = [str(z).strip().lower() for z in (fest.get("hub_zone_hints") or ()) if str(z).strip()]
        rev_vk = str(fest.get("reveal_village_key") or "").strip().lower()
        is_spirit_fest = bool(
            rev_vk in ("kitsune", "bunian", "ghoul", "spirit_realm")
            or any(h.startswith("zone_spirit_") or "spirit_realm" in h for h in hints)
        )
        if is_spirit_npc and not any(h.startswith("zone_spirit_") for h in hints) and not is_spirit_fest:
            continue
        if (not is_spirit_npc) and is_spirit_fest:
            continue
        cands = _get_festival_hub_candidates(
            ctx,
            fest,
            is_spirit_npc=is_spirit_npc,
            events_list=events_list,
        )
        for nid_c in cands:
            if not nid_c or nid_c in seen:
                continue
            if indoor_only and not is_node_indoor(ctx, nid_c):
                continue
            seen.add(nid_c)
            out.append(nid_c)
    return out


def resolve_calendar_festival_hub_with_ctx(
    ctx: CalendarScheduleContext | None,
    npc: Mapping[str, Any],
    base_sched_nid: str,
    *,
    active_events: Any = None,
) -> tuple[str, dict[str, Any] | None]:
    """Deterministically select a festival hub node for eligible NPCs in O(1) without DB calls."""
    if ctx is None or ctx.is_temporal_stasis or not ctx.hub_festivals or not isinstance(npc, Mapping):
        return "", None
    if not ctx.nodes_by_id:
        return "", None
    if _is_essential_staff_role(dict(npc)):
        return "", None
    if not (360 <= ctx.current_minute < 1320 or ctx.extended_hours_active_now):
        return "", None

    npc_ident = _npc_identity(npc)
    if not npc_ident:
        return "", None

    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    is_spirit_npc = bool(
        npc_is_folklore_villager(dict(npc))
        or str(npc.get("folklore_village") or basic.get("folklore_village") or "").strip().lower() in ("kitsune", "bunian", "ghoul", "crossroads")
        or infer_spirit_zone_for_node(str(npc.get("home_node_id") or basic.get("home_node_id") or ""))
        or infer_spirit_zone_for_node(str(base_sched_nid or ""))
    )

    events_list = _active_events_list(active_events) or list(getattr(ctx, "active_events", ()) or ())

    for fest in ctx.hub_festivals:
        hints = [str(z).strip().lower() for z in (fest.get("hub_zone_hints") or ()) if str(z).strip()]
        rev_vk = str(fest.get("reveal_village_key") or "").strip().lower()
        is_spirit_fest = bool(
            rev_vk in ("kitsune", "bunian", "ghoul", "spirit_realm")
            or any(h.startswith("zone_spirit_") or "spirit_realm" in h for h in hints)
        )
        if is_spirit_npc and not any(h.startswith("zone_spirit_") for h in hints) and not is_spirit_fest:
            continue
        if (not is_spirit_npc) and is_spirit_fest:
            continue

        pull_pct = int(fest.get("crowd_pull_pct") or 0)
        digest = hashlib.blake2b(
            f"fest_hub:{ctx.session_id}:{ctx.current_day}:{fest.get('id')}:{npc_ident}".encode(
                "utf-8", errors="replace"
            ),
            digest_size=8,
        ).digest()
        if (int.from_bytes(digest, "big") % 100) >= pull_pct:
            continue

        cand_nodes = _get_festival_hub_candidates(
            ctx,
            fest,
            is_spirit_npc=is_spirit_npc,
            events_list=events_list,
        )
        if not cand_nodes:
            continue

        eff_cands = cand_nodes
        if ctx.is_extreme_storm:
            eff_cands = [nid_c for nid_c in cand_nodes if is_node_indoor(ctx, nid_c)]
            if not eff_cands:
                continue

        pick_idx = int.from_bytes(
            hashlib.blake2b(f"fest_hub_pick:{fest.get('id')}:{npc_ident}".encode("utf-8"), digest_size=8).digest(),
            "big",
        ) % len(eff_cands)
        return eff_cands[pick_idx], dict(fest)

    return "", None


def _is_unlocked_open_node(
    ctx: CalendarScheduleContext,
    nid_str: str,
    events_list: Sequence[Mapping[str, Any]],
) -> bool:
    n_obj = ctx.nodes_by_id.get(nid_str)
    if not isinstance(n_obj, Mapping):
        return False
    if str(n_obj.get("access_tier") or "open").lower() != "open":
        return False
    if events_list and is_node_locked_by_event(
        events_list,
        nid_str,
        safe_sanctuary_node_id=ctx.sanctuary_nid,
    ):
        return False
    return True


def _is_unlocked_indoor_node(
    ctx: CalendarScheduleContext,
    nid_str: str,
    events_list: Sequence[Mapping[str, Any]],
) -> bool:
    if not _is_unlocked_open_node(ctx, nid_str, events_list):
        return False
    n_obj = ctx.nodes_by_id.get(nid_str)
    if not isinstance(n_obj, Mapping):
        return False
    return bool(is_node_indoor(ctx, nid_str, str(n_obj.get("name") or nid_str)))


def is_winter_season(ctx: CalendarScheduleContext | None) -> bool:
    """Return True when active context is in non-stasis Winter."""
    if ctx is None or ctx.is_temporal_stasis:
        return False
    return str(ctx.season or (ctx.calendar_date or {}).get("season") or "").strip().lower() == "winter"


def is_summer_season(ctx: CalendarScheduleContext | None) -> bool:
    """Return True when active context is in non-stasis Summer."""
    if ctx is None or ctx.is_temporal_stasis:
        return False
    return str(ctx.season or (ctx.calendar_date or {}).get("season") or "").strip().lower() == "summer"


def get_npc_morning_after_wake_shift(
    ctx: CalendarScheduleContext | None,
    npc: Mapping[str, Any] | None = None,
    *,
    on_rest_day: bool = False,
    is_player: bool = False,
    shift_profile: str = "",
) -> int:
    """Return +90m Morning-After wake shift strictly for non-essential off-duty/weekend/break NPCs."""
    if (
        is_player
        or ctx is None
        or ctx.is_temporal_stasis
        or not ctx.is_post_festival_morning_after
        or ctx.morning_after_wake_shift_min <= 0
    ):
        return 0
    rec = dict(npc) if isinstance(npc, Mapping) else {}
    basic = rec.get("basic_info") if isinstance(rec.get("basic_info"), Mapping) else {}
    if bool(rec.get("is_player") or basic.get("is_player")) or str(rec.get("actor_type") or "").strip().lower() == "player":
        return 0
    if bool(rec.get("is_24h_station") or basic.get("is_24h_station")):
        return 0
    if rec and _is_essential_staff_role(rec):
        return 0

    prof = str(shift_profile or rec.get("shift_profile") or basic.get("shift_profile") or "").strip().lower()
    is_nocturnal = bool(rec.get("nocturnal") or basic.get("nocturnal") or rec.get("is_nocturnal_shift") or basic.get("is_nocturnal_shift"))
    if prof == "night" or (prof == "street_vendor" and is_nocturnal):
        return 0

    shift_min = int(ctx.morning_after_wake_shift_min or 0)
    grade_low = str(rec.get("grade") or basic.get("grade") or "").strip().lower()
    origin_low = str(rec.get("origin") or basic.get("origin") or "").strip().lower()
    arch_low = str(rec.get("schedule_archetype") or basic.get("schedule_archetype") or "").strip().lower()
    is_weekend_day = ((max(1, int(ctx.current_day or 1)) - 1) % 7) in (5, 6)
    is_break_day = bool(ctx.campus_classes_suspended and not ctx.unlock_campus_weekend)

    is_student = bool(
        grade_low in ("freshman", "sophomore", "junior", "senior", "student")
        or (origin_low == "campus_seed" and grade_low != "staff")
        or prof == "student"
    )
    if is_student or (grade_low == "youth peer" and prof == "pedestrian"):
        return shift_min if (on_rest_day or is_weekend_day or is_break_day) else 0

    if prof == "pedestrian":
        return shift_min

    is_worker_arch = bool(
        arch_low.startswith(("day_merchant_", "konbini_day", "seaside_merchant", "police_day_", "transit_", "delivery_", "beach_", "lighthouse_", "recreational_park", "mountain_ranger"))
        or grade_low in ("faculty", "staff")
        or prof in ("day", "rotating", "roaming_merchant", "street_vendor")
    )
    if is_worker_arch:
        if on_rest_day or (grade_low in ("faculty", "staff") and (is_weekend_day or is_break_day)):
            return shift_min
        return 0

    if prof == "evening" or on_rest_day or is_weekend_day or is_break_day:
        return shift_min
    return 0


def _pick_open_hub(
    ctx: CalendarScheduleContext,
    preferred_ids: Sequence[str],
    events_list: Sequence[Mapping[str, Any]],
    *,
    excluded: frozenset[str] = frozenset(),
    allow_transit_open: frozenset[str] = frozenset(),
    default_when_no_nodes: str = "",
) -> str:
    if not ctx.nodes_by_id:
        return default_when_no_nodes
    for cand in preferred_ids:
        if cand in excluded or cand not in ctx.nodes_by_id:
            continue
        if cand in allow_transit_open:
            if _is_unlocked_open_node(ctx, cand, events_list):
                return cand
        elif _is_unlocked_indoor_node(ctx, cand, events_list):
            return cand
    return ""


def resolve_winter_coastal_pivot_node(
    ctx: CalendarScheduleContext | None,
    npc: Mapping[str, Any],
    base_sched_nid: str,
    *,
    is_merchant: bool = False,
    active_events: Any = None,
) -> str:
    """Pivot `loc_seaside_cafe` and `loc_pool` activity off seasonal closures in Winter."""
    if not is_winter_season(ctx):
        return ""
    base_nid = str(base_sched_nid or "").strip()
    if base_nid not in ("loc_seaside_cafe", "loc_pool"):
        return ""

    assert ctx is not None
    events_list = _active_events_list(active_events) or list(getattr(ctx, "active_events", ()) or ())

    if base_nid == "loc_pool":
        return _pick_open_hub(
            ctx,
            _WINTER_POOL_TARGETS,
            events_list,
            allow_transit_open=frozenset(_WINTER_POOL_TARGETS),
            default_when_no_nodes="loc_gymnasium",
        )

    rec = dict(npc) if isinstance(npc, Mapping) else {}
    basic = rec.get("basic_info") if isinstance(rec.get("basic_info"), Mapping) else {}
    arch = str(rec.get("schedule_archetype") or basic.get("schedule_archetype") or "").strip().lower()
    nid_tok = str(rec.get("npc_id") or rec.get("npc_key") or "").strip().lower()
    pop_slot_tok = str(basic.get("population_slot_id") or "").strip().lower()
    slot_tok = str(rec.get("town_slot") or basic.get("town_slot") or "").strip().lower()
    wp_tok = str(rec.get("workplace_node_id") or basic.get("workplace_node_id") or "").strip().lower()
    merch_flag = bool(
        is_merchant
        or arch == "seaside_merchant"
        or "anom_m_seaside_cafe" in (nid_tok, pop_slot_tok)
        or slot_tok == "seaside_shack_boss"
        or wp_tok == "loc_seaside_cafe"
        or bool(basic.get("merchant_archetypes"))
    )

    if merch_flag:
        hit = _pick_open_hub(
            ctx,
            _WINTER_MERCHANT_HUBS,
            events_list,
            excluded=frozenset({"loc_seaside_cafe"}),
            allow_transit_open=frozenset({"loc_city_square", "loc_sunken_plaza", "loc_downtown_shopping_arcade"}),
            default_when_no_nodes="loc_city_square",
        )
        if hit:
            return hit
    else:
        hit = _pick_open_hub(
            ctx,
            _WINTER_LEISURE_HUBS,
            events_list,
            excluded=frozenset({"loc_seaside_cafe"}),
            allow_transit_open=frozenset({"loc_city_square"}),
            default_when_no_nodes="loc_cafe",
        )
        if hit:
            return hit

    for nid_c, n_c in sorted(ctx.nodes_by_id.items()):
        if not isinstance(n_c, Mapping) or nid_c == "loc_seaside_cafe":
            continue
        if nid_c.lower().startswith(_RESIDENTIAL_PREFIXES):
            continue
        if str(n_c.get("node_type") or "").upper() not in ("FACILITY", "ROOM"):
            continue
        if str(n_c.get("privacy_level") or "").lower() == "private":
            continue
        cat_c = str(n_c.get("category") or "").strip().lower()
        nm_c = str(n_c.get("name") or nid_c).lower()
        if (cat_c == "commercial" or any(k in nm_c for k in _COMMERCIAL_SHELTER_KW)) and _is_unlocked_indoor_node(ctx, nid_c, events_list):
            return nid_c
    return ""


def resolve_targeted_storm_pivot_node(
    ctx: CalendarScheduleContext | None,
    npc: Mapping[str, Any],
    base_sched_nid: str,
    *,
    active_events: Any = None,
) -> tuple[str, bool]:
    """Targeted extreme-storm pivots for outdoor athletics and mobile street/roaming vendors."""
    if ctx is None or ctx.is_temporal_stasis or not ctx.is_extreme_storm or not isinstance(npc, Mapping):
        return "", False

    base_nid = str(base_sched_nid or "").strip()
    events_list = _active_events_list(active_events) or list(getattr(ctx, "active_events", ()) or ())

    if base_nid in _OUTDOOR_ATHLETICS_NODES:
        ath_hit = _pick_open_hub(
            ctx,
            _ATHLETICS_STORM_TARGETS,
            events_list,
            allow_transit_open=frozenset(_ATHLETICS_STORM_TARGETS),
            default_when_no_nodes="loc_gymnasium",
        )
        if ath_hit:
            return ath_hit, False

    if _is_essential_staff_role(dict(npc)):
        return "", False

    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    shift_prof = str(npc.get("shift_profile") or basic.get("shift_profile") or "").strip().lower()
    origin_low = str(npc.get("origin") or basic.get("origin") or "").strip().lower()
    is_mobile_vendor = bool(
        shift_prof in ("street_vendor", "roaming_merchant")
        or (origin_low == "roaming_merchant" and shift_prof != "pedestrian")
    )
    if not is_mobile_vendor:
        return "", False

    if base_nid in _PRIVATE_SHELTER_BASES or base_nid.lower().startswith(("sub_npc_res_", "fac_npc_res_", "npc_res_")):
        return "", False
    if base_nid and is_node_indoor(ctx, base_nid):
        return "", False

    excluded_winter = frozenset({"loc_seaside_cafe"}) if is_winter_season(ctx) else frozenset()
    if ctx.nodes_by_id:
        hub_hit = _pick_open_hub(
            ctx,
            _COMMERCIAL_STORM_HUBS,
            events_list,
            excluded=excluded_winter,
            allow_transit_open=frozenset({"loc_downtown_shopping_arcade", "loc_city_square", "loc_sunken_plaza"}),
        )
        if hub_hit:
            return hub_hit, True

        same_zone_cands: list[str] = []
        any_zone_cands: list[str] = []
        base_zone = _get_root_zone_id(ctx, base_nid) if base_nid else ""
        for nid_c, n_c in ctx.nodes_by_id.items():
            if not isinstance(n_c, Mapping) or nid_c in excluded_winter:
                continue
            if nid_c.lower().startswith(_RESIDENTIAL_PREFIXES):
                continue
            if str(n_c.get("node_type") or "").upper() not in ("FACILITY", "ROOM"):
                continue
            if str(n_c.get("privacy_level") or "").lower() == "private":
                continue
            if not _is_unlocked_indoor_node(ctx, nid_c, events_list):
                continue
            cat_c = str(n_c.get("category") or "").strip().lower()
            nm_c = str(n_c.get("name") or nid_c).lower()
            if cat_c == "commercial" or any(kw in nm_c for kw in _COMMERCIAL_SHELTER_KW):
                if base_zone and _get_root_zone_id(ctx, nid_c) == base_zone:
                    same_zone_cands.append(nid_c)
                else:
                    any_zone_cands.append(nid_c)
        pool = sorted(same_zone_cands) or sorted(any_zone_cands)
        if pool:
            npc_ident = _npc_identity(npc) or "vendor"
            idx = int.from_bytes(
                hashlib.blake2b(f"storm_vendor:{ctx.session_id}:{ctx.current_day}:{npc_ident}".encode("utf-8"), digest_size=8).digest(),
                "big",
            ) % len(pool)
            return pool[idx], True
    else:
        return "loc_cafe", True

    return "", False


def resolve_festival_eve_prep_node(
    ctx: CalendarScheduleContext | None,
    npc: Mapping[str, Any],
    *,
    in_mandatory_class: bool = False,
    is_on_shift: bool = False,
    active_events: Any = None,
) -> tuple[str, str]:
    """Stage Student Council / Drama / Fine Arts / Athletics organizers on campus landmark Eves (15:00-20:00)."""
    if (
        ctx is None
        or ctx.is_temporal_stasis
        or not ctx.eve_campus_festival_ids
        or not isinstance(npc, Mapping)
        or in_mandatory_class
        or is_on_shift
    ):
        return "", ""
    safe_min = int(ctx.current_minute) % 1440
    if not (900 <= safe_min < 1200):
        return "", ""

    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    grade_low = str(npc.get("grade") or basic.get("grade") or "").strip().lower()
    origin_low = str(npc.get("origin") or basic.get("origin") or "").strip().lower()
    role_low = str(npc.get("role") or basic.get("role") or npc.get("occupation") or "").strip().lower()
    club_low = str(npc.get("club") or basic.get("club") or "").strip().lower()
    if grade_low in ("citizen", "youth peer", "faculty", "staff"):
        return "", ""
    is_campus_student = bool(
        (origin_low == "campus_seed" and grade_low != "staff")
        or any(g in grade_low for g in ("freshman", "sophomore", "junior", "senior", "student"))
        or bool(club_low)
    )
    if not is_campus_student:
        return "", ""

    if npc.get("part_time_shift") or basic.get("part_time_shift") or npc.get("part_time_job") or basic.get("part_time_job") or "part-time:" in str(npc.get("personality_summary") or basic.get("description") or "").lower():
        from mechanics.characters.rosters.town_roster import is_student_on_part_time_shift

        if is_student_on_part_time_shift(
            dict(npc),
            int(ctx.current_day or 1),
            safe_min,
            session_id=int(ctx.session_id or 0),
            calendar_ctx=ctx,
        ):
            return "", ""

    probe = f"{club_low} {role_low}"
    is_stuco = any(k in probe for k in ("student council", "council", "president", "treasurer", "vice president", "secretary"))
    is_drama = any(k in probe for k in ("drama", "theater", "theatre", "acting", "stage"))
    is_arts = bool(
        (re.search(r"\barts?\b", probe) and "martial" not in probe)
        or any(k in probe for k in ("fine art", "drawing", "painting", "sculpture", "photography", "music", "band", "choir", "orchestra"))
    )
    is_athletics = any(
        k in probe
        for k in (
            "athletic", "track", "soccer", "football", "baseball", "basketball",
            "volleyball", "swim", "sport", "sprinter", "relay", "tennis",
            "badminton", "cheer", "kendo", "martial", "dojo",
        )
    )

    cand_raw = ""
    chosen_fest_id = ""
    for efid in ctx.eve_campus_festival_ids:
        if efid == "hs_sports_festival":
            if is_athletics or is_stuco:
                cand_raw = "loc_gymnasium" if ctx.is_extreme_storm else "loc_sports_field"
                chosen_fest_id = efid
                break
            if is_drama or is_arts:
                cand_raw = "loc_auditorium_stage"
                chosen_fest_id = efid
                break
        elif efid in ("hs_culture_festival", "hs_club_recruitment_fair"):
            if is_drama:
                cand_raw = "loc_auditorium_stage"
                chosen_fest_id = efid
                break
            if is_stuco or is_arts:
                cand_raw = "loc_auditorium_stage" if ctx.is_extreme_storm else "loc_courtyard"
                chosen_fest_id = efid
                break
        elif efid in ("hs_winter_formal_prom", "hs_halloween_bash"):
            if is_stuco or is_drama or is_arts:
                cand_raw = "loc_auditorium_stage"
                chosen_fest_id = efid
                break

    if not cand_raw:
        return "", ""

    events_list = _active_events_list(active_events) or list(getattr(ctx, "active_events", ()) or ())
    cand_options = _AHS_EVE_TARGET_MAP.get(cand_raw, (cand_raw,))
    if not ctx.nodes_by_id:
        return cand_raw, chosen_fest_id
    hit = _pick_open_hub(
        ctx,
        cand_options,
        events_list,
        allow_transit_open=frozenset(cand_options),
    )
    if hit:
        return hit, chosen_fest_id
    return "", ""


def resolve_storm_shelter_with_ctx(
    ctx: CalendarScheduleContext | None,
    npc: Mapping[str, Any],
    base_sched_nid: str,
    *,
    active_events: Any = None,
) -> str:
    """Move non-essential outdoor NPCs to an unlocked indoor shelter during extreme weather."""
    if ctx is None or ctx.is_temporal_stasis or not ctx.is_extreme_storm or not isinstance(npc, Mapping):
        return ""
    if not ctx.nodes_by_id:
        return ""
    if _is_essential_staff_role(dict(npc)):
        return ""

    base_nid = str(base_sched_nid or "").strip()
    if base_nid in _PRIVATE_SHELTER_BASES or base_nid.lower().startswith(("sub_npc_res_", "fac_npc_res_", "npc_res_")):
        return ""
    if base_nid and is_node_indoor(ctx, base_nid):
        return ""

    events_list = _active_events_list(active_events) or list(getattr(ctx, "active_events", ()) or ())
    basic = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    home_nid = str(npc.get("home_node_id") or basic.get("home_node_id") or "").strip()
    if home_nid and _is_unlocked_indoor_node(ctx, home_nid, events_list):
        return home_nid

    base_zone = _get_root_zone_id(ctx, base_nid) if base_nid else ""
    pool_key = (base_zone, ctx.sanctuary_nid, bool(events_list))
    pool = ctx._shelter_pools.get(pool_key)
    if pool is None:
        same_zone_cands: list[str] = []
        any_zone_cands: list[str] = []
        for nid_cand, n_cand in ctx.nodes_by_id.items():
            if not isinstance(n_cand, Mapping):
                continue
            ntype = str(n_cand.get("node_type") or "").upper()
            if ntype not in ("FACILITY", "ROOM"):
                continue
            if str(n_cand.get("privacy_level") or "").lower() == "private":
                continue
            if not _is_unlocked_indoor_node(ctx, nid_cand, events_list):
                continue
            nm_low = str(n_cand.get("name") or nid_cand).lower()
            if not any(k in nm_low for k in _SHELTER_KW):
                continue
            if base_zone and _get_root_zone_id(ctx, nid_cand) == base_zone:
                same_zone_cands.append(nid_cand)
            else:
                any_zone_cands.append(nid_cand)
        pool = sorted(same_zone_cands) or sorted(any_zone_cands)
        if not events_list:
            ctx._shelter_pools[pool_key] = pool

    if pool:
        npc_ident = _npc_identity(npc)
        idx = int.from_bytes(
            hashlib.blake2b(
                f"storm_shelter:{ctx.session_id}:{ctx.current_day}:{npc_ident}".encode("utf-8"),
                digest_size=8,
            ).digest(),
            "big",
        ) % len(pool)
        return pool[idx]

    if ctx.sanctuary_nid and _is_unlocked_indoor_node(ctx, ctx.sanctuary_nid, events_list):
        return ctx.sanctuary_nid
    return ""


def resolve_npc_calendar_redirect(
    ctx: CalendarScheduleContext | None,
    npc: Mapping[str, Any],
    base_sched_nid: str,
    *,
    in_mandatory_class: bool = False,
    is_stationary_on_shift: bool = False,
    is_on_shift: bool = False,
    active_events: Any = None,
) -> tuple[str, str, dict[str, Any] | None]:
    """Resolve festival-hub, storm-pivot, winter-pivot, and festival-Eve redirects with precedence."""
    base = str(base_sched_nid or "").strip()
    if ctx is None or ctx.is_temporal_stasis or not isinstance(npc, Mapping):
        return base, "", None

    if base == "loc_seaside_cafe" or (base == "loc_pool" and not ctx.is_extreme_storm):
        if is_winter_season(ctx):
            winter_nid = resolve_winter_coastal_pivot_node(
                ctx,
                npc,
                base,
                is_merchant=bool(is_stationary_on_shift or is_on_shift),
                active_events=active_events,
            )
            if winter_nid:
                return winter_nid, "winter_seasonal_pivot", {"keep_on_shift": bool(is_stationary_on_shift or is_on_shift)}

    if in_mandatory_class or is_stationary_on_shift:
        return base, "", None

    fest_nid, fest_meta = resolve_calendar_festival_hub_with_ctx(
        ctx,
        npc,
        base,
        active_events=active_events,
    )
    if fest_nid:
        return fest_nid, "festival_hub", fest_meta

    eve_nid, eve_fid = resolve_festival_eve_prep_node(
        ctx,
        npc,
        in_mandatory_class=in_mandatory_class,
        is_on_shift=is_on_shift,
        active_events=active_events,
    )
    if eve_nid:
        return eve_nid, "festival_eve_prep", {"eve_festival_id": eve_fid}

    storm_nid, keep_vendor_shift = resolve_targeted_storm_pivot_node(
        ctx,
        npc,
        base,
        active_events=active_events,
    )
    if storm_nid:
        return storm_nid, "storm_shelter", {"keep_on_shift": keep_vendor_shift}

    shelter_nid = resolve_storm_shelter_with_ctx(
        ctx,
        npc,
        base,
        active_events=active_events,
    )
    if shelter_nid:
        return shelter_nid, "storm_shelter", {"keep_on_shift": False}

    return base, "", None


__all__ = [
    "get_active_festival_hub_nodes",
    "get_npc_morning_after_wake_shift",
    "is_node_festival_hub_zone",
    "is_node_indoor",
    "is_npc_birthday_today",
    "is_summer_season",
    "is_winter_season",
    "resolve_calendar_festival_hub_with_ctx",
    "resolve_festival_eve_prep_node",
    "resolve_npc_calendar_redirect",
    "resolve_storm_shelter_with_ctx",
    "resolve_targeted_storm_pivot_node",
    "resolve_winter_coastal_pivot_node",
]
