"""Core quest CRUD, waypoint schedule hydration, and structured objective enrichment."""
from __future__ import annotations

import json
import re
import time
from typing import Any, Optional

from ..core import _safe_int_db, get_conn, uow_cache_get, uow_cache_set, uow_fast_copy
from ..dossiers import get_quest_dossier, get_session_quest_dossiers

_TRANSIENT_SUB_OBJ_KEYS = {
    "waypoints",
    "active_waypoint",
    "stage_label",
    "stage_index",
    "total_stages",
    "completed_stages",
    "stages",
}


def is_quest_main_objectives_complete(sub_objectives: list | None) -> bool:
    """Evaluates whether a quest's mandatory Main Objective(s) are satisfied."""
    valid = [so for so in (sub_objectives or []) if isinstance(so, dict)]
    if not valid:
        return False
    if any(
        bool(so.get("is_optional"))
        and str(so.get("role") or "").strip().lower() == "alternative"
        and (bool(so.get("completed")) or str(so.get("status") or "").strip().lower() == "completed")
        for so in valid
    ):
        return True
    main_sos = [so for so in valid if not bool(so.get("is_optional"))]
    if not main_sos:
        return False
    return all(
        bool(so.get("completed"))
        or str(so.get("status") or "").strip().lower() in ("completed", "bypassed")
        for so in main_sos
    )


def compute_quest_main_progress_ratio(sub_objectives: list | None) -> float:
    """Computes 0.0..1.0 Main Objective progress without penalizing skipped Optionals."""
    valid = [so for so in (sub_objectives or []) if isinstance(so, dict)]
    if not valid:
        return 0.0
    if is_quest_main_objectives_complete(valid):
        return 1.0
    main_sos = [so for so in valid if not bool(so.get("is_optional"))]
    if not main_sos:
        return 0.0
    if len(main_sos) == 1:
        m0 = main_sos[0]
        tot = int(m0.get("total_stages") or 0)
        done = int(m0.get("completed_stages") or 0)
        if tot > 0:
            return max(0.0, min(1.0, done / float(tot)))
    done_cnt = sum(
        1
        for so in main_sos
        if bool(so.get("completed"))
        or str(so.get("status") or "").strip().lower() in ("completed", "bypassed")
    )
    return max(0.0, min(1.0, done_cnt / float(len(main_sos))))


_ARROW_RE = re.compile(r"\s*->\s*")
_NPC_KEY_STRIP_RE = re.compile(r"[^a-z0-9]+")


def _normalize_loc_arrow(loc: str) -> str:
    if not loc:
        return ""
    return _ARROW_RE.sub(" ➔ ", str(loc).strip())


def _clean_sub_objectives_for_storage(sub_objectives: list | str | None) -> str:
    if isinstance(sub_objectives, list):
        cleaned = []
        for so in sub_objectives:
            if isinstance(so, dict):
                cleaned.append({k: v for k, v in so.items() if k not in _TRANSIENT_SUB_OBJ_KEYS})
            else:
                cleaned.append(so)
        return json.dumps(cleaned)
    return sub_objectives or "[]"


def _serialize_quest_anomaly_blueprint_col(
    anomaly_blueprint: dict | str | None,
    quest_notes: str | None,
) -> str | None:
    if isinstance(anomaly_blueprint, dict):
        return (
            json.dumps(anomaly_blueprint, separators=(",", ":"), ensure_ascii=True)
            if anomaly_blueprint
            else "{}"
        )
    if isinstance(anomaly_blueprint, str) and anomaly_blueprint.strip():
        return anomaly_blueprint.strip()
    if quest_notes and (
        "anomaly_bp:" in str(quest_notes) or "anomaly_blueprint:" in str(quest_notes)
    ):
        try:
            from mechanics.world.anomalies.anomaly_engine import parse_blueprint_from_notes

            parsed = parse_blueprint_from_notes(str(quest_notes))
            if isinstance(parsed, dict) and parsed:
                return json.dumps(parsed, separators=(",", ":"), ensure_ascii=True)
        except Exception:
            pass
    return None


