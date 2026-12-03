"""Pre-turn stage management: Authoritative spatial and NPC presence resolution before LLM generation."""
from __future__ import annotations
from contextlib import nullcontext
from typing import Any, Tuple, Optional
import copy
import json
import logging
import random
import re

import db
from mechanics.combat import is_in_combat
from game_engine.npcs.presence import classify_scene_npcs
from game_engine.core import _get_npc_name
from game_engine.prompts.turn_context import resolve_target_turn
from mechanics.world.locations import (
    RESERVED_STAGE_STATE_KEYS,
    extract_movement_destination,
    get_primary_location_name,
    get_zone_location_name,
    humanize_focal_point,
    is_location_engine_enabled,
    parse_tiered_location,
    resolve_player_actor_key,
)
from mechanics.world.venues.mobility import (
    get_session_dialogue_partners,
)
from mechanics.characters.persona.actor_card import derive_initial_micro_blocking
from mechanics.social.relationships.relationships_engine import safe_get_contacts
from mechanics.world.presence.schedules import get_time_block_key

log = logging.getLogger(__name__)


def _resolve_anchor_char_name(
    act_obj: Any,
    party: Any = None,
    fallback: str = "",
) -> str:
    """Resolves canonical character name for a player anchor record to avoid runtime DB lookups."""
    if isinstance(act_obj, dict):
        nm = str(act_obj.get("character_name") or act_obj.get("char_name") or "").strip()
        if nm:
            return nm
        raw_uid = act_obj.get("user_id")
        if raw_uid is not None and party:
            try:
                target_uid = int(raw_uid)
            except (TypeError, ValueError):
                target_uid = None
            if target_uid is not None:
                for item in party:
                    c_row = item[0] if isinstance(item, (tuple, list)) and item else item
                    if isinstance(c_row, dict) and str(c_row.get("user_id") or "") == str(target_uid):
                        p_nm = str(c_row.get("name") or "").strip()
                        if p_nm:
                            return p_nm
    return str(fallback or "").strip()


def _resolve_action_anchor_update(
    act_obj: Any,
    *,
    sess_id: Any,
    raw_curr: str,
    curr_node_id: Optional[str],
    scen_key: str,
    detailed_props: list[dict],
    char_name: str = "",
) -> dict[str, Any]:
    """Resolves micro-spatial anchor intent (`step_out`, `focal_point`, or `architectural_room`) for a single action."""
    from mechanics.world.locations.movement import resolve_hybrid_sublocation_or_focal_point
    from mechanics.world.locations.seeds import STEP_OUT_COVER_KEYWORDS, resolve_actor_anchor_prop

    act_lbl = act_obj.get("label", "") if isinstance(act_obj, dict) else str(act_obj or "")
    act_low = act_lbl.lower()
    act_sub = str(act_obj.get("sub_intent") or "").strip().lower() if isinstance(act_obj, dict) else ""
    act_int = str(act_obj.get("intent") or "").strip().lower() if isinstance(act_obj, dict) else ""
    act_slug = str(act_obj.get("target_prop_slug") or "").strip() if isinstance(act_obj, dict) else ""
    act_prop_action = str(act_obj.get("prop_action") or "").strip().lower() if isinstance(act_obj, dict) else ""

    is_step_out = (
        act_sub == "step_out_cover"
        or any(k in act_low for k in STEP_OUT_COVER_KEYWORDS)
    )
    if is_step_out:
        return {
            "matched": True,
            "kind": "step_out",
            "focal_point": "",
            "anchor_prop_slug": "",
            "cover_active": False,
            "location": raw_curr,
            "node_id": curr_node_id,
        }

    wants_cover = (
        act_prop_action == "hide"
        or bool(isinstance(act_obj, dict) and (act_obj.get("is_stealth") or act_obj.get("stance") == "stealth"))
        or act_sub == "hide"
        or act_int == "stealth_covert"
        or any(k in act_low for k in ("take cover", "hide behind", "duck behind", "crouch behind", "shelter behind", "slip behind"))
    )

    # Priority 1: Structured target_prop_slug (matches seeded room prop OR accepts plausible unlisted spot as ephemeral focal_point)
    if act_slug:
        anchor_info = resolve_actor_anchor_prop(
            act_slug,
            detailed_props,
            session_id=int(sess_id or 0),
            node_id=str(curr_node_id or ""),
            scenario_key=scen_key,
            char_name=char_name,
        )
        prop_info = anchor_info.get("prop_info") or {}
        can_cover = bool(prop_info.get("is_hiding_spot") or int(prop_info.get("cover_bonus") or 0) >= 2)
        if anchor_info.get("anchor_prop_slug") or anchor_info.get("anchor_prop_name"):
            is_eph = bool(anchor_info.get("is_ephemeral"))
            raw_fp_label = str(
                (anchor_info.get("anchor_prop_name") if is_eph else (anchor_info.get("matched_prop_name") or anchor_info.get("anchor_prop_name")))
                or act_slug
            )
            fp_label = humanize_focal_point(
                raw_fp_label,
                detailed_props=detailed_props,
                session_id=int(sess_id or 0),
                node_id=str(curr_node_id or ""),
                scenario_key=scen_key,
                char_name=char_name,
            )
            return {
                "matched": True,
                "kind": "focal_point",
                "focal_point": fp_label,
                "anchor_prop_slug": "" if is_eph else str(anchor_info.get("anchor_prop_slug") or ""),
                "is_ephemeral": is_eph,
                "cover_active": bool(wants_cover and can_cover),
                "location": raw_curr,
                "node_id": curr_node_id,
            }

    hybrid_res = resolve_hybrid_sublocation_or_focal_point(sess_id, raw_curr, curr_node_id, act_lbl, scen_key=scen_key)
    if not hybrid_res.get("matched"):
        return {"matched": False}
    if hybrid_res.get("kind") == "focal_point":
        fp_val = str(hybrid_res.get("focal_point") or "").strip()
        anchor_info = resolve_actor_anchor_prop(
            fp_val,
            detailed_props,
            session_id=int(sess_id or 0),
            node_id=str(curr_node_id or ""),
            scenario_key=scen_key,
            char_name=char_name,
        )
        is_eph = bool(anchor_info.get("is_ephemeral"))
        fp_val = humanize_focal_point(
            fp_val,
            detailed_props=detailed_props,
            session_id=int(sess_id or 0),
            node_id=str(curr_node_id or ""),
            scenario_key=scen_key,
            char_name=char_name,
        )
        prop_info = anchor_info.get("prop_info") or {}
        can_cover = bool(prop_info.get("is_hiding_spot") or int(prop_info.get("cover_bonus") or 0) >= 2)
        return {
            "matched": True,
            "kind": "focal_point",
            "focal_point": fp_val,
            "anchor_prop_slug": "" if is_eph else str(anchor_info.get("anchor_prop_slug") or ""),
            "is_ephemeral": is_eph,
            "cover_active": bool(wants_cover and can_cover),
            "location": hybrid_res.get("location") or raw_curr,
            "node_id": hybrid_res.get("node_id") or curr_node_id,
        }
    return hybrid_res


def _session_has_world_nodes(sess_id: Any) -> bool:
    if not sess_id:
        return False
    try:
        return bool(db.get_session_world_nodes(int(sess_id)))
    except Exception:
        return False


def _resolve_facility_node_for_stage(
    sess_id: Any,
    node_id: Optional[str] = None,
    location_str: str = "",
) -> Tuple[str, Optional[dict], str]:
    """Resolves `(facility_node_id, facility_or_target_node, resolved_target_node_id)`."""
    if not sess_id:
        return ("", None, str(node_id or "").strip())
    try:
        sid = int(sess_id)
    except (TypeError, ValueError):
        return ("", None, str(node_id or "").strip())
    target_nid = str(node_id or "").strip()
    if not target_nid and location_str:
        target_nid = str(db.resolve_node_id_from_location(sid, location_str) or "").strip()
    if not target_nid:
        return ("", None, "")
    target_node = db.get_world_node(sid, target_nid)
    if not isinstance(target_node, dict):
        return ("", None, target_nid)
    if str(target_node.get("node_type") or "").upper() == "ROOM" and target_node.get("parent_id"):
        parent_node = db.get_world_node(sid, str(target_node["parent_id"]))
        if isinstance(parent_node, dict) and str(parent_node.get("node_type") or "").upper() == "FACILITY":
            return (str(parent_node.get("node_id") or ""), parent_node, target_nid)
    return (target_nid, target_node, target_nid)


def _resolve_active_turn_1based(session: Optional[dict], default: int = 1) -> int:
    """Resolve active 1-based turn number, preferring `ctx.clock.target_turn` or `_target_turn` over stale pre-commit `turn_count`."""
    if not isinstance(session, dict):
        return max(1, int(default))
    if (
        session.get("_ctx") is not None
        or session.get("_target_turn") is not None
        or session.get("turn_count") is not None
        or isinstance(session.get("history"), list)
    ):
        return resolve_target_turn(None, session)
    return max(1, int(default))


def _merge_staged_roster_ops(dest: Optional[dict], src: Optional[dict]) -> dict:
    """Merge deferred pre-turn roster mutations without duplicating facility/merchant/slot entries."""
    out = dest if isinstance(dest, dict) else {}
    if not isinstance(src, dict):
        return out

    if src.get("venue_seeds"):
        bucket = out.setdefault("venue_seeds", [])
        seen_fids = {str(x.get("facility_node_id") or "") for x in bucket if isinstance(x, dict)}
        for item in src["venue_seeds"]:
            if not isinstance(item, dict):
                continue
            fid = str(item.get("facility_node_id") or "")
            if fid and fid not in seen_fids:
                seen_fids.add(fid)
                bucket.append(dict(item))

    if src.get("roaming_merchants"):
        bucket = out.setdefault("roaming_merchants", [])
        seen_keys = {
            (str(x.get("scen_key") or ""), int(x.get("turn_number") or 1))
            for x in bucket if isinstance(x, dict)
        }
        for item in src["roaming_merchants"]:
            if not isinstance(item, dict):
                continue
            key = (str(item.get("scen_key") or ""), int(item.get("turn_number") or 1))
            if key not in seen_keys:
                seen_keys.add(key)
                bucket.append(dict(item))

    if src.get("role_slot_fills"):
        bucket = out.setdefault("role_slot_fills", [])
        seen_sf = {
            (str(x.get("facility_node_id") or ""), str(x.get("role_title") or "").strip().lower())
            for x in bucket if isinstance(x, dict)
        }
        for item in src["role_slot_fills"]:
            if not isinstance(item, dict):
                continue
            key = (str(item.get("facility_node_id") or ""), str(item.get("role_title") or "").strip().lower())
            if key not in seen_sf:
                seen_sf.add(key)
                bucket.append(dict(item))

    if src.get("roster_upserts"):
        bucket = out.setdefault("roster_upserts", [])
        seen_ru = {str(x.get("name") or "").strip().lower() for x in bucket if isinstance(x, dict)}
        for item in src["roster_upserts"]:
            if not isinstance(item, dict):
                continue
            r_nm = str(item.get("name") or "").strip().lower()
            if r_nm and r_nm not in seen_ru:
                seen_ru.add(r_nm)
                bucket.append(dict(item))

    if src.get("population_seed"):
        bucket = out.setdefault("population_seed", [])
        seen_ps = {str(x.get("scen_key") or "") for x in bucket if isinstance(x, dict)}
        for item in src["population_seed"]:
            if isinstance(item, dict) and str(item.get("scen_key") or "") not in seen_ps:
                seen_ps.add(str(item.get("scen_key") or ""))
                bucket.append(dict(item))

    if src.get("quest_seed_backfills"):
        bucket = out.setdefault("quest_seed_backfills", [])
        seen_qsb = {
            str(x.get("npc_id") or x.get("name") or "").strip().lower()
            for x in bucket if isinstance(x, dict)
        }
        for item in src["quest_seed_backfills"]:
            if not isinstance(item, dict):
                continue
            qk = str(item.get("npc_id") or item.get("name") or "").strip().lower()
            if qk and qk not in seen_qsb:
                seen_qsb.add(qk)
                bucket.append(dict(item))

    if src.get("visual_hydrations"):
        bucket = out.setdefault("visual_hydrations", [])
        seen_vh = {
            str(x.get("npc_id") or x.get("name") or "").strip().lower()
            for x in bucket if isinstance(x, dict)
        }
        for item in src["visual_hydrations"]:
            if not isinstance(item, dict):
                continue
            vk = str(item.get("npc_id") or item.get("name") or "").strip().lower()
            if vk and vk not in seen_vh:
                seen_vh.add(vk)
                bucket.append(dict(item))

    return out


def _ensure_parent_facility_seeded(
    sess_id: int,
    target_node_id: Optional[str],
    scen_key: str,
    eff_day: int,
    eff_turn: int,
    *,
    staged_ops: Optional[dict] = None,
) -> None:
    """When inside a ROOM whose parent is a staffable FACILITY, ensure baseline venue staff is seeded."""
    if not sess_id or not target_node_id:
        return
    try:
        target_node = db.get_world_node(sess_id, target_node_id)
        if not isinstance(target_node, dict):
            return
        if str(target_node.get("node_type") or "").upper() != "ROOM" or not target_node.get("parent_id"):
            return
        parent_node = db.get_world_node(sess_id, str(target_node["parent_id"]))
        if not isinstance(parent_node, dict):
            return
        from mechanics.world.locations import location_has_merchant_shop
        from mechanics.world.venues.venue_templates import (
            is_civic_or_multi_wing_hub_node,
            is_node_staffable,
            parse_node_state,
        )
        from mechanics.world import ensure_venue_staff_seeded

        parent_nid = str(parent_node.get("node_id") or "")
        parent_is_hub = is_civic_or_multi_wing_hub_node(parent_node, scen_key=scen_key)
        t_meta = parse_node_state(target_node)
        is_priv_room = bool(t_meta.get("is_player_residence")) or str(target_node.get("privacy_level") or "").strip().lower() == "private"
        room_probe = f"Zone ➔ {parent_node.get('name') or ''} ➔ {target_node.get('name') or ''}"
        room_is_shop = False if t_meta.get("is_player_residence") else bool(
            t_meta.get("has_merchant_shop")
            or t_meta.get("has_shop")
            or (not is_priv_room and (t_meta.get("is_minor_club_hq") or location_has_merchant_shop(room_probe, scen_key=scen_key)))
        )

        target_seed_nid = ""
        if room_is_shop and (parent_is_hub or str(parent_node.get("category") or "").strip().lower() != "commercial"):
            if is_node_staffable(target_node, scen_key=scen_key):
                target_seed_nid = str(target_node.get("node_id") or "")
        elif not parent_is_hub and is_node_staffable(parent_node, scen_key=scen_key):
            target_seed_nid = parent_nid

        if target_seed_nid:
            pre_keys = (
                {
                    str(r.get("npc_id") or "").strip().lower()
                    for r in (db.get_world_roster(sess_id, include_legacy_rosters=False) or [])
                    if isinstance(r, dict) and r.get("npc_id")
                }
                if isinstance(staged_ops, dict)
                else set()
            )
            ensure_venue_staff_seeded(
                sess_id,
                target_seed_nid,
                scen_key=scen_key,
                current_day=eff_day,
                turn_number=eff_turn,
            )
            if isinstance(staged_ops, dict) and target_seed_nid:
                post_rows = db.get_world_roster(sess_id, include_legacy_rosters=False) or []
                created = any(
                    isinstance(r, dict)
                    and str(r.get("origin") or "").lower() == "venue_seed"
                    and str(r.get("npc_id") or "").strip().lower() not in pre_keys
                    for r in post_rows
                )
                if created:
                    _merge_staged_roster_ops(
                        staged_ops,
                        {
                            "venue_seeds": [{
                                "facility_node_id": target_seed_nid,
                                "scen_key": scen_key,
                                "current_day": eff_day,
                                "turn_number": eff_turn,
                            }]
                        },
                    )
    except Exception:
        pass


def _run_stage_presence_check(
    sess_id: int,
    target_node_id: Optional[str],
    location_str: str,
    curr_day: int,
    curr_min: Optional[int],
    scen_key: str,
    party_names: set[str],
    actions: list,
    session: dict,
    eff_turn: int,
    *,
    persist_db: bool,
    staged_ops: Optional[dict] = None,
) -> dict:
    """Resolve 6-tier presence cleanly; roll back parent-facility pre-seeding via SAVEPOINT when `persist_db=False`."""
    from mechanics.world import resolve_node_presence

    if persist_db:
        _ensure_parent_facility_seeded(int(sess_id), target_node_id, scen_key, curr_day, eff_turn)
        return resolve_node_presence(
            int(sess_id),
            target_node_id or "",
            location_str=location_str or "",
            current_day=curr_day,
            current_minute=curr_min,
            scen_key=scen_key,
            party_names=party_names,
            actions=actions,
            session=session,
            turn_number=eff_turn,
            record_discovery=True,
            persist_db=True,
        )

    with db.UnitOfWork() as uow_conn:
        with db.savepoint(uow_conn, "sp_stage_presence", rollback_always=True):
            _ensure_parent_facility_seeded(
                int(sess_id),
                target_node_id,
                scen_key,
                curr_day,
                eff_turn,
                staged_ops=staged_ops,
            )
            pres_res = resolve_node_presence(
                int(sess_id),
                target_node_id or "",
                location_str=location_str or "",
                current_day=curr_day,
                current_minute=curr_min,
                scen_key=scen_key,
                party_names=party_names,
                actions=actions,
                session=session,
                turn_number=eff_turn,
                record_discovery=False,
                persist_db=False,
            )
            if isinstance(pres_res, dict) and pres_res.get("staged_roster_ops") and isinstance(staged_ops, dict):
                _merge_staged_roster_ops(staged_ops, pres_res["staged_roster_ops"])
            return pres_res


def _spawn_canonical_role_npc_pre_turn(
    session: dict,
    role_title: str,
    effective_location: str,
    *,
    persist_db: bool = True,
    strict_facility: bool = False,
    facility_node_id: Optional[str] = None,
    staged_ops: Optional[dict] = None,
) -> dict:
    """
    Resolves or slot-fills a canonical named NPC for a role interaction
    (e.g. ActionCommand.spawns_npc_role == 'barista'), registering them ONLY in
    `world_roster` (`origin='role_slot_fill'`, `tier_status='acquaintance'`) and
    Lorebook (`lorebook_entities`), never prematurely in `contacts`.
    """
    from catalogs import namegen
    from mechanics.characters.persona import (
        infer_contact_gender,
        split_traits_and_preferences,
    )
    from mechanics.intimacy import normalize_appearance
    from mechanics.characters.rosters.roster_tags import (
        AGE_GROUP_YOUNG_ADULT,
        derive_age_group,
        is_adult_age_group,
        is_school_scenario,
        normalize_age_group,
        normalize_standing,
    )

    scen_key = session.get("scenario", "fantasy") if isinstance(session, dict) else "fantasy"
    sess_id = session.get("id") if isinstance(session, dict) else None
    clean_role = str(role_title or "Local Resident").strip().title()
    eff_day = max(1, int(session.get("current_day", 1) or 1)) if isinstance(session, dict) else 1
    eff_min = (
        int(session.get("current_minute"))
        if isinstance(session, dict) and session.get("current_minute") is not None
        else 480
    )
    eff_turn = _resolve_active_turn_1based(session, default=1)
    role_slug_key = re.sub(r"[^a-z0-9]+", "_", clean_role.lower()).strip("_")

    def _build_npc_dict_from_roster(row: dict) -> dict:
        r_name = str(row.get("name") or "").strip()
        r_basic = dict(row.get("basic_info") or {})
        r_role = str(row.get("role") or r_basic.get("role") or clean_role).strip()
        r_gender = str(row.get("gender") or r_basic.get("gender") or "female").strip().lower()
        r_race = str(row.get("race") or "human").strip() or "human"
        r_traits = list(row.get("traits") or [])
        r_prefs = list(row.get("preferences") or [])
        if not r_traits:
            r_traits, gen_prefs = split_traits_and_preferences(
                [], [], role=r_role, race=r_race, seed_str=f"{r_name}_{r_role}_{effective_location}"
            )
            if not r_prefs:
                r_prefs = gen_prefs
        r_grade = str(row.get("grade") or r_basic.get("grade") or "").strip()
        if not r_grade and is_school_scenario(scen_key):
            derived_st = normalize_standing(r_role, "", scen_key=scen_key)
            r_grade = derived_st if derived_st in ("Faculty", "Staff", "Citizen") else "Citizen"
        r_age = (
            normalize_age_group(row.get("age_group") or r_basic.get("age_group"))
            or derive_age_group(grade=r_grade, role=r_role, scen_key=scen_key)
        )
        r_app = dict(row.get("appearance") or {})
        if not r_app:
            r_app = normalize_appearance(
                {}, gender=r_gender, race=r_race, desc=f"{r_name} ({r_role})",
                scen_key=scen_key, traits=r_traits, role=r_role, age_group=r_age,
            )
        r_basic.setdefault("role", r_role)
        r_basic.setdefault("grade", r_grade)
        r_basic.setdefault("age_group", r_age)
        r_basic.setdefault("gender", r_gender)
        r_basic.setdefault("location", effective_location)
        r_basic["met_in_person"] = True
        return {
            "npc_id": str(row.get("npc_id") or re.sub(r"[^a-z0-9]+", "_", r_name.lower()).strip("_")),
            "name": r_name,
            "role": r_role,
            "grade": r_grade,
            "age_group": r_age,
            "gender": r_gender,
            "race": r_race,
            "origin": str(row.get("origin") or "role_slot_fill"),
            "tier_status": str(row.get("tier_status") or "acquaintance"),
            "workplace_node_id": str(row.get("workplace_node_id") or ""),
            "demeanor": str(r_app.get("intimate_demeanor") or "attentive"),
            "traits": r_traits,
            "unlocked_traits": list(row.get("unlocked_traits") or r_traits[:2]),
            "preferences": r_prefs,
            "appearance": r_app,
            "location": effective_location,
            "status_effects": ["Present"],
            "stage_role": "active_partner",
            "attention_ring": "ring_1_primary",
            "basic_info": r_basic,
        }

    has_spatial_graph = _session_has_world_nodes(sess_id)
    fac_nid = str(facility_node_id or "").strip()
    fac_node = db.get_world_node(int(sess_id), fac_nid) if (sess_id and fac_nid) else None
    if sess_id and not fac_nid and has_spatial_graph:
        sess_nid = session.get("current_node_id") if isinstance(session, dict) else None
        fac_nid, fac_node, _ = _resolve_facility_node_for_stage(sess_id, sess_nid, effective_location)

    if sess_id and fac_nid:
        try:
            from mechanics.world import ensure_venue_staff_seeded, slot_fill_custom_action_role
            from mechanics.world.venues.venue_templates import is_node_staffable

            ctx_mgr = db.UnitOfWork() if not persist_db else nullcontext(None)
            with ctx_mgr as uow_conn:
                sp_ctx = (
                    db.savepoint(uow_conn, "sp_preturn_role_fill", rollback_always=True)
                    if (not persist_db and uow_conn is not None)
                    else nullcontext()
                )
                with sp_ctx:
                    if isinstance(fac_node, dict) and is_node_staffable(fac_node, scen_key=scen_key):
                        ensure_venue_staff_seeded(
                            int(sess_id), fac_nid, scen_key=scen_key, current_day=eff_day, turn_number=eff_turn
                        )
                    slot_row = slot_fill_custom_action_role(
                        int(sess_id),
                        fac_nid,
                        clean_role,
                        scen_key=scen_key,
                        current_day=eff_day,
                        current_minute=eff_min,
                        turn_number=eff_turn,
                    )
                    if not isinstance(slot_row, dict) or not slot_row.get("name"):
                        if strict_facility:
                            return {}
                    else:
                        npc_dict = _build_npc_dict_from_roster(slot_row)
                        lore_desc = f"{npc_dict['name']} ({npc_dict['role']}) encountered at {effective_location}."
                        db.upsert_lorebook_entity(
                            session_id=int(sess_id),
                            entity_type="person",
                            name=npc_dict["name"],
                            description=lore_desc,
                            disposition="neutral",
                            gender=npc_dict["gender"],
                            appearance=npc_dict["appearance"],
                            traits=npc_dict["unlocked_traits"],
                        )
                        if not persist_db and uow_conn is not None and isinstance(staged_ops, dict):
                            staged_ops.setdefault("role_slot_fills", []).append({
                                "facility_node_id": fac_nid,
                                "role_title": clean_role,
                                "scen_key": scen_key,
                                "current_day": eff_day,
                                "current_minute": eff_min,
                                "turn_number": eff_turn,
                                "name": npc_dict["name"],
                                "lorebook_description": lore_desc,
                                "gender": npc_dict["gender"],
                                "appearance": npc_dict["appearance"],
                                "traits": npc_dict["unlocked_traits"],
                            })
                        return npc_dict
        except Exception as _sf_err:
            log.debug("Closed-world slot-fill skipped (%s): %s", clean_role, _sf_err)
            if strict_facility:
                return {}

    if strict_facility:
        return {}

    # Unseeded/legacy session fallback (no spatial graph nodes): check existing world_roster first so role repeats reuse cleanly
    matched_seed_char = None
    if sess_id:
        try:
            existing_wr = db.get_world_roster(sess_id, include_legacy_rosters=False) or []
            for wr in existing_wr:
                if not isinstance(wr, dict) or not wr.get("name"):
                    continue
                wr_basic = wr.get("basic_info") if isinstance(wr.get("basic_info"), dict) else {}
                wr_role = str(wr.get("role") or wr_basic.get("role") or "").lower()
                if (
                    str(wr.get("origin") or "").lower() == "role_slot_fill"
                    and str(wr_basic.get("slot_fill_role_key") or "").lower() == role_slug_key
                ) or (clean_role.lower() in wr_role or (wr_role and wr_role in clean_role.lower())):
                    return _build_npc_dict_from_roster(wr)

            fac_chars = db.get_school_characters_by_facility(sess_id, effective_location, limit=10) if hasattr(db, "get_school_characters_by_facility") else []
            roster_chars = db.get_school_roster(sess_id) if hasattr(db, "get_school_roster") else []
            all_contacts = safe_get_contacts(sess_id, ensure_scene=False)
            eff_low = str(effective_location or "").lower()
            local_contacts = [
                c for c in all_contacts
                if isinstance(c, dict) and eff_low and str((c.get("basic_info") or {}).get("location") or c.get("location") or "").lower() in eff_low
            ]
            for c in local_contacts + (fac_chars or []) + all_contacts + (roster_chars or []):
                if not isinstance(c, dict) or not c.get("name"):
                    continue
                c_role = str(c.get("role") or (c.get("basic_info") or {}).get("role") or "").lower()
                c_club = str(c.get("club") or (c.get("basic_info") or {}).get("club") or "").lower()
                role_toks = set(re.findall(r'[a-z]{3,}', clean_role.lower())) - {"the", "and", "for"}
                is_match = clean_role.lower() in c_role or (c_role and c_role in clean_role.lower())
                if not is_match and role_toks:
                    if any(re.search(rf"\b{re.escape(t)}\b", c_role) or re.search(rf"\b{re.escape(t)}\b", c_club) for t in role_toks if t not in ("rep", "club", "student", "member", "representative")):
                        is_match = True
                if is_match:
                    from mechanics.characters.rosters.employment_policy import is_prohibited_teen_civilian_assignment
                    from mechanics.world.locations.access_gate import can_npc_stage_at_facility

                    if is_prohibited_teen_civilian_assignment(
                        c,
                        role=clean_role,
                        workplace_node_id=fac_nid or "",
                        workplace_name=effective_location,
                        scen_key=scen_key,
                    ):
                        continue
                    c_club_fac = str(
                        c.get("club") or c.get("faction") or (c.get("basic_info") or {}).get("club") or (c.get("basic_info") or {}).get("faction") or ""
                    ).strip().lower()
                    loc_fac_low = f"{fac_nid or ''} {effective_location}".lower()
                    if ("loc_agency_hq" in loc_fac_low or "m.c.o.a" in loc_fac_low) and c_club_fac and not any(
                        tok in c_club_fac for tok in ("m.c.o.a", "oversight", "public_agency")
                    ):
                        continue
                    if not can_npc_stage_at_facility(c, effective_location, session=session, current_minute=eff_min, scen_key=scen_key):
                        continue
                    if c.get("appearance") and isinstance(c.get("appearance"), dict):
                        matched_grade = str(c.get("grade") or (c.get("basic_info") or {}).get("grade") or "").strip()
                        if not matched_grade:
                            matched_grade = normalize_standing(c.get("role") or clean_role, "", scen_key=scen_key)
                        matched_age = c.get("age_group") or (c.get("basic_info") or {}).get("age_group") or derive_age_group(grade=matched_grade, role=c.get("role") or clean_role, scen_key=scen_key)
                        b_info = dict(c.get("basic_info") or {})
                        b_info.setdefault("role", c.get("role") or clean_role)
                        b_info.setdefault("grade", matched_grade)
                        b_info.setdefault("age_group", matched_age)
                        b_info.setdefault("location", effective_location)
                        return {
                            "name": c["name"],
                            "role": c.get("role") or (c.get("basic_info") or {}).get("role") or clean_role,
                            "grade": matched_grade,
                            "age_group": matched_age,
                            "gender": c.get("gender") or (c.get("basic_info") or {}).get("gender") or "female",
                            "appearance": c.get("appearance") or {},
                            "traits": c.get("traits") or [],
                            "unlocked_traits": c.get("unlocked_traits") or (c.get("traits") or [])[:2],
                            "basic_info": b_info,
                            "status_effects": ["Present"],
                            "stage_role": "active_partner",
                            "attention_ring": "ring_1_primary",
                        }
                    matched_seed_char = c
                    break
        except Exception:
            pass

    if matched_seed_char:
        npc_name = str(matched_seed_char.get("name") or "").strip() or namegen.generate_person_name(scenario=scen_key)
        clean_role = str(matched_seed_char.get("role") or (matched_seed_char.get("basic_info") or {}).get("role") or clean_role).strip()
        gender = str(matched_seed_char.get("gender") or "").strip().lower() or infer_contact_gender({"name": npc_name, "basic_info": {"role": clean_role}}) or "female"
        race_val = str(matched_seed_char.get("race") or "human").strip() or "human"
    else:
        role_words = set(re.findall(r"[a-z]+", clean_role.lower()))
        role_gender_hint = ""
        if role_words & {
            "waitress", "actress", "hostess", "priestess", "headmistress", "mistress",
            "barmaid", "maid", "queen", "princess", "lady", "madam", "madame",
            "sister", "mother", "matron", "girl", "woman", "heroine",
        }:
            role_gender_hint = "female"
        elif role_words & {
            "waiter", "host", "priest", "headmaster", "master", "barman",
            "king", "prince", "lord", "sir", "father", "brother", "boy", "man", "gentleman",
        }:
            role_gender_hint = "male"
        else:
            player_gen = db.get_session_player_gender(sess_id) if sess_id else ""
            from catalogs.scenario_data import resolve_scenario_npc_gender
            role_gender_hint = resolve_scenario_npc_gender(scen_key, player_gen, rng=random)
        npc_name = namegen.generate_person_name(scenario=scen_key, gender=role_gender_hint)
        gender = role_gender_hint or infer_contact_gender({"name": npc_name, "basic_info": {"role": clean_role}}) or "female"
        from mechanics.characters.races import normalize_race
        race_val = normalize_race("", scen_key, seed=f"{sess_id or 0}:{npc_name.lower()}") or "human"

    traits, prefs = split_traits_and_preferences(
        [],
        [],
        role=clean_role,
        race=race_val,
        seed_str=f"{npc_name}_{clean_role}_{effective_location}",
    )
    char_grade = str((matched_seed_char or {}).get("grade") or ((matched_seed_char or {}).get("basic_info") or {}).get("grade") or "").strip()
    from mechanics.characters.rosters.employment_policy import (
        is_prohibited_teen_civilian_role,
        is_prohibited_teen_civilian_workplace,
    )

    is_prohibited_for_teen = is_prohibited_teen_civilian_role(clean_role) or is_prohibited_teen_civilian_workplace(
        fac_nid or "", effective_location
    )
    if is_prohibited_for_teen and char_grade.lower() in ("freshman", "sophomore", "junior", "senior", "student", "youth peer", ""):
        derived_st = normalize_standing(clean_role, "", scen_key=scen_key)
        char_grade = "Staff" if derived_st == "Staff" else "Citizen"
    elif is_school_scenario(scen_key) and not char_grade:
        derived_standing = normalize_standing(clean_role, "", scen_key=scen_key)
        if derived_standing in ("Faculty", "Staff", "Citizen"):
            char_grade = derived_standing
        else:
            if is_adult_age_group(derive_age_group(grade="", role=clean_role, scen_key=scen_key)):
                char_grade = "Citizen"
            elif any(k in effective_location.lower() for k in ("school", "academy", "classroom", "campus", "courtyard", "cafeteria", "gate", "field", "gym", "hall")):
                char_grade = "Sophomore"
            else:
                char_grade = "Citizen"
    derived_role_age = derive_age_group(grade=char_grade, role=clean_role, scen_key=scen_key)
    if is_prohibited_for_teen and not is_adult_age_group(derived_role_age):
        role_only_age = derive_age_group(grade="", role=clean_role, scen_key=scen_key)
        char_age_group = role_only_age if is_adult_age_group(role_only_age) else AGE_GROUP_YOUNG_ADULT
    else:
        char_age_group = derived_role_age

    app_dict = normalize_appearance(
        {},
        gender=gender,
        race=race_val,
        desc=f"{npc_name} ({clean_role})",
        scen_key=scen_key,
        traits=traits,
        role=clean_role,
        age_group=char_age_group,
    )
    demeanor = str(app_dict.get("intimate_demeanor") or "attentive")
    slug_id = re.sub(r"[^a-z0-9]+", "_", npc_name.lower()).strip("_")

    npc_dict = {
        "npc_id": slug_id,
        "name": npc_name,
        "role": clean_role,
        "grade": char_grade,
        "age_group": char_age_group,
        "gender": gender,
        "race": race_val,
        "origin": "role_slot_fill",
        "tier_status": "acquaintance",
        "demeanor": demeanor,
        "traits": traits,
        "unlocked_traits": traits[:2],
        "preferences": prefs,
        "appearance": app_dict,
        "location": effective_location,
        "status_effects": ["Present"],
        "stage_role": "active_partner",
        "attention_ring": "ring_1_primary",
        "basic_info": {
            "role": clean_role,
            "grade": char_grade,
            "age_group": char_age_group,
            "gender": gender,
            "location": effective_location,
            "slot_fill_role_key": role_slug_key,
            "met_in_person": True,
        },
    }

    if sess_id:
        roster_payload = {
            "npc_id": slug_id,
            "name": npc_name,
            "gender": gender,
            "race": race_val,
            "role": clean_role,
            "origin": "role_slot_fill",
            "tier_status": "acquaintance",
            "met_in_person": True,
            "workplace_node_id": fac_nid or "",
            "shift_profile": "day",
            "staff_status": "active",
            "traits": traits,
            "appearance": app_dict,
            "basic_info": npc_dict["basic_info"],
        }
        lore_desc = f"{npc_name} ({clean_role}) encountered at {effective_location}."
        if persist_db:
            try:
                db.upsert_world_roster_npc(int(sess_id), roster_payload, turn_number=eff_turn)
                db.upsert_lorebook_entity(
                    session_id=int(sess_id),
                    entity_type="person",
                    name=npc_name,
                    description=lore_desc,
                    disposition="neutral",
                    gender=gender,
                    appearance=app_dict,
                    traits=npc_dict["unlocked_traits"],
                )
            except Exception:
                pass
        elif isinstance(staged_ops, dict):
            staged_ops.setdefault("roster_upserts", []).append({
                "roster_payload": roster_payload,
                "turn_number": eff_turn,
                "name": npc_name,
                "lorebook_description": lore_desc,
                "gender": gender,
                "appearance": app_dict,
                "traits": npc_dict["unlocked_traits"],
            })

    return npc_dict


