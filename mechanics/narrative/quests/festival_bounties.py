"""Calendar Festival Bounty seeding, aftermath grace window persistence, and expiry purge."""
from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import db
from content import scenario_data
from mechanics.narrative.quests.blueprints import get_blueprint_for_archetype
from mechanics.narrative.quests.quest_engines import resolve_quest_engine
from mechanics.narrative.scene.dossier_compiler import compile_bounty_pitch_stub, is_safe_sanctuary_location
from mechanics.system.calendar_context import resolve_session_festival_context
from mechanics.system.text_bounds import DISPLAY_DESC_MAX_LEN, DISPLAY_TITLE_MAX_LEN, truncate_display_text
from mechanics.world.calendar import (
    SPIRIT_REALM_ID,
    is_apex_contract_expired,
    parse_calendar_state,
    resolve_seasonal_apex_contract,
)
from mechanics.world.locations import (
    clean_narrative_location_arrows,
    get_discovered_primary_locations,
    parse_tiered_location,
)
from mechanics.world.waypoints import ensure_multi_stage_waypoints
from .bounty_catalog import _resolve_session_location, _safe_bounty_int, resolve_or_seed_bounty_client

_FEST_END_DAY_RE = re.compile(r"festival_end_day\s*:\s*(\d+)", re.IGNORECASE)
_FEST_RESIDENTIAL_PREFIXES = (
    "loc_player_house",
    "sub_player_bedroom",
    "fac_agency_residence",
    "fac_npc_res_",
    "sub_npc_res_",
    "sub_npc_ent_",
    "sub_npc_bed_",
)


def is_festival_bounty_quest(quest: Mapping[str, Any] | None) -> bool:
    """Return True if `quest` is a calendar festival exclusive bounty (`FEST-*`)."""
    if not isinstance(quest, Mapping):
        return False
    qid = str(quest.get("quest_id") or "").strip().upper()
    notes = str(quest.get("quest_notes") or "").lower()
    return qid.startswith("FEST-") or "festival_bounty:1" in notes


_APEX_QID_RE = re.compile(r"^APEX-Y(\d+)-([A-Z]+)$", re.IGNORECASE)
_APEX_SEASON_RE = re.compile(r"apex_season\s*:\s*([a-z]+)", re.IGNORECASE)
_APEX_YEAR_RE = re.compile(r"apex_year\s*:\s*(\d+)", re.IGNORECASE)
_APEX_VARIANT_RE = re.compile(r"apex_variant\s*:\s*([a-z0-9_]+)", re.IGNORECASE)
_APEX_LVL_RE = re.compile(r"apex_party_level\s*:\s*(\d+)", re.IGNORECASE)
_APEX_GRACE_RE = re.compile(r"apex_grace_days\s*:\s*(\d+)", re.IGNORECASE)


def is_seasonal_apex_contract(quest: Mapping[str, Any] | None) -> bool:
    """Return True if `quest` is a mid-to-late-season Rare Seasonal Apex Contract (`APEX-*`)."""
    if not isinstance(quest, Mapping):
        return False
    qid = str(quest.get("quest_id") or "").strip().upper()
    notes = str(quest.get("quest_notes") or "").lower()
    return qid.startswith("APEX-") or "apex_contract:1" in notes


def extract_apex_quest_metadata(quest: Mapping[str, Any] | None) -> Dict[str, Any]:
    """Parse normalized Apex Contract metadata (`apex_season`, `apex_year`, etc.) from quest row/notes."""
    if not is_seasonal_apex_contract(quest):
        return {"is_apex_contract": False}
    q = quest if isinstance(quest, Mapping) else {}
    qid = str(q.get("quest_id") or "").strip()
    notes = str(q.get("quest_notes") or "")
    season_m = _APEX_SEASON_RE.search(notes)
    year_m = _APEX_YEAR_RE.search(notes)
    var_m = _APEX_VARIANT_RE.search(notes)
    lvl_m = _APEX_LVL_RE.search(notes)
    grace_m = _APEX_GRACE_RE.search(notes)
    qid_m = _APEX_QID_RE.match(qid)

    season_val = (season_m.group(1) if season_m else (qid_m.group(2) if qid_m else "spring")).lower()
    try:
        year_val = int(year_m.group(1) if year_m else (qid_m.group(1) if qid_m else 1))
    except (TypeError, ValueError):
        year_val = 1
    try:
        lvl_val = max(1, int(lvl_m.group(1))) if lvl_m else 1
    except (TypeError, ValueError):
        lvl_val = 1
    try:
        grace_val = max(1, int(grace_m.group(1))) if grace_m else 3
    except (TypeError, ValueError):
        grace_val = 3

    return {
        "is_apex_contract": True,
        "apex_season": season_val,
        "apex_year": year_val,
        "apex_variant": (var_m.group(1).lower() if var_m else ""),
        "apex_party_level": lvl_val,
        "apex_grace_days": grace_val,
    }