def upsert_quest(
    session_id: int,
    quest_id: str,
    quest_type: str,
    title: str,
    objective: str,
    progress: str = "",
    current_clues: str = "",
    status: str = "Active",
    reward_xp: int = 100,
    reward_gold: int = 25,
    reward_stat_points: int = 0,
    reward_item: str = "",
    is_story_quest: int = 0,
    clues_required: int = 3,
    quest_notes: str = None,
    sub_objectives: list | str = None,
    blueprint_id: str = None,
    client_npc: str = None,
    client_location: str = None,
    required_item: str = None,
    required_item_count: int = None,
    strikes: int = None,
    max_strikes: int = None,
    deadline_day: int = None,
    deadline_minute: int = None,
    resolution_approach: str = None,
    engine: str = None,
    dossier_stage: str = None,
    anomaly_blueprint: dict | str | None = None,
) -> dict:
    now = time.time()
    is_story_flag = int(
        bool(
            int(is_story_quest or 0) == 1
            or str(quest_type or "").strip().lower() in ("story quest", "main quest")
        )
    )
    if is_story_flag:
        is_story_quest = 1
        deadline_day = None
        deadline_minute = None
    sub_obj_str = _clean_sub_objectives_for_storage(sub_objectives)
    bp_col_str = _serialize_quest_anomaly_blueprint_col(anomaly_blueprint, quest_notes)
    if blueprint_id is None:
        try:
            from mechanics.narrative.quests.blueprints import get_blueprint_for_archetype

            blueprint_id = get_blueprint_for_archetype(quest_type, objective)
        except Exception:
            blueprint_id = ""

    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id, reward_claimed FROM quests WHERE session_id=? AND quest_id=?",
            (session_id, quest_id),
        ).fetchone()
        if existing:
            conn.execute(
                """UPDATE quests SET
                   quest_type=?, title=?, objective=?, progress=?, current_clues=?,
                   status=?, reward_xp=?, reward_gold=?, reward_stat_points=?, reward_item=?,
                   is_story_quest=?, clues_required=?,
                   quest_notes=COALESCE(?, quest_notes),
                   sub_objectives_json=CASE WHEN ? != '[]' THEN ? ELSE sub_objectives_json END,
                   blueprint_id=COALESCE(?, blueprint_id),
                   client_npc=COALESCE(?, client_npc),
                   client_location=COALESCE(?, client_location),
                   required_item=COALESCE(?, required_item),
                   required_item_count=COALESCE(?, required_item_count),
                   strikes=COALESCE(?, strikes),
                   max_strikes=COALESCE(?, max_strikes),
                   deadline_day=CASE WHEN ? = 1 THEN NULL ELSE COALESCE(?, deadline_day) END,
                   deadline_minute=CASE WHEN ? = 1 THEN NULL ELSE COALESCE(?, deadline_minute) END,
                   resolution_approach=COALESCE(?, resolution_approach),
                   engine=COALESCE(?, engine),
                   dossier_stage=COALESCE(?, dossier_stage),
                   anomaly_blueprint_json=COALESCE(?, anomaly_blueprint_json),
                   updated_at=?
                   WHERE id=?""",
                (
                    quest_type or "Main Quest",
                    title,
                    objective,
                    progress or "",
                    current_clues or "",
                    status or "Active",
                    reward_xp,
                    reward_gold,
                    reward_stat_points,
                    reward_item or "",
                    is_story_quest,
                    clues_required,
                    quest_notes,
                    sub_obj_str,
                    sub_obj_str,
                    blueprint_id,
                    client_npc,
                    client_location,
                    required_item,
                    required_item_count,
                    strikes,
                    max_strikes,
                    is_story_flag,
                    deadline_day,
                    is_story_flag,
                    deadline_minute,
                    resolution_approach,
                    engine,
                    dossier_stage,
                    bp_col_str,
                    now,
                    existing["id"],
                ),
            )
        else:
            conn.execute(
                """INSERT INTO quests
                   (session_id, quest_id, quest_type, title, objective, progress, current_clues,
                    status, reward_xp, reward_gold, reward_stat_points, reward_item,
                    is_story_quest, clues_required, reward_claimed, quest_notes,
                    sub_objectives_json, blueprint_id, client_npc, client_location,
                    required_item, required_item_count, strikes, max_strikes,
                    deadline_day, deadline_minute, resolution_approach, engine, dossier_stage,
                    anomaly_blueprint_json, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    session_id,
                    quest_id,
                    quest_type or "Main Quest",
                    title,
                    objective,
                    progress or "",
                    current_clues or "",
                    status or "Active",
                    reward_xp,
                    reward_gold,
                    reward_stat_points,
                    reward_item or "",
                    is_story_quest,
                    clues_required,
                    quest_notes or "",
                    sub_obj_str,
                    blueprint_id or "",
                    client_npc or "",
                    client_location or "",
                    required_item or "",
                    int(required_item_count if required_item_count is not None else 1),
                    int(strikes or 0),
                    int(max_strikes if max_strikes is not None else 2),
                    deadline_day,
                    deadline_minute,
                    resolution_approach or "",
                    engine or "",
                    dossier_stage or "legacy",
                    bp_col_str or "{}",
                    now,
                    now,
                ),
            )

    return get_quest_by_id(session_id, quest_id)


def _preload_waypoint_schedule_ctx(session_id: int) -> dict[str, Any]:
    """Preloads session, schedule, roster, world graph, events, commitments, and primary property once per call."""
    if session_id:
        hit, cached = uow_cache_get(("waypoint_sched_ctx", int(session_id)))
        if hit:
            return uow_fast_copy(cached)
    from ..world.properties import get_primary_property
    from ..social.roster import get_world_roster
    from ..sessions.sessions_repo import get_session_meta, get_session_time
    from ..social import get_contacts
    from ..world.world_repo import get_session_world_nodes
    from ..world.world_events import get_world_events

    sched_sess = get_session_meta(session_id)
    if sched_sess is not None:
        sched_time = (
            int(sched_sess["current_day"]) if sched_sess.get("current_day") is not None else 1,
            int(sched_sess["current_minute"]) if sched_sess.get("current_minute") is not None else 480,
            int(sched_sess["consecutive_days_awake"]) if sched_sess.get("consecutive_days_awake") is not None else 0,
        )
    else:
        sched_time = get_session_time(session_id)
    contacts_list = get_contacts(session_id, resolve_relations=False, ensure_scene=False) or []
    contacts_cache: dict[str, dict] = {}
    for c in contacts_list:
        if not isinstance(c, dict):
            continue
        c_name = str(c.get("name") or "").strip().lower()
        c_nid = str(c.get("npc_id") or "").strip().lower()
        if c_name:
            contacts_cache[c_name] = c
            contacts_cache[_NPC_KEY_STRIP_RE.sub("_", c_name).strip("_")] = c
        if c_nid:
            contacts_cache.setdefault(c_nid, c)
    roster_by_key: dict[str, dict] = {}
    for r in get_world_roster(session_id, include_legacy_rosters=False) or []:
        if not isinstance(r, dict):
            continue
        r_name = str(r.get("name") or "").strip().lower()
        r_nid = str(r.get("npc_id") or "").strip().lower()
        if r_name:
            roster_by_key[r_name] = r
            roster_by_key[_NPC_KEY_STRIP_RE.sub("_", r_name).strip("_")] = r
        if r_nid:
            roster_by_key.setdefault(r_nid, r)
    nodes_by_id = {
        str(n.get("node_id") or ""): n
        for n in (get_session_world_nodes(session_id) or [])
        if isinstance(n, dict) and n.get("node_id")
    }
    active_events = get_world_events(session_id, entity_type="macro_event") or []
    from mechanics.system.commitments_engine import get_active_commitments

    active_commitments = (
        get_active_commitments(session_id, commitment_type="rendezvous", limit=50) or []
    )
    primary_property = get_primary_property(session_id)
    person_ties: list[Any] | None = None
    _pt_key = ("player_active_social_ties", int(session_id))
    _hit_pt, _cached_pt = uow_cache_get(_pt_key)
    if _hit_pt:
        person_ties = uow_fast_copy(_cached_pt)
    else:
        try:
            with get_conn() as c_ties:
                t_rows = c_ties.execute(
                    """SELECT * FROM social_ties
                       WHERE session_id = ? AND status = 'active'
                         AND (LOWER(person_a_key) = 'player' OR LOWER(person_b_key) = 'player'
                              OR LOWER(person_a_key) LIKE 'player:%' OR LOWER(person_b_key) LIKE 'player:%')
                       ORDER BY updated_at DESC""",
                    (session_id,),
                ).fetchall()
            person_ties = [dict(tr) for tr in t_rows]
            uow_cache_set(_pt_key, person_ties, copy_value=True)
        except Exception:
            person_ties = None
    ctx = {
        "session": sched_sess,
        "session_time": sched_time,
        "contacts": contacts_list,
        "contacts_cache": contacts_cache,
        "roster_by_key": roster_by_key,
        "nodes_by_id": nodes_by_id,
        "active_events": active_events,
        "active_commitments": active_commitments,
        "primary_property": primary_property,
        "primary_property_loaded": True,
        "person_ties": person_ties,
    }
    if session_id:
        uow_cache_set(("waypoint_sched_ctx", int(session_id)), ctx, copy_value=True)
    return ctx


def _hydrate_quest_waypoint_for_enrichment(
    session_id: int,
    wr: Any,
    session: Optional[dict] = None,
    session_time: Optional[tuple] = None,
    contacts_cache: Optional[dict] = None,
    resolve_schedule: bool = True,
    preloaded_sched_ctx: Optional[dict] = None,
) -> dict:
    w_dict = dict(wr)
    try:
        appr_raw = w_dict.get("approaches_json") or "[]"
        w_dict["approaches"] = (
            json.loads(appr_raw) if isinstance(appr_raw, str) else (appr_raw or [])
        )
    except Exception:
        w_dict["approaches"] = []
    if w_dict.get("target_location"):
        w_dict["target_location"] = _normalize_loc_arrow(w_dict["target_location"])
    w_dict["static_target_location"] = w_dict.get("target_location", "")
    if resolve_schedule and w_dict.get("follow_npc_schedule") and w_dict.get("target_npc"):
        try:
            from mechanics.world.waypoints.matching import resolve_effective_waypoint_location

            ctx_map = preloaded_sched_ctx if isinstance(preloaded_sched_ctx, dict) else {}
            eff_loc = resolve_effective_waypoint_location(
                session_id,
                w_dict,
                session=ctx_map.get("session", session),
                session_time=ctx_map.get("session_time", session_time),
                contacts_cache=ctx_map.get("contacts_cache", contacts_cache),
                roster_by_key=ctx_map.get("roster_by_key"),
                nodes_by_id=ctx_map.get("nodes_by_id"),
                active_events=ctx_map.get("active_events"),
                primary_property=ctx_map.get("primary_property"),
                primary_property_loaded=bool(ctx_map.get("primary_property_loaded", False)),
                contacts=ctx_map.get("contacts"),
                person_ties=ctx_map.get("person_ties"),
                active_commitments=ctx_map.get("active_commitments"),
            )
            if eff_loc:
                norm_eff = _normalize_loc_arrow(eff_loc)
                w_dict["live_scheduled_location"] = norm_eff
                w_dict["effective_location"] = norm_eff
                w_dict["target_location"] = norm_eff
        except Exception:
            pass
    if not w_dict.get("effective_location"):
        w_dict["effective_location"] = w_dict.get("target_location", "")
    return w_dict


def _enrich_quest_dict(
    row: Any,
    preloaded_wps: Optional[list[Any]] = None,
    preloaded_dossier: Optional[dict] = None,
    dossier_preloaded: bool = False,
    resolve_schedule: bool = True,
    preloaded_sched_ctx: Optional[dict] = None,
) -> dict | None:
    if not row:
        return None
    d = dict(row)
    d["strikes"] = int(d.get("strikes") or 0)
    d["max_strikes"] = int(d.get("max_strikes") or 2)
    d["resolution_approach"] = str(d.get("resolution_approach") or "")
    d["engine"] = str(d.get("engine") or "")
    d["dossier_stage"] = str(d.get("dossier_stage") or "legacy")
    try:
        from mechanics.world.anomalies.anomaly_engine import parse_blueprint_from_notes

        d["anomaly_blueprint"] = parse_blueprint_from_notes(d)
    except Exception:
        d["anomaly_blueprint"] = None
    if d.get("sub_objectives_json"):
        try:
            raw_sos = json.loads(d["sub_objectives_json"])
            d["sub_objectives"] = [
                dict(so) if isinstance(so, dict) else so for so in (raw_sos or [])
            ]
        except Exception:
            d["sub_objectives"] = []
    else:
        d["sub_objectives"] = []

    session_id = d.get("session_id")
    quest_id = d.get("quest_id")
    all_wps: list[dict] = []
    if session_id and quest_id:
        wp_rows = preloaded_wps
        if wp_rows is None:
            try:
                wp_rows = [
                    w
                    for w in _load_raw_session_waypoints(int(session_id))
                    if str(w.get("quest_id") or "") == str(quest_id)
                ]
            except Exception:
                wp_rows = []
        raw_wp_dicts = [dict(wr) for wr in (wp_rows or [])]
        sched_ctx_local = preloaded_sched_ctx if isinstance(preloaded_sched_ctx, dict) else None
        if (
            sched_ctx_local is None
            and resolve_schedule
            and any(w.get("follow_npc_schedule") and w.get("target_npc") for w in raw_wp_dicts)
        ):
            try:
                sched_ctx_local = _preload_waypoint_schedule_ctx(int(session_id))
            except Exception:
                sched_ctx_local = None
        all_wps = [
            _hydrate_quest_waypoint_for_enrichment(
                session_id,
                wr,
                resolve_schedule=resolve_schedule,
                preloaded_sched_ctx=sched_ctx_local,
            )
            for wr in raw_wp_dicts
        ]

        if dossier_preloaded:
            d["dossier"] = preloaded_dossier
        else:
            try:
                d["dossier"] = get_quest_dossier(int(session_id), str(quest_id))
            except Exception:
                d["dossier"] = None
    else:
        d["dossier"] = preloaded_dossier if dossier_preloaded else None

    d["has_structured_objectives"] = False
    d["main_objective"] = None
    d["optional_objectives"] = []

    if d["sub_objectives"]:
        is_structured = any(
            isinstance(so, dict) and ("is_optional" in so or _safe_int_db(so.get("id"), -1) == 0)
            for so in d["sub_objectives"]
        )
        d["has_structured_objectives"] = is_structured

        for idx, so in enumerate(d["sub_objectives"]):
            if not isinstance(so, dict):
                continue
            so_id = so.get("id", idx + 1)
            so_wps = [
                w
                for w in all_wps
                if w.get("sub_obj_id") is not None
                and _safe_int_db(w.get("sub_obj_id"), -1) == _safe_int_db(so_id, -2)
            ]
            if so_wps:
                is_disc = bool(so.get("is_discovered", True))
                so_stat = str(
                    so.get("status") or ("completed" if so.get("completed") else "active")
                ).lower()
                active_wp = next((w for w in so_wps if w.get("status") == "active"), None)
                if (
                    not active_wp
                    and not so.get("completed")
                    and is_disc
                    and so_stat not in ("failed", "bypassed", "locked_out")
                ):
                    active_wp = next((w for w in so_wps if w.get("status") == "locked"), so_wps[0])
                elif not active_wp and so.get("completed"):
                    active_wp = so_wps[-1]
                so["waypoints"] = so_wps
                so["active_waypoint"] = (
                    active_wp
                    if (is_disc and so_stat not in ("failed", "bypassed", "locked_out"))
                    else None
                )
                so["target_location"] = (
                    (active_wp.get("target_location") or "")
                    if active_wp
                    else _normalize_loc_arrow(so.get("target_location") or "")
                )
                so["target_npc"] = (
                    (active_wp.get("target_npc") or "") if active_wp else (so.get("target_npc") or "")
                )
                so["stage_label"] = (active_wp.get("stage_label") or "") if active_wp else ""
                so["stage_index"] = int(active_wp.get("stage_index", 1) or 1) if active_wp else 1
                so["total_stages"] = len(so_wps)
                so["completed_stages"] = sum(
                    1 for w in so_wps if w.get("status") in ("completed", "bypassed")
                )
                so["stages"] = [
                    {
                        "stage_index": int(w.get("stage_index", i + 1) or (i + 1)),
                        "stage_label": w.get("stage_label", ""),
                        "text": w.get("stage_label", ""),
                        "target_location": w.get("target_location", ""),
                        "target_npc": w.get("target_npc", ""),
                        "completion_trigger": w.get("completion_trigger") or "action",
                        "status": w.get("status", "locked"),
                        "completed": w.get("status") in ("completed", "bypassed"),
                    }
                    for i, w in enumerate(so_wps)
                ]
            elif so.get("target_location"):
                so["target_location"] = _normalize_loc_arrow(so["target_location"])

        all_so_done = is_quest_main_objectives_complete(d["sub_objectives"])
        if all_so_done and d.get("status") == "Active":
            d["climax_ready"] = True

        if is_structured:
            d["main_objective"] = next(
                (
                    so
                    for so in d["sub_objectives"]
                    if isinstance(so, dict) and not bool(so.get("is_optional"))
                ),
                None,
            )
            d["optional_objectives"] = [
                so
                for so in d["sub_objectives"]
                if isinstance(so, dict)
                and bool(so.get("is_optional"))
                and bool(so.get("is_discovered", True))
            ]
            if d["main_objective"] and d["main_objective"].get("stages"):
                d["stages"] = d["main_objective"]["stages"]

        eligible_sos = [
            so
            for so in d["sub_objectives"]
            if isinstance(so, dict)
            and not bool(so.get("completed"))
            and bool(so.get("is_discovered", True))
            and str(so.get("status") or "active").lower()
            not in ("completed", "failed", "bypassed", "locked_out")
            and so.get("active_waypoint")
        ]
        eligible_sos.sort(
            key=lambda s: (1 if bool(s.get("is_optional")) else 0, _safe_int_db(s.get("id"), 99))
        )
        active_so_wps = [so["active_waypoint"] for so in eligible_sos]
        if all_wps:
            d["waypoints"] = [
                w
                for w in all_wps
                if not any(
                    isinstance(s, dict)
                    and _safe_int_db(s.get("id"), -99) == _safe_int_db(w.get("sub_obj_id"), -98)
                    and not bool(s.get("is_discovered", True))
                    for s in d["sub_objectives"]
                )
            ]
            d["active_waypoints"] = active_so_wps
            if active_so_wps:
                d["active_waypoint"] = active_so_wps[0]
                if not d.get("target_location"):
                    d["target_location"] = active_so_wps[0].get("target_location", "")
                if not d.get("target_npc"):
                    d["target_npc"] = active_so_wps[0].get("target_npc", "")
                if not d.get("stage_label"):
                    d["stage_label"] = active_so_wps[0].get("stage_label", "")
    elif all_wps:
        quest_wps = [w for w in all_wps if w.get("sub_obj_id") is None] or all_wps
        d["waypoints"] = quest_wps
        active_wp = next((w for w in quest_wps if w.get("status") == "active"), None)
        if not active_wp and d.get("status") != "Completed":
            active_wp = next((w for w in quest_wps if w.get("status") == "locked"), quest_wps[0])
        elif not active_wp and quest_wps:
            active_wp = quest_wps[-1]
        d["active_waypoint"] = active_wp
        d["active_waypoints"] = (
            [active_wp] if active_wp and active_wp.get("status") == "active" else []
        )
        if active_wp:
            d["target_location"] = active_wp.get("target_location") or _normalize_loc_arrow(
                d.get("target_location") or ""
            )
            d["target_npc"] = active_wp.get("target_npc") or ""
            d["stage_label"] = active_wp.get("stage_label") or ""
        d["stages"] = [
            {
                "stage_index": int(w.get("stage_index", i + 1) or (i + 1)),
                "stage_label": w.get("stage_label", ""),
                "text": w.get("stage_label", ""),
                "target_location": w.get("target_location", ""),
                "target_npc": w.get("target_npc", ""),
                "completion_trigger": w.get("completion_trigger") or "action",
                "resource_target": int(w.get("resource_target", 0) or 0),
                "resource_collected": int(w.get("resource_collected", 0) or 0),
                "status": w.get("status", "locked"),
                "completed": w.get("status") == "completed",
            }
            for i, w in enumerate(quest_wps)
        ]

    return d


def _load_raw_session_quests(session_id: int, conn: Any = None) -> list[dict[str, Any]]:
    """Canonical UoW-cached loader for all quest rows in `session_id` (ordered by updated_at DESC)."""
    if not session_id:
        return []
    sid = int(session_id)
    cache_key = ("raw_quests", sid)
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return uow_fast_copy(cached)

    def _run(c: Any) -> list[dict[str, Any]]:
        rows = c.execute(
            "SELECT * FROM quests WHERE session_id=? ORDER BY updated_at DESC",
            (sid,),
        ).fetchall()
        res = [dict(r) for r in rows]
        uow_cache_set(cache_key, res, conn=c, copy_value=True)
        return res

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def _load_raw_session_waypoints(session_id: int, conn: Any = None) -> list[dict[str, Any]]:
    """Canonical UoW-cached loader for all quest_waypoints in `session_id`."""
    if not session_id:
        return []
    sid = int(session_id)
    cache_key = ("raw_quest_waypoints", sid)
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return uow_fast_copy(cached)

    def _run(c: Any) -> list[dict[str, Any]]:
        wp_rows = c.execute(
            """SELECT * FROM quest_waypoints
               WHERE session_id=?
               ORDER BY quest_id ASC, COALESCE(sub_obj_id, 0) ASC, stage_index ASC""",
            (sid,),
        ).fetchall()
        raw_list: list[dict[str, Any]] = []
        by_qid: dict[str, list[dict[str, Any]]] = {}
        for wr in wp_rows:
            wd = dict(wr)
            try:
                vp_raw = wd.get("valid_time_phases_json") or "[]"
                wd["valid_time_phases"] = json.loads(vp_raw) if isinstance(vp_raw, str) else (vp_raw or [])
            except Exception:
                wd["valid_time_phases"] = []
            try:
                ap_raw = wd.get("approaches_json") or "[]"
                wd["approaches"] = json.loads(ap_raw) if isinstance(ap_raw, str) else (ap_raw or [])
            except Exception:
                wd["approaches"] = []
            raw_list.append(wd)
            qid_key = str(wd.get("quest_id") or "")
            by_qid.setdefault(qid_key, []).append(wd)
        snap = uow_fast_copy(raw_list)
        uow_cache_set(cache_key, snap, conn=c)
        uow_cache_set(("all_session_waypoints_by_qid", sid), by_qid, conn=c, copy_value=True)
        return raw_list

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def get_minimal_story_quest(
    session_id: int,
    quest_id: Optional[str] = None,
    *,
    conn: Any = None,
) -> Optional[dict]:
    """Lightweight quest header lookup matching active story quest criteria without N+1 joins."""
    if not session_id:
        return None
    raw_quests = _load_raw_session_quests(int(session_id), conn=conn)
    picked: Optional[dict[str, Any]] = None
    if quest_id:
        q_str = str(quest_id)
        for r in raw_quests:
            if str(r.get("quest_id") or "") == q_str:
                picked = r
                break
    else:
        cands = [
            r
            for r in raw_quests
            if str(r.get("status") or "").lower() == "active"
            and (
                int(r.get("is_story_quest") or 0) == 1
                or str(r.get("quest_type") or "").strip().lower() in ("story quest", "main quest")
            )
        ]
        if cands:
            cands.sort(
                key=lambda r: 1 if r.get("sub_objectives_json") not in (None, "", "[]") else 0,
                reverse=True,
            )
            picked = cands[0]
    if not picked:
        return None
    return {
        "quest_id": picked.get("quest_id"),
        "title": picked.get("title"),
        "status": picked.get("status"),
        "is_story_quest": picked.get("is_story_quest"),
        "engine": picked.get("engine"),
        "quest_type": picked.get("quest_type"),
    }


def get_quest_waypoint_target_location(
    session_id: int,
    quest_id: str,
    *,
    mode: str = "climax_null_sub",
    conn: Any = None,
) -> Optional[str]:
    """Looks up target_location from quest_waypoints cleanly in the DB persistence layer."""
    if not session_id or not quest_id:
        return None
    sid = int(session_id)
    qid = str(quest_id)
    mode_str = str(mode or "")
    cache_key = ("quest_wp_target_loc", sid, qid, mode_str)
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return cached
    hit_all, by_qid = uow_cache_get(("all_session_waypoints_by_qid", sid), conn=conn)
    if hit_all and isinstance(by_qid, dict):
        q_wps = by_qid.get(qid, ())
    else:
        q_wps = [w for w in _load_raw_session_waypoints(sid, conn=conn) if str(w.get("quest_id") or "") == qid]

    out_loc: Optional[str] = None
    if mode == "highest_sub":
        cands = [w for w in q_wps if w.get("target_location")]
        if cands:
            null_last_cands = [w for w in cands if w.get("sub_obj_id") is not None]
            best_w = None
            if null_last_cands:
                zero_cands = [w for w in null_last_cands if w.get("sub_obj_id") == 0]
                if zero_cands:
                    zero_cands.sort(key=lambda w: int(w.get("stage_index") or 0), reverse=True)
                    best_w = zero_cands[0]
                else:
                    null_last_cands.sort(
                        key=lambda w: (int(w.get("sub_obj_id") or 0), int(w.get("stage_index") or 0)),
                        reverse=True,
                    )
                    best_w = null_last_cands[0]
            else:
                cands.sort(key=lambda w: int(w.get("stage_index") or 0), reverse=True)
                best_w = cands[0]
            if best_w and best_w.get("target_location"):
                out_loc = str(best_w["target_location"])
    else:
        for w in q_wps:
            if w.get("sub_obj_id") is None and w.get("status") in ("active", "locked"):
                if w.get("target_location"):
                    out_loc = str(w["target_location"])
                break
    uow_cache_set(cache_key, out_loc, conn=conn)
    return out_loc


def get_active_story_quest(session_id: int, *, resolve_schedule: bool = True) -> dict | None:
    cache_key = ("active_story_quest", int(session_id or 0), bool(resolve_schedule))
    if session_id:
        hit, cached = uow_cache_get(cache_key)
        if hit:
            return uow_fast_copy(cached)
    raw_quests = _load_raw_session_quests(session_id) if session_id else []
    cands = [
        r
        for r in raw_quests
        if str(r.get("status") or "").lower() == "active"
        and (
            int(r.get("is_story_quest") or 0) == 1
            or str(r.get("quest_type") or "").strip().lower() in ("story quest", "main quest")
        )
    ]
    picked = None
    if cands:
        cands.sort(
            key=lambda r: 1 if r.get("sub_objectives_json") not in (None, "", "[]") else 0,
            reverse=True,
        )
        picked = cands[0]
    if not picked:
        if session_id:
            uow_cache_set(cache_key, None)
        return None
    qid = str(picked.get("quest_id") or "")
    q_wps = [w for w in _load_raw_session_waypoints(session_id) if str(w.get("quest_id") or "") == qid]
    q_dos = get_quest_dossier(session_id, qid) if qid else None
    res = _enrich_quest_dict(
        picked,
        preloaded_wps=q_wps,
        preloaded_dossier=q_dos,
        dossier_preloaded=True,
        resolve_schedule=resolve_schedule,
    )
    if session_id:
        uow_cache_set(cache_key, res, copy_value=True)
    return res


def get_session_quests(
    session_id: int,
    status: str = None,
    *,
    preloaded_sched_ctx: dict[str, Any] | None = None,
    resolve_schedule: bool = True,
) -> list[dict]:
    cache_key = (
        ("session_quests", int(session_id or 0), str(status).lower() if status else None, bool(resolve_schedule))
        if not preloaded_sched_ctx
        else None
    )
    if cache_key is not None and session_id:
        hit, cached = uow_cache_get(cache_key)
        if hit:
            return uow_fast_copy(cached)
    all_raw = _load_raw_session_quests(session_id) if session_id else []
    if status:
        status_low = str(status).lower()
        rows = [r for r in all_raw if str(r.get("status") or "").lower() == status_low]
    else:
        rows = all_raw

    wps_by_qid: dict[str, list[Any]] = {}
    dossiers_by_qid: dict[str, dict] = {}
    if rows and session_id:
        try:
            for wd in _load_raw_session_waypoints(session_id):
                qid_key = str(wd.get("quest_id") or "")
                wps_by_qid.setdefault(qid_key, []).append(wd)
        except Exception:
            wps_by_qid = {}
        try:
            for ed in get_session_quest_dossiers(session_id):
                if ed and ed.get("quest_id"):
                    dossiers_by_qid[str(ed["quest_id"])] = ed
        except Exception:
            dossiers_by_qid = {}

    sched_ctx: dict[str, Any] | None = None
    if rows and resolve_schedule and any(
        w.get("follow_npc_schedule") and w.get("target_npc")
        for wp_list in wps_by_qid.values()
        for w in wp_list
    ):
        if preloaded_sched_ctx:
            sched_ctx = preloaded_sched_ctx
        else:
            try:
                sched_ctx = _preload_waypoint_schedule_ctx(session_id)
                if preloaded_sched_ctx is not None and isinstance(sched_ctx, dict):
                    preloaded_sched_ctx.update(sched_ctx)
            except Exception:
                sched_ctx = None
    out: list[dict] = []
    for r in rows:
        if not r:
            continue
        qid = str(r.get("quest_id") or "")
        enriched = _enrich_quest_dict(
            r,
            preloaded_wps=wps_by_qid.get(qid, []),
            preloaded_dossier=dossiers_by_qid.get(qid),
            dossier_preloaded=True,
            resolve_schedule=resolve_schedule,
            preloaded_sched_ctx=sched_ctx,
        )
        if enriched:
            out.append(enriched)
    if cache_key is not None and session_id:
        sid_int = int(session_id)
        snap_out = uow_fast_copy(out)
        uow_cache_set(cache_key, snap_out)
        if resolve_schedule:
            for q_item in snap_out:
                qid_str = str(q_item.get("quest_id") or "")
                if qid_str:
                    uow_cache_set(("quest_by_id", sid_int, qid_str), q_item)
        status_low = str(status or "").strip().lower()
        if status is None or status_low == "active":
            active_list = (
                [q_item for q_item in snap_out if str(q_item.get("status") or "").lower() == "active"]
                if status is None
                else snap_out
            )
            if status is None:
                uow_cache_set(("session_quests", sid_int, "active", bool(resolve_schedule)), active_list)
            story_cands = [
                q_item
                for q_item in active_list
                if bool(q_item.get("is_story_quest"))
                or str(q_item.get("quest_type") or "").lower() in ("story quest", "main quest")
            ]
            best_sq = next(
                (
                    q_item
                    for q_item in story_cands
                    if str(q_item.get("sub_objectives_json") or "") not in ("", "[]")
                    and q_item.get("sub_objectives_json") is not None
                ),
                story_cands[0] if story_cands else None,
            )
            uow_cache_set(("active_story_quest", sid_int, bool(resolve_schedule)), best_sq)
    return out


get_quests = get_session_quests


def get_quest_by_id(session_id: int, quest_id: str) -> dict | None:
    cache_key = ("quest_by_id", int(session_id or 0), str(quest_id or ""))
    if session_id and quest_id:
        hit, cached = uow_cache_get(cache_key)
        if hit:
            return uow_fast_copy(cached)
    if not session_id or not quest_id:
        return None
    qid_str = str(quest_id)
    row = next(
        (r for r in _load_raw_session_quests(session_id) if str(r.get("quest_id") or "") == qid_str),
        None,
    )
    if not row:
        uow_cache_set(cache_key, None)
        return None
    q_wps = [w for w in _load_raw_session_waypoints(session_id) if str(w.get("quest_id") or "") == qid_str]
    q_dos = get_quest_dossier(session_id, qid_str)
    res = _enrich_quest_dict(
        row,
        preloaded_wps=q_wps,
        preloaded_dossier=q_dos,
        dossier_preloaded=True,
    )
    uow_cache_set(cache_key, res, copy_value=True)
    return res


def update_quest_status(session_id: int, quest_id: str, status: str):
    now = time.time()
    with get_conn() as conn:
        if status == "Active":
            row = conn.execute(
                "SELECT deadline_day, is_story_quest, quest_notes FROM quests WHERE session_id=? AND quest_id=?",
                (session_id, quest_id),
            ).fetchone()
            if row and row["deadline_day"] is not None and not row["is_story_quest"]:
                q_notes_str = str(row["quest_notes"] or "").lower()
                is_festival_q = (
                    str(quest_id or "").strip().upper().startswith("FEST-")
                    or "festival_bounty:1" in q_notes_str
                )
                if not is_festival_q:
                    s_row = conn.execute(
                        "SELECT current_day FROM sessions WHERE id=?", (session_id,)
                    ).fetchone()
                    curr_day = int(s_row["current_day"] or 1) if s_row else 1
                    min_deadline = curr_day + 5
                    if int(row["deadline_day"]) < min_deadline:
                        conn.execute(
                            "UPDATE quests SET deadline_day=? WHERE session_id=? AND quest_id=?",
                            (min_deadline, session_id, quest_id),
                        )
        conn.execute(
            "UPDATE quests SET status=?, updated_at=? WHERE session_id=? AND quest_id=?",
            (status, now, session_id, quest_id),
        )


def append_quest_note_flag_in_db(
    session_id: int, quest_id: str, flag_key: str, flag_val: str = "1"
) -> str:
    """Appends or updates a flag in the quest's quest_notes field in SQLite (and syncs `anomaly_blueprint_json` on reveal)."""
    from mechanics.narrative.quests.blueprints import append_quest_note_flag

    now = time.time()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT quest_notes, anomaly_blueprint_json FROM quests WHERE session_id=? AND quest_id=?",
            (session_id, quest_id),
        ).fetchone()
        cur_notes = row["quest_notes"] if row else ""
        new_notes = append_quest_note_flag(cur_notes, flag_key, flag_val)
        bp_json_upd = None
        if row and flag_key == "dossier_revealed":
            raw_bp_j = row["anomaly_blueprint_json"] or ""
            if raw_bp_j.strip() not in ("", "{}"):
                try:
                    bp_d = json.loads(raw_bp_j)
                    if isinstance(bp_d, dict) and bp_d:
                        rev_bool = str(flag_val).strip().lower() in ("1", "true", "yes")
                        bp_d["dossier_revealed"] = rev_bool
                        if rev_bool and isinstance(bp_d.get("disguise_state"), dict):
                            bp_d["disguise_state"]["is_disguised"] = False
                        bp_json_upd = json.dumps(bp_d, separators=(",", ":"), ensure_ascii=True)
                except Exception:
                    bp_json_upd = None
        if bp_json_upd is not None:
            conn.execute(
                "UPDATE quests SET quest_notes=?, anomaly_blueprint_json=?, updated_at=? WHERE session_id=? AND quest_id=?",
                (new_notes, bp_json_upd, now, session_id, quest_id),
            )
        else:
            conn.execute(
                "UPDATE quests SET quest_notes=?, updated_at=? WHERE session_id=? AND quest_id=?",
                (new_notes, now, session_id, quest_id),
            )
        return new_notes