def compute_pre_turn_stage(
    session: dict,
    actions: list,
    party: list = None,
    ctx: any = None,
    persist_db: bool = True,
    stage_clock_cb: Optional[Any] = None,
) -> dict:
    """
    Deterministically computes the active stage roster, effective location,
    and dialogue partner intents BEFORE Pass 1 / State Arbiter prompts are constructed.

    Returns a dict with:
      - is_movement (bool)
      - effective_location (str)
      - movement_dest_str (str)
      - old_location (str)
      - traveling_companions (list[dict])
      - left_behind_patrons (list[dict])
      - stage_npcs (list[dict])
      - new_partners (list[str])
      - has_exited_convo (bool)
      - target_resident_name (str | None)
      - target_station_sub (str | None)
    """
    if not isinstance(session, dict):
        return {
            "is_movement": False,
            "effective_location": "",
            "movement_dest_str": "",
            "old_location": "",
            "traveling_companions": [],
            "left_behind_patrons": [],
            "stage_npcs": [],
            "new_partners": [],
            "has_exited_convo": False,
            "target_resident_name": None,
            "target_station_sub": None,
            "access_gate": {"gated": False},
            "schedule_departed_npcs": [],
            "spawned_role_npcs": [],
            "stage_directives": [],
            "unlocked_edges": [],
            "unlocked_nodes": [],
            "consumed_key_items": [],
            "blocked_invalid_exit": False,
            "party_cohesion_deferred": False,
            "pending_folklore_ops": {},
            "pending_realm_ops": {},
            "pending_roster_ops": {},
            "crossed_realm": False,
            "waiting_outside_companions": [],
            "waiting_outside_companions_dirty": False,
            "doorbell_events": [],
            "crowd_flavor": "",
            "epistemic_matrix": {},
            "effective_node_id": None,
            "focal_point": None,
        }

    sess_id = session.get("id")
    scen_key = session.get("scenario", "fantasy")
    raw_curr = session.get("current_location", "")
    if sess_id and not session.get("current_node_id") and is_location_engine_enabled(scen_key):
        resolved_nid = db.resolve_node_id_from_location(sess_id, raw_curr) if raw_curr else None
        if resolved_nid:
            session["current_node_id"] = resolved_nid
        elif not raw_curr:
            try:
                from mechanics.world.locations.graph_seeder import migrate_session_to_spatial_graph
                mig_res = migrate_session_to_spatial_graph(sess_id)
                if mig_res and mig_res.get("current_node_id"):
                    session["current_node_id"] = mig_res["current_node_id"]
                if ctx is not None:
                    ctx.invalidate("spatial_graph")
            except Exception:
                pass
    old_primary = get_primary_location_name(raw_curr)
    parsed_z = get_zone_location_name(raw_curr) if raw_curr else ""

    session["travel_minutes_elapsed"] = 0
    is_movement = False
    movement_dest_str = ""
    effective_location = raw_curr
    _entry_fp_cname = _resolve_anchor_char_name(
        actions[0] if actions else None,
        party=party,
        fallback=str(session.get("character_name") or ""),
    )
    focal_point: Optional[str] = (
        humanize_focal_point(
            session.get("focal_point"),
            session_id=int(sess_id or 0),
            node_id=str(session.get("current_node_id") or ""),
            scenario_key=scen_key,
            char_name=_entry_fp_cname,
        )
        or None
    )
    old_focal_point: Optional[str] = focal_point
    route_traversed_nodes: list[str] = []
    prev_node_id: str = str(session.get("current_node_id") or "").strip()
    _existing_stage_st = session.get("scene_stage_state") if isinstance(session.get("scene_stage_state"), dict) else {}
    player_anchors: dict[str, dict[str, Any]] = (
        copy.deepcopy(_existing_stage_st.get("player_anchors"))
        if isinstance(_existing_stage_st.get("player_anchors"), dict)
        else {}
    )
    active_barrier: Optional[dict[str, Any]] = (
        copy.deepcopy(_existing_stage_st.get("active_threshold_barrier"))
        if isinstance(_existing_stage_st.get("active_threshold_barrier"), dict)
        else None
    )
    lead_act_key = resolve_player_actor_key(actions[0] if actions else None, session=session, party=party)
    lead_anchor_shifted = False
    lead_action_stealth_or_retreat = False
    player_took_prop_anchor_this_turn = False
    anchored_actor_keys: set[str] = set()
    stage_directives: list[str] = []
    schedule_departed_npcs: list[str] = []
    effective_node_id: Optional[str] = None
    access_gate_info: dict = {"gated": False}
    pending_folklore_ops: dict = {}
    pending_realm_ops: dict = {}
    pending_roster_ops: dict = {}
    crossed_realm: bool = False
    _dest_r_rules: dict[str, Any] = {}
    waiting_outside_companions_dirty: bool = False
    doorbell_events: list[dict] = []
    crowd_flavor: str = ""
    _prev_cs = session.get("crowd_state") if isinstance(session.get("crowd_state"), dict) else None
    crowd_state: dict = {
        "density": str((_prev_cs or {}).get("density") or "empty"),
        "flavor": str((_prev_cs or {}).get("flavor") or ""),
        "overflow_count": int((_prev_cs or {}).get("overflow_count") or 0),
        "overflow_candidates": list((_prev_cs or {}).get("overflow_candidates") or []),
    }
    epistemic_matrix: dict = {}

    cached_stage_contacts: Optional[list] = None
    cached_stage_roster: Optional[list] = None

    def _get_gv():
        if ctx is not None and sess_id and hasattr(ctx, "spatial_graph"):
            gv = ctx.spatial_graph
            return gv if getattr(gv, "nodes_by_id", None) is not None else None
        return None

    def _invalidate_gv() -> None:
        if ctx is not None and hasattr(ctx, "invalidate"):
            ctx.invalidate("spatial_graph")

    def _get_stage_contacts() -> list:
        nonlocal cached_stage_contacts
        if cached_stage_contacts is None:
            if ctx and hasattr(ctx, "contacts") and ctx.contacts:
                cached_stage_contacts = ctx.contacts
            elif sess_id and hasattr(db, "get_contacts"):
                try:
                    cached_stage_contacts = safe_get_contacts(sess_id, ensure_scene=False)
                except Exception:
                    cached_stage_contacts = []
            else:
                cached_stage_contacts = []
        return cached_stage_contacts

    def _get_stage_roster() -> list:
        nonlocal cached_stage_roster
        if cached_stage_roster is None:
            combined: list[dict] = []
            seen_keys: set[str] = set()
            if sess_id and hasattr(db, "get_world_roster"):
                try:
                    for wr in (db.get_world_roster(sess_id, include_legacy_rosters=False) or []):
                        if isinstance(wr, dict) and wr.get("name"):
                            k = str(wr["name"]).strip().lower()
                            if k not in seen_keys:
                                seen_keys.add(k)
                                combined.append(wr)
                except Exception:
                    pass
            if sess_id and hasattr(db, "get_school_roster"):
                try:
                    for sr in (db.get_school_roster(sess_id) or []):
                        if isinstance(sr, dict) and sr.get("name"):
                            k = str(sr["name"]).strip().lower()
                            if k not in seen_keys:
                                seen_keys.add(k)
                                combined.append(sr)
                except Exception:
                    pass
            cached_stage_roster = combined
        return cached_stage_roster
    spawned_role_npcs: list[dict] = []
    traveling_companions: list[dict] = []
    left_behind_patrons: list[dict] = []
    target_resident_name: Optional[str] = None
    target_station_sub: Optional[str] = None
    facility_residents: list[dict] = []
    has_confidential_rendezvous: bool = False
    rendezvous_participant_names: set[str] = set()

    def _check_rendezvous_for_stage(target_loc: str, target_nid: Optional[str] = None):
        nonlocal has_confidential_rendezvous, rendezvous_participant_names, has_exited_convo
        if not sess_id or not target_loc:
            return
        try:
            from mechanics.system.commitments_engine import get_active_rendezvous_at_node, _canon_key

            s_day = session.get("current_day") if isinstance(session, dict) else None
            s_min = session.get("current_minute") if isinstance(session, dict) else None

            appts = []
            seen_ids = set()
            if target_nid:
                for r in get_active_rendezvous_at_node(sess_id, target_nid, current_day=s_day, current_minute=s_min):
                    rid = r.get("id") or id(r)
                    if rid not in seen_ids:
                        seen_ids.add(rid)
                        appts.append(r)
            for r in get_active_rendezvous_at_node(sess_id, target_loc, current_day=s_day, current_minute=s_min):
                rid = r.get("id") or id(r)
                if rid not in seen_ids:
                    seen_ids.add(rid)
                    appts.append(r)

            if not appts and s_min is None:
                eff_day = int(s_day or 1)
                for loc_probe in ([target_nid, target_loc] if target_nid else [target_loc]):
                    for r in get_active_rendezvous_at_node(sess_id, loc_probe, current_day=s_day, current_minute=s_min, enforce_window=False):
                        if int(r.get("scheduled_day") or 1) == eff_day and r.get("origin") in ("dialogue", "phone", "in_person"):
                            rid = r.get("id") or id(r)
                            if rid not in seen_ids:
                                seen_ids.add(rid)
                                appts.append(r)

            if not appts:
                return

            contact_display_map: dict[str, str] = {}
            for c in _get_stage_contacts():
                c_nm = str(c.get("name") or "").strip()
                if not c_nm:
                    continue
                for k in (c.get("npc_id"), c_nm, _canon_key(c_nm)):
                    if k:
                        contact_display_map[str(k).strip().lower()] = c_nm

            for appt in appts:
                is_conf = bool(appt.get("is_confidential") or (appt.get("metadata") or {}).get("is_romantic"))
                if is_conf:
                    has_confidential_rendezvous = True

                parts = appt.get("participants") or []
                if not parts and appt.get("participants_json"):
                    try:
                        import json as _json
                        parts = _json.loads(appt["participants_json"])
                    except Exception:
                        parts = []

                spawned_any = False
                if parts:
                    for p in parts:
                        p_role = p.get("role", "")
                        p_key = str(p.get("person_key") or p.get("npc_id") or "").strip()
                        if p_role == "organizer" and p_key.lower() == "player":
                            continue
                        if p_key.lower() == "player":
                            continue
                        raw_name = str(p.get("name") or p_key or "").strip()
                        p_name = (
                            contact_display_map.get(p_key.lower())
                            or contact_display_map.get(_canon_key(raw_name))
                            or contact_display_map.get(raw_name.lower())
                            or (raw_name.replace("_", " ").title() if "_" in raw_name else raw_name)
                        )
                        if p_name:
                            rendezvous_participant_names.add(p_name.strip().lower())
                            if p_key:
                                rendezvous_participant_names.add(p_key.lower())
                            _add_stage_npc({"name": p_name, "role": "Rendezvous Partner", "status_effects": ["Present"]})
                            if p_name not in new_partners:
                                new_partners.append(p_name)
                            spawned_any = True

                # Fallback for single NPC rendezvous
                if not spawned_any:
                    raw_npc = str(appt.get("npc_name") or appt.get("target_entity") or "").strip()
                    if raw_npc and raw_npc.lower() not in ("group", "player"):
                        npc_name = (
                            contact_display_map.get(raw_npc.lower())
                            or contact_display_map.get(_canon_key(raw_npc))
                            or (raw_npc.replace("_", " ").title() if "_" in raw_npc else raw_npc)
                        )
                        rendezvous_participant_names.add(npc_name.strip().lower())
                        rendezvous_participant_names.add(raw_npc.lower())
                        _add_stage_npc({"name": npc_name, "role": "Rendezvous Partner", "status_effects": ["Present"]})
                        if npc_name not in new_partners:
                            new_partners.append(npc_name)
                has_exited_convo = False
        except Exception:
            pass

    # Check combat retreat / flee (A7, A12)
    unlocked_edges: list = []
    unlocked_nodes: list = []
    consumed_key_items: list = []
    blocked_invalid_exit = False
    party_cohesion_deferred = False

    is_flee = any(
        (isinstance(a, dict) and (a.get("sub_intent") == "combat_flee" or a.get("intent") == "combat_flee"))
        for a in (actions or [])
    )
    if is_flee and sess_id:
        from mechanics.world.locations.pathfinding import resolve_flee_destination
        curr_nid = session.get("current_node_id") or db.resolve_node_id_from_location(sess_id, raw_curr)
        prev_nid = session.get("previous_node_id") or (session.get("extra") or {}).get("previous_node_id")
        flee_nid, flee_loc = resolve_flee_destination(sess_id, curr_nid, prev_nid)
        if flee_nid and flee_loc:
            is_movement = True
            effective_location = flee_loc
            effective_node_id = flee_nid
            movement_dest_str = flee_loc
            session["current_node_id"] = flee_nid
            stage_directives.append(f"[STAGE DIRECTION — COMBAT RETREAT]: Fled combat back to {flee_loc}.")

    # Check movement intent across actions (only when not in active combat)
    if not is_movement and not is_in_combat(session) and actions:
        from mechanics.world.locations.movement import is_movement_action

        _ALLOWED_FREEFORM_MOVE_INTENTS = (
            "", "general_action", "movement", "travel", "fast_travel", "move",
            "social_invite", "accompanied_travel", "dialogue_init", "investigate_clue",
        )

        # Multiplayer Co-op Local-First Priority (D15):
        # Only execute party movement when no teammate is performing a non-movement local room action.
        if len(actions) > 1:
            move_reqs = 0
            local_reqs = 0
            for a_chk in actions:
                a_lbl_chk = a_chk.get("label", "") if isinstance(a_chk, dict) else str(a_chk)
                a_int_chk = str(a_chk.get("intent") or "").strip().lower() if isinstance(a_chk, dict) else ""
                is_a_move = bool(
                    (isinstance(a_chk, dict) and (a_chk.get("target_node_id") or a_chk.get("target_location")))
                    or (a_int_chk in _ALLOWED_FREEFORM_MOVE_INTENTS and is_movement_action(a_lbl_chk))
                )
                if is_a_move:
                    move_reqs += 1
                else:
                    local_reqs += 1
            if move_reqs > 0 and local_reqs > 0:
                party_cohesion_deferred = True
                session["travel_minutes_elapsed"] = 0
                stage_directives.append(
                    "[STAGE DIRECTION — PARTY COHESION]: Party movement deferred because a teammate is acting locally in the current room."
                )

        target_nid = None
        target_loc_candidate = None
        target_realm_candidate = ""
        vessel_realm_candidate = ""
        move_sub_intent = ""
        move_action_dict: dict[str, Any] = {}
        move_action_lbl = ""
        move_action_intent = ""
        is_privacy_action = False
        privacy_partner_name = ""
        privacy_check_passed = True

        priv_nudge_act = next(
            (a for a in actions if isinstance(a, dict) and (
                a.get("_privacy_nudge")
                or a.get("is_privacy_nudge")
                or str(a.get("sub_intent") or "").lower() == "privacy_nudge"
                or "for privacy" in str(a.get("label") or "").lower()
            )),
            None
        )

        if priv_nudge_act and not party_cohesion_deferred:
            is_privacy_action = True
            privacy_partner_name = str(priv_nudge_act.get("target_npc") or session.get("dialogue_partner") or "")
            chk_obj = priv_nudge_act.get("check")
            chk_tier = str(
                (chk_obj.get("tier") if isinstance(chk_obj, dict) else getattr(chk_obj, "tier", ""))
                if chk_obj is not None
                else priv_nudge_act.get("tier", "")
            ).lower()
            chk_failed = chk_tier in ("fail", "failure", "crit_fail", "critical_failure") or (
                chk_obj is not None
                and not bool(chk_obj.get("succeeded", True) if isinstance(chk_obj, dict) else getattr(chk_obj, "succeeded", True))
            )
            if priv_nudge_act.get("success") is False:
                chk_failed = True

            if chk_failed:
                privacy_check_passed = False
                target_nid = None
                target_loc_candidate = None
                move_action_lbl = ""
                move_action_intent = ""
                p_display = privacy_partner_name or "Your partner"
                p_key = re.sub(r'[^a-z0-9_]+', '_', p_display.lower().strip())
                stage_directives.append(
                    f"[STAGE DIRECTION — PRIVACY DEFLECTED]: {p_display} politely declines or deflects moving to a more private spot right now. The conversation remains in {raw_curr}."
                )
                session["travel_minutes_elapsed"] = 0
                if "extra" not in session or not isinstance(session["extra"], dict):
                    session["extra"] = {}
                session["extra"][f"privacy_deflected_{p_key}"] = (
                    int(session.get("current_day", 1) or 1),
                    int(session.get("current_minute", 480) or 480)
                )

        if not party_cohesion_deferred and not (is_privacy_action and not privacy_check_passed):
            for a in actions:
                if not isinstance(a, dict):
                    a_lbl = str(a)
                    if is_movement_action(a_lbl) and not move_action_lbl:
                        move_action_lbl = a_lbl
                    continue
                a_lbl = str(a.get("label") or "")
                a_int = str(a.get("intent") or "").strip().lower()
                a_sub_int = str(a.get("sub_intent") or "").strip().lower()
                if a_sub_int in (
                    "portal_cross",
                    "starship_jump",
                    "recall_starship",
                    "unseal_chinatown_shortcut",
                    "overland_spirit_trail",
                ):
                    move_sub_intent = a_sub_int
                    move_action_dict = dict(a)
                    target_realm_candidate = str(a.get("target_realm_id") or "").strip()
                    vessel_realm_candidate = str(a.get("vessel_realm_id") or "").strip()
                if a.get("target_node_id"):
                    target_nid = a["target_node_id"]
                    if not move_action_dict:
                        move_action_dict = dict(a)
                    move_action_lbl = a_lbl
                    move_action_intent = a_int or "movement"
                    if not target_realm_candidate:
                        target_realm_candidate = str(a.get("target_realm_id") or "").strip()
                    if not vessel_realm_candidate:
                        vessel_realm_candidate = str(a.get("vessel_realm_id") or "").strip()
                    break
                if a.get("target_location"):
                    target_loc_candidate = a["target_location"]
                    move_action_lbl = a_lbl
                    move_action_intent = a_int or "movement"
                    break
                if a_int in _ALLOWED_FREEFORM_MOVE_INTENTS and is_movement_action(a_lbl) and not move_action_lbl:
                    move_action_lbl = a_lbl
                    move_action_intent = a_int

        curr_nid = session.get("current_node_id") or (db.resolve_node_id_from_location(sess_id, raw_curr) if sess_id else None)
        _gv = _get_gv()
        curr_realm_id = ""
        if sess_id and curr_nid:
            try:
                if _gv is not None and _gv.nodes_by_id:
                    curr_realm_id = _gv.realm_id_by_node.get(str(curr_nid), "")
                else:
                    from mechanics.world.locations.realms import get_node_realm_id
                    curr_realm_id = get_node_realm_id(sess_id, str(curr_nid))
            except Exception:
                curr_realm_id = ""

        if not party_cohesion_deferred and not (is_privacy_action and not privacy_check_passed) and not target_nid and target_loc_candidate and sess_id:
            target_nid = db.resolve_node_id_from_location(sess_id, target_loc_candidate, preferred_realm_id=curr_realm_id)

        # Freeform text matching (A10) — strictly gated on movement intent + word boundaries
        if not party_cohesion_deferred and not (is_privacy_action and not privacy_check_passed) and not target_nid and sess_id and curr_nid:
            from mechanics.world.locations.pathfinding import (
                match_freeform_spatial_destination,
                resolve_unmatched_movement_destination,
            )
            for a in actions:
                lbl = a.get("label", "") if isinstance(a, dict) else str(a)
                a_int = str(a.get("intent") or "").strip().lower() if isinstance(a, dict) else ""
                if a_int not in _ALLOWED_FREEFORM_MOVE_INTENTS:
                    continue
                matched_nid = match_freeform_spatial_destination(
                    sess_id,
                    curr_nid,
                    lbl,
                    intent=a_int,
                    graph_view=_gv,
                )
                if matched_nid:
                    target_nid = matched_nid
                    break

            # If still not matched and action is "Follow <NPC>" / "Go with <NPC>" / quest action, check NPC's relocated/rendezvous/scheduled node or quest waypoint
            if not target_nid:
                for a in actions:
                    lbl = a.get("label", "") if isinstance(a, dict) else str(a)
                    lbl_low = lbl.lower()
                    # 1. Quest waypoint target_location fallback if moving for a quest
                    if isinstance(a, dict) and (a.get("is_quest_action") or a.get("quest_id")) and is_movement_action(lbl):
                        try:
                            from mechanics.world.waypoints.matching import resolve_effective_waypoint_location
                            for wp in db.get_all_session_active_waypoints(sess_id):
                                if wp.get("quest_id") == a.get("quest_id") and (a.get("sub_obj_id") is None or wp.get("sub_obj_id") == a.get("sub_obj_id")):
                                    wp_loc = resolve_effective_waypoint_location(sess_id, wp) or wp.get("target_location", "")
                                    if wp_loc:
                                        wp_nid = db.resolve_node_id_from_location(sess_id, wp_loc)
                                        if wp_nid and wp_nid != curr_nid:
                                            target_nid = wp_nid
                                            break
                        except Exception:
                            pass
                    if target_nid:
                        break
                    # 2. Accompanied "Follow <NPC>" / "Go with <NPC>" destination lookup
                    if any(k in lbl_low for k in ("follow ", "go with ", "walk with ", "accompany ", "join ")):
                        cand_npc = (a.get("target_npc") if isinstance(a, dict) else "") or session.get("dialogue_partner") or ""
                        if not cand_npc:
                            m_f = re.search(r"\b(?:follow|go with|walk with|accompany|join)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", lbl)
                            if m_f:
                                cand_npc = m_f.group(1).strip()
                        if cand_npc:
                            reloc_map = (session.get("extra") or {}).get("npc_relocated_overrides") or {}
                            for rk, rv in reloc_map.items():
                                if cand_npc.lower() in rk.lower() or rk.lower() in cand_npc.lower():
                                    r_loc = rv.get("location") if isinstance(rv, dict) else str(rv)
                                    r_nid = db.resolve_node_id_from_location(sess_id, r_loc) if r_loc else None
                                    if r_nid and r_nid != curr_nid:
                                        target_nid = r_nid
                                        break
                            if not target_nid:
                                try:
                                    from mechanics.world.presence.npc_schedule import get_npc_scheduled_node_id
                                    s_nid = get_npc_scheduled_node_id(
                                        {"name": cand_npc},
                                        current_minute=int(session.get("current_minute") or 480),
                                        current_day=int(session.get("current_day") or 1),
                                        scen_key=scen_key,
                                        session_id=sess_id,
                                    )
                                    if s_nid and s_nid != curr_nid:
                                        target_nid = s_nid
                                except Exception:
                                    pass
                    if target_nid:
                        break

            # Open-World vs. Campus Freeform Unmatched Destination Resolution (D10)
            if not target_nid and (target_loc_candidate or move_action_lbl):
                cand_act = actions[0] if actions else {}
                cand_lbl = move_action_lbl or (cand_act.get("label", "") if isinstance(cand_act, dict) else str(cand_act))
                # Check micro-positioning / hybrid sub-location first so local room props aren't flagged as invalid exits
                from mechanics.world.locations.seeds import get_detailed_node_props
                _probe_props = (
                    get_detailed_node_props(
                        int(sess_id or 0),
                        str(curr_nid or ""),
                        scenario_key=scen_key,
                        props_ctx=_gv.props_ctx if _gv is not None else None,
                    )
                    if curr_nid
                    else []
                )
                _probe_act = cand_act if isinstance(cand_act, dict) and cand_act.get("label") == cand_lbl else {"label": cand_lbl, "target_prop_slug": cand_act.get("target_prop_slug") if isinstance(cand_act, dict) else ""}
                _probe_cname = _resolve_anchor_char_name(cand_act, party=party)
                hybrid_probe = _resolve_action_anchor_update(
                    _probe_act,
                    sess_id=sess_id,
                    raw_curr=raw_curr,
                    curr_node_id=curr_nid,
                    scen_key=scen_key,
                    detailed_props=_probe_props,
                    char_name=_probe_cname,
                )
                is_threshold_turn_back = any(k in cand_lbl.lower() for k in ("turn back", "step away", "step back", "return to campus"))
                if hybrid_probe.get("matched") and not (is_privacy_action and not privacy_check_passed):
                    if hybrid_probe.get("kind") == "step_out":
                        _pa_step = {"focal_point": "", "anchor_prop_slug": "", "cover_active": False}
                        if _probe_cname:
                            _pa_step["char_name"] = _probe_cname
                        player_anchors[lead_act_key] = _pa_step
                        player_took_prop_anchor_this_turn = True
                        anchored_actor_keys.add(lead_act_key)
                        focal_point = ""
                        session["focal_point"] = ""
                        lead_anchor_shifted = True
                    elif hybrid_probe.get("kind") == "focal_point":
                        _prev_a_p = dict(player_anchors.get(lead_act_key) or {})
                        _new_fp_p = str(hybrid_probe.get("focal_point") or "")
                        _new_slug_p = str(hybrid_probe.get("anchor_prop_slug") or "")
                        _new_cov_p = bool(hybrid_probe.get("cover_active", False))
                        focal_point = _new_fp_p
                        session["focal_point"] = focal_point
                        _pa_fp = {
                            "focal_point": _new_fp_p,
                            "anchor_prop_slug": _new_slug_p,
                            "cover_active": _new_cov_p,
                        }
                        if _probe_cname:
                            _pa_fp["char_name"] = _probe_cname
                        player_anchors[lead_act_key] = _pa_fp
                        player_took_prop_anchor_this_turn = True
                        anchored_actor_keys.add(lead_act_key)
                        if _prev_a_p.get("anchor_prop_slug") != _new_slug_p or _prev_a_p.get("focal_point") != _new_fp_p:
                            lead_anchor_shifted = True
                        if hybrid_probe.get("location") and hybrid_probe["location"] != raw_curr:
                            effective_location = hybrid_probe["location"]
                            movement_dest_str = effective_location
                            session["current_location"] = effective_location
                            is_movement = True
                            if is_privacy_action and privacy_check_passed and privacy_partner_name:
                                p_low = privacy_partner_name.lower().strip()
                                existing_comp_names = {_get_npc_name(c).lower() for c in traveling_companions if _get_npc_name(c)}
                                if p_low not in existing_comp_names:
                                    p_npc = next((n for n in (session.get("current_npcs") or []) if _get_npc_name(n).lower() == p_low), None)
                                    if p_npc:
                                        traveling_companions.append(p_npc)
                                    else:
                                        traveling_companions.append({"name": privacy_partner_name, "role": "Dialogue Partner", "status_effects": ["Present"]})
                                    existing_comp_names.add(p_low)
                    elif hybrid_probe.get("kind") == "architectural_room":
                        target_nid = hybrid_probe.get("node_id")
                        if hybrid_probe.get("location"):
                            target_loc_candidate = hybrid_probe["location"]
                            effective_location = hybrid_probe["location"]
                            movement_dest_str = effective_location
                            session["current_location"] = effective_location
                            is_movement = True
                        if target_nid:
                            effective_node_id = target_nid
                            session["current_node_id"] = target_nid
                            _invalidate_gv()
                            _gv = _get_gv()
                elif not hybrid_probe.get("matched") and not is_threshold_turn_back:
                    unmatched_res = resolve_unmatched_movement_destination(
                        sess_id,
                        curr_nid,
                        target_location_str=target_loc_candidate or "",
                        action_text=cand_lbl,
                        scen_key=scen_key,
                    )
                    if unmatched_res.get("blocked"):
                        blocked_invalid_exit = True
                        session["travel_minutes_elapsed"] = 0
                        if unmatched_res.get("directive"):
                            stage_directives.append(unmatched_res["directive"])
                    elif unmatched_res.get("spawned_node_id"):
                        target_nid = unmatched_res["spawned_node_id"]
                        _invalidate_gv()
                        _gv = _get_gv()
                        if unmatched_res.get("directive"):
                            stage_directives.append(unmatched_res["directive"])

        _vessel_action_handled = False
        if (
            not party_cohesion_deferred
            and not (is_privacy_action and not privacy_check_passed)
            and move_sub_intent in ("starship_jump", "recall_starship")
            and sess_id
            and curr_nid
        ):
            from mechanics.world.locations.realms import (
                check_realm_comms_available,
                execute_recall_starship,
                execute_starship_jump,
                get_realm_rules,
                is_at_access_point_in_memory,
            )
            _cur_turn_num = len(session.get("history") or []) + 1
            _nodes_map_v = (
                dict(_gv.nodes_by_id)
                if (_gv is not None and _gv.nodes_by_id)
                else {n["node_id"]: n for n in (db.get_session_world_nodes(sess_id) or []) if n.get("node_id")}
            )
            if move_sub_intent == "starship_jump":
                _v_rid = vessel_realm_candidate or curr_realm_id
                _v_rules = get_realm_rules(_nodes_map_v.get(_v_rid))
                if not _v_rules.get("is_mobile_vessel") or str(_v_rules.get("bridge_node_id") or "") != str(curr_nid):
                    blocked_invalid_exit = True
                    session["travel_minutes_elapsed"] = 0
                    stage_directives.append("[STAGE DIRECTION — FTL JUMP DENIED]: Must be at the vessel's Bridge to plot an FTL jump.")
                else:
                    _j_res = execute_starship_jump(sess_id, _v_rid, target_realm_candidate, turn_number=_cur_turn_num, persist_db=persist_db)
                    if _j_res.get("success"):
                        if persist_db:
                            _invalidate_gv()
                            _gv = _get_gv()
                        else:
                            pending_realm_ops["starship_jump"] = {
                                "vessel_realm_id": _v_rid,
                                "target_realm_id": target_realm_candidate,
                                "turn_number": _cur_turn_num,
                            }
                        session["travel_minutes_elapsed"] = int(_j_res.get("travel_minutes") or 45)
                        stage_directives.append(
                            f"[STAGE DIRECTION — FTL JUMP]: Plotted an FTL jump to orbit {_j_res.get('target_realm_name', target_realm_candidate)}. "
                            f"Remain aboard {raw_curr} until disembarking via the Airlock."
                        )
                    else:
                        blocked_invalid_exit = True
                        session["travel_minutes_elapsed"] = 0
                        stage_directives.append(f"[STAGE DIRECTION — FTL JUMP BLOCKED]: {_j_res.get('reason', 'Unable to plot jump.')}")
                _vessel_action_handled = True
            elif move_sub_intent == "recall_starship":
                _r_rules = get_realm_rules(_nodes_map_v.get(curr_realm_id))
                _dock_nid = str(_r_rules.get("dock_node_id") or "")
                _comms_chk = check_realm_comms_available(sess_id, str(curr_nid))
                if not _comms_chk.get("available"):
                    blocked_invalid_exit = True
                    session["travel_minutes_elapsed"] = 0
                    stage_directives.append(f"[STAGE DIRECTION — NO SIGNAL]: {_comms_chk.get('reason', 'Comms are isolated in this realm.')}")
                elif not _dock_nid or not is_at_access_point_in_memory(str(curr_nid), _dock_nid, _nodes_map_v):
                    blocked_invalid_exit = True
                    session["travel_minutes_elapsed"] = 0
                    stage_directives.append("[STAGE DIRECTION — RECALL DENIED]: Must be at an orbital dock or spaceport to recall the vessel.")
                else:
                    _rc_res = execute_recall_starship(
                        sess_id,
                        vessel_realm_candidate,
                        str(curr_nid),
                        turn_number=_cur_turn_num,
                        persist_db=persist_db,
                    )
                    if _rc_res.get("success"):
                        if persist_db:
                            _invalidate_gv()
                            _gv = _get_gv()
                        else:
                            pending_realm_ops["recall_starship"] = {
                                "vessel_realm_id": _rc_res.get("vessel_realm_id", vessel_realm_candidate),
                                "current_node_id": str(curr_nid),
                                "turn_number": _cur_turn_num,
                            }
                        session["travel_minutes_elapsed"] = int(_rc_res.get("travel_minutes") or 45)
                        stage_directives.append(
                            f"[STAGE DIRECTION — STARSHIP RECALLED]: Autopilot recalled {_rc_res.get('vessel_name', 'your vessel')} to dock at {raw_curr}."
                        )
                    else:
                        blocked_invalid_exit = True
                        session["travel_minutes_elapsed"] = 0
                        stage_directives.append(f"[STAGE DIRECTION — RECALL BLOCKED]: {_rc_res.get('reason', 'Unable to recall vessel.')}")
                _vessel_action_handled = True

        if (
            not _vessel_action_handled
            and not party_cohesion_deferred
            and not (is_privacy_action and not privacy_check_passed)
            and move_sub_intent == "unseal_chinatown_shortcut"
            and sess_id
        ):
            from mechanics.world.locations.spirit_realm.folklore_spirit_realm import (
                can_unseal_chinatown_shortcut,
                unseal_chinatown_shortcut,
            )
            _unseal_m = str(move_action_dict.get("unseal_method") or "").strip().lower()
            if not _unseal_m:
                _act_stat_u = str(move_action_dict.get("stat") or "").upper()
                _act_lbl_u = str(move_action_dict.get("label") or "").lower()
                if _act_stat_u == "PER":
                    _unseal_m = "per"
                elif "reputation" in _act_lbl_u or "favor" in _act_lbl_u or "court" in _act_lbl_u:
                    _unseal_m = "reputation"
                else:
                    _unseal_m = "gold"
            _chk_u = move_action_dict.get("check")
            _per_roll_u = (
                _chk_u.get("total")
                if isinstance(_chk_u, dict)
                else (getattr(_chk_u, "total", None) if _chk_u is not None else None)
            )
            _uid_u = int((session or {}).get("host_user_id") or 0)
            _cur_turn_u = _resolve_active_turn_1based(session)
            if persist_db:
                _ur = unseal_chinatown_shortcut(
                    sess_id,
                    method=_unseal_m,
                    user_id=_uid_u or None,
                    per_roll=_per_roll_u,
                    turn_number=_cur_turn_u,
                    from_node_id=str(curr_nid or ""),
                )
                if _ur.get("ok"):
                    _invalidate_gv()
                    _gv = _get_gv()
            else:
                _ct_chk = can_unseal_chinatown_shortcut(sess_id, user_id=_uid_u or None)
                _ur = {"ok": False}
                if str(curr_nid or "") == "sub_ct_curio_stalls":
                    _ur = {"ok": False, "reason": "spirit_side_unlock_only"}
                elif _ct_chk.get("unlocked"):
                    _ur = {"ok": True, "already_unlocked": True}
                elif _unseal_m == "gold" and _ct_chk.get("can_gold"):
                    _ur = {"ok": True, "method": "gold"}
                elif _unseal_m == "reputation" and _ct_chk.get("can_rep"):
                    _ur = {"ok": True, "method": "reputation"}
                elif _unseal_m == "per" and int(_per_roll_u or 0) >= 12:
                    _ur = {"ok": True, "method": "per"}
                if _ur.get("ok") and not _ur.get("already_unlocked"):
                    pending_folklore_ops["unseal_chinatown"] = {
                        "method": _unseal_m,
                        "user_id": _uid_u,
                        "per_roll": _per_roll_u,
                        "from_node_id": str(curr_nid or ""),
                    }
            if _ur.get("ok"):
                stage_directives.append(
                    "[STAGE DIRECTION — CHINATOWN SPIRIT SHORTCUT UNSEALED]: The stone lantern pier chimes softly "
                    "as a misty canal shortcut unseals between Boundary Mist-Wharf and Chinatown's Curio Stalls."
                )
            else:
                blocked_invalid_exit = True
                session["travel_minutes_elapsed"] = 0
                stage_directives.append(
                    "[STAGE DIRECTION — CHINATOWN SHORTCUT STILL SEALED]: The canal mist refuses to part until the Spirit-side rite is fulfilled."
                )
            _vessel_action_handled = True

        if not _vessel_action_handled and not party_cohesion_deferred and not (is_privacy_action and not privacy_check_passed) and target_nid and sess_id:
            from mechanics.world.locations.pathfinding import find_spatial_path, evaluate_spatial_route, is_node_hidden
            from mechanics.world.locations.realms import (
                discover_realm,
                find_nearest_access_point_for_realm,
                get_node_realm_id_in_memory,
                get_portal_edges_in_memory,
                get_realm_rules,
                is_at_access_point_in_memory,
            )
            _use_gv_route = _gv is not None and bool(_gv.nodes)
            _nodes_list_r = list(_gv.nodes) if _use_gv_route else (db.get_session_world_nodes(sess_id) or [])
            _nodes_map_r = dict(_gv.nodes_by_id) if _use_gv_route else {n["node_id"]: n for n in _nodes_list_r if n.get("node_id")}
            _edges_list_r = list(_gv.edges) if _use_gv_route else (db.get_session_world_edges(sess_id) or [])
            _eff_curr_realm = curr_realm_id or (
                _gv.realm_id_by_node.get(str(curr_nid), "")
                if _use_gv_route and curr_nid
                else (get_node_realm_id_in_memory(str(curr_nid), _nodes_map_r) if curr_nid else "")
            )
            _target_realm = target_realm_candidate or (
                _gv.realm_id_by_node.get(str(target_nid), "")
                if _use_gv_route
                else get_node_realm_id_in_memory(str(target_nid), _nodes_map_r)
            )
            route: list[str] = []
            _allow_cross = False

            if not curr_nid or target_nid == curr_nid:
                route = [target_nid]
            elif _eff_curr_realm and _target_realm and _eff_curr_realm != _target_realm:
                _curr_realm_rules = get_realm_rules(_nodes_map_r.get(_eff_curr_realm))
                _portals_here = [
                    p for p in get_portal_edges_in_memory(_nodes_map_r, _edges_list_r, from_realm_id=_eff_curr_realm, include_hidden=False)
                    if p.get("target_realm_id") == _target_realm
                    and is_at_access_point_in_memory(str(curr_nid), str(p.get("from_node_id") or ""), _nodes_map_r)
                ]
                _FOLKLORE_THRESHOLD_PAIRS = {
                    ("loc_et_fox_torii_tunnel", "sub_kitsune_inner_plaza"),
                    ("loc_kitsune_torii_approach", "sub_kitsune_inner_plaza"),
                    ("loc_bunian_threshold_glade", "sub_bunian_inner_plaza"),
                    ("loc_bunian_mist_glade", "sub_bunian_inner_plaza"),
                    ("sub_uc_black_font", "sub_ghoul_inner_plaza"),
                    ("sub_kitsune_inner_plaza", "loc_et_fox_torii_tunnel"),
                    ("sub_bunian_inner_plaza", "loc_bunian_threshold_glade"),
                    ("sub_ghoul_inner_plaza", "sub_uc_black_font"),
                }
                _is_folklore_threshold_cross = (str(curr_nid), str(target_nid)) in _FOLKLORE_THRESHOLD_PAIRS
                if (_portals_here or _is_folklore_threshold_cross) and (
                    _curr_realm_rules.get("exit_mode") == "lockdown_until_cleared"
                    and not _curr_realm_rules.get("pacified")
                ):
                    blocked_invalid_exit = True
                    session["travel_minutes_elapsed"] = 0
                    stage_directives.append(
                        "[STAGE DIRECTION — REALM LOCKDOWN]: The return portal is sealed until this anomalous rift is pacified or cleared."
                    )
                elif _portals_here or _is_folklore_threshold_cross:
                    _allow_cross = True
                    route = find_spatial_path(sess_id, curr_nid, target_nid, allow_cross_realm=True, graph_view=_gv)
                else:
                    _ap_info = find_nearest_access_point_for_realm(sess_id, str(curr_nid), _target_realm)
                    _ap_nid_raw = (_ap_info.get("access_point_node_id") or _ap_info.get("node_id") or _ap_info.get("from_node_id")) if _ap_info else ""
                    if _ap_nid_raw:
                        _ap_nid = str(_ap_nid_raw)
                        _ap_nm = str(_ap_info.get("access_point_name") or _ap_info.get("from_node_name") or _ap_nid)
                        target_nid = _ap_nid
                        target_loc_candidate = ""
                        route = [str(curr_nid)] if str(curr_nid) == _ap_nid else find_spatial_path(sess_id, curr_nid, _ap_nid, allow_cross_realm=False, graph_view=_gv)
                        stage_directives.append(
                            f"[STAGE DIRECTION — ACCESS POINT ARRIVAL]: Direct cross-realm fast travel is blocked; routed first to Access Point {_ap_nm}."
                        )
                    else:
                        blocked_invalid_exit = True
                        session["travel_minutes_elapsed"] = 0
                        stage_directives.append(
                            "[STAGE DIRECTION — CROSS-REALM ROUTE UNAVAILABLE]: No known Access Point leads to that realm from here."
                        )
            else:
                route = find_spatial_path(sess_id, curr_nid, target_nid, allow_cross_realm=False, graph_view=_gv)

            if not route and not blocked_invalid_exit:
                dest_node = _gv.get_node(target_nid) if _use_gv_route else db.get_world_node(sess_id, target_nid)
                if dest_node and is_node_hidden(dest_node):
                    stage_directives.append("[STAGE DIRECTION — ACCESS BLOCKED]: Location is hidden or undiscovered.")
                    blocked_invalid_exit = True
                    session["travel_minutes_elapsed"] = 0
            elif route and not blocked_invalid_exit:
                dest_node = _gv.get_node(target_nid) if _use_gv_route else db.get_world_node(sess_id, target_nid)
                dest_primary = (dest_node.get("name") if dest_node else "") or ""
                t_comps, l_patrons = classify_scene_npcs(session, actions, old_primary=old_primary, dest_primary=dest_primary)
                traveling_companions = list(t_comps or [])
                existing_comp_names = {_get_npc_name(c).lower() for c in traveling_companions if _get_npc_name(c)}
                if is_privacy_action and privacy_check_passed and privacy_partner_name:
                    p_low = privacy_partner_name.lower().strip()
                    if p_low not in existing_comp_names:
                        p_npc = next((n for n in (session.get("current_npcs") or []) if _get_npc_name(n).lower() == p_low), None)
                        if p_npc:
                            traveling_companions.append(p_npc)
                            existing_comp_names.add(p_low)
                        else:
                            traveling_companions.append({"name": privacy_partner_name, "role": "Dialogue Partner", "status_effects": ["Present"]})
                            existing_comp_names.add(p_low)
                for tc in (session.get("temporary_companions") or []):
                    tc_name = _get_npc_name(tc)
                    if tc_name and tc_name.lower() not in existing_comp_names:
                        traveling_companions.append(tc)
                        existing_comp_names.add(tc_name.lower())
                for pn in (session.get("party_npcs") or []):
                    pn_name = _get_npc_name(pn)
                    if pn_name and pn_name.lower() not in existing_comp_names:
                        traveling_companions.append(pn)
                        existing_comp_names.add(pn_name.lower())
                left_behind_patrons = l_patrons or []
                _pre_route_wait_list = list(
                    session.get("waiting_outside_companions")
                    if "waiting_outside_companions" in session
                    else ((session.get("extra") or {}).get("waiting_outside_companions") or [])
                )
                _pre_route_wait_names = {_get_npc_name(c).lower() for c in _pre_route_wait_list if _get_npc_name(c)}

                route_res = evaluate_spatial_route(
                    sess_id, route, session,
                    party=party, actions=actions,
                    traveling_companions=traveling_companions,
                    persist_db=persist_db,
                    graph_view=_gv,
                )
                if persist_db and (route_res.get("unlocked_edges") or route_res.get("unlocked_nodes")):
                    _invalidate_gv()
                    _gv = _get_gv()
                if isinstance(route_res.get("staged_folklore_ops"), dict) and route_res["staged_folklore_ops"]:
                    pending_folklore_ops.update(route_res["staged_folklore_ops"])
                is_movement = True
                route_traversed_nodes = list(route_res.get("traversed_nodes") or [])
                effective_location = route_res["effective_location"]
                effective_node_id = route_res["effective_node_id"]
                movement_dest_str = effective_location
                _dest_realm_after = (
                    _gv.realm_id_by_node.get(str(effective_node_id or ""), "")
                    if _use_gv_route and effective_node_id
                    else (get_node_realm_id_in_memory(str(effective_node_id or ""), _nodes_map_r) if effective_node_id else "")
                )
                if not route_res.get("gated"):
                    from mechanics.world.locations.spirit_realm.folklore_spirit_realm import (
                        SPIRIT_REALM_ID as _FK_SPIRIT_REALM_ID,
                        SPIRIT_ZONE_BY_VILLAGE as _FK_ZONE_BY_V,
                        infer_spirit_village_for_node as _infer_vk,
                        is_node_in_crossroads_truce as _in_xroads,
                        on_enter_village_overland_from_spirit_realm as _on_ov_enter,
                        on_exit_village_to_human_threshold as _on_bd_exit,
                        on_visit_spirit_crossroads as _on_xroads_visit,
                    )
                    _fk_tnum = _resolve_active_turn_1based(session)
                    if str(curr_nid) in ("sub_kitsune_inner_plaza", "sub_bunian_inner_plaza", "sub_ghoul_inner_plaza") and str(effective_node_id) in ("loc_et_fox_torii_tunnel", "loc_bunian_threshold_glade", "sub_uc_black_font"):
                        _vk_bd = (
                            "kitsune"
                            if str(effective_node_id) == "loc_et_fox_torii_tunnel"
                            else ("bunian" if str(effective_node_id) == "loc_bunian_threshold_glade" else "ghoul")
                        )
                        if persist_db:
                            _on_bd_exit(sess_id, _vk_bd, turn_number=_fk_tnum)
                            _invalidate_gv()
                        else:
                            pending_folklore_ops["backdoor_attune_village"] = _vk_bd
                        stage_directives.append(
                            "[STAGE DIRECTION — BACK-DOOR PORTAL ATTUNED]: Stepping outward from the Spirit Enclave attunes your resonance to its mortal threshold."
                        )
                    if _in_xroads(str(effective_node_id or "")):
                        if persist_db:
                            _on_xroads_visit(sess_id, turn_number=_fk_tnum)
                            _invalidate_gv()
                        else:
                            pending_folklore_ops["visit_spirit_crossroads"] = True
                    if _eff_curr_realm == _FK_SPIRIT_REALM_ID and _dest_realm_after == _FK_SPIRIT_REALM_ID:
                        _vk_ov = _infer_vk(str(effective_node_id or ""))
                        if _vk_ov in ("kitsune", "bunian", "ghoul"):
                            _src_z_ov = _nodes_map_r.get(str(curr_nid), {}).get("parent_id")
                            _src_fac_ov = _nodes_map_r.get(str(_src_z_ov or ""), {}).get("parent_id")
                            _already_in_vk = (
                                str(curr_nid).startswith(f"sub_{_vk_ov}_")
                                or str(curr_nid).startswith(f"loc_{_vk_ov}_")
                                or str(_src_z_ov or "") == _FK_ZONE_BY_V[_vk_ov]
                                or str(_src_fac_ov or "") == _FK_ZONE_BY_V[_vk_ov]
                            )
                            if not _already_in_vk:
                                if persist_db:
                                    _on_ov_enter(sess_id, _vk_ov, turn_number=_fk_tnum)
                                    _invalidate_gv()
                                else:
                                    pending_folklore_ops["overland_enter_village"] = _vk_ov
                if _eff_curr_realm and _dest_realm_after and _dest_realm_after != _eff_curr_realm:
                    crossed_realm = True
                    _dest_r_rules = get_realm_rules(_nodes_map_r.get(_dest_realm_after))
                    _cur_turn_num_d = len(session.get("history") or []) + 1
                    if persist_db:
                        discover_realm(sess_id, _dest_realm_after, turn_number=_cur_turn_num_d)
                        _invalidate_gv()
                    else:
                        pending_realm_ops["discover_realm_id"] = {
                            "realm_id": _dest_realm_after,
                            "turn_number": _cur_turn_num_d,
                        }
                _spatial_loop_rerouted = False

                if sess_id and curr_nid and effective_node_id:
                    try:
                        from mechanics.world.anomalies.sites.domain_rules import evaluate_spatial_loop_travel
                        _sl_res = evaluate_spatial_loop_travel(
                            sess_id,
                            session,
                            curr_nid,
                            effective_node_id,
                            party=party,
                            actions=actions,
                            persist_db=persist_db,
                        )
                        if _sl_res.get("stage_directive"):
                            stage_directives.append(_sl_res["stage_directive"])
                        if _sl_res.get("rerouted"):
                            _spatial_loop_rerouted = True
                            effective_node_id = _sl_res["reroute_node_id"]
                            if _sl_res.get("reroute_location"):
                                effective_location = _sl_res["reroute_location"]
                            movement_dest_str = effective_location
                            session["current_location"] = effective_location
                            session["current_node_id"] = effective_node_id
                            route_res["travel_minutes"] = int(route_res.get("travel_minutes") or 0) + int(_sl_res.get("extra_minutes") or 15)
                            if persist_db and _sl_res.get("composure_shift"):
                                from mechanics.characters.physical_state import find_player_actor_key, upsert_actor_physical_state
                                _phys_sl = db.get_session_physical_state(sess_id)
                                if isinstance(_phys_sl, dict) and isinstance(_phys_sl.get("actors"), dict):
                                    _pk_sl = find_player_actor_key(_phys_sl["actors"], party=party, session_id=sess_id)
                                    if _pk_sl:
                                        upsert_actor_physical_state(sess_id, _pk_sl, {"composure": _sl_res["composure_shift"]})
                    except (NameError, UnboundLocalError, ImportError):
                        raise
                    except Exception as _sl_err:
                        log.warning("Spatial loop check error: %s", _sl_err)

                # Ensure explicit target_location on privacy/relocation actions is never regressed by parent room hierarchy
                if not _spatial_loop_rerouted and is_privacy_action and privacy_check_passed and priv_nudge_act:
                    dest_loc = priv_nudge_act.get("target_location") or target_loc_candidate
                    dest_nid = priv_nudge_act.get("target_node_id") or target_nid
                    dest_focal = priv_nudge_act.get("focal_point")
                    if dest_loc:
                        effective_location = dest_loc
                        movement_dest_str = dest_loc
                        session["current_location"] = dest_loc
                    if dest_nid:
                        effective_node_id = dest_nid
                        session["current_node_id"] = dest_nid
                    if dest_focal:
                        focal_point = dest_focal
                        session["focal_point"] = dest_focal
                    else:
                        focal_point = None
                        session["focal_point"] = None
                    stage_directives.append(
                        f"[STAGE DIRECTION — SECLUDED RELOCATION]: Stepped into {effective_location} with {privacy_partner_name} for privacy. "
                        f"Both characters are now situated in {effective_location}."
                    )
                elif not _spatial_loop_rerouted and not route_res.get("gated") and target_loc_candidate and target_loc_candidate != effective_location:
                    effective_location = target_loc_candidate
                    movement_dest_str = target_loc_candidate
                    session["current_location"] = target_loc_candidate

                if route_res.get("gated"):
                    if effective_node_id and effective_node_id != prev_node_id:
                        for p_k in list(player_anchors.keys()):
                            player_anchors[p_k] = {
                                "focal_point": "",
                                "anchor_prop_slug": "",
                                "cover_active": False,
                            }
                    active_barrier = route_res.get("active_threshold_barrier") or {
                        "barrier_node_id": str(route_res.get("barrier_node_id") or ""),
                        "label": str(route_res.get("focal_point") or "Outside the Locked Entrance"),
                        "reason_code": str((route_res.get("access_gate") or {}).get("reason_code") or "locked"),
                    }
                    existing_lead_a = player_anchors.get(lead_act_key) or {}
                    if route_res.get("focal_point") and not existing_lead_a.get("anchor_prop_slug"):
                        focal_point = route_res["focal_point"]
                        session["focal_point"] = focal_point
                else:
                    if effective_node_id and effective_node_id != prev_node_id:
                        active_barrier = None
                        session.pop("barrier_obstacle_choices", None)
                        focal_point = str(route_res.get("focal_point") or "").strip() or None
                        session["focal_point"] = focal_point
                        for p_k in list(player_anchors.keys()):
                            player_anchors[p_k] = {
                                "focal_point": str(route_res.get("focal_point") or ""),
                                "anchor_prop_slug": "",
                                "cover_active": False,
                            }
                    if route_res.get("focal_point") and not (is_privacy_action and priv_nudge_act and not priv_nudge_act.get("focal_point")):
                        focal_point = route_res["focal_point"]
                        session["focal_point"] = focal_point
                        player_anchors[lead_act_key] = {
                            "focal_point": str(focal_point or ""),
                            "anchor_prop_slug": "",
                            "cover_active": False,
                        }
                if curr_nid:
                    session["previous_node_id"] = curr_nid
                    if "extra" not in session or not isinstance(session["extra"], dict):
                        session["extra"] = {}
                    session["extra"]["previous_node_id"] = curr_nid
                session["current_node_id"] = effective_node_id
                session["travel_minutes_elapsed"] = route_res["travel_minutes"]
                traveling_companions = list(route_res["traveling_companions"] or [])
                if crossed_realm:
                    _cur_wait_list = list(
                        session.get("waiting_outside_companions")
                        if "waiting_outside_companions" in session
                        else ((session.get("extra") or {}).get("waiting_outside_companions") or [])
                    )
                    existing_comp_names = {_get_npc_name(c).lower() for c in traveling_companions if _get_npc_name(c)}
                    if _dest_r_rules.get("restrict_companions"):
                        _ward_candidates = []
                        _ward_seen_names = set()
                        for _wc_grp in (
                            traveling_companions,
                            session.get("party_npcs") or (),
                            session.get("temporary_companions") or (),
                        ):
                            for _wc_raw in _wc_grp:
                                _wc_obj = _wc_raw[0] if isinstance(_wc_raw, (tuple, list)) and _wc_raw else _wc_raw
                                if isinstance(_wc_obj, dict):
                                    _wc_nm = _get_npc_name(_wc_obj).lower()
                                    if _wc_nm and _wc_nm not in _ward_seen_names:
                                        _ward_candidates.append(dict(_wc_obj))
                                        _ward_seen_names.add(_wc_nm)
                                elif isinstance(_wc_obj, str) and _wc_obj.strip():
                                    _wc_nm = _wc_obj.strip().lower()
                                    if _wc_nm not in _ward_seen_names:
                                        _ward_candidates.append({"name": _wc_obj.strip(), "role": "Companion"})
                                        _ward_seen_names.add(_wc_nm)
                        if _ward_candidates:
                            _wait_out = list(_cur_wait_list)
                            _wait_names = {_get_npc_name(c).lower() for c in _wait_out if _get_npc_name(c)}
                            for _tc_wait in _ward_candidates:
                                _tc_nm = _get_npc_name(_tc_wait).lower()
                                if _tc_nm and _tc_nm not in _wait_names:
                                    _wait_out.append(_tc_wait)
                                    _wait_names.add(_tc_nm)
                                elif not _tc_nm and _tc_wait not in _wait_out:
                                    _wait_out.append(_tc_wait)
                            session["waiting_outside_companions"] = _wait_out
                            if "extra" not in session or not isinstance(session["extra"], dict):
                                session["extra"] = {}
                            session["extra"]["waiting_outside_companions"] = list(_wait_out)
                            waiting_outside_companions_dirty = True
                            traveling_companions = []
                            stage_directives.append(
                                "[STAGE DIRECTION — REALM COMPANION WARD]: Companions cannot pass this threshold and wait by the portal for your return."
                            )
                    elif not _dest_r_rules.get("restrict_companions") and (_cur_wait_list or _pre_route_wait_list):
                        _rejoin_pool = _cur_wait_list or _pre_route_wait_list
                        session["waiting_outside_companions"] = []
                        if "extra" not in session or not isinstance(session["extra"], dict):
                            session["extra"] = {}
                        session["extra"]["waiting_outside_companions"] = []
                        waiting_outside_companions_dirty = True
                        for _w_comp in _rejoin_pool:
                            _w_nm = _get_npc_name(_w_comp).lower()
                            if _w_nm and _w_nm not in existing_comp_names:
                                traveling_companions.append(_w_comp)
                                existing_comp_names.add(_w_nm)
                        if not any("COMPANION REUNION" in str(d) for d in (route_res.get("stage_directives") or [])):
                            stage_directives.append(
                                "[STAGE DIRECTION — COMPANION REUNION]: Companions waiting at the threshold rejoin your party."
                            )
                elif _dest_realm_after and get_realm_rules(_nodes_map_r.get(_dest_realm_after)).get("restrict_companions"):
                    _ward_intra = list(_pre_route_wait_list)
                    _ward_intra_names = {_get_npc_name(c).lower() for c in _ward_intra if _get_npc_name(c)}
                    for _tc_i in traveling_companions:
                        _tc_inm = _get_npc_name(_tc_i).lower()
                        if _tc_inm and _tc_inm not in _ward_intra_names:
                            _ward_intra.append(_tc_i)
                            _ward_intra_names.add(_tc_inm)
                    if _ward_intra:
                        session["waiting_outside_companions"] = _ward_intra
                        if "extra" not in session or not isinstance(session["extra"], dict):
                            session["extra"] = {}
                        session["extra"]["waiting_outside_companions"] = list(_ward_intra)
                    traveling_companions = []
                stage_directives.extend(route_res["stage_directives"])
                _post_route_wait_list = list(session.get("waiting_outside_companions") or [])
                _post_route_wait_names = {_get_npc_name(c).lower() for c in _post_route_wait_list if _get_npc_name(c)}
                if _post_route_wait_names != _pre_route_wait_names:
                    waiting_outside_companions_dirty = True
                    if "extra" not in session or not isinstance(session["extra"], dict):
                        session["extra"] = {}
                    session["extra"]["waiting_outside_companions"] = list(_post_route_wait_list)
                unlocked_edges = list(route_res.get("unlocked_edges") or [])
                unlocked_nodes = list(route_res.get("unlocked_nodes") or [])
                consumed_key_items = list(route_res.get("consumed_key_items") or [])
                access_gate_info = route_res.get("access_gate") or {
                    "gated": route_res["gated"],
                    "barrier_node_id": route_res["barrier_node_id"],
                    "barrier_choices": route_res.get("barrier_choices") or [],
                }
                if route_res.get("barrier_choices"):
                    session["barrier_obstacle_choices"] = list(route_res["barrier_choices"])
                elif not route_res.get("gated"):
                    session.pop("barrier_obstacle_choices", None)

        # Hydrated fallback ONLY when session does not yet have a spatial graph node
        if not party_cohesion_deferred and not blocked_invalid_exit and not is_movement and not curr_nid:
            for a in actions:
                label = a.get("label", "") if isinstance(a, dict) else str(a)
                action_dest = extract_movement_destination(label, sess_id, current_zone=parsed_z, scen_key=scen_key)
                if action_dest:
                    dest_z, dest_p = action_dest
                    movement_dest_str = f"{dest_z} ➔ {dest_p}"
                    is_crit_fail = bool(a.get("check") and getattr(a["check"], "tier", "") == "crit_fail") if isinstance(a, dict) else False

                    if not is_crit_fail:
                        is_movement = True
                        # Classify companions traveling vs left behind
                        t_comps, l_patrons = classify_scene_npcs(session, actions, old_primary=old_primary, dest_primary=dest_p)
                        traveling_companions = t_comps or []
                        left_behind_patrons = l_patrons or []

                        # Scan facility residents for target station
                        lbl_lower = (label or "").lower()
                        facility_residents = []
                        if sess_id:
                            try:
                                facility_residents = db.get_school_characters_by_facility(sess_id, f"{dest_z} ➔ {dest_p}", limit=6)
                            except Exception:
                                facility_residents = []

                        for fr in facility_residents:
                            fr_nm = (fr.get("name") or "").strip().lower()
                            if fr_nm and (fr_nm in lbl_lower or (len(fr_nm.split()) > 1 and fr_nm.split()[0] in lbl_lower)):
                                fr_fac = fr.get("primary_facility") or ""
                                if fr_fac:
                                    _, _, fr_s = parse_tiered_location(fr_fac, scen_key, session_id=sess_id)
                                    if fr_s and fr_s not in ("Main Area", ""):
                                        target_station_sub = fr_s
                                        target_resident_name = fr.get("name")
                                        break

                        # Check quest sub-objectives if target station not found
                        if not target_station_sub and sess_id:
                            try:
                                with db.get_conn() as _c_conn:
                                    q_rows = _c_conn.execute(
                                        "SELECT sub_objectives_json FROM quests WHERE session_id=? AND status='Active'",
                                        (sess_id,)
                                    ).fetchall()
                                    for qr in q_rows:
                                        sub_objs = json.loads(qr["sub_objectives_json"] or "[]")
                                        for so in sub_objs:
                                            if not so.get("completed"):
                                                 t_loc = so.get("target_location", "")
                                                 t_npc = (so.get("target_npc") or "").strip().lower()
                                                 if t_loc:
                                                     qz, qp, qs = parse_tiered_location(t_loc, scen_key, session_id=sess_id)
                                                     if qp.lower() == dest_p.lower() and qs and qs not in ("Main Area", ""):
                                                         if not t_npc or (t_npc in lbl_lower or (len(t_npc.split()) > 1 and t_npc.split()[0] in lbl_lower)):
                                                             target_station_sub = qs
                                                             target_resident_name = so.get("target_npc")
                                                             break
                                        if target_station_sub:
                                            break
                            except Exception:
                                pass

                        from mechanics.world.locations.hierarchy import resolve_default_sublocation
                        loc_prompt_target = target_station_sub or resolve_default_sublocation(dest_p, dest_z, session_id=sess_id, scenario_key=scen_key)
                        effective_location = f"{dest_z} ➔ {dest_p} ➔ {loc_prompt_target}"
                    break

        # If not moving between primary facilities, evaluate hybrid sublocation or tactical focal point (per-player in co-op)
        if not party_cohesion_deferred and not blocked_invalid_exit and not is_movement and actions and not (is_privacy_action and not privacy_check_passed):
            c_node = session.get("current_node_id") or (db.resolve_node_id_from_location(sess_id, raw_curr) if sess_id else None)
            from mechanics.world.locations.seeds import get_detailed_node_props
            _gv_props = _get_gv()
            _stage_room_props = (
                get_detailed_node_props(
                    int(sess_id or 0),
                    str(c_node or ""),
                    scenario_key=scen_key,
                    props_ctx=_gv_props.props_ctx if _gv_props is not None else None,
                )
                if c_node
                else []
            )
            for _act_idx, _act_obj in enumerate(actions):
                _act_key = resolve_player_actor_key(_act_obj, session=session, party=party)
                _prev_anchor = dict(player_anchors.get(_act_key) or {})
                _act_cname = _resolve_anchor_char_name(_act_obj, party=party)
                _upd_anchor = _resolve_action_anchor_update(
                    _act_obj,
                    sess_id=sess_id,
                    raw_curr=raw_curr,
                    curr_node_id=c_node,
                    scen_key=scen_key,
                    detailed_props=_stage_room_props,
                    char_name=_act_cname,
                )
                if not _upd_anchor.get("matched"):
                    continue
                if _upd_anchor.get("kind") == "step_out":
                    _pa_step2 = {
                        "focal_point": "",
                        "anchor_prop_slug": "",
                        "cover_active": False,
                    }
                    if _act_cname:
                        _pa_step2["char_name"] = _act_cname
                    player_anchors[_act_key] = _pa_step2
                    player_took_prop_anchor_this_turn = True
                    anchored_actor_keys.add(_act_key)
                    if _act_idx == 0:
                        focal_point = ""
                        session["focal_point"] = ""
                        lead_anchor_shifted = True
                        stage_directives.append(
                            f"[STAGE DIRECTION — MICRO-POSITIONING]: Player stepped out from cover into {effective_location}."
                        )
                elif _upd_anchor.get("kind") == "focal_point":
                    _new_fp = str(_upd_anchor.get("focal_point") or "")
                    _new_slug = str(_upd_anchor.get("anchor_prop_slug") or "")
                    _new_cov = bool(_upd_anchor.get("cover_active", False))
                    _pa_fp2 = {
                        "focal_point": _new_fp,
                        "anchor_prop_slug": _new_slug,
                        "cover_active": _new_cov,
                    }
                    if _act_cname:
                        _pa_fp2["char_name"] = _act_cname
                    player_anchors[_act_key] = _pa_fp2
                    player_took_prop_anchor_this_turn = True
                    anchored_actor_keys.add(_act_key)
                    if _act_idx == 0:
                        focal_point = _new_fp
                        session["focal_point"] = focal_point
                        if _prev_anchor.get("anchor_prop_slug") != _new_slug or _prev_anchor.get("focal_point") != _new_fp:
                            lead_anchor_shifted = True
                        _act_lbl_low = str(_act_obj.get("label", "") if isinstance(_act_obj, dict) else _act_obj).lower()
                        _act_sub_low = str(_act_obj.get("sub_intent", "") if isinstance(_act_obj, dict) else "").lower()
                        lead_action_stealth_or_retreat = bool(
                            _new_cov
                            or _act_sub_low in ("hide", "dialogue_exit")
                            or (isinstance(_act_obj, dict) and (_act_obj.get("is_stealth") or _act_obj.get("stance") == "stealth"))
                            or any(k in _act_lbl_low for k in ("hide", "sneak", "duck", "crouch", "step back", "back away", "retreat", "walk away"))
                        )
                        if _upd_anchor.get("location") and _upd_anchor["location"] != raw_curr:
                            effective_location = _upd_anchor["location"]
                            movement_dest_str = effective_location
                            session["current_location"] = effective_location
                            is_movement = True
                            if is_privacy_action and privacy_check_passed and privacy_partner_name:
                                p_low = privacy_partner_name.lower().strip()
                                existing_comp_names = {_get_npc_name(c).lower() for c in traveling_companions if _get_npc_name(c)}
                                if p_low not in existing_comp_names:
                                    p_npc = next((n for n in (session.get("current_npcs") or []) if _get_npc_name(n).lower() == p_low), None)
                                    if p_npc:
                                        traveling_companions.append(p_npc)
                                    else:
                                        traveling_companions.append({"name": privacy_partner_name, "role": "Dialogue Partner", "status_effects": ["Present"]})
                                    existing_comp_names.add(p_low)
                        stage_directives.append(f"[STAGE DIRECTION — MICRO-POSITIONING]: Player moved to focal position '{focal_point}' within {effective_location}.")
                elif _upd_anchor.get("kind") == "architectural_room" and _act_idx == 0:
                    is_movement = True
                    effective_location = _upd_anchor["location"]
                    movement_dest_str = effective_location
                    session["current_location"] = effective_location
                    if _upd_anchor.get("node_id"):
                        effective_node_id = _upd_anchor["node_id"]
                        session["current_node_id"] = effective_node_id
                    active_barrier = None
                    session.pop("barrier_obstacle_choices", None)
                    focal_point = None
                    session["focal_point"] = None
                    for p_k in list(player_anchors.keys()):
                        player_anchors[p_k] = {"focal_point": "", "anchor_prop_slug": "", "cover_active": False}
                    pz, pp, _ = parse_tiered_location(effective_location, scen_key, session_id=sess_id)
                    t_comps, l_patrons = classify_scene_npcs(session, actions, old_primary=old_primary, dest_primary=pp)
                    traveling_companions = t_comps or []
                    if is_privacy_action and privacy_check_passed and privacy_partner_name:
                        p_low = privacy_partner_name.lower().strip()
                        existing_comp_names = {_get_npc_name(c).lower() for c in traveling_companions if _get_npc_name(c)}
                        if p_low not in existing_comp_names:
                            p_npc = next((n for n in (session.get("current_npcs") or []) if _get_npc_name(n).lower() == p_low), None)
                            if p_npc:
                                traveling_companions.append(p_npc)
                                existing_comp_names.add(p_low)
                    left_behind_patrons = l_patrons or []
                    stage_directives.append(f"[STAGE DIRECTION — ARCHITECTURAL EXPLORATION]: Entered inner chamber {effective_location}.")

        # Immediate Forced Eviction when ANY stealth/covert check fails inside a restricted, private, or curfew-locked area (Issue 11)
        if not party_cohesion_deferred and sess_id and actions and not is_movement:
            try:
                from mechanics.stealth import (
                    break_stealth,
                    is_strict_trespass_or_restricted_stealth_zone,
                    record_failed_stealth_lockout,
                )
                from mechanics.world.locations.access_gate import get_node_effective_access_info
                from mechanics.world.locations.pathfinding import resolve_safe_open_eviction_destination

                lead_act = actions[0] if isinstance(actions[0], dict) else {}
                chk_obj = lead_act.get("check")
                chk_tier = str(
                    (chk_obj.get("tier") if isinstance(chk_obj, dict) else getattr(chk_obj, "tier", ""))
                    if chk_obj is not None
                    else lead_act.get("tier", "")
                ).lower()
                chk_failed = chk_tier in ("fail", "failure", "crit_fail", "critical_failure") or (
                    chk_obj is not None
                    and not bool(chk_obj.get("succeeded", True) if isinstance(chk_obj, dict) else getattr(chk_obj, "succeeded", True))
                )
                act_lbl_low = str(lead_act.get("label") or lead_act.get("text") or "").lower()
                is_covert_attempt = bool(
                    lead_act.get("is_stealth")
                    or lead_act.get("stance") == "stealth"
                    or str(lead_act.get("intent") or "").lower() in ("stealth_covert", "stealth")
                    or str(lead_act.get("action_category") or "").lower() == "stealth"
                    or str(lead_act.get("approach") or "").lower() == "stealth_guile"
                    or any(
                        w in act_lbl_low
                        for w in (
                            "sneak", "infiltrate", "lockpick", "pick the lock", "slip past",
                            "creep", "[stealth", "[diversion", "shadow step", "careful bypass",
                        )
                    )
                )
                if chk_failed and is_covert_attempt:
                    c_nid = str(session.get("current_node_id") or db.resolve_node_id_from_location(sess_id, raw_curr) or "").strip()
                    c_day = int(session.get("current_day", 1) or 1)
                    c_min = int(session.get("current_minute", 480) or 480)
                    record_failed_stealth_lockout(session, node_id=c_nid, label=str(lead_act.get("label") or ""))
                    acc_here = (
                        get_node_effective_access_info(sess_id, c_nid, current_day=c_day, current_minute=c_min, scen_key=scen_key)
                        if c_nid
                        else {}
                    )
                    in_restricted_or_curfew = bool(
                        acc_here.get("access_tier") in ("restricted", "private", "locked")
                        or acc_here.get("curfew_active")
                        or acc_here.get("is_trespassing")
                        or acc_here.get("schedule_locked")
                        or is_strict_trespass_or_restricted_stealth_zone(session, lead_act)
                    )
                    if in_restricted_or_curfew:
                        evict_nid, evict_loc = resolve_safe_open_eviction_destination(
                            sess_id,
                            c_nid,
                            current_day=c_day,
                            current_minute=c_min,
                            scen_key=scen_key,
                            current_location=raw_curr,
                            previous_node_id=session.get("previous_node_id"),
                        )
                        if evict_loc and evict_loc != raw_curr:
                            is_movement = True
                            effective_location = evict_loc
                            effective_node_id = evict_nid or c_nid
                            movement_dest_str = evict_loc
                            session["current_node_id"] = effective_node_id
                            session["current_location"] = evict_loc
                            session["travel_minutes_elapsed"] = int(session.get("travel_minutes_elapsed") or 0) + 10
                            break_stealth(session, reason="evicted_from_restricted_area", break_all=True)
                            stage_directives.append(
                                f"[MANDATORY OUTCOME — STEALTH FAILURE & IMMEDIATE EVICTION]: "
                                f"The player failed their stealth check ('{lead_act.get('label', 'stealth attempt')}') inside {raw_curr}. "
                                f"They were immediately spotted by security/authority and forcibly escorted out to '{evict_loc}'. "
                                f"Place the end of the turn at '{evict_loc}'."
                            )
            except Exception:
                pass

    # Advance staged clock AFTER Phase 4 Spatial/Dijkstra so schedule checks use post-travel clock (D3)
    if callable(stage_clock_cb):
        stage_clock_cb(
            is_movement=is_movement,
            effective_location=effective_location,
            travel_minutes=session.get("travel_minutes_elapsed"),
            blocked_invalid_exit=blocked_invalid_exit,
        )

    # Compute dialogue intent
    from game_engine.turn.dialogue import _compute_dialogue_intent
    new_partners, has_exited_convo = _compute_dialogue_intent(session, actions)

    # Compute stage_npcs
    stage_npcs: list[dict] = []
    seen_stage_names = set()
    access_gate_info = access_gate_info if (access_gate_info and access_gate_info.get("gated")) else {"gated": False}

    def _add_stage_npc(npc_dict: dict):
        if not isinstance(npc_dict, dict):
            return
        nm = _get_npc_name(npc_dict)
        if not nm:
            return
        nm_low = nm.strip().lower()
        if nm_low not in seen_stage_names:
            seen_stage_names.add(nm_low)
            stage_npcs.append(dict(npc_dict))

    def _get_waiting_outside_names_low() -> set[str]:
        raw_wait = (
            session.get("waiting_outside_companions")
            if "waiting_outside_companions" in session
            else (session.get("extra") or {}).get("waiting_outside_companions")
        )
        wait_set: set[str] = set()
        for w_item in (raw_wait or ()):
            if isinstance(w_item, dict):
                w_nm = _get_npc_name(w_item).strip().lower()
                if w_nm:
                    wait_set.add(w_nm)
                if w_item.get("npc_id"):
                    wait_set.add(str(w_item["npc_id"]).strip().lower())
            elif isinstance(w_item, str) and w_item.strip():
                wait_set.add(w_item.strip().lower())
        return wait_set

    def _build_party_names_set() -> set[str]:
        p_set: set[str] = set()
        for grp in (party or session.get("party") or [], session.get("party_npcs") or [], session.get("temporary_companions") or []):
            for item in grp:
                obj = item[0] if isinstance(item, (tuple, list)) and item else item
                if isinstance(obj, dict) and obj.get("name"):
                    p_set.add(str(obj["name"]).strip().lower())
                elif isinstance(obj, str) and obj.strip():
                    p_set.add(obj.strip().lower())
        for tc in traveling_companions:
            t_nm = _get_npc_name(tc).strip().lower()
            if t_nm:
                p_set.add(t_nm)
        return p_set - _get_waiting_outside_names_low()

    def _apply_presence_outputs(
        pres_res: dict,
        *,
        include_tier5: bool = True,
        target_nid: Optional[str] = None,
    ) -> set[str]:
        nonlocal doorbell_events, crowd_flavor, crowd_state, epistemic_matrix, has_exited_convo, has_confidential_rendezvous
        blocked_keys: set[str] = set()
        if not isinstance(pres_res, dict):
            return blocked_keys
        doorbell_events = list(pres_res.get("doorbell_events") or [])
        crowd_flavor = str(pres_res.get("crowd_flavor") or "")
        if isinstance(pres_res.get("crowd_state"), dict):
            crowd_state = dict(pres_res["crowd_state"])
            crowd_state["overflow_candidates"] = list(crowd_state.get("overflow_candidates") or [])
            crowd_state.setdefault("flavor", crowd_flavor)
        if isinstance(pres_res.get("epistemic_matrix"), dict) and pres_res.get("epistemic_matrix"):
            epistemic_matrix = dict(pres_res["epistemic_matrix"])
        for dbell in doorbell_events:
            if not isinstance(dbell, dict):
                continue
            if (
                dbell.get("applicable")
                and not dbell.get("allowed")
                and dbell.get("doorbell_status") != "npc_ringing_player_door"
                and dbell.get("entry_mode") != "doorbell_ringing"
            ):
                d_name = str(dbell.get("name") or dbell.get("npc_name") or dbell.get("npc_id") or "Resident").strip()
                if d_name:
                    blocked_keys.add(d_name.lower())
                if dbell.get("npc_id"):
                    blocked_keys.add(str(dbell["npc_id"]).strip().lower())
                d_reason = str(dbell.get("reason") or dbell.get("doorbell_status") or "unanswered").strip()
                d_dir = (
                    f"[STAGE DIRECTION — DOORBELL UNANSWERED / REFUSED]: {d_name} did not answer the door "
                    f"({d_reason}). Do NOT depict {d_name} physically inside the scene or in npcs_present."
                )
                if d_dir not in stage_directives:
                    stage_directives.append(d_dir)

        tier2_matched = False
        for p_npc in (pres_res.get("present_npcs") or []):
            if not isinstance(p_npc, dict) or not p_npc.get("name"):
                continue
            p_tier = int(p_npc.get("presence_tier") or 5)
            p_reason = str(p_npc.get("presence_reason") or "").strip().lower()
            p_name = str(p_npc["name"]).strip()
            if p_name.lower() in blocked_keys:
                continue
            if p_tier >= 5 and not include_tier5:
                continue
            entry = dict(p_npc)
            entry.setdefault("status_effects", ["Present"])
            if p_tier == 1 or p_reason == "party":
                entry.setdefault("stage_role", "party_companion")
                entry.setdefault("attention_ring", "ring_2_attentive_peer")
            elif p_tier == 2 or p_reason == "commitment":
                tier2_matched = True
                entry.setdefault("role", "Rendezvous Partner")
                if not entry.get("role"):
                    entry["role"] = "Rendezvous Partner"
                rendezvous_participant_names.add(p_name.lower())
                if entry.get("npc_id"):
                    rendezvous_participant_names.add(str(entry["npc_id"]).strip().lower())
                if p_name not in new_partners:
                    new_partners.append(p_name)
                has_exited_convo = False
            elif p_tier == 3 or p_reason == "quest_pin":
                entry.setdefault("is_quest_target", True)
                entry.setdefault("stage_role", "room_bystander")
                entry.setdefault("attention_ring", "ring_2_attentive_peer")
            elif p_tier == 4 or p_reason == "doorbell_answered":
                entry.setdefault("role", "Resident")
                entry.setdefault("stage_role", "room_bystander")
                entry.setdefault("attention_ring", "ring_2_attentive_peer")
            else:
                entry.setdefault("role", entry.get("role") or (entry.get("basic_info") or {}).get("role") or "Resident")
                entry.setdefault("stage_role", "room_bystander")
                entry.setdefault("attention_ring", "ring_3_bystander")
                entry["scheduled_station"] = True
            _add_stage_npc(entry)

        if tier2_matched and sess_id:
            try:
                from mechanics.system.commitments_engine import get_active_rendezvous_at_node
                s_day_t = session.get("current_day") if isinstance(session, dict) else None
                s_min_t = session.get("current_minute") if isinstance(session, dict) else None
                for loc_p in ([target_nid, effective_location] if target_nid else [effective_location]):
                    if not loc_p:
                        continue
                    for appt in get_active_rendezvous_at_node(sess_id, loc_p, current_day=s_day_t, current_minute=s_min_t):
                        if bool(appt.get("is_confidential") or (appt.get("metadata") or {}).get("is_romantic")):
                            has_confidential_rendezvous = True
                            break
            except Exception:
                pass
        elif not tier2_matched and session.get("current_minute") is None and not _session_has_world_nodes(sess_id):
            _check_rendezvous_for_stage(effective_location, target_nid)
        return blocked_keys

    if is_movement:
        # 1. Traveling companions
        for c in traveling_companions:
            _add_stage_npc(c)

        if not effective_node_id:
            effective_node_id = db.resolve_node_id_from_location(sess_id, effective_location) if (sess_id and effective_location) else None

        if access_gate_info.get("patrol_npc"):
            _add_stage_npc(access_gate_info["patrol_npc"])
            patrol_nm = access_gate_info["patrol_npc"].get("name")
            if patrol_nm and patrol_nm not in new_partners:
                new_partners.append(patrol_nm)

        # 2-5. Unified closed-world presence resolver (Tiers 1-6)
        if not access_gate_info.get("gated") and sess_id:
            curr_stage_day = int(session.get("current_day", 1) or 1)
            raw_min = session.get("current_minute")
            curr_stage_min = int(raw_min) if raw_min is not None else None
            eff_turn_val = _resolve_active_turn_1based(session)
            try:
                pres_res = _run_stage_presence_check(
                    int(sess_id),
                    effective_node_id,
                    effective_location or "",
                    curr_stage_day,
                    curr_stage_min,
                    scen_key,
                    _build_party_names_set(),
                    actions,
                    session,
                    eff_turn_val,
                    persist_db=bool(persist_db),
                    staged_ops=pending_roster_ops,
                )
                blocked_res_keys = _apply_presence_outputs(pres_res, include_tier5=True, target_nid=effective_node_id)
            except Exception as _pres_err:
                log.debug("resolve_node_presence movement fallback (%s): %s", effective_node_id, _pres_err)
                blocked_res_keys = set()
                _check_rendezvous_for_stage(effective_location, effective_node_id)

            if target_resident_name and not _session_has_world_nodes(sess_id):
                min_chk = curr_stage_min if curr_stage_min is not None else 480
                if (
                    target_resident_name.strip().lower() not in blocked_res_keys
                    and (420 <= (min_chk % 1440) < 1200)
                ):
                    _add_stage_npc({"name": target_resident_name, "role": "Resident", "status_effects": ["Present"]})

            if not _session_has_world_nodes(sess_id):
                try:
                    from mechanics.world.presence.npc_schedule import dispatch_micro_social_npcs
                    for micro_npc in dispatch_micro_social_npcs(sess_id, effective_node_id, session):
                        if isinstance(micro_npc, dict):
                            _add_stage_npc(micro_npc)
                        elif isinstance(micro_npc, str) and micro_npc.strip():
                            _add_stage_npc({"name": micro_npc.strip(), "role": "Companion", "status_effects": ["Present"]})
                except Exception:
                    pass

            # Explicitly relocated same-day schedule-departed overrides
            if effective_location:
                try:
                    from mechanics.world.waypoints import check_location_matches_waypoint
                    curr_min_rel = int(session.get("current_minute", 480) or 480)
                    curr_day_rel = int(session.get("current_day", 1) or 1)
                    curr_blk_rel = get_time_block_key(curr_min_rel)
                    rel_overrides = session.get("npc_relocated_overrides")
                    if not isinstance(rel_overrides, dict) and isinstance(session.get("extra"), dict):
                        rel_overrides = session["extra"].get("npc_relocated_overrides")
                    if isinstance(rel_overrides, dict):
                        for _, r_rec in rel_overrides.items():
                            if not isinstance(r_rec, dict):
                                continue
                            r_nm = str(r_rec.get("name") or "").strip()
                            r_loc = str(r_rec.get("location") or "").strip()
                            r_nid = str(r_rec.get("node_id") or "").strip()
                            if not r_nm or r_nm.lower() in seen_stage_names or r_nm.lower() in blocked_res_keys:
                                continue
                            if int(r_rec.get("day") or curr_day_rel) != curr_day_rel:
                                continue
                            dep_min = int(r_rec.get("minute") if r_rec.get("minute") is not None else curr_min_rel)
                            same_blk = (not r_rec.get("block")) or (str(r_rec.get("block")) == curr_blk_rel)
                            if not same_blk and not (0 <= (curr_min_rel - dep_min) <= 180):
                                continue
                            rel_match = False
                            if r_nid and effective_node_id and sess_id:
                                rel_match = (
                                    r_nid == effective_node_id
                                    or db.is_descendant_of(sess_id, effective_node_id, r_nid)
                                    or db.is_descendant_of(sess_id, r_nid, effective_node_id)
                                )
                            if not rel_match and r_loc:
                                rel_match = check_location_matches_waypoint(
                                    effective_location, r_loc, session_id=sess_id, current_node_id=effective_node_id
                                ) or (r_loc.split("➔")[-1].strip().lower() in effective_location.lower())
                            if rel_match:
                                _add_stage_npc({
                                    "name": r_nm,
                                    "role": "Resident",
                                    "status_effects": ["Present"],
                                    "stage_role": "room_bystander",
                                    "attention_ring": "ring_3_bystander",
                                    "scheduled_station": True,
                                })
                except Exception:
                    pass
    else:
        # Same location: start with current_npcs
        old_npcs = session.get("current_npcs") or []
        curr_min = int(480 if session.get("current_minute") is None else session.get("current_minute"))
        curr_day = int(session.get("current_day", 1) or 1)
        prev_min = session.get("_prev_turn_minute")
        prev_day = session.get("_prev_turn_day")
        curr_node_id_val = session.get("current_node_id") or (db.resolve_node_id_from_location(sess_id, raw_curr) if sess_id else None)
        bound_info = {"crossed": False}

        if prev_min is not None and (prev_min != curr_min or (prev_day is not None and prev_day != curr_day)):
            from mechanics.world.presence.schedules import detect_schedule_boundary_crossed
            bound_info = detect_schedule_boundary_crossed(prev_day or curr_day, prev_min, curr_day, curr_min, scen_key=scen_key)
            if bound_info.get("crossed"):
                trans_lbl = bound_info.get("transition_label") or "Schedule Transition"
                stage_directives.append(
                    f"[STAGE DIRECTION — SCHEDULE TRANSITION ({trans_lbl})]: Time block shifted to {bound_info.get('new_phase')}. "
                    f"Ambient room occupants transition to their scheduled locations."
                )
                partner_names_lower = {p.strip().lower() for p in new_partners}
                for n in list(old_npcs):
                    n_nm = _get_npc_name(n)
                    if not n_nm or n_nm.strip().lower() in partner_names_lower:
                        continue
                    from mechanics.world.presence.npc_schedule import get_npc_scheduled_node_id
                    n_target_nid = get_npc_scheduled_node_id(n, current_minute=curr_min, current_day=curr_day, scen_key=scen_key, session_id=sess_id)
                    if n_target_nid and curr_node_id_val:
                        is_co_located = (
                            n_target_nid == curr_node_id_val
                            or db.is_descendant_of(sess_id, curr_node_id_val, n_target_nid)
                            or db.is_descendant_of(sess_id, n_target_nid, curr_node_id_val)
                        )
                        if not is_co_located:
                            schedule_departed_npcs.append(n_nm)

        _wait_low_same = _get_waiting_outside_names_low()
        for n in old_npcs:
            if not isinstance(n, dict):
                continue
            nm = _get_npc_name(n)
            if not nm or nm in schedule_departed_npcs:
                continue
            if nm.strip().lower() in _wait_low_same or str(n.get("npc_id") or "").strip().lower() in _wait_low_same:
                continue
            if has_exited_convo and nm.strip().lower() in [p.lower() for p in get_session_dialogue_partners(session)]:
                pass
            _add_stage_npc(n)

        # Traveling/temporary companions and party members who are with the player
        for comp in (
            list(session.get("temporary_companions") or [])
            + list(session.get("party_npcs") or [])
            + list(party or session.get("party") or [])
        ):
            if isinstance(comp, dict) and comp.get("name"):
                c_name = comp.get("name")
                c_low_same = c_name.strip().lower()
                c_id_same = str(comp.get("npc_id") or "").strip().lower()
                if c_low_same in _wait_low_same or (c_id_same and c_id_same in _wait_low_same):
                    continue
                if c_low_same not in seen_stage_names:
                    _add_stage_npc({
                        "name": c_name,
                        "role": comp.get("role") or "Companion",
                        "status_effects": ["Present"],
                        "stage_role": "party_companion",
                        "attention_ring": "ring_2_attentive_peer"
                    })

        # Same-location closed-world presence resolver (Tiers 1-6)
        if sess_id and not access_gate_info.get("gated"):
            eff_turn_val = _resolve_active_turn_1based(session)
            raw_min_same = session.get("current_minute")
            curr_min_same = int(raw_min_same) if raw_min_same is not None else None
            try:
                pres_same = _run_stage_presence_check(
                    int(sess_id),
                    curr_node_id_val,
                    effective_location or "",
                    curr_day,
                    curr_min_same,
                    scen_key,
                    _build_party_names_set(),
                    actions,
                    session,
                    eff_turn_val,
                    persist_db=bool(persist_db),
                    staged_ops=pending_roster_ops,
                )
                pres_names_low = {
                    str(pn.get("name") or "").strip().lower()
                    for pn in (pres_same.get("present_npcs") or [])
                    if isinstance(pn, dict) and pn.get("name")
                }
                blocked_same = _apply_presence_outputs(pres_same, include_tier5=True, target_nid=curr_node_id_val)
                if _session_has_world_nodes(sess_id) and old_npcs:
                    roster_same_low = {
                        str(r.get("name") or "").strip().lower()
                        for r in (db.get_world_roster(int(sess_id), include_legacy_rosters=False) or [])
                        if isinstance(r, dict) and r.get("name") and str(r.get("origin") or "").lower() != "legacy_adapter"
                    }
                    keep_active_low = (
                        {p.strip().lower() for p in new_partners if p}
                        | ({str(session.get("dialogue_partner") or "").strip().lower()} if not has_exited_convo else set())
                        | _build_party_names_set()
                    ) - {""}
                    pruned_same = []
                    for sn in stage_npcs:
                        sn_low = _get_npc_name(sn).strip().lower()
                        if sn_low in blocked_same and sn_low not in keep_active_low:
                            seen_stage_names.discard(sn_low)
                            continue
                        if sn_low in roster_same_low and sn_low not in pres_names_low and sn_low not in keep_active_low:
                            seen_stage_names.discard(sn_low)
                            continue
                        pruned_same.append(sn)
                    stage_npcs = pruned_same
            except Exception as _pres_same_err:
                log.debug("resolve_node_presence same-loc fallback (%s): %s", curr_node_id_val, _pres_same_err)
                _check_rendezvous_for_stage(effective_location, curr_node_id_val)

        # Multi-Turn Threshold Evaluation (Turn 2 breach / intercom / sneak / truancy attempt)
        curr_loc = session.get("current_location", "")
        action_str = " ".join(str(a.get("label", "") if isinstance(a, dict) else a) for a in (actions or [])).lower()
        _has_threshold_action_kw = any(w in action_str for w in (
            "sneak in", "sneak out", "pick the lock", "pick lock", "climb", "scale", "fence",
            "ring the intercom", "talk your way", "convince the gatekeeper", "excuse", "slip away",
            "return to campus", "turn back", "step away", "unlock",
        ))
        is_threshold_turn = (
            bool(active_barrier)
            or "outside the locked entrance" in curr_loc.lower()
            or _has_threshold_action_kw
        )
        focal_low = str(session.get("focal_point") or "").lower()
        curr_nid_thresh = str(session.get("current_node_id") or "")
        if (
            curr_nid_thresh in ("loc_et_fox_torii_tunnel", "loc_bunian_threshold_glade", "sub_uc_black_font", "sub_ghoul_inner_plaza")
            or "illusion veil" in focal_low
            or "sealed sanctuary veil" in focal_low
            or "sentinel" in focal_low
            or any(w in action_str for w in ("atonement", "sacred aburaage", "bunga rampai", "black myrrh", "cypress incense", "present sacred offering", "outsider toll", "pay toll"))
        ):
            is_threshold_turn = True
        if player_took_prop_anchor_this_turn and not _has_threshold_action_kw:
            # Player ducked behind / stepped out of a hallway prop while halted at a threshold:
            # keep `active_threshold_barrier` & `barrier_obstacle_choices` intact without wiping `focal_point`.
            is_threshold_turn = False
        if is_threshold_turn and sess_id:
            curr_node_id = (
                (active_barrier.get("barrier_node_id") if isinstance(active_barrier, dict) else None)
                or session.get("current_node_id")
                or db.resolve_node_id_from_location(sess_id, curr_loc)
            )
            if curr_node_id:
                try:
                    from mechanics.world.locations.access_gate import evaluate_node_access_gate
                    _gv_gate = _get_gv()
                    access_gate_info = evaluate_node_access_gate(
                        sess_id, curr_node_id, session,
                        actions=actions, party=party, companions=session.get("temporary_companions", []),
                        persist_db=persist_db,
                        graph_view=_gv_gate,
                    )
                    if persist_db and (not access_gate_info.get("gated") or access_gate_info.get("unlocked_by")):
                        _invalidate_gv()
                        _gv_gate = _get_gv()
                    if isinstance(access_gate_info.get("staged_folklore_ops"), dict) and access_gate_info["staged_folklore_ops"]:
                        pending_folklore_ops.update(access_gate_info["staged_folklore_ops"])
                    if access_gate_info.get("prompt_directive") and access_gate_info["prompt_directive"] not in stage_directives:
                        stage_directives.append(access_gate_info["prompt_directive"])
                    if access_gate_info.get("patrol_npc"):
                        _add_stage_npc(access_gate_info["patrol_npc"])
                        patrol_nm = access_gate_info["patrol_npc"].get("name")
                        if patrol_nm and patrol_nm not in new_partners:
                            new_partners.append(patrol_nm)
                    elif not access_gate_info.get("gated"):
                        active_barrier = None
                        session.pop("barrier_obstacle_choices", None)
                        for p_k in list(player_anchors.keys()):
                            player_anchors[p_k] = {"focal_point": "", "anchor_prop_slug": "", "cover_active": False}
                        if access_gate_info.get("returned_to_campus"):
                            from mechanics.world.locations.seeds import get_session_school_name
                            school_zone = get_session_school_name(sess_id, scen_key) or "Main Academy Campus"
                            curr_node_id = "loc_courtyard"
                            effective_node_id = curr_node_id
                            session["current_node_id"] = curr_node_id
                            effective_location = f"{school_zone} ➔ Central Courtyard ➔ Main Area"
                            focal_point = None
                        elif access_gate_info.get("resolved_target_node_id"):
                            curr_node_id = access_gate_info["resolved_target_node_id"]
                            effective_node_id = curr_node_id
                            session["current_node_id"] = curr_node_id
                            res_node = (
                                _gv_gate.get_node(curr_node_id)
                                if _gv_gate is not None
                                else db.get_world_node(sess_id, curr_node_id)
                            )
                            if res_node:
                                p_node = (
                                    (_gv_gate.get_node(res_node["parent_id"]) if _gv_gate is not None else db.get_world_node(sess_id, res_node["parent_id"]))
                                    if res_node.get("parent_id")
                                    else None
                                )
                                z_node = (
                                    (_gv_gate.get_node(p_node["parent_id"]) if _gv_gate is not None else db.get_world_node(sess_id, p_node["parent_id"]))
                                    if (p_node and p_node.get("parent_id"))
                                    else p_node
                                )
                                zn = z_node["name"] if z_node else "Commercial District"
                                pn = p_node["name"] if (p_node and res_node.get("node_type") == "ROOM") else res_node["name"]
                                sn = res_node["name"] if res_node.get("node_type") == "ROOM" else "Main Area"
                                effective_location = f"{zn} ➔ {pn} ➔ {sn}"
                            focal_point = None
                        else:
                            # Unlocked! Clear threshold sub-location and move inside!
                            from mechanics.world.locations.pathfinding import format_node_hierarchy
                            effective_node_id = curr_node_id
                            node_loc = format_node_hierarchy(sess_id, curr_node_id, graph_view=_gv_gate) if curr_node_id else ""
                            if node_loc and "➔" in node_loc:
                                effective_location = node_loc
                            else:
                                sep = "➔" if "➔" in curr_loc else "->"
                                parts = [p.strip() for p in curr_loc.split(sep) if p.strip()]
                                pz = parts[0] if len(parts) >= 1 else "Main Academy Campus"
                                pp = parts[1] if len(parts) >= 2 else (parts[0] if parts else "Main Area")
                                effective_location = f"{pz} ➔ {pp} ➔ Main Area"
                            focal_point = None

                        if effective_node_id and effective_node_id != curr_node_id_val:
                            try:
                                pres_unlock = _run_stage_presence_check(
                                    int(sess_id),
                                    effective_node_id,
                                    effective_location or "",
                                    curr_day,
                                    int(session["current_minute"]) if session.get("current_minute") is not None else None,
                                    scen_key,
                                    _build_party_names_set(),
                                    actions,
                                    session,
                                    _resolve_active_turn_1based(session),
                                    persist_db=bool(persist_db),
                                    staged_ops=pending_roster_ops,
                                )
                                _apply_presence_outputs(pres_unlock, include_tier5=True, target_nid=effective_node_id)
                            except Exception:
                                pass
                    else:
                        if access_gate_info.get("halt_location_override"):
                            effective_location = access_gate_info["halt_location_override"]
                        if access_gate_info.get("node_id"):
                            curr_node_id = access_gate_info["node_id"]
                            effective_node_id = curr_node_id
                            session["current_node_id"] = curr_node_id
                        active_barrier = access_gate_info.get("threshold_barrier") or {
                            "barrier_node_id": str(access_gate_info.get("node_id") or curr_node_id or ""),
                            "label": str(access_gate_info.get("focal_point") or "Outside the Locked Entrance"),
                            "reason_code": str(access_gate_info.get("reason_code") or "locked"),
                        }
                        if access_gate_info.get("barrier_choices"):
                            session["barrier_obstacle_choices"] = list(access_gate_info["barrier_choices"])
                        if not (player_anchors.get(lead_act_key) or {}).get("anchor_prop_slug"):
                            focal_point = access_gate_info.get("focal_point") or "Outside the Locked Entrance"
                except Exception:
                    pass

    # Active Quest Witness Staging (D3): daytime non-private rooms stage open/bonus witnesses; off-hours leaves traces
    if sess_id and effective_location and not access_gate_info.get("gated"):
        try:
            from mechanics.world.waypoints.matching import check_location_matches_waypoint

            wit_curr_min = int(480 if session.get("current_minute") is None else session.get("current_minute"))
            wit_is_daytime = 420 <= (wit_curr_min % 1440) < 1320
            wit_dest_nid = (
                effective_node_id
                or session.get("current_node_id")
                or db.resolve_node_id_from_location(sess_id, effective_location)
            )
            wit_priv_dest = False
            if wit_dest_nid:
                wit_node_obj = db.get_world_node(sess_id, wit_dest_nid)
                if wit_node_obj and str(wit_node_obj.get("privacy_level") or "").lower() in ("private", "restricted", "discreet"):
                    wit_priv_dest = True
            if not wit_priv_dest:
                eff_low = str(effective_location or "").lower()
                if any(pk in eff_low for pk in ("bedroom", "dorm room", "private suite", "private quarters")):
                    wit_priv_dest = True

            if not wit_is_daytime:
                keep_wit_names = (
                    {str(p).strip().lower() for p in (new_partners or []) if p}
                    | {_get_npc_name(c).strip().lower() for c in (traveling_companions or []) if _get_npc_name(c)}
                )
                filtered_wit_npcs = []
                for sn in stage_npcs:
                    sn_low = _get_npc_name(sn).strip().lower()
                    if isinstance(sn, dict) and sn.get("quest_witness") and sn_low not in keep_wit_names:
                        seen_stage_names.discard(sn_low)
                        continue
                    filtered_wit_npcs.append(sn)
                stage_npcs = filtered_wit_npcs
            elif not wit_priv_dest:
                active_qs = db.get_session_quests(sess_id, status="Active") or []
                active_qids = {str(aq.get("quest_id") or "") for aq in active_qs if aq.get("quest_id")}
                if active_qids:
                    eff_parts = [p.strip().lower() for p in re.split(r"\s*(?:➔|->|✖)\s*", str(effective_location)) if p.strip()]
                    cand_lookup: dict[str, dict] = {}
                    for cand in (_get_stage_contacts() + _get_stage_roster()):
                        if isinstance(cand, dict):
                            cnm = str(cand.get("name") or "").strip().lower()
                            if cnm and cnm not in cand_lookup:
                                cand_lookup[cnm] = cand

                    for dos in (db.get_session_quest_dossiers(sess_id) or []):
                        if str(dos.get("quest_id") or "") not in active_qids:
                            continue
                        clx = dos.get("climax_spec") or {}
                        for st in (clx.get("main_stages") or []):
                            if not isinstance(st, dict) or st.get("is_climax_stage"):
                                continue
                            st_status = str(st.get("status") or "").lower()
                            st_done = bool(st.get("completed") or st_status in ("completed", "bypassed"))
                            st_active = (st_status == "active") or (not st_done and st_status != "locked")
                            for src in (st.get("clue_sources") or []):
                                if not isinstance(src, dict) or str(src.get("kind") or "").lower() != "witness":
                                    continue
                                src_status = str(src.get("status") or "open").lower()
                                eligible = (st_active and src_status == "open") or (st_done and bool(src.get("bonus")) and src_status != "claimed")
                                if not eligible:
                                    continue
                                w_npc = str(src.get("npc_name") or "").strip()
                                w_loc = str(src.get("location") or "").strip()
                                if not w_npc or not w_loc or w_npc.lower() in seen_stage_names:
                                    continue
                                if not check_location_matches_waypoint(effective_location, w_loc, session_id=sess_id):
                                    continue
                                s_parts = [p.strip().lower() for p in re.split(r"\s*(?:➔|->|✖)\s*", w_loc) if p.strip()]
                                if len(s_parts) >= 2:
                                    s_leaf = s_parts[-2] if s_parts[-1] in ("main area", "area", "") else s_parts[-1]
                                    if s_leaf not in eff_parts and (not eff_parts or eff_parts[-1] != s_leaf):
                                        continue
                                base_c = cand_lookup.get(w_npc.lower()) or {}
                                w_role = base_c.get("role") or (base_c.get("basic_info") or {}).get("role") or "Witness"
                                w_grade = base_c.get("grade") or (base_c.get("basic_info") or {}).get("grade") or ""
                                _add_stage_npc({
                                    "name": w_npc,
                                    "role": w_role,
                                    "grade": w_grade,
                                    "status_effects": ["Present"],
                                    "stage_role": "room_bystander",
                                    "attention_ring": "ring_2_attentive_peer",
                                    "is_quest_target": True,
                                    "quest_witness": True,
                                })
        except Exception:
            pass

    # Folklore Villages: Non-Spoiler Roster Seeding, Sanctuary Non-Aggression Pact, Leyline Check & Stage Hydration
    from catalogs import scenario_data as _fk_scen_data
    if sess_id and (
        _fk_scen_data.is_anomalous_incursions_scenario(scen_key)
        or _fk_scen_data.is_anomalous_high_school_scenario(scen_key)
        or "urban_anomalies" in str(scen_key).lower()
    ):
        try:
            from mechanics.characters.rosters.folklore_roster import (
                ensure_folklore_villager_roster,
                ensure_spirit_crossroads_roster,
                get_scheduled_crossroads_npcs_for_node,
                get_scheduled_villagers_for_node,
                hydrate_crossroads_cast_for_node,
                hydrate_village_cast_for_node,
                resolve_glamour_wanderer_interaction,
            )
            from mechanics.world.locations.spirit_realm.folklore_spirit_realm import (
                SPIRIT_SPARRING_ROOMS,
                is_node_in_crossroads_truce,
                is_node_in_sanctuary_pact_zone,
                is_node_in_spirit_realm,
                resolve_crossroads_neutral_truce_ejection,
                resolve_spirit_sparring_drill,
            )
            from mechanics.world.locations.spirit_realm.folklore_veil import (
                VEILED_INNER_ROOM_IDS,
                apply_sanctuary_treaty_violation,
                maybe_evaluate_leyline_passage,
                preview_sanctuary_treaty_violation,
                resolve_folklore_village_for_node,
            )

            eff_turn_num = _resolve_active_turn_1based(session)
            ensure_folklore_villager_roster(sess_id, session=session, persist_db=persist_db)
            if not persist_db:
                pending_folklore_ops["ensure_roster"] = True

            active_stage_nid = str(
                (effective_node_id or "")
                or session.get("current_node_id")
                or ""
            ).strip()
            v_key_here, _ = resolve_folklore_village_for_node(sess_id, active_stage_nid) if active_stage_nid else (None, None)

            act_text_combined = " ".join(str(a.get("label", "") if isinstance(a, dict) else a) for a in (actions or [])).lower()
            lead_act_dict = actions[0] if (actions and isinstance(actions[0], dict)) else {}
            lead_intent_low = str(lead_act_dict.get("intent") or "").strip().lower()
            is_sparring_action = bool(
                active_stage_nid in SPIRIT_SPARRING_ROOMS
                and (
                    lead_intent_low == "spirit_spar_drill"
                    or any(tok in act_text_combined for tok in ("spar", "drill", "practice", "form", "katana", "bokken", "silat", "stance"))
                )
            )
            sanctuary_vk = is_node_in_sanctuary_pact_zone(
                active_stage_nid,
                action_intent=lead_intent_low,
                action_label=act_text_combined,
            )
            in_crossroads_truce = is_node_in_crossroads_truce(active_stage_nid)
            is_hostile_verb = bool(
                (
                    lead_intent_low in (
                        "combat_hostile",
                        "combat_attack",
                        "combat",
                        "attack",
                        "hostile",
                        "hostile_action",
                        "offensive_spell",
                    )
                    or bool(re.search(r"\b(attack|strike|slash|shoot|stab|ambush|assault|hostile)\b", act_text_combined))
                    or any(
                        kw in act_text_combined
                        for kw in (
                            "deploy containment",
                            "throw containment",
                            "contain spirit",
                            "capture villager",
                            "exorcise villager",
                        )
                    )
                )
                and not any(benign in act_text_combined for benign in ("friendly spar", "practice", "apologize", "atonement"))
            )

            if is_sparring_action:
                spar_stat = str(lead_act_dict.get("stat") or "AGI").strip().upper()
                spar_uid = int((session or {}).get("host_user_id") or 0)
                if persist_db:
                    spar_res = resolve_spirit_sparring_drill(
                        sess_id,
                        active_stage_nid,
                        stat=spar_stat,
                        user_id=spar_uid or None,
                        turn_number=eff_turn_num,
                    )
                    stage_directives.append(
                        f"[STAGE DIRECTION — FRIENDLY SPIRIT SPARRING DRILL]: Non-lethal sparring drill completed "
                        f"({spar_res.get('buff_name', 'Stance')}, +{spar_res.get('xp_gained', 0)} XP, +3 Court standing, 0 HP harm)."
                    )
                else:
                    pending_folklore_ops["sparring_drill"] = {
                        "node_id": active_stage_nid,
                        "stat": spar_stat,
                        "user_id": spar_uid,
                    }
                    stage_directives.append(
                        "[STAGE DIRECTION — FRIENDLY SPIRIT SPARRING DRILL]: Non-lethal sparring practice begins in the courtyard (Sanctuary Pact exempt; zero lethal risk)."
                    )
            elif is_hostile_verb and in_crossroads_truce:
                if persist_db:
                    truce_res = resolve_crossroads_neutral_truce_ejection(
                        sess_id,
                        turn_number=eff_turn_num,
                    )
                else:
                    pending_folklore_ops["crossroads_truce_ejection"] = True
                    truce_res = {
                        "expelled": True,
                        "ejected_node_id": "sub_wilds_ward_camp",
                        "ejected_location": db.format_node_tiered_location(sess_id, "sub_wilds_ward_camp")
                        or "The Weeping Bleedwood — Untamed Spirit Wilds ➔ Joint Ward-Stone Perimeter Camp ➔ Joint Frontier Ward-Stone Triage Camp",
                        "prompt_directive": (
                            "[STAGE DIRECTION — DUSK CONFLUENCE NEUTRAL TRUCE]: Market wardens dissolve the brawl beneath golden "
                            "truce-lanterns, escorting the party 15 minutes down the mist-path to the Joint Ward-Stone Perimeter Camp without banishing either village."
                        ),
                    }
                if truce_res.get("expelled"):
                    is_movement = True
                    effective_node_id = truce_res["ejected_node_id"]
                    effective_location = truce_res["ejected_location"]
                    movement_dest_str = effective_location
                    focal_point = None
                    stage_directives.append(truce_res["prompt_directive"])
            elif is_hostile_verb and sanctuary_vk:
                if persist_db:
                    expel_res = apply_sanctuary_treaty_violation(
                        sess_id,
                        sanctuary_vk,
                        turn_number=eff_turn_num,
                        session=session,
                    )
                else:
                    expel_res = preview_sanctuary_treaty_violation(
                        sess_id,
                        sanctuary_vk,
                        session=session,
                    )
                    if expel_res.get("expelled"):
                        pending_folklore_ops["treaty_violation_village"] = sanctuary_vk
                if expel_res.get("expelled"):
                    is_movement = True
                    effective_node_id = expel_res["ejected_node_id"]
                    effective_location = expel_res["ejected_location"]
                    movement_dest_str = effective_location
                    focal_point = None
                    stage_npcs = [
                        n for n in stage_npcs
                        if not (
                            (n.get("basic_info") or {}).get("is_folklore_villager")
                            or (n.get("basic_info") or {}).get("anomalous_npc_tag") == "folklore_villager"
                        )
                    ]
                    seen_stage_names = {_get_npc_name(n).strip().lower() for n in stage_npcs if _get_npc_name(n)}
                    stage_directives.append(expel_res["prompt_directive"])
            else:
                ley_res = maybe_evaluate_leyline_passage(
                    sess_id,
                    session=session,
                    actions=actions,
                    party=party,
                    turn_number=eff_turn_num,
                    persist_db=persist_db,
                )
                if ley_res and ley_res.get("unlocked"):
                    if not persist_db:
                        pending_folklore_ops["unlock_leyline_reason"] = str(ley_res.get("reason") or "leyline_attuned")
                    stage_directives.append(
                        "[STAGE DIRECTION — LEYLINE SPIRIT PASSAGE ATTUNED]: The hidden mountain root-arch and azure foxfire shrine resonate in unison, "
                        "opening a 2-minute Leyline Spirit Passage linking Sato-no-Inari and Kampung Kayangan!"
                    )

                if active_stage_nid and not access_gate_info.get("gated"):
                    folklore_candidate_nodes = (
                        set(VEILED_INNER_ROOM_IDS["kitsune"])
                        | set(VEILED_INNER_ROOM_IDS["bunian"])
                        | set(VEILED_INNER_ROOM_IDS["ghoul"])
                        | {
                            "loc_et_fox_torii_tunnel",
                            "loc_bunian_threshold_glade",
                            "sub_uc_black_font",
                            "loc_es_lantern_tea_street",
                            "sub_es_lantern_steps",
                            "loc_es_bamboo_footbath_bridge",
                            "sub_es_vermilion_bridge",
                            "loc_forest_trails",
                            "sub_trail_gateway",
                            "sub_cedar_bridge",
                            "loc_hosp_emergency_triage",
                            "loc_hosp_morgue",
                            "sub_crypt_ossuary",
                            "sub_uc_salvage_stalls",
                            "sub_uc_tunnel_cantina",
                        }
                    )
                    in_spirit_now = is_node_in_spirit_realm(sess_id, active_stage_nid)
                    curr_min_fk = int(session.get("current_minute", 480) or 480)
                    if in_spirit_now and (
                        active_stage_nid.startswith((
                            "loc_crossroads_", "sub_crossroads_",
                            "loc_wilds_", "sub_wilds_",
                            "loc_peaks_", "sub_peaks_",
                            "loc_mire_", "sub_mire_",
                            "loc_boneyard_", "sub_boneyard_",
                        ))
                    ):
                        ensure_spirit_crossroads_roster(sess_id, session=session, persist_db=persist_db)
                        if persist_db:
                            xr_here = hydrate_crossroads_cast_for_node(
                                sess_id,
                                active_stage_nid,
                                current_minute=curr_min_fk,
                                turn_number=eff_turn_num,
                            )
                        else:
                            xr_here = get_scheduled_crossroads_npcs_for_node(
                                sess_id,
                                active_stage_nid,
                                current_minute=curr_min_fk,
                                session=session,
                                persist_db=False,
                            )
                            if xr_here:
                                pending_folklore_ops["hydrate_crossroads_node"] = {
                                    "node_id": active_stage_nid,
                                    "current_minute": curr_min_fk,
                                }
                        for x_ct in xr_here:
                            if len(stage_npcs) >= 5:
                                break
                            x_nm = _get_npc_name(x_ct)
                            if not x_nm or x_nm.strip().lower() in seen_stage_names:
                                continue
                            x_bi = x_ct.get("basic_info") if isinstance(x_ct.get("basic_info"), dict) else {}
                            _add_stage_npc({
                                "npc_id": x_ct.get("npc_id"),
                                "name": x_nm,
                                "role": x_ct.get("role") or x_bi.get("role") or "Spirit Conduit Resident",
                                "race": x_ct.get("race") or x_bi.get("race") or "",
                                "gender": x_ct.get("gender") or x_bi.get("gender") or "",
                                "appearance": x_ct.get("appearance") or {},
                                "basic_info": x_bi,
                                "relationship_score": x_ct.get("relationship_score", 0),
                                "track": x_ct.get("track", "platonic"),
                                "status_effects": ["Present"],
                                "stage_role": "room_bystander",
                                "attention_ring": "ring_3_bystander",
                            })
                    if active_stage_nid in folklore_candidate_nodes or in_spirit_now:
                        if persist_db:
                            villagers_here = hydrate_village_cast_for_node(
                                sess_id,
                                active_stage_nid,
                                current_minute=curr_min_fk,
                                turn_number=eff_turn_num,
                            )
                        else:
                            villagers_here = get_scheduled_villagers_for_node(
                                sess_id,
                                active_stage_nid,
                                current_minute=curr_min_fk,
                                session=session,
                                persist_db=False,
                            )
                            if villagers_here:
                                pending_folklore_ops["hydrate_node"] = {
                                    "node_id": active_stage_nid,
                                    "current_minute": curr_min_fk,
                                }
                        if villagers_here and persist_db:
                            cached_stage_contacts = None
                        fk_added = 0
                        for v_ct in villagers_here:
                            if fk_added >= 3 or len(stage_npcs) >= 5:
                                break
                            v_nm = _get_npc_name(v_ct)
                            if not v_nm or v_nm.strip().lower() in seen_stage_names:
                                continue
                            v_bi = v_ct.get("basic_info") if isinstance(v_ct.get("basic_info"), dict) else {}
                            _add_stage_npc({
                                "npc_id": v_ct.get("npc_id"),
                                "name": v_nm,
                                "role": v_ct.get("role") or v_bi.get("role") or "Folklore Resident",
                                "race": v_ct.get("race") or v_bi.get("race") or "",
                                "gender": v_ct.get("gender") or v_bi.get("gender") or "",
                                "appearance": v_ct.get("appearance") or {},
                                "basic_info": v_bi,
                                "relationship_score": v_ct.get("relationship_score", 0),
                                "track": v_ct.get("track", "platonic"),
                                "status_effects": ["Present"],
                                "stage_role": "room_bystander",
                                "attention_ring": "ring_2_attentive_peer" if (v_bi.get("is_sovereign") or v_bi.get("is_royal_heir")) else "ring_3_bystander",
                            })
                            fk_added += 1

                        has_ghoul_wanderer = any(
                            "ghoul" in str(v.get("folklore_village") or v.get("race") or "").lower()
                            for v in (villagers_here or [])
                        )
                        if villagers_here and (has_ghoul_wanderer or (540 <= (curr_min_fk % 1440) <= 1020)) and not in_spirit_now and active_stage_nid not in (
                            set(VEILED_INNER_ROOM_IDS["kitsune"]) | set(VEILED_INNER_ROOM_IDS["bunian"]) | set(VEILED_INNER_ROOM_IDS["ghoul"])
                        ):
                            chk_fk = lead_act_dict.get("check")
                            chk_fk_tier = str(
                                (chk_fk.get("tier") if isinstance(chk_fk, dict) else getattr(chk_fk, "tier", ""))
                                if chk_fk is not None else ""
                            ).lower()
                            chk_fk_req = int(
                                lead_act_dict.get("requirement")
                                or (
                                    (chk_fk.get("dc") if isinstance(chk_fk, dict) else getattr(chk_fk, "dc", 0))
                                    if chk_fk is not None else 0
                                )
                                or 0
                            )
                            fk_target_mentioned = bool(
                                any(
                                    kw in act_text_combined
                                    for kw in (
                                        "glamour", "disguise", "illusion", "tell", "suzu", "cempaka", "serunai",
                                        "signet", "catacomb", "myrrh", "canine", "fang", "ghoul",
                                        "ear", "tail", "shadow", "wanderer", "stranger", "traveller", "traveler",
                                        "spirit", "fox", "bunian",
                                    )
                                )
                                or any(
                                    tok in act_text_combined
                                    for v in villagers_here
                                    for tok in (_get_npc_name(v) or "").lower().split()
                                    if len(tok) >= 3
                                )
                            )
                            fk_per_ok = bool(
                                str(lead_act_dict.get("stat") or "").upper() == "PER"
                                and chk_fk_tier in ("critical_success", "crit_success", "success", "partial_success")
                                and (fk_target_mentioned or chk_fk_req >= 13)
                                and not (0 < chk_fk_req < 13 and not fk_target_mentioned)
                            )
                            fk_favor_ok = any(
                                fw in act_text_combined
                                for fw in ("help ", "assist ", "offer ", "share tea", "guide ", "return ", "favor")
                            ) and fk_target_mentioned
                            if fk_per_ok or fk_favor_ok:
                                lead_uid = int(
                                    (party[0][0].get("user_id") if (party and party[0] and isinstance(party[0][0], dict)) else 0)
                                    or session.get("host_user_id")
                                    or 0
                                )
                                glam_res = resolve_glamour_wanderer_interaction(
                                    sess_id,
                                    active_stage_nid,
                                    current_minute=curr_min_fk,
                                    per_passed=fk_per_ok,
                                    favor_completed=fk_favor_ok,
                                    user_id=lead_uid,
                                    persist_db=persist_db,
                                    turn_number=eff_turn_num,
                                )
                                if glam_res.get("token_granted"):
                                    if persist_db:
                                        cached_stage_contacts = None
                                    else:
                                        pending_folklore_ops["glamour_grant"] = {
                                            "node_id": active_stage_nid,
                                            "current_minute": curr_min_fk,
                                            "per_passed": fk_per_ok,
                                            "favor_completed": fk_favor_ok,
                                            "user_id": lead_uid,
                                        }
                                    stage_directives.append(
                                        f"[STAGE DIRECTION — FOLKLORE GLAMOUR GIFT]: Impressed by your courtesy and insight, "
                                        f"{(glam_res.get('villager') or {}).get('name', 'the disguised spirit')} smiles knowingly and presses "
                                        f"a sacred {glam_res['token_name']} into your hand as a token of safe passage."
                                    )
        except Exception as _fk_stage_err:
            log.debug("Folklore stage hook skipped: %s", _fk_stage_err)

    # Hydrate stage_npcs with known contact data before Ring 1/2/3 classification and micro-blocking
    known_contacts = _get_stage_contacts()

    contacts_by_low = {
        str(c.get("name") or "").strip().lower(): c
        for c in (known_contacts or [])
        if isinstance(c, dict) and c.get("name")
    }

    from catalogs import namegen
    contact_peer_names = list(contacts_by_low.keys())
    contact_tokens_map = {
        k: namegen.get_unique_person_tokens(k, peer_names=contact_peer_names)
        for k in contact_peer_names
    }
    for npc in stage_npcs:
        nm = _get_npc_name(npc)
        if not nm:
            continue
        nm_low = nm.strip().lower()
        c_match = contacts_by_low.get(nm_low)
        if not c_match:
            npc_toks = namegen.get_unique_person_tokens(nm, peer_names=stage_npcs) - {nm_low}
            if npc_toks:
                matches = [c for k, c in contacts_by_low.items() if npc_toks & contact_tokens_map.get(k, set())]
                if len(matches) == 1:
                    c_match = matches[0]
        if c_match:
            for fld in (
                "relationship_score", "track", "relations", "unlocked_traits",
                "preferences", "basic_info", "club", "emotional_tone",
                "open_thread", "traits", "demeanor"
            ):
                if npc.get(fld) is None and c_match.get(fld) is not None:
                    npc[fld] = c_match[fld]
            if not npc.get("role") and isinstance(c_match.get("basic_info"), dict) and c_match["basic_info"].get("role"):
                npc["role"] = c_match["basic_info"]["role"]

    # Ensure stage_role and attention_ring tag on all stage_npcs
    partner_set = {p.strip().lower() for p in new_partners}
    _waiting_out_role = _get_waiting_outside_names_low()
    companion_set = {
        _get_npc_name(c).strip().lower()
        for c in (list(session.get("party_npcs") or []) + list(session.get("temporary_companions") or []))
        if _get_npc_name(c) and _get_npc_name(c).strip().lower() not in _waiting_out_role
    }
    for npc in stage_npcs:
        nm = _get_npc_name(npc).strip().lower()
        if nm in partner_set:
            npc["stage_role"] = "active_partner"
            npc["attention_ring"] = "ring_1_primary"
        else:
            s_role = "party_companion" if nm in companion_set else npc.get("stage_role", "room_bystander")
            npc["stage_role"] = s_role
            if s_role == "party_companion":
                npc["attention_ring"] = "ring_2_attentive_peer"
            else:
                track = str(npc.get("track", "platonic")).lower()
                score = npc.get("relationship_score", 0)
                rom_info = npc.get("relations", {}).get("romance", {}) if isinstance(npc.get("relations"), dict) else {}
                has_romantic = (track == "romantic") or (score >= 50) or bool(rom_info.get("crush_on_player"))
                has_rivalry = bool(npc.get("relations", {}).get("rival") or npc.get("relations", {}).get("is_rival")) if isinstance(npc.get("relations"), dict) else False
                is_quest = bool(npc.get("is_quest_target") or npc.get("role") in ("Rendezvous Partner", "Quest Target"))
                traits_l = [str(t).lower() for t in (npc.get("traits") or npc.get("unlocked_traits") or [])]
                dem_l = str(npc.get("demeanor") or "").lower()
                has_attentive_trait = any(k in dem_l or any(k in t for t in traits_l) for k in ("bold", "shameless", "nosy", "curious", "flirtatious", "extrovert", "jealous", "protective"))

                if has_romantic or has_rivalry or is_quest or has_attentive_trait:
                    npc["attention_ring"] = "ring_2_attentive_peer"
                else:
                    npc["attention_ring"] = "ring_3_bystander"

    # Synchronize micro-blocking and in-scene composure momentum with session["scene_stage_state"]

    curr_min = int(480 if session.get("current_minute") is None else session.get("current_minute"))
    time_block = session.get("time_slot") or get_time_block_key(curr_min)
    scene_stage_state = session.setdefault("scene_stage_state", {})
    curr_turn_val = _resolve_active_turn_1based(session)
    saved_pending_inv = [
        dict(x) for x in (scene_stage_state.get("pending_acoustic_investigators") or ())
        if isinstance(x, dict)
    ]
    saved_ac_warn_turn = scene_stage_state.get("acoustic_warning_turn")
    saved_sc_civilians = [
        dict(x) for x in (scene_stage_state.get("acoustic_scattered_civilians") or ())
        if isinstance(x, dict)
    ]
    saved_sight_warn_turn = scene_stage_state.get("sightline_warning_turn")
    saved_sight_warn_meta = (
        dict(scene_stage_state["sightline_warning_meta"])
        if isinstance(scene_stage_state.get("sightline_warning_meta"), dict)
        else None
    )

    blocking_node_id = (
        effective_node_id
        or session.get("current_node_id")
        or (db.resolve_node_id_from_location(sess_id, effective_location) if sess_id else None)
    )
    from mechanics.world.locations.seeds import (
        classify_node_prop as _classify_node_prop_sm,
        get_detailed_node_props as _get_detailed_props_sm,
        get_room_contextual_props as _get_ctx_props_sm,
        slugify_location as _slugify_prop_sm,
    )
    room_detailed_props: list[dict[str, Any]] = []
    if sess_id and blocking_node_id:
        try:
            _gv_blk = _get_gv()
            room_detailed_props = _get_detailed_props_sm(
                int(sess_id),
                str(blocking_node_id),
                scenario_key=scen_key,
                props_ctx=_gv_blk.props_ctx if _gv_blk is not None else None,
            )
        except Exception:
            room_detailed_props = []
    if not room_detailed_props:
        room_detailed_props = [
            {**_classify_node_prop_sm(p_lbl), "slug": _slugify_prop_sm(p_lbl)}
            for p_lbl in _get_ctx_props_sm(effective_location)
        ]
    room_prop_slugs = {str(rp.get("slug") or "") for rp in room_detailed_props if rp.get("slug")}

    if is_movement:
        traveling_names = {_get_npc_name(c).strip().lower() for c in traveling_companions if _get_npc_name(c)}
        pruned_state = {}
        for k_nm, v_state in scene_stage_state.items():
            if k_nm in RESERVED_STAGE_STATE_KEYS:
                continue
            if k_nm in traveling_names:
                if isinstance(v_state, dict) and "micro_blocking" in v_state:
                    v_state["micro_blocking"]["proximity"] = "side_by_side"
                    if v_state["micro_blocking"].get("anchor_prop_slug") not in room_prop_slugs:
                        v_state["micro_blocking"]["anchor_prop_slug"] = ""
                        v_state["micro_blocking"]["anchor_prop_name"] = ""
                pruned_state[k_nm] = v_state
        session["scene_stage_state"] = pruned_state
        scene_stage_state = pruned_state
    else:
        if saved_ac_warn_turn is not None and curr_turn_val > int(saved_ac_warn_turn):
            scene_stage_state.pop("acoustic_warning_turn", None)
            scene_stage_state.pop("acoustic_scattered_civilians", None)
        elif saved_sc_civilians:
            scene_stage_state["acoustic_scattered_civilians"] = saved_sc_civilians
        lead_cov_now = bool((player_anchors.get(lead_act_key) or {}).get("cover_active"))
        if saved_sight_warn_turn is not None and (
            curr_turn_val > int(saved_sight_warn_turn) + 1 or lead_cov_now
        ):
            scene_stage_state.pop("sightline_warning_turn", None)
            scene_stage_state.pop("sightline_warning_meta", None)
        elif saved_sight_warn_meta is not None:
            scene_stage_state["sightline_warning_meta"] = saved_sight_warn_meta

    scene_stage_state["player_anchors"] = player_anchors
    scene_stage_state["active_threshold_barrier"] = active_barrier

    if saved_pending_inv:
        scene_stage_state["pending_acoustic_investigators"] = saved_pending_inv
        try:
            from mechanics.world.locations.propagation import resolve_pending_acoustic_arrivals
            arr_res = resolve_pending_acoustic_arrivals(
                session,
                effective_node_id=str(blocking_node_id or effective_node_id or ""),
                stage_npcs=stage_npcs,
                scene_stage_state=scene_stage_state,
                lead_act_key=lead_act_key,
                graph_view=_get_gv(),
                curr_turn=curr_turn_val,
            )
            for arr_npc in (arr_res.get("arrived_npcs") or []):
                _add_stage_npc(arr_npc)
            for arr_dir in (arr_res.get("directives") or []):
                if arr_dir and arr_dir not in stage_directives:
                    stage_directives.append(arr_dir)
        except Exception as _arr_err:
            log.debug("resolve_pending_acoustic_arrivals skipped: %s", _arr_err)

    if blocking_node_id and actions and not blocked_invalid_exit:
        try:
            from mechanics.world.locations.propagation import evaluate_one_hop_acoustic_propagation
            ac_res = evaluate_one_hop_acoustic_propagation(
                session,
                actions,
                effective_node_id=str(blocking_node_id),
                stage_npcs=stage_npcs,
                scene_stage_state=scene_stage_state,
                graph_view=_get_gv(),
                curr_turn=curr_turn_val,
                current_day=int(session.get("current_day", 1) or 1),
                current_minute=curr_min,
                scen_key=scen_key,
            )
            for ac_dir in (ac_res.get("directives") or []):
                if ac_dir and ac_dir not in stage_directives:
                    stage_directives.append(ac_dir)
        except Exception as _ac_err:
            log.debug("evaluate_one_hop_acoustic_propagation skipped: %s", _ac_err)

    if is_movement and sess_id and persist_db:
        try:
            db.update_session(sess_id, extra={"scene_stage_state": scene_stage_state})
        except Exception:
            pass

    occupied_prop_slugs: set[str] = {
        str((v_st.get("micro_blocking") or {}).get("anchor_prop_slug") or "")
        for k_st, v_st in scene_stage_state.items()
        if k_st not in RESERVED_STAGE_STATE_KEYS
        and isinstance(v_st, dict)
        and isinstance(v_st.get("micro_blocking"), dict)
        and (v_st["micro_blocking"].get("anchor_prop_slug") in room_prop_slugs)
    } - {""}

    lead_anchor_rec = player_anchors.get(lead_act_key) or {}
    lead_anchor_slug = str(lead_anchor_rec.get("anchor_prop_slug") or "").strip()
    lead_anchor_name = str(lead_anchor_rec.get("focal_point") or focal_point or "").strip()

    for npc in stage_npcs:
        nm = _get_npc_name(npc)
        if not nm:
            continue
        nm_low = nm.strip().lower()
        s_role = npc.get("stage_role", "room_bystander")

        if nm_low not in scene_stage_state or not isinstance(scene_stage_state.get(nm_low), dict):
            initial_blocking = derive_initial_micro_blocking(
                npc,
                current_location=effective_location,
                time_slot=time_block,
                stage_role=s_role,
                node_props=room_detailed_props,
                node_id=str(blocking_node_id or ""),
                occupied_slugs=occupied_prop_slugs,
            )
            if initial_blocking.get("anchor_prop_slug"):
                occupied_prop_slugs.add(initial_blocking["anchor_prop_slug"])
            scene_stage_state[nm_low] = {
                "micro_blocking": initial_blocking,
                "composure_state": "composed",
                "composure_ttl": 0,
            }
        else:
            st = scene_stage_state[nm_low]
            mb = st.setdefault("micro_blocking", {})
            if not mb.get("anchor_prop_slug") and room_detailed_props:
                reanchored = derive_initial_micro_blocking(
                    npc,
                    current_location=effective_location,
                    time_slot=time_block,
                    stage_role=s_role,
                    node_props=room_detailed_props,
                    node_id=str(blocking_node_id or ""),
                    occupied_slugs=occupied_prop_slugs,
                )
                mb["anchor_prop_slug"] = reanchored.get("anchor_prop_slug", "")
                mb["anchor_prop_name"] = reanchored.get("anchor_prop_name", "")
                if not mb.get("spot_and_posture") or is_movement:
                    mb["spot_and_posture"] = reanchored.get("spot_and_posture", mb.get("spot_and_posture", ""))
                if mb["anchor_prop_slug"]:
                    occupied_prop_slugs.add(mb["anchor_prop_slug"])
            if npc.get("stage_role") == "active_partner":
                if mb.get("proximity") == "across_room":
                    mb["proximity"] = "conversational_distance"
                if mb.get("prop_focus") == "absorbed":
                    mb["prop_focus"] = "paused_attentive"

        st_entry = scene_stage_state[nm_low]
        mb_entry = st_entry.get("micro_blocking") if isinstance(st_entry, dict) else None
        if isinstance(mb_entry, dict) and not lead_action_stealth_or_retreat and str(npc.get("disposition") or "").lower() != "hostile":
            if lead_anchor_shifted and (lead_anchor_slug or lead_anchor_name) and s_role in ("party_companion", "active_partner"):
                mb_entry["anchor_prop_slug"] = lead_anchor_slug
                mb_entry["anchor_prop_name"] = lead_anchor_name
                mb_entry["proximity"] = "side_by_side" if s_role == "party_companion" else "conversational_distance"
                if mb_entry.get("prop_focus") == "absorbed":
                    mb_entry["prop_focus"] = "paused_attentive"
            elif lead_anchor_slug and mb_entry.get("anchor_prop_slug") == lead_anchor_slug:
                if mb_entry.get("proximity") == "across_room":
                    mb_entry["proximity"] = "side_by_side" if s_role == "party_companion" else "conversational_distance"
                if mb_entry.get("prop_focus") == "absorbed":
                    mb_entry["prop_focus"] = "paused_attentive"

        npc["micro_blocking"] = dict(scene_stage_state[nm_low].get("micro_blocking") or {})
        npc["composure_state"] = scene_stage_state[nm_low].get("composure_state", "composed")

    # 5. Pre-Turn Canonical Role Spawning (ActionCommand.spawns_npc_role + fallback role-noun detection)
    _CANONICAL_ROLE_KEYWORDS = (
        "guard", "watchman", "sentry", "soldier", "knight", "patrol",
        "bartender", "barkeep", "innkeeper", "barista", "waiter", "waitress", "server", "maid", "butler",
        "merchant", "shopkeeper", "vendor", "trader", "clerk", "cashier", "receptionist",
        "blacksmith", "armorer", "alchemist", "apothecary",
        "healer", "nurse", "doctor", "librarian", "archivist", "scholar",
        "teacher", "professor", "instructor", "student", "classmate", "upperclassman", "senpai",
        "janitor", "caretaker", "priest", "monk", "nun", "guildmaster", "captain", "officer", "detective",
        "rep", "representative", "club rep", "member", "director", "lead", "president", "aide", "editor",
        "monitor", "runner", "painter", "council", "organizer", "host", "usher", "actor", "actress",
    )
    resolved_node_id = (
        effective_node_id if (is_movement and effective_node_id)
        else (effective_node_id or session.get("current_node_id") or (db.resolve_node_id_from_location(sess_id, effective_location) if sess_id else None))
    )

    # 5. Pre-Turn Canonical Role Spawning & Crowd Overflow Promotion (max 1 per turn)
    from game_engine.turn.generation import _SPAWN_ROLE_RE
    from mechanics.characters.rosters.population_seeder import hydrate_roster_npc_on_scene
    _CROWD_APPROACH_RE = re.compile(
        r"\b(passerby|bystander|pedestrian|shopper|commuter|stranger|someone\s+in\s+the\s+crowd|random\s+citizen|local)\b",
        re.IGNORECASE,
    )
    role_slot_fills_done = 0
    for a in (actions or []):
        if role_slot_fills_done >= 1:
            break
        lbl_str_c = str(a.get("label", "") if isinstance(a, dict) else a).strip()
        overflow_cands = crowd_state.get("overflow_candidates") if isinstance(crowd_state, dict) else None
        if overflow_cands and _CROWD_APPROACH_RE.search(lbl_str_c):
            promoted_cand = dict(overflow_cands.pop(0))
            p_nm = str(promoted_cand.get("name") or "").strip()
            if p_nm and p_nm.lower() not in seen_stage_names:
                patch = hydrate_roster_npc_on_scene(promoted_cand, scen_key)
                if isinstance(patch, dict):
                    promoted_cand["appearance"] = dict(patch["appearance"])
                    promoted_cand["traits"] = list(patch["traits"])
                    b_upd = dict(promoted_cand.get("basic_info") or {})
                    b_upd.update(patch["basic_info_updates"])
                    promoted_cand["basic_info"] = b_upd
                    if persist_db and sess_id:
                        db.hydrate_world_roster_visuals(int(sess_id), [patch])
                    else:
                        pending_roster_ops.setdefault("visual_hydrations", []).append(patch)
                promoted_cand["presence_tier"] = 5
                promoted_cand["presence_reason"] = "crowd_overflow_promotion"
                promoted_cand["stage_role"] = "active_partner"
                _add_stage_npc(promoted_cand)
                if p_nm not in new_partners:
                    new_partners.append(p_nm)
                crowd_state["overflow_count"] = max(0, int(crowd_state.get("overflow_count") or 0) - 1)
                role_slot_fills_done += 1
                stage_directives.append(
                    f"[STAGE DIRECTION — CROWD OVERFLOW PROMOTION]: The bystander approached by the player is "
                    f"{p_nm} ({promoted_cand.get('role') or 'Local'}). Use their canonical name '{p_nm}' instead of inventing a new NPC."
                )
                break
        role_req = str(a.get("spawns_npc_role") or "").strip() if isinstance(a, dict) else ""
        if not role_req:
            lbl_str = str(a.get("label", "") if isinstance(a, dict) else a).strip()
            m_role = _SPAWN_ROLE_RE.search(lbl_str)
            if m_role:
                cand_r = m_role.group(1).strip()
                if any(rk in cand_r.lower() for rk in _CANONICAL_ROLE_KEYWORDS):
                    role_req = cand_r
        if role_req:
            already_has_role = any(
                role_req.lower() in str(n.get("role", "")).lower()
                or role_req.lower() in _get_npc_name(n).lower()
                for n in stage_npcs
            )
            if not already_has_role:
                sp_npc = _spawn_canonical_role_npc_pre_turn(
                    session,
                    role_req,
                    effective_location,
                    persist_db=persist_db,
                    facility_node_id=resolved_node_id if _session_has_world_nodes(sess_id) else None,
                    staged_ops=pending_roster_ops,
                )
                if isinstance(sp_npc, dict) and sp_npc.get("name"):
                    role_slot_fills_done += 1
                    _add_stage_npc(sp_npc)
                    if sp_npc["name"] not in new_partners:
                        new_partners.append(sp_npc["name"])
                    spawned_role_npcs.append(sp_npc)
                    stage_directives.append(
                        f"[STAGE DIRECTION — CANONICAL ROLE ENCOUNTER]: The {sp_npc['role']} approached by the player is {sp_npc['name']}. "
                        f"Use their exact canonical name '{sp_npc['name']}' in narrative."
                    )

    # 6. Deterministic Scene Tension Timer & Escalation Spawning
    from game_engine.npcs.dialogue_tracking import evaluate_and_tick_scene_tension_timer
    tension_res = evaluate_and_tick_scene_tension_timer(
        session, actions=actions, is_movement=is_movement, access_gated=bool(access_gate_info.get("gated"))
    )
    if tension_res.get("spawned_patrol_npc"):
        _add_stage_npc(tension_res["spawned_patrol_npc"])
        p_nm = tension_res["spawned_patrol_npc"].get("name")
        if p_nm and p_nm not in new_partners:
            new_partners.append(p_nm)
    if tension_res.get("spawned_hostile_enemy"):
        curr_hostiles = session.setdefault("nearby_enemies", [])
        if not any(_get_npc_name(m).lower() == tension_res["spawned_hostile_enemy"].get("name", "").lower() for m in curr_hostiles if isinstance(m, dict)):
            curr_hostiles.append(tension_res["spawned_hostile_enemy"])
    if tension_res.get("stage_direction"):
        stage_directives.append(tension_res["stage_direction"])

    # Invariant 4: Stage Isolation for confidential / romantic 1-on-1 dates
    if has_confidential_rendezvous and rendezvous_participant_names:
        from game_engine.npcs.dialogue_tracking import is_npc_invited_in_action
        filtered_stage = []
        isolated_any = False
        for snpc in stage_npcs:
            s_name = (snpc.get("name") or "").strip().lower()
            if s_name in rendezvous_participant_names or is_npc_invited_in_action(s_name, actions):
                filtered_stage.append(snpc)
            elif snpc.get("role") == "Rendezvous Partner":
                filtered_stage.append(snpc)
            else:
                seen_stage_names.discard(s_name)
                isolated_any = True
        stage_npcs = filtered_stage
        if isolated_any:
            stage_directives.append(
                "[STAGE DIRECTION — PRIVATE RENDEZVOUS]: Confidential 1-on-1 meetup. Party companions step aside and wait in the outer antechamber."
            )

    # Tier 6 Ambient Crowd Flavor Directive (unnamed venue crowd or Tier 5 overflow crowd per F2)
    if crowd_flavor and not access_gate_info.get("gated"):
        crowd_dir = (
            f"[AMBIENT CROWD FLAVOR — UNNAMED BACKGROUND ONLY]: {crowd_flavor} "
            "Background figures beyond the named scene cast are unnamed atmosphere only — do NOT invent or name unrepresented individuals."
        )
        if crowd_dir not in stage_directives:
            stage_directives.append(crowd_dir)

    _lead_char_fp = _resolve_anchor_char_name(
        actions[0] if actions else None,
        party=party,
        fallback=str(session.get("character_name") or ""),
    )
    if focal_point:
        focal_point = (
            humanize_focal_point(
                focal_point,
                session_id=int(sess_id or 0),
                node_id=str(resolved_node_id or ""),
                scenario_key=scen_key,
                char_name=_lead_char_fp,
            )
            or None
        )
        session["focal_point"] = focal_point

    ret_stage = {
        "is_movement": is_movement,
        "effective_location": effective_location,
        "effective_node_id": resolved_node_id,
        "departed_node_id": (
            prev_node_id
            if (resolved_node_id and prev_node_id and str(resolved_node_id) != str(prev_node_id))
            else ""
        ),
        "focal_point": focal_point,
        "old_focal_point": old_focal_point,
        "route_traversed_nodes": list(route_traversed_nodes),
        "travel_minutes_elapsed": int(session.get("travel_minutes_elapsed") or 0),
        "player_took_prop_anchor_this_turn": player_took_prop_anchor_this_turn,
        "anchored_actor_keys": sorted(anchored_actor_keys),
        "player_anchors": player_anchors,
        "active_threshold_barrier": active_barrier,
        "scene_stage_state": scene_stage_state,
        "movement_dest_str": movement_dest_str,
        "old_location": raw_curr,
        "traveling_companions": traveling_companions,
        "left_behind_patrons": left_behind_patrons,
        "stage_npcs": stage_npcs,
        "new_partners": new_partners,
        "has_exited_convo": has_exited_convo,
        "target_resident_name": target_resident_name,
        "target_station_sub": target_station_sub,
        "access_gate": access_gate_info,
        "schedule_departed_npcs": schedule_departed_npcs,
        "spawned_role_npcs": spawned_role_npcs,
        "stage_directives": stage_directives,
        "unlocked_edges": unlocked_edges,
        "unlocked_nodes": unlocked_nodes,
        "consumed_key_items": consumed_key_items,
        "blocked_invalid_exit": blocked_invalid_exit,
        "party_cohesion_deferred": party_cohesion_deferred,
        "pending_folklore_ops": pending_folklore_ops,
        "pending_realm_ops": pending_realm_ops,
        "crossed_realm": crossed_realm,
        "waiting_outside_companions": list(session.get("waiting_outside_companions") or []),
        "waiting_outside_companions_dirty": waiting_outside_companions_dirty,
        "pending_roster_ops": pending_roster_ops,
        "doorbell_events": doorbell_events,
        "crowd_flavor": crowd_flavor,
        "crowd_state": crowd_state,
        "epistemic_matrix": epistemic_matrix,
    }
    if isinstance(session, dict):
        session["pre_turn_stage_npcs"] = list(stage_npcs)
        session["crowd_state"] = dict(crowd_state)
    return ret_stage