def _parse_festival_end_day(notes: str, deadline_day: Any) -> Optional[int]:
    m = _FEST_END_DAY_RE.search(str(notes or ""))
    if m:
        try:
            return int(m.group(1))
        except (TypeError, ValueError):
            pass
    if deadline_day is not None:
        try:
            return max(1, int(deadline_day) - 1)
        except (TypeError, ValueError):
            pass
    return None


def _pick_grounded_festival_locations(
    session_id: int,
    session: Mapping[str, Any],
    scen_key: str,
    hub_zone_hints: Sequence[str],
    fallback_loc: str,
    *,
    reveal_village_key: Optional[str] = None,
) -> Tuple[str, str]:
    """Select real open, discovered, realm-consistent spatial graph locations matching `hub_zone_hints`."""
    all_nodes = db.get_session_world_nodes(session_id) or []
    nodes_by_id = {str(n["node_id"]): n for n in all_nodes if isinstance(n, Mapping) and n.get("node_id")}

    def _parse_state(n_obj: Mapping[str, Any]) -> Dict[str, Any]:
        raw = n_obj.get("state_json")
        if isinstance(raw, Mapping):
            return dict(raw)
        if isinstance(raw, str) and raw.strip():
            try:
                loaded = json.loads(raw)
                return dict(loaded) if isinstance(loaded, Mapping) else {}
            except (TypeError, ValueError):
                return {}
        return {}

    def _is_node_hidden_or_unattuned(nid: str) -> bool:
        cur: Optional[str] = nid
        for _ in range(6):
            obj = nodes_by_id.get(str(cur or ""))
            if not obj:
                break
            st = _parse_state(obj)
            if st.get("veil_atonement_required"):
                return True
            if bool(st.get("is_hidden")) and not (
                st.get("discovered") is True or bool(st.get("unlocked_permanent")) or bool(st.get("veil_attuned"))
            ):
                return True
            cur = str(obj.get("parent_id") or "")
            if not cur:
                break
        return False

    def _is_spirit_node(nid: str) -> bool:
        cur: Optional[str] = nid
        for _ in range(6):
            low = str(cur or "").lower()
            if not low:
                break
            if (
                low == SPIRIT_REALM_ID.lower()
                or low.startswith("zone_spirit_")
                or low.startswith(("loc_hidden_", "sub_kitsune_", "sub_bunian_", "sub_ghoul_"))
            ):
                return True
            obj = nodes_by_id.get(str(cur or ""))
            if not obj:
                break
            cur = str(obj.get("parent_id") or "")
        return False

    def _fmt_loc(nid: str) -> str:
        n_obj = nodes_by_id.get(nid)
        if not n_obj:
            return ""
        parts = [str(n_obj.get("name") or nid)]
        cur = n_obj
        for _ in range(4):
            pid = str(cur.get("parent_id") or "")
            if not pid or pid not in nodes_by_id:
                break
            p_obj = nodes_by_id[pid]
            if str(p_obj.get("node_type") or "").upper() == "REALM":
                break
            parts.insert(0, str(p_obj.get("name") or pid))
            cur = p_obj
        if len(parts) == 1:
            return parts[0]
        return " ➔ ".join(parts[:3])

    def _root_zone_id(nid: str) -> str:
        cur = nid
        for _ in range(5):
            obj = nodes_by_id.get(cur)
            if not obj:
                break
            if str(obj.get("node_type") or "").upper() == "ZONE":
                return str(obj["node_id"])
            cur = str(obj.get("parent_id") or "")
        return ""

    hints_low = [str(h).strip().lower() for h in (hub_zone_hints or ()) if str(h).strip()]
    rev_vk = str(reveal_village_key or "").strip().lower()
    has_spirit_hint = (
        rev_vk in ("kitsune", "bunian", "ghoul", "spirit_realm")
        or any(h.startswith("zone_spirit_") or "spirit_realm" in h for h in hints_low)
    )
    has_mortal_hint = any(not h.startswith("zone_spirit_") and "spirit_realm" not in h for h in hints_low)
    spirit_only = bool(has_spirit_hint and not has_mortal_hint and hints_low)

    matched_locs: List[str] = []
    fallback_locs: List[str] = []

    for n in all_nodes:
        nid = str(n.get("node_id") or "")
        ntype = str(n.get("node_type") or "").upper()
        if not nid or ntype not in ("FACILITY", "ROOM"):
            continue
        low_nid = nid.lower()
        if low_nid.startswith(_FEST_RESIDENTIAL_PREFIXES):
            continue
        if str(n.get("access_tier") or "open").lower() != "open":
            continue
        if str(n.get("privacy_level") or "").lower() == "private":
            continue
        if _is_node_hidden_or_unattuned(nid):
            continue
        node_is_spirit = _is_spirit_node(nid)
        if not has_spirit_hint and node_is_spirit:
            continue
        if spirit_only and not node_is_spirit:
            continue
        fmt = _fmt_loc(nid)
        if not fmt or is_safe_sanctuary_location(fmt):
            continue
        z_id = _root_zone_id(nid).lower()
        p_id = str(n.get("parent_id") or "").lower()
        if any(h == z_id or h == p_id or h == low_nid for h in hints_low):
            if fmt not in matched_locs:
                matched_locs.append(fmt)
        elif not node_is_spirit and fmt not in fallback_locs:
            fallback_locs.append(fmt)

    if not matched_locs and not fallback_locs and not spirit_only:
        zones_dict = get_discovered_primary_locations(session_id, scen_key) or {}
        if isinstance(zones_dict, Mapping):
            for z_name, prims in zones_dict.items():
                for prim in prims or ():
                    cand = f"{z_name} ➔ {prim}"
                    if not is_safe_sanctuary_location(cand):
                        fallback_locs.append(cand)

    pool = matched_locs or fallback_locs
    if not pool:
        clean_fb = clean_narrative_location_arrows(str(fallback_loc or "District Square ➔ Central Plaza"))
        return clean_fb, clean_fb
    primary = pool[0]
    secondary = pool[1] if len(pool) > 1 else pool[0]
    return primary, secondary


