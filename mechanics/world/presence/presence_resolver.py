"""
mechanics/world/presence/presence_resolver.py — Unified 6-Tier Pre-Turn Presence Resolver
================================================================================
Deterministic closed-world NPC presence evaluation before narrative generation.
Resolves who is physically present at a location across 6 strict precedence tiers:

  Tier 1 (party): Party members, companions, temporary escorts, and `staff_status == "in_party"`.
  Tier 2 (commitment): Confirmed active commitments / phone appointments within bounded window.
  Tier 3 (quest_pin): Active quest/bounty waypoints and story objectives pinned at this node.
  Tier 4 (doorbell_answered / doorbell_events): Resident doorbell etiquette at unlocked residences.
  Tier 5 (schedule): Active anchor-node schedules (`world_roster`) + legacy/materialized legacy pools.
  Tier 6 (crowd_flavor): Atmospheric unnamed venue flavor when no NPC is present (zero DB writes).
"""
from __future__ import annotations

import hashlib
from typing import Any, Mapping

import db
from content import scenario_data
from mechanics.narrative.quests.campaign_spine import _PLACEHOLDER_ACTOR_RE
from mechanics.narrative.quests.heat_engine import build_quest_heat_overlays_for_node
from mechanics.intimacy.ledger import normalize_gender
from mechanics.characters.rosters.population_seeder import (
    collect_session_species_coat_counts,
    hydrate_roster_npc_on_scene,
)
from mechanics.characters.races import roll_scenario_npc_race
from mechanics.world.presence.anchor_schedule import resolve_anchor_schedule_nodes
from mechanics.world.presence.calendar_schedule_ctx import (
    is_node_festival_hub_zone,
    is_node_indoor,
    is_winter_season,
    resolve_npc_calendar_redirect,
)
from mechanics.world.calendar import is_scene_sheltered_or_indoor
from mechanics.world.locations import location_has_merchant_shop
from mechanics.world.locations.realms import get_node_hierarchy_roles_in_memory
from mechanics.world.locations.residence_fog import (
    SHARED_ABSTRACT_RESIDENCE_NODE,
    can_materialize_npc_residence,
)
from mechanics.world.locations.residences import is_npc_active_spare_key_holder
from mechanics.world.presence.npc_autonomy import resolve_autonomy_node_override
from mechanics.world.presence.npc_schedule import (
    get_npc_schedule_node_ids,
    get_npc_scheduled_node_id,
    is_high_school_setting,
    resolve_storm_shelter_for_location,
)
from mechanics.world.presence.presence_doorbell import (
    check_doorbell_etiquette,
    is_verified_household_cohabitant,
)
from mechanics.world.presence.presence_graph import (
    collect_relocated_away_keys,
    format_node_display_label,
    is_deceased_or_arrested,
    is_discreet_or_secluded_room,
    is_node_descendant_in_memory,
    is_private_home_or_wilderness,
    is_private_residence_node,
    location_targets_node,
    merge_npc_records,
    npc_aliases,
    parse_dict,
    residence_matches_node,
    resolve_facility_pinned_room,
    resolve_node_id_in_memory,
    schedule_matches_node,
    slugify_key,
)
from mechanics.world.presence.schedule_blocks import get_detailed_npc_time_phase
from mechanics.world.presence.presence_preload import (
    _PresenceContext,
    _preload_presence_context,
    preload_presence_context,
)
from mechanics.world.venues import (
    ensure_zone_citizen_pool_seeded,
    evaluate_venue_slot_modifiers,
    resolve_node_slot_blueprint,
    select_zone_pool_patrons_for_node,
)
from mechanics.world.venues.venue_seeder import format_venue_crowd_flavor
from mechanics.world.venues.venue_templates import (
    ROAMER_EXCLUDE_KEYWORDS,
    is_civic_or_multi_wing_hub_node,
    parse_node_state,
)
from mechanics.world.waypoints.matching import (
    get_waypoint_npc_schedule_info,
    is_hostile_or_lair_waypoint,
)
from mechanics.world.presence.world_schedule import get_scenario_wake_minute, is_weekend

_CRISIS_KEYWORDS: tuple[str, ...] = (
    "crisis", "ambush", "emergency", "under siege", "attack", "assault", "rescue",
)
_ARRIVED_GRACE_MINUTES = 120
MAX_TIER5_BYSTANDERS = 6
_MAX_DYNAMIC_TIER5_BYSTANDERS = 8
_PAIR_TIE_TYPES: frozenset[str] = frozenset({"dating", "engaged", "married", "affair", "best_friend", "friend"})
_FIXED_STAFF_ORIGINS: frozenset[str] = frozenset({
    "venue_seed", "role_slot_fill", "replacement_hire", "civic_staff", "district_merchant",
})
_COZY_STORM_SHELTER_KEYWORDS: tuple[str, ...] = (
    "cafe", "café", "tavern", "inn", "diner", "library", "konbini",
    "convenience", "lounge", "arcade", "shopping_arcade", "shopping arcade",
    "roastery", "bakery", "tea house", "bistro",
)
_WINTER_OFFSEASON_OUTDOOR_NODES: frozenset[str] = frozenset({
    "loc_sandy_beach",
    "loc_campsite",
    "loc_picnic_pavilions",
})

_QUIET_VENUE_KEYWORDS: tuple[str, ...] = (
    "shrine", "temple", "library", "alley", "rooftop", "bathroom", "restroom",
    "locker", "closet", "lookout", "observatory", "laundry", "study", "office",
    "booth", "sanctuary", "chapel", "storage",
)
_HUB_VENUE_KEYWORDS: tuple[str, ...] = (
    "plaza", "square", "market", "bazaar", "mall", "cafeteria", "terminal",
    "station", "transit", "beach", "pier", "park", "courtyard", "promenade",
    "arcade", "quad", "harbor", "airport", "concourse", "canteen",
)
_NIGHT_LIVELY_KEYWORDS: tuple[str, ...] = (
    "nightclub", "bar", "lounge", "night_market", "night market", "konbini",
    "convenience", "hospital", "ramen", "kar", "casino", "auction",
)


def resolve_venue_bystander_cap(
    target_node: Mapping[str, Any] | None,
    eff_node_id: str = "",
    eff_loc: str = "",
    prop_at_node: Mapping[str, Any] | None = None,
    *,
    calendar_ctx: Any = None,
) -> int:
    """Scales Tier 5 bystander staging cap by venue privacy, festivals, storms, and season."""
    if is_private_home_or_wilderness(target_node, eff_node_id, eff_loc, prop_at_node):
        return 0
    if is_discreet_or_secluded_room(target_node):
        return 0
    probe = " ".join(
        str(x or "").lower()
        for x in (eff_node_id, eff_loc, (target_node or {}).get("name"), (target_node or {}).get("category"))
    )
    if any(k in probe for k in _QUIET_VENUE_KEYWORDS):
        base_cap = 2
    elif any(k in probe for k in _HUB_VENUE_KEYWORDS):
        base_cap = MAX_TIER5_BYSTANDERS
    else:
        base_cap = 4

    if calendar_ctx is None or getattr(calendar_ctx, "is_temporal_stasis", False):
        return base_cap

    cap = base_cap
    norm_nid = str(eff_node_id or "").strip().lower()
    if isinstance(target_node, Mapping) and target_node.get("is_enclosed") is not None:
        is_indoor = bool(
            is_scene_sheltered_or_indoor(
                None,
                current_node=target_node,
                location=eff_loc or eff_node_id,
            )
        )
    elif eff_node_id and isinstance(getattr(calendar_ctx, "nodes_by_id", None), Mapping) and eff_node_id in calendar_ctx.nodes_by_id:
        is_indoor = bool(is_node_indoor(calendar_ctx, eff_node_id, eff_loc))
    else:
        is_indoor = bool(
            is_scene_sheltered_or_indoor(
                None,
                current_node=target_node if isinstance(target_node, Mapping) else None,
                location=eff_loc or eff_node_id,
            )
        )

    if is_node_festival_hub_zone(calendar_ctx, eff_node_id, eff_loc):
        cap = min(_MAX_DYNAMIC_TIER5_BYSTANDERS, cap + 2)
    if is_winter_season(calendar_ctx) and norm_nid in _WINTER_OFFSEASON_OUTDOOR_NODES:
        cap = min(cap, 2)
    if bool(getattr(calendar_ctx, "is_extreme_storm", False)):
        if not is_indoor:
            cap = min(cap, 1 if base_cap <= 2 else 2)
        elif any(kw in probe for kw in _COZY_STORM_SHELTER_KEYWORDS):
            cap = min(_MAX_DYNAMIC_TIER5_BYSTANDERS, cap + 2)

    return max(1, min(_MAX_DYNAMIC_TIER5_BYSTANDERS, cap))


def _sched_node_for_now(a_map: Mapping[str, Any] | None, ctx: _PresenceContext) -> str:
    """Look up the NPC's scheduled node using the granular High School phase (commute / class / club) first."""
    if not a_map:
        return ""
    phase_key = get_detailed_npc_time_phase(
        ctx.safe_min,
        current_day=ctx.safe_day,
        scen_key=ctx.scen_key,
        calendar_ctx=ctx.calendar_ctx,
    )
    return str(a_map.get(phase_key) or a_map.get(ctx.block_key) or "").strip()