def update_quest_anomaly_blueprint(
    session_id: int,
    quest_id: str,
    blueprint: dict,
    quest_notes: str | None = None,
) -> bool:
    """Persists an updated `AnomalyBlueprint` into `quests.anomaly_blueprint_json` (and optional `quest_notes`)."""
    if not session_id or not quest_id or not isinstance(blueprint, dict):
        return False
    now = time.time()
    bp_json_str = json.dumps(blueprint, separators=(",", ":"), ensure_ascii=True)
    with get_conn() as conn:
        if quest_notes is not None:
            cur = conn.execute(
                "UPDATE quests SET anomaly_blueprint_json=?, quest_notes=?, updated_at=? WHERE session_id=? AND quest_id=?",
                (bp_json_str, quest_notes, now, session_id, quest_id),
            )
        else:
            cur = conn.execute(
                "UPDATE quests SET anomaly_blueprint_json=?, updated_at=? WHERE session_id=? AND quest_id=?",
                (bp_json_str, now, session_id, quest_id),
            )
        return cur.rowcount > 0


def delete_quest_waypoints(session_id: int, quest_id: str | None = None, *, quest_id_prefix: str = "") -> int:
    """Delete quest_waypoints rows for a specific quest or quest_id prefix in `session_id`."""
    if not session_id or (not quest_id and not quest_id_prefix):
        return 0
    with get_conn() as conn:
        if quest_id:
            cur = conn.execute(
                "DELETE FROM quest_waypoints WHERE session_id = ? AND quest_id = ?",
                (int(session_id), str(quest_id)),
            )
        else:
            escaped_prefix = (
                str(quest_id_prefix)
                .replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            cur = conn.execute(
                "DELETE FROM quest_waypoints WHERE session_id = ? AND quest_id LIKE ? ESCAPE '\\'",
                (int(session_id), f"{escaped_prefix}%"),
            )
        return int(cur.rowcount or 0)


def get_active_quest_sub_objectives(session_id: int) -> list[list[dict[str, Any]]]:
    """Return parsed sub-objective lists for all Active quests in `session_id`."""
    if not session_id:
        return []
    cache_key = ("active_quest_sub_objectives", int(session_id))
    hit, cached = uow_cache_get(cache_key)
    if hit:
        return uow_fast_copy(cached)
    rows = [
        r
        for r in _load_raw_session_quests(int(session_id))
        if str(r.get("status") or "") == "Active"
    ]
    parsed: list[list[dict[str, Any]]] = []
    for row in rows:
        try:
            raw = row.get("sub_objectives_json") or "[]"
            items = json.loads(raw) if isinstance(raw, str) else raw
            if isinstance(items, list):
                parsed.append([so for so in items if isinstance(so, dict)])
        except Exception:
            continue
    uow_cache_set(cache_key, parsed, copy_value=True)
    return parsed