def sync_festival_bounties_for_session(
    session_id: int,
    session: Optional[Mapping[str, Any]] = None,
    *,
    current_day: Optional[int] = None,
    turn_number: Optional[int] = None,
) -> Dict[str, Any]:
    """Purge expired unaccepted `FEST-*` offers and deterministically seed today's Festival Bounties."""
    sid = int(session_id or 0)
    if not sid:
        return {"purged": [], "seeded": []}

    purged_qids: List[str] = []
    seeded_qids: List[str] = []

    with db.UnitOfWork() as conn:
        sess = dict(session) if isinstance(session, Mapping) else (db.get_session_meta(sid) or {})
        if not sess:
            return {"purged": [], "seeded": []}
        eff_day = max(1, int(current_day if current_day is not None else (sess.get("current_day") or 1)))
        scen_key = str(sess.get("scenario") or "fantasy")

        # 1. Purge expired unaccepted Available festival bounties once festival_end_day < eff_day.
        avail_rows = conn.execute(
            """SELECT quest_id, deadline_day, quest_notes FROM quests
               WHERE session_id = ? AND status = 'Available'
                 AND (upper(quest_id) LIKE 'FEST-%' OR lower(quest_notes) LIKE '%festival_bounty:1%')""",
            (sid,),
        ).fetchall()
        for row in avail_rows:
            qid = str(row["quest_id"] or "")
            if not qid:
                continue
            f_end = _parse_festival_end_day(row["quest_notes"], row["deadline_day"])
            if f_end is not None and f_end < eff_day:
                purged_qids.append(qid)

        if purged_qids:
            q_ph = ",".join("?" for _ in purged_qids)
            conn.execute(f"DELETE FROM quest_waypoints WHERE session_id=? AND quest_id IN ({q_ph})", [sid] + purged_qids)
            conn.execute(f"DELETE FROM quest_dossiers WHERE session_id=? AND quest_id IN ({q_ph})", [sid] + purged_qids)
            conn.execute(
                f"DELETE FROM quests WHERE session_id=? AND quest_id IN ({q_ph}) AND status='Available'",
                [sid] + purged_qids,
            )

        # 2. Check active visible festivals (do not seed during temporal stasis).
        f_ctx = resolve_session_festival_context(sid, session=sess, current_day=eff_day, include_birthdays=False)
        if f_ctx.get("is_temporal_stasis"):
            return {"purged": purged_qids, "seeded": seeded_qids}

        bundle = f_ctx.get("festival_bundle") or {}
        visible_events = [
            ev
            for ev in list(bundle.get("landmarks") or []) + list(bundle.get("occult_events") or [])
            if isinstance(ev, Mapping) and not ev.get("is_masked_omen") and (ev.get("bounty_templates") or [])
        ]
        if not visible_events:
            return {"purged": purged_qids, "seeded": seeded_qids}

        # Track ALL existing FEST-* IDs (any status) so completed/abandoned/active bounties never re-seed.
        existing_rows = conn.execute(
            """SELECT quest_id FROM quests
               WHERE session_id = ?
                 AND (upper(quest_id) LIKE 'FEST-%' OR lower(quest_notes) LIKE '%festival_bounty:1%')""",
            (sid,),
        ).fetchall()
        existing_qids = {str(r["quest_id"]) for r in existing_rows if r and r["quest_id"]}

        cal_date = f_ctx["calendar_date"]
        year_num = int(cal_date["year"])
        dos_num = int(cal_date["day_of_season"])
        slen_num = max(1, int(cal_date.get("season_length") or 14))
        is_student = bool(
            scenario_data.is_high_school_scenario(scen_key)
            or (scenario_data.is_anomalous_high_school_scenario(scen_key) and not f_ctx.get("is_adult_ahs"))
        )
        is_anom = bool(scenario_data.is_anomalous_incursions_scenario(scen_key))
        fallback_loc = _resolve_session_location(sid, sess, scen_key)
        eff_turn = int(
            turn_number
            if turn_number is not None
            else (db.get_effective_session_turn(sid, sess=sess, conn=conn) or 0)
        )

        for ev in visible_events:
            ev_id = str(ev.get("id") or "").strip()
            if not ev_id:
                continue
            raw_slug = re.sub(r"[^A-Z0-9_]+", "", ev_id.upper())
            if len(raw_slug) > 24:
                ev_slug = f"{raw_slug[:19]}_{hashlib.blake2b(ev_id.encode('utf-8'), digest_size=2).hexdigest().upper()}"
            else:
                ev_slug = raw_slug
            ev_end_dos = int(ev.get("end_day") or dos_num)
            if ev_end_dos >= dos_num:
                rem_fest_days = ev_end_dos - dos_num
            else:
                rem_fest_days = min(slen_num, (slen_num - dos_num) + ev_end_dos)
            fest_end_day = eff_day + max(0, rem_fest_days)
            deadline_day = fest_end_day + 1
            deadline_minute = 1439
            is_school_fest = ev.get("layer") == "high_school"

            for idx, tmpl in enumerate(list(ev.get("bounty_templates") or [])[:2], start=1):
                if not isinstance(tmpl, Mapping):
                    continue
                if is_school_fest and not is_student and not bool(ev.get("public_visitor_campus")):
                    continue
                qid = f"FEST-Y{year_num}-{ev_slug}-{idx}"
                if qid in existing_qids:
                    continue

                raw_title = str(tmpl.get("title") or f"{ev.get('title', 'Festival')} Commission")
                raw_obj = str(tmpl.get("objective") or f"Assist with preparations for {ev.get('title', 'the festival')}.")
                q_type = str(tmpl.get("quest_type") or "Festival Commission")
                title_text = truncate_display_text(clean_narrative_location_arrows(raw_title), DISPLAY_TITLE_MAX_LEN)
                obj_text = truncate_display_text(clean_narrative_location_arrows(raw_obj), DISPLAY_DESC_MAX_LEN)
                req_item = str(tmpl.get("required_item") or "").strip()
                reward_item = str(tmpl.get("reward_item") or "").strip()[:DISPLAY_TITLE_MAX_LEN].rstrip()
                reward_gold = _safe_bounty_int(tmpl.get("reward_gold"), 120)
                reward_xp = _safe_bounty_int(tmpl.get("reward_xp"), 140)
                blueprint_id = get_blueprint_for_archetype(q_type, obj_text)
                eng_name = resolve_quest_engine(q_type, obj_text)["engine"]

                primary_loc, secondary_loc = _pick_grounded_festival_locations(
                    sid,
                    sess,
                    scen_key,
                    ev.get("hub_zone_hints") or (),
                    fallback_loc,
                    reveal_village_key=ev.get("reveal_village_key"),
                )
                client_npc, client_loc = resolve_or_seed_bounty_client(
                    sid,
                    sess,
                    {"quest_type": q_type},
                    primary_loc,
                    index=idx,
                )
                if client_loc:
                    z_c, p_c, _ = parse_tiered_location(client_loc, scen_key, session_id=sid)
                    client_loc = f"{z_c} ➔ {p_c}"

                notes_parts = [
                    "festival_bounty:1",
                    "festival_exclusive:1",
                    f"festival_id:{ev_id}",
                    f"festival_end_day:{fest_end_day}",
                ]
                if is_school_fest and is_student and bool(tmpl.get("is_school_safe", True)):
                    notes_parts.append("board_source:campus_general")
                elif is_anom:
                    notes_parts.append("board_source:freelance_app")
                q_notes = "|".join(notes_parts)

                progress_str = (
                    f"0/1 {req_item} Collected"
                    if (blueprint_id == "ACQUISITION" and req_item)
                    else "0/1 Festival Prep"
                )
                db.upsert_quest(
                    session_id=sid,
                    quest_id=qid,
                    quest_type=q_type,
                    title=title_text,
                    objective=obj_text,
                    progress=progress_str,
                    current_clues="",
                    status="Available",
                    reward_xp=reward_xp,
                    reward_gold=reward_gold,
                    reward_stat_points=0,
                    reward_item=reward_item,
                    quest_notes=q_notes,
                    blueprint_id=blueprint_id,
                    client_npc=client_npc,
                    client_location=client_loc or primary_loc,
                    required_item=req_item,
                    required_item_count=1 if req_item else 0,
                    deadline_day=deadline_day,
                    deadline_minute=deadline_minute,
                    engine=eng_name,
                    dossier_stage="pitch",
                )
                compile_bounty_pitch_stub(
                    session_id=sid,
                    quest_id=qid,
                    tag_or_archetype=q_type,
                    title=title_text,
                    public_pitch=obj_text,
                    client_npc=client_npc,
                    client_location=client_loc or primary_loc,
                    reward_gold=reward_gold,
                    reward_xp=reward_xp,
                    reward_item=reward_item,
                    deadline_day=deadline_day,
                    deadline_minute=deadline_minute,
                    scen_key=scen_key,
                    turn_number=eff_turn,
                )
                raw_wps = [
                    {
                        "stage_index": 1,
                        "stage_label": f"Head to {primary_loc.split('➔')[-1].strip()} for {title_text}",
                        "target_location": primary_loc,
                        "completion_trigger": "arrival",
                    },
                    {
                        "stage_index": 2,
                        "stage_label": f"Complete {title_text} before aftermath deadline",
                        "target_location": secondary_loc,
                        "target_npc": client_npc,
                        "completion_trigger": "skill_check",
                    },
                ]
                wps = ensure_multi_stage_waypoints(
                    raw_wps,
                    default_loc=primary_loc,
                    archetype=q_type,
                    session_id=sid,
                    scen_key=scen_key,
                    secondary_loc=secondary_loc,
                    tertiary_loc=client_loc or primary_loc,
                    client_npc=client_npc,
                    client_location=client_loc or primary_loc,
                    required_item=req_item,
                )
                if wps:
                    db.save_quest_waypoints(sid, qid, wps, sub_obj_id=None)

                existing_qids.add(qid)
                seeded_qids.append(qid)

    return {"purged": purged_qids, "seeded": seeded_qids}