def _rotation_hash(session_id: int, safe_day: int, block_key: str, npc_key: str) -> int:
    digest = hashlib.md5(f"{session_id}:{safe_day}:{block_key}:{npc_key}".encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


def _minutes_to_next_bell(safe_min: int, block_key: str) -> int:
    m = int(safe_min or 0) % 1440
    ends = {"morning": 720, "lunch": 780, "afternoon": 1020, "evening": 1200}
    b = str(block_key or "afternoon").lower()
    if b in ends:
        return max(0, ends[b] - m)
    return (360 - m) if m < 360 else (1440 - m + 360)


def _extract_max_party_per(session_dict: Mapping[str, Any], present_list: list[dict[str, Any]]) -> int:
    best = 10
    for key in ("player_stats", "stats"):
        s_map = session_dict.get(key)
        if isinstance(s_map, Mapping):
            raw = s_map.get("per") if s_map.get("per") is not None else s_map.get("PER")
            if raw is None:
                raw = s_map.get("perception")
            if raw is not None:
                try:
                    best = max(best, int(raw))
                except (TypeError, ValueError):
                    pass
    for npc in present_list:
        if npc.get("presence_tier") == 1 or npc.get("in_party"):
            st = npc.get("stats") if isinstance(npc.get("stats"), Mapping) else {}
            raw = npc.get("per") or st.get("per") or st.get("PER") or st.get("perception")
            if raw is not None:
                try:
                    best = max(best, int(raw))
                except (TypeError, ValueError):
                    pass
    return best


def _compute_commitment_abs_window(row: Mapping[str, Any]) -> tuple[int, int, int]:
    s_day = max(1, int(row.get("scheduled_day") or 1))
    s_min = max(0, int(row.get("start_minute") if row.get("start_minute") is not None else 0))
    raw_end = int(row.get("end_minute") if row.get("end_minute") is not None else 1439)
    if raw_end >= 1440:
        extra_days, e_min = divmod(raw_end, 1440)
        e_day = s_day + extra_days
    else:
        e_min = max(0, raw_end)
        if row.get("end_day") is not None:
            e_day = max(s_day, int(row["end_day"]))
        elif e_min < s_min:
            e_day = s_day + 1
        else:
            e_day = s_day
    return (s_day - 1) * 1440 + s_min, (e_day - 1) * 1440 + e_min, e_day


def _resolve_tier1_party(ctx: _PresenceContext, party_names: set[str] | None) -> None:
    if ctx.eff_node_id and ctx.nodes_by_id:
        from mechanics.world.locations.realms import get_node_realm_id_in_memory, get_realm_rules

        _eff_realm_id = get_node_realm_id_in_memory(ctx.eff_node_id, ctx.nodes_by_id)
        _eff_realm_rules = get_realm_rules(ctx.nodes_by_id.get(_eff_realm_id)) if _eff_realm_id else {}
        if _eff_realm_rules.get("restrict_companions"):
            return

    _raw_wait = (
        ctx.session_dict.get("waiting_outside_companions")
        if "waiting_outside_companions" in ctx.session_dict
        else (ctx.session_dict.get("extra") or {}).get("waiting_outside_companions")
    )
    _waiting_low: set[str] = set()
    for _w in (_raw_wait or ()):
        if isinstance(_w, Mapping):
            for _wk in (_w.get("name"), _w.get("npc_id")):
                if _wk and str(_wk).strip():
                    _waiting_low.add(str(_wk).strip().lower())
        elif isinstance(_w, str) and _w.strip():
            _waiting_low.add(_w.strip().lower())

    tier1_entries: list[dict[str, Any]] = []
    raw_party_lists = [
        list(party_names or ()),
        list(ctx.session_dict.get("party_npcs") or ()),
        list(ctx.session_dict.get("temporary_companions") or ()),
        list(ctx.session_dict.get("party") or ()),
    ]
    for grp in raw_party_lists:
        for item in grp:
            obj = item[0] if isinstance(item, (tuple, list)) and item else item
            if isinstance(obj, Mapping):
                tier1_entries.append(dict(obj))
            elif isinstance(obj, str) and obj.strip():
                tier1_entries.append({"name": obj.strip()})
    for r in ctx.roster_rows:
        if str(r.get("staff_status") or "").strip().lower() == "in_party":
            tier1_entries.append(dict(r))
    for entry in tier1_entries:
        _e_nm = str(entry.get("name") or "").strip().lower()
        _e_id = str(entry.get("npc_id") or "").strip().lower()
        if (_e_nm and _e_nm in _waiting_low) or (_e_id and _e_id in _waiting_low):
            continue
        ctx.stage(entry, 1, "party")


def _resolve_tier2_rendezvous(ctx: _PresenceContext) -> None:
    if ctx.sid <= 0 or (not ctx.eff_node_id and not ctx.eff_loc):
        return
    abs_now = (ctx.safe_day - 1) * 1440 + ctx.safe_min
    for rc in ctx.active_commitments:
        if not isinstance(rc, Mapping):
            continue
        cands: list[tuple[str, str]] = []
        cand_aliases: set[str] = set()
        for p in (rc.get("participants") or []):
            if not isinstance(p, Mapping):
                continue
            pk = str(p.get("person_key") or p.get("npc_id") or "").strip()
            p_name = str(p.get("name") or p.get("npc_name") or "").strip()
            if pk.lower() == "player" or pk.lower().startswith("player:") or p_name.lower() in ctx.player_names:
                continue
            disp = p_name or pk.replace("_", " ").title()
            if disp:
                nid_val = pk or slugify_key(disp)
                cands.append((nid_val, disp))
                cand_aliases.update({disp.lower(), slugify_key(disp), pk.lower()})
        if not cands:
            tgt_e = str(rc.get("target_entity") or "").strip()
            src_e = str(rc.get("source_entity") or "").strip()
            cand_e = tgt_e if (tgt_e and tgt_e.lower() != "player") else src_e
            if cand_e and cand_e.lower() not in ctx.player_names:
                disp = cand_e.replace("_", " ").title() if "_" in cand_e else cand_e
                cands.append((cand_e.lower(), disp))
                cand_aliases.update({disp.lower(), slugify_key(disp), cand_e.lower()})
        if not cands:
            continue

        status_val = str(rc.get("status") or "pending").strip().lower()
        a_start, a_end, max_day = _compute_commitment_abs_window(rc)
        if status_val in ("arrived", "in_progress"):
            in_grace = (a_start - 15) <= abs_now <= (a_end + _ARRIVED_GRACE_MINUTES)
            same_day_active_dp = ctx.safe_day <= max_day and bool(cand_aliases & ctx.active_dialogue_partners)
            if not (in_grace or same_day_active_dp):
                continue
        else:
            if not ((a_start - 15) <= abs_now <= a_end):
                continue

        r_nid = str(rc.get("target_node_id") or "").strip()
        r_loc = str(rc.get("target_location") or "").strip()
        cal_active = (
            ctx.calendar_ctx
            if (ctx.calendar_ctx is not None and not getattr(ctx.calendar_ctx, "is_temporal_stasis", False))
            else None
        )
        rc_meta = rc.get("metadata") if isinstance(rc.get("metadata"), Mapping) else {}
        if r_nid and not (ctx.calendar_ctx is not None and getattr(ctx.calendar_ctx, "is_temporal_stasis", False)):
            if cal_active is not None and bool(getattr(cal_active, "is_extreme_storm", False)):
                reloc_nid = str(rc_meta.get("storm_relocated_node_id") or "").strip()
                if reloc_nid and (not ctx.nodes_by_id or reloc_nid in ctx.nodes_by_id):
                    r_nid = reloc_nid
                    r_loc = ""
                else:
                    sh_nid, _sh_nm = resolve_storm_shelter_for_location(
                        ctx.sid,
                        r_nid,
                        scen_key=ctx.scen_key,
                        current_day=ctx.safe_day,
                        current_minute=ctx.safe_min,
                        same_zone_only=True,
                        seed_key=str(rc.get("id") or ""),
                    )
                    if sh_nid:
                        r_nid = sh_nid
                        r_loc = ""
            elif cal_active is None:
                sh_nid, _sh_nm = resolve_storm_shelter_for_location(
                    ctx.sid,
                    r_nid,
                    scen_key=ctx.scen_key,
                    current_day=ctx.safe_day,
                    current_minute=ctx.safe_min,
                    same_zone_only=True,
                    seed_key=str(rc.get("id") or ""),
                )
                if sh_nid:
                    r_nid = sh_nid
                    r_loc = ""
        if not location_targets_node(r_nid, r_loc, ctx.eff_node_id, ctx.eff_loc, ctx.nodes_by_id, ctx.loc_cache):
            continue

        remaining_to_end = a_end - abs_now
        elapsed_since_start = abs_now - a_start
        rv_state = (
            "checking_time"
            if (remaining_to_end <= 30 or (rc.get("start_minute") is not None and elapsed_since_start >= 30))
            else "waiting"
        )
        for npc_id_val, disp_name in cands:
            ctx.tier2_aliases.update({disp_name.lower(), slugify_key(disp_name), npc_id_val.lower()})
            ctx.stage(
                {"npc_id": npc_id_val, "name": disp_name},
                2,
                "commitment",
                extra={"rendezvous_state": rv_state},
            )


def _collect_tier3_candidate_waypoints(ctx: _PresenceContext) -> list[dict[str, Any]]:
    candidate_wps: list[dict[str, Any]] = [dict(wp) for wp in ctx.active_wps if isinstance(wp, Mapping)]
    active_wp_keys = {
        (str(wp.get("quest_id") or ""), wp.get("sub_obj_id"))
        for wp in candidate_wps
        if wp.get("quest_id")
    }
    if not isinstance(ctx.story_quest, Mapping):
        return candidate_wps

    sq_qid = str(ctx.story_quest.get("quest_id") or "")
    sq_loc = str(
        ctx.story_quest.get("target_location")
        or ctx.story_quest.get("location")
        or ctx.story_quest.get("client_location")
        or ""
    ).strip()
    sq_node = str(ctx.story_quest.get("target_node_id") or "").strip()
    sub_objs = ctx.story_quest.get("sub_objectives") or []
    has_active_sub = False
    for idx, so in enumerate(sub_objs):
        if isinstance(so, Mapping) and not so.get("completed"):
            has_active_sub = True
            so_id = so.get("id", idx + 1)
            if sq_qid and (sq_qid, so_id) in active_wp_keys:
                continue
            if so.get("target_npc"):
                so_wp = dict(so)
                if sq_qid and not so_wp.get("quest_id"):
                    so_wp["quest_id"] = sq_qid
                active_nested = so.get("active_waypoint")
                if isinstance(active_nested, Mapping):
                    for inherit_k in (
                        "follow_npc_schedule",
                        "target_node_id",
                        "bounty_pattern",
                        "completion_trigger",
                        "valid_time_phases",
                        "is_crisis",
                        "is_climax",
                        "is_climax_stage",
                        "obj_id",
                        "objective_id",
                    ):
                        if inherit_k not in so_wp and active_nested.get(inherit_k) not in (None, ""):
                            so_wp[inherit_k] = active_nested[inherit_k]
                if not str(so_wp.get("target_location") or "").strip() and sq_loc:
                    so_wp["target_location"] = sq_loc
                if not str(so_wp.get("location") or "").strip() and sq_loc:
                    so_wp["location"] = sq_loc
                if not str(so_wp.get("target_node_id") or "").strip() and sq_node:
                    so_wp["target_node_id"] = sq_node
                if not str(so_wp.get("stage_label") or "").strip():
                    so_wp["stage_label"] = str(so.get("text") or so.get("stage_label") or "")
                candidate_wps.append(so_wp)
    if not has_active_sub and ctx.story_quest.get("target_npc"):
        if not (sq_qid and (sq_qid, None) in active_wp_keys):
            sq_wp = dict(ctx.story_quest)
            if not str(sq_wp.get("stage_label") or "").strip():
                sq_wp["stage_label"] = str(ctx.story_quest.get("title") or ctx.story_quest.get("objective") or "")
            candidate_wps.append(sq_wp)
    return candidate_wps


def _hydrate_and_backfill_quest_waypoint_npc(
    ctx: _PresenceContext,
    base_stage_rec: dict[str, Any],
    t_npc: str,
    wp_node: str,
    r_row: Mapping[str, Any] | None,
    c_row: Mapping[str, Any] | None,
    cast_meta: Mapping[str, Any] | None,
    syn_meta: Mapping[str, Any] | None,
    is_transient_synthetic: bool,
) -> None:
    """Hydrates demographic metadata for a staged Tier-3 quest NPC and backfills legacy bare quest NPCs into `world_roster`."""
    ex_merged = merge_npc_records(r_row, c_row)
    ex_bi = parse_dict(ex_merged.get("basic_info"))
    is_placeholder = bool(_PLACEHOLDER_ACTOR_RE.search(t_npc))

    raw_g = normalize_gender(
        base_stage_rec.get("gender")
        or ex_merged.get("gender")
        or ex_bi.get("gender")
        or (cast_meta or {}).get("gender")
        or (syn_meta or {}).get("gender")
        or ""
    )
    if raw_g in ("male", "female", "non-binary"):
        eff_g = raw_g
    elif not is_placeholder:
        from mechanics.narrative.scene.dossier_compiler import resolve_quest_npc_fallback_gender

        eff_g = resolve_quest_npc_fallback_gender(t_npc, session_id=ctx.sid)
    else:
        eff_g = ""

    raw_race = str(
        base_stage_rec.get("race")
        or ex_merged.get("race")
        or ex_bi.get("race")
        or (cast_meta or {}).get("race")
        or (syn_meta or {}).get("race")
        or ""
    ).strip()
    if raw_race.lower() in ("unknown", "none", "null", "n/a"):
        raw_race = ""
    eff_race = raw_race or (
        roll_scenario_npc_race(ctx.scen_key, seed=f"quest_wp:{ctx.sid}:{t_npc.lower()}")
        if not is_placeholder
        else ""
    )

    slot_name = str((cast_meta or {}).get("slot") or "").strip().lower()
    default_role = "Informant" if slot_name == "informant" else "Quest Contact"
    eff_role = str(
        base_stage_rec.get("role")
        or ex_merged.get("role")
        or ex_bi.get("role")
        or (cast_meta or {}).get("role")
        or (syn_meta or {}).get("role")
        or default_role
    ).strip()

    from mechanics.characters.rosters.employment_policy import (
        is_prohibited_teen_civilian_role,
        is_prohibited_teen_civilian_workplace,
        is_teen_student_civilian,
    )
    from mechanics.characters.rosters.roster_tags import (
        AGE_GROUP_YOUNG_ADULT,
        derive_age_group,
        is_adult_age_group,
        normalize_age_group,
    )

    is_hs_scen = bool(
        scenario_data.is_high_school_scenario(ctx.scen_key)
        or scenario_data.is_anomalous_high_school_scenario(ctx.scen_key)
    )
    cand_wp = str(wp_node or ctx.eff_node_id or "").strip()
    is_adult_emp = is_prohibited_teen_civilian_role(eff_role) or is_prohibited_teen_civilian_workplace(cand_wp, "")
    existing_age = normalize_age_group(
        (cast_meta or {}).get("age_group")
        or ex_bi.get("age_group")
        or ex_merged.get("age_group")
    )
    if existing_age:
        eff_age = existing_age
    elif is_hs_scen and not is_adult_emp and slot_name in ("informant", "accomplice", "witness"):
        eff_age = derive_age_group(role=eff_role, scen_key=ctx.scen_key)
    else:
        eff_age = derive_age_group(
            role=eff_role,
            social_role_type="adult_service",
            scen_key=ctx.scen_key,
        )
    if is_adult_emp and not (ex_bi.get("is_special_agent") or ex_merged.get("is_special_agent")):
        if not is_adult_age_group(eff_age):
            eff_age = derive_age_group(
                role=eff_role,
                social_role_type="adult_service",
                scen_key=ctx.scen_key,
            )
            if not is_adult_age_group(eff_age):
                eff_age = AGE_GROUP_YOUNG_ADULT

    if eff_g and not base_stage_rec.get("gender"):
        base_stage_rec["gender"] = eff_g
    if eff_race and not base_stage_rec.get("race"):
        base_stage_rec["race"] = eff_race
    if eff_role and not base_stage_rec.get("role"):
        base_stage_rec["role"] = eff_role
    if eff_role:
        base_stage_rec.setdefault("occupation", eff_role)
    base_bi = dict(parse_dict(base_stage_rec.get("basic_info")))
    if eff_age:
        base_bi.setdefault("age_group", eff_age)
    if base_bi:
        base_stage_rec["basic_info"] = base_bi
    base_stage_rec.setdefault("origin", "quest_seed")

    if r_row is None and c_row is None and not is_transient_synthetic and not is_placeholder and ctx.sid > 0:
        eff_wp_payload = cand_wp
        if is_teen_student_civilian(
            {"role": eff_role, "basic_info": {"age_group": eff_age, "grade": ex_bi.get("grade") or ex_merged.get("grade") or ""}},
            scen_key=ctx.scen_key,
        ) and is_prohibited_teen_civilian_workplace(eff_wp_payload, ""):
            eff_wp_payload = ""
        roster_payload: dict[str, Any] = {
            "npc_id": str(base_stage_rec.get("npc_id") or slugify_key(t_npc)),
            "name": t_npc,
            "gender": eff_g,
            "race": eff_race,
            "role": eff_role,
            "origin": "quest_seed",
            "tier_status": "seeded",
            "workplace_node_id": eff_wp_payload,
            "basic_info": {
                "role": eff_role,
                "occupation": eff_role,
                "age_group": eff_age,
                "quest_id": str((cast_meta or {}).get("quest_id") or ""),
                "quest_cast_slot": slot_name,
                "visual_hydrated": False,
            },
        }
        if ctx.persist_db:
            upserted = db.upsert_world_roster_npc(ctx.sid, roster_payload, turn_number=ctx.eff_turn)
            stored_row = upserted or roster_payload
            for rk in {t_npc.lower(), slugify_key(t_npc), str(stored_row.get("npc_id") or "").lower()}:
                if rk:
                    ctx.roster_by_key[rk] = stored_row
        else:
            ctx.staged_roster_ops.setdefault("quest_seed_backfills", []).append(roster_payload)


def _is_v2_situation_dossier(dossier: Mapping[str, Any] | None) -> bool:
    if not isinstance(dossier, Mapping):
        return False
    climax = dossier.get("climax_spec")
    if not isinstance(climax, Mapping):
        return False
    try:
        schema_ver = int(climax.get("schema_version") or 1)
    except (TypeError, ValueError):
        schema_ver = 1
    return schema_ver >= 2 and isinstance(climax.get("situation_graph"), Mapping)


def _is_v2_active_climax_waypoint(
    wp: Mapping[str, Any],
    v2_dossier: Mapping[str, Any],
    wp_aliases: set[str],
) -> bool:
    if wp.get("is_climax") or wp.get("is_climax_stage"):
        return True
    climax_spec = v2_dossier.get("climax_spec") if isinstance(v2_dossier.get("climax_spec"), Mapping) else {}
    sg = climax_spec.get("situation_graph") if isinstance(climax_spec.get("situation_graph"), Mapping) else {}
    climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
    climax_obj_id = str(climax_sg.get("objective_id") or "").strip()
    wp_obj_id = str(wp.get("objective_id") or wp.get("obj_id") or "").strip()
    if climax_obj_id and wp_obj_id == climax_obj_id:
        return True
    climax_ready = bool(
        climax_spec.get("is_unlocked")
        or (climax_sg.get("is_location_known") and climax_sg.get("is_culprit_known"))
    )
    climax_npc_id = str(climax_sg.get("culprit_npc_id") or "").strip().lower()
    if climax_ready and climax_npc_id and climax_npc_id in wp_aliases:
        return True
    return False


def _resolve_tier3_waypoints(ctx: _PresenceContext) -> None:
    v2_dossiers_by_qid: dict[str, dict[str, Any]] = {
        str(d.get("quest_id") or "").strip(): d
        for d in (ctx.active_quest_dossiers or ())
        if _is_v2_situation_dossier(d) and str(d.get("quest_id") or "").strip()
    }
    for wp in _collect_tier3_candidate_waypoints(ctx):
        t_npc = str(wp.get("target_npc") or "").strip()
        if not t_npc:
            continue
        r_row, c_row = ctx.find_linked(t_npc)
        wp_aliases = npc_aliases(r_row) | npc_aliases(c_row) | {t_npc.lower(), slugify_key(t_npc)}
        if wp_aliases & ctx.casualty_keys:
            continue

        syn_meta = ctx.synthetic_npcs_by_key.get(t_npc.lower()) or ctx.synthetic_npcs_by_key.get(slugify_key(t_npc))
        cast_meta = ctx.quest_cast_by_key.get(t_npc.lower()) or ctx.quest_cast_by_key.get(slugify_key(t_npc))
        is_transient_synthetic = bool(isinstance(syn_meta, dict) and r_row is None and c_row is None)
        base_stage_rec: dict[str, Any] = {
            "name": t_npc,
            "npc_id": (c_row or r_row or {}).get("npc_id") or slugify_key(t_npc),
        }
        if isinstance(cast_meta, dict):
            if cast_meta.get("gender"):
                base_stage_rec["gender"] = str(cast_meta["gender"])
            if cast_meta.get("race"):
                base_stage_rec["race"] = str(cast_meta["race"])
            if cast_meta.get("role"):
                base_stage_rec["role"] = str(cast_meta["role"])
                base_stage_rec["occupation"] = str(cast_meta["role"])
            if cast_meta.get("age_group"):
                base_stage_rec["basic_info"] = {"age_group": str(cast_meta["age_group"])}
        if is_transient_synthetic and isinstance(syn_meta, dict):
            if syn_meta.get("gender"):
                base_stage_rec.setdefault("gender", str(syn_meta["gender"]))
            if syn_meta.get("race"):
                base_stage_rec.setdefault("race", str(syn_meta["race"]))
            if syn_meta.get("role"):
                base_stage_rec["role"] = str(syn_meta["role"])
                base_stage_rec["occupation"] = str(syn_meta["role"])
            if syn_meta.get("persona") or syn_meta.get("description"):
                base_stage_rec["persona"] = str(syn_meta.get("persona") or syn_meta.get("description"))
            if syn_meta.get("disposition"):
                base_stage_rec["disposition"] = str(syn_meta["disposition"])
            base_stage_rec["is_transient_quest_npc"] = True

        wp_loc = str(wp.get("target_location") or wp.get("location") or "").strip()
        wp_node = str(wp.get("target_node_id") or "").strip()
        wp_qid = str(wp.get("quest_id") or "").strip()
        v2_dos = v2_dossiers_by_qid.get(wp_qid) if wp_qid else None
        is_hostile = is_hostile_or_lair_waypoint(wp)
        wp_blob = f"{wp.get('stage_label', '')} {wp.get('title', '')} {wp.get('objective', '')} {wp.get('notes', '')}".lower()
        is_crisis = bool(wp.get("is_crisis")) or any(k in wp_blob for k in _CRISIS_KEYWORDS)
        is_v2_climax = bool(v2_dos is not None and _is_v2_active_climax_waypoint(wp, v2_dos, wp_aliases))
        is_v2_mundane = bool(v2_dos is not None and not is_hostile and not is_crisis and not is_v2_climax)
        follow_sched = False if is_transient_synthetic else (True if is_v2_mundane else bool(wp.get("follow_npc_schedule")))

        if is_hostile or is_crisis or is_v2_climax or not follow_sched:
            if not location_targets_node(wp_node, wp_loc, ctx.eff_node_id, ctx.eff_loc, ctx.nodes_by_id, ctx.loc_cache):
                continue
            if is_crisis or is_v2_climax:
                ctx.tier3_crisis_aliases.update(wp_aliases)
            _hydrate_and_backfill_quest_waypoint_npc(
                ctx, base_stage_rec, t_npc, wp_node, r_row, c_row, cast_meta, syn_meta, is_transient_synthetic
            )
            ctx.stage(base_stage_rec, 3, "quest_pin")
            continue

        sched_info = get_waypoint_npc_schedule_info(
            ctx.sid,
            wp,
            current_minute=ctx.safe_min,
            session=ctx.session_dict,
            session_time=(ctx.safe_day, ctx.safe_min, ctx.eff_turn),
            contacts_by_name=ctx.contacts_by_name,
            roster_by_key=ctx.roster_by_key,
            nodes_by_id=ctx.nodes_by_id,
            active_events=ctx.active_events,
            primary_property=ctx.prim_prop,
            primary_property_loaded=ctx.prim_prop_loaded,
            contacts=ctx.contacts,
            person_ties=ctx.person_ties,
            active_commitments=ctx.active_commitments,
            legacy_entries_by_key=ctx.legacy_enrichment_by_key,
            calendar_ctx=ctx.calendar_ctx,
        )
        eff_sched_loc = str(sched_info.get("effective_location") or "").strip()
        eff_sched_nid = str(sched_info.get("effective_node_id") or "").strip()
        if eff_sched_loc and eff_sched_loc != wp_loc:
            wp_loc = eff_sched_loc
            if eff_sched_nid:
                wp_node = eff_sched_nid
            elif ctx.nodes_by_id:
                wp_node = (
                    resolve_node_id_in_memory(wp_loc, ctx.nodes_by_id, prefer_facility=False, cache=ctx.loc_cache)
                    or resolve_node_id_in_memory(wp_loc, ctx.nodes_by_id, prefer_facility=True, cache=ctx.loc_cache)
                    or wp_node
                )
        elif eff_sched_nid:
            wp_node = eff_sched_nid

        if not location_targets_node(wp_node, wp_loc, ctx.eff_node_id, ctx.eff_loc, ctx.nodes_by_id, ctx.loc_cache):
            continue
        target_priv = str((ctx.target_node or {}).get("privacy_level") or "").strip().lower()
        loc_label_low = f"{ctx.eff_loc or ''} {(ctx.target_node or {}).get('name') or ''}".lower()
        is_private_room = bool(
            ctx.prop_at_node is not None
            or target_priv in ("private", "restricted", "discreet")
            or is_private_residence_node(ctx.target_node, ctx.eff_node_id)
            or (
                target_priv != "public"
                and any(k in loc_label_low for k in ("bedroom", "dorm room", "private suite", "private quarters"))
            )
        )
        if is_private_room:
            is_own_unlocked_res = False
            if r_row is not None or c_row is not None:
                merged_npc = merge_npc_records(r_row, c_row)
                npc_home = str(
                    merged_npc.get("home_node_id")
                    or parse_dict(merged_npc.get("basic_info")).get("home_node_id")
                    or ""
                ).strip()
                if npc_home and ctx.eff_node_id and residence_matches_node(npc_home, ctx.eff_node_id, ctx.nodes_by_id):
                    is_own_unlocked_res = can_materialize_npc_residence(
                        ctx.sid if ctx.sid > 0 else None,
                        merged_npc,
                        roster_row=r_row,
                        contact_row=c_row,
                        primary_property=ctx.prim_prop,
                        contacts=ctx.contacts,
                        person_ties=ctx.person_ties,
                        household_cache=ctx.household_cache,
                        player_last_name=ctx.player_last_name,
                    )
            if not is_own_unlocked_res:
                continue
        if r_row is None and c_row is None and not is_transient_synthetic and not (420 <= (int(ctx.safe_min) % 1440) < 1320):
            continue
        if not sched_info.get("is_off_duty"):
            if is_v2_mundane:
                merged_wp_npc = merge_npc_records(r_row, c_row)
                is_closed_world_wp = bool(
                    r_row is not None and str(r_row.get("origin") or "").strip().lower() != "legacy_adapter"
                )
                if is_closed_world_wp:
                    a_map_wp, (on_shift_wp, _) = ctx.get_anchor_eval(merged_wp_npc, force_anchor=True)
                    if a_map_wp is not None:
                        sched_nid_wp = _sched_node_for_now(a_map_wp, ctx)
                        at_sched_here = bool(
                            sched_nid_wp
                            and schedule_matches_node(
                                sched_nid_wp,
                                ctx.eff_node_id,
                                ctx.eff_loc,
                                ctx.nodes_by_id,
                                prop_at_node=ctx.prop_at_node,
                                resident_home_ids=ctx.resident_home_ids,
                            )
                        )
                        if not on_shift_wp and not at_sched_here:
                            continue
                else:
                    # Guard legacy_adapter & contact-only v2 mundane witnesses against matching.py's
                    # affinity >= 40 night-sleep bypass without modifying matching.py.
                    from mechanics.world.presence.schedules import is_npc_nocturnal_or_night_shift

                    wake_min_wp = int(get_scenario_wake_minute(ctx.scen_key) or 420)
                    safe_min_wp = int(ctx.safe_min or 0) % 1440
                    is_night_wp = safe_min_wp >= 1200 or safe_min_wp < wake_min_wp
                    v_phases_wp = [str(p).lower() for p in (wp.get("valid_time_phases") or ())]
                    night_allowed_wp = any(p in ("night", "midnight") for p in v_phases_wp)
                    if not night_allowed_wp and (r_row is not None or c_row is not None):
                        night_allowed_wp = bool(
                            is_npc_nocturnal_or_night_shift(
                                merged_wp_npc,
                                scen_key=ctx.scen_key,
                                current_day=ctx.safe_day,
                                session_id=None,
                            )
                        )
                    is_ext_fest_wp = False
                    if (
                        is_night_wp
                        and ctx.calendar_ctx is not None
                        and getattr(ctx.calendar_ctx, "extended_hours_active_now", False)
                        and (r_row is not None or c_row is not None)
                    ):
                        redir_nid_wp, redir_reason_wp, _ = resolve_npc_calendar_redirect(
                            ctx.calendar_ctx,
                            merged_wp_npc,
                            "",
                            in_mandatory_class=False,
                            is_stationary_on_shift=False,
                            active_events=ctx.active_events,
                        )
                        if redir_reason_wp == "festival_hub" and redir_nid_wp:
                            is_ext_fest_wp = True
                    if is_night_wp and not night_allowed_wp and not is_ext_fest_wp:
                        continue
            _hydrate_and_backfill_quest_waypoint_npc(
                ctx, base_stage_rec, t_npc, wp_node, r_row, c_row, cast_meta, syn_meta, is_transient_synthetic
            )
            ctx.stage(base_stage_rec, 3, "quest_pin")


def _ctx_residence_check(ctx: _PresenceContext, npc_rec: Mapping[str, Any]) -> bool:
    r_row, c_row = ctx.find_linked(
        npc_rec.get("person_key") or npc_rec.get("npc_id") or npc_rec.get("name")
    )
    return bool(
        can_materialize_npc_residence(
            ctx.sid if ctx.sid > 0 else None,
            npc_rec,
            roster_row=r_row or npc_rec,
            contact_row=c_row,
            primary_property=ctx.prim_prop,
            contacts=ctx.contacts,
            person_ties=ctx.person_ties,
            household_cache=ctx.household_cache,
            player_last_name=ctx.player_last_name,
        )
    )


def _resolve_tier4_doorbell(ctx: _PresenceContext) -> None:
    if not ctx.eff_node_id or ctx.eff_node_id == SHARED_ABSTRACT_RESIDENCE_NODE:
        return
    override_pin_aliases = ctx.tier2_aliases | ctx.tier3_crisis_aliases
    is_player_res = bool(
        ctx.prop_at_node is not None
        or (ctx.player_home_node_id and residence_matches_node(ctx.player_home_node_id, ctx.eff_node_id, ctx.nodes_by_id))
    )

    for r_row, c_row, merged_npc, aliases in ctx.unified_records:
        if aliases & ctx.casualty_keys:
            continue
        npc_home = str(merged_npc.get("home_node_id") or parse_dict(merged_npc.get("basic_info")).get("home_node_id") or "").strip()
        if is_player_res and not residence_matches_node(npc_home, ctx.eff_node_id, ctx.nodes_by_id):
            if any(ak in ctx.staged_by_key for ak in aliases) or (aliases & ctx.active_dialogue_partners):
                continue
            ov_drop = resolve_autonomy_node_override(
                merged_npc,
                session_id=ctx.sid,
                day=ctx.safe_day,
                block=ctx.block_key,
                scen_key=ctx.scen_key,
                active_ties_by_person=ctx.active_ties_by_person,
                roster_by_key=ctx.roster_by_key,
                active_events=ctx.active_events,
                has_active_rendezvous_or_quest=bool(aliases & override_pin_aliases),
                player_home_node_id=ctx.player_home_node_id or ctx.eff_node_id,
                calendar_ctx=ctx.calendar_ctx,
                current_minute=ctx.safe_min,
                residence_check_cb=lambda rec: _ctx_residence_check(ctx, rec),
            )
            a_map_d, _ = ctx.get_anchor_eval(merged_npc, force_anchor=True)
            sched_d = _sched_node_for_now(a_map_d, ctx)
            wants_dropby = bool(
                (isinstance(ov_drop, Mapping) and (ov_drop.get("is_dropby") or residence_matches_node(str(ov_drop.get("node_id") or ""), ctx.eff_node_id, ctx.nodes_by_id)))
                or (not ov_drop and sched_d and residence_matches_node(sched_d, ctx.eff_node_id, ctx.nodes_by_id))
            )
            if not wants_dropby:
                continue
            has_key = bool(
                (ctx.combined_spare_keys and ctx.sid > 0 and is_npc_active_spare_key_holder(ctx.sid, merged_npc, ctx.combined_spare_keys, contacts=ctx.contacts, person_ties=ctx.person_ties))
                or is_verified_household_cohabitant(ctx.sid, merged_npc, c_row, ctx.household_cache, ctx.player_hh_id, ctx.player_last_name)
            )
            npc_disp = str(merged_npc.get("name") or "").strip()
            drop_reason = str(ov_drop.get("reason") or "") if isinstance(ov_drop, Mapping) else ""
            is_storm_drop = bool(isinstance(ov_drop, Mapping) and ov_drop.get("is_storm_dropby"))
            if has_key:
                ev_extra: dict[str, Any] = {
                    "applicable": True,
                    "name": npc_disp,
                    "npc_id": str(merged_npc.get("npc_id") or ""),
                    "npc_name": npc_disp,
                    "doorbell_status": "spare_key_entry",
                    "entry_mode": "spare_key_entry",
                    "allowed": True,
                    "should_block_sleep": False,
                    "override_reason": "storm_dropby" if is_storm_drop else "spare_key",
                    "home_node_id": ctx.eff_node_id,
                }
                if drop_reason:
                    ev_extra["autonomy_reason"] = drop_reason
                ctx.doorbell_events.append(ev_extra)
                stage_extra: dict[str, Any] = {
                    "doorbell_status": "spare_key_entry",
                    "entry_mode": "spare_key_entry",
                }
                if drop_reason:
                    stage_extra["autonomy_reason"] = drop_reason
                    stage_extra["schedule_override_reason"] = drop_reason
                if is_storm_drop:
                    stage_extra["is_storm_dropby"] = True
                ctx.stage(merged_npc, 4, "doorbell_answered", extra=stage_extra)
            else:
                ev_ring: dict[str, Any] = {
                    "applicable": True,
                    "name": npc_disp,
                    "npc_id": str(merged_npc.get("npc_id") or ""),
                    "npc_name": npc_disp,
                    "doorbell_status": "npc_ringing_player_door",
                    "entry_mode": "doorbell_ringing",
                    "allowed": False,
                    "should_block_sleep": False,
                    "reason": "storm_dropby" if is_storm_drop else "player_doorbell_ringing",
                    "home_node_id": ctx.eff_node_id,
                }
                if drop_reason:
                    ev_ring["autonomy_reason"] = drop_reason
                ctx.doorbell_events.append(ev_ring)
                ring_extra: dict[str, Any] = {
                    "doorbell_status": "npc_ringing_player_door",
                    "entry_mode": "threshold_doorbell",
                    "at_threshold": True,
                    "stage_role": "threshold_visitor",
                }
                if drop_reason:
                    ring_extra["autonomy_reason"] = drop_reason
                    ring_extra["schedule_override_reason"] = drop_reason
                if is_storm_drop:
                    ring_extra["is_storm_dropby"] = True
                ctx.stage(merged_npc, 4, "doorbell_ringing", extra=ring_extra)
            continue
        if not residence_matches_node(npc_home, ctx.eff_node_id, ctx.nodes_by_id):
            continue

        is_unlocked = can_materialize_npc_residence(
            ctx.sid if ctx.sid > 0 else None,
            merged_npc,
            roster_row=r_row,
            contact_row=c_row,
            primary_property=ctx.prim_prop,
            contacts=ctx.contacts,
            person_ties=ctx.person_ties,
            household_cache=ctx.household_cache,
            player_last_name=ctx.player_last_name,
        )
        if not is_unlocked:
            if is_private_home_or_wilderness(ctx.target_node, ctx.eff_node_id, ctx.eff_loc, ctx.prop_at_node):
                ctx.blocked_sleeping_keys.update(aliases)
            continue

        if r_row is not None and str(r_row.get("origin") or "").lower() != "legacy_adapter":
            a_map, _ = ctx.get_anchor_eval(merged_npc, force_anchor=True, residence_unlocked_override=True)
            sched_nid = _sched_node_for_now(a_map, ctx)
        else:
            probe = dict(merged_npc)
            probe["residence_unlocked"] = True
            probe["_roster_premerged"] = True
            probe["_db_hydrated"] = True
            sched_nid = str(
                get_npc_scheduled_node_id(
                    probe,
                    current_minute=ctx.safe_min,
                    scen_key=ctx.scen_key,
                    current_day=ctx.safe_day,
                    session_id=None,
                    story_waypoints=ctx.story_wps_for_legacy,
                    active_events=ctx.active_events,
                    calendar_ctx=ctx.calendar_ctx,
                )
                or ""
            ).strip()

        dbell = check_doorbell_etiquette(
            ctx.sid,
            merged_npc,
            ctx.eff_node_id,
            current_day=ctx.safe_day,
            current_minute=ctx.safe_min,
            scen_key=ctx.scen_key,
            session=ctx.session_dict,
            has_active_override_pin=bool(aliases & override_pin_aliases),
            nodes_by_id=ctx.nodes_by_id,
            roster_row=r_row,
            roster_loaded=True,
            contact_row=c_row,
            contacts=ctx.contacts,
            contacts_loaded=True,
            person_ties=ctx.person_ties,
            primary_property=ctx.prim_prop,
            primary_property_loaded=ctx.prim_prop_loaded,
            spare_keys=ctx.combined_spare_keys,
            scheduled_node_id=sched_nid,
            household_cache=ctx.household_cache,
            player_household_id=ctx.player_hh_id,
            player_last_name=ctx.player_last_name,
            player_last_name_loaded=True,
            calendar_ctx=ctx.calendar_ctx,
        )
        if not dbell["applicable"]:
            continue
        ctx.doorbell_events.append(dbell)
        if dbell["should_block_sleep"]:
            ctx.blocked_sleeping_keys.update(aliases)
        elif dbell["allowed"]:
            ctx.stage(merged_npc, 4, "doorbell_answered", extra={"doorbell_status": dbell["doorbell_status"]})


def _record_discovery_if_needed(
    ctx: _PresenceContext,
    r_row: Mapping[str, Any] | None,
    day_kind: str,
    display_loc: str,
) -> None:
    if (
        r_row is None
        or not ctx.record_discovery
        or ctx.sid <= 0
        or not ctx.eff_node_id
        or ctx.eff_node_id == SHARED_ABSTRACT_RESIDENCE_NODE
        or not display_loc
    ):
        return
    existing_slots = (r_row.get("discovered_slots") or {}).get(day_kind, {})
    if existing_slots.get(ctx.block_key) != display_loc:
        npc_key = str(r_row.get("npc_key") or r_row.get("npc_id") or r_row.get("name") or "").strip()
        if npc_key:
            db.record_discovered_schedule_slot(
                ctx.sid, npc_key, day_kind, ctx.block_key, display_loc, turn_number=ctx.eff_turn
            )


def _resolve_legacy_scheduled_node(ctx: _PresenceContext, leg_npc: Mapping[str, Any]) -> str:
    probe = dict(leg_npc)
    probe["_db_hydrated"] = True
    probe["_roster_premerged"] = True
    sched_nid = str(
        get_npc_scheduled_node_id(
            probe,
            current_minute=ctx.safe_min,
            scen_key=ctx.scen_key,
            current_day=ctx.safe_day,
            session_id=None,
            story_waypoints=ctx.story_wps_for_legacy,
            active_events=ctx.active_events,
            calendar_ctx=ctx.calendar_ctx,
        )
        or ""
    ).strip()

    if sched_nid and sched_nid in ctx.nodes_by_id:
        return sched_nid
    if sched_nid and ctx.nodes_by_id:
        aliased = resolve_node_id_in_memory(sched_nid, ctx.nodes_by_id, prefer_facility=False, cache=ctx.loc_cache)
        if aliased:
            return aliased

    work_nid = str(probe.get("workplace_node_id") or "").strip()
    hang_nid = str(probe.get("hangout_node_id") or "").strip()
    home_nid = str(probe.get("home_node_id") or "").strip()
    if any(n and n in ctx.nodes_by_id for n in (work_nid, hang_nid, home_nid)):
        probe["use_anchor_schedule"] = True
        a_map = resolve_anchor_schedule_nodes(
            probe,
            current_day=ctx.safe_day,
            scen_key=ctx.scen_key,
            session_id=None,
            current_minute=ctx.safe_min,
            calendar_ctx=ctx.calendar_ctx,
        )
        fallback_nid = _sched_node_for_now(a_map, ctx)
        if fallback_nid:
            return fallback_nid
    return sched_nid


def _detect_legacy_calendar_override_reason(
    ctx: _PresenceContext,
    leg_npc: Mapping[str, Any],
    sched_nid: str,
) -> tuple[str, bool]:
    cal_ctx = ctx.calendar_ctx
    if cal_ctx is None or cal_ctx.is_temporal_stasis:
        return "", False
    is_break = bool(cal_ctx.campus_classes_suspended and not cal_ctx.unlock_campus_weekend)
    if cal_ctx.hub_festivals or cal_ctx.is_extreme_storm:
        probe = dict(leg_npc)
        probe["_db_hydrated"] = True
        probe["_roster_premerged"] = True
        base_map = get_npc_schedule_node_ids(
            probe,
            scen_key=ctx.scen_key,
            current_day=ctx.safe_day,
            current_minute=ctx.safe_min,
            session_id=None,
            calendar_ctx=cal_ctx,
        )
        phase_key = get_detailed_npc_time_phase(
            ctx.safe_min,
            current_day=ctx.safe_day,
            scen_key=ctx.scen_key,
            calendar_ctx=cal_ctx,
        )
        base_nid = str(base_map.get(phase_key) or base_map.get(ctx.block_key) or "").strip()
        in_mandatory_class = bool(
            is_high_school_setting(ctx.scen_key)
            and not is_weekend(ctx.safe_day)
            and not is_break
            and phase_key in ("morning", "class_afternoon")
        )
        redir_nid, ov_reason, _ = resolve_npc_calendar_redirect(
            cal_ctx,
            probe,
            base_nid,
            in_mandatory_class=in_mandatory_class,
            is_stationary_on_shift=False,
            active_events=ctx.active_events,
        )
        if ov_reason and redir_nid and redir_nid == sched_nid:
            return ov_reason, True
    if is_break and not is_weekend(ctx.safe_day) and is_high_school_setting(ctx.scen_key):
        return "school_break", True
    return "", False


def _roll_patron_target(
    blueprint: Mapping[str, Any],
    modifiers: Mapping[str, Any],
    *,
    session_id: int,
    safe_day: int,
    block_key: str,
    node_id: str,
) -> int:
    if modifiers.get("suppressed"):
        return 0
    mult = float(modifiers.get("patron_multiplier", 1.0))
    if mult <= 0.0:
        return 0
    patron_slots = blueprint.get("patron_slots") if isinstance(blueprint.get("patron_slots"), Mapping) else {}
    by_block = patron_slots.get("by_block") if isinstance(patron_slots.get("by_block"), Mapping) else {}
    rng_pair = by_block.get(block_key)
    if isinstance(rng_pair, (list, tuple)) and len(rng_pair) >= 2:
        try:
            lo = max(0, int(rng_pair[0]))
            hi = max(lo, int(rng_pair[1]))
        except (TypeError, ValueError):
            return 0
    elif isinstance(rng_pair, (int, float)):
        lo = hi = max(0, int(rng_pair))
    else:
        return 0
    if hi <= 0:
        return 0
    if lo == hi:
        base = lo
    else:
        span = hi - lo + 1
        base = lo + (_rotation_hash(session_id, safe_day, block_key, f"patron_target:{node_id}") % span)
    if base <= 0:
        return 0
    bonus = max(0, int(modifiers.get("patron_bonus") or 0))
    return max(0, int(round(base * mult)) + bonus)


def _select_zone_pool_for_ctx(
    ctx: _PresenceContext,
    node: Mapping[str, Any],
    zone_node: Mapping[str, Any],
    realm_node: Mapping[str, Any] | None,
    desired_count: int,
    existing_ids: set[str],
    *,
    facility_node_id: str | None = None,
    blueprint: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if ctx.sid <= 0 or desired_count <= 0:
        return []
    staged_zp = (ctx.staged_roster_ops or {}).get("zone_pool_seeds") or []
    if not ctx.persist_db and staged_zp:
        if db.is_in_readonly_uow():
            return []
        with db.UnitOfWork() as uow_conn:
            with db.savepoint(uow_conn, "sp_preview_zone_pool", rollback_always=True):
                for op in staged_zp:
                    if isinstance(op, Mapping) and op.get("zone_node_id"):
                        ensure_zone_citizen_pool_seeded(
                            ctx.sid,
                            str(op["zone_node_id"]),
                            scen_key=str(op.get("scen_key") or ctx.scen_key),
                            turn_number=int(op.get("turn_number") or 0),
                            allow_hidden=bool(op.get("allow_hidden")),
                            world_nodes=list(ctx.nodes_by_id.values()) if ctx.nodes_by_id else None,
                        )
                return select_zone_pool_patrons_for_node(
                    ctx.sid,
                    node,
                    zone_node=zone_node,
                    realm_node=realm_node,
                    scen_key=ctx.scen_key,
                    day=ctx.safe_day,
                    block_key=ctx.block_key,
                    desired_count=desired_count,
                    existing_ids=existing_ids,
                    facility_node_id=facility_node_id,
                    blueprint=blueprint,
                )
    return select_zone_pool_patrons_for_node(
        ctx.sid,
        node,
        zone_node=zone_node,
        realm_node=realm_node,
        scen_key=ctx.scen_key,
        day=ctx.safe_day,
        block_key=ctx.block_key,
        desired_count=desired_count,
        existing_ids=existing_ids,
        facility_node_id=facility_node_id,
        blueprint=blueprint,
    )


def _group_tier5_units(
    ctx: _PresenceContext,
    cands: list[dict[str, Any]],
) -> list[list[int]]:
    cands.sort(key=lambda c: c["priority"])
    by_alias: dict[str, int] = {}
    for idx, c in enumerate(cands):
        for ak in c["aliases"] | {c["key"]}:
            if ak:
                by_alias[ak] = idx

    paired_idx: set[int] = set()
    units: list[list[int]] = []
    for i, c in enumerate(cands):
        if i in paired_idx:
            continue
        partner_j: int | None = None
        for ak in (c["aliases"] | {c["key"]}):
            for t in ctx.active_ties_by_person.get(ak, ()):
                ttype = str(t.get("tie_type") or "").strip().lower()
                if ttype not in _PAIR_TIE_TYPES:
                    continue
                pa = str(t.get("person_a_key") or "").strip().lower()
                pb = str(t.get("person_b_key") or "").strip().lower()
                other_k = pb if pa == ak else pa
                if not other_k or other_k in ctx.tier2_aliases:
                    continue
                j = by_alias.get(other_k)
                if j is not None and j != i and j not in paired_idx:
                    partner_j = j
                    break
            if partner_j is not None:
                break

        if partner_j is not None:
            paired_idx.update((i, partner_j))
            name_i = str(c["npc"].get("name") or "")
            name_j = str(cands[partner_j]["npc"].get("name") or "")
            if name_j:
                c["extra"]["paired_with"] = name_j
            if name_i:
                cands[partner_j]["extra"]["paired_with"] = name_i
            units.append([i, partner_j])
        else:
            paired_idx.add(i)
            units.append([i])
    return units


def _apply_species_diversity_order(
    cands: list[dict[str, Any]],
    units: list[list[int]],
) -> list[list[int]]:
    from mechanics.characters.races import get_species_family

    def _unit_families(u: list[int]) -> list[str]:
        fams: list[str] = []
        for u_idx in u:
            npc_obj = cands[u_idx]["npc"]
            fams.append(get_species_family(str(npc_obj.get("race") or (npc_obj.get("basic_info") or {}).get("race") or "")))
        return fams

    def _is_ambient_unit(u: list[int]) -> bool:
        return all(int((cands[u_idx].get("priority") or (0,))[0]) >= 3 for u_idx in u)

    def _unit_tier(u: list[int]) -> int:
        return min(int((cands[u_idx].get("priority") or (0,))[0]) for u_idx in u)

    family_counts: dict[str, int] = {}
    reordered: list[list[int]] = []
    pending = list(units)
    while pending:
        head = pending.pop(0)
        head_fams = _unit_families(head)
        if _is_ambient_unit(head) and any(f != "human" and family_counts.get(f, 0) >= 2 for f in head_fams):
            head_tier = _unit_tier(head)
            swap_pos = next(
                (
                    p_i for p_i, cand_u in enumerate(pending)
                    if _is_ambient_unit(cand_u)
                    and _unit_tier(cand_u) == head_tier
                    and all(f == "human" or family_counts.get(f, 0) < 2 for f in _unit_families(cand_u))
                ),
                None,
            )
            if swap_pos is not None:
                chosen = pending.pop(swap_pos)
                pending.append(head)
                head = chosen
                head_fams = _unit_families(head)
        reordered.append(head)
        for f in head_fams:
            if f != "human":
                family_counts[f] = family_counts.get(f, 0) + 1
    return reordered


def _resolve_tier5_schedules(ctx: _PresenceContext) -> None:
    if not ctx.eff_node_id or ctx.eff_node_id == SHARED_ABSTRACT_RESIDENCE_NODE:
        return
    display_loc = format_node_display_label(ctx.eff_node_id, ctx.eff_loc, ctx.nodes_by_id)
    day_kind = "weekend" if is_weekend(ctx.safe_day) else "weekday"
    protected_aliases = ctx.tier2_aliases | ctx.tier3_crisis_aliases
    from mechanics.world.locations.realms import get_node_realm_id_in_memory, get_realm_rules
    _eff_realm_id = get_node_realm_id_in_memory(ctx.eff_node_id, ctx.nodes_by_id)
    _eff_realm_rules = get_realm_rules(ctx.nodes_by_id.get(_eff_realm_id)) if _eff_realm_id else {}
    _block_cross_realm_spillover = bool(_eff_realm_id and not _eff_realm_rules.get("npc_spillover", False))
    target_is_room = isinstance(ctx.target_node, Mapping) and str(ctx.target_node.get("node_type") or "").strip().upper() == "ROOM"
    node_name_low = str((ctx.target_node or {}).get("name") or "").strip().lower()
    eff_loc_low = str(ctx.eff_loc or display_loc or "").strip().lower()
    allow_roamers_here = not (
        target_is_room
        or is_civic_or_multi_wing_hub_node(ctx.target_node, ctx.scen_key)
        or any(bad in node_name_low or bad in eff_loc_low for bad in ROAMER_EXCLUDE_KEYWORDS)
    )
    room_is_shop = False
    if target_is_room and isinstance(ctx.target_node, Mapping):
        t_meta = parse_node_state(ctx.target_node)
        is_priv_room = bool(t_meta.get("is_player_residence")) or str(ctx.target_node.get("privacy_level") or "").strip().lower() == "private"
        probe_loc = display_loc or str(ctx.eff_loc or "")
        if "➔" not in probe_loc and "->" not in probe_loc and ctx.target_node.get("parent_id"):
            p_n = ctx.nodes_by_id.get(str(ctx.target_node["parent_id"]))
            if isinstance(p_n, Mapping) and p_n.get("name"):
                probe_loc = f"Zone ➔ {p_n['name']} ➔ {ctx.target_node.get('name') or ''}"
        room_is_shop = False if t_meta.get("is_player_residence") else bool(
            t_meta.get("has_merchant_shop")
            or t_meta.get("has_shop")
            or (not is_priv_room and (t_meta.get("is_minor_club_hq") or (probe_loc and location_has_merchant_shop(probe_loc, scen_key=ctx.scen_key))))
        )
    candidates: list[dict[str, Any]] = []
    fac_rooms_cache: dict[str, list[str]] = {}
    relocated_away_keys = collect_relocated_away_keys(
        ctx.session_dict,
        ctx.eff_node_id,
        safe_day=ctx.safe_day,
        safe_min=ctx.safe_min,
        block_key=ctx.block_key,
        nodes_by_id=ctx.nodes_by_id,
    )

    # Track 5A: Closed-world non-legacy `world_roster`
    for r_row, c_row, merged_npc, aliases in ctx.unified_records:
        if r_row is None:
            continue
        origin_val = str(r_row.get("origin") or "").strip().lower()
        status_val = str(r_row.get("staff_status") or "active").strip().lower()
        # `zone_pool` citizens are pulled on demand in Priority 3-4 via select_zone_pool_patrons_for_node().
        if origin_val in ("legacy_adapter", "zone_pool") or status_val != "active":
            continue
        r_bi = r_row.get("basic_info") if isinstance(r_row.get("basic_info"), dict) else {}
        if (
            r_bi.get("is_anomalous_entity")
            or str(r_row.get("npc_type") or r_bi.get("npc_type") or "").strip().lower() == "anomaly"
            or str(r_bi.get("anomalous_npc_tag") or "").strip().lower() == "anomaly_entity"
        ):
            continue
        if origin_val == "quest_seed":
            r_qid = str(r_bi.get("quest_id") or "").strip()
            if (r_qid and r_qid in ctx.inactive_quest_ids) or (aliases & ctx.defeated_quest_target_keys):
                continue
        if origin_val == "roaming_merchant" and not allow_roamers_here:
            continue
        if (aliases & ctx.casualty_keys) or (aliases & ctx.blocked_sleeping_keys) or any(ak in ctx.staged_by_key for ak in aliases):
            continue
        if (aliases & relocated_away_keys) and not (aliases & protected_aliases):
            continue

        a_map, (on_shift, work_nid) = ctx.get_anchor_eval(merged_npc, force_anchor=True)
        anchor_ov_reason, _ = ctx.get_anchor_override_meta(merged_npc)
        sched_nid = _sched_node_for_now(a_map, ctx)

        # F4: Evaluate ephemeral current-day D1/D3/D14 autonomy override cleanly without mutating anchor schedule
        ov = resolve_autonomy_node_override(
            merged_npc,
            session_id=ctx.sid,
            day=ctx.safe_day,
            block=ctx.block_key,
            scen_key=ctx.scen_key,
            active_ties_by_person=ctx.active_ties_by_person,
            roster_by_key=ctx.roster_by_key,
            active_events=ctx.active_events,
            has_active_rendezvous_or_quest=bool(aliases & protected_aliases),
            player_home_node_id=ctx.player_home_node_id,
            scheduled_node_id=sched_nid,
            calendar_ctx=ctx.calendar_ctx,
            current_minute=ctx.safe_min,
            residence_check_cb=lambda rec: _ctx_residence_check(ctx, rec),
        )
        # D10: Do not allow autonomy friend-visiting to crowd an active Tier 2 rendezvous NPC.
        if isinstance(ov, Mapping):
            vis_low = str(ov.get("visiting_npc") or "").strip().lower()
            ov_reason_str = str(ov.get("reason") or "")
            if vis_low and vis_low in ctx.tier2_aliases:
                ov = None
            elif (
                anchor_ov_reason in ("storm_shelter", "festival_hub")
                and ov_reason_str not in ("player_dropby", "storm_dropby", "birthday_gathering", "crisis_redirect", "birthday_dropby")
                and not bool(ov.get("is_festival_outing"))
            ):
                ov = None
        has_merch_arch = bool((r_row.get("basic_info") or {}).get("merchant_archetypes"))
        if has_merch_arch and work_nid:
            _w_node_chk = ctx.nodes_by_id.get(work_nid)
            if is_discreet_or_secluded_room(_w_node_chk):
                _w_pid = str((_w_node_chk or {}).get("parent_id") or "").strip()
                _w_parent = ctx.nodes_by_id.get(_w_pid) if _w_pid else None
                if _w_parent and str(_w_parent.get("node_type") or "").upper() == "ROOM":
                    work_nid = _w_pid
                    if sched_nid == str((_w_node_chk or {}).get("node_id") or ""):
                        sched_nid = _w_pid
        npc_key_str = str(r_row.get("person_key") or r_row.get("npc_id") or merged_npc.get("name") or "").strip().lower()
        pin_work_nid = resolve_facility_pinned_room(
            work_nid,
            merged_npc,
            ctx.nodes_by_id,
            eff_node_id=ctx.eff_node_id,
            session_id=ctx.sid,
            safe_day=ctx.safe_day,
            block_key=ctx.block_key,
            npc_key=npc_key_str,
            is_active_merchant=bool(on_shift and not ov and has_merch_arch),
            resident_home_ids=ctx.resident_home_ids,
            fac_rooms_cache=fac_rooms_cache,
        )
        eff_work_match = bool(
            not ov
            and on_shift
            and schedule_matches_node(
                pin_work_nid,
                ctx.eff_node_id,
                ctx.eff_loc,
                ctx.nodes_by_id,
                prop_at_node=ctx.prop_at_node,
                resident_home_ids=ctx.resident_home_ids,
            )
        )
        raw_eff_sched_nid = str(ov["node_id"]) if isinstance(ov, Mapping) and ov.get("node_id") else sched_nid
        eff_sched_nid = (
            raw_eff_sched_nid
            if isinstance(ov, Mapping) and ov.get("node_id")
            else resolve_facility_pinned_room(
                raw_eff_sched_nid,
                merged_npc,
                ctx.nodes_by_id,
                eff_node_id=ctx.eff_node_id,
                session_id=ctx.sid,
                safe_day=ctx.safe_day,
                block_key=ctx.block_key,
                npc_key=npc_key_str,
                is_active_merchant=bool(on_shift and not ov and has_merch_arch),
                resident_home_ids=ctx.resident_home_ids,
                fac_rooms_cache=fac_rooms_cache,
            )
        )
        sched_match = schedule_matches_node(
            eff_sched_nid,
            ctx.eff_node_id,
            ctx.eff_loc,
            ctx.nodes_by_id,
            prop_at_node=ctx.prop_at_node,
            resident_home_ids=ctx.resident_home_ids,
        )
        if target_is_room and has_merch_arch and work_nid and work_nid != ctx.eff_node_id:
            work_node_obj = ctx.nodes_by_id.get(work_nid)
            if not room_is_shop or (work_node_obj is not None and is_civic_or_multi_wing_hub_node(work_node_obj, ctx.scen_key)):
                eff_work_match = False
                if eff_sched_nid == work_nid or raw_eff_sched_nid == work_nid:
                    sched_match = False
        if not (eff_work_match or sched_match):
            continue
        if _block_cross_realm_spillover and not (aliases & protected_aliases):
            _home_ref_nid = str(
                r_row.get("workplace_node_id")
                or work_nid
                or sched_nid
                or ""
            ).strip()
            _npc_realm = get_node_realm_id_in_memory(_home_ref_nid, ctx.nodes_by_id) if _home_ref_nid else ""
            if _npc_realm and _npc_realm != _eff_realm_id:
                continue
            if not _npc_realm and origin_val == "roaming_merchant" and not _eff_realm_rules.get("is_primary_realm", True):
                continue

        aff_val = int((c_row or {}).get("relationship_score") or (c_row or {}).get("affinity") or merged_npc.get("affinity_score") or merged_npc.get("affinity") or 0)
        is_dropby = bool(isinstance(ov, Mapping) and ov.get("is_dropby"))
        is_active_merchant = bool(
            not ov
            and on_shift
            and has_merch_arch
            and (eff_work_match or (origin_val in ("roaming_merchant", "district_merchant") and sched_match))
        )
        is_on_shift_fixed_staff = bool(
            not ov
            and on_shift
            and eff_work_match
            and (
                origin_val in _FIXED_STAFF_ORIGINS
                or bool(r_bi.get("venue_slot_key"))
                or bool(r_bi.get("faction_scope"))
                or bool(r_bi.get("is_unique_proprietor") or r_row.get("is_unique_proprietor"))
            )
        )
        is_off_duty_nearby_staff = bool(
            sched_match
            and not is_active_merchant
            and not is_on_shift_fixed_staff
            and (origin_val in _FIXED_STAFF_ORIGINS or bool(r_bi.get("venue_slot_key")))
        )
        is_special_cast = bool(
            r_bi.get("is_special_agent")
            or r_bi.get("is_student_agent")
            or str(r_bi.get("anomalous_npc_tag") or "").strip().lower() in ("special_agent", "student_agent")
        )
        is_met_or_known = bool(
            r_row.get("met_in_person")
            or aff_val != 0
            or is_special_cast
            or origin_val in ("quest_seed", "roaming_merchant")
        )
        npc_key_str = str(r_row.get("person_key") or r_row.get("npc_id") or merged_npc.get("name") or "").strip().lower()
        rot_tie = (
            0
            if (is_dropby or is_active_merchant or is_on_shift_fixed_staff or is_met_or_known)
            else _rotation_hash(ctx.sid, ctx.safe_day, ctx.block_key, npc_key_str)
        )
        if is_dropby:
            prio_tier = 0
        elif is_active_merchant or is_on_shift_fixed_staff:
            prio_tier = 1
        elif is_met_or_known or is_off_duty_nearby_staff:
            prio_tier = 2
        elif origin_val in ("civic_staff", "campus_seed", "district_merchant"):
            prio_tier = 3
        else:
            prio_tier = 4

        is_break_today = bool(
            ctx.calendar_ctx is not None
            and not ctx.calendar_ctx.is_temporal_stasis
            and ctx.calendar_ctx.campus_classes_suspended
            and not ctx.calendar_ctx.unlock_campus_weekend
        )
        is_weekday_break_student = bool(
            is_break_today and not is_weekend(ctx.safe_day) and origin_val == "campus_seed"
        )
        eff_ov_reason = (
            str(ov.get("reason") or "")
            if isinstance(ov, Mapping)
            else (anchor_ov_reason or ("school_break" if is_weekday_break_student else ""))
        )
        is_temp_ov = bool(
            isinstance(ov, Mapping)
            or anchor_ov_reason in ("storm_shelter", "festival_hub", "festival_eve_prep", "winter_seasonal_pivot")
            or is_weekday_break_student
        )
        extra_meta: dict[str, Any] = {
            "is_on_active_shift": bool(on_shift and not ov),
        }
        if eff_ov_reason:
            extra_meta["schedule_override_reason"] = eff_ov_reason
        if is_temp_ov:
            extra_meta["is_temporary_override"] = True
        if isinstance(ov, Mapping):
            extra_meta["autonomy_reason"] = str(ov.get("reason") or "")
            if ov.get("visit_label"):
                extra_meta["autonomy_visit_label"] = str(ov["visit_label"])
            if is_dropby:
                extra_meta["is_autonomy_dropby"] = True
            if ov.get("is_storm_dropby"):
                extra_meta["is_storm_dropby"] = True
            if ov.get("is_birthday_gathering"):
                extra_meta["is_birthday_gathering"] = True
            if ov.get("is_birthday_dropby"):
                extra_meta["is_birthday_dropby"] = True
        candidates.append({
            "npc": merged_npc,
            "r_row": r_row,
            "priority": (prio_tier, -aff_val, rot_tie),
            "extra": extra_meta,
            "aliases": aliases,
            "key": npc_key_str,
        })

    # Track 5B: Materialized `legacy_adapter` rows + unlinked contacts + raw legacy pools (Ruling 6)
    legacy_candidates: list[tuple[dict[str, Any], dict[str, Any] | None, set[str]]] = []
    seen_legacy_keys: set[str] = set()

    for r_row, _, merged_npc, aliases in ctx.unified_records:
        if r_row is not None:
            origin_val = str(r_row.get("origin") or "").strip().lower()
            if origin_val != "legacy_adapter":
                continue
            status_val = str(r_row.get("staff_status") or "active").strip().lower()
            seen_legacy_keys.update(aliases)
            if status_val != "active":
                continue
            legacy_candidates.append((merged_npc, r_row, aliases))
        else:
            if aliases & ctx.closed_world_roster_keys:
                continue
            seen_legacy_keys.update(aliases)
            legacy_candidates.append((merged_npc, None, aliases))

    for leg_entry in ctx.raw_legacy_entries:
        aliases = npc_aliases(leg_entry)
        if not aliases or (aliases & seen_legacy_keys) or (aliases & ctx.closed_world_roster_keys):
            continue
        seen_legacy_keys.update(aliases)
        legacy_candidates.append((leg_entry, None, aliases))

    for leg_npc, linked_r_row, aliases in legacy_candidates:
        if is_deceased_or_arrested(leg_npc):
            continue
        if (aliases & ctx.casualty_keys) or (aliases & ctx.blocked_sleeping_keys) or any(ak in ctx.staged_by_key for ak in aliases):
            continue
        if (aliases & relocated_away_keys) and not (aliases & protected_aliases):
            continue

        sched_nid = _resolve_legacy_scheduled_node(ctx, leg_npc)
        if _block_cross_realm_spillover and not (aliases & protected_aliases):
            _leg_realm = get_node_realm_id_in_memory(str(sched_nid or ""), ctx.nodes_by_id) if sched_nid else ""
            if _leg_realm and _leg_realm != _eff_realm_id:
                continue
            if not _leg_realm and not _eff_realm_rules.get("is_primary_realm", True):
                continue
        leg_key = str((linked_r_row or {}).get("person_key") or leg_npc.get("npc_id") or leg_npc.get("name") or "").strip().lower()
        pin_leg_nid = resolve_facility_pinned_room(
            sched_nid,
            leg_npc,
            ctx.nodes_by_id,
            eff_node_id=ctx.eff_node_id,
            session_id=ctx.sid,
            safe_day=ctx.safe_day,
            block_key=ctx.block_key,
            npc_key=leg_key,
            resident_home_ids=ctx.resident_home_ids,
            fac_rooms_cache=fac_rooms_cache,
        )
        if not schedule_matches_node(
            pin_leg_nid,
            ctx.eff_node_id,
            ctx.eff_loc,
            ctx.nodes_by_id,
            prop_at_node=ctx.prop_at_node,
            resident_home_ids=ctx.resident_home_ids,
        ):
            continue

        sched_node = ctx.nodes_by_id.get(sched_nid)
        eff_node_obj = ctx.nodes_by_id.get(ctx.eff_node_id)
        if is_private_home_or_wilderness(sched_node, sched_nid, "", ctx.prop_at_node) or is_private_home_or_wilderness(
            eff_node_obj, ctx.eff_node_id, ctx.eff_loc, ctx.prop_at_node
        ):
            continue

        leg_key = str((linked_r_row or {}).get("person_key") or leg_npc.get("npc_id") or leg_npc.get("name") or "").strip().lower()
        leg_ov_reason, leg_temp_ov = _detect_legacy_calendar_override_reason(ctx, leg_npc, sched_nid)
        leg_extra: dict[str, Any] = {}
        if leg_ov_reason:
            leg_extra["schedule_override_reason"] = leg_ov_reason
        if leg_temp_ov:
            leg_extra["is_temporary_override"] = True
        candidates.append({
            "npc": leg_npc,
            "r_row": linked_r_row,
            "priority": (2, 0, _rotation_hash(ctx.sid, ctx.safe_day, ctx.block_key, leg_key)),
            "extra": leg_extra,
            "aliases": aliases,
            "key": leg_key,
        })

    # Pull-First Tier-5 allocation strictly within resolve_venue_bystander_cap():
    #   Priority 0-1: Drop-bys + active on-shift fixed staff / merchants
    #   Priority 2:   Known / Special Cast + off-duty nearby staff
    #   Priority 3-4: Zone-pool regulars (honoring blueprint + modifiers) & remaining ambient roster
    bystander_cap = resolve_venue_bystander_cap(
        ctx.target_node,
        ctx.eff_node_id,
        ctx.eff_loc,
        ctx.prop_at_node,
        calendar_ctx=ctx.calendar_ctx,
    )
    core_candidates = [c for c in candidates if int((c.get("priority") or (4,))[0]) <= 2]
    ambient_candidates = [c for c in candidates if int((c.get("priority") or (4,))[0]) >= 3]

    admitted = 0
    overflow = 0
    core_units = _group_tier5_units(ctx, core_candidates)
    for unit in core_units:
        if bystander_cap <= 0 or (admitted + len(unit) > bystander_cap):
            overflow += len(unit)
            for idx in unit:
                ctx.tier5_overflow_candidates.append(dict(core_candidates[idx]["npc"]))
            continue
        for idx in unit:
            c = core_candidates[idx]
            staged = ctx.stage(c["npc"], 5, "schedule", extra=c["extra"])
            if staged is not None:
                admitted += 1
                if c["r_row"] is not None and not c["extra"].get("is_temporary_override"):
                    _record_discovery_if_needed(ctx, c["r_row"], day_kind, display_loc)

    t_node_state = parse_node_state(ctx.target_node) if isinstance(ctx.target_node, Mapping) else {}
    is_bare_zone_node = bool(
        isinstance(ctx.target_node, Mapping)
        and str(ctx.target_node.get("node_type") or "").strip().upper() == "ZONE"
        and not t_node_state.get("venue_profile")
        and not t_node_state.get("npc_slots")
    )
    if bystander_cap > 0 and isinstance(ctx.target_node, Mapping) and not is_bare_zone_node:
        hier_roles = get_node_hierarchy_roles_in_memory(ctx.eff_node_id, ctx.nodes_by_id)
        zone_node = hier_roles.get("zone")
        realm_node = hier_roles.get("realm")
        facility_node = hier_roles.get("facility")
        parent_node = ctx.nodes_by_id.get(str(ctx.target_node.get("parent_id") or "").strip())
        blueprint = resolve_node_slot_blueprint(
            ctx.target_node,
            scen_key=ctx.scen_key,
            zone_node=zone_node,
            realm_node=realm_node,
            facility_node=facility_node,
            parent_node=parent_node,
        )
        target_node_probe = dict(ctx.target_node)
        if isinstance(zone_node, Mapping) and zone_node.get("node_id") and not target_node_probe.get("zone_id"):
            target_node_probe["zone_id"] = str(zone_node["node_id"])
        if _eff_realm_id and not target_node_probe.get("realm_id"):
            target_node_probe["realm_id"] = _eff_realm_id
        is_spirit_realm_node = bool(
            _eff_realm_id == "realm_veiled_spirit_world"
            or (ctx.calendar_ctx is not None and getattr(ctx.calendar_ctx, "is_spirit_realm", False))
        )
        heat_overlays = (
            build_quest_heat_overlays_for_node(
                ctx.active_quest_dossiers,
                target_node_probe,
                is_spirit_realm=is_spirit_realm_node,
            )
            if ctx.active_quest_dossiers
            else []
        )
        eff_world_scars: list[dict[str, Any]] = [
            dict(ws) for ws in (ctx.world_scars or ()) if isinstance(ws, Mapping)
        ]
        for ws in (ctx.session_dict.get("world_scars") or ()):
            if isinstance(ws, Mapping) and dict(ws) not in eff_world_scars:
                eff_world_scars.append(dict(ws))
        modifiers = evaluate_venue_slot_modifiers(
            target_node_probe,
            world_events=ctx.active_events,
            calendar_ctx=ctx.calendar_ctx,
            world_scars=eff_world_scars or None,
            quest_heat_overlays=heat_overlays or None,
            blueprint=blueprint,
        )
        heat_slots = [
            s
            for s in (modifiers.get("injected_staff_slots") or ())
            if isinstance(s, Mapping) and (s.get("injected_by_heat") or s.get("ephemeral"))
        ]
        if heat_slots and not modifiers.get("suppressed"):
            node_slug = slugify_key(ctx.eff_node_id) or "node"
            for slot_idx, slot_spec in enumerate(heat_slots, start=1):
                if admitted >= bystander_cap:
                    overflow += len(heat_slots) - slot_idx + 1
                    break
                slot_key = str(slot_spec.get("slot_key") or f"heat_lookout_{slot_idx}").strip()
                slot_qid = str(slot_spec.get("quest_id") or "").strip()
                slot_role = str(slot_spec.get("role") or "Opposition Lookout").strip()
                slot_pub_role = str(slot_spec.get("public_role") or slot_role).strip()
                slot_occ = str(slot_spec.get("occupation") or "Lookout").strip()
                slot_scope = str(slot_spec.get("faction_scope") or "opposition").strip()
                slot_fid = str(slot_spec.get("faction_id") or "").strip()
                slot_tag = str(slot_spec.get("anomalous_npc_tag") or "civilian").strip()
                base_name = f"{slot_pub_role} {slot_idx}" if len(heat_slots) > 1 else slot_pub_role
                eph_name = base_name
                if slugify_key(eph_name) in ctx.staged_by_key:
                    eph_name = f"{slot_pub_role} {slot_idx}"
                eph_id = f"ephemeral_heat:{node_slug}:{slugify_key(slot_qid) or 'q'}:{slugify_key(slot_key)}"
                eph_rec: dict[str, Any] = {
                    "npc_id": eph_id,
                    "name": eph_name,
                    "role": slot_role,
                    "occupation": slot_occ,
                    "public_role": slot_pub_role,
                    "origin": "heat_overlay",
                    "faction_scope": slot_scope,
                    "faction_id": slot_fid,
                    "anomalous_npc_tag": slot_tag,
                    "quest_id": slot_qid,
                    "basic_info": {
                        "role": slot_role,
                        "occupation": slot_occ,
                        "public_role": slot_pub_role,
                        "venue_slot_key": slot_key,
                        "faction_scope": slot_scope,
                        "faction_id": slot_fid,
                        "anomalous_npc_tag": slot_tag,
                        "quest_id": slot_qid,
                        "ephemeral": True,
                        "visual_hydrated": True,
                    },
                }
                eph_extra: dict[str, Any] = {
                    "is_ephemeral_heat_actor": True,
                    "ephemeral": True,
                    "injected_by_heat": True,
                    "faction_scope": slot_scope,
                    "faction_id": slot_fid,
                    "anomalous_npc_tag": slot_tag,
                    "quest_id": slot_qid,
                }
                staged_heat = ctx.stage(eph_rec, 5, "heat_overlay", extra=eph_extra)
                if staged_heat is not None:
                    admitted += 1
        target_patrons = _roll_patron_target(
            blueprint,
            modifiers,
            session_id=ctx.sid,
            safe_day=ctx.safe_day,
            block_key=ctx.block_key,
            node_id=ctx.eff_node_id,
        )
        patron_slots_bp = blueprint.get("patron_slots") if isinstance(blueprint.get("patron_slots"), Mapping) else {}
        occ_filter = patron_slots_bp.get("occupant_filter") if isinstance(patron_slots_bp.get("occupant_filter"), Mapping) else {}
        occ_origin = str(occ_filter.get("origin") or "").strip().lower()
        allow_zone_pool_patrons = (not occ_origin or occ_origin == "zone_pool")
        if (
            allow_zone_pool_patrons
            and isinstance(zone_node, Mapping)
            and not modifiers.get("suppressed")
            and float(modifiers.get("patron_multiplier", 1.0)) > 0.0
            and target_patrons > 0
        ):
            exclude_ids: set[str] = set(ctx.casualty_keys) | set(ctx.blocked_sleeping_keys)
            exclude_ids.update(relocated_away_keys - protected_aliases)
            for s_key, s_obj in ctx.staged_by_key.items():
                if s_key:
                    exclude_ids.add(str(s_key).strip().lower())
                if isinstance(s_obj, Mapping):
                    for fld in ("npc_id", "name"):
                        fv = str(s_obj.get(fld) or "").strip().lower()
                        if fv:
                            exclude_ids.add(fv)
            for ov_c in ctx.tier5_overflow_candidates:
                for fld in ("npc_id", "name"):
                    fv = str(ov_c.get(fld) or "").strip().lower()
                    if fv:
                        exclude_ids.add(fv)

            zp_candidates = _select_zone_pool_for_ctx(
                ctx,
                ctx.target_node,
                zone_node,
                realm_node,
                target_patrons,
                exclude_ids,
                facility_node_id=str((facility_node or {}).get("node_id") or "") or None,
                blueprint=blueprint,
            )
            zp_by_pair: dict[str, list[dict[str, Any]]] = {}
            for zp_row in zp_candidates:
                zp_bi = zp_row.get("basic_info") if isinstance(zp_row.get("basic_info"), Mapping) else {}
                pk = str(zp_bi.get("zone_pool_pair_key") or "").strip()
                if pk:
                    zp_by_pair.setdefault(pk, []).append(zp_row)
            zp_pair_partner: dict[str, str] = {}
            zp_units: list[list[dict[str, Any]]] = []
            seen_pair_keys: set[str] = set()
            for zp_row in zp_candidates:
                zp_bi = zp_row.get("basic_info") if isinstance(zp_row.get("basic_info"), Mapping) else {}
                pk = str(zp_bi.get("zone_pool_pair_key") or "").strip()
                if pk and len(zp_by_pair.get(pk) or ()) == 2:
                    if pk in seen_pair_keys:
                        continue
                    seen_pair_keys.add(pk)
                    pair_rows = zp_by_pair[pk]
                    id0 = str(pair_rows[0].get("npc_id") or "")
                    id1 = str(pair_rows[1].get("npc_id") or "")
                    nm0 = str(pair_rows[0].get("name") or "")
                    nm1 = str(pair_rows[1].get("name") or "")
                    if id0 and nm1:
                        zp_pair_partner[id0] = nm1
                    if id1 and nm0:
                        zp_pair_partner[id1] = nm0
                    zp_units.append(pair_rows)
                else:
                    zp_units.append([zp_row])

            for zp_unit in zp_units:
                if admitted + len(zp_unit) > bystander_cap:
                    overflow += len(zp_unit)
                    for ov_zp in zp_unit:
                        ctx.tier5_overflow_candidates.append(dict(ov_zp))
                    continue
                for zp_row in zp_unit:
                    zp_id = str(zp_row.get("npc_id") or "").strip()
                    zp_extra: dict[str, Any] = {"is_zone_pool_patron": True}
                    if zp_id in zp_pair_partner:
                        zp_extra["paired_with"] = zp_pair_partner[zp_id]
                    staged_zp = ctx.stage(zp_row, 5, "schedule", extra=zp_extra)
                    if staged_zp is not None:
                        admitted += 1
                    else:
                        overflow += 1
                        ctx.tier5_overflow_candidates.append(dict(zp_row))

    amb_units = _group_tier5_units(ctx, ambient_candidates)
    if bystander_cap > 0 and (admitted + sum(len(u) for u in amb_units)) > bystander_cap:
        amb_units = _apply_species_diversity_order(ambient_candidates, amb_units)
    for unit in amb_units:
        if bystander_cap <= 0 or (admitted + len(unit) > bystander_cap):
            overflow += len(unit)
            for idx in unit:
                ctx.tier5_overflow_candidates.append(dict(ambient_candidates[idx]["npc"]))
            continue
        for idx in unit:
            c = ambient_candidates[idx]
            staged = ctx.stage(c["npc"], 5, "schedule", extra=c["extra"])
            if staged is not None:
                admitted += 1
                if c["r_row"] is not None and not c["extra"].get("is_temporary_override"):
                    _record_discovery_if_needed(ctx, c["r_row"], day_kind, display_loc)
    ctx.tier5_overflow_count += overflow


def _resolve_tier6_crowd(ctx: _PresenceContext, present_list: list[dict[str, Any]]) -> tuple[str, str]:
    if not ctx.eff_node_id and not ctx.eff_loc:
        return "", "empty"
    if is_private_home_or_wilderness(ctx.target_node, ctx.eff_node_id, ctx.eff_loc, ctx.prop_at_node):
        return "", "empty"
    cal_active = (
        ctx.calendar_ctx
        if (ctx.calendar_ctx is not None and not getattr(ctx.calendar_ctx, "is_temporal_stasis", False))
        else None
    )
    eff_is_indoor: bool | None = None
    if cal_active is not None:
        if isinstance(ctx.target_node, Mapping) and ctx.target_node.get("is_enclosed") is not None:
            eff_is_indoor = bool(
                is_scene_sheltered_or_indoor(
                    None,
                    current_node=ctx.target_node,
                    location=ctx.eff_loc or ctx.eff_node_id,
                )
            )
        elif ctx.eff_node_id and isinstance(getattr(cal_active, "nodes_by_id", None), Mapping) and ctx.eff_node_id in cal_active.nodes_by_id:
            eff_is_indoor = bool(is_node_indoor(cal_active, ctx.eff_node_id, ctx.eff_loc))
        else:
            eff_is_indoor = bool(
                is_scene_sheltered_or_indoor(
                    None,
                    current_node=ctx.target_node if isinstance(ctx.target_node, Mapping) else None,
                    location=ctx.eff_loc or ctx.eff_node_id,
                )
            )
    flavor = format_venue_crowd_flavor(
        ctx.eff_node_id,
        ctx.eff_loc,
        ctx.scen_key,
        ctx.safe_min,
        calendar_ctx=ctx.calendar_ctx,
        is_indoor=eff_is_indoor,
        category=str((ctx.target_node or {}).get("category") or ""),
    )
    present_cnt = len(present_list)
    overflow_cnt = int(getattr(ctx, "tier5_overflow_count", 0) or 0)
    if present_cnt >= 5 and overflow_cnt >= 3:
        density = "packed"
    elif present_cnt >= 4 or overflow_cnt >= 1:
        density = "bustling"
    elif present_cnt >= 2:
        density = "moderate"
    else:
        density = "quiet"
    safe_min = int(getattr(ctx, "safe_min", 600) or 600) % 1440
    ext_active = bool(cal_active is not None and getattr(cal_active, "extended_hours_active_now", False))
    if not ext_active and (safe_min >= 1380 or safe_min < 300):
        probe = f"{ctx.eff_node_id} {ctx.eff_loc}".lower()
        if not any(k in probe for k in _NIGHT_LIVELY_KEYWORDS):
            downgrade = {"packed": "bustling", "bustling": "moderate", "moderate": "quiet", "quiet": "quiet"}
            density = downgrade.get(density, density)
    return flavor, density


def resolve_node_presence(
    session_id: int,
    node_id: str,
    location_str: str = "",
    current_day: int | None = None,
    current_minute: int | None = None,
    scen_key: str = "",
    party_names: set[str] | None = None,
    actions: list[Any] | None = None,
    session: dict[str, Any] | None = None,
    turn_number: int = 1,
    record_discovery: bool = True,
    persist_db: bool = True,
) -> dict[str, Any]:
    """
    Authoritative 6-tier pre-turn presence resolver for a target world node/location.
    Never honors unconfirmed 'travel to meet <NPC>' verbs; strictly respects Ruling 5 & Ruling 6.
    """
    _ = actions
    ctx = preload_presence_context(
        session_id=session_id,
        node_id=node_id,
        location_str=location_str,
        current_day=current_day,
        current_minute=current_minute,
        scen_key=scen_key,
        session=session,
        turn_number=turn_number,
        record_discovery=bool(record_discovery and persist_db),
        persist_db=persist_db,
    )
    _resolve_tier1_party(ctx, party_names)
    _resolve_tier2_rendezvous(ctx)
    _resolve_tier3_waypoints(ctx)
    _resolve_tier4_doorbell(ctx)
    _resolve_tier5_schedules(ctx)

    present_list = [ctx.staged_by_key[k] for k in ctx.staged_order]
    visual_patches: list[dict[str, Any]] = []
    _LAZY_HYDRATION_ORIGINS = (
        "district_merchant", "civic_staff", "roaming_citizen", "campus_seed",
        "roaming_merchant", "seeded", "quest_seed", "zone_pool",
    )
    needs_hydration = any(
        (
            str(npc_entry.get("origin") or "").strip().lower() in _LAZY_HYDRATION_ORIGINS
            or (npc_entry.get("basic_info") if isinstance(npc_entry.get("basic_info"), dict) else {}).get("visual_hydrated") is False
        )
        for npc_entry in present_list
    )
    session_coat_counts = (
        collect_session_species_coat_counts(
            0,
            extra_records=[m for _, _, m, _ in ctx.unified_records] + list(ctx.raw_legacy_entries),
            include_rosters=False,
        )
        if needs_hydration
        else None
    )
    for npc_entry in present_list:
        r_origin = str(npc_entry.get("origin") or "").strip().lower()
        r_basic = npc_entry.get("basic_info") if isinstance(npc_entry.get("basic_info"), dict) else {}
        if r_origin in _LAZY_HYDRATION_ORIGINS or r_basic.get("visual_hydrated") is False:
            patch = hydrate_roster_npc_on_scene(
                npc_entry,
                ctx.scen_key,
                used_coat_counts=session_coat_counts,
            )
            if isinstance(patch, dict):
                npc_entry["appearance"] = dict(patch["appearance"])
                npc_entry["traits"] = list(patch["traits"])
                merged_b = dict(r_basic)
                merged_b.update(patch["basic_info_updates"])
                npc_entry["basic_info"] = merged_b
                for k_extra in ("likes", "dislikes", "quirk", "drive"):
                    if k_extra in patch["basic_info_updates"]:
                        npc_entry[k_extra] = patch["basic_info_updates"][k_extra]
                visual_patches.append(patch)

    if visual_patches:
        if persist_db and ctx.sid > 0:
            db.hydrate_world_roster_visuals(ctx.sid, visual_patches)
        elif not persist_db:
            ctx.staged_roster_ops.setdefault("visual_hydrations", []).extend(visual_patches)

    lang_code = str(ctx.session_dict.get("language") or "en").strip().lower()
    max_per = _extract_max_party_per(ctx.session_dict, present_list)
    mins_left = _minutes_to_next_bell(ctx.safe_min, ctx.block_key)
    in_combat = bool(ctx.session_dict.get("in_combat"))
    in_erotic = bool(ctx.session_dict.get("in_erotic_scene"))
    from mechanics.social.conversation.activity_tags import detect_scene_crisis_flags, resolve_actor_activity_bundle
    has_active_breach, has_nearby_hostiles, is_high_tension = detect_scene_crisis_flags(
        ctx.session_dict,
        location=ctx.eff_loc or str((ctx.target_node or {}).get("name") or ""),
        node_id=ctx.eff_node_id or str((ctx.target_node or {}).get("node_id") or ""),
    )
    node_type_val = str((ctx.target_node or {}).get("node_type") or "")
    joined_partner_low = str(ctx.session_dict.get("joined_activity_npc") or "").strip().lower()
    joined_partners_set: set[str] = {joined_partner_low} if joined_partner_low else set()
    for jp in (ctx.session_dict.get("joined_activity_partners") or ()):
        jp_s = str(jp or "").strip().lower()
        if jp_s:
            joined_partners_set.add(jp_s)

    raw_phys = ctx.session_dict.get("physical_state") or (
        db.get_session_physical_state(ctx.sid) if (ctx.sid > 0 and present_list) else {}
    )
    phys_actors_by_low: dict[str, Mapping[str, Any]] = {}
    if isinstance(raw_phys, Mapping) and isinstance(raw_phys.get("actors"), Mapping):
        for ak, av in raw_phys["actors"].items():
            if isinstance(av, Mapping):
                ak_low = str(ak or "").strip().lower()
                if ak_low:
                    phys_actors_by_low[ak_low] = av
                ak_slug = slugify_key(ak_low)
                if ak_slug and ak_slug not in phys_actors_by_low:
                    phys_actors_by_low[ak_slug] = av

    for npc_entry in present_list:
        n_low = str(npc_entry.get("name") or "").strip().lower()
        nid_low = str(npc_entry.get("npc_id") or "").strip().lower()
        pk_low = str(npc_entry.get("person_key") or "").strip().lower()
        actor_phys = (
            phys_actors_by_low.get(n_low)
            or phys_actors_by_low.get(nid_low)
            or phys_actors_by_low.get(pk_low)
        )
        is_dp = bool(
            n_low in ctx.active_dialogue_partners
            or nid_low in ctx.active_dialogue_partners
        )
        rv_state = str(
            npc_entry.get("rendezvous_state")
            or (
                "waiting"
                if (int(npc_entry.get("presence_tier") or 5) == 2 or npc_entry.get("doorbell_status") == "npc_ringing_player_door")
                else ""
            )
        ).strip().lower()
        cal_ctx_act = ctx.calendar_ctx
        suspend_cls_act = bool(
            cal_ctx_act is not None
            and not cal_ctx_act.is_temporal_stasis
            and cal_ctx_act.campus_classes_suspended
            and not cal_ctx_act.unlock_campus_weekend
        )
        bundle = resolve_actor_activity_bundle(
            npc_entry,
            location=ctx.eff_loc or str((ctx.target_node or {}).get("name") or ""),
            node_type=node_type_val,
            scen_key=ctx.scen_key,
            time_block=ctx.block_key,
            stage_role=str(npc_entry.get("stage_role") or "room_bystander"),
            is_dialogue_partner=is_dp,
            is_joined_activity=bool((n_low and n_low in joined_partners_set) or (nid_low and nid_low in joined_partners_set)),
            is_combat=in_combat,
            is_erotic=in_erotic,
            paired_with=str(npc_entry.get("paired_with") or ""),
            rendezvous_state=rv_state,
            minutes_to_bell=mins_left,
            max_party_per=max_per,
            lang=lang_code,
            session_id=ctx.sid,
            day=ctx.safe_day,
            actor_physical_state=actor_phys,
            calendar_ctx=cal_ctx_act,
            current_node=ctx.target_node,
            is_on_shift=bool(npc_entry.get("is_on_active_shift")),
            schedule_override_reason=str(npc_entry.get("schedule_override_reason") or ""),
            suspend_school_classes=suspend_cls_act,
            has_active_breach=has_active_breach,
            has_nearby_hostiles=has_nearby_hostiles,
            is_high_tension=is_high_tension,
            is_companion=(int(npc_entry.get("presence_tier") or 5) == 1 or str(npc_entry.get("stage_role") or "") == "party_companion"),
        )
        npc_entry.update(bundle)

    crowd_flavor, crowd_density = _resolve_tier6_crowd(ctx, present_list)
    overflow_cands = list(getattr(ctx, "tier5_overflow_candidates", []) or [])
    overflow_cnt = int(getattr(ctx, "tier5_overflow_count", 0) or len(overflow_cands))
    crowd_state = {
        "density": crowd_density,
        "flavor": crowd_flavor,
        "overflow_count": overflow_cnt,
        "overflow_candidates": overflow_cands[:6],
    }
    return {
        "node_id": ctx.eff_node_id,
        "location": ctx.eff_loc,
        "present_npcs": present_list,
        "allowed_names": [n["name"] for n in present_list],
        "doorbell_events": ctx.doorbell_events,
        "crowd_flavor": crowd_flavor,
        "crowd_density": crowd_density,
        "crowd_overflow_count": overflow_cnt,
        "crowd_state": crowd_state,
        "time_block": ctx.block_key,
        "staged_roster_ops": dict(ctx.staged_roster_ops),
        "epistemic_matrix": dict(ctx.epistemic_matrix),
    }


__all__ = [
    "MAX_TIER5_BYSTANDERS",
    "resolve_venue_bystander_cap",
    "resolve_node_presence",
    "check_doorbell_etiquette",
    "is_node_descendant_in_memory",
    "resolve_node_id_in_memory",
    "preload_presence_context",
    "_preload_presence_context",
    "_PresenceContext",
]
