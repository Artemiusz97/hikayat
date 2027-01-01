"""Shared stage-manager helpers, pre-turn staging context, and presence savepoint wrappers.

Belongs here: `_PreTurnStageContext`, spatial anchor resolution, facility seeding helpers,
staged roster merge helpers, and savepoint-guarded presence queries.
Does not belong here: full destination routing (`destination_resolver.py`), role spawning (`role_spawning.py`),
or post-turn delta reconciliation (`post_turn.py`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Tuple

import db
from game_engine.core import _get_npc_name
from game_engine.prompts.turn_context import resolve_target_turn
from mechanics.social.relationships.relationships_engine import safe_get_contacts
from mechanics.world.locations import humanize_focal_point


@dataclass
class _PreTurnStageContext:
    """Explicit mutable staging context threaded across pre-turn stage management sub-phases."""

    session: dict
    actions: list
    party: Any
    ctx: Any
    persist_db: bool
    sess_id: Any
    scen_key: str
    raw_curr: str
    old_primary: str
    parsed_z: str
    prev_node_id: str
    old_focal_point: Optional[str]
    lead_act_key: str
    is_movement: bool = False
    movement_dest_str: str = ""
    effective_location: str = ""
    effective_node_id: Optional[str] = None
    focal_point: Optional[str] = None
    route_traversed_nodes: list[str] = field(default_factory=list)
    player_anchors: dict[str, dict[str, Any]] = field(default_factory=dict)
    active_barrier: Optional[dict[str, Any]] = None
    lead_anchor_shifted: bool = False
    lead_action_stealth_or_retreat: bool = False
    player_took_prop_anchor_this_turn: bool = False
    anchored_actor_keys: set[str] = field(default_factory=set)
    stage_directives: list[str] = field(default_factory=list)
    schedule_departed_npcs: list[str] = field(default_factory=list)
    access_gate_info: dict = field(default_factory=lambda: {"gated": False})
    pending_folklore_ops: dict = field(default_factory=dict)
    pending_realm_ops: dict = field(default_factory=dict)
    pending_roster_ops: dict = field(default_factory=dict)
    crossed_realm: bool = False
    dest_r_rules: dict[str, Any] = field(default_factory=dict)
    waiting_outside_companions_dirty: bool = False
    relocation_extra_updates: dict[str, Any] = field(default_factory=dict)
    doorbell_events: list[dict] = field(default_factory=list)
    crowd_flavor: str = ""
    crowd_state: dict = field(default_factory=dict)
    epistemic_matrix: dict = field(default_factory=dict)
    cached_stage_contacts: Optional[list] = None
    cached_stage_roster: Optional[list] = None
    spawned_role_npcs: list[dict] = field(default_factory=list)
    traveling_companions: list[dict] = field(default_factory=list)
    left_behind_patrons: list[dict] = field(default_factory=list)
    target_resident_name: Optional[str] = None
    target_station_sub: Optional[str] = None
    facility_residents: list[dict] = field(default_factory=list)
    has_confidential_rendezvous: bool = False
    rendezvous_participant_names: set[str] = field(default_factory=set)
    unlocked_edges: list = field(default_factory=list)
    unlocked_nodes: list = field(default_factory=list)
    consumed_key_items: list = field(default_factory=list)
    blocked_invalid_exit: bool = False
    party_cohesion_deferred: bool = False
    new_partners: list[str] = field(default_factory=list)
    has_exited_convo: bool = False
    stage_npcs: list[dict] = field(default_factory=list)
    seen_stage_names: set[str] = field(default_factory=set)
    scene_stage_state: dict = field(default_factory=dict)
    resolved_node_id: Optional[str] = None

    def get_gv(self) -> Any:
        if self.ctx is not None and self.sess_id and hasattr(self.ctx, "spatial_graph"):
            gv = self.ctx.spatial_graph
            return gv if getattr(gv, "nodes_by_id", None) is not None else None
        return None

    def invalidate_gv(self) -> None:
        if self.ctx is not None and hasattr(self.ctx, "invalidate"):
            self.ctx.invalidate("spatial_graph")

    def get_stage_contacts(self) -> list:
        if self.cached_stage_contacts is None:
            if self.ctx and hasattr(self.ctx, "contacts") and self.ctx.contacts:
                self.cached_stage_contacts = self.ctx.contacts
            elif self.sess_id and hasattr(db, "get_contacts"):
                try:
                    self.cached_stage_contacts = safe_get_contacts(self.sess_id, ensure_scene=False, resolve_relations=False)
                except Exception:
                    self.cached_stage_contacts = []
            else:
                self.cached_stage_contacts = []
        return self.cached_stage_contacts

    def get_stage_roster(self) -> list:
        if self.cached_stage_roster is None:
            combined: list[dict] = []
            seen_keys: set[str] = set()
            if self.sess_id and hasattr(db, "get_world_roster"):
                try:
                    for wr in (db.get_world_roster(self.sess_id, include_legacy_rosters=False) or []):
                        if isinstance(wr, dict) and wr.get("name"):
                            k = str(wr["name"]).strip().lower()
                            if k not in seen_keys:
                                seen_keys.add(k)
                                combined.append(wr)
                except Exception:
                    pass
            if self.sess_id and hasattr(db, "get_school_roster"):
                try:
                    for sr in (db.get_school_roster(self.sess_id) or []):
                        if isinstance(sr, dict) and sr.get("name"):
                            k = str(sr["name"]).strip().lower()
                            if k not in seen_keys:
                                seen_keys.add(k)
                                combined.append(sr)
                except Exception:
                    pass
            self.cached_stage_roster = combined
        return self.cached_stage_roster

    _LIVE_STAGE_REFRESH_KEYS = (
        "activity_key",
        "activity_tag",
        "activity_label",
        "activity_verb",
        "secondary_tag",
        "activity_mode",
        "focus_dc_mod",
        "sdxl_pose_tags",
        "join_activity_seed",
        "telltale_spotted",
        "activity_is_telltale",
        "telltale_revealed",
        "visible_tell_text",
        "availability_state",
        "availability_reason",
        "interruptible",
        "joinable_activity",
        "micro_blocking",
        "attention_ring",
        "presence_tier",
        "stage_role",
        "rendezvous_state",
        "is_on_active_shift",
        "schedule_override_reason",
    )

    def add_stage_npc(self, npc_dict: dict, *, update_live: bool = True) -> None:
        if not isinstance(npc_dict, dict):
            return
        nm = _get_npc_name(npc_dict)
        if not nm:
            return
        nm_low = nm.strip().lower()
        if nm_low not in self.seen_stage_names:
            self.seen_stage_names.add(nm_low)
            self.stage_npcs.append(dict(npc_dict))
            return
        if not update_live:
            return
        existing = next(
            (n for n in self.stage_npcs if isinstance(n, dict) and _get_npc_name(n).strip().lower() == nm_low),
            None,
        )
        if existing is None:
            return
        has_authoritative_activity = "activity_mode" in npc_dict
        for lk in self._LIVE_STAGE_REFRESH_KEYS:
            if lk not in npc_dict:
                continue
            val = npc_dict[lk]
            if has_authoritative_activity or (val is not None and val != ""):
                existing[lk] = val
        for meta_k in ("race", "species", "gender", "age", "age_group", "role", "appearance", "basic_info", "npc_id"):
            if not existing.get(meta_k) and npc_dict.get(meta_k):
                existing[meta_k] = npc_dict[meta_k]

    def get_waiting_outside_names_low(self) -> set[str]:
        raw_wait = (
            self.session.get("waiting_outside_companions")
            if "waiting_outside_companions" in self.session
            else (self.session.get("extra") or {}).get("waiting_outside_companions")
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

    def build_party_names_set(self) -> set[str]:
        p_set: set[str] = set()
        for grp in (self.party or self.session.get("party") or [], self.session.get("party_npcs") or [], self.session.get("temporary_companions") or []):
            for item in grp:
                obj = item[0] if isinstance(item, (tuple, list)) and item else item
                if isinstance(obj, dict) and obj.get("name"):
                    p_set.add(str(obj["name"]).strip().lower())
                elif isinstance(obj, str) and obj.strip():
                    p_set.add(obj.strip().lower())
        for tc in self.traveling_companions:
            t_nm = _get_npc_name(tc).strip().lower()
            if t_nm:
                p_set.add(t_nm)
        return p_set - self.get_waiting_outside_names_low()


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

    if src.get("zone_pool_seeds"):
        bucket = out.setdefault("zone_pool_seeds", [])
        seen_zp = {str(x.get("zone_node_id") or "") for x in bucket if isinstance(x, dict)}
        for item in src["zone_pool_seeds"]:
            if not isinstance(item, dict):
                continue
            zid = str(item.get("zone_node_id") or "")
            if zid and zid not in seen_zp:
                seen_zp.add(zid)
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

    if isinstance(src.get("patron_dwelling_backfill"), dict) and src["patron_dwelling_backfill"]:
        out["patron_dwelling_backfill"] = dict(src["patron_dwelling_backfill"])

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