def sync_seasonal_apex_contract_for_session(
    session_id: int,
    session: Optional[Mapping[str, Any]] = None,
    *,
    current_day: Optional[int] = None,
    turn_number: Optional[int] = None,
    force_spawn: bool = False,
) -> Dict[str, Any]:
    """Expire unaccepted/grace-expired Apex Contracts on rollover and seed the mid-season Apex Contract."""
    sid = int(session_id or 0)
    if not sid:
        return {"expired": [], "failed": [], "seeded": []}

    expired_qids: List[str] = []
    failed_qids: List[str] = []
    seeded_qids: List[str] = []

    with db.UnitOfWork() as conn:
        sess = dict(session) if isinstance(session, Mapping) else (db.get_session_meta(sid) or {})
        if not sess:
            return {"expired": [], "failed": [], "seeded": []}
        eff_day = max(1, int(current_day if current_day is not None else (sess.get("current_day") or 1)))
        scen_key = str(sess.get("scenario") or "fantasy")
        lang = str(sess.get("narration_language") or sess.get("language") or "en")

        f_ctx = resolve_session_festival_context(sid, session=sess, current_day=eff_day, include_birthdays=False)
        if f_ctx.get("is_temporal_stasis"):
            return {"expired": [], "failed": [], "seeded": []}

        cal_date = f_ctx["calendar_date"]
        cur_season = str(cal_date["season"]).lower()
        cur_year = max(1, int(cal_date["year"] or 1))
        cur_dos = max(1, int(cal_date["day_of_season"] or 1))
        slen = max(1, int(cal_date.get("season_length") or 10))
        cal_state = parse_calendar_state(sess.get("calendar_state") or sess.get("calendar_state_json"))

        existing_rows = conn.execute(
            """SELECT quest_id, status, quest_notes FROM quests
               WHERE session_id = ?
                 AND (upper(quest_id) LIKE 'APEX-%' OR lower(quest_notes) LIKE '%apex_contract:1%')""",
            (sid,),
        ).fetchall()

        kept_qids: set[str] = set()
        for row in existing_rows:
            r_dict = dict(row)
            qid = str(r_dict.get("quest_id") or "").strip()
            if not qid:
                continue
            status = str(r_dict.get("status") or "").strip()
            meta_a = extract_apex_quest_metadata(r_dict)
            c_season = str(meta_a.get("apex_season") or cur_season)
            c_year = int(meta_a.get("apex_year") or cur_year)

            if status == "Available":
                if is_apex_contract_expired(
                    contract_season=c_season,
                    contract_year=c_year,
                    current_season=cur_season,
                    current_year=cur_year,
                    current_day_of_season=cur_dos,
                    is_accepted=False,
                ):
                    expired_qids.append(qid)
                    continue
            elif status == "Active":
                if is_apex_contract_expired(
                    contract_season=c_season,
                    contract_year=c_year,
                    current_season=cur_season,
                    current_year=cur_year,
                    current_day_of_season=cur_dos,
                    is_accepted=True,
                ):
                    conn.execute(
                        "UPDATE quests SET status='Failed', updated_at=? WHERE session_id=? AND quest_id=?",
                        (time.time(), sid, qid),
                    )
                    failed_qids.append(qid)
                    kept_qids.add(qid)
                    continue
            kept_qids.add(qid)

        if expired_qids:
            q_ph = ",".join("?" for _ in expired_qids)
            conn.execute(f"DELETE FROM quest_waypoints WHERE session_id=? AND quest_id IN ({q_ph})", [sid] + expired_qids)
            conn.execute(f"DELETE FROM quest_dossiers WHERE session_id=? AND quest_id IN ({q_ph})", [sid] + expired_qids)
            conn.execute(
                f"DELETE FROM quests WHERE session_id=? AND quest_id IN ({q_ph}) AND status='Available'",
                [sid] + expired_qids,
            )

        expected_qid = f"APEX-Y{cur_year}-{cur_season.upper()}"
        if expected_qid in kept_qids:
            return {"expired": expired_qids, "failed": failed_qids, "seeded": seeded_qids}

        p_lvl = 1
        try:
            uids = db.get_session_participant_user_ids(sid) or []
            lvls = []
            for u in uids:
                ch = db.get_character(int(u), session_id=sid)
                if isinstance(ch, Mapping):
                    lvls.append(max(1, int(ch.get("level") or 1)))
            if lvls:
                p_lvl = max(lvls)
        except Exception:
            p_lvl = 1

        eff_dos = max(cur_dos, max(4, slen // 2)) if force_spawn else cur_dos
        apex = resolve_seasonal_apex_contract(
            season=cur_season,
            day_of_season=eff_dos,
            season_length=slen,
            year=cur_year,
            scenario_key=scen_key,
            is_combat_enabled=bool(scenario_data.is_combat_enabled(scen_key)),
            party_level=p_lvl,
            calendar_state=cal_state,
            lang=lang,
        )
        if not apex:
            return {"expired": expired_qids, "failed": failed_qids, "seeded": seeded_qids}

        fallback_loc = _resolve_session_location(sid, sess, scen_key)
        primary_loc, secondary_loc = _pick_grounded_festival_locations(
            sid,
            sess,
            scen_key,
            (),
            fallback_loc,
        )
        title_text = truncate_display_text(clean_narrative_location_arrows(str(apex["title"])), DISPLAY_TITLE_MAX_LEN)
        obj_text = truncate_display_text(clean_narrative_location_arrows(str(apex["objective"])), DISPLAY_DESC_MAX_LEN)
        is_non_combat_var = apex["variant"] == "non_combat"
        q_type = "Seasonal Apex Milestone" if is_non_combat_var else "Seasonal Apex Contract"
        blueprint_id = "SOCIAL_MANIPULATION" if is_non_combat_var else "NEUTRALIZATION"
        eng_name = "CONVERSATION_SOCIAL" if is_non_combat_var else resolve_quest_engine(q_type, obj_text)["engine"]
        trophy = apex["trophy_item"]

        client_npc, client_loc = resolve_or_seed_bounty_client(
            sid,
            sess,
            {"quest_type": q_type},
            primary_loc,
            index=cur_year,
        )
        if client_loc:
            z_c, p_c, _ = parse_tiered_location(client_loc, scen_key, session_id=sid)
            client_loc = f"{z_c} ➔ {p_c}"

        anom_bp = None
        is_anom = bool(scenario_data.is_anomalous_incursions_scenario(scen_key))
        notes_parts = [
            "apex_contract:1",
            f"apex_season:{apex['season']}",
            f"apex_year:{apex['year']}",
            f"apex_variant:{apex['variant']}",
            f"apex_party_level:{p_lvl}",
            f"apex_grace_days:{apex['accepted_grace_days']}",
            "board_source:seasonal_apex",
        ]
        if (not is_non_combat_var) and is_anom:
            try:
                from mechanics.world.anomalies.anomaly_engine import (
                    generate_anomaly_blueprint,
                    serialize_blueprint_note,
                )

                anom_bp = generate_anomaly_blueprint(
                    session_id=sid,
                    seed_key=expected_qid,
                    scenario=scen_key,
                    location=primary_loc,
                    current_minute=int(480 if sess.get("current_minute") is None else sess.get("current_minute")),
                    tier=max(3, min(5, 2 + (p_lvl // 3))),
                    force_codex_id=str(apex.get("codex_hint_id") or "") or None,
                    force_disposition="hostile",
                )
                bp_note = serialize_blueprint_note(anom_bp)
                if bp_note:
                    notes_parts.append(bp_note)
            except Exception:
                anom_bp = None

        eff_turn = int(
            turn_number
            if turn_number is not None
            else (db.get_effective_session_turn(sid, sess=sess, conn=conn) or 0)
        )
        deadline_day = eff_day + max(2, slen - cur_dos + int(apex["accepted_grace_days"]))
        db.upsert_quest(
            session_id=sid,
            quest_id=expected_qid,
            quest_type=q_type,
            title=title_text,
            objective=obj_text,
            progress="0/1 Apex Objective",
            current_clues="",
            status="Available",
            reward_xp=_safe_bounty_int(apex.get("reward_xp"), 250),
            reward_gold=_safe_bounty_int(apex.get("reward_gold"), 200),
            reward_stat_points=0,
            reward_item=str(trophy["name"]),
            quest_notes="|".join(notes_parts),
            blueprint_id=blueprint_id,
            client_npc=client_npc,
            client_location=client_loc or primary_loc,
            required_item="",
            required_item_count=0,
            deadline_day=deadline_day,
            deadline_minute=1439,
            engine=eng_name,
            dossier_stage="pitch",
            anomaly_blueprint=anom_bp,
        )
        compile_bounty_pitch_stub(
            session_id=sid,
            quest_id=expected_qid,
            tag_or_archetype=q_type,
            title=title_text,
            public_pitch=obj_text,
            client_npc=client_npc,
            client_location=client_loc or primary_loc,
            reward_gold=_safe_bounty_int(apex.get("reward_gold"), 200),
            reward_xp=_safe_bounty_int(apex.get("reward_xp"), 250),
            reward_item=str(trophy["name"]),
            deadline_day=deadline_day,
            deadline_minute=1439,
            scen_key=scen_key,
            turn_number=eff_turn,
        )
        raw_wps = [
            {
                "stage_index": 1,
                "stage_label": f"Travel to {primary_loc.split('➔')[-1].strip()} for {title_text}",
                "target_location": primary_loc,
                "completion_trigger": "arrival",
            },
            {
                "stage_index": 2,
                "stage_label": obj_text[:120],
                "target_location": secondary_loc,
                "target_npc": client_npc,
                "completion_trigger": "skill_check",
            },
        ]
        wps = ensure_multi_stage_waypoints(
            raw_wps,
            default_loc=primary_loc,
            archetype=q_type,
            session_id=sid,
            scen_key=scen_key,
            secondary_loc=secondary_loc,
            tertiary_loc=client_loc or primary_loc,
            client_npc=client_npc,
            client_location=client_loc or primary_loc,
        )
        if wps:
            db.save_quest_waypoints(sid, expected_qid, wps, sub_obj_id=None)
        seeded_qids.append(expected_qid)

    return {"expired": expired_qids, "failed": failed_qids, "seeded": seeded_qids}


def record_seasonal_apex_completion_and_grant_trophy(
    session_id: int,
    quest: Mapping[str, Any] | None,
    party_user_ids: Sequence[int],
    *,
    conn: Any = None,
) -> Optional[Dict[str, Any]]:
    """Record `(year, season)` Apex completion in calendar_state and grant scaled structured trophy items."""
    sid = int(session_id or 0)
    if not sid or not is_seasonal_apex_contract(quest):
        return None
    q = quest if isinstance(quest, Mapping) else {}
    meta_a = extract_apex_quest_metadata(q)
    season_val = str(meta_a.get("apex_season") or "spring").lower()
    year_val = max(1, int(meta_a.get("apex_year") or 1))
    variant_val = str(meta_a.get("apex_variant") or "").lower()
    lvl_val = max(1, int(meta_a.get("apex_party_level") or 1))
    target_key = f"{year_val}:{season_val}"

    def _run_in_conn(c: Any) -> Optional[Dict[str, Any]]:
        row = c.execute(
            "SELECT scenario, calendar_state_json, narration_language, current_day FROM sessions WHERE id = ?",
            (sid,),
        ).fetchone()
        if not row:
            return None
        scen_key = str(row["scenario"] or "fantasy")
        lang = str(row["narration_language"] or "en")
        cal_state = parse_calendar_state(row["calendar_state_json"])
        completed_years = dict(cal_state.get("seasonal_apex_completed_years") or {})
        completed_flags = dict(cal_state.get("completed_apex_contracts") or {})
        already_recorded = bool(
            (isinstance(completed_years.get(target_key), Mapping) and completed_years[target_key].get("completed"))
            or completed_flags.get(target_key)
        )

        is_combat_var = variant_val != "non_combat" and bool(scenario_data.is_combat_enabled(scen_key))
        apex_spec = resolve_seasonal_apex_contract(
            season=season_val,
            day_of_season=99,
            season_length=10,
            year=year_val,
            scenario_key=scen_key,
            is_combat_enabled=is_combat_var,
            party_level=lvl_val,
            calendar_state={},
            lang=lang,
        )
        trophy = dict((apex_spec or {}).get("trophy_item") or {})
        if not trophy:
            t_name = str(q.get("reward_item") or f"{season_val.title()} Apex Keepsake")
            trophy = {"name": t_name, "item_type": "Accessory", "effect": "Seasonal Apex Trophy"}

        completed_years[target_key] = {
            "quest_id": str(q.get("quest_id") or f"APEX-Y{year_val}-{season_val.upper()}"),
            "year": year_val,
            "season": season_val,
            "variant": variant_val or ("combat_anomalous" if is_combat_var else "non_combat"),
            "completed": True,
        }
        completed_flags[target_key] = True
        cal_state["seasonal_apex_completed_years"] = completed_years
        cal_state["completed_apex_contracts"] = completed_flags
        if conn is None or db.is_in_uow():
            db.update_session(sid, calendar_state=cal_state)
        else:
            c.execute(
                "UPDATE sessions SET calendar_state_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(cal_state, default=str), time.time(), sid),
            )
            db.invalidate_uow_cache()

        if not already_recorded:
            for raw_uid in party_user_ids or ():
                uid_int = int(raw_uid or 0)
                if uid_int > 0:
                    db.add_item(
                        uid_int,
                        str(trophy["name"]),
                        str(trophy.get("item_type") or "Accessory"),
                        str(trophy.get("effect") or "Seasonal Apex Trophy"),
                        1,
                        force=True,
                        session_id=sid,
                    )
        return {"year_season_key": target_key, "trophy_item": trophy, "already_recorded": already_recorded}

    if conn is not None:
        return _run_in_conn(conn)
    with db.UnitOfWork() as uow_c:
        return _run_in_conn(uow_c)


__all__ = [
    "extract_apex_quest_metadata",
    "is_festival_bounty_quest",
    "is_seasonal_apex_contract",
    "record_seasonal_apex_completion_and_grant_trophy",
    "sync_festival_bounties_for_session",
    "sync_seasonal_apex_contract_for_session",
]