def apply_llm_actor_pose_micro_updates(
    session: dict,
    actor_poses: dict | None,
    *,
    actions: list | None = None,
    stage_npcs: list | None = None,
    party: list | None = None,
    detailed_props: list[dict] | None = None,
    player_has_structured_anchor: bool = False,
    anchored_actor_keys: Any = None,
    target_node_id: Optional[str] = None,
    location_changed: bool = False,
) -> dict[str, Any]:
    """
    Validates LLM `actor_poses` (`anchor_prop`, `proximity`) against room props and present `stage_npcs`:
    - Player `anchor_prop` applies per actor only when Priority 1 (`target_prop_slug` or prose/step-out anchor) did not already lock that actor.
    - Origin-room props echoed during travel are rejected rather than teleported into the destination room.
    - Plausible unlisted micro-spots become ephemeral `focal_point`s (humanized cleanly without mutating `props`).
    - Present NPCs receive validated `anchor_prop_slug`/`anchor_prop_name` and `proximity` updates via unique personal token matching.
    - Absent NPCs are strictly rejected to preserve cast isolation.
    """
    summary: dict[str, Any] = {
        "player_focal_updated": False,
        "npc_anchor_updated": [],
        "npc_proximity_updated": set(),
        "rejected_absent_npcs": [],
    }
    if not isinstance(session, dict) or not isinstance(actor_poses, dict) or not actor_poses:
        return summary

    from game_engine.npcs.cast_planner import resolve_present_pose_actor
    from mechanics.world.locations.seeds import (
        classify_node_prop,
        get_detailed_node_props,
        get_room_contextual_props,
        resolve_actor_anchor_prop,
        slugify_location,
    )

    scene_stage_state = session.setdefault("scene_stage_state", {})
    player_anchors = scene_stage_state.setdefault("player_anchors", {})
    sess_id = int(session.get("id") or 0)
    scen_key = str(session.get("scenario") or "high_school_drama").strip()
    curr_nid = str(target_node_id or session.get("current_node_id") or "").strip()
    if not curr_nid and sess_id and session.get("current_location"):
        try:
            curr_nid = str(db.resolve_node_id_from_location(sess_id, session["current_location"]) or "").strip()
        except Exception:
            curr_nid = ""
    prev_nid_travel = str(session.get("previous_node_id") or "").strip()
    origin_props_cache: Optional[list[dict]] = None

    def _is_origin_room_prop_leak(raw_val: str) -> bool:
        nonlocal origin_props_cache
        if not (location_changed and prev_nid_travel and prev_nid_travel != curr_nid and raw_val):
            return False
        if origin_props_cache is None:
            try:
                origin_props_cache = get_detailed_node_props(sess_id, prev_nid_travel, scenario_key=scen_key) or []
            except Exception:
                origin_props_cache = []
        if not origin_props_cache:
            return False
        orig_chk = resolve_actor_anchor_prop(
            raw_val,
            origin_props_cache,
            session_id=sess_id,
            node_id=prev_nid_travel,
            scenario_key=scen_key,
        )
        return bool(orig_chk.get("anchor_prop_slug") and not orig_chk.get("is_ephemeral"))

    if detailed_props is None:
        if curr_nid:
            detailed_props = get_detailed_node_props(sess_id, curr_nid, scenario_key=scen_key)
        elif session.get("current_location"):
            detailed_props = [
                {**classify_node_prop(lbl), "slug": slugify_location(lbl)}
                for lbl in get_room_contextual_props(str(session["current_location"]))
                if lbl
            ]
        else:
            detailed_props = []

    def _resolve_safe_anchor(raw_anchor_val: str, *, char_name: str = "") -> Optional[tuple[str, str, dict]]:
        anchor_info = resolve_actor_anchor_prop(
            raw_anchor_val,
            detailed_props,
            session_id=sess_id,
            node_id=curr_nid,
            scenario_key=scen_key,
            char_name=char_name,
        )
        is_eph = bool(anchor_info.get("is_ephemeral"))
        if is_eph and _is_origin_room_prop_leak(raw_anchor_val):
            return None
        raw_fp_label = str(
            (anchor_info.get("anchor_prop_name") if is_eph else (anchor_info.get("matched_prop_name") or anchor_info.get("anchor_prop_name")))
            or raw_anchor_val
        )[:100]
        fp_label = (
            humanize_focal_point(
                raw_fp_label,
                detailed_props=detailed_props,
                session_id=sess_id,
                node_id=curr_nid,
                scenario_key=scen_key,
                char_name=char_name,
            )
            or raw_fp_label
        )[:100]
        anc_slug = "" if is_eph else str(anchor_info.get("anchor_prop_slug") or "")
        return fp_label, anc_slug, dict(anchor_info.get("prop_info") or {})

    # Identify player names, co-op user IDs, and per-player actions without leaking across co-op teammates
    action_by_char_low: dict[str, dict] = {}
    action_by_uid: dict[str, dict] = {}
    for act_it in (actions or []):
        if not isinstance(act_it, dict):
            continue
        cn = str(act_it.get("character_name") or (act_it.get("char") or {}).get("name") or "").strip().lower()
        if cn:
            action_by_char_low[cn] = act_it
        a_uid = act_it.get("user_id") if act_it.get("user_id") is not None else (act_it.get("char") or {}).get("user_id")
        if a_uid is not None:
            action_by_uid[str(a_uid)] = act_it

    is_multi_party = len(party or []) > 1 or len(action_by_uid) > 1 or len(action_by_char_low) > 1
    single_default_act = actions[0] if (actions and len(party or []) <= 1 and len(actions) == 1 and isinstance(actions[0], dict)) else None
    player_name_meta: dict[str, tuple[Optional[dict], Optional[Any], str]] = {}
    if not is_multi_party:
        _solo_uid = session.get("user_id") or session.get("host_user_id")
        _solo_cname = str(session.get("character_name") or "")
        player_name_meta["player"] = (single_default_act, _solo_uid, _solo_cname)
        player_name_meta["you"] = (single_default_act, _solo_uid, _solo_cname)
    elif len(actions or []) == 1 and isinstance(actions[0], dict):
        _act0 = actions[0]
        _act0_uid = _act0.get("user_id") if _act0.get("user_id") is not None else (_act0.get("char") or {}).get("user_id")
        _act0_cname = _resolve_anchor_char_name(_act0, party=party, fallback=str(session.get("character_name") or ""))
        if _act0_uid is not None or _act0_cname:
            player_name_meta["player"] = (_act0, _act0_uid, _act0_cname)
            player_name_meta["you"] = (_act0, _act0_uid, _act0_cname)
    if session.get("character_name"):
        sc_nm = str(session["character_name"]).strip()
        sc_low = sc_nm.lower()
        sc_uid = session.get("user_id") or session.get("host_user_id")
        player_name_meta[sc_low] = (
            action_by_char_low.get(sc_low) or (action_by_uid.get(str(sc_uid)) if sc_uid is not None else None) or single_default_act,
            sc_uid,
            sc_nm,
        )
    for entry in (party or []):
        p_char = entry[0] if isinstance(entry, (tuple, list)) and entry else entry
        if isinstance(p_char, dict) and p_char.get("name"):
            p_nm = str(p_char["name"]).strip()
            p_low = p_nm.lower()
            p_uid = p_char.get("user_id")
            matched_act = action_by_char_low.get(p_low) or (action_by_uid.get(str(p_uid)) if p_uid is not None else None) or single_default_act
            player_name_meta[p_low] = (matched_act, p_uid, p_nm)
    for cn_low, cn_act in action_by_char_low.items():
        if cn_low not in player_name_meta:
            cn_uid = cn_act.get("user_id") if cn_act.get("user_id") is not None else (cn_act.get("char") or {}).get("user_id")
            cn_disp = str(cn_act.get("character_name") or (cn_act.get("char") or {}).get("name") or "").strip()
            player_name_meta[cn_low] = (cn_act, cn_uid, cn_disp)

    explicit_anchored_keys = {str(k) for k in (anchored_actor_keys or ()) if k}
    lead_key = resolve_player_actor_key(actions[0] if actions else None, session=session, party=party)

    # Strict present-NPC lookup from `stage_npcs`
    auth_npcs = stage_npcs if stage_npcs is not None else (session.get("pre_turn_stage_npcs") or session.get("current_npcs") or [])
    party_names_set = set(player_name_meta.keys()) | {"player", "you"}

    stealth_st = session.get("stealth_state") if isinstance(session.get("stealth_state"), dict) else {}
    stealth_mode_active = str(stealth_st.get("stance") or "").lower() == "stealth" or str(stealth_st.get("player_stance") or "").lower() == "stealth"
    valid_prox_set = {"across_room", "conversational_distance", "side_by_side", "personal_space"}

    for raw_actor, raw_pose in actor_poses.items():
        actor_clean = str(raw_actor or "").strip()
        if not actor_clean:
            continue
        pose = raw_pose.model_dump() if hasattr(raw_pose, "model_dump") else (raw_pose if isinstance(raw_pose, dict) else {})
        if not isinstance(pose, dict):
            continue
        raw_anchor = str(pose.get("anchor_prop") or "").strip()
        raw_prox = str(pose.get("proximity") or "").strip().lower().replace("-", "_").replace(" ", "_")
        valid_prox = raw_prox if raw_prox in valid_prox_set else ""
        actor_low = actor_clean.lower()
        if actor_low in ("player", "you") and actor_low not in player_name_meta:
            continue

        # Player actor handling (Priority 2: yield per actor to Priority 1 / pre-turn structured or step-out anchor)
        if actor_low in player_name_meta:
            if not raw_anchor:
                continue
            act_ref, actor_uid, party_cname = player_name_meta[actor_low]
            if act_ref is None and actor_uid is not None:
                act_ref = action_by_uid.get(str(actor_uid))
            key_act_obj = (
                act_ref
                if (isinstance(act_ref, dict) and (actor_uid is not None or isinstance(act_ref.get("char"), dict)))
                else (
                    {"user_id": actor_uid, "char": {"name": party_cname or actor_clean}}
                    if (actor_uid is not None or party_cname or actor_clean)
                    else None
                )
            )
            act_key = resolve_player_actor_key(
                key_act_obj,
                user_id=actor_uid,
                session=session,
                party=party,
            )
            actor_has_struct_anchor = bool(
                (act_key in explicit_anchored_keys)
                or (isinstance(act_ref, dict) and str(act_ref.get("target_prop_slug") or "").strip())
                or (player_has_structured_anchor and not explicit_anchored_keys and (not is_multi_party or act_key == lead_key))
            )
            if actor_has_struct_anchor:
                continue
            _pose_cname = _resolve_anchor_char_name(act_ref, party=party, fallback=party_cname or actor_clean)
            resolved_p = _resolve_safe_anchor(raw_anchor, char_name=_pose_cname)
            if resolved_p is None:
                continue
            fp_label, anc_slug, prop_info = resolved_p
            can_cover = bool(prop_info.get("is_hiding_spot") or int(prop_info.get("cover_bonus") or 0) >= 2)
            act_wants_cov = bool(
                isinstance(act_ref, dict)
                and (
                    act_ref.get("is_stealth")
                    or act_ref.get("stance") == "stealth"
                    or act_ref.get("sub_intent") == "hide"
                    or act_ref.get("prop_action") == "hide"
                )
            )
            cover_active = bool((stealth_mode_active or act_wants_cov) and can_cover)
            _pa_pose = {
                "focal_point": fp_label,
                "anchor_prop_slug": anc_slug,
                "cover_active": cover_active,
            }
            if _pose_cname:
                _pa_pose["char_name"] = _pose_cname
            player_anchors[act_key] = _pa_pose
            if act_key == lead_key or (not is_multi_party and len(player_anchors) == 1):
                session["focal_point"] = fp_label
                session["_llm_pose_focal_point"] = fp_label
            summary["player_focal_updated"] = True
            continue

        # Present NPC validation (strictly reject absent NPCs)
        matched_npc_disp = resolve_present_pose_actor(actor_clean, auth_npcs, party_names=party_names_set)
        if not matched_npc_disp:
            summary["rejected_absent_npcs"].append(actor_clean)
            continue
        matched_npc_key = matched_npc_disp.strip().lower()

        npc_state = scene_stage_state.setdefault(
            matched_npc_key,
            {"micro_blocking": {"proximity": "conversational_distance", "prop_focus": "relaxed"}},
        )
        if not isinstance(npc_state, dict):
            continue
        mb = npc_state.setdefault("micro_blocking", {})
        if raw_anchor:
            resolved_n = _resolve_safe_anchor(raw_anchor, char_name=matched_npc_disp)
            if resolved_n is not None:
                fp_label, anc_slug, _ = resolved_n
                mb["anchor_prop_slug"] = anc_slug
                mb["anchor_prop_name"] = fp_label
                summary["npc_anchor_updated"].append(matched_npc_key)
        if valid_prox:
            mb["proximity"] = valid_prox
            summary["npc_proximity_updated"].add(matched_npc_key)

    return summary


def update_stage_blocking_and_composure_post_turn(
    session: dict,
    actions: list,
    narrative: str,
    rel_deltas: dict = None,
    *,
    actor_poses: dict | None = None,
    stage_npcs: list | None = None,
    party: list | None = None,
    detailed_props: list[dict] | None = None,
    player_has_structured_anchor: bool = False,
    anchored_actor_keys: Any = None,
    target_node_id: Optional[str] = None,
    location_changed: bool = False,
) -> dict:
    """
    Deterministically evolves everyday micro-blocking (proximity, prop focus)
    and in-scene composure momentum (composed, flustered, warm_softened, prickly_defensive, intrigued)
    based on Priority 2 validated `actor_poses`, turn actions, relationship score deltas, and narrative.
    """
    if not isinstance(session, dict):
        return {}

    scene_stage_state = session.setdefault("scene_stage_state", {})
    pose_summary = apply_llm_actor_pose_micro_updates(
        session,
        actor_poses,
        actions=actions,
        stage_npcs=stage_npcs,
        party=party,
        detailed_props=detailed_props,
        player_has_structured_anchor=player_has_structured_anchor,
        anchored_actor_keys=anchored_actor_keys,
        target_node_id=target_node_id,
        location_changed=location_changed,
    )
    llm_prox_updated = set(pose_summary.get("npc_proximity_updated") or ())
    if not scene_stage_state:
        return scene_stage_state

    act_text = " ".join(str(a.get("label", "") if isinstance(a, dict) else a).lower() for a in (actions or []))
    nar_low = str(narrative or "").lower()
    combined_text = f"{act_text} {nar_low}"
    rel_deltas = rel_deltas or {}

    # Proximity cue keywords
    touch_kws = ("touch", "caress", "hold hand", "kiss", "embrace", "pull close", "wrap arms", "cuddle", "stroke", "undress")
    approach_kws = ("approach", "step closer", "walk over", "sit next", "sit beside", "close distance", "lean in", "join at the table", "take a seat", "sit with")
    retreat_kws = ("step back", "back away", "retreat", "leave distance", "walk away", "excuse yourself and leave", "pull away")

    # Composure cue keywords
    flirt_kws = ("flirt", "tease", "wink", "compliment appearance", "whisper warmly", "lean close", "boldly suggest")
    insult_kws = ("insult", "threaten", "demand", "mock", "caught in a lie", "lie", "deceive", "scoff")
    warm_kws = ("thank", "praise", "comfort", "reassure", "help", "gift", "agree", "encourage")
    probe_kws = ("investigate", "interrogate", "pry", "question motives", "press for truth", "curious about")
    suspicious_kws = ("snoop", "sneak", "stealth", "lockpick", "pick lock", "eavesdrop", "rummage", "search desk", "pocket", "caught snooping")
    suspicious_nar_cues = ("suspicious", "narrows their eyes", "narrowed their eyes", "what are you doing", "hiding something", "caught you", "caught in the act")

    any_check_failed = any(
        (a.get("check") and hasattr(a["check"], "succeeded") and not a["check"].succeeded)
        or a.get("success") is False
        for a in (actions or [])
        if isinstance(a, dict)
    )

    from catalogs import namegen
    for npc_name_k, state in scene_stage_state.items():
        if npc_name_k in RESERVED_STAGE_STATE_KEYS or not isinstance(state, dict):
            continue

        mb = state.setdefault("micro_blocking", {})
        cur_prox = mb.get("proximity", "conversational_distance")
        npc_name_norm = npc_name_k.replace("_", " ").strip()
        npc_first = (npc_name_norm.split() or [""])[0]
        npc_given = namegen.extract_first_and_last_name(npc_name_norm)[0].lower().strip()
        npc_tokens = {t for t in (npc_first, npc_given) if len(t) >= 3 and t not in namegen.NAME_PARTICLES_AND_HONORIFICS}

        def _name_in(text: str) -> bool:
            return npc_name_k in text or npc_name_norm in text or any(f" {tok}" in f" {text}" for tok in npc_tokens)

        # 1. Proximity Evolution (Priority 3 fallback only if Priority 2 actor_poses did not set proximity)
        if npc_name_k not in llm_prox_updated:
            is_touch = (
                any(kw in combined_text and _name_in(combined_text) for kw in touch_kws)
                or (_name_in(act_text) and any(kw in act_text for kw in touch_kws))
                or (_name_in(combined_text) and "hold" in combined_text and "hand" in combined_text)
                or (_name_in(combined_text) and "take" in combined_text and "hand" in combined_text)
            )
            if is_touch:
                mb["proximity"] = "personal_space"
                mb["prop_focus"] = "set_aside"
            elif any(kw in combined_text and _name_in(combined_text) for kw in approach_kws) or (_name_in(act_text) and any(kw in act_text for kw in approach_kws)):
                if cur_prox == "across_room":
                    mb["proximity"] = "conversational_distance"
                elif cur_prox == "conversational_distance":
                    mb["proximity"] = "side_by_side"
                if mb.get("prop_focus") == "absorbed":
                    mb["prop_focus"] = "paused_attentive"
            elif any(kw in combined_text and _name_in(combined_text) for kw in retreat_kws) or (_name_in(act_text) and any(kw in act_text for kw in retreat_kws)):
                mb["proximity"] = "across_room"
                mb["prop_focus"] = "absorbed"

        # 2. Composure Momentum Evolution
        cur_comp = state.get("composure_state", "composed")
        cur_ttl = state.get("composure_ttl", 0)

        r_delta = (
            rel_deltas.get(npc_name_k)
            or rel_deltas.get(npc_name_norm)
            or rel_deltas.get(npc_first)
            or 0
        )
        has_new_trigger = False

        if r_delta >= 3 or (_name_in(act_text) and any(kw in act_text for kw in warm_kws)):
            state["composure_state"] = "warm_softened"
            state["composure_ttl"] = 2
            has_new_trigger = True
        elif (_name_in(act_text) and any(kw in act_text for kw in suspicious_kws) and any_check_failed) or (any(kw in combined_text for kw in suspicious_nar_cues) and _name_in(combined_text)):
            state["composure_state"] = "suspicious"
            state["composure_ttl"] = 2
            has_new_trigger = True
        elif r_delta <= -2 or (_name_in(act_text) and any(kw in act_text for kw in insult_kws)):
            state["composure_state"] = "prickly_defensive"
            state["composure_ttl"] = 3
            has_new_trigger = True
        elif _name_in(act_text) and any(kw in act_text for kw in flirt_kws):
            state["composure_state"] = "flustered"
            state["composure_ttl"] = 3
            has_new_trigger = True
        elif _name_in(act_text) and any(kw in act_text for kw in probe_kws):
            state["composure_state"] = "intrigued"
            state["composure_ttl"] = 2
            has_new_trigger = True

        if not has_new_trigger and cur_ttl > 0:
            new_ttl = cur_ttl - 1
            state["composure_ttl"] = new_ttl
            if new_ttl <= 0:
                state["composure_state"] = "composed"

    if session.get("id"):
        try:
            db.update_session(session["id"], extra={"scene_stage_state": scene_stage_state})
        except Exception:
            pass

    return scene_stage_state


def format_ring2_attentive_peer_cues(stage_npcs: list, active_partners: list = None) -> str:
    """
    Generates a compact prompt directive for Ring 2 peers (attentive in-room peers)
    allowing physical side-reactions or a brief 1-line reactive quip without hijacking the conversation.
    """
    if not stage_npcs:
        return ""

    ring2_peers = [
        n for n in stage_npcs
        if isinstance(n, dict) and n.get("attention_ring") == "ring_2_attentive_peer"
    ]
    if not ring2_peers:
        return ""

    partner_names = ", ".join(active_partners) if active_partners else "the player"
    peer_descriptions = []
    for p in ring2_peers:
        p_name = _get_npc_name(p)
        if not p_name:
            continue
        reason = "attentive companion" if p.get("stage_role") == "party_companion" else "observing from nearby"
        if str(p.get("track", "")).lower() == "romantic" or p.get("relationship_score", 0) >= 50:
            reason = "romantic interest / observant"
        elif p.get("role") in ("Rendezvous Partner", "Quest Target"):
            reason = "relevant to active plans"
        peer_descriptions.append(f"{p_name} ({reason})")

    peers_str = ", ".join(peer_descriptions)
    return (
        f"[RING 2: ATTENTIVE IN-ROOM PEERS ({peers_str})]:\n"
        f"- These characters are present in the room and closely observing the interaction with {partner_names}.\n"
        f"- PHYSICAL & AMBIENT SIDE-REACTIONS: When conversation topics touch their interests, loyalties, or relationships, they may react naturally with subtle body language (e.g. pausing, glancing over, smirking, a brief blush, or shifting posture).\n"
        f"- REACTIVE 1-LINER HOOK: An attentive peer may drop at most a brief 1-line reaction or quip, but MUST NEVER hijack the primary dialogue from {partner_names}.\n"
        f"- `next_choices` may include 1 optional choice to acknowledge or address an attentive peer if they react.\n\n"
    )


def resolve_post_turn_stage_delta(
    session: dict,
    raw_npcs_present: list,
    narrative: str,
    actions: list = None,
    location_changed: bool = False,
    new_loc: str = "",
    contacts: list = None,
    scenario_key: str = "",
    excluded_names: set = None,
    skip_prose_departures: bool = False,
    staged_names: set | list | None = None,
) -> list:
    """
    Resolves the post-turn physical stage roster by applying stateful deltas:
    1. Uses session["pre_turn_stage_npcs"] as the baseline roster when not location_changed.
       If pre_turn_stage_npcs is absent or empty, falls back to raw_npcs_present.
    2. Removes NPCs in excluded_names (e.g. departed, left behind, or remote).
    3. Validates any newly reported NPC in raw_npcs_present not in baseline:
       - Rejects mentions only in absence/memory (is_mentioned_only_in_absence_or_memory)
       - Rejects stationary role-locked NPCs belonging to another room (is_character_mobile == False)
       - Accepts genuine walk-ins or explicitly approached/summoned characters.
    """
    actions = actions or []
    scenario_key = scenario_key or (session.get("scenario", "fantasy") if session else "fantasy")

    from catalogs import namegen

    # Baseline selection
    # 1. Baseline determination
    pre_turn = session.get("pre_turn_stage_npcs") if session else None
    if not location_changed:
        if pre_turn and isinstance(pre_turn, list) and len(pre_turn) > 0:
            baseline = [dict(n) if isinstance(n, dict) else {"name": str(n)} for n in pre_turn]
        else:
            baseline = [dict(n) if isinstance(n, dict) else {"name": str(n)} for n in (raw_npcs_present or [])]
    else:
        # Location changed: arrival NPCs must pass absence, closed-world schedule/rendezvous/party, and mobility filters.
        baseline = []

    all_stage_peer_names = [
        _get_npc_name(x) for x in list(baseline) + list(raw_npcs_present or []) if _get_npc_name(x)
    ]

    # Extract warded companions waiting outside a restrict_companions realm so LLM hallucinations never leak them inside
    _wait_out_low: set[str] = set()
    if isinstance(session, dict):
        _raw_wait_delta = (
            session.get("waiting_outside_companions")
            if "waiting_outside_companions" in session
            else (session.get("extra") or {}).get("waiting_outside_companions")
        )
        for _w_item in (_raw_wait_delta or ()):
            if isinstance(_w_item, dict):
                _w_nm = _get_npc_name(_w_item).strip().lower()
                if _w_nm:
                    _wait_out_low.add(_w_nm)
                if _w_item.get("npc_id"):
                    _wait_out_low.add(str(_w_item["npc_id"]).strip().lower())
            elif isinstance(_w_item, str) and _w_item.strip():
                _wait_out_low.add(_w_item.strip().lower())

    # Normalize excluded names (e.g. left behind, remote, departed, or warded outside realm)
    clean_excluded = set()
    for ex in (excluded_names or set()):
        if ex:
            ex_s = str(ex).strip().lower()
            if ex_s:
                clean_excluded.add(ex_s)
                if " " in ex_s:
                    clean_excluded |= namegen.get_unique_person_tokens(ex_s, peer_names=all_stage_peer_names)
    for _w_ex in _wait_out_low:
        clean_excluded.add(_w_ex)
        if " " in _w_ex:
            clean_excluded |= namegen.get_unique_person_tokens(_w_ex, peer_names=all_stage_peer_names)

    # Collect nearby enemies to prevent hostile enemies from being staged as social bystanders
    enemy_names = set()
    if session and session.get("nearby_enemies"):
        for e in session["nearby_enemies"]:
            en = (_get_npc_name(e) if isinstance(e, dict) else (e if isinstance(e, str) else "")).strip().lower()
            if en:
                enemy_names.add(en)
                enemy_names |= namegen.get_unique_person_tokens(en, peer_names=all_stage_peer_names)

    # Collect player character names to prevent players being treated as staged NPCs
    player_names = set()
    if session and session.get("turn_order"):
        for uid in session["turn_order"]:
            try:
                with db.get_conn() as conn:
                    c_rows = conn.execute("SELECT name FROM characters WHERE user_id = ?", (uid,)).fetchall()
                    for cr in c_rows:
                        if cr["name"]:
                            pn = str(cr["name"]).strip().lower()
                            player_names.add(pn)
                            p_given = namegen.get_given_name(cr["name"]).strip().lower()
                            if len(p_given) >= 3 and p_given not in namegen.NAME_PARTICLES_AND_HONORIFICS:
                                player_names.add(p_given)
            except Exception:
                pass

    from game_engine.npcs.presence import is_mentioned_only_in_absence_or_memory
    from mechanics.world.venues.mobility import (
        is_character_mobile,
    )

    # 2. Structured Departures (dismisses_npc action tag; cast_events departures applied by CastPlanner)
    from game_engine.text.matching import matches_keyword_boundary
    departed_names = set()
    raw_present_low = {_get_npc_name(rn).strip().lower() for rn in (raw_npcs_present or []) if _get_npc_name(rn)}
    for a_dep in (actions or []):
        if isinstance(a_dep, dict):
            raw_d_val = a_dep.get("dismisses_npc")
            d_nm = ""
            if isinstance(raw_d_val, str) and raw_d_val.strip() and raw_d_val.strip().lower() not in ("true", "false", "0", "1"):
                d_nm = raw_d_val.strip().lower()
            elif raw_d_val and a_dep.get("target_npc"):
                d_nm = str(a_dep["target_npc"]).strip().lower()
            else:
                a_lbl_low = str(a_dep.get("label") or "").strip().lower()
                if a_lbl_low and any(kw in a_lbl_low for kw in ("goodbye", "farewell", "head home", "go home", "dismiss", "send away")):
                    for b_n in baseline:
                        b_nm = _get_npc_name(b_n).strip().lower()
                        b_toks = namegen.get_unique_person_tokens(b_nm, peer_names=baseline)
                        if b_nm and b_nm not in raw_present_low and any(
                            matches_keyword_boundary(a_lbl_low, tok) for tok in b_toks if len(tok) >= 2
                        ):
                            d_nm = b_nm
                            break
            if d_nm:
                departed_names.add(d_nm)
                departed_names |= namegen.get_unique_person_tokens(d_nm, peer_names=all_stage_peer_names)

    # Retain non-departed baseline NPCs
    retained_stage = []
    retained_names_lower = set()
    retained_token_owner: dict[str, dict] = {}
    for n in baseline:
        n_name = _get_npc_name(n)
        if not n_name:
            continue
        n_low = n_name.strip().lower()
        if n_low in player_names:
            continue
        n_toks = namegen.get_unique_person_tokens(n_name, peer_names=all_stage_peer_names)
        if n_low in departed_names or bool(n_toks & departed_names):
            continue
        if n_low in enemy_names or bool(n_toks & enemy_names):
            continue
        if n_low in clean_excluded or bool(n_toks & clean_excluded):
            continue
        retained_stage.append(n)
        retained_names_lower.add(n_low)
        for tok in n_toks:
            retained_names_lower.add(tok)
            retained_token_owner.setdefault(tok, n)

    # 3. Inspect newcomers in raw_npcs_present
    if contacts is None and session and session.get("id"):
        try:
            contacts = safe_get_contacts(session["id"], ensure_scene=False)
        except Exception:
            contacts = []
    contacts = contacts or []
    contacts_map = {str(c.get("name", "")).strip().lower(): c for c in contacts if isinstance(c, dict) and c.get("name")}
    world_roster_rows = []
    closed_world_active = False
    if session and session.get("id"):
        try:
            world_roster_rows = db.get_world_roster(session["id"], include_legacy_rosters=False) or []
            closed_world_active = bool(world_roster_rows or _session_has_world_nodes(session["id"]))
        except Exception:
            world_roster_rows = []
            closed_world_active = False
    world_roster_map = {
        str(r.get("name", "")).strip().lower(): r
        for r in world_roster_rows
        if isinstance(r, dict) and r.get("name")
    }
    party_names_lower: set[str] = set()
    pre_move_names_lower: set[str] = set()
    if session:
        for _grp in (session.get("party_npcs") or [], session.get("party") or [], session.get("temporary_companions") or []):
            for _item in _grp:
                _obj = _item[0] if isinstance(_item, (tuple, list)) and _item else _item
                _p_nm = _obj.get("name") if isinstance(_obj, dict) else (_obj if isinstance(_obj, str) else "")
                if _p_nm and str(_p_nm).strip():
                    party_names_lower.add(str(_p_nm).strip().lower())
        for _pm in list(session.get("current_npcs") or []) + list(session.get("pre_turn_stage_npcs") or []):
            _pm_nm = _get_npc_name(_pm).strip().lower()
            if _pm_nm:
                pre_move_names_lower.add(_pm_nm)
    if _wait_out_low:
        party_names_lower -= _wait_out_low
        pre_move_names_lower -= _wait_out_low
    appt_names_lower: set[str] = set()
    if closed_world_active and session and session.get("id"):
        try:
            from mechanics.system.commitments_engine import get_active_rendezvous_at_node
            s_day = int(session.get("current_day", 1) or 1)
            s_min = int(session.get("current_minute", 480) if session.get("current_minute") is not None else 480)
            for loc_p in [new_loc, session.get("current_node_id")]:
                if not loc_p:
                    continue
                for r in (get_active_rendezvous_at_node(session["id"], str(loc_p), current_day=s_day, current_minute=s_min) or []):
                    for p in (r.get("participants") or []):
                        if isinstance(p, dict) and p.get("name"):
                            appt_names_lower.add(str(p["name"]).strip().lower())
                    for k in ("npc_name", "target_npc", "target_entity"):
                        if r.get(k):
                            appt_names_lower.add(str(r[k]).strip().lower())
        except Exception:
            pass
    staged_names_low: set[str] = {str(s).strip().lower() for s in (staged_names or ()) if str(s).strip()}

    for cand in (raw_npcs_present or []):
        cand_name = _get_npc_name(cand)
        if not cand_name:
            continue
        c_low = cand_name.strip().lower()
        if c_low in player_names:
            continue
        c_toks = namegen.get_unique_person_tokens(cand_name, peer_names=all_stage_peer_names)
        if c_low in enemy_names or bool(c_toks & enemy_names):
            continue
        if c_low in clean_excluded or bool(c_toks & clean_excluded):
            continue

        # If already retained in stage, merge attributes if cand has extra info
        matched_retained_toks = ({c_low} | c_toks) & retained_names_lower
        if matched_retained_toks:
            existing = retained_token_owner.get(c_low)
            if existing is None:
                for m_tok in matched_retained_toks:
                    if m_tok in retained_token_owner:
                        existing = retained_token_owner[m_tok]
                        break
            if existing and isinstance(existing, dict) and isinstance(cand, dict):
                for k, v in cand.items():
                    if v not in (None, "", [], {}) and existing.get(k) in (None, "", [], {}):
                        existing[k] = v
            continue

        # If departed this turn, do not re-add
        if c_low in departed_names or bool(c_toks & departed_names):
            continue

        # Check absence/memory
        if narrative and is_mentioned_only_in_absence_or_memory(cand_name, narrative):
            continue

        # Check mobility & role locks
        matched_contact = contacts_map.get(c_low) or world_roster_map.get(c_low)
        if not matched_contact and c_toks:
            all_known_map = {**world_roster_map, **contacts_map}
            contact_keys_list = list(all_known_map.keys())
            c_matches = [
                c for k, c in all_known_map.items()
                if c_toks & namegen.get_unique_person_tokens(k, peer_names=contact_keys_list, min_len=2)
            ]
            if len(c_matches) == 1:
                matched_contact = c_matches[0]

        if closed_world_active:
            first_tok = c_low.split()[0] if c_low.split() else ""
            is_allowed_closed = (
                (c_low in party_names_lower)
                or (c_low in appt_names_lower)
                or (c_low in staged_names_low)
                or (len(first_tok) >= 3 and first_tok in staged_names_low)
                or bool(c_toks & staged_names_low)
            )
            if not is_allowed_closed and actions and session and (matched_contact is not None or c_low in pre_move_names_lower):
                try:
                    from mechanics.world.venues.mobility import has_narrative_continuity_bridge
                    if has_narrative_continuity_bridge(cand_name, session=session, actions=actions, new_loc=new_loc):
                        is_allowed_closed = True
                except Exception:
                    pass
            schedule_probe = matched_contact
            if schedule_probe is None and isinstance(cand, dict) and (
                cand.get("workplace_node_id")
                or cand.get("home_node_id")
                or cand.get("hangout_node_id")
                or cand.get("roaming_route")
            ):
                schedule_probe = cand
            if not is_allowed_closed and schedule_probe is not None:
                try:
                    from mechanics.world import resolve_anchor_schedule_nodes, is_npc_on_active_shift
                    eff_day = int(session.get("current_day", 1) or 1)
                    eff_min = int(session.get("current_minute", 480) if session.get("current_minute") is not None else 480)
                    _dest_nid = db.resolve_node_id_from_location(session["id"], new_loc) if new_loc else ""
                    curr_nid = str((_dest_nid if location_changed else "") or session.get("current_node_id") or _dest_nid or "")
                    curr_blk = get_time_block_key(eff_min)
                    on_s, w_nid = is_npc_on_active_shift(schedule_probe, eff_min, current_day=eff_day, scen_key=scenario_key, session_id=session["id"])
                    a_map = resolve_anchor_schedule_nodes(schedule_probe, current_day=eff_day, scen_key=scenario_key, session_id=session["id"], current_minute=eff_min)
                    s_nid = str((a_map or {}).get(curr_blk) or "").strip()
                    for cnid in (w_nid if on_s else "", s_nid):
                        if cnid and curr_nid and (cnid == curr_nid or db.is_descendant_of(session["id"], curr_nid, cnid) or db.is_descendant_of(session["id"], cnid, curr_nid)):
                            is_allowed_closed = True
                            break
                except Exception:
                    is_allowed_closed = False
            if not is_allowed_closed:
                continue

        if matched_contact:
            if not is_character_mobile(cand_name, matched_contact, scen_key=scenario_key):
                c_loc = matched_contact.get("location") or (matched_contact.get("basic_info") or {}).get("location") or ""
                if c_loc and new_loc and c_loc.lower().strip() != new_loc.lower().strip():
                    continue

        eff_ts = (session.get("time_slot") or get_time_block_key(int(session.get("current_minute", 480) or 480))) if session else "morning"
        cand_dict = dict(cand) if isinstance(cand, dict) else {"name": cand_name}
        cand_dict["name"] = cand_name
        merged_cand = dict(matched_contact) if matched_contact else dict(cand_dict)
        for k, v in cand_dict.items():
            merged_cand[k] = v
        if "micro_blocking" not in cand_dict:
            cand_dict["micro_blocking"] = derive_initial_micro_blocking(
                npc=merged_cand,
                current_location=new_loc or (session.get("current_location", "") if session else ""),
                time_slot=eff_ts,
                stage_role=cand_dict.get("stage_role", "room_bystander"),
            )
        retained_stage.append(cand_dict)
        retained_names_lower.add(c_low)
        for tok in c_toks:
            retained_names_lower.add(tok)
            retained_token_owner.setdefault(tok, cand_dict)

    # 4. Ensure all retained NPCs have micro_blocking and pre-turn wardrobe preview initialized
    _pre_w_day = int(session.get("current_day", 1) or 1) if session else 1
    _pre_w_min = int(session.get("current_minute", 480) if session and session.get("current_minute") is not None else 480)
    _pre_w_loc = new_loc or (session.get("current_location", "") if session else "")
    _pre_w_nid = str(session.get("current_node_id") or "") if session else ""
    for n in retained_stage:
        if not isinstance(n, dict):
            continue
        n_name = _get_npc_name(n)
        n_low = n_name.lower().strip()
        matched_contact = contacts_map.get(n_low)
        merged_n = dict(matched_contact) if matched_contact else dict(n)
        for k, v in n.items():
            merged_n[k] = v
        if "micro_blocking" not in n:
            eff_ts = (session.get("time_slot") or get_time_block_key(int(session.get("current_minute", 480) or 480))) if session else "morning"
            n["micro_blocking"] = derive_initial_micro_blocking(
                npc=merged_n,
                current_location=_pre_w_loc,
                time_slot=eff_ts,
                stage_role=n.get("stage_role", "room_bystander"),
            )
        if "_resolved_wardrobe" not in n:
            try:
                from mechanics.characters.wardrobe.resolver import resolve_actor_wardrobe_state

                n["_resolved_wardrobe"] = resolve_actor_wardrobe_state(
                    merged_n,
                    session=session,
                    scen_key=scenario_key,
                    location_str=_pre_w_loc,
                    node_id=_pre_w_nid,
                    current_day=_pre_w_day,
                    current_minute=_pre_w_min,
                    is_colocated_with_player=True,
                    viewer_relationship=matched_contact,
                )
            except Exception:
                pass

    # Update session pre_turn_stage_npcs so subsequent operations/turns have fresh state
    if session is not None and isinstance(session, dict):
        session["pre_turn_stage_npcs"] = retained_stage

    return retained_stage

